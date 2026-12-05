"""Die Abrechnung als FastAPI-App: JSON-Schnittstelle ueber dem Speicher und die Druckansicht.

Hier liegt die Grenze zwischen Mensch und Agent. Jeder Weg unter /v1 entsteht ueber `weg(...)`
und nennt dort seine Handlung; geprueft wird vor allem anderen, auch vor dem Rumpf: erst
angemeldet (sonst 401), dann `rechte.darf` (sonst 403), dann was ein Weg vorab prueft, dann
der Rumpf (sonst 422), dann der Speicher. Einen abweichenden Preis prueft der Weg selbst, weil
er dafuer den Rumpf braucht. Wer nicht abweichen darf, speichert immer zum Listenpreis und
aendert keinen Entwurf, den ein Mensch gespeichert hat. Eine verweigerte Anfrage aendert
nichts. Die Regeln zum Speichern stehen im Speicher; hier werden sie nur auf HTTP abgebildet.

Die zwei Seiten und ihre Dateien sind leere Huellen ohne Daten und kommen ohne `wer`; alles,
was sie zeigen, holen sie ueber /v1.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Literal, Sequence, cast

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr, ValidationError, model_validator
from pydantic_core import PydanticCustomError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.druck import Aussteller, angebot_html
from spaces.abrechnung.geld import summe, zeilenbetrag
from spaces.abrechnung.modell import Angebot, Einheit, Fassung, Kunde, Paket, PaketZeile, Position, Urheber
from spaces.abrechnung.rechte import HANDLUNGEN, Handlung, darf
from spaces.abrechnung.regeln import abweichungen, anzeige_stand, geschaeftstag, gueltige_fassung
from spaces.abrechnung.speicher import (
    MENSCHEN_ENTWURF,
    Gesperrt,
    NichtGefunden,
    Speicher,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)

GUELTIG_TAGE_VORGABE = 30
VERLAUF_HOECHSTENS = 100
CSP_DRUCK = "default-src 'none'; style-src 'unsafe-inline'"
CSP_SEITE = ("default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
             "base-uri 'none'; form-action 'none'")
WEB = Path(__file__).resolve().parent / "web"
_HTML = "text/html; charset=utf-8"
# Genau diese fuenf Dateien; der Name aus der Anfrage wird nie zu einem Pfad zusammengesetzt.
_DATEIEN: dict[str, tuple[Path, str]] = {
    "abrechnung.html": (WEB / "abrechnung.html", _HTML),
    "angebot.html": (WEB / "angebot.html", _HTML),
    "abrechnung.js": (WEB / "abrechnung.js", "text/javascript; charset=utf-8"),
    "angebot.js": (WEB / "angebot.js", "text/javascript; charset=utf-8"),
    "stil.css": (WEB / "stil.css", "text/css; charset=utf-8"),
}
_GENAU_EINS = "zeilen_oder_paket"
Entscheidung = Literal["angenommen", "abgelehnt"]


@dataclass(frozen=True)
class Angemeldet:
    """Wer fragt: die Organisation und der Mensch oder Agent dahinter."""

    org: str
    urheber: Urheber


class NichtAngemeldet(Exception):
    """`wer` wirft das, wenn die Anfrage keine gueltige Anmeldung traegt."""


class _Verboten(Exception):
    """Die Handlung ist fuer diese Art nicht erlaubt."""


# --- Ruempfe: unbekannte Felder verboten, Zahlen und Texte streng ---------------------------
# Laengen und Bereiche prueft der Speicher; hier stehen nur die Typen.

class _Rumpf(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PositionEin(_Rumpf):
    schluessel: StrictStr
    name: StrictStr
    einheit: StrictStr
    preis_cent: StrictInt
    text: StrictStr


class FassungEin(_Rumpf):
    gueltig_ab: date
    positionen: list[PositionEin]


class PaketZeileEin(_Rumpf):
    schluessel: StrictStr
    menge_hundertstel: StrictInt


class PaketEin(_Rumpf):
    name: StrictStr
    zeilen: list[PaketZeileEin]


class KundeNeu(_Rumpf):
    rechnungsname: StrictStr
    anschrift: StrictStr
    mail: StrictStr
    kontakt_ref: StrictStr


class KundeAendern(_Rumpf):
    rechnungsname: StrictStr
    anschrift: StrictStr
    mail: StrictStr


class ZeileEin(_Rumpf):
    schluessel: StrictStr
    menge_hundertstel: StrictInt
    einzelpreis_cent: StrictInt | None = None
    grund: StrictStr = ""


class AngebotNeu(_Rumpf):
    kunde_id: StrictStr
    gueltig_tage: StrictInt | None = None
    zeilen: list[ZeileEin] | None = None
    paket_id: StrictStr | None = None

    @model_validator(mode="after")
    def _genau_eins(self) -> AngebotNeu:
        if (self.zeilen is None) == (self.paket_id is None):
            raise PydanticCustomError(_GENAU_EINS, "Genau eins von „zeilen“ oder „paket_id“ angeben.")
        return self


class AngebotAendern(_Rumpf):
    version: StrictInt
    kunde_id: StrictStr
    gueltig_tage: StrictInt | None = None
    zeilen: list[ZeileEin]


class SendenEin(_Rumpf):
    version: StrictInt
    kunde_version: StrictInt


class EntscheidungEin(_Rumpf):
    stand: StrictStr
    grund: StrictStr = ""


class LeerEin(_Rumpf):
    """Ein Weg ohne Angaben verlangt trotzdem ein JSON-Objekt, und zwar `{}`."""


def _ist_json(request: Request) -> bool:
    """Ob die Anfrage `Content-Type: application/json` traegt (mit oder ohne Zeichensatz). Ein
    Formular einer fremden Seite kann das nicht setzen, ohne dass der Browser vorher fragt."""
    art = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    return art == "application/json"


def _rumpf_lesen(modell: type[BaseModel], roh: bytes) -> BaseModel:
    """Liest den Rumpf; ein Fehler wird zu `Ungueltig` mit einem kurzen deutschen Satz."""
    try:
        return modell.model_validate_json(roh)
    except ValidationError as fehler:
        raise Ungueltig(_rumpf_fehler(fehler)) from None


def _rumpf_fehler(fehler: ValidationError) -> str:
    erster = fehler.errors()[0]
    art = erster["type"]
    feld = ".".join(str(teil) for teil in erster["loc"])[:100]
    if art == _GENAU_EINS:
        return erster["msg"]
    if art == "json_invalid":
        return "Der Rumpf ist kein gültiges JSON."
    if not feld:
        return "Der Rumpf muss ein JSON-Objekt sein."
    if art == "extra_forbidden":
        return f"Unbekanntes Feld: {feld}."
    if art == "missing":
        return f"Pflichtfeld fehlt: {feld}."
    return f"Ungültiger Wert bei {feld}."


# --- Antworten als JSON -------------------------------------------------------------------------

def _zeit(wert: datetime | date | None) -> str | None:
    return None if wert is None else wert.isoformat()


def _kunde_bild(k: Kunde) -> dict[str, object]:
    return {"id": k.id, "rechnungsname": k.rechnungsname, "anschrift": k.anschrift, "mail": k.mail,
            "kontakt_ref": k.kontakt_ref, "version": k.version}


def _urheber_bild(u: Urheber | None) -> dict[str, object] | None:
    """Name und Art; die Kennung geht nie nach aussen."""
    return None if u is None else {"name": u.name, "art": u.art}


def _paket_bild(p: Paket) -> dict[str, object]:
    return {"id": p.id, "name": p.name,
            "zeilen": [{"schluessel": z.schluessel, "menge_hundertstel": z.menge_hundertstel} for z in p.zeilen]}


def _beleg_bild(b: Beleg) -> dict[str, object]:
    return {"preis_cent": b.preis_cent, "angeboten": b.angeboten, "angenommen": b.angenommen,
            "abgelehnt": b.abgelehnt, "bezahlt": b.bezahlt, "gruende": list(b.gruende)}


def _fassung_bild(f: Fassung, alle_belege: Sequence[Beleg] | None) -> dict[str, object]:
    """`alle_belege` nur fuer die heute gueltige Fassung; ohne sie steht jede Position auf Annahme."""
    positionen = []
    for p in f.positionen:
        eigene = [b for b in alle_belege or () if b.schluessel == p.schluessel]
        positionen.append({
            "schluessel": p.schluessel, "name": p.name, "einheit": p.einheit, "preis_cent": p.preis_cent,
            "text": p.text,
            "stand": preis_stand(eigene, p.preis_cent) if alle_belege is not None else "annahme",
            "belege": [_beleg_bild(b) for b in eigene],
        })
    return {"id": f.id, "gueltig_ab": f.gueltig_ab.isoformat(), "positionen": positionen}


def _angebot_bild(a: Angebot, kunde: Kunde | None, heute: date) -> dict[str, object]:
    return {
        "id": a.id,
        "nummer": a.nummer,
        "kunde": {"id": a.kunde_id, "rechnungsname": kunde.rechnungsname if kunde else ""},
        "stand": a.stand,
        "anzeige_stand": anzeige_stand(a, heute),
        "summe_cent": summe(a.zeilen),
        "gueltig_bis": _zeit(a.gueltig_bis),
        "angelegt_am": _zeit(a.angelegt_am),
        "abweichung": bool(abweichungen(a.zeilen)),
        "version": a.version,
        "von_mensch_bearbeitet": a.von_mensch_bearbeitet,
        "angelegt_von": _urheber_bild(a.angelegt_von),
    }


def _angebot_voll(a: Angebot, kunde: Kunde | None, heute: date) -> dict[str, object]:
    zeilen = [{
        "schluessel": z.schluessel, "name": z.name, "einheit": z.einheit, "text": z.text,
        "menge_hundertstel": z.menge_hundertstel, "einzelpreis_cent": z.einzelpreis_cent,
        "listenpreis_cent": z.listenpreis_cent, "grund": z.grund,
        "betrag_cent": zeilenbetrag(z.menge_hundertstel, z.einzelpreis_cent),
    } for z in a.zeilen]
    return {
        **_angebot_bild(a, kunde, heute),
        "zeilen": zeilen,
        "gueltig_tage": a.gueltig_tage,
        "gesendet_am": _zeit(a.gesendet_am),
        "absage_grund": a.absage_grund,
        "empfaenger_name": a.empfaenger_name,
        "empfaenger_anschrift": a.empfaenger_anschrift,
    }


def _fehler(status: int, text: str, kopf: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"fehler": text}, status_code=status, headers=kopf)


_HTTP_TEXTE = {404: "Nicht gefunden.", 405: "Diese Methode gibt es hier nicht."}


def app_bauen(speicher: Speicher, wer: Callable[[Request], Angemeldet], aussteller: Aussteller,
              uhr: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> FastAPI:
    app = FastAPI(title="abrechnung", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def koepfe(request: Request, call_next):
        antwort = await call_next(request)
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        return antwort

    # --- Fehlerbilder: die eine Stelle, an der Ausnahmen zu Antworten werden ------------------
    @app.exception_handler(NichtAngemeldet)
    async def _401(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(401, "Nicht angemeldet.")

    @app.exception_handler(_Verboten)
    @app.exception_handler(Verboten)
    async def _403(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(403, str(fehler) or "Das ist nicht erlaubt.")

    @app.exception_handler(NichtGefunden)
    async def _404(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(404, str(fehler) or "Nicht gefunden.")

    @app.exception_handler(Gesperrt)
    async def _409(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(409, str(fehler) or "Der Stand lässt das nicht zu.")

    @app.exception_handler(Ungueltig)
    async def _422(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(422, str(fehler) or "Die Eingabe ist ungültig.")

    @app.exception_handler(RequestValidationError)
    async def _422_fastapi(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(422, "Die Anfrage ist ungültig.")

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, fehler: Exception) -> JSONResponse:
        status = cast(StarletteHTTPException, fehler).status_code
        kopf = cast(StarletteHTTPException, fehler).headers
        return _fehler(status, _HTTP_TEXTE.get(status, "Die Anfrage wurde abgelehnt."), kopf)

    @app.exception_handler(Exception)
    async def _500(request: Request, fehler: Exception) -> JSONResponse:
        # Laeuft ausserhalb der Kopfzeilen-Middleware, deshalb steht nosniff hier selbst.
        return _fehler(500, "Interner Fehler.", {"X-Content-Type-Options": "nosniff"})

    # --- Wege: nur ueber `weg`, damit keiner ohne Handlung entsteht ------------------------------
    def weg(methode: str, pfad: str, handlung: Handlung, rumpf: type[BaseModel] | None = None,
            status: int = 200, vorab: Callable[..., None] | None = None,
            ) -> Callable[[Callable[..., object]], Callable[..., object]]:
        """Traegt einen Weg ein. Reihenfolge je Anfrage: angemeldet, darf, bei POST und PUT
        `Content-Type: application/json` (sonst 415), `vorab`, Rumpf, Speicher.
        `vorab` bekommt `ich` und die Pfad-Parameter und prueft, was vor dem Rumpf feststehen muss.
        Der Weg bekommt `ich`, `jetzt`, die Pfad-Parameter und, wenn es einen gibt, `ein`."""
        def eintragen(funktion: Callable[..., object]) -> Callable[..., object]:
            async def endpunkt(request: Request) -> Response:
                ich = await run_in_threadpool(wer, request)
                if not darf(ich.urheber.art, handlung):
                    raise _Verboten()
                if methode in ("POST", "PUT") and not _ist_json(request):
                    return _fehler(415, "Der Rumpf muss JSON sein.")
                werte: dict[str, object] = dict(request.path_params)
                if vorab is not None:
                    await run_in_threadpool(vorab, ich, **werte)
                if rumpf is not None:
                    werte["ein"] = _rumpf_lesen(rumpf, await request.body())
                ergebnis = await run_in_threadpool(funktion, ich, uhr(), **werte)
                if isinstance(ergebnis, Response):
                    return ergebnis
                return JSONResponse(ergebnis, status_code=status)

            setattr(endpunkt, "handlung", handlung)
            endpunkt.__name__ = funktion.__name__
            app.add_api_route(pfad, endpunkt, methods=[methode])
            return funktion
        return eintragen

    # --- Hilfen --------------------------------------------------------------------------------
    def angebot_von(ich: Angemeldet, angebot_id: str) -> Angebot:
        a = speicher.angebot(ich.org, angebot_id)
        if a is None:
            raise NichtGefunden("Angebot nicht gefunden.")
        return a

    def entwurf_aendern(ich: Angemeldet, angebot_id: str) -> None:
        """Vor dem Rumpf: unbekannt oder fremd ist 404. Wer nicht abweichen darf, also der Agent,
        aendert keinen Entwurf, den schon ein Mensch gespeichert hat. Das hier sorgt nur dafuer,
        dass die 403 vor dem Rumpf kommt; die Garantie gibt der Speicher beim Schreiben."""
        a = angebot_von(ich, angebot_id)
        if a.von_mensch_bearbeitet and not darf(ich.urheber.art, "preis_abweichen"):
            raise Verboten(MENSCHEN_ENTWURF)

    def voll(ich: Angemeldet, a: Angebot, jetzt: datetime) -> dict[str, object]:
        return _angebot_voll(a, speicher.kunde(ich.org, a.kunde_id), geschaeftstag(jetzt))

    def zeilen_von(ich: Angemeldet, jetzt: datetime, zeilen: Sequence[ZeileEin]) -> list[ZeilenEingabe]:
        """Prueft `preis_abweichen`. Ein Preis zu einer Position, die heute nicht gilt, zaehlt als
        Abweichung. Wer nicht abweichen darf, speichert ohne Preis, also zum Listenpreis, den der
        Speicher beim Speichern selbst einsetzt."""
        if darf(ich.urheber.art, "preis_abweichen"):
            return [ZeilenEingabe(z.schluessel, z.menge_hundertstel, z.einzelpreis_cent, z.grund) for z in zeilen]
        f = gueltige_fassung(speicher.fassungen(ich.org), geschaeftstag(jetzt))
        liste = {} if f is None else {p.schluessel: p.preis_cent for p in f.positionen}
        if any(z.einzelpreis_cent is not None and liste.get(z.schluessel) != z.einzelpreis_cent for z in zeilen):
            raise _Verboten()
        return [ZeilenEingabe(z.schluessel, z.menge_hundertstel) for z in zeilen]

    # --- lesen ---------------------------------------------------------------------------------
    @weg("GET", "/v1/ich", "lesen")
    def ich_selbst(ich: Angemeldet, jetzt: datetime) -> dict[str, object]:
        art = ich.urheber.art
        return {"name": ich.urheber.name, "art": art, "darf": [h for h in HANDLUNGEN if darf(art, h)]}

    @weg("GET", "/v1/preisliste", "lesen")
    def preisliste(ich: Angemeldet, jetzt: datetime) -> dict[str, object]:
        heute = geschaeftstag(jetzt)
        fassungen = speicher.fassungen(ich.org)
        gueltig = gueltige_fassung(fassungen, heute)
        return {
            "fassung": None if gueltig is None else _fassung_bild(gueltig, belege(speicher.angebote(ich.org))),
            "kommende": [_fassung_bild(f, None) for f in fassungen if f.gueltig_ab > heute],
            "pakete": [_paket_bild(p) for p in speicher.pakete(ich.org)],
        }

    @weg("GET", "/v1/kunden", "lesen")
    def kunden(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        return [_kunde_bild(k) for k in speicher.kunden(ich.org)]

    @weg("GET", "/v1/angebote", "lesen")
    def angebote(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        return [_angebot_bild(a, nach_id.get(a.kunde_id), geschaeftstag(jetzt)) for a in speicher.angebote(ich.org)]

    @weg("GET", "/v1/angebote/{angebot_id}", "lesen")
    def angebot(ich: Angemeldet, jetzt: datetime, angebot_id: str) -> dict[str, object]:
        return voll(ich, angebot_von(ich, angebot_id), jetzt)

    @weg("GET", "/v1/angebote/{angebot_id}/druck", "lesen")
    def druck(ich: Angemeldet, jetzt: datetime, angebot_id: str) -> Response:
        a = angebot_von(ich, angebot_id)
        k = speicher.kunde(ich.org, a.kunde_id)
        blatt = angebot_html(a, aussteller, k.rechnungsname if k else "", k.anschrift if k else "")
        return HTMLResponse(blatt, headers={"Content-Security-Policy": CSP_DRUCK})

    @weg("GET", "/v1/wartet", "lesen")
    def wartet(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        heute = geschaeftstag(jetzt)
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        alle = sorted(speicher.angebote(ich.org), key=lambda a: a.angelegt_am)
        entwuerfe = [("entwurf_senden", a) for a in alle if a.stand == "entwurf"]
        offen = [("entscheidung_offen", a) for a in alle if anzeige_stand(a, heute) == "abgelaufen"]
        return [{"art": art, "angebot": _angebot_bild(a, nach_id.get(a.kunde_id), heute)}
                for art, a in entwuerfe + offen]

    @weg("GET", "/v1/verlauf", "lesen")
    def verlauf(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        return [{"zeit": e.zeit.isoformat(), "urheber": e.urheber.name, "urheber_art": e.urheber.art,
                 "art": e.art, "bezug": e.bezug, "alt": e.alt, "neu": e.neu}
                for e in speicher.verlauf(ich.org, VERLAUF_HOECHSTENS)]

    # --- Preisliste und Kunden pflegen ----------------------------------------------------------
    @weg("POST", "/v1/preisliste/fassungen", "preisliste_aendern", FassungEin, 201)
    def fassung_anlegen(ich: Angemeldet, jetzt: datetime, ein: FassungEin) -> dict[str, object]:
        positionen = [Position(p.schluessel, p.name, cast(Einheit, p.einheit), p.preis_cent, p.text)
                      for p in ein.positionen]
        f = speicher.fassung_anlegen(ich.org, ein.gueltig_ab, positionen, ich.urheber, jetzt)
        gueltig = gueltige_fassung(speicher.fassungen(ich.org), geschaeftstag(jetzt))
        alle = belege(speicher.angebote(ich.org)) if gueltig is not None and gueltig.id == f.id else None
        return _fassung_bild(f, alle)

    @weg("POST", "/v1/pakete", "preisliste_aendern", PaketEin, 201)
    def paket_anlegen(ich: Angemeldet, jetzt: datetime, ein: PaketEin) -> dict[str, object]:
        zeilen = [PaketZeile(z.schluessel, z.menge_hundertstel) for z in ein.zeilen]
        return _paket_bild(speicher.paket_anlegen(ich.org, ein.name, zeilen, ich.urheber, jetzt))

    @weg("POST", "/v1/kunden", "kunde_pflegen", KundeNeu, 201)
    def kunde_anlegen(ich: Angemeldet, jetzt: datetime, ein: KundeNeu) -> dict[str, object]:
        return _kunde_bild(speicher.kunde_anlegen(ich.org, ein.rechnungsname, ein.anschrift, ein.mail,
                                                  ein.kontakt_ref, ich.urheber, jetzt))

    @weg("PUT", "/v1/kunden/{kunde_id}", "kunde_pflegen", KundeAendern)
    def kunde_aendern(ich: Angemeldet, jetzt: datetime, kunde_id: str, ein: KundeAendern) -> dict[str, object]:
        return _kunde_bild(speicher.kunde_aendern(ich.org, kunde_id, ein.rechnungsname, ein.anschrift, ein.mail,
                                                  ich.urheber, jetzt))

    # --- Angebote ------------------------------------------------------------------------------
    @weg("POST", "/v1/angebote", "angebot_entwerfen", AngebotNeu, 201)
    def angebot_anlegen(ich: Angemeldet, jetzt: datetime, ein: AngebotNeu) -> dict[str, object]:
        if ein.zeilen is not None:
            zeilen = zeilen_von(ich, jetzt, ein.zeilen)
        else:
            paket = next((p for p in speicher.pakete(ich.org) if p.id == ein.paket_id), None)
            if paket is None:
                raise NichtGefunden("Paket nicht gefunden.")
            zeilen = [ZeilenEingabe(z.schluessel, z.menge_hundertstel) for z in paket.zeilen]
        tage = GUELTIG_TAGE_VORGABE if ein.gueltig_tage is None else ein.gueltig_tage
        a = speicher.angebot_speichern(ich.org, None, None, ein.kunde_id, zeilen, tage, ich.urheber, jetzt)
        return voll(ich, a, jetzt)

    @weg("PUT", "/v1/angebote/{angebot_id}", "angebot_entwerfen", AngebotAendern, vorab=entwurf_aendern)
    def angebot_aendern(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: AngebotAendern) -> dict[str, object]:
        zeilen = zeilen_von(ich, jetzt, ein.zeilen)
        # Ohne `gueltig_tage` bleibt die Gueltigkeit des Entwurfs, wie sie war. Hat sich der Entwurf
        # seit dem Lesen geaendert, weist der Speicher die `version` ab.
        tage = angebot_von(ich, angebot_id).gueltig_tage if ein.gueltig_tage is None else ein.gueltig_tage
        a = speicher.angebot_speichern(ich.org, angebot_id, ein.version, ein.kunde_id, zeilen, tage, ich.urheber,
                                       jetzt)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/senden", "angebot_senden", SendenEin)
    def angebot_senden(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: SendenEin) -> dict[str, object]:
        """Festgeschrieben wird nur die `version` des Entwurfs und die `kunde_version` des Kunden,
        die der Mensch gesehen hat."""
        a = speicher.angebot_senden(ich.org, angebot_id, ein.version, ein.kunde_version, ich.urheber, jetzt)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/entscheidung", "angebot_entscheiden", EntscheidungEin)
    def angebot_entscheiden(ich: Angemeldet, jetzt: datetime, angebot_id: str,
                            ein: EntscheidungEin) -> dict[str, object]:
        stand = cast(Entscheidung, ein.stand)    # erlaubte Werte prueft der Speicher
        a = speicher.angebot_entscheiden(ich.org, angebot_id, stand, ein.grund, ich.urheber, jetzt)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/verwerfen", "angebot_verwerfen", LeerEin)
    def angebot_verwerfen(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: LeerEin) -> dict[str, object]:
        return voll(ich, speicher.angebot_verwerfen(ich.org, angebot_id, ich.urheber, jetzt), jetzt)

    # --- Seiten: leere Huellen, ohne `wer` -----------------------------------------------------
    def datei(name: str) -> FileResponse:
        pfad, art = _DATEIEN[name]
        kopf = {"Content-Security-Policy": CSP_SEITE} if art == _HTML else None
        return FileResponse(pfad, media_type=art, headers=kopf)

    @app.get("/")
    def seite_start() -> FileResponse:
        return datei("abrechnung.html")

    @app.get("/angebot")
    def seite_angebot() -> FileResponse:
        """Ein Angebot, die Kennung steht als ?id= in der Adresse; ohne sie ein neues."""
        return datei("angebot.html")

    @app.get("/web/{name}")
    def seite_datei(name: str) -> FileResponse:
        if name not in _DATEIEN:
            raise NichtGefunden("Nicht gefunden.")
        return datei(name)

    return app

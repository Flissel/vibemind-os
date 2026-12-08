"""Die Abrechnung als FastAPI-App: JSON-Schnittstelle ueber dem Speicher und die Druckansicht.

Hier liegt die Grenze zwischen Mensch und Agent. Jeder Weg unter /v1 entsteht ueber `weg(...)`
und nennt dort seine Handlung; geprueft wird vor allem anderen, auch vor dem Rumpf: erst
angemeldet (sonst 401, 403 oder 503), dann nicht Sales (sonst 403; Sales hat eigene Wege), dann
`rechte.darf` (sonst 403), dann was ein Weg vorab prueft, dann der Rumpf (ueber RUMPF_MAX 413,
sonst 422), dann der Speicher. Einen abweichenden Preis prueft der Weg selbst, weil er dafuer den
Rumpf braucht. Wer nicht abweichen darf, speichert immer zum Listenpreis und aendert keinen
Entwurf, den ein Mensch gespeichert hat. Eine verweigerte Anfrage aendert nichts. Die Regeln zum
Speichern stehen im Speicher; hier werden sie nur auf HTTP abgebildet.

Die drei Seiten und ihre Dateien sind leere Huellen ohne Daten; alles, was sie zeigen, holen sie
ueber /v1. Mit `seiten_offen=True` (Vorgabe, so in der Vorschau) kommen sie ohne `wer`, sonst
verlangen sie dieselbe Pruefung wie /v1. `GET /gesund` geht immer ohne Pruefung.

Fehler des Speichers: `Gestoert` wird 503 mit dem festen Text, ein schlichtes `ValueError` ist ein
Fehler im Dienst und wird 500 mit einem neutralen Text; nach aussen und ins Log geht nie die Ursache.

Die Lesewege `/v1/quellen/...` fragen pm-claw und Sales (quellen.py). Ist eine Quelle nicht
eingerichtet oder gestoert (`QuelleNichtDa`), wird das 503 mit ihrem festen Text; ins Log gehen nur
die Quelle und der Klassenname. Der Rest der Abrechnung laeuft dabei weiter.

Start als Dienst: `python -m spaces.abrechnung.dienst`, Einstellungen siehe einstellungen.py.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Literal, Sequence, cast

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError, model_validator
from pydantic_core import PydanticCustomError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.druck import Aussteller, angebot_html
from spaces.abrechnung.geld import summe, zeilenbetrag
from spaces.abrechnung.modell import (Angebot, Einheit, Fassung, Kunde, Paket, PaketZeile, Position, Urheber,
                                      Vertrag)
from spaces.abrechnung.quellen import (PM_AUS, PM_GESTOERT, Quellen, QuelleNichtDa, kontakt_lesen, mails_lesen,
                                       projekt_lesen)
from spaces.abrechnung.rechte import HANDLUNGEN, Handlung, darf
from spaces.abrechnung.regeln import abweichungen, anzeige_stand, geschaeftstag, gueltige_fassung
from spaces.abrechnung.speicher import (
    GESTOERT,
    MENSCHEN_ENTWURF,
    PAKET_FEHLT,
    Gesperrt,
    Gestoert,
    NichtGefunden,
    Speicher,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)

GUELTIG_TAGE_VORGABE = 30
VERLAUF_HOECHSTENS = 100
RUMPF_MAX = 262144      # Bytes; mehr wird nie gelesen
CSP_DRUCK = "default-src 'none'; style-src 'unsafe-inline'"
CSP_SEITE = ("default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
             "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
WEB = Path(__file__).resolve().parent / "web"
_HTML = "text/html; charset=utf-8"
# Genau diese sieben Dateien; der Name aus der Anfrage wird nie zu einem Pfad zusammengesetzt.
_DATEIEN: dict[str, tuple[Path, str]] = {
    "abrechnung.html": (WEB / "abrechnung.html", _HTML),
    "angebot.html": (WEB / "angebot.html", _HTML),
    "pflege.html": (WEB / "pflege.html", _HTML),
    "abrechnung.js": (WEB / "abrechnung.js", "text/javascript; charset=utf-8"),
    "angebot.js": (WEB / "angebot.js", "text/javascript; charset=utf-8"),
    "pflege.js": (WEB / "pflege.js", "text/javascript; charset=utf-8"),
    "stil.css": (WEB / "stil.css", "text/css; charset=utf-8"),
}
_GENAU_EINS = "zeilen_oder_paket"
PAKET_AUSGEBLENDET = "Dieses Paket ist ausgeblendet."
Entscheidung = Literal["angenommen", "abgelehnt"]
Berichtigung = Literal["angenommen", "abgelehnt", "gesendet"]
_ABGELEHNT: dict[int, tuple[str, dict[str, str] | None]] = {
    401: ("Nicht angemeldet.", {"WWW-Authenticate": 'Bearer realm="abrechnung"'}),
    403: ("Kein Zugang zur Abrechnung.", None),
    503: ("Anmeldung gerade nicht prüfbar.", None),
}
_log = logging.getLogger("abrechnung")


@dataclass(frozen=True)
class Angemeldet:
    """Wer fragt: die Organisation und der Mensch oder Agent dahinter. `sales` ist wahr nur fuer den
    Programm-Schluessel von Sales (zutritt.py); er kommt auf keinen Weg ausser den Sales-Wegen."""

    org: str
    urheber: Urheber
    sales: bool = False


class Abgelehnt(Exception):
    """`wer` wirft das, wenn die Anfrage nicht hinein darf: 401 (nicht angemeldet), 403 (kein Zugang)
    oder 503 (Anmeldung gerade nicht pruefbar). Jeder andere Status wird 503: zu, nie offen."""

    def __init__(self, status: int = 401) -> None:
        super().__init__()
        self.status = status if status in _ABGELEHNT else 503


class NichtAngemeldet(Abgelehnt):
    """Die 401-Form von `Abgelehnt`: die Anfrage traegt keine gueltige Anmeldung."""

    def __init__(self) -> None:
        super().__init__(401)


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
    """Mit `ersetzt` loest die neue Fassung eine noch nicht gueltige ab; die alte bleibt verworfen stehen."""

    gueltig_ab: date
    positionen: list[PositionEin]
    ersetzt: StrictStr | None = None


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
    steuernummer: StrictStr = ""


class KundeAendern(_Rumpf):
    """`version` ist die Version, die der Mensch gesehen hat; weicht sie ab, 409. Ohne `steuernummer`
    (oder mit null) bleibt sie, wie sie ist; "" loescht sie."""

    version: StrictInt
    rechnungsname: StrictStr
    anschrift: StrictStr
    mail: StrictStr
    steuernummer: StrictStr | None = None


class ZeileEin(_Rumpf):
    schluessel: StrictStr
    menge_hundertstel: StrictInt
    einzelpreis_cent: StrictInt | None = None
    grund: StrictStr = ""


class AngebotNeu(_Rumpf):
    """An genau einen Kunden (`kunde_id`) oder ein Projekt (`projekt_ref`, dazu der Sales-Kontakt
    `kontakt_ref`); welche Paare gelten, prueft der Speicher. Ohne Projekt ist `projekt_ref` "", nie
    null: Im Speicher hiesse None etwas anderes."""

    kunde_id: StrictStr | None = None
    projekt_ref: StrictStr = ""
    kontakt_ref: StrictStr = ""
    gueltig_tage: StrictInt | None = None
    zeilen: list[ZeileEin] | None = None
    paket_id: StrictStr | None = None

    @model_validator(mode="after")
    def _genau_eins(self) -> AngebotNeu:
        if (self.zeilen is None) == (self.paket_id is None):
            raise PydanticCustomError(_GENAU_EINS, "Genau eins von „zeilen“ oder „paket_id“ angeben.")
        return self


class AngebotAendern(_Rumpf):
    """Empfaenger wie bei `AngebotNeu`; ein Entwurf darf zwischen Kunde und Projekt wechseln."""

    version: StrictInt
    kunde_id: StrictStr | None = None
    projekt_ref: StrictStr = ""
    kontakt_ref: StrictStr = ""
    gueltig_tage: StrictInt | None = None
    zeilen: list[ZeileEin]


class SendenEin(_Rumpf):
    """An einen Kunden mit `kunde_version` und ohne Empfaenger-Felder; an ein Projekt ohne
    `kunde_version` und mit `empfaenger_name` (und `empfaenger_anschrift`). Was fehlt, prueft der Speicher."""

    version: StrictInt
    kunde_version: StrictInt | None = None
    empfaenger_name: StrictStr | None = None
    empfaenger_anschrift: StrictStr | None = None


class EntscheidungEin(_Rumpf):
    """Annehmen nach Ablauf nur mit `ablauf_bestaetigt: true`; die Seite fragt vorher nach."""

    stand: StrictStr
    grund: StrictStr = ""
    ablauf_bestaetigt: StrictBool = False


class ZurueckziehenEin(_Rumpf):
    grund: StrictStr


class BerichtigenEin(_Rumpf):
    """Nach `angenommen` gilt nach Ablauf dieselbe Bestaetigung wie beim Entscheiden."""

    stand: StrictStr
    grund: StrictStr
    ablauf_bestaetigt: StrictBool = False


class VertragEin(_Rumpf):
    """Rechnungsdaten fuer einen neuen Kunden. Steht der Kunde schon fest, kommen alle vier nicht mit."""

    rechnungsname: StrictStr | None = None
    anschrift: StrictStr | None = None
    mail: StrictStr | None = None
    steuernummer: StrictStr | None = None


class LeerEin(_Rumpf):
    """Ein Weg ohne Angaben verlangt trotzdem ein JSON-Objekt, und zwar `{}`."""


def _ist_json(request: Request) -> bool:
    """Ob die Anfrage `Content-Type: application/json` traegt (mit oder ohne Zeichensatz). Ein
    Formular einer fremden Seite kann das nicht setzen, ohne dass der Browser vorher fragt."""
    art = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    return art == "application/json"


async def _rumpf_holen(request: Request) -> bytes | None:
    """Der Rumpf, hoechstens RUMPF_MAX Bytes; None, wenn er groesser ist. Eine Laenge ueber der Grenze
    (oder eine, die keine Zahl ist) wird gar nicht erst gelesen; ohne Laenge, etwa gestueckelt, wird
    nur bis knapp ueber die Grenze gelesen."""
    laenge = request.headers.get("content-length")
    if laenge is not None:
        laenge = laenge.strip()
        if not (laenge.isascii() and laenge.isdigit()) or len(laenge) > 9 or int(laenge) > RUMPF_MAX:
            return None
    teile: list[bytes] = []
    zahl = 0
    async for stueck in request.stream():
        zahl += len(stueck)
        if zahl > RUMPF_MAX:
            return None
        teile.append(stueck)
    return b"".join(teile)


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
            "kontakt_ref": k.kontakt_ref, "version": k.version, "steuernummer": k.steuernummer}


def _urheber_bild(u: Urheber | None) -> dict[str, object] | None:
    """Name und Art; die Kennung geht nie nach aussen."""
    return None if u is None else {"name": u.name, "art": u.art}


def _paket_bild(p: Paket) -> dict[str, object]:
    """Ein ausgeblendetes Paket bleibt in der Liste, mit `ausgeblendet: true`; ein Angebot daraus gibt es nicht."""
    return {"id": p.id, "name": p.name, "ausgeblendet": p.ausgeblendet_am is not None,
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


def _vertrag_bild(v: Vertrag) -> dict[str, object]:
    return {"id": v.id, "angebot_id": v.angebot_id, "kunde_id": v.kunde_id,
            "unterschrieben_am": v.unterschrieben_am.isoformat(),
            "unterschrieben_von": _urheber_bild(v.unterschrieben_von)}


def _angebot_bild(a: Angebot, kunde: Kunde | None, vertrag: Vertrag | None, heute: date) -> dict[str, object]:
    """Ein Angebot an ein Projekt hat `kunde: null`, auch mit Vertrag (das Angebot aendert sich nicht);
    welcher Kunde dann dazugehoert, sagt `vertrag.kunde_id`."""
    return {
        "id": a.id,
        "nummer": a.nummer,
        "kunde": (None if a.kunde_id is None
                  else {"id": a.kunde_id, "rechnungsname": kunde.rechnungsname if kunde else ""}),
        "projekt_ref": a.projekt_ref,
        "kontakt_ref": a.kontakt_ref,
        "vertrag": (None if vertrag is None
                    else {"id": vertrag.id, "kunde_id": vertrag.kunde_id,
                          "unterschrieben_am": vertrag.unterschrieben_am.isoformat()}),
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


def _angebot_voll(a: Angebot, kunde: Kunde | None, vertrag: Vertrag | None, heute: date) -> dict[str, object]:
    zeilen = [{
        "schluessel": z.schluessel, "name": z.name, "einheit": z.einheit, "text": z.text,
        "menge_hundertstel": z.menge_hundertstel, "einzelpreis_cent": z.einzelpreis_cent,
        "listenpreis_cent": z.listenpreis_cent, "grund": z.grund,
        "betrag_cent": zeilenbetrag(z.menge_hundertstel, z.einzelpreis_cent),
    } for z in a.zeilen]
    return {
        **_angebot_bild(a, kunde, vertrag, heute),
        "zeilen": zeilen,
        "gueltig_tage": a.gueltig_tage,
        "gesendet_am": _zeit(a.gesendet_am),
        "absage_grund": a.absage_grund,
        "zurueckgezogen_am": _zeit(a.zurueckgezogen_am),
        "rueckzug_grund": a.rueckzug_grund,
        "berichtigung_grund": a.berichtigung_grund,
        "empfaenger_name": a.empfaenger_name,
        "empfaenger_anschrift": a.empfaenger_anschrift,
    }


def _fehler(status: int, text: str, kopf: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"fehler": text}, status_code=status, headers=kopf)


_HTTP_TEXTE = {404: "Nicht gefunden.", 405: "Diese Methode gibt es hier nicht."}


def app_bauen(speicher: Speicher, wer: Callable[[Request], Angemeldet], aussteller: Aussteller,
              uhr: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
              seiten_offen: bool = True, quellen: Quellen | None = None) -> FastAPI:
    """`seiten_offen=False`: die Seiten und ihre Dateien verlangen dieselbe Pruefung wie /v1.
    `quellen`: die Zugaenge zu pm-claw und Sales fuer `/v1/quellen/...`; ohne sie sind beide nicht
    eingerichtet (503)."""
    app = FastAPI(title="abrechnung", docs_url=None, redoc_url=None, openapi_url=None)
    q = quellen if quellen is not None else Quellen()

    @app.middleware("http")
    async def koepfe(request: Request, call_next):
        antwort = await call_next(request)
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        return antwort

    # --- Fehlerbilder: die eine Stelle, an der Ausnahmen zu Antworten werden ------------------
    @app.exception_handler(Abgelehnt)
    async def _abgelehnt(request: Request, fehler: Exception) -> JSONResponse:
        status = cast(Abgelehnt, fehler).status
        text, kopf = _ABGELEHNT[status]
        return _fehler(status, text, kopf)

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

    @app.exception_handler(Gestoert)
    async def _503(request: Request, fehler: Exception) -> JSONResponse:
        # Die Ursache haengt noch am Fehler; ins Log und nach aussen geht nur sein fester Text.
        _log.warning("Speicher gestoert: %s", str(fehler))
        return _fehler(503, GESTOERT)

    @app.exception_handler(QuelleNichtDa)
    async def _503_quelle(request: Request, fehler: Exception) -> JSONResponse:
        # Der Text ist immer einer der vier festen Saetze (QuelleNichtDa nimmt keinen anderen an). Ins
        # Log gehen nur die Quelle und der Klassenname, nie die Ursache und kein exc_info.
        text = str(fehler)
        _log.warning("Quelle %s nicht da: %s", "pm" if text in (PM_AUS, PM_GESTOERT) else "sales",
                     type(fehler).__name__)
        return _fehler(503, text)

    @app.exception_handler(ValueError)
    async def _500_im_dienst(request: Request, fehler: Exception) -> JSONResponse:
        # Ungueltig und Gesperrt haben eigene Bilder oben; ein schlichtes ValueError (etwa aus der
        # Pruefung des Aufrufs im Speicher) ist ein Fehler im Dienst, nie eine Eingabe des Nutzers.
        _log.error("Fehler im Dienst: %s", type(fehler).__name__)
        return _fehler(500, "Interner Fehler.")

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
    async def pruefen(request: Request, handlung: Handlung) -> Angemeldet:
        """Angemeldet (sonst 401, 403 oder 503 aus `wer`), dann `rechte.darf` (sonst 403). Sales
        bekommt hier immer 403, noch vor `darf`: die Art `agent` ist nur die sichere Vorgabe."""
        ich = await run_in_threadpool(wer, request)
        if ich.sales:
            raise _Verboten()
        if not darf(ich.urheber.art, handlung):
            raise _Verboten()
        return ich

    def weg(methode: str, pfad: str, handlung: Handlung, rumpf: type[BaseModel] | None = None,
            status: int = 200, vorab: Callable[..., None] | None = None,
            ) -> Callable[[Callable[..., object]], Callable[..., object]]:
        """Traegt einen Weg ein. Reihenfolge je Anfrage: angemeldet, nicht Sales, darf, bei POST und PUT
        `Content-Type: application/json` (sonst 415), `vorab`, Rumpf (ueber RUMPF_MAX: 413), Speicher.
        `vorab` bekommt `ich` und die Pfad-Parameter und prueft, was vor dem Rumpf feststehen muss.
        Der Weg bekommt `ich`, `jetzt`, die Pfad-Parameter und, wenn es einen gibt, `ein`."""
        def eintragen(funktion: Callable[..., object]) -> Callable[..., object]:
            async def endpunkt(request: Request) -> Response:
                ich = await pruefen(request, handlung)
                if methode in ("POST", "PUT") and not _ist_json(request):
                    return _fehler(415, "Der Rumpf muss JSON sein.")
                werte: dict[str, object] = dict(request.path_params)
                if vorab is not None:
                    await run_in_threadpool(vorab, ich, **werte)
                if rumpf is not None:
                    roh = await _rumpf_holen(request)
                    if roh is None:
                        return _fehler(413, "Der Rumpf ist zu groß.")
                    werte["ein"] = _rumpf_lesen(rumpf, roh)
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

    def kunde_von(ich: Angemeldet, a: Angebot) -> Kunde | None:
        """Der Kunde des Angebots; None bei einem Angebot an ein Projekt."""
        return None if a.kunde_id is None else speicher.kunde(ich.org, a.kunde_id)

    def vertraege_nach_angebot(ich: Angemeldet) -> dict[str, Vertrag]:
        return {v.angebot_id: v for v in speicher.vertraege(ich.org)}

    def vertrag_von(ich: Angemeldet, a: Angebot) -> Vertrag | None:
        """Einen Vertrag gibt es nur zu einem angenommenen Angebot, und danach bleibt es angenommen."""
        return vertraege_nach_angebot(ich).get(a.id) if a.stand == "angenommen" else None

    def voll(ich: Angemeldet, a: Angebot, jetzt: datetime) -> dict[str, object]:
        return _angebot_voll(a, kunde_von(ich, a), vertrag_von(ich, a), geschaeftstag(jetzt))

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
        """`kommende` sind die noch nicht gueltigen, die gelten werden; `verworfene` die ersetzten, die
        nie gelten. Pakete auch ausgeblendet, mit `ausgeblendet`."""
        heute = geschaeftstag(jetzt)
        fassungen = speicher.fassungen(ich.org)
        gueltig = gueltige_fassung(fassungen, heute)
        return {
            "fassung": None if gueltig is None else _fassung_bild(gueltig, belege(speicher.angebote(ich.org))),
            "kommende": [_fassung_bild(f, None) for f in fassungen if f.verworfen_am is None and f.gueltig_ab > heute],
            "verworfene": [{**_fassung_bild(f, None), "verworfen_am": _zeit(f.verworfen_am)}
                           for f in fassungen if f.verworfen_am is not None],
            "pakete": [_paket_bild(p) for p in speicher.pakete(ich.org)],
        }

    @weg("GET", "/v1/kunden", "lesen")
    def kunden(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        return [_kunde_bild(k) for k in speicher.kunden(ich.org)]

    @weg("GET", "/v1/angebote", "lesen")
    def angebote(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        vertraege = vertraege_nach_angebot(ich)
        return [_angebot_bild(a, None if a.kunde_id is None else nach_id.get(a.kunde_id), vertraege.get(a.id),
                              geschaeftstag(jetzt)) for a in speicher.angebote(ich.org)]

    @weg("GET", "/v1/angebote/{angebot_id}", "lesen")
    def angebot(ich: Angemeldet, jetzt: datetime, angebot_id: str) -> dict[str, object]:
        return voll(ich, angebot_von(ich, angebot_id), jetzt)

    @weg("GET", "/v1/angebote/{angebot_id}/druck", "lesen")
    def druck(ich: Angemeldet, jetzt: datetime, angebot_id: str) -> Response:
        a = angebot_von(ich, angebot_id)
        k = kunde_von(ich, a)
        blatt = angebot_html(a, aussteller, k.rechnungsname if k else "", k.anschrift if k else "")
        return HTMLResponse(blatt, headers={"Content-Security-Policy": CSP_DRUCK})

    @weg("GET", "/v1/wartet", "lesen")
    def wartet(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        heute = geschaeftstag(jetzt)
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        alle = sorted(speicher.angebote(ich.org), key=lambda a: a.angelegt_am)
        entwuerfe = [("entwurf_senden", a) for a in alle if a.stand == "entwurf"]
        offen = [("entscheidung_offen", a) for a in alle if anzeige_stand(a, heute) == "abgelaufen"]
        # Beide Arten sind nie angenommen und haben deshalb nie einen Vertrag.
        return [{"art": art, "angebot": _angebot_bild(a, None if a.kunde_id is None else nach_id.get(a.kunde_id),
                                                      None, heute)}
                for art, a in entwuerfe + offen]

    @weg("GET", "/v1/vertraege", "lesen")
    def vertraege(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        """Neuester zuerst."""
        return [_vertrag_bild(v) for v in speicher.vertraege(ich.org)]

    @weg("GET", "/v1/verlauf", "lesen")
    def verlauf(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        return [{"zeit": e.zeit.isoformat(), "urheber": e.urheber.name, "urheber_art": e.urheber.art,
                 "art": e.art, "bezug": e.bezug, "alt": e.alt, "neu": e.neu}
                for e in speicher.verlauf(ich.org, VERLAUF_HOECHSTENS)]

    # --- Quellen: pm-claw und Sales, nur lesend, fuer jede Organisation dieselben (Entscheidung 10) --
    @weg("GET", "/v1/quellen/projekte/{slug}", "lesen")
    def quelle_projekt(ich: Angemeldet, jetzt: datetime, slug: str) -> dict[str, object]:
        return projekt_lesen(q.pm, slug)

    @weg("GET", "/v1/quellen/kontakte/{kontakt_ref}", "lesen")
    def quelle_kontakt(ich: Angemeldet, jetzt: datetime, kontakt_ref: str) -> dict[str, object]:
        return kontakt_lesen(q.sales, kontakt_ref)

    @weg("GET", "/v1/quellen/kontakte/{kontakt_ref}/mails", "lesen")
    def quelle_mails(ich: Angemeldet, jetzt: datetime, kontakt_ref: str) -> dict[str, object]:
        return mails_lesen(q.sales, kontakt_ref)

    # --- Preisliste und Kunden pflegen ----------------------------------------------------------
    @weg("POST", "/v1/preisliste/fassungen", "preisliste_aendern", FassungEin, 201)
    def fassung_anlegen(ich: Angemeldet, jetzt: datetime, ein: FassungEin) -> dict[str, object]:
        positionen = [Position(p.schluessel, p.name, cast(Einheit, p.einheit), p.preis_cent, p.text)
                      for p in ein.positionen]
        f = speicher.fassung_anlegen(ich.org, ein.gueltig_ab, positionen, ich.urheber, jetzt, ein.ersetzt)
        gueltig = gueltige_fassung(speicher.fassungen(ich.org), geschaeftstag(jetzt))
        alle = belege(speicher.angebote(ich.org)) if gueltig is not None and gueltig.id == f.id else None
        return _fassung_bild(f, alle)

    @weg("POST", "/v1/pakete", "preisliste_aendern", PaketEin, 201)
    def paket_anlegen(ich: Angemeldet, jetzt: datetime, ein: PaketEin) -> dict[str, object]:
        zeilen = [PaketZeile(z.schluessel, z.menge_hundertstel) for z in ein.zeilen]
        return _paket_bild(speicher.paket_anlegen(ich.org, ein.name, zeilen, ich.urheber, jetzt))

    @weg("POST", "/v1/pakete/{paket_id}/ausblenden", "preisliste_aendern", LeerEin)
    def paket_ausblenden(ich: Angemeldet, jetzt: datetime, paket_id: str, ein: LeerEin) -> dict[str, object]:
        """Ein Paket aendert sich nicht: Die Pflege legt ein neues an und blendet das alte aus."""
        return _paket_bild(speicher.paket_ausblenden(ich.org, paket_id, ich.urheber, jetzt))

    @weg("POST", "/v1/kunden", "kunde_pflegen", KundeNeu, 201)
    def kunde_anlegen(ich: Angemeldet, jetzt: datetime, ein: KundeNeu) -> dict[str, object]:
        return _kunde_bild(speicher.kunde_anlegen(ich.org, ein.rechnungsname, ein.anschrift, ein.mail,
                                                  ein.kontakt_ref, ich.urheber, jetzt, ein.steuernummer))

    @weg("PUT", "/v1/kunden/{kunde_id}", "kunde_pflegen", KundeAendern)
    def kunde_aendern(ich: Angemeldet, jetzt: datetime, kunde_id: str, ein: KundeAendern) -> dict[str, object]:
        return _kunde_bild(speicher.kunde_aendern(ich.org, kunde_id, ein.version, ein.rechnungsname, ein.anschrift,
                                                  ein.mail, ich.urheber, jetzt, ein.steuernummer))

    # --- Angebote ------------------------------------------------------------------------------
    @weg("POST", "/v1/angebote", "angebot_entwerfen", AngebotNeu, 201)
    def angebot_anlegen(ich: Angemeldet, jetzt: datetime, ein: AngebotNeu) -> dict[str, object]:
        if ein.zeilen is not None:
            zeilen = zeilen_von(ich, jetzt, ein.zeilen)
        else:
            paket = next((p for p in speicher.pakete(ich.org) if p.id == ein.paket_id), None)
            if paket is None:
                raise NichtGefunden(PAKET_FEHLT)
            if paket.ausgeblendet_am is not None:
                # Nur hier, nicht im Speicher: `angebot_speichern` bekommt Zeilen, kein Paket.
                raise Gesperrt(PAKET_AUSGEBLENDET)
            zeilen = [ZeilenEingabe(z.schluessel, z.menge_hundertstel) for z in paket.zeilen]
        tage = GUELTIG_TAGE_VORGABE if ein.gueltig_tage is None else ein.gueltig_tage
        a = speicher.angebot_speichern(ich.org, None, None, ein.kunde_id, zeilen, tage, ich.urheber, jetzt,
                                       ein.projekt_ref, ein.kontakt_ref)
        return voll(ich, a, jetzt)

    @weg("PUT", "/v1/angebote/{angebot_id}", "angebot_entwerfen", AngebotAendern, vorab=entwurf_aendern)
    def angebot_aendern(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: AngebotAendern) -> dict[str, object]:
        zeilen = zeilen_von(ich, jetzt, ein.zeilen)
        # Ohne `gueltig_tage` bleibt die Gueltigkeit des Entwurfs, wie sie war. Hat sich der Entwurf
        # seit dem Lesen geaendert, weist der Speicher die `version` ab.
        tage = angebot_von(ich, angebot_id).gueltig_tage if ein.gueltig_tage is None else ein.gueltig_tage
        a = speicher.angebot_speichern(ich.org, angebot_id, ein.version, ein.kunde_id, zeilen, tage, ich.urheber,
                                       jetzt, ein.projekt_ref, ein.kontakt_ref)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/senden", "angebot_senden", SendenEin)
    def angebot_senden(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: SendenEin) -> dict[str, object]:
        """Festgeschrieben wird nur die `version` des Entwurfs und die `kunde_version` des Kunden,
        die der Mensch gesehen hat; an ein Projekt mit dem Empfaenger, den er eingetragen hat."""
        a = speicher.angebot_senden(ich.org, angebot_id, ein.version, ein.kunde_version, ich.urheber, jetzt,
                                    ein.empfaenger_name, ein.empfaenger_anschrift)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/entscheidung", "angebot_entscheiden", EntscheidungEin)
    def angebot_entscheiden(ich: Angemeldet, jetzt: datetime, angebot_id: str,
                            ein: EntscheidungEin) -> dict[str, object]:
        stand = cast(Entscheidung, ein.stand)    # erlaubte Werte prueft der Speicher
        a = speicher.angebot_entscheiden(ich.org, angebot_id, stand, ein.grund, ich.urheber, jetzt,
                                         ein.ablauf_bestaetigt)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/zurueckziehen", "angebot_zurueckziehen", ZurueckziehenEin)
    def angebot_zurueckziehen(ich: Angemeldet, jetzt: datetime, angebot_id: str,
                              ein: ZurueckziehenEin) -> dict[str, object]:
        return voll(ich, speicher.angebot_zurueckziehen(ich.org, angebot_id, ein.grund, ich.urheber, jetzt), jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/berichtigen", "angebot_berichtigen", BerichtigenEin)
    def angebot_berichtigen(ich: Angemeldet, jetzt: datetime, angebot_id: str,
                            ein: BerichtigenEin) -> dict[str, object]:
        stand = cast(Berichtigung, ein.stand)    # erlaubte Werte prueft der Speicher
        a = speicher.angebot_berichtigen(ich.org, angebot_id, stand, ein.grund, ich.urheber, jetzt,
                                         ein.ablauf_bestaetigt)
        return voll(ich, a, jetzt)

    @weg("POST", "/v1/angebote/{angebot_id}/vertrag", "vertrag_unterschreiben", VertragEin)
    def vertrag_unterschreiben(ich: Angemeldet, jetzt: datetime, angebot_id: str,
                               ein: VertragEin) -> dict[str, object]:
        """„Vertrag unterschrieben“ zu einem angenommenen Angebot: legt den Kunden an oder nutzt den, der
        feststeht. Ein Agent kommt nie bis hierher (403 aus den Rechten, vor dem Rumpf). Zweimal gibt
        denselben Vertrag und Kunden zurueck."""
        v, k = speicher.vertrag_unterschreiben(ich.org, angebot_id, ein.rechnungsname, ein.anschrift, ein.mail,
                                               ein.steuernummer, ich.urheber, jetzt)
        return {"vertrag": _vertrag_bild(v), "kunde": _kunde_bild(k)}

    @weg("POST", "/v1/angebote/{angebot_id}/verwerfen", "angebot_verwerfen", LeerEin)
    def angebot_verwerfen(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: LeerEin) -> dict[str, object]:
        return voll(ich, speicher.angebot_verwerfen(ich.org, angebot_id, ich.urheber, jetzt), jetzt)

    # --- Seiten: leere Huellen; offen ohne `wer`, sonst mit derselben Pruefung wie /v1 ----------
    async def datei(request: Request, name: str) -> FileResponse:
        if not seiten_offen:
            await pruefen(request, "lesen")
        if name not in _DATEIEN:
            raise NichtGefunden("Nicht gefunden.")
        pfad, art = _DATEIEN[name]
        kopf = {"Content-Security-Policy": CSP_SEITE} if art == _HTML else None
        return FileResponse(pfad, media_type=art, headers=kopf)

    @app.get("/")
    async def seite_start(request: Request) -> FileResponse:
        return await datei(request, "abrechnung.html")

    @app.get("/angebot")
    async def seite_angebot(request: Request) -> FileResponse:
        """Ein Angebot, die Kennung steht als ?id= in der Adresse; ohne sie ein neues."""
        return await datei(request, "angebot.html")

    @app.get("/pflege")
    async def seite_pflege(request: Request) -> FileResponse:
        """Kunden, Pakete und Preisliste pflegen; ein Agent sieht sie nur lesend (er darf beides nicht)."""
        return await datei(request, "pflege.html")

    @app.get("/web/{name}")
    async def seite_datei(request: Request, name: str) -> FileResponse:
        return await datei(request, name)

    @app.get("/gesund")
    def gesund() -> dict[str, bool]:
        """Ohne Pruefung und ohne Speicher: nur, dass der Dienst antwortet."""
        return {"gesund": True}

    return app


ZEITGRENZEN = "-c lock_timeout=5000 -c statement_timeout=15000"     # Startoptionen jeder Verbindung (ms)


def parser_bauen() -> argparse.ArgumentParser:
    """Keine Angaben auf der Befehlszeile: alles kommt aus der Umgebung, Geheimnisse aus Dateien."""
    return argparse.ArgumentParser(prog="python -m spaces.abrechnung.dienst",
                                   description="Die Abrechnung als Dienst; Einstellungen siehe einstellungen.py.")


# Fremde Logger, die sonst die Adresse von pm-claw (httpx und httpcore auf INFO und DEBUG) oder Texte
# der Datenbank (libpq-Meldungen des Pools, "error ignored in rollback" von psycopg, beides auf WARNING
# und ERROR) ins Log schrieben. psycopg loggt nichts auf CRITICAL; die Stufe schaltet es also ganz ab.
FREMDE_LOGGER = {"httpx": logging.WARNING, "httpcore": logging.WARNING, "psycopg": logging.CRITICAL,
                 "psycopg.pool": logging.CRITICAL}


def _fremde_logger_daempfen() -> None:
    for name, stufe in FREMDE_LOGGER.items():
        logging.getLogger(name).setLevel(stufe)


def main(argv: list[str] | None = None) -> int:
    """Liest die Einstellungen, oeffnet den Pool, baut den Einlass einmal je Prozess und startet
    uvicorn ohne Zugriffslog (es schriebe Wege und Abfragen mit). Scheitert der Start an den
    Einstellungen: eine Zeile auf stderr, Rueckgabe 2. Pool und pm-Leser werden beim Beenden
    geschlossen."""
    import psycopg_pool
    import uvicorn

    from spaces.abrechnung.einstellungen import Einstellungen
    from spaces.abrechnung.pg_speicher import PgSpeicher
    from spaces.abrechnung.pm_leser import PmLeser
    from spaces.abrechnung.sales_leser import SalesLeser
    from spaces.abrechnung.zutritt import DIENST, wer_bauen
    from spaces.zugang import einlass

    parser_bauen().parse_args(argv)
    try:
        e = Einstellungen.aus_umgebung(os.environ)
    except ValueError as fehler:     # die Meldung nennt nur den Namen der Einstellung
        sys.stderr.write(f"abrechnung: Start abgebrochen: {fehler}\n")
        sys.stderr.flush()
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    _fremde_logger_daempfen()
    zugang = einlass.einstellungen_lesen(os.environ, DIENST)
    if zugang.stufe in ("melden", "scharf") and not zugang.vollstaendig:
        # Ohne Wert und ohne Pfad: nur, dass die Adresse fehlt oder nicht gilt, und was daraus folgt.
        _log.warning("Abrechnung startet auf der Stufe %s ohne gültige VIBEMIND_ZUGANG_URL: %s", zugang.stufe,
                     "auf scharf antwortet der Dienst auf jede Anfrage mit 503." if zugang.stufe == "scharf"
                     else "auf melden kommt nur der Dienst-Schlüssel hinein.")
    # Zeitgrenzen je Verbindung: Eine belegte Sperre wird nach 5 s zu LockNotAvailable (Gesperrt, 409),
    # eine haengende Anweisung nach 15 s abgebrochen; dieselben Werte wie die Probe des Speichers.
    pool = psycopg_pool.ConnectionPool(e.dsn, min_size=1, max_size=4, open=True, kwargs={"options": ZEITGRENZEN})
    pm: PmLeser | None = None
    try:
        # pm ist an, sobald ABRECHNUNG_PM_URL gesetzt ist; dann gibt es auch das Token (einstellungen.py).
        if e.pm_url is not None and e.pm_token is not None:
            pm = PmLeser(e.pm_url, e.pm_token)
        # Sales liest ueber denselben Pool, nur ueber die Lesefunktionen im Schema aus den Einstellungen.
        quellen = Quellen(pm=pm, sales=SalesLeser(pool, e.sales_schema))
        wer = wer_bauen(einlass.Einlass(zugang), e.organisation, e.schluessel, e.sales_kennung)
        app = app_bauen(PgSpeicher(pool), wer, e.aussteller, seiten_offen=False, quellen=quellen)
        _log.info("Abrechnung startet: %s:%d, Stufe %s, Aufträge %s", e.host, e.port, zugang.stufe,
                  "an" if pm is not None else "aus")
        # Nur an oder aus, nie die Kennung. Aus heisst nicht zu: der Schluessel von Sales ist dann ein
        # gewoehnlicher Agent mit den Rechten jedes Agenten auf den alten Wegen.
        _log.info("Sales-Schlüssel: %s", "an (Kennung gesetzt)" if e.sales_kennung else
                  "aus – ABRECHNUNG_SALES_KENNUNG leer, der Schlüssel von Sales gilt wie jeder Agent")
        uvicorn.run(app, host=e.host, port=e.port, access_log=False, server_header=False)
    finally:
        if pm is not None:
            pm.schliessen()
        pool.close()
    return 0


if __name__ == "__main__":
    # Als `python -m` laeuft diese Datei als `__main__`; zutritt.py wirft aber `Abgelehnt` aus
    # `spaces.abrechnung.dienst`. Darum startet das Modul unter seinem eigenen Namen, damit App,
    # Fehlerbilder und Zutritt dieselben Klassen sehen.
    from spaces.abrechnung.dienst import main as _main

    sys.exit(_main())

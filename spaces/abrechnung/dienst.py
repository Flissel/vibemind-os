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

Sales hat eigene Wege unter /v1/sales (Teil D), eingetragen ueber `sales_weg` mit der Handlung "sales",
die es in den Rechten nicht gibt: Auf sie kommt nur der Programm-Schluessel von Sales (`Angemeldet.sales`),
jede andere Anmeldung bekommt 403, und Sales bekommt auf jedem anderen Weg 403, beides vor dem Rumpf.
Sales liest die festgeschriebenen Angebote eines Kontakts, holt das Druck-HTML eines Angebots mit Nummer
(Teil E) und traegt „Vertrag unterschrieben“ ein; ein Angebot, das nicht zum Kontakt gehoert, ist 404 wie
ein unbekanntes. Nach dem Vertrag wird er an Auftraege weitergegeben (auftraege.py); ihr Ausgang steht in
der Antwort und aendert nie deren 200. Bleibt sie offen, holt sie ein Mensch mit `POST /v1/weitergabe/{id}`
nach, und mit pm-claw holt sie der Nachholer alle fuenf Minuten nach; `/v1/wartet` nennt offene und
abgelehnte Weitergaben.

pm-claw und Sales gehoeren bis Welle 1c nur der Heim-Marke, der eingestellten Organisation (`heim`). Fuer
eine Anfrage einer anderen Marke sind die Quellen-Wege 404 (wie ein unbekanntes Projekt oder ein unbekannter
Kontakt), nur die Uebersicht der Projekte ist eine leere Liste; die Quelle wird dabei nie gefragt. Der
Vorschlag hat keine Steuernummer aus K4, und die Weitergabe an Auftraege gilt als nicht eingerichtet (sie
bleibt offen, nichts wird gemeldet).

Der Aussteller eines Entwurfs kommt aus den Firmendaten der Organisation (aussteller.py), beim Drucken wie beim
Senden: Fehlen sie, ist das 409, sind sie nicht lesbar, 503. Die Druckansicht zeigt den Satz dazu als kleine Seite.
Ein Angebot mit Nummer druckt den Aussteller, den es beim Senden festgehalten hat; traegt es keinen, den eingestellten.

Start als Dienst: `python -m spaces.abrechnung.dienst`, Einstellungen siehe einstellungen.py.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable, Literal, Mapping, Sequence, cast

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import (BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError, field_validator,
                      model_validator)
from pydantic_core import PydanticCustomError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from spaces.abrechnung.auftraege import (ERSATZGRUND, Auftraege, AuftraegeAbgelehnt, AuftraegeAndereNummer,
                                         AuftraegeNichtErreichbar, Nachholer, PmAuftraege, Weitergabe, nachholen_alle,
                                         weitergabe_stand, weitergabe_versuchen, weitergeben)
from spaces.abrechnung.aussteller import (AusstellerFehlt, AusstellerNichtDa, FirmendatenQuelle, ZugangFirmendaten,
                                          aussteller_fuer)
from spaces.abrechnung.beleg import Beleg, belege, preis_stand
from spaces.abrechnung.druck import CSP_BLATT, Aussteller, angebot_html, hinweis_html
from spaces.abrechnung.geld import summe, zeilenbetrag
from spaces.abrechnung.modell import (Angebot, Einheit, Fassung, Kunde, Paket, PaketZeile, Position, Urheber,
                                      Vertrag)
from spaces.abrechnung.quellen import (KONTAKT_FEHLT, PM_AUS, PM_GESTOERT, PROJEKT_FEHLT, PROJEKTE_HOECHSTENS, Quellen,
                                       QuelleNichtDa, kontakt_lesen, mails_lesen, projekt_lesen, projekte_auflisten)
from spaces.abrechnung.rechte import HANDLUNGEN, Handlung, darf
from spaces.abrechnung.regeln import abweichungen, anzeige_stand, geschaeftstag, gueltige_fassung
from spaces.abrechnung.speicher import (
    ANGEBOT_FEHLT,
    FESTGESCHRIEBEN,
    GESTOERT,
    KONTAKT_REF_MAX,
    MENSCHEN_ENTWURF,
    PAKET_FEHLT,
    VERTRAG_FEHLT,
    WEITERGABE_ABGELEHNT,
    WEITERGABE_NICHT_NOETIG,
    Gesperrt,
    Gestoert,
    NichtGefunden,
    Speicher,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)
from spaces.zugang.einlass import KOPF_ORGANISATION

GUELTIG_TAGE_VORGABE = 30
VERLAUF_HOECHSTENS = 100
RUMPF_MAX = 262144      # Bytes; mehr wird nie gelesen
CSP_DRUCK = CSP_BLATT      # derselbe Wert im Kopf der Antwort und im Blatt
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
# So lange darf das Lesen von K4 fuer die Vorschlaege einer Anfrage zusammen hoechstens dauern (Sekunden).
# Sales bricht seine Anfrage nach 8 s ab; eine haengende pm-claw (PmLeser: bis 2 x 5 s je Aufruf) haelt den
# Reiter Angebote so nicht auf. Danach ist die Steuernummer "", und pm wird in dieser Anfrage nicht mehr gefragt.
K4_BUDGET_S = 2.0
WER_MAX = 100           # so viele Zeichen hat der Name des Menschen in Sales hoechstens, getrimmt
WER_UNGUELTIG = f"wer: der Name des angemeldeten Menschen, 1 bis {WER_MAX} Zeichen."
KONTAKT_UNGUELTIG = f"Kontakt: 1 bis {KONTAKT_REF_MAX} Zeichen."
# Den Druck gibt es fuer Sales nur zu einem Angebot mit Nummer (Pipeline Teil E, Entscheidung 2).
DRUCK_ERST_NACH_SENDEN = "Ein Angebot ohne Nummer gibt es für Sales nicht als Druck."
# Die Saetze des Knopfs „Weitergabe nachholen“, wenn Auftraege nicht mitspielt. Eine Ablehnung durch pm-claw
# traegt deren Text: f"{WEITERGABE_ABGELEHNT_VON}{text}".
WEITERGABE_NICHT_EINGERICHTET = "Die Weitergabe an Aufträge ist nicht eingerichtet."
WEITERGABE_NICHT_ERREICHT = ("Aufträge ist gerade nicht erreichbar. Die Weitergabe bleibt offen; der Dienst versucht "
                             "es alle fünf Minuten wieder.")
WEITERGABE_ABGELEHNT_VON = "Aufträge hat die Weitergabe abgelehnt: "
# Lehnt pm-claw ohne Text und ohne andere Nummer ab, ist das kein Endstand: Die Weitergabe bleibt offen.
# `ERSATZGRUND` gilt nur fuer die andere Nummer, deren Endstand gespeichert ist.
ABGELEHNT_OHNE_TEXT = "pm-claw hat die Weitergabe abgelehnt und keinen Grund genannt. Sie bleibt offen."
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
    Programm-Schluessel von Sales (zutritt.py); er kommt auf keinen Weg ausser den Sales-Wegen. `anmeldung`
    ist der Bearer-Wert der Anfrage, um damit die Firmendaten zu lesen; nur gesetzt, wenn die Auskunft des
    Zugangsdienstes entschieden hat und es nicht Sales ist. Sie steht in keiner Darstellung."""

    org: str
    urheber: Urheber
    sales: bool = False
    anmeldung: str | None = field(default=None, repr=False, compare=False)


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


class SalesVertragEin(_Rumpf):
    """„Vertrag unterschrieben“ aus Sales: der Kontakt, zu dem das Angebot gehoeren muss, der angemeldete
    Mensch in Sales (`wer`) und die Rechnungsdaten wie bei `VertragEin`. Sales schickt ein leeres Feld als
    "" statt null; bei Anschrift, Mail und Steuernummer heisst "" (auch nur Leerraum) deshalb „nicht
    angegeben“. Der Rechnungsname bleibt, wie er kommt: "" ist fuer einen neuen Kunden kein Name."""

    kontakt_ref: StrictStr
    wer: StrictStr
    rechnungsname: StrictStr | None = None
    anschrift: StrictStr | None = None
    mail: StrictStr | None = None
    steuernummer: StrictStr | None = None

    @field_validator("anschrift", "mail", "steuernummer")
    @classmethod
    def _leer_ist_nicht_angegeben(cls, wert: str | None) -> str | None:
        return None if wert is not None and not wert.strip() else wert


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


def _weitergabe_ohne_angebot(v: Vertrag) -> Weitergabe:
    """Der Stand der Weitergabe, wenn sich das Angebot gerade nicht lesen laesst: der Ausgang am Vertrag,
    sonst "offen" (der Nachholer prueft es spaeter mit dem Angebot)."""
    if v.weitergegeben_am is not None:
        return "erledigt"
    if v.weitergabe_abgelehnt_am is not None:
        return "abgelehnt"
    return "offen"


def _vertrag_bild(v: Vertrag, a: Angebot | None) -> dict[str, object]:
    """`a` ist das Angebot des Vertrags; aus ihm folgt, ob es an Auftraege etwas weiterzugeben gibt. Ohne
    Angebot (gerade nicht lesbar) steht die Weitergabe, wie sie am Vertrag steht, sonst offen."""
    return {"id": v.id, "angebot_id": v.angebot_id, "kunde_id": v.kunde_id,
            "unterschrieben_am": v.unterschrieben_am.isoformat(),
            "unterschrieben_von": _urheber_bild(v.unterschrieben_von),
            "weitergabe": _weitergabe_ohne_angebot(v) if a is None else weitergabe_stand(v, a),
            "weitergegeben_am": _zeit(v.weitergegeben_am),
            "weitergabe_abgelehnt_grund": v.weitergabe_abgelehnt_grund}


def _sales_vertrag_bild(v: Vertrag, weitergabe: Weitergabe) -> dict[str, object]:
    """Was Sales von einem Vertrag sieht: Kennung, Zeitpunkt und den Stand der Weitergabe."""
    return {"id": v.id, "unterschrieben_am": v.unterschrieben_am.isoformat(), "weitergabe": weitergabe}


# --- Sales: welches Angebot zu einem Kontakt gehoert und wer schon als Kunde feststeht -------------

def gehoert_zu_kontakt(a: Angebot, kunden_nach_id: Mapping[str, Kunde], kontakt_ref: str) -> bool:
    """Ob `a` zum Sales-Kontakt `kontakt_ref` gehoert (Entscheidung 2): ein Angebot an ein Projekt mit diesem
    Kontakt, oder ein Angebot an einen Kunden, der diesen Kontakt traegt (Folgeauftrag). `kunden_nach_id`
    sind die Kunden der Organisation nach Kennung. Ein leerer Kontakt gehoert zu nichts."""
    if not kontakt_ref:
        return False
    if a.kontakt_ref == kontakt_ref:
        return True
    k = None if a.kunde_id is None else kunden_nach_id.get(a.kunde_id)
    return k is not None and k.kontakt_ref == kontakt_ref


def fester_kunde_von(a: Angebot, kunden: Sequence[Kunde]) -> Kunde | None:
    """Der Kunde, der zu `a` schon feststeht, wie ihn „Vertrag unterschrieben“ nimmt: der Kunde des Angebots,
    sonst der mit demselben nicht leeren Sales-Kontakt, sonst None (dann entsteht beim Vertrag ein neuer)."""
    if a.kunde_id is not None:
        return next((k for k in kunden if k.id == a.kunde_id), None)
    if not a.kontakt_ref:
        return None
    return next((k for k in kunden if k.kontakt_ref == a.kontakt_ref), None)


class _SteuernummerMitFrist:
    """K4 aus Auftraege fuer die Vorschlaege einer Anfrage, zusammen hoechstens `budget_s` Sekunden ab dem
    Anlegen. Jeder Aufruf laeuft in einem Daemon-Faden, auf den nur bis zur Frist gewartet wird; haengt pm-claw,
    endet der Faden spaetestens mit dem Zeitlimit von `PmLeser`. Ist die Frist um, ist die Steuernummer "" und
    Auftraege wird in dieser Anfrage nicht mehr gefragt. Ohne Auftraege, bei einem Fehler (den
    `Auftraege.steuernummer` nie werfen soll) oder einem Wert, der kein Text ist, ebenfalls "". Wirft nie."""

    def __init__(self, auftraege: Auftraege | None, budget_s: float) -> None:
        self._auftraege = auftraege
        self._frist = time.monotonic() + budget_s
        self._aus = auftraege is None

    def __call__(self, slug: str) -> str:
        if self._aus or not slug:
            return ""
        rest = self._frist - time.monotonic()
        if rest <= 0:
            self._verbraucht()
            return ""
        ergebnis: list[object] = []
        auftraege = self._auftraege

        def fragen() -> None:
            try:
                ergebnis.append(auftraege.steuernummer(slug) if auftraege is not None else "")
            except Exception as fehler:             # noqa: BLE001  (ein Vorschlag ist nur ein Vorschlag)
                ergebnis.append(fehler)

        faden = threading.Thread(target=fragen, name="k4-vorschlag", daemon=True)
        faden.start()
        faden.join(rest)
        if faden.is_alive() or not ergebnis:
            self._verbraucht()
            return ""
        wert = ergebnis[0]
        if isinstance(wert, BaseException):
            _log.warning("Steuernummer fuer den Vorschlag nicht gelesen (%s)", type(wert).__name__)
            return ""
        return wert if isinstance(wert, str) else ""

    def _verbraucht(self) -> None:
        if not self._aus:
            self._aus = True
            _log.warning("Steuernummer fuer den Vorschlag: Zeitbudget von %.1f s verbraucht, Rest bleibt leer",
                         K4_BUDGET_S)


def _haltbar(text: str) -> bool:
    """Ohne NUL-Zeichen und als UTF-8 schreibbar (kein halbes Ersatzzeichen)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in text


def _kontakt_pruefen(kontakt_ref: str) -> str:
    """Der Sales-Kontakt, 1 bis `KONTAKT_REF_MAX` haltbare Zeichen; sonst `Ungueltig` mit `KONTAKT_UNGUELTIG`."""
    if not 1 <= len(kontakt_ref) <= KONTAKT_REF_MAX or not _haltbar(kontakt_ref):
        raise Ungueltig(KONTAKT_UNGUELTIG)
    return kontakt_ref


def _wer_pruefen(wer: str) -> str:
    """Der Name des Menschen in Sales, getrimmt 1 bis `WER_MAX` haltbare Zeichen; sonst `Ungueltig`."""
    name = wer.strip()
    if not _haltbar(wer) or not 1 <= len(name) <= WER_MAX:
        raise Ungueltig(WER_UNGUELTIG)
    return name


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
                          "unterschrieben_am": vertrag.unterschrieben_am.isoformat(),
                          "weitergabe": weitergabe_stand(vertrag, a)}),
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
              seiten_offen: bool = True, quellen: Quellen | None = None,
              auftraege: Auftraege | None = None, heim: str | None = None,
              firmendaten: FirmendatenQuelle | None = None) -> FastAPI:
    """`seiten_offen=False`: die Seiten und ihre Dateien verlangen dieselbe Pruefung wie /v1.
    `quellen`: die Zugaenge zu pm-claw und Sales fuer `/v1/quellen/...`; ohne sie sind beide nicht
    eingerichtet (503). `auftraege`: der Anschluss an Auftraege (pm-claw) fuer die Weitergabe eines
    Vertrags und die Steuernummer im Vorschlag; ohne ihn bleibt die Weitergabe offen und die Steuernummer
    leer. `heim`: die Heim-Marke, die eingestellte Organisation; nur ihre Anfragen erreichen pm-claw und
    Sales. Wer `quellen` oder `auftraege` gibt, muss `heim` nennen (sonst `ValueError`): ohne Heim-Marke
    gingen die Quellen an jede Marke. `firmendaten`: woher der Aussteller eines Entwurfs kommt; `aussteller`
    ist der eingestellte und gilt nur fuer die Heim-Marke ohne Firmendaten und fuer gesendete Angebote ohne
    festgehaltenen. Ohne `heim` gilt er fuer keinen Entwurf."""
    if heim is None and (quellen is not None or auftraege is not None):
        raise ValueError("app_bauen: Mit Quellen oder Auftraegen braucht es die Heim-Marke (heim).")
    app = FastAPI(title="abrechnung", docs_url=None, redoc_url=None, openapi_url=None)
    q = quellen if quellen is not None else Quellen()

    def ist_heim(org: str) -> bool:
        """pm-claw und Sales gehoeren bis Welle 1c nur der Heim-Marke."""
        return heim is not None and org == heim

    def auftraege_fuer(org: str) -> Auftraege | None:
        """Der Anschluss an Auftraege fuer eine Anfrage von `org`; fuer jede andere Marke als die Heim-Marke
        keiner, als waere er nicht eingerichtet."""
        return auftraege if ist_heim(org) else None

    @app.middleware("http")
    async def koepfe(request: Request, call_next):
        """Sicherheitskoepfe fuer jede Antwort. Die App speichert Antworten nach der Adresse und setzt den
        Kopf der Marke erst danach: `no-store` (wenn die Antwort nichts Eigenes sagt) und `Vary` mit dem
        Kopf der Marke halten die Antwort einer Marke von jeder anderen fern."""
        antwort = await call_next(request)
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        antwort.headers.setdefault("Cache-Control", "no-store")
        vary = [t.strip() for t in antwort.headers.get("Vary", "").split(",") if t.strip()]
        if KOPF_ORGANISATION.lower() not in (t.lower() for t in vary):
            antwort.headers["Vary"] = ", ".join([*vary, KOPF_ORGANISATION])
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

    # Beide Texte sind fest. Warum Firmendaten nicht lesbar sind, schreibt aussteller.py ins Log.
    @app.exception_handler(AusstellerFehlt)
    async def _409_aussteller(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(409, str(fehler))

    @app.exception_handler(AusstellerNichtDa)
    async def _503_aussteller(request: Request, fehler: Exception) -> JSONResponse:
        return _fehler(503, str(fehler))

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

    async def pruefen_sales(request: Request) -> Angemeldet:
        """Angemeldet (sonst 401, 403 oder 503 aus `wer`), dann Sales (sonst 403): Auf die Sales-Wege kommt
        nur der Programm-Schluessel von Sales, kein Mensch und kein anderer Agent."""
        ich = await run_in_threadpool(wer, request)
        if not ich.sales:
            raise _Verboten()
        return ich

    def weg(methode: str, pfad: str, handlung: Handlung, rumpf: type[BaseModel] | None = None,
            status: int = 200, vorab: Callable[..., None] | None = None,
            ) -> Callable[[Callable[..., object]], Callable[..., object]]:
        """Traegt einen Weg ein. Reihenfolge je Anfrage: angemeldet, nicht Sales, darf, bei POST und PUT
        `Content-Type: application/json` (sonst 415), `vorab`, Rumpf (ueber RUMPF_MAX: 413), Speicher.
        `vorab` bekommt `ich` und die Pfad-Parameter und prueft, was vor dem Rumpf feststehen muss.
        Der Weg bekommt `ich`, `jetzt`, die Pfad-Parameter und, wenn es einen gibt, `ein`."""
        async def pruefung(request: Request) -> Angemeldet:
            return await pruefen(request, handlung)
        return _eintragen(methode, pfad, handlung, pruefung, rumpf, status, vorab)

    def sales_weg(methode: str, pfad: str, rumpf: type[BaseModel] | None = None, status: int = 200,
                  abfrage: tuple[str, ...] = ()) -> Callable[[Callable[..., object]], Callable[..., object]]:
        """Wie `weg`, aber fuer Sales: angemeldet, dann Sales (sonst 403, vor 415 und vor dem Rumpf), dann
        dieselbe Reihenfolge. Am Endpunkt steht die Handlung "sales"; die Rechte kennen sie nicht. `abfrage`
        nennt Pflicht-Parameter der Adresse (`?name=`): Jeder muss genau einmal da sein (sonst 422), der Weg
        bekommt ihn als Text unter seinem Namen."""
        return _eintragen(methode, pfad, "sales", pruefen_sales, rumpf, status, None, abfrage)

    def _eintragen(methode: str, pfad: str, handlung: str, pruefung: Callable[[Request], Awaitable[Angemeldet]],
                   rumpf: type[BaseModel] | None, status: int, vorab: Callable[..., None] | None,
                   abfrage: tuple[str, ...] = (),
                   ) -> Callable[[Callable[..., object]], Callable[..., object]]:
        def eintragen(funktion: Callable[..., object]) -> Callable[..., object]:
            async def endpunkt(request: Request) -> Response:
                ich = await pruefung(request)
                if methode in ("POST", "PUT") and not _ist_json(request):
                    return _fehler(415, "Der Rumpf muss JSON sein.")
                werte: dict[str, object] = dict(request.path_params)
                for name in abfrage:
                    genannt = request.query_params.getlist(name)
                    if len(genannt) != 1:
                        return _fehler(422, "Die Anfrage ist ungültig.")
                    werte[name] = genannt[0]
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

    def aussteller_von(ich: Angemeldet) -> Aussteller:
        """Der Aussteller eines Entwurfs, nur nach der Organisation der Anfrage (`ich.org`)."""
        return aussteller_fuer(ich.org, ist_heim(ich.org), ich.anmeldung, firmendaten, aussteller)

    def aussteller_zum_senden(ich: Angemeldet, angebot_id: str) -> Aussteller | None:
        """Der Aussteller, den das Angebot beim Senden festhaelt, geholt vor der Transaktion des Speichers. None,
        wenn es kein Entwurf mehr ist: Dann braucht der Speicher keinen, denn zum Entwurf wird ein Angebot nie
        wieder. Hat ein anderer Aufruf es gesendet oder verworfen, waehrend das Holen scheiterte, gilt ebenso, was
        der Speicher dazu sagt, nicht die Stoerung."""
        if angebot_von(ich, angebot_id).stand != "entwurf":
            return None
        try:
            return aussteller_von(ich)
        except (AusstellerFehlt, AusstellerNichtDa, Abgelehnt):
            if angebot_von(ich, angebot_id).stand != "entwurf":
                return None
            raise

    def blatt_von(ich: Angemeldet, a: Angebot, k: Kunde | None) -> str:
        """Die Druckansicht von `a`; `k` ist sein Kunde (None bei einem Angebot an ein Projekt). Mit Nummer steht
        der festgehaltene Aussteller darauf, ohne festgehaltenen der eingestellte; nach Firmendaten fragt nur ein
        Angebot ohne Nummer (Entwurf und verworfen)."""
        von = aussteller_von(ich) if a.nummer is None else a.aussteller or aussteller
        return angebot_html(a, von, k.rechnungsname if k else "", k.anschrift if k else "")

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
        """Die Druckansicht ist eine eigene Seite, die ein Verweis oeffnet, kein Aufruf aus dem Skript: Gibt es
        keinen Aussteller, ist auch der Satz dazu eine Seite und kein JSON."""
        a = angebot_von(ich, angebot_id)
        status = 200
        try:
            seite = blatt_von(ich, a, kunde_von(ich, a))
        except (AusstellerFehlt, AusstellerNichtDa) as fehler:
            status, seite = 409 if isinstance(fehler, AusstellerFehlt) else 503, hinweis_html(str(fehler))
        return HTMLResponse(seite, status_code=status, headers={"Content-Security-Policy": CSP_DRUCK})

    @weg("GET", "/v1/wartet", "lesen")
    def wartet(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        """Erst die Entwuerfe zum Senden, dann die abgelaufenen ohne Entscheidung, je aeltestes zuerst. Danach
        die Vertraege, deren Weitergabe an Auftraege offen ist, und zuletzt die, die Auftraege abgelehnt hat
        (Entscheidung 16), je aeltester zuerst. Die Vertraege vor den Angeboten gelesen: Das Angebot jedes
        Vertrags steht dann sicher in der Liste."""
        heute = geschaeftstag(jetzt)
        alle_vertraege = speicher.vertraege(ich.org)
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        alle = sorted(speicher.angebote(ich.org), key=lambda a: a.angelegt_am)
        entwuerfe = [("entwurf_senden", a) for a in alle if a.stand == "entwurf"]
        offen = [("entscheidung_offen", a) for a in alle if anzeige_stand(a, heute) == "abgelaufen"]

        def kunde_zu(a: Angebot) -> Kunde | None:
            return None if a.kunde_id is None else nach_id.get(a.kunde_id)

        # Beide Arten sind nie angenommen und haben deshalb nie einen Vertrag.
        eintraege: list[dict[str, object]] = [{"art": art, "angebot": _angebot_bild(a, kunde_zu(a), None, heute)}
                                              for art, a in entwuerfe + offen]
        angebote_nach_id = {a.id: a for a in alle}
        weitergabe: dict[str, list[dict[str, object]]] = {"offen": [], "abgelehnt": []}
        for v in reversed(alle_vertraege):                 # aeltester zuerst
            a = angebote_nach_id.get(v.angebot_id)
            stand = None if a is None else weitergabe_stand(v, a)
            if a is not None and stand in weitergabe:
                weitergabe[stand].append({"art": "weitergabe_" + stand,
                                          "angebot": _angebot_bild(a, kunde_zu(a), v, heute),
                                          "vertrag": _vertrag_bild(v, a)})
        return eintraege + weitergabe["offen"] + weitergabe["abgelehnt"]

    @weg("GET", "/v1/vertraege", "lesen")
    def vertraege(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        """Neuester zuerst. Die Vertraege vor den Angeboten gelesen: Das Angebot jedes Vertrags steht dann
        sicher in der Liste (ein Angebot verschwindet nie)."""
        alle = speicher.vertraege(ich.org)
        angebote_nach_id = {a.id: a for a in speicher.angebote(ich.org)}
        return [_vertrag_bild(v, angebote_nach_id[v.angebot_id]) for v in alle]

    @weg("GET", "/v1/verlauf", "lesen")
    def verlauf(ich: Angemeldet, jetzt: datetime) -> list[dict[str, object]]:
        return [{"zeit": e.zeit.isoformat(), "urheber": e.urheber.name, "urheber_art": e.urheber.art,
                 "art": e.art, "bezug": e.bezug, "alt": e.alt, "neu": e.neu}
                for e in speicher.verlauf(ich.org, VERLAUF_HOECHSTENS)]

    # --- Quellen: pm-claw und Sales, nur lesend, bis Welle 1c nur fuer die Heim-Marke (sonst 404,
    # die Uebersicht der Projekte leer) ----------------------------------------------------------
    @weg("GET", "/v1/quellen/projekte", "lesen")
    def quelle_projekte(ich: Angemeldet, jetzt: datetime) -> dict[str, object]:
        """Die Projekte aus pm-claw, je mit der Zahl der eigenen Angebote nach gespeichertem Stand. Eine
        andere Marke hat hier keine Projekte: Sie bekommt die leere Liste, und pm-claw wird nicht gefragt."""
        if not ist_heim(ich.org):
            return {"projekte": [], "abgeschnitten": False}
        projekte = projekte_auflisten(q.pm)
        angebote: dict[str, dict[str, int]] = {}
        for a in speicher.angebote(ich.org):
            if a.projekt_ref:
                je_stand = angebote.setdefault(a.projekt_ref, {})
                je_stand[a.stand] = je_stand.get(a.stand, 0) + 1
        return {"projekte": [{**p, "angebote": angebote.get(str(p["slug"]), {})}
                             for p in projekte[:PROJEKTE_HOECHSTENS]],
                "abgeschnitten": len(projekte) > PROJEKTE_HOECHSTENS}

    @weg("GET", "/v1/quellen/projekte/{slug}", "lesen")
    def quelle_projekt(ich: Angemeldet, jetzt: datetime, slug: str) -> dict[str, object]:
        if not ist_heim(ich.org):           # eine andere Marke fragt pm-claw nie
            raise NichtGefunden(PROJEKT_FEHLT)
        return projekt_lesen(q.pm, slug)

    @weg("GET", "/v1/quellen/kontakte/{kontakt_ref}", "lesen")
    def quelle_kontakt(ich: Angemeldet, jetzt: datetime, kontakt_ref: str) -> dict[str, object]:
        if not ist_heim(ich.org):           # eine andere Marke fragt Sales nie
            raise NichtGefunden(KONTAKT_FEHLT)
        return kontakt_lesen(q.sales, kontakt_ref)

    @weg("GET", "/v1/quellen/kontakte/{kontakt_ref}/mails", "lesen")
    def quelle_mails(ich: Angemeldet, jetzt: datetime, kontakt_ref: str) -> dict[str, object]:
        if not ist_heim(ich.org):
            raise NichtGefunden(KONTAKT_FEHLT)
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
        die der Mensch gesehen hat; an ein Projekt mit dem Empfaenger, den er eingetragen hat. Dazu haelt das
        Angebot seinen Aussteller fest."""
        von = aussteller_zum_senden(ich, angebot_id)
        a = speicher.angebot_senden(ich.org, angebot_id, ein.version, ein.kunde_version, ich.urheber, jetzt,
                                    ein.empfaenger_name, ein.empfaenger_anschrift, von)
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
        # Der Vertrag steht schon: Laesst sich das Angebot danach nicht lesen, bleibt es 200, und die Weitergabe
        # steht, wie sie am Vertrag steht (offen).
        try:
            a = speicher.angebot(ich.org, v.angebot_id)
        except Gestoert:
            _log.warning("Angebot nach dem Vertrag nicht gelesen: Vertrag %s (Gestoert)", v.id)
            a = None
        return {"vertrag": _vertrag_bild(v, a), "kunde": _kunde_bild(k)}

    @weg("POST", "/v1/angebote/{angebot_id}/verwerfen", "angebot_verwerfen", LeerEin)
    def angebot_verwerfen(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: LeerEin) -> dict[str, object]:
        return voll(ich, speicher.angebot_verwerfen(ich.org, angebot_id, ich.urheber, jetzt), jetzt)

    # --- Weitergabe an Auftraege nachholen (Teil D) ---------------------------------------------
    @weg("POST", "/v1/weitergabe/{vertrag_id}", "weitergabe_nachholen", LeerEin)
    def weitergabe_nachholen(ich: Angemeldet, jetzt: datetime, vertrag_id: str,
                             ein: LeerEin) -> dict[str, object] | Response:
        """Der Knopf „Weitergabe nachholen“: meldet einen Vertrag, dessen Weitergabe offen ist, an Auftraege,
        mit dem Menschen als Urheber. Ein schon weitergegebener kommt unveraendert zurueck, ohne Aufruf.
        Abgelehnt (Endstand) und ohne Projekt ist 409, ebenfalls ohne Aufruf; unbekannt oder fremd 404.
        Ohne Anschluss an Auftraege 503. Was Auftraege antwortet, bildet der Weg selbst ab: eine Ablehnung
        409 mit dem Satz von pm-claw (die andere Nummer ist danach der Endstand; ohne Satz `ERSATZGRUND`; jede
        andere Ablehnung ohne Satz `ABGELEHNT_OHNE_TEXT`, sie bleibt offen),
        nicht erreichbar 503. Der Weg steht nicht unter /v1/vertraege: Die Seiten rufen dort nie etwas
        Schreibendes (Entscheidung 8, Waechter in test_seiten.py).

        Das Angebot kommt ueber `v.angebot_id` aus dem Speicher, nie aus der Anfrage. Liefert der Speicher
        dort keines oder ein anderes, ist er gestoert: 503, gemeldet wird nichts."""
        v = next((x for x in speicher.vertraege(ich.org) if x.id == vertrag_id), None)
        if v is None:
            raise NichtGefunden(VERTRAG_FEHLT)
        a = speicher.angebot(ich.org, v.angebot_id)
        if a is None or a.id != v.angebot_id:
            _log.error("Weitergabe nachholen: Angebot zum Vertrag %s nicht gelesen", v.id)
            return _fehler(503, GESTOERT)
        stand = weitergabe_stand(v, a)
        if stand == "erledigt":
            return {"vertrag": _vertrag_bild(v, a)}
        if stand == "abgelehnt":
            raise Gesperrt(WEITERGABE_ABGELEHNT)
        if stand == "nicht_noetig":
            raise Gesperrt(WEITERGABE_NICHT_NOETIG)
        anschluss = auftraege_fuer(ich.org)
        if anschluss is None:
            return _fehler(503, WEITERGABE_NICHT_EINGERICHTET)
        try:
            v = weitergeben(speicher, anschluss, ich.org, v, a, ich.urheber, jetzt)
        except AuftraegeAbgelehnt as fehler:        # auch die andere Nummer; deren Endstand steht schon fest
            _log.warning("Weitergabe nachholen abgelehnt: Vertrag %s (%s)", v.id, type(fehler).__name__)
            if str(fehler).strip():
                return _fehler(409, f"{WEITERGABE_ABGELEHNT_VON}{fehler}")
            # Ohne Text: die andere Nummer ist der gespeicherte Endstand (`ERSATZGRUND`); jede andere Ablehnung
            # laesst die Weitergabe offen und sagt das neutral.
            if isinstance(fehler, AuftraegeAndereNummer):
                return _fehler(409, f"{WEITERGABE_ABGELEHNT_VON}{ERSATZGRUND}")
            return _fehler(409, ABGELEHNT_OHNE_TEXT)
        except AuftraegeNichtErreichbar:
            _log.warning("Weitergabe nachholen: Auftraege nicht erreichbar, Vertrag %s", v.id)
            return _fehler(503, WEITERGABE_NICHT_ERREICHT)
        return {"vertrag": _vertrag_bild(v, a)}

    # --- Sales: nur der Programm-Schluessel von Sales, nur diese Wege (Teil D) -------------------
    def vorschlag(a: Angebot, kunden: Sequence[Kunde], steuernummer_von: Callable[[str], str]) -> dict[str, object]:
        """Die Rechnungsdaten, die Sales vorausfuellt (Entscheidung 4): steht der Kunde fest, seine (Sales
        zeigt sie nur an); sonst Name und Anschrift aus dem festgeschriebenen Empfaenger und K4 ueber
        `steuernummer_von` (mit dem Zeitbudget der Anfrage)."""
        k = fester_kunde_von(a, kunden)
        if k is not None:
            return {"kunde_steht_fest": True, "rechnungsname": k.rechnungsname, "anschrift": k.anschrift,
                    "steuernummer": k.steuernummer}
        return {"kunde_steht_fest": False, "rechnungsname": a.empfaenger_name, "anschrift": a.empfaenger_anschrift,
                "steuernummer": steuernummer_von(a.projekt_ref)}

    def weitergabe_nach_vertrag(org: str, v: Vertrag, a: Angebot, urheber: Urheber,
                                jetzt: datetime) -> Weitergabe:
        """Die Weitergabe gleich nach der Transaktion des Vertrags, mit demselben Urheber (Entscheidung 6).
        Das Angebot dazu kommt ueber `v.angebot_id` aus dem Speicher, nie aus der Anfrage. Ein Fehler aendert
        die Antwort nie: Er steht mit dem Typnamen im Log, und die Weitergabe heisst, wie sie am Vertrag steht
        (dafuer, und nur dafuer, dient `a`, das Angebot, das der Weg schon gelesen hat)."""
        try:
            zum_vertrag = speicher.angebot(org, v.angebot_id)
            if zum_vertrag is None:                 # kommt nicht vor: der Fremdschluessel haelt das Angebot
                raise NichtGefunden(ANGEBOT_FEHLT)
            return weitergabe_versuchen(speicher, auftraege_fuer(org), org, v, zum_vertrag, urheber, jetzt)
        except Exception as fehler:                 # noqa: BLE001  (der Vertrag gilt, die Antwort bleibt 200)
            _log.warning("Weitergabe nach dem Vertrag nicht versucht: Vertrag %s (%s)", v.id, type(fehler).__name__)
            return weitergabe_stand(v, a) if a.id == v.angebot_id else "offen"

    @sales_weg("GET", "/v1/sales/kontakte/{kontakt_ref}/angebote")
    def sales_angebote(ich: Angemeldet, jetzt: datetime, kontakt_ref: str) -> dict[str, object]:
        """Die Angebote mit Nummer zum Kontakt (Entscheidung 3), neuestes zuerst, ohne Zeilen. Unterschreibbar
        ist ein angenommenes ohne Vertrag; nur dazu gibt es einen Vorschlag fuer die Rechnungsdaten."""
        kontakt = _kontakt_pruefen(kontakt_ref)
        heute = geschaeftstag(jetzt)
        # Vertraege, dann Angebote, dann Kunden: Was spaeter gelesen wird, enthaelt alles, worauf das Fruehere
        # zeigt (der Kunde eines Angebots, das Angebot eines Vertrags).
        vertraege_hier = vertraege_nach_angebot(ich)
        alle = speicher.angebote(ich.org)
        kunden_hier = speicher.kunden(ich.org)
        nach_id = {k.id: k for k in kunden_hier}
        steuernummer_von = _SteuernummerMitFrist(auftraege_fuer(ich.org), K4_BUDGET_S)
        eintraege: list[dict[str, object]] = []
        for a in alle:
            if a.stand not in FESTGESCHRIEBEN or not gehoert_zu_kontakt(a, nach_id, kontakt):
                continue
            v = vertraege_hier.get(a.id)
            unterschreibbar = a.stand == "angenommen" and v is None
            eintraege.append({
                "id": a.id, "nummer": a.nummer, "stand": a.stand, "anzeige_stand": anzeige_stand(a, heute),
                "summe_cent": summe(a.zeilen), "gueltig_bis": _zeit(a.gueltig_bis),
                "gesendet_am": _zeit(a.gesendet_am), "projekt_ref": a.projekt_ref,
                "vertrag": None if v is None else _sales_vertrag_bild(v, weitergabe_stand(v, a)),
                "unterschreibbar": unterschreibbar,
                "vorschlag": vorschlag(a, kunden_hier, steuernummer_von) if unterschreibbar else None,
            })
        return {"angebote": eintraege}

    @sales_weg("POST", "/v1/sales/angebote/{angebot_id}/vertrag", SalesVertragEin)
    def sales_vertrag(ich: Angemeldet, jetzt: datetime, angebot_id: str, ein: SalesVertragEin) -> dict[str, object]:
        """„Vertrag unterschrieben“ aus Sales. Erst Kontakt und `wer` (422), dann Angebot und Kontakt (404,
        fremd wie unbekannt), dann der Speicher wie beim Menschen hier, mit dem Menschen aus Sales als Urheber
        und der Kennung des Sales-Schluessels. Danach die Weitergabe; ihr Ausgang steht in `weitergabe`.
        Zweimal gibt denselben Vertrag zurueck, ohne zweite Meldung."""
        kontakt = _kontakt_pruefen(ein.kontakt_ref)
        name = _wer_pruefen(ein.wer)
        a = speicher.angebot(ich.org, angebot_id)
        # Was Sales nicht sieht (ohne Nummer: Entwurf, verworfen; Entscheidung 3), gibt es hier auch nicht:
        # 404 wie fremd oder unbekannt, nicht 409.
        if (a is None or a.stand not in FESTGESCHRIEBEN
                or not gehoert_zu_kontakt(a, {k.id: k for k in speicher.kunden(ich.org)}, kontakt)):
            raise NichtGefunden(ANGEBOT_FEHLT)
        urheber = Urheber(name, "mensch", ich.urheber.kennung)
        v, k = speicher.vertrag_unterschreiben(ich.org, a.id, ein.rechnungsname, ein.anschrift, ein.mail,
                                               ein.steuernummer, urheber, jetzt)
        weitergabe = weitergabe_nach_vertrag(ich.org, v, a, urheber, jetzt)
        return {"vertrag": _sales_vertrag_bild(v, weitergabe), "nummer": a.nummer or "",
                "kunde": {"rechnungsname": k.rechnungsname}, "weitergabe": weitergabe}

    @sales_weg("GET", "/v1/sales/angebote/{angebot_id}/druck", abfrage=("kontakt_ref",))
    def sales_druck(ich: Angemeldet, jetzt: datetime, angebot_id: str, kontakt_ref: str) -> Response:
        """Das Druck-HTML eines Angebots fuer Sales (Pipeline Teil E), dasselbe Blatt wie `druck`. Erst der
        Kontakt (422), dann Angebot und Kontakt (404, fremd wie unbekannt; Entscheidung 1), dann die Nummer
        (409 ohne: Entwurf und verworfen; Entscheidung 2). `no-store`: Das Blatt traegt Preise."""
        kontakt = _kontakt_pruefen(kontakt_ref)
        a = angebot_von(ich, angebot_id)
        nach_id = {k.id: k for k in speicher.kunden(ich.org)}
        if not gehoert_zu_kontakt(a, nach_id, kontakt):
            raise NichtGefunden(ANGEBOT_FEHLT)
        if a.nummer is None:
            raise Gesperrt(DRUCK_ERST_NACH_SENDEN)
        k = None if a.kunde_id is None else nach_id.get(a.kunde_id)
        return HTMLResponse(blatt_von(ich, a, k), headers={"Content-Security-Policy": CSP_DRUCK,
                                                           "Cache-Control": "no-store"})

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
    uvicorn ohne Zugriffslog (es schriebe Wege und Abfragen mit). Mit pm startet dazu der Nachholer, der
    offene Weitergaben jeder Organisation alle `NACHHOLEN_S` Sekunden an Auftraege meldet. Scheitert der Start
    an den Einstellungen: eine Zeile auf stderr, Rueckgabe 2. Beim Beenden wird erst der Nachholer gehalten,
    dann werden pm-Leser und Pool geschlossen."""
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
    nachholer: Nachholer | None = None
    try:
        # pm ist an, sobald ABRECHNUNG_PM_URL gesetzt ist; dann gibt es auch das Token (einstellungen.py).
        if e.pm_url is not None and e.pm_token is not None:
            pm = PmLeser(e.pm_url, e.pm_token)
        # Sales liest ueber denselben Pool, nur ueber die Lesefunktionen im Schema aus den Einstellungen.
        quellen = Quellen(pm=pm, sales=SalesLeser(pool, e.sales_schema))
        speicher = PgSpeicher(pool)
        # Die Weitergabe an Auftraege spricht ueber denselben pm-Leser wie die Quellen; einen zweiten Client
        # gibt es nicht. Ohne pm keine Weitergabe und kein Nachholer.
        auftraege = None if quellen.pm is None else PmAuftraege(quellen.pm)
        wer = wer_bauen(einlass.Einlass(zugang), e.organisation, e.schluessel, e.sales_kennung)
        # Die Firmendaten kommen von derselben Adresse wie die Auskunft. Ohne sie laesst der Einlass niemanden mit
        # Anmeldung herein; der eigene Schluessel braucht keine.
        firmendaten = ZugangFirmendaten(zugang.adresse) if zugang.adresse else None
        app = app_bauen(speicher, wer, e.aussteller, seiten_offen=False, quellen=quellen, auftraege=auftraege,
                        heim=e.organisation, firmendaten=firmendaten)
        if auftraege is not None:
            # Ohne feste Organisation: jeder Lauf bearbeitet jede Organisation mit Angeboten fuer sich; pm-claw
            # bekommt nur die Vertraege der Heim-Marke.
            anschluss, heim = auftraege, e.organisation
            nachholer = Nachholer(lambda: nachholen_alle(speicher, anschluss, datetime.now(timezone.utc), heim))
            nachholer.start()
        _log.info("Abrechnung startet: %s:%d, Stufe %s, Aufträge %s", e.host, e.port, zugang.stufe,
                  "an" if pm is not None else "aus")
        # Nur an oder aus, nie die Kennung. Aus heisst nicht zu: der Schluessel von Sales ist dann ein
        # gewoehnlicher Agent mit den Rechten jedes Agenten auf den alten Wegen.
        _log.info("Sales-Schlüssel: %s", "an (Kennung gesetzt)" if e.sales_kennung else
                  "aus – ABRECHNUNG_SALES_KENNUNG leer, der Schlüssel von Sales gilt wie jeder Agent")
        uvicorn.run(app, host=e.host, port=e.port, access_log=False, server_header=False)
    finally:
        # Zuerst der Nachholer: Nach `stop` beginnt kein Lauf mehr, ein laufender bekommt noch Pool und pm-Leser.
        if nachholer is not None:
            nachholer.stop()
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

"""Seitenhuelle der eigenen Marketing-Oberflaeche (Stufe A, 24.11.2026).

Rahmen, Fehlerseite, CSRF fuer Formulare, strenge CSP ohne Skript und die Pruefung eines
Bearer-Schluessels. Die App haengt den Schluessel nur an die Adresse dieses Space
(`bearerEnv` in electron-app/external-spaces.js); die Seite selbst sieht ihn nie.

- Schluessel: Env MARKETING_UI_KEY. Fehlt er, ist die Oberflaeche zu (503), nie offen. Ein
  falscher oder fehlender Kopf gibt 401. Der Wert steht nie im Log, nur der Name der Variable.
- CSRF: eine Marke je Schluessel (HMAC), in jedem Formular als Feld `csrf`. Ein POST ohne
  passende Marke oder mit `Sec-Fetch-Site: cross-site` wird abgewiesen (403).
- CSP: `default-src 'none'`, kein Skript; Stil nur aus /oberflaeche/stil.css, Bilder nur von
  hier oder als data:-URL (Logo der Marke). Farbfelder sind SVG-Attribute, keine style-Attribute.
- Sprache: siehe sprache.py. Firma: Cookie `mk_firma`, nur gueltig fuer eine aktive Firma. Legt der Einlass die
  Marke fest (Welle 1b), zaehlt das Cookie nie: dann gilt nur sie, und ohne aktive Zeile fuehrt jede Seite in ihre
  Einrichtung (zustand, fest_pruefen).

Versendet wird hier nichts. Was hinausgeht, entscheidet Sales in seinen Freigaben."""
from __future__ import annotations

import hashlib
import hmac
import html
import logging
import os
import re
import threading
import urllib.parse
from dataclasses import dataclass, field
from datetime import date
from typing import Awaitable, Callable

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, sprache as _sprache
from spaces.zugang import einlass as _einlass_modul

log = logging.getLogger(__name__)

PFAD = "/oberflaeche"
SCHLUESSEL_ENV = "MARKETING_UI_KEY"
COOKIE_FIRMA = "mk_firma"
VORGABE_FIRMA = "vibemind"
COOKIE_JAHR = 365 * 24 * 3600
FORM_MAX = 4096
# media-src 'self' seit Stufe B, Tag 4: Reels und Folgen spielen ueber signierte Adressen dieser Oberflaeche
CSP = ("default-src 'none'; style-src 'self'; img-src 'self' data:; media-src 'self'; form-action 'self'; "
       "frame-ancestors 'none'; base-uri 'none'")
# Nur Seiten mit Vorschau (vorlagen.py): der Rahmen laedt eine Vorschau-Adresse dieser Oberflaeche, sonst nichts
CSP_RAHMEN = CSP + "; frame-src 'self'"
_CSRF_ZWECK = b"marketing-oberflaeche/csrf/v1"
_FARBE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_AKTIV = ' class="aktiv"'

# (Pfad unter PFAD, Textschluessel) in der Reihenfolge des Menues
MENUE = (("/newsletter", "menue_newsletter"), ("/plan", "menue_plan"), ("/marke", "menue_marke"),
         ("/reels", "menue_reels"), ("/podcast", "menue_podcast"), ("/werkbank", "menue_werkbank"))
# Navigation (30.11.): Entwuerfe, Editor und Vorlagen sind Unterseiten des Newsletters, kein eigener Menuepunkt
MENUE_UNTER = {"/entwuerfe": "/newsletter", "/editor": "/newsletter", "/vorlagen": "/newsletter"}

# Welle 1b, Aufgabe 3: die Marke der Anfrage hat keine aktive Zeile in marketing.mandanten
EINRICHTUNG_FEHLT = "Diese Marke ist in Marketing noch nicht eingerichtet."
ABGESCHALTET = "Diese Marke ist in Marketing abgeschaltet."

TEXTE = {
    "de": {
        "space": "Marketing",
        "menue": "Bereiche",
        "menue_newsletter": "Newsletter",
        "menue_plan": "Kampagnenplan",
        "menue_marke": "Marke",
        "menue_reels": "Reels",
        "menue_podcast": "Podcast",
        "menue_werkbank": "Lange Videos",
        "weitere": "Weitere",
        "sprache": "Sprache",
        "firma": "Firma",
        "nur_ansicht": "Überblick über die Newsletter der Firma. Bearbeitet wird im Editor; was hinausgeht, gibt "
                       "Sales frei.",
        "keine_firma": "Es gibt noch keine aktive Firma im Marketing.",
        "zurueck": "Zur Übersicht",
        "f_zu_titel": "Marketing-Oberfläche nicht eingerichtet",
        "f_zu_text": "Auf dem Server fehlt der Schlüssel für diese Oberfläche. Sie bleibt deshalb geschlossen.",
        "f_anmeldung_titel": "Nicht angemeldet",
        "f_anmeldung_text": "Der Schlüssel fehlt oder stimmt nicht. Diese Seite öffnet sich im Marketing-Reiter der App.",
        "f_bereich_titel": "Kein Zugang zu Marketing",
        "f_bereich_text": "Mit dieser Anmeldung gibt es keinen Zugang zum Bereich Marketing.",
        "f_pruefbar_titel": "Anmeldung gerade nicht prüfbar",
        "f_pruefbar_text": "Der Zugangsdienst antwortet nicht. Bitte später neu laden.",
        "f_csrf_titel": "Abgewiesen",
        "f_csrf_text": "Fehlende oder falsche Formularmarke. Bitte die Seite neu laden.",
        "f_eingabe_titel": "Nicht möglich",
        "f_firma_text": "Diese Firma gibt es nicht oder sie ist nicht aktiv.",
        "f_sprache_text": "Diese Sprache gibt es hier nicht.",
        "f_verbunden_titel": "Marketing-Daten nicht verbunden",
        "f_verbunden_text": "Der Zugang zu den Marketing-Daten ist auf dem Server nicht eingerichtet.",
        "f_erreichbar_titel": "Marketing-Daten gerade nicht erreichbar",
        "f_erreichbar_text": "Die Datenbank antwortet nicht. Bitte später neu laden.",
        "f_abgelehnt_text": "Die Marketing-API lehnt die Anfrage ab. Grund: {grund}",
        "f_unbekannt_titel": "Nicht gefunden",
        "f_unbekannt_text": "Diese Seite gibt es nicht.",
        # Welle 1b: die Marke der Anfrage ohne aktive Zeile
        "einrichtung_fehlt": EINRICHTUNG_FEHLT,
        "abgeschaltet": ABGESCHALTET,
        "zur_einrichtung": "Zur Einrichtung",
        "monat_1": "Jan.", "monat_2": "Feb.", "monat_3": "März", "monat_4": "Apr.", "monat_5": "Mai",
        "monat_6": "Juni", "monat_7": "Juli", "monat_8": "Aug.", "monat_9": "Sept.", "monat_10": "Okt.",
        "monat_11": "Nov.", "monat_12": "Dez.",
        "datum": "{tag:02d}.{monat:02d}.{jahr}",
    },
    "en": {
        "space": "Marketing",
        "menue": "Sections",
        "menue_newsletter": "Newsletters",
        "menue_plan": "Campaign plan",
        "menue_marke": "Brand",
        "menue_reels": "Reels",
        "menue_podcast": "Podcast",
        "menue_werkbank": "Long videos",
        "weitere": "More",
        "sprache": "Language",
        "firma": "Company",
        "nur_ansicht": "Overview of the company's newsletters. Editing happens in the editor; Sales approves "
                       "everything that goes out.",
        "keine_firma": "There is no active company in Marketing yet.",
        "zurueck": "Back to overview",
        "f_zu_titel": "Marketing interface not set up",
        "f_zu_text": "The key for this interface is missing on the server, so it stays closed.",
        "f_anmeldung_titel": "Not signed in",
        "f_anmeldung_text": "The key is missing or wrong. This page opens in the app's Marketing tab.",
        "f_bereich_titel": "No access to Marketing",
        "f_bereich_text": "This sign-in has no access to the Marketing section.",
        "f_pruefbar_titel": "Sign-in cannot be checked right now",
        "f_pruefbar_text": "The access service is not responding. Please reload later.",
        "f_csrf_titel": "Rejected",
        "f_csrf_text": "Missing or wrong form token. Please reload the page.",
        "f_eingabe_titel": "Not possible",
        "f_firma_text": "This company does not exist or is not active.",
        "f_sprache_text": "This language is not available here.",
        "f_verbunden_titel": "Marketing data not connected",
        "f_verbunden_text": "Access to the marketing data is not set up on the server.",
        "f_erreichbar_titel": "Marketing data currently unavailable",
        "f_erreichbar_text": "The database is not responding. Please reload later.",
        "f_abgelehnt_text": "The marketing API declined the request. Reason: {grund}",
        "f_unbekannt_titel": "Not found",
        "f_unbekannt_text": "This page does not exist.",
        "einrichtung_fehlt": "This brand has not been set up in Marketing yet.",
        "abgeschaltet": "This brand has been switched off in Marketing.",
        "zur_einrichtung": "Go to the setup",
        "monat_1": "Jan", "monat_2": "Feb", "monat_3": "Mar", "monat_4": "Apr", "monat_5": "May",
        "monat_6": "Jun", "monat_7": "Jul", "monat_8": "Aug", "monat_9": "Sep", "monat_10": "Oct",
        "monat_11": "Nov", "monat_12": "Dec",
        "datum": "{tag} {monatsname} {jahr}",
    },
}

e = html.escape


def t(sprache: str, schluessel: str, **werte) -> str:
    return _sprache.text(TEXTE, sprache, schluessel, **werte)


# --- Schluessel und CSRF -----------------------------------------------------------------------

def _erwartet() -> str:
    return os.environ.get(SCHLUESSEL_ENV, "").strip()


def _schluessel_vergleichen(request: Request) -> int | None:
    """Wie schluessel_pruefen, aber ohne die Zeile fuer einen fehlenden oder falschen Schluessel: auf melden
    und scharf kommt jede Anfrage mit einer Anmeldung hier vorbei, abgelehnt meldet der Einlass."""
    erwartet = _erwartet()
    if not erwartet:
        log.warning("Marketing-Oberflaeche zu: %s ist nicht gesetzt", SCHLUESSEL_ENV)
        return 503
    art, _, wert = (request.headers.get("authorization") or "").strip().partition(" ")
    kandidat = wert.strip()
    # Bytevergleich: compare_digest wirft bei zwei str mit Nicht-ASCII-Zeichen
    if art.lower() != "bearer" or not kandidat or not hmac.compare_digest(
            kandidat.encode("utf-8", errors="replace"), erwartet.encode("utf-8", errors="replace")):
        return 401
    return None


def schluessel_pruefen(request: Request) -> int | None:
    """None, wenn der Bearer-Schluessel passt; sonst 503 (nicht eingerichtet) oder 401."""
    status = _schluessel_vergleichen(request)
    if status == 401:
        log.info("Marketing-Oberflaeche: Schluessel fehlt oder falsch (%s %s)", request.method, request.url.path)
    return status


# --- Einlass: Anmeldung ueber den Zugangsdienst (Stufen aus, melden, scharf) --------------------

EINLASS_DIENST = "marketing"     # VIBEMIND_ZUGANG_STUFE_MARKETING
EINLASS_BEREICH = "marketing"    # der Bereich, den die Auskunft nennen muss
_einlass_stueck: _einlass_modul.Einlass | None = None
_einlass_sperre = threading.Lock()


def einlass_setzen(stueck: _einlass_modul.Einlass | None) -> None:
    """Fuer Tests: ein vorbereitetes Stueck setzen; None laesst das naechste Mal neu aus der Umgebung lesen."""
    global _einlass_stueck
    with _einlass_sperre:
        _einlass_stueck = stueck


def _einlass() -> _einlass_modul.Einlass:
    """Ein Stueck je Prozess, beim ersten Gebrauch aus der Umgebung gelesen."""
    global _einlass_stueck
    with _einlass_sperre:
        if _einlass_stueck is None:
            _einlass_stueck = _einlass_modul.Einlass(
                _einlass_modul.einstellungen_lesen(os.environ, EINLASS_DIENST))
        return _einlass_stueck


def _eingestellt(stueck: _einlass_modul.Einlass) -> str:
    """Die eingestellte Organisation (VIBEMIND_ZUGANG_ORGANISATION); leer gilt die Vorgabe."""
    return stueck.einstellungen.organisation or VORGABE_FIRMA


def _zugang_rechnen(request: Request) -> tuple[int | None, str | None]:
    """(Status, Organisation). Status None = durch; sonst 401, 403 oder 503. Ohne MARKETING_UI_KEY ist die
    Oberflaeche auf jeder Stufe zu (CSRF-Marke und signierte Adressen haengen an ihm), und es geht nichts ins
    Netz. Der feste Schluessel selbst geht nie an den Zugangsdienst.

    Organisation (Welle 1b): die Marke, die der Einlass festlegt, wenn die Anfrage den Kopf KOPF_ORGANISATION
    traegt oder die Stufe scharf ist (einlass.organisation_der_anfrage); dann gilt sie fest und das Cookie nicht.
    Sonst None: die Firma kommt wie bisher aus dem Cookie. Legt der Einlass keine Marke fest, obwohl er eine
    festlegen muss (fremde Marke ohne Erlaubnis, ungueltiger Kopf), ist die Antwort 403, nie still die eingestellte.
    Auf aus fragt der Einlass nie: dort gilt mit Kopf nur die eingestellte Organisation."""
    stueck = _einlass()
    stufe = stueck.einstellungen.stufe
    kopf = request.headers.get(_einlass_modul.KOPF_ORGANISATION)
    if stufe == "aus":
        status = schluessel_pruefen(request)
        if status is not None or kopf is None:
            return status, None
        urteil = stueck.entscheiden(None, EINLASS_BEREICH, alt_erlaubt=True, wert_ist_alt=True)
    else:
        marke = _einlass_modul.organisation_aus(kopf)
        alt = _schluessel_vergleichen(request)
        if alt == 503:
            return alt, None
        if alt is None:
            urteil = stueck.entscheiden(None, EINLASS_BEREICH, alt_erlaubt=True, wert_ist_alt=True,
                                        organisation=marke)
        else:
            urteil = stueck.entscheiden(_einlass_modul.bearer_aus(request.headers.get("authorization")),
                                        EINLASS_BEREICH, alt_erlaubt=False, organisation=marke)
        if not urteil.durch:
            return urteil.status, None
        if kopf is None and stufe != "scharf":
            return None, None
    organisation = _einlass_modul.organisation_der_anfrage(urteil, kopf, _eingestellt(stueck))
    return (None, organisation) if organisation is not None else (403, None)


_ohne_vorab: frozenset = frozenset()


def vorab_auslassen(endpunkte) -> None:
    """Endpunkte, die nie pruefen (Stil, Weiterleitung, signierte Adressen): fuer sie rechnet zugang_vorab
    nichts. Fehlt einer, kostet das nur eine unnoetige Frage; steht einer zu viel darin, rechnet
    zugang_pruefen selbst - offen wird dadurch nichts."""
    global _ohne_vorab
    _ohne_vorab = frozenset(endpunkte)


async def zugang_vorab(request: Request) -> None:
    """Abhaengigkeit des Routers: fragt die Auskunft im Threadpool, damit die Seite nicht die Schleife haelt.
    Das Ergebnis liegt danach an der Anfrage; zugang_pruefen liest es dort."""
    if request.scope.get("endpoint") in _ohne_vorab:
        return
    if _einlass().einstellungen.stufe != "aus":
        request.state.zugang = await run_in_threadpool(_zugang_rechnen, request)


def _zugang(request: Request) -> tuple[int | None, str | None]:
    """(Status, Organisation) wie _zugang_rechnen, je Anfrage einmal gerechnet und an request.state.zugang
    gemerkt. Fehlt das vorab gerechnete Ergebnis (Stufe aus), wird hier gerechnet: nie offen."""
    gemerkt = getattr(request.state, "zugang", None)
    if gemerkt is None:
        gemerkt = request.state.zugang = _zugang_rechnen(request)
    return gemerkt


def zugang_pruefen(request: Request) -> int | None:
    """None, wenn die Anfrage durch darf; sonst der Status."""
    return _zugang(request)[0]


def csrf_marke() -> str:
    """Formularmarke, abgeleitet vom Schluessel: gleich ueber Neustarts, ohne Schluessel leer."""
    erwartet = _erwartet()
    if not erwartet:
        return ""
    return hmac.new(erwartet.encode("utf-8", errors="replace"), _CSRF_ZWECK, hashlib.sha256).hexdigest()


def csrf_ok(request: Request, form) -> bool:
    if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
        return False
    marke, erwartet = str(form.get("csrf") or ""), csrf_marke()
    return bool(erwartet) and hmac.compare_digest(marke.encode("utf-8", errors="replace"), erwartet.encode())


def ziel_ok(ziel: object) -> bool:
    """Nur Ziele dieser Oberflaeche: kein offener Redirect."""
    if not isinstance(ziel, str) or not ziel.startswith(PFAD):
        return False
    rest = ziel[len(PFAD):]
    return ((rest == "" or rest[0] in "/?") and "//" not in ziel and "\\" not in ziel
            and not any(ord(c) < 32 or ord(c) == 127 for c in ziel) and len(ziel) <= 500)


# --- Firma -------------------------------------------------------------------------------------

def aktive(firmen: list[dict]) -> list[dict]:
    return [f for f in firmen if f.get("aktiv")]


def firma_waehlen(cookie: str | None, firmen: list[dict]) -> str | None:
    """Cookie, wenn es eine aktive Firma ist; sonst die Vorgabe, wenn aktiv; sonst die erste aktive."""
    ids = [f["id"] for f in aktive(firmen)]
    if cookie in ids:
        return cookie
    if VORGABE_FIRMA in ids:
        return VORGABE_FIRMA
    return ids[0] if ids else None


@dataclass(frozen=True)
class FirmaWahl:
    """Die Firma einer Anfrage. fest: die Marke kommt aus dem Einlass (Kopf oder Stufe scharf), kein Cookie und kein
    Umschalter. zeile: ihre Zeile aus marketing.mandanten, falls es sie gibt (auch ruhend oder in Einrichtung)."""
    firma: str | None
    fest: bool
    zeile: dict | None


# Stand einer festen Marke (zustand): aktiv; FEHLT = keine Zeile oder eine abgebrochene Einrichtung (die Einrichtung
# mit der Kennung legt an oder setzt fort, Ruling R4); LAEUFT = Einrichtung laeuft; AUS = ruhend ohne Einrichtung.
AKTIV, FEHLT, LAEUFT, AUS = "aktiv", "fehlt", "laeuft", "aus"
# Die Seite, die eine feste Marke ohne aktive Zeile selbst zeigt (Einrichtung); jede andere leitet dorthin um
EINRICHTUNG_SEITE = "/marke"


def zustand(wahl: FirmaWahl) -> str:
    """Stand der Marke der Anfrage. Ohne feste Marke immer AKTIV: dort gilt wie bisher das Cookie gegen die aktiven
    Firmen (keine aktive: die Seite keine_firma)."""
    z = wahl.zeile
    if not wahl.fest or (z is not None and z.get("aktiv") is True):
        return AKTIV
    if z is None or z.get("einrichtung") == "abgebrochen":
        return FEHLT
    return LAEUFT if z.get("einrichtung") == "laeuft" else AUS


def fest(request: Request) -> bool:
    """Legt der Einlass die Marke dieser Anfrage fest (Kopf oder Stufe scharf)? Dann kein Cookie, kein Umschalter,
    keine neue Marke. Lehnt der Zugang ab, ist nichts festgelegt (der Aufrufer zeigt ohnehin dessen Fehlerseite)."""
    return _zugang(request)[1] is not None


def einrichtung_adresse(firma: str) -> str:
    """Die Einrichtungsseite einer Marke (dieselbe Adresse wie marke.einrichtung_adresse)."""
    return f"{PFAD}{EINRICHTUNG_SEITE}?{urllib.parse.urlencode([('einrichtung', firma)])}"


class NichtVorhanden(Exception):
    """Ein Bauer einer Seite nennt etwas, das es fuer die Marke der Anfrage nicht gibt: seiten_route antwortet 404."""


def nicht_vorhanden(sprache: str) -> Response:
    """404 wie eine unbekannte Seite: was einer anderen Marke gehoert, ist fuer die Anfrage nicht vorhanden."""
    return fehlerseite(sprache, 404, t(sprache, "f_unbekannt_titel"), t(sprache, "f_unbekannt_text"))


def abgeschaltet(sprache: str) -> Response:
    """409 mit ABGESCHALTET, ohne Formular und ohne Rueckweg (jede Seite der Marke zeigt dasselbe)."""
    return fehlerseite(sprache, 409, t(sprache, "f_eingabe_titel"), t(sprache, "abgeschaltet"), mit_zurueck=False)


def cookie_firma(request: Request) -> str | None:
    """Das Cookie mk_firma - die einzige Stelle, die es liest. Bei fester Marke zaehlt es nie (None)."""
    return None if fest(request) else request.cookies.get(COOKIE_FIRMA)


def _nutzbar(wahl: FirmaWahl) -> str | None:
    """Die Firma, mit der eine Seite arbeitet. Eine feste Marke ohne aktive Zeile hat keine; nur die Einrichtungsseite
    einer laufenden Einrichtung arbeitet mit ihr (seiten_route)."""
    return wahl.firma if zustand(wahl) == AKTIV else None


async def _firma_wahl(request: Request) -> tuple[FirmaWahl, list[dict]] | Response:
    """Die Firma der Anfrage und die Firmen fuer den Umschalter (bei fest nur die eine Zeile, also kein Umschalter).
    Erst nach zugang_fehler aufrufen; lehnt der Zugang ab, kommt dessen Fehlerseite zurueck."""
    fehler = zugang_fehler(request)
    if fehler is not None:
        return fehler
    organisation = _zugang(request)[1]
    try:
        if organisation is not None:
            zeile = await run_in_threadpool(daten.firma_zeile, organisation)
            return FirmaWahl(organisation, True, zeile), [zeile] if zeile is not None else []
        firmen = await run_in_threadpool(daten.firmen)
    except daten.DatenFehler as f:
        return daten_fehlerseite(sprache_von(request), f)
    firma = firma_waehlen(cookie_firma(request), firmen)
    return FirmaWahl(firma, False, next((f for f in firmen if f["id"] == firma), None)), firmen


firma_und_firmen = _firma_wahl      # oeffentlich fuer Seiten, die einen Kontext selbst bauen (marken_liste)


async def firma_der_anfrage(request: Request) -> FirmaWahl | Response:
    """Die Firma der Anfrage: fest aus dem Einlass, sonst wie bisher aus dem Cookie gegen die aktiven Firmen.
    Bei Ablehnung die Fehlerseite (403 vom Einlass, 503 wenn die Daten fehlen)."""
    wahl = await _firma_wahl(request)
    return wahl if isinstance(wahl, Response) else wahl[0]


def _fremd(wert: object, firma: str | None) -> bool:
    """Nennt ein Wert aus Adresse oder Formular (einrichtung, firma) eine andere Marke als die feste? Leer zaehlt
    nicht (dann gilt, was der Weg ohne Wert tut)."""
    return wert is not None and wert != "" and wert != firma


def fest_pruefen(sprache: str, wahl: FirmaWahl, werte, einrichtungsweg: bool = False) -> Response | None:
    """Fuer eine feste Marke: Absage, wenn ein Formular oder eine Seite nicht mit ihr arbeiten darf; sonst None.
    - `einrichtung` oder `firma` in `werte` (Formularfelder oder Adressparameter) nennt eine andere Marke: 404;
    - abgeschaltet: 409 mit ABGESCHALTET, ohne Formular;
    - ohne aktive Zeile: 409 mit EINRICHTUNG_FEHLT und dem Weg in die Einrichtung - ausser bei laufender
      Einrichtung auf einem Weg der Einrichtung (einrichtungsweg, nur von deren Handlern gesetzt: Vorschlag,
      Unterlagen, Abschluss, Abbruch, Chat der Einrichtung), der sie zugleich nennt (Feld einrichtung = Marke).
      Das Feld allein oeffnet nichts: es kommt vom Client, der Weg nicht."""
    if not wahl.fest:
        return None
    if any(_fremd(werte.get(feld), wahl.firma) for feld in ("einrichtung", "firma")):
        return nicht_vorhanden(sprache)
    z = zustand(wahl)
    if z == AKTIV:
        return None
    if z == AUS:
        return abgeschaltet(sprache)
    if einrichtungsweg and z == LAEUFT and werte.get("einrichtung") == wahl.firma:
        return None
    return fehlerseite(sprache, 409, t(sprache, "f_eingabe_titel"), t(sprache, "einrichtung_fehlt"),
                       ziel=(einrichtung_adresse(str(wahl.firma)), t(sprache, "zur_einrichtung")))


async def firma_fuer_formular(request: Request, sprache: str, form: dict, einrichtungsweg: bool = False
                              ) -> tuple[Response | None, str | None]:
    """Nach _formular (Zugang, CSRF): die Firma, mit der ein POST arbeitet -> (Absage, Firma). Fest: die Marke aus
    dem Einlass nach fest_pruefen; sonst wie bisher das Cookie gegen die aktiven Firmen (keine aktive: Firma None,
    der Aufrufer entscheidet wie bisher). einrichtungsweg: nur die Handler der Einrichtung (fest_pruefen)."""
    wahl = await firma_der_anfrage(request)
    if isinstance(wahl, Response):
        return wahl, None
    absage = fest_pruefen(sprache, wahl, form, einrichtungsweg)
    if absage is not None:
        return absage, None
    return None, wahl.firma


# --- Anzeige-Helfer ----------------------------------------------------------------------------

def datum(sprache: str, roh) -> str:
    """ISO-Datum (auch mit Zeit) als Tagesdatum in der Sprache der Seite; Unlesbares gekuerzt."""
    text = str(roh or "")
    try:
        d = date.fromisoformat(text[:10])
    except ValueError:
        return text[:10]
    return tag(sprache, d)


def tag(sprache: str, d: date) -> str:
    return t(sprache, "datum", tag=d.day, monat=d.month, jahr=d.year, monatsname=t(sprache, f"monat_{d.month}"))


def farbfeld(wert) -> str:
    """Farbfeld als SVG (Attribut statt style, damit die CSP ohne 'unsafe-inline' auskommt)."""
    w = str(wert or "")
    if not _FARBE.fullmatch(w):
        return ""
    return (f'<svg class="farbfeld" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">'
            f'<rect width="18" height="18" rx="3" fill="{w}" stroke="#8888"/></svg>')


def reiter(eintraege: list[tuple[str, str, int | None]], aktiv: str, verweis: Callable[[str], str],
           beschriftung: str) -> str:
    """Reiterleiste aus Verweisen: (schluessel, name, zahl oder None)."""
    teile = []
    for k, name, zahl in eintraege:
        z = f" ({zahl})" if zahl is not None else ""
        an = ' class="aktiv" aria-current="page"' if k == aktiv else ""
        teile.append(f'<a href="{e(verweis(k))}"{an}>{e(name)}{z}</a>')
    return f'<nav class="reiter" aria-label="{e(beschriftung)}">{"".join(teile)}</nav>'


# --- Seiten ------------------------------------------------------------------------------------

@dataclass
class Kontext:
    request: Request
    sprache: str
    firmen: list[dict] = field(default_factory=list)
    firma: str | None = None
    # Welle 1b: die Marke kommt aus dem Einlass (Kopf oder Stufe scharf); dann kein Umschalter, firmen nur die eine
    fest: bool = False
    # Aufgabe 3: Stand der festen Marke (zustand); FEHLT nur auf der Einrichtungsseite (marke.bauen zeigt das Formular)
    zustand: str = AKTIV
    # Stufe B: eine Seite mit Vorschau-Rahmen erlaubt frame-src 'self' (nur fuer sie); hinweis ersetzt "nur Ansicht"
    rahmen: bool = False
    hinweis: str | None = None
    # M2: Seite mit Chat-Leiste (assistent.leiste) - nur sie erlaubt Skript von hier
    skript: bool = False
    # Lange Videos (08.12.): Skript von hier, das selbst nichts abruft (script-src 'self' ohne connect-src)
    skript_still: bool = False
    # Hauptknopf (30.11.): (Text, Adresse, primaer) rechts im Kopf; hoechstens ein primaerer je Seite
    aktionen: list[tuple[str, str, bool]] = field(default_factory=list)
    # Gemeinsamer Chat (08.12.): Seitenbezug, den eine Seite in bauen setzt (sonst gilt der Menuepunkt), und die
    # laufende Einrichtung einer neuen Marke (nur die Markenseite). Die Leiste haengt seite an (assistent.leiste_fuer).
    chat: dict | None = None
    chat_einrichtung: str | None = None
    # Pruefseite (22.12.): fertiges HTML ueber dem Chatfenster (werkbank_karte.karte_html); leer = keine Karte
    chat_karte: str = ""

    def t(self, texte: dict, schluessel: str, **werte) -> str:
        return _sprache.text(texte, self.sprache, schluessel, **werte)

    def datum(self, roh) -> str:
        return datum(self.sprache, roh)

    @property
    def hier(self) -> str:
        url = self.request.url
        return url.path + (f"?{url.query}" if url.query else "")

    def neu_offen(self, schluessel: str) -> str:
        """' open' fuer den Bereich, den ?neu=<schluessel> oeffnet (Knopf im Kopf, ohne Skript)."""
        return " open" if self.request.query_params.get("neu") == schluessel else ""

    def neu_ziel(self, schluessel: str) -> str:
        """Diese Seite mit ?neu=<schluessel>; andere Parameter wie Monat oder Reiter bleiben. Kein Sprungziel:
        die Bereiche stehen direkt unter dem Kopf, ein Sprung schoebe den Kopf aus dem Bild."""
        werte = [(n, w) for n, w in self.request.query_params.multi_items() if n not in ("neu", "angelegt")]
        return f"{self.request.url.path}?{urllib.parse.urlencode(werte + [('neu', schluessel)])}"


def neu_bereich(k: Kontext, schluessel: str, klasse: str = "") -> str:
    """Kopf eines Formular-Bereichs, den ein Knopf im Kopf oeffnet; zu ist er unsichtbar (stil: details.neu)."""
    return (f'<details class="aufklapp neu{(" " + klasse) if klasse else ""}" id="neu-{schluessel}"'
            f'{k.neu_offen(schluessel)}>')


def _koepfe(antwort: Response, sprache: str, csp: str = CSP) -> Response:
    antwort.headers["Content-Security-Policy"] = csp
    antwort.headers["X-Frame-Options"] = "DENY"
    antwort.headers["X-Content-Type-Options"] = "nosniff"
    antwort.headers["Referrer-Policy"] = "no-referrer"
    antwort.headers["Cache-Control"] = "private, no-store"
    antwort.headers["Content-Language"] = sprache
    return antwort


def _dokument(sprache: str, titel: str, kopf: str, rumpf: str) -> str:
    return (f'<!doctype html><html lang="{sprache}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{e(t(sprache, "space"))} – {e(titel)}</title>'
            f'<link rel="stylesheet" href="{PFAD}/stil.css?v={stil_fassung()}"></head>'
            f'<body><div class="rahmen">{kopf}<main>{rumpf}</main></div></body></html>')


def _marke(sprache: str) -> str:
    return (f'<div class="marke"><span class="punkt" aria-hidden="true"></span>'
            f'<span class="marke-name">{e(t(sprache, "space"))}</span></div>')


def _sprach_umschalter(sprache: str, zurueck: str) -> str:
    knoepfe = "".join(
        f'<button type="submit" name="sprache" value="{s}" aria-pressed="{"true" if s == sprache else "false"}"'
        f'{_AKTIV if s == sprache else ""}>{s.upper()}</button>' for s in _sprache.SPRACHEN)
    return (f'<form method="post" action="{PFAD}/sprache" class="umschalter" aria-label="{e(t(sprache, "sprache"))}">'
            f'<input type="hidden" name="csrf" value="{e(csrf_marke())}">'
            f'<input type="hidden" name="zurueck" value="{e(zurueck)}">{knoepfe}</form>')


def _firmen_umschalter(k: Kontext) -> str:
    liste = aktive(k.firmen)
    if k.fest or len(liste) < 2:
        return ""
    knoepfe = "".join(
        f'<button type="submit" name="firma" value="{e(f["id"])}" '
        f'aria-pressed="{"true" if f["id"] == k.firma else "false"}"'
        f'{_AKTIV if f["id"] == k.firma else ""}>{e(str(f.get("name") or f["id"]))}</button>'
        for f in liste)
    return (f'<form method="post" action="{PFAD}/firma" class="umschalter firmen" '
            f'aria-label="{e(t(k.sprache, "firma"))}">'
            f'<span class="beschriftung" aria-hidden="true">{e(t(k.sprache, "firma"))}</span>'
            f'<input type="hidden" name="csrf" value="{e(csrf_marke())}">'
            f'<input type="hidden" name="zurueck" value="{e(k.hier)}">{knoepfe}</form>')


def _aktionen(k: Kontext) -> str:
    """Ein gefuellter Hauptknopf; weitere Wege leise daneben, ab zwei in einem Menue 'Weitere'."""
    if not k.aktionen:
        return ""
    haupt = [(x, z) for x, z, p in k.aktionen if p][:1]
    neben = [(x, z) for x, z, _ in k.aktionen if (x, z) not in haupt]
    teile = [f'<a class="knopf" href="{e(z)}">{e(x)}</a>' for x, z in neben] if len(neben) < 2 else [
        f'<details class="mehr"><summary>{e(t(k.sprache, "weitere"))}</summary><div class="mehr-liste">'
        + "".join(f'<a href="{e(z)}">{e(x)}</a>' for x, z in neben) + '</div></details>']
    teile += [f'<a class="knopf primaer" href="{e(z)}">{e(x)}</a>' for x, z in haupt]
    return f'<div class="aktionen">{"".join(teile)}</div>'


def seite(k: Kontext, aktiv: str, titel: str, rumpf: str) -> Response:
    s = k.sprache
    aktiv = MENUE_UNTER.get(aktiv, aktiv)
    menue = "".join(
        f'<a href="{PFAD}{p}"' + (' class="aktiv" aria-current="page"' if p == aktiv else "")
        + f'>{e(t(s, schluessel))}</a>' for p, schluessel in MENUE)
    # Aufbau wie die Sales-Oberflaeche (Seitenleiste links, Inhalt rechts), Farben aus VibeMind (STIL)
    kopf = (f'<nav class="seite" aria-label="{e(t(s, "menue"))}">{_marke(s)}'
            f'<div class="gruppe menue">{menue}</div>'
            f'<div class="unten">{_sprach_umschalter(s, k.hier)}</div></nav>')
    # Kopfzeile: Titel mit leiser Unterzeile links, Firmenwahl rechts (statt Hinweisbalken auf jeder Seite)
    hinweis = k.hinweis if k.hinweis is not None else t(s, "nur_ansicht")
    inhalt = (f'<header class="kopf"><div class="kopf-text"><h1>{e(titel)}</h1>'
              f'<p class="untertitel">{e(hinweis)}</p></div>'
              f'<div class="kopf-rechts">{_aktionen(k)}{_firmen_umschalter(k)}</div></header>{rumpf}')
    from spaces.marketing.api.oberflaeche import assistent   # im Rumpf: assistent bindet huelle ein
    leiste = assistent.leiste_fuer(k, aktiv) if k.firma else ""   # gemeinsamer Chat (08.12.), setzt k.skript
    if leiste:
        inhalt = (f'<div class="mit-chat{" zu" if assistent.eingeklappt(k) else ""}"><div class="haupt">{inhalt}</div>'
                  f'{leiste}</div>')
    csp = CSP_RAHMEN if k.rahmen else CSP
    if k.skript:
        csp += "; script-src 'self'; connect-src 'self'"
    elif k.skript_still:
        csp += "; script-src 'self'"
    return _koepfe(HTMLResponse(_dokument(s, titel, kopf, inhalt)), s, csp)


def fehlerseite(sprache: str, status: int, titel: str, text: str, mit_zurueck: bool = True,
                ziel: tuple[str, str] | None = None) -> Response:
    zurueck = f'<p><a href="{PFAD}/newsletter">{e(t(sprache, "zurueck"))}</a></p>' if mit_zurueck else ""
    if mit_zurueck and ziel is not None:            # (09.12.) eigener Rueckweg (Adresse, Text), etwa "Alle Marken"
        zurueck = f'<p><a href="{e(ziel[0])}">{e(ziel[1])}</a></p>'
    kopf = f'<nav class="seite" aria-label="{e(t(sprache, "menue"))}">{_marke(sprache)}</nav>'
    rumpf = f'<h1>{e(titel)}</h1><p class="fehler">{e(text)}</p>{zurueck}'
    return _koepfe(HTMLResponse(_dokument(sprache, titel, kopf, rumpf), status_code=status), sprache)


def sprache_von(request: Request) -> str:
    return _sprache.waehlen(request.cookies.get(_sprache.COOKIE), request.headers.get("accept-language"))


def zugang_fehler(request: Request) -> Response | None:
    """Fehlerseite, wenn der Schluessel fehlt oder nicht passt; sonst None."""
    status = zugang_pruefen(request)
    if status is None:
        return None
    s = sprache_von(request)
    if status == 503 and not _erwartet():
        return fehlerseite(s, 503, t(s, "f_zu_titel"), t(s, "f_zu_text"), mit_zurueck=False)
    if status == 503:
        return fehlerseite(s, 503, t(s, "f_pruefbar_titel"), t(s, "f_pruefbar_text"), mit_zurueck=False)
    if status == 403:
        return fehlerseite(s, 403, t(s, "f_bereich_titel"), t(s, "f_bereich_text"), mit_zurueck=False)
    antwort = fehlerseite(s, 401, t(s, "f_anmeldung_titel"), t(s, "f_anmeldung_text"), mit_zurueck=False)
    antwort.headers["WWW-Authenticate"] = 'Bearer realm="marketing"'
    return antwort


def zugang_kurztext(status: int) -> str:
    """Kurzer Grund fuer JSON- und Textwege, wenn zugang_pruefen ablehnt (wie die Fehlerseite, nur knapp)."""
    if status == 403:
        return "Kein Zugang zu Marketing"
    if status == 503:
        return "Anmeldung gerade nicht prüfbar" if _erwartet() else "Marketing-Oberfläche nicht eingerichtet"
    return "Anmeldung fehlt"


def daten_fehlerseite(sprache: str, f: daten.DatenFehler) -> Response:
    if f.art == "nicht_verbunden":
        return fehlerseite(sprache, 503, t(sprache, "f_verbunden_titel"), t(sprache, "f_verbunden_text"))
    if f.art == "abgelehnt":
        return fehlerseite(sprache, 422, t(sprache, "f_eingabe_titel"), t(sprache, "f_abgelehnt_text", grund=f.grund))
    return fehlerseite(sprache, 503, t(sprache, "f_erreichbar_titel"), t(sprache, "f_erreichbar_text"))


Bauer = Callable[[Kontext], Awaitable[tuple[str, str]]]


def _feste_seite(request: Request, sprache: str, wahl: FirmaWahl, aktiv: str) -> Response | None:
    """Vor dem Bauen einer Seite mit fester Marke: ?einrichtung= mit einer anderen Marke ist 404; abgeschaltet ist
    409 ohne Formular; ohne aktive Zeile fuehrt jede Seite in die Einrichtung der Marke (303), ausgenommen die
    Einrichtungsseite selbst (/marke?einrichtung=<Marke>). None: die Seite wird gebaut."""
    if not wahl.fest:
        return None
    ein = request.query_params.get("einrichtung")
    if _fremd(ein, wahl.firma):
        return nicht_vorhanden(sprache)
    z = zustand(wahl)
    if z == AKTIV:
        return None
    if z == AUS:
        return abgeschaltet(sprache)
    if aktiv == EINRICHTUNG_SEITE and ein == wahl.firma:
        return None
    return RedirectResponse(einrichtung_adresse(str(wahl.firma)), status_code=303)


def seiten_route(aktiv: str, bauen: Bauer):
    """Eine lesende Seite: Schluessel, Sprache, Firmenliste, dann der Inhalt des Moduls im Rahmen.
    `bauen` liefert (Titel, HTML-Rumpf) und darf DatenFehler werfen."""
    async def endpunkt(request: Request) -> Response:
        gelesen = await _firma_wahl(request)
        if isinstance(gelesen, Response):
            return gelesen
        wahl, firmen = gelesen
        s = sprache_von(request)
        absage = _feste_seite(request, s, wahl, aktiv)
        if absage is not None:
            return absage
        z = zustand(wahl)
        # die Einrichtungsseite einer laufenden Einrichtung arbeitet mit der Marke (Leiste der Einrichtung)
        firma = wahl.firma if z == LAEUFT else _nutzbar(wahl)
        k = Kontext(request=request, sprache=s, firmen=firmen, firma=firma, fest=wahl.fest, zustand=z)
        try:
            if k.firma is None and z != FEHLT:
                return seite(k, aktiv, t(k.sprache, "space"), f'<p class="leer">{e(t(k.sprache, "keine_firma"))}</p>')
            titel, rumpf = await bauen(k)
        except NichtVorhanden:
            return nicht_vorhanden(k.sprache)
        except daten.DatenFehler as f:
            return daten_fehlerseite(k.sprache, f)
        return seite(k, aktiv, titel, rumpf)
    endpunkt.__name__ = f"oberflaeche_{aktiv.strip('/') or 'start'}"
    return endpunkt


async def _formular(request: Request, grenze: int = FORM_MAX) -> tuple[Response | None, str, dict]:
    """Gemeinsamer Anfang jedes POST: Schluessel, Sprache, Formular, CSRF. grenze: hoechste Formulargroesse
    in Bytes (der Block-Editor braucht mehr als die Umschalter)."""
    fehler = zugang_fehler(request)
    s = sprache_von(request)
    if fehler is not None:
        return fehler, s, {}
    # Kleine urlencodierte Formulare selbst lesen: kein python-multipart auf der VM noetig
    roh = await request.body()
    form = {} if len(roh) > grenze else {
        k: v[0] for k, v in urllib.parse.parse_qs(roh.decode("utf-8", errors="replace"),
                                                  keep_blank_values=True).items()}
    if not csrf_ok(request, form):
        return fehlerseite(s, 403, t(s, "f_csrf_titel"), t(s, "f_csrf_text")), s, {}
    return None, s, form


async def formular_mit_firma(request: Request, grenze: int = FORM_MAX, einrichtungsweg: bool = False
                             ) -> tuple[Response | None, str, dict, str | None]:
    """Wie _formular, dazu die Firma der Anfrage (firma_der_anfrage: fest aus dem Einlass, sonst das Cookie gegen
    die aktiven Firmen). Ohne Firma: Fehlerseite. einrichtungsweg: nur die Handler der Einrichtung (fest_pruefen)."""
    fehler, s, form = await _formular(request, grenze)
    if fehler is not None:
        return fehler, s, form, None
    fehler, firma = await firma_fuer_formular(request, s, form, einrichtungsweg)
    if fehler is not None:
        return fehler, s, form, None
    if firma is None:
        return fehlerseite(s, 422, t(s, "f_eingabe_titel"), t(s, "keine_firma")), s, form, None
    return None, s, form, firma


def abgelehnt(s: str, text: str, ziel: tuple[str, str] | None = None) -> Response:
    return fehlerseite(s, 422, t(s, "f_eingabe_titel"), text, ziel=ziel)


def _zurueck(form: dict) -> str:
    ziel = form.get("zurueck")
    return ziel if ziel_ok(ziel) else f"{PFAD}/newsletter"


async def sprache_setzen(request: Request) -> Response:
    fehler, s, form = await _formular(request)
    if fehler is not None:
        return fehler
    wahl = str(form.get("sprache") or "")
    if wahl not in _sprache.SPRACHEN:
        return fehlerseite(s, 422, t(s, "f_eingabe_titel"), t(s, "f_sprache_text"))
    antwort = RedirectResponse(_zurueck(form), status_code=303)
    antwort.set_cookie(_sprache.COOKIE, wahl, max_age=COOKIE_JAHR, httponly=True, samesite="lax", path=PFAD)
    return antwort


async def firma_setzen(request: Request) -> Response:
    fehler, s, form = await _formular(request)
    if fehler is not None:
        return fehler
    if _zugang(request)[1] is not None:
        # Welle 1b: die Marke legt der Einlass fest; ein Cookie wuerde nichts aendern, darum gibt es den Weg hier nicht
        return fehlerseite(s, 404, t(s, "f_unbekannt_titel"), t(s, "f_unbekannt_text"))
    wahl = str(form.get("firma") or "")
    try:
        firmen = await run_in_threadpool(daten.firmen)
    except daten.DatenFehler as f:
        return daten_fehlerseite(s, f)
    if wahl not in [f["id"] for f in aktive(firmen)]:
        return fehlerseite(s, 422, t(s, "f_eingabe_titel"), t(s, "f_firma_text"))
    antwort = RedirectResponse(_zurueck(form), status_code=303)
    antwort.set_cookie(COOKIE_FIRMA, wahl, max_age=COOKIE_JAHR, httponly=True, samesite="lax", path=PFAD)
    return antwort


# Aufbau wie die Sales-Oberflaeche (Seitenleiste 15rem, Karten mit Radius, Reiter, Statusmarken), Farben aus
# dem VibeMind-Renderer (renderer/styles/base.css) mit dem Akzent des Marketing-Space (0xff7eb6). Immer dunkel
# wie die App. Unter 768 px wird die Seitenleiste zur Zeile oben.
STIL = """
:root { color-scheme: dark;
  --grund: #0a0812; --grund2: #12101e; --balken: #12101e; --flaeche: rgba(24,28,46,.92);
  --flaeche2: rgba(30,27,48,.88); --text: #f0e8ff; --leise: rgba(230,220,245,.65); --still: rgba(200,190,220,.40);
  --akzent-rgb: 255,126,182; --akzent: rgb(var(--akzent-rgb)); --akzent-auf: #0a0812;
  --linie: rgba(var(--akzent-rgb), .22); --linie-leise: rgba(240,232,255,.10);
  --gut: #5eff8a; --warn: #ffc145; --schlecht: #ff5a6e; --info: #6eb8ff; }
* { box-sizing: border-box; }
html, body { overflow-x: hidden; }
body { margin: 0; font: 16px/1.5 "Segoe UI", Tahoma, system-ui, sans-serif; color: var(--text);
  background: linear-gradient(180deg, var(--grund2), var(--grund)) fixed; overflow-wrap: anywhere; }
.rahmen { display: flex; align-items: flex-start; min-height: 100vh; }
nav.seite { width: 15rem; flex: none; background: var(--balken); border-right: 1px solid var(--linie);
  display: flex; flex-direction: column; gap: 1.1rem; padding: 1rem .75rem; position: sticky; top: 0;
  height: 100vh; overflow-y: auto; }
nav.seite .marke { display: flex; align-items: center; gap: .6rem; padding: 0 .5rem; font-weight: 700; }
nav.seite .punkt { width: 1.1rem; height: 1.1rem; border-radius: 50%; background: var(--akzent);
  box-shadow: 0 0 12px rgba(var(--akzent-rgb), .55); }
.gruppe { display: flex; flex-direction: column; gap: .15rem; }
nav.seite a { color: var(--text); text-decoration: none; font-weight: 600; display: flex; align-items: center;
  min-height: 44px; padding: .5rem .7rem; border-radius: 10px; }
nav.seite a:hover { background: rgba(240,232,255,.06); }
/* Ruhiger Look (30.11.): Akzent nur fuer Hauptknoepfe und den aktiven Zustand, nicht als Vollflaeche */
nav.seite a.aktiv { background: rgba(var(--akzent-rgb), .12); color: var(--text);
  box-shadow: inset 3px 0 0 var(--akzent); }
nav.seite .unten { margin-top: auto; padding: 0 .5rem; }
main { flex: 1 1 auto; min-width: 0; max-width: 80rem; padding: 1.4rem 2rem 4rem; }
h1 { font-size: 1.6rem; line-height: 1.25; letter-spacing: -.01em; margin: 0; }
h2 { font-size: .78rem; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; color: var(--leise);
  margin: 2.2rem 0 .7rem; }
h3 { font-size: .95rem; margin: 0 0 6px; }
a { color: var(--akzent); text-decoration: none; } a:hover { text-decoration: underline; }
:focus-visible { outline: 2px solid var(--akzent); outline-offset: 2px; border-radius: 6px; }
.kopf { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: .8rem 1.5rem;
  margin: 0 0 1.4rem; padding-bottom: 1rem; border-bottom: 1px solid var(--linie-leise); }
.kopf-text { min-width: 0; flex: 1 1 20rem; }
/* Hauptknopf (30.11.): ein gefuellter Knopf je Seite oben rechts, weitere Wege leise daneben */
.kopf-rechts { display: flex; flex-direction: column; align-items: flex-end; gap: .6rem; }
.aktionen { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
a.knopf { display: inline-flex; align-items: center; min-height: 40px; padding: 6px 16px; border-radius: 10px;
  font-weight: 600; font-size: .92rem; border: 1px solid var(--linie); color: var(--text); background: transparent; }
a.knopf:hover { text-decoration: none; border-color: var(--akzent); }
a.knopf.primaer { background: var(--akzent); border-color: var(--akzent); color: var(--akzent-auf); }
details.mehr { position: relative; }
details.mehr > summary { cursor: pointer; list-style: none; display: inline-flex; align-items: center; min-height: 40px;
  padding: 6px 14px; border-radius: 10px; font-weight: 600; font-size: .92rem; border: 1px solid var(--linie); }
details.mehr > summary::-webkit-details-marker { display: none; }
details.mehr > summary::after { content: "\\25BE"; margin-left: .45rem; color: var(--leise); }
.mehr-liste { position: absolute; right: 0; top: calc(100% + 6px); z-index: 5; min-width: 15rem; display: flex;
  flex-direction: column; padding: 6px; border: 1px solid var(--linie); border-radius: 12px; background: var(--flaeche); }
.mehr-liste a { padding: 8px 10px; border-radius: 8px; color: var(--text); }
.mehr-liste a:hover { background: var(--flaeche2); text-decoration: none; }
/* Formular-Bereiche, die ein Knopf im Kopf oeffnet: zu sind sie unsichtbar, offen ein eigener Bereich */
details.aufklapp.neu:not([open]) { display: none; }
details.aufklapp.neu[open] { border: 1px solid var(--linie); border-radius: 14px; background: var(--flaeche);
  padding: 12px 16px; margin: 0 0 1.4rem; }
details.aufklapp.neu[open] > summary { border: 0; background: none; padding: 0; }
.karte-titel a { color: var(--text); } .karte-titel a:hover { color: var(--akzent); }
.untertitel { color: var(--leise); font-size: .88rem; margin: .35rem 0 0; max-width: 70ch; }
.umschalter { display: inline-flex; align-items: center; gap: 4px; margin: 0; }
.umschalter button { font: inherit; font-size: .8rem; padding: 3px 11px; border: 1px solid var(--linie-leise);
  border-radius: 999px; background: transparent; color: var(--leise); cursor: pointer; }
.umschalter button:hover { color: var(--text); border-color: var(--linie); }
.umschalter button.aktiv { background: rgba(var(--akzent-rgb), .16); border-color: var(--linie); color: var(--text); }
.firmen { flex-wrap: wrap; } .firmen .beschriftung { font-size: .75rem; color: var(--still); margin-right: 4px;
  text-transform: uppercase; letter-spacing: .08em; }
.hinweis { color: var(--leise); font-size: .9rem; margin: 4px 0 16px; padding: .6rem .9rem;
  border-left: 3px solid var(--linie-leise); background: var(--flaeche2); border-radius: 0 10px 10px 0; }
.fehler { color: var(--schlecht); } .leer, .meta { color: var(--leise); } .meta { font-size: .88rem; }
p.leer { margin: 8px 0 16px; padding: 1.6rem 1rem; text-align: center; border: 1px dashed var(--linie-leise);
  border-radius: 14px; color: var(--still); }
.gesperrt { display: flex; gap: .6rem; align-items: baseline; margin: 6px 0 10px; padding: .7rem .9rem;
  max-width: 720px; border: 1px solid var(--linie-leise); border-radius: 12px; background: var(--flaeche2);
  color: var(--leise); font-size: .88rem; }
.gesperrt::before { content: "\\1F512"; font-size: .9rem; }
.bestellen .gesperrt ~ form fieldset[disabled] { display: none; }
.reiter { display: flex; flex-wrap: wrap; gap: 6px 20px; margin: 1.4rem 0 16px; border-bottom: 1px solid var(--linie-leise); }
.reiter a { text-decoration: none; color: var(--leise); padding: 6px 0; font-weight: 600; font-size: .92rem;
  font-variant-numeric: tabular-nums; border-bottom: 2px solid transparent; margin-bottom: -1px; }
.reiter a:hover { color: var(--text); }
.reiter a.aktiv { color: var(--text); border-bottom-color: var(--akzent); }
.karten { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: .9rem; }
.karte { background: var(--flaeche); border: 1px solid var(--linie-leise); border-radius: 14px; padding: 14px 16px;
  transition: border-color .15s, transform .15s; }
.karte:has(a):hover { border-color: var(--linie); transform: translateY(-1px); }
.karte p { margin: 4px 0; } .karte .titel { font-weight: 600; } .karte .titel a { color: var(--text); }
.karte .titel a:hover { color: var(--akzent); text-decoration: none; }
.karte p:not(.titel):not(.fehler) { font-size: .88rem; color: var(--leise); }
.karte.gewaehlt { border-color: var(--akzent); box-shadow: 0 0 0 1px var(--akzent); }
.chip { display: inline-block; font-size: .72rem; font-weight: 600; line-height: 1.5; padding: 1px 9px;
  border-radius: 999px; border: 1px solid var(--linie-leise); color: var(--leise); vertical-align: middle;
  font-variant-numeric: tabular-nums; }
.chip.gut { color: var(--gut); border-color: rgba(94,255,138,.35); background: rgba(94,255,138,.08); }
.chip.warn { color: var(--warn); border-color: rgba(255,193,69,.35); background: rgba(255,193,69,.08); }
.chip.schlecht { color: var(--schlecht); border-color: rgba(255,90,110,.35); background: rgba(255,90,110,.08); }
.chip.akzent { color: var(--akzent); border-color: var(--linie); background: rgba(var(--akzent-rgb), .08); }
@media (prefers-reduced-motion: reduce) { .karte { transition: none; } .karte:has(a):hover { transform: none; } }
.blaettern { display: flex; gap: 12px; margin: 16px 0; }
.tag { margin: 16px 0; } .tag h3 { color: var(--leise); font-weight: 600; }
.farben { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; }
.farbe { display: inline-flex; gap: 6px; align-items: center; }
.logos { display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0; }
.logos div { padding: 12px; border-radius: 10px; border: 1px solid var(--linie); background: #fff; }
.logos div.dunkel { background: #1a1a1a; }
.logos img { max-height: 64px; max-width: 220px; display: block; }
dl.angaben dt { font-weight: 600; margin-top: 6px; } dl.angaben dd { margin: 0; white-space: pre-wrap; }
pre { white-space: pre-wrap; font: inherit; margin: 6px 0; }
.editor { display: flex; flex-direction: column; gap: 10px; max-width: 720px; margin: 8px 0 16px; }
.editor label { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.editor input[type=text], .editor input[type=url], .editor input[type=number], .editor textarea { font: inherit; font-weight: 400;
  padding: 6px 10px; border: 1px solid var(--linie); border-radius: 10px; background: var(--flaeche2); color: var(--text); }
.editor textarea { resize: vertical; min-height: 6rem; }
.editor fieldset.block { border: 1px solid var(--linie); border-radius: 14px; background: var(--flaeche);
  padding: 10px 14px 12px; margin: 0; display: flex; flex-direction: column; gap: 8px; }
.editor legend { color: var(--leise); font-size: .85rem; font-weight: 700; padding: 0 6px; }
.editor button, .anlegen button { font: inherit; font-weight: 600; padding: 6px 16px; min-height: 40px;
  border-radius: 10px; border: 1px solid var(--akzent); background: var(--akzent); color: var(--akzent-auf); cursor: pointer; }
.erfolg { color: var(--gut); font-weight: 600; }
.rueckmeldungen ul { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 8px; }
.rueckmeldungen li { border-left: 3px solid var(--warn); background: var(--flaeche2); padding: 8px 12px;
  border-radius: 0 10px 10px 0; } .rueckmeldungen li p { margin: 2px 0; }
.vorschau { margin: 8px 0 24px; } .vorschau .reiter { margin-top: 0; }
.vorschau iframe { display: block; width: 100%; max-width: 680px; height: 860px; border: 1px solid var(--linie);
  border-radius: 14px; background: #fff; }
.vorschau iframe.handy { max-width: 400px; height: 760px; }
.anlegen { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 12px 0; }
.anlegen input[type=text] { font: inherit; padding: 6px 10px; min-width: 260px; border: 1px solid var(--linie);
  border-radius: 10px; background: var(--flaeche2); color: var(--text); }
.anlegen button { font: inherit; font-weight: 600; padding: 6px 16px; min-height: 40px; border-radius: 10px;
  border: 1px solid var(--akzent); background: var(--akzent); color: var(--akzent-auf); cursor: pointer; }
.editor select, .editor input[type=date], .anlegen select { font: inherit; font-weight: 400; padding: 6px 10px;
  border: 1px solid var(--linie); border-radius: 10px; background: var(--flaeche2); color: var(--text); }
.editor .zeile { display: flex; flex-wrap: wrap; gap: 10px; } .editor .zeile label { flex: 1 1 10rem; }
.editor ul.stimmen { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.editor ul.stimmen li { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.editor ul.stimmen li span { min-width: 12rem; }
.editor ul.stimmen audio { height: 36px; max-width: 100%; }
.einrichtung-schritte { margin: 6px 0 10px 1.2rem; padding: 0; }
.einrichtung-schritte li { margin: 2px 0; } .einrichtung-schritte li.erledigt { color: var(--leise); }
/* Aufklapper als leiser Knopf mit Plus statt rosa Link mit Dreieck; in Karten bleibt er schlicht */
details.aufklapp { margin: 8px 0; }
details.aufklapp > summary { cursor: pointer; list-style: none; display: inline-flex; align-items: center; gap: .5rem;
  font-weight: 600; font-size: .92rem; color: var(--text); padding: .45rem .9rem; border-radius: 10px;
  border: 1px solid var(--linie-leise); background: var(--flaeche2); }
details.aufklapp > summary::-webkit-details-marker { display: none; }
details.aufklapp > summary::before { content: "+"; color: var(--akzent); font-weight: 700; width: .8em; }
details.aufklapp[open] > summary::before { content: "\\2212"; }
details.aufklapp > summary:hover { border-color: var(--linie); }
details.aufklapp[open] > summary { margin-bottom: 10px; border-color: var(--linie); }
.karte details.aufklapp > summary { padding: 2px 0; border: 0; background: none; font-size: .88rem; color: var(--leise); }
.karte details.aufklapp > summary:hover { color: var(--text); }
.karte .editor { margin: 4px 0 0; } .karte .anlegen { margin: 6px 0 0; }
.anlegen button.leise, .editor button.leise { background: transparent; color: var(--text); border-color: var(--linie); }
table.aenderungen { border-collapse: collapse; width: 100%; max-width: 900px; margin: 6px 0 10px; }
table.aenderungen th, table.aenderungen td { text-align: left; vertical-align: top; padding: 6px 8px;
  border-bottom: 1px solid var(--linie); white-space: pre-wrap; }
table.aenderungen th { color: var(--leise); font-size: .85rem; }
.abspielen { margin: 8px 0 4px; } .abspielen video { display: block; width: 100%; max-width: 270px;
  aspect-ratio: 9 / 16; border-radius: 12px; background: #000; border: 1px solid var(--linie); }
.abspielen video.quadrat { max-width: 360px; aspect-ratio: 1 / 1; }
.abspielen video.quer { max-width: 100%; aspect-ratio: 16 / 9; }
.abspielen audio { display: block; width: 100%; max-width: 480px; }
img.bildchen { display: block; max-width: 160px; max-height: 120px; object-fit: contain; border-radius: 8px;
  border: 1px solid var(--linie); background: var(--flaeche2); }
.galerie { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 10px; margin: 6px 0 16px; }
.galerie figure { margin: 0; display: flex; flex-direction: column; gap: 4px; }
.galerie figcaption { font-size: .8rem; color: var(--leise); overflow-wrap: anywhere; }
.galerie img.bildchen { max-width: 100%; }
.bildwahl { display: flex; flex-direction: column; gap: 4px; font-weight: 400; font-size: .8rem; color: var(--leise);
  overflow-wrap: anywhere; cursor: pointer; } .bildwahl input { align-self: flex-start; }
.bestellen fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 10px; }
.bestellen fieldset[disabled] { opacity: .55; }
ul.geteilt { margin: 4px 0 8px; padding-left: 18px; } ul.geteilt li { margin: 2px 0; }
label.videowahl { display: block; font-weight: 400; } ol.kibilder li { margin: 8px 0; }
.werkbank fieldset.still { border: 0; padding: 0; margin: 0; } .werkbank fieldset[disabled], .werkbank button[disabled] { opacity: .55; }
.werkbank .knoepfe { align-items: center; } .werkbank ol.szenen li { margin: 6px 0; }
.werkbank .lesetext { white-space: pre-wrap; max-width: 72ch; }
.werkbank .kopierfeld { display: flex; flex-direction: column; gap: 4px; font-weight: 600; max-width: 720px; margin: 8px 0; }
.werkbank .kopierfeld textarea, .werkbank > textarea { font: inherit; font-weight: 400; }
.assistent { max-width: 720px; margin: 16px 0 24px; }
ol.verlauf { list-style: none; padding: 0; margin: 8px 0; display: flex; flex-direction: column; gap: 8px; }
ol.verlauf li { border-left: 3px solid var(--akzent); background: var(--flaeche2); padding: 8px 12px;
  border-radius: 0 10px 10px 0; } ol.verlauf li p { margin: 2px 0; } ol.verlauf .frage { font-weight: 600; }
@media (max-width: 767px) {
  .rahmen { display: block; }
  nav.seite { width: auto; height: auto; position: static; flex-direction: row; flex-wrap: wrap; align-items: center;
    gap: .4rem .8rem; border-right: 0; border-bottom: 1px solid var(--linie); }
  nav.seite .gruppe { flex-direction: row; flex-wrap: wrap; }
  nav.seite .unten { margin-top: 0; }
  main { padding: 1rem 16px 3rem; }
}
/* M2: Chat-Leiste rechts mit dem gemeinsamen Chatfenster <vm-chat> (Klassen aus spaces/coding/seite/vm-chat.js) */
.mit-chat { display: grid; grid-template-columns: minmax(0, 1fr) 22rem; gap: 1.2rem; align-items: start; }
.chat-leiste { position: sticky; top: 1rem; }
.vm-chat { display: flex; flex-direction: column; height: calc(100vh - 2rem); min-height: 360px;
  background: var(--flaeche); border: 1px solid var(--linie); border-radius: 14px; overflow: hidden; }
.vm-chat-kopf { padding: 10px 14px; font-size: .85rem; font-weight: 600; color: var(--leise);
  border-bottom: 1px solid var(--linie-leise); }
.vm-chat-leer { padding: 14px; color: var(--still); font-size: .9rem; }
.vm-chat-verlauf { flex: 1; overflow: auto; padding: 6px 14px; margin: 0; list-style: none; }
.vm-chat-paar { padding: 10px 0; border-bottom: 1px solid var(--linie-leise); }
.vm-chat-satz { margin: 0; font: .85rem/1.5 ui-monospace, "Cascadia Code", Consolas, monospace; color: var(--text); }
.vm-chat-antwort { margin: 6px 0 0 6px; padding-left: 12px; border-left: 2px solid var(--linie); }
.vm-chat-text { margin: 0; color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere; font-size: .92rem; }
.vm-chat-marke { display: inline-block; margin-top: 4px; font-size: .78rem; color: var(--leise); }
.vm-chat-marke[data-marke="fertig"] { color: var(--gut); }
.vm-chat-marke[data-marke="fehler"] { color: var(--schlecht); }
.vm-chat-marke[data-marke="rueckfrage"], .vm-chat-marke[data-marke="angenommen"] { color: var(--warn); }
.vm-chat-status { margin: 0; padding: 0 14px 6px; font-size: .8rem; color: var(--warn); }
.vm-chat-status:empty { display: none; }
.vm-chat-eingabe { display: flex; gap: 8px; padding: 10px; border-top: 1px solid var(--linie-leise); }
.vm-chat-eingabe textarea { flex: 1; resize: none; font: inherit; color: var(--text); background: rgba(0,0,0,.35);
  border: 1px solid var(--linie-leise); border-radius: 10px; padding: 8px 10px; }
.vm-chat-eingabe textarea:focus { outline: none; border-color: var(--akzent); }
.vm-chat-eingabe button { font: inherit; color: var(--akzent-auf); background: var(--akzent); cursor: pointer;
  border: 0; border-radius: 10px; padding: 0 14px; }
.vm-chat-eingabe :disabled { opacity: .45; cursor: not-allowed; }
@media (max-width: 1100px) {
  .mit-chat { grid-template-columns: minmax(0, 1fr); }
  .chat-leiste { position: static; }
  .vm-chat { height: 60vh; }
}
/* Loeschen bei Reels und Podcast (cc-mk-loeschen): Rueckfrage in der Karte, Knopf in der Warnfarbe */
details.loeschen .anlegen { display: block; margin: 4px 0 0; }
.anlegen button.gefahr { background: transparent; color: var(--schlecht); border-color: var(--schlecht); }
.anlegen button.gefahr:hover { background: var(--schlecht); color: #fff; }
/* mk-kampagnenplan */
dl.kp-steckbrief { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 18px; max-width: 900px;
  margin: 12px 0 18px; } dl.kp-steckbrief dt { color: var(--leise); font-weight: 600; }
dl.kp-steckbrief dd { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.kp-offen { color: var(--still); font-style: italic; } .kp-beitrag .kp-titel { overflow-wrap: anywhere; }
.kp-knoepfe { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; } .kp-knoepfe .anlegen { margin: 8px 0 0; }
.kp-beitraege { display: flex; flex-direction: column; gap: 8px; max-width: 900px; margin: 0 0 16px; }
.kp-beitrag { background: var(--flaeche); border: 1px solid var(--linie-leise); border-radius: 12px; padding: 10px 14px; }
.kp-beitrag p { margin: 2px 0; } .kp-wann { font-variant-numeric: tabular-nums; color: var(--leise); margin-right: 6px; }
.kp-beitrag .kp-sagt { color: var(--leise); font-size: .9rem; } .kp-beitrag .anlegen { margin: 6px 0 0; }
.kp-beitrag details.aufklapp > summary { padding: 2px 0; border: 0; background: none; font-size: .88rem; color: var(--leise); }
.kp-beitrag.kp-abgesagt { opacity: .5; } .kp-abgesagt .kp-titel { text-decoration: line-through; }
.editor fieldset.kp-wahl { border: 1px solid var(--linie-leise); border-radius: 12px; padding: 8px 12px; margin: 0;
  display: flex; flex-wrap: wrap; gap: 6px 16px; } .editor fieldset.kp-wahl p.meta { flex-basis: 100%; margin: 0; }
.editor fieldset.kp-wahl label { flex-direction: row; align-items: center; gap: 6px; font-weight: 400; }
@media (max-width: 767px) { dl.kp-steckbrief { grid-template-columns: minmax(0, 1fr); } dl.kp-steckbrief dd { margin-bottom: 6px; } }
/* Marke (08.12.): Markenblatt, Gruppen, Liste aller Marken */
section.markenblatt, section.gruppe { display: block; background: var(--flaeche); border: 1px solid var(--linie-leise);
  border-radius: 14px; padding: 14px 18px; margin: 0 0 1rem; }
section.markenblatt { margin-top: 1.4rem; }
section.markenblatt > h2 { margin: 0 0 .7rem; }
.farben-blatt { display: flex; flex-wrap: wrap; gap: 12px 20px; margin: 12px 0; }
.farben-blatt figure { margin: 0; display: flex; flex-direction: column; gap: 6px; font-size: .85rem; }
.farben-blatt figcaption .meta { display: block; font-variant-numeric: tabular-nums; }
svg.farbe-gross { display: block; }
ul.blatt-angaben { list-style: none; padding: 0; margin: 8px 0; } ul.blatt-angaben li { margin: 2px 0; }
section.gruppe > h2 { display: flex; flex-wrap: wrap; align-items: baseline; gap: .6rem; margin: 0 0 .5rem;
  font-size: 1rem; font-weight: 600; text-transform: none; letter-spacing: 0; color: var(--text); }
section.gruppe .stand { font-size: .8rem; font-weight: 600; color: var(--leise); font-variant-numeric: tabular-nums; }
dl.punkte { margin: 0; } dl.punkte dt { font-weight: 600; margin-top: 8px; }
dl.punkte dd { margin: 2px 0 0; color: var(--leise); max-width: 72ch; }
p.offen { margin: 10px 0 0; padding: .5rem .8rem; border-left: 3px solid var(--linie); background: var(--flaeche2);
  border-radius: 0 10px 10px 0; font-size: .9rem; color: var(--leise); }
details.aufklapp.recht { margin: 4px 0 0; }
p.vorhanden { margin: 0 0 6px; font-size: .88rem; color: var(--leise); }
p.von-hand { margin: 10px 0 0; }
a.knopf.leise { min-height: 32px; padding: 3px 12px; font-size: .85rem; color: var(--leise);
  border-color: var(--linie-leise); }
a.knopf.leise:hover { color: var(--text); border-color: var(--linie); }
section.gruppe .editor { margin: 6px 0 0; }
.editor p.knoepfe { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.marke-reiter .reiter { margin-top: 0; }
section.neue-marke { margin: 0 0 1.2rem; } section.neue-marke > h2 { margin: 0 0 .4rem; }
.neue-marke .anlegen input[type=url] { font: inherit; padding: 6px 10px; min-width: 260px; border: 1px solid var(--linie);
  border-radius: 10px; background: var(--flaeche2); color: var(--text); }
ul.marken-liste { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: .7rem; }
.marke-zeile p.titel { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; }
.marke-aktionen { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 8px; }
.marke-aktionen .anlegen { margin: 0; }
.marke-aktionen .anlegen button { background: transparent; color: var(--text); border-color: var(--linie); }
.marke-aktionen .anlegen button:hover { border-color: var(--akzent); }
.marke-aktionen .anlegen button.leise { min-height: 32px; padding: 3px 12px; font-size: .85rem; color: var(--leise);
  border-color: var(--linie-leise); }
.marke-aktionen .anlegen button.leise:hover { color: var(--text); border-color: var(--linie); }
a.knopf.leise.gefahr { color: var(--schlecht); border-color: rgba(255,90,110,.35); }
a.knopf.leise.gefahr:hover { color: var(--schlecht); border-color: var(--schlecht); }
section.marke-loeschen { display: block; background: var(--flaeche); border: 1px solid var(--linie-leise);
  border-radius: 14px; padding: 14px 18px; margin: 0 0 1rem; max-width: 72ch; }
section.marke-loeschen > h2 { margin: 0 0 .6rem; }
ul.loeschen-liste { margin: 4px 0 10px; padding-left: 18px; } ul.loeschen-liste li { margin: 2px 0; }
.marke-loeschen .anlegen label { display: flex; flex-direction: column; gap: 6px; flex-basis: 100%; }
p.fortschritt { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem; margin: 6px 0 8px; font-weight: 600;
  font-variant-numeric: tabular-nums; }
p.fortschritt .balken svg { display: block; } p.fortschritt .balken-grund { fill: var(--linie); }
p.fortschritt .balken-voll { fill: var(--akzent); }
.einrichtung .einrichtung-schritte { list-style: none; margin-left: 0; }
.einrichtung .einrichtung-schritte li.offen { color: var(--text); }
p.loeschen-absage { color: var(--schlecht); font-weight: 600; margin: 10px 0 6px; }
section.unterlagen h3 { margin: 1.1rem 0 .3rem; font-size: .95rem; }
section.unterlagen > .anlegen { margin: 8px 0 4px; }
ul.unterlagen-liste { list-style: none; padding: 0; margin: 10px 0; display: flex; flex-direction: column; gap: .6rem; }
ul.unterlagen-liste li { border-top: 1px solid var(--linie-leise); padding-top: .6rem; }
ul.unterlagen-liste p.titel { margin: 0; font-weight: 600; overflow-wrap: anywhere; }
ul.unterlagen-liste p.meta { margin: 2px 0 0; } ul.unterlagen-liste .marke-aktionen { margin-top: 6px; }
/* Figuren dieser Marke (Video-Abschnitt): wie die Stimmenliste eine Zeile mit 12px Abstand, Kaestchen und Text
   nebeneinander, der Satz zu den Videos einer Person auf eigener Zeile */
ul.unterlagen-liste li.figur .marke-aktionen { gap: 12px; }
ul.unterlagen-liste li.figur .anlegen label { display: flex; align-items: center; gap: 6px; font-weight: 400; }
ul.unterlagen-liste li.figur .marke-aktionen p.meta { flex-basis: 100%; margin: 0; }
section.unterlagen .editor input[type=file] { font: inherit; font-weight: 400; width: 100%; max-width: 100%;
  box-sizing: border-box; padding: 14px 10px; border: 1px dashed var(--linie); border-radius: 10px;
  background: var(--flaeche2); color: var(--text); }
section.unterlagen .editor textarea { width: 100%; box-sizing: border-box; }
.neue-marke fieldset.neu-unterlagen { flex-basis: 100%; display: flex; flex-direction: column; gap: 8px; margin: 4px 0 0;
  padding: 10px 14px; border: 1px solid var(--linie-leise); border-radius: 10px; min-width: 0; }
.neue-marke fieldset.neu-unterlagen legend { font-weight: 600; padding: 0 4px; }
.neue-marke fieldset.neu-unterlagen p.meta { margin: 0; }
.neue-marke fieldset.neu-unterlagen label { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.neue-marke fieldset.neu-unterlagen input[type=file], .neue-marke fieldset.neu-unterlagen textarea { font: inherit;
  font-weight: 400; width: 100%; box-sizing: border-box; padding: 10px; border: 1px solid var(--linie);
  border-radius: 10px; background: var(--flaeche2); color: var(--text); }
.neue-marke fieldset.neu-unterlagen input[type=file] { border-style: dashed; }
.neue-marke fieldset.neu-unterlagen textarea { resize: vertical; min-height: 5rem; }
/* --- Lange Videos: Pruefseite (08.12.) --- */
/* body ohne overflow-x: sonst ist body ein Scroll-Container und position: sticky greift nie (html schneidet weiter) */
body:has(.pruefen) { overflow-x: visible; }
.pruefen .zurueck { margin: 0 0 1rem; font-size: .9rem; }
.pruefen ol.ablauf { list-style: none; display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 .6rem; padding: 0;
  counter-reset: schritt; }
.pruefen ol.ablauf li { flex: 1 1 9rem; position: relative; display: flex; flex-direction: column; gap: 1px;
  padding: 9px 12px 9px 2.7rem; border: 1px solid var(--linie-leise); border-radius: 12px; background: var(--flaeche2);
  counter-increment: schritt; }
.pruefen ol.ablauf li::before { content: counter(schritt); position: absolute; left: 11px; top: 50%;
  transform: translateY(-50%); width: 1.5rem; height: 1.5rem; display: grid; place-items: center; border-radius: 50%;
  border: 1px solid var(--linie-leise); color: var(--leise); font-size: .78rem; font-weight: 700; }
.pruefen ol.ablauf .schritt { font-weight: 600; font-size: .92rem; }
.pruefen ol.ablauf .zustand { font-size: .8rem; color: var(--leise); font-variant-numeric: tabular-nums; }
.pruefen ol.ablauf li.fertig::before { content: "\\2713"; color: var(--gut); border-color: rgba(94,255,138,.35);
  background: rgba(94,255,138,.08); }
.pruefen ol.ablauf li.fertig .zustand { color: var(--gut); }
.pruefen ol.ablauf li.wartet { border-color: var(--akzent); background: rgba(var(--akzent-rgb), .08); }
.pruefen ol.ablauf li.wartet::before { border-color: var(--akzent); background: var(--akzent);
  color: var(--akzent-auf); }
.pruefen ol.ablauf li.wartet .zustand { color: var(--akzent); font-weight: 600; }
.pruefen ol.ablauf li.laeuft::before { border-color: var(--info); color: var(--info); }
.pruefen ol.ablauf li.laeuft .zustand { color: var(--info); }
.pruefen ol.ablauf li.spaeter { opacity: .6; }
.pruefen .ablauf-satz { margin: 0 0 1.2rem; color: var(--leise); font-size: .92rem; }
.pruefen .flaeche { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1rem; align-items: start; }
.pruefen .buehne { position: sticky; top: 0; z-index: 2; padding: 8px 0; background: var(--grund2); }
.pruefen .spieler { display: flex; flex-direction: column; gap: 8px; }
.pruefen .spieler video { display: block; width: 100%; aspect-ratio: 16 / 9; max-height: 26vh; border-radius: 14px;
  border: 1px solid var(--linie); background: #000; }
.pruefen .platzhalter { aspect-ratio: 16 / 9; max-height: 26vh; display: flex; flex-direction: column;
  justify-content: center; align-items: center; gap: 4px; padding: 1rem 1.4rem; text-align: center;
  border: 1px dashed var(--linie); border-radius: 14px; background: var(--flaeche2); color: var(--leise); }
.pruefen .platzhalter p { margin: 0; max-width: 42ch; }
.pruefen .platzhalter-titel { color: var(--text); font-weight: 600; }
.pruefen .spur { display: flex; gap: 3px; }
.pruefen .spur span { flex: 1 1 0; min-width: 0; height: 22px; display: grid; place-items: center; overflow: hidden;
  border-radius: 5px; background: rgba(var(--akzent-rgb), .18); color: var(--leise); font-size: .68rem;
  font-weight: 600; font-variant-numeric: tabular-nums; }
.pruefen .spur span.ohne { background: transparent; border: 1px dashed var(--linie-leise); color: var(--still); }
.pruefen .spur span.laeuft { background: var(--akzent); color: var(--akzent-auf); }
.pruefen .spieler .lauf { margin: 0; color: var(--akzent); font-size: .85rem; font-weight: 600; }
.pruefen .spieler .fehler { margin: 0; font-size: .88rem; }
.pruefen ol.szenen { list-style: none; display: flex; flex-direction: column; gap: 10px; margin: 0; padding: 0; }
.pruefen ol.szenen li.szene { margin: 0; padding: 12px 16px 14px; border: 1px solid var(--linie-leise);
  border-radius: 14px; background: var(--flaeche); scroll-margin-top: 1rem;
  transition: border-color .15s, box-shadow .15s; }
.pruefen ol.szenen li.szene:target { border-color: var(--linie); }
.pruefen ol.szenen li.szene.laeuft { border-color: var(--akzent);
  box-shadow: 0 0 0 1px var(--akzent), 0 0 18px rgba(var(--akzent-rgb), .18); }
.pruefen .szene-kopf { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 10px; }
.pruefen .szene-kopf .meta { font-size: .8rem; }
.pruefen button.sprung { min-height: 44px; padding: 6px 0; border: 0; background: none; color: var(--text);
  font: inherit; font-size: 1rem; font-weight: 700; text-align: left; cursor: pointer; }
.pruefen button.sprung:hover:not([disabled]) { color: var(--akzent); }
.pruefen button.sprung[disabled] { cursor: default; opacity: 1; }
.pruefen li.szene .lesetext { margin: 4px 0 8px; font-size: 1.02rem; line-height: 1.6; }
.pruefen li.szene .vermerk { margin: 0 0 6px; }
.pruefen .clip-zeile, .pruefen .kein-clip { margin: 4px 0; font-size: .88rem; }
.pruefen .erzeugen-fehler { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; margin: 4px 0 8px; }
.pruefen .erzeugen-fehler p { margin: 0; }
.pruefen details.gliederung { margin: 0 0 10px; padding: 4px 16px; border: 1px solid var(--linie-leise);
  border-radius: 14px; background: var(--flaeche); }
.pruefen details.gliederung[open] { padding-bottom: 14px; }
.pruefen details.gliederung h2 { margin: .8rem 0 .4rem; }
.pruefen details > summary { cursor: pointer; list-style: none; display: inline-flex; align-items: center; gap: .45rem;
  min-height: 40px; padding: 4px 0; border: 0; border-radius: 6px; background: none; color: var(--leise);
  font-size: .88rem; font-weight: 600; }
.pruefen details > summary::-webkit-details-marker { display: none; }
.pruefen details > summary::before { content: "+"; width: .8em; color: var(--akzent); font-weight: 700; }
.pruefen details > summary::after { content: none; }
.pruefen details[open] > summary::before { content: "\\2212"; }
.pruefen details > summary:hover { color: var(--text); }
.pruefen details.gliederung > summary { min-height: 44px; color: var(--text); font-size: 1rem; font-weight: 700; }
.pruefen details.mehr h3 { margin: 10px 0 4px; color: var(--leise); font-size: .85rem; }
.pruefen details.mehr ul, .pruefen details.mehr ol { margin: 0 0 6px; padding-left: 1.2rem; font-size: .9rem; }
.pruefen label.wunsch, .pruefen details.selbst label { display: flex; flex-direction: column; gap: 4px;
  color: var(--leise); font-size: .85rem; font-weight: 600; }
.pruefen textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--linie); border-radius: 10px;
  background: var(--flaeche2); color: var(--text); font: inherit; font-size: .95rem; font-weight: 400;
  resize: vertical; }
.pruefen details.selbst p.meta { margin: 6px 0 0; font-size: .82rem; }
.pruefen button[type=submit] { min-height: 44px; padding: 8px 20px; border: 1px solid var(--akzent);
  border-radius: 10px; background: var(--akzent); color: var(--akzent-auf); font: inherit; font-size: .95rem;
  font-weight: 600; cursor: pointer; }
.pruefen button[type=submit].leise { border-color: var(--linie); background: transparent; color: var(--text); }
.pruefen button[type=submit].leise:hover:not([disabled]) { border-color: var(--akzent); }
.pruefen button[type=submit][disabled] { cursor: not-allowed; }
.pruefen .abgabe-fuss { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin-top: 14px;
  padding: 12px 16px; border: 1px solid var(--linie); border-radius: 14px; background: var(--balken); }
.pruefen .abgabe-fuss .knoepfe { display: flex; flex-wrap: wrap; gap: 8px; }
.pruefen .abgabe-fuss .knoepfe button[value=verbessern] { order: -1; }
.pruefen li.szene .meldung { margin: 0 0 8px; color: var(--gut); font-weight: 600; }
.pruefen .abgabe-fuss > p.meta { flex: 1 1 100%; margin: 0; font-size: .8rem; }
.pruefen .abgabe-fuss > p.anhalten { color: var(--warn); }
.pruefen .fertig-video { margin-top: 1.6rem; }
@media (min-width: 900px) {
  .pruefen .flaeche { grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 1.6rem; }
  .pruefen .buehne { top: 1rem; padding: 0; background: none; }
  .pruefen .spieler video, .pruefen .platzhalter { max-height: none; }
  .pruefen .abgabe-fuss { position: sticky; bottom: 0; z-index: 1; box-shadow: 0 -10px 24px rgba(10,8,18,.6); }
}
@media (prefers-reduced-motion: reduce) { .pruefen ol.szenen li.szene { transition: none; } }
/* Skript (Task 4): Abschnitte der Spur mit Ziel sind anklickbar; schmal deckt der Player den Schein der laufenden
   Szene ab, und ein Sprung oder Mitrollen laesst die Szene unter dem klebenden Player sichtbar */
.pruefen .spur span:not(.ohne) { cursor: pointer; }
@media (max-width: 899px) {
  .pruefen .buehne { margin: 0 -1rem; padding: 8px 1rem; }
  .pruefen ol.szenen li.szene { scroll-margin-top: calc(26vh + 5rem); }
}
/* Uebersicht (Task 5): je Karte eine Bildflaeche 16:9 oben (Video oder Platzhalter, gleich hoch); die ganze Karte
   bleibt ein Link, das Video faengt keinen Klick. Schmal eine Spalte, breit zwei oder drei. */
.werkbank .karten { grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 1rem; }
.werkbank .karten > a.karte { display: flex; flex-direction: column; overflow: hidden; color: var(--text);
  text-decoration: none; }
.werkbank .karten > a.karte:hover { border-color: var(--linie); text-decoration: none; }
.werkbank .karten > a.karte:focus-visible { outline: 2px solid var(--akzent); outline-offset: 2px; }
.werkbank .vorschau { aspect-ratio: 16 / 9; margin: -14px -16px 10px; overflow: hidden; background: var(--flaeche2);
  border-bottom: 1px solid var(--linie-leise); }
.werkbank .vorschau video { display: block; width: 100%; height: 100%; object-fit: cover; background: #000;
  pointer-events: none; }
.werkbank .vorschau .platzhalter { height: 100%; display: flex; flex-direction: column; justify-content: center;
  align-items: center; gap: 4px; padding: .8rem 1rem; text-align: center; }
.werkbank .vorschau .platzhalter p { margin: 0; max-width: 34ch; }
.werkbank .vorschau p.platzhalter-titel { color: var(--text); font-size: .95rem; font-weight: 600; }
/* Abschluss 09.12.: breit klebt der Fuss (gut 12rem hoch); was der Browser (Fokus, auch die Schreibmarke eines
   Textfelds) oder das Skript (Szene) ins Bild holt, bleibt darueber. Die Seite scrollt in html (body ohne overflow-x,
   s. o.), darum dort der Innenabstand. Am Ende der Liste steht der Fuss ohnehin unter der letzten Szene. */
@media (min-width: 900px) {
  html:has(.pruefen) { scroll-padding-bottom: 16rem; }
}
/* Ergebnisseite der Abgabe (werkbank_abgabe._ergebnis): je Stelle eine Karte, Kopierfelder wie die Felder der
   Pruefseite, die Beschriftung darueber */
.werkbank.ergebnis { max-width: 48rem; }
.werkbank.ergebnis h1 { margin: 0 0 .8rem; }
.werkbank.ergebnis .posten { margin: 14px 0; padding: 12px 16px 14px; border: 1px solid var(--linie-leise);
  border-radius: 14px; background: var(--flaeche); }
.werkbank.ergebnis .posten h2 { margin: 0 0 6px; }
.werkbank.ergebnis .posten p { margin: 4px 0; }
.werkbank.ergebnis .kopierfeld { display: flex; flex-direction: column; gap: 4px; max-width: none; margin: 10px 0 0;
  color: var(--leise); font-size: .85rem; font-weight: 600; }
.werkbank.ergebnis .kopierfeld textarea { width: 100%; min-height: 6rem; padding: 8px 10px;
  border: 1px solid var(--linie); border-radius: 10px; background: var(--flaeche2); color: var(--text); font: inherit;
  font-size: 1rem; font-weight: 400; line-height: 1.5; resize: vertical; }
/* Gemeinsame Chat-Leiste (08.12.): auf jeder Seite mit Firma. Eingeklappt (Cookie mk_chat=zu) bleibt ein schmaler
   Streifen mit dem Knopf und einem Punkt, wenn eine Antwort laeuft oder neu ist. Etikett und Einrueckung je Runde. */
.chat-leiste { display: flex; flex-direction: column; gap: 6px; }
.chat-klappe { align-self: flex-end; display: inline-flex; align-items: center; justify-content: center; gap: 4px;
  width: 2.6rem; min-height: 2.2rem; padding: 0; font: inherit; font-weight: 700; color: var(--leise); cursor: pointer;
  background: var(--flaeche2); border: 1px solid var(--linie-leise); border-radius: 10px; }
.chat-klappe:hover { color: var(--text); border-color: var(--linie); }
.chat-klappe::before { content: "\\00BB"; }
.mit-chat.zu { grid-template-columns: minmax(0, 1fr) 2.6rem; }
.mit-chat.zu .chat-klappe::before { content: "\\00AB"; }
.mit-chat.zu vm-chat { display: none; }
.chat-punkt { width: .55rem; height: .55rem; border-radius: 50%; background: var(--akzent);
  box-shadow: 0 0 8px rgba(var(--akzent-rgb), .6); }
.chat-punkt[hidden] { display: none; }
.mk-etikett { display: inline-block; margin: 0 6px 2px 0; padding: 0 7px; border-radius: 999px; font-size: .7rem;
  font-weight: 600; line-height: 1.6; color: var(--still); border: 1px solid var(--linie-leise); vertical-align: middle; }
.mk-kind { margin-left: 14px; padding-left: 10px; border-left: 2px solid var(--linie-leise); }
/* Klappe (2.2rem) und Abstand (6px) stehen ueber dem Fenster: die Leiste passt so ganz ins Fenster */
.mit-chat .vm-chat { height: calc(100vh - 2rem - 2.2rem - 6px); }
@media (max-width: 1100px) { .mit-chat .vm-chat { height: 60vh; } }
@media (max-width: 767px) {
  .mit-chat, .mit-chat.zu { grid-template-columns: minmax(0, 1fr); }
  .chat-leiste { position: static; }
  .chat-klappe { align-self: flex-start; }
}
/* Knopf "In ... ansehen" (button.vm-chat-knopf in div.vm-chat-antwort, vor span.vm-chat-marke): ein leiser Knopf
   der Oberflaeche, nur kleiner, mit Abstand zur Marke. Etikett vor dem Satz in der Schrift der Oberflaeche, nicht in
   der Monospace von p.vm-chat-satz. */
.vm-chat-knopf { display: inline-flex; align-items: center; margin: 6px 8px 0 0; padding: 3px 11px; font: inherit;
  font-size: .8rem; font-weight: 600; color: var(--text); background: transparent; border: 1px solid var(--linie);
  border-radius: 10px; cursor: pointer; }
.vm-chat-knopf:hover { border-color: var(--akzent); }
.vm-chat-knopf:disabled { opacity: .45; cursor: not-allowed; }
.vm-chat-satz .mk-etikett { font-family: "Segoe UI", Tahoma, system-ui, sans-serif; }
/* Ganze Breite (Stufe 2, 09.12.): ab 1101 px fuellt eine Seite mit Leiste das Fenster, die Leiste steht am rechten
   Rand und waechst mit (22 bis 36rem); eingeklappt bleibt 2.6rem (.mit-chat.zu ist spezifischer). Nur in dieser
   Abfrage, sonst ueberschriebe main:has() das Polster der 767-px-Abfrage und die Videohoehe die 26vh schmal. Seiten
   ohne Leiste behalten 80rem. Das Video waechst mit der Spalte, aber nie ueber das Fenster hinaus. */
@media (min-width: 1101px) {
  main:has(> .mit-chat) { max-width: none; padding-right: 1rem; }
  .mit-chat { grid-template-columns: minmax(0, 1fr) clamp(22rem, 25vw, 36rem); }
  .mit-chat > .haupt { max-width: 120rem; }
  .pruefen .spieler video { max-height: calc(100vh - 8rem); }
}
/* Szenentitel kleiner und hoechstens zwei Zeilen (Zeile 1.5em, Polster 2x6px; border-box); min-height 44px bleibt
   (Ziel fuer Finger). Chromium klemmt die Zeilen eines <button> nicht, darum die Hoehe. Die Maske hat feste
   Stopps: sie blendet nur das untere Stueck der zweiten Zeile (und was von einer dritten ins Polster ragt) aus, ein
   einzeiliger Titel (1.5em + 12px) bleibt ganz deckend. Die Maske zaehlt nur die Deckung (black = deckend), sie malt
   keine Farbe. Mit Fokus ohne Maske, sonst schnitte sie den Fokusrahmen ab, der ausserhalb des Knopfs liegt. */
.pruefen button.sprung { font-size: .95rem; font-weight: 600; text-align: left; max-height: calc(3em + 12px);
  overflow: hidden;
  -webkit-mask-image: linear-gradient(to bottom, black calc(1.8em + 12px), transparent calc(3em + 12px));
  mask-image: linear-gradient(to bottom, black calc(1.8em + 12px), transparent calc(3em + 12px)); }
.pruefen button.sprung:focus-visible { -webkit-mask-image: none; mask-image: none; }
/* Kasten der laufenden Szene (Brief 8): nur mit fertigem Video und Skript (.kasten-an an der Wurzel). Unter dem Video
   steht der Rumpf der laufenden Szene, rechts bleibt von jeder Szene der Kopf zum Springen. Breit klebt die Buehne mit
   dem Kasten und rollt in sich, das Video wird dafuer niedriger; schmal klebt sie nicht, sonst deckte sie alles zu. */
.pruefen .kasten { margin-top: 10px; padding: 10px 16px 14px; border: 1px solid var(--akzent); border-radius: 14px;
  background: var(--flaeche); }
.pruefen .kasten h2 { margin: 0; color: var(--leise); font-size: .8rem; font-weight: 600; }
.pruefen .kasten .kasten-kopf { margin: 2px 0 6px; font-weight: 700; font-variant-numeric: tabular-nums; }
.pruefen .kasten .kasten-rumpf .lesetext { margin: 4px 0 8px; font-size: 1.02rem; line-height: 1.6; }
.pruefen .kasten .kasten-rumpf .vermerk { margin: 0 0 6px; }
.pruefen .kasten-start { margin-left: auto; font-size: .8rem; font-variant-numeric: tabular-nums; }
.pruefen .kasten-notiert[hidden] { display: none; }
.pruefen [data-gespeichert][hidden] { display: none; }
.pruefen .neu-gespeichert { margin: 4px 0 0; color: var(--warn); white-space: pre-wrap; overflow-wrap: anywhere; }
.pruefen.kasten-an ol.szenen .kasten-rumpf { display: none; }
.pruefen.kasten-an .spieler .lauf { display: none; }
@media (min-width: 900px) {
  .pruefen.kasten-an .buehne { max-height: calc(100vh - 2rem); overflow-y: auto; }
  .pruefen.kasten-an .spieler video { max-height: 50vh; }
}
@media (max-width: 899px) { .pruefen.kasten-an .buehne { position: static; } }
/* Merkzettel (Stufe 2): Vorschlaege und geltende Eintraege je Firma, Knoepfe wie "Alle Marken". Der Verweis unter der
   Leiste ist 1.5rem hoch (Zeilenhoehe) plus der Abstand der Leiste (6px); ab 1101 px zieht das Fenster beides ab, damit
   die Leiste weiter ganz ins Fenster passt. Eingeklappt verschwindet der Verweis mit dem Fenster. */
ul.merkzettel-liste { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: .7rem; }
ul.merkzettel-liste p.titel { white-space: pre-wrap; }
.merkzettel-aktionen { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 8px; }
.merkzettel-aktionen .anlegen { margin: 0; }
section.merkzettel .editor textarea { min-height: 4.5rem; }
.chat-merkzettel { align-self: flex-start; font-size: .85rem; font-weight: 600; line-height: 1.5rem; }
.mit-chat.zu .chat-merkzettel { display: none; }
@media (min-width: 1101px) {
  .mit-chat .chat-leiste:has(> .chat-merkzettel) .vm-chat { height: calc(100vh - 2rem - 2.2rem - 6px - 1.5rem - 6px); }
}
/* Karte "Vorgemerkt" (Pruefseite) zwischen Klappe und Chatfenster. Hoechstens 40vh hoch, und nur ihre Zeilen
   rollen: Titel, Saetze und Knopf bleiben zu sehen (die Rem-Werte sind ihr Platz in niedrigen Fenstern). Solange
   sie zu sehen ist, hat ab 1101 px die Leiste die feste Hoehe, und das Fenster nimmt, was die Karte laesst; ist das
   Browserfenster zu niedrig fuer beide, rollt die ganze Leiste, und der Satz im leeren Chat weicht dem Eingabefeld. */
.chat-karte { display: flex; flex-direction: column; flex: none; max-height: max(40vh, 16rem); overflow-y: auto;
  padding: 10px 14px 12px; font-size: .92rem; background: var(--flaeche); border: 1px solid var(--akzent);
  border-radius: 14px; }
.chat-karte:has(> .karte-grenze:not([hidden])) { max-height: max(40vh, 20rem); }
.chat-karte > * { flex: none; }
.chat-karte[hidden], .mit-chat.zu .chat-karte { display: none; }
.chat-karte h2 { margin: 0 0 6px; font-size: .95rem; }
.chat-karte p { margin: 6px 0 0; }
.chat-karte p:empty, .chat-karte p[hidden] { display: none; }
.chat-karte .karte-zeilen { flex: 0 1 auto; min-height: 3rem; overflow-y: auto; list-style: none; margin: 0;
  padding: 0; }
.chat-karte .karte-zeilen:empty { display: none; }
.chat-karte .karte-zeilen li { padding: 6px 0; border-bottom: 1px solid var(--linie-leise); white-space: pre-wrap;
  overflow-wrap: anywhere; }
.chat-karte .karte-zeilen strong { display: block; }
.chat-karte .karte-kosten, .chat-karte .karte-grenze, .chat-karte .karte-meldung { color: var(--warn); }
.chat-karte .karte-ja { align-self: flex-start; margin-top: 8px; font: inherit; font-weight: 600; padding: 6px 14px;
  color: var(--akzent-auf); background: var(--akzent); border: 0; border-radius: 10px; cursor: pointer; }
.chat-karte .karte-ja:disabled, .chat-karte .karte-ja[aria-disabled] { opacity: .45; cursor: not-allowed; }
@media (min-width: 1101px) {
  .mit-chat:not(.zu) .chat-leiste:has(> .chat-karte:not([hidden])) { height: calc(100vh - 2rem); overflow-y: auto; }
  .mit-chat .chat-leiste:has(> .chat-karte:not([hidden])) .vm-chat { flex: 1 1 0; height: auto; min-height: 14rem; }
  .mit-chat .chat-leiste:has(> .chat-karte:not([hidden])) .vm-chat-leer { min-height: 0; overflow-y: auto; }
}
"""


def stil_fassung() -> str:
    """Kurze Pruefsumme des Stils fuer die Adresse: neuer Stil = neue Adresse, der Cache (1 h) haelt nichts Altes."""
    return hashlib.sha256(STIL.encode("utf-8")).hexdigest()[:10]


async def stil(request: Request) -> Response:
    # Ohne Schluessel: das Stylesheet verraet nichts, und so bleibt auch die Fehlerseite gestaltet.
    return Response(STIL, media_type="text/css; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})

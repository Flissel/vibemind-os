"""Browser-Brücke am PC: der Dienst, der Befehle der Zentrale annimmt, am PC bestätigen lässt und ausführt.

Aufbau wie ``pc_suche.py`` (nur Standardbibliothek): lauscht nur auf der Tailnet-Adresse des PCs (Port 8159) und
beantwortet nur Anfragen der VM mit passender Kopfzeile ``X-PC-Browser-Key`` (Schlüssel aus dem Tresor,
``ROWBOAT_PC_BROWSER_KEY``). ``POST /befehle`` mit ``{"befehle": [...], "zweck": "..."}`` läuft so: Befehle
einordnen (``pcb_befehle``), Ziele von ``goto`` auflösen, am PC bestätigen lassen (``pcb_erlaubnis``), im eigenen
Arbeits-Tab über den Kindprozess ausführen (``pcb_kind``), Ergebnisse ausblenden und kürzen. Immer nur ein Aufruf
zugleich. Das Log nennt je Aufruf nur Zahl, Klassen, Rechnernamen und Ausgang, nie Befehle, Zweck oder Ergebnisse.

Läuft Chrome nicht, startet die Brücke ihn nach der Bestätigung selbst und schließt ihn nach Ruhe wieder, nach den
vier Regeln in ``pcb_chrome`` (nur einen selbst gestarteten, nur ohne Tabs des Betreibers, nur über die Fenster).

Als Datei starten (nicht per ``-m``: ``spaces/rowboat/__init__.py`` bricht den Paket-Import ab):
    pythonw spaces/rowboat/pc_browser/pc_browser.py --log <VIBEMIND_ROOT>/logs/rowboat/pc_browser.log
Aufgabe anlegen: ``pc_browser_aufgabe.ps1 -Install`` (nur nach Betreiber-OK).
"""
from __future__ import annotations

import argparse
import functools
import hmac
import ipaddress
import json
import logging
import os
import socket
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

_HIER = Path(__file__).resolve().parent
if str(_HIER) not in sys.path:
    sys.path.insert(0, str(_HIER))
# Nachbar ``pc_suche`` nur lesend: Vorgaben für Adresse und Absender, Zugriff auf den Tresor.
if str(_HIER.parent / "pc_suche") not in sys.path:
    sys.path.append(str(_HIER.parent / "pc_suche"))

import pc_suche  # noqa: E402
import pcb_chrome  # noqa: E402
from pcb_befehle import (  # noqa: E402
    KLASSEN,
    MAX_AUFRUF_ZEICHEN,
    MAX_ERGEBNIS_ZEICHEN,
    Abgelehnt,
    Befehl,
    ausblenden,
    einordnen,
    ip_ist_lokal,
    kuerzen,
    ort_aus_adresse,
)
from pcb_chrome import Chrome  # noqa: E402
from pcb_erlaubnis import Erlaubnis, einstellung_handeln, fragen_im_prozess  # noqa: E402
from pcb_kind import Kind, KindFehler  # noqa: E402
from pcb_werkzeug import (  # noqa: E402
    ABFRAGE,
    ARGUMENT,
    PROGRAMM_BEFEHLE,
    PROGRAMM_SCHALTER,
    TAB_NEU,
    VERSION,
    WERKZEUG,
    fehler_art,
    fremde_tabs,
    hintergrund_fassung,
    kind_befehl,
    stand,
    tab_nummer,
)

PORT = 8159
KOPFZEILE = "X-PC-Browser-Key"
TRESOR_NAME = "PC_BROWSER_KEY"
# Fristen: Rowboat bricht einen MCP-Aufruf nach 60 s ab, die Weiterleitung der Zentrale wartet 55 s. Darum hat jeder
# Aufruf hier EINE Frist von 50 s ab Eintritt in ``Dienst.ausfuehren``; jede Namensauflösung und jeder Befehl bekommt
# höchstens den Rest. Das Fenster (30 s) samt Nachlauf (5 s) und eine Auflösung (5 s) lassen davon noch 10 s übrig.
AUFRUF_BUDGET_S = 50.0
BEFEHL_ZEITLIMIT_S = 20.0
AUFLOESEN_ZEITLIMIT_S = 5.0
# Frist für die Abfrage des Orts VOR der Bestätigung: kurz, damit dem Fenster und den Befehlen die Zeit bleibt.
VORAB_ZEITLIMIT_S = 5.0
# 10 Befehle zu 2000 Zeichen und 200 Zeichen Zweck brauchen als JSON mit ``\uXXXX``-Schreibung rund 121 300 Bytes.
MAX_KOERPER = 130_000
HANDLER_TIMEOUT_S = 15     # Lese-Zeitlimit je Verbindung (langsame oder hängende Absender)
# Werkzeugname, Argument, der Befehl für den eigenen Tab und die Abfrage des Stands kommen aus ``pcb_werkzeug``:
# dort steht alles, was am Programm selbst abgelesen ist.
LEERER_TAB = "about:blank"
# So lange liest die Brücke die Version des Hintergrundprozesses erneut, bevor sie „nicht prüfbar“ meldet.
FASSUNG_WARTEN_S = 1.0
# Chrome selbst starten (Entwurf, Nachtrag „Schritt 3“). Gemessen am PC: vom Start bis zur verbundenen Erweiterung
# rund 4 s. Nach einem eigenen Start versucht die Brücke ``TAB_NEU`` im Abstand von ``CHROME_PAUSE_S`` erneut, bis
# ``CHROME_WARTEN_S`` seit dem Start um sind oder vom Aufruf weniger als ``CHROME_REST_S`` bleiben.
CHROME_WARTEN_S = 25.0
CHROME_PAUSE_S = 1.0
CHROME_REST_S = 8.0
# So lange nach einem eigenen Start heißt „kein Browser“ auch in einem späteren Aufruf: Chrome startet noch.
CHROME_NACHLAUF_S = 60.0

# Ungelesene Körper werden bis zu dieser Größe verworfen, damit Windows die Verbindung nicht per RST abbricht.
_VERWERFEN_HOECHSTENS = 4 * MAX_KOERPER

_BESCHAEFTIGT = "Der Browser ist beschäftigt – gleich noch einmal versuchen."
_NICHT_EINGERICHTET = "Browser MCP ist am PC nicht eingerichtet."
_ADRESSE_NICHT_ERLAUBT = "Diese Adresse ist über die Brücke nicht erlaubt."
_CHROME_NICHT_VERBUNDEN = "Chrome am PC ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden."
_CHROME_STARTET = "Chrome startet gerade am PC. Den Aufruf gleich noch einmal senden."
_ZEIT_UM = "Die Zeit für diesen Aufruf ist um. Weniger Befehle in einen Aufruf legen."
_TAB_GEWECHSELT = "Der Arbeits-Tab der Brücke ist nicht mehr der aktuelle Tab. Den Aufruf mit goto neu senden."
_TAB_GESCHLOSSEN = "Der Arbeits-Tab ist geschlossen worden. Den Aufruf mit goto neu senden."
_PAUSIERT = "Browser MCP ist am PC pausiert. Der Betreiber muss in der Erweiterung auf „Resume“ klicken."
_VERSION = "Erweiterung und Browser-Werkzeug am PC passen nicht zusammen. Das richtet der Betreiber am PC."
_ANDERE_FASSUNG = ("Am PC läuft das Browser-Werkzeug in einer anderen Fassung als der geprüften; ein anderes "
                   "Programm hat es gestartet. Das richtet der Betreiber am PC.")
_FASSUNG_UNKLAR = ("Am PC lässt sich nicht prüfen, in welcher Fassung das Browser-Werkzeug läuft. Das richtet der "
                   "Betreiber am PC.")
_DIALOG = ("Die Seite hat ein Dialogfenster geöffnet; solange es offen ist, lässt sich dort nichts lesen. Der "
           "nächste Aufruf arbeitet in einem neuen Tab.")
_UNLESBAR = {"ok": False, "meldung": "Anfrage nicht lesbar"}

log = logging.getLogger("pc_browser")


@dataclass(frozen=True)
class Einstellungen:
    host: str
    vm_ip: str
    port: int = PORT


def einstellungen_vorgabe() -> Einstellungen:
    """Adresse des PCs und Absender (VM) wie bei der PC-Suche."""
    nachbar = pc_suche.Einstellungen(wurzeln=())
    return Einstellungen(host=nachbar.host, vm_ip=nachbar.vm_ip)


def adressen_von(rechner: str) -> list[str]:
    """IP-Adressen von ``rechner`` als Text, ohne Doppelte und ohne Zonen-Anhang ``%…``."""
    adressen = [str(info[4][0]).split("%", 1)[0] for info in socket.getaddrinfo(rechner, None)]
    return list(dict.fromkeys(adressen))


def _aus(art: str, meldung: str, **weiter: Any) -> dict:
    return {"ok": False, "art": art, "meldung": meldung, **weiter}


def _anderer_rechner(rechner: str) -> str:
    return (f"Der Arbeits-Tab steht jetzt auf einem anderen Rechner: {rechner}. Um dort zu lesen, einen neuen "
            "Aufruf ohne goto senden (zum Beispiel snapshot); der Betreiber bestätigt ihn am PC.")


def _kopplung(code: str | None) -> str:
    mitte = f"; dort muss der Code {code} stehen" if code else ""
    return ("Die Erweiterung im Chrome am PC wartet auf die Freigabe. Der Betreiber klickt in ihrem Fenster auf "
            f"„Allow“{mitte}. Danach noch einmal aufrufen.")


def _ist_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _ergebnisse(gelesen: list[tuple[Befehl, str]]) -> list[dict]:
    """Ausblenden, dann je Befehl auf ``MAX_ERGEBNIS_ZEICHEN`` kürzen und die Summe auf ``MAX_AUFRUF_ZEICHEN``."""
    rest = MAX_AUFRUF_ZEICHEN
    aus: list[dict] = []
    for befehl, roh in gelesen:
        text, abgeschnitten = kuerzen(ausblenden(roh), MAX_ERGEBNIS_ZEICHEN)
        if len(text) > rest:
            text, _ = kuerzen(text, rest)
            abgeschnitten = True
        rest -= len(text)
        aus.append({"befehl": befehl.text, "text": text, "abgeschnitten": abgeschnitten})
    return aus


_LOG_WOERTER = frozenset(KLASSEN) | frozenset(PROGRAMM_BEFEHLE)
_LOG_SCHALTER = frozenset(PROGRAMM_SCHALTER)


def _log_grund(e: Abgelehnt) -> str:
    """Woran die Prüfung der Befehle scheiterte, für das Log: nur Wörter aus festen Listen, nie Text des Aufrufers.

    Befehlswörter und Schalter stammen vom Agenten und können alles enthalten. Ins Log kommt ein Wort nur, wenn es
    ein Befehl oder Schalter des Programms ist; sonst steht dort „anderes Wort“ oder „anderem Schalter“. Scheitert
    der Aufruf nicht an einem Befehl (Form, Zweck), steht dort „Form“.
    """
    if e.wort is None:
        return "Form"
    wort = e.wort if e.wort in _LOG_WOERTER else "anderes Wort"
    if e.zusatz is None:
        return wort
    if e.zusatz in KLASSEN:
        return f"{wort} mit {e.zusatz}"
    schalter = e.zusatz.split("=", 1)[0]
    return f"{wort} mit {schalter}" if schalter in _LOG_SCHALTER else f"{wort} mit anderem Schalter"


class _ZeitUm(Exception):
    """Die Frist des Aufrufs ist vor dem nächsten Schritt abgelaufen; der Schritt wird nicht mehr gesendet."""


class _ChromeStartet(Exception):
    """Die Brücke hat Chrome gestartet, aber die Erweiterung hat sich in der Zeit des Aufrufs nicht verbunden."""


def _wecker_vorgabe(sekunden: float, fn: Callable[[], None]) -> threading.Timer:
    """Ruft ``fn`` nach ``sekunden`` in einem eigenen Daemon-Thread; ``cancel()`` verwirft ihn."""
    wecker = threading.Timer(sekunden, fn)
    wecker.daemon = True
    wecker.start()
    return wecker


class Dienst:
    """Führt Aufrufe aus, immer nur einen zugleich; hält fest, ob der eigene Arbeits-Tab offen ist.

    Vor dem ersten Befehl eines Aufrufs und nach jedem Befehl fragt der Dienst das Programm, welcher Tab der
    aktuelle ist und auf welcher Adresse er steht. Kein Befehl geht hinaus, wenn der aktuelle Tab nicht der ist,
    den der Dienst selbst geöffnet hat (auch kein ``goto``: es würde einen Tab des Betreibers umlenken). Ein
    Ergebnis geht nur zurück, wenn der Tab auf einem Rechner steht, den dieser Aufruf dem Betreiber gezeigt hat
    (die ``goto``-Ziele und, wenn der Aufruf nicht mit ``goto`` beginnt, der zuletzt bekannte Ort). Ein leerer Tab
    ist immer in Ordnung. Sonst endet der Aufruf dort; der neue Ort geht an die Erlaubnis-Stelle, damit der
    nächste Aufruf ihn am PC zeigt.

    Grenze: Zwischen zwei Abfragen kann der Betreiber dem Programm einen seiner Tabs übergeben; der nächste Befehl
    dieses Aufrufs liefe dann dort, sein Ergebnis bliebe aber zurück (die Abfrage danach sieht den fremden Tab).

    Mit ``chrome`` startet der Dienst Chrome, wenn keiner läuft: erst nach der Bestätigung, die das sagt. Hat er
    Chrome selbst gestartet, stellt er nach jedem Aufruf einen Wecker auf die Ruhezeit; läuft er ab, schließt er
    Chrome, wenn darin kein Tab des Betreibers liegt, und gibt ihn sonst auf. Ohne ``chrome`` ist alles wie zuvor.
    """

    def __init__(self, *, erlaubnis: Erlaubnis, kind: Kind | None, log: logging.Logger,
                 befehl_zeitlimit_s: float = BEFEHL_ZEITLIMIT_S,
                 aufloesen: Callable[[str], list[str]] | None = None,
                 aufloesen_zeitlimit_s: float = AUFLOESEN_ZEITLIMIT_S,
                 fassung: Callable[[], str | None] | None = None,
                 uhr: Callable[[], float] = time.monotonic,
                 chrome: Chrome | None = None,
                 schlafen: Callable[[float], None] = time.sleep,
                 wecker: Callable[[float, Callable[[], None]], Any] | None = None) -> None:
        self._erlaubnis = erlaubnis
        self._kind = kind
        self._log = log
        self._befehl_zeitlimit_s = befehl_zeitlimit_s
        self._aufloesen = aufloesen or adressen_von
        self._aufloesen_zeitlimit_s = aufloesen_zeitlimit_s
        self._uhr = uhr
        self._chrome = chrome
        self._schlafen = schlafen
        self._wecker_stellen = wecker or _wecker_vorgabe
        # Der Ruhe-Wecker: ``_wecker_nr`` wächst mit jedem Verwerfen; ein Wecker mit alter Nummer tut nichts.
        self._wecker_sperre = threading.Lock()
        self._wecker: Any = None
        self._wecker_nr = 0
        self._sperre = threading.Lock()
        # Liest die Version des laufenden Hintergrundprozesses des Programms; ``None`` als Rückgabe: unbekannt.
        self._fassung = fassung
        self._tab_offen = False
        self._tab_start = 0      # ``kind.starts`` der Instanz, in der der Arbeits-Tab offen ist
        self._tab_nr: int | None = None   # Nummer des Arbeits-Tabs laut Antwort auf ``TAB_NEU``
        self._ort: str | None = None      # Rechner, den die Erlaubnis-Stelle zuletzt als Ort des Tabs kennt
        self._seit_tab_neu = 0   # Befehle, die seit ``TAB_NEU`` an das Kind gingen

    @property
    def eingerichtet(self) -> bool:
        return self._kind is not None

    def ausfuehren(self, befehle: object, zweck: object) -> dict:
        """Führt einen Aufruf aus; jeder Ausstieg ist ``{"ok": False, "art": …, "meldung": …}``.

        Erfolg: ``{"ok": True, "ergebnisse": [{"befehl", "text", "abgeschnitten"}, …], "abgeschnitten": …}``. Das
        obere ``abgeschnitten`` ist wahr, sobald irgendein Text gekürzt wurde, je Befehl oder wegen der Summe.
        Der ganze Aufruf hat höchstens ``AUFRUF_BUDGET_S`` ab hier; ist die Zeit vor einem Schritt um, endet er mit
        ``art`` ``zeit_um`` und den bis dahin gelesenen Ergebnissen.
        """
        ende = self._uhr() + AUFRUF_BUDGET_S
        anzahl = len(befehle) if isinstance(befehle, list) else 0
        # Regel 1: nie zwei Aufrufe zugleich, auch nicht, während einer am Fenster wartet (nie zwei Fenster).
        if not self._sperre.acquire(blocking=False):
            self._protokollieren(anzahl, [], "beschaeftigt")
            return _aus("beschaeftigt", _BESCHAEFTIGT)
        eingeordnet: list[Befehl] = []
        grund: list[str] = []    # höchstens ein Eintrag: woran die Prüfung der Befehle scheiterte
        try:
            ergebnis = self._ablauf(befehle, zweck, eingeordnet, ende, grund)
        except Exception as e:  # noqa: BLE001 - nur der Typ, nie Inhalte
            self._tab_unbekannt()
            ergebnis = _aus("fehler", f"Interner Fehler im Dienst: {type(e).__name__}.")
        finally:
            self._ruhe_nachstellen()
            self._sperre.release()
        self._protokollieren(anzahl, eingeordnet, "erlaubt" if ergebnis["ok"] else ergebnis["art"], grund)
        return ergebnis

    def stoppen(self) -> None:
        # Der Wecker geht; ein selbst gestarteter Chrome bleibt beim Stoppen der Brücke offen.
        self._wecker_verwerfen()
        if self._kind is not None:
            self._kind.stoppen()
        self._tab_offen = False
        self._tab_nr = None
        self._ort = None

    # --- intern -------------------------------------------------------------------------------------------

    def _ablauf(self, befehle: object, zweck: object, eingeordnet: list[Befehl], ende: float,
                grund: list[str]) -> dict:
        gelesen: list[tuple[Befehl, str]] = []
        try:
            return self._schritte(befehle, zweck, eingeordnet, ende, gelesen, grund)
        except _ZeitUm:
            # Der nächste Schritt ging nicht mehr hinaus; der Tab bleibt, wo er ist, das Kind läuft weiter.
            return _aus("zeit_um", _ZEIT_UM, ergebnisse=_ergebnisse(gelesen))
        except _ChromeStartet:
            # Kein Befehl des Aufrufers lief; der nächste Aufruf fällt in den laufenden Start.
            return _aus("chrome_startet", _CHROME_STARTET, ergebnisse=_ergebnisse(gelesen))

    def _fassung_lesen(self, ende: float) -> str | None:
        """Version des Hintergrundprozesses; liest kurz erneut, falls seine Datei gerade geschrieben wird."""
        bis = min(ende, self._uhr() + FASSUNG_WARTEN_S)
        while True:
            laeuft = self._fassung()
            if laeuft is not None or self._uhr() >= bis:
                return laeuft
            time.sleep(0.1)

    def _rest(self, ende: float) -> float:
        """Rest der Frist dieses Aufrufs; ist er aufgebraucht, endet der Aufruf vor dem nächsten Schritt."""
        rest = ende - self._uhr()
        if rest <= 0:
            raise _ZeitUm
        return rest

    def _schritte(self, befehle: object, zweck: object, eingeordnet: list[Befehl], ende: float,
                  gelesen: list[tuple[Befehl, str]], grund: list[str]) -> dict:
        try:
            liste, zweck_text = einordnen(befehle, zweck)
        except Abgelehnt as e:
            grund.append(_log_grund(e))
            return _aus("nicht_erlaubt", e.meldung)
        eingeordnet.extend(liste)

        if not self._ziele_oeffentlich(liste, ende):
            return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT)

        kind = self._kind
        if kind is None:
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET)

        # Ist der Arbeits-Tab mit seinem Kindprozess seit dem letzten Aufruf verschwunden, erfährt das die
        # Erlaubnis-Stelle VOR der Entscheidung: sonst gälte eine Freigabe für einen Ort, an dem kein Tab mehr steht.
        if self._tab_offen and not (kind.laeuft() and kind.starts == self._tab_start):
            self._tab_offen = False
            self._tab_unbekannt()

        # Steht der Arbeits-Tab noch, fragt der Dienst VOR der Entscheidung, ob er noch der aktuelle Tab ist und,
        # wenn der Aufruf nicht mit ``goto`` beginnt, wo er steht: der Betreiber soll den Rechner sehen, auf dem
        # gelesen würde, und eine Freigabe gilt nur für den Ort, an dem der Tab wirklich ist. Das ist der einzige
        # Ruf ans Kind vor der Bestätigung; er startet nie einen Prozess, und seine Antwort verlässt den Dienst
        # nicht.
        if self._tab_offen:
            halt = self._ort_vorab(kind, ende, nur_tab=liste[0].klasse == "oeffnen")
            if halt is not None:
                return halt

        # Die Bestätigung wird nicht verkürzt (das Fenster hat seine eigene Frist); der Rest wird danach geprüft.
        # Was dieser Aufruf dem Betreiber zeigt: seine ``goto``-Ziele und, ohne ``goto`` am Anfang, der bekannte Ort.
        gezeigt = {b.ziel for b in liste if b.klasse == "oeffnen" and b.ziel}
        if liste[0].klasse != "oeffnen" and self._tab_offen and self._ort:
            gezeigt.add(self._ort)
        # Regel 1: Läuft Chrome nicht, sagt das Fenster, dass die Brücke ihn für diesen Aufruf startet.
        start_geplant = False
        if self._chrome is None:
            entscheid = self._erlaubnis.entscheiden(liste, zweck_text)
        else:
            start_geplant = not self._tab_offen and self._chrome.startbar()
            ruhe_min = None
            if start_geplant:
                einst = self._chrome.einstellung()
                ruhe_min = einst.ruhe_s / 60.0 if einst.schliessen else None
            entscheid = self._erlaubnis.entscheiden(liste, zweck_text, chrome_start=start_geplant,
                                                    chrome_ruhe_min=ruhe_min)
        if not entscheid.erlaubt:
            return _aus(entscheid.art, entscheid.meldung)

        # Erst nach „Erlauben“ startet die Brücke Chrome, und nur, wenn er noch immer nicht läuft.
        gestartet = False
        if start_geplant and self._chrome is not None:
            self._rest(ende)
            if self._chrome.startbar():
                if not self._chrome.starten():
                    return _aus("chrome_nicht_verbunden", _CHROME_NICHT_VERBUNDEN)
                gestartet = True

        wort_jetzt = TAB_NEU.split()[0]
        chrome_frage = True   # Zeitablauf bei ``TAB_NEU`` oder dem ersten Befehl danach heißt: Chrome fehlt.
        # Wahr, wenn der Tab seit der letzten Abfrage oder seit ``TAB_NEU`` in diesem Aufruf nicht unbeobachtet war.
        geprueft = False
        try:
            # Arbeits-Tab: gehört zu genau einer Instanz des Kindprozesses. Neu, wenn noch keiner offen ist oder der
            # Kindprozess seither beendet oder neu gestartet wurde. Nur dieser Ruf darf das Kind starten; danach
            # merkt sich der Dienst ``kind.starts``. Der Agent selbst kann ``tab …`` nie senden (Klasse gesperrt).
            if not (self._tab_offen and kind.laeuft() and kind.starts == self._tab_start):
                rest = self._rest(ende)
                self._tab_offen = False
                self._tab_nr = None
                self._ort = None
                self._erlaubnis.tab_unbekannt()
                # Die Frist gilt für Start und Befehl zusammen (``Kind.rufen``): der Start steckt in der Frist des
                # Aufrufs.
                antwort = self._tab_neu(kind, ende, rest, gestartet)
                nummer = tab_nummer(antwort)
                if nummer is None:
                    raise KindFehler("antwort")
                # Die Antworten formt der Hintergrundprozess des Programms. Hat ihn ein anderes Programm in einer
                # anderen Fassung gestartet, sind sie ungeprüft: dann läuft kein Befehl. Das gilt auch, wenn sich
                # die Fassung nicht lesen lässt. Nach ``TAB_NEU`` läuft er sicher; wechselt er später, verliert
                # die Brücke ihren Tab und kommt wieder hier vorbei.
                if self._fassung is not None:
                    laeuft = self._fassung_lesen(ende)
                    if laeuft is None:
                        self._log.warning("Fassung des Hintergrundprozesses nicht lesbar – kein Befehl gesendet")
                        raise KindFehler("fassung_unklar")
                    if laeuft != VERSION:
                        self._log.warning("Hintergrundprozess läuft in einer anderen Fassung – kein Befehl gesendet")
                        raise KindFehler("fassung")
                self._tab_start = kind.starts
                self._tab_nr = nummer
                self._tab_offen = True
                self._seit_tab_neu = 0
                geprueft = True
            for befehl in liste:
                wort_jetzt = befehl.wort
                self._rest(ende)
                oeffnen = befehl.klasse == "oeffnen" and bool(befehl.ziel)
                if oeffnen and not _ist_ip(befehl.ziel):
                    # Zweite Prüfung direkt vor dem Senden: die Bestätigung kann bis zu 35 s gedauert haben.
                    if not self._rechner_oeffentlich(befehl.ziel, ende):
                        self._tab_unbekannt()
                        return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT, ergebnisse=_ergebnisse(gelesen))
                if not geprueft:
                    # Seit der Abfrage vor der Bestätigung können bis zu 35 s vergangen sein. Vor ``goto`` zählt
                    # nur, ob der eigene Tab der aktuelle ist; der Ort ändert sich mit dem Befehl ohnehin.
                    halt = self._ort_pruefen(kind, ende, gezeigt, nach_goto=False, nur_tab=oeffnen)
                    if halt is not None:
                        return {**halt, "ergebnisse": _ergebnisse(gelesen)}
                rest = self._rest(ende)
                # Kein Befehl an eine andere Instanz als die des Arbeits-Tabs, und nie ein stiller Neustart.
                if kind.starts != self._tab_start:
                    raise KindFehler("beendet")
                chrome_frage = self._seit_tab_neu == 0
                self._seit_tab_neu += 1
                text = kind.rufen(WERKZEUG, {ARGUMENT: befehl.text}, min(self._befehl_zeitlimit_s, rest),
                                  neu_starten=False)
                # Das Ergebnis geht nur zurück, wenn der Tab danach noch der eigene ist und auf einem gezeigten
                # Rechner steht: eine Seite kann während des Lesens weiterspringen.
                halt = self._ort_pruefen(kind, ende, gezeigt, nach_goto=oeffnen)
                if halt is not None:
                    return {**halt, "ergebnisse": _ergebnisse(gelesen)}
                geprueft = True
                gelesen.append((befehl, text))
        except KindFehler as e:
            self._tab_unbekannt()
            programm = fehler_art(e.text) if e.art == "werkzeug" else ("sonst", None)
            if not kind.laeuft() or kind.starts != self._tab_start or programm[0] in ("kein_tab", "dialog"):
                self._tab_offen = False
            if programm[0] == "kein_browser" and self._chrome_startet_noch():
                return _aus("chrome_startet", _CHROME_STARTET, ergebnisse=_ergebnisse(gelesen))
            return self._kindfehler(e.art, wort_jetzt, chrome_frage, _ergebnisse(gelesen), programm)
        ergebnisse = _ergebnisse(gelesen)
        return {"ok": True, "ergebnisse": ergebnisse, "abgeschnitten": any(x["abgeschnitten"] for x in ergebnisse)}

    def _tab_neu(self, kind: Kind, ende: float, rest: float, gestartet: bool) -> str:
        """``TAB_NEU`` (darf das Kind starten). Hat dieser Aufruf Chrome gestartet, wartet er auf die Erweiterung.

        Meldet das Programm dann „kein Browser“ oder läuft die Frist ab, versucht der Dienst es im Abstand von
        ``CHROME_PAUSE_S`` erneut, bis ``CHROME_WARTEN_S`` seit dem Start um sind oder vom Aufruf weniger als
        ``CHROME_REST_S`` bleiben; dann ``_ChromeStartet``. Jeder Versuch bekommt höchstens den Rest der Frist.
        Andere Fehler und jeder Fehler ohne eigenen Start gehen sofort weiter wie bisher.
        """
        while True:
            try:
                return kind.rufen(WERKZEUG, {ARGUMENT: TAB_NEU}, min(self._befehl_zeitlimit_s, rest),
                                  neu_starten=True)
            except KindFehler as e:
                wartbar = e.art == "zeit" or (e.art == "werkzeug" and fehler_art(e.text)[0] == "kein_browser")
                if not gestartet or not wartbar or self._chrome is None:
                    raise
            seit = self._chrome.seit_start_s()
            if seit is None or seit >= CHROME_WARTEN_S or ende - self._uhr() < CHROME_REST_S:
                raise _ChromeStartet
            self._schlafen(CHROME_PAUSE_S)
            rest = self._rest(ende)

    def _chrome_startet_noch(self) -> bool:
        """Wahr, solange ein selbst gestarteter Chrome jünger als ``CHROME_NACHLAUF_S`` ist."""
        if self._chrome is None or not self._chrome.selbst_gestartet():
            return False
        seit = self._chrome.seit_start_s()
        return seit is not None and seit < CHROME_NACHLAUF_S

    def _ort_vorab(self, kind: Kind, ende: float, *, nur_tab: bool) -> dict | None:
        """Fragt vor der Entscheidung nach dem Arbeits-Tab; ``None``, wenn der Aufruf weitergehen darf.

        Ist der eigene Tab nicht mehr der aktuelle oder der Stand unklar, öffnet der Aufruf nach der Bestätigung
        einen neuen Tab. Ohne ``nur_tab`` kennt der Dienst danach auch den Ort (öffentlicher Rechner, mit
        Namensauflösung geprüft) oder hat ihn als unbekannt gemeldet, und der Aufruf endet ohne Fenster, wenn der
        Tab auf einer Adresse steht, die über die Brücke nie gelesen wird. Immer ohne Fenster endet er, wenn die
        Erweiterung nicht bereit ist.

        Die Abfrage startet nie den Kindprozess. Was das Programm dabei selbst tut, liegt nicht in der Hand der
        Brücke: Es startet seinen Hintergrundprozess neu, wenn er fehlt, hängt sich an den Tab, den es abfragt,
        und übernimmt einen Tab, den der Betreiber ihm inzwischen übergeben hat (den die Brücke dann als fremd
        erkennt).
        """
        try:
            gefunden = stand(kind.rufen(WERKZEUG, {ARGUMENT: ABFRAGE}, min(VORAB_ZEITLIMIT_S, self._rest(ende)),
                                        neu_starten=False))
        except KindFehler as e:
            self._tab_unbekannt()
            programm = fehler_art(e.text) if e.art == "werkzeug" else ("sonst", None)
            if programm[0] == "kein_browser" and self._chrome is not None:
                if self._chrome_startet_noch():
                    return _aus("chrome_startet", _CHROME_STARTET, ergebnisse=[])
                if self._chrome.startbar():
                    # Chrome ist zu, samt Arbeits-Tab: der Aufruf geht weiter, das Fenster sagt, dass die Brücke ihn
                    # startet, und danach öffnet sie einen neuen Tab.
                    self._tab_offen = False
                    return None
            if programm[0] in ("kein_browser", "kopplung", "pausiert", "version"):
                return self._kindfehler(e.art, "", False, [], programm)
            self._tab_offen = False
            return None
        if gefunden is None or gefunden[0] != self._tab_nr:
            self._tab_offen = False
            self._tab_unbekannt()
            return None
        if nur_tab:
            return None
        adresse = gefunden[1]
        if adresse == LEERER_TAB:
            self._ort_melden(None)
            return None
        ort = ort_aus_adresse(adresse)
        if ort is None or not (_ist_ip(ort) or self._rechner_oeffentlich(ort, ende)):
            self._ort_melden(None)
            return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT)
        self._ort_melden(ort)
        return None

    def _ort_pruefen(self, kind: Kind, ende: float, gezeigt: set[str], *, nach_goto: bool,
                     nur_tab: bool = False) -> dict | None:
        """Fragt Tab und Adresse ab; ``None``, wenn der Aufruf weiterlaufen darf, sonst das Ergebnis zum Abbruch.

        Meldet der Erlaubnis-Stelle den Ort: nach einem ``goto`` immer, sonst nur, wenn er sich geändert hat. Mit
        ``nur_tab`` zählt nur, ob der eigene Tab der aktuelle ist.
        """
        rest = self._rest(ende)
        if kind.starts != self._tab_start:
            raise KindFehler("beendet")
        gefunden = stand(kind.rufen(WERKZEUG, {ARGUMENT: ABFRAGE}, min(self._befehl_zeitlimit_s, rest),
                                    neu_starten=False))
        if gefunden is None:
            self._tab_offen = False            # unklarer Stand: der nächste Aufruf öffnet einen neuen Tab
            raise KindFehler("antwort")
        nummer, adresse = gefunden
        if nummer != self._tab_nr:
            self._tab_offen = False
            self._tab_unbekannt()
            return _aus("tab_gewechselt", _TAB_GEWECHSELT)
        if nur_tab:
            return None
        if adresse == LEERER_TAB:
            self._ort_melden(None)
            return None
        ort = ort_aus_adresse(adresse)
        if ort is None:
            self._ort_melden(None)
            return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT)
        if ort in gezeigt:
            if nach_goto:
                self._ort = ort
                self._erlaubnis.tab_gesetzt(ort)
            else:
                self._ort_melden(ort)
            return None
        self._ort_melden(ort)
        return _aus("anderer_rechner", _anderer_rechner(ort))

    def _ort_melden(self, ort: str | None) -> None:
        """Gibt den Ort an die Erlaubnis-Stelle weiter, wenn er sich geändert hat."""
        if ort == self._ort:
            return
        self._ort = ort
        if ort is None:
            self._erlaubnis.tab_unbekannt()
        else:
            self._erlaubnis.tab_gesetzt(ort)

    @staticmethod
    def _kindfehler(art: str, wort: str, chrome_frage: bool, ergebnisse: list[dict],
                    programm: tuple[str, str | None] = ("sonst", None)) -> dict:
        """``zeit`` bei ``TAB_NEU`` oder beim ersten Befehl danach: Chrome fehlt; später: die Seite war zu langsam.

        ``programm`` ist die Einordnung einer Fehlerantwort des Programms selbst (``pcb_werkzeug.fehler_art``).
        """
        if art == "start":
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET, ergebnisse=ergebnisse)
        if art == "fassung":
            return _aus("version", _ANDERE_FASSUNG, ergebnisse=ergebnisse)
        if art == "fassung_unklar":
            return _aus("version", _FASSUNG_UNKLAR, ergebnisse=ergebnisse)
        if programm[0] == "dialog":
            return _aus("dialog", _DIALOG, ergebnisse=ergebnisse)
        if programm[0] == "kein_browser":
            return _aus("chrome_nicht_verbunden", _CHROME_NICHT_VERBUNDEN, ergebnisse=ergebnisse)
        if programm[0] == "kopplung":
            return _aus("kopplung", _kopplung(programm[1]), ergebnisse=ergebnisse)
        if programm[0] == "pausiert":
            return _aus("pausiert", _PAUSIERT, ergebnisse=ergebnisse)
        if programm[0] == "version":
            return _aus("version", _VERSION, ergebnisse=ergebnisse)
        if programm[0] == "kein_tab":
            return _aus("tab_geschlossen", _TAB_GESCHLOSSEN, ergebnisse=ergebnisse)
        if art == "zeit" and chrome_frage:
            return _aus("chrome_nicht_verbunden", _CHROME_NICHT_VERBUNDEN, ergebnisse=ergebnisse)
        if art == "zeit":
            return _aus("fehler", f"Die Seite hat zu lange gebraucht bei: {wort}.", ergebnisse=ergebnisse)
        return _aus("fehler", f"Der Browser meldet einen Fehler bei: {wort}.", ergebnisse=ergebnisse)

    def _ziele_oeffentlich(self, liste: list[Befehl], ende: float) -> bool:
        """Erste Prüfung vor der Bestätigung: jeder Rechnername der ``goto``-Befehle einmal je Aufruf.

        Grenze: Der Browser löst den Namen selbst noch einmal auf und folgt Weiterleitungen der Seite; beides sieht
        der Dienst nicht. Die Prüfung hält versehentliche und einfache Fälle ab, die Bestätigung am PC bleibt die
        eigentliche Sicherung. Die zweite Prüfung direkt vor jedem ``goto`` verkleinert das Zeitfenster, schließt es
        aber nicht, denn der Browser löst den Namen selbst auf; nur ein filternder Proxy würde die Verbindung an die
        geprüfte Adresse binden, und der gehört nicht zu diesem Schritt.
        """
        namen = dict.fromkeys(b.ziel for b in liste if b.klasse == "oeffnen" and b.ziel and not _ist_ip(b.ziel))
        return all(self._rechner_oeffentlich(rechner, ende) for rechner in namen)

    def _rechner_oeffentlich(self, rechner: str, ende: float) -> bool:
        """Löst ``rechner`` auf (mit Frist); wahr nur, wenn es Adressen gibt und jede öffentlich ist."""
        adressen = self._aufgeloest(rechner, min(self._aufloesen_zeitlimit_s, self._rest(ende)))
        return bool(adressen) and not any(ip_ist_lokal(a) for a in adressen)

    def _aufgeloest(self, rechner: str, frist_s: float) -> list | None:
        """Ruft den Auflöser in einem eigenen Thread mit Frist; Ausnahme, Frist oder kein Ergebnis: ``None``."""
        fund: list[list] = []

        def laufen() -> None:
            try:
                fund.append(list(self._aufloesen(rechner)))
            except Exception:  # noqa: BLE001 - jede Störung heißt: nicht erlaubt
                pass

        faden = threading.Thread(target=laufen, name="pcb-aufloesen", daemon=True)
        faden.start()
        faden.join(frist_s)
        if faden.is_alive() or not fund:
            return None
        return fund[0]

    def _tab_unbekannt(self) -> None:
        self._ort = None
        try:
            self._erlaubnis.tab_unbekannt()
        except Exception as e:  # noqa: BLE001 - nur der Typ
            self._log.warning("Erlaubnis-Stelle: tab_unbekannt fehlgeschlagen (%s)", type(e).__name__)

    # --- Ruhe-Wecker: einen selbst gestarteten Chrome nach Ruhe schließen ------------------------------------

    def _wecker_verwerfen(self) -> None:
        """Verwirft den gestellten Wecker; einer, der gerade abläuft, sieht die neue Nummer und tut nichts."""
        with self._wecker_sperre:
            self._wecker_nr += 1
            wecker, self._wecker = self._wecker, None
        if wecker is not None:
            try:
                wecker.cancel()
            except Exception as e:  # noqa: BLE001 - nur der Typ
                self._log.warning("Ruhe-Wecker: Verwerfen gescheitert (%s)", type(e).__name__)

    def _ruhe_nachstellen(self) -> None:
        """Nach jedem Aufruf (unter der Sperre): Wecker neu stellen, solange Chrome selbst gestartet ist."""
        chrome = self._chrome
        if chrome is None:
            return
        try:
            self._wecker_verwerfen()
            if not chrome.selbst_gestartet():
                return
            ruhe_s = chrome.einstellung().ruhe_s
            with self._wecker_sperre:
                self._wecker = self._wecker_stellen(ruhe_s, functools.partial(self._ruhe_abgelaufen,
                                                                              self._wecker_nr))
        except Exception as e:  # noqa: BLE001 - ein Fehler hier darf den Aufruf nicht stören
            self._log.warning("Ruhe-Wecker nicht gestellt (%s)", type(e).__name__)

    def _ruhe_abgelaufen(self, nr: int) -> None:
        """Läuft im Thread des Weckers; eine Ausnahme beendet nie den Dienst."""
        try:
            if not self._sperre.acquire(blocking=False):
                self._ruhe_wiederholen(nr)            # ein Aufruf läuft gerade: später noch einmal
                return
            try:
                with self._wecker_sperre:
                    if nr != self._wecker_nr:
                        return                         # inzwischen verworfen
                    self._wecker = None
                self._ruhe_pruefen()
            except Exception as e:  # noqa: BLE001 - nur der Typ; im Zweifel bleibt Chrome offen
                self._log.warning("Ruhe-Wecker: Fehler (%s), Chrome bleibt offen", type(e).__name__)
                if self._chrome is not None:
                    self._chrome.aufgeben()
            finally:
                self._sperre.release()
        except Exception as e:  # noqa: BLE001
            self._log.warning("Ruhe-Wecker: Fehler (%s)", type(e).__name__)

    def _ruhe_wiederholen(self, nr: int) -> None:
        chrome = self._chrome
        if chrome is None:
            return
        ruhe_s = chrome.einstellung().ruhe_s
        with self._wecker_sperre:
            if nr == self._wecker_nr:
                self._wecker = self._wecker_stellen(ruhe_s, functools.partial(self._ruhe_abgelaufen, nr))

    def _ruhe_pruefen(self) -> None:
        """Regeln 2 bis 4: nur der eigene Chrome, nur wenn das Schließen an ist, nur ohne Tabs des Betreibers."""
        chrome = self._chrome
        if chrome is None or not chrome.selbst_gestartet() or not chrome.einstellung().schliessen:
            return
        kind = self._kind
        if kind is None or not kind.laeuft():
            # Ohne laufendes Kind lassen sich die Tabs nicht lesen; für eine Abfrage startet der Wecker es nie.
            chrome.aufgeben()
            self._log.info("Chrome bleibt offen (Browser-Werkzeug läuft nicht, Tabs nicht prüfbar)")
            return
        try:
            antwort: str | None = kind.rufen(WERKZEUG, {ARGUMENT: ABFRAGE}, VORAB_ZEITLIMIT_S, neu_starten=False)
        except KindFehler:
            antwort = None
        eigener = self._tab_nr if self._tab_offen and self._tab_nr is not None else -1
        if fremde_tabs(antwort, eigener=eigener) != 0:
            chrome.aufgeben()
            self._log.info("Chrome bleibt offen (Tabs des Betreibers oder Liste nicht lesbar)")
            return
        geschlossen = chrome.schliessen()
        if geschlossen == pcb_chrome.MEHRERE_FENSTER:
            # Ein zweites Fenster hat der Betreiber geöffnet; die Tab-Liste zeigt es nicht (anderes Profil, Inkognito).
            self._log.info("Chrome bleibt offen (mehr als ein Fenster)")
            return
        self._tab_offen = False
        self._tab_nr = None
        self._tab_unbekannt()
        if geschlossen > 0:
            self._log.info("Chrome nach Ruhe geschlossen")
        else:
            self._log.info("Chrome nach Ruhe: kein Fenster gefunden, nichts geschlossen")

    def _protokollieren(self, anzahl: int, eingeordnet: list[Befehl], ausgang: str,
                        grund: list[str] | tuple[str, ...] = ()) -> None:
        klassen = ",".join(dict.fromkeys(b.klasse for b in eingeordnet)) or "-"
        ziele = ",".join(dict.fromkeys(b.ziel for b in eingeordnet if b.ziel)) or "-"
        zusatz = f", gescheitert an: {grund[0]}" if grund else ""
        self._log.info("Aufruf: %d Befehle, Klassen %s, Ziele %s, Ausgang %s%s", anzahl, klassen, ziele, ausgang,
                       zusatz)


def handler_bauen(einst: Einstellungen, schluessel: str, dienst: Dienst) -> type[BaseHTTPRequestHandler]:
    erwartet = schluessel.encode("utf-8")

    class PcBrowserHandler(BaseHTTPRequestHandler):
        server_version = "pc-browser"
        sys_version = ""
        timeout = HANDLER_TIMEOUT_S

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - kein Zugriffslog
            pass

        def _antworten(self, status: int, daten: Any = None) -> None:
            roh = b"" if daten is None else json.dumps(daten, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if roh:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            if roh:
                self.wfile.write(roh)

        def _zugelassen(self) -> bool:
            if self.client_address[0] != einst.vm_ip:
                return False
            gegeben = (self.headers.get(KOPFZEILE) or "").encode("utf-8")
            return bool(gegeben) and hmac.compare_digest(gegeben, erwartet)

        def _koerper_verwerfen(self) -> None:
            # Ungelesener Körper im Empfangspuffer lässt Windows die Verbindung beim Schließen per RST abbrechen
            # (WinError 10053): der Absender sähe dann „PC ist aus“ statt der Antwort.
            try:
                laenge = min(int(self.headers.get("Content-Length") or "0"), _VERWERFEN_HOECHSTENS)
            except ValueError:
                laenge = 0
            while laenge > 0:
                try:
                    stueck = self.rfile.read(min(laenge, 65536))
                except OSError:
                    return
                if not stueck:
                    return
                laenge -= len(stueck)

        def _abweisen(self) -> bool:
            if not self._zugelassen():
                self._koerper_verwerfen()
                self.close_connection = True
                self._antworten(403)
                return True
            return False

        def do_GET(self) -> None:  # noqa: N802
            if self._abweisen():
                return
            if self.path == "/health":
                self._antworten(200, {"status": "ok", "eingerichtet": dienst.eingerichtet})
            else:
                self._antworten(405)

        def do_POST(self) -> None:  # noqa: N802
            if self._abweisen():
                return
            if self.path != "/befehle":
                self._koerper_verwerfen()
                self._antworten(405)
                return
            try:
                laenge = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                laenge = 0
            if not 0 < laenge <= MAX_KOERPER:
                self._koerper_verwerfen()
                self.close_connection = True
                self._antworten(400, _UNLESBAR)
                return
            try:
                koerper = json.loads(self.rfile.read(laenge).decode("utf-8"))
                if not isinstance(koerper, dict):
                    raise ValueError("kein Objekt")
            except (ValueError, UnicodeDecodeError, RecursionError):
                self._antworten(400, _UNLESBAR)
                return
            ergebnis = dienst.ausfuehren(koerper.get("befehle"), koerper.get("zweck"))
            self._antworten(503 if ergebnis.get("art") == "beschaeftigt" else 200, ergebnis)

        def _nicht_erlaubt(self) -> None:
            if self._abweisen():
                return
            self._koerper_verwerfen()
            self._antworten(405)

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _nicht_erlaubt  # noqa: N815

    return PcBrowserHandler


def _log_einrichten(datei: str | None) -> None:
    if datei:
        Path(datei).parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.FileHandler(datei, encoding="utf-8")
    else:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    for alt in list(log.handlers):
        log.removeHandler(alt)
        alt.close()
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def _einstellungsdatei() -> Path:
    """Einstellung im Benutzerordner des PCs, außerhalb von Repo und Suchwurzeln: der Schalter für ``handeln``,
    der Ort des Browser-Programms (``node``, ``werkzeug_ordner``) und die ``chrome_…``-Schlüssel
    (``pcb_chrome.einstellung_lesen``). Der Ort wird nur beim Start gelesen, die Schalter bei jedem Aufruf."""
    lokal = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(lokal) / "VibeMind" / "pc-browser" / "einstellungen.json"


def main(argv: list[str] | None = None, *, tresor: Callable[[str], str | None] | None = None,
         schlafen: Callable[[float], None] = time.sleep, server_klasse: Any = ThreadingHTTPServer) -> int:
    parser = argparse.ArgumentParser(prog="pc_browser", description="Browser-Brücke für Rowboat am PC")
    parser.add_argument("--log", help="Logdatei (Start, Stopp, Fehlertyp, je Aufruf eine Zeile ohne Inhalte)")
    args = parser.parse_args(argv)
    _log_einrichten(args.log)
    einst = einstellungen_vorgabe()
    try:
        holen = tresor or pc_suche._tresor_laden()
    except Exception as e:  # noqa: BLE001
        log.error("Tresor-Zugriff nicht ladbar: %s", type(e).__name__)
        return 2
    # OpenFang startet bei der Anmeldung evtl. später: bis zu 10 Versuche im Abstand von 30 s.
    schluessel = None
    for versuch in range(10):
        schluessel = (holen(TRESOR_NAME) or "").strip() or None
        if schluessel:
            break
        if versuch < 9:
            schlafen(30)
    if not schluessel:
        log.error("Schlüssel fehlt im Tresor (ROWBOAT_PC_BROWSER_KEY) – beendet.")
        return 2
    einstellung = _einstellungsdatei()
    fenster = [sys.executable, str(_HIER / "pcb_fenster.py")]
    erlaubnis = Erlaubnis(functools.partial(fragen_im_prozess, befehl=fenster),
                          handeln_an=functools.partial(einstellung_handeln, einstellung))
    # Das Browser-Programm startet erst beim ersten bestätigten Aufruf, und nur in der festgelegten Version aus dem
    # Ordner, den die Einstellung am PC nennt. Fehlt etwas davon, meldet jeder Aufruf „nicht eingerichtet“.
    befehl, grund = kind_befehl(einstellung)
    # Chrome: Schalter und Ruhezeit stehen in derselben Einstellungsdatei und werden bei jedem Blick neu gelesen.
    chrome = Chrome(functools.partial(pcb_chrome.einstellung_lesen, einstellung), log=log)
    dienst = Dienst(erlaubnis=erlaubnis, kind=Kind(befehl) if befehl else None, log=log,
                    fassung=hintergrund_fassung, chrome=chrome)
    handler = handler_bauen(einst, schluessel, dienst)
    del schluessel
    # Tailscale kann bei der Anmeldung später kommen als dieser Dienst: Bindung bis zu 1 h wiederholen.
    server = None
    for versuch in range(120):
        try:
            server = server_klasse((einst.host, einst.port), handler)
            break
        except OSError as e:
            if versuch == 0:
                log.warning("Bindung an %s:%d noch nicht möglich (%s), versuche weiter", einst.host, einst.port,
                            type(e).__name__)
            schlafen(30)
    if server is None:
        log.error("Bindung an %s:%d gescheitert – beendet.", einst.host, einst.port)
        return 3
    schalter = chrome.einstellung()
    log.info("PC-Browser gestartet auf %s:%d (nur von %s), Browser MCP eingerichtet: %s, Chrome starten: %s, "
             "schließen: %s", einst.host, einst.port, einst.vm_ip, "ja" if dienst.eingerichtet else f"nein ({grund})",
             "ja" if schalter.starten else "nein", "ja" if schalter.schliessen else "nein")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        dienst.stoppen()
        log.info("PC-Browser beendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

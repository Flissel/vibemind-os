"""Der eine Lauf des Starters: annehmen, überwachen, anhalten.

Es läuft höchstens einer. Ein Faden bereitet die Ziel-App vor, startet das fremde Programm und sieht danach im Takt
nach, ob er es beenden muss: Stopp, Not-Aus, eigene Uhr, oder niemand fragt mehr nach dem Stand. Beendet ist ein
Lauf erst, wenn das Programm samt Kindprozessen weg ist; bis dahin beginnt nichts Neues. Auf seinen Port wird danach
nur kurz gewartet: Ist er dann noch belegt, hält ihn jemand anderes, und erst der nächste Lauf wird abgewiesen.

Den Port fragt immer nur einer: ``port_frei`` belegt ihn kurz, und ein zweiter Frager oder das anlaufende Programm
hielte das für einen fremden Halter. Vor einem Lauf geschieht es unter der Sperre, ab dann nur noch in seinem Faden.

Ins Log kommen Kennung, Zustand und Grund, nie der Auftrag und nie fremder Text.
"""
from __future__ import annotations

import http.client
import logging
import re
import shutil
import tempfile
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from spaces.desktop import aufgaben

from . import zielapp
from .auswertung import Ergebnis, Merkmale, auswerten
from .einstellungen import Einstellungen, installation
from .prozess import Programm, aufruf, port_frei, umgebung

LOG = logging.getLogger("desktop.starter.lauf")

STARTZEIT_S, ABSTAND_S, MINDESTENS_S, LEBENSZEICHEN_S = 60, 20, 30, 30.0
UHR_ABSTAND_S = 5               # so lange vor der Grenze des Aufrufers beendet die eigene Uhr den Lauf
TAKT_S = 0.25
AUFRAEUMEN_S = 1.0
GEMERKT = 100

_KENNUNG = re.compile(r"[0-9a-f]{32}")          # nur mit fullmatch


@dataclass
class _Lauf:
    kennung: str
    auftrag: str = field(repr=False)
    app: str
    trocken: bool
    grenze_s: int
    beginn: float
    gefragt: float                              # letztes Lebenszeichen des Aufrufers
    zustand: str = "startet"
    ergebnis: Ergebnis | None = None
    ende: float | None = None
    halt: threading.Event = field(default_factory=threading.Event)
    fertig: threading.Event = field(default_factory=threading.Event)


def kennung_gilt(kennung: Any) -> bool:
    """Ob das die Kennung eines Laufs sein kann: 32 Zeichen aus 0-9 und a-f."""
    return isinstance(kennung, str) and _KENNUNG.fullmatch(kennung) is not None


def abo_da(abo_url: str, zeit_s: float = 2.0) -> bool:
    """Ob der Abo-Zugang sich gesund meldet. ``http.client`` kennt weder Proxy noch Weiterleitung."""
    ziel = urlsplit(abo_url)
    verbindung = http.client.HTTPConnection(ziel.hostname or "", ziel.port, timeout=zeit_s)
    try:
        verbindung.request("GET", "/healthz")
        return verbindung.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        verbindung.close()


class Starter:
    def __init__(self, e: Einstellungen, *, programm: Callable[..., Programm] = Programm,
                 vorbereiten: Callable[..., str | None] = zielapp.vorbereiten,
                 nachsehen: Callable[[str], str | None] = zielapp.nachsehen, abo_da: Callable[[str], bool] = abo_da,
                 port_frei: Callable[[int], bool] = port_frei, not_aus: Callable[[], bool] = aufgaben.not_aus,
                 uhr: Callable[[], float] = time.monotonic) -> None:
        self._e = e
        self._programm = programm
        self._vorbereiten = vorbereiten
        self._nachsehen = nachsehen
        self._abo_da = abo_da
        self._port_frei = port_frei
        self._not_aus = not_aus
        self._uhr = uhr
        self._sperre = threading.Lock()          # nie über etwas Langsames halten: ``stand`` und ``stoppen`` brauchen sie
        self._lauf: _Lauf | None = None          # der letzte bleibt lesbar, bis der nächste beginnt
        self._angehalten: deque[str] = deque(maxlen=GEMERKT)
        self._geschlossen = False

    def bereit(self) -> str | None:
        """``None``, wenn ein Lauf beginnen könnte, sonst das erste Hindernis. Fragt bis zu 2 s lang das Abo."""
        if self._beschaeftigt():
            return "zweiter_beschaeftigt"
        if self._geschlossen:                    # Der Dienst antwortet noch, nimmt aber nichts mehr an.
            return "zweiter_nicht_erreichbar"
        if grund := installation(self._e.exe):
            return grund
        if not self._e.abo_url:
            return "zweiter_nicht_eingerichtet"
        with self._sperre:
            if self._beschaeftigt():             # inzwischen begonnen: Dann gehört die Frage nach dem Port ihm
                return "zweiter_beschaeftigt"
            if not self._port_frei(self._e.gehirn_port):
                return "zweiter_port_belegt"
        if not self._abo_da(self._e.abo_url):
            return "zweiter_abo_nicht_erreichbar"
        return None

    def beginnen(self, kennung: str, auftrag: str, app: str, *, trocken: bool, grenze_s: int) -> str | None:
        """``None``: Der Lauf mit dieser Kennung hat begonnen, jetzt oder schon vorher. Sonst der Grund dagegen."""
        beginn = self._uhr()
        if not (kennung_gilt(kennung) and isinstance(app, str)
                and isinstance(auftrag, str) and auftrag.strip() and len(auftrag) <= 2000
                and type(grenze_s) is int and 120 <= grenze_s <= 3600):
            return "zweiter_aufruf_falsch"
        hindernis = self.bereit()                # vor der Sperre, denn es kann dauern; was inzwischen geschah, geht vor
        with self._sperre:
            if self._geschlossen or kennung in self._angehalten:
                return "gestoppt"
            if self._lauf is not None and self._lauf.kennung == kennung:
                return None
            if self._beschaeftigt():
                return "zweiter_beschaeftigt"
            if hindernis is not None:
                return hindernis
            lauf = _Lauf(kennung, auftrag, app, trocken, grenze_s, beginn=beginn, gefragt=beginn)
            try:
                threading.Thread(target=self._fahren, args=(lauf,), name="starter-lauf", daemon=True).start()
            except RuntimeError:                 # Das System gibt keinen Faden mehr her.
                return "zweiter_abgebrochen"
            self._lauf = lauf
        return None

    def stand(self) -> dict[str, Any]:
        """Bereitschaft und letzter Lauf. Gilt als Lebenszeichen des Aufrufers."""
        grund = self.bereit()
        with self._sperre:
            lauf = self._lauf
            if lauf is None:
                return {"grund": grund, "lauf": None}
            lauf.gefragt = self._uhr()
            bis = lauf.gefragt if lauf.ende is None else lauf.ende
            return {"grund": grund, "lauf": {
                "id": lauf.kennung, "zustand": lauf.zustand, "seit_s": int(bis - lauf.beginn),
                "ergebnis": None if lauf.ergebnis is None else asdict(lauf.ergebnis)}}

    def stoppen(self, kennung: str, frist_s: float = 4.0) -> bool:
        """Hält genau diesen Lauf an, auch einen, der erst noch käme. ``True``, wenn danach nichts mehr von ihm läuft."""
        with self._sperre:
            if kennung not in self._angehalten:
                self._angehalten.append(kennung)
            lauf = self._lauf
            if lauf is None or lauf.kennung != kennung:
                return True
            lauf.halt.set()
        return lauf.fertig.wait(frist_s)

    def schliessen(self) -> None:
        """Hält an, wartet kurz auf das Ende und lässt nichts mehr beginnen."""
        with self._sperre:
            self._geschlossen = True
            lauf = self._lauf
        if lauf is not None:
            self.stoppen(lauf.kennung)

    def _beschaeftigt(self) -> bool:
        return self._lauf is not None and self._lauf.zustand != "beendet"

    # --- im Faden des Laufs ------------------------------------------------------------------------------------------

    def _fahren(self, lauf: _Lauf) -> None:
        LOG.info("Lauf %s beginnt", lauf.kennung)
        try:
            ergebnis = self._ablauf(lauf)
        except Exception as fehler:  # noqa: BLE001 - sonst bliebe der Lauf für immer offen
            LOG.warning("Lauf %s: Start gescheitert (%s)", lauf.kennung, type(fehler).__name__)
            ergebnis = _ohne_programm("zweiter_abgebrochen")
        LOG.info("Lauf %s endet: %s, %s", lauf.kennung, ergebnis.zustand, ergebnis.grund)
        with self._sperre:
            lauf.ergebnis, lauf.ende = ergebnis, self._uhr()
            lauf.zustand = "beendet"
        lauf.fertig.set()

    def _ablauf(self, lauf: _Lauf) -> Ergebnis:
        grund = (self._anlass(lauf)
                 or self._vorbereiten(lauf.app, trocken=lauf.trocken, halt=lauf.halt)
                 or self._anlass(lauf))
        if grund is None and not self._port_frei(self._e.gehirn_port):     # Der Start der App kann 27 s gedauert haben.
            grund = "zweiter_port_belegt"
        if grund is None:                        # zuletzt: Danach kommt nichts mehr, das Zeit braucht
            grund = self._nachsehen(lauf.app) or self._anlass(lauf)
        if grund is not None:
            return _ohne_programm(grund)
        ordner = Path(tempfile.mkdtemp(prefix="vibemind-starter-"))
        try:
            programm = self._starten(lauf, ordner)
            lauf.zustand = "laeuft"
            grund = self._ueberwachen(lauf, programm)
            lauf.zustand = "haelt_an"
            _aufraeumen(lauf, programm)
            return auswerten(programm.endwert(), programm.merkmale(), angehalten=grund)
        finally:
            shutil.rmtree(ordner, ignore_errors=True)

    def _starten(self, lauf: _Lauf, ordner: Path) -> Programm:
        verbraucht = self._uhr() - lauf.beginn
        sekunden = max(MINDESTENS_S, int(lauf.grenze_s - STARTZEIT_S - ABSTAND_S - verbraucht))
        befehl = aufruf(self._e, auftrag=lauf.auftrag, programm=zielapp.ZIELE[lauf.app], trocken=lauf.trocken,
                        sekunden=sekunden)
        return self._programm(befehl, umgebung(self._e, sekunden=sekunden, ordner=ordner), ordner,
                              gehirn_port=self._e.gehirn_port)

    def _ueberwachen(self, lauf: _Lauf, programm: Programm) -> str | None:
        """Kehrt zurück, wenn das Programm von selbst endet (``None``) oder enden muss (Grund). Wirft nie."""
        try:
            while programm.laeuft():
                if grund := self._anlass(lauf):
                    return grund
                lauf.halt.wait(TAKT_S)
            return None
        except Exception as fehler:  # noqa: BLE001 - ohne Wächter darf das Programm nicht weiterlaufen
            LOG.warning("Lauf %s: Wächter gescheitert (%s)", lauf.kennung, type(fehler).__name__)
            return "zweiter_abgebrochen"

    def _anlass(self, lauf: _Lauf) -> str | None:
        """Warum dieser Lauf jetzt enden muss."""
        if lauf.halt.is_set():
            return "gestoppt"
        if self._not_aus():
            return "not_aus"
        jetzt = self._uhr()
        if jetzt - lauf.gefragt > LEBENSZEICHEN_S:
            return "zweiter_abgebrochen"
        if jetzt - lauf.beginn >= lauf.grenze_s - UHR_ABSTAND_S:
            return "zeitgrenze"
        return None


def _ohne_programm(grund: str) -> Ergebnis:
    return auswerten(None, Merkmale(), angehalten=grund)


def _aufraeumen(lauf: _Lauf, programm: Programm) -> None:
    """Beendet das Programm und kehrt erst zurück, wenn nichts mehr von ihm da ist, notfalls nie."""
    gemeldet = False
    while True:
        try:
            programm.beenden()
            if programm.aufgeraeumt(AUFRAEUMEN_S):
                return
            hinweis = "Prozess oder Ausgabe"
        except Exception as fehler:  # noqa: BLE001 - aufgeben hieße, einen Rest als beendet zu melden
            hinweis = type(fehler).__name__
        if not gemeldet:
            LOG.warning("Lauf %s hält noch an (%s)", lauf.kennung, hinweis)
            gemeldet = True
        time.sleep(TAKT_S)

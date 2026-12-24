"""Der Starter als Dienst: drei Wege über HTTP, der Schlüssel davor, Start und Ende.

Wege, nur an diesem Rechner und nie aus einer Webseite:

* ``GET  /stand``    Bereitschaft und letzter Lauf; gilt als Lebenszeichen des Aufrufers
* ``POST /lauf``     einen Lauf beginnen
* ``POST /stopp``    genau diesen Lauf anhalten

Jeder verlangt im Kopf ``X-Vibemind-Starter`` ein Zeichen über Zeit, Methode, Weg und Körper. Der Schlüssel selbst
geht nie über die Leitung. Bei POST gilt ein Zeichen einmal; gemerkt wird das nur, solange der Dienst läuft.

Jede Anfrage hat ihren eigenen Faden, und keine Sperre wird über einen Aufruf des Starters gehalten: ``/stand`` und
``/lauf`` können am Abo-Zugang hängen, ein ``/stopp`` kommt trotzdem durch.

Aus einer Anfrage und aus einem Lauf steht nie etwas im Log.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import logging
import re
import signal
import socket
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from typing import Any, Callable, Sequence

# Anschluss, Grundschutz und Antwort sind dieselben wie beim Sprachdienst.
from ..sprache import dienst as sprachdienst
from ..sprache.dienst import ADRESSE
from .einstellungen import Einstellungen, EinstellungsFehler, installation, laden
from .lauf import Starter, kennung_gilt

LOG = logging.getLogger("desktop.starter.dienst")

KOPF = "X-Vibemind-Starter"
FENSTER_S = 60                  # so weit darf die Zeit eines Zeichens von der eigenen Uhr abweichen
GEMERKT_S = 3600                # weit über das Fenster hinaus: Die Uhr kann zurückgestellt werden
KOERPER_HOECHSTENS = 16 * 1024
VERWORFEN_HOECHSTENS = 1024 * 1024      # so viel eines zu großen Körpers wird noch gelesen, damit die 413 ankommt
WIRTE = (ADRESSE, "localhost", "host.docker.internal")      # der letzte, wenn das Gehirn im Container läuft

_WARTETAKT_S = 0.2              # so oft sieht der Hauptfaden nach, ob Strg+C kam
_ZEICHEN = re.compile(r"([0-9]{1,12})\.[0-9a-f]{64}")       # nur mit fullmatch
_LAUF = {"id": str, "auftrag": str, "app": str, "trocken": bool, "grenze_s": int}
_STOPP = {"id": str}
_FALSCH = (400, "zweiter_aufruf_falsch")


def zeichen(schluessel: str, methode: str, weg: str, koerper: bytes, zeit: int) -> str:
    """Belegt genau diese Anfrage. Der Vorsatz trennt es von den Zeichen des Sprachdienstes."""
    stoff = f"starter-v1\n{zeit}\n{methode} {weg}\n{hashlib.sha256(koerper).hexdigest()}"
    return f"{zeit}." + hmac.new(schluessel.encode("utf-8"), stoff.encode("utf-8"), hashlib.sha256).hexdigest()


class _Verbraucht:
    """Die schon benutzten Zeichen. Nur gültige kommen hierher, es bleiben also wenige."""

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._bis: dict[str, float] = {}

    def nehmen(self, einer: str, zeit: int, jetzt: float) -> bool:
        """``True`` genau beim ersten Mal, auch wenn zwei zugleich kommen."""
        with self._sperre:
            for alt in [z for z, bis in self._bis.items() if bis < jetzt]:
                del self._bis[alt]
            if einer in self._bis:
                return False
            self._bis[einer] = zeit + GEMERKT_S
            return True


# --- HTTP -----------------------------------------------------------------------------------


class _Server(sprachdienst._Server):
    # Bei vollem Stau weist Windows ab, und das heißt für das Gehirn: Der Starter ist weg und mit ihm sein Programm.
    request_queue_size = 128
    starter: Starter
    schluessel: str
    uhr: Callable[[], float]
    verbraucht: _Verbraucht

    def handle_error(self, request: Any, client_address: Any) -> None:
        LOG.warning("Anfrage gescheitert (%s)", type(sys.exc_info()[1]).__name__)


class _BisFrist(io.RawIOBase):
    """Liest nur, bis die Zeit der ganzen Anfrage um ist. ``settimeout`` allein begänne mit jedem Byte von vorn."""

    def __init__(self, verbindung: socket.socket, sekunden: float) -> None:
        self._verbindung, self._sekunden = verbindung, sekunden
        self._ende = time.monotonic() + sekunden

    def readable(self) -> bool:
        return True

    def readinto(self, puffer: Any) -> int:
        rest = self._ende - time.monotonic()
        if rest <= 0:
            raise TimeoutError
        self._verbindung.settimeout(rest)
        try:
            return self._verbindung.recv_into(puffer)
        finally:
            self._verbindung.settimeout(self._sekunden)     # für die Antwort


class _Anfrage(sprachdienst._Anfrage):
    server: _Server

    def setup(self) -> None:
        super().setup()
        self.rfile.close()      # der Leser der Vorgabe hält einen Verweis auf die Verbindung
        self.rfile = io.BufferedReader(_BisFrist(self.connection, self.timeout))

    def _antworten(self) -> None:
        # Zuerst, auch vor einer Ablehnung: Bliebe der Körper ungelesen, risse Windows die Antwort mit ab.
        koerper = self._koerper()
        if not self._erlaubt():
            return self._nein(403, "nur_lokal")
        wege = {"/stand": ("GET", self._stand), "/lauf": ("POST", self._lauf), "/stopp": ("POST", self._stopp)}
        if self.path not in wege:
            return self._nein(404, "unbekannt")
        methode, antworte = wege[self.path]
        if self.command != methode:
            return self._sende(405, {"ok": False, "grund": "falsche_methode"}, Allow=methode)
        if isinstance(koerper, tuple):
            return self._nein(*koerper)
        if not self._zeichen_gilt(koerper):
            return self._nein(403, "zweiter_schluessel")
        antworte(koerper)

    def _erlaubt(self) -> bool:
        """Wie beim Sprachdienst, nur mit dem Namen, unter dem ein Container diesen Rechner kennt."""
        host = self.headers.get_all("Host") or []
        return (len(host) == 1 and host[0].strip().lower() in [f"{wirt}:{self.server.server_port}" for wirt in WIRTE]
                and "Origin" not in self.headers and "Sec-Fetch-Site" not in self.headers)

    def _koerper(self) -> bytes | tuple[int, str]:
        """Der ganze Körper, oder Status und Grund, warum es ihn nicht gibt."""
        angaben = self.headers.get_all("Content-Length") or ["0"]
        laenge = angaben[0].strip()
        if len(angaben) != 1 or not re.fullmatch(r"[0-9]+", laenge):
            return _FALSCH
        anzahl = int(laenge) if len(laenge) <= 9 else sys.maxsize       # sehr lange Zahlen wandelt Python nicht um
        if anzahl > KOERPER_HOECHSTENS:
            if anzahl <= VERWORFEN_HOECHSTENS:
                self._verwerfen(anzahl)
            return 413, "zu_gross"
        koerper = self.rfile.read(anzahl)
        return koerper if len(koerper) == anzahl else _FALSCH

    def _verwerfen(self, anzahl: int) -> None:
        while anzahl > 0 and (stueck := self.rfile.read(min(anzahl, KOERPER_HOECHSTENS))):
            anzahl -= len(stueck)

    def _zeichen_gilt(self, koerper: bytes) -> bool:
        schluessel, jetzt = self.server.schluessel, self.server.uhr()
        koepfe = self.headers.get_all(KOPF) or []
        treffer = _ZEICHEN.fullmatch(koepfe[0]) if len(koepfe) == 1 else None
        if not schluessel or treffer is None:
            return False
        zeit = int(treffer[1])
        if abs(jetzt - zeit) > FENSTER_S:
            return False
        if not hmac.compare_digest(koepfe[0], zeichen(schluessel, self.command, self.path, koerper, zeit)):
            return False
        return self.command != "POST" or self.server.verbraucht.nehmen(koepfe[0], zeit, jetzt)

    def _stand(self, _: bytes) -> None:
        self._sende(200, {"ok": True, "dienst": "desktop-starter", **self.server.starter.stand()})

    def _lauf(self, koerper: bytes) -> None:
        daten = _lesen(koerper, _LAUF)
        if daten is None:
            return self._nein(*_FALSCH)
        grund = self.server.starter.beginnen(daten["id"], daten["auftrag"], daten["app"], trocken=daten["trocken"],
                                             grenze_s=daten["grenze_s"])
        if grund is not None:
            return self._nein(409, grund)
        self._sende(200, {"ok": True})

    def _stopp(self, koerper: bytes) -> None:
        daten = _lesen(koerper, _STOPP)
        # Der Starter hielte bei einer unmöglichen Kennung nichts an und sagte trotzdem ja.
        if daten is None or not kennung_gilt(daten["id"]):
            return self._nein(*_FALSCH)
        if not self.server.starter.stoppen(daten["id"]):
            return self._nein(503, "reagiert_nicht")
        self._sende(200, {"ok": True})

    def _nein(self, status: int, grund: str) -> None:
        self._sende(status, {"ok": False, "grund": grund})


def _lesen(koerper: bytes, felder: dict[str, type]) -> dict[str, Any] | None:
    """Das JSON, wenn es genau diese Felder mit genau diesen Typen hat, sonst ``None``."""
    try:
        daten = json.loads(koerper)
    except (ValueError, RecursionError):
        return None
    if type(daten) is not dict or daten.keys() != felder.keys():
        return None
    # ``type`` statt ``isinstance``: Für Python ist ``True`` auch eine Zahl.
    return daten if all(type(daten[name]) is typ for name, typ in felder.items()) else None


def server_bauen(e: Einstellungen, starter: Starter, *, uhr: Callable[[], float] = time.time) -> ThreadingHTTPServer:
    """Bindet den Port, bedient aber noch nicht. ``OSError``, wenn er belegt ist."""
    server = _Server((ADRESSE, e.port), _Anfrage)
    server.starter, server.schluessel, server.uhr, server.verbraucht = starter, e.schluessel, uhr, _Verbraucht()
    return server


# --- Start und Ende -------------------------------------------------------------------------


def _maengel(e: Einstellungen) -> list[str]:
    """Was fehlt, bevor ein Lauf beginnen kann. Der Dienst läuft trotzdem und nennt den Grund auch dem Aufrufer."""
    maengel = []
    if not e.schluessel:
        maengel.append("Es gilt kein Schlüssel, also wird jede Anfrage abgelehnt. Er kommt aus "
                       "VIBEMIND_SPRACHE_SCHLUESSEL oder VIBEMIND_SPRACHE_SCHLUESSEL_FILE.")
    grund = installation(e.exe)
    if grund == "zweiter_unvollstaendig":
        maengel.append("Das fremde Programm ist unvollständig installiert: Sein mitgeliefertes Gehirn ist nicht da.")
    elif grund is not None:
        maengel.append("Das fremde Programm ist nicht eingerichtet. Seinen Ort nennt VIBEMIND_DESKTOP_FREEFALL_EXE.")
    if not e.abo_url:
        maengel.append("Der Abo-Zugang ist nicht eingerichtet. Seine Adresse nennt VIBEMIND_DESKTOP_FREEFALL_ABO_URL.")
    return maengel


def main(argv: Sequence[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="python -m spaces.desktop.starter",
        description="Starter des Desktop-Space für den zweiten Ausführer. Einstellungen kommen aus der Umgebung.",
    ).parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    sage = sprachdienst._sage
    try:
        e = laden()
    except EinstellungsFehler as fehler:
        sage(str(fehler))
        return 2
    starter = Starter(e)
    try:
        server = server_bauen(e, starter)
    except OSError:
        sage(f"Port {e.port} ist belegt oder gesperrt. Läuft der Starter schon? Einen anderen Port setzt "
             "VIBEMIND_DESKTOP_STARTER_PORT.")
        return 2
    beendet = False

    def strg_c(*_: Any) -> None:
        nonlocal beendet        # nur ein Merker: Der Hauptfaden räumt auf, nicht die Unterbrechung
        beendet = True

    vorher = signal.signal(signal.SIGINT, strg_c)
    threading.Thread(target=server.serve_forever, args=(_WARTETAKT_S,), name="starter-http", daemon=True).start()
    sage(f"Starter läuft auf http://{ADRESSE}:{server.server_address[1]}. Beenden: Strg+C.")
    for mangel in _maengel(e):
        sage(mangel)
    try:
        while not beendet:
            time.sleep(_WARTETAKT_S)
    finally:
        sage("Starter wird beendet. Ein laufender Auftrag wird angehalten, das dauert einige Sekunden.")
        # Zuerst der Lauf; ab da nimmt der Starter auch keinen neuen an. Wiese der Port ab, solange das Programm noch
        # klickt, hielte das Gehirn den Starter für weg und gäbe die Maus frei.
        starter.schliessen()
        server.shutdown()
        server.server_close()
        signal.signal(signal.SIGINT, vorher)
    return 0

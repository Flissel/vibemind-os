"""Start und Ende des Entwurfsdienstes: verbindet Ablage, Laeufer, Steuerung und Auslieferung.

Beide Ports sind gebunden, bevor irgendetwas veraendert wird. Eine zweite Instanz scheitert daran und
erklaert deshalb nie den laufenden Auftrag der ersten fuer unterbrochen.
"""
from __future__ import annotations

import logging
import os
import signal
import sqlite3
import sys
import threading
import time
from functools import partial

from spaces.entwurf import auslieferung, aussehen, steuerung
from spaces.entwurf.ablage import Ablage
from spaces.entwurf.einstellungen import Einstellungen, EinstellungsFehler, lesen
from spaces.entwurf.laeufer import Laeufer
from spaces.entwurf.netz import Server
from spaces.entwurf.werkzeug import Werkzeug

LOG = logging.getLogger(__name__)

# Zusammen bleibt `beenden` damit unter 5 s: zweimal hoechstens ein Takt und dazwischen das Warten.
_TAKT_S = 0.25
_LAEUFER_FRIST_S = 3.0


class Dienst:
    """Bindet beim Anlegen beide Ports (OSError, wenn einer belegt ist) und veraendert sonst nichts."""

    def __init__(self, e: Einstellungen, **laeufer_optionen: object) -> None:
        self._ablage = Ablage(e.daten, einrichten=False)
        self._stopp = threading.Event()
        self._laeufer = Laeufer(
            self._ablage, Werkzeug(e.werkzeug_url, e.werkzeug_token), stopp=self._stopp, vorgabe_marke=e.marke,
            aussehen_holen=partial(aussehen.holen, e.marketing_url, e.aussehen_schluessel), **laeufer_optionen)
        self._steuerung = steuerung.bauen(self._ablage, e.schluessel, e.port_steuerung)
        try:
            self._auslieferung = auslieferung.bauen(self._ablage, e.port_auslieferung)
        except BaseException:
            self._steuerung.server_close()
            raise
        # daemon: Der Laeufer kann noch in einer Anfrage haengen, wenn der Prozess enden soll.
        self._laeufer_faden = threading.Thread(target=self._laeufer.schleife, name="entwurf-laeufer", daemon=True)
        self._steuerung_faden = _server_faden(self._steuerung, "entwurf-steuerung")
        self._auslieferung_faden = _server_faden(self._auslieferung, "entwurf-auslieferung")

    @property
    def ports(self) -> tuple[int, int]:
        """Steuerung und Auslieferung."""
        return self._steuerung.server_port, self._auslieferung.server_port

    def starten(self) -> None:
        """Raeumt auf und startet die Faeden. OSError oder sqlite3.Error, wenn der Datenordner nicht nutzbar ist."""
        self._ablage.einrichten()
        self._laeufer.beim_start()
        for faden in (self._auslieferung_faden, self._laeufer_faden, self._steuerung_faden):
            faden.start()

    def beenden(self) -> None:
        """Haelt alles an, in unter 5 s. Was dann noch baut, schliesst der naechste Start ab."""
        # Zuerst die Steuerung: Danach nimmt niemand mehr einen Auftrag an, den keiner baut.
        _schliessen(self._steuerung, self._steuerung_faden)
        self._stopp.set()
        if self._laeufer_faden.is_alive():
            self._laeufer_faden.join(_LAEUFER_FRIST_S)
        _schliessen(self._auslieferung, self._auslieferung_faden)


def _server_faden(server: Server, name: str) -> threading.Thread:
    return threading.Thread(target=server.serve_forever, args=(_TAKT_S,), name=name, daemon=True)


def _schliessen(server: Server, faden: threading.Thread) -> None:
    if faden.is_alive():  # ohne laufendes `serve_forever` wartete `shutdown` fuer immer
        server.shutdown()
    server.server_close()


def main() -> int:
    """0 nach Strg+C oder einem Signal; 2, wenn der Dienst nicht starten kann."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Kein threading.Event: Der Griff laeuft im selben Faden wie das Warten und koennte sich an dessen Sperre
    # selbst blockieren.
    signale: list[int] = []
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK gibt es nur unter Windows
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda nummer, _: signale.append(nummer))

    try:
        e = lesen(os.environ)
    except EinstellungsFehler as fehler:
        return _startet_nicht(str(fehler))
    try:
        dienst = Dienst(e)
    except OSError:
        return _startet_nicht(f"Port {e.port_steuerung} oder {e.port_auslieferung} ist belegt oder gesperrt"
                              " (ENTWURF_PORT, ENTWURF_AUSLIEFERUNG_PORT)")
    try:
        try:
            dienst.starten()
        except (OSError, sqlite3.Error):
            return _startet_nicht("Der Datenordner ist nicht benutzbar (ENTWURF_DATEN)")
        LOG.info("Entwurfsdienst laeuft: Steuerung auf Port %d, Auslieferung auf Port %d", *dienst.ports)
        while not signale:
            time.sleep(0.2)
    finally:
        dienst.beenden()
    LOG.info("Entwurfsdienst beendet")
    return 0


def _startet_nicht(satz: str) -> int:
    print(f"Der Entwurfsdienst startet nicht: {satz}", file=sys.stderr)
    return 2

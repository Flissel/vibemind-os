"""Der Sprachdienst als Dienst: Zusammenbau, Auskunft über HTTP, Start und Ende.

Wege, nur an diesem Rechner und nie aus einer Webseite:

* ``GET  /healthz``  läuft er, nimmt er auf, steht das Modell, gibt es einen Schlüssel, wie steht die schnelle Spur
                     (``aus``, ``trocken``, ``an``), liegt der Not-Aus (``null``: nicht lesbar), wo wird erkannt
                     (``erkennung``: ``lokal`` oder ``dienst``) und liegt der Schlüssel für den Dienst
                     (``dienst_schluessel``; ``null`` bei ``lokal``). Adresse und Modell des Dienstes nennt er nicht.
* ``GET  /stand``    die Art der letzten Meldung und ob noch etwas offen ist, nie ihr Text
* ``POST /stopp``    anhalten, wie per Zuruf

Keiner nimmt Text oder Ton an: Sonst ließe jedes Programm am Rechner seine Sätze hier als gesprochen belegen.
Aus einer Anfrage steht nie etwas im Log.

Fäden: Der Hauptfaden zeigt das Fenster, denn tkinter verlangt ihn, und wartet auf Strg+C. HTTP und Tasten laufen
nebenher. Die Tasten erst, wenn das Fenster steht: Sein Entstehen kann einmal den Fokus kosten, und das soll nicht
in eine Aufnahme fallen.

Ob der Dienst klare Befehle selbst ausführt, sagt ``VIBEMIND_SPRACHE_SCHNELL``; ohne Angabe nicht. Der Not-Aus gilt
immer.

Fällt die Anzeige aus, sagt der Dienst es, und nichts Gesprochenes startet mehr (``Ablauf.anzeige_ausgefallen``).
Zweimal Esc wirkt weiter, denn ein übergebener Auftrag kann noch laufen.

Bei ``VIBEMIND_SPRACHE_ERKENNUNG=dienst`` verlässt jede Aufnahme den PC; das sagt er beim Start. Kommt vom Dienst
nichts Brauchbares, erkennt der PC den Satz selbst (``erkenner_dienst.MitRueckfall``).

Ungetestet: der Betrieb mit echtem Mikrofon, Fenster und Tasten. Die Tests setzen dafür Attrappen ein.
"""
from __future__ import annotations

import argparse
import gc
import json
import logging
import os
import signal
import socket
import socketserver
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Sequence

from spaces.desktop import aufgaben
from spaces.desktop.app_start import PROGRAMME

from .ablauf import Ablauf
from .anzeige import AnzeigeFehler, FensterAnzeige, StilleAnzeige
from .aufnahme import KeinMikrofon, SounddeviceMikrofon
from .einstellungen import AUS, DIENST, Einstellungen, EinstellungsFehler, laden
from .erkenner import Erkenner, WhisperErkenner
from .erkenner_dienst import DienstErkenner, MitRueckfall
from .protokoll import Protokoll
from .schnell import SchnelleSpur
from .taste import TAKT_S, TastenWaechter, windows_tasten
from .uebergabe import Klient, not_aus_setzen

LOG = logging.getLogger("desktop.sprache.dienst")

ADRESSE = "127.0.0.1"
HINWEIS = ", ".join(eintrag["name"] for eintrag in PROGRAMME.values())     # für den Erkenner
_WARTETAKT_S = 0.2      # so oft sieht der Hauptfaden nach, ob Strg+C kam


def _sage(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


# --- HTTP -----------------------------------------------------------------------------------


class _Server(ThreadingHTTPServer):
    wege: dict[str, tuple[str, Callable[[], dict[str, Any]]]]      # Weg -> Methode und Antwort

    # Unter Windows hieße „wiederverwenden“, dass sich ein zweites Programm auf denselben Port setzen darf.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Nicht HTTPServer.server_bind: Das fragte das Netz nach dem Namen dieses Rechners.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = ADRESSE, self.server_address[1]

    def handle_error(self, request: Any, client_address: Any) -> None:
        LOG.warning("Anfrage gescheitert (%s)", type(sys.exc_info()[1]).__name__)


class _Anfrage(BaseHTTPRequestHandler):
    server: _Server
    timeout = 5.0       # sonst hielte eine halbe Anfrage ihren Faden für immer

    def __getattr__(self, name: str) -> Any:
        if name.startswith("do_"):      # jede Methode, auch eine erfundene: Über sie entscheidet die Liste der Wege
            return self._antworten
        raise AttributeError(name)

    def log_message(self, format: str, *args: Any) -> None:
        pass            # die Vorgabe schriebe jede Anfragezeile nach stderr

    def _antworten(self) -> None:
        if not self._erlaubt():
            return self._sende(403, {"ok": False, "grund": "nur_lokal"})
        weg = self.server.wege.get(self.path)
        if weg is None:
            return self._sende(404, {"ok": False, "grund": "unbekannt"})
        methode, antworte = weg
        if self.command != methode:
            return self._sende(405, {"ok": False, "grund": "falsche_methode"}, Allow=methode)
        self._sende(200, antworte())

    def _erlaubt(self) -> bool:
        """Der Host-Kopf hält eine Webseite ab, deren Name auf diesen Rechner zeigt, die anderen beiden jede andere."""
        port = self.server.server_port
        host = self.headers.get_all("Host") or []
        return (len(host) == 1 and host[0].strip().lower() in (f"{ADRESSE}:{port}", f"localhost:{port}")
                and "Origin" not in self.headers and "Sec-Fetch-Site" not in self.headers)

    def _sende(self, status: int, daten: dict[str, Any], **koepfe: str) -> None:
        roh = json.dumps(daten).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(roh)))
        self.send_header("Cache-Control", "no-store")
        for name, wert in koepfe.items():
            self.send_header(name, wert)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(roh)


def _not_aus_liegt() -> bool | None:
    """``None``: Der Aufgaben-Ordner ist nicht eingestellt oder nicht lesbar."""
    try:
        return aufgaben.not_aus()
    except Exception:       # der Text kann einen Pfad enthalten
        return None


def _dienst_schluessel(einstellungen: Einstellungen, erkenner: Erkenner) -> bool | None:
    """``None`` bei ``lokal``, und wenn der Erkenner keinen Teil für den Dienst hat: Dann weiß es niemand."""
    if einstellungen.erkennung != DIENST:
        return None
    da = getattr(getattr(erkenner, "dienst", None), "schluessel_da", None)
    return bool(da()) if callable(da) else None


def server_bauen(einstellungen: Einstellungen, ablauf: Ablauf, anzeige: StilleAnzeige | FensterAnzeige,
                 erkenner: Erkenner) -> ThreadingHTTPServer:
    """Bindet den Port, bedient aber noch nicht. ``OSError``, wenn er belegt ist.

    ``anzeige`` bleibt hier ungenutzt: Was sie zeigt, steht in ``ablauf.letzte``, auch wenn das Fenster ausfällt.
    """
    def healthz() -> dict[str, Any]:
        return {"ok": True, "dienst": "desktop-sprache", "mikrofon": einstellungen.mikrofon and not ablauf.blind,
                "erkenner": erkenner.stand(), "schluessel": bool(einstellungen.schluessel),
                "schnell": einstellungen.schnell, "not_aus": _not_aus_liegt(), "erkennung": einstellungen.erkennung,
                "dienst_schluessel": _dienst_schluessel(einstellungen, erkenner)}

    def stand() -> dict[str, Any]:
        # Ohne Text: Diesen Weg kann jedes Programm am Rechner rufen, und in der Meldung steht der gesprochene Satz.
        return {"art": ablauf.letzte.art, "offen": ablauf.offen()}

    def stopp() -> dict[str, Any]:
        ablauf.stopp(zuruf=True)
        return {"ok": True}

    server = _Server((ADRESSE, einstellungen.port), _Anfrage)
    server.wege = {"/healthz": ("GET", healthz), "/stand": ("GET", stand), "/stopp": ("POST", stopp)}
    return server


# --- Tasten und Fenster ---------------------------------------------------------------------


class _Tasten:
    """Der Tasten-Faden."""

    def __init__(self, ablauf: Ablauf, taste_code: int) -> None:
        gedrueckt, andere = windows_tasten(taste_code)
        self._waechter = TastenWaechter(taste_code=taste_code, gedrueckt=gedrueckt, andere=andere,
                                        auf_druck=ablauf.druck, auf_los=ablauf.los, auf_abbruch=ablauf.abbruch,
                                        auf_stopp=ablauf.stopp)
        self._schluss = threading.Event()
        self._faden: threading.Thread | None = None

    def starten(self) -> None:
        if self._faden is None:
            faden = threading.Thread(target=self._laufen, name="sprache-tasten", daemon=True)
            faden.start()
            self._faden = faden

    def schliessen(self) -> None:
        self._schluss.set()
        if self._faden is not None:
            self._faden.join(1.0)       # länger nicht: Er kann gerade ein Mikrofon öffnen, das hängt

    def _laufen(self) -> None:
        while not self._schluss.wait(TAKT_S):
            self._waechter.takt()


def _mit_fenster(anzeige: FensterAnzeige, ablauf: Ablauf, tasten: _Tasten, beendet: Callable[[], bool]) -> None:
    """Zeigt das Fenster bis zu seinem Ende. War das nicht gewollt, bleibt nur das Anhalten."""
    grund = "Fenster geschlossen"
    try:
        anzeige.laufen(tasten.starten)
    except Exception as fehler:
        grund = str(fehler) if isinstance(fehler, AnzeigeFehler) else type(fehler).__name__
    ausgefallen = not beendet()
    if ausgefallen:
        ablauf.anzeige_ausgefallen()    # zuerst: Ab jetzt sieht niemand mehr, was gleich startete
    gc.collect()    # hier im Hauptfaden: Räumt ein anderer Faden die Reste weg, bricht tkinter den Prozess ab
    if not ausgefallen:
        return
    tasten.starten()
    _sage(f"Die Anzeige ist ausgefallen ({grund}). Ohne sie nimmt der Sprachdienst nichts mehr auf, und kein "
          "Satz startet mehr. Zweimal Esc hält weiter an, was schon läuft. "
          "Zum Beheben beenden (Strg+C) und neu starten.")


# --- Zusammenbau, Start und Ende ------------------------------------------------------------


@dataclass
class _Teile:
    erkenner: Erkenner
    anzeige: StilleAnzeige | FensterAnzeige
    ablauf: Ablauf
    tasten: _Tasten | None


def _bauen(einstellungen: Einstellungen) -> _Teile:
    """Alle Teile, ohne etwas zu öffnen: kein Mikrofon, kein Fenster, kein Modell, keine Taste."""
    an = einstellungen.mikrofon
    mit_spur = einstellungen.schnell != AUS
    lokal = WhisperErkenner(einstellungen.modell, sprache=einstellungen.sprache,
                            hinweis=HINWEIS if mit_spur else None, geraet=einstellungen.geraet)
    erkenner: Erkenner = lokal
    if einstellungen.erkennung == DIENST:      # der PC bleibt da: Er erkennt, wenn der Dienst nicht kann
        erkenner = MitRueckfall(DienstErkenner(einstellungen.dienst_url, einstellungen.dienst_modell,
                                               einstellungen.dienst_schluessel_datei, einstellungen.dienst_frist_s),
                                lokal)
    anzeige = FensterAnzeige() if an else StilleAnzeige()
    protokoll = Protokoll(einstellungen.protokoll) if einstellungen.protokoll is not None else None
    ablauf = Ablauf(erkenner=erkenner, mikrofon=SounddeviceMikrofon() if an else KeinMikrofon(),
                    klient=Klient(einstellungen.brain_url, einstellungen.schluessel), zeige=anzeige.zeige,
                    bedenkzeit_s=einstellungen.bedenkzeit_s, not_aus=not_aus_setzen,
                    protokoll=protokoll, not_aus_liegt=aufgaben.not_aus,
                    schnell=SchnelleSpur(trocken=einstellungen.schnell != "an") if mit_spur else None)
    return _Teile(erkenner, anzeige, ablauf, _Tasten(ablauf, einstellungen.taste_code) if an else None)


def main(argv: Sequence[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="python -m spaces.desktop.sprache",
        description="Sprachdienst des Desktop-Space. Einstellungen kommen aus der Umgebung, siehe README.md.",
    ).parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("desktop.sprache.erkenner").setLevel(logging.INFO)    # Messwerte je Satz, nie der Satz
    try:
        einstellungen = laden()
    except EinstellungsFehler as fehler:
        _sage(str(fehler))
        return 2
    os.environ.pop("VIBEMIND_SPRACHE_SCHLUESSEL", None)     # sonst erbt ihn jedes Programm der schnellen Spur
    teile = _bauen(einstellungen)
    try:
        server = server_bauen(einstellungen, teile.ablauf, teile.anzeige, teile.erkenner)
    except OSError:
        teile.ablauf.schliessen()
        _sage(f"Port {einstellungen.port} ist belegt oder gesperrt. Läuft der Sprachdienst schon? Einen anderen Port "
              "setzt VIBEMIND_SPRACHE_PORT.")
        return 2
    beendet = False

    def strg_c(*_: Any) -> None:
        nonlocal beendet        # nur Merker, keine Sperre: Der Hauptfaden könnte sie gerade selbst halten
        beendet = True
        if isinstance(teile.anzeige, FensterAnzeige):
            teile.anzeige.schliessen()

    vorher = signal.signal(signal.SIGINT, strg_c)
    threading.Thread(target=server.serve_forever, args=(_WARTETAKT_S,), name="sprache-http", daemon=True).start()
    _sage(f"Sprachdienst läuft auf http://{ADRESSE}:{server.server_address[1]}, "
          f"Mikrofon {'an' if einstellungen.mikrofon else 'aus'}. Beenden: Strg+C.")
    if einstellungen.erkennung == DIENST:
        # Ohne Adresse und Modell: Diese Zeile kann in einem geteilten Fenster stehen.
        _sage("Erkannt wird über einen Dienst: Jede Aufnahme verlässt den PC. Kann er nicht, erkennt der PC den Satz "
              "selbst. Zurück: VIBEMIND_SPRACHE_ERKENNUNG=lokal.")
    try:
        if teile.tasten is not None and isinstance(teile.anzeige, FensterAnzeige):
            _mit_fenster(teile.anzeige, teile.ablauf, teile.tasten, lambda: beendet)
        while not beendet:
            time.sleep(_WARTETAKT_S)
    finally:
        _sage("Sprachdienst wird beendet. Das kann bis zu 45 Sekunden dauern, wenn gerade noch angehalten wird. "
              "Ein schon übergebener Auftrag läuft weiter.")
        # Zuerst HTTP und Tasten: Beim Schließen nimmt der Ablauf keinen Stopp mehr an, also soll ihn niemand zusagen.
        server.shutdown()
        server.server_close()
        if teile.tasten is not None:
            teile.tasten.schliessen()
        teile.ablauf.schliessen()
        signal.signal(signal.SIGINT, vorher)
    return 0

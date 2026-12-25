"""Laura fuer genau einen Messlauf starten und danach sauber beenden (Schritt 3).

Wie am 22.12. von Hand: eigener Arbeitsordner, eigener Wegwerf-Zugang, die Projekte des Betreibers bleiben
unberuehrt. Gestartet wird ``[<VORBILD_LAURA_PYTHON>, "-m", "laura.main"]`` in einem frischen Wegwerf-Ordner, der
zugleich ``LAURA_WORKSPACE`` ist. Laura legt ``.env``-Dateien vom Arbeitsordner aufwaerts nur per ``setdefault`` ueber
ihre Umgebung; darum setzt ``kind_umgebung`` alle Werte, auf die es ankommt, ausdruecklich (Schluessel leer), und
liegt eine ``.env`` ueber dem Ordner, startet Laura gar nicht. Die Spracherkennung rechnet auf dem Prozessor, denn die
Bilderzeugung hat auf der Grafikkarte Vorrang; Modelle kommen nur aus dem Zwischenspeicher (``HF_HUB_OFFLINE``).

Beendet wird nur die eigene Prozessnummer samt Kindern; PID und Startzeit kennt der Ablauf, damit ein neu gestarteter
Arbeiter einen verwaisten Lauf findet (``verwaist_beenden``).
"""
from __future__ import annotations

import logging
import os
import secrets
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

import psutil

from spaces.video.regie.katalog.laura_client import LauraClient, LauraFehler

from .zustand import prozess_pruefen

SATZ_UNGEPRUEFT = "Startzeit der früheren Laura nicht lesbar; beendet wird nichts."

LOG = logging.getLogger("regie.uebernahme.laura_lauf")

PYTHON_VARIABLE = "VORBILD_LAURA_PYTHON"
BEREIT_S = 120.0
ENV_SUCHTIEFE = 6                     # Laura sucht 4 Ebenen aufwaerts; zwei mehr zur Sicherheit
UMGEBUNG_ERLAUBT = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT", "USERPROFILE",
                    "LOCALAPPDATA", "APPDATA", "HOMEDRIVE", "HOMEPATH", "NUMBER_OF_PROCESSORS",
                    "PROCESSOR_ARCHITECTURE", "HF_HOME", "XDG_CACHE_HOME", "LAURA_FFMPEG", "LAURA_FFPROBE",
                    "LAURA_FONT")
# Ausdruecklich leer, damit eine Vorgabe von aussen nicht greift. Schluessel fremder Dienste stehen hier nicht: Laura
# bekommt nur die Erlaubnisliste oben, und ``.env``-Dateien liest sie nicht, weil der Start dann verweigert wird.
UMGEBUNG_LEER = ("DATABASE_URL", "LAURA_ANALYSIS_URL", "LAURA_STORAGE_URL", "LAURA_STORAGE_KEY",
                 "LAURA_LIVEPORTRAIT_URL", "ANTHROPIC_API_KEY")


class LauraStartFehler(RuntimeError):
    """Laura laeuft fuer diesen Lauf nicht; der Satz nennt keinen Pfad."""


class Prozess(Protocol):
    pid: int

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def kind_umgebung(quelle: Mapping[str, str], *, port: int, token: str, ordner: Path) -> dict[str, str]:
    """Umgebung fuer Laura: Erlaubtes aus ``quelle``, dazu feste Werte; Schluessel und fremde Dienste leer."""
    env = {name: quelle[name] for name in UMGEBUNG_ERLAUBT if quelle.get(name)}
    env.update({name: "" for name in UMGEBUNG_LEER})
    env.update({"LAURA_HOST": "127.0.0.1", "LAURA_PORT": str(port), "LAURA_TOKEN": token,
                "LAURA_WORKSPACE": str(ordner), "LAURA_ASR_DEVICE": "cpu", "LAURA_AUTO_ANALYZE": "0",
                "LAURA_AUTO_ROUGH_CUT": "0", "HF_HUB_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"})
    return env


def freier_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def baum_beenden(pid: int) -> None:
    """Prozess ``pid`` samt Kindern beenden: unter Windows ``taskkill /PID <pid> /T /F`` (feste Argumentliste)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=30,
                       check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return
    try:
        eltern = psutil.Process(pid)
        for kind in eltern.children(recursive=True):
            kind.kill()
        eltern.kill()
    except psutil.Error:
        pass


def _starten(argv: list[str], *, cwd: Path, env: dict[str, str]) -> Prozess:
    protokoll = open(cwd.parent / "laura-letzter-lauf.log", "wb")  # noqa: SIM115 - lebt so lange wie der Prozess
    try:
        return subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=protokoll,
                                stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        protokoll.close()


def _client_fuer(basis: str, token: str) -> LauraClient:
    return LauraClient(basis=basis, token=token, zeitlimit_s=30.0)


def _startzeit(pid: int) -> float:
    try:
        return psutil.Process(pid).create_time()
    except psutil.Error:
        return time.time()


def _env_darueber(ordner: Path) -> bool:
    """Liegt eine ``.env`` im Ordner oder einer der Ebenen darueber, die Laura liest? (Nur das Dasein, kein Lesen.)"""
    stelle = ordner.resolve()
    for _ in range(ENV_SUCHTIEFE):
        if (stelle / ".env").exists():
            return True
        if stelle.parent == stelle:
            return False
        stelle = stelle.parent
    return False


class LauraLauf:
    """Kontextmanager: beim Eintritt laeuft Laura und antwortet, beim Austritt ist sie beendet und der Ordner weg."""

    def __init__(self, python: Path, arbeitsordner: Path, *,
                 starten: Callable[..., Prozess] = _starten,
                 beenden: Callable[[int], None] = baum_beenden,
                 client_fuer: Callable[[str, str], Any] = _client_fuer,
                 startzeit_von: Callable[[int], float] = _startzeit,
                 bereit_s: float = BEREIT_S,
                 schlafen: Callable[[float], None] = time.sleep,
                 uhr: Callable[[], float] = time.monotonic,
                 gestartet: Callable[[int, float], None] | None = None) -> None:
        """``gestartet(pid, startzeit)`` kommt, sobald der Prozess laeuft, vor dem Warten auf Bereitschaft
        (Pruefung, Fund 2: so findet ein Neustart auch eine Laura, die nie bereit wurde)."""
        self._gestartet = gestartet
        self.python = Path(python)
        self.ordner = Path(arbeitsordner)
        self._starten, self._beenden, self._client_fuer = starten, beenden, client_fuer
        self._startzeit_von = startzeit_von
        self.bereit_s, self._schlafen, self._uhr = bereit_s, schlafen, uhr
        self._prozess: Prozess | None = None
        self.client: Any = None
        self.pid = 0
        self.startzeit = 0.0

    def __enter__(self) -> LauraLauf:
        try:
            gibt_python = self.python.is_file()
        except OSError:
            gibt_python = False
        if not gibt_python:
            raise LauraStartFehler(f"Laura ist nicht eingerichtet ({PYTHON_VARIABLE} zeigt auf keine Datei).")
        self.ordner.parent.mkdir(parents=True, exist_ok=True)
        if _env_darueber(self.ordner.parent):
            raise LauraStartFehler("Über dem Arbeitsordner liegt eine .env; Laura startet dort nicht.")
        try:
            self.ordner.mkdir()
        except OSError:
            raise LauraStartFehler("Der Arbeitsordner für Laura lässt sich nicht frisch anlegen.") from None
        try:
            port, token = freier_port(), secrets.token_urlsafe(24)
            env = kind_umgebung(os.environ, port=port, token=token, ordner=self.ordner)
            try:
                self._prozess = self._starten([str(self.python), "-m", "laura.main"], cwd=self.ordner, env=env)
            except OSError:
                raise LauraStartFehler("Laura lässt sich nicht starten.") from None
            self.pid = self._prozess.pid
            self.startzeit = self._startzeit_von(self.pid)
            if self._gestartet is not None:
                self._gestartet(self.pid, self.startzeit)
            self.client = self._client_fuer(f"http://127.0.0.1:{port}", token)
            self._warten()
        except BaseException:
            self._aufraeumen()
            raise
        LOG.info("Laura laeuft (PID %s)", self.pid)
        return self

    def _warten(self) -> None:
        beginn = self._uhr()
        while True:
            if self._prozess is not None and self._prozess.poll() is not None:
                raise LauraStartFehler("Laura ist beim Start beendet.")
            try:
                self.client.erreichbar()
                return
            except LauraFehler:
                pass
            if self._uhr() - beginn > self.bereit_s:
                raise LauraStartFehler(f"Laura ist nicht in {self.bereit_s:g} Sekunden bereit.")
            self._schlafen(1.0)

    def _aufraeumen(self) -> None:
        if self._prozess is not None and self._prozess.poll() is None:
            try:
                self._beenden(self.pid)
                self._prozess.wait(timeout=30)
            except (OSError, subprocess.SubprocessError):
                LOG.warning("Laura (PID %s) laesst sich nicht sauber beenden", self.pid)
        self._prozess = None
        for _ in range(5):
            shutil.rmtree(self.ordner, ignore_errors=True)
            if not self.ordner.exists():
                return
            self._schlafen(1.0)
        LOG.warning("Arbeitsordner von Laura bleibt liegen; der naechste Start raeumt ihn")

    def __exit__(self, *_: object) -> None:
        self._aufraeumen()


def verwaist_beenden(pid: int, startzeit: float, *, beenden: Callable[[int], None] = baum_beenden,
                     pruefen: Callable[[int, float], bool | None] = prozess_pruefen) -> bool:
    """Beendet einen frueheren Lauf nur, wenn Prozessnummer UND Startzeit nachweislich passen; ``True``, wenn
    beendet. Ist die Startzeit nicht lesbar, wird nichts beendet (Nachpruefung E)."""
    passt = pruefen(pid, startzeit)
    if passt is None:
        LOG.warning(SATZ_UNGEPRUEFT)
        return False
    if not passt:
        return False
    beenden(pid)
    LOG.info("Verwaiste Laura (PID %s) beendet", pid)
    return True

"""Was bei der Claude-CLI mit den Argumenten der Tuer wirklich beim Modell ankommt (Schritt 5, zweiter Riegel).

Die Messung startet einen Platzhalter nur auf ``127.0.0.1`` mit freiem Port, laesst den Befehl der Tuer fuer eine
Anfrage mit Bildern und ``marketing_ohne_werkzeuge`` bauen (``TuerBefehlBauen``, vom Arbeiter hineingereicht: der
Code unter ``spaces/video/regie`` importiert nichts aus ``spaces/marketing``) und startet die CLI dagegen: ohne die
Anmeldung aus der Umgebung, mit Platzhalter-Schluessel, ``ANTHROPIC_BASE_URL`` auf dem Platzhalter, eigenem leerem
``CLAUDE_CONFIG_DIR`` in einem Wegwerf-Ordner, Telemetrie und Selbst-Aktualisierung aus, ohne Fenster und mit
Zeitlimit (danach wird der ganze Baum beendet). Aus jeder Anfrage an ``/v1/messages`` liest der Platzhalter die
Werkzeug-Eintraege, den System-Text und die Nachrichten.

Bestanden ist nur: mindestens eine Anfrage kam an, und jede enthaelt ausschliesslich ``Read`` und hoechstens den
Platzhalter ``DeferredToolPlaceholder`` in genau der ungefaehrlichen Form (``defer_loading`` wahr, ``input_schema``
ohne Eigenschaften und ohne Pflichtfelder); kein Eintrag mit ``type`` (Server-Werkzeuge), und im System-Text und in
den Nachrichten weder ``mcp__`` noch ``ToolSearch``. Alles andere, auch ein unlesbares Ergebnis oder keine Anfrage,
ist nicht bestanden mit festem Satz. Der Wegwerf-Ordner wird immer geloescht. Nichts aus der Ausgabe der CLI und
nichts aus den Anfragen gelangt in einen Satz, in den Zustand oder ins Log.

Was das belegt und was nicht: Im Arbeiter laeuft die Messung mit leerer Konfiguration und ohne Anmeldung. Sie zeigt,
dass die Argumente der Tuer bei dieser CLI-Fassung halten, nicht, was ein angemeldetes Konto zusaetzlich mitbraechte.
Dafuer stehen die Variable ``ENABLE_CLAUDEAI_MCP_SERVERS=false`` in der Tuer und die Probe von Hand mit
``VORBILD_UEBERNAHME_CLI_PROBE=echt`` (echte Konfiguration des Benutzers, Ausroll-Anleitung Schritt 5).

Ein bestandenes Ergebnis gilt im laufenden Prozess ``GILT_S`` (6 Stunden), gebunden an Pfad, Groesse und
Aenderungszeit der CLI-Datei; ein nicht bestandenes wird nie gemerkt.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .modell import SYSTEM

LOG = logging.getLogger("regie.uebernahme.cli_messung")

ZEITLIMIT_S = 120.0
GILT_S = 6 * 3600.0
ANFRAGE_MAX = 16 * 1024 * 1024
TIEFE_MAX = 64
PLATZHALTER_SCHLUESSEL = "platzhalter-kein-schluessel"
EINGABE = "Sag Hallo."
ANTWORT_TEXT = "Platzhalter-Antwort"
LESEN = "Read"
PLATZHALTER = "DeferredToolPlaceholder"
VERBOTEN_IM_TEXT = ("mcp__", "ToolSearch")
_PLATZHALTER_FELDER = frozenset({"name", "description", "input_schema", "defer_loading"})
_SCHEMA_FELDER = frozenset({"type", "properties", "required", "additionalProperties", "$schema"})
# Alles, was die CLI an einen anderen Ort als den Platzhalter lenken oder ihr eine Anmeldung geben koennte.
_UMLEITUNG = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
              "CLAUDE_CODE_OAUTH_TOKEN", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")

SATZ_BEFEHL = "Der Befehl der Modell-Tür ließ sich nicht bauen (vielleicht fehlt die Claude-CLI); die Übernahme wartet."
SATZ_MESSUNG = "Die Messung an der Claude-CLI ist nicht gelungen; die Übernahme wartet."
SATZ_WERKZEUGE = ("Mit den Argumenten der Tür kommt bei der Claude-CLI mehr als das Lese-Werkzeug beim Modell an; "
                  "die Übernahme wartet.")


@dataclass(frozen=True)
class TuerBefehl:
    """Was die Tuer fuer eine Anfrage starten wuerde: Argumentliste, Umgebung und Dateien, die danach weg muessen
    (etwa die Datei mit dem System-Text)."""

    argv: list[str]
    umgebung: dict[str, str]
    aufraeumen: tuple[str, ...] = ()


# (System-Text, Bildordner) -> Befehl der Tuer fuer eine Anfrage mit Bildern und marketing_ohne_werkzeuge
TuerBefehlBauen = Callable[[str, str], TuerBefehl]


@dataclass(frozen=True)
class Ergebnis:
    """``satz`` ist ``None`` genau dann, wenn bestanden. ``namen`` (Werkzeugnamen je Anfrage) nur fuer die Probe."""

    satz: str | None
    anfragen: int = 0
    namen: tuple[tuple[str, ...], ...] = ()
    gemerkt: bool = False

    @property
    def bestanden(self) -> bool:
        return self.satz is None


# --- Pruefung einer Anfrage ------------------------------------------------------------------------


def _platzhalter_harmlos(eintrag: dict) -> bool:
    if not set(eintrag) <= _PLATZHALTER_FELDER or eintrag.get("defer_loading") is not True:
        return False
    if not isinstance(eintrag.get("description", ""), str):
        return False
    schema = eintrag.get("input_schema")
    if not isinstance(schema, dict) or not set(schema) <= _SCHEMA_FELDER:
        return False
    return (schema.get("type", "object") == "object" and schema.get("properties", {}) == {}
            and schema.get("required", []) == [] and schema.get("additionalProperties", False) is False)


def _texte(wert: object, tiefe: int = 0) -> list[str] | None:
    """Alle Zeichenketten (auch Schluessel) in ``wert``; ``None``, wenn er zu tief geschachtelt ist."""
    if tiefe > TIEFE_MAX:
        return None
    if isinstance(wert, str):
        return [wert]
    teile: list[str] = []
    if isinstance(wert, dict):
        kinder: list[object] = [*wert.keys(), *wert.values()]
    elif isinstance(wert, list):
        kinder = list(wert)
    else:
        return teile
    for kind in kinder:
        innen = _texte(kind, tiefe + 1)
        if innen is None:
            return None
        teile += innen
    return teile


def werkzeuge_harmlos(koerper: dict) -> bool:
    """Eine gelesene Anfrage: nur ``Read`` und hoechstens der harmlose Platzhalter, je einmal; kein ``type``; im
    System-Text und in den Nachrichten weder ``mcp__`` noch ``ToolSearch``."""
    werkzeuge = koerper.get("tools", [])
    if not isinstance(werkzeuge, list):
        return False
    gesehen: set[str] = set()
    for eintrag in werkzeuge:
        if not isinstance(eintrag, dict) or "type" in eintrag:
            return False
        name = eintrag.get("name")
        if not isinstance(name, str) or name in gesehen:
            return False
        if name != LESEN and not (name == PLATZHALTER and _platzhalter_harmlos(eintrag)):
            return False
        gesehen.add(name)
    texte = _texte([koerper.get("system"), koerper.get("messages")])
    if texte is None:
        return False
    return not any(verboten in text for text in texte for verboten in VERBOTEN_IM_TEXT)


# --- Platzhalter -----------------------------------------------------------------------------------


def _sse(ereignis: str, daten: dict) -> bytes:
    return f"event: {ereignis}\ndata: {json.dumps(daten)}\n\n".encode("utf-8")


def _antwort(strom: bool) -> tuple[str, bytes]:
    nachricht = {"id": "msg_platzhalter", "type": "message", "role": "assistant", "model": "platzhalter",
                 "content": [], "stop_reason": None, "stop_sequence": None,
                 "usage": {"input_tokens": 1, "output_tokens": 1}}
    if not strom:
        fertig = {**nachricht, "content": [{"type": "text", "text": ANTWORT_TEXT}], "stop_reason": "end_turn"}
        return "application/json", json.dumps(fertig).encode("utf-8")
    return "text/event-stream", b"".join([
        _sse("message_start", {"type": "message_start", "message": nachricht}),
        _sse("content_block_start", {"type": "content_block_start", "index": 0,
                                     "content_block": {"type": "text", "text": ""}}),
        _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                     "delta": {"type": "text_delta", "text": ANTWORT_TEXT}}),
        _sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
        _sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 1}}),
        _sse("message_stop", {"type": "message_stop"}),
    ])


class _Platzhalter:
    """Antwortet wie das Modell mit einem kurzen Text und prueft jede Anfrage an ``/v1/messages``; nur 127.0.0.1."""

    def __init__(self) -> None:
        self.sperre = threading.Lock()
        self.anfragen = 0
        self.unpassend = False
        self.unlesbar = False
        self.namen: list[tuple[str, ...]] = []
        seite = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def _senden(self, status: int, art: str, roh: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self) -> None:  # noqa: N802
                self._senden(200, "application/json", b"{}")

            def do_POST(self) -> None:  # noqa: N802
                pfad = self.path.split("?", 1)[0]
                if not pfad.startswith("/v1/messages"):
                    self._senden(200, "application/json", b"{}")
                    return
                koerper = self._lesen()
                if koerper is None:
                    with seite.sperre:
                        seite.unlesbar = True
                    self._senden(400, "application/json", b'{"type": "error"}')
                    self.close_connection = True
                    return
                zaehlung = "count_tokens" in pfad
                harmlos = werkzeuge_harmlos(koerper)
                namen = tuple(str(e.get("name")) for e in koerper.get("tools") or [] if isinstance(e, dict)) \
                    if isinstance(koerper.get("tools"), list) else ("?",)
                with seite.sperre:
                    seite.unpassend = seite.unpassend or not harmlos
                    if not zaehlung:
                        seite.anfragen += 1
                        seite.namen.append(namen)
                if zaehlung:
                    self._senden(200, "application/json", b'{"input_tokens": 1}')
                    return
                self._senden(200, *_antwort(koerper.get("stream") is True))

            def _lesen(self) -> dict | None:
                if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding"):
                    return None
                try:
                    laenge = int(self.headers.get("Content-Length") or "")
                except ValueError:
                    return None
                if not 0 < laenge <= ANFRAGE_MAX:
                    return None
                try:
                    koerper = json.loads(self.rfile.read(laenge))
                except (ValueError, RecursionError):
                    return None
                if not isinstance(koerper, dict) or not isinstance(koerper.get("messages"), list):
                    return None
                return koerper

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.basis = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.faden = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.faden.start()

    def stoppen(self) -> None:
        self.server.shutdown()
        self.server.server_close()


# --- Lauf der CLI ----------------------------------------------------------------------------------


def _kind_umgebung(umgebung: dict[str, str], basis: str, konfig: Path | None) -> dict[str, str]:
    """Umgebung der Tuer ohne Anmeldung und ohne Umleitung, auf den Platzhalter gerichtet."""
    weg = {name.upper() for name in _UMLEITUNG}
    kind = {k: v for k, v in umgebung.items() if not k.upper().startswith("ANTHROPIC_") and k.upper() not in weg}
    kind.update({"ANTHROPIC_BASE_URL": basis, "ANTHROPIC_API_KEY": PLATZHALTER_SCHLUESSEL,
                 "DISABLE_TELEMETRY": "1", "DISABLE_AUTOUPDATER": "1", "DISABLE_ERROR_REPORTING": "1",
                 "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "NO_PROXY": "127.0.0.1"})
    if konfig is not None:
        kind["CLAUDE_CONFIG_DIR"] = str(konfig)
    return kind


def _baum_beenden(pid: int) -> None:
    """Die CLI samt allen Kindern beenden: unter Windows ueber den Baum der Prozessnummer, sonst die eigene Sitzung."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        LOG.warning("Die Claude-CLI liess sich nach dem Zeitlimit nicht ganz beenden.")


def _cli_laufen(argv: list[str], umgebung: dict[str, str], arbeit: Path, zeitlimit_s: float) -> bool:
    """``True``, wenn die CLI im Zeitlimit endete; ihre Ausgabe wird nicht gelesen."""
    prozess = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               cwd=str(arbeit), env=umgebung, text=True, encoding="utf-8",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                               start_new_session=os.name != "nt")
    try:
        prozess.communicate(EINGABE, timeout=zeitlimit_s)
        return True
    except subprocess.TimeoutExpired:
        _baum_beenden(prozess.pid)
        try:
            prozess.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            prozess.kill()
            prozess.communicate()
        return False
    except BaseException:
        _baum_beenden(prozess.pid)
        prozess.kill()
        raise


def laufen(argv: list[str], umgebung: dict[str, str], arbeit: Path, konfig: Path | None,
           zeitlimit_s: float) -> Ergebnis:
    """Ein Lauf der CLI gegen den Platzhalter; ``konfig`` ``None`` heisst: ``CLAUDE_CONFIG_DIR`` bleibt, wie es ist."""
    platzhalter = _Platzhalter()
    try:
        fertig = _cli_laufen(argv, _kind_umgebung(umgebung, platzhalter.basis, konfig), arbeit, zeitlimit_s)
    except (OSError, ValueError, subprocess.SubprocessError) as fehler:
        LOG.warning("Die Claude-CLI liess sich fuer die Messung nicht starten (%s).", type(fehler).__name__)
        return Ergebnis(SATZ_MESSUNG)
    finally:
        platzhalter.stoppen()
    with platzhalter.sperre:
        anfragen, namen = platzhalter.anfragen, tuple(platzhalter.namen)
        unpassend, unlesbar = platzhalter.unpassend, platzhalter.unlesbar
    if unpassend:
        return Ergebnis(SATZ_WERKZEUGE, anfragen, namen)
    if not fertig or unlesbar or anfragen == 0:
        return Ergebnis(SATZ_MESSUNG, anfragen, namen)
    return Ergebnis(None, anfragen, namen)


# --- Messung ---------------------------------------------------------------------------------------

IM_PROZESS: dict[tuple[str, int, int], float] = {}     # Schluessel der CLI-Datei -> Zeitpunkt (monoton) des Bestehens


def _cli_schluessel(programm: str) -> tuple[str, int, int] | None:
    """Pfad, Groesse und Aenderungszeit der CLI-Datei; ``None``, wenn sie sich nicht lesen laesst."""
    try:
        pfad = programm if os.path.isfile(programm) else shutil.which(programm)
        if not pfad:
            return None
        stand = os.stat(pfad)
    except (OSError, ValueError):
        return None
    return os.path.normcase(os.path.abspath(pfad)), stand.st_size, stand.st_mtime_ns


def messen(befehl: TuerBefehlBauen | None, *, konfig_leer: bool = True,
           merkliste: dict[tuple[str, int, int], float] | None = None, uhr: Callable[[], float] = time.monotonic,
           zeitlimit_s: float = ZEITLIMIT_S, ordner: str | None = None,
           lauf: Callable[..., Ergebnis] | None = None) -> Ergebnis:
    """Misst, was mit dem Befehl der Tuer bei der CLI ankommt (siehe Modul). ``konfig_leer`` ``False`` nur fuer die
    Probe von Hand mit der echten Konfiguration. Mit ``merkliste`` gilt ein Bestehen ``GILT_S`` lang fuer dieselbe
    CLI-Datei; ``ordner`` ist der Ort des Wegwerf-Ordners (Vorgabe: der temporaere Ordner)."""
    if befehl is None:
        return Ergebnis(SATZ_BEFEHL)
    lauf = lauf or laufen
    wegwerf = Path(tempfile.mkdtemp(prefix="vorbild-messung-", dir=ordner))
    gebaut: TuerBefehl | None = None
    try:
        bilder, arbeit, konfig = wegwerf / "bilder", wegwerf / "arbeit", wegwerf / "konfig"
        for teil in (bilder, arbeit, konfig):
            teil.mkdir()
        try:
            gebaut = befehl(SYSTEM, str(bilder))
            argv = list(gebaut.argv)
            umgebung = dict(gebaut.umgebung)
            if not argv or not all(isinstance(t, str) for t in argv) or not all(
                    isinstance(k, str) and isinstance(v, str) for k, v in umgebung.items()):
                raise ValueError("Befehl ohne Form")
        except Exception as fehler:  # noqa: BLE001 - jeder Fehler beim Bauen heisst: nicht bestanden
            LOG.warning("Der Befehl der Modell-Tuer liess sich nicht bauen (%s).", type(fehler).__name__)
            return Ergebnis(SATZ_BEFEHL)
        schluessel = _cli_schluessel(argv[0]) if merkliste is not None else None
        if merkliste is not None and schluessel is not None:
            seit = merkliste.get(schluessel)
            if seit is not None and 0 <= uhr() - seit < GILT_S:
                return Ergebnis(None, gemerkt=True)
        ergebnis = lauf(argv, umgebung, arbeit, konfig if konfig_leer else None, zeitlimit_s)
        LOG.info("Messung der Claude-CLI: %s, %s Anfragen", "bestanden" if ergebnis.bestanden else "nicht bestanden",
                 ergebnis.anfragen)
        if ergebnis.bestanden and merkliste is not None and schluessel is not None:
            merkliste[schluessel] = uhr()
        return ergebnis
    finally:
        for pfad in gebaut.aufraeumen if gebaut is not None else ():
            try:
                Path(pfad).unlink(missing_ok=True)
            except (OSError, ValueError):
                LOG.warning("Eine Datei des Befehls liess sich nicht loeschen.")
        shutil.rmtree(wegwerf, ignore_errors=True)


def im_arbeiter_pruefen(befehl: TuerBefehlBauen | None) -> str | None:
    """Fuer den Ablauf (vor dem Laden und vor dem Ansehen): ``None`` oder ein fester Satz; leere Konfiguration, ein
    Bestehen gilt im laufenden Prozess ``GILT_S``."""
    return messen(befehl, merkliste=IM_PROZESS).satz

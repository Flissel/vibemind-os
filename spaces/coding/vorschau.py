"""Live-Vorschau: nach gruener Abnahme (und auf Wunsch schon beim Bau) die Sandbox auf den Ordner setzen.

Hinter einem Schalter (Vorgabe aus): Umgebung ``CODING_VORSCHAU_AUTOSTART`` oder
die Datei ``%LOCALAPPDATA%\\VibeMind\\coding-dienst\\vorschau.an``. Es laeuft
immer hoechstens eine Vorschau-Sandbox (fester Name); ein neuer Auftrag
ersetzt den alten. Eingehaengt wird nur der Ordner ``out`` eines Auftrags
unterhalb der Arbeitswurzel, die Ports haengen nur an 127.0.0.1. Ist zu wenig
Speicher frei, startet nichts und das Ergebnis sagt es.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from spaces.coding import pipeline

logger = logging.getLogger("coding.vorschau")

NAME = "project-space-vorschau"
IMAGE = "coding-engine/sandbox:latest"
SPEICHER_GRENZE_GB = 3.3


def schalterdatei() -> Path:
    """Leere Datei neben der Schluesseldatei des Dienstes; ihr Dasein schaltet den Autostart ein."""
    basis = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(basis) / "VibeMind" / "coding-dienst" / "vorschau.an"


def an() -> bool:
    wert = os.environ.get("CODING_VORSCHAU_AUTOSTART", "").strip().lower()
    if wert in {"0", "false", "nein", "aus"}:
        return False
    return wert in {"1", "true", "ja", "an"} or schalterdatei().is_file()


def schalterdatei_bau() -> Path:
    """Zweite Schalterdatei: die Vorschau schon waehrend des Baus starten (G2)."""
    return schalterdatei().with_name("vorschau-beim-bau.an")


def beim_bau_an() -> bool:
    """Vorschau schon beim Start des Erzeugers? Nur zusammen mit ``an()``; Vorgabe aus."""
    wert = os.environ.get("CODING_VORSCHAU_BEIM_BAU", "").strip().lower()
    if wert in {"0", "false", "nein", "aus"}:
        return False
    return wert in {"1", "true", "ja", "an"} or schalterdatei_bau().is_file()


def _port(variable: str, vorgabe: int) -> int:
    try:
        return int(os.environ.get(variable, vorgabe))
    except ValueError:
        return vorgabe


def freier_speicher_gb() -> Optional[float]:
    """Commit-Limit minus belegter Commit, wie die Speicherregel misst. Ohne Windows: None."""
    if sys.platform != "win32":
        return None

    class _Info(ctypes.Structure):
        _fields_ = [("groesse", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in (
            "commit_total", "commit_limit", "commit_peak", "physisch_total", "physisch_frei",
            "cache", "kernel_total", "kernel_paged", "kernel_nonpaged", "seite")] + [
            ("handles", ctypes.c_ulong), ("prozesse", ctypes.c_ulong), ("faeden", ctypes.c_ulong)]

    info = _Info()
    info.groesse = ctypes.sizeof(info)
    if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.groesse):
        return None
    return (info.commit_limit - info.commit_total) * info.seite / 1024 ** 3


LABEL = "vibemind.auftrag"


def befehl(ordner: Path, auftrag_id: Optional[str] = None) -> List[str]:
    vnc = _port("CODING_VORSCHAU_VNC_PORT", 6090)
    app = _port("CODING_VORSCHAU_APP_PORT", 3100)
    # Das Label sagt spaeter (Befehle in der Sandbox), welcher Auftrag eingehaengt ist.
    label = ["--label", f"{LABEL}={auftrag_id}"] if auftrag_id else []
    return [
        "docker", "run", "-d", "--name", NAME, "--memory", "1536m", *label,
        "-v", f"{ordner}:/workspace/app", "-w", "/workspace/app",
        "-p", f"127.0.0.1:{vnc}:6090", "-p", f"127.0.0.1:{app}:3100",
        "-e", "ENABLE_VNC=true", "-e", "NOVNC_PORT=6090", "-e", "PREVIEW_MODE=auto", "-e", "MAX_FIX_ATTEMPTS=1",
        IMAGE,
    ]


def lage(ausfuehren: Callable[..., Any] = subprocess.run) -> Dict[str, Any]:
    """Laeuft die Vorschau-Sandbox, und welcher Ordner ist als App eingehaengt? Wirft nie."""
    leer: Dict[str, Any] = {"laeuft": False, "ordner": None, "gesund": None}
    try:
        r = ausfuehren(["docker", "inspect", "-f",
                        "{{.State.Running}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|"
                        '{{range .Mounts}}{{if eq .Destination "/workspace/app"}}{{.Source}}{{end}}{{end}}', NAME],
                       capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return leer
    if r.returncode != 0:
        return leer
    teile = (r.stdout or "").strip().split("|", 2)
    if len(teile) != 3 or teile[0] != "true":
        return leer
    return {"laeuft": True, "gesund": teile[1] or None, "ordner": teile[2] or None}


def _ordner(auftrag: Dict[str, Any]) -> Optional[Path]:
    roh = auftrag.get("zielordner")
    if not roh:
        return None
    ordner = Path(roh).resolve()
    wurzel = pipeline.arbeitswurzel().resolve()
    if not ordner.is_dir() or wurzel not in ordner.parents:
        return None
    return ordner


def starten(auftrag: Dict[str, Any], ausfuehren: Callable[..., Any] = subprocess.run,
            speicher: Callable[[], Optional[float]] = freier_speicher_gb) -> Dict[str, Any]:
    """Setzt die Vorschau auf diesen Auftrag. Wirft nie; sagt, was passiert ist."""
    if not an():
        return {"gestartet": False, "grund": "aus"}
    ordner = _ordner(auftrag)
    if ordner is None:
        return {"gestartet": False, "grund": "kein Ordner des Auftrags unter der Arbeitswurzel"}
    frei = speicher()
    if frei is not None and frei < SPEICHER_GRENZE_GB:
        return {"gestartet": False, "grund": f"nur {frei:.1f} GB frei, unter {SPEICHER_GRENZE_GB} GB"}
    try:
        ausfuehren(["docker", "rm", "-f", NAME], capture_output=True, text=True, timeout=60)
        ergebnis = ausfuehren(befehl(ordner, auftrag.get("id")), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as fehler:
        return {"gestartet": False, "grund": f"docker liess sich nicht ausfuehren ({fehler})"}
    if ergebnis.returncode != 0:
        return {"gestartet": False, "grund": (ergebnis.stderr or "docker run scheiterte").strip()[:300]}
    return {"gestartet": True, "auftrag": auftrag.get("id"), "ordner": str(ordner)}


def beim_start(auftrag: Dict[str, Any], starter: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
               faden: bool = True) -> bool:
    """G2: beim Start des Erzeugers die Vorschau schon auf den Ordner des Auftrags setzen.

    Nur wenn beide Schalter an sind (Autostart und "beim Bau"). Laeuft in einem eigenen Faden,
    damit ``docker run`` den Start des Erzeugers nie aufhaelt. Wirft nie; ``True`` heisst angestossen.
    Nach gruener Abnahme setzt ``nach_abnahme`` die Sandbox ohnehin frisch auf.
    """
    if not (an() and beim_bau_an()):
        return False
    starter = starter or starten

    def _los() -> None:
        try:
            logger.info("Vorschau beim Bau fuer Auftrag %s: %s", auftrag.get("id"), starter(auftrag))
        except Exception:  # noqa: BLE001 - die Vorschau darf den Lauf nie stoeren
            logger.exception("Vorschau beim Bau fuer Auftrag %s nicht gestartet", auftrag.get("id"))

    if faden:
        import threading

        threading.Thread(target=_los, name=f"vorschau-{auftrag.get('id')}", daemon=True).start()
    else:
        _los()
    return True


class VorschauFehler(Exception):
    """Die Vorschau laesst sich fuer diesen Lauf nicht starten; der Text ist ein Satz fuer die Seite."""


def fuer_lauf(auftrag_id: str, starter: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
              speicher: Callable[[], Optional[float]] = freier_speicher_gb, faden: bool = True) -> Dict[str, Any]:
    """Knopf der Seite: die Vorschau fuer einen schon fertigen Lauf starten.

    Dieselben Bedingungen wie nach gruener Abnahme (Schalter an, Lauf fertig, Ordner unter der
    Arbeitswurzel, genug Speicher). ``docker run`` laeuft in einem Faden; die Karte zeigt den
    Stand, sobald die Sandbox antwortet. Wirft ``VorschauFehler`` mit einem Satz, sonst
    ``pipeline.PipelineFehler``, wenn es den Lauf nicht gibt.
    """
    if not an():
        raise VorschauFehler("Der Autostart der Vorschau ist aus; ohne ihn startet keine Sandbox.")
    auftrag = pipeline._laden(auftrag_id)
    if auftrag.get("zustand") != pipeline.FERTIG:
        raise VorschauFehler("Die Vorschau startet nur für einen Lauf, der die Abnahme bestanden hat.")
    if _ordner(auftrag) is None:
        raise VorschauFehler("Der Ordner dieses Laufs fehlt oder liegt nicht unter der Arbeitswurzel.")
    frei = speicher()
    if frei is not None and frei < SPEICHER_GRENZE_GB:
        raise VorschauFehler(f"Nur {frei:.1f} GB Speicher frei; die Sandbox braucht {SPEICHER_GRENZE_GB} GB.")
    starter = starter or starten

    def _los() -> None:
        try:
            logger.info("Vorschau auf Knopfdruck fuer Auftrag %s: %s", auftrag_id, starter(auftrag))
        except Exception:  # noqa: BLE001 - ein Faden darf den Dienst nie stoeren
            logger.exception("Vorschau auf Knopfdruck fuer Auftrag %s nicht gestartet", auftrag_id)

    if faden:
        import threading

        threading.Thread(target=_los, name=f"vorschau-knopf-{auftrag_id}", daemon=True).start()
    else:
        _los()
    return {"angestossen": True, "satz": "Die Vorschau startet. Das dauert etwa eine Minute."}


def nach_abnahme(auftrag_id: str, urteil: Dict[str, Any]) -> None:
    """Nur bei gruener Abnahme und eingeschaltetem Schalter."""
    if urteil.get("zustand") != pipeline.FERTIG or not an():
        return
    try:
        stand = starten(pipeline._laden(auftrag_id))
    except Exception:  # noqa: BLE001 - die Vorschau darf die Abnahme nie stoeren
        logger.exception("Vorschau fuer Auftrag %s nicht gestartet", auftrag_id)
        return
    logger.info("Vorschau fuer Auftrag %s: %s", auftrag_id, stand)

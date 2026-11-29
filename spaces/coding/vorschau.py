"""Live-Vorschau: nach gruener Abnahme (und auf Wunsch schon beim Bau) die Sandbox auf den Ordner setzen.

Hinter einem Schalter (Vorgabe aus): Umgebung ``CODING_VORSCHAU_AUTOSTART`` oder
die Datei ``%LOCALAPPDATA%\\VibeMind\\coding-dienst\\vorschau.an``. Es laeuft
immer hoechstens eine Vorschau-Sandbox (fester Name); ein neuer Auftrag
ersetzt den alten. Eingehaengt wird nur der Ordner ``out`` eines Auftrags
unterhalb der Arbeitswurzel, die Ports haengen nur an 127.0.0.1. Ist zu wenig
Speicher frei, startet nichts und das Ergebnis sagt es.

Sandbox auf der VM (Vorgabe aus): Sind ``CODING_VORSCHAU_VM`` (Name des ssh-Ziels aus der
ssh-Config) und ``CODING_VORSCHAU_VM_ADRESSE`` (Tailnet-Adresse der VM) gesetzt, laeuft die
Sandbox dort: ``docker`` mit ``DOCKER_HOST=ssh://<ziel>``, harte Grenze 1,5 GiB ohne Swap,
Start nur bei mindestens 3,5 GB verfuegbar auf der VM. Statt eines Ordners haengt ein
Docker-Volume als App; der Ordner ``out`` wird per tar hineingespiegelt (``docker cp -``,
entpackt im Container, nie am Rechner der VM). Die Ports haengen nur an der Tailnet-Adresse.
Beide Werte kommen nur aus der Umgebung, nie ins Repo.
"""

from __future__ import annotations

import ctypes
import io
import ipaddress
import logging
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from spaces.coding import pipeline

logger = logging.getLogger("coding.vorschau")

NAME = "project-space-vorschau"
IMAGE = "coding-engine/sandbox:latest"
SPEICHER_GRENZE_GB = 3.3

# --- Sandbox auf der VM -------------------------------------------------------------------------
VM_SCHWELLE_GB = 3.5
VM_SPEICHER = "1536m"
# Host-Ports auf der VM: 6090 noVNC wie lokal; die App nicht auf 3100 (dort liegt schon ein anderer Dienst).
VM_VNC_PORT = 6090
VM_APP_PORT = 6091
VOLUME = f"{NAME}-app"
APP = "/workspace/app"
# Wird nie gespiegelt: Abhaengigkeiten und Bauergebnisse entstehen im Container.
SPIEGEL_AUSLASSEN = frozenset({"node_modules", ".git", ".next", "dist", "build", ".cache", ".turbo", "coverage",
                               ".vite", "__pycache__", ".venv"})
SPIEGEL_MAX_BYTES = 100 * 1024 ** 2
SPIEGEL_MAX_DATEIEN = 5000
_TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
_SSH_ZIEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Letzter Startversuch, fuer die Karte der Seite ("warum laeuft nichts?").
letzter_versuch: Dict[str, Any] = {}


class SpiegelFehler(Exception):
    """Der Ordner laesst sich nicht sicher spiegeln; der Text ist ein Satz fuer die Seite."""


def auf_vm() -> bool:
    """Soll die Sandbox auf der VM laufen? Schon ein gesetztes ssh-Ziel heisst ja (dann nie still lokal)."""
    return bool(os.environ.get("CODING_VORSCHAU_VM", "").strip())


def vm_ziel() -> Optional[str]:
    ziel = os.environ.get("CODING_VORSCHAU_VM", "").strip()
    return ziel if _SSH_ZIEL.match(ziel) else None


def vm_adresse() -> Optional[str]:
    """Die Tailnet-Adresse der VM (100.64.0.0/10 oder fd7a:115c:a1e0::/48), sonst None."""
    roh = os.environ.get("CODING_VORSCHAU_VM_ADRESSE", "").strip()
    try:
        adresse = ipaddress.ip_address(roh)
    except ValueError:
        return None
    return str(adresse) if any(adresse in netz for netz in _TAILNET) else None


def vm_fehler() -> Optional[str]:
    """Ein Satz, wenn die VM verlangt, aber falsch eingestellt ist."""
    if not auf_vm():
        return None
    if vm_ziel() is None:
        return "Das ssh-Ziel der VM (CODING_VORSCHAU_VM) ist kein gültiger Name."
    if vm_adresse() is None:
        return "Die Adresse der VM (CODING_VORSCHAU_VM_ADRESSE) fehlt oder ist keine Tailnet-Adresse."
    if vm_ports() is None:
        return "Die Ports der VM (CODING_VORSCHAU_VM_VNC_PORT, CODING_VORSCHAU_VM_APP_PORT) sind ungültig oder gleich."
    return None


def docker_umgebung() -> Optional[Dict[str, str]]:
    """Umgebung fuer ``docker``: lokal None (erben), auf der VM mit ``DOCKER_HOST=ssh://<ziel>``.

    Wirft ``OSError``, wenn die VM verlangt, aber falsch eingestellt ist; alle Aufrufer fangen das
    schon als "docker liess sich nicht ausfuehren" ab, und es laeuft nie still lokal weiter.
    """
    if not auf_vm():
        return None
    fehler = vm_fehler()
    if fehler:
        raise OSError(fehler)
    umgebung = {k: v for k, v in os.environ.items() if k.upper() not in {"DOCKER_HOST", "DOCKER_CONTEXT"}}
    umgebung["DOCKER_HOST"] = f"ssh://{vm_ziel()}"
    return umgebung


def _docker(argv: List[str], ausfuehren: Callable[..., Any], **optionen: Any) -> Any:
    umgebung = docker_umgebung()
    if umgebung is not None:
        optionen["env"] = umgebung
    return ausfuehren(argv, **optionen)


def vm_speicher_gb(ausfuehren: Callable[..., Any] = subprocess.run) -> Optional[float]:
    """MemAvailable der VM in GB, gelesen per ssh (nur ``cat /proc/meminfo``). None, wenn nicht lesbar."""
    ziel = vm_ziel()
    if ziel is None:
        return None
    try:
        r = ausfuehren(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", ziel, "cat /proc/meminfo"],
                       capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    treffer = re.search(r"^MemAvailable:\s+(\d+)\s+kB", r.stdout or "", re.MULTILINE) if r.returncode == 0 else None
    return int(treffer.group(1)) / 1024 ** 2 if treffer else None


def _vm_speicher_satz(frei: Optional[float]) -> Optional[str]:
    if frei is None:
        return "Der Speicher der VM ließ sich nicht lesen; ohne Messung startet keine Sandbox dort."
    if frei < VM_SCHWELLE_GB:
        return f"Auf der VM sind nur {frei:.1f} GB verfügbar; die Sandbox startet dort erst ab {VM_SCHWELLE_GB} GB."
    return None


def _sicherer_name(roh: str) -> Optional[str]:
    """Ein relativer Pfad ohne Laufwerk, ohne ``..`` und ohne leere Teile, mit ``/`` getrennt."""
    name = (roh or "").replace("\\", "/").strip()
    if not name or "\x00" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    teile = name.split("/")
    if any(t in {"", ".", ".."} for t in teile):
        return None
    return "/".join(teile)


def _innen(o: Path, pfad: Path) -> bool:
    """Liegt ``pfad`` wirklich in ``o``, ohne Symlink oder Abzweigung auf dem Weg?"""
    try:
        echt = pfad.resolve(strict=True)
    except OSError:
        return False
    if o not in echt.parents:
        return False
    teil = pfad
    while teil != o:
        if teil.is_symlink() or (hasattr(teil, "is_junction") and teil.is_junction()):
            return False
        teil = teil.parent
    return True


def _alle_dateien(o: Path) -> List[str]:
    dateien: List[str] = []
    for wurzel, ordner_liste, namen in os.walk(o):  # folgt keinen Symlinks
        hier = Path(wurzel)
        ordner_liste[:] = [d for d in ordner_liste
                           if d not in SPIEGEL_AUSLASSEN and not (hier / d).is_symlink()]
        for name in namen:
            dateien.append((hier / name).relative_to(o).as_posix())
    return sorted(dateien)


def _aus_git(o: Path, nur: Iterable[str]) -> List[str]:
    """Namen aus ``git status``: Umbenennungen ("alt -> neu") beide, neue Ordner ("neu/") mit ihren Dateien."""
    namen: List[str] = []
    for roh in nur:
        for teil in (roh.split(" -> ") if " -> " in roh else [roh]):
            teil = teil.strip().strip('"').rstrip("/\\")
            if not teil:
                continue
            pfad = o / teil
            if pfad.is_dir() and not pfad.is_symlink() and _sicherer_name(teil) and _innen(o, pfad):
                namen.extend(f"{teil}/{n}" for n in _alle_dateien(pfad))
            else:
                namen.append(teil)
    return namen


def archiv(o: Path, nur: Optional[Iterable[str]] = None) -> Tuple[bytes, List[str], List[str]]:
    """tar des Ordners (oder nur der genannten Dateien): nur normale Dateien, nie Symlinks, kein ``..``.

    Gibt (tar, gepackte Namen, fehlende Namen) zurueck; fehlende sind am Rechner geloescht worden.
    Wirft ``SpiegelFehler`` bei unsicheren Namen oder wenn es zu gross wird.
    """
    o = o.resolve()
    puffer = io.BytesIO()
    gepackt: List[str] = []
    fehlend: List[str] = []
    gesamt = 0
    ordner_drin: set = set()
    namen = _alle_dateien(o) if nur is None else _aus_git(o, nur)
    if len(namen) > SPIEGEL_MAX_DATEIEN:
        raise SpiegelFehler(f"Die App hat mehr als {SPIEGEL_MAX_DATEIEN} Dateien; das spiegle ich nicht.")
    with tarfile.open(fileobj=puffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for roh in namen:
            name = _sicherer_name(roh)
            if name is None:
                raise SpiegelFehler(f"Unsicherer Dateiname: {roh[:80]}")
            if set(name.split("/")) & SPIEGEL_AUSLASSEN:
                continue
            pfad = o / name
            if not os.path.lexists(pfad):
                fehlend.append(name)
                continue
            if pfad.is_symlink() or not pfad.is_file() or not _innen(o, pfad):
                continue  # Symlinks und alles ausserhalb des Ordners kommen nie mit
            gesamt += pfad.stat().st_size
            if gesamt > SPIEGEL_MAX_BYTES:
                raise SpiegelFehler(f"Die App ist größer als {SPIEGEL_MAX_BYTES // 1024 ** 2} MB; das spiegle ich nicht.")
            teile = name.split("/")
            for i in range(1, len(teile)):
                ordner_name = "/".join(teile[:i])
                if ordner_name not in ordner_drin:
                    ordner_drin.add(ordner_name)
                    info = tarfile.TarInfo(ordner_name)
                    info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, int(time.time())
                    tar.addfile(info)
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = pfad.stat().st_size, 0o644, int(pfad.stat().st_mtime)
            with pfad.open("rb") as datei:
                tar.addfile(info, datei)
            gepackt.append(name)
    return puffer.getvalue(), gepackt, fehlend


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


def _bindung(adresse: str, port: int, innen: int) -> str:
    host = f"[{adresse}]" if ":" in adresse else adresse
    return f"{host}:{port}:{innen}"


def vm_ports() -> Optional[Tuple[int, int]]:
    """(noVNC, App) auf der VM: ``CODING_VORSCHAU_VM_VNC_PORT`` (6090) und ``CODING_VORSCHAU_VM_APP_PORT`` (6091).

    Eigene Werte, nicht die lokalen: 3100 ist auf der VM schon vergeben. None, wenn ungueltig oder gleich.
    """
    vnc = _port("CODING_VORSCHAU_VM_VNC_PORT", VM_VNC_PORT)
    app = _port("CODING_VORSCHAU_VM_APP_PORT", VM_APP_PORT)
    if vnc == app or not all(1024 <= p <= 65535 for p in (vnc, app)):
        return None
    return vnc, app


def befehl_vm(auftrag_id: Optional[str], adresse: str) -> List[str]:
    """``docker create`` fuer die VM: Volume statt Ordner, harte Grenze ohne Swap, Ports nur am Tailnet."""
    vnc, app = vm_ports() or (VM_VNC_PORT, VM_APP_PORT)
    label = ["--label", f"{LABEL}={auftrag_id}"] if auftrag_id else []
    return [
        "docker", "create", "--name", NAME, "--memory", VM_SPEICHER, "--memory-swap", VM_SPEICHER, *label,
        "-v", f"{VOLUME}:{APP}", "-w", APP,
        "-p", _bindung(adresse, vnc, 6090), "-p", _bindung(adresse, app, 3100),
        "-e", "ENABLE_VNC=true", "-e", "NOVNC_PORT=6090", "-e", "PREVIEW_MODE=auto", "-e", "MAX_FIX_ATTEMPTS=1",
        IMAGE,
    ]


def lage(ausfuehren: Callable[..., Any] = subprocess.run) -> Dict[str, Any]:
    """Laeuft die Vorschau-Sandbox, und welcher Ordner ist als App eingehaengt? Wirft nie.

    Auf der VM haengt ein Volume; der Ordner ist dann der des Auftrags aus dem Label.
    """
    leer: Dict[str, Any] = {"laeuft": False, "ordner": None, "gesund": None}
    try:
        r = _docker(["docker", "inspect", "-f",
                     "{{.State.Running}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|"
                     '{{index .Config.Labels "' + LABEL + '"}}|'
                     '{{range .Mounts}}{{if eq .Destination "/workspace/app"}}{{.Source}}{{end}}{{end}}', NAME],
                    ausfuehren, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return leer
    if r.returncode != 0:
        return leer
    teile = (r.stdout or "").strip().split("|", 3)
    if len(teile) != 4 or teile[0] != "true":
        return leer
    ordner = teile[3] or None
    if auf_vm():
        ordner = None
        try:
            ziel = _ordner(pipeline._laden(teile[2])) if teile[2] else None
        except pipeline.PipelineFehler:
            ziel = None
        ordner = str(ziel) if ziel else None
    return {"laeuft": True, "gesund": teile[1] or None, "ordner": ordner}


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
    if auf_vm():
        ergebnis = _starten_vm(auftrag, ordner, ausfuehren)
        letzter_versuch.clear()
        letzter_versuch.update({**ergebnis, "zeit": time.time()})
        return ergebnis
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


def _starten_vm(auftrag: Dict[str, Any], ordner: Path, ausfuehren: Callable[..., Any]) -> Dict[str, Any]:
    """Auf der VM: Speicher pruefen, Container und Volume frisch anlegen, Ordner hineinspiegeln, starten."""
    fehler = vm_fehler()
    if fehler:
        return {"gestartet": False, "grund": fehler}
    satz = _vm_speicher_satz(vm_speicher_gb(ausfuehren))
    if satz:
        return {"gestartet": False, "grund": satz}
    try:
        daten, gepackt, _ = archiv(ordner)
    except SpiegelFehler as spiegel:
        return {"gestartet": False, "grund": str(spiegel)}
    try:
        _docker(["docker", "rm", "-f", NAME], ausfuehren, capture_output=True, text=True, timeout=60)
        _docker(["docker", "volume", "rm", "-f", VOLUME], ausfuehren, capture_output=True, text=True, timeout=60)
        schritte = (
            (befehl_vm(auftrag.get("id"), vm_adresse() or ""), None),
            (["docker", "cp", "-", f"{NAME}:{APP}"], daten),
            (["docker", "start", NAME], None),
        )
        for argv, eingabe in schritte:
            if eingabe is None:
                r = _docker(argv, ausfuehren, capture_output=True, text=True, timeout=120)
            else:
                r = _docker(argv, ausfuehren, input=eingabe, capture_output=True, timeout=120)
            if r.returncode != 0:
                rest = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else (r.stderr or "")
                return {"gestartet": False, "grund": (rest or f"{argv[1]} scheiterte").strip()[:300]}
    except (OSError, subprocess.SubprocessError) as fehler_:
        return {"gestartet": False, "grund": f"docker auf der VM liess sich nicht ausfuehren ({fehler_})"}
    return {"gestartet": True, "auftrag": auftrag.get("id"), "ordner": str(ordner), "vm": True,
            "dateien": len(gepackt)}


def _eingehaengt(auftrag_id: str, ausfuehren: Callable[..., Any]) -> bool:
    try:
        r = _docker(["docker", "inspect", "-f", "{{.State.Running}} {{index .Config.Labels \"" + LABEL + "\"}}", NAME],
                    ausfuehren, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and (r.stdout or "").split() == ["true", auftrag_id]


def spiegeln(auftrag_id: str, dateien: Optional[Iterable[str]] = None,
             ausfuehren: Callable[..., Any] = subprocess.run) -> Dict[str, Any]:
    """Ordner ``out`` des Auftrags in die Sandbox auf der VM spiegeln (alles oder nur ``dateien``).

    Nur auf der VM und nur, wenn dort genau dieser Auftrag eingehaengt ist. Entpackt wird im Container
    (``docker cp -``), am Rechner geloeschte Dateien loescht ``rm`` im Container. Wirft nie.
    """
    if not auf_vm():
        return {"gespiegelt": False, "grund": "lokal"}
    try:
        ordner = _ordner(pipeline._laden(auftrag_id))
    except pipeline.PipelineFehler:
        ordner = None
    if ordner is None:
        return {"gespiegelt": False, "grund": "Der Ordner dieses Laufs fehlt oder liegt nicht unter der Arbeitswurzel."}
    if not _eingehaengt(auftrag_id, ausfuehren):
        return {"gespiegelt": False, "grund": "In der Sandbox auf der VM ist dieser Lauf nicht eingehängt."}
    try:
        daten, gepackt, fehlend = archiv(ordner, dateien)
    except SpiegelFehler as fehler:
        return {"gespiegelt": False, "grund": str(fehler)}
    try:
        if gepackt:
            r = _docker(["docker", "cp", "-", f"{NAME}:{APP}"], ausfuehren, input=daten, capture_output=True,
                        timeout=120)
            if r.returncode != 0:
                return {"gespiegelt": False, "grund": "Spiegeln in die Sandbox scheiterte."}
        if fehlend:
            r = _docker(["docker", "exec", NAME, "rm", "-f", "--", *[f"{APP}/{n}" for n in fehlend]], ausfuehren,
                        capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                return {"gespiegelt": False, "grund": "Löschen in der Sandbox scheiterte."}
    except (OSError, subprocess.SubprocessError) as fehler_:
        return {"gespiegelt": False, "grund": f"docker auf der VM liess sich nicht ausfuehren ({fehler_})"}
    return {"gespiegelt": True, "dateien": len(gepackt), "geloescht": len(fehlend)}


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
    if auf_vm():
        # Auf der VM zaehlt deren Speicher; die Messung (ssh, etwa 1 s) gibt dem Knopf gleich einen Satz.
        satz = vm_fehler() or _vm_speicher_satz(vm_speicher_gb())
        if satz:
            raise VorschauFehler(satz)
    else:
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
    wo = " auf der VM" if auf_vm() else ""
    return {"angestossen": True, "satz": f"Die Vorschau startet{wo}. Das dauert etwa eine Minute."}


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

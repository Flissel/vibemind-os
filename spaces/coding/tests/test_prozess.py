"""Kindprozesse ohne Konsolenfenster: die Hilfen in ``prozess`` und ein Waechter gegen direkte Aufrufe."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

import pytest

from spaces.coding import prozess

WURZEL = Path(__file__).resolve().parents[1]

# Prozessstarts, die nur ueber ``prozess`` laufen duerfen.
VERBOTEN = {
    "subprocess": {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput"},
    "os": {"system", "popen", "spawnl", "spawnv", "startfile"},
    "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
}
# Eigenstaendige Skripte ohne Zugriff auf ``spaces.coding``: jeder Start dort setzt ``creationflags`` selbst.
EIGENSTAENDIG = {"claw/waechter/automationen.py"}


def _quellen() -> List[Path]:
    return [p for p in sorted(WURZEL.rglob("*.py"))
            if "tests" not in p.relative_to(WURZEL).parts and p.name != "prozess.py"]


def _annotationen(baum: ast.AST) -> Set[int]:
    """Kennungen aller Knoten in Typangaben: ``subprocess.Popen`` als Typ ist erlaubt."""
    knoten: List[ast.AST] = []
    for n in ast.walk(baum):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            alle = [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs, n.args.vararg, n.args.kwarg]
            knoten += [a.annotation for a in alle if a is not None and a.annotation is not None]
            if n.returns is not None:
                knoten.append(n.returns)
        elif isinstance(n, ast.AnnAssign):
            knoten.append(n.annotation)
    return {id(t) for k in knoten for t in ast.walk(k)}


def _funde(pfad: Path) -> List[str]:
    baum = ast.parse(pfad.read_text(encoding="utf-8"), filename=str(pfad))
    in_typ = _annotationen(baum)
    funde: List[str] = []
    for n in ast.walk(baum):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and id(n) not in in_typ \
                and n.attr in VERBOTEN.get(n.value.id, ()):
            funde.append(f"{n.value.id}.{n.attr} (Zeile {n.lineno})")
        elif isinstance(n, ast.ImportFrom) and n.module in VERBOTEN:
            funde += [f"from {n.module} import {a.name} (Zeile {n.lineno})"
                      for a in n.names if a.name in VERBOTEN[n.module]]
    return funde


def _starts_ohne_flags(pfad: Path) -> List[str]:
    baum = ast.parse(pfad.read_text(encoding="utf-8"), filename=str(pfad))
    funde = []
    for n in ast.walk(baum):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.attr in VERBOTEN.get(n.func.value.id, ()) \
                and not any(k.arg == "creationflags" for k in n.keywords):
            funde.append(f"{n.func.value.id}.{n.func.attr} (Zeile {n.lineno})")
    return funde


def test_kein_prozessstart_an_prozess_vorbei() -> None:
    funde = {str(p.relative_to(WURZEL)).replace("\\", "/"): _funde(p) for p in _quellen()}
    falsch = {datei: f for datei, f in funde.items() if f and datei not in EIGENSTAENDIG}
    assert falsch == {}, "Prozesse nur ueber spaces.coding.prozess starten (sonst Konsolenfenster unter pythonw)"


@pytest.mark.parametrize("datei", sorted(EIGENSTAENDIG))
def test_eigenstaendige_skripte_setzen_creationflags(datei: str) -> None:
    assert _starts_ohne_flags(WURZEL / datei) == []


def test_waechter_findet_direkte_aufrufe(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("import subprocess, os\nfrom subprocess import check_output\n"
                     "def f(p: subprocess.Popen, a=subprocess.run) -> subprocess.CompletedProcess:\n"
                     "    os.system('x')\n    return subprocess.Popen(['x'])\n", encoding="utf-8")
    funde = _funde(probe)
    assert len(funde) == 4 and not any("Zeile 3" in f and "Popen" in f for f in funde)


class _Fang:
    def __init__(self) -> None:
        self.kw: Dict[str, Any] = {}

    def __call__(self, *a: Any, **kw: Any) -> str:
        self.kw = kw
        return "ok"


@pytest.mark.parametrize("name", ["run", "Popen"])
def test_setzt_create_no_window_unter_windows(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    fang = _Fang()
    monkeypatch.setattr(subprocess, name, fang)
    monkeypatch.setattr(prozess, "OHNE_FENSTER", 0x08000000)
    assert getattr(prozess, name)(["docker", "ps"], creationflags=0x200, capture_output=True) == "ok"
    assert fang.kw == {"creationflags": 0x08000200, "capture_output": True}


def test_anderswo_unveraendert(monkeypatch: pytest.MonkeyPatch) -> None:
    fang = _Fang()
    monkeypatch.setattr(subprocess, "run", fang)
    monkeypatch.setattr(prozess, "OHNE_FENSTER", 0)
    prozess.run(["git", "status"], text=True)
    assert fang.kw == {"text": True}


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_unter_windows_ist_die_marke_gesetzt() -> None:
    assert prozess.OHNE_FENSTER == subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]

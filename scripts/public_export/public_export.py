"""Snapshot-Export von vibemind-os mit Deny-Liste und Secret-Gate.

Aufruf:
    py -I scripts/public_export/public_export.py --source <rev> --out <dir> [--check-only]

Exit 0 = Snapshot sauber, 2 = Gate-Verstoss, 1 = Aufruf-/Umgebungsfehler.
Die Ausgabe nennt pro Treffer nur Pfad, Zeile, Regel und sha256[:4], nie Werte.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
MAX_SCAN_BYTES = 10 * 1024 * 1024


class Violation(NamedTuple):
    path: str
    line: int
    rule: str
    h4: str


def _h4(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:4]


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


# --------------------------------------------------------------------------- deny

def load_list(path: Path) -> list[str]:
    """Zeilen einer deny.txt/allow.txt ohne Kommentare und Leerzeilen."""
    if not path.is_file():
        return []
    out: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def _is_denied(name: str, deny: list[str]) -> bool:
    for d in deny:
        base = d.strip().lstrip("./").rstrip("/")
        if base and (name == base or name.startswith(base + "/")):
            return True
    return False


def _strip_gitmodules(text: str, deny: list[str]) -> str:
    """Entfernt .gitmodules-Abschnitte, deren path in der Deny-Liste steht."""
    parts = re.split(r"(?m)^(?=\[submodule )", text)
    kept = []
    for part in parts:
        m = re.search(r"(?m)^\s*path\s*=\s*(\S+)", part)
        if part.startswith("[submodule ") and m and _is_denied(m.group(1), deny):
            continue
        kept.append(part)
    return "".join(kept)


def export_tree(source_rev: str, out_dir: Path, deny: list[str], repo: Path | None = None) -> list[Path]:
    """Entpackt `git archive <rev>` nach out_dir ohne Deny-Pfade.

    Gibt die exportierten Dateien (relativ, posix) zurueck. `git archive` schreibt
    keine Submodule-Inhalte; Gitlinks muessen vom Aufrufer gesetzt werden.
    """
    repo = repo or Path.cwd()
    proc = subprocess.run(
        ["git", "archive", "--format=tar", source_rev],
        cwd=repo, capture_output=True, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git archive fehlgeschlagen: " + proc.stderr.decode("utf-8", "replace").strip())
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    root = out_dir.resolve()
    files: list[Path] = []
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
        for m in tar:
            name = m.name.strip("/")
            if not name or name == "pax_global_header":
                continue
            parts = name.split("/")
            if ".." in parts or ":" in parts[0]:
                continue
            if _is_denied(name, deny):
                continue
            target = (root / name).resolve()
            if root != target and root not in target.parents:
                continue
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isreg():
                target.parent.mkdir(parents=True, exist_ok=True)
                f = tar.extractfile(m)
                if f is not None:
                    target.write_bytes(f.read())
                    files.append(Path(name))
            # Symlinks und Sonderdateien werden bewusst nicht exportiert.
    gm = root / ".gitmodules"
    if gm.is_file():
        gm.write_text(_strip_gitmodules(gm.read_text(encoding="utf-8"), deny), encoding="utf-8")
    return files


# --------------------------------------------------------------------------- scan

_IP = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\d|\.\d)")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.(eyJ[A-Za-z0-9_-]{5,})\.[A-Za-z0-9_-]{3,}")
_AKIA = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_ASSIGN = re.compile(
    r"""(?ix)(?:api[_-]?key|token|secret|passw(?:or)?d)["']?\s*[:=]\s*["']?([A-Za-z0-9_\-+/=]{20,})(?![\w(.\[])"""
)
_PEM = re.compile(
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----\s*([A-Za-z0-9+/=\s]{40,}?)-----END (?:[A-Z]+ )*PRIVATE KEY-----"
)
_SIMPLE: list[tuple[str, re.Pattern[str]]] = [
    ("provider_key", re.compile(r"\bsk-(?:or-v1-|ant-|proj-)?[A-Za-z0-9_\-]{20,}")),
    ("provider_key", re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{10,}")),
    ("provider_key", re.compile(r"\bghp_[A-Za-z0-9]{30,}")),
    ("provider_key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("personal_email", re.compile(r"[\w.+-]+@(?:gmail\.com|gmx\.de|web\.de|t-online\.de)\b", re.I)),
    ("iban", re.compile(r"\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b")),
    ("internal_host", re.compile(r"\btail[0-9a-f]{6}\.ts\.net\b", re.I)),
    ("internal_host", re.compile(r"\b(?:desktop-p303ria|vibemind-offload-1|offload-vm|proxmox)\b", re.I)),
]
_AKIA_EXAMPLE = "AKIAIOSFODNN7EXAMPLE"


def _private_ip(m: re.Match[str]) -> bool:
    o = [int(g) for g in m.groups()]
    if any(x > 255 for x in o):
        return False
    if o == [172, 17, 0, 1]:
        return False
    return (
        o[0] == 10
        or (o[0] == 192 and o[1] == 168)
        or (o[0] == 172 and 16 <= o[1] <= 31)
        or (o[0] == 100 and 64 <= o[1] <= 127)
    )


def _jwt_is_service_role(payload_b64: str) -> bool:
    try:
        pad = "=" * (-len(payload_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload_b64 + pad))
    except (ValueError, UnicodeDecodeError):
        return False
    return isinstance(data, dict) and data.get("role") == "service_role"


def _scan_text(rel: str, text: str) -> list[Violation]:
    found: list[Violation] = []
    for m in _PEM.finditer(text):
        found.append(Violation(rel, text.count("\n", 0, m.start()) + 1, "private_key", _h4(m.group(1))))
    for no, line in enumerate(text.splitlines(), 1):
        if len(line) > 20000:
            line = line[:20000]
        for m in _IP.finditer(line):
            if _private_ip(m):
                found.append(Violation(rel, no, "private_ip", _h4(m.group(0))))
        for m in _JWT.finditer(line):
            if _jwt_is_service_role(m.group(1)):
                found.append(Violation(rel, no, "supabase_service_role", _h4(m.group(0))))
        for m in _AKIA.finditer(line):
            if m.group(0) != _AKIA_EXAMPLE:
                found.append(Violation(rel, no, "provider_key", _h4(m.group(0))))
        for rule, rx in _SIMPLE:
            for m in rx.finditer(line):
                found.append(Violation(rel, no, rule, _h4(m.group(0))))
        for m in _ASSIGN.finditer(line):
            val = m.group(1)
            # Bezeichner/Funktionsaufrufe haben keine Ziffern; echte Secrets fast immer.
            if _entropy(val) >= 3.3 and re.search(r"\d", val) and re.search(r"[A-Za-z]", val):
                found.append(Violation(rel, no, "secret_assignment", _h4(val)))
    return found


def scan_tree(root: Path) -> list[Violation]:
    root = Path(root)
    found: list[Violation] = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if ".git" in rel.split("/") or not p.is_file() or p.is_symlink():
            continue
        try:
            if p.stat().st_size > MAX_SCAN_BYTES:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        found.extend(_scan_text(rel, data.decode("utf-8", "replace")))
    # Duplikate (gleiche Stelle, Regel, Hash) zusammenfassen
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------------- allowlist

_ALLOW_LINE = re.compile(r"^(.+):(\d+):([0-9a-f]{4})$")


def apply_allow(violations: list[Violation], entries: list[str]) -> list[Violation]:
    exact: set[tuple[str, int, str]] = set()
    prefixes: list[str] = []
    for e in entries:
        m = _ALLOW_LINE.match(e)
        if m:
            exact.add((m.group(1), int(m.group(2)), m.group(3)))
        else:
            prefixes.append(e.rstrip("/"))
    kept = []
    for v in violations:
        if (v.path, v.line, v.h4) in exact:
            continue
        if any(v.path == p or v.path.startswith(p + "/") for p in prefixes):
            continue
        kept.append(v)
    return kept


# -------------------------------------------------------------------- submodules

def repo_is_public(url: str) -> bool:
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        return False
    try:
        r = subprocess.run(
            ["gh", "api", f"repos/{m.group(1)}/{m.group(2)}", "--jq", ".visibility"],
            capture_output=True, text=True, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and r.stdout.strip() == "public"


def check_submodules(gitmodules: Path) -> list[Violation]:
    gitmodules = Path(gitmodules)
    if not gitmodules.is_file():
        return []
    found: list[Violation] = []
    for no, line in enumerate(gitmodules.read_text(encoding="utf-8").splitlines(), 1):
        m = re.match(r"\s*url\s*=\s*(\S+)", line)
        if m and not repo_is_public(m.group(1)):
            found.append(Violation(".gitmodules", no, "private_submodule", _h4(m.group(1))))
    return found


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", help="git-Revision, z. B. fix/public-hygiene")
    ap.add_argument("--source-dir", help="(Test) vorhandenes Verzeichnis statt git archive pruefen")
    ap.add_argument("--out", help="Zielverzeichnis fuer den Snapshot (leer oder nicht vorhanden)")
    ap.add_argument("--check-only", action="store_true", help="Snapshot behalten und nur das Gate melden")
    ap.add_argument("--deny", default=str(HERE / "deny.txt"))
    ap.add_argument("--allow", default=str(HERE / "allow.txt"))
    ap.add_argument("--repo", default=str(REPO_ROOT))
    args = ap.parse_args(argv)

    created_out: Path | None = None
    if args.source_dir:
        root = Path(args.source_dir)
    elif args.source and args.out:
        root = Path(args.out)
        if root.exists() and any(root.iterdir()):
            print("FEHLER: --out existiert und ist nicht leer", file=sys.stderr)
            return 1
        created_out = root
        try:
            files = export_tree(args.source, root, load_list(Path(args.deny)), repo=Path(args.repo))
        except RuntimeError as e:
            print(f"FEHLER: {e}", file=sys.stderr)
            return 1
        print(f"exportiert: {len(files)} Dateien nach {root}")
    else:
        print("FEHLER: --source und --out oder --source-dir angeben", file=sys.stderr)
        return 1

    violations = scan_tree(root) + check_submodules(root / ".gitmodules")
    violations = apply_allow(violations, load_list(Path(args.allow)))
    for v in violations:
        print(f"{v.path}:{v.line}  {v.rule}  {v.h4}")
    if violations:
        counts = Counter(v.rule for v in violations)
        print("GATE: " + ", ".join(f"{r}={n}" for r, n in sorted(counts.items())) + f" ({len(violations)} Treffer)")
        if created_out is not None and not args.check_only:
            shutil.rmtree(created_out, ignore_errors=True)
        return 2
    print("GATE: sauber")
    return 0


if __name__ == "__main__":
    sys.exit(main())

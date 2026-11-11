"""Snapshot-Export von vibemind-os mit Deny-Liste und Secret-Gate.

Aufruf:
    py -I scripts/public_export/public_export.py --source <rev> --out <dir> [--check-only]

Exit 0 = Snapshot sauber, 2 = Gate-Verstoss, 1 = Aufruf-/Umgebungsfehler.
Die Ausgabe nennt pro Treffer nur Pfad, Zeile, Regel und sha256[:4], nie Werte.

Fail-closed: deny.txt und die Begriffsdatei muessen existieren und Eintraege haben,
sonst endet der Lauf mit Exit 1 (allow.txt darf fehlen). Die Begriffsdatei liegt
ausserhalb des Repos: --terms, sonst Env VIBEMIND_PRIVATE_TERMS_FILE, sonst
%USERPROFILE%/.config/vibemind/private_terms.sha256.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import os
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
        base = d.strip().removeprefix("./").rstrip("/")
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

TERMS_ENV = "VIBEMIND_PRIVATE_TERMS_FILE"


def default_terms_path() -> Path:
    """Env VIBEMIND_PRIVATE_TERMS_FILE, sonst %USERPROFILE%/.config/vibemind/private_terms.sha256."""
    env = os.environ.get(TERMS_ENV, "").strip()
    if env:
        return Path(env)
    return Path.home() / ".config" / "vibemind" / "private_terms.sha256"


BLOCK = 20000
OVERLAP = 2000

_IP = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\d|\.\d)")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.(eyJ[A-Za-z0-9_-]{5,})\.[A-Za-z0-9_-]{3,}")
_AKIA = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_KEYWORDS = r"(?:api[_-]?key|token|secret|passw(?:or)?d|service[_-]?role|private[_-]?key|access[_-]?key)"
_ASSIGN = re.compile(
    _KEYWORDS + r"""\w*["']?"""                       # Name, auch SECRET_KEY, STRIPE_SECRET_KEY
    r"""(?:\s*:\s*[A-Za-z_][\w.\[\], |]*)?"""         # optionale Typannotation (api_key: str = ...)
    r"""\s*[:=]\s*(?:[bBrRuU]{1,2}(?=["']))?["']?"""  # b"..." / r'...'
    r"""([A-Za-z0-9_\-+/=]{20,})(?![\w(.\[])""",
    re.IGNORECASE,
)
_PEM = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
_SIMPLE: list[tuple[str, re.Pattern[str]]] = [
    ("provider_key", re.compile(r"\bsk-(?:or-v1-|ant-|proj-)?[A-Za-z0-9_\-]{20,}")),
    ("provider_key", re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{10,}")),
    ("provider_key", re.compile(r"\bgh[oprsu]_[A-Za-z0-9]{30,}")),
    ("provider_key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("provider_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),                    # Groq
    ("provider_key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),             # Stripe
    ("provider_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])")),  # Google
    ("provider_key", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),            # Slack
    ("provider_key", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),                     # Hugging Face
    ("provider_key", re.compile(r"(?<![\w:])\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),  # Telegram-Bot
    ("personal_email", re.compile(r"[\w.+-]+@(?:gmail\.com|gmx\.de|web\.de|t-online\.de)\b", re.I)),
    ("iban", re.compile(r"\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b")),
    ("internal_host", re.compile(r"\btail[0-9a-f]{6}\.ts\.net\b", re.I)),
]
_AKIA_EXAMPLE = "AKIAIOSFODNN7EXAMPLE"
_TOKEN = re.compile(r"[A-Za-z0-9._-]{4,}")
# sm_ zaehlt nur mit Laenge, Ziffer und Entropie (sm_config ist ein Bezeichner).
_SM = re.compile(r"\bsm_([A-Za-z0-9]{24,})(?![A-Za-z0-9_])")
_URL_CRED = re.compile(r"\b[A-Za-z][A-Za-z0-9+.\-]*://([^\s:/@\"'<>]+):([^\s@/\"'<>]{6,})@[^\s/@]")
_BEARER = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=\-]{20,})", re.IGNORECASE)
# Platzhalter zaehlen nur als ganze Form, nie als Teilwort: "mytoken3f..." oder ein Wert mit
# "secret" mittendrin wird gemeldet.
_PH_WORT = (r"(?:pass(?:word|wort|wd)?|pw|secret|token|api[_-]?key|key|geheim|changeme|"
            r"example|placeholder|dummy|redacted|credentials?)")
_PLATZHALTER_GANZ = re.compile(
    r"(?:"
    + _PH_WORT                                                                   # password, token
    + r"|(?:your|my|some|example|dummy|test|fake|dein|ihr)[_-]?" + _PH_WORT      # your_password
    + r"(?:[_-]?(?:here|goes[_-]?here))?(?:[_-]?\d+)?"                            # ..._here, ..._123
    + r"|" + _PH_WORT + r"[_-]?(?:here|goes[_-]?here|placeholder|example)"       # token_here
    + r"|\$\{[^}]*\}|\$[A-Za-z_]\w*"                                             # ${VAR}, $VAR
    + r"|\{\{[^}]*\}\}|\{[A-Za-z_][\w.]*\}"                                      # {{var}}, {pw}
    + r"|<[^>]*>"                                                                # <passwort>
    + r"|([xX*.•-])\1*"                                                     # xxxx, ****
    + r")",
    re.IGNORECASE,
)
# Vorlagen-Syntax irgendwo im Wert (kein Literal): ${, {{, %(, %{, %s, %d.
# %d nur ohne folgende Hex-Ziffer, sonst waere %d3 (Prozent-Kodierung) ein Platzhalter.
_VORLAGE = re.compile(r"\$\{|\{\{|%\(|%\{|%s|%d(?![0-9A-Fa-f])")
# user:pass nur auslassen, wenn beide gleich und ein bekannter Standardname sind (user:user).
_STANDARD_ZUGANG = frozenset({"user", "admin", "root", "postgres", "guest", "test", "demo"})


def _platzhalter(wert: str) -> bool:
    """Offensichtliche Platzhalter (${X}, <pw>, ****, changeme, your_password) statt echter Werte."""
    return bool(_PLATZHALTER_GANZ.fullmatch(wert) or _VORLAGE.search(wert))


def _geheimnis_form(wert: str, schwelle: float = 3.3) -> bool:
    """Bezeichner/Funktionsaufrufe haben keine Ziffern; echte Secrets fast immer."""
    return _entropy(wert) >= schwelle and bool(re.search(r"\d", wert)) and bool(re.search(r"[A-Za-z]", wert))


def load_private_terms(path: Path | None = None) -> frozenset[str]:
    """sha256-Hexwerte (kleingeschrieben) bekannter Infra-Namen; der Klartext steht nirgends im Repo."""
    return frozenset(
        t.lower() for t in load_list(path or default_terms_path()) if re.fullmatch(r"[0-9a-fA-F]{64}", t)
    )


def _term_candidates(token: str):
    """Token, seine Domain-Labels und alle zusammenhaengenden Teilfolgen, kleingeschrieben.

    Teilfolgen entstehen an "-" und "_" und werden mit "-" verbunden: host_abcd ergibt host-abcd.
    """
    token = token.strip("._-").lower()
    yield token
    for label in token.split("."):
        yield label
        parts = [p for p in re.split(r"[-_]", label) if p]
        n = min(len(parts), 8)
        for i in range(n):
            for j in range(i + 1, n + 1):
                yield "-".join(parts[i:j])


def _private_term_hits(line: str, terms: frozenset[str]) -> list[str]:
    hits: list[str] = []
    for m in _TOKEN.finditer(line):
        for cand in _term_candidates(m.group(0)):
            if len(cand) >= 4:
                d = hashlib.sha256(cand.encode("utf-8")).hexdigest()
                if d in terms:
                    hits.append(d)
    return hits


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


def _blocks(line: str):
    """Lange Zeilen in ueberlappenden Bloecken scannen statt zu kuerzen."""
    if len(line) <= BLOCK:
        yield line
        return
    step = BLOCK - OVERLAP
    for start in range(0, len(line), step):
        yield line[start:start + BLOCK]
        if start + BLOCK >= len(line):
            break


def _scan_line(rel: str, no: int, line: str, terms: frozenset[str]) -> list[Violation]:
    found: list[Violation] = []
    for m in _PEM.finditer(line):
        found.append(Violation(rel, no, "private_key", _h4(line[m.end():m.end() + 64])))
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
    for m in _SM.finditer(line):
        if _geheimnis_form(m.group(1), 3.5):
            found.append(Violation(rel, no, "provider_key", _h4(m.group(0))))
    for m in _URL_CRED.finditer(line):
        user, pw = m.group(1), m.group(2)
        standard = pw.lower() == user.lower() and pw.lower() in _STANDARD_ZUGANG
        if not _platzhalter(pw) and not standard:
            found.append(Violation(rel, no, "url_credentials", _h4(pw)))
    for m in _BEARER.finditer(line):
        if not _platzhalter(m.group(1)) and _geheimnis_form(m.group(1), 3.0):
            found.append(Violation(rel, no, "bearer_token", _h4(m.group(1))))
    for m in _ASSIGN.finditer(line):
        val = m.group(1)
        if _geheimnis_form(val):
            found.append(Violation(rel, no, "secret_assignment", _h4(val)))
    if terms:
        for d in _private_term_hits(line, terms):
            found.append(Violation(rel, no, "private_term", d[:4]))
    return found


def _scan_text(rel: str, text: str, terms: frozenset[str] = frozenset()) -> list[Violation]:
    found: list[Violation] = []
    for no, line in enumerate(text.splitlines(), 1):
        for block in _blocks(line):
            found.extend(_scan_line(rel, no, block, terms))
    return found


def _lesbar(text: str) -> bool:
    return sum(c.isprintable() or c in "\r\n\t" for c in text) >= 0.9 * len(text)


def _decode(data: bytes) -> str | None:
    """Text aus den Rohbytes oder None, wenn die Datei nicht als Text lesbar ist."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    nul = data.count(b"\0")
    if nul == 0:
        return data.decode("utf-8", "replace")
    if nul * 4 >= len(data):                      # UTF-16 ohne BOM (jedes zweite Byte NUL)
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                text = data.decode(enc)
            except UnicodeDecodeError:
                continue
            if _lesbar(text):
                return text
        return None
    try:                                            # einzelne NULs in sonst lesbarem Text
        text = data.replace(b"\0", b" ").decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if _lesbar(text) else None


def scan_tree(root: Path, terms: frozenset[str] | None = None) -> list[Violation]:
    root = Path(root)
    if terms is None:
        terms = load_private_terms()
    found: list[Violation] = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if ".git" in rel.split("/") or p.is_symlink():
            continue
        try:
            if not p.is_file():
                continue
            size = p.stat().st_size
            if size > MAX_SCAN_BYTES:
                found.append(Violation(rel, 0, "unscanned", _h4(f"{rel}:{size}")))
                continue
            data = p.read_bytes()
        except OSError:
            found.append(Violation(rel, 0, "unscanned", _h4(rel)))
            continue
        text = _decode(data)
        if text is None:
            found.append(Violation(rel, 0, "unscanned", hashlib.sha256(data).hexdigest()[:4]))
            continue
        found.extend(_scan_text(rel, text, terms))
    # Duplikate (gleiche Stelle, Regel, Hash) zusammenfassen
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------------- allowlist

_ALLOW_LINE = re.compile(r"^(.+):(\d+):([0-9a-f]{4})$")
MEDIA_EXT = frozenset({"png", "jpg", "jpeg", "webp", "gif", "ico", "woff", "woff2", "ttf", "otf",
                       "mp3", "wav", "ogg", "mp4", "pdf"})


RULES = frozenset({
    "private_key", "private_ip", "supabase_service_role", "provider_key", "personal_email", "iban",
    "internal_host", "url_credentials", "bearer_token", "secret_assignment", "private_term",
    "unscanned", "private_submodule",
})


class AllowError(ValueError):
    """Ungueltiger Allowlist-Eintrag (z. B. Pfad ohne Regel)."""


def apply_allow(violations: list[Violation], entries: list[str]) -> list[Violation]:
    """Allowlist-Formen:

    - `pfad:zeile:h4`  eine einzelne Fundstelle
    - `pfad regel`     Datei oder Verzeichnis-Praefix, aber nur fuer diese eine Regel
    - `*.ext`          Medien-Endung, nur fuer `unscanned`

    Ein Pfad ohne Regel (Ganzdatei fuer alle Regeln) oder eine unbekannte Regel wirft AllowError.
    """
    exact: set[tuple[str, int, str]] = set()
    prefixes: list[tuple[str, str]] = []
    media: set[str] = set()
    for e in entries:
        m = _ALLOW_LINE.match(e)
        if m:
            exact.add((m.group(1), int(m.group(2)), m.group(3)))
            continue
        if e.startswith("*."):
            ext = e[2:].lower()
            if ext in MEDIA_EXT:
                media.add(ext)
            continue
        teile = e.split()
        if len(teile) != 2:
            raise AllowError(f"Allowlist-Eintrag ohne Regel (Form: pfad regel): {e}")
        pfad, regel = teile
        if regel not in RULES:
            raise AllowError(f"Allowlist-Eintrag mit unbekannter Regel {regel!r}: {pfad}")
        prefixes.append((pfad.rstrip("/"), regel))
    kept = []
    for v in violations:
        if (v.path, v.line, v.h4) in exact:
            continue
        if any(v.rule == r and (v.path == p or v.path.startswith(p + "/")) for p, r in prefixes):
            continue
        if v.rule == "unscanned" and "." in v.path and v.path.rsplit(".", 1)[-1].lower() in media:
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
    ap.add_argument("--terms", default=None,
                    help=f"Datei mit sha256-Hashes privater Begriffe (Vorgabe: Env {TERMS_ENV}, "
                         "sonst %%USERPROFILE%%/.config/vibemind/private_terms.sha256)")
    ap.add_argument("--repo", default=str(REPO_ROOT))
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")   # Pfade mit Nicht-cp1252-Zeichen

    # Fail-closed: ohne deny-Liste oder Begriffsdatei kein Export und kein "sauber".
    deny_path = Path(args.deny)
    deny = load_list(deny_path)
    if not deny:
        grund = "fehlt" if not deny_path.is_file() else "ist leer"
        print(f"FEHLER: deny-Liste {grund}: {deny_path}", file=sys.stderr)
        return 1
    terms_path = Path(args.terms) if args.terms else default_terms_path()
    terms = load_private_terms(terms_path)
    if not terms:
        grund = "fehlt" if not terms_path.is_file() else "enthaelt keine sha256-Eintraege"
        print(f"FEHLER: Begriffsdatei {grund}: {terms_path} "
              f"(--terms oder Env {TERMS_ENV} setzen)", file=sys.stderr)
        return 1
    allow_entries = load_list(Path(args.allow))       # allow darf fehlen
    try:
        apply_allow([], allow_entries)                # Eintraege vor dem Export pruefen
    except AllowError as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 1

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
            files = export_tree(args.source, root, deny, repo=Path(args.repo))
        except RuntimeError as e:
            print(f"FEHLER: {e}", file=sys.stderr)
            return 1
        print(f"exportiert: {len(files)} Dateien nach {root}")
    else:
        print("FEHLER: --source und --out oder --source-dir angeben", file=sys.stderr)
        return 1

    violations = scan_tree(root, terms) + check_submodules(root / ".gitmodules")
    violations = apply_allow(violations, allow_entries)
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

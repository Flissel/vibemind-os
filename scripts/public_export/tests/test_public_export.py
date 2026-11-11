"""Tests fuer das Snapshot-Export-Gate. Fake-Werte entstehen zur Laufzeit."""
from __future__ import annotations

import base64
import json
import math
import secrets
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import public_export as pe  # noqa: E402
from public_export import check_submodules, export_tree, main, scan_tree  # noqa: E402


def _b64(obj: dict) -> str:
    raw = json.dumps(obj).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _fake_jwt(role: str) -> str:
    sig = secrets.token_urlsafe(24)
    return f"{_b64({'alg': 'HS256', 'typ': 'JWT'})}.{_b64({'role': role, 'iss': 'x'})}.{sig}"


@pytest.fixture(autouse=True)
def _test_terms(tmp_path_factory, monkeypatch):
    """main verlangt eine Begriffsdatei (fail-closed); Tests nutzen eine zufaellige statt der echten."""
    import hashlib
    f = tmp_path_factory.mktemp("terms") / "terms.sha256"
    f.write_text(hashlib.sha256(secrets.token_hex(8).encode()).hexdigest() + "\n")
    monkeypatch.setenv(pe.TERMS_ENV, str(f))
    return f


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        cwd=cwd, check=True, capture_output=True,
    )


@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "security/pocs/offense").mkdir(parents=True)
    (repo / "security/pocs/offense/x.py").write_text("print('poc')\n")
    (repo / "keep.py").write_text("x = 1\n")
    (repo / ".gitmodules").write_text(
        '[submodule "a"]\n\tpath = spaces/a\n\turl = https://github.com/o/a.git\n'
        '[submodule "d"]\n\tpath = spaces/video/vibevideo_deepfake\n\turl = https://github.com/o/d.git\n'
    )
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    monkeypatch.chdir(repo)
    return SimpleNamespace(path=repo, out=tmp_path / "out")


def test_deny_paths_werden_nicht_exportiert(tmp_repo):
    files = export_tree("HEAD", tmp_repo.out, ["security/pocs/offense/"])
    assert not any(f.as_posix().startswith("security/pocs/offense/") for f in files)
    assert Path("keep.py") in files
    assert not (tmp_repo.out / "security/pocs/offense").exists()


def test_deny_submodule_wird_aus_gitmodules_entfernt(tmp_repo):
    export_tree("HEAD", tmp_repo.out, ["spaces/video/vibevideo_deepfake"])
    text = (tmp_repo.out / ".gitmodules").read_text()
    assert "deepfake" not in text
    assert 'submodule "a"' in text


def test_gate_blocks_private_ip_in_renamed_file(tmp_path):
    (tmp_path / "neu/ort.md").parent.mkdir(parents=True)
    (tmp_path / "neu/ort.md").write_text("host: 192.168." + "178.65\n")
    v = scan_tree(tmp_path)
    assert [(x.path, x.rule) for x in v] == [("neu/ort.md", "private_ip")]


def test_docker_bridge_und_loopback_sind_ok(tmp_path):
    (tmp_path / "a.md").write_text("172.17.0.1 und 127.0.0.1\n")
    assert [x.rule for x in scan_tree(tmp_path)] == []


def test_tailnet_regeln(tmp_path):
    (tmp_path / "a.md").write_text("h.ts.net und x.ts.net\n")
    assert scan_tree(tmp_path) == []
    (tmp_path / "b.md").write_text("host tail" + "1a2b3c.ts.net\n")
    assert [x.rule for x in scan_tree(tmp_path)] == ["internal_host"]


def test_gate_blocks_service_role_jwt(tmp_path):
    (tmp_path / "c.env").write_text("K=" + _fake_jwt("service_role") + "\n")
    assert any(x.rule == "supabase_service_role" for x in scan_tree(tmp_path))


def test_anon_jwt_ist_ok(tmp_path):
    (tmp_path / "c.env").write_text("K=" + _fake_jwt("anon") + "\n")
    assert not any(x.rule == "supabase_service_role" for x in scan_tree(tmp_path))


def test_provider_key_und_email(tmp_path):
    (tmp_path / "p.txt").write_text("k = sk-or-v1-" + secrets.token_hex(20) + "\n")
    (tmp_path / "m.txt").write_text("me@" + "gmail.com\n")
    rules = sorted(x.rule for x in scan_tree(tmp_path))
    assert rules == ["personal_email", "provider_key"]


def test_gate_blocks_private_submodule(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "repo_is_public", lambda url: "deepfake" not in url)
    (tmp_path / ".gitmodules").write_text(
        '[submodule "x"]\n\tpath = x\n\turl = https://github.com/Flissel/vibevideo-deepfake.git\n'
    )
    assert [x.rule for x in check_submodules(tmp_path / ".gitmodules")] == ["private_submodule"]


def test_ausgabe_enthaelt_keinen_wert(tmp_path, capsys):
    val = secrets.token_urlsafe(30)
    (tmp_path / "a.py").write_text(f'api_key = "{val}"\n')
    assert main(["--check-only", "--source-dir", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert val[:6] not in out
    assert "a.py" in out and "secret_assignment" in out


def test_allowlist_pfad_zeile_hash(tmp_path, capsys):
    (tmp_path / "a.md").write_text("ip 192.168." + "1.1\n")
    v = scan_tree(tmp_path)[0]
    allow = tmp_path / "allow.txt"
    allow.write_text(f"a.md:{v.line}:{v.h4}  # Grund\n")
    assert main(["--check-only", "--source-dir", str(tmp_path), "--allow", str(allow)]) == 0
    allow.write_text("a.md private_ip  # ganze Datei, nur diese Regel\n")
    assert main(["--check-only", "--source-dir", str(tmp_path), "--allow", str(allow)]) == 0
    allow.write_text("a.md secret_assignment  # andere Regel deckt den Treffer nicht\n")
    assert main(["--check-only", "--source-dir", str(tmp_path), "--allow", str(allow)]) == 2


def test_sauberer_baum_exit_0(tmp_path):
    (tmp_path / "ok.py").write_text("x = 1\n")
    assert main(["--check-only", "--source-dir", str(tmp_path)]) == 0


# ----------------------------------------------------------------- Fix-Runde 1

def _wert() -> str:
    """Zufaelliger Fake-Wert mit Ziffer, Buchstabe und hoher Entropie (zur Laufzeit erzeugt)."""
    while True:
        v = "k7" + secrets.token_urlsafe(30)
        if pe._entropy(v) >= 3.6 and not v.endswith(("-", "_")):
            return v


@pytest.mark.parametrize("vorlage", [
    'SECRET_KEY = "{v}"',
    "STRIPE_SECRET_KEY={v}",
    "SUPABASE_SERVICE_ROLE_KEY={v}",
    'api_key: str = "{v}"',
    'api_key = b"{v}"',
    "client_secret: 'r{v}'".replace("'r{v}'", "'{v}'"),
    '"password": "{v}"',
])
def test_secret_assignment_varianten(tmp_path, vorlage):
    v = _wert()
    (tmp_path / "c.py").write_text(vorlage.format(v=v) + "\n")
    assert [x.rule for x in scan_tree(tmp_path)] == ["secret_assignment"]


def test_secret_assignment_ohne_fehlalarme(tmp_path):
    (tmp_path / "c.py").write_text(
        "tokenizer = AutoTokenizer.from_pretrained(model_name_or_path)\n"
        "max_tokens_per_request = some_function_with_long_name(arg)\n"
        "api_key = os.environ.get('SOME_LONG_ENVIRONMENT_NAME')\n"
    )
    assert scan_tree(tmp_path) == []


# --- private_terms (R13): nur Hashes, Begriffe zur Laufzeit

def _terms(tmp_path, *begriffe):
    f = tmp_path / "terms.sha256"
    import hashlib
    f.write_text("# Kommentar\n" + "\n".join(hashlib.sha256(b.encode()).hexdigest() for b in begriffe) + "\n")
    return pe.load_private_terms(f)


@pytest.mark.parametrize("zeile", [
    "ssh {t} 'ls'",
    "Ziel: {T}:/home/x",
    "https://{t}.example.test/x",
    "x-{t}-y und {t}-vm",
    "Der {T}-Rechner",
])
def test_private_term_wird_gefunden(tmp_path, zeile):
    term = "host-" + secrets.token_hex(4)
    t = _terms(tmp_path, term)
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.md").write_text(zeile.format(t=term, T=term.upper()) + "\n")
    v = scan_tree(root, t)
    assert [x.rule for x in v] == ["private_term"]
    assert term not in repr(v)


def test_private_term_domain_label_und_teilfolge(tmp_path):
    kern = secrets.token_hex(5)
    t = _terms(tmp_path, "tail" + kern, "vm-" + kern)
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.md").write_text(f"x.tail{kern}.ts.net und a-vm-{kern}-b\n")
    assert [x.rule for x in scan_tree(root, t)] == ["private_term", "private_term"]


def test_private_term_harmloser_text_ist_ok(tmp_path):
    t = _terms(tmp_path, "host-" + secrets.token_hex(4))
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.md").write_text("normaler Text mit host-name und vm-host\n")
    assert scan_tree(root, t) == []


def test_klartext_der_echten_namen_steht_in_keiner_gate_datei(monkeypatch):
    monkeypatch.delenv(pe.TERMS_ENV, raising=False)
    echt = pe.default_terms_path()
    if not echt.is_file():
        pytest.skip("echte Begriffsdatei liegt nur auf dem Maintainer-Rechner")
    hashes = pe.load_private_terms(echt)
    assert len(hashes) >= 4
    gate_dir = Path(pe.__file__).resolve().parent
    treffer = []
    for p in gate_dir.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".txt", ".sha256"}:
            treffer += [(p.name, x.rule) for x in scan_tree_file(p, hashes)]
    assert treffer == []


def scan_tree_file(p: Path, terms):
    return pe._scan_text(p.name, p.read_text(encoding="utf-8"), terms)


def test_main_terms_parameter(tmp_path, capsys):
    term = "host-" + secrets.token_hex(4)
    _terms(tmp_path, term)
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.md").write_text(f"ssh {term}\n")
    assert main(["--check-only", "--source-dir", str(root), "--terms", str(tmp_path / "terms.sha256")]) == 2
    out = capsys.readouterr().out
    assert term not in out and "private_term" in out


# --- F4: nichts wird still uebersprungen

def test_binaer_ist_unscanned(tmp_path):
    (tmp_path / "x.bin").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0" + secrets.token_bytes(64).replace(b"\0", b"\1") + b"\0\xff\xfe")
    v = scan_tree(tmp_path)
    assert [(x.path, x.rule) for x in v] == [("x.bin", "unscanned")]


def test_unscanned_medien_per_endung_freigeben_andere_nicht(tmp_path):
    (tmp_path / "a.png").write_bytes(b"\x89PNG\0\0\xff\xd8" * 10)
    (tmp_path / "b.bin").write_bytes(b"\0\xff\xd8\x80" * 10)
    v = scan_tree(tmp_path)
    assert {x.path for x in v} == {"a.png", "b.bin"}
    rest = pe.apply_allow(v, ["*.png", "*.bin"])          # *.bin ist keine erlaubte Medienendung
    assert [x.path for x in rest] == ["b.bin"]
    assert pe.apply_allow(v, ["b.bin unscanned"]) == [x for x in v if x.path == "a.png"]


def test_allowlist_endung_gilt_nicht_fuer_andere_regeln(tmp_path):
    (tmp_path / "a.pdf").write_text("host: 192.168." + "1.1\n")
    rest = pe.apply_allow(scan_tree(tmp_path), ["*.pdf"])
    assert [x.rule for x in rest] == ["private_ip"]


def test_grosse_datei_ist_unscanned(tmp_path, monkeypatch):
    monkeypatch.setattr(pe, "MAX_SCAN_BYTES", 100)
    (tmp_path / "gross.txt").write_text("x" * 200)
    assert [(x.path, x.rule) for x in scan_tree(tmp_path)] == [("gross.txt", "unscanned")]


def test_oserror_ist_unscanned(tmp_path, monkeypatch):
    (tmp_path / "kaputt.txt").write_text("x = 1\n")
    echt = Path.read_bytes

    def lesen(self):
        if self.name == "kaputt.txt":
            raise PermissionError("nein")
        return echt(self)

    monkeypatch.setattr(Path, "read_bytes", lesen)
    assert [(x.path, x.rule) for x in scan_tree(tmp_path)] == [("kaputt.txt", "unscanned")]


@pytest.mark.parametrize("kodierung", ["utf-16", "utf-16-le", "utf-16-be"])
def test_utf16_wird_gescannt(tmp_path, kodierung):
    text = 'api_key = "' + _wert() + '"\n' + "host 192.168." + "1.1\n"
    (tmp_path / "u.txt").write_bytes(text.encode(kodierung))
    assert sorted(x.rule for x in scan_tree(tmp_path)) == ["private_ip", "secret_assignment"]


def test_einzelne_nul_bytes_im_text_werden_ersetzt_und_gescannt(tmp_path):
    (tmp_path / "lock.ts").write_bytes(b"export const x = 1;\n\0\0\0\0\nhost = 192.168." + b"1.1\n")
    assert [x.rule for x in scan_tree(tmp_path)] == ["private_ip"]


@pytest.mark.parametrize("position", [30000, 17950, 18000, 25000])
def test_lange_zeile_wird_in_bloecken_gescannt(tmp_path, position):
    zeile = "a " * (position // 2) + "ip 192.168." + "1.1 " + "b " * 5000
    (tmp_path / "min.js").write_text(zeile + "\n")
    assert [x.rule for x in scan_tree(tmp_path)] == ["private_ip"]


def test_pem_marker_allein_genuegt(tmp_path):
    marker = "-----BEGIN RSA PRIVATE " + "KEY-----"
    (tmp_path / "a.pem").write_text(marker + "\n")
    (tmp_path / "b.py").write_text(f'K = "{marker}\\nabc"\n')
    v = scan_tree(tmp_path)
    assert sorted((x.path, x.rule) for x in v) == [("a.pem", "private_key"), ("b.py", "private_key")]
    assert all(len(x.h4) == 4 for x in v)


def test_pem_leerer_test_header_per_allowlist(tmp_path):
    marker = "-----BEGIN PRIVATE " + "KEY-----"
    (tmp_path / "t.py").write_text(f'H = "{marker}"\n')
    v = scan_tree(tmp_path)[0]
    allow = tmp_path / "allow.txt"
    allow.write_text(f"t.py:{v.line}:{v.h4}  # leerer Test-Header\n")
    assert pe.apply_allow([v], pe.load_list(allow)) == []


def test_main_meldet_unscanned_mit_exit_2(tmp_path, capsys):
    (tmp_path / "x.bin").write_bytes(b"\0\xff\xd8\x80" * 10)
    assert main(["--check-only", "--source-dir", str(tmp_path)]) == 2
    assert "unscanned" in capsys.readouterr().out


# ----------------------------------------------------------------- Final-Fix F1

def test_default_terms_pfad_env_und_userprofile(monkeypatch, tmp_path):
    monkeypatch.setenv(pe.TERMS_ENV, str(tmp_path / "t.sha256"))
    assert pe.default_terms_path() == tmp_path / "t.sha256"
    monkeypatch.delenv(pe.TERMS_ENV)
    assert pe.default_terms_path() == Path.home() / ".config" / "vibemind" / "private_terms.sha256"


def test_begriffsdatei_im_quellbaum_wird_nicht_exportiert(tmp_path):
    repo = tmp_path / "repo"
    (repo / "scripts/public_export").mkdir(parents=True)
    (repo / "scripts/public_export/private_terms.sha256").write_text("0" * 64 + "\n")
    (repo / "keep.py").write_text("x = 1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    deny = pe.load_list(pe.HERE / "deny.txt")
    files = export_tree("HEAD", tmp_path / "out", deny, repo=repo)
    assert Path("keep.py") in files
    assert not any(f.name == "private_terms.sha256" for f in files)
    assert not (tmp_path / "out/scripts/public_export/private_terms.sha256").exists()


def test_deny_eintrag_mit_fuehrendem_punkt_greift(tmp_path):
    assert pe._is_denied(".claude/settings.json", [".claude/"])
    assert pe._is_denied(".claude", ["./.claude/"])
    assert not pe._is_denied("claude/x.py", [".claude/"])
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/settings.json").write_text("{}\n")
    (repo / "keep.py").write_text("x = 1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    files = export_tree("HEAD", tmp_path / "out", [".claude/"], repo=repo)
    assert [f.as_posix() for f in files] == ["keep.py"]


@pytest.mark.parametrize("inhalt", [None, "", "# nur Kommentar\n"])
def test_main_ohne_deny_liste_exit_1(tmp_path, capsys, inhalt):
    (tmp_path / "src").mkdir()
    deny = tmp_path / "deny.txt"
    if inhalt is not None:
        deny.write_text(inhalt)
    assert main(["--check-only", "--source-dir", str(tmp_path / "src"), "--deny", str(deny)]) == 1
    assert "deny-Liste" in capsys.readouterr().err


@pytest.mark.parametrize("inhalt", [None, "", "# nur Kommentar\nkein-hash\n"])
def test_main_ohne_begriffsdatei_exit_1(tmp_path, capsys, monkeypatch, inhalt):
    (tmp_path / "src").mkdir()
    terms = tmp_path / "terms.sha256"
    if inhalt is not None:
        terms.write_text(inhalt)
    assert main(["--check-only", "--source-dir", str(tmp_path / "src"), "--terms", str(terms)]) == 1
    assert "Begriffsdatei" in capsys.readouterr().err
    monkeypatch.setenv(pe.TERMS_ENV, str(terms))           # auch ueber die Env
    assert main(["--check-only", "--source-dir", str(tmp_path / "src")]) == 1


def test_main_ohne_allowlist_ist_ok(tmp_path):
    (tmp_path / "src").mkdir()
    assert main(["--check-only", "--source-dir", str(tmp_path / "src"),
                 "--allow", str(tmp_path / "fehlt.txt")]) == 0


@pytest.mark.parametrize("eintrag", ["a.md", "a.md  # ganze Datei", "ordner/", "a.md private_ip extra",
                                     "a.md unbekannte_regel"])
def test_allowlist_ohne_gueltige_regel_exit_1(tmp_path, capsys, eintrag):
    (tmp_path / "src").mkdir()
    allow = tmp_path / "allow.txt"
    allow.write_text(eintrag + "\n")
    assert main(["--check-only", "--source-dir", str(tmp_path / "src"), "--allow", str(allow)]) == 1
    assert "Allowlist" in capsys.readouterr().err
    with pytest.raises(pe.AllowError):
        pe.apply_allow([], pe.load_list(allow))


def test_allowlist_pfad_regel_gilt_nur_fuer_diese_regel(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d/a.py").write_text('ip = "192.168.' + '1.1"\napi_key = "' + _wert() + '"\n')
    v = scan_tree(tmp_path, frozenset())
    assert sorted(x.rule for x in v) == ["private_ip", "secret_assignment"]
    assert [x.rule for x in pe.apply_allow(v, ["d/ private_ip"])] == ["secret_assignment"]
    assert [x.rule for x in pe.apply_allow(v, ["d/a.py private_ip"])] == ["secret_assignment"]


def _alnum(n: int) -> str:
    """Zufaellige Buchstaben/Ziffern mit mindestens einer Ziffer und einem Buchstaben."""
    import string
    abc = string.ascii_letters + string.digits
    while True:
        v = "".join(secrets.choice(abc) for _ in range(n))
        if any(c.isdigit() for c in v) and any(c.isalpha() for c in v) and pe._entropy(v) >= min(3.6, math.log2(n) - 0.5):
            return v


@pytest.mark.parametrize("bau", [
    lambda: "gsk_" + _alnum(52),
    lambda: "sk_" + "live_" + _alnum(24),
    lambda: "rk_" + "live_" + _alnum(24),
    lambda: "AI" + "za" + _alnum(35),
    lambda: "xox" + "b-" + "-".join(str(10**11 + secrets.randbelow(10**11)) for _ in range(2)) + "-" + _alnum(24),
    lambda: "xox" + "p-" + _alnum(30),
    lambda: "hf_" + _alnum(34),
    lambda: "gh" + "o_" + _alnum(36),
    lambda: "gh" + "s_" + _alnum(36),
    lambda: "gh" + "u_" + _alnum(36),
    lambda: "gh" + "r_" + _alnum(36),
    lambda: "github" + "_pat_" + _alnum(22) + "_" + _alnum(59),
    lambda: "sm" + "_" + _alnum(32),
    lambda: str(1000000000 + secrets.randbelow(10**9)) + ":AA" + _alnum(33),
], ids=["gsk", "sk_live", "rk_live", "AIza", "xoxb", "xoxp", "hf", "gho", "ghs", "ghu", "ghr",
        "github_pat", "sm", "telegram"])
def test_praefix_schluessel_ohne_zuweisung(tmp_path, bau):
    wert = bau()
    (tmp_path / "a.md").write_text(f"siehe {wert} im Text\n")
    v = scan_tree(tmp_path, frozenset())
    assert [x.rule for x in v] == ["provider_key"]
    assert wert not in repr(v)


@pytest.mark.parametrize("zeile", [
    "sm_config = load()",
    "from sm_utils import sm_client_factory_builder",
    "hf_hub_download(repo_id)",
    "gho_ = 1",
    "xoxb-",
    "AIza_kurz",
    "port 12345678:abc",
])
def test_praefix_bezeichner_sind_ok(tmp_path, zeile):
    (tmp_path / "a.py").write_text(zeile + "\n")
    assert scan_tree(tmp_path, frozenset()) == []


def test_sm_mit_niedriger_entropie_ist_ok(tmp_path):
    (tmp_path / "a.py").write_text("x = sm_" + "ab1" * 10 + "\n")
    assert scan_tree(tmp_path, frozenset()) == []


def test_zugangsdaten_in_url(tmp_path):
    pw = _alnum(14)
    (tmp_path / "a.env").write_text(f"DB=postgresql://app:{pw}@db.example.test:5432/x\n")
    v = scan_tree(tmp_path, frozenset())
    assert [x.rule for x in v] == ["url_credentials"]
    assert pw not in repr(v)


def test_zugangsdaten_in_url_mit_sonderzeichen(tmp_path):
    pw = _alnum(14) + "!#&"
    (tmp_path / "a.env").write_text(f"redis://user:{pw}@cache.example.test\n")
    assert [x.rule for x in scan_tree(tmp_path, frozenset())] == ["url_credentials"]


@pytest.mark.parametrize("zeile", [
    "postgresql://postgres:postgres@localhost:5432/db",
    "postgresql://user:password@localhost/db",
    "postgresql://user:${DB_PASS}@localhost/db",
    "postgresql://user:<passwort>@localhost/db",
    "https://user:****@host.example.test",
    "redis://:changeme@localhost:6379",
    "https://user:kurz@host.example.test",
    "postgresql://u:{pw}@h/db",
    "https://example.test/pfad@version",
])
def test_url_platzhalter_sind_ok(tmp_path, zeile):
    (tmp_path / "a.md").write_text(zeile + "\n")
    assert scan_tree(tmp_path, frozenset()) == []


def test_bearer_token(tmp_path):
    t = _alnum(40)
    (tmp_path / "a.sh").write_text(f'curl -H "Authorization: Bearer {t}" https://api.example.test\n')
    v = scan_tree(tmp_path, frozenset())
    assert [x.rule for x in v] == ["bearer_token"]
    assert t not in repr(v)


@pytest.mark.parametrize("zeile", [
    'headers = {"Authorization": f"Bearer {self.api_key}"}',
    "Authorization: Bearer ${ROWBOAT_BEARER_TOKEN_VALUE}",
    "Authorization: Bearer <your-token-goes-here-123>",
    "Authorization: Bearer YOUR_TOKEN_HERE_1234567890",
    "Authorization: Bearer xxxxxxxxxxxxxxxxxxxxxxxxxxx",
])
def test_bearer_platzhalter_sind_ok(tmp_path, zeile):
    (tmp_path / "a.py").write_text(zeile + "\n")
    assert scan_tree(tmp_path, frozenset()) == []


def test_pgp_private_key_block(tmp_path):
    (tmp_path / "k.asc").write_text("-----BEGIN PGP PRIVATE " + "KEY BLOCK-----\n")
    assert [x.rule for x in scan_tree(tmp_path, frozenset())] == ["private_key"]


def test_private_term_mit_unterstrich(tmp_path):
    kern = secrets.token_hex(4)
    t = _terms(tmp_path, "host-" + kern)
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.py").write_text(f"ZIEL = host_{kern}\nx = mein_host_{kern}_vm\n")
    v = scan_tree(root, t)
    assert [(x.line, x.rule) for x in v] == [(1, "private_term"), (2, "private_term")]
    assert kern not in repr(v)


# ----------------------------------------------------------------- F2 (R20): Platzhalter enger

@pytest.mark.parametrize("bau", [
    lambda: _alnum(10) + "%40" + _alnum(6),             # Prozent-kodiertes @
    lambda: _alnum(8) + "%2F%3A" + _alnum(6),
    lambda: _alnum(8) + "%d3" + _alnum(6),              # %d + Hex ist Kodierung, keine Vorlage
    lambda: "mytoken" + _alnum(14),                     # Wort nur als Teilwort
    lambda: _alnum(10) + "secret" + _alnum(10),
    lambda: "your" + _alnum(16),
    lambda: _alnum(12) + "password",
    lambda: "geheim" + _alnum(12),
], ids=["pct40", "pct2f3a", "pctd3", "mytoken", "secret_mitte", "your_praefix", "password_suffix",
        "geheim_praefix"])
def test_url_zugangsdaten_trotz_teilwort_oder_prozent(tmp_path, bau):
    pw = bau()
    (tmp_path / "a.env").write_text(f"DB=postgresql://app:{pw}@db.example.test/x\n")
    v = scan_tree(tmp_path, frozenset())
    assert [x.rule for x in v] == ["url_credentials"]
    assert pw not in repr(v)


@pytest.mark.parametrize("bau", [
    lambda: "mytoken" + _alnum(20),
    lambda: _alnum(12) + "secret" + _alnum(12),
    lambda: "your" + _alnum(24),
], ids=["mytoken", "secret_mitte", "your_praefix"])
def test_bearer_trotz_teilwort(tmp_path, bau):
    t = bau()
    (tmp_path / "a.sh").write_text(f"Authorization: Bearer {t}\n")
    assert [x.rule for x in scan_tree(tmp_path, frozenset())] == ["bearer_token"]


@pytest.mark.parametrize("bau", [
    lambda: "your_password",
    lambda: "YOUR-PASSWORD-HERE",
    lambda: "my_secret_123",
    lambda: "token_here",
    lambda: "changeme",
    lambda: "${" + _alnum(8).upper() + "}",
    lambda: "$" + "PG_" + _alnum(6).upper(),
    lambda: "{{" + "db_pw_" + _alnum(4) + "}}",
    lambda: "%(" + "pw_" + _alnum(4) + ")s",
    lambda: "%s" + _alnum(4),
    lambda: "%{" + "pw" + "}",
    lambda: "x" * 12,
    lambda: "*" * 8,
], ids=["your_password", "YOUR-PASSWORD-HERE", "my_secret_123", "token_here", "changeme", "dollar_brace",
        "dollar_var", "jinja", "pct_paren", "pct_s", "pct_brace", "xxx", "sterne"])
def test_url_echte_platzhalter_bleiben_ausgenommen(tmp_path, bau):
    pw = bau()
    (tmp_path / "a.env").write_text(f"DB=postgresql://app:{pw}@db.example.test/x\n")
    assert scan_tree(tmp_path, frozenset()) == []


@pytest.mark.parametrize("name", ["admin", "root", "postgres", "guest"])
def test_url_standardzugang_user_gleich_pass_ist_ok(tmp_path, name):
    (tmp_path / "a.env").write_text(f"x://{name}:{name}@localhost/db\n")
    assert scan_tree(tmp_path, frozenset()) == []


def test_url_user_gleich_pass_ohne_standardnamen_wird_gemeldet(tmp_path):
    wert = _alnum(12)
    (tmp_path / "a.env").write_text(f"x://{wert}:{wert}@db.example.test/db\n")
    assert [x.rule for x in scan_tree(tmp_path, frozenset())] == ["url_credentials"]

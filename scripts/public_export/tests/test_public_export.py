"""Tests fuer das Snapshot-Export-Gate. Fake-Werte entstehen zur Laufzeit."""
from __future__ import annotations

import base64
import json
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
    allow.write_text("a.md # ganze Datei\n")
    assert main(["--check-only", "--source-dir", str(tmp_path), "--allow", str(allow)]) == 0


def test_sauberer_baum_exit_0(tmp_path):
    (tmp_path / "ok.py").write_text("x = 1\n")
    assert main(["--check-only", "--source-dir", str(tmp_path)]) == 0

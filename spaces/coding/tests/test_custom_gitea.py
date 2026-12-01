"""Tests fuer custom_gitea: Repository, Marke und Hochladen - alles Aeussere ist nachgemacht."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from spaces.coding import custom_gitea

TOKEN = "geheim-123"


def _einstellen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_GITEA_URL", "http://beispiel.invalid:3002")
    monkeypatch.setenv("CODING_GITEA_ORG", "custom-spaces")
    monkeypatch.setenv("CODING_GITEA_TOKEN", TOKEN)


def _ok(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)


def _projekt(tmp_path: Path) -> Path:
    ziel = tmp_path / "projekt"
    (ziel / "src").mkdir(parents=True)
    (ziel / "public").mkdir()
    (ziel / "src" / "server.js").write_text("// server\n", encoding="utf-8")
    (ziel / "public" / "index.html").write_text("<p>hallo</p>\n", encoding="utf-8")
    (ziel / "package.json").write_text("{}\n", encoding="utf-8")
    (ziel / "space.vertrag.json").write_text("{}\n", encoding="utf-8")
    return ziel


def test_token_steht_nie_in_einer_befehlszeile(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[Tuple[List[str], Dict[str, str]]] = []
    def ausfuehren(argv, **k):
        aufrufe.append((argv, k.get("env") or {}))
        return _ok(stdout="abc1234\n")
    custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-beispiel-0001", ausfuehren=ausfuehren)
    assert aufrufe and all("geheim-123" not in " ".join(argv) for argv, _ in aufrufe)
    push = [u for argv, u in aufrufe if "push" in argv][0]
    assert push["GIT_CONFIG_VALUE_0"] == "Authorization: token geheim-123" and push["GIT_TERMINAL_PROMPT"] == "0"
    assert any(argv[-2:] == ["main", "--tags"] for argv, _ in aufrufe)


def test_repo_wird_privat_angelegt_wenn_es_fehlt(monkeypatch) -> None:
    _einstellen(monkeypatch)
    gesehen: List[Any] = []
    def abrufen(methode, pfad, daten=None):
        gesehen.append((methode, pfad, daten))
        return (404, {}) if methode == "GET" else (201, {})
    custom_gitea.repo_sichern("notizen", "Notizen", abrufen=abrufen)
    assert gesehen[1][0] == "POST" and gesehen[1][1] == "/api/v1/orgs/custom-spaces/repos"
    assert gesehen[1][2]["private"] is True and gesehen[1][2]["name"] == "notizen"


def test_vorhandenes_repo_wird_nicht_angelegt_und_fremder_status_ist_ein_fehler(monkeypatch) -> None:
    _einstellen(monkeypatch)
    gesehen: List[Any] = []
    def vorhanden(methode, pfad, daten=None):
        gesehen.append(methode)
        return 200, {}
    custom_gitea.repo_sichern("notizen", "Notizen", abrufen=vorhanden)
    assert gesehen == ["GET"]
    with pytest.raises(custom_gitea.GiteaFehler, match="500"):
        custom_gitea.repo_sichern("notizen", "Notizen", abrufen=lambda m, p, d=None: (500, {}))
    with pytest.raises(custom_gitea.GiteaFehler, match="403"):
        custom_gitea.repo_sichern("notizen", "Notizen",
                                  abrufen=lambda m, p, d=None: (404, {}) if m == "GET" else (403, {}))


def test_naechste_marke_zaehlt_die_vorhandenen(monkeypatch) -> None:
    _einstellen(monkeypatch)
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, [])) == "v1"
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, [{"name": "v1"}, {"name": "v2"}])) == "v3"


def test_dateien_laesst_abhaengigkeiten_und_daten_aus(tmp_path) -> None:
    ziel = _projekt(tmp_path)
    for ordner in ("node_modules/x", ".git", "data"):
        (ziel / ordner).mkdir(parents=True); (ziel / ordner / "datei").write_text("x", encoding="utf-8")
    namen = sorted(p.relative_to(ziel).as_posix() for p in custom_gitea.dateien(ziel))
    assert namen == ["package.json", "public/index.html", "space.vertrag.json", "src/server.js"]


def test_dateien_hat_eine_obergrenze(tmp_path, monkeypatch) -> None:
    ziel = _projekt(tmp_path)
    monkeypatch.setattr(custom_gitea, "MAX_DATEIEN", 3)
    with pytest.raises(custom_gitea.GiteaFehler, match="Dateien"):
        custom_gitea.dateien(ziel)


def test_fehler_nennt_den_namen_nie_den_wert(monkeypatch) -> None:
    monkeypatch.setenv("CODING_GITEA_URL", "http://beispiel.invalid:3002"); monkeypatch.setenv("CODING_GITEA_ORG", "custom-spaces")
    monkeypatch.delenv("CODING_GITEA_TOKEN", raising=False)
    with pytest.raises(custom_gitea.GiteaFehler, match="CODING_GITEA_TOKEN"):
        custom_gitea.einstellung()


def test_git_fehler_wird_ein_satz_ohne_token(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    def ausfuehren(argv, **k):
        return _ok(code=128 if "push" in argv else 0, stderr="fatal: Authentication failed for geheim-123")
    with pytest.raises(custom_gitea.GiteaFehler) as fehler:
        custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-beispiel-0001", ausfuehren=ausfuehren)
    assert "geheim-123" not in str(fehler.value) and "push" in str(fehler.value)


def test_ungueltige_kennung_oder_marke_laeuft_nie_los(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[Any] = []
    def ausfuehren(argv, **k):
        aufrufe.append(argv)
        return _ok()
    projekt = _projekt(tmp_path)
    for kennung, marke in (("../x", "v1"), ("Notizen", "v1"), ("notizen", "1"), ("notizen", "v1; rm")):
        with pytest.raises(custom_gitea.GiteaFehler):
            custom_gitea.hochladen(projekt, kennung, marke, "c-1", ausfuehren=ausfuehren)
    with pytest.raises(custom_gitea.GiteaFehler):
        custom_gitea.repo_sichern("../x", "t", abrufen=lambda *a, **k: (200, {}))
    assert aufrufe == []


def test_commit_traegt_nachricht_und_allow_empty_und_rueckgabe_ist_die_kennung(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[List[str]] = []
    def ausfuehren(argv, **k):
        aufrufe.append(argv)
        return _ok(stdout="abc1234\n")
    kennung = custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v2", "c-beispiel-0001", ausfuehren=ausfuehren)
    assert kennung == "abc1234"
    commit = [a for a in aufrufe if "commit" in a][0]
    assert "--allow-empty" in commit and "Stand v2 aus Auftrag c-beispiel-0001" in commit
    assert any(a[-2:] == ["tag", "v2"] for a in aufrufe)
    klon = [a for a in aufrufe if "clone" in a][0]
    assert klon[-2].endswith("http://beispiel.invalid:3002/custom-spaces/notizen.git")


def test_leeres_repo_faellt_auf_init_zurueck_und_der_ordner_verschwindet(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[List[str]] = []
    ordner: List[Path] = []
    def ausfuehren(argv, **k):
        aufrufe.append(argv)
        ordner.append(Path(k["cwd"]) if k.get("cwd") else Path(argv[-1]))
        return _ok(code=128 if "clone" in argv else 0, stdout="abc1234\n", stderr="fatal: Remote branch main not found")
    custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-1", ausfuehren=ausfuehren)
    assert any("init" in a for a in aufrufe) and any("remote" in a and "add" in a for a in aufrufe)
    assert not any(p.exists() for p in ordner)

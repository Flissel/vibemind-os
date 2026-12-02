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


def test_naechste_marke_ist_die_hoechste_plus_eins(monkeypatch) -> None:
    _einstellen(monkeypatch)
    marken = [{"name": "v1"}, {"name": "v3"}]
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, marken)) == "v4"
    fremd = [{"name": "v2"}, {"name": "latest"}, {"name": "v12345"}, {"name": "v9\n"}, {"name": "V7"}, {}, "v8"]
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, fremd)) == "v3"


def test_kennung_und_marke_mit_zeilenumbruch_werden_abgelehnt(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[Any] = []
    projekt = _projekt(tmp_path)
    for kennung, marke in (("notizen\n", "v1"), ("notizen", "v1\n")):
        with pytest.raises(custom_gitea.GiteaFehler):
            custom_gitea.hochladen(projekt, kennung, marke, "c-1", ausfuehren=lambda a, **k: aufrufe.append(a) or _ok())
    for aufruf in (lambda: custom_gitea.repo_sichern("notizen\n", "t", abrufen=lambda *a, **k: aufrufe.append(a) or (200, {})),
                   lambda: custom_gitea.naechste_marke("notizen\n", abrufen=lambda *a, **k: aufrufe.append(a) or (200, []))):
        with pytest.raises(custom_gitea.GiteaFehler):
            aufruf()
    assert aufrufe == []


def test_muster_kommen_aus_space_form() -> None:
    from spaces.coding import space_form
    assert custom_gitea.KENNUNG_STRENG is space_form.KENNUNG_STRENG
    assert custom_gitea.MARKE_STRENG is space_form.MARKE_STRENG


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


def test_ausschluesse_data_und_coverage_nur_oben(tmp_path) -> None:
    ziel = _projekt(tmp_path)
    for rel in ("src/data/x.json", "public/coverage/y.css", "data/z.json", "coverage/a.html",
                "src/node_modules/m/i.js", "src/__pycache__/p.pyc", "lib/.venv/v", "lib/.git/g"):
        (ziel / rel).parent.mkdir(parents=True, exist_ok=True)
        (ziel / rel).write_text("x", encoding="utf-8")
    namen = {p.relative_to(ziel).as_posix() for p in custom_gitea.dateien(ziel)}
    assert "src/data/x.json" in namen and "public/coverage/y.css" in namen
    assert not any(n.startswith(("data/", "coverage/")) for n in namen)
    assert not any(("node_modules" in n or "__pycache__" in n or ".venv" in n or ".git" in n) for n in namen)


def test_marken_paging_geht_bis_zur_leeren_seite_und_hat_einen_deckel(monkeypatch) -> None:
    _einstellen(monkeypatch)
    seiten = {1: [{"name": f"v{i}"} for i in range(50)], 2: [{"name": "a"}, {"name": "b"}, {"name": "c"}]}
    def abrufen(methode, pfad, daten=None):
        seite = int(pfad.split("page=")[1].split("&")[0])
        return 200, seiten.get(seite, [])
    assert custom_gitea.naechste_marke("notizen", abrufen=abrufen) == "v50"   # hoechste v49 plus eins
    with pytest.raises(custom_gitea.GiteaFehler):
        custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, [{"name": "x"}] * 50))


def test_klon_entscheidung_leer_oder_fehlt() -> None:
    f = custom_gitea._klon_leer_oder_fehlt
    assert f(128, "fatal: Remote branch main not found in upstream origin")
    assert f(128, "fatal: repository 'http://x/o/r.git/' not found")
    assert f(128, "fatal: unable to access: The requested URL returned error: 404")
    assert f(128, "fatal: 'x' does not appear to be a git repository")
    assert not f(128, "fatal: Authentication failed")
    assert not f(128, "fatal: unable to access: Could not resolve host")


def test_anderer_klon_fehler_wird_sichtbar_und_ohne_token(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[List[str]] = []
    def ausfuehren(argv, **k):
        aufrufe.append(argv)
        return _ok(code=128 if "clone" in argv else 0, stderr="fatal: Authentication failed geheim-123")
    with pytest.raises(custom_gitea.GiteaFehler) as fehler:
        custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-1", ausfuehren=ausfuehren)
    assert "clone" in str(fehler.value) and "geheim-123" not in str(fehler.value)
    assert not any("init" in a for a in aufrufe)


def test_aufraeumfehler_verdeckt_den_urspruenglichen_fehler_nicht(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    def ausfuehren(argv, **k):
        return _ok(code=128 if "push" in argv else 0, stderr="fatal: abgelehnt")
    def kaputt(*a, **k):
        raise OSError("gesperrt")
    monkeypatch.setattr(custom_gitea.shutil, "rmtree", kaputt)
    with pytest.raises(custom_gitea.GiteaFehler, match="push"):
        custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-1", ausfuehren=ausfuehren)


def test_credential_helper_ist_aus_und_url_mit_benutzerteil_wird_abgelehnt(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    aufrufe: List[List[str]] = []
    def ausfuehren(argv, **k):
        aufrufe.append(argv)
        return _ok(stdout="abc1234\n")
    custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-1", ausfuehren=ausfuehren)
    assert aufrufe and all("credential.helper=" in a for a in aufrufe)
    monkeypatch.setenv("CODING_GITEA_URL", "http://benutzer:pw-xyz@beispiel.invalid:3002")
    with pytest.raises(custom_gitea.GiteaFehler, match="CODING_GITEA_URL") as fehler:
        custom_gitea.einstellung()
    assert "pw-xyz" not in str(fehler.value)


def test_dateien_bricht_ueber_der_groessengrenze_ab(tmp_path, monkeypatch) -> None:
    ziel = _projekt(tmp_path)
    (ziel / "gross.bin").write_bytes(b"x" * 100)
    monkeypatch.setattr(custom_gitea, "MAX_BYTES", 50)
    with pytest.raises(custom_gitea.GiteaFehler, match="größer"):
        custom_gitea.dateien(ziel)
    monkeypatch.setattr(custom_gitea, "MAX_BYTES", 10_000)
    assert len(custom_gitea.dateien(ziel)) == 5


def test_api_folgt_keiner_weiterleitung_und_schickt_das_token_nirgends_hin(monkeypatch) -> None:
    import io
    import urllib.request
    import urllib.response

    _einstellen(monkeypatch)
    angefragt: List[str] = []

    class Falsch(urllib.request.BaseHandler):
        def http_open(self, anfrage):
            angefragt.append(anfrage.full_url)
            kopf = __import__("email.message").message.Message()
            kopf["Location"] = "http://anderswo.invalid/"
            antwort = urllib.response.addinfourl(io.BytesIO(b""), kopf, anfrage.full_url, 302)
            antwort.msg = "Found"
            return antwort

    opener = urllib.request.OpenerDirector()
    for handler in (custom_gitea._OhneWeiterleitung(), urllib.request.HTTPErrorProcessor(),
                    urllib.request.HTTPDefaultErrorHandler(), Falsch()):
        opener.add_handler(handler)
    monkeypatch.setattr(custom_gitea, "_OEFFNER", opener)
    status, daten = custom_gitea._api("GET", "/api/v1/version")
    assert status == 302 and daten == {}
    assert angefragt == ["http://beispiel.invalid:3002/api/v1/version"]


def test_api_http_fehler_und_keine_verbindung(monkeypatch) -> None:
    import urllib.error
    _einstellen(monkeypatch)

    class Oeffner:
        def __init__(self, fehler: Exception) -> None:
            self.fehler = fehler

        def open(self, *a: Any, **k: Any) -> Any:
            raise self.fehler

    monkeypatch.setattr(custom_gitea, "_OEFFNER", Oeffner(urllib.error.HTTPError("u", 404, "x", {}, None)))
    assert custom_gitea._api("GET", "/x") == (404, {})
    monkeypatch.setattr(custom_gitea, "_OEFFNER", Oeffner(OSError("Verbindung " + TOKEN)))
    with pytest.raises(custom_gitea.GiteaFehler, match="nicht erreichbar") as fehler:
        custom_gitea._api("GET", "/x")
    assert TOKEN not in str(fehler.value)


def test_kaputte_adresse_ist_ein_gitea_fehler(monkeypatch) -> None:
    _einstellen(monkeypatch)
    monkeypatch.setenv("CODING_GITEA_URL", "http://[::1/")
    with pytest.raises(custom_gitea.GiteaFehler, match="CODING_GITEA_URL"):
        custom_gitea.einstellung()


def test_klon_fehler_mit_blossem_not_found_gilt_nicht_als_leer() -> None:
    f = custom_gitea._klon_leer_oder_fehlt
    assert not f(128, "fatal: cannot run ssh: No such file or directory; git-remote-https not found")
    assert not f(128, "error: pathspec 'x' not found")
    assert f(128, "warning: You appear to have cloned an empty repository.")


def test_loeschen_raeumt_auch_schreibgeschuetztes(tmp_path) -> None:
    import os
    import stat
    ordner = tmp_path / "x"
    (ordner / "unter").mkdir(parents=True)
    datei = ordner / "unter" / "objekt"
    datei.write_text("a", encoding="utf-8")
    os.chmod(datei, stat.S_IREAD)
    custom_gitea._loeschen(ordner)
    assert not ordner.exists()

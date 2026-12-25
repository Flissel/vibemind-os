"""Probe fuer den Container-Test am PC (deploy/headless/vorbilder/probe/container_probe.py).

Die Probe laeuft hier gegen den echten Dienst ohne YouTube-Schluessel, so wie im Container; statt HTTP ueber einen Port
geht sie ueber den Testclient von Starlette. Geschrieben wird nur unter ``tmp_path``.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import re
import sys
from pathlib import Path

import anyio
import pytest
import yaml
from starlette.testclient import TestClient

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
PROBE_DATEI = ORDNER / "probe" / "container_probe.py"
sys.path.insert(0, str(ORDNER))


def _laden(name: str, datei: Path):
    spec = importlib.util.spec_from_file_location(name, datei)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul
    spec.loader.exec_module(modul)
    return modul


server = _laden("vorbilder_server_fuer_probe", ORDNER / "server.py")
probe = _laden("vorbilder_container_probe", PROBE_DATEI)

import vorbilder_ablage  # noqa: E402

ZUGANG = "wegwerf-zugang-0123456789abcdef"
SCHADEN = "Achtung: Die Datenablage ist beschädigt. Die Suche steht, bis jemand sie wiederherstellt."


class Container:
    """Ordner und Umgebung wie im Container-Test der README, mit leerer YouTube-Schluesseldatei."""

    def __init__(self, wurzel: Path) -> None:
        self.firmen, self.seiten, self.ablage = (wurzel / n for n in ("firmen", "seiten", "ablage"))
        for ordner in (self.firmen, self.seiten, self.ablage):
            ordner.mkdir()
        (wurzel / "vorbilder-zugang").write_text(ZUGANG, "utf-8")
        (wurzel / "youtube-schluessel").write_bytes(b"")
        self.umgebung = {"VORBILDER_PORT": "8161", "FIRMEN_ORDNER": str(self.firmen),
                         "SEITEN_ORDNER": str(self.seiten), "ABLAGE_ORDNER": str(self.ablage),
                         "VORBILDER_ZUGANG_DATEI": str(wurzel / "vorbilder-zugang"),
                         "YOUTUBE_SCHLUESSEL_DATEI": str(wurzel / "youtube-schluessel"),
                         "VORBILDER_MARKEN": "probe=Probe"}
        self.client = TestClient(server.bauen(self.umgebung).app, base_url="http://127.0.0.1:8161")

    def senden(self, methode: str, pfad: str, koepfe: dict, koerper: bytes | None) -> tuple[int, bytes]:
        r = self.client.request(methode, pfad, headers=koepfe, content=koerper)
        return r.status_code, r.content

    def probe(self, schritt: str, **anders: str) -> int:
        return probe.main([schritt], {**self.umgebung, **anders}, self.senden)


@pytest.fixture
def ct(tmp_path: Path, capsys: pytest.CaptureFixture):
    c = Container(tmp_path)
    with c.client:                                   # der Sitzungsverwalter des Dienstes laeuft nur einmal je Aufbau
        yield c
    assert ZUGANG not in capsys.readouterr().out


def test_ganzer_ablauf_wie_in_der_readme(ct, monkeypatch, capsys):
    assert ct.probe("grund") == 0
    assert "ABWEICHUNG" not in capsys.readouterr().out
    (ct.ablage / "zustand.json").write_bytes(b"[" * 200_000)
    assert ct.probe("verschachtelt") == 0
    assert "ABWEICHUNG" not in capsys.readouterr().out
    # Neuer Container mit nur lesender Ablage: das Umbenennen scheitert, hier nachgestellt.
    (ct.seiten / "probe.md").unlink()
    (ct.ablage / "zustand.json").write_text("kaputt", "utf-8")
    original = os.replace

    def replace(quelle, ziel):
        if ".beschaedigt-" in str(ziel):
            raise OSError(30, "Read-only file system")
        original(quelle, ziel)
    monkeypatch.setattr(os, "replace", replace)
    assert ct.probe("nicht-beiseite") == 0
    ausgabe = capsys.readouterr().out
    assert "ABWEICHUNG" not in ausgabe and "alles wie erwartet" in ausgabe
    assert SCHADEN in (ct.seiten / "probe.md").read_text("utf-8")


def test_meldet_abweichungen(ct, tmp_path, capsys):
    assert ct.probe("verschachtelt") == 1            # die Ablage ist heil
    assert "ABWEICHUNG" in capsys.readouterr().out
    falsch = tmp_path / "falscher-zugang"
    falsch.write_text("anderer-wert", "utf-8")
    assert ct.probe("grund", VORBILDER_ZUGANG_DATEI=str(falsch)) == 1
    ausgabe = capsys.readouterr().out
    assert "ABWEICHUNG" in ausgabe and "anderer-wert" not in ausgabe


def test_falscher_aufruf_und_fehlende_umgebung(ct, capsys):
    assert probe.main([], ct.umgebung) == 2 and probe.main(["alles"], ct.umgebung) == 2
    assert ct.probe("grund", VORBILDER_MARKEN="") == 1
    assert ct.probe("grund", VORBILDER_ZUGANG_DATEI=str(ct.ablage / "fehlt")) == 1


def test_nur_ascii_und_standardbibliothek(ct):
    """PowerShell reicht die Datei per Standardeingabe weiter; im Container gibt es fuer sie nur die
    Standardbibliothek. Ihre festen Saetze sind die des Dienstes."""
    roh = PROBE_DATEI.read_bytes()
    roh.decode("ascii")
    baum = ast.parse(roh)
    module = {n.name.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.Import) for n in k.names}
    module |= {k.module.split(".")[0] for k in ast.walk(baum) if isinstance(k, ast.ImportFrom) and k.module}
    assert module <= set(sys.stdlib_module_names) | {"__future__"}, module
    werkzeuge = [t.name for t in anyio.run(server.bauen(ct.umgebung).mcp.list_tools)]
    assert probe.WERKZEUGE == werkzeuge and probe.SCHADEN == SCHADEN
    assert (probe.NICHT_EINGERICHTET, probe.BESCHAEDIGT, probe.NICHT_BEISEITE) == (
        server.SATZ_NICHT_EINGERICHTET, vorbilder_ablage.SATZ_BESCHAEDIGT, vorbilder_ablage.SATZ_NICHT_BEISEITE)


def test_kommt_nicht_ins_abbild():
    """Das Abbild bekommt nur die fuenf Module; die Probe kommt per Standardeingabe in den Container."""
    assert "container_probe" not in (ORDNER / "Dockerfile").read_text("utf-8")


def test_readme_container_test_wie_compose():
    """Der Container-Test der README startet mit den Grenzen des Compose-Eintrags, ohne Port und ohne Netz."""
    readme = (ORDNER.parent / "README.md").read_text(encoding="utf-8")
    teil = readme.split("### Container-Test am PC", 1)[1].split("\n### ", 1)[0]
    dienst = yaml.safe_load((ORDNER.parent / "compose.yml").read_text(encoding="utf-8"))["services"]["rowboat-vorbilder"]
    assert dienst["read_only"] is True and dienst["cap_drop"] == ["ALL"] and dienst["tmpfs"] == ["/tmp"]
    for teilstueck in (f"--user {dienst['user']}", "--read-only", "--tmpfs /tmp", "--cap-drop ALL",
                       f"--security-opt {dienst['security_opt'][0]}", f"--memory {dienst['mem_limit']}",
                       f"--cpus {dienst['cpus']}", f"--pids-limit {dienst['pids_limit']}", "--network none",
                       *(f"-e {k}={v}" for k, v in dienst["environment"].items())):
        assert teilstueck in teil, teilstueck
    assert not re.search(r"\s(-p|--publish|-P|--publish-all)\s", teil)
    for einhaengung in dienst["volumes"]:
        ziel = einhaengung["target"]
        assert f"target={ziel}{',readonly' if einhaengung.get('read_only') else ''}" in teil.replace(
            "target=/ablage$ablage", "target=/ablage"), ziel
    assert "probe/container_probe.py" in teil and "python3 - grund" in teil
    for schritt in ("verschachtelt", "nicht-beiseite", "speicher"):
        assert f"python3 - {schritt}" in teil
    assert "docker rm -f vorbilder-probe" in teil and "Remove-Item -Recurse -Force $p" in teil


@pytest.mark.skipif(not Path("/proc/meminfo").exists(), reason="nur unter Linux")
def test_speicher(capsys):
    assert probe.main(["speicher"], {}) == 0
    assert "MB frei" in capsys.readouterr().out

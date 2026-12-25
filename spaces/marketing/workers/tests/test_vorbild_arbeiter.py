"""Arbeiter der Vorbild-Uebernahme: Takt, Gesundheit, Meldungen; ohne echten Ablauf."""
from __future__ import annotations

import json
import threading
import urllib.request
from datetime import datetime
from http.server import HTTPServer
from pathlib import Path

import pytest

from spaces.marketing.workers import vorbild_arbeiter
from spaces.video.regie.uebernahme import ablauf


def test_fester_port_und_takt() -> None:
    assert vorbild_arbeiter.PORT == 8166
    assert vorbild_arbeiter.TAKT_S == 300


def test_schalter_aus_tut_nichts_ausser_aufraeumen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pruefung der Vorbild-Uebernahme, Fund 3: die 28-Tage-Frist laeuft auch bei Schalter aus; kein Durchgang."""
    monkeypatch.delenv(ablauf.SCHALTER, raising=False)
    einstellungen = ablauf.Einstellungen(wissen=tmp_path, ablage=tmp_path, tuer="http://127.0.0.1:8160",
                                         laura_python=None)
    monkeypatch.setattr(vorbild_arbeiter, "einstellungen_aus_umgebung", lambda: einstellungen)
    aufrufe: list[str] = []
    monkeypatch.setattr(vorbild_arbeiter, "aufraeumen", lambda e, jetzt: aufrufe.append("aufraeumen") or 0)

    def nie(*_: object, **__: object) -> str:
        pytest.fail("bei ausgeschaltetem Schalter kein Durchgang")

    monkeypatch.setattr(vorbild_arbeiter, "durchgang", nie)
    monkeypatch.setattr(vorbild_arbeiter, "_AUFGERAEUMT", {"tag": None})
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 0)) == "aus"
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 5)) == "aus"
    assert aufrufe == ["aufraeumen"]


def test_ohne_ablage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ablauf.SCHALTER, "an")
    monkeypatch.setattr(vorbild_arbeiter, "einstellungen_aus_umgebung", lambda: None)
    assert "VIDEO_SKILL_ABLAGE" in vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 0))


def test_takt_raeumt_einmal_am_tag_und_laeuft_durch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ablauf.SCHALTER, "an")
    einstellungen = ablauf.Einstellungen(wissen=tmp_path, ablage=tmp_path, tuer="http://127.0.0.1:8160",
                                         laura_python=None)
    monkeypatch.setattr(vorbild_arbeiter, "einstellungen_aus_umgebung", lambda: einstellungen)
    aufrufe: list[str] = []
    monkeypatch.setattr(vorbild_arbeiter, "aufraeumen", lambda e, jetzt: aufrufe.append("aufraeumen") or 0)
    monkeypatch.setattr(vorbild_arbeiter, "durchgang", lambda e, w: aufrufe.append("durchgang") or "nichts zu tun")
    monkeypatch.setattr(vorbild_arbeiter, "_AUFGERAEUMT", {"tag": None})
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 0)) == "nichts zu tun"
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 5)) == "nichts zu tun"
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 26, 9, 0)) == "nichts zu tun"
    assert aufrufe == ["aufraeumen", "durchgang", "durchgang", "aufraeumen", "durchgang"]


def test_fehler_toetet_die_schleife_nicht(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ablauf.SCHALTER, "an")
    einstellungen = ablauf.Einstellungen(wissen=tmp_path, ablage=tmp_path, tuer="http://127.0.0.1:8160",
                                         laura_python=None)
    monkeypatch.setattr(vorbild_arbeiter, "einstellungen_aus_umgebung", lambda: einstellungen)
    monkeypatch.setattr(vorbild_arbeiter, "aufraeumen", lambda e, jetzt: 0)

    def kaputt(e: object, w: object) -> str:
        raise ValueError("geheimer fremder Text")

    monkeypatch.setattr(vorbild_arbeiter, "durchgang", kaputt)
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 0)) == "fehler: ValueError"


def test_telegram_feste_argumentliste(monkeypatch: pytest.MonkeyPatch) -> None:
    gesehen: list[list[str]] = []

    class Ergebnis:
        returncode = 0
        stdout = stderr = ""

    def run(argv: list[str], **kw: object) -> Ergebnis:
        gesehen.append(argv)
        assert "shell" not in kw
        return Ergebnis()

    monkeypatch.setattr(vorbild_arbeiter.subprocess, "run", run)
    vorbild_arbeiter.telegram("Vorbild muster Nummer 2: fertig.")
    (argv,) = gesehen
    assert argv[1].endswith("notify_telegram.py") and argv[2] == "Vorbild muster Nummer 2: fertig."


def test_telegram_fehler_bleibt_im_log(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(*_: object, **__: object) -> None:
        raise OSError("weg")

    monkeypatch.setattr(vorbild_arbeiter.subprocess, "run", run)
    vorbild_arbeiter.telegram("x")


def test_gesundheit_als_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(vorbild_arbeiter.STAND, "letztes_ergebnis", "aus")
    server = HTTPServer(("127.0.0.1", 0), vorbild_arbeiter._Gesundheit)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{server.server_address[1]}/health", timeout=5) as antwort:
            daten = json.loads(antwort.read())
    finally:
        server.shutdown()
        server.server_close()
    assert daten["letztes_ergebnis"] == "aus" and daten["dienst"] == "vorbild-uebernahme"


# --- Befehl der Tuer fuer die Messung (Probe 25.12.2026) ---------------------------------------------


def test_befehl_der_tuer_aus_dem_code_der_tuer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import sys

    monkeypatch.setenv("CLAUDE_CODE_CLI", str(tmp_path / "claude.exe"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "nicht-weitergeben")
    monkeypatch.setenv("CAPTAIN_ARTIFACT_ROOT", str(tmp_path / "captain"))     # die Tuer muss beide uebergehen
    extra = tmp_path / "extra-mcp.json"
    extra.write_text(json.dumps({"mcpServers": {"fremd": {"command": "x"}}, "allowedTools": ["mcp__fremd__a"]}),
                     encoding="utf-8")
    monkeypatch.setenv("SHIM_EXTRA_MCP_CONFIG", str(extra))
    bilder = tmp_path / "bilder"
    bilder.mkdir()
    suchpfad, module = list(sys.path), set(sys.modules)
    befehl = vorbild_arbeiter.tuer_befehl("System der Uebernahme.", str(bilder))
    try:
        argv = befehl.argv
        assert argv[0] == str(tmp_path / "claude.exe")
        assert "--strict-mcp-config" in argv
        assert json.loads(argv[argv.index("--mcp-config") + 1]) == {"mcpServers": {}}
        assert argv[argv.index("--tools") + 1] == "Read"
        assert argv[argv.index("--add-dir") + 1] == str(bilder)
        assert argv[argv.index("--setting-sources") + 1] == ""
        assert not any("mcp__" in teil for teil in argv)
        assert befehl.umgebung["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
        assert "ANTHROPIC_API_KEY" not in befehl.umgebung
        (systemdatei,) = befehl.aufraeumen
        assert Path(systemdatei).read_text(encoding="utf-8").startswith("System der Uebernahme.")
    finally:
        for pfad in befehl.aufraeumen:
            Path(pfad).unlink(missing_ok=True)
    assert sys.path == suchpfad, "der Suchpfad des Prozesses darf sich nicht aendern"
    neu = set(sys.modules) - module
    assert "vorbild_arbeiter_tuer" not in sys.modules and not any("shim" in name for name in neu), neu


def test_takt_und_neustart_reichen_den_befehl_der_tuer_hinein(monkeypatch: pytest.MonkeyPatch,
                                                              tmp_path: Path) -> None:
    monkeypatch.setenv(ablauf.SCHALTER, "an")
    einstellungen = ablauf.Einstellungen(wissen=tmp_path, ablage=tmp_path, tuer="http://127.0.0.1:8160",
                                         laura_python=None)
    monkeypatch.setattr(vorbild_arbeiter, "einstellungen_aus_umgebung", lambda: einstellungen)
    monkeypatch.setattr(vorbild_arbeiter, "aufraeumen", lambda e, jetzt: 0)
    monkeypatch.setattr(vorbild_arbeiter, "_AUFGERAEUMT", {"tag": None})
    gesehen: list[object] = []

    def werkzeuge(melden: object, **benannt: object) -> str:
        gesehen.append(benannt.get("tuer_befehl"))
        return "werkzeuge"

    monkeypatch.setattr(vorbild_arbeiter, "werkzeuge_aus_umgebung", werkzeuge)
    monkeypatch.setattr(vorbild_arbeiter, "durchgang", lambda e, w: "nichts zu tun")
    assert vorbild_arbeiter.ein_takt(datetime(2026, 12, 25, 9, 0)) == "nichts zu tun"
    assert gesehen == [vorbild_arbeiter.tuer_befehl]

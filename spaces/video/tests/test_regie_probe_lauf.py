"""Probe-Programm der Regie-Probe: drei unabhaengige Belege vergleichen.

Alles laeuft mit Attrappen fuer ``starten`` (Hermes), ``senden`` (Zugang), ``abrufen`` (Vorabpruefung) und einem
Budget-Skript im Testordner. Kein Hermes, kein Modell, kein Netz. Nur der Haenge-Test startet einen echten
Python-Kindprozess, der schlaeft und vom Programm samt Baum beendet wird.
"""
from __future__ import annotations

import http.client
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from spaces.video.regie.probe import lauf
from spaces.video.regie.probe.werkzeug_server import KENNUNG_VAR, PROTOKOLL_VAR

ZUGANG = "http://127.0.0.1:8156/v1"
ZUGANG_CLI = "http://127.0.0.1:8157/v1"
AGENT = "video-regie-probe"


@pytest.fixture(autouse=True)
def _temp_im_testordner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``main`` legt seinen Arbeitsordner im System-Temp an; im Test liegt der im Testordner."""
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))


# -- Attrappen ---------------------------------------------------------------------------------------------------


class FalscherProzess:
    """Steht fuer einen beendeten Hermes-Lauf: schreibt seine Ausgabe sofort in die uebergebene Datei."""

    def __init__(self, ausgabe: str, code: int = 0, **kwargs: Any) -> None:
        kwargs["stdout"].write(ausgabe.encode("utf-8"))
        kwargs["stdout"].flush()
        self.pid = -1
        self.returncode = code

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode

    def poll(self) -> int:
        return self.returncode


MCP_GRUEN = "Testing 'probe'...\n  Connected\n  Tools discovered: 1\n    probe_echo  Harmless probe\n"
MCP_FEHLT = "  Connection failed: MCP server 'probe' requires the 'mcp' Python SDK, but it is not installed.\n"


class Aufzeichner:
    """Merkt sich jeden Start und antwortet mit einer Funktion der Argumente.

    ``hermes mcp test probe`` landet getrennt in ``mcp_aufrufe`` und antwortet mit ``mcp`` (Standard: gruen).
    """

    def __init__(self, antwort: Any = None, *, mcp: str = MCP_GRUEN, mcp_code: int = 0) -> None:
        self.aufrufe: list[tuple[list[str], dict[str, Any]]] = []
        self.mcp_aufrufe: list[tuple[list[str], dict[str, Any]]] = []
        self.antwort = antwort or (lambda args, kwargs: "")
        self.mcp, self.mcp_code = mcp, mcp_code

    def __call__(self, args: list[str], **kwargs: Any) -> FalscherProzess:
        if args[1:4] == ["mcp", "test", "probe"]:
            self.mcp_aufrufe.append((list(args), kwargs))
            return FalscherProzess(self.mcp, self.mcp_code, **kwargs)
        self.aufrufe.append((list(args), kwargs))
        return FalscherProzess(self.antwort(args, kwargs), **kwargs)


def _png_farbe(pfad: Path) -> tuple[int, int, int]:
    daten = pfad.read_bytes()
    ihdr = daten.index(b"IDAT")
    laenge = struct.unpack(">I", daten[ihdr - 4:ihdr])[0]
    roh = zlib.decompress(daten[ihdr + 4:ihdr + 4 + laenge])
    return roh[1], roh[2], roh[3]


def _budget_skript(ordner: Path, heute: int = 0) -> Path:
    """Budget-Skript mit ``tagesstand()`` wie ``claude_budget``; der Stand liegt in ``stand.json`` daneben."""
    (ordner / "stand.json").write_text(json.dumps({"heute": heute}), encoding="utf-8")
    skript = ordner / "budget_attrappe.py"
    skript.write_text(
        "import json\nfrom pathlib import Path\n\n"
        "def tagesstand():\n"
        "    heute = json.loads((Path(__file__).parent / 'stand.json').read_text(encoding='utf-8'))['heute']\n"
        f"    return {{'agenten': [{{'agent': 'anderer', 'heute': 99}}, {{'agent': '{AGENT}', 'heute': heute}}]}}\n",
        encoding="utf-8",
    )
    return skript


def _buchen(ordner: Path) -> None:
    stand = ordner / "stand.json"
    heute = json.loads(stand.read_text(encoding="utf-8"))["heute"]
    stand.write_text(json.dumps({"heute": heute + 1}), encoding="utf-8")


def _heim_werte(kwargs: dict[str, Any]) -> tuple[str, Path]:
    """Kennung und Protokollpfad aus dem Heimordner, den der Prozess per HERMES_HOME bekommt."""
    config = yaml.safe_load((Path(kwargs["env"]["HERMES_HOME"]) / "config.yaml").read_text(encoding="utf-8"))
    env = config["mcp_servers"]["probe"]["env"]
    return env[KENNUNG_VAR], Path(env[PROTOKOLL_VAR])


def _werkzeug_laeuft(protokoll: Path) -> None:
    with protokoll.open("a", encoding="utf-8") as datei:
        datei.write(json.dumps({"zeit": "2026-12-16T00:00:00+00:00", "werkzeug": "probe_echo", "text": "hallo"}) + "\n")


def _argumente(tmp_path: Path, *weitere: str) -> list[str]:
    hermes = tmp_path / "hermes.exe"
    hermes.write_bytes(b"")
    hermes.chmod(0o755)
    return [
        "--zugang", ZUGANG, "--zugang-cli", ZUGANG_CLI, "--agent", AGENT,
        "--bericht", str(tmp_path / "bericht.json"), "--budget-skript", str(_budget_skript(tmp_path)),
        "--hermes", str(hermes), "--python", "py.exe", "--mcp-datei", str(tmp_path / "mcp" / "mcp.json"),
        *weitere,
    ]


def _bericht(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "bericht.json").read_text(encoding="utf-8"))


def _antwortet_200(url: str, zeitlimit_s: float) -> int:
    return 200


def _kein_senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
    raise AssertionError("fall_cli darf hier nicht senden")


# -- auswerten ---------------------------------------------------------------------------------------------------


def test_auswerten_gruen_nur_mit_allen_drei_belegen() -> None:
    protokoll = [{"zeit": "z", "werkzeug": "probe_echo", "text": "hallo"}]
    ergebnis = lauf.auswerten(kennung="k-abc", ausgabe="Die Kennung ist k-abc.", protokoll=protokoll,
                              vorher=3, nachher=5)
    assert ergebnis == {"werkzeug_gelaufen": True, "kennung_in_antwort": True, "gebucht": 2, "gruen": True}


def test_auswerten_rot_wenn_protokoll_leer_trotz_kennung_im_text() -> None:
    ergebnis = lauf.auswerten(kennung="k-abc", ausgabe="k-abc", protokoll=[], vorher=0, nachher=1)
    assert ergebnis["werkzeug_gelaufen"] is False
    assert ergebnis["kennung_in_antwort"] is True
    assert ergebnis["gruen"] is False


def test_auswerten_rot_wenn_nichts_gebucht() -> None:
    protokoll = [{"zeit": "z", "werkzeug": "probe_echo", "text": "hallo"}]
    ergebnis = lauf.auswerten(kennung="k-abc", ausgabe="k-abc", protokoll=protokoll, vorher=4, nachher=4)
    assert ergebnis["gebucht"] == 0
    assert ergebnis["gruen"] is False


# -- vorab -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("url", ["http://example.org/v1", "http://localhost:8156/v1", "http://127.0.0.2:8156/v1"])
def test_vorab_lehnt_fremden_host_und_localhost_ab(url: str) -> None:
    gefragt: list[str] = []

    def abrufen(adresse: str, zeitlimit_s: float) -> int:
        gefragt.append(adresse)
        return 200

    hindernisse = lauf.vorab(url, "hermes.exe", abrufen=abrufen)
    assert hindernisse and "127.0.0.1" in hindernisse[0]
    assert gefragt == []  # ein fremder Host wird nicht einmal angefragt


def test_vorab_meldet_fehlendes_hermes() -> None:
    gefragt: list[str] = []

    def abrufen(adresse: str, zeitlimit_s: float) -> int:
        gefragt.append(adresse)
        return 200

    assert lauf.vorab(ZUGANG, "hermes.exe", abrufen=abrufen) == []
    assert gefragt == ["http://127.0.0.1:8156/v1/models"]
    hindernisse = lauf.vorab(ZUGANG, None, abrufen=abrufen)
    assert len(hindernisse) == 1 and "hermes" in hindernisse[0]


# -- fall_hermes / fall_bild -------------------------------------------------------------------------------------


def test_fall_hermes_setzt_hermes_home_und_schliesst_stdin(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    starten = Aufzeichner(lambda args, kwargs: "Kennung: k-1\n")
    ergebnis = lauf.fall_hermes(heim, lauf.FRAGE, starten=starten, hermes="hermes.exe")
    (args, kwargs), = starten.aufrufe
    assert args[:2] == ["hermes.exe", "chat"]
    assert args[args.index("-q") + 1] == lauf.FRAGE
    assert "-Q" in args
    assert args[args.index("--max-turns") + 1] == "4"
    assert kwargs["env"]["HERMES_HOME"] == str(heim)
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert Path(kwargs["cwd"]) == heim  # nie in einem Git-Ordner: sonst haengt Hermes einen Coding-Text an
    assert ergebnis["ausgabe"] == "Kennung: k-1\n"
    assert ergebnis["code"] == 0 and ergebnis["haengt"] is False
    assert isinstance(ergebnis["sekunden"], float)


def test_fall_hermes_meldet_haengt_nach_zeitlimit(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    gestartet: list[subprocess.Popen[bytes]] = []

    def starten(args: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        prozess = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)
        gestartet.append(prozess)
        return prozess

    ergebnis = lauf.fall_hermes(heim, lauf.FRAGE, zeitlimit_s=0.2, starten=starten)
    assert ergebnis["haengt"] is True
    assert ergebnis["sekunden"] < 30
    assert gestartet[0].poll() is not None  # Prozess(baum) ist beendet


def test_farbbild_ist_gueltiges_png_in_der_farbe(tmp_path: Path) -> None:
    bild = lauf.farbbild(tmp_path / "bild.png", "blau")
    daten = bild.read_bytes()
    assert daten.startswith(b"\x89PNG\r\n\x1a\n")
    assert daten[12:16] == b"IHDR"
    assert struct.unpack(">II", daten[16:24]) == (64, 64)
    assert _png_farbe(bild) == lauf.FARBEN["blau"] == (30, 60, 220)


def test_fall_bild_haengt_image_und_farbfrage_an(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    bild = lauf.farbbild(tmp_path / "bild.png", "rot")
    starten = Aufzeichner(lambda args, kwargs: "rot")
    ergebnis = lauf.fall_bild(heim, bild, starten=starten, hermes="hermes.exe")
    (args, kwargs), = starten.aufrufe
    assert args[args.index("--image") + 1] == str(bild)
    assert args[args.index("-q") + 1] == (
        "Welche Farbe hat das Bild? Antworte mit genau einem Wort aus: rot, gruen, blau, gelb, schwarz, weiss."
    )
    assert args[args.index("--max-turns") + 1] == "4"
    assert kwargs["env"]["HERMES_HOME"] == str(heim)
    assert Path(kwargs["cwd"]) == heim
    assert ergebnis["ausgabe"] == "rot"


# -- fall_cli ----------------------------------------------------------------------------------------------------


def test_fall_cli_sendet_kein_tools_feld() -> None:
    gesendet: list[tuple[str, dict[str, Any]]] = []

    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        gesendet.append((url, nutzlast))
        return 200, json.dumps({"choices": [{"message": {"role": "assistant", "content": "k-9"}}]})

    ergebnis = lauf.fall_cli(ZUGANG_CLI, lauf.FRAGE, senden=senden)
    (url, nutzlast), = gesendet
    assert url == "http://127.0.0.1:8157/v1/chat/completions"
    assert "tools" not in nutzlast
    assert nutzlast["model"] == "claude-code-opus"
    assert nutzlast["messages"] == [{"role": "user", "content": lauf.FRAGE}]
    assert ergebnis["status"] == 200 and ergebnis["ausgabe"] == "k-9"


def test_fall_cli_gibt_budget_ablehnung_als_text_zurueck() -> None:
    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        grund = "budget: abgelehnt (grenze) fuer video-regie-probe"
        return 500, json.dumps({"error": {"message": grund, "type": "shim_error"}})

    ergebnis = lauf.fall_cli(ZUGANG_CLI, lauf.FRAGE, senden=senden)
    assert ergebnis["status"] == 500
    assert "budget: abgelehnt (grenze)" in ergebnis["ausgabe"]


def test_fall_cli_meldet_kaputten_http_austausch() -> None:
    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        raise http.client.IncompleteRead(b"")

    ergebnis = lauf.fall_cli(ZUGANG_CLI, lauf.FRAGE, senden=senden)
    assert ergebnis["status"] == 0
    assert "IncompleteRead" in ergebnis["ausgabe"]


# -- mcp_bereit --------------------------------------------------------------------------------------------------


def test_mcp_bereit_gruen(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    starten = Aufzeichner()
    ergebnis = lauf.mcp_bereit(heim, hermes="hermes.exe", starten=starten)
    (args, kwargs), = starten.mcp_aufrufe
    assert args == ["hermes.exe", "mcp", "test", "probe"]
    assert kwargs["env"]["HERMES_HOME"] == str(heim)
    assert Path(kwargs["cwd"]) == heim
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert ergebnis["ok"] is True and ergebnis["grund"] == ""
    assert "probe_echo" in ergebnis["ausgabe"]
    assert isinstance(ergebnis["dauer_s"], float)


def test_mcp_bereit_meldet_fehlendes_paket(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    ergebnis = lauf.mcp_bereit(heim, hermes="hermes.exe", starten=Aufzeichner(mcp=MCP_FEHLT, mcp_code=0))
    assert ergebnis["ok"] is False
    assert ergebnis["grund"] == "mcp-paket fehlt"


def test_mcp_bereit_ohne_probe_echo_ist_nicht_bereit(tmp_path: Path) -> None:
    heim = tmp_path / "heim"
    heim.mkdir()
    ergebnis = lauf.mcp_bereit(heim, hermes="hermes.exe", starten=Aufzeichner(mcp="Connected\n", mcp_code=0))
    assert ergebnis == {**ergebnis, "ok": False, "grund": "unbekannt"}
    gruen_aber_code = lauf.mcp_bereit(heim, hermes="hermes.exe", starten=Aufzeichner(mcp=MCP_GRUEN, mcp_code=1))
    assert gruen_aber_code["ok"] is False


# -- main --------------------------------------------------------------------------------------------------------


def test_bericht_enthaelt_keinen_schluessel_und_kuerzt_ausgabe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    geheim = "sk-ant-api03-GEHEIMxyz0123456789"
    monkeypatch.setenv("OPENAI_API_KEY", geheim)

    def antwort(args: list[str], kwargs: dict[str, Any]) -> str:
        return f"Fehler mit Schluessel {kwargs['env']['OPENAI_API_KEY']} und Authorization: Bearer {geheim}\n" + (
            "x" * 3000)

    assert lauf.main(_argumente(tmp_path, "--nur", "hermes"), starten=Aufzeichner(antwort),
                     senden=_kein_senden, abrufen=_antwortet_200) == 1
    text = (tmp_path / "bericht.json").read_text(encoding="utf-8")
    assert "GEHEIM" not in text
    bericht = json.loads(text)
    assert len(bericht["faelle"]["hermes"]["ausgabe"]) <= 400
    assert "OPENAI_API_KEY" not in text


def test_main_gibt_1_zurueck_wenn_hermes_rot(tmp_path: Path) -> None:
    def antwort(args: list[str], kwargs: dict[str, Any]) -> str:
        kennung, _ = _heim_werte(kwargs)
        _buchen(tmp_path)
        return f"Die Kennung lautet {kennung}"  # behauptet Erfolg, Werkzeug lief aber nicht

    code = lauf.main(_argumente(tmp_path, "--nur", "hermes"), starten=Aufzeichner(antwort), senden=_kein_senden,
                     abrufen=_antwortet_200)
    assert code == 1
    fall = _bericht(tmp_path)["faelle"]["hermes"]
    assert fall["kennung_in_antwort"] is True and fall["gebucht"] == 1
    assert fall["werkzeug_gelaufen"] is False and fall["gruen"] is False


def test_main_gibt_0_zurueck_wenn_hermes_gruen(tmp_path: Path) -> None:
    """Alle drei Faelle nacheinander; jeder Fall wertet nur seine eigenen Protokollzeilen und Buchungen aus."""

    def antwort(args: list[str], kwargs: dict[str, Any]) -> str:
        _buchen(tmp_path)
        if "--image" in args:
            farbe = _png_farbe(Path(args[args.index("--image") + 1]))
            return next(name for name, rgb in lauf.FARBEN.items() if rgb == farbe).capitalize() + "."
        kennung, protokoll = _heim_werte(kwargs)
        _werkzeug_laeuft(protokoll)
        _buchen(tmp_path)
        return f"Die Kennung lautet {kennung}"

    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        env = json.loads((tmp_path / "mcp" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["probe"]["env"]
        _werkzeug_laeuft(Path(env[PROTOKOLL_VAR]))
        _buchen(tmp_path)
        return 200, json.dumps({"choices": [{"message": {"content": env[KENNUNG_VAR]}}]})

    starten = Aufzeichner(antwort)
    assert lauf.main(_argumente(tmp_path), starten=starten, senden=senden, abrufen=_antwortet_200) == 0
    bericht = _bericht(tmp_path)
    assert list(bericht["faelle"]) == ["hermes", "cli", "bild"]
    assert bericht["faelle"]["hermes"]["gruen"] is True and bericht["faelle"]["hermes"]["gebucht"] == 2
    assert bericht["faelle"]["cli"]["gruen"] is True and bericht["faelle"]["cli"]["gebucht"] == 1
    bild = bericht["faelle"]["bild"]
    assert bild["farbe_erwartet"] in lauf.FARBEN and bild["farbe_genannt"] is True and bild["gebucht"] == 1
    assert bericht["abgebrochen"] is None and bericht["abbruch"] is None
    assert len(starten.aufrufe) == 2
    assert len(starten.mcp_aufrufe) == 1
    assert bericht["mcp_bereit"]["ok"] is True


def test_main_bricht_nach_budgetfehler_im_fall_hermes_ab(tmp_path: Path) -> None:
    fehler = "Error: HTTP 502: budget: abgelehnt (tagesgrenze) fuer video-regie-probe"
    starten = Aufzeichner(lambda args, kwargs: fehler)
    assert lauf.main(_argumente(tmp_path), starten=starten, senden=_kein_senden, abrufen=_antwortet_200) == 1
    assert len(starten.aufrufe) == 1  # nur "hermes", kein "bild"
    bericht = _bericht(tmp_path)
    assert list(bericht["faelle"]) == ["hermes"]
    assert "budget: abgelehnt" in bericht["abgebrochen"]
    assert not (tmp_path / "mcp" / "mcp.json").exists()


def test_main_startet_nichts_bei_hindernissen(tmp_path: Path) -> None:
    argumente = _argumente(tmp_path, "--zugang", "http://localhost:8156/v1")
    argumente[argumente.index("--budget-skript") + 1] = str(tmp_path / "fehlt.py")
    starten = Aufzeichner()
    assert lauf.main(argumente, starten=starten, senden=_kein_senden, abrufen=_antwortet_200) == 1
    assert starten.aufrufe == []
    bericht = _bericht(tmp_path)
    assert bericht["faelle"] == {} and bericht["kennung"] is None
    assert any("budget-skript" in h for h in bericht["vorab"])
    assert any("127.0.0.1" in h for h in bericht["vorab"])


def test_main_schreibt_mcp_datei_fuer_den_fall_cli(tmp_path: Path) -> None:
    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        return 200, json.dumps({"choices": [{"message": {"content": "keine Ahnung"}}]})

    starten = Aufzeichner()
    assert lauf.main(_argumente(tmp_path, "--nur", "cli"), starten=starten, senden=senden,
                     abrufen=_antwortet_200) == 1
    assert starten.aufrufe == [] and starten.mcp_aufrufe == []  # cli braucht Hermes nicht
    bericht = _bericht(tmp_path)
    assert "mcp_bereit" not in bericht
    inhalt = json.loads((tmp_path / "mcp" / "mcp.json").read_text(encoding="utf-8"))
    assert list(inhalt) == ["mcpServers", "allowedTools"] and list(inhalt["mcpServers"]) == ["probe"]
    assert inhalt["allowedTools"] == ["mcp__probe__probe_echo"]
    probe = inhalt["mcpServers"]["probe"]
    assert probe["command"] == "py.exe"
    assert probe["args"] == [str(lauf.SERVER)]
    assert Path(probe["args"][0]).name == "werkzeug_server.py" and Path(probe["args"][0]).is_file()
    assert set(probe["env"]) == {KENNUNG_VAR, PROTOKOLL_VAR}
    assert probe["env"][KENNUNG_VAR] == bericht["kennung"]
    assert os.path.isabs(probe["env"][PROTOKOLL_VAR])


def _cli_antwort(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
    return 200, json.dumps({"choices": [{"message": {"content": "nichts"}}]})


def test_paket_ordner_setzt_pythonpath_nur_fuer_hermes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONPATH", "alt")
    pakete = tmp_path / "pakete"
    pythonpath_beim_senden: list[str | None] = []

    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        pythonpath_beim_senden.append(os.environ.get("PYTHONPATH"))
        return _cli_antwort(url, nutzlast, zeitlimit_s)

    starten = Aufzeichner(lambda args, kwargs: "rot")
    lauf.main(_argumente(tmp_path, "--paket-ordner", str(pakete)), starten=starten, senden=senden,
              abrufen=_antwortet_200)
    hermes_starts = starten.mcp_aufrufe + starten.aufrufe
    assert len(hermes_starts) == 3  # mcp test, hermes, bild
    for _, kwargs in hermes_starts:
        assert kwargs["env"]["PYTHONPATH"] == str(pakete) + os.pathsep + "alt"
    assert pythonpath_beim_senden == ["alt"]  # der eigene Prozess bleibt unberuehrt
    mcp_env = json.loads((tmp_path / "mcp" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["probe"]["env"]
    assert "PYTHONPATH" not in mcp_env


def test_main_ueberspringt_hermes_und_bild_wenn_mcp_nicht_bereit(tmp_path: Path) -> None:
    gesendet: list[str] = []

    def senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
        gesendet.append(url)
        return _cli_antwort(url, nutzlast, zeitlimit_s)

    starten = Aufzeichner(lambda args, kwargs: "darf nicht laufen", mcp=MCP_FEHLT, mcp_code=1)
    assert lauf.main(_argumente(tmp_path), starten=starten, senden=senden, abrufen=_antwortet_200) == 1
    assert starten.aufrufe == []  # kein bezahlter Hermes-Lauf
    assert len(starten.mcp_aufrufe) == 1
    assert gesendet == ["http://127.0.0.1:8157/v1/chat/completions"]  # cli braucht das Paket nicht
    bericht = _bericht(tmp_path)
    assert bericht["mcp_bereit"]["ok"] is False and bericht["mcp_bereit"]["grund"] == "mcp-paket fehlt"
    assert bericht["faelle"]["hermes"] == {"uebersprungen": "mcp nicht bereit: mcp-paket fehlt"}
    assert bericht["faelle"]["bild"] == {"uebersprungen": "mcp nicht bereit: mcp-paket fehlt"}
    assert "status" in bericht["faelle"]["cli"]


def test_bericht_bleibt_bei_abbruch_erhalten(tmp_path: Path) -> None:
    argumente = _argumente(tmp_path)
    skript = tmp_path / "budget_kippt.py"
    skript.write_text(
        "aufrufe = 0\n\n"
        "def tagesstand():\n"
        "    global aufrufe\n"
        "    aufrufe += 1\n"
        "    if aufrufe == 3:\n"
        "        raise RuntimeError('zaehldatei gesperrt, api_key=sk-geheimgeheim123')\n"
        f"    return {{'agenten': [{{'agent': '{AGENT}', 'heute': 0}}]}}\n",
        encoding="utf-8",
    )
    argumente[argumente.index("--budget-skript") + 1] = str(skript)
    starten = Aufzeichner(lambda args, kwargs: "antwort")
    assert lauf.main(argumente, starten=starten, senden=_cli_antwort, abrufen=_antwortet_200) == 1
    text = (tmp_path / "bericht.json").read_text(encoding="utf-8")
    assert "geheimgeheim" not in text
    bericht = json.loads(text)
    assert list(bericht["faelle"]) == ["hermes"]  # erster Fall fertig, Abbruch vor "cli"
    assert bericht["abbruch"].startswith("RuntimeError: zaehldatei gesperrt")
    assert len(bericht["abbruch"]) <= 200


def test_budget_skript_ohne_tagesstand_ist_hindernis(tmp_path: Path) -> None:
    argumente = _argumente(tmp_path)
    skript = tmp_path / "budget_leer.py"
    skript.write_text("tagesstand = 3\n", encoding="utf-8")
    argumente[argumente.index("--budget-skript") + 1] = str(skript)
    starten = Aufzeichner()
    assert lauf.main(argumente, starten=starten, senden=_kein_senden, abrufen=_antwortet_200) == 1
    assert starten.aufrufe == [] and starten.mcp_aufrufe == []
    bericht = _bericht(tmp_path)
    assert bericht["faelle"] == {}
    assert any("budget-skript" in h and "tagesstand" in h for h in bericht["vorab"])

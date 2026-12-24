"""Bild-Probe des Rowboat-Shims (deploy/headless/shim/bildprobe.py) ohne echte CLI und ohne Netz."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy" / "headless" / "shim"))

import bildprobe  # noqa: E402


def _schicken(basis_url: str, koerper: dict, pfad: str = "/v1/messages") -> bytes:
    anfrage = urllib.request.Request(basis_url + pfad, data=json.dumps(koerper).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310 - nur 127.0.0.1
        return antwort.read()


def _anfrage_aus_eingabe(eingabe: str) -> dict:
    zeile = json.loads(eingabe)
    return {"model": "platzhalter", "stream": True, "max_tokens": 10,
            "messages": [{"role": "user", "content": zeile["message"]["content"]}]}


def test_kind_umgebung_ohne_echte_anmeldung(tmp_path):
    eingabe = {"PATH": "/usr/bin", "ANTHROPIC_AUTH_TOKEN": "geheim-1", "CLAUDE_CODE_OAUTH_TOKEN": "geheim-2",
               "ANTHROPIC_API_KEY": "echt", "ANTHROPIC_BASE_URL": "https://anderswo"}
    umgebung = bildprobe.kind_umgebung(eingabe, "http://127.0.0.1:5", tmp_path)
    assert "ANTHROPIC_AUTH_TOKEN" not in umgebung and "CLAUDE_CODE_OAUTH_TOKEN" not in umgebung
    assert umgebung["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:5"
    assert umgebung["ANTHROPIC_API_KEY"] == "platzhalter-kein-echter-schluessel"
    assert umgebung["CLAUDE_CONFIG_DIR"] == str(tmp_path)
    assert umgebung["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert umgebung["DISABLE_TELEMETRY"] == umgebung["DISABLE_AUTOUPDATER"] == "1"
    assert umgebung["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    assert umgebung["PATH"] == "/usr/bin"
    assert "ANTHROPIC_AUTH_TOKEN" in eingabe  # Eingabe bleibt unveraendert


def test_nachricht_ist_eine_stream_json_zeile():
    eingabe = bildprobe.nachricht("QUJD")
    assert eingabe.endswith("\n") and eingabe.count("\n") == 1
    zeile = json.loads(eingabe)
    assert zeile["type"] == "user"
    inhalt = zeile["message"]["content"]
    assert inhalt[0]["type"] == "text"
    assert inhalt[1] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}}


def test_cli_argv_hat_die_schalter():
    argv = bildprobe.cli_argv("claude")
    for schalter in ("-p", "--verbose", "--strict-mcp-config", "--no-session-persistence"):
        assert schalter in argv
    paare = list(zip(argv, argv[1:]))
    assert ("--input-format", "stream-json") in paare and ("--output-format", "stream-json") in paare
    assert ("--mcp-config", '{"mcpServers": {}}') in paare
    assert ("--setting-sources", "") in paare and ("--tools", "") in paare


def test_platzhalter_erkennt_nur_gleiche_bilddaten():
    platzhalter = bildprobe.platzhalter_starten(bildprobe.PNG)
    try:
        assert platzhalter.basis_url.startswith("http://127.0.0.1:")
        fremd = _anfrage_aus_eingabe(bildprobe.nachricht("QUJD"))
        roh = _schicken(platzhalter.basis_url, fremd)
        assert b"message_stop" in roh
        assert platzhalter.anfragen == 1 and not platzhalter.bild_angekommen
        assert platzhalter.fremdes_bild
        _schicken(platzhalter.basis_url, {"messages": []}, "/v1/messages/count_tokens")
        assert platzhalter.anfragen == 1
        _schicken(platzhalter.basis_url, _anfrage_aus_eingabe(bildprobe.nachricht(bildprobe.PNG)))
        assert platzhalter.bild_angekommen
    finally:
        platzhalter.stoppen()


def test_main_ende_0_wenn_bild_ankommt(capsys):
    def starter(argv, eingabe, umgebung, ordner, zeitlimit):
        assert Path(ordner).is_dir() and zeitlimit == 90
        assert umgebung["CLAUDE_CONFIG_DIR"] == str(ordner)
        _schicken(umgebung["ANTHROPIC_BASE_URL"], _anfrage_aus_eingabe(eingabe))
        stdout = json.dumps({"type": "system", "subtype": "init", "claude_code_version": "9.9.9"}) + "\n"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    assert bildprobe.main([], starter=starter) == 0
    assert capsys.readouterr().out.strip() == "BILD KOMMT AN (CLI 9.9.9)"


def test_main_ende_1_ohne_anfrage(capsys):
    ordner = []

    def starter(argv, eingabe, umgebung, ordner_, zeitlimit):
        ordner.append(Path(ordner_))
        return SimpleNamespace(returncode=1, stdout="", stderr="kaputt")

    assert bildprobe.main([], starter=starter) == 1
    zeile = capsys.readouterr().out.strip()
    assert zeile.startswith("BILD KOMMT NICHT AN: ") and "\n" not in zeile
    assert not ordner[0].exists()  # eigener Konfig-Ordner wieder weg


def test_main_ende_1_ohne_cli(capsys):
    def starter(argv, eingabe, umgebung, ordner, zeitlimit):
        raise FileNotFoundError(argv[0])

    assert bildprobe.main([], starter=starter) == 1
    assert capsys.readouterr().out.startswith("BILD KOMMT NICHT AN: ")


@pytest.mark.parametrize("ausgabe", ["", "kein json\n", json.dumps({"type": "result"})])
def test_fassung_unbekannt_bleibt_lesbar(ausgabe):
    assert bildprobe.fassung_lesen(ausgabe, "") == "unbekannt"

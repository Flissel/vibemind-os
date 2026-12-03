"""coding-claw: Konfiguration und Compose, nur Dateien lesen (kein Docker, kein Netz)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

CLAW = Path(__file__).resolve().parents[1] / "claw"
CONFIG = CLAW / "config" / "openclaw.json"
COMPOSE = CLAW / "docker-compose.yml"
WERKZEUGE = {"oeffnen", "klicken", "tippen", "auswaehlen", "text", "warten", "screenshot", "konsole", "netz", "seite",
             "befund_abgeben"}


def test_app_tester_darf_nur_pruefhand() -> None:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    agent = next(a for a in cfg["agents"]["list"] if a["id"] == "app-tester")
    # Schreibweise <server>__<werkzeug> wie event_management im Betrieb; kein deny ['*'] daneben,
    # das wuerde die erlaubten Werkzeuge wieder wegnehmen.
    assert agent["tools"] == {"allow": ["pruefhand__*"]}
    assert agent["model"]["fallbacks"] == []
    assert cfg["agents"]["defaults"]["model"]["fallbacks"] == []
    server = cfg["mcp"]["servers"]["pruefhand"]
    assert server["url"] == "http://pruefhand:8790/mcp" and list(cfg["mcp"]["servers"]) == ["pruefhand"]
    assert set(server["toolFilter"]["include"]) == WERKZEUGE


def test_gateway_nur_loopback_und_speichergrenzen() -> None:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    claw, hand = compose["services"]["coding-claw"], compose["services"]["pruefhand"]
    assert claw["ports"] == ["127.0.0.1:18990:18990"] and "ports" not in hand
    assert claw["mem_limit"] == "2g" and hand["mem_limit"] == "256m"
    assert compose["networks"]["coding-pruefung"]["external"] is True
    assert json.loads(CONFIG.read_text(encoding="utf-8"))["gateway"]["port"] == 18990
    assert hand["volumes"] == ["project-space-pruefung:/pruefung"]
    assert "PRUEFHAND_CDP=http://project-space-vorschau:9223" in hand["environment"]
    assert "PRUEFHAND_URSPRUNG=http://localhost:3100" in hand["environment"]


def test_keine_werte_im_repo() -> None:
    text = COMPOSE.read_text(encoding="utf-8") + CONFIG.read_text(encoding="utf-8")
    # Kein Geheimnis in der Umgebung des Containers; Config liegt im beschreibbaren Volumen.
    claw = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["coding-claw"]
    assert not [e for e in claw["environment"] if "TOKEN" in e]
    assert claw["volumes"] == ["coding-claw-state:/home/node/.openclaw"]
    # Loopback und Platzhalter sind keine Maschinenadressen; jede andere IP waere ein Fund.
    ips = [m.group(0) for m in re.finditer(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)]
    assert not [i for i in ips if i not in {"127.0.0.1", "0.0.0.0"}]
    assert "sk-ant-" not in text
    for zeile in (CLAW / ".env.example").read_text(encoding="utf-8").splitlines():
        if "=" in zeile and not zeile.startswith("#"):
            assert zeile.split("=", 1)[1] == ""


def test_netz_skript_ist_intern_und_idempotent() -> None:
    text = (CLAW / "deploy" / "netz-anlegen.sh").read_text(encoding="utf-8")
    assert "docker network create --internal coding-pruefung" in text or 'docker network create --internal "$NETZ"' in text
    assert "docker network inspect" in text


def test_saat_traegt_gateway_token_ohne_ihn_zu_zeigen() -> None:
    text = (CLAW / "deploy" / "saat.sh").read_text(encoding="utf-8")
    assert "CODING_CLAW_GATEWAY_TOKEN" in text and '"_kommentar"' in text
    assert "--wirklich" in text and "bereits ein openclaw.json" in text
    assert "echo \"$ANGEPASST\"" not in text  # Inhalt mit Token nie ausgeben
    assert "paste-token --provider anthropic" in text


def test_pruefhand_schluessel_nur_namen_im_repo_und_kein_gemeinsames_netz() -> None:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    claw, hand = compose["services"]["coding-claw"], compose["services"]["pruefhand"]
    # coding-claw ist nicht im Netz der Sandbox; die pruefhand ist in beiden (sie waehlt das CDP der Sandbox an).
    assert claw["networks"] == ["default"]
    assert set(hand["networks"]) == {"default", "coding-pruefung"}
    # Schluessel: nur ueber den Namen aus der .env, nur an die pruefhand, nie als Wert.
    assert "PRUEFHAND_SCHLUESSEL=${CODING_PRUEFHAND_SCHLUESSEL}" in hand["environment"]
    assert not [e for e in claw["environment"] if "SCHLUESSEL" in e]
    server = json.loads(CONFIG.read_text(encoding="utf-8"))["mcp"]["servers"]["pruefhand"]
    assert "headers" not in server and "Authorization" not in CONFIG.read_text(encoding="utf-8").replace(
        "headers.Authorization", "")
    assert "CODING_PRUEFHAND_SCHLUESSEL=" in (CLAW / ".env.example").read_text(encoding="utf-8")


def test_saat_traegt_pruefhand_schluessel_ohne_ihn_zu_zeigen() -> None:
    text = (CLAW / "deploy" / "saat.sh").read_text(encoding="utf-8")
    assert "CODING_PRUEFHAND_SCHLUESSEL" in text and '["Authorization"] = "Bearer "' in text
    assert "ist in der .env leer" in text and "Wert nicht gezeigt" in text
    assert "echo \"$PRUEFHAND" not in text

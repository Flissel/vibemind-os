"""Die Abnahme-Probe loest ${VAR}/${VAR:-vorgabe} der MCP-Config selbst auf."""
import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("laura_probe", Path(__file__).resolve().parents[1] / "laura_probe.py")
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


def test_expandieren_nimmt_env_sonst_vorgabe(monkeypatch):
    monkeypatch.setenv("LAURA_API_URL", "http://laura.example.test:8765")
    assert probe._expandieren("${LAURA_API_URL:-http://127.0.0.1:8765}") == "http://laura.example.test:8765"
    monkeypatch.delenv("LAURA_API_URL")
    assert probe._expandieren("${LAURA_API_URL:-http://127.0.0.1:8765}") == "http://127.0.0.1:8765"


def test_config_enthaelt_keine_feste_adresse():
    konf = json.loads((Path(__file__).resolve().parents[1] / "marketing-mcp.json").read_text(encoding="utf-8"))
    url = konf["mcpServers"]["laura"]["env"]["LAURA_API_URL"]
    assert url.startswith("${LAURA_API_URL:-http://127.0.0.1")

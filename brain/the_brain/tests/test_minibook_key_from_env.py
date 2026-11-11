"""Der Minibook-Key steht nicht in default.yaml, sondern kommt aus der Umgebung."""
import re
from pathlib import Path

from core.config_loader import load_config

DEFAULT_YAML = Path(__file__).resolve().parents[1] / "configs" / "default.yaml"


def test_braintest_key_kommt_aus_env(monkeypatch):
    monkeypatch.setenv("MINIBOOK_BRAINTEST_API_KEY", "test-key-123")
    cfg = load_config(str(DEFAULT_YAML))
    assert cfg["minibook"]["api_key"] == "test-key-123"


def test_ohne_env_bleibt_key_leer(monkeypatch):
    monkeypatch.delenv("MINIBOOK_BRAINTEST_API_KEY", raising=False)
    cfg = load_config(str(DEFAULT_YAML))
    assert cfg["minibook"]["api_key"] == ""


def test_default_yaml_enthaelt_keinen_key():
    raw = DEFAULT_YAML.read_text(encoding="utf-8")
    assert not re.search(r'api_key:\s*"[^"$]{20,}"', raw)

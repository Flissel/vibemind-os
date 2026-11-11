"""Rowboat-Client: keine eingebauten Zugangsdaten, nur Umgebungsvariablen."""
from __future__ import annotations

import importlib

import pytest

import spaces.marketing.tools.rowboat_client as rc


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("ROWBOAT_API_KEY", raising=False)
    monkeypatch.delenv("ROWBOAT_BEARER_TOKEN", raising=False)
    monkeypatch.delenv("ROWBOAT_PROJECT_ID", raising=False)
    return importlib.reload(rc)


def test_ohne_env_kein_default_bearer(client):
    assert not hasattr(client, "_DEFAULT_BEARER")
    assert not hasattr(client, "_DEFAULT_PROJECT_ID")
    with pytest.raises(RuntimeError, match="ROWBOAT_API_KEY"):
        client._bearer()
    with pytest.raises(RuntimeError, match="ROWBOAT_PROJECT_ID"):
        client._project_id()


def test_is_configured_wirft_nie(client):
    assert client.is_configured() is False


def test_is_configured_mit_env(client, monkeypatch):
    monkeypatch.setenv("ROWBOAT_API_KEY", "test-token")
    monkeypatch.setenv("ROWBOAT_PROJECT_ID", "test-project")
    assert client.is_configured() is True
    assert client._bearer() == "test-token"
    assert client._project_id() == "test-project"


def test_bearer_fallback_alter_name(client, monkeypatch):
    monkeypatch.setenv("ROWBOAT_BEARER_TOKEN", "alt-token")
    assert client._bearer() == "alt-token"
    monkeypatch.setenv("ROWBOAT_API_KEY", "neu-token")
    assert client._bearer() == "neu-token"

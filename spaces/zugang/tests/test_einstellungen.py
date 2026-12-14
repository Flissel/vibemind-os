"""Tests fuer einstellungen.py: Fehlt etwas, startet der Dienst nicht."""
from __future__ import annotations

import pytest

from spaces.zugang.einstellungen import Einstellungen

KENNUNG = "55555555-5555-4555-8555-555555555555"


@pytest.fixture()
def env(tmp_path) -> dict:
    (tmp_path / "dsn").write_text("postgresql://zugang_dienst@127.0.0.1/postgres\r\n", encoding="utf-8")
    (tmp_path / "schluessel").write_text("dienst-schluessel\n", encoding="utf-8")
    return {
        "ZUGANG_DSN_FILE": str(tmp_path / "dsn"),
        "ZUGANG_SUPABASE_SCHLUESSEL_FILE": str(tmp_path / "schluessel"),
        "ZUGANG_SUPABASE_URL": "http://supabase.example.invalid:8000/",
        "ZUGANG_AUSSTELLER": "https://anmeldung.example.invalid/auth/v1",
        "ZUGANG_OEFFENTLICHE_ADRESSE": "https://zugang.example.invalid",
    }


def test_vorgaben(env):
    e = Einstellungen.aus_umgebung(env)
    assert (e.host, e.port, e.zielgruppe, e.schluessel_vorsatz) == ("127.0.0.1", 8173, "authenticated", "vmk_")
    assert e.betreiber == frozenset()
    assert e.custom_schluessel == frozenset()
    assert e.dsn == "postgresql://zugang_dienst@127.0.0.1/postgres"     # ohne Zeilenende, auch bei CRLF
    assert e.supabase_schluessel == "dienst-schluessel"
    assert e.supabase_url == "http://supabase.example.invalid:8000"


@pytest.mark.parametrize("name", ["ZUGANG_DSN_FILE", "ZUGANG_SUPABASE_SCHLUESSEL_FILE", "ZUGANG_SUPABASE_URL",
                                  "ZUGANG_AUSSTELLER", "ZUGANG_OEFFENTLICHE_ADRESSE"])
@pytest.mark.parametrize("leer", [None, "", "   "])
def test_jede_pflicht_einstellung_einzeln(env, name, leer):
    if leer is None:
        del env[name]
    else:
        env[name] = leer
    with pytest.raises(ValueError, match=name):
        Einstellungen.aus_umgebung(env)


@pytest.mark.parametrize("name", ["ZUGANG_DSN_FILE", "ZUGANG_SUPABASE_SCHLUESSEL_FILE"])
def test_leere_oder_fehlende_datei(env, tmp_path, name):
    (tmp_path / "leer").write_text("  \r\n", encoding="utf-8")
    for pfad in (str(tmp_path / "leer"), str(tmp_path / "gibtsnicht")):
        env[name] = pfad
        with pytest.raises(ValueError, match=name) as info:
            Einstellungen.aus_umgebung(env)
        assert str(tmp_path) not in str(info.value)


@pytest.mark.parametrize("name,wert", [
    ("ZUGANG_PORT", "abc"), ("ZUGANG_PORT", "0"), ("ZUGANG_PORT", "70000"),
    ("ZUGANG_SCHLUESSEL_VORSATZ", "VMK_"), ("ZUGANG_SCHLUESSEL_VORSATZ", "vmk"),
    ("ZUGANG_BETREIBER", "ada@example.invalid"), ("ZUGANG_BETREIBER", KENNUNG + ",x"),
    ("ZUGANG_CUSTOM_SCHLUESSEL", "vmk_abc"), ("ZUGANG_CUSTOM_SCHLUESSEL", KENNUNG + ",x"),
    ("ZUGANG_SUPABASE_URL", "supabase.example.invalid"), ("ZUGANG_OEFFENTLICHE_ADRESSE", "ftp://x"),
])
def test_ungueltige_werte(env, name, wert):
    env[name] = wert
    with pytest.raises(ValueError, match=name):
        Einstellungen.aus_umgebung(env)


def test_betreiber_liste(env):
    env["ZUGANG_BETREIBER"] = f" {KENNUNG.upper()} , 66666666-6666-4666-8666-666666666666,"
    assert Einstellungen.aus_umgebung(env).betreiber == {KENNUNG, "66666666-6666-4666-8666-666666666666"}


def test_custom_schluessel_liste(env):
    env["ZUGANG_CUSTOM_SCHLUESSEL"] = f" {KENNUNG.upper()} , 66666666-6666-4666-8666-666666666666,"
    e = Einstellungen.aus_umgebung(env)
    assert e.custom_schluessel == {KENNUNG, "66666666-6666-4666-8666-666666666666"}
    assert e.betreiber == frozenset()

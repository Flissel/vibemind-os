"""Die Sperre in ``conftest._dsn``: nur ein Wegwerf-Postgres auf localhost ist erlaubt.

Braucht kein laufendes Postgres. Alle Adressen sind Dokumentationsadressen
(RFC 5737, RFC 3849) oder erfundene Namen.
"""
from __future__ import annotations

import pytest

from conftest import _dsn, _dsn_pruefen

GEHEIM = "streng-geheim-xyz"


def _pruefen(monkeypatch: pytest.MonkeyPatch, dsn: str) -> str:
    monkeypatch.setenv("ZURUECK_TEST_DSN", dsn)
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    return _dsn()


LOKAL_DSN = "host=127.0.0.1 port=55432 dbname=x user=postgres"


@pytest.mark.parametrize(
    "umgebung",
    [
        {},
        {"PGHOSTADDR": "", "PGSERVICE": ""},
        {"PGHOSTADDR": "127.0.0.1"},
        {"PGHOSTADDR": "::1"},
    ],
)
def test_umgebung_lokal_erlaubt(umgebung: dict[str, str]) -> None:
    _dsn_pruefen(LOKAL_DSN, umgebung)


@pytest.mark.parametrize(
    "umgebung",
    [
        {"PGHOSTADDR": "203.0.113.7"},
        {"PGHOSTADDR": "2001:db8::5"},
        {"PGHOSTADDR": "127.0.0.1,198.51.100.20"},
        {"PGSERVICE": "irgendwas"},
    ],
)
def test_umgebung_fremd_abgewiesen(umgebung: dict[str, str]) -> None:
    with pytest.raises(pytest.exit.Exception) as fehler:
        _dsn_pruefen(LOKAL_DSN, umgebung)
    assert fehler.value.returncode == 2
    for wert in umgebung.values():
        assert wert not in str(fehler.value.msg)


def test_umgebung_ueber_dsn_wirkt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ZURUECK_TEST_DSN", LOKAL_DSN)
    monkeypatch.setenv("PGHOSTADDR", "203.0.113.7")
    monkeypatch.delenv("PGSERVICE", raising=False)
    with pytest.raises(pytest.exit.Exception) as fehler:
        _dsn()
    assert fehler.value.returncode == 2


@pytest.mark.parametrize(
    "dsn",
    [
        "host=127.0.0.1 port=55432 dbname=zurueck_test user=postgres",
        "host=localhost port=6543 dbname=x user=postgres",
        "host=::1 dbname=x user=postgres",
        "postgresql://postgres@127.0.0.1:55432/x",
        "postgresql://postgres@[::1]:5432/x",
        "host=localhost hostaddr=127.0.0.1 dbname=x",
        "host=127.0.0.1,localhost dbname=x",
    ],
)
def test_lokal_erlaubt(monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    assert _pruefen(monkeypatch, dsn) == dsn


@pytest.mark.parametrize(
    "dsn",
    [
        "host=203.0.113.7 port=55432 dbname=x user=postgres",
        "host=2001:db8::5 dbname=x user=postgres",
        "host=db.example.invalid dbname=x",
        "postgresql://postgres@198.51.100.20:55432/x",
        "postgresql://postgres@[2001:db8::5]:55432/x",
        "postgresql://postgres@db.example.invalid/x",
        "host=127.0.0.1,203.0.113.7 dbname=x",
        "postgresql://postgres@127.0.0.1:55432,db.example.invalid:55432/x",
        "host=localhost hostaddr=198.51.100.20 dbname=x",
        "host=/var/run/postgresql dbname=x",
        "service=irgendwas dbname=x",
    ],
)
def test_fremd_abgewiesen(monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    with pytest.raises(pytest.exit.Exception) as fehler:
        _pruefen(monkeypatch, dsn)
    assert fehler.value.returncode == 2


@pytest.mark.parametrize("dsn", ["dbname=x user=postgres", "postgresql:///x", "port=55432 dbname=x"])
def test_fehlender_host_abgewiesen(monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    with pytest.raises(pytest.exit.Exception) as fehler:
        _pruefen(monkeypatch, dsn)
    assert fehler.value.returncode == 2
    assert "host=127.0.0.1" in str(fehler.value.msg)


def test_kaputter_dsn_abgewiesen(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(pytest.exit.Exception) as fehler:
        _pruefen(monkeypatch, f"host=127.0.0.1 password={GEHEIM} quatsch")
    assert fehler.value.returncode == 2
    assert GEHEIM not in str(fehler.value.msg)


@pytest.mark.parametrize(
    "dsn",
    [
        f"host=203.0.113.7 dbname=x user=postgres password={GEHEIM}",
        f"postgresql://postgres:{GEHEIM}@db.example.invalid/x",
    ],
)
def test_meldung_ohne_passwort(monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    with pytest.raises(pytest.exit.Exception) as fehler:
        _pruefen(monkeypatch, dsn)
    assert GEHEIM not in str(fehler.value.msg)


def test_ohne_dsn_uebersprungen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ZURUECK_TEST_DSN", raising=False)
    with pytest.raises(pytest.skip.Exception):
        _dsn()

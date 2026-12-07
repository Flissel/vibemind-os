"""Kopf mit dem Zugangsschluessel (core/zugang_kopf.py).

Der Schluessel der Organisation geht nur an Urspruenge aus ``VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE``.
Alle Werte sind erfunden.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import zugang_kopf as zk  # noqa: E402

SCHLUESSEL = "vmk_" + 43 * "a"
ZIEL = "http://host.docker.internal:8163"


@pytest.fixture(autouse=True)
def _warnung_frisch():
    zk._warnung_zuruecksetzen()
    yield
    zk._warnung_zuruecksetzen()


def _umgebung(**extra: str) -> dict:
    u = {"VIBEMIND_ZUGANG_SCHLUESSEL": SCHLUESSEL, "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE": ZIEL}
    u.update(extra)
    return u


def test_schluessel_form():
    assert zk.SCHLUESSEL_FORM.fullmatch(SCHLUESSEL)
    assert not zk.SCHLUESSEL_FORM.fullmatch("vmk_kurz")


def test_kopf_nur_fuer_gelistete():
    u = _umgebung()
    assert zk.kopf_fuer("http://host.docker.internal:8163/api/liste", u) == {
        "Authorization": f"Bearer {SCHLUESSEL}"
    }
    assert zk.kopf_fuer("http://host.docker.internal:8164/x", u) == {}
    assert zk.kopf_fuer("https://host.docker.internal:8163/x", u) == {}
    assert zk.kopf_fuer("http://example.invalid/x", u) == {}


def test_ursprung_gross_klein_und_standardport():
    assert zk.ursprung("HTTP://Host.Docker.Internal:8163/") == "http://host.docker.internal:8163"
    assert zk.ursprung("https://zugang.example.invalid") == zk.ursprung(
        "https://zugang.example.invalid:443"
    )
    assert zk.ursprung("https://zugang.example.invalid") == "https://zugang.example.invalid:443"
    assert zk.ursprung("http://zugang.example.invalid/a?b=c") == "http://zugang.example.invalid:80"


def test_ursprung_unsinn_leer():
    for unsinn in ("", "   ", "kein-url", "ftp://zugang.example.invalid", "file:///etc/x",
                   "http://", "http://zugang.example.invalid:99999", "http://zugang.example.invalid:x",
                   "http://a:b@zugang.example.invalid", "http://a@zugang.example.invalid"):
        assert zk.ursprung(unsinn) == "", unsinn


def test_ursprung_ipv6_behaelt_klammern():
    assert zk.ursprung("http://[::1]:8163/x") == "http://[::1]:8163"
    assert zk.ursprung("HTTP://[::1]") == "http://[::1]:80"


def test_ziele_mehrere_und_leerraum():
    u = _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE=" https://zugang.example.invalid , ,"
                  "HTTP://127.0.0.1:8163/pfad?x=1 ")
    assert zk.kopf_fuer("https://zugang.example.invalid:443/a", u)
    assert zk.kopf_fuer("http://127.0.0.1:8163/b", u)
    assert zk.kopf_fuer("http://127.0.0.1:8164/b", u) == {}


def test_ohne_schluessel_oder_ziele_leer(caplog):
    url = "http://host.docker.internal:8163/api/liste"
    with caplog.at_level(logging.WARNING):
        assert zk.kopf_fuer(url, {"VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE": ZIEL}) == {}
        assert zk.kopf_fuer(url, {"VIBEMIND_ZUGANG_SCHLUESSEL": SCHLUESSEL}) == {}
        assert zk.kopf_fuer(url, {}) == {}
        assert zk.kopf_fuer(url, _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE="")) == {}
    assert caplog.records == []


def test_ohne_umgebung_liest_prozess(monkeypatch):
    monkeypatch.delenv("VIBEMIND_ZUGANG_SCHLUESSEL_FILE", raising=False)
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL", SCHLUESSEL)
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", ZIEL)
    assert zk.kopf_fuer(ZIEL + "/x") == {"Authorization": f"Bearer {SCHLUESSEL}"}
    monkeypatch.delenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE")
    assert zk.kopf_fuer(ZIEL + "/x") == {}


def test_schluessel_mit_rand_und_bom():
    u = _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL="\ufeff" + SCHLUESSEL + "\r\n")
    assert zk.kopf_fuer(ZIEL + "/x", u) == {"Authorization": "Bearer vmk_" + 43 * "a"}


def test_falsche_form_eine_warnung_ohne_wert(caplog):
    u = _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL="vmk_kurz")
    with caplog.at_level(logging.WARNING):
        assert zk.kopf_fuer(ZIEL + "/x", u) == {}
        assert zk.kopf_fuer(ZIEL + "/x", u) == {}
    assert len(caplog.records) == 1
    zeile = caplog.records[0].getMessage()
    assert zeile == "zugang-kopf: Schluessel hat nicht die erwartete Form"
    assert "vmk_kurz" not in caplog.text


def test_schluessel_mit_zu_vielen_zeichen_falsche_form():
    for falsch in (SCHLUESSEL + "a", "x" + SCHLUESSEL, "vmk_" + 42 * "a" + "!", SCHLUESSEL + " b"):
        assert zk.kopf_fuer(ZIEL + "/x", _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL=falsch)) == {}, falsch


def test_ziel_mit_zugangsdaten_zaehlt_nicht():
    u = _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE="http://a:b@host.docker.internal:8163")
    assert zk.kopf_fuer("http://host.docker.internal:8163/x", u) == {}
    assert zk.kopf_fuer("http://a:b@host.docker.internal:8163/x", u) == {}


def test_url_mit_zugangsdaten_bekommt_keinen_kopf():
    u = _umgebung()
    assert zk.kopf_fuer("http://a:b@host.docker.internal:8163/x", u) == {}
    assert zk.kopf_fuer("http://a@host.docker.internal:8163/x", u) == {}


def test_ziel_mit_anderem_schema_zaehlt_nicht():
    u = _umgebung(VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE="ftp://host.docker.internal:8163")
    assert zk.kopf_fuer("http://host.docker.internal:8163/x", u) == {}


def test_schluessel_aus_datei(tmp_path):
    datei = tmp_path / "schluessel"
    datei.write_bytes(("\ufeff" + SCHLUESSEL + "\r\n").encode("utf-8"))
    u = {"VIBEMIND_ZUGANG_SCHLUESSEL_FILE": str(datei),
         "VIBEMIND_ZUGANG_SCHLUESSEL": "vmk_" + 43 * "b",
         "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE": ZIEL}
    assert zk.kopf_fuer(ZIEL + "/x", u) == {"Authorization": f"Bearer {SCHLUESSEL}"}


def test_schluesseldatei_kein_utf8_gibt_nichts(tmp_path, caplog):
    datei = tmp_path / "schluessel"
    datei.write_bytes(b"\x80\xff" + SCHLUESSEL.encode("ascii") + b"\r\n")
    u = {"VIBEMIND_ZUGANG_SCHLUESSEL_FILE": str(datei),
         "VIBEMIND_ZUGANG_SCHLUESSEL": SCHLUESSEL,
         "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE": ZIEL}
    with caplog.at_level(logging.WARNING, logger="brain.zugang_kopf"):
        assert zk.kopf_fuer(ZIEL + "/x", u) == {}
        assert zk.kopf_fuer(ZIEL + "/x", u) == {}
    zeilen = [r for r in caplog.records if r.name == "brain.zugang_kopf"]
    assert len(zeilen) == 1
    assert zeilen[0].getMessage() == "zugang-kopf: Schluesseldatei nicht lesbar"
    assert SCHLUESSEL not in caplog.text and str(datei) not in caplog.text


def test_schluessel_datei_fehlt_kein_kopf(tmp_path):
    u = {"VIBEMIND_ZUGANG_SCHLUESSEL_FILE": str(tmp_path / "fehlt"),
         "VIBEMIND_ZUGANG_SCHLUESSEL": SCHLUESSEL,
         "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE": ZIEL}
    assert zk.kopf_fuer(ZIEL + "/x", u) == {}

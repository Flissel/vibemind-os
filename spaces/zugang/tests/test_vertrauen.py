"""Tests fuer spaces/zugang/vertrauen.py: Unter Windows zaehlen nur die Wurzeln, nie der Speicher CA.

Ohne Netz. Windows wird nachgestellt, die Zertifikate entstehen je Testlauf neu (tls_hilfen).
"""
from __future__ import annotations

import logging
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spaces.zugang import vertrauen
from spaces.zugang.tests import tls_hilfen
from spaces.zugang.tests.tls_hilfen import Kette, eintrag, windows_nachstellen

ABGELAUFEN = 10   # X509_V_ERR_CERT_HAS_EXPIRED


@pytest.fixture(scope="module")
def kette() -> Kette:
    return tls_hilfen.kette_bauen()


def _geladen(kontext: ssl.SSLContext) -> set[bytes]:
    return set(kontext.get_ca_certs(binary_form=True))


def _status(adresse: str, kontext: ssl.SSLContext) -> int:
    oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                          urllib.request.HTTPSHandler(context=kontext))
    with oeffner.open(adresse + "/", timeout=5) as antwort:
        return int(antwort.status)


def _pruefung_scheitert(adresse: str, kontext: ssl.SSLContext) -> ssl.SSLCertVerificationError:
    with pytest.raises(urllib.error.URLError) as info:
        _status(adresse, kontext)
    assert isinstance(info.value.reason, ssl.SSLCertVerificationError), info.value.reason
    return info.value.reason


# --- Welche Zertifikate zaehlen ----------------------------------------------------------------------


def test_anderes_system_bleibt_beim_standard(monkeypatch: pytest.MonkeyPatch) -> None:
    def verboten(*_: object) -> None:
        raise AssertionError("Ausserhalb von Windows wird kein Speicher gelesen")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ssl, "enum_certificates", verboten, raising=False)
    assert vertrauen.system_kontext() is None


def test_windows_liest_nur_den_wurzelspeicher(monkeypatch: pytest.MonkeyPatch, kette: Kette) -> None:
    gefragt = windows_nachstellen(monkeypatch, root=[eintrag(kette.wurzel), eintrag(kette.fremde_wurzel)],
                                  ca=[eintrag(kette.quer_abgelaufen), eintrag(kette.quer_gueltig)])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    assert gefragt == ["ROOT"]
    assert {kette.wurzel, kette.fremde_wurzel} <= _geladen(kontext)
    assert not {kette.quer_abgelaufen, kette.quer_gueltig} & _geladen(kontext)
    assert kontext.verify_mode == ssl.CERT_REQUIRED and kontext.check_hostname is True


def test_abgelaufene_wurzel_bleibt_draussen(monkeypatch: pytest.MonkeyPatch, kette: Kette) -> None:
    windows_nachstellen(monkeypatch, root=[eintrag(kette.alte_wurzel), eintrag(kette.wurzel)])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    assert kette.wurzel in _geladen(kontext) and kette.alte_wurzel not in _geladen(kontext)


def test_nur_was_fuer_server_gilt(monkeypatch: pytest.MonkeyPatch, kette: Kette) -> None:
    windows_nachstellen(monkeypatch, root=[
        eintrag(kette.wurzel, vertrauen=frozenset({tls_hilfen.SERVER, tls_hilfen.MAIL})),
        eintrag(kette.fremde_wurzel, vertrauen=frozenset({tls_hilfen.MAIL})),
    ])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    assert kette.wurzel in _geladen(kontext) and kette.fremde_wurzel not in _geladen(kontext)


def test_unlesbarer_eintrag_stoert_die_anderen_nicht(monkeypatch: pytest.MonkeyPatch, kette: Kette) -> None:
    windows_nachstellen(monkeypatch, root=[
        eintrag(b"kein zertifikat"),
        eintrag(kette.fremde_wurzel, kodierung="pkcs_7_asn"),
        eintrag(kette.wurzel),
    ])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    assert kette.wurzel in _geladen(kontext) and kette.fremde_wurzel not in _geladen(kontext)


@pytest.mark.parametrize("fall", ["leer", "nicht_lesbar", "nur_abgelaufene"])
def test_ohne_brauchbare_wurzel_gilt_der_standard(monkeypatch: pytest.MonkeyPatch, kette: Kette,
                                                  caplog: pytest.LogCaptureFixture, fall: str) -> None:
    root = {"leer": [], "nicht_lesbar": PermissionError("zu"), "nur_abgelaufene": [eintrag(kette.alte_wurzel)]}[fall]
    gefragt = windows_nachstellen(monkeypatch, root=root, ca=[eintrag(kette.quer_abgelaufen)])
    with caplog.at_level(logging.WARNING, logger="zugang.vertrauen"):
        assert vertrauen.system_kontext() is None
    assert gefragt == ["ROOT"]
    zeilen = [r.getMessage() for r in caplog.records if r.name == "zugang.vertrauen"]
    assert zeilen == [vertrauen.OHNE_WURZELN]


# --- Die Pruefung selbst, gegen einen https-Dienst auf 127.0.0.1 --------------------------------------


def test_abgelaufene_kopie_im_speicher_ca_bricht_die_pruefung_nicht(monkeypatch: pytest.MonkeyPatch, kette: Kette,
                                                                    tmp_path: Path) -> None:
    windows_nachstellen(monkeypatch, root=[eintrag(kette.wurzel)], ca=[eintrag(kette.quer_abgelaufen)])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    with tls_hilfen.https_dienst(kette, tmp_path) as dienst:
        assert _status(dienst.adresse, kontext) == 200


@pytest.mark.skipif(ssl.OPENSSL_VERSION_INFO >= (3,), reason="der Fehler ist nur mit OpenSSL 1.1 gemessen")
def test_gegenprobe_der_standard_scheitert_an_der_abgelaufenen_kopie(monkeypatch: pytest.MonkeyPatch, kette: Kette,
                                                                     tmp_path: Path) -> None:
    """Zeigt, dass die Kette den Fehler vom 08.12.2026 wirklich nachstellt: Der Standard von Python laedt unter
    Windows auch den Speicher CA und scheitert an derselben Stelle mit 'certificate has expired'."""
    gefragt = windows_nachstellen(monkeypatch, root=[eintrag(kette.wurzel)], ca=[eintrag(kette.quer_abgelaufen)])
    standard = ssl.create_default_context()
    assert sorted(gefragt) == ["CA", "ROOT"]
    with tls_hilfen.https_dienst(kette, tmp_path) as dienst:
        assert _pruefung_scheitert(dienst.adresse, standard).verify_code == ABGELAUFEN


def test_fremde_wurzel_reicht_nicht(monkeypatch: pytest.MonkeyPatch, kette: Kette, tmp_path: Path) -> None:
    windows_nachstellen(monkeypatch, root=[eintrag(kette.fremde_wurzel)])
    kontext = vertrauen.system_kontext()
    assert kontext is not None
    with tls_hilfen.https_dienst(kette, tmp_path) as dienst:
        _pruefung_scheitert(dienst.adresse, kontext)
        assert dienst.gesehen == []

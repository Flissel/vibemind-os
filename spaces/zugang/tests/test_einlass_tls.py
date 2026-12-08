"""Der Einlass fragt die Auskunft ueber https: Unter Windows zaehlen dabei nur die Wurzeln.

Ohne Netz: ein https-Dienst auf 127.0.0.1 mit einer Kette, die je Testlauf neu entsteht (tls_hilfen).
"""
from __future__ import annotations

import ssl
import urllib.error
from pathlib import Path

import pytest

from spaces.zugang import einlass
from spaces.zugang.tests import tls_hilfen
from spaces.zugang.tests.tls_hilfen import Kette, eintrag, windows_nachstellen


@pytest.fixture(scope="module")
def kette() -> Kette:
    return tls_hilfen.kette_bauen()


@pytest.fixture(autouse=True)
def frischer_oeffner(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Einlass baut seinen Oeffner je Prozess einmal; jeder Test hier bekommt einen eigenen."""
    monkeypatch.setattr(einlass, "_oeffner_stueck", None, raising=False)


def test_http_holen_trotz_abgelaufener_kopie_im_speicher_ca(monkeypatch: pytest.MonkeyPatch, kette: Kette,
                                                            tmp_path: Path) -> None:
    gefragt = windows_nachstellen(monkeypatch, root=[eintrag(kette.wurzel)], ca=[eintrag(kette.quer_abgelaufen)])
    with tls_hilfen.https_dienst(kette, tmp_path) as dienst:
        assert einlass.http_holen(dienst.adresse, "acme", "w") == (200, b'{"ok": true}')
        assert einlass.http_holen(dienst.adresse, "acme", "w") == (200, b'{"ok": true}')
        assert dienst.gesehen == [("/v1/zugang?organization=acme", "Bearer w")] * 2
    assert gefragt == ["ROOT"], "der Speicher CA wird nie gelesen, die Wurzeln je Prozess einmal"


def test_http_holen_prueft_weiter(monkeypatch: pytest.MonkeyPatch, kette: Kette, tmp_path: Path) -> None:
    """Eine Kette, die zu keiner Wurzel des Rechners fuehrt, bleibt ein Netzfehler (OSError); der Wert kommt
    beim Dienst nicht an."""
    windows_nachstellen(monkeypatch, root=[eintrag(kette.fremde_wurzel)])
    with tls_hilfen.https_dienst(kette, tmp_path) as dienst:
        with pytest.raises(urllib.error.URLError) as info:
            einlass.http_holen(dienst.adresse, "acme", "w")
        assert isinstance(info.value.reason, ssl.SSLCertVerificationError)
        assert dienst.gesehen == []

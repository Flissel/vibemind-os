"""Aufruf des Zugangsdienstes: Custom Space in die Bereiche einer Marke ein- und austragen.

Ein lokaler Ersatz-Server spielt den Zugangsdienst. Alle Werte sind erfunden.
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

from spaces.coding import zugang_bereiche

SCHLUESSEL = "vmk_" + "t" * 40
APP = "custom-leseliste"


class Ersatz:
    """Zeichnet jede Anfrage auf; ``antwort`` ist (Status, Koerper, Kopfzeilen) fuer die naechste."""

    def __init__(self) -> None:
        self.anfragen: List[Dict[str, Any]] = []
        self.antwort: Tuple[int, Any, Dict[str, str]] = (200, {"bereiche": [APP]}, {})
        ersatz = self

        class Behandler(BaseHTTPRequestHandler):
            def _antworten(self) -> None:
                ersatz.anfragen.append({"methode": self.command, "pfad": self.path,
                                        "kopf": {k.lower(): v for k, v in self.headers.items()}})
                status, koerper, koepfe = ersatz.antwort
                roh = json.dumps(koerper).encode("utf-8")
                self.send_response(status)
                for k, v in koepfe.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            do_POST = do_DELETE = do_GET = _antworten  # noqa: N815

            def log_message(self, *_a: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Behandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.adresse = f"http://127.0.0.1:{self.server.server_address[1]}"

    def schliessen(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def ersatz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Ersatz]:
    e = Ersatz()
    datei = tmp_path / "coding-zugang.schluessel"
    datei.write_text(SCHLUESSEL + "\n", encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", e.adresse)
    monkeypatch.setenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL, str(datei))
    yield e
    e.schliessen()


def test_aufnehmen_schickt_den_schluessel_aus_der_datei(ersatz: Ersatz) -> None:
    assert zugang_bereiche.aufnehmen("markeb", APP) is True
    [anfrage] = ersatz.anfragen
    assert anfrage["methode"] == "POST" and anfrage["pfad"] == "/v1/verwaltung/markeb/bereiche/custom-leseliste"
    assert anfrage["kopf"]["authorization"] == "Bearer " + SCHLUESSEL


def test_aufnehmen_ohne_die_kennung_in_der_liste_gilt_nicht(ersatz: Ersatz) -> None:
    ersatz.antwort = (200, {"bereiche": ["projects"]}, {})
    assert zugang_bereiche.aufnehmen("markeb", APP) is False
    ersatz.antwort = (200, {"bereiche": None}, {})
    assert zugang_bereiche.aufnehmen("markeb", APP) is False


def test_entfernen_schickt_delete(ersatz: Ersatz) -> None:
    ersatz.antwort = (200, {"bereiche": ["projects"]}, {})
    assert zugang_bereiche.entfernen("markeb", APP) is True
    ersatz.antwort = (200, {"bereiche": None}, {})
    assert zugang_bereiche.entfernen("markeb", APP) is True
    assert [(a["methode"], a["pfad"]) for a in ersatz.anfragen] == [
        ("DELETE", "/v1/verwaltung/markeb/bereiche/custom-leseliste")] * 2
    ersatz.antwort = (200, {"bereiche": [APP]}, {})
    assert zugang_bereiche.entfernen("markeb", APP) is False   # steht noch drin: nicht ausgetragen


@pytest.mark.parametrize("status", [403, 404, 422, 500])
def test_jeder_andere_status_ist_kein_erfolg(ersatz: Ersatz, status: int) -> None:
    ersatz.antwort = (status, {"detail": "nein"}, {})
    assert zugang_bereiche.aufnehmen("markeb", APP) is False
    assert zugang_bereiche.entfernen("markeb", APP) is False


def test_keine_weiterleitung(ersatz: Ersatz) -> None:
    ziel = Ersatz()
    try:
        ersatz.antwort = (307, {}, {"Location": ziel.adresse + "/v1/verwaltung/markeb/bereiche/custom-leseliste"})
        assert zugang_bereiche.aufnehmen("markeb", APP) is False
        assert len(ersatz.anfragen) == 1 and ziel.anfragen == []   # der Schluessel ging nirgends sonst hin
    finally:
        ziel.schliessen()


def test_kein_zwischenrechner_aus_der_umgebung(ersatz: Ersatz, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    assert zugang_bereiche.aufnehmen("markeb", APP) is True and len(ersatz.anfragen) == 1


@pytest.mark.parametrize("adresse,gilt", [
    ("http://127.0.0.1:8173", True), ("http://localhost:8173", True), ("http://[::1]:8173", True),
    ("https://zugang.example.invalid:8173", True),
    ("http://zugang.example.invalid:8173", False), ("http://100.64.0.9:8173", False),
    ("ftp://127.0.0.1", False), ("http://nutzer:pass@127.0.0.1:8173", False), ("", False),
])
def test_unverschluesselt_nur_zum_eigenen_rechner(monkeypatch: pytest.MonkeyPatch, adresse: str, gilt: bool) -> None:
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", adresse)
    assert bool(zugang_bereiche.adresse()) is gilt


def test_fremde_adresse_ohne_aufruf(ersatz: Ersatz, monkeypatch: pytest.MonkeyPatch,
                                    caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "http://zugang.example.invalid:8173")
    with caplog.at_level(logging.INFO):
        assert zugang_bereiche.aufnehmen("markeb", APP) is False
    assert ersatz.anfragen == [] and "VIBEMIND_ZUGANG_URL" in caplog.text


@pytest.mark.parametrize("inhalt", [None, "", "  \n", "zwei worte", "ä" * 5])
def test_ohne_gueltige_schluesseldatei_kein_aufruf_und_eine_zeile(ersatz: Ersatz, tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch,
                                                                  caplog: pytest.LogCaptureFixture,
                                                                  inhalt: Optional[str]) -> None:
    if inhalt is None:
        monkeypatch.delenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL)
    else:
        datei = tmp_path / "anders.schluessel"
        datei.write_text(inhalt, encoding="utf-8")
        monkeypatch.setenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL, str(datei))
    with caplog.at_level(logging.INFO, logger=zugang_bereiche.__name__):
        assert zugang_bereiche.aufnehmen("markeb", APP) is False
    assert ersatz.anfragen == []
    zeilen = [r for r in caplog.records if r.name == zugang_bereiche.__name__]
    assert len(zeilen) == 1 and zugang_bereiche.EINSTELLUNG_SCHLUESSEL in zeilen[0].getMessage()


def test_fehlende_datei_ist_kein_aufruf(ersatz: Ersatz, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL, str(tmp_path / "gibt-es-nicht"))
    assert zugang_bereiche.aufnehmen("markeb", APP) is False and ersatz.anfragen == []


@pytest.mark.parametrize("org,app", [
    ("Markeb", APP), ("m", APP), ("marke-b", APP), ("markeb/../x", APP), ("markeb", "leseliste"),
    ("markeb", "custom-Leseliste"), ("markeb", "custom-" + "a" * 34), ("markeb", "custom-a/b"), ("markeb", "sales"),
])
def test_ungueltige_marke_oder_kennung_ohne_aufruf(ersatz: Ersatz, org: str, app: str) -> None:
    assert zugang_bereiche.aufnehmen(org, app) is False
    assert zugang_bereiche.entfernen(org, app) is False
    assert ersatz.anfragen == []


def test_der_schluessel_steht_nie_im_log(ersatz: Ersatz, monkeypatch: pytest.MonkeyPatch,
                                        caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        for antwort in ((500, {"detail": SCHLUESSEL}, {}), (403, {}, {}), (200, {"bereiche": []}, {}),
                        (200, "kein objekt", {}), (302, {}, {"Location": "http://127.0.0.1:9/" + SCHLUESSEL})):
            ersatz.antwort = antwort
            zugang_bereiche.aufnehmen("markeb", APP)
            zugang_bereiche.entfernen("markeb", APP)
        monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "http://127.0.0.1:9")   # niemand antwortet
        assert zugang_bereiche.aufnehmen("markeb", APP) is False
    assert caplog.records, "die Fehlschlaege stehen im Log"
    assert SCHLUESSEL not in caplog.text and "t" * 40 not in caplog.text

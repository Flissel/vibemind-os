"""Meldeweg: eine Zeile ins Log oder ein POST an CODING_MELDE_URL; nie ein Stopp, nie ein echtes Netz."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

import pytest

from spaces.coding import melden

EREIGNIS: Dict[str, Any] = {"space": "coding", "auftrag": "c-test-0001", "stufe": "pruefung",
                            "zustand": "fertig_zum_testen", "runden": 1, "offen": [],
                            "ergebnis_verweis": "c-test-0001"}


def test_melder_ohne_url_schreibt_nur_log(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.delenv("CODING_MELDE_URL", raising=False)

    def nie(*_a: Any, **_k: Any) -> None:
        raise AssertionError("ohne Adresse darf nichts ins Netz")

    monkeypatch.setattr(melden.urllib.request, "urlopen", nie)
    with caplog.at_level(logging.INFO):
        melden.melder()({**EREIGNIS})
    assert "fertig_zum_testen" in caplog.text


def test_melder_fehler_stoppt_nichts(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv("CODING_MELDE_URL", "http://127.0.0.1:9/geheim?x=1")  # nichts lauscht (hier: nie gerufen)

    def kaputt(*_a: Any, **_k: Any) -> None:
        raise OSError("Verbindung abgelehnt")

    monkeypatch.setattr(melden.urllib.request, "urlopen", kaputt)
    with caplog.at_level(logging.INFO):
        melden.melder()({**EREIGNIS, "zustand": "gescheitert"})  # wirft nicht
    assert "OSError" in caplog.text and "geheim" not in caplog.text


def test_melder_schickt_json_per_post(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_MELDE_URL", "https://app.example/melden")
    gesehen: List[Any] = []

    class Antwort:
        def __enter__(self) -> "Antwort":
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    def senden(anfrage: Any, timeout: float = 0) -> Antwort:
        gesehen.append((anfrage, timeout))
        return Antwort()

    monkeypatch.setattr(melden.urllib.request, "urlopen", senden)
    melden.melder()({**EREIGNIS})
    anfrage, zeit = gesehen[0]
    assert anfrage.full_url == "https://app.example/melden" and anfrage.get_method() == "POST"
    assert anfrage.get_header("Content-type") == "application/json" and zeit == 10.0
    assert json.loads(anfrage.data.decode("utf-8")) == EREIGNIS


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://host.example/x", "javascript:alert(1)", "http://", "irgendwas"])
def test_nur_http_und_https_werden_angenommen(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
                                              url: str) -> None:
    monkeypatch.setenv("CODING_MELDE_URL", url)

    def nie(*_a: Any, **_k: Any) -> None:
        raise AssertionError("eine fremde Adresse darf nie gerufen werden")

    monkeypatch.setattr(melden.urllib.request, "urlopen", nie)
    with caplog.at_level(logging.INFO):
        melden.melder()({**EREIGNIS})
    assert "keine http(s)-Adresse" in caplog.text and "fertig_zum_testen" in caplog.text


def test_dienst_gibt_der_aufsicht_den_melder(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from spaces.coding import dienst

    monkeypatch.delenv("CODING_MELDE_URL", raising=False)
    gesehen: Dict[str, Any] = {}

    class Falsch:
        def __init__(self, **kwargs: Any) -> None:
            gesehen.update(kwargs)

        def verwaiste_schliessen(self) -> List[str]:
            return []

        def wache(self, *_a: Any, **_k: Any) -> None:
            return None

    class Stumm:
        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            return None

    monkeypatch.setattr(dienst, "Aufsicht", Falsch)
    monkeypatch.setattr(dienst, "server", lambda port, aufsicht: Stumm())
    monkeypatch.setattr(dienst.vorschau_modul, "tunnel_aufraeumen", lambda: None)
    monkeypatch.setattr(dienst.vorschau_modul, "tunnel_stoppen", lambda: None)
    monkeypatch.setattr(threading.Thread, "start", lambda self: None)
    assert dienst.main(["--port", "0"]) == 0
    assert callable(gesehen["melder"])

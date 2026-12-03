"""Tests fuer den Anstoss des Gehirns (nur Fakes, kein Netz)."""
import json
from typing import Any, List, Optional, Tuple

import pytest

from spaces.coding import gehirn_anbindung as g


class Fake:
    def __init__(self, status: Optional[int] = 200, antwort: Any = None) -> None:
        self.status, self.antwort, self.aufrufe = status, antwort, []   # type: ignore[var-annotated]

    def __call__(self, methode: str, pfad: str, koerper: Any) -> Tuple[Optional[int], str]:
        self.aufrufe.append((methode, pfad, koerper))
        text = self.antwort if isinstance(self.antwort, str) else json.dumps(self.antwort)
        return self.status, text


OK = {"frei": True, "treffer": 12, "faelle": 4, "gegen_treffer": 0, "satz": "Alles gut."}


def test_aufnehmen_ok() -> None:
    f = Fake(200, OK)
    assert g.aufnehmen("notizen", senden=f) == OK
    assert f.aufrufe == [("POST", "/api/cortex/custom/aufnehmen", {"kennung": "notizen"})]


def test_aufnehmen_ohne_umgebung_nicht_frei(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODING_GEHIRN_URL", raising=False)
    r = g.aufnehmen("notizen")
    assert r["frei"] is False and "CODING_GEHIRN_URL" in r["satz"]


@pytest.mark.parametrize("url", ["http://10.0.0.5:8000", "http://127.0.0.1:8000/x", "https://localhost", "http://u:p@localhost"])
def test_aufnehmen_falsche_adresse_ohne_wert(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("CODING_GEHIRN_URL", url)
    r = g.aufnehmen("notizen")
    assert r["frei"] is False and "CODING_GEHIRN_URL" in r["satz"] and url not in r["satz"]


def test_aufnehmen_netzfehler_nicht_frei() -> None:
    r = g.aufnehmen("notizen", senden=Fake(None, ""))
    assert r["frei"] is False and r["satz"].startswith("Gehirn nicht erreicht")


def test_aufnehmen_senden_wirft_nie() -> None:
    def kaputt(*a: Any) -> Any:
        raise RuntimeError("geheim123")
    r = g.aufnehmen("notizen", senden=kaputt)
    assert r["frei"] is False and "geheim123" not in r["satz"]


def test_aufnehmen_nicht_200_und_formfehler() -> None:
    assert g.aufnehmen("notizen", senden=Fake(500, "boom"))["frei"] is False
    for schlecht in ("kein json", [1], {**OK, "frei": "ja"}, {**OK, "treffer": "x"}, {**OK, "faelle": True},
                     {**OK, "satz": 5}, {**OK, "satz": "x" * 301}, {"frei": True}):
        r = g.aufnehmen("notizen", senden=Fake(200, schlecht))
        assert r["frei"] is False and r["satz"].startswith("Gehirn nicht erreicht")


def test_entfernen_grund(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODING_GEHIRN_URL", raising=False)
    f = Fake(200, {})
    assert g.entfernen("notizen", senden=f) is None
    assert f.aufrufe == [("POST", "/api/cortex/custom/entfernen", {"kennung": "notizen"})]
    assert "Gehirn" in (g.entfernen("notizen", senden=Fake(None, "")) or "")
    assert g.entfernen("notizen", senden=Fake(500, "")) is not None
    assert "CODING_GEHIRN_URL" in (g.entfernen("notizen") or "")

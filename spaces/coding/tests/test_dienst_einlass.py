"""Der Coding-Dienst haengt am Einlass: Stufen aus, melden, scharf.

Ein echter Dienst auf freiem Port (wie in ``test_dienst.py``). Die Auskunft des Zugangsdienstes ist
nachgestellt: ``holen`` zaehlt seine Aufrufe und antwortet, wie der Test es will. Alle Werte sind erfunden.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

from spaces.coding import dienst, pipeline
from spaces.zugang import einlass as einlass_modul

ADRESSE = "https://zugang.example.invalid"
ORGANISATION = "acme"
WERT = "vmk_geheim" + "x" * 33
SCHLUESSEL = "nur-fuer-den-test"
HAENGT = "import time\ntime.sleep(120)\n"


@pytest.fixture(autouse=True)
def _ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.delenv("CODING_DIENST_SCHLUESSEL", raising=False)
    for name in ("VIBEMIND_ZUGANG_STUFE_CODING", "VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_ORGANISATION"):
        monkeypatch.delenv(name, raising=False)
    yield tmp_path
    dienst.einlass_setzen(None)


class Holen:
    """Nachgestellte Auskunft: zaehlt die Aufrufe; ``antwort`` ist (Status, Koerper) oder eine Ausnahme."""

    def __init__(self, antwort: Any) -> None:
        self.antwort = antwort
        self.aufrufe: List[Tuple[str, str, str]] = []

    def __call__(self, adresse: str, organisation: str, wert: str) -> Tuple[int, bytes]:
        self.aufrufe.append((adresse, organisation, wert))
        if isinstance(self.antwort, BaseException):
            raise self.antwort
        return self.antwort


def _auskunft(bereiche: List[str]) -> Tuple[int, bytes]:
    return 200, json.dumps({
        "organization": {"slug": ORGANISATION},
        "subject": {"kind": "member", "id": "m-1"},
        "access": {"spaces": bereiche, "blocked": None},
    }).encode("utf-8")


def _setzen(stufe: str, holen: Holen, adresse: str = ADRESSE, organisation: str = ORGANISATION) -> None:
    dienst.einlass_setzen(einlass_modul.Einlass(
        einlass_modul.Einstellungen("coding", stufe, adresse, organisation), holen=holen))


@pytest.fixture
def laufend() -> Iterator[Tuple[str, dienst.Aufsicht]]:
    aufsicht = dienst.Aufsicht(befehl=lambda auftrag: [sys.executable, "-c", HAENGT],
                               arbeitsordner=lambda: Path(sys.executable).parent, zeitgrenze_s=60.0)
    server = dienst.server(0, aufsicht)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", aufsicht
    for kennung in [aufsicht.lage()["laeuft"], *aufsicht.lage()["reihe"]]:
        if kennung:
            aufsicht.abbrechen(kennung)
    server.shutdown()
    server.server_close()


def _frage(url: str, daten: Optional[Dict[str, Any]] = None, kopf: Optional[Dict[str, str]] = None,
           ) -> Tuple[int, Dict[str, str], bytes]:
    koepfe = dict(kopf or {})
    koerper = None
    if daten is not None:
        koerper = json.dumps(daten).encode("utf-8")
        koepfe.setdefault("Content-Type", "application/json")
    anfrage = urllib.request.Request(url, data=koerper, headers=koepfe, method="POST" if daten is not None else "GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310 - lokale Adresse
            return antwort.status, dict(antwort.headers), antwort.read()
    except urllib.error.HTTPError as fehler:
        return fehler.code, dict(fehler.headers), fehler.read()


ANGEMELDET = {"Authorization": "Bearer " + WERT}


def test_aus_alles_wie_bisher(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    holen = Holen(_auskunft(["projects"]))
    dienst.einlass_setzen(einlass_modul.Einlass(einlass_modul.einstellungen_lesen({}, "coding"), holen=holen))

    status, _, koerper = _frage(url + "/")
    assert status == 200 and b"<title>Project Space</title>" in koerper
    status, _, koerper = _frage(url + "/api/liste")
    assert status == 200 and json.loads(koerper)["anzahl"] == 0
    assert _frage(url + "/health")[0] == 200
    assert _frage(url + "/api/liste", kopf=ANGEMELDET)[0] == 200
    assert holen.aufrufe == []


def test_aus_ohne_gesetztes_stueck_liest_die_umgebung(laufend: Tuple[str, dienst.Aufsicht],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    dienst.einlass_setzen(None)
    assert _frage(url + "/api/liste")[0] == 200
    # Erst nach einlass_setzen(None) liest der Dienst die Umgebung neu: hier scharf ohne Adresse, also zu.
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_CODING", "scharf")
    assert _frage(url + "/api/liste")[0] == 200
    dienst.einlass_setzen(None)
    assert _frage(url + "/api/liste")[0] == 503


def test_health_nie_durch_den_einlass(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    holen = Holen(OSError("weg"))
    _setzen("scharf", holen)

    status, _, koerper = _frage(url + "/health")
    assert status == 200 and json.loads(koerper)["status"] == "ok"
    assert _frage(url + "/health", kopf=ANGEMELDET)[0] == 200
    assert holen.aufrufe == []


def test_melden_laesst_alles_durch(laufend: Tuple[str, dienst.Aufsicht], caplog: pytest.LogCaptureFixture) -> None:
    url, _ = laufend
    holen = Holen((401, b'{"error": "unbekannt"}'))
    _setzen("melden", holen)

    with caplog.at_level(logging.WARNING, logger="zugang.einlass"):
        assert _frage(url + "/api/liste", kopf=ANGEMELDET)[0] == 200
        assert _frage(url + "/", kopf=ANGEMELDET)[0] == 200
    assert len(holen.aufrufe) == 1
    zeilen = [r.getMessage() for r in caplog.records if r.name == "zugang.einlass"]
    assert any("art=unbekannt" in z and "dienst=coding" in z and "stufe=melden" in z for z in zeilen), zeilen
    for zeile in zeilen:
        assert "vmk_" not in zeile and "geheim" not in zeile


def test_scharf_ohne_kopf(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    holen = Holen(_auskunft(["projects"]))
    _setzen("scharf", holen)

    status, koepfe, koerper = _frage(url + "/api/liste")
    assert status == 401 and json.loads(koerper) == {"error": "anmeldung_fehlt"}
    assert koepfe["Content-Type"].startswith("application/json")
    status, koepfe, koerper = _frage(url + "/")
    assert status == 401 and koepfe["Content-Type"] == "text/html; charset=utf-8"
    assert "Anmeldung fehlt" in koerper.decode("utf-8")
    assert "<script" not in koerper.decode("utf-8")
    # Alle anderen GET-Wege antworten mit JSON, auch /api/dienst.
    status, koepfe, koerper = _frage(url + "/api/dienst")
    assert status == 401 and json.loads(koerper) == {"error": "anmeldung_fehlt"}
    assert holen.aufrufe == []


def test_scharf_mit_bereich(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    holen = Holen(_auskunft(["projects"]))
    _setzen("scharf", holen)

    status, _, koerper = _frage(url + "/api/liste", kopf=ANGEMELDET)
    assert status == 200 and json.loads(koerper)["anzahl"] == 0
    status, _, koerper = _frage(url + "/", kopf=ANGEMELDET)
    assert status == 200 and b"<title>Project Space</title>" in koerper
    assert [a[:2] for a in holen.aufrufe] == [(ADRESSE, ORGANISATION)]


def test_scharf_ohne_bereich(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    _setzen("scharf", Holen(_auskunft(["ideas"])))

    status, _, koerper = _frage(url + "/api/liste", kopf=ANGEMELDET)
    assert status == 403 and json.loads(koerper) == {"error": "kein_zugang"}
    status, koepfe, koerper = _frage(url + "/seite.css", kopf=ANGEMELDET)
    assert status == 403 and koepfe["Content-Type"] == "text/html; charset=utf-8"
    assert "keinen Zugang zum Project Space" in koerper.decode("utf-8")


def test_scharf_zugang_weg(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    _setzen("scharf", Holen(OSError("weg")))

    beginn = time.monotonic()
    status, _, koerper = _frage(url + "/api/liste", kopf=ANGEMELDET)
    assert time.monotonic() - beginn < 5
    assert status == 503 and json.loads(koerper) == {"error": "zugang_nicht_pruefbar"}
    status, _, koerper = _frage(url + "/seite.js", kopf=ANGEMELDET)
    assert status == 503 and "später neu laden" in koerper.decode("utf-8")
    assert _frage(url + "/health")[0] == 200


def test_scharf_post_braucht_beides(laufend: Tuple[str, dienst.Aufsicht], monkeypatch: pytest.MonkeyPatch) -> None:
    url, aufsicht = laufend
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    _setzen("scharf", Holen(_auskunft(["projects"])))
    schluessel = {dienst.KOPF_SCHLUESSEL: SCHLUESSEL}

    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "x"}, ANGEMELDET)
    assert status == 401 and json.loads(koerper) == {"error": "schluessel_fehlt_oder_falsch"}
    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "x"}, schluessel)
    assert status == 401 and json.loads(koerper) == {"error": "anmeldung_fehlt"}
    assert pipeline.liste()["anzahl"] == 0

    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "Schreib hallo.js", "titel": "Hallo"},
                                {**ANGEMELDET, **schluessel})
    sicht = json.loads(koerper)
    assert status == 200 and sicht["angestossen"] is True
    assert aufsicht.lage()["laeuft"] == sicht["auftrag"]
    assert WERT not in koerper.decode("utf-8") and SCHLUESSEL not in koerper.decode("utf-8")


def test_scharf_post_der_seite_braucht_die_anmeldung(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    _setzen("scharf", Holen(_auskunft(["projects"])))
    port = url.rsplit(":", 1)[1]
    seite = {"Origin": f"http://127.0.0.1:{port}", dienst.KOPF_SEITE: dienst.SEITEN_ZUFALL,
             "Sec-Fetch-Site": "same-origin"}

    status, koepfe, koerper = _frage(url + "/seite/vorschau", {"auftrag": "x"}, seite)
    assert status == 401 and json.loads(koerper) == {"error": "anmeldung_fehlt"}
    assert koepfe["Content-Type"].startswith("application/json")


def test_scharf_post_der_seite_mit_anmeldung(laufend: Tuple[str, dienst.Aufsicht],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    holen = Holen(_auskunft(["projects"]))
    _setzen("scharf", holen)
    port = url.rsplit(":", 1)[1]
    seite = {"Origin": f"http://127.0.0.1:{port}", dienst.KOPF_SEITE: dienst.SEITEN_ZUFALL,
             "Sec-Fetch-Site": "same-origin"}
    aufgerufen: List[str] = []
    monkeypatch.setattr(dienst.vorschau_modul, "fuer_lauf",
                        lambda auftrag, *a, **k: aufgerufen.append(auftrag) or {"angestossen": True})

    status, _, koerper = _frage(url + "/seite/vorschau", {"auftrag": "c-einlass-0001"}, {**seite, **ANGEMELDET})
    assert status == 202 and json.loads(koerper) == {"angestossen": True}
    assert aufgerufen == ["c-einlass-0001"]
    assert [a[:2] for a in holen.aufrufe] == [(ADRESSE, ORGANISATION)]
    assert WERT not in koerper.decode("utf-8")


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_post_auftrag_mit_schreibschluessel_ohne_anmeldung(laufend: Tuple[str, dienst.Aufsicht],
                                                          monkeypatch: pytest.MonkeyPatch, stufe: str) -> None:
    """Auf melden nimmt der Dienst einen Bauauftrag mit Schreibschluessel ohne Anmeldung an wie auf aus."""
    url, aufsicht = laufend
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    _setzen(stufe, Holen((401, b'{"error": "unbekannt"}')))

    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "Schreib hallo.js", "titel": "Hallo"},
                                {dienst.KOPF_SCHLUESSEL: SCHLUESSEL})
    sicht = json.loads(koerper)
    assert status == 200 and sicht["angestossen"] is True
    assert aufsicht.lage()["laeuft"] == sicht["auftrag"]
    assert SCHLUESSEL not in koerper.decode("utf-8")


def test_scharf_ohne_einstellungen_zu(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    holen = Holen(_auskunft(["projects"]))
    _setzen("scharf", holen, adresse="", organisation="")

    status, _, koerper = _frage(url + "/api/liste", kopf=ANGEMELDET)
    assert status == 503 and json.loads(koerper) == {"error": "zugang_nicht_pruefbar"}
    assert holen.aufrufe == []
    assert _frage(url + "/health")[0] == 200


def test_zugang_direkt_none_heisst_durch() -> None:
    _setzen("scharf", Holen(_auskunft(["projects"])))
    assert dienst.zugang("/health", None, seite=False)[0] is None
    assert dienst.zugang("/api/liste", "Bearer " + WERT, seite=False) == (None, ORGANISATION)
    abgelehnt: Optional[Tuple[int, str, bytes]]
    abgelehnt, org = dienst.zugang("/api/liste", None, seite=False)
    assert abgelehnt is not None and abgelehnt[0] == 401 and org is None

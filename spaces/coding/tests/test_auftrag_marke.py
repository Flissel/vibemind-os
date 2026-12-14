"""Auftraege gehoeren der Marke, die sie angelegt hat (Welle 1a, Aufgabe 5, Fix-Runde 1).

Jeder Weg der Seite und der Dienste, der einen Auftrag liest oder aendert, nimmt die Marke der Anfrage. Ein Auftrag
einer anderen Marke antwortet genau wie ein fehlender: gleicher Status, gleicher Koerper, und nichts aendert sich.
Ohne Kennung waehlt ein Weg den neuesten Auftrag der eigenen Marke. Die Tabellen unten decken jeden Weg unter
``/api`` und ``/seite`` ab; ein neuer Weg ohne Tabelle laesst ``test_jeder_weg_steht_in_einer_tabelle`` scheitern.

Kein Erzeuger, keine Sandbox, kein Agent: die Aufsicht startet nichts, der Vibe-Coder wird nie aufgerufen. Alle
Werte sind erfunden.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pytest

from spaces.coding import custom_ablage, dienst, oberflaechen, pipeline, vorschau

HEIM = "vibemind"
MARKE = "markeb"
SCHLUESSEL = "dienst-schluessel-" + "x" * 24
EIGEN = "c-20261214-aaaa0001"
FREMD = "c-20261214-bbbb0001"


@pytest.fixture(autouse=True)
def _umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    monkeypatch.setenv("CODING_VIBE_AN", "1")
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "1")
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    monkeypatch.setenv("CODING_CUSTOM_ADRESSE", "100.64.0.1")
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    # Die Schalter, ohne die ein Weg schon vor dem Laden ablehnte: so erreicht jede Anfrage das Laden des Auftrags.
    monkeypatch.setattr(dienst.vorschau_modul, "autotest_an", lambda: True)
    monkeypatch.setattr(vorschau, "auf_vm", lambda: False)


def _anlegen(auftrag_id: str, org: Optional[str], zustand: str = pipeline.WARTET, angelegt: float = 1.0) -> str:
    """Ein Auftrag ohne Engine (kein Erzeuger, keine Dateien ausser seiner eigenen)."""
    daten: Dict[str, Any] = {
        "id": auftrag_id, "space": pipeline.SPACE, "agent": pipeline.AGENT, "aufgabe": "Baue eine Leseliste.",
        "herkunft": "test", "titel": f"Titel {auftrag_id}", "stufe": "annahme", "zustand": zustand,
        "angelegt": angelegt, "ergebnis": {"dateien": []} if zustand == pipeline.FERTIG else None,
        "zielordner": str(pipeline.arbeitswurzel() / auftrag_id),
        "stufen": {name: {"zustand": pipeline.WARTET} for name in pipeline.STUFEN},
    }
    if org is not None:
        daten["org"] = org
    (pipeline.arbeitswurzel() / auftrag_id).mkdir(parents=True, exist_ok=True)
    (pipeline.auftragsordner() / f"{auftrag_id}.json").write_text(json.dumps(daten), encoding="utf-8")
    return auftrag_id


def _datei(auftrag_id: str) -> Path:
    return pipeline.auftragsordner() / f"{auftrag_id}.json"


class _Aufrufer:
    """Der Vibe-Coder darf in diesen Tests nie gefragt werden."""

    def __call__(self, *_a: Any) -> str:
        pytest.fail("der Vibe-Coder darf nicht laufen")


def _rufen(methode: str, weg: str, angaben: Dict[str, Any], org: str,
           aufsicht: Optional[dienst.Aufsicht] = None) -> Tuple[int, Any]:
    """Ein Weg, wie der Dienst ihn nach dem Einlass aufruft (die Marke kommt dort aus ``zugang``)."""
    if methode == "GET":
        antwort = dienst.lesen(weg + ("?" + urllib.parse.urlencode(angaben) if angaben else ""), org)
    elif weg.startswith(dienst.SEITE_PFAD):
        antwort = dienst.seite_schreiben(weg, json.dumps(angaben).encode(), aufrufer=_Aufrufer, org=org)
    else:
        antwort = dienst.schreiben(weg, json.dumps(angaben).encode(), SCHLUESSEL,
                                   aufsicht or dienst.Aufsicht(befehl=lambda a: pytest.fail("kein Erzeuger")), org)
    status, art, koerper = antwort
    return status, json.loads(koerper) if "json" in art else koerper


# --- Weg mit Kennung: ein fremder Auftrag ist ein fehlender -----------------------------------------------

# (Methode, Weg, Angaben); "{auftrag}" steht fuer die Kennung.
FREMDE_WEGE = [
    ("GET", "/api/stand", {"auftrag": "{auftrag}"}),
    ("GET", "/api/ergebnis", {"auftrag": "{auftrag}"}),
    ("GET", "/api/protokoll", {"auftrag": "{auftrag}"}),
    ("GET", "/api/aufgaben", {"auftrag": "{auftrag}"}),
    ("GET", "/api/pruefung", {"auftrag": "{auftrag}"}),
    ("GET", "/api/pruefung/bild", {"auftrag": "{auftrag}", "runde": "1", "datei": "1.png"}),
    ("GET", "/api/vibe/verlauf", {"auftrag": "{auftrag}"}),
    ("POST", "/api/abbrechen", {"auftrag": "{auftrag}"}),
    ("POST", "/api/pruefung/nachholen", {"auftrag": "{auftrag}"}),
    ("POST", "/seite/vibe/zug", {"auftrag": "{auftrag}", "satz": "Mach den Knopf blau."}),
    ("POST", "/seite/vibe/rueckgaengig", {"auftrag": "{auftrag}", "commit": "a" * 40}),
    ("POST", "/seite/vorschau", {"auftrag": "{auftrag}"}),
    ("POST", "/seite/custom/befoerdern", {"auftrag": "{auftrag}"}),
]


def _mit(angaben: Dict[str, Any], auftrag_id: str) -> Dict[str, Any]:
    return {k: (auftrag_id if v == "{auftrag}" else v) for k, v in angaben.items()}


@pytest.mark.parametrize("eigen, fremd", [(HEIM, MARKE), (MARKE, HEIM)])
@pytest.mark.parametrize("methode, weg, angaben", FREMDE_WEGE, ids=[f"{m} {w}" for m, w, _ in FREMDE_WEGE])
def test_fremder_auftrag_antwortet_wie_ein_fehlender(methode: str, weg: str, angaben: Dict[str, Any],
                                                     eigen: str, fremd: str) -> None:
    """Die Marke ``fremd`` fragt nach dem Auftrag von ``eigen``: dieselbe Antwort wie fuer einen Auftrag, den es nicht
    gibt, und die Datei bleibt Byte fuer Byte. Die eigene Marke bekommt eine andere Antwort (der Weg ist nicht leer)."""
    _anlegen(EIGEN, eigen)
    _anlegen(FREMD, fremd)              # die fragende Marke hat selbst einen Auftrag
    vorher = _datei(EIGEN).read_bytes()
    antwort_fremd = _rufen(methode, weg, _mit(angaben, EIGEN), fremd)
    assert _datei(EIGEN).read_bytes() == vorher
    antwort_eigen = _rufen(methode, weg, _mit(angaben, EIGEN), eigen)
    _datei(EIGEN).unlink()
    antwort_fehlt = _rufen(methode, weg, _mit(angaben, EIGEN), eigen)
    assert antwort_fremd == antwort_fehlt
    assert antwort_fremd[0] == 404
    assert antwort_eigen != antwort_fehlt


def test_auftrag_ohne_org_gehoert_vibemind_und_ungueltige_org_niemandem() -> None:
    _anlegen(EIGEN, None)
    _anlegen(FREMD, "Marke B")
    assert _rufen("GET", "/api/stand", {"auftrag": EIGEN}, HEIM)[0] == 200
    assert _rufen("GET", "/api/stand", {"auftrag": EIGEN}, MARKE)[0] == 404
    for org in (HEIM, MARKE):
        assert _rufen("GET", "/api/stand", {"auftrag": FREMD}, org)[0] == 404
        assert FREMD not in json.dumps(_rufen("GET", "/api/liste", {}, org)[1])


# --- Weg ohne Kennung: der neueste Auftrag der eigenen Marke -------------------------------------------

NEUESTE_WEGE = ("/api/liste", "/api/stand", "/api/ergebnis", "/api/protokoll", "/api/aufgaben", "/api/vibe/verlauf",
                "/api/abbrechen")


def test_ohne_kennung_nur_der_neueste_der_eigenen_marke() -> None:
    _anlegen("c-20261214-aaaa0010", HEIM, pipeline.FERTIG, angelegt=1.0)
    _anlegen("c-20261214-aaaa0020", HEIM, pipeline.WARTET, angelegt=2.0)
    _anlegen("c-20261214-bbbb0030", MARKE, pipeline.FERTIG, angelegt=3.0)
    _anlegen("c-20261214-bbbb0040", MARKE, pipeline.WARTET, angelegt=4.0)
    status, liste = _rufen("GET", "/api/liste", {}, HEIM)
    assert status == 200 and [a["auftrag"] for a in liste["auftraege"]] == ["c-20261214-aaaa0020", "c-20261214-aaaa0010"]
    assert liste["anzahl"] == 2
    assert _rufen("GET", "/api/stand", {}, HEIM)[1]["auftrag"] == "c-20261214-aaaa0020"
    assert _rufen("GET", "/api/ergebnis", {}, HEIM)[1]["auftrag"] == "c-20261214-aaaa0010"
    assert _rufen("GET", "/api/protokoll", {}, HEIM)[1]["auftrag"] == "c-20261214-aaaa0020"
    assert _rufen("GET", "/api/aufgaben", {}, HEIM)[1]["auftrag"] == "c-20261214-aaaa0020"
    assert _rufen("GET", "/api/vibe/verlauf", {}, HEIM)[1]["auftrag"] == "c-20261214-aaaa0020"
    status, gestoppt = _rufen("POST", "/api/abbrechen", {}, HEIM)
    assert status == 200 and gestoppt["auftrag"] == "c-20261214-aaaa0020"
    assert pipeline._laden("c-20261214-bbbb0040")["zustand"] == pipeline.WARTET   # der fremde bleibt
    status, liste = _rufen("GET", "/api/liste", {}, MARKE)
    assert [a["auftrag"] for a in liste["auftraege"]] == ["c-20261214-bbbb0040", "c-20261214-bbbb0030"]


def test_ohne_eigenen_auftrag_ist_nichts_da() -> None:
    _anlegen(FREMD, MARKE, pipeline.FERTIG)
    assert _rufen("GET", "/api/liste", {}, HEIM)[1] == {"anzahl": 0, "auftraege": []}
    for weg in ("/api/stand", "/api/ergebnis", "/api/protokoll", "/api/aufgaben", "/api/vibe/verlauf"):
        assert _rufen("GET", weg, {}, HEIM) == (404, {"error": "Es gibt keinen passenden Auftrag"}), weg


# --- Anlegen: der neue Auftrag gehoert der Marke der Anfrage ----------------------------------------------

ANLEGEN_WEGE = ("/api/auftrag",)


class _Anstoss:
    """Statt der Aufsicht: nimmt den Auftrag nicht an (es startet kein Erzeuger)."""

    def anstoss(self, auftrag: Dict[str, Any]) -> bool:
        return False


@pytest.mark.parametrize("org", [HEIM, MARKE])
def test_neuer_auftrag_gehoert_der_marke_der_anfrage(org: str) -> None:
    status, sicht = _rufen("POST", "/api/auftrag", {"aufgabe": "Baue eine Leseliste."}, org, aufsicht=_Anstoss())
    assert status == 200
    gespeichert = json.loads(_datei(sicht["auftrag"]).read_text(encoding="utf-8"))
    assert gespeichert["org"] == org
    andere = MARKE if org == HEIM else HEIM
    assert _rufen("GET", "/api/stand", {"auftrag": sicht["auftrag"]}, andere)[0] == 404
    assert _rufen("GET", "/api/stand", {"auftrag": sicht["auftrag"]}, org)[0] == 200


def test_pipeline_ohne_org_legt_fuer_vibemind_an_und_lehnt_ungueltige_ab() -> None:
    sicht = pipeline.auftrag_starten(aufgabe="Baue eine Leseliste.")
    assert pipeline.org_von(pipeline._laden(sicht["auftrag"])) == HEIM
    with pytest.raises(pipeline.PipelineFehler, match="Marke"):
        pipeline.auftrag_starten(aufgabe="Baue eine Leseliste.", org="Marke B")
    assert len(pipeline._alle()) == 1


# --- Die geteilte Sandbox: kein Auftrag einer anderen Marke --------------------------------------------

def test_oberflaechen_nennen_keinen_fremden_auftrag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Sandbox ist fuer alle Marken dieselbe. Liegt darin die App einer anderen Marke, sieht die Anfrage weder
    Kennung noch Titel, nur die Karte wie fuer eine fremde App."""
    _anlegen(FREMD, MARKE, pipeline.FERTIG)
    ordner = str(pipeline.arbeitswurzel() / FREMD)
    monkeypatch.setattr(oberflaechen, "antwortet", lambda *_a, **_k: True)
    monkeypatch.setattr(vorschau, "lage", lambda: {"laeuft": True, "gesund": "healthy", "ordner": ordner,
                                                   "auftrag": FREMD})
    status, eigen = _rufen("GET", "/api/oberflaechen", {}, MARKE)
    assert status == 200 and eigen[0]["laeuft"] is True and eigen[0]["auftrag"]["id"] == FREMD
    status, fremd = _rufen("GET", "/api/oberflaechen", {}, HEIM)
    assert status == 200 and fremd[0]["laeuft"] is False and fremd[0]["auftrag"] is None
    assert FREMD not in json.dumps(fremd) and f"Titel {FREMD}" not in json.dumps(fremd, ensure_ascii=False)


# --- Vollstaendigkeit -------------------------------------------------------------------------------------

# Wege ohne Auftrag; jeder mit Grund und Ort seines Tests.
OHNE_AUFTRAG = {
    "/api/dienst": "nur Start-Kennung und Stand der Seite, keine Daten einer Marke",
    "/api/oberflaechen": "geteilte Sandbox, test_oberflaechen_nennen_keinen_fremden_auftrag",
    "/api/custom": "Liste der eigenen Spaces je Marke, test_custom_marke",
    "/seite/custom/entfernen": "Kennung eines Space, nicht eines Auftrags, test_custom_marke",
}


def _wege_des_dienstes() -> set[str]:
    """Jeder Weg unter /api und /seite, den ``dienst.py`` unterscheidet (``weg == ...`` und ``weg in (...)``)."""
    quelle = Path(dienst.__file__).read_text(encoding="utf-8")
    wege: set[str] = set()
    for zeile in quelle.splitlines():
        if re.search(r"\bweg (==|in) ", zeile):
            wege.update(re.findall(r'"(/(?:api|seite)/[a-z_/]+)"', zeile))
    return wege


def test_jeder_weg_steht_in_einer_tabelle() -> None:
    in_tabellen = ({w for _, w, _ in FREMDE_WEGE} | set(NEUESTE_WEGE) | set(ANLEGEN_WEGE) | set(OHNE_AUFTRAG))
    wege = _wege_des_dienstes()
    assert len(wege) >= 18                      # die Suche selbst findet die Wege
    assert wege - in_tabellen == set()          # kein Weg ohne Tabelle
    assert in_tabellen - wege == set()          # keine Tabelle fuer einen Weg, den es nicht mehr gibt


def test_kein_custom_eintrag_aendert_sich_durch_fremde_wege(tmp_path: Path) -> None:
    """Befoerdern eines fremden Auftrags schreibt nichts in die Liste der eigenen Spaces."""
    _anlegen(EIGEN, HEIM, pipeline.FERTIG)
    custom_ablage.setzen("leseliste", titel="L", port=6201, zustand="gescheitert", org=HEIM, satz="x")
    vorher = (tmp_path / "custom-spaces.json").read_bytes()
    assert _rufen("POST", "/seite/custom/befoerdern", {"auftrag": EIGEN}, MARKE) == (
        404, {"error": "custom", "satz": f"Auftrag {EIGEN} gibt es nicht"})
    assert (tmp_path / "custom-spaces.json").read_bytes() == vorher

"""Ablauf Befoerdern und Entfernen eines Custom Space: alles nachgemacht, kein Gitea, keine VM, kein Docker."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

from spaces.coding import abnahme, custom_ablage, custom_gitea, custom_laufzeit, custom_space, engine_huelle, pipeline

ID = "c-custom-0001"


def _auftrag_schreiben(tmp_path: Path, **aenderung: Any) -> str:
    projekt = pipeline.arbeitswurzel() / ID
    out = projekt / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / engine_huelle.STATUS_DATEI).write_bytes(b'{"status": "completed"}')
    (projekt / "tasks").mkdir(exist_ok=True)
    (projekt / "tasks" / "e1-tasks.json").write_text(json.dumps({"tasks": [
        {"type": "build", "status": "completed"}, {"type": "verify", "status": "completed"}]}), encoding="utf-8")
    daten: Dict[str, Any] = {
        "id": ID, "art": "engine", "titel": "Notizen", "herkunft": "test", "angelegt": 1.0, "zustand": pipeline.FERTIG,
        "stufe": "abschluss", "projektordner": str(projekt), "zielordner": str(out),
        "pakete": [{"paket": "P1", "titel": "Anlegen", "epic": "E1"}],
        "abnahme_noetig": True, "abnahme": abnahme.urteil([], "gruen", [], "space-form"),
        "form": "space", "space_kennung": "notizen",
        "pruefung": {"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""},
    }
    daten.update(aenderung)
    pipeline.auftragsordner().mkdir(parents=True, exist_ok=True)
    (pipeline.auftragsordner() / f"{ID}.json").write_text(json.dumps(daten), encoding="utf-8")
    return ID


@pytest.fixture(autouse=True)
def _umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    monkeypatch.setenv("CODING_CUSTOM_ADRESSE", "100.64.0.1")
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))


@pytest.fixture
def auftrag(tmp_path: Path) -> str:
    return _auftrag_schreiben(tmp_path)


@pytest.fixture
def auftrag_mit(tmp_path: Path) -> Callable[..., str]:
    def schreiben(**aenderung: Any) -> str:
        return _auftrag_schreiben(tmp_path, **aenderung)
    return schreiben


class _Schritte:
    """Zeichnet die Aufrufe auf; ``scheitert`` nennt den Schritt, der misslingen soll."""

    def __init__(self) -> None:
        self.gesehen: List[str] = []
        self.argumente: Dict[str, Any] = {}
        self.scheitert: Optional[str] = None
        self.entfernen_scheitert = False
        self.unerwartet = False
        self.marke = "v1"

    def _schritt(self, name: str, *args: Any) -> None:
        self.gesehen.append(name)
        self.argumente[name] = args
        if self.scheitert == name:
            if self.unerwartet:
                raise KeyError("x")
            if name == "hochladen":
                raise custom_gitea.GiteaFehler("Gitea hat das Hochladen abgelehnt.")
            raise custom_laufzeit.LaufzeitFehler(f"Der Schritt {name} ging nicht.")

    def repo_sichern(self, kennung: str, titel: str) -> None:
        self._schritt("repo_sichern", kennung, titel)

    def naechste_marke(self, kennung: str) -> str:
        self._schritt("naechste_marke", kennung)
        return self.marke

    def hochladen(self, ziel: Path, kennung: str, marke: str, auftrag_id: str) -> str:
        self._schritt("hochladen", ziel, kennung, marke, auftrag_id)
        return "abc123"

    def bauen(self, ziel: Path, kennung: str, marke: str) -> None:
        self._schritt("bauen", ziel, kennung, marke)

    def starten(self, kennung: str, marke: str, adresse: str, port: int) -> None:
        self._schritt("starten", kennung, marke, adresse, port)

    def antwortet(self, adresse: str, port: int) -> Optional[str]:
        self._schritt("antwortet", adresse, port)
        return None

    def entfernen(self, kennung: str) -> None:
        self.gesehen.append("entfernen")
        if self.entfernen_scheitert:
            raise custom_laufzeit.LaufzeitFehler("Das Entfernen des Containers ging nicht.")


@pytest.fixture
def schritte() -> _Schritte:
    return _Schritte()


def test_der_fixture_auftrag_zeigt_fertig(auftrag: str) -> None:
    sicht = pipeline.stand(auftrag)
    assert sicht["zustand"] == "fertig" and sicht["form"] == "space" and sicht["space_kennung"] == "notizen"
    assert custom_space.befoerderbar(sicht) is None


def test_befoerderbar_wirft_bei_fehlenden_schluesseln_nicht() -> None:
    assert isinstance(custom_space.befoerderbar({}), str)


def test_gruener_weg_endet_laufend_mit_url_und_marke(auftrag, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["url"] == "http://100.64.0.1:6201/" and eintrag["marke"] == "v1"
    assert schritte.gesehen == ["repo_sichern", "naechste_marke", "hochladen", "bauen", "starten", "antwortet"]
    assert custom_ablage.fuer_app(custom_ablage.lesen())[0]["id"] == "custom-notizen"
    assert eintrag["zeit"] > 0 and eintrag["auftrag"] == auftrag and eintrag["titel"] == "Notizen"
    assert schritte.argumente["starten"] == ("notizen", "v1", "100.64.0.1", 6201)
    assert schritte.argumente["hochladen"][3] == auftrag
    assert Path(schritte.argumente["bauen"][0]) == Path(pipeline._laden(auftrag)["zielordner"])


@pytest.mark.parametrize("schritt", ["hochladen", "bauen", "starten", "antwortet"])
def test_scheitert_ein_schritt_ist_der_platz_wieder_frei_und_der_container_weg(auftrag, schritte, schritt) -> None:
    schritte.scheitert = schritt
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"]
    assert schritte.gesehen[-1] == "entfernen" and custom_ablage.freier_port(custom_ablage.lesen()) == 6201
    assert custom_ablage.fuer_app(custom_ablage.lesen()) == []


def test_antwortet_nicht_nennt_den_satz_des_schritts(auftrag, schritte, monkeypatch) -> None:
    monkeypatch.setattr(schritte, "antwortet", lambda a, p: schritte.gesehen.append("antwortet") or "Keine Antwort von /health.")
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"] == "Keine Antwort von /health."


def test_satz_ist_der_text_der_ausnahme(auftrag, schritte) -> None:
    schritte.scheitert = "hochladen"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["satz"] == "Gitea hat das Hochladen abgelehnt."


def test_unerwartete_ausnahme_hat_den_satz_mit_dem_typ(auftrag, schritte) -> None:
    schritte.scheitert, schritte.unerwartet = "bauen", True
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"] == "Die Beförderung brach ab (KeyError)."
    assert schritte.gesehen[-1] == "entfernen"


def test_scheitert_auch_das_aufraeumen_bleibt_der_eintrag_gescheitert(auftrag, schritte) -> None:
    schritte.scheitert, schritte.entfernen_scheitert = "starten", True
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"] == "Der Schritt starten ging nicht."


def test_gescheiterter_eintrag_behaelt_den_port_zur_anzeige(auftrag, schritte) -> None:
    schritte.scheitert = "bauen"
    assert custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)["port"] == 6201


def test_zwei_klicks_starten_nur_eine_befoerderung(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert", auftrag=auftrag)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "wird_befoerdert" and schritte.gesehen == []


def test_waehrend_des_entfernens_startet_keine_befoerderung(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_entfernt")
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "wird_entfernt" and schritte.gesehen == []


def test_vierter_space_wird_abgelehnt_bevor_etwas_passiert(auftrag, schritte) -> None:
    for n, k in enumerate(("a_space", "b_space", "c_space")):
        custom_ablage.setzen(k, titel=k, port=custom_ablage.PORTS[n], zustand="laeuft")
    with pytest.raises(custom_space.CustomFehler, match="schon 3 eigene Spaces"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []
    assert custom_ablage.eintrag("notizen") is None


@pytest.mark.parametrize("aenderung,teil", [
    ({"form": None}, "Space-Form"), ({"abnahme": {"zustand": "ungeprueft"}}, "Abnahme"),
    ({"pruefung": {"zustand": "nicht_geprueft", "code_geaendert": True}}, "App-Test"),
    ({"pruefung": {"zustand": "gescheitert"}}, "App-Test"), ({"pruefung": {"zustand": "in_pruefung"}}, "läuft")])
def test_nicht_befoerderbar(auftrag_mit, schritte, aenderung, teil) -> None:
    with pytest.raises(custom_space.CustomFehler, match=teil):
        custom_space.befoerdern(auftrag_mit(**aenderung), im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_auftrag_ohne_pruefung_ist_befoerderbar(auftrag_mit, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag_mit(pruefung=None), im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft"


def test_unbekannter_auftrag(schritte) -> None:
    with pytest.raises(custom_space.CustomFehler):
        custom_space.befoerdern("c-gibt-es-nicht", im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


@pytest.mark.parametrize("adresse", [None, "", "keine-adresse", "999.1.1.1", "::1"])
def test_adresse_fehlt_oder_ist_keine_ipv4(auftrag, schritte, monkeypatch, adresse) -> None:
    if adresse is None:
        monkeypatch.delenv("CODING_CUSTOM_ADRESSE")
    else:
        monkeypatch.setenv("CODING_CUSTOM_ADRESSE", adresse)
    with pytest.raises(custom_space.CustomFehler, match="Die Adresse der VM für eigene Spaces ist nicht eingestellt."):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == [] and custom_ablage.lesen() == []


def test_neue_fassung_behaelt_den_port(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6202, zustand="laeuft", marke="v1", auftrag="c-alt")
    schritte.marke = "v2"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["port"] == 6202 and eintrag["marke"] == "v2" and eintrag["zustand"] == "laeuft"
    assert eintrag["url"] == "http://100.64.0.1:6202/"


def test_hintergrund_gibt_sofort_den_belegten_platz_zurueck_und_endet_laufend(auftrag, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=True, schritte=schritte)
    assert eintrag["zustand"] == "wird_befoerdert" and eintrag["port"] == 6201
    assert "_faden" not in eintrag and "_faden" not in (custom_ablage.eintrag("notizen") or {})
    faden = custom_space.faden("notizen")
    assert faden is not None and faden.daemon and faden.name == "custom-notizen"
    faden.join(timeout=10)
    assert not faden.is_alive()
    assert custom_ablage.eintrag("notizen")["zustand"] == "laeuft"


def test_entfernen_nimmt_den_space_aus_der_app_und_laesst_die_daten(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None and schritte.gesehen[-1] == "entfernen"
    with pytest.raises(custom_space.CustomFehler, match="gibt es nicht"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)


def test_entfernen_unbekannt_hat_den_satz(schritte) -> None:
    with pytest.raises(custom_space.CustomFehler, match="^Den Space notizen gibt es nicht.$"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)


def test_entfernen_scheitert_der_eintrag_geht_zurueck(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    schritte.entfernen_scheitert = True
    with pytest.raises(custom_space.CustomFehler, match="Das Entfernen des Containers ging nicht."):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert e is not None and e["zustand"] == "laeuft" and e["satz"] == "Das Entfernen des Containers ging nicht."


def test_entfernen_im_hintergrund(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    eintrag = custom_space.entfernen("notizen", im_hintergrund=True, schritte=schritte)
    assert eintrag["zustand"] == "wird_entfernt"
    faden = custom_space.faden("notizen")
    assert faden is not None
    faden.join(timeout=10)
    assert custom_ablage.eintrag("notizen") is None


def test_liste_gibt_die_eintraege(auftrag, schritte) -> None:
    assert custom_space.liste() == []
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert [e["kennung"] for e in custom_space.liste()] == ["notizen"]


def test_schalter_aus(auftrag, schritte, monkeypatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN")
    with pytest.raises(custom_space.CustomFehler, match="noch nicht eingeschaltet"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_schalter_aus_gilt_auch_fuer_entfernen(schritte, monkeypatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN")
    with pytest.raises(custom_space.CustomFehler, match="noch nicht eingeschaltet"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)

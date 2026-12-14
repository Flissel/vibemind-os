"""Ablauf Befoerdern und Entfernen eines Custom Space: alles nachgemacht, kein Gitea, keine VM, kein Docker."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

from spaces.coding import abnahme, custom_ablage, custom_gitea, custom_laufzeit, custom_space, engine_huelle, pipeline, space_form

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
        self.reihe: List[str] = []
        self.anbinden_fehler: Optional[BaseException] = None
        self.abbinden_fehler: Optional[BaseException] = None
        self.gehirn_antwort: Dict[str, Any] = {"frei": True, "treffer": 4, "faelle": 4, "gegen_treffer": 0,
                                               "satz": "Das Gehirn kennt den Space."}
        self.gehirn_ausnahme = False
        self.gehirn_entfernen_grund: Optional[str] = None
        self.gehirn_entfernen_ausnahme = False
        self.agent_beim_aufnehmen: Any = None
        self.bereiche: List[Any] = []   # Zugangsdienst: eigene Liste, die alten Reihenfolgen bleiben unberuehrt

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
        self.reihe.append("entfernen")
        if self.entfernen_scheitert:
            raise custom_laufzeit.LaufzeitFehler("Das Entfernen des Containers ging nicht.")

    # OpenFang und Gehirn: eigene Liste ``reihe``, damit die Reihenfolge der alten Schritte unberuehrt bleibt.
    def anbinden(self, kennung: str, titel: str, url: str, vorschau: Dict[str, Any]) -> Dict[str, Any]:
        self.reihe.append("anbinden")
        self.argumente["anbinden"] = (kennung, titel, url, vorschau)
        if self.anbinden_fehler is not None:
            raise self.anbinden_fehler
        return {"integration": f"custom-{kennung}", "agent": f"space-{kennung}", "agent_id": "a1b2"}

    def abbinden(self, kennung: str) -> None:
        self.reihe.append("abbinden")
        if self.abbinden_fehler is not None:
            raise self.abbinden_fehler

    def gehirn_aufnehmen(self, kennung: str) -> Dict[str, Any]:
        self.reihe.append("gehirn_aufnehmen")
        # das Gehirn liest die Zusatzdatei: der Agent muss dann schon drinstehen
        self.agent_beim_aufnehmen = (custom_ablage.eintrag(kennung) or {}).get("agent")
        if self.gehirn_ausnahme:
            raise RuntimeError("boom")
        return self.gehirn_antwort

    def gehirn_entfernen(self, kennung: str) -> Optional[str]:
        self.reihe.append("gehirn_entfernen")
        if self.gehirn_entfernen_ausnahme:
            raise RuntimeError("boom")
        return self.gehirn_entfernen_grund

    def bereich_aufnehmen(self, org: str, app_id: str) -> bool:
        self.bereiche.append(("aufnehmen", org, app_id))
        return True

    def bereich_entfernen(self, org: str, app_id: str) -> bool:
        self.bereiche.append(("entfernen", org, app_id))
        return True


@pytest.fixture
def schritte() -> _Schritte:
    return _Schritte()


def test_der_fixture_auftrag_zeigt_fertig(auftrag: str) -> None:
    sicht = pipeline.stand(auftrag)
    assert sicht["zustand"] == "fertig" and sicht["form"] == "space" and sicht["space_kennung"] == "notizen"
    assert custom_space.befoerderbar(sicht) is None


def test_befoerderbar_wirft_bei_fehlenden_schluesseln_nicht() -> None:
    assert isinstance(custom_space.befoerderbar({}), str)


def test_kennung_mit_zeilenumbruch_ist_nicht_befoerderbar(auftrag) -> None:
    sicht = dict(pipeline.stand(auftrag), space_kennung="notizen\n")
    assert "Kennung" in str(custom_space.befoerderbar(sicht))


@pytest.mark.parametrize("kennung", ["notizen_", "meine__notizen", "a__"])
def test_kennung_ohne_gueltigen_abbildnamen_wird_vor_dem_platz_abgelehnt(auftrag_mit, schritte, kennung) -> None:
    """Wie ``custom_laufzeit._kennung``: kein Unterstrich am Ende und kein doppelter, sonst scheitert es erst auf
    der VM - nachdem schon ein Platz belegt ist."""
    with pytest.raises(custom_space.CustomFehler, match="Kennung"):
        custom_space.befoerdern(auftrag_mit(space_kennung=kennung), im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == [] and custom_ablage.lesen() == []
    assert space_form.kennung_fuer_abbild(kennung) is False
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit._kennung(kennung)


def test_gruener_weg_endet_laufend_mit_url_und_marke(auftrag, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["url"] == "http://100.64.0.1:6201/" and eintrag["marke"] == "v1"
    assert schritte.gesehen == ["repo_sichern", "naechste_marke", "hochladen", "bauen", "starten", "antwortet"]
    assert custom_ablage.fuer_app(custom_ablage.lesen())[0]["id"] == "custom-notizen"
    assert eintrag["zeit"] > 0 and eintrag["auftrag"] == auftrag and eintrag["titel"] == "Notizen"
    assert schritte.argumente["starten"] == ("notizen", "v1", "100.64.0.1", 6201)
    assert schritte.argumente["hochladen"][3] == auftrag
    # Hochladen und Bauen sehen denselben Schnappschuss, nicht den Zielordner selbst (F2b).
    assert Path(schritte.argumente["bauen"][0]) == Path(schritte.argumente["hochladen"][0])
    assert Path(schritte.argumente["bauen"][0]) != Path(pipeline._laden(auftrag)["zielordner"])


@pytest.mark.parametrize("schritt", ["repo_sichern", "naechste_marke", "hochladen", "bauen", "starten", "antwortet"])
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
    with custom_space.als_laufend("notizen"):   # ohne Faden-Marke gaelte der Eintrag als verwaist
        eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "wird_befoerdert" and schritte.gesehen == []


def test_waehrend_des_entfernens_startet_keine_befoerderung(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_entfernt")
    with custom_space.als_laufend("notizen"):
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


def test_auftrag_ohne_pruefung_ist_nicht_befoerderbar(auftrag_mit, schritte) -> None:
    with pytest.raises(custom_space.CustomFehler, match="App-Test"):
        custom_space.befoerdern(auftrag_mit(pruefung=None), im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == [] and custom_ablage.eintrag("notizen") is None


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


def test_entfernen_scheitert_der_eintrag_ist_gescheitert_ohne_url(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    schritte.entfernen_scheitert = True
    with pytest.raises(custom_space.CustomFehler, match="Das Entfernen des Containers ging nicht."):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert e is not None and e["zustand"] == "gescheitert" and e["satz"] == "Das Entfernen des Containers ging nicht."
    assert not e.get("url") and custom_ablage.fuer_app(custom_ablage.lesen()) == []
    schritte.entfernen_scheitert = False   # noch einmal versuchen loescht den Eintrag
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None


def test_entfernen_im_hintergrund(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    eintrag = custom_space.entfernen("notizen", im_hintergrund=True, schritte=schritte)
    assert eintrag["zustand"] == "wird_entfernt"
    faden = custom_space.faden("notizen")
    assert faden is not None
    faden.join(timeout=10)
    assert custom_ablage.eintrag("notizen") is None


def test_liste_gibt_die_eintraege(auftrag, schritte) -> None:
    assert custom_space.liste("vibemind") == []
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert [e["kennung"] for e in custom_space.liste("vibemind")] == ["notizen"]


def test_schalter_aus(auftrag, schritte, monkeypatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN")
    with pytest.raises(custom_space.CustomFehler, match="noch nicht eingeschaltet"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_schalter_aus_gilt_auch_fuer_entfernen(schritte, monkeypatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN")
    with pytest.raises(custom_space.CustomFehler, match="noch nicht eingeschaltet"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)


# --- Nachbesserung nach der Pruefung ------------------------------------------------------------

def _laufend(port: int = 6202, marke: str = "v1") -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=port, zustand="laeuft", marke=marke, auftrag="c-alt",
                         url=f"http://100.64.0.1:{port}/")


def test_verwaiste_befoerderung_wird_geschlossen(auftrag) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert", url="http://x/")
    custom_ablage.setzen("zweiter", titel="Z", port=6202, zustand="wird_entfernt", url="http://y/")
    assert sorted(custom_space.verwaiste_schliessen()) == ["notizen", "zweiter"]
    a, b = custom_ablage.eintrag("notizen"), custom_ablage.eintrag("zweiter")
    assert a["zustand"] == "gescheitert" and a["satz"] == "Der Dienst wurde während der Beförderung neu gestartet."
    assert b["zustand"] == "gescheitert" and b["satz"] == "Der Dienst wurde während des Entfernens neu gestartet."
    assert not a.get("url") and not b.get("url")
    # Ein Container kann noch stehen: beide Plaetze bleiben belegt, bis "Space entfernen" es bestaetigt (F3).
    assert a["aufraeumen_offen"] is True and b["aufraeumen_offen"] is True
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6203


def test_lebender_faden_wird_nicht_geschlossen(auftrag) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    with custom_space.als_laufend("notizen"):
        assert custom_space.verwaiste_schliessen() == []
    assert custom_ablage.eintrag("notizen")["zustand"] == "wird_befoerdert"


def test_verwaiste_neue_fassung_laesst_laeuft_stehen(auftrag) -> None:
    _laufend()
    custom_ablage.setzen("notizen", neue_fassung="wird_befoerdert")
    assert custom_space.verwaiste_schliessen() == ["notizen"]
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "laeuft" and not e.get("neue_fassung") and e["url"] == "http://100.64.0.1:6202/"
    assert e["satz"] == "Der Dienst wurde während der Beförderung neu gestartet."


def test_befoerdern_schliesst_den_verwaisten_eintrag_zuerst(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and schritte.gesehen[0] == "repo_sichern"


def test_entfernen_schliesst_den_verwaisten_eintrag_und_entfernt(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_entfernt")
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None and schritte.gesehen == ["entfernen"]


def test_neue_fassung_haelt_laeuft_und_alte_marke_waehrend_des_laufs(auftrag, schritte) -> None:
    _laufend()
    schritte.marke = "v2"
    zwischen: List[Dict[str, Any]] = []
    echt = schritte.bauen
    schritte.bauen = lambda *a: (zwischen.append(dict(custom_ablage.eintrag("notizen"))), echt(*a))[1]  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert zwischen[0]["zustand"] == "laeuft" and zwischen[0]["neue_fassung"] == "wird_befoerdert"
    assert zwischen[0]["marke"] == "v1" and zwischen[0]["url"] == "http://100.64.0.1:6202/"
    assert eintrag["marke"] == "v2" and eintrag["zustand"] == "laeuft" and not eintrag.get("neue_fassung")
    assert "entfernen" not in schritte.gesehen


def test_neue_fassung_in_arbeit_zaehlt_als_in_arbeit(auftrag, schritte) -> None:
    _laufend()
    custom_ablage.setzen("notizen", neue_fassung="wird_befoerdert")
    with custom_space.als_laufend("notizen"):
        eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
        with pytest.raises(custom_space.CustomFehler, match="wird gerade befördert"):
            custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == [] and eintrag["neue_fassung"] == "wird_befoerdert"


@pytest.mark.parametrize("schritt", ["repo_sichern", "naechste_marke", "hochladen", "bauen"])
def test_neue_fassung_scheitert_vor_starten_die_alte_laeuft_weiter(auftrag, schritte, schritt) -> None:
    _laufend()
    schritte.scheitert = schritt
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v1" and eintrag["url"] == "http://100.64.0.1:6202/"
    assert not eintrag.get("neue_fassung")
    assert eintrag["satz"].startswith("Die neue Fassung ließ sich nicht befördern: ")
    assert eintrag["satz"].endswith(" Die bisherige Fassung läuft weiter.")
    assert "entfernen" not in schritte.gesehen and "starten" not in schritte.gesehen
    assert len(custom_ablage.fuer_app(custom_ablage.lesen())) == 1


def test_gelungene_befoerderung_leert_den_satz(auftrag, schritte) -> None:
    _laufend()
    custom_ablage.setzen("notizen", satz="Die neue Fassung ließ sich nicht befördern: x Die bisherige Fassung läuft weiter.")
    schritte.marke = "v2"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v2" and eintrag["satz"] == ""


def test_neue_fassung_scheitert_beim_satz_schreiben_vor_starten(auftrag, schritte, monkeypatch) -> None:
    _laufend()
    echt = custom_ablage.setzen

    def setzen(kennung: str, **felder: Any) -> Dict[str, Any]:
        if felder.get("satz") == custom_space.SATZ_BAUEN:
            raise OSError("voll")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v1" and "entfernen" not in schritte.gesehen
    assert eintrag["satz"].endswith("(OSError). Die bisherige Fassung läuft weiter.")


def test_neue_fassung_scheitert_in_starten_die_alte_wird_wieder_gestartet(auftrag, schritte) -> None:
    _laufend()
    schritte.marke = "v2"
    aufrufe: List[tuple] = []

    def starten(kennung: str, marke: str, adresse: str, port: int) -> None:
        aufrufe.append((marke, adresse, port))
        schritte.gesehen.append("starten")
        if len(aufrufe) == 1:
            raise custom_laufzeit.LaufzeitFehler("Der Container ging nicht.")

    schritte.starten = starten  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert aufrufe == [("v2", "100.64.0.1", 6202), ("v1", "100.64.0.1", 6202)]
    assert schritte.gesehen.count("antwortet") == 1 and "entfernen" not in schritte.gesehen
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v1" and not eintrag.get("neue_fassung")
    assert eintrag["satz"] == ("Die neue Fassung ließ sich nicht befördern: Der Container ging nicht."
                               " Die bisherige Fassung läuft weiter.")


def test_neue_fassung_antwortet_nicht_die_alte_wird_wieder_gestartet(auftrag, schritte) -> None:
    _laufend()
    schritte.marke = "v2"
    antworten = iter(["Keine Antwort.", None])
    schritte.antwortet = lambda a, p: (schritte.gesehen.append("antwortet"), next(antworten))[1]  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen.count("starten") == 2 and schritte.gesehen.count("antwortet") == 2
    assert schritte.argumente["starten"][1] == "v1" and "entfernen" not in schritte.gesehen
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v1"
    assert eintrag["satz"].endswith("Keine Antwort. Die bisherige Fassung läuft weiter.")


def test_neue_fassung_scheitert_und_die_alte_laesst_sich_nicht_starten(auftrag, schritte) -> None:
    _laufend()
    schritte.starten = lambda *a: (_ for _ in ()).throw(custom_laufzeit.LaufzeitFehler("Der Container ging nicht."))  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and schritte.gesehen[-1] == "entfernen" and not eintrag.get("url")
    assert not eintrag.get("neue_fassung") and custom_ablage.fuer_app(custom_ablage.lesen()) == []


def test_erste_befoerderung_scheitert_ohne_url(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="gescheitert", url="http://alt/")
    schritte.scheitert = "bauen"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and not eintrag.get("url")


def test_unlesbare_liste_verhindert_befoerdern_und_entfernen(auftrag, schritte, monkeypatch) -> None:
    def kaputt() -> List[Dict[str, Any]]:
        raise OSError("gesperrt")

    monkeypatch.setattr(custom_ablage, "lesen_streng", kaputt)
    with pytest.raises(custom_space.CustomFehler, match="^Die Liste der eigenen Spaces ist gerade nicht lesbar.$"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    with pytest.raises(custom_space.CustomFehler, match="^Die Liste der eigenen Spaces ist gerade nicht lesbar.$"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_ungueltige_liste_ist_ebenfalls_nicht_lesbar(auftrag, schritte, tmp_path) -> None:
    (tmp_path / "custom-spaces.json").write_text("{kaputt", encoding="utf-8")
    with pytest.raises(custom_space.CustomFehler, match="nicht lesbar"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


@pytest.mark.parametrize("aenderung", [{"zielordner": ""}, {"zielordner": None}, {"del": "zielordner"}])
def test_auftrag_ohne_zielordner(tmp_path, schritte, aenderung) -> None:
    _auftrag_schreiben(tmp_path)
    pfad = pipeline.auftragsordner() / f"{ID}.json"
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    if "del" in aenderung:
        del daten["zielordner"]
    else:
        daten.update(aenderung)
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(custom_space.CustomFehler, match="^Der Auftrag hat keinen Zielordner.$"):
        custom_space.befoerdern(ID, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_schreibfehler_in_der_folge_laesst_den_eintrag_nicht_haengen(auftrag, schritte, monkeypatch) -> None:
    echt = custom_ablage.setzen
    n = [0]

    def setzen(kennung: str, **felder: Any) -> Dict[str, Any]:
        if felder.get("satz") == custom_space.SATZ_BAUEN and n[0] == 0:
            n[0] += 1
            raise OSError("voll")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"] == "Die Beförderung brach ab (OSError)."


def test_dauerhafter_schreibfehler_wird_vom_sweep_geschlossen(auftrag, schritte, monkeypatch) -> None:
    echt = custom_ablage.setzen
    gesperrt = [False]

    def setzen(kennung: str, **felder: Any) -> Dict[str, Any]:
        if gesperrt[0]:
            raise OSError("voll")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    schritte.hochladen = lambda *a: gesperrt.__setitem__(0, True)  # type: ignore[method-assign]
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    gesperrt[0] = False
    assert custom_ablage.eintrag("notizen")["zustand"] == "wird_befoerdert"
    assert custom_space.verwaiste_schliessen() == ["notizen"]
    assert custom_ablage.eintrag("notizen")["zustand"] == "gescheitert"


# --- "Geprueft" gehoert zum befoerderten Code (F2) ------------------------------------------------

def _ziel(auftrag: str) -> Path:
    return Path(pipeline._laden(auftrag)["zielordner"])


def _pruefung_setzen(auftrag: str, pruefung: Dict[str, Any]) -> None:
    pfad = pipeline.auftragsordner() / f"{auftrag}.json"
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    daten["pruefung"] = pruefung
    pfad.write_text(json.dumps(daten), encoding="utf-8")


def test_hochladen_und_bauen_sehen_denselben_schnappschuss(auftrag, schritte) -> None:
    ziel = _ziel(auftrag)
    (ziel / "src" / "data").mkdir(parents=True)
    (ziel / "src" / "server.js").write_text("// alt\n", encoding="utf-8")
    (ziel / "src" / "data" / "x.json").write_text("{}", encoding="utf-8")
    (ziel / "node_modules").mkdir()
    (ziel / "node_modules" / "m.js").write_text("x", encoding="utf-8")
    erwartet = sorted(p.relative_to(ziel).as_posix() for p in custom_gitea.dateien(ziel))
    gesehen: Dict[str, Any] = {}

    def hochladen(stand: Path, kennung: str, marke: str, auftrag_id: str) -> str:
        gesehen["hochladen"] = Path(stand)
        gesehen["dateien"] = sorted(p.relative_to(stand).as_posix() for p in custom_gitea.dateien(Path(stand)))
        (ziel / "src" / "server.js").write_text("// mitten im Ablauf geaendert\n", encoding="utf-8")
        return "abc123"

    def bauen(stand: Path, kennung: str, marke: str) -> None:
        gesehen["bauen"] = Path(stand)
        gesehen["server"] = (Path(stand) / "src" / "server.js").read_text(encoding="utf-8")
        gesehen["node_modules"] = (Path(stand) / "node_modules").exists()

    schritte.hochladen, schritte.bauen = hochladen, bauen  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft"
    assert gesehen["hochladen"] == gesehen["bauen"] and gesehen["bauen"] != ziel
    assert gesehen["dateien"] == erwartet and gesehen["server"] == "// alt\n" and gesehen["node_modules"] is False
    assert not gesehen["bauen"].exists()   # nach dem Ablauf weg


def test_schnappschuss_ist_auch_nach_einem_fehler_weg(auftrag, schritte) -> None:
    schritte.scheitert = "bauen"
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert not Path(schritte.argumente["bauen"][0]).exists()


def test_wird_der_auftrag_vor_dem_schnappschuss_ungeprueft_scheitert_der_ablauf(auftrag, schritte, monkeypatch) -> None:
    echt = custom_space._schnappschuss

    def schnappschuss(ziel: Path) -> Path:
        _pruefung_setzen(auftrag, {"zustand": "nicht_geprueft", "code_geaendert": True})
        return echt(ziel)

    monkeypatch.setattr(custom_space, "_schnappschuss", schnappschuss)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and "App-Test" in eintrag["satz"]
    assert not any(s in schritte.gesehen for s in ("repo_sichern", "hochladen", "bauen", "starten"))


def test_neue_fassung_wird_ungeprueft_die_alte_laeuft_weiter(auftrag, schritte, monkeypatch) -> None:
    _laufend()
    echt = custom_space._schnappschuss

    def schnappschuss(ziel: Path) -> Path:
        _pruefung_setzen(auftrag, {"zustand": "nicht_geprueft", "code_geaendert": True})
        return echt(ziel)

    monkeypatch.setattr(custom_space, "_schnappschuss", schnappschuss)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["marke"] == "v1" and not eintrag.get("neue_fassung")
    assert eintrag["satz"].startswith("Die neue Fassung ließ sich nicht befördern: ") and "App-Test" in eintrag["satz"]
    assert schritte.gesehen == []


def test_waehrend_eines_zugs_des_vibe_coders_wird_nicht_befoerdert(auftrag, schritte) -> None:
    from spaces.coding import vibe
    vibe._sperre.acquire()
    try:
        with pytest.raises(custom_space.CustomFehler) as fehler:
            custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    finally:
        vibe._sperre.release()
    assert str(fehler.value) == "Gerade bessert der Vibe-Coder nach. Bitte danach noch einmal versuchen."
    assert schritte.gesehen == [] and custom_ablage.eintrag("notizen") is None


# --- Kein Ergebnis behaupten, das nicht geprueft ist (F3) -----------------------------------------

def test_aufraeumen_gelingt_der_platz_ist_frei(auftrag, schritte) -> None:
    schritte.scheitert = "starten"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is False
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6201


def test_aufraeumen_scheitert_der_platz_bleibt_belegt(auftrag, schritte) -> None:
    schritte.scheitert, schritte.entfernen_scheitert = "starten", True
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is True and not eintrag.get("url")
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6202
    schritte.entfernen_scheitert = False      # "Space entfernen" auf dem gescheiterten Eintrag raeumt auf
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None and custom_ablage.freier_port(custom_ablage.lesen()) == 6201


def test_entfernen_scheitert_der_platz_bleibt_belegt(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    schritte.entfernen_scheitert = True
    with pytest.raises(custom_space.CustomFehler):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen")["aufraeumen_offen"] is True
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6202


def test_container_weg_aber_eintrag_nicht_loeschbar_gibt_den_platz_frei(auftrag, schritte, monkeypatch) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)

    def loeschen(kennung: str) -> bool:
        raise OSError("gesperrt")

    monkeypatch.setattr(custom_ablage, "loeschen", loeschen)
    with pytest.raises(custom_space.CustomFehler):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and e["aufraeumen_offen"] is False
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6201


def test_neue_fassung_steht_vor_starten_auf_wird_gestartet(auftrag, schritte) -> None:
    _laufend()
    schritte.marke = "v2"
    zwischen: List[Dict[str, Any]] = []
    echt = schritte.starten
    schritte.starten = lambda *a: (zwischen.append(dict(custom_ablage.eintrag("notizen"))), echt(*a))[1]  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert zwischen[0]["neue_fassung"] == "wird_gestartet" and zwischen[0]["zustand"] == "laeuft"
    assert eintrag["zustand"] == "laeuft" and not eintrag.get("neue_fassung") and eintrag["aufraeumen_offen"] is False


def test_verwaiste_neue_fassung_beim_start_wird_gescheitert(auftrag) -> None:
    _laufend()
    custom_ablage.setzen("notizen", neue_fassung="wird_gestartet")
    assert custom_space.verwaiste_schliessen() == ["notizen"]
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and e["aufraeumen_offen"] is True and e["url"] == ""
    assert not e.get("neue_fassung")
    assert e["satz"] == "Der Dienst wurde beim Start der neuen Fassung neu gestartet. Bitte neu befördern."
    assert custom_ablage.fuer_app(custom_ablage.lesen()) == []
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6201   # 6202 bleibt belegt


def test_wird_gestartet_zaehlt_als_in_arbeit(auftrag, schritte) -> None:
    _laufend()
    custom_ablage.setzen("notizen", neue_fassung="wird_gestartet")
    with custom_space.als_laufend("notizen"):
        eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
        with pytest.raises(custom_space.CustomFehler, match="wird gerade befördert"):
            custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == [] and eintrag["neue_fassung"] == "wird_gestartet"


def test_nach_dem_sweep_nimmt_eine_neue_befoerderung_den_eigenen_platz(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6202, zustand="wird_befoerdert", auftrag=auftrag)
    assert custom_space.verwaiste_schliessen() == ["notizen"]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["port"] == 6202 and eintrag["aufraeumen_offen"] is False


def test_neue_fassung_alte_startet_nicht_und_aufraeumen_scheitert(auftrag, schritte) -> None:
    _laufend()
    schritte.entfernen_scheitert = True
    schritte.starten = lambda *a: (_ for _ in ()).throw(custom_laufzeit.LaufzeitFehler("Der Container ging nicht."))  # type: ignore[method-assign]
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is True and not eintrag.get("url")


def test_zu_grosse_liste_wird_ein_satz(auftrag, schritte, monkeypatch) -> None:
    monkeypatch.setattr(custom_ablage, "MAX_BYTES", 10)
    with pytest.raises(custom_space.CustomFehler, match="^Die Liste der eigenen Spaces ist zu groß.$"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


# --- Marke je Lauf in _aktiv, laufender Eintrag ohne Marke (F8) -------------------------------------

def test_wartender_hintergrundlauf_wird_nicht_geschlossen_und_zaehlt_als_in_arbeit(auftrag, schritte) -> None:
    import threading
    weiter, angekommen = threading.Event(), threading.Event()
    echt = schritte.repo_sichern

    def repo_sichern(kennung: str, titel: str) -> None:
        angekommen.set()
        assert weiter.wait(timeout=10)
        echt(kennung, titel)

    schritte.repo_sichern = repo_sichern  # type: ignore[method-assign]
    erster = custom_space.befoerdern(auftrag, im_hintergrund=True, schritte=schritte)
    faden = custom_space.faden("notizen")
    try:
        assert angekommen.wait(timeout=10) and erster["zustand"] == "wird_befoerdert"
        assert custom_space.verwaiste_schliessen() == []
        assert custom_ablage.eintrag("notizen")["zustand"] == "wird_befoerdert"
        zweiter = custom_space.befoerdern(auftrag, im_hintergrund=True, schritte=schritte)
        assert zweiter["zustand"] == "wird_befoerdert" and custom_space.faden("notizen") is faden
    finally:
        weiter.set()
        faden.join(timeout=10)
    assert custom_ablage.eintrag("notizen")["zustand"] == "laeuft"
    assert schritte.gesehen.count("starten") == 1 and "notizen" not in custom_space._aktiv


def test_lauf_nimmt_nur_die_eigene_marke_weg() -> None:
    fremd = object()
    custom_space._lauf("notizen", object(), lambda: custom_space._aktiv.__setitem__("notizen", fremd))
    try:
        assert custom_space._aktiv.get("notizen") is fremd
    finally:
        custom_space._aktiv.pop("notizen", None)


def test_faden_laesst_sich_nicht_starten(auftrag, schritte, monkeypatch) -> None:
    import threading

    def start(self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", start)
    with pytest.raises(custom_space.CustomFehler, match="nicht starten"):
        custom_space.befoerdern(auftrag, im_hintergrund=True, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and not e.get("url") and "notizen" not in custom_space._aktiv
    assert custom_ablage.freier_port(custom_ablage.lesen()) == 6201 and schritte.gesehen == []


def test_faden_fuer_neue_fassung_laesst_sich_nicht_starten_die_alte_laeuft(auftrag, schritte, monkeypatch) -> None:
    import threading
    _laufend()
    monkeypatch.setattr(threading.Thread, "start", lambda self: (_ for _ in ()).throw(RuntimeError("voll")))
    with pytest.raises(custom_space.CustomFehler):
        custom_space.befoerdern(auftrag, im_hintergrund=True, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "laeuft" and not e.get("neue_fassung") and e["url"] == "http://100.64.0.1:6202/"
    assert "notizen" not in custom_space._aktiv


@pytest.mark.parametrize("schritt", ["repo_sichern", "hochladen", "bauen"])
def test_laufender_ohne_marke_scheitert_vor_starten_und_laeuft_weiter(auftrag, schritte, schritt) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6202, zustand="laeuft", auftrag="c-alt",
                         url="http://100.64.0.1:6202/")
    schritte.scheitert = schritt
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["url"] == "http://100.64.0.1:6202/"
    assert eintrag["satz"].endswith(" Die bisherige Fassung läuft weiter.")
    assert "entfernen" not in schritte.gesehen


def test_laufender_ohne_marke_scheitert_in_starten_wird_aufgeraeumt(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6202, zustand="laeuft", auftrag="c-alt",
                         url="http://100.64.0.1:6202/")
    schritte.scheitert = "starten"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen.count("starten") == 1 and schritte.gesehen[-1] == "entfernen"
    assert eintrag["zustand"] == "gescheitert" and not eintrag.get("url") and eintrag["aufraeumen_offen"] is False


# ── Vertrag fuer das Gehirn ───────────────────────────────────────────────

VERTRAG = {"id": "notizen", "description": "Notizen anlegen und lesen", "prefixes": ["custom.notizen."],
           "capabilities": [
               {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen",
                "extra": "faellt weg"},
               {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
                "parameter": [{"name": "text", "typ": "string", "pflicht": True, "notiz": "faellt weg"}]}]}


def _vertrag_schreiben(inhalt: Any) -> None:
    out = pipeline.arbeitswurzel() / ID / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "space.vertrag.json").write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")


def test_befoerdern_speichert_den_normalisierten_vertrag_und_schreibt_die_liste_des_gehirns(
        auftrag, schritte, tmp_path) -> None:
    _vertrag_schreiben(VERTRAG)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    erwartet = [
        {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen", "parameter": []},
        {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
         "parameter": [{"name": "text", "typ": "string", "pflicht": True}]}]
    assert eintrag["zustand"] == "laeuft" and eintrag["vertrag"] == erwartet
    roh = json.loads((tmp_path / "custom-spaces.json").read_text(encoding="utf-8"))
    assert roh["gehirn"] == [{"kennung": "notizen", "id": "custom.notizen", "prefix": "custom.notizen.",
                              "basis": "http://100.64.0.1:6201", "capabilities": erwartet, "org": "vibemind"}]
    assert "description" not in json.dumps(roh["gehirn"])


@pytest.mark.parametrize("vertrag", [
    None,
    "{kaputt",
    {**VERTRAG, "capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /api/notizen"}]},
    {**VERTRAG, "id": "andere"},
    {**VERTRAG, "capabilities": [{"name": "custom.notizen.liste", "writes": False, "methode": "GET",
                                  "pfad": "/api/n/{id}"}]}])
def test_ungueltiger_vertrag_haelt_die_befoerderung_nicht_auf_und_bleibt_aus_der_liste(
        auftrag, schritte, tmp_path, caplog, vertrag) -> None:
    if vertrag is not None:
        _vertrag_schreiben(vertrag)
    with caplog.at_level("WARNING", logger=custom_space._log.name):
        eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and "vertrag" not in eintrag
    assert any("Vertrag" in r.getMessage() and "notizen" in r.getMessage() for r in caplog.records)
    assert json.loads((tmp_path / "custom-spaces.json").read_text(encoding="utf-8"))["gehirn"] == []
    assert schritte.gesehen == ["repo_sichern", "naechste_marke", "hochladen", "bauen", "starten", "antwortet"]


def test_gescheiterte_befoerderung_traegt_keinen_vertrag_im_gehirn_ein(auftrag, schritte, tmp_path) -> None:
    _vertrag_schreiben(VERTRAG)
    schritte.scheitert = "bauen"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and "vertrag" not in eintrag
    assert json.loads((tmp_path / "custom-spaces.json").read_text(encoding="utf-8"))["gehirn"] == []


def test_vertrag_kommt_aus_dem_schnappschuss_nicht_aus_dem_zielordner(auftrag, schritte, monkeypatch) -> None:
    _vertrag_schreiben(VERTRAG)
    echt = custom_space._schnappschuss

    def schnappschuss(ziel: Path) -> Path:
        stand = echt(ziel)
        (ziel / "space.vertrag.json").unlink()            # spaetere Aenderung im Zielordner
        return stand

    monkeypatch.setattr(custom_space, "_schnappschuss", schnappschuss)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert [c["name"] for c in eintrag["vertrag"]] == ["custom.notizen.liste", "custom.notizen.anlegen"]


def test_zu_grosse_liste_mit_vertrag_laesst_den_space_laufen_ohne_gehirn(auftrag, schritte, tmp_path, monkeypatch, caplog) -> None:
    _vertrag_schreiben(VERTRAG)
    echt = custom_ablage._schreiben

    def schreiben(eintraege, *rest) -> None:
        if any(e.get("vertrag") for e in eintraege):
            raise ValueError("Die Liste der eigenen Spaces ist zu groß.")
        echt(eintraege, *rest)

    monkeypatch.setattr(custom_ablage, "_schreiben", schreiben)
    with caplog.at_level("WARNING", logger=custom_space._log.name):
        eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and "vertrag" not in eintrag and eintrag["marke"] == "v1"
    assert "entfernen" not in schritte.gesehen
    assert any("zu groß" in r.getMessage() for r in caplog.records)
    assert json.loads((tmp_path / "custom-spaces.json").read_text(encoding="utf-8"))["gehirn"] == []


# --- Abschluss: Sperre beim Schnappschuss, Marke je Lauf beim Entfernen, url beim Entfernen -----------

def test_vibe_sperre_gilt_auch_beim_schnappschuss(auftrag, schritte, monkeypatch) -> None:
    """Greift der Vibe-Coder erst nach der Vorpruefung zu, scheitert der Ablauf mit dem Satz und fasst nichts an."""
    from spaces.coding import vibe

    class Belegt:   # die Vorpruefung (``locked``) sieht sie frei, der Schnappschuss (``acquire``) nicht mehr
        def locked(self) -> bool:
            return False

        def acquire(self, blocking: bool = True) -> bool:
            return False

        def release(self) -> None:
            raise AssertionError("nie genommen, nie freigeben")

    monkeypatch.setattr(vibe, "_sperre", Belegt())
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"] == custom_space.GRUND_VIBE
    assert schritte.gesehen == ["entfernen"]   # nur das Aufraeumen; Hochladen und Bauen kamen nie dran


def test_schnappschuss_gibt_die_vibe_sperre_wieder_frei(auftrag) -> None:
    from spaces.coding import vibe
    ziel = pipeline.arbeitswurzel() / ID / "out"
    (ziel / "a.txt").write_text("x", encoding="utf-8")
    stand = custom_space._schnappschuss(ziel)
    try:
        assert (stand / "a.txt").exists() and not vibe._sperre.locked()
    finally:
        import shutil
        shutil.rmtree(stand, ignore_errors=True)


def test_entfernen_im_hintergrund_nimmt_die_adresse_sofort_und_nur_die_eigene_marke_weg(auftrag, schritte) -> None:
    import threading
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    weiter, angekommen = threading.Event(), threading.Event()
    echt = schritte.entfernen

    def entfernen(kennung: str) -> None:
        angekommen.set()
        assert weiter.wait(timeout=10)
        echt(kennung)

    schritte.entfernen = entfernen  # type: ignore[method-assign]
    eintrag = custom_space.entfernen("notizen", im_hintergrund=True, schritte=schritte)
    faden = custom_space.faden("notizen")
    fremd = object()
    try:
        assert angekommen.wait(timeout=10)
        assert eintrag["zustand"] == "wird_entfernt" and not eintrag.get("url")
        assert not custom_ablage.eintrag("notizen").get("url")
        assert "notizen" in custom_space._aktiv
        custom_space._aktiv["notizen"] = fremd   # ein anderer Lauf hat die Kennung inzwischen uebernommen
    finally:
        weiter.set()
        faden.join(timeout=10)
    assert custom_space._aktiv.get("notizen") is fremd
    custom_space._aktiv.pop("notizen", None)
    assert custom_ablage.eintrag("notizen") is None


def test_entfernen_faden_laesst_sich_nicht_starten(auftrag, schritte, monkeypatch) -> None:
    import threading
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    monkeypatch.setattr(threading.Thread, "start", lambda self: (_ for _ in ()).throw(RuntimeError("voll")))
    with pytest.raises(custom_space.CustomFehler, match="nicht starten"):
        custom_space.entfernen("notizen", im_hintergrund=True, schritte=schritte)
    e = custom_ablage.eintrag("notizen")
    assert "notizen" not in custom_space._aktiv
    assert e["zustand"] == "gescheitert" and e["aufraeumen_offen"] is True and not e.get("url")


def test_anderer_eintrag_mit_offenem_aufraeumen_haelt_seinen_platz_bei_einer_neuen_befoerderung(
        auftrag, schritte) -> None:
    custom_ablage.setzen("alt_space", titel="Alt", port=6201, zustand="gescheitert", aufraeumen_offen=True)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["port"] == 6202
    assert custom_ablage.eintrag("alt_space")["port"] == 6201


# ── OpenFang und Gehirn ─────────────────────────────────────────────────────

AGENT = {"name": "Notizen", "auftrag": "Hilft beim Anlegen und Lesen von Notizen.",
         "werkzeuge": ["liste", "anlegen"],
         "beispielsaetze": {w: [f"{w} Satz {i}" for i in range(5)] for w in ("liste", "anlegen")},
         "gegenbeispiele": [f"Gegen {i}" for i in range(5)],
         "prueffaelle": [{"satz": f"Pruefe {w} {i}", "werkzeug": w} for w in ("liste", "anlegen") for i in range(2)]}


def _agent_schreiben(inhalt: Any = None) -> None:
    out = pipeline.arbeitswurzel() / ID / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "space.agent.json").write_text(json.dumps(AGENT if inhalt is None else inhalt), encoding="utf-8")


def _mit_agent(auftrag: str) -> None:
    _vertrag_schreiben(VERTRAG)
    _agent_schreiben()


def _befoerdern(auftrag: str, schritte: _Schritte) -> Dict[str, Any]:
    """Befoerdert mit der Fassung der Agenten-Datei, die der Mensch gerade gesehen hat."""
    return custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte,
                                   agent_fingerabdruck=space_form.agent_fingerabdruck(_ziel(auftrag)))


def test_befoerdern_bindet_an_und_nimmt_ins_gehirn(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["anbinden", "gehirn_aufnehmen"]
    kennung, titel, url, vorschau = schritte.argumente["anbinden"]
    assert (kennung, url) == ("notizen", "http://100.64.0.1:6201/mcp")
    assert vorschau == {"name": "Notizen", "auftrag": AGENT["auftrag"],
                        "werkzeuge": [{"name": "liste", "schreibt": False}, {"name": "anlegen", "schreibt": True}]}
    assert eintrag["zustand"] == "laeuft"
    assert eintrag["anbindung"] == {"openfang": "angebunden", "satz": ""}
    assert eintrag["gehirn_stand"] == schritte.gehirn_antwort
    a = eintrag["agent"]
    assert (a["name"], a["agent_name"], a["agent_id"]) == ("Notizen", "space-notizen", "a1b2")
    assert [(w["name"], w["voller_name"], w["schreibt"]) for w in a["werkzeuge"]] == [
        ("liste", "mcp_custom_notizen_liste", False), ("anlegen", "mcp_custom_notizen_anlegen", True)]
    assert a["beispielsaetze"] == AGENT["beispielsaetze"] and a["gegenbeispiele"] == AGENT["gegenbeispiele"]
    assert a["prueffaelle"] == AGENT["prueffaelle"]
    assert schritte.agent_beim_aufnehmen is not None   # der Agent war vor der Aufnahme gespeichert


def test_befoerdern_openfang_fehlt_space_laeuft_mit_satz(auftrag, schritte) -> None:
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    schritte.anbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and "entfernen" not in schritte.gesehen
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "OpenFang ist nicht erreichbar."}
    assert "agent" not in eintrag and "gehirn_stand" not in eintrag
    assert schritte.reihe == ["anbinden"]


def test_befoerdern_unerwartete_ausnahme_beim_anbinden_laesst_den_space_laufen(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    schritte.anbinden_fehler = KeyError("geheim-wert")
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["anbindung"]["openfang"] == "nicht_angebunden"
    assert "geheim-wert" not in eintrag["anbindung"]["satz"] and "KeyError" in eintrag["anbindung"]["satz"]
    assert "gehirn_aufnehmen" not in schritte.reihe


@pytest.mark.parametrize("schreiben", [lambda: _vertrag_schreiben(VERTRAG),
                                       lambda: (_vertrag_schreiben(VERTRAG), _agent_schreiben({"name": "x"}))])
def test_befoerdern_ohne_agent_datei_ohne_anbindung(auftrag, schritte, schreiben) -> None:
    schreiben()
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and schritte.reihe == []
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "Keine gültige Agenten-Datei"}
    assert "agent" not in eintrag and "gehirn_stand" not in eintrag


def test_befoerdern_gehirn_nicht_erreicht_bleibt_laeuft(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    schritte.gehirn_antwort = {"frei": False, "satz": "Gehirn nicht erreicht: keine Antwort."}
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["anbindung"]["openfang"] == "angebunden"
    assert eintrag["gehirn_stand"]["frei"] is False
    schritte.gehirn_ausnahme = True   # selbst eine Ausnahme aus dem Gehirn stoert den Space nicht
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["anbindung"]["openfang"] == "angebunden"


def test_befoerdern_agent_zu_gross_ohne_agent_und_ohne_gehirn(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_ablage.setzen

    def setzen(kennung: str, **felder: Any) -> Any:
        if felder.get("agent"):
            raise ValueError("Die Liste ist zu groß.")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and "agent" not in eintrag
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "Agent zu groß für die Liste"}
    assert "gehirn_aufnehmen" not in schritte.reihe


def test_neue_fassung_ruft_anbinden_erneut(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe.count("anbinden") == 2 and "abbinden" not in schritte.reihe
    assert eintrag["anbindung"]["openfang"] == "angebunden"


def test_neue_fassung_scheitert_vor_starten_alte_anbindung_bleibt(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.reihe.clear()
    schritte.scheitert = "bauen"
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == [] and eintrag["zustand"] == "laeuft"
    assert eintrag["anbindung"]["openfang"] == "angebunden" and eintrag["agent"]["agent_id"] == "a1b2"


def test_entfernen_reihenfolge_gehirn_agent_container(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.reihe.clear()
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert custom_ablage.eintrag("notizen") is None


def test_entfernen_abbinden_scheitert_container_weg_eintrag_bleibt_und_haelt_den_platz(auftrag, schritte) -> None:
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.abbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")
    schritte.gehirn_entfernen_grund = "Gehirn nicht erreicht: keine Antwort."
    schritte.reihe.clear()
    with pytest.raises(custom_space.CustomFehler, match="noch offen"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and e["aufraeumen_offen"] is True and not e.get("url")
    assert e["anbindung"] == {"openfang": "abbinden_offen", "satz": "OpenFang ist nicht erreichbar."}
    assert custom_ablage.freier_port(custom_ablage.lesen()) != e["port"]
    schritte.abbinden_fehler = None   # noch einmal versuchen: Abbinden klappt, der Eintrag geht
    schritte.reihe.clear()
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert custom_ablage.eintrag("notizen") is None


def test_entfernen_gehirn_entfernen_wirft_container_weg(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.gehirn_entfernen_ausnahme = True
    schritte.reihe.clear()
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert custom_ablage.eintrag("notizen") is None


def test_entfernen_notizen_stehen_im_satz_wenn_der_container_nicht_weggeht(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.gehirn_entfernen_grund = "Gehirn nicht erreicht: keine Antwort."
    schritte.abbinden_fehler = RuntimeError("x")
    schritte.entfernen_scheitert = True
    with pytest.raises(custom_space.CustomFehler, match="Container.*Gehirn nicht erreicht.*Abbindung"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen")["zustand"] == "gescheitert"


def test_neue_fassung_ohne_gueltigen_agent_loest_die_alte_anbindung(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    assert "gehirn_stand" in custom_ablage.eintrag("notizen")
    _agent_schreiben({"name": "x"})
    schritte.reihe.clear()
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and schritte.reihe == ["gehirn_entfernen", "abbinden"]
    assert "agent" not in eintrag and "gehirn_stand" not in eintrag
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "Keine gültige Agenten-Datei"}


def test_agent_zu_gross_nach_anbinden_loest_openfang_und_gehirn(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_ablage.setzen

    def setzen(kennung: str, **felder: Any) -> Any:
        if felder.get("agent"):
            raise ValueError("Die Liste ist zu groß.")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["anbinden", "gehirn_entfernen", "abbinden"]
    assert "agent" not in eintrag and "gehirn_stand" not in eintrag and eintrag["zustand"] == "laeuft"


def test_agent_eintragen_scheitert_sonst_loest_ebenfalls(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_ablage.setzen

    def setzen(kennung: str, **felder: Any) -> Any:
        if felder.get("agent"):
            raise OSError("platte")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    schritte.abbinden_fehler = RuntimeError("x")   # auch ein Fehler beim Abraeumen stoert den Space nicht
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["anbinden", "gehirn_entfernen", "abbinden"] and eintrag["zustand"] == "laeuft"
    assert eintrag["anbindung"]["openfang"] == "nicht_angebunden" and "agent" not in eintrag


def test_vertrag_zu_gross_hat_einen_eigenen_satz(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_ablage.setzen

    def setzen(kennung: str, **felder: Any) -> Any:
        if felder.get("vertrag"):
            raise ValueError("Die Liste ist zu groß.")
        return echt(kennung, **felder)

    monkeypatch.setattr(custom_ablage, "setzen", setzen)
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and schritte.reihe == []
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "Vertrag zu groß für die Liste; ohne Agent"}


# ── Die gesehene Fassung der Agenten-Beschreibung ──────────────────────────────────────────

SATZ_GEAENDERT = "Die Beschreibung des Agenten hat sich geändert. Bitte die Seite neu laden und noch einmal bestätigen."


def test_befoerdern_fingerabdruck_abweichend_409(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    with pytest.raises(custom_space.CustomFehler) as fehler:
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte, agent_fingerabdruck="0" * 64)
    assert str(fehler.value) == SATZ_GEAENDERT
    assert schritte.reihe == [] and custom_ablage.eintrag("notizen") is None


def test_befoerdern_fingerabdruck_fehlt_bei_agent_datei_409(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    with pytest.raises(custom_space.CustomFehler) as fehler:
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert str(fehler.value) == SATZ_GEAENDERT
    assert schritte.reihe == [] and custom_ablage.eintrag("notizen") is None


def test_befoerdern_mit_passendem_fingerabdruck_laeuft(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    fp = space_form.agent_fingerabdruck(_ziel(auftrag))
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte, agent_fingerabdruck=fp)
    assert eintrag["zustand"] == "laeuft"


def test_befoerdern_ohne_agent_datei_ohne_fingerabdruck_ok(auftrag, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft"


def test_agent_datei_nach_der_bestaetigung_geaendert_scheitert_vor_gitea_und_bauen(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_space._schnappschuss

    def mit_umschreiben(ziel: Path) -> Path:   # zwischen Pruefung in befoerdern und Schnappschuss
        _agent_schreiben(dict(AGENT, auftrag="Etwas ganz anderes."))
        return echt(ziel)

    monkeypatch.setattr(custom_space, "_schnappschuss", mit_umschreiben)
    _befoerdern(auftrag, schritte)
    assert "repo_sichern" not in schritte.gesehen and "bauen" not in schritte.gesehen
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and SATZ_GEAENDERT in e["satz"]


def test_agent_datei_geaendert_bei_neuer_fassung_laesst_die_alte_laufen(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.gesehen.clear()
    echt = custom_space._schnappschuss

    def mit_umschreiben(ziel: Path) -> Path:
        _agent_schreiben(dict(AGENT, auftrag="Etwas ganz anderes."))
        return echt(ziel)

    monkeypatch.setattr(custom_space, "_schnappschuss", mit_umschreiben)
    _befoerdern(auftrag, schritte)
    assert "bauen" not in schritte.gesehen and "starten" not in schritte.gesehen
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "laeuft" and SATZ_GEAENDERT in e["satz"] and "läuft weiter" in e["satz"]


def test_ungueltige_agenten_datei_mit_gesendetem_fingerabdruck_wird_angenommen(auftrag, schritte) -> None:
    _vertrag_schreiben(VERTRAG)
    _agent_schreiben({"name": "Notizen"})   # unvollstaendig
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft"
    assert custom_ablage.eintrag("notizen")["anbindung"]["openfang"] == "nicht_angebunden"


# ── Abbinden in den Fehlerzweigen und beim Entfernen ───────────────────────────────────────


def _angebunden_und_dann_abbinden_offen(auftrag: str, schritte: _Schritte) -> None:
    """Ein angebundener Space, dessen Entfernen am Abbinden haengen blieb: gescheitert, abbinden_offen."""
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.abbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")
    with pytest.raises(custom_space.CustomFehler):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen")["anbindung"]["openfang"] == "abbinden_offen"
    schritte.reihe.clear()
    schritte.gesehen.clear()


def test_neue_fassung_alte_startet_nicht_bindet_ab_und_gibt_den_platz_frei(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.reihe.clear()
    schritte.scheitert = "starten"   # die neue und die alte Fassung starten nicht
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is False
    assert eintrag["anbindung"]["openfang"] == "nicht_angebunden"
    assert "agent" not in eintrag and "gehirn_stand" not in eintrag


def test_neue_fassung_alte_startet_nicht_abbinden_scheitert_haelt_den_platz(auftrag, schritte) -> None:
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    schritte.reihe.clear()
    schritte.scheitert = "starten"
    schritte.abbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is True
    assert eintrag["anbindung"] == {"openfang": "abbinden_offen", "satz": "OpenFang ist nicht erreichbar."}
    assert custom_ablage.freier_port(custom_ablage.lesen()) != eintrag["port"]


def test_abbinden_offen_neu_befoerdert_scheitert_vor_starten_bindet_ab(auftrag, schritte) -> None:
    _angebunden_und_dann_abbinden_offen(auftrag, schritte)
    schritte.abbinden_fehler = None
    schritte.scheitert = "bauen"
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is False
    assert eintrag["anbindung"]["openfang"] == "nicht_angebunden"


def test_abbinden_offen_neu_befoerdert_scheitert_abbinden_scheitert_haelt_den_platz(auftrag, schritte) -> None:
    _angebunden_und_dann_abbinden_offen(auftrag, schritte)
    schritte.scheitert = "bauen"   # abbinden_fehler steht noch
    eintrag = _befoerdern(auftrag, schritte)
    assert "abbinden" in schritte.reihe
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is True
    assert eintrag["anbindung"] == {"openfang": "abbinden_offen", "satz": "OpenFang ist nicht erreichbar."}
    assert custom_ablage.freier_port(custom_ablage.lesen()) != eintrag["port"]


def test_abbinden_offen_neu_befoerdert_gelingt_ohne_agent_loest(auftrag, schritte) -> None:
    _angebunden_und_dann_abbinden_offen(auftrag, schritte)
    schritte.abbinden_fehler = None
    _agent_schreiben({"name": "x"})   # diesmal ohne gueltigen Agenten: die offene Anbindung wird geloest
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and schritte.reihe == ["gehirn_entfernen", "abbinden"]


def test_nie_angebundener_space_wird_ohne_openfang_entfernt(auftrag, schritte, monkeypatch) -> None:
    from spaces.coding import openfang_anbindung
    for name in ("OPENFANG_URL", "OPENFANG_API_KEY", "CODING_OPENFANG_VORLAGEN"):
        monkeypatch.delenv(name, raising=False)
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)   # ohne Agenten-Datei
    assert custom_ablage.eintrag("notizen")["anbindung"]["openfang"] == "nicht_angebunden"
    schritte.abbinden = openfang_anbindung.abbinden          # type: ignore[method-assign]   # echt: ohne Umgebung ein Fehler
    schritte.gehirn_entfernen = lambda k: pytest.fail("ohne Anbindung kein Gehirn-Entfernen")  # type: ignore[method-assign]
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None and custom_ablage.freier_port(custom_ablage.lesen()) == 6201


def test_eintrag_ohne_anbindungsfeld_wird_ohne_openfang_entfernt(auftrag, schritte) -> None:
    _laufend()   # alter Eintrag ohne ``anbindung`` und ohne ``agent``
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["entfernen"] and custom_ablage.eintrag("notizen") is None


def test_eintrag_mit_agent_wird_abgebunden_auch_ohne_anbindungsfeld(auftrag, schritte) -> None:
    _laufend()
    custom_ablage.setzen("notizen", agent={"name": "Notizen"})
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert schritte.reihe == ["gehirn_entfernen", "abbinden", "entfernen"]


def test_neue_fassung_anbinden_scheitert_loest_die_alte_anbindung(auftrag, schritte) -> None:
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    assert "gehirn_stand" in custom_ablage.eintrag("notizen")
    schritte.reihe.clear()
    schritte.anbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang erreicht den MCP-Weg des Space nicht.")
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["anbinden", "gehirn_entfernen", "abbinden"]
    assert eintrag["zustand"] == "laeuft" and "agent" not in eintrag and "gehirn_stand" not in eintrag
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden",
                                    "satz": "OpenFang erreicht den MCP-Weg des Space nicht."}


def test_erste_befoerderung_anbinden_scheitert_loest_nichts(auftrag, schritte) -> None:
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    schritte.anbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")
    _befoerdern(auftrag, schritte)
    assert schritte.reihe == ["anbinden"]


def test_agent_zu_gross_wird_vor_dem_anbinden_erkannt(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    monkeypatch.setattr(custom_ablage, "passt", lambda kennung, **felder: "agent" not in felder)
    eintrag = _befoerdern(auftrag, schritte)
    assert schritte.reihe == [] and eintrag["zustand"] == "laeuft" and "agent" not in eintrag
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "Agent zu groß für die Liste"}



def test_vertrag_nach_der_bestaetigung_geaendert_ist_eine_neue_fassung_409(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    gesehen = space_form.agent_fingerabdruck(_ziel(auftrag))
    anders = json.loads(json.dumps(VERTRAG))
    anders["capabilities"][0]["writes"] = True   # "liste" schreibt jetzt: das hat der Mensch nicht gesehen
    _vertrag_schreiben(anders)
    with pytest.raises(custom_space.CustomFehler) as fehler:
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte, agent_fingerabdruck=gesehen)
    assert str(fehler.value) == SATZ_GEAENDERT and custom_ablage.eintrag("notizen") is None


def test_vertrag_im_schnappschuss_geaendert_scheitert_vor_gitea(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    echt = custom_space._schnappschuss

    def mit_umschreiben(ziel: Path) -> Path:   # zwischen Pruefung in befoerdern und Schnappschuss
        anders = json.loads(json.dumps(VERTRAG))
        anders["capabilities"][0]["description"] = "Etwas ganz anderes."
        _vertrag_schreiben(anders)
        return echt(ziel)

    monkeypatch.setattr(custom_space, "_schnappschuss", mit_umschreiben)
    _befoerdern(auftrag, schritte)
    assert "repo_sichern" not in schritte.gesehen and "anbinden" not in schritte.reihe
    e = custom_ablage.eintrag("notizen")
    assert e["zustand"] == "gescheitert" and SATZ_GEAENDERT in e["satz"]


# --- Nachholen ---------------------------------------------------------------------------------

def _openfang_weg(schritte: _Schritte) -> None:
    from spaces.coding import openfang_anbindung
    schritte.anbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar.")


def test_anbinden_scheitert_vermerkt_nachholen_fuer_die_gesehene_fassung(auftrag, schritte) -> None:
    import time
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    vorher = time.time()
    eintrag = _befoerdern(auftrag, schritte)
    feld = eintrag["nachholen"]
    assert eintrag["anbindung"] == {"openfang": "nicht_angebunden", "satz": "OpenFang ist nicht erreichbar."}
    assert (feld["teil"], feld["marke"], feld["versuche"], feld["aufgegeben"]) == ("openfang", "v1", 1, False)
    assert feld["fingerabdruck"] == space_form.agent_fingerabdruck(_ziel(auftrag)) and feld["fingerabdruck"]
    assert feld["naechster"] >= vorher + custom_space.NACHHOLEN_ABSTAENDE_S[0]
    assert feld["agent"]["name"] == "Notizen" and feld["agent"]["auftrag"] == AGENT["auftrag"]
    assert feld["grund"] == "OpenFang ist nicht erreichbar."
    assert f"Versuch 2 von {custom_space.NACHHOLEN_MAX}" in feld["satz"]


def test_nachholen_bindet_genau_die_gesehene_beschreibung_an(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    # Danach aendert sich die Datei im Zielordner: angebunden wird trotzdem nur die befoerderte Fassung.
    _agent_schreiben(dict(AGENT, auftrag="Eine andere Beschreibung, die niemand bestaetigt hat."))
    schritte.anbinden_fehler = None
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == ["notizen"]
    assert schritte.reihe == ["anbinden", "gehirn_aufnehmen"]
    assert schritte.argumente["anbinden"][2] == "http://100.64.0.1:6201/mcp"
    assert schritte.argumente["anbinden"][3]["auftrag"] == AGENT["auftrag"]
    eintrag = custom_ablage.eintrag("notizen")
    assert eintrag["anbindung"] == {"openfang": "angebunden", "satz": ""} and "nachholen" not in eintrag
    assert eintrag["agent"]["agent_id"] == "a1b2" and eintrag["agent"]["auftrag"] == AGENT["auftrag"]
    assert eintrag["gehirn_stand"] == schritte.gehirn_antwort
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == []   # nichts mehr offen


def test_nachholen_wartet_auf_seinen_zeitpunkt(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    naechster = custom_ablage.eintrag("notizen")["nachholen"]["naechster"]
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, jetzt=naechster - 1) == []
    assert schritte.reihe == []
    assert custom_space.nachholen_faellige(schritte=schritte, jetzt=naechster + 1) == ["notizen"]
    feld = custom_ablage.eintrag("notizen")["nachholen"]
    assert feld["versuche"] == 2 and schritte.reihe == ["anbinden"]


def test_abstand_waechst_und_bleibt_beim_letzten_wert() -> None:
    abstaende = [custom_space._nachholen_feld("gehirn", "v1", None, "T", n, "x", jetzt=0.0)["naechster"]
                 for n in range(1, custom_space.NACHHOLEN_MAX)]
    assert abstaende == sorted(abstaende) and abstaende[0] == custom_space.NACHHOLEN_ABSTAENDE_S[0]
    assert abstaende[-1] == custom_space.NACHHOLEN_ABSTAENDE_S[-1]


def test_nachholen_gibt_nach_der_obergrenze_auf_und_bleibt_sichtbar(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    for _ in range(custom_space.NACHHOLEN_MAX + 3):
        custom_space.nachholen_faellige(schritte=schritte, sofort=True)
    assert schritte.reihe.count("anbinden") == custom_space.NACHHOLEN_MAX
    eintrag = custom_ablage.eintrag("notizen")
    feld = eintrag["nachholen"]
    assert feld["aufgegeben"] is True and feld["naechster"] is None and feld["versuche"] == custom_space.NACHHOLEN_MAX
    assert "aufgegeben" in feld["satz"] and eintrag["anbindung"]["satz"] == "OpenFang ist nicht erreichbar."
    assert eintrag["zustand"] == "laeuft"


def test_nachholen_verwirft_das_feld_einer_anderen_fassung(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    custom_ablage.setzen("notizen", marke="v2")   # eine andere Fassung laeuft: die alte Beschreibung gilt nicht
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == []
    assert schritte.reihe == [] and "nachholen" not in custom_ablage.eintrag("notizen")


def test_nachholen_nicht_waehrend_einer_neuen_fassung(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    custom_ablage.setzen("notizen", neue_fassung="wird_befoerdert")
    schritte.reihe.clear()
    with custom_space.als_laufend("notizen"):
        assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == []
    assert schritte.reihe == [] and "nachholen" in custom_ablage.eintrag("notizen")


def test_neue_fassung_ersetzt_das_alte_nachholen(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    schritte.anbinden_fehler = None
    schritte.marke = "v2"
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["marke"] == "v2" and eintrag["anbindung"]["openfang"] == "angebunden"
    assert "nachholen" not in eintrag


def test_ohne_gueltige_agenten_datei_wird_nichts_nachgeholt(auftrag, schritte) -> None:
    _vertrag_schreiben(VERTRAG)
    eintrag = _befoerdern(auftrag, schritte)
    assert "nachholen" not in eintrag and eintrag["anbindung"]["satz"] == "Keine gültige Agenten-Datei"


def test_gehirn_nicht_erreicht_wird_nachgeholt(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    schritte.gehirn_antwort = {"frei": False, "satz": "Gehirn nicht erreicht: keine Antwort."}
    eintrag = _befoerdern(auftrag, schritte)
    feld = eintrag["nachholen"]
    assert (feld["teil"], feld["marke"], feld["versuche"]) == ("gehirn", "v1", 1) and "agent" not in feld
    assert eintrag["anbindung"]["openfang"] == "angebunden"
    schritte.gehirn_antwort = {"frei": True, "treffer": 4, "faelle": 4, "gegen_treffer": 0, "satz": "frei"}
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == ["notizen"]
    assert schritte.reihe == ["gehirn_aufnehmen"]   # OpenFang wird nicht noch einmal angebunden
    eintrag = custom_ablage.eintrag("notizen")
    assert eintrag["gehirn_stand"]["frei"] is True and "nachholen" not in eintrag


def test_gehirn_ausnahme_wird_sichtbar_und_nachgeholt(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    schritte.gehirn_ausnahme = True
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["gehirn_stand"]["frei"] is False and eintrag["nachholen"]["teil"] == "gehirn"


def test_auswertung_mit_zahlen_wird_nicht_nachgeholt(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    schritte.gehirn_antwort = {"frei": False, "treffer": 1, "faelle": 4, "gegen_treffer": 2, "satz": "nicht frei"}
    eintrag = _befoerdern(auftrag, schritte)
    assert "nachholen" not in eintrag and eintrag["gehirn_stand"]["treffer"] == 1


def test_befoerdern_und_entfernen_warten_waehrend_des_nachholens(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _befoerdern(auftrag, schritte)
    custom_space._nachholt.add("notizen")
    try:
        with pytest.raises(custom_space.CustomFehler, match="nachgeholt"):
            _befoerdern(auftrag, schritte)
        with pytest.raises(custom_space.CustomFehler, match="nachgeholt"):
            custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    finally:
        custom_space._nachholt.discard("notizen")
    assert custom_ablage.eintrag("notizen")["zustand"] == "laeuft"


def test_nachholen_ohne_schalter_tut_nichts(auftrag, schritte, monkeypatch) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    monkeypatch.setenv("CODING_CUSTOM_AN", "0")
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == [] and schritte.reihe == []


def test_kaputtes_agentenfeld_wird_verworfen_und_gemeldet(auftrag, schritte) -> None:
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    feld = dict(custom_ablage.eintrag("notizen")["nachholen"], agent={"name": "x"})
    custom_ablage.setzen("notizen", nachholen=feld)
    schritte.reihe.clear()
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == ["notizen"]
    eintrag = custom_ablage.eintrag("notizen")
    assert schritte.reihe == [] and "nachholen" not in eintrag
    assert eintrag["anbindung"]["openfang"] == "nicht_angebunden" and "gilt nicht" in eintrag["anbindung"]["satz"]


def test_wache_holt_beim_start_sofort_nach_und_endet_mit_halt(auftrag, schritte) -> None:
    import threading
    _mit_agent(auftrag)
    _openfang_weg(schritte)
    _befoerdern(auftrag, schritte)
    schritte.anbinden_fehler = None
    halt = threading.Event()
    halt.set()   # nach dem ersten Durchgang ist Schluss
    custom_space.nachholen_wache(halt, schritte=schritte)
    assert custom_ablage.eintrag("notizen")["anbindung"]["openfang"] == "angebunden"


def test_wache_ueberlebt_einen_fehler(monkeypatch) -> None:
    import threading
    aufrufe: List[bool] = []
    halt = threading.Event()

    def faellige(**kw: Any) -> List[str]:
        aufrufe.append(kw["sofort"])
        if len(aufrufe) == 1:
            raise RuntimeError("boom")
        halt.set()
        return []

    monkeypatch.setattr(custom_space, "nachholen_faellige", faellige)
    custom_space.nachholen_wache(halt, takt=0.01)
    assert aufrufe == [True, False]


def test_neuladen_ohne_antwort_wird_nachgeholt(auftrag, schritte) -> None:
    """Der Fall aus dem Betrieb: OpenFang antwortet auf das Neuladen nicht in der Zeit (ein fremder MCP-Server
    haengt) und die Vorlage ist auch nicht geladen. Der Space laeuft, der naechste Versuch bindet an."""
    from spaces.coding import openfang_anbindung
    _mit_agent(auftrag)
    schritte.anbinden_fehler = openfang_anbindung.AnbindungFehler("OpenFang ist nicht erreichbar (Vorlagen neu laden).")
    eintrag = _befoerdern(auftrag, schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["nachholen"]["teil"] == "openfang"
    assert eintrag["nachholen"]["grund"] == "OpenFang ist nicht erreichbar (Vorlagen neu laden)."
    schritte.anbinden_fehler = None
    assert custom_space.nachholen_faellige(schritte=schritte, sofort=True) == ["notizen"]
    eintrag = custom_ablage.eintrag("notizen")
    assert eintrag["anbindung"]["openfang"] == "angebunden" and "nachholen" not in eintrag

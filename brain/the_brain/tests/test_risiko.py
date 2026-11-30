"""Risikoklasse je Faehigkeit (Gehirn-Plan, Schritt 3b)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import risiko  # noqa: E402

FAEHIGKEITEN = yaml.safe_load(risiko.PFAD.read_text(encoding="utf-8"))


def test_jede_faehigkeit_hat_eine_gueltige_angabe():
    ohne = [e.get("capability") for e in FAEHIGKEITEN if risiko.lesen_angabe(e.get("risiko"))[0] is None]
    assert ohne == []
    assert risiko.uebersicht()["faehigkeiten"] == len(FAEHIGKEITEN) and risiko.uebersicht()["ohne_angabe"] == 0


@pytest.mark.parametrize("wert, erwartet", [
    ("lesen", ("lesen", True)), ("lesen?", ("lesen", False)), (" Umkehrbar ? ", ("umkehrbar", False)),
    ("heikel", ("heikel", True)), ("harmlos", (None, False)), ("", (None, False)), (None, (None, False)),
    (True, (None, False)), ("?", (None, False)),
])
def test_angabe_lesen(wert, erwartet):
    assert risiko.lesen_angabe(wert) == erwartet


def test_ein_vorschlag_gilt_nicht_bis_er_durchgesehen_ist(tmp_path):
    datei = tmp_path / "f.yaml"
    datei.write_text(yaml.safe_dump([
        {"capability": "a_list", "risiko": "lesen?"}, {"capability": "b_list", "risiko": "lesen"},
        {"capability": "c_update", "risiko": "umkehrbar"}, {"capability": "d", "risiko": "harmlos"},
        {"capability": "e"}, {"capability": "f_delete", "risiko": "heikel?"}]), encoding="utf-8")
    assert risiko.vorschlag("a_list", datei) == ("lesen", False) and risiko.klasse("a_list", datei) == "heikel"
    assert risiko.klasse("b_list", datei) == "lesen" and risiko.klasse("c_update", datei) == "umkehrbar"
    for name in ("d", "e", "f_delete", "gibt_es_nicht", None, 7):
        assert risiko.klasse(name, datei) == "heikel"
    assert risiko.uebersicht(datei) == {"faehigkeiten": 6, "ohne_angabe": 2,
                                        "vorgeschlagen": {"lesen": 1, "umkehrbar": 0, "heikel": 1},
                                        "durchgesehen": {"lesen": 1, "umkehrbar": 1, "heikel": 0}}
    assert risiko.klasse("b_list", tmp_path / "fehlt.yaml") == "heikel"
    datei.write_text("kein: [gueltiges", encoding="utf-8")
    assert risiko.klasse("b_list", datei) == "heikel"


def test_heute_gilt_fuer_alle_faehigkeiten_heikel_bis_zur_durchsicht():
    # Der Betreiber sieht die Vorschlaege durch. Bis dahin darf keine Faehigkeit als lesend
    # oder umkehrbar GELTEN. Wer hier eine Angabe ohne Fragezeichen eintraegt, hat sie
    # durchgesehen - dann diesen Test um genau diese Namen erweitern.
    durchgesehen = sorted(e["capability"] for e in FAEHIGKEITEN if risiko.lesen_angabe(e.get("risiko"))[1])
    assert durchgesehen == []
    assert {risiko.klasse(e["capability"]) for e in FAEHIGKEITEN} == {"heikel"}


def test_was_loescht_versendet_oder_ohne_ziel_ist_ist_nie_niedriger_als_heikel():
    gefaehrlich = re.compile(r"(delete|remove|loesch|send|publish|pay|bestell|promote|deploy|cron|stop)", re.I)
    for e in FAEHIGKEITEN:
        angabe, _ = risiko.lesen_angabe(e.get("risiko"))
        if gefaehrlich.search(e["capability"]) or not e.get("execution_target"):
            assert angabe == "heikel", e["capability"]
        ziel = str(e.get("execution_target") or "").split(":", 1)[0]
        if ziel and ziel not in ("direct", "supabase", "mcp"):
            assert angabe == "heikel", e["capability"]        # ein Agent oder ein fremder Dienst arbeitet frei


def test_die_datei_laesst_sich_weiter_als_liste_laden_und_der_router_stoert_sich_nicht_am_feld():
    from core.capability_router import CapabilityRouter

    assert isinstance(FAEHIGKEITEN, list) and all(isinstance(e, dict) for e in FAEHIGKEITEN)
    router = CapabilityRouter(registry_path=risiko.PFAD)
    aktiv = [e for e in FAEHIGKEITEN if e.get("enabled") is not False and e.get("match_patterns")]
    assert len(router._capabilities) == len(aktiv) and router._stats["load_errors"] == 0

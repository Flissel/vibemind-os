"""Einordnung der offenen Bubble per festem Satz (idea.einordnen). Ohne Netz; Namen erfunden."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import coding_auftrag, verstehen  # noqa: E402
from core import ideen_abkuerzung as abk  # noqa: E402
from core.ideen_fest_contract import feste_argumente, nachpruefung, pruefe_zustand  # noqa: E402

BUBBLE = "b0b1e001"
KONTEXT = {"space": "ideas", "bubble": {"id": BUBBLE, "title": "Stadtfest"},
           "cards": [{"id": "a0000001", "title": "Bühnenplan"}, {"id": "a0000002", "title": "Sponsoren"}],
           "selection": ["a0000002"], "last_id": "a0000001"}
ZURUECK = " Mit „Zurück“ nimmst du das zurück."
# Die Saetze der Knoepfe, woertlich wie im Preload der App (SENTENCE_BUTTONS, bubble-cat-<wert>).
SAETZE = [
    ("Ordne diese Bubble als Marketing ein", "marketing",
     "Diese Bubble ist jetzt als Marketing eingeordnet. Marketing-Ideen werden nicht bewertet und nicht befördert."),
    ("Ordne diese Bubble als Crowdfunding ein", "crowdfunding", "Diese Bubble ist jetzt als Crowdfunding eingeordnet."),
    ("Ordne diese Bubble als Code-Projekt ein", "code_project", "Diese Bubble ist jetzt als Code-Projekt eingeordnet."),
    ("Ordne diese Bubble als Recherche ein", "research", "Diese Bubble ist jetzt als Recherche eingeordnet."),
    ("Ordne diese Bubble als Allgemein ein", "general", "Diese Bubble ist jetzt als Allgemein eingeordnet."),
    ("Nimm die Einordnung dieser Bubble weg", "", "Diese Bubble hat keine Einordnung mehr."),
]


@pytest.fixture(autouse=True)
def _leer():
    abk._OFFEN.clear()
    yield
    abk._OFFEN.clear()


def _quittung(inhalt):
    return {"content": [{"type": "text", "text": json.dumps(inhalt)}], "isError": False}


@pytest.mark.parametrize("satz, wert, antwort", SAETZE)
def test_satz_des_knopfs_wird_zum_festen_aufruf(satz, wert, antwort) -> None:
    treffer = abk.loese(satz, KONTEXT)
    assert treffer == {"ereignis": "idea.einordnen", "capability": "idea.einordnen",
                       "argumente": {"bubble_id": BUBBLE, "einordnung": wert}, "antwort": antwort + ZURUECK}
    assert feste_argumente("idea.einordnen", abk.arg_vorlage(treffer["argumente"])) == (treffer["argumente"], "")
    # Der Satz im Chat nach dem Schritt ist genau diese Antwort.
    assert abk.antwort_fuer_schritt("idea.einordnen", True, _quittung(treffer["argumente"]), None,
                                    treffer["antwort"], KONTEXT) == treffer["antwort"]


@pytest.mark.parametrize("satz, wert", [
    ("ordne diese idee als marketing ein.", "marketing"),
    ("Ordne die Bubble als MARKETING ein!", "marketing"),
    ("Bitte ordne diese Bubble als „Marketing“ ein", "marketing"),
    ("Ordne diese Bubble bitte als Crowdfunding ein", "crowdfunding"),
    ("Ordne diese Bubble als Code Projekt ein", "code_project"),
    ("Ordne diese Idee als Softwareprojekt ein", "code_project"),
    ("Ordne diese Bubble als Forschung ein", "research"),
    ("nimm die einordnung dieser idee weg", ""),
    ("Bitte nimm die Einordnung der Bubble weg", ""),
    ("Nimm bitte die Einordnung weg", ""),
])
def test_andere_schreibweisen(satz, wert) -> None:
    treffer = abk.loese(satz, KONTEXT)
    assert (treffer["ereignis"], treffer["argumente"]) == (
        "idea.einordnen", {"bubble_id": BUBBLE, "einordnung": wert})


@pytest.mark.parametrize("wort", ["Quatsch", "Marketing und Recherche", "marketing-kram", "x" * 200])
def test_unbekannte_einordnung_fragt_zurueck_und_nennt_die_fuenf(wort) -> None:
    treffer = abk.loese(f"Ordne diese Bubble als {wort} ein", KONTEXT)
    assert set(treffer) == {"rueckfrage"}
    for name in ("Marketing", "Crowdfunding", "Code-Projekt", "Recherche", "Allgemein"):
        assert name in treffer["rueckfrage"]
    assert "geändert habe ich nichts" in treffer["rueckfrage"] and len(treffer["rueckfrage"]) < 300


@pytest.mark.parametrize("satz", ["Ordne diese Bubble als Marketing ein", "Nimm die Einordnung dieser Bubble weg"])
@pytest.mark.parametrize("bubble, teil", [
    (None, "muss eine Bubble offen sein"),
    ({"id": "1", "title": "Stadtfest"}, "welche Bubble offen ist"),      # lokale Zaehlnummer der App
])
def test_ohne_offene_bubble_kein_aufruf(satz, bubble, teil) -> None:
    treffer = abk.loese(satz, {**KONTEXT, "bubble": bubble})
    assert set(treffer) == {"rueckfrage"} and teil in treffer["rueckfrage"]


@pytest.mark.parametrize("satz, ereignis", [
    ("Ordne die Notizen im Raster", "idea.arrange"),
    ("Ordne die Karten", "idea.arrange"),
    ("Ordne die Ideen nach Thema", "idea.group"),
    ("Schätze diese Bubble ein", "idea.summarize"),
    ("Schätze Sponsoren ein", "idea.explain"),
    ("Nimm Sponsoren als Wurzel weg", "idea.root"),
    ("Lösche die Wurzel dieser Bubble", "idea.root"),
    ("Entferne die Karte Sponsoren", "idea.delete"),
    ("Lösche diese Bubble", "bubble.delete"),
    ("Lösche die Begründung 1", "idea.rate_reason_delete"),
    ("Bewerte diese Bubble", "idea.bewerten"),
    ("Befördere diese Bubble", "bubble.promote"),
    ("Halt fest: Ordne diese Bubble als Marketing ein", "idea.create"),
    # Eine Karte hat keine Einordnung, und eine andere als die offene Bubble wird nie getroffen.
    ("Ordne diese Karte als Marketing ein", None),
    ("Ordne Sponsoren als Marketing ein", None),
    ("Ordne die Idee Sponsoren als Marketing ein", None),
    ("Ordne die Bubble Messe als Marketing ein", None),
    ("Ordne diese Idee ein", None),
    ("Nimm die Karte weg", None),
])
def test_nachbarsaetze_bleiben_wie_sie_waren(satz, ereignis) -> None:
    treffer = abk.loese(satz, KONTEXT)
    assert (treffer or {}).get("ereignis") == ereignis


@pytest.mark.parametrize("satz", [satz for satz, _wert, _antwort in SAETZE])
def test_kein_frueherer_weg_faengt_den_satz_ab(satz) -> None:
    """Was der Router vor den Ideen-Saetzen prueft (Bauauftrag, feste Lesefrage, Bubble im Satz)."""
    assert coding_auftrag.ist_bauauftrag(satz, "ideas") is False
    assert not verstehen.feste_lesefrage(satz, "ideas")
    assert verstehen.bubble_aus_dem_satz(satz) is False


@pytest.mark.parametrize("argumente, grund", [
    ({"bubble_id": BUBBLE}, "clarification required: bubble_id, einordnung"),
    ({"einordnung": ""}, "clarification required: bubble_id, einordnung"),
    ({"bubble_id": BUBBLE, "einordnung": "werbung"}, "clarification required: einordnung is invalid"),
    ({"bubble_id": BUBBLE, "einordnung": None}, "clarification required: einordnung is invalid"),
    ({"bubble_id": BUBBLE, "einordnung": " "}, "clarification required: einordnung is invalid"),
    ({"bubble_id": BUBBLE, "einordnung": "marketing", "channels": []}, "clarification required: unknown field channels"),
])
def test_vertrag_lehnt_andere_argumente_ab(argumente, grund) -> None:
    assert feste_argumente("idea.einordnen", argumente) == (None, grund)


def test_eine_falsche_einordnung_hat_einen_deutschen_satz() -> None:
    assert abk.fehlersatz("clarification required: einordnung is invalid", "idea.einordnen") == (
        "Diese Angabe ist ungültig: die Einordnung.")


@pytest.mark.parametrize("wert, gespeichert, fremd", [("marketing", "marketing", None), ("", None, "marketing")])
def test_nachpruefung_liest_die_spalte_category(wert, gespeichert, fremd) -> None:
    argumente = {"bubble_id": BUBBLE, "einordnung": wert, "aenderung_id": "ideen_1"}
    erwartet, grund = nachpruefung("idea.einordnen", argumente, _quittung({"bubble_id": BUBBLE, "einordnung": wert}))
    assert (erwartet, grund) == ({"art": "zeile", "tabelle": "ideas", "id": BUBBLE,
                                  "felder": {"category": gespeichert}}, "")
    assert pruefe_zustand(erwartet, lambda t, f: [{"id": BUBBLE, "category": gespeichert}])[0] is True
    assert pruefe_zustand(erwartet, lambda t, f: [{"id": BUBBLE, "category": fremd}])[0] is False


@pytest.mark.parametrize("quittung", [
    {"bubble_id": "b0b1e002", "einordnung": "marketing"},
    {"bubble_id": BUBBLE, "einordnung": "general"},
    {"bubble_id": BUBBLE, "einordnung": ""},
    {"bubble_id": BUBBLE},
    {"einordnung": "marketing"},
    [],
    {"error": "bubble_not_found"},
])
def test_falsche_quittung_ist_kein_erfolg(quittung) -> None:
    argumente = {"bubble_id": BUBBLE, "einordnung": "marketing"}
    assert nachpruefung("idea.einordnen", argumente, _quittung(quittung))[0] is None


def test_fehlende_einordnung_in_der_quittung_ist_auch_beim_wegnehmen_kein_erfolg() -> None:
    argumente = {"bubble_id": BUBBLE, "einordnung": ""}
    for quittung in ({"bubble_id": BUBBLE}, {"bubble_id": BUBBLE, "einordnung": None}):
        assert nachpruefung("idea.einordnen", argumente, _quittung(quittung))[0] is None


def test_die_app_bleibt_in_der_bubble() -> None:
    argumente = {"bubble_id": BUBBLE, "einordnung": ""}
    assert abk.ziel_fuer_schritt("idea.einordnen", True, argumente, _quittung(argumente), KONTEXT) == {
        "space": "ideas", "bubble_id": BUBBLE, "node_id": None}


def test_werte_wie_im_ideen_server() -> None:
    import re

    from core.ideen_fest_contract import EINORDNUNGEN

    quelle = (Path(__file__).resolve().parents[3] / "spaces" / "ideas" / "mcp_server.py").read_text(encoding="utf-8")
    zeile = re.search(r"^BUBBLE_CATEGORIES = \(([^)]*)\)", quelle, re.MULTILINE)
    assert EINORDNUNGEN == ("", *re.findall(r'"([a-z_]+)"', zeile.group(1)))

"""Gate checks of the chain (spaces/shuttles/tore.py). All cards are invented."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("tore", Path(__file__).resolve().parents[1] / "tore.py")
tore = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tore)


def _karte(kennung, titel, text="", **mehr):
    return {"id": kennung, "node_type": "note", "title": titel, "content": text, "metadata": {}, **mehr}


def test_rueckverfolgung_zaehlt_nicht_gewollt_und_nicht_abgedeckt() -> None:
    elemente = [{"id": "REQ-001", "quellen": ["k1"]}, {"id": "REQ-002", "quellen": ["k9"]},
                {"id": "REQ-003", "quellen": []}]
    spur = tore.rueckverfolgung(elemente, ["k1", "k2"])
    assert spur["nicht_gewollt"] == ["REQ-002", "REQ-003"]
    assert spur["verweise_ins_leere"] == [{"element": "REQ-002", "verweis": "k9"}]
    assert spur["nicht_abgedeckt"] == ["k2"]
    assert spur["anteil_rueckverfolgbar"] == 0.333 and spur["anteil_abgedeckt"] == 0.5


def test_rueckverfolgung_ohne_elemente() -> None:
    spur = tore.rueckverfolgung([], ["k1"])
    assert spur["anteil_rueckverfolgbar"] is None and spur["nicht_abgedeckt"] == ["k1"]


def test_dubletten_titel_und_text() -> None:
    text = "Die Stadtbahn verkauft Tickets am Automaten und in der App fuer alle Zonen der Region heute"
    karten = [_karte("a", "Preismodell"), _karte("b", "preismodell!"), _karte("c", "Preismodelle"),
              _karte("d", "Verkauf", text), _karte("e", "Vertrieb", text + " auch"), _karte("f", "Anderes", "x")]
    paare = {(p["a"], p["b"]): p["grund"] for p in tore.dubletten(karten)}
    assert paare[("a", "b")] == "gleicher Titel"
    assert paare[("a", "c")] == "fast gleicher Titel"
    assert paare[("d", "e")] == "fast gleicher Text"
    assert not any("f" in k for k in paare)


def test_widerspruchs_kandidaten_nur_bei_verschiedenen_zahlen() -> None:
    karten = [_karte("a", "Preis Monatskarte", "Die Monatskarte kostet 49 € im Monat."),
              _karte("b", "Preis Monatskarte", "Die Monatskarte kostet 58 € im Monat."),
              _karte("c", "Laufzeit", "Pilot 6 Monate"), _karte("d", "Laufzeit", "Pilot 6 Monate")]
    paare = tore.dubletten(karten)
    kandidaten = tore.widerspruchs_kandidaten(karten, paare)
    assert [(k["a"], k["b"]) for k in kandidaten] == [("a", "b")]
    assert kandidaten[0]["nur_in_a"] == ["49 €"] and kandidaten[0]["nur_in_b"] == ["58 €"]


def test_prueflist_stufen() -> None:
    karten = [_karte("1", "Zielgruppe Fahrgäste"), _karte("2", "Nutzer Pendler"), _karte("3", "Rolle Kontrolleur"),
              _karte("4", "DSGVO")]
    stand = tore.abschnitte_der_prueflist(karten)
    assert stand["Nutzer und Rollen"]["stand"] == "ausreichend"
    assert stand["Recht und Sicherheit"]["stand"] == "dünn"
    assert stand["Abnahme und Messung"]["stand"] == "fehlt"


def test_tor1_white_paper_unverbunden_leer() -> None:
    karten = [
        _karte("k1", "Ziel", "Ein Ticket fuer alle Verkehrsmittel der Region, einfach in der App kaufen und zeigen."),
        _karte("k2", "Nutzer", "Pendler, Gelegenheitsfahrer und Touristen mit Smartphone oder Chipkarte im Alltag."),
        _karte("k3", "", ""),
        {"id": "wp", "node_type": "dokument", "title": "White Paper", "content": "# Teil 1\n## Ziel\ntext\n## Nutzer",
         "metadata": {"art": "white_paper", "quellen": ["k1", "kx"]}, "updated_at": "2026-11-20"},
    ]
    kanten = [{"from_node_id": "k1", "to_node_id": "k2"}]
    t = tore.tor1(karten, kanten)
    assert (t["notizen"], t["dokumente"], t["white_papers"]) == (3, 1, 1)
    assert t["unverbunden"] == ["k3"] and t["leer"] == ["k3"] and t["duenn"] == []
    wp = t["white_paper"]
    assert wp["abschnitte"] == 3 and wp["quellen"] == 2 and wp["quellen_ins_leere"] == 1
    assert wp["karten_nicht_im_white_paper"] == ["k2", "k3"]


def test_tor1_ohne_white_paper() -> None:
    assert tore.tor1([_karte("k1", "Ziel")], [])["white_paper"] is None


def test_leer_und_duenn() -> None:
    karten = [_karte("a", "BVG_API", "API"), _karte("b", "Tarif", "Normalpreis 58 Euro"),
              _karte("c", "Ziel", "Ein Ticket fuer alle Verkehrsmittel der Region, in der App gekauft.")]
    t = tore.tor1(karten, [])
    assert t["leer"] == ["a"] and t["duenn"] == ["b"]


def test_sinnpruefung_besteht_und_faellt() -> None:
    gut = [_karte("k1", "Ziel", "Ein Ticket fuer alle Verkehrsmittel der Region kaufen."),
           _karte("k2", "Nutzer", "Pendler und Gelegenheitsfahrer mit Smartphone im Alltag."),
           {"id": "wp", "node_type": "dokument", "title": "White Paper", "content": "# Ziel",
            "metadata": {"art": "white_paper", "quellen": ["k1"]}}]
    kante = [{"from_node_id": "k1", "to_node_id": "k2"}]
    ok = tore.sinnpruefung(gut, kante, {"score": 7})
    assert ok["bestanden"] and ok["gruende"] == [] and ok["zahlen"]["anteil_im_white_paper"] == 0.5
    schlecht = tore.sinnpruefung(gut[:2] + [_karte("k3", "API", "")], kante, None)
    assert not schlecht["bestanden"]
    assert schlecht["gruende"] == ["leere_karten:1", "lose_karten:1", "keine_bewertung", "kein_white_paper"]
    assert schlecht["leer"] == ["k3"] and schlecht["lose"] == ["k3"]
    assert tore.sinnpruefung([], [], {"x": 1}, white_paper_pflicht=False)["gruende"] == ["keine_karten"]
    assert "kein_white_paper" in tore.sinnpruefung(gut[:2], kante, {"score": 1}, white_paper_pflicht=False)["hinweise"]


def test_bewertung_null_ist_eine_bewertung() -> None:
    assert tore.regeln.hat_bewertung({"score": 0}) and tore.regeln.hat_bewertung(0)
    assert not tore.regeln.hat_bewertung(None) and not tore.regeln.hat_bewertung({"score": None})


def test_gruppenkopf_zaehlt_nicht() -> None:
    kopf = {"id": "g", "node_type": "note", "title": "Sponsoren", "content": "", "metadata": {"gruppen_kopf": True}}
    karte = _karte("k1", "Hauptsponsor", "Die Brauerei zahlt das Buehnenzelt und die Getraenke.")
    s = tore.sinnpruefung([kopf, karte], [{"from_node_id": "g", "to_node_id": "k1"}], {"score": 5},
                          white_paper_pflicht=False)
    assert s["bestanden"] and s["zahlen"]["notizen"] == 1
    t = tore.tor1([kopf, karte], [])
    assert t["notizen"] == 1 and t["leer"] == [] and t["unverbunden"] == ["k1"]

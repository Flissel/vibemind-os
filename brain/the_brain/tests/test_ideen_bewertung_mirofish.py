"""Bewertung einer Bubble durch MiroFish: Anlegen, Starten, Ergebnis pruefen, Nachfassen (ohne Modell).

Nur Attrappen, alle Namen erfunden. MiroFish, Auftragstabelle und Ideen-Server sind ersetzt.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import agent_auftraege as aa  # noqa: E402
from core import ideen_abkuerzung as abk  # noqa: E402
from core import ideen_bewertung_mirofish as mf  # noqa: E402
from core import ideen_dokument as dok  # noqa: E402
from core.ideen_rueckweg import RueckwegFehler  # noqa: E402

BUBBLE = {"id": "b0b1e001", "title": "Stadtfest"}
KARTEN = [
    {"id": "a0000001", "title": "Bühnenplan", "content": "Zwei Bühnen am Samstag ab Mittag.", "node_type": "note",
     "linked_idea_id": "b0b1e001", "x": 0, "y": 0},
    {"id": "a0000002", "title": "Sponsoren", "content": "Drei Zusagen, Frist bis März.", "node_type": "note",
     "linked_idea_id": "b0b1e001", "x": 0, "y": 100},
    {"id": "a0000003", "title": "White Paper: Stadtfest", "content": "# White Paper\nBühnen und Sponsoren.",
     "node_type": "dokument", "linked_idea_id": "b0b1e001", "metadata": {"art": "white_paper"},
     "updated_at": "2026-11-25"},
]
KANTEN = [{"id": "e1", "from_node_id": "a0000001", "to_node_id": "a0000002", "edge_type": "related"},
          {"id": "e2", "from_node_id": "a0000002", "to_node_id": "b0000099", "edge_type": "related"}]
TASK = "0f1e2d3c4b5a49878a6b5c4d"


class _Lesen(dok.Lesen):
    def __init__(self, karten=None):
        self._karten = karten if karten is not None else KARTEN

    def bubble(self, kennung):
        return dict(BUBBLE) if kennung == BUBBLE["id"] else None

    def bubbles_mit_titel(self, titel):
        return [dict(BUBBLE)]

    def karten_der_bubble(self, kennung):
        return [dict(k) for k in self._karten]

    def karten(self, kennungen):
        return [dict(k) for k in self._karten if k["id"] in kennungen]

    def kanten(self, kennungen):
        return [dict(k) for k in KANTEN]


class _Tabelle:
    def __init__(self, laufend=None, kaputt=False):
        self.angelegt, self.uebergaben, self.geschlossen, self.beansprucht = [], [], [], []
        self.laufend = laufend or []
        self.kaputt = kaputt

    def anlegen(self, **kw):
        if self.kaputt:
            raise RuntimeError("weg")
        self.angelegt.append(kw)
        return "c0ffee0001"

    def uebergabe_setzen(self, auftrag_id, uebergabe):
        self.uebergaben.append((auftrag_id, uebergabe))

    def recherche_abschliessen(self, auftrag_id, status, pruefung):
        self.geschlossen.append((auftrag_id, status, pruefung))
        return True

    def pruefung_setzen(self, auftrag_id, pruefung):
        if auftrag_id in self.beansprucht:
            return False
        self.beansprucht.append(auftrag_id)
        return True

    def mirofish_laufend(self):
        return self.laufend


def _vorbereitet(**umgebung):
    return mf.vorbereiten(BUBBLE, _Lesen(), umgebung=umgebung)


# ── Einstellungen ────────────────────────────────────────────────────────────

def test_jede_bewertung_geht_an_mirofish():
    # Entscheid des Betreibers (26.11.2026): ein Knopf, der alte Weg ueber brain-ideas ist stillgelegt.
    assert mf.ueber_mirofish({}, {}) is True
    assert mf.ueber_mirofish({"schnell": True}, {"VIBEMIND_BEWERTUNG_QUELLE": "agent",
                                                 "VIBEMIND_SCHNELL_BEWERTEN": "1"}) is True
    assert mf.grenze_bytes({}) == 400 * 1024 and mf.grenze_bytes({mf.GRENZE_EINSTELLUNG: "50"}) == 50 * 1024
    assert mf.grenze_bytes({mf.GRENZE_EINSTELLUNG: "viel"}) == 400 * 1024


def test_schnell_bewerten_gibt_es_nicht_mehr(monkeypatch):
    kontext = {"space": "ideas", "bubble": {"id": "b0b1e001", "title": "Stadtfest"}, "cards": []}
    monkeypatch.setenv("VIBEMIND_SCHNELL_BEWERTEN", "1")
    for satz in ("Schnell bewerten", "Bewerte diese Bubble schnell"):
        treffer = abk.loese(satz, kontext)
        assert treffer is None or "schnell" not in (treffer.get("argumente") or {}), satz
    treffer = abk.loese("Bewerte diese Bubble", kontext)
    assert treffer["ereignis"] == "idea.bewerten" and treffer["argumente"] == {"bubble_id": "b0b1e001"}

def test_vorbereiten_gibt_kuerzel_vollen_text_und_kartenstand():
    anfrage, rueckweg = _vorbereitet()
    assert [k["k"] for k in anfrage["karten"]] == ["K1", "K2"]
    assert anfrage["karten"][1] == {"k": "K2", "titel": "Sponsoren", "text": "Drei Zusagen, Frist bis März."}
    assert anfrage["verbindungen"] == [["K1", "K2", "related"]]      # die Kante in eine andere Bubble faellt weg
    assert "Bühnen und Sponsoren." in anfrage["white_paper"]
    assert "a0000001" not in str(anfrage)                              # MiroFish sieht keine Kennungen
    assert rueckweg["kuerzel"] == {"K1": "a0000001", "K2": "a0000002"}
    assert rueckweg["kartenstand"] == anfrage["kartenstand"] and mf.rueckweg_gueltig(rueckweg)


def test_zu_gross_wird_abgesagt_ohne_kuerzen():
    lang = [{**KARTEN[0], "content": "Bühne " * 400}, *KARTEN[1:]]
    with pytest.raises(RueckwegFehler, match=r"mit \d KB zu groß für eine Bewertung \(höchstens 1 KB\); "
                                             "gekürzt wird nicht"):
        mf.vorbereiten(BUBBLE, _Lesen(karten=lang), umgebung={mf.GRENZE_EINSTELLUNG: "1"})
    mf.vorbereiten(BUBBLE, _Lesen(karten=lang), umgebung={})          # mit der Vorgabe 400 KB geht sie durch


def test_ohne_karten_nichts_zu_bewerten():
    with pytest.raises(RueckwegFehler, match="keine Karten"):
        mf.vorbereiten(BUBBLE, _Lesen(karten=[KARTEN[2]]), umgebung={})


# ── Starten ──────────────────────────────────────────────────────────────────

def _bewertung(tabelle, senden):
    anfrage, rueckweg = _vorbereitet()
    return mf.MiroFishBewertung(anfrage, rueckweg, trace_id="t1", plan_id="p1", hop_id="s1",
                                antwortkanal={"art": "api"}, tabelle=tabelle, senden=senden)


def test_start_legt_laufende_zeile_an_und_merkt_die_aufgabe():
    gesendet = []

    def senden(methode, pfad, koerper):
        gesendet.append((methode, pfad, koerper))
        return 202, {"success": True, "data": {"task_id": TASK, "aufrufe_geschaetzt": 5, "aufrufe_hoechstens": 10}}

    tabelle = _Tabelle()
    aus = _bewertung(tabelle, senden).call_with_arg("egal")
    assert aus["pending"] is True and aus["result"]["auftrag_id"].startswith("c0ffee00")
    assert "5 Abo-Aufrufe, höchstens 10" in aus["result"]["hinweis"]
    zeile = tabelle.angelegt[0]
    assert zeile["status"] == "laeuft" and zeile["agent"] == "mirofish" and zeile["capability"] == "idea.bewerten"
    assert gesendet[0][:2] == ("POST", "/api/bubble/evaluate") and gesendet[0][2]["karten"][0]["k"] == "K1"
    uebergabe = tabelle.uebergaben[0][1]["mirofish_bewertung"]
    assert uebergabe["task_id"] == TASK and uebergabe["rueckweg"]["vertrag"] == "bewerten_mirofish"
    assert tabelle.geschlossen == []


@pytest.mark.parametrize("antwort, satz", [
    ((0, None), "MiroFish ist gerade nicht erreichbar"),
    ((503, None), "MiroFish ist gerade nicht erreichbar"),
    ((400, {"success": False, "error": "Die Bubble hat 401 Karten, höchstens 400 gehen."}), "höchstens 400 gehen"),
    ((202, {"success": True, "data": {}}), "nicht angenommen"),
])
def test_start_scheitert_ehrlich_ohne_ausweichen(antwort, satz):
    tabelle = _Tabelle()
    aus = _bewertung(tabelle, lambda *a: antwort).call_with_arg(None)
    assert aus["ok"] is False and aus.get("pending") is not True and satz in aus["error"]
    assert aus["retryable"] is False
    (_, status, pruefung), = tabelle.geschlossen
    assert status == "fehler" and satz in pruefung["meldung"] and pruefung["kind"] == "mirofish_bewertung"


def test_ohne_tabelle_wird_mirofish_nicht_gefragt():
    gefragt = []
    aus = _bewertung(_Tabelle(kaputt=True), lambda *a: gefragt.append(a)).call_with_arg(None)
    assert aus["ok"] is False and "Auftragstabelle" in aus["error"] and gefragt == []


def test_quittung_nennt_den_hinweis():
    exec_result = {"pending": True, "executed": {"s1": {"pending": True, "capability": "idea.bewerten", "result": {
        "auftrag_id": "c0ffee00-1", "agent": "mirofish", "hinweis": "MiroFish bewertet, 5 Abo-Aufrufe."}}}}
    offen = aa.offene_auftraege(exec_result)
    assert offen[0]["hinweis"] == "MiroFish bewertet, 5 Abo-Aufrufe."
    assert aa.quittung(offen) == "Auftrag angenommen, Nr. c0ffee00. MiroFish bewertet, 5 Abo-Aufrufe."
    assert "zuständig: brain-ideas" in aa.quittung([{"auftrag_id": "x1", "agent": "brain-ideas"}])


# ── Ergebnis pruefen ─────────────────────────────────────────────────────────

def _sicht(punkte=(3, 3, 3, 3, 3), todos=None):
    return {"punkte": sum(punkte), "urteil": "K2 ist dünn.",
            "kriterien": [{"name": f"Kriterium {n}", "punkte": p, "begruendung": "Steht in K1."}
                          for n, p in enumerate(punkte, start=1)],
            "todos": todos if todos is not None else [
                {"titel": "K2 füllen", "fehlt": "Die Frist fehlt.", "karten": ["K2"], "punkte": 4,
                 "art": "karte_fuellen"}]}


def _ergebnis(rueckweg, **anders):
    sichten = {n: _sicht() for n in ("coding", "swe_design", "research", "rowboat", "ideas")}
    sichten.update(anders)
    return {"kartenstand": rueckweg["kartenstand"], "aufrufe": 6, "graph": {"knoten": 2}, "sichten": sichten,
            "score": 75}


def test_gutes_ergebnis_wird_ein_lauf_von_mirofish():
    _, rueckweg = _vorbereitet()
    lauf, satz = mf.ergebnis_pruefen(_ergebnis(rueckweg), rueckweg)
    assert satz == "" and lauf["quelle"] == "mirofish" and lauf["gekuerzt"] is False and lauf["aufrufe"] == 6
    assert lauf["sichten"]["coding"]["punkte"] == 15
    assert lauf["sichten"]["coding"]["urteil"] == "„Sponsoren“ ist dünn."
    assert lauf["sichten"]["coding"]["kriterien"][0]["begruendung"] == "Steht in „Bühnenplan“."
    assert lauf["todos"][0]["karten"] == ["a0000002"] and len(lauf["todos"]) == 5
    assert mf._regeln().lauf_fehler(lauf) == ""


@pytest.mark.parametrize("aendern, satz", [
    (lambda e: e.update(kartenstand="sha256:" + "0" * 64), "anderen Kartenstand"),
    (lambda e: e["sichten"]["coding"].update(punkte=16), "passen Punkte und Raster nicht"),
    (lambda e: e["sichten"]["research"]["kriterien"].pop(), "kein vollständiges Raster"),
    (lambda e: e["sichten"]["ideas"]["kriterien"][0].update(punkte=6), "vereinbarten Form"),
    (lambda e: e["sichten"]["ideas"]["todos"][0].update(karten=["K9"]), "Karte bezogen, die es nicht gibt"),
    (lambda e: e["sichten"].pop("rowboat"), "vereinbarten Form"),
    (lambda e: e.update(aufrufe=-1), "vereinbarten Form"),
])
def test_falsches_ergebnis_wird_nicht_gespeichert(aendern, satz):
    _, rueckweg = _vorbereitet()
    ergebnis = _ergebnis(rueckweg)
    aendern(ergebnis)
    lauf, text = mf.ergebnis_pruefen(ergebnis, rueckweg)
    assert lauf is None and satz in text


# ── Nachfassen ───────────────────────────────────────────────────────────────

def _zeile(rueckweg, task_id=TASK):
    return {"id": "c0ffee0001", "trace_id": "t1", "plan_id": "p1", "hop_id": "s1",
            "uebergabe": {"mirofish_bewertung": {"rueckweg": rueckweg, "task_id": task_id}}}


def _stand(status, daten=None):
    return lambda methode, pfad, koerper: (status, {"success": True, "data": daten} if daten is not None else None)


class _Rueckweg:
    def __init__(self, quittung_ok=True, fehler=None):
        self.aufrufe = []
        self.quittung_ok, self.fehler = quittung_ok, fehler

    def __call__(self, zeile):
        def aufruf(ereignis, argumente):
            if self.fehler:
                raise RuntimeError(self.fehler)
            self.aufrufe.append((ereignis, argumente))
            return {"ok": True}

        def pruefe(ereignis, argumente, quittung):
            return (True, "ok") if self.quittung_ok else (False, "nicht nachpruefbar")

        return {"aufruf": aufruf, "pruefe": pruefe}


def test_laeuft_noch_wartet():
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    z = mf.runde(tabelle, stand=_stand(200, {"status": "processing", "aufrufe": 2}), anschluss=_Rueckweg())
    assert z["mirofish_wartet"] == 1 and tabelle.geschlossen == [] and tabelle.beansprucht == []


def test_fertig_wird_gespeichert_mit_quelle_und_aufrufen():
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    schreiber = _Rueckweg()
    daten = {"status": "completed", "aufrufe": 6, "result": _ergebnis(rueckweg)}
    z = mf.runde(tabelle, stand=_stand(200, daten), anschluss=schreiber)
    assert z["mirofish_fertig"] == 1
    (ereignis, argumente), = schreiber.aufrufe
    assert ereignis == "idea.bewertung_speichern" and argumente["bubble_id"] == "b0b1e001"
    assert argumente["lauf"]["quelle"] == "mirofish" and argumente["kartenstand"] == rueckweg["kartenstand"]
    (_, status, pruefung), = tabelle.geschlossen
    assert status == "fertig" and pruefung["verified"] is True and pruefung["rueckweg"] == "geschrieben"
    assert pruefung["meldung"].startswith("Bewertung: 60 von 100 (75 von 125 Punkten: Coding 15, ")
    assert "Bewertet von MiroFish mit fünf Rollen, 6 Abo-Aufrufe." in pruefung["meldung"]
    assert "befördert wird erst" not in pruefung["meldung"]
    assert pruefung["aufrufe"] == 6 and pruefung["score"] == 60


def test_schon_beansprucht_wird_nicht_zweimal_geschrieben():
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    tabelle.beansprucht.append("c0ffee0001")
    schreiber = _Rueckweg()
    z = mf.runde(tabelle, stand=_stand(200, {"status": "completed", "aufrufe": 5, "result": _ergebnis(rueckweg)}),
                 anschluss=schreiber)
    assert schreiber.aufrufe == [] and tabelle.geschlossen == [] and z["mirofish_wartet"] == 1


@pytest.mark.parametrize("daten, satz", [
    ({"status": "failed", "aufrufe": 3, "error": "Wissenslage: kein gültiges JSON"},
     "MiroFish hat die Bewertung nicht abgeschlossen: Wissenslage: kein gültiges JSON Gespeichert ist nichts. "
     "Verbraucht: 3 Abo-Aufrufe."),
    ({"status": "failed", "aufrufe": 0, "error": "Coding: budget: Das Tagesbudget des Abo-Shims ist erschöpft."},
     "Das Tagesbudget für MiroFish ist erschöpft."),
])
def test_fehlgeschlagen_wird_ehrlich_geschlossen(daten, satz):
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    schreiber = _Rueckweg()
    mf.runde(tabelle, stand=_stand(200, daten), anschluss=schreiber)
    (_, status, pruefung), = tabelle.geschlossen
    assert status == "fehler" and satz in pruefung["meldung"] and schreiber.aufrufe == []


def test_unbekannte_aufgabe_und_kaputte_uebergabe():
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    mf.runde(tabelle, stand=_stand(404), anschluss=_Rueckweg())
    assert tabelle.geschlossen[0][2]["meldung"] == mf.UNBEKANNT
    tabelle = _Tabelle([_zeile(rueckweg, task_id=None)])
    mf.runde(tabelle, stand=_stand(200, {"status": "processing"}), anschluss=_Rueckweg())
    assert tabelle.geschlossen[0][2]["meldung"] == mf.NICHT_VERFOLGBAR


def test_nicht_erreichbar_bleibt_offen_fuer_die_naechste_runde():
    _, rueckweg = _vorbereitet()
    tabelle = _Tabelle([_zeile(rueckweg)])
    z = mf.runde(tabelle, stand=_stand(0), anschluss=_Rueckweg())
    assert z["fehler"] == 1 and tabelle.geschlossen == []


def test_falsches_ergebnis_und_herkunft_ohne_schluessel():
    _, rueckweg = _vorbereitet()
    kaputt = _ergebnis(rueckweg)
    kaputt["sichten"]["coding"]["punkte"] = 3
    tabelle = _Tabelle([_zeile(rueckweg)])
    mf.runde(tabelle, stand=_stand(200, {"status": "completed", "aufrufe": 5, "result": kaputt}),
             anschluss=_Rueckweg())
    assert "passen Punkte und Raster nicht" in tabelle.geschlossen[0][2]["meldung"]
    tabelle = _Tabelle([_zeile(rueckweg)])
    mf.runde(tabelle, stand=_stand(200, {"status": "completed", "aufrufe": 5, "result": _ergebnis(rueckweg)}),
             anschluss=_Rueckweg(fehler="herkunft_unbelegt: schluessel_fehlt"))
    (_, status, pruefung), = tabelle.geschlossen
    assert status == "fehler" and "Rückweg-Schlüssel" in pruefung["meldung"]


def test_nachfasser_fragt_mirofish_im_takt():
    from core.nachfasser import Nachfasser

    _, rueckweg = _vorbereitet()

    class Tabelle(_Tabelle):
        def zu_pruefen(self):
            return []

        def beendete_ohne_meldung(self):
            return []

        def abgelaufene_markieren(self):
            return 0

    tabelle = Tabelle([_zeile(rueckweg)])
    n = Nachfasser(tabelle, validator=None, router=None, plan_executor=None,
                   mirofish_anschluss=lambda: {"stand": _stand(200, {"status": "processing"}),
                                               "anschluss": _Rueckweg()})
    assert n.runde()["mirofish_wartet"] == 1


def test_todos_einer_sicht_bringen_hoechstens_das_fehlende():
    _, rueckweg = _vorbereitet()
    todos = [{"titel": f"T{n}", "fehlt": "x", "karten": ["K1"], "punkte": p, "art": "verbindung"}
             for n, p in enumerate((20, 15, 12, 12, 8))]
    ergebnis = _ergebnis(rueckweg, coding=_sicht(punkte=(2, 2, 2, 2, 1), todos=todos))
    lauf, _ = mf.ergebnis_pruefen(ergebnis, rueckweg)
    coding = [t["punkte"] for t in lauf["todos"] if t["sicht"] == "coding"]
    assert coding == [5, 3, 3, 3, 2] and sum(coding) == 25 - 9


# ── Ablehnung mit genauem Grund (erster Lauf im Betrieb, 26.11.2026) ─────────

@pytest.mark.parametrize("anders, grund", [
    (lambda e: e.pop("aufrufe"), "aufrufe fehlt"),
    (lambda e: e["sichten"].pop("ideas"), "fehlen: ideas"),
    (lambda e: e["sichten"]["coding"]["kriterien"].pop(), "raster unvollstaendig in Sicht coding (kriterien: 4"),
    (lambda e: e["sichten"]["research"]["kriterien"][1].update(punkte=9),
     "kriterium 2 in Sicht research: punkte (0-5) ungueltig"),
    (lambda e: e["sichten"]["rowboat"].update(punkte=3), "punkte der Sicht rowboat (3) ungleich Summe des Rasters (15)"),
    (lambda e: e["sichten"]["ideas"].update(urteil=""), "urteil in Sicht ideas"),
    (lambda e: e["sichten"]["swe_design"]["todos"][0].update(punkte=40),
     "todo 1 in Sicht swe_design ungueltig: punkte 40 ausserhalb 1-25"),
    (lambda e: e["sichten"]["coding"]["todos"][0].update(karten=["K99"]),
     "todo 1 in Sicht coding ungueltig: unbekannte Kuerzel K99"),
])
def test_ablehnung_nennt_den_genauen_grund(anders, grund):
    _, rueckweg = _vorbereitet()
    ergebnis = _ergebnis(rueckweg)
    anders(ergebnis)
    lauf, satz, ablehnung = mf.ergebnis_grund(ergebnis, rueckweg)
    assert lauf is None and satz and grund in ablehnung
    assert mf.ergebnis_pruefen(ergebnis, rueckweg) == (None, satz)


def test_abgelehntes_ergebnis_steht_mit_grund_in_pruefung_und_protokoll(caplog):
    _, rueckweg = _vorbereitet()
    ergebnis = _ergebnis(rueckweg)
    ergebnis["sichten"]["coding"]["kriterien"].pop()
    tabelle = _Tabelle([_zeile(rueckweg)])
    schreiber = _Rueckweg()
    with caplog.at_level("WARNING", logger=mf.logger.name):
        mf.runde(tabelle, stand=_stand(200, {"status": "completed", "aufrufe": 5, "result": ergebnis}),
                 anschluss=schreiber)
    assert schreiber.aufrufe == []
    (_, status, pruefung), = tabelle.geschlossen
    assert status == "fehler"
    assert pruefung["reason"].startswith("result rejected: raster unvollstaendig in Sicht coding")
    assert pruefung["ablehnung"].startswith("raster unvollstaendig in Sicht coding")
    assert any("raster unvollstaendig in Sicht coding" in r.getMessage() for r in caplog.records)


# ── Kuerzel durch lange Titel ersetzt: kuerzen statt ablehnen (Lauf im Betrieb, 27.11.2026) ──

_LANG = {"K1": "Ausleihe per App mit Anmeldung, Entsperren am Ständer und Rückgabe an jeder Station",
         "K2": "Wartung und Reparatur der Räder durch die Werkstatt im Depot am Stadtrand",
         "K3": "Partnerschaft mit den Stadtwerken für Strom und Stellflächen an den Haltestellen"}


def _rueckweg_lang():
    _, rueckweg = _vorbereitet()
    return {**rueckweg, "kuerzel_titel": dict(_LANG),
            "kuerzel": {k: f"a000000{n}" for n, k in enumerate(_LANG, start=1)}}


def test_begruendung_ueber_der_grenze_erst_nach_dem_ersetzen_wird_gekuerzt():
    rueckweg = _rueckweg_lang()
    grund = ("Die Schnittstellen zwischen K1 und K2 sind beschrieben, aber K3 nennt weder Datenformat noch "
             "Takt der Übergabe; offen bleibt, wer die Belegung der Stellflächen meldet und wie Störungen "
             "zurückfließen. Ohne die Angaben lässt sich keine verlässliche Anbindung bauen.")
    assert len(grund) == 263
    ergebnis = _ergebnis(rueckweg)
    ergebnis["sichten"]["coding"]["kriterien"][0]["begruendung"] = grund
    ergebnis["sichten"]["coding"]["urteil"] = ("K1, K2 und K3 tragen die Idee. " * 18).strip()
    for sicht in ergebnis["sichten"].values():
        for todo in sicht["todos"]:
            todo.update(karten=["K1"], titel="K1 mit K2 und K3 verbinden", fehlt="K3 fehlt. " + "K1 und K2. " * 30)
    lauf, satz, ablehnung = mf.ergebnis_grund(ergebnis, rueckweg)
    assert lauf is not None and satz == "" and ablehnung == "", ablehnung
    regeln = mf._regeln()
    neu = lauf["sichten"]["coding"]["kriterien"][0]["begruendung"]
    assert len(neu) <= regeln.KRITERIUM_GRUND_ZEICHEN and neu.endswith("…") and "„Ausleihe per App" in neu
    assert not neu[:-1].endswith(" ")                                   # an einer Wortgrenze, ohne Leerraum
    assert len(lauf["sichten"]["coding"]["urteil"]) <= regeln.URTEIL_ZEICHEN
    for todo in lauf["todos"]:
        assert len(todo["titel"]) <= regeln.TODO_TITEL_ZEICHEN and len(todo["fehlt"]) <= regeln.TODO_FEHLT_ZEICHEN
    assert regeln.lauf_fehler(lauf) == ""


def test_kuerzen_an_der_wortgrenze():
    from core.ideen_bewertung import kuerzen
    assert kuerzen("kurz", 10) == "kurz"
    assert kuerzen("eins zwei drei vier", 12) == "eins zwei…"
    assert kuerzen("x" * 20, 8) == "xxxxxxx…"                           # keine Wortgrenze: hart
    assert len(kuerzen("a, b, c, d, e, f", 9)) <= 9


# ── Stufe 1 (Betreiber, 29.11.2026): der Fortschritt einer Bewertung in /stand, nur lesen ──

def _gefragt(antworten):
    gefragt = []

    def lesen(methode, pfad, koerper):
        gefragt.append((methode, pfad, koerper))
        return antworten.pop(0)
    return gefragt, lesen


def test_fortschritt_liest_rollen_und_aufrufe_aus_mirofish():
    _, rueckweg = _vorbereitet()
    zeile = _zeile(rueckweg)
    gefragt, lesen = _gefragt([(200, {"success": True, "data": {
        "status": "processing", "progress": 59, "message": "Rolle 3 von 5 fertig (Research).", "aufrufe": 3}})])
    assert mf.fortschritt(zeile, stand=lesen) == {
        "meldung": "MiroFish: Rolle 3 von 5 fertig. Bisher 3 Abo-Aufrufe.",
        "fortschritt": {"rollen": 3, "von": 5, "aufrufe": 3, "prozent": 59}}
    assert gefragt == [("GET", f"/api/bubble/evaluate/{TASK}", None)], "nur lesen"


@pytest.mark.parametrize("daten, satz, rollen", [
    ({"status": "pending", "progress": 0, "aufrufe": 0}, "MiroFish: die Bewertung wartet auf den Start.", 0),
    ({"status": "processing", "progress": 5, "message": "Strukturgraph gebaut; die Rollen urteilen.", "aufrufe": 0},
     "MiroFish: die fünf Rollen urteilen.", 0),
    ({"status": "processing", "progress": 23, "message": "Rolle 1 von 5 fertig (Coding).", "aufrufe": 1},
     "MiroFish: Rolle 1 von 5 fertig. Bisher 1 Abo-Aufruf.", 1),
    ({"status": "completed", "progress": 100, "aufrufe": 6},
     "MiroFish ist fertig; das Ergebnis wird geprüft und gespeichert. Bisher 6 Abo-Aufrufe.", 5),
])
def test_fortschritt_je_zustand(daten, satz, rollen):
    _, rueckweg = _vorbereitet()
    _, lesen = _gefragt([(200, {"success": True, "data": daten})])
    aus = mf.fortschritt(_zeile(rueckweg), stand=lesen)
    assert aus["meldung"] == satz and aus["fortschritt"]["rollen"] == rollen


@pytest.mark.parametrize("antwort", [
    (0, None), (404, {"success": False}), (500, None), (200, {"success": True, "data": "x"}),
    (200, {"success": True, "data": {"status": "failed", "error": "Coding: kein gültiges JSON"}}),
    (200, {"success": True, "data": {"status": "seltsam"}}),
])
def test_fortschritt_ohne_lesbaren_stand_ist_none(antwort):
    _, rueckweg = _vorbereitet()
    _, lesen = _gefragt([antwort])
    assert mf.fortschritt(_zeile(rueckweg), stand=lesen) is None


def test_fortschritt_ohne_kennung_fragt_nicht_und_zahlen_ausserhalb_fallen_weg():
    _, rueckweg = _vorbereitet()
    gefragt, lesen = _gefragt([])
    assert mf.fortschritt(_zeile(rueckweg, task_id="../x"), stand=lesen) is None
    assert mf.fortschritt({"id": "c0ffee0001", "uebergabe": {}}, stand=lesen) is None
    assert gefragt == []
    _, lesen = _gefragt([(200, {"success": True, "data": {
        "status": "processing", "progress": 400, "message": "Rolle 9 von 7 fertig.", "aufrufe": True}})])
    assert mf.fortschritt(_zeile(rueckweg), stand=lesen) == {
        "meldung": "MiroFish: die fünf Rollen urteilen.", "fortschritt": {"rollen": 0, "von": 5}}


def test_stand_zeigt_fortschritt_einer_laufenden_bewertung_und_den_grund_einer_ablehnung(monkeypatch):
    from core import auftrag_stand as st

    _, rueckweg = _vorbereitet()
    kennung = "-".join(["0000c0de", "0000", "4000", "8000", "0000000000aa"])   # Form einer Auftrags-Kennung
    zeile = {**_zeile(rueckweg), "id": kennung, "status": "laeuft", "angelegt": "2026-11-29T10:00:00+00:00"}
    monkeypatch.setattr(mf, "http", lambda methode, pfad, koerper=None, timeout=mf.HTTP_S: (
        200, {"success": True, "data": {"status": "processing", "progress": 41,
                                        "message": "Rolle 2 von 5 fertig (Coding).", "aufrufe": 2}}))
    aus = st.stand(kennung, lambda _id: zeile)
    assert aus["stand"] == "laeuft"
    assert aus["meldung"] == "MiroFish: Rolle 2 von 5 fertig. Bisher 2 Abo-Aufrufe."
    assert aus["fortschritt"] == {"rollen": 2, "von": 5, "aufrufe": 2, "prozent": 41}

    abgelehnt = {**zeile, "status": "fehler", "beendet": "2026-11-29T10:01:00+00:00",
                 "pruefung": {"verified": False, "rueckweg": "fehler", "kind": "mirofish_bewertung",
                              "meldung": "Bei Coding passen Punkte und Raster nicht zusammen; gespeichert ist nichts.",
                              "reason": "result rejected: punkte der Sicht coding (12) ungleich Summe des Rasters (13)",
                              "ablehnung": "punkte der Sicht coding (12) ungleich Summe des Rasters (13)"}}
    aus = st.stand(kennung, lambda _id: abgelehnt)
    assert aus["stand"] == "fehler" and aus["ok"] is False
    assert aus["meldung"].startswith("Bei Coding passen Punkte und Raster nicht zusammen")
    assert aus["grund"] == "punkte der Sicht coding (12) ungleich Summe des Rasters (13)"
    assert "fortschritt" not in aus


def test_stand_anderer_auftraege_fragt_mirofish_nie(monkeypatch):
    from core import auftrag_stand as st

    def nie(*_a, **_k):
        raise AssertionError("MiroFish gefragt")
    monkeypatch.setattr(mf, "http", nie)
    kennung = "-".join(["0000c0de", "0000", "4000", "8000", "0000000000bb"])
    aus = st.stand(kennung, lambda _id: {"id": kennung, "status": "laeuft", "uebergabe": {"rueckweg": {}}})
    assert aus == {"stand": "laeuft", "auftrag_id": kennung}


# ── sicht_lesen: nur der Lese-Teil, ohne Auswertung ─────────────────────────────────────

def test_sicht_lesen_gibt_nur_data_zurueck():
    zeile = {"uebergabe": {mf.UEBERGABE: {"task_id": "abcdef12"}}}
    assert mf.sicht_lesen(zeile, stand=lambda *a: (200, {"data": {"status": "processing"}})) == {"status": "processing"}


@pytest.mark.parametrize("antwort", [(404, None), (0, None), (200, {"data": "x"}), (500, {"data": {}})])
def test_sicht_lesen_ohne_stand(antwort):
    zeile = {"uebergabe": {mf.UEBERGABE: {"task_id": "abcdef12"}}}
    assert mf.sicht_lesen(zeile, stand=lambda *a: antwort) is None


def test_sicht_lesen_ohne_kennung_fragt_nicht():
    gefragt = []
    assert mf.sicht_lesen({"uebergabe": {}}, stand=lambda *a: gefragt.append(a)) is None and not gefragt

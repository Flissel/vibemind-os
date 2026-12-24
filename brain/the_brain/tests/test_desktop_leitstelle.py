"""Die Leitstelle: eine Reihe, ein Auftrag zur Zeit, Stopp und Bericht (core/desktop_leitstelle.py)."""
from __future__ import annotations

import logging
import threading
import time

import pytest

from core.desktop_bericht import LEER
from core.desktop_freigabe import GESPROCHEN, GETIPPT, NUR_GETIPPT, RUECKFRAGE
from core.desktop_leitstelle import (
    ENDZUSTAENDE, MAX_BEENDET, MAX_WARTEND, MAX_ZEICHEN, PROZESSE, Leitstelle, mehrere_prozesse,
)


class Welt:
    """Attrappe hinter der Leitstelle: startet nichts, merkt sich alles."""

    def __init__(self):
        self.zeit = 1000.0
        self.laufend = None
        self.gestartet = []       # Texte in der Reihenfolge der Starts
        self.versuche = []        # Uhrzeit je Aufruf von starten
        self.antworten = []       # vorgegebene Antworten; leer heißt: der Start gelingt
        self.beim_start = None    # läuft innerhalb von starten, nach dem Beginn der Aufgabe
        self.angehalten = []
        self.anhalten_antwort = True

    def starten(self, auftrag):
        self.versuche.append(self.zeit)
        antwort = self.antworten.pop(0) if self.antworten else None
        if isinstance(antwort, Exception):
            raise antwort
        if antwort is None:
            self.gestartet.append(auftrag.text)
            self.laufend = f"dt-{auftrag.text}"
            antwort = {"ok": True, "task_id": self.laufend}
        if self.beim_start:
            self.beim_start(auftrag)
        return antwort

    def anhalten(self, task_id):
        self.angehalten.append(task_id)
        if isinstance(self.anhalten_antwort, Exception):
            raise self.anhalten_antwort
        return self.anhalten_antwort


@pytest.fixture(autouse=True)
def _lockere_schalter(monkeypatch):
    monkeypatch.delenv(RUECKFRAGE, raising=False)
    monkeypatch.delenv(NUR_GETIPPT, raising=False)
    monkeypatch.delenv(PROZESSE, raising=False)


@pytest.fixture
def welt():
    return Welt()


@pytest.fixture
def ls(welt):
    return Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=lambda: welt.laufend,
                      uhr=lambda: welt.zeit, mit_faden=False)


def auftrag(ls, text, **mehr):
    antwort = ls.annehmen(text, herkunft=GETIPPT, **mehr)
    assert antwort["ok"] is True
    return antwort["id"]


def ende(task_id, *, titel=None, zustand="fertig", grund="agent_meldet_fertig"):
    buch = {"id": task_id, "aufgabe": titel or task_id.removeprefix("dt-"), "zustand": zustand, "trocken": False,
            "begonnen": 1.0, "beendet": 13.0, "schritte": [{}, {}], "ergebnis": "Editor ist offen"}
    return {"task_id": task_id, "zustand": zustand, "grund": grund, "ergebnis": "", "trocken": False, "aufgabe": buch}


# --- Annehmen ------------------------------------------------------------------------------

def test_annehmen_nennt_kennung_und_platz(ls):
    erster = ls.annehmen("  Öffne   den\nEditor ", herkunft=GESPROCHEN, antwortweg="sprache")
    zweiter = ls.annehmen("B", herkunft=GETIPPT)
    assert {k: v for k, v in erster.items() if k != "id"} == {"ok": True, "zustand": "wartet", "platz": 1}
    assert zweiter["platz"] == 2 and zweiter["id"] != erster["id"]
    assert ls.stand(erster["id"]) == {
        "id": erster["id"], "zustand": "wartet", "platz": 1, "text": "Öffne den Editor", "task_id": None,
        "fertig": False, "bericht": None, "trocken": None, "grund": None, "ausfuehrer": None}
    assert ls.stand("da-gibt-es-nicht") is None


def test_der_starter_bekommt_die_belegte_herkunft_und_den_ausfuehrer(ls, welt):
    gesehen = []
    welt.beim_start = gesehen.append
    ls.annehmen("A", herkunft=None, antwortweg="app", ausfuehrer="zweiter")
    ls.schritt()
    a = gesehen[0]
    # None bleibt None: Der Plan-Ausführer bildet die Herkunft selbst ab.
    assert (a.herkunft, a.antwortweg, a.ausfuehrer, a.eingang) == (None, "app", "zweiter", 1000.0)


@pytest.mark.parametrize("wunsch", ["", "drittes", "Zweiter", 5, ["zweiter"]])
def test_ein_unbekannter_ausfuehrer_wird_nicht_angenommen(ls, wunsch):
    assert ls.annehmen("A", herkunft=GETIPPT, ausfuehrer=wunsch) == {"ok": False, "grund": "ausfuehrer_unbekannt"}
    assert ls.bericht()["offen"] == 0


@pytest.mark.parametrize("text", ["", "  \n ", None])
def test_leerer_text(ls, text):
    assert ls.annehmen(text, herkunft=GETIPPT) == {"ok": False, "grund": "leer"}


def test_zu_langer_text(ls):
    assert MAX_ZEICHEN == 500
    assert ls.annehmen("x" * 501, herkunft=GETIPPT) == {"ok": False, "grund": "zu_lang"}
    assert ls.annehmen("x" * 500, herkunft=GETIPPT)["ok"] is True


def test_der_sechste_wartende_wird_abgelehnt(ls):
    assert MAX_WARTEND == 5
    for n in range(5):
        auftrag(ls, f"A{n}")
    assert ls.annehmen("zu viel", herkunft=GETIPPT) == {"ok": False, "grund": "voll"}
    ls.schritt()                                   # einer läuft, ein Platz ist frei
    assert ls.annehmen("passt", herkunft=GETIPPT)["platz"] == 5


@pytest.mark.parametrize("schalter", [RUECKFRAGE, NUR_GETIPPT])
def test_ohne_nachweis_entscheidet_der_strenge_schalter(ls, monkeypatch, schalter):
    assert ls.annehmen("frei", herkunft=None)["ok"] is True
    monkeypatch.setenv(schalter, "1")
    assert ls.annehmen("A", herkunft=None) == {"ok": False, "grund": "herkunft"}
    assert ls.annehmen("A", herkunft=GESPROCHEN)["ok"] is True


def test_von_aussen_wird_auch_mit_nachweis_abgelehnt(ls):
    assert ls.annehmen("A", herkunft=GETIPPT, antwortweg="telegram") == {"ok": False, "grund": "herkunft"}


def test_nach_dem_schliessen_wird_nichts_mehr_angenommen(ls, welt):
    ls.schliessen()
    assert ls.annehmen("A", herkunft=GETIPPT) == {"ok": False, "grund": "geschlossen"}
    assert ls.bericht()["offen"] == 0


# --- Reihe ---------------------------------------------------------------------------------

def test_der_zweite_auftrag_wartet_und_startet_nach_dem_ende_des_ersten(ls, welt):
    a, b = auftrag(ls, "A"), auftrag(ls, "B")
    ls.schritt()
    assert welt.gestartet == ["A"]
    assert ls.stand(a)["zustand"] == "laeuft" and ls.stand(a)["task_id"] == "dt-A" and ls.stand(a)["platz"] is None
    assert ls.stand(b)["zustand"] == "wartet" and ls.stand(b)["platz"] == 1
    ls.melde_ende(ende("dt-A"))
    ls.schritt()                                   # das Ende ist da, die Schleife aber noch nicht ausgetragen
    assert welt.gestartet == ["A"]
    welt.laufend = None
    ls.schritt()
    assert welt.gestartet == ["A", "B"]
    stand = ls.stand(a)
    assert (stand["zustand"], stand["fertig"]) == ("fertig", True)
    assert stand["bericht"] == "Erledigt: A. Editor ist offen. (2 Schritte, 12 s)"
    assert (stand["trocken"], stand["grund"], stand["ausfuehrer"]) == (False, "agent_meldet_fertig", "schleife")


@pytest.mark.parametrize("trocken", [True, False, None])
def test_der_stand_sagt_ob_es_ein_trockenlauf_war_und_unbekannt_bleibt_unbekannt(ls, trocken):
    a = auftrag(ls, "A")
    ls.schritt()
    assert ls.stand(a)["trocken"] is None          # erst das Ende weiß es
    ls.melde_ende({"task_id": "dt-A", "zustand": "fertig", "grund": "agent_meldet_fertig", "trocken": trocken})
    assert ls.stand(a)["trocken"] is trocken


@pytest.mark.parametrize("wunsch", [None, "schleife", "zweiter"])
def test_am_ende_nennt_der_stand_wer_fuhr_und_nicht_den_wunsch(ls, wunsch):
    a = auftrag(ls, "A", ausfuehrer=wunsch)
    ls.schritt()
    assert ls.stand(a)["ausfuehrer"] == wunsch     # vor dem Ende ist es der Wunsch
    ls.melde_ende(ende("dt-A"))                    # nur die Schleife nennt sich nicht
    assert ls.stand(a)["ausfuehrer"] == "schleife"


def test_am_ende_nennt_der_stand_den_zweiten_wenn_er_fuhr(ls):
    a = auftrag(ls, "A")
    ls.schritt()
    ls.melde_ende({**ende("dt-A"), "ausfuehrer": "zweiter"})
    assert ls.stand(a)["ausfuehrer"] == "zweiter"


@pytest.mark.parametrize("grund", ["ausfuehrer_unbekannt", "schleife_abgebrochen"])
def test_ist_nicht_belegt_wer_fuhr_nennt_der_stand_niemanden(ls, grund):
    a = auftrag(ls, "A", ausfuehrer="zweiter")
    ls.schritt()
    ls.melde_ende(ende("dt-A", zustand="fehlgeschlagen", grund=grund))
    assert ls.stand(a)["ausfuehrer"] is None


def test_ein_auftrag_der_nie_anfing_hat_keinen_ausfuehrer(ls):
    a = auftrag(ls, "A", ausfuehrer="zweiter")
    ls.stopp()
    assert ls.stand(a)["zustand"] == "abgebrochen" and ls.stand(a)["ausfuehrer"] is None


@pytest.mark.parametrize("kennung", [{}, {"task_id": "dt-A"}])
def test_nach_einer_ablehnung_nennt_der_stand_den_grund_und_keinen_ausfuehrer(ls, welt, kennung):
    welt.antworten = [{"ok": False, "grund": "not_aus", **kennung}]
    a = auftrag(ls, "A", ausfuehrer="zweiter")
    ls.schritt()
    stand = ls.stand(a)
    assert (stand["trocken"], stand["grund"], stand["ausfuehrer"]) == (None, "not_aus", None)


def test_ein_ende_vor_der_rueckkehr_von_starten_geht_nicht_verloren(ls, welt):
    a = auftrag(ls, "A")

    def sofort_fertig(_):
        ls.melde_ende(ende("dt-A"))
        welt.laufend = None

    welt.beim_start = sofort_fertig
    ls.schritt()
    assert ls.stand(a)["zustand"] == "fertig"
    assert ls.bericht()["text"].count("Editor ist offen") == 1


def test_eine_getippte_aufgabe_haelt_die_reihe_auf_und_steht_einmal_im_bericht(ls, welt):
    welt.laufend = "dt-getippt"
    auftrag(ls, "A")
    ls.schritt()
    assert welt.gestartet == []
    ls.melde_ende(ende("dt-getippt", titel="Getippter Satz"))
    ls.melde_ende(ende("dt-getippt", titel="Getippter Satz"))
    welt.laufend = None
    ls.schritt()
    assert welt.gestartet == ["A"]
    assert ls.bericht()["text"].count("Getippter Satz") == 1
    assert ls.bericht()["beendet"] == 1


def test_ein_fremdes_ende_waehrend_eines_starts_steht_auch_im_bericht(ls, welt):
    auftrag(ls, "A")
    welt.beim_start = lambda _: ls.melde_ende(ende("dt-getippt", titel="Getippter Satz"))
    ls.schritt()
    assert ls.bericht()["text"].count("Getippter Satz") == 1
    assert ls.bericht()["offen"] == 1


@pytest.mark.parametrize("grund", ["beschaeftigt", "schon_eine_aufgabe"])
def test_besetzt_wird_alle_zwei_sekunden_wiederholt_und_nach_60_s_abgelehnt(ls, welt, grund):
    a, b = auftrag(ls, "A"), auftrag(ls, "B")
    welt.antworten = [{"ok": False, "grund": grund} for _ in range(31)]
    ls.schritt()
    assert ls.stand(a)["zustand"] == "wartet" and ls.stand(a)["platz"] == 1    # bleibt vorn
    while not ls.stand(a)["fertig"]:
        welt.zeit += 0.5
        ls.schritt()
        assert welt.zeit <= 1060.5
    assert welt.versuche[:31] == [1000.0 + 2 * n for n in range(31)]
    assert ls.stand(a)["zustand"] == "abgelehnt"
    ls.schritt()
    assert welt.gestartet == ["B"] and ls.stand(b)["zustand"] == "laeuft"


def test_nach_besetzt_gelingt_der_naechste_versuch(ls, welt):
    auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "beschaeftigt"}]
    ls.schritt()
    ls.schritt()                                   # zu früh: kein zweiter Plan
    assert len(welt.versuche) == 1
    welt.zeit += 2
    ls.schritt()
    assert welt.gestartet == ["A"]


def test_jeder_andere_grund_lehnt_sofort_ab(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "not_aus"}]
    ls.schritt()
    assert ls.stand(a)["zustand"] == "abgelehnt" and "Not-Aus" in ls.stand(a)["bericht"]
    welt.zeit += 10
    ls.schritt()
    assert len(welt.versuche) == 1


@pytest.mark.parametrize("antwort", [RuntimeError("geheimer Satz"), "kein Wörterbuch", {"ok": True}])
def test_ein_kaputter_start_beendet_den_auftrag_und_nicht_die_reihe(ls, welt, antwort):
    a = auftrag(ls, "A")
    auftrag(ls, "B")
    welt.antworten = [antwort]
    ls.schritt()
    assert ls.stand(a)["zustand"] == "fehlgeschlagen"
    assert ls.bericht()["beendet"] == 1
    ls.schritt()
    assert welt.gestartet == ["B"]


def test_eine_fremde_aufgabe_in_der_reihe_zaehlt_nicht_gegen_die_60_s(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "schon_eine_aufgabe"}, {"ok": False, "grund": "beschaeftigt"}]
    ls.schritt()
    welt.laufend = "dt-getippt"
    welt.zeit += 300
    ls.schritt()
    welt.laufend = None
    ls.schritt()                                   # erster Versuch nach der getippten Aufgabe
    assert len(welt.versuche) == 2 and ls.stand(a)["zustand"] == "wartet"
    welt.zeit += 2
    ls.schritt()
    assert ls.stand(a)["zustand"] == "laeuft"


def test_scheitert_der_start_nach_dem_beginn_gehoert_das_ende_zum_auftrag(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "start_fehler", "task_id": "dt-1"}]
    welt.beim_start = lambda _: ls.melde_ende(ende("dt-1", titel="A"))
    ls.schritt()
    assert (ls.stand(a)["zustand"], ls.stand(a)["task_id"]) == ("fertig", "dt-1")
    assert ls.bericht()["beendet"] == 1


def test_scheitert_der_start_und_die_aufgabe_laeuft_laeuft_auch_der_auftrag(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "start_fehler", "task_id": "dt-1"}]
    welt.laufend = None
    welt.beim_start = lambda _: setattr(welt, "laufend", "dt-1")
    ls.schritt()
    assert ls.stand(a)["zustand"] == "laeuft"
    ls.melde_ende(ende("dt-1", titel="A"))
    assert ls.stand(a)["zustand"] == "fertig" and ls.bericht()["beendet"] == 1


def test_eine_kennung_ohne_lauf_aendert_nichts_an_der_ablehnung(ls, welt):
    # So antwortet die Schleife, wenn der Platz besetzt ist: neue Aufgabe im Buch, sofort abgebrochen.
    a, b = auftrag(ls, "A"), auftrag(ls, "B")
    welt.antworten = [{"ok": False, "grund": "schon_eine_aufgabe", "task_id": "dt-1"},
                      {"ok": False, "grund": "not_aus", "task_id": "dt-2"}]
    ls.schritt()
    assert (ls.stand(a)["zustand"], ls.stand(a)["task_id"]) == ("wartet", None)
    welt.zeit += 2
    ls.schritt()
    assert (ls.stand(a)["zustand"], ls.stand(a)["task_id"]) == ("abgelehnt", "dt-2")
    assert ls.stand(b)["platz"] == 1


def test_lauf_ohne_abschluss_blockiert_die_reihe_nicht(ls, welt):
    a = auftrag(ls, "A")
    auftrag(ls, "B")
    ls.schritt()
    welt.laufend = None
    ls.schritt()
    welt.zeit += 9
    ls.schritt()
    assert ls.stand(a)["zustand"] == "laeuft"
    welt.laufend = "dt-A"                          # doch noch da: Die Frist beginnt neu
    ls.schritt()
    welt.laufend = None
    welt.zeit += 5
    ls.schritt()
    assert ls.stand(a)["zustand"] == "laeuft"
    welt.zeit += 10
    ls.schritt()
    assert ls.stand(a)["zustand"] == "fehlgeschlagen"
    assert "ohne Abschluss" in ls.stand(a)["bericht"]
    assert welt.gestartet == ["A", "B"]


# --- Stopp ---------------------------------------------------------------------------------

def test_stopp_verwirft_wartende_und_haelt_den_laufenden_an(ls, welt):
    a, b, c = auftrag(ls, "A"), auftrag(ls, "B"), auftrag(ls, "C")
    ls.schritt()
    antwort = ls.stopp()
    assert (antwort["ok"], antwort["angehalten"], antwort["verworfen"]) == (True, "dt-A", 2)
    assert antwort["text"] == "Angehalten, es folgt kein weiterer Schritt. 2 wartende Aufträge verworfen."
    assert welt.angehalten == ["dt-A"]
    for kennung in (b, c):
        assert ls.stand(kennung)["zustand"] == "abgebrochen"
        assert ls.stand(kennung)["bericht"].startswith("Angehalten: ")
    ls.melde_ende(ende("dt-A", zustand="abgebrochen", grund="von_aussen_beendet"))
    welt.laufend = None
    ls.schritt()
    assert welt.gestartet == ["A"]
    assert ls.stand(a)["bericht"] == "Angehalten: A. Bis dahin: 2 Schritte."


def test_stopp_haelt_auch_eine_getippte_aufgabe_an(ls, welt):
    welt.laufend = "dt-getippt"
    assert ls.stopp()["angehalten"] == "dt-getippt"


def test_stopp_trifft_auch_eine_fremde_aufgabe_neben_einem_verwaisten_auftrag(ls, welt):
    auftrag(ls, "A")
    ls.schritt()
    welt.laufend = "dt-getippt"                    # A endete ohne Abschluss, dann begann eine getippte
    assert ls.stopp()["ok"] is True
    assert welt.angehalten == ["dt-A", "dt-getippt"]


def test_stopp_ohne_offenes(ls, welt):
    assert ls.stopp() == {"ok": True, "angehalten": None, "verworfen": 0, "text": "Es lief keine Desktop-Aufgabe."}
    assert welt.angehalten == []


def test_stopp_haelt_auch_an_wessen_aufgabe_zu_ist_und_die_maus_trotzdem_hat(welt):
    welt.laufend = "dt-getippt"
    ls = Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=lambda: welt.laufend,
                    haelt_maus=lambda: "dt-haengt", mit_faden=False)
    welt.anhalten_antwort = False
    assert ls.stopp()["ok"] is False
    assert welt.angehalten == ["dt-getippt", "dt-haengt"]


# --- Stopp: ein Lauf, von dem dieses Gehirn nichts weiß ---------------------------------------


def mit_rest(welt, antwort, rufe=None):
    def rest_anhalten():
        if rufe is not None:
            rufe.append(1)
        return antwort

    return Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=lambda: welt.laufend,
                      rest_anhalten=rest_anhalten, mit_faden=False)


def test_ein_bestaetigt_angehaltener_rest_heisst_angehalten(welt):
    """Der Sprachdienst liest an ``angehalten``, ob der Stopp etwas bewirkt hat."""
    antwort = mit_rest(welt, True).stopp()
    assert antwort == {"ok": True, "angehalten": "zweiter", "verworfen": 0,
                       "text": "Angehalten, es folgt kein weiterer Schritt."}
    welt.laufend = "dt-getippt"
    assert mit_rest(welt, True).stopp()["angehalten"] == "dt-getippt"


@pytest.mark.parametrize("laufend", [None, "dt-getippt"])
def test_ein_unbestaetigter_rest_ist_kein_ok(welt, laufend):
    """Ohne ``grund``: Dann setzt der Aufrufer den Not-Aus, und den sieht auch der Starter."""
    welt.laufend = laufend
    antwort = mit_rest(welt, False).stopp()
    assert (antwort["ok"], antwort["angehalten"], "grund" in antwort) == (False, None, False)
    assert "zweiten Ausführers" in antwort["text"] and "nicht bestätigt" in antwort["text"]


def test_scheitert_schon_das_eigene_anhalten_wartet_niemand_auf_den_starter(welt):
    welt.laufend, welt.anhalten_antwort, rufe = "dt-A", False, []
    assert mit_rest(welt, True, rufe).stopp()["ok"] is False and rufe == []


def test_ohne_rest_bleibt_bei_mehreren_prozessen_offen_ob_etwas_laeuft(welt, monkeypatch):
    monkeypatch.setenv(PROZESSE, "2")
    for antwort in (None, True):
        assert mit_rest(welt, antwort).stopp()["ok"] is False


def test_stopp_waehrend_des_starts_haelt_sofort_nach_dem_start_an(ls, welt):
    a, b = auftrag(ls, "A"), auftrag(ls, "B")
    antworten = []

    def stopp(_):
        # Die Schleife arbeitet schon, bevor ``starten`` zurückkehrt: Der Stopp wartet nicht darauf.
        antworten.append(ls.stopp())
        assert welt.angehalten == ["dt-A"]

    welt.beim_start = stopp
    ls.schritt()
    assert welt.angehalten == ["dt-A", "dt-A"]     # nach der Rückkehr noch einmal, zur Sicherheit
    assert ls.stand(a)["zustand"] == "laeuft"      # bis das Ende der Schleife kommt
    assert ls.stand(b)["zustand"] == "abgebrochen"
    # Aus dem Start heraus kann niemand auf ihn warten: Der Ausgang ist offen, also nicht "ok".
    assert (antworten[0]["ok"], antworten[0]["angehalten"], antworten[0]["verworfen"]) == (False, "dt-A", 1)
    ls.melde_ende(ende("dt-A", zustand="abgebrochen", grund="von_aussen_beendet"))
    welt.laufend, welt.beim_start = None, None
    ls.schritt()
    assert welt.gestartet == ["A"]


def test_stopp_bevor_die_aufgabe_im_start_beginnt_haelt_nach_der_rueckkehr_an(ls, welt):
    auftrag(ls, "A")

    def stopp(_):
        welt.laufend = None                        # der Start ist unterwegs, es läuft noch nichts
        ls.stopp()
        assert welt.angehalten == []
        welt.laufend = "dt-A"

    welt.beim_start = stopp
    ls.schritt()
    assert welt.angehalten == ["dt-A"]


def test_stopp_waehrend_eines_besetzten_starts_versucht_es_nicht_wieder(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "schon_eine_aufgabe"}]

    def stopp(_):
        welt.laufend = "dt-getippt"                # die andere Aufgabe, die den Platz hat
        ls.stopp()

    welt.beim_start = stopp
    ls.schritt()
    assert ls.stand(a)["zustand"] == "abgebrochen"
    assert welt.angehalten == ["dt-getippt", "dt-getippt"]
    welt.laufend = None
    welt.zeit += 5
    ls.schritt()
    assert len(welt.versuche) == 1


def test_stopp_zwischen_zwei_versuchen(ls, welt):
    a = auftrag(ls, "A")
    welt.antworten = [{"ok": False, "grund": "beschaeftigt"}]
    ls.schritt()
    assert ls.stopp()["verworfen"] == 1
    b = auftrag(ls, "B")                           # nach dem Stopp bestellt: darf sofort starten
    ls.schritt()
    assert ls.stand(a)["zustand"] == "abgebrochen" and ls.stand(b)["zustand"] == "laeuft"


@pytest.mark.parametrize("antwort", [False, None, RuntimeError("Dienst weg")])
def test_stopp_meldet_wenn_das_anhalten_scheitert(ls, welt, antwort):
    auftrag(ls, "A")
    auftrag(ls, "B")
    ls.schritt()
    welt.anhalten_antwort = antwort
    ergebnis = ls.stopp()
    assert ergebnis == {"ok": False, "angehalten": None, "verworfen": 1,
                        "text": "Das Anhalten hat nicht geklappt. 1 wartender Auftrag verworfen."}


@pytest.mark.parametrize(("anhalten", "haengt", "grund"), [
    (False, True, "reagiert_nicht"), (False, False, None), (True, True, None)])
def test_stopp_nennt_den_grund_wenn_ein_fremder_ausfuehrer_nicht_reagiert(welt, anhalten, haengt, grund):
    welt.laufend, welt.anhalten_antwort = "dt-fremd", anhalten
    ls = Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=lambda: welt.laufend,
                    reagiert_nicht=lambda: haengt, mit_faden=False)
    antwort = ls.stopp()
    assert (antwort["ok"], antwort.get("grund")) == (anhalten, grund) and ("grund" in antwort) is (grund is not None)


def test_stopp_meldet_wenn_unklar_ist_ob_etwas_laeuft(welt):
    def laufende():
        raise RuntimeError("nicht lesbar")

    ls = Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=laufende, mit_faden=False)
    assert ls.stopp()["ok"] is False


@pytest.mark.parametrize(("wert", "mehrere"), [
    (None, False), ("", False), ("1", False), ("0", False), ("zwei", False), ("2", True), (" 4 ", True)])
def test_mehrere_prozesse_stehen_in_der_umgebung(monkeypatch, wert, mehrere):
    if wert is not None:
        monkeypatch.setenv("BRAIN_HTTP_WORKERS", wert)
    assert mehrere_prozesse() is mehrere


def test_stopp_ohne_fund_ist_bei_mehreren_prozessen_kein_erfolg(ls, welt, monkeypatch):
    monkeypatch.setenv(PROZESSE, "2")
    antwort = ls.stopp()
    assert antwort == {"ok": False, "angehalten": None, "verworfen": 0,
                       "text": "Hier lief keine Desktop-Aufgabe. Das Gehirn hat aber mehrere Prozesse, und ob in einem "
                               "anderen eine läuft, ist nicht bekannt."}


def test_stopp_haelt_auch_bei_mehreren_prozessen_an_was_er_sieht(ls, welt, monkeypatch):
    monkeypatch.setenv(PROZESSE, "2")
    welt.laufend = "dt-getippt"
    antwort = ls.stopp()
    assert (antwort["ok"], antwort["angehalten"], welt.angehalten) == (True, "dt-getippt", ["dt-getippt"])


# --- Bericht -------------------------------------------------------------------------------

def test_bericht_ohne_aufgaben_und_waehrend_eine_laeuft(ls, welt):
    assert ls.bericht() == {"text": LEER, "offen": 0, "beendet": 0}
    auftrag(ls, "A")
    auftrag(ls, "B")
    ls.schritt()
    assert ls.bericht() == {"text": "Offen (2)\n- A (läuft)\n- B (wartet)", "offen": 2, "beendet": 0}


def test_bericht_waehrend_eine_getippte_laeuft(ls, welt):
    welt.laufend = "dt-getippt"
    assert ls.bericht() == {"text": "Offen (1)\n- Andere Desktop-Aufgabe (läuft)", "offen": 1, "beendet": 0}
    ls.melde_ende(ende("dt-getippt", titel="Getippter Satz"))
    assert ls.bericht()["offen"] == 0              # gemeldet, nur noch nicht ausgetragen


def test_unlesbare_laufende_aufgabe_stoert_weder_bericht_noch_log(welt, caplog):
    fehler: list[Exception] = [RuntimeError("geheimer Satz")]

    def laufende():
        if fehler:
            raise fehler[0]

    ls = Leitstelle(starten=welt.starten, anhalten=welt.anhalten, laufende=laufende, mit_faden=False)
    auftrag(ls, "A")
    assert ls.bericht() == {"text": "Offen (1)\n- A (wartet)", "offen": 1, "beendet": 0}
    caplog.clear()
    for _ in range(3):
        ls._runde()
    assert caplog.text.count("RuntimeError") == 1 and "geheim" not in caplog.text
    assert welt.gestartet == []                    # im Zweifel startet nichts
    fehler[0] = ValueError()
    ls._runde()
    assert caplog.text.count("ValueError") == 1
    fehler.clear()
    ls._runde()
    assert welt.gestartet == ["A"]


def test_51_enden_lassen_50_uebrig(ls):
    assert MAX_BEENDET == 50
    verworfen = auftrag(ls, "A")
    ls.stopp()
    for n in range(50):
        ls.melde_ende(ende(f"dt-{n}"))
    assert ls.bericht()["beendet"] == 50
    assert ls.stand(verworfen) is None


def test_ein_unlesbares_ende_haelt_nichts_auf(ls, welt):
    a = auftrag(ls, "A")
    ls.schritt()
    ls.melde_ende({"task_id": "dt-A", "zustand": "unbekannt", "grund": None, "aufgabe": "kein Eintrag"})
    assert ls.stand(a)["zustand"] in ENDZUSTAENDE and ls.stand(a)["fertig"] is True


def test_kein_satztext_und_keine_ganze_kennung_im_log(ls, welt, caplog):
    caplog.set_level(logging.DEBUG)
    kennung = auftrag(ls, "geheimer Satz")
    auftrag(ls, "geheimer Satz")
    welt.antworten = [RuntimeError("geheimer Satz"), {"ok": True, "task_id": "dt-1"}]
    ls.schritt()
    ls.schritt()
    welt.anhalten_antwort = RuntimeError("geheimer Satz")
    ls.stopp()
    ls.melde_ende({**ende("dt-1", titel="geheimer Satz"), "ergebnis": "geheimer Satz"})
    assert ls.bericht()["beendet"] == 2
    assert "start_fehler" in caplog.text
    assert "geheimer" not in caplog.text
    # Die ganze Kennung öffnet über GET /api/desktop/auftrag/{id} den Text des Auftrags.
    assert kennung[:11] in caplog.text and kennung[:12] not in caplog.text


# --- Echte Fäden (nur hier) ----------------------------------------------------------------

def test_nie_zwei_gleichzeitig_mit_echten_faeden():
    sperre = threading.Lock()
    laufend: list[str] = []
    hoechstwert, starts = 0, 0
    angehalten: list[str] = []
    antworten_anhalten: list[bool] = []            # leer heißt: Anhalten gelingt
    im_start, weiter = threading.Event(), threading.Event()
    weiter.set()

    def arbeit(task_id):
        time.sleep(0.01)
        ls.melde_ende(ende(task_id))
        with sperre:
            laufend.remove(task_id)

    def starten(a):
        nonlocal hoechstwert, starts
        task_id = f"dt-{a.text}"
        if a.text == "C":                          # läuft schon, bevor der Start zurückkehrt
            with sperre:
                laufend.append(task_id)
        im_start.set()
        assert weiter.wait(5)
        if a.text == "C":
            return {"ok": True, "task_id": task_id}
        if a.text == "D":
            return {"ok": False, "grund": "beschaeftigt"}
        with sperre:
            laufend.append(task_id)
            starts += 1
            hoechstwert = max(hoechstwert, len(laufend))
        if a.text != "B":                          # B läuft, bis der Test zu Ende ist
            threading.Thread(target=arbeit, args=(task_id,), daemon=True).start()
        return {"ok": True, "task_id": task_id}

    def laufende():
        with sperre:
            return laufend[0] if laufend else None

    def anhalten(task_id):
        angehalten.append(task_id)
        return antworten_anhalten.pop(0) if antworten_anhalten else True

    def warte_bis(bedingung):
        frist = time.monotonic() + 5
        while not bedingung():
            assert time.monotonic() < frist, "Zeit abgelaufen"
            time.sleep(0.005)

    ls = Leitstelle(starten=starten, anhalten=anhalten, laufende=laufende, pause=0.002)
    besteller = [threading.Thread(target=ls.annehmen, args=(f"A{n}",), kwargs={"herkunft": GETIPPT}) for n in range(5)]
    for faden in besteller:
        faden.start()
    for faden in besteller:
        faden.join(5)
    warte_bis(lambda: ls.bericht()["beendet"] == 5)
    assert (starts, hoechstwert) == (5, 1)

    def stopp_im_start(text, stopps=1, wartet=True):
        """Bestellt, stoppt aus eigenen Fäden während des Starts und gibt die Antworten danach zurück."""
        im_start.clear()
        weiter.clear()
        angehalten.clear()
        ls.annehmen(text, herkunft=GETIPPT)
        assert im_start.wait(5)
        antworten: list[dict] = []
        stopper = [threading.Thread(target=lambda: antworten.append(ls.stopp())) for _ in range(stopps)]
        for faden in stopper:
            faden.start()
            faden.join(0.05 if wartet else 5)
            assert faden.is_alive() is wartet      # auf den Ausgang des Starts
        vor_der_rueckkehr = list(angehalten)
        weiter.set()
        for faden in stopper:
            faden.join(5)
        assert len(antworten) == stopps
        return antworten, vor_der_rueckkehr

    def zu_ende(task_id):
        ls.melde_ende(ende(task_id, zustand="abgebrochen", grund="von_aussen_beendet"))
        with sperre:
            laufend.remove(task_id)

    try:
        # Es läuft noch nichts: Angehalten wird nach der Rückkehr.
        antworten, vorher = stopp_im_start("B")
        assert (antworten[0]["ok"], antworten[0]["angehalten"]) == (True, "dt-B")
        assert (vorher, angehalten) == ([], ["dt-B"])
        zu_ende("dt-B")

        # Die Aufgabe läuft schon: sofort anhalten. Scheitert das, erfährt es der Aufrufer sofort
        # (Not-Aus), und der Arbeiter hält nach der Rückkehr des Starts trotzdem noch einmal an.
        antworten_anhalten[:] = [False, True]
        antworten, vorher = stopp_im_start("C", wartet=False)
        assert antworten[0] == {"ok": False, "angehalten": None, "verworfen": 0,
                                "text": "Das Anhalten hat nicht geklappt."}
        assert vorher == ["dt-C"]
        warte_bis(lambda: angehalten == ["dt-C", "dt-C"])
        zu_ende("dt-C")

        # Zwei Stopps treffen denselben besetzten Start: Verworfen wird ein Auftrag, nicht zwei.
        antworten, _ = stopp_im_start("D", stopps=2)
        assert [a["ok"] for a in antworten] == [True, True]
        assert sum(a["verworfen"] for a in antworten) == 1
        assert hoechstwert == 1
    finally:
        weiter.set()
        ls.schliessen()
    assert not any(f.name == "desktop-leitstelle" and f.is_alive() for f in threading.enumerate())

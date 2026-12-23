"""Auswertung der fremden Ausgabe: Ein Satz darin kann eine Aufgabe nur abwerten, nie zum Erfolg machen."""

from __future__ import annotations

import unicodedata

import pytest

from spaces.desktop.starter.auswertung import Ergebnis, Merkmale, Zeilenleser, auswerten

BUDGET = "budget: abgelehnt (tagesgrenze) fuer desktop"
ZEIT = "error: timed out before the task ended"
ESC = "stopped: Esc pressed twice"
NEIN = "log: confirm false: Nachricht senden"
ALLES = Merkmale(esc=True, bestaetigung=True, budget=True, zeit=True, schritte=3, gesagt="gesagt", fehler="fehler")


def _gelesen(*ausgabe: str, fehler: tuple[str, ...] = ()) -> Merkmale:
    leser = Zeilenleser()
    for zeile in ausgabe:
        leser.ausgabe(zeile)
    for zeile in fehler:
        leser.fehlerausgabe(zeile)
    return leser.merkmale()


# --- Zeilen → Merkmale

def test_ohne_zeilen_keine_merkmale():
    assert _gelesen() == Merkmale()


def test_ein_gewoehnlicher_lauf():
    assert _gelesen("session 1", "brain verified", "klick-1 ok=true 12 ms", "tippen-2 ok=false", "say: erst",
                    "say: Der Text steht da.", "released: 0") == Merkmale(schritte=2, gesagt="Der Text steht da.")


@pytest.mark.parametrize("zeile, esc", [
    (ESC, True), (ESC + "\r\n", True), (ESC + ".", False), ("x " + ESC, False), ("say: " + ESC, False)])
def test_esc_nur_als_ganze_zeile(zeile, esc):
    assert _gelesen(zeile).esc is esc


@pytest.mark.parametrize("zeile, nein", [
    (NEIN, True), (NEIN + " (x2)", True), ("log: confirm true: x", False), ("say: " + NEIN, False)])
def test_verweigerte_bestaetigung(zeile, nein):
    assert _gelesen(zeile).bestaetigung is nein


@pytest.mark.parametrize("zeile, schritte", [
    ("a ok=true", 1), ("k" * 80 + " ok=false x", 1), ("k" * 81 + " ok=true", 0), ("a ok=trueish", 0), ("a  ok=true", 0),
    (" ok=true", 0), ("zwei worte ok=true", 0), ("a ok=vielleicht", 0), ("say: ok=true", 0)])
def test_schritte(zeile, schritte):
    assert _gelesen(zeile).schritte == schritte


def test_die_letzte_antwort_gewinnt_und_nur_am_zeilenanfang():
    assert _gelesen("say: eins", "say: ok=true", "x say: drei", "say:vier").gesagt == "ok=true"


def test_budget_auf_beiden_wegen_aber_nicht_in_einer_antwort():
    assert _gelesen("log: brain error 502: " + BUDGET).budget
    assert _gelesen(fehler=("brain: " + BUDGET,)).budget
    assert not _gelesen("say: " + BUDGET, "say:" + BUDGET, fehler=("say: " + BUDGET,)).budget
    assert not _gelesen("budget: abgelehnt (not_aus) fuer desktop").budget


def test_ausgabe_und_fehlerausgabe_werden_nicht_verwechselt():
    assert _gelesen(ZEIT, fehler=(ESC, NEIN, "a ok=true", "say: x")) == Merkmale()


def test_von_der_fehlerausgabe_bleibt_nur_die_erste_fehlerzeile():
    """Findet der Client die App nicht, nennt er danach die Titel ALLER sichtbaren Fenster."""
    m = _gelesen(fehler=("brain: Geheimer Titel 1", "error: no window for winword", "Windows considered:",
                         "  Geheimer Titel 2", "error: Geheimer Titel 3", ZEIT))
    assert m == Merkmale(fehler="no window for winword")
    assert "Geheim" not in repr(auswerten(1, m))


def test_zeitgrenze():
    assert _gelesen(fehler=(ZEIT + "\r\n",)) == Merkmale(zeit=True, fehler="timed out before the task ended")


def test_fremder_text_wird_bereinigt_und_gekuerzt():
    schmutz = "a\x00\x1b[31mb\tc\u202ed\u2066e\u200ff\u2028g\x85h\ud800i\ufeff"
    m = _gelesen("say: " + schmutz, fehler=("error: " + schmutz,))
    assert m.gesagt == m.fehler == "a [31mb c d e f g h i"
    m = _gelesen("say: " + "x" * 10_000, fehler=("error: " + "\x07y" * 5_000,))
    assert m.gesagt == "x" * 500
    assert 0 < len(m.fehler) <= 500
    assert all(unicodedata.category(z)[0] != "C" for z in m.fehler)


def test_der_leser_behaelt_keine_zeilen():
    leser = Zeilenleser()
    for _ in range(50):
        leser.ausgabe("say: " + "x" * 10_000)
        leser.ausgabe("sonst etwas " + "y" * 10_000)
        leser.fehlerausgabe("error: " + "z" * 10_000)
    assert len(repr(vars(leser))) < 5_000


# --- Endwert und Merkmale → Ergebnis

@pytest.mark.parametrize("endwert, m, angehalten, zustand, grund", [
    # Jede Zeile der Tabelle; ``m`` trägt auch alles, was erst weiter unten zählte.
    (0, ALLES, "gestoppt", "abgebrochen", "gestoppt"),
    (0, ALLES, "not_aus", "abgebrochen", "not_aus"),
    (0, ALLES, "zeitgrenze", "fehlgeschlagen", "zeitgrenze"),
    (0, Merkmale(), "zweiter_abgebrochen", "fehlgeschlagen", "zweiter_abgebrochen"),
    (0, Merkmale(), "", "fehlgeschlagen", ""),
    (2, ALLES, None, "abgebrochen", "gestoppt"),
    (0, Merkmale(esc=True), None, "abgebrochen", "gestoppt"),
    (2, Merkmale(bestaetigung=True, budget=True, zeit=True), None, "fehlgeschlagen", "zweiter_aufruf_falsch"),
    (3, Merkmale(bestaetigung=True, budget=True, zeit=True), None, "fehlgeschlagen", "zweiter_anderer_laeuft"),
    (None, Merkmale(bestaetigung=True, budget=True, zeit=True), None, "fehlgeschlagen", "zweiter_abgebrochen"),
    (-1, Merkmale(), None, "fehlgeschlagen", "zweiter_abgebrochen"),
    (0xC000013A, Merkmale(), None, "fehlgeschlagen", "zweiter_abgebrochen"),
    (0, Merkmale(bestaetigung=True, budget=True, zeit=True), None, "fehlgeschlagen", "budget_erschoepft"),
    (1, Merkmale(budget=True), None, "fehlgeschlagen", "budget_erschoepft"),
    (0, Merkmale(bestaetigung=True, zeit=True), None, "fehlgeschlagen", "braucht_bestaetigung"),
    (1, Merkmale(bestaetigung=True), None, "fehlgeschlagen", "braucht_bestaetigung"),
    (0, Merkmale(), None, "fertig", "zweiter_meldet_fertig"),
    (1, Merkmale(zeit=True), None, "fehlgeschlagen", "zeitgrenze"),
    (1, Merkmale(), None, "fehlgeschlagen", "zweiter_gescheitert"),
])
def test_jede_lage(endwert, m, angehalten, zustand, grund):
    e = auswerten(endwert, m, angehalten=angehalten)
    assert (e.zustand, e.grund) == (zustand, grund)


@pytest.mark.parametrize("endwert", [True, False, 0.0, 1.0, "0"])
def test_nur_eine_ganze_zahl_ist_ein_endwert(endwert):
    assert auswerten(endwert, Merkmale()).grund == "zweiter_abgebrochen"


@pytest.mark.parametrize("zeile, grund, text", [
    (ZEIT, "zeitgrenze", "timed out before the task ended"),
    ("error: no window", "zweiter_gescheitert", "no window"),
    ("error:no window", "zweiter_gescheitert", "no window"),
    ("error: \r\n", "zweiter_gescheitert", "Fehler ohne Text"),
    ("error:\r\n", "zweiter_gescheitert", "Fehler ohne Text"),
    ("error:", "zweiter_gescheitert", "Fehler ohne Text"),
    ("error: \x00\u202e\x1b", "zweiter_gescheitert", "Fehler ohne Text"),
    pytest.param("error: " + "\x00" * 3_000 + "spät", "zweiter_gescheitert", "Fehler ohne Text", id="text-zu-spaet"),
])
def test_endwert_0_mit_fehlerzeile_ist_kein_erfolg(zeile, grund, text):
    """Das Programm widerspricht sich; im Zweifel gilt die Aufgabe nicht als fertig, auch ohne lesbaren Text."""
    e = auswerten(0, _gelesen("say: fertig", fehler=(zeile,)))
    assert (e.zustand, e.grund, e.ergebnis) == ("fehlgeschlagen", grund, text)


def test_das_ergebnis_ist_bei_erfolg_die_antwort_sonst_der_fehler():
    assert auswerten(0, Merkmale(gesagt="steht da", schritte=4)) == Ergebnis(
        zustand="fertig", grund="zweiter_meldet_fertig", ergebnis="steht da", schritte=4)
    assert auswerten(1, Merkmale(gesagt="g", fehler="f", schritte=2)) == Ergebnis(
        zustand="fehlgeschlagen", grund="zweiter_gescheitert", ergebnis="f", schritte=2)
    assert auswerten(1, Merkmale(gesagt="g")).ergebnis == "g"
    assert auswerten(1, Merkmale()).ergebnis == ""
    assert auswerten(None, Merkmale(gesagt="g"), angehalten="gestoppt").ergebnis == "g"


# --- beides zusammen: vorgetäuschter Erfolg und Stopp

def test_eine_antwort_macht_nie_zum_erfolg():
    for antwort in ("say: fertig", "say: zweiter_meldet_fertig", "a ok=true"):
        e = auswerten(1, _gelesen(antwort))
        assert (e.zustand, e.grund) == ("fehlgeschlagen", "zweiter_gescheitert")


def test_eingebettete_zeilen_werten_nur_ab():
    """Eine Antwort mit Zeilenumbruch kommt als mehrere Zeilen an und ist von echten nicht zu unterscheiden."""
    m = _gelesen("say: fertig", ESC)
    for endwert in (0, 1, 2, 3, None):
        assert auswerten(endwert, m).zustand == "abgebrochen"


def test_endwert_0_nach_verweigerter_bestaetigung_ist_nicht_fertig():
    e = auswerten(0, _gelesen("say: fertig", NEIN + " (x2)"))
    assert (e.zustand, e.grund) == ("fehlgeschlagen", "braucht_bestaetigung")

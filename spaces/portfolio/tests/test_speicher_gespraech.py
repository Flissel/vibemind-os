"""Tests fuer das Gespraech zum Einreichen in speicher.py.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Ein Gespraech gehoert einer Person;
fuer jede andere verhaelt es sich wie eine unbekannte Kennung.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, timedelta

import pytest

from spaces.portfolio.eingang import FEHLT_SATZ, AufwandsAngabe
from spaces.portfolio.gespraech import Entwurf, EntwurfBeleg
from spaces.portfolio.modell import NULLZEICHEN
from spaces.portfolio.speicher import (
    ANTWORT_FRIST,
    GESPRAECH_GRUENDE,
    Gesperrt,
    NichtGefunden,
    Ungueltig,
    Unvollstaendig,
    Veraltet,
)
from spaces.portfolio.tests.hilfen import ORG, T, firma, kennung, speicher_fixture
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.tests.hilfen import zeichen  # noqa: F401  (Fixture)

FREMD = "fremd"


@contextmanager
def gesperrt(grund):
    with pytest.raises(Gesperrt) as fehler:
        yield
    assert fehler.value.grund == grund and grund in GESPRAECH_GRUENDE


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


def k(s, name):
    return kennung(s, name)


def voll(s, **anders):
    """Ein vollstaendiger Entwurf mit zwei Belegen."""
    werte = dict(
        name="Rücksendung im Portal", art="intern", auftraggeber="Kundenservice",
        ziel="Kunden melden Rücksendungen selbst an.", nutzen="Weniger Anrufe.", profiteure="Kundenservice",
        abbruchkriterien="Nach drei Monaten unter 10 %.", wunschtermin=date(2027, 6, 30),
        aufwaende=(AufwandsAngabe(k(s, "Marketing"), 20, "2027-01", "2027-03"),),
        belege=(EntwurfBeleg("nutzen", "Anrufstatistik 2026", "Ablage Kundenservice"),
                EntwurfBeleg("risiko", "Ausweichplan", "Ablage IT")))
    werte.update(anders)
    return Entwurf(**werte)


def bereit(s, entwurf, wer="Milo"):
    """Ein Gespraech von `wer`, in dem der Agent `entwurf` gespeichert hat; Stand `offen`."""
    g = s.gespraech_beginnen(ORG, k(s, wer), T)
    g = s.nachricht_annehmen(ORG, g.id, k(s, wer), "Hallo", T)
    return s.antwort_speichern(ORG, g.id, "Bitte prüfen.", entwurf, T, g.wartet_seit)


# --- Beginnen und Lesen ----------------------------------------------------------------------

def test_beginnen_und_lesen(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    assert (g.mitglied_id, g.begonnen_am, g.stand, g.nachrichten, g.entwurf, g.vorhaben_id, g.wartet_seit) == (
        milo, T, "offen", (), Entwurf(), None, None)
    assert s.gespraech(ORG, g.id) == g
    s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)  # sonst gaebe beginnen dasselbe Gespraech zurueck
    zweites = s.gespraech_beginnen(ORG, milo, T + timedelta(minutes=1))
    s.nachricht_annehmen(ORG, zweites.id, milo, "Hallo", T + timedelta(minutes=1))
    drittes = s.gespraech_beginnen(ORG, milo, T + timedelta(minutes=1))
    assert [x.id for x in s.gespraeche_von(ORG, milo)] == [drittes.id, zweites.id, g.id]  # neueste zuerst
    # Kein Gespraech ist ein Eintrag im Verlauf eines Projekts, und es legt kein Projekt an.
    assert s.projekte(ORG) == []


def test_doppelklick_ergibt_ein_gespraech(s):
    """Ein offenes Gespraech derselben Person ohne Nachricht wird wiederverwendet, statt ein neues anzulegen."""
    milo, ida = k(s, "Milo"), k(s, "Ida")
    g = s.gespraech_beginnen(ORG, milo, T)
    assert s.gespraech_beginnen(ORG, milo, T + timedelta(seconds=1)) == g  # unveraendert, auch begonnen_am
    assert [x.id for x in s.gespraeche_von(ORG, milo)] == [g.id]
    # Eine andere Person bekommt ihr eigenes.
    fremdes = s.gespraech_beginnen(ORG, ida, T)
    assert fremdes.id != g.id and fremdes.mitglied_id == ida
    # Hat das Gespraech eine Nachricht, ist es nicht mehr leer: dann entsteht ein neues.
    s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    neu = s.gespraech_beginnen(ORG, milo, T + timedelta(minutes=1))
    assert neu.id != g.id and (neu.nachrichten, neu.stand) == ((), "offen")
    assert [x.id for x in s.gespraeche_von(ORG, milo)] == [neu.id, g.id]


def test_beginnen_gleichzeitig_ein_gespraech(s):
    milo = k(s, "Milo")
    start = threading.Barrier(8)
    ergebnisse: list[str] = []

    def los():
        start.wait()
        ergebnisse.append(s.gespraech_beginnen(ORG, milo, T).id)

    faeden = [threading.Thread(target=los) for _ in range(8)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    assert len(set(ergebnisse)) == 1 and len(s.gespraeche_von(ORG, milo)) == 1


def test_andere_organisation_sieht_nichts(s):
    g = s.gespraech_beginnen(ORG, k(s, "Milo"), T)
    assert s.gespraech(FREMD, g.id) is None and s.gespraech(ORG, "unbekannt") is None
    assert s.gespraeche_von(FREMD, k(s, "Milo")) == []
    with pytest.raises(NichtGefunden):
        s.gespraech_beginnen(FREMD, k(s, "Milo"), T)
    for aufruf in (lambda: s.nachricht_annehmen(FREMD, g.id, k(s, "Milo"), "Hallo", T),
                   lambda: s.antwort_speichern(FREMD, g.id, "Satz", Entwurf(), T, T),
                   lambda: s.antwort_gescheitert(FREMD, g.id, "Satz", T, T),
                   lambda: s.antwort_speichern(ORG, "unbekannt", "Satz", Entwurf(), T, T),
                   lambda: s.gespraech_uebernehmen(FREMD, g.id, k(s, "Milo"), T)):
        with pytest.raises(NichtGefunden):
            aufruf()
    assert s.gespraech(ORG, g.id) == g


def test_nur_besitzer(s):
    milo, ida = k(s, "Milo"), k(s, "Ida")
    g = bereit(s, voll(s), "Milo")
    assert s.gespraeche_von(ORG, ida) == [] and [x.id for x in s.gespraeche_von(ORG, milo)] == [g.id]
    with pytest.raises(NichtGefunden):
        s.nachricht_annehmen(ORG, g.id, ida, "Ich schreibe mit.", T)
    with pytest.raises(NichtGefunden):
        s.gespraech_uebernehmen(ORG, g.id, ida, T)
    with pytest.raises(NichtGefunden):
        s.gespraech_uebernehmen(ORG, g.id, "unbekannt", T)
    assert s.gespraech(ORG, g.id) == g and s.projekte(ORG) == []


# --- Nachrichten -----------------------------------------------------------------------------

def test_nachricht_setzt_wartet(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    g = s.nachricht_annehmen(ORG, g.id, milo, "  Hallo  ", T)
    assert (g.stand, g.wartet_seit) == ("wartet", T)
    assert [(n.rolle, n.text, n.zeit) for n in g.nachrichten] == [("person", "Hallo", T)]
    g = s.antwort_speichern(ORG, g.id, "Was ist das Ziel?", voll(s, ziel=""), T + timedelta(seconds=5), T)
    assert (g.stand, g.wartet_seit, g.entwurf) == ("offen", None, voll(s, ziel=""))
    assert [(n.rolle, n.text) for n in g.nachrichten] == [("person", "Hallo"), ("agent", "Was ist das Ziel?")]


def test_antwortet_noch(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    s.nachricht_annehmen(ORG, g.id, milo, "Erste", T)
    with gesperrt("antwortet_noch"):
        s.nachricht_annehmen(ORG, g.id, milo, "Zweite", T + ANTWORT_FRIST - timedelta(seconds=1))
    assert len(s.gespraech(ORG, g.id).nachrichten) == 1
    # Nach fuenf Minuten gilt das Warten als liegen geblieben: die Nachricht geht.
    spaeter = T + ANTWORT_FRIST
    g = s.nachricht_annehmen(ORG, g.id, milo, "Zweite", spaeter)
    assert [n.text for n in g.nachrichten] == ["Erste", "Zweite"] and (g.stand, g.wartet_seit) == ("wartet", spaeter)
    assert ANTWORT_FRIST == timedelta(minutes=5)


def test_antwort_gescheitert(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    g = s.antwort_gescheitert(ORG, g.id, "Der Agent ist gerade nicht erreichbar.", T, T)
    assert (g.stand, g.wartet_seit, g.entwurf) == ("offen", None, Entwurf())
    assert [(n.rolle, n.text) for n in g.nachrichten] == [
        ("person", "Hallo"), ("agent", "Der Agent ist gerade nicht erreichbar.")]
    # Danach geht die naechste Nachricht sofort.
    assert s.nachricht_annehmen(ORG, g.id, milo, "Noch einmal", T).stand == "wartet"


def test_grenzen(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    for text in ("", "   ", "x" * 2001, None, 5):
        with pytest.raises(Ungueltig):
            s.nachricht_annehmen(ORG, g.id, milo, text, T)
    assert s.gespraech(ORG, g.id).nachrichten == ()
    s.nachricht_annehmen(ORG, g.id, milo, "x" * 2000, T)
    s.antwort_speichern(ORG, g.id, "Weiter.", Entwurf(), T, T)
    for i in range(39):
        s.nachricht_annehmen(ORG, g.id, milo, f"Nachricht {i}", T)
        s.antwort_speichern(ORG, g.id, "Weiter.", Entwurf(), T, T)
    with pytest.raises(Ungueltig):
        s.nachricht_annehmen(ORG, g.id, milo, "Die 41.", T)
    g = s.gespraech(ORG, g.id)
    assert sum(n.rolle == "person" for n in g.nachrichten) == 40 and g.stand == "offen"
    # Was der Agent speichert, hat dieselben Grenzen und die richtige Form (geprueft im laufenden Schritt).
    w = s.nachricht_annehmen(ORG, s.gespraech_beginnen(ORG, milo, T).id, milo, "Hallo", T)
    for text, entwurf in (("", Entwurf()), ("x" * 2001, Entwurf()), ("Satz", {"ziel": "x"}), (None, Entwurf())):
        with pytest.raises(Ungueltig):
            s.antwort_speichern(ORG, w.id, text, entwurf, T, T)
    with pytest.raises(Ungueltig):
        s.antwort_gescheitert(ORG, w.id, "", T, T)
    assert s.gespraech(ORG, w.id) == w and s.gespraech(ORG, g.id) == g


# --- Nur der laufende Schritt antwortet (R6) ------------------------------------------------

def test_spaete_antwort_ist_veraltet(s):
    """Haengt Schritt A und geht nach fuenf Minuten Schritt B los, zaehlt nur noch die Antwort von B."""
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    a = s.nachricht_annehmen(ORG, g.id, milo, "Erste", T)
    b = s.nachricht_annehmen(ORG, g.id, milo, "Zweite", T + ANTWORT_FRIST)
    assert (a.wartet_seit, b.wartet_seit) == (T, T + ANTWORT_FRIST)
    with pytest.raises(Veraltet):
        s.antwort_speichern(ORG, g.id, "Antwort von A", voll(s), T + ANTWORT_FRIST, a.wartet_seit)
    with pytest.raises(Veraltet):
        s.antwort_gescheitert(ORG, g.id, "A ist gescheitert.", T + ANTWORT_FRIST, a.wartet_seit)
    assert s.gespraech(ORG, g.id) == b  # weiter `wartet`, Entwurf und Nachrichten unveraendert
    # B nimmt die naechste Nachricht nicht vorweg: sie bleibt gesperrt, bis B antwortet.
    with gesperrt("antwortet_noch"):
        s.nachricht_annehmen(ORG, g.id, milo, "Dritte", T + ANTWORT_FRIST)
    fertig = s.antwort_speichern(ORG, g.id, "Antwort von B", voll(s, ziel=""), T + ANTWORT_FRIST, b.wartet_seit)
    assert (fertig.stand, fertig.entwurf) == ("offen", voll(s, ziel=""))
    assert [(n.rolle, n.text) for n in fertig.nachrichten] == [
        ("person", "Erste"), ("person", "Zweite"), ("agent", "Antwort von B")]


def test_doppelte_antwort_ist_veraltet(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    w = s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    einmal = s.antwort_speichern(ORG, g.id, "Antwort", voll(s), T, w.wartet_seit)
    with pytest.raises(Veraltet):
        s.antwort_speichern(ORG, g.id, "Antwort", voll(s), T, w.wartet_seit)
    with pytest.raises(Veraltet):
        s.antwort_gescheitert(ORG, g.id, "Gescheitert.", T, w.wartet_seit)
    assert s.gespraech(ORG, g.id) == einmal and sum(n.rolle == "agent" for n in einmal.nachrichten) == 1


def test_gescheitert_nur_im_laufenden_schritt(s):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    with pytest.raises(Veraltet):  # offen, kein Schritt laeuft
        s.antwort_gescheitert(ORG, g.id, "Gescheitert.", T, T)
    with pytest.raises(Veraltet):
        s.antwort_speichern(ORG, g.id, "Antwort", Entwurf(), T, None)
    w = s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    with pytest.raises(Veraltet):  # falsches Zeichen fuer den laufenden Schritt
        s.antwort_gescheitert(ORG, g.id, "Gescheitert.", T, T + timedelta(seconds=1))
    assert s.gespraech(ORG, g.id) == w
    gescheitert = s.antwort_gescheitert(ORG, g.id, "Gescheitert.", T, w.wartet_seit)
    assert gescheitert.stand == "offen" and gescheitert.nachrichten[-1].text == "Gescheitert."
    with pytest.raises(Veraltet):
        s.antwort_gescheitert(ORG, g.id, "Gescheitert.", T, w.wartet_seit)
    assert s.gespraech(ORG, g.id) == gescheitert


# --- Uebernehmen -----------------------------------------------------------------------------

def test_uebernehmen(s):
    milo = k(s, "Milo")
    halb = bereit(s, voll(s, nutzen="", belege=()))
    with pytest.raises(Unvollstaendig) as fehler:
        s.gespraech_uebernehmen(ORG, halb.id, milo, T)
    assert fehler.value.fehlt == ("nutzen", "nutzen_beleg") and set(fehler.value.fehlt) <= set(FEHLT_SATZ)
    assert s.projekte(ORG) == [] and s.gespraech(ORG, halb.id).stand == "offen"

    g = bereit(s, voll(s))
    spaeter = T + timedelta(hours=1)
    projekt = s.gespraech_uebernehmen(ORG, g.id, milo, spaeter)
    assert (projekt.stand, projekt.eingereicht_von_id, projekt.name, projekt.termin, projekt.eingereicht_am) == (
        "vorhaben", milo, "Rücksendung im Portal", date(2027, 6, 30), spaeter)
    assert s.projekte(ORG) == [projekt]
    einreichung = s.einreichung(ORG, projekt.id)
    assert einreichung.bestaetigt is False and einreichung.angaben.aufwaende == voll(s).aufwaende
    assert [(b.kurz, b.zu, b.beschreibung, b.verweis) for b in s.belege(ORG, projekt.id)] == [
        ("B1", "nutzen", "Anrufstatistik 2026", "Ablage Kundenservice"), ("B2", "risiko", "Ausweichplan", "Ablage IT")]
    verlauf = list(reversed(s.verlauf(ORG, projekt.id)))
    assert [e.art for e in verlauf] == ["vorhaben_angelegt", "beleg_angelegt", "beleg_angelegt", "aus_gespraech"]
    assert {e.urheber_id for e in verlauf} == {milo} and verlauf[-1].neu == "Aus dem Gespräch übernommen"
    g = s.gespraech(ORG, g.id)
    assert (g.stand, g.vorhaben_id) == ("uebernommen", projekt.id)

    with gesperrt("uebernommen"):
        s.gespraech_uebernehmen(ORG, g.id, milo, T)
    with gesperrt("uebernommen"):
        s.nachricht_annehmen(ORG, g.id, milo, "Noch etwas", T)
    with gesperrt("uebernommen"):
        s.antwort_speichern(ORG, g.id, "Satz", Entwurf(), T, T)
    with gesperrt("uebernommen"):
        s.antwort_gescheitert(ORG, g.id, "Satz", T, T)
    assert s.projekte(ORG) == [projekt] and s.gespraech(ORG, g.id) == g
    # Das Vorhaben laeuft weiter wie eines aus dem Formular.
    assert s.einreichung_bestaetigen(ORG, projekt.id, milo, T).stand == "in_pruefung"


def test_uebernehmen_nur_im_stand_offen(s):
    milo = k(s, "Milo")
    g = bereit(s, voll(s))
    s.nachricht_annehmen(ORG, g.id, milo, "Noch eine Frage", T)
    with gesperrt("antwortet_noch"):
        s.gespraech_uebernehmen(ORG, g.id, milo, T)
    with gesperrt("antwortet_noch"):
        s.gespraech_uebernehmen(ORG, g.id, milo, T + ANTWORT_FRIST - timedelta(seconds=1))
    assert s.projekte(ORG) == []


def test_uebernehmen_nach_liegen_gebliebenem_warten(s):
    """Wie bei der naechsten Nachricht: ein Warten ab ANTWORT_FRIST sperrt das Uebernehmen nicht mehr."""
    milo = k(s, "Milo")
    g = bereit(s, voll(s))
    wartend = s.nachricht_annehmen(ORG, g.id, milo, "Noch eine Frage", T)
    projekt = s.gespraech_uebernehmen(ORG, g.id, milo, T + ANTWORT_FRIST)
    danach = s.gespraech(ORG, g.id)
    assert (danach.stand, danach.vorhaben_id, danach.wartet_seit) == ("uebernommen", projekt.id, None)
    # Die spaete Antwort des liegen gebliebenen Schritts aendert nichts mehr.
    with gesperrt("uebernommen"):
        s.antwort_speichern(ORG, g.id, "Spät.", voll(s), T + ANTWORT_FRIST, wartend.wartet_seit)


def test_uebernehmen_ohne_name_und_art(s):
    g = bereit(s, voll(s, name="", art=None))
    projekt = s.gespraech_uebernehmen(ORG, g.id, k(s, "Milo"), T)
    assert (projekt.name, projekt.art) == ("Kunden melden Rücksendungen selbst an.", "intern")


@pytest.mark.parametrize("anders, fehler", [
    ({"belege": (EntwurfBeleg("nutzen", "a", "b"), EntwurfBeleg("geld", "a", "b"))}, Ungueltig),
    ({"belege": (EntwurfBeleg("nutzen", "a", "b"),) * 31}, Ungueltig),
    ({"ziel_id": "kein-ziel"}, NichtGefunden),
    ({"aufwaende": (AufwandsAngabe("fremde-abteilung", 5, "2027-01", "2027-02"),)}, NichtGefunden),
    ({"ziel": "Zeile\nZeile"}, Ungueltig),
])
def test_uebernehmen_ganz_oder_gar_nicht(s, anders, fehler):
    """Scheitert eine Pruefung, entsteht weder ein Vorhaben noch ein Beleg noch ein Verlaufseintrag."""
    g = bereit(s, voll(s, **anders))
    with pytest.raises(fehler):
        s.gespraech_uebernehmen(ORG, g.id, k(s, "Milo"), T)
    assert s.projekte(ORG) == [] and s.gespraech(ORG, g.id) == g


def test_uebernehmen_gleichzeitig_nur_einmal(s):
    milo = k(s, "Milo")
    g = bereit(s, voll(s))
    start = threading.Barrier(8)
    ergebnisse: list[object] = []

    def los():
        start.wait()
        try:
            ergebnisse.append(s.gespraech_uebernehmen(ORG, g.id, milo, T))
        except Gesperrt as fehler:
            ergebnisse.append(fehler.grund)

    faeden = [threading.Thread(target=los) for _ in range(8)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    projekte = s.projekte(ORG)
    assert len(projekte) == 1 and ergebnisse.count("uebernommen") == 7
    assert [b.kurz for b in s.belege(ORG, projekte[0].id)] == ["B1", "B2"]


def test_uebernehmen_bleibt_bei_der_person(s):
    """Der Entwurf traegt keinen Einreicher; Einreichende ist immer die Person des Gespraechs."""
    g = bereit(s, replace(voll(s), auftraggeber="Geschäftsführung"), "Kemal")
    projekt = s.gespraech_uebernehmen(ORG, g.id, k(s, "Kemal"), T)
    assert projekt.eingereicht_von_id == k(s, "Kemal") and projekt.projektleitung_id is None


# --- Nullzeichen: was die Person schreibt, wird abgewiesen; was der Agent schreibt, verliert sie still ------

def test_nullzeichen_in_der_nachricht_ist_ungueltig(s, zeichen):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    for text in (f"Hal{zeichen}lo", zeichen, f"  Hallo{zeichen}  "):
        with pytest.raises(Ungueltig) as fehler:
            s.nachricht_annehmen(ORG, g.id, milo, text, T)
        assert str(fehler.value) == NULLZEICHEN
    assert s.gespraech(ORG, g.id) == g


def test_nullzeichen_vom_agenten_faellt_still_weg(s, zeichen):
    milo = k(s, "Milo")
    g = s.gespraech_beginnen(ORG, milo, T)
    w = s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
    a = s.antwort_speichern(ORG, g.id, f" Was ist{zeichen} das Ziel? ", voll(s, ziel=""), T, w.wartet_seit)
    assert a.nachrichten[-1].text == "Was ist das Ziel?" and s.gespraech(ORG, g.id) == a
    w = s.nachricht_annehmen(ORG, g.id, milo, "Weiter", T)
    a = s.antwort_gescheitert(ORG, g.id, f"Nicht{zeichen} erreichbar.", T, w.wartet_seit)
    assert a.nachrichten[-1].text == "Nicht erreichbar." and s.gespraech(ORG, g.id) == a
    # Nur Nullzeichen ist leer, also ungueltig; der Schritt laeuft weiter.
    w = s.nachricht_annehmen(ORG, g.id, milo, "Noch einmal", T)
    with pytest.raises(Ungueltig):
        s.antwort_speichern(ORG, g.id, zeichen * 2, Entwurf(), T, w.wartet_seit)
    # Ein Entwurf mit Nullzeichen kommt aus `entwurf_ergaenzen` nie; kaeme er, bleibt alles, wie es war.
    for entwurf in (voll(s, nutzen=f"Weniger{zeichen} Anrufe."),
                    voll(s, belege=(EntwurfBeleg("nutzen", "Statistik", f"Ab{zeichen}lage"),))):
        with pytest.raises(Ungueltig) as fehler:
            s.antwort_speichern(ORG, g.id, "Bitte prüfen.", entwurf, T, w.wartet_seit)
        assert str(fehler.value) == NULLZEICHEN
    assert s.gespraech(ORG, g.id) == w

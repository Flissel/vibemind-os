"""Tests fuer Eingang, Bewertung, Entscheidung und Kapazitaet in speicher.py.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Jeder Fall prueft auch den
Verlauf; `arten` liefert dessen Arten, aeltester Eintrag zuerst.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from spaces.portfolio import pg_speicher
from spaces.portfolio.bewertung import SCHWELLE_VORGABE
from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.modell import NULLZEICHEN, Pruefauftrag
from spaces.portfolio.pg_speicher import PgSpeicher
from spaces.portfolio.speicher import (
    GRUENDE,
    PRUEF_FRIST,
    Doppelt,
    Gesperrt,
    NichtGefunden,
    SpeicherImGedaechtnis,
    Ungueltig,
    Unvollstaendig,
    Veraltet,
)
from spaces.portfolio.tests.hilfen import (
    ORG,
    T,
    alles,
    bewertet,
    firma,
    kennung,
    milos_angaben,
    speicher_fixture,
    vorhaben,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.tests.hilfen import zeichen  # noqa: F401  (Fixture)

FREMD = "fremd"
VH = ["vorhaben_angelegt", "beleg_angelegt", "einreichung_bestaetigt"]  # was `vorhaben()` hinterlaesst


def arten(s, pid):
    return [e.art for e in reversed(s.verlauf(ORG, pid))]


@contextmanager
def gesperrt(grund):
    with pytest.raises(Gesperrt) as fehler:
        yield
    assert fehler.value.grund == grund and grund in GRUENDE


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


@pytest.fixture
def v(s):
    """Milos bestaetigtes Vorhaben: `(s, projekt_id)`."""
    return vorhaben(s)


def k(s, name):
    return kennung(s, name)


def angenommen(s, pid, punkte=4, jetzt=T):
    bewertet(s, pid, punkte, jetzt)
    return s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Mara"), jetzt)


# --- Vorhaben und Einreichung ----------------------------------------------------------------

def test_vorhaben_anlegen(s):
    p = s.vorhaben_anlegen(ORG, milos_angaben(s), k(s, "Milo"), T)
    assert (p.stand, p.projektleitung_id, p.eingereicht_von_id) == ("vorhaben", None, k(s, "Milo"))
    assert (p.name, p.art, p.auftraggeber, p.termin) == (
        "Rücksendung im Kundenportal", "intern", "Kundenservice", milos_angaben(s).wunschtermin)
    assert s.einreichung(ORG, p.id).bestaetigt is False and s.projekte(ORG) == [p]
    assert arten(s, p.id) == ["vorhaben_angelegt"]


def test_vorhaben_mit_unbekanntem_ziel_oder_abteilung(s):
    angaben = milos_angaben(s)
    with pytest.raises(NichtGefunden):
        s.vorhaben_anlegen(ORG, replace(angaben, ziel_id="kein-ziel"), k(s, "Milo"), T)
    with pytest.raises(NichtGefunden):
        s.vorhaben_anlegen(ORG, replace(angaben, aufwaende=(replace(angaben.aufwaende[0], abteilung_id="x"),)),
                           k(s, "Milo"), T)
    with pytest.raises(Ungueltig):
        s.vorhaben_anlegen(ORG, replace(angaben, name=" "), k(s, "Milo"), T)
    assert s.projekte(ORG) == []
    ziel = s.ziel_einspielen(ORG, "Weniger Anrufe")
    p = s.vorhaben_anlegen(ORG, replace(angaben, ziel_id=ziel.id), k(s, "Milo"), T)
    assert s.ziele(ORG) == [ziel] and arten(s, p.id) == ["vorhaben_angelegt"]


def test_bestaetigen_ohne_mindestangaben_nennt_was_fehlt(s):
    p = s.vorhaben_anlegen(ORG, milos_angaben(s), k(s, "Milo"), T)
    with pytest.raises(Unvollstaendig) as fehler:
        s.einreichung_bestaetigen(ORG, p.id, k(s, "Milo"), T)
    assert fehler.value.fehlt == ("nutzen_beleg",)
    assert s.projekt(ORG, p.id).stand == "vorhaben" and arten(s, p.id) == ["vorhaben_angelegt"]


def test_bestaetigen_macht_in_pruefung(v):
    s, pid = v
    assert s.projekt(ORG, pid).stand == "in_pruefung" and s.einreichung(ORG, pid).bestaetigt is True
    nochmal = s.einreichung_bestaetigen(ORG, pid, k(s, "Mara"), T + timedelta(hours=1))
    assert nochmal == s.projekt(ORG, pid) and nochmal.stand == "in_pruefung"
    assert arten(s, pid) == VH


def test_aendern_nach_bestaetigung_setzt_zurueck(v):
    s, pid = v
    neu = replace(milos_angaben(s), name="Rücksendung online", nutzen="Weniger Anrufe, schnellere Gutschrift.")
    e = s.einreichung_setzen(ORG, pid, neu, k(s, "Milo"), T)
    assert e.bestaetigt is False and e.angaben == neu and s.einreichung(ORG, pid) == e
    p = s.projekt(ORG, pid)
    assert (p.stand, p.name) == ("vorhaben", "Rücksendung online")
    assert arten(s, pid) == VH + ["angaben_geaendert"]


def test_dieselben_angaben_noch_einmal_aendern_nichts(v):
    s, pid = v
    vorher = s.einreichung(ORG, pid)
    assert s.einreichung_setzen(ORG, pid, milos_angaben(s), k(s, "Milo"), T + timedelta(hours=1)) == vorher
    assert s.projekt(ORG, pid).stand == "in_pruefung" and arten(s, pid) == VH


def test_kurzzeichen_laufen_fort_und_werden_nicht_wiederverwendet(v):
    s, pid = v
    milo = k(s, "Milo")
    b2 = s.beleg_anlegen(ORG, pid, "risiko", "Risikoliste", "Ablage IT", milo, T)
    assert b2.kurz == "B2"
    zurueck = s.beleg_zurueckziehen(ORG, b2.id, milo, T)
    assert zurueck.zurueckgezogen_am == T and s.beleg(ORG, b2.id) == zurueck
    b3 = s.beleg_anlegen(ORG, pid, "nutzen", "Umfrage", "Ablage Marketing", milo, T)
    assert b3.kurz == "B3" and [b.kurz for b in s.belege(ORG, pid)] == ["B1", "B2", "B3"]
    assert s.projekt(ORG, pid).stand == "vorhaben" and s.einreichung(ORG, pid).bestaetigt is False
    assert arten(s, pid) == VH + ["beleg_angelegt", "beleg_zurueckgezogen", "beleg_angelegt"]


def test_hoechstens_30_belege(s):
    p = s.vorhaben_anlegen(ORG, milos_angaben(s), k(s, "Milo"), T)
    belege = [s.beleg_anlegen(ORG, p.id, "nutzen", f"Beleg {i}", "Ablage", k(s, "Milo"), T) for i in range(30)]
    with pytest.raises(Ungueltig):
        s.beleg_anlegen(ORG, p.id, "nutzen", "zu viel", "Ablage", k(s, "Milo"), T)
    s.beleg_zurueckziehen(ORG, belege[0].id, k(s, "Milo"), T)
    assert s.beleg_anlegen(ORG, p.id, "nutzen", "passt", "Ablage", k(s, "Milo"), T).kurz == "B31"
    assert arten(s, p.id) == ["vorhaben_angelegt"] + ["beleg_angelegt"] * 30 + [
        "beleg_zurueckgezogen", "beleg_angelegt"]


def test_gesehen_bleibt_beim_ersten(v):
    s, pid = v
    b1 = s.belege(ORG, pid)[0]
    erst = s.beleg_gesehen(ORG, b1.id, k(s, "Kira"), T)
    zweit = s.beleg_gesehen(ORG, b1.id, k(s, "Ida"), T + timedelta(hours=1))
    assert (zweit.gesehen_von_id, zweit.gesehen_am) == (k(s, "Kira"), T) and zweit == erst
    assert s.projekt(ORG, pid).stand == "in_pruefung"  # gesehen aendert den Stand nicht
    assert arten(s, pid) == VH + ["beleg_gesehen"]
    b2 = s.beleg_anlegen(ORG, pid, "risiko", "Liste", "Ablage", k(s, "Milo"), T)
    s.beleg_zurueckziehen(ORG, b2.id, k(s, "Milo"), T)
    with pytest.raises(Ungueltig):
        s.beleg_gesehen(ORG, b2.id, k(s, "Kira"), T)
    assert arten(s, pid) == VH + ["beleg_gesehen", "beleg_angelegt", "beleg_zurueckgezogen"]


# --- Pruefauftrag und Bewertung --------------------------------------------------------------

def test_pruefauftrag_nur_in_pruefung(s):
    p = s.vorhaben_anlegen(ORG, milos_angaben(s), k(s, "Milo"), T)
    with gesperrt("falscher_stand"):
        s.pruefauftrag_anlegen(ORG, p.id, "eingang", None, T)
    assert s.pruefauftrag(ORG, p.id) is None and arten(s, p.id) == ["vorhaben_angelegt"]


def test_pruefauftrag_ohne_einreichung_ist_nicht_gefunden(s):
    p = s.projekt_anlegen(ORG, "Altprojekt", "intern", "intern", k(s, "Ida"), k(s, "Ida"), T, stand="in_pruefung")
    with pytest.raises(NichtGefunden):
        s.pruefauftrag_anlegen(ORG, p.id, "eingang", None, T)
    assert arten(s, p.id) == []


def test_bewertung_rechnet_prozent_und_empfehlung_selbst(v):
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    assert (auftrag.stand, auftrag.anlass) == ("offen", "eingang")
    bw = s.bewertung_speichern(ORG, auftrag.id, alles(4, ("B1",)), T + timedelta(minutes=5))
    assert (bw.prozent, bw.empfehlung, bw.raster_version) == (80, "annehmen", 2)
    assert (bw.anlass, bw.verlangt_von_id, bw.angaben_stand) == ("eingang", None, auftrag.angaben_stand)
    assert s.bewertungen(ORG, pid) == [bw] and s.pruefauftrag(ORG, pid).stand == "fertig"
    assert arten(s, pid) == VH + ["bewertung"] and s.verlauf(ORG, pid)[0].neu == "80 %"
    with pytest.raises(NichtGefunden):  # ein fertiger Auftrag nimmt nichts mehr an
        s.bewertung_speichern(ORG, auftrag.id, alles(5, ("B1",)), T)
    assert s.bewertungen(ORG, pid) == [bw]


def test_zweiter_auftrag_bei_gleichen_angaben_ist_gesperrt(v):
    s, pid = v
    bewertet(s, pid, 4)
    with gesperrt("unveraendert"):
        s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(days=1))
    assert arten(s, pid) == VH + ["bewertung"]


def test_geaenderte_angaben_am_selben_tag_sind_gesperrt(v):
    s, pid = v
    bewertet(s, pid, 4)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Mehr Nutzen."), k(s, "Milo"), T)
    s.einreichung_bestaetigen(ORG, pid, k(s, "Milo"), T)
    with gesperrt("heute_schon"):
        s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(hours=2))
    morgen = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(days=1))
    assert morgen.stand == "offen"
    assert arten(s, pid) == VH + ["bewertung", "angaben_geaendert", "einreichung_bestaetigt"]


def test_zwei_auftraege_gleichzeitig(v):
    s, pid = v
    start = threading.Barrier(8)
    ergebnisse: list[object] = []

    def anlegen():
        start.wait()
        try:
            ergebnisse.append(s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T))
        except Gesperrt as fehler:
            ergebnisse.append(fehler.grund)

    threads = [threading.Thread(target=anlegen) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    auftraege = [e for e in ergebnisse if not isinstance(e, str)]
    assert len(auftraege) == 1 and ergebnisse.count("laeuft_schon") == 7
    assert s.pruefauftrag(ORG, pid) == auftraege[0]
    with gesperrt("laeuft_schon"):
        s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(minutes=1))
    assert arten(s, pid) == VH


def _auftrag_im_bestand(s: object, auftrag_id: str) -> Pruefauftrag:
    if isinstance(s, PgSpeicher):
        with s._lesen() as conn:
            zeile = pg_speicher._eine(
                conn, "select id, projekt_id, anlass, verlangt_von_id, angaben_stand, angelegt_am, stand, grund,"
                      " beendet_am from portfolio.pruefauftrag where org = %s and id = %s", (ORG, auftrag_id))
        assert zeile is not None
        return pg_speicher._auftrag(zeile)
    assert isinstance(s, SpeicherImGedaechtnis)
    return s._bestand(ORG).pruefauftraege[auftrag_id]


def test_haengender_auftrag_sperrt_nach_30_minuten_nicht_mehr(v):
    s, pid = v
    alt = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    with gesperrt("laeuft_schon"):
        s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + PRUEF_FRIST - timedelta(seconds=1))
    assert s.pruefauftrag(ORG, pid) == alt  # Lesen aendert nichts
    neu = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(minutes=31))
    assert neu.id != alt.id and s.pruefauftrag(ORG, pid) == neu
    # Aeltere Auftraege haben keinen Leseweg; nur hier wird in den Bestand (die Tabelle) geschaut.
    alter = _auftrag_im_bestand(s, alt.id)
    assert (alter.stand, alter.grund, alter.beendet_am) == ("gescheitert", "abgelaufen", T + timedelta(minutes=31))
    for spaet in (lambda: s.bewertung_speichern(ORG, alt.id, alles(4, ("B1",)), T + timedelta(minutes=32)),
                  lambda: s.pruefauftrag_scheitern(ORG, alt.id, "zu spaet", T + timedelta(minutes=32))):
        with pytest.raises(NichtGefunden):  # der alte nimmt nichts mehr an
            spaet()
    bw = s.bewertung_speichern(ORG, neu.id, alles(4, ("B1",)), T + timedelta(minutes=32))
    assert bw.prozent == 80 and arten(s, pid) == VH + ["bewertung"]


def test_bewertung_nach_geaenderten_angaben_wird_verworfen(v):
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), risiken="Neue Risiken."), k(s, "Milo"), T)
    with pytest.raises(Veraltet):
        s.bewertung_speichern(ORG, auftrag.id, alles(4, ("B1",)), T + timedelta(minutes=1))
    assert s.bewertungen(ORG, pid) == [] and s.pruefauftrag(ORG, pid).stand == "veraltet"
    assert arten(s, pid) == VH + ["angaben_geaendert"]


def test_gescheiterter_lauf_zaehlt_nicht_als_bewertung_des_tages(v):
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    assert s.pruefauftrag_scheitern(ORG, auftrag.id, "zeitueberschreitung", T + timedelta(minutes=2)) is None
    gescheitert = s.pruefauftrag(ORG, pid)
    assert (gescheitert.stand, gescheitert.grund) == ("gescheitert", "zeitueberschreitung")
    neu = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(minutes=3))
    assert neu.stand == "offen" and s.bewertungen(ORG, pid) == []
    assert arten(s, pid) == VH + ["bewertung_gescheitert"]


def test_bewertung_mit_falscher_form(v):
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    urteil = alles(4, ("B1",))
    ohne_kriterium = (replace(urteil[0], kriterien=urteil[0].kriterien[1:]),) + urteil[1:]
    for falsch in (ohne_kriterium, alles(4, ("B9",)), (replace(urteil[0], sicht=["kaputt"]),) + urteil[1:]):
        with pytest.raises(Ungueltig):
            s.bewertung_speichern(ORG, auftrag.id, falsch, T)
    assert s.bewertungen(ORG, pid) == [] and s.pruefauftrag(ORG, pid).stand == "offen"
    assert arten(s, pid) == VH


# --- Entscheidung ----------------------------------------------------------------------------

def test_annehmen_ueber_der_schwelle(v):
    s, pid = v
    e = angenommen(s, pid)
    p = s.projekt(ORG, pid)
    assert (p.stand, p.projektleitung_id) == ("angenommen", k(s, "Kira"))
    assert (e.art, e.ueberstimmt, e.prozent, e.schwelle, e.von_id) == ("angenommen", False, 80, 70, k(s, "Mara"))
    assert s.entscheidungen(ORG, pid) == [e]
    assert arten(s, pid) == VH + ["bewertung", "entscheidung"]
    letzter = s.verlauf(ORG, pid)[0]
    assert (letzter.alt, letzter.neu) == ("in_pruefung", "angenommen")


def test_annehmen_braucht_eine_projektleitung(v):
    s, pid = v
    bewertet(s, pid, 4)
    with pytest.raises(Ungueltig):
        s.entscheiden(ORG, pid, "angenommen", "", None, False, k(s, "Mara"), T)
    with pytest.raises(NichtGefunden):
        s.entscheiden(ORG, pid, "angenommen", "", "niemand", False, k(s, "Mara"), T)
    assert s.projekt(ORG, pid).stand == "in_pruefung" and arten(s, pid) == VH + ["bewertung"]


def test_annehmen_unter_der_schwelle_ist_gesperrt(v):
    s, pid = v
    assert bewertet(s, pid, 3).prozent == 60
    with gesperrt("unter_schwelle"):
        s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Mara"), T)
    assert s.projekt(ORG, pid).stand == "in_pruefung" and arten(s, pid) == VH + ["bewertung"]


def test_annehmen_ohne_bewertung_ist_gesperrt(v):
    s, pid = v
    with gesperrt("keine_bewertung"):
        s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Mara"), T)
    assert s.entscheidungen(ORG, pid) == [] and arten(s, pid) == VH


def test_annehmen_mit_veralteter_bewertung_ist_gesperrt(v):
    s, pid = v
    bewertet(s, pid, 4)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Anders."), k(s, "Milo"), T)
    s.einreichung_bestaetigen(ORG, pid, k(s, "Milo"), T)
    with gesperrt("bewertung_veraltet"):
        s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Mara"), T)
    assert arten(s, pid) == VH + ["bewertung", "angaben_geaendert", "einreichung_bestaetigt"]


def test_ueberstimmen_braucht_begruendung_und_bleibt_sichtbar(v):
    s, pid = v
    bewertet(s, pid, 3)
    with pytest.raises(Ungueltig):
        s.entscheiden(ORG, pid, "angenommen", "   ", k(s, "Kira"), True, k(s, "Gesa"), T)
    e = s.entscheiden(ORG, pid, "angenommen", " Gesetzliche Frist ", k(s, "Kira"), True, k(s, "Gesa"), T)
    assert (e.ueberstimmt, e.prozent, e.schwelle, e.begruendung) == (True, 60, SCHWELLE_VORGABE, "Gesetzliche Frist")
    assert s.projekt(ORG, pid).stand == "angenommen"
    assert arten(s, pid) == VH + ["bewertung", "entscheidung"]
    assert s.verlauf(ORG, pid)[0].neu == "angenommen (überstimmt): Gesetzliche Frist"


def test_ueberstimmen_ohne_not_gilt_als_normale_annahme(v):
    s, pid = v
    bewertet(s, pid, 4)
    # Ueberstimmen verlangen darf nur die Geschaeftsfuehrung, auch wenn es nicht noetig ist (wie die Route).
    e = s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), True, k(s, "Gesa"), T)
    assert e.ueberstimmt is False and s.verlauf(ORG, pid)[0].neu == "angenommen"
    assert arten(s, pid) == VH + ["bewertung", "entscheidung"]


@pytest.mark.parametrize("art", ["abgelehnt", "zurueckgestellt"])
def test_ablehnen_und_zurueckstellen_brauchen_begruendung(v, art):
    s, pid = v
    for leer in ("", "   ", "x" * 1001):
        with pytest.raises(Ungueltig):
            s.entscheiden(ORG, pid, art, leer, None, False, k(s, "Mara"), T)
    e = s.entscheiden(ORG, pid, art, "Passt gerade nicht", None, False, k(s, "Mara"), T)
    assert (e.art, e.prozent, e.begruendung) == (art, None, "Passt gerade nicht")
    assert s.projekt(ORG, pid).stand == art and s.projekt(ORG, pid).projektleitung_id is None
    assert arten(s, pid) == VH + ["entscheidung"]


def test_zweite_entscheidung_ist_gesperrt(v):
    s, pid = v
    angenommen(s, pid)
    with gesperrt("entschieden"):
        s.entscheiden(ORG, pid, "abgelehnt", "Doch nicht", None, False, k(s, "Mara"), T)
    assert arten(s, pid).count("entscheidung") == 1 and len(s.entscheidungen(ORG, pid)) == 1


def test_entscheiden_im_vorhaben_und_zweimal_zurueckstellen_ist_falscher_stand(s):
    p = s.vorhaben_anlegen(ORG, milos_angaben(s), k(s, "Milo"), T)
    with gesperrt("falscher_stand"):
        s.entscheiden(ORG, p.id, "abgelehnt", "Grund", None, False, k(s, "Mara"), T)
    _, pid = vorhaben(s)
    s.entscheiden(ORG, pid, "zurueckgestellt", "Später", None, False, k(s, "Mara"), T)
    with gesperrt("falscher_stand"):
        s.entscheiden(ORG, pid, "zurueckgestellt", "Noch später", None, False, k(s, "Mara"), T)
    assert arten(s, p.id) == ["vorhaben_angelegt"] and arten(s, pid) == VH + ["entscheidung"]


@pytest.mark.parametrize("art, ueberstimmen, begruendung, leitung", [
    ("angenommen", True, "Gesetzliche Frist", "Kira"),
    ("abgelehnt", False, "Passt gerade nicht", None),
    ("zurueckgestellt", False, "Erst nächstes Jahr", None),
])
def test_entscheiden_macht_offene_auftraege_veraltet(v, art, ueberstimmen, begruendung, leitung):
    # Ein Lauf, der erst nach der Entscheidung fertig wird, aendert den Wert nicht mehr.
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    spaeter = T + timedelta(minutes=5)
    e = s.entscheiden(ORG, pid, art, begruendung, k(s, leitung) if leitung else None, ueberstimmen,
                      k(s, "Gesa"), T + timedelta(minutes=1))
    assert e.prozent is None
    assert (s.pruefauftrag(ORG, pid).stand, s.pruefauftrag(ORG, pid).beendet_am) == (
        "veraltet", T + timedelta(minutes=1))
    with pytest.raises(Veraltet):
        s.bewertung_speichern(ORG, auftrag.id, alles(4, ("B1",)), spaeter)
    with pytest.raises(Veraltet):
        s.pruefauftrag_scheitern(ORG, auftrag.id, "budget", spaeter)
    assert s.bewertungen(ORG, pid) == [] and s.entscheidungen(ORG, pid)[0].prozent is None
    assert s.pruefauftrag(ORG, pid).stand == "veraltet"
    assert arten(s, pid) == VH + ["entscheidung"]


def test_entscheiden_laesst_die_letzte_bewertung_stehen(v):
    s, pid = v
    bewertet(s, pid, 3)  # 60 %
    morgen = T + timedelta(days=1)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Noch weniger Anrufe."), k(s, "Milo"), morgen)
    s.einreichung_bestaetigen(ORG, pid, k(s, "Milo"), morgen)
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, morgen)  # der Lauf zu den neuen Angaben
    e = s.entscheiden(ORG, pid, "angenommen", "Gesetzliche Frist", k(s, "Kira"), True, k(s, "Gesa"), morgen)
    assert (e.ueberstimmt, e.prozent) == (True, 60)
    with pytest.raises(Veraltet):
        s.bewertung_speichern(ORG, auftrag.id, alles(5, ("B1",)), morgen)
    assert [b.prozent for b in s.bewertungen(ORG, pid)] == [60]
    assert s.projekt(ORG, pid).stand == "angenommen"


def test_zurueckgestelltes_laesst_sich_aendern_und_neu_bestaetigen(v):
    s, pid = v
    s.entscheiden(ORG, pid, "zurueckgestellt", "Erst nächstes Jahr", None, False, k(s, "Mara"), T)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), wunschtermin=None), k(s, "Milo"), T)
    assert s.projekt(ORG, pid).stand == "vorhaben" and s.projekt(ORG, pid).termin is None
    s.einreichung_setzen(ORG, pid, milos_angaben(s), k(s, "Milo"), T)
    assert s.einreichung_bestaetigen(ORG, pid, k(s, "Milo"), T).stand == "in_pruefung"
    assert arten(s, pid) == VH + ["entscheidung", "angaben_geaendert", "angaben_geaendert",
                                  "einreichung_bestaetigt"]


def test_nach_der_annahme_sind_die_angaben_fest(v):
    s, pid = v
    angenommen(s, pid)
    with gesperrt("entschieden"):
        s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Neu"), k(s, "Milo"), T)
    with gesperrt("entschieden"):
        s.beleg_anlegen(ORG, pid, "nutzen", "Noch einer", "Ablage", k(s, "Milo"), T)
    with gesperrt("entschieden"):
        s.beleg_zurueckziehen(ORG, s.belege(ORG, pid)[0].id, k(s, "Milo"), T)
    with gesperrt("entschieden"):
        s.einreichung_bestaetigen(ORG, pid, k(s, "Milo"), T)
    assert s.projekt(ORG, pid).stand == "angenommen" and len(s.belege(ORG, pid)) == 1
    assert arten(s, pid) == VH + ["bewertung", "entscheidung"]


def test_leitung_verlangt_neue_bewertung_nach_der_annahme(v):
    s, pid = v
    angenommen(s, pid)
    with gesperrt("heute_schon"):
        s.pruefauftrag_anlegen(ORG, pid, "leitung", k(s, "Kira"), T + timedelta(hours=1))
    morgen = T + timedelta(days=1)
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "leitung", k(s, "Kira"), morgen)
    bw = s.bewertung_speichern(ORG, auftrag.id, alles(5, ("B1",)), morgen)
    assert (bw.anlass, bw.verlangt_von_id, bw.prozent) == ("leitung", k(s, "Kira"), 100)
    assert [b.prozent for b in s.bewertungen(ORG, pid)] == [100, 80]
    assert arten(s, pid) == VH + ["bewertung", "entscheidung", "bewertung"]


# --- Vorziehen und Kapazitaet ----------------------------------------------------------------

def test_vorziehen(v):
    s, pid = v
    angenommen(s, pid)
    vz = s.vorziehen_setzen(ORG, pid, " Messe im März ", k(s, "Gesa"), T)
    assert (vz.grund, vz.gesetzt_von_id) == ("Messe im März", k(s, "Gesa")) and s.vorgezogen(ORG) == [vz]
    with pytest.raises(Doppelt):
        s.vorziehen_setzen(ORG, pid, "Nochmal", k(s, "Gesa"), T)
    with pytest.raises(Ungueltig):
        s.vorziehen_entfernen(ORG, pid, "  ", k(s, "Gesa"), T)
    weg = s.vorziehen_entfernen(ORG, pid, "Messe verschoben", k(s, "Ida"), T + timedelta(days=1))
    assert s.vorgezogen(ORG) == []
    assert (weg.id, weg.entfernt_von_id, weg.entfernt_am, weg.entfernt_grund) == (
        vz.id, k(s, "Ida"), T + timedelta(days=1), "Messe verschoben")
    with pytest.raises(NichtGefunden):
        s.vorziehen_entfernen(ORG, pid, "Noch einmal", k(s, "Ida"), T)
    assert arten(s, pid) == VH + ["bewertung", "entscheidung", "vorgezogen", "vorziehen_entfernt"]


def test_vorziehen_nur_bei_angenommenen(v):
    s, pid = v
    with gesperrt("falscher_stand"):
        s.vorziehen_setzen(ORG, pid, "Wichtig", k(s, "Gesa"), T)
    assert s.vorgezogen(ORG) == [] and arten(s, pid) == VH


def test_kapazitaet_setzen_und_ersetzen(v):
    s, pid = v
    it = k(s, "IT")
    s.kapazitaet_setzen(ORG, it, "2027-01", 40, k(s, "Ida"), T)
    zweit = s.kapazitaet_setzen(ORG, it, "2027-01", 35, k(s, "Ida"), T + timedelta(hours=1))
    assert s.kapazitaeten(ORG) == [zweit] and (zweit.tage, zweit.gesetzt_am) == (35, T + timedelta(hours=1))
    for monat, tage in (("2027-01", True), ("2027-01", -1), ("2027-01", 2001), ("2027-13", 10), ("2027-01", 2.0)):
        with pytest.raises(Ungueltig):
            s.kapazitaet_setzen(ORG, it, monat, tage, k(s, "Ida"), T)
    with pytest.raises(NichtGefunden):
        s.kapazitaet_setzen(ORG, "keine-abteilung", "2027-01", 10, k(s, "Ida"), T)
    assert s.kapazitaet_setzen(ORG, it, "2027-02", 0, k(s, "Ida"), T).tage == 0
    assert s.kapazitaet_setzen(ORG, it, "2027-03", 2000, k(s, "Ida"), T).tage == 2000
    assert [(x.monat, x.tage) for x in s.kapazitaeten(ORG)] == [("2027-01", 35), ("2027-02", 0), ("2027-03", 2000)]
    assert arten(s, pid) == VH  # Kapazitaet gehoert zu keinem Projekt


# --- Befuellen -------------------------------------------------------------------------------

def test_befuellen_ohne_verlauf(s):
    assert s.schwelle(ORG) == SCHWELLE_VORGABE == 70
    s.schwelle_setzen(ORG, 75)
    assert s.schwelle(ORG) == 75
    with pytest.raises(Ungueltig):
        s.schwelle_setzen(ORG, True)
    p = s.projekt_anlegen(ORG, "Altprojekt", "extern", "Kunde", k(s, "Ida"), k(s, "Ida"), T, stand="in_pruefung")
    e = s.einreichung_einspielen(ORG, p.id, milos_angaben(s), T)
    assert e.bestaetigt is True and s.einreichung(ORG, p.id) == e and s.projekt(ORG, p.id) == p
    with pytest.raises(Doppelt):
        s.einreichung_einspielen(ORG, p.id, milos_angaben(s), T)
    assert arten(s, p.id) == []


def _laufendes_mit_einreichung(s):
    p = s.projekt_anlegen(ORG, "Altprojekt", "extern", "Kunde", k(s, "Ida"), k(s, "Ida"), T)
    s.einreichung_einspielen(ORG, p.id, milos_angaben(s), T)
    return p


def test_beleg_einspielen_ist_gesehen_und_laesst_den_stand(s):
    p = _laufendes_mit_einreichung(s)
    spaeter = T + timedelta(minutes=5)
    beleg = s.beleg_einspielen(ORG, p.id, "nutzen", " Anrufstatistik 2026 ", "Ablage", k(s, "Gesa"), spaeter)
    assert (beleg.projekt_id, beleg.kurz, beleg.zu, beleg.beschreibung, beleg.verweis) == (
        p.id, "B1", "nutzen", "Anrufstatistik 2026", "Ablage")
    assert (beleg.angelegt_am, beleg.gesehen_von_id, beleg.gesehen_am, beleg.zurueckgezogen_am) == (
        spaeter, k(s, "Gesa"), spaeter, None)
    zweiter = s.beleg_einspielen(ORG, p.id, "passung", "Beschluss", "Protokoll", k(s, "Gesa"), spaeter)
    assert zweiter.kurz == "B2" and s.belege(ORG, p.id) == [beleg, zweiter]
    assert s.projekt(ORG, p.id) == p and s.projekt(ORG, p.id).stand == "laeuft"
    assert s.einreichung(ORG, p.id).bestaetigt is True
    eintrag = s.verlauf(ORG, p.id)[-1]
    assert (eintrag.art, eintrag.urheber_id, eintrag.alt, eintrag.neu, eintrag.zeit) == (
        "beleg_angelegt", k(s, "Gesa"), "", "B1 (nutzen)", spaeter)
    assert arten(s, p.id) == ["beleg_angelegt", "beleg_angelegt"]


def test_beleg_einspielen_nur_mit_einreichung_und_mitglied(s):
    p = _laufendes_mit_einreichung(s)
    ohne = s.projekt_anlegen(ORG, "Ohne Einreichung", "intern", "IT", k(s, "Ida"), k(s, "Ida"), T)
    gesa = k(s, "Gesa")
    fremde_person = s.mitglied_anlegen(FREMD, "Vera", s.abteilung_einspielen(FREMD, "Vertrieb").id, "leitung").id
    for org, pid, seher in ((FREMD, p.id, gesa), ("unbekannt", p.id, gesa), (ORG, "gibtsnicht", gesa),
                            (ORG, ohne.id, gesa), (ORG, p.id, "niemand"), (ORG, p.id, fremde_person)):
        with pytest.raises(NichtGefunden):
            s.beleg_einspielen(org, pid, "nutzen", "Beleg", "Ablage", seher, T)
    for zu, beschreibung, verweis in (("zeitplan", "Beleg", "Ablage"), ("nutzen", "  ", "Ablage"),
                                      ("nutzen", "Beleg", "x" * 301)):
        with pytest.raises(Ungueltig):
            s.beleg_einspielen(ORG, p.id, zu, beschreibung, verweis, gesa, T)
    assert s.belege(ORG, p.id) == [] and s.belege(ORG, ohne.id) == [] and arten(s, p.id) == []


# --- Organisation und Urheber ----------------------------------------------------------------

def _alles_lesen(s, org, pid, beleg_id):
    return (s.projekte(org), s.einreichung(org, pid), s.belege(org, pid), s.beleg(org, beleg_id),
            s.bewertungen(org, pid), s.pruefauftrag(org, pid), s.entscheidungen(org, pid), s.vorgezogen(org),
            s.kapazitaeten(org), s.ziele(org), s.schwelle(org), s.verlauf(org, pid), s.projekt(org, pid))


def _schreibende(lg, org, urheber):
    """Jeder schreibende Aufruf mit Kennungen, mit denen er fuer ein Mitglied von `ORG` gelingen wuerde."""
    s, angaben = lg.s, milos_angaben(lg.s)
    return [
        lambda: s.vorhaben_anlegen(org, angaben, urheber, T),
        lambda: s.einreichung_setzen(org, lg.pid, replace(angaben, nutzen="Neu"), urheber, T),
        lambda: s.beleg_anlegen(org, lg.pid, "nutzen", "Beleg", "Ablage", urheber, T),
        lambda: s.beleg_gesehen(org, lg.beleg_id, urheber, T),
        lambda: s.beleg_zurueckziehen(org, lg.beleg_id, urheber, T),
        lambda: s.einreichung_bestaetigen(org, lg.pid, urheber, T),
        lambda: s.pruefauftrag_anlegen(org, lg.pid, "eingang", urheber, T + timedelta(hours=1)),
        lambda: s.entscheiden(org, lg.pid, "abgelehnt", "Grund", None, False, urheber, T),
        lambda: s.vorziehen_setzen(org, lg.frei, "Grund", urheber, T),
        lambda: s.vorziehen_entfernen(org, lg.vorne, "Grund", urheber, T),
        lambda: s.kapazitaet_setzen(org, lg.it, "2027-01", 10, urheber, T),
    ]


def _bild(lg, org):
    """Alles, was die schreibenden Aufrufe aendern koennten, aus Sicht von `org`."""
    s = lg.s
    return (_alles_lesen(s, org, lg.pid, lg.beleg_id),
            [(s.projekt(org, x), s.verlauf(org, x)) for x in (lg.frei, lg.vorne)])


@pytest.fixture
def lage(v):
    """Milos Vorhaben mit offenem Pruefauftrag, ein angenommenes und ein angenommenes vorgezogenes
    Vorhaben, eine gepflegte Kapazitaet und eine zweite Organisation mit eigener Person."""
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    _, frei = vorhaben(s)
    angenommen(s, frei)
    _, vorne = vorhaben(s)
    angenommen(s, vorne)
    s.vorziehen_setzen(ORG, vorne, "Messe", k(s, "Gesa"), T)
    fremde_abteilung = s.abteilung_einspielen(FREMD, "Vertrieb")
    fremde_person = s.mitglied_anlegen(FREMD, "Vera", fremde_abteilung.id, "leitung")
    s.kapazitaet_setzen(ORG, k(s, "IT"), "2027-01", 40, k(s, "Ida"), T)
    return SimpleNamespace(s=s, pid=pid, beleg_id=s.belege(ORG, pid)[0].id, auftrag_id=auftrag.id, frei=frei,
                           vorne=vorne, it=k(s, "IT"), fremde_person=fremde_person.id)


def test_fremde_organisation(lage):
    s = lage.s
    vorher = _bild(lage, ORG)
    for org in (FREMD, "unbekannt"):
        assert _bild(lage, org) == (([], None, [], None, [], None, [], [], [], [], SCHWELLE_VORGABE, [], None),
                                    [(None, []), (None, [])])
        for urheber in (k(s, "Mara"), lage.fremde_person):
            for schreiben in _schreibende(lage, org, urheber):
                with pytest.raises(NichtGefunden):
                    schreiben()
        with pytest.raises(NichtGefunden):
            s.bewertung_speichern(org, lage.auftrag_id, alles(4, ("B1",)), T)
        with pytest.raises(NichtGefunden):
            s.pruefauftrag_scheitern(org, lage.auftrag_id, "Grund", T)
    assert _bild(lage, ORG) == vorher and arten(s, lage.pid) == VH and len(s.vorgezogen(ORG)) == 1
    assert s.projekte(FREMD) == [] and s.kapazitaeten(FREMD) == [] and s.vorgezogen(FREMD) == []


def test_urheber_muss_mitglied_sein(lage):
    s = lage.s
    vorher = _bild(lage, ORG)
    for urheber in ("niemand", lage.fremde_person):
        for schreiben in _schreibende(lage, ORG, urheber):
            with pytest.raises(NichtGefunden):
                schreiben()
    assert _bild(lage, ORG) == vorher and arten(s, lage.pid) == VH and len(s.vorgezogen(ORG)) == 1


def test_schreibende_aufrufe_der_lage_gelingen_mit_mitglied(lage):
    """Gegenprobe: mit einem Mitglied gelingt jeder Aufruf, die Faelle oben scheitern also am Urheber."""
    for schreiben in _schreibende(lage, ORG, k(lage.s, "Mara")):
        schreiben()
    assert lage.s.projekt(ORG, lage.pid).stand == "abgelehnt"
    assert [v.projekt_id for v in lage.s.vorgezogen(ORG)] == [lage.frei]


def test_gruende_vollstaendig(s):
    """Jeder Grund aus GRUENDE wird erreicht, und jeder erreichte Grund steht in GRUENDE."""
    geworfen: set[str] = set()

    def grund(aufruf):
        with pytest.raises(Gesperrt) as fehler:
            aufruf()
        geworfen.add(fehler.value.grund)

    mara, kira, milo = k(s, "Mara"), k(s, "Kira"), k(s, "Milo")
    roh = s.vorhaben_anlegen(ORG, milos_angaben(s), milo, T)
    grund(lambda: s.pruefauftrag_anlegen(ORG, roh.id, "eingang", None, T))                    # falscher_stand
    _, pid = vorhaben(s)
    grund(lambda: s.entscheiden(ORG, pid, "angenommen", "", kira, False, mara, T))           # keine_bewertung
    s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    grund(lambda: s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T))                       # laeuft_schon
    s.bewertung_speichern(ORG, s.pruefauftrag(ORG, pid).id, alles(3, ("B1",)), T)
    grund(lambda: s.entscheiden(ORG, pid, "angenommen", "", kira, False, mara, T))           # unter_schwelle
    grund(lambda: s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T + timedelta(days=1)))  # unveraendert
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Anders."), milo, T)
    s.einreichung_bestaetigen(ORG, pid, milo, T)
    grund(lambda: s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T))                       # heute_schon
    grund(lambda: s.entscheiden(ORG, pid, "angenommen", "", kira, False, mara, T))           # bewertung_veraltet
    s.entscheiden(ORG, pid, "abgelehnt", "Nein", None, False, mara, T)
    grund(lambda: s.einreichung_setzen(ORG, pid, milos_angaben(s), milo, T))                 # entschieden
    assert geworfen == set(GRUENDE) and len(GRUENDE) == 8


# --- Nullzeichen und einzelne Surrogate: Postgres speichert keins, darum weisen beide Speicher sie gleich ab --


def _stand_lesen(s, *pids):
    """Was ein abgewiesener Aufruf nicht aendern darf."""
    return (s.abteilungen(ORG), s.mitglieder(ORG), s.projekte(ORG), s.ziele(ORG), s.anwaerter(ORG),
            s.org_verlauf(ORG), s.zugriffe(ORG), s.vorgezogen(ORG), s.kapazitaeten(ORG),
            [(s.verlauf(ORG, p), s.belege(ORG, p), s.anteile(ORG, p), s.pakete(ORG, p), s.entscheidungen(ORG, p),
              s.einreichung(ORG, p)) for p in pids])


def test_nullzeichen_in_eingegebenem_text_ist_ungueltig(s, zeichen):
    NUL = f"A{zeichen}B"  # noqa: N806
    milo, kemal, gesa, kira = (kennung(s, n) for n in ("Milo", "Kemal", "Gesa", "Kira"))
    it = kennung(s, "IT")
    _, pid = vorhaben(s)                                                      # in_pruefung
    offen = s.vorhaben_anlegen(ORG, milos_angaben(s), milo, T).id             # noch ein Vorhaben
    laeuft = s.projekt_anlegen(ORG, "Laufend", "extern", "Kunde", kemal, kemal, T).id
    anteil = s.anteil_anlegen(ORG, laeuft, it, "2027-01", "2027-03", kemal, T).id
    ziel = s.ziel_anlegen(ORG, "Mehr Kunden", gesa, T).id
    ole = s.anwaerter_melden(ORG, "member:ole", "Ole", T).id
    angaben = milos_angaben(s)
    vorher = _stand_lesen(s, pid, offen, laeuft)
    aufrufe = {
        "name": lambda: s.vorhaben_anlegen(ORG, replace(angaben, name=NUL), milo, T),
        "ziel": lambda: s.vorhaben_anlegen(ORG, replace(angaben, ziel=NUL), milo, T),
        "nutzen": lambda: s.einreichung_setzen(ORG, offen, replace(angaben, nutzen=NUL), milo, T),
        "aufwand": lambda: s.einreichung_setzen(ORG, offen, replace(angaben, aufwaende=(
            AufwandsAngabe(NUL, 20, "2027-01", "2027-03"),)), milo, T),
        "beleg": lambda: s.beleg_anlegen(ORG, offen, "nutzen", NUL, "Ablage", milo, T),
        "beleg_verweis": lambda: s.beleg_anlegen(ORG, offen, "nutzen", "Statistik", NUL, milo, T),
        "entscheidung": lambda: s.entscheiden(ORG, pid, "zurueckgestellt", NUL, None, False, gesa, T),
        "vorziehen": lambda: s.vorziehen_setzen(ORG, laeuft, NUL, gesa, T),
        "vertrag": lambda: s.vertrag_setzen(ORG, laeuft, "unterschrieben", NUL, kemal, T),
        "pflege_name": lambda: s.angaben_pflegen(ORG, laeuft, NUL, None, None, kemal, T),
        "pflege_auftraggeber": lambda: s.angaben_pflegen(ORG, laeuft, None, None, NUL, kemal, T),
        "projektleitung": lambda: s.projektleitung_benennen(ORG, laeuft, kira, NUL, gesa, T),
        "paket": lambda: s.paket_anlegen(ORG, anteil, NUL, 5, kemal, T),
        "abteilung": lambda: s.abteilung_anlegen(ORG, NUL, gesa, T),
        "abteilung_umbenennen": lambda: s.abteilung_umbenennen(ORG, it, NUL, gesa, T),
        "ziel_anlegen": lambda: s.ziel_anlegen(ORG, NUL, gesa, T),
        "ziel_beenden": lambda: s.ziel_beenden(ORG, ziel, NUL, gesa, T),
        "melden_name": lambda: s.anwaerter_melden(ORG, "member:neu", NUL, T),
        "melden_kennung": lambda: s.anwaerter_melden(ORG, f"member:{zeichen}", "Neu", T),
        "ablehnen": lambda: s.anwaerter_ablehnen(ORG, ole, NUL, gesa, T),
        "zugriff": lambda: s.zugriff_festhalten(ORG, kemal, laeuft, NUL, "auskunft", T),
        "monat": lambda: s.kapazitaet_setzen(ORG, it, f"2027-01{zeichen}", 5, gesa, T),
    }
    for was, aufruf in aufrufe.items():
        with pytest.raises(Ungueltig) as fehler:
            aufruf()
        assert was in ("monat", "melden_kennung") or str(fehler.value) == NULLZEICHEN, (was, fehler.value)
    for org, aufruf in (("neu-a", lambda: s.erste_geschaeftsfuehrung("neu-a", "member:x", NUL, "Betrieb", T)),
                        ("neu-b", lambda: s.erste_geschaeftsfuehrung("neu-b", "member:x", "Xaver", NUL, T))):
        with pytest.raises(Ungueltig):
            aufruf()
        assert s.mitglieder(org) == [] and s.abteilungen(org) == []
    assert _stand_lesen(s, pid, offen, laeuft) == vorher


def test_nullzeichen_vom_modell_faellt_still_weg(v, zeichen):
    """Was das Modell schreibt (Urteil, Begruendungen, To-dos, Grund eines Fehlschlags), scheitert nicht."""
    s, pid = v
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    sichten = tuple(replace(sicht, urteil=f"Ur{zeichen}teil", todos=(f"To{zeichen}do",),
                            kriterien=tuple(replace(k, begruendung=f"Gr{zeichen}und") for k in sicht.kriterien))
                    for sicht in alles(4, ("B1",)))
    bewertung = s.bewertung_speichern(ORG, auftrag.id, sichten, T)
    gelesen = s.bewertungen(ORG, pid)[0]
    assert gelesen == bewertung
    assert {(x.urteil, x.todos) for x in gelesen.sichten} == {("Urteil", ("Todo",))}
    assert "Grund" in {k.begruendung for x in gelesen.sichten for k in x.kriterien}
    _, zweites = vorhaben(s)
    auftrag = s.pruefauftrag_anlegen(ORG, zweites, "eingang", None, T)
    s.pruefauftrag_scheitern(ORG, auftrag.id, f"Mo{zeichen}dell", T)
    assert s.pruefauftrag(ORG, zweites).grund == "Modell"

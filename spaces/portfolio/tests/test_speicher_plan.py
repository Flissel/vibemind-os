"""Tests fuer den Plan-Vorschlag im Speicher: anlegen, fuellen, bestaetigen, verwerfen.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Rechte prueft der Dienst; der Speicher prueft den
Stand und nur, wer das Ganze bestaetigt und verwirft (test_rechte_unter_dem_schloss.py). Ein Vorschlag wirkt erst,
wenn alle Stellen bestaetigt haben.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta

import pytest

from spaces.portfolio.fortschritt import projekt_fortschritt
from spaces.portfolio.modell import NULLZEICHEN
from spaces.portfolio.plan import PlanAnteil, PlanPaket
from spaces.portfolio.speicher import (
    GRUENDE,
    PLAN_FRIST,
    PLAN_GRUENDE,
    Doppelt,
    Gesperrt,
    NichtGefunden,
    Ungueltig,
    Veraltet,
)
from spaces.portfolio.tests.hilfen import ORG, T, bewertet, firma, kennung, speicher_fixture, von_hand, vorhaben
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.tests.hilfen import zeichen  # noqa: F401  (Fixture)

FREMD = "fremd"


@contextmanager
def gesperrt(grund):
    with pytest.raises(Gesperrt) as fehler:
        yield
    assert fehler.value.grund == grund and grund in PLAN_GRUENDE


def k(s, name):
    return kennung(s, name)


def angenommen(s):
    """Milos Vorhaben, bewertet und von Ida angenommen, Projektleitung Kira. Gibt die Projekt-Kennung."""
    _, pid = vorhaben(s)
    bewertet(s, pid, 5)
    s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Ida"), T)
    return pid


def zwei_anteile(s, fuer_space=False):
    return (PlanAnteil(k(s, "IT"), "2027-01", "2027-03",
                       (PlanPaket("Vorbereitung", 4, False), PlanPaket("Umsetzung", 12, fuer_space))),
            PlanAnteil(k(s, "Marketing"), "2027-02", "2027-04", (PlanPaket("Kampagne", 8, False),)))


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


@pytest.fixture
def pid(s):
    return angenommen(s)


@pytest.fixture
def plan(s, pid):
    """Ein offener Vorschlag mit Anteilen fuer IT und Marketing."""
    p = s.plan_anlegen(ORG, pid, T)
    return s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Je Abteilung ein Anteil.", T)


def alle_bestaetigen(s, plan_id, reihenfolge=("ganz", "IT", "Marketing"), jetzt=T):
    wer = {"ganz": "Kira", "IT": "Ida", "Marketing": "Mara"}
    ergebnis = None
    for stelle in reihenfolge:
        if stelle == "ganz":
            ergebnis = s.plan_ganz_bestaetigen(ORG, plan_id, k(s, wer[stelle]), jetzt)
        else:
            ergebnis = s.plan_anteil_bestaetigen(ORG, plan_id, k(s, stelle), k(s, wer[stelle]), jetzt)
    return ergebnis


def ruhen(s, pid):
    """In dieser Stufe aendert kein Aufruf ein angenommenes Projekt; hier ruht es von Hand."""
    von_hand(s, pid, lambda _, b: b.projekte.__setitem__(pid, replace(b.projekte[pid], stand="ruht")))


def angelegt(s, pid):
    """Anteile und Pakete des Projekts ohne Kennungen, zum Vergleichen."""
    name = {a.id: a.name for a in s.abteilungen(ORG)}
    anteile = sorted((name[a.abteilung_id], a.start_monat, a.end_monat) for a in s.anteile(ORG, pid))
    pakete = sorted((p.titel, p.aufwand_pt, p.stand) for p in s.pakete(ORG, pid))
    return anteile, pakete


# --- Anlegen, Fuellen, Scheitern ------------------------------------------------------------

def test_plan_anlegen(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    assert (p.projekt_id, p.stand, p.anteile, p.begruendung, p.angelegt_am) == (pid, "entsteht", (), "", T)
    assert (p.ganz_bestaetigt_von_id, p.ganz_bestaetigt_am, p.verworfen_grund) == (None, None, "")
    assert s.plan(ORG, p.id) == p and s.plaene(ORG, pid) == [p]


def test_plan_gruende_getrennt():
    assert PLAN_GRUENDE == ("nicht_angenommen", "plan_offen", "entsteht", "verworfen", "gilt", "gescheitert",
                            "anteil_vorhanden", "plan_vor_beteiligen", "vertrag_fehlt")
    assert GRUENDE == ("laeuft_schon", "falscher_stand", "unveraendert", "heute_schon", "entschieden",
                       "keine_bewertung", "bewertung_veraltet", "unter_schwelle")


def test_plan_anlegen_nur_angenommen(s):
    _, pid = vorhaben(s)  # in_pruefung
    with gesperrt("nicht_angenommen"):
        s.plan_anlegen(ORG, pid, T)
    assert s.plaene(ORG, pid) == []
    with pytest.raises(NichtGefunden):
        s.plan_anlegen(ORG, "unbekannt", T)
    with pytest.raises(NichtGefunden):
        s.plan_anlegen(FREMD, pid, T)


def test_plan_anlegen_nur_einer_zur_zeit(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    with gesperrt("plan_offen"):
        s.plan_anlegen(ORG, pid, T + PLAN_FRIST - timedelta(seconds=1))
    s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Begründung.", T)
    with gesperrt("plan_offen"):
        s.plan_anlegen(ORG, pid, T + timedelta(days=3))  # offen sperrt ohne Frist
    assert len(s.plaene(ORG, pid)) == 1


def test_liegengebliebener_vorschlag_sperrt_nach_30_minuten_nicht_mehr(s, pid):
    alt = s.plan_anlegen(ORG, pid, T)
    neu = s.plan_anlegen(ORG, pid, T + PLAN_FRIST)
    assert PLAN_FRIST == timedelta(minutes=30)
    alt_jetzt = s.plan(ORG, alt.id)
    assert (alt_jetzt.stand, alt_jetzt.verworfen_grund) == ("gescheitert", "nicht_erreichbar")
    with pytest.raises(Veraltet):
        s.plan_fuellen(ORG, alt.id, zwei_anteile(s), "Zu spät.", T + PLAN_FRIST)
    assert s.plan(ORG, alt.id) == alt_jetzt
    assert s.plan_fuellen(ORG, neu.id, zwei_anteile(s), "Rechtzeitig.", T + PLAN_FRIST).stand == "offen"
    assert [p.id for p in s.plaene(ORG, pid)] == [neu.id, alt.id]  # neueste zuerst


def test_liegengebliebener_vorschlag_steht_im_verlauf_wie_ein_gescheiterter(s, pid):
    """Beide Wege zu `gescheitert` (plan_scheitern und Ablauf beim Anlegen) hinterlassen denselben Eintrag."""
    s.plan_anlegen(ORG, pid, T)
    vorher = len(s.verlauf(ORG, pid))
    s.plan_anlegen(ORG, pid, T + PLAN_FRIST)
    neu = s.verlauf(ORG, pid)[:len(s.verlauf(ORG, pid)) - vorher]
    assert [(e.art, e.urheber_id, e.alt, e.neu, e.zeit) for e in neu] == [
        ("plan_gescheitert", "", "", "nicht_erreichbar", T + PLAN_FRIST)]
    # Auch wenn der neue Vorschlag danach gesperrt ist: abgelaufen ist abgelaufen, mit Eintrag.
    zweites_pid = angenommen(s)
    s.plan_anlegen(ORG, zweites_pid, T)
    ruhen(s, zweites_pid)
    with gesperrt("nicht_angenommen"):
        s.plan_anlegen(ORG, zweites_pid, T + PLAN_FRIST)
    eintrag = s.verlauf(ORG, zweites_pid)[0]
    assert (eintrag.art, eintrag.urheber_id, eintrag.neu) == ("plan_gescheitert", "", "nicht_erreichbar")
    assert s.plaene(ORG, zweites_pid)[0].stand == "gescheitert"


def test_plan_fuellen(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    voll = s.plan_fuellen(ORG, p.id, zwei_anteile(s), "  Je Abteilung ein Anteil.  ", T)
    assert (voll.stand, voll.anteile, voll.begruendung) == ("offen", zwei_anteile(s), "Je Abteilung ein Anteil.")
    eintrag = s.verlauf(ORG, pid)[0]
    assert (eintrag.art, eintrag.urheber_id) == ("plan_vorgeschlagen", "")  # der Agent ist keine Person


def test_plan_fuellen_nimmt_keine_bestaetigung_mit(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    vorbestaetigt = tuple(replace(a, bestaetigt_von_id=k(s, "Ida"), bestaetigt_am=T) for a in zwei_anteile(s))
    voll = s.plan_fuellen(ORG, p.id, vorbestaetigt, "Begründung.", T)
    assert all(a.bestaetigt_von_id is None and a.bestaetigt_am is None for a in voll.anteile)


@pytest.mark.parametrize("anteile, begruendung, fehler", [
    ((), "Begründung.", Ungueltig),
    ("IT", "Begründung.", Ungueltig),
    (None, "Begründung.", Ungueltig),
    (lambda s: zwei_anteile(s), "", Ungueltig),
    (lambda s: zwei_anteile(s), "x" * 601, Ungueltig),
    (lambda s: zwei_anteile(s), None, Ungueltig),
    (lambda s: (PlanAnteil("fremd", "2027-01", "2027-02", (PlanPaket("A", 1, False),)),), "B.", NichtGefunden),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-01", "2027-02", (PlanPaket("A", 0, False),)),), "B.", Ungueltig),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-01", "2027-02", (PlanPaket("A", 2001, False),)),), "B.", Ungueltig),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-03", "2027-02", (PlanPaket("A", 1, False),)),), "B.", Ungueltig),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-01", "2027-02", ()),), "B.", Ungueltig),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-01", "2027-02", (PlanPaket("A", 1, "ja"),)),), "B.", Ungueltig),
    (lambda s: (PlanAnteil(k(s, "IT"), "2027-01", "2027-02", (PlanPaket("A\nB", 1, False),)),), "B.", Ungueltig),
    (lambda s: zwei_anteile(s)[:1] * 2, "B.", Ungueltig),
])
def test_plan_fuellen_prueft(s, pid, anteile, begruendung, fehler):
    p = s.plan_anlegen(ORG, pid, T)
    vorher = s.verlauf(ORG, pid)
    with pytest.raises(fehler):
        s.plan_fuellen(ORG, p.id, anteile(s) if callable(anteile) else anteile, begruendung, T)
    assert s.plan(ORG, p.id) == p and s.verlauf(ORG, pid) == vorher


def test_fuellen_und_scheitern_nur_solange_es_entsteht(s, pid, plan):
    with pytest.raises(Veraltet):
        s.plan_fuellen(ORG, plan.id, zwei_anteile(s), "Noch einmal.", T)
    with pytest.raises(Veraltet):
        s.plan_scheitern(ORG, plan.id, "antwort_unbrauchbar", T)
    assert s.plan(ORG, plan.id) == plan
    with pytest.raises(NichtGefunden):
        s.plan_fuellen(ORG, "unbekannt", zwei_anteile(s), "B.", T)
    with pytest.raises(NichtGefunden):
        s.plan_scheitern(FREMD, plan.id, "budget", T)


def test_plan_scheitern(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    with pytest.raises(Ungueltig):
        s.plan_scheitern(ORG, p.id, "", T)
    s.plan_scheitern(ORG, p.id, "budget", T)
    gescheitert = s.plan(ORG, p.id)
    assert (gescheitert.stand, gescheitert.verworfen_grund) == ("gescheitert", "budget")
    eintrag = s.verlauf(ORG, pid)[0]
    assert (eintrag.art, eintrag.urheber_id, eintrag.neu) == ("plan_gescheitert", "", "budget")
    with pytest.raises(Veraltet):
        s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Zu spät.", T)
    with gesperrt("gescheitert"):
        s.plan_ganz_bestaetigen(ORG, p.id, k(s, "Kira"), T)
    assert s.plan_anlegen(ORG, pid, T).stand == "entsteht"  # ein neuer Versuch ist moeglich


# --- Bestaetigen ----------------------------------------------------------------------------

def test_vor_bestaetigung_kein_paket(s, pid):                                       # Abnahme 9
    vorher = projekt_fortschritt(s.anteile(ORG, pid), s.pakete(ORG, pid))
    p = s.plan_anlegen(ORG, pid, T)
    s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Begründung.", T)
    alle_bestaetigen(s, p.id, ("ganz", "IT"))  # Marketing fehlt noch
    assert s.anteile(ORG, pid) == [] and s.pakete(ORG, pid) == []
    assert projekt_fortschritt(s.anteile(ORG, pid), s.pakete(ORG, pid)) == vorher
    assert s.projekt(ORG, pid).stand == "angenommen"
    assert s.plan(ORG, p.id).stand == "offen"


def test_bestaetigen_legt_genau_einmal_an(s, pid, plan):
    halb = s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T)
    assert (halb.stand, halb.ganz_bestaetigt_von_id, halb.ganz_bestaetigt_am) == ("offen", k(s, "Kira"), T)
    s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "IT"), k(s, "Ida"), T)
    spaeter = T + timedelta(hours=1)
    fertig = s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "Marketing"), k(s, "Mara"), spaeter)

    assert fertig.stand == "gilt" and s.plan(ORG, plan.id) == fertig
    assert [(a.bestaetigt_von_id, a.bestaetigt_am) for a in fertig.anteile] == [(k(s, "Ida"), T),
                                                                                 (k(s, "Mara"), spaeter)]
    assert s.projekt(ORG, pid).stand == "laeuft"
    assert angelegt(s, pid) == ([("IT", "2027-01", "2027-03"), ("Marketing", "2027-02", "2027-04")],
                                [("Kampagne", 8, "offen"), ("Umsetzung", 12, "offen"), ("Vorbereitung", 4, "offen")])
    anteil_von = {a.abteilung_id: a.id for a in s.anteile(ORG, pid)}
    assert {(p.titel, p.anteil_id) for p in s.pakete(ORG, pid)} == {
        ("Vorbereitung", anteil_von[k(s, "IT")]), ("Umsetzung", anteil_von[k(s, "IT")]),
        ("Kampagne", anteil_von[k(s, "Marketing")])}

    with gesperrt("gilt"):
        s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), spaeter)
    with gesperrt("gilt"):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "IT"), k(s, "Ida"), spaeter)
    with gesperrt("gilt"):
        s.plan_verwerfen(ORG, plan.id, "Doch nicht.", k(s, "Kira"), spaeter)
    assert len(s.anteile(ORG, pid)) == 2 and len(s.pakete(ORG, pid)) == 3


def test_verlauf_nennt_wer_bestaetigt_hat(s, pid, plan):
    vorher = len(s.verlauf(ORG, pid))
    alle_bestaetigen(s, plan.id)
    neu = list(reversed(s.verlauf(ORG, pid)[:len(s.verlauf(ORG, pid)) - vorher]))  # aelteste zuerst
    mara = k(s, "Mara")
    assert [(e.art, e.urheber_id) for e in neu] == [
        ("plan_bestaetigt", k(s, "Kira")), ("plan_anteil_bestaetigt", k(s, "Ida")),
        ("plan_anteil_bestaetigt", mara),
        ("anteil_angelegt", mara), ("paket_angelegt", mara), ("paket_angelegt", mara),
        ("anteil_angelegt", mara), ("paket_angelegt", mara),
        ("plan_gilt", mara)]
    assert (neu[-1].alt, neu[-1].neu) == ("angenommen", "laeuft")
    assert neu[1].neu == "IT" and neu[3].neu == "IT" and neu[4].neu == "Vorbereitung (4 PT)"
    # Was der Agent geschrieben hat, steht nie mit einer Person als Urheber.
    assert all(e.urheber_id == "" for e in s.verlauf(ORG, pid) if e.art == "plan_vorgeschlagen")


def test_reihenfolge_egal(s, pid, plan):
    alle_bestaetigen(s, plan.id, ("Marketing", "IT", "ganz"))
    zweites_pid = angenommen(s)  # ein zweites Projekt derselben Firma, andere Reihenfolge
    p = s.plan_anlegen(ORG, zweites_pid, T)
    s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Je Abteilung ein Anteil.", T)
    alle_bestaetigen(s, p.id, ("ganz", "IT", "Marketing"))
    assert angelegt(s, pid) == angelegt(s, zweites_pid)
    assert s.projekt(ORG, pid).stand == s.projekt(ORG, zweites_pid).stand == "laeuft"
    kira = k(s, "Kira")
    assert {e.urheber_id for e in s.verlauf(ORG, pid) if e.art in ("anteil_angelegt", "paket_angelegt",
                                                                   "plan_gilt")} == {kira}


def test_doppelt_bestaetigen(s, pid, plan):
    s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "IT"), k(s, "Ida"), T)
    s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T)
    stand = s.plan(ORG, plan.id)
    verlauf = s.verlauf(ORG, pid)
    with pytest.raises(Doppelt):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "IT"), k(s, "Ida"), T + timedelta(minutes=1))  # die Leitung
    with pytest.raises(Doppelt):
        s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T + timedelta(minutes=1))  # nur die Projektleitung
    assert s.plan(ORG, plan.id) == stand and s.verlauf(ORG, pid) == verlauf


def test_bestaetigen_unbekannt_oder_fremd(s, pid, plan):
    with pytest.raises(NichtGefunden):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "Kundenservice"), k(s, "Kira"), T)  # nicht im Plan
    with pytest.raises(NichtGefunden):
        s.plan_anteil_bestaetigen(FREMD, plan.id, k(s, "IT"), k(s, "Ida"), T)
    with pytest.raises(NichtGefunden):
        s.plan_ganz_bestaetigen(FREMD, plan.id, k(s, "Kira"), T)
    with pytest.raises(NichtGefunden):
        s.plan_ganz_bestaetigen(ORG, "unbekannt", k(s, "Kira"), T)
    with pytest.raises(NichtGefunden):
        s.plan_ganz_bestaetigen(ORG, plan.id, "niemand", T)
    assert s.plan(FREMD, plan.id) is None and s.plaene(FREMD, pid) == []
    assert s.plan(ORG, plan.id) == plan


def test_bestaetigen_waehrend_es_entsteht(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    with gesperrt("entsteht"):
        s.plan_ganz_bestaetigen(ORG, p.id, k(s, "Kira"), T)
    with gesperrt("entsteht"):
        s.plan_verwerfen(ORG, p.id, "Zu lange.", k(s, "Kira"), T)


def test_projekt_inzwischen_anders_entschieden(s, pid, plan):
    alle_bestaetigen(s, plan.id, ("ganz", "IT"))
    ruhen(s, pid)
    stand, verlauf = s.plan(ORG, plan.id), s.verlauf(ORG, pid)
    with gesperrt("nicht_angenommen"):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "Marketing"), k(s, "Mara"), T)
    assert s.plan(ORG, plan.id) == stand  # auch die Bestaetigung selbst ist nicht vermerkt
    assert s.verlauf(ORG, pid) == verlauf
    assert s.anteile(ORG, pid) == [] and s.pakete(ORG, pid) == [] and s.projekt(ORG, pid).stand == "ruht"


def test_vor_dem_start_kein_anteil_von_hand(s, pid, plan):
    """Regel R12: solange das Projekt angenommen ist, entstehen Anteile nur ueber den Plan."""
    verlauf = s.verlauf(ORG, pid)
    with gesperrt("plan_vor_beteiligen"):
        s.anteil_anlegen(ORG, pid, k(s, "Marketing"), "2027-01", "2027-01", k(s, "Kira"), T)
    assert s.anteile(ORG, pid) == [] and s.verlauf(ORG, pid) == verlauf
    with pytest.raises(NichtGefunden):  # unbekannt bleibt unbekannt, vor jeder Regel zum Stand
        s.anteil_anlegen(ORG, "unbekannt", k(s, "Marketing"), "2027-01", "2027-01", k(s, "Kira"), T)
    # Der Plan selbst legt seine Anteile an (unter dem Schloss, ohne die Sperre); danach laeuft das Projekt.
    alle_bestaetigen(s, plan.id)
    assert s.projekt(ORG, pid).stand == "laeuft" and len(s.anteile(ORG, pid)) == 2
    # Im Lauf beteiligt die Projektleitung von Hand wie in Stufe 1.
    neu = s.anteil_anlegen(ORG, pid, k(s, "Kundenservice"), "2027-05", "2027-06", k(s, "Kira"), T)
    assert neu.abteilung_id == k(s, "Kundenservice") and len(s.anteile(ORG, pid)) == 3


def test_vorhandener_anteil_laesst_nichts_halb_angelegt(s, pid, plan):
    alle_bestaetigen(s, plan.id, ("ganz", "IT"))
    # Ein Anteil aus der Zeit vor Regel R12 (von Hand, waehrend das Projekt angenommen war). Der
    # oeffentliche Weg sperrt das inzwischen; hier legt ihn der Test am Weg vorbei an.
    marketing, mara = k(s, "Marketing"), k(s, "Mara")
    von_hand(s, pid, lambda kern, b: kern._anteil_anlegen_ohne_schloss(b, pid, marketing, "2027-01", "2027-01",
                                                                       mara, T))
    stand, verlauf = s.plan(ORG, plan.id), s.verlauf(ORG, pid)
    # Nicht `Doppelt` (das hiesse: diese Stelle ist schon bestaetigt): der Plan kann so nicht mehr gelten.
    with gesperrt("anteil_vorhanden"):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "Marketing"), k(s, "Mara"), T)
    assert s.plan(ORG, plan.id) == stand and s.verlauf(ORG, pid) == verlauf
    assert len(s.anteile(ORG, pid)) == 1 and s.pakete(ORG, pid) == []
    assert s.projekt(ORG, pid).stand == "angenommen"


def test_paket_fuer_space_wird_angelegt_wie_jedes_andere(s, pid):
    p = s.plan_anlegen(ORG, pid, T)
    voll = s.plan_fuellen(ORG, p.id, zwei_anteile(s, fuer_space=True), "Begründung.", T)
    assert voll.anteile[0].pakete[1].fuer_space is True  # der Vorschlag zeigt das Kennzeichen
    alle_bestaetigen(s, p.id)
    umsetzung = next(x for x in s.pakete(ORG, pid) if x.titel == "Umsetzung")
    assert (umsetzung.stand, umsetzung.auftrag_id, umsetzung.aufwand_pt) == ("offen", None, 12)


# --- Verwerfen ------------------------------------------------------------------------------

def test_verwerfen(s, pid, plan):
    s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T)
    with pytest.raises(Ungueltig):
        s.plan_verwerfen(ORG, plan.id, "  ", k(s, "Kira"), T)
    verworfen = s.plan_verwerfen(ORG, plan.id, "  Marketing ist zu knapp.  ", k(s, "Kira"), T)
    assert (verworfen.stand, verworfen.verworfen_grund) == ("verworfen", "Marketing ist zu knapp.")
    eintrag = s.verlauf(ORG, pid)[0]
    assert (eintrag.art, eintrag.urheber_id, eintrag.neu) == ("plan_verworfen", k(s, "Kira"),
                                                               "Marketing ist zu knapp.")
    assert s.anteile(ORG, pid) == [] and s.pakete(ORG, pid) == [] and s.projekt(ORG, pid).stand == "angenommen"
    with gesperrt("verworfen"):
        s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "IT"), k(s, "Ida"), T)
    with gesperrt("verworfen"):
        s.plan_verwerfen(ORG, plan.id, "Noch einmal.", k(s, "Kira"), T)
    neu = s.plan_anlegen(ORG, pid, T)
    assert neu.stand == "entsteht" and [p.id for p in s.plaene(ORG, pid)] == [neu.id, plan.id]


def test_verwerfen_liegen_gebliebener_vorschlag(s, pid):
    """Ab PLAN_FRIST gilt ein entstehender Vorschlag als gescheitert: erst so markiert (wie in plan_anlegen),
    dann verworfen. Vorher bleibt er gesperrt wie bisher."""
    p = s.plan_anlegen(ORG, pid, T)
    verlauf = s.verlauf(ORG, pid)
    with gesperrt("entsteht"):
        s.plan_verwerfen(ORG, p.id, "Hängt.", k(s, "Kira"), T + PLAN_FRIST - timedelta(seconds=1))
    assert s.plan(ORG, p.id) == p and s.verlauf(ORG, pid) == verlauf
    with pytest.raises(Ungueltig):  # erst alles pruefen: ein leerer Grund laesst auch das Scheitern weg
        s.plan_verwerfen(ORG, p.id, "  ", k(s, "Kira"), T + PLAN_FRIST)
    assert s.plan(ORG, p.id) == p and s.verlauf(ORG, pid) == verlauf

    spaeter = T + PLAN_FRIST
    verworfen = s.plan_verwerfen(ORG, p.id, "  Hängt seit gestern.  ", k(s, "Kira"), spaeter)
    assert (verworfen.stand, verworfen.verworfen_grund) == ("verworfen", "Hängt seit gestern.")
    assert s.plan(ORG, p.id) == verworfen
    neu = s.verlauf(ORG, pid)[:len(s.verlauf(ORG, pid)) - len(verlauf)]
    assert [(e.art, e.urheber_id, e.alt, e.neu, e.zeit) for e in reversed(neu)] == [
        ("plan_gescheitert", "", "", "nicht_erreichbar", spaeter),
        ("plan_verworfen", k(s, "Kira"), "gescheitert", "Hängt seit gestern.", spaeter)]
    with pytest.raises(Veraltet):  # ein spaeter Lauf aendert nichts mehr
        s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Zu spät.", spaeter)
    assert s.plan_anlegen(ORG, pid, spaeter).stand == "entsteht"


# --- Gleichzeitig ---------------------------------------------------------------------------

def _gleichzeitig(*aufrufe):
    schranke = threading.Barrier(len(aufrufe))
    ergebnisse: list[object] = [None] * len(aufrufe)

    def lauf(i, aufruf):
        schranke.wait()
        try:
            ergebnisse[i] = aufruf()
        except Exception as fehler:  # noqa: BLE001 - hier wird das Ergebnis jedes Fadens gesammelt
            ergebnisse[i] = fehler

    faeden = [threading.Thread(target=lauf, args=(i, a)) for i, a in enumerate(aufrufe)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join()
    return ergebnisse


@pytest.mark.parametrize("runde", range(20))
def test_parallel(s, runde):
    pid = angenommen(s)
    p = s.plan_anlegen(ORG, pid, T)
    s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Begründung.", T)
    alle_bestaetigen(s, p.id, ("ganz", "IT"))
    marketing, mara, milo = k(s, "Marketing"), k(s, "Mara"), k(s, "Milo")
    # Zwei Leitungen des Marketing: beide duerfen bestaetigen (der Speicher prueft das unter dem Schloss).
    s.einordnung_aendern(ORG, milo, marketing, "leitung", k(s, "Gesa"), T)
    ergebnisse = _gleichzeitig(lambda: s.plan_anteil_bestaetigen(ORG, p.id, marketing, mara, T),
                               lambda: s.plan_anteil_bestaetigen(ORG, p.id, marketing, milo, T))
    gelungen = [e for e in ergebnisse if not isinstance(e, Exception)]
    gescheitert = [e for e in ergebnisse if isinstance(e, Exception)]
    assert len(gelungen) == 1 and gelungen[0].stand == "gilt"
    assert len(gescheitert) == 1 and isinstance(gescheitert[0], Gesperrt) and gescheitert[0].grund == "gilt"
    assert len(s.anteile(ORG, pid)) == 2 and len(s.pakete(ORG, pid)) == 3
    assert sum(e.art == "plan_gilt" for e in s.verlauf(ORG, pid)) == 1


@pytest.mark.parametrize("runde", range(20))
def test_parallel_zwei_letzte_stellen(s, runde):
    pid = angenommen(s)
    p = s.plan_anlegen(ORG, pid, T)
    s.plan_fuellen(ORG, p.id, zwei_anteile(s), "Begründung.", T)
    s.plan_anteil_bestaetigen(ORG, p.id, k(s, "IT"), k(s, "Ida"), T)
    marketing, mara, kira = k(s, "Marketing"), k(s, "Mara"), k(s, "Kira")
    ergebnisse = _gleichzeitig(lambda: s.plan_anteil_bestaetigen(ORG, p.id, marketing, mara, T),
                               lambda: s.plan_ganz_bestaetigen(ORG, p.id, kira, T))
    assert not any(isinstance(e, Exception) for e in ergebnisse)
    assert sorted(e.stand for e in ergebnisse) == ["gilt", "offen"]
    assert len(s.anteile(ORG, pid)) == 2 and len(s.pakete(ORG, pid)) == 3
    assert s.projekt(ORG, pid).stand == "laeuft"


# --- Nullzeichen: Text des Planers verliert sie still, der Grund einer Person wird abgewiesen -------------

def test_nullzeichen_vom_planer_faellt_still_weg(s, pid, zeichen):
    p = s.plan_anlegen(ORG, pid, T)
    anteile = (PlanAnteil(k(s, "IT"), "2027-01", "2027-03", (PlanPaket(f"Vor{zeichen}bereitung", 4, False),)),
               PlanAnteil(k(s, "Marketing"), "2027-02", "2027-04", (PlanPaket(f" Kam{zeichen}pagne ", 8, False),)))
    voll = s.plan_fuellen(ORG, p.id, anteile, f"Je Abteilung{zeichen} ein Anteil.", T)
    assert [x.titel for a in voll.anteile for x in a.pakete] == ["Vorbereitung", "Kampagne"]
    assert voll.begruendung == "Je Abteilung ein Anteil." and s.plan(ORG, p.id) == voll
    assert alle_bestaetigen(s, p.id).stand == "gilt"
    assert sorted(x.titel for x in s.pakete(ORG, pid)) == ["Kampagne", "Vorbereitung"]
    # Ein Titel nur aus Nullzeichen ist leer, also ungueltig; der Grund eines Scheiterns verliert sie.
    zweites = angenommen(s)
    q = s.plan_anlegen(ORG, zweites, T)
    with pytest.raises(Ungueltig):
        s.plan_fuellen(ORG, q.id, (PlanAnteil(k(s, "IT"), "2027-01", "2027-01", (PlanPaket(zeichen, 4, False),)),),
                       "Begründung.", T)
    with pytest.raises(Ungueltig):
        s.plan_fuellen(ORG, q.id, zwei_anteile(s), zeichen, T)
    assert s.plan(ORG, q.id) == q
    assert s.plan_scheitern(ORG, q.id, f"nicht{zeichen}_erreichbar", T).verworfen_grund == "nicht_erreichbar"
    assert s.verlauf(ORG, zweites)[0].neu == "nicht_erreichbar"


def test_nullzeichen_im_grund_einer_person_ist_ungueltig(s, pid, plan, zeichen):
    verlauf = s.verlauf(ORG, pid)
    with pytest.raises(Ungueltig) as fehler:
        s.plan_verwerfen(ORG, plan.id, f"Zu{zeichen} knapp.", k(s, "Kira"), T)
    assert str(fehler.value) == NULLZEICHEN
    assert s.plan(ORG, plan.id) == plan and s.verlauf(ORG, pid) == verlauf

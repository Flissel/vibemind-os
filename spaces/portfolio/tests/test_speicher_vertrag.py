"""Tests fuer Vertrag und Protokoll im Speicher: `vertrag_setzen`, `zugriff_festhalten`, `zugriffe`.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Rechte prueft der Speicher nicht,
nur Stand und Werte. Der Verweis ist ein vertrauliches Feld: Er steht nie im Verlauf, und ein
Verweis, der wie eine Kontonummer aussieht, wird abgelehnt.
"""
from __future__ import annotations

from dataclasses import fields, is_dataclass, replace
from datetime import timedelta

import pytest

from spaces.portfolio import eingang, modell
from spaces.portfolio.felder import FELDKLASSE
from spaces.portfolio.modell import VERTRAG_VERWEIS_MAX, Zugriff
from spaces.portfolio.plan import PlanAnteil, PlanPaket
from spaces.portfolio.speicher import PLAN_GRUENDE, VERTRAG_GRUENDE, Gesperrt, NichtGefunden, Ungueltig
from spaces.portfolio.tests.hilfen import (
    NUR_GEDAECHTNIS,
    ORG,
    T,
    bewertet,
    firma,
    kennung,
    milos_angaben,
    speicher_fixture,
    vorhaben,
    vorhaben_mit,
)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

FREMD = "fremd"
VERWEIS = "Abrechnung, Vertrag Nr. 2026-0042"
IBAN = "DE89 3704 0044 0532 0130 00"  # das bekannte oeffentliche Beispiel, keine echte Verbindung
VERBOTEN = ("iban", "konto", "bic", "summe", "kosten", "preis", "tagessatz")


def k(s, name):
    return kennung(s, name)


speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


def laufend(s, art="extern", leitung="Kira"):
    """Ein laufendes Projekt mit Projektleitung `leitung`, ohne Vertrag. Gibt die Kennung."""
    return s.projekt_anlegen(ORG, "Handbuch", art, "Beispielkunde", k(s, leitung), k(s, leitung), T).id


@pytest.fixture
def pid(s):
    return laufend(s)


# --- Der Verweis -----------------------------------------------------------------------------
def test_verweis_regeln(s, pid):
    kira = k(s, "Kira")
    for stand in ("angebot", "beauftragt", "unterschrieben"):  # Pflicht ausser bei `kein`
        for leer in ("", "   "):
            with pytest.raises(Ungueltig):
                s.vertrag_setzen(ORG, pid, stand, leer, kira, T)
    with pytest.raises(Ungueltig):  # bei `kein` gibt es keinen Verweis
        s.vertrag_setzen(ORG, pid, "kein", VERWEIS, kira, T)
    assert VERTRAG_VERWEIS_MAX == 300
    assert s.vertrag_setzen(ORG, pid, "angebot", "x" * 300, kira, T).vertrag_verweis == "x" * 300
    with pytest.raises(Ungueltig):
        s.vertrag_setzen(ORG, pid, "angebot", "x" * 301, kira, T)
    for konto in (IBAN, IBAN.lower(), IBAN.replace(" ", ""), f"Zahlung an {IBAN} laut Vertrag",
                  "ＤＥ８９ ３７０４ ００４４ ０５３２ ０１３０ ００"):  # auch in voller Breite
        with pytest.raises(Ungueltig):
            s.vertrag_setzen(ORG, pid, "beauftragt", konto, kira, T)
    with pytest.raises(Ungueltig):  # kein Stand aus der Liste
        s.vertrag_setzen(ORG, pid, "bezahlt", VERWEIS, kira, T)
    with pytest.raises(Ungueltig):
        s.vertrag_setzen(ORG, pid, "beauftragt", 42, kira, T)
    # Ein Satz mit Vertragsnummer geht, ohne Rand gespeichert.
    p = s.vertrag_setzen(ORG, pid, "unterschrieben", f"  {VERWEIS}  ", kira, T)
    assert (p.vertragsstand, p.vertrag_verweis) == ("unterschrieben", VERWEIS)
    assert s.projekt(ORG, pid) == p
    assert s.vertrag_setzen(ORG, pid, "kein", "", kira, T).vertrag_verweis == ""


def test_vertrag_erst_ab_angenommen(s):
    _, vid = vorhaben_mit(s, replace(milos_angaben(s), art="extern"))  # in_pruefung
    with pytest.raises(Gesperrt) as fehler:
        s.vertrag_setzen(ORG, vid, "angebot", VERWEIS, k(s, "Milo"), T)
    assert fehler.value.grund == "nicht_angenommen"
    assert s.projekt(ORG, vid).vertragsstand == "kein"
    bewertet(s, vid, 5)
    s.entscheiden(ORG, vid, "angenommen", "", k(s, "Kira"), False, k(s, "Ida"), T)
    assert s.vertrag_setzen(ORG, vid, "angebot", VERWEIS, k(s, "Kira"), T).vertragsstand == "angebot"


def test_internes_projekt_hat_keinen_vertrag(s):
    """Entwurf 8.2: Ein internes Projekt hat einen Auftraggeber im Haus und keinen Vertragsstand."""
    pid = laufend(s, art="intern")
    for stand, verweis in (("angebot", VERWEIS), ("unterschrieben", VERWEIS), ("kein", "")):
        with pytest.raises(Gesperrt) as fehler:
            s.vertrag_setzen(ORG, pid, stand, verweis, k(s, "Kira"), T)
        assert fehler.value.grund == "intern_ohne_vertrag" and fehler.value.grund in VERTRAG_GRUENDE
    with pytest.raises(Gesperrt) as fehler:  # auch ein ungueltiger Verweis: erst der Stand des Projekts
        s.vertrag_setzen(ORG, pid, "angebot", IBAN, k(s, "Kira"), T)
    assert fehler.value.grund == "intern_ohne_vertrag"
    p = s.projekt(ORG, pid)
    assert (p.vertragsstand, p.vertrag_verweis) == ("kein", "") and s.verlauf(ORG, pid) == []
    _, vid = vorhaben(s)  # ein internes Vorhaben: intern geht vor
    with pytest.raises(Gesperrt) as fehler:
        s.vertrag_setzen(ORG, vid, "angebot", VERWEIS, k(s, "Milo"), T)
    assert fehler.value.grund == "intern_ohne_vertrag"
    with pytest.raises(NichtGefunden):  # erst das Ziel
        s.vertrag_setzen(FREMD, pid, "angebot", VERWEIS, k(s, "Kira"), T)


def test_vertrag_unbekannt_oder_fremd(s, pid):
    with pytest.raises(NichtGefunden):
        s.vertrag_setzen(ORG, "unbekannt", "angebot", VERWEIS, k(s, "Kira"), T)
    with pytest.raises(NichtGefunden):
        s.vertrag_setzen(FREMD, pid, "angebot", VERWEIS, k(s, "Kira"), T)
    with pytest.raises(NichtGefunden):
        s.vertrag_setzen(ORG, pid, "angebot", VERWEIS, "unbekannt", T)
    assert s.projekt(ORG, pid).vertragsstand == "kein"


def test_verlauf_ohne_wert(s, pid):
    kira = k(s, "Kira")
    s.vertrag_setzen(ORG, pid, "angebot", VERWEIS, kira, T)
    s.vertrag_setzen(ORG, pid, "angebot", "Ablage Verträge, Ordner 7", kira, T + timedelta(minutes=1))
    s.vertrag_setzen(ORG, pid, "unterschrieben", "Ablage Verträge, Ordner 7", kira, T + timedelta(minutes=2))
    s.vertrag_setzen(ORG, pid, "unterschrieben", "Ablage Verträge, Ordner 7", kira, T + timedelta(minutes=3))
    eintraege = [(e.art, e.alt, e.neu, e.urheber_id) for e in reversed(s.verlauf(ORG, pid))]
    assert eintraege == [
        ("vertrag", "kein", "angebot (Verweis geändert)", kira),
        ("vertrag", "angebot", "angebot (Verweis geändert)", kira),
        ("vertrag", "angebot", "unterschrieben", kira),
    ]  # derselbe Stand mit demselben Verweis: kein Eintrag
    text = repr(s.verlauf(ORG, pid))
    assert "2026-0042" not in text and "Ordner" not in text


# --- Plan: ein externes Projekt laeuft nur mit unterschriebenem Vertrag -----------------------
def _extern_mit_plan(s):
    """Milos Vorhaben als externes, angenommen (Projektleitung Kira), mit offenem Plan fuer Marketing."""
    _, vid = vorhaben_mit(s, replace(milos_angaben(s), art="extern"))
    bewertet(s, vid, 5)
    s.entscheiden(ORG, vid, "angenommen", "", k(s, "Kira"), False, k(s, "Ida"), T)
    plan = s.plan_anlegen(ORG, vid, T)
    anteile = (PlanAnteil(k(s, "Marketing"), "2027-01", "2027-03", (PlanPaket("Kampagne", 8, False),)),)
    s.plan_fuellen(ORG, plan.id, anteile, "Ein Anteil.", T)
    s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T)
    return vid, plan.id


@NUR_GEDAECHTNIS  # Plan: PgSpeicher ab Task 11b
def test_extern_nur_unterschrieben_laeuft(s):
    vid, plan_id = _extern_mit_plan(s)
    assert "vertrag_fehlt" in PLAN_GRUENDE
    for stand, verweis in (("kein", ""), ("angebot", VERWEIS), ("beauftragt", VERWEIS)):
        if stand != "kein":
            s.vertrag_setzen(ORG, vid, stand, verweis, k(s, "Kira"), T)
        verlauf_vorher = s.verlauf(ORG, vid)
        with pytest.raises(Gesperrt) as fehler:
            s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T)
        assert fehler.value.grund == "vertrag_fehlt"
        # Nichts hat sich geaendert, auch die Bestaetigung selbst nicht.
        assert s.projekt(ORG, vid).stand == "angenommen" and s.anteile(ORG, vid) == []
        plan = s.plan(ORG, plan_id)
        assert plan.stand == "offen" and plan.anteile[0].bestaetigt_von_id is None
        assert s.verlauf(ORG, vid) == verlauf_vorher
    s.vertrag_setzen(ORG, vid, "unterschrieben", VERWEIS, k(s, "Kira"), T)
    assert s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T).stand == "gilt"
    assert s.projekt(ORG, vid).stand == "laeuft"


@NUR_GEDAECHTNIS  # Plan: PgSpeicher ab Task 11b
def test_intern_laeuft_ohne_vertrag(s):
    _, vid = vorhaben(s)  # intern
    bewertet(s, vid, 5)
    s.entscheiden(ORG, vid, "angenommen", "", k(s, "Kira"), False, k(s, "Ida"), T)
    plan = s.plan_anlegen(ORG, vid, T)
    anteile = (PlanAnteil(k(s, "Marketing"), "2027-01", "2027-03", (PlanPaket("Kampagne", 8, False),)),)
    s.plan_fuellen(ORG, plan.id, anteile, "Ein Anteil.", T)
    s.plan_ganz_bestaetigen(ORG, plan.id, k(s, "Kira"), T)
    assert s.plan_anteil_bestaetigen(ORG, plan.id, k(s, "Marketing"), k(s, "Mara"), T).stand == "gilt"


# --- Protokoll der Zugriffe ------------------------------------------------------------------
def test_zugriffe_nur_angehaengt_neueste_zuerst(s, pid):
    ida, kira = k(s, "Ida"), k(s, "Kira")
    assert s.zugriffe(ORG) == []
    s.zugriff_festhalten(ORG, ida, pid, "vertrag_verweis", f"/v1/projekte/{pid}", T)
    s.zugriff_festhalten(ORG, kira, pid, "vertrag_verweis", f"/v1/projekte/{pid}/vertrag", T + timedelta(minutes=1))
    liste = s.zugriffe(ORG)
    assert [(z.mitglied_id, z.projekt_id, z.feld, z.weg, z.zeit) for z in liste] == [
        (kira, pid, "vertrag_verweis", f"/v1/projekte/{pid}/vertrag", T + timedelta(minutes=1)),
        (ida, pid, "vertrag_verweis", f"/v1/projekte/{pid}", T),
    ]
    assert all(isinstance(z, Zugriff) and z.id for z in liste) and liste[0].id != liste[1].id
    assert s.zugriffe(FREMD) == []


def test_zugriffe_hoechstens(s, pid):
    for i in range(5):
        s.zugriff_festhalten(ORG, k(s, "Ida"), pid, "vertrag_verweis", "/v1/rangfolge", T + timedelta(minutes=i))
    assert [z.zeit for z in s.zugriffe(ORG, hoechstens=2)] == [T + timedelta(minutes=4), T + timedelta(minutes=3)]
    assert len(s.zugriffe(ORG)) == 5
    for falsch in (0, -1, True, "2"):
        with pytest.raises(Ungueltig):
            s.zugriffe(ORG, hoechstens=falsch)


def test_zugriff_unbekannt_oder_fremd(s, pid):
    with pytest.raises(NichtGefunden):
        s.zugriff_festhalten(ORG, "unbekannt", pid, "vertrag_verweis", "/v1/x", T)
    with pytest.raises(NichtGefunden):
        s.zugriff_festhalten(ORG, k(s, "Ida"), "unbekannt", "vertrag_verweis", "/v1/x", T)
    with pytest.raises(NichtGefunden):
        s.zugriff_festhalten(FREMD, k(s, "Ida"), pid, "vertrag_verweis", "/v1/x", T)
    for feld, weg in (("", "/v1/x"), ("vertrag_verweis", ""), (None, "/v1/x")):
        with pytest.raises(Ungueltig):
            s.zugriff_festhalten(ORG, k(s, "Ida"), pid, feld, weg, T)
    assert s.zugriffe(ORG) == []


# --- Kein Feld fuer Kontodaten (Abnahme 3, Punkt 3, Teil A) -----------------------------------
def test_kein_kontofeld():
    namen = [f.name for modul in (modell, eingang) for x in vars(modul).values()
             if isinstance(x, type) and is_dataclass(x) and x.__module__ == modul.__name__ for f in fields(x)]
    namen += [schluessel for tabelle in FELDKLASSE.values() for schluessel in tabelle]
    assert "vertrag_verweis" in namen and "projektleitung_id" in namen  # der Test laeuft nicht leer
    assert [n for n in namen if any(wort in n.lower() for wort in VERBOTEN)] == []


def test_verweis_ist_vertraulich_vertragsstand_intern():
    assert FELDKLASSE["projekt"]["vertrag_verweis"] == "vertraulich"
    assert FELDKLASSE["projekt"]["vertragsstand"] == "intern"
    assert [(art, f) for art, t in FELDKLASSE.items() for f, kl in t.items() if kl == "vertraulich"] == [
        ("projekt", "vertrag_verweis")]

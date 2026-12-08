"""Tests fuer die Rechte, die der Speicher unter seinem Schloss noch einmal prueft.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Der Dienst prueft jedes Recht vorher (rechte.py).
Zwischen dieser Pruefung und dem Speicher kann sich aendern, wer die Projektleitung ist oder wer zur
Geschaeftsfuehrung gehoert. Was nur die Projektleitung oder nur die Geschaeftsfuehrung darf, sperrt der Speicher
darum unter demselben Schloss wie das Schreiben (`Gesperrt` mit einem Grund aus `RECHT_GRUENDE`); der Dienst
antwortet dann 403 wie bei einem fehlenden Recht. Beide Speicher, der im Gedaechtnis und der in Postgres.
"""
from __future__ import annotations

import warnings
from contextlib import contextmanager

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio import rechte
from spaces.portfolio.dienst import NICHT_ERLAUBT, Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.plan import BeispielPlaner, PlanAnteil, PlanPaket
from spaces.portfolio.speicher import RECHT_GRUENDE, Gesperrt
from spaces.portfolio.tests.hilfen import ORG, T, bewertet, firma, kennung, speicher_fixture, vorhaben
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

KOPF = "X-Person"
GRUND = "Kira wechselt in ein anderes Projekt."

speicher = speicher_fixture()


@pytest.fixture
def s(speicher):
    return firma(speicher)


def k(s, name):
    return kennung(s, name)


@contextmanager
def gesperrt(grund):
    with pytest.raises(Gesperrt) as fehler:
        yield
    assert fehler.value.grund == grund and grund in RECHT_GRUENDE


def angenommen_mit_plan(s, zweite="Marketing"):
    """Milos Vorhaben, von Ida angenommen, Projektleitung Kira, mit offenem Plan fuer IT und die Abteilung `zweite`.
    Gibt (Projekt-Kennung, Plan-Kennung)."""
    _, pid = vorhaben(s)
    bewertet(s, pid, 5)
    s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Ida"), T)
    plan = s.plan_anlegen(ORG, pid, T)
    anteile = (PlanAnteil(k(s, "IT"), "2027-01", "2027-03", (PlanPaket("Vorbereitung", 4, False),)),
               PlanAnteil(k(s, zweite), "2027-02", "2027-04", (PlanPaket("Kampagne", 8, False),)))
    s.plan_fuellen(ORG, plan.id, anteile, "Je Abteilung ein Anteil.", T)
    return pid, plan.id


def laufend(s, leitung="Kira"):
    """Ein laufendes externes Projekt ohne Anteil, Projektleitung `leitung`. Gibt die Kennung."""
    return s.projekt_anlegen(ORG, "Handbuch", "extern", "Beispielkunde", k(s, leitung), k(s, leitung), T,
                             stand="laeuft").id


def stand_des_projekts(s, pid):
    return (s.projekt(ORG, pid), s.verlauf(ORG, pid), s.anteile(ORG, pid), s.pakete(ORG, pid), s.plaene(ORG, pid))


def stand_der_organisation(s):
    return (s.abteilungen(ORG), s.mitglieder(ORG), s.ziele(ORG), s.anwaerter(ORG), s.org_verlauf(ORG))


def stand_im_eingang(s, pid):
    return (*stand_des_projekts(s, pid), s.entscheidungen(ORG, pid), s.bewertungen(ORG, pid),
            s.pruefauftrag(ORG, pid))


def eingereicht(s, punkte):
    """Milos Vorhaben, bewertet mit `punkte` (5: ueber der Schwelle, 1: darunter). Gibt die Projekt-Kennung."""
    _, pid = vorhaben(s)
    bewertet(s, pid, punkte)
    return pid


def gf_wechselt_zu_ida(s):
    """Gesa macht Ida zur Geschaeftsfuehrung, Ida stuft Gesa zur Leitung der IT herab."""
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "geschaeftsfuehrung", k(s, "Gesa"), T)
    s.einordnung_aendern(ORG, k(s, "Gesa"), k(s, "IT"), "leitung", k(s, "Ida"), T)


# --- Plan und Anteile: nur wer jetzt die Projektleitung ist ----------------------------------------
def test_alte_projektleitung_bestaetigt_nach_dem_wechsel_nicht(s):
    """Der Ablauf aus der Pruefung: Die alte Projektleitung hat das Recht beim Dienst noch, dann benennt die
    Geschaeftsfuehrung eine neue, dann kommt die Bestaetigung der alten am Speicher an. Sie wirkt nicht: Der Plan gilt
    erst, wenn die neue Projektleitung bestaetigt hat."""
    pid, plan_id = angenommen_mit_plan(s)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T)
    s.projektleitung_benennen(ORG, pid, k(s, "Kemal"), GRUND, k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_projektleitung"):
        s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kira"), T)
    assert stand_des_projekts(s, pid) == vorher
    assert s.plan(ORG, plan_id).stand == "offen" and s.projekt(ORG, pid).stand == "angenommen"
    # Die neue Projektleitung bestaetigt, dann gilt der Plan.
    assert s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kemal"), T).stand == "gilt"
    assert s.projekt(ORG, pid).stand == "laeuft"


def test_aufgehobene_bestaetigung_kommt_von_der_alten_nicht_wieder(s):
    """Hatte die alte Projektleitung schon bestaetigt, hebt der Wechsel das auf; ein zweiter Versuch von ihr wirkt
    nicht."""
    pid, plan_id = angenommen_mit_plan(s)
    s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kira"), T)
    s.projektleitung_benennen(ORG, pid, k(s, "Kemal"), GRUND, k(s, "Gesa"), T)
    assert s.plan(ORG, plan_id).ganz_bestaetigt_von_id is None
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T)
    vorher = stand_des_projekts(s, pid)
    for wer in ("Kira", "Gesa", "Ida"):  # die alte, die Geschaeftsfuehrung, eine Leitung: nur die Projektleitung
        with gesperrt("nicht_projektleitung"):
            s.plan_ganz_bestaetigen(ORG, plan_id, k(s, wer), T)
    assert stand_des_projekts(s, pid) == vorher and s.plan(ORG, plan_id).stand == "offen"


def test_verwerfen_nur_projektleitung_oder_geschaeftsfuehrung(s):
    pid, plan_id = angenommen_mit_plan(s)
    s.projektleitung_benennen(ORG, pid, k(s, "Kemal"), GRUND, k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    for wer in ("Kira", "Ida", "Milo"):  # die alte Projektleitung, eine Leitung, wer eingereicht hat
        with gesperrt("nicht_projektleitung"):
            s.plan_verwerfen(ORG, plan_id, "Zu knapp.", k(s, wer), T)
    assert stand_des_projekts(s, pid) == vorher
    assert s.plan_verwerfen(ORG, plan_id, "Zu knapp.", k(s, "Kemal"), T).stand == "verworfen"
    # Die Geschaeftsfuehrung verwirft auch ohne Projektleitung zu sein.
    zweites, zweiter_plan = angenommen_mit_plan(s)
    assert s.plan_verwerfen(ORG, zweiter_plan, "Zu knapp.", k(s, "Gesa"), T).stand == "verworfen"


def test_verwerfen_als_herabgestufte_geschaeftsfuehrung_gesperrt(s):
    pid, plan_id = angenommen_mit_plan(s)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "geschaeftsfuehrung", k(s, "Gesa"), T)
    s.einordnung_aendern(ORG, k(s, "Gesa"), k(s, "IT"), "leitung", k(s, "Ida"), T)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_projektleitung"):
        s.plan_verwerfen(ORG, plan_id, "Zu knapp.", k(s, "Gesa"), T)
    assert stand_des_projekts(s, pid) == vorher


def test_anteil_von_hand_nur_die_projektleitung(s):
    pid = laufend(s)
    s.projektleitung_benennen(ORG, pid, k(s, "Kemal"), GRUND, k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    for wer in ("Kira", "Gesa", "Ida"):  # die alte, die Geschaeftsfuehrung, eine Leitung
        with gesperrt("nicht_projektleitung"):
            s.anteil_anlegen(ORG, pid, k(s, "IT"), "2027-01", "2027-03", k(s, wer), T)
    assert stand_des_projekts(s, pid) == vorher
    assert s.anteil_anlegen(ORG, pid, k(s, "IT"), "2027-01", "2027-03", k(s, "Kemal"), T).abteilung_id == k(s, "IT")


# --- Den Anteil am Plan: die Leitung der Abteilung, hat sie keine, die Geschaeftsfuehrung -----------
def test_herabgestufte_leitung_bestaetigt_den_letzten_anteil_nicht(s):
    """Ida hat das Recht beim Dienst noch, dann stuft die Geschaeftsfuehrung sie herab, dann kommt ihre Bestaetigung
    am Speicher an. Es waere die letzte: Anteile und Pakete entstuenden, der Plan gaelte, das Projekt liefe. Sie wirkt
    nicht. Danach hat die IT keine Leitung mehr, also bestaetigt die Geschaeftsfuehrung, und der Plan gilt."""
    pid, plan_id = angenommen_mit_plan(s)
    s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kira"), T)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "mitarbeit", k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_leitung_der_abteilung"):
        s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    assert stand_des_projekts(s, pid) == vorher
    assert s.anteile(ORG, pid) == [] and s.pakete(ORG, pid) == []
    plan = s.plan(ORG, plan_id)
    assert plan.stand == "offen" and s.projekt(ORG, pid).stand == "angenommen"
    assert next(a for a in plan.anteile if a.abteilung_id == k(s, "IT")).bestaetigt_von_id is None
    # Gegenprobe: wer das Recht jetzt hat, bestaetigt.
    assert s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Gesa"), T).stand == "gilt"
    assert s.projekt(ORG, pid).stand == "laeuft" and len(s.anteile(ORG, pid)) == 2


def test_versetzte_leitung_bestaetigt_ihre_alte_abteilung_nicht(s):
    """Ida wird Leitung im Kundenservice, bevor ihre Bestaetigung fuer die IT ankommt: Sie wirkt nicht."""
    pid, plan_id = angenommen_mit_plan(s)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "Kundenservice"), "leitung", k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_leitung_der_abteilung"):
        s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    assert stand_des_projekts(s, pid) == vorher


def test_anteil_nur_die_leitung_der_abteilung(s):
    """Die IT hat eine Leitung (Ida): weder die Geschaeftsfuehrung noch die Mitarbeit noch eine fremde Leitung
    bestaetigt ihren Anteil. Ida selbst darf es."""
    pid, plan_id = angenommen_mit_plan(s)
    vorher = stand_des_projekts(s, pid)
    for wer in ("Gesa", "Ilja", "Kira", "Mara"):  # Geschaeftsfuehrung, Mitarbeit, Projektleitung, fremde Leitung
        with gesperrt("nicht_leitung_der_abteilung"):
            s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, wer), T)
    assert stand_des_projekts(s, pid) == vorher
    plan = s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    assert next(a for a in plan.anteile if a.abteilung_id == k(s, "IT")).bestaetigt_von_id == k(s, "Ida")


def test_geschaeftsfuehrung_bestaetigt_nicht_mehr_wenn_die_abteilung_inzwischen_eine_leitung_hat(s):
    """Der Spiegelfall: Der Einkauf hat keine Leitung, also darf die Geschaeftsfuehrung beim Dienst bestaetigen.
    Bevor ihre Bestaetigung ankommt, wird Ilja Leitung des Einkaufs: Sie wirkt nicht, Ilja bestaetigt."""
    s.abteilung_einspielen(ORG, "Einkauf")
    pid, plan_id = angenommen_mit_plan(s, zweite="Einkauf")
    s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kira"), T)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "IT"), k(s, "Ida"), T)
    s.einordnung_aendern(ORG, k(s, "Ilja"), k(s, "Einkauf"), "leitung", k(s, "Gesa"), T)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_leitung_der_abteilung"):
        s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Einkauf"), k(s, "Gesa"), T)
    assert stand_des_projekts(s, pid) == vorher
    assert s.anteile(ORG, pid) == [] and s.plan(ORG, plan_id).stand == "offen"
    assert s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Einkauf"), k(s, "Ilja"), T).stand == "gilt"


def test_herabgestufte_geschaeftsfuehrung_bestaetigt_eine_abteilung_ohne_leitung_nicht(s):
    s.abteilung_einspielen(ORG, "Einkauf")
    pid, plan_id = angenommen_mit_plan(s, zweite="Einkauf")
    gf_wechselt_zu_ida(s)
    vorher = stand_des_projekts(s, pid)
    with gesperrt("nicht_leitung_der_abteilung"):
        s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Einkauf"), k(s, "Gesa"), T)
    assert stand_des_projekts(s, pid) == vorher
    plan = s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Einkauf"), k(s, "Ida"), T)
    assert next(a for a in plan.anteile if a.abteilung_id == k(s, "Einkauf")).bestaetigt_von_id == k(s, "Ida")


# --- Entscheiden und Ueberstimmen im Eingang ------------------------------------------------------
def test_herabgestufte_leitung_entscheidet_nicht(s):
    """Ida ist beim Dienst noch Leitung, am Speicher nur noch Mitarbeit: keine Entscheidung wirkt, auch keine Annahme
    mit Projektleitung (sie wuerde die Planung ausloesen). Mara, Leitung, entscheidet danach."""
    pid = eingereicht(s, 5)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "mitarbeit", k(s, "Gesa"), T)
    vorher = stand_im_eingang(s, pid)
    for art, leitung in (("angenommen", k(s, "Kira")), ("abgelehnt", None), ("zurueckgestellt", None)):
        with gesperrt("nicht_entscheidungsberechtigt"):
            s.entscheiden(ORG, pid, art, "Passt gerade.", leitung, False, k(s, "Ida"), T)
    assert stand_im_eingang(s, pid) == vorher
    assert s.entscheidungen(ORG, pid) == [] and s.projekt(ORG, pid).stand == "in_pruefung"
    assert s.projekt(ORG, pid).projektleitung_id is None
    s.entscheiden(ORG, pid, "angenommen", "", k(s, "Kira"), False, k(s, "Mara"), T)
    assert s.projekt(ORG, pid).stand == "angenommen" and s.projekt(ORG, pid).projektleitung_id == k(s, "Kira")


def test_wer_eingereicht_hat_oder_mitarbeitet_entscheidet_nicht(s):
    pid = eingereicht(s, 5)
    vorher = stand_im_eingang(s, pid)
    for wer in ("Milo", "Ilja", "Kemal"):  # eingereicht, Mitarbeit, Mitarbeit
        with gesperrt("nicht_entscheidungsberechtigt"):
            s.entscheiden(ORG, pid, "abgelehnt", "Passt nicht.", None, False, k(s, wer), T)
    assert stand_im_eingang(s, pid) == vorher


def test_herabgestufte_geschaeftsfuehrung_ueberstimmt_nicht(s):
    """Unter der Schwelle: Gesa ist beim Dienst noch Geschaeftsfuehrung, am Speicher nur noch Leitung. Ihr
    Ueberstimmen wirkt nicht; als Leitung entscheidet sie ohne Ueberstimmen weiter. Ida, jetzt Geschaeftsfuehrung,
    ueberstimmt."""
    pid = eingereicht(s, 1)
    gf_wechselt_zu_ida(s)
    vorher = stand_im_eingang(s, pid)
    with gesperrt("nicht_geschaeftsfuehrung"):
        s.entscheiden(ORG, pid, "angenommen", "Strategisch wichtig.", k(s, "Kira"), True, k(s, "Gesa"), T)
    assert stand_im_eingang(s, pid) == vorher and s.projekt(ORG, pid).stand == "in_pruefung"
    entscheidung = s.entscheiden(ORG, pid, "angenommen", "Strategisch wichtig.", k(s, "Kira"), True, k(s, "Ida"), T)
    assert entscheidung.ueberstimmt and s.projekt(ORG, pid).projektleitung_id == k(s, "Kira")


def test_ueberstimmen_verlangt_die_geschaeftsfuehrung_auch_ohne_noetiges_ueberstimmen(s):
    """Wie die Route: Wer `ueberstimmen` mitschickt, braucht das Recht dazu, auch wenn die Bewertung die Annahme
    deckt oder gar nicht angenommen wird."""
    pid = eingereicht(s, 5)
    vorher = stand_im_eingang(s, pid)
    for art, leitung in (("angenommen", k(s, "Kira")), ("abgelehnt", None)):
        with gesperrt("nicht_geschaeftsfuehrung"):
            s.entscheiden(ORG, pid, art, "Passt.", leitung, True, k(s, "Ida"), T)
    assert stand_im_eingang(s, pid) == vorher
    assert s.entscheiden(ORG, pid, "abgelehnt", "Passt nicht.", None, False, k(s, "Ida"), T).art == "abgelehnt"


# --- Die Organisation: nur wer jetzt zur Geschaeftsfuehrung gehoert --------------------------------
def _gf_aufrufe(s):
    """Je Methode, die nur die Geschaeftsfuehrung ruft, ein Aufruf als `wer`. Ziele des Aufrufs sind gueltig, so dass
    nur das Recht fehlt."""
    pid = laufend(s)
    ziel = s.ziel_einspielen(ORG, "Mehr Kunden im Portal")
    ole = s.anwaerter_einspielen(ORG, "member:ole", "Ole", T)
    pia = s.anwaerter_einspielen(ORG, "member:pia", "Pia", T)
    it, ks = k(s, "IT"), k(s, "Kundenservice")
    return {
        "projektleitung_benennen": lambda wer: s.projektleitung_benennen(ORG, pid, k(s, "Kemal"), GRUND, wer, T),
        "abteilung_anlegen": lambda wer: s.abteilung_anlegen(ORG, "Einkauf", wer, T),
        "abteilung_umbenennen": lambda wer: s.abteilung_umbenennen(ORG, ks, "Kundendienst", wer, T),
        "ziel_anlegen": lambda wer: s.ziel_anlegen(ORG, "Weniger Rücksendungen", wer, T),
        "ziel_beenden": lambda wer: s.ziel_beenden(ORG, ziel.id, "Erreicht.", wer, T),
        "einordnen": lambda wer: s.einordnen(ORG, ole.id, it, "mitarbeit", wer, T),
        "anwaerter_ablehnen": lambda wer: s.anwaerter_ablehnen(ORG, pia.id, "Unbekannt.", wer, T),
        "einordnung_aendern": lambda wer: s.einordnung_aendern(ORG, k(s, "Milo"), it, "mitarbeit", wer, T),
    }, pid


def test_organisation_nur_die_geschaeftsfuehrung(s):
    aufrufe, pid = _gf_aufrufe(s)
    vorher = (stand_der_organisation(s), stand_des_projekts(s, pid))
    for name, aufruf in aufrufe.items():
        for wer in ("Ida", "Kira", "Milo"):  # Leitung, auch die Projektleitung, Mitarbeit
            with gesperrt("nicht_geschaeftsfuehrung"):
                aufruf(k(s, wer))
    assert (stand_der_organisation(s), stand_des_projekts(s, pid)) == vorher
    for name, aufruf in aufrufe.items():  # die Geschaeftsfuehrung darf alles davon
        aufruf(k(s, "Gesa"))


def test_herabgestufte_geschaeftsfuehrung_ist_gesperrt(s):
    """Zwischen der Pruefung im Dienst und dem Speicher wird Gesa herabgestuft: Was sie dann noch schickt, wirkt
    nicht."""
    aufrufe, pid = _gf_aufrufe(s)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "geschaeftsfuehrung", k(s, "Gesa"), T)
    s.einordnung_aendern(ORG, k(s, "Gesa"), k(s, "IT"), "leitung", k(s, "Ida"), T)
    vorher = (stand_der_organisation(s), stand_des_projekts(s, pid))
    for name, aufruf in aufrufe.items():
        with gesperrt("nicht_geschaeftsfuehrung"):
            aufruf(k(s, "Gesa"))
    assert (stand_der_organisation(s), stand_des_projekts(s, pid)) == vorher


def test_erste_geschaeftsfuehrung_bleibt_ohne_pruefung():
    """Die erste Geschaeftsführung legt der Befehl auf der Kommandozeile an, solange es kein Mitglied gibt."""
    from spaces.portfolio.speicher import SpeicherImGedaechtnis
    neu = SpeicherImGedaechtnis().erste_geschaeftsfuehrung("neu", "member:gf", "Gesa", "IT", T)
    assert neu.stufe == "geschaeftsfuehrung"


# --- Dienst: das Recht galt beim Pruefen, unter dem Schloss nicht mehr: 403 --------------------------
def _wer(s):
    def wer(request):
        mitglied = next((m for m in s.mitglieder(ORG) if m.name == request.headers.get(KOPF)), None)
        if mitglied is None:
            raise NichtAngemeldet()
        return Angemeldet(ORG, mitglied, f"member:{mitglied.id}")
    return wer


@pytest.fixture
def c(s):
    app = app_bauen(s, _wer(s), uhr=lambda: T, planer=BeispielPlaner())
    return lambda name: TestClient(app, headers={KOPF: name})


def test_dienst_403_wenn_die_projektleitung_inzwischen_wechselte(c, s, monkeypatch):
    pid, plan_id = angenommen_mit_plan(s)
    laeuft = laufend(s)
    for p in (pid, laeuft):
        s.projektleitung_benennen(ORG, p, k(s, "Kemal"), GRUND, k(s, "Gesa"), T)
    # Als haette der Dienst noch vor dem Wechsel geprueft:
    for name in ("darf_plan_bestaetigen_ganz", "darf_plan_verwerfen", "darf_fuehren"):
        monkeypatch.setattr(rechte, name, lambda *_: True)
    vorher = (stand_des_projekts(s, pid), stand_des_projekts(s, laeuft))
    for antwort in (c("Kira").post(f"/v1/plaene/{plan_id}/ganz", json={}),
                    c("Kira").post(f"/v1/plaene/{plan_id}/verwerfen", json={"grund": "Zu knapp."}),
                    c("Kira").post(f"/v1/projekte/{laeuft}/anteile",
                                   json={"abteilung_id": k(s, "IT"), "start_monat": "2027-01",
                                         "end_monat": "2027-03"})):
        assert (antwort.status_code, antwort.json()) == (403, {"fehler": NICHT_ERLAUBT}), antwort.text
    assert (stand_des_projekts(s, pid), stand_des_projekts(s, laeuft)) == vorher


def test_dienst_403_wenn_die_geschaeftsfuehrung_inzwischen_herabgestuft_ist(c, s, monkeypatch):
    aufrufe, pid = _gf_aufrufe(s)
    ole = next(a for a in s.anwaerter(ORG) if a.name == "Ole")
    pia = next(a for a in s.anwaerter(ORG) if a.name == "Pia")
    ziel = s.ziele(ORG)[0]
    # Als haette der Dienst geprueft, bevor Ida (Leitung) ihr Recht verlor; sie hatte es nie, das Ergebnis ist dasselbe.
    for name in ("darf_organisation_pflegen", "darf_einordnen", "darf_projektleitung_benennen"):
        monkeypatch.setattr(rechte, name, lambda *_: True)
    vorher = (stand_der_organisation(s), stand_des_projekts(s, pid))
    ida = c("Ida")
    it, ks = k(s, "IT"), k(s, "Kundenservice")
    for antwort in (ida.post(f"/v1/projekte/{pid}/projektleitung", json={"mitglied_id": k(s, "Kemal"),
                                                                        "begruendung": GRUND}),
                    ida.post("/v1/abteilungen", json={"name": "Einkauf"}),
                    ida.post(f"/v1/abteilungen/{ks}/name", json={"name": "Kundendienst"}),
                    ida.post("/v1/ziele", json={"text": "Weniger Rücksendungen"}),
                    ida.post(f"/v1/ziele/{ziel.id}/beenden", json={"grund": "Erreicht."}),
                    ida.post(f"/v1/anwaerter/{ole.id}/einordnen", json={"abteilung_id": it, "stufe": "mitarbeit"}),
                    ida.post(f"/v1/anwaerter/{pia.id}/ablehnen", json={"grund": "Unbekannt."}),
                    ida.post(f"/v1/mitglieder/{k(s, 'Milo')}/einordnung",
                             json={"abteilung_id": it, "stufe": "mitarbeit"})):
        assert (antwort.status_code, antwort.json()) == (403, {"fehler": NICHT_ERLAUBT}), antwort.text
    assert (stand_der_organisation(s), stand_des_projekts(s, pid)) == vorher


def test_dienst_403_wenn_die_leitung_der_abteilung_inzwischen_herabgestuft_ist(c, s, monkeypatch):
    pid, plan_id = angenommen_mit_plan(s)
    s.plan_ganz_bestaetigen(ORG, plan_id, k(s, "Kira"), T)
    s.plan_anteil_bestaetigen(ORG, plan_id, k(s, "Marketing"), k(s, "Mara"), T)
    s.einordnung_aendern(ORG, k(s, "Ida"), k(s, "IT"), "mitarbeit", k(s, "Gesa"), T)
    # Als haette der Dienst noch vor dem Herabstufen geprueft:
    monkeypatch.setattr(rechte, "darf_plan_bestaetigen_anteil", lambda *_: True)
    vorher = stand_des_projekts(s, pid)
    antwort = c("Ida").post(f"/v1/plaene/{plan_id}/anteil", json={"abteilung_id": k(s, "IT")})
    assert (antwort.status_code, antwort.json()) == (403, {"fehler": NICHT_ERLAUBT}), antwort.text
    assert stand_des_projekts(s, pid) == vorher and s.anteile(ORG, pid) == []


def test_dienst_403_wenn_wer_entscheidet_inzwischen_herabgestuft_ist(c, s, monkeypatch):
    pid = eingereicht(s, 1)
    gf_wechselt_zu_ida(s)
    s.einordnung_aendern(ORG, k(s, "Mara"), k(s, "Marketing"), "mitarbeit", k(s, "Ida"), T)
    # Als haette der Dienst geprueft, bevor Gesa und Mara ihr Recht verloren:
    for name in ("darf_vorhaben_sehen", "darf_entscheiden", "darf_ueberstimmen"):
        monkeypatch.setattr(rechte, name, lambda *_: True)
    vorher = stand_im_eingang(s, pid)
    for wer, rumpf in (("Gesa", {"art": "angenommen", "begruendung": "Strategisch wichtig.",
                                 "projektleitung_id": k(s, "Kira"), "ueberstimmen": True}),
                       ("Mara", {"art": "abgelehnt", "begruendung": "Passt nicht."})):
        antwort = c(wer).post(f"/v1/vorhaben/{pid}/entscheidung", json=rumpf)
        assert (antwort.status_code, antwort.json()) == (403, {"fehler": NICHT_ERLAUBT}), antwort.text
    assert stand_im_eingang(s, pid) == vorher and s.projekt(ORG, pid).stand == "in_pruefung"

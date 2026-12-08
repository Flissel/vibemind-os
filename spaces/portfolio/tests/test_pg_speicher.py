"""Was nur der Speicher in Postgres zeigen kann: Gleichzeitigkeit, Transaktionen, Kennungen.

Muster: spaces/abrechnung/tests/test_pg_speicher.py. Alles Uebrige pruefen die gemeinsamen Tests, die gegen
beide Speicher laufen: test_speicher*.py, test_lauf.py und die Dienst-Tests zu Eingang, Einordnen, Verwaltung,
Pflege, Vertrag, Rangfolge, Gespraech und Plan (test_dienst_*.py). Jeder Test bekommt eine frische Datenbank aus
`pg.datenbank` und verbindet sich als Dienst-Rolle; ohne PORTFOLIO_TEST_DSN werden die Tests mit Grund
uebersprungen. Faeden starten gemeinsam an einer Schranke, jeder hat eine Frist, und jeder Pool wird in
jedem Fall geschlossen.
"""
from __future__ import annotations

import itertools
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from spaces.portfolio import beispiel, pg_speicher
from spaces.portfolio import speicher as speicher_modul
from spaces.portfolio.gespraech import Entwurf
from spaces.portfolio.lauf import GRENZE, LaufErschoepft
from spaces.portfolio.pg_speicher import PgSpeicher
from spaces.portfolio.plan import PlanAnteil, PlanPaket
from spaces.portfolio.speicher import Doppelt, Gesperrt, NichtGefunden, SpeicherImGedaechtnis, Veraltet
from spaces.portfolio.tests import pg
from spaces.portfolio.tests.hilfen import ORG, T, alles, bewertet, firma, kennung, milos_angaben, pool_fuer, vorhaben
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

FRIST = 30              # Sekunden, die ein Faden hoechstens braucht
WIEDERHOLUNGEN = 20
GRUND = "Neu aufgestellt."


@pytest.fixture()
def s(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[PgSpeicher]:  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        yield PgSpeicher(pool)


def versuch(aufgabe: Callable[[], Any]) -> Any:
    """Das Ergebnis oder die Ausnahme."""
    try:
        return aufgabe()
    except Exception as fehler:      # noqa: BLE001  (die Ausnahme ist hier das Ergebnis)
        return fehler


def zugleich(*aufgaben: Callable[[], Any]) -> list[Any]:
    """Startet alle Aufgaben zugleich in eigenen Faeden; je Aufgabe das Ergebnis oder die Ausnahme."""
    schranke = threading.Barrier(len(aufgaben), timeout=FRIST)
    ergebnisse: list[Any] = [None] * len(aufgaben)

    def nach_der_schranke(aufgabe: Callable[[], Any]) -> Any:
        schranke.wait()
        return aufgabe()

    def lauf(i: int, aufgabe: Callable[[], Any]) -> None:
        # Auch eine gebrochene Schranke wird zum Ergebnis, statt den Faden still zu beenden.
        ergebnisse[i] = versuch(lambda: nach_der_schranke(aufgabe))

    faeden = [threading.Thread(target=lauf, args=(i, a), daemon=True) for i, a in enumerate(aufgaben)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(FRIST)
    if any(faden.is_alive() for faden in faeden):
        pytest.fail(f"Ein Faden ist nach {FRIST} Sekunden nicht fertig.")
    if any(isinstance(e, threading.BrokenBarrierError) for e in ergebnisse):
        pytest.fail("Die Schranke ist gebrochen: Die Aufgaben liefen nicht zugleich los.")
    return ergebnisse


def geschaeftsfuehrungen(s: PgSpeicher, org: str) -> list[str]:
    return [m.id for m in s.mitglieder(org) if m.stufe == "geschaeftsfuehrung"]


# --- Gleichzeitig: was im Gedaechtnis das Schloss haelt, haelt hier die Sperre der Organisation ------

def test_letzte_geschaeftsfuehrung_herabstufen_gegen_einordnen_einer_zweiten(s: PgSpeicher):
    """Die einzige Geschaeftsfuehrung stuft sich herab, waehrend eine zweite eingeordnet wird: Entweder
    kommt das Einordnen zuerst (dann gelingt das Herabstufen) oder danach (dann ist sie noch die letzte).
    Nie bleibt die Organisation ohne Geschaeftsfuehrung."""
    for runde in range(WIEDERHOLUNGEN):
        org = f"runde-{runde}"
        greta = s.erste_geschaeftsfuehrung(org, f"member:greta-{runde}", "Greta", "Betrieb", T)
        ole = s.anwaerter_melden(org, f"member:ole-{runde}", "Ole", T)
        herabstufen, einordnen = zugleich(
            lambda org=org, greta=greta: s.einordnung_aendern(org, greta.id, greta.abteilung_id, "leitung",
                                                              greta.id, T),
            lambda org=org, greta=greta, ole=ole: s.einordnen(org, ole.id, greta.abteilung_id,
                                                              "geschaeftsfuehrung", greta.id, T))
        assert not isinstance(einordnen, Exception), einordnen
        if isinstance(herabstufen, Exception):
            assert isinstance(herabstufen, Gesperrt) and herabstufen.grund == "letzte_geschaeftsfuehrung"
            assert sorted(geschaeftsfuehrungen(s, org)) == sorted([greta.id, einordnen.id])
        else:
            assert geschaeftsfuehrungen(s, org) == [einordnen.id]
        arten = [e.art for e in s.org_verlauf(org)]
        assert arten.count("eingeordnet") == 1
        assert arten.count("einordnung_geaendert") == (0 if isinstance(herabstufen, Exception) else 1)


def test_zwei_geschaeftsfuehrungen_stufen_sich_zugleich_herab(s: PgSpeicher):
    """Die beiden einzigen Geschaeftsfuehrungen stufen sich zugleich herab: Genau eine schafft es, die
    andere ist danach die letzte. Ohne Sperre saehe jede die andere noch als Geschaeftsfuehrung."""
    for runde in range(WIEDERHOLUNGEN):
        org = f"paar-{runde}"
        greta = s.erste_geschaeftsfuehrung(org, f"member:greta-{runde}", "Greta", "Betrieb", T)
        gerd = s.einordnen(org, s.anwaerter_melden(org, f"member:gerd-{runde}", "Gerd", T).id,
                           greta.abteilung_id, "geschaeftsfuehrung", greta.id, T)
        ergebnisse = zugleich(*(
            lambda org=org, m=m: s.einordnung_aendern(org, m.id, m.abteilung_id, "leitung", m.id, T)
            for m in (greta, gerd)))
        gesperrt = [e for e in ergebnisse if isinstance(e, Exception)]
        assert len(gesperrt) == 1 and isinstance(gesperrt[0], Gesperrt), ergebnisse
        assert gesperrt[0].grund == "letzte_geschaeftsfuehrung"
        assert len(geschaeftsfuehrungen(s, org)) == 1


def test_zwei_gleichnamige_abteilungen_zugleich(s: PgSpeicher):
    """Gross und Klein zaehlen nicht (casefold, nur im Kern): Von zwei gleichzeitigen kommt eine an."""
    firma(s)
    gesa = kennung(s, "Gesa")
    for runde in range(WIEDERHOLUNGEN):
        name = f"Einkauf {runde}"
        ergebnisse = zugleich(lambda name=name: s.abteilung_anlegen(ORG, name, gesa, T),
                              lambda name=name: s.abteilung_anlegen(ORG, name.upper(), gesa, T))
        assert sorted(type(e).__name__ for e in ergebnisse) == ["Abteilung", "Doppelt"], ergebnisse
    assert len(s.abteilungen(ORG)) == 3 + WIEDERHOLUNGEN


def test_erste_geschaeftsfuehrung_zugleich_nur_einmal(s: PgSpeicher):
    """Zwei Befehle richten dieselbe neue Organisation zugleich ein: Die Organisation entsteht unter der
    Sperre, also gibt es danach genau eine Geschaeftsfuehrung und eine Abteilung."""
    for runde in range(WIEDERHOLUNGEN):
        org = f"neu-{runde}"
        ergebnisse = zugleich(*(
            lambda org=org, wer=wer: s.erste_geschaeftsfuehrung(org, f"member:{wer}", wer, "Betrieb", T)
            for wer in ("greta", "gerd")))
        gesperrt = [e for e in ergebnisse if isinstance(e, Exception)]
        assert len(gesperrt) == 1 and isinstance(gesperrt[0], Gesperrt), ergebnisse
        assert gesperrt[0].grund == "schon_eingerichtet"
        assert len(s.mitglieder(org)) == 1 and len(s.abteilungen(org)) == 1


def test_zwei_pruefauftraege_zugleich(s: PgSpeicher):
    """Hoechstens ein offener Pruefauftrag je Projekt, auch zugleich: Der zweite ist `laeuft_schon`."""
    firma(s)
    for _ in range(WIEDERHOLUNGEN // 4):
        _, pid = vorhaben(s)
        ergebnisse = zugleich(*(lambda pid=pid: s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
                                for _ in range(4)))
        gesperrt = [e for e in ergebnisse if isinstance(e, Exception)]
        assert len(gesperrt) == 3 and all(isinstance(e, Gesperrt) and e.grund == "laeuft_schon" for e in gesperrt)


def _plan_mit_zwei_anteilen(s: PgSpeicher, name: str) -> tuple[str, str]:
    """Ein angenommenes internes Projekt mit offenem Plan fuer IT und Marketing; IT hat bestaetigt.
    Es fehlen also noch das Ganze (Kira) und Marketing (Mara). Gibt Projekt und Plan."""
    kira = kennung(s, "Kira")
    pid = s.projekt_anlegen(ORG, name, "intern", "Kundenservice", kira, kira, T, stand="angenommen").id
    plan = s.plan_anlegen(ORG, pid, T)
    anteile = (PlanAnteil(kennung(s, "IT"), "2027-01", "2027-03",
                          (PlanPaket("Vorbereitung", 4, False), PlanPaket("Umsetzung", 12, True))),
               PlanAnteil(kennung(s, "Marketing"), "2027-02", "2027-04", (PlanPaket("Kampagne", 8, False),)))
    s.plan_fuellen(ORG, plan.id, anteile, "Je Abteilung ein Anteil.", T)
    s.plan_anteil_bestaetigen(ORG, plan.id, kennung(s, "IT"), kennung(s, "Ida"), T)
    return pid, plan.id


def test_zwei_letzte_bestaetigungen_zugleich(s: PgSpeicher):
    """Kommen die beiden fehlenden Bestaetigungen zugleich, ist genau eine die letzte: Anteile und Pakete
    entstehen genau einmal, das Projekt laeuft, der Plan gilt. Kommt dieselbe letzte Bestaetigung zweimal
    zugleich, gilt der Plan fuer die zweite schon (`Gesperrt("gilt")`)."""
    firma(s)
    kira, mara, marketing = kennung(s, "Kira"), kennung(s, "Mara"), kennung(s, "Marketing")
    for runde in range(WIEDERHOLUNGEN):
        pid, plan_id = _plan_mit_zwei_anteilen(s, f"Plan {runde}")
        if runde % 2 == 0:
            ergebnisse = zugleich(lambda plan_id=plan_id: s.plan_ganz_bestaetigen(ORG, plan_id, kira, T),
                                  lambda plan_id=plan_id: s.plan_anteil_bestaetigen(ORG, plan_id, marketing,
                                                                                    mara, T))
            assert not any(isinstance(e, Exception) for e in ergebnisse), ergebnisse
            assert sorted(e.stand for e in ergebnisse) == ["gilt", "offen"]
        else:
            s.plan_ganz_bestaetigen(ORG, plan_id, kira, T)
            ergebnisse = zugleich(*(lambda plan_id=plan_id: s.plan_anteil_bestaetigen(ORG, plan_id, marketing,
                                                                                      mara, T) for _ in range(2)))
            gesperrt = [e for e in ergebnisse if isinstance(e, Exception)]
            assert len(gesperrt) == 1 and isinstance(gesperrt[0], Gesperrt) and gesperrt[0].grund == "gilt"
        assert len(s.anteile(ORG, pid)) == 2 and len(s.pakete(ORG, pid)) == 3
        assert s.projekt(ORG, pid).stand == "laeuft" and s.plan(ORG, plan_id).stand == "gilt"
        arten = [e.art for e in s.verlauf(ORG, pid)]
        assert (arten.count("plan_gilt"), arten.count("anteil_angelegt"), arten.count("paket_angelegt")) == (1, 2, 3)


def test_zwei_nachrichten_zugleich_im_selben_gespraech(s: PgSpeicher):
    """Je Schritt nimmt ein Gespraech genau eine Nachricht an; fuer die zweite wartet es schon."""
    firma(s)
    milo = kennung(s, "Milo")
    for runde in range(WIEDERHOLUNGEN):
        g = s.gespraech_beginnen(ORG, milo, T)
        assert g.nachrichten == ()  # das vorige hat eine Nachricht, also ist dies ein neues
        ergebnisse = zugleich(*(lambda g=g, text=text: s.nachricht_annehmen(ORG, g.id, milo, text, T)
                                for text in (f"Erste {runde}", f"Zweite {runde}")))
        gesperrt = [e for e in ergebnisse if isinstance(e, Exception)]
        assert len(gesperrt) == 1 and isinstance(gesperrt[0], Gesperrt), ergebnisse
        assert gesperrt[0].grund == "antwortet_noch"
        angenommen = next(e for e in ergebnisse if not isinstance(e, Exception))
        assert s.gespraech(ORG, g.id) == angenommen
        assert [(n.rolle, n.zeit) for n in angenommen.nachrichten] == [("person", T)]
    assert len(s.gespraeche_von(ORG, milo)) == WIEDERHOLUNGEN


def test_dreissigste_und_einunddreissigste_buchung_zugleich(s: PgSpeicher):
    """Die Grenze des Laufs Pruefen ist 30 am Tag: Von der 30. und 31. Buchung zugleich scheitert genau eine."""
    assert GRENZE["pruefen"] == 30
    for runde in range(WIEDERHOLUNGEN):
        org = f"lauf-{runde}"
        for _ in range(GRENZE["pruefen"] - 1):
            s.lauf_buchen(org, "pruefen", T)
        ergebnisse = zugleich(*(lambda org=org: s.lauf_buchen(org, "pruefen", T) for _ in range(2)))
        fehler = [e for e in ergebnisse if isinstance(e, Exception)]
        assert len(fehler) == 1 and isinstance(fehler[0], LaufErschoepft), ergebnisse
        assert s.lauf_stand(org, "pruefen", T) == 30 and s.lauf_stand(org, "fuehren", T) == 0


# --- Transaktionen ---------------------------------------------------------------------------

def bild(s: PgSpeicher, pid: str) -> tuple[object, ...]:
    return (s.abteilungen(ORG), s.mitglieder(ORG), s.projekte(ORG), s.projekt(ORG, pid), s.verlauf(ORG, pid),
            s.einreichung(ORG, pid), s.belege(ORG, pid), s.bewertungen(ORG, pid), s.pruefauftrag(ORG, pid),
            s.entscheidungen(ORG, pid), s.anteile(ORG, pid), s.pakete(ORG, pid), s.ziele(ORG), s.schwelle(ORG),
            s.kapazitaeten(ORG), s.vorgezogen(ORG), s.anwaerter(ORG), s.org_verlauf(ORG), s.zugriffe(ORG))


def test_daten_ueberleben_einen_neuen_pool(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        s = PgSpeicher(pool)
        firma(s)
        _, pid = vorhaben(s)
        bewertet(s, pid, 5)
        s.entscheiden(ORG, pid, "angenommen", "", kennung(s, "Kira"), False, kennung(s, "Gesa"), T)
        s.vorziehen_setzen(ORG, pid, "Messe im Frühjahr", kennung(s, "Gesa"), T)
        s.kapazitaet_setzen(ORG, kennung(s, "IT"), "2027-01", 40, kennung(s, "Ida"), T)
        s.ziel_anlegen(ORG, "Weniger Anrufe", kennung(s, "Gesa"), T)
        s.schwelle_setzen(ORG, 75)
        s.anwaerter_melden(ORG, "member:ole", "Ole", T)
        s.zugriff_festhalten(ORG, kennung(s, "Gesa"), pid, "vertrag_verweis", "seite", T)
        vorher = bild(s, pid)
        assert s.projekt(ORG, pid).stand == "angenommen" and len(vorher[4]) == 6 and vorher[13] == 75
    with pool_fuer(datenbank[1]) as pool:
        assert bild(PgSpeicher(pool), pid) == vorher


def test_gespraech_plan_und_lauf_ueberleben_einen_neuen_pool(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        s = PgSpeicher(pool)
        firma(s)
        milo = kennung(s, "Milo")
        pid, plan_id = _plan_mit_zwei_anteilen(s, "Bleibt")
        g = s.gespraech_beginnen(ORG, milo, T)
        w = s.nachricht_annehmen(ORG, g.id, milo, "Hallo", T)
        s.antwort_speichern(ORG, g.id, "Wie heißt es?", Entwurf(name="Bleibt"), T,
                            w.wartet_seit)
        s.lauf_buchen(ORG, "fuehren", T)
        vorher = (s.plan(ORG, plan_id), s.plaene(ORG, pid), s.gespraech(ORG, g.id), s.gespraeche_von(ORG, milo),
                  s.lauf_stand(ORG, "fuehren", T))
        assert vorher[2] is not None and len(vorher[2].nachrichten) == 2 and vorher[4] == 1
    with pool_fuer(datenbank[1]) as pool:
        s = PgSpeicher(pool)
        assert (s.plan(ORG, plan_id), s.plaene(ORG, pid), s.gespraech(ORG, g.id), s.gespraeche_von(ORG, milo),
                s.lauf_stand(ORG, "fuehren", T)) == vorher


def test_fehler_bei_der_letzten_bestaetigung_laesst_nichts_halb(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Scheitert das Schreiben des Verlaufs, nachdem Anteile, Pakete, Projekt und Plan schon in der offenen
    Transaktion stehen, bleibt nichts davon, auch nicht die Bestaetigung selbst."""
    firma(s)
    pid, plan_id = _plan_mit_zwei_anteilen(s, "Halb")
    s.plan_ganz_bestaetigen(ORG, plan_id, kennung(s, "Kira"), T)
    vorher = (s.plan(ORG, plan_id), s.projekt(ORG, pid), s.verlauf(ORG, pid))
    probe: list[int] = []

    def kaputt(conn: psycopg.Connection, *_: object) -> None:
        zeile = conn.execute("select count(*) from portfolio.anteil where org = %s", (ORG,)).fetchone()
        assert zeile is not None
        probe.append(int(zeile[0]))
        raise RuntimeError("Der Verlauf scheitert.")

    monkeypatch.setattr(pg_speicher, "_verlauf_schreiben", kaputt)
    with pytest.raises(RuntimeError):
        s.plan_anteil_bestaetigen(ORG, plan_id, kennung(s, "Marketing"), kennung(s, "Mara"), T)
    assert probe == [2]                                             # geschrieben war es schon ...
    assert (s.plan(ORG, plan_id), s.projekt(ORG, pid), s.verlauf(ORG, pid)) == vorher   # ... und ist fort
    assert s.anteile(ORG, pid) == [] and s.pakete(ORG, pid) == []
    monkeypatch.undo()
    assert s.plan_anteil_bestaetigen(ORG, plan_id, kennung(s, "Marketing"), kennung(s, "Mara"), T).stand == "gilt"


def test_fehler_laesst_nichts_halb(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Scheitert das Schreiben des Verlaufs, nachdem Projekt und Einreichung schon in der offenen
    Transaktion stehen, bleibt nichts davon: kein Projekt, keine Einreichung, kein Eintrag."""
    firma(s)
    probe: list[int] = []

    def kaputt(conn: psycopg.Connection, *_: object) -> None:
        zeile = conn.execute("select count(*) from portfolio.projekt where org = %s", (ORG,)).fetchone()
        assert zeile is not None
        probe.append(int(zeile[0]))
        raise RuntimeError("Der Verlauf scheitert.")

    monkeypatch.setattr(pg_speicher, "_verlauf_schreiben", kaputt)
    with pytest.raises(RuntimeError):
        s.vorhaben_anlegen(ORG, milos_angaben(s), kennung(s, "Milo"), T)
    assert probe == [1]                                  # geschrieben war es schon ...
    assert s.projekte(ORG) == []                         # ... und ist mit der Transaktion fort
    monkeypatch.undo()
    assert s.vorhaben_anlegen(ORG, milos_angaben(s), kennung(s, "Milo"), T).stand == "vorhaben"


def test_was_der_kern_vor_seinem_fehler_festhielt_bleibt(s: PgSpeicher):
    """Wie im Gedaechtnis: Wirft der Kern, nachdem er etwas festgehalten hat (ein Pruefauftrag zu
    geaenderten Angaben wird verworfen, dann `Veraltet`), bleibt das Festgehaltene stehen."""
    firma(s)
    _, pid = vorhaben(s)
    auftrag = s.pruefauftrag_anlegen(ORG, pid, "eingang", None, T)
    s.einreichung_setzen(ORG, pid, replace(milos_angaben(s), nutzen="Anders."), kennung(s, "Milo"), T)
    with pytest.raises(Veraltet):
        s.bewertung_speichern(ORG, auftrag.id, alles(4, ("B1",)), T)
    assert s.pruefauftrag(ORG, pid).stand == "veraltet" and s.bewertungen(ORG, pid) == []


def test_fehler_des_kerns_beim_anlegen_legt_keine_organisation_an(s: PgSpeicher):
    """Scheitert die erste Geschaeftsfuehrung an ihren Angaben, gibt es die Organisation danach nicht:
    Ein Anwaerter kann sich dort nicht melden, wie im Gedaechtnis."""
    with pytest.raises(speicher_modul.Ungueltig):
        s.erste_geschaeftsfuehrung("neu", "member:gf", "", "Betrieb", T)
    with pytest.raises(NichtGefunden):
        s.anwaerter_melden("neu", "member:ole", "Ole", T)


# --- Kennungen -------------------------------------------------------------------------------

@pytest.mark.parametrize("form", ["nicht-hex", "0" * 31, "A" * 32, "0" * 33, "\x00", "0" * 31 + "\x00", 5, None])
def test_fremde_kennung_in_falscher_form(s: PgSpeicher, form: object):
    """Eine Kennung in falscher Form ist unbekannt: Lesen gibt None oder nichts, Schreiben `NichtGefunden`,
    nie ein Fehler der Datenbank."""
    firma(s)
    _, pid = vorhaben(s)
    gesa, it = kennung(s, "Gesa"), kennung(s, "IT")
    k: Any = form
    for lesen in (s.mitglied, s.projekt, s.anteil, s.paket, s.einreichung, s.beleg, s.pruefauftrag):
        assert lesen(ORG, k) is None, lesen
    for liste in (s.anteile, s.pakete, s.verlauf, s.belege, s.bewertungen, s.entscheidungen,
                  s.projekte_der_abteilung):
        assert liste(ORG, k) == [], liste
    assert s.mitglied_zu_kennung(ORG, k) is None
    for schreiben in (lambda: s.anteil_anlegen(ORG, k, it, "2027-01", "2027-02", gesa, T),
                      lambda: s.anteil_anlegen(ORG, pid, k, "2027-01", "2027-02", gesa, T),
                      lambda: s.paket_anlegen(ORG, k, "Login", 3, gesa, T),
                      lambda: s.paket_stand_setzen(ORG, k, "erledigt", gesa, T),
                      lambda: s.beleg_gesehen(ORG, k, gesa, T),
                      lambda: s.bewertung_speichern(ORG, k, alles(4, ("B1",)), T),
                      lambda: s.vorziehen_setzen(ORG, k, "Grund", gesa, T),
                      lambda: s.kapazitaet_setzen(ORG, k, "2027-01", 10, gesa, T),
                      lambda: s.einordnen(ORG, k, it, "mitarbeit", gesa, T),
                      lambda: s.einreichung_bestaetigen(ORG, pid, k, T),
                      lambda: s.gespraech_beginnen(ORG, k, T),
                      lambda: s.nachricht_annehmen(ORG, k, gesa, "Hallo", T),
                      lambda: s.antwort_gescheitert(ORG, k, "Satz", T, T),
                      lambda: s.gespraech_uebernehmen(ORG, k, gesa, T),
                      lambda: s.plan_anlegen(ORG, k, T),
                      lambda: s.plan_scheitern(ORG, k, "nicht_erreichbar", T),
                      lambda: s.plan_ganz_bestaetigen(ORG, k, gesa, T),
                      lambda: s.plan_verwerfen(ORG, k, "Grund", gesa, T)):
        with pytest.raises(NichtGefunden):
            schreiben()
    assert len(s.verlauf(ORG, pid)) == 3
    assert s.gespraech(ORG, k) is None and s.plan(ORG, k) is None
    assert s.gespraeche_von(ORG, k) == [] and s.plaene(ORG, k) == []


def test_kennungen_32_zeichen_hex(s: PgSpeicher):
    firma(s)
    _, pid = vorhaben(s)
    kennungen = [*(a.id for a in s.abteilungen(ORG)), *(m.id for m in s.mitglieder(ORG)), pid,
                 *(e.id for e in s.verlauf(ORG, pid)), *(b.id for b in s.belege(ORG, pid))]
    assert len(kennungen) == 3 + 7 + 1 + 3 + 1
    assert all(len(x) == 32 and int(x, 16) >= 0 and x == x.lower() for x in kennungen)


# --- Projektleitung mit offenem Plan, den hier die Datenbank selbst anlegt -----------------------------

def test_neue_projektleitung_hebt_die_ganz_bestaetigung_im_plan_auf(s: PgSpeicher,
                                                                     datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Den offenen Plan legt hier die Datenbank selbst an (wie ihn `plan_fuellen` und
    `plan_ganz_bestaetigen` hinterliessen); der Wechsel der Projektleitung hebt dessen Ganz-Bestaetigung
    in derselben Transaktion auf, mit Eintrag."""
    firma(s)
    kira, kemal, gesa = kennung(s, "Kira"), kennung(s, "Kemal"), kennung(s, "Gesa")
    p = s.projekt_anlegen(ORG, "Handbuch", "intern", "Kundenservice", kira, kira, T, stand="angenommen")
    plan_id = "ab" * 16
    with psycopg.connect(datenbank[1], autocommit=True) as conn:
        conn.execute("insert into portfolio.plan (id, org, projekt_id, stand, begruendung, ganz_bestaetigt_von_id,"
                     " ganz_bestaetigt_am, angelegt_am) values (%s, %s, %s, 'offen', 'Ein Anteil.', %s, %s, %s)",
                     (plan_id, ORG, p.id, kira, T, T))
        conn.execute("insert into portfolio.plan_anteil (plan_id, org, platz, abteilung_id, start_monat, end_monat,"
                     " pakete) values (%s, %s, 1, %s, '2027-01', '2027-03', %s)",
                     (plan_id, ORG, kennung(s, "Marketing"),
                      Jsonb([{"titel": "Kampagne", "aufwand_pt": 8, "fuer_space": False}])))
    neu = s.projektleitung_benennen(ORG, p.id, kemal, GRUND, gesa, T)
    assert neu.projektleitung_id == kemal and s.projekt(ORG, p.id) == neu
    assert [(e.art, e.alt, e.neu) for e in s.verlauf(ORG, p.id)] == [
        ("plan_ganz_aufgehoben", "", "Kira"), ("projektleitung", "Kira", f"Kemal: {GRUND}")]
    with psycopg.connect(datenbank[1]) as conn:
        assert conn.execute("select stand, ganz_bestaetigt_von_id, ganz_bestaetigt_am from portfolio.plan"
                            " where org = %s and id = %s", (ORG, plan_id)).fetchone() == ("offen", None, None)
        assert conn.execute("select count(*) from portfolio.plan_anteil where org = %s",
                            (ORG,)).fetchone() == (1,)


# --- Die Beispielfirma in Postgres -----------------------------------------------------------

def _gezaehlte_kennungen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kennungen der Reihe nach statt zufaellig, damit beide Speicher dieselben vergeben."""
    zaehler = itertools.count(1)
    monkeypatch.setattr(speicher_modul, "_kennung", lambda: f"{next(zaehler):032x}")


def _alles(s: Any, org: str = beispiel.ORG) -> tuple[object, ...]:
    projekte = s.projekte(org)
    je_projekt = [(s.anteile(org, p.id), s.pakete(org, p.id), s.verlauf(org, p.id), s.einreichung(org, p.id),
                   s.belege(org, p.id), s.bewertungen(org, p.id), s.pruefauftrag(org, p.id),
                   s.entscheidungen(org, p.id)) for p in projekte]
    je_abteilung = [s.projekte_der_abteilung(org, a.id) for a in s.abteilungen(org)]
    je_person = [(s.mitglied_zu_kennung(org, m.zugang_kennung), s.gespraeche_von(org, m.id))
                 for m in s.mitglieder(org)]
    plaene = [s.plaene(org, p.id) for p in projekte]
    gespraeche = [s.gespraech(org, g.id) for _, von in je_person for g in von]
    return (s.abteilungen(org), s.mitglieder(org), projekte, je_projekt, je_abteilung, s.vorgezogen(org),
            s.kapazitaeten(org), s.ziele(org), s.schwelle(org), s.anwaerter(org), s.org_verlauf(org),
            s.zugriffe(org), je_person, plaene, gespraeche)


def test_beispielfirma_in_postgres_wie_im_gedaechtnis(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Die Beispielfirma, einmal im Gedaechtnis und einmal in Postgres angelegt, liest sich gleich, samt
    Kemals Gespraech und den Plaenen."""
    _gezaehlte_kennungen(monkeypatch)
    im_gedaechtnis = beispiel.beispielfirma(T)
    _gezaehlte_kennungen(monkeypatch)
    monkeypatch.setattr(beispiel, "SpeicherImGedaechtnis", lambda: s)
    in_postgres = beispiel.beispielfirma(T)
    assert in_postgres is s and isinstance(im_gedaechtnis, SpeicherImGedaechtnis)
    erwartet = _alles(im_gedaechtnis)
    assert len(erwartet[2]) >= 6 and erwartet[9] and erwartet[6]
    assert erwartet[14] and erwartet[14][0].nachrichten  # Kemals Gespraech ist dabei
    assert _alles(s) == erwartet


def test_doppelt_bleibt_doppelt(s: PgSpeicher):
    """Eine Zugangskennung gehoert hoechstens einem Mitglied; das prueft der Kern, nicht erst die Datenbank."""
    firma(s)
    with pytest.raises(Doppelt):
        s.mitglied_anlegen(ORG, "Ida II", kennung(s, "IT"), "mitarbeit", zugang_kennung="member:ida")


# --- Recht unter der Sperre: die alte Projektleitung landet nie hinter dem Wechsel ------------------------

def test_neue_projektleitung_gegen_pflege_der_alten_zugleich(s: PgSpeicher):
    """Die Geschaeftsfuehrung benennt eine neue Projektleitung, waehrend die alte die Angaben pflegt (der Dienst
    hat ihr Recht schon vorher geprueft). Entweder pflegt sie vor dem Wechsel, oder sie ist gesperrt; nie steht
    ihre Pflege im Verlauf nach dem Wechsel."""
    firma(s)
    kemal, kira, gesa = kennung(s, "Kemal"), kennung(s, "Kira"), kennung(s, "Gesa")
    gesehen = set()
    for runde in range(WIEDERHOLUNGEN):
        pid = s.projekt_anlegen(ORG, f"Projekt {runde}", "extern", "Kunde", kemal, kemal, T).id
        benennen, pflegen = zugleich(
            lambda pid=pid: s.projektleitung_benennen(ORG, pid, kira, GRUND, gesa, T),
            lambda pid=pid, runde=runde: s.angaben_pflegen(ORG, pid, f"Neu {runde}", None, None, kemal, T))
        assert not isinstance(benennen, Exception), benennen
        arten = [e.art for e in reversed(s.verlauf(ORG, pid))]  # aeltester zuerst
        if isinstance(pflegen, Exception):
            assert isinstance(pflegen, Gesperrt) and pflegen.grund == "nicht_projektleitung", pflegen
            assert arten == ["projektleitung"] and s.projekt(ORG, pid).name == f"Projekt {runde}"
            gesehen.add("gesperrt")
        else:
            assert arten == ["name", "projektleitung"]
            gesehen.add("davor")
        assert s.projekt(ORG, pid).projektleitung_id == kira
    assert gesehen  # welche Reihenfolge vorkommt, entscheidet die Datenbank


def test_zwei_ablehnungen_derselben_kennung_zum_selben_zeitpunkt(
        s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Abgelehnt oder eingeordnet entscheidet sich am Mitglied danach, nicht am Zeitpunkt: Wird dieselbe
    Kennung zweimal mit demselben `jetzt` abgelehnt, ist sie beide Male abgelehnt, nie eingeordnet."""
    firma(s)
    gesa = kennung(s, "Gesa")
    erster = s.anwaerter_melden(ORG, "member:ole", "Ole", T)
    s.anwaerter_ablehnen(ORG, erster.id, "Unbekannt.", gesa, T)
    zweiter = s.anwaerter_melden(ORG, "member:ole", "Ole", T + speicher_modul.ABGELEHNT_SPERRE)
    s.anwaerter_ablehnen(ORG, zweiter.id, "Noch immer unbekannt.", gesa, T)
    assert s.anwaerter(ORG) == [] and s.mitglied_zu_kennung(ORG, "member:ole") is None
    with psycopg.connect(datenbank[1]) as conn:
        staende = conn.execute("select id, stand, entschieden_am from portfolio.anwaerter"
                               " where org = %s order by folge", (ORG,)).fetchall()
    assert [(i, st) for i, st, _ in staende] == [(erster.id, "abgelehnt"), (zweiter.id, "abgelehnt")]
    assert {am for *_, am in staende} == {T}
    # Wer danach eingeordnet wird, ist eingeordnet (mit dem Zeitpunkt des Einordnens).
    dritter = s.anwaerter_melden(ORG, "member:ole", "Ole", T + 2 * speicher_modul.ABGELEHNT_SPERRE)
    s.einordnen(ORG, dritter.id, kennung(s, "IT"), "mitarbeit", gesa, T)
    assert s.mitglied_zu_kennung(ORG, "member:ole") is not None


def test_ohne_zeile_der_organisation_wird_nichts_festgehalten(s: PgSpeicher):
    """Festhalten ohne gesperrte Zeile der Organisation ist ein Programmfehler, kein stilles Anlegen."""
    with s._lesen() as conn:
        with pytest.raises(RuntimeError):
            s._festhalten(conn, "ohne-zeile", None, speicher_modul._Bestand(), T)
    assert s.abteilungen("ohne-zeile") == [] and s.schwelle("ohne-zeile") == speicher_modul.SCHWELLE_VORGABE

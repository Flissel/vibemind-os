"""Was nur der Speicher in Postgres zeigen kann: Gleichzeitigkeit, Transaktionen, Kennungen.

Alles Uebrige pruefen die gemeinsamen Tests in test_speicher.py, die gegen beide Speicher laufen.
Jeder Test bekommt eine frische Datenbank aus `pg.datenbank` und verbindet sich als Dienst-Rolle;
ohne ABRECHNUNG_TEST_DSN werden die Tests mit Grund uebersprungen. Faeden starten gemeinsam an
einer Schranke, jeder hat eine Frist, und jeder Pool wird in jedem Fall geschlossen.
"""
from __future__ import annotations

import dataclasses
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from spaces.abrechnung import pg_speicher
from spaces.abrechnung.modell import Angebot, Fassung, Kunde, Paket, PaketZeile, Position, Urheber, Vertrag
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.speicher import (
    FASSUNG_VERWORFEN,
    GESTOERT,
    NUR_ANGENOMMENES,
    VERTRAG_SPERRT,
    WEITERGABE_ABGELEHNT,
    Eintrag,
    Gesperrt,
    Gestoert,
    NichtGefunden,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
    gesendetes_angebot,
)
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.hilfen import AU, pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

M = Urheber("Fenja", "mensch")
AG = Urheber("Agent", "agent")
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
E = ZeilenEingabe
ALLE = 500
FRIST = 30              # Sekunden, die ein Faden hoechstens braucht
WIEDERHOLUNGEN = 20
BERATUNG = Position("beratung", "Beratung", "stunde", 12000, "")
# Der Tag, den die Datenbank beim Verwerfen einer Fassung mit ihrer eigenen Uhr als heute sieht, oder
# der 05.12.2026, solange er noch kommt. Was hier „kommend“ ist, ist es dann auch fuer sie.
HEUTE = max(T.date(), datetime.now(ZoneInfo("Europe/Berlin")).date())
JETZT = datetime.combine(HEUTE, T.timetz())


@pytest.fixture()
def s(datenbank: tuple[pg.Dsn, pg.Dsn]) -> Iterator[PgSpeicher]:  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        yield PgSpeicher(pool)


def einrichten(s: PgSpeicher, org: str) -> str:
    """Eine Preisliste ab 01.01.2026 und ein Kunde; gibt die Kennung des Kunden."""
    s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
    return s.kunde_anlegen(org, "Beispiel GmbH", "<Anschrift>", "", "", M, T).id


def entwurf(s: PgSpeicher, org: str, kunde_id: str, urheber: Urheber = M, jetzt: datetime = T) -> Angebot:
    return s.angebot_speichern(org, None, None, kunde_id, [E("beratung", 100)], 30, urheber, jetzt)


def senden(s: PgSpeicher, org: str, a: Angebot, jetzt: datetime = T) -> Angebot:
    k = s.kunde(org, a.kunde_id)
    assert k is not None
    return s.angebot_senden(org, a.id, a.version, k.version, M, jetzt, aussteller=AU)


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


class _GebrocheneSchranke:
    """Statt threading.Barrier: jedes Warten scheitert, wie bei einer abgelaufenen Schranke."""

    def __init__(self, *_: object, **__: object) -> None:
        pass

    def wait(self) -> int:
        raise threading.BrokenBarrierError


def test_zugleich_scheitert_sauber_an_einer_gebrochenen_schranke(monkeypatch):
    """Ohne Datenbank: Bricht die Schranke, scheitert der Test mit einem klaren Satz, und keine
    Aufgabe laeuft los (kein Faden endet still mit einer Ausnahme)."""
    gelaufen: list[int] = []
    monkeypatch.setattr(threading, "Barrier", _GebrocheneSchranke)
    with pytest.raises(pytest.fail.Exception, match="Schranke ist gebrochen"):
        zugleich(lambda: gelaufen.append(1), lambda: gelaufen.append(2))
    assert gelaufen == []


def kaputter_verlauf(probe: list[int], satz: str) -> Callable[..., None]:
    """Ersetzt `PgSpeicher._eintragen`: zaehlt mit `satz` in der offenen Transaktion, was schon
    geschrieben ist, und scheitert dann."""
    def eintragen(_selbst: PgSpeicher, conn: psycopg.Connection, *_: object) -> None:
        zeile = conn.execute(satz).fetchone()     # type: ignore[call-overload]
        assert zeile is not None
        probe.append(int(zeile[0]))
        raise RuntimeError("Der Verlauf scheitert.")
    return eintragen


# --- Gleichzeitig ----------------------------------------------------------------------------

def test_zwei_senden_gleichzeitig(s: PgSpeicher):
    for i in range(WIEDERHOLUNGEN):
        org = f"o{i}"
        k = einrichten(s, org)
        a, b = entwurf(s, org, k), entwurf(s, org, k)
        ergebnisse = zugleich(lambda a=a: senden(s, org, a), lambda b=b: senden(s, org, b))  # type: ignore[misc]
        assert all(isinstance(e, Angebot) for e in ergebnisse), ergebnisse
        assert sorted(e.nummer for e in ergebnisse) == ["AN-2026-0001", "AN-2026-0002"]
        assert sorted(str(x.nummer) for x in s.angebote(org)) == ["AN-2026-0001", "AN-2026-0002"]


def test_mensch_und_agent_zugleich(s: PgSpeicher):
    """Zwei Faelle je Wiederholung. Erstens: Der Mensch speichert die Version, die er geladen hat (1),
    der Agent schickt schon Version 2. Kommt der Agent zuerst, passt seine Version nicht
    (`Gesperrt`), danach ist der Entwurf ein Menschen-Entwurf (`Verboten`); der Mensch gewinnt immer.
    Zweitens: Beide schicken Version 1. Dann gewinnt genau einer; gewinnt der Mensch, bekommt der
    Agent `Verboten` oder `Gesperrt`. Nie kommen beide durch, und gespeichert ist der Stand des
    Gewinners; der Agent schreibt nie ueber den Menschen."""
    k = einrichten(s, "o1")
    for _ in range(WIEDERHOLUNGEN):
        a = entwurf(s, "o1", k, urheber=AG)
        mensch, agent = zugleich(
            lambda a=a: s.angebot_speichern("o1", a.id, 1, k, [E("beratung", 300)], 30, M, T),  # type: ignore[misc]
            lambda a=a: s.angebot_speichern("o1", a.id, 2, k, [E("beratung", 900)], 30, AG, T))  # type: ignore[misc]
        assert isinstance(mensch, Angebot), mensch
        assert isinstance(agent, (Verboten, Gesperrt)), agent
        assert (mensch.version, mensch.von_mensch_bearbeitet, mensch.zeilen[0].menge_hundertstel) == (2, True, 300)
        assert s.angebot("o1", a.id) == mensch

        b = entwurf(s, "o1", k, urheber=AG)
        mensch, agent = zugleich(
            lambda b=b: s.angebot_speichern("o1", b.id, 1, k, [E("beratung", 300)], 30, M, T),  # type: ignore[misc]
            lambda b=b: s.angebot_speichern("o1", b.id, 1, k, [E("beratung", 900)], 30, AG, T))  # type: ignore[misc]
        if isinstance(mensch, Angebot):
            assert isinstance(agent, (Verboten, Gesperrt)), agent
            assert s.angebot("o1", b.id) == mensch and mensch.von_mensch_bearbeitet
        else:
            assert isinstance(mensch, Gesperrt) and isinstance(agent, Angebot), (mensch, agent)
            assert s.angebot("o1", b.id) == agent and not agent.von_mensch_bearbeitet
        assert s.angebot("o1", b.id).version == 2                                      # type: ignore[union-attr]
    geaendert = [e for e in s.verlauf("o1", ALLE) if e.art == "angebot_geaendert"]
    assert len(geaendert) == 2 * WIEDERHOLUNGEN


def test_zwei_fassungen_gleichzeitig(s: PgSpeicher):
    """Jede neue Fassung gilt nach allen, die vor ihr angelegt wurden, auch wenn zwei zugleich kommen."""
    for i in range(WIEDERHOLUNGEN):
        org = f"o{i}"
        s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
        spaet, frueh = zugleich(lambda: s.fassung_anlegen(org, date(2027, 3, 1), [BERATUNG], M, T),
                                lambda: s.fassung_anlegen(org, date(2027, 2, 1), [BERATUNG], M, T))
        assert isinstance(spaet, Fassung), spaet
        assert isinstance(frueh, (Fassung, Ungueltig)), frueh
        tage = [e.neu for e in reversed(s.verlauf(org, ALLE)) if e.art == "fassung_angelegt"]
        assert tage == sorted(tage) and len(tage) == len(s.fassungen(org))


def test_verklemmung_kommt_als_gesperrt(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Ein anderer haelt den Kunden und will das Angebot, das der Speicher beim Senden schon gesperrt
    hat: Postgres bricht den Speicher ab. Heraus kommt `Gesperrt` ohne Text der Datenbank, und
    nichts ist halb geschrieben; das naechste Senden bekommt die erste Nummer."""
    k = einrichten(s, "o1")
    a = entwurf(s, "o1", k)
    verlauf_vorher = s.verlauf("o1", ALLE)
    ergebnis: list[Any] = []
    faden = threading.Thread(target=lambda: ergebnis.append(versuch(lambda: senden(s, "o1", a))), daemon=True)
    with pg.verbinden(datenbank[0]) as anderer, pg.verbinden(datenbank[0]) as beobachter:
        with anderer.transaction():
            anderer.execute("SET LOCAL deadlock_timeout = '60s'")     # so trifft der Abbruch den Speicher
            anderer.execute("SET LOCAL lock_timeout = '20s'")
            anderer.execute("SELECT 1 FROM abrechnung.kunde WHERE id = %s FOR UPDATE", (uuid.UUID(k),))
            faden.start()
            ende = time.monotonic() + FRIST
            while not beobachter.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                    " AND usename = %s AND wait_event_type = 'Lock'", (pg.ROLLE,)).fetchone()[0]:  # type: ignore[index]
                assert time.monotonic() < ende, "Der Speicher wartet nicht auf den Kunden."
                time.sleep(0.01)
            anderer.execute("SELECT 1 FROM abrechnung.angebot WHERE id = %s FOR UPDATE", (uuid.UUID(a.id),))
        faden.join(FRIST)
    assert not faden.is_alive()
    fehler = ergebnis[0]
    assert isinstance(fehler, Gesperrt), fehler
    assert str(fehler) == pg_speicher.BELEGT and fehler.__cause__ is None and fehler.__suppress_context__
    assert (s.angebot("o1", a.id), s.verlauf("o1", ALLE)) == (a, verlauf_vorher)
    assert senden(s, "o1", a).nummer == "AN-2026-0001"


# --- Transaktionen ---------------------------------------------------------------------------

def test_gescheitertes_senden_verbraucht_keine_nummer(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    k = einrichten(s, "o1")
    a = entwurf(s, "o1", k)
    neu = s.angebot_speichern("o1", a.id, 1, k, [E("beratung", 200)], 30, M, T)
    with pytest.raises(Gesperrt):
        s.angebot_senden("o1", a.id, 1, 1, M, T, aussteller=AU)            # alte Version
    b = entwurf(s, "o1", k)
    gezaehlt: list[int] = []
    with monkeypatch.context() as m:                         # scheitert erst nach der Zaehlung
        m.setattr(PgSpeicher, "_eintragen", kaputter_verlauf(gezaehlt, "SELECT laufend FROM abrechnung.zaehler"))
        with pytest.raises(RuntimeError):
            senden(s, "o1", b)
    assert gezaehlt == [1]
    assert (s.angebot("o1", b.id), [x.stand for x in s.angebote("o1")]) == (b, ["entwurf", "entwurf"])
    assert senden(s, "o1", neu).nummer == "AN-2026-0001"
    assert senden(s, "o1", b).nummer == "AN-2026-0002"


def test_aussteller_steht_in_seinen_vier_spalten(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Jedes Feld in seiner Spalte, beim Entwurf und beim verworfenen Angebot vier NULL."""
    k = einrichten(s, "o1")
    gesendet, offen, weg = entwurf(s, "o1", k), entwurf(s, "o1", k), entwurf(s, "o1", k)
    senden(s, "o1", gesendet)
    s.angebot_verwerfen("o1", weg.id, M, T)
    with pg.verbinden(datenbank[0]) as c:
        spalten = {zeile[0].hex: zeile[1:] for zeile in c.execute(
            "SELECT id, aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis"
            " FROM abrechnung.angebot").fetchall()}
    assert spalten == {gesendet.id: (AU.name, AU.anschrift, AU.mail, AU.hinweis),
                       offen.id: (None,) * 4, weg.id: (None,) * 4}


def test_abgelehnter_aussteller_zaehlt_nicht(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    """Fehlt der Aussteller oder ist er zu lang, kommt das Senden nie bis zum Zaehler: Der Schritt ruft `zaehlen`
    nicht auf, und in der Datenbank steht danach kein Zaehler."""
    def zaehlen(jahr: int) -> int:
        pytest.fail("Der Zaehler wurde gefragt.")

    a = entwurf(s, "o1", einrichten(s, "o1"))
    kunden = {k.id: k for k in s.kunden("o1")}
    for aussteller in (None, dataclasses.replace(AU, hinweis="x" * 2001)):
        with pytest.raises(ValueError):
            gesendetes_angebot(a, 1, 1, kunden.get, s.fassungen("o1"), zaehlen, T, aussteller=aussteller)
        with pytest.raises(ValueError):
            s.angebot_senden("o1", a.id, 1, 1, M, T, aussteller=aussteller)
    with pg.verbinden(datenbank[0]) as c:
        assert c.execute("SELECT count(*) FROM abrechnung.zaehler").fetchone() == (0,)


def test_jahreswechsel_in_der_datenbank(s: PgSpeicher):
    k = einrichten(s, "o1")
    spaet = datetime.fromisoformat("2026-12-31T23:30:00+00:00")     # in Deutschland schon der 01.01.2027
    frueh = datetime.fromisoformat("2026-12-31T22:00:00+00:00")
    a = senden(s, "o1", entwurf(s, "o1", k, jetzt=spaet), spaet)
    b = senden(s, "o1", entwurf(s, "o1", k, jetzt=frueh), frueh)
    assert (a.nummer, a.gueltig_bis) == ("AN-2027-0001", date(2027, 1, 31))
    assert (b.nummer, b.gueltig_bis) == ("AN-2026-0001", date(2027, 1, 30))
    assert [(x.nummer, x.gesendet_am) for x in s.angebote("o1")] == [("AN-2027-0001", spaet), ("AN-2026-0001", frueh)]


def test_daten_ueberleben_einen_neuen_pool(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    def alles(s: PgSpeicher) -> tuple[object, ...]:
        return (s.fassungen("o1"), s.pakete("o1"), s.kunden("o1"), s.angebote("o1"), s.verlauf("o1", ALLE))

    with pool_fuer(datenbank[1]) as pool:
        s = PgSpeicher(pool)
        k = einrichten(s, "o1")
        s.paket_anlegen("o1", "Start", [PaketZeile("beratung", 300)], M, T)
        g = senden(s, "o1", entwurf(s, "o1", k))
        s.angebot_entscheiden("o1", g.id, "abgelehnt", "Zu teuer", M, T + timedelta(hours=1))
        s.angebot_speichern("o1", None, None, k, [E("beratung", 100, 9000, "Stammkunde")], 14, AG, T)
        s.kunde_anlegen("o1", "Probe GmbH", "Probeweg 1", "", "lead-1", M, T, steuernummer="PROBE-STNR-1")
        p = s.angebot_speichern("o1", None, None, None, [E("beratung", 200)], 30, AG, T, projekt_ref="probe-projekt",
                                kontakt_ref="lead-1")
        s.angebot_senden("o1", p.id, p.version, None, M, T, empfaenger_name="Probe GmbH",
                         empfaenger_anschrift="Probeweg 1", aussteller=AU)
        vorher = alles(s)
    assert pool.closed
    with pool_fuer(datenbank[1]) as pool:
        assert alles(PgSpeicher(pool)) == vorher
    assert [len(teil) for teil in vorher] == [1, 1, 2, 3, 10]       # type: ignore[arg-type]
    kunden, angebote = vorher[2], vorher[3]
    assert [x.steuernummer for x in kunden] == ["", "PROBE-STNR-1"]  # type: ignore[attr-defined]
    assert [(x.kunde_id is None, x.projekt_ref, x.kontakt_ref) for x in angebote] == [  # type: ignore[attr-defined]
        (True, "probe-projekt", "lead-1"), (False, "", ""), (False, "", "")]


def test_fehler_laesst_nichts_halb(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                   monkeypatch: pytest.MonkeyPatch):
    k = einrichten(s, "o1")
    vorher = s.verlauf("o1", ALLE)
    with pytest.raises(Ungueltig):
        s.angebot_speichern("o1", None, None, k, [E("beratung", 100), E("beratung", 0)], 30, M, T)
    geschrieben: list[int] = []
    with monkeypatch.context() as m:        # Angebot und Zeilen stehen schon, dann scheitert der Verlauf
        m.setattr(PgSpeicher, "_eintragen", kaputter_verlauf(
            geschrieben, "SELECT (SELECT count(*) FROM abrechnung.angebot) + (SELECT count(*) FROM abrechnung.angebot_zeile)"))
        with pytest.raises(RuntimeError):
            s.angebot_speichern("o1", None, None, k, [E("beratung", 100), E("beratung", 200)], 30, M, T)
    assert geschrieben == [3]
    assert (s.angebote("o1"), s.verlauf("o1", ALLE)) == ([], vorher)
    with pg.verbinden(datenbank[0]) as c:
        assert c.execute("SELECT (SELECT count(*) FROM abrechnung.angebot)"
                         " + (SELECT count(*) FROM abrechnung.angebot_zeile)").fetchone() == (0,)


def test_verletzte_eindeutigkeit_wird_zum_fehler_des_kerns(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Faengt erst die Datenbank den Fall (hier ohne die Pruefung des Kerns), kommt derselbe Fehler
    mit demselben Text wie aus dem Kern, und nichts ist geschrieben."""
    s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)
    vorher = (s.fassungen("o1"), s.verlauf("o1", ALLE))
    echt = pg_speicher.neue_fassung
    with monkeypatch.context() as m:
        m.setattr(pg_speicher, "neue_fassung", lambda _vorhandene, *rest: echt([], *rest))
        with pytest.raises(Ungueltig, match="^Eine neue Fassung muss nach allen vorhandenen gelten.$") as fehler:
            s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)
        with pytest.raises(Ungueltig, match="^Eine neue Fassung muss nach allen vorhandenen gelten.$"):
            s.fassung_anlegen("o1", date(2025, 6, 1), [BERATUNG], M, T)       # vor der vorhandenen
    assert fehler.value.__cause__ is None and fehler.value.__suppress_context__

    def ohne_pruefung(_vorhandene: object, gueltig_ab: date, positionen: list[Position],
                      jetzt: datetime, _ersetzt: object = None) -> tuple[Fassung, Eintrag, None]:
        f = Fassung(uuid.uuid4().hex, gueltig_ab, tuple(positionen), jetzt)
        return f, Eintrag("fassung_angelegt", f.id, "", gueltig_ab.isoformat()), None

    with monkeypatch.context() as m:
        m.setattr(pg_speicher, "neue_fassung", ohne_pruefung)
        with pytest.raises(Ungueltig, match="^Jeder Schlüssel darf nur einmal vorkommen.$"):
            s.fassung_anlegen("o1", date(2027, 1, 1), [BERATUNG, BERATUNG], M, T)
    assert (s.fassungen("o1"), s.verlauf("o1", ALLE)) == vorher


def test_datenbank_haelt_das_ersetzen_auch_ohne_den_kern(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Ohne die Pruefungen des Kerns: Eine schon verworfene Fassung noch einmal verwerfen faengt der
    Schluessel von `fassung_verworfen` (Gesperrt mit dem Text des Kerns), eine schon gueltige verwerfen
    der Trigger (Gestoert). Nichts wird geschrieben, auch nicht die neue Fassung."""
    erste = s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, JETZT)
    a = s.fassung_anlegen("o1", HEUTE + timedelta(days=27), [BERATUNG], M, JETZT)
    s.fassung_anlegen("o1", a.gueltig_ab, [BERATUNG], M, JETZT, ersetzt=a.id)
    vorher = (s.fassungen("o1"), s.verlauf("o1", ALLE))

    def verwirft(ziel: Fassung) -> Callable[..., tuple[Fassung, Eintrag, Fassung]]:
        def schritt(_vorhandene: object, gueltig_ab: date, positionen: list[Position], jetzt: datetime,
                    _ersetzt: object = None) -> tuple[Fassung, Eintrag, Fassung]:
            f = Fassung(uuid.uuid4().hex, gueltig_ab, tuple(positionen), jetzt)
            return (f, Eintrag("fassung_ersetzt", f.id, ziel.gueltig_ab.isoformat(), gueltig_ab.isoformat()),
                    dataclasses.replace(ziel, verworfen_am=jetzt))
        return schritt

    tag = a.gueltig_ab + timedelta(days=1)
    with monkeypatch.context() as m:
        m.setattr(pg_speicher, "neue_fassung", verwirft(a))
        with pytest.raises(Gesperrt, match=f"^{FASSUNG_VERWORFEN}$") as fehler:
            s.fassung_anlegen("o1", tag, [BERATUNG], M, JETZT, ersetzt=a.id)
        assert fehler.value.__cause__ is None and fehler.value.__suppress_context__
        m.setattr(pg_speicher, "neue_fassung", verwirft(erste))
        gestoert(lambda: s.fassung_anlegen("o1", tag, [BERATUNG], M, JETZT, ersetzt=erste.id))
    assert (s.fassungen("o1"), s.verlauf("o1", ALLE)) == vorher


def test_zwei_ausblenden_gleichzeitig(s: PgSpeicher):
    """Zwei blenden dasselbe Paket zugleich aus: beide bekommen dasselbe ausgeblendete Paket zurueck,
    und im Verlauf steht es genau einmal."""
    einrichten(s, "o1")
    for i in range(WIEDERHOLUNGEN):
        p = s.paket_anlegen("o1", f"Paket {i}", [PaketZeile("beratung", 100)], M, T)
        eins, zwei = zugleich(lambda p=p: s.paket_ausblenden("o1", p.id, M, T),             # type: ignore[misc]
                              lambda p=p: s.paket_ausblenden("o1", p.id, M, T + timedelta(minutes=1)))  # type: ignore[misc]
        assert isinstance(eins, Paket) and eins == zwei and eins.ausgeblendet_am is not None, (eins, zwei)
    assert len([e for e in s.verlauf("o1", ALLE) if e.art == "paket_ausgeblendet"]) == WIEDERHOLUNGEN
    assert all(p.ausgeblendet_am is not None for p in s.pakete("o1"))


# --- Kennungen -------------------------------------------------------------------------------

def test_kennungen_ohne_striche(s: PgSpeicher):
    k = einrichten(s, "o1")
    p = s.paket_anlegen("o1", "Start", [PaketZeile("beratung", 300)], M, T)
    a = entwurf(s, "o1", k)
    g = senden(s, "o1", a)
    kennungen = [k, p.id, a.id, a.kunde_id, g.id, g.kunde_id]
    kennungen += [f.id for f in s.fassungen("o1")] + [x.id for x in s.pakete("o1")] + [x.id for x in s.kunden("o1")]
    kennungen += [x.id for x in s.angebote("o1")] + [x.kunde_id for x in s.angebote("o1")]
    kennungen += [e.id for e in s.verlauf("o1", ALLE)] + [e.bezug for e in s.verlauf("o1", ALLE)]
    assert len(kennungen) == 21
    for kennung in kennungen:
        assert re.fullmatch(r"[0-9a-f]{32}", kennung), kennung


@pytest.mark.parametrize("form", [
    lambda echt: "nicht-hex",
    lambda echt: "",
    lambda echt: echt.upper(),
    lambda echt: str(uuid.UUID(echt)),                   # mit Strichen
    lambda echt: "{" + echt + "}",
    lambda echt: echt[:-1],
    lambda echt: echt + "0",
    lambda echt: "' OR 1=1 --",
    lambda echt: 7,
])
def test_fremde_kennung_in_falscher_form(s: PgSpeicher, form: Callable[[str], object]):
    """Eine Kennung, die nicht genau 32 kleine Hex-Zeichen hat, ist unbekannt, wie im Gedaechtnis."""
    k = einrichten(s, "o1")
    a = entwurf(s, "o1", k)
    p = s.paket_anlegen("o1", "Start", [PaketZeile("beratung", 300)], M, T)
    f = s.fassung_anlegen("o1", HEUTE + timedelta(days=27), [BERATUNG], M, JETZT)
    falsch_a, falsch_k, falsch_p, falsch_f = form(a.id), form(k), form(p.id), form(f.id)
    vorher = (s.fassungen("o1"), s.pakete("o1"), s.verlauf("o1", ALLE))
    assert s.angebot("o1", falsch_a) is None and s.kunde("o1", falsch_k) is None    # type: ignore[arg-type]
    for aufruf in (
        lambda: s.angebot_speichern("o1", falsch_a, 1, k, [E("beratung", 200)], 30, M, T),
        lambda: s.angebot_speichern("o1", a.id, 1, falsch_k, [E("beratung", 200)], 30, M, T),
        lambda: s.angebot_speichern("o1", None, None, falsch_k, [E("beratung", 200)], 30, M, T),
        lambda: s.angebot_senden("o1", falsch_a, 1, 1, M, T, aussteller=AU),
        lambda: s.angebot_entscheiden("o1", falsch_a, "angenommen", "", M, T),
        lambda: s.angebot_verwerfen("o1", falsch_a, M, T),
        lambda: s.angebot_zurueckziehen("o1", falsch_a, "Kunde sagt ab", M, T),
        lambda: s.angebot_berichtigen("o1", falsch_a, "abgelehnt", "Mail vom Kunden", M, T),
        lambda: s.kunde_aendern("o1", falsch_k, 1, "Neu GmbH", "", "", M, T),
        lambda: s.paket_ausblenden("o1", falsch_p, M, T),
        lambda: s.fassung_anlegen("o1", f.gueltig_ab, [BERATUNG], M, JETZT, ersetzt=falsch_f),
    ):
        with pytest.raises(NichtGefunden):
            aufruf()
    assert [x.id for x in s.angebote("o1")] == [a.id] and s.angebot("o1", a.id) == a
    assert (s.fassungen("o1"), s.pakete("o1"), s.verlauf("o1", ALLE)) == vorher


# --- Gestoert: kein Fehler der Datenbank geht roh hinaus ----------------------------------------

def gestoert(aufgabe: Callable[[], Any]) -> Gestoert:
    """`aufgabe` scheitert mit `Gestoert`: fester Text, keine Ursache, kein Text der Datenbank."""
    with pytest.raises(Gestoert) as info:
        aufgabe()
    fehler = info.value
    assert fehler.args == (GESTOERT,) and str(fehler) == GESTOERT
    assert fehler.__cause__ is None and fehler.__suppress_context__
    return fehler


def test_geschlossener_pool_ist_gestoert(datenbank: tuple[pg.Dsn, pg.Dsn]):  # noqa: F811
    with pool_fuer(datenbank[1]) as pool:
        s = PgSpeicher(pool)
        einrichten(s, "o1")
        pool.close()
        gestoert(lambda: s.kunden("o1"))
        gestoert(lambda: s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T))


def test_andere_verletzte_eindeutigkeit_ist_gestoert(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Zweimal dieselbe Kennung: die Datenbank faengt es am Primaerschluessel, nicht der Kern."""
    k = Kunde(uuid.uuid4().hex, "Muster AG", "", "", "", 1)
    monkeypatch.setattr(pg_speicher, "neuer_kunde",
                        lambda *_: (k, Eintrag("kunde_angelegt", k.id, "", k.rechnungsname)))
    s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T)
    gestoert(lambda: s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T))
    assert s.kunden("o1") == [k] and len(s.verlauf("o1", ALLE)) == 1


def test_verletzte_pruefung_der_datenbank_ist_gestoert(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    k = Kunde(uuid.uuid4().hex, "Muster AG", "", "", "", 0)        # version >= 1 prueft die Datenbank
    monkeypatch.setattr(pg_speicher, "neuer_kunde",
                        lambda *_: (k, Eintrag("kunde_angelegt", k.id, "", k.rechnungsname)))
    gestoert(lambda: s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T))
    assert s.kunden("o1") == [] and s.verlauf("o1", ALLE) == []


def test_meldung_der_sperre_ist_gestoert(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Die Sperre (Trigger) haelt ein gesendetes Angebot fest; ihre Meldung geht nicht hinaus."""
    a = senden(s, "o1", entwurf(s, "o1", einrichten(s, "o1")))
    monkeypatch.setattr(pg_speicher, "verworfenes_angebot",
                        lambda x: (dataclasses.replace(x, stand="verworfen"),
                                   Eintrag("angebot_verworfen", x.id, "gesendet", "verworfen")))
    gestoert(lambda: s.angebot_verwerfen("o1", a.id, M, T))
    assert s.angebot("o1", a.id) == a


# --- Preisliste in einem Bild ---------------------------------------------------------------------

def test_neue_fassung_zwischen_den_anfragen_bleibt_ungesehen(datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                                              monkeypatch: pytest.MonkeyPatch):
    """Eine zweite Verbindung legt eine heute geltende Fassung an, genau zwischen den beiden
    Anfragen, mit denen `paket_anlegen` die Preisliste liest. Das Paket sieht die alte Fassung ganz
    oder die neue ganz, nie die neue ohne ihre Positionen."""
    with pool_fuer(datenbank[1]) as pool, pool_fuer(datenbank[1]) as anderer_pool:
        s, anderer = PgSpeicher(pool), PgSpeicher(anderer_pool)
        s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)
        echt = pg_speicher._alle
        dazwischen: list[str] = []

        def alle(conn: psycopg.Connection, satz: str, werte: Any) -> list[dict[str, Any]]:
            reihen = echt(conn, satz, werte)  # type: ignore[arg-type]
            if not dazwischen and ("abrechnung.position" in satz or "from abrechnung.fassung" in satz):
                dazwischen.append(satz)          # nur einmal, auch nicht in der Fassung des anderen
                anderer.fassung_anlegen("o1", date(2026, 12, 5), [BERATUNG], M, T)
            return reihen

        monkeypatch.setattr(pg_speicher, "_alle", alle)
        p = s.paket_anlegen("o1", "Paket", [PaketZeile("beratung", 100)], M, T)
        monkeypatch.undo()
        assert len(dazwischen) == 1 and [x.id for x in s.pakete("o1")] == [p.id]
        assert [len(f.positionen) for f in s.fassungen("o1")] == [1, 1]


# --- Vertrag unterschrieben ------------------------------------------------------------------------

PROBE = ("Probe GmbH", "Probeweg 1", "probe@example.org", "DE000000000")


def angenommenes_projekt(s: PgSpeicher, org: str, kontakt: str) -> Angebot:
    """Ein Angebot an ein Projekt mit dem Sales-Kontakt `kontakt`, gesendet und angenommen."""
    a = s.angebot_speichern(org, None, None, None, [E("beratung", 100)], 30, M, T, projekt_ref="probe-projekt",
                            kontakt_ref=kontakt)
    s.angebot_senden(org, a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    return s.angebot_entscheiden(org, a.id, "angenommen", "", M, T)


def warten_bis_einer_wartet(verwalter: pg.Dsn) -> None:
    """Bis eine Verbindung der Dienst-Rolle auf eine Sperre wartet."""
    with pg.verbinden(verwalter) as beobachter:
        ende = time.monotonic() + FRIST
        while not beobachter.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                " AND usename = %s AND wait_event_type = 'Lock'", (pg.ROLLE,)).fetchone()[0]:  # type: ignore[index]
            assert time.monotonic() < ende, "Niemand wartet auf die Sperre."
            time.sleep(0.01)


def erst_haelt_einer(monkeypatch: pytest.MonkeyPatch, verwalter: pg.Dsn, schritt: str,
                     halter: Callable[[], Any], wartender: Callable[[], Any]) -> list[Any]:
    """`halter` laeuft bis hinter den Schritt `schritt` (das Angebot ist dann gesperrt) und haelt dort an,
    bis `wartender` auf die Sperre wartet; dann laufen beide zu Ende. Je Aufgabe Ergebnis oder Ausnahme."""
    im_schritt, weiter = threading.Event(), threading.Event()
    echt = getattr(pg_speicher, schritt)

    def gebremst(*args: Any, **kwargs: Any) -> Any:
        ergebnis = echt(*args, **kwargs)
        im_schritt.set()
        assert weiter.wait(FRIST)
        return ergebnis

    ergebnisse: list[Any] = [None, None]

    def lauf(i: int, aufgabe: Callable[[], Any]) -> None:
        ergebnisse[i] = versuch(aufgabe)

    with monkeypatch.context() as m:
        m.setattr(pg_speicher, schritt, gebremst)
        erster = threading.Thread(target=lauf, args=(0, halter), daemon=True)
        zweiter = threading.Thread(target=lauf, args=(1, wartender), daemon=True)
        erster.start()
        try:
            assert im_schritt.wait(FRIST), ergebnisse
            zweiter.start()
            warten_bis_einer_wartet(verwalter)
        finally:
            weiter.set()
        erster.join(FRIST)
        zweiter.join(FRIST)
    assert not erster.is_alive() and not zweiter.is_alive()
    return ergebnisse


def test_vertrag_gleichzeitig_selbes_angebot(s: PgSpeicher):                     # Review Focus 1
    """Zwei klicken zugleich „Vertrag unterschrieben“ am selben Angebot, mit verschiedenen Daten: genau
    ein Vertrag und ein Kunde; beide bekommen denselben zurueck."""
    for i in range(WIEDERHOLUNGEN):
        org = f"o{i}"
        s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
        a = angenommenes_projekt(s, org, "lead-1")
        eins, zwei = zugleich(
            lambda a=a: s.vertrag_unterschreiben(org, a.id, *PROBE, M, T),                      # type: ignore[misc]
            lambda a=a: s.vertrag_unterschreiben(org, a.id, "Probe AG", None, None, None, M, T))  # type: ignore[misc]
        assert isinstance(eins, tuple) and eins == zwei, (eins, zwei)
        vertrag, kunde = eins
        assert s.vertraege(org) == [vertrag] and s.kunden(org) == [kunde] and kunde.kontakt_ref == "lead-1"
        assert sorted(e.art for e in s.verlauf(org, ALLE) if e.art in ("kunde_angelegt", "vertrag_unterschrieben")) == [
            "kunde_angelegt", "vertrag_unterschrieben"]


def test_vertrag_gleichzeitig_selber_kontakt(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):  # Review Focus 2
    """Zwei angenommene Angebote desselben Sales-Kontakts bekommen zugleich einen Vertrag. Beide haben
    gelesen, dass es noch keinen Kunden gibt (eine Schranke hinter dem Schritt haelt sie dort zusammen);
    beide legen einen an. Der Index haelt den Kontakt eindeutig: Der Verlierer bekommt `Gesperrt`
    (BELEGT), nichts von ihm bleibt stehen, und sein zweiter Versuch ohne Daten nutzt den Kunden des
    Gewinners."""
    for i in range(5):
        org = f"o{i}"
        s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
        a, b = angenommenes_projekt(s, org, "lead-1"), angenommenes_projekt(s, org, "lead-1")
        schranke = threading.Barrier(2, timeout=FRIST)
        echt = pg_speicher.neuer_vertrag

        def zusammen(*args: Any) -> Any:
            ergebnis = echt(*args)
            schranke.wait()
            return ergebnis

        with monkeypatch.context() as m:
            m.setattr(pg_speicher, "neuer_vertrag", zusammen)
            ergebnisse = zugleich(lambda a=a: s.vertrag_unterschreiben(org, a.id, *PROBE, M, T),  # type: ignore[misc]
                                  lambda b=b: s.vertrag_unterschreiben(org, b.id, *PROBE, M, T))  # type: ignore[misc]
        gewonnen = [e for e in ergebnisse if isinstance(e, tuple)]
        verloren = [e for e in ergebnisse if isinstance(e, Gesperrt)]
        assert (len(gewonnen), len(verloren)) == (1, 1), ergebnisse
        assert str(verloren[0]) == pg_speicher.BELEGT and verloren[0].__cause__ is None
        [(vertrag, kunde)] = gewonnen
        assert s.kunden(org) == [kunde] and s.vertraege(org) == [vertrag]
        assert [e.art for e in s.verlauf(org, 2)] == ["vertrag_unterschrieben", "kunde_angelegt"]
        verlierer = b if vertrag.angebot_id == a.id else a
        zweiter, derselbe = s.vertrag_unterschreiben(org, verlierer.id, None, None, None, None, M, T)
        assert derselbe == kunde and zweiter.kunde_id == kunde.id and s.kunden(org) == [kunde]
        assert s.vertraege(org) == [zweiter, vertrag]


def test_vertrag_und_berichtigen_gleichzeitig(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                              monkeypatch: pytest.MonkeyPatch):
    """Vertrag und Berichtigen am selben Angebot zugleich (READ COMMITTED, wie der Dienst schreibt): genau
    einer gewinnt. Kommt der Vertrag zuerst, wartet das Berichtigen auf das Angebot, sieht danach den
    Vertrag und bekommt VERTRAG_SPERRT. Kommt das Berichtigen zuerst, sieht der Vertrag danach den neuen
    Stand und bekommt NUR_ANGENOMMENES. Nie steht ein Vertrag an einem Angebot, das nicht angenommen ist."""
    s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)

    def vertrag(a: Angebot) -> Callable[[], Any]:
        return lambda: s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)

    def berichtigen(a: Angebot) -> Callable[[], Any]:
        return lambda: s.angebot_berichtigen("o1", a.id, "abgelehnt", "Kunde sagt ab", M, T)

    # Der Vertrag haelt das Angebot, das Berichtigen wartet darauf.
    a = angenommenes_projekt(s, "o1", "lead-a")
    v, b = erst_haelt_einer(monkeypatch, datenbank[0], "neuer_vertrag", vertrag(a), berichtigen(a))
    assert isinstance(v, tuple) and isinstance(b, Gesperrt) and str(b) == VERTRAG_SPERRT, (v, b)
    assert s.angebot("o1", a.id) == a and [x.angebot_id for x in s.vertraege("o1")] == [a.id]
    # Das Berichtigen haelt das Angebot, der Vertrag wartet darauf.
    c = angenommenes_projekt(s, "o1", "lead-c")
    b, v = erst_haelt_einer(monkeypatch, datenbank[0], "berichtigtes_angebot", berichtigen(c), vertrag(c))
    assert isinstance(b, Angebot) and b.stand == "abgelehnt", b
    assert isinstance(v, Gesperrt) and str(v) == NUR_ANGENOMMENES, v
    assert s.angebot("o1", c.id) == b and [x.angebot_id for x in s.vertraege("o1")] == [a.id]
    assert "lead-c" not in [k.kontakt_ref for k in s.kunden("o1")]
    # Ohne Bremse, wie es kommt: immer genau einer.
    for i in range(WIEDERHOLUNGEN):
        x = angenommenes_projekt(s, "o1", f"lead-{i}")
        v, b = zugleich(vertrag(x), berichtigen(x))
        if isinstance(v, tuple):
            assert isinstance(b, Gesperrt) and str(b) == VERTRAG_SPERRT, (v, b)
        else:
            assert isinstance(b, Angebot) and isinstance(v, Gesperrt) and str(v) == NUR_ANGENOMMENES, (v, b)
    staende = {x.id: x.stand for x in s.angebote("o1")}
    assert all(staende[x.angebot_id] == "angenommen" for x in s.vertraege("o1"))
    assert len(s.vertraege("o1")) + sum(1 for x in staende.values() if x == "abgelehnt") == WIEDERHOLUNGEN + 2


@pytest.mark.parametrize("weg", ["vertrag_unterschreiben", "angebot_berichtigen"])
def test_vertrag_und_berichtigen_stellen_read_committed_selbst_ein(datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                                                   monkeypatch: pytest.MonkeyPatch, weg: str):
    """Beide lesen den Vertrag erst nach der Sperre des Angebots und brauchen dafuer READ COMMITTED.
    Stellt die Rolle des Dienstes REPEATABLE READ ein, stellen sie READ COMMITTED trotzdem selbst ein:
    Beim Lesen des Vertrags gilt es in ihrer Transaktion."""
    dienst = conninfo_to_dict(datenbank[1])
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank; geht mit ihr
        c.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} SET default_transaction_isolation = 'repeatable read'").format(
            sql.Identifier(dienst["user"]), sql.Identifier(dienst["dbname"])))
    gesehen: list[str] = []
    echt = PgSpeicher._vertrag_lesen

    def mitlesen(conn: psycopg.Connection, org: str, kennung: uuid.UUID) -> Any:
        zeile = conn.execute("show transaction_isolation").fetchone()
        assert zeile is not None
        gesehen.append(zeile[0])
        return echt(conn, org, kennung)

    with pool_fuer(datenbank[1]) as pool:
        with pool.connection() as conn:
            assert conn.execute("show transaction_isolation").fetchone() == ("repeatable read",)
        s = PgSpeicher(pool)
        s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)
        a = angenommenes_projekt(s, "o1", "lead-1")
        monkeypatch.setattr(PgSpeicher, "_vertrag_lesen", staticmethod(mitlesen))
        if weg == "vertrag_unterschreiben":
            v, _ = s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)
            assert s.vertraege("o1") == [v]
        else:
            assert s.angebot_berichtigen("o1", a.id, "abgelehnt", "Kunde sagt ab", M, T).stand == "abgelehnt"
    assert gesehen == ["read committed"]


def test_vertrag_laesst_nichts_halb(s: PgSpeicher, datenbank: tuple[pg.Dsn, pg.Dsn],  # noqa: F811
                                    monkeypatch: pytest.MonkeyPatch):
    """Scheitert der Verlauf, nachdem Kunde und Vertrag geschrieben sind, bleibt nichts davon stehen."""
    s.fassung_anlegen("o1", date(2026, 1, 1), [BERATUNG], M, T)
    a = angenommenes_projekt(s, "o1", "lead-1")
    vorher = (s.kunden("o1"), s.vertraege("o1"), s.verlauf("o1", ALLE))
    geschrieben: list[int] = []
    zaehlen = "SELECT (SELECT count(*) FROM abrechnung.kunde) + (SELECT count(*) FROM abrechnung.vertrag)"
    echt = PgSpeicher._eintragen

    def eintragen(selbst: PgSpeicher, conn: psycopg.Connection, org: str, jetzt: datetime, urheber: Urheber,
                  e: Eintrag) -> None:
        if e.art != "vertrag_unterschrieben":
            return echt(selbst, conn, org, jetzt, urheber, e)
        return kaputter_verlauf(geschrieben, zaehlen)(selbst, conn)

    with monkeypatch.context() as m:
        m.setattr(PgSpeicher, "_eintragen", eintragen)
        with pytest.raises(RuntimeError):
            s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)
    assert geschrieben == [2]
    assert (s.kunden("o1"), s.vertraege("o1"), s.verlauf("o1", ALLE)) == vorher
    with pg.verbinden(datenbank[0]) as c:
        assert c.execute("SELECT count(*) FROM abrechnung.vertrag").fetchone() == (0,)


def test_belegter_kontakt_faengt_auch_die_datenbank(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Ohne die Pruefung des Kerns haelt der Index `kunde_org_kontakt` den Sales-Kontakt eindeutig: Es
    kommt `Gesperrt` mit BELEGT (der Text fuer das gleichzeitige Anlegen), ohne Ursache, und nichts ist
    geschrieben."""
    s.kunde_anlegen("o1", "Probe GmbH", "", "", "lead-1", M, T)
    vorher = (s.kunden("o1"), s.verlauf("o1", ALLE))
    echt = pg_speicher.neuer_kunde
    monkeypatch.setattr(pg_speicher, "neuer_kunde", lambda *args: echt(*args[:5], lambda _kontakt: False))
    with pytest.raises(Gesperrt, match=f"^{re.escape(pg_speicher.BELEGT)}$") as fehler:
        s.kunde_anlegen("o1", "Probe AG", "", "", "lead-1", M, T)
    assert fehler.value.__cause__ is None and fehler.value.__suppress_context__
    assert (s.kunden("o1"), s.verlauf("o1", ALLE)) == vorher


# --- Teil D: Weitergabe an Auftraege --------------------------------------------------------------

NACHHOLER = Urheber("Weitergabe (Dienst)", "agent", "dienst:weitergabe")


def projekt_vertrag(s: PgSpeicher, org: str, kontakt: str = "lead-1") -> Vertrag:
    """Eine Preisliste (beim ersten Mal) und ein Vertrag zu einem Angebot an ein Projekt, ohne Weitergabe."""
    if not s.fassungen(org):
        s.fassung_anlegen(org, date(2026, 1, 1), [BERATUNG], M, T)
    v, _ = s.vertrag_unterschreiben(org, angenommenes_projekt(s, org, kontakt).id, *PROBE, M, T)
    return v


def arten(s: PgSpeicher, org: str) -> list[str]:
    """Die Eintraege der Weitergabe im Verlauf, neuester zuerst."""
    return [e.art for e in s.verlauf(org, ALLE) if e.art in ("vertrag_weitergegeben", "vertrag_weitergabe_abgelehnt")]


@pytest.mark.parametrize("stufe", ["read committed", "repeatable read"])
def test_weitergabe_gleichzeitig(datenbank: tuple[pg.Dsn, pg.Dsn], stufe: str):  # noqa: F811   Review Focus 1
    """Zwei tragen zugleich die Weitergabe desselben Vertrags ein (Nachholer und Knopf, oder zwei Prozesse):
    genau ein Eintrag, und beide liefern denselben Zeitpunkt. Gibt die Rolle REPEATABLE READ vor, gilt das
    auch: Die Weitergabe stellt READ COMMITTED selbst ein, sonst scheiterte der zweite an der Sperre."""
    dienst = conninfo_to_dict(datenbank[1])
    with pg.verbinden(datenbank[0]) as c:       # nur in dieser Wegwerf-Datenbank; geht mit ihr
        c.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} SET default_transaction_isolation = {}").format(
            sql.Identifier(dienst["user"]), sql.Identifier(dienst["dbname"]), sql.Literal(stufe)))
    with pool_fuer(datenbank[1]) as pool:
        with pool.connection() as conn:
            assert conn.execute("show transaction_isolation").fetchone() == (stufe,)
        s = PgSpeicher(pool)
        for i in range(WIEDERHOLUNGEN):
            org = f"o{i}"
            v = projekt_vertrag(s, org)
            eins, zwei = zugleich(
                lambda v=v, org=org: s.vertrag_weitergegeben(org, v.id, M, T + timedelta(minutes=1)),  # type: ignore[misc]
                lambda v=v, org=org: s.vertrag_weitergegeben(org, v.id, NACHHOLER,                     # type: ignore[misc]
                                                             T + timedelta(minutes=2)))
            assert isinstance(eins, Vertrag) and isinstance(zwei, Vertrag), (eins, zwei)
            assert eins == zwei and eins.weitergegeben_am in (T + timedelta(minutes=1), T + timedelta(minutes=2))
            assert s.vertraege(org) == [eins] and arten(s, org) == ["vertrag_weitergegeben"]


def test_weitergabe_und_ablehnung_gleichzeitig(s: PgSpeicher):                    # Review Focus 6
    """Weitergabe und Ablehnung desselben Vertrags zugleich: Der erste Ausgang gilt, genau ein Eintrag.
    Kommt die Weitergabe zuerst, liefert die Ablehnung den weitergegebenen Vertrag; kommt die Ablehnung
    zuerst, bekommt die Weitergabe WEITERGABE_ABGELEHNT."""
    for i in range(WIEDERHOLUNGEN):
        org = f"o{i}"
        v = projekt_vertrag(s, org)
        weiter, ab = zugleich(lambda v=v, org=org: s.vertrag_weitergegeben(org, v.id, M, T),   # type: ignore[misc]
                              lambda v=v, org=org: s.vertrag_weitergabe_abgelehnt(               # type: ignore[misc]
                                  org, v.id, "andere Nummer", NACHHOLER, T))
        assert isinstance(ab, Vertrag), ab
        if isinstance(weiter, Vertrag):
            assert ab == weiter and weiter.weitergegeben_am == T and weiter.weitergabe_abgelehnt_am is None
            assert arten(s, org) == ["vertrag_weitergegeben"]
        else:
            assert isinstance(weiter, Gesperrt) and str(weiter) == WEITERGABE_ABGELEHNT, weiter
            assert (ab.weitergegeben_am, ab.weitergabe_abgelehnt_am) == (None, T)
            assert arten(s, org) == ["vertrag_weitergabe_abgelehnt"]
        assert s.vertraege(org) == [ab]


def test_weitergabe_traegt_nur_ein_wo_noch_kein_ausgang_steht(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch):
    """Sieht ein Aufruf einen veralteten Stand ohne Ausgang, obwohl einer eingetragen ist, scheitert er nicht
    am Trigger (der jedes wertgleiche oder zweite Eintragen ablehnt): Das UPDATE traegt nur ein, wo noch kein
    Ausgang steht, trifft keine Zeile, und der Aufruf liefert den eingetragenen Stand, ohne Eintrag."""
    weiter, ab = projekt_vertrag(s, "o1"), projekt_vertrag(s, "o1", "lead-2")
    g = s.vertrag_weitergegeben("o1", weiter.id, M, T + timedelta(minutes=1))
    x = s.vertrag_weitergabe_abgelehnt("o1", ab.id, "andere Nummer", M, T + timedelta(minutes=1))
    vorher = (s.vertraege("o1"), s.verlauf("o1", ALLE))
    veraltet = {uuid.UUID(hex=weiter.id): weiter, uuid.UUID(hex=ab.id): ab}      # beide noch ohne Ausgang
    monkeypatch.setattr(PgSpeicher, "_vertrag_sperren",
                        staticmethod(lambda _conn, _org, kennung: veraltet[kennung]))
    spaeter = T + timedelta(days=1)
    assert s.vertrag_weitergegeben("o1", weiter.id, M, spaeter) == g
    assert s.vertrag_weitergabe_abgelehnt("o1", weiter.id, "zu spaet", M, spaeter) == g
    assert s.vertrag_weitergabe_abgelehnt("o1", ab.id, "noch einmal", M, spaeter) == x
    with pytest.raises(Gesperrt, match=f"^{re.escape(WEITERGABE_ABGELEHNT)}$"):
        s.vertrag_weitergegeben("o1", ab.id, M, spaeter)
    assert (s.vertraege("o1"), s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("weg,spalte", [("weitergeben", "weitergegeben_am"),
                                        ("ablehnen", "weitergabe_abgelehnt_am")])
def test_weitergabe_laesst_nichts_halb(s: PgSpeicher, monkeypatch: pytest.MonkeyPatch, weg: str, spalte: str):
    """Scheitert der Verlauf, nachdem der Ausgang eingetragen ist, bleibt der Vertrag ohne Ausgang."""
    v = projekt_vertrag(s, "o1")
    vorher = (s.vertraege("o1"), s.verlauf("o1", ALLE))
    geschrieben: list[int] = []
    zaehlen = {"weitergegeben_am": "SELECT count(*) FROM abrechnung.vertrag WHERE weitergegeben_am IS NOT NULL",
               "weitergabe_abgelehnt_am": "SELECT count(*) FROM abrechnung.vertrag"
                                          " WHERE weitergabe_abgelehnt_am IS NOT NULL"}[spalte]
    with monkeypatch.context() as m:
        m.setattr(PgSpeicher, "_eintragen", kaputter_verlauf(geschrieben, zaehlen))
        with pytest.raises(RuntimeError):
            if weg == "weitergeben":
                s.vertrag_weitergegeben("o1", v.id, M, T)
            else:
                s.vertrag_weitergabe_abgelehnt("o1", v.id, "andere Nummer", M, T)
    assert geschrieben == [1]
    assert (s.vertraege("o1"), s.verlauf("o1", ALLE)) == vorher


# --- ohne Datenbank: das SQL als Text ---------------------------------------------------------------

def test_organisationen_liest_angebot_und_vertrag_ohne_datenbank():
    """`organisationen` fragt beide Tabellen in einer Anweisung ohne Werte und sortiert selbst (wie der
    Speicher im Gedaechtnis, unabhaengig von der Sortierfolge der Datenbank). Gegen ein echtes Postgres
    prueft es test_speicher.py."""
    gesehen: list[tuple[str, tuple[object, ...]]] = []

    class Zeiger:
        def execute(self, satz: str, werte: tuple[object, ...]) -> Zeiger:
            gesehen.append((satz, tuple(werte)))
            return self

        def fetchall(self) -> list[dict[str, str]]:
            return [{"org": "vibemind"}, {"org": "acme"}, {"org": "markeb"}]

    class Verbindung:
        def cursor(self, row_factory: object = None) -> Zeiger:
            return Zeiger()

    class Pool:
        @contextmanager
        def connection(self) -> Iterator[Verbindung]:
            yield Verbindung()

    assert PgSpeicher(Pool()).organisationen() == ["acme", "markeb", "vibemind"]     # type: ignore[arg-type]
    [(satz, werte)] = gesehen
    assert " ".join(satz.split()) == ("select org from abrechnung.angebot"
                                      " union select org from abrechnung.vertrag")
    assert werte == ()

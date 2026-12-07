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
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest

from spaces.abrechnung import pg_speicher
from spaces.abrechnung.modell import Angebot, Fassung, Kunde, Paket, PaketZeile, Position, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.speicher import (
    FASSUNG_VERWORFEN,
    GESTOERT,
    Eintrag,
    Gesperrt,
    Gestoert,
    NichtGefunden,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)
from spaces.abrechnung.tests import pg
from spaces.abrechnung.tests.hilfen import pool_fuer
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
    return s.angebot_senden(org, a.id, a.version, k.version, M, jetzt)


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
        s.angebot_senden("o1", a.id, 1, 1, M, T)            # alte Version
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
                         empfaenger_anschrift="Probeweg 1")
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
        lambda: s.angebot_senden("o1", falsch_a, 1, 1, M, T),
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

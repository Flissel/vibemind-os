"""Tests fuer speicher.py, gegen beide Speicher: jeder Test laeuft im Gedaechtnis und in Postgres.

Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q. Die Art `pg` braucht
ABRECHNUNG_TEST_DSN (siehe tests/pg.py); fehlt sie, wird sie mit Grund uebersprungen.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from spaces.abrechnung.geld import euro
from spaces.abrechnung.modell import Angebot, PaketZeile, Position, Urheber
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.speicher import (
    Gesperrt,
    NichtGefunden,
    Speicher,
    SpeicherImGedaechtnis,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)
from spaces.abrechnung.tests.hilfen import pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

M = Urheber("Fenja", "mensch")
AG = Urheber("Agent", "agent")
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
E = ZeilenEingabe
ALLE = 500          # die Obergrenze des Verlaufs; so viele Eintraege hat hier kein Test


def kv(s: Speicher, org: str, a: Angebot) -> int:
    """Die Version des Kunden, wie ein Mensch sie vor dem Senden gesehen hat: der heutige Stand."""
    k = s.kunde(org, a.kunde_id)
    assert k is not None
    return k.version


@pytest.fixture(params=["gedaechtnis", "pg"])
def speicher(request: pytest.FixtureRequest) -> Iterator[Speicher]:
    """Ein leerer Speicher jeder Art. `pg` nimmt eine frische Datenbank aus `pg.datenbank` und
    verbindet sich als Dienst-Rolle."""
    if request.param == "gedaechtnis":
        yield SpeicherImGedaechtnis()
        return
    _, dienst = request.getfixturevalue("datenbank")
    with pool_fuer(dienst) as pool:
        yield PgSpeicher(pool)


@pytest.fixture
def w(speicher: Speicher) -> SimpleNamespace:
    s = speicher
    s.fassung_anlegen("o1", date(2026, 1, 1), [
        Position("beratung", "Beratung", "stunde", 12000, ""),
        Position("einrichtung", "Einrichtung", "einmalig", 90000, ""),
        Position("betrieb", "Betrieb", "monat", 15000, ""),
    ], M, T)
    kunde = s.kunde_anlegen("o1", "Beispiel GmbH", "Musterweg 1\n12345 Musterstadt", "info@beispiel.test", "", M, T)
    s.fassung_anlegen("o2", date(2026, 1, 1), [Position("beratung", "Beratung", "stunde", 11000, "")], M, T)
    fremder_kunde = s.kunde_anlegen("o2", "Fremde KG", "", "", "", M, T)
    return SimpleNamespace(s=s, kunde=kunde, fremder_kunde=fremder_kunde)


def gesendetes(w: SimpleNamespace) -> Angebot:
    """Ein Angebot ueber 2 Stunden Beratung, gespeichert und gesendet."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 30, M, T)
    return w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T)


def test_entwurf_zum_listenpreis_kopiert_name_und_preis(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 150)], 30, AG, T)
    z = a.zeilen[0]
    assert (a.stand, a.nummer, z.name, z.einzelpreis_cent, z.listenpreis_cent, z.grund) == (
        "entwurf", None, "Beratung", 12000, 12000, "")


def test_abweichung_braucht_einen_grund(w):
    with pytest.raises(Ungueltig):
        w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100, 10000)], 30, M, T)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100, 10000, "  Erstkunde ")], 30, M, T)
    assert a.zeilen[0].grund == "Erstkunde"


@pytest.mark.parametrize("zeilen,tage", [
    ([], 30),
    ([E("gibtsnicht", 100)], 30),
    ([E("beratung", 0)], 30),
    ([E("beratung", 100)], 0),
    ([E("beratung", 100)], 91),
    ([E("beratung", 100)] * 51, 30),
])
def test_falscher_entwurf_ist_ungueltig(w, zeilen, tage):
    with pytest.raises(Ungueltig):
        w.s.angebot_speichern("o1", None, None, w.kunde.id, zeilen, tage, M, T)


def test_senden_friert_ein_und_vergibt_die_nummer(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 30, M, T)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T)
    assert (g.stand, g.nummer, g.gesendet_am, g.gueltig_bis, g.empfaenger_name) == (
        "gesendet", "AN-2026-0001", T, date(2027, 1, 4), w.kunde.rechnungsname)
    w.s.kunde_aendern("o1", w.kunde.id, "Neuer Name", "", "", M, T)
    assert w.s.angebot("o1", a.id).empfaenger_name == g.empfaenger_name
    with pytest.raises(Gesperrt):
        w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T)


def test_zweimal_senden_gibt_eine_nummer_und_einen_eintrag(w):                 # Review Focus 3
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 30, M, T)
    erst = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T)
    n = len(w.s.verlauf("o1", ALLE))
    nochmal = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T + timedelta(minutes=1))
    assert nochmal == erst and len(w.s.verlauf("o1", ALLE)) == n
    b = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    assert w.s.angebot_senden("o1", b.id, b.version, kv(w.s, "o1", b), M, T).nummer == "AN-2026-0002"


def test_nummern_zaehlen_je_jahr_und_organisation(w):
    assert gesendetes(w).nummer == "AN-2026-0001"
    im_neuen_jahr = datetime(2027, 1, 10, 9, 0, tzinfo=timezone.utc)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, im_neuen_jahr)
    assert w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, im_neuen_jahr).nummer == "AN-2027-0001"
    b = w.s.angebot_speichern("o2", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T)
    assert w.s.angebot_senden("o2", b.id, b.version, kv(w.s, "o2", b), M, T).nummer == "AN-2026-0001"


def test_nummer_traegt_das_deutsche_jahr(w):                                    # Review Focus 2
    """31.12. 23:30 UTC ist in Deutschland schon der 01.01.: neues Jahr, Zaehlung ab 1."""
    assert gesendetes(w).nummer == "AN-2026-0001"
    silvester = datetime.fromisoformat("2026-12-31T23:30:00+00:00")
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, silvester)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, silvester)
    assert (g.nummer, g.gesendet_am) == ("AN-2027-0001", silvester)
    assert g.gueltig_bis == date(2027, 1, 1) + timedelta(days=30)


def test_preisliste_aendert_sich_zwischen_entwurf_und_senden(w):               # Review Focus 4
    gesendet = gesendetes(w)
    entwurf = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    w.s.fassung_anlegen("o1", date(2026, 12, 6), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    spaeter = T + timedelta(days=2)
    with pytest.raises(Ungueltig, match="Preisliste hat sich geändert"):
        w.s.angebot_senden("o1", entwurf.id, entwurf.version, kv(w.s, "o1", entwurf), M, spaeter)
    assert w.s.angebot("o1", gesendet.id).zeilen[0].einzelpreis_cent == 12000
    neu = w.s.angebot_speichern("o1", entwurf.id, entwurf.version, w.kunde.id, [E("beratung", 100)], 30, M, spaeter)
    assert neu.zeilen[0].einzelpreis_cent == 14000
    assert w.s.angebot_senden("o1", neu.id, neu.version, kv(w.s, "o1", neu), M, spaeter).stand == "gesendet"


def test_absage_braucht_grund_und_entscheidung_bleibt(w):
    a = gesendetes(w)
    with pytest.raises(Ungueltig):
        w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "  ", M, T)
    x = w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu teuer", M, T)
    n = len(w.s.verlauf("o1", ALLE))
    assert (x.stand, x.absage_grund, x.entschieden_am) == ("abgelehnt", "zu teuer", T)
    assert w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "anders", M, T) == x and len(w.s.verlauf("o1", ALLE)) == n
    with pytest.raises(Gesperrt):
        w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T)


def test_entwurf_laesst_sich_nicht_entscheiden_und_gesendetes_nicht_verwerfen(w):
    e = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(Gesperrt):
        w.s.angebot_entscheiden("o1", e.id, "angenommen", "", M, T)
    with pytest.raises(Gesperrt):
        w.s.angebot_verwerfen("o1", gesendetes(w).id, M, T)
    assert w.s.angebot_verwerfen("o1", e.id, M, T).stand == "verworfen"
    with pytest.raises(Gesperrt):
        w.s.angebot_senden("o1", e.id, e.version, kv(w.s, "o1", e), M, T)


def test_neue_fassung_muss_spaeter_gelten_und_alte_bleibt(w):
    alt = w.s.fassungen("o1")[0]
    with pytest.raises(Ungueltig):
        w.s.fassung_anlegen("o1", date(2026, 1, 1), list(alt.positionen), M, T)
    w.s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    assert w.s.fassungen("o1")[0] == alt and len(w.s.fassungen("o1")) == 2


@pytest.mark.parametrize("positionen", [
    [],
    [Position("beratung", "A", "stunde", 1, ""), Position("beratung", "B", "stunde", 2, "")],
    [Position("Beratung", "A", "stunde", 1, "")],
    [Position("beratung", "", "stunde", 1, "")],
    [Position("beratung", "A", "stunde", -1, "")],
])
def test_falsche_fassung_ist_ungueltig(w, positionen):
    with pytest.raises(Ungueltig):
        w.s.fassung_anlegen("o1", date(2027, 1, 1), positionen, M, T)


@pytest.mark.parametrize("name,mail", [
    ("", ""), ("   ", ""), ("x" * 201, ""),
    ("ok", "ohne-at"), ("ok", "a@b@c"), ("ok", "a b@c.de"), ("ok", "@c.de"),
])
def test_falscher_kunde_ist_ungueltig(w, name, mail):
    with pytest.raises(Ungueltig):
        w.s.kunde_anlegen("o1", name, "", mail, "", M, T)


def test_paket_nur_mit_bekannten_positionen(w):
    with pytest.raises(Ungueltig):
        w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("gibtsnicht", 100)], M, T)
    paket = w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("einrichtung", 100), PaketZeile("betrieb", 300)], M, T)
    assert paket.name == "Einstieg"


def test_jeder_schreibende_aufruf_haengt_genau_einen_eintrag_an(w):
    zu_verwerfen = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    n = len(w.s.verlauf("o1", ALLE))

    w.s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("einrichtung", 100)], M, T)
    k = w.s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T)
    w.s.kunde_aendern("o1", k.id, "Muster AG & Co", "", "", M, T)
    a = w.s.angebot_speichern("o1", None, None, k.id, [E("beratung", 150)], 30, AG, T)
    a = w.s.angebot_speichern("o1", a.id, a.version, k.id, [E("beratung", 200)], 30, M, T)
    w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T)
    w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu teuer", M, T)
    w.s.angebot_verwerfen("o1", zu_verwerfen.id, M, T)

    neue = list(reversed(w.s.verlauf("o1", ALLE)[: len(w.s.verlauf("o1", ALLE)) - n]))
    assert [(e.urheber, e.art, e.alt, e.neu) for e in neue] == [
        (M, "fassung_angelegt", "", "2027-01-01"),
        (M, "paket_angelegt", "", "Einstieg"),
        (M, "kunde_angelegt", "", "Muster AG"),
        (M, "kunde_geaendert", "Muster AG", "Muster AG & Co"),
        (AG, "angebot_angelegt", "", euro(18000)),
        (M, "angebot_geaendert", euro(18000), euro(24000)),
        (M, "angebot_gesendet", "entwurf", "AN-2026-0001"),
        (M, "angebot_entschieden", "gesendet", "abgelehnt: zu teuer"),
        (M, "angebot_verworfen", "entwurf", "verworfen"),
    ]


def test_fremde_organisation_sieht_und_aendert_nichts(w):                      # Review Focus 5
    a = gesendetes(w)
    assert w.s.angebot("o2", a.id) is None
    assert w.s.kunde("o2", w.kunde.id) is None
    assert w.s.verlauf("o2", ALLE) != w.s.verlauf("o1", ALLE)
    for aufruf in (
        lambda: w.s.angebot_senden("o2", a.id, a.version, 1, M, T),
        lambda: w.s.angebot_entscheiden("o2", a.id, "angenommen", "", M, T),
        lambda: w.s.kunde_aendern("o2", w.kunde.id, "x", "", "", M, T),
        lambda: w.s.angebot_speichern("o1", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T),
    ):
        with pytest.raises(NichtGefunden):
            aufruf()


def test_es_gibt_nichts_zum_loeschen_oder_aendern_des_verlaufs(speicher):
    assert not [n for n in dir(type(speicher)) if re.search("loeschen|entfernen|verlauf_", n)]


def test_abgewiesenes_senden_verbraucht_keine_nummer_und_keinen_eintrag(w):
    e = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    w.s.fassung_anlegen("o1", date(2026, 12, 6), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", e.id, e.version, kv(w.s, "o1", e), M, T + timedelta(days=2))
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    neu = w.s.angebot_speichern("o1", e.id, e.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(days=2))
    assert w.s.angebot_senden("o1", neu.id, neu.version, kv(w.s, "o1", neu), M, T + timedelta(days=2)).nummer == "AN-2026-0001"


def test_reihenfolge_der_listen(w):
    erst = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    dann = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    frueher = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T - timedelta(hours=1))
    assert [a.id for a in w.s.angebote("o1")] == [dann.id, erst.id, frueher.id]
    assert [e.bezug for e in w.s.verlauf("o1", ALLE)[:3]] == [frueher.id, dann.id, erst.id]
    w.s.kunde_anlegen("o1", "Alpha AG", "", "", "", M, T)
    assert [k.rechnungsname for k in w.s.kunden("o1")] == ["Alpha AG", "Beispiel GmbH"]


# --- Fix-Welle: Menschen-Entwurf und Version -------------------------------------------------

def test_entwurf_merkt_sich_dass_ein_mensch_ihn_gespeichert_hat(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    assert a.von_mensch_bearbeitet is False
    a = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, AG, T)
    assert a.von_mensch_bearbeitet is False
    a = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 300)], 30, M, T)
    assert a.von_mensch_bearbeitet is True
    with pytest.raises(Verboten):
        w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 400)], 30, AG, T)
    assert w.s.angebot("o1", a.id).von_mensch_bearbeitet is True
    assert w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T).von_mensch_bearbeitet is True


def test_mensch_uebernimmt_agenten_entwurf(w):
    """Unveraendert gespeichert: genau ein Eintrag `angebot_uebernommen`, keine neue Version; ein
    zweites unveraendertes Speichern schreibt nichts mehr."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(hours=1))
    assert (b.von_mensch_bearbeitet, b.version) == (True, 1)
    assert w.s.angebot("o1", a.id) == b
    neue = w.s.verlauf("o1", ALLE)[: len(w.s.verlauf("o1", ALLE)) - n]
    assert [(e.urheber, e.art, e.bezug, e.alt, e.neu) for e in neue] == [
        (M, "angebot_uebernommen", a.id, "", euro(12000))]
    assert neue[0].zeit == T + timedelta(hours=1)
    c = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(hours=2))
    assert (c, len(w.s.verlauf("o1", ALLE))) == (b, n + 1)


def test_mensch_aendert_agenten_entwurf_ohne_eintrag_uebernommen(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, M, T)
    neue = w.s.verlauf("o1", ALLE)[: len(w.s.verlauf("o1", ALLE)) - n]
    assert [e.art for e in neue] == ["angebot_geaendert"]
    assert (b.von_mensch_bearbeitet, b.version) == (True, 2)


def test_agent_aendert_keinen_menschen_entwurf_im_speicher(w):
    """Die Garantie selbst: unter dem Schloss des Speichers, nicht erst in der Schnittstelle."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 400, 10000, "Erstkunde")], 30, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Verboten, match="^Diesen Entwurf hat ein Mensch bearbeitet. Ein Agent darf ihn nicht ändern.$"):
        w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 400)], 30, AG, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    assert w.s.angebot("o1", a.id).version == 1


def test_reihenfolge_der_pruefungen_beim_menschen_entwurf(w):
    """Unbekannt, dann kein Entwurf, dann Menschen-Entwurf, dann der Inhalt."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(NichtGefunden):
        w.s.angebot_speichern("o1", "gibtsnicht", 1, w.kunde.id, [], 0, AG, T)
    with pytest.raises(Verboten):
        w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [], 0, AG, T)
    with pytest.raises(Gesperrt):
        w.s.angebot_speichern("o1", gesendetes(w).id, 1, w.kunde.id, [], 0, AG, T)


def test_version_zaehlt_jedes_speichern_das_etwas_aendert(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    assert a.version == 1
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, M, T)
    assert b.version == 2
    assert w.s.angebot_speichern("o1", a.id, b.version, w.kunde.id, [E("beratung", 200)], 14, M, T).version == 3


def test_senden_mit_alter_version_ist_gesperrt_und_aendert_nichts(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, AG, T)
    assert (a.version, b.version) == (1, 2)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match="^Der Entwurf wurde inzwischen geändert. Bitte neu laden und prüfen.$"):
        w.s.angebot_senden("o1", a.id, 1, kv(w.s, "o1", a), M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    g = w.s.angebot_senden("o1", a.id, 2, kv(w.s, "o1", a), M, T)
    assert (g.stand, g.nummer) == ("gesendet", "AN-2026-0001")
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.angebot_senden("o1", a.id, 1, kv(w.s, "o1", a), M, T) == g and len(w.s.verlauf("o1", ALLE)) == n


@pytest.mark.parametrize("version", [True, "1", 1.0, None])
def test_version_muss_eine_ganze_zahl_sein(w, version):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", a.id, version, kv(w.s, "o1", a), M, T)


# --- Fix-Welle: Fassung, Fehlertexte, Mail und unbelegte Zusagen ----------------------------

def test_fassung_hoechstens_ein_jahr_im_voraus(w):
    zu_weit = T.date() + timedelta(days=367)
    vorher = (w.s.fassungen("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig, match="^Gültig ab: höchstens ein Jahr im Voraus.$"):
        w.s.fassung_anlegen("o1", zu_weit, [Position("beratung", "Beratung", "stunde", 1, "")], M, T)
    assert (w.s.fassungen("o1"), w.s.verlauf("o1", ALLE)) == vorher
    grenze = w.s.fassung_anlegen("o1", T.date() + timedelta(days=366),
                                 [Position("beratung", "Beratung", "stunde", 1, "")], M, T)
    assert grenze.gueltig_ab == date(2027, 12, 6)


@pytest.mark.parametrize("tag", [datetime(2027, 1, 1), datetime(2027, 1, 1, tzinfo=timezone.utc), "2027-01-01"])
def test_gueltig_ab_ist_genau_ein_datum(w, tag):
    with pytest.raises(Ungueltig):
        w.s.fassung_anlegen("o1", tag, [Position("beratung", "Beratung", "stunde", 1, "")], M, T)


@pytest.mark.parametrize("aufruf", [
    lambda s: s.fassung_anlegen("o1", date(2027, 1, 1), [Position("a" * 1000, "A", "stunde", 1, "")], M, T),
    lambda s: s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "A", "x" * 1000, 1, "")], M, T),
    lambda s: s.angebot_speichern("o1", None, None, s.kunden("o1")[0].id, [E("b" * 1000, 100)], 30, M, T),
])
def test_fehlertexte_kuerzen_die_wiederholte_eingabe(w, aufruf):
    with pytest.raises(Ungueltig) as fehler:
        aufruf(w.s)
    text = str(fehler.value)
    assert "…" in text and len(text) < 80


def test_kurze_eingabe_steht_ganz_im_fehlertext(w):
    with pytest.raises(Ungueltig, match="^Unbekannte Position: 'gibtsnicht'.$"):
        w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("gibtsnicht", 100)], 30, M, T)


def test_mail_wird_getrimmt(w):
    k = w.s.kunde_anlegen("o1", "Muster AG", "", " info@muster.test ", "", M, T)
    assert k.mail == "info@muster.test"
    assert w.s.kunde_aendern("o1", k.id, "Muster AG", "", "post@muster.test\n", M, T).mail == "post@muster.test"


def test_kunde_aendern_ohne_aenderung_schreibt_keinen_eintrag(w):
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.kunde_aendern("o1", w.kunde.id, w.kunde.rechnungsname, w.kunde.anschrift, w.kunde.mail, M, T) == w.kunde
    assert len(w.s.verlauf("o1", ALLE)) == n


def test_aufruf_der_nichts_aendert_haengt_keinen_eintrag_an(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    n = len(w.s.verlauf("o1", ALLE))
    gleich = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(hours=1))
    assert (gleich, len(w.s.verlauf("o1", ALLE))) == (a, n)
    assert gleich.version == 1


def test_entscheidung_geht_auch_nach_gueltig_bis(w):
    a = gesendetes(w)
    spaeter = datetime.combine(a.gueltig_bis + timedelta(days=10), T.timetz())
    assert w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, spaeter).stand == "angenommen"


def test_anschrift_wird_beim_senden_kopiert_und_bleibt(w):
    a = gesendetes(w)
    assert a.empfaenger_anschrift == "Musterweg 1\n12345 Musterstadt"
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.rechnungsname, "Neuer Weg 2", "", M, T)
    assert w.s.angebot("o1", a.id).empfaenger_anschrift == "Musterweg 1\n12345 Musterstadt"


# --- Aufgabe 2: Versionen, Kundenstand, Verlauf mit Grenze, Urheber-Kennung ------------------

_ENTWURF_ALT = "^Der Entwurf wurde inzwischen geändert. Bitte neu laden.$"
_KUNDE_ALT = "^Der Kunde wurde inzwischen geändert. Bitte neu laden.$"


def test_speichern_mit_alter_version_ist_gesperrt(w):
    """Zwei haben Version 1 geladen; der erste speichert, der zweite wird abgewiesen."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    erster = w.s.angebot_speichern("o1", a.id, 1, w.kunde.id, [E("beratung", 200)], 30, M, T)
    assert erster.version == 2
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_ENTWURF_ALT):
        w.s.angebot_speichern("o1", a.id, 1, w.kunde.id, [E("beratung", 300)], 14, Urheber("Kollegin", "mensch"), T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    assert w.s.angebot("o1", a.id) == erster


def test_auch_unveraendertes_speichern_mit_alter_version_ist_gesperrt(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    b = w.s.angebot_speichern("o1", a.id, 1, w.kunde.id, [E("beratung", 200)], 30, AG, T)
    with pytest.raises(Gesperrt, match=_ENTWURF_ALT):
        w.s.angebot_speichern("o1", a.id, 1, w.kunde.id, [E("beratung", 200)], 30, M, T)
    assert w.s.angebot("o1", a.id) == b


@pytest.mark.parametrize("angelegt,version", [
    (False, 1), (True, None), (True, True), (True, "1"), (True, 1.0),
])
def test_version_ist_genau_beim_anlegen_none_sonst_ganze_zahl(w, angelegt, version):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_speichern("o1", a.id if angelegt else None, version, w.kunde.id, [E("beratung", 200)], 30, M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_kunde_version_zaehlt_nur_was_sich_aendert(w):
    assert w.kunde.version == 1
    assert w.s.kunde_aendern("o1", w.kunde.id, w.kunde.rechnungsname, w.kunde.anschrift, w.kunde.mail, M, T).version == 1
    assert w.s.kunde_aendern("o1", w.kunde.id, "Neuer Name", w.kunde.anschrift, w.kunde.mail, M, T).version == 2
    assert w.s.kunde_aendern("o1", w.kunde.id, "Neuer Name", w.kunde.anschrift, "", M, T).version == 3
    assert w.s.kunde("o1", w.kunde.id).version == 3


def test_senden_nach_kundenaenderung_ist_gesperrt(w):
    """Der Kunde wird nach dem Laden umbenannt: nichts festgeschrieben, keine Nummer vergeben."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    geladen = w.kunde.version
    w.s.kunde_aendern("o1", w.kunde.id, "Umbenannt GmbH", w.kunde.anschrift, w.kunde.mail, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_KUNDE_ALT):
        w.s.angebot_senden("o1", a.id, a.version, geladen, M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    g = w.s.angebot_senden("o1", a.id, a.version, 2, M, T)
    assert (g.nummer, g.empfaenger_name) == ("AN-2026-0001", "Umbenannt GmbH")


@pytest.mark.parametrize("kunde_version", [True, "1", 1.0, None])
def test_kunde_version_muss_eine_ganze_zahl_sein(w, kunde_version):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", a.id, a.version, kunde_version, M, T)


def test_gesendetes_kommt_auch_mit_alter_kunde_version_unveraendert_zurueck(w):
    g = gesendetes(w)
    w.s.kunde_aendern("o1", w.kunde.id, "Umbenannt GmbH", "", "", M, T)
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.angebot_senden("o1", g.id, g.version, 1, M, T) == g and len(w.s.verlauf("o1", ALLE)) == n


def test_verlauf_grenze(speicher):
    s = speicher
    for name in ("Eins", "Zwei", "Drei", "Vier", "Fünf"):
        s.kunde_anlegen("o1", name, "", "", "", M, T)
    assert [e.neu for e in s.verlauf("o1", 3)] == ["Fünf", "Vier", "Drei"]
    assert [e.neu for e in s.verlauf("o1", 500)] == ["Fünf", "Vier", "Drei", "Zwei", "Eins"]
    assert s.verlauf("o1", 1)[0].neu == "Fünf"
    for falsch in (0, 501, -1, True, "3", 3.0, None):
        with pytest.raises(Ungueltig):
            s.verlauf("o1", falsch)


def test_angelegt_von_am_angebot(w):
    """Steht am Angebot, auch wenn der Anlage-Eintrag nicht mehr unter den neuesten ist."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, AG, T)
    assert a.angelegt_von == AG
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, M, T)
    w.s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T)
    g = w.s.angebot_senden("o1", a.id, b.version, kv(w.s, "o1", b), M, T)
    assert "angebot_angelegt" not in [e.art for e in w.s.verlauf("o1", 2)]
    assert (b.angelegt_von, g.angelegt_von, w.s.angebot("o1", a.id).angelegt_von) == (AG, AG, AG)


def test_angelegt_von_ohne_kennung_die_kennung_steht_im_verlauf(w):
    mit = Urheber("Fenja", "mensch", "7e57" * 8)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, mit, T)
    assert a.angelegt_von == Urheber("Fenja", "mensch")
    assert a.angelegt_von is not None and a.angelegt_von.kennung == ""
    assert w.s.angebot("o1", a.id) == a
    eintrag = w.s.verlauf("o1", 1)[0]
    assert (eintrag.art, eintrag.urheber, eintrag.urheber.kennung) == ("angebot_angelegt", mit, "7e57" * 8)


# --- Aufgabe 4: was beide Speicher gleich halten muessen -------------------------------------

def test_gleichnamige_bleiben_in_der_reihenfolge_des_anlegens(w):
    """Bei gleichem Namen (ohne Gross und Klein) entscheidet die Reihenfolge des Anlegens, auch
    wenn einer danach geaendert wird."""
    namen = ["Muster AG", "muster ag", "MUSTER AG", "Muster Ag", "mUSTER aG", "Muster aG"]
    kunden = [w.s.kunde_anlegen("o1", n, "", "", "", M, T - timedelta(days=i)) for i, n in enumerate(namen)]
    w.s.kunde_aendern("o1", kunden[0].id, "Muster AG", "Neuer Weg 2", "", M, T)
    w.s.kunde_aendern("o1", kunden[2].id, "MUSTER AG", "Neuer Weg 3", "", M, T)
    assert [k.id for k in w.s.kunden("o1")] == [w.kunde.id] + [k.id for k in kunden]
    pakete = [w.s.paket_anlegen("o1", n, [PaketZeile("beratung", 100)], M, T) for n in namen]
    anfang = w.s.paket_anlegen("o1", "Anfang", [PaketZeile("einrichtung", 100)], M, T)
    assert [p.id for p in w.s.pakete("o1")] == [anfang.id] + [p.id for p in pakete]


def test_angebote_zur_selben_zeit_das_spaetere_zuerst(w):
    angebote = [w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100 + i)], 30, M, T)
                for i in range(6)]
    w.s.angebot_speichern("o1", angebote[0].id, 1, w.kunde.id, [E("beratung", 999)], 30, M, T)
    w.s.angebot_verwerfen("o1", angebote[3].id, M, T)
    assert [a.id for a in w.s.angebote("o1")] == [a.id for a in reversed(angebote)]


def test_zeitpunkte_kommen_gleich_zurueck(w):
    """Bis auf die Mikrosekunde derselbe Zeitpunkt, in UTC, wie der Dienst ihn uebergibt."""
    genau = T.replace(microsecond=123456)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, genau)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, genau + timedelta(microseconds=1))
    e = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, genau + timedelta(microseconds=2))
    f = w.s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "Beratung", "stunde", 1, "")], M, genau)
    gelesen = w.s.angebot("o1", a.id)
    assert gelesen == e and (gelesen.angelegt_am, gelesen.gesendet_am, gelesen.entschieden_am) == (
        genau, g.gesendet_am, genau + timedelta(microseconds=2))
    assert w.s.fassungen("o1")[-1] == f and w.s.verlauf("o1", 1)[0].zeit == genau
    for zeit in (gelesen.angelegt_am, gelesen.gesendet_am, gelesen.entschieden_am, w.s.fassungen("o1")[-1].angelegt_am,
                 w.s.verlauf("o1", 1)[0].zeit):
        assert zeit is not None and zeit.utcoffset() == timedelta(0)


_UNHALTBAR = ["A\x00B", "A\udc80B"]     # NUL und ein halbes Ersatzzeichen: Postgres haelt keins von beiden


@pytest.mark.parametrize("zeichen", _UNHALTBAR)
@pytest.mark.parametrize("aufruf", [
    lambda s, k, x: s.kunde_anlegen("o1", x, "", "", "", M, T),
    lambda s, k, x: s.kunde_anlegen("o1", "Muster AG", x, "", "", M, T),
    lambda s, k, x: s.kunde_anlegen("o1", "Muster AG", "", x, "", M, T),
    lambda s, k, x: s.kunde_anlegen("o1", "Muster AG", "", "", x, M, T),
    lambda s, k, x: s.kunde_aendern("o1", k.id, x, "", "", M, T),
    lambda s, k, x: s.kunde_aendern("o1", k.id, "Muster AG", "", x, M, T),
    lambda s, k, x: s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", x, "stunde", 1, "")], M, T),
    lambda s, k, x: s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "B", "stunde", 1, x)], M, T),
    lambda s, k, x: s.paket_anlegen("o1", x, [PaketZeile("beratung", 100)], M, T),
    lambda s, k, x: s.angebot_speichern("o1", None, None, k.id, [E("beratung", 100, 100, x)], 30, M, T),
])
def test_text_den_postgres_nicht_halten_kann_ist_ungueltig(w, aufruf, zeichen):
    vorher = (w.s.kunden("o1"), w.s.fassungen("o1"), w.s.pakete("o1"), w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig, match="unzulässiges Zeichen"):
        aufruf(w.s, w.kunde, zeichen)
    assert (w.s.kunden("o1"), w.s.fassungen("o1"), w.s.pakete("o1"), w.s.angebote("o1"),
            w.s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("zeichen", _UNHALTBAR)
def test_absagegrund_den_postgres_nicht_halten_kann_ist_ungueltig(w, zeichen):
    a = gesendetes(w)
    with pytest.raises(Ungueltig, match="unzulässiges Zeichen"):
        w.s.angebot_entscheiden("o1", a.id, "abgelehnt", zeichen, M, T)
    assert w.s.angebot("o1", a.id) == a


# --- Zeitpunkte in UTC, Fehler des Aufrufers ---------------------------------------------------

BERLIN = ZoneInfo("Europe/Berlin")


def _utc_genau(zeit: datetime | None) -> tuple[datetime | None, timedelta | None]:
    """Zeitpunkt und Abstand zu UTC: `==` allein vergleicht nur den Zeitpunkt, nicht die Zone."""
    return zeit, None if zeit is None else zeit.utcoffset()


def test_jetzt_in_deutscher_zeit_kommt_in_utc_zurueck(w):
    """Ein `jetzt` in Europe/Berlin: das Schreiben gibt UTC zurueck, gleich dem spaeter Gelesenen."""
    jetzt = T.astimezone(BERLIN).replace(microsecond=654321)
    assert jetzt.utcoffset() == timedelta(hours=1)
    f = w.s.fassung_anlegen("o1", date(2027, 1, 1), [Position("beratung", "Beratung", "stunde", 1, "")], M, jetzt)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, jetzt)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, jetzt)
    e = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, jetzt)
    w.s.kunde_aendern("o1", w.kunde.id, "Beispiel AG", "", "", M, jetzt)
    v = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, jetzt)
    w.s.angebot_verwerfen("o1", v.id, M, jetzt)
    w.s.kunde_anlegen("o1", "Muster AG", "", "", "", M, jetzt)
    gelesen = w.s.angebot("o1", a.id)
    assert gelesen is not None
    geschrieben = [f.angelegt_am, a.angelegt_am, g.angelegt_am, g.gesendet_am, e.entschieden_am]
    spaeter = [w.s.fassungen("o1")[-1].angelegt_am, gelesen.angelegt_am, gelesen.angelegt_am, gelesen.gesendet_am,
               gelesen.entschieden_am]
    assert [_utc_genau(z) for z in geschrieben] == [_utc_genau(z) for z in spaeter] == [(jetzt, timedelta(0))] * 5
    verlauf = w.s.verlauf("o1", 8)
    assert [_utc_genau(x.zeit) for x in verlauf] == [(jetzt, timedelta(0))] * 8
    assert g.nummer == "AN-2026-0001"       # Tag und Jahr rechnen weiter in deutscher Zeit


def _schreibende(org: str, u: Urheber, t: datetime) -> list:
    """Jede schreibende Methode einmal, mit `org`, Urheber `u` und `jetzt` `t`. Jede faende ohne den
    Fehler des Aufrufers etwas zu schreiben."""
    return [
        pytest.param(lambda s, c: s.fassung_anlegen(org, date(2027, 1, 1), [Position("beratung", "B", "stunde", 1, "")],
                                                    u, t), id="fassung_anlegen"),
        pytest.param(lambda s, c: s.paket_anlegen(org, "Paket", [PaketZeile("beratung", 100)], u, t),
                     id="paket_anlegen"),
        pytest.param(lambda s, c: s.kunde_anlegen(org, "Muster AG", "", "", "", u, t), id="kunde_anlegen"),
        pytest.param(lambda s, c: s.kunde_aendern(org, c.kunde.id, "Muster AG", "", "", u, t), id="kunde_aendern"),
        pytest.param(lambda s, c: s.angebot_speichern(org, None, None, c.kunde.id, [E("beratung", 100)], 30, u, t),
                     id="angebot_anlegen"),
        pytest.param(lambda s, c: s.angebot_speichern(org, c.entwurf.id, 1, c.kunde.id, [E("beratung", 300)], 30, u,
                                                      t), id="angebot_aendern"),
        pytest.param(lambda s, c: s.angebot_senden(org, c.entwurf.id, 1, 1, u, t), id="angebot_senden"),
        pytest.param(lambda s, c: s.angebot_entscheiden(org, c.gesendet.id, "angenommen", "", u, t),
                     id="angebot_entscheiden"),
        pytest.param(lambda s, c: s.angebot_verwerfen(org, c.entwurf.id, u, t), id="angebot_verwerfen"),
    ]


def _stand(s: Speicher, org: str) -> tuple[object, ...]:
    return (s.fassungen(org), s.pakete(org), s.kunden(org), s.angebote(org), s.verlauf(org, ALLE))


def _fehler_des_aufrufers(w: SimpleNamespace, aufruf, text: str) -> None:
    """`aufruf` scheitert mit einem `ValueError` (nicht `Ungueltig`), und in "o1" steht nichts Neues."""
    c = SimpleNamespace(kunde=w.kunde, entwurf=w.s.angebot_speichern("o1", None, None, w.kunde.id,
                                                                     [E("beratung", 200)], 30, M, T),
                        gesendet=gesendetes(w))
    vorher = _stand(w.s, "o1")
    with pytest.raises(ValueError, match=text) as info:
        aufruf(w.s, c)
    assert type(info.value) is ValueError
    assert _stand(w.s, "o1") == vorher


@pytest.mark.parametrize("aufruf", _schreibende("o1", M, T.replace(tzinfo=None)))
def test_jetzt_ohne_zone_scheitert_in_jeder_schreibenden_methode(w, aufruf):
    _fehler_des_aufrufers(w, aufruf, "Zeitzone")


@pytest.mark.parametrize("aufruf", [
    *_schreibende("o1\x00", M, T),
    *_schreibende("o1\udc80", M, T),
    *_schreibende("o1", Urheber("Fen\x00ja", "mensch"), T),
    *_schreibende("o1", Urheber("Fenja", "mensch", "k\x00"), T),
    *_schreibende("o1", Urheber("Fenja", "chef"), T),       # type: ignore[arg-type]
])
def test_organisation_und_urheber_pruefen_beide_speicher_gleich(w, aufruf):
    """Organisation und Urheber setzt der Dienst aus der Anmeldung: ein Fehler darin ist ein Fehler
    des Aufrufers (`ValueError`), keine Eingabe eines Menschen (`Ungueltig`)."""
    _fehler_des_aufrufers(w, aufruf, "Organisation|Urheber")


@pytest.mark.parametrize("lesen", [
    lambda s, org: s.fassungen(org), lambda s, org: s.pakete(org), lambda s, org: s.kunden(org),
    lambda s, org: s.kunde(org, "0" * 32), lambda s, org: s.angebote(org), lambda s, org: s.angebot(org, "0" * 32),
    lambda s, org: s.verlauf(org, 1),
])
@pytest.mark.parametrize("org", ["o1\x00", "o1\udc80", 1])
def test_lesen_mit_unzulaessiger_organisation(speicher, lesen, org):
    with pytest.raises(ValueError, match="Organisation") as info:
        lesen(speicher, org)
    assert type(info.value) is ValueError

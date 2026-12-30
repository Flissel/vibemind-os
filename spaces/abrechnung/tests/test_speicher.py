"""Tests fuer speicher.py, gegen beide Speicher: jeder Test laeuft im Gedaechtnis und in Postgres.

Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q. Die Art `pg` braucht
ABRECHNUNG_TEST_DSN (siehe tests/pg.py); fehlt sie, wird sie mit Grund uebersprungen.
"""
from __future__ import annotations

import dataclasses
import re
import uuid
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from spaces.abrechnung.geld import euro
from spaces.abrechnung.modell import Angebot, Aussteller, Fassung, PaketZeile, Position, Urheber, Vertrag
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.regeln import gueltige_fassung
from spaces.abrechnung.speicher import (
    ANGEBOT_FEHLT,
    AUSSTELLER_MAX,
    EMPFAENGER_AUS_KUNDE,
    EMPFAENGER_FEHLT,
    EMPFAENGER_GENAU_EINS,
    KONTAKT_BELEGT,
    KONTAKT_NUR_PROJEKT,
    KUNDE_STEHT_FEST,
    NUR_ANGENOMMENES,
    NUR_MENSCH_VERTRAG,
    PROJEKT_UNGUELTIG,
    RECHNUNGSNAME_FEHLT,
    STEUERNUMMER_MAX,
    VERTRAG_FEHLT,
    VERTRAG_SPERRT,
    WEITERGABE_ABGELEHNT,
    WEITERGABE_GRUND_MAX,
    WEITERGABE_NICHT_NOETIG,
    Gesperrt,
    NichtGefunden,
    Speicher,
    SpeicherImGedaechtnis,
    Ungueltig,
    Verboten,
    ZeilenEingabe,
)
from spaces.abrechnung.tests.hilfen import AU, pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.test_pg_speicher import zugleich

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
    return w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU)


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
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU)
    assert (g.stand, g.nummer, g.gesendet_am, g.gueltig_bis, g.empfaenger_name) == (
        "gesendet", "AN-2026-0001", T, date(2027, 1, 4), w.kunde.rechnungsname)
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, "Neuer Name", "", "", M, T)
    assert w.s.angebot("o1", a.id).empfaenger_name == g.empfaenger_name
    with pytest.raises(Gesperrt):
        w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T)


def test_zweimal_senden_gibt_eine_nummer_und_einen_eintrag(w):                 # Review Focus 3
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 30, M, T)
    erst = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU)
    n = len(w.s.verlauf("o1", ALLE))
    nochmal = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T + timedelta(minutes=1), aussteller=AU)
    assert nochmal == erst and len(w.s.verlauf("o1", ALLE)) == n
    b = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    assert w.s.angebot_senden("o1", b.id, b.version, kv(w.s, "o1", b), M, T, aussteller=AU).nummer == "AN-2026-0002"


def test_nummern_zaehlen_je_jahr_und_organisation(w):
    assert gesendetes(w).nummer == "AN-2026-0001"
    im_neuen_jahr = datetime(2027, 1, 10, 9, 0, tzinfo=timezone.utc)
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, im_neuen_jahr)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, im_neuen_jahr, aussteller=AU)
    assert g.nummer == "AN-2027-0001"
    b = w.s.angebot_speichern("o2", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T)
    assert w.s.angebot_senden("o2", b.id, b.version, kv(w.s, "o2", b), M, T, aussteller=AU).nummer == "AN-2026-0001"


def test_nummer_traegt_das_deutsche_jahr(w):                                    # Review Focus 2
    """31.12. 23:30 UTC ist in Deutschland schon der 01.01.: neues Jahr, Zaehlung ab 1."""
    assert gesendetes(w).nummer == "AN-2026-0001"
    silvester = datetime.fromisoformat("2026-12-31T23:30:00+00:00")
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, silvester)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, silvester, aussteller=AU)
    assert (g.nummer, g.gesendet_am) == ("AN-2027-0001", silvester)
    assert g.gueltig_bis == date(2027, 1, 1) + timedelta(days=30)


def test_preisliste_aendert_sich_zwischen_entwurf_und_senden(w):               # Review Focus 4
    gesendet = gesendetes(w)
    entwurf = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    w.s.fassung_anlegen("o1", date(2026, 12, 6), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    spaeter = T + timedelta(days=2)
    with pytest.raises(Ungueltig, match="Preisliste hat sich geändert"):
        w.s.angebot_senden("o1", entwurf.id, entwurf.version, kv(w.s, "o1", entwurf), M, spaeter, aussteller=AU)
    assert w.s.angebot("o1", gesendet.id).zeilen[0].einzelpreis_cent == 12000
    neu = w.s.angebot_speichern("o1", entwurf.id, entwurf.version, w.kunde.id, [E("beratung", 100)], 30, M, spaeter)
    assert neu.zeilen[0].einzelpreis_cent == 14000
    g = w.s.angebot_senden("o1", neu.id, neu.version, kv(w.s, "o1", neu), M, spaeter, aussteller=AU)
    assert g.stand == "gesendet"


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
        w.s.angebot_senden("o1", e.id, e.version, kv(w.s, "o1", e), M, T, aussteller=AU)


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
    p = w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("einrichtung", 100)], M, T)
    w.s.paket_ausblenden("o1", p.id, M, T)
    k = w.s.kunde_anlegen("o1", "Muster AG", "", "", "", M, T)
    w.s.kunde_aendern("o1", k.id, k.version, "Muster AG & Co", "", "", M, T)
    a = w.s.angebot_speichern("o1", None, None, k.id, [E("beratung", 150)], 30, AG, T)
    a = w.s.angebot_speichern("o1", a.id, a.version, k.id, [E("beratung", 200)], 30, M, T)
    w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU)
    w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu teuer", M, T)
    w.s.angebot_verwerfen("o1", zu_verwerfen.id, M, T)

    neue = list(reversed(w.s.verlauf("o1", ALLE)[: len(w.s.verlauf("o1", ALLE)) - n]))
    assert [(e.urheber, e.art, e.alt, e.neu) for e in neue] == [
        (M, "fassung_angelegt", "", "2027-01-01"),
        (M, "paket_angelegt", "", "Einstieg"),
        (M, "paket_ausgeblendet", "", "Einstieg"),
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
        lambda: w.s.angebot_senden("o2", a.id, a.version, 1, M, T, aussteller=AU),
        lambda: w.s.angebot_entscheiden("o2", a.id, "angenommen", "", M, T),
        lambda: w.s.kunde_aendern("o2", w.kunde.id, 1, "x", "", "", M, T),
        lambda: w.s.angebot_speichern("o1", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T),
    ):
        with pytest.raises(NichtGefunden):
            aufruf()


def test_organisationen_mit_angebot_oder_vertrag(speicher):
    """Nur wer ein Angebot hat (ein Vertrag hat immer eines), sortiert; Preisliste und Kunden allein zaehlen
    nicht, ein gescheiterter Aufruf in einer neuen Organisation auch nicht."""
    s = speicher
    assert s.organisationen() == []
    for org in ("markeb", "acme", "vibemind"):
        s.fassung_anlegen(org, date(2026, 1, 1), [Position("beratung", "Beratung", "stunde", 12000, "")], M, T)
    k = s.kunde_anlegen("vibemind", "Beispiel GmbH", "", "", "", M, T)
    s.kunde_anlegen("markeb", "Marke B GmbH", "", "", "", M, T)
    with pytest.raises(NichtGefunden):
        s.angebot_speichern("leer", None, None, k.id, [E("beratung", 100)], 30, M, T)
    assert s.organisationen() == []
    a = s.angebot_speichern("vibemind", None, None, k.id, [E("beratung", 100)], 30, M, T)
    p = s.angebot_speichern("acme", None, None, None, [E("beratung", 100)], 30, M, T, projekt_ref="probe")
    assert s.organisationen() == ["acme", "vibemind"]
    g = s.angebot_senden("vibemind", a.id, a.version, k.version, M, T, aussteller=AU)
    a = s.angebot_entscheiden("vibemind", g.id, "angenommen", "", M, T)
    s.vertrag_unterschreiben("vibemind", a.id, None, None, None, None, M, T)
    s.angebot_verwerfen("acme", p.id, M, T)                     # auch ein verworfenes ist ein Angebot
    assert s.organisationen() == ["acme", "vibemind"]


def test_es_gibt_nichts_zum_loeschen_oder_aendern_des_verlaufs(speicher):
    assert not [n for n in dir(type(speicher)) if re.search("loeschen|entfernen|verlauf_", n)]


def test_abgewiesenes_senden_verbraucht_keine_nummer_und_keinen_eintrag(w):
    e = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    w.s.fassung_anlegen("o1", date(2026, 12, 6), [Position("beratung", "Beratung", "stunde", 14000, "")], M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", e.id, e.version, kv(w.s, "o1", e), M, T + timedelta(days=2), aussteller=AU)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    neu = w.s.angebot_speichern("o1", e.id, e.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(days=2))
    g = w.s.angebot_senden("o1", neu.id, neu.version, kv(w.s, "o1", neu), M, T + timedelta(days=2), aussteller=AU)
    assert g.nummer == "AN-2026-0001"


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
        w.s.angebot_senden("o1", a.id, 1, kv(w.s, "o1", a), M, T, aussteller=AU)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    g = w.s.angebot_senden("o1", a.id, 2, kv(w.s, "o1", a), M, T, aussteller=AU)
    assert (g.stand, g.nummer) == ("gesendet", "AN-2026-0001")
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.angebot_senden("o1", a.id, 1, kv(w.s, "o1", a), M, T, aussteller=AU) == g
    assert len(w.s.verlauf("o1", ALLE)) == n


@pytest.mark.parametrize("version", [True, "1", 1.0, None])
def test_version_muss_eine_ganze_zahl_sein(w, version):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", a.id, version, kv(w.s, "o1", a), M, T, aussteller=AU)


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
    assert w.s.kunde_aendern("o1", k.id, k.version, "Muster AG", "", "post@muster.test\n", M, T).mail == "post@muster.test"


def test_kunde_aendern_ohne_aenderung_schreibt_keinen_eintrag(w):
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, w.kunde.rechnungsname, w.kunde.anschrift,
                             w.kunde.mail, M, T) == w.kunde
    assert len(w.s.verlauf("o1", ALLE)) == n


def test_aufruf_der_nichts_aendert_haengt_keinen_eintrag_an(w):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    n = len(w.s.verlauf("o1", ALLE))
    gleich = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 100)], 30, M, T + timedelta(hours=1))
    assert (gleich, len(w.s.verlauf("o1", ALLE))) == (a, n)
    assert gleich.version == 1


def test_entscheidung_geht_auch_nach_gueltig_bis(w):
    """Annehmen nach Ablauf geht nach Bestaetigung (siehe test_annehmen_nach_ablauf)."""
    a = gesendetes(w)
    spaeter = datetime.combine(a.gueltig_bis + timedelta(days=10), T.timetz())
    assert w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, spaeter, ablauf_bestaetigt=True).stand == "angenommen"


def test_anschrift_wird_beim_senden_kopiert_und_bleibt(w):
    a = gesendetes(w)
    assert a.empfaenger_anschrift == "Musterweg 1\n12345 Musterstadt"
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, w.kunde.rechnungsname, "Neuer Weg 2", "", M, T)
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
    k = w.kunde
    assert w.s.kunde_aendern("o1", k.id, 1, k.rechnungsname, k.anschrift, k.mail, M, T).version == 1
    assert w.s.kunde_aendern("o1", w.kunde.id, 1, "Neuer Name", w.kunde.anschrift, w.kunde.mail, M, T).version == 2
    assert w.s.kunde_aendern("o1", w.kunde.id, 2, "Neuer Name", w.kunde.anschrift, "", M, T).version == 3
    assert w.s.kunde("o1", w.kunde.id).version == 3


def test_senden_nach_kundenaenderung_ist_gesperrt(w):
    """Der Kunde wird nach dem Laden umbenannt: nichts festgeschrieben, keine Nummer vergeben."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    geladen = w.kunde.version
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, "Umbenannt GmbH", w.kunde.anschrift, w.kunde.mail, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_KUNDE_ALT):
        w.s.angebot_senden("o1", a.id, a.version, geladen, M, T, aussteller=AU)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    g = w.s.angebot_senden("o1", a.id, a.version, 2, M, T, aussteller=AU)
    assert (g.nummer, g.empfaenger_name) == ("AN-2026-0001", "Umbenannt GmbH")


@pytest.mark.parametrize("kunde_version", [True, "1", 1.0, None])
def test_kunde_version_muss_eine_ganze_zahl_sein(w, kunde_version):
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    with pytest.raises(Ungueltig):
        w.s.angebot_senden("o1", a.id, a.version, kunde_version, M, T, aussteller=AU)


def test_gesendetes_kommt_auch_mit_alter_kunde_version_unveraendert_zurueck(w):
    g = gesendetes(w)
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, "Umbenannt GmbH", "", "", M, T)
    n = len(w.s.verlauf("o1", ALLE))
    assert w.s.angebot_senden("o1", g.id, g.version, 1, M, T, aussteller=AU) == g and len(w.s.verlauf("o1", ALLE)) == n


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
    g = w.s.angebot_senden("o1", a.id, b.version, kv(w.s, "o1", b), M, T, aussteller=AU)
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
    w.s.kunde_aendern("o1", kunden[0].id, kunden[0].version, "Muster AG", "Neuer Weg 2", "", M, T)
    w.s.kunde_aendern("o1", kunden[2].id, kunden[2].version, "MUSTER AG", "Neuer Weg 3", "", M, T)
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
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, genau + timedelta(microseconds=1), aussteller=AU)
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
    lambda s, k, x: s.kunde_aendern("o1", k.id, k.version, x, "", "", M, T),
    lambda s, k, x: s.kunde_aendern("o1", k.id, k.version, "Muster AG", "", x, M, T),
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
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, jetzt, aussteller=AU)
    e = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, jetzt)
    w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, "Beispiel AG", "", "", M, jetzt)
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
        pytest.param(lambda s, c: s.kunde_aendern(org, c.kunde.id, c.kunde.version, "Muster AG", "", "", u, t),
                     id="kunde_aendern"),
        pytest.param(lambda s, c: s.angebot_speichern(org, None, None, c.kunde.id, [E("beratung", 100)], 30, u, t),
                     id="angebot_anlegen"),
        pytest.param(lambda s, c: s.angebot_speichern(org, c.entwurf.id, 1, c.kunde.id, [E("beratung", 300)], 30, u,
                                                      t), id="angebot_aendern"),
        pytest.param(lambda s, c: s.angebot_senden(org, c.entwurf.id, 1, 1, u, t, aussteller=AU), id="angebot_senden"),
        pytest.param(lambda s, c: s.angebot_entscheiden(org, c.gesendet.id, "angenommen", "", u, t),
                     id="angebot_entscheiden"),
        pytest.param(lambda s, c: s.angebot_verwerfen(org, c.entwurf.id, u, t), id="angebot_verwerfen"),
        pytest.param(lambda s, c: s.angebot_zurueckziehen(org, c.gesendet.id, "Kunde sagt ab", u, t),
                     id="angebot_zurueckziehen"),
        pytest.param(lambda s, c: s.angebot_berichtigen(org, c.entschieden.id, "abgelehnt", "Kunde sagt ab", u, t),
                     id="angebot_berichtigen"),
        pytest.param(lambda s, c: s.fassung_anlegen(org, c.kommend.gueltig_ab, [Position("beratung", "B", "stunde", 1,
                                                                                         "")], u, t,
                                                    ersetzt=c.kommend.id), id="fassung_ersetzen"),
        pytest.param(lambda s, c: s.paket_ausblenden(org, c.paket.id, u, t), id="paket_ausblenden"),
        pytest.param(lambda s, c: s.vertrag_unterschreiben(org, c.entschieden.id, None, None, None, None, u, t),
                     id="vertrag_unterschreiben"),
        pytest.param(lambda s, c: s.vertrag_weitergegeben(org, c.vertrag.id, u, t), id="vertrag_weitergegeben"),
        pytest.param(lambda s, c: s.vertrag_weitergabe_abgelehnt(org, c.vertrag.id, "abgelehnt", u, t),
                     id="vertrag_weitergabe_abgelehnt"),
    ]


def _stand(s: Speicher, org: str) -> tuple[object, ...]:
    return (s.fassungen(org), s.pakete(org), s.kunden(org), s.angebote(org), s.vertraege(org), s.verlauf(org, ALLE))


def _fehler_des_aufrufers(w: SimpleNamespace, aufruf, text: str) -> None:
    """`aufruf` scheitert mit einem `ValueError` (nicht `Ungueltig`), und in "o1" steht nichts Neues."""
    c = SimpleNamespace(kunde=w.kunde, entwurf=w.s.angebot_speichern("o1", None, None, w.kunde.id,
                                                                     [E("beratung", 200)], 30, M, T),
                        gesendet=gesendetes(w))
    c.entschieden = w.s.angebot_entscheiden("o1", gesendetes(w).id, "angenommen", "", M, T)
    c.kommend = w.s.fassung_anlegen("o1", date(2027, 2, 1), [Position("beratung", "B", "stunde", 1, "")], M, T)
    c.paket = w.s.paket_anlegen("o1", "Paket", [PaketZeile("beratung", 100)], M, T)
    c.vertrag, _ = w.s.vertrag_unterschreiben("o1", _angenommenes_projekt(w).id, None, None, None, None, M, T)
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
    lambda s, org: s.verlauf(org, 1), lambda s, org: s.vertraege(org),
])
@pytest.mark.parametrize("org", ["o1\x00", "o1\udc80", 1])
def test_lesen_mit_unzulaessiger_organisation(speicher, lesen, org):
    with pytest.raises(ValueError, match="Organisation") as info:
        lesen(speicher, org)
    assert type(info.value) is ValueError


# --- Zurueckziehen, Berichtigen, Annehmen nach Ablauf ----------------------------------------

def _neue_eintraege(w: SimpleNamespace, n: int) -> list[tuple[object, ...]]:
    """Die Eintraege nach den ersten `n`, aelteste zuerst, als (Urheber, Art, Bezug, alt, neu)."""
    alle = w.s.verlauf("o1", ALLE)
    return [(e.urheber, e.art, e.bezug, e.alt, e.neu) for e in reversed(alle[: len(alle) - n])]


def _im_stand(w: SimpleNamespace, stand: str) -> Angebot:
    """Ein Angebot im Stand `stand`, auf den Wegen des Speichers."""
    if stand in ("entwurf", "verworfen"):
        a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
        return a if stand == "entwurf" else w.s.angebot_verwerfen("o1", a.id, M, T)
    a = gesendetes(w)
    if stand == "gesendet":
        return a
    if stand == "zurueckgezogen":
        return w.s.angebot_zurueckziehen("o1", a.id, "Kunde sagt ab", M, T)
    return w.s.angebot_entscheiden("o1", a.id, stand, "zu teuer" if stand == "abgelehnt" else "", M, T)


def test_zurueckziehen(w):
    a = gesendetes(w)
    jetzt = (T + timedelta(hours=2)).astimezone(BERLIN).replace(microsecond=654321)
    n = len(w.s.verlauf("o1", ALLE))
    z = w.s.angebot_zurueckziehen("o1", a.id, "  Kunde hat per Mail abgesagt \n", M, jetzt)
    assert (z.stand, z.nummer, z.rueckzug_grund) == ("zurueckgezogen", a.nummer, "Kunde hat per Mail abgesagt")
    assert _utc_genau(z.zurueckgezogen_am) == (jetzt, timedelta(0))
    assert z == dataclasses.replace(a, stand="zurueckgezogen", zurueckgezogen_am=jetzt,
                                    rueckzug_grund="Kunde hat per Mail abgesagt")
    assert w.s.angebot("o1", a.id) == z
    assert _utc_genau(w.s.angebot("o1", a.id).zurueckgezogen_am) == (jetzt, timedelta(0))
    assert _neue_eintraege(w, n) == [
        (M, "angebot_zurueckgezogen", a.id, "gesendet", "zurückgezogen: Kunde hat per Mail abgesagt")]
    assert _utc_genau(w.s.verlauf("o1", 1)[0].zeit) == (jetzt, timedelta(0))

    # Ein zweites Zurueckziehen gibt es unveraendert zurueck, gleich mit welchem Grund.
    assert w.s.angebot_zurueckziehen("o1", a.id, "anders", M, T + timedelta(days=1)) == z
    assert w.s.angebot_zurueckziehen("o1", a.id, "", M, T + timedelta(days=1)) == z
    assert len(w.s.verlauf("o1", ALLE)) == n + 1

    # Danach endgueltig: kein Entscheiden, kein Berichtigen; Senden gibt es unveraendert zurueck.
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    for aufruf in (
        lambda: w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T),
        lambda: w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T, ablauf_bestaetigt=True),
        lambda: w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu teuer", M, T),
        lambda: w.s.angebot_berichtigen("o1", a.id, "angenommen", "doch", M, T),
        lambda: w.s.angebot_berichtigen("o1", a.id, "gesendet", "doch", M, T),
        lambda: w.s.angebot_verwerfen("o1", a.id, M, T),
    ):
        with pytest.raises(Gesperrt):
            aufruf()
    assert w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU) == z
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("grund", ["", "   ", "\n\t", "x" * 501, "A\x00B", "A\udc80B", None, 7])
def test_zurueckziehen_braucht_einen_grund(w, grund):
    a = gesendetes(w)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_zurueckziehen("o1", a.id, grund, M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    assert w.s.angebot_zurueckziehen("o1", a.id, "x" * 500, M, T).rueckzug_grund == "x" * 500


@pytest.mark.parametrize("stand", ["entwurf", "verworfen", "angenommen", "abgelehnt"])
def test_zurueckziehen_nur_aus_gesendet(w, stand):
    a = _im_stand(w, stand)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match="^Zurückziehen lässt sich nur ein gesendetes Angebot.$"):
        w.s.angebot_zurueckziehen("o1", a.id, "Kunde sagt ab", M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_zurueckziehen_auch_wenn_abgelaufen(w):
    a = gesendetes(w)
    spaeter = datetime.combine(a.gueltig_bis + timedelta(days=30), T.timetz())
    assert w.s.angebot_zurueckziehen("o1", a.id, "Kunde meldet sich nicht", M, spaeter).stand == "zurueckgezogen"


def test_zurueckziehen_und_berichtigen_unbekannt_oder_fremd(w):
    a = gesendetes(w)
    e = w.s.angebot_entscheiden("o1", gesendetes(w).id, "angenommen", "", M, T)
    for aufruf in (
        lambda: w.s.angebot_zurueckziehen("o1", "0" * 32, "Grund", M, T),
        lambda: w.s.angebot_zurueckziehen("o1", "gibtsnicht", "", M, T),
        lambda: w.s.angebot_zurueckziehen("o2", a.id, "Grund", M, T),
        lambda: w.s.angebot_berichtigen("o1", "0" * 32, "abgelehnt", "Grund", M, T),
        lambda: w.s.angebot_berichtigen("o1", "gibtsnicht", "xyz", "", M, T),
        lambda: w.s.angebot_berichtigen("o2", e.id, "abgelehnt", "Grund", M, T),
    ):
        with pytest.raises(NichtGefunden):
            aufruf()
    assert (w.s.angebot("o1", a.id), w.s.angebot("o1", e.id)) == (a, e)


@pytest.mark.parametrize("von,nach", [
    ("angenommen", "abgelehnt"), ("abgelehnt", "angenommen"), ("angenommen", "gesendet"), ("abgelehnt", "gesendet"),
])
def test_berichtigen(w, von, nach):
    a = _im_stand(w, von)
    spaeter = (T + timedelta(days=1)).astimezone(BERLIN)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_berichtigen("o1", a.id, nach, "  Mail vom Kunden ", M, spaeter)
    erwartet = {
        "abgelehnt": {"entschieden_am": spaeter, "absage_grund": "Mail vom Kunden"},
        "angenommen": {"entschieden_am": spaeter, "absage_grund": ""},
        "gesendet": {"entschieden_am": None, "absage_grund": ""},
    }[nach]
    assert b == dataclasses.replace(a, stand=nach, berichtigung_grund="Mail vom Kunden", **erwartet)
    assert _utc_genau(b.entschieden_am) == _utc_genau(None if nach == "gesendet" else spaeter.astimezone(timezone.utc))
    assert w.s.angebot("o1", a.id) == b
    assert _neue_eintraege(w, n) == [(M, "angebot_berichtigt", a.id, von, f"{nach}: Mail vom Kunden")]


def test_nach_aufheben_wieder_normal_entscheiden(w):
    a = _im_stand(w, "angenommen")
    g = w.s.angebot_berichtigen("o1", a.id, "gesendet", "versehentlich angenommen", M, T)
    assert (g.stand, g.entschieden_am, g.nummer) == ("gesendet", None, a.nummer)
    n = len(w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_entscheiden("o1", a.id, "abgelehnt", " ", M, T)
    x = w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu teuer", M, T + timedelta(hours=1))
    assert (x.stand, x.absage_grund, x.berichtigung_grund) == ("abgelehnt", "zu teuer", "versehentlich angenommen")
    assert _neue_eintraege(w, n) == [(M, "angebot_entschieden", a.id, "gesendet", "abgelehnt: zu teuer")]
    # Auch das laesst sich wieder berichtigen; der Grund ist dann der neueste.
    y = w.s.angebot_berichtigen("o1", a.id, "angenommen", "Kunde nimmt doch", M, T + timedelta(hours=2))
    assert (y.stand, y.absage_grund, y.berichtigung_grund) == ("angenommen", "", "Kunde nimmt doch")


def test_nach_aufheben_gilt_der_ablauf_wieder(w):
    """Aufheben braucht keine Bestaetigung; erneutes Annehmen nach Ablauf schon."""
    a = _im_stand(w, "angenommen")
    spaeter = datetime.combine(a.gueltig_bis + timedelta(days=5), T.timetz())
    w.s.angebot_berichtigen("o1", a.id, "gesendet", "versehentlich angenommen", M, spaeter)
    with pytest.raises(Gesperrt, match="abgelaufen"):
        w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, spaeter)
    assert w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, spaeter, ablauf_bestaetigt=True).stand == "angenommen"


@pytest.mark.parametrize("von,nach", [
    ("angenommen", "angenommen"), ("abgelehnt", "abgelehnt"),
    ("angenommen", "verworfen"), ("angenommen", "zurueckgezogen"), ("angenommen", "entwurf"),
    ("abgelehnt", "xyz"), ("abgelehnt", None),
])
def test_berichtigen_mit_falschem_ziel_ist_ungueltig(w, von, nach):
    a = _im_stand(w, von)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_berichtigen("o1", a.id, nach, "Mail vom Kunden", M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("grund", ["", "   ", "x" * 501, "A\x00B", "A\udc80B", None])
def test_berichtigen_braucht_einen_grund(w, grund):
    a = _im_stand(w, "angenommen")
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    for nach in ("abgelehnt", "gesendet"):
        with pytest.raises(Ungueltig):
            w.s.angebot_berichtigen("o1", a.id, nach, grund, M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("stand", ["entwurf", "verworfen", "gesendet", "zurueckgezogen"])
def test_berichtigen_nur_eine_entscheidung(w, stand):
    a = _im_stand(w, stand)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    for nach in ("angenommen", "abgelehnt", "gesendet"):
        with pytest.raises(Gesperrt, match="^Berichtigen lässt sich nur ein angenommenes oder abgelehntes Angebot.$"):
            w.s.angebot_berichtigen("o1", a.id, nach, "Mail vom Kunden", M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


@pytest.mark.parametrize("von,nach", [("angenommen", "abgelehnt"), ("angenommen", "gesendet"),
                                      ("abgelehnt", "gesendet")])
def test_berichtigen_ohne_annehmen_braucht_keine_bestaetigung_des_ablaufs(w, von, nach):
    a = _im_stand(w, von)
    spaeter = datetime.combine(a.gueltig_bis + timedelta(days=5), T.timetz())
    assert w.s.angebot_berichtigen("o1", a.id, nach, "Mail vom Kunden", M, spaeter).stand == nach


# Gueltig bis 10.01.2027: gesendet am 05.12.2026 mit 36 Tagen.
_LETZTER_TAG_SPAET = datetime.fromisoformat("2027-01-10T22:30:00+00:00")    # deutsch 10.01., 23:30
_ERSTER_TAG_DANACH = datetime.fromisoformat("2027-01-10T23:30:00+00:00")    # deutsch 11.01., 00:30
_ABGELAUFEN = "^Das Angebot ist seit dem 11.01.2027 abgelaufen. Annehmen nur nach Bestätigung.$"


def _bis_10_januar(w: SimpleNamespace) -> Angebot:
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 36, M, T)
    g = w.s.angebot_senden("o1", a.id, a.version, kv(w.s, "o1", a), M, T, aussteller=AU)
    assert g.gueltig_bis == date(2027, 1, 10)
    return g


def test_annehmen_nach_ablauf(w):                                               # Review Focus 3
    am_letzten_tag = _bis_10_januar(w)
    n = len(w.s.verlauf("o1", ALLE))
    x = w.s.angebot_entscheiden("o1", am_letzten_tag.id, "angenommen", "", M, _LETZTER_TAG_SPAET)
    assert x.stand == "angenommen"
    assert _neue_eintraege(w, n) == [(M, "angebot_entschieden", x.id, "gesendet", "angenommen")]

    a = _bis_10_januar(w)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_ABGELAUFEN):
        w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _ERSTER_TAG_DANACH)
    with pytest.raises(Gesperrt, match=_ABGELAUFEN):
        w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _ERSTER_TAG_DANACH, ablauf_bestaetigt=False)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher

    n = len(w.s.verlauf("o1", ALLE))
    y = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _ERSTER_TAG_DANACH, ablauf_bestaetigt=True)
    assert (y.stand, y.entschieden_am) == ("angenommen", _ERSTER_TAG_DANACH)
    assert _neue_eintraege(w, n) == [
        (M, "angebot_entschieden", a.id, "gesendet", "angenommen nach Ablauf (gültig bis 10.01.2027)")]
    # Schon angenommen: kommt unveraendert zurueck, auch ohne Bestaetigung.
    assert w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _ERSTER_TAG_DANACH) == y
    assert len(w.s.verlauf("o1", ALLE)) == n + 1


def test_ablehnen_nach_ablauf_ohne_bestaetigung(w):
    a = _bis_10_januar(w)
    n = len(w.s.verlauf("o1", ALLE))
    x = w.s.angebot_entscheiden("o1", a.id, "abgelehnt", "zu spät", M, _ERSTER_TAG_DANACH)
    assert (x.stand, x.absage_grund) == ("abgelehnt", "zu spät")
    assert _neue_eintraege(w, n) == [(M, "angebot_entschieden", a.id, "gesendet", "abgelehnt: zu spät")]


def test_bestaetigung_ohne_ablauf_aendert_nichts_am_eintrag(w):
    a = _bis_10_januar(w)
    n = len(w.s.verlauf("o1", ALLE))
    w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _LETZTER_TAG_SPAET, ablauf_bestaetigt=True)
    assert _neue_eintraege(w, n) == [(M, "angebot_entschieden", a.id, "gesendet", "angenommen")]


@pytest.mark.parametrize("bestaetigt", [1, 0, "ja", None])
def test_bestaetigung_ist_wahr_oder_falsch(w, bestaetigt):
    a = _bis_10_januar(w)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, _ERSTER_TAG_DANACH, ablauf_bestaetigt=bestaetigt)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


# --- Nachbesserung: Berichtigen nach „angenommen“ verlangt nach Ablauf dieselbe Bestaetigung -----

def _abgelehnt_bis_10_januar(w: SimpleNamespace, jetzt: datetime) -> Angebot:
    """Ein Angebot bis 10.01.2027, zum Zeitpunkt `jetzt` ohne Bestaetigung abgelehnt."""
    return w.s.angebot_entscheiden("o1", _bis_10_januar(w).id, "abgelehnt", "zu spät", M, jetzt)


def test_umweg_ueber_ablehnen_verlangt_die_bestaetigung(w):
    """Ablehnen nach Ablauf geht ohne Bestaetigung; danach auf angenommen berichtigen nicht."""
    a = _abgelehnt_bis_10_januar(w, _ERSTER_TAG_DANACH)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_ABGELAUFEN):
        w.s.angebot_berichtigen("o1", a.id, "angenommen", "Kunde nimmt doch", M, _ERSTER_TAG_DANACH)
    with pytest.raises(Gesperrt, match=_ABGELAUFEN):
        w.s.angebot_berichtigen("o1", a.id, "angenommen", "Kunde nimmt doch", M, _ERSTER_TAG_DANACH,
                                ablauf_bestaetigt=False)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher

    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_berichtigen("o1", a.id, "angenommen", " Kunde nimmt doch ", M, _ERSTER_TAG_DANACH,
                                ablauf_bestaetigt=True)
    assert (b.stand, b.absage_grund, b.berichtigung_grund, b.entschieden_am) == (
        "angenommen", "", "Kunde nimmt doch", _ERSTER_TAG_DANACH)
    assert w.s.angebot("o1", a.id) == b
    assert _neue_eintraege(w, n) == [
        (M, "angebot_berichtigt", a.id, "abgelehnt",
         "angenommen nach Ablauf (gültig bis 10.01.2027): Kunde nimmt doch")]


def test_berichtigen_auf_angenommen_am_letzten_gueltigen_tag_ohne_bestaetigung(w):
    a = _abgelehnt_bis_10_januar(w, T)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_berichtigen("o1", a.id, "angenommen", "Kunde nimmt doch", M, _LETZTER_TAG_SPAET)
    assert b.stand == "angenommen"
    assert _neue_eintraege(w, n) == [(M, "angebot_berichtigt", a.id, "abgelehnt", "angenommen: Kunde nimmt doch")]


def test_bestaetigung_ohne_ablauf_aendert_nichts_am_eintrag_der_berichtigung(w):
    a = _abgelehnt_bis_10_januar(w, T)
    n = len(w.s.verlauf("o1", ALLE))
    w.s.angebot_berichtigen("o1", a.id, "angenommen", "Kunde nimmt doch", M, _LETZTER_TAG_SPAET,
                            ablauf_bestaetigt=True)
    assert _neue_eintraege(w, n) == [(M, "angebot_berichtigt", a.id, "abgelehnt", "angenommen: Kunde nimmt doch")]


@pytest.mark.parametrize("nach", ["abgelehnt", "gesendet"])
def test_berichtigen_nach_ablauf_ohne_annehmen_ohne_bestaetigung(w, nach):
    a = w.s.angebot_entscheiden("o1", _bis_10_januar(w).id, "angenommen", "", M, T)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_berichtigen("o1", a.id, nach, "Mail vom Kunden", M, _ERSTER_TAG_DANACH)
    assert b.stand == nach
    assert _neue_eintraege(w, n) == [(M, "angebot_berichtigt", a.id, "angenommen", f"{nach}: Mail vom Kunden")]


@pytest.mark.parametrize("nach", ["angenommen", "gesendet"])
@pytest.mark.parametrize("bestaetigt", [1, 0, "ja", None])
def test_bestaetigung_beim_berichtigen_ist_wahr_oder_falsch(w, nach, bestaetigt):
    a = _abgelehnt_bis_10_januar(w, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig):
        w.s.angebot_berichtigen("o1", a.id, nach, "Mail vom Kunden", M, _LETZTER_TAG_SPAET,
                                ablauf_bestaetigt=bestaetigt)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_reihenfolge_beim_berichtigen_grund_vor_ablauf(w):
    """Stand (Gesperrt), dann Ziel (Ungueltig), dann Grund (Ungueltig), dann Ablauf (Gesperrt)."""
    a = _abgelehnt_bis_10_januar(w, _ERSTER_TAG_DANACH)
    with pytest.raises(Ungueltig):
        w.s.angebot_berichtigen("o1", a.id, "angenommen", "  ", M, _ERSTER_TAG_DANACH)
    with pytest.raises(Ungueltig):
        w.s.angebot_berichtigen("o1", a.id, "xyz", "  ", M, _ERSTER_TAG_DANACH)
    with pytest.raises(Gesperrt, match="^Berichtigen"):
        w.s.angebot_berichtigen("o1", _bis_10_januar(w).id, "xyz", "  ", M, _ERSTER_TAG_DANACH)



# --- Fassung ersetzen, Paket ausblenden, Kunde mit Version ------------------------------------

def _heute() -> date:
    """Der Tag, der beim Ersetzen als heute gilt: der 05.12.2026, spaeter der echte deutsche Tag. Die
    Datenbank prueft „noch nicht gueltig“ mit ihrer eigenen Uhr (now()); so liegt eine kommende
    Fassung hier auch fuer sie noch in der Zukunft."""
    return max(T.date(), datetime.now(BERLIN).date())


def _um(tag: date, stunde: int = 9, minute: int = 0, zone: tzinfo = timezone.utc) -> datetime:
    return datetime.combine(tag, time(stunde, minute), tzinfo=zone)


def _preis(cent: int) -> list[Position]:
    return [Position("beratung", "Beratung", "stunde", cent, "")]


def test_fassung_ersetzen(w):
    """Heute (05.12.2026) gilt A ab dem 01.01.2027 noch nicht: B ab demselben Tag loest A ab. A bleibt
    als verworfen stehen und gilt nie, B gilt ab dem 01.01.2027; ein Eintrag `fassung_ersetzt`."""
    heute = _heute()
    jetzt, tag = _um(heute), heute + timedelta(days=27)          # am 05.12.2026: der 01.01.2027
    erste = w.s.fassungen("o1")[0]
    a = w.s.fassung_anlegen("o1", tag, _preis(14000), M, jetzt)
    assert a.verworfen_am is None
    n = len(w.s.verlauf("o1", ALLE))
    spaeter = jetzt + timedelta(minutes=5)
    b = w.s.fassung_anlegen("o1", tag, _preis(13500), M, spaeter, ersetzt=a.id)
    assert (b.gueltig_ab, b.verworfen_am, b.positionen[0].preis_cent) == (tag, None, 13500)
    alle = w.s.fassungen("o1")
    assert [f.id for f in alle] == [erste.id, a.id, b.id]
    assert alle[1] == dataclasses.replace(a, verworfen_am=spaeter)
    assert _utc_genau(alle[1].verworfen_am) == (spaeter, timedelta(0))
    assert gueltige_fassung(alle, tag) == b and gueltige_fassung(alle, tag - timedelta(days=1)) == erste
    assert _neue_eintraege(w, n) == [(M, "fassung_ersetzt", b.id, tag.isoformat(), tag.isoformat())]
    # Ohne `ersetzt` scheitert derselbe Tag weiter.
    with pytest.raises(Ungueltig, match="^Eine neue Fassung muss nach allen vorhandenen gelten.$"):
        w.s.fassung_anlegen("o1", tag, _preis(13000), M, spaeter)


def test_ersetzende_fassung_an_anderem_tag_und_wieder_ersetzbar(w):
    """B darf vor oder nach A beginnen, solange B nach allen anderen nicht verworfenen gilt; B laesst
    sich selbst wieder ersetzen, solange es noch nicht gilt."""
    heute = _heute()
    jetzt = _um(heute)
    a = w.s.fassung_anlegen("o1", heute + timedelta(days=27), _preis(14000), M, jetzt)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.fassung_anlegen("o1", heute + timedelta(days=10), _preis(13000), M, jetzt, ersetzt=a.id)
    c = w.s.fassung_anlegen("o1", heute + timedelta(days=40), _preis(12500), M, jetzt, ersetzt=b.id)
    assert _neue_eintraege(w, n) == [
        (M, "fassung_ersetzt", b.id, a.gueltig_ab.isoformat(), b.gueltig_ab.isoformat()),
        (M, "fassung_ersetzt", c.id, b.gueltig_ab.isoformat(), c.gueltig_ab.isoformat()),
    ]
    alle = w.s.fassungen("o1")
    assert [(f.id, f.verworfen_am) for f in alle[1:]] == [(b.id, jetzt), (a.id, jetzt), (c.id, None)]
    assert gueltige_fassung(alle, heute + timedelta(days=30)) == alle[0]
    assert gueltige_fassung(alle, heute + timedelta(days=40)) == c


def test_ersetzen_nur_einer_kommenden_fassung(w):
    """Unbekannt oder fremd: NichtGefunden. Schon gueltig (auch ab heute) oder schon verworfen: Gesperrt.
    Nichts wird geschrieben."""
    heute = _heute()
    jetzt = _um(heute)
    erste = w.s.fassungen("o1")[0]
    fremde = w.s.fassungen("o2")[0]
    ab_heute = w.s.fassung_anlegen("o1", heute, _preis(14000), M, jetzt)
    a = w.s.fassung_anlegen("o1", heute + timedelta(days=27), _preis(14000), M, jetzt)
    w.s.fassung_anlegen("o1", a.gueltig_ab, _preis(13000), M, jetzt, ersetzt=a.id)
    tag = heute + timedelta(days=50)
    vorher = _stand(w.s, "o1"), _stand(w.s, "o2")
    for kennung in (uuid.uuid4().hex, fremde.id, "nicht-hex", 7):
        with pytest.raises(NichtGefunden, match="^Fassung nicht gefunden.$"):
            w.s.fassung_anlegen("o1", tag, _preis(1), M, jetzt, ersetzt=kennung)
    with pytest.raises(NichtGefunden):                     # die Kennung vor dem Inhalt
        w.s.fassung_anlegen("o1", tag, [], M, jetzt, ersetzt=uuid.uuid4().hex)
    for gilt_schon in (erste, ab_heute):
        with pytest.raises(Gesperrt, match="^Diese Fassung gilt schon und lässt sich nicht mehr ersetzen.$"):
            w.s.fassung_anlegen("o1", tag, _preis(1), M, jetzt, ersetzt=gilt_schon.id)
    with pytest.raises(Gesperrt, match="^Diese Fassung ist schon verworfen.$"):
        w.s.fassung_anlegen("o1", tag, _preis(1), M, jetzt, ersetzt=a.id)
    with pytest.raises(Gesperrt):                          # der Stand vor dem Inhalt
        w.s.fassung_anlegen("o1", tag, [], M, jetzt, ersetzt=a.id)
    assert (_stand(w.s, "o1"), _stand(w.s, "o2")) == vorher


def test_ersetzen_rechnet_mit_dem_deutschen_tag(w):
    """Eine Fassung ab morgen: um 23:59 deutscher Zeit laesst sie sich noch ersetzen; um 23:30 UTC ist in
    Deutschland schon morgen, dann gilt sie schon."""
    heute = _heute()
    morgen = heute + timedelta(days=1)
    m = w.s.fassung_anlegen("o1", morgen, _preis(14000), M, _um(heute))
    vorher = _stand(w.s, "o1")
    with pytest.raises(Gesperrt, match="^Diese Fassung gilt schon"):
        w.s.fassung_anlegen("o1", morgen + timedelta(days=1), _preis(1), M, _um(heute, 23, 30), ersetzt=m.id)
    assert _stand(w.s, "o1") == vorher
    ersatz = w.s.fassung_anlegen("o1", morgen, _preis(13000), M, _um(heute, 23, 59, BERLIN), ersetzt=m.id)
    assert gueltige_fassung(w.s.fassungen("o1"), morgen) == ersatz


def test_gleichzeitig_ersetzen(w):                                              # Review Focus 1
    """Zwei ersetzen dieselbe kommende Fassung zugleich (in Postgres ueber zwei Verbindungen): genau
    einer gewinnt, der andere bekommt Gesperrt, und nie gelten zwei Fassungen mit demselben Tag."""
    heute = _heute()
    jetzt = _um(heute)
    for i in range(10):
        tag = heute + timedelta(days=10 + i)
        a = w.s.fassung_anlegen("o1", tag, _preis(14000), M, jetzt)
        ergebnisse = zugleich(
            lambda a=a: w.s.fassung_anlegen("o1", a.gueltig_ab, _preis(13000), M, jetzt, ersetzt=a.id),
            lambda a=a: w.s.fassung_anlegen("o1", a.gueltig_ab, _preis(12500), M, jetzt, ersetzt=a.id))
        gewonnen = [e for e in ergebnisse if isinstance(e, Fassung)]
        verloren = [e for e in ergebnisse if isinstance(e, Gesperrt)]
        assert (len(gewonnen), len(verloren)) == (1, 1), ergebnisse
        assert str(verloren[0]) == "Diese Fassung ist schon verworfen."
        am_tag = [f for f in w.s.fassungen("o1") if f.gueltig_ab == tag and f.verworfen_am is None]
        assert am_tag == gewonnen
    assert len([e for e in w.s.verlauf("o1", ALLE) if e.art == "fassung_ersetzt"]) == 10


def test_paket_ausblenden(w):
    p = w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("einrichtung", 100)], M, T)
    assert p.ausgeblendet_am is None
    n = len(w.s.verlauf("o1", ALLE))
    jetzt = (T + timedelta(hours=1)).astimezone(BERLIN).replace(microsecond=654321)
    aus = w.s.paket_ausblenden("o1", p.id, M, jetzt)
    assert aus == dataclasses.replace(p, ausgeblendet_am=jetzt)
    assert _utc_genau(aus.ausgeblendet_am) == (jetzt, timedelta(0))
    assert w.s.pakete("o1") == [aus] and _utc_genau(w.s.pakete("o1")[0].ausgeblendet_am) == (jetzt, timedelta(0))
    assert _neue_eintraege(w, n) == [(M, "paket_ausgeblendet", p.id, "", "Einstieg")]
    # Ein zweites Mal: unveraendert zurueck, kein Eintrag.
    assert w.s.paket_ausblenden("o1", p.id, M, jetzt + timedelta(hours=1)) == aus
    assert len(w.s.verlauf("o1", ALLE)) == n + 1
    # Ein neues Paket mit demselben Namen bleibt sichtbar.
    neu = w.s.paket_anlegen("o1", "Einstieg", [PaketZeile("einrichtung", 200)], M, T)
    assert [(x.id, x.ausgeblendet_am) for x in w.s.pakete("o1")] == [(p.id, jetzt), (neu.id, None)]


def test_paket_ausblenden_unbekannt_oder_fremd(w):
    fremd = w.s.paket_anlegen("o2", "Fremd", [PaketZeile("beratung", 100)], M, T)
    vorher = _stand(w.s, "o1"), _stand(w.s, "o2")
    for kennung in (uuid.uuid4().hex, fremd.id, "nicht-hex", 7):
        with pytest.raises(NichtGefunden, match="^Paket nicht gefunden.$"):
            w.s.paket_ausblenden("o1", kennung, M, T)
    assert (_stand(w.s, "o1"), _stand(w.s, "o2")) == vorher


def test_kunde_aendern_prueft_version(w):
    k = w.kunde
    erst = w.s.kunde_aendern("o1", k.id, 1, "Neu GmbH", k.anschrift, k.mail, M, T)
    assert erst.version == 2
    vorher = (w.s.kunden("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Gesperrt, match=_KUNDE_ALT):
        w.s.kunde_aendern("o1", k.id, 1, "Andere GmbH", k.anschrift, k.mail, Urheber("Kollegin", "mensch"), T)
    with pytest.raises(Gesperrt, match=_KUNDE_ALT):                # auch ohne Aenderung
        w.s.kunde_aendern("o1", k.id, 1, erst.rechnungsname, erst.anschrift, erst.mail, M, T)
    with pytest.raises(Gesperrt, match=_KUNDE_ALT):                # die Version vor dem Inhalt
        w.s.kunde_aendern("o1", k.id, 3, "", k.anschrift, k.mail, M, T)
    for version in (True, "2", 2.0, None):
        with pytest.raises(Ungueltig, match="^Version muss eine ganze Zahl sein.$"):
            w.s.kunde_aendern("o1", k.id, version, "Andere GmbH", k.anschrift, k.mail, M, T)
    with pytest.raises(NichtGefunden):                             # die Kennung vor der Version
        w.s.kunde_aendern("o1", uuid.uuid4().hex, "2", "Andere GmbH", "", "", M, T)
    assert (w.s.kunden("o1"), w.s.verlauf("o1", ALLE)) == vorher
    assert w.s.kunde_aendern("o1", k.id, 2, "Andere GmbH", k.anschrift, k.mail, M, T).version == 3


# --- Teil A: Angebot an ein Projekt, Steuernummer am Kunden ---------------------------------

def _genau(text: str) -> str:
    return f"^{re.escape(text)}$"


def _projekt_entwurf(w: SimpleNamespace, urheber: Urheber = M, projekt: str = "probe-projekt",
                     kontakt: str = "lead-1") -> Angebot:
    """Ein Entwurf ueber 2 Stunden Beratung an ein Projekt, noch ohne Kunden."""
    return w.s.angebot_speichern("o1", None, None, None, [E("beratung", 200)], 30, urheber, T, projekt_ref=projekt,
                                 kontakt_ref=kontakt)


def test_entwurf_an_projekt(w):
    n = len(w.s.verlauf("o1", ALLE))
    a = _projekt_entwurf(w)
    assert (a.kunde_id, a.projekt_ref, a.kontakt_ref, a.stand, a.version) == (
        None, "probe-projekt", "lead-1", "entwurf", 1)
    assert w.s.angebote("o1") == [a] and w.s.angebot("o1", a.id) == a
    assert _neue_eintraege(w, n) == [(M, "angebot_angelegt", a.id, "", euro(24000))]
    # Auch der Agent entwirft an ein Projekt; Grenzen des Musters und des Sales-Kontakts.
    for projekt, kontakt in [("a" * 80, ""), ("0-probe", "k" * 100), ("probe", "  lead-2 ")]:
        b = _projekt_entwurf(w, AG, projekt, kontakt)
        assert (b.kunde_id, b.projekt_ref, b.kontakt_ref) == (None, projekt, kontakt.strip())
        assert w.s.angebot("o1", b.id) == b
    # Ein Angebot an einen Kunden traegt weder Projekt noch Sales-Kontakt.
    k = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    assert (k.kunde_id, k.projekt_ref, k.kontakt_ref) == (w.kunde.id, "", "")


_FALSCHER_EMPFAENGER = [
    pytest.param(True, "probe-projekt", "", EMPFAENGER_GENAU_EINS, id="kunde-und-projekt"),
    pytest.param(True, None, "", EMPFAENGER_GENAU_EINS, id="kunde-und-projekt-none"),
    pytest.param(False, "", "", EMPFAENGER_GENAU_EINS, id="keins"),
    pytest.param(False, "", "lead-1", EMPFAENGER_GENAU_EINS, id="nur-kontakt"),
    pytest.param(True, "", "lead-1", KONTAKT_NUR_PROJEKT, id="kontakt-am-kunden"),
    pytest.param(False, "Ab_c", "", PROJEKT_UNGUELTIG, id="gross-und-unterstrich"),
    pytest.param(False, "-vorne", "", PROJEKT_UNGUELTIG, id="strich-vorne"),
    pytest.param(False, "mit leer", "", PROJEKT_UNGUELTIG, id="leerzeichen"),
    pytest.param(False, " probe", "", PROJEKT_UNGUELTIG, id="nicht-getrimmt"),
    pytest.param(False, "probe\n", "", PROJEKT_UNGUELTIG, id="zeilenende"),
    pytest.param(False, "umlaut-ä", "", PROJEKT_UNGUELTIG, id="umlaut"),
    pytest.param(False, "a" * 81, "", PROJEKT_UNGUELTIG, id="zu-lang"),
    pytest.param(False, None, "", PROJEKT_UNGUELTIG, id="kein-text"),
    pytest.param(False, "probe-projekt", "k" * 101, "Kontakt: 0 bis 100 Zeichen.", id="kontakt-zu-lang"),
    pytest.param(False, "probe-projekt", "A\x00B", "Kontakt enthält ein unzulässiges Zeichen.", id="kontakt-nul"),
]


@pytest.mark.parametrize("an_kunde,projekt,kontakt,text", _FALSCHER_EMPFAENGER)
def test_entwurf_genau_eins(w, an_kunde, projekt, kontakt, text):
    """Ein Entwurf gehoert genau einem Kunden oder einem Projekt, beim Anlegen wie beim Aendern.
    Nichts wird geschrieben."""
    vorhanden = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    kunde_id = w.kunde.id if an_kunde else None
    for angebot_id, version in [(None, None), (vorhanden.id, vorhanden.version)]:
        with pytest.raises(Ungueltig, match=_genau(text)):
            w.s.angebot_speichern("o1", angebot_id, version, kunde_id, [E("beratung", 200)], 30, M, T,
                                  projekt_ref=projekt, kontakt_ref=kontakt)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_reihenfolge_der_pruefungen_beim_empfaenger(w):
    """Die Pruefungen des Empfaengers stehen dort, wo der Kunde geprueft wird: nach der Kennung des
    Angebots, vor Stand, Agent, Version und Inhalt. Kunde mit Sales-Kontakt vor unbekanntem Kunden."""
    g = gesendetes(w)
    mensch = _projekt_entwurf(w)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(NichtGefunden, match="^Angebot nicht gefunden.$"):
        w.s.angebot_speichern("o1", uuid.uuid4().hex, 1, None, [], 30, M, T)
    for angebot_id, version, urheber in [(g.id, g.version, M), (mensch.id, mensch.version, AG),
                                         (mensch.id, 99, M), (mensch.id, None, M)]:
        with pytest.raises(Ungueltig, match=_genau(EMPFAENGER_GENAU_EINS)):
            w.s.angebot_speichern("o1", angebot_id, version, w.kunde.id, [], 0, urheber, T, projekt_ref="probe")
        with pytest.raises(Ungueltig, match=_genau(PROJEKT_UNGUELTIG)):
            w.s.angebot_speichern("o1", angebot_id, version, None, [], 0, urheber, T, projekt_ref="Ab_c")
    with pytest.raises(Ungueltig, match=_genau(KONTAKT_NUR_PROJEKT)):
        w.s.angebot_speichern("o1", None, None, uuid.uuid4().hex, [], 30, M, T, kontakt_ref="lead-1")
    with pytest.raises(NichtGefunden, match="^Kunde nicht gefunden.$"):
        w.s.angebot_speichern("o1", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T)
    # Gueltiger Empfaenger, dann wie bisher: Stand, Agent, Version, Inhalt.
    with pytest.raises(Gesperrt):
        w.s.angebot_speichern("o1", g.id, g.version, None, [], 30, M, T, projekt_ref="probe")
    with pytest.raises(Verboten):
        w.s.angebot_speichern("o1", mensch.id, 99, w.kunde.id, [], 30, AG, T)
    with pytest.raises(Gesperrt):
        w.s.angebot_speichern("o1", mensch.id, 99, w.kunde.id, [], 30, M, T)
    with pytest.raises(Ungueltig, match="^Zeilen: 1 bis 50.$"):
        w.s.angebot_speichern("o1", mensch.id, mensch.version, w.kunde.id, [], 30, M, T)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_entwurf_wechselt_zu_kunde(w):
    """Solange er Entwurf ist, wechselt ein Entwurf zwischen Projekt und Kunde; jeder Wechsel ist
    eine neue Version. Ab dem Senden steht der Empfaenger fest."""
    a = _projekt_entwurf(w, AG)
    n = len(w.s.verlauf("o1", ALLE))
    b = w.s.angebot_speichern("o1", a.id, a.version, w.kunde.id, [E("beratung", 200)], 30, AG, T, projekt_ref="")
    assert (b.kunde_id, b.projekt_ref, b.kontakt_ref, b.version) == (w.kunde.id, "", "", 2)
    assert w.s.angebot("o1", a.id) == b
    c = w.s.angebot_speichern("o1", a.id, b.version, None, [E("beratung", 200)], 30, M, T,
                              projekt_ref="anderes-projekt")
    assert (c.kunde_id, c.projekt_ref, c.kontakt_ref, c.version, c.von_mensch_bearbeitet) == (
        None, "anderes-projekt", "", 3, True)
    d = w.s.angebot_speichern("o1", a.id, c.version, None, [E("beratung", 200)], 30, M, T,
                              projekt_ref="anderes-projekt", kontakt_ref="lead-2")
    assert (d.kontakt_ref, d.version) == ("lead-2", 4)
    # Nichts geaendert: keine neue Version, kein Eintrag.
    assert w.s.angebot_speichern("o1", a.id, d.version, None, [E("beratung", 200)], 30, M, T,
                                 projekt_ref="anderes-projekt", kontakt_ref="lead-2") == d
    assert _neue_eintraege(w, n) == [(u, "angebot_geaendert", a.id, euro(24000), euro(24000)) for u in (AG, M, M)]
    # Den Entwurf hat jetzt ein Mensch bearbeitet: Der Agent wechselt ihn nicht mehr.
    with pytest.raises(Verboten):
        w.s.angebot_speichern("o1", a.id, d.version, w.kunde.id, [E("beratung", 200)], 30, AG, T)
    g = w.s.angebot_senden("o1", a.id, d.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    with pytest.raises(Gesperrt, match="^Nur ein Entwurf lässt sich ändern.$"):
        w.s.angebot_speichern("o1", a.id, g.version, w.kunde.id, [E("beratung", 200)], 30, M, T)
    assert w.s.angebot("o1", a.id) == g


def test_projekt_angebot_senden(w):
    a = _projekt_entwurf(w)
    n = len(w.s.verlauf("o1", ALLE))
    g = w.s.angebot_senden("o1", a.id, a.version, None, M, T, empfaenger_name=" Probe GmbH ",
                           empfaenger_anschrift="Probeweg 1\n12345 Probestadt", aussteller=AU)
    assert (g.stand, g.nummer, g.empfaenger_name, g.empfaenger_anschrift) == (
        "gesendet", "AN-2026-0001", "Probe GmbH", "Probeweg 1\n12345 Probestadt")
    assert (g.kunde_id, g.projekt_ref, g.kontakt_ref, g.gueltig_bis) == (None, "probe-projekt", "lead-1",
                                                                       date(2027, 1, 4))
    assert w.s.angebot("o1", a.id) == g
    assert _neue_eintraege(w, n) == [(M, "angebot_gesendet", g.id, "entwurf", "AN-2026-0001")]
    # Ein zweites Mal: unveraendert zurueck, gleich mit welchen Angaben.
    assert w.s.angebot_senden("o1", a.id, a.version, 3, M, T, aussteller=AU) == g
    assert len(w.s.verlauf("o1", ALLE)) == n + 1
    # Die Anschrift darf fehlen; dann ist sie leer.
    b = _projekt_entwurf(w)
    h = w.s.angebot_senden("o1", b.id, b.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    assert (h.nummer, h.empfaenger_name, h.empfaenger_anschrift) == ("AN-2026-0002", "Probe GmbH", "")


@pytest.mark.parametrize("name,anschrift,kunde_version,text", [
    pytest.param(None, "Probeweg 1", None, EMPFAENGER_FEHLT, id="ohne-name"),
    pytest.param("", "", None, EMPFAENGER_FEHLT, id="leer"),
    pytest.param("  \n", "Probeweg 1", None, EMPFAENGER_FEHLT, id="nur-leerraum"),
    pytest.param("x" * 201, "", None, "Empfänger: 1 bis 200 Zeichen.", id="name-zu-lang"),
    pytest.param(7, "", None, "Empfänger muss ein Text sein.", id="name-kein-text"),
    pytest.param("Probe\x00 GmbH", "", None, "Empfänger enthält ein unzulässiges Zeichen.", id="name-nul"),
    pytest.param("Probe GmbH", "x" * 501, None, "Anschrift: 0 bis 500 Zeichen.", id="anschrift-zu-lang"),
    pytest.param("Probe GmbH", "A\udc80B", None, "Anschrift enthält ein unzulässiges Zeichen.",
                 id="anschrift-surrogat"),
    pytest.param("Probe GmbH", "Probeweg 1", 1, "Ein Angebot an ein Projekt hat keine Kundenversion.",
                 id="mit-kundenversion"),
])
def test_projekt_angebot_senden_braucht_den_empfaenger(w, name, anschrift, kunde_version, text):
    """Ohne gueltigen Empfaenger wird nichts festgeschrieben und keine Nummer verbraucht."""
    a = _projekt_entwurf(w)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig, match=_genau(text)):
        w.s.angebot_senden("o1", a.id, a.version, kunde_version, M, T, empfaenger_name=name,
                           empfaenger_anschrift=anschrift, aussteller=AU)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    # Die Version des Entwurfs vor dem Empfaenger.
    with pytest.raises(Gesperrt):
        w.s.angebot_senden("o1", a.id, a.version + 1, kunde_version, M, T, empfaenger_name=name,
                           empfaenger_anschrift=anschrift, aussteller=AU)
    g = w.s.angebot_senden("o1", a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    assert g.nummer == "AN-2026-0001"


@pytest.mark.parametrize("felder", [
    {"empfaenger_name": "Probe GmbH"},
    {"empfaenger_anschrift": "Probeweg 1"},
    {"empfaenger_name": "", "empfaenger_anschrift": ""},
])
def test_kunden_angebot_senden_ohne_empfaenger_felder(w, felder):
    """Ein Angebot an einen Kunden nimmt den Empfaenger aus dem Kunden; wer ihn mitgibt, bekommt
    `Ungueltig` und es wird nichts festgeschrieben."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 100)], 30, M, T)
    vorher = (w.s.angebote("o1"), w.s.verlauf("o1", ALLE))
    with pytest.raises(Ungueltig, match=_genau(EMPFAENGER_AUS_KUNDE)):
        w.s.angebot_senden("o1", a.id, a.version, w.kunde.version, M, T, **felder, aussteller=AU)
    assert (w.s.angebote("o1"), w.s.verlauf("o1", ALLE)) == vorher
    g = w.s.angebot_senden("o1", a.id, a.version, w.kunde.version, M, T, aussteller=AU)
    assert (g.nummer, g.empfaenger_name) == ("AN-2026-0001", "Beispiel GmbH")


# --- Aussteller: das Abbild beim Senden ------------------------------------------------------------

ANDERER = Aussteller("Probe GmbH", "Probeweg 1", "probe@example.org", "")
FIRMENDATEN = tuple(AUSSTELLER_MAX)


def _entwurf(w: SimpleNamespace) -> Angebot:
    return w.s.angebot_speichern("o1", None, None, w.kunde.id, [E("beratung", 200)], 30, M, T)


def _senden_mit(w: SimpleNamespace, a: Angebot, aussteller: Aussteller | None) -> Angebot:
    return w.s.angebot_senden("o1", a.id, a.version, w.kunde.version, M, T, aussteller=aussteller)


def _gelesen(w: SimpleNamespace, a: Angebot) -> list[Angebot]:
    """Das Angebot auf beiden Wegen gelesen: einzeln und in der Liste."""
    return [w.s.angebot("o1", a.id), *(x for x in w.s.angebote("o1") if x.id == a.id)]


def _ohne_abbild(w: SimpleNamespace) -> Angebot:
    """Ein gesendetes Angebot, dessen vier Spalten leer sind, wie es vor 004 entstand."""
    a = _entwurf(w)
    if isinstance(w.s, SpeicherImGedaechtnis):
        g = _senden_mit(w, a, AU)
        w.s._daten("o1").angebote[a.id] = dataclasses.replace(g, aussteller=None)
    else:
        with w.s._pool.connection() as conn:
            conn.execute("insert into abrechnung.zaehler (org, jahr, laufend) values ('o1', 2026, 1)")
            conn.execute("update abrechnung.angebot set stand = 'gesendet', nummer = 'AN-2026-0001', jahr = 2026,"
                         " laufend = 1, gesendet_am = %s, gueltig_bis = %s, empfaenger_name = 'Beispiel GmbH'"
                         " where id = %s", (T, date(2027, 1, 4), uuid.UUID(hex=a.id)))
    return w.s.angebot("o1", a.id)


def test_senden_haelt_den_aussteller_fest(w):
    a = _entwurf(w)
    assert a.aussteller is None and [x.aussteller for x in _gelesen(w, a)] == [None, None]
    g = _senden_mit(w, a, AU)
    assert g.aussteller == AU
    assert _gelesen(w, a) == [g, g]
    # Mail und Hinweis duerfen leer sein.
    b = _entwurf(w)
    assert _senden_mit(w, b, Aussteller("P", "", "", "")).aussteller == Aussteller("P", "", "", "")
    assert _gelesen(w, b)[0].aussteller == Aussteller("P", "", "", "")


def test_zweites_senden_aendert_ihn_nicht(w):                                   # Doppelklick
    g = _senden_mit(w, _entwurf(w), AU)
    n = len(w.s.verlauf("o1", ALLE))
    zu_lang = dataclasses.replace(AU, name="x" * (AUSSTELLER_MAX["name"] + 1))
    for aussteller in (ANDERER, None, zu_lang):
        assert _senden_mit(w, g, aussteller) == g
    assert _gelesen(w, g) == [g, g] and len(w.s.verlauf("o1", ALLE)) == n


def test_entscheidung_und_berichtigung_behalten_ihn(w):
    g = _senden_mit(w, _entwurf(w), AU)
    assert w.s.angebot_entscheiden("o1", g.id, "angenommen", "", M, T).aussteller == AU
    assert w.s.angebot_berichtigen("o1", g.id, "gesendet", "Versehen", M, T).aussteller == AU
    assert _senden_mit(w, g, ANDERER).aussteller == AU
    assert [x.aussteller for x in _gelesen(w, g)] == [AU, AU]
    assert w.s.angebot_zurueckziehen("o1", g.id, "Kunde sagt ab", M, T).aussteller == AU
    assert [x.aussteller for x in _gelesen(w, g)] == [AU, AU]


def test_verworfenes_angebot_hat_keinen(w):
    a = _entwurf(w)
    assert w.s.angebot_verwerfen("o1", a.id, M, T).aussteller is None
    for aussteller in (AU, None):
        with pytest.raises(Gesperrt, match="verworfenes"):
            _senden_mit(w, a, aussteller)
    assert [x.aussteller for x in _gelesen(w, a)] == [None, None]


def _abgewiesen(w: SimpleNamespace, aussteller: object, art: type[Exception], text: str) -> None:
    """Das Senden scheitert genau mit `art` und `text`, nichts aendert sich, und die naechste gelungene
    Nummer hat keine Luecke."""
    a = _entwurf(w)
    vorher = _stand(w.s, "o1")
    with pytest.raises(art) as info:
        _senden_mit(w, a, aussteller)
    assert (type(info.value), str(info.value)) == (art, text)
    assert _stand(w.s, "o1") == vorher and w.s.angebot("o1", a.id).stand == "entwurf"
    assert _senden_mit(w, a, AU).nummer == "AN-2026-0001"


@pytest.mark.parametrize("aussteller", [None, "Probe GmbH", Aussteller("Probe GmbH", None, "", "")],
                         ids=["keiner", "text", "feld fehlt"])
def test_entwurf_ohne_aussteller_ist_ein_fehler_im_dienst(w, aussteller):
    _abgewiesen(w, aussteller, ValueError, "Zum Senden fehlt der Aussteller.")


@pytest.mark.parametrize("feld", FIRMENDATEN)
def test_zu_langer_aussteller(w, feld):                                         # Review Focus 5
    zu_lang = dataclasses.replace(AU, **{feld: "x" * (AUSSTELLER_MAX[feld] + 1)})
    _abgewiesen(w, zu_lang, Ungueltig, "Die Firmendaten sind zu lang.")


def test_aussteller_bis_zur_grenze(w):
    """Gezaehlt werden Zeichen, wie in der Datenbank, nicht Bytes."""
    voll = Aussteller(**{feld: "ä" * grenze for feld, grenze in AUSSTELLER_MAX.items()})
    g = _senden_mit(w, _entwurf(w), voll)
    assert g.aussteller == voll and _gelesen(w, g) == [g, g]


@pytest.mark.parametrize("name", ["", "  ", "\n"])
def test_aussteller_ohne_namen(w, name):
    _abgewiesen(w, dataclasses.replace(AU, name=name), Ungueltig, "In den Firmendaten fehlt der Name.")


@pytest.mark.parametrize("zeichen", ["\x00", "\udc80", "\x07", "\t", "\x0b", "\x1b", "\x7f", "\x85"])
@pytest.mark.parametrize("feld", FIRMENDATEN)
def test_aussteller_mit_unzulaessigem_zeichen(w, feld, zeichen):                # Review Focus 4
    _abgewiesen(w, dataclasses.replace(AU, **{feld: f"Probe{zeichen}GmbH"}), Ungueltig,
                "Die Firmendaten enthalten ein unzulässiges Zeichen.")


@pytest.mark.parametrize("umbruch", ["\n", "\r\n", "\n\n"])
def test_zeilenumbrueche_im_aussteller_bleiben(w, umbruch):                     # Review Focus 4
    mehrzeilig = dataclasses.replace(AU, anschrift=f"Probeweg 1{umbruch}00000 Probestadt",
                                     hinweis=f"Zeile 1{umbruch}Zeile 2")
    g = _senden_mit(w, _entwurf(w), mehrzeilig)
    assert g.aussteller == mehrzeilig and _gelesen(w, g) == [g, g]


def test_altes_angebot_ohne_abbild(w):
    """Ein Angebot von vor 004 hat keinen Aussteller und bekommt auf keinem Weg einen nachgetragen."""
    g = _ohne_abbild(w)
    assert (g.stand, g.nummer, g.aussteller) == ("gesendet", "AN-2026-0001", None)
    assert _gelesen(w, g) == [g, g]
    assert _senden_mit(w, g, AU) == g
    assert w.s.angebot_entscheiden("o1", g.id, "angenommen", "", M, T).aussteller is None
    assert w.s.angebot_berichtigen("o1", g.id, "gesendet", "Versehen", M, T).aussteller is None
    assert [x.aussteller for x in _gelesen(w, g)] == [None, None]


def test_fremde_marke(w):
    g = _senden_mit(w, _entwurf(w), AU)
    assert w.s.angebot("markeb", g.id) is None and w.s.angebote("markeb") == []
    with pytest.raises(NichtGefunden):
        w.s.angebot_senden("markeb", g.id, g.version, w.kunde.version, M, T, aussteller=ANDERER)
    assert w.s.angebot("o1", g.id) == g


def test_steuernummer(w):
    assert w.kunde.steuernummer == ""
    k = w.s.kunde_anlegen("o1", "Probe GmbH", "Probeweg 1", "", "", M, T, steuernummer=" PROBE-STNR-1 ")
    assert (k.steuernummer, k.version) == ("PROBE-STNR-1", 1)
    assert w.s.kunde("o1", k.id) == k
    n = len(w.s.verlauf("o1", ALLE))
    # Nur die Steuernummer aendert sich: neue Version, ein Eintrag.
    g = w.s.kunde_aendern("o1", k.id, 1, k.rechnungsname, k.anschrift, k.mail, M, T, steuernummer="PROBE-STNR-2")
    assert (g.steuernummer, g.version) == ("PROBE-STNR-2", 2)
    assert w.s.kunde("o1", k.id) == g and w.s.kunden("o1") == [w.kunde, g]
    assert _neue_eintraege(w, n) == [(M, "kunde_geaendert", k.id, "Probe GmbH", "Probe GmbH")]
    assert w.s.kunde_aendern("o1", k.id, 2, k.rechnungsname, k.anschrift, k.mail, M, T,
                             steuernummer="PROBE-STNR-2") == g
    lang = w.s.kunde_anlegen("o1", "Lang GmbH", "", "", "", M, T, steuernummer="x" * STEUERNUMMER_MAX)
    assert lang.steuernummer == "x" * 50
    vorher = (w.s.kunden("o1"), w.s.verlauf("o1", ALLE))
    for falsch, text in [("x" * 51, "^Steuernummer: 0 bis 50 Zeichen.$"),
                         ("A\x00B", "^Steuernummer enthält ein unzulässiges Zeichen.$"),
                         (7, "^Steuernummer muss ein Text sein.$"), (None, "^Steuernummer muss ein Text sein.$")]:
        with pytest.raises(Ungueltig, match=text):
            w.s.kunde_anlegen("o1", "Probe GmbH", "", "", "", M, T, steuernummer=falsch)
        if falsch is not None:                                  # None heisst beim Aendern: behalten
            with pytest.raises(Ungueltig, match=text):
                w.s.kunde_aendern("o1", k.id, 2, k.rechnungsname, k.anschrift, k.mail, M, T, steuernummer=falsch)
    assert (w.s.kunden("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_steuernummer_bleibt_beim_aendern_ohne_angabe(w):
    """Ohne Angabe (None) bleibt die Steuernummer, wie sie ist; leer loescht sie ausdruecklich."""
    k = w.s.kunde_anlegen("o1", "Probe GmbH", "Probeweg 1", "", "", M, T, steuernummer="PROBE-STNR-1")
    n = len(w.s.verlauf("o1", ALLE))
    umbenannt = w.s.kunde_aendern("o1", k.id, 1, "Probe AG", k.anschrift, k.mail, M, T)
    assert (umbenannt.rechnungsname, umbenannt.steuernummer, umbenannt.version) == ("Probe AG", "PROBE-STNR-1", 2)
    assert w.s.kunde("o1", k.id) == umbenannt
    # Nichts geaendert und keine Steuernummer genannt: keine Version, kein Eintrag.
    assert w.s.kunde_aendern("o1", k.id, 2, "Probe AG", k.anschrift, k.mail, M, T, steuernummer=None) == umbenannt
    geleert = w.s.kunde_aendern("o1", k.id, 2, "Probe AG", k.anschrift, k.mail, M, T, steuernummer="")
    assert (geleert.steuernummer, geleert.version) == ("", 3)
    assert w.s.kunde("o1", k.id) == geleert
    assert _neue_eintraege(w, n) == [(M, "kunde_geaendert", k.id, "Probe GmbH", "Probe AG"),
                                     (M, "kunde_geaendert", k.id, "Probe AG", "Probe AG")]


# --- Teil A: Vertrag unterschrieben -----------------------------------------------------------

MIT_KENNUNG = Urheber("Fenja", "mensch", "0123456789abcdef0123456789abcdef")
PROBE = ("Probe GmbH", "Probeweg 1", "probe@example.org", "DE000000000")
OHNE_DATEN = (None, None, None, None)
# Rechnungsdaten, von denen jede einzelne zu viel ist, wenn der Kunde schon feststeht.
_EINZELNE_DATEN = [("Probe GmbH", None, None, None), (None, "Probeweg 1", None, None),
                   (None, None, "probe@example.org", None), (None, None, None, "DE000000000"),
                   ("", None, None, None), (None, "", "", "")]


def _angenommenes_projekt(w: SimpleNamespace, kontakt: str = "lead-1") -> Angebot:
    """Ein Angebot an ein Projekt mit dem Sales-Kontakt `kontakt`, gesendet und angenommen."""
    a = _projekt_entwurf(w, kontakt=kontakt)
    w.s.angebot_senden("o1", a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    return w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T)


def _angenommen_an_kunden(w: SimpleNamespace) -> Angebot:
    return w.s.angebot_entscheiden("o1", gesendetes(w).id, "angenommen", "", M, T)


def test_vertrag_neuer_kunde(w):
    """Ohne festen Kunden legt der Vertrag einen an, mit dem Sales-Kontakt des Angebots. Der Vertrag
    zeigt auf Angebot und Kunde; das Angebot bleibt, wie es ist (auch ohne Kunden)."""
    w.s.kunde_anlegen("o2", "Fremde Probe KG", "", "", "lead-1", M, T)         # andere Organisation zaehlt nicht
    a = _angenommenes_projekt(w)
    n = len(w.s.verlauf("o1", ALLE))
    jetzt = (T + timedelta(hours=3)).astimezone(BERLIN).replace(microsecond=654321)
    v, k = w.s.vertrag_unterschreiben("o1", a.id, " Probe GmbH ", "Probeweg 1", "probe@example.org", "DE000000000",
                                      MIT_KENNUNG, jetzt)
    assert re.fullmatch(r"[0-9a-f]{32}", k.id) and re.fullmatch(r"[0-9a-f]{32}", v.id)
    assert (k.rechnungsname, k.anschrift, k.mail, k.steuernummer, k.kontakt_ref, k.version) == (
        *PROBE, "lead-1", 1)
    assert (v.angebot_id, v.kunde_id, v.unterschrieben_von) == (a.id, k.id, M)
    assert _utc_genau(v.unterschrieben_am) == (jetzt, timedelta(0))
    assert w.s.kunde("o1", k.id) == k and w.s.kunden("o1") == [w.kunde, k]
    assert w.s.vertraege("o1") == [v] and w.s.vertraege("o2") == []
    assert _utc_genau(w.s.vertraege("o1")[0].unterschrieben_am) == (jetzt, timedelta(0))
    assert w.s.angebot("o1", a.id) == a and a.kunde_id is None
    assert _neue_eintraege(w, n) == [(MIT_KENNUNG, "kunde_angelegt", k.id, "", "Probe GmbH"),
                                     (MIT_KENNUNG, "vertrag_unterschrieben", v.id, a.nummer, "Probe GmbH")]
    # Ohne Angabe kommt die Anschrift aus dem Angebot (hier leer), Mail und Steuernummer sind leer.
    b = _angenommenes_projekt(w, "lead-2")
    v2, k2 = w.s.vertrag_unterschreiben("o1", b.id, "Probe AG", None, None, None, M, T)
    assert (k2.rechnungsname, k2.anschrift, k2.mail, k2.steuernummer, k2.kontakt_ref) == (
        "Probe AG", "", "", "", "lead-2")
    # Ohne Sales-Kontakt gibt es keinen festen Kunden: Jeder Vertrag legt einen neuen an.
    c = _angenommenes_projekt(w, "")
    v3, k3 = w.s.vertrag_unterschreiben("o1", c.id, "Probe GmbH", None, None, None, M, T)
    assert k3.kontakt_ref == "" and k3.id not in (k.id, k2.id)
    assert w.s.vertraege("o1") == [v, v3, v2]          # neuester zuerst: v um 12 Uhr, v3 nach v2 um 9 Uhr


def test_vertraege_neuester_zuerst(w):
    """Nach dem Zeitpunkt der Unterschrift, bei gleichem Zeitpunkt der zuletzt eingetragene zuerst."""
    a, b, c = (_angenommenes_projekt(w, f"lead-{i}") for i in range(3))
    va, _ = w.s.vertrag_unterschreiben("o1", a.id, "Probe A", None, None, None, M, T + timedelta(hours=2))
    vb, _ = w.s.vertrag_unterschreiben("o1", b.id, "Probe B", None, None, None, M, T)
    vc, _ = w.s.vertrag_unterschreiben("o1", c.id, "Probe C", None, None, None, M, T)
    assert w.s.vertraege("o1") == [va, vc, vb]


def test_vertrag_vorhandener_kunde_ueber_kontakt(w):
    """Gibt es in der Organisation schon einen Kunden mit dem Sales-Kontakt des Angebots, nutzt der
    Vertrag ihn; Rechnungsdaten duerfen dann nicht mitkommen."""
    vorhanden = w.s.kunde_anlegen("o1", "Probe GmbH", "Probeweg 1", "", "lead-1", M, T)
    a = _angenommenes_projekt(w)
    vorher = _stand(w.s, "o1")
    for daten in [PROBE, *_EINZELNE_DATEN]:
        with pytest.raises(Ungueltig, match=_genau(KUNDE_STEHT_FEST)):
            w.s.vertrag_unterschreiben("o1", a.id, *daten, M, T)
    assert _stand(w.s, "o1") == vorher
    n = len(w.s.verlauf("o1", ALLE))
    v, k = w.s.vertrag_unterschreiben("o1", a.id, *OHNE_DATEN, M, T)
    assert k == vorhanden and v.kunde_id == vorhanden.id and v.angebot_id == a.id
    assert w.s.kunden("o1") == [w.kunde, vorhanden] and w.s.vertraege("o1") == [v]
    assert _neue_eintraege(w, n) == [(M, "vertrag_unterschrieben", v.id, a.nummer, "Probe GmbH")]


def test_vertrag_angebot_an_kunden(w):
    """Ein Angebot an einen Kunden nutzt diesen Kunden, mit seinem heutigen Rechnungsnamen."""
    a = _angenommen_an_kunden(w)
    geaendert = w.s.kunde_aendern("o1", w.kunde.id, w.kunde.version, "Beispiel AG", "", "", M, T)
    vorher = _stand(w.s, "o1")
    for daten in [PROBE, *_EINZELNE_DATEN]:
        with pytest.raises(Ungueltig, match=_genau(KUNDE_STEHT_FEST)):
            w.s.vertrag_unterschreiben("o1", a.id, *daten, M, T)
    assert _stand(w.s, "o1") == vorher
    n = len(w.s.verlauf("o1", ALLE))
    v, k = w.s.vertrag_unterschreiben("o1", a.id, *OHNE_DATEN, M, T)
    assert k == geaendert and (v.angebot_id, v.kunde_id) == (a.id, w.kunde.id)
    assert w.s.kunden("o1") == [geaendert] and w.s.angebot("o1", a.id) == a
    assert _neue_eintraege(w, n) == [(M, "vertrag_unterschrieben", v.id, a.nummer, "Beispiel AG")]


@pytest.mark.parametrize("name", ["", "  ", "\n\t"])
def test_vertrag_ohne_rechnungsname(w, name):
    """Ohne festen Kunden ist ein ausdruecklich leerer Rechnungsname ein Fehler, mit und ohne
    Sales-Kontakt; der Empfaenger des Angebots springt dann nicht ein."""
    for kontakt in ("lead-1", ""):
        a = _angenommenes_projekt(w, kontakt)
        vorher = _stand(w.s, "o1")
        with pytest.raises(Ungueltig, match=_genau(RECHNUNGSNAME_FEHLT)):
            w.s.vertrag_unterschreiben("o1", a.id, name, "Probeweg 1", "probe@example.org", "DE000000000", M, T)
        assert _stand(w.s, "o1") == vorher


def _angenommen_mit_empfaenger(w: SimpleNamespace, kontakt: str, name: str, anschrift: str) -> Angebot:
    a = _projekt_entwurf(w, kontakt=kontakt)
    w.s.angebot_senden("o1", a.id, a.version, None, M, T, empfaenger_name=name, empfaenger_anschrift=anschrift,
                       aussteller=AU)
    return w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T)


def test_vertrag_nimmt_die_rechnungsdaten_aus_dem_angebot(w):
    """Ohne festen Kunden entsteht der Kunde aus dem festgeschriebenen Empfaenger des Angebots: Was der
    Mensch nicht angibt (None), kommt von dort (Name und Anschrift) oder bleibt leer (Mail und
    Steuernummer). Was er angibt, gilt."""
    anschrift = "Empfängerweg 1\n00000 Probestadt"
    a = _angenommen_mit_empfaenger(w, "lead-1", "Empfänger GmbH", anschrift)
    assert (a.empfaenger_name, a.empfaenger_anschrift) == ("Empfänger GmbH", anschrift)
    n = len(w.s.verlauf("o1", ALLE))
    v, k = w.s.vertrag_unterschreiben("o1", a.id, *OHNE_DATEN, M, T)
    assert (k.rechnungsname, k.anschrift, k.mail, k.steuernummer, k.kontakt_ref, k.version) == (
        "Empfänger GmbH", anschrift, "", "", "lead-1", 1)
    assert (v.angebot_id, v.kunde_id) == (a.id, k.id) and w.s.kunde("o1", k.id) == k
    assert w.s.angebot("o1", a.id) == a
    assert _neue_eintraege(w, n) == [(M, "kunde_angelegt", k.id, "", "Empfänger GmbH"),
                                     (M, "vertrag_unterschrieben", v.id, a.nummer, "Empfänger GmbH")]
    # Ohne Sales-Kontakt ebenso.
    b = _angenommen_mit_empfaenger(w, "", "Ohne Kontakt GmbH", "")
    _, kb = w.s.vertrag_unterschreiben("o1", b.id, *OHNE_DATEN, M, T)
    assert (kb.rechnungsname, kb.anschrift, kb.kontakt_ref) == ("Ohne Kontakt GmbH", "", "")
    # Angegebenes gilt, der Rest kommt aus dem Angebot; eine leere Anschrift bleibt leer.
    c = _angenommen_mit_empfaenger(w, "lead-2", "Empfänger GmbH", anschrift)
    _, kc = w.s.vertrag_unterschreiben("o1", c.id, None, "", "rechnung@example.org", "DE000000000", M, T)
    assert (kc.rechnungsname, kc.anschrift, kc.mail, kc.steuernummer) == (
        "Empfänger GmbH", "", "rechnung@example.org", "DE000000000")
    d = _angenommen_mit_empfaenger(w, "lead-3", "Empfänger GmbH", anschrift)
    _, kd = w.s.vertrag_unterschreiben("o1", d.id, " Rechnung AG ", None, None, None, M, T)
    assert (kd.rechnungsname, kd.anschrift) == ("Rechnung AG", anschrift)
    # Mit festem Kunden (derselbe Sales-Kontakt) bleibt es dabei: keine Daten, der Kunde kommt wieder.
    e = _angenommen_mit_empfaenger(w, "lead-1", "Anderer Empfänger GmbH", "")
    _, ke = w.s.vertrag_unterschreiben("o1", e.id, *OHNE_DATEN, M, T)
    assert ke == k


@pytest.mark.parametrize("stand", ["entwurf", "verworfen", "gesendet", "abgelehnt", "zurueckgezogen"])
def test_vertrag_nur_angenommen(w, stand):
    """Nur ein angenommenes Angebot bekommt einen Vertrag. Der Stand kommt vor den Rechnungsdaten
    (hier stehen sie zu einem Kunden zu viel da)."""
    a = _im_stand(w, stand)
    vorher = _stand(w.s, "o1")
    for daten in (PROBE, OHNE_DATEN):
        with pytest.raises(Gesperrt, match=_genau(NUR_ANGENOMMENES)):
            w.s.vertrag_unterschreiben("o1", a.id, *daten, M, T)
    assert _stand(w.s, "o1") == vorher


def test_vertrag_unbekanntes_angebot(w):
    fremd = w.s.angebot_speichern("o2", None, None, w.fremder_kunde.id, [E("beratung", 100)], 30, M, T)
    vorher = _stand(w.s, "o1"), _stand(w.s, "o2")
    for kennung in (uuid.uuid4().hex, fremd.id, "nicht-hex", 7):
        with pytest.raises(NichtGefunden, match=_genau(ANGEBOT_FEHLT)):
            w.s.vertrag_unterschreiben("o1", kennung, *PROBE, M, T)
    # Der Aufruf vor der Kennung: ein Fehler des Aufrufers, kein Ungueltig.
    with pytest.raises(ValueError, match="Zeitzone") as info:
        w.s.vertrag_unterschreiben("o1", uuid.uuid4().hex, *PROBE, M, T.replace(tzinfo=None))
    assert type(info.value) is ValueError
    assert (_stand(w.s, "o1"), _stand(w.s, "o2")) == vorher


def test_vertrag_nur_ein_mensch(w):
    """Einen Vertrag traegt nur ein Mensch ein (die Datenbank nimmt nur `mensch` an). Den Agenten weist
    schon der Kern ab, gleich um welches Angebot es geht."""
    a = _angenommenes_projekt(w)
    vorher = _stand(w.s, "o1")
    for kennung in (a.id, uuid.uuid4().hex):
        with pytest.raises(Verboten, match=_genau(NUR_MENSCH_VERTRAG)):
            w.s.vertrag_unterschreiben("o1", kennung, *PROBE, AG, T)
    assert _stand(w.s, "o1") == vorher


def test_vertrag_zweimal(w):
    """Der zweite Aufruf liefert denselben Vertrag und den Kunden, gleich mit welchen Daten, und
    schreibt nichts."""
    a = _angenommenes_projekt(w)
    v, k = w.s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)
    vorher = _stand(w.s, "o1")
    for daten in (("Andere GmbH", "Anderswo 2", "", ""), OHNE_DATEN, ("", None, None, "x" * 51)):
        assert w.s.vertrag_unterschreiben("o1", a.id, *daten, M, T + timedelta(days=1)) == (v, k)
    assert w.s.vertrag_unterschreiben("o1", a.id, *PROBE, MIT_KENNUNG, T) == (v, k)
    assert _stand(w.s, "o1") == vorher
    # Den Kunden pflegt man danach in der Abrechnung; der Vertrag bringt ihn so zurueck, wie er heute ist.
    neu = w.s.kunde_aendern("o1", k.id, k.version, "Probe AG", k.anschrift, k.mail, M, T)
    assert w.s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T) == (v, neu)


@pytest.mark.parametrize("nach,grund", [("abgelehnt", "zu teuer"), ("gesendet", "Versehen"),
                                        ("angenommen", "Versehen"), ("abgelehnt", "")])
def test_berichtigen_nach_vertrag(w, nach, grund):
    """Mit Vertrag ist das Angebot endgueltig: Berichtigen ist gesperrt, vor Ziel und Grund."""
    a = _angenommenes_projekt(w)
    w.s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)
    vorher = _stand(w.s, "o1")
    with pytest.raises(Gesperrt, match=_genau(VERTRAG_SPERRT)):
        w.s.angebot_berichtigen("o1", a.id, nach, grund, M, T)
    assert _stand(w.s, "o1") == vorher and w.s.angebot("o1", a.id) == a
    # Ein Angebot an einen Kunden ebenso.
    b = _angenommen_an_kunden(w)
    w.s.vertrag_unterschreiben("o1", b.id, *OHNE_DATEN, M, T)
    with pytest.raises(Gesperrt, match=_genau(VERTRAG_SPERRT)):
        w.s.angebot_berichtigen("o1", b.id, nach, grund, M, T)
    assert w.s.angebot("o1", b.id) == b


def test_berichtigen_ohne_vertrag_wie_bisher(w):
    """Ein angenommenes Angebot ohne Vertrag laesst sich weiter berichtigen; danach gibt es keinen
    Vertrag mehr dazu."""
    a = _angenommenes_projekt(w)
    assert w.s.angebot_berichtigen("o1", a.id, "abgelehnt", "zu teuer", M, T).stand == "abgelehnt"
    with pytest.raises(Gesperrt, match=_genau(NUR_ANGENOMMENES)):
        w.s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)


@pytest.mark.parametrize("daten,text", [
    pytest.param(("  ", *PROBE[1:]), RECHNUNGSNAME_FEHLT, id="name-leer"),
    pytest.param(("x" * 201, None, None, None), "Rechnungsname: 1 bis 200 Zeichen.", id="name-zu-lang"),
    pytest.param((7, None, None, None), "Rechnungsname muss ein Text sein.", id="name-kein-text"),
    pytest.param(("Probe GmbH", "x" * 501, None, None), "Anschrift: 0 bis 500 Zeichen.", id="anschrift-zu-lang"),
    pytest.param(("Probe GmbH", None, "kein-at", None), "Mail ist keine gültige Adresse.", id="mail"),
    pytest.param(("Probe GmbH", None, None, "x" * 51), "Steuernummer: 0 bis 50 Zeichen.", id="steuernummer"),
    pytest.param(("Probe\x00 GmbH", None, None, None), "Rechnungsname enthält ein unzulässiges Zeichen.",
                 id="name-nul"),
])
def test_vertrag_scheitert_ohne_spuren(w, daten, text):
    """Scheitert der Aufruf an den Rechnungsdaten, gibt es weder Kunde noch Vertrag noch Eintrag."""
    a = _angenommenes_projekt(w)
    vorher = _stand(w.s, "o1")
    with pytest.raises(Ungueltig, match=_genau(text)):
        w.s.vertrag_unterschreiben("o1", a.id, *daten, M, T)
    assert _stand(w.s, "o1") == vorher
    v, k = w.s.vertrag_unterschreiben("o1", a.id, *PROBE, M, T)
    assert w.s.vertraege("o1") == [v] and k.kontakt_ref == "lead-1"


def test_kunde_mit_belegtem_kontakt(w):
    """Ein Sales-Kontakt steht in einer Organisation bei hoechstens einem Kunden. Der Inhalt wird
    zuerst geprueft, dann der Kontakt. Der Text sagt, dass es den Kunden schon gibt, und bittet nicht um
    einen neuen Versuch (BELEGT bleibt dem gleichzeitigen Anlegen in der Datenbank)."""
    assert KONTAKT_BELEGT == "Diesen Sales-Kontakt trägt schon ein Kunde."
    k = w.s.kunde_anlegen("o1", "Probe GmbH", "", "", "lead-1", M, T)
    vorher = _stand(w.s, "o1")
    for kontakt in ("lead-1", " lead-1 "):
        with pytest.raises(Gesperrt, match=_genau(KONTAKT_BELEGT)):
            w.s.kunde_anlegen("o1", "Probe AG", "", "", kontakt, M, T)
    with pytest.raises(Ungueltig, match="^Rechnungsname: 1 bis 200 Zeichen.$"):
        w.s.kunde_anlegen("o1", "", "", "", "lead-1", M, T)
    assert _stand(w.s, "o1") == vorher
    # In einer anderen Organisation, mit anderem oder ohne Kontakt geht es.
    assert w.s.kunde_anlegen("o2", "Probe AG", "", "", "lead-1", M, T).kontakt_ref == "lead-1"
    assert w.s.kunde_anlegen("o1", "Probe AG", "", "", "lead-2", M, T).kontakt_ref == "lead-2"
    assert w.s.kunde_anlegen("o1", "Ohne Kontakt", "", "", "", M, T).kontakt_ref == ""
    assert w.s.kunde_anlegen("o1", "Ohne Kontakt", "", "", "", M, T).kontakt_ref == ""
    assert [x.kontakt_ref for x in w.s.kunden("o1")].count("lead-1") == 1 and k in w.s.kunden("o1")


# --- Teil D: Weitergabe an Auftraege --------------------------------------------------------------

NACHHOLER = Urheber("Weitergabe (Dienst)", "agent", "dienst:weitergabe")
KEINE_WEITERGABE = (None, None, None)


def _ausgang(v: Vertrag) -> tuple[object, object, object]:
    return (v.weitergegeben_am, v.weitergabe_abgelehnt_am, v.weitergabe_abgelehnt_grund)


def _projekt_vertrag(w: SimpleNamespace, kontakt: str = "lead-1") -> tuple[Angebot, Vertrag]:
    """Ein Vertrag zu einem Angebot an das Projekt `probe-projekt`, noch ohne Ausgang der Weitergabe."""
    a = _angenommenes_projekt(w, kontakt)
    v, _ = w.s.vertrag_unterschreiben("o1", a.id, *OHNE_DATEN, M, T)
    assert _ausgang(v) == KEINE_WEITERGABE
    return a, v


def _kunden_vertrag(w: SimpleNamespace) -> Vertrag:
    v, _ = w.s.vertrag_unterschreiben("o1", _angenommen_an_kunden(w).id, *OHNE_DATEN, M, T)
    return v


def test_fehlertexte_der_weitergabe():                                         # Plan Teil D, Fehlertexte
    assert VERTRAG_FEHLT == "Vertrag nicht gefunden."
    assert WEITERGABE_NICHT_NOETIG == ("Dieser Vertrag gehört zu keinem Projekt. An Aufträge gibt es nichts "
                                       "weiterzugeben.")
    assert WEITERGABE_ABGELEHNT == ("Aufträge hat die Weitergabe abgelehnt. Sie wird nicht erneut versucht, bitte "
                                    "von Hand klären.")
    assert WEITERGABE_GRUND_MAX == 300


def test_vertrag_weitergegeben(w):
    """Die Weitergabe traegt den Zeitpunkt am Vertrag ein (in UTC) und haelt sie im Verlauf fest: Bezug der
    Vertrag, alt die Angebotsnummer, neu das Projekt. Auch `vertrag_unterschreiben` bringt ihn danach so."""
    a, v = _projekt_vertrag(w)
    n = len(w.s.verlauf("o1", ALLE))
    jetzt = (T + timedelta(minutes=5)).astimezone(BERLIN).replace(microsecond=654321)
    g = w.s.vertrag_weitergegeben("o1", v.id, M, jetzt)
    assert g == dataclasses.replace(v, weitergegeben_am=jetzt) and g.weitergegeben_am == jetzt
    assert _utc_genau(g.weitergegeben_am) == (jetzt, timedelta(0))
    assert w.s.vertraege("o1") == [g] and w.s.vertraege("o1")[0].weitergegeben_am == jetzt
    assert _utc_genau(w.s.vertraege("o1")[0].weitergegeben_am) == (jetzt, timedelta(0))
    neuester = w.s.verlauf("o1", 1)[0]
    assert (neuester.art, neuester.bezug, neuester.alt, neuester.neu) == (
        "vertrag_weitergegeben", v.id, a.nummer, "probe-projekt")
    assert _neue_eintraege(w, n) == [(M, "vertrag_weitergegeben", v.id, a.nummer, "probe-projekt")]
    assert w.s.vertrag_unterschreiben("o1", a.id, *OHNE_DATEN, M, T)[0] == g
    assert w.s.angebot("o1", a.id) == a


def test_vertrag_weitergegeben_zweimal(w):
    """Der zweite Aufruf, auch spaeter und von einem anderen, liefert den ersten Zeitpunkt und schreibt nichts."""
    _, v = _projekt_vertrag(w)
    g = w.s.vertrag_weitergegeben("o1", v.id, M, T + timedelta(minutes=5))
    vorher = _stand(w.s, "o1")
    assert w.s.vertrag_weitergegeben("o1", v.id, M, T + timedelta(days=1)) == g
    assert w.s.vertrag_weitergegeben("o1", v.id, NACHHOLER, T + timedelta(days=2)) == g
    assert g.weitergegeben_am == T + timedelta(minutes=5)
    assert _stand(w.s, "o1") == vorher


def test_vertrag_weitergegeben_ohne_projekt(w):
    """Ein Vertrag zu einem Angebot an einen Kunden hat nichts weiterzugeben. Eine unbekannte Kennung und
    der Vertrag einer anderen Organisation sind nicht gefunden. Nichts aendert sich, auch nicht im Verlauf."""
    kunden_vertrag = _kunden_vertrag(w)
    _, projekt_vertrag = _projekt_vertrag(w)
    vorher = _stand(w.s, "o1"), _stand(w.s, "o2")
    with pytest.raises(Gesperrt, match=_genau(WEITERGABE_NICHT_NOETIG)):
        w.s.vertrag_weitergegeben("o1", kunden_vertrag.id, M, T)
    for kennung in (uuid.uuid4().hex, "nicht-hex", 7):
        with pytest.raises(NichtGefunden, match=_genau(VERTRAG_FEHLT)):
            w.s.vertrag_weitergegeben("o1", kennung, M, T)
    with pytest.raises(NichtGefunden, match=_genau(VERTRAG_FEHLT)):
        w.s.vertrag_weitergegeben("o2", projekt_vertrag.id, M, T)
    # Der Aufruf kommt vor der Kennung: ein Fehler des Aufrufers.
    with pytest.raises(ValueError, match="Zeitzone") as info:
        w.s.vertrag_weitergegeben("o1", uuid.uuid4().hex, M, T.replace(tzinfo=None))
    assert type(info.value) is ValueError
    assert (_stand(w.s, "o1"), _stand(w.s, "o2")) == vorher
    assert _ausgang(w.s.vertraege("o1")[0]) == KEINE_WEITERGABE


def test_vertrag_weitergegeben_durch_den_dienst(w):
    """Die Weitergabe darf jeder Urheber eintragen, auch ein Agent; die Handlung prueft der Dienst."""
    a, v = _projekt_vertrag(w)
    g = w.s.vertrag_weitergegeben("o1", v.id, NACHHOLER, T + timedelta(minutes=5))
    assert g.weitergegeben_am == T + timedelta(minutes=5)
    neuester = w.s.verlauf("o1", 1)[0]
    assert neuester.urheber.art == "agent" and neuester.urheber == NACHHOLER
    assert (neuester.art, neuester.bezug, neuester.alt, neuester.neu) == (
        "vertrag_weitergegeben", v.id, a.nummer, "probe-projekt")


def test_weitergabe_nicht_vor_der_unterschrift(w):
    """Ein Zeitpunkt vor der Unterschrift (eine nachgehende Uhr) wird zur Unterschrift: Der Ausgang liegt nie
    davor, in beiden Speichern gleich (die Datenbank prueft es)."""
    _, v = _projekt_vertrag(w)
    g = w.s.vertrag_weitergegeben("o1", v.id, M, T - timedelta(seconds=3))
    assert g.weitergegeben_am == v.unterschrieben_am == w.s.vertraege("o1")[0].weitergegeben_am
    _, b = _projekt_vertrag(w, "lead-2")
    x = w.s.vertrag_weitergabe_abgelehnt("o1", b.id, "abgelehnt", M, T - timedelta(seconds=3))
    assert x.weitergabe_abgelehnt_am == b.unterschrieben_am
    assert {y.id: _ausgang(y) for y in w.s.vertraege("o1")} == {g.id: _ausgang(g), x.id: _ausgang(x)}


def test_vertrag_weitergabe_abgelehnt(w):                                         # Review Focus 6
    """Der Endstand `abgelehnt`: Zeitpunkt und Grund (auf 300 Zeichen gekuerzt) am Vertrag, ein Eintrag im
    Verlauf ohne den Grund. Danach gilt dieser Ausgang: kein zweiter Eintrag, keine Weitergabe mehr."""
    a, v = _projekt_vertrag(w)
    n = len(w.s.verlauf("o1", ALLE))
    jetzt = T + timedelta(minutes=5)
    x = w.s.vertrag_weitergabe_abgelehnt("o1", v.id, "x" * 400, M, jetzt)
    assert _ausgang(x) == (None, jetzt, "x" * 300)
    assert x == dataclasses.replace(v, weitergabe_abgelehnt_am=jetzt, weitergabe_abgelehnt_grund="x" * 300)
    assert w.s.vertraege("o1") == [x]
    assert _neue_eintraege(w, n) == [(M, "vertrag_weitergabe_abgelehnt", v.id, a.nummer, "probe-projekt")]
    vorher = _stand(w.s, "o1")
    # Ein zweites Ablehnen, auch mit anderem Grund und von einem anderen, aendert nichts.
    assert w.s.vertrag_weitergabe_abgelehnt("o1", v.id, "anders", NACHHOLER, jetzt + timedelta(days=1)) == x
    # Weitergeben geht nicht mehr.
    for urheber in (M, NACHHOLER):
        with pytest.raises(Gesperrt, match=_genau(WEITERGABE_ABGELEHNT)):
            w.s.vertrag_weitergegeben("o1", v.id, urheber, jetzt + timedelta(days=1))
    assert _stand(w.s, "o1") == vorher and w.s.vertraege("o1")[0].weitergegeben_am is None
    # Auf einem schon weitergegebenen Vertrag bleibt das Ablehnen ohne Wirkung: Der erste Ausgang gilt.
    _, b = _projekt_vertrag(w, "lead-2")
    g = w.s.vertrag_weitergegeben("o1", b.id, M, jetzt)
    vorher = _stand(w.s, "o1")
    assert w.s.vertrag_weitergabe_abgelehnt("o1", b.id, "zu spaet", M, jetzt + timedelta(days=1)) == g
    assert _ausgang(g) == (jetzt, None, None) and _stand(w.s, "o1") == vorher
    # Ohne Projekt nichts weiterzugeben, unbekannt oder fremd nicht gefunden.
    kunden_vertrag = _kunden_vertrag(w)
    vorher = _stand(w.s, "o1"), _stand(w.s, "o2")
    with pytest.raises(Gesperrt, match=_genau(WEITERGABE_NICHT_NOETIG)):
        w.s.vertrag_weitergabe_abgelehnt("o1", kunden_vertrag.id, "abgelehnt", M, jetzt)
    for org, kennung in (("o1", uuid.uuid4().hex), ("o1", "nicht-hex"), ("o2", v.id)):
        with pytest.raises(NichtGefunden, match=_genau(VERTRAG_FEHLT)):
            w.s.vertrag_weitergabe_abgelehnt(org, kennung, "abgelehnt", M, jetzt)
    assert (_stand(w.s, "o1"), _stand(w.s, "o2")) == vorher


def test_grund_der_ablehnung(w):
    """Den Grund gibt der Dienst weiter (der Text von Auftraege): getrimmt, hoechstens 300 Zeichen. Leer,
    kein Text oder nicht haltbar ist ein Fehler des Aufrufers (`ValueError`), geprueft nach Kennung und
    Stand."""
    _, v = _projekt_vertrag(w)
    vorher = _stand(w.s, "o1")
    for grund in ("", "   ", None, 7, "A\x00B", "A\udc80B"):
        with pytest.raises(ValueError, match="Grund") as info:
            w.s.vertrag_weitergabe_abgelehnt("o1", v.id, grund, M, T)
        assert type(info.value) is ValueError
    assert _stand(w.s, "o1") == vorher
    with pytest.raises(NichtGefunden, match=_genau(VERTRAG_FEHLT)):
        w.s.vertrag_weitergabe_abgelehnt("o1", uuid.uuid4().hex, "", M, T)
    with pytest.raises(Gesperrt, match=_genau(WEITERGABE_NICHT_NOETIG)):
        w.s.vertrag_weitergabe_abgelehnt("o1", _kunden_vertrag(w).id, None, M, T)
    x = w.s.vertrag_weitergabe_abgelehnt("o1", v.id, "  Projekt 'probe-projekt' hat schon einen Vertrag.\n", M, T)
    assert x.weitergabe_abgelehnt_grund == "Projekt 'probe-projekt' hat schon einen Vertrag."
    assert w.s.vertrag_weitergabe_abgelehnt("o1", v.id, None, M, T) == x        # schon abgelehnt: zurueck
    # Gekuerzt wird nach Zeichen, und am Ende steht kein Leerraum.
    _, b = _projekt_vertrag(w, "lead-2")
    lang = w.s.vertrag_weitergabe_abgelehnt("o1", b.id, " " + "ä" * 299 + "  b", M, T)
    assert lang.weitergabe_abgelehnt_grund == "ä" * 299
    assert {y.id: y.weitergabe_abgelehnt_grund for y in w.s.vertraege("o1")}[b.id] == "ä" * 299

"""Tests fuer auftraege.py: der Anschluss an Auftraege (pm-claw) und das Nachholen der Weitergabe.

Als pm-Client dient `PmLeser` mit der Attrappe aus Teil B (`pm_attrappe.PmAttrappe`); wo es nur um die
Weitergabe geht, eine Attrappe von `Auftraege`, die ihre Aufrufe zaehlt. Die Tests mit der Fixture
`speicher` laufen gegen beide Speicher; die Art `pg` braucht ABRECHNUNG_TEST_DSN (siehe tests/pg.py).
Alle Werte sind erfunden.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import replace as dataclasses_replace
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from spaces.abrechnung import auftraege as modul
from spaces.abrechnung.auftraege import (
    ERSTER_LAUF_S,
    ERSATZGRUND,
    NACHHOLEN_S,
    NACHHOLER,
    AuftraegeAbgelehnt,
    AuftraegeAndereNummer,
    AuftraegeNichtErreichbar,
    Nachholer,
    PmAuftraege,
    nachholen,
    weitergabe_stand,
    weitergabe_versuchen,
    weitergeben,
)
from spaces.abrechnung.modell import Angebot, Position, Urheber, Vertrag
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.speicher import (
    WEITERGABE_ABGELEHNT,
    WEITERGABE_NICHT_NOETIG,
    Gesperrt,
    Gestoert,
    Speicher,
    ZeilenEingabe,
)
from spaces.abrechnung.tests.hilfen import AU, pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.pm_attrappe import TOKEN, URL, PmAttrappe
from spaces.abrechnung.tests.test_pg_speicher import zugleich
from spaces.abrechnung.tests.test_speicher import speicher  # noqa: F401  (Fixture, beide Speicher)

M = Urheber("Fenja", "mensch")
T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
ALLE = 500
SLUG = "probe-projekt"
LOGGER = "abrechnung.auftraege"


# --- Attrappen und Bauhelfer -------------------------------------------------------------------

class AuftraegeAttrappe:
    """`Auftraege` fuer die Tests: zaehlt die Meldungen, wirft auf Wunsch einen Fehler und wartet auf
    Wunsch je Aufruf. Sicher fuer mehrere Faeden."""

    def __init__(self, fehler: Exception | None = None, warten_s: float = 0.0, steuer: str = "",
                 schranke: threading.Barrier | None = None) -> None:
        self.fehler = fehler
        self.warten_s = warten_s
        self.schranke = schranke
        self.steuer = steuer
        self.meldungen: list[tuple[str, str]] = []
        self._schloss = threading.Lock()

    def steuernummer(self, slug: str) -> str:
        return self.steuer

    def vertrag_melden(self, slug: str, angebotsnummer: str) -> None:
        with self._schloss:
            self.meldungen.append((slug, angebotsnummer))
        if self.schranke is not None:       # wartet, bis alle Melder da sind
            self.schranke.wait()
        if self.warten_s:
            time.sleep(self.warten_s)
        if self.fehler is not None:
            raise self.fehler


def _welt(s: Speicher) -> SimpleNamespace:
    s.fassung_anlegen("o1", date(2026, 1, 1), [Position("beratung", "Beratung", "stunde", 12000, "")], M, T)
    kunde = s.kunde_anlegen("o1", "Beispiel GmbH", "Musterweg 1\n12345 Musterstadt", "info@beispiel.test", "", M, T)
    return SimpleNamespace(s=s, kunde=kunde)


@pytest.fixture
def w(speicher: Speicher) -> SimpleNamespace:  # noqa: F811
    return _welt(speicher)


@pytest.fixture
def pg_w(datenbank) -> Iterator[SimpleNamespace]:  # noqa: F811
    _, dienst = datenbank
    with pool_fuer(dienst) as pool:
        yield _welt(PgSpeicher(pool))


def _projekt_vertrag(w: SimpleNamespace, projekt: str = SLUG, kontakt: str = "lead-1") -> tuple[Angebot, Vertrag]:
    """Ein Vertrag zu einem angenommenen Angebot an `projekt`, noch ohne Ausgang der Weitergabe."""
    a = w.s.angebot_speichern("o1", None, None, None, [ZeilenEingabe("beratung", 200)], 30, M, T,
                              projekt_ref=projekt, kontakt_ref=kontakt)
    a = w.s.angebot_senden("o1", a.id, a.version, None, M, T, empfaenger_name="Probe GmbH", aussteller=AU)
    a = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T)
    v, _ = w.s.vertrag_unterschreiben("o1", a.id, None, None, None, None, M, T)
    return a, v


def _kunden_vertrag(w: SimpleNamespace) -> tuple[Angebot, Vertrag]:
    """Ein Vertrag zu einem angenommenen Angebot an einen Kunden: nichts weiterzugeben."""
    a = w.s.angebot_speichern("o1", None, None, w.kunde.id, [ZeilenEingabe("beratung", 200)], 30, M, T)
    a = w.s.angebot_senden("o1", a.id, a.version, w.kunde.version, M, T, aussteller=AU)
    a = w.s.angebot_entscheiden("o1", a.id, "angenommen", "", M, T)
    v, _ = w.s.vertrag_unterschreiben("o1", a.id, None, None, None, None, M, T)
    return a, v


def _vertrag(s: Speicher, vertrag_id: str) -> Vertrag:
    return next(v for v in s.vertraege("o1") if v.id == vertrag_id)


def _eintraege(s: Speicher, art: str) -> list[object]:
    return [e for e in s.verlauf("o1", ALLE) if e.art == art]


def _pm(antworten: dict[str, object] | None = None, ausfall: bool = False) -> tuple[PmAttrappe, PmAuftraege]:
    attrappe = PmAttrappe(antworten, ausfall=ausfall)
    return attrappe, PmAuftraege(PmLeser(URL, TOKEN, transport=attrappe.transport))


def _k4(status: str, antwort: object) -> dict[str, object]:
    return {"felder": [{"feld_id": "K4", "kurz": "Steuernummer", "status": status, "antwort": antwort}]}


def test_feste_werte():
    assert (NACHHOLEN_S, ERSTER_LAUF_S) == (300, 60)
    assert NACHHOLER == Urheber("Weitergabe (Dienst)", "agent", "dienst:weitergabe")


# --- PmAuftraege -------------------------------------------------------------------------------

def test_steuernummer_aus_k4():
    attrappe, pm = _pm({"feld_lesen": _k4("beantwortet", " DE000000000 ")})
    assert pm.steuernummer(SLUG) == "DE000000000"
    assert attrappe.aufrufe == [("feld_lesen", {"slug": SLUG, "feld_ids": "K4"})]
    attrappe.antworten["feld_lesen"] = _k4("bestaetigt", "DE000000000")
    assert pm.steuernummer(SLUG) == "DE000000000"
    attrappe.antworten["feld_lesen"] = _k4("beantwortet", "D" * 50)
    assert pm.steuernummer(SLUG) == "D" * 50
    for antwort in (_k4("offen", "DE000000000"), _k4("teilweise", "DE000000000"), _k4("beantwortet", "D" * 51),
                    {"fehler": "x"}, _k4("beantwortet", None), _k4("beantwortet", 7), _k4("beantwortet", "   "),
                    _k4("beantwortet", "DE\x000"), {"felder": [{"feld_id": "K3", "status": "beantwortet",
                                                                 "antwort": "DE000000000"}]},
                    {"felder": "kaputt"}, {"felder": ["kaputt"]}, {}):
        attrappe.antworten["feld_lesen"] = antwort
        assert pm.steuernummer(SLUG) == "", antwort
    attrappe.ausfall = True
    assert pm.steuernummer(SLUG) == ""


def test_vertrag_melden_ok_und_fehler():
    attrappe, pm = _pm({"vertrag_melden": {"gemeldet": True, "neu": True, "slug": SLUG,
                                           "angebotsnummer": "AN-2026-0001", "naechste_phase": "sicherung",
                                           "telegram": "gesendet"}})
    assert pm.vertrag_melden(SLUG, "AN-2026-0001") is None
    assert attrappe.aufrufe == [("vertrag_melden", {"slug": SLUG, "angebotsnummer": "AN-2026-0001"})]

    attrappe.antworten["vertrag_melden"] = {"fehler": "x" * 400}
    with pytest.raises(AuftraegeAbgelehnt) as info:
        pm.vertrag_melden(SLUG, "AN-2026-0001")
    assert type(info.value) is AuftraegeAbgelehnt and str(info.value) == "x" * 300

    attrappe.antworten["vertrag_melden"] = {"fehler": "x", "grund": "andere_nummer"}
    with pytest.raises(AuftraegeAndereNummer) as anders:
        pm.vertrag_melden(SLUG, "AN-2026-0001")
    assert isinstance(anders.value, AuftraegeAbgelehnt) and str(anders.value) == "x"

    for antwort in ({"fehler": "x"}, {"fehler": "x", "grund": "anderes"}):
        attrappe.antworten["vertrag_melden"] = antwort
        with pytest.raises(AuftraegeAbgelehnt) as nur:
            pm.vertrag_melden(SLUG, "AN-2026-0001")
        assert type(nur.value) is AuftraegeAbgelehnt and str(nur.value) == "x"

    for antwort in ({}, {"gemeldet": False}, {"gemeldet": "ja"}):
        attrappe.antworten["vertrag_melden"] = antwort
        with pytest.raises(AuftraegeNichtErreichbar):
            pm.vertrag_melden(SLUG, "AN-2026-0001")
    attrappe.ausfall = True
    with pytest.raises(AuftraegeNichtErreichbar):
        pm.vertrag_melden(SLUG, "AN-2026-0001")


# --- Stand und Weitergabe, beide Speicher --------------------------------------------------------

def test_weitergabe_erledigt(w):
    a, v = _projekt_vertrag(w)
    att = AuftraegeAttrappe()
    assert weitergabe_stand(v, a) == "offen"
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T + timedelta(minutes=5)) == "erledigt"
    assert att.meldungen == [(SLUG, a.nummer)]
    g = _vertrag(w.s, v.id)
    assert g.weitergegeben_am == T + timedelta(minutes=5) and weitergabe_stand(g, a) == "erledigt"
    assert [(e.urheber, e.bezug, e.alt, e.neu) for e in _eintraege(w.s, "vertrag_weitergegeben")] == [
        (M, v.id, a.nummer, SLUG)]


def test_weitergabe_offen_bei_ausfall(w):
    a, v = _projekt_vertrag(w)
    att = AuftraegeAttrappe(AuftraegeNichtErreichbar())
    vorher = w.s.verlauf("o1", ALLE)
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "offen"
    assert len(att.meldungen) == 1
    assert _vertrag(w.s, v.id).weitergegeben_am is None and w.s.verlauf("o1", ALLE) == vorher


def test_weitergabe_nicht_noetig(w):
    a, v = _kunden_vertrag(w)
    att = AuftraegeAttrappe()
    vorher = w.s.verlauf("o1", ALLE)
    assert weitergabe_stand(v, a) == "nicht_noetig"
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "nicht_noetig"
    with pytest.raises(Gesperrt, match=WEITERGABE_NICHT_NOETIG):
        weitergeben(w.s, att, "o1", v, a, M, T)
    assert att.meldungen == [] and w.s.verlauf("o1", ALLE) == vorher


def test_weitergabe_schon_erledigt(w):
    a, v = _projekt_vertrag(w)
    g = w.s.vertrag_weitergegeben("o1", v.id, M, T)
    att = AuftraegeAttrappe()
    vorher = w.s.verlauf("o1", ALLE)
    assert weitergabe_versuchen(w.s, att, "o1", g, a, M, T + timedelta(days=1)) == "erledigt"
    assert weitergeben(w.s, att, "o1", g, a, M, T + timedelta(days=1)) == g
    assert att.meldungen == [] and w.s.verlauf("o1", ALLE) == vorher


def test_weitergabe_ohne_auftraege(w):
    a, v = _projekt_vertrag(w)
    vorher = w.s.verlauf("o1", ALLE)
    assert weitergabe_versuchen(w.s, None, "o1", v, a, M, T) == "offen"
    assert _vertrag(w.s, v.id).weitergegeben_am is None and w.s.verlauf("o1", ALLE) == vorher


def test_weitergeben_wirft_die_fehler_von_auftraege(w):
    """`weitergeben` (der Knopf) reicht die Fehler weiter; nur die andere Nummer haelt einen Ausgang fest."""
    a, v = _projekt_vertrag(w)
    vorher = w.s.verlauf("o1", ALLE)
    for fehler in (AuftraegeNichtErreichbar(), AuftraegeAbgelehnt("x")):
        with pytest.raises(type(fehler)):
            weitergeben(w.s, AuftraegeAttrappe(fehler), "o1", v, a, M, T)
    assert _vertrag(w.s, v.id) == v and w.s.verlauf("o1", ALLE) == vorher
    att = AuftraegeAttrappe(AuftraegeAndereNummer("Anderes Angebot"))
    with pytest.raises(AuftraegeAndereNummer):
        weitergeben(w.s, att, "o1", v, a, M, T + timedelta(minutes=1))
    x = _vertrag(w.s, v.id)
    assert (x.weitergabe_abgelehnt_am, x.weitergabe_abgelehnt_grund, x.weitergegeben_am) == (
        T + timedelta(minutes=1), "Anderes Angebot", None)
    g = weitergeben(w.s, AuftraegeAttrappe(), "o1", *_projekt_vertrag(w, "probe-zwei")[::-1], M, T)
    assert g.weitergegeben_am == T


def test_weitergeben_prueft_dass_angebot_und_vertrag_zusammengehoeren(w):
    """Ein fremdes Angebot neben dem Vertrag ist ein Fehler des Aufrufers: nichts gemeldet, nichts geschrieben,
    auch nicht bei einem schon weitergegebenen oder abgelehnten Vertrag."""
    a, v = _projekt_vertrag(w)
    b, u = _projekt_vertrag(w, "probe-fremd", "lead-2")
    g = w.s.vertrag_weitergegeben("o1", u.id, M, T)
    _, k = _kunden_vertrag(w)
    vorher = (w.s.vertraege("o1"), w.s.verlauf("o1", ALLE))
    for fehler in (None, AuftraegeAndereNummer("x")):
        att = AuftraegeAttrappe(fehler)
        for vertrag, angebot in ((v, b), (g, a), (k, a), (v, dataclasses_replace(a, id="fremd"))):
            with pytest.raises(ValueError, match="gehören nicht zusammen") as info:
                weitergeben(w.s, att, "o1", vertrag, angebot, M, T)
            assert type(info.value) is ValueError
        assert att.meldungen == []
    assert (w.s.vertraege("o1"), w.s.verlauf("o1", ALLE)) == vorher


def test_weitergabe_versuchen_prueft_dass_angebot_und_vertrag_zusammengehoeren(w, caplog):
    """`weitergabe_versuchen` wirft auch hier nicht (der Vertrag selbst bleibt gueltig, Entscheidung 6): Es
    meldet nichts, schreibt nichts, gibt `offen` und loggt einmal, ohne Nummer oder Projekt."""
    caplog.set_level(logging.DEBUG)
    a, v = _projekt_vertrag(w)
    b, _ = _projekt_vertrag(w, "probe-fremd", "lead-2")
    att = AuftraegeAttrappe()
    vorher = (w.s.vertraege("o1"), w.s.verlauf("o1", ALLE))
    assert weitergabe_versuchen(w.s, att, "o1", v, b, M, T) == "offen"
    assert weitergabe_versuchen(w.s, att, "o1", v, b, M, T) == "offen"
    assert weitergabe_versuchen(w.s, None, "o1", v, b, M, T) == "offen"
    assert att.meldungen == [] and (w.s.vertraege("o1"), w.s.verlauf("o1", ALLE)) == vorher
    zeilen = [r for r in caplog.records if r.name == LOGGER]
    assert len(zeilen) == 1 and v.id in zeilen[0].getMessage()
    assert "probe-fremd" not in caplog.text and str(b.nummer) not in caplog.text
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "erledigt" and att.meldungen == [(SLUG, a.nummer)]


def test_weitergabe_andere_nummer_wird_abgelehnt(w):
    a, v = _projekt_vertrag(w)
    jetzt = T + timedelta(minutes=5)
    assert weitergabe_versuchen(w.s, AuftraegeAttrappe(AuftraegeAndereNummer("x")), "o1", v, a, M, jetzt) == "abgelehnt"
    x = _vertrag(w.s, v.id)
    assert (x.weitergabe_abgelehnt_am, x.weitergabe_abgelehnt_grund, x.weitergegeben_am) == (jetzt, "x", None)
    assert weitergabe_stand(x, a) == "abgelehnt"
    assert [(e.urheber, e.bezug, e.alt, e.neu) for e in _eintraege(w.s, "vertrag_weitergabe_abgelehnt")] == [
        (M, v.id, a.nummer, SLUG)]
    for fehler in (AuftraegeAbgelehnt("x"), AuftraegeNichtErreichbar()):
        b, u = _projekt_vertrag(w, "probe-" + type(fehler).__name__.lower())
        vorher = w.s.verlauf("o1", ALLE)
        assert weitergabe_versuchen(w.s, AuftraegeAttrappe(fehler), "o1", u, b, M, jetzt) == "offen"
        assert _vertrag(w.s, u.id) == u and w.s.verlauf("o1", ALLE) == vorher


@pytest.mark.parametrize("text", ["", "   ", "x\x00y", "x\udc80"])
def test_andere_nummer_ohne_brauchbaren_text_nimmt_den_ersatzgrund(w, text):
    """Liefert pm-claw keinen brauchbaren Text (leer, nur Leerzeichen, nicht haltbar), endet die Ablehnung
    trotzdem im Endstand, mit dem festen Ersatzgrund, statt am Speicher zu scheitern (Review Aufgabe 4, M2)."""
    a, v = _projekt_vertrag(w)
    att = AuftraegeAttrappe(AuftraegeAndereNummer(text))
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "abgelehnt"
    assert _vertrag(w.s, v.id).weitergabe_abgelehnt_grund == ERSATZGRUND
    b, u = _projekt_vertrag(w, "probe-zwei")
    with pytest.raises(AuftraegeAndereNummer):
        weitergeben(w.s, att, "o1", u, b, M, T)
    assert _vertrag(w.s, u.id).weitergabe_abgelehnt_grund == ERSATZGRUND
    assert len(_eintraege(w.s, "vertrag_weitergabe_abgelehnt")) == 2


def test_ersatzgrund_passt_in_den_speicher():
    assert ERSATZGRUND == "pm-claw hat die Weitergabe abgelehnt (andere Angebotsnummer)."
    assert 1 <= len(ERSATZGRUND) <= 300


def test_ausgang_vor_der_unterschrift_auch_im_verlauf_gehoben(w):
    """Geht die Uhr des Aufrufers nach, hebt `weitergeben` den Zeitpunkt auf die Unterschrift, bevor es den
    Speicher ruft: Vertrag und Verlauf tragen denselben Zeitpunkt (Review Aufgabe 4, M1)."""
    a, v = _projekt_vertrag(w)
    g = weitergeben(w.s, AuftraegeAttrappe(), "o1", v, a, M, T - timedelta(hours=1))
    assert g.weitergegeben_am == v.unterschrieben_am
    assert [e.zeit for e in _eintraege(w.s, "vertrag_weitergegeben")] == [v.unterschrieben_am]
    b, u = _projekt_vertrag(w, "probe-zwei")
    with pytest.raises(AuftraegeAndereNummer):
        weitergeben(w.s, AuftraegeAttrappe(AuftraegeAndereNummer("x")), "o1", u, b, M, T - timedelta(days=1))
    assert _vertrag(w.s, u.id).weitergabe_abgelehnt_am == u.unterschrieben_am
    assert [e.zeit for e in _eintraege(w.s, "vertrag_weitergabe_abgelehnt")] == [u.unterschrieben_am]


def test_jetzt_ohne_zone_bleibt_ein_fehler_des_aufrufers(w):
    a, v = _projekt_vertrag(w)
    with pytest.raises(ValueError, match="Zeitzone"):
        weitergeben(w.s, AuftraegeAttrappe(), "o1", v, a, M, T.replace(tzinfo=None))


def test_weitergabe_abgelehnt_wird_nicht_erneut_versucht(w):
    a, v = _projekt_vertrag(w)
    x = w.s.vertrag_weitergabe_abgelehnt("o1", v.id, "x", M, T)
    att = AuftraegeAttrappe()
    vorher = w.s.verlauf("o1", ALLE)
    assert nachholen(w.s, att, "o1", T + timedelta(minutes=5)) == (0, 0)
    assert weitergabe_versuchen(w.s, att, "o1", x, a, M, T) == "abgelehnt"
    with pytest.raises(Gesperrt, match=WEITERGABE_ABGELEHNT):
        weitergeben(w.s, att, "o1", x, a, M, T)
    takte: list[int] = []

    def schritt() -> None:
        takte.append(1)
        nachholen(w.s, att, "o1", T + timedelta(minutes=10))

    n = Nachholer(schritt, intervall_s=0.01, erster_s=0)
    n.start()
    try:
        _bis(lambda: len(takte) >= 3)
    finally:
        n.stop()
    assert att.meldungen == [] and w.s.verlauf("o1", ALLE) == vorher and _vertrag(w.s, v.id) == x


def test_weitergabe_offen_loggt_ohne_inhalt(w, caplog):
    caplog.set_level(logging.DEBUG)
    a, v = _projekt_vertrag(w)
    att = AuftraegeAttrappe(AuftraegeAbgelehnt("Geheimtext"))
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "offen"
    assert weitergabe_versuchen(w.s, att, "o1", v, a, M, T) == "offen"
    assert len(att.meldungen) == 2
    zeilen = [r for r in caplog.records if r.name == LOGGER]
    assert len(zeilen) == 1 and "AuftraegeAbgelehnt" in zeilen[0].getMessage()
    assert "Geheimtext" not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


def test_weitergabe_versuchen_ueberlebt_den_gestoerten_speicher(w, caplog):
    """Faellt die Ablage nach der Meldung aus, bleibt es bei `offen`; der Fehler steht im Log, ohne Text."""
    caplog.set_level(logging.DEBUG)
    a, v = _projekt_vertrag(w)

    class Ausfall:
        def __getattr__(self, name: str) -> object:
            return getattr(w.s, name)

        def vertrag_weitergegeben(self, *args: object) -> Vertrag:
            raise Gestoert("Geheimtext")

    assert weitergabe_versuchen(Ausfall(), AuftraegeAttrappe(), "o1", v, a, M, T) == "offen"   # type: ignore[arg-type]
    assert "Gestoert" in caplog.text and "Geheimtext" not in caplog.text


def test_nachholen_meldet_nur_offene(w):
    _kunden_vertrag(w)
    _, erledigt = _projekt_vertrag(w, "probe-erledigt")
    w.s.vertrag_weitergegeben("o1", erledigt.id, M, T)
    offenes, v = _projekt_vertrag(w, "probe-offen", "lead-2")
    att = AuftraegeAttrappe()
    assert nachholen(w.s, att, "o1", T + timedelta(minutes=5)) == (1, 0)
    assert att.meldungen == [("probe-offen", offenes.nummer)]
    assert _vertrag(w.s, v.id).weitergegeben_am == T + timedelta(minutes=5)
    eintrag = _eintraege(w.s, "vertrag_weitergegeben")[0]
    assert (eintrag.urheber, eintrag.bezug) == (NACHHOLER, v.id)
    assert nachholen(w.s, att, "o1", T + timedelta(minutes=10)) == (0, 0) and len(att.meldungen) == 1


def test_nachholen_zaehlt_offene_und_abgelehnte(w):
    """Was offen bleibt, zaehlt als offen; was pm-claw wegen der anderen Nummer ablehnt, wird zum Endstand und
    zaehlt nicht mehr mit."""
    _projekt_vertrag(w)
    att = AuftraegeAttrappe(AuftraegeNichtErreichbar())
    assert nachholen(w.s, att, "o1", T) == (0, 1)
    att.fehler = AuftraegeAndereNummer("x")
    assert nachholen(w.s, att, "o1", T) == (0, 0)
    assert nachholen(w.s, att, "o1", T) == (0, 0)
    assert len(att.meldungen) == 2 and len(_eintraege(w.s, "vertrag_weitergabe_abgelehnt")) == 1
    assert _eintraege(w.s, "vertrag_weitergabe_abgelehnt")[0].urheber == NACHHOLER


def test_nachholen_ein_vertrag_haelt_den_lauf_nicht_auf(w, caplog):
    """Wirft die Weitergabe eines Vertrags etwas Unerwartetes, steht es mit dem Typnamen im Log, der Vertrag
    bleibt offen, und der Lauf geht mit dem naechsten weiter."""
    a1, v1 = _projekt_vertrag(w, "probe-kaputt", "lead-1")
    a2, v2 = _projekt_vertrag(w, "probe-heil", "lead-2")

    class Kaputt(AuftraegeAttrappe):
        def vertrag_melden(self, slug: str, angebotsnummer: str) -> None:
            super().vertrag_melden(slug, angebotsnummer)
            if slug == "probe-kaputt":
                raise RuntimeError("Geheimtext probe-kaputt")

    att = Kaputt()
    caplog.set_level(logging.DEBUG)
    assert nachholen(w.s, att, "o1", T) == (1, 1)
    assert sorted(att.meldungen) == sorted([("probe-kaputt", a1.nummer), ("probe-heil", a2.nummer)])
    assert (_vertrag(w.s, v1.id).weitergegeben_am, _vertrag(w.s, v2.id).weitergegeben_am) == (None, T)
    zeilen = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert len([z for z in zeilen if v1.id in z and "RuntimeError" in z]) == 1, zeilen
    assert "Geheimtext" not in caplog.text and "probe-kaputt" not in caplog.text
    assert str(a1.nummer) not in caplog.text


# --- Nur pg ----------------------------------------------------------------------------------------

def test_nachholen_zweimal_parallel(pg_w):
    _, v = _projekt_vertrag(pg_w)
    # Die Schranke in der Attrappe haelt den ersten Melder auf, bis auch der zweite Lauf gemeldet hat: Beide haben
    # den Vertrag dann sicher offen gelesen, bevor einer schreibt, gleich wie langsam die Maschine ist.
    att = AuftraegeAttrappe(schranke=threading.Barrier(2, timeout=10))
    ergebnisse = zugleich(lambda: nachholen(pg_w.s, att, "o1", T), lambda: nachholen(pg_w.s, att, "o1", T))
    assert all(e in ((1, 0), (0, 0)) for e in ergebnisse), ergebnisse
    assert _vertrag(pg_w.s, v.id).weitergegeben_am == T
    assert len(_eintraege(pg_w.s, "vertrag_weitergegeben")) == 1
    # Beide Laeufe haben den Vertrag offen gelesen und gemeldet, sich also wirklich ueberschnitten; trotzdem
    # steht die Weitergabe nur einmal da (pm-claw bekommt die gleiche Nummer zweimal und bleibt idempotent).
    assert len(att.meldungen) == 2
    assert ergebnisse == [(1, 0), (1, 0)]


# --- Nachholer -------------------------------------------------------------------------------------

def _bis(bedingung: Callable[[], bool], frist: float = 10.0) -> None:
    ende = time.monotonic() + frist
    while not bedingung():
        if time.monotonic() > ende:
            pytest.fail("Die Bedingung trat nicht rechtzeitig ein.")
        time.sleep(0.005)


def test_nachholer_ueberlappt_nicht():
    """Ein blockierender Schritt laeuft nie zweimal zugleich, auch nicht mit einem zweiten Nachholer im
    selben Prozess."""
    zugleich_jetzt = 0
    hoechstens = 0
    laeufe = 0
    schloss = threading.Lock()

    def schritt() -> None:
        nonlocal zugleich_jetzt, hoechstens, laeufe
        with schloss:
            zugleich_jetzt += 1
            laeufe += 1
            hoechstens = max(hoechstens, zugleich_jetzt)
        time.sleep(0.05)
        with schloss:
            zugleich_jetzt -= 1

    erster, zweiter = Nachholer(schritt, intervall_s=0.01, erster_s=0), Nachholer(schritt, intervall_s=0.01, erster_s=0)
    erster.start()
    zweiter.start()
    try:
        _bis(lambda: laeufe >= 6)
    finally:
        erster.stop()
        zweiter.stop()
    assert hoechstens == 1


def test_nachholer_ueberlebt_fehler(caplog):
    caplog.set_level(logging.DEBUG)
    laeufe: list[int] = []

    def schritt() -> None:
        laeufe.append(1)
        if len(laeufe) == 1:
            raise RuntimeError("Geheimtext")

    n = Nachholer(schritt, intervall_s=0.01, erster_s=0)
    n.start()
    try:
        _bis(lambda: len(laeufe) >= 3)
    finally:
        n.stop()
    assert "RuntimeError" in caplog.text and "Geheimtext" not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


def test_nachholer_stoppt():
    laeufe: list[int] = []
    n = Nachholer(lambda: laeufe.append(1), intervall_s=0.01, erster_s=0)
    n.start()
    _bis(lambda: len(laeufe) >= 2)
    n.stop()
    stand = len(laeufe)
    time.sleep(0.1)
    assert len(laeufe) == stand


def test_nachholer_wartet_auf_den_ersten_lauf():
    laeufe: list[int] = []
    n = Nachholer(lambda: laeufe.append(1), intervall_s=0.01, erster_s=30)
    n.start()
    time.sleep(0.1)
    n.stop()
    assert laeufe == []
    assert modul.Nachholer is Nachholer


def test_nachholer_ist_ein_daemon():
    halt = threading.Event()
    n = Nachholer(halt.wait, intervall_s=0.01, erster_s=30)
    n.start()
    try:
        faeden = [f for f in threading.enumerate() if f.name == "weitergabe-nachholer"]
        assert faeden and all(f.daemon for f in faeden)
    finally:
        n.stop()

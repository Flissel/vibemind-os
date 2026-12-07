"""Tests fuer speicher.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from spaces.portfolio.speicher import Doppelt, NichtGefunden, SpeicherImGedaechtnis, Ungueltig
from spaces.portfolio.tests.hilfen import speicher_fixture
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


speicher = speicher_fixture()


@pytest.fixture
def w(speicher):
    s = speicher
    it = s.abteilung_einspielen("o1", "IT")
    mk = s.abteilung_einspielen("o1", "Marketing")
    leitung_it = s.mitglied_anlegen("o1", "Leitung IT", it.id, "leitung")
    leitung_mk = s.mitglied_anlegen("o1", "Leitung Marketing", mk.id, "leitung")
    P = s.projekt_anlegen("o1", "Kundenportal", "intern", "intern", leitung_it.id, leitung_it.id, T)
    anteil_it = s.anteil_anlegen("o1", P.id, it.id, "2026-12", "2027-03", leitung_it.id, T)
    fremde_abteilung = s.abteilung_einspielen("o2", "Vertrieb")
    fremde_leitung = s.mitglied_anlegen("o2", "Leitung Vertrieb", fremde_abteilung.id, "leitung")
    fremdes_projekt = s.projekt_anlegen("o2", "Messe", "intern", "intern", fremde_leitung.id, fremde_leitung.id, T)
    s.anteil_anlegen("o2", fremdes_projekt.id, fremde_abteilung.id, "2026-12", "2027-01", fremde_leitung.id, T)
    return SimpleNamespace(s=s, it=it, mk=mk, leitung_it=leitung_it, leitung_mk=leitung_mk, P=P,
                           anteil_it=anteil_it, fremde_abteilung=fremde_abteilung,
                           fremde_leitung=fremde_leitung, fremdes_projekt=fremdes_projekt)


# --- aus dem Auftrag -------------------------------------------------------------------------

def test_portfolio_entsteht_aus_anteilen(w):
    assert [p.id for p in w.s.projekte_der_abteilung("o1", w.it.id)] == [w.P.id]
    assert w.s.projekte_der_abteilung("o1", w.mk.id) == []
    w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2026-12", "2027-02", w.leitung_it.id, T)
    assert [p.id for p in w.s.projekte_der_abteilung("o1", w.mk.id)] == [w.P.id]


def test_zweiter_anteil_derselben_abteilung_ist_doppelt(w):
    with pytest.raises(Doppelt):
        w.s.anteil_anlegen("o1", w.P.id, w.it.id, "2026-12", "2027-01", w.leitung_it.id, T)


@pytest.mark.parametrize("start,ende", [("2026-13", "2027-01"), ("2027-02", "2027-01"), ("", "2027-01"),
                                        ("2026-12", "٢٠٢٧-01")])
def test_falsche_monate_sind_ungueltig(w, start, ende):
    with pytest.raises(Ungueltig):
        w.s.anteil_anlegen("o1", w.P.id, w.mk.id, start, ende, w.leitung_it.id, T)


@pytest.mark.parametrize("titel,pt", [("", 3), ("   ", 3), ("x" * 201, 3), ("ok", 0), ("ok", 5001), ("ok", 2.5)])
def test_falsches_paket_ist_ungueltig(w, titel, pt):
    with pytest.raises(Ungueltig):
        w.s.paket_anlegen("o1", w.anteil_it.id, titel, pt, w.leitung_it.id, T)


def test_erledigt_merkt_wer_und_wann_und_zurueck_loescht_es(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    fertig = w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_it.id, T)
    assert (fertig.stand, fertig.erledigt_von_id, fertig.erledigt_am) == ("erledigt", w.leitung_it.id, T)
    offen = w.s.paket_stand_setzen("o1", pk.id, "offen", w.leitung_it.id, T)
    assert (offen.erledigt_von_id, offen.erledigt_am) == (None, None)


def test_jeder_schreibende_aufruf_haengt_genau_einen_eintrag_an(w):
    vorher = len(w.s.verlauf("o1", w.P.id))
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    w.s.paket_stand_setzen("o1", pk.id, "in_arbeit", w.leitung_it.id, T)
    w.s.paket_aufwand_setzen("o1", pk.id, 8, w.leitung_it.id, T)
    neu = w.s.verlauf("o1", w.P.id)[: -vorher or None]
    assert [(e.art, e.alt, e.neu) for e in reversed(neu)] == [
        ("paket_angelegt", "", "Login (5 PT)"), ("paket_stand", "offen", "Login: in_arbeit"),
        ("paket_aufwand", "5", "Login: 8 PT")]


def test_gleicher_stand_nochmal_aendert_nichts(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_it.id, T)
    n = len(w.s.verlauf("o1", w.P.id))
    nochmal = w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_mk.id, T + timedelta(hours=1))
    assert len(w.s.verlauf("o1", w.P.id)) == n and nochmal.erledigt_von_id == w.leitung_it.id


def test_fremde_organisation_sieht_und_aendert_nichts(w):
    assert w.s.projekt("o2", w.P.id) is None and w.s.anteil("o2", w.anteil_it.id) is None
    assert w.s.anteile("o2", w.P.id) == [] and w.s.pakete("o2", w.P.id) == [] and w.s.verlauf("o2", w.P.id) == []
    with pytest.raises(NichtGefunden):
        w.s.paket_anlegen("o2", w.anteil_it.id, "x", 1, w.leitung_it.id, T)
    with pytest.raises(NichtGefunden):
        w.s.anteil_anlegen("o1", w.P.id, w.fremde_abteilung.id, "2026-12", "2027-01", w.leitung_it.id, T)


def test_verlauf_laesst_sich_nicht_aendern():
    # `vorziehen_entfernen` loescht nichts: der Datensatz bleibt mit Person, Zeit und Grund des Entfernens.
    erlaubt = {"vorziehen_entfernen"}
    assert not [n for n in dir(SpeicherImGedaechtnis)
                if n not in erlaubt and re.search("verlauf_(aendern|loeschen|setzen)|loeschen|entfernen", n)]


# --- Verlauf im Einzelnen --------------------------------------------------------------------

def test_anteil_anlegen_schreibt_name_der_abteilung_in_den_verlauf(w):
    w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2026-12", "2027-02", w.leitung_mk.id, T + timedelta(minutes=1))
    e = w.s.verlauf("o1", w.P.id)[0]
    assert (e.projekt_id, e.zeit, e.urheber_id, e.art, e.alt, e.neu) == (
        w.P.id, T + timedelta(minutes=1), w.leitung_mk.id, "anteil_angelegt", "", "Marketing")


def test_verlauf_neuester_zuerst(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T + timedelta(minutes=1))
    w.s.paket_stand_setzen("o1", pk.id, "in_arbeit", w.leitung_it.id, T + timedelta(minutes=2))
    assert [e.art for e in w.s.verlauf("o1", w.P.id)] == ["paket_stand", "paket_angelegt", "anteil_angelegt"]


def test_verlauf_kommt_als_neue_liste(w):
    w.s.verlauf("o1", w.P.id).clear()
    assert len(w.s.verlauf("o1", w.P.id)) == 1


def test_erledigt_nach_in_arbeit_traegt_alten_stand_ein(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    w.s.paket_stand_setzen("o1", pk.id, "in_arbeit", w.leitung_it.id, T)
    w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_mk.id, T)
    e = w.s.verlauf("o1", w.P.id)[0]
    assert (e.art, e.alt, e.neu, e.urheber_id) == ("paket_stand", "in_arbeit", "Login: erledigt", w.leitung_mk.id)


# --- doppelt geklickt ------------------------------------------------------------------------

def test_gleicher_stand_nochmal_behaelt_ersten_zeitpunkt(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_it.id, T)
    nochmal = w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.leitung_mk.id, T + timedelta(hours=1))
    assert (nochmal.erledigt_von_id, nochmal.erledigt_am) == (w.leitung_it.id, T)
    assert w.s.paket("o1", pk.id) == nochmal
    assert [e.art for e in w.s.verlauf("o1", w.P.id)].count("paket_stand") == 1


def test_gleicher_stand_offen_ohne_aenderung_kein_eintrag(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    n = len(w.s.verlauf("o1", w.P.id))
    assert w.s.paket_stand_setzen("o1", pk.id, "offen", w.leitung_it.id, T) == pk
    assert len(w.s.verlauf("o1", w.P.id)) == n


def test_gleicher_aufwand_nochmal_aendert_nichts(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    n = len(w.s.verlauf("o1", w.P.id))
    assert w.s.paket_aufwand_setzen("o1", pk.id, 5, w.leitung_mk.id, T) == pk
    assert len(w.s.verlauf("o1", w.P.id)) == n


def test_zwei_gleichzeitig_auf_erledigt_ergibt_einen_eintrag(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    n = len(w.s.verlauf("o1", w.P.id))
    start = threading.Barrier(8)

    def klicken(wer: str) -> None:
        start.wait()
        w.s.paket_stand_setzen("o1", pk.id, "erledigt", wer, T)

    faeden = [threading.Thread(target=klicken, args=(m,))
              for m in [w.leitung_it.id, w.leitung_mk.id] * 4]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    eintraege = w.s.verlauf("o1", w.P.id)
    assert len(eintraege) == n + 1
    assert w.s.paket("o1", pk.id).erledigt_von_id == eintraege[0].urheber_id


# --- Pruefungen ------------------------------------------------------------------------------

@pytest.mark.parametrize("stand", ["fertig", "", None])
def test_unbekannter_stand_ist_ungueltig(w, stand):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    with pytest.raises(Ungueltig):
        w.s.paket_stand_setzen("o1", pk.id, stand, w.leitung_it.id, T)


@pytest.mark.parametrize("pt", [0, 5001, 2.5, "8", True])
def test_falscher_aufwand_beim_setzen_ist_ungueltig(w, pt):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    with pytest.raises(Ungueltig):
        w.s.paket_aufwand_setzen("o1", pk.id, pt, w.leitung_it.id, T)
    assert w.s.paket("o1", pk.id).aufwand_pt == 5


def test_titel_wird_getrimmt_und_200_zeichen_gehen(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "  Login  ", 1, w.leitung_it.id, T)
    lang = w.s.paket_anlegen("o1", w.anteil_it.id, "x" * 200, 5000, w.leitung_it.id, T)
    assert (pk.titel, len(lang.titel)) == ("Login", 200)
    assert w.s.verlauf("o1", w.P.id)[1].neu == "Login (1 PT)"


def test_ein_monat_als_start_und_ende_geht(w):
    a = w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2027-01", "2027-01", w.leitung_it.id, T)
    assert (a.start_monat, a.end_monat) == ("2027-01", "2027-01")


def test_ungueltiges_legt_nichts_an(w):
    n = len(w.s.verlauf("o1", w.P.id))
    with pytest.raises(Ungueltig):
        w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2027-02", "2027-01", w.leitung_it.id, T)
    with pytest.raises(Ungueltig):
        w.s.paket_anlegen("o1", w.anteil_it.id, "", 3, w.leitung_it.id, T)
    assert len(w.s.anteile("o1", w.P.id)) == 1 and w.s.pakete("o1", w.P.id) == []
    assert len(w.s.verlauf("o1", w.P.id)) == n


# --- Lesen -----------------------------------------------------------------------------------

def test_listen_nach_name_und_nach_anlegen(w):
    assert [a.name for a in w.s.abteilungen("o1")] == ["IT", "Marketing"]
    assert [m.name for m in w.s.mitglieder("o1")] == ["Leitung IT", "Leitung Marketing"]
    a_mk = w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2026-12", "2027-02", w.leitung_it.id, T)
    assert [a.id for a in w.s.anteile("o1", w.P.id)] == [w.anteil_it.id, a_mk.id]
    p1 = w.s.paket_anlegen("o1", a_mk.id, "Zweites", 2, w.leitung_mk.id, T)
    p0 = w.s.paket_anlegen("o1", w.anteil_it.id, "Erstes", 1, w.leitung_it.id, T)
    assert [p.id for p in w.s.pakete("o1", w.P.id)] == [p1.id, p0.id]
    zweites = w.s.projekt_anlegen("o1", "Archiv", "extern", "Kunde A", w.leitung_it.id, w.leitung_it.id, T)
    w.s.anteil_anlegen("o1", zweites.id, w.it.id, "2026-12", "2027-01", w.leitung_it.id, T)
    assert [p.name for p in w.s.projekte_der_abteilung("o1", w.it.id)] == ["Archiv", "Kundenportal"]


def test_lesen_findet_eigenes(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    assert w.s.projekt("o1", w.P.id) == w.P and w.s.anteil("o1", w.anteil_it.id) == w.anteil_it
    assert w.s.paket("o1", pk.id) == pk and w.s.mitglied("o1", w.leitung_it.id) == w.leitung_it
    assert (pk.stand, pk.erledigt_von_id, pk.erledigt_am, pk.auftrag_id) == ("offen", None, None, None)


def test_unbekannte_kennung_liest_nichts(w):
    assert w.s.projekt("o1", "gibt-es-nicht") is None and w.s.anteil("o1", "gibt-es-nicht") is None
    assert w.s.paket("o1", "gibt-es-nicht") is None and w.s.mitglied("o1", "gibt-es-nicht") is None
    assert w.s.anteile("o1", "gibt-es-nicht") == [] and w.s.pakete("o1", "gibt-es-nicht") == []
    assert w.s.verlauf("o1", "gibt-es-nicht") == [] and w.s.projekte_der_abteilung("o1", "gibt-es-nicht") == []
    assert w.s.abteilungen("o3") == [] and w.s.mitglieder("o3") == []


@pytest.mark.parametrize("aufruf", [
    lambda w: w.s.anteil_anlegen("o1", "gibt-es-nicht", w.mk.id, "2026-12", "2027-01", w.leitung_it.id, T),
    lambda w: w.s.anteil_anlegen("o1", w.P.id, "gibt-es-nicht", "2026-12", "2027-01", w.leitung_it.id, T),
    lambda w: w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2026-12", "2027-01", "gibt-es-nicht", T),
    lambda w: w.s.paket_anlegen("o1", "gibt-es-nicht", "x", 1, w.leitung_it.id, T),
    lambda w: w.s.paket_anlegen("o1", w.anteil_it.id, "x", 1, "gibt-es-nicht", T),
    lambda w: w.s.paket_stand_setzen("o1", "gibt-es-nicht", "erledigt", w.leitung_it.id, T),
    lambda w: w.s.paket_aufwand_setzen("o1", "gibt-es-nicht", 3, w.leitung_it.id, T),
])
def test_unbekannte_kennung_beim_schreiben_ist_nicht_gefunden(w, aufruf):
    n = len(w.s.verlauf("o1", w.P.id))
    with pytest.raises(NichtGefunden):
        aufruf(w)
    assert len(w.s.verlauf("o1", w.P.id)) == n


# --- Organisationen getrennt -----------------------------------------------------------------

def test_fremde_organisation_liest_bei_jedem_aufruf_nichts(w):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    assert w.s.paket("o2", pk.id) is None and w.s.mitglied("o2", w.leitung_it.id) is None
    assert w.s.projekte_der_abteilung("o2", w.it.id) == []
    assert [a.id for a in w.s.abteilungen("o2")] == [w.fremde_abteilung.id]
    assert [m.id for m in w.s.mitglieder("o2")] == [w.fremde_leitung.id]
    assert w.s.projekt("o1", w.fremdes_projekt.id) is None
    assert w.s.projekte_der_abteilung("o1", w.fremde_abteilung.id) == []


@pytest.mark.parametrize("aufruf", [
    lambda w, pk: w.s.anteil_anlegen("o2", w.P.id, w.fremde_abteilung.id, "2026-12", "2027-01", w.fremde_leitung.id, T),
    lambda w, pk: w.s.anteil_anlegen("o2", w.fremdes_projekt.id, w.mk.id, "2026-12", "2027-01", w.fremde_leitung.id, T),
    lambda w, pk: w.s.anteil_anlegen("o1", w.P.id, w.mk.id, "2026-12", "2027-01", w.fremde_leitung.id, T),
    lambda w, pk: w.s.paket_anlegen("o1", w.anteil_it.id, "x", 1, w.fremde_leitung.id, T),
    lambda w, pk: w.s.paket_stand_setzen("o2", pk.id, "erledigt", w.fremde_leitung.id, T),
    lambda w, pk: w.s.paket_stand_setzen("o1", pk.id, "erledigt", w.fremde_leitung.id, T),
    lambda w, pk: w.s.paket_aufwand_setzen("o2", pk.id, 9, w.fremde_leitung.id, T),
    lambda w, pk: w.s.paket_aufwand_setzen("o1", pk.id, 9, w.fremde_leitung.id, T),
])
def test_fremde_organisation_aendert_bei_jedem_aufruf_nichts(w, aufruf):
    pk = w.s.paket_anlegen("o1", w.anteil_it.id, "Login", 5, w.leitung_it.id, T)
    vorher = (w.s.verlauf("o1", w.P.id), w.s.anteile("o1", w.P.id), w.s.pakete("o1", w.P.id),
              w.s.verlauf("o2", w.fremdes_projekt.id), w.s.anteile("o2", w.fremdes_projekt.id))
    with pytest.raises(NichtGefunden):
        aufruf(w, pk)
    assert vorher == (w.s.verlauf("o1", w.P.id), w.s.anteile("o1", w.P.id), w.s.pakete("o1", w.P.id),
                      w.s.verlauf("o2", w.fremdes_projekt.id), w.s.anteile("o2", w.fremdes_projekt.id))


@pytest.mark.parametrize("aufruf", [
    lambda w: w.s.mitglied_anlegen("o2", "Jemand", w.it.id, "mitarbeit"),
    lambda w: w.s.projekt_anlegen("o2", "X", "intern", "intern", w.leitung_it.id, w.fremde_leitung.id, T),
    lambda w: w.s.projekt_anlegen("o2", "X", "intern", "intern", w.fremde_leitung.id, w.leitung_it.id, T),
])
def test_befuellen_kennt_nur_die_eigene_organisation(w, aufruf):
    with pytest.raises(NichtGefunden):
        aufruf(w)

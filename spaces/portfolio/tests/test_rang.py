"""Tests fuer rang.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from datetime import date, datetime, timezone

from spaces.portfolio.eingang import AufwandsAngabe
from spaces.portfolio.kapazitaet import Last
from spaces.portfolio.modell import Kapazitaet
from spaces.portfolio.rang import Kandidat, annahme_vorschau, kapazitaet_punkte, rangfolge, zeitraum_punkte

JETZT = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def k(pid, prozent, tag=1, vorgezogen=False):
    return Kandidat(pid, prozent, datetime(2026, 11, tag, tzinfo=timezone.utc), vorgezogen)


def test_rangfolge():
    assert rangfolge([k("a", 71), k("b", 78), k("c", 74)]) == ("b", "c", "a")
    assert rangfolge([k("spaet", 70, tag=9), k("frueh", 70, tag=2)]) == ("frueh", "spaet")
    assert rangfolge([k("b", 70), k("a", 70)]) == ("a", "b")
    assert rangfolge([k("hoch", 90), k("vor", 60, vorgezogen=True)]) == ("vor", "hoch")
    assert rangfolge([k("v1", 60, vorgezogen=True), k("v2", 65, vorgezogen=True)]) == ("v2", "v1")
    assert rangfolge([k("ohne", None), k("mit", 10)]) == ("mit", "ohne")


def test_rangfolge_ohne_bewertung_untereinander_nach_eingang():
    assert rangfolge([k("spaet", None, tag=9), k("frueh", None, tag=2), k("null", 0)]) == ("null", "frueh", "spaet")
    assert rangfolge([]) == ()


KAP = [Kapazitaet("it", "2027-01", 20, "m", JETZT), Kapazitaet("it", "2027-02", 20, "m", JETZT)]
ANDERE = [k("A", 78), k("B", 71), k("C", 75)]
ANDERE_LAST = [Last("A", "it", "2027-01", 10), Last("B", "it", "2027-01", 5), Last("B", "it", "2027-02", 5),
               Last("C", "it", "2027-02", 0)]
NEU_LAST = [Last("N", "it", "2027-01", 15), Last("N", "it", "2027-02", 15)]


def test_vorschau_zeigt_ueberbuchte_zelle_und_wartende_in_rangfolge():
    v = annahme_vorschau(k("N", 81), NEU_LAST, ANDERE, ANDERE_LAST, KAP)
    assert v.rang == 1
    assert [(z.monat, z.kapazitaet, z.last) for z in v.ueberbucht] == [("2027-01", 20, 30)]
    assert v.wartende == ("A", "B")
    assert v.ungepflegt == ()


def test_vorschau_mit_niedrigem_wert_verdraengt_niemanden():
    v = annahme_vorschau(k("N", 60), NEU_LAST, ANDERE, ANDERE_LAST, KAP)
    assert v.rang == 4 and v.wartende == () and len(v.ueberbucht) == 1


def test_vorschau_zeigt_ungepflegte_zellen_und_nur_wartende_aus_ueberbuchten():
    andere = ANDERE + [k("D", 50)]
    andere_last = ANDERE_LAST + [Last("D", "it", "2027-02", 3)]
    v = annahme_vorschau(k("N", 72), NEU_LAST, andere, andere_last, KAP[:1])
    assert v.rang == 3
    assert [(z.monat, z.kapazitaet, z.last) for z in v.ueberbucht] == [("2027-01", 20, 30)]
    assert [(z.monat, z.kapazitaet, z.last) for z in v.ungepflegt] == [("2027-02", None, 23)]
    # D steht hinter N, hat aber nur im ungepflegten Februar Last und wartet deshalb nicht.
    assert v.wartende == ("B",)


def test_kapazitaet_punkte():
    assert kapazitaet_punkte(NEU_LAST, ANDERE_LAST, KAP) == 2          # Januar ueberbucht, Februar frei
    assert kapazitaet_punkte(NEU_LAST, ANDERE_LAST, KAP[:1]) == 0      # Februar nicht gepflegt
    assert kapazitaet_punkte([], ANDERE_LAST, KAP) == 0


def test_zeitraum_punkte():
    a = (AufwandsAngabe("it", 40, "2027-01", "2027-04"),)
    assert zeitraum_punkte(a, date(2027, 6, 30)) == 5 and zeitraum_punkte(a, date(2027, 4, 1)) == 5
    assert zeitraum_punkte(a, date(2027, 3, 31)) == 0 and zeitraum_punkte(a, None) == 0
    assert zeitraum_punkte((), date(2027, 6, 30)) == 0

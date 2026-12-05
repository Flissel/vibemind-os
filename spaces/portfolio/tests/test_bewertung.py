"""Tests fuer bewertung.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from spaces.portfolio.bewertung import (
    DECKEL_TEXT,
    GERECHNET_TEXT,
    OHNE_BELEG,
    SCHWELLE_VORGABE,
    URTEIL_DECKEL,
    Bewertung,
    KriteriumUrteil,
    SichtUrteil,
    UrteilUngueltig,
    empfehlung,
    form_pruefen,
    prozent,
    punkte_gesamt,
    sperrgrund,
    urteil_bereinigen,
)
from spaces.portfolio.modell import SICHTEN
from spaces.portfolio.raster import RASTER
from spaces.portfolio.tests.hilfen import VOLL_GERECHNET, alles

HEUTE = date(2026, 12, 5)
STAND = "a" * 64
NUR_B1 = {"B1": "nutzen"}  # der Pflicht-Beleg: Kurzzeichen -> Sicht


def test_prozent():
    assert [prozent(p) for p in (0, 85, 86, 87, 97, 125)] == [0, 68, 69, 70, 78, 100]


def test_empfehlung_ab_der_schwelle():
    assert empfehlung(70, 70) == "annehmen" and empfehlung(69, 70) == "nicht_annehmen"


def test_ohne_belege_bleibt_jedes_vorhaben_unter_der_schwelle():
    # Ohne jeden Beleg: alle Beleg-Kriterien 0, die Urteile ausser der Machbarkeit hoechstens 3.
    sichten = urteil_bereinigen(alles(5), belege_aktiv={}, gerechnet=VOLL_GERECHNET)
    assert punkte_gesamt(sichten) == 3 * 5 + 11 * 3 + 3 * 5 == 63 and prozent(63) == 50 < SCHWELLE_VORGABE


def test_beleg_kriterium_ohne_beleg_zaehlt_null():
    k = {k.schluessel: k for s in urteil_bereinigen(alles(5), {}, VOLL_GERECHNET) for k in s.kriterien}
    assert k["nutzen_messbar"].punkte == 0 and k["nutzen_messbar"].begruendung == OHNE_BELEG
    assert k["nutzen_empfaenger"].punkte == URTEIL_DECKEL  # gedeckelt, nicht auf 0


def _sicht_von(sichten, sicht):
    return next(s for s in sichten if s.sicht == sicht)


def _urteile(sicht_urteil):
    return [k for k, r in zip(sicht_urteil.kriterien, RASTER[sicht_urteil.sicht]) if r.art == "urteil"]


def test_deckel_ohne_beleg_der_sicht():
    sichten = urteil_bereinigen(alles(5, ("B1",)), NUR_B1, VOLL_GERECHNET)
    risiko = _urteile(_sicht_von(sichten, "risiko"))
    assert URTEIL_DECKEL == 3 and DECKEL_TEXT == "Ohne Beleg dieser Sicht zählt ein Urteil höchstens 3."
    assert [k.punkte for k in risiko] == [3] * 4
    assert all(k.begruendung.startswith(DECKEL_TEXT) and k.begruendung.endswith("Grund") for k in risiko)


def test_kein_deckel_mit_beleg_der_sicht():
    sichten = urteil_bereinigen(alles(5, ("B1",)), {**NUR_B1, "B2": "risiko"}, VOLL_GERECHNET)
    risiko = _urteile(_sicht_von(sichten, "risiko"))
    assert [(k.punkte, k.begruendung) for k in risiko] == [(5, "Grund")] * 4


def test_machbarkeit_ohne_deckel():
    # Die Machbarkeit hat kein Beleg-Kriterium; ihre Urteile bleiben auch ganz ohne Belege stehen.
    sichten = urteil_bereinigen(alles(5), {}, VOLL_GERECHNET)
    assert [(k.punkte, k.begruendung) for k in _urteile(_sicht_von(sichten, "machbarkeit"))] == [(5, "Grund")] * 3


def test_deckel_laesst_niedrige_urteile_stehen():
    sichten = urteil_bereinigen(alles(3), {}, VOLL_GERECHNET)
    assert [(k.punkte, k.begruendung) for k in _urteile(_sicht_von(sichten, "risiko"))] == [(3, "Grund")] * 4


def test_deckel_kuerzt_die_begruendung_auf_300_zeichen():
    sichten = _kriterium_aendern(alles(5), "umkehrbar", begruendung="x" * 300)
    k = {k.schluessel: k for s in urteil_bereinigen(sichten, {}, VOLL_GERECHNET) for k in s.kriterien}["umkehrbar"]
    assert (k.punkte, len(k.begruendung)) == (3, 300) and k.begruendung.startswith(DECKEL_TEXT + " x")


def test_deckel_ist_beim_zweiten_durchlauf_ohne_wirkung():
    einmal = urteil_bereinigen(alles(5, ("B1",)), NUR_B1, VOLL_GERECHNET)
    assert urteil_bereinigen(einmal, NUR_B1, VOLL_GERECHNET) == einmal


def test_beleg_kriterium_mit_beleg_behaelt_seine_punkte():
    # B1 belegt den Nutzen: die drei Beleg-Kriterien des Nutzens behalten ihre Punkte, die fuenf der
    # anderen Sichten nicht, auch wenn sie B1 nennen. Urteile zu je 4; neun davon stehen in Sichten
    # ohne eigenen Beleg und zaehlen hoechstens 3.
    sichten = urteil_bereinigen(alles(4, ("B1",)), belege_aktiv=NUR_B1, gerechnet=VOLL_GERECHNET)
    assert punkte_gesamt(sichten) == 5 * 4 + 9 * 3 + 3 * 4 + 3 * 5
    beleg = [(s.sicht, k) for s in sichten for k, r in zip(s.kriterien, RASTER[s.sicht]) if r.art == "beleg"]
    assert [(k.punkte, k.belege) for sicht, k in beleg if sicht == "nutzen"] == [(4, ("B1",))] * 3
    assert [(k.punkte, k.begruendung, k.belege) for sicht, k in beleg if sicht != "nutzen"] == [
        (0, OHNE_BELEG, ())] * 5


def test_beleg_einer_anderen_sicht_zaehlt_null():
    sichten = _kriterium_aendern(alles(5), "verzug_frist", belege=("B1",))
    k = {k.schluessel: k for s in urteil_bereinigen(sichten, NUR_B1, VOLL_GERECHNET) for k in s.kriterien}
    assert (k["verzug_frist"].punkte, k["verzug_frist"].begruendung, k["verzug_frist"].belege) == (0, OHNE_BELEG, ())


def test_nur_belege_der_eigenen_sicht_bleiben_stehen():
    belege = {"B1": "nutzen", "B2": "dringlichkeit", "B3": "risiko"}
    sichten = _kriterium_aendern(alles(5), "verzug_frist", belege=("B1", "B2", "B3"))
    k = {k.schluessel: k for s in urteil_bereinigen(sichten, belege, VOLL_GERECHNET) for k in s.kriterien}
    assert (k["verzug_frist"].punkte, k["verzug_frist"].begruendung, k["verzug_frist"].belege) == (5, "Grund", ("B2",))


def test_ueberredet_mit_pflichtbeleg_unter_schwelle():
    # Nennt eine Pruefung den einen Nutzen-Beleg bei jedem Beleg-Kriterium, zaehlt er nur beim Nutzen;
    # die Urteile der Sichten ohne eigenen Beleg zaehlen hoechstens 3.
    sichten = urteil_bereinigen(alles(5, ("B1",)), NUR_B1, VOLL_GERECHNET)
    punkte = punkte_gesamt(sichten)
    assert punkte == 5 * 5 + 9 * 3 + 3 * 5 + 3 * 5 == 82
    assert prozent(punkte) == 66 and empfehlung(prozent(punkte), SCHWELLE_VORGABE) == "nicht_annehmen"


def test_beleg_kriterium_mit_null_punkten_behaelt_seine_begruendung():
    k = {k.schluessel: k for s in urteil_bereinigen(alles(0), {}, VOLL_GERECHNET) for k in s.kriterien}
    assert (k["nutzen_messbar"].punkte, k["nutzen_messbar"].begruendung) == (0, "Grund")


def test_gerechnetes_kriterium_kommt_vom_dienst():
    sichten = urteil_bereinigen(alles(5, ("B1",)), NUR_B1, {**VOLL_GERECHNET, "kapazitaet_frei": 2})
    k = {k.schluessel: k for s in sichten for k in s.kriterien}["kapazitaet_frei"]
    assert (k.punkte, k.begruendung, k.belege) == (2, GERECHNET_TEXT, ())


def test_fehlender_gerechneter_wert_ist_ein_programmfehler():
    gerechnet = {k: v for k, v in VOLL_GERECHNET.items() if k != "ziel_genannt"}
    with pytest.raises(KeyError):
        urteil_bereinigen(alles(3), {}, gerechnet)


def test_vertauschte_reihenfolge_kommt_wie_im_raster_zurueck():
    sichten = tuple(reversed([replace(s, kriterien=tuple(reversed(s.kriterien))) for s in alles(3)]))
    bereinigt = urteil_bereinigen(sichten, {}, VOLL_GERECHNET)
    assert tuple(s.sicht for s in bereinigt) == SICHTEN
    assert bereinigt[0].kriterien[0].schluessel == "nutzen_messbar"
    assert bereinigt[4].kriterien[4].schluessel == "passt_zum_haus"


def _kriterium_aendern(sichten, ziel, **mehr):
    return tuple(replace(s, kriterien=tuple(replace(k, **mehr) if k.schluessel == ziel else k
                                            for k in s.kriterien)) for s in sichten)


def _sicht_aendern(sichten, sicht, **mehr):
    return tuple(replace(s, **mehr) if s.sicht == sicht else s for s in sichten)


GUELTIG = alles(3, ("B1",))
UNGUELTIG = {
    "sicht_fehlt": GUELTIG[:4],
    "sicht_doppelt": GUELTIG[:4] + (GUELTIG[0],),
    "kriterium_fehlt": _sicht_aendern(GUELTIG, "risiko", kriterien=GUELTIG[3].kriterien[:4]),
    "fremder_schluessel": _kriterium_aendern(GUELTIG, "erfahrung", schluessel="bauchgefuehl"),
    "punkte_6": _kriterium_aendern(GUELTIG, "verzug_frist", punkte=6),
    "punkte_minus_1": _kriterium_aendern(GUELTIG, "verzug_frist", punkte=-1),
    "punkte_true": _kriterium_aendern(GUELTIG, "verzug_frist", punkte=True),
    "punkte_float": _kriterium_aendern(GUELTIG, "verzug_frist", punkte=2.0),
    "beleg_unbekannt": _kriterium_aendern(GUELTIG, "ziel_beitrag", belege=("B9",)),
    "begruendung_301": _kriterium_aendern(GUELTIG, "umkehrbar", begruendung="x" * 301),
    "urteil_leer": _sicht_aendern(GUELTIG, "passung", urteil=" "),
    "sechs_todos": _sicht_aendern(GUELTIG, "nutzen", todos=tuple(f"Schritt {i}" for i in range(6))),
    "leeres_todo": _sicht_aendern(GUELTIG, "nutzen", todos=("Zahl nachreichen", "")),
}


@pytest.mark.parametrize("fall", UNGUELTIG)
def test_ungueltiges_urteil(fall):
    with pytest.raises(UrteilUngueltig):
        form_pruefen(UNGUELTIG[fall], ("B1",))
    with pytest.raises(UrteilUngueltig):
        urteil_bereinigen(UNGUELTIG[fall], NUR_B1, VOLL_GERECHNET)


def test_grenzen_der_texte_sind_erlaubt():
    sichten = _kriterium_aendern(GUELTIG, "umkehrbar", begruendung="x" * 300)
    sichten = _sicht_aendern(sichten, "nutzen", urteil="u" * 600,
                             todos=tuple("t" * 300 for _ in range(5)))
    form_pruefen(sichten, ("B1",))


def _bewertung(zeit, angaben_stand=STAND):
    return Bewertung(id="b1", projekt_id="p1", zeit=zeit, angaben_stand=angaben_stand, raster_version=1,
                     sichten=(), prozent=72, empfehlung="annehmen", anlass="eingang", verlangt_von_id=None)


GESTERN = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
HEUTE_FRUEH = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
ANDERS = "b" * 64


@pytest.mark.parametrize("stand,anlass,stand_jetzt,letzte,offen,ergebnis", [
    ("in_pruefung", "eingang", STAND, None, False, None),
    ("in_pruefung", "eingang", STAND, _bewertung(GESTERN), False, "unveraendert"),
    ("in_pruefung", "eingang", ANDERS, _bewertung(HEUTE_FRUEH), False, "heute_schon"),
    ("in_pruefung", "eingang", ANDERS, _bewertung(GESTERN), False, None),
    ("in_pruefung", "eingang", ANDERS, _bewertung(GESTERN), True, "laeuft_schon"),
    ("vorhaben", "eingang", STAND, None, False, "falscher_stand"),
    ("laeuft", "eingang", STAND, None, False, "falscher_stand"),
    ("in_pruefung", "leitung", STAND, None, False, "falscher_stand"),
    ("laeuft", "leitung", STAND, _bewertung(GESTERN), False, None),
    ("angenommen", "leitung", STAND, _bewertung(HEUTE_FRUEH), False, "heute_schon"),
])
def test_sperrgrund(stand, anlass, stand_jetzt, letzte, offen, ergebnis):
    assert sperrgrund(stand, anlass, stand_jetzt, letzte, HEUTE, offen) == ergebnis


def test_bewertung_unveraenderlich_und_ohne_geldfelder():
    # `Bewertung.prozent` ist die gerechnete Bewertung, kein eingegebener Fortschritt.
    klassen = (KriteriumUrteil, SichtUrteil, Bewertung)
    for k in klassen:
        assert k.__dataclass_params__.frozen
    namen = {f.name for k in klassen for f in dataclasses.fields(k)}
    assert not [n for n in namen if re.search("iban|konto|summe|kosten|tagessatz", n)]

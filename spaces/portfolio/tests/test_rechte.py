"""Tests fuer rechte.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from spaces.portfolio.modell import Anteil, Mitglied, Projekt
from spaces.portfolio.rechte import (
    beteiligt,
    darf_bewertung_verlangen,
    darf_entscheiden,
    darf_fuehren,
    darf_kapazitaet_pflegen,
    darf_plan_bestaetigen_anteil,
    darf_plan_bestaetigen_ganz,
    darf_plan_verlangen,
    darf_plan_verwerfen,
    darf_planen,
    darf_stand_setzen,
    darf_ueberstimmen,
    darf_vorhaben_aendern,
    darf_vorhaben_sehen,
)

it_m = Mitglied(id="it-m", name="Mitarbeit IT", abteilung_id="it", stufe="mitarbeit")
it_l = Mitglied(id="it-l", name="Leitung IT", abteilung_id="it", stufe="leitung")
mk_l = Mitglied(id="mk-l", name="Leitung Marketing", abteilung_id="mk", stufe="leitung")
gf = Mitglied(id="gf", name="Geschaeftsfuehrung", abteilung_id="it", stufe="geschaeftsfuehrung")

it = Anteil(id="a-it", projekt_id="p1", abteilung_id="it", start_monat="2026-12", end_monat="2027-03")

projekt = Projekt(id="p1", name="Projekt", stand="laeuft", art="intern", auftraggeber="intern",
                  projektleitung_id=mk_l.id, eingereicht_von_id=it_m.id,
                  eingereicht_am=datetime(2026, 12, 1, 9, 0))


def test_stand_setzen_nur_eigene_abteilung():
    assert darf_stand_setzen(it_m, it) and darf_stand_setzen(it_l, it) and not darf_stand_setzen(mk_l, it)


def test_planen_nur_leitung_der_abteilung():
    assert darf_planen(it_l, it) and not darf_planen(it_m, it) and not darf_planen(mk_l, it) and not darf_planen(gf, it)


def test_fuehren_nur_projektleitung():
    assert darf_fuehren(mk_l, projekt) and not darf_fuehren(it_l, projekt) and not darf_fuehren(gf, projekt)


# --- Rechte am Eingang ------------------------------------------------------------------------
milo = Mitglied(id="milo", name="Milo", abteilung_id="marketing", stufe="mitarbeit")
mara = Mitglied(id="mara", name="Mara", abteilung_id="marketing", stufe="leitung")
ida = Mitglied(id="ida", name="Ida", abteilung_id="it", stufe="leitung")
kemal = Mitglied(id="kemal", name="Kemal", abteilung_id="kundenservice", stufe="mitarbeit")
gesa = Mitglied(id="gesa", name="Gesa", abteilung_id="geschaeftsfuehrung", stufe="geschaeftsfuehrung")
ilja = Mitglied(id="ilja", name="Ilja", abteilung_id="it", stufe="mitarbeit")

vorhaben = Projekt(id="v1", name="Vorhaben", stand="in_pruefung", art="intern", auftraggeber="Marketing",
                   projektleitung_id=None, eingereicht_von_id=milo.id,
                   eingereicht_am=datetime(2026, 12, 5, 9, 0))


def _gilt(regel, projekt_, wahr, falsch):
    assert [m.name for m in wahr if not regel(m, projekt_)] == []
    assert [m.name for m in falsch if regel(m, projekt_)] == []


def test_vorhaben_sehen_wer_eingereicht_hat_jede_leitung_und_geschaeftsfuehrung():
    _gilt(darf_vorhaben_sehen, vorhaben, wahr=[milo, mara, ida, gesa], falsch=[kemal])


def test_vorhaben_aendern_nur_wer_eingereicht_hat():
    _gilt(darf_vorhaben_aendern, vorhaben, wahr=[milo], falsch=[mara, gesa, ida, kemal])


def test_entscheiden_leitung_und_geschaeftsfuehrung():
    _gilt(darf_entscheiden, vorhaben, wahr=[mara, ida, gesa], falsch=[milo, kemal])


def test_ueberstimmen_nur_geschaeftsfuehrung():
    _gilt(darf_ueberstimmen, vorhaben, wahr=[gesa], falsch=[mara, ida, milo, kemal])


def test_bewertung_verlangen_im_eingang():
    _gilt(darf_bewertung_verlangen, vorhaben, wahr=[milo, mara, gesa], falsch=[kemal])


def test_wer_eingereicht_hat_entscheidet_nie_ueber_das_eigene_vorhaben():
    von_mara = replace(vorhaben, eingereicht_von_id=mara.id)
    assert not darf_entscheiden(mara, von_mara) and darf_entscheiden(ida, von_mara)
    von_gesa = replace(vorhaben, eingereicht_von_id=gesa.id)
    assert not darf_entscheiden(gesa, von_gesa) and not darf_ueberstimmen(gesa, von_gesa)


def test_bewertung_verlangen_nach_dem_eingang_nur_wer_entscheiden_darf():
    laeuft = replace(vorhaben, stand="laeuft")
    assert not darf_bewertung_verlangen(milo, laeuft) and darf_bewertung_verlangen(mara, laeuft)
    for stand in ("vorhaben", "zurueckgestellt"):
        assert darf_bewertung_verlangen(milo, replace(vorhaben, stand=stand))


def test_plan_rechte():
    angenommen = replace(vorhaben, stand="angenommen", projektleitung_id=mara.id)
    _gilt(darf_plan_bestaetigen_ganz, angenommen, wahr=[mara], falsch=[milo, ida, gesa, kemal])
    _gilt(darf_plan_verlangen, angenommen, wahr=[mara], falsch=[milo, ida, gesa, kemal])
    _gilt(darf_plan_verwerfen, angenommen, wahr=[mara, gesa], falsch=[milo, ida, kemal, ilja])
    ohne_leitung = replace(angenommen, projektleitung_id=None)
    _gilt(darf_plan_bestaetigen_ganz, ohne_leitung, wahr=[], falsch=[mara, gesa])


def test_plan_anteil_bestaetigt_die_leitung_der_abteilung():
    leitungen_it = [ida]
    assert darf_plan_bestaetigen_anteil(ida, "it", leitungen_it)
    assert not darf_plan_bestaetigen_anteil(ilja, "it", leitungen_it)  # Mitarbeit
    assert not darf_plan_bestaetigen_anteil(mara, "it", leitungen_it)  # fremde Leitung
    assert not darf_plan_bestaetigen_anteil(gesa, "it", leitungen_it)  # die Abteilung hat eine Leitung
    # Ohne Leitung bestaetigt die Geschaeftsfuehrung, sonst niemand.
    assert darf_plan_bestaetigen_anteil(gesa, "einkauf", [])
    assert not darf_plan_bestaetigen_anteil(ida, "einkauf", [])
    assert not darf_plan_bestaetigen_anteil(Mitglied("e", "E", "einkauf", "mitarbeit"), "einkauf", [])


def test_beteiligt_ueber_einen_anteil_der_eigenen_abteilung():
    assert beteiligt(it_m, projekt, [it]) and beteiligt(it_l, projekt, [it])
    assert not beteiligt(it_m, projekt, []) and not beteiligt(gf, projekt, [])
    marketing = Anteil(id="a-mk", projekt_id="p1", abteilung_id="mk", start_monat="2026-12", end_monat="2027-03")
    assert not beteiligt(it_m, projekt, [marketing])


def test_beteiligt_ist_auch_die_projektleitung():
    assert beteiligt(mk_l, projekt, [])  # Projektleitung, ihre Abteilung hat keinen Anteil
    assert beteiligt(replace(it_m, abteilung_id="einkauf"), replace(projekt, projektleitung_id=it_m.id), [it])
    assert not beteiligt(it_l, replace(projekt, projektleitung_id=None), [])


def test_kapazitaet_pflegt_nur_die_leitung_der_abteilung():
    assert darf_kapazitaet_pflegen(ida, "it")
    assert not darf_kapazitaet_pflegen(ida, "marketing")
    assert not darf_kapazitaet_pflegen(ilja, "it")
    assert not darf_kapazitaet_pflegen(gesa, "it")

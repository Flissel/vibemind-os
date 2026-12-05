"""Tests fuer gespraech.py: Entwurf ergaenzen, was fehlt, Angaben daraus und der Beispiel-Fuehrer.

Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q. Ohne Modell und ohne Netz.
"""
from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from spaces.portfolio.eingang import FEHLT_SATZ, AufwandsAngabe, angaben_pruefen
from spaces.portfolio.gespraech import (
    FRAGE,
    FERTIG,
    BeispielFuehrer,
    Entwurf,
    EntwurfBeleg,
    FuehrerAntwort,
    Gespraech,
    GespraechsUnterlage,
    Nachricht,
    angaben_aus,
    entwurf_als_teile,
    entwurf_ergaenzen,
    entwurf_fehlt,
    unterlage_bauen,
)
from spaces.portfolio.tests.hilfen import ORG, T, firma, kennung

ABT = {"IT": "a-it", "Kundenservice": "a-ks", "Marketing": "a-mk"}  # Name -> Kennung
ZIELE = {"Kunden erledigen Standardfälle selbst.": "z-1", "Jede Kampagne ist messbar.": "z-2"}


def aufwand(abteilung="IT", pt=20, start="2027-01", ende="2027-03"):
    return {"abteilung": abteilung, "aufwand_pt": pt, "start_monat": start, "end_monat": ende}


def beleg(zu="nutzen", beschreibung="Anrufstatistik 2026", verweis="Ablage Kundenservice"):
    return {"zu": zu, "beschreibung": beschreibung, "verweis": verweis}


VOLL = {
    "name": "Rücksendung im Portal", "art": "intern", "auftraggeber": "Kundenservice",
    "ziel": "Kunden melden Rücksendungen selbst an.", "nutzen": "Weniger Anrufe.",
    "profiteure": "Kundenservice", "abbruchkriterien": "Nach drei Monaten unter 10 %.",
    "wunschtermin": "2027-06-30", "aufwaende": [aufwand()], "belege": [beleg()],
}


# --- entwurf_ergaenzen ---------------------------------------------------------------------

def test_ergaenzen_nimmt_nur_gueltiges():
    teile = {
        "ziel": "Zeile eins\nZeile zwei",
        "auftraggeber": "Kundenservice",
        "nutzen": "  Weniger Anrufe.  ",
        "wunschtermin": "2027-06-30",
        "aufwaende": [
            aufwand("IT", 20, "2027-01", "9999-12"),          # Monat ausserhalb
            aufwand("Marketing", "10"),                        # Personentage als Text
            aufwand("Einkauf", 5),                             # unbekannte Abteilung
            aufwand("Kundenservice", True),                    # bool ist keine Zahl
            aufwand("IT", 0),                                  # unter 1
            aufwand("Marketing", 5, "2027-03", "2027-01"),     # Ende vor Start
            "IT, 5, 2027-01, 2027-02",                         # keine Form
            aufwand("Kundenservice", 10, "2027-01", "2027-02"),
        ],
        "belege": [beleg(zu="geld"), beleg(beschreibung=""), beleg(verweis="x" * 301), 7, beleg()],
    }
    e = entwurf_ergaenzen(Entwurf(), teile, ABT, ZIELE)
    assert e.ziel == ""
    assert (e.auftraggeber, e.nutzen, e.wunschtermin) == ("Kundenservice", "Weniger Anrufe.", date(2027, 6, 30))
    assert e.aufwaende == (AufwandsAngabe("a-ks", 10, "2027-01", "2027-02"),)
    assert e.belege == (EntwurfBeleg("nutzen", "Anrufstatistik 2026", "Ablage Kundenservice"),)


@pytest.mark.parametrize("feld, wert", [
    ("name", ""), ("name", "x" * 121), ("name", 5), ("art", "beides"), ("art", None),
    ("auftraggeber", "x" * 201), ("ziel", "x" * 201), ("ziel", "a\rb"), ("nutzen", "x" * 2001),
    ("risiken", ["Liste"]), ("nutzen", "   "),
    ("wunschtermin", "30.06.2027"), ("wunschtermin", "2027-02-30"), ("wunschtermin", "２０２７-06-30"),
    ("wunschtermin", 20270630), ("aufwaende", "IT, 20"), ("aufwaende", {"abteilung": "IT"}),
    ("belege", "Beleg"), ("ziel_text", "Ein Ziel, das es nicht gibt."), ("ziel_text", 1),
])
def test_ergaenzen_verwirft_unpassendes_still(feld, wert):
    vorher = entwurf_ergaenzen(Entwurf(), VOLL, ABT, ZIELE)
    assert entwurf_ergaenzen(vorher, {feld: wert}, ABT, ZIELE) == vorher


@pytest.mark.parametrize("teile", [None, "ziel", ["ziel"], 5, {1: "x"}, {"aufwaende": [None, [], 3]}])
def test_ergaenzen_wirft_nie(teile):
    assert entwurf_ergaenzen(Entwurf(), teile, ABT, ZIELE) == Entwurf()


def test_ergaenzen_ueberschreibt_mit_gueltigem():
    e = entwurf_ergaenzen(Entwurf(), VOLL, ABT, ZIELE)
    e = entwurf_ergaenzen(e, {"ziel": "Ein neues Ziel.", "art": "extern", "wunschtermin": "2027-12-31",
                              "aufwaende": [aufwand("IT", 30), aufwand("Marketing", 5)]}, ABT, ZIELE)
    assert (e.ziel, e.art, e.wunschtermin) == ("Ein neues Ziel.", "extern", date(2027, 12, 31))
    # Je Abteilung ein Aufwand: der neue ersetzt den alten an seiner Stelle, ein weiterer kommt dazu.
    assert e.aufwaende == (AufwandsAngabe("a-it", 30, "2027-01", "2027-03"),
                           AufwandsAngabe("a-mk", 5, "2027-01", "2027-03"))
    # Derselbe Beleg noch einmal kommt nicht doppelt.
    assert entwurf_ergaenzen(e, {"belege": [beleg()]}, ABT, ZIELE).belege == e.belege


def test_ergaenzen_hoechstens_20_aufwaende_und_30_belege():
    abteilungen = {f"Abteilung {i}": f"a-{i}" for i in range(25)}
    e = entwurf_ergaenzen(Entwurf(), {"aufwaende": [aufwand(f"Abteilung {i}", 1) for i in range(25)],
                                      "belege": [beleg(beschreibung=f"Beleg {i}") for i in range(35)]},
                          abteilungen, ZIELE)
    assert [a.abteilung_id for a in e.aufwaende] == [f"a-{i}" for i in range(20)]
    assert len(e.belege) == 30 and e.belege[-1].beschreibung == "Beleg 29"
    # Ein bekannter Aufwand laesst sich auch an der Grenze noch aendern.
    e = entwurf_ergaenzen(e, {"aufwaende": [aufwand("Abteilung 0", 9), aufwand("Abteilung 21", 9)]},
                          abteilungen, ZIELE)
    assert len(e.aufwaende) == 20 and e.aufwaende[0].aufwand_pt == 9


def test_ergaenzen_ordnet_namen_zu():
    e = entwurf_ergaenzen(Entwurf(), {"aufwaende": [aufwand("it", 20), aufwand(" MARKETING ", 5)],
                                      "ziel_text": "kunden erledigen STANDARDFÄLLE selbst."}, ABT, ZIELE)
    assert [a.abteilung_id for a in e.aufwaende] == ["a-it", "a-mk"]
    assert e.ziel_id == "z-1"


def test_unbekannte_schluessel_fallen_weg():
    vorher = entwurf_ergaenzen(Entwurf(), VOLL, ABT, ZIELE)
    fremd = {"stand": "angenommen", "prozent": 100, "empfehlung": "annehmen", "rang": 1, "bestaetigt": True,
             "ziel_id": "z-2", "vorhaben_id": "p-1", "projektleitung_id": "m-1", "punkte": 120}
    assert entwurf_ergaenzen(vorher, fremd, ABT, ZIELE) == vorher
    # Kein Datenweg nimmt Prozent, Empfehlung, Rang oder Stand vom Modell an.
    felder = {f.name for f in dataclasses.fields(Entwurf)}
    assert not felder & {"stand", "prozent", "empfehlung", "rang", "bestaetigt", "punkte"}


def test_keine_geldfelder():
    for klasse in (Nachricht, EntwurfBeleg, Entwurf, Gespraech, GespraechsUnterlage, FuehrerAntwort):
        for f in dataclasses.fields(klasse):
            assert not any(wort in f.name for wort in ("iban", "konto", "summe", "kosten", "tagessatz")), f.name


# --- entwurf_fehlt und angaben_aus -----------------------------------------------------------

def test_entwurf_fehlt_wie_eingang():
    assert entwurf_fehlt(Entwurf()) == tuple(FEHLT_SATZ)
    e = entwurf_ergaenzen(Entwurf(), VOLL, ABT, ZIELE)
    assert entwurf_fehlt(e) == ()
    assert entwurf_fehlt(dataclasses.replace(e, belege=(EntwurfBeleg("risiko", "a", "b"),))) == ("nutzen_beleg",)


def test_angaben_aus():
    e = entwurf_ergaenzen(Entwurf(), {**VOLL, "ziel_text": "Jede Kampagne ist messbar."}, ABT, ZIELE)
    angaben = angaben_aus(e)
    assert angaben_pruefen(angaben) is None
    assert (angaben.name, angaben.art, angaben.ziel_id, angaben.wunschtermin) == (
        "Rücksendung im Portal", "intern", "z-2", date(2027, 6, 30))
    assert angaben.aufwaende == (AufwandsAngabe("a-it", 20, "2027-01", "2027-03"),)
    with pytest.raises(ValueError):
        angaben_aus(Entwurf())


def test_angaben_aus_ohne_name_und_art():
    """Name und Art fragt kein Fuehrer ab: der Name kommt dann aus dem Ziel, die Art ist intern."""
    e = entwurf_ergaenzen(Entwurf(), {k: v for k, v in VOLL.items() if k not in ("name", "art")}, ABT, ZIELE)
    assert entwurf_fehlt(e) == ()
    angaben = angaben_aus(e)
    assert (angaben.name, angaben.art) == ("Kunden melden Rücksendungen selbst an.", "intern")
    lang = angaben_aus(dataclasses.replace(e, ziel="z" * 200))
    assert len(lang.name) == 120 and angaben_pruefen(lang) is None


def test_entwurf_als_teile_kommt_zurueck():
    e = entwurf_ergaenzen(Entwurf(), {**VOLL, "ziel_text": "Jede Kampagne ist messbar."}, ABT, ZIELE)
    namen = {v: k for k, v in ABT.items()}
    texte = {v: k for k, v in ZIELE.items()}
    teile = entwurf_als_teile(e, namen, texte)
    assert teile["aufwaende"][0]["abteilung"] == "IT" and teile["ziel_text"] == "Jede Kampagne ist messbar."
    assert teile["wunschtermin"] == "2027-06-30"
    assert entwurf_ergaenzen(Entwurf(), teile, ABT, ZIELE) == e


# --- Beispiel-Fuehrer ------------------------------------------------------------------------

ANTWORTEN = (
    "Kunden melden Rücksendungen selbst im Portal an.",   # ziel
    "Kundenservice",                                      # auftraggeber
    "Weniger Anrufe im Kundenservice.",                   # nutzen
    "Anrufstatistik 2026 | Ablage Kundenservice",         # nutzen_beleg
    "Marketing, 20, 2027-01, 2027-03",                    # aufwand
    "2027-06-30",                                         # wunschtermin
    "Nach drei Monaten nutzen weniger als 10 % das Formular.",  # abbruchkriterien
    "Kundenservice und Kunden",                           # profiteure
)


def schritt(s, gid):
    """Ein Schritt wie im Hintergrund des Dienstes: Unterlage, Fuehrer, Entwurf ergaenzen, Antwort speichern."""
    g = s.gespraech(ORG, gid)
    abteilungen = {a.id: a.name for a in s.abteilungen(ORG)}
    ziele = {z.id: z.text for z in s.ziele(ORG)}
    antwort = BeispielFuehrer().antworten(unterlage_bauen(g, abteilungen, ziele, T.date()))
    entwurf = entwurf_ergaenzen(g.entwurf, antwort.teile, {n: i for i, n in abteilungen.items()},
                                {t: i for i, t in ziele.items()})
    return s.antwort_speichern(ORG, gid, antwort.text, entwurf, T, g.wartet_seit)


def sagen(s, gid, text):
    s.nachricht_annehmen(ORG, gid, kennung(s, "Milo"), text, T)
    return schritt(s, gid)


def test_beispiel_fuehrer_fuehrt_durch():
    s = firma()
    g = s.gespraech_beginnen(ORG, kennung(s, "Milo"), T)
    g = sagen(s, g.id, "Ich möchte ein Vorhaben einreichen.")
    assert g.nachrichten[-1].text == FRAGE["ziel"] and g.entwurf == Entwurf()
    for i, antwort in enumerate(ANTWORTEN):
        g = sagen(s, g.id, antwort)
        fehlt = entwurf_fehlt(g.entwurf)
        assert len(fehlt) == 7 - i
        assert g.nachrichten[-1].text == (FRAGE[fehlt[0]] if fehlt else FERTIG)
    assert entwurf_fehlt(g.entwurf) == () and g.stand == "offen"
    e = g.entwurf
    assert (e.ziel, e.wunschtermin, e.profiteure) == (ANTWORTEN[0], date(2027, 6, 30), ANTWORTEN[7])
    assert e.aufwaende == (AufwandsAngabe(kennung(s, "Marketing"), 20, "2027-01", "2027-03"),)
    assert e.belege == (EntwurfBeleg("nutzen", "Anrufstatistik 2026", "Ablage Kundenservice"),)
    # Steht alles, bleibt es bei dem Satz und am Entwurf aendert sich nichts.
    assert sagen(s, g.id, "Und jetzt?").nachrichten[-1].text == FERTIG
    assert s.gespraech(ORG, g.id).entwurf == e


def test_beispiel_fuehrer_fragt_bei_falscher_form_noch_einmal():
    s = firma()
    g = s.gespraech_beginnen(ORG, kennung(s, "Milo"), T)
    for antwort in ("Hallo", *ANTWORTEN[:4], "Marketing mit 20 Tagen"):
        g = sagen(s, g.id, antwort)
    assert entwurf_fehlt(g.entwurf)[0] == "aufwand" and g.nachrichten[-1].text == FRAGE["aufwand"]
    g = sagen(s, g.id, "Abteilung gibt es nicht, 20, 2027-01, 2027-03")
    assert entwurf_fehlt(g.entwurf)[0] == "aufwand"
    g = sagen(s, g.id, ANTWORTEN[4])
    assert entwurf_fehlt(g.entwurf)[0] == "wunschtermin"


def test_beispiel_fuehrer_ist_fest():
    assert BeispielFuehrer.kennung == "vorfuehrung"
    assert set(FRAGE) == set(FEHLT_SATZ)
    unterlage = GespraechsUnterlage(nachrichten=(("person", "Hallo"),), entwurf={}, fehlt=tuple(FEHLT_SATZ),
                                    abteilungen=("IT",), ziele=(), heute=T.date())
    erste = BeispielFuehrer().antworten(unterlage)
    assert erste == BeispielFuehrer().antworten(unterlage) == FuehrerAntwort(FRAGE["ziel"], {})


def test_unterlage_nur_aus_dem_gespraech():
    s = firma()
    g = s.gespraech_beginnen(ORG, kennung(s, "Milo"), T)
    g = sagen(s, g.id, "Hallo")
    u = unterlage_bauen(g, {a.id: a.name for a in s.abteilungen(ORG)}, {}, T.date())
    assert u.nachrichten == (("person", "Hallo"), ("agent", FRAGE["ziel"]))
    assert u.abteilungen == ("IT", "Kundenservice", "Marketing") and u.ziele == ()
    assert u.fehlt == tuple(FEHLT_SATZ) and u.heute == T.date()
    assert kennung(s, "Milo") not in repr(u)

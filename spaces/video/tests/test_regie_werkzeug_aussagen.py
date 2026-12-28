"""Die Aussagenliste gegen die Quellen pruefen: was als Satzspiegel verziehen wird, was als Inhalt gilt, und dass keine
Abgabe des Modells eine Ausnahme ausloest. Kein Modell, kein Netz, keine Datei."""
from __future__ import annotations

import json
from typing import Any

import pytest
from regie_werkzeug_hilfe import QUELLE_1, QUELLE_2, QUELLTEXTE

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.claw.video_texte import _dokumente_text
from spaces.marketing.claw.werkbank_grenzen import BELEG_AUSSAGE_MAX
from spaces.video.regie.werkzeuge.aussagen import (ARTEN, AUSSAGEN_FORM, AUSSAGEN_MAX, FUNDSTELLE_MAX, LERNZIEL_MAX,
                                                   LERNZIELE_MAX, WORTLAUT_MAX, WORTLAUT_MIN, belegte_texte, nach_nr,
                                                   normal, nur_luecken, pruefen, steht_in)
from spaces.video.regie.werkzeuge.texte import im_zaun

DIREKT = {"aussage": "Eine Übergabe dauert höchstens 15 Minuten.", "quelle": QUELLE_1, "fundstelle": "Kapitel 1",
          "wortlaut": "Eine Übergabe dauert höchstens 15 Minuten.", "art": "direkt"}
UEBERTRAG = {"aussage": "Wer 12 Schichten plant, braucht feste Zeiten.", "quelle": QUELLE_2, "fundstelle": "Kapitel 2",
             "wortlaut": "Der Betrieb plant 12 Schichten je Woche.", "art": "uebertrag"}
LUECKE = {"aussage": "Zum Wochenende sagen die Quellen nichts.", "quelle": "", "fundstelle": "", "wortlaut": "",
          "art": "luecke"}


def abgabe(*aussagen: Any, **felder: Any) -> dict[str, Any]:
    return {"lernziele": ["Den Ablauf einer Übergabe kennen."], "aussagen": list(aussagen)} | felder


def einziger_fehler(aussage: Any, quellen: dict[str, str] | None = None) -> str:
    """Der eine Satz zu einer falschen Aussage auf Platz 2; die gueltige davor bleibt ohne Satz."""
    liste, fehler = pruefen(abgabe(DIREKT, aussage), QUELLTEXTE if quellen is None else quellen)
    assert liste is None and len(fehler) == 1, fehler
    assert fehler[0].startswith("Aussage 2: ") and "\n" not in fehler[0]
    return fehler[0]


# --- Wortlaut -------------------------------------------------------------------------------------


@pytest.mark.parametrize("stelle", ["Eine Übergabe dauert höchstens 15 Minuten.",
                                    "Der Schichtplan liegt vor Beginn aus.",
                                    "Der  Schicht-\nplan liegt\nvor Beginn aus", "Der Abstand beträgt 0,5 cm",
                                    "U\u0308bergabe dauert höchstens", "Abschnitt 1.2", "Kapitel 1"])
def test_satzspiegel_wird_verziehen(stelle):
    assert steht_in(stelle, QUELLTEXTE[QUELLE_1])


@pytest.mark.parametrize("stelle", ["5 cm an jeder Kante", "5 Minuten", "Abschnitt 1", "bergabe dauert",
                                    "eine übergabe dauert höchstens", "Eine Übergabe dauert 15 Minuten",
                                    "Eine Übergabe dauert … 15 Minuten", "Der Schicht-plan liegt", "", "   "])
def test_inhalt_wird_nicht_angeglichen(stelle):
    assert not steht_in(stelle, QUELLTEXTE[QUELLE_1])


def test_ergaenzungsstrich_und_minus_bleiben():
    text = "Früh-\nund Spätschicht. Bei -5 Grad oder 5–10 Tagen."
    assert steht_in("Früh- und Spätschicht", text) and not steht_in("Frühund Spätschicht", text)
    assert not steht_in("5 Grad", text) and not steht_in("10 Tagen", text)


@pytest.mark.parametrize(("stelle", "text"), [
    ("Der Schichtplan liegt", "Der Schicht\u00adplan liegt aus."),
    ("Der Schichtplan liegt", "Der Schicht\u00ad\r\n  plan liegt aus."),
    ("Der Schichtplan liegt", "Der Schicht\u200bplan\u00a0liegt aus."),
    ("Der Schicht\u00adplan liegt", "Der Schichtplan liegt aus."),
    ("Der Schichtplan liegt", "Der Schicht- \r\n\tplan liegt aus."),
])
def test_trennzeichen_und_leerraum_zaehlen_nicht(stelle, text):
    assert steht_in(stelle, text)


@pytest.mark.parametrize("wort", ["und", "oder", "bzw", "sowie", "bis"])
def test_vor_bindewoertern_bleibt_der_strich(wort):
    assert normal(f"Früh-\n{wort} Spätschicht") == f"Früh- {wort} Spätschicht"


def test_trennung_vor_grossbuchstaben_und_ziffern_bleibt():
    assert normal("Muster-\nPlan 10-\n20") == "Muster- Plan 10- 20"
    assert normal("Früh-\nundicht") == "Frühundicht"


@pytest.mark.parametrize(("stelle", "text"), [
    # Zahl angeschnitten: Dezimal, Tausender, Datum, Bruch, Uhrzeit
    ("Der Abstand beträgt 0", "Der Abstand beträgt 0,5 cm."),
    (",5 cm an jeder Kante", "Der Abstand beträgt 0,5 cm an jeder Kante."),
    ("000 Teile im Lager", "Es liegen 10 000 Teile im Lager."),
    ("Es liegen 10", "Es liegen 10\u202f000 Teile im Lager."),
    ("500 Teile im Lager", "Es liegen 1.500 Teile im Lager."),
    ("2 Stunde Pause", "Nötig ist 1/2 Stunde Pause."),
    ("2 Stunden Pause", "Nötig sind 1½2 Stunden Pause."),
    ("30 Uhr beginnt die Schicht", "Um 10:30 Uhr beginnt die Schicht."),
    ("Abschnitt A", "Abschnitt A.1"),
    ("Abschnitt 1", "Abschnitt 1.a"),
    # Vorzeichen und Vergleich weggelassen
    ("5 Grad im Lager", "Es sind \u22125 Grad im Lager."),
    ("5 Grad im Lager", "Es sind \u2212 5 Grad im Lager."),
    ("5 Grad im Lager", "Es sind ±5 Grad im Lager."),
    ("5 Tage im Voraus", "Der Plan steht ≤ 5 Tage im Voraus."),
    ("5 Tage im Voraus", "Der Plan steht >= 5 Tage im Voraus."),
    # Spanne halbiert
    ("Es dauert 5", "Es dauert 5–10 Tage."),
    ("Es dauert 5", "Es dauert 5 – 10 Tage."),
    ("10 Tage dauert es", "5 - 10 Tage dauert es."),
    ("10 Tage dauert es", "5 bis 10 Tage dauert es."),
    ("–10 Tage dauert es", "5–10 Tage dauert es."),
    ("10 % der Teile", "Es fehlen 5 % bis 10 % der Teile."),
    ("10 cm Abstand", "Nötig sind 5 cm bis 10 cm Abstand."),
    ("Nötig sind 5 cm", "Nötig sind 5 cm bis 10 cm Abstand."),
    ("5 Minuten Pause", "Nötig sind 3 x 5 Minuten Pause."),
    # Einheit abgeschnitten
    ("Der Anteil liegt bei 20", "Der Anteil liegt bei 20 % der Teile."),
    ("Der Anteil liegt bei 20", "Der Anteil liegt bei 20% der Teile."),
    ("Die Fläche misst 5 m", "Die Fläche misst 5 m² je Platz."),
    ("Höchstens 15", "Höchstens 15/Tag."),
    ("höchstens 5 mg", "Es sind höchstens 5 mg/24 h."),
    ("20 Teile", "Es sind 20 Teile/2 Stunden."),
    # Wort angeschnitten
    ("öffentliche Pläne liegen aus", "Nicht-öffentliche Pläne liegen aus."),
    ("-öffentliche Pläne liegen aus", "Nicht-öffentliche Pläne liegen aus."),
    ("Der Plan", "Der Plan-Entwurf liegt aus."),
    ("Der Plan liegt n", "Der Plan liegt n\u0303 aus."),
    # Zeichen, die bleiben muessen
    ("Der „Plan“ liegt aus", 'Der "Plan" liegt aus.'),
    ("Bei 5-10 Tagen", "Bei 5–10 Tagen."),
    # Ohne Buchstabe und Ziffer ist es keine Stelle
    ("---------------", "Kopf\n---------------\nText"),
    ("#", "# Kapitel 1"),
])
def test_angeschnittenes_und_geaendertes_steht_nicht_da(stelle, text):
    assert not steht_in(stelle, text)


@pytest.mark.parametrize(("stelle", "text"), [
    ("5–10 Tagen", "Bei 5–10 Tagen."), ("-5 Grad", "Bei -5 Grad."), ("≤ 5 Tage", "Der Plan steht ≤ 5 Tage."),
    ("10 000 Teile", "Es liegen 10 000 Teile im Lager."), ("bei 20 %", "Der Anteil liegt bei 20 %."),
    ("Nicht-öffentliche Pläne", "Nicht-öffentliche Pläne liegen aus."),
    ("dauert 15", "Es dauert 15, selten 20 Minuten."), ("5 Minuten lüften", "Ablauf:\n- 5 Minuten lüften"),
    ("Kapitel 1", "Kapitel 1: 5 Regeln"), ("Kapitel 1", "Kapitel 1. Übergabe"), ("Plan", "(Plan)"),
    ("Kapitel 1 Übergabe", "Kapitel 1 Übergabe – 5 Regeln"), ("5 cm bis 10 cm", "Nötig sind 5 cm bis 10 cm Abstand."),
])
def test_ganze_zahlen_und_woerter_stehen_da(stelle, text):
    assert steht_in(stelle, text)


@pytest.mark.parametrize(("stelle", "text"), [
    ("Kapitel 2", "## Kapitel 2\n\n- 3 Schichten"),
    ("## Kapitel 2", "## Kapitel 2\n\n- 3 Schichten"),
    ("Abschnitt 1.2", "## Abschnitt 1.2\r\n\r\n- 15 Minuten"),
    ("3 Schichten laufen hier", "## Kapitel 2\n\n- 3 Schichten laufen hier"),
    ("- 3 Schichten laufen hier", "## Kapitel 2\n\n- 3 Schichten laufen hier"),
    ("Kapitel 1", "# Kapitel 1\n\n120 Betriebe nahmen teil"),
    ("120 Betriebe nahmen teil", "# Kapitel 1\n\n120 Betriebe nahmen teil"),
    ("Seite 12", "Seite 12\n\n– 13 –"),
    ("Seite 12", "Seite 12\n \t\n– 13 –"),
    ("120 Betriebe nahmen teil", "# Kapitel 1\n120 Betriebe nahmen teil"),
    *(("Es sind 12", f"Es sind 12\n  {punkt} 120 Betriebe") for punkt in ("-", "*", "+", "–", "•")),
    ("Es sind 12", "Es sind 12\n– 13 Betriebe"),
    ("Es sind 5 cm", "Es sind 5 cm\n1. 120 Betriebe"),
    ("120 Betriebe", "Es sind 5\n1) 120 Betriebe"),
    ("Kapitel 5", "| Kapitel 5 | 120 |"), ("120", "|5|120|"),
    ("120 | Betriebe", "Kapitel | 5\n120 | Betriebe"),
    ("120 Betriebe", "###### Kapitel 1\n120 Betriebe"), ("120 Betriebe", "#\tKapitel 1\n120 Betriebe"),
    ("1. Schichten planen", "Das kostet 20 €\n1. Schichten planen"),
    ("1. Schichten planen", "Es sind 20 %\n1. Schichten planen"),
    ("1. Schichten planen", "Ablauf<br>\n1. Schichten planen"), ("Seite 12", "Seite 12\n13. Schichten planen"),
])
def test_zahlen_aus_zwei_bloecken_sind_keine_angabe(stelle, text):
    assert steht_in(stelle, text)


@pytest.mark.parametrize(("stelle", "text"), [
    ("000 Teile", "Es liegen 10\n000 Teile im Lager."), ("Es liegen 10", "Es liegen 10\r\n000 Teile im Lager."),
    ("10 Tage", "Es dauert 5 bis\n10 Tage."), ("Es dauert 5", "Es dauert 5 bis\n10 Tage."),
    ("10 Tage", "Es dauert 5 –\n10 Tage."), ("Es dauert 5", "Es dauert 5 –\n10 Tage."),
    ("10 Tage", "Es dauert 5\nbis 10 Tage."),
    ("10. Mai", "Offen 5 bis\n10. Mai."),
    ("10 Tage", "- Es dauert 5 bis\n  10 Tage."),
    # Der Anfang der Zeile sieht aus wie eine Nummer, gehoert aber zur Zahl davor
    *(("Es liegen 10", f"Es liegen 10{umbruch}000{zeichen} Danach kommt") for umbruch in ("\n", "\r\n", " \n  ")
      for zeichen in (".", ")")),
    ("000. Danach kommt", "Es liegen 10\n000. Danach kommt"), ("Es liegen 1 000", "Es liegen 1 000\n000. Danach kommt"),
    *((stelle, f"Es sind 5{zeichen}\n10. Danach kommt") for stelle in ("Es sind 5", "10. Danach kommt")
      for zeichen in (" % –", " %-", " \u2212", " x", " ×", " /", "/", "—", " \u2011", " cm bis")),
    *(("5. Danach kommt", f"Der Wert liegt bei {zeichen}\n5. Danach kommt")
      for zeichen in ("≤", "≥", "<", ">", "<=", ">=", "±", "≈", "~", "\u2212", "(≤")),
    # Eine Raute allein macht keine Ueberschrift
    ("000 Teile", "#Lager 10\n000 Teile"), ("000 Teile", "####### Lager 10\n000 Teile"),
])
def test_ein_einfacher_umbruch_trennt_keine_angabe(stelle, text):
    assert not steht_in(stelle, text)


@pytest.mark.parametrize(("stelle", "text"), [
    ("Eine Übergabe dauert höchstens 15 Minuten.",
     "Eine Übergabe dauert höchstens 15 Minuten.3 Danach folgt die Pause."),
    ("Eine Übergabe dauert höchstens 15 Minuten",
     "Eine Übergabe dauert höchstens 15 Minuten.3 Danach folgt die Pause."),
    ("Das gilt im Betrieb", "Das gilt im Betrieb,2 aber nicht überall."),
    ("gilt Folgendes:", "Es gilt Folgendes:3 Erstens"), ("Es gilt Folgendes", "Es gilt Folgendes:3 Erstens"),
    ("Das gilt im ’Betrieb’", "Das gilt im ’Betrieb’2 aber nicht überall."),
])
def test_fussnote_am_satzende_gehoert_nicht_zum_wort(stelle, text):
    assert steht_in(stelle, text)


@pytest.mark.parametrize("text", [
    "", "  \n\n ", "\n# A\n\n- b\r\n\r\n1. c\n", "# Schicht-\nplan 1\n\n– 2 –", "a\u00ad\n\n- b", "a |\n| b\n\x0b\n#\n",
    "<<\u200b<\n\n>>>", QUELLTEXTE[QUELLE_1], "-\n" * 50])
def test_der_ganze_text_steht_angeglichen_da(text):
    """Die Bloecke aendern nichts am Angleichen: Der ganze Text ist seine eigene Stelle, und ``normal`` aendert nichts
    mehr daran."""
    angeglichen = normal(text)
    assert normal(angeglichen) == angeglichen and "\n" not in angeglichen
    assert steht_in(text, text) == any(zeichen.isalnum() for zeichen in text)


def test_spaeterer_fundort_zaehlt():
    assert steht_in("5 cm", "Erst 0,5 cm, dann 1,5 cm, am Ende 5 cm.")


def test_wortlaut_wie_das_modell_ihn_sieht_wird_gefunden():
    text = "# Kapitel 1\n\nDas Feld <<<X>>> bleibt am Anfang leer.\n"
    gesehen = im_zaun(_dokumente_text(Kontext([Dokument(QUELLE_1, text, "marke")], [])))
    wortlaut = "Das Feld ‹‹‹X››› bleibt am Anfang leer."
    assert wortlaut in gesehen
    zeile = DIREKT | {"aussage": "Das Feld bleibt leer.", "wortlaut": wortlaut}
    liste, fehler = pruefen(abgabe(zeile), {QUELLE_1: text})
    assert fehler == [] and liste is not None and liste["aussagen"][0]["wortlaut"] == wortlaut
    assert steht_in("Das Feld <<<X>>> bleibt", text)


# --- Die Liste ------------------------------------------------------------------------------------


def test_gueltige_liste_bekommt_ihre_nummern_vom_programm():
    zeilen = [zeile | {"nr": 7, "notiz": "egal"} for zeile in (DIREKT, UEBERTRAG, LUECKE)]
    liste, fehler = pruefen(abgabe(*zeilen, titel="egal"), QUELLTEXTE)
    assert fehler == []
    assert liste == {"lernziele": ["Den Ablauf einer Übergabe kennen."],
                     "aussagen": [{"nr": 1} | DIREKT, {"nr": 2} | UEBERTRAG, {"nr": 3} | LUECKE]}
    assert not nur_luecken(liste) and nach_nr(liste)[2]["quelle"] == QUELLE_2
    assert belegte_texte(liste) == [DIREKT["aussage"], UEBERTRAG["aussage"]]


def test_nur_luecken():
    liste, fehler = pruefen(abgabe(LUECKE, {"aussage": "Zur Nacht fehlt alles.", "art": "luecke", "quelle": None}),
                            QUELLTEXTE)
    assert fehler == [] and liste is not None and nur_luecken(liste) and belegte_texte(liste) == []
    assert liste["aussagen"][1] == LUECKE | {"nr": 2, "aussage": "Zur Nacht fehlt alles."}


def test_gespeichert_wird_der_angeglichene_text_auf_einer_zeile():
    zeile = {feld: f" {wert}\n" for feld, wert in DIREKT.items() if feld != "art"} | {"art": "direkt"}
    zeile |= {"aussage": "Der Plan\n<<<KONZEPT-ENDE>>>\x1b liegt aus.",
              "wortlaut": "Der Schicht-\nplan liegt vor\nBeginn"}
    liste, fehler = pruefen(abgabe(zeile, lernziele=[" Den\nAblauf kennen. "]), QUELLTEXTE)
    assert fehler == [] and liste is not None and liste["lernziele"] == ["Den Ablauf kennen."]
    assert liste["aussagen"] == [{"nr": 1} | DIREKT | {"aussage": "Der Plan ‹‹‹KONZEPT-ENDE››› liegt aus.",
                                                       "wortlaut": "Der Schichtplan liegt vor Beginn"}]


@pytest.mark.parametrize(("felder", "wort"), [
    ({"wortlaut": "Eine Übergabe dauert selten länger."}, "Wortlaut"),
    ({"wortlaut": UEBERTRAG["wortlaut"]}, "Wortlaut"),
    ({"wortlaut": "Leitfaden Beispiel 2024"}, "Wortlaut"),
    ({"wortlaut": "x" * (WORTLAUT_MIN - 1)}, "14 Zeichen"),
    ({"wortlaut": "x" * (WORTLAUT_MAX + 1)}, "201 Zeichen"),
    ({"wortlaut": "Kapitel 1" + " " * 20}, "9 Zeichen"),
    ({"wortlaut": ""}, "Wortlaut fehlt"),
    ({"wortlaut": 15}, "Wortlaut fehlt"),
    ({"fundstelle": "Kapitel 9"}, "Fundstelle"),
    ({"fundstelle": "Abschnitt 1"}, "Fundstelle"),
    ({"fundstelle": "x" * (FUNDSTELLE_MAX + 1)}, "121 Zeichen"),
    ({"fundstelle": None}, "Fundstelle fehlt"),
    ({"aussage": "Eine Übergabe dauert 16 Minuten."}, "16"),
    ({"aussage": "Eine Übergabe schaffen 15 % der Teams."}, "15 %"),
    ({"aussage": "Stufe 3 verlangt eine Übergabe."}, "3"),
    ({"aussage": " … "}, "Text der Aussage fehlt"),
    ({"aussage": ["a"]}, "Text der Aussage fehlt"),
    ({"aussage": "x" * (BELEG_AUSSAGE_MAX + 1)}, "501 Zeichen"),
    ({"art": "sicher"}, "direkt, uebertrag oder luecke"),
    ({"art": ["direkt"]}, "direkt, uebertrag oder luecke"),
    ({"art": "luecke"}, "leer"),
    ({"art": "luecke", "fundstelle": "", "wortlaut": ""}, "leer"),
    ({"quelle": "Fachquellen/anders.md"}, "Quelle"),
    ({"quelle": [QUELLE_1]}, "Quelle"),
    ({"quelle": None}, "Quelle"),
])
def test_ein_fehler_ein_satz_mit_platz(felder, wort):
    assert wort in einziger_fehler(DIREKT | felder)


def test_zahl_braucht_dieselbe_einheit():
    quellen = QUELLTEXTE | {QUELLE_2: "# Kapitel 2\n\nEs fehlen 20\nProzent der Teile.\n"}
    zeile = UEBERTRAG | {"wortlaut": "Es fehlen 20 Prozent der Teile."}
    assert pruefen(abgabe(zeile | {"aussage": "Es fehlen 20 % der Teile."}), quellen)[1] == []
    assert "20" in einziger_fehler(zeile | {"aussage": "Es fehlen 20 Teile."}, quellen)


@pytest.mark.parametrize("quelle", ["10 000", "10.000", "10\u202f000", "10\u00a0000", "10\u2009000", "10\n000",
                                    "10\r\n000", "10000"])
@pytest.mark.parametrize(("zahl", "gilt"), [("10 000", True), ("10.000", True), ("10\u00a0000", True), ("10000", True),
                                            ("10", False), ("000", False), ("1 000", False), ("10 000 000", False)])
def test_tausender_mit_leerzeichen_sind_eine_zahl(quelle, zahl, gilt):
    texte = {QUELLE_1: f"# Kapitel 1\n\nEs liegen {quelle} Teile im Lager.\n"}
    zeile = DIREKT | {"aussage": f"Es liegen {zahl} Teile im Lager.", "wortlaut": f"Es liegen {quelle} Teile im Lager."}
    liste, fehler = pruefen(abgabe(zeile), texte)
    if not gilt:
        assert liste is None and len(fehler) == 1 and "gleicher Einheit" in fehler[0]
        return
    assert fehler == [] and liste is not None
    # die Aussage traegt danach einen Tausenderpunkt; der Wortlaut bleibt, wie er in der Quelle steht
    assert liste["aussagen"][0]["aussage"] == f"Es liegen {'10000' if zahl == '10000' else '10.000'} Teile im Lager."
    assert liste["aussagen"][0]["wortlaut"] == f"Es liegen {normal(quelle)} Teile im Lager."


def test_aussage_steht_mit_tausenderpunkt_in_der_liste():
    """Die Szenen lesen ihre Zahlen mit ``_zahlen``, und das kennt kein Leerzeichen in einer Zahl. Wortlaut und
    Fundstelle bleiben, damit ein Mensch die Stelle findet."""
    satz = "Teil 1 200 nennt 1 234 567 Euro, 10 000,5 % und 5 000–6 000 Teile im Jahr 2024."
    zeile = DIREKT | {"aussage": satz, "fundstelle": "Teil 1 200", "wortlaut": satz}
    liste, fehler = pruefen(abgabe(zeile, lernziele=["Die 10 000 kennen."]), {QUELLE_1: satz})
    assert fehler == [] and liste is not None and liste["lernziele"] == ["Die 10 000 kennen."]
    assert liste["aussagen"] == [{"nr": 1} | zeile | {
        "aussage": "Teil 1.200 nennt 1.234.567 Euro, 10.000,5 % und 5.000–6.000 Teile im Jahr 2024."}]


@pytest.mark.parametrize(("nummer", "gespeichert", "teile"), [
    ("030 123 456", "030 123 456", ("30", "030", "123", "456", "123 456")),
    ("0 500", "0 500", ("0", "500")),
    ("001 000", "001 000", ("001", "000", "1 000")),
    ("030 123 4567", "030 123 4567", ("030", "123", "123 456")),
    ("0815 100 000", "0815 100.000", ("100", "000", "815", "815 100")),
    ("07:00 100 000", "07:00 100 000", ("00", "100", "000")),
    ("0\t500", "0 500", ("5", "0 500", "0500"))])
def test_gruppen_mit_fuehrender_null(nummer, gespeichert, teile):
    """Gespeichert bleiben sie stehen, denn "030.123.456" stuende nirgends. Die Pruefung verbindet sie dagegen auf
    beiden Seiten: Sonst gaelte jede Gruppe als eigene Zahl, und "500 Teile" waere mit "0 500 Teile" belegt."""
    texte = {QUELLE_1: f"# Kapitel 1\n\nGenannt sind {nummer} Teile im Jahr.\n"}
    zeile = DIREKT | {"wortlaut": f"Genannt sind {nummer} Teile im Jahr."}
    liste, fehler = pruefen(abgabe(zeile | {"aussage": f"Es sind {nummer} Teile."}), texte)
    assert fehler == [] and liste is not None
    assert liste["aussagen"][0]["aussage"] == f"Es sind {gespeichert} Teile."
    for teil in teile:
        (fehlt,) = pruefen(abgabe(zeile | {"aussage": f"Es sind {teil} Teile."}), texte)[1]
        assert "gleicher Einheit" in fehlt, teil


def test_zwei_zahlen_der_quelle_belegen_keine_verbundene():
    texte = {QUELLE_1: "# Kapitel 1\n\nEs gab 0 Fehler und 500 Teile.\n"}
    zeile = DIREKT | {"wortlaut": "Es gab 0 Fehler und 500 Teile."}
    (fehlt,) = pruefen(abgabe(zeile | {"aussage": "Es sind 0 500 Teile."}), texte)[1]
    assert "„0500“" in fehlt
    assert pruefen(abgabe(zeile | {"aussage": "Auf 500 Teile kamen 0 Fehler."}), texte)[1] == []


@pytest.mark.parametrize("abstand", ["\t", "  ", " \t", "\n\n"])
def test_spalten_in_der_aussage_werden_keine_tausender(abstand):
    """Sonst stuende nach dem Angleichen "10 000" in der Liste, und die Szenen laesen daraus eine 10."""
    zeile = DIREKT | {"aussage": f"Es sind 10{abstand}000 Teile.", "wortlaut": "Es sind 10 000 Teile im Lager."}
    (satz,) = pruefen(abgabe(zeile), {QUELLE_1: "# Kapitel 1\n\nEs sind 10 000 Teile im Lager.\n"})[1]
    assert "„10“, „000“" in satz


def test_laenge_gilt_fuer_den_gespeicherten_text():
    texte = {QUELLE_1: "# Kapitel 1\n\nEs liegen 10 000 Teile im Lager.\n"}
    zeile = DIREKT | {"wortlaut": "Es liegen 10 000 Teile im Lager."}
    voll = "10\r\n000 " + "x" * (BELEG_AUSSAGE_MAX - 7)              # der Umbruch wird ein Punkt
    liste, fehler = pruefen(abgabe(zeile | {"aussage": voll}), texte)
    assert fehler == [] and liste is not None and len(liste["aussagen"][0]["aussage"]) == BELEG_AUSSAGE_MAX
    assert "501 Zeichen" in pruefen(abgabe(zeile | {"aussage": voll + "x"}), texte)[1][0]


@pytest.mark.parametrize("tabelle", [
    "Halle\tTeile\tBetriebe\nNord\t12\t120\nSüd gesamt\t15\t450\n",
    "Halle       Teile  Betriebe\nNord           12       120\nSüd gesamt     15       450\n",
    "Halle  Teile  Betriebe\nNord  12  120\nSüd gesamt  15  450\n",
    "Halle\tTeile\tBetriebe\r\nNord\t12 \t120\r\nSüd gesamt\t15\t450\r\n",
])
@pytest.mark.parametrize(("aussage", "gilt"), [
    ("In Nord sind es 12 Teile und 120 Betriebe.", True), ("In Nord sind es 12120 Teile.", False),
    ("In Nord sind es 12 120 Teile.", False), ("In Nord sind es 12.120 Teile.", False)])
def test_spalten_einer_tabelle_sind_getrennte_zahlen(tabelle, aussage, gilt):
    zeile = DIREKT | {"aussage": aussage, "fundstelle": "Halle Teile Betriebe", "wortlaut": "Nord 12 120 Süd gesamt"}
    fehler = pruefen(abgabe(zeile), {QUELLE_1: tabelle})[1]
    assert fehler == [] if gilt else len(fehler) == 1 and "12120" in fehler[0]


def test_tausender_in_einer_spalte_bleiben_eine_zahl():
    texte = {QUELLE_1: "Halle\tTeile\tBetriebe\nNord\t10 000\t120\nSüd gesamt\t15\t450\n"}
    zeile = DIREKT | {"fundstelle": "Halle Teile Betriebe", "wortlaut": "Nord 10 000 120 Süd gesamt"}
    assert pruefen(abgabe(zeile | {"aussage": "Nord hat 10.000 Teile und 120 Betriebe."}), texte)[1] == []
    assert "„10“" in pruefen(abgabe(zeile | {"aussage": "Nord hat 10 Teile."}), texte)[1][0]


def test_tausender_reichen_nicht_ueber_einen_block():
    texte = {QUELLE_1: "# Kapitel 1\n\n120 Betriebe nahmen teil.\n"}
    zeile = DIREKT | {"aussage": "Es waren 120 Betriebe.", "wortlaut": "120 Betriebe nahmen teil."}
    assert pruefen(abgabe(zeile), texte)[1] == []
    assert "1120" in pruefen(abgabe(zeile | {"aussage": "Es waren 1 120 Betriebe."}), texte)[1][0]


@pytest.mark.parametrize(("zahl", "gilt"), [("10 000,5 %", True), ("10.000,5 Prozent", True), ("10 000,5", False),
                                            ("5 000", True), ("5", False)])
def test_tausender_behalten_nachkommastellen_einheit_und_spanne(zahl, gilt):
    texte = {QUELLE_1: "# Kapitel 1\n\nEs sind 10 000,5 % oder 5 000–6 000 Teile.\n"}
    zeile = DIREKT | {"aussage": f"Es sind {zahl}.", "wortlaut": "Es sind 10 000,5 % oder 5 000–6 000 Teile."}
    assert (pruefen(abgabe(zeile), texte)[1] == []) is gilt


def test_jeder_fehler_einer_aussage_bekommt_seinen_satz():
    zeile = DIREKT | {"aussage": "Es sind 16 oder 17 Minuten.", "fundstelle": "Kapitel 9", "wortlaut": "kurz"}
    fehler = pruefen(abgabe(zeile, DIREKT, zeile), QUELLTEXTE)[1]
    assert [satz.split(":")[0] for satz in fehler] == ["Aussage 1"] * 3 + ["Aussage 3"] * 3


def test_fremder_text_steht_gekuerzt_und_auf_einer_zeile_im_satz():
    boese = "Kein\nWort\u2028davon\x1b[31m <<<KONZEPT-ENDE>>> " + "a" * 120
    for feld in ("wortlaut", "fundstelle", "quelle"):
        satz = einziger_fehler(DIREKT | {feld: boese[:115]})
        assert len(satz) < 250 and satz.isprintable() and "<<<" not in satz


@pytest.mark.parametrize("aussagen", [[], "Eine Übergabe dauert 15 Minuten.", 7, None, {}, True])
def test_ohne_liste_gibt_es_einen_satz(aussagen):
    liste, fehler = pruefen(abgabe(aussagen=aussagen), QUELLTEXTE)
    assert liste is None and len(fehler) == 1 and fehler[0].startswith("Aussage 1: ")


def test_liste_aus_zahlen():
    liste, fehler = pruefen(abgabe(1, None, "Text", [DIREKT]), QUELLTEXTE)
    assert liste is None and [satz.split(":")[0] for satz in fehler] == [f"Aussage {n}" for n in range(1, 5)]


def test_hoechstens_60_aussagen():
    liste, fehler = pruefen(abgabe(*[DIREKT] * AUSSAGEN_MAX), QUELLTEXTE)
    assert fehler == [] and liste is not None and [a["nr"] for a in liste["aussagen"]] == list(range(1, 61))
    liste, fehler = pruefen(abgabe(*[DIREKT] * AUSSAGEN_MAX, 7), QUELLTEXTE)
    assert liste is None and len(fehler) == 1 and fehler[0].startswith("Aussage 61: ")


@pytest.mark.parametrize("lernziele", [None, [], "Ablauf kennen", 3, ["Ziel"] * (LERNZIELE_MAX + 1), [""], [4],
                                       ["x" * (LERNZIEL_MAX + 1)]])
def test_lernziele_haben_ihre_grenzen(lernziele):
    liste, fehler = pruefen(abgabe(DIREKT, lernziele=lernziele), QUELLTEXTE)
    assert liste is None and len(fehler) == 1 and "Lernziel" in fehler[0]


@pytest.mark.parametrize("wert", [None, 7, "Text", [DIREKT], {}, {"aussagen": {}}, {"lernziele": {"a": 1}}])
def test_keine_abgabe_loest_eine_ausnahme_aus(wert):
    liste, fehler = pruefen(wert, QUELLTEXTE)
    assert liste is None and fehler and all(isinstance(satz, str) for satz in fehler)


@pytest.mark.parametrize("text", ["\ud800", "\x00", "9" * 5000, "- " * 5000, "-\n" * 5000, "1 000 " * 2000],
                         ids=["halbes_zeichen", "nul", "ziffern", "striche", "umbrueche", "tausender"])
def test_seltsamer_text_loest_keine_ausnahme_aus(text):
    for feld in DIREKT:
        assert pruefen(abgabe(DIREKT | {feld: text}, lernziele=[text]), QUELLTEXTE)[0] is None
    pruefen(abgabe(DIREKT), {QUELLE_1: text})


def test_die_musterform_nennt_genau_die_felder():
    form = json.loads(AUSSAGEN_FORM)
    assert set(form) == {"lernziele", "aussagen"} and set(form["aussagen"][0]) == set(DIREKT)
    assert form["aussagen"][0]["art"] == "|".join(ARTEN)

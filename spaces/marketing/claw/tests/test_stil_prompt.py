"""stil_prompt: Texte fuer Lese- und Bild-Aufruf des Stilprofils und der JSON-Leser der Antwort.

Ohne Modell, ohne Netz. Texte und Firmen sind erfunden.
"""
import json

import pytest

from spaces.marketing.claw import stil_prompt, stilprofil
from spaces.marketing.claw.stil_bilder import Bild
from spaces.marketing.claw.stil_prompt import (SYSTEM_BILDER, SYSTEM_LESEN, StilAntwortFehler, antwort_json,
                                               bilder_text, lesen_text)
from spaces.marketing.claw.stilprofil import FRAGE_MAX, MERKMALE, ZWECKE
from spaces.marketing.claw.unterlagen import MAX_ZEICHEN

_A = "unt-" + "a" * 32 + ".pptx"
_B = "unt-" + "b" * 32 + ".pdf"


def _unterlage(dateiname, text, art="pdf", anzeigename="Prospekt.pdf", aufbau=""):
    return {"dateiname": dateiname, "anzeigename": anzeigename, "art": art, "text": text, "aufbau": aufbau}


def _bild(kennung: str, herkunft: str = "Folie 1") -> Bild:
    return Bild(kennung=kennung, endung="png", roh=b"", breite=800, hoehe=600, herkunft=herkunft)


def test_lesen_text_nennt_alle_dateinamen_und_kaestchen():
    text = lesen_text([
        _unterlage(_A, "Die Musterwerk GmbH baut leise Lüfter.", art="folien", anzeigename="Vortrag.pptx",
                   aufbau="Format 16:9\nFolie 1: title oben links"),
        _unterlage(_B, "Wir liefern in 48 Stunden."),
    ])
    for erwartet in (_A, _B, "Vortrag.pptx", "Prospekt.pdf", "Folie 1: title oben links",
                     "Die Musterwerk GmbH baut leise Lüfter.", "Wir liefern in 48 Stunden."):
        assert erwartet in text
    assert text.index(_A) < text.index(_B)
    for zweck in ZWECKE:                       # Antwortform nennt jedes Kaestchen
        assert f'"{zweck}"' in text
    for merkmal, werte in MERKMALE.items():    # und jedes Folien-Merkmal mit allen Werten
        assert f'"{merkmal}"' in text
        for wert in werte:
            assert f'"{wert}"' in text
    for schluessel in ('"unterlagen"', '"dateiname"', '"zwecke"', '"frage"', '"folien"', '"ton"',
                       '"beschreibung"', '"saetze"', '"hooks"', '"fakten"', '"aussage"', '"zitat"'):
        assert schluessel in text


def test_system_lesen_erklaert_kaestchen_und_regeln():
    for zweck in ZWECKE:
        assert f"- {zweck}:" in SYSTEM_LESEN
        assert f"- {zweck}:" in SYSTEM_BILDER
    assert set(stil_prompt.KAESTCHEN) == set(ZWECKE)
    assert "JSON" in SYSTEM_LESEN and "JSON" in SYSTEM_BILDER
    assert "wörtlich" in SYSTEM_LESEN
    assert str(FRAGE_MAX) in SYSTEM_LESEN
    # die Mindestlaenge fuer Woertliches steht im Prompt, aus den Konstanten erzeugt
    assert (f"mindestens {stilprofil.WOERTLICH_MIN_ZEICHEN} Zeichen und {stilprofil.WOERTLICH_MIN_WOERTER} Wörter"
            in SYSTEM_LESEN)
    for werte in MERKMALE.values():
        for wert in werte:
            assert wert in SYSTEM_LESEN


def test_system_lesen_nennt_den_wortanteil_der_fakten(monkeypatch):
    """Die Regel fuer Fakten steht im Prompt, aus FAKT_WORTANTEIL erzeugt; die alte Ein-Wort-Regel nicht mehr."""
    assert ("Mindestens 60 % der Wörter der Aussage (ab 4 Buchstaben) stehen auch im Zitat: die Aussage gibt nur "
            "wieder, was im Zitat steht." in SYSTEM_LESEN)
    assert "Mindestens ein Wort der Aussage" not in SYSTEM_LESEN
    monkeypatch.setattr(stil_prompt, "FAKT_WORTANTEIL", 0.75)
    assert "Mindestens 75 % der Wörter" in stil_prompt._einsetzen(stil_prompt._SYSTEM_LESEN)


def test_system_lesen_erklaert_die_zeilen_freier_formen():
    """Die eingerueckten Zeilen aus `folien_aufbau` (Textfeld, Bild, Balken, Linie, Flaeche) sind erklaert und an
    die Merkmale geknuepft, damit Claude Titellage, Logo-Ecke, Akzent und Dichte zuordnen kann."""
    for wort in ("Textfeld", "Bild klein", "Balken", "Linie", "Fläche", "Formmitte", "„oben links“ ist oben_links",
                 "titel_lage", "logo_ecke", "akzent_form", "dichte"):
        assert wort in SYSTEM_LESEN, wort
    assert "nach den Rändern" in SYSTEM_LESEN                 # waagrecht entscheiden die Raender, im Code
    assert "auch wenn seine Mitte" not in SYSTEM_LESEN       # kein Hilfssatz mehr fuer breite Textfelder


def test_lesen_text_kuerzt_je_unterlage():
    je = MAX_ZEICHEN // 2                       # zwei Unterlagen: je die Haelfte
    lang_a = "A" * (je - 6) + "ENDE_A" + "x" * 5000     # genau je Zeichen bis einschliesslich ENDE_A
    lang_b = "B" * (je - 6) + "ENDE_B" + "y" * 5000
    text = lesen_text([_unterlage(_A, lang_a, art="folien"), _unterlage(_B, lang_b)])
    assert "ENDE_A" in text and "ENDE_B" in text
    assert "ENDE_Ax" not in text and "ENDE_By" not in text
    assert "gekürzt" in text


def test_lesen_text_ungekuerzt_ohne_vermerk_und_ohne_text_hinweis():
    text = lesen_text([_unterlage(_A, "Kurz.", art="folien"), _unterlage(_B, "", art="bild",
                                                                       anzeigename="Figur.png")])
    assert "gekürzt" not in text
    assert "kein lesbarer Text" in text


def test_lesen_text_nennt_das_beigefuegte_bild_je_bild_unterlage():
    _c = "unt-" + "c" * 32 + ".jpg"
    text = lesen_text([_unterlage(_A, "Text.", art="dokument"),
                       {**_unterlage(_B, "", art="bild", anzeigename="Figur.png"), "bild_nr": None},
                       {**_unterlage(_c, "", art="bild", anzeigename="Team.jpg"), "bild_nr": 1}])
    assert "BEIGEFÜGTE BILDER: 1" in text
    b, c = text.index(f"dateiname: {_B}"), text.index(f"dateiname: {_c}")
    assert "bild: nicht beigefügt" in text[b:c] and "bild: beigefügtes Bild 1" in text[c:]
    assert "\nbild:" not in text[:b]                                # Dokumente haben keine Bildzeile
    assert "BEIGEFÜGTE BILDER" not in lesen_text([_unterlage(_A, "Text.", art="dokument")])
    assert 'art "bild"' in SYSTEM_LESEN and "beigefügt" in SYSTEM_LESEN


def test_lesen_text_leere_liste_wirft_nicht():
    assert '"unterlagen"' in lesen_text([])


def test_bilder_text_kennungen_in_reihenfolge():
    kennungen = ["c" * 32, "a" * 32, "b" * 32]
    text = bilder_text([_bild(k, f"Folie {i}") for i, k in enumerate(kennungen, 1)])
    stellen = [text.index(k) for k in kennungen]
    assert stellen == sorted(stellen)
    assert "Bild 1" in text and "Bild 3" in text and "Folie 2" in text and "800" in text
    assert '"bilder"' in text and '"kennung"' in text and '"beschreibung"' in text


def test_antwort_json_mit_zaun():
    d = {"unterlagen": [{"dateiname": _A, "zwecke": ["ton"], "frage": "", "hooks": ["{nicht} geschweift"]}]}
    antwort = "Hier ist das Ergebnis:\n```json\n" + json.dumps(d, ensure_ascii=False) + "\n```\nFertig."
    assert antwort_json(antwort) == d


def test_antwort_json_erstes_gueltiges_objekt():
    assert antwort_json('Vorweg {kein json} dann {"bilder": []} und {"b": 2}') == {"bilder": []}


@pytest.mark.parametrize("antwort", ["", "Ich kann das nicht.", "[1, 2]", "{kaputt", '{"a": }', None])
def test_antwort_json_ohne_objekt_wirft(antwort):
    with pytest.raises(StilAntwortFehler):
        antwort_json(antwort)


def test_korrektur_text_nennt_fehler_und_antwortform():
    text = stil_prompt.korrektur_text("Die Antwort enthält kein gültiges JSON-Objekt.")
    assert "Die Antwort enthält kein gültiges JSON-Objekt." in text
    assert '{"unterlagen": [' in text and "genau einem" in text

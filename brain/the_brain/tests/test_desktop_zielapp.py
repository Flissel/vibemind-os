"""Welche App ein Auftrag meint (core/desktop_zielapp.py)."""
from __future__ import annotations

import sys

import pytest

from core.desktop_zielapp import WOERTER, ziel_app
from test_desktop_schleife import ROOT

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))      # hinten: Vorn könnte ein Ordner der Wurzel einen des Gehirns verdecken

from spaces.desktop.starter.zielapp import ZIELE  # noqa: E402

TEXT, TABELLE, EDITOR = "textverarbeitung", "tabellenkalkulation", "editor"


@pytest.mark.parametrize(("auftrag", "app"), [
    ("Schreibe in Word einen Brief", TEXT),
    ("öffne WINWORD.", TEXT),
    ("Lege ein neues Word-Dokument an!", TEXT),
    ("Speichere die Word-Datei", TEXT),
    ("Setze in der Textverarbeitung die Überschrift fett", TEXT),
    ("Trage in Excel die Summe ein", TABELLE),
    ("Neue Excel-Tabelle: drei Spalten", TABELLE),
    ("Speichere die excel-datei", TABELLE),
    ("Öffne die Tabellenkalkulation", TABELLE),
    ("Öffne den Editor und schreibe Hallo", EDITOR),
    ("Schreibe „Hallo“ in Notepad", EDITOR),
    ("Tippe im Text-Editor eine Zeile", EDITOR),
    ("Nimm den Texteditor", EDITOR),
    ("Nimm den Windows-Editor", EDITOR),
])
def test_eine_app(auftrag, app):
    assert ziel_app(auftrag) == app


@pytest.mark.parametrize(("app", "wort"), [(app, wort) for app, woerter in WOERTER.items() for wort in woerter])
def test_jedes_wort_gilt_in_jeder_schreibweise(app, wort):
    for form in (wort, wort.upper(), wort.title(), f"({wort})", f"„{wort}“,", f"{wort}:"):
        assert ziel_app(f"Nimm {form} bitte") == app
    assert ziel_app(f"Nimm x{wort} bitte") is ziel_app(f"Nimm {wort}x bitte") is None


def test_mehrere_woerter_derselben_app_sind_eine():
    assert ziel_app("Öffne Word und lege ein Word-Dokument an") == TEXT
    assert ziel_app("Word: Speichere die Word-Vorlage") == TEXT


@pytest.mark.parametrize("auftrag", [
    "Kopiere die Tabelle aus Excel nach Word", "Schreibe das Word-Dokument in den Editor", "Word/Excel",
    "Word- und Excel-Datei öffnen", "Übertrage die Word-Tabelle nach Excel",        # nie eine von beiden raten
])
def test_zwei_apps_sind_keine(auftrag):
    assert ziel_app(auftrag) is None


@pytest.mark.parametrize("auftrag", [
    "", "   ", "Mach das Fenster zu", "Öffne WordPress", "Öffne Word-Press", "Ändere mein Passwort",
    "Passwörter zeigen", "Öffne den Browser", "Suche im Browser nach Wetter",
    "Öffne die Bank", "Überweise bei der Bank 5 Euro",
    "Ein Wort schreiben", "Öffne den Video-Editor", "Öffne https://editor.example.com/neu", "Öffne word.example.com",
    "Crossword lösen", "word_press",
])
def test_keine_app(auftrag):
    assert ziel_app(auftrag) is None


def test_ein_anderer_bindestrich_aendert_nichts():
    assert ziel_app("Öffne die Excel\u2011Datei") == TABELLE
    assert ziel_app("Öffne Word\u2011Press") is None


def test_die_woerter_sind_vereinbart():
    assert WOERTER == {
        TEXT: ("word", "winword", "textverarbeitung", "word-dokument", "word-datei"),
        TABELLE: ("excel", "tabellenkalkulation", "excel-tabelle", "excel-datei"),
        EDITOR: ("editor", "texteditor", "text-editor", "notepad", "windows-editor"),
    }


def test_gehirn_und_starter_kennen_dieselben_apps():
    assert WOERTER.keys() == ZIELE.keys()

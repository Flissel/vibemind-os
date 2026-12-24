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
    ("Schreibe im Editor Hallo Welt", EDITOR),
    ("Öffne Word und schreibe Hallo", TEXT),
    ("Trage in Excel 5 ein", TABELLE),
    ("Schreibe in Word: Hallo", TEXT),
    ("In Excel eine neue Tabelle anlegen", TABELLE),
    ("Kannst du bitte Word öffnen und Hallo schreiben?", TEXT),
    ("Hol Word nach vorn", TEXT),
    ("Öffne das Programm Word", TEXT),
    ("Wechsle bitte zu Excel und tippe 5", TABELLE),
    ("Schreibe Hallo in das Word Dokument", TEXT),
    ("Schreibe einen Brief in Word", TEXT),
    ("Trage 5,5 in die Excel-Tabelle ein", TABELLE),
    ("Trage 12:30 in Excel ein", TABELLE),
    ("Lösche die erste Zeile in Excel", TABELLE),
    ("Schreibe „Die Zahlen stehen in Excel“ in den Editor", EDITOR),       # Zitiertes ist nur Text
    ("Write hello in Notepad", EDITOR),
    ("Open Notepad and type the word hello", EDITOR),
    ("In Excel schreibe 5 in A1", TABELLE),
    ("In Excel: Summe berechnen", TABELLE),
    ("In Word bitte einen Brief schreiben", TEXT),
    ("Bitte in Word einen Brief schreiben", TEXT),
    ("Ich möchte in Word einen Brief schreiben", TEXT),
    ("Kannst du Excel öffnen", TABELLE),
    ("Excel", TABELLE),
    ("In Excel suche nach Müller", TABELLE),
    ("In Excel Summe berechnen", TABELLE),
    ("Suche in Excel nach Müller", TABELLE),
    ("Word öffnen und Hallo schreiben", TEXT),
    ("Can you open Excel", TABELLE),
])
def test_eine_app(auftrag, app):
    assert ziel_app(auftrag) == app


@pytest.mark.parametrize("auftrag", [
    "Schreibe Hallo, die Zahlen stehen in Excel",
    "Antworte im Browser: Ich schicke dir die Word-Datei morgen",
    "type the word hello", "Type my last word hello", "Type in the word hello", "Open the word and type hello",
    "Schreibe die Zahlen stehen in Excel", "Schreibe Hallo. Die Zahlen stehen in Excel.",
    "Schreibe im Chat die Excel-Datei ist fertig", "Schreibe im Chat ich bin gerade in Excel",
    "Schreibe an Erika die Zahlen stehen in der Excel-Tabelle", "Schreibe Zahlen in Excel sind falsch",
    "Schreibe bitte öffne Excel", "Sag Erika, öffne Word", "Sende die Word-Datei an Erika",
    "Suche im Browser nach Kurs in Excel", "Suche nach Tipps zu Zahlen in Excel", "Schreibe dem Editor eine Mail",
    "Öffne Teams und schreibe ich bin in Excel", "Öffne Teams schreibe ich bin in Excel",
    "Öffne den Browser und lade die Word-Datei herunter", "Klicke im Browser auf die Word-Datei",
    "Schreibe „Die Zahlen stehen in Excel“", "Öffne die Datei „Umsatz in Excel“",
    "Excel stürzt ab, schreib das Erika", "Die Word-Datei ist weg", "In Excel stehen die Zahlen, sag das Erika",
    "Schreibe bin in Excel", "Kopiere den Satz ich bin in Excel", "Ersetze Hallo durch die Zahlen in Excel",
    "Öffne info@word",
])
def test_eine_nur_erwaehnte_app_ist_keine(auftrag):
    """Gemeint ist nur die App in der Anweisung, nicht die in dem, was geschrieben oder gesucht werden soll."""
    assert ziel_app(auftrag) is None


@pytest.mark.parametrize("auftrag", [
    "In Excel findest du die Zahlen, schreib sie im Chat", "In Word schreibt man das groß, sag das Erika",
    "In Excel suche ich die Zahlen immer zuerst, schreib sie im Chat",
    "In Excel suche nach Zahlen immer ich, sag das Erika", "In Word schreibe jeden Brief ich, sag das Erika",
    "In Excel, da findest du die Zahlen, schreib sie im Chat", "In Excel kann man Zeilen löschen, sag das Erika",
    "In Excel kann man Zeilen löschen", "In Excel das kann jeder löschen", "In Excel lernt Erika Zeilen löschen",
    "In Excel bitte ich immer Erika um Hilfe", "Bitte in Excel findest du die Zahlen, sag das Erika",
    "In Excel you find the numbers, write them in the chat",
    "Schreiben in Word ist mühsam, sag das Erika", "Löschen der Zeilen in Excel ist mühsam, sag das Erika",
    "Suche in Excel dauert lange, sag das Erika", "Format in Excel passt nicht, sag das Erika",
    "In Excel Suche geht nicht, sag das Erika", "Bitte in Excel ist alles falsch, sag das Erika",
    "Ich möchte in Excel, sag das Erika", "Enter in Excel geht nicht, sag das Erika",
    "Start Excel dauert lange, sag das Erika",
    "Wechsel zu Excel ist mühsam, sag das Erika", "Excel öffnen dauert lange, sag das Erika",
    "Excel öffnen, das dauert ewig, sag das Erika", "Excel öffnen und Zeilen löschen ist mühsam, sag das Erika",
    "Ich schreibe in Word immer Briefe, sag das Erika", "Ich öffne Excel jeden Tag, sag das Erika",
    "Du kannst in Excel Zeilen löschen, sag das Erika", "You can open Excel, tell Erika",
    "Ich möchte in Word nicht schreiben, sag das Erika", "Ich möchte in Word schreiben können, sag das Erika",
])
def test_ein_aussagesatz_ist_kein_auftrag(auftrag):
    assert ziel_app(auftrag) is None


@pytest.mark.parametrize("auftrag", [
    "Öffne Word nicht, sondern antworte hier im Chat", "Schreib nicht in Word", "Bitte öffne Word nicht", "Öffne kein Word",
    "Öffne Word bitte auf keinen Fall", "Do not open Word", "Don't open Word", "Open Word? No, answer here",
    "Bitte in Word nichts löschen", "Lösche in Excel nichts", "Schreibe in Word nichts: Hallo", "Word nie öffnen",
    "Kannst du Word öffnen, aber nicht jetzt", "Öffne Word, nein, antworte hier", "Starte niemals Excel",
    "Öffne Word und den Browser nicht, sondern antworte hier", "Öffne Word und schreibe nichts, sondern antworte hier",
    "Öffne Word und schreibe jetzt nichts", "Word: nicht öffnen", "Excel: geht nicht", "Öffne Word: nicht jetzt",
])
def test_ein_verneinter_befehl_ist_keiner(auftrag):
    assert ziel_app(auftrag) is None


@pytest.mark.parametrize(("auftrag", "app"), [
    ("Schreibe in Word: ich komme nicht", TEXT),
    ("Kannst du in Word schreiben: ich komme nicht", TEXT),
    ("Schreibe im Editor \"das geht nicht\"", EDITOR),
    ("Schreibe „nicht“ in Word", TEXT),
    ("Öffne Word und schreibe ich komme heute nicht", TEXT),
    ("Open Notepad and type do not enter", EDITOR),
])
def test_eine_verneinung_im_text_zaehlt_nicht(auftrag, app):
    assert ziel_app(auftrag) == app


def test_ein_zu_langer_auftrag_nennt_keine_app():
    assert ziel_app("Schreibe in Word: ".ljust(2000, "x")) == TEXT
    assert ziel_app("Schreibe in Word: ".ljust(2001, "x")) is None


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
    "Öffne den Editor und schreibe Excel ist toll", "Schreibe in Word die Zahlen aus Excel",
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

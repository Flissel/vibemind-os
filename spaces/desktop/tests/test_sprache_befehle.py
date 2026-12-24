"""Befehle der schnellen Spur: Nur ein klarer Satz wird einer; alles andere bleibt Sache des Gehirns."""

from __future__ import annotations

import importlib
import itertools
import subprocess
import sys
import time
import types
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from spaces.desktop.app_start import MODI, PROGRAMME
from spaces.desktop.sprache import befehle as modul
from spaces.desktop.sprache.befehle import NAMEN, Befehl, Unbekannt, klang, verstehe

WURZEL = Path(__file__).resolve().parents[3]


def oeffnen(programm: str) -> Befehl:
    return Befehl(programm, "oeffnen")


def vorholen(programm: str) -> Befehl:
    return Befehl(programm, "vorholen")


# ─── Klare Befehle ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("satz, programm", [
    ("Öffne Word.", "word"), ("Kannst du mir bitte Word öffnen?", "word"), ("Open Word.", "word"),
    ("Mach Excel auf", "excel"),
    ("öffne word", "word"), ("Öffne Word!!", "word"), ("Öffne „Word“.", "word"), ("„Öffne Word.“", "word"),
    ("Öffne Word, bitte.", "word"), ("Öffne Word, danke.", "word"), ("Öffne jetzt Word", "word"),
    ("Öffne Word jetzt.", "word"), ("Okay, starte mal bitte den Editor", "editor"),
    ("Öffne das Programm Excel für mich.", "excel"), ("Kannst du Excel aufmachen?", "excel"),
    ("Could you please open up Chrome for me?", "chrome"), ("Launch the editor", "editor"),
    ("Excel starten", "excel"),
    ("Öffnen Sie Word.", "word"), ("Bitte starten Sie Excel.", "excel"), ("Machen Sie bitte den Editor auf.", "editor"),
    ("Kannst du mal eben Word öffnen?", "word"), ("Öffne Word sofort.", "word"), ("Öffne sofort Word.", "word"),
    ("Hallo, öffne Word.", "word"), ("Öffne Word. Bitte.", "word"), ("Bitte. Öffne Word.", "word"),
])
def test_klares_oeffnen(satz, programm):
    assert verstehe(satz) == oeffnen(programm)


@pytest.mark.parametrize("satz, programm", [
    ("Hol Chrome nach vorn", "chrome"), ("Wechsle zu Excel", "excel"), ("Bitte hol mir mal den Editor nach vorne.",
    "editor"),
    ("Bring das Chrome-Fenster in den Vordergrund", "chrome"), ("Geh zum Explorer", "explorer"),
    ("Das Wetter ist schön. Wechsle zu Word. Danke.", "word"),
    ("Kannst du Word nach vorne holen?", "word"), ("Bitte Excel in den Vordergrund bringen.", "excel"),
    ("Kannst du zu Word wechseln?", "word"), ("Ich möchte zum Editor wechseln", "editor"),
    ("Hol Word bitte nach vorne.", "word"), ("Switch to Chrome.", "chrome"),
    ("Could you please switch to the editor?", "editor"),
])
def test_klares_vorholen(satz, programm):
    assert verstehe(satz) == vorholen(programm)


@pytest.mark.parametrize("satz, programm", [
    ("Öffne Power Point", "powerpoint"), ("Starte Google Chrome", "chrome"), ("Öffne bitte Microsoft Word", "word"),
    ("Öffne ms excel", "excel"), ("Open the file explorer", "explorer"), ("Öffne den Datei-Explorer", "explorer"),
    ("Öffne Notepad", "editor"), ("Kannst du Microsoft PowerPoint starten?", "powerpoint"),
    ("Öffne den Windows Explorer.", "explorer"), ("Öffne den Windows Editor.", "editor"),
    ("Öffne den Text Editor.", "editor"), ("Öffne den Datei Explorer.", "explorer"),
])
def test_mehrteilige_und_andere_namen(satz, programm):
    assert verstehe(satz) == oeffnen(programm)


@pytest.mark.parametrize("satz", [
    "Öffne Google Word", "Öffne Power Punkt", "Öffne Microsoft Krom", "Öffne Windows Editor Pro",
])
def test_was_das_gehirn_nicht_als_namen_kennt_ist_auch_hier_keiner(satz):
    assert verstehe(satz) is None


# ─── Mehrere Sätze ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", [
    "Das Wetter ist schön. Kannst du mir Word öffnen?", "Öffne Word. Danke.", "Öffne Word. Vielen Dank! Tschüss.",
    "Das Wetter ist schön. Öffne Word.", "Es regnet. Öffne Word.", "Ok. Öffne Word.", "Der Brief ist fertig. Öffne Word.",
    "It's late. Open Word.", "It’s late. Open Word.", "I'm back. Open Word.", "Die Tür ist zu. Öffne Word.",
    "Hallo. Öffne Word.", "Guten Morgen! Öffne Word.", "Okay, das ist gut. Öffne Word.", "Ja. Öffne Word.",
    "Ich bin wieder da. Öffne Word.", "It is late. Open Word.", "It is raining. Open Word.",
    "The weather is nice. Open Word.", "Vielen Dank. Öffne Word.", "Es regnet heute… Öffne Word",
    "Öffne Word ! ", "Öffne Word . . .",
])
def test_es_zaehlt_der_letzte_satz_ohne_floskeln(text):
    assert verstehe(text) == oeffnen("word")


@pytest.mark.parametrize("text", [
    "Schreib Hallo. Öffne Word.", "Öffne Excel. Öffne Word.", "Hol Chrome nach vorn. Öffne Word.",
    "Tippe das. Öffne Word.", "Kannst du etwas suchen? Öffne Word.", "Klick da drauf. Öffne Word.",
    "Geh zurück. Öffne Word.", "Erstelle eine Liste. Öffne Word.", "Speichere das ab. Öffne Word.",
    "Lösch die Zeile. Öffne Word.", "Schließ Excel. Öffne Word.",
    "Du sollst die Mail absenden. Öffne Word.", "Das habe ich gespeichert. Öffne Word.",
    "Write a letter. Open Word.", "Close Excel. Open Word.", "Go back. Open Word.", "Delete this line. Open Word.",
    # nicht in der Liste des Auftrags, aber ebenso ein zweiter Auftrag
    "Kopiere die Zeile. Öffne Word.", "Mach das Licht aus. Öffne Word.", "Ruf in der Werkstatt an. Öffne Word.",
    "Drück auf Weiter; öffne Word.",
])
def test_ein_frueherer_auftrag_macht_es_unklar(text):
    assert verstehe(text) is None


@pytest.mark.parametrize("text", [
    "Bitte nicht. Word öffnen.", "Auf gar keinen Fall. Öffne Word.", "Don't. Open Word.", "Never. Open Word.",
    "Don’t do it. Open Word.", "Stopp. Öffne Word.", "Halt. Öffne Word.", "Cancel. Open Word.",
    "Nein. Öffne Word.", "No. Open Word.",
])
def test_eine_verneinung_davor_macht_es_unklar(text):
    """Der Erkenner setzt Punkte, wo jemand nur Luft holt."""
    assert verstehe(text) is None


@pytest.mark.parametrize("davor", [
    "Speichre das.", "Verfasse einen Brief.", "Finde die Rechnung.", "Übersetz das.", "Formuliere eine Mail.",
    "Schalt den Ton aus.", "Fahr den Rechner herunter.", "Entferne die Zeile.", "Antworte ihm.",
    "Read this.", "Find the invoice.", "Call him.", "Play music.", "Translate this.",
    "Lass das.", "Hör auf.", "Abbruch.", "Falsch.", "Moment.", "Wait.", "Nö.",
    "Wenn es regnet.", "Morgen früh.", "Erst in fünf Minuten.", "Excel und.", "Eine neue Tabelle bitte.",
    # hinter einem Gruß oder in der Form einer Aussage
    "Okay, verfasse einen Brief.", "Ja, wenn es regnet.", "Hallo, morgen früh.", "So, lass das.", "Das ist falsch.",
    "Die Rechnung finden.", "Das Licht bitte aus.", "Die Rechnung, bitte.", "Das hier übersetzen.",
    "Ich möchte einen Brief verfassen.", "Ich brauche eine neue Tabelle.", "Der Ton muss leiser werden.",
    "I want a new table.", "I need the invoice.", "The invoice, please.", "Das erst in fünf Minuten.", "Das Bild und.",
    "Du verfasst einen Brief.", "Das hier kürzen.", "Das alles zusammenfassen.", "Die Tür zu.", "Die Rechnung.",
    "Heute Abend.",
    # beginnt wie eine Aussage, sagt aber nichts aus
    "Die Musik leiser.", "Das Fenster nach links.", "Heute um acht Uhr.", "Ich hätte gern eine Tabelle.",
    "I'd like a table.", "I’d like a table.", "Ich verbiete das.", "Der Ton leiser.",
    # „am“ und „was“ sind hier keine englischen Verben
    "Das Licht am Fenster aus.", "Die Musik am Rechner aus.", "Der Ton am Fernseher leiser.",
    "Ich hätte gern was anderes.",
    # mit Aussageverb und trotzdem ein Auftrag oder abgebrochen
    "Das ist noch zu kürzen.", "Das Bild ist groß und.", "Kauf Milch, die ist alle.",
])
def test_davor_darf_nur_ein_gruss_oder_eine_aussage_stehen(davor):
    assert verstehe(f"{davor} Öffne Word.") is None


@pytest.mark.parametrize("form", (
    "öffnete ging sendete sent sending wrote written started starting went got opened saved closing speicherte "
    "schrieb").split())
def test_auch_gebeugte_formen_sind_ein_auftragsverb(form):
    assert verstehe(f"Ich {form} es. Öffne Word.") is None


# ─── Kein klarer Befehl ──────────────────────────────────────────────────────


@pytest.mark.parametrize("satz", [
    "Öffne Word und schreib einen Brief", "Öffne Word nicht", "Öffne Word. Nein, doch nicht.", "Öffne Word? Nein.",
    "Öffne den Ordner Rechnungen", "Schreib das Wort Haus", "Was ist Word?", "Schließ Word", "", "   ", "...", "Danke.",
    # Verneinung und Rücknahme
    "Öffne nicht Word", "Bitte Word nicht öffnen", "Öffne kein Word", "Öffne Word bitte nicht", "Nein, öffne Word",
    "Öffne nicht", "Öffne nichts", "Öffne niemals", "Kannst du nicht starten?", "Öffne Word, ach nein",
    "Öffne Word, stopp", "Öffne Word doch nicht", "Wechsle nicht zu Excel", "Wechsle zu Excel nicht",
    "Hol Chrome nicht nach vorn",
    "Don't open Word", "Don’t open Word.", "Do not open Word", "Please don't open Word", "Never open Word",
    "Open Word not", "Could you not open Word?", "Open Word. No, don't.", "Open Word, never mind",
    "Öffnen Sie Word nicht", "Öffnen Sie nicht Word", "Öffne Word. Bitte nicht.", "Öffne Word. Bitte. Nicht.",
    "Öffne Word sofort nicht", "Hallo, öffne Word nicht", "Kannst du Word nicht nach vorne holen?",
    "Kannst du nicht zu Word wechseln?", "Hol Word bitte nicht nach vorne", "Do not switch to Chrome",
    "Switch to Chrome, no",
    # zweiter Auftrag, Zusatz oder Bedingung
    "Öffnen Sie Word und schreiben Sie", "Kannst du zu Word wechseln und schreiben?", "Switch to Chrome and search",
    "Öffne Word und Excel", "Öffne Word, Excel", "Öffne Word mit dem Brief", "Öffne Word, dann schreib Hallo",
    "Öffne Word später", "Öffne Word, aber erst morgen", "Öffne Word oder Excel", "Wenn ich fertig bin, öffne Word",
    "Open Word and type hello", "Hol Chrome nach vorn und such Schuhe", "Wechsle zu Excel und speichere",
    "Schreib: Öffne Word", "Öffne Word - nein", "Öffne Word – oder Excel", "Öffne Word.Nein",
    # kein Befehl zum Öffnen
    "Word", "Öffne", "Hol den Editor", "Wechsle zu", "Das Wort öffnen heißt auf Englisch open", "Ich öffne Word",
    "Ich habe Word geöffnet", "Ist Word offen?", "Beende Word", "Close Word", "Mach Word zu",
    # Pfade, Dateien, Angaben
    "Öffne C:/Windows/notepad.exe", "Öffne C:", "Öffne C", "Öffne Word-Vorlagen", "Öffne Word-", "Öffne word.docx",
    "Öffne Word2",
    "Starte Chrome --incognito", "Öffne beispiel.de", "Öffne Word 2016", "Öffne 3",
])
def test_kein_klarer_befehl(satz):
    assert verstehe(satz) is None


# ─── Klang ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("wort, ziffern", [
    ("Chrome", "476"), ("Krohm", "476"), ("Krom", "476"), ("Word", "372"), ("Wort", "372"), ("Excel", "0485"),
    ("Exzel", "0485"), ("Editor", "0227"), ("Explorer", "0481577"), ("PowerPoint", "137162"), ("Karte", "472"),
    ("Power-Point", "137162"), ("WORT", "372"), ("", ""), ("123", ""), ("-", ""),
    # Regeln, die die Programmnamen nicht treffen
    ("Philipp", "351"), ("Schatz", "88"), ("Straße", "8278"), ("Müller", "657"), ("Café", "43"), ("Mac", "68"),
    ("Cent", "862"),
])
def test_klang_nach_der_koelner_phonetik(wort, ziffern):
    assert klang(wort) == ziffern


@pytest.mark.parametrize("satz, erwartet", [
    ("Öffne Krom.", oeffnen("chrome")), ("Öffne Krohm.", oeffnen("chrome")), ("Öffne das Wort.", oeffnen("word")),
    ("Öffne Exzel.", oeffnen("excel")), ("Open the word.", oeffnen("word")),
    ("Kannst du Krom öffnen?", oeffnen("chrome")), ("Mach Exzel auf", oeffnen("excel")),
    ("Öffne Power-Pointt", oeffnen("powerpoint")),
    ("Exzel öffnen", oeffnen("excel")), ("Hol Krom nach vorn", vorholen("chrome")),
    ("Wechsle zum Wort", vorholen("word")), ("Öffne die App Krom", oeffnen("chrome")),
    ("Kannst du Krom nach vorn holen?", vorholen("chrome")),
])
def test_gleicher_klang_nach_einem_klaren_verb(satz, erwartet):
    assert verstehe(satz) == erwartet


@pytest.mark.parametrize("satz", [
    "Das Wort", "Krom", "Sag das Wort", "Öffne das Wort Haus", "Öffne Krom Krom", "Öffne Krom und Exzel",
    "Öffne Krom nicht", "Öffne den Kram auf dem Desktop",
    # nach „die“ ist fast immer das Wort selbst gemeint
    "Öffne die Autotür", "Öffne die Fahrt", "Öffne die Krone", "Öffne die Werte", "Mach die Krone auf",
    # „geh“ ist oft kein Fenster
    "Geh zu Krom", "Geh zum Wort", "Geh in den Kern", "Geh ins Wort",
    "Ich möchte gern starten",      # klingt wie Chrome
])
def test_klang_allein_genuegt_nicht(satz):
    assert verstehe(satz) is None


def test_klang_zaehlt_nur_bei_genau_einem_programm_und_drei_ziffern(monkeypatch):
    monkeypatch.setattr(modul, "_KLAENGE", {"476": {"chrome", "word"}, "47": {"excel"}})
    assert verstehe("Öffne Krom") == Unbekannt("Krom")
    assert verstehe("Öffne Kur") == Unbekannt("Kur")
    assert verstehe("Öffne Chrome") == oeffnen("chrome")


# ─── Unbekanntes Programm ────────────────────────────────────────────────────


@pytest.mark.parametrize("satz, wort", [
    ("Öffne Xylofon.", "Xylofon"), ("Kannst du mir bitte Xylofon öffnen?", "Xylofon"),
    ("Open Xylofon, please.", "Xylofon"),
    ("Mach mal Xylofon auf", "Xylofon"), ("Starte das Programm Xylofon", "Xylofon"),
    ("Es regnet. Öffne Xylofon.", "Xylofon"), ("Öffne die App Xylofon.", "Xylofon"),
    ("Öffnen Sie Xylofon.", "Xylofon"), ("Öffne Rechnungen.", "Rechnungen"),
])
def test_unbekanntes_programm(satz, wort):
    assert verstehe(satz) == Unbekannt(wort)


@pytest.mark.parametrize("wort", (
    "das es alles mal Datei Fenster ihn sie den dies etwas neu nochmal weiter bitte jetzt Ordner Programm Browser "
    "Dokument Webseite Rechnungsordner Worddokument und oder für zum nach vorn Google Microsoft starten "
    "schreiben and for you it this everything file window again up").split())
def test_fuerwoerter_und_allerweltswoerter_sind_kein_programm(wort):
    for satz in ("Öffne {}", "Öffne {}.", "Kannst du {} öffnen?", "Open {}", "Mach {} auf", "Mach mal {} auf"):
        assert verstehe(satz.format(wort)) is None, satz


@pytest.mark.parametrize("satz", [
    "Öffne die Xylofon Noten", "Öffne Xylofon und spiel", "Öffne Xylofon nicht", "Öffne Xylofon-Noten",
    "Öffne Xylofon auf dem Desktop",        # was auf dem Desktop liegt, ist eher eine Datei
    "Xylofon öffnen", "Wir öffnen",         # ohne „kannst du“ oft nur ein Satzstück
    "Switch to Xylofon", "Kannst du zu Xylofon wechseln?", "Kannst du Xylofon nach vorn holen?",
    # kleingeschrieben: kein Name
    "Ich will endlich starten.", "Öffne langsam", "Öffne trotzdem", "Öffne vorsichtig", "Öffne zwei", "Öffne welche",
    "Start recording", "Start listening", "Start over", "Open carefully", "Öffne xylofon",
    # mit Artikel oder Possessivwort: eine Sache, kein Name
    "Mach die Augen auf", "Öffne die Rechnung", "Öffne den Kalender", "Öffne die Haustür", "Öffne das Xylofon",
    "Öffne meinen Kalender", "Open the Calendar", "Open my Calendar",
    "Ich möchte Montag starten", "Ich will Januar starten", "Can you start Monday",
    "Wechsle zu Xylofon", "Hol Xylofon nach vorn", "Geh in den Garten",
])
def test_unbekannt_nur_bei_einem_klaren_oeffnen_mit_einem_wort(satz):
    assert verstehe(satz) is None


# ─── Schutz ──────────────────────────────────────────────────────────────────


def test_das_wort_steht_nicht_im_repr():
    assert "Xylofon" not in repr(verstehe("Öffne Xylofon"))


def test_versteht_und_schreibt_nichts_ins_log(caplog, capsys):
    caplog.set_level(0)
    for satz in ("Öffne Word", "Öffne Xylofon", "Schreib Hallo"):
        verstehe(satz)
    assert caplog.text == "" and capsys.readouterr() == ("", "")


BOESE = {
    "höflich": "bitte " * 330 + "x",
    "höflich mit Verb": "öffne " + "mal " * 500, "höflich mit Namen": "mal " * 250 + "word " + "mal " * 250,
    "für ohne mich": "für mich " * 220 + "für",
    "Frage": "kannst du " * 200, "Artikel": "öffne das " * 200, "Name": "word " * 400,
    "halber Name": "öffne microsoft " * 125, "Punkte": "." * 2000 + "x", "Punkte einzeln": ". " * 1000 + "x",
    "Anführungen": "“" * 1000 + "." + "“" * 1000 + "x",
    "Striche": "öffne " + "-" * 2000, "ein Wort": "öffne " + "a" * 2000,
    "Verbvorsilben": "aufzu" * 400 + ". Öffne", "Verneinung": "n't" * 700 + ". Öffne",
    "Leerraum": "öffne" + " " * 2000 + "x",
    "Wechsel": "bitte switch to " * 125, "nach vorn": "hol word " + "bitte " * 330 + "nach",
    "nach vorn holen": "kannst du " + "mal " * 250 + "word " + "bitte " * 170 + "nach vorn",
    "Grüße": "hallo " * 330 + ". Öffne", "Grüße mit x": "guten morgen " * 150 + "x. Öffne",
    "Sätze": "Es regnet. " * 180 + "x", "Fragen": "bitte kannst du " * 125 + "word",
}


@pytest.mark.parametrize("hoechstens", [modul.HOECHSTENS_ZEICHEN, 10_000], ids=["mit Grenze", "ohne Grenze"])
@pytest.mark.parametrize("text", BOESE.values(), ids=BOESE.keys())
def test_lange_eingaben_legen_die_muster_nicht_lahm(monkeypatch, text, hoechstens):
    """Auch ohne die Längengrenze: Sie darf nicht das Einzige sein, was die Muster schützt."""
    monkeypatch.setattr(modul, "HOECHSTENS_ZEICHEN", hoechstens)
    beginn = time.perf_counter()
    ergebnis = verstehe(text)
    assert time.perf_counter() - beginn < 1.0
    assert ergebnis is None or (hoechstens == 10_000 and text.startswith("öffne a"))


def test_nach_langem_gerede_zaehlt_noch_der_letzte_satz_aber_kein_endloser():
    assert verstehe("Es regnet heute. " * 120 + "Öffne Word.") == oeffnen("word")
    assert verstehe("bitte " * 30 + "öffne Word") is None


# ─── Gleichlauf mit dem Gehirn ───────────────────────────────────────────────


@contextmanager
def lade_gehirn(name: str) -> Iterator[types.ModuleType]:
    """``core.desktop_app`` unter eigenem Paketnamen: ``core/__init__.py`` lüde sonst das halbe Gehirn mit."""
    paket = types.ModuleType(name)
    paket.__path__ = [str(WURZEL / "brain" / "the_brain" / "core")]
    sys.modules[name] = paket
    try:
        yield importlib.import_module(f"{name}.desktop_app")
    finally:
        for eintrag in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
            del sys.modules[eintrag]


@pytest.fixture(scope="module")
def gehirn():
    with lade_gehirn("gehirn_core_im_vergleich") as geladen:
        yield geladen


def sagt_das_gehirn(gehirn, satz: str) -> Befehl | None:
    rein = gehirn.oeffnen_aus_auftrag(satz)
    if rein is not None and rein[1]:
        return oeffnen(rein[0])
    fest = gehirn.auftrag_aus_satz(satz)
    return None if fest is None else Befehl(*fest)


GEMEINSAM = [rahmen.format(name) for rahmen, name in itertools.product((
    "Öffne {}", "öffne {}.", "Bitte öffne {}!", "Bitte, öffne {}.", "Öffne {}, bitte.", "Öffne mir bitte mal den {}",
    "Starte {}", "Start {}", "Oeffne das {}", "Okay, öffne mal schnell {}", "Ja, also öffne doch jetzt {}",
    "Öffne das Programm {} für mich, bitte.", "Öffne meinen {} auf dem Desktop", "Kannst du bitte {} öffnen?",
    "Kannst du für mich {} aufmachen?", "Könnten Sie {} kurz starten?", "Ich möchte {} öffnen",
    "Ich will bitte {} starten",
    "Kannst du öffne {}", "{} öffnen", "{} starten bitte", "Bitte das {} öffnen", "Mach {} auf",
    "Mache mir bitte {} auf",
    "Mach {} mal auf", "Bitte mach den {} auf auf dem Desktop bitte", "Open {}", "Please open up the {}.",
    "Can you please open {}?", "Could you launch my app {} for me, please?", "Would you now open the {}",
    "Hey, open {} please!",
    "Hol {} nach vorn", "Hole mir das {}-Fenster nach vorne", "Bitte bring den {} in den Vordergrund.",
    "Bringe {} am Desktop nach vorn bitte", "Hol das {}fenster auf meinem Desktop nach vorn", "Wechsle zu {}",
    "Wechsel zum {}",
    "Bitte geh in den {}", "Gehe ins {} bitte.", "Geh zu dem {}",
), ("Editor", "Text-Editor", "Notepad", "Chrome", "google  chrome", "Explorer", "Datei-Explorer", "File Explorer",
"Word",
    "Microsoft Word", "MS Word", "EXCEL", "Microsoft Excel", "PowerPoint", "Power Point", "ms powerpoint"))]
VERHOERT = [rahmen.format(wort) for rahmen, wort in itertools.product(
    ("Öffne {}!", "Kannst du bitte das {} öffnen?", "Open the {}.", "Mach das {} auf", "Öffne das {} auf dem Desktop"),
    ("Wort", "Wörter", "Woerter"))]
# Hier öffnet das Gehirn, die schnelle Spur bewusst nicht.
BEWUSST_ANDERS = {
    "Bitte " * 25 + "öffne Word": "über HOECHSTENS_ZEICHEN: Das ist eher ein Erkenner in der Schleife als ein Befehl",
    "Öffne die Wörter": "nach „die“: Kein Programm heißt so, da sind die Wörter selbst gemeint",
    "Kannst du bitte die Wörter öffnen?": "nach „die“, wie oben",
    "Öffne die Wörter auf dem Desktop": "nach „die“, wie oben",
}


def test_versteht_alles_was_das_gehirn_versteht(gehirn):
    for satz in GEMEINSAM + VERHOERT:
        erwartet = sagt_das_gehirn(gehirn, satz)
        assert erwartet is not None, f"taugt nicht zum Vergleich: {satz}"
        assert verstehe(satz) == erwartet, satz


@pytest.mark.parametrize("satz", BEWUSST_ANDERS)
def test_hier_weicht_die_schnelle_spur_bewusst_ab(gehirn, satz):
    assert sagt_das_gehirn(gehirn, satz) is not None and verstehe(satz) is None


def test_namen_und_schluessel_sind_ueberall_dieselben(gehirn):
    assert NAMEN == gehirn.NAMEN and modul._VERHOERT == gehirn._VERHOERT
    assert set(NAMEN) == set(PROGRAMME)
    for satz in GEMEINSAM:
        befehl = verstehe(satz)
        assert befehl.programm in PROGRAMME and befehl.modus in MODI


def test_der_vergleich_raeumt_hinter_sich_auf():
    pfade = list(sys.path)
    with lade_gehirn("gehirn_core_nur_kurz"):
        assert "gehirn_core_nur_kurz.desktop_app" in sys.modules
    assert not [m for m in sys.modules if m.startswith("gehirn_core_nur_kurz")] and sys.path == pfade


def test_der_sprachdienst_versteht_befehle_ohne_das_gehirn():
    lauf = subprocess.run(
        [sys.executable, "-c", "import sys; from spaces.desktop.sprache import befehle; befehle.verstehe('Öffne Word');"
         " print([m for m in sys.modules if m == 'core' or 'desktop_app' in m or m == 'faster_whisper'])"],
        cwd=WURZEL, capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr
    assert lauf.stdout.strip() == "[]"

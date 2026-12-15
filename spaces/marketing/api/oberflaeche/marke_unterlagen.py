"""Abschnitt "Unterlagen" der Markenseite (Markenseite Stufe 2, 09.12.2026): was es zur Marke schon gibt (Leitfaden,
Profil, Folien, Notizen, Bilder) ablegen und dem Marken-Assistenten zu lesen geben.

Im Reiter "Diese Marke" einer aktiven Marke (marke.bauen) und seit Stufe 3 (09.12.2026) auf der Seite einer laufenden
Einrichtung unter ihrem Kopf, dort mit den Unterlagen der Einrichtung; nie in "Alle Marken". "Neue Marke" (marke.neu)
nimmt Dateien und Text gleich beim Anlegen und nutzt dafuer mehrteilig_lesen, dateien, text_titel, text_inhalt und
nach_neuer_marke von hier.
Daten: daten.marke_unterlagen (Liste und Grenzen der API), daten.unterlage_ablegen, daten.unterlage_entfernen und
daten.unterlagen_lesen (EIN Auftrag fuer alle Unterlagen eines Laufs). Gespeichert und geprueft wird in der API
(api/marke.py, api/unterlagen_ablage.py); hier wird nur gelesen, zerlegt und weitergereicht.

- Hochladen: mehrteiliges Formular (mehrere Dateien), selbst zerlegt (`teile`, kein python-multipart, kein
  email/cgi). Die Laenge wird vorab am Kopf geprueft und beim Lesen hart begrenzt (koerper_max); was darueber geht,
  wird gar nicht erst gelesen. Hoechstens DATEIEN_MAX Dateien; eine abgelehnte Datei haelt die anderen nicht auf.
- Text einfuegen: als .txt (UTF-8) abgelegt, Anzeigename = Titel oder "Eingefuegter Text vom <Datum>".
- Danach EIN Aufruf daten.unterlagen_lesen mit allen in diesem Lauf abgelegten Kennungen. Scheitert nur diese
  Uebergabe, ist das Ablegen trotzdem gelungen: zurueck zur Seite mit dem Kennwort "spaeter" (die API lehnt ab,
  meist arbeitet der Assistent gerade) oder "uebergabe" (jede andere Stoerung) - feste Saetze, nie einer der API.
  Mit einer abgelehnten Datei bleibt die Seite mit den Gruenden; dort steht derselbe feste Satz fuer die uebrigen.
- Der Lesen-Knopf (nichts abgelegt in dieser Anfrage) zeigt bei einer Ablehnung den Satz der API.
- Ueber der Liste steht genau ein Lesen-Knopf (_lese_knopf): mit ungelesenen "Alle ungelesenen lesen lassen", sonst
  leise "Alle noch einmal lesen lassen" bzw. "Die ersten <je_lauf> ...", falls kein Arbeiter den Auftrag abholte
  (gegeben_am bleibt gesetzt; Fix-Welle F2). Die Saetze nach einer Weiterleitung nennen diesen Knopf.
- Ablehnungssaetze der API (api/marke.py) zeigt die deutsche Seite woertlich, die englische ueber `grund`.
- Entfernen und Lesen nehmen nur Kennungen aus der frisch gelesenen Liste der gewaehlten Marke.
- Seit 10.12. (Plan Unterlagen als Stilvorlage): je Unterlage die Kaestchen, wofuer sie Vorbild ist (avatar nur bei
  Bildern), mit Rueckfrage des Assistenten und darunter ihr Teil des Stilprofils in Worten; unter der Liste der Block
  "Stilprofil" mit Schalter und "Stilprofil neu erstellen". Daten ueber stil_daten (zweiter Aufruf der
  Unterlagen-Route fuer den Block "stil"); Kaestchen nehmen wie Entfernen nur Kennungen der frisch gelesenen Liste.
- Jedes Formular traegt die Marke, fuer die die Seite gebaut wurde (verstecktes Feld "firma"); weicht die Marke des
  Cookies beim POST ab, wird nichts geschrieben (wie loeschen.py). Die Marke selbst kommt nur aus dem Cookie.
  Auf der Einrichtungsseite traegt es statt dessen "einrichtung": geschrieben wird nur, wenn marke.einrichtung_finden
  eine LAUFENDE Einrichtung mit dieser Kennung bestaetigt; beide Felder zugleich: abgelehnt (_bezug).

In die Adresse geht nach einem POST nur ein festes Kennwort (MELDUNGEN), in einer Einrichtung dazu deren Kennung, nie
ein Dateiname, Titel, Markenname, eine Zahl oder ein Satz der API. Hier wird nichts protokolliert: kein Dateiname,
kein Anzeigename, keine Marke, kein Inhalt."""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from datetime import date

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api import marke as api_marke
from spaces.marketing.api import unterlagen_ablage
from spaces.marketing.api.oberflaeche import daten, huelle, marke, sprache, stil_daten
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.claw.unterlagen import MAX_ZEICHEN as LESEN_ZEICHEN   # so viel liest der Assistent je Lauf

ANKER = "unterlagen"
WEG = f"{marke.SEITE}/unterlagen"
DATEIEN_MAX = 5                     # je Lauf, wie chat.ANHAENGE_MAX (Test haelt beide gleich)
TEILE_MAX = 40                      # Teile eines mehrteiligen Koerpers
KOPF_MAX = 8 * 1024                 # Bytes der Kopfzeilen je Teil
GRENZE_MAX = 70                     # Zeichen der Grenze (RFC 2046)
TITEL_MAX = 190                     # Titel eines eingefuegten Textes, ".txt" passt noch unter 200
UNGELESEN = "ungelesen"             # Wert des Knopfs "Alle ungelesenen lesen lassen"
# Wert des leisen Knopfs "Alle noch einmal lesen lassen" (Fix-Welle F2): die ersten je_lauf der Liste, gleich ob schon
# gegeben (gegeben_am bleibt gesetzt, wenn kein Arbeiter den Auftrag abholte). Nur sichtbar ohne ungelesene.
ALLE = "alle"
MELDUNGEN = ("abgelegt", "spaeter", "uebergabe", "gelesen", "entfernt",      # die einzigen Kennworte in der Adresse
             "rest",                # neue Marke: mehr abgelegt, als der Assistent in der ersten Runde liest
             # neue Marke: abgelegt, aber die erste Runde (mit der Startnachricht) lief nicht; _web: mit Webseite
             "nicht_gestartet", "nicht_gestartet_web",
             "kaestchen", "stil_neu", "stil_aktiv")     # 10.12.: Kaestchen gespeichert, Stilprofil, Schalter
UEBERGABE = ("spaeter", "uebergabe")       # Ablegen gelungen, Uebergabe an den Assistenten nicht (siehe _lesen_lassen)
ARTEN = ("pdf", "word", "folien", "text", "bild")
ANNEHMEN = ".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg"
# Kaestchen und Stilprofil (Plan Unterlagen als Stilvorlage, 10.12.2026). Werte wie claw/stilprofil.py (ZWECKE,
# MERKMALE; ein Test haelt sie gleich): die Seite importiert es nicht, es zieht die Bild-Werkzeuge nach. Welche
# Kaestchen es gibt, prueft die Datenbank (113); avatar zeigt die Seite nur bei Bildern.
ZWECKE = ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")
MERKMAL_REIHE = ("grund_art", "titel_lage", "logo_ecke", "dichte", "akzent_form")   # Reihenfolge in der Kurzfassung
AVATAR_NUR_BILD = "Avatar geht nur bei Bildern."        # Satz der Datenbank (113, pult_unterlage_zwecke)
TON_ZEICHEN = 300                   # so viel der Ton-Beschreibung zeigt die Zeile (Beschreibung <= 300 Zeichen)

TEXTE = {
    "de": {
        "titel": "Unterlagen",
        "wozu": "Leg hier ab, was es zur Marke schon gibt: Leitfaden, Profil, Präsentation, Notizen oder Bilder. Der "
                "Assistent liest es und schlägt vor, was ins Markenprofil gehört.",
        "grenzen": "Der Assistent liest je Lauf höchstens {je_lauf} Unterlagen und davon etwa die ersten {zeichen} "
                   "Zeichen. Eine Datei darf bis {groesse} groß sein, je Marke gehen bis zu {je_marke} Unterlagen. "
                   "Möglich sind PDF, Word (.docx), Folien (.pptx), Text und Bilder (PNG, JPG).",
        "nicht_eingerichtet": "Die Ablage für Unterlagen ist auf dem Server noch nicht eingerichtet. Hochladen geht "
                              "erst danach.",
        "nicht_lesbar": "Die Unterlagen sind gerade nicht lesbar. Bitte später neu laden.",
        "leer": "Noch keine Unterlagen. Lade eine Datei hoch oder füge einen Text ein.",
        "art_pdf": "PDF", "art_word": "Word", "art_folien": "Folien", "art_text": "Text", "art_bild": "Bild",
        "art_datei": "Datei",
        "kb": "{zahl} KB", "mb": "{zahl} MB",
        "abgelegt_am": "abgelegt am {datum}",
        "gegeben_am": "dem Assistenten gegeben am {datum}",
        "ungelesen": "noch nicht gelesen",
        "nochmal": "Noch einmal lesen",
        "entfernen": "Entfernen",
        "alle_lesen": "Alle ungelesenen lesen lassen",
        "mehr_ungelesen": "{n} Unterlagen sind noch ungelesen. Der Assistent liest je Lauf {je_lauf}; die übrigen "
                          "folgen mit dem nächsten Klick.",
        "hochladen_titel": "Unterlage hochladen",
        "dateien": "Dateien",
        "ziehen": "Dateien lassen sich auch auf das Feld ziehen.",
        "hochladen": "Hochladen",
        "text_titel": "Text einfügen",
        "t_titel": "Titel (freiwillig)",
        "t_text": "Text",
        "text_ablegen": "Text ablegen",
        "standard_titel": "Eingefügter Text vom {datum}",
        "m_abgelegt": "Abgelegt. Der Assistent liest die Unterlagen jetzt und schlägt vor, was er übernimmt. Kommt nach "
                      "ein paar Minuten kein Vorschlag, ist der Rechner des Assistenten wohl aus. Dann starte das Lesen "
                      "noch einmal mit „{knopf}“.",
        "m_spaeter": "Abgelegt. Der Assistent konnte das Lesen gerade nicht anfangen, meist weil er gerade arbeitet. "
                     "Starte das Lesen später mit „{knopf}“.",
        "m_uebergabe": "Abgelegt. Die Übergabe an den Assistenten hat gerade nicht geklappt. Starte das Lesen später "
                       "mit „{knopf}“.",
        "m_gelesen": "Der Assistent liest die Unterlagen jetzt.",
        "m_entfernt": "Die Unterlage ist entfernt.",
        "zurueck": "Zurück zu den Unterlagen",
        "f_zu_gross": "Das ist zu viel auf einmal. Erlaubt sind höchstens {anzahl} Dateien mit je bis zu {groesse}. "
                      "Abgelegt wurde nichts.",
        "f_kaputt": "Das Hochladen kam nicht vollständig an. Abgelegt wurde nichts. Bitte versuche es noch einmal.",
        "f_keine_datei": "Bitte wähle mindestens eine Datei aus.",
        "f_zu_viele": "Höchstens {anzahl} Dateien auf einmal. Abgelegt wurde nichts.",
        "f_teils_1": "{n} von {gesamt} Dateien wurde nicht abgelegt. Grund: {gruende}",
        "f_teils_n": "{n} von {gesamt} Dateien wurden nicht abgelegt. Grund: {gruende}",
        "f_nichts": "Abgelegt wurde nichts. Grund: {gruende}",
        "f_datei": "Diese Datei wurde nicht angenommen.",
        "f_firma": "Die Marke wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal versuchen. "
                   "Geändert wurde nichts.",
        "f_rest_gelesen": "Die übrigen sind abgelegt, der Assistent liest sie jetzt.",
        "f_rest_spaeter": "Die übrigen sind abgelegt. Der Assistent konnte das Lesen gerade nicht anfangen, meist weil "
                          "er gerade arbeitet. Starte das Lesen später mit dem Knopf über der Liste der Unterlagen.",
        "f_rest_uebergabe": "Die übrigen sind abgelegt. Die Übergabe an den Assistenten hat gerade nicht geklappt. "
                            "Starte das Lesen später mit dem Knopf über der Liste der Unterlagen.",
        "f_text_leer": "Der Text ist leer. Abgelegt wurde nichts.",
        "f_text_lang": "Der Text ist zu lang. Erlaubt sind höchstens {max} Zeichen.",
        "f_unbekannt": "Diese Unterlage gibt es bei dieser Marke nicht (mehr). Bitte die Seite neu laden.",
        "f_keine_ungelesenen": "Es gibt keine ungelesenen Unterlagen.",
        # Fix-Welle F2: alle noch einmal geben (gegeben_am bleibt gesetzt, wenn kein Arbeiter den Auftrag abholte)
        "alle_nochmal": "Alle noch einmal lesen lassen",
        "erste_nochmal": "Die ersten {je_lauf} noch einmal lesen lassen",
        "f_keine_unterlagen": "Es liegen keine Unterlagen vor. Bitte die Seite neu laden.",
        # Ablehnungen der API: deutsch genau ihr Satz (aus api/marke.py, nicht abgeschrieben), englisch eigener Text
        "g_leer": api_marke.UNTERLAGE_ABGELEHNT["leer"],
        "g_zu_gross": api_marke.UNTERLAGE_ABGELEHNT["zu_gross"],
        "g_art": api_marke.UNTERLAGE_ABGELEHNT["art"],
        "g_inhalt": api_marke.UNTERLAGE_ABGELEHNT["inhalt"],
        "g_ablage_fehlt": api_marke.UNTERLAGEN_ABLAGE_FEHLT,
        "g_grenze": api_marke.UNTERLAGEN_GRENZE,
        "g_unbekannt": api_marke.UNTERLAGE_UNBEKANNT,
        "g_zahl": api_marke.UNTERLAGEN_ZAHL,
        # Stufe 3 (Task 3): Einrichtung und neue Marke mit Unterlagen
        "e_wozu": "Was hier liegt, liest der Assistent während der Einrichtung.",
        "m_rest": "Abgelegt. Der Assistent liest jetzt die ersten {je_lauf} Unterlagen. Die übrigen lässt du später "
                  "mit „{knopf}“ lesen. Kommt nach ein paar Minuten kein Vorschlag, ist der Rechner des Assistenten "
                  "wohl aus. Dann starte das Lesen mit demselben Knopf noch einmal.",
        "f_bezug": "Das Formular passt nicht zu dieser Seite. Bitte die Seite neu laden und noch einmal versuchen. "
                   "Geändert wurde nichts.",
        "f_einrichtung": "Diese Einrichtung läuft nicht mehr. Bitte die Seite neu laden. Geändert wurde nichts.",
        "f_einrichtung_da": "Die neue Marke ist trotzdem angelegt und in Einrichtung. Weitere Unterlagen kannst du "
                            "dort ablegen.",
        "f_nicht_gestartet": "Die erste Runde des Assistenten hat gerade nicht angefangen. Schreib ihm in der "
                             "Einrichtung im Chat, sobald er frei ist.",
        "zur_einrichtung": "Zur Einrichtung",
        # Fix-Runde 1: erste Runde nicht gestartet (die Webseite stand nur in ihrer Startnachricht), je Datei ihr Grund
        "f_nicht_gestartet_web": "Die erste Runde des Assistenten hat gerade nicht angefangen. Schreib ihm in der "
                                 "Einrichtung im Chat, sobald er frei ist, und nenne ihm dort die Webseite.",
        "m_nicht_gestartet": "Die Unterlagen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht "
                             "angefangen. Schreib ihm in der Einrichtung im Chat, sobald er frei ist, und gib ihm die "
                             "noch ungelesenen Unterlagen mit „{knopf}“.",
        "m_nicht_gestartet_web": "Die Unterlagen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht "
                                 "angefangen. Schreib ihm in der Einrichtung im Chat, sobald er frei ist, nenne ihm "
                                 "dort die Webseite und gib ihm die noch ungelesenen Unterlagen mit „{knopf}“.",
        "f_rest_nicht_gestartet": "Die übrigen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht "
                                  "angefangen. Schreib ihm in der Einrichtung im Chat, sobald er frei ist, und gib ihm "
                                  "die noch ungelesenen Unterlagen mit „{knopf}“.",
        "f_rest_nicht_gestartet_web": "Die übrigen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht "
                                      "angefangen. Schreib ihm in der Einrichtung im Chat, sobald er frei ist, nenne "
                                      "ihm dort die Webseite und gib ihm die noch ungelesenen Unterlagen mit "
                                      "„{knopf}“.",
        "f_neu_teils_1": "{n} von {gesamt} Dateien wurde nicht abgelegt: {liste}",
        "f_neu_teils_n": "{n} von {gesamt} Dateien wurden nicht abgelegt: {liste}",
        "f_neu_datei": "„{name}“ – {grund}",
        "alle_marken": "Zurück zu allen Marken",
        "g_neu_zu_lang": api_marke.NEUE_MARKE_ZU_LANG,
        "g_webseite": api_marke.WEBSEITE_UNGUELTIG,
        "g_nicht_gespeichert": api_marke.UNTERLAGE_NICHT_GESPEICHERT,
        "g_nicht_erreichbar": api_marke._NICHT_ERREICHBAR,
        # 10.12. (Plan Unterlagen als Stilvorlage): Kaestchen je Unterlage, Rueckfrage, Kurzfassung, Stilprofil
        "z_folien": "Folien-Set", "z_design": "Design & Look", "z_bilder": "Bilder", "z_ton": "Ton",
        "z_hooks": "Hooks", "z_inhalt": "Inhalt", "z_avatar": "Avatar", "z_stimme": "Stimme",
        "speichern": "Speichern",
        "frage": "Der Assistent fragt: {frage}",
        "frage_tun": "Hake an, was stimmt, und speichere.",
        "vorgeschlagen": "vom Assistenten vorgeschlagen",
        "k_folien": "Folien: {merkmale}", "k_ton": "Ton: {text}",
        "k_hooks_1": "1 Hook", "k_hooks_n": "{n} Hooks", "k_fakten_1": "1 Fakt", "k_fakten_n": "{n} Fakten",
        "k_bilder_1": "1 Bild", "k_bilder_n": "{n} Bilder", "k_avatar": "Avatar-Bild",
        "mm_grund_art_hell": "heller Grund", "mm_grund_art_dunkel": "dunkler Grund",
        "mm_titel_lage_oben_links": "Titel oben links", "mm_titel_lage_oben_mitte": "Titel oben mittig",
        "mm_titel_lage_mitte": "Titel in der Mitte",
        "mm_logo_ecke_oben_rechts": "Logo oben rechts", "mm_logo_ecke_unten_rechts": "Logo unten rechts",
        "mm_logo_ecke_unten_links": "Logo unten links", "mm_logo_ecke_keins": "ohne Logo",
        "mm_dichte_luftig": "luftig", "mm_dichte_dicht": "dicht",
        "mm_akzent_form_balken": "Balken", "mm_akzent_form_linie": "Linie", "mm_akzent_form_flaeche": "Fläche",
        "mm_akzent_form_keine": "ohne Akzent",
        "stil_titel": "Stilprofil",
        "stil_wozu": "Hake bei jeder Unterlage an, wofür sie Vorbild ist. Daraus macht der Assistent das Stilprofil "
                     "für Videos.",
        "stil_erstellt": "Stilprofil erstellt am {datum}",
        "stil_da": "Es gibt ein Stilprofil.",
        "stil_keins": "Noch kein Stilprofil.",
        "stil_veraltet": "Veraltet: {namen} – neu erstellen",
        "stil_schalter": "Unterlagen als Stilvorlage für Videos",
        "stil_neu": "Stilprofil neu erstellen",
        "stil_nicht_lesbar": "Das Stilprofil ist gerade nicht lesbar. Bitte später neu laden.",
        "m_kaestchen": "Die Kästchen sind gespeichert.",
        "m_stil_neu": "Der Assistent erstellt das Stilprofil jetzt. Das dauert ein paar Minuten.",
        "m_stil_aktiv": "Der Schalter ist gespeichert.",
        "g_stil_keine": api_marke.STIL_KEINE,
        "g_kaestchen_unbekannt": api_marke.KAESTCHEN_UNBEKANNT,
        "g_schalter": api_marke.SCHALTER_FEHLT,
        "g_avatar": AVATAR_NUR_BILD,
    },
    "en": {
        "titel": "Documents",
        "wozu": "Add what already exists about the brand: guidelines, profile, presentations, notes or images. The "
                "assistant reads it and suggests what belongs in the brand profile.",
        "grenzen": "Per run the assistant reads at most {je_lauf} documents and roughly the first {zeichen} characters "
                   "of them. A file may be up to {groesse}; each brand can have up to {je_marke} documents. PDF, Word "
                   "(.docx), slides (.pptx), text and images (PNG, JPG) are possible.",
        "nicht_eingerichtet": "The document store is not set up on the server yet. Uploading works once it is.",
        "nicht_lesbar": "The documents cannot be read right now. Please reload later.",
        "leer": "No documents yet. Upload a file or paste a text.",
        "art_pdf": "PDF", "art_word": "Word", "art_folien": "Slides", "art_text": "Text", "art_bild": "Image",
        "art_datei": "File",
        "kb": "{zahl} KB", "mb": "{zahl} MB",
        "abgelegt_am": "added on {datum}",
        "gegeben_am": "given to the assistant on {datum}",
        "ungelesen": "not read yet",
        "nochmal": "Read again",
        "entfernen": "Remove",
        "alle_lesen": "Read all unread documents",
        "mehr_ungelesen": "{n} documents are still unread. The assistant reads {je_lauf} per run; the rest follow "
                          "with the next click.",
        "hochladen_titel": "Upload a document",
        "dateien": "Files",
        "ziehen": "Files can also be dragged onto the field.",
        "hochladen": "Upload",
        "text_titel": "Paste a text",
        "t_titel": "Title (optional)",
        "t_text": "Text",
        "text_ablegen": "Save text",
        "standard_titel": "Pasted text, {datum}",
        "m_abgelegt": "Saved. The assistant is reading the documents now and will suggest what to take over. If no "
                      "suggestion appears within a few minutes, the assistant's computer is probably off. Then start "
                      "reading again with “{knopf}”.",
        "m_spaeter": "Saved. The assistant could not start reading just now, usually because it is working right now. "
                     "Start reading later with “{knopf}”.",
        "m_uebergabe": "Saved. Handing the documents to the assistant did not work just now. Start reading later "
                       "with “{knopf}”.",
        "m_gelesen": "The assistant is reading the documents now.",
        "m_entfernt": "The document has been removed.",
        "zurueck": "Back to the documents",
        "f_zu_gross": "That is too much at once. At most {anzahl} files of up to {groesse} each are allowed. Nothing "
                      "was saved.",
        "f_kaputt": "The upload did not arrive completely. Nothing was saved. Please try again.",
        "f_keine_datei": "Please choose at least one file.",
        "f_zu_viele": "At most {anzahl} files at once. Nothing was saved.",
        "f_teils_1": "{n} of {gesamt} files was not saved. Reason: {gruende}",
        "f_teils_n": "{n} of {gesamt} files were not saved. Reason: {gruende}",
        "f_nichts": "Nothing was saved. Reason: {gruende}",
        "f_datei": "This file was not accepted.",
        "f_firma": "The brand was switched in the meantime. Please reload the page and try again. Nothing was "
                   "changed.",
        "f_rest_gelesen": "The others are saved, and the assistant is reading them now.",
        "f_rest_spaeter": "The others are saved. The assistant could not start reading just now, usually because it is "
                          "working right now. Start reading later with the button above the list of documents.",
        "f_rest_uebergabe": "The others are saved. Handing them to the assistant did not work just now. Start reading "
                            "later with the button above the list of documents.",
        "f_text_leer": "The text is empty. Nothing was saved.",
        "f_text_lang": "The text is too long. At most {max} characters are allowed.",
        "f_unbekannt": "This document does not exist for this brand (any more). Please reload the page.",
        "f_keine_ungelesenen": "There are no unread documents.",
        "alle_nochmal": "Read all again",
        "erste_nochmal": "Read the first {je_lauf} again",
        "f_keine_unterlagen": "There are no documents. Please reload the page.",
        "g_leer": "The file is empty.",
        "g_zu_gross": (f"The file is too large. At most {unterlagen_ablage.GROESSE_MAX // (1024 * 1024)} MB per file "
                       "are allowed."),
        "g_art": "This kind of file is not supported. PDF, Word, PowerPoint, text and images (PNG or JPG) are "
                 "possible.",
        "g_inhalt": "The content does not match the kind of file, or the file is damaged.",
        "g_ablage_fehlt": "The document store is not set up.",
        "g_grenze": (f"This brand already has {unterlagen_ablage.JE_MARKE_MAX} documents. Please first remove one "
                     "you no longer need."),
        "g_unbekannt": "This document does not exist for this brand (any more).",
        "g_zahl": f"Choose one to {api_marke.ANHAENGE_MAX} documents.",
        "e_wozu": "The assistant reads what is stored here during setup.",
        "m_rest": "Saved. The assistant is reading the first {je_lauf} documents now. Start reading the rest later "
                  "with “{knopf}”. If no suggestion appears within a few minutes, the assistant's computer is "
                  "probably off. Then start reading again with the same button.",
        "f_bezug": "This form does not match the page. Please reload the page and try again. Nothing was changed.",
        "f_einrichtung": "This setup is no longer running. Please reload the page. Nothing was changed.",
        "f_einrichtung_da": "The new brand has still been created and is in setup. You can add more documents there.",
        "f_nicht_gestartet": "The assistant's first round did not start just now. Write to it in the setup chat once "
                             "it is free.",
        "zur_einrichtung": "Go to the setup",
        "f_nicht_gestartet_web": "The assistant's first round did not start just now. Write to it in the setup chat "
                                 "once it is free, and mention the website there.",
        "m_nicht_gestartet": "The documents are saved. The assistant's first round did not start just now. Write to "
                             "it in the setup chat once it is free, and hand it the still unread documents with "
                             "“{knopf}”.",
        "m_nicht_gestartet_web": "The documents are saved. The assistant's first round did not start just now. Write "
                                 "to it in the setup chat once it is free, mention the website there, and hand it the "
                                 "still unread documents with “{knopf}”.",
        "f_rest_nicht_gestartet": "The others are saved. The assistant's first round did not start just now. Write to "
                                  "it in the setup chat once it is free, and hand it the still unread documents with "
                                  "“{knopf}”.",
        "f_rest_nicht_gestartet_web": "The others are saved. The assistant's first round did not start just now. "
                                      "Write to it in the setup chat once it is free, mention the website there, and "
                                      "hand it the still unread documents with “{knopf}”.",
        "f_neu_teils_1": "{n} of {gesamt} files was not saved: {liste}",
        "f_neu_teils_n": "{n} of {gesamt} files were not saved: {liste}",
        "f_neu_datei": "“{name}” – {grund}",
        "alle_marken": "Back to all brands",
        "g_neu_zu_lang": "Name and website are too long together. Please shorten the name or the website.",
        "g_webseite": "Please enter the website as one address starting with http:// or https://, without spaces "
                      "and without a user name or password.",
        "g_nicht_gespeichert": "The document could not be saved just now. Please try again later.",
        "g_nicht_erreichbar": "The marketing database cannot be reached.",
        "z_folien": "Slide set", "z_design": "Design & look", "z_bilder": "Images", "z_ton": "Tone",
        "z_hooks": "Hooks", "z_inhalt": "Content", "z_avatar": "Avatar", "z_stimme": "Voice",
        "speichern": "Save",
        "frage": "The assistant asks: {frage}",
        "frage_tun": "Tick what is right and save.",
        "vorgeschlagen": "suggested by the assistant",
        "k_folien": "Slides: {merkmale}", "k_ton": "Tone: {text}",
        "k_hooks_1": "1 hook", "k_hooks_n": "{n} hooks", "k_fakten_1": "1 fact", "k_fakten_n": "{n} facts",
        "k_bilder_1": "1 image", "k_bilder_n": "{n} images", "k_avatar": "Avatar image",
        "mm_grund_art_hell": "light background", "mm_grund_art_dunkel": "dark background",
        "mm_titel_lage_oben_links": "title top left", "mm_titel_lage_oben_mitte": "title top centre",
        "mm_titel_lage_mitte": "title in the middle",
        "mm_logo_ecke_oben_rechts": "logo top right", "mm_logo_ecke_unten_rechts": "logo bottom right",
        "mm_logo_ecke_unten_links": "logo bottom left", "mm_logo_ecke_keins": "no logo",
        "mm_dichte_luftig": "airy", "mm_dichte_dicht": "dense",
        "mm_akzent_form_balken": "bar", "mm_akzent_form_linie": "line", "mm_akzent_form_flaeche": "area",
        "mm_akzent_form_keine": "no accent",
        "stil_titel": "Style profile",
        "stil_wozu": "Tick for each document what it is a model for. From that, the assistant makes the style "
                     "profile for videos.",
        "stil_erstellt": "Style profile created on {datum}",
        "stil_da": "There is a style profile.",
        "stil_keins": "No style profile yet.",
        "stil_veraltet": "Out of date: {namen} – create it again",
        "stil_schalter": "Use documents as a style template for videos",
        "stil_neu": "Create the style profile again",
        "stil_nicht_lesbar": "The style profile cannot be read right now. Please reload later.",
        "m_kaestchen": "The boxes are saved.",
        "m_stil_neu": "The assistant is creating the style profile now. This takes a few minutes.",
        "m_stil_aktiv": "The switch is saved.",
        "g_stil_keine": "First tick for at least one document what it is a model for.",
        "g_kaestchen_unbekannt": "Unknown box.",
        "g_schalter": "The switch needs on or off.",
        "g_avatar": "Avatar only works for images.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    """Text dieses Moduls ohne Kontext (POST-Wege), wie marken_liste.tx."""
    return sprache.text(TEXTE, s, schluessel, **werte)


def _api_saetze() -> dict[str, str]:
    """Satz der API -> Schluessel in TEXTE. Gebaut aus den Konstanten von api/marke.py: ein neuer Grund in
    UNTERLAGE_ABGELEHNT ohne Text faellt im Test auf."""
    return {**{satz: "g_" + grund for grund, satz in api_marke.UNTERLAGE_ABGELEHNT.items()},
            api_marke.UNTERLAGEN_ABLAGE_FEHLT: "g_ablage_fehlt", api_marke.UNTERLAGEN_GRENZE: "g_grenze",
            api_marke.UNTERLAGE_UNBEKANNT: "g_unbekannt", api_marke.UNTERLAGEN_ZAHL: "g_zahl",
            api_marke.NEUE_MARKE_ZU_LANG: "g_neu_zu_lang", api_marke.WEBSEITE_UNGUELTIG: "g_webseite",
            api_marke.UNTERLAGE_NICHT_GESPEICHERT: "g_nicht_gespeichert",
            api_marke._NICHT_ERREICHBAR: "g_nicht_erreichbar",
            api_marke.STIL_KEINE: "g_stil_keine", api_marke.KAESTCHEN_UNBEKANNT: "g_kaestchen_unbekannt",
            api_marke.SCHALTER_FEHLT: "g_schalter", AVATAR_NUR_BILD: "g_avatar"}


def grund(s: str, satz: str) -> str:
    """Ablehnungssatz der API in der Sprache der Seite (deutsch bleibt er, wie er ist); ein unbekannter Satz (etwa
    durchgereicht von der Datenbank) bleibt ebenso, wie er ist."""
    schluessel = _api_saetze().get(satz)
    return tx(s, schluessel) if schluessel else satz


def koerper_max() -> int:
    """Hoechste Laenge eines Hochladens in Bytes: DATEIEN_MAX volle Dateien und Platz fuer Kopfzeilen und Felder."""
    return DATEIEN_MAX * unterlagen_ablage.GROESSE_MAX + 64 * 1024


def neue_marke_grenzen(s: str) -> dict[str, object]:
    """Grenzen fuer "Neue Marke" (marke.neue_marke_html und ihre Absagen) aus den Konstanten, in der Schreibweise der
    Sprache: anzahl Dateien, groesse je Datei, zeichen des Textes, je_lauf (so viele liest der Assistent zu Beginn,
    DATEIEN_MAX == chat.ANHAENGE_MAX)."""
    return {"anzahl": DATEIEN_MAX, "groesse": _groesse(s, unterlagen_ablage.GROESSE_MAX, knapp=True),
            "zeichen": _zahl(s, unterlagen_ablage.TEXT_MAX), "je_lauf": DATEIEN_MAX}


def heute() -> date:
    return date.today()


def _adresse(meldung: str, einrichtung: str | None = None) -> str:
    """Zurueck in den Abschnitt; die Meldung ist eines der festen Kennworte, nie etwas aus der Anfrage. Mit
    einrichtung (Kennung einer laufenden Einrichtung, nie ein Name) zurueck auf deren Seite."""
    teile = ([("einrichtung", einrichtung)] if einrichtung else []) + [(ANKER, meldung)]
    return f"{marke.SEITE}?{urllib.parse.urlencode(teile)}#{ANKER}"


def _seite(einrichtung: str | None) -> str:
    """Der Abschnitt auf der Seite der Marke oder der Einrichtung (ohne Meldung)."""
    if einrichtung:
        return f"{marke.SEITE}?{urllib.parse.urlencode([('einrichtung', einrichtung)])}#{ANKER}"
    return f"{marke.SEITE}#{ANKER}"


def _zurueck(s: str, einrichtung: str | None = None) -> tuple[str, str]:
    return _seite(einrichtung), tx(s, "zurueck")


def _abgelehnt(s: str, text: str, status: int = 422, einrichtung: str | None = None) -> Response:
    if status == 422:
        return huelle.abgelehnt(s, text, ziel=_zurueck(s, einrichtung))
    return huelle.fehlerseite(s, status, huelle.t(s, "f_eingabe_titel"), text, ziel=_zurueck(s, einrichtung))


def _vorab_abgelehnt(s: str, text: str, status: int = 422) -> Response:
    """Absage, bevor die Felder gelesen sind (zu gross, zerbrochen, zu lange Ansage): ob die Anfrage von der Seite
    der Marke oder einer Einrichtung kam, steht nur im ungelesenen Koerper. Darum neutral zur Liste aller Marken."""
    from spaces.marketing.api.oberflaeche import marken_liste     # im Rumpf: marken_liste bindet marke ein
    return huelle.fehlerseite(s, status, huelle.t(s, "f_eingabe_titel"), text,
                              ziel=(marken_liste.adresse(), tx(s, "alle_marken")))


# --- Anzeige ----------------------------------------------------------------------------------------------------

def _zahl(s: str, wert: float, stellen: int = 0) -> str:
    """Zahl in der Schreibweise der Sprache: de 20.000 und 1,5; en 20,000 und 1.5."""
    text = f"{wert:,.{stellen}f}"
    return text.translate(str.maketrans(",.", ".,")) if s == "de" else text


def _groesse(s: str, n: object, knapp: bool = False) -> str:
    """Bytes in KB oder MB mit einer Nachkommastelle; knapp (Grenzen): ganze Zahlen ohne ",0"."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return ""
    schluessel, wert = ("mb", n / (1024 * 1024)) if n >= 1024 * 1024 else ("kb", n / 1024)
    stellen = 0 if knapp and wert == int(wert) else 1
    return tx(s, schluessel, zahl=_zahl(s, wert, stellen))


def _ganz(wert: object) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert > 0 else None


def _kopf(k: Kontext, einrichtung: str | None = None) -> str:
    """CSRF und die Marke, fuer die diese Seite gebaut wurde: der POST vergleicht sie mit der Marke des Cookies
    (Quelle bleibt das Cookie), damit nichts in einer inzwischen anderswo gewechselten Marke landet. Auf der Seite
    einer Einrichtung statt dessen deren Kennung (Feld "einrichtung"); der POST laesst sie von
    marke.einrichtung_finden bestaetigen (_bezug)."""
    if einrichtung:
        return f'{marke.csrf_feld()}<input type="hidden" name="einrichtung" value="{e(einrichtung)}">'
    return f'{marke.csrf_feld()}<input type="hidden" name="firma" value="{e(str(k.firma or ""))}">'


def _knopf(k: Kontext, kopf: str, ziel: str, uid: str, text: str, leise: bool = True, **werte) -> str:
    klasse = ' class="leise"' if leise else ""
    return (f'<form method="post" action="{ziel}" class="anlegen">{kopf}'
            f'<input type="hidden" name="id" value="{e(uid)}">'
            f'<button type="submit"{klasse}>{e(k.t(TEXTE, text, **werte))}</button></form>')


def _lese_knopf(liste: list[dict], je_lauf: int) -> tuple[str, str] | None:
    """Der Lesen-Knopf ueber der Liste -> (Wert, Text-Schluessel), oder None ohne Unterlagen. Mit ungelesenen der
    Hauptknopf (UNGELESEN); sonst der leise ALLE, dessen Text die Zahl ehrlich nennt: alle oder die ersten je_lauf."""
    if not liste:
        return None
    if any(not u.get("gegeben_am") for u in liste):
        return UNGELESEN, "alle_lesen"
    return ALLE, "alle_nochmal" if len(liste) <= je_lauf else "erste_nochmal"


def _zeile(k: Kontext, kopf: str, u: dict, teil: object = None) -> str:
    """Ein Eintrag der Liste: Name, Angaben, die Kaestchen mit Rueckfrage (_kaestchen), darunter die Kurzfassung
    seines Teils im Stilprofil (_kurzfassung), dann Noch einmal lesen und Entfernen."""
    art = u.get("art") if u.get("art") in ARTEN else "datei"
    teile = [k.t(TEXTE, "art_" + art)]
    groesse = _groesse(k.sprache, u.get("groesse"))
    if groesse:
        teile.append(groesse)
    if u.get("angelegt_am"):
        teile.append(k.t(TEXTE, "abgelegt_am", datum=k.datum(u["angelegt_am"])))
    teile.append(k.t(TEXTE, "gegeben_am", datum=k.datum(u["gegeben_am"])) if u.get("gegeben_am")
                 else k.t(TEXTE, "ungelesen"))
    uid = str(u["id"])
    return (f'<li class="unterlage"><p class="titel">{e(str(u.get("anzeigename") or ""))}</p>'
            f'<p class="meta">{e(" · ".join(teile))}</p>'
            f'{_kaestchen(k, kopf, u)}{_kurzfassung(k, teil)}'
            f'<div class="marke-aktionen">{_knopf(k, kopf, f"{WEG}/lesen", uid, "nochmal")}'
            f'{_knopf(k, kopf, f"{WEG}/entfernen", uid, "entfernen")}</div></li>')


def _kaestchen(k: Kontext, kopf: str, u: dict) -> str:
    """Kaestchenzeile einer Unterlage (ohne Skript: angehakt + "Speichern"); avatar nur bei Bildern. Liegt eine
    Rueckfrage des Assistenten vor, steht sie darueber; hat er die Kaestchen gesetzt, steht es dahinter."""
    zwecke = u.get("zwecke") if isinstance(u.get("zwecke"), list) else []
    frage = u.get("frage") if isinstance(u.get("frage"), str) and u["frage"].strip() else None
    kopfzeile = (f'<p class="meta frage">{e(k.t(TEXTE, "frage", frage=frage))} {e(k.t(TEXTE, "frage_tun"))}</p>'
                 if frage else "")
    felder = "".join(
        f'<label><input type="checkbox" name="z_{z}" value="an"{" checked" if z in zwecke else ""}> '
        f'{e(k.t(TEXTE, "z_" + z))}</label> '
        for z in ZWECKE if z != "avatar" or u.get("art") == "bild")
    vermerk = (f' <span class="meta">{e(k.t(TEXTE, "vorgeschlagen"))}</span>'
               if u.get("zwecke_von") == "assistent" else "")
    return (f'{kopfzeile}<div class="marke-aktionen">'
            f'<form method="post" action="{WEG}/zwecke" class="anlegen kaestchen">{kopf}'
            f'<input type="hidden" name="id" value="{e(str(u["id"]))}">{felder}'
            f'<button type="submit" class="leise">{e(k.t(TEXTE, "speichern"))}</button>{vermerk}</form></div>')


def _kurzfassung(k: Kontext, teil: object) -> str:
    """Teil der Unterlage im Stilprofil in Worten ("Folien: heller Grund · ... · 6 Bilder"). Die API prueft je Teil
    nur folien auf ein Objekt; hier zaehlt nur, was den erwarteten Typ und einen bekannten Wert hat, Rest faellt
    still weg."""
    if not isinstance(teil, dict):
        return ""
    worte: list[str] = []
    folien = teil.get("folien")
    if isinstance(folien, dict):
        merkmale = [k.t(TEXTE, f"mm_{m}_{folien[m]}") for m in MERKMAL_REIHE
                    if isinstance(folien.get(m), str) and f"mm_{m}_{folien[m]}" in TEXTE["de"]]
        if merkmale:
            worte.append(k.t(TEXTE, "k_folien", merkmale=" · ".join(merkmale)))
    ton = " ".join(teil["ton"].split())[:TON_ZEICHEN] if isinstance(teil.get("ton"), str) else ""
    if ton:
        worte.append(k.t(TEXTE, "k_ton", text=ton))
    for feld in ("hooks", "fakten", "bilder"):
        n = _ganz(teil.get(feld))
        if n:
            worte.append(k.t(TEXTE, f"k_{feld}_1" if n == 1 else f"k_{feld}_n", n=n))
    if teil.get("avatar") is True:
        worte.append(k.t(TEXTE, "k_avatar"))
    return f'<p class="meta kurz">{e(" · ".join(worte))}</p>' if worte else ""


def _stilprofil(k: Kontext, kopf: str, stil: dict | None) -> str:
    """Block "Stilprofil" unter der Liste: Stand (erstellt am, oder noch keins), veraltete Unterlagen, Schalter
    "Unterlagen als Stilvorlage fuer Videos" und "Stilprofil neu erstellen". stil None: nicht lesbar, nur ein Satz.
    Ohne Kurzfassung keine veraltet-Liste (Ruling 4): sie nennte jede angehakte Unterlage."""
    teile = [f'<h3>{e(k.t(TEXTE, "stil_titel"))}</h3>']
    if stil is None:
        teile.append(f'<p class="fehler">{e(k.t(TEXTE, "stil_nicht_lesbar"))}</p>')
        return f'<div class="stilprofil">{"".join(teile)}</div>'
    teile.append(f'<p class="meta">{e(k.t(TEXTE, "stil_wozu"))}</p>')
    kurz = stil.get("kurz")
    if isinstance(kurz, dict):
        erstellt = kurz.get("erstellt_am")
        stand = (k.t(TEXTE, "stil_erstellt", datum=k.datum(erstellt)) if isinstance(erstellt, str) and erstellt
                 else k.t(TEXTE, "stil_da"))
        teile.append(f'<p class="meta">{e(stand)}</p>')
        veraltet = [n for n in stil.get("veraltet") or [] if isinstance(n, str) and n]
        if veraltet:
            teile.append(f'<p class="meta">{e(k.t(TEXTE, "stil_veraltet", namen=", ".join(veraltet)))}</p>')
    else:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "stil_keins"))}</p>')
    an = " checked" if stil.get("aktiv") is not False else ""
    schalter = (f'<form method="post" action="{WEG}/stil_aktiv" class="anlegen">{kopf}'
                f'<label><input type="checkbox" name="aktiv" value="an"{an}> {e(k.t(TEXTE, "stil_schalter"))}</label> '
                f'<button type="submit" class="leise">{e(k.t(TEXTE, "speichern"))}</button></form>')
    neu = (f'<form method="post" action="{WEG}/stil_neu" class="anlegen">{kopf}'
           f'<button type="submit">{e(k.t(TEXTE, "stil_neu"))}</button></form>')
    teile.append(f'<div class="marke-aktionen">{schalter}{neu}</div>')
    return f'<div class="stilprofil">{"".join(teile)}</div>'


def _meldung(k: Kontext, knopf: str | None = None) -> str:
    """Satz zum Kennwort der Adresse. knopf: Text des Lesen-Knopfs, den der Abschnitt gerade zeigt (Fix-Welle M1:
    nach einem doppelten Absenden ist schon alles gegeben, dann ist es der leise); ohne Liste der Hauptknopf."""
    code = k.request.query_params.get(ANKER)
    if code not in MELDUNGEN:
        return ""
    satz = k.t(TEXTE, "m_" + code, knopf=knopf or k.t(TEXTE, "alle_lesen"), je_lauf=DATEIEN_MAX)
    return f'<p class="erfolg">{e(satz)}</p>'


def _formulare(k: Kontext, kopf: str, grenzen: dict) -> str:
    text_max = _ganz(grenzen.get("text"))
    laenge = f' maxlength="{text_max}"' if text_max else ""
    hochladen = (f'<h3>{e(k.t(TEXTE, "hochladen_titel"))}</h3>'
                 f'<form method="post" action="{WEG}/hochladen" enctype="multipart/form-data" class="editor">'
                 f'{kopf}'
                 f'<label><span>{e(k.t(TEXTE, "dateien"))}</span> '
                 f'<input type="file" name="datei" multiple accept="{ANNEHMEN}" required></label>'
                 f'<p class="meta">{e(k.t(TEXTE, "ziehen"))}</p>'
                 f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "hochladen"))}</button></p></form>')
    text = (f'<h3>{e(k.t(TEXTE, "text_titel"))}</h3>'
            f'<form method="post" action="{WEG}/text" class="editor">{kopf}'
            f'<label><span>{e(k.t(TEXTE, "t_titel"))}</span> '
            f'<input type="text" name="titel" maxlength="{TITEL_MAX}"></label>'
            f'<label><span>{e(k.t(TEXTE, "t_text"))}</span> '
            f'<textarea name="text" rows="8"{laenge} required></textarea></label>'
            f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "text_ablegen"))}</button></p></form>')
    return hochladen + text


async def abschnitt_html(k: Kontext, einrichtung: str | None = None) -> str:
    """Der Abschnitt fuer die gewaehlte Marke (k.firma) oder, mit einrichtung, fuer diese laufende Einrichtung
    (Stufe 3; marke.bauen hat sie mit einrichtung_finden bestaetigt). Nicht lesbar: ein Satz, die Seite bleibt
    (200)."""
    kopf = _kopf(k, einrichtung)
    teile = [f'<h2>{e(k.t(TEXTE, "titel"))}</h2>', _meldung(k), f'<p class="meta">{e(k.t(TEXTE, "wozu"))}</p>']
    if einrichtung:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "e_wozu"))}</p>')
    try:
        stand = await run_in_threadpool(daten.marke_unterlagen, einrichtung or str(k.firma))
    except daten.DatenFehler:
        teile.append(f'<p class="fehler">{e(k.t(TEXTE, "nicht_lesbar"))}</p>')
        return _abschnitt(teile)
    if not stand["eingerichtet"]:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "nicht_eingerichtet"))}</p>')
        return _abschnitt(teile)
    grenzen = stand["grenzen"]
    je_lauf = _ganz(grenzen.get("je_lauf")) or DATEIEN_MAX
    satz = k.t(TEXTE, "grenzen", je_lauf=je_lauf, zeichen=_zahl(k.sprache, LESEN_ZEICHEN),
               groesse=_groesse(k.sprache, grenzen.get("groesse"), knapp=True), je_marke=grenzen.get("je_marke"))
    teile.append(f'<p class="meta">{e(satz)}</p>')
    liste = stand["unterlagen"]
    ungelesen = [u for u in liste if not u.get("gegeben_am")]
    lese_knopf = _lese_knopf(liste, je_lauf)
    if lese_knopf is not None:
        wert, schluessel = lese_knopf
        teile[1] = _meldung(k, k.t(TEXTE, schluessel, je_lauf=je_lauf))      # nennt den Knopf, den es hier gibt
        teile.append(_knopf(k, kopf, f"{WEG}/lesen", wert, schluessel, leise=wert == ALLE, je_lauf=je_lauf))
    if len(ungelesen) > je_lauf:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "mehr_ungelesen", n=len(ungelesen), je_lauf=je_lauf))}</p>')
    if liste:
        stil = await _stil_lesen(einrichtung or str(k.firma))
        kurz = stil.get("kurz") if stil is not None else None
        je_id = kurz.get("teile") if isinstance(kurz, dict) and isinstance(kurz.get("teile"), dict) else {}
        teile.append(f'<ul class="unterlagen-liste">{"".join(_zeile(k, kopf, u, je_id.get(u["id"])) for u in liste)}'
                     f'</ul>')
        teile.append(_stilprofil(k, kopf, stil))
    else:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>')
    teile.append(_formulare(k, kopf, grenzen))
    return _abschnitt(teile)


async def _stil_lesen(mandant: str) -> dict | None:
    """Block "stil" der Marke (stil_daten.stil, ein zweiter Aufruf der Unterlagen-Route; Ruling 5), None wenn nicht
    lesbar: dann bleiben Liste und Kaestchen, nur der Block sagt es."""
    try:
        return await run_in_threadpool(stil_daten.stil, mandant)
    except daten.DatenFehler:
        return None


def _abschnitt(teile: list[str]) -> str:
    return f'<section class="gruppe unterlagen" id="{ANKER}">{"".join(teile)}</section>'


# --- Zerlegen eines mehrteiligen Koerpers -----------------------------------------------------------------------

class Kaputt(ValueError):
    """Der Koerper ist kein vollstaendiges, wohlgeformtes multipart/form-data: das ganze Hochladen gilt nicht."""


@dataclass
class Teil:
    name: str
    dateiname: str | None
    inhalt: bytes


_GRENZE = re.compile(r"[0-9A-Za-z'()+_,\-./:=? ]{0,69}[0-9A-Za-z'()+_,\-./:=?]")
_GRENZE_PARAM = re.compile(r';\s*boundary\s*=\s*(?:"([^"]*)"|([^;\s]*))', re.IGNORECASE)
_PARAM = re.compile(r'\s*;\s*([!#$%&\'*+.^_`|~0-9A-Za-z-]+)\s*=\s*(?:"([^"]*)"|([^\s;"]*))')


def _grenze(inhaltstyp: str) -> bytes:
    art, _, rest = (inhaltstyp or "").partition(";")
    if art.strip().lower() != "multipart/form-data":
        raise Kaputt("art")
    m = _GRENZE_PARAM.search(";" + rest)
    wert = (m.group(1) if m.group(1) is not None else m.group(2)) if m else ""
    if len(wert) > GRENZE_MAX or not _GRENZE.fullmatch(wert):
        raise Kaputt("grenze")
    return wert.encode("ascii")


def _parameter(wert: str) -> tuple[str, dict[str, str]]:
    """Content-Disposition in Art und Parameter. Werte in Anfuehrung ohne Rueckstrich-Flucht (alte Browser senden
    Windows-Pfade roh); doppelte Parameter oder Reste: Kaputt."""
    art, trenner, rest = wert.partition(";")
    werte: dict[str, str] = {}
    rest = trenner + rest
    pos = 0
    while rest[pos:].strip(" \t;"):
        m = _PARAM.match(rest, pos)
        if m is None:
            raise Kaputt("parameter")
        name = m.group(1).lower()
        if name in werte:
            raise Kaputt("parameter")
        werte[name] = m.group(2) if m.group(2) is not None else m.group(3)
        pos = m.end()
    return art.strip().lower(), werte


def _dateiname(werte: dict[str, str]) -> str | None:
    """filename* (RFC 5987, nur UTF-8) vor filename; im einfachen Wert ist " als %22 kodiert (Browser)."""
    if "filename*" in werte:
        zeichensatz, _, rest = werte["filename*"].partition("'")
        _sprache, _, kodiert = rest.partition("'")
        if zeichensatz.lower() != "utf-8":
            raise Kaputt("zeichensatz")
        try:
            return urllib.parse.unquote(kodiert, encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            raise Kaputt("zeichensatz") from None
    if "filename" in werte:
        return werte["filename"].replace("%22", '"')
    return None


def _teil(roh: bytes | bytearray, sicht: memoryview, anfang: int, ende: int) -> Teil:
    """Ein Teil zwischen zwei Trennern (roh[anfang:ende]): CRLF, Kopfzeilen bis zur ersten Leerzeile (hoechstens
    KOPF_MAX), dann der Inhalt. Gesucht wird in roh mit Grenzen; kopiert werden nur Kopf und Inhalt, je einmal."""
    if ende - anfang < 2 or roh[anfang:anfang + 2] != b"\r\n":
        raise Kaputt("zeile")
    anfang += 2
    if roh[anfang:anfang + 2] == b"\r\n" and anfang + 2 <= ende:     # keine Kopfzeilen
        kopf, start = b"", anfang + 2
    else:
        leer = roh.find(b"\r\n\r\n", anfang, min(ende, anfang + KOPF_MAX + 4))
        if leer < 0 or leer - anfang > KOPF_MAX:
            raise Kaputt("kopf")
        kopf, start = bytes(sicht[anfang:leer]), leer + 4
    disposition = None
    for zeile in kopf.decode("utf-8", errors="replace").split("\r\n") if kopf else []:
        name, doppelpunkt, wert = zeile.partition(":")
        if not doppelpunkt:
            raise Kaputt("kopf")
        if name.strip().lower() == "content-disposition":
            if disposition is not None:
                raise Kaputt("kopf")
            disposition = wert.strip()
    if disposition is None:
        raise Kaputt("kopf")
    art, werte = _parameter(disposition)
    if art != "form-data" or "name" not in werte:
        raise Kaputt("kopf")
    return Teil(name=werte["name"].replace("%22", '"'), dateiname=_dateiname(werte),
                inhalt=bytes(sicht[start:ende]))


def teile(inhaltstyp: str, roh: bytes | bytearray) -> list[Teil]:
    """multipart/form-data zerlegen. Trenner ist CRLF--<grenze> (die Zeile vor der Grenze gehoert zum Trenner), nur
    der erste darf ohne CRLF ganz am Anfang stehen; davor ist Vorspann, nach --<grenze>-- folgt nur noch Nachspann.
    Inhalte bleiben Byte fuer Byte gleich. Ohne schliessende Grenze, mit mehr als TEILE_MAX Teilen oder sonst
    unvollstaendig: Kaputt.

    Sparsam: kein split und keine Kopie des Koerpers; der Trenner wird mit find von Stelle zu Stelle
    gesucht und das Zerlegen endet beim TEILE_MAX + 1. Teil. Jeder Inhalt wird genau einmal kopiert."""
    grenze = _grenze(inhaltstyp)
    trenner = b"\r\n--" + grenze
    if roh[:len(grenze) + 2] == b"--" + grenze:
        pos = len(grenze) + 2
    else:
        erster = roh.find(trenner)
        if erster < 0:
            raise Kaputt("grenze")
        pos = erster + len(trenner)
    aus: list[Teil] = []
    with memoryview(roh) as sicht:
        while True:                                   # pos steht direkt hinter einem Trenner
            if roh[pos:pos + 2] == b"--":
                return aus
            if len(aus) >= TEILE_MAX:
                raise Kaputt("zahl")
            ende = roh.find(trenner, pos)
            if ende < 0:
                raise Kaputt("schluss")
            aus.append(_teil(roh, sicht, pos, ende))
            pos = ende + len(trenner)


# --- Formulare --------------------------------------------------------------------------------------------------

async def _koerper(request: Request, grenze: int) -> bytearray | None:
    """Koerper stueckweise in EINEN Puffer lesen; None, sobald er die Grenze ueberschreiten wuerde (gezaehlt wird,
    was ankommt, nicht was angesagt war; der Rest wird nie gelesen)."""
    puffer = bytearray()
    async for stueck in request.stream():
        if len(puffer) + len(stueck) > grenze:
            return None
        puffer += stueck
    return puffer


ZU_GROSS, KAPUTT = "zu_gross", "kaputt"     # Kennworte von mehrteilig_lesen; der Aufrufer sagt es mit seinem Satz


async def mehrteilig_lesen(request: Request, grenze: int
                           ) -> tuple[Response | str | None, str, list[Teil], dict[str, str]]:
    """Gemeinsamer Anfang eines mehrteiligen POST (Hochladen hier, seit Stufe 3 auch "Neue Marke" in marke.neu):
    Zugang, Sprache, sec-fetch-site cross-site (wie csrf_ok, aber vor dem Lesen), die angesagte Laenge (vor dem
    Lesen), der Koerper mit harter Grenze, das Zerlegen im Threadpool (ein grosser Koerper haelt die Schleife nicht),
    CSRF aus den Feldern. -> (Absage, Sprache, Teile, Felder). Absage: eine fertige Seite (Zugang, CSRF), ZU_GROSS,
    KAPUTT oder None. Felder: je Name das erste Feld ohne Dateinamen, als Text."""
    fehler = huelle.zugang_fehler(request)
    s = huelle.sprache_von(request)
    if fehler is not None:
        return fehler, s, [], {}
    if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":   # wie csrf_ok, aber vor dem Lesen
        return huelle.fehlerseite(s, 403, huelle.t(s, "f_csrf_titel"), huelle.t(s, "f_csrf_text")), s, [], {}
    laenge = request.headers.get("content-length") or ""
    if not (laenge.isascii() and laenge.isdigit()):
        return KAPUTT, s, [], {}
    if int(laenge) > grenze:
        return ZU_GROSS, s, [], {}
    roh = await _koerper(request, grenze)
    if roh is None:
        return ZU_GROSS, s, [], {}
    try:                                              # im Threadpool: ein grosser Koerper haelt die Schleife nicht
        stuecke = await run_in_threadpool(teile, request.headers.get("content-type") or "", roh)
    except Kaputt:
        return KAPUTT, s, [], {}
    del roh                                           # die Inhalte sind kopiert; der Puffer kann weg
    felder: dict[str, str] = {}
    for t in stuecke:
        if t.dateiname is None:
            felder.setdefault(t.name, t.inhalt.decode("utf-8", errors="replace"))
    if not huelle.csrf_ok(request, felder):
        return huelle.fehlerseite(s, 403, huelle.t(s, "f_csrf_titel"), huelle.t(s, "f_csrf_text")), s, [], {}
    return None, s, stuecke, felder


def dateien(stuecke: list[Teil]) -> list[Teil]:
    """Nur das Dateifeld "datei" zaehlt; ein leeres (keine Datei gewaehlt) schickt der Browser trotzdem mit."""
    return [t for t in stuecke if t.name == "datei" and t.dateiname is not None
            and not (t.dateiname == "" and t.inhalt == b"")]


async def _firma(request: Request, s: str, felder: dict, einrichtungsweg: bool = False
                 ) -> tuple[Response | None, str | None]:
    """Firma der Anfrage wie huelle.formular_mit_firma (huelle.firma_fuer_formular): fest aus dem Einlass, die Felder
    einrichtung und firma nur mit dieser Marke (sonst 404); sonst wie bisher das Cookie gegen die aktiven Firmen.
    einrichtungsweg: nur hochladen (Unterlagen einer laufenden Einrichtung), nie marke.neu."""
    fehler, firma = await huelle.firma_fuer_formular(request, s, felder, einrichtungsweg)
    if fehler is not None:
        return fehler, None
    if firma is None:
        return huelle.fehlerseite(s, 422, huelle.t(s, "f_eingabe_titel"), huelle.t(s, "keine_firma")), None
    return None, firma


firma_lesen = _firma                # oeffentlich fuer marke.neu (Stufe 3)


async def _lesen_lassen(firma: str, ids: list[str]) -> str | None:
    """EIN Lauf des Assistenten fuer alle ids nach dem Ablegen; None, wenn er ihn annahm (oder es nichts zu lesen
    gibt). Sonst ein Kennwort aus UEBERGABE: "spaeter", wenn die API ablehnt (meist arbeitet der Assistent gerade),
    "uebergabe" bei jeder anderen Stoerung. Abgelegt bleibt alles; ein Satz der API geht nicht weiter."""
    if not ids:
        return None
    try:
        await run_in_threadpool(daten.unterlagen_lesen, firma, list(dict.fromkeys(ids)), marke.VON)
    except daten.DatenFehler as f:
        spaeter, uebergabe = UEBERGABE
        return spaeter if f.art == "abgelehnt" else uebergabe
    return None


def _marke_der_seite(s: str, form: dict, firma: str | None) -> Response | None:
    """Absage, wenn das Formular fuer eine andere Marke gezeigt wurde als die, die das Cookie jetzt waehlt (wie
    loeschen.py, g_firma). Fehlt das Feld, gilt das ebenso: geschrieben wird nur in die Marke, die zu sehen war."""
    gezeigt = form.get("firma")
    if not isinstance(gezeigt, str) or not gezeigt or gezeigt != firma:
        return _abgelehnt(s, tx(s, "f_firma"))
    return None


async def _bezug(s: str, form: dict, firma: str | None) -> tuple[Response | None, str, str | None]:
    """Wohin ein POST der vier Handler schreibt -> (Absage, Marke, Einrichtung). Ohne Feld "einrichtung": die
    gewaehlte aktive Marke, geprueft wie bisher (_marke_der_seite). Mit "einrichtung" (Stufe 3): nur eine LAUFENDE
    Einrichtung, die marke.einrichtung_finden bestaetigt, sonst Absage (abgebrochen, unbekannt, leer, eine aktive
    Marke); traegt das Formular dazu noch "firma", passt es zu keiner Seite und wird abgelehnt. Geschrieben wird dann
    in die Einrichtung; die Marke des Cookies spielt dafuer keine Rolle."""
    if "einrichtung" not in form:
        return _marke_der_seite(s, form, firma), str(firma), None
    if "firma" in form:
        return _abgelehnt(s, tx(s, "f_bezug")), "", None
    try:
        eintrag = await marke.einrichtung_finden(form.get("einrichtung"))
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f), "", None
    if eintrag is None:
        return _abgelehnt(s, tx(s, "f_einrichtung")), "", None
    return None, eintrag["id"], eintrag["id"]


def _nach_ablage(s: str, ids: list[str], nicht: str | None, gruende: list[str], gesamt: int,
                 einrichtung: str | None = None) -> Response:
    """Alles abgelegt: 303 zurueck mit Kennwort ("abgelegt", oder aus UEBERGABE, wenn nur die Uebergabe scheiterte).
    Mit wenigstens einer abgelehnten Datei statt dessen die Seite mit Zahl und Gruenden (422), denn in die Adresse
    darf nichts als ein Kennwort; dort sagt ein fester Satz, wie es um die uebrigen steht."""
    if not gruende:
        return RedirectResponse(_adresse(nicht or "abgelegt", einrichtung), status_code=303)
    return _abgelehnt(s, _ablehnungssatz(s, ids, nicht, gruende, gesamt), einrichtung=einrichtung)


def _ablehnungssatz(s: str, ids: list[str], nicht: str | None, gruende: list[str], gesamt: int) -> str:
    """Zahl und Gruende der abgelehnten Dateien (jeder Grund einmal, nie ein Dateiname) und, wenn etwas abgelegt ist,
    ein fester Satz, wie es um die uebrigen steht."""
    satz = " ".join(dict.fromkeys(gruende))
    if not ids:
        return tx(s, "f_nichts", gruende=satz)
    rest = tx(s, "f_rest_" + (nicht or "gelesen"), knopf=tx(s, "alle_lesen"))
    schluessel = "f_teils_1" if len(gruende) == 1 else "f_teils_n"
    return tx(s, schluessel, n=len(gruende), gesamt=gesamt, gruende=satz) + " " + rest


async def hochladen(request: Request) -> Response:
    """Eine bis DATEIEN_MAX Dateien ablegen und EINEN Lauf des Assistenten anstossen. Ablauf wie
    huelle.formular_mit_firma (Zugang, Sprache, CSRF, Firma), nur dass der Koerper mehrteilig ist und mit harter
    Grenze gelesen wird (mehrteilig_lesen). Ziel: die gewaehlte Marke oder eine laufende Einrichtung (_bezug)."""
    fehler, s, stuecke, felder = await mehrteilig_lesen(request, koerper_max())
    if isinstance(fehler, Response):
        return fehler
    if fehler == ZU_GROSS:
        zu_gross = tx(s, "f_zu_gross", anzahl=DATEIEN_MAX,
                      groesse=_groesse(s, unterlagen_ablage.GROESSE_MAX, knapp=True))
        return _vorab_abgelehnt(s, zu_gross, status=413)
    if fehler == KAPUTT:
        return _vorab_abgelehnt(s, tx(s, "f_kaputt"))
    fehler, firma = await _firma(request, s, felder, einrichtungsweg=True)   # _bezug: auch in der Einrichtung
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, felder, firma)
    if fehler is not None:
        return fehler
    gewaehlt = dateien(stuecke)
    if not gewaehlt:
        return _abgelehnt(s, tx(s, "f_keine_datei"), einrichtung=ein)
    if len(gewaehlt) > DATEIEN_MAX:
        return _abgelehnt(s, tx(s, "f_zu_viele", anzahl=DATEIEN_MAX), einrichtung=ein)
    ids: list[str] = []
    gruende: list[str] = []
    for t in gewaehlt:
        try:
            antwort = await run_in_threadpool(daten.unterlage_ablegen, mandant, t.dateiname, t.inhalt, marke.VON)
        except daten.DatenFehler as f:
            if f.art != "abgelehnt":
                return huelle.daten_fehlerseite(s, f)
            gruende.append(grund(s, f.grund) if f.grund else tx(s, "f_datei"))
            continue
        ids.append(antwort["id"])
    nicht = await _lesen_lassen(mandant, ids)
    return _nach_ablage(s, ids, nicht, gruende, len(gewaehlt), ein)


def _abgelehnte_datei(s: str, x: dict) -> str:
    """Eine abgelehnte Datei der neuen Marke mit IHREM Grund. Der Name steht nur im Text der Seite (huelle.fehlerseite
    maskiert ihn mit e()), nie in einer Adresse oder Protokollzeile."""
    satz = grund(s, x["grund"]) if isinstance(x.get("grund"), str) and x["grund"] else tx(s, "f_datei")
    name = " ".join(str(x.get("name") or "").split())
    return tx(s, "f_neu_datei", name=name, grund=satz) if name else satz


def nach_neuer_marke(s: str, antwort: dict, gesamt: int, webseite: bool = False) -> Response:
    """Rueckmeldung nach daten.marke_neu_mit_unterlagen (marke.neu, Stufe 3) fuer `gesamt` mitgegebene Unterlagen.
    Ohne Ablehnung: 303 auf die Seite der Einrichtung mit einem Kennwort - "nicht_gestartet" (mit Webseite
    "nicht_gestartet_web"), wenn die erste Runde nicht lief: die Webseite stand nur in deren Startnachricht, also sagt
    die Seite, dass der Betreiber sie dem Assistenten im Chat nennt; "spaeter", wenn der Assistent gerade arbeitet
    (fortgesetzte Einrichtung, die Startrunde gibt es schon); "rest", wenn mehr abgelegt ist, als der Assistent
    darin liest, sonst "abgelegt". Mit Ablehnungen: die 422-Seite mit jeder abgelehnten Datei und ihrem Grund, dazu
    derselbe Stand der uebrigen und der Satz, dass die Marke trotzdem in Einrichtung ist, und ein Verweis dorthin (in
    die Adresse geht nur die Kennung der Einrichtung)."""
    ein = str(antwort["einrichtung"]["id"])                 # daten.marke_neu_mit_unterlagen hat sie geprueft
    u = antwort.get("unterlagen") if isinstance(antwort.get("unterlagen"), dict) else {}
    abgelegt = [x for x in u.get("abgelegt") or [] if isinstance(x, str)]
    gegeben = _ganz(u.get("gegeben")) or 0
    abgelehnt = [x for x in u.get("abgelehnt") or [] if isinstance(x, dict)]
    uebergabe = u.get("uebergabe")
    web = "_web" if webseite else ""
    if not abgelehnt:
        if uebergabe == "fehler":
            code = "nicht_gestartet" + web
        elif uebergabe == "spaeter":
            code = "spaeter"
        else:
            code = "rest" if gegeben < len(abgelegt) else "abgelegt"
        return RedirectResponse(_adresse(code, ein), status_code=303)
    liste = " ".join(_abgelehnte_datei(s, x) for x in abgelehnt)
    teile = [tx(s, "f_neu_teils_1" if len(abgelehnt) == 1 else "f_neu_teils_n", n=len(abgelehnt), gesamt=gesamt,
                liste=liste)]
    if abgelegt:
        rest = {"fehler": "f_rest_nicht_gestartet" + web, "spaeter": "f_rest_spaeter"}.get(uebergabe, "f_rest_gelesen")
        teile.append(tx(s, rest, knopf=tx(s, "alle_lesen")))
    elif uebergabe == "fehler":
        teile.append(tx(s, "f_nicht_gestartet" + web))
    teile.append(tx(s, "f_einrichtung_da"))
    return huelle.abgelehnt(s, " ".join(teile), ziel=(_seite(ein), tx(s, "zur_einrichtung")))


def _titel(s: str, roh: object) -> str:
    """Anzeigename eines eingefuegten Textes: Titel (Schraegstriche ersetzt, die API naehme sonst nur den letzten
    Pfadteil) oder der Standardtitel mit Datum; endet auf .txt, ausser er endet schon auf .txt oder .md."""
    titel = " ".join(str(roh or "").split()).replace("/", "-").replace("\\", "-")[:TITEL_MAX].strip()
    if not titel:
        titel = tx(s, "standard_titel", datum=huelle.tag(s, heute()))
    return titel if titel.lower().endswith((".txt", ".md")) else titel + ".txt"


text_titel = _titel                 # oeffentlich fuer marke.neu (Stufe 3): dieselben Regeln fuer Titel und Namen


def text_inhalt(roh: object) -> str:
    """Eingefuegter Text mit Zeilenenden \\n (Browser senden \\r\\n); geprueft wird danach auf leer und TEXT_MAX."""
    return str(roh or "").replace("\r\n", "\n").replace("\r", "\n")


def text_grenze() -> int:
    """Hoechste Laenge des Text-Formulars in Bytes: urlencodiert braucht ein Zeichen bis zu 12 Bytes (4 UTF-8-Bytes
    als %XX), dazu Titel und Felder. So entscheidet immer die Zeichenpruefung, nie ein geleertes Formular (403)."""
    return 12 * unterlagen_ablage.TEXT_MAX + 4096


async def text(request: Request) -> Response:
    """Eingefuegten Text als .txt (UTF-8) ablegen und lesen lassen wie beim Hochladen. Die angesagte Laenge wird vor
    dem Lesen geprueft (nach dem Zugang): darueber, fehlend oder unlesbar ist der Text zu lang (422)."""
    text_max = unterlagen_ablage.TEXT_MAX
    fehler = huelle.zugang_fehler(request)
    if fehler is not None:
        return fehler
    laenge = request.headers.get("content-length") or ""
    if not (laenge.isascii() and laenge.isdigit()) or int(laenge) > text_grenze():
        s = huelle.sprache_von(request)
        return _vorab_abgelehnt(s, tx(s, "f_text_lang", max=_zahl(s, text_max)))
    fehler, s, form, firma = await huelle.formular_mit_firma(request, text_grenze(), einrichtungsweg=True)
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    inhalt = text_inhalt(form.get("text"))
    if not inhalt.strip():
        return _abgelehnt(s, tx(s, "f_text_leer"), einrichtung=ein)
    if len(inhalt) > text_max:
        return _abgelehnt(s, tx(s, "f_text_lang", max=_zahl(s, text_max)), einrichtung=ein)
    try:
        antwort = await run_in_threadpool(daten.unterlage_ablegen, mandant, _titel(s, form.get("titel")),
                                          inhalt.encode("utf-8"), marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)), einrichtung=ein)
        return huelle.daten_fehlerseite(s, f)
    nicht = await _lesen_lassen(mandant, [antwort["id"]])
    return RedirectResponse(_adresse(nicht or "abgelegt", ein), status_code=303)


async def _liste(s: str, mandant: str, einrichtung: str | None = None) -> tuple[Response | None, list[dict], int]:
    """Frisch gelesene Liste der Marke (oder Einrichtung) und je_lauf der API (sonst DATEIEN_MAX); nicht
    eingerichtet: Absage mit Satz."""
    stand = await run_in_threadpool(daten.marke_unterlagen, mandant)
    je_lauf = _ganz(stand["grenzen"].get("je_lauf")) or DATEIEN_MAX
    if not stand["eingerichtet"]:
        return _abgelehnt(s, tx(s, "nicht_eingerichtet"), einrichtung=einrichtung), [], je_lauf
    return None, stand["unterlagen"], je_lauf


async def entfernen(request: Request) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # _bezug
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    try:
        fehler, liste, _ = await _liste(s, mandant, ein)
        if fehler is not None:
            return fehler
        if not uid or uid not in {u["id"] for u in liste}:
            return _abgelehnt(s, tx(s, "f_unbekannt"), einrichtung=ein)
        await run_in_threadpool(daten.unterlage_entfernen, mandant, uid, marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)), einrichtung=ein)
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(_adresse("entfernt", ein), status_code=303)


async def lesen(request: Request) -> Response:
    """Eine Unterlage noch einmal lesen lassen, oder (id = UNGELESEN) die ersten je_lauf ungelesenen, oder (id = ALLE,
    Fix-Welle F2) die ersten je_lauf der Liste, gleich ob schon gegeben. Jeder andere Wert muss eine Kennung der
    frisch gelesenen Liste sein."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # _bezug
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    try:
        fehler, liste, je_lauf = await _liste(s, mandant, ein)
        if fehler is not None:
            return fehler
        if uid == UNGELESEN:
            ids = [u["id"] for u in liste if not u.get("gegeben_am")][:je_lauf]
            if not ids:
                return _abgelehnt(s, tx(s, "f_keine_ungelesenen"), einrichtung=ein)
        elif uid == ALLE:
            ids = [u["id"] for u in liste][:je_lauf]
            if not ids:
                return _abgelehnt(s, tx(s, "f_keine_unterlagen"), einrichtung=ein)
        elif uid and uid in {u["id"] for u in liste}:
            ids = [uid]
        else:
            return _abgelehnt(s, tx(s, "f_unbekannt"), einrichtung=ein)
        await run_in_threadpool(daten.unterlagen_lesen, mandant, ids, marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)), einrichtung=ein)
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(_adresse("gelesen", ein), status_code=303)


# --- Kaestchen und Stilprofil (Plan Unterlagen als Stilvorlage, 10.12.2026) --------------------------------------

def _abgelehnt_oder_gestoert(s: str, f: daten.DatenFehler, einrichtung: str | None) -> Response:
    if f.art == "abgelehnt":
        return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)), einrichtung=einrichtung)
    return huelle.daten_fehlerseite(s, f)


async def zwecke(request: Request) -> Response:
    """Kaestchen einer Unterlage speichern: angehakt sind die Felder z_<kaestchen> mit dem Wert "an", in der Reihenfolge
    von ZWECKE; alles andere faellt weg (welche gelten, prueft die Datenbank). Nur Kennungen der frisch gelesenen
    Liste. Ein Satz der Datenbank (Avatar bei einem Nicht-Bild) kommt als Seite mit dem Satz."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # _bezug
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    gewaehlt = [z for z in ZWECKE if form.get("z_" + z) == "an"]
    try:
        fehler, liste, _ = await _liste(s, mandant, ein)
        if fehler is not None:
            return fehler
        if not uid or uid not in {u["id"] for u in liste}:
            return _abgelehnt(s, tx(s, "f_unbekannt"), einrichtung=ein)
        await run_in_threadpool(stil_daten.unterlage_zwecke, mandant, uid, gewaehlt, marke.VON)
    except daten.DatenFehler as f:
        return _abgelehnt_oder_gestoert(s, f, ein)
    return RedirectResponse(_adresse("kaestchen", ein), status_code=303)


async def stil_aktiv(request: Request) -> Response:
    """Schalter "Unterlagen als Stilvorlage fuer Videos": angehakt (aktiv=an) ist an, sonst aus (ein nicht
    angehaktes Kaestchen schickt der Browser gar nicht)."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # _bezug
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    try:
        await run_in_threadpool(stil_daten.stil_aktiv, mandant, form.get("aktiv") == "an", marke.VON)
    except daten.DatenFehler as f:
        return _abgelehnt_oder_gestoert(s, f, ein)
    return RedirectResponse(_adresse("stil_aktiv", ein), status_code=303)


async def stil_neu(request: Request) -> Response:
    """Knopf "Stilprofil neu erstellen": EIN Auftrag an den Assistenten (die API waehlt die Unterlagen). Ohne
    angehakte Unterlage zeigt die Seite den Satz der API (STIL_KEINE)."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # _bezug
    if fehler is not None:
        return fehler
    fehler, mandant, ein = await _bezug(s, form, firma)
    if fehler is not None:
        return fehler
    try:
        await run_in_threadpool(stil_daten.stil_neu, mandant, marke.VON)
    except daten.DatenFehler as f:
        return _abgelehnt_oder_gestoert(s, f, ein)
    return RedirectResponse(_adresse("stil_neu", ein), status_code=303)

"""Markenseite. Vorbild: sales-claw ui_marke. Daten: GET /api/pult/marke.

Zwei Reiter (09.12.2026): "Diese Marke" und "Alle Marken" (?ansicht=alle, marken_liste.py: jede Marke mit Stand,
Oeffnen/Fortsetzen/Abbrechen/Loeschen, oben "Neue Marke").
- "Diese Marke": oben das Markenblatt, darunter vier Gruppen (marke_ansicht.py). Hauptweg fuer Aenderungen ist der
  Marken-Assistent in der Chat-Leiste rechts (assistent.leiste); still daneben "Von Hand ändern" je Gruppe
  (?aendern=<gruppe>, gruppe_formular_html) mit nur ihren Feldern. Der Server setzt daraus das ganze Formular
  zusammen (formular_lesen), weil die API fehlende Abschnitte sonst leert. Jede Aenderung ist nur ein Auftrag an
  /api/pult/marke/bearbeiten; der Vorschlag des Assistenten steht oben (vorher/nachher) und wird hier uebernommen
  oder verworfen. Rechtsangaben haben kein Formular. Abschnitte und ihre Namen sind Inhalt und bleiben in ihrer
  Sprache.
- Einrichtung (?einrichtung=<id>, angelegt ueber "Neue Marke" wie /marke_neu in Sales): Fortschritt der Schritte 1
  bis 6, das Profil ohne "Von Hand ändern" und die Leiste mit dem Einrichtungs-Assistenten; "Marke anlegen" setzt
  sie aktiv (die DB prueft die Pflichtangaben), "Einrichtung abbrechen" loescht nichts und fuehrt in die Liste.
  Seit Stufe 3 (09.12.) steht unter dem Kopf der Abschnitt "Unterlagen" der Einrichtung (marke_unterlagen), und
  "Neue Marke" nimmt Dateien und einen Text gleich beim Anlegen (neu, mehrteilig)."""
from __future__ import annotations

import re
import urllib.parse

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, marke_ansicht
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e, farbfeld
from spaces.marketing.claw.markenprofil import ABSCHNITT_REIHENFOLGE
from spaces.marketing.claw.schriften import REGISTER as SCHRIFTEN

# Logo-Regel (LOGO_BASE64_MAX, gueltiges Bild) seit 09.12. nur noch in api/marke.py (logo_gueltig)
_SCHRIFT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
SEITE = f"{PFAD}/marke"
VON = "Betreiber (Marketing-Reiter)"
# Dieselben Grenzen wie api/marke.py (FORMULAR_GRENZEN, FORMULAR_OPTIONAL, ABSCHNITT_FORM_MAX); ein Test
# vergleicht sie, damit das Formular nie mehr annimmt als die API.
WERTE = {"akzent": 20, "zweitfarbe": 20, "grund": 20, "text": 20, "schrift_anzeige": 40, "schrift_text": 40,
         "webseite": 300, "stimme": 40}
FARBEN = ("akzent", "zweitfarbe", "grund", "text")
ABSCHNITT_MAX = 8000
FORM_GRENZE = 256 * 1024
NAME_MAX = 80                       # wie sales-claw ui_marke.NAME_MAX
WEBSEITE_MAX = 300
_WEBSEITE = re.compile(r"https?://\S+", re.IGNORECASE)
_ZUGANG = re.compile(r"https?://[^/?#]*@", re.IGNORECASE)      # Benutzer/Passwort vor dem Rechner, wie api/marke.py
# Leer- und Steuerzeichen wie api/marke._QUELLE_ZEICHEN (Fix-Welle M4): \S liesse etwa \x00 oder \u200b durch, die
# API lehnte dann erst nach dem Absenden ab. Ein Test mit gemeinsamen Faellen haelt Seite und API gleich.
_ZEICHEN = re.compile(r"[\s\x00-\x1f\x7f-\x9f\u00a0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]")
# Einrichtung (Task 7): gezaehlt und gelistet werden nur die Arbeitsschritte 1 bis 6; Schritt 7 (Zusammenfassung und
# Bestaetigung) ist der Knopf "Marke anlegen". Eine Regel fuer die Einrichtungsseite und die Liste aller Marken.
EINRICHTUNG_SCHRITTE_BIS = 6
SCHRITT_TITEL = {nr: f"schritt_{nr}" for nr in range(1, EINRICHTUNG_SCHRITTE_BIS + 1)}
# Namen, die die API (claw/einrichtung.stand) in "offen" nennt -> TEXTE; Abschnittsnamen und Unbekanntes bleiben
OFFEN_NAMEN = {"name": "o_name", "webseite": "w_webseite", "impressum": "o_impressum",
               "abmelde_hinweis": "o_abmelde_hinweis", "vermittler": "o_vermittler",
               "vermittlerangaben": "o_vermittlerangaben", "akzent": "w_akzent", "zweitfarbe": "w_zweitfarbe",
               "grund": "w_grund", "text": "w_text", "schrift_anzeige": "w_schrift_anzeige",
               "schrift_text": "w_schrift_text", "logo": "o_logo"}
BALKEN_BREITE = 120

TEXTE = {
    "de": {
        "titel": "Marke",
        # Stufe B, Tag 3
        "hinweis": "Hier bearbeitest du das Markenprofil. Jede Änderung geht als Auftrag an den "
                   "Marken-Assistenten; du übernimmst oder verwirfst seinen Vorschlag.",
        "bearbeiten_hinweis": "Der Assistent prüft die Angaben und macht daraus einen Vorschlag. Reine "
                              "Textänderungen übernimmt er selbst, alles andere wartet hier auf dich.",
        # Von Hand aendern je Gruppe (08.12.)
        "abbrechen": "Abbrechen",
        "recht_beleg": "Die Rechtsangaben selbst (Impressum, Abmeldehinweis, Vermittlerangaben) änderst du über "
                       "den Assistenten im Chat, mit Beleg.",
        "f_gruppe": "Diesen Bereich gibt es nicht. Bitte die Seite neu laden.",
        "w_akzent": "Akzentfarbe", "w_zweitfarbe": "Flächenfarbe", "w_grund": "Grundfarbe", "w_text": "Textfarbe",
        "w_schrift_anzeige": "Schrift für Überschriften", "w_schrift_text": "Schrift für Text",
        "w_webseite": "Webseite", "w_stimme": "Stimme für Reels und Podcast",
        "keine_schrift": "keine",
        "senden": "An den Assistenten geben",
        "gesendet": "Auftrag angelegt. Der Assistent arbeitet daran; sein Vorschlag erscheint hier.",
        "unveraendert": "Nichts geändert, kein Auftrag angelegt.",
        "laeuft": "Der Assistent arbeitet gerade an einem Auftrag.",
        "uebernahme_laeuft": "Eine Übernahme läuft; das Profil ist gleich auf dem neuen Stand.",
        "vorschlag": "Vorschlag des Assistenten",
        "vorschlag_rueckgaengig": "Dieser Vorschlag macht eine frühere Änderung rückgängig.",
        "vorschlag_logo": "Der Vorschlag ändert auch das Logo.",
        "vorschlag_ohne_liste": "Der Vorschlag nennt keine Änderungsliste.",
        "feld": "Feld", "vorher": "Vorher", "nachher": "Nachher",
        "uebernehmen": "Übernehmen",
        "verwerfen": "Verwerfen",
        "uebernommen": "Vorschlag übernommen. Die Übernahme läuft.",
        "verworfen": "Vorschlag verworfen.",
        "f_zu_lang": "Ein Feld ist zu lang ({feld}, höchstens {max} Zeichen).",
        "f_vorschlag_weg": "Diesen Vorschlag gibt es nicht mehr offen. Bitte die Seite neu laden.",
        # M3: Marke anlegen
        "neue_marke": "Neue Marke",
        "neue_marke_hinweis": "Der Einrichtungs-Assistent führt danach Schritt für Schritt durch Name, "
                              "Rechtsangaben, Farben, Logo und Stimme. Aktiv wird die Marke erst, wenn du sie anlegst.",
        "n_name": "Firmenname",
        "n_webseite": "Webseite (optional)",
        "n_starten": "Einrichtung starten",
        "in_einrichtung_1": "1 Marke ist in Einrichtung",
        "in_einrichtung_n": "{n} Marken sind in Einrichtung",
        # Reiter (09.12.)
        "r_diese": "Diese Marke", "r_alle": "Alle Marken", "r_beschriftung": "Ansicht der Marken",
        "e_titel": "Neue Marke",
        "e_kopf": "{name} – in Einrichtung",
        "e_zurueck": "Zurück zu allen Marken",
        "e_fortschritt": "{n} von {gesamt} fertig",
        "e_fehlt": "es fehlt: {was}",
        # Schritte der Einrichtung (Task 7): Titel wie claw/einrichtung.SCHRITTE, offene Punkte in Worten
        "schritt_1": "Name und Webseite", "schritt_2": "Pflichtangaben für Newsletter", "schritt_3": "Wer und was",
        "schritt_4": "Aussehen", "schritt_5": "Stimme", "schritt_6": "Belege",
        "o_name": "Name", "o_impressum": "Impressum", "o_abmelde_hinweis": "Abmeldehinweis",
        "o_vermittler": "Frage: Vermittler ja oder nein", "o_vermittlerangaben": "Vermittlerangaben", "o_logo": "Logo",
        "e_hinweis": "Der Assistent rechts fragt nach, was noch fehlt. Was er einträgt, steht unten im Profil.",
        "e_arbeitet": "Der Assistent arbeitet gerade – anlegen geht, sobald er fertig ist.",
        "e_noch_nicht": "Anlegen geht, sobald Name und Rechtsangaben vollständig sind.",
        "e_anlegen": "Marke anlegen",
        "e_abbrechen": "Einrichtung abbrechen",
        "angelegt": "Die Marke ist angelegt und jetzt die gewählte Firma.",
        "f_name": "Bitte einen Firmennamen angeben (höchstens {max} Zeichen).",
        "f_webseite": "Bitte eine Webseite mit https:// angeben oder das Feld leer lassen.",
        "f_einrichtung": "Diese Einrichtung läuft nicht mehr. Bitte die Seite neu laden.",
        # Neue Marke mit Unterlagen (Stufe 3, 09.12.)
        "n_unterlagen": "Unterlagen (freiwillig)",
        "n_unterlagen_hinweis": "Gib gleich mit, was es zur Marke schon gibt: bis zu {anzahl} Dateien mit je bis zu "
                                "{groesse} und einen Text mit höchstens {zeichen} Zeichen. Möglich sind PDF, Word "
                                "(.docx), Folien (.pptx), Text und Bilder (PNG, JPG). Der Assistent liest zu Beginn "
                                "bis zu {je_lauf} davon. Das alles geht auch später in der Einrichtung.",
        "n_dateien": "Dateien",
        "n_titel": "Titel des Textes (freiwillig)",
        "n_text": "Text (freiwillig)",
        "n_zu_gross": "Das ist zu viel auf einmal. Erlaubt sind höchstens {anzahl} Dateien mit je bis zu {groesse} "
                      "und ein Text. Angelegt wurde nichts.",
        "n_kaputt": "Das Formular kam nicht vollständig an. Angelegt wurde nichts. Bitte versuche es noch einmal.",
        "n_zu_viele": "Höchstens {anzahl} Dateien auf einmal. Angelegt wurde nichts.",
        "n_text_lang": "Der Text ist zu lang. Erlaubt sind höchstens {max} Zeichen. Angelegt wurde nichts.",
        # Welle 1b: Einrichtung der Marke aus dem Einlass (ohne Zeile in Marketing)
        "einrichten_titel": "Marke einrichten",
        "einrichten_hinweis": "Der Einrichtungs-Assistent führt danach Schritt für Schritt durch Name, Rechtsangaben, "
                              "Farben, Logo und Stimme. Aktiv wird die Marke erst, wenn du sie anlegst.",
    },
    "en": {
        "titel": "Brand",
        "hinweis": "Edit the brand profile here. Every change goes to the brand assistant as a task; you "
                   "accept or discard its suggestion.",
        "bearbeiten_hinweis": "The assistant checks the details and turns them into a suggestion. It applies pure "
                              "text changes itself; everything else waits here for you.",
        "abbrechen": "Cancel",
        "recht_beleg": "You change the legal details themselves (imprint, unsubscribe notice, intermediary details) "
                       "through the assistant in the chat, with proof.",
        "f_gruppe": "This section does not exist. Please reload the page.",
        "w_akzent": "Accent colour", "w_zweitfarbe": "Surface colour", "w_grund": "Background colour",
        "w_text": "Text colour", "w_schrift_anzeige": "Heading font", "w_schrift_text": "Body font",
        "w_webseite": "Website", "w_stimme": "Voice for reels and podcast",
        "keine_schrift": "none",
        "senden": "Send to the assistant",
        "gesendet": "Task created. The assistant is working on it; its suggestion will appear here.",
        "unveraendert": "Nothing changed, no task created.",
        "laeuft": "The assistant is working on a task right now.",
        "uebernahme_laeuft": "A takeover is running; the profile will be up to date shortly.",
        "vorschlag": "Suggestion from the assistant",
        "vorschlag_rueckgaengig": "This suggestion undoes an earlier change.",
        "vorschlag_logo": "The suggestion also changes the logo.",
        "vorschlag_ohne_liste": "The suggestion has no list of changes.",
        "feld": "Field", "vorher": "Before", "nachher": "After",
        "uebernehmen": "Accept",
        "verwerfen": "Discard",
        "uebernommen": "Suggestion accepted. The takeover is running.",
        "verworfen": "Suggestion discarded.",
        "f_zu_lang": "A field is too long ({feld}, at most {max} characters).",
        "f_vorschlag_weg": "This suggestion is no longer open. Please reload the page.",
        "neue_marke": "New brand",
        "neue_marke_hinweis": "The setup assistant then walks you through name, legal details, colours, logo and "
                              "voice step by step. The brand only becomes active when you create it.",
        "n_name": "Company name",
        "n_webseite": "Website (optional)",
        "n_starten": "Start setup",
        "in_einrichtung_1": "1 brand is in setup",
        "in_einrichtung_n": "{n} brands are in setup",
        "r_diese": "This brand", "r_alle": "All brands", "r_beschriftung": "Brand view",
        "e_titel": "New brand",
        "e_kopf": "{name} – in setup",
        "e_zurueck": "Back to all brands",
        "e_fortschritt": "{n} of {gesamt} done",
        "e_fehlt": "missing: {was}",
        "schritt_1": "Name and website", "schritt_2": "Legal details for newsletters", "schritt_3": "Who and what",
        "schritt_4": "Look", "schritt_5": "Voice", "schritt_6": "Evidence",
        "o_name": "Name", "o_impressum": "Imprint", "o_abmelde_hinweis": "Unsubscribe notice",
        "o_vermittler": "Question: intermediary yes or no", "o_vermittlerangaben": "Intermediary details",
        "o_logo": "Logo",
        "e_hinweis": "The assistant on the right asks for what is still missing. What it fills in shows up in "
                     "the profile below.",
        "e_arbeitet": "The assistant is working right now – you can create the brand once it is done.",
        "e_noch_nicht": "You can create the brand once the name and legal details are complete.",
        "e_anlegen": "Create brand",
        "e_abbrechen": "Cancel setup",
        "angelegt": "The brand has been created and is now the selected company.",
        "f_name": "Please enter a company name (at most {max} characters).",
        "f_webseite": "Please enter a website starting with https:// or leave the field empty.",
        "f_einrichtung": "This setup is no longer running. Please reload the page.",
        "n_unterlagen": "Documents (optional)",
        "n_unterlagen_hinweis": "Add what already exists about the brand right away: up to {anzahl} files of up to "
                                "{groesse} each and one text of at most {zeichen} characters. PDF, Word (.docx), "
                                "slides (.pptx), text and images (PNG, JPG) are possible. The assistant reads up to "
                                "{je_lauf} of them at the start. You can also do all of this later in the setup.",
        "n_dateien": "Files",
        "n_titel": "Title of the text (optional)",
        "n_text": "Text (optional)",
        "n_zu_gross": "That is too much at once. At most {anzahl} files of up to {groesse} each and one text are "
                      "allowed. Nothing was created.",
        "n_kaputt": "The form did not arrive completely. Nothing was created. Please try again.",
        "n_zu_viele": "At most {anzahl} files at once. Nothing was created.",
        "n_text_lang": "The text is too long. At most {max} characters are allowed. Nothing was created.",
        "einrichten_titel": "Set up brand",
        "einrichten_hinweis": "The setup assistant then walks you through name, legal details, colours, logo and "
                              "voice step by step. The brand only becomes active when you create it.",
    },
}


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def profil_quelle(d: dict) -> tuple[dict, dict]:
    """(werte, abschnitte): das echte Profil der Marke.md, sonst der zuletzt uebernommene Vorschlag."""
    p = d.get("profil") if isinstance(d.get("profil"), dict) else _dict(d.get("aktuell"))
    return _dict(p.get("werte")), _dict(p.get("abschnitte"))


def profil_html(k: Kontext, d: dict, von_hand: bool = False) -> str:
    """Seit 08.12.: Markenblatt oben, darunter die vier Gruppen (marke_ansicht). Mit von_hand (nur ausserhalb einer
    Einrichtung) hat jede Gruppe "Von Hand ändern", und ?aendern=<gruppe> zeigt dort ihr Formular."""
    aendern = k.request.query_params.get("aendern") if von_hand else None
    formular = (lambda gruppe: gruppe_formular_html(k, d, gruppe)) if von_hand else None
    return marke_ansicht.markenblatt_html(k, d) + marke_ansicht.gruppen_html(k, d, aendern, formular)


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def _csrf() -> str:
    return f'<input type="hidden" name="csrf" value="{e(huelle.csrf_marke())}">'


def formular_werte(d: dict) -> tuple[dict, dict]:
    """Vorbefuellung: (werte, abschnitte) aus dem Profil, Farben und Schriften sonst aus dem Spiegel."""
    werte, ab = profil_quelle(d)
    g = _dict(_dict(d.get("spiegel")).get("gestalt"))
    schrift = _dict(g.get("schriften"))
    ersatz = {"akzent": g.get("akzent"), "zweitfarbe": g.get("flaeche"),
              "schrift_anzeige": schrift.get("anzeige"), "schrift_text": schrift.get("text")}
    aus = {}
    for name in WERTE:
        wert = werte.get(name) if isinstance(werte.get(name), str) else ersatz.get(name)
        aus[name] = wert.strip() if isinstance(wert, str) else ""
    return aus, {n: (ab[n].strip() if isinstance(ab.get(n), str) else "") for n in ABSCHNITT_REIHENFOLGE}


def _schrift_wahl(k: Kontext, name: str, aktuell: str) -> str:
    namen = sorted(SCHRIFTEN)
    if aktuell and aktuell not in namen and _SCHRIFT.fullmatch(aktuell):
        namen.insert(0, aktuell)
    optionen = [("", k.t(TEXTE, "keine_schrift"))] + [(n, SCHRIFTEN.get(n, {}).get("familie", n)) for n in namen]
    return (f'<select name="{name}">' + "".join(
        f'<option value="{e(w)}"{" selected" if w == aktuell else ""}>{e(str(t))}</option>' for w, t in optionen)
        + "</select>")


def _gruppe(name: object) -> tuple[str, tuple[str, ...], tuple[str, ...]] | None:
    return next((g for g in marke_ansicht.GRUPPEN if g[0] == name), None)


def gruppe_formular_html(k: Kontext, d: dict, gruppe: str) -> str:
    """"Von Hand ändern" einer Gruppe (08.12., statt des langen Formulars): nur ihre Felder, vorbefuellt wie
    formular_werte; das Logo hat kein Feld (es geht ueber den Assistenten). Abschnitte heissen ab{i} mit i = Index
    in ABSCHNITT_REIHENFOLGE. formular_lesen setzt daraus wieder das ganze Formular zusammen."""
    eintrag = _gruppe(gruppe)
    if eintrag is None:
        return ""
    _, felder, namen = eintrag
    werte, ab = formular_werte(d)
    zeile = []
    for name in felder:
        if name.startswith("schrift_"):
            eingabe = _schrift_wahl(k, name, werte[name])
        else:
            eingabe = f'<input type="text" name="{name}" value="{e(werte[name])}" maxlength="{WERTE[name]}">'
        vorschau = farbfeld(werte[name]) if name in FARBEN else ""
        zeile.append(f'<label><span>{vorschau} {e(k.t(TEXTE, "w_" + name))}</span> {eingabe}</label>')
    abschnitte = "".join(
        f'<label>{e(n)} <textarea name="ab{ABSCHNITT_REIHENFOLGE.index(n)}" rows="4" maxlength="{ABSCHNITT_MAX}">'
        f'{e(ab[n])}</textarea></label>' for n in namen)
    recht = f'<p class="meta">{e(k.t(TEXTE, "recht_beleg"))}</p>' if gruppe == "recht" else ""
    return (f'<form method="post" action="{SEITE}/bearbeiten" class="editor">{_csrf()}'
            f'<input type="hidden" name="gruppe" value="{e(gruppe)}">'
            f'<p class="meta">{e(k.t(TEXTE, "bearbeiten_hinweis"))}</p>{recht}'
            + (f'<div class="zeile">{"".join(zeile)}</div>' if zeile else "") + abschnitte
            + f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "senden"))}</button> '
            f'<a class="knopf leise" href="{SEITE}#gruppe-{e(gruppe)}">{e(k.t(TEXTE, "abbrechen"))}</a></p></form>')


def _aenderungen(inhalt: dict) -> list[dict]:
    roh = inhalt.get("aenderungen")
    return [a for a in roh if isinstance(a, dict) and isinstance(a.get("feld"), str)] if isinstance(roh, list) else []


def _aenderung_zeile(k: Kontext, a: dict) -> str:
    """Eine Zeile der Tabelle vorher/nachher. Werte des Formulars und Video-Vorgaben stehen mit ihrem Namen da, eine
    Video-Vorgabe auch mit lesbaren Werten; jedes andere Feld ist ein Abschnitt und bleibt, wie er heisst."""
    from spaces.marketing.api.oberflaeche import marke_vorgaben     # im Rumpf: marke_vorgaben importiert marke
    feld, vorher, nachher = a["feld"], a.get("vorher"), a.get("nachher")
    if feld in marke_vorgaben.FELDER:
        zellen = (marke_vorgaben.feld_name(k, feld), marke_vorgaben.wert_name(k, feld, vorher),
                  marke_vorgaben.wert_name(k, feld, nachher))
    else:
        zellen = (k.t(TEXTE, "w_" + feld) if feld in WERTE else feld, str(vorher or ""), str(nachher or ""))
    return "<tr>" + "".join(f"<td>{e(z)}</td>" for z in zellen) + "</tr>"


def vorschlag_html(k: Kontext, d: dict, einrichtung: str | None = None) -> str:
    v = _dict(d.get("vorschlag"))
    vid = str(v.get("id") or "")
    if not vid:
        return ""
    inhalt = _dict(v.get("vorschlag"))
    liste = _aenderungen(inhalt)
    teile = [f'<h2>{e(k.t(TEXTE, "vorschlag"))}</h2>']
    if v.get("ist_rueckgaengig"):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "vorschlag_rueckgaengig"))}</p>')
    if any(inhalt.get(s) is not None for s in ("logo", "logo_bearbeiten")):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "vorschlag_logo"))}</p>')
    if liste:
        zeilen = "".join(_aenderung_zeile(k, a) for a in liste)
        teile.append(f'<table class="aenderungen"><thead><tr><th>{e(k.t(TEXTE, "feld"))}</th>'
                     f'<th>{e(k.t(TEXTE, "vorher"))}</th><th>{e(k.t(TEXTE, "nachher"))}</th></tr></thead>'
                     f'<tbody>{zeilen}</tbody></table>')
    else:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "vorschlag_ohne_liste"))}</p>')
    kopf = f'{_csrf()}<input type="hidden" name="id" value="{e(vid)}">{_einrichtung_feld(einrichtung)}'
    teile.append(f'<form method="post" action="{SEITE}/vorschlag" class="anlegen">{kopf}'
                 f'<button type="submit" name="wahl" value="uebernehmen">{e(k.t(TEXTE, "uebernehmen"))}</button>'
                 f'<button type="submit" name="wahl" value="verwerfen" class="leise">{e(k.t(TEXTE, "verwerfen"))}'
                 '</button></form>')
    return '<section class="karte">' + "".join(teile) + "</section>"


def _einrichtung_feld(einrichtung: str | None) -> str:
    return f'<input type="hidden" name="einrichtung" value="{e(einrichtung)}">' if einrichtung else ""


def _adresse(einrichtung: str | None, meldung: str = "") -> str:
    teile = ([f"einrichtung={urllib.parse.quote(einrichtung, safe='')}"] if einrichtung else []) \
        + ([f"{meldung}=1"] if meldung else [])
    return SEITE + ("?" + "&".join(teile) if teile else "")


csrf_feld = _csrf                   # oeffentlich fuer marken_liste (09.12.); die alten Namen bleiben
einrichtung_adresse = _adresse


async def einrichtung_finden(wert: object) -> dict | None:
    """Nur eine laufende Einrichtung (GET /mandanten?einrichtung=1) gilt; das Cookie bleibt unberuehrt."""
    wert = str(wert or "")
    if not wert:
        return None
    return next((x for x in await run_in_threadpool(daten.einrichtungen) if x["id"] == wert), None)


def neue_marke_html(k: Kontext, ziel: str = f"{SEITE}/neu", titel: str = "neue_marke",
                    hinweis: str = "neue_marke_hinweis") -> str:
    """Formular "Neue Marke"; seit 09.12. offen oben im Reiter "Alle Marken" statt aufklappbar. Seit Stufe 3
    mehrteilig: freiwillig Dateien (mehrere) und ein eingefuegter Text mit Titel, die neu() gleich bei der
    Einrichtung ablegt; die Grenzen im Hinweis kommen aus den Konstanten. Welle 1b: dasselbe Formular richtet die
    Marke aus dem Einlass ein (ziel /marke/einrichten); ein Feld fuer die Kennung gibt es nie."""
    from spaces.marketing.api import unterlagen_ablage
    from spaces.marketing.api.oberflaeche import marke_unterlagen     # im Rumpf: marke_unterlagen importiert marke
    grenzen = marke_unterlagen.neue_marke_grenzen(k.sprache)
    return (f'<section class="karte neue-marke" id="neue-marke"><h2>{e(k.t(TEXTE, titel))}</h2>'
            f'<form method="post" action="{e(ziel)}" enctype="multipart/form-data" class="anlegen">{_csrf()}'
            f'<p class="meta">{e(k.t(TEXTE, hinweis))}</p>'
            f'<label><span>{e(k.t(TEXTE, "n_name"))}</span> '
            f'<input type="text" name="name" maxlength="{NAME_MAX}" required></label>'
            f'<label><span>{e(k.t(TEXTE, "n_webseite"))}</span> '
            f'<input type="url" name="webseite" maxlength="{WEBSEITE_MAX}" placeholder="https://…"></label>'
            f'<fieldset class="neu-unterlagen"><legend>{e(k.t(TEXTE, "n_unterlagen"))}</legend>'
            f'<p class="meta">{e(k.t(TEXTE, "n_unterlagen_hinweis", **grenzen))}</p>'
            f'<label><span>{e(k.t(TEXTE, "n_dateien"))}</span> '
            f'<input type="file" name="datei" multiple accept="{e(marke_unterlagen.ANNEHMEN)}"></label>'
            f'<label><span>{e(k.t(TEXTE, "n_titel"))}</span> '
            f'<input type="text" name="titel" maxlength="{marke_unterlagen.TITEL_MAX}"></label>'
            f'<label><span>{e(k.t(TEXTE, "n_text"))}</span> '
            f'<textarea name="text" rows="5" maxlength="{unterlagen_ablage.TEXT_MAX}"></textarea></label>'
            f'</fieldset>'
            f'<p><button type="submit">{e(k.t(TEXTE, "n_starten"))}</button></p></form></section>')


def in_einrichtung_html(k: Kontext, anzahl: int) -> str:
    """Seit 09.12. nur die Zahl laufender Einrichtungen; der Verweis fuehrt in den Reiter "Alle Marken"."""
    from spaces.marketing.api.oberflaeche import marken_liste     # im Rumpf: marken_liste importiert marke
    if anzahl < 1:
        return ""
    text = k.t(TEXTE, "in_einrichtung_1") if anzahl == 1 else k.t(TEXTE, "in_einrichtung_n", n=anzahl)
    return f'<p class="meta"><a href="{e(marken_liste.adresse())}">{e(text)}</a></p>'


def einrichtung_schritte(stand: object) -> list[dict]:
    """Die Arbeitsschritte (nr 1 bis 6) aus einrichtung_stand, in ihrer Reihenfolge; Schritt 7, fremde Typen und
    Nummern ausserhalb fallen weg. Dieselbe Regel nutzt die Liste aller Marken (marken_liste)."""
    roh = _dict(stand).get("schritte")
    if not isinstance(roh, list):
        return []
    return [s for s in roh if isinstance(s, dict) and isinstance(s.get("nr"), int) and not isinstance(s["nr"], bool)
            and 1 <= s["nr"] <= EINRICHTUNG_SCHRITTE_BIS]


def einrichtung_fortschritt(stand: object) -> tuple[int, int]:
    """(fertig, gesamt) der Arbeitsschritte: "n von 6 fertig" auf der Einrichtungsseite und in der Liste."""
    schritte = einrichtung_schritte(stand)
    return sum(s.get("erledigt") is True for s in schritte), len(schritte)


def _balken(fertig: int, gesamt: int) -> str:
    """Fortschrittsbalken als SVG; die Breite steht als Attribut (CSP ohne style), Farben kommen aus dem STIL."""
    voll = round(BALKEN_BREITE * fertig / gesamt) if gesamt else 0
    voll = max(0, min(BALKEN_BREITE, voll))
    return (f'<svg width="{BALKEN_BREITE}" height="8" viewBox="0 0 {BALKEN_BREITE} 8" aria-hidden="true">'
            f'<rect class="balken-grund" x="0" y="0" width="{BALKEN_BREITE}" height="8" rx="4"/>'
            f'<rect class="balken-voll" x="0" y="0" width="{voll}" height="8" rx="4"/></svg>')


def _offen_wort(k: Kontext, name: str) -> str:
    schluessel = OFFEN_NAMEN.get(name)
    return k.t(TEXTE, schluessel) if schluessel else name


offen_wort = _offen_wort            # oeffentlich fuer marke_ansicht: Rechtsangaben mit denselben Worten wie Schritt 2


def _schritt_html(k: Kontext, s: dict) -> str:
    """Ein Schritt: erledigt "✓ Titel", offen "○ Titel – es fehlt: …" mit Namen in Worten."""
    schluessel = SCHRITT_TITEL.get(s["nr"])
    titel = k.t(TEXTE, schluessel) if schluessel else str(s.get("titel") or "")
    if s.get("erledigt") is True:
        return f'<li class="erledigt">✓ {e(titel)}</li>'
    roh = s.get("offen")
    offen = [_offen_wort(k, x) for x in roh if isinstance(x, str) and x] if isinstance(roh, list) else []
    fehlt = f' <span class="meta">– {e(k.t(TEXTE, "e_fehlt", was=", ".join(offen)))}</span>' if offen else ""
    return f'<li class="offen">○ {e(titel)}{fehlt}</li>'


def einrichtung_kopf_html(k: Kontext, d: dict, eintrag: dict) -> str:
    """Ueber dem Profil einer Einrichtung: Name, Rueckweg (seit 09.12. in den Reiter "Alle Marken"), seit Task 7
    Fortschritt "n von 6 fertig" mit Balken und je Arbeitsschritt Haken oder Kreis mit dem Fehlenden in Worten (Schritt
    7 ist der Knopf), Anlegen nur wenn die API es erlaubt und der Assistent nicht arbeitet, Abbrechen immer (wie
    sales-claw einrichtung_kopf_html)."""
    from spaces.marketing.api.oberflaeche import marken_liste     # im Rumpf: marken_liste importiert marke
    ein = eintrag["id"]
    name = str(d.get("name") or eintrag.get("name") or ein)
    stand = _dict(d.get("einrichtung_stand"))
    schritte = einrichtung_schritte(stand)
    teile = [f'<p><a href="{e(marken_liste.adresse())}">{e(k.t(TEXTE, "e_zurueck"))}</a></p>',
             f'<h2>{e(k.t(TEXTE, "e_kopf", name=name))}</h2>']
    if schritte:
        fertig, gesamt = einrichtung_fortschritt(stand)
        teile.append(f'<p class="fortschritt"><span class="balken">{_balken(fertig, gesamt)}</span> '
                     f'{e(k.t(TEXTE, "e_fortschritt", n=fertig, gesamt=gesamt))}</p>'
                     f'<ol class="einrichtung-schritte">{"".join(_schritt_html(k, s) for s in schritte)}</ol>')
    feld = _csrf() + _einrichtung_feld(ein)
    knoepfe = []
    if d.get("laeuft") or d.get("uebernahme"):
        knoepfe.append(f'<p class="meta">{e(k.t(TEXTE, "e_arbeitet"))}</p>')
    elif stand.get("abschliessbar") is True:
        knoepfe.append(f'<form method="post" action="{SEITE}/einrichtung/abschliessen" class="anlegen">{feld}'
                       f'<button type="submit">{e(k.t(TEXTE, "e_anlegen"))}</button></form>')
    else:
        knoepfe.append(f'<p class="meta">{e(k.t(TEXTE, "e_noch_nicht"))}</p>')
    knoepfe.append(f'<form method="post" action="{SEITE}/einrichtung/abbrechen" class="anlegen">{feld}'
                   f'<button type="submit" class="leise">{e(k.t(TEXTE, "e_abbrechen"))}</button></form>')
    return '<section class="karte einrichtung">' + "".join(teile) + "".join(knoepfe) + "</section>"


def _meldung(k: Kontext) -> str:
    q = k.request.query_params
    for schluessel in ("gesendet", "unveraendert", "uebernommen", "verworfen", "angelegt"):
        if q.get(schluessel) == "1":
            return f'<p class="erfolg">{e(k.t(TEXTE, schluessel))}</p>'
    return ""


async def reiter_html(k: Kontext, aktiv: str) -> tuple[str, list[dict] | None]:
    """Reiter "Diese Marke" und "Alle Marken (n)" und die gelesenen Marken; ein Lesefehler kostet nur die Zahl."""
    from spaces.marketing.api.oberflaeche import marken_liste
    try:
        marken = await marken_liste.alle(k)
    except daten.DatenFehler:
        marken = None
    eintraege = [("diese", k.t(TEXTE, "r_diese"), None),
                 (marken_liste.ANSICHT, k.t(TEXTE, "r_alle"), len(marken) if marken is not None else None)]
    nav = huelle.reiter(eintraege, aktiv, lambda s: marken_liste.adresse() if s == marken_liste.ANSICHT else SEITE,
                        k.t(TEXTE, "r_beschriftung"))
    return f'<div class="marke-reiter">{nav}</div>', marken


def einrichten_html(k: Kontext) -> tuple[str, str]:
    """Welle 1b: die Marke aus dem Einlass hat keine Zeile in Marketing (oder eine abgebrochene Einrichtung). Der
    Satz EINRICHTUNG_FEHLT und das Formular wie "Neue Marke" (Name, Webseite, Unterlagen) auf /marke/einrichten; die
    Kennung ist die Marke der Anfrage und steht in keinem Feld."""
    k.hinweis = k.t(TEXTE, "einrichten_hinweis")
    rumpf = (f'<p class="leer">{e(huelle.t(k.sprache, "einrichtung_fehlt"))}</p>'
             + neue_marke_html(k, f"{SEITE}/einrichten", "einrichten_titel", "einrichten_hinweis"))
    return k.t(TEXTE, "einrichten_titel"), rumpf


async def bauen(k: Kontext) -> tuple[str, str]:
    from spaces.marketing.api.oberflaeche import marke_unterlagen, marke_video, marke_vorgaben, marken_liste
    if k.fest and k.zustand == huelle.FEHLT:
        return einrichten_html(k)             # huelle.seiten_route laesst nur /marke?einrichtung=<Marke> bis hier
    if k.request.query_params.get("ansicht") == marken_liste.ANSICHT:
        # Reiter "Alle Marken" (09.12.): keine eigene Chat-Leiste, kein Profil gelesen
        k.hinweis = k.t(marken_liste.TEXTE, "hinweis_fest" if k.fest else "hinweis")
        liste = await marken_liste.liste_html(k)
        reiter, _ = await reiter_html(k, marken_liste.ANSICHT)
        return k.t(marken_liste.TEXTE, "titel"), reiter + liste
    k.hinweis = k.t(TEXTE, "hinweis")
    eintrag = await einrichtung_finden(k.request.query_params.get("einrichtung"))
    ein = eintrag["id"] if eintrag else None
    if ein:
        k.hinweis = k.t(TEXTE, "e_hinweis")
    d = await run_in_threadpool(daten.marke, ein or k.firma)
    name = str(d.get("name") or (eintrag or {}).get("name") or "").strip()
    titel = k.t(TEXTE, "e_titel" if ein else "titel") + (f" · {name}" if name else "")
    stand = []
    if d.get("laeuft"):
        stand.append(f'<p class="meta">{e(k.t(TEXTE, "laeuft"))}</p>')
    if d.get("uebernahme") == "laeuft":
        stand.append(f'<p class="meta">{e(k.t(TEXTE, "uebernahme_laeuft"))}</p>')
    from spaces.marketing.api.oberflaeche import assistent   # im Rumpf wie in entwuerfe
    reiter = ""
    if ein:
        # Unterlagen der Einrichtung (Stufe 3, 09.12.) gleich unter dem Kopf mit Fortschritt und Knoepfen
        haupt = (einrichtung_kopf_html(k, d, eintrag) + await marke_unterlagen.abschnitt_html(k, ein)
                 + "".join(stand) + vorschlag_html(k, d, ein) + profil_html(k, d))
    else:
        reiter, marken = await reiter_html(k, "diese")
        laufend = sum(1 for m in marken or [] if m.get("einrichtung") == "laeuft")  # Lesefehler: kein Hinweis
        # Seit 08.12. kein "Profil bearbeiten" mehr: der Weg ist der Chat rechts, still daneben "Von Hand ändern"
        # je Gruppe. Im Kopf bleibt nur "Neue Marke"; seit 09.12. fuehrt es in den Reiter "Alle Marken". Bei fester
        # Marke (Welle 1b) gibt es keine neue Marke hier: sie entsteht in der App.
        k.aktionen = [] if k.fest else [(k.t(TEXTE, "neue_marke"), marken_liste.adresse(), False)]
        haupt = (_meldung(k) + in_einrichtung_html(k, laufend)
                 + "".join(stand) + vorschlag_html(k, d) + profil_html(k, d, von_hand=True))
        haupt += await marke_unterlagen.abschnitt_html(k)        # Unterlagen (Stufe 2, 09.12.), nach den Gruppen
        haupt += marke_vorgaben.abschnitt_html(k, d)             # Video-Vorgaben (27.12.), direkt ueber "Video"
        haupt += await marke_video.abschnitt_html(k)             # Video-Setup (117, 16.12.), unter den Unterlagen
    # Gemeinsamer Chat (08.12.): setzt nur Bezug und Einrichtung; die eine Leiste haengt huelle.seite an
    assistent.leiste(k, "marke", ein)
    return titel, reiter + haupt


# --- Formulare ----------------------------------------------------------------------------------

class Abgelehnt(ValueError):
    """Eingabe passt nicht; die Nachricht ist schon der Satz fuer die Seite."""


def formular_lesen(form: dict, s: str, d: dict) -> dict:
    """Das GANZE Formular, wie /api/pult/marke/bearbeiten es erwartet. Die API fuellt fehlende Abschnitte mit
    leerem Text, ein Teilformular loeschte also alle anderen: Ausgang ist deshalb der jetzige Stand
    (formular_werte(d), alle Werte, alle 14 Abschnitte), ueberschrieben werden nur die Felder der Gruppe
    form["gruppe"]. Fremde Felder zaehlen nicht; ein Feld der Gruppe, das gar nicht mitkommt, bleibt wie es ist.
    Unbekannte Gruppe: Abgelehnt. Die Grenzen gelten fuer das ganze Ergebnis, damit nie mehr an die API geht, als
    sie annimmt."""
    eintrag = _gruppe(form.get("gruppe"))
    if eintrag is None:
        raise Abgelehnt(tx(s, "f_gruppe"))
    _, felder, namen = eintrag
    werte, ab = formular_werte(d)
    for name in felder:
        if name in form:
            werte[name] = " ".join(str(form.get(name) or "").split())
    for n in namen:
        feld = f"ab{ABSCHNITT_REIHENFOLGE.index(n)}"
        if feld in form:
            ab[n] = str(form.get(feld) or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    for name, grenze in WERTE.items():
        if len(werte[name]) > grenze:
            raise Abgelehnt(tx(s, "f_zu_lang", feld=tx(s, "w_" + name), max=grenze))
    for n in ABSCHNITT_REIHENFOLGE:
        if len(ab[n]) > ABSCHNITT_MAX:
            raise Abgelehnt(tx(s, "f_zu_lang", feld=n, max=ABSCHNITT_MAX))
    return {**werte, "abschnitte": ab}


def unveraendert(neu: dict, d: dict) -> bool:
    werte, ab = formular_werte(d)
    gleich = all((neu[n].lower() == werte[n].lower()) if n in FARBEN else neu[n] == werte[n] for n in WERTE)
    return gleich and neu["abschnitte"] == ab


async def bearbeiten(request: Request) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request, FORM_GRENZE)
    if fehler is not None:
        return fehler
    try:
        d = await run_in_threadpool(daten.marke, firma)       # einmal: Ausgang des Formulars und Vergleich
        try:
            neu = formular_lesen(form, s, d)
        except Abgelehnt as f:
            return huelle.abgelehnt(s, str(f))
        if unveraendert(neu, d):
            return RedirectResponse(f"{SEITE}?unveraendert=1", status_code=303)
        await run_in_threadpool(daten.marke_bearbeiten, firma, neu)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{SEITE}?gesendet=1", status_code=303)


async def vorschlag(request: Request) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)   # auch in der Einrichtung
    if fehler is not None:
        return fehler
    vid, wahl = str(form.get("id") or ""), str(form.get("wahl") or "")
    if wahl not in ("uebernehmen", "verwerfen"):
        return huelle.abgelehnt(s, tx(s, "f_vorschlag_weg"))
    ein = None
    try:
        if form.get("einrichtung"):
            eintrag = await einrichtung_finden(form.get("einrichtung"))
            if eintrag is None:
                return huelle.abgelehnt(s, tx(s, "f_einrichtung"))
            ein = firma = eintrag["id"]
        d = await run_in_threadpool(daten.marke, firma)
        offen = str(_dict(d.get("vorschlag")).get("id") or "")
        if not vid or vid != offen:
            return huelle.abgelehnt(s, tx(s, "f_vorschlag_weg"))
        if wahl == "uebernehmen":
            await run_in_threadpool(daten.marke_uebernehmen, firma, vid, VON)
        else:
            await run_in_threadpool(daten.marke_verwerfen, firma, vid, VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    ziel = "uebernommen" if wahl == "uebernehmen" else "verworfen"
    return RedirectResponse(_adresse(ein, ziel), status_code=303)


# --- M3: Marke anlegen --------------------------------------------------------------------------

async def neu(request: Request) -> Response:
    """+ Neue Marke: derselbe Weg wie /marke_neu in Sales. Legt nur die Einrichtung an (inaktiv) und startet
    die erste Runde des Assistenten; weiter geht es auf der Einrichtungs-Seite. Das Formular ist seit Stufe 3
    mehrteilig (_neu_mit_unterlagen); das urlencodierte (ohne Datei) bleibt gueltig. Bei fester Marke (Welle 1b)
    gibt es den Weg nicht (404): eine neue Marke entsteht in der App, die eigene richtet /marke/einrichten ein."""
    if huelle.fest(request):
        return huelle.nicht_vorhanden(huelle.sprache_von(request))
    if _mehrteilig(request):
        return await _neu_mit_unterlagen(request)
    fehler, s, form, _firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    name, webseite, fehler = _name_und_webseite(s, form)
    if fehler is not None:
        return fehler
    return await _neu_ohne_unterlagen(s, name, webseite)


def _mehrteilig(request: Request) -> bool:
    return (request.headers.get("content-type") or "").partition(";")[0].strip().lower() == "multipart/form-data"


async def einrichten(request: Request) -> Response:
    """POST /oberflaeche/marke/einrichten (Welle 1b): die Marke aus dem Einlass einrichten, die noch keine Zeile in
    Marketing hat (oder deren Einrichtung abgebrochen ist). Nur bei fester Marke, sonst 404. Die Kennung ist allein
    FirmaWahl.firma aus dem Einlass, nie ein Feld, eine Adresse oder ein Cookie; das Formular traegt keine. Formular
    und Ablauf wie "Neue Marke" (urlencodiert oder mehrteilig mit Unterlagen); danach dieselbe Einrichtungsseite.
    Laeuft die Einrichtung schon: dorthin (303); aktiv: auf die Markenseite; abgeschaltet: 409. Saetze der Datenbank
    (schon eingerichtet, abgeschaltet) erscheinen wie jede Absage der API."""
    s = huelle.sprache_von(request)
    if not huelle.fest(request):
        return huelle.zugang_fehler(request) or huelle.nicht_vorhanden(s)
    wahl = await huelle.firma_der_anfrage(request)
    if isinstance(wahl, Response):
        return wahl
    z = huelle.zustand(wahl)
    if z == huelle.AUS:
        return huelle.abgeschaltet(s)
    if z == huelle.LAEUFT:
        return RedirectResponse(_adresse(wahl.firma), status_code=303)
    if z == huelle.AKTIV:
        return RedirectResponse(SEITE, status_code=303)
    kennung = str(wahl.firma)
    if _mehrteilig(request):
        return await _neu_mit_unterlagen(request, kennung)
    fehler, s, form = await huelle._formular(request)
    if fehler is not None:
        return fehler
    name, webseite, fehler = _name_und_webseite(s, form)
    if fehler is not None:
        return fehler
    return await _neu_ohne_unterlagen(s, name, webseite, kennung)


def _name_und_webseite(s: str, form: dict) -> tuple[str, str, Response | None]:
    """Name (Leerraum zusammengefasst, 1 bis NAME_MAX Zeichen) und Webseite (leer oder http(s)://) wie bisher."""
    name = " ".join(str(form.get("name") or "").split())
    if not name or len(name) > NAME_MAX:
        return name, "", huelle.abgelehnt(s, tx(s, "f_name", max=NAME_MAX))
    webseite = str(form.get("webseite") or "").strip()
    if webseite and (len(webseite) > WEBSEITE_MAX or not _WEBSEITE.fullmatch(webseite) or _ZEICHEN.search(webseite)
                     or _ZUGANG.match(webseite)):
        return name, webseite, huelle.abgelehnt(s, tx(s, "f_webseite"))
    return name, webseite, None


def _mit_kennung(kennung: str | None) -> dict:
    """kennung= nur fuer die Einrichtung der Marke aus dem Einlass; ohne sie der Aufruf von heute."""
    return {"kennung": kennung} if kennung is not None else {}


async def _neu_ohne_unterlagen(s: str, name: str, webseite: str, kennung: str | None = None) -> Response:
    """Der Weg von heute (daten.marke_neu): weiter auf die Einrichtungsseite, ohne Kennwort. kennung: nur aus
    einrichten (die Marke aus dem Einlass)."""
    try:
        ein = await run_in_threadpool(daten.marke_neu, name, webseite, VON, **_mit_kennung(kennung))
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(_adresse(ein), status_code=303)


def neu_koerper_max() -> int:
    """Hoechste Laenge des mehrteiligen Formulars "Neue Marke" in Bytes: die Dateien wie beim Hochladen
    (marke_unterlagen.koerper_max) und ein Text mit TEXT_MAX Zeichen zu hoechstens 4 Bytes (roh als UTF-8; ein
    Zeilenende kommt als \\r\\n mit 2 Bytes)."""
    from spaces.marketing.api import unterlagen_ablage
    from spaces.marketing.api.oberflaeche import marke_unterlagen
    return marke_unterlagen.koerper_max() + 4 * unterlagen_ablage.TEXT_MAX + 4096


def _neu_abgelehnt(s: str, text: str, status: int = 422) -> Response:
    """Absage von "Neue Marke", bevor etwas angelegt ist; zurueck in den Reiter "Alle Marken"."""
    from spaces.marketing.api.oberflaeche import marken_liste
    ziel = (marken_liste.adresse(), tx(s, "e_zurueck"))
    return huelle.fehlerseite(s, status, huelle.t(s, "f_eingabe_titel"), text, ziel=ziel)


async def _neu_mit_unterlagen(request: Request, kennung: str | None = None) -> Response:
    """Neue Marke aus dem mehrteiligen Formular. Gelesen wie beim Hochladen (marke_unterlagen.mehrteilig_lesen:
    cross-site und Groesse vor dem Lesen, harte Grenze, Zerlegen im Threadpool, CSRF aus den Feldern), dann
    Firma, Name und Webseite wie bisher. Hoechstens DATEIEN_MAX Dateien und ein Text (als .txt mit denselben Regeln
    wie "Text einfuegen"), in dieser Reihenfolge. Ohne Datei und Text der Weg von heute; sonst EIN Aufruf
    daten.marke_neu_mit_unterlagen. Eine Ablehnung vorher (zu viele, zu lang, Satz der API vor dem Anlegen): nichts
    angelegt. Danach entscheidet marke_unterlagen.nach_neuer_marke (Kennwort oder Seite mit Gruenden).
    kennung (Welle 1b, nur aus einrichten): die Marke aus dem Einlass; dann gibt es keine gewaehlte Firma zu lesen."""
    from spaces.marketing.api import unterlagen_ablage
    from spaces.marketing.api.oberflaeche import marke_unterlagen as mu
    fehler, s, stuecke, felder = await mu.mehrteilig_lesen(request, neu_koerper_max())
    if isinstance(fehler, Response):
        return fehler
    if fehler == mu.ZU_GROSS:
        return _neu_abgelehnt(s, tx(s, "n_zu_gross", **mu.neue_marke_grenzen(s)), status=413)
    if fehler == mu.KAPUTT:
        return _neu_abgelehnt(s, tx(s, "n_kaputt"))
    if kennung is None:
        fehler, _firma = await mu.firma_lesen(request, s, felder)
        if fehler is not None:
            return fehler
    name, webseite, fehler = _name_und_webseite(s, felder)
    if fehler is not None:
        return fehler
    gewaehlt = mu.dateien(stuecke)
    if len(gewaehlt) > mu.DATEIEN_MAX:
        return _neu_abgelehnt(s, tx(s, "n_zu_viele", anzahl=mu.DATEIEN_MAX))
    unterlagen = [(str(t.dateiname), t.inhalt) for t in gewaehlt]
    text = mu.text_inhalt(felder.get("text"))
    if text.strip():
        if len(text) > unterlagen_ablage.TEXT_MAX:
            return _neu_abgelehnt(s, tx(s, "n_text_lang", max=mu.neue_marke_grenzen(s)["zeichen"]))
        unterlagen.append((mu.text_titel(s, felder.get("titel")), text.encode("utf-8")))
    if not unterlagen:
        return await _neu_ohne_unterlagen(s, name, webseite, kennung)
    try:
        antwort = await run_in_threadpool(daten.marke_neu_mit_unterlagen, name, webseite, unterlagen, VON,
                                          **_mit_kennung(kennung))
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":       # vor dem Anlegen (Name, Webseite, zu lang): nichts angelegt
            return _neu_abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=mu.grund(s, f.grund)))
        return huelle.daten_fehlerseite(s, f)
    return mu.nach_neuer_marke(s, antwort, len(unterlagen), webseite=bool(webseite))


def _einrichtung_aktion(aktion: str):
    async def endpunkt(request: Request) -> Response:
        fehler, s, form, _firma = await huelle.formular_mit_firma(request, einrichtungsweg=True)
        if fehler is not None:
            return fehler
        try:
            eintrag = await einrichtung_finden(form.get("einrichtung"))
            if eintrag is None:
                return huelle.abgelehnt(s, tx(s, "f_einrichtung"))
            if aktion == "abschliessen":
                await run_in_threadpool(daten.einrichtung_abschliessen, eintrag["id"], VON)
            else:
                await run_in_threadpool(daten.einrichtung_abbrechen, eintrag["id"], VON)
        except daten.DatenFehler as f:
            return huelle.daten_fehlerseite(s, f)
        if aktion == "abbrechen":                 # seit 09.12. in den Reiter "Alle Marken"
            from spaces.marketing.api.oberflaeche import marken_liste
            return RedirectResponse(marken_liste.adresse(abgebrochen=1), status_code=303)
        # Jetzt aktiv: sie wird die gewaehlte Firma (wie in Sales). Bei fester Marke gibt es kein Cookie (Welle 1b)
        antwort = RedirectResponse(_adresse(None, "angelegt"), status_code=303)
        if not huelle.fest(request):
            antwort.set_cookie(huelle.COOKIE_FIRMA, eintrag["id"], max_age=huelle.COOKIE_JAHR, httponly=True,
                               samesite="lax", path=PFAD)
        return antwort
    endpunkt.__name__ = f"oberflaeche_marke_einrichtung_{aktion}"
    return endpunkt


einrichtung_abschliessen = _einrichtung_aktion("abschliessen")
einrichtung_abbrechen = _einrichtung_aktion("abbrechen")

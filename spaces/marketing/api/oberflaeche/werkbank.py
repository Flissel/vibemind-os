"""Werkbank im Marketing-Reiter (Stufe B, Punkt 3): lange Videos Szene fuer Szene abnehmen.
Vorbild: sales-claw ui_werkbank (Liste, Uebersicht, Szenenseite, fertiges Video).

- /oberflaeche/werkbank: die langen Videos der gewaehlten Firma als Karten mit Vorschau (seit 08.12.: stummes Video
  oder Platzhalter mit Grund), Stand, Fortschritt und "warten auf dich".
- /oberflaeche/werkbank/{aid}: seit 08.12. eine Pruefseite je Video (werkbank_pruefen.py: Player, alle Szenen,
  ein Formular); die alte Szenenseite /{aid}/szene/{nr} leitet auf /{aid}#szene-{nr} um. Hier bleiben die
  Liste, die POST-Wege und die Helfer, die die Pruefseite mitbenutzt.

Lesen geht immer. Wer abnimmt, loest Arbeit aus (Text -> Clip, Nochmal, Zusammenfuegen): darum stehen
Urteil, Nochmal versuchen, Wieder oeffnen, Nochmal schreiben und Neu zusammenfuegen hinter demselben
Kosten-Schalter wie das Bestellen (bestellen.an, MARKETING_BESTELLEN, Vorgabe aus). Nur "Wunsch speichern"
loest nichts aus und geht immer. Geprueft wird in der Marketing-API (werkbank.py, eine Wahrheit); die Seite
schickt nur, was sie selbst anzeigen konnte. Clips und Video spielen ueber signierte Adressen (medien.py).
Der Handy-Sprung (/v/{kennung}) bleibt vorerst in Sales. Uebergaben aus Rowboat (Plan 04.12.): die Liste zeigt die
offenen der gewaehlten Firma NUR LESEND ("Warten in Sales auf dein Ja") mit einem Verweis auf die Sales-Freigaben;
Ja und Nein gibt es nur dort (Entscheide F1, F5). Kein Formular, kein POST. Versendet wird nichts."""
from __future__ import annotations

import os
import re
import unicodedata

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, medien
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

SEITE = f"{PFAD}/werkbank"
WUNSCH_MAX = 2000
NR_MAX = 999
FORM_GRENZE = 32 * 1024
_AID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_KENNUNG = re.compile(r"^wb-[a-z2-7]{10}$")
_NR = re.compile(r"^[0-9]{1,3}$")
_CLIP = re.compile(r"^wb-[0-9a-f]{8}-(?:s[0-9]{2,3}|video)-f[0-9]{1,3}\.mp4$")
STAENDE = ("geplant", "text_wartet", "text_ok", "wird_erzeugt", "clip_wartet", "fertig")
CHIP = {"text_wartet": "akzent", "clip_wartet": "akzent", "fertig": "gut"}
WARTET = ("text_wartet", "clip_wartet")
MIT_CLIP = ("clip_wartet", "fertig")
AUFTRAG = ("offen", "in_arbeit", "werkbank", "erzeugt", "wartet_freigabe", "fertig", "abgebrochen", "fehler",
           "abgelaufen")
# Uebersicht (08.12.): Auftraege mit fertigem Video (Vorschau aus datei) und solche, die nicht mehr weiterlaufen
MIT_VIDEO = ("erzeugt", "wartet_freigabe", "fertig")
ENDE = ("fehler", "abgebrochen", "abgelaufen")
BILDARTEN = ("slide", "avatar_gross", "avatar_slide", "clip")
VORLAGEN = ("titel", "stichpunkte", "zahl", "zitat", "vergleich", "agenda", "code", "ausgaenge", "bildschirm")
# Plan 04.12.: Adresse der Sales-Oberflaeche fuer den Verweis "In Sales entscheiden"; ohne sie nur ein Satz
SALES_URL_ENV = "MARKETING_SALES_URL"
_SALES_URL = re.compile(r"^https?://[A-Za-z0-9.\-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~\-/]*)?$")
MELDUNGEN = ("gespeichert", "passt", "nochmal", "versucht", "geoeffnet", "neu", "neu_bauen", "entschieden")

TEXTE = {
    "de": {
        "titel": "Lange Videos",
        "hinweis": "Lange Videos Szene für Szene abnehmen. Versendet wird hier nichts.",
        "leer": "Noch kein langes Video für diese Firma. Bestellt wird es vorerst über den Salesman.",
        "ohne_titel": "Video ohne Titel",
        "warten": "{n} warten auf dich", "warten_eins": "1 wartet auf dich",
        "kein_bild": "Noch kein Bild", "pl_gliederung": "Gliederung wartet auf dein Ja",
        "pl_texte": "{n} Texte warten auf dein Ja", "pl_text": "1 Text wartet auf dein Ja",
        "pl_clips": "Clips entstehen", "pl_vorbereitet": "Wird vorbereitet", "clips_da": "{m} von {n} Clips da",
        "a_offen": "bestellt", "a_in_arbeit": "wird vorbereitet", "a_werkbank": "in der Werkbank",
        "a_erzeugt": "Video ist fertig", "a_wartet_freigabe": "wartet auf Freigabe", "a_fertig": "fertig",
        "a_abgebrochen": "abgebrochen", "a_fehler": "fehlgeschlagen", "a_abgelaufen": "abgelaufen",
        "s_geplant": "wird geplant", "s_text_wartet": "Text wartet auf dich", "s_text_ok": "Text ist ok",
        "s_wird_erzeugt": "Clip entsteht", "s_clip_wartet": "Clip wartet auf dich", "s_fertig": "fertig",
        "fehler_chip": "Fehler beim Erzeugen", "braucht_wunsch": "braucht deinen Wunsch",
        "zaehlung": "{n} Szenen, {fertig} fertig, {warten} warten auf dich.",
        "alle": "Alle langen Videos", "alle_szenen": "Alle Szenen",
        "szenen": "Szenen", "szene": "Szene {nr}", "quellen": "Quellen", "fehlt": "Dazu fehlt mir noch etwas:",
        "noch_kein_werk": "Für dieses Video gibt es noch keine Gliederung.",
        "gliederung_frage": "Passt die Gliederung?", "text_frage": "Ist der Text so gut?",
        "ue_titel": "Warten in Sales auf dein Ja",
        "ue_hinweis": "Aus Rowboat übergebene Konzepte. Entschieden wird nur in Sales, hier kannst du sie lesen.",
        "ue_umfang": "{minuten} Minuten · {stufen} Stufen · {szenen} Szenen",
        "ue_alter": "seit {zeit}", "ue_min": "{n} Min.", "ue_std": "{n} Std.",
        "ue_link": "In Sales entscheiden", "ue_ohne_link": "Entscheiden kannst du in Sales unter Freigaben.",
        "ue_schon": "schon einmal übergeben", "ue_fehler": "Konzept unvollständig",
        "ue_ohne_firma": "{n} Übergaben ohne Firma sind nur in Sales zu sehen.",
        "ue_nicht_eingerichtet": "Übergaben aus Sales sind noch nicht eingerichtet.",
        "ue_nicht_lesbar": "Übergaben aus Sales sind gerade nicht lesbar.",
        "clip_frage": "Passt der Clip?",
        "wunsch": "Dein Wunsch (freiwillig, bis {n} Zeichen)", "anders": "Was soll anders werden?",
        "passt": "Passt", "nochmal": "Nochmal", "speichern": "Wunsch speichern",
        "nochmal_versuchen": "Nochmal versuchen", "oeffnen": "Szene wieder öffnen",
        "neu_schreiben": "Nochmal schreiben", "neu_bauen": "Video neu zusammenfügen",
        "aus": "Abnehmen ist ausgeschaltet (Kosten-Schalter): jede Abnahme löst Arbeit aus. Lesen und Wünsche "
               "speichern gehen.",
        "erzeugen_fehler": "Beim Erzeugen ist etwas schiefgegangen: {text}",
        "laenge": "Länge {zeit}",
        "sprechtext": "Sprechtext", "kein_text": "Der Text ist noch nicht geschrieben.",
        "aussagen": "Aussagen und Quellen", "quelle": "Quelle: {q}",
        "bildidee": "Bildidee", "keine_bildidee": "Noch keine Bildidee.", "bild_n": "Bild {i}",
        "uebergang": "Übergang zur nächsten Szene: {art}", "ue_schnitt": "Schnitt", "ue_blende": "Blende",
        "b_slide": "Slide mit Stimme aus dem Off", "b_avatar_gross": "Avatar im ganzen Bild",
        "b_avatar_slide": "Avatar vor der Slide", "b_clip": "Filmischer Clip",
        "v_titel": "Titel", "v_stichpunkte": "Stichpunkte", "v_zahl": "Zahl", "v_zitat": "Zitat",
        "v_vergleich": "Vergleich", "v_agenda": "Agenda", "v_code": "Code", "v_ausgaenge": "Drei Ausgänge",
        "v_bildschirm": "Bildschirm",
        "belege": "Belege", "keine_belege": "Keine Belege angegeben.", "wuensche": "Bisherige Wünsche",
        "video": "Das fertige Video", "video_veraltet": "Seit dem Zusammenfügen hat sich eine Szene geändert.",
        "video_titel": "Titel", "beschreibung": "Beschreibung", "zeitmarken": "Zeitmarken für YouTube",
        "m_gespeichert": "Dein Wunsch ist gespeichert.", "m_passt": "Danke, das ist abgenommen.",
        "m_nochmal": "Verstanden, das wird noch einmal gemacht.", "m_versucht": "Die Szene wird noch einmal versucht.",
        "m_geoeffnet": "Die Szene ist wieder offen.", "m_neu": "Danke – das wird mit deinem Wunsch neu geschrieben.",
        "m_neu_bauen": "Das Video wird neu zusammengefügt.", "m_entschieden": "Schon entschieden – Seite neu geladen.",
        "f_wunsch_lang": "Der Wunsch darf höchstens {n} Zeichen haben.",
        "f_wunsch_leer": "Schreib bitte auf, was anders werden soll.",
        "f_unbekannt": "Das gibt es bei dieser Firma nicht.",
        "f_schon": "Schon entschieden oder gerade nicht möglich. Dein Wunsch ist nicht gespeichert; hier steht er "
                   "zum Kopieren.",
        "zurueck_seite": "Seite neu laden",
    },
    "en": {
        "titel": "Long videos",
        "hinweis": "Review long videos scene by scene. Nothing is sent from here.",
        "leer": "No long video for this company yet. For now they are ordered through the Salesman.",
        "ohne_titel": "Untitled video",
        "warten": "{n} waiting for you", "warten_eins": "1 waiting for you",
        "kein_bild": "No picture yet", "pl_gliederung": "Outline waiting for your yes",
        "pl_texte": "{n} texts waiting for your yes", "pl_text": "1 text waiting for your yes",
        "pl_clips": "Clips are being made", "pl_vorbereitet": "Being prepared", "clips_da": "{m} of {n} clips ready",
        "a_offen": "ordered", "a_in_arbeit": "being prepared", "a_werkbank": "in the workbench",
        "a_erzeugt": "video is ready", "a_wartet_freigabe": "awaiting approval", "a_fertig": "done",
        "a_abgebrochen": "cancelled", "a_fehler": "failed", "a_abgelaufen": "expired",
        "s_geplant": "being planned", "s_text_wartet": "text waiting for you", "s_text_ok": "text is ok",
        "s_wird_erzeugt": "clip being made", "s_clip_wartet": "clip waiting for you", "s_fertig": "done",
        "fehler_chip": "error while making", "braucht_wunsch": "needs your wish",
        "zaehlung": "{n} scenes, {fertig} done, {warten} waiting for you.",
        "alle": "All long videos", "alle_szenen": "All scenes",
        "szenen": "Scenes", "szene": "Scene {nr}", "quellen": "Sources", "fehlt": "I'm still missing something:",
        "noch_kein_werk": "This video has no outline yet.",
        "gliederung_frage": "Is the outline right?", "text_frage": "Is the text good?",
        "ue_titel": "Waiting for your yes in Sales",
        "ue_hinweis": "Concepts handed over from Rowboat. They are decided only in Sales; here you can read them.",
        "ue_umfang": "{minuten} minutes · {stufen} stages · {szenen} scenes",
        "ue_alter": "for {zeit}", "ue_min": "{n} min", "ue_std": "{n} h",
        "ue_link": "Decide in Sales", "ue_ohne_link": "You can decide in Sales under Approvals.",
        "ue_schon": "already handed over once", "ue_fehler": "concept incomplete",
        "ue_ohne_firma": "{n} handovers without a company are only visible in Sales.",
        "ue_nicht_eingerichtet": "Handovers from Sales are not set up yet.",
        "ue_nicht_lesbar": "Handovers from Sales cannot be read right now.",
        "clip_frage": "Is the clip right?",
        "wunsch": "Your wish (optional, up to {n} characters)", "anders": "What should change?",
        "passt": "Looks good", "nochmal": "Again", "speichern": "Save wish",
        "nochmal_versuchen": "Try again", "oeffnen": "Reopen scene",
        "neu_schreiben": "Write again", "neu_bauen": "Put the video together again",
        "aus": "Reviewing is switched off (cost switch): every review triggers work. Reading and saving wishes "
               "still work.",
        "erzeugen_fehler": "Something went wrong while making it: {text}",
        "laenge": "Length {zeit}",
        "sprechtext": "Voice-over", "kein_text": "The text hasn't been written yet.",
        "aussagen": "Claims and sources", "quelle": "Source: {q}",
        "bildidee": "Visual idea", "keine_bildidee": "No visual idea yet.", "bild_n": "Image {i}",
        "uebergang": "Transition to the next scene: {art}", "ue_schnitt": "cut", "ue_blende": "fade",
        "b_slide": "Slide with voice-over", "b_avatar_gross": "Avatar full frame",
        "b_avatar_slide": "Avatar in front of the slide", "b_clip": "Cinematic clip",
        "v_titel": "Title", "v_stichpunkte": "Bullet points", "v_zahl": "Number", "v_zitat": "Quote",
        "v_vergleich": "Comparison", "v_agenda": "Agenda", "v_code": "Code", "v_ausgaenge": "Three exits",
        "v_bildschirm": "Screen",
        "belege": "Evidence", "keine_belege": "No evidence given.", "wuensche": "Earlier wishes",
        "video": "The finished video", "video_veraltet": "A scene has changed since the video was put together.",
        "video_titel": "Title", "beschreibung": "Description", "zeitmarken": "Timestamps for YouTube",
        "m_gespeichert": "Your wish is saved.", "m_passt": "Thanks, that's approved.",
        "m_nochmal": "Understood, it will be done again.", "m_versucht": "The scene will be tried again.",
        "m_geoeffnet": "The scene is open again.", "m_neu": "Thanks – it will be rewritten with your wish.",
        "m_neu_bauen": "The video is being put together again.", "m_entschieden": "Already decided – page reloaded.",
        "f_wunsch_lang": "The wish may have at most {n} characters.",
        "f_wunsch_leer": "Please write down what should change.",
        "f_unbekannt": "That doesn't exist for this company.",
        "f_schon": "Already decided or not possible right now. Your wish wasn't saved; here it is to copy.",
        "zurueck_seite": "Reload page",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def _liste(wert) -> list:
    return wert if isinstance(wert, list) else []


def _kurz(wert, grenze: int = 300) -> str:
    return " ".join(str(wert).split())[:grenze] if isinstance(wert, str) and wert.strip() else ""


def _ganz(wert) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else None


def _csrf() -> str:
    return f'<input type="hidden" name="csrf" value="{e(huelle.csrf_marke())}">'


def seite_url(aid: str, nr: int | None = None, meldung: str | None = None) -> str:
    """Pruefseite eines Videos, mit Szene als Sprungziel (#szene-{nr}) hinter der Meldung."""
    return f"{SEITE}/{aid}" + (f"?m={meldung}" if meldung else "") + (f"#szene-{nr}" if nr is not None else "")


def _mit_meldung(ziel: str, meldung: str) -> str:
    """Meldung an eine Adresse haengen; ein Sprungziel (#...) bleibt am Ende. Ist es eine Szene, steht ihre Nummer
    als s dabei: die Pruefseite zeigt die Meldung dann in dieser Szene statt oben ausser Sicht."""
    pfad, raute, anker = ziel.partition("#")
    szene = f"&s={anker[len('szene-'):]}" if anker.startswith("szene-") else ""
    return pfad + ("&" if "?" in pfad else "?") + f"m={meldung}{szene}" + raute + anker


def _meldung(k: Kontext) -> str:
    m = k.request.query_params.get("m", "")
    return f'<p class="erfolg">{e(k.t(TEXTE, "m_" + m))}</p>' if m in MELDUNGEN else ""


def _quelle_text(q) -> str:
    if isinstance(q, str):
        return _kurz(q)
    if isinstance(q, dict):
        teile = [_kurz(q.get(f)) for f in ("titel", "name", "datei", "url", "stelle")]
        return " · ".join(dict.fromkeys(t for t in teile if t))
    return ""


def _minuten(sekunden) -> str:
    if isinstance(sekunden, bool) or not isinstance(sekunden, (int, float)) or sekunden <= 0:
        return ""
    s = int(round(float(sekunden)))
    return f"{s // 60}:{s % 60:02d}"


def _stand_chip(k: Kontext, stand: str, fehler: bool = False) -> str:
    chip = (f'<span class="chip {CHIP.get(stand, "")}">{e(k.t(TEXTE, "s_" + stand))}</span>'
            if stand in STAENDE else "")
    return chip + (f' <span class="chip schlecht">{e(k.t(TEXTE, "fehler_chip"))}</span>' if fehler else "")


# --- Uebergaben aus Sales (nur lesen) -------------------------------------------------------------

def _sichtbar(text: str) -> str:
    """Unsichtbare und Steuerzeichen (Breite null, Richtungswechsel) als [U+XXXX] zeigen, wie Sales es tut."""
    return "".join(f"[U+{ord(z):04X}]" if unicodedata.category(z) in ("Cc", "Cf") else z for z in text)


def _sales_url() -> str | None:
    roh = os.environ.get(SALES_URL_ENV, "").strip().rstrip("/")
    return roh if _SALES_URL.fullmatch(roh) else None


def _alter(k: Kontext, sekunden) -> str:
    s = _ganz(sekunden)
    if s is None or s < 0:
        return ""
    zeit = k.t(TEXTE, "ue_min", n=max(1, s // 60)) if s < 3600 else k.t(TEXTE, "ue_std", n=s // 3600)
    return k.t(TEXTE, "ue_alter", zeit=zeit)


def _uebergabe_karte(k: Kontext, z: dict, basis: str | None) -> str:
    kennung = str(z.get("id") or "")
    vorgang = kennung[:8] if _AID.fullmatch(kennung) else None
    titel = _sichtbar(_kurz(z.get("thema"))) or k.t(TEXTE, "ohne_titel")
    umfang = k.t(TEXTE, "ue_umfang", minuten=_sichtbar(_kurz(z.get("minuten"), 10)) or "?",
                 stufen=_ganz(z.get("stufen")) or 0, szenen=_ganz(z.get("szenen")) or 0)
    chips = "".join(f' <span class="chip {art}">{e(k.t(TEXTE, schluessel))}</span>' for schluessel, art, an in (
        ("ue_schon", "warn", z.get("schon_uebergeben") is True), ("ue_fehler", "schlecht", bool(z.get("fehler"))))
        if an)
    if basis:
        ziel = f"{basis}/freigaben?tab=marketing&art=uebergaben" + (f"#u-{vorgang}" if vorgang else "")
        weiter = f'<p><a href="{e(ziel)}" rel="noopener noreferrer">{e(k.t(TEXTE, "ue_link"))}</a></p>'
    else:
        weiter = f'<p class="meta">{e(k.t(TEXTE, "ue_ohne_link"))}</p>'
    return (f'<div class="karte"><p class="titel">{e(titel)}</p>'
            f'<p class="meta">{e(umfang)} · {e(_alter(k, z.get("alter_s")))}{chips}</p>{weiter}</div>')


def uebergaben_abschnitt(k: Kontext) -> str:
    """Abschnitt "Warten in Sales auf dein Ja": nur lesen, kein Formular (Entscheide F1, F5). Liest nicht selbst,
    sondern nimmt, was die Seite schon gelesen hat (huelle.uebergaben_lesen), damit Menuezahl und Abschnitt
    dieselbe Antwort zeigen."""
    d = k.uebergaben
    if not isinstance(d, dict):
        return (f'<section class="uebergaben" id="uebergaben"><h2>{e(k.t(TEXTE, "ue_titel"))}</h2>'
                f'<p class="meta">{e(k.t(TEXTE, "ue_nicht_lesbar"))}</p></section>') if k.firma else ""
    liste = [z for z in d.get("uebergaben") or [] if isinstance(z, dict)]
    ohne, fehlt = _ganz(d.get("ohne_firma")) or 0, _ganz(d.get("nicht_eingerichtet")) or 0
    if not (liste or ohne or fehlt):
        return ""
    basis = _sales_url()
    teile = [f'<section class="uebergaben" id="uebergaben"><h2>{e(k.t(TEXTE, "ue_titel"))}</h2>']
    if liste:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "ue_hinweis"))}</p><div class="karten">'
                     + "".join(_uebergabe_karte(k, z, basis) for z in liste) + "</div>")
    if ohne:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "ue_ohne_firma", n=ohne))}</p>')
    if fehlt:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "ue_nicht_eingerichtet"))}</p>')
    return "".join(teile) + "</section>"


# --- Liste ---------------------------------------------------------------------------------------

def _zaehlen(wert) -> int:
    """Eine Zahl aus dem Zaehlstand: nur ganze Zahlen ueber 0, alles andere zaehlt 0."""
    n = _ganz(wert)
    return n if n is not None and n > 0 else 0


def _zaehlstand(w: dict) -> tuple[dict, dict | None]:
    """-> (werkbank, je_stand); je_stand ist None, wenn es fehlt oder kein dict ist."""
    wb = w.get("werkbank") if isinstance(w.get("werkbank"), dict) else {}
    je = wb.get("je_stand")
    return wb, je if isinstance(je, dict) else None


def wartet_zahl(w: dict) -> int:
    """Was auf dich wartet: Texte und Clips aus je_stand plus die Gliederung. Ohne je_stand der alte Wert
    werkbank.wartet (die eingestellten Vorschlaege, die Gliederung schon darin)."""
    wb, je = _zaehlstand(w)
    if je is None:
        return _zaehlen(wb.get("wartet"))
    return (_zaehlen(je.get("text_wartet")) + _zaehlen(je.get("clip_wartet"))
            + (1 if w.get("gliederung_stand") == "text_wartet" else 0))


def _titel(k: Kontext, w: dict) -> str:
    return _kurz(w.get("thema")) or _kurz(w.get("titel")) or k.t(TEXTE, "ohne_titel")


def _fertiges_video(w: dict) -> str | None:
    """Name des fertigen Videos (gueltig wie auf der Pruefseite, Auftrag mit fertigem Video), sonst None."""
    datei = w.get("datei")
    return datei if w.get("stand") in MIT_VIDEO and isinstance(datei, str) and _CLIP.fullmatch(datei) else None


def _vorschau_grund(k: Kontext, w: dict) -> str:
    """Zweite Zeile des Platzhalters. Leer bei Auftraegen, die nicht weiterlaufen: dort sagt der Stand genug."""
    if w.get("stand") in ENDE:
        return ""
    if w.get("gliederung_stand") == "text_wartet":
        return k.t(TEXTE, "pl_gliederung")
    je = _zaehlstand(w)[1] or {}
    n = _zaehlen(je.get("text_wartet"))
    if n:
        return k.t(TEXTE, "pl_text") if n == 1 else k.t(TEXTE, "pl_texte", n=n)
    if _zaehlen(je.get("text_ok")) + _zaehlen(je.get("wird_erzeugt")):
        return k.t(TEXTE, "pl_clips")
    return k.t(TEXTE, "pl_vorbereitet")


def vorschau_html(k: Kontext, w: dict) -> str:
    """Bildflaeche einer Karte: das fertige Video, sonst der erste Clip (vorschau_clip), stumm und ohne Bedienleiste.
    Ohne src: das Skript setzt die signierte Adresse aus data-src erst, wenn die Karte ins Bild kommt. Mit Video
    setzt sie k.skript_still. Ohne Quelle oder ohne signierbare Adresse ein Platzhalter, nie ein leeres data-src."""
    clip = w.get("vorschau_clip")
    name = _fertiges_video(w) or (clip if isinstance(clip, str) and _CLIP.fullmatch(clip) else None)
    quelle = medien.adresse(str(k.firma or ""), name) if name else None
    if quelle:
        k.skript_still = True
        return (f'<div class="vorschau"><video muted playsinline preload="none" data-src="{e(quelle)}" '
                f'aria-label="{e(_titel(k, w))}"></video></div>')
    grund = _vorschau_grund(k, w)
    return (f'<div class="vorschau"><div class="platzhalter"><p class="platzhalter-titel">'
            f'{e(k.t(TEXTE, "kein_bild"))}</p>{f"<p>{e(grund)}</p>" if grund else ""}</div></div>')


def _fortschritt(k: Kontext, w: dict) -> str:
    """Mit fertigem Video seine Laenge, sonst "m von n Clips da" (m = clip_wartet + fertig), nur mit Szenen."""
    zeit = _minuten(w.get("dauer_s")) if _fertiges_video(w) else ""
    if zeit:
        return k.t(TEXTE, "laenge", zeit=zeit)
    wb, je = _zaehlstand(w)
    n = _zaehlen(wb.get("szenen"))
    if je is None or not n:
        return ""
    return k.t(TEXTE, "clips_da", m=_zaehlen(je.get("clip_wartet")) + _zaehlen(je.get("fertig")), n=n)


async def bauen(k: Kontext) -> tuple[str, str]:
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    k.hinweis = k.t(TEXTE, "hinweis")
    werke = [w for w in await run_in_threadpool(daten.werke, str(k.firma)) if _AID.fullmatch(str(w.get("id") or ""))]
    karten = []
    for w in werke:
        stand = str(w.get("stand") or "")
        n = wartet_zahl(w)
        warten = (f' <span class="chip akzent">{e(k.t(TEXTE, "warten_eins" if n == 1 else "warten", n=n))}</span>'
                  if n > 0 else "")
        meta = " · ".join(x for x in (k.t(TEXTE, "a_" + stand) if stand in AUFTRAG else "",
                                       k.datum(w.get("angelegt")), _fortschritt(k, w)) if x)
        karten.append(f'<a class="karte" href="{e(seite_url(str(w["id"])))}">{vorschau_html(k, w)}'
                      f'<p class="titel">{e(_titel(k, w))}</p><p class="meta">{e(meta)}{warten}</p></a>')
    inhalt = (f'<div class="karten">{"".join(karten)}</div>' if karten
              else f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>')
    # Skript nur, wenn eine Karte ein Video hat (vorschau_html setzt skript_still); sonst bleibt die CSP unveraendert
    skript = f'<script src="{werkbank_pruefen.SKRIPT}" defer></script>' if k.skript_still else ""
    return k.t(TEXTE, "titel"), uebergaben_abschnitt(k) + f'<div class="werkbank uebersicht">{inhalt}{skript}</div>'


# --- Helfer der Pruefseite (werkbank_pruefen.py) ------------------------------------------------

def _aid(request: Request, s: str) -> str:
    aid = str(request.path_params.get("aid", ""))
    if not _AID.fullmatch(aid):
        raise daten.DatenFehler("abgelehnt", tx(s, "f_unbekannt"))
    return aid


def _nr(request: Request, s: str) -> int:
    nr = str(request.path_params.get("nr", ""))
    if not _NR.fullmatch(nr) or not 0 < int(nr) <= NR_MAX:
        raise daten.DatenFehler("abgelehnt", tx(s, "f_unbekannt"))
    return int(nr)


def gliederung_html(k: Kontext, werk: dict) -> str:
    gl = werk.get("gliederung") if isinstance(werk.get("gliederung"), dict) else {}
    teile = []
    if _kurz(gl.get("titel")):
        teile.append(f"<h2>{e(_kurz(gl.get('titel')))}</h2>")
    hook = str(gl.get("hook") or "").strip()
    if hook:
        teile.append(f'<p class="lesetext">{e(hook)}</p>')
    for stufe in _liste(gl.get("stufen")):
        if not isinstance(stufe, dict):
            continue
        zeilen = []
        for sz in _liste(stufe.get("szenen")):
            kurz = sz if isinstance(sz, str) else (sz.get("kurz") or sz.get("titel") if isinstance(sz, dict) else "")
            quellen = [q for q in (_quelle_text(x) for x in _liste(sz.get("quellen") if isinstance(sz, dict) else []))
                       if q]
            beleg = f' <span class="meta">{e(k.t(TEXTE, "quellen"))}: {e(", ".join(quellen))}</span>' if quellen else ""
            zeilen.append(f"<li>{e(str(kurz or '').strip())}{beleg}</li>")
        teile.append(f"<h3>{e(str(stufe.get('name') or stufe.get('titel') or ''))}</h3><ul>{''.join(zeilen)}</ul>")
    fehlt = gl.get("fehlt")
    fehlt = [fehlt] if isinstance(fehlt, str) else _liste(fehlt)
    saetze = [str(f).strip() for f in fehlt if isinstance(f, (str, int, float)) and str(f).strip()]
    if saetze:
        teile.append(f'<p class="hinweis"><b>{e(k.t(TEXTE, "fehlt"))}</b></p><ul>'
                     + "".join(f"<li>{e(x)}</li>" for x in saetze) + "</ul>")
    quellen = [q for q in (_quelle_text(x) for x in _liste(werk.get("quellen"))) if q]
    if quellen:
        teile.append(f'<h3>{e(k.t(TEXTE, "quellen"))}</h3><ul>' + "".join(f"<li>{e(q)}</li>" for q in quellen) + "</ul>")
    return "".join(teile)


def _video_html(k: Kontext, werk: dict, zeile: dict | None) -> str:
    """Fertiges Video ohne Player (der steht oben auf der Pruefseite): Laenge und Kopierfelder."""
    if werk.get("alle_fertig") is not True or not zeile:
        return ""
    teile = [f'<h2>{e(k.t(TEXTE, "video"))}</h2>']
    if werk.get("video_veraltet") is True:
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "video_veraltet"))}</p>')
    zeit = _minuten(zeile.get("dauer_s"))
    if zeit:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "laenge", zeit=zeit))}</p>')
    marken = "\n".join(f'{_kurz(z.get("zeit"), 12) or "0:00"} {_kurz(z.get("name"), 120)}'.strip()
                       for z in _liste(zeile.get("zeitmarken")) if isinstance(z, dict))
    for schluessel, text in (("video_titel", str(zeile.get("video_titel") or "")),
                             ("beschreibung", str(zeile.get("beschreibung") or "")), ("zeitmarken", marken)):
        if text.strip():
            zeilen = min(12, max(2, text.count("\n") + 2))
            teile.append(f'<label class="kopierfeld">{e(k.t(TEXTE, schluessel))} '
                         f'<textarea readonly rows="{zeilen}">{e(text)}</textarea></label>')
    return "".join(teile)


def _schritte_html(k: Kontext, s: dict) -> str:
    bild = s.get("bild") if isinstance(s.get("bild"), dict) else {}
    teile = []
    if s.get("bildart") in BILDARTEN:
        teile.append(f'<p>{e(k.t(TEXTE, "b_" + s["bildart"]))}</p>')
    zeilen = []
    for i, sch in enumerate(_liste(bild.get("schritte")), 1):
        if not isinstance(sch, dict):
            continue
        vorlage = str(sch.get("vorlage") or "")
        name = k.t(TEXTE, "v_" + vorlage) if vorlage in VORLAGEN else (_kurz(vorlage, 40) or k.t(TEXTE, "bild_n", i=i))
        inhalt = []
        for schluessel, w in sch.items():
            if schluessel == "vorlage":
                continue
            if isinstance(w, (str, int, float)) and not isinstance(w, bool) and str(w).strip():
                inhalt.append(_kurz(str(w)))
            elif isinstance(w, list):
                inhalt += [_kurz(str(x)) for x in w if isinstance(x, (str, int, float)) and str(x).strip()]
        zeilen.append(f'<li>{e(k.t(TEXTE, "bild_n", i=i))}: <b>{e(name)}</b>'
                      + (f" – {e(' · '.join(inhalt))}" if inhalt else "") + "</li>")
    if zeilen:
        teile.append(f'<ol>{"".join(zeilen)}</ol>')
    if s.get("uebergang") in ("schnitt", "blende"):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "uebergang", art=k.t(TEXTE, "ue_" + s["uebergang"])))}</p>')
    return "".join(teile)


def _aussagen(belege) -> list[tuple[str, str]]:
    paare = []
    for b in _liste(belege):
        if isinstance(b, dict) and _kurz(b.get("aussage")):
            paare.append((_kurz(b.get("aussage")), _quelle_text(b.get("quelle"))))
    return paare


# --- POST-Wege -----------------------------------------------------------------------------------

async def _anfang(request: Request, kostet: bool):
    """-> (fehler, s, form, firma, aid). Bei Arbeit ausloesenden Wegen zuerst der Kosten-Schalter (422)."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, FORM_GRENZE)
    if fehler is not None:
        return fehler, s, form, None, ""
    if kostet and not bestellen.an():
        return huelle.abgelehnt(s, tx(s, "aus")), s, form, None, ""
    aid = str(request.path_params.get("aid", ""))
    if not _AID.fullmatch(aid):
        return huelle.abgelehnt(s, tx(s, "f_unbekannt")), s, form, None, ""
    return None, s, form, str(firma), aid


def _wunsch(form: dict, s: str, pflicht: bool) -> str:
    wunsch = str(form.get("wunsch") or "").replace("\r\n", "\n").strip()
    if len(wunsch) > WUNSCH_MAX:
        raise ValueError(tx(s, "f_wunsch_lang", n=WUNSCH_MAX))
    if pflicht and not wunsch:
        raise ValueError(tx(s, "f_wunsch_leer"))
    return wunsch


def _nr_aus(roh, s: str) -> int | None:
    roh = str(roh or "")
    if not roh:
        return None
    if not _NR.fullmatch(roh) or not 0 < int(roh) <= NR_MAX:
        raise ValueError(tx(s, "f_unbekannt"))
    return int(roh)


def _schon(s: str, ziel: str, wunsch: str) -> Response:
    """Abgelehnt (schon entschieden, fremd oder gerade nicht moeglich): ohne Wunsch zurueck mit Hinweis,
    mit Wunsch eine Seite, auf der er zum Kopieren steht (nichts geht verloren)."""
    if not wunsch:
        return RedirectResponse(_mit_meldung(ziel, "entschieden"), status_code=303)
    titel = tx(s, "m_entschieden")
    kopf = f'<nav class="seite" aria-label="{e(huelle.t(s, "menue"))}">{huelle._marke(s)}</nav>'
    rumpf = (f'<h1>{e(titel)}</h1><p class="fehler">{e(tx(s, "f_schon"))}</p>'
             f'<textarea readonly rows="6">{e(wunsch)}</textarea>'
             f'<p><a href="{e(ziel)}">{e(tx(s, "zurueck_seite"))}</a></p>')
    return huelle._koepfe(HTMLResponse(huelle._dokument(s, titel, kopf, rumpf), status_code=409), s)


async def _senden(s: str, ziel: str, wunsch: str, erfolg: str, aufruf, *werte) -> Response:
    try:
        ok = await run_in_threadpool(aufruf, *werte)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        return _schon(s, ziel, wunsch)
    if ok is False:
        return _schon(s, ziel, wunsch)
    return RedirectResponse(_mit_meldung(ziel, erfolg), status_code=303)


async def _kennung_weg(request: Request, kostet: bool) -> Response:
    fehler, s, form, firma, aid = await _anfang(request, kostet)
    if fehler is not None:
        return fehler
    try:
        kennung = str(form.get("kennung") or "")
        if not _KENNUNG.fullmatch(kennung):
            raise ValueError(tx(s, "f_unbekannt"))
        nr = _nr_aus(form.get("nr"), s)
        ziel = seite_url(aid, nr)
        if not kostet:
            wunsch = _wunsch(form, s, True)
            return await _senden(s, ziel, wunsch, "gespeichert", daten.werk_wunsch, firma, kennung, wunsch)
        urteil = str(form.get("urteil") or "")
        if urteil not in ("passt", "nochmal"):
            raise ValueError(tx(s, "f_unbekannt"))
        wunsch = _wunsch(form, s, False)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    return await _senden(s, ziel, wunsch, urteil, daten.werk_urteil, firma, kennung, urteil, wunsch)


async def urteil(request: Request) -> Response:
    return await _kennung_weg(request, kostet=True)


async def wunsch_speichern(request: Request) -> Response:
    """Wunsch zu einem wartenden Vorschlag speichern: loest nichts aus, geht darum immer."""
    return await _kennung_weg(request, kostet=False)


async def szene_nochmal(request: Request) -> Response:
    fehler, s, _form, firma, aid = await _anfang(request, kostet=True)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(request.path_params.get("nr"), s)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    return await _senden(s, seite_url(aid, nr), "", "versucht", daten.werk_szene_nochmal, firma, aid, nr)


async def szene_oeffnen(request: Request) -> Response:
    fehler, s, form, firma, aid = await _anfang(request, kostet=True)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(request.path_params.get("nr"), s)
        wunsch = _wunsch(form, s, True)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    return await _senden(s, seite_url(aid, nr), wunsch, "geoeffnet", daten.werk_szene_oeffnen, firma, aid, nr, wunsch)


async def neu_schreiben(request: Request) -> Response:
    """Neuer Wunsch an eine aufgegebene Szene (mit nr) oder die Gliederung (ohne nr)."""
    fehler, s, form, firma, aid = await _anfang(request, kostet=True)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(form.get("nr"), s)
        wunsch = _wunsch(form, s, True)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    return await _senden(s, seite_url(aid, nr), wunsch, "neu", daten.werk_neu_schreiben, firma, aid, nr, wunsch)


async def neu_bauen(request: Request) -> Response:
    fehler, s, _form, firma, aid = await _anfang(request, kostet=True)
    if fehler is not None:
        return fehler
    return await _senden(s, seite_url(aid), "", "neu_bauen", daten.werk_neu_bauen, firma, aid)

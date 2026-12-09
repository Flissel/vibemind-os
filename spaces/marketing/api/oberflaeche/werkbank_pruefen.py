"""Lange Videos (08.12.): eine Pruefseite je Video. Oben die Leiste der vier Schritte, links der Player (das fertige
Video oder die Clips der Szenen), rechts alle Szenen mit Sprechtext und je einem Urteil im SELBEN Formular; erst
"Abgeben" schickt alles los (Abgabe: eigener Weg). Entwurf: docs/superpowers/specs/2026-12-08-lange-videos-
pruefseite-design.md.

- GET /oberflaeche/werkbank/{aid}: die Seite (lesen geht immer; Abgeben hinter dem Kosten-Schalter).
- GET /oberflaeche/werkbank/{aid}/szene/{nr}: alte Szenenadresse, leitet auf /{aid}#szene-{nr} um.
- POST /oberflaeche/werkbank/{aid}/abgabe und /wuensche: werkbank_abgabe.py (nutzt die Regeln von hier).

Die Seite ist ohne Skript benutzbar: der Player zeigt die erste Quelle mit Bedienleiste, jede Szene hat einen
Verweis auf ihren Clip. Das Skript (/oberflaeche/werkbank/pruefen.js) liest nur data-Angaben aus diesem HTML
(Modus, Start, Laenge, Quelle je Szene) und ruft selbst nichts ab: darum script-src 'self' ohne connect-src.
Kennungen der Vorschlaege stehen nicht im Formular; die Abgabe liest sie frisch aus der API."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, medien, werkbank
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.api.oberflaeche.werkbank import (MIT_CLIP, SEITE, WARTET, WUNSCH_MAX, _CLIP, _KENNUNG, _ganz,
                                                       _kurz, _liste)

SKRIPT = f"{SEITE}/pruefen.js"
SKRIPT_DATEI = Path(__file__).resolve().parent / "werkbank_pruefen.js"
_ZAHL = re.compile(r"^[0-9]{1,3}$")
TEXT_MAX = 4000
CHAT_TITEL_MAX = 80
SCHRITTE = ("gliederung", "texte", "clips", "video")
SELBST_STAENDE = ("text_wartet", "text_ok", "clip_wartet", "fertig")
ZAHLEN = ("passt", "nochmal", "selbst", "offen")

TEXTE = {
    "de": {
        "hinweis": "Video ansehen, Texte lesen und je Szene entscheiden. Abgegeben wird alles auf einmal.",
        "ablauf": "Arbeitsschritte",
        "k_gliederung": "Gliederung", "k_texte": "Texte", "k_clips": "Clips", "k_video": "Fertiges Video",
        "z_fertig": "fertig", "z_wartet": "wartet auf dich ({n})", "z_laeuft": "in Arbeit",
        "z_spaeter": "noch nicht dran",
        "satz_wartet": "Als Nächstes wartet auf dich: {schritt}.", "satz_laeuft": "Gerade in Arbeit: {schritt}.",
        "satz_fertig": "Alles fertig.",
        "ue_wartet": "{n} Übergänge warten in Sales auf deine Freigabe.",
        "player": "Video zum Prüfen", "lauf": "Szene {nr} von {n}",
        "abspielfehler": "Das Video lässt sich gerade nicht abspielen. Bitte die Seite neu laden.",
        "p_titel": "Noch nichts zu sehen",
        "p_gliederung": "Zuerst die Gliederung: Sie wartet auf dein Ja. Danach entstehen Texte und Clips.",
        "p_texte": "Clips entstehen nach deinem Ja zu den Texten.",
        "p_entstehen": "Die ersten Clips entstehen gerade. Schau bald wieder vorbei.",
        "p_vorbereitet": "Das Video wird vorbereitet.",
        "p_nicht_zeigbar": "Das Video kann gerade nicht gezeigt werden. Bitte die Seite später neu laden.",
        "szene_kurz": "Szene {nr} · {kurz}", "kein_clip": "noch kein Clip", "clip_verweis": "Clip einzeln ansehen",
        "mehr": "Aussagen, Bildidee und Belege",
        "frage_oeffnen": "Soll die Szene noch einmal gemacht werden?", "frage_neu": "Nochmal schreiben lassen?",
        "offen": "noch offen", "lassen": "So lassen",
        "oeffnen_ohne": "Ohne Wunsch entsteht nur der Clip neu, der Text bleibt.",
        "selbst": "Text selbst ändern", "selbst_feld": "Dein Wortlaut (bis {n} Zeichen)",
        "selbst_hinweis": "Dein Text gilt beim Abgeben sofort als abgenommen, und der Clip entsteht damit neu.",
        "selbst_wunsch": "Mit eigenem Text wird ein Wunsch nur vermerkt, nicht ausgeführt.",
        "selbst_chip": "selbst geändert", "selbst_satz": "Aussagen nicht neu gegen die Quellen geprüft.",
        "zaehlung": "Deine Markierungen",
        "n_passt": "passt", "n_nochmal": "nochmal", "n_selbst": "eigener Text", "n_offen": "noch offen",
        "abgeben": "Abgeben", "wuensche_speichern": "Wünsche speichern",
        "abgeben_hinweis": "Erst „Abgeben“ schickt alles los. „Wünsche speichern“ löst nichts aus.",
        "p_gliederung_wunsch": "Die Gliederung braucht deinen Wunsch. Danach entstehen Texte und Clips.",
        "p_wunsch": "Eine Szene braucht deinen Wunsch. Danach geht es weiter.",
        # Abgabe (werkbank_abgabe.py)
        "m_abgabe": "{n} abgegeben.", "m_wuensche": "{n} Wünsche gespeichert.",
        "m_wuensche_eins": "1 Wunsch gespeichert.",
        "f_gross": "Die Eingabe ist zu groß. Bitte kürzen.",
        "f_feld": "{wo}: Diese Angabe passt nicht. Bitte die Seite neu laden.",
        "f_wunsch_lang": "{wo}: Der Wunsch darf höchstens {n} Zeichen haben.",
        "f_text_lang": "{wo}: Dein Text darf höchstens {n} Zeichen haben.",
        "f_wunsch_leer": "{wo}: Schreib bitte auf, was anders werden soll.",
        "e_titel": "Nicht alles ist durchgegangen", "e_titel_abbruch": "Die Verbindung ist abgebrochen",
        "e_titel_hinweis": "Hinweis zu deinen Eingaben",
        "e_satz": "Was du geschrieben hast, steht hier zum Kopieren. Lade danach die Seite neu.",
        "e_abgelehnt": "Inzwischen anders entschieden oder gerade nicht möglich.",
        "e_geaendert": "Diese Szene hat sich inzwischen geändert. Sieh sie dir noch einmal an.",
        "e_wunsch_ohne_ort": "Dein Wunsch konnte hier nicht gespeichert werden.",
        "e_nicht_gesendet": "Nicht sicher angekommen: Die Verbindung ist abgebrochen.",
        "e_nicht_uebernommen": "Nicht übernommen: Ein eigener Text zählt erst mit „Abgeben“. Ein Wunsch an dieser "
                               "Stelle zählt nur, wenn sie neu gemacht werden soll.",
        "e_wahl": "Deine Wahl: {wahl}", "e_wunsch": "Dein Wunsch", "e_text": "Dein Text",
    },
    "en": {
        "hinweis": "Watch the video, read the texts and decide scene by scene. Everything is handed in at once.",
        "ablauf": "Steps",
        "k_gliederung": "Outline", "k_texte": "Texts", "k_clips": "Clips", "k_video": "Finished video",
        "z_fertig": "done", "z_wartet": "waiting for you ({n})", "z_laeuft": "in progress",
        "z_spaeter": "not yet",
        "satz_wartet": "Next up for you: {schritt}.", "satz_laeuft": "In progress right now: {schritt}.",
        "satz_fertig": "All done.",
        "ue_wartet": "{n} transitions are waiting in Sales for your approval.",
        "player": "Video to review", "lauf": "Scene {nr} of {n}",
        "abspielfehler": "The video can't be played right now. Please reload the page.",
        "p_titel": "Nothing to watch yet",
        "p_gliederung": "The outline comes first: it is waiting for your yes. Texts and clips follow.",
        "p_texte": "Clips are made after your yes to the texts.",
        "p_entstehen": "The first clips are being made. Check back soon.",
        "p_vorbereitet": "The video is being prepared.",
        "p_nicht_zeigbar": "The video can't be shown right now. Please reload the page later.",
        "szene_kurz": "Scene {nr} · {kurz}", "kein_clip": "no clip yet", "clip_verweis": "Watch this clip on its own",
        "mehr": "Claims, visual idea and evidence",
        "frage_oeffnen": "Should this scene be made again?", "frage_neu": "Have it written again?",
        "offen": "still open", "lassen": "Leave as is",
        "oeffnen_ohne": "Without a wish only the clip is made again; the text stays.",
        "selbst": "Change the text yourself", "selbst_feld": "Your wording (up to {n} characters)",
        "selbst_hinweis": "When handed in, your text counts as approved right away and the clip is made again from it.",
        "selbst_wunsch": "With your own text, a wish is only noted, not carried out.",
        "selbst_chip": "changed by you", "selbst_satz": "Claims not re-checked against the sources.",
        "zaehlung": "Your marks",
        "n_passt": "looks good", "n_nochmal": "again", "n_selbst": "own text", "n_offen": "still open",
        "abgeben": "Hand in", "wuensche_speichern": "Save wishes",
        "abgeben_hinweis": "Nothing is sent off until you press “Hand in”. “Save wishes” triggers nothing.",
        "p_gliederung_wunsch": "The outline needs your wish. Texts and clips follow.",
        "p_wunsch": "A scene needs your wish before things can go on.",
        "m_abgabe": "{n} handed in.", "m_wuensche": "{n} wishes saved.", "m_wuensche_eins": "1 wish saved.",
        "f_gross": "The input is too large. Please shorten it.",
        "f_feld": "{wo}: this entry doesn't fit. Please reload the page.",
        "f_wunsch_lang": "{wo}: the wish may have at most {n} characters.",
        "f_text_lang": "{wo}: your text may have at most {n} characters.",
        "f_wunsch_leer": "{wo}: please write down what should change.",
        "e_titel": "Not everything went through", "e_titel_abbruch": "The connection was interrupted",
        "e_titel_hinweis": "A note on your entries",
        "e_satz": "What you wrote is here to copy. Then reload the page.",
        "e_abgelehnt": "Decided differently in the meantime or not possible right now.",
        "e_geaendert": "This scene has changed in the meantime. Please look at it again.",
        "e_wunsch_ohne_ort": "Your wish could not be saved here.",
        "e_nicht_gesendet": "May not have arrived: the connection was interrupted.",
        "e_nicht_uebernommen": "Not taken over: your own text only counts with “Hand in”. A wish here only counts if "
                               "it is to be made again.",
        "e_wahl": "Your choice: {wahl}", "e_wunsch": "Your wish", "e_text": "Your text",
    },
}


def _wt(k: Kontext, schluessel: str, **werte) -> str:
    """Text aus dem Woerterbuch der Werkbank (Staende, Fragen, Knoepfe wie bisher)."""
    return k.t(werkbank.TEXTE, schluessel, **werte)


def _sek(wert, null_ok: bool = False) -> str:
    """Sekunden als schlichte Zahl mit Punkt (fuer data-Angaben); leer, wenn unbekannt."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or wert < 0 or (wert == 0 and not null_ok):
        return ""
    return str(round(float(wert), 3))


def _szenen(werk: dict) -> list[dict]:
    return [s for s in _liste(werk.get("szenen")) if isinstance(s, dict) and 0 < (_ganz(s.get("nr")) or 0)
            <= werkbank.NR_MAX]


def _clip_name(s: dict) -> str | None:
    datei = s.get("clip_datei")
    return datei if s.get("stand") in MIT_CLIP and isinstance(datei, str) and _CLIP.fullmatch(datei) else None


# --- Regeln (ohne HTML) ------------------------------------------------------------------------------

def zeitplan(szenen: list[dict], uebergaenge) -> dict[int, float]:
    """Startsekunde je Szenennummer im zusammengefuegten Video: alle frueheren Szenen plus jeder fertige Uebergang
    in eine Szene bis zu dieser (nach_nr <= nr). Szenen ohne Laenge zaehlen 0."""
    def laenge(wert) -> float:
        return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) and wert > 0 else 0.0
    ue = [(u["nach_nr"], laenge(u.get("dauer_s"))) for u in _liste(uebergaenge)
          if isinstance(u, dict) and _ganz(u.get("nach_nr")) is not None]
    plan, bisher = {}, 0.0
    for s in sorted((s for s in _liste(szenen) if isinstance(s, dict) and _ganz(s.get("nr")) is not None),
                    key=lambda s: s["nr"]):
        nr = s["nr"]
        plan[nr] = bisher + sum(d for n, d in ue if n <= nr)
        bisher += laenge(s.get("dauer_s"))
    return plan


def modus(werk: dict, zeile: dict | None) -> str:
    datei = zeile.get("datei") if isinstance(zeile, dict) else None
    if (werk.get("alle_fertig") is True and werk.get("video_veraltet") is not True and isinstance(datei, str)
            and _CLIP.fullmatch(datei)):
        return "video"
    return "clips" if any(_clip_name(s) for s in _szenen(werk)) else "leer"


def bedienung(szene: dict, kennung: str | None) -> str:
    """Welches Urteil die Szene annimmt: urteil (wartend, mit lebendem Vorschlag), oeffnen (fertig), neu
    (aufgegeben) oder nichts."""
    stand = szene.get("stand")
    if stand in WARTET:
        return "urteil" if isinstance(kennung, str) and _KENNUNG.fullmatch(kennung) else ""
    if stand == "fertig":
        return "oeffnen"
    return "neu" if stand == "geplant" and _kurz(szene.get("aufgegeben")) else ""


def gliederung_bedienung(werk: dict, kennung: str | None) -> str:
    """Wie bedienung, fuer die Gliederung: urteil (wartet, mit lebendem Vorschlag), neu (aufgegeben) oder nichts."""
    stand = werk.get("gliederung_stand")
    if stand == "text_wartet":
        return "urteil" if isinstance(kennung, str) and _KENNUNG.fullmatch(kennung) else ""
    return "neu" if stand == "geplant" and _kurz(werk.get("gliederung_aufgegeben")) else ""


def _aufgegeben(szene: dict) -> bool:
    return szene.get("stand") == "geplant" and bool(_kurz(szene.get("aufgegeben")))


def selbst_erlaubt(szene: dict) -> bool:
    """Eigener Text nur in den Staenden von 106 und nur, wenn die Daten schon von 106 kommen (Schluessel
    text_selbst_fassung, auch mit null): laeuft der Code vor der Migration, bleibt das Feld weg."""
    return (szene.get("stand") in SELBST_STAENDE and bool(str(szene.get("sprechtext") or "").strip())
            and "text_selbst_fassung" in szene)


# --- Marken der Seite: was die Seite zeigte, damit die Abgabe eine veraltete Seite erkennt ------------------

def _marke(*teile) -> str:
    """Kurzer Fingerabdruck (16 Hex-Zeichen) ueber die Teile; None zaehlt wie leer."""
    roh = "\x1f".join("" if t is None else str(t) for t in teile)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:16]


def szene_marke(szene: dict, kennung) -> str:
    """Stand, Fassung, Variante, Clip, lebender Vorschlag, Aufgabegrund und Fehler einer Szene: aendert sich einer
    davon, gilt ein Urteil von der alten Seite nicht mehr (auch ein neuer Clip bei gleicher Textfassung, oder derselbe
    Schritt ist inzwischen aus anderem Grund gescheitert)."""
    return _marke("szene", szene.get("stand"), _ganz(szene.get("fassung")), _ganz(szene.get("variante")),
                  szene.get("clip_datei"), kennung if isinstance(kennung, str) else "", szene.get("aufgegeben"),
                  szene.get("fehler"))


def gliederung_marke(werk: dict, kennung) -> str:
    """Wie szene_marke fuer die Gliederung: Stand, Fassung, lebender Vorschlag und der gezeigte Inhalt."""
    inhalt = json.dumps([werk.get("gliederung"), werk.get("quellen"), werk.get("gliederung_aufgegeben")],
                        sort_keys=True, ensure_ascii=False, default=str)
    return _marke("gliederung", werk.get("gliederung_stand"), _ganz(werk.get("gliederung_fassung")),
                  kennung if isinstance(kennung, str) else "", hashlib.sha256(inhalt.encode("utf-8")).hexdigest())


def video_marke(werk: dict) -> str:
    """Fuer "Video neu zusammenfuegen": Fassung, Versuch, Fehler und veraltet des fertigen Videos."""
    return _marke("video", werk.get("video_fassung"), werk.get("video_versuch"), werk.get("video_fehler"),
                  werk.get("video_veraltet"))


def text_norm(text) -> str:
    """Ein Text wie im Textfeld: Zeilenenden LF, Leerraum am Zeilenende und am Rand weg."""
    roh = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return "\n".join(z.rstrip() for z in roh.split("\n")).strip()


def text_marke(text) -> str:
    """Der Text, den die Seite im Feld zeigte (h-{nr}): nur was davon abweicht, ist ein eigener Text."""
    return _marke("text", text_norm(text))


def _selbst_geaendert(szene: dict) -> bool:
    eigen, fassung = _ganz(szene.get("text_selbst_fassung")), _ganz(szene.get("fassung"))
    return eigen is not None and eigen == fassung


def schritte(werk: dict, szenen: list[dict], m: str) -> list[tuple[str, str, int]]:
    """Leiste: (schritt, zustand, zahl) mit zustand fertig | wartet | laeuft | spaeter. Aufgegebenes wartet auf
    deinen Wunsch und zaehlt darum als wartet, nicht als in Arbeit."""
    staende = [s.get("stand") for s in szenen]
    gl = werk.get("gliederung_stand")
    if gl == "text_wartet" or (gl == "geplant" and _kurz(werk.get("gliederung_aufgegeben"))):
        gliederung = ("wartet", 1)
    else:
        gliederung = ("fertig", 0) if staende or gl == "text_ok" else ("laeuft", 0)
    n = staende.count("text_wartet") + sum(1 for s in szenen if _aufgegeben(s))
    texte = ("wartet", n) if n else ("spaeter", 0) if not staende else (
        ("laeuft", 0) if "geplant" in staende else ("fertig", 0))
    n = staende.count("clip_wartet")
    if n:
        clips = ("wartet", n)
    elif staende and all(x == "fertig" for x in staende):
        clips = ("fertig", 0)
    else:
        clips = ("laeuft", 0) if {"text_ok", "wird_erzeugt"} & set(staende) else ("spaeter", 0)
    video = ("fertig", 0) if m == "video" else ("laeuft", 0) if werk.get("alle_fertig") is True else ("spaeter", 0)
    return [(name, *wert) for name, wert in zip(SCHRITTE, (gliederung, texte, clips, video))]


# --- Seitenteile -------------------------------------------------------------------------------------

def leiste_html(k: Kontext, liste: list[tuple[str, str, int]]) -> str:
    punkte = "".join(
        f'<li class="{zustand}"><span class="schritt">{e(k.t(TEXTE, "k_" + name))}</span>'
        f'<span class="zustand">{e(k.t(TEXTE, "z_" + zustand, n=zahl))}</span></li>' for name, zustand, zahl in liste)
    naechster = next((x for x in liste if x[1] == "wartet"), None) or next((x for x in liste if x[1] == "laeuft"), None)
    if naechster is None:
        satz = k.t(TEXTE, "satz_fertig")
    else:
        art = "satz_wartet" if naechster[1] == "wartet" else "satz_laeuft"
        satz = k.t(TEXTE, art, schritt=k.t(TEXTE, "k_" + naechster[0]))
    return (f'<ol class="ablauf" aria-label="{e(k.t(TEXTE, "ablauf"))}">{punkte}</ol>'
            f'<p class="ablauf-satz">{e(satz)}</p>')


def _platzhalter_grund(werk: dict, szenen: list[dict]) -> str:
    staende = {s.get("stand") for s in szenen}
    if werk.get("gliederung_stand") == "text_wartet":
        return "p_gliederung"
    if werk.get("gliederung_stand") == "geplant" and _kurz(werk.get("gliederung_aufgegeben")):
        return "p_gliederung_wunsch"
    if "text_wartet" in staende:
        return "p_texte"
    if any(_aufgegeben(s) for s in szenen):
        return "p_wunsch"
    return "p_entstehen" if {"text_ok", "wird_erzeugt"} & staende else "p_vorbereitet"


def quellen(k: Kontext, szenen: list[dict], zeile: dict | None, m: str) -> tuple[str, dict[int, str]]:
    """Signierte Adressen, einmal je Seite: (fertiges Video, {nr: Clip}). Leer, wo nichts signiert werden kann
    (kein Schluessel, ungueltige Firma): dann steht auf der Seite auch nichts, was darauf zeigt."""
    firma = str(k.firma or "")
    video = ""
    if m == "video" and isinstance(zeile, dict):
        video = medien.adresse(firma, str(zeile.get("datei"))) or ""
    clips = {}
    for s in szenen:
        name = _clip_name(s)
        clips[s["nr"]] = (medien.adresse(firma, name) or "") if name else ""
    return video, clips


def gezeigt(m: str, video: str, clips: dict[int, str]) -> str:
    """Der Modus nach den Adressen, die wirklich auf der Seite stehen: data-modus, Player und Spur folgen ihm."""
    if m == "video" and video:
        return "video"
    return "clips" if any(clips.values()) else "leer"


def player_html(k: Kontext, werk: dict, szenen: list[dict], m: str, video: str, clips: dict[int, str],
                nicht_zeigbar: bool = False) -> str:
    """m ist der gezeigte Modus (gezeigt); nicht_zeigbar: es gaebe etwas zu sehen, aber keine Adresse dafuer."""
    quelle = video if m == "video" else next((q for q in clips.values() if q), "") if m == "clips" else ""
    if quelle:
        buehne = (f'<video id="wb-player" controls playsinline preload="metadata" src="{e(quelle)}" '
                  f'aria-label="{e(k.t(TEXTE, "player"))}"></video>')
    else:
        grund = "p_nicht_zeigbar" if nicht_zeigbar else _platzhalter_grund(werk, szenen)
        buehne = (f'<div class="platzhalter"><p class="platzhalter-titel">{e(k.t(TEXTE, "p_titel"))}</p>'
                  f'<p>{e(k.t(TEXTE, grund))}</p></div>')
    ohne = ' class="ohne"'
    abschnitte = "".join(
        f'<span{"" if m == "video" or (m == "clips" and clips.get(s["nr"])) else ohne} data-nr="{s["nr"]}" '
        f'data-dauer="{_sek(s.get("dauer_s"))}">{s["nr"]}</span>' for s in szenen)
    spur = f'<div class="spur" aria-hidden="true">{abschnitte}</div>' if szenen else ""
    return (f'<section class="buehne"><div class="spieler">{buehne}{spur}'
            f'<p class="lauf" data-lauf hidden data-vorlage="{e(k.t(TEXTE, "lauf"))}"></p>'
            f'<p class="fehler" data-abspielfehler hidden>{e(k.t(TEXTE, "abspielfehler"))}</p></div></section>')


def _wahl(name: str, werte: list[tuple[str, str]], frage: str, wunsch_name: str, wunsch: str,
          wunsch_text: str, art: str) -> str:
    """Radios (Vorgabe offen) und Wunschfeld eines Urteils, fuer eine Szene oder die Gliederung. art (bedienung):
    das Skript zaehlt "So lassen" einer fertigen Szene (oeffnen) nicht als offen."""
    knoepfe = "".join(f'<label><input type="radio" name="{name}" value="{wert}"{" checked" if wert == "offen" else ""}>'
                      f' {e(text)}</label>' for wert, text in werte)
    return (f'<fieldset class="urteil" data-art="{art}"><legend>{e(frage)}</legend><div class="wahl">{knoepfe}</div>'
            f'<label class="wunsch">{e(wunsch_text)} <textarea name="{wunsch_name}" maxlength="{WUNSCH_MAX}" rows="2">'
            f'{e(wunsch)}</textarea></label></fieldset>')


def _urteil_html(k: Kontext, s: dict, art: str) -> str:
    nr, stand = s["nr"], s.get("stand")
    if art == "urteil":
        werte = [("passt", _wt(k, "passt")), ("nochmal", _wt(k, "nochmal")), ("offen", k.t(TEXTE, "offen"))]
        frage = _wt(k, "text_frage" if stand == "text_wartet" else "clip_frage")
        wunsch_text = _wt(k, "wunsch", n=WUNSCH_MAX)
    elif art == "oeffnen":     # Wunsch freiwillig: ohne ihn entsteht nur der Clip neu (Entwurf, video_szene_oeffnen)
        werte = [("nochmal", _wt(k, "oeffnen")), ("offen", k.t(TEXTE, "lassen"))]
        frage, wunsch_text = k.t(TEXTE, "frage_oeffnen"), _wt(k, "wunsch", n=WUNSCH_MAX)
    else:
        werte = [("nochmal", _wt(k, "neu_schreiben")), ("offen", k.t(TEXTE, "offen"))]
        frage, wunsch_text = k.t(TEXTE, "frage_neu"), _wt(k, "anders")
    html = _wahl(f"u-{nr}", werte, frage, f"w-{nr}", str(s.get("wunsch") or ""), wunsch_text, art)
    if art == "oeffnen":
        html += f'<p class="meta">{e(k.t(TEXTE, "oeffnen_ohne"))}</p>'
    return html


def _mehr_html(k: Kontext, s: dict) -> str:
    teile = []
    paare = werkbank._aussagen(s.get("belege"))
    if paare:
        teile.append(f'<h3>{e(_wt(k, "aussagen"))}</h3><ul>' + "".join(
            f'<li>{e(a)}' + (f' <span class="meta">{e(_wt(k, "quelle", q=q))}</span>' if q else "") + "</li>"
            for a, q in paare) + "</ul>")
    teile.append(f'<h3>{e(_wt(k, "bildidee"))}</h3>'
                 + (werkbank._schritte_html(k, s) or f'<p class="meta">{e(_wt(k, "keine_bildidee"))}</p>'))
    belege = [q for q in (werkbank._quelle_text(x) for x in _liste(s.get("quellen"))) if q]
    teile.append(f'<h3>{e(_wt(k, "belege"))}</h3>' + (
        "<ul>" + "".join(f"<li>{e(b)}</li>" for b in belege) + "</ul>" if belege
        else f'<p class="meta">{e(_wt(k, "keine_belege"))}</p>'))
    wuensche = [_kurz(w.get("text") if isinstance(w, dict) else w, WUNSCH_MAX) for w in _liste(s.get("wuensche"))]
    wuensche = [w for w in wuensche if w]
    if wuensche:
        teile.append(f'<h3>{e(_wt(k, "wuensche"))}</h3><ul>' + "".join(f"<li>{e(w)}</li>" for w in wuensche) + "</ul>")
    return f'<details class="mehr"><summary>{e(k.t(TEXTE, "mehr"))}</summary>{"".join(teile)}</details>'


def _szene_kopf(k: Kontext, s: dict) -> str:
    nr, stand = s["nr"], str(s.get("stand") or "")
    kurz = _kurz(s.get("kurz"), 160)
    kopf = k.t(TEXTE, "szene_kurz", nr=nr, kurz=kurz) if kurz else _wt(k, "szene", nr=nr)
    chips = werkbank._stand_chip(k, stand, bool(s.get("fehler")))
    if stand == "geplant" and _kurz(s.get("aufgegeben")):
        chips += f' <span class="chip schlecht">{e(_wt(k, "braucht_wunsch"))}</span>'
    if _selbst_geaendert(s):
        chips += f' <span class="chip warn">{e(k.t(TEXTE, "selbst_chip"))}</span>'
    stufe = f'<span class="meta">{e(_kurz(s.get("stufe"), 120))}</span>' if _kurz(s.get("stufe")) else ""
    return (f'<div class="szene-kopf"><button type="button" class="sprung" data-nr="{nr}">{e(kopf)}</button>'
            f'<span class="chips">{chips}</span>{stufe}</div>')


def _clip_zeile(k: Kontext, s: dict, quelle: str, m: str) -> str:
    """Mit Clip ein Verweis darauf (Rueckfall ohne Skript), sonst der Hinweis; ohne jeden Clip nichts."""
    if not quelle:
        return f'<p class="meta kein-clip">{e(k.t(TEXTE, "kein_clip"))}</p>' if m != "leer" else ""
    zeit = werkbank._minuten(s.get("dauer_s"))
    laenge = f' <span class="meta">{e(_wt(k, "laenge", zeit=zeit))}</span>' if zeit else ""
    return (f'<p class="clip-zeile"><a class="clip-verweis" href="{e(quelle)}">{e(k.t(TEXTE, "clip_verweis"))}</a>'
            f'{laenge}</p>')


def _selbst_html(k: Kontext, s: dict) -> str:
    sprech = str(s.get("sprechtext") or "")
    return (f'<details class="selbst"><summary>{e(k.t(TEXTE, "selbst"))}</summary>'
            f'<label>{e(k.t(TEXTE, "selbst_feld", n=TEXT_MAX))} <textarea name="t-{s["nr"]}" maxlength="{TEXT_MAX}" '
            f'rows="6">{e(sprech)}</textarea></label>'
            f'<input type="hidden" name="h-{s["nr"]}" value="{e(text_marke(sprech))}">'
            f'<p class="meta">{e(k.t(TEXTE, "selbst_hinweis"))}</p>'
            f'<p class="meta">{e(k.t(TEXTE, "selbst_wunsch"))}</p></details>')


def szene_html(k: Kontext, s: dict, kennung: str | None, m: str, start: float | None, sperre: str,
               meldung: str = "", quelle: str = "") -> str:
    """meldung: Rueckmeldung eines Einzel-Formulars dieser Szene (?s=nr), oben in der Szene statt oben auf der Seite.
    quelle: signierte Adresse des Clips (quellen), leer ohne Clip."""
    nr = s["nr"]
    teile = [f'<p class="meldung">{e(meldung)}</p>'] if meldung else []
    teile.append(_szene_kopf(k, s))
    if _selbst_geaendert(s):
        teile.append(f'<p class="meta vermerk">{e(k.t(TEXTE, "selbst_satz"))}</p>')
    if s.get("fehler"):
        teile.append(f'<div class="erzeugen-fehler"><p class="fehler">'
                     f'{e(_wt(k, "erzeugen_fehler", text=_kurz(s.get("fehler"))))}</p>'
                     f'<button type="submit" form="wb-nochmal-{nr}" class="leise"{sperre}>'
                     f'{e(_wt(k, "nochmal_versuchen"))}</button></div>')
    if s.get("stand") == "geplant" and _kurz(s.get("aufgegeben")):
        teile.append(f'<p class="fehler">{e(_kurz(s.get("aufgegeben")))}</p>')
    sprech = str(s.get("sprechtext") or "").strip()
    teile.append(f'<p class="lesetext">{e(sprech)}</p>' if sprech else f'<p class="meta">{e(_wt(k, "kein_text"))}</p>')
    teile += [_clip_zeile(k, s, quelle, m), _mehr_html(k, s)]
    art = bedienung(s, kennung)
    if art:
        teile.append(_urteil_html(k, s, art))
    if selbst_erlaubt(s):
        teile.append(_selbst_html(k, s))
    fassung = _ganz(s.get("fassung"))
    teile.append(f'<input type="hidden" name="f-{nr}" value="{"" if fassung is None else fassung}">'
                 f'<input type="hidden" name="v-{nr}" value="{e(szene_marke(s, kennung))}">'
                 f'<input type="hidden" name="ws-{nr}" value="{e(text_marke(s.get("wunsch")))}">')
    return (f'<li class="szene" id="szene-{nr}" data-nr="{nr}" data-start="{_sek(start, True)}" '
            f'data-dauer="{_sek(s.get("dauer_s"))}" data-src="{e(quelle)}">{"".join(teile)}</li>')


def gliederung_abschnitt(k: Kontext, werk: dict, kennung: str | None) -> tuple[str, bool]:
    """Erster Abschnitt der Liste; -> (HTML, hat ein Urteil). Offen, solange sie auf dich wartet."""
    stand = werk.get("gliederung_stand")
    grund = _kurz(werk.get("gliederung_aufgegeben"))
    wunsch = str(werk.get("gliederung_wunsch") or "")
    art = gliederung_bedienung(werk, kennung)
    if art == "urteil":
        werte = [("passt", _wt(k, "passt")), ("nochmal", _wt(k, "nochmal")), ("offen", k.t(TEXTE, "offen"))]
        urteil = _wahl("u-g", werte, _wt(k, "gliederung_frage"), "w-g", wunsch, _wt(k, "wunsch", n=WUNSCH_MAX), art)
    elif art == "neu":
        werte = [("nochmal", _wt(k, "neu_schreiben")), ("offen", k.t(TEXTE, "offen"))]
        urteil = (f'<p class="fehler">{e(grund)}</p>'
                  + _wahl("u-g", werte, k.t(TEXTE, "frage_neu"), "w-g", wunsch, _wt(k, "anders"), art))
    else:
        urteil = ""
    if urteil:
        urteil += (f'<input type="hidden" name="v-g" value="{e(gliederung_marke(werk, kennung))}">'
                   f'<input type="hidden" name="ws-g" value="{e(text_marke(wunsch))}">')
    inhalt = werkbank.gliederung_html(k, werk)
    if not (inhalt or urteil):
        return "", False
    chip = werkbank._stand_chip(k, str(stand or ""))
    offen = " open" if urteil else ""
    return (f'<details class="gliederung" id="gliederung"{offen}><summary>{e(k.t(TEXTE, "k_gliederung"))} {chip}'
            f'</summary>{inhalt}{urteil}</details>'), bool(urteil)


def fuss_html(k: Kontext, aid: str, offen: int, an: bool) -> str:
    """Zaehlung und beide Knoepfe. "Wuensche speichern" steht im HTML zuerst: Enter in einem Feld loest den ersten
    Absendeknopf aus, und das darf nie das kostende Abgeben sein. Sichtbar vorn steht Abgeben (CSS order)."""
    zahlen = " · ".join(f'<span data-zahl="{z}">{offen if z == "offen" else 0}</span> {e(k.t(TEXTE, "n_" + z))}'
                        for z in ZAHLEN)
    gesperrt = "" if an else f'<p class="gesperrt">{e(_wt(k, "aus"))}</p>'
    sperre = "" if an else " disabled"
    return (f'<div class="abgabe-fuss"><p class="zaehlung" aria-label="{e(k.t(TEXTE, "zaehlung"))}">{zahlen}</p>'
            f'{gesperrt}<div class="knoepfe">'
            f'<button type="submit" formaction="{SEITE}/{aid}/wuensche" class="leise">'
            f'{e(k.t(TEXTE, "wuensche_speichern"))}</button>'
            f'<button type="submit" name="weg" value="abgabe"{sperre}>{e(k.t(TEXTE, "abgeben"))}</button></div>'
            f'<p class="meta">{e(k.t(TEXTE, "abgeben_hinweis"))}</p></div>')


def _fertig_html(k: Kontext, werk: dict, zeile: dict | None, sperre: str) -> str:
    teile = [werkbank._video_html(k, werk, zeile)]
    fehler = _kurz(werk.get("video_fehler"))
    if fehler and werk.get("alle_fertig") is True:
        teile.append(f'<p class="fehler">{e(fehler)}</p><p><button type="submit" form="wb-neu-bauen"{sperre}>'
                     f'{e(_wt(k, "neu_bauen"))}</button></p>')
    inhalt = "".join(teile)
    return f'<section class="fertig-video">{inhalt}</section>' if inhalt else ""


def _kleine_formulare(aid: str, szenen: list[dict], werk: dict, kennungen: dict) -> str:
    """Nochmal versuchen und Neu zusammenfuegen: eigene Formulare NACH dem grossen (keine verschachtelten). Jedes
    traegt die Marke dessen, was die Seite zeigte (v); der Weg prueft sie gegen den frischen Stand."""
    marke = werkbank._csrf()
    teile = [f'<form id="wb-nochmal-{s["nr"]}" method="post" action="{SEITE}/{aid}/szene/{s["nr"]}/nochmal">'
             f'{marke}<input type="hidden" name="v" value="{e(szene_marke(s, kennungen.get(str(s["nr"]))))}">'
             f'</form>' for s in szenen if s.get("fehler")]
    if _kurz(werk.get("video_fehler")) and werk.get("alle_fertig") is True:
        teile.append(f'<form id="wb-neu-bauen" method="post" action="{SEITE}/{aid}/neu-bauen">{marke}'
                     f'<input type="hidden" name="v" value="{e(video_marke(werk))}"></form>')
    return "".join(teile)


def marke_passt(form: dict, d: dict, nr: int | None) -> bool:
    """Fuer die kleinen Formulare: passt die Marke v aus dem Formular zum frischen Stand (daten.werk)? nr None:
    das fertige Video. Fehlt sie oder die Szene: nein."""
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    if nr is None:
        jetzt = video_marke(werk)
    else:
        szene = next((s for s in _szenen(werk) if s["nr"] == nr), None)
        if szene is None:
            return False
        kennungen = d.get("kennungen") if isinstance(d.get("kennungen"), dict) else {}
        jetzt = szene_marke(szene, kennungen.get(str(nr)))
    return str(form.get("v") or "") == jetzt


# --- Seite und Umleitung -----------------------------------------------------------------------------

def meldung_schluessel(m: str, n: int) -> str:
    """Schluessel der Rueckmeldung mit Zahl (abgabe, wuensche): ein einzelner Wunsch in der Einzahl."""
    return "m_wuensche_eins" if m == "wuensche" and n == 1 else "m_" + m


def _meldung_zahl(k: Kontext) -> int | None:
    """?n= zu ?m=abgabe oder ?m=wuensche (nur Ziffern, hoechstens drei); sonst None."""
    m, n = k.request.query_params.get("m", ""), k.request.query_params.get("n", "")
    return int(n) if m in ("abgabe", "wuensche") and _ZAHL.fullmatch(n) else None


def meldung_text(k: Kontext) -> str:
    """Rueckmeldung nach einem POST (?m=...): Abgabe und Wuensche mit Zahl (?n=, nur Ziffern, hoechstens drei),
    sonst die bekannten Meldungen der Werkbank; alles andere zeigt nichts."""
    m, n = k.request.query_params.get("m", ""), _meldung_zahl(k)
    if m in ("abgabe", "wuensche"):
        return k.t(TEXTE, meldung_schluessel(m, n), n=n) if n is not None else ""
    return k.t(werkbank.TEXTE, "m_" + m) if m in werkbank.MELDUNGEN else ""


def _chat_titel(roh) -> str:
    """Titel fuer den Chat-Bezug: Leerraum zu einem Leerzeichen, Steuer- und Formatzeichen weg, hoechstens
    CHAT_TITEL_MAX Zeichen; leer, wenn nichts bleibt."""
    if not isinstance(roh, str):
        return ""
    ohne = "".join(" " if z.isspace() else "" if unicodedata.category(z).startswith("C") else z for z in roh)
    return " ".join(ohne.split())[:CHAT_TITEL_MAX].rstrip()


def _meldung_szene(k: Kontext, szenen: list[dict]) -> int | None:
    """?s=nr: die Szene, in der die Meldung steht (nur Ziffern, hoechstens drei, eine Szene dieses Videos)."""
    roh = k.request.query_params.get("s", "")
    return int(roh) if _ZAHL.fullmatch(roh) and int(roh) in {s["nr"] for s in szenen} else None


async def seite_bauen(k: Kontext) -> tuple[str, str]:
    k.hinweis = k.t(TEXTE, "hinweis")
    k.chat = {"bereich": "werkbank"}       # Bezug fuer die Chat-Leiste (huelle.seite); unbekanntes Video: nur Bereich
    aid = werkbank._aid(k.request, k.sprache)
    firma = str(k.firma)
    d = await run_in_threadpool(daten.werk, firma, aid)
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    zeile = next((w for w in await run_in_threadpool(daten.werke, firma) if str(w.get("id")) == aid), None)
    kennungen = d.get("kennungen") if isinstance(d.get("kennungen"), dict) else {}
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    szenen = _szenen(werk)
    roh = modus(werk, zeile)
    video, clips = quellen(k, szenen, zeile, roh)
    m = gezeigt(roh, video, clips)
    starts = zeitplan(szenen, werk.get("hf_uebergaenge")) if m == "video" else {}
    an = bestellen.an()     # einmal je Seite lesen: Fuss und Einzelknoepfe zeigen denselben Stand
    sperre = "" if an else " disabled"
    eigen = (_kurz(zeile.get("thema")) or _kurz(zeile.get("titel"))) if zeile else ""
    titel = eigen or _wt(k, "titel")
    if zeile or werk:      # bekanntes Video (aid ist per _AID eine UUID): Bereich, Video und, falls da, sein Titel
        chat_titel = _chat_titel(eigen)
        k.chat = {"bereich": "werkbank", "werk": str(uuid.UUID(aid)), **({"titel": chat_titel} if chat_titel else {})}
    meldung = meldung_text(k)
    bei = _meldung_szene(k, szenen) if meldung else None

    gruen = ' class="erfolg"' if _meldung_zahl(k) != 0 else ""     # "0 abgegeben." ist kein Erfolg: neutral
    kopf = [f'<p{gruen}>{e(meldung)}</p>' if meldung and bei is None else "",
            f'<p class="zurueck"><a href="{SEITE}">{e(_wt(k, "alle"))}</a></p>',
            leiste_html(k, schritte(werk, szenen, m))]
    hf = _ganz(zaehler.get("hf_wartet"))
    if hf and hf > 0:
        kopf.append(f'<p class="hinweis">{e(k.t(TEXTE, "ue_wartet", n=hf))}</p>')
    gliederung, gl_urteil = gliederung_abschnitt(k, werk, d.get("gliederung_kennung"))
    liste = [szene_html(k, s, kennungen.get(str(s["nr"])), m, starts.get(s["nr"]), sperre,
                        meldung if s["nr"] == bei else "", clips.get(s["nr"], "")) for s in szenen]
    leer = "" if gliederung or liste else f'<p class="leer">{e(_wt(k, "noch_kein_werk"))}</p>'
    # Noch offen: nur was auf dich wartet (Urteil oder Neu schreiben); "So lassen" einer fertigen Szene zaehlt nicht
    offen = int(gl_urteil) + sum(1 for s in szenen if bedienung(s, kennungen.get(str(s["nr"]))) in ("urteil", "neu"))
    formular = (f'<form id="wb-abgabe" method="post" action="{SEITE}/{aid}/abgabe" autocomplete="off">'
                f'{werkbank._csrf()}'
                f'{gliederung}{leer}<ol class="szenen">{"".join(liste)}</ol>{fuss_html(k, aid, offen, an)}</form>')
    spieler = player_html(k, werk, szenen, m, video, clips, nicht_zeigbar=roh != "leer" and m == "leer")
    flaeche = f'<div class="flaeche">{spieler}{formular}</div>'
    rumpf = (f'<div class="werkbank pruefen" data-modus="{m}" data-aid="{aid}">{"".join(kopf)}{flaeche}'
             f'{_fertig_html(k, werk, zeile, sperre)}{_kleine_formulare(aid, szenen, werk, kennungen)}'
             f'<script src="{SKRIPT}" defer></script></div>')
    k.skript_still = True
    return titel, rumpf


async def skript(request: Request) -> Response:
    """Das Skript der Pruefseite (und der Vorschau in der Uebersicht), hinter dem Schluessel wie assistent.skript."""
    status = huelle.zugang_pruefen(request)
    if status is not None:
        status = status if status in (403, 503) else 401
        return Response(huelle.zugang_kurztext(status), status_code=status, media_type="text/plain")
    return FileResponse(SKRIPT_DATEI, media_type="text/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


async def zur_szene(request: Request) -> Response:
    """Alte Adresse einer Szenenseite: Zugang pruefen, dann auf das Sprungziel der Pruefseite umleiten."""
    fehler = huelle.zugang_fehler(request)
    if fehler is not None:
        return fehler
    s = huelle.sprache_von(request)
    try:
        aid, nr = werkbank._aid(request, s), werkbank._nr(request, s)
    except daten.DatenFehler as f:
        return huelle.abgelehnt(s, f.grund)
    return RedirectResponse(werkbank.seite_url(aid, nr), status_code=303)

"""Lange Videos (08.12.): eine Pruefseite je Video. Oben die Leiste der vier Schritte, links der Player (das fertige
Video oder die Clips der Szenen), rechts alle Szenen mit Sprechtext. Seit dem Selbstlauf (10.12.) ohne Urteile: je
Szene ein Wunsch (Entwurf) und, wo erlaubt, der eigene Text, im SELBEN Formular; dazu Wuensche speichern, Verbessern,
Ganz neu ab Gliederung und Fertig, an Sales. Nach dem Senden ist das Video zu (nur noch lesen). Kein Kosten-Schalter.

- GET /oberflaeche/werkbank/{aid}: die Seite.
- GET /oberflaeche/werkbank/{aid}/szene/{nr}: alte Szenenadresse, leitet auf /{aid}#szene-{nr} um.
- POST /oberflaeche/werkbank/{aid}/wuensche, /verbessern, /ganz-neu, /an-sales: werkbank_abgabe.py (nutzt die Regeln
  von hier).

Die Seite ist ohne Skript benutzbar: der Player zeigt die erste Quelle mit Bedienleiste, jede Szene hat einen
Verweis auf ihren Clip. Das Skript (/oberflaeche/werkbank/pruefen.js) liest nur data-Angaben aus diesem HTML
(Modus, Start, Laenge, Quelle je Szene) und ruft selbst nichts ab: darum script-src 'self' ohne connect-src. Was der
Chat inzwischen vorgemerkt hat, holt die Karte (werkbank_karte.js, nur mit der Chat-Leiste) und reicht es ihm.
Kennungen der Vorschlaege stehen nicht im Formular; die Abgabe liest sie frisch aus der API."""
from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from datetime import date
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, medien, werkbank
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.api.oberflaeche.werkbank import MIT_CLIP, SEITE, WUNSCH_MAX, _CLIP, _ganz, _kurz, _liste
from spaces.marketing.claw import ton_dienst
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ, SATZ_BILD_KOMMT, bild_kommt

SKRIPT = f"{SEITE}/pruefen.js"
SKRIPT_DATEI = Path(__file__).resolve().parent / "werkbank_pruefen.js"
_ZAHL = re.compile(r"^[0-9]{1,3}$")
TEXT_MAX = 4000
CHAT_TITEL_MAX = 80
SCHRITTE = ("gliederung", "texte", "clips", "video")
SELBST_STAENDE = ("text_wartet", "text_ok", "clip_wartet", "fertig")
# Selbstlauf (10.12.): Fertig, an Sales nur, solange der Auftrag in der Werkbank steht
AN_SALES_STAND = "werkbank"
BEI_SALES = ("erzeugt", "wartet_freigabe")
BEENDET = ("fertig", "abgebrochen", "fehler", "abgelaufen")     # Auftrag zu Ende: die Seite ist nur noch zum Lesen
# Nur Ton neu (15.12.): wie video_szene_oeffnen (099) nur in diesen Auftragsstaenden und nur aus einer fertigen Szene
TON_STAENDE = (AN_SALES_STAND, *BEI_SALES)
TON_LAEUFT = ("text_ok", "wird_erzeugt")      # die Szene wird gerade neu gesprochen
# Aussprache je Firma (Brief 6): die Zeile steht an Szenen in diesen Staenden, solange das Video offen ist
AUSSPRACHE_STAENDE = ("fertig", "text_ok")

TEXTE = {
    "de": {
        "hinweis": "Video ansehen, Texte lesen und je Szene einen Wunsch aufschreiben. „Verbessern“ baut die "
                   "Szenen mit Wunsch neu.",
        "hinweis_gesendet": "Video ansehen und Texte lesen. Geändert wird hier nichts mehr.",
        "ablauf": "Arbeitsschritte",
        "k_gliederung": "Gliederung", "k_texte": "Texte", "k_clips": "Clips", "k_video": "Fertiges Video",
        "z_fertig": "fertig", "z_wartet": "offen ({n})", "z_laeuft": "in Arbeit",
        "z_spaeter": "noch nicht dran",
        "satz_wartet": "Als Nächstes: {schritt}.", "satz_laeuft": "Gerade in Arbeit: {schritt}.",
        "satz_fertig": "Alles fertig.",
        "ue_wartet": "{n} Übergänge warten in Sales auf deine Freigabe.",
        "player": "Video zum Prüfen", "lauf": "Szene {nr} von {n}",
        "abspielfehler": "Das Video lässt sich gerade nicht abspielen. Bitte die Seite neu laden.",
        "p_titel": "Noch nichts zu sehen",
        "p_gliederung": "Zuerst die Gliederung: Sie wird gerade geprüft. Danach entstehen Texte und Clips.",
        "p_texte": "Die Texte werden gerade geprüft. Danach entstehen die Clips.",
        "p_entstehen": "Die ersten Clips entstehen gerade. Schau bald wieder vorbei.",
        "p_vorbereitet": "Das Video wird vorbereitet.",
        "p_nicht_zeigbar": "Das Video kann gerade nicht gezeigt werden. Bitte die Seite später neu laden.",
        "szene_kurz": "Szene {nr} · {kurz}", "kein_clip": "noch kein Clip", "clip_verweis": "Clip einzeln ansehen",
        "mehr": "Aussagen, Bildidee und Belege",
        "wunsch_feld": "Dein Wunsch für diese Szene (bis {n} Zeichen)",
        "selbst": "Text selbst ändern", "selbst_feld": "Dein Wortlaut (bis {n} Zeichen)",
        "selbst_hinweis": "Mit „Verbessern“ gilt dein Text sofort als abgenommen, und der Clip entsteht damit neu.",
        "selbst_wunsch": "Eigener Text oder Wunsch: je Szene nur eins davon.",
        "selbst_chip": "selbst geändert", "selbst_satz": "Aussagen nicht neu gegen die Quellen geprüft.",
        "wuensche_speichern": "Wünsche speichern", "verbessern": "Verbessern",
        "verbessern_hinweis": "„Verbessern“ baut alle Szenen mit gespeichertem Wunsch neu. „Wünsche speichern“ löst "
                              "nichts aus.",
        "fertig_an_sales": "Fertig, an Sales",
        "ganz_neu": "Ganz neu ab Gliederung",
        "ganz_neu_feld": "Was soll am ganzen Video anders werden? (bis {n} Zeichen)",
        "ganz_neu_hinweis": "Die Gliederung wird mit deinem Wunsch neu geschrieben, danach entstehen alle Szenen neu.",
        "ganz_neu_frage": "Wirklich ganz neu ab Gliederung?",
        "ganz_neu_satz": "Alle Szenen werden neu geschrieben und gerendert.",
        "ganz_neu_ja": "Ja, ganz neu", "abbrechen": "Abbrechen",
        "an_sales": "An Sales übergeben – wartet dort auf Senden.",
        "gesendet": "Schon gesendet. Dieses Video lässt sich nicht mehr ändern; eine neue Fassung wäre ein neuer "
                    "Auftrag.",
        "deckel": "Für diese Fassung sind alle Modell-Aufrufe verbraucht. Weiter geht es mit „Verbessern“ oder „Ganz "
                  "neu ab Gliederung“.",
        "tagesgrenze": "Tagesgrenze für ElevenLabs erreicht ({n} Szenen heute). Die Szene wartet bis morgen.",
        "zaehler_kaputt": "Der Zähler für ElevenLabs ist gerade nicht nutzbar. Die Szene wartet.",
        "p_gliederung_wunsch": "Die Gliederung kam nicht durch. Mit „Ganz neu ab Gliederung“ und deinem Wunsch geht es "
                               "weiter.",
        "p_wunsch": "Eine Szene kam nicht durch. Schreib deinen Wunsch dazu und drück „Verbessern“.",
        # Wege der Seite (werkbank_abgabe.py)
        "m_wuensche": "Wünsche gespeichert.",
        "m_verbessern": "{n} Szenen werden neu gebaut.",
        "m_verbessern_eins": "1 Szene wird neu gebaut.",
        "m_verbessern_keine": "Keine gespeicherten Wünsche – nichts zu verbessern.",
        "m_ganz_neu": "Das Video wird ab der Gliederung neu gemacht.",
        "wo_video": "Das ganze Video",
        "f_gross": "Die Eingabe ist zu groß. Bitte kürzen.",
        "f_feld": "{wo}: Diese Angabe passt nicht. Bitte die Seite neu laden.",
        "f_wunsch_lang": "{wo}: Der Wunsch darf höchstens {n} Zeichen haben.",
        "f_text_lang": "{wo}: Dein Text darf höchstens {n} Zeichen haben.",
        "f_wunsch_leer": "{wo}: Schreib bitte auf, was anders werden soll.",
        "f_text_und_wunsch": "Szene {nr}: entweder eigener Text oder Wunsch – bitte eins davon leeren.",
        "e_titel": "Nicht alles ist durchgegangen", "e_titel_abbruch": "Die Verbindung ist abgebrochen",
        "e_titel_hinweis": "Hinweis zu deinen Eingaben",
        "e_satz": "Was du geschrieben hast, steht hier zum Kopieren. Lade danach die Seite neu.",
        "e_abgelehnt": "Inzwischen anders entschieden oder gerade nicht möglich.",
        "e_geaendert": "Diese Szene hat sich inzwischen geändert. Sieh sie dir noch einmal an.",
        "e_nicht_gesendet": "Nicht sicher angekommen: Die Verbindung ist abgebrochen.",
        "e_nicht_uebernommen": "Nicht übernommen: Ein eigener Text zählt erst mit „Verbessern“.",
        "e_ungesehen": "In Szene {nr} ist inzwischen ein anderer Wunsch gespeichert. Sieh ihn dir an und drück dann "
                       "noch einmal „Verbessern“.",
        "e_zurueckgehalten": "Noch nicht gespeichert.",
        "e_nicht_geleert": "Der Wunsch ist noch nicht gelöscht.",
        "e_belegt": "Gerade wird an diesem Video gearbeitet. Bitte versuch es gleich noch einmal.",
        "e_wunsch": "Dein Wunsch", "e_text": "Dein Text", "e_neu": "Gespeicherter Wunsch",
        # Nur Ton neu (15.12.)
        "ton_neu": "Nur Ton neu",
        "ton_neu_satz": "Spricht den Text dieser Szene neu, ohne ihn zu ändern. Das ist ein bezahlter "
                        "ElevenLabs-Aufruf.",
        "m_ton_neu": "Die Szene wird neu gesprochen.",
        "m_ton_laeuft": "Läuft schon: Diese Szene wird gerade neu gesprochen.",
        # Aussprache je Firma (Brief 6)
        "aus_titel": "Aussprache:", "aus_wort": "Wort", "aus_sprechen": "so sprechen",
        "aus_merken": "Merken", "aus_entfernen": "Entfernen",
        "aus_satz": "Gilt für alle Videos dieser Firma. Danach \u201aNur Ton neu\u2018 drücken.",
        "m_aussprache": "Aussprache gemerkt.", "m_aussprache_weg": "Aussprache entfernt.",
        # Stimmwahl (Brief 9)
        "stimme": "Stimme", "stimme_wie_firma": "wie Firma", "stimme_wie_video": "wie das Video",
        "stimme_uebernehmen": "Übernehmen", "stimme_nicht_eingetragen": "nicht eingetragen",
        "stimme_satz": "Die neue Stimme gilt beim nächsten Sprechen, z. B. mit \u201aNur Ton neu\u2018.",
        "stimme_fehlt": "Die Stimme \u201a{name}\u2018 ist am Sprech-Rechner nicht eingetragen. Die Szene wartet.",
        "stimmen_gemischt": "In diesem Video sprechen {n} Stimmen.",
        "m_stimme": "Stimme gespeichert. Sie gilt beim nächsten Sprechen.",
        "f_aus_leer": "Aussprache: Wort und „so sprechen“ dürfen nicht leer sein.",
        "f_aus_lang": "Aussprache: Wort höchstens {w} Zeichen, „so sprechen“ höchstens {l} Zeichen.",
        "f_aus_steuer": "Aussprache: bitte ohne Zeilenumbrüche oder Steuerzeichen.",
        "f_aus_voll": "Aussprache: höchstens {n} Einträge je Firma. Bitte zuerst einen entfernen.",
        # Kasten der laufenden Szene (Brief 8)
        "kasten_titel": "Laufende Szene",
        "kasten_kopf": "Szene {nr} von {n} · {von}–{bis}", "kasten_kopf_ab": "Szene {nr} von {n} · ab {von}",
        # Marke einer noch nicht geschickten Eingabe im Kopf der Szene (Brief 8b)
        "notiert": "Wunsch notiert", "gespeichert": "Wunsch gespeichert",
        "neu_gespeichert": "Neu gespeichert ist: „{wunsch}“. Speicherst du deinen Text, ersetzt er das.",
        "zurueckgenommen": "Der gespeicherte Wunsch wurde zurückgenommen.",
        "anhalten": "In Szene {nr} ist inzwischen etwas anderes gespeichert. Sieh es dir an und drück dann noch "
                    "einmal.",
        # Reel (Kurzform, 119): was das Konzept je Szene vorgab, und der Satz statt Verbessern
        "vorgabe": "Vorgabe aus dem Konzept",
        "vg_avatar": "Figur spricht", "vg_bild": "Bild {datei}", "vg_motiv": "Motiv: {motiv}",
        "vg_clip": "Clip {datei}", "vg_folie": "Folie {art}", "vg_schlagwort": "Schlagwort: {text}",
        "reel_satz": REEL_SATZ,
        "bild_kommt": SATZ_BILD_KOMMT,         # derselbe Satz wie die API (pult_an_sales, 409)
        # Bild neu (120): Stand je Bild aus einem Motiv und der eine Knopf, den ein Reel hat
        "motiv_neu": "Bild neu",
        "motiv_neu_satz": "Erzeugt dieses Bild neu, auf diesem Rechner. Danach wird die Szene ohne neues Sprechen neu "
                          "gebaut.",
        "m_motiv_neu": "Das Bild wird neu erzeugt.",
        "mo_offen": "wartet auf die Bilderzeugung", "mo_in_arbeit": "entsteht gerade", "mo_fertig": "erzeugt",
        "mo_gescheitert": "nicht gelungen: {fehler}",
        "f_motiv_neu": "Das Bild kann gerade nicht neu erzeugt werden.",
    },
    "en": {
        "hinweis": "Watch the video, read the texts and write down a wish per scene. “Improve” rebuilds the scenes "
                   "with a wish.",
        "hinweis_gesendet": "Watch the video and read the texts. Nothing can be changed here any more.",
        "ablauf": "Steps",
        "k_gliederung": "Outline", "k_texte": "Texts", "k_clips": "Clips", "k_video": "Finished video",
        "z_fertig": "done", "z_wartet": "open ({n})", "z_laeuft": "in progress",
        "z_spaeter": "not yet",
        "satz_wartet": "Next up: {schritt}.", "satz_laeuft": "In progress right now: {schritt}.",
        "satz_fertig": "All done.",
        "ue_wartet": "{n} transitions are waiting in Sales for your approval.",
        "player": "Video to review", "lauf": "Scene {nr} of {n}",
        "abspielfehler": "The video can't be played right now. Please reload the page.",
        "p_titel": "Nothing to watch yet",
        "p_gliederung": "The outline comes first: it is being checked right now. Texts and clips follow.",
        "p_texte": "The texts are being checked right now. Clips follow.",
        "p_entstehen": "The first clips are being made. Check back soon.",
        "p_vorbereitet": "The video is being prepared.",
        "p_nicht_zeigbar": "The video can't be shown right now. Please reload the page later.",
        "szene_kurz": "Scene {nr} · {kurz}", "kein_clip": "no clip yet", "clip_verweis": "Watch this clip on its own",
        "mehr": "Claims, visual idea and evidence",
        "wunsch_feld": "Your wish for this scene (up to {n} characters)",
        "selbst": "Change the text yourself", "selbst_feld": "Your wording (up to {n} characters)",
        "selbst_hinweis": "With “Improve” your text counts as approved right away and the clip is made again from it.",
        "selbst_wunsch": "Your own text or a wish: only one per scene.",
        "selbst_chip": "changed by you", "selbst_satz": "Claims not re-checked against the sources.",
        "wuensche_speichern": "Save wishes", "verbessern": "Improve",
        "verbessern_hinweis": "“Improve” rebuilds every scene with a saved wish. “Save wishes” triggers nothing.",
        "fertig_an_sales": "Done, hand over to Sales",
        "ganz_neu": "Start again from the outline",
        "ganz_neu_feld": "What should change about the whole video? (up to {n} characters)",
        "ganz_neu_hinweis": "The outline is rewritten with your wish, then all scenes are made again.",
        "ganz_neu_frage": "Really start again from the outline?",
        "ganz_neu_satz": "All scenes will be rewritten and rendered.",
        "ganz_neu_ja": "Yes, start again", "abbrechen": "Cancel",
        "an_sales": "Handed over to Sales – waiting there to be sent.",
        "gesendet": "Already sent. This video can no longer be changed; a new version would be a new order.",
        "deckel": "All model calls for this version are used up. Carry on with “Improve” or “Start again from the "
                  "outline”.",
        "tagesgrenze": "Daily limit for ElevenLabs reached ({n} scenes today). The scene waits until tomorrow.",
        "zaehler_kaputt": "The counter for ElevenLabs is not usable right now. The scene waits.",
        "p_gliederung_wunsch": "The outline did not get through. Carry on with “Start again from the outline” and your "
                               "wish.",
        "p_wunsch": "A scene did not get through. Write your wish for it and press “Improve”.",
        "m_wuensche": "Wishes saved.",
        "m_verbessern": "{n} scenes will be rebuilt.",
        "m_verbessern_eins": "1 scene will be rebuilt.",
        "m_verbessern_keine": "No saved wishes – nothing to improve.",
        "m_ganz_neu": "The video is being remade from the outline.",
        "wo_video": "The whole video",
        "f_gross": "The input is too large. Please shorten it.",
        "f_feld": "{wo}: this entry doesn't fit. Please reload the page.",
        "f_wunsch_lang": "{wo}: the wish may have at most {n} characters.",
        "f_text_lang": "{wo}: your text may have at most {n} characters.",
        "f_wunsch_leer": "{wo}: please write down what should change.",
        "f_text_und_wunsch": "Scene {nr}: either your own text or a wish – please clear one.",
        "e_titel": "Not everything went through", "e_titel_abbruch": "The connection was interrupted",
        "e_titel_hinweis": "A note on your entries",
        "e_satz": "What you wrote is here to copy. Then reload the page.",
        "e_abgelehnt": "Decided differently in the meantime or not possible right now.",
        "e_geaendert": "This scene has changed in the meantime. Please look at it again.",
        "e_nicht_gesendet": "May not have arrived: the connection was interrupted.",
        "e_nicht_uebernommen": "Not taken over: your own text only counts with “Improve”.",
        "e_ungesehen": "Scene {nr} now has a different saved wish. Have a look and then press “Improve” again.",
        "e_zurueckgehalten": "Not saved yet.",
        "e_nicht_geleert": "The wish has not been deleted yet.",
        "e_belegt": "This video is being worked on right now. Please try again in a moment.",
        "e_wunsch": "Your wish", "e_text": "Your text", "e_neu": "Saved wish",
        "ton_neu": "Voice only, again",
        "ton_neu_satz": "Speaks the text of this scene again without changing it. This is a paid ElevenLabs call.",
        "m_ton_neu": "The scene is being voiced again.",
        "m_ton_laeuft": "Already running: this scene is being voiced again right now.",
        "aus_titel": "Pronunciation:", "aus_wort": "Word", "aus_sprechen": "say it like",
        "aus_merken": "Save", "aus_entfernen": "Remove",
        "aus_satz": "Applies to all videos of this company. Then press \u201cVoice only, again\u201d.",
        "m_aussprache": "Pronunciation saved.", "m_aussprache_weg": "Pronunciation removed.",
        "stimme": "Voice", "stimme_wie_firma": "like the company", "stimme_wie_video": "like the video",
        "stimme_uebernehmen": "Apply", "stimme_nicht_eingetragen": "not set up",
        "stimme_satz": "The new voice applies the next time the scene is voiced, e.g. with \u201cVoice only, "
                       "again\u201d.",
        "stimme_fehlt": "The voice \u201c{name}\u201d is not set up on the speech computer. The scene waits.",
        "stimmen_gemischt": "{n} voices speak in this video.",
        "m_stimme": "Voice saved. It applies the next time the scene is voiced.",
        "f_aus_leer": "Pronunciation: word and “say it like” must not be empty.",
        "f_aus_lang": "Pronunciation: word at most {w} characters, “say it like” at most {l} characters.",
        "f_aus_steuer": "Pronunciation: please no line breaks or control characters.",
        "f_aus_voll": "Pronunciation: at most {n} entries per company. Please remove one first.",
        "kasten_titel": "Current scene",
        "kasten_kopf": "Scene {nr} of {n} · {von}–{bis}", "kasten_kopf_ab": "Scene {nr} of {n} · from {von}",
        "notiert": "Wish noted", "gespeichert": "Wish saved",
        "neu_gespeichert": "Now saved: “{wunsch}”. Saving your text replaces it.",
        "zurueckgenommen": "The saved wish was withdrawn.",
        "anhalten": "Something else has been saved in scene {nr} in the meantime. Have a look and then press again.",
        "vorgabe": "Brief from the concept",
        "vg_avatar": "Presenter speaks", "vg_bild": "Image {datei}", "vg_motiv": "Motif: {motiv}",
        "vg_clip": "Clip {datei}", "vg_folie": "Slide {art}", "vg_schlagwort": "Keyword: {text}",
        "reel_satz": "You change a reel in its concept and hand it to the workbench again.",
        "bild_kommt": "An image is still being generated again. Once it is in place, you can hand the video on.",
        "motiv_neu": "New image",
        "motiv_neu_satz": "Generates this image again, on this computer. The scene is then rebuilt without speaking "
                          "again.",
        "m_motiv_neu": "The image is being generated again.",
        "mo_offen": "waiting for image generation", "mo_in_arbeit": "being generated", "mo_fertig": "generated",
        "mo_gescheitert": "failed: {fehler}",
        "f_motiv_neu": "The image cannot be generated again right now.",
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


def uhr(sekunden) -> str:
    """Zeitpunkt im Video als m:ss (abgerundet wie die Anzeige des Players, 0 gilt); leer, wenn unbekannt."""
    if isinstance(sekunden, bool) or not isinstance(sekunden, (int, float)) or sekunden < 0:
        return ""
    s = int(sekunden)
    return f"{s // 60}:{s % 60:02d}"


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


def ton_neu_erlaubt(szene: dict, auftrag_stand, offen: bool) -> bool:
    """Nur Ton neu: eine fertige Szene ohne Fehler (mit Fehler gilt Nochmal versuchen), solange das Video offen ist
    und der Auftrag in TON_STAENDE steht. Waehrend die Szene neu gesprochen wird, ist sie nicht fertig: kein Knopf."""
    return offen and auftrag_stand in TON_STAENDE and szene.get("stand") == "fertig" and not szene.get("fehler")


# --- Bild neu (Migration 120): Bilder eines Reels, die aus einem Motiv entstehen ------------------------------
# pult_werk meldet beim Reel motive = {motive: [{id, abschnitt, bild, stand, fassung, motiv, fehler, erledigt}], ...}.
# Ein Bild der Vorgabe ist (Nummer des Abschnitts, Stelle): 0 das erste Bild des Abschnitts, ab 1 die weiteren.

MOTIV_STAENDE = ("offen", "in_arbeit", "fertig", "gescheitert")      # wie video_motive (120)
MOTIV_NEU_STAENDE = ("fertig", "gescheitert")                         # wie video_motiv_neu (120)


def motiv_neu_erlaubt(m: dict, auftrag_stand, offen: bool) -> bool:
    """Bild neu: ein Bild aus einem Motiv, das fertig oder gescheitert ist, solange das Video offen ist und der
    Auftrag in TON_STAENDE steht (wie video_motiv_neu). Waehrend es wartet oder entsteht, kein Knopf."""
    return offen and auftrag_stand in TON_STAENDE and m.get("stand") in MOTIV_NEU_STAENDE


def motive_karte(d: dict) -> dict[tuple[int, int], dict]:
    """Die Bildauftraege eines Reels aus dem Stand (pult_werk, Feld motive) je (abschnitt, bild). Leer bei der langen
    Form, ohne Feld oder bei kaputtem Feld; Eintraege ohne ganze Zahlen oder mit unbekanntem Stand fallen weg."""
    if not isinstance(d, dict) or d.get("reel") is not True or not isinstance(d.get("motive"), dict):
        return {}
    karte: dict[tuple[int, int], dict] = {}
    for m in _liste(d["motive"].get("motive")):
        if not isinstance(m, dict) or m.get("stand") not in MOTIV_STAENDE:
            continue
        paar = (_ganz(m.get("abschnitt")), _ganz(m.get("bild")))
        if None not in paar:
            karte.setdefault(paar, m)
    return karte


def reel_bild_kommt(d: dict) -> bool:
    """Steht beim Reel ein Bild aus (bild_kommt, dieselbe Regel wie pult_an_sales)? Gelesen aus der ganzen Liste im
    Stand, nicht aus motive_karte. Lange Form, ohne Feld oder bei kaputtem Feld: nein (die API entscheidet dann)."""
    if not isinstance(d, dict) or d.get("reel") is not True or not isinstance(d.get("motive"), dict):
        return False
    return bild_kommt(_liste(d["motive"].get("motive")))


def _mit_motiv(b: dict) -> bool:
    """Zeigt _vorgabe_bild an diesem Bild eine Motiv-Zeile? (keine Figur, keine Folie, ein Motiv-Text)"""
    return b.get("bild") not in ("avatar", "folie") and bool(_kurz(b.get("motiv")))


def _vorgabe_bilder(a: dict) -> list[tuple[int, dict]]:
    """Die Bilder eines Abschnitts der Vorgabe mit ihrer Stelle: 0 der Abschnitt selbst, ab 1 die weiteren (die Stelle
    zaehlt in der Liste, auch wenn ein Eintrag kaputt ist)."""
    return [(i, b) for i, b in enumerate((a, *_liste(a.get("weitere")))) if isinstance(b, dict)]


MOTIV_LAEUFT = ("offen", "in_arbeit")                                # das Bild wird gerade (neu) erzeugt


def motiv_szene(werk: dict, paar: tuple[int, int]) -> int | None:
    """Die Nummer der Szene, deren Vorgabe das Bild (abschnitt, bild) mit Motiv-Zeile zeigt; sonst None."""
    for s in _szenen(werk if isinstance(werk, dict) else {}):
        for a in _liste(s.get("vorgabe")):
            nr = _ganz(a.get("nr")) if isinstance(a, dict) else None
            if nr is not None and any((nr, i) == paar and _mit_motiv(b) for i, b in _vorgabe_bilder(a)):
                return s["nr"]
    return None


def motiv_entsteht(d: dict, paar: tuple[int, int]) -> bool:
    """Fuer den Weg Bild neu: entsteht das Bild (abschnitt, bild) eines offenen Reels gerade schon (offen, in_arbeit)?
    So sieht der frische Stand nach einem Doppelklick aus. Gesendet oder beendet: nein."""
    werk = d.get("werk") if isinstance(d, dict) and isinstance(d.get("werk"), dict) else {}
    gesendet = d.get("gesendet") is True or werk.get("gesendet") is True
    m = motive_karte(d).get(paar)
    return (m is not None and m.get("stand") in MOTIV_LAEUFT and not gesendet
            and d.get("stand") not in BEENDET)


def motiv_knoepfe(d: dict) -> dict[tuple[int, int], int]:
    """Wo die Seite "Bild neu" zeigt, nach dem Stand (pult_werk): (abschnitt, bild) -> Nummer der Szene, deren
    Vorgabe das Bild mit Motiv-Zeile zeigt. Nur bei einem Reel, offen (nicht gesendet, nicht beendet), Gliederung nicht
    mehr geplant (sonst lehnt video_motiv_neu ab) und motiv_neu_erlaubt. Seite und Weg nehmen dieselbe Regel."""
    werk = d.get("werk") if isinstance(d, dict) and isinstance(d.get("werk"), dict) else {}
    gesendet = d.get("gesendet") is True or werk.get("gesendet") is True
    offen = not gesendet and d.get("stand") not in BEENDET
    karte = motive_karte(d)
    if not karte or werk.get("gliederung_stand") == "geplant":
        return {}
    knoepfe: dict[tuple[int, int], int] = {}
    for s in _szenen(werk):
        for a in _liste(s.get("vorgabe")):
            nr = _ganz(a.get("nr")) if isinstance(a, dict) else None
            if nr is None:
                continue
            for i, b in _vorgabe_bilder(a):
                m = karte.get((nr, i))
                if m is not None and _mit_motiv(b) and motiv_neu_erlaubt(m, d.get("stand"), offen):
                    knoepfe.setdefault((nr, i), s["nr"])
    return knoepfe


def aussprache_eintraege(d: dict) -> dict[str, str] | None:
    """Die Liste der Firma aus dem frischen Stand (pult_werk, Feld aussprache); None, wenn die Ablage nicht
    eingerichtet ist oder die Daten das Feld nicht haben: dann gibt es keine Zeile."""
    roh = d.get("aussprache") if isinstance(d, dict) else None
    if not isinstance(roh, dict) or roh.get("eingerichtet") is not True:
        return None
    eintraege = roh.get("eintraege")
    if not isinstance(eintraege, dict):
        return {}
    return {wort: laut for wort, laut in eintraege.items() if isinstance(wort, str) and isinstance(laut, str)}


def aussprache_erlaubt(szene: dict, offen: bool) -> bool:
    """Aussprache-Zeile: an Szenen in fertig und text_ok, solange das Video offen ist (nicht gesendet, nicht
    beendet)."""
    return offen and szene.get("stand") in AUSSPRACHE_STAENDE


def aussprache_szene_erlaubt(d: dict, nr: int) -> bool:
    """Fuer die Wege der Zeile: dieselbe Regel wie auf der Seite, gegen den frischen Stand."""
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    szene = next((s for s in _szenen(werk) if s["nr"] == nr), None)
    gesendet = d.get("gesendet") is True or werk.get("gesendet") is True
    offen = not gesendet and d.get("stand") not in BEENDET
    return szene is not None and aussprache_eintraege(d) is not None and aussprache_erlaubt(szene, offen)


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
    kasten = kasten_html(k) if m == "video" and quelle and szenen else ""
    return (f'<section class="buehne"><div class="spieler">{buehne}{spur}'
            f'<p class="lauf" data-lauf hidden data-vorlage="{e(k.t(TEXTE, "lauf"))}"></p>'
            f'<p class="fehler" data-abspielfehler hidden>{e(k.t(TEXTE, "abspielfehler"))}</p></div>{kasten}</section>')


def kasten_html(k: Kontext) -> str:
    """Kasten der laufenden Szene (Brief 8), nur mit fertigem Video: eine leere Huelle mit Ueberschrift, verborgen.
    Erst das Skript zeigt sie und verschiebt den Rumpf (.kasten-rumpf) der laufenden Szene hinein; ohne Skript bleibt
    die Seite wie vorher. Die Kopfzeile sagt einen Szenenwechsel hoeflich an; das Skript schreibt sie nur beim
    Wechsel."""
    return (f'<section class="kasten" id="wb-kasten" hidden aria-labelledby="wb-kasten-titel">'
            f'<h2 id="wb-kasten-titel">{e(k.t(TEXTE, "kasten_titel"))}</h2>'
            f'<p class="kasten-kopf" aria-live="polite" data-kasten-kopf></p>'
            f'<div class="kasten-inhalt" data-kasten-inhalt></div></section>')


def kasten_kopf(k: Kontext, nr: int, n: int, start, dauer) -> str:
    """Kopfzeile im Kasten: "Szene x von n · Beginn–Ende" im Video; ohne Laenge nur der Beginn, ohne Beginn leer."""
    von = uhr(start)
    if not von:
        return ""
    gueltig = isinstance(dauer, (int, float)) and not isinstance(dauer, bool) and dauer > 0
    bis = uhr(float(start) + float(dauer)) if gueltig else ""
    return (k.t(TEXTE, "kasten_kopf", nr=nr, n=n, von=von, bis=bis) if bis
            else k.t(TEXTE, "kasten_kopf_ab", nr=nr, n=n, von=von))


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


def _vorgabe_bild(k: Kontext, b: dict) -> list[str]:
    """Zeilen zu einem Bild der Vorgabe: Figur, Folie mit Art, sonst datei (Bild oder Clip) vor motiv."""
    art = b.get("bild")
    if art == "avatar":
        return [k.t(TEXTE, "vg_avatar")]
    if art == "folie":
        folie = str(b.get("folie") or "")
        name = _wt(k, "v_" + folie) if folie in werkbank.VORLAGEN else _kurz(folie, 40)
        return [k.t(TEXTE, "vg_folie", art=name)] if name else []
    zeilen = []
    datei = _kurz(b.get("datei"))
    if datei:
        zeilen.append(k.t(TEXTE, "vg_clip" if art == "clip" else "vg_bild", datei=datei))
    motiv = _kurz(b.get("motiv"))
    if motiv:
        zeilen.append(k.t(TEXTE, "vg_motiv", motiv=motiv))
    return zeilen


def _motiv_stand_html(k: Kontext, m: dict, paar: tuple[int, int] | None) -> str:
    """Unter einem Motiv: sein Stand (mo_*), beim Scheitern mit dem Grund. paar: mit Knopf "Bild neu" (gehoert zum
    kleinen Formular wb-motiv-{abschnitt}-{bild} nach dem grossen) und dem Satz, was er tut; None ohne Knopf."""
    stand = str(m.get("stand"))
    if stand == "gescheitert":
        grund = _kurz(m.get("fehler"))
        text = k.t(TEXTE, "mo_gescheitert", fehler=grund)
        if not grund:                                   # ohne Grund nur "nicht gelungen", ohne Doppelpunkt
            text = text.rstrip(": ")
    else:
        text = k.t(TEXTE, "mo_" + stand)
    html = f'<p class="meta">{e(text)}</p>'
    if paar is not None:
        html += (f'<p><button type="submit" form="wb-motiv-{paar[0]}-{paar[1]}" class="leise">'
                 f'{e(k.t(TEXTE, "motiv_neu"))}</button></p><p class="meta">{e(k.t(TEXTE, "motiv_neu_satz"))}</p>')
    return html


def _vorgabe_html(k: Kontext, s: dict, motive: dict[tuple[int, int], dict] | None = None,
                  knoepfe: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset()) -> str:
    """Reel (Kurzform, 119): was das Konzept fuer diese Szene vorgab (vorgabe, die Abschnitte der Szene). Je Abschnitt
    ein Listenpunkt mit seinem Text (sagt), darunter seine Bilder in ihrer Reihenfolge (erstes Bild, dann weitere) und
    das Schlagwort. Alles kommt aus dem Konzept und geht gekuerzt und escaped in die Seite; ohne Vorgabe leer.
    motive (120, motive_karte): unter jeder Motiv-Zeile, zu der es einen Bildauftrag gibt, sein Stand; knoepfe: die
    Paare (abschnitt, bild) mit Knopf "Bild neu" (motiv_knoepfe). Ohne Bildauftraege wie vorher."""
    punkte = []
    for a in _liste(s.get("vorgabe")):
        if not isinstance(a, dict):
            continue
        nr = _ganz(a.get("nr"))
        teile, da = [], False
        for i, b in _vorgabe_bilder(a):
            zeilen = _vorgabe_bild(k, b)
            teile += [f'<p class="meta">{e(z)}</p>' for z in zeilen]
            da = da or bool(zeilen)
            m = (motive or {}).get((nr, i)) if nr is not None and _mit_motiv(b) else None
            if m is not None:
                teile.append(_motiv_stand_html(k, m, (nr, i) if (nr, i) in knoepfe else None))
        schlagwort = _kurz(a.get("schlagwort"))
        if schlagwort:
            teile.append(f'<p class="meta">{e(k.t(TEXTE, "vg_schlagwort", text=schlagwort))}</p>')
            da = True
        sagt = _kurz(a.get("sagt"))
        if not sagt and not da:
            continue
        punkte.append("<li>" + (f'<p class="lesetext">{e(sagt)}</p>' if sagt else "") + "".join(teile) + "</li>")
    if not punkte:
        return ""
    return f'<h3>{e(k.t(TEXTE, "vorgabe"))}</h3><ol>{"".join(punkte)}</ol>'


def _szene_kopf(k: Kontext, s: dict, beginn: str = "", notiert: bool = False, reel: bool = False) -> str:
    """beginn: m:ss der Szene im fertigen Video (nur mit Kasten), rechts im Kopf. notiert: die Marke "Wunsch
    notiert" (Brief 8b) verborgen in den Chips neben dem Knopf; das Skript zeigt sie, solange ein Feld der Szene vom
    Anfangswert abweicht. Nur mit Kasten und offenen Feldern: dort steht die Eingabe oft ausser Sicht. Unter
    derselben Bedingung, unabhaengig davon und ohne Skript sichtbar: "Wunsch gespeichert", wenn der gespeicherte
    Entwurf (wunsch_entwurf) nicht leer ist; er geht mit Verbessern ebenfalls hinaus. Sonst steht auch sie verborgen
    da, fuer einen Wunsch aus dem Chat. reel: ein Reel nimmt keinen Wunsch, darum ohne den Chip "braucht deinen
    Wunsch" (der Grund steht weiter als rote Zeile in der Szene)."""
    nr, stand = s["nr"], str(s.get("stand") or "")
    kurz = _kurz(s.get("kurz"), 160)
    kopf = k.t(TEXTE, "szene_kurz", nr=nr, kurz=kurz) if kurz else _wt(k, "szene", nr=nr)
    chips = werkbank._stand_chip(k, stand, bool(s.get("fehler")))
    if stand == "geplant" and _kurz(s.get("aufgegeben")) and not reel:
        chips += f' <span class="chip schlecht">{e(_wt(k, "braucht_wunsch"))}</span>'
    if _selbst_geaendert(s):
        chips += f' <span class="chip warn">{e(k.t(TEXTE, "selbst_chip"))}</span>'
    if notiert:
        leer = "" if str(s.get("wunsch_entwurf") or "").strip() else " hidden"
        chips += f' <span class="chip akzent" data-gespeichert{leer}>{e(k.t(TEXTE, "gespeichert"))}</span>'
        chips += f' <span class="chip warn kasten-notiert" data-notiert hidden>{e(k.t(TEXTE, "notiert"))}</span>'
    stufe = f'<span class="meta">{e(_kurz(s.get("stufe"), 120))}</span>' if _kurz(s.get("stufe")) else ""
    zeit = f'<span class="meta kasten-start">{e(beginn)}</span>' if beginn else ""
    return (f'<div class="szene-kopf"><button type="button" class="sprung" data-nr="{nr}">{e(kopf)}</button>'
            f'<span class="chips">{chips}</span>{stufe}{zeit}</div>')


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


def _ton_html(k: Kontext, s: dict) -> str:
    """Knopf Nur Ton neu mit dem Kostensatz direkt daneben; er gehoert zum kleinen Formular wb-ton-{nr}."""
    return (f'<div class="ton-neu"><button type="submit" form="wb-ton-{s["nr"]}" class="leise">'
            f'{e(k.t(TEXTE, "ton_neu"))}</button><p class="meta">{e(k.t(TEXTE, "ton_neu_satz"))}</p></div>')


def _aussprache_html(k: Kontext, s: dict, eintraege: dict[str, str]) -> str:
    """Zeile "Aussprache: [Wort] -> [so sprechen] [Merken]" und darunter die Eintraege der Firma, die im Text dieser
    Szene vorkommen, je mit Entfernen. Die Felder gehoeren zu den kleinen Formularen wb-aus-{nr} und wb-aus-weg-{nr}
    nach dem grossen (form=): Enter in einem Feld schickt nur Merken, nie Verbessern."""
    nr = s["nr"]
    wort, laut = e(k.t(TEXTE, "aus_wort")), e(k.t(TEXTE, "aus_sprechen"))
    zeile = (f'<p class="aussprache-zeile">{e(k.t(TEXTE, "aus_titel"))} '
             f'<input type="text" name="wort" form="wb-aus-{nr}" maxlength="{ton_dienst.AUSSPRACHE_WORT_MAX}" '
             f'required autocomplete="off" aria-label="{wort}" placeholder="{wort}"> &rarr; '
             f'<input type="text" name="sprechen" form="wb-aus-{nr}" maxlength="{ton_dienst.AUSSPRACHE_LAUT_MAX}" '
             f'required autocomplete="off" aria-label="{laut}" placeholder="{laut}"> '
             f'<button type="submit" form="wb-aus-{nr}" class="leise">{e(k.t(TEXTE, "aus_merken"))}</button></p>')
    treffer = ton_dienst.aussprache_treffer(str(s.get("sprechtext") or ""), eintraege)
    liste = "".join(
        f'<li><span class="wort">{e(w)}</span> &rarr; <span class="laut">{e(eintraege[w])}</span> '
        f'<button type="submit" form="wb-aus-weg-{nr}" name="wort" value="{e(w)}" class="leise">'
        f'{e(k.t(TEXTE, "aus_entfernen"))}</button></li>' for w in treffer)
    eintraege_html = f'<ul class="aussprache-liste">{liste}</ul>' if liste else ""
    return f'<div class="aussprache">{zeile}{eintraege_html}<p class="meta">{e(k.t(TEXTE, "aus_satz"))}</p></div>'


# --- Stimmwahl (Brief 9, Migration 116) ---------------------------------------------------------------------
# Auswahl "Stimme" im Kopf (ganzes Video) und an jeder Szene, mit mindestens zwei gemeldeten Namen oder, wenn am Werk
# oder an einer Szene eine Wahl gesetzt ist, auch mit weniger (Nacharbeit N1: sonst liesse sich eine ausgetragene
# Stimme nicht mehr zuruecksetzen), solange das Video offen ist und der Auftrag in TON_STAENDE steht (wie die
# SQL-Funktionen). Leer = NULL (wie Firma bzw. wie das Video). Ein gesetzter, nicht gemeldeter Name steht als
# "nicht eingetragen" in der Auswahl. Eine Aenderung spricht nichts.

STIMME_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")          # wie Migration 116


def stimmwahl_offen(d: dict) -> bool:
    """Darf die Wahl ueberhaupt geaendert werden: API mit Feld stimmwahl, Datenbank mit 116 (da), Video nicht
    gesendet oder beendet, Auftragsstand in TON_STAENDE. Zuruecksetzen braucht nur das, keine gemeldeten Namen."""
    roh = d.get("stimmwahl") if isinstance(d, dict) else None
    if not isinstance(roh, dict) or roh.get("da") is not True:
        return False
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    gesendet = d.get("gesendet") is True or werk.get("gesendet") is True
    return not gesendet and d.get("stand") not in BEENDET and d.get("stand") in TON_STAENDE


def _gemeldete_namen(d: dict) -> list[str]:
    roh = d.get("stimmwahl")
    liste = roh.get("namen") if isinstance(roh, dict) else None
    if not isinstance(liste, list):
        return []
    return list(dict.fromkeys(n for n in liste if isinstance(n, str) and STIMME_NAME.fullmatch(n)))


def _wahl_gesetzt(d: dict) -> bool:
    """Steht am Werk oder an einer Szene eine Wahl (gemeldet oder nicht)?"""
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    return werk_wahl(d) is not None or any(
        isinstance(s.get("stimme_wahl"), str) and STIMME_NAME.fullmatch(s["stimme_wahl"]) for s in _szenen(werk))


def stimmen_auswahl(d: dict) -> list[str] | None:
    """Die gemeldeten Namen fuer die Auswahl (aus pult_werk, Feld stimmwahl), wenn die Seite sie zeigt; sonst None:
    alte API ohne Feld, Datenbank ohne 116 (da false), Video gesendet oder beendet, anderer Auftragsstand, oder
    hoechstens ein Name und nirgends eine Wahl. Mit gesetzter Wahl auch eine kurze oder leere Liste (N1)."""
    if not isinstance(d, dict) or not stimmwahl_offen(d):
        return None
    namen = _gemeldete_namen(d)
    if len(namen) < 2 and not _wahl_gesetzt(d):
        return None
    return namen


def werk_wahl(d: dict) -> str | None:
    roh = d.get("stimmwahl") if isinstance(d, dict) else None
    wahl = roh.get("werk") if isinstance(roh, dict) else None
    return wahl if isinstance(wahl, str) and STIMME_NAME.fullmatch(wahl) else None


def stimme_marke(werk: dict, wahl) -> str:
    """Fuer die Auswahl im Kopf: die Wahl des Werks, die die Seite zeigte."""
    return _marke("stimme", werk.get("auftrag"), wahl)


def _stimme_optionen(namen: list[str], gewaehlt, leer: str, fremd: str) -> str:
    """Leer, die gemeldeten Namen und, falls gesetzt, aber nicht gemeldet, die Wahl mit dem Zusatz fremd (N1)."""
    gewaehlt = gewaehlt if isinstance(gewaehlt, str) and STIMME_NAME.fullmatch(gewaehlt) else None
    teile = [f'<option value=""{" selected" if gewaehlt is None else ""}>{e(leer)}</option>']
    for n in namen:
        teile.append(f'<option value="{e(n)}"{" selected" if n == gewaehlt else ""}>{e(n)}</option>')
    if gewaehlt is not None and gewaehlt not in namen:
        teile.append(f'<option value="{e(gewaehlt)}" selected>{e(gewaehlt)} ({e(fremd)})</option>')
    return "".join(teile)


def stimme_kopf_html(k: Kontext, aid: str, werk: dict, namen: list[str], wahl: str | None) -> str:
    """Eigenes Formular im Kopf der Seite (vor dem grossen Formular)."""
    return (f'<form id="wb-stimme" class="stimme-wahl" method="post" action="{SEITE}/{aid}/stimme">'
            f'{werkbank._csrf()}<input type="hidden" name="v" value="{e(stimme_marke(werk, wahl))}">'
            f'<label>{e(k.t(TEXTE, "stimme"))} <select name="name">'
            f'{_stimme_optionen(namen, wahl, k.t(TEXTE, "stimme_wie_firma"), k.t(TEXTE, "stimme_nicht_eingetragen"))}'
            f'</select></label> '
            f'<button type="submit" class="leise">{e(k.t(TEXTE, "stimme_uebernehmen"))}</button></form>')


def _stimme_szene_html(k: Kontext, s: dict, namen: list[str], werk_gewaehlt: bool) -> str:
    """Auswahl an der Szene; gehoert zum kleinen Formular wb-stimme-{nr} nach dem grossen (form=). Darunter der Satz,
    dass die neue Stimme erst beim naechsten Sprechen gilt."""
    nr = s["nr"]
    leer = k.t(TEXTE, "stimme_wie_video" if werk_gewaehlt else "stimme_wie_firma")
    return (f'<div class="stimme-szene"><label>{e(k.t(TEXTE, "stimme"))} '
            f'<select name="name" form="wb-stimme-{nr}">'
            f'{_stimme_optionen(namen, s.get("stimme_wahl"), leer, k.t(TEXTE, "stimme_nicht_eingetragen"))}'
            f'</select></label> <button type="submit" form="wb-stimme-{nr}" class="leise">'
            f'{e(k.t(TEXTE, "stimme_uebernehmen"))}</button><p class="meta">{e(k.t(TEXTE, "stimme_satz"))}</p></div>')


def stimmen_gemischt(werk: dict) -> int:
    """Wie viele verschiedene Stimmen haben die fertigen Szenen gesprochen (Feld stimme, gemeldet vom Arbeiter)."""
    return len({s.get("stimme") for s in _szenen(werk)
                if s.get("stand") == "fertig" and isinstance(s.get("stimme"), str) and s.get("stimme")})


_STIMME_FEHLT = re.compile(r"stimme_(\d{4})_(\d{2})_(\d{2})_([a-z0-9_]{1,32})")
_STIMME_FEHLT_SATZ = re.compile("Die Stimme \u201a([a-z0-9][a-z0-9_-]{0,31})\u2018 ist am Sprech-Rechner nicht "
                                "eingetragen\\. Die Szene wartet\\.")


def stimmen_fehlen_heute(d: dict) -> list[str]:
    """Der Arbeiter meldet eine gewaehlte, am Sprech-Rechner nicht eingetragene Stimme als Hinweis
    stimme_<JJJJ_MM_TT>_<name mit _> mit dem Satz aus SATZ_STIMME. Gilt nur am selben Tag. Der Name kommt aus dem Satz,
    nur wenn er dem Muster folgt und zum Schluessel passt; gezeigt wird der eigene Satz der Seite."""
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    heute, namen = _heute(), []
    for h in _liste(zaehler.get("hinweise")):
        if not isinstance(h, dict):
            continue
        treffer = _STIMME_FEHLT.fullmatch(str(h.get("key") or ""))
        satz = _STIMME_FEHLT_SATZ.fullmatch(str(h.get("satz") or ""))
        if (treffer and satz and (int(treffer[1]), int(treffer[2]), int(treffer[3])) == (heute.year, heute.month,
                                                                                         heute.day)
                and satz[1].replace("-", "_") == treffer[4] and satz[1] not in namen):
            namen.append(satz[1])
    return namen


def _wunsch_html(k: Kontext, s: dict) -> str:
    """Wunschfeld der Szene, vorbelegt mit dem gespeicherten Entwurf (wunsch_entwurf, Migration 112). Darunter der
    verborgene Platz, an dem das Skript einen inzwischen gespeicherten Wunsch zeigt, statt Getipptes zu ersetzen."""
    return (f'<label class="wunsch">{e(k.t(TEXTE, "wunsch_feld", n=WUNSCH_MAX))} <textarea name="w-{s["nr"]}" '
            f'maxlength="{WUNSCH_MAX}" rows="2">{e(str(s.get("wunsch_entwurf") or ""))}</textarea></label>'
            f'<p class="meta neu-gespeichert" data-neu-gespeichert="{e(k.t(TEXTE, "neu_gespeichert"))}" '
            f'data-zurueckgenommen="{e(k.t(TEXTE, "zurueckgenommen"))}" hidden></p>')


def szene_html(k: Kontext, s: dict, kennung: str | None, m: str, start: float | None, offen: bool,
               meldung: str = "", quelle: str = "", ton: bool = False,
               aussprache: dict[str, str] | None = None, kasten: str = "",
               stimme: tuple[list[str], bool] | None = None, reel: bool = False,
               motive: dict[tuple[int, int], dict] | None = None,
               motiv_knoepfe: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset()) -> str:
    """meldung: Rueckmeldung eines Einzel-Formulars dieser Szene (?s=nr), oben in der Szene statt oben auf der Seite.
    quelle: signierte Adresse des Clips (quellen), leer ohne Clip. offen: das Video laesst sich noch aendern (nicht
    gesendet); sonst nur lesen, ohne Felder und Knoepfe. ton: der Knopf Nur Ton neu (ton_neu_erlaubt).
    aussprache: die Liste der Firma; mit ihr die Aussprache-Zeile (aussprache_erlaubt), None = keine Zeile.
    stimme: (Namen, Werk hat eine Wahl) fuer die Auswahl an der Szene (Brief 9), None = keine Auswahl.
    kasten: Kopfzeile fuer den Kasten (kasten_kopf), nur mit fertigem Video. Dann steht alles nach dem Kopf in einem
    Rumpf (.kasten-rumpf, letztes Kind des li), den das Skript in den Kasten verschiebt; ohne bleibt das li wie
    vorher. reel: ein Reel (Kurzform) wird nicht Szene fuer Szene geaendert; vor den Details steht die Vorgabe des
    Konzepts, und es gibt weder Wunsch noch eigenen Text noch die Marken f-, v-, ws- des grossen Formulars (und damit
    auch keine Marke "Wunsch notiert" im Kopf). motive, motiv_knoepfe: nur beim Reel, Stand der Bilder aus Motiven
    und die Paare mit Knopf "Bild neu" (_vorgabe_html)."""
    nr = s["nr"]
    kopf = [f'<p class="meldung">{e(meldung)}</p>'] if meldung else []
    kopf.append(_szene_kopf(k, s, uhr(start) if kasten else "", bool(kasten) and offen and not reel, reel))
    teile = []
    if _selbst_geaendert(s):
        teile.append(f'<p class="meta vermerk">{e(k.t(TEXTE, "selbst_satz"))}</p>')
    if s.get("fehler"):
        knopf = (f'<button type="submit" form="wb-nochmal-{nr}" class="leise">{e(_wt(k, "nochmal_versuchen"))}'
                 f'</button>') if offen else ""
        teile.append(f'<div class="erzeugen-fehler"><p class="fehler">'
                     f'{e(_wt(k, "erzeugen_fehler", text=_kurz(s.get("fehler"))))}</p>{knopf}</div>')
    if s.get("stand") == "geplant" and _kurz(s.get("aufgegeben")):
        teile.append(f'<p class="fehler">{e(_kurz(s.get("aufgegeben")))}</p>')
    sprech = str(s.get("sprechtext") or "").strip()
    teile.append(f'<p class="lesetext">{e(sprech)}</p>' if sprech else f'<p class="meta">{e(_wt(k, "kein_text"))}</p>')
    teile.append(_clip_zeile(k, s, quelle, m))
    if ton:
        teile.append(_ton_html(k, s))
    if stimme is not None and offen:            # direkt neben Nur Ton neu: die neue Stimme gilt beim naechsten Sprechen
        teile.append(_stimme_szene_html(k, s, stimme[0], stimme[1]))
    if aussprache is not None and aussprache_erlaubt(s, offen):
        teile.append(_aussprache_html(k, s, aussprache))
    if reel:
        teile.append(_vorgabe_html(k, s, motive, motiv_knoepfe))
    teile.append(_mehr_html(k, s))
    if offen and not reel:
        teile.append(_wunsch_html(k, s))
        if selbst_erlaubt(s):
            teile.append(_selbst_html(k, s))
        fassung = _ganz(s.get("fassung"))
        teile.append(f'<input type="hidden" name="f-{nr}" value="{"" if fassung is None else fassung}">'
                     f'<input type="hidden" name="v-{nr}" value="{e(szene_marke(s, kennung))}">'
                     f'<input type="hidden" name="ws-{nr}" value="{e(text_marke(s.get("wunsch_entwurf")))}">')
    rumpf = "".join(teile)
    if kasten:
        rumpf = f'<div class="kasten-rumpf" data-nr="{nr}">{rumpf}</div>'
    zusatz = f' data-kasten="{e(kasten)}"' if kasten else ""
    return (f'<li class="szene" id="szene-{nr}" data-nr="{nr}" data-start="{_sek(start, True)}" '
            f'data-dauer="{_sek(s.get("dauer_s"))}" data-src="{e(quelle)}"{zusatz}>{"".join(kopf)}{rumpf}</li>')


def gliederung_abschnitt(k: Kontext, werk: dict) -> str:
    """Erster Abschnitt der Liste, nur lesen (ein Wunsch an die Gliederung geht ueber Ganz neu ab Gliederung).
    Offen, wenn sie aufgegeben wurde: dann steht der Grund darin."""
    stand = werk.get("gliederung_stand")
    grund = _kurz(werk.get("gliederung_aufgegeben")) if stand == "geplant" else ""
    inhalt = werkbank.gliederung_html(k, werk) + (f'<p class="fehler">{e(grund)}</p>' if grund else "")
    if not inhalt:
        return ""
    chip = werkbank._stand_chip(k, str(stand or ""))
    offen = " open" if grund else ""
    return (f'<details class="gliederung" id="gliederung"{offen}><summary>{e(k.t(TEXTE, "k_gliederung"))} {chip}'
            f'</summary>{inhalt}</details>')


def fertig_erlaubt(d: dict, werk: dict, gesendet: bool) -> int | None:
    """Fertig, an Sales: nur mit aktuellem Rohvideo (alle Szenen fertig, nicht veraltet, Fassung > 0), solange der
    Auftrag in der Werkbank steht und nicht gesendet ist; beim Reel nicht, solange ein Bild aussteht
    (reel_bild_kommt). -> die Fassung des Rohvideos, sonst None."""
    fassung = _ganz(werk.get("video_fassung"))
    if (gesendet or d.get("stand") != AN_SALES_STAND or werk.get("alle_fertig") is not True
            or werk.get("video_veraltet") is True or fassung is None or fassung <= 0 or reel_bild_kommt(d)):
        return None
    return fassung


def fuss_html(k: Kontext, aid: str, fertig: bool) -> str:
    """Knoepfe des grossen Formulars. "Wuensche speichern" steht im HTML zuerst: Enter in einem Feld loest den ersten
    Absendeknopf aus, und das darf nie Verbessern sein. Sichtbar vorn steht Verbessern (CSS order). Fertig, an Sales
    gehoert zum eigenen Formular wb-an-sales (form=)."""
    an_sales = (f'<button type="submit" form="wb-an-sales">{e(k.t(TEXTE, "fertig_an_sales"))}</button>'
                if fertig else "")
    return (f'<div class="abgabe-fuss"><div class="knoepfe">'
            f'<button type="submit" formaction="{SEITE}/{aid}/wuensche" class="leise">'
            f'{e(k.t(TEXTE, "wuensche_speichern"))}</button>'
            f'<button type="submit" name="weg" value="verbessern">{e(k.t(TEXTE, "verbessern"))}</button>{an_sales}'
            f'</div><p class="meta anhalten" role="status" data-anhalten="{e(k.t(TEXTE, "anhalten"))}" hidden></p>'
            f'<p class="meta">{e(k.t(TEXTE, "verbessern_hinweis"))}</p></div>')


def reel_fuss_html(k: Kontext, fertig: bool) -> str:
    """Fuss eines offenen Reels statt der Knoepfe des grossen Formulars: wenn erlaubt, Fertig, an Sales (gehoert zum
    eigenen Formular wb-an-sales, form=), sonst nichts. Der Satz, dass ein Reel im Konzept geaendert wird (reel_satz),
    steht einmal oben als Hinweis der Seite (seite_bauen), nicht noch einmal hier."""
    return (f'<p><button type="submit" form="wb-an-sales">{e(k.t(TEXTE, "fertig_an_sales"))}</button></p>'
            if fertig else "")


def ganz_neu_html(k: Kontext, aid: str) -> str:
    """Eigenes Formular nach dem grossen: Wunsch an das ganze Video, dann eine Rueckfrage (werkbank_abgabe)."""
    return (f'<section class="ganz-neu"><form id="wb-ganz-neu" method="post" action="{SEITE}/{aid}/ganz-neu" '
            f'autocomplete="off">{werkbank._csrf()}<label class="wunsch">'
            f'{e(k.t(TEXTE, "ganz_neu_feld", n=WUNSCH_MAX))} <textarea name="w-neu" maxlength="{WUNSCH_MAX}" '
            f'rows="3"></textarea></label><p class="meta">{e(k.t(TEXTE, "ganz_neu_hinweis"))}</p>'
            f'<p><button type="submit" class="leise">{e(k.t(TEXTE, "ganz_neu"))}</button></p></form></section>')


def _fertig_html(k: Kontext, werk: dict, zeile: dict | None, offen: bool) -> str:
    teile = [werkbank._video_html(k, werk, zeile)]
    fehler = _kurz(werk.get("video_fehler"))
    if fehler and werk.get("alle_fertig") is True:
        teile.append(f'<p class="fehler">{e(fehler)}</p>')
        if offen:
            teile.append(f'<p><button type="submit" form="wb-neu-bauen">{e(_wt(k, "neu_bauen"))}</button></p>')
    inhalt = "".join(teile)
    return f'<section class="fertig-video">{inhalt}</section>' if inhalt else ""


def _kleine_formulare(aid: str, szenen: list[dict], werk: dict, kennungen: dict, fertig: int | None,
                      ton: set[int] | frozenset[int] = frozenset(),
                      aus: set[int] | frozenset[int] = frozenset(),
                      stimme: set[int] | frozenset[int] = frozenset(),
                      motiv: set[tuple[int, int]] | frozenset[tuple[int, int]] = frozenset()) -> str:
    """Nochmal versuchen, Nur Ton neu, Aussprache, Neu zusammenfuegen und Fertig an Sales: eigene Formulare NACH dem
    grossen (keine verschachtelten). Die Szenen-Formulare tragen die Marke dessen, was die Seite zeigte (v); der Weg
    prueft sie gegen den frischen Stand. Fertig an Sales traegt die Fassung des gezeigten Rohvideos (die API prueft
    sie). ton: die Szenen mit Knopf Nur Ton neu; aus: die Szenen mit Aussprache-Zeile; stimme: die Szenen mit
    Stimmwahl (Brief 9); motiv: die Paare (abschnitt, bild) mit Knopf Bild neu (120), je ein Formular mit der Marke
    des Videos (video_marke); im Weg stehen nur ganze Zahlen."""
    marke = werkbank._csrf()

    def klein(s: dict, weg: str, art: str) -> str:
        return (f'<form id="wb-{art}-{s["nr"]}" method="post" action="{SEITE}/{aid}/szene/{s["nr"]}/{weg}">'
                f'{marke}<input type="hidden" name="v" value="{e(szene_marke(s, kennungen.get(str(s["nr"]))))}">'
                f'</form>')
    teile = [klein(s, "nochmal", "nochmal") for s in szenen if s.get("fehler")]
    teile += [klein(s, "ton-neu", "ton") for s in szenen if s["nr"] in ton]
    for s in szenen:
        if s["nr"] in aus:
            teile += [klein(s, "aussprache", "aus"), klein(s, "aussprache-weg", "aus-weg")]
    teile += [klein(s, "stimme", "stimme") for s in szenen if s["nr"] in stimme]
    for a, b in sorted(p for p in motiv if _ganz(p[0]) is not None and _ganz(p[1]) is not None):
        teile.append(f'<form id="wb-motiv-{a}-{b}" method="post" action="{SEITE}/{aid}/motiv/{a}/{b}/neu">{marke}'
                     f'<input type="hidden" name="v" value="{e(video_marke(werk))}"></form>')
    if _kurz(werk.get("video_fehler")) and werk.get("alle_fertig") is True:
        teile.append(f'<form id="wb-neu-bauen" method="post" action="{SEITE}/{aid}/neu-bauen">{marke}'
                     f'<input type="hidden" name="v" value="{e(video_marke(werk))}"></form>')
    if fertig is not None:
        teile.append(f'<form id="wb-an-sales" method="post" action="{SEITE}/{aid}/an-sales">{marke}'
                     f'<input type="hidden" name="fassung" value="{fertig}"></form>')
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


def deckel_erreicht(d: dict, werk: dict) -> bool:
    """Der Arbeiter vermerkt die verbrauchten Modell-Aufrufe als Hinweis des Werks (werkbank.hinweise) mit dem
    Schluessel deckel_f{gliederung_fassung}_b{aufrufe_basis}: nur der Schluessel der laufenden Fassung zaehlt."""
    fassung, basis = _ganz(werk.get("gliederung_fassung")), _ganz(werk.get("aufrufe_basis"))
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    if fassung is None or basis is None:
        return False
    schluessel = f"deckel_f{fassung}_b{basis}"
    return any(isinstance(h, dict) and h.get("key") == schluessel for h in _liste(zaehler.get("hinweise")))


_TAGESGRENZE = re.compile(r"elevenlabs_tag_(\d{4})_(\d{2})_(\d{2})_g(\d{1,6})")


def _heute() -> date:
    return date.today()


def tagesgrenze_heute(d: dict) -> int | None:
    """Der Arbeiter meldet die Tagesgrenze fuers Sprechen als Hinweis elevenlabs_tag_<JJJJ_MM_TT>_g<Grenze>
    (Brief 5). Gilt nur am selben Tag; Rueckgabe die Grenze aus dem Schluessel, sonst None. Der gespeicherte Satz
    wird nie gezeigt."""
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    heute = _heute()
    for h in _liste(zaehler.get("hinweise")):
        treffer = _TAGESGRENZE.fullmatch(str(h.get("key") or "")) if isinstance(h, dict) else None
        if treffer and (int(treffer[1]), int(treffer[2]), int(treffer[3])) == (heute.year, heute.month, heute.day):
            return int(treffer[4])
    return None


_ZAEHLER_KAPUTT = re.compile(r"elevenlabs_zaehler_(\d{4})_(\d{2})_(\d{2})")


def zaehler_kaputt_heute(d: dict) -> bool:
    """Der Arbeiter meldet einen Zaehler fuers Sprechen, der nicht lesbar oder schreibbar ist, als Hinweis
    elevenlabs_zaehler_<JJJJ_MM_TT> (Brief 5b), nur wenn eine Szene wartet. Gilt wie die Tagesgrenze nur am selben
    Tag; der gespeicherte Satz wird nie gezeigt."""
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    heute = _heute()
    for h in _liste(zaehler.get("hinweise")):
        treffer = _ZAEHLER_KAPUTT.fullmatch(str(h.get("key") or "")) if isinstance(h, dict) else None
        if treffer and (int(treffer[1]), int(treffer[2]), int(treffer[3])) == (heute.year, heute.month, heute.day):
            return True
    return False


_NUR_LOKAL = re.compile(r"stimme_nur_lokal_(\d{4})_(\d{2})_(\d{2})")
_SETUP_NICHT_LESBAR = re.compile(r"setup_nicht_lesbar_(\d{4})_(\d{2})_(\d{2})")
_KONTO_STIMME = re.compile(r"stimme_konto_(\d{4})_(\d{2})_(\d{2})_[a-z0-9]{1,24}")
# Figur einer Person und Lippen-Bewegung (Plan 2026-12-24-avatar-lippen): das Video wartet ...
_LIPPEN_WARTET = re.compile(r"lippen_wartet_(\d{4})_(\d{2})_(\d{2})")
_PERSON_NICHT_BEREIT = re.compile(r"person_nicht_bereit_(\d{4})_(\d{2})_(\d{2})")
# ... oder eine Szene entstand ohne Lippen-Bewegung oder ohne Figur
_LIPPEN_AUSGEFALLEN = re.compile(r"lippen_ausgefallen_(\d{4})_(\d{2})_(\d{2})")
_LIPPEN_GEKAPPT = re.compile(r"lippen_gekappt_(\d{4})_(\d{2})_(\d{2})")
_FIGUR_NICHT_BEREIT = re.compile(r"figur_nicht_bereit_(\d{4})_(\d{2})_(\d{2})")
# Video-Setup-Anschluss: mit Schalter und nie zugeteilten Ordnern wartet das Werk vor Texten und Sprechen
_ORDNER_NICHT_ZUGETEILT = re.compile(r"ordner_nicht_zugeteilt_(\d{4})_(\d{2})_(\d{2})")
# ... und mit WERKBANK_FIGUR_FEHLT=warten wartet es, wenn sich die Bildfigur der Marke nicht holen liess
_FIGUR_FEHLT = re.compile(r"figur_fehlt_(\d{4})_(\d{2})_(\d{2})")
_TAG_HINWEISE = (_NUR_LOKAL, _SETUP_NICHT_LESBAR, _KONTO_STIMME,     # gelten nur am Tag aus dem Schluessel
                 _LIPPEN_WARTET, _PERSON_NICHT_BEREIT, _LIPPEN_AUSGEFALLEN, _LIPPEN_GEKAPPT, _FIGUR_NICHT_BEREIT,
                 _ORDNER_NICHT_ZUGETEILT, _FIGUR_FEHLT)
_WARTEN_HINWEISE = (_SETUP_NICHT_LESBAR, _KONTO_STIMME,               # dazu nur, solange eine Szene wartet
                    _LIPPEN_WARTET, _PERSON_NICHT_BEREIT, _FIGUR_FEHLT)
# Das Video der Fassung n zeigt eine Person, deren Einwilligung widerrufen ist oder sich nicht pruefen liess
_PERSON_IM_VIDEO = re.compile(r"person_(?:widerrufen|ungeprueft)_f([0-9]{1,9})")
SZENE_WARTET = ("text_ok", "wird_erzeugt")      # Staende, aus denen der Arbeiter eine Szene zum Sprechen nimmt
TEXT_ODER_TON = ("geplant",) + SZENE_WARTET     # dazu der Stand, in dem eine Szene ihren Text bekommt
_MOTIV_HINWEIS = re.compile(r"motiv_(?:neu|fehlt)_([0-9a-f]{8})_f([0-9]{1,9})")
KURZFORM_HINWEIS = "kurzform_"
BILDER_FEHLEN_HINWEIS = "kurzform_bilder_fehlen"
DATENBANK_HINWEIS = "kurzform_datenbank"
MOTIVE_DATENBANK_HINWEIS = "kurzform_motive_datenbank"


def _motiv_hinweis_gilt(karte: dict[tuple[int, int], dict], id8: str, fassung: int) -> bool:
    """motiv_(neu|fehlt)_<id8>_f<n> gilt, solange das Motiv mit dieser Kennung im Stand noch auf Fassung n steht.
    Steht es nur noch auf hoeheren Fassungen (Bild neu noch einmal), ist der Hinweis vorbei. Ohne Stand oder ohne
    das Motiv darin: wie gespeichert."""
    fassungen = [_ganz(m.get("fassung")) for m in karte.values()
                 if str(m.get("id") or "")[:8].lower() == id8]
    fassungen = [f for f in fassungen if f is not None]
    return not fassungen or any(f <= fassung for f in fassungen)


def gespeicherte_hinweise(d: dict) -> list[str]:
    """Hinweise, deren gespeicherten Satz die Seite zeigt (Schlusswelle Plan B): der Arbeiter meldet sie als Hinweis
    des Werks (werkbank.hinweise), die Seite hat keinen eigenen Satz dafuer. Gezeigt, solange sie gelten:

    - kurzform_* (Bestellen, Bilderzeugung, Laenge) wie gespeichert; kurzform_bilder_fehlen nur, solange im Stand der
      Bildauftraege (motive_karte) ein Bild nicht fertig ist; kurzform_datenbank nur, solange das Werk keine Szenen
      hat (danach hat die Datenbank das Reel angenommen); kurzform_motive_datenbank nur, solange im Stand ein Motiv
      nicht erledigt ist. Ohne Stand der Bildauftraege wie gespeichert.
    - motiv_neu_<8 hex>_f<n> (Bild neu nicht gelungen) und motiv_fehlt_<8 hex>_f<n> (Bild kommt nie): solange das
      Motiv im Stand noch auf Fassung n steht (_motiv_hinweis_gilt).
    - stimme_nur_lokal_<JJJJ_MM_TT>: nur am selben Tag.
    - setup_nicht_lesbar_<JJJJ_MM_TT> (Video-Einstellungen der Marke nicht lesbar, das Video wartet) und
      stimme_konto_<JJJJ_MM_TT>_<kennung, 1 bis 24 Zeichen a-z0-9> (die fuer die Marke gewaehlte Stimme kennt der
      Sprech-Rechner nicht, das Video wartet): nur am selben Tag und nur, solange eine Szene des Werks in text_ok
      oder wird_erzeugt steht (SZENE_WARTET). Sonst ist die Ursache weg (ein einzelner Fehlschlag, eine andere Stimme
      an der Marke) oder das Video hat nichts mehr zu sprechen.
    - Figur einer Person und Lippen-Bewegung: lippen_wartet_<JJJJ_MM_TT> und person_nicht_bereit_<JJJJ_MM_TT> (das
      Video wartet) wie setup_nicht_lesbar; lippen_ausgefallen_, lippen_gekappt_ und figur_nicht_bereit_<JJJJ_MM_TT>
      (eine Szene ohne Lippen-Bewegung oder ohne Figur) wie stimme_nur_lokal, nur am selben Tag. figur_fehlt_<JJJJ_MM_TT>
      (mit WERKBANK_FIGUR_FEHLT=warten wartet das Video auf die Bildfigur der Marke) wie setup_nicht_lesbar.
    - ordner_nicht_zugeteilt_<JJJJ_MM_TT> (mit Schalter und nie zugeteilten Ordnern wartet das Werk vor Texten und
      Sprechen): nur am selben Tag und nur, solange das Werk noch Texte oder Ton braucht (eine Szene in geplant,
      text_ok oder wird_erzeugt, TEXT_ODER_TON, oder noch keine Szene).
    - person_widerrufen_f<n> und person_ungeprueft_f<n> (das Video zeigt eine Person, deren Einwilligung widerrufen
      ist oder sich nicht pruefen liess): solange das Video des Werks die Fassung n ist (video_fassung), also ab der
      Meldung dieses Videos bis zu einem neuen.

    Jeder Satz einmal, gekuerzt wie die API ihn annimmt, in der Reihenfolge der Ablage; escaped wird beim Einsetzen."""
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    heute, saetze = _heute(), []
    karte = motive_karte(d)
    fehlen_gilt = not karte or any(m.get("stand") != "fertig" for m in karte.values())
    motive_db_gilt = not karte or any(m.get("erledigt") is not True for m in karte.values())
    szene_wartet = any(s.get("stand") in SZENE_WARTET for s in _szenen(werk))
    # noch Texte oder Ton zu machen (oder noch keine Szene, wie ein Reel vor der Kurzform)
    text_oder_ton = not _szenen(werk) or any(s.get("stand") in TEXT_ODER_TON for s in _szenen(werk))
    for h in _liste(zaehler.get("hinweise")):
        if not isinstance(h, dict):
            continue
        key, satz = str(h.get("key") or ""), _kurz(h.get("satz"))
        if not satz or satz in saetze:
            continue
        motiv = _MOTIV_HINWEIS.fullmatch(key)
        person = _PERSON_IM_VIDEO.fullmatch(key)
        if key == BILDER_FEHLEN_HINWEIS:
            gilt = fehlen_gilt
        elif key == DATENBANK_HINWEIS:
            gilt = not _szenen(werk)
        elif key == MOTIVE_DATENBANK_HINWEIS:
            gilt = motive_db_gilt
        elif key.startswith(KURZFORM_HINWEIS):
            gilt = True
        elif motiv:
            gilt = _motiv_hinweis_gilt(karte, motiv[1], int(motiv[2]))
        elif person:
            gilt = _ganz(werk.get("video_fassung")) == int(person[1])
        else:
            tag = next((t for t in (m.fullmatch(key) for m in _TAG_HINWEISE) if t), None)
            gilt = bool(tag) and (int(tag[1]), int(tag[2]), int(tag[3])) == (heute.year, heute.month, heute.day)
            if gilt and tag.re in _WARTEN_HINWEISE:
                gilt = szene_wartet
            elif gilt and tag.re is _ORDNER_NICHT_ZUGETEILT:
                gilt = text_oder_ton
        if gilt:
            saetze.append(satz)
    return saetze


# --- Seite und Umleitung -----------------------------------------------------------------------------

MELDUNGEN = ("wuensche", "ganz_neu", "an_sales", "ton_neu", "ton_laeuft", "aussprache", "aussprache_weg", "stimme",
             "motiv_neu")


def meldung_schluessel(m: str, n: int) -> str:
    """Schluessel der Rueckmeldung mit Zahl (verbessern): eine Szene in der Einzahl, keine neutral."""
    if m == "verbessern":
        return "m_verbessern_keine" if n == 0 else "m_verbessern_eins" if n == 1 else "m_verbessern"
    return "m_" + m


def _meldung_zahl(k: Kontext) -> int | None:
    """?n= zu ?m=verbessern (nur Ziffern, hoechstens drei); sonst None."""
    m, n = k.request.query_params.get("m", ""), k.request.query_params.get("n", "")
    return int(n) if m == "verbessern" and _ZAHL.fullmatch(n) else None


def meldung_text(k: Kontext) -> str:
    """Rueckmeldung nach einem POST (?m=...): Verbessern mit Zahl (?n=), die Wege der Seite, sonst die bekannten
    Meldungen der Werkbank; alles andere zeigt nichts."""
    m, n = k.request.query_params.get("m", ""), _meldung_zahl(k)
    if m == "verbessern":
        return k.t(TEXTE, meldung_schluessel(m, n), n=n) if n is not None else ""
    if m == "an_sales":
        return k.t(TEXTE, "an_sales")
    if m in MELDUNGEN:
        return k.t(TEXTE, "m_" + m)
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


def _hinweise(k: Kontext, d: dict, werk: dict, gesendet: bool, meldung_m: str) -> list[str]:
    """Saetze unter der Leiste: gesendet (dann nichts sonst), bei Sales, kein Kanal, Deckel, Tagesgrenze, Zaehler,
    fehlende Stimme, gespeicherte Saetze des Arbeiters (gespeicherte_hinweise), gemischte Stimmen, Uebergaenge."""
    if gesendet:
        return [f'<p class="hinweis">{e(k.t(TEXTE, "gesendet"))}</p>']
    teile = []
    if d.get("stand") in BEI_SALES and meldung_m != "an_sales":     # die Meldung sagt dasselbe schon
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "an_sales"))}</p>')
    kein_kanal = d.get("kein_kanal")
    if isinstance(kein_kanal, str) and kein_kanal.strip():
        teile.append(f'<p class="hinweis">{e(kein_kanal.strip())}</p>')
    if deckel_erreicht(d, werk):
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "deckel"))}</p>')
    grenze = tagesgrenze_heute(d)
    if grenze is not None:
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "tagesgrenze", n=grenze))}</p>')
    if zaehler_kaputt_heute(d):
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "zaehler_kaputt"))}</p>')
    for name in stimmen_fehlen_heute(d):                 # Brief 9: gewaehlte Stimme am Sprech-Rechner nicht eingetragen
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "stimme_fehlt", name=name))}</p>')
    for satz in gespeicherte_hinweise(d):                # Reel-Weg, nur lokal, Stimme, Figur: Satz des Arbeiters
        teile.append(f'<p class="hinweis">{e(satz)}</p>')
    # Bild neu (120): solange ein Bild aussteht, geht das Reel nicht an Sales (fertig_erlaubt, pult_an_sales). Nur
    # solange das Video offen ist und die Gliederung steht; waehrend der ersten Gliederung gibt es kein Video.
    if (d.get("stand") not in BEENDET and werk.get("gliederung_stand") != "geplant" and reel_bild_kommt(d)):
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "bild_kommt"))}</p>')
    gemischt = stimmen_gemischt(werk)
    if gemischt >= 2:
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "stimmen_gemischt", n=gemischt))}</p>')
    zaehler = d.get("werkbank") if isinstance(d.get("werkbank"), dict) else {}
    hf = _ganz(zaehler.get("hf_wartet"))
    if hf and hf > 0:
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "ue_wartet", n=hf))}</p>')
    return teile


async def seite_bauen(k: Kontext) -> tuple[str, str]:
    k.hinweis = k.t(TEXTE, "hinweis")
    k.chat = {"bereich": "werkbank"}       # Bezug fuer die Chat-Leiste (huelle.seite); unbekanntes Video: nur Bereich
    aid = werkbank._aid(k.request, k.sprache)
    firma = str(k.firma)
    d = await run_in_threadpool(daten.werk, firma, aid)
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    zeile = next((w for w in await run_in_threadpool(daten.werke, firma) if str(w.get("id")) == aid), None)
    kennungen = d.get("kennungen") if isinstance(d.get("kennungen"), dict) else {}
    szenen = _szenen(werk)
    roh = modus(werk, zeile)
    video, clips = quellen(k, szenen, zeile, roh)
    m = gezeigt(roh, video, clips)
    starts = zeitplan(szenen, werk.get("hf_uebergaenge")) if m == "video" else {}
    gesendet = d.get("gesendet") is True or werk.get("gesendet") is True     # danach nur noch lesen
    if gesendet:
        k.hinweis = k.t(TEXTE, "hinweis_gesendet")
    offen = not gesendet and d.get("stand") not in BEENDET
    reel = d.get("reel") is True          # Kurzform (119): nur im Konzept zu aendern, kein grosses Formular
    if reel and not gesendet:              # auch beendet: oben der Satz des Reels statt "Wunsch ..., Verbessern"
        k.hinweis = k.t(TEXTE, "reel_satz")
    fertig = fertig_erlaubt(d, werk, gesendet)
    eigen = (_kurz(zeile.get("thema")) or _kurz(zeile.get("titel"))) if zeile else ""
    titel = eigen or _wt(k, "titel")
    karte_skript = ""
    if zeile or werk:      # bekanntes Video (aid ist per _AID eine UUID): Bereich, Video und, falls da, sein Titel
        chat_titel = _chat_titel(eigen)
        k.chat = {"bereich": "werkbank", "werk": str(uuid.UUID(aid)), **({"titel": chat_titel} if chat_titel else {})}
        if offen and werk:     # ohne Werk gibt es nichts vorzumerken, karte.json antwortete 404
            from spaces.marketing.api.oberflaeche import werkbank_karte   # im Rumpf: das Modul bindet dieses hier ein
            k.chat_karte = werkbank_karte.karte_html(k, aid)
            karte_skript = f'<script src="{werkbank_karte.SKRIPT}" defer></script>'
    meldung = meldung_text(k)
    bei = _meldung_szene(k, szenen) if meldung else None

    gruen = ' class="erfolg"' if _meldung_zahl(k) != 0 else ""     # "nichts zu verbessern" ist kein Erfolg: neutral
    kopf = [f'<p{gruen}>{e(meldung)}</p>' if meldung and bei is None else "",
            f'<p class="zurueck"><a href="{SEITE}">{e(_wt(k, "alle"))}</a></p>',
            leiste_html(k, schritte(werk, szenen, m))]
    kopf += _hinweise(k, d, werk, gesendet, k.request.query_params.get("m", "") if meldung else "")
    namen = stimmen_auswahl(d) if offen else None          # Stimmwahl (Brief 9): ab zwei Namen oder mit Wahl (N1)
    wahl = werk_wahl(d)
    if namen is not None:
        kopf.append(stimme_kopf_html(k, aid, werk, namen, wahl))
    stimme = {s["nr"] for s in szenen} if namen is not None else set()
    gliederung = gliederung_abschnitt(k, werk)
    ton = {s["nr"] for s in szenen if ton_neu_erlaubt(s, d.get("stand"), offen)}
    eintraege = aussprache_eintraege(d)
    aus = {s["nr"] for s in szenen if eintraege is not None and aussprache_erlaubt(s, offen)}
    # Kasten (Brief 8): nur mit fertigem Video (gezeigter Modus video, dann gibt es auch die Startzeiten)
    kaesten = ({s["nr"]: kasten_kopf(k, s["nr"], len(szenen), starts.get(s["nr"]), s.get("dauer_s")) for s in szenen}
               if m == "video" else {})
    motive = motive_karte(d) if reel else {}            # Bild neu (120): Stand je Bild aus einem Motiv, nur beim Reel
    motiv = set(motiv_knoepfe(d)) if reel and offen else set()
    liste = [szene_html(k, s, kennungen.get(str(s["nr"])), m, starts.get(s["nr"]), offen,
                        meldung if s["nr"] == bei else "", clips.get(s["nr"], ""), s["nr"] in ton,
                        eintraege if s["nr"] in aus else None, kaesten.get(s["nr"], ""),
                        (namen, wahl is not None) if s["nr"] in stimme else None, reel, motive, motiv)
             for s in szenen]
    leer = "" if gliederung or liste else f'<p class="leer">{e(_wt(k, "noch_kein_werk"))}</p>'
    inhalt = f'{gliederung}{leer}<ol class="szenen">{"".join(liste)}</ol>'
    if offen and reel:
        formular = f'<div class="reel">{inhalt}{reel_fuss_html(k, fertig is not None)}</div>'
    elif offen:
        formular = (f'<form id="wb-abgabe" method="post" action="{SEITE}/{aid}/verbessern" autocomplete="off">'
                    f'{werkbank._csrf()}{inhalt}{fuss_html(k, aid, fertig is not None)}</form>')
    else:
        formular = f'<div class="nur-lesen">{inhalt}</div>'
    spieler = player_html(k, werk, szenen, m, video, clips, nicht_zeigbar=roh != "leer" and m == "leer")
    flaeche = f'<div class="flaeche">{spieler}{formular}</div>'
    unten = (_fertig_html(k, werk, zeile, offen) + (ganz_neu_html(k, aid) if offen and not reel else "")
             + (_kleine_formulare(aid, szenen, werk, kennungen, fertig, ton, aus, stimme, motiv) if offen else ""))
    rumpf = (f'<div class="werkbank pruefen" data-modus="{m}" data-aid="{aid}">{"".join(kopf)}{flaeche}'
             f'{unten}<script src="{SKRIPT}" defer></script>{karte_skript}</div>')
    k.skript_still = True
    return titel, rumpf


def skript_antwort(request: Request, datei: Path) -> Response:
    """Ein Skript der Werkbank, hinter dem Schluessel wie assistent.skript."""
    status = huelle.zugang_pruefen(request)
    if status is not None:
        status = status if status in (403, 503) else 401
        return Response(huelle.zugang_kurztext(status), status_code=status, media_type="text/plain")
    return FileResponse(datei, media_type="text/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


async def skript(request: Request) -> Response:
    """Das Skript der Pruefseite (und der Vorschau in der Uebersicht)."""
    return skript_antwort(request, SKRIPT_DATEI)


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

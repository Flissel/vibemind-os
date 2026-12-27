"""Abschnitt "Video-Vorgaben" der Markenseite (Plan 2026-12-27-konzept-steuerung-stufe-1, Aufgabe 4): ein Buendel und
acht Felder, die sagen, fuer wen und wie die Videos der Marke erzaehlen (Werte: claw/video_steuerung).

Im Reiter "Diese Marke" einer aktiven Marke direkt ueber "Video" (marke.bauen); nie auf der Seite einer Einrichtung und
nie in "Alle Marken". Ohne Skript.
- Anders als marke_video speichert das Absenden nichts: es legt wie "Von Hand ändern" einen Auftrag an
  (daten.marke_bearbeiten mit {"video": {alle neun Schluessel}}, "" = entfernen). Der Arbeiter macht daraus ohne Modell
  einen Vorschlag, der oben auf der Seite auf "Übernehmen" wartet; feld_name und wert_name benennen ihn dort.
- Das Formular schickt immer alle neun Werte. Ausgang fuer Vorbelegung und Vergleich ist darum anders als bei "Von Hand
  ändern" das gemeldete Profil MIT den Video-Werten des offenen Vorschlags (aktuelle_werte); sonst naehme das naechste
  Absenden einen vorgemerkten Wert still zurueck. Ein Satz sagt, dass er noch nicht uebernommen ist.
- Dagegen, dass eine aeltere Seite einen neueren Stand ueberschreibt: das Feld "stand" traegt den Fingerabdruck dieses
  Ausgangs, passt er nicht mehr, wird abgelehnt. Solange der Assistent arbeitet (Auftrag oder Uebernahme), steht das
  Neueste noch nirgends: die Auswahl ist gesperrt und Absenden wird abgelehnt (die Datenbank lehnt es ebenso ab).
- `bisher` heisst dasselbe wie kein Buendel: in der Liste steht nur die leere Auswahl, und beides gilt als gleich.
  Steht es in der Marke.md, bleibt es bei leerer Auswahl stehen (sonst eine Aenderung, die keine ist).
- Was in einem Buendel steckt und was ohne Buendel fuer offene Felder gilt, kommt aus BUENDEL und GRUNDSATZ, nie aus
  einem zweiten Text.
- Das Formular traegt CSRF und die Marke, fuer die die Seite gebaut wurde (Feld "firma", wie marke_video)."""
from __future__ import annotations

import hashlib

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, marke, sprache
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.claw import video_steuerung

ANKER = "vorgaben"
WEG = f"{marke.SEITE}/vorgaben"
FELDER = video_steuerung.MARKE_SCHLUESSEL
BUENDEL_FELD = video_steuerung.MARKE_BUENDEL
OHNE_BUENDEL = "bisher"

# f_<feld>: Name eines Feldes, w_<feld>_<wert>: Name eines Wertes (Feld ohne "video_"); die deutschen Namen sind die der
# Konzeptseite (STEUERUNG in den Vorlagen der Konzept-Skills)
TEXTE = {
    "de": {
        "titel": "Video-Vorgaben",
        "wozu": "Wer zuschaut, wie der Text klingt und wie er erzählt. Gilt, solange das Konzept nichts anderes sagt: "
                "für neue Videos dieser Marke, für laufende und für Szenen älterer Videos, die neu gemacht werden.",
        "quellen": "Mit „Quelle nennen“ sind die Dateinamen der Unterlagen im Film zu sehen.",
        "regel": "Ein Bündel legt alle acht Felder auf einmal fest. Wählst du dazu ein einzelnes Feld, geht es vor. "
                 "Ist gar nichts gewählt, bleibt alles wie bisher.",
        "ohne": "Ohne Bündel, aber mit mindestens einem gewählten Feld, gilt für die offenen Felder: {werte}.",
        "ablauf": "Nach dem Absenden steht oben ein Vorschlag. Erst mit „Übernehmen“ gelten die Vorgaben.",
        "vorgemerkt": "Die Auswahl zeigt schon die Werte aus dem offenen Vorschlag oben. Sie sind noch nicht "
                      "übernommen.",
        "arbeitet": "Der Assistent arbeitet gerade. Die Auswahl zeigt noch den Stand davor und ist so lange gesperrt. "
                    "Bitte lade die Seite neu, sobald er fertig ist.",
        "senden": "Vorschlag erstellen",
        "leer_buendel": "wie bisher (kein Bündel)",
        "leer_feld": "wie im Bündel",
        "t_feld": "Video: {feld}",
        "t_ohne_buendel": "kein Bündel",
        "t_ohne_feld": "nicht festgelegt",
        "t_unbekannt": "unbekannter Wert",
        "f_buendel": "Bündel",
        "w_buendel_bisher": "kein Bündel", "w_buendel_fortbildung": "Fortbildung",
        "w_buendel_entscheider": "Entscheider", "w_buendel_jung_locker": "Jung und locker",
        "f_vorwissen": "Vorwissen",
        "w_vorwissen_laie": "Laie", "w_vorwissen_praktiker": "Praktiker", "w_vorwissen_fachperson": "Fachperson",
        "f_ziel": "Ziel",
        "w_ziel_neugier": "Neugier", "w_ziel_entscheiden": "Entscheiden",
        "w_ziel_lernen": "Lernen", "w_ziel_handeln": "Handeln",
        "f_ton": "Ton",
        "w_ton_locker": "locker", "w_ton_freundlich_sachlich": "freundlich-sachlich", "w_ton_nuechtern": "nüchtern",
        "f_anrede": "Anrede", "w_anrede_du": "du", "w_anrede_sie": "Sie",
        "f_humor": "Humor",
        "w_humor_keiner": "keiner", "w_humor_leicht": "leicht", "w_humor_deutlich": "deutlich",
        "f_spannung": "Spannung",
        "w_spannung_ruhig": "ruhig", "w_spannung_mittel": "mittel", "w_spannung_aufregend": "aufregend",
        "f_erzaehlform": "Erzählform",
        "w_erzaehlform_erklaerung": "Erklärung", "w_erzaehlform_fallgeschichte": "Fallgeschichte",
        "w_erzaehlform_frage_antwort": "Frage und Antwort",
        "w_erzaehlform_schritt_fuer_schritt": "Schritt für Schritt",
        "f_belege": "Belege",
        "w_belege_unterlagen": "aus den Unterlagen", "w_belege_quelle_nennen": "Quelle nennen",
        "zurueck": "Zurück zu den Video-Vorgaben",
        "f_firma": "Die Marke wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal versuchen. "
                   "Geändert wurde nichts.",
        "f_arbeitet": "Der Assistent arbeitet gerade. Bitte warte, bis er fertig ist, und lade dann die Seite neu. "
                      "Geändert wurde nichts.",
        "f_veraltet": "Die Video-Vorgaben haben sich inzwischen geändert. Bitte die Seite neu laden und noch einmal "
                      "auswählen. Geändert wurde nichts.",
        "f_auswahl": "Die Auswahl kam nicht vollständig an oder enthält einen unbekannten Wert. Bitte die Seite neu "
                     "laden und noch einmal versuchen. Geändert wurde nichts.",
    },
    "en": {
        "titel": "Video settings",
        "wozu": "Who is watching, how the text sounds and how it tells its story. Unless the concept says otherwise, "
                "this applies to new videos of this brand, to videos in progress and "
                "to scenes of older videos that are made again.",
        "quellen": "With “name the sources” the file names of the documents are visible in the film.",
        "regel": "A preset sets all eight fields at once. If you also choose a single field, that field wins. If "
                 "nothing is chosen at all, everything stays as it was.",
        "ohne": "Without a preset, but with at least one field chosen, the open fields use: {werte}.",
        "ablauf": "After sending, a suggestion appears at the top. The settings only apply once you choose “Accept”.",
        "vorgemerkt": "The selection already shows the values from the open suggestion above. They are not accepted "
                      "yet.",
        "arbeitet": "The assistant is working right now. The selection still shows the state before that and is locked "
                    "meanwhile. Please reload the page once it is done.",
        "senden": "Create suggestion",
        "leer_buendel": "as before (no preset)",
        "leer_feld": "as in the preset",
        "t_feld": "Video: {feld}",
        "t_ohne_buendel": "no preset",
        "t_ohne_feld": "not set",
        "t_unbekannt": "unknown value",
        "f_buendel": "Preset",
        "w_buendel_bisher": "no preset", "w_buendel_fortbildung": "Professional training",
        "w_buendel_entscheider": "Decision makers", "w_buendel_jung_locker": "Young and casual",
        "f_vorwissen": "Prior knowledge",
        "w_vorwissen_laie": "beginner", "w_vorwissen_praktiker": "practitioner", "w_vorwissen_fachperson": "specialist",
        "f_ziel": "Goal",
        "w_ziel_neugier": "spark curiosity", "w_ziel_entscheiden": "help with a decision",
        "w_ziel_lernen": "teach something", "w_ziel_handeln": "lead to the next step",
        "f_ton": "Tone",
        "w_ton_locker": "casual", "w_ton_freundlich_sachlich": "friendly and factual",
        "w_ton_nuechtern": "matter-of-fact",
        "f_anrede": "Form of address", "w_anrede_du": "informal (Du)", "w_anrede_sie": "formal (Sie)",
        "f_humor": "Humour",
        "w_humor_keiner": "none", "w_humor_leicht": "light", "w_humor_deutlich": "pronounced",
        "f_spannung": "Suspense",
        "w_spannung_ruhig": "calm", "w_spannung_mittel": "medium", "w_spannung_aufregend": "exciting",
        "f_erzaehlform": "Narrative form",
        "w_erzaehlform_erklaerung": "explanation", "w_erzaehlform_fallgeschichte": "case story",
        "w_erzaehlform_frage_antwort": "question and answer",
        "w_erzaehlform_schritt_fuer_schritt": "step by step",
        "f_belege": "Evidence",
        "w_belege_unterlagen": "sources only where it helps", "w_belege_quelle_nennen": "name the sources",
        "zurueck": "Back to the video settings",
        "f_firma": "The brand was switched in the meantime. Please reload the page and try again. Nothing was "
                   "changed.",
        "f_arbeitet": "The assistant is working right now. Please wait until it is done, then reload the page. Nothing "
                      "was changed.",
        "f_veraltet": "The video settings have changed in the meantime. Please reload the page and choose again. "
                      "Nothing was changed.",
        "f_auswahl": "The selection did not arrive completely or contains an unknown value. Please reload the page "
                     "and try again. Nothing was changed.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    """Text dieses Moduls ohne Kontext (POST-Weg), wie marke_video.tx."""
    return sprache.text(TEXTE, s, schluessel, **werte)


# --- Namen ------------------------------------------------------------------------------------------------------

def _kurz(feld: str) -> str:
    """video_ton -> ton (so heissen die Felder in TEXTE und in video_steuerung)."""
    return feld.removeprefix(video_steuerung.MARKE_PRAEFIX)


def _wert_text(k: Kontext, feld: str, wert: str) -> str:
    return k.t(TEXTE, f"w_{_kurz(feld)}_{wert}")


def feld_name(k: Kontext, feld: str) -> str:
    """Name eines der FELDER in der Tabelle des Vorschlags; mit "Video:", weil es auch den Abschnitt "Ton" gibt."""
    return k.t(TEXTE, "t_feld", feld=k.t(TEXTE, "f_" + _kurz(feld)))


def wert_name(k: Kontext, feld: str, wert: object) -> str:
    """Lesbarer Wert eines der FELDER; leer heisst nicht festgelegt. Ein fremder Wert steht nie roh auf der Seite."""
    if wert is None or wert == "":
        return k.t(TEXTE, "t_ohne_buendel" if feld == BUENDEL_FELD else "t_ohne_feld")
    if not video_steuerung.marke_wert_gueltig(feld, wert):
        return k.t(TEXTE, "t_unbekannt")
    return _wert_text(k, feld, str(wert))


def _werte_zeile(k: Kontext, satz: dict[str, str]) -> str:
    """Acht Werte als "Vorwissen: Laie · Ziel: …"."""
    return " · ".join(f'{k.t(TEXTE, "f_" + s)}: {k.t(TEXTE, f"w_{s}_{satz[s]}")}' for s in video_steuerung.SCHLUESSEL)


# --- Werte ------------------------------------------------------------------------------------------------------

def _auswahlwert(feld: str, wert: object) -> str:
    """Der Wert, wie ihn die Liste kennt: ungueltig oder nicht gesetzt ist "", ebenso das Buendel `bisher`."""
    if not video_steuerung.marke_wert_gueltig(feld, wert) or (feld == BUENDEL_FELD and wert == OHNE_BUENDEL):
        return ""
    return str(wert)


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def _profil_werte(d: dict) -> dict[str, str]:
    """Alle neun FELDER aus dem gemeldeten Profil (marke.profil_quelle)."""
    werte, _ = marke.profil_quelle(d)
    return {f: _auswahlwert(f, werte.get(f)) for f in FELDER}


def aktuelle_werte(d: dict) -> dict[str, str]:
    """Der Ausgang des Formulars: das Profil, darueber die Video-Werte des offenen Vorschlags ("" = entfernen). Ein
    ungueltiger Wert darin zaehlt nicht, wie beim Arbeiter (marken_arbeiter._offene_video)."""
    offen = _dict(_dict(d.get("vorschlag")).get("vorschlag"))
    return {**_profil_werte(d), **{f: _auswahlwert(f, offen[f]) for f in FELDER if f in offen
                                   and (offen[f] == "" or video_steuerung.marke_wert_gueltig(f, offen[f]))}}


def stand(d: dict) -> str:
    """Kurzer Fingerabdruck von aktuelle_werte: traegt die Seite einen anderen, zeigt sie einen alten Stand."""
    werte = aktuelle_werte(d)
    return hashlib.sha256("|".join(werte[f] for f in FELDER).encode("utf-8")).hexdigest()[:16]


def _arbeitet(d: dict) -> bool:
    """Ein Auftrag oder eine Uebernahme ist unterwegs (wie marke.einrichtung_kopf_html)."""
    return bool(d.get("laeuft") or d.get("uebernahme"))


def _zu_senden(video: dict[str, str], d: dict) -> dict[str, str]:
    """`bisher` aus der Marke.md bleibt bei leerer Auswahl stehen: Entfernen waere eine Aenderung ohne Wirkung."""
    werte, _ = marke.profil_quelle(d)
    if video[BUENDEL_FELD] == "" and werte.get(BUENDEL_FELD) == OHNE_BUENDEL:
        return {**video, BUENDEL_FELD: OHNE_BUENDEL}
    return video


def formular_lesen(form: dict) -> dict[str, str] | None:
    """Die neun Werte aus dem Formular, oder None, wenn eines fehlt (es zaehlte sonst als "entfernen") oder einen
    fremden Wert hat."""
    if not all(form.get(f) == "" or video_steuerung.marke_wert_gueltig(f, form.get(f)) for f in FELDER):
        return None
    return {f: _auswahlwert(f, form[f]) for f in FELDER}


# --- Anzeige ----------------------------------------------------------------------------------------------------

def _wahl(k: Kontext, feld: str, werte: tuple[str, ...], leer: str, aktuell: str, gesperrt: bool) -> str:
    optionen = [("", k.t(TEXTE, leer)), *((w, _wert_text(k, feld, w)) for w in werte)]
    liste = "".join(f'<option value="{e(w)}"{" selected" if w == aktuell else ""}>{e(t)}</option>'
                    for w, t in optionen)
    zu = " disabled" if gesperrt else ""
    return (f'<label><span>{e(k.t(TEXTE, "f_" + _kurz(feld)))}</span> <select name="{e(feld)}"{zu}>{liste}</select>'
            f'</label>')


def abschnitt_html(k: Kontext, d: dict) -> str:
    """Der Abschnitt fuer die gewaehlte Marke; d ist der Stand aus daten.marke, den die Seite schon gelesen hat.
    Arbeitet der Assistent, sind die Listen gesperrt und der Knopf fehlt."""
    aktuell, gesperrt = aktuelle_werte(d), _arbeitet(d)
    buendel = tuple(b for b in video_steuerung.BUENDEL if b != OHNE_BUENDEL)
    inhalt = "".join(f'<li><b>{e(_wert_text(k, BUENDEL_FELD, b))}:</b> '
                     f'{e(_werte_zeile(k, video_steuerung.BUENDEL[b]))}</li>' for b in buendel)
    felder = "".join(_wahl(k, video_steuerung.MARKE_PRAEFIX + s, werte, "leer_feld",
                           aktuell[video_steuerung.MARKE_PRAEFIX + s], gesperrt)
                     for s, werte in video_steuerung.WERTE.items())
    ohne = k.t(TEXTE, "ohne", werte=_werte_zeile(k, video_steuerung.GRUNDSATZ))
    kopf = (f'{marke.csrf_feld()}<input type="hidden" name="firma" value="{e(str(k.firma or ""))}">'
            f'<input type="hidden" name="stand" value="{stand(d)}">')
    lage = "arbeitet" if gesperrt else "vorgemerkt" if aktuell != _profil_werte(d) else ""
    satz = f'<p class="offen">{e(k.t(TEXTE, lage))}</p>' if lage else ""
    ende = "" if gesperrt else (
        f'<p class="meta">{e(k.t(TEXTE, "ablauf"))}</p>'
        f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "senden"))}</button></p>')
    # autocomplete=off: der Browser soll nach dem Neuladen keine alte Auswahl zum neuen Stand zurueckholen
    return (f'<section class="gruppe vorgaben" id="{ANKER}"><h2>{e(k.t(TEXTE, "titel"))}</h2>'
            f'<p class="meta">{e(k.t(TEXTE, "wozu"))}</p>{satz}'
            f'<form method="post" action="{WEG}" class="editor" autocomplete="off">{kopf}'
            f'{_wahl(k, BUENDEL_FELD, buendel, "leer_buendel", aktuell[BUENDEL_FELD], gesperrt)}'
            f'<p class="meta">{e(k.t(TEXTE, "regel"))}</p><ul class="meta">{inhalt}</ul>'
            f'<div class="zeile">{felder}</div><p class="meta">{e(k.t(TEXTE, "quellen"))}</p>'
            f'<p class="meta">{e(ohne)}</p>{ende}</form></section>')


# --- Absenden ---------------------------------------------------------------------------------------------------

def _abgelehnt(s: str, schluessel: str) -> Response:
    return huelle.abgelehnt(s, tx(s, schluessel), ziel=(f"{marke.SEITE}#{ANKER}", tx(s, "zurueck")))


async def speichern(request: Request) -> Response:
    """POST /oberflaeche/marke/vorgaben: Auftrag an den Arbeiter, oder keiner, wenn sich gegen aktuelle_werte
    nichts aendert. Abgelehnt, solange der Assistent arbeitet und wenn die Seite einen alten Stand zeigt (auch ohne
    Aenderung: "Nichts geändert" waere dann falsch). Meldungen sonst wie marke.bearbeiten."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    if form.get("firma") != firma:                       # die Seite wurde fuer eine andere Marke gebaut
        return _abgelehnt(s, "f_firma")
    video = formular_lesen(form)
    if video is None:
        return _abgelehnt(s, "f_auswahl")
    try:
        d = await run_in_threadpool(daten.marke, firma)
        if _arbeitet(d):
            return _abgelehnt(s, "f_arbeitet")
        if form.get("stand") != stand(d):
            return _abgelehnt(s, "f_veraltet")
        if video == aktuelle_werte(d):
            return RedirectResponse(f"{marke.SEITE}?unveraendert=1", status_code=303)
        await run_in_threadpool(daten.marke_bearbeiten, firma, {"video": _zu_senden(video, d)})
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{marke.SEITE}?gesendet=1", status_code=303)

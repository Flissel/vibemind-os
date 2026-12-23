"""Werkbank im Marketing-Reiter (Stufe B, Punkt 3): lange Videos.
Vorbild: sales-claw ui_werkbank (Liste, Uebersicht, Szenenseite, fertiges Video).

- /oberflaeche/werkbank: die langen Videos der gewaehlten Firma als Karten mit Vorschau (seit 08.12.: stummes Video
  oder Platzhalter mit Grund), Stand, Fortschritt und "in Pruefung".
- /oberflaeche/werkbank/{aid}: seit 08.12. eine Pruefseite je Video (werkbank_pruefen.py: Player, alle Szenen,
  ein Formular); die alte Szenenseite /{aid}/szene/{nr} leitet auf /{aid}#szene-{nr} um. Hier bleiben die
  Liste, die POST-Wege und die Helfer, die die Pruefseite mitbenutzt.

Seit dem Selbstlauf (10.12.) entscheidet der Arbeiter selbst; die Werkbank fragt den Kosten-Schalter nicht mehr
(die Obergrenze je Fassung liegt beim Arbeiter). Die Wege der Pruefseite (Wuensche, Verbessern, Ganz neu, Fertig an
Sales) stehen in werkbank_abgabe.py, Nochmal versuchen, Nur Ton neu und Neu zusammenfuegen hier. Geprueft wird in der
Marketing-API (werkbank.py, eine Wahrheit); die Seite schickt nur, was sie selbst anzeigen konnte. Clips und Video
spielen ueber signierte Adressen (medien.py). Der Handy-Sprung (/v/{kennung}) bleibt vorerst in Sales. Die
Uebergaben aus Rowboat stehen nicht mehr auf der Seite (der Marketing-Chat liest sie weiter ueber
daten.uebergaben). Versendet wird nichts."""
from __future__ import annotations

import re

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, medien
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
VORLAGEN = ("titel", "stichpunkte", "zahl", "zitat", "vergleich", "agenda", "code", "ausgaenge", "bildschirm",
            "bildszene", "avatar", "clipszene")          # die letzten drei: Hochformat eines Reels (Kurzform, 119)
MELDUNGEN = ("versucht", "neu_bauen", "entschieden")

TEXTE = {
    "de": {
        "titel": "Lange Videos",
        "hinweis": "Lange Videos Szene für Szene abnehmen. Versendet wird hier nichts.",
        "leer": "Noch kein langes Video für diese Firma. Bestellt wird es vorerst über den Salesman.",
        "ohne_titel": "Video ohne Titel",
        "warten": "{n} in Prüfung", "warten_eins": "1 in Prüfung",
        "kein_bild": "Noch kein Bild", "pl_gliederung": "Gliederung wird geprüft",
        "pl_texte": "{n} Texte werden geprüft", "pl_text": "1 Text wird geprüft",
        "pl_clips": "Clips entstehen", "pl_vorbereitet": "Wird vorbereitet", "clips_da": "{m} von {n} Clips da",
        "a_offen": "bestellt", "a_in_arbeit": "wird vorbereitet", "a_werkbank": "in der Werkbank",
        "a_erzeugt": "Video ist fertig", "a_wartet_freigabe": "wartet auf Freigabe", "a_fertig": "fertig",
        "a_abgebrochen": "abgebrochen", "a_fehler": "fehlgeschlagen", "a_abgelaufen": "abgelaufen",
        "s_geplant": "wird geplant", "s_text_wartet": "Text wird geprüft", "s_text_ok": "Text ist ok",
        "s_wird_erzeugt": "Clip entsteht", "s_clip_wartet": "Clip wird geprüft", "s_fertig": "fertig",
        "fehler_chip": "Fehler beim Erzeugen", "braucht_wunsch": "braucht deinen Wunsch",
        "alle": "Alle langen Videos",
        "szene": "Szene {nr}", "quellen": "Quellen", "fehlt": "Dazu fehlt mir noch etwas:",
        "noch_kein_werk": "Für dieses Video gibt es noch keine Gliederung.",
        "nochmal_versuchen": "Nochmal versuchen", "neu_bauen": "Video neu zusammenfügen",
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
        "v_bildschirm": "Bildschirm", "v_bildszene": "Bild", "v_avatar": "Figur spricht", "v_clipszene": "Clip",
        "belege": "Belege", "keine_belege": "Keine Belege angegeben.", "wuensche": "Bisherige Wünsche",
        "video": "Das fertige Video", "video_veraltet": "Seit dem Zusammenfügen hat sich eine Szene geändert.",
        "video_titel": "Titel", "beschreibung": "Beschreibung", "zeitmarken": "Zeitmarken für YouTube",
        "m_versucht": "Die Szene wird noch einmal versucht.",
        "m_neu_bauen": "Das Video wird neu zusammengefügt.", "m_entschieden": "Schon entschieden – Seite neu geladen.",
        "f_unbekannt": "Das gibt es bei dieser Firma nicht.",
        "zurueck_seite": "Seite neu laden",
    },
    "en": {
        "titel": "Long videos",
        "hinweis": "Review long videos scene by scene. Nothing is sent from here.",
        "leer": "No long video for this company yet. For now they are ordered through the Salesman.",
        "ohne_titel": "Untitled video",
        "warten": "{n} being checked", "warten_eins": "1 being checked",
        "kein_bild": "No picture yet", "pl_gliederung": "Outline being checked",
        "pl_texte": "{n} texts being checked", "pl_text": "1 text being checked",
        "pl_clips": "Clips are being made", "pl_vorbereitet": "Being prepared", "clips_da": "{m} of {n} clips ready",
        "a_offen": "ordered", "a_in_arbeit": "being prepared", "a_werkbank": "in the workbench",
        "a_erzeugt": "video is ready", "a_wartet_freigabe": "awaiting approval", "a_fertig": "done",
        "a_abgebrochen": "cancelled", "a_fehler": "failed", "a_abgelaufen": "expired",
        "s_geplant": "being planned", "s_text_wartet": "text being checked", "s_text_ok": "text is ok",
        "s_wird_erzeugt": "clip being made", "s_clip_wartet": "clip being checked", "s_fertig": "done",
        "fehler_chip": "error while making", "braucht_wunsch": "needs your wish",
        "alle": "All long videos",
        "szene": "Scene {nr}", "quellen": "Sources", "fehlt": "I'm still missing something:",
        "noch_kein_werk": "This video has no outline yet.",
        "nochmal_versuchen": "Try again", "neu_bauen": "Put the video together again",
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
        "v_bildschirm": "Screen", "v_bildszene": "Image", "v_avatar": "Presenter speaks", "v_clipszene": "Clip",
        "belege": "Evidence", "keine_belege": "No evidence given.", "wuensche": "Earlier wishes",
        "video": "The finished video", "video_veraltet": "A scene has changed since the video was put together.",
        "video_titel": "Title", "beschreibung": "Description", "zeitmarken": "Timestamps for YouTube",
        "m_versucht": "The scene will be tried again.",
        "m_neu_bauen": "The video is being put together again.", "m_entschieden": "Already decided – page reloaded.",
        "f_unbekannt": "That doesn't exist for this company.",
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
    # Bezug fuer die Chat-Leiste (huelle.seite, anderer Zweig): die Uebersicht nennt nur den Bereich
    k.chat = {"bereich": "werkbank"}
    werke = [w for w in await run_in_threadpool(daten.werke, str(k.firma)) if _AID.fullmatch(str(w.get("id") or ""))]
    karten = []
    for w in werke:
        stand = str(w.get("stand") or "")
        n = wartet_zahl(w) if stand not in ENDE else 0      # beendet: nichts mehr zu entscheiden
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
    return k.t(TEXTE, "titel"), f'<div class="werkbank uebersicht">{inhalt}{skript}</div>'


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

async def _anfang(request: Request):
    """-> (fehler, s, form, firma, aid). Ohne Kosten-Schalter (Selbstlauf 10.12.)."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, FORM_GRENZE)
    if fehler is not None:
        return fehler, s, form, None, ""
    aid = str(request.path_params.get("aid", ""))
    if not _AID.fullmatch(aid):
        return huelle.abgelehnt(s, tx(s, "f_unbekannt")), s, form, None, ""
    return None, s, form, str(firma), aid


def _nr_aus(roh, s: str) -> int | None:
    roh = str(roh or "")
    if not roh:
        return None
    if not _NR.fullmatch(roh) or not 0 < int(roh) <= NR_MAX:
        raise ValueError(tx(s, "f_unbekannt"))
    return int(roh)


def _schon(s: str, ziel: str) -> Response:
    """Abgelehnt (schon entschieden, fremd, veraltet oder gerade nicht moeglich): zurueck mit Hinweis. Die kleinen
    Formulare tragen nichts Getipptes, darum geht hier nichts verloren."""
    return RedirectResponse(_mit_meldung(ziel, "entschieden"), status_code=303)


async def _senden(s: str, ziel: str, erfolg: str, aufruf, *werte) -> Response:
    try:
        ok = await run_in_threadpool(aufruf, *werte)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        return _schon(s, ziel)
    if ok is False:
        return _schon(s, ziel)
    return RedirectResponse(_mit_meldung(ziel, erfolg), status_code=303)


async def _marke_passt(s: str, form: dict, firma: str, aid: str, nr: int | None) -> Response | None:
    """Die kleinen Formulare tragen die Marke dessen, was die Seite zeigte (v): frisch lesen und vergleichen. Passt
    sie nicht (veraltete Seite, doppelt gedrueckt), wird nichts geschickt -> zurueck mit "schon entschieden"."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f) if f.art != "abgelehnt" else _schon(s, seite_url(aid, nr))
    if not werkbank_pruefen.marke_passt(form, d if isinstance(d, dict) else {}, nr):
        return _schon(s, seite_url(aid, nr))
    return None


async def szene_nochmal(request: Request) -> Response:
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(request.path_params.get("nr"), s)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    veraltet = await _marke_passt(s, form, firma, aid, nr)
    if veraltet is not None:
        return veraltet
    return await _senden(s, seite_url(aid, nr), "versucht", daten.werk_szene_nochmal, firma, aid, nr)


async def _ton_schon(s: str, firma: str, aid: str, nr: int, d: dict | None = None) -> Response:
    """Nur Ton neu wurde nicht (noch einmal) ausgeloest. Spricht die Szene gerade schon neu (doppelt gedrueckt, zwei
    Klicks zugleich), der ruhige Hinweis "laeuft schon"; sonst wie die anderen Wege "schon entschieden". d: der
    frische Stand, falls schon gelesen; sonst hier lesen (ohne Erfolg: schon entschieden)."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    if d is None:
        try:
            d = await run_in_threadpool(daten.werk, firma, aid)
        except daten.DatenFehler:
            d = {}
    werk = d.get("werk") if isinstance(d, dict) and isinstance(d.get("werk"), dict) else {}
    szene = next((x for x in werkbank_pruefen._szenen(werk) if x["nr"] == nr), {})
    if szene.get("stand") in werkbank_pruefen.TON_LAEUFT and not szene.get("fehler"):
        return RedirectResponse(_mit_meldung(seite_url(aid, nr), "ton_laeuft"), status_code=303)
    return _schon(s, seite_url(aid, nr))


async def szene_ton_neu(request: Request) -> Response:
    """Nur Ton neu (15.12.): die fertige Szene ohne Wunsch wieder oeffnen (daten.werk_szene_ton_neu ->
    video_szene_ton_neu, Migration 115): Text, Fassung und Folien-Layout bleiben, Stimme und Clip entstehen neu, das
    Video gilt als veraltet. Ohne Abo-Aufruf. Schutz wie bei Nochmal versuchen: Marke v gegen den frischen Stand, die
    SQL-Sperre (nur aus fertig) gegen einen zweiten Auftrag."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(request.path_params.get("nr"), s)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f) if f.art != "abgelehnt" else _schon(s, seite_url(aid, nr))
    d = d if isinstance(d, dict) else {}
    if not werkbank_pruefen.marke_passt(form, d, nr):
        return await _ton_schon(s, firma, aid, nr, d)
    try:
        ok = await run_in_threadpool(daten.werk_szene_ton_neu, firma, aid, nr)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        ok = False
    if ok is False:
        return await _ton_schon(s, firma, aid, nr)
    return RedirectResponse(_mit_meldung(seite_url(aid, nr), "ton_neu"), status_code=303)


_ABSCHNITT = re.compile(r"^[1-9][0-9]?$")          # wie die Pult-Route (1..99, ohne fuehrende Null)
_BILD = re.compile(r"^[0-9]$")


async def motiv_neu(request: Request) -> Response:
    """Bild neu (Migration 120): ein Bild eines Reels, das aus einem Motiv entstand, neu erzeugen lassen
    (daten.werk_motiv_neu -> video_motiv_neu). Schutz wie Nur Ton neu: CSRF, ganze Zahlen im Weg (die API prueft sie
    noch einmal), Marke v (video_marke) gegen den frischen Stand, dann dieselbe Regel wie der Knopf auf der Seite
    (motiv_knoepfe). Entsteht das Bild dort schon (offen, in_arbeit: Doppelklick), dieselbe Meldung wie nach dem Klick,
    ohne Aufruf. Abgelehnt -> die Seite mit dem Satz, dass das Bild gerade nicht neu erzeugt werden kann."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    roh_a, roh_b = str(request.path_params.get("abschnitt", "")), str(request.path_params.get("bild", ""))
    if not _ABSCHNITT.fullmatch(roh_a) or not _BILD.fullmatch(roh_b):
        return huelle.abgelehnt(s, tx(s, "f_unbekannt"))
    paar = (int(roh_a), int(roh_b))
    absage = huelle.abgelehnt(s, huelle._sprache.text(werkbank_pruefen.TEXTE, s, "f_motiv_neu"),
                              ziel=(seite_url(aid), tx(s, "zurueck_seite")))
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f) if f.art != "abgelehnt" else _schon(s, seite_url(aid))
    d = d if isinstance(d, dict) else {}
    if not werkbank_pruefen.marke_passt(form, d, None):
        return _schon(s, seite_url(aid))
    nr = werkbank_pruefen.motiv_knoepfe(d).get(paar)
    if nr is None:
        # Doppelklick: der erste Klick hat das Bild schon auf offen gesetzt (die Marke des Videos bleibt dabei gleich).
        # Dann ist das keine Absage, sondern dieselbe Meldung wie nach dem Klick; geschickt wird nichts.
        if werkbank_pruefen.motiv_entsteht(d, paar):
            werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
            ziel = seite_url(aid, werkbank_pruefen.motiv_szene(werk, paar))      # ohne Szene: die Seite selbst
            return RedirectResponse(_mit_meldung(ziel, "motiv_neu"), status_code=303)
        return absage
    try:
        ok = await run_in_threadpool(daten.werk_motiv_neu, firma, aid, *paar)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        ok = False
    if ok is False:
        return absage
    return RedirectResponse(_mit_meldung(seite_url(aid, nr), "motiv_neu"), status_code=303)


def _aussprache_feld_fehler(s: str, wort: str, sprechen: str | None) -> str | None:
    """Klare Ablehnung in der Sprache der Seite (Grenzen aus ton_dienst, dieselben wie in der API)."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    from spaces.marketing.claw import ton_dienst
    arten = [ton_dienst.aussprache_art(wort, ton_dienst.AUSSPRACHE_WORT_MAX)]
    if sprechen is not None:
        arten.append(ton_dienst.aussprache_art(sprechen, ton_dienst.AUSSPRACHE_LAUT_MAX))
    for art in ("leer", "steuer", "lang"):
        if art in arten:
            return huelle._sprache.text(werkbank_pruefen.TEXTE, s, f"f_aus_{art}", w=ton_dienst.AUSSPRACHE_WORT_MAX,
                                        l=ton_dienst.AUSSPRACHE_LAUT_MAX)
    return None


async def _aussprache(request: Request, entfernen: bool) -> Response:
    """Aussprache je Firma (Brief 6): "Wort -> so sprechen" merken oder einen Eintrag entfernen. Gilt fuer alle Videos
    der Firma dieses Auftrags (die API nimmt den Mandanten aus dem Auftrag). Schutz wie bei den anderen
    Szenen-Formularen: CSRF (formular_mit_firma), Marke v gegen den frischen Stand, die Zeile nur an Szenen, an denen
    die Seite sie zeigt. Kein Abo-Aufruf, keine Datenbank-Schreibung."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    from spaces.marketing.claw import ton_dienst
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        nr = _nr_aus(request.path_params.get("nr"), s)
    except ValueError as f:
        return huelle.abgelehnt(s, str(f))
    wort = str(form.get("wort") or "").strip()
    sprechen = None if entfernen else str(form.get("sprechen") or "").strip()
    grund = _aussprache_feld_fehler(s, wort, sprechen)
    if grund:
        return huelle.abgelehnt(s, grund)
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f) if f.art != "abgelehnt" else _schon(s, seite_url(aid, nr))
    d = d if isinstance(d, dict) else {}
    if (nr is None or not werkbank_pruefen.marke_passt(form, d, nr)
            or not werkbank_pruefen.aussprache_szene_erlaubt(d, nr)):
        return _schon(s, seite_url(aid, nr))
    eintraege = werkbank_pruefen.aussprache_eintraege(d) or {}
    if not entfernen and wort not in eintraege and len(eintraege) >= ton_dienst.AUSSPRACHE_MAX:
        return huelle.abgelehnt(s, huelle._sprache.text(werkbank_pruefen.TEXTE, s, "f_aus_voll",
                                                        n=ton_dienst.AUSSPRACHE_MAX))
    try:
        if entfernen:
            ok = await run_in_threadpool(daten.werk_aussprache_entfernen, firma, aid, wort)
        else:
            ok = await run_in_threadpool(daten.werk_aussprache_merken, firma, aid, wort, sprechen)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        ok = False
    if ok is False:
        return _schon(s, seite_url(aid, nr))
    return RedirectResponse(_mit_meldung(seite_url(aid, nr), "aussprache_weg" if entfernen else "aussprache"),
                            status_code=303)


async def szene_aussprache(request: Request) -> Response:
    return await _aussprache(request, entfernen=False)


async def szene_aussprache_weg(request: Request) -> Response:
    return await _aussprache(request, entfernen=True)


async def _stimme(request: Request, szene: bool) -> Response:
    """Stimmwahl (Brief 9, Migration 116): fuer das ganze Video oder eine Szene einen gemeldeten Stimmnamen setzen,
    leer = wie Firma (NULL). Schutz wie die anderen kleinen Formulare: CSRF (formular_mit_firma), Marke v gegen den
    frischen Stand, solange die Wahl offen ist (stimmwahl_offen); ein neuer Name nur aus den gemeldeten Namen,
    Zuruecksetzen auch ohne sie (Nacharbeit N1). Spricht nichts: die neue Stimme gilt beim naechsten Sprechen."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen     # spaet: das Modul importiert dieses hier
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    nr = None
    if szene:
        try:
            nr = _nr_aus(request.path_params.get("nr"), s)
        except ValueError as f:
            return huelle.abgelehnt(s, str(f))
        if nr is None:
            return huelle.abgelehnt(s, tx(s, "f_unbekannt"))
    roh = form.get("name")
    name = str(roh) if isinstance(roh, str) and roh else None
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f) if f.art != "abgelehnt" else _schon(s, seite_url(aid, nr))
    d = d if isinstance(d, dict) else {}
    if not werkbank_pruefen.stimmwahl_offen(d):
        return _schon(s, seite_url(aid, nr))
    namen = werkbank_pruefen.stimmen_auswahl(d)          # Zuruecksetzen (leer) braucht keine Namen (N1)
    if name is not None and (namen is None or name not in namen):
        return _schon(s, seite_url(aid, nr))
    if szene:
        if not werkbank_pruefen.marke_passt(form, d, nr):
            return _schon(s, seite_url(aid, nr))
        return await _senden(s, seite_url(aid, nr), "stimme", daten.werk_szene_stimme, firma, aid, nr, name)
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    if str(form.get("v") or "") != werkbank_pruefen.stimme_marke(werk, werkbank_pruefen.werk_wahl(d)):
        return _schon(s, seite_url(aid))
    return await _senden(s, seite_url(aid), "stimme", daten.werk_stimme, firma, aid, name)


async def werk_stimme(request: Request) -> Response:
    return await _stimme(request, szene=False)


async def szene_stimme(request: Request) -> Response:
    return await _stimme(request, szene=True)


async def neu_bauen(request: Request) -> Response:
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    veraltet = await _marke_passt(s, form, firma, aid, None)
    if veraltet is not None:
        return veraltet
    return await _senden(s, seite_url(aid), "neu_bauen", daten.werk_neu_bauen, firma, aid)

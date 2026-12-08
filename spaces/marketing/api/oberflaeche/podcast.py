"""Podcast-Liste (lesend). Vorbild: sales-claw ui_podcast.podcast.

Je Folge Status, Titel, Datum, Inhaltssprache, Sprecher, Laenge, Befund und das Skript zum
Aufklappen. Seit Stufe B, Tag 4 spielen fertige Folgen direkt in der Karte (medien.py, eigene
Medienablage je Firma); seit Punkt 2 bestellen und abbrechen (bestellen.py, Kosten-Schalter); seit Punkt 5
teilen als Versandauftrag an Sales mit Stand je Folge (teilen.py, derselbe Schalter). Daten: GET /api/pult/ton.
Seit 105 loeschen, was nicht laeuft, einzeln und alle fehlgeschlagenen (loeschen.py, kostet nichts, ohne Schalter)."""
from __future__ import annotations

from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, daten, loeschen, medien, teilen
from spaces.marketing.api.oberflaeche.huelle import Kontext, e

STATUS = ("offen", "in_arbeit", "fertig", "fehler", "abgebrochen")
CHIP = {"offen": "", "in_arbeit": "warn", "fertig": "gut", "fehler": "schlecht", "abgebrochen": ""}

TEXTE = {
    "de": {
        "titel": "Podcast",
        "folgen": "Folgen",
        "st_offen": "wartet", "st_in_arbeit": "wird gesprochen", "st_fertig": "fertig", "st_fehler": "Fehler",
        "st_abgebrochen": "abgebrochen",
        "agent": "vom Agenten",
        "betreiber": "von dir",
        "sprache_inhalt": "Sprache der Folge: {code}",
        "sprecher": "Sprecher: {namen}",
        "laenge": "{zeit} min",
        "skript": "Skript",
        "leer": "Noch keine Folgen.",
        "anhoeren": "Fertige Folgen spielen direkt hier. Teilen legt einen Versandauftrag an Sales an.",
        "hinweis": "Podcast-Folgen der Firma anhören und bestellen. Versendet wird hier nichts.",
    },
    "en": {
        "titel": "Podcast",
        "folgen": "Episodes",
        "st_offen": "waiting", "st_in_arbeit": "being recorded", "st_fertig": "finished", "st_fehler": "error",
        "st_abgebrochen": "cancelled",
        "agent": "by the agent",
        "betreiber": "by you",
        "sprache_inhalt": "Episode language: {code}",
        "sprecher": "Speakers: {namen}",
        "laenge": "{zeit} min",
        "skript": "Script",
        "leer": "No episodes yet.",
        "anhoeren": "Finished episodes play right here. Sharing creates a sending request for Sales.",
        "hinweis": "Listen to and order the company's podcast episodes. Nothing is sent from here.",
    },
}


def laenge(sekunden) -> str:
    if isinstance(sekunden, bool):
        return ""
    try:
        s = int(round(float(sekunden)))
    except (TypeError, ValueError):
        return ""
    return f"{s // 60}:{s % 60:02d}" if s > 0 else ""


def karte(k: Kontext, a: dict, stand: dict | None = None) -> str:
    st = str(a.get("status") or "")
    skript = [x for x in a.get("skript") or [] if isinstance(x, dict)] if isinstance(a.get("skript"), list) else []
    sprecher = list(dict.fromkeys(str(x.get("sprecher") or "").strip() for x in skript if x.get("sprecher")))
    meta = [k.datum(a.get("erstellt_am")), k.t(TEXTE, "agent" if a.get("angelegt_von") == "agent" else "betreiber")]
    code = str(a.get("sprache") or "").strip()
    if code:
        meta.append(k.t(TEXTE, "sprache_inhalt", code=code))
    if sprecher:
        meta.append(k.t(TEXTE, "sprecher", namen=", ".join(sprecher)))
    zeit = laenge(a.get("dauer_s")) if st == "fertig" else ""
    if zeit:
        meta.append(k.t(TEXTE, "laenge", zeit=zeit))
    chip = f'<span class="chip {CHIP[st]}">{e(k.t(TEXTE, "st_" + st))}</span>' if st in STATUS else ""
    befund = str(a.get("befund") or "").strip()
    text = "\n".join(f'{x.get("sprecher") or ""}: {x.get("text") or ""}' for x in skript)
    titel = str(a.get("titel") or "")
    spieler = medien.audio_html(str(k.firma or ""), a.get("datei"), titel) if st == "fertig" else ""
    return (f'<article class="karte"><p class="titel">{e(titel)}</p><p>{chip}</p>'
            + (f'<div class="abspielen">{spieler}</div>' if spieler else "")
            + f'<p class="meta">{e(" · ".join(x for x in meta if x))}</p>'
            + (f'<p class="fehler">{e(befund)}</p>' if befund else "")
            + (f'<details><summary>{e(k.t(TEXTE, "skript"))}</summary><pre>{e(text)}</pre></details>' if text else "")
            + bestellen.folge_knoepfe(k, a)
            + teilen.formular(k, "folge", a, stand)
            + loeschen.knopf(k, "folge", a, stand)
            + '</article>')


async def bauen(k: Kontext) -> tuple[str, str]:
    k.hinweis = k.t(TEXTE, "hinweis")
    k.aktionen = bestellen.folge_aktionen(k)
    folgen = await run_in_threadpool(daten.podcast, k.firma)
    stand = None
    if any(a.get("status") == "fertig" for a in folgen):
        try:
            stand = teilen.je_auftrag(await run_in_threadpool(daten.geteilt, str(k.firma), "folge"))
        except daten.DatenFehler:
            stand = None
    karten = "".join(karte(k, a, stand) for a in folgen)
    inhalt = f'<div class="karten">{karten}</div>' if karten else f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>'
    fehlgeschlagen = sum(1 for a in folgen if a.get("status") in loeschen.FEHLGESCHLAGEN)
    return k.t(TEXTE, "titel"), (bestellen.meldung(k) + teilen.meldung(k) + loeschen.meldung(k)
                                 + bestellen.folge_formular(k)
                                 + f'<p class="meta">{e(k.t(TEXTE, "anhoeren"))}</p>'
                                 f'<h2>{e(k.t(TEXTE, "folgen"))}</h2>'
                                 + loeschen.sammel(k, "folge", fehlgeschlagen) + inhalt)

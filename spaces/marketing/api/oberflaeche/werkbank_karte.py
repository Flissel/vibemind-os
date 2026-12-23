"""Karte "Vorgemerkt" ueber dem Chat der Pruefseite (22.12.2026): was der Chat fuer das offene Video nur vorgemerkt hat
(Wuensche und "Nur Ton neu"), und das Ja des Betreibers dazu.

- karte_html: leeres Geruest (hidden), das seite_bauen an Kontext.chat_karte gibt; gefuellt wird es im Browser.
- GET /oberflaeche/werkbank/karte.js: das Skript dazu.
- GET /oberflaeche/werkbank/{aid}/karte.json: Zeilen, Kosten, Marke und der gespeicherte Wunsch jeder Szene.
- POST /oberflaeche/werkbank/{aid}/karte/ja: wendet an, aber nur, was zur Marke der gesehenen Karte gehoert. Das kann
  einige Sekunden dauern (ist das Video belegt, wartet die Datenbank bis zu 5).

Zugang, X-CSRF und Firma wie die Wege der Chat-Leiste (assistent); die Firma kommt nie aus dem Koerper. Ohne Migration
118 antworten beide Wege 503, die Pruefseite laedt trotzdem: sie liest hier nichts."""
from __future__ import annotations

from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import assistent, daten, huelle, werkbank
from spaces.marketing.api.oberflaeche import werkbank_pruefen as pruefen
from spaces.marketing.api.oberflaeche.huelle import Kontext, e

SKRIPT = f"{pruefen.SEITE}/karte.js"
SKRIPT_DATEI = Path(__file__).resolve().parent / "werkbank_karte.js"
MARKE_MAX = 64                 # wie pult_vorgemerkt_anwenden
KOERPER_MAX = 1024

TEXTE = {
    "de": {
        "titel": "Vorgemerkt",
        "szene": "Szene {nr}",
        "wunsch": "„{wunsch}“",
        "nur_ton": pruefen.TEXTE["de"]["ton_neu"],          # wie der Knopf der Seite
        "ja": "Ja, anwenden",
        "kosten_eins": "1 Szene wird neu gesprochen, das kann Geld kosten.",
        "kosten": "{n} Szenen werden neu gesprochen, das kann Geld kosten.",
        "grenze": "Die Tagesgrenze fürs Sprechen ist heute erreicht; die Szenen warten bis morgen.",
        "geaendert": "Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an.",
        "belegt": pruefen.TEXTE["de"]["e_belegt"],
        "zu": "Dieses Video lässt sich nicht mehr ändern.",
        "fehler": "Das hat gerade nicht geklappt. Bitte die Seite neu laden.",
        "offen_w": "Auf der Seite steht noch ein Wunsch, der nicht gespeichert ist. Drück erst „Wünsche speichern“.",
        "offen_t": "Auf der Seite steht noch ein eigener Text. Drück dort „Verbessern“ oder nimm ihn zurück.",
        "offen_chat": "Im Chat steht noch Text, der nicht abgeschickt ist. Schick ihn ab oder lösch ihn, dann geht es "
                      "weiter.",
        "chat_fehler": "Deine Bitte im Chat kam nicht an. Schick sie noch einmal oder lade die Seite neu.",
    },
    "en": {
        "titel": "Noted",
        "szene": "Scene {nr}",
        "wunsch": "“{wunsch}”",
        "nur_ton": pruefen.TEXTE["en"]["ton_neu"],
        "ja": "Yes, apply",
        "kosten_eins": "1 scene will be spoken again, this can cost money.",
        "kosten": "{n} scenes will be spoken again, this can cost money.",
        "grenze": "Today's speaking limit is reached; the scenes wait until tomorrow.",
        "geaendert": "Something has changed in the meantime. Please check the card again.",
        "belegt": pruefen.TEXTE["en"]["e_belegt"],
        "zu": "This video can no longer be changed.",
        "fehler": "That did not work just now. Please reload the page.",
        "offen_w": "There is an unsaved wish on the page. Press “Save wishes” first.",
        "offen_t": "There is a text of your own on the page. Press “Improve” there or undo it.",
        "offen_chat": "There is text in the chat that has not been sent. Send it or delete it, then this continues.",
        "chat_fehler": "Your message in the chat did not go through. Send it again or reload the page.",
    },
}
# Antwort von pult_vorgemerkt_anwenden mit ok false -> Satz; leer: das Vorgemerkte wurde inzwischen zurueckgenommen
ABSAGEN = {"geaendert": "geaendert", "leer": "geaendert", "belegt": "belegt"}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def karte_html(k: Kontext, aid: str) -> str:
    """Geruest der Karte. Verborgen, bis das Skript Zeilen hat; ohne Skript und ohne 118 bleibt es so."""
    hier = f"{pruefen.SEITE}/{aid}"
    return (f'<section class="chat-karte" data-karte="{e(hier)}/karte.json" data-ja="{e(hier)}/karte/ja" '
            f'data-csrf="{e(huelle.csrf_marke())}" data-t-szene="{e(k.t(TEXTE, "szene"))}" '
            f'data-t-wunsch="{e(k.t(TEXTE, "wunsch"))}" data-t-fehler="{e(k.t(TEXTE, "fehler"))}" '
            f'data-t-w="{e(k.t(TEXTE, "offen_w"))}" data-t-t="{e(k.t(TEXTE, "offen_t"))}" '
            f'data-t-c="{e(k.t(TEXTE, "offen_chat"))}" data-t-cf="{e(k.t(TEXTE, "chat_fehler"))}" '
            f'data-t-geaendert="{e(k.t(TEXTE, "geaendert"))}" '
            f'aria-labelledby="mk-karte-titel" hidden>'
            f'<h2 id="mk-karte-titel">{e(k.t(TEXTE, "titel"))}</h2><ul class="karte-zeilen"></ul>'
            '<p class="karte-kosten"></p><p class="karte-grenze" hidden></p>'
            '<p class="karte-meldung" role="status"></p>'
            f'<button type="button" class="karte-ja">{e(k.t(TEXTE, "ja"))}</button></section>')


async def skript(request: Request) -> Response:
    return pruefen.skript_antwort(request, SKRIPT_DATEI)


def _grund(s: str, schluessel: str, status: int) -> JSONResponse:
    return assistent._json({"grund": tx(s, schluessel)}, status)


def _unbekannt(s: str) -> JSONResponse:
    return assistent._json({"grund": werkbank.tx(s, "f_unbekannt")}, 404)


def _aid(request: Request) -> str | None:
    aid = str(request.path_params.get("aid", ""))
    return aid if werkbank._AID.fullmatch(aid) else None


def _zeile(z: dict, s: str) -> dict:
    """Eine vorgemerkte Szene. Mit Wunsch und Vermerk zaehlt der Wunsch: neu gesprochen wird sie ohnehin."""
    wunsch = z.get("wunsch") or ""
    return {"nr": z.get("nr"), "titel": z.get("kurz") or "", "text": wunsch or tx(s, "nur_ton"), "ton": not wunsch}


async def stand(request: Request) -> Response:
    s = huelle.sprache_von(request)
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return assistent._json({"grund": ""}, status)
    aid = _aid(request)
    if aid is None:
        return _unbekannt(s)
    firma, fehler = await assistent._firma(request, s)
    if fehler is not None:
        return fehler
    try:
        v = await run_in_threadpool(daten.werk_vorgemerkt, firma, aid)
        vorgemerkt = [] if v.get("gesendet") is True else daten._liste(v, "szenen")
        werk = await run_in_threadpool(daten.werk, firma, aid) if vorgemerkt else {}
    except daten.DatenFehler as f:
        return _unbekannt(s) if f.art == "abgelehnt" else _grund(s, "fehler", 503)
    n = len(vorgemerkt)
    kosten = "" if n == 0 else tx(s, "kosten_eins") if n == 1 else tx(s, "kosten", n=n)
    return assistent._json({
        "marke": v.get("marke"), "zeilen": [_zeile(z, s) for z in vorgemerkt], "kosten": kosten,
        "grenze": tx(s, "grenze") if pruefen.tagesgrenze_heute(werk) is not None else "",
        "entwuerfe": [{"nr": z.get("nr"), "wunsch": z.get("wunsch") or "", "marke": pruefen.text_marke(z.get("wunsch"))}
                      for z in daten._liste(v, "alle")]})


async def ja(request: Request) -> Response:
    s = huelle.sprache_von(request)
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return assistent._json({"grund": ""}, status)
    if not assistent._csrf_kopf_ok(request):
        return assistent._json({"grund": huelle.t(s, "f_csrf_text")}, 403)
    aid = _aid(request)
    if aid is None:
        return _unbekannt(s)
    marke = (await assistent._koerper(request, KOERPER_MAX)).get("marke")
    if not isinstance(marke, str) or not marke.strip() or len(marke) > MARKE_MAX:
        return _grund(s, "fehler", 422)
    firma, fehler = await assistent._firma(request, s)
    if fehler is not None:
        return fehler
    try:
        erg = await run_in_threadpool(daten.werk_vorgemerkt_anwenden, firma, aid, marke)
    except daten.DatenFehler as f:
        if f.status == 404:
            return _unbekannt(s)
        # 409: gesendet oder beendet. Sonst liegt es nicht am Klick (Datenbank weg, lehnt ab oder ohne 118)
        return _grund(s, "zu", 409) if f.status == 409 else _grund(s, "fehler", 503)
    if erg.get("ok") is True:
        n = min(werkbank._ganz(erg.get("szenen")) or 0, 999)
        return assistent._json({"ziel": f"{pruefen.SEITE}/{aid}?m=verbessern&n={n}"})
    absage = ABSAGEN.get(str(erg.get("grund")))
    return _grund(s, absage, 409) if absage else _grund(s, "fehler", 503)

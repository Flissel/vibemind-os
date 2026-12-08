"""Loeschen im Marketing-Reiter (105): Reels und Podcast-Folgen endgueltig loeschen, einzeln und alle
fehlgeschlagenen auf einmal. Vorbild: Abbrechen in bestellen.py, der Aufklapper aus teilen.py.

Jeder Eintrag, der nicht laeuft (LOESCHBAR), bekommt in seiner Karte "Löschen" als Aufklapper mit Rueckfrage;
erst der zweite Klick "Endgültig löschen" schickt das Formular. Der Reiter "Fehlgeschlagen" der Reels und die
Podcast-Seite haben dazu einen Sammelknopf, dessen Rueckfrage die Zahl nennt. Kein Skript, keine neue Seite.

Loeschen kostet nichts: es steht NICHT hinter dem Kosten-Schalter (MARKETING_BESTELLEN), aber hinter
denselben Schutz wie jedes andere Formular (Schluessel, CSRF, Firma aus dem Cookie). Der Sammelknopf ist dazu an
die Firma gebunden, fuer die seine Rueckfrage gezeigt wurde (verstecktes Feld "firma"). Geschrieben wird nur
ueber die Pult-Wege in api/loeschen.py; welche Eintraege sich loeschen lassen, entscheidet dort die
Datenbank (Migration 105). Eine Absage (ok false mit Grund) zeigt diese Seite als Ablehnung mit dem
uebersetzten Grund, nicht als Fehler."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, daten, huelle
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

LOESCHBAR = ("fertig", "fehler", "abgebrochen")
FEHLGESCHLAGEN = ("fehler", "abgebrochen")
REELS, PODCAST = f"{PFAD}/reels", f"{PFAD}/podcast"
REITER = ("fertig", "arbeit", "fehler", "archiv")      # wie reels.REITER
FORM_GRENZE = 8 * 1024
GRUENDE = ("unbekannt", "laeuft", "neubau", "auftrag")  # Absagen von marketing.*_loeschen (Migration 105)
GETEILT_LAEUFT = ("offen", "angenommen")                # Versandauftrag noch bei Sales in Arbeit

TEXTE = {
    "de": {
        "loeschen": "Löschen",
        "frage": "Wirklich löschen? Das lässt sich nicht zurückholen.",
        "frage_sales": "Die Datei bei Sales bleibt, damit der Entwurf dort weiter geht.",
        "los": "Endgültig löschen",
        "alle": "Alle fehlgeschlagenen löschen",
        "alle_frage": "{n} fehlgeschlagene und abgebrochene Einträge löschen? Das lässt sich nicht zurückholen.",
        "alle_frage_sales": "Dateien, die Sales noch braucht, bleiben dort.",
        "alle_los": "Alle {n} endgültig löschen",
        "geloescht": "Gelöscht.",
        "aufgeraeumt_0": "Es gab nichts zu löschen.",
        "aufgeraeumt_1": "1 Eintrag gelöscht.",
        "aufgeraeumt_n": "{n} Einträge gelöscht.",
        "g_unbekannt": "Diesen Eintrag gibt es bei dieser Firma nicht mehr.",
        "g_laeuft": "Der Auftrag läuft noch. Bitte erst abbrechen.",
        "g_neubau": "Für dieses Reel läuft gerade ein neuer Bau. Danach lässt es sich löschen.",
        "g_auftrag": "Das Reel gehört zu einem laufenden Auftrag aus Sales. Danach lässt es sich löschen.",
        "g_sonst": "Das Löschen hat nicht geklappt. Bitte noch einmal versuchen.",
        "g_firma": "Die Firma wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal bestätigen.",
    },
    "en": {
        "loeschen": "Delete",
        "frage": "Really delete? This can't be undone.",
        "frage_sales": "The file at Sales stays so the draft there keeps working.",
        "los": "Delete for good",
        "alle": "Delete all failed",
        "alle_frage": "Delete {n} failed and cancelled items? This can't be undone.",
        "alle_frage_sales": "Files that Sales still needs stay there.",
        "alle_los": "Delete all {n} for good",
        "geloescht": "Deleted.",
        "aufgeraeumt_0": "There was nothing to delete.",
        "aufgeraeumt_1": "1 item deleted.",
        "aufgeraeumt_n": "{n} items deleted.",
        "g_unbekannt": "This item no longer exists for this company.",
        "g_laeuft": "This job is still running. Please cancel it first.",
        "g_neubau": "A rebuild of this reel is in progress. You can delete it afterwards.",
        "g_auftrag": "This reel belongs to a running Sales job. You can delete it afterwards.",
        "g_sonst": "Deleting didn't work. Please try again.",
        "g_firma": "The company was switched in the meantime. Please reload the page and confirm again.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def _seite(art: str) -> str:
    return REELS if art == "reel" else PODCAST


def _geteilt(stand: dict | None, aid: str) -> bool:
    """Laeuft fuer diesen Eintrag noch ein Versandauftrag bei Sales (stand aus teilen.je_auftrag)?"""
    if not isinstance(stand, dict):
        return False
    return any(isinstance(z, dict) and z.get("status") in GETEILT_LAEUFT for z in stand.get(aid) or [])


def knopf(k: Kontext, art: str, a: dict, stand: dict | None = None, reiter: str = "",
          bei_sales: frozenset | set | None = frozenset()) -> str:
    """In der Karte: "Löschen" als Aufklapper mit Rueckfrage, nur fuer Eintraege, die nicht laufen.

    bei_sales: IDs, deren Datei bei Sales bleibt (marketing.video_sales_behaelt, z. B. Reel aus einem
    Sales-Auftrag). None heisst "unbekannt": dann fuer Reels gar kein Knopf, denn niemand soll endgueltig
    loeschen, ohne zu wissen, was liegen bleibt (faengt auch ab, dass Migration 105 noch fehlt)."""
    aid, st = str(a.get("id") or ""), str(a.get("status") or "")
    if not bestellen._gueltige_id(aid) or st not in LOESCHBAR:
        return ""
    if art == "reel" and bei_sales is None:
        return ""
    feld = (f'<input type="hidden" name="reiter" value="{e(reiter)}">'
            if art == "reel" and reiter in REITER else "")
    bleibt = _geteilt(stand, aid) or aid in (bei_sales or ())
    sales = f'<p class="meta">{e(k.t(TEXTE, "frage_sales"))}</p>' if bleibt else ""
    return (f'<details class="aufklapp loeschen"><summary>{e(k.t(TEXTE, "loeschen"))}</summary>'
            f'<form method="post" action="{e(_seite(art))}/{e(aid)}/loeschen" class="anlegen">{bestellen._csrf()}'
            f'{feld}<p class="meta">{e(k.t(TEXTE, "frage"))}</p>{sales}'
            f'<button type="submit" class="gefahr">{e(k.t(TEXTE, "los"))}</button></form></details>')


def sammel(k: Kontext, art: str, anzahl: int, sales: bool | None = False) -> str:
    """Sammelknopf "Alle fehlgeschlagenen löschen"; die Rueckfrage nennt die Zahl. Das Formular traegt die Firma,
    fuer die die Seite gezeigt wurde: wechselt sie inzwischen (anderer Tab), lehnt der POST ab, statt die
    fehlgeschlagenen der anderen Firma zu loeschen. sales wie bei knopf: True = mindestens eine Datei bleibt bei
    Sales (ein Satz mehr), None = unbekannt, dann fuer Reels kein Sammelknopf."""
    if anzahl <= 0 or (art == "reel" and sales is None):
        return ""
    satz = f'<p class="meta">{e(k.t(TEXTE, "alle_frage_sales"))}</p>' if sales else ""
    return (f'<details class="aufklapp loeschen alle"><summary>{e(k.t(TEXTE, "alle"))}</summary>'
            f'<form method="post" action="{e(_seite(art))}/aufraeumen" class="anlegen">{bestellen._csrf()}'
            f'<input type="hidden" name="firma" value="{e(str(k.firma or ""))}">'
            f'<p class="meta">{e(k.t(TEXTE, "alle_frage", n=anzahl))}</p>{satz}'
            f'<button type="submit" class="gefahr">{e(k.t(TEXTE, "alle_los", n=anzahl))}</button></form></details>')


def meldung(k: Kontext) -> str:
    q = k.request.query_params
    if q.get("geloescht") == "1":
        return f'<p class="erfolg">{e(k.t(TEXTE, "geloescht"))}</p>'
    roh = q.get("aufgeraeumt") or ""
    if not (1 <= len(roh) <= 4 and roh.isascii() and roh.isdigit()):
        return ""
    n = int(roh)
    if n <= 1:
        return f'<p class="erfolg">{e(k.t(TEXTE, f"aufgeraeumt_{n}"))}</p>'
    return f'<p class="erfolg">{e(k.t(TEXTE, "aufgeraeumt_n", n=n))}</p>'


# --- POST-Wege ----------------------------------------------------------------------------------------

async def _anfang(request: Request) -> tuple[Response | None, str, dict, str | None]:
    """Schluessel, CSRF, Firma wie bestellen._anfang(kostet=False): Loeschen kostet nichts, kein Schalter."""
    return await huelle.formular_mit_firma(request, FORM_GRENZE)


def _absage(s: str, antwort: dict) -> Response:
    grund = str(antwort.get("grund") or "")
    return huelle.abgelehnt(s, tx(s, "g_" + grund if grund in GRUENDE else "g_sonst"))


async def _einzeln(request: Request, art: str, aid: str) -> tuple[Response | None, dict]:
    """(Antwort bei Fehler oder Absage, Formular). Eine kaputte id fragt die Daten gar nicht erst."""
    fehler, s, form, firma = await _anfang(request)
    if fehler is not None:
        return fehler, form
    if not bestellen._gueltige_id(aid):
        return huelle.abgelehnt(s, tx(s, "g_unbekannt")), form
    try:
        antwort = await run_in_threadpool(daten.reel_loeschen if art == "reel" else daten.folge_loeschen,
                                          str(firma), aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f), form
    if antwort.get("ok") is not True:
        return _absage(s, antwort), form
    return None, form


async def reel_loeschen(request: Request, aid: str) -> Response:
    fehler, form = await _einzeln(request, "reel", aid)
    if fehler is not None:
        return fehler
    reiter = str(form.get("reiter") or "")
    reiter = reiter if reiter in REITER else "fertig"
    return RedirectResponse(f"{REELS}?reiter={reiter}&geloescht=1", status_code=303)


async def folge_loeschen(request: Request, aid: str) -> Response:
    fehler, _form = await _einzeln(request, "folge", aid)
    if fehler is not None:
        return fehler
    return RedirectResponse(f"{PODCAST}?geloescht=1", status_code=303)


async def _aufraeumen(request: Request, art: str) -> tuple[Response | None, int]:
    fehler, s, form, firma = await _anfang(request)
    if fehler is not None:
        return fehler, 0
    # nur fuer die Firma, fuer die die Rueckfrage gezeigt wurde; fehlt das Feld oder ist es leer: auch ablehnen
    gezeigt = form.get("firma")
    if not isinstance(gezeigt, str) or not gezeigt or gezeigt != firma:
        return huelle.abgelehnt(s, tx(s, "g_firma")), 0
    try:
        n = await run_in_threadpool(daten.reels_aufraeumen if art == "reel" else daten.folgen_aufraeumen,
                                    str(firma))
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f), 0
    return None, n


async def reels_aufraeumen(request: Request) -> Response:
    fehler, n = await _aufraeumen(request, "reel")
    if fehler is not None:
        return fehler
    return RedirectResponse(f"{REELS}?reiter=fehler&aufgeraeumt={n}", status_code=303)


async def folgen_aufraeumen(request: Request) -> Response:
    fehler, n = await _aufraeumen(request, "folge")
    if fehler is not None:
        return fehler
    return RedirectResponse(f"{PODCAST}?aufgeraeumt={n}", status_code=303)

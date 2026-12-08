"""Reels und Podcast-Folgen endgueltig loeschen (Pult-Wege, 08.12.2026).

Die Regeln stehen in Migration 105 (db/105_reels_folgen_loeschen.sql): nur der eigene Mandant, nur Erledigtes,
kein laufender Neubau oder offener Auftrag; eine Absage ist ``{"ok": false, "grund": ...}`` (HTTP 200, keine
Datei wird angefasst). Diese Schicht ruft nur die Funktionen der Migration auf (die vier Loeschfunktionen und
lesend ``video_sales_behaelt`` fuer die Rueckfrage), nie eigenes SQL auf Tabellen, und je Anfrage genau eine.

Danach entfernt ``medienablage.entfernen`` die Dateien aus der Liste ``dateien``: immer aus der eigenen Ablage der
Firma, aus der Ablage der Laeden nur, wenn Sales sie nicht mehr braucht (``sales_behaelt`` ausdruecklich falsch).

Die Zuordnung Datei -> Firma (``marketing.medien_mandant``) bleibt IMMER stehen: keine Zeile hiesse "fuer alle
Firmen sichtbar", und eine zweite API-Instanz auf einem anderen Rechner (eigener Medienordner, dieselbe Datenbank)
kann noch eine Kopie der Datei haben - "hier nicht mehr da" beweist dort nichts. Eine verwaiste Zeile schadet nicht;
Zeilen gehen nur mit der Firma selbst (094).

Spur bei Teilfehlern (nur Art, Kurz-id oder Firma und Zahlen, nie Titel, Dateiname oder Pfad): fehlt eine Datei im
vorhandenen Ordner der Firma, obwohl sie dort liegen sollte, und wenn die Antwort der DB-Funktion unbrauchbar ist,
nachdem sie schon gelaufen ist (503).

Schluessel: X-Pult-Key (MARKETING_PULT_KEY) wie alle Pult-Wege."""
from __future__ import annotations

import json
import logging
import os

from fastapi import APIRouter, Body, Header, HTTPException

from spaces.marketing.api import medienablage
from spaces.marketing.api.pult import _lesen_einer, _mandant_pflicht, _schluessel, _schreiben, _uuid_oder_404, lit

log = logging.getLogger(__name__)

pult_router = APIRouter(prefix="/api/pult")

# art -> Vorsatz der DB-Funktion (<vorsatz>_loeschen, <vorsatz>_loeschen_fehlgeschlagene)
ARTEN = {"reel": "video", "folge": "ton"}
_NICHT_ERREICHBAR = "Marketing-Datenbank nicht erreichbar"


def _unbrauchbar(art: str, m: str) -> HTTPException:
    """Die DB-Funktion ist gelaufen, ihre Antwort aber unbrauchbar: Eintraege koennen weg sein, Dateien liegen
    noch. Eine Spur (Art und Firma), damit sich Reste finden lassen; dann 503."""
    log.warning("Loeschen: %s der Firma %s - Antwort der Datenbank unbrauchbar, Dateien nicht angefasst", art, m)
    return HTTPException(503, _NICHT_ERREICHBAR)


def _ergebnis(roh, art: str, m: str) -> dict:
    """jsonb der DB-Funktion als dict (psql liefert es auch als JSON-Text); alles andere -> 503."""
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    if not isinstance(roh, dict):
        raise _unbrauchbar(art, m)
    return roh


def _namen(liste) -> list[str]:
    return [n for n in liste if isinstance(n, str)] if isinstance(liste, list) else []


def _behaelt(eintrag: dict) -> bool:
    # Nur ein ausdrueckliches false gibt die Datei der Laeden frei: Loeschen ist endgueltig, im Zweifel bleibt sie
    return eintrag.get("sales_behaelt") is not False


def _entfernen(m: str, dateien: list[str], behaelt: bool) -> tuple[int, int]:
    """(entfernte Dateien insgesamt, Namen mit mindestens einem Treffer)."""
    zahl = getroffen = 0
    for name in dateien:
        k = medienablage.entfernen(m, name, auch_laeden=not behaelt)
        zahl += k
        getroffen += k > 0
    return zahl, getroffen


def _eigener_ordner_da(m: str) -> bool:
    """Gibt es den Ordner der Firma in der eigenen Ablage? Nur dann muss dort je Name eine Kopie gelegen haben."""
    w = medienablage.wurzel()
    return w is not None and medienablage.firma_ok(m) and os.path.isdir(os.path.join(w, m))


def _einzeln(art: str, aid: str, payload: dict, x_pult_key: str | None) -> dict:
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    a = _uuid_oder_404(aid)
    vorsatz = ARTEN[art]
    zeile = _schreiben(lambda: f"SELECT marketing.{vorsatz}_loeschen({lit(a)}::uuid, {lit(m)}) AS ergebnis")
    erg = _ergebnis(zeile.get("ergebnis"), art, m)
    if erg.get("ok") is not True:
        return {"ok": False, "grund": str(erg.get("grund") or "")}
    behaelt = _behaelt(erg)
    dateien = _namen(erg.get("dateien"))
    n, getroffen = _entfernen(m, dateien, behaelt)
    if getroffen < len(dateien) and _eigener_ordner_da(m):
        log.warning("Loeschen: %s %s der Firma %s - Dateien erwartet %d, entfernt %d", art, a[:8], m,
                    len(dateien), getroffen)
    log.info("Loeschen: %s %s der Firma %s, %d Datei(en) entfernt", art, a[:8], m, n)
    return {"ok": True, "grund": "", "dateien_entfernt": n, "sales_behaelt": behaelt}


def _aufraeumen(art: str, payload: dict, x_pult_key: str | None) -> dict:
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    vorsatz = ARTEN[art]
    zeile = _schreiben(lambda: f"SELECT marketing.{vorsatz}_loeschen_fehlgeschlagene({lit(m)}) AS ergebnis")
    erg = _ergebnis(zeile.get("ergebnis"), art, m)
    anzahl, eintraege = erg.get("anzahl"), erg.get("eintraege")
    # erst pruefen, dann Dateien anfassen: ein unklares Ergebnis entfernt nichts
    if isinstance(anzahl, bool) or not isinstance(anzahl, int) or not isinstance(eintraege, list):
        raise _unbrauchbar(art, m)
    k = erwartet = getroffen = 0
    for e in eintraege:
        if not isinstance(e, dict):
            continue
        dateien = _namen(e.get("dateien"))
        n, g = _entfernen(m, dateien, _behaelt(e))
        k, erwartet, getroffen = k + n, erwartet + len(dateien), getroffen + g
    if getroffen < erwartet and _eigener_ordner_da(m):
        log.warning("Loeschen: fehlgeschlagene %s der Firma %s - Dateien erwartet %d, entfernt %d", art, m,
                    erwartet, getroffen)
    log.info("Loeschen: %d fehlgeschlagene %s der Firma %s, %d Datei(en) entfernt", anzahl, art, m, k)
    return {"anzahl": anzahl, "dateien_entfernt": k}


@pult_router.post("/video/{aid}/loeschen")
def pult_reel_loeschen(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Body: mandant. Antwort {ok, grund, dateien_entfernt, sales_behaelt}; Absage {ok: false, grund}."""
    return _einzeln("reel", aid, payload, x_pult_key)


@pult_router.post("/ton/{aid}/loeschen")
def pult_folge_loeschen(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Body: mandant. Antwort {ok, grund, dateien_entfernt, sales_behaelt}; Absage {ok: false, grund}."""
    return _einzeln("folge", aid, payload, x_pult_key)


@pult_router.post("/video/loeschen-fehlgeschlagene")
def pult_reels_aufraeumen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Alle fehlgeschlagenen Reels (fehler, abgebrochen) der Firma loeschen. Antwort {anzahl, dateien_entfernt}."""
    return _aufraeumen("reel", payload, x_pult_key)


@pult_router.post("/ton/loeschen-fehlgeschlagene")
def pult_folgen_aufraeumen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Alle fehlgeschlagenen Folgen (fehler, abgebrochen) der Firma loeschen. Antwort {anzahl, dateien_entfernt}."""
    return _aufraeumen("folge", payload, x_pult_key)


# GET mit zwei festen Teilen: trifft keinen Weg aus video.py (GET "", /bilder, /material; POST /{aid}/...)
@pult_router.get("/video/loeschen/bleibt-bei-sales")
def pult_reels_bleiben_bei_sales(mandant: str | None = None, x_pult_key: str | None = Header(None)):
    """Lesend: erledigte Reels der Firma, deren Datei beim Loeschen bei Sales bleibt. Antwort {ids: [uuid, ...]}.
    Eine unbrauchbare Antwort der Datenbank ist 503, nie eine geratene (leere) Liste."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    zeile = _lesen_einer(lambda: f"SELECT marketing.video_sales_behaelt({lit(m)}) AS ergebnis")
    roh = zeile.get("ergebnis") if isinstance(zeile, dict) else None
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    if not isinstance(roh, list) or not all(isinstance(i, str) for i in roh):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"ids": roh}

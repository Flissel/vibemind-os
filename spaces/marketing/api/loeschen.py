"""Reels und Podcast-Folgen endgueltig loeschen (Pult-Wege, 08.12.2026).

Die Regeln stehen in Migration 105 (db/105_reels_folgen_loeschen.sql): nur der eigene Mandant, nur Erledigtes,
kein laufender Neubau oder offener Auftrag; eine Absage ist ``{"ok": false, "grund": ...}`` (HTTP 200, keine
Datei wird angefasst). Diese Schicht ruft nur die fuenf Funktionen der Migration auf, nie eigenes SQL auf Tabellen.

Danach entfernt ``medienablage.entfernen`` die Dateien aus der Liste ``dateien``: immer aus der eigenen Ablage der
Firma, aus der Ablage der Laeden nur, wenn Sales sie nicht mehr braucht (``sales_behaelt`` ausdruecklich falsch).
Erst wenn eine Datei nachweislich nicht mehr bei den Laeden liegt, geht ihre Zuordnung Datei -> Firma weg
(``medien_zuordnung_loeschen``) - keine Zeile hiesse dort "fuer alle Firmen sichtbar".

Schluessel: X-Pult-Key (MARKETING_PULT_KEY) wie alle Pult-Wege."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Body, Header, HTTPException

from spaces.marketing.api import medienablage
from spaces.marketing.api.pult import _mandant_pflicht, _schluessel, _schreiben, _uuid_oder_404, lit

log = logging.getLogger(__name__)

pult_router = APIRouter(prefix="/api/pult")

# art -> Vorsatz der DB-Funktion (<vorsatz>_loeschen, <vorsatz>_loeschen_fehlgeschlagene)
ARTEN = {"reel": "video", "folge": "ton"}
_NICHT_ERREICHBAR = "Marketing-Datenbank nicht erreichbar"


def _ergebnis(roh) -> dict:
    """jsonb der DB-Funktion als dict (psql liefert es auch als JSON-Text); alles andere -> 503."""
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    if not isinstance(roh, dict):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return roh


def _namen(liste) -> list[str]:
    return [n for n in liste if isinstance(n, str)] if isinstance(liste, list) else []


def _behaelt(eintrag: dict) -> bool:
    # Nur ein ausdrueckliches false gibt die Datei der Laeden frei: Loeschen ist endgueltig, im Zweifel bleibt sie
    return eintrag.get("sales_behaelt") is not False


def _entfernen(m: str, dateien: list[str], behaelt: bool) -> int:
    return sum(medienablage.entfernen(m, name, auch_laeden=not behaelt) for name in dateien)


def _zuordnung_freigeben(m: str, kandidaten: list[str]) -> None:
    """Zuordnung Datei -> Firma nur fuer Dateien, die nachweislich nicht mehr bei den Laeden liegen. Scheitert der
    Aufruf, bleibt die Zeile stehen (Datei bleibt firmenprivat); der Eintrag ist schon geloescht, also kein Fehler."""
    frei = [n for n in dict.fromkeys(kandidaten) if medienablage.fehlt_in_laeden(n)]
    if not frei:
        return
    try:
        _schreiben(lambda: f"SELECT marketing.medien_zuordnung_loeschen({lit(m)}, "
                           f"ARRAY[{', '.join(lit(n) for n in frei)}]::text[]) AS ergebnis")
    except Exception:  # auch HTTPException aus _schreiben
        log.warning("Loeschen: Zuordnung von %d Datei(en) der Firma %s nicht entfernt", len(frei), m)


def _einzeln(art: str, aid: str, payload: dict, x_pult_key: str | None) -> dict:
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    a = _uuid_oder_404(aid)
    vorsatz = ARTEN[art]
    zeile = _schreiben(lambda: f"SELECT marketing.{vorsatz}_loeschen({lit(a)}::uuid, {lit(m)}) AS ergebnis")
    erg = _ergebnis(zeile.get("ergebnis"))
    if erg.get("ok") is not True:
        return {"ok": False, "grund": str(erg.get("grund") or "")}
    behaelt = _behaelt(erg)
    dateien = _namen(erg.get("dateien"))
    n = _entfernen(m, dateien, behaelt)
    if not behaelt:
        _zuordnung_freigeben(m, dateien)
    log.info("Loeschen: %s %s der Firma %s, %d Datei(en) entfernt", art, a[:8], m, n)
    return {"ok": True, "grund": "", "dateien_entfernt": n, "sales_behaelt": behaelt}


def _aufraeumen(art: str, payload: dict, x_pult_key: str | None) -> dict:
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    vorsatz = ARTEN[art]
    zeile = _schreiben(lambda: f"SELECT marketing.{vorsatz}_loeschen_fehlgeschlagene({lit(m)}) AS ergebnis")
    erg = _ergebnis(zeile.get("ergebnis"))
    anzahl, eintraege = erg.get("anzahl"), erg.get("eintraege")
    # erst pruefen, dann Dateien anfassen: ein unklares Ergebnis entfernt nichts
    if isinstance(anzahl, bool) or not isinstance(anzahl, int) or not isinstance(eintraege, list):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    k, kandidaten = 0, []
    for e in eintraege:
        if not isinstance(e, dict):
            continue
        behaelt = _behaelt(e)
        dateien = _namen(e.get("dateien"))
        k += _entfernen(m, dateien, behaelt)
        if not behaelt:
            kandidaten.extend(dateien)
    _zuordnung_freigeben(m, kandidaten)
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

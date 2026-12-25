"""Verteiler und Kalender-Ausfuehrung (Spec 2026-12-25-kanaele-beliefern-design.md, 7.4 und 7.5).

Der Auftrags-Arbeiter am PC holt hier fertige Stuecke ab und gibt je passendem Kanal genau einen Versandauftrag
ab. Marketing gibt nie frei und versendet nie: der einzige Ausgang ist marketing.versandauftrag_anlegen (db/093),
eine BITTE an Sales; Entwurf, Freigabe und Senden liegen dort.

Regeln dieser Schicht:
- Alle Routen verlangen X-Bild-Key (wie die Nachbarn; der Praefix ist vom globalen X-API-Key ausgenommen).
- Schalter fail-closed: MARKETING_VERTEILER und MARKETING_KALENDER sind nur bei genau "an" an.
- Marke, Datei und Kampagne kommen immer aus der Datenbank-Zeile des Stuecks, nie aus dem Rumpf.
- Doppelung und Tagesgrenze werden in DERSELBEN Anweisung geprueft, die den Versandauftrag anlegt.
- Fehlermeldungen und Protokoll nennen nie Texte, nur Art, Kennung, Kanal, Marke und feste Woerter."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Body, Header, HTTPException

from spaces.marketing.api.bilder import _bild_schluessel
from spaces.marketing.api.pult import _schreiben, lit
from spaces.marketing.claw import kanaele

router = APIRouter(prefix="/api/verteiler/arbeiter")

QUELLE = "verteiler"
ZONE = "Europe/Berlin"
_KENNUNG = re.compile(r"^[0-9a-f-]{1,64}$")

# Art -> Leser: Kennung -> Stueck aus der Datenbank oder None. Ein Stueck ist ein dict mit
# art, kennung, marke, titel, texte {titel, text_lang, text_kurz}, medium ({name, art, bytes, dauer_s, hochkant}
# oder None), zeigt_person, kampagne (Name oder ""). Die Leser fuellen die Tasks 3 bis 5.
LESER: dict[str, Callable[[str], dict | None]] = {}


def _schalter(name: str) -> bool:
    return os.environ.get(name, "").strip() == "an"


def verteiler_an() -> bool:
    return _schalter("MARKETING_VERTEILER")


def kalender_an() -> bool:
    return _schalter("MARKETING_KALENDER")


def marken() -> dict[str, kanaele.Marke]:
    return kanaele.marken_lesen(os.environ.get("MARKETING_VERTEILER_MARKEN"))


def stichtag() -> str | None:
    """MARKETING_VERTEILER_AB als ISO 8601 mit Zone; ohne Zone, leer oder unlesbar: None (dann nichts)."""
    roh = os.environ.get("MARKETING_VERTEILER_AB", "").strip()
    if not roh:
        return None
    try:
        wann = datetime.fromisoformat(roh.replace("Z", "+00:00") if roh.endswith("Z") else roh)
    except ValueError:
        return None
    if wann.tzinfo is None or wann.utcoffset() is None:
        return None
    return wann.isoformat()


def tag_je_marke() -> int:
    roh = os.environ.get("MARKETING_VERTEILER_TAG_JE_MARKE", "").strip()
    try:
        wert = int(roh)
    except ValueError:
        return kanaele.TAG_VORGABE
    return wert if 0 <= wert <= kanaele.TAG_MAX else kanaele.TAG_VORGABE


def quelle(marke: str, art: str, kennung: str) -> str:
    return f"{QUELLE}:{marke}:{art}:{kennung}"


def _medium(st: dict) -> kanaele.Medium | None:
    m = st.get("medium")
    if not isinstance(m, dict) or not isinstance(m.get("name"), str) or m.get("art") not in ("bild", "video"):
        return None
    try:
        groesse = int(m.get("bytes") or 0)
    except (TypeError, ValueError):
        return None
    dauer = m.get("dauer_s")
    dauer = float(dauer) if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) else None
    hochkant = m.get("hochkant") if isinstance(m.get("hochkant"), bool) else None
    return kanaele.Medium(name=m["name"], art=m["art"], bytes=groesse, dauer_s=dauer, hochkant=hochkant)


def offene_kanaele(st: dict) -> list[tuple[str, bool]]:
    """Kanaele des Stuecks nach Tabelle, Einstellung seiner Marke und Medium (ohne Blick auf schon Abgegebenes)."""
    m = marken().get(str(st.get("marke") or ""))
    if m is None:
        return []
    return kanaele.passende_kanaele(str(st.get("art") or ""), m.kanaele, _medium(st))


def _stueck(art: str, kennung: str) -> dict | None:
    leser = LESER.get(art)
    if leser is None:
        return None
    st = leser(kennung)
    if not isinstance(st, dict) or not st.get("marke"):
        return None
    return {**st, "art": art, "kennung": kennung}


def _heute_sql(spalte: str) -> str:
    return f"({spalte} AT TIME ZONE '{ZONE}')::date = (now() AT TIME ZONE '{ZONE}')::date"


def _abgeben_sql(st: dict, kanal: str, nachricht: str, betreff: str, grenze: int) -> str:
    """EINE Anweisung: schon da (gleiche quelle und Kanal, oder gleiche Datei und Kanal, auch vom Teilen von Hand)
    -> schon_da; neue quelle und die Marke hat heute schon `grenze` verschiedene quellen -> tagesgrenze; sonst die
    DB-Funktion. CASE wertet den ELSE-Zweig mit der volatilen Funktion nur aus, wenn beides nicht greift."""
    q = quelle(str(st["marke"]), str(st["art"]), str(st["kennung"]))
    datei = str(st.get("_datei") or "")
    vorsatz = f"{QUELLE}:{st['marke']}:"
    doppel = f"quelle = {lit(q)}" + (f" OR medien_datei = {lit(datei)}" if datei else "")
    return (
        "SELECT CASE "
        f"WHEN EXISTS (SELECT 1 FROM marketing.versandauftraege WHERE kanal = {lit(kanal)} AND ({doppel})) "
        """THEN '{"ok": false, "grund": "schon_da"}'::jsonb """
        f"WHEN NOT EXISTS (SELECT 1 FROM marketing.versandauftraege WHERE quelle = {lit(q)}) "
        f"AND (SELECT count(DISTINCT quelle) FROM marketing.versandauftraege "
        f"WHERE left(quelle, {len(vorsatz)}) = {lit(vorsatz)} AND {_heute_sql('created_at')}) >= {int(grenze)} "
        """THEN '{"ok": false, "grund": "tagesgrenze"}'::jsonb """
        f"ELSE marketing.versandauftrag_anlegen({lit(kanal)}, '', {lit(nachricht)}, {lit(betreff)}, "
        f"{lit(datei)}, {lit(str(st.get('kampagne') or ''))}, {lit(q)}) END AS r")


def _ergebnis(roh) -> dict:
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    if not isinstance(roh, dict):
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    if roh.get("ok") is True:
        return {"ok": True, "id": str(roh.get("id") or ""), "wiederholung": roh.get("wiederholung") is True}
    return {"ok": False, "grund": str(roh.get("grund") or "abgelehnt")[:300]}


def _nein(grund: str) -> dict:
    return {"ok": False, "grund": grund}


def _text(payload: dict, feld: str, maximal: int) -> str:
    wert = payload.get(feld)
    if not isinstance(wert, str) or not 1 <= len(wert.strip()) <= maximal:
        raise HTTPException(422, f"{feld}: 1 bis {maximal} Zeichen")
    return wert.strip()


def _kennung(wert) -> str:
    if not isinstance(wert, str) or not _KENNUNG.match(wert):
        raise HTTPException(404, "Unbekanntes Stueck")
    return wert


@router.post("/abgeben")
def abgeben(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Rumpf {art, kennung, kanal, nachricht, betreff}. Ein Versandauftrag fuer genau diesen Kanal, wenn alles
    passt. Absagen sind 200 mit ok=false und festem Grund (aus, unbekannt, kanal_nicht_erlaubt, schon_da,
    tagesgrenze) oder dem Grund der DB-Funktion; zu lange Texte 422, unbekanntes Stueck 404."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an():
        return _nein("aus")
    art, kanal = payload.get("art"), payload.get("kanal")
    if not isinstance(art, str) or art not in kanaele.ARTEN or not isinstance(kanal, str) \
            or kanal not in kanaele.KANAELE:
        return _nein("unbekannt")
    st = _stueck(art, _kennung(payload.get("kennung")))
    if st is None:
        raise HTTPException(404, "Unbekanntes Stueck")
    passend = dict(offene_kanaele(st))
    if kanal not in passend:
        return _nein("kanal_nicht_erlaubt")
    mit_medium = passend[kanal]
    nachricht = _text(payload, "nachricht", kanaele.grenze(kanal, mit_medium))
    betreff = _text(payload, "betreff", kanaele.KANAELE[kanal].titel_max or kanaele.BETREFF_MAX)
    grenze = tag_je_marke()
    if grenze <= 0:
        return _nein("tagesgrenze")
    medium = _medium(st)
    st["_datei"] = medium.name if (mit_medium and medium is not None) else ""
    zeile = _schreiben(lambda: _abgeben_sql(st, kanal, nachricht, betreff, grenze))
    return _ergebnis(zeile.get("r"))

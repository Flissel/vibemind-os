"""Lesewege des Agenten im gemeinsamen Chat (Plan 2026-12-09-mk-projektleiter-stufe2, Task 4): /api/agent/chat/...
Nur GET, nur lesen, Header X-Agent-Key (bilder._agent_schluessel), Query `firma` Pflicht. Zuerst _aktive_firma:
unbekannt oder inaktiv -> 404, bevor irgendetwas gelesen wird. Gelesen wird ueber die Lesefunktionen der
Oberflaeche (oberflaeche.daten), die die Pult-Wege mit allen Parametern aufrufen; ein Stueck einer fremden Firma
ist 404. Jede Antwort geht durch _kuerzen (hoechstens 50 Eintraege je Liste, 4000 Zeichen je Text, 40 000 Zeichen
JSON, nie stumm: "gekuerzt"; der Schluessel `pflichtteil` faellt ueberall weg). Ausnahme: der Wunsch-Entwurf einer
Szene kommt immer ganz (hoechstens 2000 Zeichen) und zaehlt nicht mit.

stueck_gehoert ist die Lesart fuer die Bitten (Task 5): gehoert ein Stueck des Seitenbezugs der Firma, auch wenn es
in keiner Liste steht. Dieses Modul importiert nichts aus chat_bitten (Kreisimport mit Task 5)."""
from __future__ import annotations

import datetime as _dt
import json
import logging
import re
import uuid as _uuid
from typing import Callable

from fastapi import APIRouter, Header, HTTPException, Query

from spaces.marketing.api.bilder import _agent_schluessel
from spaces.marketing.api.oberflaeche import daten
from spaces.marketing.api.oberflaeche import werkbank as _werkbank_seite
from spaces.marketing.api.plan import _mandant as _firma_pruefen
from spaces.marketing.api.pult import _lesen_einer, lit
from spaces.marketing.api.werkbank import AN, ART, zeilen_lf

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent/chat")

TEXT_MAX, LISTE_MAX, ANTWORT_MAX = 4000, 50, 40_000
TAGE_VORGABE, TAGE_MAX, WARTET_TAGE = 60, 120, 60
# Stufen, falls die Antwort mit den festen Grenzen noch zu gross ist: erst kuerzere Texte, dann kuerzere Listen
_STUFEN = ((TEXT_MAX, LISTE_MAX), (2000, LISTE_MAX), (1000, LISTE_MAX), (500, LISTE_MAX), (250, LISTE_MAX),
           (250, 20), (120, 20), (120, 10), (60, 10), (60, 5), (30, 5), (30, 2))
_WEG = frozenset({"pflichtteil"})
_NICHT_DA = re.compile(r"\b404\b|unbekannt|gibt es .*nicht|noch kein", re.IGNORECASE)
_MONAT = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
# Tabelle je Stueck: dieselbe, die die Pult-Liste des Bereichs liest (kampagnen.pult_lesen, pult.inhalte,
# video._liste, ton.pult_liste, werkbank._pult_werk)
_STUECK_TABELLEN = {
    "kampagne": ("marketing.kampagnen", ""),
    "inhalt": ("marketing.inhalte", ""),
    "video": ("marketing.video_auftraege", ""),
    "folge": ("marketing.ton_auftraege", ""),
    "werk": ("auftrag.auftraege", f" AND an = {lit(AN)} AND art = {lit(ART)}"),
}


# ─── Hilfen ─────────────────────────────────────────────────────────────


def _aktive_firma(firma: str) -> str:
    """Format wie plan._mandant (422), dann nur eine aktive Firma; unbekannt oder inaktiv -> 404."""
    m = _firma_pruefen(firma, "firma")
    if not _lesen_einer(lambda: f"SELECT 1 AS da FROM marketing.mandanten WHERE id = {lit(m)} AND aktiv"):
        raise HTTPException(404, "Unbekannte Firma")
    return m


def _kennung(wert: str, grund: str) -> str:
    """UUID in Normalform oder 404, bevor irgendein SQL laeuft."""
    try:
        return str(_uuid.UUID(wert))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, grund)


def _http(f: daten.DatenFehler) -> HTTPException:
    if f.art == "abgelehnt":
        grund = f.grund or "Abgelehnt"
        return HTTPException(404 if _NICHT_DA.search(grund) else 422, grund)
    log.info("Lesen fuer den Agenten fehlgeschlagen (%s)", f.art)
    if f.art == "nicht_verbunden":
        return HTTPException(503, "Marketing-Daten nicht verbunden")
    return HTTPException(502, "Marketing-Daten nicht erreichbar")


def _lesen(funktion: Callable, *werte):
    """Eine Lesefunktion der Oberflaeche; DatenFehler wird zu HTTP (404/422/503/502)."""
    try:
        return funktion(*werte)
    except daten.DatenFehler as f:
        raise _http(f)


def _schneiden(wert, text_max: int, liste_max: int, merk: list[bool]):
    if isinstance(wert, dict):
        return {k: _schneiden(v, text_max, liste_max, merk) for k, v in wert.items() if k not in _WEG}
    if isinstance(wert, (list, tuple)):
        if len(wert) > liste_max:
            merk[0] = True
            wert = wert[:liste_max]
        return [_schneiden(v, text_max, liste_max, merk) for v in wert]
    if isinstance(wert, str) and len(wert) > text_max:
        merk[0] = True
        return wert[:text_max - 1] + "…"
    return wert


def _kuerzen(daten_: dict) -> dict:
    """Grenzen der Lesewege; `pflichtteil` faellt ueberall weg. Passt die Antwort mit den festen Grenzen nicht in
    40 000 Zeichen JSON, werden Texte und dann Listen stufenweise kuerzer. Immer mit "gekuerzt"."""
    for text_max, liste_max in _STUFEN:
        merk = [False]
        aus = _schneiden(daten_, text_max, liste_max, merk)
        aus["gekuerzt"] = merk[0]
        if len(json.dumps(aus, ensure_ascii=False, default=str)) <= ANTWORT_MAX:
            return aus
    return {"hinweis": "Die Antwort ist zu groß, um sie zu zeigen", "gekuerzt": True}


def _dict(wert) -> dict:
    if isinstance(wert, str):
        try:
            wert = json.loads(wert)
        except ValueError:
            return {}
    return wert if isinstance(wert, dict) else {}


def _zeilen(wert) -> list[dict]:
    return [z for z in wert if isinstance(z, dict)] if isinstance(wert, list) else []


def _felder(z: dict, felder: tuple) -> dict:
    return {f: z.get(f) for f in felder}


def _gleich(a, b: str) -> bool:
    return str(a or "").lower() == b


# ─── Plan, Kampagnen ────────────────────────────────────────────────────

_PLAN_FELDER = ("datum", "art", "titel", "status", "notiz")


def _plan(m: str, tage: int) -> tuple[str, str, list[dict]]:
    """(von, bis, Eintraege) von heute bis heute + tage."""
    heute = _dt.date.today()
    von, bis = heute.isoformat(), (heute + _dt.timedelta(days=tage)).isoformat()
    return von, bis, _zeilen(_lesen(daten.plan, m, von, bis))


@router.get("/plan")
def plan(firma: str = Query(...), tage: int = Query(TAGE_VORGABE), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    if not 1 <= tage <= TAGE_MAX:
        raise HTTPException(422, f"tage muss zwischen 1 und {TAGE_MAX} liegen")
    m = _aktive_firma(firma)
    von, bis, eintraege = _plan(m, tage)
    return _kuerzen({"von": von, "bis": bis, "eintraege": [_felder(e, _PLAN_FELDER) for e in eintraege]})


@router.get("/kampagnen")
def kampagnen(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({"kampagnen": [
        {"id": k.get("id"), "name": k.get("name"), "status": k.get("status"),
         "zeitraum": {"von": k.get("von"), "bis": k.get("bis")}, "beitraege": len(_zeilen(k.get("beitraege")))}
        for k in _zeilen(_lesen(daten.kampagnen, m))]})


_KAMPAGNE_FELDER = ("id", "name", "status", "ziel", "zielgruppe", "von", "bis", "kernbotschaft", "anlass",
                    "kanaele", "wunsch")
_BEITRAG_FELDER = ("id", "datum", "art", "titel", "notiz", "status", "inhalt", "inhalt_status")


@router.get("/kampagnen/{kid}")
def kampagne(kid: str, firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    k = _kennung(kid, "Diese Kampagne gibt es bei dieser Firma nicht")
    m = _aktive_firma(firma)
    zeile = _lesen(daten.kampagne, m, k)
    if not isinstance(zeile, dict):
        raise HTTPException(404, "Diese Kampagne gibt es bei dieser Firma nicht")
    aus = _felder(zeile, _KAMPAGNE_FELDER)
    aus["beitraege"] = [_felder(b, _BEITRAG_FELDER) for b in _zeilen(zeile.get("beitraege"))]
    return _kuerzen({"kampagne": aus})


# ─── Newsletter ─────────────────────────────────────────────────────────


@router.get("/newsletter")
def newsletter(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({"newsletter": [
        {"id": z.get("id"), "titel": z.get("titel"), "status": z.get("status"), "erstellt_am": z.get("erstellt_am"),
         "fassung": z.get("fassungen")} for z in _zeilen(_lesen(daten.newsletter, m))]})


def _bloecke_texte(dok: dict, ids, tiefe: int = 0) -> list[str]:
    """Texte der Bloecke in Lesereihenfolge (Rahmen und Spalten aufgeloest), wie bloecke_mjml.text_fassung."""
    if tiefe > 8 or not isinstance(ids, list):
        return []
    aus: list[str] = []
    for bid in ids:
        b = dok.get(bid) if isinstance(bid, str) else None
        if not isinstance(b, dict):
            continue
        p = _dict(_dict(b.get("data")).get("props"))
        if b.get("type") == "Container":
            aus += _bloecke_texte(dok, p.get("childrenIds"), tiefe + 1)
        elif b.get("type") == "ColumnsContainer":
            for spalte in p.get("columns") or []:
                if isinstance(spalte, dict):
                    aus += _bloecke_texte(dok, spalte.get("childrenIds"), tiefe + 1)
        elif b.get("type") in ("Heading", "Text", "Button") and isinstance(p.get("text"), str) and p["text"].strip():
            aus.append(p["text"].strip())
    return aus


def _fassung_texte(f: dict) -> list[str]:
    """Collage: Text- und Knopf-Ebenen; Bloecke: Ueberschriften, Texte, Knoepfe; alte Feld-Newsletter: die Felder."""
    seite = _dict(f.get("seite"))
    if seite:
        return [e["text"].strip() for e in _zeilen(seite.get("ebenen"))
                if e.get("art") in ("text", "knopf") and isinstance(e.get("text"), str) and e["text"].strip()]
    bloecke = _dict(f.get("bloecke"))
    if bloecke:
        return _bloecke_texte(bloecke, _dict(_dict(bloecke.get("root")).get("data")).get("childrenIds"))
    return [v.strip() for k, v in _dict(f.get("felder")).items()
            if k not in ("betreff", "vorschautext") and isinstance(v, str) and v.strip()]


@router.get("/newsletter/{iid}")
def newsletter_eins(iid: str, firma: str = Query(...), x_agent_key: str | None = Header(None)):
    """entwurf prueft die Firma nicht: gelesen wird nur, was in der Newsletter-Liste dieser Firma steht."""
    _agent_schluessel(x_agent_key)
    i = _kennung(iid, "Diesen Newsletter gibt es bei dieser Firma nicht")
    m = _aktive_firma(firma)
    if not any(_gleich(z.get("id"), i) for z in _zeilen(_lesen(daten.newsletter, m))):
        raise HTTPException(404, "Diesen Newsletter gibt es bei dieser Firma nicht")
    antwort = _dict(_lesen(daten.entwurf, i))
    kopf = _dict(antwort.get("inhalt"))
    fassungen = _zeilen(antwort.get("fassungen"))
    neueste = fassungen[0] if fassungen else {}
    betreff = _dict(neueste.get("felder")).get("betreff")
    return _kuerzen({"newsletter": {
        "id": i, "titel": kopf.get("titel"), "status": kopf.get("status"), "fassung": neueste.get("fassung"),
        "format": neueste.get("format"), "betreff": betreff if isinstance(betreff, str) else None,
        "texte": _fassung_texte(neueste)}})


# ─── Reels, Podcast ─────────────────────────────────────────────────────

_REEL_LISTE = ("id", "titel", "status", "befund_text", "erstellt_am")
_REEL_EINS = ("id", "art", "titel", "status", "befund", "befund_text", "dauer_s", "erstellt_am",
              "aenderungswunsch", "archiviert")


@router.get("/reels")
def reels(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({"reels": [_felder(z, _REEL_LISTE) for z in _zeilen(_lesen(daten.reels, m, False))]})


@router.get("/reels/{rid}")
def reel(rid: str, firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    r = _kennung(rid, "Dieses Reel ist nicht unter den letzten Reels der Firma")
    m = _aktive_firma(firma)
    treffer = None
    for archiv in (False, True):
        treffer = next((z for z in _zeilen(_lesen(daten.reels, m, archiv)) if _gleich(z.get("id"), r)), None)
        if treffer is not None:
            break
    if treffer is None:
        raise HTTPException(404, "Dieses Reel ist nicht unter den letzten Reels der Firma")
    aus = _felder(treffer, _REEL_EINS)
    aus["briefing"] = _dict(treffer.get("briefing"))
    return _kuerzen({"reel": aus})


_FOLGE_LISTE = ("id", "titel", "status", "dauer_s", "befund")
_FOLGE_EINS = ("id", "titel", "sprache", "status", "dauer_s", "befund", "erstellt_am", "skript")


@router.get("/podcast")
def podcast(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({"folgen": [_felder(z, _FOLGE_LISTE) for z in _zeilen(_lesen(daten.podcast, m))]})


@router.get("/podcast/{fid}")
def folge(fid: str, firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    f = _kennung(fid, "Diese Folge ist nicht unter den letzten Folgen der Firma")
    m = _aktive_firma(firma)
    treffer = next((z for z in _zeilen(_lesen(daten.podcast, m)) if _gleich(z.get("id"), f)), None)
    if treffer is None:
        raise HTTPException(404, "Diese Folge ist nicht unter den letzten Folgen der Firma")
    return _kuerzen({"folge": _felder(treffer, _FOLGE_EINS)})


# ─── Werkbank ───────────────────────────────────────────────────────────


def _werke(m: str) -> list[dict]:
    """Wie die Werkbank-Uebersicht: nur gueltige Kennungen, beendete Werke warten auf nichts."""
    aus = []
    for w in _zeilen(_lesen(daten.werke, m)):
        if not _werkbank_seite._AID.fullmatch(str(w.get("id") or "")):
            continue
        stand = str(w.get("stand") or "")
        aus.append({"id": w["id"], "thema": w.get("thema") or w.get("titel"), "stand": w.get("stand"),
                    "wartet": _werkbank_seite.wartet_zahl(w) if stand not in _werkbank_seite.ENDE else 0})
    return aus


# Erlaubnisliste: was die Karte der Werkbank zeigt (api/oberflaeche/werkbank.py, _uebergabe_karte) und die
# Konzepttexte aus sales.video_uebergaben_fuer_marketing. Eine Spalte, die Sales spaeter dazunimmt (etwa
# Kontaktdaten), geht so nicht ungefragt an das Modell.
_UEBERGABE_FELDER = ("id", "thema", "minuten", "stufen", "szenen", "schon_uebergeben", "fehler", "alter_s",
                     "zielgruppe", "hook", "kernaussage", "abschluss")


def _uebergaben(m: str) -> list[dict]:
    return [{k: z[k] for k in _UEBERGABE_FELDER if k in z}
            for z in _zeilen(_dict(_lesen(daten.uebergaben, m)).get("uebergaben"))]


@router.get("/werkbank")
def werkbank(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({"werke": _werke(m), "uebergaben": _uebergaben(m)})


_SZENE_FELDER = ("nr", "kurz", "sprechtext", "stand", "fassung")


@router.get("/werkbank/{aid}")
def werk(aid: str, firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    a = _kennung(aid, "Unbekannter Auftrag")
    m = _aktive_firma(firma)
    antwort = _dict(_lesen(daten.werk, m, a))
    w = _dict(antwort.get("werk"))
    if not w:
        raise HTTPException(502, "Marketing-Daten nicht erreichbar")
    if w.get("mandant") not in (None, m):
        raise HTTPException(404, "Unbekannter Auftrag")
    eingabe, kennungen = _dict(w.get("eingabe")), _dict(antwort.get("kennungen"))
    roh = _zeilen(w.get("szenen"))
    szenen = [{**_felder(s, _SZENE_FELDER), "vorschlag": kennungen.get(str(s.get("nr"))),
               "ton_vorgemerkt": s.get("ton_vorgemerkt") is True} for s in roh]           # ohne 118 fehlt die Spalte
    aus = _kuerzen({"werk": {
        "id": a, "thema": eingabe.get("thema") or eingabe.get("titel"), "stand": antwort.get("stand"),
        "gliederung_stand": w.get("gliederung_stand"), "gliederung": w.get("gliederung"),
        "gliederung_vorschlag": antwort.get("gliederung_kennung"), "gesendet": antwort.get("gesendet") is True,
        "video_fassung": w.get("video_fassung"),
        "in_arbeit": any(s.get("stand") not in ("fertig", "clip_wartet") for s in roh), "szenen": szenen}})
    # erst nach dem Kuerzen: der Chat darf einen Entwurf nur ersetzen, wenn er ihn ganz kennt
    entwuerfe = {s.get("nr"): zeilen_lf(s.get("wunsch_entwurf")) for s in roh}
    for s in _zeilen(_dict(aus.get("werk")).get("szenen")):
        s["wunsch_entwurf"] = entwuerfe.get(s["nr"])
    return aus


# ─── Was wartet, Merkzettel ─────────────────────────────────────────────


def _merkzettel(m: str) -> dict:
    zeile = _lesen_einer(lambda: f"SELECT marketing.chat_merkzettel_lesen({lit(m)}) AS z")
    z = _dict(zeile.get("z")) if isinstance(zeile, dict) else {}
    if not z:
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    return {"gilt": _zeilen(z.get("gilt")), "vorschlaege": _zeilen(z.get("vorschlaege"))}


@router.get("/wartet")
def wartet(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    """Was auf den Betreiber wartet: Vorschlaege im Plan der naechsten 60 Tage, Werke mit Wartendem (gezaehlt wie die
    Werkbank-Seite), offene Uebergaben aus Sales und Merkzettel-Vorschlaege."""
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen({
        "plan": [_felder(e, _PLAN_FELDER) for e in _plan(m, WARTET_TAGE)[2] if e.get("status") == "vorschlag"],
        "werkbank": [{"werk": w["id"], "thema": w["thema"], "wartet": w["wartet"]} for w in _werke(m)
                     if w["wartet"] > 0],
        "uebergaben": len(_uebergaben(m)),
        "merkzettel_vorschlaege": len(_merkzettel(m)["vorschlaege"])})


@router.get("/merkzettel")
def merkzettel(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _aktive_firma(firma)
    return _kuerzen(_merkzettel(m))


# ─── Lesart fuer die Bitten (Task 5) ────────────────────────────────────


def stueck_gehoert(firma: str, bezug: dict) -> bool:
    """Gehoert jedes genannte Stueck des Bezugs der Firma? `monat` gilt immer; sonst je Stueck eine Abfrage gegen die
    Tabelle der Pult-Liste, auch ausserhalb jeder Liste. Ungueltige Firma, Kennung oder Form -> False, ohne SQL."""
    try:
        m = _firma_pruefen(firma, "firma")
    except HTTPException:
        return False
    if not isinstance(bezug, dict):
        return False
    pruefen: list[tuple[str, str]] = []
    for schluessel, wert in bezug.items():
        if wert is None:
            continue
        if schluessel == "monat":
            if not (isinstance(wert, str) and _MONAT.fullmatch(wert)):
                return False
        elif schluessel in _STUECK_TABELLEN:
            if not isinstance(wert, str):
                return False
            try:
                pruefen.append((schluessel, str(_uuid.UUID(wert))))
            except ValueError:
                return False
    for schluessel, u in pruefen:
        tabelle, mehr = _STUECK_TABELLEN[schluessel]
        if not _lesen_einer(lambda: f"SELECT 1 AS da FROM {tabelle} WHERE id = {lit(u)}::uuid "
                                    f"AND mandant = {lit(m)}{mehr}"):
            return False
    return True

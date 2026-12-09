"""Wege des gemeinsamen Chats (Spec 2026-12-08-marketing-chat-gemeinsam-design.md Abschnitt 3 bis 6, Migration 107).
  /api/pult/chat/...                    Oberflaeche (X-Pult-Key, pult._schluessel): Verlauf lesen, Bitte anlegen,
                                        Bitte stoppen (Stufe 2), Merkzettel lesen und pflegen (Stufe 2, 110)
  /api/chat/arbeiter/bitten/...         Platz "bereich" im Chat-Dienst und Werkzeug-Server je Runde
                                        (X-Bild-Key, bilder._bild_schluessel; in server.py ohne X-API-Key);
                                        dazu schreibt (Anmeldung vor jedem Schreiben) und merkzettel (110)
  /api/agent/chat/marke                 schmaler Lese-Weg der Marke fuer `marke_lesen` (X-Agent-Key)
Die Regeln (eine laufende und fuenf wartende Bitten je Firma, Uebergabe hoechstens einmal, Nachreichen an die
Marke, Aufraeumen) stehen in den DB-Funktionen aus 107; hier nur Formen und Weitergabe. Die Firma einer Bitte des
Arbeiters kommt immer aus ihrer Zeile, nie aus dem Koerper. Kein Titel und kein Text einer Bitte in Logzeilen."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Body, Header, HTTPException, Query

from spaces.marketing.api import chat_lesen
from spaces.marketing.api.bilder import _agent_schluessel, _bild_schluessel
from spaces.marketing.api.marke import _antwort, _hinweise, _profil_lesen
from spaces.marketing.api.medien_mandant import _mandant_pflicht
from spaces.marketing.api.plan import _mandant as _firma_pruefen
from spaces.marketing.api.pult import _lesen_einer, _schluessel, _schreiben, _uuid_oder_404, lit
from spaces.marketing.chat import bereiche, verteiler

log = logging.getLogger(__name__)
pult_router = APIRouter(prefix="/api/pult/chat")
arbeiter_router = APIRouter(prefix="/api/chat/arbeiter/bitten")
agent_router = APIRouter(prefix="/api/agent/chat")

FRIST = "5 minutes"
VERLAUF_MAX = 100
EINTRAG_TITEL_MAX = 120
FELDER = ("mandant", "bereich", "bezug", "quelle", "nachricht", "eltern", "ziel", "fremdtext")
# Saetze zu den Ablehnungen des Verteilers (verteiler.Abgelehnt.grund) bei einer Uebergabe
UEBERGABE_ABGELEHNT = {
    "f_leer": "Ohne Text gibt es keine Übergabe",
    "f_zu_lang": f"Die Bitte ist zu lang (höchstens {verteiler.NACHRICHT_MAX} Zeichen)",
    "f_befehl": "Befehle mit / gibt es bei einer Übergabe nicht",
    "f_bezug": "Der Bezug der Übergabe ist ungültig",
    "f_ziel": "Dorthin kann diese Runde nicht übergeben",
    "f_weiter": "Aus einer Übergabe wird nicht weiter übergeben",
}
UEBERGABE_SONST = "Die Übergabe wurde abgelehnt"
# Fehlervertrag aus 110 (alle Ablehnungen P0001, unterschieden am Satzanfang): "Bitte ist ..." = Stopp oder Ablauf
# (409), "Merkzettel: ..." = zu lang oder voll (bleibt 422 mit dem Satz)
STOPP_PRAEFIX = "Bitte ist "
# Grobe Schranke vor dem SQL; die Regel (1 bis 300 Zeichen nach btrim) prueft chat_merkzettel_vorschlagen
MERKZETTEL_ROH_MAX = 2000
MERKZETTEL_ZU_LANG = "Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen."


def _bitte_id(wert: str) -> str:
    try:
        return _uuid_oder_404(wert)
    except HTTPException:
        raise HTTPException(404, "Unbekannte Bitte")


def _text_oder_leer(payload: dict, feld: str) -> str | None:
    wert = payload.get(feld)
    if wert is not None and not isinstance(wert, str):
        raise HTTPException(422, f"{feld} muss Text sein")
    return wert


def _felder_pruefen(payload: dict) -> dict:
    """Genau die Felder aus verteiler.annehmen, nur die Form; Inhalt und Grenzen prueft chat_bitte_anlegen."""
    fremd = set(payload) - set(FELDER)
    if fremd:
        raise HTTPException(422, f"Unbekannte Felder: {', '.join(sorted(fremd))}")
    m = _mandant_pflicht(payload.get("mandant"))
    for feld in ("bereich", "quelle", "nachricht"):
        if not isinstance(payload.get(feld), str):
            raise HTTPException(422, f"{feld} muss Text sein")
    bezug = payload.get("bezug")
    if not isinstance(bezug, dict):
        raise HTTPException(422, "bezug muss ein Objekt sein")
    fremdtext = payload.get("fremdtext", False)
    if not isinstance(fremdtext, bool):
        raise HTTPException(422, "fremdtext muss wahr oder falsch sein")
    return {"mandant": m, "bereich": payload["bereich"], "bezug": bezug, "quelle": payload["quelle"],
            "nachricht": payload["nachricht"], "eltern": _text_oder_leer(payload, "eltern"),
            "ziel": _text_oder_leer(payload, "ziel") or "", "fremdtext": fremdtext}


def _anlegen(payload: dict) -> dict:
    """chat_bitte_anlegen mit allen acht Argumenten -> {id, status, weitergereicht}; Ablehnung 422 mit Grund."""
    f = _felder_pruefen(payload)
    zeile = _schreiben(lambda:
        f"SELECT marketing.chat_bitte_anlegen({lit(f['mandant'])}, {lit(f['bereich'])}, "
        f"{lit(json.dumps(f['bezug'], ensure_ascii=False))}::jsonb, {lit(f['quelle'])}, {lit(f['nachricht'])}, "
        f"{lit(f['eltern'])}::text, {lit(f['ziel'])}, {lit(f['fremdtext'])}) AS b")
    b = zeile.get("b")
    if not (isinstance(b, dict) and b.get("id")):
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    return {"id": str(b["id"]), "status": b.get("status"), "weitergereicht": b.get("weitergereicht")}


# ─── Pult ───────────────────────────────────────────────────────────────


@pult_router.get("/verlauf")
def verlauf(mandant: str | None = None, limit: int = 40, x_pult_key: str | None = Header(None)):
    """Ein Verlauf je Firma aus Marke, Newsletter-Editor und Bitten, neueste zuletzt (chat_verlauf raeumt auf)."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    if not 1 <= limit <= VERLAUF_MAX:
        raise HTTPException(422, f"limit muss zwischen 1 und {VERLAUF_MAX} liegen")
    zeile = _schreiben(lambda: f"SELECT marketing.chat_verlauf({lit(m)}, {lit(int(limit))}) AS v")
    v = zeile.get("v")
    return {"verlauf": v if isinstance(v, list) else []}


def _seitenbezug(firma: str, roh: dict) -> dict:
    """Seitenbezug der Leiste vor dem Speichern: erst bereiche.bezug_pruefen, dann gehoert das Stueck der Firma
    (chat_lesen.stueck_gehoert). Fremdes Stueck -> Stueck und Titel fallen weg, es bleibt nur der Bereich. Laesst
    sich die Zugehoerigkeit nicht pruefen (DB), geht die 503 durch und die Bitte wird nicht angelegt."""
    try:
        bezug = bereiche.bezug_pruefen(roh)
    except bereiche.BezugFehler:
        raise HTTPException(422, "Der Bezug ist zu groß oder nennt mehr als ein Stück")
    if any(s in bezug for s in bereiche.STUECKE) and not chat_lesen.stueck_gehoert(firma, bezug):
        log.info("Seitenbezug einer Bitte nennt ein fremdes Stueck, nur der Bereich bleibt")
        return {"bereich": bezug["bereich"]}
    return bezug


@pult_router.post("/bitten")
def bitte_anlegen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Bitte aus der Leiste (der Oberflaeche ruft verteiler.annehmen mit diesem Weg als `anlegen`). Der Bezug wird
    hier noch einmal geprueft, das Stueck samt Zugehoerigkeit zur Firma. Eine Uebergabe (arbeiter_uebergeben) geht
    nicht ueber diesen Weg und nimmt den schon geprueften Bezug der Eltern-Bitte (nur den Bereich)."""
    _schluessel(x_pult_key)
    f = _felder_pruefen(payload)
    b = _anlegen({**payload, "bezug": _seitenbezug(f["mandant"], f["bezug"])})
    return {**b, "kennung": str(b["weitergereicht"]) if b["weitergereicht"] else f"bitte:{b['id']}"}


@pult_router.post("/bitten/{bid}/stoppen")
def bitte_stoppen(bid: str, mandant: str | None = None, x_pult_key: str | None = Header(None)):
    """Stopp des Betreibers (chat_bitte_stoppen, 107): wartend/offen endet sofort, in Arbeit bekommt den Stopp (der
    Werkzeug-Server legt danach nichts mehr an, fertig setzt "Gestoppt"). Die DB findet nur eine Bitte der Firma
    aus ?mandant=; jede ihrer Ablehnungen (fremde oder unbekannte Bitte, inaktive Firma) ist 404."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    b = _bitte_id(bid)
    try:
        zeile = _schreiben(lambda: f"SELECT marketing.chat_bitte_stoppen({lit(m)}, {lit(b)}::uuid) AS s")
    except HTTPException as f:
        if f.status_code == 422:
            raise HTTPException(404, "Unbekannte Bitte")
        raise
    return {"status": zeile.get("s")}


# Merkzettel-Seite (Stufe 2, Task 8): lesen und die fuenf Pult-Funktionen aus 110. Die Firma kommt aus ?mandant= bzw.
# dem Feld mandant, das die Oberflaeche nur aus ihrem Cookie fuellt. Fremder oder fehlender Eintrag, inaktive Firma:
# 404 mit dem Satz der DB; Laenge, Grenze und "Nur ein Vorschlag ..." bleiben 422 mit dem Satz.
MERKZETTEL_AKTIONEN = ("anlegen", "annehmen", "verwerfen", "aendern", "loeschen")
MERKZETTEL_NICHT_DA = ("Unbekannte oder inaktive Firma", "Unbekannter Merkzettel-Eintrag")


@pult_router.get("/merkzettel")
def merkzettel_lesen(mandant: str | None = None, x_pult_key: str | None = Header(None)):
    """Vorschlaege und geltende Eintraege der aktiven Firma ({gilt, vorschlaege}, je {id, text, erstellt_am}).
    chat_merkzettel_lesen prueft die Firma nicht: darum hier vorher die aktive Firma (sonst 404)."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    if not _lesen_einer(lambda: f"SELECT 1 AS da FROM marketing.mandanten WHERE id = {lit(m)} AND aktiv"):
        raise HTTPException(404, "Unbekannte oder inaktive Firma")
    return chat_lesen._merkzettel(m)


def _merkzettel_text(payload: dict) -> str:
    text = payload.get("text")
    if not isinstance(text, str):
        raise HTTPException(422, "text muss Text sein")
    if len(text) > MERKZETTEL_ROH_MAX:
        raise HTTPException(422, MERKZETTEL_ZU_LANG)
    return text


@pult_router.post("/merkzettel/{aktion}")
def merkzettel_aendern(aktion: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """anlegen ({mandant, text} -> {id}, gilt sofort), annehmen, verwerfen, loeschen ({mandant, id}) und aendern
    ({mandant, id, text}) -> {ok}. Die Regeln (Firma aktiv, Eintrag der Firma, 1 bis 300 Zeichen, hoechstens 50,
    nur ein Vorschlag laesst sich annehmen oder verwerfen) setzen die Funktionen aus 110 durch."""
    _schluessel(x_pult_key)
    if aktion not in MERKZETTEL_AKTIONEN:
        raise HTTPException(404, "Unbekannte Aktion")
    m = _mandant_pflicht(payload.get("mandant"))
    text = _merkzettel_text(payload) if aktion in ("anlegen", "aendern") else None
    if aktion == "anlegen":
        bauen = lambda: f"SELECT marketing.pult_merkzettel_anlegen({lit(m)}, {lit(text)}) AS id"  # noqa: E731
    else:
        roh = payload.get("id")
        try:
            mid = _uuid_oder_404(roh if isinstance(roh, str) else "")
        except HTTPException:
            raise HTTPException(404, "Unbekannter Merkzettel-Eintrag")
        rest = f", {lit(text)}" if aktion == "aendern" else ""
        bauen = lambda: (f"SELECT marketing.pult_merkzettel_{aktion}({lit(m)}, {lit(mid)}::uuid{rest}) "  # noqa: E731
                         "IS NULL AS ok")
    try:
        zeile = _schreiben(bauen)
    except HTTPException as f:
        if f.status_code == 422 and str(f.detail) in MERKZETTEL_NICHT_DA:
            raise HTTPException(404, f.detail)
        raise
    if aktion == "anlegen":
        if not zeile.get("id"):
            raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
        return {"id": str(zeile["id"])}
    return {"ok": True}


# ─── Arbeiter ───────────────────────────────────────────────────────────


def _in_arbeit(b: str) -> dict:
    """Bitte lesen; nur in_arbeit mit gueltiger Vergabe zaehlt (sonst 404/409)."""
    z = _lesen_einer(lambda:
        "SELECT id, mandant, bereich, quelle, fremdtext, status, coalesce(vergeben_bis > now(), false) AS gueltig "
        f"FROM marketing.chat_bitten WHERE id = {lit(b)}::uuid")
    if not z:
        raise HTTPException(404, "Unbekannte Bitte")
    if z.get("status") != "in_arbeit" or z.get("gueltig") is not True:
        raise HTTPException(409, "Bitte ist nicht (mehr) in Arbeit")
    return z


def _eintrag_pruefen(roh: object) -> dict:
    """Was eine Runde angelegt hat: bekannter Bereich, gepruefter Bezug (Bereich des Eintrags), Titel; sonst nichts."""
    if not isinstance(roh, dict):
        raise HTTPException(422, "eintrag muss ein Objekt sein")
    bereich = roh.get("bereich")
    if not isinstance(bereich, str) or bereich not in bereiche.BEREICHE:
        raise HTTPException(422, "Unbekannter Bereich")
    bezug = roh.get("bezug", {})
    if bezug is None:
        bezug = {}
    if not isinstance(bezug, dict):
        raise HTTPException(422, "bezug muss ein Objekt sein")
    try:
        geprueft = bereiche.bezug_pruefen({**bezug, "bereich": bereich})
    except bereiche.BezugFehler:
        raise HTTPException(422, "Der Bezug ist zu groß oder nennt mehr als ein Stück")
    eintrag = {"bereich": bereich, "bezug": geprueft}
    titel = roh.get("titel")
    if titel is not None:
        if not isinstance(titel, str) or len(titel.strip()) > EINTRAG_TITEL_MAX:
            raise HTTPException(422, f"titel muss Text mit höchstens {EINTRAG_TITEL_MAX} Zeichen sein")
        if titel.strip():
            eintrag["titel"] = titel.strip()
    return eintrag


@arbeiter_router.post("/naechster")
def arbeiter_naechster(x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    zeile = _schreiben(lambda: f"SELECT marketing.chat_bitte_naechster({lit(FRIST)}::interval) AS b")
    b = zeile.get("b")
    return {"bitte": b if isinstance(b, dict) and b.get("id") else None}


@arbeiter_router.post("/{bid}/weiter")
def arbeiter_weiter(bid: str, x_bild_key: str | None = Header(None)):
    """Vergabe verlaengern; `stopp` meldet einen Stopp des Betreibers (der Arbeiter bricht ab und ruft fertig)."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    zeile = _schreiben(lambda:
        f"SELECT marketing.chat_bitte_weiter({lit(b)}::uuid, {lit(FRIST)}::interval) AS w")
    w = zeile.get("w") if isinstance(zeile.get("w"), dict) else {}
    return {"ok": w.get("ok") is True, "stopp": w.get("stopp") is True}


@arbeiter_router.post("/{bid}/angelegt")
def arbeiter_angelegt(bid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Ein Eintrag fuer den Knopf "dort ansehen"; nicht mehr in Arbeit ist 422 mit dem Grund der DB."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    eintrag = _eintrag_pruefen(payload.get("eintrag"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.chat_bitte_angelegt({lit(b)}::uuid, "
        f"{lit(json.dumps(eintrag, ensure_ascii=False))}::jsonb) AS n")
    return {"n": int(zeile.get("n") or 0)}


@arbeiter_router.post("/{bid}/uebergeben")
def arbeiter_uebergeben(bid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Die laufende Bitte gibt einen Wunsch an `bereich` weiter. Firma, Bereich, Quelle und fremdtext kommen aus der
    Zeile, nie aus dem Koerper (ein mitgeschicktes `mandant` wird nicht gelesen)."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    z = _in_arbeit(b)
    eltern = {"id": b, "mandant": str(z.get("mandant") or ""), "bereich": z.get("bereich"),
              "quelle": z.get("quelle"), "fremdtext": z.get("fremdtext") is True}
    try:
        kennung = verteiler.uebergeben(_anlegen, eltern, payload.get("bereich"), payload.get("bitte"))
    except verteiler.Abgelehnt as e:
        log.info("Uebergabe aus Bitte %s abgelehnt (%s)", b, e.grund)
        raise HTTPException(422, UEBERGABE_ABGELEHNT.get(e.grund, UEBERGABE_SONST))
    return {"kennung": kennung}


def _schreiben_stopp(bauen, jede_ablehnung: bool = False) -> dict:
    """Wie pult._schreiben (das jede Ablehnung der DB als 422 meldet), aber mit eigener Abbildung: eine Ablehnung
    wegen Stopp oder Ablauf ("Bitte ist ...") wird 409 mit demselben Satz. Mit `jede_ablehnung` wird jede Ablehnung
    der DB 409. DB weg bleibt 503."""
    try:
        return _schreiben(bauen)
    except HTTPException as f:
        if f.status_code == 422 and (jede_ablehnung or str(f.detail).startswith(STOPP_PRAEFIX)):
            raise HTTPException(409, f.detail)
        raise


@arbeiter_router.post("/{bid}/schreibt")
def arbeiter_schreibt(bid: str, x_bild_key: str | None = Header(None)):
    """Vor jedem Schreiben eines Werkzeugs: die Bitte meldet sich als schreibend (chat_bitte_schreibt). Jede Ablehnung
    der DB-Funktion (gestoppt, nicht mehr in Arbeit, abgelaufen) ist 409; der Werkzeug-Server legt dann nichts an."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    _schreiben_stopp(lambda: f"SELECT marketing.chat_bitte_schreibt({lit(b)}::uuid) AS s", jede_ablehnung=True)
    return {"ok": True}


@arbeiter_router.post("/{bid}/merkzettel")
def arbeiter_merkzettel(bid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Ein Merkzettel-Vorschlag der laufenden Bitte. Die Firma nimmt chat_merkzettel_vorschlagen aus der Zeile der
    Bitte, nie aus dem Koerper (ein mitgeschicktes `mandant` wird nicht gelesen). Stopp oder Ablauf -> 409, zu lang
    oder voll -> 422 mit dem Satz der DB. Gleicher Text noch einmal -> dieselbe id."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    text = payload.get("text")
    if not isinstance(text, str):
        raise HTTPException(422, "text muss Text sein")
    if len(text) > MERKZETTEL_ROH_MAX:
        raise HTTPException(422, MERKZETTEL_ZU_LANG)
    zeile = _schreiben_stopp(lambda:
        f"SELECT marketing.chat_merkzettel_vorschlagen({lit(b)}::uuid, {lit(text)}) AS id")
    if not zeile.get("id"):
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    return {"id": str(zeile["id"])}


@arbeiter_router.get("/{bid}/merkzettel")
def arbeiter_merkzettel_lesen(bid: str, x_bild_key: str | None = Header(None)):
    """Die geltenden Texte des Merkzettels der Firma der Bitte, ohne Vorschlaege, ids und Zeiten (fuer den Auftrag an
    das Modell). Nur fuer die laufende Bitte (sonst 404/409); die Firma kommt aus ihrer Zeile."""
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    m = str(_in_arbeit(b).get("mandant") or "")
    gilt = chat_lesen._merkzettel(m)["gilt"]
    return {"gilt": [e["text"] for e in gilt if isinstance(e.get("text"), str)]}


@arbeiter_router.post("/{bid}/fertig")
def arbeiter_fertig(bid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    antwort, hinweise = _antwort(payload), _hinweise(payload)
    fremdtext = payload.get("fremdtext", False)
    if not isinstance(fremdtext, bool):
        raise HTTPException(422, "fremdtext muss wahr oder falsch sein")
    zeile = _schreiben(lambda:
        f"SELECT marketing.chat_bitte_fertig({lit(b)}::uuid, {lit(antwort)}, "
        f"{lit(json.dumps(hinweise, ensure_ascii=False))}::jsonb, {lit(fremdtext)}) AS s")
    return {"status": zeile.get("s")}


@arbeiter_router.post("/{bid}/zurueck")
def arbeiter_zurueck(bid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    b = _bitte_id(bid)
    antwort = _antwort(payload)
    zeile = _schreiben(lambda: f"SELECT marketing.chat_bitte_zurueck({lit(b)}::uuid, {lit(antwort)}) AS s")
    return {"status": zeile.get("s")}


# ─── Agent ──────────────────────────────────────────────────────────────


@agent_router.get("/marke")
def agent_marke(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    """Nur das geltende Profil der aktiven Firma (Werte und Abschnitte): kein Verlauf, kein offener Vorschlag, keine
    Pflichtangaben, kein Aufraeumen wie in marke_stand, nichts Schreibendes. Unbekannt oder inaktiv -> 404."""
    _agent_schluessel(x_agent_key)
    m = _firma_pruefen(firma, "firma")
    z = _lesen_einer(lambda:
        "SELECT m.name, s.profil FROM marketing.mandanten m "
        "LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id "
        f"WHERE m.id = {lit(m)} AND m.aktiv")
    if not z:
        raise HTTPException(404, "Unbekannte Firma")
    return {"firma": m, "name": z.get("name"), "profil": _profil_lesen(z.get("profil"))}

"""Kampagnen (28.10.2026, Migration 095): Ziel, Zielgruppe, Zeitraum, darunter die Beitraege.

Pult (X-Pult-Key, sales-ui /marketing/plan): lesen (mit Beitraegen und deren Stand), anlegen, Status.
Agent (X-Agent-Key, Kampagnen-Arbeiter und Marketing-Agent): offene Kampagnen lesen, Beitraege
vorschlagen (immer 'vorschlag'), Planung abschliessen. Schreiben nur ueber die DB-Funktionen.

Kampagnenplan Stufe 1 (08.12.2026, Migration 103): eine Kampagne wird ausgeschrieben (Kernbotschaft, Anlass,
Kanaele, Zielgruppe mit Stufen und Art) und wartet im Stand 'vorschlag' auf das Ja eines Menschen. Der Agent
schlaegt nur vor; Name, Zeitraum und Zielgruppe aendert er nachtraeglich nicht, und was ein Mensch schon
entschieden hat, ueberschreibt er nicht (die DB lehnt ab, hier wird daraus 409 mit dem Satz). An jeder
Agent-Route darf `firma` stehen: dann muss die Kampagne zu dieser Firma gehoeren, sonst 404 vor jedem
Schreiben."""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, Header, HTTPException, Query

from spaces.marketing.api import fakten
from spaces.marketing.api.bilder import _agent_schluessel
from spaces.marketing.api.plan import ARTEN, NOTIZ_MAX, TITEL_MAX, _datum, _mandant
from spaces.marketing.api.pult import _lesen, _schluessel, _schreiben, _uuid_oder_404, lit

pult_router = APIRouter(prefix="/api/pult/kampagnen")
agent_router = APIRouter(prefix="/api/plan/kampagnen")
ZIELGRUPPEN = ("sales", "oeffentlich", "verteiler")
STATUS = ("in_planung", "vorschlag", "geplant", "laeuft", "abgeschlossen", "abgesagt")
WAHLEN = ("bestaetigen", "ablehnen", "neu_planen")
NAME_MAX, ZIEL_MAX = 120, 2000
KERN_MAX, ANLASS_MAX, WUNSCH_MAX = 500, 300, 1000
KANAELE_MAX = 7
_SPALTEN = ("id, mandant, name, ziel, zielgruppe, filter, von, bis, status, angelegt_von, erstellt_am, "
            "kernbotschaft, anlass, kanaele, wunsch")
_NICHT_HIER = "Diese Kampagne gibt es bei dieser Firma nicht"


def _kanaele(wert) -> list[str] | None:
    """Kanaele als Liste oder Komma-Text; None heisst unveraendert. Jeder Kanal eine Art, hoechstens 7, keine
    doppelten (die DB wuerde doppelte still zusammenlegen - hier lieber ein klares Nein)."""
    if wert is None:
        return None
    if isinstance(wert, str):
        teile = wert.split(",")
    elif isinstance(wert, (list, tuple)) and all(isinstance(t, str) for t in wert):
        teile = list(wert)
    else:
        raise HTTPException(422, f"kanaele: Liste oder Komma-Text aus {', '.join(ARTEN)}")
    kanaele = [t.strip() for t in teile if t.strip()]
    if any(k not in ARTEN for k in kanaele):
        raise HTTPException(422, f"kanaele: nur {', '.join(ARTEN)}")
    if len(kanaele) > KANAELE_MAX:
        raise HTTPException(422, f"kanaele: hoechstens {KANAELE_MAX}")
    if len(set(kanaele)) != len(kanaele):
        raise HTTPException(422, "kanaele: jeden Kanal nur einmal")
    return kanaele


def _filter(payload: dict) -> dict | None:
    """Auswahl der Sales-Kontakte aus `stufen` und `art`; nur die genannten Schluessel (die DB fuehrt sie mit dem
    vorhandenen Filter zusammen, fremde Schluessel bleiben). Fehlt beides: None."""
    aus: dict = {}
    if payload.get("stufen") is not None:
        aus["stufen"] = list(fakten.stufen_lesen(payload.get("stufen")))
    art = payload.get("art")
    if art not in (None, ""):
        if art not in fakten.ARTEN_KONTAKT:
            raise HTTPException(422, f"art muss eine von {', '.join(fakten.ARTEN_KONTAKT)} sein")
        aus["art"] = art
    return aus or None


def _kurztext(wert, feld: str, hoechstens: int) -> str | None:
    if wert is None:
        return None
    if not isinstance(wert, str):
        raise HTTPException(422, f"{feld} muss Text sein")
    if len(wert.strip()) > hoechstens:
        raise HTTPException(422, f"{feld}: hoechstens {hoechstens} Zeichen")
    return wert.strip()


def _name(wert) -> str | None:
    if wert is None:
        return None
    if not isinstance(wert, str) or not 1 <= len(wert.strip()) <= NAME_MAX:
        raise HTTPException(422, f"name: 1 bis {NAME_MAX} Zeichen")
    return wert.strip()


def _ziel(wert) -> str | None:
    if wert is None:
        return None
    if not isinstance(wert, str) or len(wert) > ZIEL_MAX:
        raise HTTPException(422, f"ziel: hoechstens {ZIEL_MAX} Zeichen")
    return wert


def _opt(wert, typ: str = "") -> str:
    return "NULL" if wert is None else f"{lit(wert)}{typ}"


def _array(werte: list[str] | None) -> str:
    if werte is None:
        return "NULL"
    return f"ARRAY[{', '.join(lit(w) for w in werte)}]::text[]"


def _json(wert: dict | None) -> str:
    return "NULL" if wert is None else f"{lit(json.dumps(wert))}::jsonb"


def _gehoert(kid: str, mandant: str | None) -> dict:
    """Liest die Kampagne (bei gesetztem Mandanten nur, wenn sie ihm gehoert) oder 404."""
    k = _uuid_oder_404(kid)
    nur = f" AND mandant = {lit(mandant)}" if mandant is not None else ""
    zeilen = _lesen(lambda: f"SELECT {_SPALTEN} FROM marketing.kampagnen WHERE id = {lit(k)}::uuid{nur}")
    if not zeilen:
        raise HTTPException(404, _NICHT_HIER)
    return zeilen[0]


def _firma(wert) -> str | None:
    """Freiwillige `firma` einer Agent-Route: leer heisst keine Angabe, sonst wie ein Mandant geprueft."""
    return _mandant(wert, "firma") if wert not in (None, "") else None


def _schreiben_stand(bauen) -> dict:
    """Wie _schreiben; lehnt die DB wegen des Stands der Kampagne ab ("Kampagne ist ..."), wird daraus 409 mit
    demselben Satz (der Agent kam zu spaet, ein Mensch hat schon entschieden). Jede andere Ablehnung bleibt 422."""
    try:
        return _schreiben(bauen)
    except HTTPException as f:
        if f.status_code == 422 and str(f.detail).startswith("Kampagne ist "):
            raise HTTPException(409, f.detail)
        raise


def _mit_beitraegen(k: dict) -> dict:
    k["beitraege"] = _beitraege([str(k["id"])]).get(str(k["id"]), [])
    return k


def _beitraege(ids: list[str]) -> dict[str, list]:
    if not ids:
        return {}
    liste = ", ".join(f"{lit(i)}::uuid" for i in ids)
    zeilen = _lesen(lambda:
        "SELECT p.id, p.kampagne, p.datum, p.art, p.titel, p.notiz, p.status, p.inhalt, "
        "       i.status AS inhalt_status "
        "  FROM marketing.kampagnen_plan p LEFT JOIN marketing.inhalte i ON i.id = p.inhalt "
        f" WHERE p.kampagne IN ({liste}) ORDER BY p.datum, p.erstellt_am")
    je: dict[str, list] = {}
    for z in zeilen:
        je.setdefault(str(z["kampagne"]), []).append(z)
    return je


@pult_router.get("")
def pult_lesen(mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    m = _mandant(mandant)
    kampagnen = _lesen(lambda:
        f"SELECT {_SPALTEN} FROM marketing.kampagnen WHERE mandant = {lit(m)} "
        "ORDER BY (status IN ('abgeschlossen','abgesagt')), von DESC LIMIT 100")
    je = _beitraege([str(k["id"]) for k in kampagnen])
    for k in kampagnen:
        k["beitraege"] = je.get(str(k["id"]), [])
    return {"kampagnen": kampagnen}


@pult_router.post("")
def pult_anlegen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    m = _mandant(payload.get("mandant"))
    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= NAME_MAX:
        raise HTTPException(422, f"name: 1 bis {NAME_MAX} Zeichen")
    ziel = payload.get("ziel") or ""
    if not isinstance(ziel, str) or len(ziel) > ZIEL_MAX:
        raise HTTPException(422, f"ziel: hoechstens {ZIEL_MAX} Zeichen")
    gruppe = payload.get("zielgruppe")
    if gruppe not in ZIELGRUPPEN:
        raise HTTPException(422, f"zielgruppe muss eine von {', '.join(ZIELGRUPPEN)} sein")
    filt = payload.get("filter") or {}
    if not isinstance(filt, dict) or len(json.dumps(filt)) > 2000:
        raise HTTPException(422, "filter muss ein kleines Objekt sein")
    von, bis = _datum(payload.get("von"), "von"), _datum(payload.get("bis"), "bis")
    wer = str(payload.get("von_wer") or "betreiber").strip()[:100] or "betreiber"
    zeile = _schreiben(lambda:
        f"SELECT marketing.kampagne_anlegen({lit(m)}, {lit(name.strip())}, {lit(ziel)}, {lit(gruppe)}, "
        f"{lit(json.dumps(filt))}::jsonb, {lit(von)}::date, {lit(bis)}::date, {lit(wer)}) AS id")
    return {"id": str(zeile.get("id")), "status": "in_planung"}


def _zahlen(mandant: str, stufen, art) -> dict:
    """Zahlen zur Zielgruppe; 404 (kein Laden) und 503 (DB weg) aus fakten.zielgruppe_zahlen gehen durch."""
    gewaehlt = fakten.stufen_lesen(stufen)
    if art not in fakten.ARTEN_KONTAKT:
        raise HTTPException(422, f"art muss eine von {', '.join(fakten.ARTEN_KONTAKT)} sein")
    return fakten.zielgruppe_zahlen(mandant, gewaehlt, art)


# Vor den /{kid}-Routen, damit "zielgruppe" nicht als Kennung gelesen wird.
@pult_router.get("/zielgruppe")
def pult_zielgruppe(mandant: str = Query(...), stufen: str = "", art: str = "alle",
                    x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    return _zahlen(_mandant(mandant), stufen, art)


@pult_router.get("/{kid}")
def pult_eine(kid: str, mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    m = _mandant(mandant)
    return {"kampagne": _mit_beitraegen(_gehoert(kid, m))}


@pult_router.post("/{kid}")
def pult_aendern(kid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Ein Mensch aendert (p_nur_offen = false). Ein fehlender Schluessel bleibt, wie er ist. Leere Werte:
    kernbotschaft, anlass, ziel "" und kanaele [] leeren das Feld; art, von, bis "" bleiben unveraendert; stufen
    leer heisst alle Stufen; name "" und zielgruppe "" sind 422. "Kampagne ist ..." gibt 409."""
    _schluessel(x_pult_key)
    k = _uuid_oder_404(kid)
    m = _mandant(payload.get("mandant"))
    name, ziel = _name(payload.get("name")), _ziel(payload.get("ziel"))
    kern = _kurztext(payload.get("kernbotschaft"), "kernbotschaft", KERN_MAX)
    anlass = _kurztext(payload.get("anlass"), "anlass", ANLASS_MAX)
    kanaele = _kanaele(payload.get("kanaele"))
    gruppe = payload.get("zielgruppe")
    if gruppe is not None and gruppe not in ZIELGRUPPEN:
        raise HTTPException(422, f"zielgruppe muss eine von {', '.join(ZIELGRUPPEN)} sein")
    filt = _filter(payload)
    von = _datum(payload["von"], "von") if payload.get("von") else None
    bis = _datum(payload["bis"], "bis") if payload.get("bis") else None
    _gehoert(k, m)
    zeile = _schreiben_stand(lambda:
        f"SELECT marketing.kampagne_aendern({lit(k)}::uuid, {_opt(name)}, {_opt(ziel)}, {_opt(kern)}, "
        f"{_opt(anlass)}, {_array(kanaele)}, {_opt(gruppe)}, {_json(filt)}, {_opt(von, '::date')}, "
        f"{_opt(bis, '::date')}, false) AS s")
    return {"status": zeile.get("s")}


@pult_router.post("/{kid}/status")
def pult_status(kid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    k = _uuid_oder_404(kid)
    status = payload.get("status")
    if status not in STATUS:
        raise HTTPException(422, f"status muss einer von {', '.join(STATUS)} sein")
    zeile = _schreiben(lambda: f"SELECT marketing.kampagne_status({lit(k)}::uuid, {lit(status)}) AS s")
    return {"status": zeile.get("s")}


@pult_router.post("/{kid}/entscheiden")
def pult_entscheiden(kid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Das Ja (bestaetigen), Nein (ablehnen) oder Neu planen eines Menschen. Wunsch nur bei neu_planen."""
    _schluessel(x_pult_key)
    k = _uuid_oder_404(kid)
    m = _mandant(payload.get("mandant"))
    wahl = payload.get("wahl")
    if wahl not in WAHLEN:
        raise HTTPException(422, f"wahl muss eine von {', '.join(WAHLEN)} sein")
    wunsch = _kurztext(payload.get("wunsch"), "wunsch", WUNSCH_MAX) if wahl == "neu_planen" else None
    _gehoert(k, m)
    zeile = _schreiben_stand(lambda:
        f"SELECT marketing.kampagne_entscheiden({lit(k)}::uuid, {lit(wahl)}, {_opt(wunsch)}) AS e")
    e = zeile.get("e") if isinstance(zeile.get("e"), dict) else {}
    return {"status": e.get("status"), "bestaetigt": e.get("bestaetigt"), "abgesagt": e.get("abgesagt")}


@agent_router.get("")
def agent_lesen(status: str = Query("in_planung"), firma: str = "", x_agent_key: str | None = Header(None)):
    """Kampagnen eines Status ueber alle Firmen - der Arbeiter plant die 'in_planung'. Mit `firma` nur deren."""
    _agent_schluessel(x_agent_key)
    if status not in STATUS:
        raise HTTPException(422, "unbekannter status")
    m = _firma(firma)
    nur = f"AND mandant = {lit(m)} " if m is not None else ""
    kampagnen = _lesen(lambda:
        f"SELECT {_SPALTEN} FROM marketing.kampagnen WHERE status = {lit(status)} {nur}"
        "ORDER BY erstellt_am LIMIT 20")
    je = _beitraege([str(k["id"]) for k in kampagnen])
    for k in kampagnen:
        k["beitraege"] = je.get(str(k["id"]), [])
    return {"kampagnen": kampagnen}


@agent_router.post("")
def agent_vorschlagen(payload: dict = Body(...), x_agent_key: str | None = Header(None)):
    """Der Agent legt eine Kampagne im Stand 'in_planung' an, mit dem Wunsch des Menschen in eigenen Worten.
    Geplant wird sie danach vom Kampagnen-Arbeiter (ein Planer)."""
    _agent_schluessel(x_agent_key)
    m = _mandant(payload.get("firma"), "firma")
    name = _name(payload.get("name"))
    if name is None:
        raise HTTPException(422, f"name: 1 bis {NAME_MAX} Zeichen")
    ziel = _ziel(payload.get("ziel")) or ""
    gruppe = payload.get("zielgruppe")
    if gruppe not in ZIELGRUPPEN:
        raise HTTPException(422, f"zielgruppe muss eine von {', '.join(ZIELGRUPPEN)} sein")
    von, bis = _datum(payload.get("von"), "von"), _datum(payload.get("bis"), "bis")
    kern = _kurztext(payload.get("kernbotschaft"), "kernbotschaft", KERN_MAX) or ""
    anlass = _kurztext(payload.get("anlass"), "anlass", ANLASS_MAX) or ""
    wunsch = _kurztext(payload.get("wunsch"), "wunsch", WUNSCH_MAX) or ""
    kanaele = _kanaele(payload.get("kanaele")) or []
    filt = _filter(payload) or {}
    if gruppe != "sales":
        filt = {}
    zeile = _schreiben(lambda:
        f"SELECT marketing.kampagne_vorschlagen({lit(m)}, {lit(name)}, {lit(ziel)}, {lit(gruppe)}, {_json(filt)}, "
        f"{lit(von)}::date, {lit(bis)}::date, {lit(kern)}, {lit(anlass)}, {_array(kanaele)}, {lit(wunsch)}, "
        "'agent') AS id")
    return {"id": str(zeile.get("id")), "status": "in_planung"}


# Vor den /{kid}-Routen, damit "zielgruppe" nicht als Kennung gelesen wird.
@agent_router.get("/zielgruppe")
def agent_zielgruppe(firma: str = Query(...), stufen: str = "", art: str = "alle",
                     x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    return _zahlen(_mandant(firma, "firma"), stufen, art)


@agent_router.get("/{kid}")
def agent_eine(kid: str, firma: str = "", x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    return {"kampagne": _mit_beitraegen(_gehoert(kid, _firma(firma)))}


@agent_router.post("/{kid}/ausschreiben")
def agent_ausschreiben(kid: str, payload: dict = Body(...), x_agent_key: str | None = Header(None)):
    """Kernbotschaft, Anlass, Kanaele, Ziel und Filter - nur im Stand 'in_planung' (p_nur_offen = true).
    Name, Zeitraum und Zielgruppe aendert der Agent nachtraeglich nicht; mitgeschickt werden sie ignoriert."""
    _agent_schluessel(x_agent_key)
    k = _uuid_oder_404(kid)
    ziel = _ziel(payload.get("ziel"))
    kern = _kurztext(payload.get("kernbotschaft"), "kernbotschaft", KERN_MAX)
    anlass = _kurztext(payload.get("anlass"), "anlass", ANLASS_MAX)
    kanaele = _kanaele(payload.get("kanaele"))
    filt = _filter(payload)
    m = _firma(payload.get("firma"))
    if m is not None:
        _gehoert(k, m)
    zeile = _schreiben_stand(lambda:
        f"SELECT marketing.kampagne_aendern({lit(k)}::uuid, NULL, {_opt(ziel)}, {_opt(kern)}, {_opt(anlass)}, "
        f"{_array(kanaele)}, NULL, {_json(filt)}, NULL, NULL, true) AS s")
    return {"status": zeile.get("s")}


@agent_router.post("/{kid}/beitrag")
def agent_beitrag(kid: str, payload: dict = Body(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    k = _uuid_oder_404(kid)
    datum = _datum(payload.get("datum"))
    art = payload.get("art")
    if art not in ARTEN:
        raise HTTPException(422, f"art muss eine von {', '.join(ARTEN)} sein")
    titel, notiz = payload.get("titel"), payload.get("notiz", "") or ""
    if not isinstance(titel, str) or not 1 <= len(titel.strip()) <= TITEL_MAX:
        raise HTTPException(422, f"titel: 1 bis {TITEL_MAX} Zeichen")
    if not isinstance(notiz, str) or len(notiz) > NOTIZ_MAX:
        raise HTTPException(422, f"notiz: hoechstens {NOTIZ_MAX} Zeichen")
    m = _firma(payload.get("firma"))
    if m is not None:
        _gehoert(k, m)
    zeile = _schreiben_stand(lambda:
        f"SELECT marketing.kampagne_beitrag({lit(k)}::uuid, {lit(datum)}::date, {lit(art)}, "
        f"{lit(titel.strip())}, {lit(notiz)}, 'agent') AS id")
    return {"id": str(zeile.get("id")), "status": "vorschlag"}


@agent_router.post("/{kid}/geplant")
def agent_geplant(kid: str, payload: dict | None = Body(None), x_agent_key: str | None = Header(None)):
    """Der planende Agent ist fertig: 'in_planung' -> 'vorschlag' (wartet auf das Ja). Der Name der Route bleibt,
    damit laufende Agenten nicht brechen. In jedem anderen Stand 409. Rumpf freiwillig (nur `firma`)."""
    _agent_schluessel(x_agent_key)
    k = _uuid_oder_404(kid)
    m = _firma(payload.get("firma")) if isinstance(payload, dict) else None
    if m is not None:
        _gehoert(k, m)
    zeile = _schreiben_stand(lambda: f"SELECT marketing.kampagne_planung_fertig({lit(k)}::uuid) AS s")
    return {"status": zeile.get("s")}

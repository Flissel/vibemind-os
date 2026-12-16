"""Video-Setup je Marke (Plan 2026-12-16-video-setup-je-marke, Migration 117): Lesen, Speichern, Melden.

  /api/pult/video-setup/{mandant}            Markenseite (X-Pult-Key, pult._schluessel): Setup lesen und speichern
  /api/werkbank/arbeiter/...                 Arbeiter am PC (X-Bild-Key, bilder._bild_schluessel): was es beim Rechner
                                             gibt (Stimmen des Kontos, Ordner, Foliensaetze), Setup einer Marke ohne
                                             Werk, Standard-Skill je Format, Vorschlag fuer eine Figur
Die Regeln (Muster, Grenzen, Besitz und Freigabe der Figur) stehen in den Funktionen aus 117; hier nur Form und
Weitergabe. Geschrieben wird ausschliesslich ueber diese Funktionen. Fehlervertrag aus 117: jede Ablehnung ist P0001
mit einem ganzen Satz, die Klasse vorn ("Video-Setup: ...", "Meldung: ...", "Figuren: ...", dazu "Unbekannte oder
inaktive Marke" und "Ohne Namen kein Speichern"); nur diese Saetze gehen als 422 nach aussen, nie ein roher Fehler der
Datenbank. Die Adresse einer Hoerprobe verlaesst die API nie. Der Arbeiter-Router teilt sein prefix mit
werkbank.arbeiter_router (gewollt); werkbank.py bleibt unberuehrt.
"""
from __future__ import annotations

import json
import logging
import re

from fastapi import APIRouter, Body, Header, HTTPException

from spaces.marketing.api.bilder import _bild_schluessel
from spaces.marketing.api.marke import _marke_kennung, _von
from spaces.marketing.api.pult import _NICHT_ERREICHBAR, _UNGUELTIGE_EINGABE, _lesen_einer, _schluessel, _schreiben, lit

log = logging.getLogger(__name__)
pult_router = APIRouter(prefix="/api/pult/video-setup")
arbeiter_router = APIRouter(prefix="/api/werkbank/arbeiter")

FORMATE = ("erklaervideo", "reel", "podcast")
HAUS_FOLIENSAETZE = ("standard", "erklaer")
ORDNER_MUSTER = re.compile(r"[a-z0-9_]{1,30}")
SKILL_MUSTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
# Grenzen wie 117 (video_gemeldet_setzen); vorher geprueft, damit eine riesige Meldung nie als SQL ankommt
STIMMEN_MAX, FOLIENSAETZE_MAX = 500, 100
ORDNER_EINGANG_MAX = 200                # Eingang je Ordner-Art vor dem Filtern; die Datenbank nimmt 50
NAME_MAX, FUEHRT_ZU_MAX = 60, 200
STIMME_ANGABEN = ("art", "sprache", "probe")
SPEICHERN_FELDER = ("foliensatz", "figur", "ohne_figur", "stimme", "bild_ordner", "code_ordner")
VORSCHLAG_VON = "Agent"
SKILL_VON = "Arbeiter am PC"
SATZ_ANFAENGE = ("Video-Setup: ", "Meldung: ", "Figuren: ", "Unbekannte oder inaktive Marke",
                 "Ohne Namen kein Speichern")
MELDUNG_UNGUELTIG = "Meldung: Ungültiger Eintrag."
MELDUNG_ZU_VIELE = "Meldung: Zu viele Einträge."
FIGUR_NICHT_WAEHLBAR = "Video-Setup: Diese Figur ist für die Marke nicht wählbar."
# psql zeigt kein SQLSTATE; 23503 der Figur erkennt man am Namen des Fremdschluessels (gleich in jeder Sprache)
FIGUR_FREMDSCHLUESSEL = "video_setup_figur_fkey"
LESEN_FUNKTION = "marketing.video_setup_lesen(text)"


# ─── Gemeinsames ─────────────────────────────────────────────────────────


def _jsonb(wert) -> str:
    return f"{lit(json.dumps(wert, ensure_ascii=False))}::jsonb"


def _text_array(werte: list[str]) -> str:
    return f"ARRAY[{', '.join(lit(w) for w in werte)}]::text[]"


def _schreiben_117(bauen) -> dict:
    """_schreiben, nur mit den Saetzen aus 117 nach aussen: Fremdschluessel der Figur (gleichzeitig geloescht) wird
    der Satz einer nicht waehlbaren Figur; jede andere Antwort der Datenbank 503 ohne ihren Text."""
    try:
        return _schreiben(bauen)
    except HTTPException as e:
        grund = e.detail if isinstance(e.detail, str) else ""
        if e.status_code != 422 or grund == _UNGUELTIGE_EINGABE or grund.startswith(SATZ_ANFAENGE):
            raise
        if FIGUR_FREMDSCHLUESSEL in grund:
            raise HTTPException(422, FIGUR_NICHT_WAEHLBAR)
        log.warning("Video-Setup: unerwartete Antwort der Datenbank")
        raise HTTPException(503, _NICHT_ERREICHBAR)


def _anzahl(zeile: dict, feld: str) -> int:
    wert = zeile.get(feld)
    if isinstance(wert, bool) or not isinstance(wert, int):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return wert


def _setup(zeile: dict) -> dict:
    s = zeile.get("s")
    if not isinstance(s, dict):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return s


def _text_oder_none(wert, feld: str) -> str | None:
    """Text oder None; "" gilt als nicht gesetzt (Vorgabe)."""
    if wert is None or wert == "":
        return None
    if not isinstance(wert, str):
        raise HTTPException(422, f"{feld} muss Text sein")
    return wert


def _namen(wert, feld: str) -> list[str]:
    if wert is None:
        return []
    if not isinstance(wert, list) or not all(isinstance(x, str) for x in wert):
        raise HTTPException(422, f"{feld} muss eine Liste von Namen sein")
    return wert


# ─── Lesen und Speichern ─────────────────────────────────────────────────


def fuer_arbeit(mandant: str) -> dict | None:
    """Setup der Marke fuer ein Werk (video_setup_lesen). Jeder Fehler, auch eine fehlende 117, wird None, mit einer
    Logzeile ohne Inhalte der Marke. Wirft nie: arbeit() in werkbank.py ruft es fuer jedes Werk."""
    try:
        m = _marke_kennung(mandant)
        s = (_lesen_einer(lambda: f"SELECT marketing.video_setup_lesen({lit(m)}) AS s") or {}).get("s")
        if isinstance(s, dict):
            return s
        log.warning("Video-Setup: keine lesbare Antwort fuer ein Werk")
    except Exception as e:
        log.warning("Video-Setup fuer ein Werk nicht lesbar (%s %s)", type(e).__name__,
                    getattr(e, "status_code", ""))
    return None


def _leer() -> dict:
    return {"setup": None, "figuren": {"eigene": [], "waehlbar": [], "vorschlaege": []},
            "auswahl": {"stimmen": [], "bild_ordner": [], "code_ordner": [], "foliensaetze": []},
            "eingerichtet": False}


def _liste(wert) -> list:
    return [x for x in wert if isinstance(x, dict)] if isinstance(wert, list) else []


def _wort(wert) -> str:
    return wert if isinstance(wert, str) else ""


# Die Auswahl in EINER Lesung; von der Hoerprobe kommt nur, ob es eine gibt (die Adresse bleibt in der Datenbank)
_AUSWAHL_SQL = (
    "(SELECT coalesce(jsonb_agg(jsonb_build_object('kennung', kennung, 'name', name, 'art', angaben->>'art', "
    "'sprache', angaben->>'sprache', 'hoerprobe', coalesce(angaben->>'probe', '') <> '') "
    "ORDER BY lower(name), kennung), '[]'::jsonb) FROM marketing.video_gemeldet WHERE art = 'stimme') AS stimmen, "
    "(SELECT coalesce(jsonb_agg(kennung ORDER BY kennung), '[]'::jsonb) FROM marketing.video_gemeldet "
    "WHERE art = 'bild_ordner') AS bild_ordner, "
    "(SELECT coalesce(jsonb_agg(kennung ORDER BY kennung), '[]'::jsonb) FROM marketing.video_gemeldet "
    "WHERE art = 'code_ordner') AS code_ordner, "
    "(SELECT coalesce(jsonb_agg(jsonb_build_object('name', kennung, 'format', angaben->>'format', "
    "'fuehrt_zu', angaben->>'fuehrt_zu') ORDER BY kennung), '[]'::jsonb) FROM marketing.video_gemeldet "
    "WHERE art = 'foliensatz') AS foliensaetze")


def lesen(mandant: str) -> dict:
    """Fuer die Markenseite: {setup, figuren, auswahl: {stimmen, bild_ordner, code_ordner, foliensaetze},
    eingerichtet}. Fehlt 117, eingerichtet False und alles leer. Jede Stimme nur mit Kennung, Name, art, sprache und
    hoerprobe (ob es eine gibt); jeder Foliensatz mit Name, format und fuehrt_zu. DB-Fehler 503."""
    m = _marke_kennung(mandant)
    da = _lesen_einer(lambda: f"SELECT to_regprocedure({lit(LESEN_FUNKTION)}) IS NOT NULL AS da") or {}
    if da.get("da") is not True:
        return _leer()
    z = _lesen_einer(lambda: f"SELECT marketing.video_setup_lesen({lit(m)}) AS setup, "
                             f"marketing.video_figuren_fuer({lit(m)}) AS figuren, {_AUSWAHL_SQL}")
    if not z or not isinstance(z.get("setup"), dict) or not isinstance(z.get("figuren"), dict):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    stimmen = [{"kennung": _wort(s.get("kennung")), "name": _wort(s.get("name")), "art": _wort(s.get("art")),
                "sprache": _wort(s.get("sprache")), "hoerprobe": s.get("hoerprobe") is True}
               for s in _liste(z.get("stimmen"))]
    saetze = [{"name": _wort(f.get("name")), "format": _wort(f.get("format")), "fuehrt_zu": _wort(f.get("fuehrt_zu"))}
              for f in _liste(z.get("foliensaetze"))]
    ordner = {art: [n for n in z[art] if isinstance(n, str)] if isinstance(z.get(art), list) else []
              for art in ("bild_ordner", "code_ordner")}
    return {"setup": z["setup"], "figuren": z["figuren"],
            "auswahl": {"stimmen": stimmen, **ordner, "foliensaetze": saetze}, "eingerichtet": True}


def speichern(mandant: str, werte: dict, von: str) -> dict:
    """Setup der Marke speichern (video_setup_speichern) -> Setup wie video_setup_lesen. werte: foliensatz, figur,
    stimme (Text, leer = Vorgabe), ohne_figur (bool), bild_ordner, code_ordner (Namen); jeder andere Schluessel 422
    (ein Tippfehler setzte sonst still einen Wert auf die Vorgabe zurueck). Saetze der Datenbank 422."""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    if not isinstance(werte, dict):
        raise HTTPException(422, "werte muss ein Objekt sein")
    if not set(werte) <= set(SPEICHERN_FELDER):
        raise HTTPException(422, f"werte kennt nur {', '.join(SPEICHERN_FELDER)}")
    foliensatz = _text_oder_none(werte.get("foliensatz"), "foliensatz")
    figur = _text_oder_none(werte.get("figur"), "figur")
    stimme = _text_oder_none(werte.get("stimme"), "stimme")
    ohne_figur = werte.get("ohne_figur", False)
    if not isinstance(ohne_figur, bool):
        raise HTTPException(422, "ohne_figur muss wahr oder falsch sein")
    bild, code = _namen(werte.get("bild_ordner"), "bild_ordner"), _namen(werte.get("code_ordner"), "code_ordner")
    return _setup(_schreiben_117(lambda:
        f"SELECT marketing.video_setup_speichern({lit(m)}, {lit(foliensatz)}, {lit(figur)}, {lit(ohne_figur)}, "
        f"{lit(stimme)}, {_text_array(bild)}, {_text_array(code)}, {lit(v)}) AS s"))


# ─── Pult: Markenseite ───────────────────────────────────────────────────


@pult_router.get("/{mandant}")
def pult_lesen(mandant: str, x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    return lesen(mandant)


@pult_router.post("/{mandant}")
def pult_speichern(mandant: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Body: die Felder aus speichern() und von. -> {setup}"""
    _schluessel(x_pult_key)
    werte = {k: w for k, w in payload.items() if k != "von"}
    return {"setup": speichern(mandant, werte, payload.get("von"))}


# ─── Arbeiter: was es beim Rechner gibt ──────────────────────────────────
# Jede Meldung ersetzt die ganze Liste ihrer Art (video_gemeldet_setzen). Nur Kennungen und Namen, nie Pfade.


def _melden(art: str, eintraege: list[dict]) -> int:
    return _anzahl(_schreiben_117(lambda:
        f"SELECT marketing.video_gemeldet_setzen({lit(art)}, {_jsonb(eintraege)}) AS n"), "n")


def _eingang(payload: dict, feld: str, maximal: int) -> list:
    liste = payload.get(feld)
    if not isinstance(liste, list):
        raise HTTPException(422, f"{feld} muss eine Liste sein")
    if len(liste) > maximal:
        raise HTTPException(422, MELDUNG_ZU_VIELE)
    return liste


def _stimme(e) -> dict:
    """{kennung, name?, angaben}: name auf NAME_MAX gekuerzt (leer: es gilt die Kennung), leere Angaben fallen weg.
    Kennung und Laengen der Angaben prueft die Datenbank (ein Fehler lehnt die ganze Meldung ab)."""
    if not isinstance(e, dict):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    eintrag = {"kennung": e.get("kennung")}
    name = e.get("name")
    if name is not None and not isinstance(name, str):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    name = (name or "").strip()[:NAME_MAX].strip()
    if name:
        eintrag["name"] = name
    angaben = {}
    for feld in STIMME_ANGABEN:
        wert = e.get(feld)
        if wert is not None and not isinstance(wert, str):
            raise HTTPException(422, MELDUNG_UNGUELTIG)
        if wert and wert.strip():
            angaben[feld] = wert.strip()
    eintrag["angaben"] = angaben
    return eintrag


@arbeiter_router.post("/konto-stimmen")
def konto_stimmen_melden(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{stimmen: [{kennung, name, art, sprache, probe}]}: die Stimmen des Kontos. -> {ok, anzahl}"""
    _bild_schluessel(x_bild_key)
    stimmen = [_stimme(e) for e in _eingang(payload, "stimmen", STIMMEN_MAX)]
    return {"ok": True, "anzahl": _melden("stimme", stimmen)}


def _ordner_namen(payload: dict, feld: str) -> list[str]:
    """Namen nach dem Ordner-Muster, ohne doppelte; die anderen fallen still heraus (nie geloggt: es koennte ein Pfad
    darunter sein). Die Art muss als Liste da sein (leer erlaubt): eine falsch geformte Meldung aendert nichts."""
    roh = payload.get(feld)
    if not isinstance(roh, list) or len(roh) > ORDNER_EINGANG_MAX:
        raise HTTPException(422, f"{feld} muss eine Liste mit höchstens {ORDNER_EINGANG_MAX} Einträgen sein")
    gut = sorted({n for n in roh if isinstance(n, str) and ORDNER_MUSTER.fullmatch(n)})
    if len(gut) != len(roh):
        log.info("Ordner gemeldet (%s): %d angenommen, %d verworfen oder doppelt", feld, len(gut), len(roh) - len(gut))
    return gut


@arbeiter_router.post("/ordner")
def ordner_melden(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{bild: [...], code: [...]}: die Ordner-Namen des Rechners, beide Schluessel Pflicht. Beide Arten in EINER
    Anweisung (eine Transaktion): die Meldung ersetzt beide Listen oder keine. -> {ok, bild, code}"""
    _bild_schluessel(x_bild_key)
    bild = [{"kennung": n} for n in _ordner_namen(payload, "bild")]
    code = [{"kennung": n} for n in _ordner_namen(payload, "code")]
    zeile = _schreiben_117(lambda:
        f"SELECT marketing.video_gemeldet_setzen('bild_ordner', {_jsonb(bild)}) AS bild, "
        f"marketing.video_gemeldet_setzen('code_ordner', {_jsonb(code)}) AS code")
    return {"ok": True, "bild": _anzahl(zeile, "bild"), "code": _anzahl(zeile, "code")}


def _foliensatz(e) -> dict:
    """{kennung: name, angaben: {format, fuehrt_zu?}}. Anders als bei den Ordnern lehnt ein ungueltiger Eintrag die
    ganze Meldung ab: die meldende Seite soll es merken."""
    if not isinstance(e, dict):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    name, fmt, fuehrt_zu = e.get("name"), e.get("format"), e.get("fuehrt_zu")
    if (not isinstance(name, str) or not SKILL_MUSTER.fullmatch(name) or name in HAUS_FOLIENSAETZE
            or fmt not in FORMATE
            or (fuehrt_zu is not None and (not isinstance(fuehrt_zu, str) or len(fuehrt_zu) > FUEHRT_ZU_MAX))):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    angaben = {"format": fmt}
    if fuehrt_zu and fuehrt_zu.strip():
        angaben["fuehrt_zu"] = fuehrt_zu.strip()
    return {"kennung": name, "angaben": angaben}


@arbeiter_router.post("/foliensaetze")
def foliensaetze_melden(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{saetze: [{name, format, fuehrt_zu}]}: die freigegebenen Skills, die als Foliensatz taugen. -> {ok, anzahl}"""
    _bild_schluessel(x_bild_key)
    saetze = [_foliensatz(e) for e in _eingang(payload, "saetze", FOLIENSAETZE_MAX)]
    return {"ok": True, "anzahl": _melden("foliensatz", saetze)}


# ─── Arbeiter: Setup ohne Werk, Skill, Vorschlag ─────────────────────────
# Die Marke kommt hier als Angabe des Aufrufers: hinter dem Schluessel stehen nur eigene Programme am PC.


@arbeiter_router.get("/video-setup/{mandant}")
def setup_ohne_werk(mandant: str, x_bild_key: str | None = Header(None)):
    """Setup einer Marke ohne Werk (Hermes-Weg); dieselbe Funktion wie am Werk. -> {setup} (None ohne 117)"""
    _bild_schluessel(x_bild_key)
    return {"setup": fuer_arbeit(_marke_kennung(mandant))}


@arbeiter_router.post("/video-setup/{mandant}/skill")
def skill_setzen(mandant: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{format, skill}: Standard-Skill der Marke fuer ein Format; skill leer loescht den Eintrag. -> {setup}"""
    _bild_schluessel(x_bild_key)
    m = _marke_kennung(mandant)
    fmt = payload.get("format")
    if not isinstance(fmt, str):
        raise HTTPException(422, "format muss Text sein")
    skill = _text_oder_none(payload.get("skill"), "skill")
    return {"setup": _setup(_schreiben_117(lambda:
        f"SELECT marketing.video_setup_skill_setzen({lit(m)}, {lit(fmt)}, {lit(skill)}, {lit(SKILL_VON)}) AS s"))}


@arbeiter_router.post("/figur-vorschlag")
def figur_vorschlag(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{mandant, beschreibung, wozu, preis_hinweis}: Vorschlag des Agenten fuer eine Figur; bestellt nichts.
    -> {id}"""
    _bild_schluessel(x_bild_key)
    m = _marke_kennung(payload.get("mandant"))
    beschreibung = payload.get("beschreibung")
    if not isinstance(beschreibung, str):
        raise HTTPException(422, "beschreibung muss Text sein")
    wozu = _text_oder_none(payload.get("wozu"), "wozu") or ""
    preis = _text_oder_none(payload.get("preis_hinweis"), "preis_hinweis") or ""
    zeile = _schreiben_117(lambda:
        f"SELECT marketing.video_figur_vorschlag_anlegen({lit(m)}, {lit(beschreibung)}, {lit(wozu)}, {lit(preis)}, "
        f"{lit(VORSCHLAG_VON)}) AS id")
    vid = zeile.get("id")
    if not isinstance(vid, str) or not vid:
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"id": vid}

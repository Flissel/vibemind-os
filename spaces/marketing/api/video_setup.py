"""Video-Setup je Marke (Plan 2026-12-16-video-setup-je-marke, Migration 117): Lesen, Speichern, Melden, Figuren
hochladen, Hoerprobe durchreichen.

  /api/pult/video-setup/{mandant}            Markenseite (X-Pult-Key, pult._schluessel): Setup lesen und speichern
  /api/marke/arbeiter/video-setup/...        Arbeiter am PC (X-Bild-Key, bilder._bild_schluessel): was es beim Rechner
                                             gibt (Stimmen des Kontos, Ordner, Foliensaetze), Setup einer Marke ohne
                                             Werk, Standard-Skill je Format, Vorschlag fuer eine Figur, Bilder einer
                                             hochgeladenen Figur, Clip einer Person und Liste der Personen (121)
Eingehaengt ueber die Router von marke.py (server.py bindet sie schon ein und bleibt unberuehrt): marke.py importiert
dieses Modul an seinem Ende, dieses Modul haengt seine Router an seinem Ende an die von marke.py.
Die Markenseite ruft die Figuren-Funktionen und stimmprobe_holen direkt (Aufgabe 4), ohne eigene Route hier.
Die Regeln (Muster, Grenzen, Besitz und Freigabe der Figur) stehen in den Funktionen aus 117; hier nur Form und
Weitergabe. Geschrieben wird ausschliesslich ueber diese Funktionen. Fehlervertrag aus 117: jede Ablehnung ist P0001
mit einem ganzen Satz, die Klasse vorn ("Video-Setup: ...", "Meldung: ...", "Figuren: ...", dazu "Unbekannte oder
inaktive Marke" und "Ohne Namen kein Speichern"); nur diese Saetze gehen als 422 nach aussen, nie ein roher Fehler der
Datenbank. Die Adresse einer Hoerprobe verlaesst die API nie; stimmprobe_holen ist der einzige Abruf nach aussen und
nimmt die Adresse nur aus der Datenbank. Bilder einer Figur und der Clip einer Person (clip.mp4) liegen in der
Firmen-Ablage unter _figuren/<kennung>/ (nie im Repository).
Marken sehen einander nicht (Aufgabe 3b): die Auswahl zeigt nur die fuer die Marke sichtbaren Foliensaetze, keine
gemeldeten Ordner. Ordner teilt der Betreiber zu (video_setup_ordner_zuteilen, beim Ausrollen von Hand); dafuer gibt
es keine Route, und speichern nimmt sie nicht an.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import logging
import os
import re
import shutil
import stat
import urllib.error
import urllib.parse
import urllib.request
import uuid

from fastapi import APIRouter, Body, Header, HTTPException
from fastapi.responses import FileResponse

from spaces.marketing.api import medienablage
from spaces.marketing.api.bilder import _bild_schluessel
from spaces.marketing.api.marke import _JPEG, _PNG, _marke_kennung, _von
from spaces.marketing.api.marke import arbeiter_router as _marke_arbeiter_router
from spaces.marketing.api.marke import pult_router as _marke_pult_router
from spaces.marketing.api.pult import (_NICHT_ERREICHBAR, _UNGUELTIGE_EINGABE, _lesen, _lesen_einer, _schluessel,
                                       _schreiben, lit)

log = logging.getLogger(__name__)
# Unter den prefixen von marke.py: pult_router -> /api/pult/video-setup,
# arbeiter_router -> /api/marke/arbeiter/video-setup
pult_router = APIRouter(prefix="/video-setup")
arbeiter_router = APIRouter(prefix="/video-setup")

FORMATE = ("erklaervideo", "reel", "podcast")
HAUS_FOLIENSAETZE = ("standard", "erklaer")
ORDNER_MUSTER = re.compile(r"[a-z0-9_]{1,30}")
SKILL_MUSTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
# Grenzen wie 117 (video_gemeldet_setzen); vorher geprueft, damit eine riesige Meldung nie als SQL ankommt
STIMMEN_MAX, FOLIENSAETZE_MAX = 500, 100
ORDNER_EINGANG_MAX = 200                # Eingang je Ordner-Art vor dem Filtern; die Datenbank nimmt 50
NAME_MAX, FUEHRT_ZU_MAX = 60, 200
STIMME_ANGABEN = ("art", "sprache", "probe")
SPEICHERN_FELDER = ("foliensatz", "figur", "ohne_figur", "stimme")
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
# Person als Figur (121): gibt es diese Funktion nicht, zeigt die Markenseite nichts zu Personen (personen_eingerichtet)
PERSON_FUNKTION = "marketing.video_figur_person_anlegen(text, text, text, text, text, text, text, text)"
# Setup einer Marke, das sich nicht lesen liess (fuer_arbeit); der PC laesst das Werk warten
NICHT_LESBAR = {"nicht_lesbar": True}

# Figuren (117: Kennung wie ein Ordner-Name, hoechstens 20 eigene je Marke)
FIGUR_MUSTER = re.compile(r"[a-z0-9_]{1,30}")
FIGUR_BYTES_MAX = 4 * 1024 * 1024
FIGUR_KANTE_MAX = 4096
FIGUR_KANTE = 640
FIGUR_ABWEICHUNG = 0.02                 # so viel duerfen Breite und Hoehe auseinander liegen
FIGUR_BILDER = ("zu", "halb", "offen")
FIGUREN_ORDNER = "_figuren"             # in der Firmen-Ablage; kein Name einer Firma (medienablage.firma_ok)
FIGUR_VERSUCHE = 50                     # Kennung, dann _2 bis _50
FIGUR_LEER = "Figuren: Ein Bild ist leer."
FIGUR_ANZAHL = "Figuren: Ein Bild oder drei Bilder (zu, halb, offen)."
FIGUR_NAME = "Figuren: Der Name braucht 1 bis 60 Zeichen."
FIGUR_KEIN_BILD = "Figuren: Nur PNG oder JPG."
FIGUR_KAPUTT = "Figuren: Ein Bild ist beschädigt."
FIGUR_ZU_GROSS = "Figuren: Ein Bild ist größer als 4 MB."
FIGUR_ZU_BREIT = "Figuren: Ein Bild ist breiter oder höher als 4096 Pixel."
FIGUR_NICHT_QUADRATISCH = "Figuren: Die Bilder müssen quadratisch sein."
FIGUR_UNGLEICH = "Figuren: Die drei Bilder müssen gleich groß sein."
FIGUR_KENNUNG = "Figuren: Ungültige Kennung."
FIGUR_VERGEBEN = "Figuren: Diese Kennung ist schon vergeben."
FIGUR_ANGABEN = "Figuren: Ungültige Angaben."
FIGUR_ABLAGE = "Figuren: Die Ablage für Figuren ist nicht bereit."
VORSCHLAG_UNBEKANNT = "Figuren: Unbekannter Vorschlag."

# Personen (121: Art person, ein Clip mit dokumentierter Einwilligung, gehoert nur der eigenen Marke). Der Clip liegt
# neben den Bildfiguren unter _figuren/<kennung>/clip.mp4; erkannt wird er an "ftyp" in den Bytes 4 bis 7.
PERSON_BYTES_MAX = 48 * 1024 * 1024
PERSON_DATEI = "clip.mp4"
PERSON_ARTEN = ("eigene", "schriftlich")
AUSSCHNITTE = ("anfang", "mitte", "ende")
PERSON_NAME_MAX = 80
PERSON_KENNZEICHEN = b"ftyp"
PERSON_LEER = "Figuren: Der Clip ist leer."
PERSON_ZU_GROSS = "Figuren: Der Clip ist größer als 48 MB."
PERSON_KEIN_VIDEO = "Figuren: Nur MP4 oder MOV."
PERSON_NAME = "Figuren: Der Name der Person braucht 1 bis 80 Zeichen."
PERSON_EINWILLIGUNG = "Figuren: Ohne bestätigte Einwilligung wird keine Person gespeichert."
PERSON_AUSSCHNITT = "Figuren: Unbekannter Ausschnitt."
FASSUNG_MUSTER = re.compile(r"[0-9a-f]{64}")
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})

# Hoerprobe: die fertige Vorschau des Sprachdienstes, durchgereicht (die Markenseite laedt nur von der eigenen Adresse)
STIMME_MUSTER = re.compile(r"[A-Za-z0-9]{8,64}")
STIMMPROBE_MAX = 2 * 1024 * 1024
STIMMPROBE_ENV = "MARKETING_STIMMPROBE_HOSTS"
STIMMPROBE_VORGABE = frozenset({"storage.googleapis.com"})
STIMMPROBE_ZEIT_S = 10
_TON_TYP = re.compile(r"audio/[a-z0-9.+-]{1,60}")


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


# ─── Lesen und Speichern ─────────────────────────────────────────────────


def fuer_arbeit(mandant: str) -> dict | None:
    """Setup der Marke fuer ein Werk (video_setup_lesen). None nur, wenn 117 fehlt (dieselbe Probe wie lesen): dann
    wie heute ohne Setup. Jeder andere Fehler (Datenbank, kaputte Antwort, ungueltige Kennung, auch eine gescheiterte
    Probe) wird {"nicht_lesbar": True}: ein nicht lesbares Setup ist kein leeres, das Werk wartet (claw/video_setup,
    Hinweis setup_nicht_lesbar). Logzeile ohne Inhalte der Marke. Wirft nie: arbeit() in werkbank.py ruft es fuer
    jedes Werk.

    Im selben Lesen (Video-Setup-Anschluss): ordner_zugeteilt, ob der Marke je Ordner zugeteilt wurden (ordner_am in
    video_setup gesetzt, auch leer zugeteilt; ohne Zeile False). Direkt aus der Tabelle, ohne Migration; die API
    verbindet sich als Eigentuemer wie bei den anderen Lesern dieses Moduls. Kommt kein Wahrheitswert, fehlt das
    Feld (der Arbeiter liest das wie nie zugeteilt)."""
    try:
        m = _marke_kennung(mandant)
        zeile = _lesen_einer(lambda: f"SELECT marketing.video_setup_lesen({lit(m)}) AS s, EXISTS (SELECT 1 FROM "
                                     f"marketing.video_setup WHERE mandant = {lit(m)} AND ordner_am IS NOT NULL) "
                                     f"AS zugeteilt") or {}
        s = zeile.get("s")
        if isinstance(s, dict):
            zugeteilt = zeile.get("zugeteilt")
            return {**s, "ordner_zugeteilt": zugeteilt} if isinstance(zugeteilt, bool) else s
        log.warning("Video-Setup: keine lesbare Antwort fuer ein Werk")
    except Exception as e:
        log.warning("Video-Setup fuer ein Werk nicht lesbar (%s %s)", type(e).__name__,
                    getattr(e, "status_code", ""))
    try:
        probe = _lesen_einer(lambda: f"SELECT to_regprocedure({lit(LESEN_FUNKTION)}) IS NOT NULL AS da")
        da = (probe or {}).get("da")
    except Exception as e:
        log.warning("Video-Setup: Probe auf 117 gescheitert (%s)", type(e).__name__)
        da = None
    return None if da is False else dict(NICHT_LESBAR)


def _leer() -> dict:
    return {"setup": None, "figuren": {"eigene": [], "waehlbar": [], "vorschlaege": []},
            "auswahl": {"stimmen": [], "foliensaetze": []},
            "eingerichtet": False}


def _liste(wert) -> list:
    return [x for x in wert if isinstance(x, dict)] if isinstance(wert, list) else []


def _wort(wert) -> str:
    return wert if isinstance(wert, str) else ""


def _auswahl_sql(m: str) -> str:
    """Die Auswahl in EINER Lesung; von der Hoerprobe kommt nur, ob es eine gibt (die Adresse bleibt in der
    Datenbank). Foliensaetze nur die fuer die Marke sichtbaren, gefiltert in der Datenbank, ohne mandant."""
    return (
        "(SELECT coalesce(jsonb_agg(jsonb_build_object('kennung', kennung, 'name', name, 'art', angaben->>'art', "
        "'sprache', angaben->>'sprache', 'hoerprobe', coalesce(angaben->>'probe', '') <> '') "
        "ORDER BY lower(name), kennung), '[]'::jsonb) FROM marketing.video_gemeldet WHERE art = 'stimme') AS stimmen, "
        "(SELECT coalesce(jsonb_agg(jsonb_build_object('name', kennung, 'format', angaben->>'format', "
        "'fuehrt_zu', angaben->>'fuehrt_zu') ORDER BY kennung), '[]'::jsonb) FROM marketing.video_gemeldet "
        f"WHERE art = 'foliensatz' AND marketing.video_foliensatz_sichtbar({lit(m)}, kennung)) AS foliensaetze")


def lesen(mandant: str) -> dict:
    """Fuer die Markenseite: {setup, figuren, auswahl: {stimmen, foliensaetze}, eingerichtet}. Fehlt 117, eingerichtet
    False und alles leer. Jede Stimme nur mit Kennung, Name, art, sprache und hoerprobe (ob es eine gibt); jeder
    sichtbare Foliensatz mit Name, format und fuehrt_zu. Die zugeteilten Ordner stehen im Setup. DB-Fehler 503."""
    m = _marke_kennung(mandant)
    da = _lesen_einer(lambda: f"SELECT to_regprocedure({lit(LESEN_FUNKTION)}) IS NOT NULL AS da") or {}
    if da.get("da") is not True:
        return _leer()
    z = _lesen_einer(lambda: f"SELECT marketing.video_setup_lesen({lit(m)}) AS setup, "
                             f"marketing.video_figuren_fuer({lit(m)}) AS figuren, {_auswahl_sql(m)}")
    if not z or not isinstance(z.get("setup"), dict) or not isinstance(z.get("figuren"), dict):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    stimmen = [{"kennung": _wort(s.get("kennung")), "name": _wort(s.get("name")), "art": _wort(s.get("art")),
                "sprache": _wort(s.get("sprache")), "hoerprobe": s.get("hoerprobe") is True}
               for s in _liste(z.get("stimmen"))]
    saetze = [{"name": _wort(f.get("name")), "format": _wort(f.get("format")), "fuehrt_zu": _wort(f.get("fuehrt_zu"))}
              for f in _liste(z.get("foliensaetze"))]
    return {"setup": z["setup"], "figuren": z["figuren"],
            "auswahl": {"stimmen": stimmen, "foliensaetze": saetze}, "eingerichtet": True}


def personen_eingerichtet() -> bool:
    """Gibt es die Funktion aus 121 (PERSON_FUNKTION)? Dieselbe Probe wie in `lesen`. Nur genau True heisst ja; jede
    andere Antwort und jeder Fehler heissen nein (die Seite zeigt dann nichts zu Personen). Wirft nie."""
    try:
        probe = _lesen_einer(lambda: f"SELECT to_regprocedure({lit(PERSON_FUNKTION)}) IS NOT NULL AS da")
        return (probe or {}).get("da") is True
    except Exception as e:  # noqa: BLE001
        log.warning("Figuren: Probe auf 121 gescheitert (%s)", type(e).__name__)
        return False


def speichern(mandant: str, werte: dict, von: str) -> dict:
    """Setup der Marke speichern (video_setup_speichern) -> Setup wie video_setup_lesen. werte: foliensatz, figur,
    stimme (Text, leer = Vorgabe), ohne_figur (bool); jeder andere Schluessel 422 (ein Tippfehler setzte sonst still
    einen Wert auf die Vorgabe zurueck), auch die Ordner: die teilt der Betreiber zu. Saetze der Datenbank 422."""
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
    return _setup(_schreiben_117(lambda:
        f"SELECT marketing.video_setup_speichern({lit(m)}, {lit(foliensatz)}, {lit(figur)}, {lit(ohne_figur)}, "
        f"{lit(stimme)}, {lit(v)}) AS s"))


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


@arbeiter_router.post("/clip-figur")
def clip_figur(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{szene: uuid, variante: int >= 0, figur: Kennung oder null}: mit welcher Figur der Clip gebaut wurde, direkt
    nach der Meldung des Clips (video_clip_figur_setzen; die Funktion setzt nur an einer Szene dieser Variante mit
    Clip). Alle drei Schluessel Pflicht; eine falsche Form 422 ohne SQL. -> {ok}"""
    _bild_schluessel(x_bild_key)
    szene, variante, figur = payload.get("szene"), payload.get("variante"), payload.get("figur", ...)
    try:
        szene = str(uuid.UUID(szene)) if isinstance(szene, str) else None
    except ValueError:
        szene = None
    if (szene is None or isinstance(variante, bool) or not isinstance(variante, int) or variante < 0
            or (figur is not None and (not isinstance(figur, str) or not FIGUR_MUSTER.fullmatch(figur)))):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    zeile = _schreiben_117(lambda:
        f"SELECT marketing.video_clip_figur_setzen({lit(szene)}::uuid, {variante}, "
        f"{'NULL' if figur is None else lit(figur)}) AS ok")
    ok = zeile.get("ok")
    if not isinstance(ok, bool):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"ok": ok}


def _foliensatz(e) -> dict:
    """{kennung: name, angaben: {format, fuehrt_zu?, mandant}}. mandant Pflicht: 'allgemein' (alle Marken) oder die
    Kennung einer Marke (Muster wie medienablage.firma_ok; die Marke muss nicht bestehen). Anders als bei den Ordnern
    lehnt ein ungueltiger Eintrag die ganze Meldung ab: die meldende Seite soll es merken."""
    if not isinstance(e, dict):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    name, fmt, fuehrt_zu, mandant = e.get("name"), e.get("format"), e.get("fuehrt_zu"), e.get("mandant")
    if (not isinstance(name, str) or not SKILL_MUSTER.fullmatch(name) or name in HAUS_FOLIENSAETZE
            or fmt not in FORMATE
            or (fuehrt_zu is not None and (not isinstance(fuehrt_zu, str) or len(fuehrt_zu) > FUEHRT_ZU_MAX))
            or not medienablage.firma_ok(mandant)):
        raise HTTPException(422, MELDUNG_UNGUELTIG)
    angaben = {"format": fmt}
    if fuehrt_zu and fuehrt_zu.strip():
        angaben["fuehrt_zu"] = fuehrt_zu.strip()
    angaben["mandant"] = mandant
    return {"kennung": name, "angaben": angaben}


@arbeiter_router.post("/foliensaetze")
def foliensaetze_melden(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{saetze: [{name, format, fuehrt_zu, mandant}]}: die freigegebenen Skills, die als Foliensatz taugen, je mit der
    Marke, fuer die sie gelten ('allgemein': alle). -> {ok, anzahl}"""
    _bild_schluessel(x_bild_key)
    saetze = [_foliensatz(e) for e in _eingang(payload, "saetze", FOLIENSAETZE_MAX)]
    return {"ok": True, "anzahl": _melden("foliensatz", saetze)}


# ─── Arbeiter: Setup ohne Werk, Skill, Vorschlag ─────────────────────────
# Die Marke kommt hier als Angabe des Aufrufers: hinter dem Schluessel stehen nur eigene Programme am PC.


@arbeiter_router.get("/marke/{mandant}")
def setup_ohne_werk(mandant: str, x_bild_key: str | None = Header(None)):
    """Setup einer Marke ohne Werk (Hermes-Weg); dieselbe Funktion wie am Werk. -> {setup} (None ohne 117); nicht
    lesbar 503 (nie {"setup": null}, das hiesse ohne 117)"""
    _bild_schluessel(x_bild_key)
    setup = fuer_arbeit(_marke_kennung(mandant))
    if setup is not None and setup.get("nicht_lesbar") is True:
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"setup": setup}


@arbeiter_router.post("/marke/{mandant}/skill")
def skill_setzen(mandant: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{format, skill}: Standard-Skill der Marke fuer ein Format; skill leer loescht den Eintrag. -> {setup}
    Der Skill muss vorher gemeldet und fuer die Marke sichtbar sein (eigen oder allgemein), sonst 422
    ("Unbekannter Foliensatz.")."""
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


# ─── Figuren: hochladen, freigeben, loeschen ─────────────────────────────
# Die Bilder liegen in der Firmen-Ablage unter _figuren/<kennung>/<zu|halb|offen>.png. Eine Kennung geht erst in einen
# Pfad, wenn sie dem Muster entspricht; ein vorhandener Ordner wird nie ueberschrieben (os.mkdir belegt ihn).


def _figur_bild(roh) -> tuple[bytes, tuple[int, int]]:
    """figur_bild_pruefen und dazu die Groesse vor dem Verkleinern (fuer den Vergleich der drei Bilder)."""
    if not isinstance(roh, bytes) or not roh:
        raise HTTPException(422, FIGUR_LEER)
    if len(roh) > FIGUR_BYTES_MAX:
        raise HTTPException(422, FIGUR_ZU_GROSS)
    if roh.startswith(_PNG):
        fmt = "PNG"
    elif roh.startswith(_JPEG):
        fmt = "JPEG"
    else:
        raise HTTPException(422, FIGUR_KEIN_BILD)
    # Ein JPEG mit MPF-Kopf (Mehrbild, etwa vom Handy) oeffnet Pillow als MPO; es gilt als JPEG (erstes Bild)
    formate = ("PNG",) if fmt == "PNG" else ("JPEG", "MPO")
    from PIL import Image, ImageOps
    # Der ganze Pillow-Block: jede Ausnahme ausser dem eigenen Satz ist ein beschaedigtes Bild (Pillow wirft auch
    # SyntaxError, etwa bei falscher Pruefsumme eines Blocks oder kaputten Aufnahmedaten, und struct.error)
    try:
        with Image.open(io.BytesIO(roh)) as bild:
            if bild.format not in formate:
                raise HTTPException(422, FIGUR_KAPUTT)
            breite, hoehe = bild.size
            if max(breite, hoehe) > FIGUR_KANTE_MAX:
                raise HTTPException(422, FIGUR_ZU_BREIT)
            if abs(breite - hoehe) > FIGUR_ABWEICHUNG * max(breite, hoehe):
                raise HTTPException(422, FIGUR_NICHT_QUADRATISCH)
            bild.verify()
        with Image.open(io.BytesIO(roh)) as bild:
            bild.load()   # ganz dekodieren: abgeschnittene Dateien bestehen verify()
            gedreht = ImageOps.exif_transpose(bild)   # so, wie das Bild aufgenommen wurde
            groesse = gedreht.size
            klein = gedreht.convert("RGBA").resize((FIGUR_KANTE, FIGUR_KANTE), Image.Resampling.LANCZOS)
        # neu aus den Bildpunkten gebaut: keine Aufnahmedaten (EXIF), kein Text, kein Farbprofil im Ergebnis
        sauber = Image.frombytes("RGBA", klein.size, klein.tobytes())
        aus = io.BytesIO()
        sauber.save(aus, "PNG", optimize=True)
    except HTTPException:
        raise
    except Exception as f:
        log.info("Figuren: Bild abgewiesen (%s)", type(f).__name__)
        raise HTTPException(422, FIGUR_KAPUTT)
    return aus.getvalue(), groesse


def figur_bild_pruefen(roh: bytes) -> bytes:
    """PNG oder JPG nach Inhalt (Pillow, ganz dekodiert), hoechstens FIGUR_BYTES_MAX, quadratisch (bis 2 %
    Abweichung), Kante hoechstens FIGUR_KANTE_MAX -> neu geschriebenes PNG FIGUR_KANTE x FIGUR_KANTE ohne
    Aufnahmedaten. Sonst 422 mit Satz."""
    return _figur_bild(roh)[0]


def _figur_kennung(kennung) -> str:
    if not isinstance(kennung, str) or not FIGUR_MUSTER.fullmatch(kennung):
        raise HTTPException(422, FIGUR_KENNUNG)
    return kennung


def _figur_kandidaten(name: str) -> list[str]:
    """Kennung aus dem Namen (klein, Umlaute ausgeschrieben, sonst nur a-z, 0-9 und _), danach _2, _3, ..."""
    basis = re.sub(r"[^a-z0-9]+", "_", name.lower().translate(_UMLAUTE)).strip("_")[:30].strip("_") or "figur"
    return [basis] + [f"{basis[:30 - len(str(i)) - 1].rstrip('_')}_{i}" for i in range(2, FIGUR_VERSUCHE + 1)]


def _figuren_wurzel() -> str:
    wurzel = medienablage.wurzel()
    if wurzel is None:
        raise HTTPException(503, FIGUR_ABLAGE)
    return os.path.join(wurzel, FIGUREN_ORDNER)


def _ordner_belegen(figuren: str, kandidaten: list[str]) -> tuple[str, str]:
    """Erste Kennung, die weder in der Datenbank steht noch als Ordner da ist; ihr Ordner wird angelegt (os.mkdir
    scheitert an einem vorhandenen: so schreibt nie jemand in einen fremden)."""
    belegt = {z.get("kennung") for z in _lesen(lambda:
              f"SELECT kennung FROM marketing.video_figuren WHERE kennung = ANY({_text_array(kandidaten)})")
              if isinstance(z, dict)}
    try:
        os.makedirs(figuren, mode=0o755, exist_ok=True)
        for kennung in kandidaten:
            if kennung in belegt:
                continue
            ordner = os.path.join(figuren, _figur_kennung(kennung))   # nur nach dem Muster in einen Pfad
            try:
                os.mkdir(ordner, 0o755)
            except FileExistsError:
                continue
            return kennung, ordner
    except OSError as f:
        log.warning("Figuren: Ablage nicht beschreibbar (%s)", type(f).__name__)
        raise HTTPException(503, FIGUR_ABLAGE)
    raise HTTPException(422, FIGUR_VERGEBEN)


def _datei_schreiben(pfad: str, roh: bytes) -> None:
    with open(pfad, "wb") as f:
        f.write(roh)


def figur_anlegen(mandant: str, name: str, bilder: list[bytes], von: str) -> dict:
    """Eigene Figur der Marke (video_figur_anlegen, Quelle ablage, nicht freigegeben). bilder: 1 oder 3 in der
    Reihenfolge zu, halb, offen; bei einem Bild sind alle drei Dateien gleich. fassung = SHA-256 ueber die drei
    Dateien in dieser Reihenfolge. Erst die Dateien (atomar), dann die Datenbank; scheitert sie, sind die Dateien
    wieder weg. -> {kennung, name, fassung, bilder}"""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= NAME_MAX:
        raise HTTPException(422, FIGUR_NAME)
    name = name.strip()
    if not isinstance(bilder, list) or len(bilder) not in (1, 3):
        raise HTTPException(422, FIGUR_ANZAHL)
    geprueft = [_figur_bild(roh) for roh in bilder]
    if len({groesse for _, groesse in geprueft}) != 1:
        raise HTTPException(422, FIGUR_UNGLEICH)
    dateien = [png for png, _ in geprueft] * (3 if len(geprueft) == 1 else 1)
    fassung = hashlib.sha256(b"".join(dateien)).hexdigest()
    kennung, ordner = _ordner_belegen(_figuren_wurzel(), _figur_kandidaten(name))
    _ablegen_und_eintragen(ordner, [(f"{teil}.png", png) for teil, png in zip(FIGUR_BILDER, dateien)], kennung,
                           lambda: f"SELECT marketing.video_figur_anlegen({lit(kennung)}, {lit(name)}, {lit(m)}, "
                                   f"{len(bilder)}::smallint, {lit(fassung)}, NULL, {lit(v)}) AS k", "Bilder")
    return {"kennung": kennung, "name": name, "fassung": fassung, "bilder": len(bilder)}


def _ablegen_und_eintragen(ordner: str, dateien: list[tuple[str, bytes]], kennung: str, bauen, was: str) -> None:
    """Die Dateien atomar in den eben belegten Ordner, dann die Zeile ueber die Funktion der Datenbank (bauen: SQL mit
    "... AS k", Antwort muss die Kennung sein). Scheitert etwas, ist der Ordner wieder weg. was: festes Wort fuer die
    Logzeile ("Bilder", "Clip"), nie ein Inhalt der Marke."""
    db_gerufen = False
    try:
        try:
            for datei, roh in dateien:
                medienablage._atomar(os.path.join(ordner, datei), lambda pfad, roh=roh: _datei_schreiben(pfad, roh))
        except OSError as f:
            log.warning("Figuren: %s nicht abgelegt (%s)", was, type(f).__name__)
            raise HTTPException(503, FIGUR_ABLAGE)
        db_gerufen = True
        zeile = _schreiben_117(bauen)
        if zeile.get("k") != kennung:
            raise HTTPException(503, _NICHT_ERREICHBAR)
    except BaseException as f:
        # Eine 503 der Datenbank ist mehrdeutig: das Anlegen kann trotzdem committet sein. Die Dateien gehen dennoch
        # (kein Nachlesen); dann bleibt eine Figur ohne Dateien stehen, bis der Betreiber sie loescht.
        if db_gerufen and isinstance(f, HTTPException) and f.status_code == 503:
            log.warning("Figuren: Anlegen mit unklarem Ausgang, %s entfernt; eine Figur ohne %s kann stehen bleiben",
                        was, was)
        shutil.rmtree(ordner, ignore_errors=True)    # der Ordner ist eben hier angelegt worden, also der eigene
        raise


def person_anlegen(mandant: str, name: str, clip: bytes, person: str, einwilligung_art: str, bestaetigt: bool,
                   ausschnitt: str, von: str) -> dict:
    """Eigene Person der Marke als Figur (video_figur_person_anlegen, Quelle ablage, nie freigegeben). clip: MP4 oder
    MOV, hoechstens PERSON_BYTES_MAX; person: Name der Person (1 bis 80 Zeichen); einwilligung_art eigene oder
    schriftlich und bestaetigt genau True; ausschnitt anfang, mitte oder ende. Geprueft in der Reihenfolge leer, zu
    gross, kein Video, Name der Figur, Name der Person, Einwilligung, Ausschnitt; jede Ablehnung 422 mit Satz, ohne
    Datei und ohne Abfrage. Dann wie figur_anlegen: Ordner belegen, Clip atomar ablegen, Datenbank; scheitert sie,
    ist der Ordner wieder weg. fassung = SHA-256 des Clips. -> {kennung, name, fassung, art}"""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    if not isinstance(clip, bytes) or not clip:
        raise HTTPException(422, PERSON_LEER)
    if len(clip) > PERSON_BYTES_MAX:
        raise HTTPException(422, PERSON_ZU_GROSS)
    if clip[4:8] != PERSON_KENNZEICHEN:
        raise HTTPException(422, PERSON_KEIN_VIDEO)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= NAME_MAX:
        raise HTTPException(422, FIGUR_NAME)
    name = name.strip()
    if not isinstance(person, str) or not 1 <= len(person.strip()) <= PERSON_NAME_MAX:
        raise HTTPException(422, PERSON_NAME)
    person = person.strip()
    if bestaetigt is not True or einwilligung_art not in PERSON_ARTEN:
        raise HTTPException(422, PERSON_EINWILLIGUNG)
    if ausschnitt not in AUSSCHNITTE:
        raise HTTPException(422, PERSON_AUSSCHNITT)
    fassung = hashlib.sha256(clip).hexdigest()
    kennung, ordner = _ordner_belegen(_figuren_wurzel(), _figur_kandidaten(name))
    _ablegen_und_eintragen(ordner, [(PERSON_DATEI, clip)], kennung,
                           lambda: f"SELECT marketing.video_figur_person_anlegen({lit(kennung)}, {lit(name)}, "
                                   f"{lit(m)}, {lit(fassung)}, {lit(person)}, {lit(einwilligung_art)}, "
                                   f"{lit(ausschnitt)}, {lit(v)}) AS k", "Clip")
    return {"kennung": kennung, "name": name, "fassung": fassung, "art": "person"}


def figur_freigabe(mandant: str, kennung: str, freigegeben: bool, von: str) -> int:
    """Eigene Figur fuer andere Marken waehlbar machen oder zuruecknehmen (nur der Besitzer). -> Zahl der anderen
    Marken, die sie gerade gewaehlt haben."""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    k = _figur_kennung(kennung)
    if not isinstance(freigegeben, bool):
        raise HTTPException(422, FIGUR_ANGABEN)
    return _anzahl(_schreiben_117(lambda:
        f"SELECT marketing.video_figur_freigabe_setzen({lit(k)}, {lit(m)}, {lit(freigegeben)}, {lit(v)}) AS n"), "n")


def figur_loeschen(mandant: str, kennung: str, von: str) -> int:
    """Eigene Figur loeschen (nur der Besitzer, nur Quelle ablage). Der Ordner geht erst, wenn die Datenbank geloescht
    hat. -> Zahl der anderen Marken, die sie gewaehlt hatten. Ob der Ordner hier lag und weg ist, sagt
    figur_loeschen_mit_ordner."""
    return figur_loeschen_mit_ordner(mandant, kennung, von)[0]


ORDNER_ENTFERNT = "entfernt"        # der Ordner der Figur lag in der Ablage dieses Zugangs und ist weg
ORDNER_NICHT_HIER = "nicht_hier"    # keine Ablage eingestellt oder kein Ordner hier (hochgeladen am anderen Zugang)
ORDNER_BLIEB = "blieb"              # der Ordner liegt hier und liess sich nicht entfernen (auch: eine Verknuepfung)


def figur_loeschen_mit_ordner(mandant: str, kennung: str, von: str) -> tuple[int, str]:
    """Wie figur_loeschen -> (Zahl der anderen Marken, Zustand des Ordners): ORDNER_ENTFERNT, wenn der Ordner der Figur
    in der Ablage DIESES Zugangs lag und jetzt weg ist; ORDNER_NICHT_HIER ohne Ablage oder ohne Ordner hier (die beiden
    Zugaenge teilen die Datenbank, nicht die Ablage; hochgeladen wurde dann am anderen); ORDNER_BLIEB, wenn er hier
    liegt und das Entfernen scheiterte oder an seiner Stelle eine Verknuepfung steht (nie betreten, nie entfernt), mit
    einem Fehler im Log (Klasse der Ausnahme, ohne Kennung, Marke und Pfad). Die Datenbank hat in jedem Fall geloescht
    (sonst HTTPException wie figur_loeschen)."""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    k = _figur_kennung(kennung)
    n = _anzahl(_schreiben_117(lambda:
        f"SELECT marketing.video_figur_loeschen({lit(k)}, {lit(m)}, {lit(v)}) AS n"), "n")
    wurzel = medienablage.wurzel()
    ordner = os.path.join(wurzel, FIGUREN_ORDNER, k) if wurzel is not None else None
    if ordner is None or not os.path.lexists(ordner):
        return n, ORDNER_NICHT_HIER
    try:
        if _verknuepfung(ordner):
            log.error("Figuren: an der Stelle des Ordners einer geloeschten Figur steht eine Verknuepfung, sie bleibt")
            return n, ORDNER_BLIEB
        if not os.path.isdir(ordner):
            return n, ORDNER_NICHT_HIER
        shutil.rmtree(ordner)
    except OSError as e:
        log.error("Figuren: Ordner einer geloeschten Figur liess sich nicht entfernen (%s)", type(e).__name__)
        return n, ORDNER_BLIEB
    if os.path.lexists(ordner):
        log.error("Figuren: Ordner einer geloeschten Figur blieb liegen")
        return n, ORDNER_BLIEB
    return n, ORDNER_ENTFERNT


# ─── Figur-Ordner einer geloeschten Marke (marke.marke_loeschen) ─────────
# Beide werfen nie: das Loeschen der Marke gelingt oder scheitert in der Datenbank, die Ordner sind best effort.
# Logzeilen ohne Kennung und ohne Marke.


def figuren_der_marke(mandant: str) -> list[str]:
    """Kennungen der Ablage-Figuren der Marke, VOR dem Loeschen gelesen (danach stehen sie nicht mehr in der
    Datenbank). Ohne Ablage oder ohne Ordner _figuren gibt es nichts zu entfernen: [] ohne Abfrage. Jeder Fehler []
    mit einer Logzeile."""
    try:
        m = _marke_kennung(mandant)
        wurzel = medienablage.wurzel()
        if wurzel is None or not os.path.isdir(os.path.join(wurzel, FIGUREN_ORDNER)):
            return []
        zeilen = _lesen(lambda: f"SELECT kennung FROM marketing.video_figuren "
                                f"WHERE besitzer = {lit(m)} AND quelle = 'ablage' ORDER BY kennung")
        return [z["kennung"] for z in zeilen
                if isinstance(z, dict) and isinstance(z.get("kennung"), str) and FIGUR_MUSTER.fullmatch(z["kennung"])]
    except Exception as e:
        log.warning("Figuren einer Marke nicht lesbar (%s %s)", type(e).__name__, getattr(e, "status_code", ""))
        return []


def _verknuepfung(pfad: str) -> bool:
    """Symlink oder (Windows) Junction bzw. anderer Reparse-Punkt: nie hineinloeschen."""
    if os.path.islink(pfad):
        return True
    attribute = getattr(os.lstat(pfad), "st_file_attributes", 0)
    return bool(attribute & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def figuren_ordner_entfernen(kennungen: list[str]) -> int:
    """Entfernt <Ablage>/_figuren/<kennung> fuer jede genannte Kennung. Vorher: Kennung nach dem Muster, aufgeloester
    Pfad direkt unter dem aufgeloesten _figuren, keine Verknuepfung; sonst uebersprungen mit Logzeile. Fehler je
    Ordner, der Rest laeuft weiter. -> Zahl der entfernten Ordner."""
    n = 0
    try:
        wurzel = medienablage.wurzel()
        if wurzel is None or not kennungen:
            return 0
        figuren = os.path.realpath(os.path.join(wurzel, FIGUREN_ORDNER))
        for k in kennungen:
            try:
                if not isinstance(k, str) or not FIGUR_MUSTER.fullmatch(k):
                    log.warning("Figuren: Kennung fuer einen Ordner ungueltig, uebersprungen")
                    continue
                ordner = os.path.join(figuren, k)
                if not os.path.lexists(ordner):
                    continue
                if _verknuepfung(ordner) or os.path.dirname(os.path.realpath(ordner)) != figuren:
                    log.warning("Figuren: Ordner ist eine Verknuepfung oder liegt woanders, uebersprungen")
                    continue
                shutil.rmtree(ordner)
                n += 1
            except Exception as e:
                log.warning("Figuren: Ordner einer geloeschten Marke blieb liegen (%s)", type(e).__name__)
    except Exception as e:
        log.warning("Figuren: Ordner einer geloeschten Marke nicht entfernt (%s)", type(e).__name__)
    return n


def vorschlag_stand(mandant: str, vid: str, stand: str, von: str) -> bool:
    """Offenen Vorschlag der Marke verwerfen oder erledigen (video_figur_vorschlag_stand). -> False, wenn es keinen
    offenen Vorschlag dieser Marke mit der Kennung gibt; ein unbekannter Stand ist ein Satz der Datenbank (422)."""
    m = _marke_kennung(mandant)
    v = _von({"von": von})
    try:
        vid = str(uuid.UUID(vid))
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(422, VORSCHLAG_UNBEKANNT)
    if not isinstance(stand, str):
        raise HTTPException(422, "stand muss Text sein")
    ok = _schreiben_117(lambda:
        f"SELECT marketing.video_figur_vorschlag_stand({lit(vid)}::uuid, {lit(m)}, {lit(stand)}, {lit(v)}) AS ok"
    ).get("ok")
    if not isinstance(ok, bool):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return ok


@arbeiter_router.get("/figuren/{kennung}/{bild}")
def figur_bild(kennung: str, bild: str, x_bild_key: str | None = Header(None)):
    """Ein Bild (zu, halb, offen) einer hochgeladenen Bildfigur oder der Clip ("clip") einer hochgeladenen Person fuer
    den Zwischenspeicher am PC. Ein Bild einer Person und der Clip einer Bildfigur gibt es nicht. Figuren des Hauses
    liegen im Repository und kommen nie hierueber. Alles andere 404."""
    _bild_schluessel(x_bild_key)
    clip = bild == "clip"
    if not isinstance(kennung, str) or not FIGUR_MUSTER.fullmatch(kennung) or not (clip or bild in FIGUR_BILDER):
        raise HTTPException(404, "Unbekannte Figur")
    zeile = _lesen_einer(lambda: f"SELECT quelle, art FROM marketing.video_figuren WHERE kennung = {lit(kennung)}")
    wurzel = medienablage.wurzel()
    pfad = None
    if zeile and zeile.get("quelle") == "ablage" and (zeile.get("art") == "person") == clip and wurzel is not None:
        pfad = medienablage._datei(os.path.join(wurzel, FIGUREN_ORDNER, kennung),
                                   PERSON_DATEI if clip else f"{bild}.png")
    if pfad is None:
        raise HTTPException(404, "Unbekannte Figur")
    return FileResponse(pfad, media_type="video/mp4" if clip else "image/png")


@arbeiter_router.get("/personen")
def personen(x_bild_key: str | None = Header(None)):
    """Die Personen-Figuren aller Marken (video_figuren_personen) fuer den Zwischenspeicher am PC: welche Clips er
    halten darf. -> {personen: [{kennung, fassung}]}. Nicht lesbar oder eine Antwort, die nicht ganz dieser Form
    entspricht: 503, nie eine leere oder gekuerzte Liste (der Arbeiter raeumte sonst Clips weg, die noch gelten)."""
    _bild_schluessel(x_bild_key)
    liste = (_lesen_einer(lambda: "SELECT marketing.video_figuren_personen() AS personen") or {}).get("personen")
    if not isinstance(liste, list) or not all(
            isinstance(p, dict) and isinstance(p.get("kennung"), str) and FIGUR_MUSTER.fullmatch(p["kennung"])
            and isinstance(p.get("fassung"), str) and FASSUNG_MUSTER.fullmatch(p["fassung"]) for p in liste):
        log.warning("Figuren: Liste der Personen nicht lesbar")
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"personen": [{"kennung": p["kennung"], "fassung": p["fassung"]} for p in liste]}


# ─── Hoerprobe ───────────────────────────────────────────────────────────
# Der einzige Abruf nach aussen. Die Adresse kommt nur aus video_gemeldet, nie aus der Anfrage; geprueft wird an der
# fertig zerlegten Adresse. Jede Abweichung ist 404 (die Seite zeigt dann keinen Ton).


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


def _ohne_umleitung(req, timeout):
    return urllib.request.build_opener(_KeineUmleitung).open(req, timeout=timeout)


def stimmprobe_hosts() -> frozenset[str]:
    """Erlaubte Rechner aus MARKETING_STIMMPROBE_HOSTS (Komma-Liste); leer oder nicht gesetzt: die Vorgabe."""
    hosts = frozenset(h.strip().lower() for h in os.environ.get(STIMMPROBE_ENV, "").split(",") if h.strip())
    return hosts or STIMMPROBE_VORGABE


def _probe_adresse_ok(adresse) -> bool:
    if not isinstance(adresse, str) or any(z.isspace() or ord(z) < 32 or z == "\\" for z in adresse):
        return False
    try:
        teile = urllib.parse.urlsplit(adresse)
        port = teile.port
    except ValueError:
        return False
    return (teile.scheme == "https" and port is None and teile.username is None and teile.password is None
            and bool(teile.hostname) and teile.netloc.lower() == teile.hostname
            and teile.hostname in stimmprobe_hosts())


def stimmprobe_holen(kennung: str, oeffnen=None) -> tuple[bytes, str]:
    """Hoerprobe einer gemeldeten Stimme des Kontos -> (Ton, Inhaltstyp). Nur https, nur erlaubte Rechner, ohne
    Zugangsdaten und Port, keiner Umleitung folgen, 10 s, Inhaltstyp audio/..., hoechstens STIMMPROBE_MAX. Jede
    Abweichung 404; eine ausgefallene Datenbank 503."""
    if not isinstance(kennung, str) or not STIMME_MUSTER.fullmatch(kennung):
        raise HTTPException(404, "Keine Hörprobe")
    zeile = _lesen_einer(lambda: "SELECT angaben->>'probe' AS probe FROM marketing.video_gemeldet "
                                 f"WHERE art = 'stimme' AND kennung = {lit(kennung)}")
    adresse = (zeile or {}).get("probe")
    if not _probe_adresse_ok(adresse):
        raise HTTPException(404, "Keine Hörprobe")
    anfrage = urllib.request.Request(adresse, method="GET", headers={"Accept": "audio/*"})
    try:
        with (oeffnen or _ohne_umleitung)(anfrage, timeout=STIMMPROBE_ZEIT_S) as antwort:
            typ = str((antwort.headers or {}).get("Content-Type") or "").split(";")[0].strip().lower()
            if getattr(antwort, "status", None) != 200 or not _TON_TYP.fullmatch(typ):
                raise HTTPException(404, "Keine Hörprobe")
            roh = antwort.read(STIMMPROBE_MAX + 1)
    except HTTPException:
        raise
    except (OSError, ValueError, http.client.HTTPException) as f:   # HTTPError (auch 3xx), URLError, Zeitlimit
        log.info("Hoerprobe nicht geholt (%s)", type(f).__name__)
        raise HTTPException(404, "Keine Hörprobe")
    if not isinstance(roh, bytes) or not roh or len(roh) > STIMMPROBE_MAX:
        raise HTTPException(404, "Keine Hörprobe")
    return roh, typ


# ─── Einhaengen ──────────────────────────────────────────────────────────
# Hier am Ende, nach allen Routen dieses Moduls: include_router kopiert die Routen, die es in dem Augenblick gibt.
# marke.py importiert dieses Modul an seinem eigenen Ende; so gelingt es in beiden Reihenfolgen (wird dieses Modul
# zuerst importiert, laeuft marke.py ganz durch, bevor diese Zeilen kommen).
_marke_pult_router.include_router(pult_router)
_marke_arbeiter_router.include_router(arbeiter_router)

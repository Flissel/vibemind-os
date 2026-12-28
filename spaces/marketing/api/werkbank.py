"""Video-Werkbank (Stufe 1): Arbeiter-Routen fuer den PC-Worker (X-Bild-Key, /api/werkbank/arbeiter/ ohne
X-API-Key), Pult-Routen fuer die Szenenseite der Sales-UI (X-Pult-Key) und der Upload grosser Dateien in
Teilen. Die Regeln (Zustandsmaschine, Lease, Fassungen) stehen in den SQL-Funktionen marketing.video_* (099)
und auftrag.* (096/098); die API prueft Form, Verknuepfung und Dateien. Es werden ausschliesslich SQL-FUNKTIONEN
gerufen (`SELECT f(...) AS x`): `_schreiben` verpackt jede Anweisung als Unterabfrage, ein INSERT/UPDATE/WITH
dort faellt in Produktion durch, waehrend Fake-DB-Tests gruen bleiben. Der Mandant kommt immer aus der
Auftragszeile, nie aus dem Body; jede Route mit Auftrag prueft zuerst an='marketing' und art='video'.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from spaces.marketing.api import medien_mandant, medienablage, video_setup
from spaces.marketing.api.bilder import _bild_schluessel, _jpeg_pruefen, _ordner
from spaces.marketing.api.pult import (_NICHT_ERREICHBAR, _UNGUELTIGE_EINGABE, _lesen, _lesen_einer, _schluessel,
                                       _schreiben, _uuid_oder_404, lit)
from spaces.marketing.api.video import _ablegen, _ist_mp4, _markenstimme_aufgeloest
from spaces.marketing.claw import ton_dienst                # Aussprache: Grenzen und Pruefung, eine Quelle (Brief 6)
from spaces.marketing.claw.video_slides import HOCH_VORLAGEN, VORLAGEN   # Slide-Vorlagen (Spec 5.4), eine Quelle
from spaces.marketing.claw.werkbank_grenzen import BELEG_AUSSAGE_MAX, BELEG_QUELLE_MAX, BELEGE_MAX  # eine Quelle (N4)
from spaces.marketing.claw.werkbank_grenzen import (KURZ_ABSCHNITTE_MAX, KURZ_ABSCHNITTE_MIN, KURZ_SCHRITTE_MAX,
                                                    KURZ_SCHRITTE_MIN, KURZ_SZENEN_MAX, KURZ_SZENEN_MIN, REEL_SATZ,
                                                    SATZ_BILD_KOMMT, bild_kommt)

log = logging.getLogger(__name__)
arbeiter_router = APIRouter(prefix="/api/werkbank/arbeiter")
pult_router = APIRouter(prefix="/api/pult/werkbank")

AN, ART = "marketing", "video"
LEASE_AUFTRAG = "10 minutes"
LEASE_SZENE = "20 minutes"
RENDERFRIST_MIN = 1440                      # Entscheidung 21: der Werkbank-Auftrag bekommt einen Tag Renderfrist
SZENEN_MIN, SZENEN_MAX = 8, 15
BILDARTEN = ("slide", "avatar_gross", "avatar_slide", "clip")
UEBERGAENGE = ("schnitt", "blende", "higgsfield")
SCHRITTE_MIN, SCHRITTE_MAX = 2, 5
SPRECHTEXT_MAX, GRUND_MAX, SATZ_MAX, WUNSCH_MAX = 4000, 300, 300, 2000
TITEL_MAX, BESCHREIBUNG_MAX, MESSNOTIZ_MAX = 100, 5000, 1500
BELEG_NR_MAX = 999                           # Nummer einer Aussage aus der Aussagenliste der Regie
JSON_MAX = 200_000                           # Gliederung/Bild als Text, gegen Missbrauch
TEIL_MAX = 8 * 1024 * 1024                   # ein Teil des Uploads
MAX_BYTES_VORGABE = 2 * 1024 ** 3
RESERVE = 1024 ** 3                          # so viel Platz muss nach dem Upload noch frei sein
NAME_MUSTER = re.compile(r"wb-([0-9a-f]{8})-(s([0-9]{2,3})|video)-f([0-9]{1,3})\.mp4")
KENNUNG_MUSTER = re.compile(r"wb-[a-z2-7]{10}")
SHA_MUSTER = re.compile(r"[0-9a-f]{64}")
HINWEIS_KEY_MUSTER = re.compile(r"[a-z0-9_]{1,60}")
# Higgsfield-Uebergaenge (Migration 102). Der Clip heisst wb-<aid8>-h<NN>-f<versuch>.mp4 (NN = Nummer der Szene, IN
# die der Uebergang fuehrt); die Standbilder gehoeren zum Szenen-Clip: wb-<aid8>-s<NN>-f<variante>-a.jpg (erstes
# Bild) und -z.jpg (letztes Bild).
HF_NAME_MUSTER = re.compile(r"wb-([0-9a-f]{8})-(h([0-9]{2,3}))-f([0-9]{1,3})\.mp4")
HF_BILD_MUSTER = re.compile(r"wb-([0-9a-f]{8})-s([0-9]{2,3})-f([0-9]{1,3})-([az])\.jpg")
HF_NUMMER_MUSTER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{5,79}")
HF_MODELLE = ("kling3_0",)
HF_DAUER = (3, 5)
HF_PROMPT_MAX = 1000
HF_PREIS_MAX = 100                           # Credits je Clip; mehr ist ein Fehler, kein Auftrag
HF_BILD_MAX = 2 * 1024 * 1024
LEASE_HF = "15 minutes"
HF_GRUENDE = {"weg": "Diese Freigabe geht nur auf der Sales-Seite.",
              "stand": "Der Clip ist nicht mehr in diesem Stand.",
              "ueberholt": "Eine der beiden Szenen hat sich geändert. Der Übergang wird neu vorgeschlagen.",
              "preis": "Der Preis hat sich geändert. Bitte die Seite neu laden und noch einmal prüfen.",
              "prompt": "Der Auftragstext ist leer, zu lang oder enthält Steuerzeichen.",
              "auftrag": "Das Video ist nicht mehr in Arbeit."}
# Nach dem ersten gesendeten Entwurf ist das Video zu (Migration 112, marketing._video_gesendet)
GESENDET_SATZ = "Schon gesendet. Dieses Video lässt sich nicht mehr ändern; eine neue Fassung wäre ein neuer Auftrag."


# ─── Gemeinsames ─────────────────────────────────────────────────────────


def _json(wert) -> str:
    return f"{lit(json.dumps(wert, ensure_ascii=False))}::jsonb"


def _text(wert, feld: str, maximal: int, pflicht: bool = True) -> str | None:
    """Text auf Laenge pruefen (Pflicht: 1..maximal nach dem Trimmen); None nur wenn nicht Pflicht."""
    if wert is None and not pflicht:
        return None
    if not isinstance(wert, str) or len(wert) > maximal or (pflicht and not wert.strip()):
        raise HTTPException(422, f"{feld}: 1 bis {maximal} Zeichen" if pflicht else f"{feld}: höchstens {maximal} Zeichen")
    return wert.strip()


def _zahl(wert, feld: str, minimum: float = 0, maximum: float = 10 ** 9) -> float:
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not minimum <= wert <= maximum:
        raise HTTPException(422, f"{feld} muss eine Zahl sein")
    return wert


def _ganz(wert, feld: str, minimum: int = 0, maximum: int = 10 ** 12) -> int:
    if isinstance(wert, bool) or not isinstance(wert, int) or not minimum <= wert <= maximum:
        raise HTTPException(422, f"{feld} muss eine ganze Zahl sein")
    return wert


def _werk(aid: str) -> dict:
    """Auftragszeile eines Marketing-Videoauftrags ({mandant, stand, werkbank, kein_kanal, kein_kanal_fassung, form});
    sonst 404 (vor jedem Schreiben). kein_kanal: Vermerk aus Sales, wenn kein Kanal das Video genommen hat (112).
    form: 'lang' oder 'kurz' (Reel, 119), per to_jsonb gelesen: ohne 119 NULL statt eines Fehlers, ohne Werk ebenso."""
    zeile = _lesen_einer(lambda:
        f"SELECT mandant, stand, ergebnis->'werkbank' AS werkbank, ergebnis->'kein_kanal' AS kein_kanal, "
        f"ergebnis->'kein_kanal_fassung' AS kein_kanal_fassung, "
        f"(SELECT to_jsonb(w)->>'form' FROM marketing.video_werke w WHERE w.auftrag = auftraege.id) AS form "
        f"FROM auftrag.auftraege "
        f"WHERE id = {lit(aid)}::uuid AND an = {lit(AN)} AND art = {lit(ART)}")
    if not zeile:
        raise HTTPException(404, "Unbekannter Auftrag")
    return zeile


def _szene_werk(sid: str) -> dict:
    """{auftrag, nr, mandant} der Szene, wenn ihr Auftrag ein Marketing-Videoauftrag ist; sonst 404."""
    zeile = _lesen_einer(lambda:
        f"SELECT s.auftrag, s.nr, a.mandant FROM marketing.video_szenen s "
        f"JOIN auftrag.auftraege a ON a.id = s.auftrag "
        f"WHERE s.id = {lit(sid)}::uuid AND a.an = {lit(AN)} AND a.art = {lit(ART)}")
    if not zeile:
        raise HTTPException(404, "Unbekannte Szene")
    return zeile


def _bool(zeile: dict | None, feld: str = "ok") -> bool:
    return bool(zeile and zeile.get(feld) is True)


def _liste(wert, feld: str, maximal: int = 200, element=None) -> list:
    """Optionale Liste (None -> []) mit hoechstens `maximal` Eintraegen; `element` prueft jeden Eintrag."""
    if wert is None:
        return []
    if not isinstance(wert, list) or len(wert) > maximal:
        raise HTTPException(422, f"{feld} muss eine Liste mit höchstens {maximal} Einträgen sein")
    if element and not all(element(x) for x in wert):
        raise HTTPException(422, f"{feld}: ungültiger Eintrag")
    _zu_gross(wert)
    return wert


def _quellen(wert) -> list:
    return _liste(wert, "quellen", 200, lambda x: isinstance(x, (str, dict)) and len(json.dumps(x)) <= 2000)


def _ist_beleg(x) -> bool:
    return (isinstance(x, dict) and set(x) - {"nr"} == {"aussage", "quelle"}
            and ("nr" not in x or (type(x["nr"]) is int and 1 <= x["nr"] <= BELEG_NR_MAX))
            and isinstance(x["aussage"], str) and 0 < len(x["aussage"]) <= BELEG_AUSSAGE_MAX
            and isinstance(x["quelle"], str) and 0 < len(x["quelle"]) <= BELEG_QUELLE_MAX)


def _belege(wert) -> list:
    """Gepruefte Belege einer Szene: [{aussage, quelle}], hoechstens BELEGE_MAX Eintraege. Aus einer Aussagenliste der
    Regie traegt ein Beleg dazu `nr`, die Nummer seiner Aussage."""
    return _liste(wert, "belege", BELEGE_MAX, _ist_beleg)


def _zeitmarken(wert) -> list:
    return _liste(wert, "zeitmarken", 100, lambda x: isinstance(x, dict) and len(json.dumps(x)) <= 500)


def _warnungen(wert) -> list:
    return _liste(wert, "warnungen", 50, lambda x: isinstance(x, str) and len(x) <= 500)


def _zu_gross(wert) -> None:
    if len(json.dumps(wert, ensure_ascii=False)) > JSON_MAX:
        raise HTTPException(422, "Eingabe ist zu gross")


def _szenen_zaehlen(gliederung: dict) -> int:
    """Zaehlt ALLE Eintraege in stufen[].szenen[]; jeder muss ein nichtleerer Text oder ein Objekt mit
    nichtleerem `kurz` sein (SQL macht aus jedem Eintrag eine Szene, auch aus Muell)."""
    n = 0
    for stufe in gliederung["stufen"]:
        szenen = stufe.get("szenen") if isinstance(stufe, dict) else None
        if not isinstance(szenen, list):
            raise HTTPException(422, "Jede Stufe braucht eine Liste szenen")
        for sz in szenen:
            kurz = sz.get("kurz") if isinstance(sz, dict) else sz
            if not isinstance(kurz, str) or not kurz.strip():
                raise HTTPException(422, "Jede Szene braucht einen Kurztitel")
            n += 1
    return n


def _gliederung_pruefen(g) -> dict:
    if not isinstance(g, dict) or not isinstance(g.get("stufen"), list) or not g["stufen"]:
        raise HTTPException(422, "gliederung.stufen darf nicht leer sein")
    _zu_gross(g)
    n = _szenen_zaehlen(g)
    if not SZENEN_MIN <= n <= SZENEN_MAX:
        raise HTTPException(422, f"Die Gliederung braucht {SZENEN_MIN} bis {SZENEN_MAX} Szenen")
    return g


def _bild_pruefen(bild) -> dict:
    """Jede Bildart braucht bild.schritte: Liste aus 2..5 Objekten, jedes mit bekannter vorlage (R11)."""
    if not isinstance(bild, dict):
        raise HTTPException(422, "bild muss ein Objekt sein")
    _zu_gross(bild)
    schritte = bild.get("schritte")
    if not isinstance(schritte, list) or not SCHRITTE_MIN <= len(schritte) <= SCHRITTE_MAX:
        raise HTTPException(422, f"bild.schritte: {SCHRITTE_MIN} bis {SCHRITTE_MAX} Schritte")
    for x in schritte:
        if not isinstance(x, dict) or x.get("vorlage") not in VORLAGEN:
            raise HTTPException(422, "Jeder Schritt braucht eine bekannte Vorlage")
    return bild


def _kurzform_pruefen(payload: dict) -> tuple[dict, list[dict]]:
    """Kurzform (Reel aus dem Konzept, Stufe B): {gliederung, szenen} vor dem Schreiben pruefen. Eigene Grenzen aus
    werkbank_grenzen (2..6 Szenen, je 2..16 Schritte nur mit Vorlagen des Hochformats, Vorgabe mit 2..4 Abschnitten);
    _gliederung_pruefen und _bild_pruefen der langen Form bleiben unberuehrt. Jeder Fehler ist 422 mit einem Satz,
    Szenen und Schritte ab 1 gezaehlt. Rueckgabe (gliederung, szenen) unveraendert."""
    if len(json.dumps(payload)) > JSON_MAX:
        raise HTTPException(422, "Die Kurzform ist zu groß")
    g = payload.get("gliederung")
    if not isinstance(g, dict):
        raise HTTPException(422, "Eine Kurzform braucht eine Gliederung")
    szenen = payload.get("szenen")
    if not isinstance(szenen, list) or not KURZ_SZENEN_MIN <= len(szenen) <= KURZ_SZENEN_MAX:
        raise HTTPException(422, f"Eine Kurzform braucht {KURZ_SZENEN_MIN} bis {KURZ_SZENEN_MAX} Szenen")
    for i, sz in enumerate(szenen, 1):
        text = sz.get("sprechtext") if isinstance(sz, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(422, f"Szene {i}: Sprechtext fehlt")
        _kurzform_bild_pruefen(sz.get("bild"), i)
        vorgabe = sz.get("vorgabe")
        if not isinstance(vorgabe, list) or not KURZ_ABSCHNITTE_MIN <= len(vorgabe) <= KURZ_ABSCHNITTE_MAX:
            raise HTTPException(422, f"Szene {i}: Die Vorgabe nennt {KURZ_ABSCHNITTE_MIN} bis {KURZ_ABSCHNITTE_MAX} "
                                     f"Abschnitte")
    return g, szenen


def _kurzform_bild_pruefen(bild: object, i: int) -> None:
    """Bild einer Szene der Kurzform (i = Nummer der Szene, ab 1): {schritte} mit 2..16 Schritten, jeder mit einer
    Vorlage des Hochformats; sonst 422 mit einem Satz. Gemeinsam fuer _kurzform_pruefen und den Weg motiv-bild."""
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    if not isinstance(schritte, list) or not KURZ_SCHRITTE_MIN <= len(schritte) <= KURZ_SCHRITTE_MAX:
        raise HTTPException(422, f"Szene {i}: Ein Bild der Kurzform braucht {KURZ_SCHRITTE_MIN} bis "
                                 f"{KURZ_SCHRITTE_MAX} Schritte")
    for j, x in enumerate(schritte, 1):
        if not isinstance(x, dict) or x.get("vorlage") not in HOCH_VORLAGEN:
            raise HTTPException(422, f"Szene {i}: Schritt {j} hat keine Vorlage des Hochformats")


def _auswahl(wert, erlaubt: tuple, feld: str) -> str:
    if wert not in erlaubt:
        raise HTTPException(422, f"{feld} muss eines von {', '.join(erlaubt)} sein")
    return wert


def _name_pruefen(aid: str, name: str, fremd: int = 422) -> re.Match:
    """Name nach dem Muster und zu aid passend (erste 8 Hex-Zeichen); sonst 422 (Fremdname: `fremd`)."""
    m = NAME_MUSTER.fullmatch(name) or HF_NAME_MUSTER.fullmatch(name)   # gleiche Gruppen: aid8, sNN|video|hNN, NN, f
    if not m:
        raise HTTPException(422, "Ungültiger Dateiname")
    if m.group(1) != aid.replace("-", "")[:8]:
        raise HTTPException(fremd, "Der Dateiname gehört zu einem anderen Auftrag")
    return m


# ─── Aussprache je Firma (Brief 6, Weg W2: Datei je Firma am Mini-PC, ohne Migration) ──────────────────────
# Der Betreiber traegt an einer Szene "Wort -> so sprechen" ein; das gilt fuer alle Videos DIESER Firma. Abgelegt
# wird eine JSON-Datei je Mandant in der Firmen-Ablage (medienablage.wurzel, MARKETING_FIRMEN_ABLAGE):
#     <Ablage>/_aussprache/aussprache-<mandant>.json
# Der Ordner beginnt mit "_" und kann darum nie ein Firmenordner der Ablage sein. Der Mandant kommt immer aus der
# Auftragszeile und muss dem Muster der Stil-Mandanten folgen; ein Pfad aus Nutzereingaben entsteht nie. Geschrieben
# wird nur ueber die Pult-Routen (Schluessel), atomar (Zwischendatei + replace) und unter einer Sperre je Prozess.
# Der Arbeiter bekommt die Liste ueber /arbeit (Feld `aussprache` je Werk, wie `stimme`).

AUSSPRACHE_ORDNER = "_aussprache"
_AUSSPRACHE_MANDANT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")      # wie claw/stilprofil._MANDANT
_aussprache_sperre = threading.Lock()


def aussprache_datei(mandant) -> str | None:
    """Pfad der Liste eines Mandanten; None bei ungueltigem Namen oder ohne eingerichtete Ablage."""
    if not isinstance(mandant, str) or not _AUSSPRACHE_MANDANT.fullmatch(mandant):
        return None
    wurzel = medienablage.wurzel()
    if wurzel is None:
        return None
    return os.path.join(wurzel, AUSSPRACHE_ORDNER, f"aussprache-{mandant}.json")


def _aussprache_ordner_echt(datei: str) -> bool:
    """Liegt der Ordner der Datei wirklich in der Ablage (kein Link, keine Verbindung nach draussen)?"""
    ordner = os.path.dirname(datei)
    wurzel = os.path.dirname(ordner)
    return (not os.path.islink(ordner)
            and os.path.realpath(ordner) == os.path.join(os.path.realpath(wurzel), AUSSPRACHE_ORDNER))


def _aussprache_roh(datei: str) -> dict:
    """Inhalt der Datei; fehlt sie: {}. Nicht lesbar, kein Objekt oder ein Link -> ValueError/OSError (wer schreibt,
    bricht dann ab, damit keine Eintraege verloren gehen)."""
    if not os.path.lexists(datei):
        return {}
    if os.path.islink(datei) or not os.path.isfile(datei) or not _aussprache_ordner_echt(datei):
        raise ValueError("keine echte Datei")
    with open(datei, encoding="utf-8") as f:
        roh = json.load(f)
    if not isinstance(roh, dict):
        raise ValueError("kein Objekt")
    return roh


def aussprache_lesen(mandant) -> dict[str, str]:
    """Liste eines Mandanten (nur gueltige Eintraege); ohne Ablage, ohne Datei oder bei einem Lesefehler {}. Wirft
    nie: /arbeit und die Seite laufen auch ohne Liste."""
    datei = aussprache_datei(mandant)
    if datei is None:
        return {}
    try:
        return ton_dienst.aussprache_firma(_aussprache_roh(datei))
    except (OSError, ValueError) as e:
        log.warning("Aussprache-Liste nicht lesbar (%s)", type(e).__name__)
        return {}


def _aussprache_schreiben(datei: str, eintraege: dict[str, str]) -> None:
    """Atomar: Zwischendatei im selben Ordner, dann os.replace. Bei einem Fehler bleibt die alte Datei ganz und die
    Zwischendatei verschwindet."""
    ordner = os.path.dirname(datei)
    os.makedirs(ordner, mode=0o755, exist_ok=True)
    if not _aussprache_ordner_echt(datei):
        raise OSError("Ordner der Aussprache ist kein echter Ordner der Ablage")
    fd, zwischen = tempfile.mkstemp(prefix=".aussprache-", suffix=".teil", dir=ordner)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(eintraege, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(zwischen, datei)
    except BaseException:
        try:
            os.remove(zwischen)
        except OSError:
            pass
        raise


def _aussprache_aendern(mandant: str, wort: str, sprechen: str | None) -> dict:
    """Eintrag setzen/ueberschreiben (sprechen) oder entfernen (sprechen None) fuer den Mandanten des Auftrags."""
    if not _AUSSPRACHE_MANDANT.fullmatch(mandant or ""):
        raise HTTPException(422, "Aussprache: Der Firmenname passt nicht zum erlaubten Muster.")
    datei = aussprache_datei(mandant)
    if datei is None:
        raise HTTPException(503, "Die Ablage für die Aussprache ist nicht eingerichtet.")
    with _aussprache_sperre:
        try:
            alt = _aussprache_roh(datei)
        except (OSError, ValueError) as e:
            log.warning("Aussprache-Liste nicht lesbar (%s) - nichts geschrieben", type(e).__name__)
            raise HTTPException(503, "Die Aussprache-Liste ist gerade nicht lesbar. Nichts geändert.") from None
        neu = ton_dienst.aussprache_firma(alt)
        if sprechen is None:
            if wort not in neu:
                raise HTTPException(409, "Diesen Eintrag gibt es nicht (mehr).")
            del neu[wort]
        else:
            if wort not in neu and len(neu) >= ton_dienst.AUSSPRACHE_MAX:
                raise HTTPException(422, f"Höchstens {ton_dienst.AUSSPRACHE_MAX} Einträge je Firma.")
            neu[wort] = sprechen
        try:
            _aussprache_schreiben(datei, neu)
        except OSError as e:
            log.warning("Aussprache nicht gespeichert (%s)", type(e).__name__)
            raise HTTPException(503, "Die Aussprache ließ sich nicht speichern. Nichts geändert.") from None
    return {"ok": True, "eintraege": len(neu)}


def _aussprache_auskunft(mandant) -> dict:
    """Fuer die Pruefseite: {eintraege, eingerichtet}. eingerichtet = es gibt eine Ablage und der Name passt."""
    return {"eintraege": aussprache_lesen(mandant), "eingerichtet": aussprache_datei(mandant) is not None}


# ─── Arbeiter: Auftrag, Werk, Szenen ─────────────────────────────────────


@arbeiter_router.post("/naechster")
def naechster(x_bild_key: str | None = Header(None)):
    """Aeltesten uebernehmbaren Video-Auftrag vergeben und sein Werk beginnen ({auftrag} oder null)."""
    _bild_schluessel(x_bild_key)
    zeile = _schreiben(lambda: f"SELECT auftrag.video_naechster({lit(LEASE_AUFTRAG)}::interval) AS a")
    a = zeile.get("a")
    if isinstance(a, dict) and a.get("id"):
        aid = _uuid_oder_404(str(a["id"]))
        _schreiben(lambda: f"SELECT marketing.video_werk_beginnen({lit(aid)}::uuid) AS w")
        return {"auftrag": a}
    return {"auftrag": None}


# ─── Stimmwahl (Brief 9, Migration 116) ──────────────────────────────────
# Der Arbeiter meldet die SCHLUESSELNAMEN der Stimmen, die der Sprech-Rechner kennt (nie IDs). Die API prueft jeden
# Namen gegen das Muster, nimmt hoechstens STIMMEN_MAX und haelt sie nur im Speicher dieses Prozesses: nach einem
# Neustart ist die Liste leer, bis der Arbeiter wieder meldet; bis dahin zeigt die Seite keine Auswahl. Verworfene
# Eintraege werden nie zurueckgegeben und nie geloggt (es koennte eine ID darunter sein).

STIMME_MUSTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")         # wie 116 (video_*_stimme_setzen)
STIMMEN_MAX = 20
_UUID_MUSTER = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
STIMMEN_EINGANG_MAX = 200
STIMME_UNBEKANNT_SATZ = "Diese Stimme ist am Sprech-Rechner nicht eingetragen."
_stimmen: dict = {"namen": ()}
_stimmen_sperre = threading.Lock()


def stimmen_namen() -> tuple[str, ...]:
    """Die zuletzt gemeldeten Namen (sortiert, hoechstens STIMMEN_MAX); leer, solange nichts gemeldet ist."""
    with _stimmen_sperre:
        return tuple(_stimmen["namen"])


def _stimme_name(wert) -> str | None:
    """Name nach dem Muster oder None (= wie Firma); alles andere 422, ohne den Wert zu nennen. Ob der Name gemeldet
    ist, prueft erst _stimme_gemeldet, nach dem Mandanten (Nacharbeit K1)."""
    if wert is None:
        return None
    if not isinstance(wert, str) or not STIMME_MUSTER.fullmatch(wert):
        raise HTTPException(422, "name: Kleinbuchstaben, Ziffern, - und _, höchstens 32 Zeichen, oder null")
    return wert


def _stimme_gemeldet(name: str | None) -> None:
    """Ein neuer Name nur aus der gemeldeten Liste (409); None (zuruecksetzen) geht immer, auch mit leerer Liste."""
    if name is not None and name not in stimmen_namen():
        raise HTTPException(409, STIMME_UNBEKANNT_SATZ)


@arbeiter_router.post("/stimmen")
def stimmen_melden(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{namen: [...]}: die Schluesselnamen, die der Sprech-Rechner kennt. Ersetzt die Liste; ungueltige Eintraege
    fallen still heraus. Antwort nur die Zahl der angenommenen Namen."""
    _bild_schluessel(x_bild_key)
    namen = payload.get("namen")
    if not isinstance(namen, list) or len(namen) > STIMMEN_EINGANG_MAX:
        raise HTTPException(422, f"namen muss eine Liste mit höchstens {STIMMEN_EINGANG_MAX} Einträgen sein")
    gut = sorted({n for n in namen if isinstance(n, str) and STIMME_MUSTER.fullmatch(n)})[:STIMMEN_MAX]
    with _stimmen_sperre:
        _stimmen["namen"] = tuple(gut)
    if len(gut) != len(namen):
        log.info("Stimmen gemeldet: %d angenommen, %d verworfen oder doppelt", len(gut), len(namen) - len(gut))
    return {"ok": True, "namen": len(gut)}


def _werk_wahlen(auftraege: list[str]) -> dict[str, str | None]:
    """stimme_wahl je Werk (116). _video_werk_json gibt sie nicht aus (die Funktion bleibt unveraendert); gelesen
    wird per to_jsonb(w), darum ohne 116 einfach NULL statt eines Fehlers."""
    if not auftraege:
        return {}
    liste = ", ".join(f"{lit(a)}::uuid" for a in auftraege)
    zeilen = _lesen(lambda: f"SELECT auftrag, to_jsonb(w)->>'stimme_wahl' AS wahl FROM marketing.video_werke w "
                            f"WHERE auftrag IN ({liste})")
    return {str(z.get("auftrag")): (z.get("wahl") if isinstance(z.get("wahl"), str) else None)
            for z in zeilen if isinstance(z, dict)}


@arbeiter_router.get("/arbeit")
def arbeit(x_bild_key: str | None = Header(None)):
    """Alle Werke in Arbeit (Werk-Form); `stimme` aus der Markenstimme, sonst 'standard'; `aussprache` die Liste
    der Firma des Werks (Brief 6, nur dieser Mandant; ohne Liste {}); `stimme_wahl` die Wahl am Werk (116, sonst
    None). Die Wahl je Szene steht in szenen[].stimme_wahl (per to_jsonb). `mandant_name` (Welle 1c) ist der Name
    der Marke aus marketing.mandanten, ohne Zeile dort der leere Text; _video_werk_json bleibt unveraendert.
    `setup` das Video-Setup der Marke (video_setup.fuer_arbeit, je Marke einmal gelesen, je Werk eine Kopie; nicht
    lesbar {"nicht_lesbar": True}); ohne Marke oder ohne 117 fehlt der Schluessel."""
    _bild_schluessel(x_bild_key)
    zeilen = _lesen(lambda: "SELECT x.w, coalesce((SELECT m.name FROM marketing.mandanten m "
                            "WHERE m.id = x.w->>'mandant'), '') AS mandant_name FROM marketing.video_arbeit() AS x(w)")
    werke, aussprache, setups = [], {}, {}
    for z in zeilen:
        w = z.get("w") if isinstance(z, dict) else None
        if not isinstance(w, dict):
            continue
        stimme = None
        if w.get("mandant"):
            stimme, _hinweis = _markenstimme_aufgeloest(w["mandant"])
        mandant = w.get("mandant") if isinstance(w.get("mandant"), str) else ""
        if mandant not in aussprache:
            aussprache[mandant] = aussprache_lesen(mandant)
        if mandant and mandant not in setups:
            setups[mandant] = video_setup.fuer_arbeit(mandant)
        name = z.get("mandant_name")
        werk = {**w, "stimme": stimme or "standard", "aussprache": dict(aussprache[mandant]),
                "mandant_name": name if isinstance(name, str) else ""}
        if mandant and setups[mandant] is not None:
            werk["setup"] = dict(setups[mandant])
        werke.append(werk)
    ids = [str(w["auftrag"]) for w in werke
           if isinstance(w.get("auftrag"), str) and _UUID_MUSTER.fullmatch(w["auftrag"])]
    wahlen = _werk_wahlen(ids)
    for w in werke:
        w["stimme_wahl"] = wahlen.get(str(w.get("auftrag")))
    return {"werke": werke}


@arbeiter_router.post("/{aid}/weiter")
def weiter(aid: str, x_bild_key: str | None = Header(None)):
    """Lease des Auftrags verlaengern; ok false = aufhoeren."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT auftrag.verlaengern({lit(a)}::uuid, {lit(LEASE_AUFTRAG)}::interval) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/frist")
def frist(aid: str, x_bild_key: str | None = Header(None)):
    """Renderfrist (1440 Minuten) fuer den Auftrag setzen."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT auftrag.renderfrist({lit(a)}::uuid, {RENDERFRIST_MIN}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/gliederung")
def gliederung_setzen(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    g = _gliederung_pruefen(payload.get("gliederung"))
    q = _quellen(payload.get("quellen"))
    zeile = _schreiben(lambda: f"SELECT marketing.video_gliederung_setzen({lit(a)}::uuid, {_json(g)}, {_json(q)}) AS k")
    if not zeile.get("k"):
        raise HTTPException(409, "Die Gliederung ist gerade nicht dran")
    return {"kennung": zeile["k"]}


KURZFORM_DB_FEHLER = "Die Datenbank hat das Reel gerade nicht angenommen."


def _mit_nul(wert) -> bool:
    """Steht irgendwo im (verschachtelten) Wert ein NUL-Zeichen, auch in einem Schluessel? Ohne Rekursion."""
    stapel = [wert]
    while stapel:
        w = stapel.pop()
        if isinstance(w, str):
            if "\x00" in w:
                return True
        elif isinstance(w, dict):
            stapel += [*w.keys(), *w.values()]
        elif isinstance(w, (list, tuple)):
            stapel += list(w)
    return False


@arbeiter_router.post("/{aid}/kurzform")
def kurzform_setzen(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Kurzform (Stufe B): Gliederung und alle Szenen eines Reels in einem Aufruf (119). Die Funktion gibt die Zahl
    der Szenen zurueck, NULL = abgelehnt, nichts geaendert. Den Koerper hat der Weg vorher selbst geprueft: ein
    Fehler der Datenbank beim Schreiben (Ablehnung mit ERROR:, keine Verbindung, keine Zeile) ist unerwartet und
    503 mit dem festen Satz KURZFORM_DB_FEHLER, nie die rohe Zeile; der Arbeiter versucht es dann neu. Ein
    NUL-Zeichen im Koerper ist eine Eingabe: 422 ohne SQL."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    g, szenen = _kurzform_pruefen(payload)
    if _mit_nul((g, szenen)):                 # jsonb nimmt kein NUL: eine Eingabe, kein Fehler der Datenbank
        raise HTTPException(422, _UNGUELTIGE_EINGABE)
    try:
        zeile = _schreiben(lambda:
            f"SELECT marketing.video_kurzform_setzen({lit(a)}::uuid, {_json(g)}, {_json(szenen)}) AS n")
    except HTTPException:
        raise HTTPException(503, KURZFORM_DB_FEHLER) from None
    if zeile.get("n") is None:
        raise HTTPException(409, "Die Kurzform ist gerade nicht dran")
    return {"szenen": zeile["n"]}


@arbeiter_router.post("/szene/{sid}/text")
def szene_text(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    _szene_werk(s)
    teil = {"sprechtext": _text(payload.get("sprechtext"), "sprechtext", SPRECHTEXT_MAX)}
    if payload.get("bildart") is not None:
        teil["bildart"] = _auswahl(payload["bildart"], BILDARTEN, "bildart")
    if payload.get("uebergang") is not None:
        teil["uebergang"] = _auswahl(payload["uebergang"], UEBERGAENGE, "uebergang")
    teil["bild"] = _bild_pruefen(payload.get("bild"))          # R11: Schritte sind immer Pflicht
    if payload.get("quellen") is not None:
        teil["quellen"] = _quellen(payload["quellen"])
    teil["belege"] = _belege(payload.get("belege"))            # gehoeren zum Text: ohne Liste leer
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_text_setzen({lit(s)}::uuid, {_json(teil)}) AS k")
    if not zeile.get("k"):
        raise HTTPException(409, "Die Szene ist gerade nicht für einen Text dran")
    return {"kennung": zeile["k"]}


@arbeiter_router.post("/szene/{sid}/bild")
def szene_bild(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Nur das Bild ist neu (Rueckgabe vom Clip-Tor); quellen und belege der neuen Antwort gehen mit (fehlt eine
    Liste, bleibt der alte Wert)."""
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    _szene_werk(s)
    bildart = _auswahl(payload.get("bildart"), BILDARTEN, "bildart")
    bild = _bild_pruefen(payload.get("bild"))
    quellen = _json(_quellen(payload["quellen"])) if payload.get("quellen") is not None else "NULL::jsonb"
    belege = _json(_belege(payload["belege"])) if payload.get("belege") is not None else "NULL::jsonb"
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_szene_bild_setzen({lit(s)}::uuid, {lit(bildart)}, {_json(bild)}, "
        f"{quellen}, {belege}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Das Bild kann gerade nicht geändert werden")
    return {"ok": True}


def _grund(payload: dict) -> str:
    grund = payload.get("grund")
    if not isinstance(grund, str):
        raise HTTPException(422, "grund muss Text sein")
    return (grund.strip() or "Kein Grund angegeben")[:GRUND_MAX]


@arbeiter_router.post("/szene/{sid}/aufgegeben")
def szene_aufgegeben(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Der Arbeiter gibt den Text der Szene auf ({grund, wunsch}: der Wunsch, mit dem er es versucht hat). Bis ein
    neuer Wunsch kommt, fragt er nicht neu; der Grund steht fuer den Betreiber auf der Szenenseite."""
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    grund = _grund(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX, pflicht=False)
    _szene_werk(s)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_szene_aufgeben({lit(s)}::uuid, {lit(grund)}, {lit(wunsch or '')}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/gliederung-aufgegeben")
def gliederung_aufgegeben(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Wie szene_aufgegeben, fuer die Gliederung."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    grund = _grund(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX, pflicht=False)
    _werk(a)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_gliederung_aufgeben({lit(a)}::uuid, {lit(grund)}, {lit(wunsch or '')}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/video-gescheitert")
def video_gescheitert(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Das Zusammenfuegen ist gescheitert ({grund, versuch}); bis der Betreiber "Video neu zusammenfügen" drueckt
    (oder sich eine Szene aendert), versucht der Arbeiter es nicht neu."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    grund = _grund(payload)
    versuch = _ganz(payload.get("versuch"), "versuch", 0, 10 ** 6)
    _werk(a)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_bau_gescheitert({lit(a)}::uuid, {versuch}, {lit(grund)}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/szene-nehmen")
def szene_nehmen(aid: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_nehmen({lit(a)}::uuid, {lit(LEASE_SZENE)}::interval) AS s")
    return {"szene": zeile.get("s")}


@arbeiter_router.post("/szene/{sid}/clip")
def szene_clip(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    z = _szene_werk(s)
    variante = _ganz(payload.get("variante"), "variante", 0, 1000)   # Szenen beginnen bei Variante 0 (099)
    datei = _text(payload.get("datei"), "datei", 100)
    dauer = _zahl(payload.get("dauer_s"), "dauer_s", 0, 3600)
    stimme = _text(payload.get("stimme"), "stimme", 80)
    engine = _text(payload.get("engine"), "engine", 80)
    m = NAME_MUSTER.fullmatch(datei)
    if not m or m.group(3) is None or m.group(1) != str(z["auftrag"]).replace("-", "")[:8] \
            or int(m.group(3)) != z["nr"] or int(m.group(4)) != variante:
        raise HTTPException(409, "Der Dateiname passt nicht zu Auftrag, Szene und Variante")
    if not os.path.isfile(os.path.join(_ordner(), datei)):
        raise HTTPException(409, "Die Datei liegt nicht im Ordner")
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_szene_clip_setzen({lit(s)}::uuid, {variante}, {lit(datei)}, "
        f"{dauer}::numeric, {lit(stimme)}, {lit(engine)}) AS k")
    if not zeile.get("k"):
        raise HTTPException(409, "Die Szene nimmt gerade keinen Clip an")
    return {"kennung": zeile["k"]}


@arbeiter_router.post("/szene/{sid}/fehler")
def szene_fehler(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    grund = payload.get("grund")
    if not isinstance(grund, str):
        raise HTTPException(422, "grund muss Text sein")
    grund = (grund.strip() or "Kein Grund angegeben")[:GRUND_MAX]
    _szene_werk(s)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_fehler({lit(s)}::uuid, {lit(grund)}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/hinweis")
def hinweis(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    key = payload.get("key")
    if not isinstance(key, str) or not HINWEIS_KEY_MUSTER.fullmatch(key):
        raise HTTPException(422, "key: Kleinbuchstaben, Ziffern und _, höchstens 60 Zeichen")
    satz = _text(payload.get("satz"), "satz", SATZ_MAX)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT marketing.video_hinweis({lit(a)}::uuid, {lit(key)}, {lit(satz)}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/{aid}/aufruf")
def aufruf(aid: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT marketing.video_aufruf_zaehlen({lit(a)}::uuid) AS n")
    if zeile.get("n") is None:
        raise HTTPException(409, "Der Auftrag hat noch kein Werk")
    return {"aufrufe": int(zeile["n"])}


@arbeiter_router.post("/{aid}/selbst")
def arbeiter_selbst(aid: str, x_bild_key: str | None = Header(None)):
    """Selbstlauf (112): alle lebenden Vorschlaege des Werks mit passt/selbst entscheiden ({entschieden: n})."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _schreiben(lambda: f"SELECT marketing.video_selbst_entscheiden({lit(a)}::uuid) AS n")
    return {"entschieden": int(zeile.get("n") or 0)}


@arbeiter_router.post("/{aid}/fertig")
def fertig(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Fertiges Video melden; der ganze geprüfte Körper geht als p_teil an die SQL-Funktion (Schluessel `datei`)."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    datei = _text(payload.get("datei"), "datei", 100)
    m = _name_pruefen(a, datei, 409)
    if m.group(3) is not None:
        raise HTTPException(409, "Das ist keine Videodatei")
    teil = {"datei": datei,
            "bytes": _ganz(payload.get("bytes"), "bytes"),
            "dauer_s": _zahl(payload.get("dauer_s"), "dauer_s", 0, 36000),
            "titel": _text(payload.get("titel"), "titel", TITEL_MAX),
            "beschreibung": _text(payload.get("beschreibung"), "beschreibung", BESCHREIBUNG_MAX),
            "messnotiz": _text(payload.get("messnotiz"), "messnotiz", MESSNOTIZ_MAX, pflicht=False) or "",
            "zeitmarken": _zeitmarken(payload.get("zeitmarken")),
            "warnungen": _warnungen(payload.get("warnungen")),
            # die eingebauten Higgsfield-Uebergaenge: die Datenbank nimmt das Video nur an, wenn sie noch gelten (102)
            "hf_dateien": _liste(payload.get("hf_dateien"), "hf_dateien", 6,
                                 lambda x: isinstance(x, str) and bool(HF_NAME_MUSTER.fullmatch(x))
                                 and x[3:11] == a.replace("-", "")[:8])}
    if not os.path.isfile(os.path.join(_ordner(), datei)):
        raise HTTPException(409, "Die Datei liegt nicht im Ordner")
    zeile = _schreiben(lambda: f"SELECT marketing.video_fertig_setzen({lit(a)}::uuid, {_json(teil)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Der Auftrag nimmt gerade kein fertiges Video an")
    return {"ok": True}


# ─── Arbeiter: Dateien (Abholen, Upload in Teilen) ───────────────────────


@arbeiter_router.get("/{aid}/datei/{name}")
def datei_holen(aid: str, name: str, x_bild_key: str | None = Header(None)):
    """Eine Datei dieses Auftrags aus dem Medienordner streamen (nie ganz in den Speicher lesen)."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _name_pruefen(a, name, 404)
    _werk(a)
    pfad = os.path.join(_ordner(), name)
    if not os.path.isfile(pfad):
        raise HTTPException(404, "Datei fehlt")
    return FileResponse(pfad, media_type="video/mp4")


def _teil_pfade(name: str) -> tuple[str, str, str]:
    ordner = _ordner()
    teil = os.path.join(ordner, name + ".teil")
    return ordner, teil, teil + ".groesse"


def _teil_loeschen(*pfade: str) -> None:
    for p in pfade:
        try:
            os.remove(p)
        except OSError:
            pass


def _angemeldet(meta: str) -> int:
    try:
        with open(meta, encoding="ascii") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        raise HTTPException(409, "Der Upload wurde nicht begonnen")


@arbeiter_router.post("/{aid}/datei/{name}/beginnen")
def upload_beginnen(aid: str, name: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _name_pruefen(a, name)
    _werk(a)
    groesse = _ganz(payload.get("bytes"), "bytes", 1)
    try:
        maximal = int(os.environ.get("MARKETING_WERKBANK_MAX_BYTES", "") or MAX_BYTES_VORGABE)
    except ValueError:
        maximal = MAX_BYTES_VORGABE
    if groesse > maximal:
        raise HTTPException(413, "Die Datei ist zu gross")
    ordner, teil, meta = _teil_pfade(name)
    if shutil.disk_usage(ordner).free < groesse + RESERVE:
        raise HTTPException(507, "Auf dem Server ist nicht genug Platz frei")
    try:
        with open(teil, "wb"):
            pass
        with open(meta, "w", encoding="ascii") as f:
            f.write(str(groesse))
    except OSError:
        _teil_loeschen(teil, meta)
        raise HTTPException(503, "Upload konnte nicht angelegt werden")
    return {"ok": True, "laenge": 0}


@arbeiter_router.put("/{aid}/datei/{name}/teil")
async def upload_teil(aid: str, name: str, request: Request, offset: int = Query(..., ge=0),
                      x_bild_key: str | None = Header(None)):
    """Ein Teil (roher Koerper, bis 8 MB) an die .teil-Datei haengen. Das Limit gilt waehrend des Lesens."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _name_pruefen(a, name)
    await run_in_threadpool(_werk, a)
    _ordner_, teil, meta = _teil_pfade(name)
    angemeldet = _angemeldet(meta)
    if not os.path.isfile(teil):
        raise HTTPException(409, "Der Upload wurde nicht begonnen")
    laenge = os.path.getsize(teil)
    if offset != laenge:
        return JSONResponse({"detail": "Falscher Offset", "laenge": laenge}, status_code=409)
    kopf = request.headers.get("content-length", "")
    if kopf.isdigit() and int(kopf) > TEIL_MAX:
        _teil_loeschen(teil, meta)
        raise HTTPException(413, "Der Teil ist zu gross")
    gelesen, zu_gross = 0, None
    try:
        with open(teil, "r+b") as f:
            f.seek(offset)
            async for stueck in request.stream():
                gelesen += len(stueck)
                if gelesen > TEIL_MAX:
                    zu_gross = "Der Teil ist zu gross"
                    break
                if offset + gelesen > angemeldet:
                    zu_gross = "Mehr Daten als angemeldet"
                    break
                f.write(stueck)
    except Exception:                      # Abbruch beim Lesen/Schreiben: zurueck auf den Stand vor dem Teil
        try:
            os.truncate(teil, offset)
        except OSError:
            _teil_loeschen(teil, meta)
        raise HTTPException(503, "Der Teil wurde nicht gespeichert")
    if zu_gross:
        _teil_loeschen(teil, meta)
        raise HTTPException(413, zu_gross)
    return {"laenge": offset + gelesen}


def _hash_und_kopf(pfad: str) -> tuple[str, bytes]:
    h = hashlib.sha256()
    kopf = b""
    with open(pfad, "rb") as f:
        while True:
            block = f.read(1024 * 1024)
            if not block:
                break
            if not kopf:
                kopf = block[:12]
            h.update(block)
    return h.hexdigest(), kopf


def _aeltere_loeschen(ordner: str, m: re.Match) -> None:
    """Aeltere Fassungen derselben Szene bzw. des Videos (kleineres f<n>) entfernen."""
    neu = int(m.group(4))
    try:
        namen = os.listdir(ordner)
    except OSError:
        return
    for n in namen:
        k = NAME_MUSTER.fullmatch(n)
        if k and k.group(1) == m.group(1) and k.group(2) == m.group(2) and int(k.group(4)) < neu:
            _teil_loeschen(os.path.join(ordner, n))


@arbeiter_router.post("/{aid}/datei/{name}/abschliessen")
def upload_abschliessen(aid: str, name: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    m = _name_pruefen(a, name)
    werk = _werk(a)
    sha = payload.get("sha256")
    if not isinstance(sha, str) or not SHA_MUSTER.fullmatch(sha.lower()):
        raise HTTPException(422, "sha256: 64 Hexzeichen")
    ordner, teil, meta = _teil_pfade(name)
    try:
        angemeldet = _angemeldet(meta)
        if not os.path.isfile(teil) or os.path.getsize(teil) != angemeldet:
            raise HTTPException(422, "Die Länge stimmt nicht mit der Anmeldung überein")
        try:
            summe, kopf = _hash_und_kopf(teil)
        except OSError:
            raise HTTPException(503, "Die Datei konnte nicht gelesen werden")
        if summe != sha.lower():
            raise HTTPException(422, "Die Prüfsumme stimmt nicht")
        if not _ist_mp4(kopf):
            raise HTTPException(422, "Das ist keine MP4-Datei")
        medien_mandant.zuordnen([name], werk["mandant"])       # Mandant aus der Auftragszeile
        try:
            os.chmod(teil, 0o644)
            os.replace(teil, os.path.join(ordner, name))
        except OSError:
            raise HTTPException(503, "Die Datei konnte nicht abgelegt werden")
    except BaseException:
        _teil_loeschen(teil, meta)
        raise
    _teil_loeschen(meta)
    _aeltere_loeschen(ordner, m)
    return {"ok": True, "datei": name, "bytes": angemeldet}


# ─── Higgsfield-Uebergaenge: Arbeiter (102) ──────────────────────────────
# Der Higgsfield-Arbeiter am PC schlaegt vor (Standbilder, Auftragstext, Preis) und bestellt erst, wenn ein Mensch
# den Clip auf der Sales-Seite freigegeben hat. Die Geldregeln stehen in den SQL-Funktionen marketing.video_hf_*.


def _hf_prompt(wert) -> str:
    """Auftragstext: Zeilenumbrueche und Tabulatoren werden Leerzeichen, andere Steuerzeichen sind verboten;
    1 bis 1000 Zeichen. Er geht spaeter als EIN Argument an das Programm, nie durch eine Shell."""
    if not isinstance(wert, str):
        raise HTTPException(422, "prompt muss Text sein")
    text = " ".join(wert.replace("\r", " ").replace("\n", " ").replace("\t", " ").split())
    if not text or len(text) > HF_PROMPT_MAX or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise HTTPException(422, f"prompt: 1 bis {HF_PROMPT_MAX} Zeichen, keine Steuerzeichen")
    return text


def _hf_dauer(wert) -> int:
    if _ganz(wert, "dauer_s", 1, 15) not in HF_DAUER:
        raise HTTPException(422, "dauer_s muss 3 oder 5 sein")
    return wert


def _hf_preis(wert, feld: str = "preis") -> float:
    return _zahl(wert, feld, 0, HF_PREIS_MAX)


def _hf_clip(hid: str, mandant: str | None = None) -> dict:
    """{id, auftrag, stand, versuch, nach_nr, mandant} eines Higgsfield-Clips, wenn sein Auftrag ein
    Marketing-Videoauftrag ist (und zum Mandanten gehoert); sonst 404."""
    z = _lesen_einer(lambda:
        f"SELECT h.id, h.auftrag, h.stand, h.versuch, n.nr AS nach_nr, a.mandant FROM marketing.video_hf_clips h "
        f"JOIN auftrag.auftraege a ON a.id = h.auftrag JOIN marketing.video_szenen n ON n.id = h.nach_szene "
        f"WHERE h.id = {lit(hid)}::uuid AND a.an = {lit(AN)} AND a.art = {lit(ART)}")
    if not z or (mandant is not None and z.get("mandant") != mandant):
        raise HTTPException(404, "Unbekannter Clip")
    return z


def _hf_bild_name(aid: str, name: str) -> re.Match:
    m = HF_BILD_MUSTER.fullmatch(name)
    if not m or m.group(1) != aid.replace("-", "")[:8]:
        raise HTTPException(404, "Unbekanntes Bild")
    return m


@arbeiter_router.post("/hf/abgleich")
def hf_abgleich(x_bild_key: str | None = Header(None)):
    """Je Werk in Arbeit: ueberholte Clips schliessen und die Stellen nennen, an denen ein Vorschlag fehlt
    ({werke: [{auftrag, mandant, titel, thema, fehlend: [...]}]}; nur Werke mit fehlenden Stellen)."""
    _bild_schluessel(x_bild_key)
    zeilen = _lesen(lambda:
        "SELECT w.auftrag, w.mandant, w.gliederung->>'titel' AS titel, a.eingabe->>'thema' AS thema "
        "FROM marketing.video_werke w JOIN auftrag.auftraege a ON a.id = w.auftrag "
        f"WHERE a.an = {lit(AN)} AND a.art = {lit(ART)} AND a.stand = 'werkbank' "
        "AND EXISTS (SELECT 1 FROM marketing.video_szenen s WHERE s.auftrag = w.auftrag AND s.uebergang = 'higgsfield') "
        "ORDER BY a.angelegt")
    werke = []
    for z in zeilen:
        a = _uuid_oder_404(str(z["auftrag"]))
        try:                 # ein Werk, dessen Abgleich scheitert, haelt die anderen nicht auf
            erg = _schreiben(lambda a=a: f"SELECT marketing.video_hf_abgleichen({lit(a)}::uuid) AS e").get("e")
        except HTTPException:
            continue
        fehlend = erg.get("fehlend") if isinstance(erg, dict) else None
        if fehlend:
            werke.append({"auftrag": a, "mandant": z.get("mandant"), "titel": z.get("titel"),
                          "thema": z.get("thema"), "fehlend": fehlend})
    return {"werke": werke}


@arbeiter_router.put("/{aid}/bild/{name}")
async def hf_bild_ablegen(aid: str, name: str, request: Request, x_bild_key: str | None = Header(None)):
    """Ein Standbild (JPEG, bis 2 MB, roher Koerper) eines Szenen-Clips ablegen."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _hf_bild_name(a, name)
    werk = await run_in_threadpool(_werk, a)
    kopf = request.headers.get("content-length", "")
    if kopf.isdigit() and int(kopf) > HF_BILD_MAX:
        raise HTTPException(413, "Das Bild ist zu gross")
    daten = bytearray()
    async for stueck in request.stream():
        daten += stueck
        if len(daten) > HF_BILD_MAX:
            raise HTTPException(413, "Das Bild ist zu gross")
    if len(daten) < 100 or bytes(daten[:3]) != b"\xff\xd8\xff":
        raise HTTPException(422, "Das ist kein JPEG-Bild")
    await run_in_threadpool(_hf_bild_speichern, name, bytes(daten), werk["mandant"])
    return {"ok": True, "datei": name, "bytes": len(daten)}


def _hf_bild_speichern(name: str, daten: bytes, mandant: str) -> None:
    ziel = os.path.join(_ordner(), name)
    teil = ziel + ".teil"
    try:
        try:
            with open(teil, "wb") as f:
                f.write(daten)
            medien_mandant.zuordnen([name], mandant)           # Mandant aus der Auftragszeile
            os.chmod(teil, 0o644)
            os.replace(teil, ziel)
        except OSError:
            raise HTTPException(503, "Das Bild konnte nicht abgelegt werden")
    except BaseException:
        _teil_loeschen(teil)
        raise


@arbeiter_router.get("/{aid}/bild/{name}")
def hf_bild_holen(aid: str, name: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _hf_bild_name(a, name)
    _werk(a)
    pfad = os.path.join(_ordner(), name)
    if not os.path.isfile(pfad):
        raise HTTPException(404, "Bild fehlt")
    return FileResponse(pfad, media_type="image/jpeg")


@arbeiter_router.post("/{aid}/hf/vorschlag")
def hf_vorschlag(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Vorschlag fuer den Uebergang IN die Szene `nach_nr` anlegen. Bestellt wird nichts."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    nach_nr = _ganz(payload.get("nach_nr"), "nach_nr", 2, 999)
    von_variante = _ganz(payload.get("von_variante"), "von_variante", 0, 1000)
    nach_variante = _ganz(payload.get("nach_variante"), "nach_variante", 0, 1000)
    teil = {"prompt": _hf_prompt(payload.get("prompt")),
            "dauer_s": _hf_dauer(payload.get("dauer_s")),
            "preis": _hf_preis(payload.get("preis")),
            "modell": _auswahl(payload.get("modell"), HF_MODELLE, "modell"),
            "von_variante": von_variante, "nach_variante": nach_variante}
    aid8 = a.replace("-", "")[:8]
    for feld, nr, variante, seite in (("start_bild", nach_nr - 1, von_variante, "z"), ("end_bild", nach_nr, nach_variante, "a")):
        name = _text(payload.get(feld), feld, 100)
        m = HF_BILD_MUSTER.fullmatch(name)
        if not m or m.group(1) != aid8 or int(m.group(2)) != nr or int(m.group(3)) != variante or m.group(4) != seite:
            raise HTTPException(409, "Das Bild passt nicht zu Auftrag, Szene und Variante")
        if not os.path.isfile(os.path.join(_ordner(), name)):
            raise HTTPException(409, "Das Bild liegt nicht im Ordner")
        teil[feld] = name
    sid = _szene_id(a, nach_nr)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_hf_vorschlagen({lit(a)}::uuid, {lit(sid)}::uuid, {_json(teil)}) AS id")
    if not zeile.get("id"):
        raise HTTPException(409, "An dieser Stelle wird gerade kein Vorschlag gebraucht")
    return {"id": str(zeile["id"])}


@arbeiter_router.post("/hf/nehmen")
def hf_nehmen(x_bild_key: str | None = Header(None)):
    """Naechsten freigegebenen Clip zum Bestellen vergeben ({clip} oder null). Ein Clip mit `hf_auftrag` ist schon
    bestellt: dort wird nur weiter gewartet, nie neu bestellt."""
    _bild_schluessel(x_bild_key)
    zeile = _schreiben(lambda: f"SELECT marketing.video_hf_nehmen({lit(LEASE_HF)}::interval) AS c")
    c = zeile.get("c")
    return {"clip": c if isinstance(c, dict) and c.get("id") else None}


@arbeiter_router.post("/hf/{hid}/preis")
def hf_preis(hid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Preis unmittelbar vor dem Bestellen. ok false = NICHT bestellen (der Clip wartet wieder auf einen Klick)."""
    _bild_schluessel(x_bild_key)
    h = _uuid_oder_404(hid)
    preis = _hf_preis(payload.get("preis"))
    _hf_clip(h)
    zeile = _schreiben(lambda: f"SELECT marketing.video_hf_preis_pruefen({lit(h)}::uuid, {preis}::numeric) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/hf/{hid}/auftrag")
def hf_auftrag(hid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Higgsfields Auftragsnummer vermerken, gleich nach dem Bestellen."""
    _bild_schluessel(x_bild_key)
    h = _uuid_oder_404(hid)
    nummer = payload.get("hf_auftrag")
    if not isinstance(nummer, str) or not HF_NUMMER_MUSTER.fullmatch(nummer):
        raise HTTPException(422, "hf_auftrag: 6 bis 80 Zeichen aus Buchstaben, Ziffern, - und _")
    preis = _hf_preis(payload.get("preis"))
    _hf_clip(h)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_hf_auftrag_merken({lit(h)}::uuid, {lit(nummer)}, {preis}::numeric) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Der Clip nimmt gerade keine Auftragsnummer an")
    return {"ok": True}


@arbeiter_router.post("/hf/{hid}/weiter")
def hf_weiter(hid: str, x_bild_key: str | None = Header(None)):
    """Leihe verlaengern, solange auf Higgsfield gewartet wird; ok false = aufhoeren."""
    _bild_schluessel(x_bild_key)
    h = _uuid_oder_404(hid)
    _hf_clip(h)
    zeile = _schreiben(lambda: f"SELECT marketing.video_hf_weiter({lit(h)}::uuid, {lit(LEASE_HF)}::interval) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/hf/{hid}/fertig")
def hf_fertig(hid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    h = _uuid_oder_404(hid)
    z = _hf_clip(h)
    datei = _text(payload.get("datei"), "datei", 100)
    dauer = _zahl(payload.get("dauer_s"), "dauer_s", 0.2, 30)
    m = HF_NAME_MUSTER.fullmatch(datei)
    if not m or m.group(1) != str(z["auftrag"]).replace("-", "")[:8] or int(m.group(3)) != z["nach_nr"] \
            or int(m.group(4)) != z["versuch"]:
        raise HTTPException(409, "Der Dateiname passt nicht zu Auftrag, Stelle und Versuch")
    if not os.path.isfile(os.path.join(_ordner(), datei)):
        raise HTTPException(409, "Die Datei liegt nicht im Ordner")
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_hf_fertig({lit(h)}::uuid, {lit(datei)}, {dauer}::numeric) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Der Clip nimmt gerade keine Fertigmeldung an")
    return {"ok": True}


@arbeiter_router.post("/hf/{hid}/fehler")
def hf_fehler(hid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    h = _uuid_oder_404(hid)
    grund = _grund(payload)
    _hf_clip(h)
    zeile = _schreiben(lambda: f"SELECT marketing.video_hf_fehler({lit(h)}::uuid, {lit(grund)}) AS ok")
    return {"ok": _bool(zeile)}


# ─── Arbeiter: Bilder aus Motiven (Migration 120) ────────────────────────
# Ein Kurzvideo kann Bilder mit einem beschreibenden Satz (Motiv) nennen; der Bild-Arbeiter erzeugt sie und laedt sie
# hier hoch. Sie liegen in einem eigenen Unterordner des Medienordners (_motive/<auftrag>/) und sind nie Markenbilder:
# keine Zuordnung zu einer Firma (medien_mandant.zuordnen wird nie gerufen), nichts oben im Medienordner, darum in
# keiner Bildauswahl einer Marke. Aus der Anfrage kommt nur die Motiv-ID, vor jedem SQL als UUID geprueft; Ordner und
# Dateiname baut der Server aus der Zeile. Diese Wege stehen nach allen anderen des arbeiter_router, und
# /motiv/naechster steht vor /motiv/{mid} (sonst faenge {mid} das Wort "naechster" ab).

MOTIV_ORDNER = "_motive"
MOTIV_NAME = re.compile(r"m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg")     # wie der Check in video_motiv_fertig (120)
MOTIV_FRIST = "10 minutes"
MOTIV_NIMMT_NICHTS = "Der Bildauftrag nimmt kein Bild mehr an"
MOTIV_UNBEKANNT = "Unbekanntes Bild"
MOTIV_ABLAGE_FEHLER = "Das Bild konnte nicht abgelegt werden"


def _motiv_ordner(aid: str) -> Path:
    """Ordner der Motivbilder eines Auftrags. Nie medien_mandant.zuordnen: die Bilder gehoeren keiner Firma."""
    return Path(_ordner()) / MOTIV_ORDNER / aid


def _motiv_id(mid: str) -> str:
    try:
        return _uuid_oder_404(mid)
    except HTTPException:
        raise HTTPException(404, MOTIV_UNBEKANNT)


def _motiv_befund(payload) -> str:
    """Erster Befund als Text, hoechstens GRUND_MAX Zeichen. {"befund": [...]} wie vom Arbeiter; ein einzelner Text
    geht auch (wie /reel-bild/{bid}/fehler). Leer ist erlaubt: dann setzt die SQL-Funktion ihren eigenen Satz."""
    befund = payload.get("befund") if isinstance(payload, dict) else None
    if isinstance(befund, list):
        befund = befund[0] if befund else None
    if befund is None:
        return ""
    if not isinstance(befund, str):
        raise HTTPException(422, "befund muss eine Liste von Texten sein")
    return befund.strip()[:GRUND_MAX]


def _motiv_ziel(zeile: dict) -> tuple[str, str]:
    """(Auftrag, Dateiname m<abschnitt:02>-<bild>-<fassung>-<versuche>.jpg) nur aus der Zeile; passt ein Wert nicht,
    nimmt das Motiv nichts an (409)."""
    try:
        aid = _uuid_oder_404(str(zeile.get("auftrag")))
    except HTTPException:
        raise HTTPException(409, MOTIV_NIMMT_NICHTS)
    werte = [zeile.get(f) for f in ("abschnitt", "bild", "fassung", "versuche")]
    if any(isinstance(w, bool) or not isinstance(w, int) or w < 0 for w in werte):
        raise HTTPException(409, MOTIV_NIMMT_NICHTS)
    abschnitt, bild, fassung, versuche = werte
    name = f"m{abschnitt:02d}-{bild}-{fassung}-{versuche}.jpg"
    if not MOTIV_NAME.fullmatch(name):
        raise HTTPException(409, MOTIV_NIMMT_NICHTS)
    return aid, name


@arbeiter_router.post("/motiv/naechster")
def motiv_naechster(x_bild_key: str | None = Header(None)):
    """Naechstes Motiv {id, auftrag, abschnitt, bild, motiv, fassung, versuch} oder null."""
    _bild_schluessel(x_bild_key)
    zeile = _schreiben(lambda: f"SELECT marketing.video_motiv_naechster({lit(MOTIV_FRIST)}::interval) AS m")
    m = zeile.get("m")
    return {"motiv": m if isinstance(m, dict) and m.get("id") else None}


@arbeiter_router.post("/motiv/{mid}/weiter")
def motiv_weiter(mid: str, x_bild_key: str | None = Header(None)):
    """Leihe verlaengern: {"ok": true}; nimmt das Motiv nichts mehr an, 409 (der Arbeiter hoert auf)."""
    _bild_schluessel(x_bild_key)
    m = _motiv_id(mid)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_motiv_verlaengern({lit(m)}::uuid, {lit(MOTIV_FRIST)}::interval) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, MOTIV_NIMMT_NICHTS)
    return {"ok": True}


@arbeiter_router.post("/motiv/{mid}/fehler")
def motiv_fehler(mid: str, payload: dict | None = Body(None), x_bild_key: str | None = Header(None)):
    """{"befund": [...]}: das Bild ist nicht gelungen. {"ok": false}, wenn das Motiv nicht mehr in Arbeit ist."""
    _bild_schluessel(x_bild_key)
    m = _motiv_id(mid)
    befund = _motiv_befund(payload)
    zeile = _schreiben(lambda: f"SELECT marketing.video_motiv_fehler({lit(m)}::uuid, {lit(befund)}) AS ok")
    return {"ok": _bool(zeile)}


@arbeiter_router.post("/motiv/{mid}")
async def motiv_bild_hochladen(mid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Rohes JPEG (hoechstens HF_BILD_MAX) fuer ein Motiv in Arbeit; Antwort {"name": <dateiname>}."""
    _bild_schluessel(x_bild_key)
    m = _motiv_id(mid)
    kopf = request.headers.get("content-length", "")
    if kopf.isdigit() and int(kopf) > HF_BILD_MAX:
        raise HTTPException(413, "Das Bild ist zu gross")
    daten = bytearray()
    async for stueck in request.stream():
        daten += stueck
        if len(daten) > HF_BILD_MAX:
            raise HTTPException(413, "Das Bild ist zu gross")
    return await run_in_threadpool(_motiv_bild_speichern, m, bytes(daten))


def _motiv_bild_speichern(m: str, roh: bytes) -> dict:
    _jpeg_pruefen(roh)
    zeile = _lesen_einer(lambda:
        f"SELECT auftrag, abschnitt, bild, fassung, versuche, stand FROM marketing.video_motive WHERE id = {lit(m)}::uuid")
    if not zeile:
        raise HTTPException(404, MOTIV_UNBEKANNT)
    if zeile.get("stand") != "in_arbeit":
        raise HTTPException(409, MOTIV_NIMMT_NICHTS)
    aid, name = _motiv_ziel(zeile)
    ordner = _motiv_ordner(aid)
    try:
        ordner.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise HTTPException(503, MOTIV_ABLAGE_FEHLER)
    _ablegen(str(ordner), name, roh, MOTIV_ABLAGE_FEHLER)              # ueber .teil, dann os.replace
    datei = str(ordner / name)
    try:
        fertig = _schreiben(lambda: f"SELECT marketing.video_motiv_fertig({lit(m)}::uuid, {lit(name)}) AS ok")
    except HTTPException as e:
        if e.status_code == 422:            # klare Ablehnung der DB. 503 = Ausgang unbekannt -> Datei bleibt
            _motiv_abgelehnt(m, name, datei)
        raise
    if not _bool(fertig):
        _motiv_abgelehnt(m, name, datei)
    return {"name": name}


def _motiv_abgelehnt(m: str, name: str, datei: str) -> None:
    """Die DB nimmt das Bild nicht (false oder Ablehnung): Datei weg, ausser die Zeile gilt schon mit genau diesem
    Namen als fertig (ein paralleler Upload desselben Versuchs hat dieselbe Datei per os.replace ueberschrieben).
    Immer 409."""
    if not _motiv_schon_fertig(m, name):
        _teil_loeschen(datei)
    raise HTTPException(409, MOTIV_NIMMT_NICHTS)


def _motiv_schon_fertig(m: str, name: str) -> bool:
    """Wie beim Reel-Bild: hat ein paralleler Upload desselben Versuchs die Zeile mit genau diesem Namen fertig
    gemeldet, gehoert die Datei zur Zeile und bleibt. Ist das nicht zu lesen, bleibt sie auch (eine verwaiste Datei
    in _motive schadet nicht, eine fertige Zeile ohne Datei schon)."""
    try:
        jetzt = _lesen_einer(lambda: f"SELECT stand, datei FROM marketing.video_motive WHERE id = {lit(m)}::uuid")
    except HTTPException:
        return True
    return bool(jetzt and jetzt.get("stand") == "fertig" and jetzt.get("datei") == name)


# ─── Arbeiter: Bildauftraege eines Reels fuer den Werkbank-Arbeiter (Migration 120) ─────────────────
# Der Werkbank-Arbeiter legt die Bildauftraege eines Reels an, liest ihren Stand, holt fertige Bilder ab, meldet sie
# als gesehen, beendet nach der Frist die offenen und setzt ein neues Bild in eine Szene. Werte aus der Anfrage gehen
# nur geprueft ins SQL: Kennungen als UUID (kanonisch), Zahlen als ganze Zahlen, Texte und JSON ueber lit/_json. Ein
# Bild kommt nur aus _motiv_ordner(<gepruefte Kennung>) und nur mit einem Namen nach MOTIV_NAME.

MOTIVE_MAX = 20
MOTIV_TEXT_MAX = 600                        # wie der Check in video_motive_anlegen (120), nach dem Trimmen
MOTIVE_ZAHL = "Bildaufträge brauchen 1 bis 20 Motive"
MOTIV_FALSCH = "Motiv {i}: Abschnitt, Bild oder Text passt nicht"
MOTIVE_ABGELEHNT = "Die Bildaufträge passen nicht zu diesem Auftrag"
BILD_NEU_ABGELEHNT = "Das Bild kann gerade nicht neu erzeugt werden"
MOTIV_IDS_FALSCH = "ids: höchstens 20 Kennungen von Bildaufträgen"
_LEERZEICHEN = " \t\r\n"                     # was video_motive_anlegen (120) beim Trimmen entfernt
_MOTIVE_LEER = {"motive": [], "frist_abgelaufen": False, "vergeben": False}


def _ganz_in(wert: object, minimum: int, maximum: int) -> bool:
    return type(wert) is int and minimum <= wert <= maximum


def _motive_pruefen(wert: object) -> list[dict]:
    """Liste von 1..MOTIVE_MAX Motiven {abschnitt: 1-99, bild: 0-9, motiv: 1-600 Zeichen nach dem Trimmen}, kein
    Paar (abschnitt, bild) doppelt; sonst 422 mit einem Satz (Motive ab 1 gezaehlt). Zurueck nur die drei Felder,
    der Text getrimmt."""
    if not isinstance(wert, list) or not 1 <= len(wert) <= MOTIVE_MAX:
        raise HTTPException(422, MOTIVE_ZAHL)
    gesehen: set[tuple[int, int]] = set()
    motive = []
    for i, x in enumerate(wert, 1):
        text = x.get("motiv") if isinstance(x, dict) else None
        text = text.strip(_LEERZEICHEN) if isinstance(text, str) else ""
        if (not isinstance(x, dict) or not _ganz_in(x.get("abschnitt"), 1, 99) or not _ganz_in(x.get("bild"), 0, 9)
                or not 1 <= len(text) <= MOTIV_TEXT_MAX or (x["abschnitt"], x["bild"]) in gesehen):
            raise HTTPException(422, MOTIV_FALSCH.format(i=i))
        gesehen.add((x["abschnitt"], x["bild"]))
        motive.append({"abschnitt": x["abschnitt"], "bild": x["bild"], "motiv": text})
    return motive


def _motiv_ids_sql(wert: object) -> str:
    """Kennungen von Bildauftraegen als uuid[] fuer SQL: Liste mit hoechstens MOTIVE_MAX UUIDs (kanonisch, jede
    einmal, in der Reihenfolge des ersten Auftretens); sonst 422."""
    if not isinstance(wert, list) or len(wert) > MOTIVE_MAX or not all(isinstance(x, str) for x in wert):
        raise HTTPException(422, MOTIV_IDS_FALSCH)
    ids: list[str] = []
    for x in wert:
        try:
            kennung = _uuid_oder_404(x)
        except HTTPException:
            raise HTTPException(422, MOTIV_IDS_FALSCH) from None
        if kennung not in ids:
            ids.append(kennung)
    return f"ARRAY[{', '.join(f'{lit(k)}::uuid' for k in ids)}]::uuid[]"


def _motive_stand(wert: object) -> dict:
    """Das jsonb aus video_motive; ist es kein Objekt, der leere Stand."""
    return wert if isinstance(wert, dict) else dict(_MOTIVE_LEER)


MOTIV_DB_FEHLER = "Die Datenbank hat die Bilder gerade nicht angenommen."


def _motiv_schreiben(bauen: Callable[[], str]) -> dict:
    """Schreibwege der Bildauftraege (anlegen, erledigt, abschliessen, einsetzen) wie kurzform_setzen: den Koerper hat
    der Weg vorher selbst geprueft (ein NUL-Zeichen ist dort schon 422). Ein Fehler der Datenbank beim Schreiben
    (Ablehnung mit ERROR: wie Deadlock, Sperrfrist oder fehlende Funktion, keine Verbindung, keine Zeile) ist 503 mit
    dem festen Satz MOTIV_DB_FEHLER, nie die rohe Zeile; der Arbeiter versucht es dann neu. Die eigenen Antworten
    der Funktion (NULL, false, eine Zahl) kommen unveraendert zurueck."""
    try:
        return _schreiben(bauen)
    except HTTPException:
        raise HTTPException(503, MOTIV_DB_FEHLER) from None


@arbeiter_router.post("/{aid}/motive")
def motive_anlegen(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{motive: [{abschnitt, bild, motiv}]}: Bildauftraege eines Reels anlegen (wiederholbar). Antwort {anzahl}: alle
    Bildauftraege des Auftrags. NULL aus der Datenbank = abgelehnt, nichts geschrieben: 409. Ein Fehler der Datenbank:
    503 (_motiv_schreiben)."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    motive = _motive_pruefen(payload.get("motive"))
    if _mit_nul(motive):                      # jsonb nimmt kein NUL: eine Eingabe, kein Fehler der Datenbank
        raise HTTPException(422, _UNGUELTIGE_EINGABE)
    zeile = _motiv_schreiben(lambda: f"SELECT marketing.video_motive_anlegen({lit(a)}::uuid, {_json(motive)}) AS n")
    if zeile.get("n") is None:
        raise HTTPException(409, MOTIVE_ABGELEHNT)
    return {"anzahl": int(zeile["n"])}


@arbeiter_router.get("/{aid}/motive")
def motive_lesen(aid: str, x_bild_key: str | None = Header(None)):
    """Stand der Bildauftraege: {motive: [...], frist_abgelaufen, vergeben} (video_motive)."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _lesen_einer(lambda: f"SELECT marketing.video_motive({lit(a)}::uuid) AS m")
    return _motive_stand(zeile.get("m") if zeile else None)


@arbeiter_router.get("/{aid}/motiv/{name}")
def motiv_holen(aid: str, name: str, x_bild_key: str | None = Header(None)):
    """Ein fertiges Motivbild des Auftrags. Der Name muss ganz MOTIV_NAME folgen (vor jedem SQL); die Datei kommt nur
    aus _motiv_ordner(<gepruefte Kennung>)."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    if not MOTIV_NAME.fullmatch(name):
        raise HTTPException(404, MOTIV_UNBEKANNT)
    _werk(a)
    pfad = _motiv_ordner(a) / name
    if not pfad.is_file():
        raise HTTPException(404, MOTIV_UNBEKANNT)
    return FileResponse(str(pfad), media_type="image/jpeg")


@arbeiter_router.post("/{aid}/motive/erledigt")
def motive_erledigt(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{ids: [...]}: die Werkbank hat diese Bildauftraege gesehen. Antwort {anzahl}: wie viele sich geaendert haben."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    ids = _motiv_ids_sql(payload.get("ids"))
    zeile = _motiv_schreiben(lambda: f"SELECT marketing.video_motive_erledigt({lit(a)}::uuid, {ids}) AS n")
    return {"anzahl": int(zeile.get("n") or 0)}


@arbeiter_router.post("/{aid}/motive/abschliessen")
def motive_abschliessen(aid: str, x_bild_key: str | None = Header(None)):
    """Die Zeit fuer die Bilder ist um: vor der Gliederung enden offene und vergebene Bildauftraege als gescheitert,
    danach ein neu bestelltes Bild, das seit mehr als 14 Minuten offen ist (die Datenbank entscheidet). Antwort
    {anzahl}; NULL aus der Datenbank (kein Werk) zaehlt als 0."""
    _bild_schluessel(x_bild_key)
    a = _uuid_oder_404(aid)
    _werk(a)
    zeile = _motiv_schreiben(lambda: f"SELECT marketing.video_motive_abschliessen({lit(a)}::uuid) AS n")
    return {"anzahl": int(zeile.get("n") or 0)}


@arbeiter_router.post("/szene/{sid}/motiv-bild")
def motiv_bild_einsetzen(sid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """{bild, ids}: ein neues Bild (das ganze Bild der Szene, Regeln der Kurzform) in eine Szene eines Reels setzen;
    ids: die Bildauftraege, die damit erledigt sind. {"ok": false} mit 200 heisst: gerade nicht, spaeter wieder. Ein
    Fehler der Datenbank: 503 (_motiv_schreiben)."""
    _bild_schluessel(x_bild_key)
    s = _uuid_oder_404(sid)
    z = _szene_werk(s)
    _zu_gross(payload)
    bild = payload.get("bild")
    _kurzform_bild_pruefen(bild, z["nr"])
    ids = _motiv_ids_sql(payload.get("ids"))
    if _mit_nul(bild):                        # jsonb nimmt kein NUL: eine Eingabe, kein Fehler der Datenbank
        raise HTTPException(422, _UNGUELTIGE_EINGABE)
    zeile = _motiv_schreiben(lambda:
        f"SELECT marketing.video_reel_bild_einsetzen({lit(s)}::uuid, {_json(bild)}, {ids}) AS ok")
    return {"ok": _bool(zeile)}


# ─── Pult: Szenenseite der Sales-UI ──────────────────────────────────────


def _pult_werk(aid: str, mandant: str) -> dict:
    z = _werk(aid)
    if z.get("mandant") != mandant:
        raise HTTPException(404, "Unbekannter Auftrag")
    return z


def _vorschlag(kennung: str, mandant: str | None) -> dict:
    """Vorschlagszeile mit Auftrag, Mandant, Szenennummer und Form des Werks ('lang'/'kurz', ohne 119 NULL); 404 bei
    unbekannter Kennung oder fremdem Mandanten."""
    if not KENNUNG_MUSTER.fullmatch(kennung):
        raise HTTPException(404, "Unbekannter Vorschlag")
    z = _lesen_einer(lambda:
        f"SELECT v.auftrag, v.szene, v.tor, v.stand, a.mandant, s.nr, "
        f"(SELECT to_jsonb(w)->>'form' FROM marketing.video_werke w WHERE w.auftrag = v.auftrag) AS form "
        f"FROM marketing.video_vorschlaege v "
        f"JOIN auftrag.auftraege a ON a.id = v.auftrag "
        f"LEFT JOIN marketing.video_szenen s ON s.id = v.szene "
        f"WHERE v.kennung = {lit(kennung)} AND a.an = {lit(AN)} AND a.art = {lit(ART)}")
    if not z or (mandant is not None and z.get("mandant") != mandant):
        raise HTTPException(404, "Unbekannter Vorschlag")
    return z


def _reel_gesperrt(zeile: dict) -> None:
    """Ein Reel (form 'kurz', 119) entsteht in einem Stück aus dem Konzept: Szenen, Text und Gliederung ändert der
    Betreiber dort und gibt es neu an die Werkbank. Liest nur den schon gelesenen Kopf (keine Abfrage); ohne 119 ist
    form NULL und nichts gesperrt. Steht direkt nach der Mandantenprüfung, vor jedem weiteren Lesen oder Schreiben."""
    if zeile.get("form") == "kurz":
        raise HTTPException(409, REEL_SATZ)


def _kopf(payload: dict) -> str:
    """Mandant aus dem Body (nur zum Vergleich mit der Auftragszeile); `von` muss gesetzt sein."""
    _text(payload.get("von"), "von", 60)
    return _text(payload.get("mandant"), "mandant", 80)


def _szene_id(aid: str, nr: int) -> str:
    z = _lesen_einer(lambda:
        f"SELECT id FROM marketing.video_szenen WHERE auftrag = {lit(aid)}::uuid AND nr = {int(nr)}")
    if not z:
        raise HTTPException(404, "Unbekannte Szene")
    return str(z["id"])


def _gesendet(aid: str) -> bool:
    """Ist das Video schon an einen Kanal gegangen (112)? Gelesen in derselben Anfrage direkt vor dem Schreiben;
    die Funktionen aus 099/106 pruefen das selbst nicht (ein Wettlauf im Sekundenfenster bleibt moeglich)."""
    return _bool(_lesen_einer(lambda: f"SELECT marketing._video_gesendet({lit(aid)}::uuid) AS gesendet"), "gesendet")


def _an_sales_reel_pruefen(aid: str) -> None:
    """Vor dem Weitergeben eines Reels: gesendet (wie _gesendet) und der Stand der Bildauftraege (120) in einer
    Abfrage, also keine zusaetzliche. Gesendet: 409 GESENDET_SATZ. Steht ein Bild aus (bild_kommt: offen, in Arbeit,
    oder fertig und noch nicht eingesetzt): 409 SATZ_BILD_KOMMT, derselbe Satz wie auf der Seite. Laesst sich der
    Stand nicht lesen oder ist er kein Objekt mit einer Liste: 503, nie eine Weitergabe auf Verdacht."""
    zeile = _lesen_einer(lambda: f"SELECT marketing._video_gesendet({lit(aid)}::uuid) AS gesendet, "
                                 f"marketing.video_motive({lit(aid)}::uuid) AS motive")
    if _bool(zeile, "gesendet"):
        raise HTTPException(409, GESENDET_SATZ)
    stand = (zeile or {}).get("motive")
    motive = stand.get("motive") if isinstance(stand, dict) else None
    if not isinstance(motive, list):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    if bild_kommt(motive):
        raise HTTPException(409, SATZ_BILD_KOMMT)


def _kein_kanal(kopf: dict, werk: dict) -> str | None:
    """Satz aus Sales, wenn kein Kanal das Video genommen hat; nur fuer die aktuelle Fassung des Rohvideos."""
    satz, fassung = kopf.get("kein_kanal"), kopf.get("kein_kanal_fassung")
    if not isinstance(satz, str) or not satz.strip() or isinstance(fassung, bool) or not isinstance(fassung, int):
        return None
    return satz if fassung == werk.get("video_fassung") else None


LISTE_MAX = 100


@pult_router.get("")
def pult_liste(mandant: str = Query(...), limit: int = Query(50, ge=1, le=LISTE_MAX),
               x_pult_key: str | None = Header(None)):
    """Lange Videos (Werkbank-Auftraege) EINER Firma, neueste zuerst; nur lesend (Marketing-Oberflaeche).
    Aus dem Ergebnis nur das, was die Seiten zeigen: Werkbank-Zaehlung und das fertige Video."""
    _schluessel(x_pult_key)
    m = _text(mandant, "mandant", 80)
    zeilen = _lesen(lambda:
        f"SELECT id, stand, eingabe->>'thema' AS thema, eingabe->>'titel' AS titel, angelegt, "
        f"ergebnis->'werkbank' AS werkbank, ergebnis->>'datei' AS datei, ergebnis->'dauer_s' AS dauer_s, "
        f"ergebnis->>'titel' AS video_titel, ergebnis->>'beschreibung' AS beschreibung, "
        f"ergebnis->'zeitmarken' AS zeitmarken, "
        # vorschau_clip: Clip der Szene mit der kleinsten Nummer, die schon einen hat (clip_wartet oder fertig)
        f"(SELECT s.clip_datei FROM marketing.video_szenen s WHERE s.auftrag = auftraege.id "
        f"AND s.clip_datei IS NOT NULL AND s.stand IN ('clip_wartet', 'fertig') "
        f"ORDER BY s.nr LIMIT 1) AS vorschau_clip, "
        f"(SELECT w.gliederung_stand FROM marketing.video_werke w WHERE w.auftrag = auftraege.id) AS gliederung_stand "
        f"FROM auftrag.auftraege "
        f"WHERE an = {lit(AN)} AND art = {lit(ART)} AND mandant = {lit(m)} "
        f"ORDER BY angelegt DESC LIMIT {int(limit)}")
    return {"werke": [z for z in zeilen if isinstance(z, dict)]}


_SCHEMA_NAME = re.compile(r"[a-z_][a-z0-9_]{0,40}")
UEBERGABE_FUNKTION = "video_uebergaben_fuer_marketing"


def _uebergabe_schemata() -> list[str]:
    """Laden-Schemata, deren Uebergaben Marketing sieht (Entscheid F3: nur das Basis-Schema). Ungueltige
    Namen fallen weg, statt in SQL zu landen."""
    roh = os.environ.get("MARKETING_UEBERGABE_SCHEMATA", "sales")
    return [s for s in (t.strip() for t in roh.split(",")) if _SCHEMA_NAME.fullmatch(s)][:5]


# Muss vor "/{aid}" stehen, sonst faengt die Auftragsroute "uebergaben" als Kennung.
@pult_router.get("/uebergaben")
def pult_uebergaben(mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    """Offene Video-Uebergaben aus Sales fuer EINE Firma, nur lesend (Plan 04.12.). Entschieden wird in Sales.
    Gelesen wird ausschliesslich ueber die Funktion, die Sales dafuer anlegt, nie die Tabelle: die Funktion
    filtert Firma, Stand und Frist und kuerzt die Texte. Fehlt sie in einem Schema, zaehlt es als nicht
    eingerichtet. Zeilen ohne Firma kommen nur als Anzahl zurueck."""
    _schluessel(x_pult_key)
    m = _text(mandant, "mandant", 80)
    uebergaben: list[dict] = []
    ohne_firma = nicht_eingerichtet = 0
    for s in _uebergabe_schemata():
        ziel = f'"{s}".{UEBERGABE_FUNKTION}'
        da = _lesen(lambda: f"SELECT to_regprocedure({lit(ziel + '(text)')}) IS NOT NULL AS da")
        if not (da and isinstance(da[0], dict) and da[0].get("da") is True):
            nicht_eingerichtet += 1
            continue
        for z in _lesen(lambda: f"SELECT * FROM {ziel}({lit(m)})"):
            if not isinstance(z, dict):
                continue
            if z.get("firma_fehlt"):
                ohne_firma += 1
            else:
                uebergaben.append(z)
    return {"uebergaben": uebergaben, "ohne_firma": ohne_firma, "nicht_eingerichtet": nicht_eingerichtet}


@pult_router.get("/v/{kennung}")
def pult_vorschlag(kennung: str, x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    z = _vorschlag(kennung, None)
    return {"auftrag": str(z["auftrag"]), "tor": z["tor"], "nr": z.get("nr"), "mandant": z["mandant"],
            "aktuell": z["stand"] in ("wartend", "offen")}


@pult_router.get("/{aid}")
def pult_werk(aid: str, mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    kopf = _pult_werk(a, mandant)
    reel = kopf.get("form") == "kurz"                            # Kurzform (119); ohne 119 immer False
    # Bildauftraege (120) nur beim Reel, als Spalte derselben Abfrage; die lange Form liest genau wie vorher
    motive = f", marketing.video_motive({lit(a)}::uuid) AS motive" if reel else ""
    zeile = _lesen_einer(lambda:                  # gliederung_kennung: lebender Vorschlag der Gliederung (R13)
        f"SELECT marketing._video_werk_json({lit(a)}::uuid) AS w, "
        f"(SELECT v.kennung FROM marketing.video_vorschlaege v WHERE v.auftrag = {lit(a)}::uuid "
        f"AND v.szene IS NULL AND v.tor = 'gliederung' AND v.stand IN ('wartend', 'offen') "
        f"ORDER BY v.angelegt DESC LIMIT 1) AS gliederung_kennung, "
        # kennungen: je Szene (nr) der juengste lebende Vorschlag
        f"(SELECT coalesce(jsonb_object_agg(k.nr::text, k.kennung), '{{}}'::jsonb) FROM ("
        f"SELECT DISTINCT ON (s.nr) s.nr, v.kennung FROM marketing.video_vorschlaege v "
        f"JOIN marketing.video_szenen s ON s.id = v.szene "
        f"WHERE v.auftrag = {lit(a)}::uuid AND v.stand IN ('wartend', 'offen') "
        f"ORDER BY s.nr, v.angelegt DESC) k) AS kennungen, "
        # Stimmwahl (116) per to_jsonb: ohne die Spalte NULL bzw. false statt eines Fehlers
        f"(SELECT to_jsonb(x)->>'stimme_wahl' FROM marketing.video_werke x WHERE x.auftrag = {lit(a)}::uuid) "
        f"AS stimme_wahl, (SELECT (to_jsonb(x)->'stimme_wahl') IS NOT NULL FROM marketing.video_werke x "
        f"WHERE x.auftrag = {lit(a)}::uuid) AS stimmwahl_da{motive}")
    if not zeile or not zeile.get("w"):
        raise HTTPException(404, "Der Auftrag hat noch kein Werk")
    werk = zeile["w"] if isinstance(zeile["w"], dict) else {}
    wahl = zeile.get("stimme_wahl")
    antwort = {"werk": zeile["w"], "stand": kopf.get("stand"), "werkbank": kopf.get("werkbank"),
               "gliederung_kennung": zeile.get("gliederung_kennung"), "kennungen": zeile.get("kennungen") or {},
               "gesendet": werk.get("gesendet") is True, "kein_kanal": _kein_kanal(kopf, werk),
               "aussprache": _aussprache_auskunft(kopf.get("mandant")),
               "stimmwahl": {"namen": list(stimmen_namen()), "werk": wahl if isinstance(wahl, str) else None,
                             "da": zeile.get("stimmwahl_da") is True},
               "reel": reel}
    if reel:
        antwort["motive"] = _motive_stand(zeile.get("motive"))
    return antwort


@pult_router.get("/{aid}/szene/{nr}")
def pult_szene(aid: str, nr: int, mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, mandant)
    z = _lesen_einer(lambda:
        f"SELECT to_jsonb(s) AS szene, (SELECT v.kennung FROM marketing.video_vorschlaege v "
        f"WHERE v.szene = s.id AND v.stand IN ('wartend', 'offen') ORDER BY v.angelegt DESC LIMIT 1) AS kennung "
        f"FROM marketing.video_szenen s WHERE s.auftrag = {lit(a)}::uuid AND s.nr = {int(nr)}")
    if not z:
        raise HTTPException(404, "Unbekannte Szene")
    return {"szene": z["szene"], "kennung": z.get("kennung")}


@pult_router.post("/v/{kennung}/wunsch")
def pult_wunsch(kennung: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    mandant = _kopf(payload)
    # mitgeschickt und leer loescht den gespeicherten Wunsch (video_wunsch_setzen speichert '' als NULL); fehlt der
    # Schluessel oder ist er kein Text, bleibt es bei 422 wie zuvor
    roh = payload.get("wunsch")
    wunsch = _text(roh, "wunsch", WUNSCH_MAX, pflicht=not isinstance(roh, str)) or ""
    _reel_gesperrt(_vorschlag(kennung, mandant))
    zeile = _schreiben(lambda: f"SELECT marketing.video_wunsch_setzen({lit(kennung)}, {lit(wunsch)}) AS ok")
    return {"ok": _bool(zeile)}


@pult_router.post("/v/{kennung}/urteil")
def pult_urteil(kennung: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    mandant = _kopf(payload)
    urteil = _auswahl(payload.get("urteil"), ("passt", "nochmal"), "urteil")
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX, pflicht=False)
    vorschlag = _vorschlag(kennung, mandant)
    if urteil == "nochmal" or wunsch:           # Reel: neu schreiben oder Wunsch nur ueber das Konzept; passt geht durch
        _reel_gesperrt(vorschlag)
    if wunsch:                                  # ein mitgegebener Wunsch gilt schon fuer dieses Urteil
        _schreiben(lambda: f"SELECT marketing.video_wunsch_setzen({lit(kennung)}, {lit(wunsch)}) AS ok")
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_entscheiden({lit(kennung)}, {lit(urteil)}, 'seite') AS e")
    erg = zeile.get("e")
    if not isinstance(erg, dict) or erg.get("ok") is not True:
        raise HTTPException(409, "Der Vorschlag ist nicht mehr aktuell")
    return erg


@pult_router.post("/{aid}/szene/{nr}/nochmal-versuchen")
def pult_nochmal(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, _kopf(payload))
    sid = _szene_id(a, nr)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_nochmal({lit(sid)}::uuid) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Szene kann gerade nicht neu versucht werden")
    return {"ok": True}


@pult_router.post("/{aid}/szene/{nr}/wunsch")
def pult_szene_wunsch(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Neuer Wunsch zu einer Szene ohne lebenden Vorschlag (geplant, meist aufgegeben): "Nochmal schreiben"."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX)
    _reel_gesperrt(_pult_werk(a, mandant))
    sid = _szene_id(a, nr)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_wunsch({lit(sid)}::uuid, {lit(wunsch)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Szene nimmt gerade keinen Wunsch an")
    return {"ok": True}


@pult_router.post("/{aid}/gliederung/wunsch")
def pult_gliederung_wunsch(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Neuer Wunsch zur Gliederung, solange sie ohne lebenden Vorschlag in geplant steht."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX)
    _reel_gesperrt(_pult_werk(a, mandant))
    zeile = _schreiben(lambda: f"SELECT marketing.video_gliederung_wunsch({lit(a)}::uuid, {lit(wunsch)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Gliederung nimmt gerade keinen Wunsch an")
    return {"ok": True}


@pult_router.post("/{aid}/video/neu-bauen")
def pult_neu_bauen(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """"Video neu zusammenfügen": nur wenn alle Szenen fertig sind und der Auftrag in werkbank steht."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, _kopf(payload))
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_neu_bauen({lit(a)}::uuid) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Das Video kann gerade nicht neu zusammengefügt werden")
    return {"ok": True}


@pult_router.post("/{aid}/szene/{nr}/oeffnen")
def pult_oeffnen(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX, pflicht=False)
    kopf = _pult_werk(a, mandant)
    if wunsch:                              # mit Wunsch neu schreiben ist beim Reel gesperrt, ohne nur ein neuer Clip
        _reel_gesperrt(kopf)
    sid = _szene_id(a, nr)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_oeffnen({lit(sid)}::uuid, {lit(wunsch)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Szene kann gerade nicht geöffnet werden")
    return {"ok": True}


@pult_router.post("/{aid}/szene/{nr}/ton-neu")
def pult_ton_neu(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """"Nur Ton neu" (Migration 115): wie oeffnen ohne Wunsch (Text und Fassung bleiben, Stimme und Clip neu), aber
    die Szene behaelt ihr Layout (video_szene_ton_neu). Ein mitgeschickter Wunsch zaehlt hier nicht."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, _kopf(payload))
    sid = _szene_id(a, nr)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_ton_neu({lit(sid)}::uuid) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Szene kann gerade nicht neu gesprochen werden")
    return {"ok": True}


_ABSCHNITT_MUSTER = re.compile(r"[1-9][0-9]?")          # 1..99, wie video_motive (120)
_BILD_MUSTER = re.compile(r"[0-9]")                     # 0..9


@pult_router.post("/{aid}/motiv/{abschnitt}/{bild}/neu")
def pult_motiv_neu(aid: str, abschnitt: str, bild: str, payload: dict = Body(...),
                   x_pult_key: str | None = Header(None)):
    """"Bild neu" (120): dieses eine Bild eines Reels neu erzeugen lassen; danach setzt die Werkbank es ein und baut
    die Szene ohne neues Sprechen neu. Die eine Aenderung, die ein Reel erlaubt, darum ohne _reel_gesperrt. Reihenfolge
    wie pult_ton_neu: Schluessel, Kennung, Zahlen (vor jedem SQL), Firma (fremd = 404 wie unbekannt), Reel, gesendet."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    if not _ABSCHNITT_MUSTER.fullmatch(abschnitt) or not _BILD_MUSTER.fullmatch(bild):
        raise HTTPException(404, MOTIV_UNBEKANNT)
    nr_abschnitt, nr_bild = int(abschnitt), int(bild)
    kopf = _pult_werk(a, _kopf(payload))
    if kopf.get("form") != "kurz":
        raise HTTPException(404, MOTIV_UNBEKANNT)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_motiv_neu({lit(a)}::uuid, {nr_abschnitt}, {nr_bild}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, BILD_NEU_ABGELEHNT)
    return {"ok": True}


@pult_router.post("/{aid}/stimme")
def pult_werk_stimme(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Stimme fuer das ganze Video (116): {mandant, von, name}; name null = wie Firma. Nur ein Name, den der
    Sprech-Rechner gemeldet hat. Aendert nur die Wahl; gesprochen wird erst beim naechsten Sprechen."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    name = _stimme_name(payload.get("name"))
    _pult_werk(a, mandant)                  # erst der Mandant, dann die Liste (K1)
    _stimme_gemeldet(name)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_werk_stimme_setzen({lit(a)}::uuid, {lit(name)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Stimme kann gerade nicht geändert werden")
    return {"ok": True}


@pult_router.post("/{aid}/szene/{nr}/stimme")
def pult_szene_stimme(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Stimme fuer eine Szene (116): {mandant, von, name}; name null = wie das Video. Der Stand der Szene bleibt,
    nichts wird geoeffnet oder gesprochen (die neue Stimme gilt beim naechsten Sprechen, z. B. mit Nur Ton neu)."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    name = _stimme_name(payload.get("name"))
    _pult_werk(a, mandant)                  # erst der Mandant, dann die Liste (K1)
    _stimme_gemeldet(name)
    sid = _szene_id(a, nr)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_stimme_setzen({lit(sid)}::uuid, {lit(name)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Die Stimme kann gerade nicht geändert werden")
    return {"ok": True}


@pult_router.post("/{aid}/szene/{nr}/text")
def pult_text_selbst(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Eigener Sprechtext des Inhabers (Migration 106): {mandant, von, text, fassung}. `fassung` ist die Fassung, die
    der Inhaber gesehen hat; hat sich die Szene inzwischen geaendert, lehnt die Datenbank ab (409)."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    text = _text(payload.get("text"), "text", SPRECHTEXT_MAX)
    fassung = _ganz(payload.get("fassung"), "fassung", 0, 100000)
    _reel_gesperrt(_pult_werk(a, mandant))
    sid = _szene_id(a, nr)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_szene_text_selbst({lit(sid)}::uuid, {lit(text)}, {int(fassung)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Der Text kann gerade nicht geändert werden")
    return {"ok": True}


@pult_router.post("/{aid}/aussprache")
def pult_aussprache_setzen(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Aussprache je Firma (Brief 6): {mandant, von, wort, sprechen} setzt oder ueberschreibt einen Eintrag der Liste
    der Firma dieses Auftrags. Gilt fuer alle Videos dieser Firma, nie fuer eine andere. Keine Datenbank-Schreibung."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wort, sprechen = payload.get("wort"), payload.get("sprechen")
    fehler = ton_dienst.aussprache_eintrag_fehler(wort, sprechen)
    if fehler:
        raise HTTPException(422, fehler)
    kopf = _pult_werk(a, mandant)
    return _aussprache_aendern(str(kopf.get("mandant") or ""), wort.strip(), sprechen.strip())


@pult_router.post("/{aid}/aussprache/entfernen")
def pult_aussprache_entfernen(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, wort}: Eintrag aus der Liste der Firma dieses Auftrags nehmen; gibt es ihn nicht, 409."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wort = payload.get("wort")
    fehler = ton_dienst.aussprache_wort_fehler(wort)
    if fehler:
        raise HTTPException(422, fehler)
    kopf = _pult_werk(a, mandant)
    return _aussprache_aendern(str(kopf.get("mandant") or ""), wort.strip(), None)


# ─── Pult: Selbstlauf (112) ──────────────────────────────────────────────
# Die Pruefseite sammelt Wuensche je Szene (Entwurf, loest nichts aus) und wendet sie mit "Verbessern" auf einmal
# an; "Ganz neu" beginnt ab der Gliederung; "An Sales" gibt die gesehene Fassung des Rohvideos weiter. Nach dem
# Senden ist das Video zu (GESENDET_SATZ). Eine Szene einzeln mit Wunsch neu setzen geht nur ueber Verbessern
# (Sperrfolge der Funktionen), darum gibt es dafuer keine eigene Route.


@pult_router.post("/{aid}/szene/{nr}/wunsch-entwurf")
def pult_wunsch_entwurf(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, text}: Wunsch-Entwurf der Szene speichern; leerer Text leert ihn."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    roh = payload.get("text")
    text = _text(roh, "text", WUNSCH_MAX, pflicht=not isinstance(roh, str)) or ""
    _reel_gesperrt(_pult_werk(a, mandant))
    sid = _szene_id(a, nr)
    zeile = _schreiben(lambda: f"SELECT marketing.video_szene_wunsch_entwurf({lit(sid)}::uuid, {lit(text)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Der Wunsch kann gerade nicht gespeichert werden")
    return {"ok": True}


ANDERER_WUNSCH_SATZ = ("In Szene {nr} ist inzwischen ein anderer Wunsch gespeichert. Sieh ihn dir an und drück dann "
                       "noch einmal „Verbessern“.")
BELEGT_SATZ = "Gerade wird an diesem Video gearbeitet. Bitte versuch es gleich noch einmal."
_NR_MUSTER = re.compile(r"[1-9][0-9]{0,8}")


class NichtVerbessert(HTTPException):
    """409 von pult_verbessern. antwort: die Antwort der Datenbank ({grund, szenen}), fuer die Seite im selben
    Prozess (daten.DatenFehler.antwort); ueber HTTP bleibt es beim Satz."""

    def __init__(self, satz: str, antwort: dict):
        super().__init__(409, satz)
        self.antwort = antwort


def _erwartet(wert: object) -> dict[str, str]:
    """{Szenennummer: Wunsch} aus dem Body; fehlt es, {}. Sonst 422. Zeilenenden und Rand vereinheitlicht die Datenbank
    auf beiden Seiten."""
    if wert is None:
        return {}
    if not isinstance(wert, dict) or not all(
            _NR_MUSTER.fullmatch(str(nr)) and isinstance(w, str) and len(w) <= WUNSCH_MAX and "\x00" not in w
            for nr, w in wert.items()):
        raise HTTPException(422, "erwartet muss je Szenennummer den Wunsch nennen")
    return {str(nr): w for nr, w in wert.items()}


@pult_router.post("/{aid}/verbessern")
def pult_verbessern(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, erwartet?}: alle Wunsch-Entwuerfe anwenden, danach beginnt eine neue Fassung ({szenen: n}).
    erwartet ({"nr": Wunsch}, "" fuer keinen): nur, wenn genau das gespeichert ist, sonst 409. Eine Szene, die darin
    fehlt, darf keinen Wunsch haben; ohne erwartet also keine. Verglichen wird in der Datenbank unter ihrer Sperre
    (video_verbessern_gesehen, 118). Ist das Video belegt, wartet sie bis zu 5 Sekunden, dann 409."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    erwartet = _erwartet(payload.get("erwartet"))
    _reel_gesperrt(_pult_werk(a, mandant))
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    # als JSON behaelt erwartet auf dem Weg zu psql seine Zeilenenden
    erg = _schreiben(lambda: f"SELECT marketing.video_verbessern_gesehen({lit(a)}::uuid, {_json(erwartet)}) AS e"
                     ).get("e")
    erg = erg if isinstance(erg, dict) else {}
    szenen = erg.get("szenen")
    if erg.get("grund") == "geaendert" and szenen:
        raise NichtVerbessert(ANDERER_WUNSCH_SATZ.format(nr=szenen[0]["nr"]), erg)
    if erg.get("grund") == "belegt":
        raise NichtVerbessert(BELEGT_SATZ, erg)
    if erg.get("grund") == "zu":
        raise HTTPException(409, BEENDET_SATZ)
    if erg.get("ok") is not True:
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return {"szenen": szenen if isinstance(szenen, int) and not isinstance(szenen, bool) else 0}


@pult_router.post("/{aid}/ganz-neu")
def pult_ganz_neu(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, wunsch}: ganz neu ab der Gliederung; der Wunsch ist Pflicht."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    wunsch = _text(payload.get("wunsch"), "wunsch", WUNSCH_MAX)
    _reel_gesperrt(_pult_werk(a, mandant))
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_ganz_neu({lit(a)}::uuid, {lit(wunsch)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Das Video kann gerade nicht neu begonnen werden")
    return {"ok": True}


@pult_router.post("/{aid}/an-sales")
def pult_an_sales(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, fassung}: das Rohvideo der gesehenen Fassung an Sales geben (werkbank -> erzeugt). Beim Reel
    nicht, solange ein Bild aussteht (_bild_kommt_reel); die lange Form wie bisher."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    fassung = _ganz(payload.get("fassung"), "fassung", 1, 100000)
    kopf = _pult_werk(a, mandant)
    if kopf.get("form") == "kurz":
        _an_sales_reel_pruefen(a)
    elif _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    zeile = _schreiben(lambda: f"SELECT marketing.video_an_sales({lit(a)}::uuid, {int(fassung)}) AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "Das Rohvideo ist nicht mehr aktuell. Bitte die Seite neu laden.")
    try:                                        # Abnahme der Fassungen (118): nur ein Vermerk, An Sales gilt schon
        _schreiben(lambda: f"SELECT marketing.video_abnahme_merken({lit(a)}::uuid) AS n")
    except Exception as e:
        log.warning("Abnahme nicht gemerkt (%s)", type(e.__context__ or e).__name__)
    return {"ok": True}


# ─── Vorgemerktes: aus dem Chat eintragen, auf der Seite anwenden (118) ──
# wuensche_eintragen und ton_vormerken ruft der Chat (api/chat_werkbank.py, Agenten-Schluessel): sie merken nur vor.
# Anwenden geht nur ueber die Pult-Route, mit der Marke dessen, was der Betreiber gesehen hat.

BEENDET_SATZ = "Dieses Video ist beendet und lässt sich nicht mehr ändern."
BISHER_SATZ = "Nicht eingetragen: Gespeichert ist ein anderer Text als angegeben. Zeig ihn ganz und frag, was weg soll."
ZU_LANG_SATZ = "Nicht eingetragen: Mit dem gespeicherten Wunsch zusammen wären es mehr als 2000 Zeichen."
LEER_SATZ = "Der Wunsch ist leer."
SZENE_SATZ = "Diese Szene gibt es in dem Video nicht: {nrn}."
TON_SATZ = "Nur Ton neu geht nur bei einer fertigen Szene ohne Fehler. Gerade nicht bei: {nrn}."
SZENEN_FORM_SATZ = "szenen muss eine Liste von Szenennummern sein."
_MIT_INHALT = {"bisher": BISHER_SATZ, "zu_lang": ZU_LANG_SATZ}     # 200: der Chat braucht den ganzen Inhalt dazu
_OHNE_INHALT = {"zu": (409, BEENDET_SATZ), "leer": (422, LEER_SATZ), "szene": (422, SZENE_SATZ),
                "nicht_fertig": (422, TON_SATZ)}


def _szenen_sql(wert: object) -> str:
    """Szenennummern als int[] fuer SQL, jede einmal; nur gepruefte ganze Zahlen (int der Datenbank)."""
    if not isinstance(wert, list) or not wert or not all(type(n) is int and 1 <= n < 2 ** 31 for n in wert):
        raise HTTPException(422, SZENEN_FORM_SATZ)
    return f"ARRAY[{', '.join(str(n) for n in sorted(set(wert)))}]::int[]"


def _ja_nein(wert: object, feld: str) -> bool:
    """Schalter aus einem Body; fehlt er, ist er aus."""
    if wert is not None and not isinstance(wert, bool):
        raise HTTPException(422, f"{feld} muss true oder false sein")
    return wert is True


def zeilen_lf(wert: object) -> object:
    """Zeilenenden als LF, wie Migration 118 sie vergleicht; was kein Text ist, bleibt. Vor `lit` noetig: Unter Windows
    macht der Weg zu psql aus CRLF ein CR CR LF, und die Datenbank laese zwei Umbrueche."""
    return wert.replace("\r\n", "\n").replace("\r", "\n") if isinstance(wert, str) else wert


def _vormerken(aid: str, mandant: str, aufruf: Callable[[], str], reel_gesperrt: bool = False) -> dict:
    """Eine Funktion aus 118 rufen; ihre Ablehnung (grund) wird zum Satz. reel_gesperrt: beim Reel 409 (Wuensche)."""
    kopf = _pult_werk(aid, mandant)
    if reel_gesperrt:
        _reel_gesperrt(kopf)
    if _gesendet(aid):
        raise HTTPException(409, GESENDET_SATZ)
    erg = _schreiben(lambda: f"SELECT {aufruf()} AS e").get("e")
    erg = erg if isinstance(erg, dict) else {}
    grund, szenen = erg.get("grund"), erg.get("szenen") or []
    if erg.get("ok") is True:
        return {"ok": True, "szenen": szenen}
    if grund in _MIT_INHALT:
        return {"ok": False, "grund": _MIT_INHALT[grund], "szenen": szenen}
    if grund not in _OHNE_INHALT:
        raise HTTPException(503, _NICHT_ERREICHBAR)
    code, satz = _OHNE_INHALT[grund]
    raise HTTPException(code, satz.format(nrn=", ".join(str(s["nr"]) for s in szenen)))


def wuensche_eintragen(aid: str, mandant: str, szenen: object, wunsch: object, ersetzen: object,
                       bisher: object) -> dict:
    """Wunsch-Entwurf fuer mehrere Szenen, alle oder keine; loest nichts aus. Ohne `ersetzen` kommt er als neue Zeile
    dazu, mit `ersetzen` nur, wenn `bisher` der gespeicherte Text ist (leerer Wunsch leert dann). `aid` ist eine
    gepruefte Kennung."""
    nrs, wunsch, bisher = _szenen_sql(szenen), zeilen_lf(wunsch), zeilen_lf(bisher)
    # wie pult_wunsch_entwurf: leer ist erlaubt (die Datenbank entscheidet), fehlend oder kein Text nicht
    neu = _text(wunsch, "wunsch", WUNSCH_MAX, pflicht=not isinstance(wunsch, str)) or ""
    weg = _ja_nein(ersetzen, "ersetzen")
    if bisher is not None and not isinstance(bisher, str):
        raise HTTPException(422, "bisher muss Text sein")
    return _vormerken(aid, mandant, lambda: f"marketing.video_wuensche_eintragen({lit(aid)}::uuid, {nrs}, {lit(neu)}, "
                                            f"{lit(weg)}, {lit(bisher)})", reel_gesperrt=True)


def ton_vormerken(aid: str, mandant: str, szenen: object, an: bool) -> dict:
    """"Nur Ton neu" fuer mehrere Szenen vormerken (`an`) oder zuruecknehmen, alle oder keine; loest nichts aus."""
    nrs = _szenen_sql(szenen)
    return _vormerken(aid, mandant,
                      lambda: f"marketing.video_ton_vormerken({lit(aid)}::uuid, {nrs}, {lit(bool(an))})")


@pult_router.get("/{aid}/vorgemerkt")
def pult_vorgemerkt(aid: str, mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    """Was das Ja ausloesen wuerde: {marke, gesendet, szenen: [{nr, kurz, wunsch, ton}], alle: [{nr, wunsch}]}."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, mandant)
    zeile = _lesen_einer(lambda: f"SELECT marketing.video_vorgemerkt({lit(a)}::uuid) AS v")
    if not zeile or not zeile.get("v"):
        raise HTTPException(404, "Der Auftrag hat noch kein Werk")
    v = zeile["v"]
    for s in [*(v.get("szenen") or []), *(v.get("alle") or [])]:
        s["wunsch"] = zeilen_lf(s.get("wunsch"))
    return v


@pult_router.post("/{aid}/vorgemerkt/anwenden")
def pult_vorgemerkt_anwenden(aid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, marke}: das Ja des Betreibers. Angewendet wird nur, was zu `marke` gehoert, sonst {ok: false,
    grund: geaendert | leer | belegt}. Ist das Video belegt, wartet die Datenbank bis zu 5 Sekunden."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    mandant = _kopf(payload)
    marke = _text(payload.get("marke"), "marke", 64)
    _pult_werk(a, mandant)
    if _gesendet(a):
        raise HTTPException(409, GESENDET_SATZ)
    erg = _schreiben(lambda: f"SELECT marketing.video_vorgemerkt_anwenden({lit(a)}::uuid, {lit(marke)}) AS e").get("e")
    erg = erg if isinstance(erg, dict) else {}
    if erg.get("ok") is True:
        return {"ok": True, "szenen": erg.get("szenen")}
    if erg.get("grund") in ("geaendert", "leer", "belegt"):
        return {"ok": False, "grund": erg["grund"]}
    if erg.get("grund") == "zu":
        raise HTTPException(409, BEENDET_SATZ)
    raise HTTPException(503, _NICHT_ERREICHBAR)


# ─── Pult: Higgsfield-Uebergaenge (102) ──────────────────────────────────
# Freigabe je Clip, nur hier: der Weg ist fest 'seite' (Rowboat kann kein aenderbares Feld zeigen; die Datenbank
# lehnt jeden anderen Weg ab). Der Mensch sieht Bilder, Preis und Auftragstext und kann den Text aendern.


@pult_router.get("/{aid}/hf")
def pult_hf(aid: str, mandant: str = Query(...), x_pult_key: str | None = Header(None)):
    """{clips: [...], credits, bestellt, vorbereitung: [nach_nr, ...]} fuer die Szenenseite."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, mandant)
    zeile = _lesen_einer(lambda: f"SELECT marketing.video_hf_liste({lit(a)}::uuid) AS l")
    liste = zeile.get("l") if zeile else None
    return liste if isinstance(liste, dict) else {"clips": [], "credits": 0, "bestellt": 0, "vorbereitung": []}


@pult_router.post("/hf/{hid}/urteil")
def pult_hf_urteil(hid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """{mandant, von, urteil: erzeugen|verwerfen, prompt, preis_gesehen}. `erzeugen` braucht den Auftragstext (so,
    wie er an Higgsfield gehen soll) und den Preis, den der Mensch gesehen hat."""
    _schluessel(x_pult_key)
    h = _uuid_oder_404(hid)
    mandant = _kopf(payload)
    von = _text(payload.get("von"), "von", 60)
    urteil = _auswahl(payload.get("urteil"), ("erzeugen", "verwerfen"), "urteil")
    prompt, preis = "NULL", "NULL"
    if urteil == "erzeugen":
        prompt = lit(_hf_prompt(payload.get("prompt")))
        preis = f"{_hf_preis(payload.get('preis_gesehen'), 'preis_gesehen')}::numeric"
    _hf_clip(h, mandant)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_hf_entscheiden({lit(h)}::uuid, {lit(urteil)}, {prompt}, {preis}, {lit(von)}, 'seite') AS e")
    erg = zeile.get("e")
    if not isinstance(erg, dict) or erg.get("ok") is not True:
        grund = erg.get("grund") if isinstance(erg, dict) else None
        raise HTTPException(409, HF_GRUENDE.get(grund, HF_GRUENDE["stand"]))
    return erg


@pult_router.post("/hf/{hid}/nochmal")
def pult_hf_nochmal(hid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """"Nochmal mit Änderung": ein neuer Vorschlag mit dem neuen Text. Bestellt wird erst nach einem neuen Klick."""
    _schluessel(x_pult_key)
    h = _uuid_oder_404(hid)
    mandant = _kopf(payload)
    von = _text(payload.get("von"), "von", 60)
    prompt = _hf_prompt(payload.get("prompt"))
    _hf_clip(h, mandant)
    zeile = _schreiben(lambda:
        f"SELECT marketing.video_hf_nochmal({lit(h)}::uuid, {lit(prompt)}, {lit(von)}, 'seite') AS id")
    if not zeile.get("id"):
        raise HTTPException(409, "An dieser Stelle kann gerade kein neuer Vorschlag entstehen")
    return {"id": str(zeile["id"])}


@pult_router.post("/{aid}/hf/{nr}/ohne")
def pult_hf_ohne(aid: str, nr: int, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """"Ohne Übergang weiter" fuer eine Stelle, an der noch kein Vorschlag steht: dort bleibt ein normaler Schnitt."""
    _schluessel(x_pult_key)
    a = _uuid_oder_404(aid)
    _pult_werk(a, _kopf(payload))
    zeile = _schreiben(lambda: f"SELECT marketing.video_hf_ohne({lit(a)}::uuid, {int(nr)}, 'seite') AS ok")
    if not _bool(zeile):
        raise HTTPException(409, "An dieser Stelle gibt es gerade nichts zu überspringen")
    return {"ok": True}

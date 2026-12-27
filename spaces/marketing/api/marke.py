"""Marken-Routen (sales-claw Spec 2026-10-07-marke-per-chat-design.md §3-§4, Migration 064).
  /api/pult/marke...                    Sales-Oberflaeche (X-Pult-Key, pult._schluessel)
  /api/pult/inhalte/{iid}/marke_hinweis_aus
  /api/marke/arbeiter/*                 Marken-Arbeiter am PC (X-Bild-Key, bilder._bild_schluessel)
  /api/pult/video-setup/*, /api/marke/arbeiter/video-setup/*   aus video_setup.py, hier eingehaengt (Ende der Datei)
Die Regeln (ein laufender Auftrag je Firma, Vorschlag offen/ersetzt, Spiegel ins Standard-Layout)
stehen in den DB-Funktionen aus 064; hier nur Formen, Bildpruefung (Pillow), Dateiablage und
Weitergabe. Schreiben laeuft ueber die DB-Funktionen (nie eigene Tabellen-Updates)."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import re
import tempfile

from fastapi import APIRouter, Body, Header, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api import medien_mandant, medienablage, unterlagen_ablage
from spaces.marketing.api.bilder import _auftrag_id, _bild_schluessel, _im_ordner, _ordner
from spaces.marketing.api.chat import (_ARBEITER_DATEI, ANHAENGE_MAX, SPUR_KOERPER_MAX, _dateityp, _json_gekappt,
                                       _medien_ausliefern, _nachricht_und_kontext, spur_pruefen)
from spaces.marketing.api.gestaltung import quellen
from spaces.marketing.api.medien_mandant import _mandant_pflicht, ist_fremd, sicht
from spaces.marketing.api.pult import (_NICHT_ERREICHBAR, _auswahl, _bild_basis, _bloecke_html, _lesen,
                                       _lesen_einer, _schluessel, _schreiben, _uuid_oder_404,
                                       _vorlage_fuellen, lit)
from spaces.marketing.claw import einrichtung, marken_prompt, markenprofil, schriften, skills, video_steuerung
from spaces.marketing.claw.stimmen import stimmen_liste
from spaces.zugang import einlass

log = logging.getLogger(__name__)
pult_router = APIRouter(prefix="/api/pult")
arbeiter_router = APIRouter(prefix="/api/marke/arbeiter")

FRIST = "5 minutes"
LOGO_MAX = 2 * 1024 * 1024
LOGO_PIXEL_MAX = 25_000_000
SPIEGEL_KOERPER_MAX = 400 * 1024          # Logo <= 140 KB als data-URL, Rest klein
ABSCHNITTE = markenprofil.ABSCHNITT_REIHENFOLGE
FORMULAR_GRENZEN = {"akzent": 20, "zweitfarbe": 20, "grund": 20, "text": 20, "schrift_anzeige": 40,
                    "schrift_text": 40, "webseite": 300}
FORMULAR_OPTIONAL = {"stimme": 40}         # nur geprueft/uebernommen, wenn das Formular das Feld sendet ("" = entfernen)
ABSCHNITT_FORM_MAX = 8000
SPIEGEL_SCHLUESSEL = ("akzent", "flaeche", "logo", "logo_dunkel", "schriften")
PROFIL_WERTE = ("akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text", "stimme", "webseite",
                *video_steuerung.MARKE_SCHLUESSEL)
PROFIL_WERT_MAX = 300
PROFIL_MAX = 60 * 1024                    # die DB nimmt hoechstens 64 KB (jsonb-Text, 066)
ARBEITER_ARTEN = ("chat", "uebernehmen", "bearbeitung", "wissen")
_PNG, _JPEG = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"
_LOGO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.(png|jpe?g)")
MUSTER_MAX = {"betreff": 200, "ueberschrift": 200, "absatz": 1000}
MUSTER_VORLAGE = "studio"
# Textplaetze der Vorlage studio (Ueberschrift und Absatz des Heldenblocks)
_MUSTER_BLOECKE = {"ueberschrift": "held_titel", "absatz": "held_text"}
VORLAGE_FEHLT = "Die Vorlage studio ist nicht verfügbar"
RUNDEN_STANDARD, RUNDEN_ALLE = 10, 100
QUELLEN_MAX, QUELLE_TITEL_MAX, QUELLE_URL_MAX = 12, 120, 500
QUELLEN_ARTEN = ("gelesen", "websuche")
DIREKT_VON = "Agent (direkt)"
BEFEHLE_CHAT = "marke"                    # Skills mit metadata.vibemind.chats ["marke"] sind hier Befehle
PFLICHT_SCHLUESSEL = ("impressum", "abmelde_hinweis", "vermittlerangaben")
STAND_SCHLUESSEL = ("uebersprungen", "vermittler")
UEBERSPRINGBAR = (1, 3, 4, 5, 6)          # Schritt 2 (Pflichtangaben) und 7 (Bestaetigung) nie
# Logo-Felder eines Vorschlags: eine Logo-Aenderung steht nie in der Aenderungsliste (marken_prompt.wirksam)
LOGO_SCHLUESSEL = ("logo", "logo_bearbeiten", *marken_prompt.WERKZEUG_FELDER)
_QUELLE_URL = re.compile(r"https?://")
# Zugangsdaten ('@' zwischen :// und dem ersten /, ? oder #) und Leer-/Steuerzeichen irgendwo in der url;
# dieselben Zeichen wie marketing._marke_quellen_pruefen (078).
_QUELLE_ZUGANG = re.compile(r"https?://[^/?#]*@")
_QUELLE_ZEICHEN = re.compile(r"[\s\x00-\x1f\x7f-\x9f\u00a0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]")


def _vorschlag_id(wert: str) -> str:
    try:
        return _uuid_oder_404(wert)
    except HTTPException:
        raise HTTPException(404, "Unbekannter Vorschlag")


def _video_wert_ok(schluessel: str, wert: object) -> bool:
    """Ein Wert der Marke.md: Video-Vorgaben nur mit einem erlaubten Wert; alles andere prueft der Aufrufer."""
    return (schluessel not in video_steuerung.MARKE_SCHLUESSEL
            or video_steuerung.marke_wert_gueltig(schluessel, wert))


def _profil_lesen(roh) -> dict | None:
    """marken_spiegel.profil -> {werte, abschnitte} (nur Text-Werte, Video-Vorgaben nur mit erlaubtem Wert) oder
    None, wenn nichts Brauchbares."""
    if not isinstance(roh, dict) or not isinstance(roh.get("werte"), dict) or not isinstance(roh.get("abschnitte"), dict):
        return None
    return {"werte": {k: v for k, v in roh["werte"].items()
                      if k in PROFIL_WERTE and isinstance(v, str) and _video_wert_ok(k, v)},
            "abschnitte": {k: v for k, v in roh["abschnitte"].items() if k in ABSCHNITTE and isinstance(v, str)}}


def _profil_pruefen(roh) -> dict:
    """Form des vom PC gemeldeten Profils (Ruling R8): nur Werte ohne Logos/data-URLs, nur die sieben Abschnitte."""
    if not isinstance(roh, dict) or set(roh) != {"werte", "abschnitte"}:
        raise HTTPException(422, "profil braucht genau werte und abschnitte")
    werte, ab = roh["werte"], roh["abschnitte"]
    if not isinstance(werte, dict) or set(werte) - set(PROFIL_WERTE) or not all(
            isinstance(v, str) and len(v) <= PROFIL_WERT_MAX and not v.lstrip().lower().startswith("data:")
            for v in werte.values()):
        raise HTTPException(422, "profil.werte kennt nur Farben, Schriften, stimme, webseite und Video-Vorgaben als "
                                 "kurzen Text")
    if not all(_video_wert_ok(k, v) for k, v in werte.items()):
        raise HTTPException(422, "profil.werte enthält eine Video-Vorgabe mit unbekanntem Wert")
    if not isinstance(ab, dict) or set(ab) - set(ABSCHNITTE) or not all(isinstance(v, str) for v in ab.values()):
        raise HTTPException(422, "profil.abschnitte kennt nur die sieben Abschnitte des Profils als Text")
    profil = {"werte": werte, "abschnitte": ab}
    if len(json.dumps(profil, ensure_ascii=False).encode("utf-8")) > PROFIL_MAX:
        raise HTTPException(422, "profil zu groß")
    return profil


def _von(payload: dict) -> str:
    von = payload.get("von")
    if not isinstance(von, str) or not von.strip() or len(von) > 200:
        raise HTTPException(422, "von fehlt")
    return von.strip()


def quellen_pruefen(roh: object) -> list[dict]:
    """Quellen einer Chat-Runde; dieselben Grenzen wie marketing._marke_quellen_pruefen (078): Liste mit
    hoechstens 12 Eintraegen, je genau {titel, url, art}; titel Text mit Inhalt <= 120, url <= 500 und
    http(s):// ohne Zugangsdaten und ohne Leer-/Steuerzeichen, art gelesen|websuche. Sonst 422 (nichts erreicht
    die DB)."""
    if not isinstance(roh, list) or len(roh) > QUELLEN_MAX:
        raise HTTPException(422, f"quellen muss eine Liste mit höchstens {QUELLEN_MAX} Einträgen sein")
    for q in roh:
        if not isinstance(q, dict) or set(q) != {"titel", "url", "art"}:
            raise HTTPException(422, "Jede Quelle hat genau titel, url und art")
        titel, url, art = q["titel"], q["url"], q["art"]
        if not isinstance(titel, str) or not titel.strip() or len(titel) > QUELLE_TITEL_MAX:
            raise HTTPException(422, f"titel muss Text mit höchstens {QUELLE_TITEL_MAX} Zeichen sein")
        if not isinstance(url, str) or len(url) > QUELLE_URL_MAX or not _QUELLE_URL.match(url):
            raise HTTPException(422, f"url muss mit http:// oder https:// beginnen ({QUELLE_URL_MAX} Zeichen)")
        if _QUELLE_ZUGANG.match(url) or _QUELLE_ZEICHEN.search(url):
            raise HTTPException(422, "url ohne Zugangsdaten und ohne Leer- oder Steuerzeichen")
        if not isinstance(art, str) or art not in QUELLEN_ARTEN:
            raise HTTPException(422, "art ist gelesen oder websuche")
    return roh


def _aenderung(z: dict, juengster: str | None, rueckgaengig: set[str] = frozenset()) -> dict | None:
    """Aenderungskarte einer Runde aus dem Join auf marken_vorschlaege (E9); None ohne Vorschlag."""
    vid = z.pop("vid", None)
    status, direkt, liste = z.pop("v_status", None), z.pop("v_direkt", None), z.pop("v_aenderungen", None)
    logo = z.pop("v_logo", None)
    if not vid:
        return None
    vid = str(vid)
    liste = liste if isinstance(liste, list) else []
    return {"vid": vid, "status": status, "direkt": direkt is True, "aenderungen": liste,
            "rueckgaengig_moeglich": bool(direkt is True and status == "angenommen" and vid == juengster
                                          and _nur_abschnitte(liste) and logo is not True),
            "rueckgaengig_gemacht": vid in rueckgaengig}


def _nur_abschnitte(liste: list) -> bool:
    """Rueckgaengig (078/086) setzt nur Abschnittstexte zurueck: die Liste ist nicht leer und kein Eintrag ist
    ein Wert (Farbe, Schrift, Stimme, Webseite - seit 086 waehrend der Einrichtung direkt uebernommen - oder eine
    Video-Vorgabe, die nie direkt gilt)."""
    return bool(liste) and all(isinstance(a, dict) and isinstance(a.get("feld"), str)
                               and a["feld"] not in marken_prompt.AENDERUNG_WERTE for a in liste)


def _rueckgaengig_gemachte(m: str, vids: list[str]) -> set[str]:
    """Die Vorschlaege unter `vids`, zu denen die Firma einen ANGENOMMENEN Gegenvorschlag hat (078:
    vorschlag.rueckgaengig_von); ein offener, verworfener oder ersetzter macht nichts rueckgaengig.
    Eine Abfrage fuer alle; ohne vids keine."""
    if not vids:
        return set()
    zeilen = _lesen(lambda:
        "SELECT DISTINCT vorschlag->>'rueckgaengig_von' AS von FROM marketing.marken_vorschlaege "
        f"WHERE mandant = {lit(m)} AND status = 'angenommen' "
        f"AND vorschlag->>'rueckgaengig_von' IN ({', '.join(lit(v) for v in vids)})")
    return {str(z["von"]) for z in zeilen if isinstance(z, dict) and z.get("von")}


def _ist_rueckgaengig(vorschlag: object) -> bool:
    """Gegenvorschlag eines Rueckgaengig (078): vorschlag->>'rueckgaengig_von' ist gesetzt."""
    if not isinstance(vorschlag, dict):
        return False
    von = vorschlag.get("rueckgaengig_von")
    return von is not None and str(von) != ""


def _juengster_angenommener(m: str) -> str | None:
    """Wie 078 (E7.2): der angenommene Vorschlag der Firma mit dem juengsten erstellt_am; teilen sich zwei
    das Maximum, ist keiner der juengste (Rueckgaengig waere dort fail-closed abgewiesen)."""
    zeilen = _lesen(lambda:
        "SELECT id, erstellt_am::text AS erstellt_am FROM marketing.marken_vorschlaege "
        f"WHERE mandant = {lit(m)} AND status = 'angenommen' ORDER BY erstellt_am DESC LIMIT 2")
    if not zeilen or not isinstance(zeilen[0], dict):
        return None
    if len(zeilen) > 1 and isinstance(zeilen[1], dict) and zeilen[1].get("erstellt_am") == zeilen[0].get("erstellt_am"):
        return None
    return str(zeilen[0]["id"])


# ─── Pult ───────────────────────────────────────────────────────────────


_AUSSEHEN_FARBE = re.compile(r"^#[0-9a-fA-F]{6}$")
_AUSSEHEN_LOGO = re.compile(r"^data:image/(png|jpeg);base64,[A-Za-z0-9+/=]+$")


def _aussehen_schluessel(x_pult_key: str | None, x_aussehen_key: str | None) -> None:
    """Pult-Schluessel ODER der schmale Aussehen-Schluessel (MARKETING_AUSSEHEN_KEY): Ivans Laden bekommt nur
    diesen - der Pult-Schluessel oeffnet die Marketingdaten aller Firmen (C4, User-Entscheid 19.10.)."""
    erwartet = os.environ.get("MARKETING_AUSSEHEN_KEY", "").strip()
    kandidat = (x_aussehen_key or "").strip()
    if erwartet and kandidat and hmac.compare_digest(kandidat.encode("utf-8", errors="replace"),
                                                     erwartet.encode("utf-8", errors="replace")):
        return
    _schluessel(x_pult_key)


@pult_router.get("/marke/aussehen")
def marke_aussehen(mandant: str | None = None, x_pult_key: str | None = Header(None),
                   x_aussehen_key: str | None = Header(None)):
    """Aussehen der Laden-Oberflaeche (Paket C4, 19.10.2026): Name, Farben, Schriften und Logo der Firma - nur
    lesend und schlank, die sales-ui fragt es je Prozess alle paar Minuten. Ungueltiges ist None (die Oberflaeche
    bleibt dort beim VibeMind-Aussehen)."""
    _aussehen_schluessel(x_pult_key, x_aussehen_key)
    m = _mandant_pflicht(mandant)
    z = _lesen_einer(lambda:
        "SELECT m.name, s.profil->'werte' AS werte, "
        "l.gestalt->>'logo' AS logo, l.gestalt->>'logo_dunkel' AS logo_dunkel "
        "FROM marketing.mandanten m LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id "
        "LEFT JOIN marketing.layout_vorlagen l ON l.mandant = m.id AND l.standard "
        "AND l.inhaltsart = 'newsletter' AND l.art = 'layout' "
        f"WHERE m.id = {lit(m)}")
    if not z:
        raise HTTPException(404, "Unbekannter Mandant")
    werte = z.get("werte") if isinstance(z.get("werte"), dict) else {}

    def farbe(k: str):
        v = werte.get(k)
        return v if isinstance(v, str) and _AUSSEHEN_FARBE.match(v) else None

    def schrift(k: str):
        v = werte.get(k)
        return v if isinstance(v, str) and v in schriften.REGISTER else None
    def logo(k: str):
        v = z.get(k)
        return v if isinstance(v, str) and _AUSSEHEN_LOGO.match(v) else None
    return {"name": str(z.get("name") or m), "akzent": farbe("akzent"), "zweitfarbe": farbe("zweitfarbe"),
            "grund": farbe("grund"), "text": farbe("text"), "schrift_anzeige": schrift("schrift_anzeige"),
            "schrift_text": schrift("schrift_text"),
            "logo": logo("logo"), "logo_dunkel": logo("logo_dunkel")}


# Gemeinsame Herleitung von Markenseite (marke_stand) und Liste aller Marken (marken_uebersicht), 09.12.: der Stand
# "x von y" muss auf beiden Seiten dieselbe Zahl ergeben. Spiegel = Gestalt des Standard-Layouts, Rueckfall-Profil
# = zuletzt angenommener und fertig uebernommener ganzer Vorschlag, Logo = gueltiges Bild im Spiegel.
GESTALT_SQL = ("(SELECT l.gestalt FROM marketing.layout_vorlagen l WHERE l.mandant = m.id AND l.standard "
               "AND l.inhaltsart = 'newsletter' AND l.art = 'layout') AS gestalt")
SPIEGEL_LOGOS = ("logo", "logo_dunkel")
LOGO_BASE64_MAX = 210_000
_SPIEGEL_LOGO = re.compile(rf"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=]{{1,{LOGO_BASE64_MAX}}}")


def _angenommen_sql(mandant: str) -> str:
    """Das zuletzt uebernommene Profil (Rowboat-Text selbst liefert die API nicht): Abschnitte + Werte. Nur ein
    Vorschlag, dessen Uebernahme fertig ist - solange sie laeuft, steht er noch nicht in Rowboat. Ein Gegenvorschlag
    (Rueckgaengig, 078) nennt nur einzelne Abschnitte - kein ganzes Profil, also nie. `mandant` ist ein SQL-Ausdruck
    (lit(m) oder m.id)."""
    return ("SELECT v.vorschlag FROM marketing.marken_vorschlaege v "
            f"WHERE v.mandant = {mandant} AND v.status = 'angenommen' AND v.vorschlag->>'rueckgaengig_von' IS NULL "
            "AND v.vorschlag ? 'abschnitte' "      # 091: ein Vorschlag nur mit Pflichtangaben ist kein Profil
            "AND EXISTS (SELECT 1 FROM "
            "marketing.marken_auftraege a WHERE a.vorschlag = v.id AND a.art = 'uebernehmen' AND a.status = 'fertig') "
            "ORDER BY v.entschieden_am DESC LIMIT 1")


def _aktuell(ang_v) -> dict | None:
    """Rueckfall-Profil {abschnitte, werte} aus dem angenommenen Vorschlag (oder None)."""
    if not isinstance(ang_v, dict):
        return None
    return {"abschnitte": ang_v.get("abschnitte") if isinstance(ang_v.get("abschnitte"), dict) else {},
            "werte": {k: x for k, x in ang_v.items() if k not in ("abschnitte", "mustertext", "pflichtteil")}}


def spiegel_gestalt(roh) -> dict:
    """Die Spiegel-Felder der Gestalt (SPIEGEL_SCHLUESSEL), wie marke_stand sie unter spiegel.gestalt liefert."""
    gestalt = roh if isinstance(roh, dict) else {}
    return {k: gestalt[k] for k in SPIEGEL_SCHLUESSEL if k in gestalt}


def logo_gueltig(wert) -> bool:
    """Ein Logo, das die Markenseite zeigt: PNG oder JPEG als data:-URL in der Groessengrenze."""
    return isinstance(wert, str) and _SPIEGEL_LOGO.fullmatch(wert) is not None


def spiegel_hat_logo(gestalt) -> bool:
    """Die eine Logo-Regel fuer den Stand der Markenseite und der Liste: ein gueltiges Logo im Spiegel."""
    g = gestalt if isinstance(gestalt, dict) else {}
    return any(logo_gueltig(g.get(s)) for s in SPIEGEL_LOGOS)


def spiegel_ohne_logo(gestalt) -> dict:
    """Was der Stand aus dem Spiegel liest, ohne Bilddaten (fuer die Liste): Farben und Schriften als kurzer Text."""
    g = gestalt if isinstance(gestalt, dict) else {}
    aus = {k: g[k] for k in ("akzent", "flaeche") if isinstance(g.get(k), str)}
    if isinstance(g.get("schriften"), dict):
        aus["schriften"] = {k: v for k, v in g["schriften"].items() if k in ("anzeige", "text") and isinstance(v, str)}
    return aus


@pult_router.get("/marke")
def marke_stand(mandant: str | None = None, alle: bool = False, x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    _schreiben(lambda: f"SELECT marketing._marke_aufraeumen({lit(m)}) IS NULL AS ok")
    kopf = _lesen_einer(lambda:
        "SELECT m.name, m.einrichtung, m.einrichtung_stand, m.pflichtteil, "
        "s.stand, s.gespiegelt_am::text AS gespiegelt_am, s.fehler, s.hinweise, s.profil, "
        f"{GESTALT_SQL} "
        "FROM marketing.mandanten m LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id "
        f"WHERE m.id = {lit(m)}")
    if not kopf:
        raise HTTPException(404, "Unbekannter Mandant")
    gestalt = kopf.get("gestalt") if isinstance(kopf.get("gestalt"), dict) else {}
    grenze = RUNDEN_ALLE if alle else RUNDEN_STANDARD
    auftraege = _lesen(lambda:
        "SELECT * FROM (SELECT a.id, a.nachricht, a.antwort, a.status, a.hinweise, a.vorschlag, "
        "coalesce(a.denken, '') AS denken, coalesce(a.schritte, '[]'::jsonb) AS schritte, "
        "coalesce(a.quellen, '[]'::jsonb) AS quellen, a.art, "
        "v.id AS vid, v.status AS v_status, v.vorschlag->'direkt' AS v_direkt, "
        "v.vorschlag->'aenderungen' AS v_aenderungen, "
        f"jsonb_strip_nulls(v.vorschlag) ?| ARRAY[{', '.join(lit(k) for k in LOGO_SCHLUESSEL)}] AS v_logo, "
        "a.erstellt_am::text AS erstellt_am, a.erstellt_am AS sortiert_am FROM marketing.marken_auftraege a "
        "LEFT JOIN marketing.marken_vorschlaege v ON v.id = a.vorschlag "
        f"WHERE a.mandant = {lit(m)} AND a.art IN ('chat', 'bearbeitung') "
        f"ORDER BY a.erstellt_am DESC LIMIT {grenze}) q ORDER BY sortiert_am")
    offen = _lesen(lambda:
        "SELECT art, erstellt_am::text AS erstellt_am FROM marketing.marken_auftraege "
        f"WHERE mandant = {lit(m)} AND status IN ('offen', 'in_arbeit') ORDER BY erstellt_am")
    arten = {z.get("art") for z in offen if isinstance(z, dict)}
    # Alter des Uebernahme-Auftrags (aeltester offener): die Oberflaeche sagt nach 60 s "sobald der PC laeuft".
    seit = next((z.get("erstellt_am") for z in offen
                 if isinstance(z, dict) and z.get("art") == "uebernehmen"), None)
    v = _lesen_einer(lambda:
        "SELECT id, vorschlag, erstellt_am::text AS erstellt_am FROM marketing.marken_vorschlaege "
        f"WHERE mandant = {lit(m)} AND status = 'offen'")
    ang = _lesen_einer(lambda: _angenommen_sql(lit(m)))
    aktuell = _aktuell(ang.get("vorschlag") if isinstance(ang, dict) else None)
    # Ergebnis der letzten abgeschlossenen Uebernahme: ein Fehlschlag hat sonst keinen Ort auf der Seite (I6)
    letzte = _lesen_einer(lambda:
        "SELECT status, antwort, hinweise, coalesce(schritte, '[]'::jsonb) AS schritte, "
        "geaendert_am::text AS geaendert_am FROM marketing.marken_auftraege "
        f"WHERE mandant = {lit(m)} AND art = 'uebernehmen' AND status IN ('fertig', 'fehler') "
        "ORDER BY geaendert_am DESC LIMIT 1")
    laufend = _lesen_einer(lambda:
        "SELECT art, coalesce(denken, '') AS denken, coalesce(schritte, '[]'::jsonb) AS schritte "
        f"FROM marketing.marken_auftraege WHERE mandant = {lit(m)} AND status = 'in_arbeit' "
        "AND art IN ('chat', 'bearbeitung', 'uebernehmen') "
        "ORDER BY geaendert_am DESC LIMIT 1")
    # Der laufende Wissens-Lauf vor einem wartenden (sonst verdeckte ein neuerer wartender sein Ergebnis),
    # sonst der neueste abgeschlossene; ersetzte zaehlen nie.
    wissen = _lesen_einer(lambda:
        "SELECT status, antwort, hinweise, coalesce(denken, '') AS denken, "
        "coalesce(schritte, '[]'::jsonb) AS schritte, geaendert_am::text AS geaendert_am "
        f"FROM marketing.marken_auftraege WHERE mandant = {lit(m)} AND art = 'wissen' "
        "AND NOT (status = 'fertig' AND antwort = 'Ersetzt durch einen neueren Wissens-Lauf.') "
        "ORDER BY CASE status WHEN 'in_arbeit' THEN 0 WHEN 'offen' THEN 1 ELSE 2 END, erstellt_am DESC LIMIT 1")
    hinweise = kopf.get("hinweise") if isinstance(kopf.get("hinweise"), list) else []
    # Formular-Vorbefuellung (Ruling R8): das echte Profil der Marke.md, vom PC gemeldet; ohne Meldung der
    # zuletzt uebernommene Vorschlag wie bisher.
    profil = _profil_lesen(kopf.get("profil")) or aktuell
    gesamt = _lesen_einer(lambda:
        "SELECT count(*) AS n FROM marketing.marken_auftraege "
        f"WHERE mandant = {lit(m)} AND art IN ('chat', 'bearbeitung')")
    juengster = _juengster_angenommener(m)
    rueckgaengig = _rueckgaengig_gemachte(m, sorted({str(z["vid"]) for z in auftraege
                                                     if isinstance(z, dict) and z.get("vid")}))
    for z in auftraege:
        z.pop("sortiert_am", None)
        if not isinstance(z.get("quellen"), list):
            z["quellen"] = []
        z["aenderung"] = _aenderung(z, juengster, rueckgaengig)
    # Einrichtung neuer Marken (086): Stand je Schritt nur, solange sie laeuft; Pflichtangaben seit 091 immer
    e_status = kopf.get("einrichtung") if kopf.get("einrichtung") in ("laeuft", "abgebrochen") else None
    pflichtteil = kopf.get("pflichtteil") if isinstance(kopf.get("pflichtteil"), dict) else {}
    e_stand = (einrichtung.stand(str(kopf.get("name") or ""), _profil_lesen(kopf.get("profil")),
                                 bool(gestalt.get("logo")), pflichtteil, kopf.get("einrichtung_stand") or {})
               if e_status == "laeuft" else None)
    vermittler = _dict_oder_leer(kopf.get("einrichtung_stand")).get("vermittler") if e_status == "laeuft" else None
    return {"mandant": m, "name": kopf.get("name"),
            "spiegel": {"gestalt": spiegel_gestalt(gestalt),
                        "stand": kopf.get("stand") or "", "gespiegelt_am": kopf.get("gespiegelt_am"),
                        "fehler": kopf.get("fehler")},
            "profil_hinweise": [str(h) for h in hinweise],
            "auftraege": auftraege, "laeuft": bool(arten & {"chat", "bearbeitung"}),
            "vorschlag": ({"id": str(v["id"]), "vorschlag": v.get("vorschlag"), "erstellt_am": v.get("erstellt_am"),
                           "ist_rueckgaengig": _ist_rueckgaengig(v.get("vorschlag"))} if v else None),
            "uebernahme": "laeuft" if "uebernehmen" in arten else None,
            "uebernahme_seit": seit if "uebernehmen" in arten else None, "aktuell": aktuell, "profil": profil,
            "letzte_uebernahme": letzte or None, "laufend": laufend or None, "wissen": wissen or None,
            "abschnitt_namen": list(ABSCHNITTE),
            "runden_gesamt": int((gesamt or {}).get("n") or len(auftraege)),
            "faehigkeiten": {"kann": list(marken_prompt.FAEHIGKEITEN), "nicht": list(marken_prompt.GRENZEN)},
            "befehle": _befehle_liste(), "einrichtung": e_status, "einrichtung_stand": e_stand,
            "pflichtteil": pflichtteil,
            "einrichtung_vermittler": vermittler if isinstance(vermittler, bool) else None}


def _dict_oder_leer(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def _befehle_liste() -> list[dict]:
    """Befehle des Marken-Chats; eine kaputte Skill-Datei leert nur die Liste, die Seite laedt trotzdem."""
    try:
        return [{"befehl": f"/{s.befehl}", "beschreibung": s.beschreibung} for s in skills.befehle(BEFEHLE_CHAT)]
    except skills.SkillFehler as e:
        log.warning("Befehle des Marken-Chats nicht lesbar: %s", e)
        return []


def _befehl_fehler() -> HTTPException:
    verfuegbar = ", ".join(f"{b['befehl']} – {b['beschreibung']}" for b in _befehle_liste()) or "keine"
    return HTTPException(400, f"Unbekannter Befehl. Verfügbar: {verfuegbar}")


ASSISTENT_ARBEITET = "Der Assistent arbeitet gerade"     # Satz der Datenbank (pult_marke_anlegen)
KENNUNG_UNGUELTIG = "Ungültige Kennung"                  # derselbe Satz wie die Datenbank (114)


def _kennung(wert: object) -> str | None:
    """Vorgegebene Kennung einer neuen Marke (114): None = keine, sonst ein gueltiger Kurzname einer Marke
    (einlass.marke_kurzname_ok); ungueltig -> ValueError."""
    if wert is None:
        return None
    if not (isinstance(wert, str) and einlass.marke_kurzname_ok(wert)):
        raise ValueError(KENNUNG_UNGUELTIG)
    return wert


def _einrichten(name: str, von: str, kennung: str | None = None) -> dict:
    """Einrichtung anlegen oder fortsetzen (086); die Datenbank prueft den Namen (422). Ohne Kennung vergibt sie
    die Kennung aus dem Namen, mit Kennung nimmt sie genau diese (114, Form mit drei Argumenten).
    -> {"id", "name", "fortgesetzt"}"""
    mit = f", {lit(kennung)}" if kennung is not None else ""
    zeile = _schreiben(lambda: f"SELECT marketing.pult_mandant_einrichten({lit(name)}, {lit(von)}{mit}) AS e")
    e = zeile.get("e")
    if not (isinstance(e, dict) and isinstance(e.get("id"), str)):
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    return {"id": e["id"], "name": e.get("name") or name, "fortgesetzt": e.get("fortgesetzt") is True}


def _start_nachricht(name: str, webseite: str | None) -> str:
    """Erste Nachricht einer Einrichtung; der Arbeiter erkennt die Runde an einrichtung.START_NACHRICHT."""
    return f"{einrichtung.START_NACHRICHT} {name}" + (f"{einrichtung.START_WEBSEITE}{webseite}" if webseite else "")


def _erste_runde(mandant: str, nachricht: str) -> str | None:
    """Erste Runde mit dem Skill marke-neu; arbeitet der Assistent gerade, keine (None), jede andere Ablehnung geht
    durch."""
    try:
        runde = _schreiben(lambda:
            f"SELECT marketing.pult_marke_anlegen({lit(mandant)}, {lit(nachricht)}, "
            f"{lit(json.dumps({'skill': 'marke-neu'}, ensure_ascii=False))}::jsonb) AS id")
        return str(runde["id"])
    except HTTPException as fehler:
        if fehler.status_code != 422 or fehler.detail != ASSISTENT_ARBEITET:
            raise
        return None


def _marke_neu(rest: str, kontext: dict, payload: dict) -> dict:
    """/marke_neu Firmenname [Webseite]: Einrichtung anlegen oder fortsetzen (086), dann die erste Runde mit dem
    Skill. Arbeitet der Assistent gerade (fortgesetzte Einrichtung), gibt es keine neue Runde (auftrag None).
    kontext["kennung"] gibt die Kennung der Marke vor (114); ungueltig -> 400 vor jedem SQL."""
    if kontext.get("anhaenge"):
        raise HTTPException(400, "Dateien bitte erst in der Einrichtung schicken")
    try:
        kennung = _kennung(kontext.get("kennung"))
    except ValueError:
        raise HTTPException(400, KENNUNG_UNGUELTIG)
    worte = rest.split()
    webseite = worte.pop() if worte and _QUELLE_URL.match(worte[-1]) else None
    name = " ".join(worte)
    if not name:
        raise HTTPException(400, "Bitte so: /marke_neu Firmenname [Webseite]")
    von = payload.get("von")
    von = von.strip() if isinstance(von, str) and von.strip() and len(von) <= 200 else "Marken-Chat"
    ergebnis = _einrichten(name, von, kennung)
    auftrag = _erste_runde(ergebnis["id"], _start_nachricht(ergebnis["name"], webseite))
    return {"auftrag": auftrag, "einrichtung": ergebnis}


@pult_router.post("/marke/chat")
def marke_chat(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    if isinstance(payload.get("nachricht"), str) and payload["nachricht"].lstrip().startswith("/"):
        nachricht, kontext = _nachricht_und_kontext(payload)
        try:
            treffer = skills.aufloesen(nachricht, BEFEHLE_CHAT)
        except skills.SkillFehler as e:
            log.warning("Skill-Datei fehlerhaft: %s", e)
            raise HTTPException(503, "Befehle gerade nicht verfügbar – Skill-Datei fehlerhaft")
        if treffer is None or treffer[0].name != "marke-neu":
            raise _befehl_fehler()
        return _marke_neu(treffer[1], kontext, payload)
    m = _mandant_pflicht(payload.get("mandant"))
    nachricht, kontext = _nachricht_und_kontext(payload)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_anlegen({lit(m)}, {lit(nachricht)}, "
        f"{lit(json.dumps(kontext, ensure_ascii=False))}::jsonb) AS id")
    return {"auftrag": str(zeile["id"])}


def _video_formular(roh: dict) -> dict:
    """Formular "Video-Vorgaben": genau {"video": {alle neun Schluessel}}, je "" (entfernen) oder ein erlaubter Wert.
    Der Arbeiter macht daraus ohne Modell einen Vorschlag, darum ist hier auch jeder Wert geprueft."""
    if set(roh) != {"video"}:
        raise HTTPException(422, "Das Formular der Video-Vorgaben kennt nur video")
    video = roh["video"]
    if not isinstance(video, dict) or set(video) != set(video_steuerung.MARKE_SCHLUESSEL):
        raise HTTPException(422, "video braucht genau das Bündel und die acht Video-Vorgaben")
    if not all(w == "" or video_steuerung.marke_wert_gueltig(k, w) for k, w in video.items()):
        raise HTTPException(422, "video enthält eine Video-Vorgabe mit unbekanntem Wert")
    return {"video": {k: video[k] for k in video_steuerung.MARKE_SCHLUESSEL}}


def _formular(roh) -> dict:
    """Nur die Form: der Agent uebernimmt woertlich und korrigiert Ungueltiges mit Hinweis (Spec §2). Mit dem
    Schluessel video ist es das eigene Formular der Video-Vorgaben (_video_formular)."""
    if not isinstance(roh, dict):
        raise HTTPException(422, "formular muss ein Objekt sein")
    if "video" in roh:
        return _video_formular(roh)
    if set(roh) - set(FORMULAR_GRENZEN) - set(FORMULAR_OPTIONAL) - {"abschnitte"}:
        raise HTTPException(422, "formular kennt nur Farben, Schriften, stimme, webseite und abschnitte")
    aus: dict = {}
    grenzen = {**FORMULAR_GRENZEN, **{k: g for k, g in FORMULAR_OPTIONAL.items() if k in roh}}
    for k, grenze in grenzen.items():
        wert = roh.get(k, "")
        if not isinstance(wert, str) or len(wert) > grenze:
            raise HTTPException(422, f"{k} muss Text mit höchstens {grenze} Zeichen sein")
        aus[k] = wert.strip()
    ab = roh.get("abschnitte", {})
    if not isinstance(ab, dict) or set(ab) - set(ABSCHNITTE):
        raise HTTPException(422, "abschnitte kennt nur die sieben Abschnitte des Profils")
    for name, text in ab.items():
        if not isinstance(text, str) or len(text) > ABSCHNITT_FORM_MAX:
            raise HTTPException(422, f"Abschnitt {name} muss Text mit höchstens {ABSCHNITT_FORM_MAX} Zeichen sein")
    aus["abschnitte"] = {n: str(ab.get(n, "")).replace("\r\n", "\n").strip() for n in ABSCHNITTE}
    return aus


@pult_router.post("/marke/bearbeiten")
def marke_bearbeiten(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Profil bearbeiten: legt NUR einen Bearbeitungs-Auftrag an (Formular -> Agent). Direktes Speichern
    ohne Agent gibt es nicht (Spec §2)."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    formular = _formular(payload.get("formular"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_bearbeitung_anlegen({lit(m)}, "
        f"{lit(json.dumps(formular, ensure_ascii=False))}::jsonb) AS id")
    return {"auftrag": str(zeile["id"])}


@pult_router.post("/marke/vorschlaege/{vid}/uebernehmen")
def marke_uebernehmen(vid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Ein neuerer oder schon entschiedener Vorschlag ist 422 mit der Meldung der DB
    ("Inzwischen gibt es ein neueres Profil – bitte neu laden")."""
    _schluessel(x_pult_key)
    v = _vorschlag_id(vid)
    von = _von(payload)
    m = _mandant_pflicht(payload.get("mandant"))   # Firma der Oberflaeche; die DB vergleicht (Minor 4)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_uebernehmen({lit(v)}::uuid, {lit(von)}, {lit(m)}) AS id")
    return {"auftrag": str(zeile["id"])}


@pult_router.post("/marke/vorschlaege/{vid}/verwerfen")
def marke_verwerfen(vid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    v = _vorschlag_id(vid)
    von = _von(payload)
    m = _mandant_pflicht(payload.get("mandant"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_verwerfen({lit(v)}::uuid, {lit(von)}, {lit(m)}) AS status")
    return {"status": zeile["status"]}


@pult_router.post("/marke/vorschlaege/{vid}/rueckgaengig")
def marke_rueckgaengig(vid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Macht die juengste direkt uebernommene Aenderung rueckgaengig (078). Jede Ablehnung der DB (neuere
    Aenderung, Assistent arbeitet, zu gross) ist 422 mit ihrer Meldung."""
    _schluessel(x_pult_key)
    v = _vorschlag_id(vid)
    von = _von(payload)
    m = _mandant_pflicht(payload.get("mandant"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_rueckgaengig({lit(v)}::uuid, {lit(von)}, {lit(m)}) AS id")
    return {"auftrag": str(zeile["id"])}


@pult_router.post("/marke/einrichtung/abschliessen")
def marke_einrichtung_abschliessen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Einrichtung abschliessen (086): die DB prueft Name, Impressum, Abmeldehinweis und Vermittler-Regel und
    setzt die Firma aktiv; jede Ablehnung ist 422 mit ihrem Grund. Gespiegelt wird hier nicht."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    von = _von(payload)
    _schreiben(lambda: f"SELECT marketing.pult_mandant_aktivieren({lit(m)}, {lit(von)}) AS ok")
    return {"ok": True}


@pult_router.post("/marke/einrichtung/abbrechen")
def marke_einrichtung_abbrechen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Einrichtung abbrechen (086): laeuft -> abgebrochen, nichts wird geloescht; /marke_neu setzt sie fort."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    von = _von(payload)
    _schreiben(lambda: f"SELECT marketing.pult_mandant_einrichtung_abbrechen({lit(m)}, {lit(von)}) AS ok")
    return {"ok": True}


EINZIGE_AKTIVE = ("Die einzige aktive Marke lässt sich nicht löschen; lege zuerst eine andere an und schließe ihre "
                  "Einrichtung ab")
_WAHRHEIT = ("t", "f", "true", "false")


def _nicht_die_einzige_aktive(m: str) -> None:
    """Eine lesende Abfrage, genau eine Zeile: ist m aktiv, ist eine andere aktiv? m aktiv und keine andere -> 422.
    Fail closed: scheitert die Abfrage oder ist ein Wert kein lesbarer Wahrheitswert, 503 (nie weiter zum Loeschen)."""
    k = lit(m)
    z = _lesen_einer(lambda:
        f"SELECT EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = {k} AND aktiv IS TRUE) AS aktiv, "
        f"EXISTS (SELECT 1 FROM marketing.mandanten WHERE id <> {k} AND aktiv IS TRUE) AS andere_aktiv")
    werte = [z.get(f) for f in ("aktiv", "andere_aktiv")] if isinstance(z, dict) else [None, None]
    if not all(isinstance(w, bool) or (isinstance(w, str) and w.strip().lower() in _WAHRHEIT) for w in werte):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    if _wahr(werte[0]) and not _wahr(werte[1]):
        raise HTTPException(422, EINZIGE_AKTIVE)


@pult_router.post("/marke/loeschen")
def marke_loeschen(payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Marke endgueltig loeschen (094, Betreiber 28.10.2026): `bestaetigung` muss die Kennung woertlich
    wiederholen. Die DB lehnt Marken mit Verteiler und mit laufenden Auftraegen ab (422 mit Grund) und
    liefert die Zahl geloeschter Zeilen je Tabelle.
    Seit 09.12. (Task 6): die einzige aktive Marke loescht sie nicht (422). Ohne aktive Marke zeigt die
    Marketing-Oberflaeche nur "keine Firma" und kein Formular geht mehr, auch "Neue Marke" nicht. Eine unbekannte
    Marke ist nicht aktiv; ueber sie entscheidet wie bisher die DB.
    Seit 117: die Ordner ihrer Ablage-Figuren gehen mit; die Kennungen vorher gelesen, entfernt erst nach dem
    Loeschen in der DB (best effort wie die Unterlagen)."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(payload.get("mandant"))
    von = _von(payload)
    bestaetigung = str(payload.get("bestaetigung") or "").strip()
    _nicht_die_einzige_aktive(m)
    kennungen = video_setup.figuren_der_marke(m)
    zeile = _schreiben(lambda: f"SELECT marketing.pult_mandant_loeschen({lit(m)}, {lit(bestaetigung)}, "
                               f"{lit(von)}) AS ergebnis")
    unterlagen_ablage.alles_entfernen(m)     # Unterlagen der Marke (09.12.): best effort, aendert die Antwort nicht
    video_setup.figuren_ordner_entfernen(kennungen)  # 117: ebenso best effort, wirft nie
    return {"ok": True, "geloescht": zeile["ergebnis"]}


def _wahr(wert) -> bool:
    """Wahrheitswert aus der DB: JSON-true oder der Text 't'/'true'; alles andere ist falsch."""
    return wert is True or (isinstance(wert, str) and wert.strip().lower() in ("t", "true"))


def _anzahl(zeile: dict, feld: str, wofuer: str = "Loesch-Vorschau") -> int:
    """Zaehler `feld` aus der DB als int (auch als Text aus Ziffern). Fehlt er oder ist er keine ganze Zahl >= 0,
    ist die Antwort nicht verlaesslich: 503 (fail closed) statt einer stillen 0 auf der Bestaetigungsseite.
    `wofuer` steht vorn in der Protokollzeile (die Unterlagen zaehlen mit "Unterlagen")."""
    wert = zeile.get(feld)
    if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 0:
        return wert
    if isinstance(wert, str) and re.fullmatch(r"[0-9]+", wert.strip()):
        return int(wert.strip())
    log.warning("%s: Zaehler %s fehlt oder ist unlesbar (%r)", wofuer, feld, type(wert).__name__)
    raise HTTPException(503, _NICHT_ERREICHBAR)


@pult_router.get("/marken")
def marken_uebersicht(x_pult_key: str | None = Header(None)) -> dict:
    """Alle Marken mit Stand (08.12.): aktiv zuerst, dann nach Name. Eine Abfrage, nur lesend; den Stand der
    Einrichtung gibt es wie in marke_stand nur, solange sie laeuft.
    Seit 09.12. dieselben Quellen wie marke_stand, damit der Stand "x von y" der Liste dem der Markenseite gleicht:
    `gestalt` = Farben und Schriften des Spiegels ohne Bilddaten, `hat_logo` = spiegel_hat_logo (gueltiges Logo im
    Spiegel), `aktuell` = Rueckfall-Profil aus dem angenommenen Vorschlag (nur Text-Werte und Abschnitte)."""
    _schluessel(x_pult_key)
    zeilen = _lesen(lambda:
        "SELECT m.id, m.name, m.aktiv, m.einrichtung, m.einrichtung_stand, m.pflichtteil, s.profil, "
        f"{GESTALT_SQL}, ({_angenommen_sql('m.id')}) AS angenommen "
        "FROM marketing.mandanten m LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id "
        "ORDER BY m.aktiv DESC, m.name")
    marken = []
    for z in zeilen:
        if not isinstance(z, dict) or not z.get("id"):
            continue
        e_status = z.get("einrichtung") if z.get("einrichtung") in ("laeuft", "abgebrochen") else None
        pflichtteil = z.get("pflichtteil") if isinstance(z.get("pflichtteil"), dict) else {}
        gestalt, profil = spiegel_gestalt(z.get("gestalt")), _profil_lesen(z.get("profil"))
        aktuell = _aktuell(z.get("angenommen"))
        e_stand = (einrichtung.stand(str(z.get("name") or ""), profil, bool(gestalt.get("logo")), pflichtteil,
                                     z.get("einrichtung_stand") or {})       # Logo-Regel der Einrichtung wie marke_stand
                   if e_status == "laeuft" else None)
        marken.append({"id": str(z["id"]), "name": str(z.get("name") or z["id"]), "aktiv": _wahr(z.get("aktiv")),
                       "einrichtung": e_status, "profil": profil,
                       "pflichtteil": pflichtteil, "hat_logo": spiegel_hat_logo(gestalt), "einrichtung_stand": e_stand,
                       "gestalt": spiegel_ohne_logo(gestalt), "aktuell": _profil_lesen(aktuell) if aktuell else None})
    return {"marken": marken}


@pult_router.get("/marke/loeschen/vorschau")
def marke_loeschen_vorschau(mandant: str | None = None, x_pult_key: str | None = Header(None)) -> dict:
    """Was beim Loeschen einer Marke wegfaellt (08.12.): Zahlen je Art und ob die DB das Loeschen gerade ablehnen
    wuerde (Verteiler, laufender Auftrag). Geschrieben wird nur das Aufraeumen wie in marke_stand: ein haengender
    in_arbeit-Marken-Auftrag stuende sonst als "laeuft gerade" hier. Unbekannte Marke 404 (_marke_aufraeumen ist
    fuer eine unbekannte Kennung harmlos); ein fehlender oder unlesbarer Zaehler 503."""
    _schluessel(x_pult_key)
    m = _mandant_pflicht(mandant)
    _schreiben(lambda: f"SELECT marketing._marke_aufraeumen({lit(m)}) IS NULL AS ok")

    def abfrage() -> str:
        k = lit(m)
        # verteiler und laeuft: gleiche Bedingungen wie 104 (pult_mandant_loeschen), Text gleich bis auf die
        # Kennung - test_loeschen_vorschau_gleiche_sperren_wie_die_loesch_funktion haelt beides gleich mit der
        # neuesten Definition der Funktion.
        return (
            "SELECT m.name, m.aktiv, "
            f"(SELECT count(*) FROM marketing.inhalte WHERE mandant = {k}) AS inhalte, "
            f"(SELECT count(*) FROM marketing.kampagnen_plan WHERE mandant = {k} "
            f"OR inhalt IN (SELECT id FROM marketing.inhalte WHERE mandant = {k})) AS plan, "
            f"(SELECT count(*) FROM marketing.kampagnen WHERE mandant = {k}) AS kampagnen, "
            f"(SELECT count(*) FROM marketing.video_auftraege WHERE mandant = {k}) AS reels, "
            f"(SELECT count(*) FROM marketing.ton_auftraege WHERE mandant = {k}) AS folgen, "
            f"(SELECT count(*) FROM marketing.video_werke WHERE mandant = {k}) AS lange_videos, "
            f"(SELECT count(*) FROM marketing.newsletter_vorlagen WHERE mandant = {k}) "
            f"+ (SELECT count(*) FROM marketing.layout_vorlagen WHERE mandant = {k}) AS vorlagen, "
            # die Zeilen, die pult_mandant_loeschen (108) unter "unterlagen" loescht
            f"(SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = {k}) AS unterlagen, "
            # die Zeilen, die das UPDATE in 104 schliesst (gleiche Bedingung, gleiche fuenf Staende)
            f"(SELECT count(*) FROM auftrag.auftraege WHERE mandant = {k} AND an = 'marketing' "
            "AND stand IN ('offen', 'in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe')) AS auftraege_offen, "
            "coalesce(cardinality(m.verteiler), 0) > 0 AS verteiler, "
            "(EXISTS (SELECT 1 FROM marketing.bild_auftraege b JOIN marketing.inhalte i ON i.id = b.inhalt "
            f"WHERE i.mandant = {k} AND b.status = 'in_arbeit') "
            "OR EXISTS (SELECT 1 FROM marketing.chat_auftraege c JOIN marketing.inhalte i ON i.id = c.inhalt "
            f"WHERE i.mandant = {k} AND c.status = 'in_arbeit') "
            f"OR EXISTS (SELECT 1 FROM marketing.ton_auftraege WHERE mandant = {k} AND status = 'in_arbeit') "
            f"OR EXISTS (SELECT 1 FROM marketing.video_auftraege WHERE mandant = {k} "
            "AND status IN ('in_arbeit', 'bilder_laufen')) "
            f"OR EXISTS (SELECT 1 FROM marketing.marken_auftraege WHERE mandant = {k} AND status = 'in_arbeit') "
            # 107 (gemeinsamer Chat) sperrt auch, solange eine Bitte der Firma in Arbeit ist
            f"OR EXISTS (SELECT 1 FROM marketing.chat_bitten WHERE mandant = {k} AND status = 'in_arbeit') "
            "OR EXISTS (SELECT 1 FROM marketing.video_szenen s JOIN marketing.video_werke w ON w.auftrag = s.auftrag "
            f"WHERE w.mandant = {k} AND s.vergeben_bis > now()) "
            "OR EXISTS (SELECT 1 FROM marketing.video_hf_clips h JOIN marketing.video_werke w ON w.auftrag = h.auftrag "
            f"WHERE w.mandant = {k} AND (h.vergeben_bis > now() OR h.stand = 'bestellt')) "
            f"OR EXISTS (SELECT 1 FROM auftrag.auftraege WHERE mandant = {k} AND an = 'marketing' "
            "AND stand = 'in_arbeit' AND vergeben_bis > now())) AS laeuft "
            f"FROM marketing.mandanten m WHERE m.id = {k}")
    z = _lesen_einer(abfrage)
    if not z:
        raise HTTPException(404, "Unbekannter Mandant")
    zahlen = {feld: _anzahl(z, feld)
              for feld in ("inhalte", "plan", "kampagnen", "reels", "folgen", "lange_videos", "vorlagen",
                           "unterlagen", "auftraege_offen")}
    return {"mandant": m, "name": str(z.get("name") or m), "aktiv": _wahr(z.get("aktiv")), "zahlen": zahlen,
            "verteiler": _wahr(z.get("verteiler")), "laeuft": _wahr(z.get("laeuft"))}


# ─── Unterlagen je Marke (Markenseite Stufe 2, 09.12.2026) ──────────────
# Ablegen (nur als Funktion: die Oberflaeche liest die Datei und ruft unterlage_ablegen auf; keine HTTP-Route nimmt
# Dateien an), auflisten, entfernen und dem Assistenten als Anhaenge EINES Auftrags geben. Der Name auf der Platte
# (unt-<hash>.<endung>) bleibt innen: Antworten nennen Kennung und Anzeigename. Nur der Arbeiter holt die Datei ueber
# ihren Plattennamen, und nur, wenn sie in den Anhaengen seines laufenden Auftrags steht (arbeiter_medien).
# Protokollzeilen nennen hoechstens den Fehlertyp, nie Datei, Anzeigename, Marke oder Inhalt. Die Saetze unten gehen
# als detail einer 422 oder 404 an die Oberflaeche (daten._rufen reicht sie als "abgelehnt" durch; englisch ueber
# marke_unterlagen.grund). UNTERLAGE_NICHT_GESPEICHERT und UNTERLAGE_NICHT_ENTFERNT sind 503: die Seite sagt dann
# nur "die Datenbank antwortet nicht", der Satz selbst bleibt fuer andere Rufer der API.

UNTERLAGEN_AUFTRAG = "Lies diese Unterlagen und übernimm, was zur Marke gehört."
# Auftragstext "Stilprofil neu erstellen" (Plan 2026-12-10): der Arbeiter erstellt nur das Stilprofil, keinen Vorschlag
STILPROFIL_AUFTRAG = "Erstelle das Stilprofil aus diesen Unterlagen."
STIL_KEINE = "Hake zuerst bei mindestens einer Unterlage an, wofür sie Vorbild ist."
STIL_KOERPER_MAX = 64 * 1024              # Kurzfassung <= 16 KB (stilprofil.KURZ_MAX) und die Kaestchen je Unterlage
# Saetze der Datenbank (113), hier schon vor dem SQL fuer eine Eingabe, die die Funktion nie erreichen soll
KAESTCHEN_UNBEKANNT = "Unbekanntes Kästchen."
SCHALTER_FEHLT = "Der Schalter braucht an oder aus."
STIL_KEIN_OBJEKT = "Das Stilprofil muss ein Objekt sein."
ZWECKE_MAX, ZWECK_LAENGE_MAX = 16, 40     # die acht Kaestchen stehen in der Datenbank (113); hier nur Deckel
PLATTENNAME_ERSATZ = "eine Unterlage"     # ein Plattenname in einem Hinweis der Kurzfassung erreicht die Seite nie
_TEIL_FELDER = ("folien", "ton", "hooks", "fakten", "bilder", "avatar")
# Teil der Kurzfassung (marken_spiegel.stil->'teile') zur Unterlage u unter ihrem Dateinamen; der Dateiname bleibt in
# der Datenbank. Ohne Zeile, ohne stil oder ohne Objekt unter dem Namen: kein Teil.
_TEIL_SQL = "(SELECT s.stil->'teile'->u.dateiname FROM marketing.marken_spiegel s WHERE s.mandant = u.mandant)"
_HAT_TEIL_SQL = f"coalesce(jsonb_typeof({_TEIL_SQL}) = 'object', false)"
UNTERLAGE_ABGELEHNT = {
    "leer": "Die Datei ist leer.",
    "zu_gross": (f"Die Datei ist zu groß. Erlaubt sind höchstens "
                 f"{unterlagen_ablage.GROESSE_MAX // (1024 * 1024)} MB je Datei."),
    "art": "Diese Art von Datei geht nicht. Möglich sind PDF, Word, PowerPoint, Text und Bilder (PNG oder JPG).",
    "inhalt": "Der Inhalt passt nicht zur Art der Datei, oder die Datei ist beschädigt.",
}
UNTERLAGEN_ABLAGE_FEHLT = "Die Ablage für Unterlagen ist nicht eingerichtet."
UNTERLAGEN_GRENZE = (f"Diese Marke hat schon {unterlagen_ablage.JE_MARKE_MAX} Unterlagen. Bitte entferne zuerst eine, "
                     "die du nicht mehr brauchst.")
UNTERLAGE_NICHT_GESPEICHERT = "Die Unterlage ließ sich gerade nicht speichern. Bitte versuche es später noch einmal."
UNTERLAGE_NICHT_ENTFERNT = "Die Unterlage ließ sich gerade nicht entfernen. Bitte versuche es später noch einmal."
UNTERLAGE_UNBEKANNT = "Diese Unterlage gibt es bei dieser Marke nicht (mehr)."
UNTERLAGEN_ZAHL = f"Wähle eine bis {ANHAENGE_MAX} Unterlagen aus."
_UNTERLAGE_FELDER = ("id", "anzeigename", "art", "groesse", "angelegt_am", "angelegt_von", "gegeben_am")
# titel je Anhang, wie ihn marketing.pult_unterlagen_geben (108) baut: Steuer- und Formatzeichen (Cc, Cf nach
# Unicode 15, U+2028/U+2029) fallen weg, Leerraum (Zs) wird ein Leerzeichen, aussen getrimmt, hoechstens 80 Zeichen.
# Dieselben Bereiche stehen als Regex-Klassen in der Funktion der Datenbank (c_weg, c_leer).
TITEL_MAX = 80
_TITEL_WEG_BEREICHE = (
    (0x01, 0x1F), (0x7F, 0x9F), (0xAD, 0xAD), (0x600, 0x605), (0x61C, 0x61C), (0x6DD, 0x6DD), (0x70F, 0x70F),
    (0x890, 0x891), (0x8E2, 0x8E2), (0x180E, 0x180E), (0x200B, 0x200F), (0x2028, 0x202E), (0x2060, 0x2064),
    (0x2066, 0x206F), (0xFEFF, 0xFEFF), (0xFFF9, 0xFFFB), (0x110BD, 0x110BD), (0x110CD, 0x110CD),
    (0x13430, 0x1343F), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0001, 0xE0001), (0xE0020, 0xE007F))
_TITEL_LEER_BEREICHE = ((0x20, 0x20), (0xA0, 0xA0), (0x1680, 0x1680), (0x2000, 0x200A), (0x202F, 0x202F),
                        (0x205F, 0x205F), (0x3000, 0x3000))


def _klasse(bereiche) -> str:
    return "[" + "".join(f"{re.escape(chr(a))}-{re.escape(chr(b))}" for a, b in bereiche) + "]"


_TITEL_WEG = re.compile(_klasse(_TITEL_WEG_BEREICHE))
_TITEL_LEER = re.compile(_klasse(_TITEL_LEER_BEREICHE) + "+")


def _unterlage_titel(anzeigename) -> str | None:
    """titel eines Anhangs aus dem Anzeigenamen (wie pult_unterlagen_geben); bleibt nichts, None (kein Schluessel)."""
    if not isinstance(anzeigename, str):
        return None
    titel = _TITEL_LEER.sub(" ", _TITEL_WEG.sub("", anzeigename)).strip(" ")[:TITEL_MAX].rstrip(" ")
    return titel or None


def _marke_kennung(wert) -> str:
    """_mandant_pflicht und dazu die Regel der Ablage (medienablage.firma_ok, ganzer Text): eine Kennung, die die
    Platte nicht naehme, erreicht weder Datenbank noch Platte (422)."""
    m = _mandant_pflicht(wert)
    if not medienablage.firma_ok(m):
        raise HTTPException(422, "Unbekannter Mandant")
    return m


def _unterlage_id(wert) -> str:
    """Kennung einer Unterlage (uuid, normalisiert); alles andere ist unbekannt (404, ohne SQL)."""
    if not isinstance(wert, str):
        raise HTTPException(404, UNTERLAGE_UNBEKANNT)
    try:
        return _uuid_oder_404(wert)
    except HTTPException:
        raise HTTPException(404, UNTERLAGE_UNBEKANNT)


def _zahl_oder_none(wert) -> int | None:
    if isinstance(wert, int) and not isinstance(wert, bool):
        return wert
    if isinstance(wert, str) and re.fullmatch(r"[0-9]+", wert.strip()):
        return int(wert.strip())
    return None


def unterlage_ablegen(mandant: str, name: str, roh: bytes, von: str, x_pult_key: str | None = None) -> dict:
    """Eine Unterlage der Marke ablegen. KEINE HTTP-Route: die Oberflaeche liest die Datei selbst und ruft das auf.
    Reihenfolge: Schluessel, Kennung, von, Inhalt pruefen (unterlagen_ablage.pruefen), Ablage eingerichtet, EINE
    Lesung (die Marke gibt es, aktiv oder in Einrichtung wie in pult_marke_anlegen; Zahl ihrer Unterlagen streng;
    liegt dieselbe Datei schon da; die fruehe, billige Ablehnung - so legt eine unbekannte Marke nie einen Ordner
    an), dann die Datei, dann die Zeile ueber marketing.pult_unterlage_anlegen (die Datenbank ist die Instanz fuer
    Marke und Grenze; geschrieben wird nur ueber ihre Funktion). Jede Ablehnung vor der Datei laesst weder Datei
    noch Zeile zurueck. Scheitert die Zeile nach einer von HIER neu geschriebenen Datei, entscheidet eine frische
    Lesung (_unterlage_nachlesen); eine schon vorher liegende Datei wird nie entfernt.
    -> {"id", "anzeigename", "art", "neu"} (nie der Plattenname); "neu" False: die Unterlage lag schon da.
    422: Datei abgelehnt (Satz je Grund), Ablage nicht eingerichtet, Grenze je Marke erreicht, Ablehnung der
    Datenbank; 404: Marke unbekannt; 503: Platte oder Datenbank gestoert."""
    _schluessel(x_pult_key)
    m = _marke_kennung(mandant)
    von = _von({"von": von})
    try:
        art, endung = unterlagen_ablage.pruefen(name, roh)
    except unterlagen_ablage.Abgelehnt as a:
        raise HTTPException(422, UNTERLAGE_ABGELEHNT.get(a.grund, UNTERLAGE_ABGELEHNT["inhalt"]))
    if not unterlagen_ablage.eingerichtet():
        raise HTTPException(422, UNTERLAGEN_ABLAGE_FEHLT)
    roh = bytes(roh)
    datei = unterlagen_ablage.plattenname(roh, endung)
    anzeige = unterlagen_ablage.anzeigename(name)
    z = _lesen_einer(lambda:
        f"SELECT (SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = {lit(m)}) AS n, "
        f"EXISTS (SELECT 1 FROM marketing.marken_unterlagen WHERE mandant = {lit(m)} AND dateiname = {lit(datei)}) "
        f"AS vorhanden FROM marketing.mandanten WHERE id = {lit(m)} AND (aktiv OR einrichtung = 'laeuft')")
    if not z:
        raise HTTPException(404, "Unbekannter Mandant")
    if not _wahr(z.get("vorhanden")) and _anzahl(z, "n", "Unterlagen") >= unterlagen_ablage.JE_MARKE_MAX:
        raise HTTPException(422, UNTERLAGEN_GRENZE)
    try:
        neu_geschrieben = unterlagen_ablage.ablegen(m, datei, roh)
    except unterlagen_ablage.NichtAblegbar as f:
        log.warning("Unterlagen: Datei nicht abgelegt (%s)", f.grund)
        if f.grund == "keine_ablage":
            raise HTTPException(422, UNTERLAGEN_ABLAGE_FEHLT)
        raise HTTPException(503, UNTERLAGE_NICHT_GESPEICHERT)
    except OSError as f:
        log.warning("Unterlagen: Datei nicht abgelegt (%s)", type(f).__name__)
        raise HTTPException(503, UNTERLAGE_NICHT_GESPEICHERT)
    try:
        # die Datenbank ist die Instanz fuer Marke und Grenze; gab es die Zeile schon, kommt sie mit neu false
        zeile = _schreiben(lambda:
            f"SELECT marketing.pult_unterlage_anlegen({lit(m)}, {lit(datei)}, {lit(anzeige)}, {lit(art)}, "
            f"{len(roh)}, {lit(von)}) AS ergebnis")
        ergebnis = _unterlage_ergebnis(zeile.get("ergebnis"))
        if ergebnis is None:
            raise HTTPException(503, _NICHT_ERREICHBAR)
    except HTTPException as fehler:
        if not neu_geschrieben:
            raise                                    # die Datei lag schon vorher da: nie entfernen
        vorhanden = _unterlage_nachlesen(m, datei)
        if vorhanden is not None:
            log.warning("Unterlagen: eigene Zeile gescheitert, vorhandene Zeile genommen")
            return vorhanden
        raise fehler
    return {"id": ergebnis["id"], "anzeigename": str(ergebnis.get("anzeigename") or anzeige),
            "art": str(ergebnis.get("art") or art), "neu": _wahr(ergebnis.get("neu"))}


def _unterlage_ergebnis(roh) -> dict | None:
    """Ergebnis von pult_unterlage_anlegen (jsonb): ein Objekt mit id, defensiv auch als JSON-Text; sonst None."""
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            return None
    if not isinstance(roh, dict) or not isinstance(roh.get("id"), str) or not roh["id"]:
        return None
    return roh


def _unterlage_nachlesen(m: str, datei: str) -> dict | None:
    """Nach einer gescheiterten Zeile zu einer HIER neu geschriebenen Datei: frisch lesen, ob (m, datei) eine Zeile
    hat (etwa von einer gleichzeitigen gleichen Ablage). Zeile da -> sie als {"neu": False} (die Datei bleibt). Sicher
    keine Zeile -> Datei entfernen, None. Lesen scheitert -> Datei bleibt (ein Waisenkind ist harmlos und geht mit
    der Marke), None. Der Aufrufer gibt dann seinen urspruenglichen Fehler weiter."""
    try:
        zeilen = _lesen(lambda:
            "SELECT id::text AS id, anzeigename, art FROM marketing.marken_unterlagen "
            f"WHERE mandant = {lit(m)} AND dateiname = {lit(datei)}")
    except HTTPException:
        log.warning("Unterlagen: Zeile nicht nachlesbar, Datei bleibt")
        return None
    z = next((z for z in zeilen if isinstance(z, dict) and z.get("id")), None)
    if z is not None:
        return {"id": str(z["id"]), "anzeigename": str(z.get("anzeigename") or ""), "art": str(z.get("art") or ""),
                "neu": False}
    if not unterlagen_ablage.entfernen(m, datei):
        log.warning("Unterlagen: eben abgelegte Datei nach gescheiterter Zeile nicht entfernt")
    return None


@pult_router.get("/marke/unterlagen")
def marke_unterlagen(mandant: str | None = None, x_pult_key: str | None = Header(None)) -> dict:
    """Unterlagen der Marke, neueste zuerst, mit den Grenzen fuer die Oberflaeche; nie der Plattenname.
    Eine unbekannte Marke hat keine Unterlagen (leere Liste).
    Seit 10.12. (Plan Unterlagen als Stilvorlage): je Eintrag die Kaestchen (zwecke, zwecke_von, frage) und oben
    "stil" = {"kurz", "aktiv", "veraltet"} (_stil_block). Der Teil der Kurzfassung je Unterlage kommt aus der
    Datenbank unter ihrem Dateinamen (_TEIL_SQL); der Dateiname selbst wird nie gelesen."""
    _schluessel(x_pult_key)
    m = _marke_kennung(mandant)
    zeilen = _lesen(lambda:
        "SELECT id::text AS id, anzeigename, art, groesse, angelegt_am::text AS angelegt_am, angelegt_von, "
        f"gegeben_am::text AS gegeben_am, zwecke, zwecke_von, frage, {_TEIL_SQL} AS teil "
        "FROM marketing.marken_unterlagen u "
        f"WHERE mandant = {lit(m)} ORDER BY angelegt_am DESC, id")
    unterlagen, teile = [], {}
    for z in zeilen:
        if not isinstance(z, dict) or not z.get("id"):
            continue
        eintrag = {feld: z.get(feld) for feld in _UNTERLAGE_FELDER}
        eintrag["id"], eintrag["groesse"] = str(z["id"]), _zahl_oder_none(z.get("groesse"))
        zwecke = z.get("zwecke")
        eintrag["zwecke"] = [w for w in zwecke if isinstance(w, str)] if isinstance(zwecke, list) else []
        eintrag["zwecke_von"] = z.get("zwecke_von") if isinstance(z.get("zwecke_von"), str) else ""
        frage = z.get("frage") if isinstance(z.get("frage"), str) and z.get("frage") else None
        eintrag["frage"] = unterlagen_ablage.NAME.sub(PLATTENNAME_ERSATZ, frage) if frage else None
        if isinstance(z.get("teil"), dict):
            teile[eintrag["id"]] = _teil(z["teil"])
        unterlagen.append(eintrag)
    return {"eingerichtet": unterlagen_ablage.eingerichtet(), "unterlagen": unterlagen,
            "grenzen": {"groesse": unterlagen_ablage.GROESSE_MAX, "text": unterlagen_ablage.TEXT_MAX,
                        "je_marke": unterlagen_ablage.JE_MARKE_MAX, "je_lauf": ANHAENGE_MAX},
            "stil": _stil_block(m, unterlagen, teile)}


def _teil(roh: dict) -> dict:
    """Teil der Kurzfassung (stilprofil.kurzfassung) nur mit den bekannten Feldern; folien nur als Objekt."""
    teil = {k: roh[k] for k in _TEIL_FELDER if k in roh}
    if "folien" in teil and not isinstance(teil["folien"], dict):
        teil["folien"] = {}
    return teil


def _stil_block(m: str, unterlagen: list[dict], teile: dict) -> dict:
    """{"kurz", "aktiv", "veraltet"} der Marke. Fehlt die Zeile in marken_spiegel: Schalter an, keine Kurzfassung.
    kurz: erstellt_am, die Teile der VORHANDENEN Unterlagen unter ihrer Kennung (Teile entfernter Unterlagen fallen
    weg), Hinweise ohne Plattennamen. veraltet: Anzeigenamen der Unterlagen mit Kaestchen ohne Teil."""
    s = _lesen_einer(lambda:
        "SELECT stil_aktiv, stil->'erstellt_am' AS erstellt_am, stil->'hinweise' AS hinweise, "
        f"jsonb_typeof(stil) = 'object' AS hat_stil FROM marketing.marken_spiegel WHERE mandant = {lit(m)}") or {}
    kurz = None
    if _wahr(s.get("hat_stil")):
        hinweise = s.get("hinweise") if isinstance(s.get("hinweise"), list) else []
        kurz = {"erstellt_am": s.get("erstellt_am") if isinstance(s.get("erstellt_am"), str) else None,
                "teile": teile,
                "hinweise": [unterlagen_ablage.NAME.sub(PLATTENNAME_ERSATZ, h) for h in hinweise if isinstance(h, str)]}
    aus = s.get("stil_aktiv") is False or (isinstance(s.get("stil_aktiv"), str)
                                           and s["stil_aktiv"].strip().lower() in ("f", "false"))
    return {"kurz": kurz, "aktiv": not aus,
            "veraltet": [str(u.get("anzeigename") or "") for u in unterlagen if u["zwecke"] and u["id"] not in teile]}


@pult_router.post("/marke/unterlagen/entfernen")
def marke_unterlage_entfernen(payload: dict = Body(...), x_pult_key: str | None = Header(None)) -> dict:
    """Erst die Datei, dann die Zeile (marketing.pult_unterlage_entfernen). Unbekannt oder einer anderen Marke: 404.
    Ist die Ablage nicht eingerichtet, 422 (UNTERLAGEN_ABLAGE_FEHLT); laesst sich die Datei nicht entfernen, 503. In
    beiden Faellen bleibt die Zeile."""
    _schluessel(x_pult_key)
    m = _marke_kennung(payload.get("mandant"))
    von = _von(payload)
    u = _unterlage_id(payload.get("id"))
    z = _lesen_einer(lambda: "SELECT dateiname FROM marketing.marken_unterlagen "
                             f"WHERE id = {lit(u)}::uuid AND mandant = {lit(m)}")
    if not z or not isinstance(z.get("dateiname"), str):
        raise HTTPException(404, UNTERLAGE_UNBEKANNT)
    if not unterlagen_ablage.eingerichtet():
        raise HTTPException(422, UNTERLAGEN_ABLAGE_FEHLT)
    if not unterlagen_ablage.entfernen(m, z["dateiname"]):
        log.warning("Unterlagen: Datei nicht entfernt, Zeile bleibt")
        raise HTTPException(503, UNTERLAGE_NICHT_ENTFERNT)
    # true (geloescht) und false (war schon weg) sind beide Erfolg: wiederholbar
    _schreiben(lambda:
        f"SELECT marketing.pult_unterlage_entfernen({lit(m)}, {lit(u)}::uuid, {lit(von)}) AS ergebnis")
    return {"ok": True}


@pult_router.post("/marke/unterlagen/lesen")
def marke_unterlagen_lesen(payload: dict = Body(...), x_pult_key: str | None = Header(None)) -> dict:
    """Unterlagen dem Assistenten geben: EIN Marken-Auftrag mit dem festen Auftragstext und den Unterlagen als
    Anhaengen {"art": "bild"|"dokument", "name": <plattenname>, "titel"?: <Anzeigename gesaeubert, _unterlage_titel>}
    in der Reihenfolge der Auswahl (doppelte einmal).
    Jede Kennung muss der Marke gehoeren (sonst 404); die Anhaenge laufen durch dieselbe Pruefung wie der Marken-
    Chat (_nachricht_und_kontext). Dann EIN Aufruf marketing.pult_unterlagen_geben: die Datenbank baut kontext, legt
    den Auftrag an (pult_marke_anlegen) und setzt gegeben_am in einer Transaktion; ihre Ablehnung (der Assistent
    arbeitet gerade) ist 422 mit ihrem Satz. -> {"auftrag": <Auftragskennung>}"""
    _schluessel(x_pult_key)
    m = _marke_kennung(payload.get("mandant"))
    _von(payload)
    roh = payload.get("ids")
    if not isinstance(roh, list) or not 1 <= len(roh) <= ANHAENGE_MAX:
        raise HTTPException(422, UNTERLAGEN_ZAHL)
    ids = list(dict.fromkeys(_unterlage_id(i) for i in roh))
    if not unterlagen_ablage.eingerichtet():
        raise HTTPException(422, UNTERLAGEN_ABLAGE_FEHLT)
    return {"auftrag": _unterlagen_geben(m, ids, UNTERLAGEN_AUFTRAG)}


def _unterlagen_geben(m: str, ids: list[str], nachricht: str) -> str:
    """Die Unterlagen `ids` der Marke `m` mit `nachricht` in EINEN Auftrag (marketing.pult_unterlagen_geben). Die
    Kennungen sind Text in der Schreibweise von id::text, ohne doppelte, hoechstens ANHAENGE_MAX: beim Lesen-Knopf
    normalisiert (_unterlage_id), bei der neuen Marke so, wie die Datenbank sie beim Ablegen zurueckgab. Jede Kennung
    muss der Marke gehoeren (sonst 404); Nachricht und Anhaenge laufen vorher durch die Pruefung des Marken-Chats.
    Ablehnung der Datenbank 422 mit ihrem Satz.
    -> Kennung des Auftrags"""
    def liste() -> str:
        return ", ".join(f"{lit(i)}::uuid" for i in ids)
    zeilen = _lesen(lambda: "SELECT id::text AS id, dateiname, art, anzeigename FROM marketing.marken_unterlagen "
                            f"WHERE mandant = {lit(m)} AND id IN ({liste()})")
    je_id = {str(z.get("id")): z for z in zeilen if isinstance(z, dict)}
    if any(not isinstance(je_id.get(i, {}).get("dateiname"), str) for i in ids):
        raise HTTPException(404, UNTERLAGE_UNBEKANNT)
    anhaenge = []
    for i in ids:     # wie pult_unterlagen_geben den kontext baut (mit titel): KONTEXT_MAX sieht die echte Groesse
        titel = _unterlage_titel(je_id[i].get("anzeigename"))
        anhaenge.append({"art": "bild" if je_id[i].get("art") == "bild" else "dokument", "name": je_id[i]["dateiname"],
                         **({"titel": titel} if titel else {})})
    # dieselbe Pruefung wie der Marken-Chat; den kontext baut danach die Datenbank genauso (pult_unterlagen_geben)
    nachricht, _ = _nachricht_und_kontext({"nachricht": nachricht, "kontext": {"anhaenge": anhaenge}})
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_unterlagen_geben({lit(m)}, ARRAY[{liste()}]::uuid[], {lit(nachricht)}) AS ergebnis")
    auftrag = zeile.get("ergebnis")
    if not isinstance(auftrag, str) or not auftrag:
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return auftrag


def _ja_nein(zeile: dict, feld: str = "ok") -> bool:
    """Wahrheitswert einer schreibenden Funktion; fehlt er, ist die Antwort nicht verlaesslich (503)."""
    wert = zeile.get(feld)
    if not (isinstance(wert, bool) or (isinstance(wert, str) and wert.strip().lower() in _WAHRHEIT)):
        raise HTTPException(503, _NICHT_ERREICHBAR)
    return _wahr(wert)


@pult_router.post("/marke/unterlagen/zwecke")
def marke_unterlage_zwecke(payload: dict = Body(...), x_pult_key: str | None = Header(None)) -> dict:
    """Der Betreiber hakt die Kaestchen einer Unterlage um (marketing.pult_unterlage_zwecke, 113): die Datenbank
    kennt die acht Kaestchen und lehnt Unbekanntes und Avatar bei Nicht-Bildern mit ihrem Satz ab (422). Eine
    Unterlage einer anderen Marke oder eine unbekannte: 404. -> {"ok": true}"""
    _schluessel(x_pult_key)
    m = _marke_kennung(payload.get("mandant"))
    von = _von(payload)
    u = _unterlage_id(payload.get("id"))
    zwecke = payload.get("zwecke")
    if not isinstance(zwecke, list) or len(zwecke) > ZWECKE_MAX or not all(
            isinstance(z, str) and len(z) <= ZWECK_LAENGE_MAX for z in zwecke):
        raise HTTPException(422, KAESTCHEN_UNBEKANNT)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_unterlage_zwecke({lit(m)}, {lit(u)}::uuid, "
        f"ARRAY[{', '.join(lit(z) for z in zwecke)}]::text[], {lit(von)}) AS ok")
    if not _ja_nein(zeile):
        raise HTTPException(404, UNTERLAGE_UNBEKANNT)
    return {"ok": True}


@pult_router.post("/marke/stil/aktiv")
def marke_stil_aktiv(payload: dict = Body(...), x_pult_key: str | None = Header(None)) -> dict:
    """Marken-Schalter "Unterlagen als Stilvorlage fuer Videos" (marketing.pult_stil_aktiv, 113). aktiv muss
    true oder false sein (sonst 422 mit dem Satz der Datenbank); unbekannte Marke 404. -> {"ok": true}"""
    _schluessel(x_pult_key)
    m = _marke_kennung(payload.get("mandant"))
    _von(payload)
    aktiv = payload.get("aktiv")
    if not isinstance(aktiv, bool):
        raise HTTPException(422, SCHALTER_FEHLT)
    zeile = _schreiben(lambda: f"SELECT marketing.pult_stil_aktiv({lit(m)}, {'true' if aktiv else 'false'}) AS ok")
    if not _ja_nein(zeile):
        raise HTTPException(404, "Unbekannter Mandant")
    return {"ok": True}


@pult_router.post("/marke/stil/neu")
def marke_stil_neu(payload: dict = Body(...), x_pult_key: str | None = Header(None)) -> dict:
    """Knopf "Stilprofil neu erstellen": bis ANHAENGE_MAX Unterlagen mit Kaestchen, zuerst die ohne Teil im
    Stilprofil, dann die neuesten, in EINEN Marken-Auftrag mit STILPROFIL_AUFTRAG (_unterlagen_geben). Keine mit
    Kaestchen: 422 STIL_KEINE; Ablage nicht eingerichtet: 422 wie beim Lesen-Knopf. -> {"auftrag": <Kennung>}"""
    _schluessel(x_pult_key)
    m = _marke_kennung(payload.get("mandant"))
    _von(payload)
    if not unterlagen_ablage.eingerichtet():
        raise HTTPException(422, UNTERLAGEN_ABLAGE_FEHLT)
    zeilen = _lesen(lambda:
        "SELECT id::text AS id FROM marketing.marken_unterlagen u "
        f"WHERE mandant = {lit(m)} AND cardinality(zwecke) > 0 "
        f"ORDER BY {_HAT_TEIL_SQL}, angelegt_am DESC, id LIMIT {ANHAENGE_MAX}")
    ids = list(dict.fromkeys(str(z["id"]) for z in zeilen if isinstance(z, dict) and z.get("id")))
    if not ids:
        raise HTTPException(422, STIL_KEINE)
    return {"auftrag": _unterlagen_geben(m, ids, STILPROFIL_AUFTRAG)}


# Neue Marke mit Unterlagen (Markenseite Stufe 3, 09.12.2026): keine Route (Bytes gehen nicht durch JSON).
NEUE_MARKE_ZU_LANG = "Name und Webseite sind zusammen zu lang. Bitte kürze den Namen oder die Webseite."
WEBSEITE_UNGUELTIG = ("Die Webseite bitte als eine Adresse mit http:// oder https:// angeben, ohne Leerzeichen und "
                      "ohne Benutzername oder Passwort.")
UNTERLAGEN_FORM = "unterlagen muss eine Liste aus (Name, Inhalt) sein"
_WEBSEITE = re.compile(r"(?i)https?://\S+")


def marke_neu_mit_unterlagen(name: str, webseite: str, unterlagen: list[tuple[str, bytes]], von: str,
                             x_pult_key: str | None = None, kennung: str | None = None) -> dict:
    """Neue Marke wie /marke_neu und dabei gleich Unterlagen ablegen. KEINE HTTP-Route: die Oberflaeche liest die
    Dateien selbst und ruft das auf. Reihenfolge: Schluessel, von, Kennung (ungueltig: 422 KENNUNG_UNGUELTIG),
    Webseite, Form der Liste, Groesse der Startnachricht (zu lang: 422 NEUE_MARKE_ZU_LANG, bevor etwas entsteht;
    nie gekuerzt), Einrichtung (die Datenbank prueft den Namen und vergibt die Kennung oder nimmt die vorgegebene,
    114; fortgesetzt legt die Unterlagen bei dieser Einrichtung ab), dann jede Unterlage einzeln ueber
    unterlage_ablegen - eine Ablehnung haelt die anderen nicht auf.
    Erste Runde: ohne abgelegte Unterlage wie _marke_neu (pult_marke_anlegen mit dem Skill); sonst EIN Aufruf
    pult_unterlagen_geben mit derselben Startnachricht und den ersten ANHAENGE_MAX Unterlagen (der Rest bleibt
    abgelegt und ungelesen). Steht die Einrichtung, wirft eine gestoerte erste Runde nie (mit oder ohne abgelegte
    Unterlage): Einrichtung und Unterlagen bleiben, auftrag None, uebergabe "spaeter" (der Assistent arbeitet gerade)
    oder "fehler" (jede andere Stoerung). Die Webseite darf keine Zugangsdaten tragen (WEBSEITE_UNGUELTIG).
    -> {"auftrag", "einrichtung": {"id", "name", "fortgesetzt"}, "unterlagen": {"abgelegt": [<id>...], "gegeben",
    "abgelehnt": [{"name": <Anzeigename>, "grund": <Satz>}...], "uebergabe": None|"spaeter"|"fehler"}}"""
    _schluessel(x_pult_key)
    von = _von({"von": von})
    try:
        kennung = _kennung(kennung)
    except ValueError:
        raise HTTPException(422, KENNUNG_UNGUELTIG)
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not isinstance(webseite, str):
        raise HTTPException(422, WEBSEITE_UNGUELTIG)
    webseite = webseite.strip()
    if webseite and (not _WEBSEITE.fullmatch(webseite) or _QUELLE_ZEICHEN.search(webseite)
                     or _QUELLE_ZUGANG.match(webseite.lower())):     # lower: _WEBSEITE nimmt auch HTTPS://
        raise HTTPException(422, WEBSEITE_UNGUELTIG)
    if not isinstance(unterlagen, list) or not all(
            isinstance(u, (tuple, list)) and len(u) == 2 and isinstance(u[0], str) for u in unterlagen):
        raise HTTPException(422, UNTERLAGEN_FORM)
    try:   # der Name aendert sich in der Datenbank nur um Leerraum aussen (btrim): die Groesse steht hier fest
        _nachricht_und_kontext({"nachricht": _start_nachricht(name, webseite)})
    except HTTPException:
        raise HTTPException(422, NEUE_MARKE_ZU_LANG)
    ein = _einrichten(name, von, kennung)
    abgelegt: list[str] = []
    abgelehnt: list[dict] = []
    for anzeige, roh in unterlagen:
        try:
            u = unterlage_ablegen(ein["id"], anzeige, roh, von, x_pult_key=x_pult_key)
        except HTTPException as f:
            abgelehnt.append({"name": unterlagen_ablage.anzeigename(anzeige), "grund": str(f.detail or "")})
            continue
        if u["id"] not in abgelegt:            # dieselbe Datei zweimal: eine Unterlage
            abgelegt.append(u["id"])
    stand = {"abgelegt": abgelegt, "gegeben": 0, "abgelehnt": abgelehnt, "uebergabe": None}
    nachricht = _start_nachricht(ein["name"], webseite)
    ids = abgelegt[:ANHAENGE_MAX]
    # Ab hier steht die Einrichtung: eine gestoerte erste Runde wirft nie, damit Kennung und Gruende ankommen
    try:
        auftrag = _unterlagen_geben(ein["id"], ids, nachricht) if ids else _erste_runde(ein["id"], nachricht)
    except HTTPException as f:
        if f.status_code == 422 and f.detail == ASSISTENT_ARBEITET:
            stand["uebergabe"] = "spaeter"
        else:
            log.warning("Neue Marke: erste Runde nicht gestartet (%s)", f.status_code)
            stand["uebergabe"] = "fehler"
        return {"auftrag": None, "einrichtung": ein, "unterlagen": stand}
    if auftrag is None:                    # nur _erste_runde: der Assistent arbeitet gerade
        stand["uebergabe"] = "spaeter"
    else:
        stand["gegeben"] = len(ids)
    return {"auftrag": auftrag, "einrichtung": ein, "unterlagen": stand}


def _unterlage_ausliefern(a: str, name: str):
    """Eine Unterlage (Name nach unterlagen_ablage.NAME) fuer den Marken-Arbeiter: nur, wenn der Auftrag in Arbeit
    ist (gueltige Vergabe), der Name in kontext.anhaenge DIESES Auftrags steht und die Datei in der Ablage der Marke
    DIESES Auftrags liegt. Nie aus den Medienordnern; sonst 404. Eine Lesung (wie _in_arbeit, dazu die Anhaenge)."""
    z = _lesen_einer(lambda:
        "SELECT mandant, status, coalesce(vergeben_bis > now(), false) AS gueltig, "
        "coalesce(kontext->'anhaenge', '[]'::jsonb) AS anhaenge "
        f"FROM marketing.marken_auftraege WHERE id = {lit(a)}::uuid")
    if not z or z.get("status") != "in_arbeit" or not _wahr(z.get("gueltig")):
        raise HTTPException(404, "Unbekannte Datei")
    anhaenge = z.get("anhaenge") if isinstance(z.get("anhaenge"), list) else []
    if not any(isinstance(e, dict) and e.get("name") == name for e in anhaenge):
        raise HTTPException(404, "Unbekannte Datei")
    mandant = z.get("mandant")
    pfad = unterlagen_ablage.pfad(mandant, name) if isinstance(mandant, str) else None
    if pfad is None:
        raise HTTPException(404, "Unbekannte Datei")
    return FileResponse(pfad, media_type=_dateityp(name), headers={"Cache-Control": "no-store"})


@pult_router.post("/inhalte/{iid}/marke_hinweis_aus")
def marke_hinweis_aus(iid: str, x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    zeile = _schreiben(lambda: f"SELECT marketing.pult_marke_hinweis_aus({lit(i)}::uuid) AS ok")
    if not zeile.get("ok"):
        raise HTTPException(404, "Unbekannter Inhalt")
    return {"ok": True}


@pult_router.get("/stimmen")
def stimmen(x_pult_key: str | None = Header(None)):
    """Auswahlliste der Stimmen fuer Reels und Podcast (MARKETING_STIMMEN; "standard" gilt immer)."""
    _schluessel(x_pult_key)
    return {"stimmen": stimmen_liste()}


def _logo_verweis(vorschlag: dict, mandant: str, schluessel: str = "logo") -> str | None:
    """Logo des Vorschlags als Medienname der Firma: "anhang:<name>" oder ein ueber /logo
    abgelegter Name. "web:<n>" (noch nicht geladen) und fremde Bilder gibt es nicht."""
    roh = vorschlag.get(schluessel)
    if not isinstance(roh, str):
        return None
    name = roh[len("anhang:"):] if roh.startswith("anhang:") else roh
    if not _LOGO_NAME.fullmatch(name) or ist_fremd(name, mandant, sicht(mandant)):
        return None
    if not any(_im_ordner(o, name) for o in quellen()):
        return None                                  # Datei fehlt: Wortmarke statt kaputtem Bild
    return name


def _muster_einsetzen(dok: dict, muster) -> str:
    """Ueberschrift und Absatz in die Textplaetze der Vorlage studio, Betreff als Rueckgabe."""
    if not isinstance(muster, dict):
        return ""
    for feld, bid in _MUSTER_BLOECKE.items():
        text = muster.get(feld)
        props = ((dok.get(bid) or {}).get("data") or {}).get("props") if isinstance(dok.get(bid), dict) else None
        if isinstance(text, str) and text.strip() and isinstance(props, dict):
            props["text"] = text.strip()[:MUSTER_MAX[feld]]
    betreff = muster.get("betreff")
    return betreff.strip()[:MUSTER_MAX["betreff"]] if isinstance(betreff, str) else ""


@pult_router.get("/marke/vorschlaege/{vid}/vorschau")
def marke_vorschau(vid: str, mandant: str | None = None, format: str = "mail", bild_basis: str = "",
                   x_pult_key: str | None = Header(None)):
    """Nur ein Vorschlag der Firma, die die Oberflaeche zeigt (Minor 4); sonst 404 wie unbekannt."""
    _schluessel(x_pult_key)
    v = _vorschlag_id(vid)
    firma = _mandant_pflicht(mandant)
    fmt = _auswahl(format, ("mail", "handy"), "format") or "mail"
    basis = _bild_basis(bild_basis)
    z = _lesen_einer(lambda:
        "SELECT v.vorschlag, v.mandant, m.name, m.pflichtteil FROM marketing.marken_vorschlaege v "
        f"JOIN marketing.mandanten m ON m.id = v.mandant WHERE v.id = {lit(v)}::uuid AND v.mandant = {lit(firma)}")
    if not z:
        raise HTTPException(404, "Unbekannter Vorschlag")
    m, vorschlag = z["mandant"], z.get("vorschlag") if isinstance(z.get("vorschlag"), dict) else {}
    vorlage = _lesen_einer(lambda:
        "SELECT bloecke FROM marketing.newsletter_vorlagen "   # nur Block-Vorlagen (082: Seiten-Vorlagen ohne bloecke)
        f"WHERE name = {lit(MUSTER_VORLAGE)} AND status = 'freigegeben' AND format = 'bloecke' "
        f"AND (mandant = {lit(m)} OR fuer_alle)")
    if not vorlage or not isinstance(vorlage.get("bloecke"), dict):
        raise HTTPException(422, VORLAGE_FEHLT)
    gestalt: dict = {"akzent": vorschlag.get("akzent"), "flaeche": vorschlag.get("zweitfarbe")}
    anzeige, text = vorschlag.get("schrift_anzeige"), vorschlag.get("schrift_text")
    if anzeige in schriften.REGISTER and text in schriften.REGISTER:
        gestalt["schriften"] = {"anzeige": anzeige, "text": text}
    logo = _logo_verweis(vorschlag, m)
    dunkel = _logo_verweis(vorschlag, m, "logo_dunkel") if logo else None
    fertig, _ = _vorlage_fuellen(vorlage["bloecke"], m, {"laden": z.get("name"), "layout": None, "gestalt": gestalt},
                                 logo=f"medien:{logo}" if logo else None,
                                 logo_dunkel=f"medien:{dunkel}" if dunkel else None)
    betreff = _muster_einsetzen(fertig, vorschlag.get("mustertext"))
    return _bloecke_html(fertig, betreff, "", z.get("pflichtteil"), fmt, basis)


# ─── Arbeiter ───────────────────────────────────────────────────────────


def _in_arbeit(a: str, status_sonst: int = 409) -> dict:
    """Auftrag lesen; nur in_arbeit mit gueltiger Vergabe zaehlt (sonst 404/status_sonst)."""
    z = _lesen_einer(lambda:
        "SELECT mandant, art, status, coalesce(vergeben_bis > now(), false) AS gueltig "
        f"FROM marketing.marken_auftraege WHERE id = {lit(a)}::uuid")
    if not z:
        raise HTTPException(404, "Unbekannter Auftrag")
    if z.get("status") != "in_arbeit" or not z.get("gueltig"):
        raise HTTPException(status_sonst, "Auftrag ist nicht (mehr) in Arbeit")
    return z


def _hinweise(payload: dict) -> list:
    h = payload.get("hinweise", [])
    if not isinstance(h, list) or not all(isinstance(x, str) for x in h) or len(h) > 50:
        raise HTTPException(422, "hinweise muss eine Liste von Texten sein")
    return h


def _antwort(payload: dict) -> str:
    a = payload.get("antwort")
    if not isinstance(a, str):
        raise HTTPException(422, "antwort muss Text sein")
    return a[:4000]


def _arten(roh: str | None) -> str:
    """?arten=wissen (Wissens-Faden) oder ohne (Marken-Faden: alles ausser wissen, Ruling R7) -> SQL-Argument."""
    if roh is None:
        return "NULL::text[]"
    arten = [a.strip() for a in roh.split(",")]
    if not arten or len(arten) > len(ARBEITER_ARTEN) or any(a not in ARBEITER_ARTEN for a in arten):
        raise HTTPException(422, f"arten kennt nur {', '.join(ARBEITER_ARTEN)}")
    return "ARRAY[" + ", ".join(lit(a) for a in dict.fromkeys(arten)) + "]::text[]"


@arbeiter_router.post("/naechster")
def arbeiter_naechster(arten: str | None = None, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    auswahl = _arten(arten)
    zeile = _schreiben(lambda: f"SELECT marketing.pult_marke_naechster({lit(FRIST)}::interval, {auswahl}) AS a")
    a = zeile.get("a")
    if not (isinstance(a, dict) and a.get("id")):
        return {"auftrag": None}
    v = a.get("vorschlag") if isinstance(a.get("vorschlag"), dict) else {}
    if a.get("art") == "uebernehmen" and v.get("id"):
        # Urheber fuer "stand: ... von <name>" in der Marke.md. Der Auftrag ist schon vergeben:
        # scheitert das Lesen, geht er ohne Urheber raus (der PC schreibt dann "von Marken-Chat").
        try:
            von = _lesen_einer(lambda: "SELECT entschieden_von AS von FROM marketing.marken_vorschlaege "
                                       f"WHERE id = {lit(str(v['id']))}::uuid")
        except HTTPException:
            von = None
        if von and von.get("von"):
            a["von"] = von["von"]
    return {"auftrag": a}


@arbeiter_router.get("/firmen")
def arbeiter_firmen(x_bild_key: str | None = Header(None)):
    """Aktive Firmen mit dem Spiegel-Teil ihres Standard-Newsletter-Layouts, fuer den Abgleich am PC."""
    _bild_schluessel(x_bild_key)
    zeilen = _lesen(lambda:
        "SELECT m.id, m.name, s.stand, s.hinweise, s.fehler, s.profil, "
        "(SELECT l.gestalt FROM marketing.layout_vorlagen l WHERE l.mandant = m.id AND l.standard "
        "AND l.inhaltsart = 'newsletter' AND l.art = 'layout') AS gestalt "
        "FROM marketing.mandanten m LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id "
        "WHERE m.aktiv ORDER BY m.id")
    firmen = []
    for z in zeilen:
        gestalt = z.get("gestalt") if isinstance(z.get("gestalt"), dict) else {}
        firmen.append({"id": z.get("id"), "name": z.get("name"), "stand": z.get("stand") or "",
                       "gestalt": {k: gestalt[k] for k in SPIEGEL_SCHLUESSEL if k in gestalt},
                       "hinweise": z.get("hinweise") if isinstance(z.get("hinweise"), list) else [],
                       "fehler": z.get("fehler"), "profil": _profil_lesen(z.get("profil"))})
    return {"firmen": firmen}


@arbeiter_router.post("/profil")
def arbeiter_profil(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Echtes Profil der Marke.md einer Firma (Werte ohne Logos + Abschnitte), vom Abgleich und nach jeder
    Uebernahme gemeldet; das Formular "Profil bearbeiten" wird daraus vorbefuellt (Ruling R8)."""
    _bild_schluessel(x_bild_key)
    m = _mandant_pflicht(payload.get("mandant"))
    profil = _profil_pruefen(payload.get("profil"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_profil_melden({lit(m)}, "
        f"{lit(json.dumps(profil, ensure_ascii=False))}::jsonb) AS ok")
    return {"ok": bool(zeile.get("ok"))}


@arbeiter_router.post("/hinweise")
def arbeiter_hinweise(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Lese-Hinweise der Marke.md einer Firma ("Marke.md: akzent ungültig"), vom Abgleich gemeldet (I3)."""
    _bild_schluessel(x_bild_key)
    m = _mandant_pflicht(payload.get("mandant"))
    hinweise = payload.get("hinweise")
    if not isinstance(hinweise, list):
        raise HTTPException(422, "hinweise muss eine Liste von Texten sein")
    hinweise = _hinweise(payload)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_profil_hinweise({lit(m)}, "
        f"{lit(json.dumps([h[:300] for h in hinweise], ensure_ascii=False))}::jsonb) AS ok")
    return {"ok": bool(zeile.get("ok"))}


@arbeiter_router.post("/{aid}/weiter")
def arbeiter_weiter(aid: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_verlaengern({lit(a)}::uuid, {lit(FRIST)}::interval) AS ok")
    return {"ok": bool(zeile.get("ok"))}


@arbeiter_router.post("/{aid}/denken")
async def arbeiter_denken(aid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Denkspur des Arbeiters; 409 wenn der Auftrag nicht mehr in Arbeit ist."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    denken, schritte = spur_pruefen(await _json_gekappt(request, SPUR_KOERPER_MAX))
    zeile = await run_in_threadpool(_schreiben, lambda:
        f"SELECT marketing.pult_marke_denken({lit(a)}::uuid, {lit(denken)}, "
        f"{lit(json.dumps(schritte, ensure_ascii=False))}::jsonb) AS ok")
    if not zeile.get("ok"):
        raise HTTPException(409, "Auftrag nicht mehr in Arbeit")
    return {"ok": True}


@arbeiter_router.post("/{aid}/quellen")
def arbeiter_quellen(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Quellen der laufenden Runde; {ok: false}, wenn der Auftrag nicht mehr in Arbeit ist (wie /denken)."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    quellen_liste = quellen_pruefen(payload.get("quellen"))
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_quellen({lit(a)}::uuid, "
        f"{lit(json.dumps(quellen_liste, ensure_ascii=False))}::jsonb) AS ok")
    return {"ok": bool(zeile.get("ok"))}


@arbeiter_router.post("/{aid}/vorschlag")
def arbeiter_vorschlag(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    vorschlag = payload.get("vorschlag")
    if not isinstance(vorschlag, dict):
        raise HTTPException(422, "vorschlag muss ein Objekt sein")
    antwort, hinweise = _antwort(payload), _hinweise(payload)
    direkt = payload.get("direkt", False)
    if not isinstance(direkt, bool):
        raise HTTPException(422, "direkt muss wahr oder falsch sein")
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_vorschlag({lit(a)}::uuid, "
        f"{lit(json.dumps(vorschlag, ensure_ascii=False))}::jsonb, {lit(antwort)}, "
        f"{lit(json.dumps(hinweise, ensure_ascii=False))}::jsonb) AS id")
    vid = str(zeile["id"])
    angenommen = False
    # Nur wenn beide es sagen: der Aufruf UND der gespeicherte Vorschlag (sonst traegt die Karte kein direkt).
    if direkt and vorschlag.get("direkt") is True:
        # E6: sofort annehmen - Verlauf-Sicherung, Spiegel, Newsletter-Markierung und Wissens-Lauf laufen
        # wie bei der Uebernahme per Hand. Scheitert das, bleibt der Vorschlag offen (Betreiber nimmt an).
        try:
            job = _lesen_einer(lambda:
                "SELECT a.mandant, m.einrichtung FROM marketing.marken_auftraege a "
                f"JOIN marketing.mandanten m ON m.id = a.mandant WHERE a.id = {lit(a)}::uuid")
            if not job or not job.get("mandant"):
                raise HTTPException(404, "Unbekannter Auftrag")
            # Mehr als Text (Farben, Schriften, Logo, Webseite) und Pflichtangaben (091) gelten nur waehrend der
            # Einrichtung direkt (086)
            if (not _nur_text(vorschlag) or "pflichtteil" in vorschlag) and job.get("einrichtung") != "laeuft":
                return {"vorschlag": vid, "direkt": False}
            _schreiben(lambda:
                f"SELECT marketing.pult_marke_uebernehmen({lit(vid)}::uuid, {lit(DIREKT_VON)}, "
                f"{lit(str(job['mandant']))}) AS id")
            angenommen = True
        except HTTPException as e:
            log.warning("Direkte Uebernahme von %s gescheitert: %s", vid, e.detail)
    return {"vorschlag": vid, "direkt": angenommen}


def _nur_text(vorschlag: dict) -> bool:
    """Aendert der Vorschlag nur Text (marken_prompt.ist_direkt)? Mit gueltiger Aenderungsliste zaehlt wie beim
    Arbeiter nur, was sie wirklich aendert (unveraenderte Werte im Vorschlag stoeren nicht); ohne Liste der
    Vorschlag selbst (fail-closed: jeder Wert ist dann eine Aenderung)."""
    liste = vorschlag.get("aenderungen")
    if isinstance(liste, list) and all(isinstance(x, dict) and isinstance(x.get("feld"), str) and "nachher" in x
                                       for x in liste):
        return marken_prompt.ist_direkt(marken_prompt.wirksam(vorschlag, liste))
    return marken_prompt.ist_direkt({k: v for k, v in vorschlag.items() if k not in ("direkt", "aenderungen")})


def _pflichtteil_form(payload: dict) -> tuple[dict | None, dict | None]:
    """Form wie pult_mandant_pflichtteil_setzen (086), vor jedem SQL; Laengen und {abmeldelink} prueft die DB."""
    if not isinstance(payload, dict) or set(payload) - {"pflichtteil", "stand"} or not set(payload):
        raise HTTPException(422, "Erwartet pflichtteil und/oder stand")
    pflicht, stand = payload.get("pflichtteil"), payload.get("stand")
    if pflicht is not None and (not isinstance(pflicht, dict) or set(pflicht) - set(PFLICHT_SCHLUESSEL)
                                or not all(isinstance(v, str) for v in pflicht.values())):
        raise HTTPException(422, "pflichtteil kennt nur impressum, abmelde_hinweis und vermittlerangaben als Text")
    if stand is not None:
        if not isinstance(stand, dict) or set(stand) - set(STAND_SCHLUESSEL):
            raise HTTPException(422, "stand kennt nur uebersprungen und vermittler")
        ueber = stand.get("uebersprungen", [])
        if (not isinstance(ueber, list) or any(type(n) is not int or n not in UEBERSPRINGBAR for n in ueber)
                or len(set(ueber)) != len(ueber)):
            raise HTTPException(422, "uebersprungen muss eine Liste ohne Doppelte aus 1, 3, 4, 5, 6 sein")
        if stand.get("vermittler") is not None and not isinstance(stand["vermittler"], bool):
            raise HTTPException(422, "vermittler muss ja, nein oder offen sein")
    if pflicht is None and stand is None:
        raise HTTPException(422, "Erwartet pflichtteil und/oder stand")
    return pflicht, stand


def _jsonb_oder_null(wert: dict | None) -> str:
    return "NULL::jsonb" if wert is None else f"{lit(json.dumps(wert, ensure_ascii=False))}::jsonb"


@arbeiter_router.post("/{aid}/pflichtteil")
def arbeiter_pflichtteil(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Einrichtung (086): Pflichtangaben und Stand (uebersprungen, vermittler) der Firma des laufenden
    Chat-Auftrags mischen. Nur in Arbeit (sonst 409) und nur Chat (sonst 422); DB-Ablehnung 422 mit Grund."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    pflicht, stand = _pflichtteil_form(payload)
    job = _in_arbeit(a)
    if job.get("art") != "chat":
        raise HTTPException(422, "Pflichtangaben gibt es nur im Chat-Auftrag")
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_mandant_pflichtteil_setzen({lit(str(job['mandant']))}, "
        f"{_jsonb_oder_null(pflicht)}, {_jsonb_oder_null(stand)}) AS e")
    e = zeile.get("e") if isinstance(zeile.get("e"), dict) else {}
    return {"pflichtteil": e.get("pflichtteil"), "stand": e.get("stand")}


@arbeiter_router.post("/{aid}/fertig")
def arbeiter_fertig(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    antwort, hinweise = _antwort(payload), _hinweise(payload)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_marke_fertig({lit(a)}::uuid, {lit(antwort)}, "
        f"{lit(json.dumps(hinweise, ensure_ascii=False))}::jsonb) AS n")
    return {"markiert": int(zeile.get("n") or 0)}


@arbeiter_router.post("/{aid}/zurueck")
def arbeiter_zurueck(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    antwort = _antwort(payload)
    zeile = _schreiben(lambda: f"SELECT marketing.pult_marke_zurueck({lit(a)}::uuid, {lit(antwort)}) AS s")
    return {"status": zeile.get("s")}


@arbeiter_router.get("/{aid}/medien/{name}")
def arbeiter_medien(aid: str, name: str, x_bild_key: str | None = Header(None)):
    """Datei fuer den Marken-Arbeiter: Medien der Firma des Auftrags und Gemeinsames (geteilte Regel:
    chat._medien_ausliefern); ein Name nach unterlagen_ablage.NAME ist eine Unterlage der Marke und kommt nur aus
    ihrer Ablage, solange sie in den Anhaengen des laufenden Auftrags steht (_unterlage_ausliefern)."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    if not _ARBEITER_DATEI.fullmatch(name):
        raise HTTPException(404, "Unbekannte Datei")
    if unterlagen_ablage.NAME.fullmatch(name):        # Unterlage der Marke: nur aus ihrer Ablage, nur im Auftrag
        return _unterlage_ausliefern(a, name)
    job = _in_arbeit(a, 404)
    return _medien_ausliefern(name, job.get("mandant"))


def _logo_pruefen(roh: bytes) -> str:
    """PNG/JPEG per Signatur und Pillow (ganz dekodiert) -> Endung png|jpg."""
    if roh.startswith(_PNG):
        fmt, endung = "PNG", "png"
    elif roh.startswith(_JPEG):
        fmt, endung = "JPEG", "jpg"
    else:
        raise HTTPException(422, "Nur PNG oder JPEG")
    from PIL import Image
    # jede Ausnahme aus Pillow ausser dem eigenen Satz ist ein kaputtes Logo (Pillow wirft auch SyntaxError, etwa bei
    # falscher Pruefsumme eines Blocks, und struct.error), nie ein Serverfehler
    try:
        with Image.open(io.BytesIO(roh)) as bild:
            if bild.format != fmt:
                raise HTTPException(422, "Logo ist kein gültiges PNG/JPEG")
            if bild.size[0] * bild.size[1] > LOGO_PIXEL_MAX:
                raise HTTPException(422, "Logo hat zu viele Bildpunkte (höchstens 25 Megapixel)")
            bild.verify()
        with Image.open(io.BytesIO(roh)) as bild:
            bild.load()   # ganz dekodieren: abgeschnittene Dateien bestehen verify()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Logo ist kaputt")
    return endung


def _logo_ablegen(ordner: str, name: str, roh: bytes) -> bool:
    """Legt die Datei atomar ab (temp + replace). -> True, wenn sie neu angelegt wurde."""
    ziel = os.path.join(ordner, name)
    if os.path.exists(ziel):
        return False
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=ordner, suffix=".teil")
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        os.chmod(tmp, 0o644)
        os.replace(tmp, ziel)
        return True
    except OSError:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise HTTPException(503, "Logo konnte nicht abgelegt werden")


@arbeiter_router.post("/{aid}/logo")
async def arbeiter_logo(aid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Web-Logo des PC (Body = Bytes) in die Medien der Firma des Auftrags. Antwort: der Medienname
    (marke-<mandant>-logo-<hash10>.<png|jpg>), der als vorschlag.logo benutzt wird. Fail-closed:
    scheitert die Zuordnung, wird die eben angelegte Datei wieder geloescht."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    ordner = _ordner()
    try:
        laenge = int(request.headers.get("content-length") or 0)
    except ValueError:
        laenge = 0
    if laenge > LOGO_MAX:
        raise HTTPException(422, "Logo größer als 2 MB")
    roh = bytearray()
    async for stueck in request.stream():
        roh += stueck
        if len(roh) > LOGO_MAX:
            raise HTTPException(422, "Logo größer als 2 MB")
    roh = bytes(roh)
    endung = await run_in_threadpool(_logo_pruefen, roh)
    job = await run_in_threadpool(_in_arbeit, a)
    if job.get("art") not in ("chat", "bearbeitung"):
        raise HTTPException(422, "Logos gibt es nur im Chat-Auftrag")
    name = f"marke-{job['mandant']}-logo-{hashlib.sha256(roh).hexdigest()[:10]}.{endung}"

    def ablegen_und_zuordnen() -> None:
        neu = _logo_ablegen(ordner, name, roh)
        try:
            medien_mandant.zuordnen([name], job["mandant"])
        except Exception:
            if neu:
                try:
                    os.remove(os.path.join(ordner, name))
                except OSError:
                    pass
            raise
    await run_in_threadpool(ablegen_und_zuordnen)
    return {"name": name}


@arbeiter_router.post("/spiegeln")
async def arbeiter_spiegeln(request: Request, x_bild_key: str | None = Header(None)):
    """Gestalt der Marke ins Standard-Layout der Firma spiegeln. Ungueltige Werte spiegelt die DB
    nicht (NULL + Fehler in marken_spiegel): Antwort {ok: false, fehler} mit 200, damit der PC
    es protokollieren kann; der Spiegel behaelt seinen letzten gueltigen Stand."""
    _bild_schluessel(x_bild_key)
    payload = await _json_gekappt(request, SPIEGEL_KOERPER_MAX, "Gestalt zu groß")
    m = _mandant_pflicht(payload.get("mandant"))
    gestalt, stand = payload.get("gestalt"), payload.get("stand")
    if not isinstance(gestalt, dict):
        raise HTTPException(422, "gestalt muss ein Objekt sein")
    if not isinstance(stand, str) or len(stand) > 200:
        raise HTTPException(422, "stand muss Text mit hoechstens 200 Zeichen sein")

    def spiegeln() -> dict:
        zeile = _schreiben(lambda:
            f"SELECT marketing.pult_marke_spiegeln({lit(m)}, {lit(json.dumps(gestalt, ensure_ascii=False))}::jsonb, "
            f"{lit(stand)}) AS n")
        if zeile.get("n") is not None:
            return {"ok": True, "fassung": int(zeile["n"])}
        grund = _lesen_einer(lambda: f"SELECT fehler FROM marketing.marken_spiegel WHERE mandant = {lit(m)}")
        return {"ok": False, "fehler": (grund or {}).get("fehler") or "Gestalt ungültig"}
    return await run_in_threadpool(spiegeln)


@arbeiter_router.post("/markieren")
def arbeiter_markieren(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    m = _mandant_pflicht(payload.get("mandant"))
    zeile = _schreiben(lambda: f"SELECT marketing.pult_marke_markieren({lit(m)}) AS n")
    return {"markiert": int(zeile.get("n") or 0)}


def _stil_zwecke(roh) -> list[dict]:
    """Kaestchen-Vorschlaege des Lese-Laufs [{"dateiname", "zwecke", "frage"}]: Dateiname nach
    unterlagen_ablage.NAME, zwecke eine Liste von Texten, frage Text oder null; sonst 422 (nichts erreicht die DB).
    Welche Werte gelten, entscheidet die Datenbank (113: Ungueltiges laesst sie weg)."""
    if not isinstance(roh, list):
        raise HTTPException(422, "zwecke muss eine Liste sein")
    aus = []
    for e in roh:
        if not isinstance(e, dict) or not isinstance(e.get("dateiname"), str) \
                or unterlagen_ablage.NAME.fullmatch(e["dateiname"]) is None:
            raise HTTPException(422, "zwecke nennt eine Unterlage ohne gültigen Dateinamen")
        zwecke, frage = e.get("zwecke", []), e.get("frage")
        if not isinstance(zwecke, list) or not all(isinstance(z, str) for z in zwecke):
            raise HTTPException(422, "zwecke je Unterlage muss eine Liste von Texten sein")
        if frage is not None and not isinstance(frage, str):
            raise HTTPException(422, "frage muss Text oder null sein")
        aus.append({"dateiname": e["dateiname"], "zwecke": zwecke, "frage": frage})
    return aus


@arbeiter_router.post("/stil")
async def arbeiter_stil(request: Request, x_bild_key: str | None = Header(None)):
    """Kurzfassung des Stilprofils und Kaestchen-Vorschlaege nach dem Lese-Lauf (stil_arbeiter, Plan 2026-12-10)
    -> marketing.pult_marke_stil_melden (113): setzt nur marken_spiegel.stil (nie den Schalter) und die Kaestchen
    der Unterlagen, die der Betreiber nicht umgehakt hat. Koerper hoechstens STIL_KOERPER_MAX (sonst 413 wie
    arbeiter_spiegeln). Ablehnung der Datenbank 422 mit ihrem Satz. -> {"ok": true, "zwecke": <geaenderte Zeilen>}"""
    _bild_schluessel(x_bild_key)
    payload = await _json_gekappt(request, STIL_KOERPER_MAX, "Stilprofil zu groß")
    m = _mandant_pflicht(payload.get("mandant"))
    stil = payload.get("stil")
    if not isinstance(stil, dict):
        raise HTTPException(422, STIL_KEIN_OBJEKT)
    zwecke = _stil_zwecke(payload.get("zwecke"))

    def melden() -> dict:
        zeile = _schreiben(lambda:
            f"SELECT marketing.pult_marke_stil_melden({lit(m)}, {lit(json.dumps(stil, ensure_ascii=False))}::jsonb, "
            f"{lit(json.dumps(zwecke, ensure_ascii=False))}::jsonb) AS n")
        n = _zahl_oder_none(zeile.get("n"))
        if n is None:
            raise HTTPException(503, _NICHT_ERREICHBAR)
        return {"ok": True, "zwecke": n}
    return await run_in_threadpool(melden)


@arbeiter_router.get("/unterlagen_namen")
def arbeiter_unterlagen_namen(mandant: str | None = None, x_bild_key: str | None = Header(None)):
    """Dateinamen der Unterlagen, die es bei der Marke gibt (stil_arbeiter._vorhanden: Teile entfernter Unterlagen
    fallen beim Speichern des Stilprofils weg). Nur fuer den Arbeiter; die Seite sieht Dateinamen nie."""
    _bild_schluessel(x_bild_key)
    m = _mandant_pflicht(mandant)
    zeilen = _lesen(lambda:
        f"SELECT dateiname FROM marketing.marken_unterlagen WHERE mandant = {lit(m)} ORDER BY dateiname")
    return {"namen": [z["dateiname"] for z in zeilen
                      if isinstance(z, dict) and unterlagen_ablage._name_ok(z.get("dateiname"))]}


# Video-Setup je Marke (117): video_setup importiert aus diesem Modul, deshalb steht der Import hier unten, nach allen
# Routen. video_setup haengt dabei seine Router an pult_router und arbeiter_router an (/api/pult/video-setup,
# /api/marke/arbeiter/video-setup); server.py bindet nur diese beiden ein. marke_loeschen nutzt den Namen auch.
from spaces.marketing.api import video_setup  # noqa: E402

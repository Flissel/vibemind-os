"""Chat- und Export-Routen des Gestaltungs-Agenten (sales-claw Spec
2026-10-02-newsletter-gestaltung-und-agent-design.md §4, §6).
  /api/pult/inhalte/{iid}/chat|export  Sales-Oberflaeche (X-Pult-Key, pult._schluessel)
  /api/chat/arbeiter/*                 Chat-Arbeiter am PC (X-Bild-Key, bilder._bild_schluessel)
Regeln (ein laufender Auftrag je Inhalt, Sperre, Vergabe) stehen in den DB-Funktionen
aus 060; hier nur Formen, Rechnen (Pillow), Dateiablage und Weitergabe.
Live-Lauf (Spec 2026-10-02-newsletter-agent-live-design.md §2/§3, Migration 061):
Zwischenstand und Stopp; gestoppte Auftraege schliesst der Arbeiter
(/gestoppt) oder nach 15 s die VM beim naechsten Stand-Abruf ab.
Mehrere Runden (Spec 2026-10-09-editor-parallele-runden-design.md, Migration 067): bis zu 3 laufen, 5 warten;
fertig/gestoppt speichern auf `basis` (Nachspielen am PC), ein verlorenes Rennen meldet {"status": "veraltet"}."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
import uuid
from collections.abc import Callable

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.bilder import (_BILDTYP, _PLATZ, VORLAGEN_MAX as BILD_VORLAGEN_MAX, _agent_schluessel,
                                         _anlegen, _auftrag_id, _bild_schluessel, _im_ordner, _ordner)
from spaces.marketing.api.gestaltung import aufraeumen_falls_faellig, gestaltungen_rechnen, quellen
from spaces.marketing.api.pult import (COLLAGE_IST_NICHT, _STATUS, _auswahl, _erzeugt_ordner, _laden_lesen,
                                       _lesen, _lesen_einer, _mandant, _medien_datei, _schluessel, _schreiben,
                                       _uuid_oder_404, lit, mit_formatsperre)
from spaces.marketing.api.medien_mandant import ist_fremd, sicht, zuordnen_fuer_inhalt
from spaces.marketing.claw import gestaltung, schoenheit, seite, vorlagen_marke

log = logging.getLogger(__name__)
pult_router = APIRouter(prefix="/api/pult")
arbeiter_router = APIRouter(prefix="/api/chat/arbeiter")
agent_router = APIRouter(prefix="/api/agent/inhalte")

FRIST = "5 minutes"
NACHRICHT_MAX = 2000
GERAETE = {"handy": "hoch", "tablet": "quadrat", "pc": "quer"}
EXPORT_MAX = 4 * 1024 * 1024
FLAECHEN_MAX = 20
BILDAUFTRAEGE_MAX = 10
MEDIEN_MAX = 500
DATEI_BREITE_MAX, DATEI_HOEHE_MAX, DATEI_KANTE_MIN = 1200, 20000, 64
NICHT_UMGESETZT = "Das habe ich nicht umsetzen können: "
ZWISCHENSTAND_KOERPER_MAX = 300 * 1024    # ganzer Body; die Bloecke selbst prueft die DB (<= 256 KB)
SCHRITT_MAX = 80
SPUR_DENKEN_MAX = 20_100
SPUR_SCHRITTE_MAX = 60
SPUR_SCHRITT_MAX = 200
SPUR_KOERPER_MAX = 256 * 1024
HINWEISE_MAX, HINWEIS_MAX = 40, 300
LAUFEND = ("offen", "in_arbeit")
STOPPS_JE_ABRUF = 2                        # Rechnen kostet; der Rest kommt beim naechsten Abruf
STOPP_ARTEN = ("behalten", "verwerfen")
STOPP_UNGUELTIG = "Zwischenstand nicht übernommen: "
STOPP_GESPEICHERT = "Inzwischen gespeichert – Zwischenstand verworfen"
COLLAGE_BLOECKE = "Das ist ein Collage-Newsletter – Blöcke werden nicht übernommen"   # Wortlaut wie 080
_ENTWURF = re.compile(r"gs-[0-9a-f]{12}\.jpg")                                   # nur fullmatch
_MEDIEN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.(png|jpe?g|gif|webp)")   # DB-URL-Regex ohne medien:
# nur Arbeiter-Medienroute und Anhaenge: wie _MEDIEN_NAME, dazu Dokumente (Medienliste/DB bleiben bilderrein)
# Nur die Endung gross/klein-unabhaengig (Handyfotos: IMG_1234.JPG); der Zeichensatz davor bleibt streng.
_ARBEITER_DATEI = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.(?i:png|jpe?g|gif|webp|pdf|docx|pptx|txt|md)")
_DOK_TYP = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
_KONTEXT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
KONTEXT_MAX = 4096
AUSWAHL_MAX, ANHAENGE_MAX, KURZ_MAX = 8, 5, 80
_EXPORT_NAME = re.compile(r"([a-z0-9-]{1,60})-(handy|tablet|pc)\.jpg")
_MEDIEN_VERWEIS = re.compile(r'"medien:([^"\\]{1,200})"')
BILD_FREMD = "Bild nicht verfügbar: "
ZUORDNUNG_FEHLT = "Bildzuordnung nicht erreichbar"
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def slug(titel: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (titel or "").lower().translate(_UMLAUTE)).strip("-")
    return s[:60].strip("-") or "newsletter"


# ─── Pult ───────────────────────────────────────────────────────────────


def _nachricht_und_kontext(payload: dict) -> tuple[str, dict]:
    nachricht = payload.get("nachricht")
    if not isinstance(nachricht, str) or not nachricht.strip():
        raise HTTPException(422, "Ohne Nachricht kein Auftrag")
    if len(nachricht) > NACHRICHT_MAX:
        raise HTTPException(422, "Die Nachricht ist zu lang (höchstens 2000 Zeichen)")
    kontext = payload.get("kontext") or {}
    if not isinstance(kontext, dict):
        raise HTTPException(422, "kontext muss ein Objekt sein")
    if len(json.dumps(kontext, ensure_ascii=False).encode("utf-8")) > KONTEXT_MAX:
        raise HTTPException(422, "kontext ist zu groß (höchstens 4 KB)")
    _auswahl_pruefen(kontext.get("auswahl"))
    if kontext.get("anhaenge") is not None:
        _anhaenge_pruefen(kontext["anhaenge"])
    return nachricht, kontext


def _auswahl_pruefen(auswahl) -> None:
    if auswahl is None or isinstance(auswahl, str):   # Altform
        return
    if not isinstance(auswahl, list) or len(auswahl) > AUSWAHL_MAX:
        raise HTTPException(422, f"kontext.auswahl: höchstens {AUSWAHL_MAX} Elemente")
    for e in auswahl:
        if not isinstance(e, dict) or e.get("art") not in ("block", "ebene"):
            raise HTTPException(422, "kontext.auswahl: art muss block oder ebene sein")
        for feld in ("id", "flaeche"):
            w = e.get(feld)
            if (feld == "id" or w is not None) and not (isinstance(w, str) and _KONTEXT_ID.fullmatch(w)):
                raise HTTPException(422, f"kontext.auswahl: {feld} ungültig")
        kurz = e.get("kurz", "")
        if not isinstance(kurz, str) or len(kurz) > KURZ_MAX:
            raise HTTPException(422, f"kontext.auswahl: kurz höchstens {KURZ_MAX} Zeichen")


def _anhaenge_pruefen(anhaenge) -> None:
    if not isinstance(anhaenge, list) or len(anhaenge) > ANHAENGE_MAX:
        raise HTTPException(422, f"kontext.anhaenge: höchstens {ANHAENGE_MAX} Anhänge")
    for e in anhaenge:
        if not isinstance(e, dict) or e.get("art") not in ("bild", "dokument"):
            raise HTTPException(422, "kontext.anhaenge: art muss bild oder dokument sein")
        n = e.get("name")
        if not (isinstance(n, str) and _ARBEITER_DATEI.fullmatch(n)):
            raise HTTPException(422, "kontext.anhaenge: Dateiname ungültig")


def _chat_senden(i: str, nachricht: str, kontext: dict) -> dict:
    """Chat-Runde anlegen (Editor und Agent), fuer Bloecke wie fuer Collagen (Stufe 3: der Chat-Arbeiter
    bearbeitet auch format 'seite'). Einreichen, Versand, /bloecke und /vorlage bleiben formatgesperrt."""
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_chat_senden({lit(i)}::uuid, {lit(nachricht)}, "
        f"{lit(json.dumps(kontext, ensure_ascii=False))}::jsonb) AS s")
    s = zeile.get("s") or {}
    return {"auftrag": str(s.get("id")), "status": "wartet" if s.get("status") == "wartet" else "offen"}


@pult_router.post("/inhalte/{iid}/chat")
def chat_anlegen(iid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    nachricht, kontext = _nachricht_und_kontext(payload)
    return _chat_senden(i, nachricht, kontext)


# ─── Agent (20.10.2026) ──────────────────────────────────────────────────
# Ein Agent (marketing-claw / Sidecar :8130) loest denselben Chat-Auftrag aus wie der Editor - mit dem
# Agent-Schluessel statt des Betreiber-Schluessels. Ausgefuehrt wird unveraendert im Chat-Arbeiter am PC;
# Sperre, Runden und Fassungen (jede Aenderung eine neue Fassung mit Rueckgaengig) regeln die DB-Funktionen.
# Editor-Kontext (Auswahl, Anhaenge, Fenster) gibt es fuer Agenten nicht; der Auftrag traegt {"von": "agent"}.


@agent_router.get("")
def agent_newsletter(firma: str | None = None, status: str | None = None, x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _mandant(firma)
    s = _auswahl(status, _STATUS, "status")
    wo = [f"mandant = {lit(m)}", "art = 'newsletter'"] + ([f"status = {lit(s)}"] if s else [])
    return {"inhalte": _lesen(lambda:
        "SELECT id, titel, status, erstellt_am::text AS erstellt_am, "
        "  (SELECT max(f.fassung) FROM marketing.inhalt_fassungen f WHERE f.inhalt = i.id) AS fassung "
        f"FROM marketing.inhalte i WHERE {' AND '.join(wo)} ORDER BY erstellt_am DESC LIMIT 50")}


@agent_router.post("/{iid}/chat")
def agent_chat_anlegen(iid: str, payload: dict = Body(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    i = _uuid_oder_404(iid)
    nachricht, _ = _nachricht_und_kontext({"nachricht": payload.get("nachricht")})
    return _chat_senden(i, nachricht, {"von": "agent"})


@agent_router.get("/{iid}/chat")
def agent_chat_stand(iid: str, x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    i = _uuid_oder_404(iid)
    return {"auftraege": _lesen(lambda:
        "SELECT id, status, nachricht, antwort, fassung_vorher, fassung_nachher, erstellt_am::text AS erstellt_am "
        f"FROM marketing.chat_auftraege WHERE inhalt = {lit(i)}::uuid ORDER BY erstellt_am DESC LIMIT 5")}


@pult_router.get("/inhalte/{iid}/chat")
def chat_stand(iid: str, x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    _schreiben(lambda: f"SELECT marketing.pult_chat_aufraeumen({lit(i)}::uuid) IS NULL AS ok")
    _stopps_abschliessen()
    verlauf = _lesen(lambda:
        "SELECT * FROM (SELECT id, art, nachricht, antwort, status, hinweise, ergebnis, fassung_vorher, "
        "fassung_nachher, coalesce(denken, '') AS denken, coalesce(schritte, '[]'::jsonb) AS schritte, "
        "schritt, schritt_nr, stopp, marketing.pult_chat_bild_hinweise(ergebnis) AS bild_hinweise, "
        "erstellt_am::text AS erstellt_am, erstellt_am AS sortiert_am "
        f"FROM marketing.chat_auftraege WHERE inhalt = {lit(i)}::uuid "
        "ORDER BY erstellt_am DESC LIMIT 30) q ORDER BY sortiert_am")
    for z in verlauf:
        z.pop("sortiert_am", None)
        z["denken"], z["schritte"] = z.get("denken") or "", z.get("schritte") or []
        z["schritt"], z["schritt_nr"] = z.get("schritt") or "", int(z.get("schritt_nr") or 0)
        z["bild_hinweise"] = z.get("bild_hinweise") or []
    neueste = (_lesen_einer(lambda:
        f"SELECT max(fassung) AS n FROM marketing.inhalt_fassungen WHERE inhalt = {lit(i)}::uuid") or {}).get("n")
    # Live-Zwischenstand nur bei genau einer laufenden Runde (Spec §2); bei mehreren wechselt die Flaeche erst
    # beim Fertigwerden. Baut die eine auf einer aelteren Fassung auf (eine andere Runde hat inzwischen gespeichert,
    # nachgespielt wird erst beim Fertigwerden), zeigte ihr Zwischenstand die neueste Fassung ohne deren Aenderung.
    laufend = [z for z in verlauf if z.get("status") in LAUFEND]
    live = None
    if (len(laufend) == 1 and laufend[0].get("status") == "in_arbeit" and laufend[0].get("art") == "chat"
            and laufend[0].get("fassung_vorher") == neueste):
        z = laufend[0]
        zs = _lesen_einer(lambda:
            f"SELECT zwischenstand FROM marketing.chat_auftraege WHERE id = {lit(str(z['id']))}::uuid") or {}
        live = {"schritt": z["schritt"], "schritt_nr": z["schritt_nr"], "zwischenstand": zs.get("zwischenstand"),
                "stopp": z.get("stopp"), "denken": z["denken"], "schritte": z["schritte"]}
    return {"laeuft": any(z.get("status") in LAUFEND + ("wartet",) for z in verlauf), "verlauf": verlauf,
            "live": live, "neueste_fassung": neueste}


@pult_router.post("/inhalte/{iid}/chat/stopp")
def chat_stoppen(iid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    """Laeuft inzwischen ein anderer als der mitgegebene Auftrag, passiert nichts ({veraltet: true})."""
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    art, auftrag = payload.get("art"), payload.get("auftrag")
    if art not in STOPP_ARTEN:
        raise HTTPException(422, "art muss behalten oder verwerfen sein")
    if auftrag is not None and not isinstance(auftrag, str):
        raise HTTPException(422, "auftrag muss eine Auftrags-ID sein")
    if auftrag is not None:
        try:
            auftrag = str(uuid.UUID(auftrag))
        except ValueError:
            raise HTTPException(422, "auftrag muss eine Auftrags-ID sein")
    a = f"{lit(auftrag)}::uuid" if auftrag is not None else "NULL"
    s = _schreiben(lambda: f"SELECT marketing.pult_chat_stoppen({lit(i)}::uuid, {lit(art)}, {a}) AS s").get("s") or {}
    erg = {"abgeschlossen": bool(s.get("abgeschlossen"))}
    if s.get("veraltet"):
        erg["veraltet"] = True
    return erg


@pult_router.post("/inhalte/{iid}/chat/rueckgaengig")
def chat_rueckgaengig(iid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    a = payload.get("auftrag")
    if not isinstance(a, str):
        raise HTTPException(422, "auftrag fehlt")
    a = _auftrag_id(a)
    z = _lesen_einer(lambda:
        "SELECT a.fassung_vorher, a.fassung_nachher, f.bloecke, f.format, f.seite, "
        "coalesce(f.felder->>'betreff', '') AS betreff, "
        "coalesce(f.felder->>'vorschautext', '') AS vorschautext, "
        "(SELECT max(fassung) FROM marketing.inhalt_fassungen WHERE inhalt = a.inhalt) AS neueste "
        "FROM marketing.chat_auftraege a JOIN marketing.inhalt_fassungen f "
        "ON f.inhalt = a.inhalt AND f.fassung = a.fassung_vorher "
        f"WHERE a.id = {lit(a)}::uuid AND a.inhalt = {lit(i)}::uuid "
        "AND a.status = 'fertig' AND a.fassung_nachher IS NOT NULL")
    if not z:
        raise HTTPException(422, "Dieser Auftrag hat nichts geändert, das sich rückgängig machen ließe")
    if z.get("format") == "seite":
        return _rueckgaengig_seite(i, z)
    if not isinstance(z.get("bloecke"), dict):
        raise HTTPException(422, "Die vorige Fassung hat keine Blöcke")
    if z.get("fassung_nachher") != z.get("neueste"):
        raise HTTPException(422, "Seitdem gibt es eine neuere Fassung – Rückgängig ist nicht mehr möglich.")
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_bloecke_speichern({lit(i)}::uuid, {int(z['neueste'])}, {lit(z['betreff'])}, "
        f"{lit(z['vorschautext'])}, {lit(json.dumps(z['bloecke'], ensure_ascii=False))}::jsonb, "
        "'betreiber', false) AS fassung")
    return {"fassung": int(zeile["fassung"])}


def _rueckgaengig_seite(i: str, z: dict) -> dict:
    """Collage: die Seite der Fassung vor der Runde als neue Fassung (wie der Block-Weg, Urheber betreiber).
    Nur solange die neueste Fassung eine Collage ist (mit_formatsperre, dieselbe Abfrage)."""
    if not isinstance(z.get("seite"), dict):
        raise HTTPException(422, "Die vorige Fassung hat keine Seite")
    if z.get("fassung_nachher") != z.get("neueste"):
        raise HTTPException(422, "Seitdem gibt es eine neuere Fassung – Rückgängig ist nicht mehr möglich.")
    zeile = mit_formatsperre(i, lambda:
        f"marketing.pult_seite_speichern({lit(i)}::uuid, {int(z['neueste'])}, {lit(z['betreff'])}, "
        f"{lit(z['vorschautext'])}, {lit(json.dumps(z['seite'], ensure_ascii=False))}::jsonb, "
        "'betreiber', false)", collage=True, grund=COLLAGE_IST_NICHT)
    return {"fassung": int(zeile["fassung"])}


def _inhalt_lesen(i: str) -> dict:
    z = _lesen_einer(lambda:
        "SELECT i.titel, f.bloecke FROM marketing.inhalte i LEFT JOIN LATERAL ("
        "SELECT bloecke FROM marketing.inhalt_fassungen WHERE inhalt = i.id ORDER BY fassung DESC LIMIT 1) f ON true "
        f"WHERE i.id = {lit(i)}::uuid")
    if not z:
        raise HTTPException(404, "Unbekannter Inhalt")
    return z


def _flaechen(payload_wert, bloecke) -> dict[str, dict]:
    """Block-ids -> Gestaltung; 422 bei Form-Fehler oder wenn ein Block keine Flaeche ist."""
    if not isinstance(payload_wert, list) or len(payload_wert) > FLAECHEN_MAX:
        raise HTTPException(422, f"flaechen muss eine Liste mit hoechstens {FLAECHEN_MAX} Block-IDs sein")
    bloecke = bloecke if isinstance(bloecke, dict) else {}
    erg: dict[str, dict] = {}
    for bid in payload_wert:
        if not isinstance(bid, str) or not _PLATZ.fullmatch(bid):
            raise HTTPException(422, "flaechen muss Block-IDs enthalten")
        b = bloecke.get(bid)
        props = ((b or {}).get("data") or {}).get("props") if isinstance(b, dict) else None
        g = props.get("gestaltung") if isinstance(props, dict) and b.get("type") == "Image" else None
        if not isinstance(g, dict):
            raise HTTPException(422, f"{bid} ist keine Fläche")
        erg[bid] = g
    return erg


def _geraet_gestaltung(bid: str, g: dict, geraet: str) -> dict:
    try:
        return gestaltung.umformatieren(g, GERAETE[geraet])
    except gestaltung.GestaltungFehler as e:
        raise HTTPException(422, f"{bid}: {e}")


@pult_router.post("/inhalte/{iid}/export/vorschau")
def export_vorschau(iid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    flaechen = _flaechen(payload.get("flaechen"), _inhalt_lesen(i).get("bloecke"))
    ordner, erg = _ordner(), {}
    for bid, g in flaechen.items():
        erg[bid] = {}
        for geraet in GERAETE:
            try:
                erg[bid][geraet] = gestaltung.rechnen(_geraet_gestaltung(bid, g, geraet), quellen(), ordner)["url"]
            except gestaltung.GestaltungFehler as e:
                raise HTTPException(422, f"{bid}: {e}")
    aufraeumen_falls_faellig()
    return {"flaechen": erg}


def _jpeg(bild, grenze: int = EXPORT_MAX) -> bytes:
    for q in range(88, 63, -6):
        puffer = io.BytesIO()
        bild.save(puffer, "JPEG", quality=q, optimize=True)
        if puffer.tell() <= grenze:
            return puffer.getvalue()
    raise HTTPException(422, "Bild wird zu groß (über 4 MB)")


def _sichtbar_ablegen(ordner: str, stamm: str, roh: bytes) -> str:
    """Legt roh als <stamm>.jpg sichtbar ab; vorhandene Namen (in jedem Medienordner)
    bekommen -2, -3 ... os.link reserviert den Namen atomar (kein Ueberschreiben)."""
    fd, tmp = tempfile.mkstemp(dir=ordner, suffix=".teil")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        os.chmod(tmp, 0o644)
        andere = [o for o in quellen() if os.path.realpath(o) != os.path.realpath(ordner)]
        for n in range(1, 1000):
            name = f"{stamm}.jpg" if n == 1 else f"{stamm}-{n}.jpg"
            if any(os.path.exists(os.path.join(o, name)) for o in andere):
                continue
            try:
                os.link(tmp, os.path.join(ordner, name))
            except FileExistsError:
                continue
            return name
    except OSError:
        raise HTTPException(503, "Bild konnte nicht abgelegt werden")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    raise HTTPException(422, "Kein freier Dateiname mehr")


def _ablegen_und_zuordnen(ordner: str, iid: str, stuecke: list[tuple[str, bytes]]) -> list[str]:
    """Legt die Dateien ab und ordnet sie dem Mandanten des Inhalts zu. Fail-closed: scheitert
    eines von beiden, werden die eben abgelegten Dateien geloescht (sonst blieben sie ohne
    Zuordnung = Gemeinsam liegen) und der Fehler weitergeworfen."""
    namen: list[str] = []
    try:
        for stamm, roh in stuecke:
            namen.append(_sichtbar_ablegen(ordner, stamm, roh))
        if namen:
            zuordnen_fuer_inhalt(iid, namen)
    except Exception:
        for n in namen:
            try:
                os.remove(os.path.join(ordner, n))
            except OSError:
                pass
        raise
    return namen


def export_ausfuehren(i: str, flaechen_ids: list[str], newsletter: bool) -> dict:
    """Kern des Exports (Route /export und Freigabe): Flaechen x 3 Geraete rechnen, optional den
    Newsletter-Export-Auftrag anlegen, Dateien ablegen und der Firma zuordnen. Wirft HTTPException.
    -> {"dateien": [...], "auftrag": id|None}"""
    z = _inhalt_lesen(i)
    s = slug(z.get("titel") or "")
    flaechen = _flaechen(flaechen_ids, z.get("bloecke"))
    ordner = _ordner()
    # erst alles rechnen (ein Fehler laesst nichts zurueck), dann Auftrag, dann Dateien
    fertig: list[tuple[str, bytes]] = []
    for bid, g in flaechen.items():
        for geraet in GERAETE:
            try:
                bild, _ = gestaltung.bild_rechnen(_geraet_gestaltung(bid, g, geraet), quellen())
            except gestaltung.GestaltungFehler as e:
                raise HTTPException(422, f"{bid}: {e}")
            fertig.append((f"{s}-{bid}-{geraet}", _jpeg(bild)))
    auftrag = None
    if newsletter:
        kontext = {"geraete": list(GERAETE), "slug": s}
        zeile = _schreiben(lambda:
            f"SELECT marketing.pult_chat_anlegen({lit(i)}::uuid, 'export', '', "
            f"{lit(json.dumps(kontext, ensure_ascii=False))}::jsonb) AS id")
        auftrag = str(zeile["id"])
    return {"dateien": _ablegen_und_zuordnen(ordner, i, fertig), "auftrag": auftrag}


@pult_router.post("/inhalte/{iid}/export")
def export(iid: str, payload: dict = Body(...), x_pult_key: str | None = Header(None)):
    _schluessel(x_pult_key)
    i = _uuid_oder_404(iid)
    if payload.get("bestaetigt") is not True:
        raise HTTPException(422, "Export nur mit Bestätigung")
    newsletter = payload.get("newsletter", False)
    if not isinstance(newsletter, bool):
        raise HTTPException(422, "newsletter muss true oder false sein")
    roh_flaechen = payload.get("flaechen", [])
    if not newsletter and not roh_flaechen:
        raise HTTPException(422, "Nichts zum Exportieren ausgewählt")
    return export_ausfuehren(i, roh_flaechen, newsletter)


# ─── Arbeiter ───────────────────────────────────────────────────────────


def _in_arbeit(a: str, status_sonst: int = 409) -> dict:
    """Auftrag lesen; nur in_arbeit mit gueltiger Vergabe zaehlt (sonst 404/status_sonst). format = Format der
    neuesten Fassung des Inhalts (Collage: keine Bloecke uebernehmen)."""
    z = _lesen_einer(lambda:
        "SELECT inhalt, art, status, kontext, coalesce(vergeben_bis > now(), false) AS gueltig, "
        "(SELECT mandant FROM marketing.inhalte WHERE id = chat_auftraege.inhalt) AS mandant, "
        "(SELECT f.format FROM marketing.inhalt_fassungen f WHERE f.inhalt = chat_auftraege.inhalt "
        "ORDER BY f.fassung DESC LIMIT 1) AS format "
        f"FROM marketing.chat_auftraege WHERE id = {lit(a)}::uuid")
    if not z:
        raise HTTPException(404, "Unbekannter Auftrag")
    if z.get("status") != "in_arbeit" or not z.get("gueltig"):
        raise HTTPException(status_sonst, "Auftrag ist nicht (mehr) in Arbeit")
    return z


def _medien(sichtbar: Callable[[str], bool]) -> list[str]:
    namen: set[str] = set()
    for o in quellen():
        try:
            eintraege = os.listdir(o)
        except OSError:
            continue
        for n in eintraege:
            if (_MEDIEN_NAME.fullmatch(n) and not _ENTWURF.fullmatch(n) and os.path.isfile(os.path.join(o, n))
                    and sichtbar(n)):
                namen.add(n)
    return sorted(namen)[:MEDIEN_MAX]   # erst filtern, dann kappen


def _rueckmeldungen_offen(inhalt) -> list[dict]:
    """Offene Rueckmeldungen aus der Freigabe (gehen bei jeder Chat-Bitte an den Agenten).
    Wirft nie: der Auftrag ist schon vergeben, ein Lesefehler darf ihn nicht kosten."""
    if not inhalt:
        return []
    try:
        zeilen = _lesen(lambda:
            "SELECT r.text, r.von, r.am::text AS am, r.fassung FROM marketing.rueckmeldungen r "
            f"WHERE r.inhalt = {lit(str(inhalt))}::uuid AND r.erledigt_am IS NULL ORDER BY r.am")
    except HTTPException as e:
        log.warning("Offene Rueckmeldungen nicht lesbar: %s", e.detail)
        return []
    return [z for z in zeilen if isinstance(z, dict)]


def _markenlogos(mandant) -> tuple[str | None, str | None]:
    """Logo und dunkle Fassung aus dem Standard-Layout (Spiegel der Marke) als Mediendateien der Firma ablegen
    -> ("medien:logo-<firma>-<hash>.png" | None, dito | None). Wirft nie: der Auftrag ist schon vergeben."""
    if not isinstance(mandant, str) or not mandant:
        return None, None
    try:
        laden = _laden_lesen(mandant)
    except HTTPException as e:
        log.warning("Markenlogo nicht lesbar: %s", e.detail)
        return None, None
    ordner = _erzeugt_ordner()
    logo = vorlagen_marke.logo_ablegen(laden.get("gestalt"), mandant, ordner)
    dunkel = vorlagen_marke.logo_ablegen(laden.get("gestalt"), mandant, ordner, "logo_dunkel") if logo else None
    return logo, dunkel


KOMPOSITION_MIN_EBENEN = 3     # leere Startseiten und Proben zaehlen nicht als Komposition
_KOMP_FELDER = ("art", "x", "y", "breite", "hoehe", "drehung")
_KOMP_ZUSATZ = {"text": ("rolle", "groesse"), "form": ("form",)}


def _komposition_kurzform(s) -> dict | None:
    """Nur was komposition_kurz braucht: hoehe, hintergrund und je Ebene Lage und Mass (art, x, y, breite, hoehe,
    drehung; Text zusaetzlich rolle, groesse und laenge = Zeichenzahl statt des Textes, Form zusaetzlich form).
    None, wenn die Seite unlesbar ist oder weniger als KOMPOSITION_MIN_EBENEN Ebenen hat."""
    if not isinstance(s, dict) or not isinstance(s.get("ebenen"), list):
        return None
    ebenen = []
    for e in s["ebenen"]:
        if not isinstance(e, dict):
            continue
        k = {f: e[f] for f in _KOMP_FELDER if f in e}
        for f in _KOMP_ZUSATZ.get(e.get("art"), ()):
            if f in e:
                k[f] = e[f]
        if e.get("art") == "text" and isinstance(e.get("text"), str):
            k["laenge"] = len(e["text"])
        ebenen.append(k)
    if len(ebenen) < KOMPOSITION_MIN_EBENEN:
        return None
    return {"hoehe": s.get("hoehe"), "hintergrund": s.get("hintergrund"), "ebenen": ebenen}


def _kompositionen(mandant, inhalt) -> list:
    """Seiten der letzten Collagen derselben Firma ohne die aktuelle (Abwechslung, 080), gekuerzt auf die
    Kurzform (_komposition_kurzform). Wirft nie: der Auftrag ist schon vergeben, ohne Kompositionen arbeitet
    der Assistent trotzdem."""
    if not isinstance(mandant, str) or not mandant or not inhalt:
        return []
    try:
        z = _lesen_einer(lambda:
            f"SELECT marketing.pult_seite_kompositionen({lit(mandant)}, {lit(str(inhalt))}::uuid) AS k")
    except HTTPException as e:
        log.warning("Kompositionen nicht lesbar: %s", e.detail)
        return []
    k = (z or {}).get("k")
    aus = []
    for x in k if isinstance(k, list) else []:
        kurz = _komposition_kurzform(x.get("seite")) if isinstance(x, dict) else None
        if kurz is not None:
            aus.append({"inhalt": x.get("inhalt"), "seite": kurz})
    return aus


@arbeiter_router.post("/naechster")
def arbeiter_naechster(x_bild_key: str | None = Header(None)):
    """Vergibt die naechste Runde. Ist die Basisfassung eine Collage, traegt der Auftrag format 'seite', die Seite
    und die Kompositionen; Format und Seite kommen aus DERSELBEN Abfrage (pult_chat_naechster laeuft genau einmal:
    MATERIALIZED). Sonst format 'bloecke', der Auftrag bleibt wie bisher."""
    _bild_schluessel(x_bild_key)
    zeile = _schreiben(lambda:
        f"WITH x AS MATERIALIZED (SELECT marketing.pult_chat_naechster({lit(FRIST)}::interval) AS a) "
        "SELECT CASE WHEN n.format = 'seite' THEN x.a || jsonb_build_object('format', 'seite', 'seite', n.seite) "
        "ELSE x.a END AS a FROM x LEFT JOIN marketing.inhalt_fassungen n "
        "ON n.inhalt = (x.a->>'inhalt')::uuid AND n.fassung = (x.a->>'fassung')::int")
    a = zeile.get("a")
    if isinstance(a, dict) and a.get("id"):
        if a.get("format") != "seite":
            a["format"] = "bloecke"
        m = a.get("mandant")
        try:
            s = sicht(m)
            a["medien"] = _medien(lambda n: not ist_fremd(n, m, s))
            a["mandant_name"] = s["name"]
        except HTTPException:      # der Auftrag ist schon vergeben: nie scheitern lassen, nur ohne Bilder
            a["medien"] = []
            a["mandant_name"] = m
            a["medien_hinweis"] = ZUORDNUNG_FEHLT
        a["rueckmeldungen_offen"] = _rueckmeldungen_offen(a.get("inhalt"))
        if a["format"] == "seite":
            a["kompositionen"] = _kompositionen(m, a.get("inhalt"))
        a["markenlogo"], a["markenlogo_dunkel"] = _markenlogos(m)
        vorne = [x[len("medien:"):] for x in (a["markenlogo"], a["markenlogo_dunkel"]) if x]
        if vorne:
            a["medien"] = vorne + [n for n in a.get("medien") or [] if n not in vorne]
        antwort = {"auftrag": a}
    else:
        antwort = {"auftrag": None}
    _stopps_abschliessen()             # auch ohne offenen Editor; wirft nie
    return antwort


@arbeiter_router.post("/{aid}/weiter")
def arbeiter_weiter(aid: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_chat_verlaengern({lit(a)}::uuid, {lit(FRIST)}::interval) AS ok")
    return {"ok": bool(zeile.get("ok"))}


@arbeiter_router.get("/{aid}/neueste")
def arbeiter_neueste(aid: str, x_bild_key: str | None = Header(None)):
    """Neueste Fassung des Entwurfs fuer das Nachspielen (Spec 2026-10-09 §1); nur fuer einen Auftrag in Arbeit."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    job = _in_arbeit(a)
    z = _lesen_einer(lambda:
        "SELECT fassung, bloecke, format, seite FROM marketing.inhalt_fassungen "
        f"WHERE inhalt = {lit(str(job['inhalt']))}::uuid ORDER BY fassung DESC LIMIT 1")
    if z and z.get("format") == "seite":
        if not isinstance(z.get("seite"), dict):
            raise HTTPException(409, "Die Collage hat keine Seite")
        return {"fassung": int(z["fassung"]), "seite": z["seite"]}
    if not z or not isinstance(z.get("bloecke"), dict):
        raise HTTPException(409, "Der Newsletter hat keine Blöcke")
    return {"fassung": int(z["fassung"]), "bloecke": z["bloecke"]}


def _fremde_neu(a: str, job: dict, bloecke: dict, basis: int | None = None, spalte: str = "bloecke") -> str | None:
    """Verweist die neue Fassung auf ein Bild einer anderen Firma, das die Basisfassung nicht
    schon hatte? Altbestand bleibt unbeanstandet (sonst waere jede Aenderung blockiert).
    spalte: woraus die Basisfassung gelesen wird - "bloecke" oder "seite" (Collage)."""
    if spalte not in ("bloecke", "seite"):
        raise ValueError(spalte)
    verweise = set(_MEDIEN_VERWEIS.findall(json.dumps(bloecke, ensure_ascii=False)))
    if not verweise:
        return None
    m = job.get("mandant")
    s = sicht(m)
    fremd = {n for n in verweise if ist_fremd(n, m, s)}
    if not fremd:
        return None
    bedingung = f"f.fassung = {int(basis)}" if basis is not None else "f.fassung = a.fassung_vorher"
    alt_dok = _lesen_einer(lambda:
        f"SELECT f.{spalte} FROM marketing.chat_auftraege a JOIN marketing.inhalt_fassungen f "
        f"ON f.inhalt = a.inhalt AND {bedingung} WHERE a.id = {lit(a)}::uuid")
    alt = set(_MEDIEN_VERWEIS.findall(json.dumps((alt_dok or {}).get(spalte), ensure_ascii=False)))
    rest = fremd - alt
    return BILD_FREMD + ", ".join(sorted(rest)) if rest else None


def _zurueck(a: str, antwort: str) -> dict:
    zeile = _schreiben(lambda:
        f"SELECT marketing.pult_chat_zurueck({lit(a)}::uuid, {lit(antwort[:4000])}) AS s")
    return {"status": zeile.get("s")}


def _gestaltung_fehler(bloecke: dict) -> str | None:
    for bid, b in bloecke.items():
        if not isinstance(b, dict) or b.get("type") != "Image":
            continue
        props = (b.get("data") or {}).get("props") if isinstance(b.get("data"), dict) else None
        if isinstance(props, dict) and props.get("gestaltung") is not None:
            try:
                gestaltung.pruefen(props["gestaltung"])
            except gestaltung.GestaltungFehler as e:
                return f"{bid}: {e}"
    return None


def _bloecke_fehler(bloecke: dict) -> str | None:
    z = _lesen_einer(lambda:
        f"SELECT marketing.pult_bloecke_fehler({lit(json.dumps(bloecke, ensure_ascii=False))}::jsonb) AS f")
    if z is None:
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    return z.get("f") or None


def _logo_einpassen(bloecke: dict) -> dict:
    """Markenlogo (Block marke_logo, Rolle "logo") mit den echten Dateimassen in seinen Kasten einpassen, wie beim
    Anlegen aus einer Vorlage. Paket C2: logo_einsetzen kennt die Datei nicht und setzt nur den Kasten der Vorlagen.
    Idempotent; ohne Logo-Block oder Datei bleibt alles, wie es ist."""
    props = (((bloecke.get("marke_logo") or {}).get("data") or {}).get("props") or {}) if isinstance(bloecke, dict) else {}
    url = props.get("url") if isinstance(props, dict) else None
    if not isinstance(url, str) or not url.startswith("medien:"):
        return bloecke
    masse = vorlagen_marke.logo_masse(_medien_datei(url, _erzeugt_ordner()))
    return vorlagen_marke.logo_einpassen(bloecke, masse) if masse else bloecke


def _rechnen_und_pruefen(bloecke: dict) -> tuple[dict | None, list[str], str | None]:
    """Weg einer neuen Fassung (fertig und Stopp-Behalten): Flaechen rechnen, Validator,
    Schoenheit als Hinweise. -> (bloecke, hinweise, None) oder (None, [], fehler)."""
    try:
        bloecke, h = gestaltungen_rechnen(bloecke)
    except gestaltung.GestaltungFehler as e:
        return None, [], str(e)
    bloecke = _logo_einpassen(bloecke)
    fehler = _bloecke_fehler(bloecke)
    if fehler:
        return None, [], str(fehler)
    return bloecke, h + [b["satz"] for b in schoenheit.bloecke_pruefen(bloecke)], None


def _seite_pflicht(wert) -> dict:
    """Seite des Arbeiters durch seite.pruefen (Seitenregeln wie Stufe 1); weiter geht das normalisierte
    Dokument. Fehler -> 422 mit dem deutschen Grund, vor jeder Abfrage."""
    try:
        return seite.pruefen(wert)
    except seite.SeiteFehler as e:
        raise HTTPException(422, str(e))


def _bloecke_oder_seite(payload: dict, pflicht: bool) -> tuple[dict | None, dict | None]:
    """(bloecke, seite) aus dem Body: hoechstens einer der beiden Schluessel, bei pflicht genau einer.
    Eine Seite kommt geprueft und normalisiert zurueck (Collage: kein Rechnen, Validator, keine Schoenheit)."""
    bloecke, roh = payload.get("bloecke"), payload.get("seite")
    if bloecke is not None and roh is not None:
        raise HTTPException(422, "Nur bloecke oder seite, nicht beides")
    if roh is not None:
        return None, _seite_pflicht(roh)
    if pflicht and not isinstance(bloecke, dict):
        raise HTTPException(422, "bloecke muss ein Objekt sein")
    if bloecke is not None and not isinstance(bloecke, dict):
        raise HTTPException(422, "bloecke muss ein Objekt oder null sein")
    return bloecke, None


def _abschliessen_sql(a: str, bloecke: dict | None, hinweis: str, basis: int | None = None,
                      ist_seite: bool = False) -> dict:
    fn = "pult_chat_stopp_abschliessen_seite" if ist_seite else "pult_chat_stopp_abschliessen"
    zeile = _schreiben(lambda:
        f"SELECT marketing.{fn}({lit(a)}::uuid, "
        + (f"{lit(json.dumps(bloecke, ensure_ascii=False))}::jsonb" if bloecke is not None else "NULL")
        + f", {lit(hinweis)}, {int(basis) if basis is not None else 'NULL'}) AS e")
    return zeile.get("e") or {}


def _stopp_abschliessen(a: str, job: dict, bloecke, basis: int | None = None, extra: list[str] | None = None,
                        ist_seite: bool = False) -> dict:
    """Schliesst einen gestoppten Auftrag ab. Nur bei 'behalten' (und noch in_arbeit) wird gerechnet und geprueft;
    ungueltig => NULL mit Hinweis. basis/extra: der Arbeiter hat auf eine neuere Fassung nachgespielt. Hat jemand
    inzwischen gespeichert oder lehnt die DB das Speichern ab, zweiter Versuch mit NULL - der Auftrag darf nie
    in_arbeit haengen bleiben. ist_seite (Collage): bloecke ist eine Seite; geprueft wird nur mit seite.pruefen,
    gespeichert ueber pult_chat_stopp_abschliessen_seite."""
    hinweis = ""
    if job.get("status") != "in_arbeit" or job.get("stopp") != "behalten" or not isinstance(bloecke, dict):
        bloecke = None
    elif ist_seite:
        try:
            bloecke = seite.pruefen(bloecke)
        except seite.SeiteFehler as e:
            bloecke, hinweis = None, STOPP_UNGUELTIG + str(e)
    else:
        try:
            bloecke, hinweise, fehler = _rechnen_und_pruefen(bloecke)
        except HTTPException:
            raise                      # z.B. 503: DB weg, spaeter erneut versuchen
        except Exception as e:         # noqa: BLE001 - kaputter Zwischenstand darf nie haengen bleiben
            bloecke, hinweise, fehler = None, [], f"{type(e).__name__}: {e}"
        hinweis = STOPP_UNGUELTIG + fehler if fehler else "; ".join(hinweise)
    if extra:
        hinweis = "; ".join([*extra, hinweis] if hinweis else extra)
    try:
        return _abschliessen_sql(a, bloecke, hinweis, basis if bloecke is not None else None, ist_seite)
    except HTTPException as e:
        if bloecke is None or e.status_code != 422:
            raise                      # 503 bleibt wiederholbar
        if str(e.detail).startswith("Inzwischen gibt es Fassung"):
            return _abschliessen_sql(a, None, STOPP_GESPEICHERT, ist_seite=ist_seite)
        return _abschliessen_sql(a, None, STOPP_UNGUELTIG + str(e.detail), ist_seite=ist_seite)


def _gestoppter_auftrag(a: str) -> dict | None:
    """Stopp-Stand samt Format der neuesten Fassung (Collage: der Zwischenstand ist eine Seite)."""
    return _lesen_einer(lambda:
        "SELECT stopp, status, zwischenstand, (SELECT f.format FROM marketing.inhalt_fassungen f "
        "WHERE f.inhalt = chat_auftraege.inhalt ORDER BY f.fassung DESC LIMIT 1) AS format "
        f"FROM marketing.chat_auftraege WHERE id = {lit(a)}::uuid")


def _stopps_abschliessen() -> None:
    """Gestoppte Auftraege, deren Arbeiter sich binnen 15 s nicht gemeldet hat, aus dem
    letzten Zwischenstand abschliessen. Wirft nie (der Stand-Abruf darf daran nicht scheitern)."""
    try:
        faellig = _lesen(lambda: f"SELECT id FROM marketing.pult_chat_stopp_faellig() AS id LIMIT {STOPPS_JE_ABRUF}")
    except HTTPException as e:
        log.warning("Faellige Stopps nicht lesbar: %s", e.detail)
        return
    for z in faellig[:STOPPS_JE_ABRUF]:
        a = str(z.get("id"))
        try:
            job = _gestoppter_auftrag(a)
            if job:
                _stopp_abschliessen(a, job, job.get("zwischenstand"), ist_seite=job.get("format") == "seite")
        except Exception as e:   # noqa: BLE001 - naechster Abruf versucht es erneut
            log.warning("Stopp von %s nicht abgeschlossen: %s", a, getattr(e, "detail", e))


@arbeiter_router.post("/{aid}/pruefen")
def arbeiter_pruefen(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    bloecke, dok = _bloecke_oder_seite(payload, pflicht=True)
    job = _in_arbeit(a)
    if dok is not None:                # Collage: Seitenregeln schon geprueft, hier nur fremde Bilder
        return {"fehler": _fremde_neu(a, job, dok, spalte="seite")}
    return {"fehler": _fremde_neu(a, job, bloecke) or _gestaltung_fehler(bloecke) or _bloecke_fehler(bloecke)}


def _basis_und_hinweise(payload: dict) -> tuple[int | None, list[str]]:
    """basis (Fassung, auf die der Arbeiter nachgespielt hat) und seine Hinweise (Uebersprungenes)."""
    basis, hinweise = payload.get("basis"), payload.get("hinweise", [])
    if basis is not None and (isinstance(basis, bool) or not isinstance(basis, int) or not 1 <= basis < 2 ** 31):
        raise HTTPException(422, "basis muss eine Fassungsnummer sein")
    if (not isinstance(hinweise, list) or len(hinweise) > HINWEISE_MAX
            or not all(isinstance(h, str) and len(h) <= HINWEIS_MAX for h in hinweise)):
        raise HTTPException(422, f"hinweise muss eine Liste mit hoechstens {HINWEISE_MAX} Texten sein")
    return basis, hinweise


def _bildauftraege_formen(roh) -> list[dict]:
    """Form-Vorpruefung; ungueltige Eintraege bekommen einen grund (nicht fatal)."""
    if not isinstance(roh, list) or len(roh) > BILDAUFTRAEGE_MAX:
        raise HTTPException(422, f"bildauftraege muss eine Liste mit hoechstens {BILDAUFTRAEGE_MAX} Eintraegen sein")
    erg = []
    for b in roh:
        platz = b.get("platz") if isinstance(b, dict) else None
        modus = b.get("modus") if isinstance(b, dict) else None
        hinweis = b.get("hinweis", "") if isinstance(b, dict) else None
        vorlagen = b.get("vorlagen", []) if isinstance(b, dict) else None
        vorlagen_ok = (isinstance(vorlagen, list) and len(vorlagen) <= BILD_VORLAGEN_MAX
                       and all(isinstance(n, str) for n in vorlagen))
        if not isinstance(platz, str) or not _PLATZ.fullmatch(platz):
            erg.append({"grund": "Bildauftrag ohne gültigen Bildplatz"})
        elif (modus not in ("neu", "aendern", "freistellen") or not isinstance(hinweis, str) or len(hinweis) > 500
              or not vorlagen_ok):
            erg.append({"platz": platz, "grund": "Bildauftrag ungültig"})
        else:
            erg.append({"platz": platz, "modus": modus, "hinweis": hinweis, "vorlagen": vorlagen})
    return erg


@arbeiter_router.post("/{aid}/fertig")
def arbeiter_fertig(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    antwort = payload.get("antwort")
    export_vorschlag, notiz = payload.get("export_vorschlag"), payload.get("notiz", "")
    if not isinstance(antwort, str):
        raise HTTPException(422, "antwort muss Text sein")
    bloecke, dok = _bloecke_oder_seite(payload, pflicht=False)
    if export_vorschlag is not None and not isinstance(export_vorschlag, dict):
        raise HTTPException(422, "export_vorschlag muss ein Objekt oder null sein")
    if not isinstance(notiz, str) or len(notiz) > 500:
        raise HTTPException(422, "notiz muss Text mit hoechstens 500 Zeichen sein")
    basis, extra = _basis_und_hinweise(payload)
    auftraege = _bildauftraege_formen(payload.get("bildauftraege", []))
    job = _in_arbeit(a)
    if bloecke is not None and job.get("format") == "seite":
        raise HTTPException(409, COLLAGE_BLOECKE)     # die DB-Huelle (080) sperrt es noch einmal
    hinweise: list[str] = list(extra)
    if dok is not None:                # Collage: kein Rechnen, Validator, Schoenheit - nur fremde Bilder
        f = _fremde_neu(a, job, dok, basis, spalte="seite")
        if f:
            return _zurueck(a, NICHT_UMGESETZT + f)
    elif bloecke is not None:
        f = _fremde_neu(a, job, bloecke, basis)
        if f:
            return _zurueck(a, NICHT_UMGESETZT + f)
        bloecke, h, fehler = _rechnen_und_pruefen(bloecke)
        if fehler:
            return _zurueck(a, NICHT_UMGESETZT + fehler)
        hinweise += h
    hinweise += [f"{b.get('platz', 'Bild')}: {b['grund']}" for b in auftraege if "grund" in b]
    ergebnis = {"export_vorschlag": export_vorschlag, "notiz": notiz, "bildauftraege": auftraege}
    fn, neu = ("pult_chat_fertig_seite", dok) if dok is not None else ("pult_chat_fertig", bloecke)
    try:
        zeile = _schreiben(lambda:
            f"SELECT marketing.{fn}({lit(a)}::uuid, {lit(antwort[:4000])}, "
            + (f"{lit(json.dumps(neu, ensure_ascii=False))}::jsonb" if neu is not None else "NULL")
            + f", {lit(json.dumps(hinweise, ensure_ascii=False))}::jsonb, "
            f"{lit(json.dumps(ergebnis, ensure_ascii=False))}::jsonb, "
            f"{int(basis) if basis is not None else 'NULL'}) AS e")
    except HTTPException as e:
        if e.status_code == 422 and str(e.detail).startswith("Inzwischen gibt es Fassung"):
            return {"status": "veraltet"}      # der Arbeiter spielt auf die neueste Fassung nach
        raise
    fassung = (zeile.get("e") or {}).get("fassung")
    ids: list[str | None] = []
    for b in auftraege:
        if "grund" in b:
            ids.append(None)
            continue
        try:
            ids.append(_anlegen(str(job["inhalt"]), {"platz": b["platz"], "hinweis": b["hinweis"],
                                                     "modus": b["modus"], "vorlagen": b["vorlagen"]},
                                "agent")["auftrag"])
        except HTTPException as e:
            ids.append(None)
            hinweise.append(f"{b['platz']}: Bild nicht beauftragt – {e.detail}")
    gemerkt = [i for i in ids if i]
    if gemerkt:
        try:   # nur fuer den Hinweis "Bild nicht erzeugt" an der Runde; darf fertig nie kippen
            _schreiben(lambda: f"SELECT marketing.pult_chat_bild_ids({lit(a)}::uuid, "
                               f"{lit(json.dumps(gemerkt))}::jsonb) AS ok")
        except HTTPException as e:
            log.warning("Bildauftraege nicht an der Runde vermerkt: %s", e.detail)
    return {"fassung": fassung, "hinweise": hinweise, "bildauftraege": ids}


@arbeiter_router.post("/{aid}/zurueck")
def arbeiter_zurueck(aid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    antwort = payload.get("antwort")
    if not isinstance(antwort, str):
        raise HTTPException(422, "antwort muss Text sein")
    return _zurueck(a, antwort)


async def _json_gekappt(request: Request, grenze: int, zu_gross: str = "Zwischenstand zu groß") -> dict:
    """JSON-Objekt aus dem Body, hoechstens grenze Bytes (Content-Length und gekappt gelesen)."""
    try:
        laenge = int(request.headers.get("content-length") or 0)
    except ValueError:
        laenge = 0
    if laenge > grenze:
        raise HTTPException(413, zu_gross)
    roh = bytearray()
    async for stueck in request.stream():
        roh += stueck
        if len(roh) > grenze:
            raise HTTPException(413, zu_gross)
    try:
        payload = json.loads(bytes(roh))
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise HTTPException(422, "Body muss JSON sein")
    if not isinstance(payload, dict):
        raise HTTPException(422, "Body muss ein Objekt sein")
    return payload


@arbeiter_router.post("/{aid}/zwischenstand")
async def arbeiter_zwischenstand(aid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Nur Form und Groesse, kein Validator, nie eine Fassung; verlaengert die Vergabe und
    meldet einen Stopp ({weiter: false, grund: "stopp", stopp})."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    payload = await _json_gekappt(request, ZWISCHENSTAND_KOERPER_MAX)
    schritt, nr = payload.get("schritt", ""), payload.get("nr", 0)
    bloecke, dok = _bloecke_oder_seite(payload, pflicht=True)
    stand = dok if dok is not None else bloecke    # Collage: die geprueft-normalisierte Seite
    if not isinstance(schritt, str) or len(schritt) > SCHRITT_MAX:
        raise HTTPException(422, f"schritt muss Text mit hoechstens {SCHRITT_MAX} Zeichen sein")
    if isinstance(nr, bool) or not isinstance(nr, int) or not 0 <= nr < 2 ** 31:
        raise HTTPException(422, "nr muss eine ganze Zahl >= 0 sein")
    zeile = await run_in_threadpool(_schreiben, lambda:
        f"SELECT marketing.pult_chat_zwischenstand({lit(a)}::uuid, "
        f"{lit(json.dumps(stand, ensure_ascii=False))}::jsonb, {lit(schritt)}, {nr}, {lit(FRIST)}::interval) AS z")
    return zeile.get("z") or {"weiter": False, "grund": "verloren"}


def spur_pruefen(payload: dict) -> tuple[str, list[dict]]:
    """Form von {denken, schritte} (Spec 2026-10-09); die DB prueft dieselben Grenzen noch einmal."""
    denken, schritte = payload.get("denken", ""), payload.get("schritte", [])
    if not isinstance(denken, str) or len(denken) > SPUR_DENKEN_MAX:
        raise HTTPException(422, f"denken muss Text mit hoechstens {SPUR_DENKEN_MAX} Zeichen sein")
    if not isinstance(schritte, list) or len(schritte) > SPUR_SCHRITTE_MAX:
        raise HTTPException(422, f"schritte muss eine Liste mit hoechstens {SPUR_SCHRITTE_MAX} Eintraegen sein")
    for s in schritte:
        if (not isinstance(s, dict) or set(s) != {"zeit", "text"} or not isinstance(s["zeit"], str)
                or len(s["zeit"]) > 20 or not isinstance(s["text"], str) or len(s["text"]) > SPUR_SCHRITT_MAX):
            raise HTTPException(422, "Schritt muss {zeit, text} mit hoechstens 200 Zeichen Text sein")
    return denken, schritte


@arbeiter_router.post("/{aid}/denken")
async def arbeiter_denken(aid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Denkspur des Arbeiters (Text + Schritte) an den laufenden Auftrag; 409 wenn er nicht mehr in Arbeit ist."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    denken, schritte = spur_pruefen(await _json_gekappt(request, SPUR_KOERPER_MAX))
    zeile = await run_in_threadpool(_schreiben, lambda:
        f"SELECT marketing.pult_chat_denken({lit(a)}::uuid, {lit(denken)}, "
        f"{lit(json.dumps(schritte, ensure_ascii=False))}::jsonb) AS ok")
    if not zeile.get("ok"):
        raise HTTPException(409, "Auftrag nicht mehr in Arbeit")
    return {"ok": True}


@arbeiter_router.post("/{aid}/gestoppt")
async def arbeiter_gestoppt(aid: str, request: Request, x_bild_key: str | None = Header(None)):
    """Arbeiter meldet nach einem Stopp ab. bloecke = sein letzter Stand; null => der letzte
    gemeldete Zwischenstand. Kam die VM (15 s) zuvor, meldet die DB nur den Endstand."""
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    payload = await _json_gekappt(request, ZWISCHENSTAND_KOERPER_MAX)
    bloecke, dok = _bloecke_oder_seite(payload, pflicht=False)
    basis, extra = _basis_und_hinweise(payload)

    def abschliessen() -> dict:
        job = _gestoppter_auftrag(a)
        if not job:
            raise HTTPException(404, "Unbekannter Auftrag")
        if dok is not None:
            return _stopp_abschliessen(a, job, dok, basis, extra, ist_seite=True)
        if bloecke is not None:
            if job.get("format") == "seite":
                raise HTTPException(409, COLLAGE_BLOECKE)
            return _stopp_abschliessen(a, job, bloecke, basis, extra)
        return _stopp_abschliessen(a, job, job.get("zwischenstand"), basis, extra,
                                   ist_seite=job.get("format") == "seite")
    return await run_in_threadpool(abschliessen)


def _dateityp(name: str) -> str:
    endung = os.path.splitext(name)[1].lower()
    return _BILDTYP.get(endung) or _DOK_TYP.get(endung, "application/octet-stream")


def _medien_ausliefern(name: str, mandant: str):
    """Die eine Stelle der Firmentrennung fuer Arbeiter-Medien: schlichter Name, nicht fremd
    (sicht/ist_fremd), Datei nur aus den Medienordnern. Sonst 404."""
    if not _ARBEITER_DATEI.fullmatch(name):
        raise HTTPException(404, "Unbekannte Datei")
    if ist_fremd(name, mandant, sicht(mandant)):
        raise HTTPException(404, "Unbekannte Datei")
    for o in quellen():
        pfad = _im_ordner(o, name)
        if pfad:
            return FileResponse(pfad, media_type=_dateityp(name), headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "Unbekannte Datei")


@arbeiter_router.get("/{aid}/medien/{name}")
def arbeiter_medien(aid: str, name: str, x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    if not _ARBEITER_DATEI.fullmatch(name):
        raise HTTPException(404, "Unbekannte Datei")
    job = _in_arbeit(a, 404)
    return _medien_ausliefern(name, job.get("mandant"))


def _export_jpeg_pruefen(roh: bytes) -> None:
    if not roh.startswith(b"\xff\xd8\xff"):
        raise HTTPException(422, "Nur JPEG")
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(io.BytesIO(roh)) as bild:
            fmt, (w, h) = bild.format, bild.size
        if fmt != "JPEG" or not (DATEI_KANTE_MIN <= w <= DATEI_BREITE_MAX and DATEI_KANTE_MIN <= h <= DATEI_HOEHE_MAX):
            raise HTTPException(422, f"JPEG bis {DATEI_BREITE_MAX}×{DATEI_HOEHE_MAX} px noetig")
        with Image.open(io.BytesIO(roh)) as bild:
            bild.verify()
        with Image.open(io.BytesIO(roh)) as bild:
            bild.load()   # ganz dekodieren: abgeschnittene JPEGs bestehen verify()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Bilddatei ist kaputt")


@arbeiter_router.post("/{aid}/datei")
async def arbeiter_datei(aid: str, request: Request, name: str = Query(""), x_bild_key: str | None = Header(None)):
    _bild_schluessel(x_bild_key)
    a = _auftrag_id(aid)
    m = _EXPORT_NAME.fullmatch(name or "")
    if not m:
        raise HTTPException(422, "name muss <slug>-<handy|tablet|pc>.jpg sein")
    ordner = _ordner()
    try:
        laenge = int(request.headers.get("content-length") or 0)
    except ValueError:
        laenge = 0
    if laenge > EXPORT_MAX:
        raise HTTPException(422, "Bild größer als 4 MB")
    roh = bytearray()
    async for stueck in request.stream():
        roh += stueck
        if len(roh) > EXPORT_MAX:
            raise HTTPException(422, "Bild größer als 4 MB")
    _export_jpeg_pruefen(bytes(roh))
    job = _in_arbeit(a)
    if job.get("art") != "export" or (job.get("kontext") or {}).get("slug") != m.group(1):
        raise HTTPException(422, "Datei passt nicht zu diesem Export-Auftrag")
    return {"name": _ablegen_und_zuordnen(ordner, str(job["inhalt"]), [(name[:-len(".jpg")], bytes(roh))])[0]}

"""Newsletter-Editor im Marketing-Reiter (M1, 29.11.2026): derselbe Block- und Collagen-Editor wie in Sales,
jetzt unter /oberflaeche/editor. Live-Vorschau, Ziehen, Gestaltung, Vorlage wechseln, Export samt Vorschau,
Pruefung, Fassung wiederherstellen und der Assistent (Chat) mit Stopp und Rueckgaengig.

- **Einzige Seite mit Skript.** Die uebrige Oberflaeche bleibt skriptfrei (huelle.CSP). Die Editor-Seite laedt
  nur das gebaute Paket aus editor_paket/ (Herkunft und Anpassung: editor_paket/HERKUNFT.md) und ihre
  Startdaten als JSON-Element. CSP_EDITOR erlaubt Skript nur von hier, Verbindungen nur hierher.
- **Dieselben Regeln wie in Sales.** Jede Route reicht an dieselben Pult-Endpunkte weiter, die Sales ueber das
  Netz ruft - hier im Prozess (pult()), mit dem Pult-Schluessel aus der Umgebung. Pruefungen von Fassung,
  Status, Firma und Sperren liegen weiter in Pult und Datenbank.
- **Schreiben nur mit CSRF.** Jede schreibende Route verlangt die Formularmarke der Oberflaeche im Kopf X-CSRF
  (das Paket schickt sie aus den Startdaten mit) und lehnt fremde Seiten ab.
- **Versendet wird nichts.** Einreichen legt den Entwurf in die Freigaben von Sales; Export legt Dateien ab.
- **Hochladen und Bilder loeschen bleiben vorerst in Sales.** Beides beruehrt die Medien von Sales (Sperre fuer
  den Bot, Loeschsperre in der Sales-Datenbank); bis Sales dafuer einen Weg anbietet, sagt der Editor das.
- **Bilder.** Im Editor ueber /oberflaeche/editor/medien/<name> (hinter dem Schluessel); die abgeschottete
  Vorschau holt sie ueber eine signierte Adresse (15 Minuten), wenn MARKETING_UI_BASIS eine https-Adresse ist,
  sonst zeigt sie Platzhalter."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.parse
import uuid
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, medien
from spaces.marketing.api.oberflaeche.huelle import e
from spaces.zugang.einlass import marke_kurzname_ok

SEITE = f"{huelle.PFAD}/editor"
PAKET = Path(__file__).resolve().parent / "editor_paket"
PAKET_DATEIEN = {"editor.js": "text/javascript; charset=utf-8", "editor.css": "text/css; charset=utf-8"}
# Eigene Schrift der Editor-Oberflaeche (DM Sans, OFL; editor.css verweist darauf)
SCHRIFT_DATEIEN = ("dm-sans-400-normal.woff2", "dm-sans-700-normal.woff2")
VON = "Betreiber (Marketing-Reiter)"
BASIS_ENV = "MARKETING_UI_BASIS"

CSP_EDITOR = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
              "font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-src 'self'; "
              "frame-ancestors 'none'")
# Vorschau im eigenen Rahmen: abgeschottet (sandbox), ohne Skript - wie in Sales (ui_marketing._CSP_VORSCHAU)
CSP_VORSCHAU = ("sandbox; default-src 'none'; img-src 'self' data:; font-src 'self'; "
                "style-src 'self' 'unsafe-inline'; frame-ancestors 'self'")
CSP_BILD = "default-src 'none'; sandbox"

KOERPER_MAX = 300 * 1024      # Block-Dokument oder Collage
BODY_MAX = 16 * 1024          # kurze JSON-Koerper (Vorlage, Wiederherstellen, Chat ...)
NACHRICHT_MAX = 2000
KONTEXT_MAX = 4 * 1024
VERLAUF_MAX = 30
GUELTIG_S = 900
TITEL_MAX = 200
WARNUNG_MAX, WARNUNGEN_MAX = 500, 20
BEFUND_SATZ_MAX, BEFUNDE_MAX, PUNKT_MAX = 500, 100, 64
VORLAGE_NAME = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
FASSUNG_ZAHL = re.compile(r"[1-9][0-9]{0,8}")
KONFLIKT = "Inzwischen gibt es Fassung"
_BILD_ZWECK = b"marketing-oberflaeche/editor-bild/v1"

TEXTE = {
    "de": {
        "titel": "Editor",
        "nicht_im_editor": "Dieser Entwurf lässt sich nicht im Editor öffnen. Der Editor öffnet nur Newsletter-"
                           "Entwürfe, deren neueste Fassung im Editor-Format (Blöcke oder Collage) ist.",
        "zum_entwurf": "Zurück zum Entwurf",
        "seitentitel": "Editor – {titel}",
    },
    "en": {
        "titel": "Editor",
        "nicht_im_editor": "This draft cannot be opened in the editor. The editor only opens newsletter drafts "
                           "whose latest version is in editor format (blocks or collage).",
        "zum_entwurf": "Back to the draft",
        "seitentitel": "Editor – {titel}",
    },
}

# Saetze fuer das Paket (es zeigt sie im Editor; das Paket selbst ist deutsch)
HOCHLADEN_IN_SALES = ("Hochladen geht vorerst nur im Editor in Sales: die Datei landet in den Medien von Sales "
                      "und braucht dort die Sperre für den Bot.")
LOESCHEN_IN_SALES = "Bilder löschen geht vorerst nur in Sales (Medien), dort prüft Sales die Löschsperre."
ASSISTENT_WEG = "Assistent gerade nicht erreichbar"
PRUEFUNG_WEG = "Prüfung gerade nicht möglich"


# --- Pult im Prozess ----------------------------------------------------------------------------

class PultFehler(Exception):
    """art wie daten.DatenFehler: nicht_verbunden, nicht_erreichbar, abgelehnt. detail: Klartext der API."""

    def __init__(self, art: str, grund: str = "", detail: str = ""):
        super().__init__(art)
        self.art, self.grund, self.detail = art, grund, detail


async def pult(methode: str, pfad: str, koerper: dict | None = None, roh: bool = False):
    """Ruft einen Pult-Endpunkt derselben API im Prozess auf (ASGI, kein Netz) - derselbe Weg und dieselben
    Pfade wie marketing_pult.anfrage in Sales, mit dem Pult-Schluessel aus der Umgebung. `pfad` beginnt nach
    /api/pult und ist schon geprueft (UUIDs, Vorlagennamen); die Abfrage baut der Aufrufer mit urlencode.
    -> JSON (dict) oder bei roh (Bytes, Medientyp). Fehler -> PultFehler."""
    from spaces.marketing.api import server   # im Rumpf: server bindet diese Oberflaeche ein
    weg, _, abfrage = pfad.partition("?")
    rumpf = b"" if koerper is None else json.dumps(koerper, ensure_ascii=False).encode("utf-8")
    schluessel = os.environ.get(daten.PULT_ENV, "").strip()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": methode,
             "scheme": "http", "path": f"/api/pult{weg}", "raw_path": f"/api/pult{weg}".encode(),
             "query_string": abfrage.encode(), "root_path": "", "client": ("127.0.0.1", 0),
             "server": ("oberflaeche.intern", 80),
             "headers": [(b"host", b"oberflaeche.intern"), (b"x-pult-key", schluessel.encode()),
                         (b"content-type", b"application/json"), (b"content-length", str(len(rumpf)).encode())]}
    gesendet = False

    async def empfangen():
        nonlocal gesendet
        if gesendet:
            return {"type": "http.disconnect"}
        gesendet = True
        return {"type": "http.request", "body": rumpf, "more_body": False}

    antwort: dict = {"status": 500, "typ": "", "teile": []}

    async def senden(nachricht):
        if nachricht["type"] == "http.response.start":
            antwort["status"] = nachricht["status"]
            for k, v in nachricht.get("headers") or []:
                if k.lower() == b"content-type":
                    antwort["typ"] = v.decode("latin-1")
        elif nachricht["type"] == "http.response.body":
            antwort["teile"].append(nachricht.get("body") or b"")

    try:
        await server.app(scope, empfangen, senden)
    except Exception as f:  # noqa: BLE001 - nie den Rohtext zeigen
        huelle.log.warning("Editor: Pult nicht erreichbar (%s)", type(f).__name__)
        raise PultFehler("nicht_erreichbar")
    status, inhalt = antwort["status"], b"".join(antwort["teile"])
    if status >= 400:
        try:
            detail = json.loads(inhalt or b"{}").get("detail")
        except (ValueError, AttributeError):
            detail = None
        detail = detail if isinstance(detail, str) else ""
        if status == 401 or (status == 503 and detail.startswith("misconfigured")):
            raise PultFehler("nicht_verbunden")
        if status >= 500:
            raise PultFehler("nicht_erreichbar", detail=detail[:WARNUNG_MAX])
        raise PultFehler("abgelehnt", detail[:300] or "Abgelehnt")
    if roh:
        return inhalt, antwort["typ"] or "application/octet-stream"
    try:
        return json.loads(inhalt or b"{}")
    except ValueError:
        raise PultFehler("nicht_erreichbar")


# --- Helfer -------------------------------------------------------------------------------------

def _json(daten_: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(daten_, status_code=status, headers={"Cache-Control": "no-store",
                                                            "X-Content-Type-Options": "nosniff"})


def json_grund(status: int, grund: str, **mehr) -> JSONResponse:
    return _json({**mehr, "grund": grund}, status)


def _zugang(request: Request) -> JSONResponse | None:
    status = huelle.zugang_pruefen(request)
    if status is None:
        return None
    return json_grund(status, huelle.zugang_kurztext(status))


def _csrf(request: Request) -> JSONResponse | None:
    """Schluessel und Formularmarke im Kopf X-CSRF (das Paket schickt sie aus den Startdaten)."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
        return json_grund(403, "Fehlende oder falsche CSRF-Marke")
    marke, erwartet = request.headers.get("x-csrf", ""), huelle.csrf_marke()
    if not erwartet or not marke or not hmac.compare_digest(marke.encode("utf-8", errors="replace"),
                                                            erwartet.encode()):
        return json_grund(403, "Fehlende oder falsche CSRF-Marke")
    return None


def _iid(roh) -> str | None:
    try:
        return str(uuid.UUID(str(roh)))
    except ValueError:
        return None


def _ganze_zahl(wert, ab: int) -> bool:
    return isinstance(wert, int) and not isinstance(wert, bool) and wert >= ab


async def _koerper(request: Request, grenze: int = BODY_MAX) -> tuple[dict | None, JSONResponse | None]:
    """JSON-Objekt mit Groessengrenze (Content-Length und beim Lesen)."""
    try:
        laenge = int(request.headers.get("content-length") or 0)
    except ValueError:
        laenge = 0
    zu_gross = json_grund(413, "Die Anfrage ist zu groß")
    if laenge > grenze:
        return None, zu_gross
    roh = bytearray()
    async for stueck in request.stream():
        roh += stueck
        if len(roh) > grenze:
            return None, zu_gross
    try:
        body = json.loads(bytes(roh) or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None, json_grund(422, "Die Anfrage ist kein gültiges JSON")
    if not isinstance(body, dict):
        return None, json_grund(422, "Die Anfrage ist kein JSON-Objekt")
    return body, None


def _pult_fehler(f: PultFehler, gerade: str) -> JSONResponse:
    if f.art == "abgelehnt":
        return json_grund(422, f.grund or "Abgelehnt")
    return json_grund(503, f"{gerade} gerade nicht möglich")


def _gerahmt(inhalt, typ: str = "text/html; charset=utf-8", status: int = 200) -> Response:
    return Response(inhalt, status_code=status, media_type=typ,
                    headers={"Content-Security-Policy": CSP_VORSCHAU, "X-Frame-Options": "SAMEORIGIN",
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# --- Marke der Anfrage (Welle 1b) ---------------------------------------------------------------
# Legt der Einlass die Marke fest (huelle.fest), oeffnet der Editor nur Inhalte dieser Marke. Was einer anderen
# Marke gehoert, antwortet genau wie eine unbekannte Kennung (404, derselbe Text). Ohne feste Marke folgt der
# Editor wie bisher der Firma des Newsletters, ohne einen Aufruf mehr.

UNBEKANNT = "Unbekannter Inhalt"
NICHT_LESBAR = "Der Newsletter lässt sich gerade nicht lesen"
UNBEKANNTE_DATEI = "Unbekannte Datei"


async def _inhalt_der_firma(iid: str, wahl: huelle.FirmaWahl) -> dict | None:
    """Der Inhalt (Pult GET /inhalte/<iid>) fuer die Firma der Anfrage. Bei fester Marke None, wenn es ihn nicht
    gibt oder er einer anderen Marke gehoert: der Aufrufer antwortet dann 404. Ohne feste Marke der Inhalt, gleich
    welcher Firma (wie bisher). Andere PultFehler als 'abgelehnt' gehen weiter."""
    try:
        d = await pult("GET", f"/inhalte/{iid}")
    except PultFehler as f:
        if wahl.fest and f.art == "abgelehnt":
            return None
        raise
    if not wahl.fest:
        return d
    inhalt = d.get("inhalt") if isinstance(d, dict) else None
    mandant = inhalt.get("mandant") if isinstance(inhalt, dict) else None
    return d if isinstance(mandant, str) and mandant and mandant == wahl.firma else None


async def _nur_eigene(request: Request, iid: str, gerahmt: bool = False
                      ) -> tuple[huelle.FirmaWahl | None, Response | None]:
    """Nach Schluessel und Kennung: (Wahl, None), wenn bei fester Marke der Inhalt ihr gehoert; (None, Absage),
    wenn nicht (404 wie fuer eine unbekannte Kennung) oder nichts lesbar ist (503). Ohne feste Marke (None, None)
    ohne jeden Aufruf. gerahmt: Absage fuer die abgeschottete Vorschau statt JSON."""
    if not huelle.fest(request):
        return None, None

    def absage(status: int, grund: str) -> Response:
        return _gerahmt(f"<p>{e(grund)}</p>", status=status) if gerahmt else json_grund(status, grund)
    wahl = await huelle.firma_der_anfrage(request)
    if isinstance(wahl, Response):
        return None, absage(503, NICHT_LESBAR)
    try:
        d = await _inhalt_der_firma(iid, wahl)
    except PultFehler:
        return None, absage(503, NICHT_LESBAR)
    if d is None:
        return None, absage(404, UNBEKANNT)
    return wahl, None


def _bild_fremd(name: str, marke: str) -> bool:
    """Bildregel aus medien_mandant (keine Zeile oder NULL = gemeinsam, logo-<marke>-<hex10> gehoert der Marke):
    gehoert das Bild einer anderen Marke? Datenbank weg oder Marke unbekannt: ja (fail-closed)."""
    from spaces.marketing.api import medien_mandant
    try:
        return medien_mandant.ist_fremd(name, marke, medien_mandant.sicht(marke))
    except Exception as f:  # noqa: BLE001 - nie den Rohtext zeigen
        huelle.log.warning("Editor: Bildregel nicht lesbar (%s)", type(f).__name__)
        return True


def _json_im_html(werte: dict) -> str:
    # "</" und "<!--" duerfen im Daten-Element nie vorkommen; JSON.parse liest "<\/" als "</"
    return json.dumps(werte, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\u0021--")


def warnungen_aus(r) -> list[str]:
    roh = r.get("warnungen") if isinstance(r, dict) else None
    if not isinstance(roh, list):
        return []
    return [w for w in roh if isinstance(w, str) and 0 < len(w) <= WARNUNG_MAX][:WARNUNGEN_MAX]


def befunde_aus(r) -> list[dict] | None:
    roh = r.get("befunde") if isinstance(r, dict) else None
    if not isinstance(roh, list):
        return None
    return [{"schwere": b["schwere"], "punkt": b["punkt"], "satz": b["satz"]} for b in roh
            if isinstance(b, dict) and b.get("schwere") in ("hart", "weich")
            and isinstance(b.get("punkt"), str) and 0 < len(b["punkt"]) <= PUNKT_MAX
            and isinstance(b.get("satz"), str) and 0 < len(b["satz"]) <= BEFUND_SATZ_MAX][:BEFUNDE_MAX]


def vorlagen_teilen(roh) -> tuple[list[dict], list[dict]]:
    """(Collagen, Bloecke) mit gueltigem Namen - wie ui_editor.vorlagen_teilen in Sales."""
    liste = [v for v in (roh if isinstance(roh, list) else [])
             if isinstance(v, dict) and isinstance(v.get("name"), str) and VORLAGE_NAME.match(v["name"])]
    return [v for v in liste if v.get("format") == "seite"], [v for v in liste if v.get("format") != "seite"]


# --- Signierte Bilder fuer die abgeschottete Vorschau -------------------------------------------

def _bild_geheimnis() -> bytes:
    schluessel = os.environ.get(huelle.SCHLUESSEL_ENV, "").strip()
    return hmac.new(schluessel.encode("utf-8", errors="replace"), _BILD_ZWECK, hashlib.sha256).digest() \
        if schluessel else b""


def _bild_nachricht(ablauf: str, marke: str | None) -> bytes:
    """Was die Signatur deckt: der Ablauf, bei einer festen Marke (Welle 1b) dazu die Marke. Das Format des Tokens
    (<ablauf>.<hex>) bleibt; ein Token ohne Marke gilt nie fuer eine Marke und umgekehrt."""
    return ablauf.encode() if marke is None else f"{ablauf}\n{marke}".encode()


def bild_token(jetzt: float | None = None, marke: str | None = None) -> str:
    ablauf = int(jetzt if jetzt is not None else time.time()) + GUELTIG_S
    sig = hmac.new(_bild_geheimnis(), _bild_nachricht(str(ablauf), marke), hashlib.sha256).hexdigest()
    return f"{ablauf}.{sig}"


def bild_token_ok(token: str, jetzt: float | None = None, marke: str | None = None) -> bool:
    geheim = _bild_geheimnis()
    ablauf, _, sig = (token or "").partition(".")
    if not geheim or not ablauf.isascii() or not ablauf.isdigit() or len(ablauf) > 12:
        return False
    erwartet = hmac.new(geheim, _bild_nachricht(ablauf, marke), hashlib.sha256).hexdigest()
    jetzt = int(jetzt if jetzt is not None else time.time())
    return hmac.compare_digest(sig.encode(), erwartet.encode()) and jetzt <= int(ablauf) <= jetzt + GUELTIG_S


def bild_basis(marke: str | None = None) -> str:
    """Praefix fuer Bilder in der Vorschau; leer ohne https-Basis (die API nimmt nur https an) oder Schluessel.
    Mit fester Marke (Welle 1b) an sie gebunden: /bild/<token ueber Ablauf und Marke>/<marke>/ zeigt nur Bilder,
    die die Marke sehen darf (vorschau_bild_marke)."""
    basis = os.environ.get(BASIS_ENV, "").strip().rstrip("/")
    if not basis.startswith("https://") or not _bild_geheimnis():
        return ""
    if marke is None:
        return f"{basis}{SEITE}/bild/{bild_token()}/"
    return f"{basis}{SEITE}/bild/{bild_token(marke=marke)}/{marke}/"


# --- Editor-Seite -------------------------------------------------------------------------------

def _start(iid: str, d: dict, mandant: dict | None) -> dict:
    i, fassungen = d.get("inhalt") or {}, d.get("fassungen") or []
    neueste = fassungen[0] if fassungen else {}
    format_ = neueste.get("format")
    felder = neueste.get("felder") or {}
    hier = f"{SEITE}/{iid}"
    rueck = [{"text": str(r.get("text") or ""), "von": str(r.get("von") or ""), "am": str(r.get("am") or ""),
              "fassung": r.get("fassung")}
             for r in (d.get("rueckmeldungen") or [])
             if isinstance(r, dict) and not r.get("erledigt") and _ganze_zahl(r.get("fassung"), 0)]
    return {
        "iid": iid,
        "status": i.get("status"),
        "marke_geaendert": i.get("status") == "entwurf"
                           and _neuer_als(i.get("marke_geaendert_am"), neueste.get("erstellt_am")),
        "marke_hinweis_aus_url": f"{hier}/marke-hinweis-aus",
        "eingereicht_am": i.get("eingereicht_am") if i.get("status") == "eingereicht" else None,
        "rueckmeldungen": rueck,
        "einreichen_url": f"{hier}/einreichen",
        "zurueckziehen_url": f"{hier}/zurueckziehen",
        "mandant": mandant,
        "pflichtteil": {k: str((d.get("pflichtteil") or {}).get(k) or "")
                        for k in ("impressum", "abmelde_hinweis", "vermittlerangaben")}
                       if isinstance(d.get("pflichtteil"), dict) else None,
        "format": format_,
        "dokument": neueste["bloecke"] if format_ == "bloecke" else None,
        "seite": neueste["seite"] if format_ == "seite" else None,
        "betreff": str(felder.get("betreff") or ""),
        "vorschautext": str(felder.get("vorschautext") or ""),
        "basis_fassung": int(neueste["fassung"]),
        "speichern_url": f"{hier}/" + ("seite" if format_ == "seite" else "speichern"),
        "vorschau_url": f"{hier}/vorschau",
        "medien_url": f"{SEITE}/medien.json?iid={iid}",
        "medien_zuordnung_url": f"{hier}/medien/zuordnung",
        "medien_loeschen_url": f"{SEITE}/medien/loeschen",
        "zurueck_url": f"{huelle.PFAD}/entwuerfe/{iid}",
        "gestaltung_url": f"{hier}/gestaltung",
        "stand_url": f"{hier}/stand.json",
        "chat_url": f"{hier}/chat",
        "anhang_url": f"{hier}/anhang",
        "chat_stand_url": f"{hier}/chat.json",
        "chat_rueckgaengig_url": f"{hier}/chat/rueckgaengig",
        "chat_stopp_url": f"{hier}/chat/stopp",
        "export_vorschau_url": f"{hier}/export/vorschau",
        "export_url": f"{hier}/export",
        "vorlagen_url": f"{hier}/vorlagen.json",
        "vorlage_bild_url": f"{hier}/vorlage-bild/",
        "vorlage_url": f"{hier}/vorlage",
        "wiederherstellen_url": f"{hier}/wiederherstellen",
        "pruefung_url": f"{hier}/pruefung",
        "fassungen": [
            {"fassung": f["fassung"], "urheber": "agent" if f.get("urheber") == "agent" else "betreiber",
             "erstellt_am": str(f.get("erstellt_am") or ""), "format": str(f.get("format") or "")}
            for f in fassungen[:VERLAUF_MAX] if isinstance(f, dict) and _ganze_zahl(f.get("fassung"), 0)],
        "csrf": huelle.csrf_marke(),
        "alter_weg": d.get("alter_weg") if isinstance(d.get("alter_weg"), dict) else None,
    }


def _zeitpunkt(wert):
    import datetime
    if not isinstance(wert, str) or not wert:
        return None
    try:
        z = datetime.datetime.fromisoformat(wert.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return z if z.tzinfo else z.replace(tzinfo=datetime.timezone.utc)


def _neuer_als(wert, vergleich) -> bool:
    a, b = _zeitpunkt(wert), _zeitpunkt(vergleich)
    return a is not None and b is not None and a > b


async def seite(request: Request) -> Response:
    fehler = huelle.zugang_fehler(request)
    if fehler is not None:
        return fehler
    s = huelle.sprache_von(request)
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "nicht_im_editor"))
    try:
        if huelle.fest(request):
            # Welle 1b: nur ein Inhalt der Marke der Anfrage; ein fremder antwortet wie ein unbekannter
            wahl = await huelle.firma_der_anfrage(request)
            if isinstance(wahl, Response):
                return wahl
            d = await _inhalt_der_firma(iid, wahl)
            if d is None:
                return huelle.nicht_vorhanden(s)
        else:
            d = await pult("GET", f"/inhalte/{iid}")
    except PultFehler as f:
        return huelle.daten_fehlerseite(s, daten.DatenFehler(f.art, f.grund))
    i, fassungen = d.get("inhalt") or {}, d.get("fassungen") or []
    neueste = fassungen[0] if fassungen and isinstance(fassungen[0], dict) else {}
    feld = {"bloecke": "bloecke", "seite": "seite"}.get(neueste.get("format"))
    if (feld is None or not isinstance(neueste.get(feld), dict) or not _ganze_zahl(neueste.get("fassung"), 0)
            or i.get("art") != "newsletter" or i.get("status") not in ("entwurf", "eingereicht")):
        return huelle.fehlerseite(s, 422, huelle._sprache.text(TEXTE, s, "titel"),
                                  huelle._sprache.text(TEXTE, s, "nicht_im_editor"))
    # Der Editor folgt der Firma des Newsletters, nicht dem Cookie. Ohne Firma am Inhalt: kein Etikett.
    mid = str(i.get("mandant") or "")
    mandant = None
    if mid:
        try:
            firmen = await run_in_threadpool(daten.firmen)
        except daten.DatenFehler:
            firmen = []
        name = next((str(f.get("name") or mid) for f in firmen if f.get("id") == mid), mid)
        mandant = {"id": mid, "name": name}
    titel = huelle._sprache.text(TEXTE, s, "seitentitel", titel=str(i.get("titel") or ""))
    html = (f'<!doctype html><html lang="{s}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(titel)}</title><link rel="stylesheet" href="{SEITE}/paket/editor.css"></head><body>'
            '<div id="root"></div>'
            f'<script type="application/json" id="editor-start">{_json_im_html(_start(iid, d, mandant))}</script>'
            f'<script src="{SEITE}/paket/editor.js" defer></script></body></html>')
    return HTMLResponse(html, headers={"Content-Security-Policy": CSP_EDITOR, "Cache-Control": "no-store",
                                       "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                                       "Referrer-Policy": "no-referrer"})


async def paket(request: Request) -> Response:
    """Nur editor.js und editor.css (MANIFEST.json ist Beleg, nicht ausgeliefert)."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    datei = str(request.path_params.get("datei", ""))
    typ = PAKET_DATEIEN.get(datei)
    if not typ:
        return Response("Nicht gefunden", status_code=404, media_type="text/plain")
    return FileResponse(PAKET / datei, media_type=typ,
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


async def schrift(request: Request) -> Response:
    """Die zwei Schriftdateien der Editor-Oberflaeche, hinter dem Schluessel; sonst 404."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    datei = str(request.path_params.get("datei", ""))
    if datei not in SCHRIFT_DATEIEN:
        return Response("Nicht gefunden", status_code=404, media_type="text/plain")
    return FileResponse(PAKET / datei, media_type="font/woff2",
                        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


async def schriften_css(request: Request) -> Response:
    """Das Paket haengt dieses Stylesheet ein. Die Schriftdateien liefert bisher nur Sales aus; bis sie hier
    liegen (M5), zeichnet der Editor mit den Ersatzschriften der Vorlagen."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    return Response("/* Schriften folgen mit dem Gestaltungsdurchgang (M5). */\n", media_type="text/css",
                    headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


# --- Bilder -------------------------------------------------------------------------------------

def _bild_antwort(name: str, pfad: str | None) -> Response:
    if pfad is None:
        return Response("Nicht gefunden", status_code=404, media_type="text/plain",
                        headers={"Content-Security-Policy": CSP_BILD})
    return FileResponse(pfad, media_type=medien.BILD_TYPEN[os.path.splitext(name)[1].lower()], headers={
        "Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": CSP_BILD})


async def medien_bild(request: Request) -> Response:
    """Bild im Editor (hinter dem Schluessel): nur Bildnamen, keine Unterlagen, nie Pfade. Bei fester Marke nur
    Bilder, die sie sehen darf (Bildregel); ein fremdes antwortet wie ein fehlendes."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    name = str(request.path_params.get("name", ""))
    if not medien.bild_name_ok(name):
        return _bild_antwort(name, None)
    if huelle.fest(request):
        wahl = await huelle.firma_der_anfrage(request)
        if isinstance(wahl, Response) or await run_in_threadpool(_bild_fremd, name, str(wahl.firma)):
            return _bild_antwort(name, None)
    return _bild_antwort(name, await run_in_threadpool(medien._bild_datei, name))


async def vorschau_bild(request: Request) -> Response:
    """Bild der abgeschotteten Vorschau: ohne Schluessel, die Signatur (15 Minuten) ist die Berechtigung."""
    name = str(request.path_params.get("name", ""))
    if not bild_token_ok(str(request.path_params.get("token", ""))) or not medien.bild_name_ok(name):
        return _bild_antwort(name, None)
    return _bild_antwort(name, await run_in_threadpool(medien._bild_datei, name))


async def vorschau_bild_marke(request: Request) -> Response:
    """Bild der abgeschotteten Vorschau einer festen Marke (Welle 1b): ohne Schluessel - die Anfrage traegt weder
    ihn noch die Marke -, darum deckt die Signatur Ablauf und Marke. Gezeigt wird nur, was die Marke sehen darf
    (Bildregel); alles andere antwortet wie ein fehlendes Bild."""
    name, marke = str(request.path_params.get("name", "")), str(request.path_params.get("marke", ""))
    if (not marke_kurzname_ok(marke) or not bild_token_ok(str(request.path_params.get("token", "")), marke=marke)
            or not medien.bild_name_ok(name) or await run_in_threadpool(_bild_fremd, name, marke)):
        return _bild_antwort(name, None)
    return _bild_antwort(name, await run_in_threadpool(medien._bild_datei, name))


async def _firma_des_inhalts(iid: str) -> tuple[str | None, JSONResponse | None]:
    """Die Firma des INHALTS (nie die Cookie-Wahl); ohne Firma kein Rueckfall (fail-closed)."""
    try:
        d = await pult("GET", f"/inhalte/{iid}")
    except PultFehler:
        return None, json_grund(503, "Der Newsletter lässt sich gerade nicht lesen")
    inhalt = d.get("inhalt") if isinstance(d, dict) else None
    mandant = inhalt.get("mandant") if isinstance(inhalt, dict) else None
    if not isinstance(mandant, str) or not mandant:
        return None, json_grund(422, "Dieser Inhalt gehört zu keiner Firma")
    return mandant, None


def _alle_bilder() -> list[str]:
    from spaces.marketing.api import chat
    return [n for n in chat._medien(lambda _n: True) if medien.bild_name_ok(n)]


async def medien_json(request: Request) -> Response:
    """Bildwahl: nur Bilder der Firma des Newsletters plus gemeinsame (Regel: POST /medien/sichtbar). Die Liste
    "mandanten" (Ziele der Zuordnung) nennt bei fester Marke (Welle 1b) nur diese Marke, sonst wie bisher jede
    aktive Firma."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.query_params.get("iid", ""))
    if iid is None:
        return json_grund(422, "iid fehlt")
    wahl, abgewiesen = await _nur_eigene(request, iid)
    if abgewiesen is not None:
        return abgewiesen
    leer = {"bilder": [], "zuordnung": {}, "mandanten": [], "mandant": "", "hinweis": "Bildzuordnung nicht erreichbar"}
    mandant, abgewiesen = await _firma_des_inhalts(iid)
    if abgewiesen is not None:
        return _json(leer)
    try:
        alle = await run_in_threadpool(_alle_bilder)
        r = await pult("POST", "/medien/sichtbar", {"mandant": mandant, "namen": alle})
        sichtbar = set(r["sichtbar"])
        mandanten = list(r.get("mandanten") or [])
        if wahl is not None:                 # feste Marke: keine andere Marke nennen
            mandanten = [m for m in mandanten if isinstance(m, dict) and m.get("id") == wahl.firma]
        return _json({"bilder": [n for n in alle if n in sichtbar], "zuordnung": dict(r.get("zuordnung") or {}),
                      "mandanten": mandanten, "mandant": mandant, "hinweis": None})
    except (PultFehler, OSError, TypeError, KeyError, ValueError, AttributeError):
        return _json(leer)


async def medien_zuordnung(request: Request) -> Response:
    """Bild einer Firma oder (mandant null) allen zuordnen - nie "" an die API. Bei fester Marke (Welle 1b) nur
    an einem Inhalt dieser Marke und immer an sie: das Feld mandant im Koerper zaehlt dann nicht (auch nicht null),
    und ein Bild einer anderen Marke antwortet wie eine unbekannte Datei."""
    fehler = _csrf(request)
    if fehler is not None:
        return fehler
    wahl = None
    if huelle.fest(request):                 # ohne feste Marke prueft der Weg die Kennung wie bisher nicht
        iid = _iid(request.path_params.get("iid"))
        if iid is None:
            return json_grund(422, "iid ist ungültig")
        wahl, fehler = await _nur_eigene(request, iid)
        if fehler is not None:
            return fehler
    body, fehler = await _koerper(request)
    if fehler is not None:
        return fehler
    name, mandant = body.get("name"), body.get("mandant", "")
    if wahl is not None:
        mandant = wahl.firma
    if not isinstance(name, str) or not medien.bild_name_ok(name) \
            or not (mandant is None or (isinstance(mandant, str) and mandant)):
        return json_grund(422, "name (Bild) und mandant (Firma oder null) erwartet")
    if await run_in_threadpool(medien._bild_datei, name) is None \
            or (wahl is not None and await run_in_threadpool(_bild_fremd, name, str(wahl.firma))):
        return json_grund(422, UNBEKANNTE_DATEI)
    try:
        await pult("POST", "/medien/zuordnung", {"dateiname": name, "mandant": mandant})
    except PultFehler as f:
        return _pult_fehler(f, "Zuordnung")
    return _json({"ok": True})


async def medien_loeschen(request: Request) -> Response:
    fehler = _csrf(request)
    return fehler if fehler is not None else json_grund(422, LOESCHEN_IN_SALES)


async def anhang(request: Request) -> Response:
    fehler = _csrf(request)
    return fehler if fehler is not None else json_grund(422, HOCHLADEN_IN_SALES)


# --- Schreiben und Lesen am Entwurf -------------------------------------------------------------

async def _speichern(request: Request, feld: str, ende: str) -> Response:
    """Block- und Collagen-Speichern: CSRF, 300-KB-Grenze, Form, Pult, Fehlerabbildung (409 bei Konflikt)."""
    fehler = _csrf(request)
    if fehler is not None:
        return fehler
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, fehler = await _nur_eigene(request, iid)
    if fehler is not None:
        return fehler
    body, fehler = await _koerper(request, KOERPER_MAX)
    if fehler is not None:
        return json_grund(413, "Das Dokument ist zu groß (höchstens 300 KB)") if fehler.status_code == 413 else fehler
    basis, dokument = body.get("basis_fassung"), body.get(feld)
    betreff, vorschautext, als_kopie = body.get("betreff", ""), body.get("vorschautext", ""), body.get("als_kopie", False)
    if not _ganze_zahl(basis, 0):
        return json_grund(422, "basis_fassung muss eine ganze Zahl ab 0 sein")
    if not isinstance(dokument, dict):
        return json_grund(422, "Das Dokument fehlt")
    if not isinstance(betreff, str) or not isinstance(vorschautext, str):
        return json_grund(422, "Betreff und Vorschautext müssen Text sein")
    if not isinstance(als_kopie, bool):
        return json_grund(422, "als_kopie muss true oder false sein")
    try:
        r = await pult("POST", f"/inhalte/{iid}/{ende}",
                       {"basis_fassung": basis, "betreff": betreff, "vorschautext": vorschautext, ende: dokument,
                        "als_kopie": als_kopie, "urheber": "betreiber"})
    except PultFehler as f:
        if f.art == "abgelehnt":
            if f.grund.startswith(KONFLIKT):
                return json_grund(409, f.grund, konflikt=True)
            return json_grund(422, f.grund or "Abgelehnt")
        return json_grund(503, "Speichern gerade nicht möglich")
    fassung = r.get("fassung") if isinstance(r, dict) else None
    if not _ganze_zahl(fassung, 0):
        return json_grund(503, "Speichern gerade nicht möglich")
    return _json({"fassung": fassung})


async def speichern(request: Request) -> Response:
    return await _speichern(request, "dokument", "bloecke")


async def seite_speichern(request: Request) -> Response:
    return await _speichern(request, "seite", "seite")


async def _weiter(request: Request, pfad: str, pruefen=None, gerade: str = ASSISTENT_WEG,
                  ohne_koerper: bool = False) -> Response:
    """Schreibende Route: CSRF, JSON-Objekt, Formpruefung (pruefen(body) -> (nutzlast, None) | (None, grund)),
    Pult, Fehlerabbildung. ohne_koerper: nur CSRF, leerer Koerper an das Pult."""
    fehler = _csrf(request)
    if fehler is not None:
        return fehler
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, fehler = await _nur_eigene(request, iid)
    if fehler is not None:
        return fehler
    nutzlast: dict = {}
    if not ohne_koerper:
        body, fehler = await _koerper(request)
        if fehler is not None:
            return fehler
        nutzlast, grund = pruefen(body) if pruefen else (body, None)
        if grund:
            return json_grund(422, grund)
    try:
        r = await pult("POST", f"/inhalte/{iid}/{pfad}", nutzlast)
    except PultFehler as f:
        if f.art == "abgelehnt":
            return json_grund(422, f.grund or "Abgelehnt")
        return json_grund(503, gerade)
    if not isinstance(r, dict):
        return json_grund(503, gerade)
    return _json(r)


def _gestaltung_pruefen(body: dict):
    g = body.get("gestaltung")
    return ({"gestaltung": g}, None) if isinstance(g, dict) else (None, "Gestaltung fehlt")


def _chat_pruefen(body: dict):
    nachricht, kontext = body.get("nachricht"), body.get("kontext", {})
    if not isinstance(nachricht, str) or not nachricht.strip():
        return None, "Die Nachricht fehlt"
    if len(nachricht) > NACHRICHT_MAX:
        return None, f"Die Nachricht darf höchstens {NACHRICHT_MAX} Zeichen haben"
    if not isinstance(kontext, dict):
        return None, "kontext muss ein Objekt sein"
    if len(json.dumps(kontext, ensure_ascii=False).encode()) > KONTEXT_MAX:
        return None, "kontext ist zu groß (höchstens 4 KB)"
    return {"nachricht": nachricht, "kontext": kontext}, None


def _rueckgaengig_pruefen(body: dict):
    auftrag = _iid(body.get("auftrag"))
    return ({"auftrag": auftrag}, None) if auftrag else (None, "auftrag fehlt")


def _stopp_pruefen(body: dict):
    art, auftrag = body.get("art"), body.get("auftrag")
    if art not in ("behalten", "verwerfen"):
        return None, "art muss behalten oder verwerfen sein"
    nutzlast = {"art": art}
    if auftrag is not None:
        if _iid(auftrag) is None or not isinstance(auftrag, str):
            return None, "auftrag muss eine Auftrags-ID sein"
        nutzlast["auftrag"] = _iid(auftrag)
    return nutzlast, None


def _flaechen(body: dict):
    f = body.get("flaechen", [])
    return f if isinstance(f, list) and all(isinstance(b, str) for b in f) else None


def _vorschau_pruefen(body: dict):
    f = _flaechen(body) if "flaechen" in body else None
    return ({"flaechen": f}, None) if f is not None else (None, "flaechen muss eine Liste von Block-IDs sein")


def _export_pruefen(body: dict):
    if body.get("bestaetigt") is not True:
        return None, "Export nur mit Bestätigung"
    newsletter, f = body.get("newsletter", False), _flaechen(body)
    if not isinstance(newsletter, bool):
        return None, "newsletter muss true oder false sein"
    if f is None:
        return None, "flaechen muss eine Liste von Block-IDs sein"
    return {"newsletter": newsletter, "flaechen": f, "bestaetigt": True}, None


async def gestaltung(request: Request) -> Response:
    return await _weiter(request, "gestaltung", _gestaltung_pruefen, "Gestaltung gerade nicht möglich")


async def chat(request: Request) -> Response:
    return await _weiter(request, "chat", _chat_pruefen)


async def chat_rueckgaengig(request: Request) -> Response:
    return await _weiter(request, "chat/rueckgaengig", _rueckgaengig_pruefen)


async def chat_stopp(request: Request) -> Response:
    return await _weiter(request, "chat/stopp", _stopp_pruefen)


async def export_vorschau(request: Request) -> Response:
    return await _weiter(request, "export/vorschau", _vorschau_pruefen)


async def export(request: Request) -> Response:
    return await _weiter(request, "export", _export_pruefen)


async def einreichen(request: Request) -> Response:
    """Legt den Entwurf in die Freigaben von Sales. Versendet nichts."""
    return await _weiter(request, "einreichen", lambda _b: ({"von": VON}, None), "Marketing gerade nicht erreichbar")


async def zurueckziehen(request: Request) -> Response:
    return await _weiter(request, "zurueckziehen", lambda _b: ({"von": VON}, None),
                         "Marketing gerade nicht erreichbar")


async def marke_hinweis_aus(request: Request) -> Response:
    return await _weiter(request, "marke_hinweis_aus", lambda _b: ({}, None), "Marketing gerade nicht erreichbar")


async def chat_stand(request: Request) -> Response:
    """Nur lesen: ohne CSRF, hinter dem Schluessel."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, abgewiesen = await _nur_eigene(request, iid)
    if abgewiesen is not None:
        return abgewiesen
    try:
        r = await pult("GET", f"/inhalte/{iid}/chat")
    except PultFehler:
        return json_grund(503, ASSISTENT_WEG)
    return _json(r) if isinstance(r, dict) else json_grund(503, ASSISTENT_WEG)


async def stand(request: Request) -> Response:
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, abgewiesen = await _nur_eigene(request, iid)
    if abgewiesen is not None:
        return abgewiesen
    try:
        d = await pult("GET", f"/inhalte/{iid}")
        b = await pult("GET", f"/inhalte/{iid}/bilder")
    except PultFehler:
        return json_grund(503, "Stand gerade nicht abrufbar")
    fassungen = (d or {}).get("fassungen") or []
    erste = fassungen[0].get("fassung") if fassungen and isinstance(fassungen[0], dict) else 0
    return _json({"fassung": erste if _ganze_zahl(erste, 0) else 0, "auftraege": (b or {}).get("auftraege") or []})


async def vorschau(request: Request) -> Response:
    """Vorschau einer Fassung im eigenen, abgeschotteten Fenster (mail, handy oder seite)."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.path_params.get("iid"))
    roh = request.query_params.get("fassung", "")
    fmt = request.query_params.get("format", "mail")
    if iid is None or not FASSUNG_ZAHL.fullmatch(roh) or fmt not in ("mail", "handy", "seite"):
        return _gerahmt("<p>Vorschau nicht möglich.</p>", status=422)
    wahl, abgewiesen = await _nur_eigene(request, iid, gerahmt=True)
    if abgewiesen is not None:
        return abgewiesen
    basis = bild_basis(wahl.firma if wahl is not None else None)
    q = urllib.parse.urlencode({"fassung": int(roh), "format": fmt, "bild_basis": basis})
    try:
        inhalt, typ = await pult("GET", f"/inhalte/{iid}/vorschau?{q}", roh=True)
    except PultFehler as f:
        if f.art == "abgelehnt":
            return _gerahmt(f"<p>Vorschau nicht möglich: {e(f.grund)}</p>", status=422)
        return _gerahmt("<p>Marketing gerade nicht erreichbar.</p>", status=503)
    return _gerahmt(inhalt, typ)


async def vorlagen_json(request: Request) -> Response:
    """Freigegebene Vorlagen der Firma des NEWSLETTERS (nicht des Cookies)."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, abgewiesen = await _nur_eigene(request, iid)
    if abgewiesen is not None:
        return abgewiesen
    mandant, abgewiesen = await _firma_des_inhalts(iid)
    if abgewiesen is not None:
        return abgewiesen
    try:
        r = await pult("GET", "/vorlagen?" + urllib.parse.urlencode({"mandant": mandant, "status": "freigegeben"}))
    except PultFehler:
        return json_grund(503, "Vorlagen gerade nicht abrufbar")
    liste = r.get("vorlagen") if isinstance(r, dict) else None
    if not isinstance(liste, list):
        return json_grund(503, "Vorlagen gerade nicht abrufbar")
    collagen, bloecke = vorlagen_teilen(liste)
    # Mit einer freigegebenen Collage-Vorlage entstehen aus Block-Vorlagen keine NEUEN Entwuerfe (neu: false)
    return _json({"vorlagen": [{"name": v["name"], "beschreibung": str(v.get("beschreibung") or ""),
                                "fassung": v.get("fassung"), "format": "seite" if v.get("format") == "seite" else "bloecke",
                                "neu": v.get("format") == "seite" or not collagen}
                               for v in collagen + bloecke]})


async def vorlage_bild(request: Request) -> Response:
    """Mini-Vorschau einer Vorlage mit der Firma des Newsletters, gerahmt - auch Fehler."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    name, iid = str(request.path_params.get("name", "")), _iid(request.path_params.get("iid"))
    if not VORLAGE_NAME.match(name) or iid is None:
        return _gerahmt("<p>Unbekannte Vorlage.</p>", status=404)
    wahl, abgewiesen = await _nur_eigene(request, iid, gerahmt=True)
    if abgewiesen is not None:
        return abgewiesen
    mandant, abgewiesen = await _firma_des_inhalts(iid)
    if abgewiesen is not None:
        return _gerahmt(f"<p>{e(json.loads(abgewiesen.body)['grund'])}</p>", status=abgewiesen.status_code)
    q = {"format": "seite" if request.query_params.get("format") == "seite" else "mail", "mandant": mandant}
    if (b := bild_basis(wahl.firma if wahl is not None else None)):
        q["bild_basis"] = b
    try:
        inhalt, typ = await pult("GET", f"/vorlagen/{name}/vorschau?{urllib.parse.urlencode(q)}", roh=True)
    except PultFehler as f:
        if f.art == "abgelehnt":
            return _gerahmt(f"<p>Vorschau nicht möglich: {e(f.grund)}</p>", status=422)
        return _gerahmt("<p>Marketing gerade nicht erreichbar.</p>", status=503)
    return _gerahmt(inhalt, typ)


async def vorlage(request: Request) -> Response:
    """Vorlage auf diesen Entwurf anwenden (neue Fassung) oder als neuen Entwurf anlegen; die API prueft Status."""
    fehler = _csrf(request)
    if fehler is not None:
        return fehler
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, fehler = await _nur_eigene(request, iid)
    if fehler is not None:
        return fehler
    body, fehler = await _koerper(request)
    if fehler is not None:
        return fehler
    name, art = body.get("vorlage"), body.get("art")
    if not isinstance(name, str) or not VORLAGE_NAME.match(name):
        return json_grund(422, "Unbekannte Vorlage")
    if art not in ("anwenden", "neu"):
        return json_grund(422, "art muss „anwenden“ oder „neu“ sein")
    if art == "anwenden":
        basis = body.get("basis_fassung")
        if not _ganze_zahl(basis, 0):
            return json_grund(422, "basis_fassung muss eine ganze Zahl ab 0 sein")
        try:
            r = await pult("POST", f"/inhalte/{iid}/vorlage", {"vorlage": name, "basis_fassung": basis, "von": VON})
        except PultFehler as f:
            return _pult_fehler(f, "Anwenden")
        fassung = r.get("fassung") if isinstance(r, dict) else None
        return _json({"fassung": fassung}) if _ganze_zahl(fassung, 0) else json_grund(503, "Anwenden gerade nicht möglich")
    titel = body.get("titel")
    if not isinstance(titel, str) or not titel.strip() or len(titel.strip()) > TITEL_MAX:
        return json_grund(422, f"Der Titel fehlt oder ist länger als {TITEL_MAX} Zeichen.")
    mandant, abgewiesen = await _firma_des_inhalts(iid)
    if abgewiesen is not None:
        return abgewiesen
    try:
        r = await pult("POST", "/inhalte/aus_vorlage", {"vorlage": name, "titel": titel.strip(), "mandant": mandant})
    except PultFehler as f:
        return _pult_fehler(f, "Anlegen")
    neue_id = _iid(r.get("id")) if isinstance(r, dict) else None
    if not neue_id:
        return json_grund(503, "Anlegen gerade nicht möglich")
    antwort = {"editor_url": f"{SEITE}/{neue_id}"}
    if (w := warnungen_aus(r)):
        antwort["warnungen"] = w
    return _json(antwort)


async def pruefung(request: Request) -> Response:
    """Schoenheitspruefung einer Collage-Fassung. Nur lesen: ohne CSRF, hinter dem Schluessel."""
    zu = _zugang(request)
    if zu is not None:
        return zu
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, abgewiesen = await _nur_eigene(request, iid)
    if abgewiesen is not None:
        return abgewiesen
    pfad, roh = f"/inhalte/{iid}/pruefung", request.query_params.get("fassung")
    if roh is not None:
        if not FASSUNG_ZAHL.fullmatch(roh):
            return json_grund(422, "fassung muss eine ganze Zahl ab 1 sein")
        pfad += f"?fassung={int(roh)}"
    try:
        r = await pult("GET", pfad)
    except PultFehler as f:
        if f.art == "abgelehnt":
            return json_grund(422, f.grund or "Abgelehnt")
        return json_grund(503, f.detail if 0 < len(f.detail) <= WARNUNG_MAX else PRUEFUNG_WEG)
    befunde = befunde_aus(r)
    return _json({"befunde": befunde}) if befunde is not None else json_grund(503, PRUEFUNG_WEG)


async def wiederherstellen(request: Request) -> Response:
    """Eine alte Fassung als neue Fassung anlegen (nur Editor-Format, nur Entwurf - die API prueft)."""
    fehler = _csrf(request)
    if fehler is not None:
        return fehler
    iid = _iid(request.path_params.get("iid"))
    if iid is None:
        return json_grund(422, "iid ist ungültig")
    _, fehler = await _nur_eigene(request, iid)
    if fehler is not None:
        return fehler
    body, fehler = await _koerper(request)
    if fehler is not None:
        return fehler
    fassung, basis = body.get("fassung"), body.get("basis_fassung")
    if not _ganze_zahl(fassung, 1) or not _ganze_zahl(basis, 0):
        return json_grund(422, "fassung (ab 1) und basis_fassung (ab 0) müssen ganze Zahlen sein")
    try:
        r = await pult("POST", f"/inhalte/{iid}/wiederherstellen", {"fassung": fassung, "basis_fassung": basis, "von": VON})
    except PultFehler as f:
        return _pult_fehler(f, "Wiederherstellen")
    neu = r.get("fassung") if isinstance(r, dict) else None
    if not _ganze_zahl(neu, 0):
        return json_grund(503, "Wiederherstellen gerade nicht möglich")
    roh = r.get("platzhalter")
    platzhalter = [n for n in roh if isinstance(n, str) and 0 < len(n) <= 200][:50] if isinstance(roh, list) else []
    return _json({"fassung": neu, "platzhalter": platzhalter})


# (Pfad unter SEITE, Funktion, Methode) - feste Pfade VOR {iid}, sonst faenge der Platzhalter sie ab
ROUTEN = (
    ("/medien.json", medien_json, "GET"),
    ("/medien/loeschen", medien_loeschen, "POST"),
    ("/medien/{name}", medien_bild, "GET"),
    ("/schriften.css", schriften_css, "GET"),
    ("/schrift/{datei}", schrift, "GET"),
    ("/paket/{datei}", paket, "GET"),
    ("/bild/{token}/{name}", vorschau_bild, "GET"),
    ("/bild/{token}/{marke}/{name}", vorschau_bild_marke, "GET"),      # Welle 1b: an eine feste Marke gebunden
    ("/{iid}", seite, "GET"),
    ("/{iid}/speichern", speichern, "POST"),
    ("/{iid}/seite", seite_speichern, "POST"),
    ("/{iid}/einreichen", einreichen, "POST"),
    ("/{iid}/zurueckziehen", zurueckziehen, "POST"),
    ("/{iid}/marke-hinweis-aus", marke_hinweis_aus, "POST"),
    ("/{iid}/anhang", anhang, "POST"),
    ("/{iid}/medien/zuordnung", medien_zuordnung, "POST"),
    ("/{iid}/gestaltung", gestaltung, "POST"),
    ("/{iid}/chat", chat, "POST"),
    ("/{iid}/chat.json", chat_stand, "GET"),
    ("/{iid}/chat/rueckgaengig", chat_rueckgaengig, "POST"),
    ("/{iid}/chat/stopp", chat_stopp, "POST"),
    ("/{iid}/export/vorschau", export_vorschau, "POST"),
    ("/{iid}/export", export, "POST"),
    ("/{iid}/stand.json", stand, "GET"),
    ("/{iid}/vorschau", vorschau, "GET"),
    ("/{iid}/vorlagen.json", vorlagen_json, "GET"),
    ("/{iid}/vorlage-bild/{name}", vorlage_bild, "GET"),
    ("/{iid}/vorlage", vorlage, "POST"),
    ("/{iid}/wiederherstellen", wiederherstellen, "POST"),
    ("/{iid}/pruefung", pruefung, "GET"),
)

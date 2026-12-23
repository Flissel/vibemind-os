"""Markenaussehen fuer das Entwurfswerkzeug: aus der Antwort der Marketing-API werden Dateien.

Jedes Feld wird hier noch einmal geprueft, denn die Werte landen in CSS und in einem Text fuer den
Agenten. Ungueltiges faellt einzeln weg; bleibt nichts uebrig, baut der Dienst neutral.
"""
from __future__ import annotations

import base64
import http.client
import json
import logging
import re
import urllib.error
import urllib.request

from spaces.entwurf import werkzeug
from spaces.marketing.claw import schriften

LOG = logging.getLogger(__name__)

MARKE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")  # nur mit fullmatch: `$` liesse ein Zeilenende durch

_FARBE = re.compile(r"#[0-9a-fA-F]{6}")
_SCHLUESSEL = re.compile(r"[\x21-\x7e]+")
_NAMENSZEILE_MAX = 120
_LOGO_MAX = 2 * 1024 * 1024
_ANTWORT_MAX = 2 * ((_LOGO_MAX + 2) // 3 * 4) + 64 * 1024  # zwei groesste Logos als base64 und die kurzen Felder

# Feld der Antwort -> Bezeichnung in DESIGN.md
_FARBEN = {"akzent": "Akzentfarbe", "zweitfarbe": "Zweitfarbe", "grund": "Hintergrund", "text": "Textfarbe"}
_SCHRIFTEN = {"schrift_anzeige": "Schrift für Überschriften", "schrift_text": "Schrift für Fließtext"}
_LOGOS = {"logo": "Logo", "logo_dunkel": "Logo für dunkle Flächen"}

# Anfang der Daten-URL -> Endung und Dateianfang. SVG fehlt mit Absicht, es kann Skripte tragen.
_BILDARTEN = {"data:image/png;base64": (".png", b"\x89PNG\r\n\x1a\n"),
              "data:image/jpeg;base64": (".jpg", b"\xff\xd8\xff")}


def aus_antwort(antwort: object) -> dict[str, bytes]:
    """Dateien zum Hochladen: tokens.css, DESIGN.md und bis zu zwei Logos. {} heisst neutral."""
    if not isinstance(antwort, dict):
        return {}
    werte = {feld: farbe for feld in _FARBEN if (farbe := _farbe(antwort.get(feld)))}
    werte |= {feld: familie for feld in _SCHRIFTEN if (familie := schriften.css_familie(antwort.get(feld)))}
    logos = {feld: logo for feld in _LOGOS if (logo := _logo(antwort.get(feld)))}
    if not werte and not logos:
        return {}

    tokens, design, bilder = [], ["# Aussehen der Marke", ""], {}
    if name := _einzeilig(antwort.get("name")):
        design += [f"Name der Marke: {name}"[:_NAMENSZEILE_MAX], ""]
    for feld, wert in werte.items():
        variable = "--marke-" + feld.replace("_", "-")
        tokens.append(f"  {variable}: {wert};\n")
        design.append(f"- {(_FARBEN | _SCHRIFTEN)[feld]}: {wert} (in tokens.css: `{variable}`)")
    for feld, (endung, inhalt) in logos.items():
        datei = feld.replace("_", "-") + endung
        bilder[datei] = inhalt
        design.append(f"- {_LOGOS[feld]}: `{datei}`")
    return {"tokens.css": f":root {{\n{''.join(tokens)}}}\n".encode(),
            "DESIGN.md": ("\n".join(design) + "\n").encode(), **bilder}


def holen(basis_url: str | None, schluessel: str | None, marke: str | None, *,
          frist_s: float = 10.0) -> dict[str, bytes]:
    """Aussehen der Marke von der Marketing-API. Wirft nie: Ohne Aussehen wird neutral gebaut, nicht abgebrochen."""
    if not schluessel or not marke:  # so schaltet der Betreiber das Markenaussehen ab
        return {}
    if not _SCHLUESSEL.fullmatch(schluessel) or not MARKE.fullmatch(marke):
        return _nicht_geholt("Schluessel oder Marke enthaelt unerlaubte Zeichen")
    try:
        anfrage = urllib.request.Request(f"{(basis_url or '').rstrip('/')}/api/pult/marke/aussehen?mandant={marke}",
                                         headers={"X-Aussehen-Key": schluessel})
        with werkzeug.oeffner().open(anfrage, timeout=frist_s) as verbindung:
            roh = verbindung.read(_ANTWORT_MAX + 1)
        if len(roh) > _ANTWORT_MAX:
            return _nicht_geholt("Antwort zu gross")
        antwort = json.loads(roh)
    except urllib.error.HTTPError as fehler:
        fehler.close()
        return _nicht_geholt(f"HTTP {fehler.code}")
    # ValueError: kaputte Adresse, kein JSON, negative Blockgroesse. RecursionError: tief geschachteltes JSON.
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as fehler:
        return _nicht_geholt(type(fehler).__name__)  # nur die Klasse: der Text kann Adresse oder Antwort nennen
    if not isinstance(antwort, dict):
        return _nicht_geholt("Antwort ist kein JSON-Objekt")
    return aus_antwort(antwort)


def _nicht_geholt(grund: str) -> dict[str, bytes]:
    LOG.warning("Markenaussehen nicht geholt: %s", grund)
    return {}


def _farbe(wert: object) -> str | None:
    return wert if isinstance(wert, str) and _FARBE.fullmatch(wert) else None


def _logo(wert: object) -> tuple[str, bytes] | None:
    """Endung und Inhalt; None, wenn Art, Groesse, base64 oder Dateianfang nicht stimmen."""
    if not isinstance(wert, str):
        return None
    art, _, daten = wert.partition(",")
    if art not in _BILDARTEN:
        return None
    try:
        inhalt = base64.b64decode(daten, validate=True)
    except ValueError:
        return None
    endung, anfang = _BILDARTEN[art]
    return (endung, inhalt) if inhalt.startswith(anfang) and len(inhalt) <= _LOGO_MAX else None


def _einzeilig(wert: object) -> str:
    """Text ohne Umbrueche, Steuerzeichen und einzelne Surrogate; "" bei allem, was kein Text ist."""
    if not isinstance(wert, str):
        return ""
    return "".join(zeichen for zeichen in " ".join(wert.split()) if zeichen.isprintable())

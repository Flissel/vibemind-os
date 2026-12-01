"""Regeln der Space-Form: wie ein Auftrag aussieht, der einen eigenen Space baut.

Ein Space dieser Form besteht aus einer Seite (``public/index.html``), einem kleinen Server
(``src/server.js``) und einem Vertrag (``space.vertrag.json``), der sagt, welche Faehigkeiten
(Capabilities) der Space anbietet. Dieses Modul legt nur die Regeln fest und prueft sie:

- ``kennung``: macht aus einem Titel eine gueltige Kennung des Spaces;
- ``vertrag_pruefen`` / ``vertrag_lesen``: der Vertrag ist ein JSON-Objekt mit Kennung,
  Beschreibung, genau einem Prefix ``custom.<kennung>.`` und 1 bis 30 Capabilities;
- ``seite_pruefen``: die Seite hat einen Titel, ruft keine fremde Adresse auf, und der Server
  bindet an ``process.env.HOST``. Die Suche nach fremden Adressen ist eine Heuristik, keine
  Sicherheitsgrenze: sie sucht http://, https:// und // in src, href, action, fetch und url();
  ein gewoehnlicher Link nach aussen zaehlt als fremde Adresse, zur Laufzeit gebaute Adressen
  findet sie nicht;
- ``lesende_wege``: Pfade der lesenden Capabilities, die ohne Platzhalter aufrufbar sind.

Reines Modul: keine Prozesse, kein Netz, nur Standardbibliothek. Jede Pruefung liefert eine
Liste deutscher Saetze; leer heisst gueltig.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FORM = "space"
VERTRAG_DATEI = "space.vertrag.json"
PRUEFER_NAME = "space-form"

KENNUNG = re.compile(r"^[a-z][a-z0-9_]{2,30}$")
# Die eine Definition fuer Kennung und Marke eines Custom Space: ohne Anker, immer mit ``fullmatch``
# (ein Zeilenumbruch am Ende passt so nie).
KENNUNG_STRENG = re.compile(r"[a-z][a-z0-9_]{2,30}")
MARKE_STRENG = re.compile(r"v[0-9]{1,4}")
_VERB = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_WEG = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/api/[A-Za-z0-9_\-/{}.]*)$")
_MAX_CAPABILITIES = 30
_MAX_BESCHREIBUNG = 200

_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}

_TITEL = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_FREMD_ATTRIBUT = re.compile(r"""\b(?:src|href|action)\s*=\s*["']?\s*(?:https?:)?//""", re.IGNORECASE)
_FREMD_AUFRUF = re.compile(r"""\b(?:fetch|url)\(\s*["']?\s*https?://""", re.IGNORECASE)
_ENDUNGEN = {".html", ".js", ".css"}


def kennung(titel: str) -> str:
    """Macht aus einem Titel eine gueltige Kennung (passt immer auf ``KENNUNG``)."""
    text = titel.lower()
    for umlaut, ersatz in _UMLAUTE.items():
        text = text.replace(umlaut, ersatz)
    text = re.sub(r"[^a-z0-9]", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        return "s_space"
    if not text[0].isalpha():
        text = "s_" + text
    if len(text) < 3:
        text += "_space"
    return text[:31].rstrip("_")


def prefix(kennung_: str) -> str:
    """Der eine erlaubte Prefix des Spaces."""
    return f"custom.{kennung_}."


def _capability_pruefen(eintrag: Any, nr: int, pre: str) -> List[str]:
    gruende: List[str] = []
    if not isinstance(eintrag, dict):
        return [f"Capability {nr} ist kein Objekt."]
    name = eintrag.get("name")
    bezeichnung = f"Capability {nr}" if not isinstance(name, str) else f"Capability {name}"
    if not isinstance(name, str) or not name:
        gruende.append(f"{bezeichnung} hat keinen Namen.")
    elif not name.startswith(pre):
        gruende.append(f"Der Name {name} beginnt nicht mit {pre}")
    elif not _VERB.fullmatch(name[len(pre):]):
        gruende.append(f"Der Name {name} hat kein gueltiges Verb nach {pre} (Kleinbuchstaben, Ziffern, Unterstrich).")
    writes = eintrag.get("writes")
    if not isinstance(writes, bool):
        gruende.append(f"{bezeichnung}: writes muss true oder false sein.")
    weg = eintrag.get("weg")
    treffer = _WEG.fullmatch(weg) if isinstance(weg, str) else None
    if treffer is None:
        gruende.append(f"{bezeichnung}: Der Weg muss die Form 'GET /api/...' haben (Methode und Pfad unter /api/).")
    elif isinstance(writes, bool):
        methode = treffer.group(1)
        if not writes and methode != "GET":
            gruende.append(f"{bezeichnung} ist lesend (writes false) und braucht die Methode GET, nicht {methode}.")
        if writes and methode == "GET":
            gruende.append(f"{bezeichnung} ist schreibend (writes true) und darf nicht die Methode GET haben.")
    return gruende


def vertrag_pruefen(daten: Any, kennung_: str) -> List[str]:
    """Gruende, warum der Vertrag nicht gilt; leer heisst gueltig."""
    if not isinstance(daten, dict):
        return ["Der Vertrag ist kein JSON-Objekt"]
    gruende: List[str] = []
    pre = prefix(kennung_)
    if daten.get("id") != kennung_:
        gruende.append(f"Die Kennung im Vertrag (id) muss {kennung_} sein.")
    beschreibung = daten.get("description")
    if not isinstance(beschreibung, str) or not beschreibung.strip() or len(beschreibung) > _MAX_BESCHREIBUNG:
        gruende.append(f"Die Beschreibung (description) muss ein Text mit 1 bis {_MAX_BESCHREIBUNG} Zeichen sein.")
    prefixe = daten.get("prefixes")
    if not isinstance(prefixe, list) or len(prefixe) != 1:
        gruende.append(f"Der Vertrag braucht genau einen Prefix: {pre}")
    elif prefixe[0] != pre:
        gruende.append(f"Der Prefix muss {pre} lauten.")
    capabilities = daten.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        gruende.append("Der Vertrag braucht mindestens eine Capability.")
    else:
        if len(capabilities) > _MAX_CAPABILITIES:
            gruende.append(f"Der Vertrag darf höchstens {_MAX_CAPABILITIES} Capabilities haben.")
        gesehen: set = set()
        wege: set = set()
        for nr, eintrag in enumerate(capabilities, start=1):
            gruende.extend(_capability_pruefen(eintrag, nr, pre))
            name = eintrag.get("name") if isinstance(eintrag, dict) else None
            if isinstance(name, str):
                if name in gesehen:
                    gruende.append(f"Die Capability {name} steht doppelt im Vertrag.")
                gesehen.add(name)
            weg = eintrag.get("weg") if isinstance(eintrag, dict) else None
            if isinstance(weg, str) and _WEG.fullmatch(weg):
                if weg in wege:
                    gruende.append(f"Der Weg {weg} steht doppelt im Vertrag.")
                wege.add(weg)
    return gruende


def vertrag_lesen(ziel: Path) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Liest ``space.vertrag.json`` aus dem Zielordner; bei Fehler (None, Gruende)."""
    datei = Path(ziel) / VERTRAG_DATEI
    if not datei.is_file():
        return None, [f"Die Datei {VERTRAG_DATEI} fehlt"]
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, [f"{VERTRAG_DATEI} ist kein gültiges JSON"]
    if not isinstance(daten, dict):
        return None, ["Der Vertrag ist kein JSON-Objekt"]
    return daten, []


def seite_pruefen(ziel: Path) -> List[str]:
    """Prueft Seite und Server im Zielordner; wirft nie, fehlende oder unlesbare Dateien werden Gruende."""
    ziel = Path(ziel)
    gruende: List[str] = []
    unlesbar: set = set()

    def lesen(datei: Path) -> Optional[str]:
        try:
            return datei.read_text(encoding="utf-8", errors="replace")
        except OSError:
            rel = datei.relative_to(ziel).as_posix()
            if rel not in unlesbar:
                unlesbar.add(rel)
                gruende.append(f"{rel} ist nicht lesbar")
            return None

    index = ziel / "public" / "index.html"
    if not index.is_file():
        gruende.append("public/index.html fehlt.")
    else:
        text = lesen(index)
        if text is not None:
            titel = _TITEL.search(text)
            if titel is None or not titel.group(1).strip():
                gruende.append("public/index.html hat keinen Titel (title ist nötig und darf nicht leer sein).")
    oeffentlich = ziel / "public"
    if oeffentlich.is_dir():
        for datei in sorted(oeffentlich.rglob("*")):
            if not datei.is_file() or datei.suffix.lower() not in _ENDUNGEN:
                continue
            inhalt = lesen(datei)
            if inhalt is None:
                continue
            if _FREMD_ATTRIBUT.search(inhalt) or _FREMD_AUFRUF.search(inhalt):
                rel = datei.relative_to(ziel).as_posix()
                gruende.append(f"{rel} ruft eine fremde Adresse auf; die Seite darf nur den eigenen Server nutzen.")
    server = ziel / "src" / "server.js"
    if not server.is_file():
        gruende.append("src/server.js fehlt.")
    else:
        quelltext = lesen(server)
        if quelltext is not None and "process.env.HOST" not in quelltext:
            gruende.append("src/server.js muss an process.env.HOST binden.")
    return gruende


def lesende_wege(vertrag: Dict[str, Any]) -> List[str]:
    """Pfade der lesenden Capabilities, die ohne Platzhalter (``{``, ``:``) aufrufbar sind."""
    wege: List[str] = []
    for eintrag in vertrag.get("capabilities", []):
        if not isinstance(eintrag, dict) or eintrag.get("writes") is not False:
            continue
        weg = eintrag.get("weg")
        if not isinstance(weg, str) or "{" in weg or ":" in weg:
            continue
        teile = weg.split(" ", 1)
        if len(teile) == 2:
            wege.append(teile[1])
    return wege

"""Regeln der Space-Form: wie ein Auftrag aussieht, der einen eigenen Space baut.

Ein Space dieser Form besteht aus einer Seite (``public/index.html``), einem kleinen Server
(``src/server.js``) und einem Vertrag (``space.vertrag.json``), der sagt, welche Faehigkeiten
(Capabilities) der Space anbietet. Dieses Modul legt nur die Regeln fest und prueft sie:

- ``kennung``: macht aus einem Titel eine gueltige Kennung des Spaces;
- ``vertrag_pruefen`` / ``vertrag_lesen``: der Vertrag ist ein JSON-Objekt mit Kennung,
  Beschreibung, genau einem Prefix ``custom.<kennung>.`` und 1 bis 30 Capabilities; jede Capability
  hat ``methode``, ``pfad`` und optional ``parameter`` (das Format, das das Gehirn liest; die Regeln
  hier sind mindestens so streng wie dort);
- ``seite_pruefen``: die Seite hat einen Titel, ruft keine fremde Adresse auf, und der Server
  bindet an ``process.env.HOST``. Die Suche nach fremden Adressen ist eine Heuristik, keine
  Sicherheitsgrenze: sie sucht http://, https:// und // in src, href, action, fetch und url();
  ein gewoehnlicher Link nach aussen zaehlt als fremde Adresse, zur Laufzeit gebaute Adressen
  findet sie nicht;
- ``lesende_wege``: Pfade (``pfad``) der lesenden Capabilities, die ohne Platzhalter aufrufbar sind.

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
# Spiegel der Regeln des Gehirns (brain/the_brain/core/custom_spaces.py); beim Wort eine Spur strenger.
_VERB = re.compile(r"[a-z][a-z0-9_]{1,30}")
_PARAMETER_NAME = re.compile(r"[a-z][a-z0-9_]{0,30}")
_PFAD = re.compile(r"/api(?:/[a-z0-9_-]+|/\{[a-z][a-z0-9_]{0,30}\})+")
_PLATZHALTER = re.compile(r"\{([a-z][a-z0-9_]{0,30})\}")
METHODEN = ("GET", "POST", "PUT", "PATCH", "DELETE")
TYPEN = ("string", "integer", "number", "boolean")
_MAX_CAPABILITIES = 30
_MAX_PARAMETER = 10
_MAX_PFAD = 200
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


def kennung_fuer_abbild(kennung_: Any) -> bool:
    """Taugt die Kennung als Name eines Custom Space auf der VM? ``KENNUNG_STRENG`` und dazu kein Unterstrich am
    Ende und kein doppelter (sonst kein gueltiger Abbildname; ``kennung()`` macht solche nie). Die eine Regel fuer
    die Befoerderung und die Laufzeit."""
    return (isinstance(kennung_, str) and KENNUNG_STRENG.fullmatch(kennung_) is not None
            and not kennung_.endswith("_") and "__" not in kennung_)


def prefix(kennung_: str) -> str:
    """Der eine erlaubte Prefix des Spaces."""
    return f"custom.{kennung_}."


def _parameter_pruefen(eintrag: Dict[str, Any], bezeichnung: str) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """Gruende und die Parameter nach Namen (nur die benannten) einer Capability."""
    roh = eintrag.get("parameter")
    if roh is None:
        return [], {}
    if not isinstance(roh, list):
        return [f"{bezeichnung}: parameter muss eine Liste sein."], {}
    gruende: List[str] = []
    if len(roh) > _MAX_PARAMETER:
        gruende.append(f"{bezeichnung}: höchstens {_MAX_PARAMETER} Parameter erlaubt.")
    je_name: Dict[str, Dict[str, Any]] = {}
    for p in roh:
        if not isinstance(p, dict):
            gruende.append(f"{bezeichnung}: Ein Parameter ist kein Objekt.")
            continue
        name = p.get("name")
        if not isinstance(name, str) or not _PARAMETER_NAME.fullmatch(name):
            gruende.append(f"{bezeichnung}: Ein Parametername ist ungültig (Kleinbuchstaben, Ziffern, Unterstrich, "
                           "beginnt mit einem Buchstaben, höchstens 31 Zeichen).")
            continue
        if name in je_name:
            gruende.append(f"{bezeichnung}: Der Parameter {name} steht doppelt.")
            continue
        if p.get("typ") not in TYPEN:
            gruende.append(f"{bezeichnung}: Der Parameter {name} braucht einen typ aus {', '.join(TYPEN)}.")
        if not isinstance(p.get("pflicht"), bool):
            gruende.append(f"{bezeichnung}: pflicht des Parameters {name} muss true oder false sein.")
        je_name[name] = p
    return gruende, je_name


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
        gruende.append(f"Der Name {name} hat kein gültiges Wort nach {pre} "
                       "(2 bis 31 Zeichen: Kleinbuchstaben, Ziffern, Unterstrich, beginnt mit einem Buchstaben).")
    writes = eintrag.get("writes")
    if not isinstance(writes, bool):
        gruende.append(f"{bezeichnung}: writes muss true oder false sein.")
    methode, pfad = eintrag.get("methode"), eintrag.get("pfad")
    if "weg" in eintrag and methode is None and pfad is None:
        gruende.append(f"{bezeichnung}: Der Vertrag muss methode und pfad statt weg benutzen "
                       '(z. B. "methode": "GET", "pfad": "/api/notizen").')
        return gruende
    if methode not in METHODEN:
        gruende.append(f"{bezeichnung}: methode muss eine von {', '.join(METHODEN)} sein.")
    elif isinstance(writes, bool):
        if not writes and methode != "GET":
            gruende.append(f"{bezeichnung} ist lesend (writes false) und braucht die Methode GET, nicht {methode}.")
        if writes and methode == "GET":
            gruende.append(f"{bezeichnung} ist schreibend (writes true) und darf nicht die Methode GET haben.")
    parameter_gruende, je_name = _parameter_pruefen(eintrag, bezeichnung)
    gruende.extend(parameter_gruende)
    if not isinstance(pfad, str) or len(pfad) > _MAX_PFAD or not _PFAD.fullmatch(pfad):
        gruende.append(f"{bezeichnung}: pfad muss die Form /api/... haben (Kleinbuchstaben, Ziffern, _ und -, "
                       f"Platzhalter als {{name}}, höchstens {_MAX_PFAD} Zeichen).")
        return gruende
    plaetze = _PLATZHALTER.findall(pfad)
    for platz in sorted(set(plaetze)):
        if plaetze.count(platz) > 1:
            gruende.append(f"{bezeichnung}: Der Platzhalter {{{platz}}} steht mehrfach im pfad.")
        p = je_name.get(platz)
        if p is None:
            gruende.append(f"{bezeichnung}: Zum Platzhalter {{{platz}}} fehlt ein Parameter mit demselben Namen.")
        elif p.get("pflicht") is not True or p.get("typ") not in ("string", "integer"):
            gruende.append(f"{bezeichnung}: Der Parameter {platz} zum Platzhalter muss pflicht true und "
                           "typ string oder integer haben.")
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
            methode = eintrag.get("methode") if isinstance(eintrag, dict) else None
            pfad = eintrag.get("pfad") if isinstance(eintrag, dict) else None
            if methode in METHODEN and isinstance(pfad, str) and len(pfad) <= _MAX_PFAD and _PFAD.fullmatch(pfad):
                if (methode, pfad) in wege:
                    gruende.append(f"Der Weg {methode} {pfad} steht doppelt im Vertrag.")
                wege.add((methode, pfad))
    return gruende


def faehigkeiten_normalisiert(vertrag: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Die Capabilities eines gueltigen Vertrags in der Form der Liste fuer das Gehirn: je Eintrag nur
    name, writes, methode, pfad und parameter (name, typ, pflicht). Nie die Beschreibung."""
    out: List[Dict[str, Any]] = []
    for e in vertrag.get("capabilities") or []:
        out.append({
            "name": e["name"], "writes": e["writes"], "methode": e["methode"], "pfad": e["pfad"],
            "parameter": [{"name": p["name"], "typ": p["typ"], "pflicht": p["pflicht"]}
                          for p in e.get("parameter") or []],
        })
    return out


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
    """Pfade der lesenden Capabilities (GET), die ohne Platzhalter aufrufbar sind."""
    wege: List[str] = []
    for eintrag in vertrag.get("capabilities", []):
        if not isinstance(eintrag, dict) or eintrag.get("writes") is not False or eintrag.get("methode") != "GET":
            continue
        pfad = eintrag.get("pfad")
        if isinstance(pfad, str) and "{" not in pfad:
            wege.append(pfad)
    return wege

"""Regeln der Space-Form: wie ein Auftrag aussieht, der einen eigenen Space baut.

Ein Space dieser Form besteht aus einer Seite (``public/index.html``), einem kleinen Server
(``src/server.js``) und einem Vertrag (``space.vertrag.json``), der sagt, welche Faehigkeiten
(Capabilities) der Space anbietet. Dieses Modul legt nur die Regeln fest und prueft sie:

- ``kennung``: macht aus einem Titel eine gueltige Kennung des Spaces;
- ``vertrag_pruefen`` / ``vertrag_lesen``: der Vertrag ist ein JSON-Objekt mit Kennung,
  Beschreibung, genau einem Prefix ``custom.<kennung>.`` und 1 bis 30 Capabilities; jede Capability
  hat ``methode``, ``pfad`` und optional ``parameter`` (das Format, das das Gehirn liest; die Regeln
  hier sind mindestens so streng wie dort);
- ``seite_pruefen``: die Seite hat einen Titel und einen deckenden Hintergrund auf html oder body
  (sonst steht sie in der App dunkel auf dunkel), ruft keine fremde Adresse auf, und der Server
  bindet an ``process.env.HOST``. Die Suche nach fremden Adressen ist eine Heuristik, keine
  Sicherheitsgrenze: sie sucht http://, https:// und // in src, href, action, fetch und url();
  ein gewoehnlicher Link nach aussen zaehlt als fremde Adresse, zur Laufzeit gebaute Adressen
  findet sie nicht;
- ``lesende_wege``: Pfade (``pfad``) der lesenden Capabilities, die ohne Platzhalter aufrufbar sind;
- ``werkzeuge`` / ``agent_pruefen`` / ``agent_lesen`` / ``agent_vorschau`` / ``agent_fingerabdruck``: die
  Agenten-Datei ``space.agent.json`` (Name, Auftrag, Werkzeuge gleich den Woertern des Vertrags, Beispielsaetze,
  Gegenbeispiele, Prueffaelle).

Reines Modul: keine Prozesse, kein Netz, nur Standardbibliothek. Jede Pruefung liefert eine
Liste deutscher Saetze; leer heisst gueltig.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FORM = "space"
VERTRAG_DATEI = "space.vertrag.json"
PRUEFER_NAME = "space-form"
AGENT_DATEI = "space.agent.json"
MCP_WEG = "/mcp"
# Grenzen der Agenten-Datei: Mindestzahlen und Hoechstlaengen.
MIN_BEISPIELE = 5   # Beispielsaetze je Werkzeug
MIN_GEGEN = 5       # Gegenbeispiele insgesamt
MIN_PRUEF = 2       # Prueffaelle je Werkzeug
MAX_SATZ = 200      # Zeichen je Satz
MAX_SAETZE_JE = 20  # Beispielsaetze je Werkzeug
MAX_AUFTRAG = 400
MAX_NAME = 40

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

_STILBLOCK = re.compile(r"<style[^>]*>(.*?)</style>", re.IGNORECASE | re.DOTALL)
_KOMMENTAR = re.compile(r"/\*.*?\*/", re.DOTALL)
_KLAMMER = re.compile(r"[{}]")
_STIL_ATTRIBUT = re.compile(
    r"""<(html|body)\b[^>]*?\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE | re.DOTALL)
_VARIABLE = re.compile(r"(?<![\w-])(--[\w-]+)\s*:\s*([^;{}]+)")
_WORT = re.compile(r"-?[a-z][a-z-]*")
_ZAHL = re.compile(r"[\d.+-][\w.%+-]*")
# Woerter der background-Kurzform, die keine Farbe sind (Wiederholung, Lage, Groesse, Box, Anheftung)
_KEIN_FARBWORT = frozenset({
    "repeat", "repeat-x", "repeat-y", "no-repeat", "space", "round", "fixed", "scroll", "local", "center",
    "top", "bottom", "left", "right", "cover", "contain", "auto", "border-box", "padding-box", "content-box",
    "text", "important"})
# Nicht deckend (oder keine Angabe): sofort rot
_NICHT_DECKEND = frozenset({"transparent", "inherit", "initial", "unset", "revert", "revert-layer",
                            "currentcolor", "none"})
_BILD_FUNKTIONEN = frozenset({"linear-gradient", "radial-gradient", "conic-gradient", "repeating-linear-gradient",
                              "repeating-radial-gradient", "repeating-conic-gradient", "url", "image-set", "image", "cross-fade",
                              "element", "paint"})
# Die benannten Farben des CSS Color Module (ohne transparent)
_FARBNAMEN = frozenset("""aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue
blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue
darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid
darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink
deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold
goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender lavenderblush
lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey
lightpink lightsalmon lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime
limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen
mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin
navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise
palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue
saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow
springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow
yellowgreen""".split())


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


def _alpha_eins(text: str) -> bool:
    """True, wenn ein Alphawert (Zahl oder Prozent) 1 ist."""
    text = text.strip()
    prozent = text.endswith("%")
    text = text.rstrip("%")
    try:
        wert = float(text)
    except ValueError:
        return False
    return wert == (100.0 if prozent else 1.0)


def _klammer_ende(text: str, offen: int) -> int:
    """Position der zur Klammer bei ``offen`` passenden schliessenden Klammer, sonst -1."""
    tiefe = 0
    for i in range(offen, len(text)):
        if text[i] == "(":
            tiefe += 1
        elif text[i] == ")":
            tiefe -= 1
            if tiefe == 0:
                return i
    return -1


def _teilen(text: str, trenner: str) -> List[str]:
    """Teilt an ``trenner``, aber nicht innerhalb von Klammern oder Anfuehrungszeichen."""
    teile: List[str] = []
    tiefe = 0
    quelle = ""
    start = 0
    for i, zeichen in enumerate(text):
        if quelle:
            if zeichen == quelle:
                quelle = ""
        elif zeichen in "\"'":
            quelle = zeichen
        elif zeichen == "(":
            tiefe += 1
        elif zeichen == ")":
            tiefe = max(0, tiefe - 1)
        elif zeichen == trenner and tiefe == 0:
            teile.append(text[start:i])
            start = i + 1
    teile.append(text[start:])
    return teile


def _farbfunktion_deckend(name: str, innen: str) -> bool:
    """rgb/rgba/hsl/hsla: deckend ohne Alpha oder mit Alpha 1."""
    if "/" in innen:
        alpha = innen.split("/", 1)[1].strip()
    else:
        felder = [f.strip() for f in innen.split(",")] if "," in innen else []
        alpha = felder[3] if len(felder) > 3 else ""
    return alpha == "" or _alpha_eins(alpha)


def _farbe_deckend(wert: str, variablen: Dict[str, str], tiefe: int = 0) -> bool:
    """Ist die erste Farbe in einem background-Wert deckend? Verlaeufe und Bilder zaehlen nicht als Farbe.
    Nur Hex, rgb/rgba, hsl/hsla, var() auf eine solche Farbe und echte CSS-Farbnamen sind Farben; alles
    andere (auch eine unbekannte Funktion oder ein unbekanntes Wort) ist keine."""
    wert = wert.lower().replace("!important", " ")
    i = 0
    while i < len(wert):
        zeichen = wert[i]
        if zeichen == "#":
            ende = i + 1
            while ende < len(wert) and wert[ende] in "0123456789abcdef":
                ende += 1
            hexa = wert[i + 1:ende]
            if ende < len(wert) and (wert[ende].isalnum() or wert[ende] in "_-"):
                return False
            return len(hexa) in (3, 6) or (len(hexa) == 4 and hexa[3] == "f") or (len(hexa) == 8 and hexa[6:] == "ff")
        treffer = _WORT.match(wert, i)
        if treffer:
            name = treffer.group(0)
            ende = treffer.end()
            if ende < len(wert) and wert[ende] == "(":
                zu = _klammer_ende(wert, ende)
                if zu < 0:
                    return False
                innen = wert[ende + 1:zu].strip()
                if re.sub(r"^-[a-z]+-", "", name) in _BILD_FUNKTIONEN:
                    i = zu + 1
                    continue
                if name in ("rgb", "rgba", "hsl", "hsla"):
                    return _farbfunktion_deckend(name, innen)
                if name == "var" and tiefe < 4:
                    kopf = _teilen(innen, ",")[0].strip()
                    return kopf in variablen and _farbe_deckend(variablen[kopf], variablen, tiefe + 1)
                return False
            if name in _NICHT_DECKEND:
                return False
            if name in _FARBNAMEN:
                return True
            if name in _KEIN_FARBWORT:
                i = ende
                continue
            return False
        zahl = _ZAHL.match(wert, i)
        i = zahl.end() if zahl else i + 1
    return False


def _regeln(css: str) -> List[Tuple[str, str]]:
    """(Selektorliste, Deklarationen) jeder Regel ohne weitere Klammern darin; linear in der Laenge."""
    regeln: List[Tuple[str, str]] = []
    letzte = 0          # Ende der letzten Klammer
    offen = -1          # Position der zuletzt geoeffneten Klammer, solange noch kein Block dazwischen kam
    selektor = ""
    for treffer in _KLAMMER.finditer(css):
        if treffer.group(0) == "{":
            selektor, offen, letzte = css[letzte:treffer.start()], treffer.start(), treffer.end()
        else:
            if offen >= 0:
                regeln.append((selektor, css[offen + 1:treffer.start()]))
            offen, letzte = -1, treffer.end()
    return regeln


def _hintergrund_deckend(text: str) -> bool:
    """Setzen die Stile in ``text`` (eine HTML-Seite) einen deckenden Hintergrund auf html oder body?

    Heuristik ohne CSS-Parser: Regeln, deren Selektorliste ``html`` oder ``body`` als ganzen einfachen
    Selektor enthaelt, und ``style``-Attribute an html/body. Die letzte background- oder
    background-color-Angabe je Element gilt."""
    bloecke = [_KOMMENTAR.sub(" ", b) for b in _STILBLOCK.findall(text)]
    variablen: Dict[str, str] = {}
    for block in bloecke:
        for name, wert in _VARIABLE.findall(block):
            variablen[name] = wert.strip()
    stand = {"html": False, "body": False}

    def anwenden(elemente: List[str], deklarationen: str) -> None:
        for deklaration in _teilen(deklarationen, ";"):
            eigenschaft, _, wert = deklaration.partition(":")
            if eigenschaft.strip().lower() in ("background", "background-color"):
                deckend = _farbe_deckend(wert, variablen)
                for element in elemente:
                    stand[element] = deckend

    for block in bloecke:
        for selektoren, deklarationen in _regeln(block):
            elemente = [s.strip().lower() for s in selektoren.split(",") if s.strip().lower() in ("html", "body")]
            if elemente:
                anwenden(elemente, deklarationen)
    for treffer in _STIL_ATTRIBUT.finditer(text):
        anwenden([treffer.group(1).lower()], _KOMMENTAR.sub(" ", treffer.group(2) or treffer.group(3) or ""))
    return stand["html"] or stand["body"]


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
            if not _hintergrund_deckend(text):
                gruende.append("Die Seite setzt keinen deckenden Hintergrund auf html oder body (erlaubt: Hex, rgb/rgba, hsl/hsla oder ein CSS-Farbname).")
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


def werkzeuge(vertrag: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Die Werkzeuge eines gueltigen Vertrags in Vertragsreihenfolge: je Capability der Name (das Wort nach
    ``custom.<kennung>.``), die Beschreibung (aus dem Vertrag, sonst Methode und Pfad), ob sie schreibt, Methode,
    Pfad und Parameter."""
    out: List[Dict[str, Any]] = []
    for f in faehigkeiten_normalisiert(vertrag):
        roh = next((e for e in vertrag.get("capabilities") or [] if e.get("name") == f["name"]), {})
        beschreibung = roh.get("description")
        if not isinstance(beschreibung, str) or not beschreibung.strip():
            beschreibung = f"{f['methode']} {f['pfad']}"
        out.append({"name": f["name"].rsplit(".", 1)[-1], "beschreibung": beschreibung, "schreibt": f["writes"],
                    "methode": f["methode"], "pfad": f["pfad"], "parameter": f["parameter"]})
    return out


def _norm(satz: str) -> str:
    return satz.strip().lower()


def _saetze_pruefen(liste: Any, bezeichnung: str) -> Tuple[List[str], List[str]]:
    """Gruende und die gueltigen Saetze einer Liste von Saetzen (Text, nicht leer, hoechstens MAX_SATZ)."""
    if not isinstance(liste, list):
        return [f"{bezeichnung} muss eine Liste sein."], []
    gruende: List[str] = []
    gut: List[str] = []
    for satz in liste:
        if not isinstance(satz, str) or not satz.strip():
            gruende.append(f"{bezeichnung} enthält einen Satz, der kein Text oder leer ist.")
        elif len(satz) > MAX_SATZ:
            gruende.append(f"{bezeichnung} enthält einen Satz mit mehr als {MAX_SATZ} Zeichen.")
        else:
            gut.append(satz)
    return gruende, gut


def agent_pruefen(daten: Any, vertrag: Dict[str, Any]) -> List[str]:
    """Gruende, warum die Agenten-Datei nicht gilt; leer heisst gueltig. ``vertrag`` ist ein gueltiger Vertrag."""
    if not isinstance(daten, dict):
        return ["Die Agenten-Datei ist kein JSON-Objekt"]
    gruende: List[str] = []
    name = daten.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        gruende.append(f"Der Name muss ein Text mit 1 bis {MAX_NAME} Zeichen sein.")
    auftrag = daten.get("auftrag")
    if not isinstance(auftrag, str) or not auftrag.strip() or len(auftrag) > MAX_AUFTRAG:
        gruende.append(f"Der Auftrag muss ein Text mit 1 bis {MAX_AUFTRAG} Zeichen sein.")
    # Werkzeuge: genau die Woerter des Vertrags.
    erwartet = [w["name"] for w in werkzeuge(vertrag)]
    roh = daten.get("werkzeuge")
    if not isinstance(roh, list) or not all(isinstance(w, str) for w in roh):
        gruende.append("werkzeuge muss eine Liste von Namen sein.")
        namen: List[str] = []
    else:
        namen = roh
        for w in sorted({w for w in namen if namen.count(w) > 1}):
            gruende.append(f"Das Werkzeug {w} steht doppelt in werkzeuge.")
        for w in erwartet:
            if w not in namen:
                gruende.append(f"Das Werkzeug {w} aus dem Vertrag fehlt in werkzeuge.")
        for w in dict.fromkeys(namen):
            if w not in erwartet:
                gruende.append(f"Das Werkzeug {w} steht nicht im Vertrag.")
    bekannt = set(erwartet) | set(namen)  # Folgefehler nur fuer Namen, die sonst nirgends vorkommen
    # Beispielsaetze je Werkzeug.
    beispiele = daten.get("beispielsaetze")
    alle_beispiele: set = set()
    if not isinstance(beispiele, dict):
        gruende.append("beispielsaetze muss ein Objekt mit einer Liste je Werkzeug sein.")
    else:
        for schluessel in beispiele:
            if schluessel not in bekannt:
                gruende.append(f"beispielsaetze nennt {schluessel}, das kein Werkzeug der Datei ist.")
        for w in erwartet:
            if w not in beispiele:
                gruende.append(f"Das Werkzeug {w} hat keine Beispielsätze.")
                continue
            fehler, saetze = _saetze_pruefen(beispiele[w], f"Die Beispielsätze von {w}")
            gruende.extend(fehler)
            if isinstance(beispiele[w], list):
                if len(beispiele[w]) < MIN_BEISPIELE:
                    gruende.append(f"Das Werkzeug {w} braucht mindestens {MIN_BEISPIELE} Beispielsätze "
                                   f"(es hat {len(beispiele[w])}).")
                if len(beispiele[w]) > MAX_SAETZE_JE:
                    gruende.append(f"Das Werkzeug {w} darf höchstens {MAX_SAETZE_JE} Beispielsätze haben.")
            alle_beispiele.update(_norm(s) for s in saetze)
    # Gegenbeispiele.
    gegen = daten.get("gegenbeispiele")
    fehler, gegen_saetze = _saetze_pruefen(gegen, "Die Gegenbeispiele")
    gruende.extend(fehler)
    if isinstance(gegen, list):
        if len(gegen) < MIN_GEGEN:
            gruende.append(f"Es braucht mindestens {MIN_GEGEN} Gegenbeispiele (es gibt {len(gegen)}).")
        for satz in gegen_saetze:
            if _norm(satz) in alle_beispiele:
                gruende.append(f"Das Gegenbeispiel „{satz}“ ist zugleich ein Beispielsatz.")
    # Prueffaelle.
    faelle = daten.get("prueffaelle")
    if not isinstance(faelle, list):
        gruende.append("prueffaelle muss eine Liste sein.")
    else:
        je_werkzeug: Dict[str, int] = {}
        for fall in faelle:
            satz = fall.get("satz") if isinstance(fall, dict) else None
            werkzeug = fall.get("werkzeug") if isinstance(fall, dict) else None
            if not isinstance(satz, str) or not satz.strip() or len(satz) > MAX_SATZ:
                gruende.append(f"Ein Prüffall braucht einen satz (Text mit 1 bis {MAX_SATZ} Zeichen).")
                continue
            if not isinstance(werkzeug, str) or werkzeug not in bekannt:
                gruende.append(f"Der Prüffall „{satz}“ nennt ein unbekanntes Werkzeug ({werkzeug}).")
                continue
            je_werkzeug[werkzeug] = je_werkzeug.get(werkzeug, 0) + 1
            if _norm(satz) in alle_beispiele:
                gruende.append(f"Der Prüffall „{satz}“ ist zugleich ein Beispielsatz.")
        for w in erwartet:
            if je_werkzeug.get(w, 0) < MIN_PRUEF:
                gruende.append(f"Das Werkzeug {w} braucht mindestens {MIN_PRUEF} Prüffälle "
                               f"(es hat {je_werkzeug.get(w, 0)}).")
    return gruende


def agent_lesen(ziel: Path) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Liest ``space.agent.json`` aus dem Zielordner; bei Fehler (None, Gruende)."""
    datei = Path(ziel) / AGENT_DATEI
    if not datei.is_file():
        return None, [f"{AGENT_DATEI} fehlt"]
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, [f"{AGENT_DATEI} ist kein gültiges JSON"]
    if not isinstance(daten, dict):
        return None, ["Die Agenten-Datei ist kein JSON-Objekt"]
    return daten, []


def agent_vorschau(daten: Dict[str, Any], vertrag: Dict[str, Any]) -> Dict[str, Any]:
    """Was Seite und Ablage von der Agenten-Datei zeigen: Name, Auftrag und die Werkzeuge (Name, schreibt und
    Beschreibung aus dem Vertrag)."""
    return {"name": daten.get("name"), "auftrag": daten.get("auftrag"),
            "werkzeuge": [{"name": w["name"], "schreibt": w["schreibt"], "beschreibung": w["beschreibung"]}
                          for w in werkzeuge(vertrag)]}


def agent_fingerabdruck(ziel: Path) -> Optional[str]:
    """sha256 (Hex) dessen, was der Mensch bestaetigt: die Bytes von ``space.agent.json`` und von
    ``space.vertrag.json`` (daher stammen "schreibt" und die Beschreibungen der Werkzeuge). ``None``, wenn die
    Agenten-Datei fehlt oder nicht lesbar ist; fehlt nur der Vertrag, zaehlt die Agenten-Datei allein."""
    try:
        agent = (Path(ziel) / AGENT_DATEI).read_bytes()
    except OSError:
        return None
    try:
        vertrag: Optional[bytes] = (Path(ziel) / VERTRAG_DATEI).read_bytes()
    except OSError:
        vertrag = None
    if vertrag is None:
        return hashlib.sha256(agent).hexdigest()
    summe = hashlib.sha256()
    for teil in (agent, vertrag):   # mit Laenge davor: die Grenze zwischen den Dateien zaehlt mit
        summe.update(len(teil).to_bytes(8, "big"))
        summe.update(teil)
    return summe.hexdigest()

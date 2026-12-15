"""Rueckweg des fertigen Videos nach Rowboat: reine Funktionen fuer den Werkbank-Boten.

Wird ein Video aus einem Rowboat-Konzept (``knowledge/Konzepte/<Name>.html``) fertig, legt der Bote daneben die
Notiz ``knowledge/Konzepte/<Name> \u2013 Video.md`` an und ergaenzt im Konzept einen Verweis darauf. Dieses Modul baut
nur Texte, ohne Netz, Datenbank oder Dateien:

- ``konzept_name(pfad)``: Name aus einem gueltigen Konzeptpfad, sonst None (strenge Pfadgrenze, Entwurf
  ``docs/superpowers/specs/2026-12-15-video-rueckweg-design.md``).
- ``notiz_pfad(name)``: Pfad der Notiz neben dem Konzept.
- ``notiz_text(fertig, name, anzeige_url)``: Inhalt der Notiz. Jeder Wert einzeilig, ohne ``[ ] ( )``, ohne
  Steuerzeichen, gekappt auf 160 Zeichen (kein eingeschleuster Link).
- ``konzept_ergaenzen(html, name, fertig)``: Konzeptseite mit Verweis (``bezuege`` im Datenblock und Kasten vor
  ``</body>``) oder None, wenn das Konzept unberuehrt bleiben muss.

Der Datenblock bleibt Zeichen fuer Zeichen gleich bis auf den Wert von ``bezuege``: er wird nicht neu serialisiert,
der neue Eintrag wird als JSON-Text direkt nach dem oeffnenden ``[`` eingefuegt. Danach wird die neue Seite mit
``konzept_lesen`` (byte-gleiche Kopie des Rowboat-Pruefers) gelesen und nur bei gueltigem Block, gleichem ``video``,
gleichen uebrigen Schluesseln und Blocklaenge <= ``BLOCK_MAX`` zurueckgegeben.
"""
from __future__ import annotations

import html as _html
import json
import math
import re
from dataclasses import dataclass
from urllib.parse import quote

from spaces.marketing.workers import konzept_lesen

KASTEN_ID = "rowboat-video-rueckweg"
KONZEPT_ORDNER = "knowledge/Konzepte"
PFAD_MAX = 500                  # UTF-16-Einheiten, wie String.length in Rowboat
WERT_MAX = 160
GEDANKENSTRICH = "\u2013"

_KASTEN_ANFANG = f'<aside id="{KASTEN_ID}"'
_KASTEN_ENDE = "</aside>"
_BODY_ENDE = re.compile(r"</body>", re.IGNORECASE | re.ASCII)
_KLAMMERN = str.maketrans("", "", "[]()")
_JSON_WS = " \t\n\r"


@dataclass(frozen=True)
class Fertig:
    """Ein fertiges Video zu einem Rowboat-Konzept (juengster fertiger Auftrag je Konzept)."""
    auftrag_id: str
    konzept_pfad: str
    datei: str
    fassung: int
    dauer_s: float
    fertig_um: str              # schon als TT.MM.JJJJ HH:MM (Europe/Berlin)
    fertig_ts: float            # Epoch von w.geaendert, zum Ordnen


# --- Pfade -----------------------------------------------------------------------------------------------

def _steuerzeichen(z: str) -> bool:
    c = ord(z)
    return c < 0x20 or c == 0x7F or 0xD800 <= c <= 0xDFFF


def konzept_name(pfad: object) -> str | None:
    """Name aus ``knowledge/Konzepte/<Name>.html``; None fuer jeden anderen Pfad.

    Genau drei Segmente, ``<Name>`` nicht leer, ohne ``/``, ``\\``, ``:``, ``..``, ohne Steuerzeichen (< U+0020,
    U+007F), ohne Surrogate, nicht mit ``.`` beginnend (Rowboat lehnt solche Segmente ab), Gesamtlaenge <= 500.
    """
    if not isinstance(pfad, str) or not pfad:
        return None
    if any(_steuerzeichen(z) for z in pfad):
        return None
    if konzept_lesen.utf16_laenge(pfad) > PFAD_MAX:
        return None
    teile = pfad.split("/")
    if len(teile) != 3 or teile[0] != "knowledge" or teile[1] != "Konzepte":
        return None
    datei = teile[2]
    if not datei.endswith(".html"):
        return None
    name = datei[: -len(".html")]
    if not name or name.startswith(".") or ".." in name or "\\" in name or ":" in name:
        return None
    return name


def notiz_pfad(name: str) -> str:
    """``knowledge/Konzepte/<name> \u2013 Video.md`` (Gedankenstrich U+2013, je ein Leerzeichen davor und danach)."""
    return f"{KONZEPT_ORDNER}/{name} {GEDANKENSTRICH} Video.md"


def _bezug(name: str) -> str:
    return f"[[Konzepte/{name} {GEDANKENSTRICH} Video]]"


# --- Notiz -----------------------------------------------------------------------------------------------

def _einzeilig(v: object) -> str:
    """Einzeilig: jeder Leerraum wird ein Leerzeichen, Steuerzeichen und Surrogate fallen weg."""
    s = v if isinstance(v, str) else str(v)
    s = " ".join(s.split())
    s = "".join(z for z in s if not _steuerzeichen(z))
    return " ".join(s.split())


def _wert(v: object, max_laenge: int = WERT_MAX) -> str:
    """Notizwert: einzeilig, ohne ``[ ] ( )``, gekappt."""
    s = _einzeilig((v if isinstance(v, str) else str(v)).translate(_KLAMMERN))
    return s[:max_laenge].rstrip()


def _laenge(dauer_s: object) -> str:
    """Sekunden als ``m:ss`` (kaufmaennisch gerundet); unbrauchbar oder negativ -> ``0:00``."""
    try:
        x = float(dauer_s)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        x = 0.0
    if not math.isfinite(x) or x < 0:
        x = 0.0
    minuten, sekunden = divmod(int(math.floor(x + 0.5)), 60)
    return f"{minuten}:{sekunden:02d}"


def _ansehen(anzeige_url: object, auftrag_id: object) -> str | None:
    if not isinstance(anzeige_url, str):
        return None
    basis = anzeige_url.strip().rstrip("/")
    if not basis.lower().startswith(("http://", "https://")):
        return None
    return _wert(f"{basis}/oberflaeche/werkbank/{quote(str(auftrag_id), safe='')}")


def notiz_text(f: Fertig, name: str, anzeige_url: str) -> str:
    """Inhalt der Notiz ``knowledge/Konzepte/<Name> \u2013 Video.md``. Ohne (http/https-)URL entfaellt ``Ansehen``."""
    n = _wert(name)
    zeilen = [
        f"# Video: {n}",
        "",
        f"Konzept: [[Konzepte/{n}.html]]",
        f"Auftrag: {_wert(f.auftrag_id)[:8]}",
        f"Fassung: {_wert(f.fassung)}",
        f"L\u00e4nge: {_laenge(f.dauer_s)}",
        f"Fertig: {_wert(f.fertig_um)} (Ortszeit)",
        f"Datei: media-erzeugt/{_wert(f.datei)} (Mini-PC, ~/sales-claw)",
    ]
    link = _ansehen(anzeige_url, f.auftrag_id)
    if link:
        zeilen.append(f"Ansehen: {link}")
    return "\n".join(zeilen) + "\n"


# --- Verweis im Konzept ----------------------------------------------------------------------------------

def _json_literal(text: str) -> str:
    """JSON-Zeichenkette, sicher in ``<script>``: ``</`` als ``<\\/``, ``<!--`` als ``\\u003c!--``."""
    return json.dumps(text, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "\\u003c!--")


def _bezuege_stelle(roh: str) -> int | None:
    """Index des ``[`` des einzigen ``bezuege``-Werts auf oberster Ebene; None bei keinem, mehreren oder keinem Array.

    Kleiner Scanner ueber gueltiges JSON (vorher mit ``konzept_lesen.lesen`` geprueft): beachtet Zeichenketten mit
    Escapes und die Verschachtelungstiefe; Schluessel werden mit dem Leser von ``konzept_lesen`` entschluesselt.
    """
    n = len(roh)
    i = 0
    tiefe = 0
    erwarte_schluessel = False
    schluessel: str | None = None
    treffer: list[int] = []
    while i < n:
        z = roh[i]
        if z == '"':
            try:
                text, ende = konzept_lesen._text(roh, i)
            except ValueError:
                return None
            if tiefe == 1 and erwarte_schluessel:
                schluessel = text
                erwarte_schluessel = False
            i = ende
            continue
        if z in "{[":
            tiefe += 1
            if tiefe == 1:
                if z != "{":
                    return None
                erwarte_schluessel = True
        elif z in "}]":
            tiefe -= 1
        elif tiefe == 1 and z == ",":
            erwarte_schluessel = True
        elif tiefe == 1 and z == ":":
            j = i + 1
            while j < n and roh[j] in _JSON_WS:
                j += 1
            if schluessel == "bezuege":
                treffer.append(j)
            schluessel = None
            i = j
            continue
        i += 1
    if len(treffer) != 1:
        return None
    p = treffer[0]
    if p >= n or roh[p] != "[":
        return None
    return p


def _kasten(name: str, f: Fertig) -> str:
    anzeige = _html.escape(_einzeilig(name), quote=True)
    fassung = _html.escape(_einzeilig(f.fassung), quote=True)
    pfad = _html.escape(notiz_pfad(name), quote=True)
    return (f'{_KASTEN_ANFANG}>'
            f"<p>Video fertig (Fassung {fassung}, {_laenge(f.dauer_s)}): {anzeige}</p>"
            f'<button type="button" data-pfad="{pfad}" '
            "onclick=\"parent.postMessage({type:'rowboat:notiz-oeffnen',pfad:this.dataset.pfad},'*')\">"
            "Notiz zum Video \u00f6ffnen</button>"
            f"{_KASTEN_ENDE}")


def _ueberlappt(a: int, e: int, block_a: int, block_e: int) -> bool:
    """Beruehrt die Aenderung [a, e) den Block [block_a, block_e)? Ein Einfuegepunkt (a == e) darf am Rand liegen."""
    if a == e:
        return block_a < a < block_e
    return a < block_e and block_a < e


def konzept_ergaenzen(html: str, name: str, f: Fertig) -> str | None:
    """Konzeptseite mit Verweis auf die Videonotiz, oder None (Konzept dann nicht schreiben).

    - ``bezuege`` bekommt ``"[[Konzepte/<Name> \u2013 Video]]"`` vorne, falls der Eintrag fehlt; sonst bleibt der Block
      unveraendert.
    - Der Kasten ``<aside id="rowboat-video-rueckweg">`` steht direkt vor dem letzten ``</body>``; ein schon
      vorhandener (eigener) Kasten wird ersetzt.
    - None bei: kein oder ungueltiger Datenblock, Blocktext nicht genau einmal auf der Seite, ``bezuege`` nicht genau
      einmal auf oberster Ebene, mehr als ein Kasten, Kasten ohne Ende, kein ``</body>``, Block wuerde zu lang,
      ``[`` oder ``]`` im Namen (sonst eingeschleuster Link im Graphen), oder Nachpruefung scheitert.

    Ist alles schon da (gleiche Fassung), ist die Rueckgabe gleich ``html``.
    """
    if not isinstance(html, str) or not isinstance(name, str) or not name:
        return None
    if "[" in name or "]" in name or any(0xD800 <= ord(z) <= 0xDFFF for z in name):
        return None
    daten, fehler = konzept_lesen.lesen(html)
    if daten is None or fehler is not None:
        return None
    roh = konzept_lesen._block_finden(html)
    if not roh or html.count(roh) != 1:
        return None
    block_a = html.find(roh)
    block_e = block_a + len(roh)
    try:
        alt_obj = konzept_lesen._json_parse(roh)
    except ValueError:
        return None
    if not isinstance(alt_obj, dict):
        return None

    eintrag = _bezug(name)
    aenderungen: list[tuple[int, int, str]] = []          # (anfang, ende, neuer Text) in Koordinaten von html
    neu_roh = roh
    erwartet_bezuege = list(daten["bezuege"])
    if eintrag not in daten["bezuege"]:
        p = _bezuege_stelle(roh)
        if p is None:
            return None
        k = p + 1
        while k < len(roh) and roh[k] in _JSON_WS:
            k += 1
        leer = k < len(roh) and roh[k] == "]"
        einschub = _json_literal(eintrag) + ("" if leer else ",")
        neu_roh = roh[: p + 1] + einschub + roh[p + 1:]
        aenderungen.append((block_a + p + 1, block_a + p + 1, einschub))
        erwartet_bezuege = [eintrag] + erwartet_bezuege

    kasten = _kasten(name, f)
    anzahl = html.count(_KASTEN_ANFANG)
    if anzahl > 1:
        return None
    if anzahl == 1:
        a = html.find(_KASTEN_ANFANG)
        e = html.find(_KASTEN_ENDE, a)
        if e == -1:
            return None
        e += len(_KASTEN_ENDE)
    else:
        letztes = None
        for m in _BODY_ENDE.finditer(html):
            letztes = m
        if letztes is None:
            return None
        a = e = letztes.start()
    if _ueberlappt(a, e, block_a, block_e):
        return None
    aenderungen.append((a, e, kasten))

    neu = html
    for anfang, ende, text in sorted(aenderungen, key=lambda t: t[0], reverse=True):
        neu = neu[:anfang] + text + neu[ende:]

    # Nachpruefung mit dem Rowboat-Pruefer: gueltig, gleiches video, uebrige Schluessel gleich, Laenge im Rahmen.
    if konzept_lesen.utf16_laenge(neu_roh) > konzept_lesen.BLOCK_MAX:
        return None
    if konzept_lesen._block_finden(neu) != neu_roh:
        return None
    daten_neu, fehler_neu = konzept_lesen.lesen(neu)
    if daten_neu is None or fehler_neu is not None:
        return None
    if ("video" in daten_neu) != ("video" in daten) or daten_neu.get("video") != daten.get("video"):
        return None
    if daten_neu["bezuege"] != erwartet_bezuege:
        return None
    try:
        neu_obj = konzept_lesen._json_parse(neu_roh)
    except ValueError:
        return None
    if not isinstance(neu_obj, dict):
        return None
    ohne = {s: w for s, w in alt_obj.items() if s != "bezuege"}
    if {s: w for s, w in neu_obj.items() if s != "bezuege"} != ohne or neu_obj.get("bezuege") != erwartet_bezuege:
        return None
    return neu

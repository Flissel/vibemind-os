"""Rueckweg des fertigen Videos nach Rowboat: reine Funktionen fuer den Werkbank-Boten.

Wird ein Video aus einem Rowboat-Konzept (``knowledge/Konzepte/<Name>.html``) fertig, legt der Bote daneben die
Notiz ``knowledge/Konzepte/<Name> \u2013 Video.md`` an und ergaenzt im Konzept einen Verweis darauf. Dieses Modul baut
nur Texte, ohne Netz, Datenbank oder Dateien:

- ``konzept_name(pfad)``: Name aus einem gueltigen Konzeptpfad, sonst None (strenge Pfadgrenze, Entwurf
  ``docs/superpowers/specs/2026-12-15-video-rueckweg-design.md``; dazu ohne Wikilink-Zeichen, hoechstens 160).
  Der Name wird nicht bereinigt, sondern streng geprueft und dann ueberall unveraendert benutzt.
- ``notiz_pfad(name)``: Pfad der Notiz neben dem Konzept.
- ``notiz_text(fertig, name, anzeige_url)``: Inhalt der Notiz. Jeder uebrige Wert einzeilig, ohne ``[ ] ( )``, ohne
  Steuerzeichen, gekappt auf 160 Zeichen (kein eingeschleuster Link); der Link ``Ansehen`` ungekappt, hoechstens 500.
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

# Byte-gleiche Kopie des Rowboat-Pruefers. Benutzt werden auch private Helfer (_block_finden, _text, _json_parse);
# eine Umbenennung in der Quelle macht nach dem erneuten Kopieren die Tests von video_rueckweg rot.
from spaces.marketing.workers import konzept_lesen

KASTEN_ID = "rowboat-video-rueckweg"
KONZEPT_ORDNER = "knowledge/Konzepte"
PFAD_MAX = 500                  # UTF-16-Einheiten, wie String.length in Rowboat
NAME_MAX = 160                  # Zeichen des Namens allein
WERT_MAX = 160
URL_MAX = 500                   # Ansehen-Link wird nie gekappt, laengere Links entfallen
GEDANKENSTRICH = "\u2013"

_KASTEN_ANFANG = f'<aside id="{KASTEN_ID}">'
_KASTEN_ENDE = "</aside>"
_MARKE = re.compile(re.escape(KASTEN_ID), re.IGNORECASE | re.ASCII)
_BODY_ENDE = re.compile(r"</body>", re.IGNORECASE | re.ASCII)
_NAME_VERBOTEN = frozenset("/\\:[]|#^")     # Pfad- und Wikilink-Zeichen ([[...]], Alias |, Abschnitt #, Block ^)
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

    Genau drei Segmente, ``<Name>`` nicht leer, hoechstens 160 Zeichen, ohne ``/``, ``\\``, ``:``, ``..``, ohne die
    Wikilink-Zeichen ``[ ] | # ^``, ohne Steuerzeichen (< U+0020, U+007F), ohne Surrogate, nicht mit ``.`` beginnend
    (Rowboat lehnt solche Segmente ab), Gesamtlaenge <= 500. Ein so gepruefter Name wird ueberall unveraendert benutzt
    (Notiz, Konzept-Link, Kasten maskiert, ``bezuege``); Klammern ``( )`` bleiben erlaubt.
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
    if not name or len(name) > NAME_MAX or name.startswith(".") or ".." in name:
        return None
    if any(z in _NAME_VERBOTEN for z in name):
        return None
    return name


def _gueltiger_name(name: object) -> bool:
    return isinstance(name, str) and konzept_name(f"{KONZEPT_ORDNER}/{name}.html") == name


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
    link = _wert(f"{basis}/oberflaeche/werkbank/{quote(str(auftrag_id), safe='')}", max_laenge=URL_MAX + 1)
    return link if len(link) <= URL_MAX else None


def notiz_text(f: Fertig, name: str, anzeige_url: str) -> str:
    """Inhalt der Notiz ``knowledge/Konzepte/<Name> \u2013 Video.md``.

    ``name`` muss ein gueltiger Konzeptname sein (wie ``konzept_name``), sonst ValueError; er steht unveraendert in
    Kopf und Konzept-Link. Ohne http/https-URL oder bei einem Link ueber 500 Zeichen entfaellt ``Ansehen``.
    """
    if not _gueltiger_name(name):
        raise ValueError("ungueltiger Konzeptname")
    n = name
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
    anzeige = _html.escape(name, quote=True)
    fassung = _html.escape(_einzeilig(f.fassung), quote=True)
    pfad = _html.escape(notiz_pfad(name), quote=True)
    return (f"{_KASTEN_ANFANG}"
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


def _eigener_kasten(html: str, body_ende: int) -> tuple[int, int] | None | bool:
    """Spanne des vorhandenen eigenen Kastens, None ohne Kasten, False bei allem Zweifelhaften (fail-closed).

    Jede Fundstelle von ``rowboat-video-rueckweg`` (Gross/Klein egal) muss in genau einem Kasten genau unserer Form
    ``<aside id="rowboat-video-rueckweg">...</aside>`` liegen. Der Kasten muss im ``<body>`` vor dem letzten
    ``</body>`` stehen und darf nicht in einem HTML-Kommentar liegen.
    """
    marken = [m.start() for m in _MARKE.finditer(html)]
    if not marken:
        return None
    a = html.find(_KASTEN_ANFANG)
    if a == -1 or html.find(_KASTEN_ANFANG, a + 1) != -1:
        return False
    e = html.find(_KASTEN_ENDE, a)
    if e == -1:
        return False
    e += len(_KASTEN_ENDE)
    if any(not a <= p < e for p in marken) or e > body_ende:
        return False
    body = re.search(r"<body[\s>]", html, re.IGNORECASE | re.ASCII)
    if body is None or body.start() > a:
        return False
    kommentar = html.rfind("<!--", 0, a)
    if kommentar != -1 and html.find("-->", kommentar + 4, a) == -1:
        return False
    return a, e


def konzept_ergaenzen(html: str, name: str, f: Fertig) -> str | None:
    """Konzeptseite mit Verweis auf die Videonotiz, oder None (Konzept dann nicht schreiben).

    - ``bezuege`` bekommt ``"[[Konzepte/<Name> \u2013 Video]]"`` vorne, falls der Eintrag fehlt; sonst bleibt der Block
      unveraendert.
    - Der Kasten ``<aside id="rowboat-video-rueckweg">`` steht immer direkt vor dem letzten ``</body>``; ein schon
      vorhandener eigener Kasten wird dort entfernt, wo er steht.
    - None bei: ungueltigem Namen (wie ``konzept_name``), kein oder ungueltiger Datenblock, Blocktext nicht genau
      einmal auf der Seite, ``bezuege`` nicht genau einmal auf oberster Ebene, kein ``</body>``, Block wuerde zu lang,
      ``rowboat-video-rueckweg`` (Gross/Klein egal) irgendwo ausser in genau einem Kasten genau unserer Form (auch ein
      Kasten in einem Kommentar oder vor ``<body>``), oder Nachpruefung scheitert.

    Ist alles schon da (gleiche Fassung), ist die Rueckgabe gleich ``html``.
    """
    if not isinstance(html, str) or not _gueltiger_name(name):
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

    letztes = None
    for m in _BODY_ENDE.finditer(html):
        letztes = m
    if letztes is None:
        return None
    body_ende = letztes.start()
    if _ueberlappt(body_ende, body_ende, block_a, block_e):
        return None
    alt_kasten = _eigener_kasten(html, body_ende)
    if alt_kasten is False:
        return None
    if alt_kasten is not None:
        a, e = alt_kasten
        if _ueberlappt(a, e, block_a, block_e):
            return None
        aenderungen.append((a, e, ""))
    aenderungen.append((body_ende, body_ende, _kasten(name, f)))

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

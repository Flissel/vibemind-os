"""Rueckweg des fertigen Videos nach Rowboat: reine Funktionen fuer den Werkbank-Boten.

Wird ein Video aus einem Rowboat-Konzept (``knowledge/Konzepte/<Name>.html``) fertig, legt der Bote daneben die
Notiz ``knowledge/Konzepte/<Name> \u2013 Video.md`` an und ergaenzt im Konzept einen Verweis darauf. Dieses Modul baut
nur Texte, ohne Netz, Datenbank oder Dateien:

- ``konzept_name(pfad)``: Name aus einem gueltigen Konzeptpfad, sonst None (strenge Pfadgrenze, Entwurf
  ``docs/superpowers/specs/2026-12-15-video-rueckweg-design.md``; dazu ohne Wikilink-Zeichen, hoechstens 160).
  Der Name wird nicht bereinigt, sondern streng geprueft und dann ueberall unveraendert benutzt.
- ``notiz_pfad(name)``: Pfad der Notiz neben dem Konzept.
- ``notiz_text(fertig, name, anzeige_url)``: Inhalt der Notiz. Der Name ist geprueft (darf ``( )`` enthalten, nie
  ``[ ]``) und steht unveraendert im Konzept-Link, in der Ueberschrift mit ``&``/``<`` maskiert. Jeder uebrige Wert
  einzeilig, ohne ``[ ] ( )``, ohne Steuerzeichen, gekappt auf 160 Zeichen (kein eingeschleuster Link); die letzte
  Zeile ist der Link ``[Video ansehen](...)``, ungekappt, hoechstens 500. Die VibeMind-App oeffnet ihn im
  Marketing-Bereich und liest ihn fuer ihren Knopf im Konzept (voice, konzept-ansicht.js, videoAusNotiz): Form nicht
  einseitig aendern.
- ``konzept_ergaenzen(html, name, fertig)``: Konzeptseite mit Verweis (``bezuege`` im Datenblock und Kasten vor
  ``</body>``) oder None, wenn das Konzept unberuehrt bleiben muss.
- ``fertige_lesen(db, mandant)`` und ``rueckweg_durchgang(db, rpc, merker_pfad, anzeige_url, mandant)``: der
  Durchgang je Takt (nur SELECT auf der Datenbank, Rowboat nur ueber ``workspace:readFile``/``workspace:writeFile``,
  ein kleiner Merker in einer Datei).

Der Datenblock bleibt Zeichen fuer Zeichen gleich bis auf den Wert von ``bezuege``: er wird nicht neu serialisiert,
der neue Eintrag wird als JSON-Text direkt nach dem oeffnenden ``[`` eingefuegt. Danach wird die neue Seite mit
``konzept_lesen`` (byte-gleiche Kopie des Rowboat-Pruefers) gelesen und nur bei gueltigem Block, gleichem ``video``,
gleichen uebrigen Schluesseln und Blocklaenge <= ``BLOCK_MAX`` zurueckgegeben.
"""
from __future__ import annotations

import html as _html
import json
import logging
import math
import os
import re
import socket
import tempfile
import urllib.error
from dataclasses import dataclass
from urllib.parse import quote

# Byte-gleiche Kopie des Rowboat-Pruefers. Benutzt werden auch private Helfer (_block_finden, _text, _json_parse);
# eine Umbenennung in der Quelle macht nach dem erneuten Kopieren die Tests von video_rueckweg rot.
from spaces.marketing.workers import konzept_lesen

KASTEN_ID = "rowboat-video-rueckweg"
KONZEPT_ORDNER = "knowledge/Konzepte"
UNTERORDNER = ("Strich", "Song")    # auch hier darf ein Konzept liegen (Strich-Reel, Song-Reel); der Name traegt den
                                    # Ordner mit
PFAD_MAX = 500                  # UTF-16-Einheiten, wie String.length in Rowboat
NAME_MAX = 160                  # Zeichen des Namens allein
WERT_MAX = 160
URL_MAX = 500                   # Ansehen-Link wird nie gekappt, laengere Links entfallen
GEDANKENSTRICH = "\u2013"
ANSEHEN_TEXT = "Video ansehen"  # Linktext der Notiz, statt der nackten Adresse (Betreiber, 27.12.2026)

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
    angelegt_ts: float          # Epoch von a.angelegt, zum Ordnen (juengster Auftrag je Konzept)


# --- Pfade -----------------------------------------------------------------------------------------------

def _steuerzeichen(z: str) -> bool:
    c = ord(z)
    return c < 0x20 or c == 0x7F or 0xD800 <= c <= 0xDFFF


def konzept_name(pfad: object) -> str | None:
    """Name aus ``knowledge/Konzepte/<Name>.html``; None fuer jeden anderen Pfad.

    Aus ``knowledge/Konzepte/Strich/<Name>.html`` wird ``Strich/<Name>`` (nur Ordner aus ``UNTERORDNER``). Sonst genau
    drei Segmente, ``<Name>`` nicht leer, hoechstens 160 Zeichen, ohne ``/``, ``\\``, ``:``, ``..``, ohne die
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
    ordner = ""
    if len(teile) == 4 and teile[2] in UNTERORDNER:
        ordner = teile.pop(2) + "/"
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
    return ordner + name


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

    ``name`` muss ein gueltiger Konzeptname sein (wie ``konzept_name``), sonst ValueError; er steht unveraendert im
    Konzept-Link und in der Ueberschrift mit ``&`` -> ``&amp;`` und ``<`` -> ``&lt;``. Ohne http/https-URL oder bei
    einem Link ueber 500 Zeichen entfaellt ``Video ansehen``.
    """
    if not _gueltiger_name(name):
        raise ValueError("ungueltiger Konzeptname")
    n = name
    kopf = n.replace("&", "&amp;").replace("<", "&lt;")     # nur die Ueberschrift; der Link bleibt exakt
    zeilen = [
        f"# Video: {kopf}",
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
        zeilen.append(f"[{ANSEHEN_TEXT}]({link})")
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


# --- Durchgang je Takt -----------------------------------------------------------------------------------

LOG = logging.getLogger("werkbank-bote.rueckweg")

MAX_JE_DURCHGANG = 5            # Konzepte mit einem Schreibversuch (Notiz oder Verweis) je Durchgang
MAX_KONZEPT_VERSUCHE = 10       # danach gibt der Rueckweg den Verweis fuer diese Fassung auf (Platz frei)

# Eine einzige SELECT-Abfrage ohne Semikolon (``_db.query_via_docker`` legt sie in jsonb_agg). Nur lesen.
# Geordnet wird nach a.angelegt: w.geaendert springt auch bei Nacharbeit, Aufrufzaehler und Hinweisen. Ein Schema-Feld
# "fertig um" gibt es nicht; fertig_um ist darum der Zeitpunkt, an dem der Bote die Zeile sieht (now()). Die Notiz
# entsteht nur bei neuer Fassung, also liegt das hoechstens einen Takt neben dem echten Fertigwerden.
# Abgebrochene Auftraege (Betreiber, 15.12.) fallen heraus, im SQL und noch einmal in Python. Ist der juengste Auftrag
# eines Konzepts abgebrochen, wird er einfach nicht gewaehlt; hatte er schon geschrieben, sperrt sein angelegt_ts im
# Merker aeltere Auftraege weiter. Notizen eines spaeter abgebrochenen Auftrags bleiben stehen (kein Loeschen).
# Der Pfad der Konzeptseite steht bei der langen Form unter konzept, bei Kurzvideo und Strich-Reel unter kurzvideo.
_FERTIGE_SQL = """
SELECT a.id::text AS id,
       a.mandant::text AS mandant,
       a.stand AS stand,
       coalesce(a.eingabe->'konzept'->>'pfad', a.eingabe->'kurzvideo'->>'pfad') AS konzept_pfad,
       a.ergebnis->'datei' AS datei,
       a.ergebnis->'fassung' AS fassung,
       a.ergebnis->'dauer_s' AS dauer_s,
       extract(epoch from a.angelegt)::float8 AS angelegt_ts,
       to_char(now() AT TIME ZONE 'Europe/Berlin', 'DD.MM.YYYY HH24:MI') AS fertig_um
  FROM auftrag.auftraege a
  JOIN marketing.video_werke w ON w.auftrag = a.id
 WHERE a.art = 'video'
   AND a.mandant::text = %(mandant)s
   AND a.stand <> 'abgebrochen'
   AND left(coalesce(a.eingabe->'konzept'->>'pfad', a.eingabe->'kurzvideo'->>'pfad'), 19) = 'knowledge/Konzepte/'
   AND a.ergebnis ? 'datei'
   AND a.geaendert > now() - interval '14 days'
"""


def _zahl(v: object) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    x = float(v)
    return x if math.isfinite(x) else None


def _fertig_aus_zeile(z: object, mandant: str) -> Fertig | None:
    """Eine DB-Zeile als Fertig, oder None (anderer Mandant, abgebrochen, ungueltiger Pfad, kaputte Werte)."""
    if not isinstance(z, dict) or z.get("mandant") != mandant or z.get("stand") == "abgebrochen":
        return None
    auftrag, pfad, datei, fertig_um = z.get("id"), z.get("konzept_pfad"), z.get("datei"), z.get("fertig_um")
    if not isinstance(auftrag, str) or not auftrag or konzept_name(pfad) is None:
        return None
    if not isinstance(datei, str) or not datei or not isinstance(fertig_um, str):
        return None
    fassung, dauer_s, angelegt_ts = _zahl(z.get("fassung")), _zahl(z.get("dauer_s")), _zahl(z.get("angelegt_ts"))
    if fassung is None or not fassung.is_integer() or fassung < 1:
        return None
    if dauer_s is None or dauer_s < 0 or angelegt_ts is None:
        return None
    return Fertig(auftrag_id=auftrag, konzept_pfad=pfad, datei=datei, fassung=int(fassung), dauer_s=dauer_s,
                  fertig_um=fertig_um, angelegt_ts=angelegt_ts)


def fertige_lesen(db, mandant: str) -> list[Fertig]:
    """Fertige Video-Auftraege des Mandanten aus Rowboat-Konzepten (letzte 14 Tage). Wirft bei DB-Fehlern.

    Der Mandant steht als Parameter im SQL und wird hier je Zeile noch einmal geprueft, ebenso der Stand.
    """
    zeilen = db.query_via_docker(_FERTIGE_SQL, {"mandant": mandant}, streng=True)
    return [f for f in (_fertig_aus_zeile(z, mandant) for z in zeilen or []) if f is not None]


def _merker_laden(pfad: str) -> dict[str, dict]:
    """Merker ``{notizpfad: {"auftrag", "fassung", "konzept", "versuche", "angelegt_ts", "notiz", "fehlt"}}``;
    fehlt/kaputt -> leer.

    Kaputte Eintraege fallen weg; ``versuche`` fehlend oder kaputt -> 0; ``angelegt_ts`` fehlend oder keine endliche
    Zahl -> der Schluessel fehlt (dann gilt der Eintrag als ohne Zeitstempel, Schreiben erlaubt). ``notiz`` und
    ``fehlt`` bleiben nur als bool; ohne ``notiz`` gilt die Notiz als geschrieben (Eintraege von vor dem 15.12.).
    """
    try:
        with open(pfad, encoding="utf-8") as f:
            roh = json.load(f)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(roh, dict):
        return {}
    merker: dict[str, dict] = {}
    for schluessel, e in roh.items():
        if (isinstance(e, dict) and isinstance(e.get("auftrag"), str) and type(e.get("fassung")) is int
                and isinstance(e.get("konzept"), bool)):
            versuche = e.get("versuche")
            if type(versuche) is not int or versuche < 0:
                versuche = 0
            merker[schluessel] = {"auftrag": e["auftrag"], "fassung": e["fassung"], "konzept": e["konzept"],
                                  "versuche": versuche}
            angelegt_ts = _zahl(e.get("angelegt_ts"))
            if angelegt_ts is not None:
                merker[schluessel]["angelegt_ts"] = angelegt_ts
            for merkmal in ("notiz", "fehlt"):
                if isinstance(e.get(merkmal), bool):
                    merker[schluessel][merkmal] = e[merkmal]
    return merker


def _merker_speichern(pfad: str, merker: dict[str, dict]) -> None:
    """Atomar: Temp-Datei im selben Ordner, dann os.replace. Legt den Ordner bei Bedarf an."""
    ordner = os.path.dirname(os.path.abspath(pfad))
    os.makedirs(ordner, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".rueckweg-", suffix=".tmp", dir=ordner)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(merker, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, pfad)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


_MERKER_GEMELDET = False       # "Merker nicht schreibbar" hoechstens einmal je Prozess ins Log


def _merker_probe(pfad: str) -> None:
    """Wirft, wenn im Ordner des Merkers keine Datei angelegt werden kann (Ordner anlegen, Probe anlegen, loeschen).

    Ohne schreibbaren Merker saehe jeder Takt alles als neu an und schriebe dieselben Notizen immer wieder."""
    ordner = os.path.dirname(os.path.abspath(pfad))
    os.makedirs(ordner, exist_ok=True)
    fd, probe = tempfile.mkstemp(prefix=".rueckweg-probe-", suffix=".tmp", dir=ordner)
    os.close(fd)
    os.unlink(probe)


def _netzfehler(e: BaseException) -> bool:
    """Rowboat nicht erreichbar oder haengt (kein HTTP-Status): der Rest des Durchgangs wartet auf den naechsten
    Takt."""
    if isinstance(e, urllib.error.HTTPError):
        return False
    return isinstance(e, (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError))


def _aelter_als_merker(f: Fertig, eintrag: dict | None) -> bool:
    """Ist ``f`` (angelegt_ts, fassung) kleiner als der Merker-Eintrag? Ohne Zeitstempel im Eintrag: nein."""
    if eintrag is None or "angelegt_ts" not in eintrag:
        return False
    return (f.angelegt_ts, f.fassung) < (eintrag["angelegt_ts"], eintrag["fassung"])


def _juengste_je_konzept(fertige: list[Fertig]) -> list[tuple[str, Fertig]]:
    """Je Konzept nur der zuletzt angelegte Auftrag (darin die hoechste Fassung); Ergebnis juengste zuerst."""
    geordnet = sorted(fertige, key=lambda f: (f.angelegt_ts, f.fassung, f.auftrag_id), reverse=True)
    gesehen: dict[str, Fertig] = {}
    for f in geordnet:
        name = konzept_name(f.konzept_pfad)
        if name is not None and name not in gesehen:
            gesehen[name] = f
    return list(gesehen.items())


def _schreiben(rpc, pfad: str, text: str, etag: str | None = None) -> None:
    opts: dict[str, object] = {"encoding": "utf8", "atomic": True}
    if etag is not None:
        opts["expectedEtag"] = etag
    antwort = rpc("workspace:writeFile", {"path": pfad, "data": text, "opts": opts})
    if not isinstance(antwort, dict):
        raise ValueError("writeFile ohne Antwort")


def _konzept_lesen(rpc, pfad: str) -> tuple[str, str]:
    antwort = rpc("workspace:readFile", {"path": pfad})
    if not isinstance(antwort, dict):
        raise ValueError("readFile ohne Antwort")
    data, etag = antwort.get("data"), antwort.get("etag")
    if antwort.get("encoding", "utf8") != "utf8" or not isinstance(data, str) or not isinstance(etag, str) or not etag:
        raise ValueError("readFile unbrauchbar")
    return data, etag


def _datei_fehlt(e: BaseException) -> bool:
    """Meldet Rowboat beim Lesen, dass die Datei fehlt? (HTTP 500 mit ENOENT, erkannt in ``werkbank_bote._rpc``)"""
    return getattr(e, "datei_fehlt", False) is True


def rueckweg_durchgang(db, rpc, merker_pfad: str, anzeige_url: str, mandant: str) -> dict:
    """Ein Durchgang: erst das Konzept lesen, dann die Notiz daneben, dann der Verweis im Konzept.

    - Ohne ``mandant`` weder Datenbank noch Rowboat. DB-Fehler: ``fehler`` +1, kein RPC.
    - Je Konzept zaehlt nur der juengste fertige Auftrag. Die Notiz ist noetig, wenn Auftrag oder Fassung vom Merker
      abweichen oder der Eintrag ``notiz: False`` traegt (ohne den Schluessel gilt sie als geschrieben).
    - Zuerst wird das Konzept gelesen. Fehlt die Datei (Betreiber, 15.12.: HTTP 500 mit ENOENT), entsteht keine
      Notiz und nichts wird geschrieben; der Merker haelt ``fehlt`` fuer Auftrag und Fassung fest, ``ausgelassen``
      +1, eine INFO-Zeile ``Rueckweg <id>: Konzept fehlt, ausgelassen``. Spaetere Takte lesen es fuer diesen
      Auftrag und diese Fassung nicht mehr; ein neuer Auftrag oder eine neue Fassung prueft wieder.
    - Jeder andere Lesefehler: ``fehler`` +1, keine Notiz in diesem Takt, ein Versuch mehr im Merker.
    - Erst nach erfolgreichem Lesen die Notiz, dann der Verweis im Konzept (``expectedEtag`` aus dem Lesen).
      Scheitert dessen Schreiben, zaehlt ``konflikte`` und nur der Verweis wird im naechsten Durchgang wiederholt.
      Nach ``MAX_KONZEPT_VERSUCHE`` gescheiterten Versuchen (Lesen oder Schreiben) in Folge gilt der Verweis fuer
      diese Fassung als aufgegeben, damit ein dauerhaft kaputtes Konzept keinen der Plaetze belegt; stand bis dahin
      keine Notiz, bleibt es dabei.
    - Hoechstens ``MAX_JE_DURCHGANG`` Konzepte mit einem Versuch, juengste zuerst; ein fehlendes Konzept belegt den
      Platz nur in dem Takt, in dem es gelesen wird. Der Rest wartet.
    - Ein Auftrag, dessen (angelegt_ts, fassung) kleiner ist als der im Merker, wird still uebersprungen: faellt der
      juengere Auftrag aus dem 14-Tage-Fenster, ueberschreibt der aeltere nie dessen Notiz.
    - Vor dem ersten RPC wird geprueft, ob der Merker gespeichert werden kann. Wenn nicht: kein RPC, ``fehler`` +1,
      einmal je Prozess geloggt (nur der Typname).
    - Netzfehler ohne HTTP-Status (URLError, Zeitlimit, Verbindung): ``fehler`` +1 und Ende des Durchgangs; der Rest
      wartet auf den naechsten Takt, ein Versuch wird dafuer nicht gezaehlt.
    - Zaehler: ``notizen``, ``konzepte``, ``konflikte``, ``fehler``, ``ausgelassen``.
    - Ins Log nur Zaehler, 8 Zeichen der Auftrags-ID und Typnamen von Fehlern; nie der Fehlertext von Rowboat (er
      enthaelt einen absoluten Pfad).
    """
    global _MERKER_GEMELDET
    zaehler = {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 0, "ausgelassen": 0}
    if not isinstance(mandant, str) or not mandant.strip():
        return zaehler
    try:
        fertige = fertige_lesen(db, mandant)
    except Exception as e:  # noqa: BLE001 - nur der Typ ins Log
        LOG.error("Rueckweg: Datenbank %s", type(e).__name__)
        zaehler["fehler"] += 1
        return zaehler

    merker = _merker_laden(merker_pfad)
    geaendert = False
    versuche = 0
    geprueft = False
    for name, f in _juengste_je_konzept(fertige):
        kurz = f.auftrag_id[:8]
        pfad = notiz_pfad(name)
        eintrag = merker.get(pfad)
        if _aelter_als_merker(f, eintrag):
            continue
        gleich = eintrag is not None and eintrag["auftrag"] == f.auftrag_id and eintrag["fassung"] == f.fassung
        notiz_noetig = not gleich or eintrag.get("notiz") is False
        if gleich and "angelegt_ts" not in eintrag:
            eintrag["angelegt_ts"] = f.angelegt_ts                    # alter Eintrag: Zeitstempel nachtragen
            geaendert = True
        if gleich and eintrag["konzept"]:
            continue                                                   # fertig, aufgegeben oder Konzept fehlt
        if versuche >= MAX_JE_DURCHGANG:
            break
        if not geprueft:
            try:
                _merker_probe(merker_pfad)
            except Exception as e:  # noqa: BLE001 - nur der Typ ins Log, nie der Pfad
                zaehler["fehler"] += 1
                if not _MERKER_GEMELDET:
                    _MERKER_GEMELDET = True
                    LOG.error("Rueckweg: Merker nicht schreibbar (%s) - Rueckweg setzt aus.", type(e).__name__)
                return zaehler
            geprueft = True
        versuche += 1

        def gescheitert(e: BaseException) -> None:
            eintrag["versuche"] += 1
            if eintrag["versuche"] >= MAX_KONZEPT_VERSUCHE:
                eintrag["konzept"] = True
                LOG.warning("Rueckweg %s: Konzept nach %d Versuchen aufgegeben (%s)", kurz, eintrag["versuche"],
                            type(e).__name__)

        # 1. Konzept lesen, bevor irgendetwas geschrieben wird.
        try:
            alt, etag = _konzept_lesen(rpc, f.konzept_pfad)
            neu = konzept_ergaenzen(alt, name, f)
        except Exception as e:  # noqa: BLE001 - nur der Typ ins Log, nie der Text (absoluter Pfad)
            if _datei_fehlt(e):
                merker[pfad] = {"auftrag": f.auftrag_id, "fassung": f.fassung, "angelegt_ts": f.angelegt_ts,
                                "konzept": True, "notiz": not notiz_noetig, "fehlt": True, "versuche": 0}
                geaendert = True
                zaehler["ausgelassen"] += 1
                LOG.info("Rueckweg %s: Konzept fehlt, ausgelassen", kurz)
                continue
            LOG.warning("Rueckweg %s: Konzept lesen %s", kurz, type(e).__name__)
            zaehler["fehler"] += 1
            if _netzfehler(e):
                break
            if notiz_noetig:                                           # noch keine Notiz: auch keine schreiben
                eintrag = {"auftrag": f.auftrag_id, "fassung": f.fassung, "angelegt_ts": f.angelegt_ts,
                           "konzept": False, "notiz": False,
                           "versuche": eintrag["versuche"] if gleich else 0}
                merker[pfad] = eintrag
            gescheitert(e)
            geaendert = True
            continue

        # 2. Notiz. Der Etag aus dem Lesen bleibt gueltig: er ist computeEtag(size, mtimeMs) der Konzeptdatei selbst,
        #    und writeFile prueft expectedEtag gegen deren eigenen stat. Die Notiz ist eine andere Datei.
        if notiz_noetig:
            try:
                _schreiben(rpc, pfad, notiz_text(f, name, anzeige_url))
            except Exception as e:  # noqa: BLE001
                LOG.warning("Rueckweg %s: Notiz %s", kurz, type(e).__name__)
                zaehler["fehler"] += 1
                if _netzfehler(e):
                    break
                continue
            zaehler["notizen"] += 1
            eintrag = {"auftrag": f.auftrag_id, "fassung": f.fassung, "konzept": False, "versuche": 0,
                       "angelegt_ts": f.angelegt_ts, "notiz": True}
            merker[pfad] = eintrag

        # 3. Verweis im Konzept, mit dem Etag aus Schritt 1.
        geaendert = True
        if neu is None:
            LOG.info("Rueckweg %s: Konzept unveraendert gelassen", kurz)
        elif neu != alt:
            try:
                _schreiben(rpc, f.konzept_pfad, neu, etag)
            except Exception as e:  # noqa: BLE001 - Etag-Konflikt (HTTP 500) und andere Ablehnungen sehen gleich aus
                LOG.warning("Rueckweg %s: Konzept schreiben %s", kurz, type(e).__name__)
                if _netzfehler(e):
                    zaehler["fehler"] += 1
                    break
                zaehler["konflikte"] += 1
                gescheitert(e)
                continue
            zaehler["konzepte"] += 1
        eintrag["konzept"] = True

    if geaendert:
        try:
            _merker_speichern(merker_pfad, merker)
        except Exception as e:  # noqa: BLE001
            LOG.error("Rueckweg: Merker speichern %s", type(e).__name__)
            zaehler["fehler"] += 1
    if any(zaehler.values()):
        LOG.info("Rueckweg: %s", zaehler)
    return zaehler

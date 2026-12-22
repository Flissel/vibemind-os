"""Datenblock eines Kurzvideo-Konzepts (Reel) lesen und pruefen.

Stand: 2026-12-22, Stufe 1 (Konzept in Rowboat, ohne Uebergabe an die Werkbank).

Eine Konzeptseite traegt im Datenblock ``rowboat-konzept`` neben ``"art": "konzept"`` und ``bezuege`` das Objekt
``kurzvideo``. Dieses Modul holt es aus der Seite und prueft es gegen feste Grenzen. Massstab sind die Pruefvektoren
``spaces/rowboat/tests/kurzvideo_vektoren.json``: fuer jeden Fall gleiche Gueltigkeit und gleicher erster Satz.

VENDORING-REGEL: Diese Datei liegt spaeter BYTE-GLEICH an drei Orten (Rowboat-Dienst, Sales, Marketing) und prueft
dort gegen dieselben Vektoren. Deshalb: genau eine Datei, nur Standardbibliothek, keine Importe aus diesem Repo,
keine Ein-/Ausgabe, nur reine Funktionen, und die Quelle ist reines ASCII (Umlaute als ``\\uXXXX``-Escapes).
Aenderungen nur hier (vibemind-os ``spaces/rowboat/deploy/headless/auftraege/``) und danach erneut kopieren.
Das Lesen des Blocks und das JSON kommen aus ``konzept_lesen`` (``kl``); es wird als Argument gereicht, weil die
drei Orte es verschieden importieren.

Oeffentlich:

- ``lesen(html, kl) -> (kurzvideo | None, satz | None)``: ``(kurzvideo, None)``, ``(None, satz)`` bei unbrauchbarem
  Block, ``(None, None)``, wenn die Seite keinen Datenblock hat. Das Objekt ist ungeprueft.
- ``pruefen(objekt) -> list[str]``: alle Fehlersaetze in fester Reihenfolge, leer heisst gueltig; wirft nie. Je Feld
  der obersten Ebene hoechstens ein Satz (mit dem Feldnamen in doppelten Anfuehrungszeichen), je Abschnitt hoechstens
  einer (beginnt mit ``Abschnitt <n>: ``). Mindestlaengen zaehlen die Zeichen ohne Leerraum an den Raendern
  (``str.strip``), Hoechstlaengen den rohen Text samt Leerraum (auch die Summe aus Hook, Kernaussage und Abschluss).
  Ganzzahlige Gleitwerte (``60.0``) gelten als ganze Zahl: so kommt JSON in Python an, wenn es nicht ueber ``kl`` geht.
- Die Grenzen als Konstanten (``VERSION`` bis ``CLIP_ENDUNG``).
"""
from __future__ import annotations

import math
import re

VERSION = 1
BILDER = ("avatar", "bild", "clip", "folie")
FOLIEN = ("titel", "zahl", "zitat", "stichpunkte")
SEKUNDEN_MIN, SEKUNDEN_MAX = 20, 90
ABSCHNITTE_MIN, ABSCHNITTE_MAX = 6, 24
ABSCHNITT_S_MIN, ABSCHNITT_S_MAX = 2.5, 12
THEMA_MIN, THEMA_MAX = 3, 300
ZIELGRUPPE_MAX = 300
BAUANLEITUNG_MAX = 200
KOPF_MAX = 2000
SAGT_MIN, SAGT_MAX = 10, 200
SCHLAGWORT_MAX = 28
UNTERZEILE_MAX = 60
DATEI_MAX = 120
MOTIV_MIN, MOTIV_MAX = 10, 300
ZEIGT_MIN, ZEIGT_MAX = 10, 200
CLIPS_MAX = 3
BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")
CLIP_ENDUNG = ".mp4"

_FELDER = ("version", "thema", "zielgruppe", "bauanleitung", "sekunden", "hook", "kernaussage", "abschluss",
           "auftrag", "abschnitte")
_ERLAUBT = {
    "avatar": ("sagt", "bild", "schlagwort", "unterzeile"),
    "bild": ("sagt", "bild", "schlagwort", "unterzeile", "datei", "motiv"),
    "clip": ("sagt", "bild", "schlagwort", "unterzeile", "datei", "motiv", "bewegung"),
    "folie": ("sagt", "bild", "folie", "zeigt"),
}
_ORDNER = re.compile(r"[a-z0-9_]{1,30}")
_AUFTRAG = re.compile(r"[0-9a-f]{8}")
_TEIL_VERBOTEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')    # Pfadteil von datei, Name der Bauanleitung
_ZEILE_VERBOTEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_NUL_ODER_SURROGAT = re.compile(r"[\x00\ud800-\udfff]")
_BAUANLEITUNGEN = "Bauanleitungen/"


# --- lesen ------------------------------------------------------------------------------------------------

def lesen(html: str, kl) -> tuple[dict | None, str | None]:
    """Objekt ``kurzvideo`` aus dem Datenblock der Seite; ``kl`` ist das Modul ``konzept_lesen``."""
    roh = kl._block_finden(html)
    if roh is None:
        return None, None
    if len(roh) > kl.BLOCK_MAX or kl.utf16_laenge(roh) > kl.BLOCK_MAX:
        return None, f"Der Datenblock ist l\u00e4nger als {kl.BLOCK_MAX} Zeichen und wird ignoriert."
    try:
        geparst = kl._json_parse(roh)
    except ValueError:
        return None, "Der Datenblock enth\u00e4lt kein g\u00fcltiges JSON und wird ignoriert."
    if not isinstance(geparst, dict):
        return None, "Der Datenblock muss ein JSON-Objekt sein und wird ignoriert."
    if geparst.get("art") != "konzept":
        return None, 'Im Datenblock fehlt "art" mit dem Wert "konzept".'
    bezuege = geparst.get("bezuege")
    if not isinstance(bezuege, list) or not all(isinstance(b, str) for b in bezuege):
        return None, 'Im Datenblock muss "bezuege" eine Liste von Zeichenketten sein.'
    kurzvideo = geparst.get("kurzvideo")
    if not isinstance(kurzvideo, dict):
        return None, 'Im Datenblock fehlt das Objekt "kurzvideo".'
    return kurzvideo, None


# --- kleine Pruefungen ------------------------------------------------------------------------------------

def _text(w, kleinst: float, groesst: float) -> bool:
    """Mindestens ``kleinst`` Zeichen ohne Leerraum an den Raendern, hoechstens ``groesst`` Zeichen roh."""
    return isinstance(w, str) and kleinst <= len(w.strip()) and len(w) <= groesst


def _teil_ok(t: str) -> bool:
    """Ein Pfadteil: nicht leer, ohne verbotene Zeichen, nicht mit "." am Anfang, nicht mit "." oder " " am Ende."""
    return (t != "" and _TEIL_VERBOTEN.search(t) is None and not t.startswith(".")
            and not t.endswith((".", " ")))


def _ganz(w) -> bool:
    """Ganze Zahl oder ganzzahliger Gleitwert, kein Wahrheitswert."""
    if isinstance(w, bool):
        return False
    return isinstance(w, int) or (isinstance(w, float) and w.is_integer())


def _sekunden_ok(w) -> bool:
    return _ganz(w) and SEKUNDEN_MIN <= w <= SEKUNDEN_MAX


def _bauanleitung_ok(w) -> bool:
    if w is None:
        return True
    if not _text(w, 1, BAUANLEITUNG_MAX) or not w.startswith(_BAUANLEITUNGEN):
        return False
    name = w[len(_BAUANLEITUNGEN):]
    return (name.strip() != "" and _TEIL_VERBOTEN.search(name) is None and not name.startswith(".")
            and ".." not in name and not name.rstrip().lower().endswith(".md"))


def _auftrag_ok(w) -> bool:
    return w is None or (isinstance(w, str) and _AUFTRAG.fullmatch(w) is not None)


def _hat_nul(objekt) -> bool:
    """Irgendein Text (Wert oder Schluessel) enthaelt U+0000 oder ein einzelnes Surrogat (U+D800 bis U+DFFF);
    ohne Rekursion, Zyklen zaehlen einmal."""
    stapel = [objekt]
    gesehen: set[int] = set()
    while stapel:
        x = stapel.pop()
        if isinstance(x, str):
            if _NUL_ODER_SURROGAT.search(x):
                return True
        elif isinstance(x, (dict, list)) and id(x) not in gesehen:
            gesehen.add(id(x))
            if isinstance(x, dict):
                stapel.extend(x.keys())
                stapel.extend(x.values())
            else:
                stapel.extend(x)
    return False


def _oder(werte: tuple[str, ...]) -> str:
    return ", ".join(werte[:-1]) + " oder " + werte[-1]


def _zahl(z: float) -> str:
    return str(z).replace(".", ",")


# --- Abschnitte -------------------------------------------------------------------------------------------

def _laenge(a: dict, k: str, kleinst: int, groesst: int) -> str | None:
    """Satz, wenn das freiwillige Feld ``k`` da ist, aber kein Text mit ``kleinst`` bis ``groesst`` Zeichen."""
    if k in a and not _text(a[k], kleinst, groesst):
        return f'"{k}" muss {kleinst} bis {groesst} Zeichen lang sein.'
    return None


def _datei(w, endungen: tuple[str, ...]) -> str | None:
    if not _text(w, 1, DATEI_MAX):
        return f'"datei" muss ein Pfad mit h\u00f6chstens {DATEI_MAX} Zeichen sein.'
    teile = w.split("/")
    if len(teile) < 2 or _ORDNER.fullmatch(teile[0]) is None or not all(_teil_ok(t) for t in teile[1:]):
        return ('"datei" muss die Form <ordner>/<pfad> haben (ordner aus a-z, 0-9 und _; jeder Teil danach nicht '
                'leer, ohne \\ : * ? " < > | und Steuerzeichen, nicht mit "." am Anfang, nicht mit "." oder '
                'Leerzeichen am Ende).')
    if not w.lower().endswith(endungen):
        return f'"datei" muss auf {_oder(endungen)} enden.'
    return None


def _genau_eine_quelle(a: dict, endungen: tuple[str, ...]) -> str | None:
    """Genau eines von ``datei`` (Bild) und ``motiv``; ``endungen`` nennt der Satz zu einer falschen Endung."""
    if ("datei" in a) == ("motiv" in a):
        return f'"bild": "{a["bild"]}" braucht genau eines von "datei" und "motiv".'
    if "datei" in a:
        return _datei(a["datei"], endungen)
    return _laenge(a, "motiv", MOTIV_MIN, MOTIV_MAX)


def _avatar(a: dict) -> str | None:
    return _laenge(a, "schlagwort", 1, SCHLAGWORT_MAX) or _laenge(a, "unterzeile", 1, UNTERZEILE_MAX)


def _bild(a: dict) -> str | None:
    if "schlagwort" not in a:
        return '"schlagwort" fehlt; bei "bild": "bild" ist es Pflicht.'
    return _avatar(a) or _genau_eine_quelle(a, BILD_ENDUNGEN)


def _clip(a: dict) -> str | None:
    satz = _avatar(a)
    if satz:
        return satz
    datei = a.get("datei")
    if isinstance(datei, str) and datei.lower().endswith(CLIP_ENDUNG):
        if "motiv" in a or "bewegung" in a:
            return f'Ein Clip mit eigener "{CLIP_ENDUNG}"-Datei hat weder "motiv" noch "bewegung".'
        return _datei(datei, (CLIP_ENDUNG,))
    satz = _genau_eine_quelle(a, BILD_ENDUNGEN + (CLIP_ENDUNG,))   # .mp4 ist oben schon abgezweigt
    if satz:
        return satz
    if "bewegung" not in a:
        return '"bewegung" fehlt; ein Clip aus einem Startbild braucht sie.'
    return _laenge(a, "bewegung", MOTIV_MIN, MOTIV_MAX)


def _folie(a: dict) -> str | None:
    if a.get("folie") not in FOLIEN:
        return f'"folie" muss einer von {_oder(FOLIEN)} sein.'
    if not _text(a.get("zeigt"), ZEIGT_MIN, ZEIGT_MAX):
        return f'"zeigt" muss {ZEIGT_MIN} bis {ZEIGT_MAX} Zeichen lang sein.'
    return None


_NACH_BILD = {"avatar": _avatar, "bild": _bild, "clip": _clip, "folie": _folie}


def _abschnitt(a) -> str | None:
    """Erster Verstoss eines Abschnitts (ohne Praefix) oder None."""
    if not isinstance(a, dict):
        return "Ein Abschnitt muss ein Objekt sein."
    if not _text(a.get("sagt"), SAGT_MIN, SAGT_MAX):
        return f'"sagt" muss {SAGT_MIN} bis {SAGT_MAX} Zeichen lang sein.'
    art = a.get("bild")
    if not isinstance(art, str) or art not in BILDER:
        return f'"bild" muss einer von {_oder(BILDER)} sein.'
    for k in a:
        if k not in _ERLAUBT[art]:
            return f'"{k}" ist bei "bild": "{art}" nicht erlaubt.'
    for k, w in a.items():
        if isinstance(w, str) and _ZEILE_VERBOTEN.search(w):
            return f'"{k}" muss einzeilig sein (kein Zeilenumbruch, kein Steuerzeichen).'
    return _NACH_BILD[art](a)


def _abschnitte(v: dict) -> list[str]:
    if "abschnitte" not in v:
        return ['Im Kurzvideo-Konzept fehlt "abschnitte".']
    liste = v["abschnitte"]
    if not isinstance(liste, list):
        return [f'"abschnitte" muss eine Liste mit {ABSCHNITTE_MIN} bis {ABSCHNITTE_MAX} Eintr\u00e4gen sein.']
    f: list[str] = []
    n = len(liste)
    if not ABSCHNITTE_MIN <= n <= ABSCHNITTE_MAX:
        f.append(f'"abschnitte" muss {ABSCHNITTE_MIN} bis {ABSCHNITTE_MAX} Eintr\u00e4ge haben, nicht {n}.')
    elif _sekunden_ok(v.get("sekunden")):
        s = int(v["sekunden"])
        kleinst = max(ABSCHNITTE_MIN, math.ceil(s / ABSCHNITT_S_MAX))
        groesst = min(ABSCHNITTE_MAX, math.floor(s / ABSCHNITT_S_MIN))
        if not kleinst <= n <= groesst:
            f.append(f'F\u00fcr {s} Sekunden braucht "abschnitte" {kleinst} bis {groesst} Eintr\u00e4ge, nicht {n} '
                     f'(ein Abschnitt dauert {_zahl(ABSCHNITT_S_MIN)} bis {_zahl(ABSCHNITT_S_MAX)} Sekunden).')
    anzahl_satz = bool(f)
    for i, a in enumerate(liste, start=1):
        satz = _abschnitt(a)
        if satz:
            f.append(f"Abschnitt {i}: {satz}")
    clips = sum(1 for a in liste if isinstance(a, dict) and a.get("bild") == "clip" and "bewegung" in a)
    if clips > CLIPS_MAX and not anzahl_satz:
        f.append(f'"abschnitte" hat {clips} Clips mit "bewegung"; erlaubt sind h\u00f6chstens {CLIPS_MAX}.')
    return f


# --- pruefen ----------------------------------------------------------------------------------------------

_KOPF_FELDER = ("hook", "kernaussage", "abschluss")
_REGELN = (
    ("version", lambda w: _ganz(w) and w == VERSION, f'"version" muss die Zahl {VERSION} sein.'),
    ("thema", lambda w: _text(w, THEMA_MIN, THEMA_MAX),
     f'"thema" muss {THEMA_MIN} bis {THEMA_MAX} Zeichen lang sein.'),
    ("zielgruppe", lambda w: _text(w, 0, ZIELGRUPPE_MAX),
     f'"zielgruppe" muss ein Text mit h\u00f6chstens {ZIELGRUPPE_MAX} Zeichen sein.'),
    ("bauanleitung", _bauanleitung_ok,
     f'"bauanleitung" muss null oder ein Notizname {_BAUANLEITUNGEN}<Name> mit h\u00f6chstens {BAUANLEITUNG_MAX} '
     'Zeichen sein (<Name> ohne / \\ : * ? " < > | und Steuerzeichen, nicht mit "." beginnend, ohne ".." und '
     'ohne ".md" am Ende).'),
    ("sekunden", _sekunden_ok, f'"sekunden" muss eine ganze Zahl von {SEKUNDEN_MIN} bis {SEKUNDEN_MAX} sein.'),
) + tuple(
    (k, lambda w: _text(w, 1, math.inf), f'"{k}" muss ein Text mit mindestens 1 Zeichen sein.') for k in _KOPF_FELDER
)


def _feld(v: dict, k: str, ok, satz: str, f: list[str]) -> bool:
    if k not in v:
        f.append(f'Im Kurzvideo-Konzept fehlt "{k}".')
        return False
    if not ok(v[k]):
        f.append(satz)
        return False
    return True


def pruefen(objekt: object) -> list[str]:
    """Alle Fehlersaetze zum Objekt ``kurzvideo`` in fester Reihenfolge; leer heisst gueltig."""
    if not isinstance(objekt, dict):
        return ["Das Kurzvideo-Konzept muss ein Objekt sein."]
    v = objekt
    f: list[str] = []
    for k in v:
        if k not in _FELDER:
            f.append(f'Unbekanntes Feld "{k}" im Kurzvideo-Konzept.')
            break
    gueltig = {k: _feld(v, k, ok, satz, f) for k, ok, satz in _REGELN}
    if all(gueltig[k] for k in _KOPF_FELDER) and sum(len(v[k]) for k in _KOPF_FELDER) > KOPF_MAX:
        f.append(f'"hook", "kernaussage" und "abschluss" d\u00fcrfen zusammen h\u00f6chstens {KOPF_MAX} '
                 'Zeichen lang sein; "abschluss" bitte k\u00fcrzen.')
    _feld(v, "auftrag", _auftrag_ok, '"auftrag" muss null oder genau 8 Zeichen aus 0-9 und a-f sein.', f)
    if _hat_nul(v):
        f.append("Ein Text im Kurzvideo-Konzept enth\u00e4lt das Zeichen U+0000 oder ein einzelnes Surrogat "
                 "(U+D800 bis U+DFFF).")
    f.extend(_abschnitte(v))
    return f

"""Datenblock eines Kurzvideo-Konzepts (Reel) lesen und pruefen.

Stand: 2026-12-27, Version 2 des Konzepts (woertlicher Sprechtext, Folien mit woertlichen Feldern, Wortzahl passend
zur Laenge, bis zu drei Bilder je Abschnitt mit Wortanker). Ein Konzept der Version 1 bekommt genau einen Satz und
wird nicht weiter geprueft. Einziges freiwilliges Feld ist ``steuerung`` (acht Vorgaben fuer Ton und Aufbau, Werte wie
im Videokonzept; bei ``belege`` nur ``unterlagen``, weil ein Kurzvideo keine Quellen zeigt).

Eine Konzeptseite traegt im Datenblock ``rowboat-konzept`` neben ``"art": "konzept"`` und ``bezuege`` das Objekt
``kurzvideo``. Dieses Modul holt es aus der Seite und prueft es gegen feste Grenzen. Massstab sind die Pruefvektoren
``spaces/rowboat/tests/kurzvideo_vektoren.json``: fuer jeden Fall gleiche Gueltigkeit und gleicher erster Satz.

VENDORING-REGEL: Diese Datei liegt BYTE-GLEICH beim Rowboat-Dienst und im Marketing, spaeter auch bei Sales, und
prueft dort gegen dieselben Vektoren. Deshalb: genau eine Datei, nur Standardbibliothek, keine Importe aus diesem
Repo, keine Ein-/Ausgabe, nur reine Funktionen, und die Quelle ist reines ASCII (Umlaute als ``\\uXXXX``-Escapes).
Aenderungen nur hier (vibemind-os ``spaces/rowboat/deploy/headless/auftraege/``) und danach erneut kopieren.
Das Lesen des Blocks und das JSON kommen aus ``konzept_lesen`` (``kl``); es wird als Argument gereicht, weil die
drei Orte es verschieden importieren.

Oeffentlich:

- ``lesen(html, kl) -> (kurzvideo | None, satz | None)``: ``(kurzvideo, None)``, ``(None, satz)`` bei unbrauchbarem
  Block, ``(None, None)``, wenn die Seite keinen Datenblock hat. Das Objekt ist ungeprueft.
- ``pruefen(objekt) -> list[str]``: alle Fehlersaetze in fester Reihenfolge, leer heisst gueltig; wirft nie. Je Feld
  der obersten Ebene hoechstens ein Satz (mit dem Feldnamen in doppelten Anfuehrungszeichen), nur bei ``steuerung``
  einer je Schluessel, und je Abschnitt hoechstens einer (beginnt mit ``Abschnitt <n>: ``).
  Mindestlaengen zaehlen die Zeichen ohne Leerraum an den Raendern (``str.strip``), Hoechstlaengen den rohen Text samt
  Leerraum (auch die Summe aus Hook, Kernaussage und Abschluss).
  Woerter zaehlen nach ``str.split()``; Anfang und Ende von ``sagt`` gelten nach ``str.strip``.
  Ganzzahlige Gleitwerte (``60.0``) gelten als ganze Zahl: so kommt JSON in Python an, wenn es nicht ueber ``kl`` geht.
- ``steuerung_fehler(roh) -> list[str]``: die Saetze zum Wert von ``steuerung`` (Teil von ``pruefen``), gleich denen in
  ``konzept_lesen``; ein unbekannter Schluessel ist hier ein Fehler.
- ``bildfolge(abschnitt) -> list[int] | str``: das Startwort (ab 0, nach ``sagt.split()``) je Bild eines Abschnitts,
  erstes immer 0, streng steigend, Laenge ``1 + len(weitere)``; oder ein Fehlersatz ohne Praefix. Vorbedingung:
  ``sagt`` ist Text, ``weitere`` fehlt oder ist eine Liste von Objekten; dann wirft sie nie. Die Werkbank legt damit
  die Bildwechsel auf die Woerter; ``pruefen`` nimmt ihren Fehlersatz als Satz des Abschnitts.
- Die Grenzen als Konstanten (``VERSION`` bis ``FELD_MAX``, dazu ``MOTIVE_MAX``, ``WEITERE_MAX``,
  ``WEITERE_BILDER``, ``BEI_MAX`` und ``STEUERUNG_WERTE``); die Folienfelder stehen hier, nicht im Folienbau.
"""
from __future__ import annotations

import math
import re

VERSION = 2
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
CLIPS_MAX = 3
MOTIVE_MAX = 20                                 # jedes "motiv", am Abschnitt und in "weitere"
WEITERE_MAX = 2                                 # weitere Bilder je Abschnitt
WEITERE_BILDER = ("avatar", "bild", "clip")
BEI_MAX = 60
BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")
CLIP_ENDUNG = ".mp4"
WORTE_MIN, WORTE_MAX = 3, 30                    # je "sagt"
WORTE_JE_10S_MIN, WORTE_JE_10S_MAX = 18, 32     # alle "sagt" zusammen, je 10 Sekunden
ZEILE_MAX, PUNKT_MAX, ZAHL_MAX = 60, 80, 12
PUNKTE_MIN, PUNKTE_MAX = 2, 5
WERKBANK_ORDNER = "auftrag"
FOLIEN_FELDER = {
    "titel": ("zeile", "unterzeile"),
    "zahl": ("zahl", "einheit", "erklaerung"),
    "zitat": ("zitat", "von"),
    "stichpunkte": ("ueberschrift", "punkte"),
}
FELD_MAX = {"zeile": ZEILE_MAX, "unterzeile": ZEILE_MAX, "zahl": ZAHL_MAX, "einheit": ZEILE_MAX,
            "erklaerung": PUNKT_MAX, "zitat": PUNKT_MAX, "von": ZEILE_MAX, "ueberschrift": ZEILE_MAX}
# wie konzept_lesen.STEUERUNG_WERTE, nur "belege" ohne "quelle_nennen"
STEUERUNG_WERTE = (
    ("vorwissen", ("laie", "praktiker", "fachperson")),
    ("ziel", ("neugier", "entscheiden", "lernen", "handeln")),
    ("ton", ("locker", "freundlich_sachlich", "nuechtern")),
    ("anrede", ("du", "sie")),
    ("humor", ("keiner", "leicht", "deutlich")),
    ("spannung", ("ruhig", "mittel", "aufregend")),
    ("erzaehlform", ("erklaerung", "fallgeschichte", "frage_antwort", "schritt_fuer_schritt")),
    ("belege", ("unterlagen",)),
)

_ALTE_VERSION = 1
_SAGT_ANFANG = '"\u201e\u201c\u00bb\u00ab\'\u2018(['
_SAGT_SCHLUSS = '"\u201c\u201d\u201e\u2019\')\u00bb\u00ab'
_SAGT_ENDE = (".", "!", "?")

_FELDER = ("version", "thema", "zielgruppe", "bauanleitung", "sekunden", "hook", "kernaussage", "abschluss",
           "auftrag", "abschnitte", "steuerung")
_ERLAUBT = {
    "avatar": ("sagt", "bild", "schlagwort", "unterzeile", "weitere"),
    "bild": ("sagt", "bild", "schlagwort", "unterzeile", "datei", "motiv", "weitere"),
    "clip": ("sagt", "bild", "schlagwort", "unterzeile", "datei", "motiv", "bewegung", "weitere"),
    "folie": ("sagt", "bild", "folie", "felder"),
}
_WEITERE_ERLAUBT = {
    "avatar": ("bild", "bei"),
    "bild": ("bild", "bei", "datei", "motiv"),
    "clip": ("bild", "bei", "datei", "motiv", "bewegung"),
}
_RAND = '.,;:!?"\'()[]\u201e\u201c\u201d\u201a\u2018\u2019\u00bb\u00ab\u2026\u2013\u2014-'   # um ein Wort von "bei"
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
    if teile[0] == WERKBANK_ORDNER:
        return f'"datei" darf nicht im Ordner "{WERKBANK_ORDNER}" liegen; der geh\u00f6rt der Werkbank.'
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


def _ohne_quelle(a: dict) -> None:
    return None


def _bildquelle(a: dict) -> str | None:
    return _genau_eine_quelle(a, BILD_ENDUNGEN)


def _clipquelle(a: dict) -> str | None:
    """Eigene ``.mp4``-Datei oder ein Startbild (``datei`` oder ``motiv``) mit ``bewegung``."""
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


def _bild(a: dict) -> str | None:
    return _avatar(a) or _bildquelle(a)


def _clip(a: dict) -> str | None:
    return _avatar(a) or _clipquelle(a)


def _punkte_ok(w) -> bool:
    return (isinstance(w, list) and PUNKTE_MIN <= len(w) <= PUNKTE_MAX
            and all(_text(p, 1, PUNKT_MAX) for p in w))


def _folie(a: dict) -> str | None:
    art = a.get("folie")
    if art not in FOLIEN:
        return f'"folie" muss einer von {_oder(FOLIEN)} sein.'
    felder = a.get("felder")
    if not isinstance(felder, dict):
        return '"felder" muss ein Objekt mit den Texten der Folie sein.'
    namen = FOLIEN_FELDER[art]
    for k in felder:
        if k not in namen:
            return f'"felder" kennt bei "folie": "{art}" kein "{k}".'
    for k in namen:
        if k == "punkte":
            if not _punkte_ok(felder.get(k)):
                return (f'"felder": "punkte" muss eine Liste mit {PUNKTE_MIN} bis {PUNKTE_MAX} Texten von je 1 bis '
                        f'{PUNKT_MAX} Zeichen sein.')
        elif not _text(felder.get(k), 1, FELD_MAX[k]):
            return f'"felder": "{k}" muss 1 bis {FELD_MAX[k]} Zeichen lang sein.'
    return None


_NACH_BILD = {"avatar": _avatar, "bild": _bild, "clip": _clip, "folie": _folie}
_QUELLE = {"avatar": _ohne_quelle, "bild": _bildquelle, "clip": _clipquelle}


def _wortlaut(sagt: str) -> str | None:
    """Satz, wenn ``sagt`` (ein Text mit passender Laenge) kein ganzer Satz mit 3 bis 30 Woertern ist."""
    n = len(sagt.split())
    if not WORTE_MIN <= n <= WORTE_MAX:
        return f'"sagt" muss {WORTE_MIN} bis {WORTE_MAX} W\u00f6rter haben, nicht {n}.'
    rein = sagt.strip()
    erstes = rein[0]
    if not (erstes.isupper() or erstes.isdigit() or erstes in _SAGT_ANFANG):
        return ('"sagt" muss mit einem Gro\u00dfbuchstaben, einer Ziffer oder einem Anf\u00fchrungszeichen '
                'beginnen.')
    if not rein.rstrip(_SAGT_SCHLUSS).endswith(_SAGT_ENDE):
        return '"sagt" muss auf ".", "!" oder "?" enden.'
    return None


def _texte(a: dict):
    """Alle Texte des Abschnitts mit ihrem Feldnamen: die Werte der obersten Ebene, dazu jeder Text in ``felder``
    (auch in Listen wie ``punkte``)."""
    for k, w in a.items():
        if isinstance(w, str):
            yield k, w
        elif k == "felder" and isinstance(w, dict):
            for fk, fw in w.items():
                for t in fw if isinstance(fw, list) else (fw,):
                    if isinstance(t, str):
                        yield fk, t


def _weiteres(e) -> str | None:
    """Erster Verstoss eines weiteren Bildes (ohne Praefix) oder None."""
    if not isinstance(e, dict):
        return "muss ein Objekt sein."
    art = e.get("bild")
    if not isinstance(art, str) or art not in WEITERE_BILDER:
        return f'"bild" muss einer von {_oder(WEITERE_BILDER)} sein.'
    for k in e:
        if k not in _WEITERE_ERLAUBT[art]:
            return f'"{k}" ist bei "bild": "{art}" nicht erlaubt.'
    for k, w in _texte(e):
        if _ZEILE_VERBOTEN.search(w):
            return f'"{k}" muss einzeilig sein (kein Zeilenumbruch, kein Steuerzeichen).'
    return _QUELLE[art](e) or _laenge(e, "bei", 1, BEI_MAX)


def _weitere(a: dict) -> str | None:
    """Satz zu ``weitere``, falls da; das n-te weitere Bild ist das (n+1). Bild des Abschnitts."""
    if "weitere" not in a:
        return None
    weitere = a["weitere"]
    if not isinstance(weitere, list) or not 1 <= len(weitere) <= WEITERE_MAX:
        return f'"weitere" muss eine Liste mit 1 bis {WEITERE_MAX} Bildern sein.'
    for nr, e in enumerate(weitere, start=2):
        satz = _weiteres(e)
        if satz:
            return f"{nr}. Bild: {satz}"
    return None


def _wort(w: str) -> str:
    return w.strip(_RAND).casefold()


def bildfolge(abschnitt: dict) -> list[int] | str:
    """Startwort (ab 0, nach ``sagt.split()``) je Bild des Abschnitts, oder ein Fehlersatz ohne Praefix.

    Vorbedingung: ``sagt`` ist Text, ``weitere`` fehlt oder ist eine Liste von Objekten. Das erste Bild startet bei 0,
    die Folge steigt streng. Ohne ``bei`` teilen sich die Bilder die Woerter gleichmaessig; mit ``bei`` startet ein
    Bild an der ersten Stelle nach dem Start des Bildes davor, deren Woerter denen von ``bei`` gleichen (verglichen
    ohne Satzzeichen am Wortrand und ohne Gross-/Kleinschreibung; Woerter nur aus Satzzeichen zaehlen auf keiner
    Seite, ein ``bei`` darf also ueber einen Gedankenstrich reichen). Die Zahlen bleiben Stellen in ``sagt.split()``.
    """
    woerter = abschnitt["sagt"].split()
    weitere = abschnitt.get("weitere") or []
    n, m = len(woerter), 1 + len(weitere)
    mit_bei = ["bei" in e for e in weitere]
    if any(mit_bei) and not all(mit_bei):
        return 'Entweder nennen alle weiteren Bilder "bei" oder keines.'
    if not any(mit_bei):
        if m > n:
            return f'{m} Bilder brauchen mindestens {m} W\u00f6rter; "sagt" hat {n}.'
        return [(2 * k * n + m) // (2 * m) for k in range(m)]
    stellen = [i for i, w in enumerate(woerter) if _wort(w)]    # Woerter mit Buchstaben oder Ziffern
    satz = [_wort(woerter[i]) for i in stellen]
    folge = [0]
    for nr, e in enumerate(weitere, start=2):
        bei = e["bei"]
        gesucht = [w for w in map(_wort, bei.split()) if w] if isinstance(bei, str) else []
        if not gesucht:
            return f'"bei" im {nr}. Bild nennt kein Wort.'
        g = len(gesucht)
        start = next((stellen[j] for j in range(len(satz) - g + 1)
                      if stellen[j] > folge[-1] and satz[j:j + g] == gesucht), None)
        if start is None:
            return f'"bei" im {nr}. Bild nennt W\u00f6rter, die in "sagt" dahinter nicht vorkommen.'
        folge.append(start)
    return folge


def _abschnitt(a) -> str | None:
    """Erster Verstoss eines Abschnitts (ohne Praefix) oder None."""
    if not isinstance(a, dict):
        return "Ein Abschnitt muss ein Objekt sein."
    sagt = a.get("sagt")
    if not _text(sagt, SAGT_MIN, SAGT_MAX):
        return f'"sagt" muss {SAGT_MIN} bis {SAGT_MAX} Zeichen lang sein.'
    satz = _wortlaut(sagt)
    if satz:
        return satz
    art = a.get("bild")
    if not isinstance(art, str) or art not in BILDER:
        return f'"bild" muss einer von {_oder(BILDER)} sein.'
    for k in a:
        if k not in _ERLAUBT[art]:
            return f'"{k}" ist bei "bild": "{art}" nicht erlaubt.'
    for k, w in _texte(a):
        if _ZEILE_VERBOTEN.search(w):
            return f'"{k}" muss einzeilig sein (kein Zeilenumbruch, kein Steuerzeichen).'
    satz = _NACH_BILD[art](a) or _weitere(a)
    if satz:
        return satz
    folge = bildfolge(a)
    return folge if isinstance(folge, str) else None


def _bilder(a) -> list[dict]:
    """Der Abschnitt und seine weiteren Bilder, soweit sie Objekte sind (fuer die Zaehlungen)."""
    if not isinstance(a, dict):
        return []
    weitere = a.get("weitere")
    return [a] + ([e for e in weitere if isinstance(e, dict)] if isinstance(weitere, list) else [])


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
    bilder = [b for a in liste for b in _bilder(a)]
    clips = sum(1 for b in bilder if b.get("bild") == "clip" and "bewegung" in b)
    motive = sum(1 for b in bilder if "motiv" in b)
    if not anzahl_satz:                             # je Feld hoechstens ein Satz: erst Clips, dann Motive
        if clips > CLIPS_MAX:
            f.append(f'"abschnitte" hat {clips} Clips mit "bewegung"; erlaubt sind h\u00f6chstens {CLIPS_MAX}.')
        elif motive > MOTIVE_MAX:
            f.append(f'"abschnitte" hat {motive} Motive; erlaubt sind h\u00f6chstens {MOTIVE_MAX}.')
    if not f and _sekunden_ok(v.get("sekunden")):      # ohne Satz bis hier ist jedes "sagt" ein gueltiger Text
        s = int(v["sekunden"])
        kleinst = (s * WORTE_JE_10S_MIN + 5) // 10
        groesst = (s * WORTE_JE_10S_MAX + 5) // 10
        worte = sum(len(a["sagt"].split()) for a in liste)
        if not kleinst <= worte <= groesst:
            f.append(f'F\u00fcr {s} Sekunden braucht das Konzept {kleinst} bis {groesst} W\u00f6rter in "sagt", '
                     f'nicht {worte}.')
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


def steuerung_fehler(roh: object) -> list[str]:
    """Alle Saetze zum Wert von ``steuerung``: der erste unbekannte Schluessel, dann je Schluessel hoechstens einer in
    der Reihenfolge von ``STEUERUNG_WERTE``."""
    if not isinstance(roh, dict):
        return ['"steuerung" muss ein Objekt sein.']
    f: list[str] = []
    namen = [schluessel for schluessel, _ in STEUERUNG_WERTE]
    for k in roh:
        if k not in namen:
            f.append(f'"steuerung.{k}" ist unbekannt.')
            break
    for schluessel, werte in STEUERUNG_WERTE:
        wert = roh.get(schluessel)
        if not isinstance(wert, str) or wert not in werte:
            f.append(f'"steuerung.{schluessel}" fehlt oder ist ung\u00fcltig (erlaubt: {", ".join(werte)}).')
    return f


def pruefen(objekt: object) -> list[str]:
    """Alle Fehlersaetze zum Objekt ``kurzvideo`` in fester Reihenfolge; leer heisst gueltig."""
    if not isinstance(objekt, dict):
        return ["Das Kurzvideo-Konzept muss ein Objekt sein."]
    v = objekt
    if _ganz(v.get("version")) and v["version"] == _ALTE_VERSION:
        return ["Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."]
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
    if "steuerung" in v:
        f.extend(steuerung_fehler(v["steuerung"]))
    if _hat_nul(v):
        f.append("Ein Text im Kurzvideo-Konzept enth\u00e4lt das Zeichen U+0000 oder ein einzelnes Surrogat "
                 "(U+D800 bis U+DFFF).")
    f.extend(_abschnitte(v))
    return f

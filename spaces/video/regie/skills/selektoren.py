"""Trifft jeder Selektor eines Stilblatts ein Element der Probe-Folien? (Entscheidung E2 der Bildpruefung)

Die Bildpruefung misst nur, was auf den Probe-Folien zu sehen ist. Eine Regel, deren Selektor auf keiner Probe-Folie
ein Element trifft (etwa eine Regel nur fuer ein Layout oder einen Zustand, den die Probe nie zeigt), wuerde nie
gemessen und doch freigegeben. Darum muss jeder Selektor jeder Regel (jedes Glied einer Selektorliste fuer sich) auf
mindestens einer Probe-Seite mit dem Skill mindestens ein Element treffen; sonst faellt die Probe vor jedem Render
durch (``probe.probe_folien``).

Verglichen wird in Python auf dem gebauten HTML (``html.parser`` der Standardbibliothek) fuer die Grammatik, die die
Textpruefung (``stilblatt.py``) durchlaesst: Elementnamen, Klassen, ``:first-child``, ``:last-child``, Nachfahre
(Leerraum) und Kind (``>``). Alles andere gilt als "trifft nichts": lieber eine Regel zu viel als nicht gemessen
melden, nie werfen. Eine Seite, die der Leser nicht so aufbauen kann wie ein Browser (ein Ende-Tag, das nicht zum
zuletzt offenen Element passt, ein Element, das ein Browser von selbst schliessen wuerde, zwei ``class`` an einem
Element), gilt als unlesbar: auf ihr trifft kein Selektor.

Zwei weitere Gruende, aus denen ein Selektor als nicht gemessen gilt, auch wenn er trifft:

- Er nennt eine Klasse aus ``ZUSTANDS_KLASSEN`` (Entscheidung H1): echte Szenen tragen sie auf Vorlagen und in
  Layouts, deren Probe-Folie sie nicht traegt; was die Regel dort tut, sieht die Probe nie.
- Im Selektor-Teil seiner Regel steht ein Kommentar nach dem ersten Zeichen des Selektors (Entscheidung I). In CSS
  ist ein Kommentar kein Leerraum: ``.a/**/.b`` heisst ``.a.b``, die Textpruefung und dieser Vergleich lesen es als
  ``.a .b``. Geprueft wird der rohe Text des Stilblatts, so wie die Huelle ihn in die Seite setzt; Kommentare vor
  dem Selektor (vor einer Regel, vor ``@keyframes``) sind erlaubt.

Und fuer das ganze Stilblatt (Entscheidung N, ``sichtbarer_anfang``): Jeder ``@keyframes``-Block muss in seinem
Schritt ``from`` (oder ``0%``) genau ein ``opacity`` mit dem Wert null tragen. Waehrend ein Element auf seinen Takt
(``--d``) wartet, zeigt es mit ``fill-mode`` ``both`` diesen Anfangszustand; die Messung sieht nur den Endzustand
(Dauer und Verzoegerung 0). Ein sichtbarer Anfang (etwa ein Punkt, 1,5-fach vergroessert und verschoben, bis zu
``dauer - 0,6`` s lang) wuerde nie gemessen. Gilt fuer jeden Block, ob ihn eine Regel nennt oder nicht.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import NamedTuple

from .stilblatt import _EINFACHE_ZAHL, _zerlegen

# Klassen, die echte Szenen auf einer Vorlage in einem Layout tragen koennen, deren Probe-Folie sie dort nicht traegt
# (Entscheidung H1). Ein Selektor, der eine davon nennt, gilt als nicht gemessen, auch wenn er eine Probe-Folie trifft.
# Festgeschrieben durch das Raster echter Szenen in test_regie_skill_selektoren.py (Entscheidung H2).
# - zoom: video_slides.komposition setzt ".bewegung.zoom" auf jede Folie, die laenger als STILL_MAX_S (4 s) ohne
#   neue Einblendung steht (_steht_still), und immer auf bildschirm. Die Probe-Folien dauern PROBE_DAUER_S (4 s) und
#   tragen zoom darum nur auf bildschirm; eine Regel wie ".zoom .rein" wirkte in echten Szenen auf titel, stichpunkte
#   und andere, gemessen wuerde sie nur auf bildschirm.
ZUSTANDS_KLASSEN = ("zoom",)

# Gruende in Ungemessen.grund
KOMMENTAR = "kommentar"
ZUSTAND = "zustand"
KEIN_TREFFER = "kein-treffer"

# Elemente ohne Ende-Tag (HTML): sie haben nie Kinder
_LEERE_ELEMENTE = frozenset("area base br col embed hr img input link meta source track wbr".split())
# Elemente, deren Anfang ein offenes <p> schliesst (HTML: ein Browser schliesst es von selbst)
_SCHLIESST_P = frozenset("""address article aside blockquote center details dialog dir div dl fieldset figcaption
    figure footer form h1 h2 h3 h4 h5 h6 header hgroup hr main menu nav ol p pre search section summary table ul
    li dd dt""".split())
# Elemente, die ein gleichartiges offenes Element (bis zur naechsten Liste) von selbst schliessen
_SCHLIESST_GLEICHE = {"li": ({"li"}, {"ul", "ol", "menu"}), "dt": ({"dt", "dd"}, {"dl"}),
                      "dd": ({"dt", "dd"}, {"dl"}), "option": ({"option"}, {"select", "datalist"}),
                      "tr": ({"tr"}, {"table"}), "td": ({"td", "th"}, {"tr", "table"}),
                      "th": ({"td", "th"}, {"tr", "table"})}
# Elemente, die nie in sich selbst stehen (ein Browser schliesst das aeussere)
_NIE_IN_SICH = frozenset("a button form nobr".split())
_LEER = " \t\n\r\f"
_TEIL = re.compile(r"""
    (?P<verbinder>[ \t\n\r\f]*>[ \t\n\r\f]*|[ \t\n\r\f]+)
  | (?P<klasse>\.[A-Za-z0-9_-]+)
  | (?P<element>[A-Za-z][A-Za-z0-9]*)
  | (?P<pseudo>:first-child|:last-child)
""", re.X)
SELEKTOR_KURZ = 80


@dataclass
class Element:
    """Ein Element der Seite: Name (klein), Klassen, Eltern und Kinder (nur Elemente)."""

    name: str
    klassen: frozenset[str]
    eltern: Element | None = None
    kinder: list[Element] = field(default_factory=list)

    def erstes_kind(self) -> bool:
        return self.eltern is None or self.eltern.kinder[0] is self

    def letztes_kind(self) -> bool:
        return self.eltern is None or self.eltern.kinder[-1] is self


class _Leser(HTMLParser):
    """Baut den Baum, solange er sich ohne Regeln zum Selbst-Schliessen bauen laesst; sonst ``kaputt``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.alle: list[Element] = []
        self._offen: list[Element] = []
        self.kaputt = False

    def _selbst_schliessen(self, name: str) -> bool:
        """Wuerde ein Browser vor dem Anfang von ``name`` ein offenes Element von selbst schliessen?"""
        offen = [e.name for e in self._offen]
        if name in _SCHLIESST_P and "p" in offen:
            return True
        if name in _NIE_IN_SICH and name in offen:
            return True
        if name in _SCHLIESST_GLEICHE:
            gleiche, grenze = _SCHLIESST_GLEICHE[name]
            for vorfahr in reversed(offen):
                if vorfahr in grenze:
                    break
                if vorfahr in gleiche:
                    return True
        return False

    def _neu(self, tag: str, attrs: list[tuple[str, str | None]]) -> Element:
        werte = [wert or "" for name, wert in attrs if name == "class"]
        if len(werte) > 1:                   # ein Browser nimmt nur das erste class
            self.kaputt = True
        klassen = frozenset(" ".join(werte).split())
        eltern = self._offen[-1] if self._offen else None
        element = Element(tag.lower(), klassen, eltern)
        if eltern is not None:
            eltern.kinder.append(element)
        self.alle.append(element)
        return element

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._selbst_schliessen(tag.lower()):
            self.kaputt = True
        element = self._neu(tag, attrs)
        if element.name not in _LEERE_ELEMENTE:
            self._offen.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._selbst_schliessen(tag.lower()) or tag.lower() not in _LEERE_ELEMENTE:
            self.kaputt = True               # <div/> ist in HTML ein offenes <div>
        self._neu(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if not self._offen or self._offen[-1].name != name:
            self.kaputt = True               # ein Browser schloesse von selbst oder uebergaenge das Ende-Tag
            return
        self._offen.pop()


def seite_lesen(html: str) -> list[Element]:
    """Alle Elemente der Seite in Dokumentreihenfolge; ``[]`` (kein Selektor trifft dort), wenn der Leser die Seite
    nicht so aufbauen kann wie ein Browser: ein Ende-Tag passt nicht zum zuletzt offenen Element, ein Element bliebe
    am Ende offen, ein Browser schloesse ein Element von selbst (etwa ``<p>`` vor ``<div>``, ``<li>`` vor ``<li>``),
    ein Element hat zwei ``class``, oder der Text ist keiner."""
    try:
        leser = _Leser()
        leser.feed(html)
        leser.close()
    except Exception:   # noqa: BLE001 - unlesbar heisst: nichts trifft
        return []
    if leser.kaputt or leser._offen:
        return []
    return leser.alle


@dataclass(frozen=True)
class _Teil:
    element: str | None
    klassen: frozenset[str]
    pseudo: frozenset[str]

    def passt(self, e: Element) -> bool:
        if self.element is not None and e.name != self.element:
            return False
        if not self.klassen <= e.klassen:
            return False
        if ":first-child" in self.pseudo and not e.erstes_kind():
            return False
        return ":last-child" not in self.pseudo or e.letztes_kind()


def _zerlegen_selektor(selektor: str) -> list[tuple[str, _Teil]] | None:
    """Teile von links nach rechts, je mit dem Verbinder davor (``""`` am Anfang, ``" "`` oder ``">"``); ``None``,
    wenn der Selektor etwas enthaelt, das hier nicht verstanden wird."""
    text = selektor.strip(_LEER)
    if not text:
        return None
    teile: list[tuple[str, _Teil]] = []
    verbinder = ""
    element: str | None = None
    klassen: set[str] = set()
    pseudo: set[str] = set()
    leer = True
    i = 0
    while i < len(text):
        m = _TEIL.match(text, i)
        if m is None:
            return None
        art, stueck = m.lastgroup, m.group()
        if art == "verbinder":
            if leer:
                return None
            teile.append((verbinder, _Teil(element, frozenset(klassen), frozenset(pseudo))))
            verbinder = ">" if ">" in stueck else " "
            element, klassen, pseudo, leer = None, set(), set(), True
        elif art == "element":
            if not leer:
                return None                                 # ein Element steht nur vorn im Teil
            element = stueck.lower()
            leer = False
        elif art == "klasse":
            klassen.add(stueck[1:])
            leer = False
        else:
            pseudo.add(stueck)
            leer = False
        i = m.end()
    if leer:
        return None
    teile.append((verbinder, _Teil(element, frozenset(klassen), frozenset(pseudo))))
    return teile


def _passt(e: Element, teile: list[tuple[str, _Teil]], i: int) -> bool:
    verbinder, teil = teile[i]
    if not teil.passt(e):
        return False
    if i == 0:
        return True
    if verbinder == ">":
        return e.eltern is not None and _passt(e.eltern, teile, i - 1)
    vorfahr = e.eltern
    while vorfahr is not None:
        if _passt(vorfahr, teile, i - 1):
            return True
        vorfahr = vorfahr.eltern
    return False


def trifft(selektor: str, seite: list[Element]) -> bool:
    """Trifft ``selektor`` mindestens ein Element der Seite? Unverstandenes trifft nichts; wirft nie."""
    try:
        teile = _zerlegen_selektor(selektor)
        return teile is not None and any(_passt(e, teile, len(teile) - 1) for e in seite)
    except Exception:   # noqa: BLE001 - nie werfen: was nicht verstanden wird, trifft nichts
        return False


def zustands_klasse(selektor: str) -> str | None:
    """Die erste Klasse aus ``ZUSTANDS_KLASSEN``, die ``selektor`` nennt (nach der Zerlegung, an jeder Stelle), sonst
    ``None``. Ein unverstandener Selektor nennt keine (er trifft ohnehin nichts)."""
    try:
        teile = _zerlegen_selektor(selektor)
    except Exception:   # noqa: BLE001
        return None
    for _, teil in teile or ():
        for klasse in ZUSTANDS_KLASSEN:
            if klasse in teil.klassen:
                return klasse
    return None


_KOMMENTAR = re.compile(r"/\*.*?\*/", re.S)
_STELLE = "\x00"                    # steht im markierten Text, wo ein Kommentar war (ein Zeichen, wie der Leerraum)


def mit_kommentar(stilblatt: str) -> list[str] | None:
    """Die Selektoren (so wie ``selektoren`` sie nennt) jeder Regel, in deren Selektor-Teil auf dem rohen Text ein
    Kommentar nach dem ersten Zeichen des Selektors steht: zwischen Selektortext und weiterem Selektortext oder
    zwischen Selektortext und ``{``. Kommentare davor zaehlen nicht. ``None``, wenn sich das nicht sicher sagen
    laesst (dann gilt jeder Selektor als betroffen). Zerlegt wie ``stilblatt._zerlegen`` (Kommentare durch ein
    Zeichen ersetzt, Bloecke der obersten Ebene); ``@``-Regeln zaehlen nicht."""
    try:
        if not isinstance(stilblatt, str) or _STELLE in stilblatt:
            return None
        text = _KOMMENTAR.sub(_STELLE, stilblatt)
        if "/*" in text:
            return []                       # ungeschlossen: das Stilblatt wird ohnehin abgewiesen
        betroffen: list[str] = []
        i = 0
        while i < len(text):
            auf = text.find("{", i)
            if auf < 0:
                break
            tiefe, j = 0, auf
            while j < len(text):
                if text[j] == "{":
                    tiefe += 1
                elif text[j] == "}":
                    tiefe -= 1
                    if tiefe == 0:
                        break
                j += 1
            kopf_roh = text[i:auf]
            kopf = kopf_roh.replace(_STELLE, " ").strip(_LEER)
            if not kopf.startswith("@") and _STELLE in kopf_roh.lstrip(_LEER + _STELLE):
                betroffen += [s.strip(_LEER) for s in kopf.split(",")]
            i = j + 1
        return betroffen
    except Exception:   # noqa: BLE001 - im Zweifel: alles betroffen
        return None


class Ungemessen(NamedTuple):
    """Ein Selektor, dessen Regel die Probe nicht messen wuerde, und warum: ``KOMMENTAR``, ``ZUSTAND`` (mit der
    ``klasse``) oder ``KEIN_TREFFER``."""

    selektor: str
    grund: str
    klasse: str | None = None


def selektoren(stilblatt: str) -> list[str]:
    """Jeder Selektor jeder Regel des Stilblatts (jedes Glied einer Liste fuer sich, ohne Rand), in Reihenfolge; die
    Schritte von ``@keyframes`` zaehlen nicht. ``[]``, wenn das Stilblatt sich nicht zerlegen laesst (dann rendert
    die Probe ohnehin nicht, die Huelle weist es ab)."""
    blatt, _ = _zerlegen(stilblatt)
    if blatt is None:
        return []
    return [s for regel in blatt.regeln for s in regel.selektoren]


def ungemessen_gruende(stilblatt: str, seiten_html: Iterable[str]) -> list[Ungemessen]:
    """Je Selektor des Stilblatts, dessen Regel nicht gemessen wuerde, einmal, in Reihenfolge, mit dem ersten Grund:
    ein Kommentar im Selektor-Teil seiner Regel (``mit_kommentar``), eine Klasse aus ``ZUSTANDS_KLASSEN``, oder er
    trifft auf keiner der Seiten ein Element."""
    seiten = [seite_lesen(html) for html in seiten_html]
    alle = selektoren(stilblatt)
    kommentiert = mit_kommentar(stilblatt)
    if kommentiert is None or not set(kommentiert) <= set(alle):
        kommentiert = list(alle)            # nicht sicher zuzuordnen: jede Regel gilt als betroffen
    gesehen: set[str] = set()
    ergebnis: list[Ungemessen] = []
    for selektor in alle:
        if selektor in gesehen:
            continue
        gesehen.add(selektor)
        klasse = zustands_klasse(selektor)
        if selektor in kommentiert:
            ergebnis.append(Ungemessen(selektor, KOMMENTAR))
        elif klasse is not None:
            ergebnis.append(Ungemessen(selektor, ZUSTAND, klasse))
        elif not any(trifft(selektor, seite) for seite in seiten):
            ergebnis.append(Ungemessen(selektor, KEIN_TREFFER))
    return ergebnis


def sichtbarer_anfang(stilblatt: str) -> list[str] | None:
    """Die Namen der ``@keyframes``-Bloecke (in Reihenfolge, je einmal), deren Schritt ``from`` (oder ``0%``) nicht
    genau eine Angabe ``opacity`` traegt, deren Wert eine einfache Zahl gleich null ist (``0``, ``0.0``, ``.0``;
    nicht ``0%``, keine Variable). Mehr als eine Angabe ``opacity`` (in jeder Schreibung des Namens) zaehlt als nicht
    unsichtbar, denn die letzte gaelte. Jeder Block zaehlt, ob ihn eine Regel nennt oder nicht.

    Zerlegt mit der Zerlegung der Textpruefung (``stilblatt._zerlegen``), kein zweiter Zerleger. ``None``
    (das Stilblatt gilt als nicht gemessen), wenn ``stilblatt`` kein Text ist oder die Pruefung selbst scheitert.
    ``[]`` fuer einen Text, den die Zerlegung ganz ablehnt (zu lang, verbotene Stuecke, Klammern), und ohne Block fuer
    einen ``@keyframes``-Block, den sie verwirft (Name, Zahl der Schritte): solche Stilblaetter weist die
    Textpruefung ab, die Huelle rendert sie nie, die Probe misst also nichts und nichts besteht. Wirft nie."""
    try:
        if not isinstance(stilblatt, str):
            return None
        blatt, _ = _zerlegen(stilblatt)
        if blatt is None:
            return []
        sichtbar: list[str] = []
        for kf in blatt.keyframes:
            werte = [a.wert for a in kf.angaben if a.name.lower() == "opacity"]
            unsichtbar = (len(werte) == 1 and _EINFACHE_ZAHL.fullmatch(werte[0]) is not None
                          and float(werte[0]) == 0)
            if not unsichtbar:
                sichtbar.append(kf.name)
        return list(dict.fromkeys(sichtbar))
    except Exception:   # noqa: BLE001 - im Zweifel: nicht gemessen
        return None


def ungemessen(stilblatt: str, seiten_html: Iterable[str]) -> list[str]:
    """Die Selektoren aus ``ungemessen_gruende``, ohne Grund."""
    return [u.selektor for u in ungemessen_gruende(stilblatt, seiten_html)]


def kurz(selektor: str) -> str:
    """Ein Selektor fuer einen Satz: Leerraum zusammengezogen, hoechstens ``SELEKTOR_KURZ`` Zeichen."""
    text = " ".join(selektor.split())
    return text if len(text) <= SELEKTOR_KURZ else text[:SELEKTOR_KURZ - 1] + "…"

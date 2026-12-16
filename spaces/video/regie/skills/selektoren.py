"""Trifft jeder Selektor eines Stilblatts ein Element der Probe-Folien? (Entscheidung E2 der Bildpruefung)

Die Bildpruefung misst nur, was auf den Probe-Folien zu sehen ist. Eine Regel, deren Selektor auf keiner Probe-Folie
ein Element trifft (etwa eine Regel nur fuer ein Layout oder einen Zustand, den die Probe nie zeigt), wuerde nie
gemessen und doch freigegeben. Darum muss jeder Selektor jeder Regel (jedes Glied einer Selektorliste fuer sich) auf
mindestens einer Probe-Seite mit dem Skill mindestens ein Element treffen; sonst faellt die Probe vor jedem Render
durch (``probe.probe_folien``).

Verglichen wird in Python auf dem gebauten HTML (``html.parser`` der Standardbibliothek) fuer die Grammatik, die die
Textpruefung (``stilblatt.py``) durchlaesst: Elementnamen, Klassen, ``:first-child``, ``:last-child``, Nachfahre
(Leerraum) und Kind (``>``). Alles andere gilt als "trifft nichts": lieber eine Regel zu viel als nicht gemessen
melden, nie werfen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .stilblatt import _zerlegen

# Elemente ohne Ende-Tag (HTML): sie haben nie Kinder
_LEERE_ELEMENTE = frozenset("area base br col embed hr img input link meta source track wbr".split())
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
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.alle: list[Element] = []
        self._offen: list[Element] = []

    def _neu(self, tag: str, attrs: list[tuple[str, str | None]]) -> Element:
        klassen = frozenset(" ".join(wert or "" for name, wert in attrs if name == "class").split())
        eltern = self._offen[-1] if self._offen else None
        element = Element(tag.lower(), klassen, eltern)
        if eltern is not None:
            eltern.kinder.append(element)
        self.alle.append(element)
        return element

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = self._neu(tag, attrs)
        if element.name not in _LEERE_ELEMENTE:
            self._offen.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._neu(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        for i in range(len(self._offen) - 1, -1, -1):      # bis zum passenden offenen Element schliessen
            if self._offen[i].name == name:
                del self._offen[i:]
                return


def seite_lesen(html: str) -> list[Element]:
    """Alle Elemente der Seite in Dokumentreihenfolge."""
    leser = _Leser()
    leser.feed(html)
    leser.close()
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


def selektoren(stilblatt: str) -> list[str]:
    """Jeder Selektor jeder Regel des Stilblatts (jedes Glied einer Liste fuer sich, ohne Rand), in Reihenfolge; die
    Schritte von ``@keyframes`` zaehlen nicht. ``[]``, wenn das Stilblatt sich nicht zerlegen laesst (dann rendert
    die Probe ohnehin nicht, die Huelle weist es ab)."""
    blatt, _ = _zerlegen(stilblatt)
    if blatt is None:
        return []
    return [s for regel in blatt.regeln for s in regel.selektoren]


def ungemessen(stilblatt: str, seiten_html: Iterable[str]) -> list[str]:
    """Die Selektoren des Stilblatts, die auf keiner der Seiten ein Element treffen, je einmal, in Reihenfolge."""
    seiten = [seite_lesen(html) for html in seiten_html]
    fehlend: list[str] = []
    for selektor in selektoren(stilblatt):
        if selektor not in fehlend and not any(trifft(selektor, seite) for seite in seiten):
            fehlend.append(selektor)
    return fehlend


def kurz(selektor: str) -> str:
    """Ein Selektor fuer einen Satz: Leerraum zusammengezogen, hoechstens ``SELEKTOR_KURZ`` Zeichen."""
    text = " ".join(selektor.split())
    return text if len(text) <= SELEKTOR_KURZ else text[:SELEKTOR_KURZ - 1] + "…"

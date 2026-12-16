"""Stilblatt-Huelle um ``video_slides.komposition``: das Aussehen eines Skills auf eine Folie der Werkbank legen.

Entscheidung F6, die Marke gewinnt: Farbe, Schrift und Logo der Marke schlagen immer den Skill. Die Werte des Skills
(``aussehen``) sind nur Ersatz, wo die Marke nichts Gueltiges nennt; das Logo kommt nur von der Marke. Das Stilblatt
des Skills steht als letzter Block im einzigen ``<style>`` der Szene und verweist nur auf Variablen; es wird vor dem
Einsetzen erneut geprueft, auch auf Kontrast mit den Farben, die in der Szene wirklich gelten.

Ohne Skill ist die Huelle unsichtbar: ``szene_html(..., None)`` ist byte-gleich mit ``komposition``. Die Werkbank
selbst bleibt unveraendert; dieses Modul fuegt dem HTML weder Elemente noch Klassen noch Attribute hinzu.
"""

from __future__ import annotations

import re

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.schriften import REGISTER
from spaces.marketing.claw.video_slides import Schritt, komposition

from .grenzen import NAME
from .skill import Skill, SkillFehler
from .stilblatt import kontrast_pruefen, stilblatt_pruefen

GRUND_ARTEN = ("hell", "dunkel")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_STIL_ENDE = "</style>"
_WURZEL_ZEILE = re.compile(r"^:root \{ (.*) \}$", re.M)
_WURZEL_VARIABLE = re.compile(r"(--[a-z-]+):[ ]*([^;]*);")


def _akzent_gueltig(wert: object) -> bool:
    return isinstance(wert, str) and _HEX.fullmatch(wert) is not None


def _schrift_gueltig(wert: object) -> bool:
    # gueltig = Schluessel im Register; die Werkbank braucht dazu lokale Dateien, die heute jeder Eintrag hat
    return isinstance(wert, str) and wert in REGISTER


def _grund_gueltig(wert: object) -> bool:
    return isinstance(wert, str) and wert in GRUND_ARTEN


def marke_mit_skill(marke: dict, skill: Skill | None) -> dict:
    """Die Marke fuer ``komposition``, ergaenzt um die Ersatzwerte des Skills; ein neues dict, nie die Eingabe.

    Je Feld gilt die Marke, wenn ihr Wert gueltig ist, sonst ``aussehen`` des Skills: ``akzent`` (``#RRGGBB``),
    ``schrift_anzeige`` und ``schrift_text`` (Schluessel im Register der Schriften), ``grund_art`` (``hell`` oder
    ``dunkel``). ``logo`` und alle anderen Schluessel kommen nur von der Marke. Ohne Skill: eine Kopie der Marke.
    Eine Marke, die kein dict ist (etwa ``None``), gilt wie in ``komposition`` als leer."""
    ergebnis = dict(marke) if isinstance(marke, dict) else {}
    if skill is None:
        return ergebnis
    aussehen = skill.stil["aussehen"]
    if not _akzent_gueltig(ergebnis.get("akzent")):
        ergebnis["akzent"] = aussehen["akzent"]["wert"]
    for schluessel in ("schrift_anzeige", "schrift_text"):
        if not _schrift_gueltig(ergebnis.get(schluessel)):
            ergebnis[schluessel] = aussehen[schluessel]["wert"]
    if not _grund_gueltig(ergebnis.get("grund_art")):
        ergebnis["grund_art"] = aussehen["grund"]["wert"]
    return ergebnis


def _wirksames_aussehen(html: str, skill: Skill) -> dict:
    """``aussehen`` des Skills mit Akzent und Grund, die ``komposition`` an ``:root`` der Szene gesetzt hat."""
    zeile = _WURZEL_ZEILE.search(html)
    werte = dict(_WURZEL_VARIABLE.findall(zeile.group(1))) if zeile else {}
    akzent, grund = werte.get("--akzent", "").strip(), werte.get("--grund", "").strip()
    if not _akzent_gueltig(akzent) or not _akzent_gueltig(grund):
        raise ValueError("HTML der Szene hat keine Zeile :root { … } mit --akzent und --grund als #RRGGBB.")
    aussehen = skill.stil["aussehen"]
    grund_art = "hell" if grund.upper() == video_slides.HELL_GRUND.upper() else "dunkel"
    return {**aussehen, "akzent": {**aussehen["akzent"], "wert": akzent},
            "grund": {**aussehen["grund"], "wert": grund_art}}


def stilblatt_einsetzen(html: str, skill: Skill | None) -> str:
    """Setzt das Stilblatt des Skills als letzten Block vor das einzige ``</style>``; ohne Skill ``html`` selbst.

    Vorher wird das Stilblatt erneut geprueft (``stilblatt_pruefen`` und ``kontrast_pruefen`` mit Akzent und Grund
    aus ``:root`` der Szene); jeder Satz ist ein ``SkillFehler``. Nicht genau ein ``</style>`` oder keine lesbare
    ``:root``-Zeile ist ein ``ValueError``. Unabhaengig von der Pruefung des Stilblatts gilt hier selbst: der Name
    erfuellt ``grenzen.NAME`` (er steht in einem CSS-Kommentar) und das Stilblatt enthaelt kein ``<``."""
    if skill is None:
        return html
    fehler: list[str] = []
    if not isinstance(skill.name, str) or not NAME.fullmatch(skill.name):
        fehler.append(f"Skill-Name erfüllt das Muster {NAME.pattern} nicht, Stilblatt wird nicht eingesetzt.")
    if not isinstance(skill.stilblatt, str) or "<" in skill.stilblatt:
        fehler.append("Stilblatt ist kein Text oder enthält <, wird nicht eingesetzt.")
    if fehler:
        raise SkillFehler(fehler)
    fehler = stilblatt_pruefen(skill.stilblatt)
    if fehler:
        raise SkillFehler(fehler)
    anzahl = html.count(_STIL_ENDE)
    if anzahl != 1:
        raise ValueError(f"HTML der Szene hat {anzahl}-mal {_STIL_ENDE}, erwartet genau einmal.")
    fehler = kontrast_pruefen(skill.stilblatt, _wirksames_aussehen(html, skill))
    if fehler:
        raise SkillFehler(fehler)
    block = f"\n/* skill: {skill.name} */\n{skill.stilblatt}\n"
    return html.replace(_STIL_ENDE, block + _STIL_ENDE)


def szene_html(szene: dict, plan: list[Schritt], marke: dict, ton_datei: str, dauer_s: float,
               skill: Skill | None, *, erklaer: dict | None = None, mund_css: str = "") -> str:
    """HTML der Szene mit dem Aussehen von ``skill`` (dem Skill, dessen Aussehen gilt, aus ``aussehen_waehlen``).

    Ohne Skill byte-gleich mit ``komposition(szene, plan, marke, ton_datei, dauer_s, erklaer=…, mund_css=…)``."""
    html = komposition(szene, plan, marke_mit_skill(marke, skill), ton_datei, dauer_s, erklaer=erklaer,
                       mund_css=mund_css)
    return stilblatt_einsetzen(html, skill)

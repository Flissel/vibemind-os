"""Stilblatt-Huelle um ``video_slides.komposition``: das Aussehen eines Skills auf eine Folie der Werkbank legen.

Entscheidung F6, die Marke gewinnt: Farbe, Schrift und Logo der Marke schlagen immer den Skill. Die Werte des Skills
(``aussehen``) sind nur Ersatz, wo die Marke nichts Gueltiges nennt; das Logo kommt nur von der Marke. Das Stilblatt
des Skills verweist nur auf Variablen; es wird vor dem Einsetzen erneut geprueft, auch auf Kontrast mit den Farben, die
in der Szene wirklich gelten.

Eingesetzt wird es zur Laufzeit (Weg A, Pruef-Version 7): HyperFrames schreibt beim Rendern die ``<style>``-Bloecke im
Kopf um (ids fallen weg, Bloecke werden zusammengelegt). Darum steht der Stil des Skills nur kodiert in der Seite,
Base64 des UTF-8-Texts im Attribut ``bildpruefung.SKILL_STIL_ATTRIBUT`` an ``#szene``, und ein festes Lade-Skript
(``stil_lader``) direkt vor ``</body>`` legt daraus das Stilelement mit der id ``bildpruefung.SKILL_STIL_ID`` am Ende
des Kopfs an, nach dem Stil der Werkbank. Das echte Video und die Probe-Folien gehen denselben Weg; der Text des
einzigen ``<style>`` der Werkbank bleibt ohne Block des Skills.

Ohne Skill ist die Huelle unsichtbar: ``szene_html(..., None)`` ist byte-gleich mit ``komposition``; ebenso ohne
Stilblatt (nur Leerraum), dann mit den Ersatzwerten des Skills. Die Werkbank selbst bleibt unveraendert; dieses Modul
fuegt dem HTML nur das Datenattribut an ``#szene`` und das ``<script>`` des Lade-Skripts hinzu, keine Klassen.
"""

from __future__ import annotations

import base64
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
_BODY_ENDE = "</body>"
_SZENE_ANFANG = '<div id="szene" '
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


# Lesbare Quelle des Lade-Skripts. Fester Text: die Werte in __GROSS__ sind Konstanten aus bildpruefung.py, nie Werte
# aus einem Skill. Kein "<" im Skript (dann kann nichts das <script> der Seite beenden).
_LADER_QUELLE = r"""
/* Lade-Skript des Skill-Stils (huelle.stil_lader). Fester Text, ohne Werte aus einem Skill.

   Der Stil des Skills steht nicht als Stilelement in der Seite, sondern nur kodiert im Attribut ATTRIBUT an #szene:
   Base64 (Standard-Alphabet, mit "=") des UTF-8-Texts. So uebersteht er, dass HyperFrames beim Rendern die Bloecke
   im Kopf umschreibt (ids fallen weg, Bloecke werden zusammengelegt). Dieses Skript liest ihn, legt ein Stilelement
   mit der id ID an und haengt es an das Ende des Kopfs, nach dem Stil der Werkbank; im echten Video wie in der Probe.
   Fehlt das Attribut, ist es leer oder kein gueltiges Base64 aus UTF-8, wirft es: dann fehlt der Stil, und in der
   Probe fehlt "lief". Steht schon ein Element mit der id ID in der Seite, wirft es ebenfalls, vor dem Anlegen. */
(function () {
  "use strict";

  var ATTRIBUT = "__SKILL_STIL_ATTRIBUT__";
  var ID = "__SKILL_STIL_ID__";
  var szene = document.getElementById("szene");
  var wert = szene === null ? null : szene.getAttribute(ATTRIBUT);
  if (wert === null || wert.length === 0 || wert.length % 4 !== 0 || !/^[A-Za-z0-9+\/]*={0,2}$/.test(wert)) {
    throw new Error("Stil des Skills fehlt, ist leer oder ist kein Base64");
  }
  // Gibt es den Block schon (die Seite laeuft ein zweites Mal), wirft dieser Lauf, bevor er etwas anlegt: der erste
  // Block bleibt der einzige, das Pruefskript verlangt genau einen.
  if (document.getElementById(ID) !== null) {
    throw new Error("Stil des Skills steht schon in der Seite");
  }
  var roh = atob(wert);
  var bytes = new Uint8Array(roh.length);
  for (var i = 0; i !== roh.length; i++) {
    bytes[i] = roh.charCodeAt(i);
  }
  var stil = document.createElement("style");
  stil.id = ID;
  stil.textContent = new TextDecoder("utf-8", {"fatal": true}).decode(bytes);
  document.head.appendChild(stil);
})();
"""


def stil_lader() -> str:
    """Das ``<script>``, das ``stilblatt_einsetzen`` direkt vor ``</body>`` setzt: fester Text aus diesem Modul und den
    Namen aus ``bildpruefung`` (``SKILL_STIL_ATTRIBUT``, ``SKILL_STIL_ID``), fuer jeden Skill derselbe. Es liest das
    Datenattribut an ``#szene``, legt ``<style id=SKILL_STIL_ID>`` mit dem dekodierten Text an und haengt es an das Ende
    von ``document.head``; fehlt das Attribut oder ist es ungueltig, wirft es."""
    from .bildpruefung import SKILL_STIL_ATTRIBUT, SKILL_STIL_ID   # hier, nicht oben: bildpruefung importiert huelle

    text = _LADER_QUELLE.strip("\n")
    for platzhalter, wert in (("__SKILL_STIL_ATTRIBUT__", SKILL_STIL_ATTRIBUT), ("__SKILL_STIL_ID__", SKILL_STIL_ID)):
        if text.count(platzhalter) != 1 or not re.fullmatch(r"[a-z][a-z-]*", wert):
            raise ValueError(f"Platzhalter {platzhalter} des Lade-Skripts ist nicht genau einmal oder kein Name.")
        text = text.replace(platzhalter, wert)
    if "<" in text:
        raise ValueError("Das Lade-Skript enthaelt <.")
    return f"<script>\n{text}\n</script>"


def stil_kodieren(skill: Skill) -> str:
    """Der Wert des Datenattributs: Base64 (Standard-Alphabet, mit ``=``) des UTF-8-Texts
    ``\\n/* skill: <name> */\\n<stilblatt>\\n``."""
    block = f"\n/* skill: {skill.name} */\n{skill.stilblatt}\n"
    return base64.b64encode(block.encode("utf-8")).decode("ascii")


def stilblatt_einsetzen(html: str, skill: Skill | None) -> str:
    """Setzt den Stil des Skills ein: kodiert als Datenattribut an ``#szene`` (``stil_kodieren``) und das Lade-Skript
    (``stil_lader``) direkt vor ``</body>``; das Stilelement entsteht erst zur Laufzeit, am Ende des Kopfs. Ohne Skill
    ``html`` selbst; mit einem Stilblatt aus nur Leerraum (nach allen Pruefungen) ebenfalls ``html`` unveraendert.

    Vorher wird das Stilblatt erneut geprueft (``stilblatt_pruefen`` und ``kontrast_pruefen`` mit Akzent und Grund
    aus ``:root`` der Szene); jeder Satz ist ein ``SkillFehler``. Nicht genau ein ``</style>``, nicht genau ein
    ``</body>``, nicht genau ein ``#szene``, schon ein Datenattribut oder Lade-Skript in der Seite (sonst gaebe es zwei
    Bloecke) oder keine lesbare ``:root``-Zeile ist ein ``ValueError``. Unabhaengig von
    der Pruefung des Stilblatts gilt hier selbst: der Name erfuellt ``grenzen.NAME`` (er steht in einem
    CSS-Kommentar) und das Stilblatt enthaelt kein ``<`` (kein Ausbruch aus dem Behaelter)."""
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
    for teil, was in ((_STIL_ENDE, _STIL_ENDE), (_BODY_ENDE, _BODY_ENDE), (_SZENE_ANFANG, "Element #szene")):
        anzahl = html.count(teil)
        if anzahl != 1:
            raise ValueError(f"HTML der Szene hat {anzahl}-mal {was}, erwartet genau einmal.")
    from .bildpruefung import SKILL_STIL_ATTRIBUT   # hier, nicht oben: bildpruefung importiert huelle

    if SKILL_STIL_ATTRIBUT in html or stil_lader() in html:
        raise ValueError("HTML der Szene traegt schon den Stil eines Skills (Datenattribut oder Lade-Skript); "
                         "zweimal eingesetzt gaebe es zwei Bloecke.")
    fehler = kontrast_pruefen(skill.stilblatt, _wirksames_aussehen(html, skill))
    if fehler:
        raise SkillFehler(fehler)
    if skill.stilblatt.strip() == "":
        return html
    html = html.replace(_SZENE_ANFANG, f'{_SZENE_ANFANG}{SKILL_STIL_ATTRIBUT}="{stil_kodieren(skill)}" ')
    return html.replace(_BODY_ENDE, stil_lader() + "\n" + _BODY_ENDE)


def szene_html(szene: dict, plan: list[Schritt], marke: dict, ton_datei: str, dauer_s: float,
               skill: Skill | None, *, erklaer: dict | None = None, mund_css: str = "") -> str:
    """HTML der Szene mit dem Aussehen von ``skill`` (dem Skill, dessen Aussehen gilt, aus ``aussehen_waehlen``).

    Ohne Skill byte-gleich mit ``komposition(szene, plan, marke, ton_datei, dauer_s, erklaer=…, mund_css=…)``; mit
    einem Skill ohne Stilblatt (nur Leerraum) byte-gleich mit ``komposition`` mit ``marke_mit_skill(marke, skill)``.
    Sonst traegt ``#szene`` den kodierten Stil, und das Lade-Skript steht vor ``</body>`` (``stilblatt_einsetzen``)."""
    html = komposition(szene, plan, marke_mit_skill(marke, skill), ton_datei, dauer_s, erklaer=erklaer,
                       mund_css=mund_css)
    return stilblatt_einsetzen(html, skill)

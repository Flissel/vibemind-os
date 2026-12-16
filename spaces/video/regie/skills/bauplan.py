"""Der Bauplan eines Videos: feste Form aus Auftrag und Skill, und die Pruefung einer Szene gegen ihren Platz.

``bauplan_fuer`` ist rein: kein Modell, keine Uhr, kein Zufall, keine Eingabedatei. Derselbe Auftrag mit demselben
Skill gibt Byte fuer Byte denselben Bauplan (``bauplan_json``). Gerechnet wird nur mit ganzen Zahlen und Bruechen
(``Fraction``), nie mit Gleitkomma; gerundet wird wie ``grenzen.runden`` (0,5 nach oben), nur exakt. Listen werden
in ihrer Reihenfolge gelesen, nie Mengen durchlaufen.

Der Skill legt nur fest, welche Rollen sich wiederholen duerfen (``wiederholbar``); wie Zahl und Dauer der Szenen
der Ziel-Laenge folgen, steht hier fest. Eine geschriebene Szene, die nicht zu ihrem Platz passt, wird abgelehnt; der
Bauplan wird nie an die Szene angepasst.
"""

from __future__ import annotations

import copy
import json
import math
from fractions import Fraction

from spaces.marketing.claw.video_texte import vorlagen_folge

from .auftrag import Auftrag
from .grenzen import DAUER_MAX_S, DAUER_MIN_S, SZENEN_MAX, SZENEN_MIN, WOERTER_MAX, WOERTER_MIN
from .skill import Skill
from .stil import bauplan_pruefen, stil_pruefen

PLATZ_SCHLUESSEL = ("rolle", "bildart", "folien", "dauer_s", "woerter", "uebergang", "bewegtbild")
_HALB = Fraction(1, 2)
_ZEIGEN_MAX = 60


class BauplanFehler(ValueError):
    """Aus Auftrag und Skill entsteht kein gueltiger Bauplan; die Nachricht ist ein Satz."""


def _zeigen(wert: object) -> str:
    """Fremder Wert fuer einen Satz: als repr, gekuerzt."""
    text = repr(wert)
    return text if len(text) <= _ZEIGEN_MAX else text[:_ZEIGEN_MAX - 1] + "…"


def _runden(x: Fraction) -> int:
    """Wie ``grenzen.runden`` (0,5 nach oben), aber exakt: ohne Gleitkomma und ohne Ueberlauf."""
    return math.floor(x + _HALB)


def _ziel(auftrag: Auftrag, ziel_s: int) -> int:
    """Ziel-Laenge in Sekunden: die des Skills oder die Minuten des Auftrags."""
    minuten: object = auftrag.minuten
    if minuten is None:
        return ziel_s
    if (isinstance(minuten, bool) or not isinstance(minuten, (int, float))
            or (isinstance(minuten, float) and not math.isfinite(minuten)) or minuten <= 0):
        raise BauplanFehler(f"Die Minuten des Auftrags müssen eine endliche Zahl größer 0 sein, nicht "
                            f"{_zeigen(minuten)}.")
    return _runden(Fraction(minuten) * 60)


def _zahl_anpassen(vorlagen: list[dict], wiederholbar: list[str], ziel: int, ziel_s: int) -> list[dict]:
    """Kopien der Plaetze, auf die Szenenzahl der Ziel-Laenge gebracht, soweit ``wiederholbar`` es erlaubt."""
    plaetze = [copy.deepcopy(platz) for platz in vorlagen]
    n0 = len(vorlagen)
    n = min(SZENEN_MAX, max(SZENEN_MIN, _runden(Fraction(n0 * ziel, ziel_s))))
    wiederholt = [i for i, platz in enumerate(vorlagen) if platz["rolle"] in wiederholbar]
    if n > n0 and wiederholt:
        for k in range(n - n0):
            neu = copy.deepcopy(vorlagen[wiederholt[k % len(wiederholt)]])
            stelle = 1 + max(i for i, platz in enumerate(plaetze) if platz["rolle"] == neu["rolle"])
            nachbarn = [plaetze[i]["folien"] for i in (stelle - 1, stelle) if i < len(plaetze)]
            folien = neu["folien"]
            if folien in nachbarn:
                drehungen = (folien[r:] + folien[:r] for r in range(1, len(folien)))
                neu["folien"] = next((d for d in drehungen if d not in nachbarn), folien)
            plaetze.insert(stelle, neu)
    while len(plaetze) > n:
        rollen = [platz["rolle"] for platz in plaetze]
        weg = next((i for i in range(len(plaetze) - 1, -1, -1)
                    if rollen[i] in wiederholbar and rollen.count(rollen[i]) >= 2), None)
        if weg is None:
            break
        del plaetze[weg]
    return plaetze


def _dauern_anpassen(plaetze: list[dict], ziel: int) -> None:
    """Dauer und Wortspanne jedes Platzes im Verhaeltnis zur Ziel-Laenge; aendert nur die uebergebenen Kopien."""
    faktor = Fraction(ziel, sum(platz["dauer_s"] for platz in plaetze))
    for platz in plaetze:
        alt, woerter = platz["dauer_s"], platz["woerter"]
        neu = min(DAUER_MAX_S, max(DAUER_MIN_S, _runden(alt * faktor)))
        platz["dauer_s"] = neu
        platz["woerter"] = {"min": max(WOERTER_MIN, woerter["min"] * neu // alt),
                            "max": min(WOERTER_MAX, -(-woerter["max"] * neu // alt))}


def bauplan_fuer(auftrag: Auftrag, skill: Skill) -> dict:
    """Der Bauplan des Videos aus Auftrag und Skill. Der Skill wird nie veraendert. ``BauplanFehler`` mit einem Satz,
    wenn der Skill die Pruefung von ``stil.json`` nicht besteht, die Minuten ungueltig sind, das Format nicht passt
    oder der skalierte Bauplan die Pruefung nicht besteht."""
    fehler = stil_pruefen(skill.stil)     # auch ein von Hand gebauter oder spaeter veraenderter Skill
    if fehler:
        raise BauplanFehler(f"Der Skill {skill.name} besteht die Prüfung von stil.json nicht: {fehler[0]}")
    vorlage = skill.stil["bauplan"]
    ziel_s: int = vorlage["ziel_s"]
    ziel = _ziel(auftrag, ziel_s)
    if skill.format != auftrag.format:
        raise BauplanFehler(f"Der Skill {skill.name} ist für das Format {skill.format}, der Auftrag verlangt "
                            f"{_zeigen(auftrag.format)}.")
    wiederholbar = list(vorlage["wiederholbar"])
    skaliert = ziel != ziel_s
    if skaliert:
        plaetze = _zahl_anpassen(vorlage["szenen"], wiederholbar, ziel, ziel_s)
        _dauern_anpassen(plaetze, ziel)
    else:
        plaetze = [copy.deepcopy(platz) for platz in vorlage["szenen"]]
    szenen = [{"nr": nr, **{schluessel: platz[schluessel] for schluessel in PLATZ_SCHLUESSEL}}
              for nr, platz in enumerate(plaetze, start=1)]
    fehler = bauplan_pruefen({"ziel_s": ziel, "wiederholbar": wiederholbar, "szenen": szenen})
    if fehler:
        raise BauplanFehler(f"Der Bauplan lässt sich nicht auf {ziel} Sekunden bringen: {fehler[0]}")
    return {"skill": skill.name, "format": skill.format, "ziel_s": ziel, "skaliert": skaliert,
            "wiederholbar": wiederholbar, "szenen": szenen}


def bauplan_json(bauplan: dict) -> str:
    """Der Bauplan als JSON in fester Form: Schluessel sortiert, ohne Leerraum, Umlaute als Zeichen."""
    return json.dumps(bauplan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def szene_passt(szene: dict, platz: dict) -> list[str]:
    """Saetze zu jeder Abweichung einer geschriebenen Szene von ihrem Platz im Bauplan; leer heisst passt. Jeder Satz
    beginnt mit der Art der Abweichung (``Szene``, ``Bildart``, ``Folienfolge``, ``Wörter``, ``Übergang``). Die
    Szene ist fremde Eingabe: fehlende oder falsche Felder sind Abweichungen, nie ein Absturz."""
    if not isinstance(szene, dict):
        szene = {}
    nr = platz["nr"]
    fehler: list[str] = []
    szene_nr = szene.get("nr")
    if type(szene_nr) is not int or szene_nr != nr:
        fehler.append(f"Szene: die Nummer ist {_zeigen(szene_nr)}, der Platz im Bauplan hat die Nummer {nr}.")
    if szene.get("bildart") != platz["bildart"]:
        fehler.append(f"Bildart: {_zeigen(szene.get('bildart'))} statt {platz['bildart']} (Platz {nr}).")
    folge = vorlagen_folge(szene)
    if folge != platz["folien"]:
        gezeigt = _zeigen(", ".join(folge)) if folge else "keine"
        fehler.append(f"Folienfolge: {gezeigt} statt {', '.join(platz['folien'])} (Platz {nr}).")
    sprechtext = szene.get("sprechtext")
    anzahl = len(sprechtext.split()) if isinstance(sprechtext, str) else 0
    spanne = platz["woerter"]
    if not spanne["min"] <= anzahl <= spanne["max"]:
        fehler.append(f"Wörter: der Sprechtext hat {anzahl}, Platz {nr} verlangt {spanne['min']} bis "
                      f"{spanne['max']}.")
    if szene.get("uebergang") != platz["uebergang"]:
        fehler.append(f"Übergang: {_zeigen(szene.get('uebergang'))} statt {platz['uebergang']} (Platz {nr}).")
    return fehler

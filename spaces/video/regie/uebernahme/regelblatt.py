"""Regelblatt fuer den Skill-Entwurf (Stufe 2): was die Annahme ueber das Schema hinaus prueft.

Gebaut bei jedem Aufruf aus den Groessen der Regie (``skills.grenzen``, ``stil.REGISTER``, ``stil.ANTEIL_TOLERANZ``),
nie von Hand abgeschrieben: Aendert die Regie eine Grenze, sagt das Blatt das Neue. Die Werkbank-Groessen, die die
Regie aus dem Marketing-Bereich bezieht, kommen nur ueber die Regie; die Uebernahme importiert dort nichts.
"""
from __future__ import annotations

from spaces.video.regie.skills import grenzen as regie
from spaces.video.regie.skills import stil


def _komma(wert: float) -> str:
    return f"{wert:g}".replace(".", ",")


def regelblatt() -> str:
    """Das Regelblatt als Text, eine Regel je Zeile."""
    schriften = ", ".join(sorted(stil.REGISTER))
    dauern = range(regie.DAUER_MIN_S, regie.DAUER_MAX_S + 1)
    woerter = ", ".join(f"{d} s: {regie.woerter_fuer(d)}" for d in dauern)
    toleranz = _komma(round(regie.ZIEL_TOLERANZ * 100, 2))
    zeilen = [
        "Regelblatt der Regie (prüft die Annahme zusätzlich zum Schema):",
        f"- format ist {regie.FORMAT_STUFE_1}.",
        f"- Schriften: aussehen.schrift_anzeige.wert und aussehen.schrift_text.wert sind je genau einer dieser "
        f"Namen: {schriften}.",
        "- tempo.szene_s: min ist nicht größer als mittel, mittel nicht größer als max.",
        f"- aufbau.abschnitte.wert ist leer oder die Anteile ergeben zusammen 1 (erlaubt ± "
        f"{_komma(stil.ANTEIL_TOLERANZ)}).",
        "- Jede Rolle in bewegtbild.stellen.wert und in bauplan.wiederholbar kommt im Bauplan als Rolle einer Szene "
        "vor.",
        f"- Bauplan: {regie.SZENEN_MIN} bis {regie.SZENEN_MAX} Szenen, jede {regie.DAUER_MIN_S} bis "
        f"{regie.DAUER_MAX_S} Sekunden lang (ganze Zahl).",
        f"- Wörter je Szene: Gesprochen werden {regie.WOERTER_JE_MINUTE} Wörter je Minute. Eine Szene von d Sekunden "
        f"trägt d mal {regie.WOERTER_JE_MINUTE} durch 60 Wörter, kaufmännisch gerundet; diese Zahl liegt zwischen "
        f"woerter.min und woerter.max (beide {regie.WOERTER_MIN} bis {regie.WOERTER_MAX}, min nicht größer als max). "
        f"Je Dauer: {woerter}.",
        "- Folien je Szene: mindestens zwei verschiedene; nie genau dieselbe Folienfolge wie die Szene davor; bildart "
        "clip verlangt titel als erste Folie; ausgaenge nur als letzte Folie der letzten Szene.",
        f"- Vielfalt: über alle Szenen zusammen mindestens {regie.VIELFALT_VORLAGEN} verschiedene Folien.",
        f"- Länge: bauplan.ziel_s liegt zwischen {regie.ZIEL_MIN_S} und {regie.ZIEL_MAX_S} Sekunden; die Szenen "
        f"dauern zusammen höchstens {toleranz} % mehr oder weniger als ziel_s.",
    ]
    return "\n".join(zeilen)

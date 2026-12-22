"""Zahlen und Namen der Video-Skills.

Was die Werkbank schon festlegt (Vorlagen, Bildarten, Uebergaenge, Szenen- und Wortgrenzen), wird von dort
importiert und nie hier wiederholt; ``spaces.marketing`` ist nur Bibliothek. Die uebrigen Grenzen gelten fuer die
Skills selbst.
"""

from __future__ import annotations

import math
import re

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_texte import (
    BILDARTEN,
    SZENEN_MAX,
    SZENEN_MIN,
    UEBERGAENGE,
    VIELFALT_VORLAGEN,
    WOERTER_JE_MINUTE,
    WOERTER_MAX,
    WOERTER_MIN,
)

__all__ = [
    "ALLGEMEIN", "BILDARTEN", "DAUER_MAX_S", "DAUER_MIN_S", "FORMATE", "FORMAT_STUFE_1", "GESPERRTE_NAMEN",
    "HERKUENFTE", "KUERZEL", "KUERZEL_VORSATZ", "MANDANT", "NAME", "ROLLE", "STAENDE", "SZENEN_MAX", "SZENEN_MIN",
    "UEBERGAENGE", "VIELFALT_VORLAGEN", "VORLAGEN", "WOERTER_JE_MINUTE", "WOERTER_MAX", "WOERTER_MIN", "ZIEL_MAX_S",
    "ZIEL_MIN_S", "ZIEL_TOLERANZ", "runden", "woerter_fuer",
]

# Die Vorlagen, die ein Skill nennen darf und die die Probe misst: alle der Werkbank ohne die Vollbild-Vorlagen. Die
# sperrt die Werkbank fuer das Textmodell (nur der Betreiber setzt sie), also darf sie auch kein Skill verlangen.
VORLAGEN = tuple(v for v in video_slides.VORLAGEN if v not in video_slides.VOLLBILD_VORLAGEN)

FORMATE = ("erklaervideo", "reel", "podcast")
FORMAT_STUFE_1 = "erklaervideo"

DAUER_MIN_S = 14              # woerter_fuer(14) == WOERTER_MIN
DAUER_MAX_S = 44              # woerter_fuer(44) == WOERTER_MAX
ZIEL_MIN_S = 60
ZIEL_MAX_S = 900
ZIEL_TOLERANZ = 0.10          # Summe der Szenendauern darf so weit von ziel_s abweichen

HERKUENFTE = ("gemessen", "gesehen", "geschlossen")
STAENDE = ("entwurf", "freigegeben")     # nur Auskunft in herkunft.json; frei gibt allein das Freigabe-Register
ALLGEMEIN = "allgemein"
GESPERRTE_NAMEN = ("standard", "erklaer")   # Werte des Hauses fuer foliensatz

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
ROLLE = re.compile(r"[a-z][a-z0-9-]{1,29}")
KUERZEL = re.compile(r"(erklaer|reel|podcast)-[0-9]{3}")      # Katalog-Kuerzel, z. B. erklaer-001
KUERZEL_VORSATZ: dict[str, str] = {"erklaervideo": "erklaer", "reel": "reel", "podcast": "podcast"}  # format -> Vorsatz
# Kennung einer Marke: genau das Muster, mit dem die Annahme der Meldung eine Marke annimmt (ein Buchstabe vorn,
# hoechstens 41 Zeichen, nie Punkt oder Trenner); eine Marke, die dort nicht passt, verwirft die ganze Meldung.
MANDANT = re.compile(r"[a-z][a-z0-9_-]{0,40}")


def runden(x: float) -> int:
    """Kaufmaennisch runden (0,5 nach oben), anders als ``round`` mit Bankrundung."""
    return math.floor(x + 0.5)


def woerter_fuer(dauer_s: int) -> int:
    """Gesprochene Woerter, die in ``dauer_s`` Sekunden passen."""
    return runden(dauer_s * WOERTER_JE_MINUTE / 60)

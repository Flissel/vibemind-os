"""Bestellte Bilder des Bildfilms: Stil, Motivschluessel und Bestelltext.

Alle Bilder eines Films folgen derselben Vorlage, darum haengt der Schluessel nicht nur am Motiv wie im Folienfilm
(``mischung.bild_schluessel``), sondern auch am Stil und am Vorlagenbild. Der Bestelltext entsteht nur aus festen
Saetzen, dem Rahmen und den Verboten des Skills und dem Motiv. Rein: keine Datei, keine Uhr; ``medien`` wird hier nie
importiert, es nimmt dieses Modul.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import mischung

STIL_OHNE = "standard"                  # so heisst der Stil ohne Skill mit ``bildstil``
VORLAGE_SATZ = "Use the reference image as the exact style and the same figure."
BEZUG_SATZ = ("Edit the reference image and keep everything exactly as it is: the same framing, the same subject, the "
              "same lighting. Change only this:")
OHNE_SCHRIFT = "No text, no labels, no logos."
ROLLEN = ("vorlage", "mit_vorlage", "bezug")
PRUEFSUMME = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Stil:
    """``rahmen`` und ``verbote`` stehen im Bestelltext, ``dunkel`` stellt die Sichtpruefung ein."""

    name: str
    rahmen: str
    verbote: tuple[str, ...]
    dunkel: bool


def stil_von(vorgaben: Mapping[str, Any], rahmen_ohne: str) -> Stil:
    """Der Stil aus ``bildstil`` der Vorgaben, ohne ihn ``rahmen_ohne`` unter dem Namen ``STIL_OHNE``."""
    bildstil = vorgaben.get("bildstil")
    if bildstil is None:
        return Stil(STIL_OHNE, rahmen_ohne, (), False)
    return Stil(bildstil["name"], bildstil["bild_rahmen"], tuple(bildstil["verbote"]), bildstil["dunkel"])


def einheitlich(text: str) -> str:
    """Zwei Motive, die sich nur in Gross und Klein, Leerraum oder Schlusspunkt unterscheiden, sind eines; dieselbe
    Regel weist im Folienfilm und in ``bildfilm`` doppelte Motive ab."""
    return mischung._vergleichbar(text)


def schluessel(text: str, stilname: str, vorlage: str, dauer_s: int = 0) -> str:
    """Woran ein bestelltes Bild wiedererkannt wird. ``vorlage`` ist die Pruefsumme des Bildes, das bei der Bestellung
    mitgeht, leer ohne eines; alles andere ist ein ``ValueError``, denn ein falscher Schluessel hiesse noch einmal
    bezahlen."""
    if vorlage and PRUEFSUMME.fullmatch(vorlage) is None:
        raise ValueError("Die Vorlage ist keine Pruefsumme.")
    teile = ["bild2", einheitlich(text), stilname, vorlage, dauer_s]
    return hashlib.sha256(json.dumps(teile).encode("ascii")).hexdigest()[:16]


def auftrag(text: str, stil: Stil, rolle: str) -> str:
    """Der Bestelltext. ``vorlage``: das erste Bild des Films, ohne Vorlagenbild. ``mit_vorlage``: Das Vorlagenbild gibt
    den Stil. ``bezug``: Das Vorlagenbild bleibt, geaendert wird nur, was ``text`` sagt."""
    if rolle not in ROLLEN:
        raise ValueError("Diese Rolle gibt es nicht.")
    motiv = mischung.satzende(text)
    if rolle == "bezug":
        return f"{BEZUG_SATZ} {motiv} {OHNE_SCHRIFT}"
    verbote = f" Avoid: {'; '.join(stil.verbote)}." if stil.verbote else ""
    anfang = f"{VORLAGE_SATZ} " if rolle == "mit_vorlage" else ""
    return f"{anfang}{motiv} {stil.rahmen}{verbote} {OHNE_SCHRIFT}"

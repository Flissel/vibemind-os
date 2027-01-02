"""Songtext: aus dem Tag lesen, in Zeilen teilen, den gemessenen Woertern zuordnen.

Reine Textarbeit ohne Modell. Die Wortzeiten misst djset.dsp.woerter; hier
wird nur verglichen, was im Text steht und was gehoert wurde. Gesang wird oft
falsch verstanden, deshalb traegt jede Zeile ihre Guete (gefundene von
vorhandenen Woertern), und eine Zeile mit zu wenig Treffern bekommt gar keine
Zeit statt einer geratenen.
"""

import difflib
import json
import logging
import re
import subprocess
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from djset.render.stretch import RenderToolMissing, ffprobe_path

LOG = logging.getLogger("djset.songtext")

# Laengere Zeilen werden am Komma geteilt, damit sie im Hochformat in zwei
# Textzeilen auf den Schirm passen.
ZEILE_MAX = 44

# Ab diesem Anteil gefundener Woerter gilt eine Zeile als sicher.
SICHER_AB = 0.5

# Groessere Pausen zwischen zwei gefundenen Woertern einer Zeile heissen: eines
# davon ist ein Zufallstreffer an anderer Stelle im Song.
LUECKE_MAX_S = 5.0

_MARKE = re.compile(r"\[[^\]\n]*\]")
_APOSTROPHE = re.compile("['\u2018\u2019`\u00b4]")
_WORTTEIL = re.compile(r"[^\W_]+")


class Wortzeit(BaseModel):
    """Ein gehoertes Wort, Sekunden ab Songanfang."""

    ab: float = Field(ge=0)
    bis: float = Field(ge=0)
    wort: str = Field(min_length=1)

    @model_validator(mode="after")
    def _ende_nicht_vor_anfang(self) -> "Wortzeit":
        if self.bis < self.ab:
            raise ValueError("bis liegt vor ab")
        return self


class Textzeile(BaseModel):
    """Eine Zeile des Songtexts. ab/bis sind Anfang des ersten und Ende des
    letzten GEFUNDENEN Worts; None, wenn die Zeile unsicher ist."""

    text: str
    ab: float | None = None
    bis: float | None = None
    woerter: int  # Woerter in der Zeile
    treffer: int  # davon gehoert
    sicher: bool


def wortteile(text: str) -> list[str]:
    """Vergleichsform: klein, ohne Apostroph und Satzzeichen, am Bindestrich
    getrennt. Leer fuer reine Zeichen wie ein Notensymbol."""
    return _WORTTEIL.findall(_APOSTROPHE.sub("", text).casefold())


def textzeilen_bilden(roh: str) -> list[str]:
    """Die singbaren Zeilen eines Rohtexts. Abschnittsmarken in eckigen
    Klammern und Zeilen ohne ein einziges Wort fallen weg, jede Zeile beginnt
    gross."""
    zeilen: list[str] = []
    for zeile in roh.splitlines():
        zeile = _MARKE.sub(" ", zeile)
        zeile = zeile.replace("\u2019", "'").replace("\u2018", "'")
        zeile = re.sub(r"\s*\u2014\s*", ", ", zeile)
        zeile = " ".join(zeile.split()).lstrip(", ")
        if not wortteile(zeile):
            continue
        teile = [zeile]
        kommas = [treffer.start() for treffer in re.finditer(", ", zeile)]
        if len(zeile) > ZEILE_MAX and kommas:
            mitte = min(kommas, key=lambda stelle: abs(stelle - len(zeile) / 2))
            teile = [zeile[: mitte + 1], zeile[mitte + 2 :]]
        zeilen += [teil[0].upper() + teil[1:] for teil in teile]
    return zeilen


def _dichteste_gruppe(treffer: list[Wortzeit]) -> list[Wortzeit]:
    """Die groesste Gruppe ohne Luecke ueber LUECKE_MAX_S, bei Gleichstand die
    fruehere."""
    gruppen: list[list[Wortzeit]] = []
    for wort in treffer:
        if gruppen and wort.ab - gruppen[-1][-1].bis <= LUECKE_MAX_S:
            gruppen[-1].append(wort)
        else:
            gruppen.append([wort])
    return max(gruppen, key=len, default=[])


def zeilen_zuordnen(zeilen: list[str], gehoert: list[Wortzeit]) -> list[Textzeile]:
    """Ordnet jeder Zeile ihre gehoerten Woerter zu (difflib ueber den ganzen
    Song, die Reihenfolge bleibt also gewahrt)."""
    soll = [(nummer, teil) for nummer, z in enumerate(zeilen) for teil in wortteile(z)]
    ist = [(wort, teil) for wort in gehoert for teil in wortteile(wort.wort)]
    vergleich = difflib.SequenceMatcher(
        None, [teil for _, teil in soll], [teil for _, teil in ist], autojunk=False
    )
    treffer: list[list[Wortzeit]] = [[] for _ in zeilen]
    for block in vergleich.get_matching_blocks():
        for versatz in range(block.size):
            nummer = soll[block.a + versatz][0]
            treffer[nummer].append(ist[block.b + versatz][0])

    ergebnis: list[Textzeile] = []
    for zeile, gefunden in zip(zeilen, treffer):
        gruppe = _dichteste_gruppe(gefunden)
        anzahl = len(wortteile(zeile))
        sicher = bool(gruppe) and len(gruppe) >= SICHER_AB * anzahl
        ergebnis.append(
            Textzeile(
                text=zeile,
                ab=gruppe[0].ab if sicher else None,
                bis=max(wort.bis for wort in gruppe) if sicher else None,
                woerter=anzahl,
                treffer=len(gruppe),
                sicher=sicher,
            )
        )
    return ergebnis


def text_aus_datei(pfad: Path) -> str | None:
    """Der Songtext aus dem ersten nichtleeren Tag, dessen Name mit "lyrics"
    beginnt. None, wenn es keinen gibt - auch wenn ffprobe fehlt oder die Datei
    nicht lesen kann: der Text ist eine Zugabe, kein Grund zum Abbruch."""
    try:
        befehl = [
            ffprobe_path(),
            "-v", "error",
            "-show_entries", "format_tags:stream_tags",
            "-of", "json",
            str(pfad),
        ]
        ergebnis = subprocess.run(befehl, capture_output=True)
        daten = json.loads(ergebnis.stdout.decode("utf-8", errors="replace") or "{}")
    except (RenderToolMissing, OSError, ValueError) as fehler:
        LOG.warning("Songtext-Tag von %s nicht lesbar: %s", pfad.name, fehler)
        return None
    for teil in (daten.get("format", {}), *daten.get("streams", [])):
        for name, wert in teil.get("tags", {}).items():
            if name.lower().startswith("lyrics") and wert.strip():
                return wert
    return None

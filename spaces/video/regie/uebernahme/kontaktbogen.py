"""Kontaktboegen aus den Standbildern einer Messung (Schritt 5): je Bogen hoechstens 12 Bilder in Zeitfolge, jedes
mit Szene und Sekunde beschriftet, hoechstens 6 Boegen. Die Kacheln sind fuer Reels hochkant, fuer Erklaervideos
(Stufe 2) quer.

Die Standbilder sind fremdes Material. Gelesen wird nur, was ``messen`` in ``messung.json`` unter ``bilder`` nennt und
als echte JPEG-Datei in ``<eintrag>/bilder/`` liegt, mit gepruefter Groesse; jede andere Zeile wird uebergangen.
Der Abo-Zugang nimmt hoechstens 6 Bilder je Anfrage zu je 10 MB; ein Bogen bleibt unter ``BOGEN_MAX_BYTES``.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from spaces.video.regie.katalog.eintrag import BILDER
from spaces.video.regie.katalog.messen import BILD_MAX_BYTES

LOG = logging.getLogger("regie.uebernahme.kontaktbogen")

BOGEN_BILDER = 12
BOEGEN_MAX = 6
SPALTEN, ZEILEN = 4, 3
KACHEL_HOCH = (240, 320)              # Reels sind hochkant
KACHEL_QUER = (320, 180)              # Stufe 2: Erklaervideos im Querformat
KACHEL = KACHEL_HOCH
SCHRIFT_HOEHE = 30
BOGEN_MAX_BYTES = 2 * 1024 * 1024
BILD_MAX_SEITE = 4096
_BILD = re.compile(rf"{BILDER}/(szene-[0-9]{{3,}}-[0-9]+\.jpg)")


class KontaktbogenFehler(RuntimeError):
    """Es entsteht kein Bogen; der Text ist ein Satz ohne Pfad."""


@dataclass
class Bogen:
    datei: Path
    bilder: list[dict] = field(default_factory=list)
    beschriftungen: list[str] = field(default_factory=list)


def _zahl(wert: object) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert)


def beschriftung(szene: int, sekunde: float) -> str:
    return f"Szene {szene} · {sekunde:.1f}".replace(".", ",") + " s"


def _gueltig(eintrag: Path, zeile: object) -> tuple[dict, Path] | None:
    if not isinstance(zeile, dict):
        return None
    datei, szene, sekunde = zeile.get("datei"), zeile.get("szene"), zeile.get("sekunde")
    treffer = _BILD.fullmatch(datei) if isinstance(datei, str) else None
    if treffer is None or not isinstance(szene, int) or isinstance(szene, bool) or szene < 1:
        return None
    if not _zahl(sekunde) or sekunde < 0:
        return None
    ordner = eintrag / BILDER
    pfad = ordner / treffer.group(1)
    try:
        if (pfad.is_symlink() or not pfad.is_file() or ordner.is_symlink()
                or pfad.resolve() != ordner.resolve() / pfad.name or not 0 < pfad.stat().st_size <= BILD_MAX_BYTES):
            return None
    except (OSError, ValueError):
        return None
    return {"datei": datei, "szene": szene, "sekunde": float(sekunde)}, pfad


def _kachel(pfad: Path, groesse: tuple[int, int]) -> Image.Image | None:
    try:
        with Image.open(pfad) as bild:
            if bild.format != "JPEG" or max(bild.size) > BILD_MAX_SEITE:
                return None
            kachel = bild.convert("RGB")
        kachel.thumbnail(groesse)
        return kachel
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _schrift() -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=18)
    except (OSError, TypeError, ValueError):
        return ImageFont.load_default()


def _auswaehlen(zeilen: list, hoechstens: int) -> list:
    if len(zeilen) <= hoechstens:
        return zeilen
    schritt = (len(zeilen) - 1) / (hoechstens - 1)
    return [zeilen[round(i * schritt)] for i in range(hoechstens)]


def _speichern(bild: Image.Image, datei: Path) -> None:
    for qualitaet in (80, 60, 40):
        bild.save(datei, "JPEG", quality=qualitaet)
        if datei.stat().st_size < BOGEN_MAX_BYTES:
            return
    datei.unlink(missing_ok=True)
    raise KontaktbogenFehler("Ein Kontaktbogen wird zu groß.")


def boegen_bauen(eintrag: Path, bilder: list, ziel: Path, *,
                 kachel: tuple[int, int] = KACHEL_HOCH) -> list[Bogen]:
    """Baut ``bogen-1.jpg`` … in ``ziel`` aus den gueltigen Zeilen von ``bilder`` (Zeitfolge; sind es mehr als
    ``BOEGEN_MAX * BOGEN_BILDER``, gleichmaessig ausgewaehlt). ``kachel`` ist ``KACHEL_HOCH`` (Reel) oder
    ``KACHEL_QUER`` (Erklaervideo). Ohne gueltiges Bild ``KontaktbogenFehler``."""
    if kachel not in (KACHEL_HOCH, KACHEL_QUER):
        raise ValueError("Unbekannte Kachelgroesse.")
    eintrag, ziel = Path(eintrag), Path(ziel)
    gueltig: list[tuple[dict, Image.Image]] = []
    for zeile in bilder if isinstance(bilder, list) else []:
        geprueft = _gueltig(eintrag, zeile)
        if geprueft is None:
            continue
        bild = _kachel(geprueft[1], kachel)
        if bild is not None:
            gueltig.append((geprueft[0], bild))
    if not gueltig:
        raise KontaktbogenFehler("Es gibt kein brauchbares Standbild für einen Kontaktbogen.")
    gueltig.sort(key=lambda paar: (paar[0]["sekunde"], paar[0]["szene"], paar[0]["datei"]))
    gueltig = _auswaehlen(gueltig, BOEGEN_MAX * BOGEN_BILDER)
    ziel.mkdir(parents=True, exist_ok=True)
    schrift = _schrift()
    breite, hoehe = kachel
    boegen: list[Bogen] = []
    for nummer, start in enumerate(range(0, len(gueltig), BOGEN_BILDER), start=1):
        teil = gueltig[start:start + BOGEN_BILDER]
        zeilen = math.ceil(len(teil) / SPALTEN)
        bogen_bild = Image.new("RGB", (SPALTEN * breite, zeilen * (hoehe + SCHRIFT_HOEHE)), (24, 24, 24))
        zeichnen = ImageDraw.Draw(bogen_bild)
        bogen = Bogen(ziel / f"bogen-{nummer}.jpg")
        for i, (angaben, bild) in enumerate(teil):
            x, y = (i % SPALTEN) * breite, (i // SPALTEN) * (hoehe + SCHRIFT_HOEHE)
            bogen_bild.paste(bild, (x + (breite - bild.width) // 2, y + (hoehe - bild.height) // 2))
            text = beschriftung(angaben["szene"], angaben["sekunde"])
            zeichnen.text((x + 8, y + hoehe + 5), text, fill=(240, 240, 240), font=schrift)
            bogen.bilder.append(angaben)
            bogen.beschriftungen.append(text)
        _speichern(bogen_bild, bogen.datei)
        boegen.append(bogen)
    return boegen

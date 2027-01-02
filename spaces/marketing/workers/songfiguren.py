"""Figuren mit Klappmund und Schauplaetze der Song-Reels (02.01.2027).

Die Bilder liegen nie im Repo, sondern in einem Ordner am PC (``MARKETING_SONG_FIGUREN_ORDNER``)::

  figuren/<name>.png    die ganze Figur vor einfarbigem Gruen oder Blau, von vorn, der gemalte Mund geschlossen
  figuren/<name>.json   {"mund": [x0, y0, x1, y1], "kopf": [x0, x1], "freistellen": "gruen" oder "blau",
                         "mass"?: 0.5 bis 2, "haut"?: [x, y]}
  orte/<name>.png       Schauplatz im Hochformat (wird fuellend zugeschnitten)

Alle Angaben sind Pixel im Bild. ``mund`` umschliesst den gemalten Mund; seine Breite ist auch die Breite der
Mundhoehle. ``kopf`` ist die Breite des Kopfes; danach wird die Figur im Film skaliert, ``mass`` korrigiert das fuer
Figuren mit kleinem oder grossem Kopf. ``haut`` ist eine Stelle mit der Farbe, die den gemalten Mund ueberdeckt; ohne
Angabe gilt die mittlere Farbe rund um den Mund.

So klappt der Mund: Die Figur wird knapp ueber dem gemalten Mund geteilt, beim Singen wandert alles darueber nach oben,
und in der Luecke erscheint die Mundhoehle.

Fehlt der Ordner, eine Figur oder ein Ort, oder ist eine Datei unbrauchbar, zeichnet das Programm einen schlichten Ersatz
mit demselben Klappmund und nennt ihn in ``Buehne.hinweise``."""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from spaces.marketing.workers import song_lesen
from spaces.marketing.workers.strichfilm import B, H

ORDNER_ENV = "MARKETING_SONG_FIGUREN_ORDNER"
FARBEN = ("gruen", "blau")
UEBER_MUND = 8                          # so viele Pixel ueber dem gemalten Mund wird geteilt
OEFFNUNG = 0.07                         # groesste Oeffnung als Anteil der Kopfbreite
ORT_RAND = 1.08                         # der Schauplatz ist etwas groesser als das Bild, damit er wandern kann
KANTE_MAX = 4096                        # groessere Bilder gehoeren nicht in diesen Ordner
MUNDHOEHLE, ZUNGE, ZAEHNE = (46, 12, 14, 255), (206, 64, 78, 255), (245, 242, 232, 255)
ERSATZ_FARBEN = ((226, 122, 60), (72, 132, 206), (86, 168, 104), (196, 92, 148), (222, 176, 62), (126, 104, 190))


class FigurFehler(Exception):
    """Figur oder Ort nicht brauchbar; der Text ist kurz und nennt keinen Pfad."""


@dataclass(frozen=True)
class Angaben:
    mund: tuple[int, int, int, int]
    kopf: tuple[int, int]
    freistellen: str
    mass: float = 1.0
    haut: tuple[int, int] | None = None


def _ganze(wert, anzahl: int, feld: str) -> tuple[int, ...]:
    if (not isinstance(wert, list) or len(wert) != anzahl
            or not all(isinstance(w, int) and not isinstance(w, bool) and w >= 0 for w in wert)):
        raise FigurFehler(f'"{feld}" muss aus {anzahl} ganzen Zahlen ab 0 bestehen')
    return tuple(wert)


def angaben_lesen(pfad: Path) -> Angaben:
    try:
        d = json.loads(Path(pfad).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise FigurFehler("die Angaben fehlen") from None
    except (OSError, ValueError):
        raise FigurFehler("die Angaben sind nicht lesbar") from None
    if not isinstance(d, dict):
        raise FigurFehler("die Angaben sind kein Objekt")
    mund, kopf = _ganze(d.get("mund"), 4, "mund"), _ganze(d.get("kopf"), 2, "kopf")
    if mund[0] >= mund[2] or mund[1] >= mund[3] or kopf[0] >= kopf[1]:
        raise FigurFehler('"mund" oder "kopf" ist leer')
    if d.get("freistellen") not in FARBEN:
        raise FigurFehler('"freistellen" muss gruen oder blau sein')
    mass = d.get("mass", 1.0)
    if not isinstance(mass, (int, float)) or isinstance(mass, bool) or not 0.5 <= mass <= 2:
        raise FigurFehler('"mass" muss von 0,5 bis 2 gehen')
    haut = _ganze(d["haut"], 2, "haut") if "haut" in d else None
    return Angaben(mund, kopf, d["freistellen"], float(mass), haut)


def freistellen(bild: Image.Image, farbe: str) -> Image.Image:
    """Den einfarbigen Hintergrund durchsichtig machen; der Farbsaum an den Raendern wird mit entfernt."""
    rgb = np.asarray(bild.convert("RGB")).astype(np.int16)
    k = 1 if farbe == "gruen" else 2
    andere = np.maximum(rgb[..., 0], rgb[..., 3 - k])
    grund = (rgb[..., k] > 70) & (rgb[..., k] > andere + 35)
    alpha = Image.fromarray(np.where(grund, 0, 255).astype(np.uint8))
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.7))
    neu = rgb.copy()
    neu[..., k] = np.minimum(rgb[..., k], andere + 8)
    aus = Image.fromarray(neu.astype(np.uint8)).convert("RGBA")
    aus.putalpha(alpha)
    return aus


class Klappfigur:
    """Eine freigestellte Figur, deren Mund aufklappt."""

    def __init__(self, bild: Image.Image, mund: tuple[int, int, int, int], kopf: tuple[int, int], mass: float = 1.0,
                 haut: tuple[int, int] | None = None):
        if mund[2] >= bild.width or mund[3] >= bild.height or kopf[1] > bild.width or mund[1] <= UEBER_MUND:
            raise FigurFehler('"mund" oder "kopf" liegt außerhalb des Bilds')
        if haut is not None and (haut[0] >= bild.width or haut[1] >= bild.height):
            raise FigurFehler('"haut" liegt außerhalb des Bilds')
        deckend = np.asarray(bild.getchannel("A")) > 200
        if not deckend.any():
            raise FigurFehler("im Bild ist keine Figur zu sehen")
        self.mund, self.mass = mund, mass
        self.kopf_breite, self.mitte_x = kopf[1] - kopf[0], (kopf[0] + kopf[1]) // 2
        self.schnitt = mund[1] - UEBER_MUND
        self.fuss_y = int(np.where(deckend.any(axis=1))[0].max())
        self.hoechstens = max(4, round(OEFFNUNG * self.kopf_breite))
        self.haut = self._hautfarbe(bild, deckend, haut)
        self.oben = bild.crop((0, 0, bild.width, self.schnitt))
        self.rest = bild.copy()
        self.rest.paste((0, 0, 0, 0), (0, 0, bild.width, self.schnitt))
        self._skaliert = lru_cache(maxsize=16)(self._skalieren)

    def _hautfarbe(self, bild: Image.Image, deckend: np.ndarray, stelle: tuple[int, int] | None) -> tuple:
        if stelle is not None:
            return bild.getpixel(stelle)[:3] + (255,)
        rgb = np.asarray(bild.convert("RGB"))
        x0, y0, x1, y1 = self.mund
        rand = [rgb[a:b, x0:x1][deckend[a:b, x0:x1]] for a, b in ((max(0, y0 - 16), max(0, y0 - 6)), (y1 + 6, y1 + 16))]
        punkte = np.concatenate(rand)
        return tuple(int(v) for v in np.median(punkte, axis=0)) + (255,) if len(punkte) else (226, 196, 168, 255)

    def zeichnen(self, auf: float, neigung: float = 0.0) -> tuple[Image.Image, int]:
        """Die Figur in Bildgroesse mit der Mundoeffnung `auf` (0 bis 1); dazu, um wie viele Pixel sie gewachsen ist."""
        px = round(min(1.0, max(0.0, auf)) * self.hoechstens)
        unten = self.rest.copy()
        if px > 0:
            d = ImageDraw.Draw(unten)
            x0, y0, x1, y1 = self.mund
            d.rectangle((x0 - 6, y0 - 5, x1 + 6, y1 + 6), fill=self.haut)
            d.rectangle((x0, self.schnitt - px - 2, x1, self.schnitt + 3), fill=MUNDHOEHLE)
            if px >= 0.35 * self.hoechstens:
                m, w = (x0 + x1) // 2, (x1 - x0) // 4
                d.ellipse((m - w, self.schnitt - int(px * 0.62), m + w, self.schnitt + 6), fill=ZUNGE)
            if px >= 0.6 * self.hoechstens:
                d.rectangle((min(x0 + 10, x1), self.schnitt - px - 2, max(x1 - 10, x0), self.schnitt - px + 6), fill=ZAEHNE)
        kopf = self.oben
        if neigung:
            kopf = kopf.rotate(neigung, resample=Image.BICUBIC, center=(self.mitte_x, kopf.height))
        ganz = Image.new("RGBA", (unten.width, unten.height + px), (0, 0, 0, 0))
        ganz.alpha_composite(unten, (0, px))
        ganz.alpha_composite(kopf, (0, 0))
        return ganz, px

    def _skalieren(self, stufe: int, neigung: float, kopfbreite: int) -> tuple[Image.Image, int, float]:
        bild, px = self.zeichnen(stufe / self.hoechstens, neigung)
        f = kopfbreite * self.mass / self.kopf_breite
        return bild.resize((max(1, round(bild.width * f)), max(1, round(bild.height * f))), Image.BILINEAR), px, f

    def setzen(self, ziel: Image.Image, kopfbreite: int, *, fuss: tuple[float, float] | None = None,
               mund: tuple[float, float] | None = None, auf: float = 0.0, neigung: float = 0.0) -> None:
        """Die Figur ins Bild malen, entweder mit den Fuessen auf `fuss` oder mit der Mundlinie auf `mund`."""
        stufe = round(min(1.0, max(0.0, auf)) * self.hoechstens)
        klein, px, f = self._skaliert(stufe, neigung if stufe else 0.0, int(kopfbreite))
        (x, y), anker = (fuss, self.fuss_y) if fuss is not None else (mund, self.schnitt)
        ziel.paste(klein, (round(x - self.mitte_x * f), round(y - (anker + px) * f)), klein)


# --- laden ------------------------------------------------------------------------------------------------------

def _bild_oeffnen(pfad: Path) -> Image.Image:
    try:
        with Image.open(pfad) as roh:
            if max(roh.size) > KANTE_MAX:
                raise FigurFehler(f"das Bild ist größer als {KANTE_MAX} Pixel")
            return roh.convert("RGB")
    except FileNotFoundError:
        raise FigurFehler("das Bild fehlt") from None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise FigurFehler("das Bild ist nicht lesbar") from None


def figur_laden(ordner: Path, name: str) -> Klappfigur:
    a = angaben_lesen(Path(ordner) / "figuren" / f"{name}.json")
    bild = freistellen(_bild_oeffnen(Path(ordner) / "figuren" / f"{name}.png"), a.freistellen)
    return Klappfigur(bild, a.mund, a.kopf, a.mass, a.haut)


def ort_laden(ordner: Path, name: str) -> Image.Image:
    return ImageOps.fit(_bild_oeffnen(Path(ordner) / "orte" / f"{name}.png"), (round(B * ORT_RAND), round(H * ORT_RAND)),
                        Image.LANCZOS)


def ersatzfigur(platz: int) -> Klappfigur:
    """Eine schlichte, selbst gezeichnete Figur; `platz` (ab 0) bestimmt ihre Farbe."""
    farbe, rand = ERSATZ_FARBEN[platz % len(ERSATZ_FARBEN)], (30, 28, 36)
    bild = Image.new("RGBA", (768, 1024), (0, 0, 0, 0))
    d = ImageDraw.Draw(bild)
    for x in (300, 468):                                                                     # Beine und Arme
        d.line((x, 880, x, 990), fill=rand, width=44)
        d.ellipse((x - 46, 964, x + 46, 1012), fill=rand)
    for seite in (-1, 1):
        d.line((384 + seite * 130, 720, 384 + seite * 236, 830), fill=rand, width=40)
    d.rounded_rectangle((234, 610, 534, 910), radius=110, fill=farbe, outline=rand, width=12)
    for x in (222, 546):                                                                     # Ohren
        d.ellipse((x - 72, 108, x + 72, 252), fill=farbe, outline=rand, width=12)
    d.ellipse((124, 140, 644, 660), fill=farbe, outline=rand, width=12)
    hell = tuple((w + 2 * 255) // 3 for w in farbe)
    d.ellipse((254, 400, 514, 628), fill=hell)
    for x in (276, 492):
        d.ellipse((x - 46, 300, x + 46, 400), fill=(255, 255, 255), outline=rand, width=8)
        d.ellipse((x - 20, 330, x + 20, 380), fill=rand)
    d.ellipse((354, 430, 414, 470), fill=rand)
    d.rounded_rectangle((324, 520, 444, 532), radius=6, fill=rand)
    return Klappfigur(bild, (324, 520, 444, 532), (124, 644))


def ersatzort() -> Image.Image:
    """Ein Platz bei Nacht: Himmel, Mond, Lichterkette, heller Boden."""
    b, h = round(B * ORT_RAND), round(H * ORT_RAND)
    oben, unten = np.array((24, 26, 62), dtype=np.float32), np.array((92, 64, 122), dtype=np.float32)
    lauf = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    bild = Image.fromarray(np.broadcast_to(oben + (unten - oben) * lauf, (h, b, 3)).astype(np.uint8).copy())
    d = ImageDraw.Draw(bild)
    d.ellipse((790, 640, 950, 800), fill=(246, 240, 214))
    for n in range(46):
        x, y = (n * 373) % b, (n * 617) % 1000
        d.ellipse((x, y, x + 5, y + 5), fill=(226, 226, 244))
    boden = h - 560
    d.rectangle((0, boden, b, h), fill=(206, 178, 134))
    d.line((0, boden, b, boden), fill=(150, 122, 92), width=10)
    kette = [(x, 720 + 150 * math.sin(math.pi * ((x / b * 2) % 1.0))) for x in range(0, b + 1, 30)]
    d.line(kette, fill=(40, 36, 50), width=6)
    for n, (x, y) in enumerate(kette[1::4]):
        d.ellipse((x - 26, y, x + 26, y + 58), fill=ERSATZ_FARBEN[n % len(ERSATZ_FARBEN)], outline=(40, 36, 50), width=5)
    return bild


@dataclass
class Buehne:
    """Alles Gezeichnete eines Reels: Figuren nach Namen, der Schauplatz und was ersetzt werden musste."""
    figuren: dict[str, Klappfigur]
    ort: Image.Image
    hinweise: list[str] = field(default_factory=list)


def ordner_aus_umgebung() -> Path | None:
    roh = os.environ.get(ORDNER_ENV, "").strip()
    return Path(roh) if roh else None


def buehne_laden(auftrag: dict, ordner: Path | None) -> Buehne:
    """Figuren und Ort eines geprueften Auftrags; was fehlt, wird durch Gezeichnetes ersetzt. Wirft nicht."""
    hinweise: list[str] = []
    da = ordner is not None and Path(ordner).is_dir()
    if not da:
        hinweise.append("Der Ordner mit den Figuren ist nicht eingerichtet; das Reel zeigt gezeichneten Ersatz.")
    figuren: dict[str, Klappfigur] = {}
    for platz, name in enumerate(song_lesen.figuren(auftrag)):
        try:
            figuren[name] = figur_laden(Path(ordner), name) if da else ersatzfigur(platz)
        except FigurFehler as e:
            hinweise.append(f'Statt der Figur "{name}" ist eine Ersatzfigur zu sehen ({e}).')
            figuren[name] = ersatzfigur(platz)
    ort, name = None, auftrag.get("schauplatz")
    if name is not None and da:
        try:
            ort = ort_laden(Path(ordner), name)
        except FigurFehler as e:
            hinweise.append(f'Statt des Schauplatzes "{name}" ist ein gezeichneter Platz zu sehen ({e}).')
    return Buehne(figuren, ort if ort is not None else ersatzort(), hinweise)

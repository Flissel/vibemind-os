"""Zeichenprogramm fuer Strichmaennchen-Reels (31.12.2026): viele ganz kurze Sketche hintereinander, hochkant.

Alles zeichnet dieses Programm selbst (PIL, numpy, ffmpeg): kein bestelltes Bild, kein Modell, kein Netz. Was es braucht:

- die Auftragsdatei (Form und Pruefung: ``strich_lesen``),
- je Rolle ihre fertigen Aufnahmen, ein Satz je WAV (``Aufnahmen``: {ROLLE: [(Satztext, Pfad), ...]}). Gesprochen wird
  hier nie; das macht ``strich_stimmen``. Beide lesen und schreiben je Rolle ``<ordner>/<ROLLE>/saetze.json``.

Der Film entsteht aus einem Zeitplan fuer das ganze Reel. Gerendert wird das ganze Reel oder einer seiner zwei Teile: die
Werkbank kennt ein Video als Folge von Szenen und fuegt sie ohne Neukodierung zusammen (``video_zusammen``). Darum
beginnt jeder Sketch auf einem Raster von einer Sechstelsekunde; dort liegen gezeichnete Bilder (12 je Sekunde) und
Filmbilder (30 je Sekunde) aufeinander, und der Schnitt zwischen den Teilen faellt in das Schwarz zwischen zwei Sketchen.
Wo geteilt wird, folgt allein aus der Auftragsdatei (``teilung``), also schon vor dem Sprechen.

Marke und Stimmen stehen nie in diesem Programm: die Marke der Schlusstafel kommt aus ``schluss.marke`` oder vom Aufrufer.

  python -m spaces.marketing.workers.strichfilm <auftrag.json>                        nur pruefen
  python -m spaces.marketing.workers.strichfilm <auftrag.json> <ton-ordner> <ziel.mp4> [Teil 1 oder 2]"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import wave
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from spaces.marketing.workers import strich_lesen

B, H = 1080, 1920
BILDER_S = 12                           # gezeichnete Bilder je Sekunde
FILM_FPS = 30                           # wie jeder Clip der Werkbank (video_rendern.FPS)
RASTER = 6                              # Schritte je Sekunde, auf denen Teile beginnen und enden (teilt 12 und 30)
RATE = 48000
S = 2                                   # gezeichnet wird doppelt so gross, dann verkleinert (glatte Striche)
PAPIER = (251, 248, 240)
TINTE = (24, 24, 28)
ROT = (212, 30, 30)
HANDY = (58, 62, 74)
HOLZ, STAHL, WIESE = (132, 92, 52), (150, 156, 168), (226, 236, 208)
BODEN_Y = 1500
MASS = 1.28                             # alle Figuren so viel groesser
TEMPO = 1.3                             # schneller gesprochen als geliefert
STRICH = 11
VORLAUF, LUECKE_SATZ, LUECKE_ZEILE = 0.3, 0.05, 0.1
HALTEN, SCHNITT, SCHLUSS_S = 0.4, 1 / 12, 3.8
SCHWEB_S = 1.1                          # so lange ist ein aufsteigendes Wort zu sehen
FILM_MAX_S = 90.0
ZEITLIMIT_S = 900
SCHRIFTEN_ENV = "WERKBANK_STRICH_SCHRIFTEN"        # Ordner mit den drei Schriften, sonst der von Windows
SCHRIFTEN_ORDNER = "C:/Windows/Fonts"
SCHRIFT, SCHRIFT_FETT, SCHRIFT_FEIN = "comicbd.ttf", "segoeuib.ttf", "segoeui.ttf"
SAETZE_DATEI = "saetze.json"

# Arme: (Oberarm, Unterarm) in Grad ab "nach unten", groesser = weiter vom Koerper weg nach oben
RUHE = (14, 8)
ARM_VORN = {"normal": RUHE, "jubel": (150, 168), "zeigen": (95, 92), "hoch": (155, 170), "handy": (35, 140),
            "selfie": (120, 128), "foto": (70, 100), "foto_runter": (45, 70), "foto_hoch": (150, 160),
            "schulter": (55, 150), "tot": (30, 20), "hacken": (120, 135)}
HACKEN_UNTEN = (72, 84)                 # beim Hacken schlaegt der Arm auf und ab
ARM_HINTEN = {"jubel": (150, 168), "schulter": (55, 150), "selfie": (150, 172), "tot": (70, 60)}
MIT_HANDY = {"handy", "selfie", "foto", "foto_runter", "foto_hoch"}

Aufnahmen = Mapping[str, Sequence[tuple[str, Path]]]


class FilmFehler(Exception):
    """Der Film liess sich nicht bauen. `grund` ist ein kurzer deutscher Satz ohne Pfade."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


# --- Zeichnen: Grundformen ------------------------------------------------------------------------------------------

_SCHRIFTEN: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def schrift(px: int, name: str = SCHRIFT) -> ImageFont.FreeTypeFont:
    if (name, px) not in _SCHRIFTEN:
        ordner = os.environ.get(SCHRIFTEN_ENV, "").strip() or SCHRIFTEN_ORDNER
        try:
            _SCHRIFTEN[name, px] = ImageFont.truetype(str(Path(ordner) / name), px * S)
        except OSError:
            raise FilmFehler(f"Die Schrift {name} fehlt auf diesem Rechner.") from None
    return _SCHRIFTEN[name, px]


def zitter(schluessel: str, takt: int, n: int, weite: float = 2.2) -> np.ndarray:
    """Der Strich lebt: alle drei Bilder liegt jeder Punkt ein kleines Stueck anders. Fuer denselben Auftrag immer
    gleich (crc32 statt hash), damit beide Teile und jeder Neubau dieselben Bilder zeigen."""
    saat = zlib.crc32(f"{schluessel}|{takt}".encode("utf-8"))
    return np.random.default_rng(saat).uniform(-weite, weite, size=(n, 2))


def linie(d: ImageDraw.ImageDraw, punkte: list, farbe=TINTE, breite: int = STRICH) -> None:
    p = [(x * S, y * S) for x, y in punkte]
    d.line(p, fill=farbe, width=breite * S, joint="curve")
    r = breite * S / 2
    for x, y in (p[0], p[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=farbe)


def kreis(d: ImageDraw.ImageDraw, mitte, r: float, fuellung=PAPIER, rand=TINTE, breite: int = STRICH) -> None:
    x, y = mitte
    d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=fuellung, outline=rand, width=breite * S)


def _passend(d: ImageDraw.ImageDraw, text: str, px: int, breite: float, name: str = SCHRIFT) -> int:
    """Groesste Schrift bis `px`, mit der die laengste Zeile in `breite` passt."""
    while px > 16 and max(d.textlength(z, font=schrift(px, name)) for z in text.split("\n")) > breite * S:
        px -= 2
    return px


def text_mitte(d: ImageDraw.ImageDraw, text: str, y: float, px: int, farbe=TINTE, rand: int = 7,
               x: float = B / 2) -> None:
    d.multiline_text((x * S, y * S), text, font=schrift(_passend(d, text, px, B - 60)), fill=farbe, anchor="ma",
                     align="center", spacing=10 * S, stroke_width=rand * S, stroke_fill=PAPIER)


def umbrechen(text: str, grenze: int) -> str:
    zeilen, lauf = [], ""
    for wort in text.split():
        if lauf and len(lauf) + 1 + len(wort) > grenze:
            zeilen.append(lauf)
            lauf = wort
        else:
            lauf = (lauf + " " + wort).strip()
    return "\n".join(zeilen + [lauf])


# --- Zeichnen: Figuren und Szenen ---------------------------------------------------------------------------------------

def waffe(d: ImageDraw.ImageDraw, ort, art: str, hand: tuple, seite: int, farbe, m: float) -> None:
    """Was eine Figur in der Hand haelt: schwert, stab oder hacke. Eigene, einfache Formen."""
    hx, hy = hand
    if art == "stab":
        linie(d, [ort(hx + seite * 8, hy + 190), ort(hx + seite * 8, hy - 330)], HOLZ, 10)
        kreis(d, ort(hx + seite * 8, hy - 352), 26 * m, farbe, TINTE, 7)
    elif art == "schwert":
        spitze = (hx + seite * 46, hy - 210)
        linie(d, [ort(hx, hy + 14), ort(*spitze)], TINTE, 17)
        linie(d, [ort(hx, hy + 14), ort(*spitze)], STAHL, 11)
        linie(d, [ort(hx - 32, hy - 24), ort(hx + 36, hy - 38)], HOLZ, 11)
    else:                                                                                   # hacke
        sx, sy = hx + seite * 30, hy - 190
        linie(d, [ort(hx, hy + 20), ort(sx, sy)], HOLZ, 10)
        kopf = [ort(sx - 62, sy + 34), ort(sx, sy - 8), ort(sx + 62, sy + 34)]
        linie(d, kopf, TINTE, 17)
        linie(d, kopf, STAHL, 11)


def figur(d: ImageDraw.ImageDraw, name: str, rolle: dict, x: float, boden_y: float, pose: str, blick: int, auf: float,
          bild_nr: int, mass: float = 1.0, dreh: float = 0.0) -> None:
    """Ein Strichmaennchen. auf = Mundoeffnung 0 bis 1, blick = -1 schaut nach links, 1 nach rechts."""
    art = rolle["art"]
    m = mass * MASS * (0.62 if art == "kind" else 1.0)
    farbe = tuple(int(w) for w in rolle["farbe"])
    tot = pose == "tot"
    if tot:
        dreh = 81.0 * blick
    z = zitter(name, bild_nr // 3, 16)
    w = math.radians(dreh)

    def ort(px: float, py: float, n: int = 0) -> tuple[float, float]:
        px, py = px * m + z[n][0], py * m + z[n][1]
        return (x + px * math.cos(w) - py * math.sin(w), boden_y + px * math.sin(w) + py * math.cos(w))

    def arm(seite: int, winkel: tuple, n: int) -> tuple[list, tuple[float, float]]:
        sy = -385.0
        a1, a2 = math.radians(winkel[0]), math.radians(winkel[1])
        ex, ey = seite * math.sin(a1) * 92, sy + math.cos(a1) * 92
        hx, hy = ex + seite * math.sin(a2) * 92, ey + math.cos(a2) * 92
        return [ort(0.0, sy, n), ort(ex, ey, n + 1), ort(hx, hy, n + 2)], (hx, hy)

    spreiz = 12 if tot else 58
    wippen = -6 if auf > 0 and (bild_nr // 2) % 2 else 0
    linie(d, [ort(-spreiz, 0, 1), ort(0, -190, 2), ort(spreiz, 0, 3)])                     # Beine
    linie(d, [ort(0, -190, 2), ort(0, -400, 4)])                                           # Koerper
    if art == "lisa":                                                                      # Rock
        d.polygon([(px * S, py * S) for px, py in (ort(0, -262, 2), ort(-74, -150, 5), ort(74, -150, 6))],
                  fill=farbe, outline=TINTE)
    if art == "arzt":                                                                      # Kreuz auf der Brust
        linie(d, [ort(blick * 34 - 20, -318), ort(blick * 34 + 20, -318)], ROT, 9)
        linie(d, [ort(blick * 34, -338), ort(blick * 34, -298)], ROT, 9)
    hut, in_der_hand = None if tot else rolle.get("hut"), rolle.get("waffe")
    winkel_vorn = ARM_VORN.get(pose, RUHE)
    if pose == "hacken" and (bild_nr // 3) % 2 == 0:
        winkel_vorn = HACKEN_UNTEN
    hinten, hand_hinten = arm(-blick, ARM_HINTEN.get(pose, RUHE), 7)
    vorn, hand = arm(blick, winkel_vorn, 10)
    linie(d, hinten)
    if in_der_hand and pose != "hacken":
        waffe(d, ort, in_der_hand, hand_hinten, -blick, farbe, m)
    kopf = ort(0, -474 + wippen, 13)
    r = 78 * m
    if art == "lisa":                                                                      # Zopf
        linie(d, [ort(-blick * 58, -520 + wippen), ort(-blick * 122, -486 + wippen),
                  ort(-blick * 108, -410 + wippen)], farbe, 13)
    kreis(d, kopf, r)
    if hut == "helm":                                                                      # Helm mit Busch
        kx, ky = kopf
        d.pieslice(((kx - r - 7) * S, (ky - r - 9) * S, (kx + r + 7) * S, (ky + r) * S), 180, 360, fill=(170, 176, 188),
                   outline=TINTE, width=8 * S)
        linie(d, [ort(0, -560 + wippen), ort(-blick * 26, -606 + wippen)], ROT, 14)
    if hut == "spitzhut":                                                                  # Zauberhut
        ecken = [ort(-88, -524 + wippen), ort(88, -524 + wippen), ort(-blick * 24, -630 + wippen)]
        d.polygon([(px * S, py * S) for px, py in ecken], fill=farbe)
        linie(d, ecken + [ecken[0]], TINTE, 8)
        linie(d, [ort(-116, -522 + wippen), ort(116, -522 + wippen)], TINTE, 12)
    if art == "tim" and not hut:                                                                       # drei Haare
        for k in (-1, 0, 1):
            linie(d, [ort(k * 22, -548 + wippen), ort(k * 40, -592 + wippen)], TINTE, 8)
    if art == "uwe" and not hut:                                                           # Muetze mit Schirm
        kx, ky = kopf
        d.pieslice(((kx - r) * S, (ky - r) * S, (kx + r) * S, (ky + r) * S), 200, 340, fill=farbe, outline=TINTE,
                   width=8 * S)
        linie(d, [ort(blick * 40, -516 + wippen), ort(blick * 128, -506 + wippen)], farbe, 13)
    if art == "arzt":                                                                      # Stirnspiegel
        linie(d, [ort(-70, -508 + wippen), ort(70, -508 + wippen)], farbe, 8)
        kreis(d, ort(blick * 30, -520 + wippen), 20 * m, (232, 240, 246), farbe, 7)
    if art == "kind":                                                                      # eine Locke
        linie(d, [ort(0, -552 + wippen), ort(18, -590 + wippen), ort(-6, -604 + wippen)], farbe, 8)
    # Gesicht
    runter = 12 if pose in ("handy", "foto_runter") else (-10 if pose in ("hoch", "foto_hoch") else 0)
    weit = 15 if art == "erster" else 11
    for seite in (-1, 1):
        ax, ay = blick * 16 + seite * 27, -486 + wippen + runter
        if tot:
            linie(d, [ort(ax - 11, ay - 11), ort(ax + 11, ay + 11)], TINTE, 6)
            linie(d, [ort(ax - 11, ay + 11), ort(ax + 11, ay - 11)], TINTE, 6)
        elif (bild_nr + len(name) * 7) % 41 == 0:
            linie(d, [ort(ax - 10, ay), ort(ax + 10, ay)], TINTE, 6)                        # Zwinkern
        else:
            kreis(d, ort(ax, ay), weit * m, TINTE, TINTE, 1)
    mx, my = blick * 12, -440 + wippen + runter * 0.5
    if auf > 0.05 and not tot:
        hoehe = (8 + 30 * auf) * m
        cx, cy = ort(mx, my)
        d.ellipse(((cx - 24 * m) * S, (cy - hoehe) * S, (cx + 24 * m) * S, (cy + hoehe) * S), fill=(120, 20, 30),
                  outline=TINTE, width=6 * S)
    else:
        linie(d, [ort(mx - 17, my), ort(mx + 17, my + (6 if tot else 0))], TINTE, 7)
    linie(d, vorn)
    if in_der_hand and pose == "hacken":
        waffe(d, ort, in_der_hand, hand, blick, farbe, m)
    if pose in MIT_HANDY:                                                                  # das Handy in der Hand
        hx, hy = ort(hand[0], hand[1] - 20, 12)
        bw, bh = (40, 24) if pose == "foto_hoch" and art == "uwe" else (24, 40)            # einer filmt immer quer
        d.rounded_rectangle(((hx - bw * m) * S, (hy - bh * m) * S, (hx + bw * m) * S, (hy + bh * m) * S),
                            radius=int(8 * S * m), fill=HANDY, outline=TINTE, width=6 * S)


def boden(d: ImageDraw.ImageDraw, bild_nr: int, krater: bool = False) -> None:
    z = zitter("boden", bild_nr // 3, 14, 3.0)
    punkte = [(-20 + n * 100 + z[n][0], BODEN_Y + z[n][1]) for n in range(13)]
    if krater:
        for n, tief in ((4, 60), (5, 150), (6, 150), (7, 60)):
            punkte[n] = (punkte[n][0], BODEN_Y + tief)
    linie(d, punkte, TINTE, 9)


def tisch(d: ImageDraw.ImageDraw, bild_nr: int) -> None:
    oben = BODEN_Y - 262
    linie(d, [(420, oben), (720, oben)], TINTE, 12)
    linie(d, [(456, oben), (446, BODEN_Y)], TINTE, 9)
    linie(d, [(684, oben), (694, BODEN_Y)], TINTE, 9)
    d.ellipse((510 * S, (oben - 34) * S, 630 * S, (oben - 2) * S), fill=PAPIER, outline=TINTE, width=8 * S)
    d.ellipse((540 * S, (oben - 66) * S, 600 * S, (oben - 20) * S), fill=(232, 164, 60), outline=TINTE, width=7 * S)
    versatz = 8 if (bild_nr // 3) % 2 else -8
    for k in (-1, 1):                                                                      # Dampf
        x = 570 + k * 16
        linie(d, [(x, oben - 84), (x + versatz, oben - 112), (x - versatz, oben - 140)], (150, 150, 156), 6)


def grab(d: ImageDraw.ImageDraw) -> None:
    """Ein Grabstein mit einem Handy darauf statt eines Namens."""
    d.rounded_rectangle((430 * S, (BODEN_Y - 330) * S, 650 * S, (BODEN_Y + 4) * S), radius=100 * S,
                        fill=(214, 212, 206), outline=TINTE, width=10 * S)
    d.rounded_rectangle((506 * S, (BODEN_Y - 250) * S, 574 * S, (BODEN_Y - 130) * S), radius=12 * S, fill=HANDY,
                        outline=TINTE, width=6 * S)
    for k in (-1, 1):                                                                      # zwei Blumen
        fx = 540 + k * 150
        linie(d, [(fx, BODEN_Y), (fx + k * 6, BODEN_Y - 70)], (40, 130, 70), 7)
        kreis(d, (fx + k * 6, BODEN_Y - 84), 17, (236, 190, 40), TINTE, 5)


def spielfeld(d: ImageDraw.ImageDraw) -> None:
    """Blasse Kulisse fuer Sketche im Online-Spiel: Huegel, eine kleine Burg, Wiese unter der Bodenlinie."""
    huegel, stein, rand = (212, 226, 192), (224, 220, 212), (190, 186, 178)
    for links, hoehe, rechts in ((-360, 250, 420), (640, 190, 1460), (200, 330, 880)):
        d.ellipse((links * S, (BODEN_Y - hoehe) * S, rechts * S, (BODEN_Y + hoehe) * S), fill=huegel)
    o = BODEN_Y - 330
    for links, hoch in ((462, 150), (584, 150), (500, 96)):              # zwei Tuerme, ein Mittelbau
        breit = 34 if hoch == 150 else 80
        d.rectangle((links * S, (o - hoch) * S, (links + breit) * S, (o + 10) * S), fill=stein, outline=rand,
                    width=4 * S)
    d.polygon([(479 * S, (o - 150) * S), (479 * S, (o - 214) * S), (520 * S, (o - 196) * S), (479 * S, (o - 180) * S)],
              fill=(226, 150, 150))
    d.rectangle((0, BODEN_Y * S, B * S, H * S), fill=WIESE)


def mine(d: ImageDraw.ImageDraw, bild_nr: int) -> None:
    fels = [(800, BODEN_Y + 4), (836, BODEN_Y - 400), (910, BODEN_Y - 610), (1010, BODEN_Y - 720),
            (B + 30, BODEN_Y - 760), (B + 30, BODEN_Y + 4)]
    d.polygon([(px * S, py * S) for px, py in fels], fill=(160, 154, 148))
    linie(d, fels[:-1], TINTE, 9)
    for n, (gx, gy) in enumerate(((900, 190), (985, 400), (935, 520), (1030, 150), (880, 340), (1040, 600))):
        blink = 4 if (bild_nr // 4 + n) % 3 == 0 else 0
        kreis(d, (gx, BODEN_Y - gy), 20 + blink, (240, 196, 50), TINTE, 5)


def arena(d: ImageDraw.ImageDraw, bild_nr: int) -> None:
    zaun = BODEN_Y - 205
    for n in range(13):                                                                     # Zuschauer hinter dem Zaun
        zx, zy = 20 + n * 88, zaun - 36 + (7 if (bild_nr // 4 + n) % 2 else -7)
        kreis(d, (zx, zy), 31, (238, 234, 226), (150, 150, 156), 6)
        for k in (-1, 1):
            kreis(d, (zx + k * 11, zy - 4), 4, (110, 110, 118), (110, 110, 118), 1)
    for y in (zaun, zaun + 96):
        linie(d, [(-20, y), (B + 20, y)], HOLZ, 13)
    for n in range(7):
        linie(d, [(30 + n * 170, zaun - 14), (30 + n * 170, BODEN_Y)], HOLZ, 11)
    x, weh = 64, 12 if (bild_nr // 3) % 2 else 0                                           # eine Fahne am Rand
    linie(d, [(x, BODEN_Y), (x, BODEN_Y - 740)], HOLZ, 10)
    d.polygon([(x * S, (BODEN_Y - 740) * S), ((x + 130) * S, (BODEN_Y - 700 + weh) * S), (x * S, (BODEN_Y - 650) * S)],
              fill=ROT, outline=TINTE)


def namensschild(d: ImageDraw.ImageDraw, text: str, x: float, oben: float, leben: float) -> None:
    """Name und Lebensbalken ueber dem Kopf, wie man es aus Online-Rollenspielen kennt."""
    f = schrift(_passend(d, text, 30, 300, SCHRIFT_FETT), SCHRIFT_FETT)
    d.text((x * S, (oben - 46) * S), text, font=f, fill=(34, 120, 62), anchor="mm", stroke_width=5 * S,
           stroke_fill=PAPIER)
    links = x - 82
    d.rectangle((links * S, (oben - 24) * S, (links + 164) * S, (oben - 4) * S), fill=(70, 70, 78), outline=TINTE,
                width=4 * S)
    voll = max(0.0, min(1.0, leben))
    if voll > 0:
        d.rectangle(((links + 5) * S, (oben - 19) * S, (links + 5 + max(9, 154 * voll)) * S, (oben - 9) * S),
                    fill=(52, 170, 84) if voll > 0.3 else ROT)


def leiste(d: ImageDraw.ImageDraw) -> None:
    """Die Knopfleiste am unteren Rand mit einem Erfahrungsbalken darueber."""
    n, k, luecke, oben = 8, 78, 10, 1742
    links = (B - (n * k + (n - 1) * luecke)) / 2
    d.rectangle((links * S, (oben - 24) * S, (B - links) * S, (oben - 10) * S), fill=(70, 70, 78), outline=TINTE,
                width=3 * S)
    d.rectangle(((links + 3) * S, (oben - 21) * S, (links + (B - 2 * links) * 0.62) * S, (oben - 13) * S),
                fill=(136, 84, 190))
    f = schrift(20, SCHRIFT_FETT)
    farben = (ROT, (30, 84, 176), (240, 196, 50), (52, 170, 84), (196, 40, 124), (222, 112, 20),
              STAHL, (136, 84, 190))
    for i in range(n):
        x = links + i * (k + luecke)
        d.rounded_rectangle((x * S, oben * S, (x + k) * S, (oben + k) * S), radius=10 * S, fill=HANDY, outline=TINTE,
                            width=5 * S)
        kreis(d, (x + k / 2, oben + k / 2 + 4), 19, farben[i], TINTE, 4)
        d.text(((x + 8) * S, (oben + 4) * S), str(i + 1), font=f, fill=(230, 230, 236))


def chatfenster(d: ImageDraw.ImageDraw, zeilen: list) -> None:
    """Die letzten vier Zeilen des Chats; [Gilde] gruen, [System] orange."""
    for n, z in enumerate(zeilen[-4:]):
        farbe = (34, 120, 62) if z.startswith("[Gilde]") else (176, 104, 10) if z.startswith("[System]") else (84, 84, 92)
        f = schrift(_passend(d, z, 34, B - 120, SCHRIFT_FEIN), SCHRIFT_FEIN)
        d.text((60 * S, (1548 + n * 40) * S), z, font=f, fill=farbe, stroke_width=4 * S, stroke_fill=WIESE)


def schweben(d: ImageDraw.ImageDraw, wort: str, x: float, seit: float, eng: bool) -> None:
    """Ein Wort oder eine Zahl steigt neben der Figur auf, zur Mitte hin; mit Minus davor in Rot."""
    zur_mitte = 1 if x < B / 2 else -1
    text_mitte(d, wort, BODEN_Y - 500 - 170 * min(1.0, seit / 0.7), 52 if eng or len(wort) > 6 else 64,
               ROT if wort.startswith(("-", "\u2212")) else (196, 132, 8), 6, x + zur_mitte * (150 if eng else 205))


def meteor(d: ImageDraw.ImageDraw, anteil: float, bild_nr: int) -> None:
    a = min(1.0, max(0.0, anteil))
    x, y, r = 1150 - 380 * a, 140 + 640 * a, 40 + 200 * a
    flacker = 18 if (bild_nr // 2) % 2 else 0
    for k, farbe in ((1.0, (236, 96, 30)), (0.6, (250, 190, 50))):                         # Schweif
        weit = r * 2.6 + flacker
        d.polygon([((x - r * 0.7) * S, (y - r * 0.7) * S), ((x + r * 0.9) * S, (y + r * 0.2) * S),
                   ((x + weit * k + r) * S, (y - weit * k - r) * S)], fill=farbe)
    kreis(d, (x, y), r, (126, 116, 108), TINTE, 10)
    for kx, ky, kr in ((-0.3, -0.2, 0.22), (0.35, 0.25, 0.16), (-0.1, 0.45, 0.12)):
        kreis(d, (x + kx * r, y + ky * r), kr * r, (100, 92, 86), TINTE, 6)


def rauch(d: ImageDraw.ImageDraw, bild_nr: int) -> None:
    for n in range(5):
        hoch = (bild_nr * 9 + n * 53) % 260
        seite = 14 if (bild_nr // 3 + n) % 2 else -14
        kreis(d, (430 + n * 55 + seite, BODEN_Y - 40 - hoch), 30 + n * 6 + hoch * 0.12, (224, 222, 216),
              (150, 150, 156), 6)


def kopfzeile(d: ImageDraw.ImageDraw, titel: str) -> None:
    f = schrift(_passend(d, titel, 30, 640, SCHRIFT_FETT), SCHRIFT_FETT)
    breite = d.textlength(titel, font=f)
    d.rectangle((54 * S, 216 * S, 54 * S + breite + 28 * S, 264 * S), fill=(208, 26, 26))
    d.text((68 * S, 240 * S), titel, font=f, fill=(255, 255, 255), anchor="lm")
    d.text(((B - 152) * S, 240 * S), "KI-generiert", font=schrift(30, SCHRIFT_FEIN), fill=(150, 150, 156), anchor="rm")


# --- Ton --------------------------------------------------------------------------------------------------------------

def klang(art: str) -> np.ndarray:
    if art == "plopp":
        t = np.arange(int(0.11 * RATE)) / RATE
        return (0.3 * np.sin(2 * np.pi * (320 * t + 2900 * t * t)) * np.exp(-t * 22)).astype(np.float32)
    if art == "klick":
        rng = np.random.default_rng(7)
        ton = np.zeros(int(0.16 * RATE), dtype=np.float32)
        n = int(0.025 * RATE)
        for a in (0.0, 0.09):
            ton[int(a * RATE):int(a * RATE) + n] = rng.uniform(-1, 1, n) * np.linspace(0.3, 0, n)
        return ton
    t = np.arange(int(1.1 * RATE)) / RATE                                                  # bumm
    krach = np.convolve(np.random.default_rng(3).uniform(-1, 1, len(t)), np.ones(60) / 60, mode="same") * 3.0
    return ((0.6 * np.sin(2 * np.pi * 52 * t) + 0.5 * krach) * np.exp(-t * 4.2)).astype(np.float32)


def satz_ton(wav: Path, halbtoene: float, tempo: float) -> np.ndarray:
    """Eine Aufnahme ohne Stille an den Raendern, um `halbtoene` verschoben, `tempo`-mal so schnell, gleich laut."""
    r = 2.0 ** (halbtoene / 12.0)
    stille = "silenceremove=start_periods=1:start_threshold=-40dB:start_silence="
    kette = (f"aresample={RATE},{stille}0.015,areverse,{stille}0.03,areverse,"
             f"asetrate={RATE * r:.0f},aresample={RATE},atempo={tempo / r:.4f}")
    try:
        lauf = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(wav), "-af", kette, "-ac", "1", "-ar", str(RATE),
                               "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise FilmFehler(f"Eine Aufnahme ließ sich nicht lesen ({type(e).__name__}).") from None
    ton = np.frombuffer(lauf.stdout[:len(lauf.stdout) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    if lauf.returncode != 0 or len(ton) < RATE // 20:
        raise FilmFehler("Eine Aufnahme ist leer oder nicht lesbar.")
    return ton * (0.11 / (float(np.sqrt(np.mean(ton ** 2))) + 1e-9))


def _eng(text: str) -> str:
    return "".join(text.split())


def zeilen_zuordnen(auftrag: dict, aufnahmen: Aufnahmen) -> list[list[tuple[str, Path]]]:
    """Je gesprochener Zeile ihre Aufnahmen. Die Saetze einer Rolle muessen, hintereinander gelesen, genau ihre Zeilen
    ergeben (ohne Leerraum verglichen); sonst FilmFehler, damit nie der falsche Satz unter einer Figur liegt."""
    offen = {wer: list(liste) for wer, liste in aufnahmen.items()}
    aus = []
    for wer, text in strich_lesen.zeilen(auftrag):
        soll, ist, stuecke = _eng(text), "", []
        while ist != soll:
            if not offen.get(wer) or not soll.startswith(ist):
                raise FilmFehler(f"Die Aufnahmen der Rolle {wer} passen nicht zu ihrem Text.")
            satz, datei = offen[wer].pop(0)
            ist += _eng(satz)
            stuecke.append((satz, Path(datei)))
        aus.append(stuecke)
    if any(offen.values()):
        raise FilmFehler("Es gibt Aufnahmen, die in keiner Zeile vorkommen.")
    return aus


def aufnahmen_schreiben(ordner: Path, saetze: Sequence[tuple[str, str]]) -> None:
    """``saetze.json`` einer Rolle: Satztext und Dateiname in Sprechreihenfolge."""
    ziel = Path(ordner) / SAETZE_DATEI
    teil = ziel.with_suffix(".teil")
    teil.write_text(json.dumps([[t, n] for t, n in saetze], ensure_ascii=False), encoding="utf-8")
    os.replace(teil, ziel)


def aufnahmen_lesen(ordner: Path) -> list[tuple[str, Path]] | None:
    """Die Aufnahmen einer Rolle aus ihrem Ordner; None, wenn sie fehlen, kaputt sind oder eine Datei fehlt."""
    ordner = Path(ordner)
    try:
        daten = json.loads((ordner / SAETZE_DATEI).read_text(encoding="utf-8"))
        aus = [(str(t), ordner / Path(str(n)).name) for t, n in daten]
    except (OSError, ValueError, TypeError):
        return None
    return aus if aus and all(p.is_file() and p.stat().st_size > 44 for _, p in aus) else None


# --- Zeitplan -----------------------------------------------------------------------------------------------------------

@dataclass
class Satz:
    ab: float
    bis: float
    ton: np.ndarray
    wer: str
    text: str


@dataclass
class Schritt:
    ab: float
    bis: float
    eintrag: dict
    saetze: range = range(0)            # Nummern in Plan.saetze


@dataclass
class Abschnitt:                        # ein Sketch
    ab: float
    bis: float
    sketch: dict
    schritte: list[Schritt] = field(default_factory=list)


@dataclass
class Plan:
    auftrag: dict
    abschnitte: list[Abschnitt]
    saetze: list[Satz]
    klaenge: list[tuple[float, str]]
    stimme_ende: float                  # hier beginnt die Schlusstafel
    gesamt: float
    grenze: float                       # hier beginnt der zweite Teil


def _raster(t: float) -> float:
    return math.ceil(t * RASTER - 1e-6) / RASTER


def teilung(auftrag: dict) -> int:
    """Mit welchem Sketch (ab 0) der zweite Teil beginnt: so, dass beide Teile etwa gleich viel Text haben."""
    laengen = [sum(len(e["text"]) for e in s["ablauf"] if "wer" in e) for s in auftrag["sketche"]]
    return min(range(1, len(laengen)), key=lambda k: (abs(sum(laengen[:k]) - sum(laengen[k:])), k))


def dialog(sketche: Sequence[dict]) -> str:
    """Der gesprochene Text mit den Namen der Rollen, so wie ihn die Pruefseite zeigt."""
    return " ".join(f'{e["wer"].capitalize()}: {e["text"].strip()}' for s in sketche for e in s["ablauf"] if "wer" in e)


def sprechtexte(auftrag: dict) -> tuple[str, str]:
    """Der Dialog beider Teile."""
    k = teilung(auftrag)
    return dialog(auftrag["sketche"][:k]), dialog(auftrag["sketche"][k:])


def planen(auftrag: dict, aufnahmen: Aufnahmen, zeichen_max: int = strich_lesen.ZEICHEN_HOECHST) -> Plan:
    """Zeitplan des ganzen Reels aus Auftrag und Aufnahmen. Prueft beides (FilmFehler)."""
    fehler = strich_lesen.pruefen(auftrag, zeichen_max)
    if fehler:
        raise FilmFehler(fehler[0])
    je_zeile = iter(zeilen_zuordnen(auftrag, aufnahmen))
    rollen, saetze, klaenge, abschnitte = auftrag["rollen"], [], [], []
    t = _raster(VORLAUF)
    for sketch in auftrag["sketche"]:
        a = Abschnitt(t, t, sketch)
        for e in sketch["ablauf"]:
            t += e.get("pause", 0.0)
            start, erster = t, len(saetze)
            if "wer" in e:
                rolle = rollen[e["wer"]]
                for text, wav in next(je_zeile):
                    ton = satz_ton(wav, rolle.get("ton", 0), TEMPO * rolle.get("tempo", 1.0))
                    saetze.append(Satz(t, t + len(ton) / RATE, ton, e["wer"], text))
                    t = saetze[-1].bis + LUECKE_SATZ
                t += LUECKE_ZEILE - LUECKE_SATZ
            else:
                t += e["stille"] if "stille" in e else e["dauer"]
            a.schritte.append(Schritt(start, t, e, range(erster, len(saetze))))
            if "sfx" in e:
                klaenge.append((start, e["sfx"]))
            if "sfx_ende" in e:
                klaenge.append((max(start, t - 0.05), e["sfx_ende"]))
        t += sketch.get("halten", HALTEN)
        a.bis = t
        abschnitte.append(a)
        t = _raster(t + SCHNITT)
    gesamt = _raster(t + SCHLUSS_S)
    if gesamt > FILM_MAX_S:
        raise FilmFehler(f"Das Reel wäre {gesamt:.0f} Sekunden lang; erlaubt sind {FILM_MAX_S:.0f}.")
    return Plan(auftrag, abschnitte, saetze, klaenge, t, gesamt, abschnitte[teilung(auftrag)].ab)


def tonspur(plan: Plan) -> np.ndarray:
    spur = np.zeros(int(round(plan.gesamt * RATE)) + 2 * RATE, dtype=np.float32)
    for ab, ton in [(s.ab, s.ton) for s in plan.saetze] + [(ab, klang(art)) for ab, art in plan.klaenge]:
        von = int(ab * RATE)
        platz = spur[von:von + len(ton)]
        platz += ton[:len(platz)]
    return np.clip(spur[:int(round(plan.gesamt * RATE))], -0.98, 0.98)


# --- Bilder ------------------------------------------------------------------------------------------------------------

def _pegel(s: Satz, jetzt: float) -> float:
    """Wie weit der Mund offen steht (0 bis 1): die Lautstaerke des Satzes in diesem Bild."""
    if not s.ab <= jetzt <= s.bis:
        return 0.0
    von = int((jetzt - s.ab) * RATE)
    stueck = s.ton[von:von + RATE // BILDER_S]
    if not len(stueck):
        return 0.0
    return min(1.0, float(np.sqrt(np.mean(stueck ** 2))) / (float(np.abs(s.ton).max()) * 0.45 + 1e-6))


def _klein(bild: Image.Image) -> Image.Image:
    return bild.resize((B, H), Image.LANCZOS)


def _schlusstafel(d: ImageDraw.ImageDraw, plan: Plan, jetzt: float, nr: int, marke: str) -> None:
    schluss, rollen = plan.auftrag["schluss"], plan.auftrag["rollen"]
    da = jetzt - plan.stimme_ende
    text_mitte(d, schluss["gross"].replace("{s}", str(round(plan.stimme_ende))), 360, 80)
    if da > 0.8:
        text_mitte(d, schluss["danach"], 600, 84, ROT)
    if da > 1.3:
        text_mitte(d, schluss["frage"], 780, 60, (70, 70, 78))
        text_mitte(d, schluss["klein"], 960, 44, (110, 110, 118))
        if marke:
            text_mitte(d, marke, 1640, 104)
    boden(d, nr)
    # am Ende steht die Hauptfigur mit dem Handy da: die Art "tim", sonst die erste Figur
    wer = next((n for n, r in rollen.items() if r["art"] == "tim"),
               next((n for n, r in rollen.items() if r["art"] != "erster"), None))
    if wer is not None:
        figur(d, wer, rollen[wer], B / 2, BODEN_Y, "handy", 1, 0.0, nr, mass=0.5)


def _untertitel(d: ImageDraw.ImageDraw, plan: Plan, nr: int, jetzt: float, auf_zettel: bool) -> None:
    s = plan.saetze[nr]
    ende = s.bis + 0.3
    if nr + 1 < len(plan.saetze):
        ende = min(ende, plan.saetze[nr + 1].ab)
    if jetzt >= ende:
        return
    worte, px = umbrechen(s.text, 16), 90
    if worte.count("\n") >= 2:           # nie drei Zeilen: kleiner und breiter
        worte, px = umbrechen(s.text, 22), 76
    if auf_zettel:                      # vor dem Meteor: ein Zettel, damit man es lesen kann
        px = _passend(d, worte, px, B - 60)
        li, ob, re, un = d.multiline_textbbox((B / 2 * S, 320 * S), worte, font=schrift(px), anchor="ma",
                                              align="center", spacing=10 * S)
        d.rounded_rectangle((li - 34 * S, ob - 26 * S, re + 34 * S, un + 30 * S), radius=30 * S, fill=PAPIER,
                            outline=TINTE, width=7 * S)
    text_mitte(d, worte, 320, px, tuple(int(w) for w in plan.auftrag["rollen"][s.wer]["farbe"]))


def _sketch_zeichnen(bild: Image.Image, plan: Plan, a: Abschnitt, nr: int, jetzt: float) -> None:
    d, rollen, sketch, titel = ImageDraw.Draw(bild), plan.auftrag["rollen"], a.sketch, plan.auftrag["titel"]
    szene = sketch.get("szene")
    posen = {wer: f.get("pose", "normal") for wer, f in sketch["figuren"].items()}
    xs = {wer: f["x"] for wer, f in sketch["figuren"].items()}
    blicke: dict[str, int] = {}
    spiel, leben, chat = sketch.get("spiel", False), dict(sketch.get("leben", {})), list(sketch.get("chat", []))
    schwebend: list[tuple[dict, float]] = []
    tafel = knall = erster = None
    nach_knall, erster_seit, satz_nr = False, 0.0, -1
    spricht = None
    knall_zeit = next((s.ab for s in a.schritte if "knall" in s.eintrag), a.bis)
    for s in a.schritte:
        if s.ab > jetzt:
            break
        e = s.eintrag
        posen.update(e.get("posen", {}))
        xs.update(e.get("x", {}))
        blicke.update(e.get("blick", {}))
        leben.update(e.get("leben", {}))
        if "chat" in e:
            chat.append(e["chat"])
        if "schweb" in e and jetzt - s.ab < SCHWEB_S:
            schwebend.append((e["schweb"], jetzt - s.ab))
        if "tafel" in e and jetzt < s.bis:
            tafel = e["tafel"]
        if "knall" in e:
            nach_knall = True
            if jetzt < s.bis:
                knall = (e["knall"], jetzt - s.ab)
        if "wer" in e:
            if rollen[e["wer"]]["art"] == "erster":
                erster, erster_seit = e["wer"], jetzt - s.ab
            if jetzt < s.bis + 0.2:
                for k in s.saetze:
                    if plan.saetze[k].ab - 0.03 <= jetzt:
                        spricht, satz_nr = e["wer"], k
    if tafel:
        text_mitte(d, tafel, 800 + (6 if (nr // 3) % 2 else -6), 104)
        kopfzeile(d, titel)
        return
    if knall:
        hell = int(knall[1] * BILDER_S) % 2 == 0
        grund, rand = ((255, 255, 255), (20, 20, 24)) if hell else ((20, 20, 24), (255, 255, 255))
        bild.paste(grund, (0, 0, B * S, H * S))
        d.multiline_text((B / 2 * S, 820 * S), knall[0], font=schrift(_passend(d, knall[0], 230, B - 80)), fill=ROT,
                         anchor="ma", stroke_width=14 * S, stroke_fill=rand)
        return
    if spiel:
        spielfeld(d)
    if szene == "arena":
        arena(d, nr)
    boden(d, nr, krater=nach_knall)
    if szene == "mine":
        mine(d, nr)
    elif szene == "tisch":
        tisch(d, nr)
    elif szene == "grab":
        grab(d)
    elif szene == "meteor" and not nach_knall:
        meteor(d, (jetzt - a.ab) / max(0.1, knall_zeit - a.ab), nr)
    if nach_knall:
        rauch(d, nr)
    auf = _pegel(plan.saetze[satz_nr], jetzt) if spricht else 0.0
    if not nach_knall:
        for wer, x in xs.items():
            andere = [v for k, v in xs.items() if k != wer]
            blick = 1 if (sum(andere) / len(andere) if andere else B) >= x else -1
            if szene == "tisch" and posen[wer] in ("foto_runter", "tot"):
                blick = 1 if x < 570 else -1
            eigen = {k: v for k, v in sketch["figuren"][wer].items() if k in ("hut", "waffe")}
            figur(d, wer, {**rollen[wer], **eigen}, x, BODEN_Y, posen[wer], int(blicke.get(wer, blick)),
                  auf if spricht == wer else 0.0, nr)
    if spiel:                           # Schilder, aufsteigende Zahlen, Leiste, Chat
        for wer, x in ({} if nach_knall else xs).items():
            hut = sketch["figuren"][wer].get("hut", rollen[wer].get("hut"))
            oben = BODEN_Y - {"spitzhut": 655, "helm": 590}.get(hut, 610) * MASS
            namensschild(d, rollen[wer].get("schild", wer.title()), x, oben, leben.get(wer, 1.0))
        for texte, seit in ([] if nach_knall else schwebend):
            for wer, wort in texte.items():
                schweben(d, wort, xs[wer], seit, len(xs) > 2)
        leiste(d)
        chatfenster(d, chat)
    if erster:                          # platzt von unten ins Bild, nach dem Knall steigt die Figur aus dem Krater
        hoch = (300, 90, -20)[min(2, int(erster_seit * BILDER_S))]
        weit = max(auf if spricht == erster else 0.0, 0.5 if erster_seit < 0.5 else 0.0)
        x, y, mass, dreh = (B / 2, BODEN_Y + 240, 1.0, 0.0) if nach_knall else (850, H + 420, 1.25, -10.0)
        figur(d, erster, rollen[erster], x, y + hoch, "jubel", -1, weit, nr, mass=mass, dreh=dreh)
    if satz_nr >= 0:
        _untertitel(d, plan, satz_nr, jetzt, szene == "meteor" and not nach_knall)
    kopfzeile(d, titel)


def bild_zeichnen(plan: Plan, nr: int, marke: str = "") -> Image.Image:
    """Das gezeichnete Bild Nummer `nr` (BILDER_S je Sekunde, ab dem Anfang des ganzen Reels)."""
    jetzt = nr / BILDER_S
    if jetzt >= plan.stimme_ende - 1e-6:
        bild = Image.new("RGB", (B * S, H * S), PAPIER)
        _schlusstafel(ImageDraw.Draw(bild), plan, jetzt, nr, plan.auftrag["schluss"].get("marke") or marke)
        return _klein(bild)
    a = next((a for a in plan.abschnitte if a.ab - 1e-6 <= jetzt < a.bis), None)
    if a is None:                       # vor dem ersten Sketch leeres Papier, dazwischen ein harter Schnitt in Schwarz
        return Image.new("RGB", (B, H), PAPIER if jetzt < plan.abschnitte[0].ab else (0, 0, 0))
    bild = Image.new("RGB", (B * S, H * S), PAPIER)
    _sketch_zeichnen(bild, plan, a, nr, jetzt)
    fertig = _klein(bild)
    seit = int((jetzt - a.ab) * BILDER_S + 1e-6)
    if seit < 2 and a is not plan.abschnitte[0]:                                           # der neue Sketch ruckt rein
        verrueckt = Image.new("RGB", (B, H), PAPIER)
        verrueckt.paste(fertig, ((26, -14)[seit], 10))
        return verrueckt
    return fertig


# --- Film --------------------------------------------------------------------------------------------------------------

def spanne(plan: Plan, teil: int | None) -> tuple[float, float]:
    """Anfang und Ende in Sekunden: das ganze Reel (None) oder Teil 1 oder 2."""
    if teil is None:
        return 0.0, plan.gesamt
    if teil not in (1, 2):
        raise FilmFehler("Ein Strich-Reel hat genau zwei Teile.")
    return (0.0, plan.grenze) if teil == 1 else (plan.grenze, plan.gesamt)


def _kodieren(ton: Path, ziel: Path, dauer: float, abblenden: bool) -> list[str]:
    """ffmpeg: Rohbilder von der Standardeingabe und die Tonspur zu einem Clip in der Form der Werkbank."""
    bild = f"fps={FILM_FPS},setsar=1" + (f",fade=t=out:st={dauer - 0.4:.3f}:d=0.4" if abblenden else "")
    return ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{B}x{H}",
            "-r", str(BILDER_S), "-i", "-", "-i", str(ton), "-map", "0:v", "-map", "1:a", "-vf", bild,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FILM_FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", str(RATE), "-ac", "2", "-movflags", "+faststart",
            "-t", f"{dauer:.4f}", str(ziel)]


def film_schreiben(bilder: Iterable[Image.Image], ton: Path, ziel: Path, dauer: float, abblenden: bool) -> None:
    """Gezeichnete Bilder (BxH, BILDER_S je Sekunde) und eine Tonspur als Clip in der Form der Werkbank schreiben. Bei
    einem Fehler von ffmpeg FilmFehler; `ziel` bleibt nie halb fertig liegen. Auch ``songfilm`` schreibt so."""
    fertig, proc = False, None
    with tempfile.TemporaryFile() as log:
        try:
            proc = subprocess.Popen(_kodieren(ton, ziel, dauer, abblenden), stdin=subprocess.PIPE,
                                    stdout=subprocess.DEVNULL, stderr=log)
            for bild in bilder:
                proc.stdin.write(bild.tobytes())
            proc.stdin.close()
            fertig = proc.wait(timeout=ZEITLIMIT_S) == 0 and ziel.is_file()
        except (OSError, subprocess.TimeoutExpired) as e:
            raise FilmFehler(f"Der Film ließ sich nicht schreiben ({type(e).__name__}).") from None
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            if not fertig:
                ziel.unlink(missing_ok=True)
    if not fertig:
        raise FilmFehler("Der Film ließ sich nicht schreiben (ffmpeg).")


def rendern(plan: Plan, ziel: Path, teil: int | None = None, marke: str = "") -> float:
    """Das Reel (oder einen Teil) als MP4 schreiben: 1080x1920, 30 Bilder je Sekunde, AAC 48 kHz Stereo. Rueckgabe: die
    Dauer in Sekunden. Bei jedem Fehler FilmFehler, und `ziel` bleibt nicht halb fertig liegen."""
    von, bis = spanne(plan, teil)
    dauer, ziel = bis - von, Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    spur = tonspur(plan)[int(round(von * RATE)):int(round(bis * RATE))]
    with tempfile.TemporaryDirectory(prefix="strich-", dir=ziel.parent, ignore_cleanup_errors=True) as ablage:
        ton = Path(ablage) / "ton.wav"
        with wave.open(str(ton), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((spur * 32767).astype(np.int16).tobytes())
        bilder = (bild_zeichnen(plan, nr, marke) for nr in range(round(von * BILDER_S), round(bis * BILDER_S)))
        film_schreiben(bilder, ton, ziel, dauer, teil in (None, 2))
    return dauer


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 3, 4):
        print(__doc__)
        return 2
    try:
        auftrag = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        fehler = strich_lesen.pruefen(auftrag)
        if fehler:
            print("\n".join(fehler))
            return 1
        print(f"Auftrag in Ordnung: {len(auftrag['sketche'])} Sketche, {strich_lesen.zeichen(auftrag)} Zeichen")
        if len(argv) > 1:
            aufnahmen = {wer: aufnahmen_lesen(Path(argv[1]) / wer) or [] for wer in strich_lesen.sprecher_texte(auftrag)}
            dauer = rendern(planen(auftrag, aufnahmen), Path(argv[2]), int(argv[3]) if len(argv) == 4 else None)
            print(f"Film fertig: {dauer:.1f} Sekunden")
    except (OSError, ValueError) as e:
        print(f"Nicht lesbar: {type(e).__name__}")
        return 1
    except FilmFehler as e:
        print(e.grund)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

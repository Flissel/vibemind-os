"""Planer und Zeichenprogramm der Song-Reels (02.01.2027): Figuren singen einen fertigen Song, hochkant.

Alles zeichnet dieses Programm selbst (PIL, numpy, ffmpeg): kein Modell, kein Netz, keine Kosten. Was es braucht:

- die Auftragsdatei (Form und Pruefung: ``song_lesen``),
- die Song-Daten des Musik-Space (``spaces/musik/docs/SONG-FUER-VIDEO.md``) als dict: Schlaege, Textzeilen, Wortzeiten,
  Pfade zu Song und getrennter Stimme. Geholt werden sie hier nie; das macht ``werkbank_song``,
- freiwillig den Ordner mit Figuren und Schauplaetzen (``songfiguren``); sonst zeichnet es einen Ersatz.

Regeln des Zeitplans (``planen``):

- Eine Szene beginnt mit ihrer Textzeile, gelegt auf den naechstgelegenen GEMESSENEN Schlag. Es gibt kein Raster.
- Eine unsichere Zeile (ohne Zeit) bekommt keinen Schnitt und keinen Text; ihre Szene beginnt mit der naechsten sicheren
  Zeile. Liegt die schon in der naechsten Szene, entfaellt die Szene (``Plan.hinweise``).
- Pausen ohne gemessene Woerter ab ZWISCHENSPIEL_AB_S zeigen das ``zwischenspiel``, wenn der Auftrag eins nennt.
- Fehlt in den Song-Daten Text, Wortzeiten oder Schlaege, entsteht nichts (FilmFehler).
- Der Song laeuft ungekuerzt. Die Schlusskarte liegt ueber seinem Ende; singt er fast bis zuletzt, steht sie danach still.

Jedes gezeichnete Bild zeigt den Zustand in der Mitte seiner Standzeit. Ein Schnitt liegt darum hoechstens ein halbes
gezeichnetes Bild (1/24 s) neben seinem Schlag.

Die Werkbank kennt ein Video als Folge von 2 bis 6 Szenen; ``Plan.teile`` sind diese Abschnitte. Sie beginnen auf demselben
Raster wie beim Strich-Reel. Am fertigen Video ersetzt die Werkbank den Ton der Teile durch den Ton aus einem Guss
(``ton_schreiben``), damit an den Nahtstellen nichts stolpert.

  python -m spaces.marketing.workers.songfilm <auftrag.json> <song.json>                          nur pruefen, Zeitplan zeigen
  python -m spaces.marketing.workers.songfilm <auftrag.json> <song.json> <ziel.mp4> [--figuren <ordner>] [--marke <Text>]

In <song.json> steht die Antwort von ``GET /songs/<id>/video``; Pfade darin duerfen relativ zu dieser Datei sein."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from spaces.marketing.workers import song_lesen, songfiguren, strichfilm
from spaces.marketing.workers.strichfilm import BILDER_S, PAPIER, RASTER, RATE, TINTE, B, FilmFehler, H, S

SONG_VERSION = 1
SONG_MAX_S = 360.0
TEIL_ZIEL_S, TEILE_MIN, TEILE_MAX = 60.0, 2, 6     # Abschnitte fuer die Werkbank (werkbank_grenzen: 2 bis 6 Szenen)
ZWISCHENSPIEL_AB_S = 6.0                           # so lange Pausen ohne Wort zeigen das Zwischenspiel
NACH_ZEILE_S, SCHLUSS_S, SCHLUSS_MIN_S = 0.7, 4.7, 3.0
TEXT_NACH_S = 0.3
AUSBLENDE_S = 1.5
LAUTHEIT = "loudnorm=I=-15:TP=-1.5:LRA=11"
ZEITLIMIT_TON_S = 300

BODEN = H - 150                                    # dort stehen die Fuesse
NEIGUNGEN = (-5.0, 3.0, 0.0, 6.0, -2.0, 4.0)       # der Kopf wackelt beim Singen in Stufen
LICHT = ((255, 90, 90), (255, 210, 80), (90, 220, 140), (90, 150, 255), (240, 120, 220))
ROT, ROSA = (230, 50, 80), (255, 120, 150)
STRAHLEN = {"saenger": ((40, 56, 92), (58, 82, 128)), "partner": ((20, 70, 64), (30, 100, 90)),
            "beide": ((110, 50, 80), (150, 72, 108)), "herz": ((96, 40, 60), (130, 58, 84)),
            "frage": ((60, 40, 96), (84, 58, 130)), "ausruf": ((120, 90, 20), (160, 124, 34))}
GAESTE_X = {1: (690,), 2: (400, 690), 3: (90, 400, 690), 4: (90, 400, 690, 990)}   # nie hinter dem Netz
_STEUERZEICHEN = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")


# --- Song-Daten ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Zeile:
    text: str
    ab: float | None                     # None: unsicher, es gibt keine Zeit
    bis: float | None

    @property
    def sicher(self) -> bool:
        return self.ab is not None


@dataclass(frozen=True)
class Song:
    sekunden: float
    datei: Path
    stimme: Path | None
    schlaege: tuple[float, ...]
    zeilen: tuple[Zeile, ...]
    worte: tuple[tuple[float, float], ...]


FEHLT = {"songtext": "der Songtext", "wortzeiten": "die Wortzeiten", "schlaege": "die Schläge"}
SATZ_SONG_KAPUTT = "Die Song-Daten aus dem Musik-Space sind nicht lesbar."


def _zahl(w) -> float:
    if not isinstance(w, (int, float)) or isinstance(w, bool) or not math.isfinite(w) or w < 0:
        raise ValueError("keine Zahl")
    return float(w)


def _aufzaehlen(teile: list[str]) -> str:
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def song_pruefen(daten: dict) -> Song:
    """Die Antwort des Musik-Space pruefen. FilmFehler, wenn etwas fehlt oder nicht lesbar ist; geraten wird nichts."""
    if not isinstance(daten, dict) or daten.get("version") != SONG_VERSION:
        raise FilmFehler(SATZ_SONG_KAPUTT)
    gemeldet = daten.get("fehlt") or []
    fehlt = [name for k, name in FEHLT.items()
             if (isinstance(gemeldet, list) and k in gemeldet)
             or daten.get("textzeilen" if k == "songtext" else k) is None]
    if fehlt:
        raise FilmFehler(f"Zu diesem Song {'fehlt' if len(fehlt) == 1 and fehlt[0].startswith('der') else 'fehlen'} "
                         f"{_aufzaehlen(fehlt)}. Trag das im Musik-Space nach oder lass ihn dort messen.")
    try:
        sekunden = _zahl(daten["sekunden"])
        schlaege = tuple(sorted({_zahl(s) for s in daten["schlaege"]}))
        worte = tuple(sorted((_zahl(w["ab"]), _zahl(w["bis"])) for w in daten["wortzeiten"]))
        zeilen = []
        davor = -math.inf
        for z in daten["textzeilen"]:
            text = " ".join(_STEUERZEICHEN.sub(" ", z["text"]).split())
            if z.get("sicher") is not True or z["ab"] is None or z["bis"] is None:
                zeilen.append(Zeile(text, None, None))
                continue
            ab = max(_zahl(z["ab"]), davor + 0.3)          # Zeilen stehen in Textfolge, auch wenn sich Zeiten beruehren
            zeilen.append(Zeile(text, ab, max(_zahl(z["bis"]), ab + 0.4)))
            davor = ab
        datei, stimme = daten["song"], daten.get("stimme")
        if not isinstance(datei, str) or not datei or not isinstance(stimme, (str, type(None))):
            raise ValueError("Pfad")
    except (KeyError, TypeError, ValueError):
        raise FilmFehler(SATZ_SONG_KAPUTT) from None
    if not 1 <= sekunden <= SONG_MAX_S:
        raise FilmFehler(f"Der Song ist {sekunden:.0f} Sekunden lang; erlaubt sind {SONG_MAX_S:.0f}.")
    if len(schlaege) < 2:
        raise FilmFehler("Im Song sind keine Schläge zu finden. Ohne Takt gibt es kein Song-Reel.")
    if not worte or not any(z.sicher for z in zeilen):
        raise FilmFehler("Im Song ist keine Textzeile sicher gemessen. Ohne Gesang gibt es kein Song-Reel.")
    return Song(sekunden, Path(datei), Path(stimme) if stimme else None, schlaege, tuple(zeilen), worte)


# --- Takt ------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Takt:
    nr: int                              # laufender Schlag, ab 0; -1 vor dem ersten
    anteil: float                        # 0 auf dem Schlag bis 1 am naechsten
    seit: float                          # Sekunden seit dem Schlag
    bis: float                           # Sekunden bis zum naechsten
    puls: float                          # 1 auf dem Schlag, klingt schnell ab


def takt(schlaege: tuple[float, ...], t: float) -> Takt:
    """Wo `t` zwischen den gemessenen Schlaegen liegt. Vor dem ersten und nach dem letzten Schlag ruht der Takt."""
    nr = bisect_right(schlaege, t) - 1
    if nr < 0:
        return Takt(-1, 0.0, math.inf, schlaege[0] - t, 0.0)
    seit = t - schlaege[nr]
    puls = math.exp(-seit / 0.16)
    if nr + 1 == len(schlaege):
        return Takt(nr, 0.0, seit, math.inf, puls)
    dauer = schlaege[nr + 1] - schlaege[nr]
    return Takt(nr, seit / dauer, seit, dauer - seit, puls)


def auf_schlag(schlaege: tuple[float, ...], t: float) -> float:
    """Die gemessene Schlagzeit, die `t` am naechsten liegt."""
    i = bisect_right(schlaege, t)
    return min(schlaege[max(0, i - 1):i + 1], key=lambda s: abs(s - t))


def _schlag_ab(schlaege: tuple[float, ...], t: float) -> float | None:
    """Der erste gemessene Schlag ab `t`."""
    return next((s for s in schlaege if s >= t), None)


# --- Zeitplan --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Szene:
    ab: float
    bis: float
    angabe: dict                         # art, wer?, zeichen?
    was: str                             # vorspiel, szene, zwischenspiel


@dataclass(frozen=True)
class Teil:
    ab: float
    bis: float
    zeilen: range


@dataclass
class Plan:
    auftrag: dict
    song: Song
    szenen: list[Szene]
    teile: list[Teil]
    schluss_ab: float
    gesamt: float
    hinweise: list[str] = field(default_factory=list)


def _raster(t: float) -> float:
    return math.ceil(t * RASTER - 1e-6) / RASTER


def _ruhe(song: Song, ab: float, bis: float) -> tuple[float, float]:
    """Die laengste Strecke ohne gemessenes Wort zwischen `ab` und `bis`."""
    beste, lauf = (ab, ab), ab
    for a, b in [w for w in song.worte if w[1] > ab and w[0] < bis] + [(bis, bis)]:
        if a - lauf > beste[1] - beste[0]:
            beste = (lauf, a)
        lauf = max(lauf, b)
    return beste


def _einsaetze(auftrag: dict, song: Song, hinweise: list[str]) -> dict[int, dict]:
    """Je sicherer Zeile, mit der eine Szene beginnt, die Angaben der Szene."""
    szenen, aus = auftrag["szenen"], {}
    if szenen[-1]["ab_zeile"] >= len(song.zeilen):
        raise FilmFehler(f"Der Auftrag nennt Zeile {szenen[-1]['ab_zeile']}; der Song hat nur die Zeilen 0 bis "
                         f"{len(song.zeilen) - 1}.")
    enden = [s["ab_zeile"] for s in szenen[1:]] + [len(song.zeilen)]
    for nr, (s, ende) in enumerate(zip(szenen, enden), start=1):
        erste = next((i for i in range(s["ab_zeile"], ende) if song.zeilen[i].sicher), None)
        if erste is None:
            hinweise.append(f"Szene {nr} entfällt: Keine ihrer Textzeilen ist sicher gemessen.")
        else:
            aus[erste] = s
    return aus


def _teile(song: Song, gesamt: float, schluss_ab: float) -> list[Teil]:
    """Das Reel in 2 bis 6 etwa gleich lange Teile, jeder ab einer sicheren Zeile."""
    grenzen = [(i, round(auf_schlag(song.schlaege, z.ab) * RASTER) / RASTER)
               for i, z in enumerate(song.zeilen) if z.sicher][1:]
    grenzen = [(i, t) for i, t in grenzen if 0 < t < schluss_ab]
    anzahl = min(TEILE_MAX, max(TEILE_MIN, math.ceil(gesamt / TEIL_ZIEL_S)))
    gewaehlt: list[tuple[int, float]] = [(0, 0.0)]
    for k in range(1, anzahl):
        frei = [g for g in grenzen if g[1] > gewaehlt[-1][1]]
        if frei:
            gewaehlt.append(min(frei, key=lambda g: abs(g[1] - gesamt * k / anzahl)))
    if len(gewaehlt) < TEILE_MIN:
        raise FilmFehler("Im Song sind zu wenige Textzeilen sicher gemessen; es braucht mindestens zwei.")
    gewaehlt.append((len(song.zeilen), gesamt))
    return [Teil(t, t2, range(i, i2)) for (i, t), (i2, t2) in zip(gewaehlt, gewaehlt[1:])]


def planen(auftrag: dict, song_daten: dict) -> Plan:
    """Zeitplan des ganzen Reels. Prueft Auftrag und Song-Daten (FilmFehler); liest keine Tondatei."""
    fehler = song_lesen.pruefen(auftrag)
    if fehler:
        raise FilmFehler(fehler[0])
    song, hinweise = song_pruefen(song_daten), []
    einsaetze = _einsaetze(auftrag, song, hinweise)
    sicher = [i for i, z in enumerate(song.zeilen) if z.sicher]
    gesungen_bis = song.zeilen[sicher[-1]].bis
    if sicher[-1] + 1 < len(song.zeilen):              # danach singt noch wer, nur ohne sichere Zeile: Woerter zaehlen
        gesungen_bis = max(gesungen_bis, song.worte[-1][1])
    frueh = max(min(gesungen_bis, song.sekunden) + NACH_ZEILE_S, song.sekunden - SCHLUSS_S)
    schluss_ab = _schlag_ab(song.schlaege, frueh)
    if schluss_ab is None or schluss_ab > frueh + 1.2:                         # am Ende wird kein Takt mehr gemessen
        schluss_ab = frueh
    gesamt = _raster(max(song.sekunden, schluss_ab + SCHLUSS_MIN_S))

    erste = auftrag["szenen"][0]
    marken: list[tuple[float, dict, str]] = [(0.0, auftrag.get("vorspiel") or erste, "vorspiel")]
    laufend, zwischen = erste, auftrag.get("zwischenspiel")
    for i, naechste in zip(sicher, [*sicher[1:], None]):
        ab = auf_schlag(song.schlaege, song.zeilen[i].ab)
        if i in einsaetze:
            laufend = einsaetze[i]
        if i in einsaetze or marken[-1][2] != "szene":                         # neue Szene, oder zurueck aus einer Pause
            marken.append((ab, laufend, "szene"))
        if zwischen is None:
            continue
        ende = schluss_ab if naechste is None else song.zeilen[naechste].ab
        von, bis = _ruhe(song, song.zeilen[i].bis, ende)
        start = _schlag_ab(song.schlaege, von + 0.5)
        if bis - von >= ZWISCHENSPIEL_AB_S and start is not None and start < bis - 1.0:
            marken.append((start, zwischen, "zwischenspiel"))
    szenen: list[Szene] = []
    marken = [m for m in marken if m[0] < schluss_ab]
    for (ab, angabe, was), bis in zip(marken, [m[0] for m in marken[1:]] + [schluss_ab]):
        if bis > ab:                                                           # zwei Einsaetze auf einem Schlag: der letzte
            szenen.append(Szene(ab, bis, angabe, was))
    return Plan(auftrag, song, szenen, _teile(song, gesamt, schluss_ab), schluss_ab, gesamt, hinweise)


def sprechtexte(plan: Plan) -> list[str]:
    """Der gesungene Text je Teil, auch die unsicheren Zeilen."""
    return [" ".join(plan.song.zeilen[i].text for i in t.zeilen) for t in plan.teile]


def zeit(nr: int) -> float:
    """Der Zeitpunkt, den Bild `nr` zeigt: die Mitte seiner Standzeit."""
    return (nr + 0.5) / BILDER_S


def szene_bei(plan: Plan, t: float) -> Szene | None:
    """Die laufende Szene, None ab der Schlusskarte."""
    return next((s for s in reversed(plan.szenen) if s.ab <= t < s.bis), None)


def text_bei(plan: Plan, t: float) -> str:
    """Die sichere Textzeile, die gerade gesungen wird, sonst ""."""
    offen = [z for z in plan.song.zeilen if z.sicher and z.ab <= t]
    return offen[-1].text if offen and t <= offen[-1].bis + TEXT_NACH_S and t < plan.schluss_ab else ""


# --- Ton ------------------------------------------------------------------------------------------------------------

def _ffmpeg(args: list[str], satz: str) -> bytes:
    try:
        lauf = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=ZEITLIMIT_TON_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise FilmFehler(f"{satz} ({type(e).__name__}).") from None
    if lauf.returncode != 0:
        raise FilmFehler(f"{satz}.")
    return lauf.stdout


def _tondatei(pfad: Path) -> Path:
    if not pfad.is_file():
        raise FilmFehler("Die Tondatei des Songs liegt nicht auf diesem Rechner.")
    return pfad


def ton_lesen(pfad: Path) -> np.ndarray:
    """Eine Tondatei als Mono-Spur mit RATE, -1 bis 1."""
    roh = _ffmpeg(["-i", str(_tondatei(pfad)), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                  "Der Song ließ sich nicht lesen")
    return np.frombuffer(roh[:len(roh) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0


def ton_schreiben(plan: Plan, ziel: Path, ab: float = 0.0, bis: float | None = None, quelle: Path | None = None) -> Path:
    """Der Ton des Reels als WAV: der ganze Song in seinem Tempo, auf -15 LUFS, am Ende ausgeblendet, danach Stille bis
    zum letzten Bild. Mit `quelle` (eine so geschriebene Datei) nur der Ausschnitt von `ab` bis `bis` daraus."""
    bis = plan.gesamt if bis is None else bis
    form = ["-ac", "2", "-ar", str(RATE), "-c:a", "pcm_s16le", str(ziel)]
    if quelle is not None:
        kette = f"atrim=start_sample={round(ab * RATE)}:end_sample={round(bis * RATE)},asetpts=PTS-STARTPTS"
        _ffmpeg(["-i", str(quelle), "-af", kette, *form], "Der Ton ließ sich nicht schneiden")
        return ziel
    ende = plan.song.sekunden
    kette = (f"{LAUTHEIT},aresample={RATE},afade=t=out:st={max(0.0, ende - AUSBLENDE_S):.3f}:d={AUSBLENDE_S},"
             f"apad=whole_len={round(plan.gesamt * RATE)},atrim=end_sample={round(plan.gesamt * RATE)}")
    _ffmpeg(["-i", str(_tondatei(plan.song.datei)), "-vn", "-af", kette, *form], "Der Ton des Songs ließ sich nicht schreiben")
    return ziel


def im_wort(song: Song, t: float) -> bool:
    i = bisect_right(song.worte, (t, math.inf))
    return any(b >= t for _, b in song.worte[max(0, i - 8):i])


def mund_kurve(plan: Plan, ton: np.ndarray) -> list[float]:
    """Mundoeffnung (0 bis 1) je gezeichnetem Bild: offen nur in gemessenen Wortzeiten, so weit wie die Stimme laut ist
    (300 bis 3400 Hz, verglichen mit den anderthalb Sekunden davor und danach)."""
    bilder, n = round(plan.gesamt * BILDER_S), 4096
    fenster, band = np.hanning(n), slice(round(300 * n / RATE), round(3400 * n / RATE))
    staerke = np.zeros(bilder, dtype=np.float32)
    for i in range(bilder):
        mitte = round(zeit(i) * RATE)
        stueck = ton[max(0, mitte - n // 2):mitte + n // 2]
        if len(stueck) == n:
            staerke[i] = float(np.sqrt(np.sum(np.abs(np.fft.rfft(stueck * fenster))[band] ** 2)))
    weit = round(1.5 * BILDER_S)
    kurve = [0.0] * bilder
    for i in range(bilder):
        if zeit(i) >= plan.schluss_ab or not im_wort(plan.song, zeit(i)):
            continue
        pegel = min(1.0, float(staerke[i]) / (float(staerke[max(0, i - weit):i + weit + 1].max()) or 1.0))
        auf = 0.21 + 0.79 * pegel ** 1.2
        kurve[i] = auf * 0.45 if i % 2 and pegel < 0.55 else auf               # leise Stellen klappern
    return kurve


def stimme_lesen(plan: Plan) -> np.ndarray:
    """Die getrennte Stimme, wenn es sie gibt, sonst der ganze Song."""
    s = plan.song
    return ton_lesen(s.stimme if s.stimme is not None and s.stimme.is_file() else s.datei)


# --- Zeichnen: Grundformen --------------------------------------------------------------------------------------------

def herz(d: ImageDraw.ImageDraw, x: float, y: float, r: float, farbe: tuple = ROT) -> None:
    d.ellipse((x - r, y - r, x, y), fill=farbe)
    d.ellipse((x, y - r, x + r, y), fill=farbe)
    d.polygon([(x - r * 0.96, y - r * 0.32), (x + r * 0.96, y - r * 0.32), (x, y + r * 0.95)], fill=farbe)


def ball(bild: Image.Image, x: float, y: float, r: int = 56, dreh: float = 0.0) -> None:
    d, rand = ImageDraw.Draw(bild), (40, 36, 50)
    d.ellipse((x - r, y - r, x + r, y + r), fill=(250, 246, 234), outline=rand, width=6)
    for k in range(3):
        w = dreh + k * 2 * math.pi / 3
        d.line((x, y, x + r * 0.92 * math.cos(w), y + r * 0.92 * math.sin(w)),
               fill=(70, 110, 200) if k else (226, 170, 40), width=7)
    d.ellipse((x - r * 0.2, y - r * 0.2, x + r * 0.2, y + r * 0.2), fill=(250, 246, 234), outline=rand, width=4)


@lru_cache(maxsize=1)
def _netzbild() -> Image.Image:
    lage = Image.new("RGBA", (B, H), (0, 0, 0, 0))
    d, pfosten, faden = ImageDraw.Draw(lage), (70, 58, 50, 255), (244, 242, 232, 255)
    x, hx = 520, 620
    vo, vu, ho, hu = BODEN - 900, BODEN - 600, BODEN - 960, BODEN - 730        # vorderer und hinterer Pfosten
    d.rectangle((hx - 6, ho - 8, hx + 6, BODEN - 300), fill=pfosten)
    d.polygon([(x, vo), (hx, ho), (hx, hu), (x, vu)], fill=(238, 236, 226, 70))
    for k in range(7):
        d.line((x, vo + (vu - vo) * k / 6, hx, ho + (hu - ho) * k / 6), fill=faden, width=4)
    for k in range(1, 5):
        d.line((x + 20 * k, vo + (ho - vo) * k / 5, x + 20 * k, vu + (hu - vu) * k / 5), fill=faden, width=4)
    d.rectangle((x - 10, vo - 12, x + 10, BODEN - 30), fill=pfosten)
    d.line((x, vo, hx, ho), fill=(226, 60, 70, 255), width=14)
    return lage


@lru_cache(maxsize=16)
def _strahlenbild(farben: tuple, stufe: int) -> Image.Image:
    b, h = B // 2, H // 2
    yy, xx = np.mgrid[0:h, 0:b]
    winkel = np.arctan2(yy - h * 0.55, xx - b * 0.5) + stufe * 0.045
    streifen = (np.floor(winkel / (2 * np.pi / 18)) % 2).astype(bool)
    bild = np.where(streifen[..., None], np.array(farben[0]), np.array(farben[1])).astype(np.uint8)
    return Image.fromarray(bild).resize((B, H), Image.BILINEAR)


@lru_cache(maxsize=1)
def _himmelbild() -> Image.Image:
    lauf = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    farbe = np.array((120, 170, 226), dtype=np.float32) * (1 - lauf) + np.array((252, 206, 206), dtype=np.float32) * lauf
    bild = Image.fromarray(np.broadcast_to(farbe, (H, B, 3)).astype(np.uint8).copy())
    d = ImageDraw.Draw(bild)
    for x, y, g in ((120, 700, 0.6), (930, 860, 0.7), (540, 1400, 2.3), (180, 1640, 1.7), (900, 1660, 1.8)):
        for dx, r in ((-120, 80), (-30, 120), (80, 100), (160, 70)):
            d.ellipse((x + (dx - r) * g, y - r * 0.8 * g, x + (dx + r) * g, y + r * 0.8 * g), fill=(255, 250, 248))
    d.rectangle((0, 1700, B, H), fill=(255, 250, 248))
    return bild


@lru_cache(maxsize=6)
def _textlage(text: str) -> Image.Image:
    """Eine Textzeile wie im Strich-Reel: oben, hoechstens zwei Zeilen, wenn es geht, mit hellem Rand."""
    worte, px = strichfilm.umbrechen(text, 18), 84
    if worte.count("\n") >= 2:
        worte, px = strichfilm.umbrechen(text, 24), 72
    lage = Image.new("RGBA", (B * S, 700 * S), (0, 0, 0, 0))
    strichfilm.text_mitte(ImageDraw.Draw(lage), worte, 310, px, TINTE, 9)
    return lage.resize((B, 700), Image.LANCZOS)


@lru_cache(maxsize=2)
def _kopflage(titel: str) -> Image.Image:
    """Titel und "KI-generiert" wie im Strich-Reel; hinter dem Hinweis liegt Papier, damit er ueberall lesbar ist."""
    lage = Image.new("RGBA", (B * S, 300 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(lage)
    breite = d.textlength("KI-generiert", font=strichfilm.schrift(30, strichfilm.SCHRIFT_FEIN))
    d.rounded_rectangle(((B - 166) * S - breite, 216 * S, (B - 138) * S, 264 * S), radius=10 * S, fill=PAPIER)
    strichfilm.kopfzeile(d, titel)
    return lage.resize((B, 300), Image.LANCZOS)


@lru_cache(maxsize=12)
def _zeichenbild(zeichen: str) -> Image.Image:
    lage = Image.new("RGBA", (200 * S, 220 * S), (0, 0, 0, 0))
    ImageDraw.Draw(lage).text((100 * S, 110 * S), zeichen, font=strichfilm.schrift(150), fill=PAPIER, anchor="mm",
                              stroke_width=8 * S, stroke_fill=TINTE)
    return lage.resize((200, 220), Image.LANCZOS)


# --- Zeichnen: Szenen ------------------------------------------------------------------------------------------------

@dataclass
class Film:
    """Alles fuer das Zeichnen eines Plans."""
    plan: Plan
    buehne: songfiguren.Buehne
    mund: list[float]
    marke: str = ""


@dataclass(frozen=True)
class Moment:
    nr: int                              # Nummer des gezeichneten Bilds
    takt: Takt
    auf: float                           # Mundoeffnung des Saengers
    angabe: dict
    lauf: int                            # Schlaege seit dem Beginn der Szene
    anteil: float                        # 0 bis 1 in der Szene


def _figur(f: Film, bild: Image.Image, m: Moment, wer: str, kopfbreite: float, *, fuss=None, mund=None,
           auf: float | None = None) -> None:
    """Eine Figur setzen: `wer` ist "saenger", "partner" oder der Name eines Gasts. Nur der Saenger singt."""
    name = f.plan.auftrag["rollen"][wer] if wer in song_lesen.WER else wer
    offen = (m.auf if wer == "saenger" else 0.0) if auf is None else auf
    f.buehne.figuren[name].setzen(bild, round(kopfbreite), fuss=fuss, mund=mund, auf=offen,
                                  neigung=NEIGUNGEN[(m.nr * 7) % len(NEIGUNGEN)])


def _hopp(m: Moment, hoch: float) -> float:
    return hoch * m.takt.puls


def _sprung(m: Moment, seite: int, hoch: float = 90) -> float:
    """Wer den Ball auf diesem Schlag spielt, ist auf dem Schlag in der Luft; der andere springt zum naechsten ab."""
    if m.takt.nr >= 0 and m.takt.nr % 2 == seite:
        return hoch * math.exp(-m.takt.seit / 0.14)
    return hoch * math.exp(-m.takt.bis / 0.08)


def _licht(bild: Image.Image, m: Moment, staerke: float = 0.16, hoch: int = 900) -> None:
    """Auf jedem Schlag blitzt der obere Teil in einer anderen Farbe auf."""
    if m.takt.puls < 0.05:
        return
    zeilen = np.minimum(1.0, np.arange(hoch, 0, -1, dtype=np.float32) / 300) * 255 * staerke * m.takt.puls
    maske = Image.fromarray(np.repeat(zeilen.astype(np.uint8)[:, None], B, axis=1))      # unten laeuft das Licht weich aus
    bild.paste(LICHT[m.takt.nr % len(LICHT)], (0, 0, B, hoch), maske)


def _gaeste(f: Film, bild: Image.Image, m: Moment, y: float = BODEN - 620, breite: float = 170) -> None:
    """Die Gaeste wippen im selben Takt, abwechselnd nach links und rechts."""
    gaeste = f.plan.auftrag["rollen"].get("gaeste") or []
    for k, (wer, x) in enumerate(zip(gaeste, GAESTE_X.get(len(gaeste), ()))):
        seite = 16 if (m.takt.nr + k) % 2 else -16
        _figur(f, bild, m, wer, breite, fuss=(x + seite, y - _hopp(m, 36)))


def _platz(f: Film, m: Moment, gaeste: bool = True, licht: float = 0.16) -> Image.Image:
    """Der Schauplatz; der Ausschnitt wandert in Stufen ueber das etwas groessere Bild."""
    ort = f.buehne.ort
    weit, tief = ort.width - B, ort.height - H
    stufe = int(min(1.0, max(0.0, m.anteil)) * 12) / 12
    x, y = round(weit * stufe), round(tief * (0.35 + 0.3 * stufe))
    bild = ort.crop((x, y, x + B, y + H))
    _licht(bild, m, licht)
    if gaeste:
        _gaeste(f, bild, m)
    return bild


def _strahlen(m: Moment, farben: str) -> Image.Image:
    return _strahlenbild(STRAHLEN[farben], m.takt.nr % 4).copy()


def _herzen(bild: Image.Image, m: Moment, anzahl: int, x0: float, x1: float, unten: float, weg: float = 520) -> None:
    d = ImageDraw.Draw(bild)
    for k in range(anzahl):
        lauf = ((m.nr * 9 + k * 53) % 240) / 240
        x = x0 + (x1 - x0) * ((k * 0.37) % 1.0) + 18 * math.sin(m.nr * 0.35 + k)
        herz(d, x, unten - weg * lauf, 26 + 9 * (k % 3), ROT if k % 2 else ROSA)


def _spiel(f: Film, m: Moment) -> Image.Image:
    """Ball ueber ein Netz: ein Ballwechsel je Schlag, wer spielt, springt auf dem Schlag."""
    bild = _platz(f, m)
    netz = _netzbild()
    bild.paste(netz, (0, 0), netz)
    _figur(f, bild, m, "saenger", 270, fuss=(250, BODEN - 60 - _sprung(m, 0)))
    _figur(f, bild, m, "partner", 255, fuss=(830, BODEN - 60 - _sprung(m, 1)))
    links, rechts, x = 340, 750, m.takt.anteil
    von, nach = (links, rechts) if m.takt.nr % 2 == 0 else (rechts, links)
    ball(bild, von + (nach - von) * x, BODEN - 640 - 520 * 4 * x * (1 - x), 56, m.takt.nr * 1.3 + x * 4)
    return bild


def _tanz(f: Film, m: Moment) -> Image.Image:
    """Beide tanzen spiegelgleich, ein Schritt je Schlag."""
    bild = _platz(f, m, licht=0.22)
    seite, y = (46 if m.takt.nr % 2 else -46), BODEN - 60 - _hopp(m, 50)
    _figur(f, bild, m, "saenger", 300, fuss=(330 + seite, y))
    _figur(f, bild, m, "partner", 285, fuss=(750 - seite, y))
    return bild


def _nah(f: Film, m: Moment) -> Image.Image:
    """Eine Figur gross vor Strahlen, dazu freiwillig ein Zeichen."""
    wer, zeichen = m.angabe.get("wer", "saenger"), m.angabe.get("zeichen")
    bild = _strahlen(m, zeichen or wer)
    y = 1180 if zeichen == "herz" else 1270
    _figur(f, bild, m, wer, 560 if zeichen == "herz" else 600, mund=(540, y - _hopp(m, 8)), auf=min(1.0, m.auf * 1.2)
           if wer == "saenger" else 0.0)
    if zeichen == "herz":
        herz(ImageDraw.Draw(bild), 540, 1600, 70 + _hopp(m, 40))
    elif zeichen:
        lage = _zeichenbild("?" if zeichen == "frage" else "!")
        for k, (x, yy) in enumerate(((150, 760), (930, 720), (170, 1540), (910, 1560))):
            if (m.takt.nr + k) % 2 == 0:
                bild.paste(lage, (x - 100, round(yy - 110 - _hopp(m, 30))), lage)
    return bild


def _beide_nah(f: Film, m: Moment) -> Image.Image:
    """Kopf an Kopf, darueber schlaegt ein Herz im Takt."""
    bild = _strahlen(m, "beide")
    _figur(f, bild, m, "partner", 400, mund=(780, 1320 - _hopp(m, 8)))
    _figur(f, bild, m, "saenger", 420, mund=(300, 1320 - _hopp(m, 8)))
    herz(ImageDraw.Draw(bild), 540, 760 - _hopp(m, 40), 70 + _hopp(m, 30))
    return bild


def _allein(f: Film, m: Moment) -> Image.Image:
    """Eine Figur klein und allein auf dem grossen Platz."""
    bild = _platz(f, m, gaeste=False, licht=0.06)
    _figur(f, bild, m, m.angabe.get("wer", "saenger"), 150, fuss=(560, BODEN - 230))
    return bild


def _gaeste_nah(f: Film, m: Moment) -> Image.Image:
    bild = _platz(f, m, gaeste=False, licht=0.24)
    _gaeste(f, bild, m, BODEN - 120, 330)
    return bild


def _party(f: Film, m: Moment) -> Image.Image:
    """Alle zwei Schlaege ein anderes Bild aus Spiel, Gaesten und Tanz."""
    folge = [_spiel, *([_gaeste_nah] if f.plan.auftrag["rollen"].get("gaeste") else []), _tanz]
    return folge[(m.lauf // 2) % len(folge)](f, m)


def _wolke(f: Film, m: Moment) -> Image.Image:
    """Beide nebeneinander auf einer Wolke, Herzen steigen auf."""
    bild = _himmelbild().copy()
    y = 1400 - _hopp(m, 34)
    _figur(f, bild, m, "saenger", 290, fuss=(370, y))
    _figur(f, bild, m, "partner", 275, fuss=(710, y))
    _herzen(bild, m, 5, 300, 780, 1050, 420)
    return bild


ZEICHNER: dict[str, Callable[[Film, Moment], Image.Image]] = {
    "spiel": _spiel, "tanz": _tanz, "nah": _nah, "beide_nah": _beide_nah, "allein": _allein, "party": _party,
    "wolke": _wolke}


def _schlusskarte(f: Film, da: float) -> Image.Image:
    """Der Schauplatz blass im Hintergrund, darauf der Schluss; die Zeilen kommen nacheinander."""
    schluss = f.plan.auftrag["schluss"]
    ort = f.buehne.ort.crop((0, 0, B, H)).resize((B * S, H * S), Image.BILINEAR)
    bild = Image.blend(ort, Image.new("RGB", ort.size, PAPIER), 0.84)
    d = ImageDraw.Draw(bild)
    strichfilm.text_mitte(d, schluss["gross"], 520, 92)
    if da > 0.8:
        for k, zeile in enumerate(schluss.get("klein", [])):
            strichfilm.text_mitte(d, zeile, 960 + k * 90, 52, (70, 70, 78))
    marke = schluss.get("marke") or f.marke
    if da > 0.45 and marke:
        strichfilm.text_mitte(d, marke, 1420, 104)
    return bild.resize((B, H), Image.LANCZOS)


def _szenenbild(f: Film, nr: int, szene: Szene) -> Image.Image:
    t, schlaege = zeit(nr), f.plan.song.schlaege
    jetzt = takt(schlaege, t)
    m = Moment(nr, jetzt, f.mund[nr], szene.angabe, jetzt.nr - takt(schlaege, szene.ab).nr,
               (t - szene.ab) / (szene.bis - szene.ab))
    return ZEICHNER[szene.angabe["art"]](f, m)


def _erstes_bild(szene: Szene) -> int:
    return max(0, math.ceil(szene.ab * BILDER_S - 0.5 - 1e-9))


def bild_zeichnen(f: Film, nr: int) -> Image.Image:
    """Das gezeichnete Bild Nummer `nr` (BILDER_S je Sekunde, ab dem Anfang des ganzen Reels)."""
    t, plan = zeit(nr), f.plan
    szene = szene_bei(plan, t)
    if szene is None:
        bild = _schlusskarte(f, t - plan.schluss_ab)
    else:
        bild = _szenenbild(f, nr, szene)
        seit, stelle = nr - _erstes_bild(szene), plan.szenen.index(szene)
        if stelle > 0 and seit < 2:                        # auf dem Schlag klatscht ein neues Blatt auf das alte Bild
            davor = plan.szenen[stelle - 1]
            letztes = _erstes_bild(szene) - 1
            if letztes >= _erstes_bild(davor):
                blatt, bild = bild, _szenenbild(f, letztes, davor)
                bild.paste(blatt, ((420, 80)[seit], (-20, 10)[seit]))
        text = text_bei(plan, t)
        if text:
            lage = _textlage(text)
            bild.paste(lage, (0, 0), lage)
    kopf = _kopflage(plan.auftrag["titel"])
    bild.paste(kopf, (0, 0), kopf)
    return bild


# --- Film -------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ergebnis:
    dauer_s: float
    hinweise: list[str]                  # was anders wurde als bestellt: Ersatzfiguren, entfallene Szenen


def film_vorbereiten(plan: Plan, figuren_ordner: Path | None = None, marke: str = "") -> Film:
    """Figuren laden und die Stimme messen."""
    return Film(plan, songfiguren.buehne_laden(plan.auftrag, figuren_ordner), mund_kurve(plan, stimme_lesen(plan)), marke)


def rendern(film: Film, ziel: Path, teil: int | None = None) -> Ergebnis:
    """Das ganze Reel oder Teil `teil` (ab 1) als MP4, in derselben Form wie das Strich-Reel (1080x1920, 30 Bilder je
    Sekunde, AAC 48 kHz Stereo). Bei jedem Fehler FilmFehler, und `ziel` bleibt nicht halb fertig liegen."""
    plan, ziel = film.plan, Path(ziel)
    if teil is not None and not 1 <= teil <= len(plan.teile):
        raise FilmFehler(f"Dieses Song-Reel hat {len(plan.teile)} Teile.")
    ab, bis = (0.0, plan.gesamt) if teil is None else (plan.teile[teil - 1].ab, plan.teile[teil - 1].bis)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="song-", dir=ziel.parent, ignore_cleanup_errors=True) as ablage:
        ton = ton_schreiben(plan, Path(ablage) / "ganz.wav")
        if teil is not None:
            ton = ton_schreiben(plan, Path(ablage) / "teil.wav", ab, bis, quelle=ton)
        bilder = (bild_zeichnen(film, nr) for nr in range(round(ab * BILDER_S), round(bis * BILDER_S)))
        strichfilm.film_schreiben(bilder, ton, ziel, bis - ab, teil in (None, len(plan.teile)))
    return Ergebnis(bis - ab, [*plan.hinweise, *film.buehne.hinweise])


def reel_bauen(auftrag: dict, song_daten: dict, ziel: Path, figuren_ordner: Path | None = None, marke: str = "",
               teil: int | None = None) -> Ergebnis:
    """Ein Reel (oder einen Teil) aus geprueften Daten bauen, ohne Werkbank und ohne Dienst."""
    return rendern(film_vorbereiten(planen(auftrag, song_daten), figuren_ordner, marke), ziel, teil)


def song_datei_lesen(pfad: Path) -> dict:
    """Song-Daten aus einer JSON-Datei; relative Pfade zu Song und Stimme gelten ab dem Ordner der Datei."""
    daten = json.loads(Path(pfad).read_text(encoding="utf-8-sig"))
    if isinstance(daten, dict):
        for k in ("song", "stimme"):
            if isinstance(daten.get(k), str) and daten[k]:
                daten[k] = str(Path(pfad).resolve().parent / daten[k])
    return daten


def zeitplan_text(plan: Plan) -> str:
    """Der Zeitplan zum Lesen: Szenen, Teile, Hinweise."""
    zeilen = [f"{s.ab:7.2f} bis {s.bis:7.2f}  {s.was:13s} {s.angabe['art']}" for s in plan.szenen]
    zeilen.append(f"{plan.schluss_ab:7.2f} bis {plan.gesamt:7.2f}  Schlusskarte")
    zeilen += [f"Teil {k}: {t.ab:.2f} bis {t.bis:.2f}, Zeilen {t.zeilen.start} bis {t.zeilen.stop - 1}"
               for k, t in enumerate(plan.teile, start=1)]
    return "\n".join(zeilen + plan.hinweise)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m spaces.marketing.workers.songfilm",
                                description="Ein Song-Reel aus Dateien bauen; ohne Ziel nur pruefen und den Zeitplan zeigen.")
    p.add_argument("auftrag", type=Path)
    p.add_argument("song", type=Path)
    p.add_argument("ziel", type=Path, nargs="?")
    p.add_argument("--figuren", type=Path, default=None, help=f"Ordner mit Figuren, sonst {songfiguren.ORDNER_ENV}")
    p.add_argument("--marke", default="")
    a = p.parse_args(argv)
    try:
        auftrag, daten = json.loads(a.auftrag.read_text(encoding="utf-8-sig")), song_datei_lesen(a.song)
        fehler = song_lesen.pruefen(auftrag)
        if fehler:
            print("\n".join(fehler))
            return 1
        plan = planen(auftrag, daten)
        print(zeitplan_text(plan))
        if a.ziel is not None:
            ordner = a.figuren or songfiguren.ordner_aus_umgebung()
            e = rendern(film_vorbereiten(plan, ordner, a.marke), a.ziel)
            print("\n".join([*e.hinweise, f"Film fertig: {e.dauer_s:.1f} Sekunden"]))
    except (OSError, ValueError) as e:
        print(f"Nicht lesbar: {type(e).__name__}")
        return 1
    except FilmFehler as e:
        print(e.grund)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Bildpaar: Aus zwei deckungsgleichen Bildern A und B, bei denen B etwas zusaetzlich zeigt, rechnet dieses Modul, ob
sie sich decken, an welchen Stellen sie sich unterscheiden, und den Clip, in dem A in B uebergeht.

Gerechnet wird ohne Modell auf Feldern in der Groesse des Films, Werte 0 bis 255.

    python -m spaces.video.regie.werkzeuge.bildpaar A B ZIEL --form erscheinen --zeiten 1.5,3,4.5 --dauer 8

Der Befehl probiert zwei Bilder von Hand aus; ihn ruft nur ein Mensch, nie ein Agent oder ein Dienst. Er schreibt nur
ZIEL und ueberschreibt nichts. Rueckgabe: 0 geschrieben, 1 nichts geschrieben, 2 falsche Angaben auf der
Befehlszeile."""

from __future__ import annotations

import argparse
import dataclasses
import math
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import numpy as np
from PIL import Image, ImageFilter

from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.freigabe import anzeige

from . import bildbau, bildfilm
from .bildbau import BREITE, FPS, HOEHE
from .lauf import LaufFehler

# Ab diesem Unterschied beginnt die Maske, ueber die Breite waechst sie auf voll; dann weichgezeichnet und verstaerkt,
# damit sie die Raender einer neuen Stelle mitnimmt.
MASKE_AB, MASKE_BREITE, MASKE_WEICH, MASKE_FAKTOR, MASKE_SCHWELLE = 30.0, 40.0, 7, 3.0, 0.5
INHALT_AB = 24.0                            # dunkler ist Hintergrund und zaehlt fuer die Deckung nicht
# An Bildpaaren im Stil des Betreibers gemessen: Deckungsgleiche lagen bei 0,07 und 0,21 vom Inhalt und 6,5 und 10,4
# ausserhalb, andere ueber mindestens einer der Grenzen. Eine Verschiebung um wenige Punkte faellt bei Bildern mit wenig
# Inhalt nicht auf.
DECKUNG_INHALT_MAX, DECKUNG_AUSSEN_MAX = 0.25, 12.0
AENDERUNG_MIN = 0.002                       # weniger ist kein Unterschied, den man zeigen koennte
FLECK_FELD, FLECK_MIN, FLECK_SPERRE, FLECKEN_MAX = 8, 40.0, 10, 6           # die Sperre zaehlt in Feldern
MITTE_RUNDEN = 8                            # so oft rueckt der Ort einer Stelle hoechstens nach

# Der Clip, in Punkten und Sekunden. Die Raender sind so breit, wie eine Deckkraft von 0 auf voll braucht.
FLECK_RADIUS, FLECK_RAND, FLECK_EIN_S = 56, 32, 0.9
GLUT_WEICH, GLUT_ANTEIL, GLUT_S = 28, 0.55, 2.2                             # das Leuchten einer neuen Stelle
AUSBREITEN_RAND, RING_BREITE, RING_ANTEIL, FRONT_RAND = 63, 31, 0.6, 112
REICHWEITE, AUSBREITEN_HOECHSTENS_S, PULS_S = 0.36, 6.5, 0.8                # die Reichweite in Bildbreiten
SCHLUSS_S, SCHLUSS_EIN_S = bildfilm.PAAR_SCHLUSS_S, 0.8

SATZ_DECKT_NICHT = "Die beiden Bilder decken sich nicht."
SATZ_KAUM_ANDERS = "Die beiden Bilder unterscheiden sich kaum."
SATZ_KEINE_STELLE = "Im Unterschied der Bilder ist keine Stelle zu finden."
SATZ_ZIEL_DA = "Die Zieldatei gibt es schon, sie wird nicht überschrieben."


@dataclass(frozen=True)
class Deckung:
    """``maske_anteil`` am ganzen Bild, ``inhalt_anteil`` am Inhalt; ``aussen`` ist der mittlere Unterschied im Inhalt
    neben der Maske."""

    maske_anteil: float
    inhalt_anteil: float
    aussen: float
    deckt: bool


def laden(pfad: Path) -> np.ndarray:
    """Das Bild als float32 in der Form (Hoehe, Breite, 3); in anderer Groesse als der Film ``LaufFehler``."""
    with Image.open(pfad) as offen:
        if offen.size != (BREITE, HOEHE):
            raise LaufFehler(f"Ein Bild des Bildpaars ist nicht {BREITE}×{HOEHE} Punkte groß.")
        return np.asarray(offen.convert("RGB"), dtype=np.float32)


def unterschied(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Je Punkt der groesste Unterschied der drei Kanaele."""
    d = np.subtract(b, a, dtype=np.float32)
    return np.abs(d, out=d).max(axis=2)


def maske(d: np.ndarray) -> np.ndarray:
    """Wo sich die Bilder unterscheiden: 0 bis 1 mit weichem Rand, aus dem Feld von ``unterschied``."""
    return np.clip(_weich(np.clip((d - MASKE_AB) / MASKE_BREITE, 0, 1), MASKE_WEICH) * MASKE_FAKTOR, 0, 1)


def _weich(feld: np.ndarray, radius: int) -> np.ndarray:
    """Ein Feld mit Werten von 0 bis 1 weichgezeichnet; Pillow kann das nur mit 8 Bit."""
    bild = Image.fromarray(np.rint(feld * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(bild, dtype=np.float32) / 255


def deckung(a: np.ndarray, b: np.ndarray) -> Deckung:
    """Zeigen beide Bilder dasselbe, bis auf wenige Stellen? Zwei gleiche Bilder decken sich hier nicht: Es gaebe
    nichts zu zeigen."""
    d = unterschied(a, b)
    neu = maske(d) > MASKE_SCHWELLE
    inhalt = np.maximum(a.max(axis=2), b.max(axis=2)) >= INHALT_AB
    maske_anteil = float(neu.mean())
    if not inhalt.any():
        return Deckung(maske_anteil, 0.0, 0.0, False)
    inhalt_anteil = float(neu[inhalt].mean())
    rest = d[inhalt & ~neu]
    aussen = float(rest.mean(dtype=np.float64)) if rest.size else 0.0
    deckt = (maske_anteil >= AENDERUNG_MIN and inhalt_anteil <= DECKUNG_INHALT_MAX and aussen <= DECKUNG_AUSSEN_MAX)
    return Deckung(maske_anteil, inhalt_anteil, aussen, deckt)


def flecken(a: np.ndarray, b: np.ndarray, hoechstens: int = FLECKEN_MAX) -> list[tuple[int, int]]:
    """Die Stellen (x, y), an denen sich die Bilder am staerksten unterscheiden, die staerkste zuerst; bei gleicher
    Staerke zuerst die obere, dann die linke. Jeder Ort ist die Mitte seiner Stelle.

    Gemessen: Eine scharf begrenzte helle Scheibe bleibt bis Radius 70 eine Stelle, eine weiche bis 100; groessere
    zerfallen. Zwei kleine Stellen trennt die Regel erst sicher, wenn ihre Mitten gut 100 Punkte auseinanderliegen;
    naeher kann daraus ein Ort zwischen beiden werden."""
    d = unterschied(a, b)
    hoehe, breite = d.shape[0] // FLECK_FELD, d.shape[1] // FLECK_FELD
    felder = d.reshape(hoehe, FLECK_FELD, breite, FLECK_FELD).mean(axis=(1, 3))
    zeilen, spalten = np.ogrid[:hoehe, :breite]
    frei = np.where(felder >= FLECK_MIN, felder, 0).astype(np.float64)
    orte: list[tuple[int, int]] = []
    while len(orte) < hoechstens and frei.any():
        anfang = divmod(int(frei.argmax()), breite)
        zeile, spalte = _mitte(frei, *anfang)
        orte.append((spalte * FLECK_FELD + FLECK_FELD // 2, zeile * FLECK_FELD + FLECK_FELD // 2))
        frei[(zeilen - zeile) ** 2 + (spalten - spalte) ** 2 <= FLECK_SPERRE ** 2] = 0
        frei[anfang] = 0                    # der Ort kann weiter weggerueckt sein, als die Sperre reicht
    return orte


def _mitte(frei: np.ndarray, zeile: int, spalte: int) -> tuple[int, int]:
    """Das Feld in der Mitte der Stelle, zu der dieses Feld gehoert: Der Ort rueckt in den Schwerpunkt der freien
    Felder um ihn herum, bis er stehen bleibt. Ohne das laege er bei einer gleichmaessig hellen Flaeche am Rand."""
    zeilen, spalten = np.ogrid[:frei.shape[0], :frei.shape[1]]
    for _ in range(MITTE_RUNDEN):
        nah = np.where((zeilen - zeile) ** 2 + (spalten - spalte) ** 2 <= FLECK_SPERRE ** 2, frei, 0)
        summe = nah.sum()
        if not summe:
            break
        neu = int((nah * zeilen).sum() / summe + 0.5), int((nah * spalten).sum() / summe + 0.5)
        if neu == (zeile, spalte):
            break
        zeile, spalte = neu
    return zeile, spalte


def ordnen(orte: Sequence[tuple[int, int]], folge: str) -> list[tuple[int, int]]:
    """``links`` ordnet von links nach rechts, ``oben`` von oben nach unten, ``staerke`` laesst die Reihenfolge."""
    if folge == "links":
        return sorted(orte)
    if folge == "oben":
        return sorted(orte, key=lambda ort: (ort[1], ort[0]))
    return list(orte)


# --- Plan ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Paarplan:
    """Wie A in B uebergeht. ``erscheinen``: Jede Stelle aus ``orte`` kommt zur Zeit an ihrem Platz in ``zeiten``.
    ``ausbreiten``: ab der ersten Zeit vom Punkt ``orte[0]`` aus oder von der Seite ``von``, mit ``dann`` ab der zweiten
    der Rest von jener Seite. ``reichweite`` in Bildbreiten begrenzt den Weg vom Punkt, ``None`` heisst bis zum
    fernsten Unterschied.

    Was keine Zeit hat oder eine im Schluss oder danach, deckt erst der Schluss auf; ueberzaehlige Zeiten gelten nicht.
    ``licht`` gibt es nur vom Punkt aus."""

    form: str
    zeiten: tuple[float, ...]
    orte: tuple[tuple[int, int], ...]
    von: str = "punkt"
    dann: str | None = None
    licht: bool = False
    reichweite: float | None = None


def planen(a: np.ndarray, b: np.ndarray, paar: Mapping[str, Any], zeiten: Sequence[float],
           masse: Deckung | None = None) -> Paarplan | str:
    """Der Plan fuer ein geprueftes ``paar`` des Bildplans und die Zeiten aus ``bildfilm.paar_zeiten``; geht es mit
    diesen Bildern nicht, der Grund als Satz. ``masse`` ist ihre ``deckung``, wenn der Aufrufer sie schon hat."""
    masse = masse or deckung(a, b)
    if not masse.deckt:
        # Auch zwei Bilder ohne Inhalt, etwa zwei schwarze, passen zusammen: Ihnen fehlt nur der Unterschied.
        passt = masse.inhalt_anteil <= DECKUNG_INHALT_MAX and masse.aussen <= DECKUNG_AUSSEN_MAX
        return SATZ_KAUM_ANDERS if passt and masse.maske_anteil < AENDERUNG_MIN else SATZ_DECKT_NICHT
    if paar["form"] == "erscheinen":
        orte = flecken(a, b, paar["stellen"])
        if not orte:
            return SATZ_KEINE_STELLE
        if len(orte) < paar["stellen"]:
            zahl = "ist nur 1 Stelle" if len(orte) == 1 else f"sind nur {len(orte)} Stellen"
            return f"Im Unterschied der Bilder {zahl} zu finden."
        return _plan(paar, zeiten, ordnen(orte, paar["folge"]))
    orte = flecken(a, b, 1) if paar["von"] == "punkt" else []
    if paar["von"] == "punkt" and not orte:
        return SATZ_KEINE_STELLE
    return _plan(paar, zeiten, orte)


def _plan(paar: Mapping[str, Any], zeiten: Sequence[float], orte: Sequence[tuple[int, int]]) -> Paarplan:
    zeiten, orte = tuple(map(float, zeiten)), tuple(orte)
    if paar["form"] == "erscheinen":
        return Paarplan("erscheinen", zeiten, orte)
    dann = paar.get("dann")
    return Paarplan("ausbreiten", zeiten, orte, paar["von"], dann, paar["licht"], REICHWEITE if dann else None)


# --- Einzelbilder --------------------------------------------------------------------------------------------------


def glatt(x: Any) -> Any:
    """Von 0 nach 1 mit weichem Anfang und Ende, davor 0 und danach 1; fuer eine Zahl oder ein Feld."""
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _seit(t: float, beginn: float, dauer: float) -> float:
    """Der glatte Fortschritt eines Uebergangs, der bei ``beginn`` anfaengt."""
    return float(glatt((t - beginn) / dauer))


@dataclass(frozen=True)
class _Stelle:
    """Die runde Maske um einen Ort und sein Leuchten, beide nur auf dem Ausschnitt, den sie brauchen; ``farbe`` ist
    die mittlere von B in der Stelle."""

    ausschnitt: tuple[slice, slice]
    maske: np.ndarray
    glut: np.ndarray
    farbe: np.ndarray

    @classmethod
    def an(cls, b: np.ndarray, ort: tuple[int, int]) -> _Stelle:
        aussen = FLECK_RADIUS + FLECK_RAND / 2
        weit = math.ceil(aussen + 3 * GLUT_WEICH) + 1                       # dort ist auch das Leuchten zu Ende
        (x, y), (hoehe, breite) = ort, b.shape[:2]
        ausschnitt = (slice(max(0, y - weit), min(hoehe, y + weit + 1)),
                      slice(max(0, x - weit), min(breite, x + weit + 1)))
        zeilen, spalten = np.ogrid[ausschnitt]
        maske = glatt((aussen - np.hypot(zeilen - y, spalten - x)) / FLECK_RAND).astype(np.float32)[..., None]
        farbe = (b[ausschnitt] * maske).sum(axis=(0, 1)) / maske.sum()
        return cls(ausschnitt, maske, _weich(maske[..., 0], GLUT_WEICH)[..., None] * farbe, farbe)


class _Rechnung:
    """Alle Einzelbilder einer Szene. Was ueber die Szene gleich bleibt, wird hier einmal gerechnet."""

    def __init__(self, a: np.ndarray, b: np.ndarray, plan: Paarplan, dauer_s: float) -> None:
        self.a, self.b, self.plan = a, b, plan
        self.zeiten = [max(0.0, zeit) for zeit in plan.zeiten]
        # Auch in einer sehr kurzen Szene ist der Schluss beim letzten Einzelbild fertig, nicht erst bei dauer_s.
        self.schluss_ab = max(0.0, dauer_s - SCHLUSS_S)
        self.schluss_s = min(SCHLUSS_EIN_S, dauer_s - 1 / FPS - self.schluss_ab)
        self.stellen: list[_Stelle] = []
        vom_punkt = plan.form == "ausbreiten" and plan.von == "punkt"
        if plan.form == "erscheinen" or (vom_punkt and plan.licht):
            self.stellen = [_Stelle.an(b, ort) for ort, _ in zip(plan.orte, self.zeiten)]
        if vom_punkt:
            self._bahn_messen()

    def _bahn_messen(self) -> None:
        """Wo sich die Bilder unterscheiden und wie weit das vom Ursprung weg ist, auf dem kleinsten Ausschnitt; dazu
        das Ziel des Radius und wann er dort ist."""
        bahn = maske(unterschied(self.a, self.b))
        zeilen, spalten = (np.flatnonzero(bahn.any(axis=achse)) for achse in (1, 0))
        if not zeilen.size or not self.zeiten:
            self.lauf_bis = -math.inf
            return
        self.bahn_ort = slice(zeilen[0], zeilen[-1] + 1), slice(spalten[0], spalten[-1] + 1)
        self.bahn = bahn[self.bahn_ort].copy()                              # das ganze Feld wird wieder frei
        x, y = self.plan.orte[0]
        zeilen, spalten = np.ogrid[self.bahn_ort]
        self.abstand = np.hypot(zeilen - y, spalten - x).astype(np.float32)
        if self.plan.reichweite is None:
            self.ziel = float(self.abstand[self.bahn > 0].max()) + AUSBREITEN_RAND
        else:
            self.ziel = self.plan.reichweite * self.a.shape[1]
        zweite = self.zeiten[1:2] if self.plan.dann else []
        self.lauf_bis = min(self.zeiten[0] + AUSBREITEN_HOECHSTENS_S, self.schluss_ab, *zweite)

    def bild(self, t: float) -> np.ndarray:
        """Das Einzelbild zur Zeit ``t``, ohne Zoom."""
        bild = np.array(self.a, dtype=np.float32)
        if self.plan.form == "erscheinen":
            self._erscheinen(bild, t)
        elif self.plan.von == "punkt":
            self._vom_punkt(bild, t)
            if self.plan.dann:
                self._front(bild, t, self.plan.dann, self.zeiten[1:2])
        else:
            self._front(bild, t, self.plan.von, self.zeiten[:1])
        schluss = _seit(t, self.schluss_ab, self.schluss_s) if self.schluss_s > 0 else float(t > 0)
        if schluss:
            bild += (self.b - bild) * schluss
        return np.rint(np.clip(bild, 0, 255, out=bild), out=bild).astype(np.uint8)

    def _erscheinen(self, bild: np.ndarray, t: float) -> None:
        da = [(stelle, beginn) for stelle, beginn in zip(self.stellen, self.zeiten) if t > beginn]
        if not da:
            return
        deckkraft = np.zeros((*bild.shape[:2], 1), dtype=np.float32)
        for stelle, beginn in da:
            hier = deckkraft[stelle.ausschnitt]
            np.maximum(hier, stelle.maske * _seit(t, beginn, FLECK_EIN_S), out=hier)
        for stelle, _ in da:                # wo sich zwei treffen, kommt beide Male dasselbe heraus
            a, b = self.a[stelle.ausschnitt], self.b[stelle.ausschnitt]
            bild[stelle.ausschnitt] = a + (b - a) * deckkraft[stelle.ausschnitt]
        for stelle, beginn in da:
            staerke = _seit(t, beginn, FLECK_EIN_S) * max(0.0, 1 - (t - beginn) / GLUT_S)
            bild[stelle.ausschnitt] += stelle.glut * (GLUT_ANTEIL * staerke)

    def _vom_punkt(self, bild: np.ndarray, t: float) -> None:
        if not self.zeiten or t <= self.zeiten[0] or self.lauf_bis <= self.zeiten[0]:
            return
        beginn = self.zeiten[0]
        radius = self.ziel * min(1.0, (t - beginn) / (self.lauf_bis - beginn))
        hier = bild[self.bahn_ort]
        deckkraft = glatt((radius - self.abstand) / AUSBREITEN_RAND) * self.bahn
        hier += (self.b[self.bahn_ort] - hier) * deckkraft[..., None]
        if not self.plan.licht:
            return
        [ursprung] = self.stellen
        # Der Ring entsteht am Ursprung und geht weg, wenn der Weg zu Ende ist. Er hat die Farbe des Ursprungs in voller
        # Helligkeit; Weiss saehe auf dunklem Grund grau aus.
        hell = float(glatt(radius / RING_BREITE)) * (1 - _seit(t, self.lauf_bis, PULS_S))
        if hell:
            ring = np.exp(-((self.abstand - radius) / RING_BREITE) ** 2) * self.bahn
            farbe = ursprung.farbe * (255 / max(1.0, float(ursprung.farbe.max())))
            hier += (ring * (RING_ANTEIL * hell))[..., None] * farbe
        puls = _seit(t, beginn, PULS_S / 2) * (1 - _seit(t, beginn + PULS_S / 2, PULS_S / 2))
        if puls:
            bild[ursprung.ausschnitt] += ursprung.glut * (GLUT_ANTEIL * puls)

    def _front(self, bild: np.ndarray, t: float, seite: str, zeiten: Sequence[float]) -> None:
        """Deckt von ``seite`` her auf, was noch fehlt; am Beginn des Schlusses ist sie ueber das ganze Bild."""
        if not zeiten or t <= zeiten[0] or self.schluss_ab <= zeiten[0]:
            return
        quer = seite in ("links", "rechts")
        laenge = bild.shape[1 if quer else 0]
        weg = min(1.0, (t - zeiten[0]) / (self.schluss_ab - zeiten[0])) * (laenge - 1 + FRONT_RAND)
        ort = np.arange(laenge, dtype=np.float32)
        if seite in ("rechts", "unten"):
            ort = ort[::-1]
        deckkraft = glatt((weg - ort) / FRONT_RAND)
        schon = np.flatnonzero(deckkraft)
        if not schon.size:
            return
        streifen = slice(schon[0], schon[-1] + 1)
        ausschnitt = (slice(None), streifen) if quer else (streifen, slice(None))
        hier = bild[ausschnitt]
        hier += (self.b[ausschnitt] - hier) * deckkraft[streifen].reshape((1, -1, 1) if quer else (-1, 1, 1))


def einzelbild(a: np.ndarray, b: np.ndarray, plan: Paarplan, t: float, dauer_s: float) -> np.ndarray:
    """Das Bild zur Zeit ``t`` einer Szene von ``dauer_s``, 8 Bit, ohne Zoom: bei 0 genau A, am Ende genau B."""
    return _Rechnung(a, b, plan, dauer_s).bild(t)


# --- Clip ----------------------------------------------------------------------------------------------------------


def _einzelbilder(a: np.ndarray, b: np.ndarray, plan: Paarplan, bilder: int) -> Iterator[bytes]:
    """Alle Einzelbilder nacheinander mit dem Zoom. Der Ausschnitt darf zwischen zwei Punkten liegen, darum ruckelt er
    nicht."""
    rechnung = _Rechnung(a, b, plan, bilder / FPS)
    for nr in range(bilder):
        zoom = 1 + (bildbau.ZOOM_ENDE - 1) * nr / (bilder - 1)
        rand_x, rand_y = (BREITE - BREITE / zoom) / 2, (HOEHE - HOEHE / zoom) / 2
        yield Image.fromarray(rechnung.bild(nr / FPS)).resize(
            (BREITE, HOEHE), Image.Resampling.LANCZOS, box=(rand_x, rand_y, BREITE - rand_x, HOEHE - rand_y)).tobytes()


def rechnen(a: Path, b: Path, plan: Paarplan, dauer_s: float, ziel: Path, *,
            ffmpeg: Callable[[list[str], bytes | Iterable[bytes]], None]) -> None:
    """Der stumme Clip von A nach B. ``ffmpeg`` bekommt die Argumente und die Einzelbilder als Strom; bei einem Fehler
    bleibt keine halbe Datei."""
    bilder = round(dauer_s * FPS)
    if bilder < 2:
        raise LaufFehler("Die Szene ist zu kurz für ein Bildpaar.")
    args = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{BREITE}x{HOEHE}",
            "-r", str(FPS), "-i", "-", "-vf", f"scale={bildbau._FARBEN},format=yuv420p,setsar=1",
            *bildbau._AUSGABE, *bildbau._SCHNELLSTART, str(ziel)]
    strom = _einzelbilder(laden(a), laden(b), plan, bilder)
    try:
        ffmpeg(args, strom)
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise


# --- Probe-Befehl --------------------------------------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    """``argparse`` mit einem deutschen Satz; ein falsches Argument kann Steuerzeichen tragen."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        _melden(f"Die Angaben stimmen nicht: {message}")
        raise SystemExit(2)


def _melden(satz: str) -> None:
    print(anzeige(satz), file=sys.stderr)


def _zahl(text: str) -> float:
    try:
        zahl = float(text)
    except ValueError:
        zahl = math.nan
    if not 0 <= zahl < math.inf:
        raise argparse.ArgumentTypeError("Hier steht eine Zahl ab 0, mit Punkt statt Komma.")
    return zahl


def _groesser_null(text: str) -> float:
    if not (zahl := _zahl(text)):
        raise argparse.ArgumentTypeError("Hier steht eine Zahl über 0.")
    return zahl


def _zeiten(text: str) -> tuple[float, ...]:
    return tuple(map(_zahl, text.split(",")))


def _ort(text: str) -> tuple[int, int]:
    try:
        x, y = map(int, text.split(","))
    except ValueError:
        x = y = -1
    if not (0 <= x < BREITE and 0 <= y < HOEHE):
        raise argparse.ArgumentTypeError(f"Ein Ort ist x,y in einem Bild von {BREITE}×{HOEHE} Punkten.")
    return x, y


def _orte(text: str) -> tuple[tuple[int, int], ...]:
    return tuple(map(_ort, text.split(";")))


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m spaces.video.regie.werkzeuge.bildpaar", allow_abbrev=False,
                     description="Zwei Bilder von Hand als Bildpaar ausprobieren.")
    parser.add_argument("a", type=Path, help="Bild, mit dem der Clip beginnt")
    parser.add_argument("b", type=Path, help="Bild, mit dem er endet")
    parser.add_argument("ziel", type=Path, help="neue Datei mit der Endung .mp4")
    parser.add_argument("--form", required=True, choices=bildfilm.PAAR_FORMEN)
    parser.add_argument("--zeiten", required=True, type=_zeiten, help="Sekunden, mit Komma getrennt: 1.5,3,4.5")
    parser.add_argument("--dauer", required=True, type=_groesser_null, help="Sekunden")
    nur = parser.add_argument_group("nur bei erscheinen")
    nur.add_argument("--stellen", type=int, help="wie viele; sonst so viele, wie es Zeiten gibt")
    nur.add_argument("--folge", choices=bildfilm.FOLGEN, help="sonst staerke")
    nur.add_argument("--orte", type=_orte, help="eigene Stellen in der Folge der Zeiten, in Anführungszeichen: "
                                                "\"400,300;1200,700\"")
    nur = parser.add_argument_group("nur bei ausbreiten")
    nur.add_argument("--von", choices=bildfilm.VON, help="sonst punkt")
    nur.add_argument("--dann", choices=bildfilm.RICHTUNGEN, help="von dort kommt zur zweiten Zeit der Rest")
    nur.add_argument("--licht", action="store_true", default=None, help="mit hellem Ring, nur vom Punkt aus")
    nur.add_argument("--ursprung", type=_ort, help="eigener Punkt: 960,500")
    nur.add_argument("--reichweite", type=_groesser_null,
                     help=f"so weit geht es vom Punkt aus, in Bildbreiten; mit --dann sonst {REICHWEITE}")
    return parser


def _paar(args: argparse.Namespace, parser: argparse.ArgumentParser) -> dict[str, Any]:
    """Das ``paar`` des Bildplans zu den Angaben, mit denselben Regeln wie dort."""
    fremd = {"erscheinen": ("von", "dann", "licht", "ursprung", "reichweite"),
             "ausbreiten": ("stellen", "folge", "orte")}[args.form]
    if args.von not in (None, "punkt"):
        fremd += ("licht", "ursprung", "reichweite")
    if zu_viel := [f"--{name}" for name in fremd if getattr(args, name) is not None]:
        parser.error(f"Hier gibt es nicht: {', '.join(zu_viel)}.")
    if max(args.zeiten) >= args.dauer:
        parser.error("Jede Zeit liegt vor dem Ende, das --dauer nennt.")
    if args.form == "erscheinen":
        if args.orte and args.stellen not in (None, len(args.orte)):
            parser.error("--stellen und --orte nennen verschieden viele Stellen.")
        if args.orte and args.folge:
            parser.error("--folge gibt es nicht neben --orte, die Orte stehen schon in ihrer Folge.")
        stellen = args.stellen if args.stellen is not None else len(args.orte or args.zeiten)
        if len(args.zeiten) > stellen:
            parser.error("Es gibt mehr Zeiten als Stellen.")
        paar = {"form": args.form, "ab_satz": 0, "stellen": stellen, "folge": args.folge or "staerke"}
    else:
        if len(args.zeiten) != (2 if args.dann else 1):
            parser.error("--dann braucht zwei Zeiten." if args.dann else "Ohne --dann gibt es nur eine Zeit.")
        paar = {"form": args.form, "ab_satz": 0, "von": args.von or "punkt", "licht": bool(args.licht)}
        if args.dann:
            paar["dann"] = args.dann
    if fehler := bildfilm._paar_fehler(paar, 1):
        parser.error(" ".join(fehler))
    return paar


def _komma(zahl: float, stellen: int = 2) -> str:
    return f"{zahl:.{stellen}f}".replace(".", ",")


def _probe_plan(a: np.ndarray, b: np.ndarray, paar: Mapping[str, Any], args: argparse.Namespace) -> Paarplan:
    """Zeigt, was das Programm an den Bildern findet. Eigene Orte ersetzen seine Wahl, die Deckung nicht."""
    masse, gefunden = deckung(a, b), flecken(a, b)
    print(f"Deckung: Unterschied auf {_komma(masse.maske_anteil, 4)} des Bilds und {_komma(masse.inhalt_anteil, 3)} "
          f"vom Inhalt (höchstens {_komma(DECKUNG_INHALT_MAX)}), außerhalb im Mittel {_komma(masse.aussen)} "
          f"(höchstens {_komma(DECKUNG_AUSSEN_MAX)}).")
    print(f"{len(gefunden)} Stelle{'n' * (len(gefunden) != 1)} gefunden"
          + "".join(f"{', ' if nr else ': '}{x},{y}" for nr, (x, y) in enumerate(gefunden)))
    eigene = args.orte or ([args.ursprung] if args.ursprung else None)
    plan = _plan(paar, args.zeiten, eigene) if eigene and masse.deckt else planen(a, b, paar, args.zeiten)
    if isinstance(plan, str):
        raise LaufFehler(plan)
    if args.reichweite:
        plan = dataclasses.replace(plan, reichweite=args.reichweite)
    print(f"Gerechnet wird: {plan.form}, Zeiten {'; '.join(map(_komma, plan.zeiten))}"
          + (f", Orte {'; '.join(f'{x},{y}' for x, y in plan.orte)}" if plan.orte else ""))
    return plan


def _probe(args: argparse.Namespace, paar: Mapping[str, Any]) -> None:
    # Erst hier, sonst koennte bauteile dieses Modul nicht laden.
    from . import bauteile, sichtpruefung

    if args.ziel.suffix.lower() != ".mp4":
        raise LaufFehler("Die Zieldatei braucht die Endung .mp4.")
    if not args.ziel.parent.is_dir():
        raise LaufFehler("Den Ordner der Zieldatei gibt es nicht.")
    if args.ziel.exists():
        raise LaufFehler(SATZ_ZIEL_DA)
    with tempfile.TemporaryDirectory(prefix="bildpaar-", ignore_cleanup_errors=True) as temp:
        a, b, clip = (Path(temp) / name for name in ("a.jpg", "b.jpg", "paar.mp4"))
        for name, quelle, bild in (("A", args.a, a), ("B", args.b, b)):
            try:
                roh = quelle.read_bytes()
            except OSError:
                raise LaufFehler(f"Bild {name} ließ sich nicht öffnen.") from None
            if mangel := sichtpruefung.bild_zurichten(roh, bild, einfarbig_erlaubt=True):
                raise LaufFehler(f"Bild {name}: {mangel}")
        plan = _probe_plan(laden(a), laden(b), paar, args)
        rechnen(a, b, plan, args.dauer, clip, ffmpeg=bauteile._ffmpeg_strom)
        _ablegen(clip, args.ziel)
    print("Der Clip ist geschrieben.")


def _ablegen(clip: Path, ziel: Path) -> None:
    """Kopiert den Clip in eine neue Datei; gibt es sie inzwischen, bleibt sie, wie sie ist."""
    try:
        neu = ziel.open("xb")
    except FileExistsError:
        raise LaufFehler(SATZ_ZIEL_DA) from None
    except OSError:
        raise LaufFehler("Die Zieldatei ließ sich nicht anlegen.") from None
    try:
        with neu, clip.open("rb") as quelle:
            shutil.copyfileobj(quelle, neu)
    except BaseException as fehler:
        ziel.unlink(missing_ok=True)
        if isinstance(fehler, OSError):
            raise LaufFehler("Die Zieldatei ließ sich nicht schreiben.") from None
        raise


def main(argv: Sequence[str] | None = None) -> int:
    """Den Probe-Befehl ausfuehren; Rueckgabe 0, 1 oder 2 (siehe Modul)."""
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        paar = _paar(args, parser)
    except SystemExit as ende:              # falsche Angaben oder --help
        return ende.code if isinstance(ende.code, int) else 2
    try:
        _probe(args, paar)
    except (LaufFehler, RenderFehler) as fehler:
        _melden(str(fehler))
        return 1
    return 0


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(errors="replace")     # type: ignore[union-attr]
    raise SystemExit(main())

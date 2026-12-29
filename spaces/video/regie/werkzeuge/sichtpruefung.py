"""Sichtpruefung: Kein Bild und kein Clip kommt ungeprueft ins Video. Alles laeuft am PC, ohne Sprachmodell.

Form und Doppeltes rechnet dieses Modul selbst. Schrift liest die Texterkennung von Windows; was sie ueberliest, sucht
der Schriftfinder von EasyOCR. Das Motiv misst CLIP, Clips lesen ffprobe und ffmpeg. Das steht in ``Augen``, Tests
setzen Attrappen ein. Ein Mangel ist ein Satz. Kann die Pruefung selbst nicht laufen, ist das ``PruefungFehlt`` und nie
ein Mangel: Dann ist offen, ob das Bild gut ist.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from spaces.marketing.claw.bild_messen import BILD_MODELL, TEXT_MODELL, _cos
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.bildpruefung import BILD_BREITE, BILD_HOEHE
from spaces.video.regie.skills.probe import WerkbankRenderer

from .lauf import _bei_zugriff_wiederholen

BREITE_MIN, MOTIV_MIN_WERT, STREUUNG_MIN, DOPPELT_ABSTAND, CLIP_MIN_S = 1280, 0.23, 12.0, 6, 4.5
# Fuer dunkle Bildstile. Gemessen auf fast schwarzem Grund: ohne Fleck 0; ein Fleck, 150 Graustufen heller, hat mit
# 0,4 % der Flaeche 9,6 und mit 2 % 21,3; ein blasser mit 2 %, nur 24 Graustufen heller, hat 3,4 und faellt durch.
STREUUNG_MIN_DUNKEL = 4.0
DUNKEL_MITTEL_MAX = 64.0        # Mittelwert der Graustufen; darueber gilt auch in dunklen Stilen STREUUNG_MIN
SEITEN_SPIEL = 0.1              # so weit darf Breite durch Hoehe von 16:9 abweichen
BEWEGUNG_MIN = 1.0              # mittlerer Unterschied zweier Clipbilder in Graustufen; Bildrauschen bleibt unter 0,7
VOR_ENDE_S = 0.25               # am letzten Bild vorbei liefert ffmpeg keines
MOTIV_TEXT_MAX = 300            # mehr liest das Messmodell nicht
SCHRIFT_SKRIPT = Path(__file__).with_name("schrift_lesen.ps1")
SCHRIFT_ZEITLIMIT_S = 60
SCHRIFT_KLEIN = 640             # grosse Schrift ueberliest die Texterkennung in voller Groesse, so breit findet sie sie
EXIT_OHNE_SPRACHE = 3           # aus schrift_lesen.ps1
FINDER_SKRIPT = Path(__file__).with_name("schrift_finden.py")
FINDER_ZEITLIMIT_S = 180
STELLEN_MIN = 2                 # eine einzelne Stelle meldet der Schriftfinder auch bei Raedern, Uhren und Knoepfen

_WORT = re.compile(r"[^\W_]{2,}")              # zwei Buchstaben oder Ziffern in Folge
EINZELNE_MIN = 3                # so viele einzelne Zeichen nebeneinander sind auch Schrift, wie ``7 3 4`` auf einer Skala
_STRICHE = frozenset("iIlLjJoO01")              # so liest die Texterkennung Streifen, Maserung und Kreise

SATZ_SCHRIFT_FEHLT = "Die Texterkennung von Windows läuft hier nicht."
SATZ_SPRACHE_FEHLT = "Für die Texterkennung von Windows ist keine Sprache eingerichtet."
SATZ_FINDER_FEHLT = "Der Schriftfinder fehlt hier oder lässt sich nicht laden."
SATZ_MODELL_FEHLT = "Das Messmodell für Motive fehlt hier oder lässt sich nicht laden."
SATZ_FFMPEG_FEHLT = "Ohne ffmpeg und ffprobe lassen sich Clips nicht prüfen."
SATZ_CLIP_UNLESBAR = "Der Clip ist nicht lesbar."
SATZ_BILD_UNLESBAR = "Das Bild ist nicht lesbar."
SATZ_BILD_WEG = "Ein abgelegtes Bild ließ sich nicht wieder lesen."
SATZ_DOPPELT = "Das Bild sieht fast gleich aus wie ein anderes im Video."
SATZ_WIE_DER_ERSTE = "Das Bild sieht fast gleich aus wie das erste zu diesem Motiv, und das fiel schon durch."

ABHILFE = {
    SATZ_SCHRIFT_FEHLT: "Sie gehört zu Windows 10 und 11 und läuft über powershell.exe; beides muss da sein.",
    SATZ_SPRACHE_FEHLT: "Füg in den Windows-Einstellungen eine Sprache mit Texterkennung hinzu, etwa Deutsch.",
    SATZ_FINDER_FEHLT: ("Er braucht das Paket easyocr und sein Modell craft_mlt_25k.pth, von selbst geladen wird es nie. "
                        "Liegt es woanders als im Benutzerordner, setz EASYOCR_MODULE_PATH."),
    SATZ_MODELL_FEHLT: "Setz FASTEMBED_CACHE_PATH auf den Ordner, in dem es liegt; geladen wird es nie von selbst.",
    SATZ_FFMPEG_FEHLT: "Installier beide und nimm ihren Ordner in den PATH auf."}

_UNLESBAR = (OSError, SyntaxError, ValueError, Image.DecompressionBombError)        # was Pillow an Kaputtem wirft


class PruefungFehlt(RuntimeError):
    """Die Pruefung selbst kann nicht laufen; der Text ist ein Satz ohne Pfad."""


# --- Augen ---------------------------------------------------------------------------------------------------------


@dataclass
class Augen:
    """Was die Pruefung nach aussen braucht. Kann eines davon nicht laufen, wirft es ``PruefungFehlt``; an einem
    kaputten Clip werfen ``clip`` und ``clipbild`` ``RenderFehler``."""

    schrift: Callable[[list[Path]], list[str]]      # je Datei der gelesene Text
    stellen: Callable[[list[Path]], list[int]]      # je Datei die Zahl der Stellen, die nach Schrift aussehen
    motiv: Callable[[Path, str], float]             # Kosinus Bild gegen Motiv
    clip: Callable[[Path], dict]                    # breite, hoehe, dauer_s
    clipbild: Callable[[Path, float, Path], None]   # Clip, Sekunde, Ziel

    @classmethod
    def echt(cls) -> Augen:
        return cls(schrift=_schrift_lesen, stellen=_stellen_finden, motiv=_Messmodell(), clip=_clip_messen,
                   clipbild=_clipbild)


def _schrift_lesen(bilder: list[Path]) -> list[str]:
    """Liest jedes Bild zweimal, in voller Groesse und ``SCHRIFT_KLEIN`` breit, alles in einem Prozess."""
    if shutil.which("powershell.exe") is None:
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        with (tempfile.TemporaryDirectory(prefix="schrift-", ignore_cleanup_errors=True) as ordner,
              tempfile.TemporaryFile() as ausgabe):
            liste, kopien = Path(ordner) / "bilder.txt", [Path(ordner) / f"{i}.png" for i in range(len(bilder))]
            for bild, kopie in zip(bilder, kopien, strict=True):
                with Image.open(bild) as offen:
                    hoehe = max(1, round(offen.height * SCHRIFT_KLEIN / offen.width))
                    offen.convert("RGB").resize((SCHRIFT_KLEIN, hoehe), Image.Resampling.LANCZOS).save(kopie)
            liste.write_text("".join(f"{datei.resolve()}\n" for datei in [*bilder, *kopien]), encoding="utf-8")
            code = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCHRIFT_SKRIPT),
                 str(liste)], stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.DEVNULL,
                timeout=SCHRIFT_ZEITLIMIT_S, check=False, **flags).returncode
            ausgabe.seek(0)
            zeilen = ausgabe.read().splitlines()
        if code == EXIT_OHNE_SPRACHE:
            raise PruefungFehlt(SATZ_SPRACHE_FEHLT)
        texte = [json.loads(zeile.decode("utf-8"))["text"] for zeile in zeilen]
    except (*_UNLESBAR, subprocess.SubprocessError, KeyError, TypeError):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT) from None
    if code != 0 or len(texte) != 2 * len(bilder) or not all(isinstance(text, str) for text in texte):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    return ["\n".join(beide) for beide in zip(texte[:len(bilder)], texte[len(bilder):], strict=True)]


def _stellen_finden(bilder: list[Path]) -> list[int]:
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        with tempfile.TemporaryFile() as ausgabe:
            code = subprocess.run(          # -P: Der Ordner dieser Datei verdeckt sonst gleichnamige Module
                [sys.executable, "-P", str(FINDER_SKRIPT), *(str(bild.resolve()) for bild in bilder)],
                stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.DEVNULL, timeout=FINDER_ZEITLIMIT_S,
                check=False, **flags).returncode
            ausgabe.seek(0)
            stellen = json.loads(ausgabe.read().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        raise PruefungFehlt(SATZ_FINDER_FEHLT) from None
    if code != 0 or not isinstance(stellen, list) or not all(type(zahl) is int for zahl in stellen):
        raise PruefungFehlt(SATZ_FINDER_FEHLT)
    return stellen


class _Messmodell:
    """CLIP von der Platte, nie aus dem Netz; geladen beim ersten Gebrauch und dann behalten."""

    def __init__(self) -> None:
        self._modelle: tuple | None = None

    def __call__(self, bild: Path, motiv: str) -> float:
        try:
            if self._modelle is None:
                from fastembed import ImageEmbedding, TextEmbedding
                angaben = {"cache_dir": os.environ.get("FASTEMBED_CACHE_PATH") or None, "local_files_only": True}
                self._modelle = ImageEmbedding(BILD_MODELL, **angaben), TextEmbedding(TEXT_MODELL, **angaben)
            bilder, texte = self._modelle
            with Image.open(bild) as offen:
                [bildwert] = bilder.embed([offen.convert("RGB")])
            [textwert] = texte.embed([motiv[:MOTIV_TEXT_MAX]])
            return _cos(bildwert, textwert)
        except Exception:  # noqa: BLE001 - was auch fehlt, gemessen ist dann nichts
            raise PruefungFehlt(SATZ_MODELL_FEHLT) from None


def _ffmpeg_fordern() -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise PruefungFehlt(SATZ_FFMPEG_FEHLT)


def _clip_messen(clip: Path) -> dict:
    _ffmpeg_fordern()
    try:
        return video_rendern.pruefen(clip)
    except (KeyError, TypeError, ValueError):
        raise RenderFehler(SATZ_CLIP_UNLESBAR) from None


def _clipbild(clip: Path, sekunde: float, ziel: Path) -> None:
    _ffmpeg_fordern()
    WerkbankRenderer().standbild(clip, sekunde, ziel)


# --- Pruefen -------------------------------------------------------------------------------------------------------


def _verlauf() -> Image.Image:
    return Image.linear_gradient("L").resize((BREITE_MIN, BREITE_MIN * 9 // 16))


def _clips_lesbar(ordner: Path, augen: Augen) -> None:
    """``PruefungFehlt``, wenn sich nicht einmal ein kleines bewegtes GIF lesen laesst; ffmpeg liest es wie einen
    Clip."""
    clip, verlauf = ordner / "probe.gif", _verlauf()
    verlauf.save(clip, save_all=True, append_images=[ImageOps.flip(verlauf)] * 2, duration=200)
    try:
        augen.clip(clip)
        augen.clipbild(clip, 0.0, ordner / "probe.png")
    except RenderFehler:
        raise PruefungFehlt(SATZ_FFMPEG_FEHLT) from None


def bereit(augen: Augen) -> str | None:
    """``None``, wenn die Pruefung laufen kann, sonst ein Satz. Probiert alle Augen an gezeichneten Mustern."""
    with tempfile.TemporaryDirectory(prefix="sicht-", ignore_cleanup_errors=True) as ordner:
        probe = Path(ordner) / "probe.jpg"
        _verlauf().convert("RGB").save(probe)
        try:
            _schrift([probe], augen)
            augen.motiv(probe, "a soft grey gradient")
            _clips_lesbar(Path(ordner), augen)
        except PruefungFehlt as fehler:
            return str(fehler)
    return None


def datei_ablegen(inhalt: bytes, ziel: Path) -> None:
    """Ueber eine Nachbardatei und erst, wenn der Inhalt auf der Platte ist: Auch ein Stromausfall laesst keine halbe
    Datei unter dem richtigen Namen."""
    teil = ziel.with_name(f"{ziel.name}.teil")
    with teil.open("wb") as strom:
        strom.write(inhalt)
        strom.flush()
        os.fsync(strom.fileno())
    _bei_zugriff_wiederholen(lambda: os.replace(teil, ziel))


def bild_zurichten(roh: bytes, ziel: Path, *, einfarbig_erlaubt: bool = False, dunkel: bool = False) -> str | None:
    """Prueft die Form und legt das Bild als JPEG in voller Groesse ab, mittig zugeschnitten; bei einem Mangel ein Satz
    und keine Datei. ``einfarbig_erlaubt`` ist fuer Bilder des Betreibers: Ein fast schwarzes hat er so gewollt, ein
    erzeugtes ist misslungen. ``dunkel`` ist fuer Bildstile auf Schwarz: Wenig Inhalt genuegt, gar keiner nicht. Das
    gilt nur, wenn das Bild wirklich dunkel ist; ein helles braucht so viel Inhalt wie sonst."""
    try:
        with Image.open(io.BytesIO(roh)) as offen:
            bild = ImageOps.exif_transpose(offen).convert("RGB")
    except (*_UNLESBAR, TypeError, AttributeError, struct.error):       # die drei wirft Pillow bei kaputtem EXIF
        return SATZ_BILD_UNLESBAR
    breite, hoehe = bild.size
    if abs(breite / hoehe - 16 / 9) > SEITEN_SPIEL:
        return "Das Bild hat kein Querformat nahe 16:9."
    if breite < BREITE_MIN:
        return f"Das Bild ist schmaler als {BREITE_MIN} Punkte."
    grau = np.asarray(bild.convert("L"))
    streuung_min = STREUUNG_MIN_DUNKEL if dunkel and grau.mean() <= DUNKEL_MITTEL_MAX else STREUUNG_MIN
    if not einfarbig_erlaubt and grau.std() < streuung_min:
        return "Das Bild ist fast einfarbig."
    strom = io.BytesIO()
    ImageOps.fit(bild, (BILD_BREITE, BILD_HOEHE), Image.Resampling.LANCZOS).save(strom, "JPEG", quality=92)
    datei_ablegen(strom.getvalue(), ziel)
    return None


def _ist_schrift(text: str) -> bool:
    """Ein Wort oder eine Zahl, oder genug einzelne Zeichen nebeneinander, von denen eines mehr ist als ein Strich."""
    if _WORT.search(text):
        return True
    for zeile in text.splitlines():
        for einzeln, gruppe in groupby(zeile.split(), str.isalnum):
            zeichen = list(gruppe)
            if einzeln and len(zeichen) >= EINZELNE_MIN and not _STRICHE.issuperset(zeichen):
                return True
    return False


def _schrift(bilder: list[Path], augen: Augen) -> bool:
    """Steht in einem der Bilder Schrift? Der Schriftfinder braucht Sekunden je Bild und sucht nur, wenn nichts
    gelesen wurde."""
    texte = augen.schrift(bilder)
    if len(texte) != len(bilder):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    if any(map(_ist_schrift, texte)):
        return True
    stellen = augen.stellen(bilder)
    if len(stellen) != len(bilder):
        raise PruefungFehlt(SATZ_FINDER_FEHLT)
    return max(stellen) >= STELLEN_MIN


def _grau(bild: Path, breite: int, hoehe: int) -> np.ndarray:
    with Image.open(bild) as offen:
        return np.asarray(offen.convert("L").resize((breite, hoehe), Image.Resampling.BOX), dtype=np.float64)


def _abdruck(bild: Path) -> np.ndarray:
    """64 Bit: Ist ein Feld heller als sein linker Nachbar? Helligkeit und kleine Flecken aendern daran fast nichts."""
    grau = _grau(bild, 9, 8)
    return grau[:, 1:] > grau[:, :-1]


def _gleicht(abdruck: np.ndarray, anderes: Path) -> bool:
    try:
        return np.count_nonzero(abdruck != _abdruck(anderes)) <= DOPPELT_ABSTAND
    except _UNLESBAR:
        return False                # ein kaputtes Vergleichsbild sagt nichts ueber dieses


def bild_maengel(bild: Path, motiv: str | None, andere: Sequence[Path], augen: Augen,
                 satz_doppelt: str = SATZ_DOPPELT) -> list[str]:
    """Jeder Mangel eines zugerichteten Bildes als Satz; leer heisst bestanden. ``andere``: die Bilder, denen es nicht
    gleichen darf, ``satz_doppelt`` nennt sie. Ohne ``motiv`` entfaellt nur der Vergleich mit dem Motivtext: Beim
    Bezugsbild beschreibt der Text die Aenderung und nicht das Bild."""
    maengel = []
    if _schrift([bild], augen):
        maengel.append("Im Bild steht Schrift.")
    if motiv is not None and not augen.motiv(bild, motiv) >= MOTIV_MIN_WERT:        # so faellt auch NaN durch
        maengel.append("Das Bild zeigt das Motiv nicht.")
    try:
        abdruck = _abdruck(bild)
    except _UNLESBAR:
        raise PruefungFehlt(SATZ_BILD_WEG) from None
    if any(_gleicht(abdruck, anderes) for anderes in andere):
        maengel.append(satz_doppelt)
    return maengel


def clip_maengel(clip: Path, ordner: Path, augen: Augen) -> list[str]:
    """Wie ``bild_maengel`` fuer einen Clip; legt drei Einzelbilder in ``ordner`` ab: Anfang, Mitte und Ende.
    ``RenderFehler`` kommt auch, wenn ffmpeg haengt oder nicht startet: Am Clip liegt es nur, wenn die Probe gelingt."""
    try:
        angaben = augen.clip(clip)
        dauer_s = angaben["dauer_s"]
        if angaben["breite"] <= angaben["hoehe"]:
            return ["Der Clip hat kein Querformat."]
        if not dauer_s >= CLIP_MIN_S:
            return [f"Der Clip ist kürzer als {str(CLIP_MIN_S).replace('.', ',')} Sekunden."]
        bilder = [ordner / f"clipbild{i}.png" for i in range(1, 4)]
        for bild, sekunde in zip(bilder, (0.0, dauer_s / 2, dauer_s - VOR_ENDE_S), strict=True):
            augen.clipbild(clip, sekunde, bild)
        anfang, mitte, ende = (_grau(bild, 64, 36) for bild in bilder)
    except (RenderFehler, *_UNLESBAR):
        _clips_lesbar(ordner, augen)
        return [SATZ_CLIP_UNLESBAR]
    maengel = []
    if _schrift(bilder, augen):
        maengel.append("Im Clip steht Schrift.")
    if max(np.abs(anfang - mitte).mean(), np.abs(mitte - ende).mean()) < BEWEGUNG_MIN:
        maengel.append("Im Clip bewegt sich nichts.")
    return maengel

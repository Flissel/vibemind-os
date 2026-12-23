"""Sichtpruefung: Kein Bild und kein Clip kommt ungeprueft ins Video. Alles laeuft am PC, ohne Sprachmodell.

Form und Doppeltes rechnet dieses Modul selbst. Schrift liest die Texterkennung von Windows, das Motiv misst CLIP, Clips
lesen ffprobe und ffmpeg; das steht in ``Augen``, Tests setzen Attrappen ein. Ein Mangel ist ein Satz. Kann die Pruefung
selbst nicht laufen, ist das ``PruefungFehlt`` und nie ein Mangel: Dann ist offen, ob das Bild gut ist.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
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
SEITEN_SPIEL = 0.1              # so weit darf Breite durch Hoehe von 16:9 abweichen
BEWEGUNG_MIN = 1.0              # mittlerer Unterschied zweier Clipbilder in Graustufen; Bildrauschen bleibt unter 0,7
VOR_ENDE_S = 0.25               # am letzten Bild vorbei liefert ffmpeg keines
MOTIV_TEXT_MAX = 300            # mehr liest das Messmodell nicht
SCHRIFT_SKRIPT = Path(__file__).with_name("schrift_lesen.ps1")
SCHRIFT_ZEITLIMIT_S = 60
EXIT_OHNE_SPRACHE = 3           # aus schrift_lesen.ps1

_SCHRIFT = re.compile(r"[^\W_]{2,}")            # zwei Buchstaben oder Ziffern in Folge

SATZ_SCHRIFT_FEHLT = "Die Texterkennung von Windows läuft hier nicht."
SATZ_SPRACHE_FEHLT = "Für die Texterkennung von Windows ist keine Sprache eingerichtet."
SATZ_MODELL_FEHLT = "Das Messmodell für Motive fehlt hier oder lässt sich nicht laden."
SATZ_FFMPEG_FEHLT = "Ohne ffmpeg und ffprobe lassen sich Clips nicht prüfen."
SATZ_CLIP_UNLESBAR = "Der Clip ist nicht lesbar."


class PruefungFehlt(RuntimeError):
    """Die Pruefung selbst kann nicht laufen; der Text ist ein Satz ohne Pfad."""


# --- Augen ---------------------------------------------------------------------------------------------------------


@dataclass
class Augen:
    """Was die Pruefung nach aussen braucht. Kann eines davon nicht laufen, wirft es ``PruefungFehlt``; an einem
    kaputten Clip werfen ``clip`` und ``clipbild`` ``RenderFehler``."""

    schrift: Callable[[list[Path]], list[str]]      # je Datei der gelesene Text
    motiv: Callable[[Path, str], float]             # Kosinus Bild gegen Motiv
    clip: Callable[[Path], dict]                    # breite, hoehe, dauer_s
    clipbild: Callable[[Path, float, Path], None]   # Clip, Sekunde, Ziel

    @classmethod
    def echt(cls) -> Augen:
        return cls(schrift=_schrift_lesen, motiv=_Messmodell(), clip=_clip_messen, clipbild=_clipbild)


def _schrift_lesen(bilder: list[Path]) -> list[str]:
    if shutil.which("powershell.exe") is None:
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        with (tempfile.TemporaryDirectory(prefix="schrift-", ignore_cleanup_errors=True) as ordner,
              tempfile.TemporaryFile() as ausgabe):
            liste = Path(ordner) / "bilder.txt"
            liste.write_text("".join(f"{bild.resolve()}\n" for bild in bilder), encoding="utf-8")
            code = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCHRIFT_SKRIPT),
                 str(liste)], stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.DEVNULL,
                timeout=SCHRIFT_ZEITLIMIT_S, check=False, **flags).returncode
            ausgabe.seek(0)
            zeilen = ausgabe.read().splitlines()
        if code == EXIT_OHNE_SPRACHE:
            raise PruefungFehlt(SATZ_SPRACHE_FEHLT)
        texte = [json.loads(zeile.decode("utf-8"))["text"] for zeile in zeilen]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT) from None
    if code != 0 or len(texte) != len(bilder) or not all(isinstance(text, str) for text in texte):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    return texte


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


def bereit(augen: Augen) -> str | None:
    """``None``, wenn die Pruefung laufen kann, sonst ein Satz. Probiert alle Augen an einem gezeichneten Bild und einem
    kleinen bewegten GIF, das ffmpeg wie einen Clip liest."""
    with tempfile.TemporaryDirectory(prefix="sicht-", ignore_cleanup_errors=True) as ordner:
        probe, clip = Path(ordner) / "probe.jpg", Path(ordner) / "probe.gif"
        verlauf = Image.linear_gradient("L").resize((BREITE_MIN, BREITE_MIN * 9 // 16))
        verlauf.convert("RGB").save(probe)
        verlauf.save(clip, save_all=True, append_images=[ImageOps.flip(verlauf)] * 2, duration=200)
        try:
            _schrift([probe], augen)
            augen.motiv(probe, "a soft grey gradient")
            augen.clip(clip)
            augen.clipbild(clip, 0.0, Path(ordner) / "clip.png")
        except PruefungFehlt as fehler:
            return str(fehler)
        except RenderFehler:
            return SATZ_FFMPEG_FEHLT
    return None


def bild_zurichten(roh: bytes, ziel: Path) -> str | None:
    """Prueft die Form und legt das Bild als JPEG in voller Groesse ab, mittig zugeschnitten; bei einem Mangel ein Satz
    und keine Datei."""
    try:
        with Image.open(io.BytesIO(roh)) as offen:
            bild = ImageOps.exif_transpose(offen).convert("RGB")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return "Das Bild ist nicht lesbar."
    breite, hoehe = bild.size
    if abs(breite / hoehe - 16 / 9) > SEITEN_SPIEL:
        return "Das Bild hat kein Querformat nahe 16:9."
    if breite < BREITE_MIN:
        return f"Das Bild ist schmaler als {BREITE_MIN} Punkte."
    if np.asarray(bild.convert("L")).std() < STREUUNG_MIN:
        return "Das Bild ist fast einfarbig."
    teil = ziel.with_name(f"{ziel.name}.teil")
    ImageOps.fit(bild, (BILD_BREITE, BILD_HOEHE), Image.Resampling.LANCZOS).save(teil, "JPEG", quality=92)
    _bei_zugriff_wiederholen(lambda: os.replace(teil, ziel))
    return None


def _schrift(bilder: list[Path], augen: Augen) -> bool:
    """Steht in einem der Bilder Schrift?"""
    texte = augen.schrift(bilder)
    if len(texte) != len(bilder):
        raise PruefungFehlt(SATZ_SCHRIFT_FEHLT)
    return any(_SCHRIFT.search(text) for text in texte)


def _grau(bild: Path, breite: int, hoehe: int) -> np.ndarray:
    with Image.open(bild) as offen:
        return np.asarray(offen.convert("L").resize((breite, hoehe), Image.Resampling.BOX), dtype=np.float64)


def _abdruck(bild: Path) -> np.ndarray:
    """64 Bit: Ist ein Feld heller als sein linker Nachbar? Helligkeit und kleine Flecken aendern daran fast nichts."""
    grau = _grau(bild, 9, 8)
    return grau[:, 1:] > grau[:, :-1]


def bild_maengel(bild: Path, motiv: str, andere: list[Path], augen: Augen) -> list[str]:
    """Jeder Mangel eines zugerichteten Bildes als Satz; leer heisst bestanden. ``andere``: die Bilder, denen es nicht
    gleichen darf."""
    maengel = []
    if _schrift([bild], augen):
        maengel.append("Im Bild steht Schrift.")
    if not augen.motiv(bild, motiv) >= MOTIV_MIN_WERT:              # so faellt auch NaN durch
        maengel.append("Das Bild zeigt das Motiv nicht.")
    abdruck = _abdruck(bild)
    if any(np.count_nonzero(abdruck != _abdruck(anderes)) <= DOPPELT_ABSTAND for anderes in andere):
        maengel.append("Das Bild sieht fast gleich aus wie ein anderes im Video.")
    return maengel


def clip_maengel(clip: Path, ordner: Path, augen: Augen) -> list[str]:
    """Wie ``bild_maengel`` fuer einen Clip; legt drei Einzelbilder in ``ordner`` ab: Anfang, Mitte und Ende."""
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
    except RenderFehler:
        return [SATZ_CLIP_UNLESBAR]
    maengel = []
    if _schrift(bilder, augen):
        maengel.append("Im Clip steht Schrift.")
    anfang, mitte, ende = (_grau(bild, 64, 36) for bild in bilder)
    if max(np.abs(anfang - mitte).mean(), np.abs(mitte - ende).mean()) < BEWEGUNG_MIN:
        maengel.append("Im Clip bewegt sich nichts.")
    return maengel

"""Was beim Bauen nach aussen wirkt: Stimme, HyperFrames, ffmpeg, die Frage an die Werkbank, Speicher und Uhr, die
Quellen der Bilder und Clips, die Person der Marke.

``bauen`` ruft alles nur ueber ``Bauteile``; ``Bauteile.echt()`` sind die echten, Tests setzen Attrappen ein. Dieses
Modul kennt weder Lauf noch Stand."""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psutil

from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import video_rendern, video_stimme, video_zusammen
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.marketing.workers.video_stimme import Gesprochen, Satz, StimmeFehler, Tageszaehler
from spaces.video.regie.skills.probe import WerkbankRenderer

from . import bildbau, bildpaar
from .bildbau import Ebene
from .bildpaar import Paarplan
from .medien import Quellen
from .person import Personen

LOG = logging.getLogger(__name__)

WERKBANK_URL = "http://127.0.0.1:8155/healthz"      # nie localhost: das kostet je Aufruf rund zwei Sekunden
WERKBANK_ZEITLIMIT_S = 5                            # schon eine abgelehnte Verbindung dauert hier rund 2 s
FFMPEG_ZEITLIMIT_S = 600
VERBINDEN_ZEITLIMIT_S = 1800
STROM_ZEITLIMIT_S = 1800                            # auch das Rechnen der Einzelbilder zaehlt mit

WOERTER_JE_MINUTE = 150
SATZ_MIN_S = 1.0
DEHNUNG_MAX = 1.4                                   # langsamer sieht man einem Clip an; danach steht sein letztes Bild


@dataclass
class Bauteile:
    """Alles, was nach aussen wirkt; Tests setzen Attrappen ein.

    ``sprechen(text, stimme, ordner, aussprache=…)`` schreibt eine WAV in ``ordner``; ``rendern(html, roh)``;
    ``normalisieren(roh, ziel, ton)``; ``pruefen(pfad)`` nennt mindestens ``dauer_s``;
    ``zusammenfuegen(clips, ziel, musik, stumm)``; ``standbild(clip, sekunde, ziel)``; ``werkbank()`` ist die Antwort
    des Arbeiters, ``None`` ohne Arbeiter und ``{}``, wenn sie nicht zu lesen ist; ``speicher_frei()`` in Bytes;
    ``quellen`` liefern Bilder und Clips; ``clip_zuschneiden(quelle, ziel, dauer_s)``;
    ``personen`` liefern die Person der Marke und ihre Lippen-Clips.

    Fuer den Bildfilm: ``bildszene(bild, ebenen, ton, dauer_s, ziel)``; ``karte(zeilen, ziel)`` ist die Quellenkarte als
    Clip; ``abschliessen(film, karte, ziel)`` haengt sie an und legt den Aufdruck ueber alles. Ein Bildpaar rechnet
    ``paarclip(a, b, plan, dauer_s, ziel)`` als stummen Clip; ``paarszene(clip, ebenen, ton, dauer_s, ziel)`` macht
    daraus die Szene."""

    sprechen: Callable[..., Gesprochen]
    rendern: Callable[[Path, Path], None]
    normalisieren: Callable[[Path, Path, Path], None]
    pruefen: Callable[[Path], dict]
    zusammenfuegen: Callable[[list[Path], Path, Path | None, bool], None]
    standbild: Callable[[Path, float, Path], None]
    zaehler: Tageszaehler
    werkbank: Callable[[], dict | None]
    speicher_frei: Callable[[], int]
    schlafen: Callable[[float], None]
    jetzt: Callable[[], datetime]
    stimme_bereit: Callable[[], bool]
    quellen: Quellen
    clip_zuschneiden: Callable[[Path, Path, float], None]
    personen: Personen
    bildszene: Callable[[Path, Sequence[Ebene], Path, float, Path], None]
    karte: Callable[[Sequence[str], Path], None]
    abschliessen: Callable[[Path, Path, Path], None]
    paarclip: Callable[[Path, Path, Paarplan, float, Path], None]
    paarszene: Callable[[Path, Sequence[Ebene], Path, float, Path], None]

    @classmethod
    def echt(cls) -> Bauteile:
        return cls(sprechen=video_stimme.szene_sprechen, rendern=video_rendern.rendern, normalisieren=_normalisieren,
                   pruefen=video_rendern.pruefen, zusammenfuegen=_zusammenfuegen,
                   standbild=WerkbankRenderer().standbild, zaehler=Tageszaehler(), werkbank=_werkbank_fragen,
                   speicher_frei=lambda: psutil.virtual_memory().available, schlafen=time.sleep, jetzt=datetime.now,
                   stimme_bereit=video_stimme.stimme_bereit, quellen=Quellen.echt(),
                   clip_zuschneiden=_clip_zuschneiden, personen=Personen.echt(),
                   bildszene=_bildszene, karte=_karte, abschliessen=_abschliessen,
                   paarclip=_paarclip, paarszene=_paarszene)


def _werkbank_fragen() -> dict | None:
    try:
        with urllib.request.urlopen(WERKBANK_URL, timeout=WERKBANK_ZEITLIMIT_S) as antwort:
            daten = json.loads(antwort.read())
    except urllib.error.URLError as fehler:
        return None if isinstance(fehler.reason, ConnectionRefusedError) else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}
    return daten if isinstance(daten, dict) else {}


def _ffmpeg(args: list[str], satz: str, zeitlimit_s: float = FFMPEG_ZEITLIMIT_S) -> None:
    if video_rendern._lauf(args, zeitlimit_s, None, {**os.environ, "DO_NOT_TRACK": "1"}) != 0:
        raise RenderFehler(satz)


def _ffmpeg_strom(args: list[str], eingabe: bytes | Iterable[bytes], zeitlimit_s: float = STROM_ZEITLIMIT_S) -> None:
    """Wie ``_ffmpeg``, dazu bekommt ffmpeg ``eingabe`` ueber die Standardeingabe, Stueck fuer Stueck: Das naechste
    entsteht erst, wenn das vorige abgenommen ist. Hoert ffmpeg vorher auf, wird nicht weitergerechnet.

    Steht neben ``video_rendern._lauf``, weil das keine Eingabe kennt und auch die Werkbank damit rendert."""
    satz = "Das Bildpaar ließ sich nicht als Clip schreiben."
    programm = shutil.which(args[0])
    if programm is None:
        raise RenderFehler(f"Programm {args[0]} nicht gefunden.")
    eigene = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    ganz, abgelaufen = True, threading.Event()
    with tempfile.TemporaryFile() as ausgabe:
        try:
            kind = subprocess.Popen([programm, *args[1:]], stdin=subprocess.PIPE, stdout=ausgabe,
                                    stderr=subprocess.STDOUT, env={**os.environ, "DO_NOT_TRACK": "1"}, **eigene)
        except OSError as fehler:
            LOG.warning("%s liess sich nicht starten (%s)", args[0], type(fehler).__name__)
            raise RenderFehler(satz) from None

        def beenden() -> None:
            abgelaufen.set()
            video_rendern._baum_beenden(kind.pid)

        # Nimmt ffmpeg nichts mehr ab, steht das Schreiben; nur sein Ende loest das.
        uhr = threading.Timer(zeitlimit_s, beenden)
        uhr.start()
        try:
            for stueck in (eingabe,) if isinstance(eingabe, bytes) else eingabe:
                try:
                    kind.stdin.write(stueck)
                except OSError:
                    ganz = False
                    break
            try:
                kind.stdin.close()
            except OSError:
                ganz = False
            code = kind.wait(zeitlimit_s)
        except BaseException as fehler:
            video_rendern._baum_beenden(kind.pid)
            kind.wait(30)
            with contextlib.suppress(OSError):          # im Puffer kann noch ein Rest liegen
                kind.stdin.close()
            if isinstance(fehler, subprocess.TimeoutExpired):
                LOG.warning("%s: Zeitlimit ueberschritten", args[0])
                raise RenderFehler(satz) from None
            raise
        finally:
            uhr.cancel()
    if code != 0 or not ganz:
        LOG.warning("%s endete mit Exit %s%s", args[0], code, ", Zeitlimit ueberschritten" * abgelaufen.is_set())
        raise RenderFehler(satz)


def _normalisieren(roh: Path, ziel: Path, ton: Path) -> None:
    """Einheitsformat mit dem Ton der Szene, damit sich die Clips ohne Neukodierung verbinden lassen."""
    _ffmpeg(video_rendern.normal_argumente(roh.resolve(), ziel.resolve(), ton.resolve()),
            "Der Clip ließ sich nicht normalisieren.")


def _clip_zuschneiden(quelle: Path, ziel: Path, dauer_s: float) -> None:
    """Wie in der Werkbank auf Format und Dauer seines Schritts. Ein zu kurzer Clip laeuft hoechstens
    ``DEHNUNG_MAX``-fach langsamer, den Rest steht sein letztes Bild."""
    clip_s = video_rendern.pruefen(quelle)["dauer_s"]
    faktor = min(DEHNUNG_MAX, max(1.0, dauer_s / clip_s)) if clip_s > 0 else 1.0
    args = video_rendern.clip_argumente(quelle.resolve(), ziel.resolve(), 0.0, dauer_s)
    filter_ort = args.index("-vf") + 1
    args[filter_ort] = f"setpts={faktor:.4f}*PTS,{args[filter_ort]}"
    _ffmpeg(args, "Ein Clip ließ sich nicht zuschneiden.")


def _bildszene(bild: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> None:
    _ffmpeg(bildbau.szene_argumente(bild, ebenen, ton, dauer_s, ziel), "Eine Bildszene ließ sich nicht rendern.")


def _paarclip(a: Path, b: Path, plan: Paarplan, dauer_s: float, ziel: Path) -> None:
    bildpaar.rechnen(a, b, plan, dauer_s, ziel, ffmpeg=_ffmpeg_strom)


def _paarszene(clip: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> None:
    _ffmpeg(bildbau.paarszene_argumente(clip, ebenen, ton, dauer_s, ziel), "Eine Bildszene ließ sich nicht rendern.")


def _karte(zeilen: Sequence[str], ziel: Path) -> None:
    bild = ziel.with_name(f"{ziel.stem}.karte.png")
    try:
        _ffmpeg(bildbau.karte_argumente(bildbau.karte_bild(zeilen, bild), ziel),
                "Die Quellenkarte ließ sich nicht rendern.")
    finally:
        bild.unlink(missing_ok=True)


def _abschliessen(film: Path, karte: Path, ziel: Path) -> None:
    """Kodiert den ganzen Film neu, darum das lange Zeitlimit."""
    bild = ziel.with_name(f"{ziel.stem}.aufdruck.png")
    try:
        _ffmpeg(bildbau.abschluss_argumente(film, karte, bildbau.aufdruck_bild(bild), ziel),
                "Aufdruck und Quellenkarte ließen sich nicht einsetzen.", VERBINDEN_ZEITLIMIT_S)
    finally:
        bild.unlink(missing_ok=True)


def _zusammenfuegen(clips: list[Path], ziel: Path, musik: Path | None, stumm: bool) -> None:
    """Wie die Werkbank. Stille hat keine Lautheit, die sich messen und angleichen liesse: Stumme Clips werden nur
    verbunden, mit denselben Argumenten."""
    if not stumm:
        video_zusammen.zusammenfuegen(clips, ziel, musik)
        return
    liste = ziel.with_name(f"{ziel.stem}.liste.txt")
    try:
        liste.write_text("\n".join(map(video_zusammen._liste_zeile, clips)) + "\n", encoding="utf-8")
        video_zusammen._ffmpeg(video_zusammen.concat_argumente(liste, ziel), VERBINDEN_ZEITLIMIT_S,
                               "Das Verbinden der Clips")
    finally:
        liste.unlink(missing_ok=True)


def stille_sprechen(text: str, ordner: Path) -> Gesprochen:
    """Wie ``video_stimme.szene_sprechen``, nur Stille: ``ordner/stimme.wav`` und die Zeiten je Satz, geschaetzt mit
    150 Woertern je Minute."""
    teile = saetze(text)
    if not teile:
        raise StimmeFehler("Kein Text zum Sprechen.")
    rate = video_stimme.ZIEL_RATE
    pause = round(video_stimme.PAUSE_S * rate)
    ordner.mkdir(parents=True, exist_ok=True)
    wav = ordner / "stimme.wav"
    gesprochen: list[Satz] = []
    ende = 0
    for teil in teile:
        start = ende + pause if gesprochen else 0
        rahmen = round(max(SATZ_MIN_S, len(teil.split()) * 60 / WOERTER_JE_MINUTE) * rate)
        gesprochen.append(Satz(teil, start / rate, rahmen / rate))
        ende = start + rahmen
    with wave.open(str(wav), "wb") as ton:
        ton.setnchannels(1)
        ton.setsampwidth(2)
        ton.setframerate(rate)
        ton.writeframes(bytes(2 * ende))
    return Gesprochen(saetze=gesprochen, engine="stumm", rueckfall=False, wav=wav, dauer_s=ende / rate)

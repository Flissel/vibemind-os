"""Hilfen fuer die Tests der Strich-Reels: ein kleiner Auftrag und erzeugte Aufnahmen. Gesprochen wird nie."""
from __future__ import annotations

import copy
import math
import struct
import wave
from pathlib import Path

from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import strich_lesen, strichfilm, video_stimme

AUFTRAG = {
    "titel": "PROBE  ·  FOLGE 1",
    "thema": "Handy am Esstisch",
    "rollen": {
        "TIM": {"art": "tim", "farbe": [24, 24, 28], "ton": 3},
        "UWE": {"art": "uwe", "farbe": [30, 84, 176], "ton": -1},
        "ERSTER": {"art": "erster", "farbe": [212, 30, 30], "ton": 9, "tempo": 1.08},
    },
    "sketche": [
        {"szene": "tisch",
         "figuren": {"TIM": {"x": 260, "pose": "handy"}, "UWE": {"x": 900}},
         "ablauf": [
             {"wer": "UWE", "text": "Dein Essen wird kalt.", "posen": {"UWE": "zeigen"}},
             {"wer": "TIM", "text": "Gleich. Erst ein Foto.", "posen": {"TIM": "foto_runter"}, "sfx_ende": "klick"},
             {"tafel": "Eine Stunde\nspäter.", "dauer": 0.5, "posen": {"TIM": "tot"}, "x": {"TIM": 700},
              "blick": {"TIM": -1}},
             {"stille": 0.2}]},
        {"szene": "meteor",
         "figuren": {"UWE": {"x": 700}},
         "ablauf": [
             {"wer": "UWE", "text": "Hochkant oder quer?", "posen": {"UWE": "foto_hoch"}},
             {"knall": "BUMM", "dauer": 0.4, "sfx": "bumm"},
             {"wer": "ERSTER", "text": "Erster!", "pause": 0.2, "sfx": "plopp"}],
         "halten": 0.2},
    ],
    "schluss": {"gross": "Das waren {s} Sekunden\ndeines Lebens.", "danach": "Gern geschehen.",
                "frage": "Wie lange scrollst du?", "klein": "Schreib es auf."},
}


def auftrag(**oben) -> dict:
    return {**copy.deepcopy(AUFTRAG), **oben}


def wav_schreiben(pfad: Path, dauer_s: float = 0.4, hz: float = 220.0, rate: int = 24000) -> Path:
    """Ein leiser Ton mit etwas Stille davor und dahinter, wie eine echte Aufnahme."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    n, rand = int(dauer_s * rate), int(0.1 * rate)
    werte = [0] * rand + [int(9000 * math.sin(2 * math.pi * hz * i / rate)) for i in range(n)] + [0] * rand
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(werte)}h", *werte))
    return pfad


def aufnahmen_erzeugen(ordner: Path, a: dict = AUFTRAG) -> dict[str, list[tuple[str, Path]]]:
    """Je Rolle ein Ordner mit einer WAV je Satz und ``saetze.json``, wie strich_stimmen ihn hinterlaesst."""
    for wer, text in strich_lesen.sprecher_texte(a).items():
        liste = []
        for i, satz in enumerate(saetze(text)):
            wav_schreiben(ordner / wer / f"satz-{i:02d}.wav", 0.25 + 0.02 * len(satz), 180 + 40 * i)
            liste.append((satz, f"satz-{i:02d}.wav"))
        strichfilm.aufnahmen_schreiben(ordner / wer, liste)
    return {wer: strichfilm.aufnahmen_lesen(ordner / wer) for wer in strich_lesen.sprecher_texte(a)}


def strich_sprecher(scheitert_bei: int | None = None):
    """Nachbau von video_stimme.szene_sprechen: schreibt je Satz eine erzeugte WAV und zeichnet die Aufrufe auf. Mit
    `scheitert_bei` wirft der so vielte Aufruf (ab 1), nachdem er gezaehlt ist: gesendet, aber ohne Ergebnis."""
    def sprecher(text, stimme, ordner, *, aussprache=None, takt=False, erkenner=None):
        sprecher.gerufen.append((text, stimme))
        if len(sprecher.gerufen) == scheitert_bei:
            raise video_stimme.StimmeFehler("Der Sprech-Dienst antwortete mit Status 500.", elevenlabs=True)
        liste = []
        for i, satz in enumerate(saetze(text), start=1):
            wav_schreiben(ordner / f"satz-{i:02d}.wav", 0.25 + 0.02 * len(satz))
            liste.append(video_stimme.Satz(satz, 0.0, 0.5, aufnahme=f"satz-{i:02d}.wav"))
        return video_stimme.Gesprochen(liste, "elevenlabs", False, ordner / "stimme.wav", 1.0, takt=True)
    sprecher.gerufen = []
    return sprecher

"""Hilfen fuer die Tests der Song-Reels: ein erzeugter Song (Klicks und ein Ton als Stimme) und selbst gemalte Figuren.
Kein Modell, kein Netz, keine echten Daten."""
from __future__ import annotations

import copy
import json
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

RATE = 48000
SEKUNDEN = 14.0
# Schlaege mit leicht schwankendem Abstand, damit ein festes Raster auffiele
SCHLAEGE = [round(0.31 + 0.5 * i + 0.03 * (i % 3) + 0.004 * i, 3) for i in range(26)]
WORTE = [(2.02, 2.3, "Rote"), (2.4, 2.75, "Ampeln"), (2.85, 3.3, "gehen"),
         (4.1, 4.4, "Alle"), (4.5, 5.1, "warten"),
         (5.6, 5.9, "hm"),
         (6.55, 6.9, "Dann"), (7.0, 7.6, "gruen"),
         (8.1, 8.5, "Los"), (8.6, 9.2, "jetzt")]
TEXTZEILEN = [("Rote Ampeln gehen", 2.02, 3.3), ("Alle warten", 4.1, 5.1), ("Keiner weiss warum", None, None),
              ("Dann wird es gruen", 6.55, 7.6), ("Los jetzt", 8.1, 9.2)]
AUFTRAG = {
    "titel": "AMPELLIED",
    "song": "ampellied",
    "rollen": {"saenger": "igel", "partner": "ente", "gaeste": ["frosch"]},
    "schauplatz": "platz",
    "szenen": [{"ab_zeile": 0, "art": "spiel"}, {"ab_zeile": 1, "art": "nah", "wer": "partner", "zeichen": "frage"},
               {"ab_zeile": 2, "art": "tanz"}, {"ab_zeile": 4, "art": "wolke"}],
    "vorspiel": {"art": "party"},
    "schluss": {"gross": "Immer noch rot?", "klein": ["Schreib es auf."], "marke": "Muster"},
}


def auftrag(**oben) -> dict:
    return {**copy.deepcopy(AUFTRAG), **oben}


def wav(pfad: Path, ton: np.ndarray) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(ton, -1, 1) * 32767).astype(np.int16).tobytes())
    return pfad


def song_daten(ordner: Path, **oben) -> dict:
    """Die Antwort des Musik-Space samt Tondateien. Die Stimme klingt durchgehend, auch zwischen den Woertern: dass der
    Mund dort zu bleibt, kommt also nur aus den Wortzeiten."""
    t = np.arange(round(SEKUNDEN * RATE)) / RATE
    klicks = np.zeros(len(t), dtype=np.float32)
    for s in SCHLAEGE:
        i, n = round(s * RATE), 1200
        klicks[i:i + n] += (0.7 * np.exp(-np.arange(n) / 200) * np.sin(2 * np.pi * 1000 * np.arange(n) / RATE))[:len(klicks) - i]
    stimme = (0.25 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    zeilen = [{"text": x, "ab": ab, "bis": bis, "woerter": len(x.split()), "treffer": len(x.split()) if ab else 0,
               "sicher": ab is not None} for x, ab, bis in TEXTZEILEN]
    daten = {"ok": True, "version": 1, "id": "ampellied", "titel": "Ampellied", "sekunden": SEKUNDEN, "bpm": 118.0,
             "song": str(wav(ordner / "ampellied.wav", klicks + stimme)),
             "stimme": str(wav(ordner / "ampellied.stimme.wav", stimme)), "sprache": "de", "schlaege": list(SCHLAEGE),
             "textzeilen": zeilen, "wortzeiten": [{"ab": a, "bis": b, "wort": w} for a, b, w in WORTE],
             "wortzeiten_quelle": "stimme", "fehlt": []}
    return {**daten, **oben}


def figur_malen(ordner: Path, name: str, grund=(0, 220, 0), farbe=(190, 110, 60), **angaben) -> None:
    """Eine gemalte Figur vor Gruen oder Blau mit ihren Angaben."""
    (ordner / "figuren").mkdir(parents=True, exist_ok=True)
    bild = Image.new("RGB", (400, 600), grund)
    d = ImageDraw.Draw(bild)
    d.rectangle((140, 300, 260, 560), fill=(90, 90, 110))
    d.ellipse((80, 60, 320, 320), fill=farbe)
    d.rectangle((160, 240, 240, 250), fill=(20, 10, 10))
    bild.save(ordner / "figuren" / f"{name}.png")
    daten = {"mund": [160, 240, 240, 250], "kopf": [80, 320], "freistellen": "gruen", **angaben}
    (ordner / "figuren" / f"{name}.json").write_text(json.dumps(daten), encoding="utf-8")


def figuren_ordner(ordner: Path) -> Path:
    figur_malen(ordner, "igel")
    figur_malen(ordner, "ente", grund=(0, 0, 230), farbe=(60, 190, 80), freistellen="blau")
    figur_malen(ordner, "frosch", farbe=(200, 60, 90))
    (ordner / "orte").mkdir(exist_ok=True)
    Image.new("RGB", (500, 900), (70, 60, 130)).save(ordner / "orte" / "platz.png")
    return ordner

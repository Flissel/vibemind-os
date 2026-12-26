"""Hilfen fuer die Tests der Vorbild-Uebernahme, Stufe 2: ein gueltiger Skill-Entwurf aus dem Muster der Regie, die
Antwort des Modells dazu und ein gemessener Katalog-Eintrag. Kein Test selbst."""
from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path

from spaces.video.regie.katalog.eintrag import aus_datei, eintrag_lesen, quelle_schreiben
from spaces.video.regie.skills.annahme import TEMPO_MESSWERTE, Entwurf
from spaces.video.regie.skills.skill import MUSTER_SKILL
from spaces.video.regie.uebernahme.antwort import KOEPFE

TEMPO = {"szene_s": {"mittel": 2.0, "min": 2.0, "max": 2.0}, "schnitte_je_minute": 22.5, "woerter_je_minute": 90.0}


def _muster(datei: str) -> str:
    return (MUSTER_SKILL / datei).read_text(encoding="utf-8")


def muster_stil() -> dict:
    return json.loads(_muster("stil.json"))


def stil_mit_messung(messung: dict) -> dict:
    """Das Muster mit genau den fuenf gemessenen Tempo-Stellen."""
    stil = muster_stil()
    for pfad, schluessel in TEMPO_MESSWERTE.items():
        wert: object = messung
        for teil in schluessel:
            wert = wert[teil]                                   # type: ignore[index]
        knoten = stil
        for teil in pfad.split("."):
            knoten = knoten[teil]
        knoten["wert"] = wert
        knoten["herkunft"] = "gemessen"
    return stil


def entwurf(name: str, *, messung: dict | None = None, stil: dict | None = None,
            aendern: Callable[[dict], None] | None = None, skill_md: str | None = None) -> Entwurf:
    """Ein Entwurf, der die Annahme mit ``messung`` (Vorgabe ``TEMPO``) besteht, ausser ``aendern`` macht ihn kaputt."""
    stil = copy.deepcopy(stil) if stil is not None else stil_mit_messung(messung or TEMPO)
    if aendern is not None:
        aendern(stil)
    md = skill_md if skill_md is not None else _muster("SKILL.md").replace("name: muster-erklaer", f"name: {name}")
    return Entwurf(skill_md=md, stil_json=json.dumps(stil, ensure_ascii=False, indent=2) + "\n",
                   stilblatt=_muster("stilblatt.css"))


def antwort(teil: Entwurf) -> str:
    """Die Antwort des Modells mit den drei Kopfzeilen."""
    return "\n".join(f"{kopf}\n{text}" for kopf, text in zip(KOEPFE, (teil.skill_md, teil.stil_json, teil.stilblatt)))


def gemessener_eintrag(ablage: Path, tmp: Path, transkript: str, messung: dict | None = None) -> str:
    """Ein gemessener Katalog-Eintrag ``erklaer-NNN`` in ``ablage``; Rueckgabe das Kuerzel."""
    video = tmp / "vorbild.mp4"
    video.write_bytes(b"\x00" * 64)
    ordner = aus_datei(video, rechte="Eigenes Testvideo.", format="erklaervideo", wurzel=ablage)
    werte = messung or {"version": 1, "dauer_s": 8.0, "szenen": 4, **TEMPO, "woerter": 12, "anteile": [],
                        "bilder": []}
    (ordner / "messung.json").write_text(json.dumps(werte), encoding="utf-8")
    (ordner / "transkript.json").write_text(json.dumps([{"ab_s": 0, "bis_s": 8, "text": transkript}]),
                                            encoding="utf-8")
    quelle_schreiben(ordner, {**eintrag_lesen(ordner), "auswertung": "gemessen"})
    return ordner.name

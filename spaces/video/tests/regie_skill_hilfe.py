"""Testhilfe (kein Test): Kopien des Muster-Skills in einer Ablage unter ``tmp_path``.

Nur fuer Tests; kein Produktmodul importiert diese Datei. Sie darf den Stand ``freigegeben`` schreiben, weil Tests
freigegebene Skills brauchen, aber nur in Kopien, die ein Test in ``tmp_path`` anlegt.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from spaces.video.regie.skills.ablage import skills_ordner
from spaces.video.regie.skills.skill import MUSTER_SKILL


def _json_lesen(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8-sig"))


def _json_schreiben(pfad: Path, daten: dict) -> None:
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def skill_kopieren(ablage: Path, name: str, *, mandant: str = "allgemein", stand: str = "entwurf",
                   art: str | None = None, akzent: str | None = None, grund: str | None = None) -> Path:
    """Kopiert die vier Dateien von ``MUSTER_SKILL`` nach ``<ablage>/skills/<name>/`` und passt an: ``name`` im Kopf
    von ``SKILL.md``; ``mandant`` und ``stand`` in ``herkunft.json``; ``art`` (``fuehrt_zu.art``), ``akzent`` und
    ``grund`` (``aussehen.akzent`` und ``aussehen.grund``) in ``stil.json``, wenn angegeben. Gibt den Ordner zurueck."""
    ziel = skills_ordner(Path(ablage)) / name
    ziel.mkdir(parents=True, exist_ok=True)

    skill_md = (MUSTER_SKILL / "SKILL.md").read_text(encoding="utf-8-sig")
    skill_md, anzahl = re.subn(r"^name: .*$", lambda _: f"name: {json.dumps(name)}", skill_md, count=1, flags=re.M)
    if anzahl != 1:
        raise ValueError("SKILL.md des Musters hat keine Zeile name:")
    (ziel / "SKILL.md").write_text(skill_md, encoding="utf-8", newline="\n")

    stil = _json_lesen(MUSTER_SKILL / "stil.json")
    if art is not None:
        stil["fuehrt_zu"]["art"] = art
    if akzent is not None:
        stil["aussehen"]["akzent"]["wert"] = akzent
    if grund is not None:
        stil["aussehen"]["grund"]["wert"] = grund
    _json_schreiben(ziel / "stil.json", stil)

    herkunft = _json_lesen(MUSTER_SKILL / "herkunft.json")
    herkunft["mandant"] = mandant
    herkunft["stand"] = stand
    _json_schreiben(ziel / "herkunft.json", herkunft)

    stilblatt = (MUSTER_SKILL / "stilblatt.css").read_text(encoding="utf-8-sig")
    (ziel / "stilblatt.css").write_text(stilblatt, encoding="utf-8", newline="\n")
    return ziel

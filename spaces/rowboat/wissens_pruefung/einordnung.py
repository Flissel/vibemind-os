"""Zusatzregeln und Ebenen fuer die Ordnungs-Karte (`karte.py`), ohne Eingriff in die Sync-Kopie `ehl_schema`.

`ehl_schema` muss importierbar sein; `karte.py` legt den Pfad an.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import yaml
from ehl_schema.model import Schema, SchemaError
from ehl_schema.notes import Note, parent_target
from ehl_schema.placement import Resolution
from ehl_schema.profile import Profile, load_profile


def profil_mit_zusatz(profil: Profile, datei: Path, schema: Schema) -> Profile:
    """`profil`, ergaenzt um die Regeln aus `datei`. SchemaError, wenn die Datei fehlt oder unbrauchbar ist."""
    try:
        zusatz = load_profile(str(datei), schema)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as fehler:
        raise SchemaError(f"{datei.name}: {type(fehler).__name__}") from fehler
    return replace(profil, rules=profil.rules + zusatz.rules, exclude=profil.exclude + zusatz.exclude,
                   exclude_raw=profil.exclude_raw + zusatz.exclude_raw)


def ebenen_rechnen(res: Resolution, notes: dict[str, Note]) -> Resolution:
    """Jede Notiz liegt mindestens eine Ebene unter ihrer Eltern-Notiz: max(Ebene des Typs, Eltern + 1).

    Eltern-Notiz ist wie in Rowboat zuerst `parent` aus dem Kopf, sonst die der Karte. Steht `level` im Kopf,
    bleibt es dabei. Ein Kreis endet bei der Notiz, die auf den schon gegangenen Weg zurueckzeigt.
    """
    plaetze = res.placements
    ebenen: dict[str, int] = {}
    for start in sorted(plaetze):
        weg: list[str] = []
        gesehen: set[str] = set()
        pfad: str | None = start
        while pfad in plaetze and pfad not in ebenen and pfad not in gesehen:
            weg.append(pfad)
            gesehen.add(pfad)
            kopf = notes[pfad].front or {}
            if isinstance(kopf.get("level"), int):
                ebenen[pfad] = kopf["level"]
                weg.pop()
                break
            pfad = parent_target(notes[pfad]) or plaetze[pfad].parent
        eltern = ebenen.get(pfad) if pfad is not None else None
        for pfad in reversed(weg):
            eigene = plaetze[pfad].level
            eltern = ebenen[pfad] = eigene if eltern is None else max(eigene, eltern + 1)
    return replace(res, placements={p: replace(platz, level=ebenen[p]) for p, platz in plaetze.items()})

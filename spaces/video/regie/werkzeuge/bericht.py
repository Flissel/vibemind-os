"""Der Bericht eines fertigen Laufs: ``bericht.md`` fuer den Betreiber, ``bericht.json`` mit denselben Angaben.

Das Ergebnis steht vorn, dann Skill, Befund, Aufrufe, Dauer, Stimme und Hinweise. Alles kommt aus dem Ordner des Laufs;
ein zweites Schreiben ergibt denselben Text.
"""

from __future__ import annotations

import json
from typing import Any

from .bauen import ENGINE_NAMEN
from .befund import NICHT_GEPRUEFT, OHNE_SKILL
from .lauf import (BAUEN, GLIEDERUNG, KONZEPT, PROTOKOLL_DATEI, PRUEFUNG, SZENEN, ZUSAMMENFUEGEN, Lauf, LaufFehler)
from .vertonen import VERTONT_VON
from .vorgaben import material, vorgaben

BERICHT_TEXT, BERICHT_DATEN = "bericht.md", "bericht.json"
WORTLAUT = "Der Wortlaut ist nicht deterministisch, Aufbau und Aussehen kommen aus dem Skill."
WORTLAUT_OHNE_SKILL = "Der Wortlaut ist nicht deterministisch, und ohne Skill ist es auch der Aufbau nicht."

_SCHRITTE = {KONZEPT: "Schreiben", GLIEDERUNG: "Schreiben", SZENEN: "Schreiben", BAUEN: "Bauen", PRUEFUNG: "Prüfen",
             ZUSAMMENFUEGEN: "Zusammenfügen"}
_URTEILE = {NICHT_GEPRUEFT: "nicht geprüft", OHNE_SKILL: "ohne Skill"}


def schreiben(lauf: Lauf) -> None:
    """Legt beide Dateien ab. ``LaufFehler``, wenn der Lauf noch kein Video hat oder sie sich nicht schreiben
    lassen."""
    daten = _daten(lauf)
    lauf.schreiben_json(BERICHT_DATEN, daten)
    try:
        lauf.pfad(BERICHT_TEXT).write_text(_text(daten), encoding="utf-8", newline="\n")
    except OSError as ausnahme:
        raise LaufFehler("Der Bericht ließ sich nicht schreiben.") from ausnahme


def _dauer_je_schritt(lauf: Lauf) -> dict[str, float]:
    """Sekunden je Schritt aus dem Protokoll, ueber alle Starts zusammen."""
    try:
        zeilen = lauf.pfad(PROTOKOLL_DATEI).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return {}
    dauer: dict[str, float] = {}
    for zeile in zeilen:
        try:
            eintrag = json.loads(zeile)
            if eintrag["art"] == "schritt":
                name = _SCHRITTE[eintrag["schritt"]]
                dauer[name] = round(dauer.get(name, 0.0) + eintrag["dauer_s"], 1)
        except (ValueError, KeyError, TypeError):       # leer oder abgerissen
            continue
    return dauer


def _daten(lauf: Lauf) -> dict[str, Any]:
    video, stand, vorgabe = lauf.lesen_json("video.json"), lauf.stand(), vorgaben(lauf)
    if video is None or not stand["befunde"]:
        raise LaufFehler("Für einen Bericht fehlt noch das Video.")
    befund = stand["befunde"][-1]
    engines = {ENGINE_NAMEN.get(szene["clip"]["engine"], szene["clip"]["engine"]) for szene in stand["szenen"]}
    return {
        "lauf": lauf.kennung, "marke": lauf.daten.mandant, "trocken": bool(stand.get("trocken")), "video": video,
        "vertont_von": stand.get(VERTONT_VON),
        "skill": vorgabe["skill"],
        "befund": {feld: befund[feld] for feld in ("konzept", "skill", "aussehen", "offen")},
        "nachgebessert": [szene["nr"] for szene in stand["szenen"] if szene["runde"] == 1],
        "szenen": len(stand["szenen"]), "aufrufe": stand["aufrufe"], "dauer_je_schritt": _dauer_je_schritt(lauf),
        "stimme": "stumm" if lauf.daten.stimme == "stumm" else f"{vorgabe['stimme']} ({', '.join(sorted(engines))})",
        "hinweise": list(dict.fromkeys(vorgabe["hinweise"] + material(lauf).hinweise + video["hinweise"])),
    }


def _zeit(sekunden: float) -> str:
    minuten, rest = divmod(round(sekunden), 60)
    return f"{minuten}:{rest:02d} Minuten"


def _punkte(saetze: list[str]) -> list[str]:
    """Je Satz eine Zeile; auch ein Satz des Modells kann so keine Ueberschrift werden."""
    return [f"- {' '.join(satz.split())}" for satz in saetze]


def _text(daten: dict[str, Any]) -> str:
    video, skill, befund = daten["video"], daten["skill"], daten["befund"]
    if daten["trocken"]:
        kopf = ["# Trockenlauf", "", "Die Texte sind Muster, kein Modell hat geschrieben oder geprüft.", ""]
    else:
        kopf = ["# Video fertig", ""]
    kopf += [f"- Datei: {video['datei']}", f"- Dauer: {_zeit(video['dauer_s'])}, {daten['szenen']} Szenen",
             f"- Probe: {'ja, nicht zum Veröffentlichen' if video['probe'] else 'nein'}",
             f"- Lauf: {daten['lauf']}, Marke {daten['marke']}"]
    if daten["vertont_von"] is not None:
        kopf.append(f"- Vertonte Fassung von Lauf {daten['vertont_von']}: Texte und Befund stammen von dort")
    if skill is None:
        wahl = ["Kein Video-Skill.", "", WORTLAUT_OHNE_SKILL]
    else:
        wahl = [f"{skill['name']}, Stufe {skill['stufe']} der Zuordnung: {skill['grund']}", "", WORTLAUT]
    urteil = [f"- {name}: {_URTEILE.get(befund[feld], befund[feld])}"
              for name, feld in (("Konzept", "konzept"), ("Video-Skill", "skill"), ("Aussehen", "aussehen"))]
    if daten["nachgebessert"]:
        urteil.append(f"- Nachgebessert: Szene {', '.join(map(str, daten['nachgebessert']))}")
    offen = _punkte(befund["offen"]) or ["Nichts offen."]
    dauer = [f"- {name}: {_zeit(sekunden)}" for name, sekunden in daten["dauer_je_schritt"].items()]
    zeilen = [*kopf, "", "## Skill", "", *wahl, "", "## Befund", "", *urteil, "", "Offene Punkte:", "", *offen, "",
              "## Aufwand", "", f"- Aufrufe: Regie {daten['aufrufe']['regie']}, Prüfer {daten['aufrufe']['pruefer']}",
              *dauer, f"- Stimme: {daten['stimme']}"]
    if daten["hinweise"]:
        zeilen += ["", "## Hinweise", "", *_punkte(daten["hinweise"])]
    return "\n".join(zeilen) + "\n"

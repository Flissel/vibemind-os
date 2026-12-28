"""Vertonen: Aus einem fertigen stummen Lauf wird ein eigener Lauf mit Stimme, mit woertlich denselben Texten.

Uebernommen werden Auftrag, Konzept, Gliederung, Szenentexte, Befunde und Vorgaben. Clips nicht: Die Folien richten sich
nach den Satzzeiten, mit einer Stimme muss also jede Szene neu gebaut werden. Danach fehlt nur noch das Bauen, der neue
Lauf ruft kein Modell. Bilder und Clips der Einschuebe kommen samt Bestellbuch mit. Der erste Lauf wird nur gelesen.

Mit Fachquellen kommt auch die Aussagenliste mit. Sie gilt nur fuer die Fassungen, aus denen sie entstand: Hat sich
seither eine Quelle geaendert, endet der Start der Vertonung in ``vorbereiten``, bevor etwas gesprochen ist.
"""

from __future__ import annotations

import copy
import dataclasses
import shutil
from typing import Any

from . import medien
from .lauf import FERTIG, VERTONT_VON, Lauf, LaufFehler, _einzeilig
from .texte import KONZEPT_DATEI, KONZEPT_SEITE, STUFENNAME_MAX
from .vorgaben import MATERIAL_DATEI, VORGABEN_DATEI, Bausteine, stimme_der_marke, vorgaben


def anlegen(quelle: Lauf, bausteine: Bausteine, schilder: dict[int, str]) -> tuple[Lauf, dict[str, str]]:
    """Legt den neuen Lauf an und gibt ihn mit den geaenderten Abschnittsnamen (alt: neu) zurueck; gesprochen und gebaut
    wird noch nichts. ``schilder`` nennt je Szene den neuen Namen ihres Abschnitts, wie er als Schild auf der Folie
    steht. ``LaufFehler``, wenn sich der Lauf nicht vertonen laesst; dann entsteht kein Ordner."""
    alt = _pruefen(quelle)
    namen = _namen(alt, schilder)
    stimme = stimme_der_marke(quelle.daten.mandant, bausteine)
    vorgabe, material = vorgaben(quelle), quelle.lesen_json(MATERIAL_DATEI)
    if material is None:
        raise LaufFehler("Dem Lauf fehlt sein Material, er lässt sich nicht vertonen.")
    medien.bestellungen(quelle)                         # ein kaputtes Bestellbuch meldet sich hier

    neu = Lauf.anlegen(dataclasses.replace(quelle.daten, stimme="setup"))
    try:
        neu.schreiben_json(MATERIAL_DATEI, material)
        neu.schreiben_json(VORGABEN_DATEI, vorgabe | {"stimme": stimme})
        for name in (KONZEPT_DATEI, KONZEPT_SEITE):     # fehlen bei einem Konzept des Betreibers
            if quelle.pfad(name).is_file():
                shutil.copyfile(quelle.pfad(name), neu.pfad(name))
        medien.kopieren(quelle, neu)
        neu.aendern(lambda stand: stand.update(_uebernehmen(alt, namen), **{VERTONT_VON: quelle.kennung}))
    except BaseException:                               # ein halber Lauf saehe aus wie ein neuer
        shutil.rmtree(neu.ordner, ignore_errors=True)
        raise
    neu.protokoll("vertont", von=quelle.kennung, schilder=namen)
    return neu, namen


def _pruefen(quelle: Lauf) -> dict[str, Any]:
    stand = quelle.stand()
    if stand.get("trocken"):
        raise LaufFehler("Das ist ein Trockenlauf mit Mustertexten, er lässt sich nicht vertonen.")
    if quelle.daten.stimme != "stumm":
        raise LaufFehler("Dieser Lauf hat schon eine Stimme.")
    if stand["halt"] is not None or quelle.schritt() != FERTIG:
        raise LaufFehler("Vertonen geht erst, wenn der stumme Lauf fertig ist.")
    return stand


def _namen(stand: dict[str, Any], schilder: dict[int, str]) -> dict[str, str]:
    """Je geaendertem Abschnitt der alte und der neue Name."""
    stufe_von = {szene["nr"]: szene["stufe"] for szene in stand["szenen"]}
    namen: dict[str, str] = {}
    for nr, roh in schilder.items():
        name = roh.strip()
        if nr not in stufe_von:
            raise LaufFehler(f"Szene {nr} gibt es in diesem Lauf nicht.")
        if not 1 <= len(name) <= STUFENNAME_MAX or not _einzeilig(name):
            raise LaufFehler(f"Ein Schild hat 1 bis {STUFENNAME_MAX} Zeichen und keine Steuerzeichen.")
        if namen.setdefault(stufe_von[nr], name) != name:
            raise LaufFehler(f"Der Abschnitt von Szene {nr} bekäme zwei verschiedene Schilder.")
    danach = [namen.get(stufe["name"], stufe["name"]) for stufe in stand["gliederung"]["stufen"]]
    for name in namen.values():
        if danach.count(name) > 1:          # der Zaehler auf der Folie findet den Abschnitt ueber seinen Namen
            raise LaufFehler(f"Ein anderer Abschnitt heißt schon „{name}“.")
    return namen


def _uebernehmen(alt: dict[str, Any], namen: dict[str, str]) -> dict[str, Any]:
    gliederung, szenen = copy.deepcopy(alt["gliederung"]), copy.deepcopy(alt["szenen"])
    for stufe in gliederung["stufen"]:
        stufe["name"] = namen.get(stufe["name"], stufe["name"])
    for szene in szenen:
        szene.update(stufe=namen.get(szene["stufe"], szene["stufe"]), clip=None, bilder_gezeigt=0)
    return {"konzept": alt["konzept"], "konzept_frei": alt["konzept_frei"], "gliederung": gliederung, "szenen": szenen,
            "befunde": alt["befunde"], "trocken": False} | (
                {"aussagen": alt["aussagen"]} if "aussagen" in alt else {})

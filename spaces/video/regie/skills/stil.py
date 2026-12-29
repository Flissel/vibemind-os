"""Pruefung von ``stil.json`` eines Video-Skills und seines Bauplans.

``stil_pruefen`` prueft zuerst gegen ``schema/stil.schema.json`` (Draft 2020-12) und nur wenn das besteht die
Programmregeln, die ein Schema nicht ausdruecken kann. ``bauplan_pruefen`` enthaelt nur die Regeln B1-B9 fuer den
Bauplan und setzt dessen Schema-Form voraus; Zusatzschluessel wie ``nr`` stoeren nicht, damit derselbe Pruefer auch
den skalierten Bauplan eines Auftrags nimmt.

Jeder Fehler ist ein Satz. Saetze des Schemas lauten ``stil.json <pfad>: <meldung>``; Programmregeln beginnen mit
``stil.json:``, ``Bauplan Szene <n>:`` (n ab 1, nach Position) oder ``Bauplan:`` fuer den ganzen Bauplan.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from collections.abc import Mapping
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from spaces.marketing.claw.schriften import REGISTER

from .grenzen import FORMAT_STUFE_1, VIELFALT_VORLAGEN, ZIEL_TOLERANZ, woerter_fuer

SCHEMA_DATEI = Path(__file__).resolve().parent / "schema" / "stil.schema.json"
ANTEIL_TOLERANZ = 0.02
MELDUNG_MAX = 200
_GLEITKOMMA_SPIEL = 1e-9                                # 0.98 - 1 ist in Gleitkomma etwas mehr als 0.02
_ZIEL_TOLERANZ_GENAU = Fraction(str(ZIEL_TOLERANZ))     # 1/10 ohne Rundungsfehler
_ZAHLWORT = {2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs"}


@lru_cache(maxsize=1)
def _schema_text() -> str:
    return SCHEMA_DATEI.read_text(encoding="utf-8-sig")


def stil_schema() -> dict:
    """Das Schema von ``stil.json`` als frische Kopie."""
    return json.loads(_schema_text())


@lru_cache(maxsize=1)
def _pruefer() -> Draft202012Validator:
    schema = stil_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _pfad_schluessel(fehler: ValidationError) -> tuple[tuple[bool, Any], ...]:
    return tuple((isinstance(teil, str), teil) for teil in fehler.absolute_path)


_LAENGEN = {"minItems": ("minItems", "maxItems", "Einträge"), "maxItems": ("minItems", "maxItems", "Einträge"),
            "minLength": ("minLength", "maxLength", "Zeichen"), "maxLength": ("minLength", "maxLength", "Zeichen")}


def _meldung(fehler: ValidationError) -> str:
    """Meldung des Schemas. Laengenfehler nennen Laenge und erlaubte Spanne statt den Wert zu wiederholen; andere
    zu lange Meldungen werden auf die verletzte Regel gekuerzt."""
    laenge = _LAENGEN.get(str(fehler.validator))
    if laenge is not None and isinstance(fehler.schema, dict) and hasattr(fehler.instance, "__len__"):
        unten, oben = fehler.schema.get(laenge[0]), fehler.schema.get(laenge[1])
        if unten is not None and oben is not None:
            erlaubt = f"erlaubt sind {unten} bis {oben}"
        elif unten is not None:
            erlaubt = f"erlaubt sind mindestens {unten}"
        else:
            erlaubt = f"erlaubt sind höchstens {oben}"
        return f"hat {len(fehler.instance)} {laenge[2]}, {erlaubt}."
    if len(fehler.message) <= MELDUNG_MAX:
        return fehler.message
    return f"verletzt {fehler.validator} {json.dumps(fehler.validator_value, ensure_ascii=False)[:MELDUNG_MAX]}"


def _schema_fehler(stil: object) -> list[str]:
    fehler = sorted(_pruefer().iter_errors(stil), key=lambda f: (_pfad_schluessel(f), f.message))
    return [f"stil.json {f.json_path}: {_meldung(f)}" for f in fehler]


def stil_pruefen(stil: object) -> list[str]:
    """Fehlersaetze zu ``stil.json``; leer heisst gut. Erst das Schema, dann die Programmregeln. Wirft nie."""
    try:
        fehler = _schema_fehler(stil)
    except Exception as ausnahme:   # noqa: BLE001 - die Pruefung meldet, statt zu werfen
        return [f"stil.json: nicht pruefbar ({type(ausnahme).__name__})"]
    if fehler:
        return fehler
    assert isinstance(stil, dict)
    return _stil_regeln(stil) + bauplan_pruefen(stil["bauplan"])


def bildstil(stil: Mapping[str, Any]) -> dict[str, Any] | None:
    """Die Stilvorlage fuer den Bildfilm aus einem geprueften ``stil`` als eigene Kopie; ``None``, wenn er keine
    traegt."""
    return copy.deepcopy(stil.get("bildstil"))


def _muster_fehler(knoten: dict, wert: object, pfad: str, schema: dict) -> list[str]:
    """Das Schema prueft ``pattern`` mit ``re.search``; dort passt ``$`` auch vor einem Zeilenumbruch am Ende.
    Hier muss jeder Text mit Muster es ganz erfuellen (``fullmatch``), weil Dateinamen und CSS daraus entstehen."""
    while "$ref" in knoten:
        knoten = schema["$defs"][knoten["$ref"].rsplit("/", 1)[-1]]
    fehler: list[str] = []
    muster = knoten.get("pattern")
    if isinstance(wert, str) and isinstance(muster, str) and not re.fullmatch(muster, wert):
        fehler.append(f"stil.json: {pfad} {wert!r} erfüllt das Muster {muster} nicht ganz (Zeichen am Ende?).")
    if isinstance(wert, dict):
        for schluessel, unter in knoten.get("properties", {}).items():
            if schluessel in wert:
                fehler += _muster_fehler(unter, wert[schluessel], f"{pfad}.{schluessel}", schema)
    elif isinstance(wert, list) and isinstance(knoten.get("items"), dict):
        for i, eintrag in enumerate(wert):
            fehler += _muster_fehler(knoten["items"], eintrag, f"{pfad}[{i}]", schema)
    return fehler


def _stil_regeln(stil: dict) -> list[str]:
    schema = _pruefer().schema
    fehler: list[str] = _muster_fehler(schema, stil, "$", schema)
    if stil["format"] != FORMAT_STUFE_1:                                                     # R1
        fehler.append(f"stil.json: format {stil['format']} ist in Stufe 1 noch nicht gebaut.")
    for schluessel in ("schrift_anzeige", "schrift_text"):                                   # R2
        schrift = stil["aussehen"][schluessel]["wert"]
        if schrift not in REGISTER:
            fehler.append(f"stil.json: Schrift {schrift!r} in aussehen.{schluessel} steht nicht im Register der "
                          f"Werkbank ({', '.join(sorted(REGISTER))}).")
    szene_s = {k: stil["tempo"]["szene_s"][k]["wert"] for k in ("min", "mittel", "max")}       # R3
    if not szene_s["min"] <= szene_s["mittel"] <= szene_s["max"]:
        fehler.append(f"stil.json: tempo.szene_s verlangt min <= mittel <= max, hat {szene_s['min']}, "
                      f"{szene_s['mittel']}, {szene_s['max']}.")
    abschnitte = stil["aufbau"]["abschnitte"]["wert"]                                         # R4
    if abschnitte:
        summe = sum(a["anteil"] for a in abschnitte)
        if abs(summe - 1) > ANTEIL_TOLERANZ + _GLEITKOMMA_SPIEL:     # genau auf der Grenze ist erlaubt
            fehler.append(f"stil.json: die Anteile in aufbau.abschnitte ergeben {summe:.2f} statt 1.")
    rollen = {platz["rolle"] for platz in stil["bauplan"]["szenen"]}
    for stelle in stil["bewegtbild"]["stellen"]["wert"]:
        if stelle["rolle"] not in rollen:
            fehler.append(f"stil.json: die Bewegtbild-Stelle {stelle['rolle']} kommt im Bauplan nicht vor.")
    vorlage = bildstil(stil)
    return fehler if vorlage is None else fehler + _bildstil_regeln(vorlage)


def _bildstil_regeln(vorlage: dict[str, Any]) -> list[str]:
    fehler: list[str] = []
    texte = {stelle: vorlage[stelle] for stelle in ("bild_rahmen", "clip_rahmen")}
    texte |= {f"verbote[{i}]": verbot for i, verbot in enumerate(vorlage["verbote"])}
    for stelle, text in texte.items():                                                       # R5
        if not text.strip():
            fehler.append(f"stil.json: bildstil.{stelle} ist leer.")
        elif any(unicodedata.category(z) in ("Cc", "Zl", "Zp") for z in text):
            fehler.append(f"stil.json: bildstil.{stelle} muss einzeilig sein, ohne Umbrüche und Steuerzeichen.")
        if "<<<" in text or ">>>" in text:      # so beginnen und enden die Zaeune um fremden Text
            fehler.append(f"stil.json: bildstil.{stelle} darf <<< und >>> nicht enthalten.")
    verbote = [" ".join(verbot.split()).casefold() for verbot in vorlage["verbote"] if verbot.strip()]      # R6
    if len(set(verbote)) < len(verbote):
        fehler.append("stil.json: bildstil.verbote nennt einen Eintrag doppelt.")
    return fehler


def bauplan_pruefen(bauplan: dict) -> list[str]:
    """Programmregeln B1-B9 fuer einen Bauplan in Schema-Form; leer heisst gut."""
    fehler: list[str] = []
    szenen: list[dict] = bauplan["szenen"]
    letzte = len(szenen)
    vorher: list[str] | None = None
    for n, platz in enumerate(szenen, start=1):
        anfang = f"Bauplan Szene {n}:"
        woerter, dauer, folien = platz["woerter"], platz["dauer_s"], list(platz["folien"])
        if woerter["min"] > woerter["max"]:                                                    # B1
            fehler.append(f"{anfang} Wortspanne {woerter['min']}-{woerter['max']} ist verkehrt (min > max).")
        elif not woerter["min"] <= woerter_fuer(dauer) <= woerter["max"]:                      # B2
            fehler.append(f"{anfang} Wortspanne {woerter['min']}-{woerter['max']} passt nicht zur Dauer {dauer} s "
                          f"({woerter_fuer(dauer)} Wörter).")
        if len(set(folien)) < 2:                                                              # B3
            fehler.append(f"{anfang} die Folienfolge braucht mindestens zwei verschiedene Folien.")
        if vorher is not None and folien == vorher:                                           # B4
            fehler.append(f"{anfang} dieselbe Folienfolge wie Szene {n - 1} ({', '.join(folien)}).")
        if platz["bildart"] == "clip" and folien[0] != "titel":                                # B7
            fehler.append(f"{anfang} bildart clip verlangt titel als erste Folie.")
        for i, folie in enumerate(folien):                                                    # B8
            if folie == "ausgaenge" and not (n == letzte and i == len(folien) - 1):
                fehler.append(f"{anfang} ausgaenge darf nur die letzte Folie der letzten Szene sein.")
        vorher = folien
    verschiedene = {folie for platz in szenen for folie in platz["folien"]}                    # B5
    if len(verschiedene) < VIELFALT_VORLAGEN:
        wort = _ZAHLWORT.get(VIELFALT_VORLAGEN, str(VIELFALT_VORLAGEN))
        fehler.append(f"Bauplan: über alle Szenen nur {len(verschiedene)} Folien ({', '.join(sorted(verschiedene))});"
                      f" verlangt sind mindestens {wort} verschiedene.")
    ziel, summe = bauplan["ziel_s"], sum(platz["dauer_s"] for platz in szenen)                  # B6
    if abs(Fraction(summe) - Fraction(ziel)) > _ZIEL_TOLERANZ_GENAU * Fraction(ziel):   # exakt, Grenze erlaubt
        fehler.append(f"Bauplan: die Szenen dauern zusammen {summe} s, die Ziel-Länge ist {ziel} s "
                      f"(erlaubt ± {ZIEL_TOLERANZ:.0%}).")
    rollen = {platz["rolle"] for platz in szenen}                                             # B9
    for rolle in bauplan["wiederholbar"]:
        if rolle not in rollen:
            fehler.append(f"Bauplan: wiederholbar nennt die Rolle {rolle}, die in keiner Szene vorkommt.")
    return fehler

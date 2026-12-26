"""Antwort des Modells fuer einen Skill-Entwurf zerlegen (Stufe 2, Schritt 6b), ohne Modell.

Die Antwort ist fremder Text. Sie besteht hier nur, wenn sie genau aus den drei Abschnitten ``KOEPFE`` in dieser
Reihenfolge besteht, jeder eingeleitet von seiner Kopfzeile allein auf einer Zeile (genau so geschrieben, ohne
Leerzeichen davor). Abgelehnt wird mit festen Saetzen: Text vor der ersten Kopfzeile; ein fehlender, doppelter oder
vertauschter Abschnitt; jede andere Zeile, die wie eine Kopfzeile aussieht (``=== … ===``); ein leerer Abschnitt; ein
Abschnitt, der in einen Codeblock gehuellt ist (erste oder letzte Zeile ein Zaun aus Backticks). Leerzeilen am Rand
eines Abschnitts und der ganzen Antwort zaehlen nicht; ``\\r\\n`` wird zu ``\\n``. Nacharbeit 5: Laenger als
``modell.ANTWORT_MAX`` Zeichen oder mit einem einzelnen Surrogat: abgelehnt. Genau ein BOM vor der ersten Kopfzeile
wird entfernt; jedes weitere (auch am Anfang eines Abschnitts) lehnt die Antwort ab, damit nie zweimal entfernt wird
und die Pruefsumme des eigenen Entwurfs dieselben Texte sieht, die die Annahme schreibt.

Ob die drei Texte als Skill taugen, prueft danach allein ``annahme.entwurf_pruefen``. Kein Satz hier wiederholt Text
der Antwort.
"""
from __future__ import annotations

import re

from spaces.video.regie.skills.annahme import Entwurf

from .modell import ANTWORT_MAX

DATEIEN = ("SKILL.md", "stil.json", "stilblatt.css")
KOEPFE = tuple(f"=== {datei} ===" for datei in DATEIEN)
_KOPFARTIG = re.compile(r"\s*===.*===\s*")
_ZAUN = re.compile(r"\s*(```|~~~)")

SATZ_KEIN_TEXT = "Die Antwort ist leer oder kein Text."
SATZ_DAVOR = "Vor der ersten Kopfzeile darf nichts stehen."
SATZ_KOEPFE = ("Die Antwort muss genau die drei Abschnitte " + ", ".join(KOEPFE)
               + " in dieser Reihenfolge haben, jeden genau einmal.")
SATZ_FREMDER_KOPF = ("Die Antwort enthält eine Zeile, die wie eine Kopfzeile aussieht, aber keine der drei ist "
                     "(genau so geschrieben, ohne Leerzeichen davor).")
SATZ_LEER = "Der Abschnitt {} ist leer."
SATZ_UMHUELLT = ("Ein Abschnitt ist in einen Codeblock gehüllt; jede Datei steht roh unter ihrer Kopfzeile, ohne "
                 "Zäune aus Backticks.")
SATZ_GROSS = f"Die Antwort ist länger als {ANTWORT_MAX} Zeichen."
SATZ_ZEICHEN = "Die Antwort enthält Zeichen, die kein gültiger Text sind."
SATZ_BOM = "Ein Abschnitt beginnt mit einem Byte-Order-Mark; jede Datei steht ohne ihn unter ihrer Kopfzeile."
EIGENE_SAETZE = frozenset({SATZ_KEIN_TEXT, SATZ_DAVOR, SATZ_KOEPFE, SATZ_FREMDER_KOPF, SATZ_UMHUELLT, SATZ_GROSS,
                           SATZ_ZEICHEN, SATZ_BOM, *(SATZ_LEER.format(datei) for datei in DATEIEN)})
_BOM = "\ufeff"


def _umhuellt(inhalt: str) -> bool:
    zeilen = [z for z in inhalt.split("\n") if z.strip()]
    return bool(zeilen) and (_ZAUN.match(zeilen[0]) is not None or _ZAUN.match(zeilen[-1]) is not None)


def zerlegen(text: str) -> tuple[Entwurf | None, list[str]]:
    """``(Entwurf, [])``, wenn ``text`` genau die drei Abschnitte hat; sonst ``(None, Saetze)``. Wirft nie."""
    if not isinstance(text, str) or not text.strip():
        return None, [SATZ_KEIN_TEXT]
    if len(text) > ANTWORT_MAX:
        return None, [SATZ_GROSS]
    try:
        text.encode("utf-8")                         # ein einzelnes Surrogat ist kein Text
    except UnicodeEncodeError:
        return None, [SATZ_ZEICHEN]
    text = text.removeprefix(_BOM)                   # genau ein BOM vor der ersten Kopfzeile, nie mehr
    zeilen = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    koepfe: list[tuple[int, str]] = []
    fehler: list[str] = []
    for nummer, zeile in enumerate(zeilen):
        if zeile.rstrip(" \t") in KOEPFE and not zeile[:1].isspace():
            koepfe.append((nummer, zeile.rstrip(" \t")))
        elif _KOPFARTIG.fullmatch(zeile):
            fehler.append(SATZ_FREMDER_KOPF)
    if [kopf for _, kopf in koepfe] != list(KOEPFE):
        fehler.append(SATZ_KOEPFE)
    elif "\n".join(zeilen[:koepfe[0][0]]).strip():
        fehler.append(SATZ_DAVOR)
    if fehler:
        return None, list(dict.fromkeys(fehler))
    enden = [nummer for nummer, _ in koepfe[1:]] + [len(zeilen)]
    inhalte: list[str] = []
    for (anfang, _), ende, datei in zip(koepfe, enden, DATEIEN):
        inhalt = "\n".join(zeilen[anfang + 1:ende]).strip("\n")
        if not inhalt.strip():
            fehler.append(SATZ_LEER.format(datei))
        elif inhalt.lstrip(" \t\n").startswith(_BOM):
            fehler.append(SATZ_BOM)
        elif _umhuellt(inhalt):
            fehler.append(SATZ_UMHUELLT)
        inhalte.append(inhalt.rstrip() + "\n")
    if fehler:
        return None, list(dict.fromkeys(fehler))
    return Entwurf(skill_md=inhalte[0], stil_json=inhalte[1], stilblatt=inhalte[2]), []

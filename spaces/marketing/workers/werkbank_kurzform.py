"""Kurzform der Video-Werkbank (Stufe B, 23.12.2026): aus einem geprueften Kurzvideo-Konzept (Version 2, siehe
``kurzvideo_lesen``) werden Gliederung, Szenen und Bildschritte im Hochformat, ohne Modell.

Reines Modul: keine Ein- und Ausgabe, kein Netz, keine Datenbank. Importiert nur ``claw.video_saetze`` (Satztrenner
der Werkbank), ``claw.werkbank_grenzen`` und ``workers.kurzvideo_lesen`` (``bildfolge``).

Oeffentlich:

- ``szenen_packen(n)``: Abschnittsindizes (ab 0) je Szene; ``k = ceil(n / 4)`` Szenen, so gleich gross wie moeglich,
  die vorderen bekommen den Rest. Dieselbe Eingabe ergibt dieselben Szenen.
- ``stelle(worte_je_satz, wort)``: Satz im Abschnitt und Wort im Satz zu einer Wortnummer (ab 0) des Abschnitts.
- ``bewegungen(spannen)``: Kamerafahrt je Bildszene. Ein Bild, das weniger als ``NAH_WORTE`` Woerter steht, faehrt
  ``nah``; die uebrigen wechseln ``rein``, ``raus``, gezaehlt ueber das ganze Video ohne Neubeginn (das erste
  ``rein``). ``nah`` und andere Vorlagen (``None``) zaehlen nicht mit.
- ``motiv_datei(auftrag, abschnitt, bild)``: Naht zu Stufe C (Bilder aus Motiven); gibt heute immer ``None``.
- ``bauen(auftrag, kurzvideo) -> Kurzform``: setzt ein geprueftes Konzept voraus und prueft selbst nichts; nur ein
  Fehlersatz aus ``bildfolge`` (Fehler des Aufrufers) wirft ``ValueError``. Die Eingabe bleibt unveraendert.

Regeln fuer ``bauen`` je Abschnitt (Nummer ab 1), Bilder = der Abschnitt und seine ``weitere``:

1. ``avatar`` -> Vorlage ``avatar``; ``folie`` -> die Folienart mit ihren ``felder``; ``bild`` mit ``datei`` ->
   ``bildszene``; ``clip`` mit eigener ``.mp4`` (ohne ``bewegung``) -> ``clipszene``; ``clip`` mit ``bewegung``
   (Ersatzbild 2) -> wie ``bild`` mit seinem Startbild.
2. ``motiv`` -> ``motiv_datei(...)``. Ist das ``None`` (Ersatzbild 1), wird das erste Bild eines Abschnitts zum Schritt
   ``avatar``, ein weiteres Bild entfaellt (das Bild davor steht laenger). Beides zaehlt in ``fehlend``.
3. ``ab_satz`` ist der Satz in der Szene (Saetze der Abschnitte davor plus Satz im Abschnitt); ``ab_wort`` steht nur,
   wenn das Bild mitten im Satz beginnt.
4. ``schlagwort`` und ``unterzeile`` des Abschnitts stehen am ersten Schritt, nur bei ``bildszene``, ``avatar`` und
   ``clipszene``.
5. ``bewegung`` nur an ``bildszene``; die Spanne reicht bis zum naechsten verbliebenen Schritt des Abschnitts oder
   bis zu seinem Ende (nach dem Wegfallen gezaehlt).
"""
from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass

from spaces.marketing.claw.video_saetze import saetze, woerter
from spaces.marketing.claw.werkbank_grenzen import KURZ_ABSCHNITTE_JE_SZENE, NAH_WORTE
from spaces.marketing.workers.kurzvideo_lesen import bildfolge

STUFE = "Kurzvideo"
BILDART = "slide"
KURZ_WORTE = 8                                    # so viele Woerter des ersten "sagt" nennt "kurz"
_MIT_SCHLAGWORT = ("bildszene", "avatar", "clipszene")
_FAHRTEN = ("rein", "raus")


@dataclass(frozen=True)
class Kurzform:
    gliederung: dict
    szenen: list[dict]
    fehlend: int


def szenen_packen(n: int) -> list[list[int]]:
    """Abschnittsindizes (ab 0) je Szene: ``ceil(n / 4)`` Szenen, die vorderen bekommen den Rest."""
    if n <= 0:
        return []
    k = math.ceil(n / KURZ_ABSCHNITTE_JE_SZENE)
    basis, rest = divmod(n, k)
    szenen, start = [], 0
    for i in range(k):
        groesse = basis + (1 if i < rest else 0)
        szenen.append(list(range(start, start + groesse)))
        start += groesse
    return szenen


def stelle(worte_je_satz: list[int], wort: int) -> tuple[int, int]:
    """(Satz im Abschnitt, Wort im Satz) zur Wortnummer ``wort`` (ab 0) des Abschnitts."""
    rest = wort
    for satz, zahl in enumerate(worte_je_satz):
        if rest < zahl:
            return satz, rest
        rest -= zahl
    raise ValueError(f"Wort {wort} liegt hinter dem letzten Wort ({sum(worte_je_satz)} Woerter).")


def bewegungen(spannen: list[list[int | None]]) -> list[list[str | None]]:
    """Je Abschnitt je Schritt die Kamerafahrt zur Wortzahl, die eine Bildszene steht (``None``: andere Vorlage)."""
    gezaehlt = 0
    ergebnis: list[list[str | None]] = []
    for abschnitt in spannen:
        zeile: list[str | None] = []
        for worte in abschnitt:
            if worte is None:
                zeile.append(None)
            elif worte < NAH_WORTE:
                zeile.append("nah")
            else:
                zeile.append(_FAHRTEN[gezaehlt % 2])
                gezaehlt += 1
        ergebnis.append(zeile)
    return ergebnis


def motiv_datei(auftrag: str, abschnitt: int, bild: int) -> str | None:
    """Naht zu Stufe C: Datei des Bildes, das aus dem Motiv von Bild ``bild`` (ab 0) in Abschnitt ``abschnitt``
    (ab 1) entstanden ist. In Stufe B entsteht aus einem Motiv nie ein Bild (immer Ersatzbild 1)."""
    return None


def _vorlage(auftrag: str, nr: int, i: int, b: dict) -> dict | None:
    """Erster Teil eines Schritts (``vorlage`` und Inhalt) zu Bild ``i`` (ab 0) oder ``None``, wenn das Motiv kein
    Bild hat (Ersatzbild 1)."""
    art = b["bild"]
    if art == "avatar":
        return {"vorlage": "avatar"}
    if art == "folie":
        return {"vorlage": b["folie"], **deepcopy(b["felder"])}
    datei = b.get("datei")
    if art == "clip" and "bewegung" not in b:            # eigene .mp4 (die Pruefung laesst nichts anderes zu)
        return {"vorlage": "clipszene", "datei": datei}
    if "motiv" in b:                                     # bild oder clip mit Startbild (Ersatzbild 2)
        datei = motiv_datei(auftrag, nr, i)
        if datei is None:
            return None
    return {"vorlage": "bildszene", "datei": datei}


def _abschnitt_bauen(auftrag: str, nr: int, a: dict, saetze_davor: int) -> tuple[list[dict], list[int | None], int]:
    """Schritte eines Abschnitts (ohne ``bewegung``), die Spanne je Schritt fuer ``bewegungen`` und die Zahl der
    fehlenden Bilder."""
    starts = bildfolge(a)
    if isinstance(starts, str):
        raise ValueError(f"Abschnitt {nr}: {starts}")
    worte_je_satz = [len(woerter(s)) for s in saetze(a["sagt"])]
    gesamt = len(a["sagt"].split())
    bilder = [a, *a.get("weitere", [])]
    teile: list[tuple[int, dict]] = []                     # (Startwort, Schritt)
    fehlend = 0
    for i, (b, start) in enumerate(zip(bilder, starts)):
        schritt = _vorlage(auftrag, nr, i, b)
        if schritt is None:
            fehlend += 1
            if i > 0:
                continue
            schritt = {"vorlage": "avatar"}
        satz, wort = stelle(worte_je_satz, start)
        kopf = {"vorlage": schritt.pop("vorlage"), "ab_satz": saetze_davor + satz}
        if wort > 0:
            kopf["ab_wort"] = wort
        teile.append((start, {**kopf, **schritt}))
    erster = teile[0][1]
    if erster["vorlage"] in _MIT_SCHLAGWORT:
        for k in ("schlagwort", "unterzeile"):
            if a.get(k):
                erster[k] = a[k]
    enden = [s for s, _ in teile[1:]] + [gesamt]
    spannen = [ende - start if schritt["vorlage"] == "bildszene" else None
               for (start, schritt), ende in zip(teile, enden)]
    return [schritt for _, schritt in teile], spannen, fehlend


def bauen(auftrag: str, kurzvideo: dict) -> Kurzform:
    """Gliederung und Szenen aus einem geprueften Konzept; prueft selbst nichts und aendert die Eingabe nicht."""
    abschnitte = kurzvideo["abschnitte"]
    packung = szenen_packen(len(abschnitte))
    je_abschnitt: list[list[dict]] = [[] for _ in abschnitte]
    spannen: list[list[int | None]] = [[] for _ in abschnitte]
    fehlend = 0
    for gruppe in packung:
        saetze_davor = 0
        for j in gruppe:
            a = abschnitte[j]
            je_abschnitt[j], spannen[j], f = _abschnitt_bauen(auftrag, j + 1, a, saetze_davor)
            fehlend += f
            saetze_davor += len(saetze(a["sagt"]))
    for schritte, fahrten in zip(je_abschnitt, bewegungen(spannen)):
        for schritt, fahrt in zip(schritte, fahrten):
            if fahrt is not None:
                schritt["bewegung"] = fahrt
    szenen = []
    for gruppe in packung:
        erstes = abschnitte[gruppe[0]]["sagt"]
        szenen.append({
            "kurz": " ".join(erstes.split()[:KURZ_WORTE]),
            "sprechtext": " ".join(abschnitte[j]["sagt"] for j in gruppe),
            "bild": {"schritte": [s for j in gruppe for s in je_abschnitt[j]]},
            "vorgabe": [{"nr": j + 1, **deepcopy(abschnitte[j])} for j in gruppe],
        })
    gliederung = {
        "titel": kurzvideo["thema"],
        "hook": kurzvideo["hook"],
        "stufen": [{"name": STUFE, "szenen": [{"kurz": s["kurz"], "bildart": BILDART} for s in szenen]}],
        "fehlt": [],
    }
    return Kurzform(gliederung=gliederung, szenen=szenen, fehlend=fehlend)

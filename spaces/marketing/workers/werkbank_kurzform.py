"""Kurzform der Video-Werkbank (Stufe B, 23.12.2026): aus einem geprueften Kurzvideo-Konzept (Version 2, siehe
``kurzvideo_lesen``) werden Gliederung, Szenen und Bildschritte im Hochformat, ohne Modell.

Kein Netz, keine Datenbank, nichts wird geschrieben; gelesen wird nur in ``kurzform``, ob die genannten Dateien in
den freigegebenen Bildordnern liegen, und in ``motiv_datei`` der Ordner des Auftrags (Stufe C). Importiert
``claw.video_saetze`` (Satztrenner der Werkbank), ``claw.werkbank_grenzen``, ``claw.video_bild`` (``finden``,
``finden_clip``, ``AUFTRAG``), ``claw.video_slides`` (``bild_pruefen``), ``workers.kurzvideo_lesen`` (``pruefen``,
``bildfolge``, ``MOTIVE_MAX``) und ``workers.werkbank_ablage`` (``auftrag_ordner``).

Oeffentlich:

- ``kurzform(auftrag, kurzvideo, figur_gross) -> Kurzform``: prueft in fester Reihenfolge und wirft beim ersten Fund
  ``KurzformFehler`` mit genau einem Satz; erst danach wird gebaut (``bauen``). ``figur_gross(nr, anzahl)`` sagt, ob
  Szene ``nr`` (ab 1) von ``anzahl`` die grosse Figur zeigt.

  1. ``kurzvideo_lesen.pruefen``: der erste Fehlersatz. Die Felder der Uebergabe aus Rowboat (``UEBERGABE_FELDER``,
     Sales legt sie neben das Konzept) sind dabei schon weg; sie gehoeren nicht zum Konzept.
  2. Satztrenner: je Abschnitt dieselbe Wortzahl wie ``sagt.split()`` (``SATZ_WORTE``), dann je Nachbarpaar, dass
     der Satztrenner an der Grenze trennt (``SATZ_GRENZE`` mit der Nummer des vorderen Abschnitts; z. B. ein
     Abschnitt, der auf "usw." oder einer Ordnungszahl endet).
  3. Jede ``datei`` in Abschnittsreihenfolge (erstes Bild, dann ``weitere``) liegt in einem freigegebenen Ordner:
     ``.mp4`` ohne ``bewegung`` ueber ``finden_clip`` (``SATZ_CLIP``), alles andere ueber ``finden`` (``SATZ_BILD``),
     je mit ``erlaubt=None``.
  4. Nach ``bauen`` je Szene ``bild_pruefen(..., "hoch", figur_gross(nr, anzahl), ...)``; der erste Satz wird
     ``SATZ_HOCH`` des Abschnitts, zu dem sein Schritt gehoert (ohne Schrittnummer: der erste der Szene).

- ``szenen_packen(n)``: Abschnittsindizes (ab 0) je Szene; ``k = ceil(n / 4)`` Szenen, so gleich gross wie moeglich,
  die vorderen bekommen den Rest. Dieselbe Eingabe ergibt dieselben Szenen.
- ``stelle(worte_je_satz, wort)``: Satz im Abschnitt und Wort im Satz zu einer Wortnummer (ab 0) des Abschnitts.
- ``bewegungen(spannen)``: Kamerafahrt je Bildszene. Ein Bild, das weniger als ``NAH_WORTE`` Woerter steht, faehrt
  ``nah``; die uebrigen wechseln ``rein``, ``raus``, gezaehlt ueber das ganze Video ohne Neubeginn (das erste
  ``rein``). ``nah`` und andere Vorlagen (``None``) zaehlen nicht mit.
- ``motiv_datei(auftrag, abschnitt, bild)``: Naht zu Stufe C (Bilder aus Motiven): ``"auftrag/<name>"`` mit der
  hoechsten Fassung im Ordner des Auftrags, sonst ``None``. ``motiv_name(abschnitt, bild, fassung)`` ist der
  Dateiname dort, ``motive_aus(kurzvideo)`` die Motive des Konzepts in seiner Reihenfolge.
- Fuer den Arbeiter: ``hinweis_fehlend(n)`` (Hinweis zu ``fehlend``), ``SATZ_LAENGE`` (Hinweis, wenn das fertige
  Video mehr als ein Viertel von ``sekunden`` abweicht) und ``SATZ_UNBAUBAR`` (Aufgabe, wenn ``bauen`` trotz
  bestandener Pruefung ``ValueError`` wirft).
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
import re
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass

from spaces.marketing.claw import video_bild, video_slides
from spaces.marketing.claw.video_saetze import saetze, woerter
from spaces.marketing.claw.werkbank_grenzen import KURZ_ABSCHNITTE_JE_SZENE, NAH_WORTE
from spaces.marketing.workers import kurzvideo_lesen, werkbank_ablage
from spaces.marketing.workers.kurzvideo_lesen import bildfolge

STUFE = "Kurzvideo"
BILDART = "slide"
KURZ_WORTE = 8                                    # so viele Woerter des ersten "sagt" nennt "kurz"
_MIT_SCHLAGWORT = ("bildszene", "avatar", "clipszene")
_FAHRTEN = ("rein", "raus")

SATZ_GRENZE = "Abschnitt {nr} endet nicht an einer Satzgrenze."
SATZ_WORTE = "Abschnitt {nr}: Die Werkbank zählt in \"sagt\" andere Wörter als das Konzept."
SATZ_BILD = "Abschnitt {nr}: Das Bild {datei} gibt es nicht."
SATZ_CLIP = "Abschnitt {nr}: Den Clip {datei} gibt es nicht."
SATZ_HOCH = "Abschnitt {nr}: Die Folie passt nicht ins Hochformat ({grund})."
# Fuer den Arbeiter (werkbank_arbeiter): Aufgabe, wenn ``bauen`` trotz bestandener Pruefung scheitert, und Hinweise
SATZ_UNBAUBAR = "Das Konzept lässt sich nicht bauen."
SATZ_LAENGE = "Das Video ist {ist} Sekunden lang, das Konzept nennt {soll}. Neu gebaut wird es deshalb nicht."
_CLIP_ENDUNG = ".mp4"
_SCHRITT_GRUND = re.compile(r"Schritt (\d+)(?::|,) (.*)", re.DOTALL)   # "Schritt i: grund", "Schritt i, vorlage: ..."
_SCHRITT = re.compile(r"Schritt (\d+)\b")                                      # "Schritt 1 muss ..."


class KurzformFehler(Exception):
    """Ein Fund der Pruefungen vor dem Bau; ``satz`` ist genau ein deutscher Satz fuer den Betreiber."""

    def __init__(self, satz: str) -> None:
        super().__init__(satz)
        self.satz = satz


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


def hinweis_fehlend(n: int) -> str:
    """Hinweis an den Betreiber: ``n`` Bilder aus Motiven fehlen (Ersatzbild 1)."""
    if n == 1:
        return "1 Bild aus einem Motiv fehlt. An seiner Stelle spricht die Figur, oder das Bild davor bleibt stehen."
    return f"{n} Bilder aus Motiven fehlen. An ihrer Stelle spricht die Figur, oder das Bild davor bleibt stehen."


def motiv_name(abschnitt: int, bild: int, fassung: int) -> str:
    """Dateiname des Bildes aus dem Motiv von Bild ``bild`` (ab 0) in Abschnitt ``abschnitt`` (ab 1), Fassung
    ``fassung``: ``m<abschnitt zweistellig>-<bild>-f<fassung>.jpg``."""
    return f"m{int(abschnitt):02d}-{int(bild)}-f{int(fassung)}.jpg"


def motiv_datei(auftrag: str, abschnitt: int, bild: int) -> str | None:
    """Naht zu Stufe C: Datei des Bildes, das aus dem Motiv von Bild ``bild`` (ab 0) in Abschnitt ``abschnitt``
    (ab 1) entstanden ist, als ``"auftrag/<name>"`` mit der hoechsten Fassung im Ordner des Auftrags
    (``werkbank_ablage.auftrag_ordner``; ``video_bild.finden`` findet sie nur mit diesem Ordner). ``None``, wenn es
    dort keines gibt (Ersatzbild 1) oder der Ordner nicht lesbar ist."""
    try:
        ordner = werkbank_ablage.auftrag_ordner(auftrag)
        muster = re.compile(re.escape(f"m{int(abschnitt):02d}-{int(bild)}-f") + r"(0|[1-9][0-9]{0,8})\.jpg")
        beste: tuple[int, str] | None = None
        for pfad in ordner.iterdir():
            treffer = muster.fullmatch(pfad.name)
            if treffer and pfad.is_file() and (beste is None or int(treffer.group(1)) > beste[0]):
                beste = (int(treffer.group(1)), pfad.name)
    except (OSError, TypeError, ValueError):
        return None
    return f"{video_bild.AUFTRAG}/{beste[1]}" if beste else None


def _ist_motiv(b: dict) -> bool:
    """Baut ``bauen`` dieses Bild aus seinem Motiv (``motiv_datei``)? Ein ``bild`` mit ``motiv`` und ein ``clip`` mit
    ``motiv`` und ``bewegung``; ``datei`` zaehlt dabei nicht (auch nicht ``None`` oder leer). Ein ``clip`` ohne
    ``bewegung`` ist immer eine eigene Clip-Datei. Dieselbe Regel gilt in ``motive_aus``."""
    art = b.get("bild")
    if art == "clip" and "bewegung" not in b:
        return False
    return art in ("bild", "clip") and "motiv" in b


def motive_aus(kurzvideo: dict) -> list[dict]:
    """Je Motiv ``{"abschnitt", "bild", "motiv"}`` (Abschnitt ab 1; erstes Bild 0, ``weitere`` ab 1) in der
    Reihenfolge des Konzepts, hoechstens die ersten ``kurzvideo_lesen.MOTIVE_MAX``. Ein Motiv ist, was ``bauen`` aus
    seinem Motiv baut (``_ist_motiv``). Die Eingabe bleibt unveraendert."""
    aus: list[dict] = []
    abschnitte = kurzvideo.get("abschnitte") if isinstance(kurzvideo, dict) else None
    for nr, a in enumerate(abschnitte if isinstance(abschnitte, list) else [], start=1):
        if not isinstance(a, dict):
            continue
        weitere = a.get("weitere") if isinstance(a.get("weitere"), list) else []
        for i, b in enumerate([a, *weitere]):
            if isinstance(b, dict) and _ist_motiv(b):
                aus.append({"abschnitt": nr, "bild": i, "motiv": b["motiv"]})
    return aus[:kurzvideo_lesen.MOTIVE_MAX]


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
    if _ist_motiv(b):                                    # bild oder clip mit Startbild (Ersatzbild 2)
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
    """Gliederung und Szenen aus einem geprueften Konzept; prueft selbst nichts und aendert die Eingabe nicht.

    ``ab_satz`` zaehlt die Saetze je Abschnitt; das stimmt fuer den Sprechtext der Szene nur, weil ``kurzform`` vorher
    geprueft hat, dass jede Abschnittsgrenze auch eine Satzgrenze des Satztrenners ist."""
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


# --- kurzform: Pruefungen vor dem Bau ----------------------------------------------------------------------

def _satztrenner_fehler(abschnitte: list[dict]) -> str | None:
    """Pruefung 2: erst je Abschnitt die Wortzahl, dann je Nachbarpaar die Satzgrenze."""
    for nr, a in enumerate(abschnitte, start=1):
        sagt = a["sagt"]
        if sum(len(woerter(s)) for s in saetze(sagt)) != len(sagt.split()):
            return SATZ_WORTE.format(nr=nr)
    for nr, (a, b) in enumerate(zip(abschnitte, abschnitte[1:]), start=1):
        if saetze(a["sagt"] + " " + b["sagt"]) != saetze(a["sagt"]) + saetze(b["sagt"]):
            return SATZ_GRENZE.format(nr=nr)
    return None


def _datei_fehler(abschnitte: list[dict], bild_ordner: frozenset[str] | None = None) -> str | None:
    """Pruefung 3: jede ``datei`` in Abschnittsreihenfolge (erstes Bild, dann ``weitere``) in einem freigegebenen
    Ordner, wie ``szene_rendern`` mit demselben ``bild_ordner`` (None = alle, wie ohne ``bild_ordner``)."""
    for nr, a in enumerate(abschnitte, start=1):
        for b in (a, *a.get("weitere", [])):
            datei = b.get("datei")
            if datei is None:
                continue
            if datei.lower().endswith(_CLIP_ENDUNG) and "bewegung" not in b:
                if video_bild.finden_clip(datei, erlaubt=bild_ordner) is None:
                    return SATZ_CLIP.format(nr=nr, datei=datei)
            elif video_bild.finden(datei, erlaubt=bild_ordner) is None:
                return SATZ_BILD.format(nr=nr, datei=datei)
    return None


def _abschnitt_des_schritts(szene: dict, schritt: int) -> int:
    """Nummer (ab 1) des Abschnitts, zu dem Schritt ``schritt`` (ab 0) der Szene gehoert: der Abschnitt, in dessen
    Saetzen sein ``ab_satz`` liegt. Ohne passenden Schritt der erste Abschnitt der Szene."""
    vorgabe = szene["vorgabe"]
    schritte = szene["bild"]["schritte"]
    ab = schritte[schritt].get("ab_satz") if 0 <= schritt < len(schritte) else None
    if isinstance(ab, int):
        davor = 0
        for v in vorgabe:
            davor += len(saetze(v["sagt"]))
            if ab < davor:
                return v["nr"]
    return vorgabe[0]["nr"]


def _hoch_fehler(szene: dict, satz: str) -> str:
    """``SATZ_HOCH`` zum ersten Satz von ``bild_pruefen``: ``Schritt i: grund`` und ``Schritt i, vorlage: ...``
    gehoeren zum Abschnitt von Schritt ``i`` (ab 1) und verlieren ``Schritt i`` samt Trenner (``vorlage: ...`` bleibt
    stehen); sonst der erste Abschnitt der Szene mit dem ganzen Satz."""
    treffer = _SCHRITT_GRUND.fullmatch(satz)
    if treffer:
        nr, grund = _abschnitt_des_schritts(szene, int(treffer.group(1)) - 1), treffer.group(2)
    else:
        treffer = _SCHRITT.match(satz)
        nr = _abschnitt_des_schritts(szene, int(treffer.group(1)) - 1) if treffer else szene["vorgabe"][0]["nr"]
        grund = satz
    return SATZ_HOCH.format(nr=nr, grund=grund.rstrip().removesuffix("."))   # endet sauber auf ")." statt ".)."


# Legt Sales bei einer Uebergabe aus Rowboat in ``eingabe.kurzvideo`` dazu; fuer den Bau ohne Bedeutung.
UEBERGABE_FELDER = ("pfad", "name", "marke")


def kurzform(auftrag: str, kurzvideo: dict, figur_gross: Callable[[int, int], bool],
             bild_ordner: frozenset[str] | None = None) -> Kurzform:
    """Prueft das Konzept in fester Reihenfolge (siehe Modultext) und baut erst danach; der erste Fund wirft
    ``KurzformFehler``. Vor ``bauen`` entsteht nichts; ``bauen`` laeuft nur fuer ein Konzept ohne Fund in 1 bis 3.
    ``bild_ordner``: die Bildordner, mit denen spaeter gerendert wird (None = alle wie bisher)."""
    if isinstance(kurzvideo, dict):
        kurzvideo = {k: w for k, w in kurzvideo.items() if k not in UEBERGABE_FELDER}
    fehler = kurzvideo_lesen.pruefen(kurzvideo)
    if fehler:
        raise KurzformFehler(fehler[0])
    abschnitte = kurzvideo["abschnitte"]
    satz = _satztrenner_fehler(abschnitte) or _datei_fehler(abschnitte, bild_ordner)
    if satz:
        raise KurzformFehler(satz)
    k = bauen(auftrag, kurzvideo)
    anzahl = len(k.szenen)
    for nr, szene in enumerate(k.szenen, start=1):
        s = saetze(szene["sprechtext"])
        befund = video_slides.bild_pruefen(szene["bild"], len(s), "hoch", figur_gross(nr, anzahl),
                                           [len(woerter(x)) for x in s])
        if befund:
            raise KurzformFehler(_hoch_fehler(szene, befund[0]))
    return k

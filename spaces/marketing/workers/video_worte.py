"""Wort-Zeiten der Video-Werkbank (22.12.2026): wann beginnt und endet jedes Wort eines gesprochenen Satzes.

Grundlage ist ein schon zugeschnittener Satz (`video_takt.zuschneiden`): Der Ton beginnt RAND_VOR_S nach dem Anfang
und klingt RAND_NACH_S vor dem Ende aus. Die Zeiten kommen aus einer Spracherkennung, wenn sie genug vom eigenen
Text trifft (`zuordnen` legt ihre Zeiten Zeichen fuer Zeichen auf die eigenen Woerter, denn die Erkennung schreibt
anders, laesst Woerter aus oder erfindet welche). Sonst werden sie nach Zeichenzahl geschaetzt. In beiden Faellen
rastet danach jeder Wortanfang an einer echten Sprechpause ein, denn die Erkennung schlaegt Pausen gern dem
folgenden Wort zu, und die Schaetzung kennt sie gar nicht.

Rechnung nur mit der Standardbibliothek; allein `erkennen` laedt die Spracherkennung, und das nur aus dem lokalen
Speicher."""
from __future__ import annotations

import difflib
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from spaces.marketing.claw.video_saetze import woerter as woerter_trennen
from spaces.marketing.workers.video_takt import (
    ABSCHNITT_S, PAUSEN_ANTEIL, RAND_NACH_S, RAND_VOR_S, STILLE_MIN_S, laut, pegel,
)

LOG = logging.getLogger("video_worte")

MODELL_VARIABLE = "WERKBANK_WORTE_MODELL"
MODELL_VORGABE = "small"
ZUORDNUNG_MIN = 0.5            # darunter traut der Satz der Erkennung nicht und schaetzt; Anteil getroffener Zeichen
WORT_MIN_S = 0.05              # kuerzestes Wort, auch eines ohne Treffer in einer Luecke; Plan der Werkbank
# Suchfenster und Grenzen des Einrastens; Muster: Bauskript des abgenommenen Probe-Reels vom 22.12.2026
SUCHE_VOR_S = 0.06             # so weit vor dem Wortanfang beginnt die Suche nach der Pause
SUCHE_NACH_MIN_S = 0.14        # so weit nach dem Wortanfang reicht die Suche mindestens
SUCHE_NACH_ANTEIL = 0.55       # ... und bei langen Woertern dieser Anteil der Wortdauer
EINRASTEN_DAUER_MIN_S = 0.10   # ein eingerastetes Wort dauert mindestens so lange
VORWORT_MIN_S = 0.05           # das Wort davor wird nur gekuerzt, wenn es danach noch so lange dauert

Erkannt = list[tuple[str, float, float]]

_modell = None                 # die Spracherkennung, einmal je Prozess geladen


@dataclass
class Wort:
    text: str
    start_s: float
    ende_s: float


def _norm(wort: str) -> str:
    # Gross- und Kleinschreibung und Satzzeichen unterscheiden Erkennung und Text, nicht das Gesprochene
    return "".join(z for z in wort.lower() if z.isalnum())


def zuordnen(woerter: list[str], erkannt: Erkannt) -> tuple[list[tuple[float, float] | None], float]:
    """Legt die Zeiten einer Erkennung auf die eigenen Woerter: je Wort (Anfang, Ende) oder None ohne Treffer, dazu
    der Anteil der eigenen Zeichen, die ein erkanntes Zeichen getroffen haben (0.0 ohne Zeichen)."""
    soll: list[str] = []
    soll_wort: list[int] = []
    for i, w in enumerate(woerter):
        for z in _norm(w):
            soll.append(z)
            soll_wort.append(i)
    ist: list[str] = []
    ist_zeit: list[tuple[float, float]] = []
    for text, a, e in erkannt:
        zeichen = _norm(text)
        if not zeichen:
            continue
        d = (e - a) / len(zeichen)                 # die Zeit eines Wortes gleichmaessig auf seine Zeichen
        for k, z in enumerate(zeichen):
            ist.append(z)
            ist_zeit.append((a + k * d, a + (k + 1) * d))
    karte: dict[int, int] = {}
    for block in difflib.SequenceMatcher(None, soll, ist, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            karte[block.a + k] = block.b + k
    zeiten: list[tuple[float, float] | None] = [None] * len(woerter)
    for j in sorted(karte):
        i = soll_wort[j]
        a, e = ist_zeit[karte[j]]
        zeiten[i] = (a, e) if zeiten[i] is None else (zeiten[i][0], e)
    return zeiten, (len(karte) / len(soll) if soll else 0.0)


def schaetzen(woerter: list[str], ab_s: float, bis_s: float) -> list[tuple[float, float]]:
    """Teilt die Zeit von `ab_s` bis `bis_s` nach Zeichenzahl lueckenlos auf die Woerter auf."""
    gewichte = [max(1, len(_norm(w))) for w in woerter]   # auch ein Wort ohne Buchstaben bekommt etwas Zeit
    summe = sum(gewichte)
    zeiten, bisher = [], 0
    for g in gewichte:
        zeiten.append((ab_s + (bis_s - ab_s) * bisher / summe, ab_s + (bis_s - ab_s) * (bisher + g) / summe))
        bisher += g
    return zeiten


def einrasten(worte: list[Wort], p: list[float], schwelle: float) -> list[Wort]:
    """Rastet jeden Wortanfang ab dem zweiten am Ende der ersten Pause von mindestens STILLE_MIN_S ein, die im Fenster
    von SUCHE_VOR_S vor dem Anfang bis max(SUCHE_NACH_MIN_S, SUCHE_NACH_ANTEIL * Wortdauer) danach beginnt; das Wort
    davor endet dann am Anfang der Pause. `p` sind die Pegel des Satzes (video_takt.pegel). Gibt neue Worte zurueck."""
    je_s = round(1 / ABSCHNITT_S)
    lauf_min = round(STILLE_MIN_S / ABSCHNITT_S)
    leise = [x < schwelle for x in p]
    neu = [Wort(w.text, w.start_s, w.ende_s) for w in worte]
    for i in range(1, len(neu)):
        a, e = neu[i].start_s, neu[i].ende_s
        k = max(0, int((a - SUCHE_VOR_S) * je_s))
        grenze = min(len(leise), int((a + max(SUCHE_NACH_MIN_S, SUCHE_NACH_ANTEIL * (e - a))) * je_s))
        while k < grenze:
            if not leise[k]:
                k += 1
                continue
            j = k
            while j < len(leise) and leise[j]:
                j += 1
            # eine Pause bis zum Ende des Satzes ist das Ausklingen, kein Wortanfang
            if j - k >= lauf_min and j < len(leise):
                neu[i].start_s = j / je_s
                neu[i].ende_s = max(e, neu[i].start_s + EINRASTEN_DAUER_MIN_S)
                if k / je_s > neu[i - 1].start_s + VORWORT_MIN_S:
                    neu[i - 1].ende_s = k / je_s
                break
            k = j
    return neu


def _ordnen(worte: list[Wort], ab_s: float, bis_s: float) -> None:
    """Begrenzt alle Zeiten auf [ab_s, bis_s] und macht sie steigend: jedes Wort dauert mindestens WORT_MIN_S (bei
    sehr vielen Woertern weniger, damit alle Platz haben) und endet spaetestens am Anfang des naechsten."""
    n = len(worte)
    m = min(WORT_MIN_S, (bis_s - ab_s) / n)
    starts = [min(max(w.start_s, ab_s), bis_s) for w in worte]
    for i in range(1, n):                          # vorwaerts: Abstand nach vorn
        starts[i] = max(starts[i], starts[i - 1] + m)
    for i in range(n):                             # rueckwaerts: Platz fuer die restlichen Woerter bis zum Ende
        starts[i] = min(starts[i], bis_s - (n - i) * m)
    for i, w in enumerate(worte):
        naechster = starts[i + 1] if i + 1 < n else bis_s
        w.start_s = starts[i]
        w.ende_s = min(max(w.ende_s, starts[i] + m), naechster)


def _luecken_fuellen(woerter: list[str], zeiten: list[tuple[float, float] | None], ab_s: float,
                     bis_s: float) -> list[tuple[float, float]]:
    # Woerter ohne Treffer teilen sich nach Zeichenzahl die Luecke zwischen ihren Nachbarn mit Treffer
    voll = list(zeiten)
    i = 0
    while i < len(voll):
        if voll[i] is not None:
            i += 1
            continue
        j = i
        while j < len(voll) and voll[j] is None:
            j += 1
        von = voll[i - 1][1] if i > 0 else ab_s
        bis = voll[j][0] if j < len(voll) else bis_s
        bis = max(bis, von + WORT_MIN_S * (j - i))
        voll[i:j] = schaetzen(woerter[i:j], von, bis)
        i = j
    return voll


def satz_worte(text: str, daten: bytes, rate: int, erkannt: Erkannt | None) -> tuple[list[Wort], str]:
    """Wort-Zeiten im zugeschnittenen Satz `daten` (roh mono 16 Bit). Quelle "erkannt", wenn die Erkennung mindestens
    ZUORDNUNG_MIN der Zeichen trifft, sonst "geschaetzt". Das erste Wort beginnt am Ton-Anfang, das letzte endet am
    Ausklingen; dazwischen steigen die Zeiten, und jedes Wort dauert mehr als null."""
    woerter = woerter_trennen(text)
    if not woerter:
        return [], "geschaetzt"
    dauer = len(daten) // 2 / rate
    anfang, ausklang = RAND_VOR_S, dauer - RAND_NACH_S
    if ausklang <= anfang:                         # kein Zuschnitt (zu kurz): dann der ganze Ton
        anfang, ausklang = 0.0, max(dauer, ABSCHNITT_S)
    zeiten, anteil = zuordnen(woerter, erkannt) if erkannt is not None else ([], 0.0)
    if anteil < ZUORDNUNG_MIN:
        quelle, voll = "geschaetzt", schaetzen(woerter, anfang, ausklang)
    else:
        quelle, voll = "erkannt", _luecken_fuellen(woerter, zeiten, anfang, ausklang)
    worte = [Wort(w, a, e) for w, (a, e) in zip(woerter, voll)]
    _ordnen(worte, anfang, ausklang)
    p = pegel(daten, rate)
    worte = einrasten(worte, p, PAUSEN_ANTEIL * laut(p))
    worte[0].start_s = anfang
    worte[-1].ende_s = ausklang
    _ordnen(worte, anfang, ausklang)               # Einrasten darf ein Wort ueber das naechste schieben
    return worte, quelle


def erkennen(wav: Path, sprache: str = "de") -> Erkannt | None:
    """Wort-Zeiten einer Spracherkennung fuer die WAV-Datei: [(Wort, Anfang, Ende)] in Sekunden. Modell aus
    MODELL_VARIABLE (sonst MODELL_VORGABE), nur aus dem lokalen Speicher, auf der CPU. Jeder Fehler -> None."""
    global _modell
    try:
        from faster_whisper import WhisperModel   # erst hier: die Rechnung oben braucht die Bibliothek nicht
        if _modell is None:
            _modell = WhisperModel(os.environ.get(MODELL_VARIABLE) or MODELL_VORGABE, device="cpu",
                                   compute_type="int8", local_files_only=True)
        segmente, _ = _modell.transcribe(str(wav), language=sprache, word_timestamps=True)
        return [(w.word.strip(), float(w.start), float(w.end)) for s in segmente for w in (s.words or [])]
    except Exception as fehler:                    # ohne Erkennung wird geschaetzt; nie den Bau abbrechen
        LOG.warning("Wort-Zeiten: Erkennung nicht moeglich (%s) - es wird geschaetzt", type(fehler).__name__)
        return None

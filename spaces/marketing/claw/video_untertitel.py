"""Untertitel der Kurzform (22.12.2026): welche Woerter zusammen als Block stehen, von wann bis wann, in welcher
Groesse, und wann die Einblendung eines Schlagworts beginnt und endet. Nur Rechnung; HTML und CSS baut die Komposition.

Grundlage sind die Saetze mit Wort-Zeiten (`satz.worte`, je Wort `text`, `start_s`, `ende_s`, alles in Szenenzeit) und
der Zeitplan im Takt (`video_slides.zeitplan(..., takt=True)`). Die Regel dahinter: Ein Untertitel endet mit seinem
Satz und steht nie ueber dem Bild des naechsten Satzes (`satz_grenze`). Untertitel und Einblendungen gibt es nur auf
den VOLLBILD_VORLAGEN; auf Folien nicht. Dieses Modul importiert nichts aus `workers`: es liest nur Attribute.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from spaces.marketing.claw.video_slides import VOLLBILD_VORLAGEN

if TYPE_CHECKING:  # nur fuer Typen; zur Laufzeit kein Import aus workers
    from spaces.marketing.claw.video_slides import Schritt
    from spaces.marketing.workers.video_stimme import Satz
    from spaces.marketing.workers.video_worte import Wort

# Muster: abgenommenes Probe-Reel vom 22.12.2026. Ein Block hat hoechstens BLOCK_WORTE_MAX Woerter und
# BLOCK_ZEICHEN_MAX Zeichen (samt Leerzeichen) und steht hoechstens BLOCK_NACHHALL_S ueber das Ende seines letzten
# Wortes hinaus. Der letzte Block eines Satzes endet SATZENDE_NACH_S nach dem Ausklingen, spaetestens
# NACH_BLENDENBEGINN_S nach Beginn der Blende in das Bild des naechsten Satzes; AUSBLENDEN_S und AUFPLOPPEN_S sind die
# Bewegungen am Ende und am Anfang eines Blocks (fuer die Komposition).
BLOCK_WORTE_MAX = 3
BLOCK_ZEICHEN_MAX = 15
BLOCK_NACHHALL_S = 0.45
SATZENDE_NACH_S = 0.10
NACH_BLENDENBEGINN_S = 0.08
AUSBLENDEN_S = 0.11
AUFPLOPPEN_S = 0.13
# Aussehen nach demselben Muster: ueber ZWEI_ZEILEN_AB Zeichen zwei Zeilen; die Groesse folgt der laengsten Zeile
# (BREITE_PX Platz, ein Zeichen rund ZEICHEN_EM der Schriftgroesse breit), hoechstens GROESSE_MAX_PX, auf dem
# Figur-Schritt hoechstens GROESSE_FIGUR_MAX_PX (der Block steht dort unter der Figur). Mitte des Blocks in der sicheren
# Zone des Hochformats; GELB ist die feste Farbe des gesprochenen Wortes, unabhaengig von der Marke.
ZWEI_ZEILEN_AB = 11
GROESSE_MAX_PX = 172
GROESSE_FIGUR_MAX_PX = 120
BREITE_PX = 850
ZEICHEN_EM = 0.52
GELB = "#FFE600"
MITTE_X = 505
MITTE_Y = 1240
MITTE_Y_FIGUR = 1372

_SATZZEICHEN = tuple(".,;:!?\u2026")


@dataclass
class Block:
    satz: int
    worte: list[Wort]
    start_s: float
    ende_s: float
    zeilen: list[str]
    groesse_px: int
    lage: str                  # "mitte" oder "figur" (auf dem Avatar-Schritt unter der Figur)


@dataclass
class Einblendung:
    schritt: int
    text: str
    start_s: float
    ende_s: float
    auf_grund: bool            # auf dem Avatar-Schritt: Schrift in Textfarbe, weil der Grund hell sein kann


def _worte(satz: Satz) -> list[Wort]:
    return list(getattr(satz, "worte", None) or [])


def _anfang(satz: Satz) -> float:
    """Anfang des ersten Wortes; ohne Wort-Zeiten der Satzanfang (wie der Schnitt in video_slides)."""
    worte = _worte(satz)
    return worte[0].start_s if worte else satz.start_s


def _ausklingen(satz: Satz) -> float:
    """Ende des letzten Wortes; ohne Wort-Zeiten das Ende des Satzes."""
    worte = _worte(satz)
    return worte[-1].ende_s if worte else satz.start_s + satz.dauer_s


def _schnitt(p: Schritt) -> float:
    return p.start_s if p.schnitt_s is None else p.schnitt_s


def _gilt(plan: list[Schritt], t: float) -> int | None:
    """Nummer des Schritts, der zur Zeit `t` gilt: der letzte, dessen Schnitt nicht nach `t` liegt."""
    gilt = None
    for i, p in enumerate(plan):
        if _schnitt(p) <= t:
            gilt = i
    return gilt


def satz_grenze(nr: int, saetze: list[Satz], plan: list[Schritt]) -> float:
    """Spaeteste Zeit, zu der Block und Einblendung des Satzes `nr` weg sind: Ausklingen + SATZENDE_NACH_S, hoechstens
    der Anfang des naechsten Satzes und hoechstens NACH_BLENDENBEGINN_S nach Beginn des ersten Schritts, der mit dem
    naechsten Satz oder spaeter beginnt (dessen Blende zeigt schon das naechste Bild)."""
    grenze = _ausklingen(saetze[nr]) + SATZENDE_NACH_S
    if nr + 1 < len(saetze):
        grenze = min(grenze, _anfang(saetze[nr + 1]))
    spaeter = [p.start_s for p in plan if p.ab_satz > nr]
    if spaeter:
        grenze = min(grenze, min(spaeter) + NACH_BLENDENBEGINN_S)
    return grenze


def _bricht(block: list[Wort], wort: Wort, schritt_beginnt: bool) -> bool:
    """Beginnt mit `wort` ein neuer Block? Ein einzelnes Wort ueber der Zeichengrenze steht so allein."""
    if schritt_beginnt or block[-1].text.strip().endswith(_SATZZEICHEN) or len(block) >= BLOCK_WORTE_MAX:
        return True
    return len(" ".join(w.text.strip() for w in [*block, wort])) > BLOCK_ZEICHEN_MAX


def _gruppen(saetze: list[Satz], plan: list[Schritt]) -> list[tuple[int, list[Wort]]]:
    """Woerter je Block mit der Nummer ihres Satzes; jeder Satz beginnt einen neuen Block."""
    schritte = {(p.ab_satz, p.ab_wort) for p in plan}
    gruppen: list[tuple[int, list[Wort]]] = []
    for nr, satz in enumerate(saetze):
        block: list[Wort] = []
        for k, wort in enumerate(_worte(satz)):
            if block and _bricht(block, wort, (nr, k) in schritte):
                gruppen.append((nr, block))
                block = []
            block.append(wort)
        if block:
            gruppen.append((nr, block))
    return gruppen


def _zeilen(worte: list[Wort]) -> list[str]:
    """Grossbuchstaben; ueber ZWEI_ZEILEN_AB Zeichen und mit mehr als einem Wort zwei Zeilen an der Wortgrenze, die die
    Laengen am naechsten angleicht."""
    teile = [w.text.strip().upper() for w in worte]
    ganz = " ".join(teile)
    if len(ganz) <= ZWEI_ZEILEN_AB or len(teile) < 2:
        return [ganz]
    k = min(range(1, len(teile)), key=lambda i: abs(len(" ".join(teile[:i])) - len(" ".join(teile[i:]))))
    return [" ".join(teile[:k]), " ".join(teile[k:])]


def _groesse(zeilen: list[str], figur: bool) -> int:
    obergrenze = GROESSE_FIGUR_MAX_PX if figur else GROESSE_MAX_PX
    laengste = max(1, *(len(z) for z in zeilen))
    return round(min(obergrenze, BREITE_PX / (ZEICHEN_EM * laengste)))


def bloecke(saetze: list[Satz], plan: list[Schritt]) -> list[Block]:
    """Untertitel-Bloecke in Zeitfolge. Ein Block steht vom Anfang seines ersten Wortes bis zum Anfang des naechsten
    Blocks, hoechstens BLOCK_NACHHALL_S nach dem Ende seines letzten Wortes; der letzte Block eines Satzes bis
    `satz_grenze`. Gezeigt wird er nur, wenn der Schritt an seinem ersten Wort ein Vollbild-Schritt ist.

    Die Satzgrenze geht jeder anderen Regel vor (auch der Mindestdauer von 0,2 s aus dem Auftrag): Ein Block, der vor
    ihr nicht mehr zu sehen waere, entfaellt, statt ueber das Bild des naechsten Satzes zu reichen."""
    gruppen = _gruppen(saetze, plan)
    grenzen = {nr: satz_grenze(nr, saetze, plan) for nr in {nr for nr, _ in gruppen}}
    ergebnis: list[Block] = []
    for i, (nr, worte) in enumerate(gruppen):
        anfang = worte[0].start_s
        naechster = gruppen[i + 1][1][0].start_s if i + 1 < len(gruppen) else float("inf")
        if i + 1 < len(gruppen) and gruppen[i + 1][0] == nr:
            ende = min(naechster, worte[-1].ende_s + BLOCK_NACHHALL_S, grenzen[nr])
        else:
            ende = min(grenzen[nr], naechster)
        schritt = _gilt(plan, anfang)
        if ende <= anfang or schritt is None or plan[schritt].vorlage not in VOLLBILD_VORLAGEN:
            continue
        figur = plan[schritt].vorlage == "avatar"
        zeilen = _zeilen(worte)
        ergebnis.append(Block(nr, worte, anfang, ende, zeilen, _groesse(zeilen, figur), "figur" if figur else "mitte"))
    return ergebnis


def einblendungen(saetze: list[Satz], plan: list[Schritt]) -> list[Einblendung]:
    """Schlagwort jedes Vollbild-Schritts als Einblendung: ab seinem Schnitt (Schritt 1 ab dem ersten Wort) bis zur
    Grenze des Satzes, in dem er beginnt, hoechstens NACH_BLENDENBEGINN_S nach Beginn des naechsten Schritts. Reicht
    ein Schritt ueber mehrere Saetze, steht sein Bild danach ohne Einblendung."""
    ergebnis: list[Einblendung] = []
    for i, p in enumerate(plan):
        text = str(p.felder.get("schlagwort") or "").strip()
        if p.vorlage not in VOLLBILD_VORLAGEN or not text:
            continue
        start = _anfang(saetze[p.ab_satz]) if i == 0 else _schnitt(p)
        ende = satz_grenze(p.ab_satz, saetze, plan)
        if i + 1 < len(plan):
            ende = min(ende, plan[i + 1].start_s + NACH_BLENDENBEGINN_S)
        if ende > start:
            ergebnis.append(Einblendung(i, text, start, ende, p.vorlage == "avatar"))
    return ergebnis

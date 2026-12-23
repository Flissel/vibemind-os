"""Untertitel der Kurzform (22.12.2026): welche Woerter zusammen als Block stehen, von wann bis wann, in welcher
Groesse, und wann die Einblendung eines Schlagworts beginnt und endet. `ebene` schreibt daraus HTML und Keyframes der
Ebene, die die Komposition im Takt ueber die Schritte legt (Regeln des Aussehens in vorlagen/takt.css).

Grundlage sind die Saetze mit Wort-Zeiten (`satz.worte`, je Wort `text`, `start_s`, `ende_s`, alles in Szenenzeit) und
der Zeitplan im Takt (`video_slides.zeitplan(..., takt=True)`). Die Regel dahinter: Ein Untertitel endet mit seinem
Satz und steht nie ueber dem Bild des naechsten Satzes (`satz_grenze`). Untertitel und Einblendungen gibt es nur auf
den VOLLBILD_VORLAGEN; auf Folien nicht. Dieses Modul importiert nichts aus `workers`: es liest nur Attribute.
"""
from __future__ import annotations

import html
import json
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from spaces.marketing.claw.video_slides import SCHRIFTEN, VOLLBILD_VORLAGEN, VORGABE_SCHRIFT, _s_schlagwort, _schrift

if TYPE_CHECKING:  # nur fuer Typen; zur Laufzeit kein Import aus workers
    from spaces.marketing.claw.video_slides import Schritt
    from spaces.marketing.workers.video_stimme import Satz
    from spaces.marketing.workers.video_worte import Wort

# Muster: abgenommenes Probe-Reel vom 22.12.2026. Ein Block hat hoechstens BLOCK_WORTE_MAX Woerter und
# BLOCK_ZEICHEN_MAX Zeichen (samt Leerzeichen) und steht hoechstens BLOCK_NACHHALL_S ueber das Ende seines letzten
# Wortes hinaus. Der letzte Block eines Satzes endet SATZENDE_NACH_S nach dem Ausklingen, spaetestens
# NACH_BLENDENBEGINN_S nach Beginn der Blende in das Bild des naechsten Satzes; AUFPLOPPEN_S ist die Bewegung am Anfang
# jedes Blocks, AUSBLENDEN_S die am Ende des letzten Blocks eines Satzes und jeder Einblendung (die anderen Bloecke
# wechseln hart).
BLOCK_WORTE_MAX = 3
BLOCK_ZEICHEN_MAX = 15
BLOCK_NACHHALL_S = 0.45
SATZENDE_NACH_S = 0.10
NACH_BLENDENBEGINN_S = 0.08
AUSBLENDEN_S = 0.11
AUFPLOPPEN_S = 0.13
# Kuerzer als BLOCK_MIN_S steht kein Block eines Satzes mit mehreren Bloecken (Mindestdauer aus dem Auftrag des Baus):
# ein kuerzerer haengt am Block davor (der erste am naechsten), statt wegzufallen oder nur aufzublitzen
BLOCK_MIN_S = 0.2
# Aussehen nach demselben Muster: ueber ZWEI_ZEILEN_AB Zeichen zwei Zeilen; die Groesse folgt der breitesten Zeile in
# der Anzeigeschrift der Marke (`_groesse`), hoechstens GROESSE_MAX_PX, auf dem Figur-Schritt hoechstens
# GROESSE_FIGUR_MAX_PX (der Block steht dort unter der Figur). Mitte des Blocks in der sicheren Zone des Hochformats;
# GELB ist die feste Farbe des gesprochenen Wortes, unabhaengig von der Marke.
ZWEI_ZEILEN_AB = 11
GROESSE_MAX_PX = 172
GROESSE_FIGUR_MAX_PX = 120
BREITE_PX = 850
GELB = "#FFE600"
# Breite des Blocks wie in takt.css: Kasten BREITE_PX; davon gehen die Kontur (KONTUR_PX aussen auf jeder Seite, der
# Strich ist doppelt so breit und liegt hinter der Fuellung) und der Schatten (SCHATTEN_PX nach rechts) ab. Jedes
# Zeichen traegt LAUFWEITE_EM (letter-spacing). Die Breite je Zeichen steht in BREITEN (gemessen mit
# claw/scripts/schriftbreiten.py, schwerstes normales Gewicht, in Tausendstel der Schriftgroesse).
KONTUR_PX = 8
SCHATTEN_PX = 4
RAND_PX = 2 * KONTUR_PX + SCHATTEN_PX
LAUFWEITE_EM = 0.01
BREITEN = SCHRIFTEN / "breiten.json"
MITTE_X = 505
MITTE_Y = 1240
MITTE_Y_FIGUR = 1372
# Muster: abgenommenes Probe-Reel vom 22.12.2026. Ein Block steht sofort bei AUFPLOPPEN_SKALA seiner Groesse und waechst
# in AUFPLOPPEN_S auf die volle; die nicht gesprochenen Woerter sind WEISS.
AUFPLOPPEN_SKALA = 0.90
WEISS = "#FFFFFF"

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
    letzter: bool = True       # letzter Block seines Satzes: nur er blendet AUSBLENDEN_S aus, die anderen wechseln hart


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


@lru_cache(maxsize=None)
def _breiten() -> dict:
    """Tabelle der Zeichenbreiten je Familie (BREITEN)."""
    return json.loads(BREITEN.read_text(encoding="utf-8"))


def familie_der_marke(marke: object) -> str:
    """Anzeigeschrift der Marke auf demselben Weg wie die Komposition (video_slides._schrift: nur eine Schrift des
    Registers mit Dateien, sonst die Vorgabe). Komposition und ablauf.json rechnen damit dieselbe Groesse."""
    return _schrift(marke.get("schrift_anzeige") if isinstance(marke, dict) else None)


def _zeilen_em(zeile: str, eintrag: dict) -> float:
    """Breite einer Zeile in Schriftgroessen: Zeichen aus der Tabelle (unbekannt: das breiteste der Familie) plus
    LAUFWEITE_EM je Zeichen."""
    zeichen, breitestes = eintrag["zeichen"], eintrag["breitestes"]
    return sum(zeichen.get(z, breitestes) for z in zeile) / 1000 + LAUFWEITE_EM * len(zeile)


def _groesse(zeilen: list[str], figur: bool, familie: str = VORGABE_SCHRIFT) -> int:
    """Groesste ganze Groesse, bei der die breiteste Zeile in BREITE_PX abzueglich RAND_PX passt, hoechstens die
    Obergrenze. Eine Familie ohne Eintrag rechnet mit der breitesten der Tabelle (lieber zu klein als abgeschnitten)."""
    obergrenze = GROESSE_FIGUR_MAX_PX if figur else GROESSE_MAX_PX
    tabelle = _breiten()
    eintrag = tabelle.get(familie) or max(tabelle.values(), key=lambda e: e["mittel"])
    breiteste = max((_zeilen_em(z, eintrag) for z in zeilen), default=0.0)
    if breiteste <= 0:
        return obergrenze
    return min(obergrenze, int((BREITE_PX - RAND_PX) // breiteste))


def bloecke(saetze: list[Satz], plan: list[Schritt], familie: str = VORGABE_SCHRIFT,
            mit_figur: bool = True) -> list[Block]:
    """Untertitel-Bloecke in Zeitfolge. Ein Block steht vom Anfang seines ersten Wortes bis zum Anfang des naechsten
    Blocks, hoechstens BLOCK_NACHHALL_S nach dem Ende seines letzten Wortes; der letzte Block eines Satzes bis
    `satz_grenze`. Gezeigt wird er nur, wenn der Schritt an seinem ersten Wort ein Vollbild-Schritt ist. Die Groesse
    rechnet mit der Anzeigeschrift `familie` (`familie_der_marke`; Vorgabe die Vorgabe-Schrift der Werkbank). Auf
    dem Figur-Schritt steht ein Block unter der Figur (Lage "figur"); ohne `mit_figur` (die Szene hat keine Figur, der
    Schritt zeigt nur den Grund) steht er wie sonst in der Mitte.

    Die Satzgrenze geht der Zeit jedes Blocks vor; die Mindestdauer BLOCK_MIN_S sichert das Zusammenlegen: Ein Block
    eines Satzes mit mehreren gezeigten Bloecken, der kuerzer stuende (auch einer, der erst nach der Grenze kaeme),
    haengt am gezeigten Block davor desselben Satzes und desselben Schritts, der erste am naechsten; Zeiten, Zeilen und
    Groesse gelten danach fuer den ganzen Block. Ueber einen Schrittwechsel wird nie zusammengelegt (Nachrunde M2): ohne
    Nachbarn auf seinem Schritt bleibt ein kurzer Block allein, ebenso der einzige Block eines Satzes, wie kurz er auch
    ist; nur einer, der vor der Grenze gar nicht mehr zu sehen waere, entfaellt."""
    gruppen = _gruppen(saetze, plan)
    grenzen = {nr: satz_grenze(nr, saetze, plan) for nr in {nr for nr, _ in gruppen}}
    while True:
        zeiten = _zeiten(gruppen, grenzen)
        gezeigt = [_vollbild(plan, anfang) is not None for anfang, _, _ in zeiten]
        schritt = _schritte(gruppen, plan)
        kurz = next((i for i, (anfang, ende, _) in enumerate(zeiten)
                     if gezeigt[i] and ende - anfang < BLOCK_MIN_S - 1e-9
                     and _nachbar(gruppen, gezeigt, schritt, i) is not None), None)
        if kurz is None:
            break
        a, z = sorted((kurz, _nachbar(gruppen, gezeigt, schritt, kurz)))
        gruppen[a:z + 1] = [(gruppen[a][0], gruppen[a][1] + gruppen[z][1])]
    ergebnis: list[Block] = []
    for (nr, worte), (anfang, ende, letzter), zeigen in zip(gruppen, zeiten, gezeigt):
        if not zeigen or ende <= anfang:
            continue
        figur = mit_figur and plan[_vollbild(plan, anfang)].vorlage == "avatar"
        zeilen = _zeilen(worte)
        ergebnis.append(Block(nr, worte, anfang, ende, zeilen, _groesse(zeilen, figur, familie),
                              "figur" if figur else "mitte", letzter))
    return ergebnis


def _zeiten(gruppen: list[tuple[int, list[Wort]]], grenzen: dict[int, float]) -> list[tuple[float, float, bool]]:
    """(Anfang, Ende, letzter Block seines Satzes) je Gruppe nach den Regeln von `bloecke`."""
    zeiten = []
    for i, (nr, worte) in enumerate(gruppen):
        anfang = worte[0].start_s
        naechster = gruppen[i + 1][1][0].start_s if i + 1 < len(gruppen) else float("inf")
        letzter = not (i + 1 < len(gruppen) and gruppen[i + 1][0] == nr)
        if not letzter:
            ende = min(naechster, worte[-1].ende_s + BLOCK_NACHHALL_S, grenzen[nr])
        else:
            ende = min(grenzen[nr], naechster)
        zeiten.append((anfang, ende, letzter))
    return zeiten


def _vollbild(plan: list[Schritt], t: float) -> int | None:
    """Nummer des Vollbild-Schritts, der zur Zeit `t` gilt, sonst None (auf Folien steht kein Block)."""
    schritt = _gilt(plan, t)
    return schritt if schritt is not None and plan[schritt].vorlage in VOLLBILD_VORLAGEN else None


def _schritte(gruppen: list[tuple[int, list[Wort]]], plan: list[Schritt]) -> list[int | None]:
    """Schritt jeder Gruppe nach ihrem ersten Wort: der letzte Schritt, der mit diesem Wort oder davor beginnt (so wie
    `_gruppen` am Schritt bricht; nicht nach der Zeit, denn die Blende eines Schritts beginnt vor seinem Wort)."""
    anfaenge = [(p.ab_satz, p.ab_wort) for p in plan]
    ergebnis: list[int | None] = []
    vorher, k = None, 0
    for nr, worte in gruppen:
        k = k if nr == vorher else 0
        ergebnis.append(max((i for i, a in enumerate(anfaenge) if a <= (nr, k)), key=lambda i: anfaenge[i],
                            default=None))
        vorher, k = nr, k + len(worte)
    return ergebnis


def _nachbar(gruppen: list[tuple[int, list[Wort]]], gezeigt: list[bool], schritt: list[int | None],
             i: int) -> int | None:
    """Gezeigte Gruppe desselben Satzes und desselben Schritts, an die die Gruppe `i` gehaengt wird: die davor, fuer
    die erste die danach. Ohne solche bleibt sie allein; ueber einen Schrittwechsel wird nie zusammengelegt."""
    for j in (i - 1, i + 1):
        if 0 <= j < len(gruppen) and gruppen[j][0] == gruppen[i][0] and gezeigt[j] and schritt[j] == schritt[i]:
            return j
    return None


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


# --- Ebene (HTML und Keyframes) --------------------------------------------------------------------------------------
# Die Ebene liegt ausserhalb der Schritte (keine Clips): ihre Keyframes laufen einmal linear ueber die ganze Szene und
# treffen so jedes Bild genau. Eine Stufe mit `animation-timing-function: step-end` haelt ihren Wert bis zur naechsten
# Stufe; so springt die Farbe eines Wortes und ein Block erscheint ohne Einblenden (CSS kennt keine zwei Stufen auf
# demselben Prozentwert).

_HALTEN = "animation-timing-function: step-end"


def _prozent(t: float, dauer_s: float) -> str:
    return f"{min(max(t / dauer_s, 0.0), 1.0) * 100:.4f}%"


def _keyframes(name: str, stufen: list[tuple[float, str]], dauer_s: float) -> str:
    """@keyframes in einer Zeile; fallen zwei Stufen auf denselben Prozentwert, gilt die spaetere ganz."""
    nach_prozent: dict[str, str] = {}
    for t, deklarationen in stufen:
        nach_prozent[_prozent(t, dauer_s)] = deklarationen
    teile = [f"{p} {{ {d}; }}" for p, d in sorted(nach_prozent.items(), key=lambda x: float(x[0][:-1]))]
    return f"@keyframes {name} {{ {' '.join(teile)} }}"


def _auftritt(start: float, ende: float, dauer_s: float, ausblenden: bool = True) -> list[tuple[float, str]]:
    """Unsichtbar bis `start`, dort sofort sichtbar bei AUFPLOPPEN_SKALA, in AUFPLOPPEN_S auf volle Groesse, ab
    AUSBLENDEN_S vor `ende` ausblenden, ab `ende` unsichtbar bis zum Schluss. Kurze Auftritte kuerzen das Aufploppen.
    Ohne `ausblenden` (ein Block vor dem letzten seines Satzes) steht er voll bis `ende` und ist dort sofort weg: der
    naechste Block ploppt an seiner Stelle auf, ohne dass der Untertitel dazwischen flackert."""
    if not ausblenden:
        voll = min(start + AUFPLOPPEN_S, ende)
        klein = f"transform: scale({AUFPLOPPEN_SKALA:.2f})"
        return [(0.0, f"opacity: 0; {klein}; {_HALTEN}"), (start, f"opacity: 1; {klein}"),
                (voll, f"opacity: 1; transform: scale(1); {_HALTEN}"),
                (ende, "opacity: 0; transform: scale(1)"), (dauer_s, "opacity: 0; transform: scale(1)")]
    aus = max(start, ende - AUSBLENDEN_S)
    voll = min(start + AUFPLOPPEN_S, aus)
    klein = f"transform: scale({AUFPLOPPEN_SKALA:.2f})"
    return [(0.0, f"opacity: 0; {klein}; {_HALTEN}"), (start, f"opacity: 1; {klein}"),
            (voll, "opacity: 1; transform: scale(1)"), (aus, "opacity: 1; transform: scale(1)"),
            (ende, "opacity: 0; transform: scale(1)"), (dauer_s, "opacity: 0; transform: scale(1)")]


def _animation(name: str, dauer_s: float) -> str:
    return f"animation:{name} {dauer_s:.3f}s linear both"


def _block(nr: int, b: Block, dauer_s: float) -> tuple[str, list[str]]:
    """Ein Block: je Wort ein <span>, das vom Anfang des Wortes bis zum Anfang des naechsten GELB ist (das letzte bis
    zum Ende des Blocks); bei zwei Zeilen ein <br> an der Wortgrenze aus `b.zeilen`."""
    teile = [w.text.strip().upper() for w in b.worte]
    umbruch = next((k for k in range(1, len(teile)) if " ".join(teile[:k]) == b.zeilen[0]), None) \
        if len(b.zeilen) > 1 else None
    css = [_keyframes(f"ut-b{nr}", _auftritt(b.start_s, b.ende_s, dauer_s, b.letzter), dauer_s)]
    spans = []
    for k, (wort, text) in enumerate(zip(b.worte, teile)):
        name = f"ut-b{nr}-w{k + 1}"
        bis = b.worte[k + 1].start_s if k + 1 < len(b.worte) else b.ende_s
        css.append(_keyframes(name, [(0.0, f"color: {WEISS}; {_HALTEN}"), (wort.start_s, f"color: {GELB}; {_HALTEN}"),
                                     (bis, f"color: {WEISS}; {_HALTEN}"), (dauer_s, f"color: {WEISS}")], dauer_s))
        trenner = "" if k == 0 else "<br>" if k == umbruch else " "
        spans.append(f'{trenner}<span class="ut-wort" style="{_animation(name, dauer_s)}">{html.escape(text)}</span>')
    lage = " lage-figur" if b.lage == "figur" else ""
    return (f'<div class="ut-block{lage}" style="font-size:{b.groesse_px}px; {_animation(f"ut-b{nr}", dauer_s)}">'
            f'<p>{"".join(spans)}</p></div>'), css


def ebene(bloecke: list[Block], einblendungen: list[Einblendung], dauer_s: float) -> tuple[str, str]:
    """(HTML, CSS) der Ebene: je Block und je Einblendung ein Element mit eigenen Keyframes ueber `dauer_s`. Die
    Einblendung steht oben in der sicheren Zone in der Groesse des Schlagworts hochkant (`_s_schlagwort`); auf dem
    Figur-Schritt traegt sie auf-grund (Textfarbe, der Grund kann hell sein), ein Block dort lage-figur. Alle Texte
    laufen durch html.escape. Die Komposition legt das HTML in ein Element .untertitel ueber allen Schritten.
    Prozentwerte und Dauer rechnen mit `dauer_s` auf drei Stellen, wie die Dauer im HTML steht."""
    dauer_s = round(dauer_s, 3)
    teile: list[str] = []
    css: list[str] = []
    for nr, e in enumerate(einblendungen, 1):
        name = f"ut-e{nr}"
        css.append(_keyframes(name, _auftritt(e.start_s, e.ende_s, dauer_s), dauer_s))
        grund = " auf-grund" if e.auf_grund else ""
        teile.append(f'<div class="ut-einblendung{grund}" style="--s:{_s_schlagwort(e.text, "hoch"):.2f}; '
                     f'{_animation(name, dauer_s)}">{html.escape(e.text)}</div>')
    for nr, b in enumerate(bloecke, 1):
        block_html, block_css = _block(nr, b, dauer_s)
        teile.append(block_html)
        css += block_css
    return "\n".join(teile), "\n".join(css)

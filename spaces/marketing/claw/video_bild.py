"""Echte Bilder auf der Folie (08.12.2026). Ein Schritt mit der Vorlage `bildschirm` nennt nur die DATEI
(`datei: "<name>/<relativer/pfad.png>"`); das Bild kopiert die Werkbank am PC selbst aus einem freigegebenen Ordner
neben die Komposition. So zeigt eine Bildschirm-Folie nie ein Bild, das sich das Modell ausgedacht hat.

Gelesen wird nur aus freigegebenen Bildordnern: WERKBANK_BILD_WURZELN = "name=C:/pfad;name2=D:/pfad" (gleiches Format
wie WERKBANK_CODE_WURZELN; leer = keine, dann gibt es keine Bildschirm-Folien). Nichts ausserhalb der Ordner, keine
Verweise nach oben, keine versteckten Dateien oder Ordner, nur Bilder (ENDUNGEN) bis BILD_MAX_BYTES. Dieses Modul
importiert nichts Schweres und liest keine Bildinhalte.

`erlaubt` (Video-Setup je Marke, 16.12.2026) schraenkt die Ordner auf diese Namen ein: None = alle wie bisher, eine
leere Menge = keiner. Ein Name, den der Rechner nicht kennt, zaehlt nicht. Verglichen werden ganze Namen; jede andere
Form als set, frozenset, list oder tuple (auch eine Zeichenkette) heisst keiner (erlaubte_namen).

Clips (22.12.2026, Vorlage `clipszene`): kurze Videos (CLIP_ENDUNGEN bis CLIP_MAX_BYTES) kommen aus denselben
freigegebenen Ordnern und nach denselben Regeln (`finden_clip`). Bilder und Clips bleiben getrennt: `finden` und
`liste` kennen nur Bilder, `finden_clip` nur Clips.

Ordner des Auftrags (Stufe C, 23.12.2026): Bilder aus Motiven entstehen fuer genau einen Auftrag und liegen in seinem
Ordner. Ein Name, der mit `AUFTRAG/` beginnt, wird nie ueber einen eingerichteten Ordner gesucht (ein Eintrag namens
AUFTRAG in WERKBANK_BILD_WURZELN zaehlt nicht und wird nie genannt), sondern nur im Ordner, den der Aufrufer als
`auftrag_ordner` uebergibt; ohne ihn gibt es die Datei nicht. Dort gelten dieselben Regeln wie in einem freigegebenen
Ordner; `erlaubt` gilt dafuer nicht."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

LOG = logging.getLogger("video_bild")

ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")
BILD_MAX_BYTES = 8 * 1024 * 1024
CLIP_ENDUNGEN = (".mp4",)
CLIP_MAX_BYTES = 200 * 1024 * 1024
LISTE_MAX = 40            # so viele Eintraege bekommt das Modell hoechstens zur Auswahl
DATEI_MAX = 120           # Laenge von `datei` ("<name>/<rel>") auf der Folie
_SUCHE_MAX = 5000         # so viele Dateien je Ordner werden beim Auflisten hoechstens angesehen
ORDNER_MUSTER = re.compile(r"[a-z0-9_]{1,30}")   # Name eines Ordners, der gemeldet und zugeteilt wird
_gewarnt: set[str] = set()                       # Namen gegen das Muster, schon einmal im Protokoll
AUFTRAG = "auftrag"       # erster Teil eines Namens im Ordner des Auftrags; nie ein eingerichteter Ordner


def erlaubte_namen(erlaubt) -> frozenset[str] | None:
    """`erlaubt` als Menge ganzer Namen: None = alle; set, frozenset, list oder tuple = diese Zeichenketten (ohne
    AUFTRAG); jede andere Form (auch eine Zeichenkette, sonst traefe `in` Teilstuecke) = keiner."""
    if erlaubt is None:
        return None
    if isinstance(erlaubt, (set, frozenset, list, tuple)):
        return frozenset(n for n in erlaubt if isinstance(n, str) and n != AUFTRAG)
    return frozenset()


def wurzeln(erlaubt: frozenset[str] | None = None) -> dict[str, Path]:
    """{Name: Ordner} aus WERKBANK_BILD_WURZELN; nur vorhandene Ordner, mit `erlaubt` nur diese Namen (ganze
    Namen, siehe erlaubte_namen). Ein Eintrag namens AUFTRAG faellt immer weg."""
    menge = erlaubte_namen(erlaubt)
    aus: dict[str, Path] = {}
    for teil in os.environ.get("WERKBANK_BILD_WURZELN", "").split(";"):
        name, _, pfad = teil.partition("=")
        name, pfad = name.strip(), pfad.strip()
        if name and name != AUFTRAG and pfad and (menge is None or name in menge) and Path(pfad).is_dir():
            aus[name] = Path(pfad).resolve()
    return aus


def namen() -> list[str]:
    """Sortierte Namen der Bildordner nach ORDNER_MUSTER (zum Melden, nie Pfade). Ein Name gegen das Muster faellt
    weg und steht einmal je Prozess im Protokoll, gekuerzt und ohne Pfad."""
    gut = []
    for name in wurzeln():
        if ORDNER_MUSTER.fullmatch(name):
            gut.append(name)
        elif name not in _gewarnt:
            _gewarnt.add(name)
            LOG.warning("Bildordner %r passt nicht zum Muster und wird nicht gemeldet", name[:30])
    return sorted(gut)


def erlaubt(erlaubt: frozenset[str] | None = None) -> bool:
    return bool(wurzeln(erlaubt))


def _ist_datei(pfad: Path, wurzel: Path, endungen: tuple[str, ...], grenze: int) -> bool:
    """Liegt `pfad` (aufgeloest) unter `wurzel`, ist eine Datei mit einer der `endungen` und hoechstens `grenze`
    Bytes gross?"""
    try:
        echt = pfad.resolve()
        return (wurzel in echt.parents and echt.is_file() and echt.suffix.lower() in endungen
                and echt.stat().st_size <= grenze)
    except OSError:
        return False


def _ist_bild(pfad: Path, wurzel: Path) -> bool:
    return _ist_datei(pfad, wurzel, ENDUNGEN, BILD_MAX_BYTES)


def liste(erlaubt: frozenset[str] | None = None) -> list[str]:
    """Hoechstens LISTE_MAX Eintraege "<name>/<rel>", sortiert; nur erlaubte Bilder, nichts Verstecktes."""
    gefunden: list[str] = []
    for name, wurzel in wurzeln(erlaubt).items():
        gesehen = 0
        for ordner, unterordner, dateien in os.walk(wurzel):
            unterordner[:] = sorted(u for u in unterordner if not u.startswith("."))
            for datei in sorted(dateien):
                gesehen += 1
                if gesehen > _SUCHE_MAX:
                    break
                pfad = Path(ordner) / datei
                if datei.startswith(".") or pfad.suffix.lower() not in ENDUNGEN or not _ist_bild(pfad, wurzel):
                    continue
                eintrag = f"{name}/{pfad.relative_to(wurzel).as_posix()}"
                if len(eintrag) <= DATEI_MAX:
                    gefunden.append(eintrag)
            if gesehen > _SUCHE_MAX:
                break
    return sorted(gefunden)[:LISTE_MAX]


def _auftrag_wurzel(auftrag_ordner: Path | None) -> Path | None:
    """Der Ordner des Auftrags als Wurzel (aufgeloest), wenn es ihn gibt; sonst None."""
    if auftrag_ordner is None:
        return None
    try:
        wurzel = Path(auftrag_ordner).resolve()
        return wurzel if wurzel.is_dir() else None
    except (OSError, TypeError, ValueError):
        return None


def _finden(datei: str, erlaubt: frozenset[str] | None, endungen: tuple[str, ...], grenze: int,
            auftrag_ordner: Path | None = None) -> Path | None:
    """Pfad von `datei` ("<name>/<rel>") in einem freigegebenen Ordner, wenn sie eine der `endungen` hat und
    hoechstens `grenze` Bytes gross ist; kein Laufwerk, kein Pfad nach oben, nichts Verstecktes. Sonst None.
    Ist <name> AUFTRAG, ist der Ordner allein `auftrag_ordner` (ohne ihn: None); `erlaubt` gilt dann nicht."""
    if not isinstance(datei, str) or ":" in datei or datei.startswith(("/", "\\")):
        return None
    teile = datei.replace("\\", "/").split("/")
    if len(teile) < 2 or any(not t or t in ("..", ".") or t.startswith(".") for t in teile):
        return None
    if teile[0] == AUFTRAG:
        wurzel = _auftrag_wurzel(auftrag_ordner)
    else:
        wurzel = wurzeln(erlaubt).get(teile[0])
    if wurzel is None or Path(teile[-1]).suffix.lower() not in endungen:
        return None
    kandidat = wurzel.joinpath(*teile[1:])
    return kandidat.resolve() if _ist_datei(kandidat, wurzel, endungen, grenze) else None


def finden(datei: str, erlaubt: frozenset[str] | None = None, auftrag_ordner: Path | None = None) -> Path | None:
    """Pfad des Bilds `datei` ("<name>/<rel>") in einem freigegebenen Ordner (bei "auftrag/<rel>" nur in
    `auftrag_ordner`), sonst None."""
    return _finden(datei, erlaubt, ENDUNGEN, BILD_MAX_BYTES, auftrag_ordner)


def finden_clip(datei: str, erlaubt: frozenset[str] | None = None,
                auftrag_ordner: Path | None = None) -> Path | None:
    """Pfad des Clips `datei` ("<name>/<rel>.mp4") in einem freigegebenen Ordner, sonst None; dieselben Regeln wie
    `finden`, nur mit CLIP_ENDUNGEN und CLIP_MAX_BYTES."""
    return _finden(datei, erlaubt, CLIP_ENDUNGEN, CLIP_MAX_BYTES, auftrag_ordner)


VORLAGEN_MIT_BILD = ("bildschirm", "bildszene")   # Vorlagen, deren `datei` ein Bild aus einem freigegebenen Ordner ist
VORLAGEN_MIT_CLIP = ("clipszene",)                # Vorlagen, deren `datei` ein Clip aus einem freigegebenen Ordner ist


def aufloesen(szene: dict, erlaubt: frozenset[str] | None = None, auftrag_ordner: Path | None = None) -> list[str]:
    """Fehlersaetze zu den Schritten mit Bild (VORLAGEN_MIT_BILD: Bildschirm-Folie und Bildszene) und mit Clip
    (VORLAGEN_MIT_CLIP: Clip-Szene) der Szene (leer = gut): jede genannte Datei muss es in einem freigegebenen Ordner
    geben (bei "auftrag/<rel>" in `auftrag_ordner`). Aendert die Szene nicht; das Kopieren macht
    `video_rendern.szene_rendern`."""
    bild = szene.get("bild") if isinstance(szene, dict) else None
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    fehler: list[str] = []
    for st in schritte if isinstance(schritte, list) else []:
        if not isinstance(st, dict) or st.get("vorlage") not in VORLAGEN_MIT_BILD + VORLAGEN_MIT_CLIP:
            continue
        felder = {**st, **st["felder"]} if isinstance(st.get("felder"), dict) else st   # wie video_slides._felder
        datei = felder.get("datei")
        if st.get("vorlage") in VORLAGEN_MIT_CLIP:
            if finden_clip(datei, erlaubt, auftrag_ordner) is None:
                fehler.append(f"Das Bild nennt eine Clipdatei, die es nicht gibt: {str(datei)[:DATEI_MAX]}")
        elif finden(datei, erlaubt, auftrag_ordner) is None:
            fehler.append(f"Das Bild nennt eine Bilddatei, die es nicht gibt: {str(datei)[:DATEI_MAX]}")
    return fehler

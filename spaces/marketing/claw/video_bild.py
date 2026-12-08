"""Echte Bilder auf der Folie (08.12.2026). Ein Schritt mit der Vorlage `bildschirm` nennt nur die DATEI
(`datei: "<name>/<relativer/pfad.png>"`); das Bild kopiert die Werkbank am PC selbst aus einem freigegebenen Ordner
neben die Komposition. So zeigt eine Bildschirm-Folie nie ein Bild, das sich das Modell ausgedacht hat.

Gelesen wird nur aus freigegebenen Bildordnern: WERKBANK_BILD_WURZELN = "name=C:/pfad;name2=D:/pfad" (gleiches Format
wie WERKBANK_CODE_WURZELN; leer = keine, dann gibt es keine Bildschirm-Folien). Nichts ausserhalb der Ordner, keine
Verweise nach oben, keine versteckten Dateien oder Ordner, nur Bilder (ENDUNGEN) bis BILD_MAX_BYTES. Dieses Modul
importiert nichts Schweres und liest keine Bildinhalte."""
from __future__ import annotations

import os
from pathlib import Path

ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")
BILD_MAX_BYTES = 8 * 1024 * 1024
LISTE_MAX = 40            # so viele Eintraege bekommt das Modell hoechstens zur Auswahl
DATEI_MAX = 120           # Laenge von `datei` ("<name>/<rel>") auf der Folie
_SUCHE_MAX = 5000         # so viele Dateien je Ordner werden beim Auflisten hoechstens angesehen


def wurzeln() -> dict[str, Path]:
    """{Name: Ordner} aus WERKBANK_BILD_WURZELN; nur vorhandene Ordner."""
    aus: dict[str, Path] = {}
    for teil in os.environ.get("WERKBANK_BILD_WURZELN", "").split(";"):
        name, _, pfad = teil.partition("=")
        name, pfad = name.strip(), pfad.strip()
        if name and pfad and Path(pfad).is_dir():
            aus[name] = Path(pfad).resolve()
    return aus


def erlaubt() -> bool:
    return bool(wurzeln())


def _ist_bild(pfad: Path, wurzel: Path) -> bool:
    """Liegt `pfad` (aufgeloest) unter `wurzel`, ist eine Datei mit erlaubter Endung und nicht zu gross?"""
    try:
        echt = pfad.resolve()
        return (wurzel in echt.parents and echt.is_file() and echt.suffix.lower() in ENDUNGEN
                and echt.stat().st_size <= BILD_MAX_BYTES)
    except OSError:
        return False


def liste() -> list[str]:
    """Hoechstens LISTE_MAX Eintraege "<name>/<rel>", sortiert; nur erlaubte Bilder, nichts Verstecktes."""
    gefunden: list[str] = []
    for name, wurzel in wurzeln().items():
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


def finden(datei: str) -> Path | None:
    """Pfad des Bilds `datei` ("<name>/<rel>") in einem freigegebenen Ordner, sonst None."""
    if not isinstance(datei, str) or ":" in datei or datei.startswith(("/", "\\")):
        return None
    teile = datei.replace("\\", "/").split("/")
    if len(teile) < 2 or any(not t or t in ("..", ".") or t.startswith(".") for t in teile):
        return None
    wurzel = wurzeln().get(teile[0])
    if wurzel is None or Path(teile[-1]).suffix.lower() not in ENDUNGEN:
        return None
    kandidat = wurzel.joinpath(*teile[1:])
    return kandidat.resolve() if _ist_bild(kandidat, wurzel) else None


def aufloesen(szene: dict) -> list[str]:
    """Fehlersaetze zu den Bildschirm-Schritten der Szene (leer = gut): jede genannte Datei muss es in einem
    freigegebenen Ordner geben. Aendert die Szene nicht; das Kopieren macht `video_rendern.szene_rendern`."""
    bild = szene.get("bild") if isinstance(szene, dict) else None
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    fehler: list[str] = []
    for st in schritte if isinstance(schritte, list) else []:
        if not isinstance(st, dict) or st.get("vorlage") != "bildschirm":
            continue
        felder = {**st, **st["felder"]} if isinstance(st.get("felder"), dict) else st   # wie video_slides._felder
        datei = felder.get("datei")
        if finden(datei) is None:
            fehler.append(f"Das Bild nennt eine Bilddatei, die es nicht gibt: {str(datei)[:DATEI_MAX]}")
    return fehler

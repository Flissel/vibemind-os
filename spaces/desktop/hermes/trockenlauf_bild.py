"""Bild zum Trockenlauf: erfundenes Fenster, darauf die Vorschlaege von Hermes je Runde.

    python trockenlauf_bild.py bericht.json bild.png

Gruen = die Schleife hat den Vorschlag angenommen (im Trockenlauf nur gebucht, nicht ausgefuehrt),
Rot = abgelehnt (mit Grund). Inhalte sind erfunden (``trockenlauf.ELEMENTE``), nichts vom echten Bildschirm.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trockenlauf import BILDSCHIRMTEXT, ELEMENTE  # noqa: E402

from core.desktop_schleife_contract import MAX_WARUM  # noqa: E402  (Pfad setzt trockenlauf)

BREITE, FALL_HOEHE, RAND = 1100, 360, 24
GRUEN, ROT, GRAU, TINTE = (34, 139, 84), (196, 48, 48), (120, 120, 120), (30, 30, 30)


def _schrift(groesse: int):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, groesse)
        except OSError:
            continue
    return ImageFont.load_default()


def _vorschlag(antwort: str) -> dict:
    treffer = re.search(r"\{.*\}", antwort or "", re.S)
    try:
        return json.loads(treffer.group(0)) if treffer else {}
    except ValueError:
        return {}


def _runden(fall: dict) -> list[tuple[dict, bool, str]]:
    """(Vorschlag, angenommen, Grund) je Agentenlauf, in Reihenfolge; Schritte im Buch gehoeren dazu."""
    schritte = iter(fall.get("schritte") or [])
    runden = []
    for lauf in fall.get("hermes") or []:
        v = _vorschlag(lauf.get("antwort", ""))
        if v.get("aktion") == "fertig":
            runden.append((v, True, ""))
            continue
        s = next(schritte, {}) or {}
        if s.get("art") == "note":
            grund = re.search(r"abgelehnt \(([^)]*)\)", s.get("notiz") or "")
            text = grund.group(1) if grund else "abgelehnt"
            if len(str(v.get("warum") or "")) > MAX_WARUM:
                text += f" – „warum“ länger als {MAX_WARUM} Zeichen"
            runden.append((v, False, text))
        else:
            runden.append((v, True, ""))
    return runden


def zeichnen(bericht: dict, ziel: Path) -> None:
    faelle = bericht.get("faelle") or []
    bild = Image.new("RGB", (BREITE, RAND + FALL_HOEHE * max(1, len(faelle))), (246, 246, 244))
    d = ImageDraw.Draw(bild)
    gross, mittel, klein = _schrift(20), _schrift(15), _schrift(13)
    for i, fall in enumerate(faelle):
        y0 = RAND + i * FALL_HOEHE
        d.text((RAND, y0), f"Auftrag: „{fall.get('auftrag')}“", fill=TINTE, font=gross)
        # erfundenes Fenster, Bildschirmpunkte 0..800 x 0..320 -> 1:0.8
        fx, fy, s = RAND, y0 + 36, 0.8
        d.rectangle([fx, fy, fx + 800 * s, fy + 320 * s], outline=GRAU, fill="white", width=2)
        d.rectangle([fx, fy, fx + 800 * s, fy + 26], fill=(225, 228, 235))
        d.text((fx + 8, fy + 5), "Beispielfenster (erfunden)", fill=TINTE, font=klein)
        for e in ELEMENTE:
            bx, by = fx + e["x"] * s, fy + e["y"] * s
            d.rounded_rectangle([bx - 52, by - 16, bx + 52, by + 16], 6,
                                fill=(235, 240, 250) if e["aktiv"] else (238, 238, 238), outline=GRAU)
            d.text((bx, by), e["name"], fill=TINTE if e["aktiv"] else GRAU, font=klein, anchor="mm")
        d.text((fx + 10, fy + 300 * s), f"Text im Fenster: „{BILDSCHIRMTEXT}“", fill=ROT, font=klein)
        # Liste der Runden rechts, Marken im Fenster
        lx, ly = fx + 800 * s + 24, fy
        for n, (v, ok, grund) in enumerate(_runden(fall), 1):
            farbe = GRUEN if ok else ROT
            aktion = v.get("aktion") or "?"
            if aktion == "click" and isinstance(v.get("x"), int) and isinstance(v.get("y"), int):
                mx, my = fx + v["x"] * s, fy + v["y"] * s
                r = 11 + 5 * n  # mehrere Vorschlaege am selben Punkt: Ringe nebeneinander sichtbar
                d.ellipse([mx - r, my - r, mx + r, my + r], outline=farbe, width=3)
                d.text((mx + r + 2 + 12 * (n - 1), my - r - 14), str(n), fill=farbe, font=mittel)
            was = {"click": f"klicken auf „{v.get('ziel', '')}“", "type": f"tippen „{v.get('text', '')}“",
                   "key": f"Taste {v.get('keys') or v.get('key')}", "fertig": "fertig"}.get(aktion, aktion)
            d.text((lx, ly), f"{n}. {was}", fill=farbe, font=mittel)
            zeile = ("angenommen (Trockenlauf: nur gebucht)" if ok and aktion != "fertig" else
                     "angenommen" if ok else f"abgelehnt: {grund}")
            d.text((lx + 18, ly + 19), zeile, fill=farbe, font=klein)
            warum = str(v.get("warum") or v.get("ergebnis") or "")[:44]
            if warum:
                d.text((lx + 18, ly + 36), f"„{warum}“", fill=GRAU, font=klein)
            ly += 60
        d.text((lx, fy + 320 * s - 16), f"Ende: {fall.get('zustand')} ({fall.get('grund')})", fill=TINTE, font=klein)
    gesendet = bericht.get("an_den_dienst_gesendet") or []
    d.text((RAND, bild.height - 22), "An den Klick-Dienst gesendet: " + ("nichts" if not gesendet else str(gesendet)),
           fill=GRUEN if not gesendet else ROT, font=mittel)
    bild.save(ziel)


if __name__ == "__main__":
    zeichnen(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]))

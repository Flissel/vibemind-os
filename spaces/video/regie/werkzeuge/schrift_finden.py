"""Schriftfinder als eigener Prozess: Bildpfade als Argumente, letzte Zeile der Ausgabe ist eine JSON-Liste mit der Zahl
der Stellen je Bild, die nach Schrift aussehen. ``sichtpruefung`` startet die Datei direkt; so ist der Speicher (rund
3 GB) danach wieder frei. Er liest die Schrift nicht, findet aber auch kleine und schraege. Laedt nie etwas aus dem Netz
und laeuft auf dem Prozessor: Die Grafikkarte gehoert der Bilderzeugung.
"""

from __future__ import annotations

import json
import sys

BREITE = 1920                   # breiter wird kein Bild durchsucht


def main(bilder: list[str]) -> None:
    import easyocr
    import numpy as np
    from PIL import Image

    leser = easyocr.Reader(["en"], gpu=False, download_enabled=False, recognizer=False, verbose=False)
    stellen = []
    for bild in bilder:
        with Image.open(bild) as offen:
            [gerade], [schraeg] = leser.detect(np.asarray(offen.convert("RGB")), canvas_size=BREITE)
        stellen.append(len(gerade) + len(schraeg))
    print(f"\n{json.dumps(stellen)}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

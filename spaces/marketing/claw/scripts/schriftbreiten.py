"""Messung der Zeichenbreiten je Schriftfamilie der Werkbank (22.12.2026), Quelle von claw/schriftdateien/breiten.json.

Je Familie das schwerste normale Gewicht (dieselbe Datei, die die Komposition als --gewicht-anzeige laedt), je Zeichen
die Vorschubbreite in Tausendstel der Schriftgroesse; dazu das Mittel der Grossbuchstaben A bis Z und das breiteste
aller gemessenen Zeichen. video_untertitel rechnet daraus die Groesse der Untertitel. Braucht fontTools und brotli
(fuer woff2); beide sind im Test-venv nicht sicher da, darum laeuft das Skript nicht in den Tests, sondern von Hand,
wenn eine Schrift dazukommt.

Aufruf aus dem Wurzelordner des Repos:
    python spaces/marketing/claw/scripts/schriftbreiten.py [<ordner der schriftdateien>] [<ziel.json>]
Ohne Argumente: claw/schriftdateien und claw/schriftdateien/breiten.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

SCHRIFTDATEIEN = Path(__file__).resolve().parent.parent / "schriftdateien"
# Grossbuchstaben (die Untertitel stehen in Grossbuchstaben), Umlaute, Ziffern und die Satzzeichen gesprochener Saetze;
# Nachrunde: Auslassung, typografische Anfuehrungen (deutsch und franzoesisch) und Geviertstrich
ZEICHEN = ("ABCDEFGHIJKLMNOPQRSTUVWXYZ\u00c4\u00d6\u00dc0123456789 .,:;!?-\u2013%\u20ac&+/'\"()"
           "\u2026\u201e\u201c\u201a\u2018\u00bb\u00ab\u2014")
GROSS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def messen(ordner: Path) -> dict:
    familien: dict[str, tuple[int, Path]] = {}
    for datei in sorted(ordner.glob("*-normal.woff2")):
        m = re.fullmatch(r"(.+)-(\d+)-normal\.woff2", datei.name)
        if m and int(m.group(2)) >= familien.get(m.group(1), (0, datei))[0]:
            familien[m.group(1)] = (int(m.group(2)), datei)
    aus = {}
    for name, (gewicht, datei) in sorted(familien.items()):
        schrift = TTFont(datei)
        em = schrift["head"].unitsPerEm
        karte, breite = schrift.getBestCmap(), schrift["hmtx"]
        # ein Zeichen, das die Schrift nicht hat, fehlt im Eintrag (video_untertitel rechnet dann das breiteste)
        zeichen = {z: round(breite[karte[ord(z)]][0] * 1000 / em) for z in ZEICHEN if ord(z) in karte}
        gross = [zeichen[z] for z in GROSS if z in zeichen]
        aus[name] = {"gewicht": gewicht, "zeichen": zeichen, "mittel": round(sum(gross) / len(gross)),
                     "breitestes": max(zeichen.values())}           # ueber alle gemessenen Zeichen, nicht nur A-Z
        fehlt = "".join(z for z in ZEICHEN if z not in zeichen)
        print(name, gewicht, "mittel", aus[name]["mittel"], "breitestes", aus[name]["breitestes"], "fehlt", fehlt)
    return aus


def main(argv: list[str]) -> int:
    ordner = Path(argv[0]) if argv else SCHRIFTDATEIEN
    ziel = Path(argv[1]) if len(argv) > 1 else ordner / "breiten.json"
    ziel.write_text(json.dumps(messen(ordner), ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

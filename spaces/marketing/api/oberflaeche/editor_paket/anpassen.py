"""Uebernimmt das gebaute Editor-Paket aus sales-claw (sales-mcp/static/editor/) und biegt seine festen
Sales-Pfade auf die Marketing-Oberflaeche um. Kein Build: nur genaue Textersetzungen mit festen Zaehlern.

    python spaces/marketing/api/oberflaeche/editor_paket/anpassen.py <sales-claw>/sales-mcp/static/editor

Prueft zuerst die Pruefsummen der Quelle gegen ihr MANIFEST.json, dann jede Ersetzung (genau so oft wie
erwartet, sonst Abbruch ohne zu schreiben) und schreibt editor.js, editor.css und MANIFEST.json hierher.
Das MANIFEST nennt beide Pruefsummen: die der Quelle und die der angepassten Datei
(test_oberflaeche_editor.py prueft die angepassten)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent

# (alt, neu, Anzahl). Die Laenge von "/medien/datei/" steht einmal fest im Paket (slice(14)) - mit ersetzt.
ERSETZUNGEN = (
    ('if(t.startsWith("/medien/datei/"))try{t=decodeURIComponent(t.slice(14))}catch{t=t.slice(14)}',
     'if(t.startsWith("/oberflaeche/editor/medien/"))try{t=decodeURIComponent(t.slice(27))}'
     'catch{t=t.slice(27)}', 1),
    ('"/medien/datei/"', '"/oberflaeche/editor/medien/"', 2),
    ('"/marketing/editor/"', '"/oberflaeche/editor/"', 1),
    # Entwurfs-id aus der Speicher-Adresse (Rueckfall, wenn die Startdaten keine iid tragen)
    (r"/\/marketing\/editor\/([0-9a-fA-F-]{36})\//", r"/\/oberflaeche\/editor\/([0-9a-fA-F-]{36})\//", 1),
    ('"/marketing/schrift/schriften.css"', '"/oberflaeche/editor/schriften.css"', 1),
    # Mustergruss einer Vorlage: Platzhalter statt eines echten Vornamens (oeffentliches Repo)
    ("Bis bald,  \n**" + "Fel" + "ix** ", "Bis bald,  \n**Vorname** ", 1),
)
# Eigene Schrift der Editor-Oberflaeche (DM Sans, OFL): die zwei Dateien liegen hier neben dem Paket
CSS_ERSETZUNGEN = (("url(/marketing/schrift/", "url(/oberflaeche/editor/schrift/", 2),)
SCHRIFTEN = ("dm-sans-400-normal.woff2", "dm-sans-700-normal.woff2", "OFL-dm-sans.txt")
# Danach darf keine Sales-Adresse mehr im Paket stehen
VERBOTEN = ("/medien/datei/", "/marketing/", r"\/marketing\/", "Fel" + "ix")


def sha(roh: bytes) -> str:
    return hashlib.sha256(roh).hexdigest()


def anpassen(js: str, ersetzungen=ERSETZUNGEN) -> str:
    for alt, neu, anzahl in ersetzungen:
        gefunden = js.count(alt)
        if gefunden != anzahl:
            raise SystemExit(f"Erwartet {anzahl}x {alt[:40]!r}, gefunden {gefunden}x - Paket hat sich geaendert")
        js = js.replace(alt, neu)
    for rest in VERBOTEN:
        if rest in js:
            raise SystemExit(f"Nach dem Anpassen steht noch {rest!r} im Paket")
    return js


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    quelle = Path(argv[1])
    manifest = json.loads((quelle / "MANIFEST.json").read_text(encoding="utf-8"))
    roh_js, roh_css = (quelle / "editor.js").read_bytes(), (quelle / "editor.css").read_bytes()
    if sha(roh_js) != manifest["sha256"]["editor.js"] or sha(roh_css) != manifest["sha256"]["editor.css"]:
        raise SystemExit("Quelle passt nicht zu ihrem MANIFEST.json")
    js = anpassen(roh_js.decode("utf-8")).encode("utf-8")
    css = anpassen(roh_css.decode("utf-8"), CSS_ERSETZUNGEN).encode("utf-8")
    schriften = {n: (quelle.parent / "schriften" / n).read_bytes() for n in SCHRIFTEN}
    (HIER / "editor.js").write_bytes(js)
    (HIER / "editor.css").write_bytes(css)
    for n, roh in schriften.items():
        (HIER / n).write_bytes(roh)
    neu = {"quelle": manifest.get("quelle"), "gebaut": manifest.get("gebaut"),
           "sales_claw_sha256": manifest["sha256"],
           "sha256": {"editor.js": sha(js), "editor.css": sha(css),
                      **{n: sha(roh) for n, roh in schriften.items() if n.endswith(".woff2")}}}
    (HIER / "MANIFEST.json").write_text(json.dumps(neu, indent=2) + "\n", encoding="utf-8")
    print("angepasst:", neu["sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

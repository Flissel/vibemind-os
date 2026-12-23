"""Hilfen fuer die Tests der Kurzform (Werkbank-Kurzform, Stufe B, 23.12.2026).

``KONZEPT`` ist ein gueltiges Kurzvideo-Konzept der Version 2. Seine acht Abschnitte haben genau den Wortbau des
abgenommenen Probe-Reels (gleiche Wortzahlen je Abschnitt und gleiche Bildstarts, also gleiche Spannen: 6/9/3/9/8/5/12/7
Woerter, weitere Bilder ab Wort 5, 6, (1, 2), 4, -, -, 5, -), aber einen erfundenen, neutralen Text.
``bilder_anlegen`` legt die Bilder ``probe/a.png`` bis ``probe/n.png`` in einem Testordner an und gibt ihn frei."""
from __future__ import annotations

from pathlib import Path

ABSCHNITTE = [  # (sagt, Bilder: erste Datei, dann (Datei, bei) je weiteres)
    ("Der Teig ruht heute Nacht, lange.", "a", [("b", "lange")]),
    ("Mit wenig Hefe wird das Brot am Ende luftig.", "c", [("d", "am Ende")]),
    ("Mehl, Wasser, Salz.", "e", [("f", None), ("g", None)]),
    ("Ein Rezept hilft nichts, dann bleibt der Teig flach.", "h", [("i", "dann bleibt")]),
    ("Die Lösung: viel Zeit im Kühlschrank, über Nacht.", "j", []),
    ("Kein Kneten mehr am Morgen.", "k", []),
    ("Dein Ofen macht den Rest, und dein Brot bekommt eine dicke Kruste.", "l", [("m", "und dein")]),
    ("Wie lange ruht dein Teig bei dir?", "n", []),
]
DATEIEN = "abcdefghijklmn"


def _bild(x: str) -> dict:
    return {"bild": "bild", "datei": f"probe/{x}.png"}


def _abschnitt(sagt: str, erstes: str, weitere: list[tuple[str, str | None]]) -> dict:
    a = {"sagt": sagt, **_bild(erstes)}
    if weitere:
        a["weitere"] = [{**_bild(x), **({"bei": bei} if bei else {})} for x, bei in weitere]
    return a


def _abschnitte() -> list[dict]:
    liste = [_abschnitt(*t) for t in ABSCHNITTE]
    liste[4]["schlagwort"] = "Zeit statt Hefe"
    return liste


KONZEPT = {
    "version": 2,
    "thema": "Brot mit langer Teigruhe",
    "zielgruppe": "Menschen, die zu Hause Brot backen",
    "bauanleitung": None,
    "sekunden": 30,
    "hook": "Weniger Hefe, mehr Geschmack.",
    "kernaussage": "Zeit ersetzt Hefe und Arbeit.",
    "abschluss": "Frage nach der eigenen Teigruhe.",
    "auftrag": None,
    "abschnitte": _abschnitte(),
}


def bilder_anlegen(tmp_path: Path, monkeypatch) -> Path:
    """Legt ``a.png`` bis ``n.png`` (je ein paar Bytes) im Ordner ``probe`` an und gibt ihn als Bildordner
    ``probe`` frei (``WERKBANK_BILD_WURZELN``). Rueckgabe: der Ordner."""
    ordner = tmp_path / "probe"
    ordner.mkdir(parents=True, exist_ok=True)
    for x in DATEIEN:
        (ordner / f"{x}.png").write_bytes(b"\x89PNG-probe")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"probe={ordner}")
    return ordner

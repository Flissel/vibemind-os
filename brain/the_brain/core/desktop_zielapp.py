"""Welche App ein Desktop-Auftrag meint, als Schlüssel für den Starter des zweiten Ausführers.

Der Starter (``spaces/desktop/starter/zielapp.py``) kennt zu jedem Schlüssel das Programm; ein Test hält beide
Tabellen gleich. Geraten wird nie: Nennt der Satz Wörter zweier Apps, ist es keine.
"""
from __future__ import annotations

import re
import unicodedata

WOERTER: dict[str, tuple[str, ...]] = {
    "textverarbeitung": ("word", "winword", "textverarbeitung", "word-dokument", "word-datei"),
    "tabellenkalkulation": ("excel", "tabellenkalkulation", "excel-tabelle", "excel-datei"),
    "editor": ("editor", "texteditor", "text-editor", "notepad", "windows-editor"),
}

_APP = {wort: app for app, woerter in WOERTER.items() for wort in woerter}
# Was durch solche Zeichen verbunden ist, bleibt ein Wort: „Video-Editor“ und „editor.example.com“ sind kein Editor.
_WORT = re.compile(r"\w+(?:[-./\\:@]+\w+)*")


def ziel_app(auftrag: str) -> str | None:
    """Der Schlüssel der einen App, die der Satz nennt, sonst ``None``."""
    text = unicodedata.normalize("NFKC", auftrag).replace("\u2010", "-").casefold()
    genannt: set[str] = set()
    in_zusammensetzungen: set[str] = set()      # benennen keine App, sprechen aber gegen eine andere
    for wort in _WORT.findall(text):
        if wort in _APP:
            genannt.add(_APP[wort])
        else:
            in_zusammensetzungen.update(_APP[teil] for teil in re.split(r"\W+", wort) if teil in _APP)
    return genannt.pop() if len(genannt) == 1 and in_zusammensetzungen <= genannt else None

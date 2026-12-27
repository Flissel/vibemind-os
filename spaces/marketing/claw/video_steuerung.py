"""Video-Steuerung (27.12.2026): acht Vorgaben fuer Ton und Aufbau eines Videos, ihre erlaubten Werte, die fertigen
Buendel und die Rangfolge. Nur Standardbibliothek, kein Import aus `spaces`.

Je Feld gilt: das Konzept, dann der Wert der Marke (`video_<schluessel>` im Kopfteil von Marke.md), dann das Buendel
der Marke (`video_buendel`). Ist nirgends etwas gesetzt, gilt der Zustand `bisher` (None): alle Texte bleiben, wie sie
ohne Steuerung waren. Ist mindestens ein Feld gesetzt, kommen die uebrigen aus GRUNDSATZ, nicht aus `bisher`.

Ein ungueltiger Wert zaehlt als nicht gesetzt; ein Konzept gilt nur ganz (alle acht Schluessel gueltig) oder gar
nicht. Keine Funktion wirft, gleich welche Form die Eingabe hat (nur `marke_ohne_video` verlangt einen Text).
"""
from __future__ import annotations

WERTE: dict[str, tuple[str, ...]] = {
    "vorwissen": ("laie", "praktiker", "fachperson"),
    "ziel": ("neugier", "entscheiden", "lernen", "handeln"),
    "ton": ("locker", "freundlich_sachlich", "nuechtern"),
    "anrede": ("du", "sie"),
    "humor": ("keiner", "leicht", "deutlich"),
    "spannung": ("ruhig", "mittel", "aufregend"),
    "erzaehlform": ("erklaerung", "fallgeschichte", "frage_antwort", "schritt_fuer_schritt"),
    "belege": ("unterlagen", "quelle_nennen"),
}
SCHLUESSEL: tuple[str, ...] = tuple(WERTE)


def _satz(*werte: str) -> dict[str, str]:
    """Acht Werte in der Reihenfolge von SCHLUESSEL."""
    return dict(zip(SCHLUESSEL, werte, strict=True))


BUENDEL: dict[str, dict[str, str]] = {
    "bisher": {},
    "fortbildung": _satz("fachperson", "lernen", "freundlich_sachlich", "sie", "keiner", "ruhig", "erklaerung",
                         "quelle_nennen"),
    "entscheider": _satz("praktiker", "entscheiden", "nuechtern", "sie", "keiner", "mittel", "erklaerung",
                         "unterlagen"),
    "jung_locker": _satz("laie", "neugier", "locker", "du", "deutlich", "aufregend", "fallgeschichte", "unterlagen"),
}
# fuer Felder, die niemand gesetzt hat, sobald mindestens eines gesetzt ist
GRUNDSATZ: dict[str, str] = _satz("laie", "entscheiden", "freundlich_sachlich", "sie", "leicht", "mittel",
                                  "erklaerung", "unterlagen")

MARKE_PRAEFIX = "video_"
MARKE_BUENDEL = "video_buendel"
MARKE_SCHLUESSEL: tuple[str, ...] = (MARKE_BUENDEL, *(MARKE_PRAEFIX + s for s in SCHLUESSEL))


def _erlaubt(schluessel: str, wert: object) -> bool:
    return isinstance(wert, str) and wert in WERTE[schluessel]


def marke_wert_gueltig(schluessel: str, wert: object) -> bool:
    """Darf `wert` unter `schluessel` (einer aus MARKE_SCHLUESSEL) in Marke.md stehen? `bisher` ist ein gueltiges
    Buendel; jeder andere Schluessel ist ungueltig."""
    if schluessel not in MARKE_SCHLUESSEL:
        return False
    if schluessel == MARKE_BUENDEL:
        return isinstance(wert, str) and wert in BUENDEL
    return _erlaubt(schluessel.removeprefix(MARKE_PRAEFIX), wert)


def marke_ohne_video(text: str) -> str:
    """Der Text einer Marke.md ohne die Zeilen der Video-Vorgaben (MARKE_SCHLUESSEL) im Kopfteil: sie steuern nur die
    Werkbank und sind kein Material fuer ein Modell. Alles andere bleibt Zeichen fuer Zeichen, auch ein Text ohne
    (geschlossenen) Kopfteil."""
    zeilen = text.split("\n")
    ende = next((i for i, z in enumerate(zeilen) if i and z.strip() == "---"), None)
    if ende is None or zeilen[0].lstrip("\ufeff").strip() != "---":
        return text
    kopf = [z for z in zeilen[:ende] if z.partition(":")[0].strip().casefold() not in MARKE_SCHLUESSEL]
    return "\n".join(kopf + zeilen[ende:])


def gueltig(roh: object) -> bool:
    """Ist `roh` eine vollstaendige Steuerung (alle acht Schluessel da und gueltig)? Weitere Schluessel stoeren
    nicht."""
    return isinstance(roh, dict) and all(_erlaubt(s, roh.get(s)) for s in SCHLUESSEL)


def aufloesen(konzept: object, marke: dict | None) -> dict[str, str] | None:
    """Die geltende Steuerung: genau die acht Schluessel in Reihenfolge, oder None (Zustand `bisher`). `konzept` ist
    die Steuerung aus dem Konzept, `marke` sind die Werte aus dem Kopfteil von Marke.md. Das Ergebnis ist immer ein
    neues dict."""
    if gueltig(konzept):
        return {s: konzept[s] for s in SCHLUESSEL}
    werte = marke if isinstance(marke, dict) else {}
    name = werte.get(MARKE_BUENDEL)
    gesetzt = dict(BUENDEL[name]) if marke_wert_gueltig(MARKE_BUENDEL, name) else {}
    for s in SCHLUESSEL:
        wert = werte.get(MARKE_PRAEFIX + s)
        if _erlaubt(s, wert):
            gesetzt[s] = wert
    return {s: gesetzt.get(s, GRUNDSATZ[s]) for s in SCHLUESSEL} if gesetzt else None

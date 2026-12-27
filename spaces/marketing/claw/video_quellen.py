"""Quellenzeile einer Szene (27.12.2026): aus den geprueften Belegen wird der kurze Text "Quelle: Leitlinie 2024", den
video_slides.komposition auf die Folie setzt. Nur Standardbibliothek, kein Import aus `spaces`; wirft nie, gleich welche
Form die Belege haben (der Ton der Szene ist an der Stelle schon bezahlt).

Genannt wird der letzte Teil des Dokumentnamens ohne Dateiendung, Unterstriche als Leerzeichen. Nie genannt werden der
Auftrag, das Konzept, die Marke.md der Firma und deren fruehere Fassungen: das sind keine Quellen fuer Zuschauer.
"""
from __future__ import annotations

import re
import unicodedata

QUELLEN_MAX = 3
ZEILE_MAX = 110
TRENNER = " · "
_INTERN = ("auftrag", "konzept", "konzept-datei")       # Quellennamen aus video_texte und video_kontext
_MARKE = "marke"                                        # Marke.md, auch in einem Firmenordner und ohne Endung
_MARKE_VERLAUF = "marke-verlauf"                        # = markenprofil.VERLAUF (ein Test haelt beide gleich)
_ENDUNG = re.compile(r"(.+?)(?:\.(?:pdf|docx|doc|md|txt|html|pptx|xlsx))+", re.I)


def _anzeigename(quelle: object) -> str:
    """Der lesbare Name eines Dokuments; "" fuer alles, was nicht genannt wird."""
    if not isinstance(quelle, str) or quelle.strip().casefold() in _INTERN:
        return ""
    teile = [t.strip() for t in quelle.replace("\\", "/").split("/") if t.strip()]
    if not teile or _MARKE_VERLAUF in (t.casefold() for t in teile[:-1]):
        return ""
    # unsichtbare und nicht schreibbare Zeichen fallen weg, Umlaute aus zwei Zeichen (Mac) werden eines
    name = "".join(z for z in unicodedata.normalize("NFC", teile[-1])
                   if z.isspace() or not unicodedata.category(z).startswith("C"))
    name = " ".join(name.replace("_", " ").split())
    ohne_endung = _ENDUNG.fullmatch(name)
    name = ohne_endung.group(1).strip() if ohne_endung else name
    return "" if name.casefold() == _MARKE else name


def quellenzeile(belege: object) -> str:
    """"Quelle: A" oder "Quellen: A · B · C" aus [{"aussage", "quelle"}]: jede Quelle einmal, in der Reihenfolge der
    Belege, hoechstens QUELLEN_MAX und zusammen hoechstens ZEILE_MAX Zeichen (Schnitt an der Wortgrenze mit "…").
    Ohne nennbare Quelle ""."""
    namen: dict[str, str] = {}
    for b in belege if isinstance(belege, list) else []:
        name = _anzeigename(b.get("quelle")) if isinstance(b, dict) else ""
        if name:
            namen.setdefault(name.casefold(), name)
    gezeigt = list(namen.values())[:QUELLEN_MAX]
    if not gezeigt:
        return ""
    kopf = "Quelle: " if len(gezeigt) == 1 else "Quellen: "
    text, platz = TRENNER.join(gezeigt), ZEILE_MAX - len(kopf)
    if len(text) > platz:
        kurz = text[:platz - 1]
        if not text[platz - 1].isspace() and " " in kurz:      # mitten im Wort: bis zum letzten ganzen Wort
            kurz = kurz.rsplit(" ", 1)[0]
        text = kurz.rstrip(" ·,;:-") + "…"
    return kopf + text

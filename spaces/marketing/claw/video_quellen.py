"""Quellenzeile einer Szene (27.12.2026): aus den geprueften Belegen wird der kurze Text "Quelle: Leitlinie 2024", den
video_slides.komposition auf die Folie setzt. Nur Standardbibliothek, kein Import aus `spaces`; wirft nie, gleich welche
Form die Belege haben (der Ton der Szene ist an der Stelle schon bezahlt).

Genannt wird der letzte Teil des Dokumentnamens ohne Dateiendung, Unterstriche als Leerzeichen, eine Webadresse ohne
Abfrage und Sprungmarke. Nie genannt werden interne Namen (_INTERN: Auftrag, Konzept, Marke.md und der Auszug aus den
Unterlagen; in jedem Ordner, mit und ohne Endung), fruehere Fassungen der Marke.md und alles unter "bezug/" (auch
als "./bezug/" oder "../bezug/"): das sind Notizen aus Rowboat (Konzepte, Firmen), sie koennen den Namen eines Kunden
tragen.
"""
from __future__ import annotations

import re
import unicodedata

QUELLEN_MAX = 3
ZEILE_MAX = 110
TRENNER = " · "
# Namen aus anderen Modulen, casefold (ein Test haelt sie gleich): video_texte.AUFTRAG und KONZEPT,
# video_kontext.KONZEPT_DATEI und BEZUG_PRAEFIX, stil_werkbank.FAKTEN_NAME, markenprofil.VERLAUF
_INTERN = ("auftrag", "konzept", "konzept-datei", "marke", "unterlagen der firma (auszug)")
_BEZUG = "bezug"
_MARKE_VERLAUF = "marke-verlauf"
_ADRESSE = re.compile(r"(?:^|/)\s*(?:https?://|www\.)[^?#]*", re.I)
_ENDUNG = re.compile(r"(.+?)(?:\.(?:pdf|docx|doc|md|txt|html|pptx|xlsx))+", re.I)


def _anzeigename(quelle: object) -> str:
    """Der lesbare Name eines Dokuments; "" fuer alles, was nicht genannt wird."""
    if not isinstance(quelle, str):
        return ""
    # unsichtbare und nicht schreibbare Zeichen fallen weg, Umlaute aus zwei Zeichen (Mac) werden eines
    pfad = "".join(z for z in unicodedata.normalize("NFC", quelle)
                   if z.isspace() or not unicodedata.category(z).startswith("C")).replace("\\", "/")
    adresse = _ADRESSE.search(pfad)
    if adresse:
        pfad = pfad[:adresse.end()]
    teile = [t.strip() for t in pfad.split("/") if t.strip() not in ("", ".", "..")]
    ordner = [t.casefold() for t in teile[:-1]]
    if not teile or ordner[:1] == [_BEZUG] or _MARKE_VERLAUF in ordner:
        return ""
    name = " ".join(teile[-1].replace("_", " ").split())
    ohne_endung = _ENDUNG.fullmatch(name)
    name = ohne_endung.group(1).strip() if ohne_endung else name
    return "" if name.casefold() in _INTERN else name


def quellenzeile(belege: object) -> str:
    """"Quelle: A" oder "Quellen: A · B · C" aus [{"aussage", "quelle"}]: jede Quelle einmal, in der Reihenfolge der
    Belege, hoechstens QUELLEN_MAX und zusammen hoechstens ZEILE_MAX Zeichen (Schnitt an der Wortgrenze mit "…";
    bleibt danach nur ein Name sichtbar, steht "Quelle:"). Ohne nennbare Quelle ""."""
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
        kurz = kurz.rstrip(" ·,;:-")
        if len(kurz) <= len(gezeigt[0]):
            kopf = "Quelle: "
        text = kurz + "…"
    return kopf + text

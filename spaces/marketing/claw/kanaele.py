"""Tabelle Art -> Kanaele (Spec 2026-12-25-kanaele-beliefern-design.md, 7.2): die EINE Stelle, an der Marketing
weiss, welches fertige Stueck auf welchen Beitragskanal passt und wie lang der Text dort sein darf.

Reine Funktionen ohne Ein- und Ausgabe. API (api/verteiler.py) und Auftrags-Arbeiter lesen nur diese Tabelle.
Ein neuer Kanal braucht hier eine Zeile; das Tor dahinter bleibt die Kanalliste der DB-Funktion
marketing.versandauftrag_anlegen (db/093), denn zustellen muss ihn Sales.

Grenzen mit 0 heissen "prueft Sales beim Anlegen des Entwurfs" (dort gibt es eine Absage mit Grund).
Texte gehen deutsch hinaus wie heute; der Hausstil (claw/stil.py) gilt fuer jeden Kanaltext."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from spaces.marketing.claw import stil

MIB = 1024 * 1024
DATEI_ENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".mp4")
BILD_ENDUNGEN = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_ENDUNGEN = (".mp4",)
KI_ZEILE = "KI-generiert"
TAG_VORGABE = 3
TAG_MAX = 20
BETREFF_MAX = 300           # wie api/teilen.BETREFF_MAX: das Thema fuer Kanaele ohne eigenen Titel
AUSLASSUNG = "…"
SCHLAGWORTE_MAX = 10
BILD_VERHAELTNISSE = ("1:1", "4:5")

_MARKE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")       # deckt die Firmen-ID (db/050) ab
_LINK = re.compile(r"^https://[^\s\"'<>]{1,300}$")
_VORLAGE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")        # wie api/pult._VORLAGE
_SCHLAGWORT = re.compile(r"^#?[^\W_][\w-]{0,39}$")


@dataclass(frozen=True)
class Kanal:
    name: str
    text_max: int
    text_mit_medium_max: int
    titel_max: int              # 0 = der Kanal hat keinen eigenen Titel
    bilder: bool
    bild_bytes_max: int         # 0 = Sales prueft
    video: bool
    video_pflicht: bool
    video_bytes_max: int        # 0 = Sales prueft
    video_dauer_max_s: int      # 0 = Sales prueft
    hochkant_pflicht: bool
    markdown: bool


KANAELE: dict[str, Kanal] = {k.name: k for k in (
    Kanal("bluesky_post", 300, 300, 0, True, 1_000_000, False, False, 0, 0, False, False),
    Kanal("mastodon_post", 500, 500, 0, True, 0, True, False, 40 * MIB, 0, False, False),
    Kanal("telegram_kanal_post", 4096, 1024, 0, True, 0, True, False, 50 * MIB, 0, False, False),
    Kanal("discord_post", 2000, 2000, 0, True, 10 * MIB, True, False, 10 * MIB, 0, False, False),
    Kanal("devto_post", 5000, 5000, 128, False, 0, False, False, 0, 0, False, True),
    Kanal("youtube_post", 5000, 5000, 100, False, 0, True, True, 0, 180, True, False),
    Kanal("linkedin_post", 3000, 3000, 0, True, 0, True, False, 0, 0, False, False),
)}

ARTEN: dict[str, tuple[str, ...]] = {
    "textbeitrag": ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "linkedin_post",
                    "devto_post"),
    "bildbeitrag": ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "linkedin_post"),
    "reel": ("mastodon_post", "telegram_kanal_post", "discord_post", "youtube_post", "linkedin_post"),
    "auftrag": ("mastodon_post", "telegram_kanal_post", "discord_post", "youtube_post", "linkedin_post"),
    "teaser": ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "linkedin_post"),
    "podcast": (),              # heute nimmt kein Kanal Ton
}

# Arten, deren Stueck ohne passendes Medium keins ist: der Kanal faellt weg. Der Newsletter-Anriss geht ohne Bild.
MEDIUM_PFLICHT = ("bildbeitrag", "reel", "auftrag")


@dataclass(frozen=True)
class Medium:
    name: str
    art: str                    # bild | video
    bytes: int
    dauer_s: float | None = None
    hochkant: bool | None = None


@dataclass(frozen=True)
class Marke:
    kanaele: tuple[str, ...]
    link: str = ""
    schlagworte: tuple[str, ...] = ()
    bild: str = ""              # "", "1:1", "4:5"
    newsletter_vorlage: str = ""


def _liste(wert) -> list:
    return wert if isinstance(wert, list) else []


def _schlagworte(roh: Iterable) -> list[str]:
    """Gueltige Schlagworte mit #, hoechstens SCHLAGWORTE_MAX; alles andere faellt weg."""
    ergebnis: list[str] = []
    for s in list(roh or ())[:SCHLAGWORTE_MAX]:
        if isinstance(s, str) and _SCHLAGWORT.fullmatch(s.strip()):
            s = s.strip()
            ergebnis.append(s if s.startswith("#") else "#" + s)
    return ergebnis


def _marke(eintrag: dict) -> Marke:
    kanaele: list[str] = []
    for k in _liste(eintrag.get("kanaele")):
        if isinstance(k, str) and k in KANAELE and k not in kanaele:
            kanaele.append(k)
    link = eintrag.get("link")
    link = link.strip() if isinstance(link, str) and _LINK.fullmatch(link.strip()) else ""
    schlagworte = _schlagworte(_liste(eintrag.get("schlagworte")))
    bild = eintrag.get("bild")
    bild = bild if isinstance(bild, str) and bild in BILD_VERHAELTNISSE else ""
    vorlage = eintrag.get("newsletter_vorlage")
    vorlage = vorlage if isinstance(vorlage, str) and _VORLAGE.fullmatch(vorlage) else ""
    return Marke(tuple(kanaele), link, tuple(schlagworte), bild, vorlage)


def marken_lesen(roh: str | None) -> dict[str, Marke]:
    """Einstellung je Marke aus MARKETING_VERTEILER_MARKEN. Wirft nie: unlesbar heisst "keine Marke",
    unbekannte Kanaele, Links ohne https:// und unbekannte Werte fallen weg."""
    if not isinstance(roh, str) or not roh.strip():
        return {}
    try:
        daten = json.loads(roh)
    except ValueError:
        return {}
    if not isinstance(daten, dict):
        return {}
    marken: dict[str, Marke] = {}
    for name, eintrag in daten.items():
        if isinstance(name, str) and _MARKE.fullmatch(name) and isinstance(eintrag, dict):
            marken[name] = _marke(eintrag)
    return marken


def _endung(name: str) -> str:
    n = name.lower()
    return next((e for e in DATEI_ENDUNGEN if n.endswith(e)), "")


def _medium_passt(k: Kanal, m: Medium) -> bool:
    endung = _endung(m.name)
    if m.art == "bild":
        return (endung in BILD_ENDUNGEN and k.bilder
                and (k.bild_bytes_max == 0 or 0 <= m.bytes <= k.bild_bytes_max))
    if m.art == "video":
        if endung not in VIDEO_ENDUNGEN or not k.video:
            return False
        if k.video_bytes_max and not 0 <= m.bytes <= k.video_bytes_max:
            return False
        if k.video_dauer_max_s and (m.dauer_s is None or not 0 < m.dauer_s <= k.video_dauer_max_s):
            return False
        return not k.hochkant_pflicht or m.hochkant is True
    return False


def passende_kanaele(art: str, erlaubt: Iterable[str], medium: Medium | None) -> list[tuple[str, bool]]:
    """(Kanal, mit_medium) in Tabellenreihenfolge: in der Tabelle fuer die Art UND fuer die Marke erlaubt UND das
    Medium passt. Passt es nicht, faellt der Kanal bei Bild und Video weg; beim Anriss geht er ohne Medium."""
    erlaubt = set(erlaubt)
    ergebnis: list[tuple[str, bool]] = []
    for name in ARTEN.get(art, ()):
        if name not in erlaubt:
            continue
        k = KANAELE[name]
        passt = medium is not None and _medium_passt(k, medium)
        if passt:
            ergebnis.append((name, True))
        elif art not in MEDIUM_PFLICHT and not k.video_pflicht:
            ergebnis.append((name, False))
    return ergebnis


def grenze(kanal: str, mit_medium: bool) -> int:
    k = KANAELE[kanal]
    return k.text_mit_medium_max if mit_medium else k.text_max


def kuerzen(text: str, maximal: int) -> str:
    """An einer Wortgrenze kuerzen; gekuerzt endet der Text mit der Auslassung und ist nie laenger als maximal."""
    text = (text or "").strip()
    if len(text) <= maximal:
        return text
    if maximal <= 0:
        return ""
    stueck = text[:maximal - len(AUSLASSUNG)]
    luecke = max(stueck.rfind(" "), stueck.rfind("\n"))
    if luecke > 0:
        stueck = stueck[:luecke]
    return stueck.rstrip(" \n\t,;:-") + AUSLASSUNG


def abschliessen(text: str, maximal: int, link: str = "", schlagworte: Sequence[str] = (),
                 ki_zeile: bool = False) -> str:
    """Hausstil, dann Platz fuer Link und KI-Zeile abziehen und den Rest kuerzen; die Schlagworte kommen nur dazu,
    wenn sie ganz passen. Link und KI-Zeile fallen nie dem Kuerzen zum Opfer (die KI-Zeile ist die letzte)."""
    rumpf, _ = stil.hausstil((text or "").strip())
    schwanz_teile = [t for t in (link.strip() if link else "", KI_ZEILE if ki_zeile else "") if t]
    schwanz = "".join("\n" + t for t in schwanz_teile)
    while schwanz_teile and len(schwanz) + 1 + len(AUSLASSUNG) > maximal:
        schwanz_teile.pop(0)        # nur bei unsinnig kleiner Grenze: erst der Link, dann die KI-Zeile
        schwanz = "".join("\n" + t for t in schwanz_teile)
    platz = maximal - len(schwanz)
    rumpf = kuerzen(rumpf, platz)
    tags = " ".join(_schlagworte(schlagworte))
    if tags and len(rumpf) + 2 + len(tags) <= platz:
        rumpf = f"{rumpf}\n\n{tags}" if rumpf else tags
    if not rumpf:
        return schwanz.lstrip("\n")
    return rumpf + schwanz


# Text-Ersatz je Kanal (Spec 7.4): aus welchem Ausgangstext, in dieser Reihenfolge.
_ERSATZ_QUELLE: dict[str, tuple[str, ...]] = {
    "bluesky_post": ("text_kurz",),
    "mastodon_post": ("text_kurz", "text_lang"),
    "telegram_kanal_post": ("text_lang",),
    "discord_post": ("text_lang",),
    "linkedin_post": ("text_lang",),
    "devto_post": ("text_lang",),
    "youtube_post": ("text_lang",),
}


def _text(texte: Mapping[str, str], schluessel: str) -> str:
    wert = texte.get(schluessel)
    return wert.strip() if isinstance(wert, str) else ""


def betreff_fuer(kanal: str, titel: str, nachricht: str) -> str:
    """Titel (devto, YouTube) bzw. Thema (alle anderen Kanaele) - die DB-Funktion verlangt es nicht leer."""
    k = KANAELE[kanal]
    if k.titel_max:
        return kuerzen(titel, k.titel_max)
    return kuerzen(titel or nachricht, BETREFF_MAX)


def ersatz(kanal: str, texte: Mapping[str, str], mit_medium: bool) -> dict | None:
    """{"nachricht", "betreff"} deterministisch aus titel, text_lang, text_kurz; None ohne Ausgangstext (dann
    entsteht fuer den Kanal kein Auftrag). Kanaele mit Titelpflicht brauchen einen Titel."""
    if kanal not in KANAELE or not isinstance(texte, Mapping):
        return None
    quelle = next((t for t in (_text(texte, s) for s in _ERSATZ_QUELLE[kanal]) if t), "")
    if not quelle:
        return None
    titel = _text(texte, "titel")
    if KANAELE[kanal].titel_max and not titel:
        return None
    nachricht = kuerzen(quelle, grenze(kanal, mit_medium))
    return {"nachricht": nachricht, "betreff": betreff_fuer(kanal, titel, nachricht)}


# Breite 552 = 600 minus Standardabstand 2 x 24 (claw/bildplaetze), Name wie bildplaetze.platzhalter_name
# Masse innerhalb der Blockpruefung (db/058: width 1-600, height 0-600)
_PLATZ_MASSE = {"1:1": (552, 552, "platzhalter-1x1.png"), "4:5": (480, 600, "platzhalter-4x5.png")}


def bildbeitrag_dokument(titel: str, text: str, verhaeltnis: str) -> dict:
    """Blockdokument des Bildbeitrags: Ueberschrift, Text und genau ein leerer Bildplatz (Platzhalter), den der
    Bild-Arbeiter fuellt. Unbekanntes Verhaeltnis -> 1:1."""
    b, h, platzhalter = _PLATZ_MASSE.get(verhaeltnis, _PLATZ_MASSE["1:1"])
    return {
        "root": {"type": "EmailLayout", "data": {"backdropColor": "#F5F4F0", "canvasColor": "#FFFFFF",
                                                 "textColor": "#1C1B18", "childrenIds": ["titel", "bild", "text"]}},
        "titel": {"type": "Heading", "data": {"style": {}, "props": {"text": (titel or "").strip(), "level": "h1"}}},
        "bild": {"type": "Image", "data": {"style": {}, "props": {
            "url": "medien:" + platzhalter, "alt": "", "width": b, "height": h}}},
        "text": {"type": "Text", "data": {"style": {}, "props": {"text": (text or "").strip()}}},
    }

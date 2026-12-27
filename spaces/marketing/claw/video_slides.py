"""Slide-Vorlagen der Video-Werkbank (11.11.2026): Bildplan pruefen, auf Satzgrenzen legen, als HyperFrames-
Komposition (HTML, 1920x1080 oder hochkant 1080x1920, 30 fps) ausgeben.

Ein Bildplan (`bild`) hat 2 bis 5 Schritte `{"vorlage", "ab_satz", <Felder der Vorlage>}`. Ein Schritt beginnt
am Satz `ab_satz` der gesprochenen Szene und steht bis zum Beginn des naechsten Schritts. Die Vorlagen liegen als
HTML-Bausteine unter video_werkbank/vorlagen/ (rahmen.html, <vorlage>.html, stil.css); Schriften kommen aus
claw/schriftdateien (lokal, nie von einem CDN). Alle Texte laufen durch html.escape. Dieses Modul importiert nichts
Schweres (kein Sprechmodell, kein Netz, kein HyperFrames-Aufruf).

Bildszene (22.12.2026): ein Bild aus einem freigegebenen Ordner fuellt das ganze Bild, darauf Schlagwort und
Unterzeile; der Schritt liegt ueber dem Rahmen (VOLLBILD_VORLAGEN) und zeigt das Logo der Marke in der Ecke.
Avatar-Szene (22.12.2026): die Figur des Erklaer-Rahmens steht gross im Schritt und spricht (dieselben Mundbilder,
dieselbe Mundbewegung), mit freiwilligem Schlagwort im Look der Bildszene; ohne Figur ein Titel mit dem Schlagwort.
Clip-Szene (22.12.2026): ein kurzes Video aus einem freigegebenen Ordner fuellt das ganze Bild, stumm, darueber wie bei
der Bildszene Schlagwort und Unterzeile (beide freiwillig); video_rendern bringt den Clip vorher auf die Schrittdauer.

Freiwillige Felder eines Schritts neben denen der Vorlage: `mehr` (Karte "Mehr dazu im Video") und `bilder` (1 bis 3
Bilddateien neben der HTML-Datei, die im Erklaervideo auf der Folie aufploppen; siehe BILDER_VORLAGEN, komposition).

Format (22.12.2026): `szene["format"]` ist "quer" (Vorgabe, 1920x1080) oder "hoch" (1080x1920, MASSE); gelesen wird es
nur ueber `format_von`. Hochkant gilt immer Layout 0, nur die HOCH_VORLAGEN, und vorlagen/hoch.css kommt dazu.
"""
from __future__ import annotations

import html
import logging
import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from spaces.marketing.claw import video_figuren
from spaces.marketing.claw.schriften import REGISTER
from spaces.marketing.claw.video_bild import DATEI_MAX as BILD_DATEI_MAX

if TYPE_CHECKING:  # nur fuer Typen; zur Laufzeit kein Import des Sprech-Moduls
    from spaces.marketing.workers.video_stimme import Satz

LOG = logging.getLogger("video_slides")
VORLAGEN = ("titel", "stichpunkte", "zahl", "zitat", "vergleich", "agenda", "code", "ausgaenge", "bildschirm",
            "bildszene", "avatar", "clipszene")
FELDER: dict[str, tuple[str, ...]] = {
    "titel": ("zeile", "unterzeile"),
    "stichpunkte": ("ueberschrift", "punkte"),
    "zahl": ("zahl", "einheit", "erklaerung"),
    "zitat": ("zitat", "von"),
    "vergleich": ("links", "rechts"),
    "agenda": ("punkte", "aktiv"),
    "code": ("ueberschrift", "datei", "zeilen", "ab_zeile", "markiert"),
    "ausgaenge": ("ueberschrift", "tiefer", "seitlich", "zurueck", "zurueck_bei"),
    "bildschirm": ("datei", "unterschrift", "ueberschrift"),     # ueberschrift freiwillig
    "bildszene": ("datei", "schlagwort", "unterzeile"),           # unterzeile freiwillig
    "avatar": ("schlagwort", "unterzeile"),                        # beide freiwillig
    "clipszene": ("datei", "ab_s", "schlagwort", "unterzeile"),     # alles ausser datei freiwillig
}
CODE_ZEILEN_MIN, CODE_ZEILEN_MAX, CODE_ZEILE_MAX, CODE_DATEI_MAX = 2, 14, 92, 80
SCHRITTE_MIN, SCHRITTE_MAX = 2, 5
ZEILE_MAX, PUNKT_MAX = 60, 80
STILL_MAX_S = 4.0                      # laenger steht ein Bild nicht ohne Einblendung still
EINBLENDEN = ("stichpunkte", "vergleich", "ausgaenge")   # Vorlagen, deren Inhalt an Satzgrenzen erscheint
# Verlinkung der Videos untereinander (26.11.2026): die letzte Folie zeigt drei Ausgaenge (tiefer = Beispiel,
# seitlich = naechster Baustein, zurueck = Hauptvideo, auf Wunsch mit Zeitmarke); an jedem anderen Schritt zeigt
# das freiwillige Feld `mehr` die Karte "Mehr dazu im Video: <Titel>".
AUSGAENGE = (("tiefer", "Tiefer", "\u2193"), ("seitlich", "Daneben", "\u2192"), ("zurueck", "Zur\u00fcck", "\u21a9"))
ZEITMARKE = re.compile(r"\d{1,2}:[0-5]\d(:[0-5]\d)?")
BLENDE_S = 0.2
VARIANTEN = 3
# Themenzeile im Erklaer-Rahmen (15.12.2026): der Arbeiter liefert den Titel schon auf 60 Zeichen mitten im Wort
# gekuerzt ("... HINTER EINEM ENDP"); `thema_kurz` schneidet ihn an der Wortgrenze auf hoechstens THEMA_MAX + "…"
THEMA_MAX = 44
_THEMA_TRENNER = ":;,.-–—·/ \t\r\n"
# Format der Szene (22.12.2026): ohne Angabe oder mit unbekanntem Wert "quer", alles wie bisher. Hochkant gibt es nur
# die HOCH_VORLAGEN; Inhalt, Schlagworte und Figur bleiben in der sicheren Zone (oben 200, unten 380, links 70,
# rechts 140 px frei), siehe vorlagen/hoch.css.
FORMATE = ("quer", "hoch")
MASSE = {"quer": (1920, 1080), "hoch": (1080, 1920)}
HOCH_VORLAGEN = ("titel", "zahl", "zitat", "stichpunkte", "bildszene", "avatar", "clipszene")
# Stichpunkte hochkant neben der grossen Figur (Nachbesserung 22.12.2026): dort ist der Platz am engsten
# (_HOEHE["hoch_gross"]); mit bis zu fuenf Punkten zu 80 Zeichen sanken die Punkte auf rund 31 px. Hochkant mit
# grosser Figur verlangt bild_pruefen darum hoechstens HOCH_GROSS_PUNKTE_MAX Punkte zu je HOCH_GROSS_PUNKT_MAX
# Zeichen (die Ueberschrift bleibt bei ZEILE_MAX). So bleibt die Dichte bei jedem erlaubten Text ab 0,72; als
# Rueckhalt lehnt die Pruefung einen Text ab, der dort nur unter HOCH_GROSS_DICHTE_MIN passt (Punkte 64 px * --k,
# also nie unter 44 px). Quer und hochkant ohne grosse Figur gelten die Grenzen wie bisher.
HOCH_GROSS_PUNKTE_MAX, HOCH_GROSS_PUNKT_MAX = 3, 30
HOCH_GROSS_DICHTE_MIN = 0.70
# Schritte, die das ganze Bild fuellen (22.12.2026): sie tragen die Klasse vollschritt und liegen mit deckendem Grund
# ueber Kopfzeile, Schild, Stufenanzeige und Figur des Rahmens (vollbild.css); ohne Deko des Layouts, das Logo der Marke
# steht als ecklogo im Schritt. Das Schlagwort (Bildszene, Avatar-Szene, Clip-Szene) hat hoechstens SCHLAGWORT_MAX
# Zeichen.
VOLLBILD_VORLAGEN = ("bildszene", "avatar", "clipszene")
SCHLAGWORT_MAX = 28
# Clip-Szene: `ab_s` (Sekunde des Clips, ab der er laeuft) liegt in 0 bis AB_S_MAX; der Clip liegt als schlichter
# Dateiname (_CLIP_NAME, von video_rendern gesetzt) neben der HTML-Datei.
AB_S_MAX = 600
# Takt im Hochformat (22.12.2026; Muster: abgenommenes Probe-Reel vom 22.12.2026, 14 Einstellungen in 8 Saetzen):
# bis zu SCHRITTE_MAX_HOCH Schritte, ein Schritt darf mit `ab_wort` mitten im Satz beginnen. zeitplan(takt=True)
# schneidet SCHNITT_VOR_WORT_S vor dem Wortanfang, blendet am Satzanfang BLENDE_SATZ_BILDER (endet am Schnitt) und im
# Satz BLENDE_INNEN_BILDER (mittig um den Schnitt) und rechnet in ganzen Bildern zu TAKT_FPS. BEWEGUNGEN sind die
# Fahrten der Bildszene (Massstab am Anfang und am Ende), Feld `bewegung`.
SCHRITTE_MAX_HOCH = 16
SCHNITT_VOR_WORT_S = 0.06
BLENDE_SATZ_BILDER = 10
BLENDE_INNEN_BILDER = 7
TAKT_FPS = 30
BEWEGUNGEN = {"rein": (1.00, 1.14), "raus": (1.17, 1.04), "nah": (1.24, 1.32)}
# z-index im Takt: der Vollbild-Schritt mit Index i liegt bei TAKT_Z_SCHRITT + i, also wie ohne Takt (vollbild.css, 7)
# ueber Rahmen (6) und Logo (5), und ein einblendendes Vollbild ueber dem davor. Folien bleiben wie ohne Takt ohne
# z-index (unter Rahmen und Logo); vor einer Folie blendet das Vollbild darum aus. Darueber liegt der
# Fortschrittsbalken (TAKT_Z_SCHRITT + Zahl der Schritte), ganz oben die Ebene der Untertitel.
TAKT_Z_SCHRITT = 7

_ORDNER = Path(__file__).resolve().parent.parent / "video_werkbank" / "vorlagen"
FIGUREN_ORDNER = Path(__file__).resolve().parent.parent / "video_werkbank" / "figuren"
MUNDBILDER = ("zu", "halb", "offen")      # je Figur drei Bilder <ordner>/<figur>/<name>.png
_FIGUR = re.compile(r"[a-z0-9_]{1,30}")
SCHRIFTEN = Path(__file__).resolve().parent / "schriftdateien"
VORGABE_AKZENT = "#4C8DFF"
VORGABE_SCHRIFT = "manrope"
_FARBE = re.compile(r"#[0-9A-Fa-f]{6}")
_LOGO_ENDUNG = (".png", ".jpg", ".jpeg")
GRUND, TEXT, LEISE = "#0D1117", "#F3F5F8", "#A9B2BF"
HELL_GRUND, HELL_TEXT, HELL_LEISE = "#F7F5F0", "#14181F", "#5A6472"     # heller Grund (Stilprofil grund_art "hell")
PLAKETTE = "#14181F"
# Grosse Zahl auf hellem Grund (15.12.2026): --akzent-text mischt den Akzent mit Schwarz; bei sehr hellen Akzenten
# (Gelb, Tuerkis) wird die 300px-Zahl dadurch oliv. Ab dieser Helligkeit traegt die Wurzel zahl-marker: dunkle Zahl
# mit flachem Leuchtmarker in Akzentfarbe (stil.css). --akzent-text selbst bleibt fuer alle anderen Stellen.
ZAHL_MARKER_AB = 0.40
# Nur bei hellem Grund angehaengt: jedes Logo (Folie und Kopfzeile des Erklaer-Rahmens) auf eine dunkle Plakette,
# denn Logos fuer dunklen Grund (oft weiss) waeren auf hellem Grund unsichtbar; Karten bekommen dunkle statt helle Flaechen.
HELL_CSS = (f".logo, .erklaer .kopfzeile .logo {{ background: {PLAKETTE}; padding: 10px 16px; border-radius: 12px; "
            "box-sizing: content-box; opacity: 1; }\n"
            ".codekarte, .ausgang, .erklaer .figurname { background: rgba(0,0,0,.05); }\n"
            ".codezeilen li.markiert { background: rgba(0,0,0,.07); }\n"
            # aufploppende Bilder ebenso: Symbole aus Unterlagen sind oft weiss auf durchsichtigem Grund
            f".erklaer .popbild {{ background: {PLAKETTE}; }}")
_PUNKT_FELDER = {"punkte", "erklaerung", "zitat"}        # Obergrenze PUNKT_MAX; alle anderen Textfelder ZEILE_MAX
_BILD_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}\.(png|jpg|jpeg|webp)")   # Bild der Bildschirm-Folie neben der HTML-Datei
_CLIP_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}\.mp4")                   # Clip der Clip-Szene neben der HTML-Datei
# Figur einer Person (24.12.2026, Avatar mit Lippen-Bewegung): der Lippen-Clip eines Fensters der grossen Figur
# (figur_fenster) liegt als schlichter Dateiname nach LIPPEN_NAME neben der HTML-Datei, erklaer["figur_clip"] fuer
# die Figur des Rahmens, Schritt.felder["figur_clip"] fuer einen Schritt der Vorlage avatar. Er laeuft stumm ueber den
# Mundbildern, im Rahmen auf Spur FIGUR_CLIP_SPUR; im avatar-Schritt auf FIGUR_CLIP_SPUR + 1 + Schritt.spur, denn er
# liegt zeitlich im Clip des Rahmens (und im Takt neben dem Schritt davor), und ueberlappende Clips teilen nie eine
# Spur. Jede Szene mit einer Person zeigt erklaer["kennzeichen"] (1 bis KENNZEICHEN_MAX Zeichen), quer unten rechts,
# hochkant oben rechts in der sicheren Zone; eine Figur der Art person ohne gueltigen Wert zeigt KENNZEICHEN. Die
# Regeln dafuer stehen am Ende von erklaer.css und hoch.css ab _PERSON_MARKE und kommen nur mit einer Person dazu.
LIPPEN_NAME = re.compile(r"lippen-\d{1,2}\.mp4")
FIGUR_CLIP_SPUR = 6
KENNZEICHEN_MAX = 40
KENNZEICHEN = "KI-generiert"          # wie workers/lippen.KENNZEICHEN (ein Test haelt beide gleich)
_PERSON_MARKE = "/* @person:"
# Bilder, die aufploppen (15.12.2026): freiwilliges Feld `bilder` eines Schritts (nicht in FELDER, wie `mehr`), eine
# Liste von 1 bis BILDER_MAX schlichten Dateinamen (_BILD_NAME), die neben der HTML-Datei liegen. Nur auf den
# BILDER_VORLAGEN erlaubt und nur im Erklaervideo gezeigt; ohne Rahmen wird das Feld uebergangen.
BILDER_MAX = 3
BILDER_VORLAGEN = ("titel", "stichpunkte", "zahl", "zitat", "vergleich")
_BILD_DREHUNG = ("-3deg", "3deg", "-2deg")
# Die Figur bewegt sich (15.12.2026, Betreiber-Wahl Variante A "Huepfen und Zeigen"): bei jedem neuen Inhalt (neue
# Folie, neuer Punkt) duckt sie sich, huepft HUEPF_HOEHE_PX hoch, landet mit kleinem Quetschen und neigt sich zum
# gerade erschienenen Punkt (obere Punkte staerker). Gespiegelt in erklaer.css, damit der Stock zum Text zeigt.
NEIGUNG_OBEN, NEIGUNG_UNTEN = 14.0, 4.0      # Grad beim ersten und beim letzten Punkt einer Liste
NEIGUNG_LINKS, NEIGUNG_RECHTS = 12.0, 6.0    # Vergleich: linke und rechte Seite
NEIGUNG_FOLIE = 8.0                          # neue Folie, deren Inhalt nicht nach und nach erscheint
HUEPF_ABSTAND_S = 0.6                        # ein Moment naeher am vorigen behaltenen entfaellt
HUEPF_HOEHE_PX = 46
MOMENTE_MAX = 40                             # Schutz vor riesigem CSS


@dataclass
class Schritt:
    vorlage: str
    felder: dict
    start_s: float
    dauer_s: float
    einblendungen: list[float] = field(default_factory=list)   # Szenenzeit, an der weiterer Inhalt erscheint
    # nur im Takt gesetzt (zeitplan(takt=True)); sonst bleiben die Vorgaben, damit Vergleiche gleich bleiben
    ab_satz: int = 0
    ab_wort: int = 0
    schnitt_s: float | None = None                 # Zeit, ab der der Schritt gilt
    blende_s: float = 0.0                          # Einblenden ab start_s
    fahrt: tuple[float, float] | None = None       # Massstab am Anfang und am Ende des Schritts (nur Bildszene)
    spur: int = 0                                  # 0 oder 1; ueberlappende Schritte liegen nie auf derselben Spur


def format_von(szene: object) -> str:
    """"hoch" nur bei genau diesem Wert in szene["format"], sonst (auch ohne dict) "quer"."""
    return "hoch" if isinstance(szene, dict) and szene.get("format") == "hoch" else "quer"


# --- Pruefung -------------------------------------------------------------------------------

def _text_fehler(vorlage: str, name: str, wert, grenze: int, fehler: list[str]) -> None:
    if not isinstance(wert, str) or not wert.strip():
        fehler.append(f"{vorlage}: {name} fehlt")
    elif len(wert) > grenze:
        fehler.append(f"{vorlage}: {name} ist zu lang ({len(wert)} statt hoechstens {grenze} Zeichen)")


def _punkte_fehler(vorlage: str, name: str, punkte, kleinste: int, groesste: int, fehler: list[str]) -> None:
    if not isinstance(punkte, list) or not punkte:
        fehler.append(f"{vorlage}: {name} fehlt")
        return
    if not kleinste <= len(punkte) <= groesste:
        fehler.append(f"{vorlage}: {name} braucht {kleinste} bis {groesste} Punkte")
    for p in punkte:
        _text_fehler(vorlage, name, p, PUNKT_MAX, fehler)


def _felder_fehler(vorlage: str, f: dict, hoch: bool = False) -> list[str]:
    fehler: list[str] = []
    if vorlage == "titel":
        _text_fehler(vorlage, "zeile", f.get("zeile"), ZEILE_MAX, fehler)
        _text_fehler(vorlage, "unterzeile", f.get("unterzeile"), ZEILE_MAX, fehler)
    elif vorlage == "stichpunkte":
        _text_fehler(vorlage, "ueberschrift", f.get("ueberschrift"), ZEILE_MAX, fehler)
        _punkte_fehler(vorlage, "punkte", f.get("punkte"), 2, 5, fehler)
    elif vorlage == "zahl":
        _text_fehler(vorlage, "zahl", f.get("zahl"), 12, fehler)
        _text_fehler(vorlage, "einheit", f.get("einheit"), ZEILE_MAX, fehler)
        _text_fehler(vorlage, "erklaerung", f.get("erklaerung"), PUNKT_MAX, fehler)
    elif vorlage == "zitat":
        _text_fehler(vorlage, "zitat", f.get("zitat"), PUNKT_MAX, fehler)
        _text_fehler(vorlage, "von", f.get("von"), ZEILE_MAX, fehler)
    elif vorlage == "vergleich":
        for seite in ("links", "rechts"):
            s = f.get(seite)
            if not isinstance(s, dict):
                fehler.append(f"{vorlage}: {seite} fehlt")
                continue
            _text_fehler(vorlage, f"{seite}.titel", s.get("titel"), ZEILE_MAX, fehler)
            _punkte_fehler(vorlage, f"{seite}.punkte", s.get("punkte"), 1, 4, fehler)
    elif vorlage == "code":
        _text_fehler(vorlage, "ueberschrift", f.get("ueberschrift"), ZEILE_MAX, fehler)
        _text_fehler(vorlage, "datei", f.get("datei"), CODE_DATEI_MAX, fehler)
        zeilen = f.get("zeilen")
        if not isinstance(zeilen, list) or not CODE_ZEILEN_MIN <= len(zeilen) <= CODE_ZEILEN_MAX:
            fehler.append(f"{vorlage}: zeilen braucht {CODE_ZEILEN_MIN} bis {CODE_ZEILEN_MAX} Zeilen")
        elif not all(isinstance(z, str) and len(z) <= CODE_ZEILE_MAX and "\n" not in z and "\r" not in z for z in zeilen):
            fehler.append(f"{vorlage}: jede Zeile ist Text mit hoechstens {CODE_ZEILE_MAX} Zeichen")
        elif not any(z.strip() for z in zeilen):
            fehler.append(f"{vorlage}: zeilen ist leer")
        ab = f.get("ab_zeile", 1)
        if isinstance(ab, bool) or not isinstance(ab, int) or not 1 <= ab <= 999_999:
            fehler.append(f"{vorlage}: ab_zeile muss eine Zeilennummer sein")
        markiert = f.get("markiert", [])
        if not isinstance(markiert, list) or not all(
                isinstance(m, int) and not isinstance(m, bool) and isinstance(zeilen, list) and 0 <= m < len(zeilen)
                for m in markiert):
            fehler.append(f"{vorlage}: markiert nennt Zeilen, die es nicht gibt")
    elif vorlage == "ausgaenge":
        for name in ("ueberschrift", "tiefer", "seitlich", "zurueck"):
            _text_fehler(vorlage, name, f.get(name), ZEILE_MAX, fehler)
        bei = f.get("zurueck_bei")
        if bei not in (None, "") and not (isinstance(bei, str) and ZEITMARKE.fullmatch(bei)):
            fehler.append(f"{vorlage}: zurueck_bei ist eine Zeitmarke wie 4:10")
    elif vorlage == "bildschirm":
        _text_fehler(vorlage, "datei", f.get("datei"), BILD_DATEI_MAX, fehler)
        _text_fehler(vorlage, "unterschrift", f.get("unterschrift"), PUNKT_MAX, fehler)
        if f.get("ueberschrift") not in (None, ""):         # freiwillig; steht sie da, ist sie eine kurze Zeile
            _text_fehler(vorlage, "ueberschrift", f.get("ueberschrift"), ZEILE_MAX, fehler)
    elif vorlage == "bildszene":
        _text_fehler(vorlage, "datei", f.get("datei"), BILD_DATEI_MAX, fehler)
        if not hoch or f.get("schlagwort") not in (None, ""):   # hochkant freiwillig (Einblendung oben, sonst keine)
            _text_fehler(vorlage, "schlagwort", f.get("schlagwort"), SCHLAGWORT_MAX, fehler)
        if f.get("unterzeile") not in (None, ""):           # freiwillig; steht sie da, ist sie eine kurze Zeile
            _text_fehler(vorlage, "unterzeile", f.get("unterzeile"), ZEILE_MAX, fehler)
        bewegung = f.get("bewegung")
        if "bewegung" in f and not (isinstance(bewegung, str) and bewegung in BEWEGUNGEN):
            fehler.append(f"{vorlage}: bewegung ist eine von {', '.join(BEWEGUNGEN)}")
    elif vorlage in ("avatar", "clipszene"):
        if vorlage == "clipszene":
            _text_fehler(vorlage, "datei", f.get("datei"), BILD_DATEI_MAX, fehler)
            ab = f.get("ab_s", 0)                           # freiwillig; Vorgabe 0 (Anfang des Clips)
            if isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0 <= ab <= AB_S_MAX:
                fehler.append(f"{vorlage}: ab_s ist eine Zahl von 0 bis {AB_S_MAX}")
        for name, grenze in (("schlagwort", SCHLAGWORT_MAX), ("unterzeile", ZEILE_MAX)):
            if f.get(name) not in (None, ""):               # freiwillig; steht es da, ist es eine kurze Zeile
                _text_fehler(vorlage, name, f.get(name), grenze, fehler)
    elif vorlage == "agenda":
        _punkte_fehler(vorlage, "punkte", f.get("punkte"), 3, 3, fehler)
        aktiv = f.get("aktiv")
        if isinstance(aktiv, bool) or not isinstance(aktiv, int):
            fehler.append(f"{vorlage}: aktiv fehlt")
        elif not 1 <= aktiv <= 3:
            fehler.append(f"{vorlage}: aktiv muss 1 bis 3 sein")
    if "mehr" in f:                      # freiwillig; steht es da, ist es ein kurzer Videotitel
        if vorlage in ("ausgaenge", "clipszene"):
            fehler.append(f"{vorlage}: mehr gibt es auf dieser Folie nicht")
        else:
            _text_fehler(vorlage, "mehr", f.get("mehr"), ZEILE_MAX, fehler)
    if "bilder" in f:                    # freiwillig; steht es da, gelten die Regeln (auch eine leere Liste ist falsch)
        if vorlage not in BILDER_VORLAGEN:
            fehler.append(f"{vorlage}: bilder gibt es auf dieser Folie nicht")
        else:
            b = f.get("bilder")
            if not (isinstance(b, list) and 1 <= len(b) <= BILDER_MAX
                    and all(isinstance(n, str) and _BILD_NAME.fullmatch(n) for n in b)):
                fehler.append(f"{vorlage}: bilder nennt 1 bis {BILDER_MAX} Bilddateien (png, jpg, jpeg, webp)")
    return fehler


def _felder(schritt: dict) -> dict:
    """Felder eines Schritts: flach neben `vorlage`/`ab_satz`/`ab_wort`; ein Unterobjekt `felder` gilt ebenfalls."""
    nested = schritt.get("felder")
    basis = {k: v for k, v in schritt.items() if k not in ("vorlage", "ab_satz", "ab_wort", "felder")}
    return {**basis, **nested} if isinstance(nested, dict) else basis


def bild_pruefen(bild: dict, saetze: int, format: str = "quer", figur_gross: bool = False,
                 worte: list[int] | None = None) -> list[str]:
    """Fehlersaetze zum Bildplan; leer = gut. Hochkant (format="hoch") ist jede Vorlage ausserhalb HOCH_VORLAGEN
    ein Fehler, ebenso die freiwilligen Felder `mehr` und `bilder` (Karte und aufploppende Bilder haben dort keinen
    Platz und laegen ueber dem Inhalt). Hochkant mit `figur_gross` (die Szene zeigt die grosse Figur) gelten fuer
    Stichpunkte die engeren Grenzen aus _gross_hoch_fehler; quer zaehlt `figur_gross` nicht.

    Takt (nur hochkant): bis SCHRITTE_MAX_HOCH Schritte; `ab_wort` (freiwillig, Wortnummer ab 0, mit `worte` = Zahl der
    Woerter je Satz kleiner als die seines Satzes) laesst einen Schritt mitten im Satz beginnen, die Paare (`ab_satz`,
    `ab_wort`) steigen streng; `bewegung` nur auf der Bildszene. Quer sind `ab_wort` und `bewegung` ein Fehler."""
    hoch = format == "hoch"
    groesste = SCHRITTE_MAX_HOCH if hoch else SCHRITTE_MAX
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    if not isinstance(schritte, list) or not SCHRITTE_MIN <= len(schritte) <= groesste:
        return [f"Ein Bild braucht {SCHRITTE_MIN} bis {groesste} Schritte."]
    fehler: list[str] = []
    letzter = (-1, 0)
    for i, s in enumerate(schritte):
        if not isinstance(s, dict) or s.get("vorlage") not in VORLAGEN:
            fehler.append(f"Schritt {i + 1}: unbekannte Vorlage")
            continue
        wort = 0
        if not hoch:
            fehler += [f"Schritt {i + 1}: {feld} gibt es nur im Hochformat"
                       for feld, da in (("ab_wort", "ab_wort" in s), ("bewegung", "bewegung" in _felder(s))) if da]
        elif "ab_wort" in s:
            w = s["ab_wort"]
            if isinstance(w, bool) or not isinstance(w, int) or w < 0:
                fehler.append(f"Schritt {i + 1}: ab_wort ist eine Wortnummer ab 0")
            else:
                wort = w
        ab = s.get("ab_satz")
        if isinstance(ab, bool) or not isinstance(ab, int):
            fehler.append(f"Schritt {i + 1}: ab_satz fehlt")
        else:
            if i == 0 and ab != 0:
                fehler.append("Schritt 1 muss bei Satz 0 beginnen")
            if i == 0 and wort != 0:                     # der erste Schritt steht ab 0, also ab dem ersten Wort
                fehler.append("Schritt 1 muss bei Wort 0 beginnen")
            if (ab, wort) <= letzter:
                fehler.append(f"Schritt {i + 1}: " + ("ab_satz und ab_wort steigen nicht" if "ab_wort" in s
                                                      else "ab_satz steigt nicht"))
            if ab >= saetze:
                fehler.append(f"Schritt {i + 1}: ab_satz {ab} liegt hinter dem letzten Satz")
            elif worte is not None and 0 <= ab < len(worte) and wort >= worte[ab] and "ab_wort" in s:
                fehler.append(f"Schritt {i + 1}: ab_wort {wort} liegt hinter dem letzten Wort von Satz {ab}")
            letzter = max(letzter, (ab, wort))
        if hoch and s["vorlage"] not in HOCH_VORLAGEN:
            fehler.append(f"Schritt {i + 1}, {s['vorlage']}: gibt es im Hochformat nicht")
        if hoch:
            fehler += [f"Schritt {i + 1}, {s['vorlage']}: {feld} gibt es im Hochformat nicht"
                       for feld in ("mehr", "bilder") if feld in _felder(s)]
            if "bewegung" in _felder(s) and s["vorlage"] != "bildszene":
                fehler.append(f"Schritt {i + 1}, {s['vorlage']}: bewegung gibt es nur auf der Bildszene")
        eigene = _felder_fehler(s["vorlage"], _felder(s), hoch)
        if format == "hoch" and figur_gross and s["vorlage"] == "stichpunkte":
            eigene += _gross_hoch_fehler(_felder(s), not eigene)
        fehler += [f"Schritt {i + 1}, {m}" for m in eigene]
    return fehler


def _gross_hoch_fehler(f: dict, sonst_gut: bool) -> list[str]:
    """Stichpunkte hochkant neben der grossen Figur: hoechstens HOCH_GROSS_PUNKTE_MAX Punkte zu je
    HOCH_GROSS_PUNKT_MAX Zeichen; passt der Text danach (und ohne andere Fehler) nur mit einer Dichte unter
    HOCH_GROSS_DICHTE_MIN, ist auch das ein Fehler. Die Saetze sagen dem Textmodell, was es kuerzen soll."""
    punkte = f.get("punkte") if isinstance(f.get("punkte"), list) else []
    grund = "neben der grossen Figur passt hochkant weniger Text"
    fehler = []
    if len(punkte) > HOCH_GROSS_PUNKTE_MAX:
        fehler.append(f"stichpunkte: {grund}, hoechstens {HOCH_GROSS_PUNKTE_MAX} Punkte "
                      f"(statt {len(punkte)}); fasse Punkte zusammen oder lass welche weg")
    zu_lang = [p for p in punkte if isinstance(p, str) and len(p) > HOCH_GROSS_PUNKT_MAX]
    if zu_lang:
        fehler.append(f"stichpunkte: {grund}, jeder Punkt hat hoechstens {HOCH_GROSS_PUNKT_MAX} Zeichen "
                      f"({len(max(zu_lang, key=len))} statt hoechstens {HOCH_GROSS_PUNKT_MAX} Zeichen); kuerze "
                      f"{'die Punkte' if len(zu_lang) > 1 else 'den Punkt'}")
    if not fehler and sonst_gut and _dichte("stichpunkte", f, 0, "hoch_gross") < HOCH_GROSS_DICHTE_MIN:
        fehler.append(f"stichpunkte: {grund}, der Text wird hier zu klein; kuerze die Ueberschrift und die Punkte")
    return fehler


# --- Zeitplan -------------------------------------------------------------------------------

def zeitplan(bild: dict, saetze: list[Satz], dauer_s: float, takt: bool = False) -> list[Schritt]:
    """Schritte auf die Satzgrenzen legen. Der Start ist die Startzeit des Satzes `ab_satz`; der Schritt steht
    bis zum Start des naechsten (der letzte bis `dauer_s`). Die Einblendungen sind die Startzeiten der weiteren
    Saetze innerhalb des Schritts (nur bei Vorlagen, deren Inhalt nach und nach erscheint). Mit `takt` schneidet
    _zeitplan_takt am Wortanfang und blendet weich (Hochformat); ohne bleibt alles wie bisher."""
    if takt:
        return _zeitplan_takt(bild, saetze, dauer_s)
    roh = bild["schritte"]
    ab = [int(s["ab_satz"]) for s in roh]
    plan: list[Schritt] = []
    for i, s in enumerate(roh):
        start = 0.0 if i == 0 else round(saetze[ab[i]].start_s, 3)   # kein leeres Bild vor dem ersten Schritt
        ende_satz = ab[i + 1] if i + 1 < len(roh) else len(saetze)
        ende = round(saetze[ab[i + 1]].start_s, 3) if i + 1 < len(roh) else round(dauer_s, 3)
        weitere = [round(saetze[k].start_s, 3) for k in range(ab[i] + 1, ende_satz)]
        plan.append(Schritt(s["vorlage"], _felder(s), start, round(ende - start, 3),
                            weitere if s["vorlage"] in EINBLENDEN else []))
    return plan


def _in_bildern(sekunden: float) -> int:
    """Zeit in ganzen Bildern zu TAKT_FPS, kaufmaennisch gerundet (der kleine Zuschlag faengt 4,4999... ab)."""
    return math.floor(sekunden * TAKT_FPS + 0.5 + 1e-9)


def _schnitt_bild(satz: Satz, wort: int) -> int:
    """Bild des Schnitts: SCHNITT_VOR_WORT_S vor dem Anfang des Wortes `wort` (jenseits der Liste das letzte Wort).
    Ohne Wort-Zeiten (Takt verlangt, aber nicht geliefert) gilt der Satzanfang, statt abzubrechen."""
    worte = getattr(satz, "worte", None) or []
    if not worte:
        return max(0, _in_bildern(satz.start_s))
    return max(0, _in_bildern(worte[min(wort, len(worte) - 1)].start_s - SCHNITT_VOR_WORT_S))


def _gleiches_bild(a: dict, b: dict) -> bool:
    return a["vorlage"] == b["vorlage"] == "bildszene" and _felder(a).get("datei") == _felder(b).get("datei")


def _blendet(vorher: dict, schritt: dict) -> bool:
    """Folie auf Folie wechselt hart (der Inhalt hat seine eigene Einblend-Bewegung), gleiches Bild ebenso."""
    if vorher["vorlage"] not in VOLLBILD_VORLAGEN and schritt["vorlage"] not in VOLLBILD_VORLAGEN:
        return False
    return not _gleiches_bild(vorher, schritt)


def _massstab(t: int, a: int, z: int, von: float, nach: float) -> float:
    """Massstab der Fahrt zum Bild `t` einer Gruppe von Bild `a` bis `z`, linear; so tragen Anfang und Ende genau
    die Werte der Bewegung."""
    f = (t - a) / (z - a) if z > a else 1.0
    return von * (1 - f) + nach * f


def _zeitplan_takt(bild: dict, saetze: list[Satz], dauer_s: float) -> list[Schritt]:
    """Zeitplan im Takt, alles in ganzen Bildern gerechnet und erst am Ende in Sekunden geteilt.

    Schnitt am Wortanfang (Schritt 1 bei 0); Blende am Satzanfang BLENDE_SATZ_BILDER bis zum Schnitt, im Satz
    BLENDE_INNEN_BILDER mit der aufgerundeten Haelfte davor. Die Blende ist hoechstens halb so lang wie der Abstand zum
    Schnitt davor und zum naechsten (oder bis `dauer_s`), so ueberlappen Schritte derselben Spur nie. Ein Schritt steht,
    bis die Blende des naechsten fertig ist; die Spur wechselt 0, 1, 0, 1. Aufeinanderfolgende Bildszenen mit derselben
    `datei` bilden eine Gruppe mit einer Fahrt (Feld `bewegung` des ersten Schritts, sonst `rein`/`raus` im Wechsel der
    Gruppen), aus der jeder Schritt linear nach Zeit seinen Abschnitt bekommt. Jeder Schritt hat mindestens ein Bild:
    ein Schnitt, der hinter das Ende fiele, rueckt nach vorn; hat die Szene weniger Bilder als Schritte, ValueError."""
    roh = bild["schritte"]
    n = len(roh)
    ab = [int(s["ab_satz"]) for s in roh]
    wo = [int(s.get("ab_wort", 0)) for s in roh]
    ende = _in_bildern(dauer_s)
    if ende < n:
        raise ValueError(f"{n} Schritte brauchen im Takt je mindestens ein Bild, die Szene dauert aber nur "
                         f"{dauer_s} s ({ende} Bilder)")
    schnitt = [0]
    for i in range(1, n):   # nie zwei Schnitte auf einem Bild; Platz fuer je ein Bild der folgenden Schritte lassen
        schnitt.append(min(max(_schnitt_bild(saetze[ab[i]], wo[i]), schnitt[-1] + 1), ende - (n - i)))
    blende, vor = [0] * n, [0] * n
    for i in range(1, n):
        if not _blendet(roh[i - 1], roh[i]):
            continue
        naechster = schnitt[i + 1] if i + 1 < n else ende
        voll = BLENDE_SATZ_BILDER if wo[i] == 0 else BLENDE_INNEN_BILDER
        blende[i] = max(0, min(voll, (schnitt[i] - schnitt[i - 1]) // 2, (naechster - schnitt[i]) // 2))
        vor[i] = blende[i] if wo[i] == 0 else (blende[i] + 1) // 2
    start = [max(0, schnitt[i] - vor[i]) for i in range(n)]
    bis = [start[i + 1] + blende[i + 1] if i + 1 < n else ende for i in range(n)]

    fahrt: list[tuple[float, float] | None] = [None] * n
    i, gruppe = 0, 0
    while i < n:
        if roh[i]["vorlage"] != "bildszene":
            i += 1
            continue
        j = i + 1
        while j < n and _gleiches_bild(roh[j - 1], roh[j]):
            j += 1
        name = _felder(roh[i]).get("bewegung")
        von, nach = BEWEGUNGEN[name if isinstance(name, str) and name in BEWEGUNGEN
                               else ("rein" if gruppe % 2 == 0 else "raus")]
        a, z = start[i], bis[j - 1]
        for k in range(i, j):
            fahrt[k] = (_massstab(start[k], a, z, von, nach), _massstab(bis[k], a, z, von, nach))
        gruppe += 1
        i = j

    plan: list[Schritt] = []
    for i, s in enumerate(roh):
        # weitere Saetze im Schritt; beginnt der naechste Schritt mitten in einem Satz, faengt der hier noch an
        ende_satz = (ab[i + 1] + (1 if wo[i + 1] > 0 else 0)) if i + 1 < n else len(saetze)
        weitere = [round(saetze[k].start_s, 3) for k in range(ab[i] + 1, ende_satz)]
        plan.append(Schritt(s["vorlage"], _felder(s), start[i] / TAKT_FPS, (bis[i] - start[i]) / TAKT_FPS,
                            weitere if s["vorlage"] in EINBLENDEN else [], ab_satz=ab[i], ab_wort=wo[i],
                            schnitt_s=schnitt[i] / TAKT_FPS, blende_s=blende[i] / TAKT_FPS, fahrt=fahrt[i],
                            spur=i % 2))
    return plan


def _steht_still(p: Schritt) -> bool:
    """Laengster Abschnitt ohne neue Einblendung groesser als STILL_MAX_S?"""
    marken = [p.start_s, *[e for e in p.einblendungen if p.start_s < e < p.start_s + p.dauer_s], p.start_s + p.dauer_s]
    return max(b - a for a, b in zip(marken, marken[1:])) > STILL_MAX_S


# --- Marke ----------------------------------------------------------------------------------

def marke_fuer(mandant: str, name: str | None = None, wurzel: str | None = None) -> dict:
    """`marke` fuer `komposition` aus der Marke.md des Mandanten (companys/<Firma>/Marke.md); fehlende oder
    ungueltige Werte bleiben leer und fallen in `komposition` auf die Vorgaben zurueck. Wirft nie."""
    leer = {"akzent": "", "schrift_anzeige": "", "schrift_text": "", "logo": ""}
    grund = _grund_art(mandant)
    try:
        from spaces.marketing.claw import markenprofil, markenwissen   # erst hier: schwerere Abhaengigkeiten
        profil = markenprofil.lesen(wurzel or markenwissen.wurzel(), mandant, name or mandant)
    except Exception:
        return {**leer, "grund_art": grund} if grund else leer
    w = profil.werte
    # Logo: auch auf hellem Grund das fuer dunklen Grund, denn dort steht jedes Logo auf einer dunklen Plakette
    aus = {"akzent": w.get("akzent", ""), "schrift_anzeige": w.get("schrift_anzeige", ""),
           "schrift_text": w.get("schrift_text", ""), "logo": profil.logo_dunkel_pfad or profil.logo_pfad or ""}
    return {**aus, "grund_art": grund} if grund else aus


def _grund_art(mandant: str) -> str:
    """"hell"/"dunkel" aus dem Stilprofil der Marke (stil_werkbank), "" ohne Angabe. Wirft nie."""
    try:
        from spaces.marketing.claw import stil_werkbank
        return stil_werkbank.grund_art(mandant)
    except Exception:  # noqa: BLE001
        return ""


def _farbe(wert: object) -> tuple[int, int, int] | None:
    if isinstance(wert, str) and _FARBE.fullmatch(wert):
        return int(wert[1:3], 16), int(wert[3:5], 16), int(wert[5:7], 16)
    return None


def _helligkeit(rgb: tuple[int, int, int]) -> float:
    def kanal(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (kanal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _aufhellen(rgb: tuple[int, int, int], bis: float = 0.28) -> tuple[float, float, float]:
    """Fuer Text auf dem dunklen Grund: Akzent mit Weiss mischen, bis er hell genug ist."""
    t = 0.0
    mix = rgb
    while _helligkeit(mix) < bis and t < 1:
        t += 0.05
        mix = tuple(c + (255 - c) * t for c in rgb)
    return mix


def _kontrast(a: tuple, b: tuple) -> float:
    ha, hb = sorted((_helligkeit(a), _helligkeit(b)), reverse=True)
    return (ha + 0.05) / (hb + 0.05)


def _abdunkeln(rgb: tuple[int, int, int], grund: tuple[int, int, int], mindest: float = 4.5) -> tuple[float, ...]:
    """Fuer Text auf dem hellen Grund: Akzent mit Schwarz mischen, bis der Kontrast zum Grund reicht."""
    t = 0.0
    mix: tuple[float, ...] = rgb
    while _kontrast(mix, grund) < mindest and t < 1:
        t += 0.05
        mix = tuple(c * (1 - t) for c in rgb)
    return mix


def _schrift(sid: object) -> str:
    return sid if isinstance(sid, str) and sid in REGISTER and _gewichte(sid) else VORGABE_SCHRIFT


@lru_cache(maxsize=None)
def _gewichte(sid: str) -> tuple[int, ...]:
    """Gewichte (normal), deren Datei lokal vorliegt."""
    return tuple(sorted(g for g, stil in REGISTER[sid]["dateien"]
                        if stil == "normal" and (SCHRIFTEN / f"{sid}-{g}-normal.woff2").is_file()))


def schrift_dateien(marke: dict) -> list[str]:
    """Dateinamen aus claw/schriftdateien, die `komposition` fuer diese Marke braucht (Aufrufer legt sie unter
    `schriften/` neben die HTML-Datei)."""
    namen = []
    for sid in dict.fromkeys((_schrift(marke.get("schrift_anzeige")), _schrift(marke.get("schrift_text")))):
        namen += [f"{sid}-{g}-normal.woff2" for g in _gewichte(sid)]
    return namen


def logo_name(marke: dict) -> str:
    """Dateiname des Logos neben der HTML-Datei ('' ohne Logo)."""
    pfad = str(marke.get("logo") or "")
    ende = Path(pfad).suffix.lower()
    return "logo" + ende if pfad and ende in _LOGO_ENDUNG and os.path.isfile(pfad) else ""


def _schriften_css(marke: dict) -> tuple[str, str]:
    """(@font-face-Regeln, CSS-Variablen der Schriften). Fehlt eine Datei, bleibt der Systemstapel des Registers."""
    regeln, variablen = [], []
    for rolle, vorgabe_gewicht in (("anzeige", None), ("text", 400)):
        sid = _schrift(marke.get(f"schrift_{rolle}"))
        gew = _gewichte(sid)
        stapel = REGISTER[sid]["stapel"]
        familie = f"Werkbank-{rolle}"
        for g in gew:
            regeln.append(f'@font-face {{ font-family: "{familie}"; font-weight: {g}; font-style: normal; '
                          f'src: url("schriften/{sid}-{g}-normal.woff2") format("woff2"); }}')
        if vorgabe_gewicht is None:
            gewicht = max(gew)
        else:
            gewicht = min(gew, key=lambda g: abs(g - vorgabe_gewicht))
        variablen.append(f'--schrift-{rolle}: "{familie}", {stapel}; --gewicht-{rolle}: {gewicht};')
    return "\n".join(dict.fromkeys(regeln)), " ".join(variablen)


# --- HTML -----------------------------------------------------------------------------------

@lru_cache(maxsize=None)
def _baustein(name: str) -> str:
    """Datei aus vorlagen/, ohne den Teil ab _PERSON_MARKE (so bleibt jede Szene ohne Person byte-gleich)."""
    return (_ORDNER / name).read_text(encoding="utf-8").partition(_PERSON_MARKE)[0]


@lru_cache(maxsize=None)
def _person_stil(name: str) -> str:
    """Nur der Teil ab _PERSON_MARKE (Regeln fuer die Figur einer Person); _baustein + dieser Teil = die ganze Datei."""
    _, marke, rest = (_ORDNER / name).read_text(encoding="utf-8").partition(_PERSON_MARKE)
    return marke + rest


def _fuellen(vorlage: str, werte: dict[str, str]) -> str:
    # ein Durchgang: Text, der selbst %%name%% enthaelt, wird nicht ein zweites Mal ersetzt
    return re.sub(r"%%(\w+)%%", lambda m: werte.get(m.group(1), m.group(0)), vorlage)


def _e(wert: object) -> str:
    return html.escape(str(wert if wert is not None else ""), quote=True)


def _skala(text: object, ziel: int, kleinste: float = 0.5, kuerzel: int = 18) -> str:
    """Schriftskala (Faktor): lange Woerter und lange Zeilen verkleinern, damit nichts ueberlaeuft.
    `ziel` = Zeichenzahl, bis zu der die volle Groesse passt; `kuerzel` = laengstes Wort in Zeichen."""
    s = str(text or "")
    wort = max((len(w) for w in s.split()), default=0)
    faktor = min(1.0, kuerzel / wort if wort else 1.0, ziel / len(s) if s and len(s) > ziel else 1.0)
    return f"{max(kleinste, faktor):.2f}"


# --- Dichte (08.12.2026, Sichtprobe T7): viel Text wird kleiner ----------------------------------------
# Vier lange Stichpunkte oder zwei gestapelte Vergleichsbloecke waren hoeher als der Platz zwischen Kopf und
# Leuchtlinie; `_skala` sieht nur die Laenge eines Feldes. Die Dichte `--k` (1,0 bis DICHTE_MIN) schaetzt die Hoehe
# des ganzen Inhalts aus Zeilenumbruch und Schriftgroessen von stil.css und waehlt den groessten Faktor, der passt.
# Platz je Modus (ohne Rahmen, Erklaervideo, Erklaervideo mit grosser Figur) und Layout v0/v1/v2, aus stil.css und
# erklaer.css abgelesen: Breite der Inhaltsspalte und nutzbare Hoehe des Blocks .inhalt. Die Hoehe haelt Abstand
# zu Rand, Logo, Schild der Stufe und Leuchtlinie und rechnet den langsamen Zoom (1,04) ein.
# Hochkant (22.12.2026, immer Layout 0, darum dreimal derselbe Wert): Spalte 836 px (mit Zoom 1,04 genau die
# sichere Zone x 70-940) ohne Akzentbalken (10) und Innenabstand (24) = 802 (hoch.css). Drei Plaetze (Feinschliff
# 22.12.2026, Betreiber: groesser und mittig), der Block steht jeweils senkrecht mittig, der Zoom waechst um die Mitte:
#   "hoch"         ohne Rahmen: die sichere Zone y 200-1540 (Mitte 870); 1180 * 1,04 = 1227, also y 256-1484.
#   "hoch_erklaer" Erklaervideo, kleine Figur: y 392-1143 (Mitte 767,5) unter der Stufenanzeige (34 px, hoechstens
#                  zwei Zeilen bis y 386, Nachbesserung 22.12.2026), ueber der kleinen Figur; 715 * 1,04 = 744 ->
#                  396-1139.
#   "hoch_gross"   Erklaervideo, grosse Figur: y 392-972 (Mitte 682); 550 * 1,04 = 572 -> 396-968.
# Die Figur huepft HUEPF_HOEHE_PX hoch und streckt sich dabei um 8 % ihrer Hoehe nach oben (_pose, Ursprung bei
# 90 %): die kleine (260 px, ab y 1214) reicht so bis y 1149, die grosse (420 px, ab y 1054) bis y 978.
_BREITE = {"ohne": (1410, 1440, 1192), "erklaer": (1310, 1340, 1120), "gross": (1150, 1220, 920),
           "hoch": (802, 802, 802), "hoch_erklaer": (802, 802, 802), "hoch_gross": (802, 802, 802)}
_HOEHE = {"ohne": (860, 860, 860), "erklaer": (780, 750, 780), "gross": (780, 750, 780), "hoch": (1180, 1180, 1180),
          "hoch_erklaer": (715, 715, 715), "hoch_gross": (550, 550, 550)}
# Schriftgroessen hochkant in px (hoch.css; Titel, Zahl, Zitat und Ueberschrift mal --s, alle mal --k): je Folie ein
# klar groesstes Element, nichts unter 44 px (am Telefon auf Armlaenge lesbar). Die Punkte behalten 64 aus stil.css.
_HOCH_PX = {"titel": 132, "unter": 52, "zahl": 260, "einheit": 64, "zitat": 88, "von": 44, "ueberschrift": 96,
            "punkt": 64}
# Masse hochkant ausser den Schriftgroessen (hoch.css, alle mal --k): Zeilenhoehen und Abstaende
_HOCH_ZEILE = {"titel": 1.06, "unter": 1.3, "zahl": 0.95, "einheit": 1.12, "zitat": 1.24, "von": 1.3,
               "ueberschrift": 1.1, "punkt": 1.22}
_HOCH_ABSTAND = {"unter": 40, "zahlzeile": 20, "von": 40, "zeichen": 108 + 20, "ueberschrift": 64, "punkte": 38}
# Breite eines Zeichens der Anzeigeschrift je Schriftgroesse hochkant, gemessen an allen Schriften im schwersten
# Gewicht: lange Woerter bis 0,60 (HOCH_WORT_EM mit Reserve: das laengste Wort passt in die Spalte), ganze Saetze im
# Mittel bis 0,56 (HOCH_ZEILE_EM mit Reserve: Schaetzung der Zeilen).
HOCH_WORT_EM, HOCH_ZEILE_EM = 0.62, 0.58
TITEL_HOCH_ZEILEN, UEBERSCHRIFT_HOCH_ZEILEN, ZITAT_HOCH_ZEILEN = 5, 3, 6
UEBERSCHRIFT_HOCH_MIN = 0.7          # 96 * 0,7 = 67 > 64: die Ueberschrift bleibt groesser als die Punkte
_ZUSATZ = (24, 72, 0)       # v0: Innenabstand oben und unten; v1: Akzentstrich ueber dem Block (8 + 64)
_ZEICHEN_EM = 0.53          # mittlere Zeichenbreite je Schriftgroesse; gemessen 0,48 bis 0,49, mit Reserve
DICHTE_MIN = 0.5
# Hochkant mit grosser Figur ist der Platz am engsten (550 px): ein Stichpunkt-Text in den allgemeinen Grenzen
# (Ueberschrift 60, fuenf Punkte zu 80 Zeichen) braucht dort 0,44. Nur hochkant darf die Dichte so weit sinken; die
# Pruefung mit figur_gross laesst dort nur kuerzere Stichpunkte zu (HOCH_GROSS_*, Dichte ab 0,72).
DICHTE_MIN_HOCH = 0.44
_DICHTE_VORLAGEN = ("stichpunkte", "vergleich", "agenda")
_DICHTE_HOCH = ("titel", "zahl", "zitat", "stichpunkte")       # hochkant hat jede Textfolie eine Dichte


def _s_kopf(ueberschrift: object) -> float:
    """Skala der Stichpunkt-Ueberschrift: lange Zeilen werden kleiner, aber nie kleiner als die Punkte (0,85)."""
    return float(_skala(ueberschrift, 40, 0.85))


def _s_spalte(titel: object) -> float:
    """Skala eines Vergleichstitels: nie kleiner als die Punkte der Spalte (66 * 0,75 > 48, 60 * 0,75 >= 46 - 1)."""
    return float(_skala(titel, 20, 0.75, 14))


def _hochkant(modus: str) -> bool:
    return modus.startswith("hoch")


def _zeilen_hoch(text: object, px: float) -> int:
    """Zeilen der Anzeigeschrift in der Spalte hochkant, mit der Zeichenbreite HOCH_ZEILE_EM."""
    return _zeilen(text, _BREITE["hoch"][0] * _ZEICHEN_EM / HOCH_ZEILE_EM, px)


def _s_hoch(text: object, px: float, zeilen: int | None = None, kleinste: float = 0.4) -> float:
    """Skala hochkant (Schritte von 0,02 bis `kleinste`): das laengste Wort passt bei `px * s` in die Spalte, und der
    Text braucht hoechstens `zeilen` Zeilen (None: beliebig viele). So bricht kein Wort mitten durch."""
    breite = _BREITE["hoch"][0]
    wort = max((len(w) for w in str(text or "").split()), default=0)
    s = 1.0
    while s > kleinste and (wort * HOCH_WORT_EM * px * s > breite
                            or (zeilen is not None and _zeilen_hoch(text, px * s) > zeilen)):
        s = round(s - 0.02, 2)
    return s


def _s_hoch_felder(vorlage: str, f: dict) -> dict[str, float]:
    """Skalen --s der Folie hochkant (Titel, Zahl, Einheit, Zitat, Ueberschrift), siehe _s_hoch und _HOCH_PX."""
    px = _HOCH_PX
    if vorlage == "titel":
        return {"zeile": _s_hoch(f.get("zeile"), px["titel"], TITEL_HOCH_ZEILEN, 0.3)}
    if vorlage == "zahl":         # die Zahl bricht nie um (white-space: nowrap): sie steht in einer Zeile
        return {"zahl": _s_hoch(f.get("zahl"), px["zahl"], 1, 0.3), "einheit": _s_hoch(f.get("einheit"), px["einheit"])}
    if vorlage == "zitat":
        return {"zitat": _s_hoch(f.get("zitat"), px["zitat"], ZITAT_HOCH_ZEILEN, 0.6)}
    if vorlage == "stichpunkte":
        return {"ueberschrift": _s_hoch(f.get("ueberschrift"), px["ueberschrift"], UEBERSCHRIFT_HOCH_ZEILEN,
                                        UEBERSCHRIFT_HOCH_MIN)}
    return {}


def _hoehe_hoch(vorlage: str, f: dict, k: float) -> float:
    """Geschaetzte Hoehe (px) des Blocks .inhalt hochkant bei Dichte `k` (Groessen aus hoch.css, _HOCH_*)."""
    px, zh, ab, s = _HOCH_PX, _HOCH_ZEILE, _HOCH_ABSTAND, _s_hoch_felder(vorlage, f)
    b = _BREITE["hoch"][0]

    def block(text: object, groesse: float, zeile: float) -> float:
        return _zeilen_hoch(text, groesse) * groesse * zeile

    def text_block(text: object, groesse: float, zeile: float, breite: float = b) -> float:
        return _zeilen(text, breite, groesse) * groesse * zeile      # Textschrift (_ZEICHEN_EM)

    if vorlage == "titel":
        h = block(f.get("zeile"), px["titel"] * s["zeile"] * k, zh["titel"])
        h += ab["unter"] * k + text_block(f.get("unterzeile"), px["unter"] * k, zh["unter"])
    elif vorlage == "zahl":
        h = px["zahl"] * s["zahl"] * k * zh["zahl"] + ab["zahlzeile"] * k
        h += block(f.get("einheit"), px["einheit"] * s["einheit"] * k, zh["einheit"])
        h += ab["unter"] * k + text_block(f.get("erklaerung"), px["unter"] * k, zh["unter"])
    elif vorlage == "zitat":
        h = ab["zeichen"] * k + text_block(f.get("zitat"), px["zitat"] * s["zitat"] * k, zh["zitat"])
        h += ab["von"] * k + text_block(f.get("von"), px["von"] * k, zh["von"])
    elif vorlage == "stichpunkte":
        pk = _liste(f.get("punkte"))
        h = block(f.get("ueberschrift"), px["ueberschrift"] * s["ueberschrift"] * k, zh["ueberschrift"])
        h += ab["ueberschrift"] * k + ab["punkte"] * k * max(0, len(pk) - 1)
        h += sum(text_block(t, px["punkt"] * k, zh["punkt"], b - 68 * k) for t in pk)
    else:
        return 0.0
    return h + _ZUSATZ[0]


def _zeilen(text: object, breite: float, px: float) -> int:
    """Zeilen, die `text` bei Schriftgroesse `px` in `breite` braucht (Umbruch nach Woertern, ueberlange Woerter
    brechen irgendwo, wie overflow-wrap: anywhere)."""
    pro = max(1, int(breite / (px * _ZEICHEN_EM)))
    zeilen, laenge = 1, 0
    for wort in str(text or "").split():
        n = len(wort)
        if laenge and laenge + 1 + n <= pro:
            laenge += 1 + n
            continue
        if laenge:
            zeilen += 1
        rest = (n - 1) // pro
        zeilen += rest
        laenge = n - rest * pro
    return zeilen


# Schlagwort (Bildszene, Avatar-Szene): Zeilenbreite und volle Schriftgroesse je Platz (vollbild.css 1480/120, hoch.css
# 836/132; nach dem ersten echten Render am 22.12. groesser als zuvor 104/84; quer neben der grossen Figur der
# Avatar-Szene 840/120, vollbild.css) und die Breite eines Grossbuchstabens der fetten Anzeigeschrift je Schriftgroesse
# (gemessen 0,69 samt Abstand, Reserve). Ein Wort aus SCHLAGWORT_MAX Zeichen braucht hochkant die Skala 0,30
# (28 * 0,72 * 132 * 0,30 = 798 <= 836), darum reicht die Skala bis SCHLAGWORT_SKALA_MIN.
_SCHLAGWORT_PLATZ = {"quer": (1480, 120), "hoch": (836, 132), "neben_figur": (840, 120)}
SCHLAGWORT_EM = 0.72
SCHLAGWORT_SKALA_MIN = 0.3


def _s_schlagwort(text: object, platz: str) -> float:
    """Groesste Skala in Schritten von 0,02 (bis SCHLAGWORT_SKALA_MIN), bei der das Schlagwort im Platz `platz`
    (_SCHLAGWORT_PLATZ) in hoechstens zwei Zeilen steht und das laengste Wort in eine Zeile passt (28 Zeichen passen
    so immer in zwei Zeilen, ohne ein Wort zu brechen)."""
    breite, px = _SCHLAGWORT_PLATZ[platz]
    wort = max((len(w) for w in str(text or "").split()), default=0)
    s = 1.0
    # _zeilen rechnet mit _ZEICHEN_EM; die Breite umgerechnet, damit es mit SCHLAGWORT_EM rechnet
    while s > SCHLAGWORT_SKALA_MIN and (_zeilen(text, breite * _ZEICHEN_EM / SCHLAGWORT_EM, px * s) > 2
                                        or wort * SCHLAGWORT_EM * px * s > breite):
        s = round(s - 0.02, 2)
    return s


# Avatar-Szene hochkant (Review 22.12.2026): Text und Figur stehen untereinander in der Spalte y 232-1516 (hoch.css,
# mit dem Zoom 1,04 um y 960 genau die sichere Zone y 200-1540). Ist der Text hoch, schrumpft die Figur (760 bis
# AVATAR_FIGUR_MIN px); passt es auch dann nicht, wird die Unterzeile auf die Zeilen gekappt, die noch Platz haben.
# Masse aus hoch.css: Luecke 48, Strich 14 + 32, Schlagwort Zeilenhoehe 1,04, Unterzeile 52 px * 1,3 mit 20 Abstand.
# Die Zeilen schaetzt _zeilen mit SCHLAGWORT_EM (Grossbuchstaben; die Unterzeile mit Abstand .06em ist schmaler,
# die Schaetzung also eher zu hoch).
AVATAR_HOCH_SPALTE = 1516 - 232
AVATAR_FIGUR_MAX, AVATAR_FIGUR_MIN = 760, 520
_AVATAR_LUECKE, _STRICH_HOCH, _SCHLAGWORT_ZEILE = 48, 14 + 32, 1.04
_UNTERZEILE_HOCH = (52, 52 * 1.3, 20)          # Schriftgroesse, Zeilenhoehe, Abstand darueber


def _avatar_hoch(wort: str, unter: str) -> tuple[int, int | None]:
    """(Groesse der Figur in px, hoechste Zahl Zeilen der Unterzeile oder None ohne Kappe) einer Avatar-Szene
    hochkant mit Figur: die groesste Figur bis AVATAR_FIGUR_MAX, bei der Text, Luecke und Figur in die Spalte
    passen, nie kleiner als AVATAR_FIGUR_MIN; dort gekappt, wenn die Unterzeile sonst nicht passt."""
    if not (wort or unter):
        return AVATAR_FIGUR_MAX, None
    breite, px = _SCHLAGWORT_PLATZ["hoch"]
    upx, uzeile, uabstand = _UNTERZEILE_HOCH
    kopf = float(_AVATAR_LUECKE + _STRICH_HOCH)
    if wort:
        s = _s_schlagwort(wort, "hoch")
        kopf += _zeilen(wort, breite * _ZEICHEN_EM / SCHLAGWORT_EM, px * s) * px * s * _SCHLAGWORT_ZEILE
    zeilen, kappe = 0, None
    if unter:
        kopf += uabstand
        zeilen = _zeilen(unter, breite * _ZEICHEN_EM / SCHLAGWORT_EM, upx)
        passt = max(1, int((AVATAR_HOCH_SPALTE - AVATAR_FIGUR_MIN - kopf) // uzeile))
        if zeilen > passt:
            zeilen = kappe = passt
    figur = AVATAR_HOCH_SPALTE - kopf - zeilen * uzeile
    return int(max(AVATAR_FIGUR_MIN, min(AVATAR_FIGUR_MAX, figur))), kappe


# Avatar-Szene im Takt: im Schritt steht nur die Figur, fest AVATAR_TAKT_FIGUR px gross mit der Oberkante bei
# AVATAR_TAKT_OBEN, waagrecht mittig in der sicheren Zone (takt.css). Darueber passen zwei Zeilen Einblendung ab y 232
# (2 * 132 * 1,04 = 275 px, 24 px Luft), darunter zwei Zeilen Block um video_untertitel.MITTE_Y_FIGUR (ab y 1240).
# Muster: abgenommenes Probe-Reel vom 22.12.2026 (Schlagwort ueber der Figur, Wort-Untertitel darunter).
AVATAR_TAKT_FIGUR = 640
AVATAR_TAKT_OBEN = 554


def _liste(wert: object) -> list[str]:
    return [str(x) for x in wert] if isinstance(wert, list) else []


def _hoehe(vorlage: str, f: dict, variante: int, modus: str, k: float) -> float:
    """Geschaetzte Hoehe (px) des Blocks .inhalt bei Dichte `k`; die Zahlen sind die Groessen aus stil.css
    (hochkant aus hoch.css, _hoehe_hoch)."""
    if _hochkant(modus):
        return _hoehe_hoch(vorlage, f, k)
    b = _BREITE[modus][variante]
    if vorlage == "stichpunkte":
        ue, pk = f.get("ueberschrift"), _liste(f.get("punkte"))
        fu = (76 if variante == 2 else 80) * _s_kopf(ue) * k
        fp = (52 if variante == 2 else 64) * k
        h = _zeilen(ue, b, fu) * fu * 1.1 + 72 * k
        h += sum(_zeilen(t, b - 68 * k, fp) * fp * 1.22 for t in pk) + 38 * k * max(0, len(pk) - 1)
        return h + _ZUSATZ[variante]
    if vorlage == "vergleich":
        neben = variante != 2                       # v2 stapelt die beiden Seiten
        titel_px, abstand, oben, punkt_px, luecke = (66, 48, 36, 48, 30) if neben else (60, 28, 28, 46, 20)
        spalte = (b - 96) / 2 if neben else b

        def seite(s: dict) -> float:
            t, pk = s.get("titel"), _liste(s.get("punkte"))
            ft, fp = titel_px * _s_spalte(t) * k, punkt_px * k
            return (oben * k + 8 + _zeilen(t, spalte, ft) * ft * 1.1 + abstand * k
                    + sum(_zeilen(x, spalte - 48 * k, fp) * fp * 1.22 for x in pk) + luecke * k * max(0, len(pk) - 1))
        hs = [seite(f.get(s) if isinstance(f.get(s), dict) else {}) for s in ("links", "rechts")]
        return (max(hs) if neben else sum(hs) + 56 * k) + (24 if variante == 0 else 0)
    if vorlage == "agenda":
        pk = _liste(f.get("punkte"))
        breite = min(b, 1240) if variante == 1 else b          # .v1 .agenda: 1240px, mit grosser Figur 100 %
        fa = (64 if variante == 2 else 76) * k
        h = sum(_zeilen(t, breite - 152 * k, fa) * fa * 1.12 + 60 * k + 6 for t in pk) + 22 * k * max(0, len(pk) - 1)
        return h + _ZUSATZ[variante]
    return 0.0


def _dichte(vorlage: str, f: dict, variante: int, modus: str) -> float:
    """Groesster Faktor in Schritten von 0,02, bei dem der Inhalt in den Platz passt; wenig Text bleibt bei 1,0."""
    if vorlage not in (_DICHTE_HOCH if _hochkant(modus) else _DICHTE_VORLAGEN):
        return 1.0
    k, kleinste = 1.0, DICHTE_MIN_HOCH if _hochkant(modus) else DICHTE_MIN
    while k > kleinste and _hoehe(vorlage, f, variante, modus, k) > _HOEHE[modus][variante]:
        k = round(k - 0.02, 2)
    return k


def _punkte(punkte: list, zeiten: list[float]) -> str:
    return "".join(f'<li class="rein" style="--d:{z:.2f}s"><span class="marke"></span><span>{_e(p)}</span></li>'
                   for p, z in zip(punkte, zeiten))


def _punkt_zeiten(n: int, p: Schritt, erste: float = 0.45) -> list[float]:
    """Einblendzeit je Punkt, relativ zum Schritt: der erste kurz nach dem Start, jeder weitere an der naechsten
    Satzgrenze des Schritts; gibt es keine Grenze mehr, folgt er 0,5 s nach dem vorigen."""
    zeiten = [erste]
    for k in range(1, n):
        if k - 1 < len(p.einblendungen):
            zeiten.append(max(zeiten[-1] + 0.1, p.einblendungen[k - 1] - p.start_s))
        else:
            zeiten.append(zeiten[-1] + 0.5)
    spaet = max(0.0, p.dauer_s - 0.6)
    return [min(z, spaet) for z in zeiten]


def _bilder(p: Schritt) -> list[str]:
    """Schlichte Dateinamen aus `bilder` (hoechstens BILDER_MAX), nur auf den Vorlagen mit Bildern; sonst leer."""
    roh = p.felder.get("bilder")
    if p.vorlage not in BILDER_VORLAGEN or not isinstance(roh, list):
        return []
    return [n for n in roh if isinstance(n, str) and _BILD_NAME.fullmatch(n)][:BILDER_MAX]


def _bild_zeiten(n: int, p: Schritt) -> list[float]:
    """Erscheinen je Bild, relativ zum Schritt: bei Vorlagen, deren Inhalt einblendet, zusammen mit Punkt i; sonst
    das erste nach 0,6 s und jedes weitere an der naechsten Einblendung (ohne sie 2,0 s nach dem vorigen)."""
    if p.vorlage in EINBLENDEN:
        return _punkt_zeiten(n, p)
    zeiten = [0.6]
    for k in range(1, n):
        if k - 1 < len(p.einblendungen):
            zeiten.append(max(zeiten[-1] + 0.1, p.einblendungen[k - 1] - p.start_s))
        else:
            zeiten.append(zeiten[-1] + 2.0)
    spaet = max(0.0, p.dauer_s - 0.6)
    return [min(z, spaet) for z in zeiten][:n]


def _popbilder(namen: list[str], p: Schritt) -> str:
    """<img class="popbild"> je Bild; jedes ausser dem letzten geht kurz bevor das naechste erscheint (--weg)."""
    zeiten = _bild_zeiten(len(namen), p)
    teile = []
    for i, (name, z) in enumerate(zip(namen, zeiten)):
        klasse, stil = "popbild", f"--d:{z:.2f}s; --r:{_BILD_DREHUNG[i % len(_BILD_DREHUNG)]}"
        if i + 1 < len(namen):
            klasse, stil = "popbild geht", f"{stil}; --weg:{max(0.0, zeiten[i + 1] - 0.05):.2f}s"
        teile.append(f'<img class="{klasse}" src="{_e(name)}" alt="" style="{stil}">')
    return "".join(teile)


def _rechts_ab(p: Schritt) -> float:
    """Vergleich: Erscheinen der rechten Seite relativ zum Schritt (erste Satzgrenze, sonst spaetestens nach 1,4 s)."""
    return (p.einblendungen[0] - p.start_s) if p.einblendungen else min(1.4, max(0.0, p.dauer_s - 0.6))


def _neigung(k: int, n: int) -> float:
    """Neigung zum Punkt k (0-basiert) von n: oben NEIGUNG_OBEN, unten NEIGUNG_UNTEN, dazwischen gleichmaessig."""
    return NEIGUNG_OBEN - (NEIGUNG_OBEN - NEIGUNG_UNTEN) * k / max(1, n - 1)


def figur_momente(plan: list[Schritt]) -> list[tuple[float, float]]:
    """(Szenenzeit in s, Neigung in Grad) je neuem Inhalt, aufsteigend: bei Vorlagen aus EINBLENDEN jede Einblendung
    (wie in _inhalt), bei allen anderen ein Moment 0,3 s nach dem Start. Momente naeher als HUEPF_ABSTAND_S am vorigen
    behaltenen entfallen; hoechstens MOMENTE_MAX."""
    roh: list[tuple[float, float]] = []
    for p in plan:
        if p.vorlage == "stichpunkte":
            n = len(list(p.felder.get("punkte") or []))
            zeiten = _punkt_zeiten(n, p)[:n]
            roh += [(p.start_s + z, _neigung(k, n)) for k, z in enumerate(zeiten)]
            if zeiten:
                continue
        elif p.vorlage == "vergleich":
            roh += [(p.start_s + 0.3, NEIGUNG_LINKS), (p.start_s + _rechts_ab(p), NEIGUNG_RECHTS)]
            continue
        elif p.vorlage == "ausgaenge":
            n = len(AUSGAENGE)
            roh += [(p.start_s + z, _neigung(k, n)) for k, z in enumerate(_punkt_zeiten(n, p))]
            continue
        roh.append((p.start_s + 0.3, NEIGUNG_FOLIE))      # auch Stichpunkte ohne Punkte
    momente: list[tuple[float, float]] = []
    for t, w in sorted(((round(t, 3), w) for t, w in roh), key=lambda m: m[0]):
        if momente and t - momente[-1][0] < HUEPF_ABSTAND_S:
            continue
        momente.append((t, w))
        if len(momente) == MOMENTE_MAX:
            break
    return momente


def _pose(w: float, skala: str = "1,1", hoch: bool = False) -> str:
    """transform einer Pose, immer translateY, rotate, scale (gleiche Reihenfolge, sonst interpoliert der Browser
    ueber eine Matrix). Die Figur ist gespiegelt und neigt sich nach links zum Text, daher das Minus."""
    grad = "0" if not w else f"{-w:.2f}".rstrip("0").rstrip(".")
    return f"translateY({f'-{HUEPF_HOEHE_PX}px' if hoch else '0'}) rotate({grad}deg) scale({skala})"


def figur_bewegung_css(momente: list[tuple[float, float]], dauer_s: float) -> str:
    """@keyframes tux ueber die ganze Szene und die Regel an .figur; je Moment t: vorige Pose (t - 0,18), ducken
    (t - 0,08), Sprung (t + 0,08), landen (t + 0,22), geneigt stehen (t + 0,34). Zeiten auf [0, dauer] geklemmt, die
    Prozente steigen streng (ein Stopp, der nicht hinter dem vorigen liegt, rueckt um 0,001 % weiter). Ohne Momente ''."""
    if not momente or not dauer_s or dauer_s <= 0:
        return ""
    stopps = [(0.0, _pose(0.0))]
    vorige = 0.0
    for t, w in momente:
        stopps += [(t - 0.18, _pose(vorige)), (t - 0.08, _pose(vorige, "1.06,.9")), (t + 0.08, _pose(w, ".94,1.08", True)),
                   (t + 0.22, _pose(w, "1.05,.94")), (t + 0.34, _pose(w))]
        vorige = w
    teile, letzter = [], -1
    for t, form in stopps:
        tausendstel = max(round(min(max(t, 0.0), dauer_s) / dauer_s * 100_000), letzter + 1)
        if tausendstel >= 100_000:
            break
        teile.append(f"{tausendstel / 1000:.3f}% {{ transform: {form}; }}")
        letzter = tausendstel
    teile.append(f"100.000% {{ transform: {_pose(vorige)}; }}")
    return (f"@keyframes tux {{ {' '.join(teile)} }}\n"
            f".erklaer .figur {{ animation: tux {dauer_s:.3f}s linear both; transform-origin: 50% 90%; }}")


def _figur(klasse: str, clip: tuple[str, float, float] | None = None, spur: int = FIGUR_CLIP_SPUR) -> str:
    """Figur im Kreis: drei Mundbilder (neben der HTML-Datei) in einer wippenden Ebene; video_mund.keyframes bewegt
    den Mund jeder Figur ueber .figur .m0/.m1/.m2. Mit `clip` (name, start_s, dauer_s; aus _lippen_clip) liegt der
    Lippen-Clip als stummes <video> nach den drei Bildern darueber, in Szenenzeit auf Spur `spur`."""
    video = ""
    if clip is not None:
        name, start_s, dauer_s = clip
        video = (f'<video class="figurclip" muted playsinline src="{_e(name)}" data-start="{start_s:.3f}" '
                 f'data-duration="{dauer_s:.3f}" data-track-index="{spur}"></video>')
    return (f'<div class="{klasse}"><div class="wippe"><img class="m0" src="figur_zu.png" alt="">'
            '<img class="m1" src="figur_halb.png" alt=""><img class="m2" src="figur_offen.png" alt="">'
            f'{video}</div></div>')


def _lippen_clip(name: object, start_s: float, dauer_s: float) -> tuple[str, float, float] | None:
    """(name, start_s, dauer_s) fuer _figur, wenn `name` ein schlichter Dateiname nach LIPPEN_NAME ist; sonst None."""
    return (name, start_s, dauer_s) if isinstance(name, str) and LIPPEN_NAME.fullmatch(name) else None


def _kennzeichen(erklaer: dict) -> str:
    """Sichtbares Kennzeichen einer Person (erklaer["kennzeichen"]): nicht leer, hoechstens KENNZEICHEN_MAX Zeichen.
    Ohne gueltigen Wert traegt eine Figur der Art person (erklaer["figur_art"] == "person") den festen Text
    KENNZEICHEN, jede andere Szene keines (""). Wirft nie: der Ton der Szene ist hier schon bezahlt."""
    person = False
    try:
        person = erklaer.get("figur_art") == "person"
        wert = erklaer.get("kennzeichen")
        if isinstance(wert, str) and wert.strip() and len(wert) <= KENNZEICHEN_MAX:
            return wert
    except Exception:  # noqa: BLE001
        pass
    return KENNZEICHEN if person is True else ""


def _inhalt(p: Schritt, variante: int = 0, modus: str = "ohne", figur: bool = False, takt: bool = False) -> str:
    """HTML einer Folie; `figur` sagt, ob es eine Figur gibt (Erklaer-Rahmen mit vorhandenen Mundbildern). Im `takt`
    zeigen Bild- und Clip-Szene nur Bild bzw. Clip, die Avatar-Szene nur die Figur (ohne Name und Schild): Schlagwort
    und Untertitel stehen dann in der Ebene darueber."""
    f, v = p.felder, p.vorlage
    k = f"{_dichte(v, f, variante, modus):.2f}"
    hoch = _hochkant(modus)
    # hochkant: eigene Skalen (das laengste Wort passt in die Spalte) und eine Dichte auch fuer Titel, Zahl und Zitat;
    # sie steht wie bei den Stichpunkten am Block .inhalt. Quer bleibt das HTML wie bisher.
    sh = {name: f"{wert:.2f}" for name, wert in _s_hoch_felder(v, f).items()} if hoch else {}

    def mit_k(html_text: str) -> str:
        if not hoch:
            return html_text
        return html_text.replace('<div class="inhalt">', f'<div class="inhalt" style="--k:{k}">', 1)
    if v == "titel":
        return mit_k(_fuellen(_baustein("titel.html"), {
            "zeile": _e(f.get("zeile")), "unterzeile": _e(f.get("unterzeile")),
            "s_zeile": sh.get("zeile") or _skala(f.get("zeile"), 46)}))
    if v == "stichpunkte":
        pk = list(f.get("punkte") or [])
        return _fuellen(_baustein("stichpunkte.html"), {
            "ueberschrift": _e(f.get("ueberschrift")),
            "s_ueberschrift": sh.get("ueberschrift") or f"{_s_kopf(f.get('ueberschrift')):.2f}",
            "punkte": _punkte(pk, _punkt_zeiten(len(pk), p)), "k": k})
    if v == "zahl":
        return mit_k(_fuellen(_baustein("zahl.html"), {
            "zahl": _e(f.get("zahl")), "einheit": _e(f.get("einheit")), "erklaerung": _e(f.get("erklaerung")),
            "s_zahl": sh.get("zahl") or _skala(f.get("zahl"), 5, 0.4, 7),
            "s_einheit": sh.get("einheit") or _skala(f.get("einheit"), 10_000, 0.85, 14)}))
    if v == "zitat":
        return mit_k(_fuellen(_baustein("zitat.html"), {
            "zitat": _e(f.get("zitat")), "von": _e(f.get("von")),
            "s_zitat": sh.get("zitat") or _skala(f.get("zitat"), 70, 0.6, 22)}))
    if v == "code":
        zeilen = [str(z) for z in (f.get("zeilen") or [])]
        ab = f.get("ab_zeile") if isinstance(f.get("ab_zeile"), int) and not isinstance(f.get("ab_zeile"), bool) else 1
        markiert = set(f.get("markiert") or []) if isinstance(f.get("markiert"), list) else set()
        # die Hoehe skaliert hier (mehr als 11 Zeilen); die Breite passt erklaer.css an die laengste Zeile an
        # (--zeichen, gemessen an der Breite der Codekarte), damit keine Zeile ueber den Rand laeuft
        laengste = max((len(z) for z in zeilen), default=0)
        skala = min(1.0, 11 / len(zeilen) if len(zeilen) > 11 else 1.0)
        html_zeilen = "".join(
            f'<li class="{"markiert" if i in markiert else ""}" style="--d:{0.3 + 0.05 * i:.2f}s">'
            f'<span class="nr">{ab + i}</span><span class="text">{_e(z) or "&nbsp;"}</span></li>'
            for i, z in enumerate(zeilen))
        return _fuellen(_baustein("code.html"), {
            "ueberschrift": _e(f.get("ueberschrift")), "s_ueberschrift": _skala(f.get("ueberschrift"), 40),
            "datei": _e(f.get("datei")), "zeilen": html_zeilen, "s_code": f"{max(0.6, skala):.2f}",
            "zeichen": str(max(1, laengste)), "datei_zeichen": str(max(1, len(str(f.get("datei") or ""))))})
    if v == "vergleich":
        seiten = {s: (f.get(s) if isinstance(f.get(s), dict) else {}) for s in ("links", "rechts")}
        links, rechts = (list(seiten[s].get("punkte") or []) for s in ("links", "rechts"))
        rechts_ab = _rechts_ab(p)
        return _fuellen(_baustein("vergleich.html"), {
            "links_titel": _e(seiten["links"].get("titel")), "rechts_titel": _e(seiten["rechts"].get("titel")),
            "s_links": f"{_s_spalte(seiten['links'].get('titel')):.2f}",
            "s_rechts": f"{_s_spalte(seiten['rechts'].get('titel')):.2f}",
            "rechts_d": f"{rechts_ab:.2f}",
            "links_punkte": _punkte(links, [0.3 + 0.12 * i for i in range(len(links))]),
            "rechts_punkte": _punkte(rechts, [rechts_ab + 0.3 + 0.12 * i for i in range(len(rechts))]), "k": k})
    if v == "ausgaenge":
        zeiten = _punkt_zeiten(len(AUSGAENGE), p)
        # eine Schriftgroesse fuer alle drei Karten: der Titel bricht um, nur ein langes Wort (ueber 12 Zeichen,
        # die fette Anzeigeschrift ist ~0,57 em breit) verkleinert, damit es in der schmalen v2-Karte ganz bleibt
        s_ziel = f"{min(float(_skala(f.get(name), 10_000, 0.6, 12)) for name, _, _ in AUSGAENGE):.2f}"
        bei = f.get("zurueck_bei") if isinstance(f.get("zurueck_bei"), str) else ""
        karten = "".join(
            f'<section class="ausgang {name} rein" style="--d:{z:.2f}s"><p class="richtung"><span class="pfeil">{pfeil}</span>'
            f'{_e(wort)}</p><h3 class="ziel" style="--s:{s_ziel}">{_e(f.get(name))}</h3>'
            + (f'<p class="bei">ab {_e(bei)}</p>' if name == "zurueck" and bei else "") + "</section>"
            for (name, wort, pfeil), z in zip(AUSGAENGE, zeiten))
        return _fuellen(_baustein("ausgaenge.html"), {
            "ueberschrift": _e(f.get("ueberschrift")), "s_ueberschrift": _skala(f.get("ueberschrift"), 40),
            "karten": karten})
    if v == "bildschirm":
        # das Bild liegt als `bild_name` neben der HTML-Datei (video_rendern.szene_rendern kopiert es dorthin);
        # ohne einen schlichten Dateinamen gibt es kein <img>, nur die Texte
        name = f.get("bild_name")
        bild = (f'<img class="bildschirm-bild" src="{_e(name)}" alt="">'
                if isinstance(name, str) and _BILD_NAME.fullmatch(name) else "")
        ueber = f.get("ueberschrift")
        kopf = (f'<h2 class="kopf mittel rein" style="--s:{_skala(ueber, 40)}">{_e(ueber)}</h2>'
                if isinstance(ueber, str) and ueber.strip() else "")
        return _fuellen(_baustein("bildschirm.html"), {
            "kopf": kopf, "bild": bild, "unterschrift": _e(f.get("unterschrift"))})
    if v == "bildszene":
        # das Bild liegt wie bei `bildschirm` als `bild_name` neben der HTML-Datei; ohne schlichten Dateinamen kein
        # <img>, dann bleibt der deckende Grund des Schritts. Grossbuchstaben setzt allein vollbild.css.
        name = f.get("bild_name")
        bild = (f'<img class="vollbild" src="{_e(name)}" alt="">'
                if isinstance(name, str) and _BILD_NAME.fullmatch(name) else "")
        if takt:                  # kein Schleier, kein Schlagwort, keine Unterzeile (video_untertitel.ebene)
            return f'<div class="bildszene">{bild}</div>'
        unter = f.get("unterzeile")
        zeile = (f'<p class="unterzeile rein" style="--d:.45s">{_e(unter)}</p>'
                 if isinstance(unter, str) and unter.strip() else "")
        return _fuellen(_baustein("bildszene.html"), {
            "bild": bild, "schlagwort": _e(f.get("schlagwort")), "unterzeile": zeile,
            "s_schlagwort": f"{_s_schlagwort(f.get('schlagwort'), 'hoch' if hoch else 'quer'):.2f}"})
    if v == "clipszene":
        # der Clip liegt als `clip_name` neben der HTML-Datei (video_rendern.szene_rendern, schon auf die Schrittdauer
        # gebracht und stumm); er laeuft in Szenenzeit mit dem Schritt (eigene data-start/data-duration) und faehrt
        # nicht heran. Ohne schlichten Dateinamen kein <video>, ohne Schlagwort und Unterzeile kein Balken.
        name = f.get("clip_name")
        # im Takt liegt der Schritt auf Spur 1 oder 4, sein Video darum auf 3 oder 5
        spur = 5 if takt and p.spur == 1 else 3
        clip = (f'<video class="vollclip" muted playsinline src="{_e(name)}" data-start="{p.start_s:.3f}" '
                f'data-duration="{p.dauer_s:.3f}" data-track-index="{spur}"></video>'
                if isinstance(name, str) and _CLIP_NAME.fullmatch(name) else "")
        if takt:                  # kein Balken (video_untertitel.ebene)
            return _fuellen(_baustein("clipszene.html"), {"clip": clip, "balken": ""})
        wort = f.get("schlagwort") if isinstance(f.get("schlagwort"), str) and f.get("schlagwort").strip() else ""
        unter = f.get("unterzeile") if isinstance(f.get("unterzeile"), str) and f.get("unterzeile").strip() else ""
        balken = ""
        if wort or unter:
            platz = "hoch" if hoch else "quer"
            kopf = (f'<h2 class="schlagwort rein" style="--d:.2s; --s:{_s_schlagwort(wort, platz):.2f}">{_e(wort)}</h2>'
                    if wort else "")
            zeile = f'<p class="unterzeile rein" style="--d:.45s">{_e(unter)}</p>' if unter else ""
            balken = f'<div class="schleier">{kopf}{zeile}</div>'
        return _fuellen(_baustein("clipszene.html"), {"clip": clip, "balken": balken})
    if v == "avatar":
        # mit Figur steht sie gross im Schritt (quer links der Mitte, das Schlagwort rechts daneben; hochkant mittig,
        # das Schlagwort darueber); ohne Figur ist der Schritt ein Titel mit dem Schlagwort und ohne Schlagwort leer
        # bis auf den Grund. Look und Skala des Schlagworts wie bei der Bildszene, nur in der Textfarbe. Ein
        # Lippen-Clip (`figur_clip`) laeuft mit Start und Dauer des Schritts in dessen Figur (eigene Spur, s. oben).
        clip = _lippen_clip(f.get("figur_clip"), p.start_s, p.dauer_s) if figur else None
        figur_html = _figur("figur mitte", clip, FIGUR_CLIP_SPUR + 1 + p.spur) if figur else ""
        if takt:                  # nur die Figur, fest gross; Schlagwort und Untertitel in video_untertitel.ebene
            return _fuellen(_baustein("avatar.html"), {
                "klasse": "mit-figur" if figur else "ohne-figur", "figur": figur_html,
                "stil": f' style="--figur:{AVATAR_TAKT_FIGUR}px"' if figur else "", "text": ""})
        wort = f.get("schlagwort") if isinstance(f.get("schlagwort"), str) and f.get("schlagwort").strip() else ""
        unter = f.get("unterzeile") if isinstance(f.get("unterzeile"), str) and f.get("unterzeile").strip() else ""
        # hochkant mit Figur: Groesse der Figur (--figur) und Kappe der Unterzeile aus _avatar_hoch
        groesse, kappe = _avatar_hoch(wort, unter) if hoch and figur else (0, None)
        text = ""
        if wort or (figur and unter):
            platz = "hoch" if hoch else "neben_figur" if figur else "quer"
            kopf = (f'<h2 class="kopf schlagwort rein" style="--d:.2s; --s:{_s_schlagwort(wort, platz):.2f}">'
                    f'{_e(wort)}</h2>' if wort else "")
            zeile = ""
            if unter and kappe:
                zeile = f'<p class="unterzeile gekappt rein" style="--d:.45s; --zeilen:{kappe}">{_e(unter)}</p>'
            elif unter:
                zeile = f'<p class="unterzeile rein" style="--d:.45s">{_e(unter)}</p>'
            text = f'<div class="avatartext">{kopf}{zeile}</div>'
        return _fuellen(_baustein("avatar.html"), {
            "klasse": "mit-figur" if figur else "ohne-figur", "figur": figur_html,
            "stil": f' style="--figur:{groesse}px"' if groesse else "", "text": text})
    pk = list(f.get("punkte") or [])
    aktiv = f.get("aktiv") if isinstance(f.get("aktiv"), int) else 1
    zeilen = "".join(
        f'<li class="{"aktiv" if i + 1 == aktiv else "erledigt" if i + 1 < aktiv else ""}" style="--d:{0.1 * i:.2f}s">'
        f'<span class="nr">{i + 1:02d}</span><span>{_e(t)}</span></li>' for i, t in enumerate(pk))
    return _fuellen(_baustein("agenda.html"), {"punkte": zeilen, "k": k})


def _als_titel(f: dict) -> dict:
    """Erster Schritt einer `clip`-Szene muss ein Titel sein: den ersten brauchbaren Text uebernehmen (auch das
    Schlagwort eines Schritts, der das ganze Bild fuellt)."""
    for k in ("zeile", "ueberschrift", "zitat", "zahl", "schlagwort"):
        if f.get(k):
            return {"zeile": str(f[k]), "unterzeile": str(f.get("unterzeile") or f.get("einheit")
                                                          or f.get("erklaerung") or f.get("von") or "")}
    return {"zeile": "", "unterzeile": ""}


def figur_dateien(figur: object, ablage: Path | None = None, fassung: str | None = None) -> dict[str, Path]:
    """{Dateiname neben der HTML-Datei: Quelle} der drei Mundbilder einer Figur; leer, wenn es die Figur nicht gibt
    oder ein Bild fehlt (dann erscheint keine Figur). Nur mit `ablage` UND einer `fassung` nach dem Muster (beides
    aus video_setup.figur_ablage) kommen die Bilder allein aus <ablage>/<figur>/<fassung>/ (Zwischenspeicher fuer
    hochgeladene Figuren, video_figuren): nie eine andere Fassung, kein Ersatz aus dem Repository. Sonst wie bisher
    allein das Repository."""
    if not isinstance(figur, str) or not _FIGUR.fullmatch(figur):
        return {}
    if ablage is not None and isinstance(fassung, str) and video_figuren.FASSUNG_MUSTER.fullmatch(fassung):
        vorhanden = video_figuren.vorhandene(figur, fassung, ablage)
        return {f"figur_{name}.png": vorhanden[name] for name in MUNDBILDER} if vorhanden else {}
    quellen = {f"figur_{name}.png": FIGUREN_ORDNER / figur / f"{name}.png" for name in MUNDBILDER}
    return quellen if all(q.is_file() for q in quellen.values()) else {}


def figur_von(erklaer: dict | None) -> dict[str, Path]:
    """Mundbilder der Figur eines Erklaer-Rahmens (figur_dateien): sind figur_ablage und figur_fassung beide
    Zeichenketten (Figur der Ablage oder Person, workers/lippen.figur_felder), allein aus dem Zwischenspeicher, sonst
    allein aus dem Repository. {} ohne `erklaer`."""
    if not isinstance(erklaer, dict):
        return {}
    ablage, fassung = erklaer.get("figur_ablage"), erklaer.get("figur_fassung")
    if isinstance(ablage, str) and isinstance(fassung, str):
        return figur_dateien(erklaer.get("figur"), Path(ablage), fassung)
    return figur_dateien(erklaer.get("figur"))


def _rahmen_figur_gross(plan: list[Schritt], erklaer: dict | None) -> bool:
    """Zeichnet komposition die Figur des Rahmens gross? Nur mit `erklaer`, `figur_gross` und Mundbildern der Figur
    (figur_von), und nie mit einem Schritt der Vorlage ausgaenge (neben den drei Karten bleibt die Figur klein).
    Einzige Stelle dieser Entscheidung: komposition und figur_fenster rufen beide diese Funktion."""
    return (isinstance(erklaer, dict) and bool(erklaer.get("figur_gross"))
            and not any(p.vorlage == "ausgaenge" for p in plan) and bool(figur_von(erklaer)))


def _plan_der_szene(szene: dict | None, plan: list[Schritt]) -> list[Schritt]:
    """Plan, wie komposition ihn zeichnet: der erste Schritt einer `clip`-Szene wird ein Titel (_als_titel). Einzige
    Stelle dieser Anpassung: komposition und figur_fenster (mit `szene`) rufen beide diese Funktion."""
    plan = list(plan)
    if isinstance(szene, dict) and szene.get("bildart") == "clip" and plan and plan[0].vorlage != "titel":
        plan[0] = Schritt("titel", _als_titel(plan[0].felder), plan[0].start_s, plan[0].dauer_s, [])
    return plan


def figur_fenster(plan: list[Schritt], dauer_s: float, erklaer: dict | None,
                  szene: dict | None = None) -> list[tuple[int | None, float, float]]:
    """Strecken, in denen komposition die Figur gross zeichnet, als (Index des Schritts ab 1 oder None fuer den
    Rahmen, start_s, dauer_s): (None, 0.0, dauer_s), wenn die Figur des Rahmens gross ist (_rahmen_figur_gross), und
    je Schritt der Vorlage avatar ein Eintrag mit dessen Zeiten (mit und ohne Takt). Ohne `erklaer` oder ohne
    Mundbilder der Figur: []. Fuer jedes Fenster entsteht ein Lippen-Clip; mehr Fenster kosten einen Lauf umsonst,
    weniger zeigen ein starres Gesicht. Aufrufer geben die Szene (`szene`, wie an komposition) immer mit, wenn sie
    eine haben: dann gilt der Plan, wie komposition ihn zeichnet (_plan_der_szene, etwa der Titel als erster Schritt
    einer `clip`-Szene); ohne `szene` gilt `plan` unveraendert."""
    if not isinstance(erklaer, dict) or not figur_von(erklaer):
        return []
    if szene is not None:
        plan = _plan_der_szene(szene, plan)
    fenster: list[tuple[int | None, float, float]] = []
    if _rahmen_figur_gross(plan, erklaer):
        fenster.append((None, 0.0, float(dauer_s)))
    fenster += [(i, p.start_s, p.dauer_s) for i, p in enumerate(plan, 1) if p.vorlage == "avatar"]
    return fenster


def thema_kurz(text: object, grenze: int = THEMA_MAX) -> str:
    """Thema fuer die Anzeige "Titel · Stufe n/m": kurzer Text bleibt (nur strip); langer endet am letzten
    Leerraum bei oder vor `grenze`, ohne Satzzeichen davor, mit "…" (hoechstens grenze + 1 Zeichen). Nur ein
    Riesenwort ohne Leerraum wird hart bei grenze - 1 geschnitten."""
    s = str(text).strip() if text is not None else ""
    if len(s) <= grenze:
        return s
    schnitt = max((i for i, z in enumerate(s[:grenze + 1]) if z.isspace()), default=-1)
    kopf = s[:schnitt].rstrip(_THEMA_TRENNER) if schnitt > 0 else ""
    return (kopf or s[:grenze - 1]) + "…"


def _erklaer_rahmen(erklaer: dict, logo: str, *, beschriftung: bool = True,
                    clip: tuple[str, float, float] | None = None) -> str:
    """Kopfzeile, Schild der Stufe, Stufenanzeige, Leuchtlinie und Figur des Erklaervideos (alles durch html.escape).
    Ohne `beschriftung` fehlen Name und Schild der Figur ganz (Hochformat, Wunsch des Betreibers vom 22.12.2026).
    `clip` (aus _lippen_clip) laeuft nur in der grossen Figur. Ein gueltiges Kennzeichen einer Person steht als
    letztes Element, unabhaengig von `beschriftung` und von der Figur."""
    teile = [f'<div class="kopfzeile"><span class="firma">{_e(erklaer.get("firma"))}</span>'
             + (f'<img class="logo" src="{_e(logo)}" alt="">' if logo else "") + "</div>"]
    if erklaer.get("stufe"):
        teile.append(f'<div class="schild">{_e(erklaer.get("stufe"))}</div>')
    nr, anzahl = erklaer.get("stufe_nr"), erklaer.get("stufen")
    if all(isinstance(x, int) and not isinstance(x, bool) for x in (nr, anzahl)) and 1 <= nr <= anzahl <= 12:
        kaestchen = "".join(f'<i class="{"an" if i < nr else ""}"></i>' for i in range(anzahl))
        teile.append(f'<div class="stufen"><span>{_e(thema_kurz(erklaer.get("titel")))} · Stufe {nr}/{anzahl}</span>'
                     f'{kaestchen}</div>')
    teile.append('<div class="leuchtlinie"></div>')
    if figur_von(erklaer):
        gross = " gross" if erklaer.get("figur_gross") else ""
        teile.append(_figur(f"figur{gross}", clip if gross else None))
        name = erklaer.get("figur_name")
        if name and beschriftung:
            # Schild je Figur (117); ohne Feld die Vorgabe wie bisher, leer oder nur Leerraum: kein Zusatz
            schild = erklaer.get("schild", "KI-Figur")
            zusatz = f" · <b>{_e(schild)}</b>" if str(schild or "").strip() else ""
            teile.append(f'<div class="figurname{gross}">{_e(name)}{zusatz}</div>')
    zeichen = _kennzeichen(erklaer)
    if zeichen:
        teile.append(f'<div class="kennzeichen">{_e(zeichen)}</div>')
    return "\n".join(teile)


def layout_variante(szene: dict) -> int:
    """Layout der Szene (0, 1, 2): wechselt mit der Szenennummer, damit aufeinanderfolgende Szenen nicht gleich
    aussehen; "nochmal" (variante + 1) schiebt es eine Stufe weiter. Ohne Nummer zaehlt die Szene als Nummer 1."""
    return (int(szene.get("nr") or 1) - 1 + int(szene.get("variante") or 0)) % VARIANTEN


def _blenden_keyframes(name: str, dauer_s: float, ein_s: float, aus_s: float) -> str:
    """Deckkraft eines Schritts im Takt in einer Regel: in `ein_s` von 0 auf 1 (ohne Blende von Anfang an 1), in den
    letzten `aus_s` auf 0. Zeit ab Start des Clips; Prozentwerte mit der Dauer auf drei Stellen, wie im HTML."""
    d = round(dauer_s, 3)
    voll = min(ein_s, d)
    aus = max(voll, d - aus_s)
    stufen: dict[str, str] = {}
    for t, deckkraft in ((0.0, 0 if ein_s > 0 else 1), (voll, 1), (aus, 1), (d, 0)):
        stufen[f"{min(max(t / d, 0.0), 1.0) * 100:.4f}%"] = f"opacity: {deckkraft}"
    teile = [f"{p} {{ {w}; }}" for p, w in sorted(stufen.items(), key=lambda x: float(x[0][:-1]))]
    return f"@keyframes {name} {{ {' '.join(teile)} }}"


def im_takt(szene: dict, saetze: object) -> bool:
    """Takt nur hochkant und nur mit einer nicht leeren Liste von Saetzen, die alle Wort-Zeiten tragen. Oeffentlich,
    weil video_rendern vor dem Bau mit genau diesem Praedikat prueft, ob die Seite die Untertitel-Ebene bekommt."""
    return (format_von(szene) == "hoch" and isinstance(saetze, list) and bool(saetze)
            and all(getattr(s, "worte", None) for s in saetze))


def komposition(szene: dict, plan: list[Schritt], marke: dict, ton_datei: str, dauer_s: float,
                erklaer: dict | None = None, mund_css: str = "", saetze: list[Satz] | None = None) -> str:
    """Komplettes HTML der Szene (siehe README der video_werkbank fuer das Schema). `ton_datei` steht relativ zur
    HTML-Datei; Schriften unter `schriften/` und das Logo (`logo_name`) liegen ebenfalls daneben.

    Mit `erklaer` ({firma, titel, stufe, stufe_nr, stufen, figur, figur_name, figur_gross, schild}) bekommt die
    Szene den Rahmen des Erklaervideos; die Mundbilder der Figur (`figur_dateien`) liegen dann neben der HTML-Datei und
    `mund_css` (aus `video_mund.keyframes`) bewegt den Mund im Takt der Stimme. Ohne `erklaer` bleibt alles wie bisher.

    Nennt ein Schritt `bilder` (1 bis BILDER_MAX schlichte Dateinamen neben der HTML-Datei, nur auf BILDER_VORLAGEN),
    ploppen sie im Erklaervideo oben rechts auf (bei einblendenden Vorlagen mit Punkt i, sonst ab 0,6 s nacheinander),
    jedes bis auf das letzte geht, wenn das naechste kommt; der Schritt traegt dann mit-bild und nutzt fuer die Dichte
    den Platz der grossen Figur. Ohne `erklaer` wird `bilder` uebergangen.

    Auf hellem Grund mit sehr hellem Akzent (Helligkeit ueber ZAHL_MARKER_AB) traegt die Wurzel zahl-marker: die
    grosse Zahl steht dunkel auf einem Leuchtmarker in Akzentfarbe. Das gilt mit und ohne `erklaer`.

    Im Hochformat (`format_von(szene) == "hoch"`) hat die Wurzel die Masse aus MASSE und die Klasse hoch, es gilt
    immer Layout 0, hoch.css steht nach erklaer.css, und die Dichte rechnet mit dem Platz "hoch" (auch mit Bildern).
    Der Rahmen zeigt hochkant weder Namen noch Schild der Figur. Ohne `format` (oder mit einem anderen Wert) ist das
    HTML byte-gleich zu dem ohne Hochformat.

    Schritte aus VOLLBILD_VORLAGEN tragen die Klasse vollschritt, haben keine Deko des Layouts und zeigen, wenn die
    Marke ein Logo hat, es als ecklogo im Schritt (auch im Erklaervideo, denn sie decken die Kopfzeile ab). Ihre
    Regeln stehen in vollbild.css, das nur mit mindestens einem solchen Schritt dazukommt (nach erklaer.css, vor
    hoch.css); ohne ihn ist das HTML einer Szene ohne `format` byte-gleich zu dem vor der Mischform. Ein
    avatar-Schritt traegt die grosse Figur nur mit `erklaer` und vorhandener Figur (`figur_dateien`). Ein
    clipszene-Schritt zeigt den Clip `clip_name` (schlichter Dateiname neben der HTML-Datei) als stummes <video> mit
    Start und Dauer des Schritts in Szenenzeit, ohne Zoom.

    Im Takt (hochkant und `saetze` mit Wort-Zeiten, `im_takt`; der Plan kommt dann aus zeitplan(takt=True)) liegen
    die Schritte auf zwei Spuren (Spur 1 und 4, das Video der Clip-Szene auf 3 und 5), Vollbild-Schritte nach Index
    uebereinander (z-index ab TAKT_Z_SCHRITT), ein Schritt mit Blende blendet weich ein (einblenden, --blende), ein
    Vollbild-Schritt vor einer einblendenden Folie blendet zugleich aus (blende-schritt<n>), die Bildszene faehrt
    (fahrt, --von, --bis) statt zu zoomen, Bild- und Clip-Szene zeigen weder Balken noch Schlagwort noch Unterzeile,
    `uebergang` "blende" wird uebergangen, und ueber allen Schritten liegt die Ebene aus video_untertitel.ebene
    (Untertitel Wort fuer Wort, Einblendungen der Schlagworte) mit takt.css nach hoch.css. Folien sehen aus wie sonst.
    Der Figur-Schritt zeigt im Takt nur die Figur; Schlagwort und Untertitel stehen in der Ebene, der Untertitel unter
    der Figur, ohne Figur (kein `erklaer` oder keine Mundbilder) in der Mitte des leeren Schritts.
    Ohne Takt ist das HTML byte-gleich zu dem ohne `saetze`.

    Die Mundbilder kommen aus figur_von(erklaer) (mit figur_ablage und figur_fassung aus dem Zwischenspeicher). Eine
    Figur einer Person bringt `kennzeichen` (steht sichtbar quer unten rechts, hochkant oben rechts in der sicheren
    Zone, auch ohne Clip; mit figur_art "person" ohne gueltigen Wert der feste Text KENNZEICHEN) und
    Lippen-Clips mit (LIPPEN_NAME, neben der HTML-Datei): erklaer["figur_clip"] laeuft ueber die ganze Szene in der
    grossen Figur des Rahmens, Schritt.felder["figur_clip"] mit den Zeiten des Schritts in der Figur eines
    avatar-Schritts; figur_fenster nennt genau diese Strecken. Ohne beide Felder ist das HTML byte-gleich zu vorher.

    `szene["quellenzeile"]` (fertiger Text aus video_quellen.quellenzeile) steht quer als eine kleine Zeile unten links
    ueber allen Schritten, samt quellen.css. Hochkant, leer oder ohne das Feld ist das HTML byte-gleich zu vorher."""
    marke = marke if isinstance(marke, dict) else {}
    plan = _plan_der_szene(szene, plan)
    hoch = format_von(szene) == "hoch"
    takt = im_takt(szene, saetze)
    variante = 0 if hoch else layout_variante(szene)       # hochkant ist kein Platz fuer Akzentflaeche oder Rahmen
    akzent = _farbe(marke.get("akzent")) or _farbe(VORGABE_AKZENT)
    schriften, schrift_variablen = _schriften_css(marke)
    hell = marke.get("grund_art") == "hell"
    if hell:      # heller Grund aus dem Stilprofil der Marke
        auf_akzent = HELL_TEXT if _helligkeit(akzent) > 0.30 else "#FFFFFF"
        variablen = (f"--grund: {HELL_GRUND}; --text: {HELL_TEXT}; --leise: {HELL_LEISE}; --akzent: {_hex(akzent)}; "
                     f"--akzent-text: {_hex(_abdunkeln(akzent, _farbe(HELL_GRUND)))}; --auf-akzent: {auf_akzent}; "
                     f"--linie: rgba(0,0,0,.12); --linie-stark: rgba(0,0,0,.34); {schrift_variablen}")
    else:
        auf_akzent = GRUND if _helligkeit(akzent) > 0.30 else "#FFFFFF"
        variablen = (f"--grund: {GRUND}; --text: {TEXT}; --leise: {LEISE}; --akzent: {_hex(akzent)}; "
                     f"--akzent-text: {_hex(_aufhellen(akzent))}; --auf-akzent: {auf_akzent}; "
                     f"--linie: rgba(255,255,255,.12); --linie-stark: rgba(255,255,255,.34); {schrift_variablen}")

    erklaer = erklaer if isinstance(erklaer, dict) else None
    # die grosse Figur ragt in jedem Layout in den Inhalt: mit figur-gross ruecken die Layouts von ihr weg. Ob sie
    # gross ist, entscheidet allein _rahmen_figur_gross (dieselbe Entscheidung wie in figur_fenster); der Rahmen
    # zeichnet sie danach (neben den drei Karten der Ausgaenge etwa bleibt sie klein)
    gross = _rahmen_figur_gross(plan, erklaer)
    if erklaer is not None:
        erklaer = {**erklaer, "figur_gross": gross}
    # Platz fuer die Dichte (_HOEHE); hochkant eigene: ohne Rahmen, im Rahmen mit kleiner und mit grosser Figur
    if hoch:
        modus = "hoch" if erklaer is None else "hoch_gross" if gross else "hoch_erklaer"
    else:
        modus = "ohne" if erklaer is None else "gross" if gross else "erklaer"
    mit_figur = bool(figur_von(erklaer))                                              # fuer die Avatar-Szene
    # Figur einer Person: Lippen-Clip des Rahmens nur in der grossen Figur (nur dort gibt es ein Fenster); die Regeln
    # der Person (Teil ab _PERSON_MARKE) nur mit Kennzeichen oder einem gezeigten Lippen-Clip
    rahmen_clip = _lippen_clip(erklaer.get("figur_clip"), 0.0, dauer_s) if gross else None
    person = erklaer is not None and bool(
        _kennzeichen(erklaer) or rahmen_clip
        or (mit_figur and any(p.vorlage == "avatar" and _lippen_clip(p.felder.get("figur_clip"), 0.0, 0.0)
                              for p in plan)))

    eck = logo_name(marke)       # Logo in der Ecke der Schritte, die das ganze Bild fuellen
    teile = []
    blenden: list[str] = []      # Keyframes der Schritte, die im Takt in eine Folie ausblenden
    for i, p in enumerate(plan):
        voll = p.vorlage in VOLLBILD_VORLAGEN
        deko = ""                 # ein Vollschritt bekommt keine Deko: das ganze Bild gehoert ihm
        if variante == 1 and not voll:
            deko = '<div class="deko"></div>'
        elif variante == 2 and not voll:
            nummer = "" if p.vorlage == "agenda" else f'<div class="nummer">{i + 1:02d}</div>'   # Agenda hat eigene Nummern
            deko = f'<div class="deko">{nummer}</div>'
        # Bildschirmbild und Bildszene fahren immer langsam heran; andere Folien nur, wenn sie lange stillstehen. Der
        # Clip bewegt sich selbst und faehrt nie heran
        zoom = (f' class="bewegung zoom" style="--zoom-dauer:{p.dauer_s:.2f}s"'
                if p.vorlage != "clipszene" and (p.vorlage in ("bildschirm", "bildszene") or _steht_still(p))
                else ' class="bewegung"')
        if takt and p.vorlage == "bildszene" and p.fahrt is not None:     # Kamerafahrt statt Zoom
            zoom = (f' class="bewegung fahrt" style="--von:{p.fahrt[0]:.3f}; --bis:{p.fahrt[1]:.3f}; '
                    f'--fahrt-dauer:{p.dauer_s:.3f}s"')
        mehr = p.felder.get("mehr") if p.vorlage != "ausgaenge" else None
        karte = (f'<div class="mehr"><span>Mehr dazu im Video</span><b>{_e(mehr)}</b></div>'
                 if isinstance(mehr, str) and mehr.strip() else "")
        # Bilder ploppen nur im Erklaervideo auf; der Inhalt rueckt dann wie bei der grossen Figur nach links
        bilder = _bilder(p) if erklaer is not None else []
        mit_bild = (" mit-bild mit-mehr" if karte else " mit-bild") if bilder else ""   # Karte oben rechts: Bild darunter
        platz = "gross" if bilder and not hoch else modus      # hochkant bleibt der eigene Platz, auch mit Bildern
        ecke = f'<img class="ecklogo" src="{_e(eck)}" alt="">' if voll and eck else ""
        spur, takt_klasse, takt_stil = "1", "", ""
        if takt:
            spur = "4" if p.spur == 1 else "1"          # zwei Spuren
            stil = [f"z-index:{TAKT_Z_SCHRITT + i}"] if voll else []      # Folien wie ohne Takt (TAKT_Z_SCHRITT)
            if p.blende_s > 0:
                takt_klasse = " einblenden"
                stil.append(f"--blende:{p.blende_s:.3f}s")
            # Vollbild vor Folie: die Folie hat keinen Grund, das Vollbild blendet darum in ihrer Blende aus; ein
            # eigener Keyframe je Schritt, weil zwei Animationen auf opacity einander ueberschreiben
            folgt = plan[i + 1] if i + 1 < len(plan) else None
            if voll and folgt is not None and folgt.vorlage not in VOLLBILD_VORLAGEN and folgt.blende_s > 0:
                name = f"blende-schritt{i + 1}"
                blenden.append(_blenden_keyframes(name, p.dauer_s, p.blende_s, folgt.blende_s))
                stil.append(f"animation:{name} {p.dauer_s:.3f}s linear both")
            takt_stil = f' style="{"; ".join(stil)}"' if stil else ""
        teile.append(
            f'<div id="schritt{i + 1}" class="clip schritt v{variante} t-{p.vorlage}{mit_bild}'
            f'{" vollschritt" if voll else ""}{takt_klasse}" data-start="{p.start_s:.3f}" '
            f'data-duration="{p.dauer_s:.3f}" data-track-index="{spur}"{takt_stil}>{deko}'
            f'<div{zoom}>{_inhalt(p, variante, platz, mit_figur, takt)}</div>'
            f'{_popbilder(bilder, p)}{karte}{ecke}</div>')

    logo = eck
    klasse = ""
    if erklaer is not None:
        teile.append(_erklaer_rahmen(erklaer, logo, beschriftung=not _hochkant(modus), clip=rahmen_clip))
        logo = ""                 # das Logo steht in der Kopfzeile
        klasse = " erklaer figur-gross" if gross else " erklaer"
        # Layout an der Wurzel (nur im Erklaervideo): das Schild der Stufe liegt ausserhalb der Schritte und rueckt
        # in v2 aus der Akzentflaeche. Nie die Klasse v2 selbst, sonst greift etwa .v2 .logo auf die Wurzel.
        klasse += f" layout-v{variante}"
    if hell and _helligkeit(akzent) > ZAHL_MARKER_AB:
        klasse += " zahl-marker"
    if hoch:
        klasse += " hoch"
    takt_css = ""
    if takt:
        # spaet importiert: video_untertitel importiert dieses Modul
        from spaces.marketing.claw import video_untertitel
        bloecke = video_untertitel.bloecke(saetze, plan, video_untertitel.familie_der_marke(marke), mit_figur)
        ebene_html, ebene_css = video_untertitel.ebene(bloecke, video_untertitel.einblendungen(saetze, plan), dauer_s)
        # Fortschrittsbalken ueber allen Schritten, die Ebene darueber
        balken = f".hoch.wurzel > .fortschritt {{ z-index: {TAKT_Z_SCHRITT + len(plan)}; }}"
        teile.append(f'<div class="untertitel" style="z-index:{TAKT_Z_SCHRITT + len(plan) + 1}">{ebene_html}</div>')
        takt_css = "\n".join(["", _baustein("takt.css"), balken, *blenden] + ([ebene_css] if ebene_css else []))
    # Quellenzeile (vom Arbeiter gesetzt): nach allen Schritten und nach dem Kennzeichen, mit eigener CSS-Datei
    quelle = szene.get("quellenzeile")
    quelle = quelle.strip() if isinstance(quelle, str) and not hoch else ""
    quellen_css = ""
    if quelle:
        try:
            quellen_css = "\n" + _baustein("quellen.css")
        except (OSError, ValueError) as e:       # die Zeile ist eine Zugabe: ohne ihre Datei entsteht die Szene ohne sie
            LOG.warning("Quellenzeile entfaellt, quellen.css nicht lesbar: %s", type(e).__name__)
    if quellen_css:
        teile.append(f'<div class="quellenzeile">{_e(quelle)}</div>')
    # die Figur huepft und zeigt (Variante A), nur mit Erklaer-Rahmen und vorhandener Figur
    bewegung = figur_bewegung_css(figur_momente(plan), dauer_s) if mit_figur else ""
    blende = ""
    if szene.get("uebergang") == "blende" and not takt:      # im Takt uebergangen (Szenenblende entsteht aussen)
        blende = (f'<div class="blende ein"></div>'
                  f'<div class="blende aus" style="animation-delay:{max(0.0, dauer_s - BLENDE_S):.3f}s"></div>')
    breite, hoehe = MASSE["hoch" if hoch else "quer"]
    # die Regeln der Vollbild-Schritte nur, wenn es einen gibt: sonst bleibt das HTML byte-gleich wie vor der Mischform
    vollbild = any(p.vorlage in VOLLBILD_VORLAGEN for p in plan)
    return _fuellen(_baustein("rahmen.html"), {
        "schriften": schriften, "variablen": variablen, "klasse": klasse, "breite": str(breite), "hoehe": str(hoehe),
        "stil": _baustein("stil.css") + "\n" + _baustein("erklaer.css")
                + (_person_stil("erklaer.css") if person else "")
                + ("\n" + _baustein("vollbild.css") if vollbild else "") + ("\n" + _baustein("hoch.css") if hoch else "")
                + (_person_stil("hoch.css") if hoch and person else "")
                + takt_css + quellen_css
                + ("\n" + mund_css if erklaer is not None and mund_css else "")
                + ("\n" + bewegung if bewegung else "") + ("\n" + HELL_CSS if hell else ""),
        "dauer": f"{dauer_s:.3f}", "schritte": "\n".join(teile),
        "fortschritt": f'<div class="fortschritt"><i style="animation-duration:{dauer_s:.3f}s"></i></div>',
        "logo": f'<img class="logo" src="{_e(logo)}" alt="">' if logo else "",
        "blende": blende, "ton": _e(ton_datei)})

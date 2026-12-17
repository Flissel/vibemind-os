"""Bildpruefung der Probe-Folien eines Skills: die zweite Stufe nach der Textpruefung des Stilblatts, und die Sperre.

Die Textpruefung (``stilblatt.py``) ist nur ein Vorfilter. Ob Text lesbar und im Bild bleibt, entscheidet allein
diese Pruefung am gerenderten Bild (Entscheidung der Koordination, 16.12.): Ein Skill ist nur nutzbar, auch im
Probelauf, wenn in der Ablage zu genau seinem Inhalt (``Skill.pruefsumme``), zu genau dieser Pruefung
(``womit.skript``: das Skript samt dem Code, der entscheidet, was gemessen wird, ``PRUEF_CODE``; ``womit.inhalt``:
der Probe-Inhalt) und zu genau der Werkbank, die die Folien baut (``womit.werkbank``), ein bestandenes Ergebnis
liegt (``bild_freigabe``). Das gilt fuer jeden Skill, auch einen mit leerem Stilblatt: seine Ersatzwerte (Akzent,
Schriften, Grund aus ``stil.json``) aendern das Bild, wo die Marke keinen gueltigen Wert nennt (Fix-Runde 6, P1).
Ohne Ergebnis frei ist nur ein Skill, der fuer genau diese Marke nachweislich nichts aendert: leeres Stilblatt und
``huelle.marke_mit_skill(marke, skill)`` gleich den Werten der Marke, wie sie gegeben sind (``ersatzwerte_wirken``).

Ein Ergebnis gilt je Skill und Marke, denn der Kontrast haengt an den Farben der Marke: Es liegt in
``<Ablage>/bildpruefung/<name>/<mandant>/`` (``ergebnis_ordner``); ``allgemein`` ist der Ordner fuer das Aussehen der
Werkbank ohne Marke. Nie liegt es im Skill-Ordner: Ein Skill-Ordner ist fremde Eingabe; was in ihm liegt (etwa ein
selbst geschriebenes ``probe/ergebnis.json``), wird nie gelesen.

Zwei Teile:

- ``pruefskript``: das Skript, das ``probe.probe_html`` in jede Probe-Folie setzt. Es misst im Browser den Endzustand
  aller Animationen. Ist die Folie mit dem Block eines Skills gerendert, vergleicht es jedes Element mit sich selbst
  ohne diesen Block; sonst misst es einmal, absolut. Es setzt oben links sechs Quadrate (``MARKER``): je Befund
  Magenta, zuletzt ``lief`` in Gruen. Jede Ausnahme laesst ``lief`` weg; dann gilt die Folie als nicht geprueft.
- Werkzeuge fuer ``probe.probe_folien``: ``ist_gesetzt`` liest ein Quadrat, ``bereich_gleich`` vergleicht einen
  Bereich des Marken-Rahmens, ``womit_berechnen`` haelt fest, womit gemessen wurde.

Geprueft wird jede Vorlage in jedem der drei Layouts (``PROBE_LAYOUTS``) und dazu je eine volle Code- und
Agenda-Folie (``PROBE_VOLL``): 29 Folien (``PROBE_FOLIEN``). Seit Pruef-Version 8 misst die Probe ausserdem je
Textfeld, wie viel seines Textes im Bild zu sehen ist (``sichtbarkeit``, aus Kennbild, normalem Bild und Grundbild).

Was die Bildpruefung nicht sieht: was ein Element ausserhalb seines Kastens malt oder wie es Gemaltes veraendert
(box-shadow, outline, text-shadow, filter, backdrop-filter, clip-path, mask, mix-blend-mode, -webkit-text-fill-color,
-webkit-text-stroke, text-indent, Pseudo-Elemente). Darum laesst die Textpruefung (``stilblatt._EIGENSCHAFTEN``) keine
dieser Eigenschaften zu; eine neue Eigenschaft braucht zuerst eine Bildpruefung, die ihre Wirkung sieht. Sie sieht
auch nur die Probe-Folien im Endzustand: keine Zeit (das Skript setzt Dauer und Verzoegerung auf 0) und nichts, was
nur echte Seiten tragen (die Karte "Mehr dazu", das Logo ohne Erklaer-Rahmen, die Figur, Bilder). Keine erlaubte
Eigenschaft bewegt Text in Ruhe; in der Zeit erscheint Text hoechstens frueher als in der Werkbank, nie spaeter,
bewegt sich hoechstens 0,4 s (jede Regel, die eine Einblendung skill-… nennt, setzt ihre Dauer selbst, Regel Q der
Textpruefung; sonst gaelte die laengere einer Regel der Werkbank) und wartet unsichtbar, denn jede Einblendung haelt
bis zu ihrem Takt einen Anfang mit opacity 0. Eine Eigenschaft, die mehr tut, braucht zuerst eine Probe, die die
Ebenen echter Seiten zeigt (Karte, Logo, Figur, Bilder), und ein Messskript, das die Zeit sieht. Unsichtbar wartet
Text, weil der Schritt from jeder Einblendung genau ein opacity 0 traegt (Regel N; vor dem Render geprueft von
``selektoren.sichtbarer_anfang``) und die Fuelle both oder backwards diesen Schritt haelt, bis der Takt kommt (Regel O,
in der Textpruefung).

Das Modul startet nichts und schreibt nichts; ``bild_freigabe`` liest nur ``<Ablage>/bildpruefung/<name>/``.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from spaces.marketing.claw import video_slides

from .ablage import ablage, bildpruefung_ordner
from .grenzen import ALLGEMEIN, MANDANT, NAME
from .huelle import marke_mit_skill
from .skill import Skill
from .stilblatt import KONTRAST_MIN

# 2: jede Vorlage in den drei Layouts (27 Folien). 3: womit.werkbank deckt alles, was die Seite baut (Vorlagen,
# video_slides.py, huelle.py). 4: womit.skript deckt auch PRUEF_CODE; die Textpruefung streicht Ausrichtung und
# Zeiten ueber den Takt der Werkbank. 5: PRUEF_CODE mit bildpruefung.py; jede Einblendung beginnt unsichtbar
# (Regel N). 6: die Wirkung der Ersatzwerte des Skills wird gemessen (Render A der Marke allein), jeder Skill, der das
# Bild aendert, braucht ein Ergebnis. 7: der Stil des Skills steht kodiert an #szene (SKILL_STIL_ATTRIBUT) und wird
# erst zur Laufzeit vom Lade-Skript der Huelle eingesetzt, in der Probe wie im echten Video (Befund der Abnahme:
# HyperFrames schreibt beim Rendern die <style>-Bloecke im Kopf um, die id des Blocks ging verloren, "lief" fehlte).
# 8: Sichtbarkeit je Textfeld am Bild (Kennbild und Grundbild je Folie mit Stilblatt, ``sichtbarkeit``), Eingriffe
# (Schatten, Umriss, Filter, Pseudo-Elemente ...) im Vergleich ohne/mit Skill, volle Code- und Agenda-Folie
# (``PROBE_VOLL``; Befund der Abnahme Lauf 3: ein box-shadow verdeckte Code-Zeilen, "verdeckt" blieb aus).
# Ein Ergebnis einer aelteren Version fehlt.
PRUEF_VERSION = 8
ERGEBNIS_DATEI = "ergebnis.json"
ERGEBNIS_MAX_BYTES = 256 * 1024
GRUND_MAX = 200
PROBE_INHALT_DATEI = Path(__file__).resolve().parent / "probe_inhalt.json"     # die Mustertexte der Probe-Folien
# Was die Seite einer Folie baut (womit.werkbank): jede Datei im Ordner vorlagen der Werkbank (rekursiv) und der
# Code, der daraus die Seite setzt. Name im Ergebnis je Datei: "vorlagen/<relativer Pfad>" oder der Schluessel hier.
WERKBANK_VORLAGEN = Path(video_slides.__file__).resolve().parent.parent / "video_werkbank" / "vorlagen"
WERKBANK_CODE = {"video_slides.py": Path(video_slides.__file__).resolve(),
                 "huelle.py": Path(__file__).resolve().parent / "huelle.py"}
# Was entscheidet, ob und wie eine Regel gemessen wird (womit.skript, neben dem Text des Pruefskripts): die
# Textpruefung, die vorab festlegt, was ein Stilblatt ueberhaupt darf, der Abgleich der Selektoren mit den
# Probe-Folien (Zustandsklassen, Kommentare, unsichtbarer Anfang), die Probe, die Folien baut, rendert und
# auswertet, und dieses Modul (Rahmen-Bereiche und Toleranzen, Lesen der Marker, die Sperre selbst). Name im
# Ergebnis je Datei: der Schluessel hier.
PRUEF_CODE = {"stilblatt.py": Path(__file__).resolve().parent / "stilblatt.py",
              "selektoren.py": Path(__file__).resolve().parent / "selektoren.py",
              "probe.py": Path(__file__).resolve().parent / "probe.py",
              "bildpruefung.py": Path(__file__).resolve()}
WOMIT_SCHLUESSEL = ("skript", "inhalt", "werkbank", "marke")

# Groesse der Folie: .wurzel { width: 1920px; height: 1080px } (video_werkbank/vorlagen/stil.css, Zeile 4)
BILD_BREITE, BILD_HOEHE = 1920, 1080

# Mitte von sechs Quadraten 24 x 24 oben links; das Skript setzt jedes bei left = x - 12, top = 0.
MARKER = {"ueberlauf": (12, 12), "ausserhalb": (36, 12), "verdeckt": (60, 12), "kontrast": (84, 12),
          "rahmen": (108, 12), "lief": (132, 12)}
MARKER_STREIFEN = (0, 0, 144, 24)                      # x, y, breite, hoehe: die sechs Quadrate zusammen
BEFUNDE = ("ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen")
ABSOLUTE_BEFUNDE = BEFUNDE[:4]                         # was eine Folie ohne Block des Skills melden kann
# Das ganze Bild ohne die Markerleiste (die Leiste liegt oben links), als zwei Bereiche: rechts neben der Leiste und
# alles darunter. Damit vergleicht die Probe Render B (mit den Ersatzwerten) und Render A (die Marke allein).
BILD_OHNE_STREIFEN = ((MARKER_STREIFEN[2], 0, BILD_BREITE - MARKER_STREIFEN[2], MARKER_STREIFEN[3]),
                      (0, MARKER_STREIFEN[3], BILD_BREITE, BILD_HOEHE - MARKER_STREIFEN[3]))
MARKER_KLASSE = "probe-marker"                         # nicht in stilblatt.ERLAUBTE_KLASSEN

# Vergleich je Element (Folie mit dem Block eines Skills)
UEBERLAUF_SPIEL_PX = 2          # Ueberlauf zaehlt ab mehr als 2 px, und mit Skill um mehr als 2 px weiter als ohne
KONTRAST_SPIEL = 0.05           # mit Skill unter KONTRAST_MIN und um mehr als 0.05 niedriger als ohne
RAHMEN_SPIEL_PX = 0.5           # ein Element des Rahmens verschiebt oder vergroessert sich um mehr als 0.5 px
# Der Stil des Skills steht nie als Block in der Seite, sondern nur kodiert an #szene: Base64 (Standard-Alphabet, mit
# "=") des UTF-8-Texts "\n/* skill: <name> */\n<stilblatt>\n" im Attribut SKILL_STIL_ATTRIBUT
# (huelle.stilblatt_einsetzen).
# Das Lade-Skript der Huelle (huelle.stil_lader) legt daraus zur Laufzeit das Stilelement mit der id SKILL_STIL_ID an,
# am Ende des Kopfs; das Pruefskript sucht den Block nur ueber diese id.
SKILL_STIL_ATTRIBUT = "data-skill-stil"
SKILL_STIL_ID = "probe-skill"
STILBLATT_ATTRIBUT = "data-probe-stilblatt"    # an #szene (probe.probe_html): "ja" mit Stil des Skills, sonst "nein"
FOLIE_ATTRIBUT = "data-probe-folie"            # an #szene (probe.probe_html): Schluessel der Probe-Folie, nur Name
# Messbilder (Pruef-Version 8): zwei zusaetzliche Renders je Folie mit Stilblatt, nie das normale Bild. Das Attribut
# steht nur in ihrem HTML; ohne es aendert das Pruefskript am Bild nichts ausser den Markern.
# - "kenn" (Kennbild): jedes Textfeld in seiner Kennfarbe (KENNFARBEN, nach der Reihenfolge der Felder), alles, was
#   das Layout nicht aendert und ueber oder um Text malen kann, weg (Gruende, Rahmenfarben, Schatten, Umriss, Filter,
#   Mischmodus, Beschnitt, Maske, Pseudo-Elemente, Bilder), opacity ueberall 1, Grund schwarz. Es zeigt, wo die
#   Glyphen jedes Felds liegen, und rechts neben den Markern die Kennleiste (je Feld eine Zelle).
# - "grund" (Grundbild): alles wie im normalen Bild, nur die Fuellung der Glyphen jedes Textfelds durchsichtig
#   (-webkit-text-fill-color, nicht color: was mit currentColor malt, bleibt). Es zeigt, was unter dem Text liegt.
# Sichtbar ist ein Glyphen-Pixel, wenn das normale Bild dort vom Grundbild abweicht (``sichtbarkeit``).
MESSBILD_ATTRIBUT = "data-probe-messbild"
MESSBILDER = ("kenn", "grund")
# Rahmen der Werkbank: Kopfzeile, Schild, Stufen, Leuchtlinie, Fortschritt, Figur, Blende
RAHMEN_AUSWAHL = (".kopfzeile", ".schild", ".stufen", ".leuchtlinie", ".fortschritt", ".figur", ".figurname",
                  ".blende")
RAHMEN_EIGENSCHAFTEN = (
    "display", "visibility", "opacity", "color", "backgroundColor", "backgroundImage",
    *(f"border{seite}{art}" for seite in ("Top", "Right", "Bottom", "Left") for art in ("Color", "Width", "Style")),
    "borderRadius", "fontFamily", "fontSize", "fontWeight", "transform", "boxShadow", "filter",
)

# Die drei Layouts der Werkbank (video_slides.VARIANTEN): v0, v1, v2. Die Probe rendert jede Vorlage in jedem, ueber
# die Szenennummer 1, 2, 3 (video_slides.layout_variante); der Schluessel einer Folie ist "<vorlage>-v<layout>".
PROBE_LAYOUTS = (0, 1, 2)


# Volle Folien (Pruef-Version 8, Abnahme Lauf 3): je eine Code- und eine Agenda-Folie, so voll, wie die Grenzen der
# Werkbank es zulassen (probe.voller_inhalt). Layout v1, denn dort ist der Platz fuer beide am kleinsten
# (video_slides._HOEHE: 750 px statt 780 px im Erklaer-Rahmen, dazu der Akzentstrich ueber dem Block; die Agenda ist
# in v1 nur 1240 px breit und bricht am oeftesten um).
PROBE_VOLL = (("code", 1), ("agenda", 1))


def folie_schluessel(vorlage: str, layout: int, voll: bool = False) -> str:
    """Schluessel einer Probe-Folie in ``folien`` und Name ihres Bildes ohne ``.png``: ``<vorlage>-v<layout>``, die
    volle Folie ``<vorlage>-voll-v<layout>``."""
    return f"{vorlage}-voll-v{layout}" if voll else f"{vorlage}-v{layout}"


# Schluessel -> (Vorlage, Layout, voll), in der Reihenfolge der Probe: jede Vorlage in jedem Layout, dann die vollen
PROBE_FOLIEN_ART: dict[str, tuple[str, int, bool]] = {
    **{folie_schluessel(v, n): (v, n, False) for v in video_slides.VORLAGEN for n in PROBE_LAYOUTS},
    **{folie_schluessel(v, n, True): (v, n, True) for v, n in PROBE_VOLL},
}
PROBE_FOLIEN = tuple(PROBE_FOLIEN_ART)

# Flaechen des Marken-Rahmens (x, y, breite, hoehe) bei 1920 x 1080 je Layout, so wie die Probe-Folien ihn zeigen:
# Erklaer-Rahmen ohne Figur und ohne Bild (probe.PROBE_ERKLAER), Wurzel .erklaer.layout-v<n>. Jede Flaeche liegt
# einige Pixel innerhalb dessen, was nur der Rahmen zeichnet, damit die Kante benachbarten Inhalts nicht zaehlt.
# Pfade: video_werkbank/vorlagen/stil.css und erklaer.css.
#
# Nie in einer Flaeche: .deko und .nummer. Sie gehoeren zum Inhalt eines Schritts, ein Stilblatt darf sie gestalten
# (etwa .v1 .deko { border-style: none }). Sie liegen in .schritt, im Erklaer-Rahmen y 120-1010 (erklaer.css Zeile 27:
# .erklaer .schritt { top: 120px; bottom: 70px }), also nie in Kopf (y < 100) oder Fuss (y > 1013):
# - v1: .deko absolut, inset 28px 56px (erklaer.css Zeile 29 ueber stil.css Zeile 92: inset 56px), Linie 2px: Kasten
#   x 56-1864, y 148-982.
# - v2: .deko absolut links, top 0, bottom 0, Breite 320px (erklaer.css Zeile 108 ueber stil.css Zeile 103: 440px),
#   Grund --akzent: x 0-320, y 120-1010. .nummer darin (stil.css Zeilen 104-105: left 72px, font-size 200px,
#   line-height 1; erklaer.css Zeile 30: bottom 60px): x ab 72, y 750-950.
# Das Schild der Stufe (erklaer.css Zeilen 10-13: top 104px, padding 6px 22px, font-size 24px, Grund --akzent,
# border-radius 999px, Ring box-shadow 4px in --grund, z-index 6 ueber dem Inhalt) steht in v0 und v1 bei left 160px,
# in v2 bei left 420px (erklaer.css Zeile 16: .erklaer.layout-v2 .schild); in v1 beruehrt sein Ring (bis y ~149) die
# Linie der .deko (ab y 148), darum liegt seine Flaeche nur im oberen, geraden Teil der Pille: x links + 22 bis
# links + 46 (rechts vom Bogen, Radius ~20 px), y 108-130 (die Pille reicht von y 104 bis mindestens y 140).
#
# Das Pruefskript braucht kein Wissen ueber Layouts: es vergleicht Elemente des Rahmens (RAHMEN_AUSWAHL), nicht
# Flaechen, und findet sie in jedem Layout ueber ihre Klassen.
_KOPF = (4, 28, 1912, 68)
# Kopfzeile mit Firma und Logo: erklaer.css Zeile 4 (.erklaer .kopfzeile: left 56px, top 34px, right 56px,
# height 44px, also y 34-78) samt dem leeren Rand bis vor das Schild der Stufe (Zeile 10: top 104px, Ring
# box-shadow 4px, also ab y 100). Bereich y 28-96, x 4-1916: unter dem Markerstreifen (y < 24), ueber dem Inhalt
# (.erklaer .schritt top 120px, Zeile 27). Gleich in allen Layouts.
_FUSS = (4, 1014, 1912, 56)
# Fuss mit Leuchtlinie: erklaer.css Zeile 22 (.erklaer .leuchtlinie: bottom 64px, height 3px, also y 1013-1016)
# zwischen dem Ende des Inhalts (.erklaer .schritt bottom 70px, Zeile 27: y 1010) und dem Fortschritt (y 1074).
# Bereich y 1014-1070. Gleich in allen Layouts.
_FORTSCHRITT = (4, 1075, 1912, 4)
# Fortschrittsleiste: stil.css Zeile 77 (.fortschritt: bottom 0, height 6px, also y 1074-1080; erklaer.css Zeile 24
# hebt nur z-index). Bereich y 1075-1079. Ihr Ende wandert mit der Zeit, steht aber in beiden Renders gleich.
_SCHILD_LINKS = (182, 108, 24, 22)     # Schild bei left 160px (v0, v1): x 182-206
_SCHILD_RECHTS = (442, 108, 24, 22)    # Schild bei left 420px (v2): x 442-466
RAHMEN_BEREICHE: dict[int, tuple[tuple[int, int, int, int], ...]] = {
    0: (_KOPF, _SCHILD_LINKS, _FUSS, _FORTSCHRITT),
    1: (_KOPF, _SCHILD_LINKS, _FUSS, _FORTSCHRITT),
    2: (_KOPF, _SCHILD_RECHTS, _FUSS, _FORTSCHRITT),
}
RAHMEN_KANAL_TOLERANZ = 8
RAHMEN_ANTEIL_MAX = 0.001

_FARBEN = {"magenta": ((200, 255), (0, 90), (200, 255)), "gruen": ((0, 90), (200, 255), (0, 90))}

# --- Sichtbarkeit je Textfeld (Pruef-Version 8) -----------------------------------------------------------------
#
# Kennfarben: jede Farbe aus den Stufen 0, 64, 128, 192, 255 mit mindestens einem Kanal 255 (61 Farben). Zwei Farben
# liegen in mindestens einem Kanal 63 Stufen auseinander; eine Kantenfarbe (Kennfarbe gemischt mit dem schwarzen
# Grund, also dunkler) trifft keinen Kanal 255 mehr. Das Kennbild ist ein Render wie jeder andere (mit
# --chroma-subsampling 444 nimmt HyperFrames PNG-Bilder statt JPEG, probe.PROBE_KODIERUNG); RGB -> YUV -> RGB rundet um
# wenige Stufen, darum KENN_TOLERANZ. Ein Pixel gehoert zum Feld i, wenn jeder Kanal hoechstens KENN_TOLERANZ von der
# Kennfarbe i abweicht: das sind die Kernpixel der Glyphen (volle Deckung). Mehr Felder als Farben: das Skript
# wirft (kein "lief").
_KENN_STUFEN = (0, 64, 128, 192, 255)
KENNFARBEN = tuple((r, g, b) for r in _KENN_STUFEN for g in _KENN_STUFEN for b in _KENN_STUFEN if 255 in (r, g, b))
KENN_TOLERANZ = 10
# Kennleiste im Kennbild: rechts neben den Markern, je Feld (in der Reihenfolge der Felder) eine Zelle LEGENDE_ZELLE
# breit und 24 hoch; gelesen wird ihre Mitte bei y 12. Kennfarbe: das Feld wird gemessen; schwarz: das Feld gibt es,
# es ist aber nicht messbar (verschwunden, blass unter MALT_AB oder ausserhalb des Bildes; das melden andere Befunde);
# grau: kein Feld mehr. Nur im Kennbild; das normale Bild hat keine Leiste.
LEGENDE_X = MARKER_STREIFEN[2]
LEGENDE_ZELLE = 12
LEGENDE_UNGEMESSEN = (0, 0, 0)
LEGENDE_LEER = (128, 128, 128)
# Sichtbar ist ein Kernpixel, wenn das normale Bild dort in einem Kanal um mehr als SICHT_DIFF vom Grundbild abweicht
# (der Text aendert den Pixel; ein deckender Schatten, gleich welcher Farbe, laesst beide Bilder gleich). 32 liegt
# weit ueber dem Rauschen des verlustfreien Renders (0 bis 3 Stufen) und unter dem Abstand des blassesten Texts der
# Werkbank zu seinem Grund (.agenda li.erledigt, opacity .4: rund 60 Stufen).
SICHT_DIFF = 32
# Felder mit weniger Kernpixeln werden nicht beurteilt (ein Punkt, ein Pfeil); ein messbares Feld ohne ein einziges
# Kernpixel ist ein Fehler der Messung (nicht zuzuordnen).
SICHT_PIXEL_MIN = 12
# Auffaellig ist ein Feld, von dessen Kernpixeln mit Skill weniger als SICHTBAR_MIN sichtbar sind. Unverdeckter Text
# liegt bei 1,0 (jedes Kernpixel weicht ab); SICHTBAR_MIN laesst Platz fuer Kanten, an denen Kennbild und normales Bild
# einen Pixel verschieden runden, und meldet ein Feld, sobald mehr als ein Zehntel seiner Glyphen verdeckt ist. Nur
# dann misst die Probe dieselbe Folie ohne Stilblatt (Kennbild und Grundbild ohne Skill); verdeckt ist das Feld, wenn
# es ohne Skill nicht messbar war oder mit Skill um mehr als SICHTBAR_SPIEL weniger sichtbar ist als ohne. Sonst ist
# es vorbestehend.
SICHTBAR_MIN = 0.9
SICHTBAR_SPIEL = 0.05


# --- Ort des Ergebnisses ----------------------------------------------------------------------


def _name_gueltig(name: object) -> bool:
    return isinstance(name, str) and NAME.fullmatch(name) is not None


def _mandant_gueltig(mandant: object) -> bool:
    return isinstance(mandant, str) and MANDANT.fullmatch(mandant) is not None


def ergebnis_ordner(wurzel: Path, name: str, mandant: str) -> Path:
    """``<wurzel>/bildpruefung/<name>/<mandant>``: Ergebnis und Standbilder der Bildpruefung des Skills ``name`` fuer
    die Marke ``mandant`` (``allgemein``: ohne Marke). Name und Marke muessen ``grenzen.NAME`` und ``grenzen.MANDANT``
    genau erfuellen (je ein sicherer Teil eines Pfades), sonst ``ValueError``; aus einem ungueltigen Wert wird kein
    Pfad gebaut."""
    if not _name_gueltig(name):
        raise ValueError("Skill-Name erfüllt die Namensregel nicht, kein Ort für die Bildprüfung.")
    if not _mandant_gueltig(mandant):
        raise ValueError("Marke erfüllt die Namensregel nicht, kein Ort für die Bildprüfung.")
    return bildpruefung_ordner(Path(wurzel)) / name / mandant


# --- womit: woran ein Ergebnis gemessen wurde -------------------------------------------------


def _summe(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _eintraege_summe(eintraege: list[tuple[str, bytes]]) -> str:
    """sha256 hex ueber je Eintrag ``<name>\\n<laenge>\\n<bytes>\\n``."""
    summe = hashlib.sha256()
    for name, daten in eintraege:
        summe.update(f"{name}\n{len(daten)}\n".encode("utf-8") + daten + b"\n")
    return summe.hexdigest()


def _datei_lesen(pfad: Path) -> bytes:
    """Die Bytes einer Datei mit ``\\r\\n`` als ``\\n`` (ein Arbeitsbaum mit autocrlf ergibt dieselbe Summe)."""
    return Path(pfad).read_bytes().replace(b"\r\n", b"\n")


def skript_summe() -> str:
    """sha256 hex ueber ``pruefskript`` (der Text, den ``pruefskript()`` liefert), dann je Datei aus ``PRUEF_CODE`` in
    dieser Reihenfolge, je ``<name>\\n<laenge>\\n<bytes>\\n`` wie ``werkbank_summe`` (Bytes mit ``\\r\\n`` als
    ``\\n``). Keine absoluten Pfade. ``OSError``, wenn eine Datei nicht lesbar ist."""
    return _eintraege_summe([("pruefskript", pruefskript().encode("utf-8")),
                             *((name, _datei_lesen(pfad)) for name, pfad in PRUEF_CODE.items())])


def inhalt_summe() -> str:
    """sha256 hex der Bytes der Mustertexte (``probe_inhalt.json``), so wie sie gelesen werden."""
    return _summe(PROBE_INHALT_DATEI.read_bytes())


def pruefstand() -> dict[str, str]:
    """Der heutige Stand von Pruefung und Werkbank: ``{"skript": skript_summe(), "inhalt": inhalt_summe(),
    "werkbank": werkbank_summe()}`` (``skript`` deckt auch ``PRUEF_CODE``). Ein Ergebnis gilt nur, wenn es mit
    genau diesem Stand gemessen wurde.
    ``OSError``, wenn eine Datei nicht lesbar ist."""
    return {"skript": skript_summe(), "inhalt": inhalt_summe(), "werkbank": werkbank_summe()}


def werkbank_dateien() -> list[tuple[str, Path]]:
    """(Name, Pfad) je Datei, die die Seite einer Folie baut: jede Datei unter ``WERKBANK_VORLAGEN`` (rekursiv, nach
    Name sortiert, Name ``vorlagen/<relativer Pfad>`` mit ``/``), dann ``WERKBANK_CODE`` in dieser Reihenfolge.
    ``OSError``, wenn der Ordner fehlt oder leer ist."""
    ordner = Path(WERKBANK_VORLAGEN)
    if not ordner.is_dir():
        raise FileNotFoundError("Der Ordner vorlagen der Werkbank fehlt.")
    vorlagen = sorted((f"vorlagen/{p.relative_to(ordner).as_posix()}", p) for p in ordner.rglob("*") if p.is_file())
    if not vorlagen:
        raise FileNotFoundError("Der Ordner vorlagen der Werkbank ist leer.")
    return [*vorlagen, *((name, Path(pfad)) for name, pfad in WERKBANK_CODE.items())]


def werkbank_summe() -> str:
    """sha256 hex ueber je Datei aus ``werkbank_dateien`` ``<name>\\n<laenge>\\n<bytes>\\n``. Die Bytes mit
    ``\\r\\n`` als ``\\n`` (ein Arbeitsbaum mit autocrlf ergibt dieselbe Summe), die Laenge die der so
    gelesenen Bytes. Keine absoluten Pfade. ``OSError``, wenn eine Datei nicht lesbar ist."""
    return _eintraege_summe([(name, _datei_lesen(pfad)) for name, pfad in werkbank_dateien()])


def marke_summe(marke: dict | None, skill: Skill) -> str:
    """sha256 hex der Werte, mit denen die Probe-Folien des Skills wirklich gerendert werden:
    ``huelle.marke_mit_skill(marke, skill)`` (die Marke, wo ihre Werte gueltig sind, sonst die Ersatzwerte des
    Skills) in kanonischer JSON-Form (sortierte Schluessel, ``ensure_ascii=False``, ohne Leerraum). Das steht in
    ``womit.marke``; ``bild_freigabe(..., mandant=..., marke=...)`` rechnet sie je Skill selbst und vergleicht."""
    wirksam = marke_mit_skill(marke if isinstance(marke, dict) else {}, skill)
    return _summe(_kanonisch(wirksam).encode("utf-8"))


def _kanonisch(werte: dict) -> str:
    """Kanonische JSON-Form: sortierte Schluessel, ``ensure_ascii=False``, ohne Leerraum, Fremdes als ``str``."""
    return json.dumps(dict(werte), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def ersatzwerte_wirken(marke: dict | None, skill: Skill) -> bool:
    """Aendern die Ersatzwerte des Skills die Werte der Marke? ``huelle.marke_mit_skill(marke, skill)`` (dieselbe
    Funktion und dieselben Werte, mit denen gerendert wird) ungleich den Werten der Marke, wie sie gegeben sind; eine
    Marke, die kein dict ist (``allgemein``: ``None``), gilt als leer, dort wirken die Ersatzwerte also immer. Nur wenn
    nicht, rendert die Probe keinen Render A, und nur dann kann ein Skill mit leerem Stilblatt ohne Ergebnis frei
    sein. Verglichen wird die kanonische JSON-Form beider Seiten (wie in ``marke_summe``), nie ``!=`` der Objekte des
    Aufrufers: eine dict-Unterklasse mit eigenem ``__eq__`` koennte sonst „gleich“ sagen und den Render A sparen.
    Wirft, wenn ``skill`` kein lesbares ``aussehen`` hat; die Aufrufer fangen das."""
    gegeben = marke if isinstance(marke, dict) else {}
    return _kanonisch(marke_mit_skill(gegeben, skill)) != _kanonisch(gegeben)


def womit_berechnen(marke: dict | None, skill: Skill) -> dict[str, str]:
    """``womit`` eines Ergebnisses: Skript, Probe-Inhalt, Werkbank (``werkbank_summe``) und
    ``marke_summe(marke, skill)``. Ohne Namen, Pfade und Zeiten. ``OSError``, wenn eine Datei nicht lesbar ist."""
    return {**pruefstand(), "marke": marke_summe(marke, skill)}


# --- Quadrate und Bereiche --------------------------------------------------------------------


def ist_gesetzt(rgb: tuple[int, int, int], farbe: str) -> bool:
    """Ist der Pixel ``rgb`` (aus dem kodierten Video) ein gesetztes Quadrat der Farbe ``farbe``?

    ``"magenta"``: r >= 200, g <= 90, b >= 200; ``"gruen"``: r <= 90, g >= 200, b <= 90.
    Andere Farbe: ``ValueError``."""
    if farbe not in _FARBEN:
        raise ValueError(f"Unbekannte Markerfarbe {farbe!r}.")
    return all(unten <= kanal <= oben for kanal, (unten, oben) in zip(rgb, _FARBEN[farbe], strict=True))


def bereich_gleich(a: bytes, b: bytes) -> bool:
    """Zeigen zwei Bereiche (rgb24, gleiche Groesse) dasselbe? Gleich heisst: hoechstens ``RAHMEN_ANTEIL_MAX`` der
    Pixel haben in einem Kanal einen Abstand ueber ``RAHMEN_KANAL_TOLERANZ``. Ungleiche Laenge, leer oder keine
    ganzen Pixel: ``False``."""
    if len(a) != len(b) or not a or len(a) % 3:
        return False
    if a == b:
        return True
    grenze = len(a) // 3 * RAHMEN_ANTEIL_MAX + 1e-9
    abweichend = 0
    for i in range(0, len(a), 3):
        if (abs(a[i] - b[i]) > RAHMEN_KANAL_TOLERANZ or abs(a[i + 1] - b[i + 1]) > RAHMEN_KANAL_TOLERANZ
                or abs(a[i + 2] - b[i + 2]) > RAHMEN_KANAL_TOLERANZ):
            abweichend += 1
            if abweichend > grenze:                 # dasselbe Urteil, nur frueher (das ganze Bild ist gross)
                return False
    return True


# --- Sichtbarkeit je Textfeld -----------------------------------------------------------------


class SichtFehler(ValueError):
    """Die Sichtbarkeit laesst sich aus den drei Bildern nicht bestimmen (Kennleiste unlesbar, ein Feld nicht
    zuzuordnen, falsche Laenge). Fail-closed: die Folie gilt als nicht geprueft."""


# Je Kanalwert die Stufe der Kennfarben (1 bis 5), 0 ausserhalb jeder Toleranz
_STUFE = bytes(next((n + 1 for n, s in enumerate(_KENN_STUFEN) if abs(v - s) <= KENN_TOLERANZ), 0) for v in range(256))
_KENN_NR = {tuple(_KENN_STUFEN.index(k) + 1 for k in farbe): i for i, farbe in enumerate(KENNFARBEN)}
_VOLL_STUFE = bytes([len(_KENN_STUFEN)])     # Stufe von 255; jede Kennfarbe hat sie in mindestens einem Kanal


def _ganz_laenge() -> int:
    return sum(b * h * 3 for _, _, b, h in BILD_OHNE_STREIFEN)


def _nah(rgb: tuple[int, int, int], farbe: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= KENN_TOLERANZ for a, b in zip(rgb, farbe, strict=True))


def kennleiste_lesen(kenn: bytes) -> list[bool]:
    """Die Felder aus der Kennleiste des Kennbilds (``kenn``: das ganze Bild ohne die Markerleiste wie
    ``BILD_OHNE_STREIFEN``): je Feld ``True`` (gemessen, Zelle in seiner Kennfarbe) oder ``False`` (nicht messbar,
    schwarz), bis zur ersten grauen Zelle; danach nur noch grau. Jede andere Farbe: ``SichtFehler``."""
    x0, y0, breite, hoehe = BILD_OHNE_STREIFEN[0]
    if len(kenn) != _ganz_laenge():
        raise SichtFehler("Das Kennbild hat nicht die Groesse des Bildes.")
    felder: list[bool] = []
    ende = False
    for nr, farbe in enumerate(KENNFARBEN):
        x = LEGENDE_X + nr * LEGENDE_ZELLE + LEGENDE_ZELLE // 2 - x0
        j = ((12 - y0) * breite + x) * 3
        rgb = (kenn[j], kenn[j + 1], kenn[j + 2])
        if _nah(rgb, LEGENDE_LEER):
            ende = True
        elif ende:
            raise SichtFehler(f"Kennleiste: Zelle {nr + 1} steht nach dem Ende.")
        elif _nah(rgb, farbe):
            felder.append(True)
        elif _nah(rgb, LEGENDE_UNGEMESSEN):
            felder.append(False)
        else:
            raise SichtFehler(f"Kennleiste: Zelle {nr + 1} hat keine erwartete Farbe.")
    return felder


def sichtbarkeit(kenn: bytes, normal: bytes, grund: bytes) -> list[tuple[int, int] | None]:
    """Je Textfeld (Reihenfolge der Kennleiste) ``(kernpixel, sichtbar)`` oder ``None`` (nicht messbar).

    Alle drei Bilder sind das ganze Bild ohne die Markerleiste (``BILD_OHNE_STREIFEN``) aus Renders derselben Seite:
    ``kenn`` das Kennbild, ``normal`` das normale Bild, ``grund`` das Grundbild. Gezaehlt wird unterhalb der
    Markerleiste (der zweite Bereich; im ersten steht die Kennleiste): Kernpixel des Felds i sind die Pixel des
    Kennbilds in Kennfarbe i (``KENN_TOLERANZ``), sichtbar ist ein Kernpixel, wenn ``normal`` dort in einem Kanal um
    mehr als ``SICHT_DIFF`` von ``grund`` abweicht. ``SichtFehler``, wenn ein Bild nicht die Groesse hat, die
    Kennleiste unlesbar ist, kein Feld messbar ist oder ein messbares Feld kein Kernpixel hat."""
    if not all(isinstance(b, (bytes, bytearray)) and len(b) == _ganz_laenge() for b in (kenn, normal, grund)):
        raise SichtFehler("Ein Bild der Sichtbarkeit hat nicht die Groesse des Bildes.")
    felder = kennleiste_lesen(kenn)
    if not any(felder):
        raise SichtFehler("Kein Textfeld ist messbar.")
    start = BILD_OHNE_STREIFEN[0][2] * BILD_OHNE_STREIFEN[0][3] * 3
    k, c, g = bytes(kenn[start:]), bytes(normal[start:]), bytes(grund[start:])
    ebenen = [k[i::3].translate(_STUFE) for i in range(3)]
    kandidaten: set[int] = set()
    for ebene in ebenen:                     # jede Kennfarbe hat in einem Kanal die Stufe 255
        p = ebene.find(_VOLL_STUFE)
        while p != -1:
            kandidaten.add(p)
            p = ebene.find(_VOLL_STUFE, p + 1)
    kern = [0] * len(felder)
    sicht = [0] * len(felder)
    for p in kandidaten:
        nr = _KENN_NR.get((ebenen[0][p], ebenen[1][p], ebenen[2][p]))
        if nr is None or nr >= len(felder) or not felder[nr]:
            continue
        kern[nr] += 1
        j = 3 * p
        if (abs(c[j] - g[j]) > SICHT_DIFF or abs(c[j + 1] - g[j + 1]) > SICHT_DIFF
                or abs(c[j + 2] - g[j + 2]) > SICHT_DIFF):
            sicht[nr] += 1
    werte: list[tuple[int, int] | None] = []
    for nr, gemessen in enumerate(felder):
        if gemessen and kern[nr] == 0:
            raise SichtFehler(f"Textfeld {nr + 1} ist im Kennbild nicht zu finden.")
        werte.append((kern[nr], sicht[nr]) if gemessen else None)
    return werte


def _anteil(wert: tuple[int, int] | None) -> float | None:
    """Sichtbarer Anteil eines Felds, ``None``, wenn es nicht messbar ist oder zu wenige Kernpixel hat."""
    if wert is None or wert[0] < SICHT_PIXEL_MIN:
        return None
    return wert[1] / wert[0]


def auffaellige_felder(mit: list[tuple[int, int] | None]) -> list[int]:
    """Nummern (ab 0) der Felder, von denen mit Skill weniger als ``SICHTBAR_MIN`` sichtbar ist."""
    return [nr for nr, wert in enumerate(mit) if (a := _anteil(wert)) is not None and a < SICHTBAR_MIN]


def verdeckte_felder(mit: list[tuple[int, int] | None], ohne: list[tuple[int, int] | None] | None) -> list[int]:
    """Nummern (ab 0) der auffaelligen Felder (``auffaellige_felder``), die der Skill verdeckt: ohne Skill nicht
    messbar (oder nicht gemessen) oder ohne Skill um mehr als ``SICHTBAR_SPIEL`` sichtbarer. ``SichtFehler``, wenn
    ``ohne`` eine andere Zahl Felder nennt (dann ist es nicht dieselbe Seite)."""
    if ohne is not None and len(ohne) != len(mit):
        raise SichtFehler("Mit und ohne Stilblatt hat die Folie verschieden viele Textfelder.")
    verdeckt = []
    for nr in auffaellige_felder(mit):
        a_mit = _anteil(mit[nr])
        a_ohne = None if ohne is None else _anteil(ohne[nr])
        if a_ohne is None or (a_mit is not None and a_mit < a_ohne - SICHTBAR_SPIEL):
            verdeckt.append(nr)
    return verdeckt


def kleinster_anteil(werte: list[tuple[int, int] | None]) -> float | None:
    """Der kleinste sichtbare Anteil der beurteilten Felder, auf drei Stellen; ``None``, wenn keins beurteilt ist."""
    anteile = [a for w in werte if (a := _anteil(w)) is not None]
    return round(min(anteile), 3) if anteile else None


# --- das Pruefskript --------------------------------------------------------------------------

# Lesbare Quelle des Skripts. Die Werte in __GROSS__ setzt ``pruefskript`` aus Python ein (nie doppelt geschrieben).
# Kein "</" im Skript, sonst endete das <script> der Folie zu frueh.
_SKRIPT_QUELLE = r"""
/* Pruefskript der Probe-Folie (Bildpruefung, zweite Stufe nach der Textpruefung des Stilblatts).

   Laeuft, wenn die Schriften geladen sind. Misst den Endzustand aller Animationen: jede Animation steht sofort an
   ihrem Ende, ihr fill bleibt (so zeigt ein Stilblatt, das eine Einblendung der Werkbank ersetzt und dabei auf der
   blassen Grundstufe endet, blassen Text). Danach setzt es in #szene oben links sechs Quadrate 24 x 24: je Befund
   Magenta, zuletzt "lief" in Gruen. Jede Ausnahme laesst alle Quadrate weg; ohne "lief" gilt die Folie als nicht
   geprueft. Gelesen werden die Quadrate aus dem gerenderten Video (bildpruefung.py, probe.py).

   Welche Art Folie es ist, steht im HTML: das Attribut STILBLATT_ATTRIBUT an #szene, gesetzt von probe.py.

   "nein" (Vergleichsrender ohne Skill, oder ein Skill ohne Stilblatt): einmal messen, absolut.
   - ueberlauf: ein Kasten der Vorlagen ist innen um mehr als UEBERLAUF_SPIEL px hoeher oder breiter als aussen.
   - ausserhalb: ein Textelement liegt nicht ganz im Bild (RAND px Spiel), hat Breite oder Hoehe 0, ist blass
     (Produkt der opacity bis zur Wurzel des Dokuments unter OPAZITAET_MIN) oder nicht sichtbar (visibility).
   - verdeckt: an der Mitte oder an einer der vier um EINZUG eingerueckten Ecken liegt zuoberst eine Ebene, die
     malt und weder das Element noch ein Nachfahre noch ein Vorfahre ist.
   - kontrast: Kontrast (WCAG) der sichtbaren Schrift gegen den sichtbaren Grund unter KONTRAST_MIN; Schrift und
     Grund werden Schicht fuer Schicht wie im Browser gemischt (Alpha der Farben, opacity jedes Elements). Liegt
     auf dem Weg ein background-image, ist der Kontrast nicht bestimmbar: das gilt als durchgefallen.
   - rahmen: bleibt aus (es gibt nichts zu vergleichen).

   "ja": das Stilblatt des Skills steht als eigenes Stilelement mit der id SKILL_STIL_ID am Ende des Kopfs, nach dem
   Stil der Werkbank. In der Seite steht es nur kodiert an #szene; angelegt hat es das Lade-Skript der Huelle, das vor
   diesem Skript laeuft (so uebersteht es, dass HyperFrames die Bloecke im Kopf umschreibt). Gesucht wird es nur ueber
   diese id, nie ueber seinen Inhalt; kein anderer Block wird abgeschaltet. Es muss genau ein Element mit dieser id
   geben, sonst wirft das Skript (ein zweiter Block bliebe beim Abschalten aktiv). Jedes
   Element wird zweimal in derselben Seite gemessen: erst mit abgeschaltetem Block (disabled), dann wieder mit ihm.
   Ein Befund ist nur gesetzt, wenn der Skill ein Element schlechter macht, als es ohne ihn ist. Schlechter heisst
   auch Lage und Sichtbarkeit, nicht nur Kontrast:
   - ueberlauf: ein Kasten laeuft mit Skill um mehr als UEBERLAUF_SPIEL px ueber und um mehr als UEBERLAUF_SPIEL px
     weiter als ohne (je Achse).
   - ausserhalb: Text liegt mit Skill ausserhalb des Bildes oder ist blass, ohne Skill nicht (aus dem Bild geschoben,
     blass gemacht). Ebenso Text, der ohne Skill vergleichbar ist und mit Skill verschwindet: kein Kasten, display
     none, nicht sichtbar oder Produkt der opacity unter MALT_AB (unsichtbar gemacht). Beides auch bei gleichem
     Kontrast.
   - verdeckt: mit Skill verdeckt, ohne nicht (verdeckt gemacht), auch bei gleichem Kontrast. Ebenso, wenn auf ein
     Textelement mit Skill ein Eingriff wirkt, den es ohne Skill nicht gibt: eine Ebene, die malt, ohne dass
     elementsFromPoint sie sieht (box-shadow, outline, text-shadow, filter, backdrop-filter, mix-blend-mode,
     clip-path, mask, ::before und ::after mit Inhalt), und deren gemalte Flaeche das Textelement schneidet, je
     Art (eingriffQuellen): ein Schatten nur fremden Text (nicht das eigene Element, nicht seine Nachfahren; ein
     aeusserer nur ausserhalb des eigenen Kastens), ein Umriss jeden Text in seinem Ring, ein Textschatten jeden Text
     um den eigenen, Filter, Mischmodus, Beschnitt, Maske und Pseudo-Element den eigenen Inhalt immer und fremden
     Text im Kasten (der Filter um seine Unschaerfe weiter, ein absolutes Pseudo-Element im ganzen Bild), der
     Hintergrundfilter nur fremden Text im Kasten. Verglichen werden die Eingriffe je Textelement als Kennungen
     (Element, Art, Wert): ein Eingriff der Werkbank steht in beiden Zustaenden und zaehlt nicht.
   - kontrast: mit Skill unter KONTRAST_MIN, und ohne nicht darunter oder mit Skill um mehr als KONTRAST_SPIEL
     niedriger. Nicht bestimmbar mit Skill ist ein Befund, ausser alle Eingaben (Schriftfarbe, Gruende, opacity)
     sind in beiden Zustaenden gleich.
   - Kein Vergleichswert: ist ein Element ohne Skill kein vergleichbares Textelement (kein Kasten, display none,
     nicht sichtbar, Produkt der opacity unter MALT_AB oder kein eigener Text), mit Skill aber eines, wird es fuer
     alle Befunde absolut gemessen wie in einer Folie "nein". Ebenso ein Kasten, den es ohne Skill nicht gibt.
   - rahmen: ein Element im Rahmen der Werkbank (RAHMEN) aendert mit Skill sein Rechteck um mehr als RAHMEN_SPIEL px
     oder eine der RAHMEN_EIGENSCHAFTEN.
   Die Menge der Elemente ist dieselbe in beiden Zustaenden (eine feste Liste, Text in einem der beiden zaehlt).

   Ein Textelement ist ein Element unter .wurzel mit eigenem, nicht leerem Textknoten, mit mindestens einem
   Rechteck, nicht selbst ganz durchsichtig und kein Marker; der Rahmen der Werkbank zaehlt mit. Gemessen werden
   Elemente, nie ::before oder ::after: Text aus Pseudo-Elementen haelt allein die Textpruefung fern.
   Findet das Skript kein Textelement, oder fehlt der Block, obwohl die Folie mit ihm gerendert wurde, wirft es:
   dann fehlt "lief".

   Messbilder (Attribut MESSBILD_ATTRIBUT an #szene, nur in den zusaetzlichen Renders der Sichtbarkeit; ohne das
   Attribut aendert dieser Teil nichts): keine Befunde, nur "lief". Textfelder sind alle Elemente unter .wurzel mit
   eigenem Text (kein Marker), in fester Reihenfolge; messbar ist ein Feld, das im Endzustand ein Textelement ist,
   nicht verschwunden (MALT_AB) und ganz im Bild. "kenn": jedes messbare Feld in seiner Kennfarbe, jedes andere
   durchsichtig, und KENN_STIL nimmt alles weg, was ueber oder um Text malen kann, ohne das Layout zu aendern; dazu
   die Kennleiste. "grund": die Fuellung der Glyphen jedes Felds durchsichtig, sonst alles wie im normalen Bild.
   Beide bleiben bis zum Ende der Seite gesetzt. */
(function () {
  "use strict";

  var KONTRAST_MIN = __KONTRAST_MIN__;          // aus stilblatt.py
  var UEBERLAUF_SPIEL = __UEBERLAUF_SPIEL__;    // px
  var KONTRAST_SPIEL = __KONTRAST_SPIEL__;
  var RAHMEN_SPIEL = __RAHMEN_SPIEL__;          // px
  var MARKER = __MARKER__;                      // Name -> Mitte x des Quadrats (Mitte y ist 12), aus bildpruefung.py
  var BEFUNDE = __BEFUNDE__;                    // die fuenf Befunde in fester Reihenfolge
  var MARKER_KLASSE = "__MARKER_KLASSE__";      // kein Stilblatt kann diese Klasse ansprechen
  var SKILL_STIL_ID = "__SKILL_STIL_ID__";
  var STILBLATT_ATTRIBUT = "__STILBLATT_ATTRIBUT__";
  var BREITE = __BREITE__;
  var HOEHE = __HOEHE__;
  var RAHMEN = __RAHMEN__;
  var RAHMEN_EIGENSCHAFTEN = __RAHMEN_EIGENSCHAFTEN__;
  var MESSBILD_ATTRIBUT = "__MESSBILD_ATTRIBUT__";
  var KENNFARBEN = __KENNFARBEN__;              // je Textfeld eine Farbe, aus bildpruefung.py
  var LEGENDE_X = __LEGENDE_X__;                // px: Kennleiste rechts neben den Markern
  var LEGENDE_ZELLE = __LEGENDE_ZELLE__;        // px je Feld
  var LEGENDE_UNGEMESSEN = "__LEGENDE_UNGEMESSEN__";
  var LEGENDE_LEER = "__LEGENDE_LEER__";
  var MAGENTA = "#FF00FF";
  var GRUEN = "#00FF00";
  var RAND = 1;                               // ausserhalb: so viele px Spiel am Bildrand
  var OPAZITAET_MIN = 0.6;                    // ausserhalb: blasser ist Text nicht mehr sicher lesbar
  var MALT_AB = 0.05;                         // blasser malt eine Ebene nicht, und Text gilt als verschwunden
  var EINZUG = 4;                             // verdeckt: Ecken so viele px nach innen

  // Ueberlauf: dieselben Kaesten wie in Task 7
  var UEBERLAUF = ".schritt,.bewegung,.inhalt,.kopf,.unter,.zahlzeile,.zitat,.von,.punkte li,.spalte," +
    ".agenda li,.codekarte,.ausgang,.bildschirm";

  // Endzustand fuer die Dauer der Messung: jede Animation sofort am Ende, fill bleibt; keine Uebergaenge; jedes
  // Element zaehlt beim Punkttest. Ausnahme: der Zoom der Werkbank (.bewegung.zoom) ist eine Kamerafahrt ueber die
  // ganze Folie, die kein Stilblatt erreicht; an seinem Ende (scale 1.04) liefe jede Folie ueber .schritt hinaus.
  // Er bleibt fuer die Messung am Anfang.
  var ENDZUSTAND =
    ".wurzel *, .wurzel *::before, .wurzel *::after {" +
    " animation-duration:0s!important; animation-delay:0s!important;" +
    " animation-iteration-count:1!important; animation-play-state:running!important;" +
    " transition:none!important; pointer-events:auto!important; }" +
    " .wurzel .bewegung.zoom { animation-name:none!important; }";

  function stil(e) {
    return window.getComputedStyle(e);
  }

  // Eine berechnete Zahl; was keine endliche Zahl ist, bricht die Messung ab (dann kein "lief").
  function zahl(text) {
    var z = parseFloat(text);
    if (!isFinite(z)) {
      throw new Error("keine Zahl");
    }
    return z;
  }

  // Berechnete Farbe "rgb(r, g, b)" oder "rgba(r, g, b, a)" (auch mit Leerzeichen und /) als [r, g, b, a];
  // jede andere Form: null (wer sie bekommt, entscheidet zur sicheren Seite).
  function farbe(text) {
    var m = /^rgba?\(\s*([0-9.]+)[\s,]+([0-9.]+)[\s,]+([0-9.]+)\s*(?:[,\/]\s*([0-9.]+)(%?)\s*)?\)$/.exec(
      String(text).trim());
    if (m === null) {
      return null;
    }
    var a = m[4] === undefined ? 1 : parseFloat(m[4]) / (m[5] === "%" ? 100 : 1);
    var werte = [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), Math.max(0, Math.min(1, a))];
    for (var i = 0; i < 4; i++) {
      if (!isFinite(werte[i])) {
        return null;
      }
    }
    return werte;
  }

  function istMarker(e) {
    return e.classList !== undefined && e.classList.contains(MARKER_KLASSE);
  }

  // Hat e einen eigenen Textknoten, der nicht nur Leerraum ist?
  function eigenerText(e) {
    for (var n = e.firstChild; n !== null; n = n.nextSibling) {
      if (n.nodeType === 3 && n.nodeValue.trim() !== "") {
        return true;
      }
    }
    return false;
  }

  // Produkt der opacity von e und allen Vorfahren bis zur Wurzel des Dokuments
  function opazitaet(e) {
    var p = 1;
    for (var k = e; k !== null; k = k.parentElement) {
      p *= zahl(stil(k).opacity);
    }
    return p;
  }

  // Ein Textelement: eigener Text, mindestens ein Rechteck, nicht selbst ganz durchsichtig, kein Marker. Der Rahmen
  // zaehlt mit; dieselbe Regel in beiden Zustaenden.
  function istTextElement(e, s, rechtecke) {
    return !istMarker(e) && eigenerText(e) && rechtecke > 0 && zahl(s.opacity) !== 0;
  }

  // --- ausserhalb ---------------------------------------------------------------------------------

  // r: Rechteck des Elements, w: Rechteck der Wurzel (das Bild), s: sein Stil, produkt: Produkt der opacity
  function ausserhalb(r, w, s, produkt) {
    if (r.width <= 0 || r.height <= 0) {
      return true;
    }
    var x = r.left - w.left;
    var y = r.top - w.top;
    if (x < -RAND || y < -RAND || x + r.width > BREITE + RAND || y + r.height > HOEHE + RAND) {
      return true;
    }
    if (produkt < OPAZITAET_MIN) {
      return true;
    }
    return s.visibility !== "visible";
  }

  // --- verdeckt -----------------------------------------------------------------------------------

  // Malt k an seiner Stelle etwas? Unsichtbare Ebenen (etwa die Blende mit opacity 0) malen nicht.
  function malt(k) {
    var s = stil(k);
    if (s.visibility !== "visible" || opazitaet(k) < MALT_AB) {
      return false;
    }
    var art = k.tagName.toLowerCase();
    if (art === "img" || art === "svg" || art === "canvas" || art === "video") {
      return true;
    }
    var grund = farbe(s.backgroundColor);
    if (grund === null || grund[3] > 0 || s.backgroundImage !== "none") {
      return true;                            // eine Farbe, die nicht lesbar ist, gilt als malend
    }
    var seiten = ["Top", "Right", "Bottom", "Left"];
    for (var i = 0; i < seiten.length; i++) {
      var linie = farbe(s["border" + seiten[i] + "Color"]);
      if (zahl(s["border" + seiten[i] + "Width"]) > 0 && (linie === null || linie[3] > 0)) {
        return true;
      }
    }
    return eigenerText(k);
  }

  // Die oberste Ebene am Punkt, die malt und kein Marker ist; null, wenn keine
  function obersteMalende(x, y) {
    var liste = document.elementsFromPoint(x, y);
    for (var i = 0; i < liste.length; i++) {
      if (!istMarker(liste[i]) && malt(liste[i])) {
        return liste[i];
      }
    }
    return null;
  }

  function verdeckt(e, r) {
    var dx = Math.min(EINZUG, r.width / 2);
    var dy = Math.min(EINZUG, r.height / 2);
    var punkte = [[r.left + r.width / 2, r.top + r.height / 2],
                  [r.left + dx, r.top + dy], [r.right - dx, r.top + dy],
                  [r.left + dx, r.bottom - dy], [r.right - dx, r.bottom - dy]];
    for (var i = 0; i < punkte.length; i++) {
      var oben = obersteMalende(punkte[i][0], punkte[i][1]);
      // Vorfahren verdecken ihren eigenen Text nicht (an eingerueckten Ecken liefern Zeilenkaesten oft die Eltern)
      if (oben !== null && oben !== e && !e.contains(oben) && !oben.contains(e)) {
        return true;
      }
    }
    return false;
  }

  // --- Eingriffe: was malt, ohne dass elementsFromPoint es sieht ------------------------------------

  function gesetzt(wert) {
    return wert !== undefined && wert !== null && wert !== "" && wert !== "none" && wert !== "normal";
  }

  // Summe der Betraege aller px-Werte eines berechneten Werts: Versatz, Unschaerfe und Ausdehnung zusammen
  function pxSumme(text) {
    var summe = 0;
    var werte = pxWerte(text);
    for (var i = 0; i < werte.length; i++) {
      summe += Math.abs(werte[i]);
    }
    return summe;
  }

  // Die px-Werte eines berechneten Werts in ihrer Reihenfolge
  function pxWerte(text) {
    var werte = [];
    var muster = /(-?[0-9.]+(?:e-?[0-9]+)?)px/g;
    var m = muster.exec(String(text));
    while (m !== null) {
      werte.push(zahl(m[1]));
      m = muster.exec(String(text));
    }
    return werte;
  }

  function erweitert(r, d) {
    return {"left": r.left - d, "top": r.top - d, "right": r.right + d, "bottom": r.bottom + d};
  }

  function schneidet(a, b) {
    return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  }

  // Liegt b ganz in a?
  function enthalten(a, b) {
    return a.left <= b.left && b.right <= a.right && a.top <= b.top && b.bottom <= a.bottom;
  }

  function vereint(a, b) {
    if (a === null) {
      return b;
    }
    return {"left": Math.min(a.left, b.left), "top": Math.min(a.top, b.top), "right": Math.max(a.right, b.right),
            "bottom": Math.max(a.bottom, b.bottom)};
  }

  // Kennung ohne Farben: eine andere Farbe (Marke, Ersatzwerte, color des Skills ueber currentColor) ist kein neuer
  // Eingriff; ob Farbe Text verdeckt, misst die Sichtbarkeit am Bild.
  function ohneFarbe(wert) {
    // \x29: die schliessende Klammer
    return String(wert).replace(/(?:rgba?|hsla?|color|oklch|oklab|lab|lch)\([^\x29]*\)/g, "f");
  }

  // Die Flaeche, die die Schatten eines berechneten box-shadow oder text-shadow malen: je Lage das Rechteck r um den
  // Versatz verschoben und um Unschaerfe und Ausdehnung (nur box-shadow) erweitert, alle Lagen vereint; ein Schatten
  // nach innen (inset) malt im Kasten r. {flaeche: null, wenn keine Lage etwas malt; innen: eine Lage nach innen}
  function schattenFlaeche(r, wert, mitAusdehnung) {
    var lagen = ohneFarbe(wert).split(",");
    var flaeche = null;
    var innen = false;
    for (var i = 0; i < lagen.length; i++) {
      var z = pxWerte(lagen[i]);
      if (/\binset\b/.test(lagen[i])) {
        innen = true;
        flaeche = vereint(flaeche, r);
        continue;
      }
      var x = z.length > 0 ? z[0] : 0;
      var y = z.length > 1 ? z[1] : 0;
      var d = Math.abs(z.length > 2 ? z[2] : 0) + (mitAusdehnung && z.length > 3 ? z[3] : 0);
      var lage = {"left": r.left + x - d, "top": r.top + y - d, "right": r.right + x + d, "bottom": r.bottom + y + d};
      if (lage.left < lage.right && lage.top < lage.bottom) {
        flaeche = vereint(flaeche, lage);
      }
    }
    return {"flaeche": flaeche, "innen": innen};
  }

  // Der Kasten r ohne die abgerundeten Ecken: dort malt ein aeusserer Schatten nicht
  function ohneEcken(r, s) {
    var rund = Math.max(zahl(s.borderTopLeftRadius), zahl(s.borderTopRightRadius), zahl(s.borderBottomLeftRadius),
                        zahl(s.borderBottomRightRadius));
    var k = erweitert(r, -rund);
    return k.left < k.right && k.top < k.bottom ? k : null;
  }

  // Je Element jede Ebene, die ueber oder um Text malen kann: {nr, kennung, flaeche, loch, selbst}. Ein Textfeld
  // zaehlt zu einer Ebene, wenn ihre gemalte Flaeche es schneidet und es nicht ganz im Loch liegt (dort malt sie
  // nicht); selbst sagt, wie das Element der Ebene und seine Nachfahren zaehlen: "frei" nie (die Ebene liegt unter
  // ihnen), "immer" (die Ebene veraendert sie selbst), "flaeche" wie jedes andere Feld. Die Malreihenfolge wertet
  // die Pruefung nicht aus: auch was ueber der Ebene liegt, zaehlt, wenn es in ihrer Flaeche liegt.
  function eingriffQuellen(alle, w) {
    var quellen = [];
    function dazu(nr, art, wert, flaeche, loch, selbst) {
      quellen.push({"nr": nr, "kennung": nr + "|" + art + "|" + ohneFarbe(wert), "flaeche": flaeche, "loch": loch,
                    "selbst": selbst});
    }
    for (var i = 0; i < alle.length; i++) {
      var e = alle[i];
      if (istMarker(e)) {
        continue;
      }
      var s = stil(e);
      var r = e.getBoundingClientRect();
      if (gesetzt(s.boxShadow)) {
        // aussen: nur ausserhalb des Kastens, unter Hintergrund und Inhalt des Elements; nach innen: im Kasten ueber
        // dem Hintergrund, unter dem Inhalt. Beides deckt nur, was vor dem Element gemalt wurde, nie seinen Inhalt.
        var schatten = schattenFlaeche(r, s.boxShadow, true);
        dazu(i, "box-shadow", s.boxShadow, schatten.flaeche, schatten.innen ? null : ohneEcken(r, s), "frei");
      }
      if (gesetzt(s.outlineStyle) && zahl(s.outlineWidth) > 0) {
        // ein Ring zwischen Versatz und Versatz plus Breite, ueber allem im Stapel, auch ueber dem eigenen Inhalt
        var versatz = zahl(s.outlineOffset);
        var innenRand = erweitert(r, versatz);
        var umriss = s.outlineStyle + " " + s.outlineWidth + " " + s.outlineOffset + " " + s.outlineColor;
        dazu(i, "outline", umriss, erweitert(r, versatz + zahl(s.outlineWidth)),
             innenRand.left < innenRand.right && innenRand.top < innenRand.bottom ? innenRand : null, "flaeche");
      }
      if (gesetzt(s.textShadow) && eigenerText(e)) {
        // malt nur um eigenen Text (Nachfahren haben ihren eigenen Wert); je Zeile vor ihrem Text, also auch ueber
        // eine fruehere Zeile desselben Elements
        dazu(i, "text-shadow", s.textShadow, schattenFlaeche(r, s.textShadow, false).flaeche, null, "flaeche");
      }
      // Filter, Mischmodus, Beschnitt und Maske veraendern das Element samt Inhalt; der Filter malt um seine
      // Unschaerfe weiter. Der Hintergrundfilter wirkt nur auf das, was hinter dem Kasten liegt. Alle machen das
      // Element zu einem eigenen Stapel, der damit ueber Text in seinem Kasten rutschen kann.
      var flaechig = [["filter", s.filter, 3, "immer"], ["backdrop-filter", s.backdropFilter, 0, "frei"],
                      ["mix-blend-mode", s.mixBlendMode, 0, "immer"], ["clip-path", s.clipPath, 0, "immer"],
                      ["mask", s.maskImage, 0, "immer"], ["webkit-mask", s.webkitMaskImage, 0, "immer"]];
      for (var j = 0; j < flaechig.length; j++) {
        if (gesetzt(flaechig[j][1])) {
          dazu(i, flaechig[j][0], flaechig[j][1], erweitert(r, flaechig[j][2] * pxSumme(flaechig[j][1])), null,
               flaechig[j][3]);
        }
      }
      var pseudo = ["::before", "::after"];
      for (var k = 0; k < pseudo.length; k++) {
        var p = window.getComputedStyle(e, pseudo[k]);
        if (gesetzt(p.content) && p.display !== "none" && p.visibility === "visible") {
          // Kennung nur aus Inhalt und Art der Lage, ohne px-Werte: verschiebt der Skill das Layout (border-style
          // none), aendern sich die berechneten Lagen der Werkbank-Striche, ohne dass etwas Neues malt. Die Lage
          // eines absolut gesetzten Pseudo-Elements gibt der Browser nicht heraus: dann gilt das ganze Bild.
          var frei = p.position === "absolute" || p.position === "fixed";
          var lage = [p.content, p.display, p.position, p.zIndex].join(";");
          dazu(i, pseudo[k], lage, frei ? {"left": w.left, "top": w.top, "right": w.left + BREITE,
                                           "bottom": w.top + HOEHE} : erweitert(r, 0), null, "immer");
        }
      }
    }
    return quellen;
  }

  // Wirkt die Ebene q (am Element quelle) auf das Textelement e mit dem Rechteck r?
  function wirkt(q, quelle, e, r) {
    var eigen = quelle === e || quelle.contains(e);
    if (eigen && q.selbst !== "flaeche") {
      return q.selbst === "immer";
    }
    return q.flaeche !== null && schneidet(q.flaeche, r) && (q.loch === null || !enthalten(q.loch, r));
  }

  // Die Kennungen der Eingriffe, die auf das Textelement e (Rechteck r) wirken, sortiert
  function eingriffe(e, r, quellen, alle) {
    var liste = [];
    for (var i = 0; i < quellen.length; i++) {
      if (wirkt(quellen[i], alle[quellen[i].nr], e, r)) {
        liste.push(quellen[i].kennung);
      }
    }
    return liste.sort();
  }

  // Gibt es mit Skill einen Eingriff, den es ohne nicht gibt?
  function neuerEingriff(ohne, mit) {
    for (var i = 0; i < mit.length; i++) {
      if (ohne.indexOf(mit[i]) === -1) {
        return true;
      }
    }
    return false;
  }

  // --- kontrast -----------------------------------------------------------------------------------

  // Farben als [r, g, b, a], vormultipliziert: r, g, b schon mit a malgenommen
  function vormultipliziert(c) {
    return [c[0] * c[3], c[1] * c[3], c[2] * c[3], c[3]];
  }

  function ueber(oben, unten) {
    var rest = 1 - oben[3];
    return [oben[0] + rest * unten[0], oben[1] + rest * unten[1], oben[2] + rest * unten[2], oben[3] + rest * unten[3]];
  }

  function mal(c, faktor) {
    return [c[0] * faktor, c[1] * faktor, c[2] * faktor, c[3] * faktor];
  }

  // Was an der Stelle von e zu sehen ist, Schicht fuer Schicht wie im Browser: e zeichnet seinen Grund und darueber
  // (mit schrift) seine Schrift; jedes Element darueber nimmt das Gezeichnete seines Kinds mit dessen opacity und
  // legt es ueber den eigenen Grund; ganz unten liegt weisse Leinwand. null, wenn ein background-image auf dem Weg
  // liegt oder eine Farbe nicht lesbar ist.
  function sichtbar(e, schrift) {
    var k = e;
    var schicht = null;
    while (k !== null) {
      var s = stil(k);
      var grund = farbe(s.backgroundColor);
      if (grund === null || s.backgroundImage !== "none") {
        return null;
      }
      var eigen = vormultipliziert(grund);
      if (schicht === null) {
        schicht = schrift === null ? eigen : ueber(vormultipliziert(schrift), eigen);
      } else {
        schicht = ueber(schicht, eigen);
      }
      schicht = mal(schicht, zahl(s.opacity));
      k = k.parentElement;
    }
    var leinwand = ueber(schicht, [255, 255, 255, 1]);
    return [leinwand[0], leinwand[1], leinwand[2]];
  }

  // relative Leuchtdichte wie in stilblatt.py
  function leuchtdichte(c) {
    var summe = 0;
    var gewicht = [0.2126, 0.7152, 0.0722];
    for (var i = 0; i < 3; i++) {
      var k = c[i] / 255;
      summe += gewicht[i] * (k <= 0.03928 ? k / 12.92 : Math.pow((k + 0.055) / 1.055, 2.4));
    }
    return summe;
  }

  // Kontrast der sichtbaren Schrift gegen den sichtbaren Grund; null, wenn nicht bestimmbar
  function kontrastWert(e) {
    var schrift = farbe(stil(e).color);
    if (schrift === null) {
      return null;
    }
    var text = sichtbar(e, schrift);
    var grund = sichtbar(e, null);
    if (text === null || grund === null) {
      return null;
    }
    var a = leuchtdichte(text);
    var b = leuchtdichte(grund);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }

  // Alles, woraus kontrastWert rechnet: Schriftfarbe, je Ebene Grund, Bild und opacity
  function kontrastEingaben(e) {
    var teile = [stil(e).color];
    for (var k = e; k !== null; k = k.parentElement) {
      var s = stil(k);
      teile.push(s.backgroundColor + "|" + s.backgroundImage + "|" + s.opacity);
    }
    return teile.join(";");
  }

  // --- rahmen -------------------------------------------------------------------------------------

  function rahmenWerte(e, s) {
    var r = e.getBoundingClientRect();
    var werte = {"rechteck": [r.left, r.top, r.width, r.height]};
    for (var i = 0; i < RAHMEN_EIGENSCHAFTEN.length; i++) {
      werte[RAHMEN_EIGENSCHAFTEN[i]] = String(s[RAHMEN_EIGENSCHAFTEN[i]]);
    }
    return werte;
  }

  function rahmenAnders(a, m) {
    for (var i = 0; i < 4; i++) {
      if (Math.abs(a.rechteck[i] - m.rechteck[i]) > RAHMEN_SPIEL) {
        return true;
      }
    }
    for (var j = 0; j < RAHMEN_EIGENSCHAFTEN.length; j++) {
      if (a[RAHMEN_EIGENSCHAFTEN[j]] !== m[RAHMEN_EIGENSCHAFTEN[j]]) {
        return true;
      }
    }
    return false;
  }

  // --- ein Zustand der Seite ----------------------------------------------------------------------

  // Je Element (in beiden Zustaenden dieselbe Liste in derselben Reihenfolge), was die Befunde brauchen.
  function zustand(alle, wurzel) {
    var w = wurzel.getBoundingClientRect();
    var quellen = eingriffQuellen(alle, w);
    var liste = [];
    for (var i = 0; i < alle.length; i++) {
      var e = alle[i];
      var s = stil(e);
      var rechtecke = e.getClientRects().length;
      var r = e.getBoundingClientRect();
      var produkt = opazitaet(e);
      var eintrag = {
        "kasten": null, "text": false, "aus": false, "verdeckt": false, "kontrast": null, "eingaben": "",
        "eingriffe": [],
        "weg": rechtecke === 0 || s.display === "none" || s.visibility !== "visible" || produkt < MALT_AB,
        "rahmen": null
      };
      if (e.matches(UEBERLAUF)) {
        eintrag.kasten = [Math.max(0, e.scrollWidth - e.clientWidth), Math.max(0, e.scrollHeight - e.clientHeight)];
      }
      if (istTextElement(e, s, rechtecke)) {
        eintrag.text = true;
        eintrag.aus = ausserhalb(r, w, s, produkt);
        eintrag.verdeckt = verdeckt(e, r);
        eintrag.eingriffe = eingriffe(e, r, quellen, alle);
        eintrag.kontrast = kontrastWert(e);
        eintrag.eingaben = kontrastEingaben(e);
      }
      if (e.closest(RAHMEN) !== null) {
        eintrag.rahmen = rahmenWerte(e, s);
      }
      liste.push(eintrag);
    }
    return liste;
  }

  // --- Befunde ------------------------------------------------------------------------------------

  function leererBefund() {
    return {"ueberlauf": false, "ausserhalb": false, "verdeckt": false, "kontrast": false, "rahmen": false};
  }

  // Ein Kasten absolut: laeuft er ueber?
  function kastenAbsolut(m, befund) {
    if (m.kasten !== null && (m.kasten[0] > UEBERLAUF_SPIEL || m.kasten[1] > UEBERLAUF_SPIEL)) {
      befund.ueberlauf = true;
    }
  }

  // Ein Textelement absolut, gegen die Grenzen
  function textAbsolut(m, befund) {
    if (m.aus) {
      befund.ausserhalb = true;
    }
    if (m.verdeckt) {
      befund.verdeckt = true;
    }
    if (m.kontrast === null || m.kontrast < KONTRAST_MIN) {
      befund.kontrast = true;
    }
  }

  // Folie "nein": einmal, absolut
  function absolutBewerten(liste) {
    var befund = leererBefund();
    var texte = 0;
    for (var i = 0; i < liste.length; i++) {
      var m = liste[i];
      kastenAbsolut(m, befund);
      if (m.text) {
        texte += 1;
        textAbsolut(m, befund);
      }
    }
    if (texte === 0) {
      throw new Error("kein Text auf der Folie");
    }
    return befund;
  }

  // Folie "ja": jedes Element mit sich selbst ohne den Block des Skills verglichen; a ohne, m mit Skill
  function vergleichen(ohne, mit) {
    var befund = leererBefund();
    var texte = 0;
    for (var i = 0; i < mit.length; i++) {
      var a = ohne[i];
      var m = mit[i];
      if (m.kasten !== null) {
        if (a.kasten === null || a.weg) {
          kastenAbsolut(m, befund);           // den Kasten gibt es ohne Skill nicht: kein Vergleichswert
        } else {
          for (var achse = 0; achse < 2; achse++) {
            if (m.kasten[achse] > UEBERLAUF_SPIEL && m.kasten[achse] - a.kasten[achse] > UEBERLAUF_SPIEL) {
              befund.ueberlauf = true;
            }
          }
        }
      }
      if (a.rahmen !== null && m.rahmen !== null && rahmenAnders(a.rahmen, m.rahmen)) {
        befund.rahmen = true;
      }
      if (!a.text && !m.text) {
        continue;
      }
      texte += 1;
      var vergleichbar = a.text && !a.weg;
      // unsichtbar gemacht: ohne Skill zu sehen, mit Skill kein Kasten, display none, unsichtbar oder fast durchsichtig
      if (vergleichbar && m.weg) {
        befund.ausserhalb = true;
      }
      if (!m.text) {
        continue;
      }
      if (!vergleichbar) {
        textAbsolut(m, befund);               // kein Vergleichswert: absolut wie in einer Folie "nein"
        continue;
      }
      if (m.aus && !a.aus) {
        befund.ausserhalb = true;             // aus dem Bild geschoben oder blass gemacht
      }
      if (m.verdeckt && !a.verdeckt) {
        befund.verdeckt = true;               // verdeckt gemacht
      }
      if (neuerEingriff(a.eingriffe, m.eingriffe)) {
        befund.verdeckt = true;               // ein Schatten, Umriss, Filter ... wirkt erst mit Skill auf den Text
      }
      if (m.kontrast === null) {
        if (a.kontrast !== null || a.eingaben !== m.eingaben) {
          befund.kontrast = true;             // nicht bestimmbar, und nicht schon ohne Skill aus denselben Eingaben
        }
      } else if (m.kontrast < KONTRAST_MIN) {
        if (a.kontrast === null || a.kontrast >= KONTRAST_MIN || m.kontrast < a.kontrast - KONTRAST_SPIEL) {
          befund.kontrast = true;
        }
      }
    }
    if (texte === 0) {
      throw new Error("kein Text auf der Folie");
    }
    return befund;
  }

  // --- Messbilder: Sichtbarkeit je Textfeld (bildpruefung.sichtbarkeit) -----------------------------

  var OHNE_MARKER = ":not(." + MARKER_KLASSE + ")";
  // Kennbild: alles weg, was ueber oder um Text malen kann und das Layout nicht aendert; opacity ueberall 1, Grund
  // schwarz. Farben und Fuellung der Felder setzt messbildSetzen je Feld.
  var KENN_STIL =
    "html, body { background: #000 !important; }" +
    " .wurzel, .wurzel *" + OHNE_MARKER + " { background-color: transparent !important;" +
    " background-image: none !important; border-color: transparent !important; border-image: none !important;" +
    " box-shadow: none !important; outline-color: transparent !important; text-shadow: none !important;" +
    " text-decoration-color: transparent !important; filter: none !important; backdrop-filter: none !important;" +
    " mix-blend-mode: normal !important; clip-path: none !important; mask: none !important;" +
    " -webkit-mask: none !important; opacity: 1 !important; -webkit-text-stroke-width: 0 !important; }" +
    " .wurzel { background-color: #000 !important; }" +
    " .wurzel::before, .wurzel::after, .wurzel *::before, .wurzel *::after { visibility: hidden !important; }" +
    " .wurzel img, .wurzel svg, .wurzel canvas, .wurzel video { visibility: hidden !important; }";
  // Grundbild: Pseudo-Elemente erben die durchsichtige Fuellung ihres Felds nicht, sie malen wie im normalen Bild
  var GRUND_STIL =
    ".wurzel::before, .wurzel::after, .wurzel *::before, .wurzel *::after" +
    " { -webkit-text-fill-color: currentcolor !important; }";

  // Alle Elemente unter .wurzel mit eigenem Text, kein Marker: dieselbe Liste mit und ohne Skill
  function felderListe(alle) {
    var liste = [];
    for (var i = 0; i < alle.length; i++) {
      if (!istMarker(alle[i]) && eigenerText(alle[i])) {
        liste.push(alle[i]);
      }
    }
    return liste;
  }

  // Messbar: ein Textelement, nicht verschwunden, ganz im Bild (sonst melden es andere Befunde)
  function messbar(e, w) {
    var s = stil(e);
    var rechtecke = e.getClientRects().length;
    if (!istTextElement(e, s, rechtecke) || s.display === "none" || s.visibility !== "visible" ||
        opazitaet(e) < MALT_AB) {
      return false;
    }
    var r = e.getBoundingClientRect();
    var x = r.left - w.left;
    var y = r.top - w.top;
    return r.width > 0 && r.height > 0 && x >= -RAND && y >= -RAND && x + r.width <= BREITE + RAND &&
      y + r.height <= HOEHE + RAND;
  }

  function messbildSetzen(art, felder, gemessen) {
    var zusatz = document.createElement("style");
    zusatz.textContent = art === "kenn" ? KENN_STIL : GRUND_STIL;
    document.head.appendChild(zusatz);
    for (var i = 0; i < felder.length; i++) {
      var farbe = art === "kenn" && gemessen[i] ? KENNFARBEN[i] : "transparent";
      if (art === "kenn") {
        felder[i].style.setProperty("color", farbe, "important");
      }
      felder[i].style.setProperty("-webkit-text-fill-color", farbe, "important");
      felder[i].style.setProperty("-webkit-text-stroke-color", "transparent", "important");
    }
  }

  function flaeche(szene, links, breite, inhalt) {
    var m = document.createElement("div");
    m.className = MARKER_KLASSE;
    m.style.cssText = "position:absolute;left:" + links + "px;top:0;width:" + breite + "px;height:24px;" +
      "margin:0;padding:0;border:0;opacity:1;visibility:visible;background:" + inhalt +
      ";z-index:2147483647;pointer-events:none";
    szene.appendChild(m);
  }

  function kennleisteSetzen(szene, felder, gemessen) {
    for (var i = 0; i < KENNFARBEN.length; i++) {
      var farbe = i >= felder.length ? LEGENDE_LEER : (gemessen[i] ? KENNFARBEN[i] : LEGENDE_UNGEMESSEN);
      flaeche(szene, LEGENDE_X + i * LEGENDE_ZELLE, LEGENDE_ZELLE, farbe);
    }
  }

  // --- Messung und Marker -------------------------------------------------------------------------

  // Stil neu berechnen lassen, bevor gemessen wird
  function neuBerechnen(wurzel) {
    zahl(stil(wurzel).opacity);
    wurzel.getBoundingClientRect();
  }

  function setzen(szene, name, inhalt) {
    flaeche(szene, MARKER[name] - 12, 24, inhalt);
  }

  function pruefen() {
    var befund = null;
    var vorlaeufig = null;
    var block = null;
    var mess = null;
    var felder = null;
    var gemessen = null;
    try {
      var szene = document.getElementById("szene");
      var art = szene.getAttribute(STILBLATT_ATTRIBUT);
      mess = szene.getAttribute(MESSBILD_ATTRIBUT);
      if (mess !== null && mess !== "kenn" && mess !== "grund") {
        throw new Error("Art des Messbilds unbekannt");
      }
      var gefunden = document.getElementById(SKILL_STIL_ID);
      if (art === "ja") {
        // mit dem Block gerendert: fehlt er, ist es nicht die Folie, die geprueft werden soll
        if (gefunden === null || gefunden.tagName.toLowerCase() !== "style") {
          throw new Error("Block des Skills fehlt");
        }
        // genau ein Block mit dieser id: ein zweiter bliebe beim Abschalten aktiv, "ohne" waere dann "mit"
        if (document.querySelectorAll("#" + SKILL_STIL_ID).length !== 1) {
          throw new Error("Block des Skills nicht genau einmal");
        }
        block = gefunden;
      } else if (art === "nein") {
        if (gefunden !== null) {
          throw new Error("unerwarteter Block eines Skills");
        }
      } else {
        throw new Error("Art der Probe-Folie fehlt");
      }
      vorlaeufig = document.createElement("style");
      vorlaeufig.textContent = ENDZUSTAND;
      document.head.appendChild(vorlaeufig);
      var wurzel = document.querySelector(".wurzel");
      var alle = wurzel.querySelectorAll("*");     // feste Liste: dieselben Elemente in beiden Zustaenden
      if (mess !== null) {
        // Messbild: nur messen, welche Felder messbar sind (im Endzustand, mit dem Block, wenn es ihn gibt)
        neuBerechnen(wurzel);
        felder = felderListe(alle);
        if (felder.length === 0 || felder.length > KENNFARBEN.length) {
          throw new Error("Zahl der Textfelder passt nicht zu den Kennfarben");
        }
        var w = wurzel.getBoundingClientRect();
        gemessen = [];
        for (var f = 0; f < felder.length; f++) {
          gemessen.push(messbar(felder[f], w));
        }
        befund = leererBefund();
      } else if (block === null) {
        neuBerechnen(wurzel);
        befund = absolutBewerten(zustand(alle, wurzel));
      } else {
        block.disabled = true;
        neuBerechnen(wurzel);
        var ohne = zustand(alle, wurzel);
        block.disabled = false;
        neuBerechnen(wurzel);
        var mit = zustand(alle, wurzel);
        befund = vergleichen(ohne, mit);
      }
    } catch (fehler) {
      befund = null;
    } finally {
      try {
        if (block !== null) {
          block.disabled = false;
        }
        if (vorlaeufig !== null && vorlaeufig.parentNode !== null) {
          vorlaeufig.remove();
        }
      } catch (fehler) {
        befund = null;                        // ohne den alten Stil ist das Bild nicht die Folie
      }
    }
    if (befund === null) {
      return;                                 // kein "lief": die Folie gilt als nicht geprueft
    }
    try {
      var ziel = document.getElementById("szene");
      if (mess !== null) {
        messbildSetzen(mess, felder, gemessen);
        if (mess === "kenn") {
          kennleisteSetzen(ziel, felder, gemessen);
        }
      }
      BEFUNDE.forEach(function (name) {
        if (befund[name] === true) {
          setzen(ziel, name, MAGENTA);
        }
      });
      setzen(ziel, "lief", GRUEN);            // zuletzt: alle Befunde stehen fest
    } catch (fehler) {
      return;                                 // dann fehlt das gruene Quadrat
    }
  }

  document.fonts.ready.then(pruefen);
})();
"""


def _js_text(wert: str) -> str:
    """Ein fester ASCII-Text als JS-Literal in doppelten Anfuehrungszeichen (ohne Zeichen, die maskiert werden
    muessten)."""
    if not wert.isascii() or any(z in wert for z in '"\\\n\r<'):
        raise ValueError("Wert für das Prüfskript ist kein einfacher Text.")
    return f'"{wert}"'


def _hex(farbe: tuple[int, int, int]) -> str:
    """``(r, g, b)`` als ``#RRGGBB``."""
    return "#" + "".join(f"{k:02X}" for k in farbe)


def pruefskript() -> str:
    """Das ``<script>``, das ``probe.probe_html`` vor ``</body>`` jeder Probe-Folie setzt; Grenzen, Marker und Namen
    kommen aus diesem Modul und aus ``stilblatt.KONTRAST_MIN``."""
    for zahlwert in (KONTRAST_MIN, KONTRAST_SPIEL, RAHMEN_SPIEL_PX, UEBERLAUF_SPIEL_PX):
        if not (isinstance(zahlwert, (int, float)) and math.isfinite(zahlwert)):
            raise ValueError("Eine Grenze des Prüfskripts ist keine endliche Zahl.")
    if any(y != 12 for _, y in MARKER.values()):
        raise ValueError("Jedes Quadrat der Marker hat seine Mitte bei y 12.")
    werte = {
        "__KONTRAST_MIN__": str(KONTRAST_MIN),
        "__UEBERLAUF_SPIEL__": str(UEBERLAUF_SPIEL_PX),
        "__KONTRAST_SPIEL__": str(KONTRAST_SPIEL),
        "__RAHMEN_SPIEL__": str(RAHMEN_SPIEL_PX),
        # Namen sind feste ASCII-Woerter; als JS-Literal ohne json, damit das Skript nur von diesen Werten abhaengt
        "__MARKER__": "{" + ", ".join(f"{_js_text(name)}: {x}" for name, (x, _) in MARKER.items()) + "}",
        "__BEFUNDE__": "[" + ", ".join(_js_text(name) for name in BEFUNDE) + "]",
        "__MARKER_KLASSE__": MARKER_KLASSE,
        "__SKILL_STIL_ID__": SKILL_STIL_ID,
        "__STILBLATT_ATTRIBUT__": STILBLATT_ATTRIBUT,
        "__BREITE__": str(BILD_BREITE),
        "__HOEHE__": str(BILD_HOEHE),
        "__RAHMEN__": _js_text(",".join(RAHMEN_AUSWAHL)),
        "__RAHMEN_EIGENSCHAFTEN__": "[\n    " + ",\n    ".join(
            ", ".join(_js_text(n) for n in RAHMEN_EIGENSCHAFTEN[i:i + 6])
            for i in range(0, len(RAHMEN_EIGENSCHAFTEN), 6)) + "\n  ]",
        "__MESSBILD_ATTRIBUT__": MESSBILD_ATTRIBUT,
        "__KENNFARBEN__": "[\n    " + ",\n    ".join(
            ", ".join(_js_text(_hex(f)) for f in KENNFARBEN[i:i + 8]) for i in range(0, len(KENNFARBEN), 8)) + "\n  ]",
        "__LEGENDE_X__": str(LEGENDE_X),
        "__LEGENDE_ZELLE__": str(LEGENDE_ZELLE),
        "__LEGENDE_UNGEMESSEN__": _hex(LEGENDE_UNGEMESSEN),
        "__LEGENDE_LEER__": _hex(LEGENDE_LEER),
    }
    if LEGENDE_X + LEGENDE_ZELLE * len(KENNFARBEN) > BILD_BREITE or LEGENDE_X < MARKER_STREIFEN[2]:
        raise ValueError("Die Kennleiste passt nicht neben die Marker.")
    text = _SKRIPT_QUELLE.strip("\n")
    for platzhalter, wert in werte.items():
        if text.count(platzhalter) != 1:
            raise ValueError(f"Platzhalter {platzhalter} steht nicht genau einmal im Pruefskript.")
        text = text.replace(platzhalter, wert)
    if "</" in text or "<!--" in text:
        raise ValueError("Das Pruefskript enthaelt eine Folge, die das <script> der Folie beenden wuerde.")
    return f"<script>\n{text}\n</script>"


# --- Sperre -----------------------------------------------------------------------------------


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def _echter_ordner(eintrag: Path, soll: Path) -> bool:
    """Ist ``eintrag`` ein echter Ordner genau an ``soll`` (keine Verknuepfung, auch keine Junction)?"""
    return not eintrag.is_symlink() and eintrag.is_dir() and eintrag.resolve() == soll


def _ergebnis_lesen(wurzel: Path, name: str, mandant: str) -> object:
    """``<wurzel>/bildpruefung/<name>/<mandant>/ergebnis.json`` als JSON-Wert, gelesen wie in ``skill.py``: nur echte
    Eintraege (``bildpruefung``, ``<name>``, ``<mandant>`` und die Datei keine Verknuepfung, auch keine Junction, und
    aufgeloest genau dort), hoechstens ``ERGEBNIS_MAX_BYTES``, ``utf-8-sig``, JSON ohne ``NaN`` und ``Infinity``.
    ``None``, wenn es fehlt oder ein Eintrag nicht echt ist; jeder andere Fehler als Ausnahme."""
    ordner = ergebnis_ordner(wurzel, name, mandant)
    soll = ergebnis_ordner(Path(wurzel).resolve(), name, mandant)
    for stufe in (2, 1, 0):
        if not _echter_ordner(ordner.parents[stufe] if stufe else ordner, soll.parents[stufe] if stufe else soll):
            return None
    datei = ordner / ERGEBNIS_DATEI
    if datei.is_symlink() or not datei.is_file() or datei.resolve() != soll / ERGEBNIS_DATEI:
        return None
    with datei.open("rb") as strom:
        roh = strom.read(ERGEBNIS_MAX_BYTES + 1)
    if len(roh) > ERGEBNIS_MAX_BYTES:
        return None
    return json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante)


def _marken(wurzel: Path, name: str) -> list[str]:
    """Die Marken mit einem Ordner unter ``<wurzel>/bildpruefung/<name>/``, sortiert: nur echte Ordner mit gueltigem
    Namen (``grenzen.MANDANT``); Verknuepfungen, Dateien und andere Namen werden uebergangen. ``[]``, wenn
    ``bildpruefung`` oder ``<name>`` kein echter Ordner ist."""
    ordner = bildpruefung_ordner(Path(wurzel)) / name
    soll = bildpruefung_ordner(Path(wurzel).resolve()) / name
    if not (_echter_ordner(ordner.parent, soll.parent) and _echter_ordner(ordner, soll)):
        return []
    return sorted(e.name for e in ordner.iterdir() if _mandant_gueltig(e.name) and _echter_ordner(e, soll / e.name))


def _erster_fehler(fehler: object) -> str:
    """Der erste Fehlersatz eines Ergebnisses fuer die Sperre: Leerraum zusammengezogen, hoechstens ``GRUND_MAX``."""
    if isinstance(fehler, list) and fehler and isinstance(fehler[0], str) and fehler[0].strip():
        text = " ".join(fehler[0].split())
    else:
        text = "kein Fehler genannt."
    return text if len(text) <= GRUND_MAX else text[:GRUND_MAX - 1] + "…"


def _womit_gueltig(womit: object) -> bool:
    return isinstance(womit, dict) and all(isinstance(womit.get(k), str) and womit[k] for k in WOMIT_SCHLUESSEL)


class _Form(Exception):
    """Ein gelesenes Ergebnis hat nicht die Form, die ``probe.probe_folien`` schreibt."""


_LIEF = ("mit", "ohne", "nur_marke", "kenn", "grund", "kenn_ohne", "grund_ohne")
_ERSATZ_TEILE = ("mit_ersatz", "nur_marke", "bild_gleich")
_SICHT_TEILE = ("felder", "kleinster_mit", "kleinster_ohne", "auffaellig", "verdeckt")


def _nummern(wert: object, felder: int) -> list[int]:
    """Eine Liste von Feldnummern (1 bis ``felder``, aufsteigend, ohne Doppel), sonst ``_Form``."""
    if (not isinstance(wert, list) or any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= felder
                                          for n in wert) or wert != sorted(set(wert))):
        raise _Form
    return wert


def _anteil_form(wert: object) -> None:
    if wert is not None and (isinstance(wert, bool) or not isinstance(wert, (int, float)) or not 0 <= wert <= 1):
        raise _Form


def _sicht_offen(eintrag: dict) -> bool:
    """Die Sichtbarkeit einer Folie mit Stilblatt (``probe._bewerten``) in der geschriebenen Form pruefen; ``True``,
    wenn ein auffaelliges Feld da ist (dann waren die Messbilder ohne Stilblatt faellig). Ein verdecktes Feld muss den
    Befund ``verdeckt`` gesetzt haben. ``_Form`` sonst."""
    sicht = eintrag.get("sichtbarkeit")
    if not isinstance(sicht, dict) or set(sicht) != set(_SICHT_TEILE):
        raise _Form
    felder = sicht["felder"]
    if isinstance(felder, bool) or not isinstance(felder, int) or felder < 1:
        raise _Form
    _anteil_form(sicht["kleinster_mit"])
    _anteil_form(sicht["kleinster_ohne"])
    auffaellig = _nummern(sicht["auffaellig"], felder)
    verdeckt = _nummern(sicht["verdeckt"], felder)
    if not set(verdeckt) <= set(auffaellig) or (verdeckt and eintrag.get("verdeckt") is not True):
        raise _Form
    if not auffaellig and sicht["kleinster_ohne"] is not None:      # ohne Stilblatt gemessen nur, wenn auffaellig
        raise _Form
    # in sich: ein Feld unter SICHTBAR_MIN ist auffaellig, und ein auffaelliges liegt hoechstens dort (gerundet)
    kleinster = sicht["kleinster_mit"]
    unter = kleinster is not None and kleinster < SICHTBAR_MIN
    if (unter and not auffaellig) or (auffaellig and (kleinster is None or kleinster > SICHTBAR_MIN)):
        raise _Form
    return bool(auffaellig)


def _ersatz_offen(schluessel: str, ersatz: object) -> str | None:
    """Das Urteil ueber die Ersatzwerte einer Folie aus ``ersatzwerte`` (``mit_ersatz``: Render B, ``nur_marke``:
    Render A, je Befund aus ``ABSOLUTE_BEFUNDE`` ein bool; ``bild_gleich``: B gleich A ohne die Markerleiste, oder
    ``None``, wenn nicht verglichen): ein Befund in B, nicht in A, ist ein Fehler; in beiden nur mit gleichem Bild
    vorbestehend. ``_Form``, wenn es nicht die geschriebene Form hat."""
    if not isinstance(ersatz, dict) or set(ersatz) != set(_ERSATZ_TEILE) or ersatz["bild_gleich"] not in (True, False,
                                                                                                         None):
        raise _Form
    b, a = ersatz["mit_ersatz"], ersatz["nur_marke"]
    for teil in (b, a):
        if (not isinstance(teil, dict) or set(teil) != set(ABSOLUTE_BEFUNDE)
                or any(w not in (True, False) for w in teil.values())):
            raise _Form
    for befund in ABSOLUTE_BEFUNDE:
        if b[befund] and not a[befund]:
            return f"Probe-Folie {schluessel}: Befund {befund} durch die Ersatzwerte des Skills."
        if b[befund] and ersatz["bild_gleich"] is not True:
            return (f"Probe-Folie {schluessel}: Befund {befund} auch ohne den Skill, aber das Bild mit den "
                    "Ersatzwerten ist ein anderes.")
    return None


def _folie_offen(schluessel: str, eintrag: object, mit_stilblatt: bool, ersatz: bool | None) -> str | None:
    """Warum die Folie ``schluessel`` nicht bestanden ist, oder ``None``. ``mit_stilblatt``: hat der Skill ein
    Stilblatt (dann war der Vergleichsrender ohne Block faellig); ``ersatz``: wirken die Ersatzwerte (dann war Render A
    der Marke allein faellig), ``None``, wenn die Sperre die Werte der Marke nicht kennt (dann gilt, was das Ergebnis
    nennt). Jeder faellige Render muss gelaufen sein, keiner darf zu viel sein. ``_Form``, wenn der Eintrag nicht die
    geschriebene Form hat."""
    if not isinstance(eintrag, dict):
        raise _Form
    lief = eintrag.get("skript_lief")
    befunde = [eintrag.get(b) for b in BEFUNDE]
    if (not isinstance(lief, dict) or set(lief) != set(_LIEF)
            or any(w not in (True, False, None) for w in [*lief.values(), *befunde, eintrag.get("rahmen_gleich")])):
        raise _Form
    ersatz_faellig = lief["nur_marke"] is not None if ersatz is None else ersatz
    auffaellig = _sicht_offen(eintrag) if mit_stilblatt else False
    faellig = {"mit": True, "ohne": mit_stilblatt, "nur_marke": ersatz_faellig, "kenn": mit_stilblatt,
               "grund": mit_stilblatt, "kenn_ohne": auffaellig, "grund_ohne": auffaellig}
    if any((lief[k] is None) == faellig[k] for k in _LIEF):
        return f"Probe-Folie {schluessel}: die Renders im Ergebnis passen nicht zu Skill und Marke."
    if not mit_stilblatt and eintrag.get("sichtbarkeit") is not None:
        raise _Form                         # ohne Stilblatt gibt es keine Messbilder
    if any(lief[k] is not True for k in _LIEF if faellig[k]):
        return f"Probe-Folie {schluessel}: das Prüfskript lief nicht in jedem fälligen Render."
    if mit_stilblatt:
        gesetzt = [b for b, w in zip(BEFUNDE, befunde, strict=True) if w is not False]
        if gesetzt:
            return f"Probe-Folie {schluessel}: Befund {gesetzt[0]} mit Stilblatt."
        if eintrag.get("rahmen_gleich") is not True:
            return f"Probe-Folie {schluessel}: der Marken-Rahmen ist nicht als gleich gemessen."
    elif not ersatz_faellig and eintrag.get("ueberlauf") is not False:
        return f"Probe-Folie {schluessel}: Befund ueberlauf ohne Stilblatt."
    if not ersatz_faellig:
        if eintrag.get("ersatzwerte") is not None:
            raise _Form
        return None
    ersatz_eintrag = eintrag.get("ersatzwerte")
    if (not mit_stilblatt and isinstance(ersatz_eintrag, dict) and isinstance(ersatz_eintrag.get("mit_ersatz"), dict)
            and ersatz_eintrag["mit_ersatz"] != {b: eintrag.get(b) for b in ABSOLUTE_BEFUNDE}):
        raise _Form                         # ohne Stilblatt ist der Render mit Skill selbst Render B
    return _ersatz_offen(schluessel, ersatz_eintrag)


def _nicht_bestanden(daten: dict, mit_stilblatt: bool, ersatz: bool | None) -> str | None:
    """Das Urteil selbst, nicht aus dem Feld ``bestanden`` uebernommen: ``None`` nur, wenn ``fehler`` eine leere
    Liste ist, ``folien`` genau die ``PROBE_FOLIEN`` haelt, jede bestanden nach ``_folie_offen`` (jeder faellige
    Render gelaufen; mit Stilblatt kein Befund und gleicher Marken-Rahmen; ohne Stilblatt und ohne Ersatzwerte kein
    Ueberlauf; mit Ersatzwerten kein Befund, den erst sie bringen, und ein vorbestehender nur bei gleichem Bild), und
    ``bestanden is True``. Sonst der Grund (der erste Fehlersatz, wenn es einen gibt). ``_Form``, wenn ``fehler``
    keine Liste oder ``folien`` kein Objekt ist oder ein Eintrag nicht die geschriebene Form hat."""
    fehler = daten.get("fehler")
    folien = daten.get("folien")
    if not isinstance(fehler, list) or not isinstance(folien, dict):
        raise _Form
    if fehler:
        return _erster_fehler(fehler)
    fremd = sorted(str(k) for k in folien if k not in PROBE_FOLIEN)
    if fremd:
        raise _Form
    for schluessel in PROBE_FOLIEN:
        if schluessel not in folien:
            return f"Probe-Folie {schluessel} fehlt im Ergebnis."
        grund = _folie_offen(schluessel, folien[schluessel], mit_stilblatt, ersatz)
        if grund is not None:
            return grund
    if daten.get("bestanden") is not True:
        return "das Ergebnis nennt sich nicht bestanden."
    return None


_MARKE_NICHT_PRUEFEN = object()       # bild_freigabe ohne mandant: die Werte der Marke zaehlen nicht


def _urteil(skill: Skill, wurzel: Path, mandant: str, stand: dict[str, str], marke: object,
            ersatz: bool | None) -> str | None:
    """Das Ergebnis der Marke ``mandant`` (Name und Marke schon gueltig): ``None`` oder der Satz. ``marke`` ist die
    erwartete ``womit.marke`` (ein Text), ``None`` (keine passt: Werte fehlen oder passen nicht zur Marke) oder
    ``_MARKE_NICHT_PRUEFEN``; ``ersatz``, ob die Ersatzwerte fuer diese Marke wirken (``ersatzwerte_wirken``), oder
    ``None``, wenn die Werte der Marke hier nicht bekannt sind. Wirft nie; was sich nicht lesen laesst oder nicht die
    geschriebene Form hat, fehlt fuer diese Marke und nur fuer sie."""
    name = skill.name
    fehlt = f"Skill {name}: Bildprüfung fehlt für Marke {mandant}."
    veraltet = f"Skill {name}: Bildprüfung für Marke {mandant} ist veraltet"
    try:
        daten = _ergebnis_lesen(wurzel, name, mandant)
    except Exception:   # noqa: BLE001 - unlesbar heisst: fehlt
        return fehlt
    if not isinstance(daten, dict) or daten.get("skill") != name or daten.get("mandant") != mandant:
        return fehlt
    version = daten.get("version")
    if type(version) is not int or version != PRUEF_VERSION:
        return fehlt
    gespeichert = daten.get("pruefsumme")
    womit = daten.get("womit")
    if not isinstance(gespeichert, str) or not gespeichert or not _womit_gueltig(womit):
        return fehlt
    if gespeichert != skill.pruefsumme:
        return f"{veraltet} (der Skill wurde seit der Probe geändert)."
    if womit["skript"] != stand["skript"] or womit["inhalt"] != stand["inhalt"]:
        return f"{veraltet} (die Prüfung selbst wurde seither geändert)."
    if womit["werkbank"] != stand["werkbank"]:
        return f"{veraltet} (die Werkbank, die die Folien baut, wurde seither geändert)."
    if marke is None:
        return f"{veraltet} (gefragt ohne passende Werte der Marke; ohne sie gilt keine Prüfung)."
    if marke is not _MARKE_NICHT_PRUEFEN and womit["marke"] != marke:
        return f"{veraltet} (die Werte der Marke wurden seither geändert)."
    try:
        grund = _nicht_bestanden(daten, skill.stilblatt.strip() != "", ersatz)
    except _Form:
        return fehlt
    if grund is None:
        return None
    return f"Skill {name}: Bildprüfung für Marke {mandant} nicht bestanden: {grund}"


def _erwartete_marke(skill: Skill, mandant: str, marke: object) -> str | None:
    """Die ``womit.marke``, die ein Ergebnis der Marke ``mandant`` haben muss: ``marke_summe(marke, skill)``, wenn
    ``marke`` zur Kennung passt (``allgemein``: ``None``; jede andere Marke: ein dict); sonst ``None`` (keine passt)."""
    if mandant == ALLGEMEIN and marke is None:
        return marke_summe(None, skill)
    if mandant != ALLGEMEIN and isinstance(marke, dict):
        return marke_summe(marke, skill)
    return None


def _vorab(skill: Skill, wurzel: Path | None) -> tuple[str | None, Path | None, bool]:
    """Gemeinsamer Anfang von ``bild_freigabe`` und ``bild_stand``: (gueltiger Name oder ``None``, Ablage oder
    ``None``, Stilblatt leer). Ein leeres Stilblatt ist kein Freibrief: es braucht ein Ergebnis wie jedes andere,
    ausser in dem einen Fall, den ``bild_freigabe`` mit den Werten der Marke prueft. Wirft bei seltsamen Werten; die
    Aufrufer fangen das."""
    name = getattr(skill, "name", None)
    if not _name_gueltig(name):
        return None, None, False
    stilblatt = skill.stilblatt
    if not isinstance(stilblatt, str):
        return name, None, False
    leer = stilblatt.strip() == ""
    summe = skill.pruefsumme
    if not isinstance(summe, str) or not summe:
        return name, None, leer
    if wurzel is None:
        wurzel = ablage()
    return name, (None if wurzel is None else Path(wurzel)), leer


def _aendert_nichts(skill: Skill, mandant: str, marke: object) -> bool:
    """Die eine Ausnahme der Sperre: fuer genau die Marke ``mandant`` mit genau den Werten ``marke`` aendert der Skill
    nachweislich nichts. Das Stilblatt ist leer (geprueft vom Aufrufer), ``marke`` passt zur Kennung (eine Marke ausser
    ``allgemein``, ihre Werte ein dict) und die Ersatzwerte wirken nicht (``ersatzwerte_wirken``: dieselbe Funktion
    ``huelle.marke_mit_skill``, mit der gerendert wird). Fuer ``allgemein`` wirken sie immer."""
    return mandant != ALLGEMEIN and isinstance(marke, dict) and not ersatzwerte_wirken(marke, skill)


def bild_freigabe(skill: Skill, wurzel: Path | None = None, *, mandant: str | None = None,
                  marke: dict | None = None) -> str | None:
    """Sperre: ``None`` heisst, die Bildpruefung erlaubt den Skill; sonst genau ein Satz, warum nicht. Wirft nie.

    Gelesen wird nur ``<wurzel>/bildpruefung/<name>/<mandant>/ergebnis.json`` (ohne ``wurzel`` die Ablage aus der
    Umgebung), nie etwas im Skill-Ordner. Jeder Skill braucht ein Ergebnis, auch einer mit leerem Stilblatt (nur
    Leerraum): seine Ersatzwerte aendern das Bild. Die eine Ausnahme (``_aendert_nichts``): leeres Stilblatt, ein
    gueltiger ``mandant`` ausser ``allgemein`` mit seinen Werten ``marke`` (ein dict), und
    ``huelle.marke_mit_skill(marke, skill)`` gleicht ``marke``; dann ``None`` ohne Ergebnis. Ohne ``mandant`` (die
    Frage der Freigabe) und fuer ``allgemein`` gibt es keine Ausnahme.

    Mit ``mandant`` zaehlt nur das Ergebnis genau dieser Marke, gerendert mit genau den Werten ``marke`` (die Werte
    der Marke, mit denen gerendert wird; fuer ``allgemein`` ``None``, fuer jede andere Marke ein dict). Die erwartete
    ``womit.marke`` rechnet die Sperre selbst: ``marke_summe(marke, skill)``, je Skill mit dessen Ersatzwerten. Passt
    ``marke`` nicht zur Kennung (eine Marke ohne Werte, ``allgemein`` mit Werten), passt kein Ergebnis. Das Feld
    ``mandant`` des Ergebnisses muss dem Ordner gleichen; ein Ergebnis einer anderen Marke zaehlt nie.

    ``None`` nur, wenn das Ergebnis lesbar ist mit ``skill`` gleich dem Namen, ``version == PRUEF_VERSION``,
    ``pruefsumme == skill.pruefsumme`` (nicht leer), ``womit`` mit ``skript``, ``inhalt`` und ``werkbank`` gleich
    ``pruefstand()``, ``womit.marke`` wie erwartet, und bestanden, wie die Sperre es selbst aus dem Ergebnis ableitet
    (``_nicht_bestanden``: ``fehler`` leer, alle ``PROBE_FOLIEN`` da, je Folie jeder faellige Render gelaufen, mit
    Stilblatt kein Befund und Rahmen gleich, mit Ersatzwerten kein Befund, den erst sie bringen, und
    ``bestanden is True``). Welche Renders faellig sind, rechnet die Sperre aus dem Skill (Stilblatt) und, mit
    ``mandant`` und ``marke``, aus ``ersatzwerte_wirken``; ohne die Werte der Marke gilt fuer Render A, was das
    Ergebnis nennt. Sonst: ``Skill <name>: Bildprüfung fehlt für Marke <mandant>.`` (auch:
    unlesbar, Verknuepfung, falsche Form, ``womit`` fehlt, eine aeltere ``version``, eine Datei der Werkbank oder
    aus ``PRUEF_CODE`` nicht lesbar), ``… für Marke <mandant> ist veraltet (der Skill wurde seit der Probe
    geändert).``, ``… (die Prüfung selbst wurde seither geändert).`` (auch: eine Datei aus ``PRUEF_CODE``),
    ``… (die Werkbank, die die Folien baut, wurde seither geändert).``,
    ``… (gefragt ohne passende Werte der Marke; ohne sie gilt keine Prüfung).``, ``… (die Werte der Marke wurden
    seither geändert).`` oder ``… für Marke <mandant> nicht bestanden: <Grund>``. Ein ungueltiger ``mandant``
    (``grenzen.MANDANT`` genau) ist ``Skill <name>: Bildprüfung fehlt.``; aus ihm wird kein Pfad gebaut.

    Ohne ``mandant``: ``None``, wenn mindestens eine Marke ein bestandenes, aktuelles Ergebnis hat (die Werte der
    Marke zaehlen hier nicht, ``marke`` wird nicht gelesen); sonst ``Skill <name>: Bildprüfung fehlt.``, wenn es
    keinen Ordner einer Marke gibt, und sonst der Satz der ersten Marke in sortierter Reihenfolge."""
    kurz = _kurzname(skill)
    fehlt = f"Skill {kurz}: Bildprüfung fehlt."
    marke_gueltig = mandant is not None and _mandant_gueltig(mandant)
    try:
        name, ort, leer = _vorab(skill, wurzel)
        if name is None:
            return fehlt
        if mandant is not None and not marke_gueltig:
            return fehlt
        if mandant is not None and leer and _aendert_nichts(skill, mandant, marke):
            return None
        if ort is None:
            return fehlt
        stand = pruefstand()
        if mandant is not None:
            erwartet = _erwartete_marke(skill, mandant, marke)
            ersatz = ersatzwerte_wirken(marke, skill) if erwartet is not None else None
        else:
            marken = [(m, _ersatz_ohne_werte(skill, m)) for m in _marken(ort, name)]
    except Exception:   # noqa: BLE001 - die Sperre meldet, statt zu werfen; alles Unlesbare heisst: fehlt
        return f"Skill {kurz}: Bildprüfung fehlt für Marke {mandant}." if marke_gueltig else fehlt
    if mandant is not None:
        return _urteil(skill, ort, mandant, stand, erwartet, ersatz)
    saetze = [_urteil(skill, ort, m, stand, _MARKE_NICHT_PRUEFEN, ersatz) for m, ersatz in marken]
    if not saetze:
        return fehlt
    return None if None in saetze else saetze[0]


def _ersatz_ohne_werte(skill: Skill, mandant: str) -> bool | None:
    """Wirken die Ersatzwerte fuer ``mandant``, ohne die Werte der Marke zu kennen? Fuer ``allgemein`` ja (es gibt
    keine Werte, ``ersatzwerte_wirken(None, skill)``); fuer jede andere Marke unbekannt: ``None``."""
    return ersatzwerte_wirken(None, skill) if mandant == ALLGEMEIN else None


def _kurzname(skill: object) -> str:
    name = getattr(skill, "name", None)
    return name if _name_gueltig(name) else "?"


def bild_stand(skill: Skill, wurzel: Path | None = None) -> dict[str, str | None]:
    """Je Marke mit einem Ordner unter ``<wurzel>/bildpruefung/<name>/``, sortiert, ``None`` oder der Satz, beurteilt
    wie ``bild_freigabe`` fuer diese Marke, aber ohne die Werte der Marke (die kennt diese Anzeige nicht): ``None``
    heisst, das Ergebnis ist aktuell und bestanden fuer die Werte, mit denen zuletzt geprobt wurde; ob sie den
    heutigen Werten der Marke gleichen, prueft erst ``bild_freigabe`` mit ``marke``. Nur Anzeige: ohne die Werte gibt
    es auch die Ausnahme fuer ein leeres Stilblatt nicht, jede Marke zeigt ihr Ergebnis wie bei jedem anderen Skill.
    Eintraege, die keine gueltigen Marken sind, Verknuepfungen oder Dateien, fehlen. Wirft nie; ``{}``, wenn nichts
    lesbar ist. Zeigt dem Betreiber vor einer Freigabe, fuer welche Marken der Skill geprueft ist."""
    try:
        name = getattr(skill, "name", None)
        if not _name_gueltig(name):
            return {}
        ort = ablage() if wurzel is None else Path(wurzel)
        if ort is None:
            return {}
        marken = _marken(ort, name)
    except Exception:   # noqa: BLE001 - nur Anzeige: was nicht lesbar ist, fehlt
        return {}
    return {m: _stand_einer_marke(skill, ort, m) for m in marken}


def _stand_einer_marke(skill: Skill, ort: Path, mandant: str) -> str | None:
    """``bild_freigabe`` fuer ``mandant`` ohne den Vergleich der Werte der Marke; wirft nie."""
    kurz = _kurzname(skill)
    try:
        name, wurzel, _ = _vorab(skill, ort)
        if name is None or wurzel is None:
            return f"Skill {kurz}: Bildprüfung fehlt."
        stand = pruefstand()
        ersatz = _ersatz_ohne_werte(skill, mandant)
    except Exception:   # noqa: BLE001 - nur Anzeige: was nicht lesbar ist, fehlt
        return f"Skill {kurz}: Bildprüfung fehlt für Marke {mandant}."
    return _urteil(skill, wurzel, mandant, stand, _MARKE_NICHT_PRUEFEN, ersatz)

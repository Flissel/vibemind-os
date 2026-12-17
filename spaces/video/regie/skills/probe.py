"""Probe-Folien eines Skills: je Vorlage der Werkbank und je Layout (v0, v1, v2) eine Folie mit Mustertext im
Aussehen des Skills, 27 Folien, dazu je eine volle Code- und Agenda-Folie an den Grenzen der Werkbank
(``voller_inhalt``, Pruef-Version 8): 29 Folien.

Zwei Zwecke: Der Betreiber sieht die Standbilder an, bevor er einen Skill freigibt, und ein Programm prueft sie, ohne
Modell (Bildpruefung, ``bildpruefung.py``): Ein Pruefskript in der Folie misst nach dem Laden der Schriften den
Endzustand aller Animationen und setzt oben links sechs Quadrate (``MARKER``); gelesen werden sie als ein Bereich
(``MARKER_STREIFEN``) aus dem gerenderten Video.

Je Folie bis zu drei Renders. C, mit dem Skill: sein Stilblatt steht, wie im echten Video (``huelle.szene_html``),
nur kodiert an ``#szene`` (``data-skill-stil``), und das Lade-Skript der Huelle legt daraus zur Laufzeit das
Stilelement ``id="probe-skill"`` am Ende des Kopfs an, nach dem Stil der Werkbank (Pruef-Version 7: HyperFrames
schreibt die Bloecke im Kopf beim Rendern um, eine id im HTML ueberlebte das nicht). ``#szene`` traegt
``data-probe-stilblatt="ja"``; das Skript misst jedes Element ohne und mit diesem Block in derselben Seite und meldet
nur, was das Stilblatt verschlechtert. B, der Vergleichsrender
(``skill=None``, dieselbe Marke mit den Ersatzwerten des Skills, ``marke_mit_skill``; ``data-probe-stilblatt="nein"``)
misst einmal, absolut; dazu werden die Flaechen des Marken-Rahmens (``RAHMEN_BEREICHE``) zwischen C und B verglichen.
Ein Skill ohne Stilblatt hat kein C; sein Render mit dem Skill ist B selbst.

A, die Marke allein (Fix-Runde 6, P2): wirken die Ersatzwerte (``bildpruefung.ersatzwerte_wirken``), wird jede Folie
auch mit den Werten der Marke gerendert, wie sie gegeben sind, ``skill=None``, ohne Block. Die Wirkung der Ersatzwerte
ist eine Wirkung des Skills: ein Befund in B, den A nicht zeigt, ist ein Fehler; zeigen beide ihn, ist er nur
vorbestehend, wenn das ganze Bild ohne die Markerleiste (``BILD_OHNE_STREIFEN``) in B und A gleich ist, sonst ein
Fehler (ein Marker ist ein Bit je Art und Folie; ein neuer Befund derselben Art verschwaende hinter dem alten).
Vorbestehend ist nur, was A zeigt. Wirken keine Ersatzwerte, ist A per Bau gleich B und wird nicht gerendert.

Sichtbarkeit je Textfeld (Pruef-Version 8): mit Stilblatt dazu zwei Messbilder derselben Seite mit dem Skill
(``MESSBILD_ATTRIBUT``): das Kennbild faerbt jedes Textfeld in seiner eigenen Kennfarbe auf schwarzem Grund, das
Grundbild laesst den Text der Felder weg. Wo das normale Bild C sich vom Grundbild unterscheidet, ist Text zu sehen
(``bildpruefung.sichtbarkeit``). Ist ein Feld kaum sichtbar, kommen dieselben zwei Messbilder ohne Stilblatt dazu
(wie B); verdeckt ist es, wenn es ohne Stilblatt deutlich sichtbarer war. Laesst sich das nicht messen, hat die Folie
kein Ergebnis (fail-closed).

Jede Folie wird in einem eigenen Temp-Ordner gebaut (``index.html``, stille ``ton.wav``, ``schriften/``) und von
einem ``Renderer`` gerendert. ``WerkbankRenderer`` ist die echte Umsetzung ueber HyperFrames der Werkbank und ffmpeg;
sie startet nur, was die Werkbank schon startet (``npx --no-install``, nie ein Download) und ffmpeg. Anders als die
Werkbank rendert sie verlustfrei (``PROBE_KODIERUNG``: ``--crf 0 --chroma-subsampling 444``, fest im Code), damit das
Rauschen des Kodierers den Pixelvergleich der Rahmen nicht stoert; ``womit.kodierung`` nennt das. Beim Import
startet dieses Modul nichts und legt nichts an.

Geschrieben wird nur in die Ablage, nie in einen Skill-Ordner: ``<Ablage>/bildpruefung/<name>/<mandant>/`` (je
Skill und Marke; ``allgemein`` ohne Marke) haelt ``<vorlage>-v<layout>.png`` je Folie (nur vom Render mit
Skill) und ``ergebnis.json`` (reproduzierbar: feste Reihenfolge, keine Zeit, keine absoluten Pfade).
``ergebnis.json`` traegt ``pruefsumme`` des Skills und ``womit`` (Skript, Probe-Inhalt, Werkbank, Marke, Kodierung);
``bildpruefung.bild_freigabe`` erkennt daran, ob es zu genau diesem Inhalt und dieser Pruefung gehoert.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_slides import Schritt
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler

from .ablage import ablage
from .bildpruefung import (ABSOLUTE_BEFUNDE, BEFUNDE, BILD_BREITE, BILD_HOEHE, BILD_OHNE_STREIFEN, ERGEBNIS_DATEI,
                           FOLIE_ATTRIBUT, MARKER, MARKER_STREIFEN, MESSBILD_ATTRIBUT, MESSBILDER, PROBE_FOLIEN,
                           PROBE_FOLIEN_ART, PROBE_INHALT_DATEI, PROBE_LAYOUTS, PRUEF_VERSION, RAHMEN_BEREICHE,
                           SKILL_STIL_ATTRIBUT, STILBLATT_ATTRIBUT, auffaellige_felder, bereich_gleich,
                           ergebnis_ordner, ersatzwerte_wirken, folie_schluessel, ist_gesetzt, kleinster_anteil,
                           pruefskript, sichtbarkeit, verdeckte_felder, womit_berechnen)
from .grenzen import ALLGEMEIN, MANDANT, NAME
from .huelle import marke_mit_skill, szene_html
from .selektoren import KOMMENTAR, ZUSTAND, Ungemessen, kurz, sichtbarer_anfang, ungemessen_gruende
from .skill import Skill, SkillFehler, skill_laden
from .stilblatt import KONTRAST_MIN

PROBE_DAUER_S = 4.0
STANDBILD_BEI_S = 3.5
PROBE_ERKLAER = {"firma": "Musterfirma", "titel": "Probe", "stufe": "Probe", "stufe_nr": 1, "stufen": 3}
# Je Layout die Szene: Nummer 1, 2, 3 ergibt ueber video_slides.layout_variante v0, v1, v2; keine Blende
PROBE_SZENEN = {layout: {"nr": layout + 1, "uebergang": "schnitt"} for layout in PROBE_LAYOUTS}
PROBE_INHALT = PROBE_INHALT_DATEI
TON_RATE = 48_000
RENDER_ZEITLIMIT_S = 300.0
FFMPEG_ZEITLIMIT_S = 120.0
# Die Probe rendert verlustfrei (Abnahme Lauf 2): mit H.264 in 4:2:0 wichen mit gegen ohne Stilblatt einzelne Pixel der
# Rahmen-Bereiche in einem Block des Kodierers um bis zu 10 Stufen ab (Rauschen des Kodierers, kein Eingriff des
# Skills); verlustfrei gerendert waren es 0. Fest im Code: weder der Skill noch die Umgebung noch ein Aufrufer aendern
# diese Werte. Nur die Probe rendert so; Werkbank und echtes Video rendern weiter wie bisher. Steht als KODIERUNG in
# womit.kodierung des Ergebnisses; eine Aenderung hier aendert auch womit.skript (probe.py gehoert zu PRUEF_CODE).
PROBE_KODIERUNG = ("--crf", "0", "--chroma-subsampling", "444")
KODIERUNG = f"crf{PROBE_KODIERUNG[1]}-{PROBE_KODIERUNG[3]}"
GRUND_MAX = 200
NICHT_EINGERICHTET = "HyperFrames ist nicht eingerichtet."
KEINE_ABLAGE = "Keine Ablage; das Ergebnis der Bildprüfung hat keinen Ort."
FOLIE_UNBEKANNT = "Die Folie ließ sich nicht rendern."     # wenn ein Fehler keinen eigenen Text hat
UEBERLAUF = "Text läuft über."
SKRIPT_LIEF_NICHT = "Das Prüfskript lief nicht."
OHNE_STILBLATT = "Vergleich ohne Stilblatt: "        # vor dem Grund, wenn der Render ohne Stilblatt scheitert
NUR_MARKE = "Vergleich mit der Marke allein: "       # vor dem Grund, wenn Render A (die Marke allein) scheitert
RAHMEN_VERAENDERT = "Das Stilblatt verändert den Marken-Rahmen."
BEFUND_SAETZE = {"ueberlauf": UEBERLAUF,
                 "ausserhalb": "Das Stilblatt schiebt Text aus dem Bild.",
                 "verdeckt": "Das Stilblatt verdeckt Text.",
                 "kontrast": f"Das Stilblatt senkt den Kontrast unter {KONTRAST_MIN:g}.",
                 "rahmen": RAHMEN_VERAENDERT}
VORBESTEHEND = "{befund} vorbestehend (auch ohne Stilblatt)."
# Sichtbarkeit je Textfeld (Pruef-Version 8): verdeckt im Bild, ohne dass das Skript einen Befund "verdeckt" setzte
VERDECKT_IM_BILD = ("Das Stilblatt verdeckt Text im Bild: von {felder} Textfeld(ern) ist das am meisten verdeckte nur "
                    "zu {prozent} % sichtbar.")
SICHT_NICHT_MESSBAR = "Die Sichtbarkeit des Textes ließ sich nicht messen: "     # vor dem Grund (SichtFehler)
SICHTBARKEIT = "sichtbarkeit"         # Name des Befunds in vorbestehend und hinweise
# Fuellung der vollen Folien (voller_inhalt): Woerter, mit denen ein Text bis an seine Grenze verlaengert wird
_FUELLUNG = " und so weiter im Beispiel der Musterfirma, Schritt fuer Schritt erklaert"
ERSATZ_BEFUNDE = {"ueberlauf": "Überlauf", "ausserhalb": "Text außerhalb des Bildes, blass oder unsichtbar",
                  "verdeckt": "verdeckter Text", "kontrast": f"Kontrast unter {KONTRAST_MIN:g}"}
ERSATZ_FUEHRT_ZU = "Die Ersatzwerte des Skills führen zu: {befund}."
ERSATZ_VERAENDERT = ("Die Ersatzwerte des Skills verändern eine Folie, die schon ohne den Skill {befund} zeigt; ob es "
                     "schlimmer wurde, ist nicht messbar.")
UNGEMESSEN = ("Selektor {selektor} trifft auf keiner Probe-Folie ein Element; seine Regel würde nicht gemessen. "
              "Die Probe rendert nicht.")
UNGEMESSEN_ZUSTAND = ("Selektor {selektor} nennt die Klasse .{klasse}, die echte Szenen auch auf Folien tragen, deren "
                      "Probe-Folie sie nicht zeigt; seine Regel würde nicht gemessen. Die Probe rendert nicht.")
UNGEMESSEN_KOMMENTAR = ("Selektor {selektor}: ein Kommentar innerhalb eines Selektors ist nicht erlaubt; seine Regel "
                        "würde nicht gemessen. Die Probe rendert nicht.")
UNGEMESSEN_ANFANG = ("@keyframes {name}: der Schritt from (oder 0%) trägt nicht genau ein opacity mit dem Wert 0. "
                     "Solange ein Element auf seinen Takt wartet, zeigt es diesen Anfangszustand; die Messung sieht "
                     "nur den Endzustand, darum muss der Anfang unsichtbar sein. Die Probe rendert nicht.")
UNGEMESSEN_KEYFRAMES = ("Die @keyframes des Stilblatts ließen sich nicht sicher lesen; ob ihr Anfangszustand "
                        "unsichtbar ist, bleibt offen, sie würden nicht gemessen. Die Probe rendert nicht.")
MARKE_FEHLT = "Für Marke {mandant} fehlen ihre Werte (marke, ein dict); Probe-Folien werden nicht geschrieben."
MARKE_ZU_VIEL = ("Für allgemein gibt es keine Werte einer Marke (marke muss None sein); Probe-Folien werden nicht "
                 "geschrieben.")
_BODY_ENDE = "</body>"
_SZENE_ANFANG = '<div id="szene" '


class Renderer(Protocol):
    """Rendert eine Folie und liest aus dem Video ein Standbild und einen Bereich (rgb24)."""

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None: ...

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None: ...

    def bereich(self, mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int) -> bytes: ...


@dataclass(frozen=True)
class FolienMessung:
    """Was ein Render einer Probe-Folie ergibt: das Standbild (nur beim Render mit Skill), der Zustand der sechs
    Quadrate (``MARKER``), die Bytes der ``RAHMEN_BEREICHE`` in dieser Reihenfolge und, nur wenn verlangt (Renders B
    und A, wenn Ersatzwerte wirken), die Bytes des ganzen Bildes ohne die Markerleiste (``BILD_OHNE_STREIFEN``
    hintereinander)."""

    bild: Path | None
    marker: dict[str, bool]
    rahmen: tuple[bytes, ...]
    ganz: bytes | None = None


# --- Marker -----------------------------------------------------------------------------------


def _bytes_pruefen(daten: object, breite: int, hoehe: int, was: str) -> bytes:
    """Was ein ``Renderer`` als Bereich liefert, muss genau ``breite * hoehe * 3`` Bytes sein (``bytes`` oder
    ``bytearray``); sonst ``RenderFehler``."""
    erwartet = breite * hoehe * 3
    if not isinstance(daten, (bytes, bytearray)):
        raise RenderFehler(f"{was}: der Renderer lieferte keine Bytes ({type(daten).__name__}).")
    if len(daten) != erwartet:
        raise RenderFehler(f"{was}: {len(daten)} statt {erwartet} Bytes.")
    return bytes(daten)


def _marker_lesen(streifen: bytes) -> dict[str, bool]:
    """Die sechs Quadrate aus dem Bereich ``MARKER_STREIFEN``: je Mitte ein Pixel; ``lief`` ist gruen, die Befunde
    Magenta."""
    x0, y0, breite, _ = MARKER_STREIFEN
    zustand: dict[str, bool] = {}
    for name, (x, y) in MARKER.items():
        i = ((y - y0) * breite + (x - x0)) * 3
        rgb = (streifen[i], streifen[i + 1], streifen[i + 2])
        zustand[name] = ist_gesetzt(rgb, "gruen" if name == "lief" else "magenta")
    return zustand


# --- HTML einer Probe-Folie -------------------------------------------------------------------


def probe_inhalt() -> dict[str, dict]:
    """Die Mustertexte je Vorlage aus ``probe_inhalt.json``; jedes Mal frisch gelesen."""
    return json.loads(PROBE_INHALT.read_text(encoding="utf-8-sig"))


def probe_szene(layout: int) -> dict:
    """Die Szene der Probe-Folien im Layout ``layout`` (0, 1, 2): Nummer 1, 2, 3, keine Blende. Das Layout setzt allein
    ``video_slides.layout_variante``; passt es nicht, ``ValueError`` (nie Klassen von Hand)."""
    if layout not in PROBE_SZENEN:
        raise ValueError(f"Layout {layout!r} gibt es in der Probe nicht.")
    szene = dict(PROBE_SZENEN[layout])
    if video_slides.layout_variante(szene) != layout:
        raise ValueError(f"Szene {szene['nr']} ergibt nicht das Layout v{layout}.")
    return szene


def _auffuellen(text: str, grenze: int) -> str:
    """``text`` genau ``grenze`` Zeichen lang: mit ``_FUELLUNG`` (wiederholt) verlaengert oder abgeschnitten; das
    letzte Zeichen ist nie ein Leerzeichen (die Werkbank zaehlt es mit, die Seite zeigt es nicht)."""
    while len(text) < grenze:
        text += _FUELLUNG
    text = text[:grenze]
    return text[:-1] + "." if text.endswith(" ") else text


def groesste_anzahl(vorlage: str, name: str) -> int:
    """Wie viele Punkte die Werkbank im Listenfeld ``name`` der Vorlage ``vorlage`` hoechstens annimmt, gefragt bei
    ihrer eigenen Pruefung (``video_slides._felder_fehler``, nie abgeschrieben): die groesste Zahl bis 50, fuer die
    sie keinen Satz zu ``name`` meldet, sonst ``ValueError``."""
    groesste = 0
    for anzahl in range(1, 51):
        felder = {**probe_inhalt()[vorlage], name: ["Punkt"] * anzahl}
        if not any(f"{vorlage}: {name} " in satz for satz in video_slides._felder_fehler(vorlage, felder)):
            groesste = anzahl
    if groesste == 0:
        raise ValueError(f"Die Werkbank nimmt im Feld {name} der Vorlage {vorlage} keine Punkte an.")
    return groesste


def voller_inhalt(vorlage: str) -> dict:
    """Die Felder der vollen Probe-Folie ``vorlage`` (``bildpruefung.PROBE_VOLL``): so voll, wie die Grenzen der
    Werkbank es zulassen, und nicht mehr. Die Grenzen kommen aus ``video_slides`` selbst: Code mit
    ``CODE_ZEILEN_MAX`` Zeilen zu je ``CODE_ZEILE_MAX`` Zeichen, ``datei`` mit ``CODE_DATEI_MAX``, ``ueberschrift``
    mit ``ZEILE_MAX`` Zeichen; die Agenda mit so vielen Punkten, wie ihre Pruefung annimmt (``groesste_anzahl``), je
    ``PUNKT_MAX`` Zeichen. Die Texte sind die Mustertexte aus ``probe_inhalt.json``, verlaengert (``_auffuellen``),
    Code-Zeilen der Reihe nach wiederholt; Zeilennummern, markierte Zeilen und der aktive Punkt wie dort. Freiwillige
    Felder (``mehr``, ``bilder``) setzt sie nicht: die normalen Probe-Folien tragen sie auch nicht. ``ValueError``,
    wenn die Werkbank die Felder nicht annimmt oder es keine volle Folie der Vorlage gibt."""
    basis = probe_inhalt()[vorlage]
    if vorlage == "code":
        zeilen = basis["zeilen"]
        felder = {**basis, "ueberschrift": _auffuellen(basis["ueberschrift"], video_slides.ZEILE_MAX),
                  "datei": _auffuellen(basis["datei"], video_slides.CODE_DATEI_MAX),
                  "zeilen": [_auffuellen(zeilen[i % len(zeilen)] + "  #", video_slides.CODE_ZEILE_MAX)
                             for i in range(video_slides.CODE_ZEILEN_MAX)]}
    elif vorlage == "agenda":
        punkte = basis["punkte"]
        felder = {**basis, "punkte": [_auffuellen(punkte[i % len(punkte)], video_slides.PUNKT_MAX)
                                      for i in range(groesste_anzahl("agenda", "punkte"))]}
    else:
        raise ValueError(f"Eine volle Probe-Folie der Vorlage {vorlage!r} gibt es nicht.")
    fehler = video_slides._felder_fehler(vorlage, felder)
    if fehler:
        raise ValueError(f"Die volle Probe-Folie {vorlage} nimmt die Werkbank nicht an: {fehler[0]}")
    return felder


def probe_html(vorlage: str, skill: Skill | None, marke: dict | None = None, layout: int = 0, *, voll: bool = False,
               messbild: str | None = None) -> str:
    """HTML der Probe-Folie ``vorlage`` im Layout ``layout``: ein Schritt ueber ``PROBE_DAUER_S``, Erklaer-Rahmen ohne
    Figur, ohne Bild, mit dem Aussehen von ``skill`` (ohne Skill: die Werkbank) und dem Pruefskript der Bildpruefung
    vor ``</body>``. Mit ``voll`` die volle Folie (``voller_inhalt``), sonst die Mustertexte. ``#szene`` traegt
    ``FOLIE_ATTRIBUT`` (der Schluessel der Folie) und, nur fuer ein Messbild der Sichtbarkeit, ``MESSBILD_ATTRIBUT``
    mit ``messbild`` (``"kenn"`` oder ``"grund"``, ``bildpruefung.MESSBILDER``); ohne ``messbild`` ist es das normale
    Bild.

    Den Stil des Skills setzt ``huelle.szene_html`` ein, genau wie im echten Video: kodiert im Datenattribut
    ``SKILL_STIL_ATTRIBUT`` an ``#szene`` und mit dem Lade-Skript vor ``</body>``, das zur Laufzeit das Stilelement mit
    der id ``SKILL_STIL_ID`` am Ende des Kopfs anlegt. Diese Funktion setzt nur ``STILBLATT_ATTRIBUT`` an ``#szene``,
    ``"ja"`` genau dann, wenn das Datenattribut gesetzt ist und der Skill ein Stilblatt hat (nicht nur Leerraum), sonst
    ``"nein"``, und das Pruefskript vor ``</body>``, also nach dem Lade-Skript. Passen Datenattribut und Stilblatt
    nicht zusammen (eins da, das andere nicht), ist das ein ``ValueError``.
    ``SkillFehler``, wenn das Stilblatt des Skills eine Pruefung nicht besteht; ``ValueError``, wenn das HTML nicht
    die erwartete Form hat oder es das Layout nicht gibt."""
    if messbild is not None and messbild not in MESSBILDER:
        raise ValueError(f"Ein Messbild {messbild!r} gibt es nicht.")
    felder = voller_inhalt(vorlage) if voll else probe_inhalt()[vorlage]
    plan = [Schritt(vorlage, felder, 0.0, PROBE_DAUER_S, [])]
    html = szene_html(probe_szene(layout), plan, marke or {}, "ton.wav", PROBE_DAUER_S, skill,
                      erklaer=dict(PROBE_ERKLAER))
    anzahl = html.count(_BODY_ENDE)
    if anzahl != 1:
        raise ValueError(f"HTML der Probe-Folie hat {anzahl}-mal {_BODY_ENDE}, erwartet genau einmal.")
    if html.count(_SZENE_ANFANG) != 1:
        raise ValueError("HTML der Probe-Folie hat nicht genau ein Element #szene.")
    mit_block = f'{_SZENE_ANFANG}{SKILL_STIL_ATTRIBUT}="' in html
    mit_stilblatt = skill is not None and skill.stilblatt.strip() != ""
    if mit_block != mit_stilblatt:
        raise ValueError("HTML der Probe-Folie: Datenattribut des Skill-Stils passt nicht zum Stilblatt des Skills "
                         f"({'gesetzt' if mit_block else 'fehlt'}, Stilblatt {'da' if mit_stilblatt else 'leer'}).")
    art = "ja" if mit_block else "nein"
    kennung = f'{FOLIE_ATTRIBUT}="{folie_schluessel(vorlage, layout, voll)}" '
    if messbild is not None:
        kennung += f'{MESSBILD_ATTRIBUT}="{messbild}" '
    html = html.replace(_SZENE_ANFANG, f'{_SZENE_ANFANG}{kennung}{STILBLATT_ATTRIBUT}="{art}" ')
    return html.replace(_BODY_ENDE, pruefskript() + "\n" + _BODY_ENDE)


# --- eine Folie bauen und rendern -------------------------------------------------------------


def _stille_schreiben(pfad: Path, dauer_s: float) -> None:
    """Stille WAV: mono, 16 bit, ``TON_RATE``."""
    with wave.open(str(pfad), "wb") as ton:
        ton.setnchannels(1)
        ton.setsampwidth(2)
        ton.setframerate(TON_RATE)
        ton.writeframes(bytes(2 * round(dauer_s * TON_RATE)))


def _bauordner_fuellen(ordner: Path, html: str, marke: dict) -> Path:
    """Legt ``index.html``, ``ton.wav`` und ``schriften/`` in ``ordner``; gibt den Pfad der HTML-Datei zurueck."""
    html_datei = ordner / "index.html"
    html_datei.write_text(html, encoding="utf-8", newline="\n")
    _stille_schreiben(ordner / "ton.wav", PROBE_DAUER_S)
    (ordner / "schriften").mkdir()
    for name in video_slides.schrift_dateien(marke):
        shutil.copyfile(video_slides.SCHRIFTEN / name, ordner / "schriften" / name)
    return html_datei


def folie_messen(vorlage: str, skill: Skill | None, marke: dict | None, renderer: Renderer,
                 ziel_png: Path | None, layout: int = 0, *, ganz: bool = False, voll: bool = False,
                 messbild: str | None = None) -> FolienMessung:
    """Baut die Probe-Folie ``vorlage`` im Layout ``layout`` (mit ``skill`` oder ohne; mit ``voll`` die volle) in
    einem Temp-Ordner, rendert sie und liest bei ``STANDBILD_BEI_S`` die Quadrate (ein Bereich ``MARKER_STREIFEN``)
    und die ``RAHMEN_BEREICHE`` dieses Layouts, mit ``ganz`` danach die ``BILD_OHNE_STREIFEN``. Nur mit ``ziel_png``
    (der Render mit Skill) wird das Standbild dorthin gelegt; der Render ohne Skill laesst kein Bild. Ein Messbild
    (``messbild``, ``probe_html``) liest nur die Quadrate und das ganze Bild, keinen Rahmen, und legt nie ein Bild.

    ``SkillFehler`` aus der Huelle, ``RenderFehler`` aus dem Renderer, auch wenn er keinen Bereich der erwarteten
    Laenge liefert; der Temp-Ordner verschwindet in jedem Fall."""
    html = probe_html(vorlage, skill, marke, layout, voll=voll, messbild=messbild)
    if messbild is not None:
        ziel_png, ganz = None, True
    with tempfile.TemporaryDirectory(prefix="probe-", ignore_cleanup_errors=True) as tmp:
        ordner = Path(tmp)
        html_datei = _bauordner_fuellen(ordner, html, marke_mit_skill(marke or {}, skill))
        mp4 = ordner / "probe.mp4"
        renderer.rendern(html_datei, mp4)
        if ziel_png is not None:
            renderer.standbild(mp4, STANDBILD_BEI_S, ziel_png)
        x, y, breite, hoehe = MARKER_STREIFEN
        streifen = _bytes_pruefen(renderer.bereich(mp4, STANDBILD_BEI_S, x, y, breite, hoehe), breite, hoehe,
                                  "Die Markerleiste")
        rahmen = tuple(_bytes_pruefen(renderer.bereich(mp4, STANDBILD_BEI_S, *flaeche), flaeche[2], flaeche[3],
                                      "Ein Bereich des Rahmens")
                       for flaeche in (RAHMEN_BEREICHE[layout] if messbild is None else ()))
        bild = (b"".join(_bytes_pruefen(renderer.bereich(mp4, STANDBILD_BEI_S, *flaeche), flaeche[2], flaeche[3],
                                        "Ein Bereich des Bildes") for flaeche in BILD_OHNE_STREIFEN)
                if ganz else None)
    return FolienMessung(bild=ziel_png, marker=_marker_lesen(streifen), rahmen=rahmen, ganz=bild)


_SICHT_LIEF = ("kenn", "grund", "kenn_ohne", "grund_ohne")


@dataclass(frozen=True)
class Sicht:
    """Die Sichtbarkeit je Textfeld einer Folie mit Stilblatt (``_sicht_messen``): ob das Skript in den Messbildern
    lief (``kenn``, ``grund`` mit Skill; ``kenn_ohne``, ``grund_ohne`` ohne Stilblatt, ``None``, wenn nicht faellig),
    die Werte mit und ohne Skill (``bildpruefung.sichtbarkeit``) und die Nummern (ab 0) der auffaelligen und der
    verdeckten Felder."""

    lief: dict[str, bool | None]
    mit: list | None = None
    ohne: list | None = None
    auffaellig: tuple[int, ...] = ()
    verdeckt: tuple[int, ...] = ()


def _sicht_messen(vorlage: str, layout: int, voll: bool, skill: Skill, marke: dict | None, marke_ohne: dict,
                  renderer: Renderer, mit: FolienMessung, ohne: FolienMessung) -> Sicht:
    """Kennbild und Grundbild der Folie mit dem Skill, mit dem normalen Bild ``mit`` (C) die Sichtbarkeit je Feld;
    ist ein Feld auffaellig (``bildpruefung.auffaellige_felder``), dieselben zwei Messbilder ohne Stilblatt (wie B:
    ``skill=None``, ``marke_ohne``) mit dem normalen Bild ``ohne`` (B), und daraus die verdeckten Felder. Lief das
    Skript in einem der Bilder nicht, endet die Messung dort (``_bewerten`` meldet es). ``SichtFehler``, wenn sich
    die Bilder nicht auswerten lassen; Fehler der Renders wie ``folie_messen``."""
    kenn = folie_messen(vorlage, skill, marke, renderer, None, layout, voll=voll, messbild="kenn")
    grund = folie_messen(vorlage, skill, marke, renderer, None, layout, voll=voll, messbild="grund")
    lief: dict[str, bool | None] = {"kenn": kenn.marker["lief"], "grund": grund.marker["lief"], "kenn_ohne": None,
                                    "grund_ohne": None}
    if not (kenn.marker["lief"] and grund.marker["lief"] and mit.marker["lief"]):
        return Sicht(lief)
    werte_mit = sichtbarkeit(kenn.ganz or b"", mit.ganz or b"", grund.ganz or b"")
    auffaellig = tuple(auffaellige_felder(werte_mit))
    if not auffaellig:
        return Sicht(lief, werte_mit)
    kenn_ohne = folie_messen(vorlage, None, marke_ohne, renderer, None, layout, voll=voll, messbild="kenn")
    grund_ohne = folie_messen(vorlage, None, marke_ohne, renderer, None, layout, voll=voll, messbild="grund")
    lief.update(kenn_ohne=kenn_ohne.marker["lief"], grund_ohne=grund_ohne.marker["lief"])
    if not (kenn_ohne.marker["lief"] and grund_ohne.marker["lief"] and ohne.marker["lief"]):
        return Sicht(lief, werte_mit, None, auffaellig)
    werte_ohne = sichtbarkeit(kenn_ohne.ganz or b"", ohne.ganz or b"", grund_ohne.ganz or b"")
    return Sicht(lief, werte_mit, werte_ohne, auffaellig, tuple(verdeckte_felder(werte_mit, werte_ohne)))


def _bewerten(folie: str, mit: FolienMessung, ohne: FolienMessung | None,
              nur_marke: FolienMessung | None = None,
              sicht: Sicht | None = None) -> tuple[dict, list[str], list[str], list[dict]]:
    """Eintrag fuer ``folien``, Fehler, Hinweise und vorbestehende Befunde einer Probe-Folie (``folie`` ist ihr
    Schluessel ``<vorlage>-v<layout>``). ``mit`` ist der Render mit dem Skill (C, oder ohne Stilblatt B), ``ohne`` der
    Vergleichsrender B ohne Block (nur mit Stilblatt), ``nur_marke`` Render A, die Marke allein (nur, wenn
    Ersatzwerte wirken).

    ``skript_lief`` haelt je Render, ob das Skript lief: ``{"mit": bool, "ohne": bool, "nur_marke": bool}``, ``None``
    fuer einen Render, der nicht faellig war. Fehlt ``lief`` in einem der Renders, gibt es nur diesen einen Satz und
    keine weitere Aussage. Mit Stilblatt ist jeder Befund in C ein Fehler (das Skript hat dort schon jedes Element mit
    sich selbst ohne den Block verglichen), dazu ein ungleicher Bereich des Rahmens zwischen C und B (der Satz zum
    Rahmen nur einmal). Ohne Stilblatt und ohne Ersatzwerte zaehlt wie bisher nur der Ueberlauf.

    Ohne Ersatzwerte ist, was B absolut zeigt, vorbestehend (B ist dann per Bau die Marke allein). Mit Ersatzwerten
    entscheidet je Befund aus ``ABSOLUTE_BEFUNDE`` der Vergleich von B mit A (``ersatzwerte``: die Marker von B und A
    und ``bild_gleich``, B gleich A ohne die Markerleiste, verglichen nur, wenn beide einen Befund zeigen): nur in B ist
    ein Fehler (``ERSATZ_FUEHRT_ZU``), in beiden mit gleichem Bild vorbestehend, in beiden mit anderem Bild ein Fehler
    (``ERSATZ_VERAENDERT``), nur in A nichts. Ein anderer Rahmen zwischen B und A allein ist kein Fehler: ein
    Ersatz-Akzent faerbt den Rahmen einer Marke ohne Akzent zu Recht um.

    Mit Stilblatt kommt ``sicht`` dazu (``_sicht_messen``; ``skript_lief`` nennt auch ``kenn``, ``grund``,
    ``kenn_ohne`` und ``grund_ohne``, ohne Stilblatt ``None``): ``sichtbarkeit`` haelt die Zahl der Textfelder, den
    kleinsten sichtbaren Anteil mit und ohne Skill und die Nummern (ab 1) der auffaelligen und der verdeckten Felder.
    Ein verdecktes Feld setzt den Befund ``verdeckt`` (Satz ``VERDECKT_IM_BILD``, wenn das Skript ihn nicht schon
    gesetzt hatte); ein auffaelliges Feld, das ohne Skill ebenso wenig sichtbar ist, ist vorbestehend
    (``SICHTBARKEIT``). Ohne ``sicht`` bei einer Folie mit Stilblatt ist das ein ``ValueError``."""
    if (sicht is None) != (ohne is None):
        raise ValueError("Die Sichtbarkeit gehoert genau zu den Folien mit Stilblatt.")
    eintrag: dict = {"bild": f"{folie}.png"}
    lief = {"mit": mit.marker["lief"], "ohne": None if ohne is None else ohne.marker["lief"],
            "nur_marke": None if nur_marke is None else nur_marke.marker["lief"],
            **{k: None if sicht is None else sicht.lief[k] for k in _SICHT_LIEF}}
    gemessen = sicht is None or (sicht.mit is not None and (not sicht.auffaellig or sicht.ohne is not None))
    if not (lief["mit"] and all(w is not False for w in lief.values()) and gemessen):
        eintrag.update({name: None for name in BEFUNDE}, rahmen_gleich=None, skript_lief=lief, ersatzwerte=None,
                       sichtbarkeit=None)
        return eintrag, [f"Probe-Folie {folie}: {SKRIPT_LIEF_NICHT}"], [], []
    rahmen_gleich = (None if ohne is None
                     else all(bereich_gleich(a, b) for a, b in zip(mit.rahmen, ohne.rahmen, strict=True)))
    eintrag.update({name: mit.marker[name] for name in BEFUNDE}, rahmen_gleich=rahmen_gleich, skript_lief=lief)
    eintrag["sichtbarkeit"] = None if sicht is None else {
        "felder": len(sicht.mit or []), "kleinster_mit": kleinster_anteil(sicht.mit or []),
        "kleinster_ohne": None if sicht.ohne is None else kleinster_anteil(sicht.ohne),
        "auffaellig": [nr + 1 for nr in sicht.auffaellig], "verdeckt": [nr + 1 for nr in sicht.verdeckt]}
    if ohne is not None:
        gesetzt = [name for name in BEFUNDE if mit.marker[name] or (name == "rahmen" and not rahmen_gleich)]
        fehler = [f"Probe-Folie {folie}: {BEFUND_SAETZE[name]}" for name in gesetzt]
        if sicht is not None and sicht.verdeckt:
            eintrag["verdeckt"] = True
            if "verdeckt" not in gesetzt:
                fehler.append(f"Probe-Folie {folie}: " + VERDECKT_IM_BILD.format(
                    felder=len(sicht.mit or []), prozent=round(100 * min(
                        (sicht.mit or [])[nr][1] / (sicht.mit or [])[nr][0] for nr in sicht.verdeckt))))
    elif nur_marke is None:
        fehler = [f"Probe-Folie {folie}: {UEBERLAUF}"] if mit.marker["ueberlauf"] else []
    else:
        fehler = []
    if nur_marke is None:
        eintrag["ersatzwerte"] = None
        vorher = [name for name in ABSOLUTE_BEFUNDE if ohne is not None and ohne.marker[name]]
    else:
        b = mit if ohne is None else ohne
        beide = [name for name in ABSOLUTE_BEFUNDE if b.marker[name] and nur_marke.marker[name]]
        bild_gleich = None if not beide else bereich_gleich(b.ganz or b"", nur_marke.ganz or b"")
        eintrag["ersatzwerte"] = {"mit_ersatz": {name: b.marker[name] for name in ABSOLUTE_BEFUNDE},
                                  "nur_marke": {name: nur_marke.marker[name] for name in ABSOLUTE_BEFUNDE},
                                  "bild_gleich": bild_gleich}
        vorher = beide if bild_gleich else []
        for name in ABSOLUTE_BEFUNDE:
            if b.marker[name] and not nur_marke.marker[name]:
                fehler.append(f"Probe-Folie {folie}: {ERSATZ_FUEHRT_ZU.format(befund=ERSATZ_BEFUNDE[name])}")
            elif name in beide and not bild_gleich:
                fehler.append(f"Probe-Folie {folie}: {ERSATZ_VERAENDERT.format(befund=ERSATZ_BEFUNDE[name])}")
    if sicht is not None and set(sicht.auffaellig) - set(sicht.verdeckt):
        vorher = [*vorher, SICHTBARKEIT]
    hinweise = [f"Probe-Folie {folie}: {VORBESTEHEND.format(befund=name)}" for name in vorher]
    return eintrag, fehler, hinweise, [{"folie": folie, "befund": name} for name in vorher]


# --- alle Probe-Folien eines Skills -----------------------------------------------------------


def _ergebnis_schreiben(probe_ordner: Path, ergebnis: dict) -> None:
    """Der einzige Ort, an dem ``ergebnis.json`` entsteht: feste Reihenfolge, UTF-8, ``\\n``. Atomar: erst eine
    Temp-Datei im selben Ordner, dann ``os.replace``; misslingt das, bleibt keine Temp-Datei liegen."""
    text = json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n"
    griff, temp = tempfile.mkstemp(prefix=".ergebnis-", suffix=".tmp", dir=probe_ordner)
    fertig = False
    try:
        with os.fdopen(griff, "w", encoding="utf-8", newline="\n") as datei:
            datei.write(text)
        os.replace(temp, probe_ordner / ERGEBNIS_DATEI)
        fertig = True
    finally:
        if not fertig:
            with contextlib.suppress(OSError):
                os.unlink(temp)


def _ergebnis_fehlgeschlagen(probe_ordner: Path, ausnahme: Exception) -> str:
    """Satz, wenn ``ergebnis.json`` nicht geschrieben wurde; ein altes ``ergebnis.json`` wird, wenn moeglich,
    entfernt, damit es nicht still neben neuen Bildern steht."""
    satz = f"{ERGEBNIS_DATEI} ließ sich nicht schreiben ({type(ausnahme).__name__})."
    alt = probe_ordner / ERGEBNIS_DATEI
    try:
        if not (alt.is_file() or alt.is_symlink()):
            return satz
        alt.unlink()
    except OSError:
        return satz + f" Das alte {ERGEBNIS_DATEI} ließ sich nicht entfernen und ist veraltet."
    return satz + f" Das alte {ERGEBNIS_DATEI} wurde entfernt."


def _kurz(text: str) -> str:
    """Ein fremder Fehlertext fuer einen Satz: hoechstens ``GRUND_MAX`` Zeichen."""
    return text if len(text) <= GRUND_MAX else text[:GRUND_MAX - 1] + "…"


def _grund(ausnahme: Exception) -> str:
    """Nie leerer Grund fuer den Satz einer gescheiterten Folie; ohne Pfad, hoechstens ``GRUND_MAX`` Zeichen."""
    if isinstance(ausnahme, RenderFehler):
        text = str(ausnahme.grund or "")
    elif isinstance(ausnahme, SkillFehler):
        text = "; ".join(ausnahme.fehler) or str(ausnahme)
    elif isinstance(ausnahme, ValueError):
        text = str(ausnahme)
    else:                                   # OSError, wave.Error: nur die Art, nie ein Pfad
        text = f"Eine Datei der Folie ließ sich nicht anlegen oder schreiben ({type(ausnahme).__name__})."
    return _kurz(text.strip() or FOLIE_UNBEKANNT)


def _ziel_vorbereiten(wurzel: Path, name: str, mandant: str) -> Path | str:
    """``<wurzel>/bildpruefung/<name>/<mandant>`` als echter Ordner (angelegt, wenn er fehlt), oder der Satz, warum
    nicht: ``bildpruefung``, ``<name>`` oder ``<mandant>`` ist eine Verknuepfung (auch Junction), eine Datei oder liegt
    aufgeloest woanders. Ein solcher Eintrag wird nie beschrieben."""
    ziel = ergebnis_ordner(wurzel, name, mandant)
    try:
        soll = ergebnis_ordner(Path(wurzel).resolve(), name, mandant)
        for eintrag, erwartet in ((ziel.parents[1], soll.parents[1]), (ziel.parent, soll.parent), (ziel, soll)):
            if os.path.lexists(eintrag) and (eintrag.is_symlink() or not eintrag.is_dir()
                                             or eintrag.resolve() != erwartet):
                return (f"Der Eintrag bildpruefung/{name}/{mandant} der Ablage ist eine Verknüpfung oder kein "
                        "Ordner; Probe-Folien werden nicht geschrieben.")
            eintrag.mkdir(exist_ok=True)
    except OSError as ausnahme:
        return f"Der Ordner bildpruefung/{name}/{mandant} ließ sich nicht anlegen ({type(ausnahme).__name__})."
    return ziel


def _abgewiesen(name: str | None, mandant: str | None, skill: Skill, satz: str) -> dict:
    """Ergebnis ohne Render (nichts geschrieben): nie bestanden, ``womit`` leer."""
    return {"skill": name, "mandant": mandant, "version": PRUEF_VERSION, "pruefsumme": skill.pruefsumme,
            "womit": None, "bestanden": False, "folien": {}, "fehler": [satz], "hinweise": [], "vorbestehend": []}


NICHT_LADBAR = "Der Skill-Ordner lässt sich nicht laden; Probe-Folien werden nicht geschrieben."
NICHT_AUF_DER_PLATTE = "Der Skill im Speicher ist nicht der auf der Platte; Probe-Folien werden nicht geschrieben."


def _wie_auf_der_platte(skill: Skill) -> str | None:
    """``None``, wenn ``skill_laden(skill.ordner)`` jetzt genau diesen Skill liefert (Name, Pruefsumme, ``stil``,
    ``stilblatt``, ``anleitung``); sonst der Satz. Die Pruefsumme allein reicht nicht: ein mit ``dataclasses.replace``
    veraendertes Objekt behaelt sie, und die Probe wuerde ein Stilblatt bewerten, das nie im Ordner stand, und das
    Ergebnis an die Pruefsumme des Ordners binden. Wirft nie."""
    try:
        frisch = skill_laden(Path(skill.ordner))
    except Exception:   # noqa: BLE001 - jeder Fehler beim Laden heisst: nicht pruefen
        return NICHT_LADBAR
    gleich = (frisch.name == skill.name and frisch.pruefsumme == skill.pruefsumme and frisch.stil == skill.stil
              and frisch.stilblatt == skill.stilblatt and frisch.anleitung == skill.anleitung)
    return None if gleich else NICHT_AUF_DER_PLATTE


def _bild_entfernen(ziel_png: Path) -> None:
    with contextlib.suppress(OSError):
        ziel_png.unlink(missing_ok=True)


def _alte_bilder_entfernen(ziel: Path) -> None:
    """Kein altes Standbild bleibt neben einem neuen Ergebnis: die Bilder aller ``PROBE_FOLIEN`` und die der
    Pruefversion 1 (``<vorlage>.png``)."""
    for stamm in (*PROBE_FOLIEN, *video_slides.VORLAGEN):
        _bild_entfernen(ziel / f"{stamm}.png")


_FOLIEN_FEHLER = (RenderFehler, ValueError, OSError, wave.Error)   # ValueError umfasst SkillFehler


def _ungemessen(skill: Skill, marke: dict | None) -> list[Ungemessen]:
    """Die Selektoren des Stilblatts, deren Regel die Probe nicht messen wuerde (``selektoren.ungemessen_gruende``):
    ein Kommentar im Selektor, eine Klasse aus ``selektoren.ZUSTANDS_KLASSEN``, oder kein Treffer auf den 29
    Probe-Folien mit dem Skill. ``[]``, wenn sich eine Folie nicht bauen laesst: dann scheitert sie in der Schleife
    der Probe ohnehin, mit ihrem eigenen Satz."""
    try:
        seiten = [probe_html(vorlage, skill, marke, layout, voll=voll)
                  for vorlage, layout, voll in PROBE_FOLIEN_ART.values()]
    except _FOLIEN_FEHLER:
        return []
    return ungemessen_gruende(skill.stilblatt, seiten)


def _ungemessen_satz(u: Ungemessen) -> str:
    if u.grund == KOMMENTAR:
        return UNGEMESSEN_KOMMENTAR.format(selektor=kurz(u.selektor))
    if u.grund == ZUSTAND:
        return UNGEMESSEN_ZUSTAND.format(selektor=kurz(u.selektor), klasse=u.klasse)
    return UNGEMESSEN.format(selektor=kurz(u.selektor))


def _anfang_saetze(skill: Skill) -> list[str]:
    """Je ``@keyframes``-Block mit sichtbarem Anfang ein Satz (``UNGEMESSEN_ANFANG``, Entscheidung N), oder
    ``UNGEMESSEN_KEYFRAMES``, wenn sich das nicht sicher sagen laesst. Haengt nicht an den gebauten Folien: ein
    Stilblatt, das die Huelle abweist, wird hier trotzdem beurteilt. Wirft nie."""
    namen = sichtbarer_anfang(getattr(skill, "stilblatt", None))
    if namen is None:
        return [UNGEMESSEN_KEYFRAMES]
    return [UNGEMESSEN_ANFANG.format(name=name) for name in namen]


def probe_folien(skill: Skill, *, mandant: str = ALLGEMEIN, marke: dict | None = None,
                 renderer: Renderer | None = None, wurzel: Path | None = None) -> dict:
    """Rendert jede Vorlage der Werkbank in jedem der drei Layouts als Probe-Folie im Aussehen von ``skill`` und
    prueft sie im Bild: 29 Folien (``bildpruefung.PROBE_FOLIEN``, Schluessel ``<vorlage>-v<layout>``, die zwei
    vollen ``<vorlage>-voll-v<layout>``).

    Je Folie: der Render mit dem Skill (Standbild nach ``<vorlage>-v<layout>.png``), mit Stilblatt der
    Vergleichsrender ohne sein Stilblatt (``skill=None`` mit derselben Marke ``marke_mit_skill(marke, skill)``; kein
    Bild) und, wenn die Ersatzwerte wirken (``bildpruefung.ersatzwerte_wirken(marke, skill)``, fuer ``allgemein``
    immer), Render A mit der Marke, wie sie gegeben ist (``skill=None``, kein Bild). Ein Skill, dessen Stilblatt leer
    ist, hat keinen Vergleichsrender ohne Stilblatt. Mit Stilblatt danach Kennbild und Grundbild mit dem Skill, und
    nur fuer eine auffaellige Folie dieselben zwei ohne Stilblatt (``_sicht_messen``). Auswertung je Folie:
    ``_bewerten``.

    Vor dem ersten Render: Jeder Selektor jeder Regel des Stilblatts (jedes Glied einer Liste fuer sich) muss auf
    mindestens einer der 29 Probe-Folien mit dem Skill ein Element treffen, darf keine Klasse aus
    ``selektoren.ZUSTANDS_KLASSEN`` nennen, und im Selektor-Teil seiner Regel darf nach dem ersten Zeichen kein
    Kommentar stehen (``selektoren.ungemessen_gruende``). Und jeder ``@keyframes``-Block muss in seinem Schritt
    ``from`` (oder ``0%``) genau ein ``opacity`` mit dem Wert null tragen (``selektoren.sichtbarer_anfang``,
    Entscheidung N): gemessen wird nur der Endzustand, ein wartendes Element zeigt den Anfang. Sonst wird nichts
    gerendert; das Ergebnis nennt je solchen Selektor und je solchen Block einen Satz (``UNGEMESSEN``,
    ``UNGEMESSEN_ZUSTAND``, ``UNGEMESSEN_KOMMENTAR``, dann ``UNGEMESSEN_ANFANG`` oder ``UNGEMESSEN_KEYFRAMES``), hat
    keine Folien, ist nicht bestanden und wird geschrieben wie jedes andere.

    Ein Ergebnis gilt je Skill und Marke: ``mandant`` ist die Kennung der Marke (``grenzen.MANDANT`` genau), ``marke``
    ihre Werte. Fuer ``allgemein`` (das Aussehen der Werkbank ohne Marke) muss ``marke`` ``None`` sein, fuer jede
    andere Marke ein dict; sonst wird nichts gerendert und nichts geschrieben (``MARKE_ZU_VIEL``, ``MARKE_FEHLT``).
    Ort ist ``<wurzel>/bildpruefung/<name>/<mandant>/`` (ohne ``wurzel`` die Ablage aus der Umgebung), nie der
    Skill-Ordner; auch der Muster-Skill im Programm-Ordner wird so geprueft. Schreibt dort ``ergebnis.json``
    (``{"skill", "mandant", "version", "pruefsumme", "womit", "bestanden", "folien", "fehler", "hinweise",
    "vorbestehend"}``) und gibt es zurueck. ``bestanden`` nur, wenn alle 29 Folien in allen faelligen Renders
    gemessen sind, ueberall ``skript_lief`` gilt (auch in Render A) und ``fehler`` leer ist; ``vorbestehend`` aendert
    daran nichts. Eine Folie,
    die in einem ihrer Renders nicht gebaut, gerendert, gelesen oder gespeichert werden kann (``RenderFehler``,
    ``ValueError`` samt ``SkillFehler``, ``OSError``, ``wave.Error``), ist ein nie leerer Satz in ``fehler``, hat
    kein Bild und fehlt in ``folien``; die anderen laufen weiter. Laesst sich ``ergebnis.json`` nicht schreiben, ist
    auch das ein Satz, und ein altes ``ergebnis.json`` wird, wenn moeglich, entfernt.

    Nichts gerendert und nichts geschrieben (auch kein ``ergebnis.json``; ein altes bleibt, es gilt nur fuer seine
    Pruefsumme und seinen Pruefstand) wird, wenn Name oder Marke die Namensregel nicht erfuellen, ``marke`` nicht zur
    Kennung passt, ``skill`` nicht genau der ist, den ``skill_laden(skill.ordner)`` jetzt liefert (gleiche
    Pruefsumme, ``stil``, ``stilblatt`` und ``anleitung``; ``NICHT_AUF_DER_PLATTE``, ``NICHT_LADBAR``), es keine
    Ablage gibt, HyperFrames nicht eingerichtet ist und kein anderer Renderer als
    ``WerkbankRenderer`` gegeben ist (ohne ``renderer`` wird ``WerkbankRenderer`` genommen), ``womit`` nicht lesbar
    ist oder ``bildpruefung``, ``<name>`` oder ``<mandant>`` in der Ablage eine Verknuepfung oder kein Ordner ist."""
    name = skill.name if isinstance(skill.name, str) and NAME.fullmatch(skill.name) else None
    if name is None:
        return _abgewiesen(None, None, skill, "Der Skill-Name erfüllt die Namensregel nicht; Probe-Folien werden "
                                              "nicht geschrieben.")
    if not isinstance(mandant, str) or MANDANT.fullmatch(mandant) is None:
        return _abgewiesen(name, None, skill, "Die Kennung der Marke erfüllt die Namensregel nicht; Probe-Folien "
                                              "werden nicht geschrieben.")
    if mandant == ALLGEMEIN and marke is not None:
        return _abgewiesen(name, mandant, skill, MARKE_ZU_VIEL)
    if mandant != ALLGEMEIN and not isinstance(marke, dict):
        return _abgewiesen(name, mandant, skill, MARKE_FEHLT.format(mandant=mandant))
    anders = _wie_auf_der_platte(skill)
    if anders is not None:
        return _abgewiesen(name, mandant, skill, anders)
    if wurzel is None:
        wurzel = ablage()
    if wurzel is None or not Path(wurzel).is_dir():
        return _abgewiesen(name, mandant, skill, KEINE_ABLAGE)
    if renderer is None or isinstance(renderer, WerkbankRenderer):
        if not video_rendern.eingerichtet():
            return _abgewiesen(name, mandant, skill, NICHT_EINGERICHTET)
        renderer = renderer or WerkbankRenderer()
    marke_ohne = marke_mit_skill(marke or {}, skill)        # dasselbe Aussehen, nur ohne das Stilblatt
    try:
        womit = {**womit_berechnen(marke, skill), "kodierung": KODIERUNG}
    except (OSError, ValueError) as ausnahme:
        return _abgewiesen(name, mandant, skill,
                           f"Der Stand der Prüfung ließ sich nicht lesen ({type(ausnahme).__name__}).")
    ziel = _ziel_vorbereiten(Path(wurzel), name, mandant)
    if isinstance(ziel, str):
        return _abgewiesen(name, mandant, skill, ziel)
    _alte_bilder_entfernen(ziel)
    mit_stilblatt = skill.stilblatt.strip() != ""
    ersatz = ersatzwerte_wirken(marke, skill)              # dieselbe Funktion wie die Sperre: marke_mit_skill
    folien: dict[str, dict] = {}
    fehler: list[str] = [*(_ungemessen_satz(u) for u in _ungemessen(skill, marke)), *_anfang_saetze(skill)]
    hinweise: list[str] = []
    vorbestehend: list[dict] = []
    for folie, (vorlage, layout, voll) in PROBE_FOLIEN_ART.items() if not fehler else ():
        ziel_png = ziel / f"{folie}.png"
        try:
            ziel_png.unlink(missing_ok=True)         # kein altes Bild bleibt neben einem neuen Fehler stehen
            mit = folie_messen(vorlage, skill, marke, renderer, ziel_png, layout, voll=voll,
                               ganz=mit_stilblatt or ersatz)
        except _FOLIEN_FEHLER as ausnahme:
            _bild_entfernen(ziel_png)
            fehler.append(f"Probe-Folie {folie}: {_grund(ausnahme)}")
            continue
        ohne: FolienMessung | None = None
        if mit_stilblatt:
            try:
                ohne = folie_messen(vorlage, None, marke_ohne, renderer, None, layout, voll=voll, ganz=True)
            except _FOLIEN_FEHLER as ausnahme:
                _bild_entfernen(ziel_png)
                fehler.append(f"Probe-Folie {folie}: {OHNE_STILBLATT}{_grund(ausnahme)}")
                continue
        nur_marke: FolienMessung | None = None
        if ersatz:
            try:
                nur_marke = folie_messen(vorlage, None, marke, renderer, None, layout, voll=voll, ganz=True)
            except _FOLIEN_FEHLER as ausnahme:
                _bild_entfernen(ziel_png)
                fehler.append(f"Probe-Folie {folie}: {NUR_MARKE}{_grund(ausnahme)}")
                continue
        sicht: Sicht | None = None
        if ohne is not None:
            try:
                sicht = _sicht_messen(vorlage, layout, voll, skill, marke, marke_ohne, renderer, mit, ohne)
            except _FOLIEN_FEHLER as ausnahme:      # SichtFehler ist ein ValueError: fail-closed wie ein Render
                _bild_entfernen(ziel_png)
                fehler.append(f"Probe-Folie {folie}: {SICHT_NICHT_MESSBAR}{_grund(ausnahme)}")
                continue
        eintrag, saetze, notizen, vorher = _bewerten(folie, mit, ohne, nur_marke, sicht)
        folien[folie] = eintrag
        fehler += saetze
        hinweise += notizen
        vorbestehend += vorher
    vollstaendig = (list(folien) == list(PROBE_FOLIEN)
                    and all(e["skript_lief"]["mit"] is True and all(w is not False for w in e["skript_lief"].values())
                            for e in folien.values()))
    ergebnis = {"skill": name, "mandant": mandant, "version": PRUEF_VERSION, "pruefsumme": skill.pruefsumme,
                "womit": womit,
                "bestanden": vollstaendig and not fehler, "folien": folien, "fehler": fehler, "hinweise": hinweise,
                "vorbestehend": vorbestehend}
    try:
        _ergebnis_schreiben(ziel, ergebnis)
    except (OSError, ValueError) as ausnahme:
        ergebnis = {**ergebnis, "bestanden": False, "fehler": [*fehler, _ergebnis_fehlgeschlagen(ziel, ausnahme)]}
    return ergebnis


# --- echte Umsetzung: HyperFrames der Werkbank und ffmpeg -------------------------------------


def standbild_argumente(mp4: Path, sekunde: float, ziel: Path) -> list[str]:
    """ffmpeg: ein Bild bei ``sekunde`` als PNG."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", str(ziel)]


def bereich_argumente(mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int, ziel: Path) -> list[str]:
    """ffmpeg: ein Bereich bei ``sekunde`` als rohe Bytes RGB (rgb24, zeilenweise). Vor dem Zuschnitt wird nach RGB
    gewandelt, damit der Zuschnitt nicht an der Farbunterabtastung des Videos (yuv420p) rundet."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", "-vf", f"format=rgb24,crop={breite}:{hoehe}:{x}:{y}", "-f", "rawvideo",
            "-pix_fmt", "rgb24", str(ziel)]


def _ffmpeg(args: list[str], zeitlimit_s: float = FFMPEG_ZEITLIMIT_S) -> None:
    """Startet ffmpeg ohne Shell, mit ``stdin=DEVNULL`` und Ausgabe in eine Temp-Datei (nie in eine Pipe)."""
    programm = shutil.which(args[0])
    if programm is None:
        raise RenderFehler(f"Programm {args[0]} nicht gefunden.")
    try:
        with tempfile.TemporaryFile() as protokoll:
            lauf = subprocess.run([programm, *args[1:]], stdin=subprocess.DEVNULL, stdout=protokoll,
                                  stderr=subprocess.STDOUT, timeout=zeitlimit_s, check=False)
    except subprocess.TimeoutExpired:
        raise RenderFehler("Zeitlimit bei ffmpeg überschritten.") from None
    except subprocess.SubprocessError as ausnahme:
        raise RenderFehler(f"ffmpeg ist fehlgeschlagen ({type(ausnahme).__name__}).") from None
    except OSError as ausnahme:
        raise RenderFehler(f"ffmpeg ließ sich nicht starten ({type(ausnahme).__name__}).") from None
    if lauf.returncode != 0:
        raise RenderFehler(f"ffmpeg endete mit Exit {lauf.returncode}.")


def probe_render_argumente(komposition: Path, ziel: Path) -> list[str]:
    """HyperFrames fuer eine Probe-Folie: die Argumente der Werkbank aus derselben Quelle
    (``video_rendern.render_argumente``, zur Laufzeit geholt, nie abgeschrieben) und dahinter nur
    ``PROBE_KODIERUNG`` (verlustfrei)."""
    return [*video_rendern.render_argumente(komposition, ziel), *PROBE_KODIERUNG]


class WerkbankRenderer:
    """Rendert mit HyperFrames der Werkbank verlustfrei (``probe_render_argumente``: die Argumente der Werkbank plus
    ``PROBE_KODIERUNG``) und liest Bild, Pixel und Bereiche mit ffmpeg.

    Gestartet wird wie in ``video_rendern.rendern``: ueber ``video_rendern._lauf`` (ohne Shell, Ausgabe in eine
    Temp-Datei, beim Zeitlimit der ganze Prozessbaum beendet), im Arbeitsordner ``video_rendern.WERKBANK`` und mit
    ``DO_NOT_TRACK=1``. HyperFrames nimmt nur Kompositionen im Projektordner an: Der Bauordner wird wie in
    ``video_rendern.szene_rendern`` nach ``WERKBANK/renders/probe-<8 hex>`` gespiegelt und danach entfernt, auch wenn
    der Render scheitert. Die Kodierung ist kein Parameter: sie steht fest in ``PROBE_KODIERUNG``."""

    def __init__(self, zeitlimit_s: float = RENDER_ZEITLIMIT_S) -> None:
        self.zeitlimit_s = zeitlimit_s

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None:
        if not video_rendern.eingerichtet():
            raise RenderFehler(NICHT_EINGERICHTET)
        html_datei, ziel_mp4 = Path(html_datei), Path(ziel_mp4)
        spiegel = video_rendern.WERKBANK / "renders" / f"probe-{uuid.uuid4().hex[:8]}"
        try:
            try:
                shutil.copytree(html_datei.parent, spiegel)
            except OSError as ausnahme:
                raise RenderFehler(f"Der Bauordner ließ sich nicht spiegeln ({type(ausnahme).__name__}).") from None
            komposition, roh = (spiegel / html_datei.name).resolve(), (spiegel / "roh.mp4").resolve()
            umgebung = {**os.environ, "DO_NOT_TRACK": "1"}          # wie video_rendern.rendern
            code = video_rendern._lauf(probe_render_argumente(komposition, roh), self.zeitlimit_s,
                                       video_rendern.WERKBANK, umgebung)
            if code != 0 or not roh.is_file():
                raise RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
            ziel_mp4.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(roh, ziel_mp4)
        except OSError as ausnahme:
            raise RenderFehler(f"Eine Datei des Renders ließ sich nicht anlegen oder kopieren "
                               f"({type(ausnahme).__name__}).") from None
        except subprocess.SubprocessError as ausnahme:     # video_rendern faengt das selbst; nur zur Sicherheit
            raise RenderFehler(f"Der Render ist fehlgeschlagen ({type(ausnahme).__name__}).") from None
        finally:
            shutil.rmtree(spiegel, ignore_errors=True)

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None:
        ziel_png = Path(ziel_png)
        try:
            ziel_png.parent.mkdir(parents=True, exist_ok=True)
        except OSError as ausnahme:
            art = type(ausnahme).__name__
            raise RenderFehler(f"Der Ordner des Standbilds ließ sich nicht anlegen ({art}).") from None
        _ffmpeg(standbild_argumente(Path(mp4), sekunde, ziel_png))
        if not ziel_png.is_file():
            raise RenderFehler("Das Standbild fehlt.")

    def bereich(self, mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int) -> bytes:
        werte = (x, y, breite, hoehe)
        if (not all(isinstance(z, int) and not isinstance(z, bool) for z in werte) or breite <= 0 or hoehe <= 0
                or x < 0 or y < 0 or x + breite > BILD_BREITE or y + hoehe > BILD_HOEHE):
            raise RenderFehler("Der Bereich liegt nicht ganz im Bild.")
        erwartet = breite * hoehe * 3
        try:
            with tempfile.TemporaryDirectory(prefix="probe-bereich-", ignore_cleanup_errors=True) as tmp:
                ziel = Path(tmp) / "bereich.rgb"
                _ffmpeg(bereich_argumente(Path(mp4), sekunde, x, y, breite, hoehe, ziel))
                daten = ziel.read_bytes() if ziel.is_file() else b""
        except OSError as ausnahme:
            raise RenderFehler(f"Der Bereich ließ sich nicht lesen ({type(ausnahme).__name__}).") from None
        if len(daten) != erwartet:
            raise RenderFehler(f"Der Bereich hat {len(daten)} statt {erwartet} Bytes.")
        return daten

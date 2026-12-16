"""Probe-Folien eines Skills: je Vorlage der Werkbank eine Folie mit Mustertext im Aussehen des Skills.

Zwei Zwecke: Der Betreiber sieht die Standbilder an, bevor er einen Skill freigibt, und ein Programm prueft sie, ohne
Modell (Bildpruefung, ``bildpruefung.py``): Ein Pruefskript in der Folie misst nach dem Laden der Schriften den
Endzustand aller Animationen und setzt oben links fuenf Quadrate (``MARKER``); gelesen werden sie als ein Bereich
(``MARKER_STREIFEN``) aus dem gerenderten Video. Jede Vorlage wird zweimal gerendert: mit dem Skill und ohne sein
Stilblatt (dieselbe Marke mit den Ersatzwerten des Skills, ``marke_mit_skill``, aber ``skill=None``). Ein Befund
zaehlt nur, wenn ihn das Stilblatt bringt; dazu werden die Flaechen des Marken-Rahmens (``RAHMEN_BEREICHE``)
verglichen. Ein Skill ohne Stilblatt wird nur einmal gerendert.

Jede Folie wird in einem eigenen Temp-Ordner gebaut (``index.html``, stille ``ton.wav``, ``schriften/``) und von
einem ``Renderer`` gerendert. ``WerkbankRenderer`` ist die echte Umsetzung ueber HyperFrames der Werkbank und ffmpeg;
sie startet nur, was die Werkbank schon startet (``npx --no-install``, nie ein Download) und ffmpeg. Beim Import
startet dieses Modul nichts und legt nichts an.

Geschrieben wird nur in ``<skill.ordner>/probe/``: ``<vorlage>.png`` je Folie (nur vom Render mit Skill) und
``ergebnis.json`` (reproduzierbar: feste Reihenfolge, keine Zeit, keine absoluten Pfade). ``ergebnis.json`` traegt
``pruefsumme`` des Skills; ``bildpruefung.bild_freigabe`` erkennt daran, ob es zu genau diesem Inhalt gehoert.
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

from .bildpruefung import (BEFUNDE, BILD_BREITE, BILD_HOEHE, ERGEBNIS_DATEI, MARKER, MARKER_STREIFEN, PROBE_ORDNER,
                           PRUEF_VERSION, RAHMEN_BEREICHE, bereich_gleich, ist_gesetzt, pruefskript)
from .huelle import marke_mit_skill, szene_html
from .skill import Skill, SkillFehler
from .stilblatt import KONTRAST_MIN

PROBE_DAUER_S = 4.0
STANDBILD_BEI_S = 3.5
MARKER_PUNKT = (12, 12)
PROBE_ERKLAER = {"firma": "Musterfirma", "titel": "Probe", "stufe": "Probe", "stufe_nr": 1, "stufen": 3}
PROBE_SZENE = {"nr": 1, "uebergang": "schnitt"}          # Layout v0, keine Blende
PROBE_INHALT = Path(__file__).resolve().parent / "probe_inhalt.json"
TON_RATE = 48_000
RENDER_ZEITLIMIT_S = 300.0
FFMPEG_ZEITLIMIT_S = 120.0
PAKET_ORDNER = Path(__file__).resolve().parent         # hier liegen Programm und Muster-Skill, nie Probe-Dateien
GRUND_MAX = 200
NICHT_EINGERICHTET = "HyperFrames ist nicht eingerichtet."
FOLIE_UNBEKANNT = "Die Folie ließ sich nicht rendern."     # wenn ein Fehler keinen eigenen Text hat
UEBERLAUF = "Text läuft über."
SKRIPT_LIEF_NICHT = "Das Prüfskript lief nicht."
OHNE_STILBLATT = "Vergleich ohne Stilblatt: "        # vor dem Grund, wenn der Render ohne Stilblatt scheitert
BEFUND_SAETZE = {"ausserhalb": "Das Stilblatt schiebt Text aus dem Bild.",
                 "verdeckt": "Das Stilblatt verdeckt Text.",
                 "kontrast": f"Das Stilblatt senkt den Kontrast unter {KONTRAST_MIN:g}."}
RAHMEN_VERAENDERT = "Das Stilblatt verändert den Marken-Rahmen."
_BODY_ENDE = "</body>"


class Renderer(Protocol):
    """Rendert eine Folie und liest aus dem Video ein Standbild, einen Pixel und einen Bereich (rgb24)."""

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None: ...

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None: ...

    def pixel(self, mp4: Path, sekunde: float, x: int, y: int) -> tuple[int, int, int]: ...

    def bereich(self, mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int) -> bytes: ...


@dataclass(frozen=True)
class FolienMessung:
    """Was ein Render einer Probe-Folie ergibt: das Standbild (nur beim Render mit Skill), der Zustand der fuenf
    Quadrate (``MARKER``) und die Bytes der ``RAHMEN_BEREICHE`` in dieser Reihenfolge."""

    bild: Path | None
    marker: dict[str, bool]
    rahmen: tuple[bytes, ...]


# --- Marker -----------------------------------------------------------------------------------


def marker_gesetzt(rgb: tuple[int, int, int]) -> bool:
    """Ist der Pixel ein gesetzter Befund-Marker (Magenta, nach der Kodierung des Videos)?"""
    return ist_gesetzt(rgb, "magenta")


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
    """Die fuenf Quadrate aus dem Bereich ``MARKER_STREIFEN``: je Mitte ein Pixel; ``lief`` ist gruen, die Befunde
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


def probe_html(vorlage: str, skill: Skill | None, marke: dict | None = None) -> str:
    """HTML der Probe-Folie ``vorlage``: ein Schritt ueber ``PROBE_DAUER_S``, Erklaer-Rahmen ohne Figur, ohne Bild,
    mit dem Aussehen von ``skill`` (ohne Skill: die Werkbank) und dem Pruefskript der Bildpruefung vor ``</body>``.

    ``SkillFehler``, wenn das Stilblatt des Skills eine Pruefung nicht besteht."""
    plan = [Schritt(vorlage, probe_inhalt()[vorlage], 0.0, PROBE_DAUER_S, [])]
    html = szene_html(dict(PROBE_SZENE), plan, marke or {}, "ton.wav", PROBE_DAUER_S, skill,
                      erklaer=dict(PROBE_ERKLAER))
    anzahl = html.count(_BODY_ENDE)
    if anzahl != 1:
        raise ValueError(f"HTML der Probe-Folie hat {anzahl}-mal {_BODY_ENDE}, erwartet genau einmal.")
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
                 ziel_png: Path | None) -> FolienMessung:
    """Baut die Probe-Folie ``vorlage`` (mit ``skill`` oder ohne) in einem Temp-Ordner, rendert sie und liest bei
    ``STANDBILD_BEI_S`` die Quadrate (ein Bereich ``MARKER_STREIFEN``) und die ``RAHMEN_BEREICHE``. Nur mit
    ``ziel_png`` (der Render mit Skill) wird das Standbild dorthin gelegt; der Render ohne Skill laesst kein Bild.

    ``SkillFehler`` aus der Huelle, ``RenderFehler`` aus dem Renderer, auch wenn er keinen Bereich der erwarteten
    Laenge liefert; der Temp-Ordner verschwindet in jedem Fall."""
    html = probe_html(vorlage, skill, marke)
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
                                      "Ein Bereich des Rahmens") for flaeche in RAHMEN_BEREICHE)
    return FolienMessung(bild=ziel_png, marker=_marker_lesen(streifen), rahmen=rahmen)


def _bewerten(vorlage: str, mit: FolienMessung, ohne: FolienMessung | None) -> tuple[dict, list[str], list[str]]:
    """Eintrag fuer ``folien``, Fehler und Hinweise einer Vorlage aus dem Render mit Skill und (bei einem Stilblatt)
    dem Render ohne. Fehlt ``lief`` in einem der beiden, gibt es nur diesen einen Satz und keine weitere Aussage."""
    eintrag: dict = {"bild": f"{PROBE_ORDNER}/{vorlage}.png"}
    if not (mit.marker["lief"] and (ohne is None or ohne.marker["lief"])):
        eintrag.update({name: None for name in BEFUNDE}, rahmen_gleich=None, skript_lief=False)
        return eintrag, [f"Probe-Folie {vorlage}: {SKRIPT_LIEF_NICHT}"], []
    rahmen_gleich = (None if ohne is None
                     else all(bereich_gleich(a, b) for a, b in zip(mit.rahmen, ohne.rahmen, strict=True)))
    eintrag.update({name: mit.marker[name] for name in BEFUNDE}, rahmen_gleich=rahmen_gleich, skript_lief=True)
    fehler: list[str] = []
    hinweise: list[str] = []
    if mit.marker["ueberlauf"]:
        fehler.append(f"Probe-Folie {vorlage}: {UEBERLAUF}")
    if ohne is not None:
        for name, satz in BEFUND_SAETZE.items():
            if mit.marker[name] and not ohne.marker[name]:
                fehler.append(f"Probe-Folie {vorlage}: {satz}")
            elif mit.marker[name]:
                hinweise.append(f"Probe-Folie {vorlage}: {name} auch ohne Stilblatt.")
        if not rahmen_gleich:
            fehler.append(f"Probe-Folie {vorlage}: {RAHMEN_VERAENDERT}")
    return eintrag, fehler, hinweise


# --- alle Probe-Folien eines Skills -----------------------------------------------------------


def _ergebnis_schreiben(probe_ordner: Path, ergebnis: dict) -> None:
    """Der einzige Ort, an dem ``probe/ergebnis.json`` entsteht: feste Reihenfolge, UTF-8, ``\\n``. Atomar: erst eine
    Temp-Datei in ``probe/``, dann ``os.replace``; misslingt das, bleibt keine Temp-Datei liegen."""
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


def _im_programm(skill: Skill) -> bool:
    """Liegt der Ordner des Skills in diesem Paket (etwa der Muster-Skill)? Verglichen auf aufgeloesten Pfaden."""
    ordner = Path(skill.ordner).resolve()
    return ordner == PAKET_ORDNER or PAKET_ORDNER in ordner.parents


def _probe_eintrag_fremd(skill: Skill) -> bool:
    """Ist ``<skill>/probe`` vorhanden, aber eine Verknuepfung (auch Junction) oder kein Ordner?"""
    ordner = Path(skill.ordner)
    eintrag = ordner / PROBE_ORDNER
    try:
        if not os.path.lexists(eintrag):
            return False
        return (eintrag.is_symlink() or eintrag.resolve() != ordner.resolve() / PROBE_ORDNER
                or not eintrag.is_dir())
    except OSError:
        return True


def _abgewiesen(skill: Skill, satz: str) -> dict:
    """Ergebnis ohne Render (nichts geschrieben): nie bestanden."""
    return {"skill": skill.name, "version": PRUEF_VERSION, "pruefsumme": skill.pruefsumme, "bestanden": False,
            "folien": {}, "fehler": [satz], "hinweise": []}


def _bild_entfernen(ziel_png: Path) -> None:
    with contextlib.suppress(OSError):
        ziel_png.unlink(missing_ok=True)


_FOLIEN_FEHLER = (RenderFehler, ValueError, OSError, wave.Error)   # ValueError umfasst SkillFehler


def probe_folien(skill: Skill, *, renderer: Renderer | None = None, marke: dict | None = None) -> dict:
    """Rendert je Vorlage der Werkbank eine Probe-Folie im Aussehen von ``skill`` und prueft sie im Bild.

    Je Vorlage zwei Renders: mit dem Skill (Standbild nach ``probe/<vorlage>.png``) und ohne sein Stilblatt
    (``skill=None`` mit derselben Marke ``marke_mit_skill(marke, skill)``; kein Bild). Ein Skill, dessen Stilblatt
    leer ist, wird nur einmal gerendert. Auswertung je Vorlage (``_bewerten``): ``lief`` fehlt -> nur der Satz
    ``Das Prüfskript lief nicht.``; ``ueberlauf`` mit Skill -> Fehler; ``ausserhalb``, ``verdeckt``, ``kontrast`` mit
    Skill und nicht ohne -> Fehler, in beiden -> Hinweis; ein Bereich des Rahmens ungleich -> Fehler.

    Schreibt ``probe/ergebnis.json`` (``{"skill", "version", "pruefsumme", "bestanden", "folien", "fehler",
    "hinweise"}``) und gibt es zurueck. ``bestanden`` nur, wenn alle Vorlagen in allen noetigen Renders gemessen
    sind, ueberall ``skript_lief`` gilt und ``fehler`` leer ist. Eine Vorlage, die in einem ihrer Renders nicht
    gebaut, gerendert, gelesen oder gespeichert werden kann (``RenderFehler``, ``ValueError`` samt ``SkillFehler``,
    ``OSError``, ``wave.Error``), ist ein nie leerer Satz in ``fehler``, hat kein Bild und fehlt in ``folien``; die
    anderen laufen weiter. Laesst sich ``ergebnis.json`` nicht schreiben, ist auch das ein Satz, und ein altes
    ``ergebnis.json`` wird, wenn moeglich, entfernt.

    Nichts gerendert und nichts geschrieben (auch kein ``ergebnis.json``; ein altes bleibt, es gilt nur fuer seine
    Pruefsumme) wird fuer einen Skill im Programm-Ordner, wenn ``<skill>/probe`` eine Verknuepfung oder kein Ordner
    ist, und, ohne ``renderer``, wenn HyperFrames nicht eingerichtet ist (sonst wird ``WerkbankRenderer`` genommen)."""
    if _im_programm(skill):
        return _abgewiesen(skill, f"Skill {skill.name} liegt im Programm-Ordner; Probe-Folien gibt es nur für "
                                  "Skills in der Ablage.")
    if renderer is None:
        if not video_rendern.eingerichtet():
            return _abgewiesen(skill, NICHT_EINGERICHTET)
        renderer = WerkbankRenderer()
    probe_ordner = Path(skill.ordner) / PROBE_ORDNER
    if _probe_eintrag_fremd(skill):
        return _abgewiesen(skill, f"Der Eintrag {PROBE_ORDNER} im Skill {skill.name} ist eine Verknüpfung oder kein "
                                  "Ordner; Probe-Folien werden nicht geschrieben.")
    try:
        probe_ordner.mkdir(exist_ok=True)
    except OSError as ausnahme:
        return _abgewiesen(skill, f"Der Ordner probe ließ sich nicht anlegen ({type(ausnahme).__name__}).")
    mit_stilblatt = skill.stilblatt.strip() != ""
    marke_ohne = marke_mit_skill(marke or {}, skill)        # dasselbe Aussehen, nur ohne das Stilblatt
    folien: dict[str, dict] = {}
    fehler: list[str] = []
    hinweise: list[str] = []
    for vorlage in video_slides.VORLAGEN:
        ziel_png = probe_ordner / f"{vorlage}.png"
        try:
            ziel_png.unlink(missing_ok=True)             # kein altes Bild bleibt neben einem neuen Fehler stehen
            mit = folie_messen(vorlage, skill, marke, renderer, ziel_png)
        except _FOLIEN_FEHLER as ausnahme:
            _bild_entfernen(ziel_png)
            fehler.append(f"Probe-Folie {vorlage}: {_grund(ausnahme)}")
            continue
        ohne: FolienMessung | None = None
        if mit_stilblatt:
            try:
                ohne = folie_messen(vorlage, None, marke_ohne, renderer, None)
            except _FOLIEN_FEHLER as ausnahme:
                _bild_entfernen(ziel_png)
                fehler.append(f"Probe-Folie {vorlage}: {OHNE_STILBLATT}{_grund(ausnahme)}")
                continue
        eintrag, saetze, notizen = _bewerten(vorlage, mit, ohne)
        folien[vorlage] = eintrag
        fehler += saetze
        hinweise += notizen
    vollstaendig = (list(folien) == list(video_slides.VORLAGEN)
                    and all(eintrag["skript_lief"] is True for eintrag in folien.values()))
    ergebnis = {"skill": skill.name, "version": PRUEF_VERSION, "pruefsumme": skill.pruefsumme,
                "bestanden": vollstaendig and not fehler, "folien": folien, "fehler": fehler, "hinweise": hinweise}
    try:
        _ergebnis_schreiben(probe_ordner, ergebnis)
    except (OSError, ValueError) as ausnahme:
        ergebnis = {**ergebnis, "bestanden": False,
                    "fehler": [*fehler, _ergebnis_fehlgeschlagen(probe_ordner, ausnahme)]}
    return ergebnis


# --- echte Umsetzung: HyperFrames der Werkbank und ffmpeg -------------------------------------


def standbild_argumente(mp4: Path, sekunde: float, ziel: Path) -> list[str]:
    """ffmpeg: ein Bild bei ``sekunde`` als PNG."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", str(ziel)]


def bereich_argumente(mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int, ziel: Path) -> list[str]:
    """ffmpeg: ein Bereich bei ``sekunde`` als rohe Bytes RGB (rgb24, zeilenweise). Wie bei ``pixel_argumente`` wird
    vor dem Zuschnitt nach RGB gewandelt, damit der Zuschnitt nicht an der Farbunterabtastung (yuv420p) rundet."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", "-vf", f"format=rgb24,crop={breite}:{hoehe}:{x}:{y}", "-f", "rawvideo",
            "-pix_fmt", "rgb24", str(ziel)]


def pixel_argumente(mp4: Path, sekunde: float, x: int, y: int, ziel: Path) -> list[str]:
    """ffmpeg: ein Pixel bei ``sekunde`` an ``(x, y)`` als drei rohe Bytes RGB. Vor dem Zuschnitt wird nach RGB
    gewandelt, damit 1x1 nicht an der Farbunterabtastung des Videos (yuv420p) gerundet wird."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", "-vf", f"format=rgb24,crop=1:1:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24",
            str(ziel)]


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


class WerkbankRenderer:
    """Rendert mit HyperFrames der Werkbank (``video_rendern.rendern``) und liest Bild, Pixel und Bereiche mit ffmpeg.

    HyperFrames nimmt nur Kompositionen im Projektordner an: Der Bauordner wird wie in
    ``video_rendern.szene_rendern`` nach ``WERKBANK/renders/probe-<8 hex>`` gespiegelt und danach entfernt."""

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
            roh = spiegel / "roh.mp4"
            video_rendern.rendern(spiegel / html_datei.name, roh, zeitlimit_s=self.zeitlimit_s)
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

    def pixel(self, mp4: Path, sekunde: float, x: int, y: int) -> tuple[int, int, int]:
        try:
            with tempfile.TemporaryDirectory(prefix="probe-pixel-", ignore_cleanup_errors=True) as tmp:
                ziel = Path(tmp) / "pixel.rgb"
                _ffmpeg(pixel_argumente(Path(mp4), sekunde, x, y, ziel))
                daten = ziel.read_bytes() if ziel.is_file() else b""
        except OSError as ausnahme:
            raise RenderFehler(f"Der Pixel ließ sich nicht lesen ({type(ausnahme).__name__}).") from None
        if len(daten) != 3:
            raise RenderFehler(f"Der Pixel hat {len(daten)} statt 3 Bytes.")
        return daten[0], daten[1], daten[2]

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

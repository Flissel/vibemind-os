"""Probe-Folien eines Skills: je Vorlage der Werkbank eine Folie mit Mustertext im Aussehen des Skills.

Zwei Zwecke: Der Betreiber sieht die Standbilder an, bevor er einen Skill freigibt, und ein Programm prueft sie. Die
Pruefung hier ist nur "Text laeuft ueber", ohne Modell: Ein Pruefskript in der Folie misst nach dem Laden der
Schriften mit abgeschalteten Animationen und setzt bei Ueberlauf ein magentafarbenes Quadrat oben links
(``pruefskript``); gelesen wird es als ein Pixel bei ``MARKER_PUNKT`` aus dem gerenderten Video (``marker_gesetzt``).

Jede Folie wird in einem eigenen Temp-Ordner gebaut (``index.html``, stille ``ton.wav``, ``schriften/``) und von
einem ``Renderer`` gerendert. ``WerkbankRenderer`` ist die echte Umsetzung ueber HyperFrames der Werkbank und ffmpeg;
sie startet nur, was die Werkbank schon startet (``npx --no-install``, nie ein Download) und ffmpeg. Beim Import
startet dieses Modul nichts und legt nichts an.

Geschrieben wird nur in ``<skill.ordner>/probe/``: ``<vorlage>.png`` je Folie und ``ergebnis.json`` (reproduzierbar:
feste Reihenfolge, keine Zeit, keine absoluten Pfade).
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
from pathlib import Path
from typing import Protocol

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_slides import Schritt
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler

from .huelle import marke_mit_skill, szene_html
from .skill import Skill, SkillFehler

PROBE_DAUER_S = 4.0
STANDBILD_BEI_S = 3.5
MARKER_PUNKT = (12, 12)
PROBE_ERKLAER = {"firma": "Musterfirma", "titel": "Probe", "stufe": "Probe", "stufe_nr": 1, "stufen": 3}
PROBE_SZENE = {"nr": 1, "uebergang": "schnitt"}          # Layout v0, keine Blende
PROBE_INHALT = Path(__file__).resolve().parent / "probe_inhalt.json"
PROBE_ORDNER = "probe"
ERGEBNIS_DATEI = "ergebnis.json"
TON_RATE = 48_000
RENDER_ZEITLIMIT_S = 300.0
FFMPEG_ZEITLIMIT_S = 120.0
PAKET_ORDNER = Path(__file__).resolve().parent         # hier liegen Programm und Muster-Skill, nie Probe-Dateien
GRUND_MAX = 200
NICHT_EINGERICHTET = "HyperFrames ist nicht eingerichtet."
FOLIE_UNBEKANNT = "Die Folie ließ sich nicht rendern."     # wenn ein Fehler keinen eigenen Text hat
UEBERLAUF = "Text läuft über."

# Das Pruefskript des Plans, wortgleich. Die Klassen, die es misst, kommen in den neun Vorlagen der Werkbank vor.
_PRUEFSKRIPT = """<script>document.fonts.ready.then(function(){var a=document.createElement("style");
a.textContent=".wurzel *{animation:none!important;transform:none!important}";document.head.appendChild(a);
var u=false;document.querySelectorAll(".schritt,.bewegung,.inhalt,.kopf,.unter,.zahlzeile,.zitat,.von,.punkte li,"+
".spalte,.agenda li,.codekarte,.ausgang,.bildschirm").forEach(function(e){if(e.scrollHeight>e.clientHeight+2||
e.scrollWidth>e.clientWidth+2){u=true;}});a.remove();if(u){var m=document.createElement("div");
m.className="probe-ueberlauf";m.style.cssText="position:absolute;left:0;top:0;width:24px;height:24px;"+
"background:#FF00FF;z-index:99";document.getElementById("szene").appendChild(m);}});</script>"""
_BODY_ENDE = "</body>"


class Renderer(Protocol):
    """Rendert eine Folie und liest aus dem Video ein Standbild und einen Pixel."""

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None: ...

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None: ...

    def pixel(self, mp4: Path, sekunde: float, x: int, y: int) -> tuple[int, int, int]: ...


# --- Pruefskript und Marker -------------------------------------------------------------------


def pruefskript() -> str:
    """Das ``<script>``, das vor ``</body>`` jeder Probe-Folie steht."""
    return _PRUEFSKRIPT


def marker_gesetzt(rgb: tuple[int, int, int]) -> bool:
    """Ist der Pixel bei ``MARKER_PUNKT`` der Ueberlauf-Marker (Magenta, nach der Kodierung des Videos)?"""
    r, g, b = rgb
    return r >= 200 and g <= 90 and b >= 200


# --- HTML einer Probe-Folie -------------------------------------------------------------------


def probe_inhalt() -> dict[str, dict]:
    """Die Mustertexte je Vorlage aus ``probe_inhalt.json``; jedes Mal frisch gelesen."""
    return json.loads(PROBE_INHALT.read_text(encoding="utf-8-sig"))


def probe_html(vorlage: str, skill: Skill | None, marke: dict | None = None) -> str:
    """HTML der Probe-Folie ``vorlage``: ein Schritt ueber ``PROBE_DAUER_S``, Erklaer-Rahmen ohne Figur, ohne Bild,
    mit dem Aussehen von ``skill`` (ohne Skill: die Werkbank) und dem Pruefskript vor ``</body>``.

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


def folie_rendern(vorlage: str, skill: Skill | None, marke: dict | None, renderer: Renderer,
                  ziel_png: Path) -> tuple[int, int, int]:
    """Baut die Probe-Folie ``vorlage`` (mit ``skill`` oder ohne) in einem Temp-Ordner, rendert sie, legt das
    Standbild bei ``STANDBILD_BEI_S`` nach ``ziel_png`` und gibt den Pixel bei ``MARKER_PUNKT`` zurueck.

    ``SkillFehler`` aus der Huelle, ``RenderFehler`` aus dem Renderer; der Temp-Ordner verschwindet in jedem Fall."""
    html = probe_html(vorlage, skill, marke)
    with tempfile.TemporaryDirectory(prefix="probe-", ignore_cleanup_errors=True) as tmp:
        ordner = Path(tmp)
        html_datei = _bauordner_fuellen(ordner, html, marke_mit_skill(marke or {}, skill))
        mp4 = ordner / "probe.mp4"
        renderer.rendern(html_datei, mp4)
        renderer.standbild(mp4, STANDBILD_BEI_S, ziel_png)
        return renderer.pixel(mp4, STANDBILD_BEI_S, *MARKER_PUNKT)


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


def probe_folien(skill: Skill, *, renderer: Renderer | None = None, marke: dict | None = None) -> dict:
    """Rendert je Vorlage der Werkbank eine Probe-Folie im Aussehen von ``skill`` und prueft sie auf Ueberlauf.

    Schreibt ``<skill.ordner>/probe/<vorlage>.png`` und ``probe/ergebnis.json``; gibt ``{"skill", "folien",
    "fehler"}`` zurueck. Eine Folie, die nicht gebaut, gerendert oder gespeichert werden kann (``RenderFehler``,
    ``ValueError`` samt ``SkillFehler``, ``OSError``, ``wave.Error``), ist ein nie leerer Satz in ``fehler``, hat
    kein Bild und fehlt in ``folien``; die anderen laufen weiter. Laesst sich ``ergebnis.json`` nicht schreiben, ist
    auch das ein Satz, und ein altes ``ergebnis.json`` wird, wenn moeglich, entfernt.

    Nichts gerendert und nichts geschrieben wird fuer einen Skill im Programm-Ordner, wenn ``<skill>/probe`` eine
    Verknuepfung oder kein Ordner ist, und, ohne ``renderer``, wenn HyperFrames nicht eingerichtet ist (sonst wird
    ``WerkbankRenderer`` genommen)."""
    if _im_programm(skill):
        return {"skill": skill.name, "folien": {},
                "fehler": [f"Skill {skill.name} liegt im Programm-Ordner; Probe-Folien gibt es nur für Skills in "
                           "der Ablage."]}
    if renderer is None:
        if not video_rendern.eingerichtet():
            return {"skill": skill.name, "folien": {}, "fehler": [NICHT_EINGERICHTET]}
        renderer = WerkbankRenderer()
    probe_ordner = Path(skill.ordner) / PROBE_ORDNER
    if _probe_eintrag_fremd(skill):
        return {"skill": skill.name, "folien": {},
                "fehler": [f"Der Eintrag {PROBE_ORDNER} im Skill {skill.name} ist eine Verknüpfung oder kein "
                           "Ordner; Probe-Folien werden nicht geschrieben."]}
    try:
        probe_ordner.mkdir(exist_ok=True)
    except OSError as ausnahme:
        return {"skill": skill.name, "folien": {},
                "fehler": [f"Der Ordner probe ließ sich nicht anlegen ({type(ausnahme).__name__})."]}
    folien: dict[str, dict] = {}
    fehler: list[str] = []
    for vorlage in video_slides.VORLAGEN:
        ziel_png = probe_ordner / f"{vorlage}.png"
        try:
            ziel_png.unlink(missing_ok=True)             # kein altes Bild bleibt neben einem neuen Fehler stehen
            rgb = folie_rendern(vorlage, skill, marke, renderer, ziel_png)
        except (RenderFehler, ValueError, OSError, wave.Error) as ausnahme:
            with contextlib.suppress(OSError):
                ziel_png.unlink(missing_ok=True)
            fehler.append(f"Probe-Folie {vorlage}: {_grund(ausnahme)}")
            continue
        ueberlauf = marker_gesetzt(rgb)
        folien[vorlage] = {"bild": f"{PROBE_ORDNER}/{vorlage}.png", "ueberlauf": ueberlauf}
        if ueberlauf:
            fehler.append(f"Probe-Folie {vorlage}: {UEBERLAUF}")
    ergebnis = {"skill": skill.name, "folien": folien, "fehler": fehler}
    try:
        _ergebnis_schreiben(probe_ordner, ergebnis)
    except (OSError, ValueError) as ausnahme:
        ergebnis = {**ergebnis, "fehler": [*fehler, _ergebnis_fehlgeschlagen(probe_ordner, ausnahme)]}
    return ergebnis


# --- echte Umsetzung: HyperFrames der Werkbank und ffmpeg -------------------------------------


def standbild_argumente(mp4: Path, sekunde: float, ziel: Path) -> list[str]:
    """ffmpeg: ein Bild bei ``sekunde`` als PNG."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{sekunde:.3f}", "-i", str(mp4),
            "-frames:v", "1", str(ziel)]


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
    """Rendert mit HyperFrames der Werkbank (``video_rendern.rendern``) und liest Bild und Pixel mit ffmpeg.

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

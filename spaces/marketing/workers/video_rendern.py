"""Render-Huelle der Video-Werkbank (11.11.2026): HyperFrames (HTML -> MP4) und ffmpeg-Normalisierung.

Jede Szene wird zu einem MP4 mit identischen Parametern gerendert, damit sich die Szenen spaeter ohne
Neukodierung zusammenfuegen lassen. HyperFrames laeuft ueber das projektlokale `node_modules` (kein
Netz-Install, keine globale Installation). Ausgaben des Kindprozesses gehen in eine Datei, nie in eine
Pipe (ein Kindprozess, der die Pipe erbt, haengt sonst den Aufrufer). Fehlertexte sind kurze Saetze ohne Pfade.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import uuid
from pathlib import Path

from spaces.marketing.claw import video_bild, video_mund, video_slides, video_untertitel

LOG = logging.getLogger("video_rendern")

WERKBANK = Path(__file__).resolve().parent.parent / "video_werkbank"
SPIEGEL_NAME = "renders/szene-{:.8}"  # Spiegel einer Szene unter WERKBANK; .format(uuid4().hex) kuerzt auf 8 Zeichen
PERSON_MARKE = "person.marke"         # leere Datei: der Ordner zeigt eine Person (gesetzt vom Werkbank-Arbeiter)
FPS = 30


class RenderFehler(Exception):
    """Render oder Normalisierung fehlgeschlagen; `grund` ist ein kurzer Satz ohne Pfade."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


def eingerichtet() -> bool:
    return (WERKBANK / "node_modules" / "hyperframes").is_dir()


def render_argumente(komposition: Path, ziel: Path) -> list[str]:
    # HyperFrames kennt --composition/--output/--fps (geprueft gegen `render --help`, v0.9.33).
    return ["npx", "--no-install", "hyperframes", "render",
            "--composition", str(komposition), "--output", str(ziel), "--fps", str(FPS)]


# Kennung eines Clips, der im Takt gebaut ist (22.12.2026): Metadaten-Feld TAKT_FELD der Datei mit dem Wert
# TAKT_KENNUNG. Nur solche Clips haben Vorlauf und Nachlauf; video_zusammen blendet nur sie (pruefen liest das Feld).
TAKT_FELD = "comment"
TAKT_KENNUNG = "werkbank-takt"


def normal_argumente(quelle: Path, ziel: Path, ton: Path | None = None, format: str = "quer",
                     takt: bool = False) -> list[str]:
    """Einheitsformat eines Clips; die Masse aus video_slides.MASSE (hoch 1080x1920, jeder andere Wert 1920x1080).
    Mit `takt` traegt die Datei die Kennung TAKT_KENNUNG; ohne bleiben die Argumente wie zuvor."""
    breite, hoehe = video_slides.MASSE["hoch" if format == "hoch" else "quer"]
    a = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(quelle)]
    if ton is not None:
        a += ["-i", str(ton), "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    a += ["-vf", f"scale={breite}:{hoehe},setsar=1", "-r", str(FPS),
          "-c:v", "libx264", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-ar", "48000", "-ac", "2"]
    if takt:
        a += ["-metadata", f"{TAKT_FELD}={TAKT_KENNUNG}"]
    a += ["-movflags", "+faststart", str(ziel)]
    return a


def clip_argumente(quelle: Path, ziel: Path, ab_s: float, dauer_s: float, format: str = "quer") -> list[str]:
    """Kurzes Video der Clip-Szene auf genau `dauer_s` ab Sekunde `ab_s`: fuellend skaliert und mittig zugeschnitten
    auf die Masse aus video_slides.MASSE (nie verzerrt), 30 Bilder je Sekunde, ohne Ton, H.264 yuv420p. Ist der Clip
    kuerzer, bleibt das letzte Bild stehen (tpad), danach begrenzt -t hart auf `dauer_s`."""
    breite, hoehe = video_slides.MASSE["hoch" if format == "hoch" else "quer"]
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ab_s:.3f}", "-i", str(quelle), "-map", "0:v:0", "-an",
            "-vf", f"scale={breite}:{hoehe}:force_original_aspect_ratio=increase,crop={breite}:{hoehe},setsar=1,"
                   f"fps={FPS},tpad=stop_mode=clone:stop_duration={dauer_s:.3f}",
            "-t", f"{dauer_s:.3f}", "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(ziel)]


def _lauf(args: list[str], zeitlimit_s: float, cwd: Path | None, env: dict[str, str],
          protokoll: Path | None = None) -> int:
    """Startet den Kindprozess mit Ausgabe in einer Temp-Datei; liefert den Exit-Code oder wirft RenderFehler.
    Mit `protokoll` wird die Ausgabe nach dem Lauf dorthin kopiert (der Aufrufer wertet sie aus)."""
    exe = shutil.which(args[0])  # unter Windows ist npx ein .cmd
    if exe is None:
        raise RenderFehler(f"Programm {args[0]} nicht gefunden.")
    with tempfile.TemporaryFile() as log:
        try:
            if os.name == "nt":
                flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            else:
                flags = {"start_new_session": True}
            proc = subprocess.Popen([exe, *args[1:]], stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, cwd=cwd, env=env, **flags)
        except OSError as e:
            raise RenderFehler(f"Prozess liess sich nicht starten ({type(e).__name__}).") from None
        try:
            code = proc.wait(timeout=zeitlimit_s)
        except subprocess.TimeoutExpired:
            _baum_beenden(proc.pid)
            raise RenderFehler("Zeitlimit beim Rendern ueberschritten.") from None
        except BaseException:
            _baum_beenden(proc.pid)  # jeder andere Abbruch (z. B. Strg+C) raeumt ebenfalls auf
            raise
        if code != 0:
            LOG.warning("%s endete mit Exit %s", args[0], code)
        if protokoll is not None:
            log.seek(0)
            Path(protokoll).write_bytes(log.read())
        return code


def _baum_beenden(pid: int) -> None:
    """Beendet den Kindprozess samt Unterprozessen, nur ueber die PID (nie per Namens-/Kommandozeilenmuster)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30)
        else:
            os.killpg(pid, signal.SIGKILL)  # eigene Sitzung (start_new_session): Gruppe = Kindbaum
    except (OSError, subprocess.SubprocessError) as e:
        LOG.warning("Prozessbaum liess sich nicht beenden (%s)", type(e).__name__)


def rendern(komposition: Path, ziel: Path, ton: Path | None = None, zeitlimit_s: float = 900,
            format: str = "quer") -> None:
    """Rendert `komposition` (HTML) nach `ziel` (MP4, 30 fps, quer 1920x1080 oder hoch 1080x1920; die Masse nimmt
    HyperFrames aus data-width/data-height der Komposition).

    Mit `ton` wird die Tonspur nachtraeglich aus der WAV gesetzt (Rueckfall, falls HyperFrames keinen Ton schreibt);
    die Normalisierung dabei skaliert auf die Masse von `format`.
    """
    komposition, ziel = Path(komposition).resolve(), Path(ziel).resolve()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DO_NOT_TRACK": "1"}
    if ton is None:
        roh = ziel
    else:
        roh = ziel.with_name(ziel.stem + ".roh.mp4")
    try:
        if _lauf(render_argumente(komposition, roh), zeitlimit_s, WERKBANK, env) != 0 or not roh.exists():
            raise RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
        if ton is not None:
            if _lauf(normal_argumente(roh, ziel, Path(ton).resolve(), format), zeitlimit_s, None, env) != 0 \
                    or not ziel.exists():
                raise RenderFehler("Tonspur liess sich nicht einsetzen.")
    finally:
        if ton is not None:
            roh.unlink(missing_ok=True)


def pruefen(pfad: Path) -> dict:
    """ffprobe: {breite, hoehe, fps, dauer_s, ton, takt}; `takt` sagt, ob die Datei die Kennung TAKT_KENNUNG traegt."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             f"stream=codec_type,width,height,r_frame_rate:format=duration:format_tags={TAKT_FELD}",
             "-of", "json", str(pfad)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        daten = json.loads(r.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        raise RenderFehler(f"Video liess sich nicht pruefen ({type(e).__name__}).") from None
    if r.returncode != 0 or not daten.get("streams"):
        raise RenderFehler("Video liess sich nicht pruefen.")
    video = next((s for s in daten["streams"] if s.get("codec_type") == "video"), None)
    if video is None:
        raise RenderFehler("Video ohne Bildspur.")
    zaehler, _, nenner = str(video.get("r_frame_rate", "0/1")).partition("/")
    fps = round(float(zaehler) / float(nenner or 1)) if float(nenner or 1) else 0
    marken = daten.get("format", {}).get("tags") or {}
    return {"breite": int(video["width"]), "hoehe": int(video["height"]), "fps": fps,
            "dauer_s": float(daten.get("format", {}).get("duration", 0)),
            "ton": any(s.get("codec_type") == "audio" for s in daten["streams"]),
            "takt": isinstance(marken, dict) and marken.get(TAKT_FELD) == TAKT_KENNUNG}


DAUER_TOLERANZ_S = 0.5


def _bild_ordner(szene: dict) -> frozenset[str] | None:
    """Erlaubte Bildordner aus szene["bild_ordner"]: fehlt es oder ist None, alle (None); eine Menge oder Liste von
    Namen, nur diese; alles andere keinen (fail-closed)."""
    roh = szene.get("bild_ordner")
    if roh is None:
        return None
    if isinstance(roh, (set, frozenset, list, tuple)):
        return frozenset(n for n in roh if isinstance(n, str))
    return frozenset()


def _t(sekunden: float) -> float:
    return round(float(sekunden), 3)


def ablauf(gesprochen, plan: list, bloecke: list, einblendungen: list) -> dict:
    """Ablauf einer Szene im Takt als JSON-faehiges dict: Saetze mit Wort-Zeiten, Schritte des Zeitplans, Untertitel-
    Bloecke und Einblendungen, alle Zeiten in Szenenzeit auf drei Nachkommastellen. `aufnahme` ist nur der Dateiname
    der rohen Aufnahme, nie ein Pfad. Die Datei liegt im Arbeitsordner der Szene und traegt den Text der Saetze."""
    return {
        "takt": True,
        "dauer_s": _t(gesprochen.dauer_s),
        "quelle": getattr(gesprochen, "worte_quelle", ""),
        "saetze": [{"text": s.text, "start_s": _t(s.start_s), "dauer_s": _t(s.dauer_s),
                    "aufnahme": Path(s.aufnahme).name if s.aufnahme else "",
                    "schnitt": [_t(x) for x in s.schnitt] if s.schnitt else None,
                    "worte": [[w.text, _t(w.start_s), _t(w.ende_s)] for w in s.worte]}
                   for s in gesprochen.saetze],
        "schritte": [{"vorlage": p.vorlage, "start_s": _t(p.start_s), "dauer_s": _t(p.dauer_s),
                      "schnitt_s": _t(p.start_s if p.schnitt_s is None else p.schnitt_s), "blende_s": _t(p.blende_s),
                      "ab_satz": p.ab_satz, "ab_wort": p.ab_wort} for p in plan],
        "bloecke": [{"satz": b.satz, "text": " ".join(b.zeilen), "start_s": _t(b.start_s), "ende_s": _t(b.ende_s)}
                    for b in bloecke],
        "einblendungen": [{"schritt": e.schritt, "text": e.text, "start_s": _t(e.start_s), "ende_s": _t(e.ende_s)}
                          for e in einblendungen],
    }


def _lippen_einsetzen(lippen, szene: dict, plan: list, erklaer: dict | None, gesprochen, ordner: Path) -> dict | None:
    """Fuellt die Fenster der grossen Figur (video_slides.figur_fenster, mit der Szene) mit Lippen-Clips: je Fenster
    ein Aufruf lippen(wav, start_s, dauer_s); ein gelieferter Pfad liegt danach als lippen-<i>.mp4 im `ordner` (i =
    Index des Schritts, 0 fuer den Rahmen) und steht als `figur_clip` im Rahmen bzw. in den Feldern des Schritts.
    None, eine Ausnahme oder eine Datei, die sich nicht kopieren laesst, lassen das Fenster beim Standbild: der Ton der
    Szene ist schon bezahlt, ein gescheiterter Lippen-Lauf bricht sie nie ab; ebenso heisst ein Fehler beim Bestimmen
    der Fenster: keine Fenster. Gibt den (kopierten) Rahmen zurueck."""
    try:
        fenster = video_slides.figur_fenster(plan, gesprochen.dauer_s, erklaer, szene)
    except Exception as e:  # noqa: BLE001 - die Fenster brechen die Szene nie ab
        LOG.warning("Fenster der Figur nicht bestimmt (%s), Standbild", type(e).__name__)
        return erklaer
    for i, start_s, dauer_s in fenster:
        name = f"lippen-{0 if i is None else i}.mp4"
        ziel = ordner / name
        with contextlib.suppress(OSError):               # kein alter Clip zaehlt als neuer (gesetzt wird er nur unten)
            ziel.unlink(missing_ok=True)
        try:
            quelle = lippen(gesprochen.wav, start_s, dauer_s)
        except Exception as e:  # noqa: BLE001 - ein Lippen-Lauf bricht die Szene nie ab
            LOG.warning("Lippen-Clip gescheitert (%s), Standbild", type(e).__name__)
            quelle = None
        if quelle is None:
            continue
        try:
            shutil.copyfile(quelle, ziel)
        except (OSError, TypeError) as e:
            with contextlib.suppress(OSError):
                ziel.unlink(missing_ok=True)
            LOG.warning("Lippen-Clip liess sich nicht uebernehmen (%s), Standbild", type(e).__name__)
            continue
        if i is None:
            erklaer = {**erklaer, "figur_clip": name}
        else:
            schritt = plan[i - 1]
            schritt.felder = {**schritt.felder, "figur_clip": name}
    return erklaer


def _spiegeln(ordner: Path, spiegel: Path, kopieren=shutil.copy2) -> None:
    """Spiegel des Ordners einer Szene unter WERKBANK fuer den Render. Traegt `ordner` die Marke einer Person
    (PERSON_MARKE), entsteht zuerst der leere Spiegel mit einer frischen Marke, erst danach kommt der Rest (ohne die
    Marke selbst): ein Absturz mitten in der Kopie laesst nie Bilder der Person ohne Marke liegen. Ohne Marke wie
    bisher eine einzige Kopie. Wirft wie shutil.copytree."""
    if not os.path.isfile(ordner / PERSON_MARKE):
        shutil.copytree(ordner, spiegel, copy_function=kopieren)
        return
    spiegel.mkdir(parents=True)
    marke = spiegel / PERSON_MARKE
    marke.write_bytes(b"")
    os.utime(marke)
    shutil.copytree(ordner, spiegel, copy_function=kopieren, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(PERSON_MARKE))


def _spiegel_entfernen(spiegel: Path) -> None:
    """Spiegel nach dem Render entfernen. Ohne Marke wie bisher (rmtree, Fehler uebergangen). Mit Marke erst alles
    andere, die Marke zuletzt und nur, wenn sonst nichts blieb; scheitert etwas, bleibt sie fuer das stuendliche
    Aufraeumen des Arbeiters, und eine Logzeile nennt nur die Art des Fehlers. Wirft nie."""
    try:
        marke = spiegel / PERSON_MARKE
        if not os.path.lexists(marke):
            shutil.rmtree(spiegel, ignore_errors=True)
            return
        fehler = None
        with os.scandir(spiegel) as eintraege:
            namen = [e.name for e in eintraege if e.name != PERSON_MARKE]
        for name in namen:
            pfad = spiegel / name
            try:
                if pfad.is_dir() and not pfad.is_symlink() and not _verknuepfung(pfad):
                    shutil.rmtree(pfad)
                else:
                    try:
                        os.remove(pfad)
                    except IsADirectoryError:
                        os.rmdir(pfad)            # Verknuepfung auf einen Ordner: nur sie selbst
            except OSError as e:
                fehler = fehler or e
        if fehler is not None:
            LOG.warning("Spiegel einer Person nicht ganz entfernt (%s); die Marke bleibt", type(fehler).__name__)
            return
        os.remove(marke)
        os.rmdir(spiegel)
    except Exception as e:  # noqa: BLE001 - das Entfernen darf den Fehler des Renders nie verdecken
        LOG.warning("Spiegel nicht entfernt (%s)", type(e).__name__)


def _verknuepfung(pfad: Path) -> bool:
    """Symlink oder Junction (Abzweig), ohne ihr zu folgen."""
    try:
        st = os.lstat(pfad)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def szene_rendern(szene: dict, gesprochen, marke: dict, ordner: Path, ziel: Path,
                  auftrag_ordner: Path | None = None, lippen=None) -> float:
    """Eine gesprochene Szene -> ein Clip im Einheitsformat von `normal_argumente` (H.264 yuv420p, 30 fps,
    1920x1080 oder bei szene["format"] == "hoch" 1080x1920, AAC 48 kHz Stereo, faststart), damit sich Clips spaeter
    ohne Neukodierung verbinden lassen. Das Format liest `video_slides.format_von`; hochkant gibt es nur die
    Vorlagen aus `video_slides.HOCH_VORLAGEN`.

    Schreibt Komposition, Ton, Schriften, Logo, Bilder und Clips nach `ordner`, rendert mit HyperFrames und
    normalisiert den Roh-Clip mit dem Ton aus `gesprochen.wav` (der eigene Ton des Renderers wird nicht verwendet: so
    haengt die Tonspur nie vom Mischer des Renderers ab). Gibt die Dauer des Clips zurueck; `RenderFehler`, wenn sie
    mehr als 0,5 s von `gesprochen.dauer_s` abweicht.

    Takt (22.12.2026): hochkant und mit `gesprochen.takt` prueft der Bildplan `ab_wort` gegen die Wortzahl je Satz,
    der Zeitplan schneidet am Wortanfang (zeitplan(takt=True)), die Komposition bekommt die Saetze (Untertitel und
    Einblendungen), neben der HTML-Datei liegt `ablauf.json` (`ablauf`), an der P3 misst, und der fertige Clip traegt
    die Kennung TAKT_KENNUNG (fuer die Szenenblende in video_zusammen). Fehlen dabei einem Satz
    die Wort-Zeiten (`video_slides.im_takt`), bricht die Szene vor jeder Datei mit `RenderFehler` ab. Ohne Takt bleibt
    jeder Aufruf wie zuvor und es entsteht keine `ablauf.json`; eine alte im Ordner wird immer zuerst entfernt.

    Ordner des Auftrags (23.12.2026): `auftrag_ordner` geht an `video_bild.finden`; nur damit gibt es Bilder
    "auftrag/<rel>" (Bilder aus Motiven dieses einen Auftrags). Ohne ihn bleibt jeder Aufruf wie zuvor.

    Figur einer Person (24.12.2026): die Mundbilder kommen aus video_slides.figur_von (mit figur_ablage und
    figur_fassung aus dem Zwischenspeicher). `lippen(wav, ab_s, dauer_s) -> Path | None` (etwa lippen.Lippen(...).clip)
    wird nach dem Zeitplan, nach allen Bildern und Clips und vor dem Schreiben der Komposition je Fenster aus
    video_slides.figur_fenster einmal gerufen (_lippen_einsetzen); None oder ein Fehler laesst das Fenster beim
    Standbild, die Szene entsteht trotzdem. Ein `figur_clip` aus der Szene (im Rahmen oder in einem Schritt) zaehlt nie:
    er wird immer zuerst entfernt, die Szene selbst bleibt unveraendert. Ohne `lippen` und ohne einen solchen Wert ist
    die Seite wie zuvor.
    """
    ordner, ziel = Path(ordner), Path(ziel)
    (ordner / "ablauf.json").unlink(missing_ok=True)       # kein alter Ablauf zaehlt als neuer, auch nach Fehlern
    bild = szene.get("bild") if isinstance(szene, dict) else None
    format = video_slides.format_von(szene)
    takt = format == "hoch" and getattr(gesprochen, "takt", False)
    # Ablauf und Seite gehen nur gemeinsam in den Takt: dasselbe Praedikat wie die Komposition, sonst beschriebe
    # ablauf.json Untertitel, die die Seite nie zeigt
    if takt and not video_slides.im_takt(szene, gesprochen.saetze):
        nr = next((i for i, s in enumerate(gesprochen.saetze, 1) if not getattr(s, "worte", None)), 1)
        raise RenderFehler(f"Im Takt fehlen Satz {nr} die Wort-Zeiten.")
    if takt:
        fehler = video_slides.bild_pruefen(bild, len(gesprochen.saetze), format,
                                           worte=[len(s.worte) for s in gesprochen.saetze])
    else:
        fehler = video_slides.bild_pruefen(bild, len(gesprochen.saetze), format)
    if fehler:
        raise RenderFehler("Der Bildplan der Szene ist ungueltig: " + fehler[0])
    ordner.mkdir(parents=True, exist_ok=True)
    if takt:
        try:
            plan = video_slides.zeitplan(bild, gesprochen.saetze, gesprochen.dauer_s, takt=True)
        except ValueError:
            raise RenderFehler("Die Szene ist zu kurz fuer die Zahl ihrer Schritte im Takt.") from None
    else:
        plan = video_slides.zeitplan(bild, gesprochen.saetze, gesprochen.dauer_s)
    for p in plan:                                       # ein figur_clip aus der Szene zaehlt nie (wie clip_name)
        if "figur_clip" in p.felder:
            p.felder = {k: v for k, v in p.felder.items() if k != "figur_clip"}
    shutil.copyfile(gesprochen.wav, ordner / "ton.wav")
    (ordner / "schriften").mkdir(exist_ok=True)
    for name in video_slides.schrift_dateien(marke):
        shutil.copyfile(video_slides.SCHRIFTEN / name, ordner / "schriften" / name)
    logo = video_slides.logo_name(marke)
    if logo:
        shutil.copyfile(marke["logo"], ordner / logo)
    # Erklaervideo (szene["erklaer"], vom Arbeiter gesetzt): Rahmen und Figur; der Mund folgt der Tonspur der Szene
    # Kopie des Rahmens ohne `figur_clip`: den setzt allein _lippen_einsetzen, ein Wert aus der Szene zaehlt nie
    erklaer = szene.get("erklaer") if isinstance(szene.get("erklaer"), dict) else None
    if erklaer is not None:
        erklaer = {k: v for k, v in erklaer.items() if k != "figur_clip"}
    mund_css = ""
    if erklaer is not None:
        bilder = video_slides.figur_von(erklaer)
        for name, quelle in bilder.items():
            shutil.copyfile(quelle, ordner / name)
        if bilder:
            mund_css = video_mund.keyframes(video_mund.wechsel(gesprochen.wav), gesprochen.dauer_s)
    # Bildschirm-Folien und Bildszenen (video_bild.VORLAGEN_MIT_BILD): das Bild aus dem freigegebenen Ordner liegt
    # als bild<i><endung> neben der HTML-Datei (gesetzt wird `bild_name` nur im Zeitplan, die Szene selbst bleibt
    # unveraendert). szene["bild_ordner"] (vom Arbeiter gesetzt wie `erklaer`) schraenkt die Ordner ein; fehlt es,
    # gelten alle wie bisher
    bild_ordner = _bild_ordner(szene)
    for i, p in enumerate(plan, 1):
        if p.vorlage not in video_bild.VORLAGEN_MIT_BILD:
            continue
        quelle = video_bild.finden(p.felder.get("datei"), bild_ordner, auftrag_ordner=auftrag_ordner)
        if quelle is None:
            raise RenderFehler(f"Das Bild nennt eine Bilddatei, die es nicht gibt (Schritt {i}).")
        name = f"bild{i}{quelle.suffix.lower()}"
        shutil.copyfile(quelle, ordner / name)
        p.felder = {**p.felder, "bild_name": name}
    # Clip-Szenen (video_bild.VORLAGEN_MIT_CLIP): der Clip aus dem freigegebenen Ordner liegt als clip-<i>.mp4 neben
    # der HTML-Datei, schon stumm, im Format der Szene und auf die Dauer des Schritts gebracht (clip_argumente).
    # `clip_name` setzt immer diese Stelle, ein Wert aus der Szene zaehlt nie
    env = {**os.environ, "DO_NOT_TRACK": "1"}
    for i, p in enumerate(plan, 1):
        if p.vorlage not in video_bild.VORLAGEN_MIT_CLIP:
            continue
        quelle = video_bild.finden_clip(p.felder.get("datei"), bild_ordner)
        if quelle is None:
            raise RenderFehler(f"Das Bild nennt eine Clipdatei, die es nicht gibt (Schritt {i}).")
        name = f"clip-{i}.mp4"
        (ordner / name).unlink(missing_ok=True)          # kein alter Clip zaehlt als neuer
        ab = p.felder.get("ab_s", 0)                     # von bild_pruefen geprueft: Zahl von 0 bis AB_S_MAX
        if _lauf(clip_argumente(quelle, ordner / name, float(ab), p.dauer_s, format), 600, None, env) != 0 \
                or not (ordner / name).exists():
            raise RenderFehler(f"Der Clip liess sich nicht vorbereiten (Schritt {i}).")
        p.felder = {**p.felder, "clip_name": name}
    # Lippen-Clips der grossen Figur: erst jetzt, da kein Bild und kein Clip der Szene mehr scheitern kann (ein Lauf
    # kostet Minuten); ohne `lippen` bleibt die Seite wie zuvor
    if lippen is not None:
        erklaer = _lippen_einsetzen(lippen, szene, plan, erklaer, gesprochen, ordner)
    komposition, roh = ordner / "index.html", ordner / "roh.mp4"
    if takt:
        komposition.write_text(video_slides.komposition(szene, plan, marke, "ton.wav", gesprochen.dauer_s,
                                                        erklaer=erklaer, mund_css=mund_css,
                                                        saetze=gesprochen.saetze), encoding="utf-8")
        # vor dem Rendern geschrieben: auch ein gescheiterter Render laesst den Ablauf fuer P3 und die Fehlersuche da
        # dieselbe Anzeigeschrift und dieselbe Figur wie die Komposition: Groesse und Zeilen der Bloecke stimmen mit
        # der Seite ueberein
        mit_figur = erklaer is not None and bool(video_slides.figur_von(erklaer))
        a = ablauf(gesprochen, plan,
                   video_untertitel.bloecke(gesprochen.saetze, plan, video_untertitel.familie_der_marke(marke),
                                            mit_figur),
                   video_untertitel.einblendungen(gesprochen.saetze, plan))
        (ordner / "ablauf.json").write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        komposition.write_text(video_slides.komposition(szene, plan, marke, "ton.wav", gesprochen.dauer_s,
                                                        erklaer=erklaer, mund_css=mund_css), encoding="utf-8")
    spiegel = None
    try:
        # HyperFrames nimmt nur Kompositionen innerhalb des Projektordners an: liegt `ordner` anderswo,
        # wird er fuer den Render dorthin gespiegelt (renders/ ist git-ignoriert) und danach entfernt.
        try:
            ordner.resolve().relative_to(WERKBANK.resolve())
        except ValueError:
            spiegel = WERKBANK / SPIEGEL_NAME.format(uuid.uuid4().hex)
            _spiegeln(ordner, spiegel)
            komposition, roh = spiegel / "index.html", spiegel / "roh.mp4"
        rendern(komposition, roh)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        # im Takt traegt der Clip die Kennung: nur dann blendet video_zusammen und schneidet Vorlauf und Nachlauf
        args = normal_argumente(roh.resolve(), ziel.resolve(), (komposition.parent / "ton.wav").resolve(), format,
                                takt=takt)
        if _lauf(args, 600, None, env) != 0 or not ziel.exists():
            raise RenderFehler("Der Clip liess sich nicht normalisieren.")
    finally:
        roh.unlink(missing_ok=True)
        if spiegel is not None:
            _spiegel_entfernen(spiegel)
    dauer = pruefen(ziel)["dauer_s"]
    if abs(dauer - gesprochen.dauer_s) > DAUER_TOLERANZ_S:
        ziel.unlink(missing_ok=True)   # kein falscher Clip bleibt liegen
        raise RenderFehler("Der Clip ist nicht so lang wie die gesprochene Szene.")
    return dauer

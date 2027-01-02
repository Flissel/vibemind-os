"""Fertigstellen eines Werkbank-Videos (11.11.2026): die freigegebenen Szenen-Clips vom Server holen, ohne
Neukodierung zusammenfuegen, den Ton in zwei Durchgaengen auf -14 LUFS bringen, das Ergebnis gegen die Guideline
messen, hochladen und mit Titel, Beschreibung, Kapitelmarken, Messnotiz und Warnungen melden.

Das Verbinden per Stream-Copy geht nur, weil jeder Clip dieselben Stromparameter hat (`video_rendern.normal_argumente`);
das wird vorher mit `pruefen` kontrolliert. ffmpeg-Ausgaben gehen in Dateien, nie in Pipes; Zeitlimits beenden den
Prozessbaum ueber die PID (Hilfen aus `video_rendern`). Texte an den Betreiber sind kurze deutsche Saetze ohne Pfade,
Sprechtexte oder Ausnahmetexte.

Hochformat im Takt (22.12.2026): Clips mit der Kennung des Takts (`video_rendern.TAKT_KENNUNG`) werden mit einer
weichen Szenenblende neu kodiert verbunden (`blende_argumente`); nur das Bild blendet, der Ton wird aneinandergehaengt,
damit die Atempause still bleibt. Hochkante Clips ohne Kennung werden verbunden wie quer.

Song-Reel (02.01.2027): Der Ton eines Songs vertraegt keine Naht. Darum kommt er am fertigen Video noch einmal aus einem
Guss vom ganzen Song (`werkbank_song.ton_des_ganzen`), schon auf seiner Lautheit, und ohne Musikbett der Marke."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import wave
from pathlib import Path

from spaces.marketing.claw import video_slides, video_texte
from spaces.marketing.workers import video_claw, werkbank_song
from spaces.marketing.workers.strichfilm import FilmFehler
from spaces.marketing.workers.video_rendern import RenderFehler, _lauf, pruefen
from spaces.marketing.workers.video_takt import FPS, SZENENBLENDE_BILDER, VORLAUF_S

LOG = logging.getLogger("video_zusammen")

LUFS_ZIEL = -14.0
WPM_ZIEL = (190, 230)
TRUEPEAK = -1.5
LRA_ZIEL = 11
MUSIK_PEGEL = 0.06
SONG_TOLERANZ_S = 0.25           # so weit duerfen die Summe der Teile und der Song auseinanderliegen
MESSNOTIZ_MAX = 1500             # wie die Werkbank-API
PLATZ_FAKTOR = 3                 # frei sein muss: Summe der Clip-Groessen x 3 (Clips, Verbindung, Endfassung)
PLATZ_START_BYTES = 512 * 1024 ** 2   # vor dem ersten Clip, dessen Groesse noch niemand kennt
SATZ_VIDEO = "Das Video ließ sich nicht zusammenfügen."
_CLIP_NR = re.compile(r"-s(\d{2,3})-f\d+\.mp4$")
_HF_NR = re.compile(r"-h(\d{2,3})-f\d+\.mp4$")
HF_NAME = re.compile(r"wb-([0-9a-f]{8})-h([0-9]{2,3})-f([0-9]{1,3})\.mp4")   # Higgsfield-Uebergang IN die Szene NN


class ZusammenFehler(Exception):
    """Zusammenfuegen oder Lautheit fehlgeschlagen; `grund` ist ein kurzer deutscher Satz ohne Pfade."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


# --- ffmpeg-Argumente --------------------------------------------------------------------------

def concat_argumente(liste: Path, ziel: Path) -> list[str]:
    return ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
            "-c", "copy", "-movflags", "+faststart", str(ziel)]


BLENDE_S = SZENENBLENDE_BILDER / FPS    # Szenenblende im Hochformat; Muster und Herkunft in video_takt
# kuerzer darf ein Clip im Hochformat nicht sein: Vorlauf, Blende und ein Bild, das sichtbar bleibt
BLENDE_MIN_CLIP_S = VORLAUF_S + BLENDE_S + 1 / FPS


def blende_argumente(clips: list[Path], dauern: list[float], ziel: Path, ton: list[bool] | None = None) -> list[str]:
    """Hochformat: Clips mit weicher Szenenblende verbinden (neu kodiert). Vom ersten Clip faellt der Vorlauf weg;
    das Bild blendet per xfade (Versatz: bisherige Bilddauer minus Blende), der Ton wird nicht gemischt, sondern
    je Clip auf genau seinen Anteil gebracht und aneinandergehaengt. So faellt vom Ton jedes Clips ausser dem
    letzten der Nachlauf weg, der im Takt reine Stille ist, und an der Naht bleibt die Atempause still.

    `dauern` je Clip aus `pruefen`; `ton` sagt je Clip, ob er eine Tonspur hat (ohne Angabe: alle), sonst bekommt
    er fuer seinen Anteil Stille. Alle Eingaenge werden auf dieselbe Bildrate, Zeitbasis, Pixelformat und dasselbe
    Tonformat gebracht, weil xfade und concat das verlangen; Zahlen mit drei Nachkommastellen."""
    blende = BLENDE_S
    ton = [True] * len(clips) if ton is None else list(ton)
    bild = [float(d) - (VORLAUF_S if i == 0 else 0.0) for i, d in enumerate(dauern)]
    # Versatz jeder Blende in der Zeit des Ergebnisses; daraus auch die Grenzen der Tonanteile, damit Ton und Bild
    # nach dem Runden auf Tausendstel gleich lang sind und der Ton spaeterer Szenen nicht wegdriftet
    versatz, laenge = [], bild[0]
    for b in bild[1:]:
        versatz.append(round(laenge - blende, 3))
        laenge = laenge - blende + b
    grenzen = [0.0, *versatz, round((versatz[-1] if versatz else 0.0) + round(bild[-1], 3), 3)]
    teile: list[str] = []
    for i in range(len(clips)):
        ab = f"trim=start={VORLAUF_S:.3f},setpts=PTS-STARTPTS," if i == 0 else ""
        # Zeitbasis ein Bild: xfade rechnet den Versatz in ganze Bilder um (gerundet); mit feinerer Zeitbasis begaenne
        # die Blende erst am Bild hinter dem auf Tausendstel gerundeten Versatz. tpad haengt das letzte Bild an,
        # falls die Bildspur etwas kuerzer ist als die gemessene Dauer.
        teile.append(f"[{i}:v]{ab}fps={FPS},settb=1/{FPS},format=yuv420p,setsar=1,"
                     f"tpad=stop_mode=clone:stop_duration={blende:.3f},trim=duration={bild[i]:.3f}[v{i}]")
        anteil = round(grenzen[i + 1] - grenzen[i], 3)
        if ton[i]:
            ab = f"atrim=start={VORLAUF_S:.3f}," if i == 0 else ""
            teile.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,{ab}asetpts=PTS-STARTPTS,"
                         f"apad=whole_dur={anteil:.3f},atrim=duration={anteil:.3f}[a{i}]")
        else:
            teile.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={anteil:.3f}[a{i}]")
    if len(clips) == 1:
        teile += ["[v0]null[v]", "[a0]anull[a]"]
    else:
        vorher = "v0"
        for i, v in enumerate(versatz, 1):
            nach = "v" if i == len(versatz) else f"x{i}"
            teile.append(f"[{vorher}][v{i}]xfade=transition=fade:duration={blende:.3f}:offset={v:.3f}[{nach}]")
            vorher = nach
        teile.append("".join(f"[a{i}]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=0:a=1[a]")
    eingaben = [x for c in clips for x in ("-i", str(c))]
    # -map_metadata -1: die Kennung des Takts gehoert zu den Clips, nicht ins fertige Video
    return ["ffmpeg", "-y", "-loglevel", "error", *eingaben, "-filter_complex", ";".join(teile),
            "-map", "[v]", "-map", "[a]", "-map_metadata", "-1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(ziel)]


def _lautheit_filter(extra: str = "") -> str:
    return f"loudnorm=I={LUFS_ZIEL:g}:TP={TRUEPEAK:g}:LRA={LRA_ZIEL}{extra}"


def _ton_kette(filter_: str, musik: Path | None) -> list[str]:
    """Argumente ab den Eingaengen: ohne Musik `-af`, mit Musik das Bett (leise, endlos) per amix daruntergelegt
    und auf die Laenge des Videos geschnitten (duration=first), dann der Lautheitsfilter auf der Mischung."""
    if musik is None:
        return ["-af", filter_]
    return ["-filter_complex",
            f"[1:a]volume={MUSIK_PEGEL}[bett];[0:a][bett]amix=inputs=2:duration=first:normalize=0[mix];[mix]{filter_}[a]"]


def _eingaben(quelle: Path, musik: Path | None) -> list[str]:
    a = ["-i", str(quelle)]
    if musik is not None:
        a += ["-stream_loop", "-1", "-i", str(musik)]
    return a


def lautheit_messen_argumente(quelle: Path, musik: Path | None = None) -> list[str]:
    """Erster Durchgang: misst die Lautheit (JSON im Protokoll); mit `musik` an der Mischung."""
    a = ["ffmpeg", "-hide_banner", "-nostats", *_eingaben(quelle, musik), "-vn",
         *_ton_kette(_lautheit_filter(":print_format=json"), musik)]
    if musik is not None:
        a += ["-map", "[a]"]
    return a + ["-f", "null", "-"]


def lautheit_argumente(quelle: Path, ziel: Path, gemessen: dict, musik: Path | None = None) -> list[str]:
    """Zweiter Durchgang mit den Werten des ersten (`measured_*`); Bild kopiert, Ton AAC 48 kHz."""
    messwerte = (f":measured_I={gemessen['input_i']}:measured_TP={gemessen['input_tp']}"
                 f":measured_LRA={gemessen['input_lra']}:measured_thresh={gemessen['input_thresh']}"
                 f":offset={gemessen['target_offset']}:linear=true:print_format=summary")
    karte = ["-map", "0:v:0", "-map", "[a]" if musik is not None else "0:a:0"]
    return ["ffmpeg", "-y", "-loglevel", "error", *_eingaben(quelle, musik),
            *_ton_kette(_lautheit_filter(messwerte), musik), *karte,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(ziel)]


def ton_einsetzen_argumente(quelle: Path, ton: Path, ziel: Path) -> list[str]:
    """Bild kopiert, Ton aus einer fertigen Tondatei (AAC 48 kHz Stereo), ohne weitere Aenderung."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-i", str(quelle), "-i", str(ton), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(ziel)]


def musik_datei(mandant: str) -> Path | None:
    """`MARKETING_VIDEO_MUSIK_ORDNER/<mandant>.mp3`, sonst None (dann kein Bett)."""
    ordner = os.environ.get("MARKETING_VIDEO_MUSIK_ORDNER", "")
    if not ordner or not re.fullmatch(r"[\w.-]+", mandant or "") or ".." in mandant:
        return None
    pfad = Path(ordner) / f"{mandant}.mp3"
    return pfad if pfad.is_file() else None


# --- Zusammenfuegen ----------------------------------------------------------------------------

def _nr(clip: Path, stelle: int) -> int:
    m = _CLIP_NR.search(clip.name)
    return int(m.group(1)) if m else stelle


def _was(clip: Path, stelle: int) -> str:
    """Wie der Clip dem Betreiber genannt wird: "Szene 3" oder "Der Übergang vor Szene 3"."""
    m = _HF_NR.search(clip.name)
    return f"Der Übergang vor Szene {int(m.group(1))}" if m else f"Szene {_nr(clip, stelle)}"


def _aufzaehlen(teile: list[str]) -> str:
    return teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]


def _ohne_kennung(namen: list[str]) -> str:
    """Satz fuer ein Werk, in dem nur manche hochkanten Clips die Kennung des Takts tragen: genannt werden alle Clips
    OHNE Kennung, denn nur sie muessen neu gerendert werden ("Szene 1, 2 und 4 sind ...")."""
    szenen = [n.removeprefix("Szene ") for n in namen if n.startswith("Szene ")]
    andere = [n[0].lower() + n[1:] for n in namen if not n.startswith("Szene ")]     # Uebergaenge mit ihrem Namen
    teile = ([f"Szene {_aufzaehlen(szenen)}"] if szenen else []) + andere
    if len(namen) == 1:
        satz = f"{namen[0]} ist nicht im Takt gebaut; bitte "
        return satz + ("diese Szene neu rendern." if szenen else "ihn neu erzeugen.")
    satz = f"{_aufzaehlen(teile)} sind nicht im Takt gebaut; bitte "
    return satz + ("diese Szenen neu rendern." if not andere else "diese Clips neu erzeugen.")


def mit_uebergaengen(szenen: list[dict], uebergaenge, aid8: str) -> tuple[list[tuple[str, bool]], list[dict]]:
    """Reihenfolge der Dateien mit den fertigen Higgsfield-Uebergaengen ([(datei, ist_uebergang)]) und die Szenen
    fuer die Kapitelmarken: die Dauer eines Uebergangs zaehlt zur Szene DAVOR, damit die Marke der naechsten Stufe
    auf deren erstem Bild liegt. Eintraege, die nicht zum Auftrag oder zu keiner Szene passen, fallen weg."""
    je_nr: dict[int, dict] = {}
    for u in uebergaenge if isinstance(uebergaenge, list) else []:
        m = HF_NAME.fullmatch(str(u.get("datei") or "")) if isinstance(u, dict) else None
        if m and m.group(1) == aid8 and isinstance(u.get("nach_nr"), int) and int(m.group(2)) == u["nach_nr"]:
            je_nr[u["nach_nr"]] = u
    folge: list[tuple[str, bool]] = []
    marken = [dict(s) for s in szenen]
    for i, s in enumerate(szenen):
        u = je_nr.get(int(s["nr"]))
        if u and i > 0:
            folge.append((str(u["datei"]), True))
            dauer = u.get("dauer_s")
            if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) \
                    and isinstance(marken[i - 1].get("dauer_s"), (int, float)):
                marken[i - 1]["dauer_s"] = marken[i - 1]["dauer_s"] + dauer
        folge.append((str(s["clip_datei"]), False))
    return folge, marken


def _ffmpeg(args: list[str], zeitlimit_s: float, schritt: str, protokoll: Path | None = None) -> None:
    try:
        code = _lauf(args, zeitlimit_s, None, dict(os.environ), protokoll)
    except RenderFehler as e:
        raise ZusammenFehler(f"{schritt} ist gescheitert: {e.grund}") from None
    if code != 0:
        raise ZusammenFehler(f"{schritt} ist gescheitert (ffmpeg Exit {code}).")


def _liste_zeile(pfad: Path) -> str:
    return "file '" + str(pfad.resolve()).replace("\\", "/").replace("'", "'\\''") + "'"


def _lautheit_lesen(protokoll: Path) -> dict:
    text = protokoll.read_text(encoding="utf-8", errors="replace")
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", text)
    if not blocks:
        raise ZusammenFehler("Die Lautheit ließ sich nicht messen.")
    try:
        werte = json.loads(blocks[-1])
        gemessen = {k: str(werte[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
        if any(v.strip().lower() in ("-inf", "inf", "nan") for v in gemessen.values()):
            raise ValueError
        for v in gemessen.values():
            float(v)
    except (ValueError, KeyError, TypeError):
        raise ZusammenFehler("Die Lautheit ließ sich nicht messen (kein Ton?).") from None
    return gemessen


def _bild_dauer(dauer_s: float) -> float:
    """Dauer der Bildspur: ganze Bilder. Die Tonspur eines Clips ragt bis zu einem AAC-Block darueber hinaus."""
    return round(dauer_s * FPS) / FPS


def zusammenfuegen(clips: list[Path], ziel: Path, musik: Path | None = None, zeitlimit_s: float = 1800,
                   ton_ganz: Path | None = None) -> None:
    """Clips (in Reihenfolge) verbinden, dann auf -14 LUFS bringen (Bild kopiert). Vorher wird geprueft, dass alle
    Clips dieselben Masse, 30 fps und Ton haben; sonst `ZusammenFehler` mit der Szenennummer. Die Masse bestimmt der
    erste Clip, wenn sie einem Format aus video_slides.MASSE entsprechen (quer 1920x1080, hoch 1080x1920); sonst gilt
    1920x1080. Verbunden wird ohne Neukodierung (concat mit Stream-Kopie).

    Hochkante Clips, die im Takt gebaut sind (Kennung in der Datei, `pruefen` liefert `takt`), werden stattdessen mit
    Szenenblende neu kodiert verbunden (`blende_argumente`), weil nur sie Vorlauf und Nachlauf haben; dort bekommt
    ein Clip ohne Tonspur Stille, und jeder Clip muss mindestens BLENDE_MIN_CLIP_S lang sein. Traegt kein Clip die
    Kennung, wird auch hochkant wie oben verbunden; tragen sie nur manche, `ZusammenFehler`, der alle Clips ohne
    Kennung nennt (nur sie muessen neu gerendert werden).

    `ton_ganz` (WAV, Song-Reel): ersetzt den Ton aller Clips; Lautheit und `musik` entfallen. Die Clips stehen dann genau
    auf Bildgrenzen hintereinander, damit Bild und Song nicht auseinanderlaufen."""
    clips, ziel = [Path(c) for c in clips], Path(ziel)
    if not clips:
        raise ZusammenFehler("Es gibt keine Clips zum Zusammenfügen.")
    erwartet: tuple[int, int] | None = None
    hoch = False
    geprueft: list[tuple[str, dict]] = []
    for i, clip in enumerate(clips, 1):
        nr, was = _nr(clip, i), _was(clip, i)
        try:
            p = pruefen(clip)
        except RenderFehler:
            if was.startswith("Der"):
                raise ZusammenFehler(f"{was} ließ sich nicht prüfen.") from None
            raise ZusammenFehler(f"Der Clip der Szene {nr} ließ sich nicht prüfen.") from None
        if erwartet is None:
            masse = (p["breite"], p["hoehe"])
            erwartet = masse if masse in video_slides.MASSE.values() else video_slides.MASSE["quer"]
            hoch = erwartet == video_slides.MASSE["hoch"]
        if (p["breite"], p["hoehe"]) != erwartet:
            raise ZusammenFehler(f"{was} hat {p['breite']}x{p['hoehe']} statt {erwartet[0]}x{erwartet[1]}.")
        if p["fps"] != 30:
            raise ZusammenFehler(f"{was} hat {p['fps']} statt 30 Bilder pro Sekunde.")
        geprueft.append((was, p))
    # die Kennung zaehlt nur hochkant; quer wird immer per Stream-Kopie verbunden
    kennung = [hoch and bool(p.get("takt")) for _, p in geprueft]
    takt = all(kennung)
    if any(kennung) and not takt:
        raise ZusammenFehler(_ohne_kennung([was for (was, _), k in zip(geprueft, kennung) if not k]))
    dauern: list[float] = []
    ton: list[bool] = []
    for was, p in geprueft:
        if not p["ton"] and not takt:
            raise ZusammenFehler(f"{was} hat keinen Ton.")
        if takt and p["dauer_s"] < BLENDE_MIN_CLIP_S:
            raise ZusammenFehler(f"{was} ist mit {p['dauer_s']:.2f} s zu kurz für die Szenenblende.")
        dauern.append(p["dauer_s"])
        ton.append(bool(p["ton"]))
    ziel.parent.mkdir(parents=True, exist_ok=True)
    liste = ziel.with_name(ziel.stem + ".liste.txt")
    roh = ziel.with_name(ziel.stem + ".roh.mp4")
    protokoll = ziel.with_name(ziel.stem + ".lautheit.log")
    try:
        if takt:
            _ffmpeg(blende_argumente(clips, dauern, roh, ton), zeitlimit_s, "Das Verbinden der Clips")
        else:
            zeilen = [_liste_zeile(c) + (f"\nduration {_bild_dauer(d):.6f}" if ton_ganz is not None else "")
                      for c, d in zip(clips, dauern)]
            liste.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
            _ffmpeg(concat_argumente(liste, roh), zeitlimit_s, "Das Verbinden der Clips")
        if ton_ganz is not None:
            _ffmpeg(ton_einsetzen_argumente(roh, ton_ganz, ziel), zeitlimit_s, "Das Einsetzen des Songs")
        else:
            _ffmpeg(lautheit_messen_argumente(roh, musik), zeitlimit_s, "Das Messen der Lautheit", protokoll)
            gemessen = _lautheit_lesen(protokoll)
            _ffmpeg(lautheit_argumente(roh, ziel, gemessen, musik), zeitlimit_s, "Das Angleichen der Lautheit")
        if not ziel.is_file():
            raise ZusammenFehler("Das fertige Video wurde nicht geschrieben.")
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise
    finally:
        for f in (liste, roh, protokoll):
            f.unlink(missing_ok=True)


# --- Messnotiz ---------------------------------------------------------------------------------

def _tempo_satz(wpm: int) -> str:
    lo, hi = WPM_ZIEL
    ziel = f"{wpm} Wörter/min, Ziel {lo}–{hi}"
    if wpm < lo:
        return f"Sprechtempo: {ziel} ({lo - wpm} darunter)"
    if wpm > hi:
        return f"Sprechtempo: {ziel} ({wpm - hi} darüber)"
    return f"Sprechtempo: {ziel} (im Ziel)"


def messnotiz(werte: dict | None, szenen: list[dict], aufrufe: int) -> tuple[str, list[str]]:
    """(Notiz fuer den Betreiber, Warnungen). Die Notiz ist schlichtes Deutsch, hoechstens 1500 Zeichen: die
    Messung gegen die Guideline, das Sprechtempo als Abweichung vom Ziel und die Zahl der Modell-Aufrufe."""
    warnungen: list[str] = []
    teile: list[str] = []
    if werte is None:
        warnungen.append("Messung nicht möglich")
        teile.append("Messung nicht möglich: Das Video ließ sich nicht gegen die Guideline messen.")
    else:
        teile.append(video_claw.messung_text(werte))
    woerter = sum(len(str(s.get("sprechtext") or "").split()) for s in szenen)
    dauer = sum(float(s["dauer_s"]) for s in szenen
                if isinstance(s.get("dauer_s"), (int, float)) and not isinstance(s.get("dauer_s"), bool))
    if dauer <= 0 and werte:
        dauer = float(werte.get("dauer_s") or 0)
    if dauer > 0 and woerter:
        teile.append(_tempo_satz(round(woerter / (dauer / 60))))
    teile.append(f"Modell-Aufrufe: {int(aufrufe)}")
    lokal = sum(1 for s in szenen if s.get("engine") == "chatterbox")
    eleven = sum(1 for s in szenen if s.get("engine") == "elevenlabs")
    if lokal and eleven:
        warnungen.append(f"Stimmen gemischt: {lokal} Szenen lokal, {eleven} Szenen ElevenLabs")
    return "\n".join(teile)[:MESSNOTIZ_MAX], warnungen


# --- Fertigstellen -----------------------------------------------------------------------------

def arbeitsordner(aid8: str) -> Path:
    """%LOCALAPPDATA%\\VibeMind\\werkbank\\<aid8>\\video"""
    wurzel = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(wurzel) / "VibeMind" / "werkbank" / aid8 / "video"


def _wav_dauer(pfad: Path) -> float:
    with wave.open(str(pfad), "rb") as w:
        return w.getnframes() / w.getframerate()


def _frei(ordner: Path) -> int:
    return shutil.disk_usage(ordner).free


def _aufraeumen(ordner: Path, namen: list[str], leeren: bool) -> None:
    for n in namen:
        for f in (ordner / n, ordner / (n + ".teil")):
            f.unlink(missing_ok=True)
    if leeren:
        try:
            ordner.rmdir()       # nur, wenn nichts anderes darin liegt
        except OSError:
            pass


def _hinweis(api, aid: str, key: str, satz: str) -> None:
    try:
        api.hinweis(aid, key, satz)
    except Exception as e:  # noqa: BLE001 - ein verlorener Hinweis darf das Ergebnis nicht verdecken
        LOG.warning("Hinweis scheiterte: %s", type(e).__name__)


def _scheitern(api, aid: str, key: str, versuch: int, satz: str) -> None:
    """Hinweis und Grund am Server (I1: video_fehler, bis der Betreiber "Video neu zusammenfügen" drueckt)."""
    _hinweis(api, aid, key, satz)
    try:
        api.video_gescheitert(aid, versuch, satz)
    except Exception as e:  # noqa: BLE001 - der Arbeiter parkt den Versuch und meldet nach (N1, _MeldeApi)
        LOG.warning("Meldung des gescheiterten Videos scheiterte: %s", type(e).__name__)


def fertigstellen(api, werk: dict, ordner: Path | None = None) -> str:
    """Alle Szenen sind fertig: Clips holen, verbinden, Lautheit, messen, hochladen, melden. Rueckgabe `video`
    oder `fehler` (dann ein Hinweis und der Grund am Server; die Szenen bleiben fertig, auf dem Server wird nichts
    geloescht)."""
    aid = str(werk["auftrag"])
    aid8 = aid.replace("-", "")[:8]
    fassung = int(werk.get("video_fassung") or 0) + 1
    versuch = int(werk.get("video_versuch") or 0)
    name = f"wb-{aid8}-video-f{fassung}.mp4"
    key = f"video_f{fassung}_v{versuch}"
    szenen = sorted((s for s in werk.get("szenen") or [] if isinstance(s, dict)), key=lambda s: int(s["nr"]))
    eigener = ordner is None      # der Standardordner gehoert uns und geht mit; ein uebergebener bleibt
    ordner = arbeitsordner(aid8) if eigener else Path(ordner)
    angelegt: list[str] = []
    try:
        if not szenen or any(not s.get("clip_datei") for s in szenen):
            raise ZusammenFehler("Ein Szenen-Clip fehlt.")
        ordner.mkdir(parents=True, exist_ok=True)
        # Fertige Higgsfield-Uebergaenge (Migration 102) kommen zwischen ihre Szenen; die Marken verschieben sich mit.
        folge, marken_szenen = mit_uebergaengen(szenen, werk.get("hf_uebergaenge"), aid8)
        clips, geladen = [], 0
        for i, (datei, _uebergang) in enumerate(folge):
            ziel = ordner / datei
            if i == 0:
                benoetigt = PLATZ_START_BYTES
            else:               # die Groesse der restlichen Clips folgt aus den bisherigen (gleiches Format)
                benoetigt = geladen / i * len(folge) * PLATZ_FAKTOR - geladen
            if _frei(ordner) < benoetigt:
                raise ZusammenFehler("Auf dem PC ist nicht genug Platz für das Video frei.")
            angelegt.append(ziel.name)
            geladen += api.holen(aid, ziel.name, ziel)
            clips.append(ziel)
        angelegt.append(name)
        video = ordner / name
        dauer = sum(float(s["dauer_s"]) for s in marken_szenen if isinstance(s.get("dauer_s"), (int, float)))
        ton_ganz = werkbank_song.ton_des_ganzen(werk, ordner / f"wb-{aid8}-song.wav")
        if ton_ganz is None:
            musik = musik_datei(str(werk.get("mandant") or ""))
            zusammenfuegen(clips, video, musik, zeitlimit_s=max(1800.0, 2 * dauer))
        else:
            angelegt.append(ton_ganz.name)
            if abs(_wav_dauer(ton_ganz) - dauer) > SONG_TOLERANZ_S:
                raise ZusammenFehler("Bild und Song sind nicht gleich lang. Gib das Konzept neu in Auftrag.")
            zusammenfuegen(clips, video, None, zeitlimit_s=max(1800.0, 2 * dauer), ton_ganz=ton_ganz)
            szenen = [{**s, "sprechtext": ""} for s in szenen]      # gesungen: ein Sprechtempo gibt es nicht
        gesamt = pruefen(video)["dauer_s"]
        log = video_claw.video_messen(str(video), zeitlimit_s=max(120, 2 * gesamt),
                                      melden=lambda g: LOG.warning("Messung: %s", g))
        werte = video_claw.messwerte(log) if log else None
        notiz, warnungen = messnotiz(werte, szenen, int(werk.get("aufrufe") or 0))
        kopf = video_texte.kopf(werk.get("gliederung") or {}, marken_szenen)
        api.hochladen(aid, name, video)
        api.fertig(aid, {"datei": name, "bytes": video.stat().st_size, "dauer_s": round(gesamt, 2),
                         "titel": kopf["titel"], "beschreibung": kopf["beschreibung"],
                         "zeitmarken": kopf["zeitmarken"], "messnotiz": notiz, "warnungen": warnungen,
                         "hf_dateien": [datei for datei, ist_uebergang in folge if ist_uebergang]})
    except (ZusammenFehler, FilmFehler) as e:
        LOG.warning("Video %s: %s", aid8, e.grund)
        _scheitern(api, aid, key, versuch, f"{SATZ_VIDEO} {e.grund}")
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Holen, Messen, Hochladen, Melden: nur der Typname geht ins Protokoll
        LOG.warning("Video %s scheitert: %s", aid8, type(e).__name__)
        _scheitern(api, aid, key, versuch, SATZ_VIDEO)
        return "fehler"
    finally:
        _aufraeumen(ordner, angelegt, eigener)
    return "video"

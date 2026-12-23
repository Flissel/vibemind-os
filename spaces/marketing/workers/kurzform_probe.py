"""Probe der Kurzform im Takt (22.12.2026): baut ein kurzes Hochformat-Video durch die ganze Strecke der Werkbank
(sprechen im Takt, rendern, verbinden) und misst es danach an den vier Pruefgroessen (video_pruefgroessen).

    python -m spaces.marketing.workers.kurzform_probe --szenen <datei> --bilder <ordner> --ziel <ordner>
        [--aufnahmen <ordner>] [--stimme <name>]

Die Probe loest nie einen bezahlten Aufruf aus. Steht die Werkbank auf der bezahlten Stimme (WERKBANK_STIMME), bricht
sie vor dem ersten Satz ab. Gesprochen wird entweder aus vorhandenen Aufnahmen (`aufnahmen_senden`) oder ueber den
lokalen Sprech-Dienst, dem jede Anfrage die lokale Stimme vorschreibt (`lokal_senden`); antwortet er nicht, bricht sie
ebenfalls vor dem ersten Satz ab. Einen Dienst startet sie nie.

Eingabe: `{"marke": {"akzent": "#...", "schrift": "..."}, "szenen": [{"text": "...", "bild": {"schritte": [...]}}]}`.
Die Marke kommt aus der Datei, nicht aus der Verwaltung. `bilder` gilt nur waehrend des Baus als freigegebener
Bildordner `probe` (die Schritte nennen `probe/<name>`). Ablage im Ziel: `szene-NN/` (Aufnahmen, Ablauf, Clip),
`video.mp4`, `video.wav` (Ton des Videos, mono 48 kHz) und `pruefung.json`; anderes im Ziel bleibt unberuehrt, die
Ordner `bilder` und `aufnahmen` werden nur gelesen. Jeder Szenenordner traegt die Datei MARKIERUNG; nur solche raeumt
eine spaetere Probe weg. Liegt ein fremder Szenenordner oder eine Eingabe im Ziel, bricht sie vor dem ersten Satz ab.
Der Sprech-Dienst muss auf diesem Rechner liegen. Meldungen nennen nie den Text der Szenen."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from spaces.marketing.workers import video_pruefgroessen, video_rendern, video_stimme, video_takt, video_zusammen

LOKALE_ENGINE = "chatterbox"        # der Wert, mit dem der Bestand die lokale Stimme nennt (Gesprochen.engine)
AUFNAHME_ENGINE = "aufnahme"        # so meldet sich eine vorhandene Aufnahme: keine Stimme hat sie eben gesprochen
LOKALE_HOSTS = ("localhost", "127.0.0.1", "::1")       # der Sprech-Dienst muss auf diesem Rechner laufen
BILD_ORDNER = "probe"
EIGENE_DATEIEN = ("video.mp4", "video.wav", "pruefung.json")
MARKIERUNG = ".kurzform-probe"      # liegt in jedem Szenenordner, den eine Probe anlegt; nur solche raeumt sie weg
_SZENE = re.compile(r"szene-\d{2}")
_NAMEN = {"p1": "P1 Wortanfang am Ton", "p2": "P2 Satzende ausgeklungen",
          "p3": "P3 kein Untertitel ueber dem naechsten Bild", "p4": "P4 Luft zwischen zwei Saetzen"}

SATZ_BEZAHLT = ("Die Werkbank ist auf die bezahlte Stimme gestellt; die Probe spricht nur lokal oder aus vorhandenen "
                "Aufnahmen.")
SATZ_DIENST = "Der lokale Sprech-Dienst antwortet nicht; die Probe startet ihn nicht. Abbruch vor dem ersten Satz."
SATZ_ADRESSE = ("Der Sprech-Dienst liegt nicht auf diesem Rechner (TON_DIENST_URL); die Probe spricht nur lokal. "
                "Abbruch vor dem ersten Satz.")
SATZ_FREMDE_STIMME = ("Der Sprech-Dienst sprach nicht mit der lokalen Stimme; die Probe haelt vor dem naechsten "
                      "Satz an.")
BEZAHLT_GESPROCHEN = "bezahlt_gesprochen"   # Merkmal am StimmeFehler: die Antwort nannte die bezahlte Stimme


class ProbeAbbruch(Exception):
    """Abbruch vor dem ersten Satz; der Text ist ein kurzer Satz ohne Pfad und ohne Text der Szenen."""


def dienst_lokal(adresse: str) -> bool:
    """Zeigt die Adresse des Sprech-Dienstes auf diesen Rechner (LOKALE_HOSTS)?"""
    try:
        host = urllib.parse.urlsplit(adresse).hostname
    except ValueError:
        return False
    return host is not None and host.lower() in LOKALE_HOSTS


def lokal_senden(nutzlast: dict) -> tuple[int, dict, bytes]:
    """Ein Satz an den lokalen Sprech-Dienst, immer mit der lokalen Stimme: so kann der Dienst nie auf die bezahlte
    ausweichen, auch wenn er selbst auf sie gestellt ist. Nennt eine Antwort mit Status 200 nicht die lokale Stimme
    (X-Ton-Engine), endet die Szene mit StimmeFehler, bevor der naechste Satz geht; ein Fehlerstatus geht wie
    bisher an szene_sprechen. Nannte die Antwort die bezahlte Stimme, traegt der Fehler zusaetzlich das Merkmal
    BEZAHLT_GESPROCHEN = True: dieser Satz wurde bezahlt gesprochen (anders als `elevenlabs`, das auch ein Ausfall
    der bezahlten Stimme setzt)."""
    status, kopf, rumpf = video_stimme._post({**nutzlast, "engine": LOKALE_ENGINE})
    if status == 200:
        engine = video_stimme._kopf(kopf, "X-Ton-Engine")
        if engine != LOKALE_ENGINE:
            fehler = video_stimme.StimmeFehler(SATZ_FREMDE_STIMME, elevenlabs=engine == "elevenlabs")
            setattr(fehler, BEZAHLT_GESPROCHEN, engine == "elevenlabs")
            raise fehler
    return status, kopf, rumpf


def aufnahmen_senden(ordner: Path) -> Callable[[dict], tuple[int, dict, bytes]]:
    """Sendeweg aus vorhandenen Aufnahmen: liefert je Anfrage die naechste `*.wav` aus `ordner` (nach Name sortiert,
    ueber alle Szenen fortlaufend); ist keine mehr da, Status 500 wie ein Dienst, der nicht sprechen konnte."""
    dateien = sorted((p for p in Path(ordner).glob("*.wav") if p.is_file()), key=lambda p: p.name)
    stand = iter(dateien)

    def senden(nutzlast: dict) -> tuple[int, dict, bytes]:
        datei = next(stand, None)
        if datei is None:
            return 500, {}, b""
        return 200, {"X-Ton-Engine": AUFNAHME_ENGINE}, datei.read_bytes()

    return senden


def ton_ausziehen(video: Path, wav: Path) -> None:
    """Ton des fertigen Videos als WAV, mono 48 kHz 16 Bit (daran messen P1 und P4)."""
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin", "-i", str(video), "-vn",
            "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(wav)]
    if video_rendern._lauf(args, 600, None, dict(os.environ)) != 0 or not Path(wav).is_file():
        raise video_rendern.RenderFehler("Der Ton des Videos liess sich nicht ausziehen.")


def _eingabe(datei: Path) -> tuple[dict, list[dict]]:
    """(Marke fuer szene_rendern, Szenen) aus der Eingabedatei; ProbeAbbruch, wenn sie nicht passt."""
    try:
        roh = json.loads(Path(datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ProbeAbbruch("Die Eingabedatei ist nicht lesbar.") from None
    szenen = roh.get("szenen") if isinstance(roh, dict) else None
    if not isinstance(szenen, list) or not szenen or not all(
            isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()
            and isinstance(s.get("bild"), dict) for s in szenen):
        raise ProbeAbbruch("Die Eingabedatei braucht Szenen mit Text und Bild.")
    if len(szenen) > 99:
        raise ProbeAbbruch("Die Probe baut hoechstens 99 Szenen.")
    marke = roh.get("marke") if isinstance(roh.get("marke"), dict) else {}
    schrift = str(marke.get("schrift") or "")
    return {"akzent": str(marke.get("akzent") or ""), "schrift_anzeige": schrift, "schrift_text": schrift}, szenen


def _ziel_pruefen(ziel: Path, eingaben: dict[str, Path | None]) -> None:
    """ProbeAbbruch, bevor irgendetwas geloescht wird: liegt eine Eingabe im Ziel (das Aufraeumen koennte sie
    treffen) oder ein Szenenordner, den keine Probe angelegt hat (ohne MARKIERUNG und nicht leer)."""
    wurzel = ziel.resolve()
    for schalter, pfad in eingaben.items():
        if pfad is not None and Path(pfad).resolve().is_relative_to(wurzel):
            raise ProbeAbbruch(f"--{schalter} liegt im Ziel; die Probe raeumt das Ziel auf und haelt darum vor dem "
                               "ersten Satz an.")
    if not ziel.is_dir():
        return
    for p in sorted(ziel.iterdir()):
        if p.is_dir() and _SZENE.fullmatch(p.name) and not (p / MARKIERUNG).is_file() and any(p.iterdir()):
            raise ProbeAbbruch(f"Im Ziel liegt der Ordner {p.name}, den keine Probe angelegt hat; die Probe loescht "
                               "ihn nicht und haelt vor dem ersten Satz an.")


def _aufraeumen(ziel: Path) -> None:
    """Nur die eigenen Dateien einer frueheren Probe (nach `_ziel_pruefen`): eine alte Szene zaehlte sonst in der
    Pruefung mit. Ein Szenenordner geht nur mit MARKIERUNG ganz weg, ein leerer nur als leerer Ordner."""
    if not ziel.is_dir():
        return
    for p in ziel.iterdir():
        if p.is_dir() and _SZENE.fullmatch(p.name):
            if (p / MARKIERUNG).is_file():
                shutil.rmtree(p)
            elif not any(p.iterdir()):
                p.rmdir()
        elif p.is_file() and p.name in EIGENE_DATEIEN:
            p.unlink()


def bauen(szenen_datei: Path, bilder: Path, ziel: Path, aufnahmen: Path | None = None, stimme: str = "",
          erkenner=None) -> dict:
    """Baut die Probe nach `ziel` und gibt das Ergebnis von `video_pruefgroessen.video_pruefen` zurueck (auch als
    `ziel/pruefung.json`). ProbeAbbruch vor dem ersten Satz (bezahlte Stimme eingestellt, Dienst nicht auf diesem
    Rechner oder antwortet nicht, Eingabe unbrauchbar, Eingabe im Ziel, fremder Szenenordner im Ziel); Fehler der
    Strecke (StimmeFehler, RenderFehler, ZusammenFehler) gehen durch. Ohne `erkenner` nimmt szene_sprechen seinen
    eigenen."""
    marke, szenen = _eingabe(Path(szenen_datei))
    if video_stimme.direkt_elevenlabs():
        raise ProbeAbbruch(SATZ_BEZAHLT)
    if aufnahmen is None and not dienst_lokal(video_stimme.DIENST):
        raise ProbeAbbruch(SATZ_ADRESSE)
    ziel = Path(ziel)
    _ziel_pruefen(ziel, {"aufnahmen": aufnahmen, "bilder": bilder, "szenen": szenen_datei})
    if aufnahmen is None:
        if not video_stimme.stimme_bereit(video_stimme.DIENST):
            raise ProbeAbbruch(SATZ_DIENST)
        senden = lokal_senden
    else:
        senden = aufnahmen_senden(Path(aufnahmen))
    _aufraeumen(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    vorher = os.environ.get("WERKBANK_BILD_WURZELN")
    os.environ["WERKBANK_BILD_WURZELN"] = f"{BILD_ORDNER}={Path(bilder).resolve()}"
    try:
        ordner, clips = [], []
        for nr, s in enumerate(szenen, 1):
            o = ziel / f"szene-{nr:02d}"
            o.mkdir(exist_ok=True)
            (o / MARKIERUNG).write_text("Szenenordner der Kurzform-Probe\n", encoding="utf-8")
            letzte = nr == len(szenen)
            gesprochen = video_stimme.szene_sprechen(
                s["text"], stimme, o, senden=senden, takt=True, erkenner=erkenner,
                endhalt_s=video_takt.ENDHALT_S if letzte else 0.0)
            szene = {"format": "hoch", "bild": s["bild"], "bild_ordner": {BILD_ORDNER}}
            video_rendern.szene_rendern(szene, gesprochen, marke, o, o / "clip.mp4")
            ordner.append(o)
            clips.append(o / "clip.mp4")
    finally:
        if vorher is None:
            os.environ.pop("WERKBANK_BILD_WURZELN", None)
        else:
            os.environ["WERKBANK_BILD_WURZELN"] = vorher
    video_zusammen.zusammenfuegen(clips, ziel / "video.mp4")
    ton_ausziehen(ziel / "video.mp4", ziel / "video.wav")
    ergebnis = video_pruefgroessen.video_pruefen(ziel / "video.wav", ordner)
    (ziel / "pruefung.json").write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    return ergebnis


def _zusammenfassung(ergebnis: dict, video: Path) -> str:
    """Je Pruefgroesse bestanden und schlechtester Wert (oder "nicht gemessen", wenn P3 oder P4 nichts zu messen
    hatten), dazu der Pfad des Videos; kein Text der Szenen."""
    zeilen = ["Pruefung bestanden." if ergebnis["bestanden"] else "Pruefung nicht bestanden."]
    for k, name in _NAMEN.items():
        e = ergebnis[k]
        if e.get("nicht_gemessen"):
            zeilen.append(f"{name}: bestanden, nicht gemessen (nichts zu messen)")
            continue
        wert = "kein Messwert" if e["schlechtester"] is None else f"{e['schlechtester']:.3f} s"
        zeilen.append(f"{name}: {'bestanden' if e['bestanden'] else 'durchgefallen'}, schlechtester Wert {wert}")
    zeilen.append(f"Video: {video}")
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    """0 bestanden, 1 Pruefung durchgefallen oder Bau gescheitert, 2 Abbruch vor dem Sprechen."""
    teiler = argparse.ArgumentParser(prog="python -m spaces.marketing.workers.kurzform_probe",
                                     description="Probe der Kurzform im Takt, ohne bezahlten Aufruf.")
    teiler.add_argument("--szenen", required=True, type=Path, help="Eingabedatei (JSON)")
    teiler.add_argument("--bilder", required=True, type=Path, help="Ordner der Bilder (probe/<name>)")
    teiler.add_argument("--ziel", required=True, type=Path, help="Ordner fuer Szenen, Video und Pruefung")
    teiler.add_argument("--aufnahmen", type=Path, help="vorhandene Aufnahmen statt des lokalen Sprech-Dienstes")
    teiler.add_argument("--stimme", default="", help="Stimmname fuer den lokalen Sprech-Dienst")
    a = teiler.parse_args(argv)
    try:
        ergebnis = bauen(a.szenen, a.bilder, a.ziel, a.aufnahmen, a.stimme)
    except ProbeAbbruch as abbruch:
        print(str(abbruch))
        return 2
    except (video_stimme.StimmeFehler, video_rendern.RenderFehler, video_zusammen.ZusammenFehler) as fehler:
        print(f"Der Bau ist gescheitert: {fehler.grund}")
        return 1
    except (OSError, ValueError) as fehler:
        print(f"Der Bau ist gescheitert ({type(fehler).__name__}).")
        return 1
    print(_zusammenfassung(ergebnis, a.ziel / "video.mp4"))
    return 0 if ergebnis["bestanden"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

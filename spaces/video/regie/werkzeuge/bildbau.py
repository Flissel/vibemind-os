"""Bilder und Clips des Bildfilms: die Ebenen der Einblendungen, die Quellenkarte und der Aufdruck mit Pillow, dazu die
Argumente fuer ffmpeg.

Gestartet wird hier nichts, das tut ``bauteile``. Die Ausgabe hat das Einheitsformat von
``video_rendern.normal_argumente``, damit sich die Clips ohne Neukodierung verbinden lassen."""

from __future__ import annotations

import os
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from spaces.marketing.workers.video_rendern import FPS

from .bildfilm import Auftritt

BREITE, HOEHE = 1920, 1080
ZOOM_ENDE = 1.05
BLENDE_S = 0.35                             # Anfang und Ende einer Szene und der Karte
EIN_S = 0.6                                 # so lange blendet eine Einblendung ein oder kommt eine Stufe hinzu
AUS_S = 0.4
RAND = 90
SCHRIFT_UMGEBUNG = "VIDEO_REGIE_SCHRIFT"
AUFDRUCK = "Entwurf · fachlich nicht geprüft"
KARTE_S = 5.0

TEXT = (240, 244, 250)
AKZENT = (255, 176, 92)
SCHWARZ = (0, 0, 0)
VOLL, BLASS = 255, 70

SCHRIFT_SCHRITT = 4
SCHRIFT_NOT = 8                             # nur was selbst so nicht passt, wird gekuerzt
VERLAUF_ANTEIL, VERLAUF_DECKKRAFT = 0.45, 200
TITEL_UNTEN, TITEL_ZEILEN, UNTERZEILE_ZEILEN = 880, 3, 2
TRENNER = "   ·   "
TAFEL_X, PUNKT_X = 150, 195                 # Ueberschrift und Punktzeichen, Text der Punkte
PUNKTE_AB, PUNKT_ABSTAND = 400, 78
ZEILEN_LUFT = 14
KARTE_KOPF, KARTE_AB, KARTE_BIS = 330, 450, 990     # Ueberschrift, erster Eintrag, Ende ueber dem Aufdruck
KARTE_SCHRIFT, KARTE_ZEILE, KARTE_LUFT = 36, 46, 18
# Der Aufdruck muss auf jedem Bild auf einen Blick lesbar sein: volle Schrift auf einer Platte, die auch Weiss
# dunkel macht. Er bleibt unter 1010, wo Folien und Einblendungen enden.
AUFDRUCK_SCHRIFT, AUFDRUCK_PLATTE = 34, 200
AUFDRUCK_LINKS, AUFDRUCK_UNTEN = 60, HOEHE - 24
AUFDRUCK_LUFT = (14, 9)                     # Platte neben und ueber der Schrift

# Ein JPEG traegt den vollen Farbbereich und die Matrix von SD; ein Clip in HD erwartet beides anders.
_FARBEN = "out_color_matrix=bt709:out_range=tv"
_AUSGABE = ["-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2"]
_SCHNELLSTART = ["-movflags", "+faststart"]

Schrift = ImageFont.FreeTypeFont


@dataclass(frozen=True)
class Ebene:
    """Ein durchsichtiges Bild in voller Groesse und wann es zu sehen ist, in Sekunden der Szene."""

    datei: Path
    start_s: float
    ende_s: float


# --- Schrift -------------------------------------------------------------------------------------------------------


def _schrift(groesse: int, *, halbfett: bool = False) -> Schrift:
    """Im Repository liegt keine Schrift: erst die des Betreibers, dann Segoe UI, dann DejaVu Sans, zuletzt die von
    Pillow."""
    namen = ("seguisb.ttf", "DejaVuSans-Bold.ttf") if halbfett else ("segoeui.ttf", "DejaVuSans.ttf")
    for name in (os.environ.get(SCHRIFT_UMGEBUNG, "").strip(), *namen):
        if name:
            try:
                return ImageFont.truetype(name, groesse)
            except OSError:
                continue
    return ImageFont.load_default(size=groesse)


def _breite(text: str, schrift: Schrift) -> float:
    """Bis zum letzten Bildpunkt; ein Zeichen darf breiter sein als sein Vorschub."""
    return max(schrift.getlength(text), schrift.getbbox(text)[2])


def _zeilenhoehe(schrift: Schrift) -> int:
    return sum(schrift.getmetrics())


def _umbrechen(text: str, schrift: Schrift, platz: float) -> list[str]:
    """Am Wort; ein Wort, das allein nicht in die Zeile passt, mitten darin."""
    zeilen: list[str] = []
    for wort in text.split():
        if zeilen and _breite(f"{zeilen[-1]} {wort}", schrift) <= platz:
            zeilen[-1] += f" {wort}"
            continue
        while len(wort) > 1 and _breite(wort, schrift) > platz:
            laenge = max(1, bisect_left(range(1, len(wort)), True, key=lambda n: _breite(wort[:n], schrift) > platz))
            zeilen.append(wort[:laenge])
            wort = wort[laenge:]
        zeilen.append(wort)
    return zeilen


def _einpassen(text: str, groessen: tuple[int, int], platz: float, zeilen_max: int, *,
               halbfett: bool = False) -> tuple[Schrift, list[str]]:
    """Schrift und Zeilen fuer ``text``: in einer Zeile kleiner werdend von der ersten bis zur zweiten der
    ``groessen``, dann umbrochen, und wenn es so zu viele Zeilen sind, noch kleiner."""
    text = " ".join(text.split())
    groesste, kleinste = groessen
    for groesse in range(groesste, kleinste - 1, -SCHRIFT_SCHRITT):
        schrift = _schrift(groesse, halbfett=halbfett)
        if _breite(text, schrift) <= platz:
            return schrift, [text]
    for groesse in range(kleinste, SCHRIFT_NOT - 1, -SCHRIFT_SCHRITT):
        schrift = _schrift(groesse, halbfett=halbfett)
        zeilen = _umbrechen(text, schrift, platz)
        if len(zeilen) <= zeilen_max and all(_breite(zeile, schrift) <= platz for zeile in zeilen):
            break
    return schrift, zeilen[:zeilen_max]


# --- Zeichnen ------------------------------------------------------------------------------------------------------


def _auflegen(bild: Image.Image, maske: Image.Image, farbe: tuple[int, int, int]) -> None:
    """``farbe`` in der Deckkraft der ``maske`` ueber ``bild``. Direkt gezeichnet ersetzte blasse Schrift die Deckkraft
    darunter und stanzte Loecher in den Verlauf."""
    flaeche = Image.new("RGBA", bild.size, (*farbe, 0))
    flaeche.putalpha(maske)
    bild.alpha_composite(flaeche)


def _schreiben(bild: Image.Image, ort: tuple[float, float], text: str, schrift: Schrift, *, deckkraft: int = VOLL,
               anker: str = "la") -> None:
    maske = Image.new("L", bild.size, 0)
    ImageDraw.Draw(maske).text(ort, text, fill=deckkraft, font=schrift, anchor=anker)
    _auflegen(bild, maske, TEXT)


def _punktzeichen(bild: Image.Image, mitte: tuple[float, float]) -> None:
    """Gross gezeichnet und verkleinert, sonst hat der Kreis Treppen."""
    kreis = Image.new("L", (144, 144), 0)
    ImageDraw.Draw(kreis).ellipse((0, 0, 143, 143), fill=VOLL)
    maske = Image.new("L", bild.size, 0)
    maske.paste(kreis.resize((18, 18), Image.Resampling.LANCZOS), (round(mitte[0]) - 9, round(mitte[1]) - 9))
    _auflegen(bild, maske, AKZENT)


def _verlauf() -> Image.Image:
    """Unten dunkel, damit helle Schrift auf jedem Bild steht; oben bleibt es, wie es ist."""
    ab = round(HOEHE * (1 - VERLAUF_ANTEIL))
    spalte = Image.new("L", (1, HOEHE), 0)
    for y in range(ab, HOEHE):
        spalte.putpixel((0, y), round(VERLAUF_DECKKRAFT * (y - ab) / (HOEHE - 1 - ab)))
    bild = Image.new("RGBA", (BREITE, HOEHE), (*SCHWARZ, 0))
    bild.putalpha(spalte.resize((BREITE, HOEHE), Image.Resampling.NEAREST))
    return bild


def _titel(einblendung: Mapping[str, Any]) -> Image.Image:
    """Der Titel waechst nach oben, die Unterzeile nach unten: Beide bleiben weg vom Aufdruck unten links."""
    bild, platz = _verlauf(), BREITE - 2 * RAND
    schrift, zeilen = _einpassen(einblendung["titel"], (72, 44), platz, TITEL_ZEILEN, halbfett=True)
    for davor, zeile in enumerate(reversed(zeilen)):
        _schreiben(bild, (RAND, TITEL_UNTEN - davor * _zeilenhoehe(schrift)), zeile, schrift, anker="ld")
    if einblendung.get("unterzeile"):
        schrift, zeilen = _einpassen(einblendung["unterzeile"], (32, 32), platz, UNTERZEILE_ZEILEN)
        for nr, zeile in enumerate(zeilen):
            _schreiben(bild, (RAND, TITEL_UNTEN + ZEILEN_LUFT + nr * _zeilenhoehe(schrift)), zeile, schrift)
    return bild


def _reihe_setzen(woerter: Sequence[str]) -> tuple[Schrift, list[list[str]]]:
    """Alle Eintraege in eine Zeile; passen sie auch in kleiner Schrift nicht, umbrochen am Trenner. Ein Eintrag wird
    nie geteilt, er wird als Ganzes hell."""
    platz = BREITE - 2 * RAND
    for groesse in range(50, SCHRIFT_NOT - 1, -SCHRIFT_SCHRITT):
        schrift = _schrift(groesse)
        if _breite(TRENNER.join(woerter), schrift) <= platz:
            return schrift, [list(woerter)]
        if groesse <= 34 and all(_breite(wort, schrift) <= platz for wort in woerter):
            break
    zeilen: list[list[str]] = []
    for wort in woerter:
        if zeilen and _breite(TRENNER.join([*zeilen[-1], wort]), schrift) <= platz:
            zeilen[-1].append(wort)
        else:
            zeilen.append([wort])
    return schrift, zeilen


def _wortreihe(einblendung: Mapping[str, Any], hell: int) -> Image.Image:
    """Die ersten ``hell`` Woerter leuchten, die anderen stehen blass schon da: So verrutscht beim Wechsel nichts."""
    bild = _verlauf()
    schrift, zeilen = _reihe_setzen([" ".join(wort.split()) for wort in einblendung["woerter"]])
    nr = 0
    for davor, zeile in zip(range(len(zeilen) - 1, -1, -1), zeilen):
        x = (BREITE - schrift.getlength(TRENNER.join(zeile))) / 2
        y = HOEHE - 170 - davor * (_zeilenhoehe(schrift) + ZEILEN_LUFT)
        for stelle, wort in enumerate(zeile):
            if stelle:
                _schreiben(bild, (x, y), TRENNER, schrift, deckkraft=BLASS, anker="ls")
                x += schrift.getlength(TRENNER)
            _schreiben(bild, (x, y), wort, schrift, deckkraft=VOLL if nr < hell else BLASS, anker="ls")
            x += schrift.getlength(wort)
            nr += 1
    return bild


def _tafelgrund(quelle: Path) -> Image.Image:
    with Image.open(quelle) as offen:
        bild = ImageOps.fit(offen.convert("RGB"), (BREITE, HOEHE), Image.Resampling.LANCZOS)
    return ImageEnhance.Brightness(bild.filter(ImageFilter.GaussianBlur(14))).enhance(0.38).convert("RGBA")


def _tafel(einblendung: Mapping[str, Any], punkte: int, grund: Image.Image) -> Image.Image:
    """Ueberschrift und die ersten ``punkte`` Punkte. Ein umbrochener Punkt schiebt die folgenden nach unten."""
    bild = grund.copy()
    schrift, zeilen = _einpassen(einblendung["ueberschrift"], (68, 44), BREITE - RAND - TAFEL_X, 2, halbfett=True)
    for nr, zeile in enumerate(zeilen):
        _schreiben(bild, (TAFEL_X, 230 + nr * _zeilenhoehe(schrift)), zeile, schrift)
    y = PUNKTE_AB
    for punkt in einblendung["punkte"][:punkte]:
        schrift, zeilen = _einpassen(punkt, (42, 34), BREITE - RAND - PUNKT_X, 3)
        hoehe = _zeilenhoehe(schrift)
        grundlinie = y + schrift.getmetrics()[0]
        _punktzeichen(bild, (TAFEL_X + 9, grundlinie - schrift.size / 4))     # auf halber Hoehe der Kleinbuchstaben
        for nr, zeile in enumerate(zeilen):
            _schreiben(bild, (PUNKT_X, y + nr * hoehe), zeile, schrift)
        y += PUNKT_ABSTAND + (len(zeilen) - 1) * hoehe
    return bild


def ebenen(plan: Mapping[str, Any], bild: Path, auftritte: Sequence[Auftritt], ordner: Path) -> list[Ebene]:
    """Je Auftritt ein PNG mit Deckkraft in ``ordner``; ``plan`` ist geprueft, ``bild`` das Bild der Szene."""
    if not auftritte:
        return []
    einblendung = plan["einblendung"]
    grund = _tafelgrund(bild) if einblendung["art"] == "tafel" else None
    ordner.mkdir(parents=True, exist_ok=True)
    fertig = []
    for nr, auftritt in enumerate(auftritte):
        if grund is not None:
            gezeichnet = _tafel(einblendung, auftritt.stufe, grund)
        elif einblendung["art"] == "wortreihe":
            gezeichnet = _wortreihe(einblendung, auftritt.stufe)
        else:
            gezeichnet = _titel(einblendung)
        datei = ordner / f"ebene-{nr}.png"
        gezeichnet.save(datei, compress_level=1)
        fertig.append(Ebene(datei, auftritt.start_s, auftritt.ende_s))
    return fertig


def aufdruck_bild(ziel: Path) -> Path:
    """Der Aufdruck auf einem sonst durchsichtigen Bild in voller Groesse."""
    bild = Image.new("RGBA", (BREITE, HOEHE), (*SCHWARZ, 0))
    schrift = _schrift(AUFDRUCK_SCHRIFT, halbfett=True)
    links, oben, rechts, unten = schrift.getbbox(AUFDRUCK)
    x, y = AUFDRUCK_LINKS - links, AUFDRUCK_UNTEN - unten
    seitlich, hoch = AUFDRUCK_LUFT
    maske = Image.new("L", bild.size, 0)
    ImageDraw.Draw(maske).rounded_rectangle((x + links - seitlich, y + oben - hoch, x + rechts + seitlich,
                                             y + unten + hoch), 8, fill=AUFDRUCK_PLATTE)
    _auflegen(bild, maske, SCHWARZ)
    maske = Image.new("L", bild.size, 0)
    ImageDraw.Draw(maske).text((x, y), AUFDRUCK, fill=VOLL, font=schrift)
    _auflegen(bild, maske, (255, 255, 255))
    bild.save(ziel)
    return ziel


def karten_umbruch(text: str) -> list[str]:
    """``text`` in den Zeilen, die er auf der Quellenkarte braucht."""
    return _umbrechen(text, _schrift(KARTE_SCHRIFT), BREITE - RAND - TAFEL_X)


def karte_bild(eintraege: Sequence[str], ziel: Path) -> Path:
    """Die Quellenkarte. Was darin steht und wo ein Eintrag umbricht (``\\n``), entscheidet der Aufrufer. Reicht der
    Platz nach unten nicht, faengt alles weiter oben an: Sechs Eintraege zu zwei Zeilen passen."""
    bild = Image.new("RGBA", (BREITE, HOEHE), (*SCHWARZ, 255))
    zeilen = [eintrag.split("\n") for eintrag in eintraege]
    hoehe = sum(len(eintrag) * KARTE_ZEILE + KARTE_LUFT for eintrag in zeilen) - KARTE_LUFT
    hoeher = max(0, KARTE_AB + hoehe - KARTE_BIS)
    _schreiben(bild, (TAFEL_X, KARTE_KOPF - hoeher), "Quellen", _schrift(60, halbfett=True))
    y = KARTE_AB - hoeher
    for eintrag in zeilen:
        for zeile in eintrag:
            schrift, passend = _einpassen(zeile, (KARTE_SCHRIFT, 28), BREITE - RAND - TAFEL_X, 1)
            _schreiben(bild, (TAFEL_X, y), "".join(passend), schrift)
            y += KARTE_ZEILE
        y += KARTE_LUFT
    bild.convert("RGB").save(ziel)
    return ziel


# --- ffmpeg --------------------------------------------------------------------------------------------------------


def _blenden(dauer_s: float) -> str:
    return (f"fade=t=in:st=0:d={BLENDE_S:.3f},fade=t=out:st={max(0.0, dauer_s - BLENDE_S):.3f}:d={BLENDE_S:.3f},"
            "setsar=1")


def _folgen(ebenen: Sequence[Ebene]) -> list[list[Ebene]]:
    """Ebenen, die lueckenlos aneinander anschliessen, zusammen."""
    folgen: list[list[Ebene]] = []
    for ebene in ebenen:
        if folgen and abs(folgen[-1][-1].ende_s - ebene.start_s) < 1 / FPS:
            folgen[-1].append(ebene)
        else:
            folgen.append([ebene])
    return folgen


def _folge_filter(folge: Sequence[Ebene], erster: int, dauer_s: float) -> tuple[list[str], list[str]]:
    """Eingaenge und Filter fuer eine Folge, deren erste Ebene Eingang ``erster`` ist; das Ergebnis heisst
    ``[folge<erster>]``.

    Die Stufen gehen in einem Strom ineinander ueber: ``xfade`` mischt Farbe und Deckkraft, darum bleibt gleich, was
    zwei Stufen beide zeigen. Blendete jede fuer sich aus und ein, ginge bei jedem Wort die ganze Zeile kurz weg. Ein-
    und ausgeblendet wird nur die Folge als Ganzes."""
    start_s, ende_s = folge[0].start_s, folge[-1].ende_s
    laengen = [ebene.ende_s - ebene.start_s for ebene in folge]
    geht_vorher = ende_s < dauer_s - 1 / FPS
    # Die letzte Stufe kommt und geht: fuer beides hat sie je die Haelfte.
    zeit = [*laengen[:-1], laengen[-1] / 2 if geht_vorher else laengen[-1]]
    wechsel = [min(EIN_S, laengen[nr - 1], zeit[nr]) for nr in range(1, len(folge))]
    eingaenge, filter_ = [], []
    for nr, (ebene, laenge, danach) in enumerate(zip(folge, laengen, [*wechsel, 0.0], strict=True)):
        # Ein paar Bilder mehr, als zu sehen sind: Endet ein Strom vor dem Wechsel, faellt der aus.
        eingaenge += ["-loop", "1", "-framerate", str(FPS), "-t", f"{laenge + danach + 0.2:.3f}", "-i",
                      str(ebene.datei)]
        filter_.append(f"[{erster + nr}:v]format=gbrap[e{erster + nr}]")
    strom = f"e{erster}"
    for nr, blende_s in enumerate(wechsel, 1):
        filter_.append(f"[{strom}][e{erster + nr}]xfade=transition=fade:duration={blende_s:.3f}"
                       f":offset={folge[nr].start_s - start_s:.3f}[w{erster + nr}]")
        strom = f"w{erster + nr}"
    kette = (f"[{strom}]setpts=PTS+{start_s:.3f}/TB,format=rgba,"
             f"fade=t=in:st={start_s:.3f}:d={min(EIN_S, zeit[0]):.3f}:alpha=1")
    if geht_vorher:
        aus_s = min(AUS_S, zeit[-1])
        kette += f",fade=t=out:st={ende_s - aus_s:.3f}:d={aus_s:.3f}:alpha=1"
    filter_.append(f"{kette},scale={_FARBEN},format=yuva420p[folge{erster}]")
    return eingaenge, filter_


def szene_argumente(bild: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> list[str]:
    """Das Bild mit leichtem Zoom, darueber die Ebenen, dazu der Ton; ist er kuerzer als ``dauer_s``, folgt Stille.

    Vor dem Zoom wird das Bild vergroessert und bekommt die volle Farbaufloesung: ``zoompan`` schneidet nur an ganzen
    Farbpunkten, und bei halber Aufloesung spraenge der Ausschnitt sichtbar."""
    bilder = round(dauer_s * FPS)
    return _szene(bild, f"scale={2 * BREITE}:{2 * HOEHE}:flags=lanczos:{_FARBEN},format=yuv444p,"
                        f"zoompan=z='1+{ZOOM_ENDE - 1:.2f}*on/{bilder}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                        f":d={bilder}:s={BREITE}x{HOEHE}:fps={FPS},format=yuv420p", ebenen, ton, dauer_s, ziel)


def paarszene_argumente(clip: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> list[str]:
    """Wie ``szene_argumente`` mit dem gerechneten Clip eines Bildpaars, der seinen Zoom schon hat. Es werden genauso
    viele Bilder; ist der Clip kuerzer, steht sein letztes."""
    return _szene(clip, f"tpad=stop=-1:stop_mode=clone,trim=end_frame={round(dauer_s * FPS)},format=yuv420p",
                  ebenen, ton, dauer_s, ziel)


def _szene(quelle: Path, kopf: str, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> list[str]:
    """Die Argumente einer Szene; ``kopf`` macht aus ``quelle`` das bewegte Bild unter den Ebenen."""
    eingaenge = ["-i", str(quelle)]
    filter_ = [f"[0:v]{kopf}[szene]"]
    strom, naechster = "szene", 1
    for folge in _folgen(ebenen):
        dazu, ketten = _folge_filter(folge, naechster, dauer_s)
        eingaenge += dazu
        filter_ += [*ketten, f"[{strom}][folge{naechster}]overlay=0:0"
                             f":enable='between(t,{folge[0].start_s:.3f},{folge[-1].ende_s:.3f})'[film{naechster}]"]
        strom = f"film{naechster}"
        naechster += len(folge)
    filter_ += [f"[{strom}]{_blenden(dauer_s)}[bild]", f"[{naechster}:a:0]apad[ton]"]
    return ["ffmpeg", "-y", "-loglevel", "error", *eingaenge, "-i", str(ton), "-filter_complex", ";".join(filter_),
            "-map", "[bild]", "-map", "[ton]", "-t", f"{dauer_s:.3f}", *_AUSGABE, *_SCHNELLSTART, str(ziel)]


def karte_argumente(bild: Path, ziel: Path) -> list[str]:
    """Die Quellenkarte als Clip mit stiller Tonspur."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(bild),
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex", f"[0:v]scale={_FARBEN},format=yuv420p,{_blenden(KARTE_S)}[bild]",
            "-map", "[bild]", "-map", "1:a:0", "-t", f"{KARTE_S:.3f}", *_AUSGABE, *_SCHNELLSTART, str(ziel)]


def abschluss_argumente(film: Path, karte: Path, aufdruck: Path, ziel: Path) -> list[str]:
    """Die Karte hinter den Film und der Aufdruck ueber beides, in einem Durchgang: Ohne ihn gibt es so nur ``film``
    selbst, den der Aufrufer danach wegraeumt, und keine zweite Datei."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-i", str(film), "-i", str(karte), "-i", str(aufdruck),
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[beide];[beide][2:v]overlay=0:0,setsar=1[bild];"
                               "[0:a][1:a]concat=n=2:v=0:a=1[ton]",
            "-map", "[bild]", "-map", "[ton]", *_AUSGABE, "-b:a", "192k", *_SCHNELLSTART, str(ziel)]

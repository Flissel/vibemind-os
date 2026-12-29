"""Bilder und Clips fuer die Einschuebe beschaffen: bezahlt bis zur Obergrenze, sonst am PC, sonst bleibt die Folie.

Das macht das Programm vor dem Bauen, nie der Agent; der Aufrufer haelt dabei die Bausperre. Alles liegt in ``medien/``
im Ordner des Laufs, verwendet wird nur, was die Sichtpruefung bestanden hat. Beim Beschaffen haelt ein Medium, das es
nicht gibt, den Lauf nie an; ob ueberhaupt eines zu haben ist, prueft vorher ``ablauf``.

``bestellbuch.json`` haelt unter ``bestellungen`` jeden Versuch, auch die am PC (Preis 0), mit einem Zustand:

- ``bestellt``: eingetragen, das Ergebnis steht aus. So steht jeder bezahlte Auftrag da, bevor er abgeht; stirbt das
  Programm danach, wird nur noch nach ihm gesucht und nie noch einmal bestellt. Kommt die Datei unlesbar an, bleibt er
  so und wird neu geladen; ``ladeversuche`` zaehlt die Durchgaenge, in denen das geschah, nach ``LADEVERSUCHE_MAX``
  gilt er als ``durchgefallen``.
- ``bestanden``, ``durchgefallen``: geprueft. ``gescheitert``: Der Bilddienst konnte ihn nicht erfuellen.
- ``nicht_bestellt``: ging sicher nicht ab. Nur dieser zaehlt weder als Versuch noch als ausgegeben.

Bestandenes traegt die ``pruefsumme`` seiner Datei: Fehlt sie oder ist sie beschaedigt, wird sie neu geladen oder neu
erzeugt. Bezahltes traegt dann ``war_bestanden`` und wird nie nachgekauft. ``hinweise`` nennt je Motiv, warum es zuletzt
nicht weiterging. Ein Bild hat ``VERSUCHE_MAX`` Versuche, ein Clip einen. Ein Bild haengt nur am Motiv: Ein Clip mit
anderer Bewegung oder ein Bild statt des Clips nimmt das vorhandene (``gehoert_zu``).

Ein Bildfilm zeigt Bilder aus dem Bestand des Betreibers. Sie stehen im selben Buch, je Name ein Eintrag mit dem Weg
``bestand`` und Preis 0 (``bestand_eintragen``). Beschafft wird so ein Bild nie, und fuer die Einschuebe eines
Folienfilms zaehlt es nicht: Sein Schluessel haengt am Namen, nicht an einem Motiv.

Ein stummer Lauf und alle seine Vertonungen sind Fassungen eines Films. Jede hat ihr Buch, aber Obergrenze und bezahlte
Versuche gelten fuer den Film: Vor dem Bezahlen zaehlt ein Lauf die Buecher aller Fassungen, denselben Auftrag einmal,
und uebernimmt, was eine andere schon hat. Zu welchem Film ein Buch gehoert, sagt sein Feld ``film``, die Kennung des
stummen Laufs; nur aeltere Buecher haben es nicht. Buecher aendert nur, wer die Bausperre haelt; sie gilt fuer alle
Laeufe.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import math
import os
import random
import re
import shutil
import tempfile
import time
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from PIL import Image, ImageDraw

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.bildpruefung import BILD_BREITE, BILD_HOEHE

from . import bestand, mischung, sichtpruefung
from .lauf import (_KENNUNG, BAUEN, FERTIG, PRUEFUNG, VERTONT_VON, ZUSAMMENFUEGEN, Lauf, LaufFehler,
                   _bei_zugriff_wiederholen)
from .sichtpruefung import Augen, PruefungFehlt

T = TypeVar("T")

MEDIEN_ORDNER, BUCH_DATEI = "medien", "medien/bestellbuch.json"
BUCH_VERSION = 1
VERSUCHE_MAX = 2
VERSUCHE = {"bild": VERSUCHE_MAX, "clip": 1}
LADEVERSUCHE_MAX = 3                # so oft wird je Durchgang geladen, und so viele Durchgaenge zaehlen

BESTELLT, BESTANDEN, DURCHGEFALLEN = "bestellt", "bestanden", "durchgefallen"
GESCHEITERT, NICHT_BESTELLT = "gescheitert", "nicht_bestellt"
ZUSTAENDE = (BESTELLT, BESTANDEN, DURCHGEFALLEN, GESCHEITERT, NICHT_BESTELLT)
BESTAND = "bestand"
WEGE = ("bezahlt", "lokal", "muster", BESTAND)

BILD_MODELL = "nano_banana_2"
NAME_IN_DER_LISTE = {BILD_MODELL: "nano_banana_pro"}    # so fuehrt die Auftragsliste die Bilder (gemessen 24.12.2026)
BILD_ZEITLIMIT_S = 300
CLIP_S = 5
LOKAL_BREITE, LOKAL_HOEHE = 1536, 864
LOKAL_FEHLER_MAX = 2                # nach so vielen Fehlern in Folge bleibt der PC fuer diesen Durchgang aus
BYTES_MAX = {"bild": 40 * 1024 ** 2, "clip": 200 * 1024 ** 2}
TAKT_S = 15
CLIP_WARTEN_S = 25 * 60             # ab der Bestellung
SUCHEN_S = 120                      # so lange wird auf ein Bild oder nach einer verlorenen Auftragsnummer gesehen
UHR_SPIEL = timedelta(seconds=60)   # so weit darf die Uhr dieses Rechners der des Bilddienstes vorgehen
LADEN_ZEITLIMIT_S = 60              # je Lesevorgang
LADEN_FRIST_S = 300                 # fuer die ganze Datei
LADEN_STUECK = 64 * 1024

_DATEI = re.compile(rf"{MEDIEN_ORDNER}/[\w-]+\.(jpg|mp4)")

BILD_STIL = ("Candid documentary photograph, natural daylight, true-to-life neutral colours, 35mm lens, shallow depth "
             "of field, calm uncluttered composition with quiet space in the lower third. Any screen in view is "
             "switched off or turned away from the camera. No text, no letters, no numbers, no logos, no watermark.")
CLIP_STIL = "Natural calm movement, realistic, steady camera, no text appears."
# Beim Bilddienst laesst sich ein Auftrag nur nach dem Text suchen: Jeder Auftrag im Buch braucht einen eigenen
ZUSATZ = " Slightly different framing."

SATZ_PC_AUS = "Die Bilderzeugung am PC läuft nicht."
SATZ_PC_FEHLER = "Die Bilderzeugung am PC ist fehlgeschlagen."
SATZ_REST = "Der Rest der Obergrenze reicht dafür nicht."
SATZ_BUCH = ("Das Bestellbuch des Laufs ist nicht lesbar. Schließ Programme, die es offen halten, oder stell "
             "bestellbuch.json in seinem Ordner medien aus einer Sicherung wieder her, dann versuch es noch einmal. "
             "Lösch die Datei nicht, nur sie weiß, was schon bezahlt ist. Geht beides nicht, leg einen neuen Lauf an.")
SATZ_ABLAGE = ("Ein Bild oder Clip des Laufs ließ sich nicht ablegen. Sorg für freien Platz auf der Platte und "
               "Schreibrechte im Ordner medien des Laufs, dann versuch es noch einmal.")
SATZ_GESPERRT = "Bezahlt wurde dafür nichts."
SATZ_FASSUNG = ("Das Bestellbuch des Laufs {kennung} ist nicht lesbar, einer anderen Fassung dieses Films. Darum wird "
                "nichts bezahlt. Schließ Programme, die es offen halten, oder stell es aus einer Sicherung wieder her, "
                "dann starte noch einmal. Lösch es nicht. Nur wenn es keine Sicherung gibt: Leg den Ordner dieser "
                "Fassung beiseite, an einen anderen Ort als die Läufe; ihre Ausgaben zählen dann nicht mehr mit.")
SATZ_UNKLAR = ("Ob der Lauf {kennung} zu diesem Film gehört, ist nicht zu erkennen: Bestellbuch, Stand und Auftrag "
               "geben es nicht her. Darum wird nichts bezahlt. Gehört er nicht dazu, verschieb seinen Ordner an einen "
               "anderen Ort, sonst stell sein Bestellbuch wieder her; dann starte noch einmal.")
SATZ_ORDNER = ("Die Ordner der anderen Läufe sind nicht lesbar, darum wird nichts bezahlt. Sorg für Leserechte im "
               "Ordner mit allen Läufen, dann starte noch einmal.")
SATZ_PREIS = "Der Bilddienst nannte keinen brauchbaren Preis."
SATZ_NICHT_BESTELLT = "Der Bilddienst nahm die Bestellung nicht an."
SATZ_OFFEN = "Beim Bilddienst ist noch eine Bestellung offen."
SATZ_GESCHEITERT = "Der Bilddienst konnte den Auftrag nicht erfüllen."
SATZ_WEG = "Die Datei ist nicht mehr da."
SATZ_NOCH_NICHT = "Dafür wurde noch nichts beschafft."
SATZ_NUR_BEZAHLT = "Clips gibt es nur bezahlt."
SATZ_ZU_VIELE = f"Im Video gibt es höchstens {mischung.CLIPS_MAX} Clips."
SATZ_BESTAND_NAME = "Ein Bild des Bestands hat keinen gültigen Namen."


# --- Quellen -------------------------------------------------------------------------------------------------------


@dataclass
class Quellen:
    """Alles, was nach aussen wirkt; Tests setzen Attrappen ein.

    ``bild_bestellen`` und ``clip_bestellen`` kosten Credits: ``HfFehler`` heisst sicher nicht bestellt, ``HfUnklar``
    und jede andere Ausnahme heisst offen."""

    augen: Augen
    bild_preis: Callable[[str], float]
    bild_bestellen: Callable[[str], tuple[str | None, str | None]]      # Nummer und Adresse
    clip_preis: Callable[[str, Path], float]
    clip_bestellen: Callable[[str, Path], str]
    nummer_suchen: Callable[[str, str, str], str | None]                # Text, seit (UTC), Modell
    stand: Callable[[str], dict]
    laden: Callable[[str, int], bytes]                                  # Adresse, hoechstens so viele Bytes und eines
    lokal_laeuft: Callable[[], bool]
    lokal_bild: Callable[[str, int], bytes]
    lokal_freigeben: Callable[[], None]
    muster_bild: Callable[[int], bytes]
    muster_clip: Callable[[Path], None]
    schlafen: Callable[[float], None]
    jetzt: Callable[[], datetime]                                       # mit Zeitzone UTC

    @classmethod
    def echt(cls) -> Quellen:
        return cls(augen=Augen.echt(), bild_preis=_bild_preis, bild_bestellen=_bild_bestellen,
                   clip_preis=lambda prompt, bild: hf.preis(prompt, bild, None, CLIP_S),
                   clip_bestellen=lambda prompt, bild: hf.bestellen(prompt, bild, None, CLIP_S),
                   nummer_suchen=lambda prompt, seit, modell: hf.nummer_suchen(
                       prompt, seit, NAME_IN_DER_LISTE.get(modell, modell)),
                   stand=hf.stand, laden=_laden, lokal_laeuft=bild_comfy.laeuft,
                   lokal_bild=lambda prompt, seed: bild_comfy.erzeugen(prompt, LOKAL_BREITE, LOKAL_HOEHE, seed),
                   lokal_freigeben=bild_comfy.freigeben, muster_bild=_muster_bild, muster_clip=_muster_clip,
                   schlafen=time.sleep, jetzt=lambda: datetime.now(UTC))


def _bild_argumente(befehl: str, prompt: str, *schalter: str) -> list[str]:
    return ["generate", befehl, BILD_MODELL, f"--prompt={prompt}", "--aspect_ratio", hf.FORMAT, *schalter, "--json"]


def _bild_preis(prompt: str) -> float:
    code, text = hf._lauf(_bild_argumente("cost", prompt), hf.ZEIT_KURZ_S)
    daten = hf._json(text)
    if code != 0 or not isinstance(daten, dict):
        raise hf.HfFehler(SATZ_PREIS)
    return daten.get("credits")         # ob das ein Preis ist, prueft ``_Beschaffung._bezahlbar``


def _bild_bestellen(prompt: str) -> tuple[str | None, str | None]:
    """KOSTET CREDITS. Wie ``hf.bestellen``, wartet aber auf das Bild. Laeuft das Programm einmal, ist jeder Fehler
    ``HfUnklar``: Der Auftrag kann angekommen sein."""
    hf.programm()
    try:
        _, text = hf._lauf(_bild_argumente("create", prompt, "--wait"), BILD_ZEITLIMIT_S)
    except hf.HfFehler as fehler:
        raise hf.HfUnklar(fehler.grund) from None
    daten = hf._json(text)
    nummer = hf._nummer_finden(daten)
    if isinstance(daten, list) and daten:
        daten = daten[0]
    url = daten.get("result_url") if isinstance(daten, dict) else None
    if nummer is None and not url:
        raise hf.HfUnklar("Der Bilddienst gab nach dem Bestellen keine Auftragsnummer zurück.")
    return nummer, url if isinstance(url, str) and url else None


def _nur_https(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise ValueError("Geladen wird nur über https.")


class _NurHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        _nur_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _laden(url: str, grenze: int) -> bytes:
    """Hoechstens ein Byte mehr als ``grenze``; daran sieht der Aufrufer, dass die Datei zu gross ist. Kommt sie nicht
    ganz oder nicht rechtzeitig an, ist das ein Fehler: Ein abgebrochener Download saehe sonst aus wie ein kaputtes
    Bild."""
    _nur_https(url)
    anfrage = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})    # sonst lehnt der Speicher ab
    frist, inhalt = time.monotonic() + LADEN_FRIST_S, bytearray()
    with urllib.request.build_opener(_NurHttps).open(anfrage, timeout=LADEN_ZEITLIMIT_S) as antwort:
        laenge = antwort.length             # aus Content-Length; ``None`` ohne, dann meldet nur Chunked ein Abreissen
        while len(inhalt) <= grenze and (stueck := antwort.read1(min(LADEN_STUECK, grenze + 1 - len(inhalt)))):
            inhalt += stueck
            if time.monotonic() > frist:
                raise TimeoutError("Der Download dauert zu lange.")
    if len(inhalt) <= grenze and (not inhalt or laenge not in (None, len(inhalt))):
        raise OSError("Der Download brach ab.")
    return bytes(inhalt)


def _muster_bild(nummer: int) -> bytes:
    """Verlauf mit drei Kreisen, je Nummer anders, ohne Schrift."""
    wuerfel = random.Random(nummer)
    farben = [tuple(wuerfel.randrange(40, 200) for _ in range(3)) for _ in range(5)]
    maske = Image.linear_gradient("L").resize((BILD_BREITE, BILD_HOEHE))
    bild = Image.composite(*(Image.new("RGB", maske.size, farbe) for farbe in farben[:2]), maske)
    stift = ImageDraw.Draw(bild)
    for farbe in farben[2:]:
        x, y, r = wuerfel.randrange(BILD_BREITE), wuerfel.randrange(BILD_HOEHE), wuerfel.randrange(120, 360)
        stift.ellipse((x - r, y - r, x + r, y + r), fill=farbe)
    strom = io.BytesIO()
    bild.save(strom, "JPEG", quality=90)
    return strom.getvalue()


def _muster_clip(ziel: Path) -> None:
    args = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            f"gradients=s={BILD_BREITE}x{BILD_HOEHE}:r={video_rendern.FPS}:d={CLIP_S}:speed=0.02:nb_colors=2:"
            "c0=0x2b4c6f:c1=0xd9b382", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(ziel)]
    if video_rendern._lauf(args, 120, None, dict(os.environ)) != 0:
        raise RenderFehler("Der Musterclip ließ sich nicht erzeugen.")


# --- Bestellbuch ---------------------------------------------------------------------------------------------------


def _preis_gilt(preis: object, weg: str) -> bool:
    """Umsonst gibt es beim Bilddienst nichts: Ein bezahlter Preis ist groesser als 0."""
    if not isinstance(preis, (int, float)) or isinstance(preis, bool):
        return False
    try:
        return math.isfinite(preis) and (preis > 0 or preis == 0 and weg != "bezahlt")
    except OverflowError:                   # eine ganze Zahl, die in keine Kommazahl passt
        return False


def _zeit_gilt(zeit: str) -> bool:
    """Mit Zeitzone und so, dass sich damit rechnen laesst."""
    try:
        wann = datetime.fromisoformat(zeit)
        return wann.tzinfo is not None and 2000 <= wann.astimezone(UTC).year < 9999
    except (ValueError, OverflowError):
        return False


def _eintrag_gilt(eintrag: object) -> bool:
    if not isinstance(eintrag, dict):
        return False
    texte = [eintrag.get(feld) for feld in ("motiv", "art", "weg", "zustand", "prompt", "modell", "datei", "grund", "zeit",
                                            "pruefsumme")]
    nummer, geladen = eintrag.get("nummer", 0), eintrag.get("ladeversuche")
    return (all(isinstance(text, str) for text in texte) and (nummer is None or isinstance(nummer, str))
            and eintrag["art"] in VERSUCHE and eintrag["weg"] in WEGE and eintrag["zustand"] in ZUSTAENDE
            and _preis_gilt(eintrag.get("preis"), eintrag["weg"]) and type(geladen) is int and geladen >= 0
            and _zeit_gilt(eintrag["zeit"]) and _DATEI.fullmatch(eintrag["datei"]) is not None)


def _hinweise_gelten(hinweise: object) -> bool:
    return isinstance(hinweise, dict) and all(
        isinstance(je_art, dict) and all(art in VERSUCHE and isinstance(saetze, list)
                                         and all(isinstance(satz, str) for satz in saetze)
                                         for art, saetze in je_art.items())
        for je_art in hinweise.values())


def _film_gilt(film: object) -> bool:
    return film is None or isinstance(film, str) and _KENNUNG.fullmatch(film) is not None


def _buch_lesen(lauf: Lauf) -> dict:
    """Das Bestellbuch, ein leeres nur, wenn es noch keines gibt. Ein kaputtes ist ``LaufFehler``: Sonst wuerde
    vergessen, was schon bezahlt ist."""
    try:
        buch = lauf.lesen_json(BUCH_DATEI)
    except LaufFehler:
        raise LaufFehler(SATZ_BUCH) from None
    if buch is None:
        return {"version": BUCH_VERSION, "bestellungen": [], "hinweise": {}}
    if (buch.get("version") == BUCH_VERSION and isinstance(buch.get("bestellungen"), list)
            and _film_gilt(buch.get("film")) and _hinweise_gelten(buch.get("hinweise"))
            and all(map(_eintrag_gilt, buch["bestellungen"]))):
        return buch
    raise LaufFehler(SATZ_BUCH)


def _summe(buch: dict) -> float:
    return sum(eintrag["preis"] for eintrag in buch["bestellungen"] if eintrag["zustand"] != NICHT_BESTELLT)


def ausgegeben(lauf: Lauf) -> float:
    """Credits aller Bestellungen, von denen nicht sicher ist, dass sie nie abgingen."""
    return _summe(_buch_lesen(lauf))


def gehoert_zu(eintrag: dict, einschub: dict) -> bool:
    """Gilt dieser Eintrag fuer den Einschub? Ein Bild haengt nur am Motiv, auch als Startbild. Aeltere Buecher fuehren
    ein Startbild unter dem Schluessel seines Clips; dort zeigt der Auftragstext, zu welchem Motiv es gehoert."""
    if eintrag["art"] == "clip":
        return eintrag["motiv"] == mischung.motiv_schluessel(einschub)
    return (eintrag["motiv"] in (mischung.bild_schluessel(einschub), mischung.motiv_schluessel(einschub))
            or eintrag["prompt"].startswith(f"{mischung.satzende(einschub['motiv'])} {BILD_STIL}"))


def _versuche(buch: dict, einschub: dict, art: str) -> list[dict]:
    return [eintrag for eintrag in buch["bestellungen"]
            if eintrag["art"] == art and eintrag["zustand"] != NICHT_BESTELLT and gehoert_zu(eintrag, einschub)]


def _derselbe(a: dict, b: dict) -> bool:
    """Stehen beide Eintraege fuer denselben Auftrag? Fehlt einem die Nummer, zaehlt, was sich an ihm nie aendert."""
    if a["nummer"] is not None and b["nummer"] is not None:
        return a["nummer"] == b["nummer"]
    return all(a[feld] == b[feld] for feld in ("motiv", "art", "zeit", "prompt"))


def _inhalt(lauf: Lauf, eintrag: dict) -> bytes | None:
    """Die Datei eines bestandenen Eintrags; ``None``, wenn sie fehlt oder nicht mehr die gepruefte ist."""
    try:
        roh = _bei_zugriff_wiederholen(lauf.pfad(eintrag["datei"]).read_bytes)
    except OSError:
        return None
    return roh if hashlib.sha256(roh).hexdigest() == eintrag["pruefsumme"] else None


def _pruefsumme(datei: Path) -> str:
    """Leer, wenn sich die Datei nicht lesen laesst."""
    try:
        with _bei_zugriff_wiederholen(lambda: datei.open("rb")) as strom:
            return hashlib.file_digest(strom, "sha256").hexdigest()
    except OSError:
        return ""


def _unversehrt(lauf: Lauf, eintrag: dict) -> bool:
    """Ist die Datei da und noch genau die gepruefte?"""
    return eintrag["pruefsumme"] != "" and _pruefsumme(lauf.pfad(eintrag["datei"])) == eintrag["pruefsumme"]


def _fertig(lauf: Lauf, buch: dict, einschub: dict, art: str) -> dict | None:
    """Der bestandene Versuch, dessen Datei unversehrt da ist."""
    return next((eintrag for eintrag in _versuche(buch, einschub, art)
                 if eintrag["zustand"] == BESTANDEN and _unversehrt(lauf, eintrag)), None)


# --- Fassungen eines Films -----------------------------------------------------------------------------------------


Fassungen = list[tuple[Lauf, dict]]         # je anderer Lauf desselben Films sein Buch


def _film_von(lauf: Lauf, buch: dict) -> str:
    return buch.get("film") or lauf.stand().get(VERTONT_VON) or lauf.kennung


def _fassungen(lauf: Lauf, buch: dict) -> tuple[Fassungen | None, str]:
    """Die anderen Fassungen, die ein Bestellbuch haben: der stumme Lauf und seine Vertonungen. ``None`` und ein Satz,
    warum, wenn offen ist, was der Film schon ausgegeben hat: Dann wird nichts bezahlt."""
    film, gefunden = _film_von(lauf, buch), []
    try:
        ordner = sorted(o for o in lauf.ordner.parent.iterdir()
                        if o.name != lauf.kennung and _KENNUNG.fullmatch(o.name) and (o / BUCH_DATEI).exists())
        andere = [replace(lauf, ordner=o.resolve(), kennung=o.name) for o in ordner]
    except OSError:
        return None, SATZ_ORDNER
    for anderer in andere:
        gehoert = _gehoert_dazu(anderer, film)
        if gehoert is None:
            return None, SATZ_UNKLAR.format(kennung=anderer.kennung)
        if gehoert:
            try:
                gefunden.append((anderer, _buch_lesen(anderer)))
            except LaufFehler:
                return None, SATZ_FASSUNG.format(kennung=anderer.kennung)
    return gefunden, ""


def _gehoert_dazu(anderer: Lauf, film: str) -> bool | None:
    """Das sagt sein Buch, auch wenn sonst nichts darin zu brauchen ist, dann sein Stand, zuletzt sein Auftrag: In einer
    Vertonung ist es bis auf die Stimme der des stummen Laufs; Credits aendert mancher von Hand. ``None``: nicht zu
    erkennen."""
    if anderer.kennung == film:
        return True
    with contextlib.suppress(LaufFehler):
        seiner = (anderer.lesen_json(BUCH_DATEI) or {}).get("film")
        if seiner is not None and _film_gilt(seiner):
            return seiner == film
    with contextlib.suppress(LaufFehler):
        return anderer.stand().get(VERTONT_VON) == film
    with contextlib.suppress(LaufFehler):
        seine, meine = (replace(daten, stimme="setup", credits=0)
                        for daten in (Lauf.laden(anderer.ordner).daten, anderer.daten))
        return seine == meine
    return None


def _film(buch: dict, andere: Fassungen) -> list[dict]:
    """Alle Versuche des Films, die eigenen zuerst, jeder Auftrag einmal."""
    alle: list[dict] = []
    for b in (buch, *(b for _, b in andere)):
        alle += [eintrag for eintrag in b["bestellungen"]
                 if eintrag["zustand"] != NICHT_BESTELLT and not any(_derselbe(eintrag, e) for e in alle)]
    return alle


def _film_summe(buch: dict, andere: Fassungen) -> float:
    return _summe({"bestellungen": _film(buch, andere)})


def film_ausgegeben(lauf: Lauf) -> float | None:
    """Credits aller Fassungen zusammen; ``None``, wenn sie nicht zu zaehlen sind, nie 0. Warum, sagt ``sperrsatz``."""
    buch = _buch_lesen(lauf)
    andere, _ = _fassungen(lauf, buch)
    return None if andere is None else _film_summe(buch, andere)


def sperrsatz(lauf: Lauf) -> str:
    """Warum dieser Lauf nichts bezahlt, obwohl er duerfte; leer, wenn nichts im Weg steht."""
    return _fassungen(lauf, _buch_lesen(lauf))[1]


def _uebernehmbar(anderer: Lauf, eintrag: dict) -> bool:
    """Zaehlt dieser Versuch einer anderen Fassung auch hier? Bezahltes immer, vom PC nur ein Bild, das noch da ist."""
    return eintrag["weg"] == "bezahlt" or (eintrag["weg"], eintrag["zustand"]) == ("lokal", BESTANDEN) and _unversehrt(
        anderer, eintrag)


def _versuche_im_film(lauf: Lauf, buch: dict, andere: Fassungen, einschub: dict, art: str) -> list[dict]:
    """Die Versuche, mit denen ``beschaffen`` rechnet, nachdem es Verlorenes gestrichen und Fremdes uebernommen hat."""
    alle = [e for e in _versuche(buch, einschub, art)
            if e["weg"] == "bezahlt" or e["zustand"] != BESTANDEN or _unversehrt(lauf, e)]
    for anderer, b in andere:
        alle += [e for e in _versuche(b, einschub, art)
                 if _uebernehmbar(anderer, e) and not any(_derselbe(e, a) for a in alle)]
    return alle


# --- Motive des Laufs ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Motiv:
    """Ein Medium, das der Stand verlangt. ``offen``: Eine Szene damit ist noch nicht gebaut. ``clip``: Es darf ein Clip
    werden; ein Clip ueber ``CLIPS_MAX`` hinaus wird behandelt wie ein Bild. ``erster``: In einer Szene kommt davor
    kein anderes Medium."""

    schluessel: str
    nr: int
    einschub: dict
    offen: bool
    clip: bool
    erster: bool

    def name(self, art: str) -> str:
        """Unter diesem Schluessel stehen neue Eintraege; ``schluessel`` ist der des Einschubs."""
        return self.schluessel if art == "clip" else mischung.bild_schluessel(self.einschub)


def _motive(stand: dict) -> list[_Motiv]:
    """Nach Szene, jedes Motiv einmal."""
    gefunden: dict[str, _Motiv] = {}
    clips = 0
    for zeile in sorted(stand["szenen"], key=lambda zeile: zeile["nr"]):
        einschuebe = [e for e in (zeile["text"] or {}).get("mischung") or [] if e["art"] != "figur"]
        for einschub in einschuebe:
            schluessel, offen = mischung.motiv_schluessel(einschub), zeile["clip"] is None
            erster = einschub["ab_satz"] == min(e["ab_satz"] for e in einschuebe)
            if schluessel in gefunden:
                alt = gefunden[schluessel]
                gefunden[schluessel] = replace(alt, offen=alt.offen or offen, erster=alt.erster or erster)
                continue
            clip = einschub["art"] == "clip" and clips < mischung.CLIPS_MAX
            clips += clip
            gefunden[schluessel] = _Motiv(schluessel, zeile["nr"], einschub, offen, clip, erster)
    return list(gefunden.values())


def _fehlt(m: _Motiv, versuche: Callable[[str], list[dict]], fertig: Callable[[str], bool], bezahlt: bool) -> bool:
    """Laesst sich fuer dieses Motiv noch etwas tun? Ist der Clip da, braucht es sein Startbild nicht mehr."""
    def offen(art: str) -> bool:
        return any(eintrag["zustand"] == BESTELLT for eintrag in versuche(art))

    if m.clip:
        if fertig("clip"):
            return False
        if offen("clip"):
            return True
    if not fertig("bild"):
        return len(versuche("bild")) < VERSUCHE_MAX or offen("bild")
    return m.clip and bezahlt and not versuche("clip")


# --- Beschaffen ----------------------------------------------------------------------------------------------------


@contextlib.contextmanager
def _ablage() -> Iterator[None]:
    try:
        yield
    except OSError:
        raise LaufFehler(SATZ_ABLAGE) from None


class _Beschaffung:
    """Ein Durchgang. ``buch`` ist das Bestellbuch im Speicher, ``sichern`` schreibt es; ``andere`` sind die uebrigen
    Fassungen des Films, ``None``, wenn sie nicht zu zaehlen sind, ``sperre`` sagt dann, warum."""

    def __init__(self, lauf: Lauf, q: Quellen, buch: dict, andere: Fassungen | None, sperre: str,
                 bezahlt: bool) -> None:
        self.lauf, self.q, self.buch, self.andere, self.bezahlt = lauf, q, buch, andere, bezahlt
        self.sperre = sperre
        self._lokal_an: bool | None = None          # gefragt wird erst, wenn es darauf ankommt
        self._lokal_fehler = 0
        self._lokal_benutzt = False
        self._geprobt = False                       # hat ``bereit`` in diesem Durchgang schon zugestimmt?
        self._ungeprueft: set[tuple[str, str]] = set()      # Motiv und Art, deren Pruefung in diesem Durchgang ausfiel
        self._nachgesehen: set[int] = set()         # ``id`` der Eintraege, nach denen schon gesehen wurde
        self._unlesbar: Counter[int] = Counter()    # ``id`` der Eintraege: so oft kam die Datei unlesbar an

    def sichern(self) -> None:
        """Schreibt das Buch und legt beim ersten Mal den Ordner an."""
        with _ablage():
            self.lauf.pfad(MEDIEN_ORDNER).mkdir(exist_ok=True)
        self.lauf.schreiben_json(BUCH_DATEI, self.buch)

    def fertig(self, m: _Motiv, art: str) -> dict | None:
        return _fertig(self.lauf, self.buch, m.einschub, art)

    def fehlt(self, m: _Motiv) -> bool:
        return _fehlt(m, lambda art: _versuche(self.buch, m.einschub, art),
                      lambda art: self.fertig(m, art) is not None, self.bezahlt)

    def verlorene(self, m: _Motiv) -> None:
        """Bestandenes, dessen Datei weg oder beschaedigt ist: Bezahltes wird noch einmal geholt, am PC Erzeugtes noch
        einmal erzeugt."""
        for eintrag in [e for art in VERSUCHE for e in _versuche(self.buch, m.einschub, art)]:
            if eintrag["zustand"] == BESTANDEN and not _unversehrt(self.lauf, eintrag):
                if eintrag["weg"] == "bezahlt":
                    eintrag.update(zustand=BESTELLT, ladeversuche=0, pruefsumme="", war_bestanden=True)
                else:
                    self.buch["bestellungen"].remove(eintrag)
                self.sichern()

    def uebernehmen(self, m: _Motiv) -> None:
        """Traegt ein, was andere Fassungen fuer dieses Motiv bezahlt haben, auch Offenes und Durchgefallenes, und holt
        Bestandenes samt Datei; Bilder vom PC nur, wenn noch keines da ist."""
        for anderer, buch in self.andere or []:
            for art in ("bild", "clip") if m.clip else ("bild",):
                for eintrag in _versuche(buch, m.einschub, art):
                    if _uebernehmbar(anderer, eintrag):
                        self._eintrag_uebernehmen(m, anderer, eintrag)

    def _eintrag_uebernehmen(self, m: _Motiv, anderer: Lauf, fremd: dict) -> None:
        eigener = next((e for e in self.buch["bestellungen"] if _derselbe(e, fremd)), None)
        if (eigener is not None and eigener["zustand"] == BESTANDEN
                or fremd["weg"] == "lokal" and self.fertig(m, fremd["art"]) is not None):
            return
        roh = _inhalt(anderer, fremd) if fremd["zustand"] == BESTANDEN else None
        neu = dict(fremd)
        if fremd["zustand"] == BESTANDEN and roh is None:
            if fremd["weg"] == "lokal":
                return
            neu |= {"zustand": BESTELLT, "ladeversuche": 0, "pruefsumme": "", "war_bestanden": True}
        if eigener is not None:
            if neu["zustand"] == BESTELLT:              # derselbe Auftrag, noch offen oder hier schon verworfen
                eigener["nummer"] = eigener["nummer"] or neu["nummer"]
                return
            neu["datei"] = eigener["datei"]
        elif neu["datei"] in self._belegt():
            neu["datei"] = self._freie_datei(m, fremd["art"])
        if roh is not None:
            with _ablage():
                sichtpruefung.datei_ablegen(roh, self.lauf.pfad(neu["datei"]))
        if eigener is None:
            self.buch["bestellungen"].append(neu)
        else:
            eigener.update(neu)
        self.sichern()

    def _belegt(self) -> set[str]:
        return {e["datei"] for e in self.buch["bestellungen"] if e["zustand"] != NICHT_BESTELLT}

    def _freie_datei(self, m: _Motiv, art: str) -> str:
        """Ein Name, den kein anderer Versuch hat: Auch Uebernommenes bringt seinen mit."""
        nummer, endung = len(_versuche(self.buch, m.einschub, art)) + 1, "jpg" if art == "bild" else "mp4"
        while (datei := f"{MEDIEN_ORDNER}/{m.name(art)}-{nummer}.{endung}") in self._belegt():
            nummer += 1
        return datei

    def hinweis(self, m: _Motiv, art: str, *saetze: str) -> None:
        self.buch["hinweise"].setdefault(m.schluessel, {}).setdefault(art, []).extend(saetze)

    def _offene(self, m: _Motiv, art: str) -> list[dict]:
        return [e for e in _versuche(self.buch, m.einschub, art) if e["zustand"] == BESTELLT]

    def _fragen(self, fn: Callable[..., T], *angaben: Any) -> T | None:
        """Eine Frage nach aussen; scheitert sie, ist die Antwort ``None``. Fremder Text kommt nirgends hin."""
        try:
            return fn(*angaben)
        except Exception as fehler:  # noqa: BLE001
            self.lauf.protokoll("medienfehler", ausnahme=type(fehler).__name__)
            return None

    # -- eintragen und bestellen --

    def eintrag(self, m: _Motiv, art: str, weg: str, prompt: str = "", preis: float = 0) -> dict:
        """Ein neuer Versuch, noch nicht im Buch."""
        return {"motiv": m.name(art), "art": art, "weg": weg, "zustand": BESTELLT, "preis": preis, "nummer": None,
                "zeit": self.q.jetzt().astimezone(UTC).isoformat(timespec="seconds"), "prompt": prompt,
                "modell": {"bild": BILD_MODELL, "clip": hf.MODELL}[art] if weg == "bezahlt" else "", "grund": "",
                "ladeversuche": 0, "pruefsumme": "",
                "datei": self._freie_datei(m, art)}

    def aufnehmen(self, eintrag: dict) -> None:
        self.buch["bestellungen"].append(eintrag)
        self.sichern()

    def _setzen(self, eintrag: dict, **felder: Any) -> None:
        eintrag.update(felder)
        self.sichern()
        self.lauf.protokoll("medium", **{feld: eintrag[feld] for feld in ("motiv", "weg", "zustand", "preis", "grund")},
                            medium=eintrag["art"])

    def _text(self, m: _Motiv, feld: str, stil: str) -> str:
        prompt = f"{mischung.satzende(m.einschub[feld])} {stil}"
        vergeben = {e["prompt"] for e in _film(self.buch, self.andere or [])}
        while prompt in vergeben:
            prompt += ZUSATZ
        return prompt

    def _bezahlen(self, m: _Motiv, art: str, prompt: str, preis_von: Callable[[], object],
                  bestellen: Callable[[], tuple[str | None, str | None]]) -> tuple[dict, str | None] | None:
        """Fragt den Preis und bestellt, wenn er in den Rest passt, den der ganze Film noch hat. Eintrag und Adresse,
        wenn der Auftrag abging oder das offen ist, sonst ``None``. Nur auf diesem Weg werden Credits ausgegeben."""
        if self.andere is None:
            self.hinweis(m, art, SATZ_GESPERRT)         # warum, sagt ``sperrsatz`` einmal fuer den ganzen Lauf
            return None
        preis = self._fragen(preis_von)
        if not _preis_gilt(preis, "bezahlt"):
            self.hinweis(m, art, SATZ_PREIS)
            return None
        if not _film_summe(self.buch, self.andere) + preis <= self.lauf.daten.credits:
            self.hinweis(m, art, SATZ_REST)
            return None
        eintrag = self.eintrag(m, art, "bezahlt", prompt, preis)
        self.aufnehmen(eintrag)             # erst ins Buch, dann abschicken
        nummer = url = None
        try:
            nummer, url = bestellen()
        except hf.HfUnklar:
            pass
        except hf.HfFehler:
            self._setzen(eintrag, zustand=NICHT_BESTELLT)
            self.hinweis(m, art, SATZ_NICHT_BESTELLT)
            return None
        except Exception as fehler:  # noqa: BLE001 - offen, ob der Auftrag ankam
            self.lauf.protokoll("medienfehler", ausnahme=type(fehler).__name__)
        self._setzen(eintrag, nummer=nummer)
        return eintrag, url

    # -- holen und pruefen --

    def _nachsehen(self, eintrag: dict) -> bytes | None:
        """Sieht einmal nach einer offenen Bestellung; ``None``, solange nichts da ist. Kostet nichts."""
        self._nachgesehen.add(id(eintrag))
        if eintrag["nummer"] is None:
            seit = (datetime.fromisoformat(eintrag["zeit"]) - UHR_SPIEL).isoformat(timespec="seconds")
            nummer = self._fragen(self.q.nummer_suchen, eintrag["prompt"], seit, eintrag["modell"])
            if nummer is None or any(e["nummer"] == nummer and not _derselbe(e, eintrag)
                                     for e in _film(self.buch, self.andere or [])):
                return None
            self._setzen(eintrag, nummer=nummer)
        antwort = self._fragen(self.q.stand, eintrag["nummer"]) or {}
        if antwort.get("zustand") == "gescheitert":
            self._setzen(eintrag, zustand=GESCHEITERT,
                         grund=SATZ_WEG if eintrag.get("war_bestanden") else eintrag["grund"])
        if antwort.get("zustand") != "fertig":
            return None
        return self._laden(eintrag, antwort["url"])

    def _laden(self, eintrag: dict, url: str) -> bytes | None:
        return self._fragen(self.q.laden, url, BYTES_MAX[eintrag["art"]])

    def warten(self, offen: list[tuple[_Motiv, dict]]) -> None:
        """Sieht nach offenen Bestellungen, bis sie da sind oder ihre Zeit um ist; einmal immer."""
        beginn = self.q.jetzt()

        def geduld(eintrag: dict) -> bool:
            ende = datetime.fromisoformat(eintrag["zeit"]) + timedelta(seconds=CLIP_WARTEN_S)
            if eintrag["art"] == "bild" or eintrag["nummer"] is None:
                ende = min(ende, beginn + timedelta(seconds=SUCHEN_S))
            return self.q.jetzt() < ende

        for _ in range(CLIP_WARTEN_S // TAKT_S):        # auch dann endlich, wenn die Uhr verstellt wird
            for m, eintrag in offen:
                roh = self._nachsehen(eintrag)
                if roh is not None:
                    self._pruefen(m, eintrag, roh)
            offen = [(m, eintrag) for m, eintrag in offen if eintrag["zustand"] == BESTELLT and geduld(eintrag)
                     and self._unlesbar[id(eintrag)] < LADEVERSUCHE_MAX
                     and (m.schluessel, eintrag["art"]) not in self._ungeprueft]
            if not offen:
                return
            self.q.schlafen(TAKT_S)

    def abholen(self, motive: list[_Motiv]) -> None:
        """Sieht einmal nach allem Bezahlten, das noch offen ist und in diesem Durchgang noch nicht dran war: Clips schon
        gebauter Szenen, Bilder, fuer die eines vom PC da ist. Bestellt wird hier nie, und lange dauert es auch nicht."""
        beginn = self.q.jetzt()
        for m, eintrag in self.liegengebliebene(motive):
            if self.q.jetzt() >= beginn + timedelta(seconds=SUCHEN_S):
                return
            if id(eintrag) in self._nachgesehen:        # dasselbe Bild kann zu einem Clip und zu einem Bild gehoeren
                continue
            roh = self._nachsehen(eintrag)
            if roh is not None:
                self.bereit_fordern()
                self._pruefen(m, eintrag, roh)

    def liegengebliebene(self, motive: list[_Motiv]) -> list[tuple[_Motiv, dict]]:
        return [(m, eintrag) for m in motive for art in VERSUCHE for eintrag in self._offene(m, art)
                if eintrag["weg"] == "bezahlt" and id(eintrag) not in self._nachgesehen
                and (m.schluessel, art) not in self._ungeprueft]

    def bereit_fordern(self) -> None:
        """``PruefungFehlt``, wenn die Pruefung nicht laufen kann; probiert wird je Durchgang nur einmal."""
        if not self._geprobt and (satz := sichtpruefung.bereit(self.q.augen)) is not None:
            raise PruefungFehlt(satz)
        self._geprobt = True

    def _urteil(self, m: _Motiv, eintrag: dict, roh: bytes) -> list[str]:
        """Legt das Medium ab und nennt seine Maengel."""
        ziel = self.lauf.pfad(eintrag["datei"])
        with _ablage():
            if len(roh) > BYTES_MAX[eintrag["art"]]:
                return ["Der Clip ist zu groß." if eintrag["art"] == "clip" else "Das Bild ist zu groß."]
            if eintrag["art"] == "clip":
                sichtpruefung.datei_ablegen(roh, ziel)
                with tempfile.TemporaryDirectory(prefix="clip-", ignore_cleanup_errors=True) as ordner:
                    return sichtpruefung.clip_maengel(ziel, Path(ordner), self.q.augen)
            mangel = sichtpruefung.bild_zurichten(roh, ziel)
            if mangel is not None:
                return [mangel]
            andere = [self.lauf.pfad(e["datei"]) for e in self.buch["bestellungen"]     # von einem Motiv gilt nur eines
                      if e["art"] == "bild" and e["zustand"] == BESTANDEN and not gehoert_zu(e, m.einschub)
                      and e["weg"] != BESTAND]          # sonst kostete ein aehnliches Bild einen zweiten Versuch
            return sichtpruefung.bild_maengel(ziel, m.einschub["motiv"], andere, self.q.augen)

    def _pruefen(self, m: _Motiv, eintrag: dict, roh: bytes) -> None:
        """Faellt die Pruefung selbst aus, bleibt der Eintrag, wie er ist, und das Motiv ruht fuer diesen Durchgang; laeuft
        sie auch danach nicht, ``PruefungFehlt``."""
        try:
            maengel = self._urteil(m, eintrag, roh)
        except PruefungFehlt as fehler:
            self.hinweis(m, eintrag["art"], str(fehler))
            self._ungeprueft.add((m.schluessel, eintrag["art"]))
            self._geprobt = False
            self.bereit_fordern()
            return
        if eintrag["weg"] == "bezahlt" and maengel in ([sichtpruefung.SATZ_BILD_UNLESBAR],
                                                       [sichtpruefung.SATZ_CLIP_UNLESBAR]):
            # Vielleicht lag es am Download oder am vollen Speicher: nicht gleich verwerfen, und je Durchgang zaehlt
            # es nur einmal, sonst waeren die Versuche in Sekunden verbraucht.
            self._unlesbar[id(eintrag)] += 1
            geladen = eintrag["ladeversuche"] + (self._unlesbar[id(eintrag)] == 1)
            self._setzen(eintrag, ladeversuche=geladen, grund=maengel[0],
                         zustand=BESTELLT if geladen < LADEVERSUCHE_MAX else DURCHGEFALLEN)
            return
        if eintrag not in self.buch["bestellungen"]:
            self.buch["bestellungen"].append(eintrag)       # am PC Erzeugtes steht erst mit seinem Urteil im Buch
        self._setzen(eintrag, zustand=DURCHGEFALLEN if maengel else BESTANDEN, grund=" ".join(maengel),
                     pruefsumme="" if maengel else _pruefsumme(self.lauf.pfad(eintrag["datei"])))

    # -- Bild und Clip --

    def bild(self, m: _Motiv) -> bool:
        """Das Bild zum Motiv, beim Clip sein Startbild; ``True``, wenn eines bestanden hat."""
        if self.fertig(m, "bild") is None and self._offene(m, "bild"):
            self.warten([(m, eintrag) for eintrag in self._offene(m, "bild")])
        while (self.fertig(m, "bild") is None and len(_versuche(self.buch, m.einschub, "bild")) < VERSUCHE_MAX
               and (m.schluessel, "bild") not in self._ungeprueft):
            if not (self._bild_bezahlt(m) or self._bild_lokal(m)):
                break
        return self.fertig(m, "bild") is not None

    def _bild_bezahlt(self, m: _Motiv) -> bool:
        """``True``, wenn das ein Versuch war. Ein zweites Bild wird nur bezahlt, wenn das erste nichts taugte: nicht,
        solange es offen ist, und auch nicht, wenn es einmal bestanden hat und nur seine Datei weg ist."""
        if not self.bezahlt or any(e["weg"] == "bezahlt"
                                   and (e["zustand"] in (BESTELLT, BESTANDEN) or e.get("war_bestanden"))
                                   for e in _versuche(self.buch, m.einschub, "bild")):
            return False
        prompt = self._text(m, "motiv", BILD_STIL)
        bestellung = self._bezahlen(m, "bild", prompt, lambda: self.q.bild_preis(prompt),
                                    lambda: self.q.bild_bestellen(prompt))
        if bestellung is None:
            return False
        eintrag, url = bestellung
        roh = None if url is None else self._laden(eintrag, url)
        if roh is not None:
            self._pruefen(m, eintrag, roh)
        if eintrag["zustand"] == BESTELLT and (m.schluessel, "bild") not in self._ungeprueft:
            self.warten([(m, eintrag)])
        return True

    def _bild_lokal(self, m: _Motiv) -> bool:
        if self._lokal_an is None:
            self._lokal_an = bool(self._fragen(self.q.lokal_laeuft))
        if not self._lokal_an:
            self.hinweis(m, "bild", SATZ_PC_FEHLER if self._lokal_fehler else SATZ_PC_AUS)
            return False
        prompt = self._text(m, "motiv", BILD_STIL)
        self._lokal_benutzt = True          # vor dem Erzeugen: Auch danach ist der Speicher belegt, wenn es scheitert
        roh = self._fragen(self.q.lokal_bild, prompt, random.randrange(2 ** 31))
        if roh is None:
            self._lokal_fehler += 1
            self._lokal_an = self._lokal_fehler < LOKAL_FEHLER_MAX
            self.hinweis(m, "bild", SATZ_PC_FEHLER)
            return False
        self._lokal_fehler = 0
        self._pruefen(m, self.eintrag(m, "bild", "lokal", prompt), roh)
        return True

    def speicher_leeren(self) -> None:
        if self._lokal_benutzt:
            self._fragen(self.q.lokal_freigeben)

    def clip_bestellen(self, m: _Motiv) -> None:
        """Bestellt den Clip zum bestandenen Startbild, wenn es nicht schon geschehen ist; gewartet wird spaeter."""
        startbild = self.fertig(m, "bild")
        if not self.bezahlt or startbild is None or _versuche(self.buch, m.einschub, "clip"):
            return
        prompt, bild = self._text(m, "bewegung", CLIP_STIL), self.lauf.pfad(startbild["datei"])
        self._bezahlen(m, "clip", prompt, lambda: self.q.clip_preis(prompt, bild),
                       lambda: (self.q.clip_bestellen(prompt, bild), None))

    def alles(self, motive: list[_Motiv]) -> None:
        """Clips samt Startbild zuerst, dann je Szene das erste Bild, dann die uebrigen: Reicht es nicht fuer alle, hat
        doch jede Szene etwas. Auf die Clips wartet es am Ende."""
        clips = [m for m in motive if m.clip]
        try:
            for m in clips:
                if self.bild(m):
                    self.clip_bestellen(m)
            for m in sorted((m for m in motive if not m.clip), key=lambda m: not m.erster):
                self.bild(m)
        finally:
            self.speicher_leeren()
        self.warten([(m, eintrag) for m in clips for eintrag in self._offene(m, "clip")])

    def muster(self, motive: list[_Motiv]) -> None:
        """Trockenlauf: gezeichnete Bilder und ein gezeichneter Clip, ungeprueft."""
        for i, m in enumerate(motive):
            for art in ("bild", "clip") if m.clip else ("bild",):
                if self.fertig(m, art) is not None:
                    continue
                eintrag = self.eintrag(m, art, "muster")
                ziel = self.lauf.pfad(eintrag["datei"])
                with _ablage():
                    if art == "bild":
                        ziel.write_bytes(self.q.muster_bild(i))
                    else:
                        self.q.muster_clip(ziel)
                self.aufnehmen(eintrag | {"zustand": BESTANDEN, "pruefsumme": _pruefsumme(ziel)})


def beschaffen(lauf: Lauf, q: Quellen, *, mit_kosten: bool) -> None:
    """Beschafft, was offene Szenen noch brauchen. Bezahlt wird nur mit ``mit_kosten`` und einer Obergrenze ueber 0; nach
    frueher Bestelltem sieht es immer, auch fuer gebaute Szenen. Was nicht zu haben ist, nennt ``zusammenfassung``."""
    stand = lauf.stand()
    alle = _motive(stand)
    motive = [m for m in alle if m.offen]
    if not alle or not motive and stand.get("trocken"):
        return
    trocken = bool(stand.get("trocken"))
    buch = _buch_lesen(lauf)
    buch["film"] = _film_von(lauf, buch)
    andere, sperre = ([], "") if trocken else _fassungen(lauf, buch)
    b = _Beschaffung(lauf, q, buch, andere, sperre, mit_kosten and lauf.daten.credits > 0)
    for m in motive:
        b.verlorene(m)
    if trocken:
        b.sichern()
        b.muster(motive)
        return
    if motive and b.andere:
        b.sichern()
        for m in motive:
            b.uebernehmen(m)
    motive = [m for m in motive if b.fehlt(m)]
    if not motive and not b.liegengebliebene(alle):
        return
    for m in motive:
        b.buch["hinweise"].pop(m.schluessel, None)
    b.sichern()
    try:
        if motive:
            b.bereit_fordern()
            b.alles(motive)
        b.abholen(alle)
    except PruefungFehlt as fehler:
        for m in motive:
            if b.fehlt(m):
                b.hinweis(m, "bild" if b.fertig(m, "bild") is None else "clip", str(fehler))
    b.sichern()


def kopieren(quelle: Lauf, neu: Lauf) -> None:
    """Uebernimmt Medien und Bestellbuch in eine neue Fassung; ihr Buch nennt den Film der ``quelle``."""
    ordner = quelle.pfad(MEDIEN_ORDNER)
    with _ablage():
        if ordner.is_dir():
            shutil.copytree(ordner, neu.pfad(MEDIEN_ORDNER), ignore=shutil.ignore_patterns("*.teil"))
    buch = _buch_lesen(neu)
    if neu.pfad(BUCH_DATEI).is_file() and buch.get("film") is None:
        neu.schreiben_json(BUCH_DATEI, buch | {"film": _film_von(quelle, buch)})


# --- Auskunft ------------------------------------------------------------------------------------------------------


def _offene_im_film(lauf: Lauf) -> list[tuple[_Motiv, Callable[[str], list[dict]], Callable[[str], bool]]]:
    """Je Motiv einer offenen Szene seine Versuche und ob es fertig da ist. Was eine andere Fassung hat, zaehlt mit."""
    buch = _buch_lesen(lauf)
    andere = _fassungen(lauf, buch)[0] or []
    return [(m, lambda art, m=m: _versuche_im_film(lauf, buch, andere, m.einschub, art),
             lambda art, m=m: any(_fertig(wo, b, m.einschub, art) is not None for wo, b in [(lauf, buch), *andere]))
            for m in _motive(lauf.stand()) if m.offen]


def zu_beschaffen(lauf: Lauf) -> bool:
    """Kann noch ein Bild oder Clip zu beschaffen sein? Fragt nichts nach aussen. Solange der Pruefer noch Szenen
    zurueckgeben kann, ja: Neue Texte bringen neue Motive."""
    schritt = lauf.schritt()
    if schritt in (ZUSAMMENFUEGEN, FERTIG):
        return False
    if not lauf.stand()["befunde"] or schritt not in (BAUEN, PRUEFUNG):
        return True
    return any(_fehlt(m, versuche, fertig, True) for m, versuche, fertig in _offene_im_film(lauf))


def kann_kosten(lauf: Lauf) -> bool:
    """Koennte dieser Lauf mit Erlaubnis noch etwas Bezahltes bestellen? Mit einem ``sperrsatz`` nie."""
    if lauf.daten.credits == 0 or not zu_beschaffen(lauf):
        return False
    ausgaben = film_ausgegeben(lauf)
    return ausgaben is not None and ausgaben < lauf.daten.credits


def vor_dem_bau(lauf: Lauf, *, bezahlt: bool) -> tuple[bool, bool]:
    """Solange noch keine Szene gebaut ist: Fehlt ein Bild oder Clip, und fehlt ein Bild, das noch niemand bestellt hat?
    Vor den Texten beide Male ja, danach zaehlt, was da ist. Stand schon eine Szene oder hat der Film schon Medien,
    beide Male nein; eine Vertonung bringt beides mit, bei ihr zaehlt nur, was sie selbst gebaut hat."""
    stand = lauf.stand()
    if any(zeile["clip"] is not None for zeile in stand["szenen"]):
        return False, False
    if stand.get(VERTONT_VON) is None and (any(zeile["runde"] for zeile in stand["szenen"])
                                           or any(e["zustand"] == BESTANDEN and e["weg"] != BESTAND
                                                  for e in bestellungen(lauf))):
        return False, False
    if lauf.schritt() != BAUEN:
        return True, True
    offene = _offene_im_film(lauf)
    return (any(_fehlt(m, versuche, fertig, bezahlt) for m, versuche, fertig in offene),
            any(_neues_bild(m, versuche, fertig) for m, versuche, fertig in offene))


def _neues_bild(m: _Motiv, versuche: Callable[[str], list[dict]], fertig: Callable[[str], bool]) -> bool:
    return (not fertig("bild") and not (m.clip and fertig("clip")) and len(versuche("bild")) < VERSUCHE_MAX
            and not any(eintrag["zustand"] == BESTELLT for art in VERSUCHE for eintrag in versuche(art)))


def _verwendet(lauf: Lauf, buch: dict, m: _Motiv) -> dict | None:
    """Was von diesem Motiv ins Video kommt: der Clip, sonst sein Bild, sonst nichts."""
    clip = _fertig(lauf, buch, m.einschub, "clip") if m.clip else None
    return clip or _fertig(lauf, buch, m.einschub, "bild")


def fertige(lauf: Lauf) -> dict[str, tuple[str, str]]:
    """Je Motiv Vorlage und Datei im Ordner des Laufs, wie ``mischung.mischen`` sie nimmt; nur Dateien, die da sind."""
    motive = _motive(lauf.stand())
    buch = _buch_lesen(lauf) if motive else {}
    return {m.schluessel: ("clipszene" if eintrag["art"] == "clip" else "bildszene", eintrag["datei"])
            for m in motive if (eintrag := _verwendet(lauf, buch, m)) is not None}


def _gruende(buch: dict, m: _Motiv, art: str) -> str:
    je_zustand = {BESTELLT: SATZ_OFFEN, GESCHEITERT: SATZ_GESCHEITERT, BESTANDEN: SATZ_WEG}
    saetze = [eintrag["grund"] or je_zustand.get(eintrag["zustand"], "")
              for eintrag in _versuche(buch, m.einschub, art)]
    saetze += buch["hinweise"].get(m.schluessel, {}).get(art, [])
    return " ".join(dict.fromkeys(filter(None, saetze)))


def startbild(lauf: Lauf, motiv: str) -> str | None:
    """Die Datei des bestandenen Bildes zu einem Einschub des Laufs, beim Clip sein Startbild; ``motiv`` ist sein
    ``motiv_schluessel``."""
    einschub = next((m.einschub for m in _motive(lauf.stand()) if m.schluessel == motiv), None)
    eintrag = None if einschub is None else _fertig(lauf, _buch_lesen(lauf), einschub, "bild")
    return None if eintrag is None else eintrag["datei"]


# --- Bestand -------------------------------------------------------------------------------------------------------


def bestand_schluessel(name: str) -> str:
    """Das ``motiv`` eines Bildes aus dem Bestand; mit dem eines Einschubs faellt es nie zusammen, das kommt aus einer
    JSON-Liste."""
    return hashlib.sha256(f"bestand\n{name}".encode()).hexdigest()[:16]


def bestand_eintragen(lauf: Lauf, name: str, roh: bytes) -> str:
    """Legt ein Bild des Bestands zugerichtet ab, traegt es ein und gibt seine Datei zurueck; der Aufrufer haelt die
    Bausperre. Ein frueherer Eintrag zu diesem Namen wird ersetzt. ``LaufFehler``, wenn das Bild nicht taugt; geprueft
    wird nur die Form, was es zeigt, verantwortet der Betreiber."""
    if bestand.NAME.fullmatch(name) is None:            # aus dem Namen wird gleich ein Dateiname
        raise LaufFehler(SATZ_BESTAND_NAME)
    buch = _buch_lesen(lauf)
    datei, motiv = f"{MEDIEN_ORDNER}/bestand-{name}.jpg", bestand_schluessel(name)
    ziel = lauf.pfad(datei)
    with _ablage():
        lauf.pfad(MEDIEN_ORDNER).mkdir(exist_ok=True)
        mangel = sichtpruefung.bild_zurichten(roh, ziel, einfarbig_erlaubt=True)
    if mangel is not None:
        raise LaufFehler(mangel)
    eintrag = {"motiv": motiv, "art": "bild", "weg": BESTAND, "zustand": BESTANDEN, "preis": 0, "nummer": None,
               "zeit": datetime.now(UTC).isoformat(timespec="seconds"), "prompt": "", "modell": "", "grund": "",
               "ladeversuche": 0, "pruefsumme": _pruefsumme(ziel), "datei": datei}
    alter = next((e for e in buch["bestellungen"] if e["weg"] == BESTAND and e["motiv"] == motiv), None)
    if alter is None:
        buch["bestellungen"].append(eintrag)
    else:
        alter.update(eintrag)
    lauf.schreiben_json(BUCH_DATEI, buch | {"film": _film_von(lauf, buch)})
    return datei


def bestand_datei(lauf: Lauf, name: str) -> str | None:
    """Die Datei zu einem eingetragenen Bild des Bestands; ``None``, wenn es keines gibt oder sie nicht mehr die
    abgelegte ist."""
    motiv = bestand_schluessel(name)
    return next((e["datei"] for e in _buch_lesen(lauf)["bestellungen"]
                 if e["weg"] == BESTAND and e["motiv"] == motiv and e["zustand"] == BESTANDEN
                 and _unversehrt(lauf, e)), None)


# --- Zahlen fuer den Bericht ---------------------------------------------------------------------------------------


def bestellungen(lauf: Lauf) -> list[dict]:
    """Alle Eintraege des Bestellbuchs, ausser den Versuchen, die sicher nie abgingen. Im Bildfilm sind das die Bilder
    aus dem Bestand, die niemand bestellt hat (``weg`` ``bestand``)."""
    return [eintrag for eintrag in _buch_lesen(lauf)["bestellungen"] if eintrag["zustand"] != NICHT_BESTELLT]


def einschub_name(nr: int, einschub: dict) -> str:
    """So heisst ein Einschub in den Saetzen fuer den Betreiber."""
    return f"Szene {nr}, „{' '.join((einschub.get('schlagwort') or 'ohne Schlagwort').split())}“:"


def zusammenfassung(lauf: Lauf) -> dict:
    """Was das Bestellbuch hergibt: ``bilder`` und ``clips`` je Weg, ``credits``, ``film`` (die Credits aller Fassungen,
    ``None``, wenn sie nicht zu zaehlen sind, dann sagt ``sperre``, warum), ``grenze`` und in ``entfallen``
    je Einschub ohne sein Medium ein Satz mit Szene, Schlagwort und Grund; ``je_motiv`` sind dieselben nach
    ``motiv_schluessel``. Ob das Video ein Medium auch zeigt, steht nur im gebauten Plan."""
    buch = _buch_lesen(lauf)
    wege = [weg for weg in WEGE if weg != BESTAND]          # gezaehlt werden Einschuebe, die sind nie aus dem Bestand
    zahlen = {"bild": dict.fromkeys(wege, 0), "clip": dict.fromkeys(wege, 0)}
    entfallen: dict[str, str] = {}
    for m in _motive(lauf.stand()):
        eintrag = _verwendet(lauf, buch, m)
        anfang = einschub_name(m.nr, m.einschub)
        if eintrag is None:
            grund = _gruende(buch, m, "bild") or SATZ_NOCH_NICHT
            entfallen[m.schluessel] = f"{anfang} Der Einschub entfällt. {grund}"
            continue
        zahlen[eintrag["art"]][eintrag["weg"]] += 1
        if m.einschub["art"] == "clip" and eintrag["art"] == "bild":
            grund = _gruende(buch, m, "clip") or SATZ_NUR_BEZAHLT if m.clip else SATZ_ZU_VIELE
            entfallen[m.schluessel] = f"{anfang} Statt des Clips steht dort sein Startbild. {grund}"
    return {"bilder": zahlen["bild"], "clips": zahlen["clip"], "credits": _summe(buch),
            "film": film_ausgegeben(lauf), "sperre": sperrsatz(lauf), "grenze": lauf.daten.credits,
            "entfallen": list(entfallen.values()), "je_motiv": entfallen}

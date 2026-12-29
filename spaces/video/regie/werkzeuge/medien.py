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

Bestellte Bilder eines Bildfilms sind Eintraege der neuen Art. Zu erkennen sind sie am Feld ``stil``, dazu kommen
``vorlage`` (die Pruefsumme des Bildes, das mitging, oder leer), ``dauer_s``, ``szene`` und ``text``. Zu einem Motiv
gehoeren sie nur ueber ihren Schluessel aus ``bildmotive``; Eintraege der Version 1 und Einschuebe des Folienfilms
treffen sie nie. Auf oberster Ebene nennt ``vorlage`` das Vorlagenbild des Films. Nur ein Buch, das eines von beidem
hat, ist Version 2, jedes andere wird weiter als Version 1 geschrieben. Felder, die hier niemand kennt, bleiben stehen.
Kommt so ein Bild beim Neuladen mit anderen Bytes wieder, haelt ``zuerst`` die Pruefsumme, mit der es das erste Mal
bestand: Sie gilt weiter fuer alle Schluessel, sonst wuerde jede Abwandlung davon noch einmal bezahlt. Bestellt wird die
Vorlage zuerst und allein, dann der Rest (``bilder_beschaffen``), immer ueber dieselbe ``_Beschaffung``.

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
import itertools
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
from typing import Any, NamedTuple, TypeVar

from PIL import Image, ImageDraw

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.bildpruefung import BILD_BREITE, BILD_HOEHE

from . import bestand, bildmotive, mischung, sichtpruefung
from .lauf import (_KENNUNG, BAUEN, FERTIG, PRUEFUNG, VERTONT_VON, ZUSAMMENFUEGEN, Lauf, LaufFehler,
                   _bei_zugriff_wiederholen)
from .sichtpruefung import Augen, PruefungFehlt
from .vorgaben import vorgaben

T = TypeVar("T")

MEDIEN_ORDNER, BUCH_DATEI = "medien", "medien/bestellbuch.json"
BUCH_VERSION = 2                    # nur mit einem Eintrag der neuen Art oder einer Vorlage, sonst bleibt es bei 1
BUCH_VERSIONEN = (1, 2)
BILD_VERMERK = "bild.json"      # neben dem Clip einer Szene mit Motiv als Text: das ``Szenenbild``, das er zeigt
VORLAGE_DATEI = "medien/vorlage.jpg"            # hier liegt eine Vorlage, die kein eigener Eintrag des Buchs traegt
EINSCHUB_SCHLUESSEL = "schluessel"              # nur im Einschub eines Bildfilm-Motivs: sein Schluessel der neuen Art
VERSUCHE_MAX = 2
VERSUCHE = {"bild": VERSUCHE_MAX, "clip": 1}
VERSUCHE_BILDFILM = 2
LADEVERSUCHE_MAX = 3                # so oft wird je Durchgang geladen, und so viele Durchgaenge zaehlen

BESTELLT, BESTANDEN, DURCHGEFALLEN = "bestellt", "bestanden", "durchgefallen"
GESCHEITERT, NICHT_BESTELLT = "gescheitert", "nicht_bestellt"
ZUSTAENDE = (BESTELLT, BESTANDEN, DURCHGEFALLEN, GESCHEITERT, NICHT_BESTELLT)
BESTAND = "bestand"
SPERREND = (BESTELLT, GESCHEITERT)              # im Bildfilm gibt es zu diesem Motivtext dann keine weitere Bestellung
WEGE = ("bezahlt", "lokal", "muster", BESTAND)

BILD_MODELL = "nano_banana_2"
NAME_IN_DER_LISTE = {BILD_MODELL: "nano_banana_pro"}    # so fuehrt die Auftragsliste die Bilder (gemessen 24.12.2026)
BILD_ZEITLIMIT_S = 300
# Aus der Hilfe des Bestellbefehls (29.12.2026, sie antwortet ohne Anmeldung und ohne Netz):
#   Media flags: --image-references, --video-references, --audio-references, --start-image, --end-image.
# Sie nimmt einen Dateipfad und laedt die Datei selbst hoch. Sie ist fuer jedes Modell gleich, belegt also nicht, dass
# gerade ``BILD_MODELL`` den Schalter annimmt. Ob er mehrfach stehen darf, sagt sie nicht; wir schicken immer einen.
VORLAGEN_SCHALTER = "--image-references"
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
_SCHLUESSEL = re.compile(r"[0-9a-f]{16}")
_NEUE_FELDER = frozenset({"stil", "vorlage", "dauer_s", "szene", "text"})

BILD_STIL = ("Candid documentary photograph, natural daylight, true-to-life neutral colours, 35mm lens, shallow depth "
             "of field, calm uncluttered composition with quiet space in the lower third. Any screen in view is "
             "switched off or turned away from the camera. No text, no letters, no numbers, no logos, no watermark.")
CLIP_STIL = "Natural calm movement, realistic, steady camera, no text appears."
# Beim Bilddienst laesst sich ein Auftrag nur nach dem Text suchen: Jeder Auftrag im Buch braucht einen eigenen
ZUSATZ = " Slightly different framing."
ZWEITER_VERSUCH = " Second take."       # im Bildfilm: Ein anderer Ausschnitt laege nicht deckend auf dem Bezugsbild

SATZ_PC_AUS = "Die Bilderzeugung am PC läuft nicht."
SATZ_PC_FEHLER = "Die Bilderzeugung am PC ist fehlgeschlagen."
SATZ_REST = "Der Rest der Obergrenze reicht dafür nicht."
SATZ_BUCH = ("Das Bestellbuch des Laufs ist nicht lesbar. Schließ Programme, die es offen halten, oder stell "
             "bestellbuch.json in seinem Ordner medien aus einer Sicherung wieder her, dann versuch es noch einmal. "
             "Lösch die Datei nicht, nur sie weiß, was schon bezahlt ist. Geht beides nicht, leg einen neuen Lauf an.")
SATZ_EINTRAG = ("Das Bestellbuch des Laufs bekam einen unvollständigen Eintrag. Es bleibt, wie es war. Das ist ein "
                "Fehler im Programm, nicht in der Datei.")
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
SATZ_KEIN_SCHALTER = ("Der Bilddienst nimmt auf diesem Rechner kein Vorlagenbild an. Darum wird für diesen Film nichts "
                      "bestellt.")
SATZ_KEINE_ANTWORT = ("Das Programm des Bilddienstes gab auf diesem Rechner keine brauchbare Antwort. Darum wird für "
                      "diesen Film nichts bestellt. Prüf, ob es installiert ist und startet, dann versuch es noch "
                      "einmal.")
SATZ_VORLAGE_FEHLT = ("Das erste Bild des Films, seine Vorlage, gibt es nicht: {grund} Ohne Vorlage wird kein weiteres "
                      "Bild bestellt.")
SATZ_VORLAGE_VERAENDERT = "Das Vorlagenbild des Films ist nicht mehr die Datei, die bestellt wurde."
SATZ_AUSWEG = "Weiter hilft ein neuer Lauf, wahlweise mit einem eigenen Vorlagenbild: --vorlage <datei>."
SATZ_AUSWEG_CREDITS = ("Weiter hilft ein neuer Lauf mit mehr Credits, wahlweise auch mit einem eigenen Vorlagenbild: "
                       "--vorlage <datei>.")
AUSWEGE = (SATZ_AUSWEG, SATZ_AUSWEG_CREDITS)    # endet ein Halt so, hilft Fortsetzen nicht mehr
SATZ_NICHT_ZU_FINDEN = ("Der Bilddienst nannte zu dieser Bestellung keine Nummer, und in seiner Liste ist sie nicht zu "
                        "finden.")
SATZ_VORLAGE_NICHT_ZU_FINDEN = ("Das erste Bild des Films, seine Vorlage, ist bestellt, aber nicht zu finden: Der "
                                "Bilddienst nannte keine Nummer, und in seiner Liste steht der Auftrag nicht. Noch "
                                "einmal bestellt wird es nicht, Fortsetzen sieht nur wieder nach.")
SATZ_STEHT_AUS = ("Bestellt und noch nicht da: {was}. So lange wird nichts gebaut. Fortsetzen sieht wieder nach und "
                  "bestellt nichts davon noch einmal. Kommt es auch später nicht, hilft nur ein neuer Lauf.")
SATZ_NOCH_BESTELLBAR = ("Nicht jedes Bild ließ sich bestellen, das kann sich aber noch geben. {was} So lange wird "
                        "nichts gebaut. Fortsetzen versucht es noch einmal.")
SATZ_DIENST_PRUEFEN = ("Bleibt es dabei, prüf das Programm des Bilddienstes und seine Anmeldung. Ist dort alles in "
                       "Ordnung, hilft ein neuer Lauf.")
AM_DIENST = (SATZ_PREIS, SATZ_NICHT_BESTELLT)   # daran kann Fortsetzen immer wieder scheitern
SATZ_OHNE_ERLAUBNIS = "Bestellt wird nur mit --mit-kosten."
SATZ_BEZUG_FEHLT = "Das Bild von Szene {nr}, auf das sie sich bezieht, gibt es nicht."


# --- Quellen -------------------------------------------------------------------------------------------------------


@dataclass
class Quellen:
    """Alles, was nach aussen wirkt; Tests setzen Attrappen ein.

    ``bild_bestellen``, ``bild_bestellen_mit`` und ``clip_bestellen`` kosten Credits: ``HfFehler`` heisst sicher nicht
    bestellt, ``HfUnklar`` und jede andere Ausnahme heisst offen. Die Rufe auf ``_mit`` nehmen ein Vorlagenbild dazu."""

    augen: Augen
    bild_preis: Callable[[str], float]
    bild_bestellen: Callable[[str], tuple[str | None, str | None]]      # Nummer und Adresse
    bild_preis_mit: Callable[[str, Path], float]
    bild_bestellen_mit: Callable[[str, Path], tuple[str | None, str | None]]
    vorlagen_moeglich: Callable[[], bool | None]                # kennt das Programm den Schalter? None: keine Antwort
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
                   bild_preis_mit=_bild_preis_mit, bild_bestellen_mit=_bild_bestellen_mit,
                   vorlagen_moeglich=_vorlagen_moeglich,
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


def _mit_vorlage(vorlage: Path) -> tuple[str, str]:
    """Mit ganzem Pfad: Ein Dateiname mit einem Strich am Anfang waere sonst selbst ein Schalter."""
    return VORLAGEN_SCHALTER, str(vorlage.absolute())


def _bild_preis(prompt: str) -> float:
    return _preis_fragen(_bild_argumente("cost", prompt))


def _bild_preis_mit(prompt: str, vorlage: Path) -> float:
    return _preis_fragen(_bild_argumente("cost", prompt, *_mit_vorlage(vorlage)))


def _preis_fragen(argumente: list[str]) -> float:
    code, text = hf._lauf(argumente, hf.ZEIT_KURZ_S)
    daten = hf._json(text)
    if code != 0 or not isinstance(daten, dict):
        raise hf.HfFehler(SATZ_PREIS)
    return daten.get("credits")         # ob das ein Preis ist, prueft ``_Beschaffung._bezahlbar``


def _bild_bestellen(prompt: str) -> tuple[str | None, str | None]:
    """KOSTET CREDITS, siehe ``_bestellen``."""
    return _bestellen(_bild_argumente("create", prompt, "--wait"))


def _bild_bestellen_mit(prompt: str, vorlage: Path) -> tuple[str | None, str | None]:
    """KOSTET CREDITS, siehe ``_bestellen``. Laesst sich die Vorlage nicht lesen, ist sicher nichts bestellt."""
    try:
        with vorlage.open("rb"):
            pass
    except OSError:
        raise hf.HfFehler("Das Vorlagenbild ist nicht lesbar.") from None
    return _bestellen(_bild_argumente("create", prompt, *_mit_vorlage(vorlage), "--wait"))


def _bestellen(argumente: list[str]) -> tuple[str | None, str | None]:
    """KOSTET CREDITS. Wie ``hf.bestellen``, wartet aber auf das Bild. Laeuft das Programm einmal, ist jeder Fehler
    ``HfUnklar``: Der Auftrag kann angekommen sein."""
    hf.programm()
    try:
        _, text = hf._lauf(argumente, BILD_ZEITLIMIT_S)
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


def _vorlagen_moeglich() -> bool | None:
    """Ob die Hilfe des Bestellbefehls den Schalter fuer ein Vorlagenbild nennt; ``None``, wenn sie nicht zu haben ist.
    Bestellt nichts."""
    try:
        code, text = hf._lauf(["generate", "create", BILD_MODELL, "--help"], hf.ZEIT_KURZ_S)
    except Exception:  # noqa: BLE001 - ohne Antwort gilt er als unbekannt
        return None
    if code != 0 or not text.strip():
        return None
    return re.search(rf"(?<![\w-]){re.escape(VORLAGEN_SCHALTER)}(?![\w-])", text) is not None


def schalter_satz(moeglich: bool | None) -> str:
    """Warum nach dieser Antwort von ``vorlagen_moeglich`` nichts bestellt wird; leer, wenn es geht."""
    if moeglich:
        return ""
    return SATZ_KEINE_ANTWORT if moeglich is None else SATZ_KEIN_SCHALTER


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
            and _zeit_gilt(eintrag["zeit"]) and _DATEI.fullmatch(eintrag["datei"]) is not None
            and ("zuerst" not in eintrag or _pruefsumme_gilt(eintrag["zuerst"]))
            and (_NEUE_FELDER.isdisjoint(eintrag) or _neue_felder_gelten(eintrag)))


def _neue_art(eintrag: dict) -> bool:
    return "stil" in eintrag


def _neue_felder_gelten(eintrag: dict) -> bool:
    """Hat ein Eintrag eines dieser Felder, braucht er alle: Ohne ``stil`` gaelte er als alt und wuerde neu bestellt.
    Und sein ``motiv`` ist der Schluessel aus ihnen, sonst faende ihn niemand."""
    dauer, szene = eintrag.get("dauer_s"), eintrag.get("szene")
    return (all(isinstance(eintrag.get(feld), str) and eintrag[feld] for feld in ("stil", "text"))
            and (eintrag.get("vorlage") == "" or _pruefsumme_gilt(eintrag.get("vorlage")))
            and type(dauer) is int and dauer >= 0 and type(szene) is int and szene >= 1
            and eintrag["motiv"] == bildmotive.schluessel(eintrag["text"], eintrag["stil"], eintrag["vorlage"], dauer))


def _pruefsumme_gilt(wert: object) -> bool:
    return isinstance(wert, str) and bildmotive.PRUEFSUMME.fullmatch(wert) is not None


def _vorlage_gilt(vorlage: object) -> bool:
    """Eine feste Vorlage des Betreibers hat kein Motiv, eine bestellte immer: Ohne es faende das Bild, das Vorlage
    wurde, seinen eigenen Auftrag nicht mehr. Die Datei liegt im Ordner ``medien``, nirgends sonst."""
    if vorlage is None:
        return True
    if not isinstance(vorlage, dict) or not {"motiv", "datei", "pruefsumme", "fest"} <= vorlage.keys():
        return False
    motiv, datei, fest = vorlage["motiv"], vorlage["datei"], vorlage["fest"]
    return (isinstance(fest, bool) and fest == (motiv is None)
            and (fest or isinstance(motiv, str) and _SCHLUESSEL.fullmatch(motiv) is not None)
            and isinstance(datei, str) and _DATEI.fullmatch(datei) is not None and datei.endswith(".jpg")
            and all(_pruefsumme_gilt(vorlage[feld]) for feld in ("pruefsumme", "zuerst") if feld in vorlage))


def _hinweise_gelten(hinweise: object) -> bool:
    return isinstance(hinweise, dict) and all(
        isinstance(je_art, dict) and all(art in VERSUCHE and isinstance(saetze, list)
                                         and all(isinstance(satz, str) for satz in saetze)
                                         for art, saetze in je_art.items())
        for je_art in hinweise.values())


def _film_gilt(film: object) -> bool:
    return film is None or isinstance(film, str) and _KENNUNG.fullmatch(film) is not None


def _buch_gilt(buch: dict) -> bool:
    return (buch.get("version") in BUCH_VERSIONEN and isinstance(buch.get("bestellungen"), list)
            and _film_gilt(buch.get("film")) and _hinweise_gelten(buch.get("hinweise"))
            and all(map(_eintrag_gilt, buch["bestellungen"])) and _vorlage_gilt(buch.get("vorlage"))
            and buch["version"] >= _version_fuer(buch))


def _buch_lesen(lauf: Lauf) -> dict:
    """Das Bestellbuch, ein leeres nur, wenn es noch keines gibt. Ein kaputtes ist ``LaufFehler``: Sonst wuerde
    vergessen, was schon bezahlt ist."""
    try:
        buch = lauf.lesen_json(BUCH_DATEI)
    except LaufFehler:
        raise LaufFehler(SATZ_BUCH) from None
    if buch is None:
        return {"version": 1, "bestellungen": [], "hinweise": {}}
    if _buch_gilt(buch):
        return buch
    raise LaufFehler(SATZ_BUCH)


def _version_fuer(buch: dict) -> int:
    neu = buch.get("vorlage") is not None or any(map(_neue_art, buch["bestellungen"]))
    return BUCH_VERSION if neu else 1


def _buch_schreiben(lauf: Lauf, buch: dict) -> None:
    """Nur hier wird das Buch geschrieben. Ohne etwas von der neuen Art hat es genau die Form der Version 1. Was sich
    danach nicht mehr lesen liesse, ist ``LaufFehler``, bevor etwas geschrieben oder bestellt ist."""
    version = _version_fuer(buch)
    neu = {feld: wert for feld, wert in buch.items() if feld != "vorlage" or version > 1} | {"version": version}
    if not _buch_gilt(neu):
        raise LaufFehler(SATZ_EINTRAG)
    lauf.schreiben_json(BUCH_DATEI, neu)


def vorlage(lauf: Lauf) -> dict | None:
    """Das Vorlagenbild des Films, wie es im Buch steht; ob seine Datei noch dieselbe ist, prueft, wer sie nimmt."""
    return _buch_lesen(lauf).get("vorlage")


def _schluessel_im_buch(buch: dict, text: str, stil: bildmotive.Stil, bezug: str | None) -> tuple[str, str]:
    """Schluessel und Rolle (``bildmotive.ROLLEN``) eines Motivs; ``bezug`` ist die Pruefsumme des Bezugsbildes. Das
    Bild, das Vorlage wurde, behaelt den Schluessel, unter dem es bestellt ist, sonst wuerde es noch einmal bezahlt."""
    if bezug is not None:
        if not bezug:                       # eine Datei, die sich nicht lesen liess: nie der Schluessel ohne Vorlage
            raise ValueError("Dem Bezugsbild fehlt seine Pruefsumme.")
        return bildmotive.schluessel(text, stil.name, bezug), "bezug"
    ohne, eigene = bildmotive.schluessel(text, stil.name, ""), buch.get("vorlage")
    if eigene is None or eigene["motiv"] == ohne:
        return ohne, "vorlage"
    return bildmotive.schluessel(text, stil.name, _erste_summe(eigene)), "mit_vorlage"


def _summe(buch: dict) -> float:
    return sum(eintrag["preis"] for eintrag in buch["bestellungen"] if eintrag["zustand"] != NICHT_BESTELLT)


def ausgegeben(lauf: Lauf) -> float:
    """Credits aller Bestellungen, von denen nicht sicher ist, dass sie nie abgingen."""
    return _summe(_buch_lesen(lauf))


def gehoert_zu(eintrag: dict, einschub: dict) -> bool:
    """Gilt dieser Eintrag fuer den Einschub? Ein Bild haengt nur am Motiv, auch als Startbild. Aeltere Buecher fuehren
    ein Startbild unter dem Schluessel seines Clips; dort zeigt der Auftragstext, zu welchem Motiv es gehoert.

    Ein Einschub mit ``EINSCHUB_SCHLUESSEL`` trifft nur Eintraege der neuen Art, jeder andere nur alte."""
    eigener = einschub.get(EINSCHUB_SCHLUESSEL)
    if eigener is not None or _neue_art(eintrag):
        return _neue_art(eintrag) and eintrag["motiv"] == eigener
    if eintrag["art"] == "clip":
        return eintrag["motiv"] == mischung.motiv_schluessel(einschub)
    return (eintrag["motiv"] in (mischung.bild_schluessel(einschub), mischung.motiv_schluessel(einschub))
            or eintrag["prompt"].startswith(f"{mischung.satzende(einschub['motiv'])} {BILD_STIL}"))


def _vorlage_ist_muster(buch: dict, vorlage: dict) -> bool:
    """Ein echtes Bild kann denselben Schluessel haben wie das Muster davor, darum zaehlt auch die Pruefsumme."""
    return any(e["weg"] == "muster" and (e["motiv"], e["pruefsumme"]) == (vorlage["motiv"], vorlage["pruefsumme"])
               for e in buch["bestellungen"])


def _muster_streichen(buch: dict) -> bool:
    """Nimmt die Muster eines Trockenlaufs aus den bestellten Bildern, samt einer Vorlage, die eines ist: In einem
    echten Lauf zaehlen sie nie. ``True``, wenn es welche gab."""
    muster = [e for e in buch["bestellungen"] if _neue_art(e) and e["weg"] == "muster"]
    if muster:
        if buch.get("vorlage") is not None and _vorlage_ist_muster(buch, buch["vorlage"]):
            buch["vorlage"] = None
        buch["bestellungen"] = [e for e in buch["bestellungen"] if not any(e is m for m in muster)]
    return bool(muster)


def _erste_summe(eintrag: dict) -> str:
    """Die Pruefsumme, mit der ein Bild zuerst bestand oder im Lauf lag; leer, wenn es das nie tat. Auch fuer die
    Vorlage: Nur diese zaehlt fuer Schluessel."""
    return eintrag.get("zuerst") or eintrag["pruefsumme"]


def _noch_einmal_holen(eintrag: dict) -> dict:
    """Die Felder eines bezahlten Eintrags, der bestanden hatte und dessen Datei nicht mehr da ist."""
    felder = {"zustand": BESTELLT, "ladeversuche": 0, "pruefsumme": "", "war_bestanden": True}
    erste = _erste_summe(eintrag) if _neue_art(eintrag) else ""
    return felder | ({"zuerst": erste} if erste else {})


def _bestellte_vorlage(buch: dict) -> dict | None:
    """Die Vorlage, zu der das erste bestandene Bild wird, das ohne Vorlagenbild entstand; ``None`` ohne so eines."""
    erstes = next((e for e in buch["bestellungen"]
                   if _neue_art(e) and e["vorlage"] == "" and e["zustand"] == BESTANDEN and _erste_summe(e)), None)
    return None if erstes is None else {"motiv": erstes["motiv"], "datei": erstes["datei"],
                                        "pruefsumme": _erste_summe(erstes), "fest": False}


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


def _ausgeschoepft(lauf: Lauf, buch: dict, andere: Fassungen) -> bool:
    """Hat der Film seine Obergrenze erreicht? Dann laesst sich nichts mehr bestellen, was immer es kostet. Ohne
    Credits hat er keine."""
    return 0 < lauf.daten.credits <= _film_summe(buch, andere)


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


def _sperrende(buch: dict, andere: Fassungen, m: _Bildmotiv) -> list[dict]:
    """Die Auftraege des Films zu diesem Motivtext, die offen oder gescheitert sind, gleich unter welchem Schluessel:
    Ein anderer Bezug oder eine andere Szene gibt denselben Text nicht noch einmal frei."""
    text = bildmotive.einheitlich(m.einschub["motiv"])
    return [e for e in _film(buch, andere) if _neue_art(e) and e["text"] == text and e["zustand"] in SPERREND]


def _abwandlung(eintrag: dict) -> bool:
    """Wurde dieses Bild als Aenderung eines Bezugsbildes bestellt? Das sagt sein Auftragstext: Unter demselben
    Schluessel kann es spaeter auch eine Szene ohne Bezug zeigen."""
    return eintrag["prompt"].startswith(bildmotive.BEZUG_SATZ)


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
        if art == "clip":
            return self.schluessel
        eigener = self.einschub.get(EINSCHUB_SCHLUESSEL)
        return eigener if eigener is not None else mischung.bild_schluessel(self.einschub)


@dataclass(frozen=True)
class _Bildmotiv(_Motiv):
    """Ein Motiv des Bildfilms, immer ein Bild vom Bilddienst. ``summe`` ist die Pruefsumme des Bildes, das bei der
    Bestellung mitgeht, ``mitgeben`` seine Datei. Beides fehlt nur in der Rolle ``vorlage`` mit Absicht: Ohne die Datei
    wird in den anderen Rollen nicht bestellt."""

    stil: bildmotive.Stil
    rolle: str
    summe: str
    mitgeben: Path | None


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
        _buch_schreiben(self.lauf, self.buch)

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
                    eintrag.update(_noch_einmal_holen(eintrag))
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

    def vorlage_uebernehmen(self) -> None:
        """Hat dieses Buch noch keine Vorlage, gilt die einer anderen Fassung, aber nie ein Muster. Das muss vor dem
        ersten ``_schluessel_im_buch`` geschehen. Fehlt ihre Datei oder ist sie beschaedigt, auch die der eigenen, kommt
        sie von dort, wo sie mit derselben Pruefsumme noch liegt. Gibt es sie nirgends, bleibt der Eintrag ohne sie:
        Dann haelt der Lauf daran an, statt eine zweite zu bestellen."""
        eigene = self.buch.get("vorlage")
        if eigene is not None:
            if not _unversehrt(self.lauf, eigene) and (roh := self._vorlagenbild(eigene)) is not None:
                self._vorlage_ablegen(eigene, roh)
            return
        gefunden = [(v, self._vorlagenbild(v)) for _, buch in self.andere or []
                    if (v := buch.get("vorlage")) is not None and not _vorlage_ist_muster(buch, v)]
        if gefunden:
            self._vorlage_ablegen(*next((paar for paar in gefunden if paar[1] is not None), gefunden[0]))

    def vorlage_nachtragen(self) -> None:
        """Hat der Film noch keine Vorlage, wird es sein erstes bestandenes Bild, das ohne Vorlagenbild entstand; auch
        dann, wenn das Programm gleich nach dem Urteil starb."""
        if self.buch.get("vorlage") is not None:
            return
        if (neue := _bestellte_vorlage(self.buch)) is not None:
            self.buch["vorlage"] = neue
            self.sichern()

    def _vorlagenbild(self, gesucht: dict) -> bytes | None:
        """Das Bild mit genau der Pruefsumme dieser Vorlage, als Vorlage oder Eintrag, erst hier, dann in den anderen
        Fassungen."""
        for wo, buch in [(self.lauf, self.buch), *(self.andere or [])]:
            for traeger in (buch.get("vorlage"), *buch["bestellungen"]):
                if traeger is not None and traeger["pruefsumme"] == gesucht["pruefsumme"]:
                    if (roh := _inhalt(wo, traeger)) is not None:
                        return roh
        return None

    def _vorlage_ablegen(self, neue: dict, roh: bytes | None) -> None:
        """Immer unter ``VORLAGE_DATEI``: Die Datei eines Eintrags gehoert ihm, er kann sie mit anderen Bytes neu
        laden. Erst die Datei, dann das Buch: Stirbt das Programm dazwischen, wird sie noch einmal geholt."""
        if roh is not None:
            with _ablage():
                self.lauf.pfad(MEDIEN_ORDNER).mkdir(exist_ok=True)
                sichtpruefung.datei_ablegen(roh, self.lauf.pfad(VORLAGE_DATEI))
        self.buch["vorlage"] = neue | {"datei": VORLAGE_DATEI}
        self.sichern()

    def _eintrag_uebernehmen(self, m: _Motiv, anderer: Lauf, fremd: dict) -> None:
        if _neue_art(fremd):
            self.vorlage_uebernehmen()
        eigener = next((e for e in self.buch["bestellungen"] if _derselbe(e, fremd)), None)
        if (eigener is not None and eigener["zustand"] == BESTANDEN
                or fremd["weg"] == "lokal" and self.fertig(m, fremd["art"]) is not None):
            return
        roh = _inhalt(anderer, fremd) if fremd["zustand"] == BESTANDEN else None
        neu = dict(fremd)
        if fremd["zustand"] == BESTANDEN and roh is None:
            if fremd["weg"] == "lokal":
                return
            neu |= _noch_einmal_holen(fremd)
        if eigener is not None:
            if neu["zustand"] == BESTELLT:              # derselbe Auftrag, noch offen oder hier schon verworfen
                eigener["nummer"] = eigener["nummer"] or neu["nummer"]
                if _neue_art(eigener):                  # was dort dazukam, gilt fuer den Auftrag, nicht fuer die Datei
                    eigener.update({feld: wert for feld, wert in neu.items()
                                    if feld not in eigener and feld != "war_bestanden"})
                    self.sichern()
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
        neue_felder = {} if not isinstance(m, _Bildmotiv) else {
            "stil": m.stil.name, "vorlage": m.summe, "dauer_s": 0, "szene": m.nr,
            "text": bildmotive.einheitlich(m.einschub["motiv"])}
        return {"motiv": m.name(art), "art": art, "weg": weg, "zustand": BESTELLT, "preis": preis, "nummer": None,
                "zeit": self.q.jetzt().astimezone(UTC).isoformat(timespec="seconds"), "prompt": prompt,
                "modell": {"bild": BILD_MODELL, "clip": hf.MODELL}[art] if weg == "bezahlt" else "", "grund": "",
                "ladeversuche": 0, "pruefsumme": "",
                "datei": self._freie_datei(m, art)} | neue_felder

    def aufnehmen(self, eintrag: dict) -> None:
        self.buch["bestellungen"].append(eintrag)
        self.sichern()

    def _setzen(self, eintrag: dict, **felder: Any) -> None:
        eintrag.update(felder)
        self.sichern()
        self.lauf.protokoll("medium", **{feld: eintrag[feld] for feld in ("motiv", "weg", "zustand", "preis", "grund")},
                            medium=eintrag["art"])

    def _text(self, m: _Motiv, feld: str, stil: str) -> str:
        if isinstance(m, _Bildmotiv):
            return self._unvergeben(bildmotive.auftrag(m.einschub[feld], m.stil, m.rolle), ZWEITER_VERSUCH)
        return self._unvergeben(f"{mischung.satzende(m.einschub[feld])} {stil}", ZUSATZ)

    def _unvergeben(self, prompt: str, zusatz: str) -> str:
        vergeben = {e["prompt"] for e in _film(self.buch, self.andere or [])}
        while prompt in vergeben:
            prompt += zusatz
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
        if not gehoert_zu(eintrag, m.einschub):         # spaeter faende ihn niemand, und es wuerde neu bestellt
            raise LaufFehler(SATZ_EINTRAG)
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
            mangel = sichtpruefung.bild_zurichten(roh, ziel, dunkel=isinstance(m, _Bildmotiv) and m.stil.dunkel)
            if mangel is not None:
                return [mangel]
            if isinstance(m, _Bildmotiv):       # verglichen wird nur mit frueheren Versuchen desselben Motivs
                versuche = _versuche(self.buch, m.einschub, "bild")
                frueher = itertools.takewhile(lambda e: e is not eintrag, versuche)
                return sichtpruefung.bild_maengel(ziel, None if _abwandlung(eintrag) else m.einschub["motiv"],
                                                  [self.lauf.pfad(e["datei"]) for e in frueher], self.q.augen,
                                                  sichtpruefung.SATZ_WIE_DER_ERSTE)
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
        nur_bezahlt = isinstance(m, _Bildmotiv)         # die Bilderzeugung am PC nimmt kein Vorlagenbild
        hoechstens = VERSUCHE_BILDFILM if nur_bezahlt else VERSUCHE_MAX
        while (self.fertig(m, "bild") is None and len(_versuche(self.buch, m.einschub, "bild")) < hoechstens
               and (m.schluessel, "bild") not in self._ungeprueft):
            if not (self._bild_bezahlt(m) or not nur_bezahlt and self._bild_lokal(m)):
                break
        return self.fertig(m, "bild") is not None

    def _bild_bezahlt(self, m: _Motiv) -> bool:
        """``True``, wenn das ein Versuch war. Ein zweites Bild wird nur bezahlt, wenn das erste nichts taugte: nicht,
        solange es offen ist, nicht, wenn es einmal bestanden hat und nur seine Datei weg ist, und auch nicht, wenn der
        Bilddienst es nicht erfuellen konnte, denn das kann eine Ablehnung gewesen sein. Im Bildfilm gilt das fuer den
        Motivtext im ganzen Film, gleich zu welchem Schluessel."""
        if not self.bezahlt or any(e["weg"] == "bezahlt"
                                   and (e["zustand"] in (BESTELLT, BESTANDEN, GESCHEITERT) or e.get("war_bestanden"))
                                   for e in _versuche(self.buch, m.einschub, "bild")):
            return False
        vorlage = m.mitgeben if isinstance(m, _Bildmotiv) else None
        if isinstance(m, _Bildmotiv) and (vorlage is None and m.rolle != "vorlage"
                                          or _sperrende(self.buch, self.andere or [], m)):
            return False
        prompt = self._text(m, "motiv", BILD_STIL)
        if vorlage is None:
            bestellung = self._bezahlen(m, "bild", prompt, lambda: self.q.bild_preis(prompt),
                                        lambda: self.q.bild_bestellen(prompt))
        else:
            bestellung = self._bezahlen(m, "bild", prompt, lambda: self.q.bild_preis_mit(prompt, vorlage),
                                        lambda: self.q.bild_bestellen_mit(prompt, vorlage))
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
                self.muster_eintragen(m, art, self.q.muster_clip if art == "clip" else
                                      lambda ziel, i=i: ziel.write_bytes(self.q.muster_bild(i)))

    def muster_eintragen(self, m: _Motiv, art: str, zeichnen: Callable[[Path], object]) -> None:
        eintrag = self.eintrag(m, art, "muster")
        ziel = self.lauf.pfad(eintrag["datei"])
        with _ablage():
            zeichnen(ziel)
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


# --- Bilder des Bildfilms ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Szenenbild:
    """Was eine Szene des Bildfilms zeigt. ``art``: ``bestand``, ``bestellt`` oder ``ersatz``; ``grund`` ist leer oder
    der Satz, warum es ein Ersatz ist. Ohne ``datei`` gibt es fuer die Szene kein Bild."""

    datei: str | None
    art: str
    grund: str


class _Gesehen(NamedTuple):
    """Eine Szene, wie ``_Bildfilm.sehen`` sie findet: ihr Motiv (``None`` bei einem Bild des Bestands und wenn das
    Bezugsbild fehlt, dann steht kein Schluessel fest), die Pruefsumme ihres Bildes fuer andere Schluessel und das Bild
    selbst."""

    motiv: _Bildmotiv | None
    summe: str | None
    bild: Szenenbild


def wieder_offen(stand: dict) -> list[int]:
    """Die Szenen eines Bildfilms, die noch zu bauen sind: ohne Clip, und jede, die sich auf eine solche bezieht, auch
    ueber mehrere Stufen. Ihr Bild haengt am Bild der anderen. Ein Bezug zeigt immer auf eine fruehere Szene."""
    offen: list[int] = []
    for zeile in sorted(stand["szenen"], key=lambda zeile: zeile["nr"]):
        plan = (zeile["text"] or {}).get("bildplan") or {}
        if zeile["clip"] is None or plan.get("bezug_auf_szene") in offen:
            offen.append(zeile["nr"])
    return offen


class _Bildfilm:
    """Die Bilder eines Bildfilms nach Stand und Bestellbuch. Gelesen wird jedes Mal neu aus ``buch``: Jedes neue Bild
    kann Schluessel spaeterer Szenen aendern."""

    def __init__(self, lauf: Lauf, buch: dict, andere: Fassungen, stand: dict) -> None:
        self.lauf, self.buch, self.andere = lauf, buch, andere
        self.plaene = {zeile["nr"]: zeile["text"]["bildplan"] for zeile in stand["szenen"] if zeile["text"] is not None}
        offene = [nr for nr in wieder_offen(stand) if nr in self.plaene]
        self.offene = [nr for nr in offene if self.text(nr) is not None]
        # Gebaute Szenen mit Motiv als Text, mit deren Bild ein offenes Bildpaar beginnt, auch eines aus dem Bestand
        self._paarbezuege = sorted({
            bezug for nr in offene if self.plaene[nr].get("bewegung") == "bildpaar"
            and (bezug := self.plaene[nr].get("bezug_auf_szene")) in self.plaene and bezug not in offene
            and self.text(bezug) is not None})
        vorgabe = vorgaben(lauf)
        self.stil, self.feste_vorlage = bildmotive.stil_von(vorgabe, BILD_STIL), vorgabe.get("vorlage")

    def text(self, nr: int) -> str | None:
        return self.plaene[nr]["motiv"].get("text")

    def bezug(self, nr: int) -> int | None:
        """Nur bei einem Motiv als Text: Ein Bild des Bestands haengt an keinem anderen."""
        return self.plaene[nr].get("bezug_auf_szene") if self.text(nr) is not None else None

    def reihe(self) -> list[int]:
        """Die offenen Szenen in der Reihenfolge der Bestellung: erst die ohne Bezug."""
        return sorted(self.offene, key=lambda nr: (self.bezug(nr) is not None, nr))

    def ohne_bild(self) -> list[int]:
        """Die offenen Szenen ohne Bezug, denen ihr eigenes Bild fehlt; sie brauchen die Vorlage."""
        return [nr for nr in self.reihe() if self.bezug(nr) is None and self.sehen(nr).bild.art == "ersatz"]

    def vorlagenbild(self) -> str | None:
        """Die Datei der Vorlage, wenn sie noch die bestellte ist: mit ihrer Pruefsumme oder neu geladen aus ihrem
        Auftrag."""
        vorlage = self.buch.get("vorlage")
        if vorlage is None or _unversehrt(self.lauf, vorlage):
            return None if vorlage is None else vorlage["datei"]
        return next((e["datei"] for e in self.auftraege_der_vorlage(self.buch)
                     if e["zustand"] == BESTANDEN and _unversehrt(self.lauf, e)), None)

    def auftraege_der_vorlage(self, buch: dict) -> list[dict]:
        motiv = self.buch["vorlage"]["motiv"]
        return [e for e in buch["bestellungen"] if _neue_art(e) and motiv is not None and e["motiv"] == motiv
                and e["zustand"] != NICHT_BESTELLT]

    def kette(self, nr: int) -> list[int]:
        """Die Szenen, auf die sich diese bezieht, die erste zuerst, am Ende sie selbst."""
        kette = [nr]
        while kette[0] in self.plaene and (davor := self.bezug(kette[0])) is not None:
            kette.insert(0, davor)
        return kette

    def sehen(self, nr: int) -> _Gesehen:
        gesehen = _Gesehen(None, None, Szenenbild(None, "ersatz", SATZ_NOCH_NICHT))
        for eine in self.kette(nr):
            if eine in self.plaene:
                gesehen = self._ansehen(eine, gesehen)
        return gesehen

    def _ansehen(self, nr: int, davor: _Gesehen) -> _Gesehen:
        """``davor`` ist die Szene, auf die sich diese bezieht."""
        text, bezug = self.text(nr), self.bezug(nr)
        if text is None:
            eintrag = _bestandseintrag(self.buch, self.plaene[nr]["motiv"]["bestand"])
            da = eintrag is not None and _unversehrt(self.lauf, eintrag)
            return _Gesehen(None, None if eintrag is None else _erste_summe(eintrag) or None,
                            Szenenbild(eintrag["datei"] if da else None, "bestand", ""))
        ersatz = self.vorlagenbild() if bezug is None else davor.bild.datei
        if bezug is not None and davor.summe is None:
            return _Gesehen(None, None, Szenenbild(ersatz, "ersatz", SATZ_BEZUG_FEHLT.format(nr=bezug)))
        schluessel, rolle = _schluessel_im_buch(self.buch, text, self.stil, davor.summe if bezug is not None else None)
        if rolle == "vorlage":
            summe, mitgeben = "", None
        elif rolle == "bezug":              # nie der Ersatz: Geaendert wuerde ein anderes Bild als gemeint
            summe, mitgeben = davor.summe, None if davor.bild.art == "ersatz" else ersatz
        else:
            summe, mitgeben = _erste_summe(self.buch["vorlage"]), ersatz
        einschub = {"art": "bild", "motiv": text, EINSCHUB_SCHLUESSEL: schluessel}
        m = _Bildmotiv(schluessel, nr, einschub, nr in self.offene, False, True, self.stil, rolle, summe,
                       None if mitgeben is None else self.lauf.pfad(mitgeben))
        eintrag = _fertig(self.lauf, self.buch, m.einschub, "bild")
        if eintrag is not None:
            return _Gesehen(m, _erste_summe(eintrag), Szenenbild(eintrag["datei"], "bestellt", ""))
        if rolle == "vorlage" and ersatz is not None:       # die Vorlage ist sein Bild, auch ohne den eigenen Auftrag
            return _Gesehen(m, _erste_summe(self.buch["vorlage"]), Szenenbild(ersatz, "bestellt", ""))
        einmal_da = next(filter(None, (_erste_summe(e) for e in _versuche(self.buch, m.einschub, "bild"))), None)
        return _Gesehen(m, einmal_da, Szenenbild(ersatz, "ersatz", self._grund(m, bezug)))

    def gebaut(self, nr: int) -> Szenenbild:
        """Was eine gebaute Szene mit Motiv als Text vermutlich zeigt, wenn der Vermerk des Baus fehlt: ihr eigenes
        Bild, wenn es nach seinem Eintrag einmal bestanden hatte."""
        m, _, bild = self.sehen(nr)
        da = None if m is None or bild.art != "ersatz" else next(
            (e for e in _versuche(self.buch, m.einschub, "bild")
             if e["zustand"] == BESTANDEN or e.get("war_bestanden")), None)
        return bild if da is None else Szenenbild(da["datei"], "bestellt", "")

    def _grund(self, m: _Bildmotiv, bezug: int | None) -> str:
        """Der letzte Hinweis des Motivs."""
        offene = [e for e in _sperrende(self.buch, self.andere, m) if e["zustand"] == BESTELLT]
        if offene and all(e["nummer"] is None for e in offene):
            return SATZ_NICHT_ZU_FINDEN
        gruende = _gruende_liste(self.buch, m, "bild") or [
            _JE_ZUSTAND[e["zustand"]] for e in _sperrende(self.buch, self.andere, m)]
        if gruende:
            return gruende[-1]
        if bezug is not None and m.mitgeben is None:
            return SATZ_BEZUG_FEHLT.format(nr=bezug)
        return SATZ_REST if _ausgeschoepft(self.lauf, self.buch, self.andere) else SATZ_NOCH_NICHT

    def aus_eintrag(self, eintrag: dict) -> _Bildmotiv:
        """Das Motiv eines Auftrags, den gerade keine Szene unter seinem Schluessel verlangt. Es dient nur dazu, ihn zu
        holen und zu pruefen; bestellt wird damit nie etwas."""
        rolle = "bezug" if _abwandlung(eintrag) else "mit_vorlage"
        einschub = {"art": "bild", "motiv": eintrag["text"], EINSCHUB_SCHLUESSEL: eintrag["motiv"]}
        return _Bildmotiv(eintrag["motiv"], eintrag["szene"], einschub, True, False, True, self.stil, rolle,
                          eintrag["vorlage"], None)

    def offen(self, nr: int) -> bool:
        """Laesst sich fuer das Bild dieser Szene noch etwas tun: bestellen, nachsehen oder noch einmal holen? Was nur
        eine andere Fassung hat, zaehlt als offen."""
        gesehen, bezug = self.sehen(nr), self.bezug(nr)
        m = gesehen.motiv
        if gesehen.bild.art == "bestellt":
            return False
        if m is not None:
            versuche = _versuche_im_film(self.lauf, self.buch, self.andere, m.einschub, "bild")
            zustaende = {e["zustand"] for e in [*versuche, *_sperrende(self.buch, self.andere, m)]}
            if zustaende & {BESTELLT, BESTANDEN}:
                return True
            if (GESCHEITERT in zustaende or len(versuche) >= VERSUCHE_BILDFILM
                    or any(e.get("war_bestanden") for e in versuche)):
                return False
        if bezug is not None:
            return self.sehen(bezug).bild.art != "ersatz" or (
                self.offen(bezug) if bezug in self.offene else self.ladbar(bezug))
        if self.buch.get("vorlage") is not None or self.feste_vorlage is not None:
            return True
        erste = self.reihe()[0]
        return nr == erste or self.offen(erste)

    def ladbar(self, nr: int) -> bool:
        """Kann das Bild dieser Szene noch kommen, ohne dass es jemand bestellt? Es hatte bestanden und ist weg, oder
        ein Auftrag zu ihrem Text ist offen und hat eine Nummer: Daran haelt ``steht_aus`` den Lauf."""
        if self.verloren(nr):
            return True
        gesehen = self.sehen(nr) if nr in self.plaene else None
        return gesehen is not None and gesehen.motiv is not None and gesehen.bild.art == "ersatz" and any(
            e["zustand"] == BESTELLT and e["nummer"] is not None
            for e in _sperrende(self.buch, self.andere, gesehen.motiv))

    def verloren(self, nr: int) -> bool:
        """Hatte das Bild dieser Szene bestanden, und steht noch aus, ob es sich wieder holen laesst?"""
        m = self.sehen(nr).motiv if nr in self.plaene else None
        return m is not None and any(e["zustand"] == BESTANDEN or e["zustand"] == BESTELLT and e.get("war_bestanden")
                                     for e in _versuche(self.buch, m.einschub, "bild"))

    def ladbare_davor(self, nr: int) -> Iterator[int]:
        """Die gebauten Szenen, an deren Bild diese haengt und deren Bild noch kommen kann; die erste zuerst. Gefragt
        wird erst, wenn die vorige geladen ist: Der Schluessel haengt an ihrem Bild."""
        return (davor for davor in self.kette(nr)[:-1] if davor not in self.offene and self.ladbar(davor))

    def verlorene_paarbilder(self) -> list[int]:
        """Die gebauten Bezugsszenen offener Bildpaare, deren Bild bestanden hatte, weg ist und vielleicht wiederkommt.
        War es schon beim Bau ein Ersatz, zaehlt es hier nicht."""
        return [nr for nr in self._paarbezuege if self.sehen(nr).bild.art == "ersatz" and self.verloren(nr)]


def bilder_beschaffen(lauf: Lauf, q: Quellen, *, mit_kosten: bool) -> None:
    """Beschafft im Bildfilm die Bilder zu den Motiven als Text, die offene Szenen brauchen: erst die Vorlage, allein,
    dann die uebrigen ohne Bezug, dann die Abwandlungen. Bestellt wird nur mit ``mit_kosten`` und einer Obergrenze
    ueber 0. Fehlt nur das Bild einer gebauten Szene, mit dem ein offenes Bildpaar beginnt, wird es geladen, nie
    bestellt. Was eine Szene danach zeigt, sagt ``szenenbild``.

    ``LaufFehler``, wenn es ohne Vorlage nicht weitergeht, wenn das Programm des Bilddienstes kein Vorlagenbild annimmt
    und wenn die Sichtpruefung nicht laufen kann: Sonst zeigte der Film still nur Ersatz. Im Trockenlauf entstehen in
    derselben Reihenfolge Musterbilder."""
    stand = lauf.stand()
    trocken = bool(stand.get("trocken"))
    buch = _buch_lesen(lauf)
    film = _Bildfilm(lauf, buch, [], stand)
    if not film.offene and not film.verlorene_paarbilder():
        return
    buch["film"] = _film_von(lauf, buch)
    andere, sperre = ([], "") if trocken else _fassungen(lauf, buch)
    film.andere = andere or []
    b = _Beschaffung(lauf, q, buch, andere, sperre, mit_kosten and lauf.daten.credits > 0 and not trocken)
    if trocken:
        _muster_zeichnen(b, film)
        return
    _vorhandenes_uebernehmen(b, film)
    arbeit, verlorene = any(map(film.offen, film.offene)), film.verlorene_paarbilder()
    if not arbeit and not verlorene and all(film.sehen(nr).bild.datei is not None for nr in film.offene):
        return
    try:
        b.bereit_fordern()
        for nr in verlorene:
            _noch_einmal_laden(b, film.sehen(nr).motiv)
        if arbeit and b.bezahlt and (satz := schalter_satz(b._fragen(q.vorlagen_moeglich))):
            raise LaufFehler(satz)
        if _vorlage_sichern(b, film):
            for nr in film.reihe():
                _bild_holen(b, film, nr)
    except PruefungFehlt as fehler:
        raise LaufFehler(f"{fehler} {sichtpruefung.ABHILFE.get(str(fehler), '')}".rstrip()) from None
    finally:
        b.sichern()


def _vorhandenes_uebernehmen(b: _Beschaffung, film: _Bildfilm) -> None:
    """Was der Film schon hat, auch in anderen Fassungen; kostet nichts und fragt nichts. Zu einem Motiv gehoeren hier
    auch offene und gescheiterte Auftraege mit demselben Text."""
    if _muster_streichen(b.buch):
        b.sichern()
    b.vorlage_nachtragen()
    if b.buch.get("vorlage") is None:           # eine beschaedigte eigene wird erst neu geladen, siehe _vorlage_sichern
        b.vorlage_uebernehmen()
    # der Reihe nach: Der Schluessel haengt am Bild der Bezugsszene
    davor = {gebaute for nr in film.offene for gebaute in film.ladbare_davor(nr)}
    for nr in sorted({*film.offene, *film.verlorene_paarbilder(), *davor}):
        m = film.sehen(nr).motiv
        if m is None:
            continue
        b.verlorene(m)
        text = bildmotive.einheitlich(m.einschub["motiv"])
        for anderer, buch in b.andere or []:
            for eintrag in buch["bestellungen"]:
                if (_neue_art(eintrag) and eintrag["text"] == text and eintrag["weg"] == "bezahlt"
                        and (eintrag["zustand"] in SPERREND
                             or eintrag["zustand"] != NICHT_BESTELLT and eintrag["motiv"] == m.schluessel)):
                    b._eintrag_uebernehmen(film.aus_eintrag(eintrag), anderer, eintrag)
        b.vorlage_nachtragen()


def _vorlage_sichern(b: _Beschaffung, film: _Bildfilm) -> bool:
    """Sorgt dafuer, dass die Vorlage da ist, wenn eine Szene ohne Bezug noch kein eigenes Bild hat. ``False``: Sie
    steht noch aus, dieser Durchgang bestellt nichts weiter. ``LaufFehler``, wenn es sie nicht gibt; ist das endgueltig,
    endet er mit einem der ``AUSWEGE``."""
    ohne_bild = film.ohne_bild()
    if not ohne_bild:
        return True
    if b.buch.get("vorlage") is None and film.feste_vorlage is not None:
        _feste_vorlage_ablegen(b, film.feste_vorlage)
    if b.buch.get("vorlage") is None:
        erste = ohne_bild[0]
        _bild_holen(b, film, erste)
        b.vorlage_nachtragen()
        if b.buch.get("vorlage") is not None:
            return True
        gesehen = film.sehen(erste)
        if any(e["zustand"] == BESTELLT for e in _sperrende(b.buch, film.andere, gesehen.motiv)):
            return False
        moeglich, grund = film.offen(erste), gesehen.bild.grund
        if moeglich and not b.bezahlt:
            if b.andere is None or _film_summe(b.buch, b.andere) < b.lauf.daten.credits:
                return False                # mit Erlaubnis ginge es noch
            grund = SATZ_REST
        raise _ohne_vorlage(b, SATZ_VORLAGE_FEHLT.format(grund=grund), grund,
                            endgueltig=not moeglich or grund == SATZ_REST)
    if film.vorlagenbild() is None:
        for anderer, buch in film.andere:       # steht ihr Auftrag nur dort, laesst er sich auch von hier laden
            for eintrag in film.auftraege_der_vorlage(buch):
                if eintrag["weg"] == "bezahlt":
                    b._eintrag_uebernehmen(film.aus_eintrag(eintrag), anderer, eintrag)
        for eintrag in film.auftraege_der_vorlage(b.buch):
            _noch_einmal_laden(b, film.aus_eintrag(eintrag))
        if film.vorlagenbild() is None:
            b.vorlage_uebernehmen()             # heilt sie aus einer anderen Fassung
        if film.vorlagenbild() is None and b.buch["vorlage"]["fest"] and film.feste_vorlage is not None:
            _feste_vorlage_ablegen(b, film.feste_vorlage)
        if film.vorlagenbild() is None:
            if any(e["zustand"] == BESTELLT for e in film.auftraege_der_vorlage(b.buch)):
                return False
            raise _ohne_vorlage(b, SATZ_VORLAGE_VERAENDERT, "", endgueltig=True)
    return True


def _ohne_vorlage(b: _Beschaffung, satz: str, grund: str, *, endgueltig: bool) -> LaufFehler:
    """Der Satz und wie es weitergeht. Den Ausweg nennt er nur, wenn Fortsetzen nichts mehr aendert. Solange eine
    andere Fassung nicht lesbar ist, steht das nicht fest, denn sie kann die Vorlage haben: Dann nennt er die."""
    if b.andere is None:
        return LaufFehler(f"{satz} {b.sperre}")
    if endgueltig:
        return LaufFehler(f"{satz} {SATZ_AUSWEG_CREDITS if grund == SATZ_REST else SATZ_AUSWEG}")
    return LaufFehler(f"{satz} {SATZ_DIENST_PRUEFEN}" if grund in AM_DIENST else satz)


def _feste_vorlage_ablegen(b: _Beschaffung, angabe: dict) -> None:
    """Die Vorlage des Betreibers, noch einmal gelesen und geprueft, dass sie dieselbe ist. Lag sie schon im Lauf, gilt
    fuer die Schluessel weiter ihre erste Pruefsumme."""
    alte = b.buch.get("vorlage")
    try:
        roh = bestand.roh({"name": "vorlage"} | angabe)
    except LaufFehler as fehler:
        if alte is None:
            raise
        raise LaufFehler(f"{SATZ_VORLAGE_VERAENDERT} {fehler}") from None     # der Satz dazu nennt die Abhilfe
    ziel = b.lauf.pfad(VORLAGE_DATEI)
    with _ablage():
        b.lauf.pfad(MEDIEN_ORDNER).mkdir(exist_ok=True)
        mangel = sichtpruefung.bild_zurichten(roh, ziel, einfarbig_erlaubt=True)
    if mangel is not None:
        raise LaufFehler(f"Vorlage: {mangel}")
    neue = {"motiv": None, "datei": VORLAGE_DATEI, "pruefsumme": _pruefsumme(ziel), "fest": True}
    if alte is not None and _erste_summe(alte) != neue["pruefsumme"]:
        neue["zuerst"] = _erste_summe(alte)
    b.buch["vorlage"] = neue
    b.sichern()


def _noch_einmal_laden(b: _Beschaffung, m: _Bildmotiv) -> None:
    """Holt ein Bild, das bestanden hatte und dessen Datei weg ist oder dessen Auftrag mit Nummer noch offen ist;
    bestellt wird hier nie."""
    b.verlorene(m)
    offen = [e for e in b._offene(m, "bild")
             if (e.get("war_bestanden") or e["nummer"] is not None) and id(e) not in b._nachgesehen]
    if offen:
        b.warten([(m, e) for e in offen])


def _bild_holen(b: _Beschaffung, film: _Bildfilm, nr: int) -> None:
    if film.sehen(nr).bild.art == "bestellt":
        return
    for davor in film.ladbare_davor(nr):        # die offenen waren schon dran, eine gebaute behaelt, was sie zeigt
        m = film.sehen(davor).motiv
        _noch_einmal_laden(b, m)
        _zum_text_nachsehen(b, film, m)
    m = film.sehen(nr).motiv
    if m is None:
        return
    b.buch["hinweise"].pop(m.schluessel, None)
    _zum_text_nachsehen(b, film, m)
    b.bild(m)


def _zum_text_nachsehen(b: _Beschaffung, film: _Bildfilm, m: _Bildmotiv) -> None:
    """Sieht nach offenen Auftraegen mit demselben Text zu einem anderen Bezug; bestellt wird hier nie."""
    text = bildmotive.einheitlich(m.einschub["motiv"])
    andere = [e for e in b.buch["bestellungen"] if _neue_art(e) and e["text"] == text and e["zustand"] == BESTELLT
              and e["motiv"] != m.schluessel and id(e) not in b._nachgesehen]
    if andere:
        b.warten([(film.aus_eintrag(e), e) for e in andere])


def _muster_zeichnen(b: _Beschaffung, film: _Bildfilm) -> None:
    """Trockenlauf: Musterbilder in der Reihenfolge der Bestellung, das erste wird Vorlage. Eine Abwandlung ist ihr
    Bezugsbild mit ein paar hellen Scheiben, damit auch der Trockenlauf ein Bildpaar zeigt."""
    if b.buch.get("vorlage") is not None and film.vorlagenbild() is None:
        b.buch["vorlage"] = None
    verlorene = film.verlorene_paarbilder()
    for nr in (*verlorene, *film.offene):
        if (m := film.sehen(nr).motiv) is not None:
            b.verlorene(m)
    b.sichern()
    if b.buch.get("vorlage") is None and film.feste_vorlage is not None:
        _feste_vorlage_ablegen(b, film.feste_vorlage)
    for nr in (*verlorene, *film.reihe()):
        b.vorlage_nachtragen()
        gesehen = film.sehen(nr)
        m = gesehen.motiv
        if m is None or gesehen.bild.art == "bestellt" or m.rolle == "bezug" and m.mitgeben is None:
            continue
        stellen = (film.plaene[nr].get("paar") or {}).get("stellen")
        roh = _muster_abwandlung(m.mitgeben, m.schluessel, stellen) if m.rolle == "bezug" else b.q.muster_bild(nr)
        b.muster_eintragen(m, "bild", lambda ziel, roh=roh: ziel.write_bytes(roh))
    b.vorlage_nachtragen()


def _muster_abwandlung(bezugsbild: Path, schluessel: str, stellen: int | None = None) -> bytes:
    """Das Bezugsbild mit hellen Scheiben, so viele, wie das Bildpaar der Szene ``stellen`` hat, sonst zwei oder drei;
    wo, folgt aus dem Schluessel. Jede liegt in ihrer Spalte, so beruehren sie sich nie, und ist klein genug, dass
    ``bildpaar`` sie als eine Stelle findet."""
    wuerfel = random.Random(schluessel)
    with _ablage(), Image.open(bezugsbild) as offen:
        bild = offen.convert("RGB")
    anzahl, r = stellen or wuerfel.choice((2, 3)), bild.width // 48
    stift, spalte = ImageDraw.Draw(bild), bild.width // anzahl
    for i in range(anzahl):
        x = i * spalte + wuerfel.randrange(2 * r, spalte - 2 * r)
        y = wuerfel.randrange(2 * r, bild.height - 2 * r)
        stift.ellipse((x - r, y - r, x + r, y + r), fill=(250, 250, 240))
    strom = io.BytesIO()
    bild.save(strom, "JPEG", quality=95)
    return strom.getvalue()


def szenenbild(lauf: Lauf, nr: int) -> Szenenbild:
    """Was diese Szene zeigt. Fehlt ihr bestelltes Bild, ist es ein Ersatz: das Bild der Szene, auf die sie sich
    bezieht, sonst die Vorlage des Films."""
    return _Bildfilm(lauf, _buch_lesen(lauf), [], lauf.stand()).sehen(nr).bild


def gebaute_bilder(lauf: Lauf) -> dict[int, Szenenbild]:
    """Je gebauter Szene mit Motiv als Text, womit sie gebaut ist: nach dem Vermerk des Baus, ohne ihn nach dem
    Bestellbuch. Anders als bei ``szenenbild`` aendert eine Datei, die inzwischen fehlt, daran nichts. Szenen, die noch
    oder wieder zu bauen sind, stehen nicht darin."""
    stand = lauf.stand()
    offen = wieder_offen(stand)
    bilder = {zeile["nr"]: _vermerkt(lauf, zeile["clip"]["datei"]) for zeile in stand["szenen"]
              if zeile["nr"] not in offen and "text" in zeile["text"]["bildplan"]["motiv"]}
    if None not in bilder.values():
        return bilder
    film = _Bildfilm(lauf, _buch_lesen(lauf), [], stand)
    return {nr: bild or film.gebaut(nr) for nr, bild in bilder.items()}


def _vermerkt(lauf: Lauf, clip: str) -> Szenenbild | None:
    """Der Vermerk neben diesem Clip; ``None``, wenn er fehlt oder nicht zu gebrauchen ist."""
    try:
        daten = lauf.lesen_json(Path(clip).with_name(BILD_VERMERK).as_posix()) or {}
    except LaufFehler:
        return None
    datei, art, grund = (daten.get(feld) for feld in ("datei", "art", "grund"))
    if not (isinstance(datei, str) and art in ("bestellt", "ersatz") and isinstance(grund, str)):
        return None
    return Szenenbild(datei, art, grund)


def steht_aus(lauf: Lauf) -> str:
    """Nach dem Beschaffen: der Satz, mit dem der Lauf vor dem Bau haelt, weil ein bestelltes Bild noch kommen kann;
    leer, wenn nichts im Weg steht. Das ist es, solange der Auftrag eine Nummer hat, fuer das Bild jeder offenen Szene,
    fuer das ihrer Bezugsszene, auch das verlorene einer gebauten, und fuer die Vorlage, wenn eine sie braucht. Ohne
    Nummer haelt nur die Vorlage auf, eine Szene bekommt dann Ersatz."""
    buch = _buch_lesen(lauf)
    film = _Bildfilm(lauf, buch, _fassungen(lauf, buch)[0] or [], lauf.stand())

    def offene(nr: int) -> list[dict]:
        m = film.sehen(nr).motiv
        return [] if m is None else [e for e in _sperrende(buch, film.andere, m) if e["zustand"] == BESTELLT]

    szenen = {nr for nr in film.verlorene_paarbilder() if any(e["nummer"] is not None for e in offene(nr))}
    for nr in film.offene:
        for eine in reversed(film.kette(nr)):
            if film.sehen(eine).bild.art != "ersatz":
                break                           # weiter vorn haengt daran nichts mehr
            if any(e["nummer"] is not None for e in offene(eine)):
                szenen.add(eine)
    was = [f"das Bild für Szene {nr}" for nr in sorted(szenen)]
    ohne_bild, vorlage = film.ohne_bild(), []
    if ohne_bild and film.vorlagenbild() is None:
        vorlage = offene(ohne_bild[0]) if buch.get("vorlage") is None else [
            e for e in film.auftraege_der_vorlage(buch) if e["zustand"] == BESTELLT]
        if buch.get("vorlage") is not None:
            was += [f"das Vorlagenbild (Szene {e['szene']})" for e in vorlage if e["nummer"] is not None]
    if was:
        return SATZ_STEHT_AUS.format(was=", ".join(was))
    return f"{SATZ_VORLAGE_NICHT_ZU_FINDEN} {SATZ_AUSWEG}" if vorlage else ""


def noch_bestellbar(lauf: Lauf) -> str:
    """Nach dem Beschaffen: der Satz, mit dem der Lauf vor dem Bau haelt, weil ein Bild nur gerade nicht zu bestellen
    war, auch weil er nicht bezahlen durfte; er nennt je Szene den letzten Hinweis, und wenn eine andere Fassung nicht
    zu zaehlen ist, deren Satz. Leer, wenn alles da ist, das Fehlende endgueltig fehlt oder der Lauf ohnehin nichts
    bestellen kann: trocken, ohne Credits, mit erreichter Obergrenze. Eine Abwandlung, deren Bezugsbild fehlt, bleibt
    ungenannt: Dann zaehlt nur die fruehere Szene."""
    stand, buch = lauf.stand(), _buch_lesen(lauf)
    if stand.get("trocken") or lauf.daten.credits == 0:
        return ""
    andere, sperre = _fassungen(lauf, buch)
    if _ausgeschoepft(lauf, buch, andere or []):        # dafuer reicht schon, was von den anderen lesbar ist
        return ""
    film = _Bildfilm(lauf, buch, andere or [], stand)
    szenen: dict[str, list[str]] = {}
    for nr in film.offene:
        bezug, bild = film.bezug(nr), film.sehen(nr).bild
        if (bild.art == "ersatz" and film.offen(nr) and bild.grund not in (SATZ_REST, SATZ_NICHT_ZU_FINDEN)
                and (bezug is None or film.sehen(bezug).bild.art != "ersatz")):
            grund = sperre or (SATZ_OHNE_ERLAUBNIS if bild.grund == SATZ_NOCH_NICHT else bild.grund)
            szenen.setdefault(grund, []).append(str(nr))
    was = " ".join(f"Szene {', '.join(nummern)}: {grund}" for grund, nummern in szenen.items())
    if not was:
        return ""
    satz = SATZ_NOCH_BESTELLBAR.format(was=was)
    return satz if szenen.keys().isdisjoint(AM_DIENST) else f"{satz} {SATZ_DIENST_PRUEFEN}"


def bilder_offen(lauf: Lauf) -> bool:
    """Laesst sich fuer eine offene Szene eines Bildfilms noch ein Bild beschaffen? Fragt nichts nach aussen."""
    stand, buch = lauf.stand(), _buch_lesen(lauf)
    if not stand.get("trocken"):
        _muster_streichen(buch)
    buch["vorlage"] = buch.get("vorlage") or _bestellte_vorlage(buch)
    film = _Bildfilm(lauf, buch, _fassungen(lauf, buch)[0] or [], stand)
    return any(map(film.offen, film.offene))


def gesperrte_motive(lauf: Lauf) -> dict[int, set[str]]:
    """Je Szene die vereinheitlichten Motivtexte, zu denen eine Bestellung offen oder gescheitert ist: die Szenen, fuer
    die bestellt wurde, und alle, deren Motiv dieser Text ist oder vor der Rueckgabe war. Ein anderer Text waere dort
    ein umformulierter zweiter Versuch."""
    buch = _buch_lesen(lauf)
    gesperrt: dict[int, set[str]] = {}
    for eintrag in _film(buch, _fassungen(lauf, buch)[0] or []):
        if _neue_art(eintrag) and eintrag["zustand"] in SPERREND:
            gesperrt.setdefault(eintrag["szene"], set()).add(eintrag["text"])
    texte = set().union(*gesperrt.values())
    for zeile in lauf.stand()["szenen"]:
        fassung = zeile["text"] or zeile.get("bisher") or zeile.get("ersatz") or {}
        motiv = ((fassung.get("bildplan") or {}).get("motiv") or {}).get("text")
        if motiv is not None and bildmotive.einheitlich(motiv) in texte:
            gesperrt.setdefault(zeile["nr"], set()).add(bildmotive.einheitlich(motiv))
    return gesperrt


def kopieren(quelle: Lauf, neu: Lauf) -> None:
    """Uebernimmt Medien und Bestellbuch in eine neue Fassung; ihr Buch nennt den Film der ``quelle``."""
    ordner = quelle.pfad(MEDIEN_ORDNER)
    with _ablage():
        if ordner.is_dir():
            shutil.copytree(ordner, neu.pfad(MEDIEN_ORDNER), ignore=shutil.ignore_patterns("*.teil"))
    buch = _buch_lesen(neu)
    if neu.pfad(BUCH_DATEI).is_file() and buch.get("film") is None:
        _buch_schreiben(neu, buch | {"film": _film_von(quelle, buch)})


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
    if lauf.daten.machart == "bild":
        return bilder_offen(lauf)
    return bezahlbar(lauf)


def bezahlbar(lauf: Lauf) -> bool:
    """Im Folienfilm: Fehlt einer offenen Szene noch etwas, das der Bilddienst liefern koennte?"""
    return any(_fehlt(m, versuche, fertig, True) and not _nur_noch_vom_pc(m, versuche)
               for m, versuche, fertig in _offene_im_film(lauf))


def _nur_noch_vom_pc(m: _Motiv, versuche: Callable[[str], list[dict]]) -> bool:
    """Ein Bild, das der Bilddienst nicht erfuellen konnte, bestellt ``_bild_bezahlt`` nie wieder. Nicht beim Clip: Zu
    einem Startbild vom PC laesst er sich noch bestellen."""
    return not m.clip and any(e["zustand"] == GESCHEITERT for e in versuche("bild")) and not any(
        e["zustand"] == BESTELLT for e in versuche("bild"))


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


_JE_ZUSTAND = {BESTELLT: SATZ_OFFEN, GESCHEITERT: SATZ_GESCHEITERT, BESTANDEN: SATZ_WEG}


def _gruende_liste(buch: dict, m: _Motiv, art: str) -> list[str]:
    """Erst die Gruende der Versuche, dann die Hinweise des letzten Durchgangs."""
    saetze = [eintrag["grund"] or _JE_ZUSTAND.get(eintrag["zustand"], "")
              for eintrag in _versuche(buch, m.einschub, art)]
    saetze += buch["hinweise"].get(m.schluessel, {}).get(art, [])
    return list(dict.fromkeys(filter(None, saetze)))


def _gruende(buch: dict, m: _Motiv, art: str) -> str:
    return " ".join(_gruende_liste(buch, m, art))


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
    Bausperre. Ein frueherer Eintrag zu diesem Namen wird ersetzt; seine erste Pruefsumme bleibt stehen, sonst wuerde
    jede bestellte Abwandlung dieses Bildes noch einmal bezahlt. ``LaufFehler``, wenn das Bild nicht taugt; geprueft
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
        erste = _erste_summe(alter)
        if erste not in ("", eintrag["pruefsumme"]) and (lauf.daten.credits or _version_fuer(buch) > 1):
            eintrag["zuerst"] = erste       # ein Film ganz ohne bestellte Bilder schreibt sein Buch wie immer
        alter.update(eintrag)
    _buch_schreiben(lauf, buch | {"film": _film_von(lauf, buch)})
    return datei


def bestand_datei(lauf: Lauf, name: str) -> str | None:
    """Die Datei zu einem eingetragenen Bild des Bestands; ``None``, wenn es keines gibt oder sie nicht mehr die
    abgelegte ist."""
    eintrag = _bestandseintrag(_buch_lesen(lauf), name)
    return eintrag["datei"] if eintrag is not None and _unversehrt(lauf, eintrag) else None


def _bestandseintrag(buch: dict, name: str) -> dict | None:
    motiv = bestand_schluessel(name)
    return next((e for e in buch["bestellungen"]
                 if e["weg"] == BESTAND and e["motiv"] == motiv and e["zustand"] == BESTANDEN), None)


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

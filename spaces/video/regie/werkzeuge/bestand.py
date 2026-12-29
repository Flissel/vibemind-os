"""Der Bestand eines Bildfilms: ein Ordner des Betreibers mit ``bestand.json`` und den Bildern.

Form der Liste: ``{"version": 1, "bilder": [{"name": "regal", "datei": "regal.jpg", "zeigt": "Ein Regal."}]}``. Das
Modell sieht je Bild nur ``name`` und ``zeigt``. Liste und Bilder sind fremde Eingabe: Gelesen werden nur echte Dateien
direkt in diesem Ordner, und kein Satz nennt einen Pfad oder wiederholt einen ungueltigen Namen.

Geprueft wird nur die Form: lesbar, nahe 16:9, breit genug, nicht zu gross. Was ein Bild zeigt, sagt der Betreiber.
Ein untaugliches Bild faellt nie still weg, ``lesen`` nennt alle Maengel auf einmal. Dieselbe Form verlangt
``vorlage_lesen`` von der einzelnen Datei, die der Betreiber als feste Vorlage nennt.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

# die Namen mit _ sind privat in ihren Modulen; Link-Sperre, Anzeige und Form gelten so ueberall gleich
from spaces.marketing.claw.markenwissen import _echt
from spaces.video.regie.skills.fachquelle import _zahl
from spaces.video.regie.skills.freigabe import _zeigen

from .lauf import LaufFehler, _einzeilig, _keine_konstante
from .sichtpruefung import _UNLESBAR, BREITE_MIN, SEITEN_SPIEL

LISTE = "bestand.json"
ANZAHL_MIN, ANZAHL_MAX = 2, 24
ZEIGT_MAX = 300
DATEI_MAX = 20 * 1024 * 1024
LISTE_MAX = 256 * 1024              # 24 Eintraege brauchen auch in \uXXXX-Schreibweise nur die Haelfte
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
FELDER = ("name", "datei", "zeigt")
_ENDUNGEN = (".jpg", ".jpeg", ".png")
_FORMATE = ("JPEG", "PNG")          # nur diese Leser von Pillow sehen die Datei, gleich wie sie heisst
_KAPUTT = (*_UNLESBAR, TypeError, AttributeError, struct.error)     # die drei wirft Pillow bei kaputtem EXIF


class _Mangel(Exception):
    """Eine Datei des Bestands gilt nicht; der Text ist ein Satzteil ohne Punkt und ohne Pfad."""


@dataclass(frozen=True)
class Bild:
    """Ein Bild des Bestands: ``quelle`` ist sein absoluter Pfad, ``pruefsumme`` (sha256) die der rohen Datei."""

    name: str
    zeigt: str
    quelle: str
    pruefsumme: str


# --- Dateien -------------------------------------------------------------------------------------------------------


def _datei_lesen(ordner: str, datei: str, hoechstens: int) -> bytes:
    """Die Bytes einer echten Datei direkt in ``ordner``, hoechstens ``hoechstens``; sonst ``_Mangel``. ``datei`` muss
    in genau dieser Schreibweise im Verzeichnis stehen, damit faellt unter Windows auch ``bild.jpg:strom`` weg."""
    pfad = os.path.join(ordner, datei)
    try:
        if datei not in os.listdir(ordner):
            raise _Mangel("die Datei fehlt im Ordner")
        if not _echt(pfad, ordner, os.path.realpath(ordner)):
            raise _Mangel("die Datei ist eine Verknüpfung, gelesen wird nur eine echte")
        if not os.path.isfile(pfad):
            raise _Mangel("unter diesem Namen liegt keine Datei")
        with Path(pfad).open("rb") as strom:
            roh = strom.read(hoechstens + 1)
    except FileNotFoundError as ausnahme:           # auch der ganze Ordner kann inzwischen fehlen
        raise _Mangel("die Datei fehlt im Ordner") from ausnahme
    except OSError as ausnahme:
        raise _Mangel(f"die Datei ist nicht lesbar ({type(ausnahme).__name__})") from ausnahme
    if len(roh) > hoechstens:
        raise _Mangel(f"die Datei ist größer als {f'{hoechstens / 1024 ** 2:g}'.replace('.', ',')} MB")
    return roh


def _bild_maengel(roh: bytes) -> list[str]:
    """Die Form des Bildes, gemessen wie in ``sichtpruefung.bild_zurichten``: ganz gelesen und nach EXIF gedreht."""
    try:
        with warnings.catch_warnings():
            # Unter der Grenze, ab der Pillow wirft, warnt es nur; schon das waere entpackt sehr viel Speicher
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(roh), formats=_FORMATE) as offen:
                breite, hoehe = ImageOps.exif_transpose(offen).convert("RGB").size
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        return ["zu viele Punkte"]
    except _KAPUTT:
        return ["nicht als JPEG oder PNG lesbar"]
    maengel = []
    if abs(breite / hoehe - 16 / 9) > SEITEN_SPIEL:
        maengel.append("kein Querformat nahe 16:9")
    if breite < BREITE_MIN:
        maengel.append(f"schmaler als {BREITE_MIN} Punkte")
    return maengel


# --- Liste ---------------------------------------------------------------------------------------------------------


def _ohne_doppelte(paare: list[tuple[str, object]]) -> dict[str, object]:
    """Von einem doppelten Schluessel gaelte sonst still nur der letzte, mit ihm fielen Bilder weg."""
    daten = dict(paare)
    if len(daten) != len(paare):
        raise ValueError("doppelter Schluessel")
    return daten


def _fremde(daten: dict[str, object], erlaubt: tuple[str, ...]) -> list[str]:
    return [f"Schlüssel {_zeigen(feld)} ist nicht erlaubt" for feld in daten if feld not in erlaubt]


def _liste_lesen(ordner: str) -> list[object]:
    """Die Eintraege der Liste, noch ungeprueft; ``_Mangel``, wenn die Liste selbst nicht gilt."""
    roh = _datei_lesen(ordner, LISTE, LISTE_MAX)
    try:
        daten = json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante, object_pairs_hook=_ohne_doppelte)
    except (ValueError, RecursionError) as ausnahme:
        raise _Mangel("kein gültiges JSON in UTF-8, oder ein Schlüssel steht doppelt") from ausnahme
    if not isinstance(daten, dict) or not {"version", "bilder"} <= set(daten):
        raise _Mangel("die Liste muss ein Objekt mit version und bilder sein")
    if fremd := _fremde(daten, ("version", "bilder")):
        raise _Mangel("; ".join(fremd))
    if type(daten["version"]) is not int or daten["version"] != 1:
        raise _Mangel("version muss 1 sein")
    if not isinstance(daten["bilder"], list):
        raise _Mangel("bilder muss eine Liste sein")
    return daten["bilder"]


# --- Eintraege -----------------------------------------------------------------------------------------------------


def _name_gueltig(name: object) -> bool:
    return isinstance(name, str) and NAME.fullmatch(name) is not None


def _datei_mangel(datei: object) -> str | None:
    """Nur ein Name ohne jeden Weg; ob es die Datei gibt, sagt ``_datei_lesen``."""
    if (not isinstance(datei, str) or not datei or not _einzeilig(datei)
            or any(zeichen in datei for zeichen in ("/", "\\", "..", ":"))):
        return "datei muss ein Dateiname ohne Ordner sein"
    if not datei.lower().endswith(_ENDUNGEN):
        return "datei muss auf .jpg, .jpeg oder .png enden"
    return None


def _zeigt_mangel(zeigt: object) -> str | None:
    if not isinstance(zeigt, str):
        return "zeigt muss ein Text sein"
    text = zeigt.strip()
    if not text:
        return "zeigt ist leer"
    if not _einzeilig(text):
        return "zeigt muss eine Zeile ohne Steuerzeichen sein"
    if len(text) > ZEIGT_MAX:
        return f"zeigt hat {_zahl(len(text))} Zeichen, erlaubt sind höchstens {ZEIGT_MAX}"
    return None


def _eintrag_lesen(ordner: str, nr: int, eintrag: object, vergeben: set[str]) -> Bild:
    """Das Bild zu einem Eintrag; ``_Mangel`` mit allem, was daran nicht gilt. ``vergeben`` sind die Namen davor."""
    if not isinstance(eintrag, dict):
        raise _Mangel("der Eintrag ist kein Objekt")
    maengel = [f"{feld} fehlt" for feld in FELDER if feld not in eintrag] + _fremde(eintrag, FELDER)
    name, datei, zeigt = (eintrag.get(feld) for feld in FELDER)
    if "name" in eintrag and not _name_gueltig(name):
        maengel.append("name darf nur Kleinbuchstaben von a bis z, Ziffern und Bindestriche haben, höchstens 40 "
                       "Zeichen und keinen Bindestrich am Anfang")
    elif name in vergeben:
        maengel.append(f"name steht doppelt in der Liste, auch als Nr. {nr}")
    if "zeigt" in eintrag and (mangel := _zeigt_mangel(zeigt)):
        maengel.append(mangel)
    roh = b""
    if "datei" in eintrag:
        if mangel := _datei_mangel(datei):
            maengel.append(mangel)
        else:
            try:
                roh = _datei_lesen(ordner, datei, DATEI_MAX)
                maengel += _bild_maengel(roh)
            except _Mangel as mangel_datei:
                maengel.append(str(mangel_datei))
    if maengel:
        raise _Mangel("; ".join(maengel))
    return Bild(name=name, zeigt=zeigt.strip(), quelle=os.path.join(ordner, datei),
                pruefsumme=hashlib.sha256(roh).hexdigest())


# --- Lesen ---------------------------------------------------------------------------------------------------------


def lesen(ordner: str) -> list[Bild]:
    """Alle Bilder der Liste in ihrer Reihenfolge, frisch von der Platte. Sonst ``LaufFehler`` mit allen Maengeln in
    einem Text, je Bild ein Satz; von einer zu langen Liste nur mit denen der ersten ``ANZAHL_MAX``."""
    ordner = os.path.abspath(ordner)
    if not os.path.isdir(ordner):
        raise LaufFehler("Den Ordner des Bestands gibt es nicht.")
    try:
        eintraege = _liste_lesen(ordner)
    except _Mangel as mangel:
        raise LaufFehler(f"{LISTE}: {mangel}.") from mangel
    maengel = []
    if not ANZAHL_MIN <= len(eintraege) <= ANZAHL_MAX:
        maengel.append(f"Ein Bestand hat {ANZAHL_MIN} bis {ANZAHL_MAX} Bilder, in {LISTE} stehen {len(eintraege)}.")
    bilder: list[Bild] = []
    vergeben: set[str] = set()
    for nr, eintrag in enumerate(eintraege[:ANZAHL_MAX], 1):
        name = eintrag.get("name") if isinstance(eintrag, dict) else None
        try:
            bilder.append(_eintrag_lesen(ordner, nr, eintrag, vergeben))
        except _Mangel as mangel:
            maengel.append(f"Bild {name if _name_gueltig(name) else f'Nr. {nr}'}: {mangel}.")
        if _name_gueltig(name):
            vergeben.add(name)
    if maengel:
        raise LaufFehler(" ".join(maengel))
    return bilder


def vorlage_lesen(pfad: str) -> Bild:
    """Die feste Vorlage des Betreibers, frisch von der Platte, als Bild mit dem Namen ``vorlage`` und ohne
    Beschreibung. Taugt sie nicht, ``LaufFehler`` mit einem Satz ohne Pfad."""
    ordner, datei = os.path.split(os.path.abspath(pfad))
    try:
        inhalt = _datei_lesen(ordner, datei, DATEI_MAX)
        if maengel := _bild_maengel(inhalt):
            raise _Mangel("; ".join(maengel))
    except _Mangel as mangel:
        raise LaufFehler(f"Vorlage: {mangel}.") from mangel
    return Bild(name="vorlage", zeigt="", quelle=os.path.join(ordner, datei),
                pruefsumme=hashlib.sha256(inhalt).hexdigest())


def roh(bild: Mapping[str, str]) -> bytes:
    """Die Datei zu einem Bild aus ``vorgaben.json``, noch einmal gelesen. ``LaufFehler``, wenn sie fehlt oder nicht
    mehr dieselbe ist: Der Film zeigt nur, was die Regie beschrieben bekam."""
    abhilfe = "Bitte die alte Datei wiederherstellen oder einen neuen Lauf anlegen."
    ordner, datei = os.path.split(bild["quelle"])
    try:
        inhalt = _datei_lesen(ordner, datei, DATEI_MAX)
    except _Mangel as mangel:
        raise LaufFehler(f"Bild {bild['name']}: {mangel}. {abhilfe}") from mangel
    if hashlib.sha256(inhalt).hexdigest() != bild["pruefsumme"]:
        raise LaufFehler(f"Bild {bild['name']} hat sich seit Beginn des Laufs geändert. {abhilfe}")
    return inhalt

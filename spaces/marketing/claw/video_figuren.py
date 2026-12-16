"""Zwischenspeicher fuer Figurbilder am PC (Video-Setup je Marke, Plan 2026-12-16, Aufgabe 6).

Hochgeladene Figuren (Quelle ablage) liegen in der Firmen-Ablage der API; der Arbeiter holt ihre drei Mundbilder
(zu, halb, offen) ueber eine Arbeiter-Route und legt sie hier ab, ausserhalb des Repositorys:

    <ablage>/<kennung>/<fassung>/<zu|halb|offen>.png

Die Fassung ist die Pruefsumme der Bilder, gerechnet wie api/video_setup.figur_anlegen: SHA-256 ueber zu, halb und
offen in dieser Reihenfolge (eine Figur aus einem Bild hat drei gleiche Dateien), 64 Hex-Zeichen. Die Fassung bindet:
gelesen wird nur genau <ablage>/<kennung>/<fassung>/, nie eine andere Fassung derselben Kennung (eine Kennung kann nach
dem Loeschen an eine andere Marke gehen). Aendert sie sich, holt `dateien` neu und raeumt erst nach einem vollstaendig
abgelegten Satz die alten Fassungen. Figuren des Hauses (tux) liegen im Repository und kommen nie hierher.

Die Bilder sind fremde Daten: Kennung und Fassung gehen erst nach der Musterpruefung in einen Pfad, jeder aufgeloeste
Pfad liegt direkt unter seinem Eltern-Ordner der Ablage, keiner Verknuepfung (Symlink, Junction) wird gefolgt, jedes
Bild wird nur nach PNG-Signatur, Groesse und der Pruefsumme des ganzen Satzes angenommen und atomar abgelegt
(temporaere Datei, dann ersetzen). Entfernt werden nur Fassungs-Ordner unter <ablage>/<kennung>/ und darin nur echte
Dateien. Logzeilen nennen weder Kennung noch Pfad. Wann ein Aufrufer die Ablage an video_slides.figur_dateien gibt,
entscheidet video_setup.figur_ablage."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import tempfile
from pathlib import Path

log = logging.getLogger("video_figuren")

ENV = "WERKBANK_FIGUREN_ABLAGE"
STIL_ENV = "MARKETING_STIL_ABLAGE"           # wie stilprofil.ENV
STIL_ORDNER = "_figuren"
TEMP_ORDNER = "vibemind_werkbank_figuren"
BILDER = ("zu", "halb", "offen")
BYTES_MAX = 4 * 1024 * 1024                 # wie api/video_setup.FIGUR_BYTES_MAX
PNG = b"\x89PNG\r\n\x1a\n"
KENNUNG_MUSTER = re.compile(r"[a-z0-9_]{1,30}")       # wie 117 (video_figuren.kennung)
FASSUNG_MUSTER = re.compile(r"[0-9a-f]{64}")          # wie 117 (video_figuren.fassung einer Figur der Ablage)


def ablage() -> Path:
    """WERKBANK_FIGUREN_ABLAGE, sonst <MARKETING_STIL_ABLAGE>/_figuren, sonst ein Ordner im Temp-Verzeichnis."""
    eigen = os.environ.get(ENV, "").strip()
    if eigen:
        return Path(eigen)
    stil = os.environ.get(STIL_ENV, "").strip()
    if stil:
        return Path(stil) / STIL_ORDNER
    return Path(tempfile.gettempdir()) / TEMP_ORDNER


def verknuepfung(pfad: Path) -> bool:
    """Symlink oder (Windows) Junction bzw. anderer Reparse-Punkt (wie api/video_setup._verknuepfung)."""
    try:
        st = os.lstat(pfad)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0)
                                            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _direkt_unter(pfad: Path, eltern: Path) -> bool:
    """Liegt der aufgeloeste Pfad direkt unter dem aufgeloesten Eltern-Ordner?"""
    return os.path.dirname(os.path.realpath(pfad)) == os.path.realpath(eltern)


def _ordner_ok(pfad: Path, eltern: Path) -> bool:
    return pfad.is_dir() and not verknuepfung(pfad) and _direkt_unter(pfad, eltern)


def _bilder_in(ordner: Path) -> dict[str, Path]:
    """{zu, halb, offen: Pfad}, wenn alle drei als echte Dateien direkt in `ordner` liegen; sonst {}."""
    pfade = {teil: ordner / f"{teil}.png" for teil in BILDER}
    if all(p.is_file() and not verknuepfung(p) and _direkt_unter(p, ordner) for p in pfade.values()):
        return pfade
    return {}


def _png_ok(roh) -> bool:
    return isinstance(roh, bytes) and roh.startswith(PNG) and len(roh) <= BYTES_MAX


def _holen(holen, kennung: str, teil: str):
    try:
        return holen(kennung, teil)
    except Exception as e:  # noqa: BLE001 - ein Fehler beim Holen ist ein fehlendes Bild
        log.warning("Figuren: Bild nicht geholt (%s)", type(e).__name__)
        return None


def _atomar(ziel: Path, roh: bytes) -> None:
    fd, zwischen = tempfile.mkstemp(dir=ziel.parent, prefix=f".{ziel.stem}-", suffix=".teil")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        os.replace(zwischen, ziel)
    except BaseException:
        try:
            os.remove(zwischen)
        except OSError:
            pass
        raise


def _entfernen(ordner: Path, eltern: Path) -> bool:
    """Fassungs-Ordner entfernen: nur ein echter Ordner direkt unter `eltern`, darin nur echte Dateien. Liegt etwas
    anderes darin (Ordner, Verknuepfung), bleibt er stehen."""
    try:
        if not _ordner_ok(ordner, eltern):
            return False
        eintraege = list(os.scandir(ordner))
        for e in eintraege:
            st = os.lstat(e.path)
            if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & getattr(
                    stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                log.warning("Figuren: Fassungs-Ordner enthaelt mehr als Dateien, bleibt stehen")
                return False
        for e in eintraege:
            os.remove(e.path)
        os.rmdir(ordner)
        return True
    except OSError as f:
        log.warning("Figuren: Fassungs-Ordner nicht entfernt (%s)", type(f).__name__)
        return False


def _gueltig(kennung, fassung) -> bool:
    return (isinstance(kennung, str) and KENNUNG_MUSTER.fullmatch(kennung) is not None
            and isinstance(fassung, str) and FASSUNG_MUSTER.fullmatch(fassung) is not None)


def pruefsumme(roh: dict[str, bytes]) -> str:
    """Fassung eines Satzes wie api/video_setup.figur_anlegen: SHA-256 ueber zu, halb, offen in dieser Reihenfolge."""
    return hashlib.sha256(b"".join(roh[teil] for teil in BILDER)).hexdigest()


def vorhandene(kennung: str, fassung: str, wurzel: Path) -> dict[str, Path]:
    """{zu, halb, offen: Pfad} genau aus <wurzel>/<kennung>/<fassung>/, wenn dort alle drei als echte Dateien liegen;
    sonst {} (nie eine andere Fassung). Liest nur; die Pruefsumme hat `dateien` beim Ablegen geprueft."""
    if not _gueltig(kennung, fassung):
        return {}
    wurzel = Path(wurzel)
    figur, ordner = wurzel / kennung, wurzel / kennung / fassung
    try:
        if not _ordner_ok(figur, wurzel) or not _ordner_ok(ordner, figur):
            return {}
        return _bilder_in(ordner)
    except OSError as f:
        log.warning("Figuren: Ablage nicht lesbar (%s)", type(f).__name__)
        return {}


def dateien(kennung: str, fassung: str, holen) -> dict[str, Path]:
    """{zu, halb, offen: Pfad} der Figur genau in dieser Fassung. Liegt <ablage>/<kennung>/<fassung>/ vollstaendig vor
    und passt die Pruefsumme, diese ohne Holen. Sonst je Bild holen(kennung, bild) -> bytes, erst im Speicher
    pruefen (PNG-Signatur, hoechstens 4 MB, Pruefsumme des Satzes gleich `fassung`), dann atomar ablegen und erst
    danach die aelteren Fassungen derselben Kennung entfernen. Scheitert etwas: {}; nichts wird entfernt ausser den
    eigenen temporaeren Dateien (ein halber Ordner gilt nie als vollstaendig). Wirft nie."""
    if not _gueltig(kennung, fassung):
        log.warning("Figuren: ungueltige Kennung oder Fassung, nichts geholt")
        return {}
    try:
        wurzel = ablage()
        figur, ordner = wurzel / kennung, wurzel / kennung / fassung
        vorhanden = vorhandene(kennung, fassung, wurzel)
        if vorhanden and pruefsumme({t: p.read_bytes() for t, p in vorhanden.items()}) == fassung:
            return vorhanden
        roh: dict[str, bytes] = {}
        for teil in BILDER:
            wert = _holen(holen, kennung, teil)
            if not _png_ok(wert):
                log.warning("Figuren: Bild fehlt, ist kein PNG oder groesser als 4 MB")
                return {}
            roh[teil] = wert
        if pruefsumme(roh) != fassung:
            log.warning("Figuren: Bilder passen nicht zur Fassung, nichts abgelegt")
            return {}
        wurzel.mkdir(parents=True, exist_ok=True)
        if not verknuepfung(figur):
            figur.mkdir(exist_ok=True)
        if not _ordner_ok(figur, wurzel):
            log.warning("Figuren: Ordner der Figur ist eine Verknuepfung oder liegt woanders")
            return {}
        if not verknuepfung(ordner):
            ordner.mkdir(exist_ok=True)
        if not _ordner_ok(ordner, figur):
            log.warning("Figuren: Ordner der Fassung ist eine Verknuepfung oder liegt woanders")
            return {}
        for teil in BILDER:
            _atomar(ordner / f"{teil}.png", roh[teil])
        bilder = _bilder_in(ordner)
        if not bilder:
            return {}
        for e in os.scandir(figur):
            if e.name != fassung and FASSUNG_MUSTER.fullmatch(e.name):
                _entfernen(figur / e.name, figur)
        return bilder
    except OSError as f:
        log.warning("Figuren: Ablage nicht beschreibbar (%s)", type(f).__name__)
        return {}

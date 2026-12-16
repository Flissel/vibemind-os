"""Zwischenspeicher fuer Figurbilder am PC (Video-Setup je Marke, Plan 2026-12-16, Aufgabe 6).

Hochgeladene Figuren (Quelle ablage) liegen in der Firmen-Ablage der API; der Arbeiter holt ihre drei Mundbilder
(zu, halb, offen) ueber eine Arbeiter-Route und legt sie hier ab, ausserhalb des Repositorys:

    <ablage>/<kennung>/<fassung>/<zu|halb|offen>.png

Die Fassung ist die Pruefsumme der Bilder (SHA-256, 64 Hex-Zeichen); aendert sie sich, holt `dateien` neu und raeumt
die alten Fassungen derselben Kennung. Figuren des Hauses (tux) liegen im Repository und kommen nie hierher.

Die Bilder sind fremde Daten: Kennung und Fassung gehen erst nach der Musterpruefung in einen Pfad, jeder aufgeloeste
Pfad liegt direkt unter seinem Eltern-Ordner der Ablage, keiner Verknuepfung (Symlink, Junction) wird gefolgt, jedes
Bild wird atomar abgelegt (temporaere Datei, dann ersetzen) und nur nach PNG-Signatur und Groesse angenommen.
Entfernt werden nur Fassungs-Ordner unter <ablage>/<kennung>/ und darin nur echte Dateien. Logzeilen nennen weder
Kennung noch Pfad."""
from __future__ import annotations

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


def vorhandene(kennung: str, wurzel: Path) -> dict[str, Path]:
    """{zu, halb, offen: Pfad} der vorhandenen Fassung von <wurzel>/<kennung>/ (nur vollstaendige Ordner mit dem
    Namen einer Fassung; liegen mehrere da, weil das Raeumen scheiterte, die juengste). Sonst {}. Liest nur."""
    if not isinstance(kennung, str) or not KENNUNG_MUSTER.fullmatch(kennung):
        return {}
    wurzel = Path(wurzel)
    figur = wurzel / kennung
    try:
        if not _ordner_ok(figur, wurzel):
            return {}
        kandidaten = []
        for e in os.scandir(figur):
            ordner = figur / e.name
            if FASSUNG_MUSTER.fullmatch(e.name) and _ordner_ok(ordner, figur):
                bilder = _bilder_in(ordner)
                if bilder:
                    kandidaten.append((os.lstat(ordner).st_mtime, e.name, bilder))
    except OSError as f:
        log.warning("Figuren: Ablage nicht lesbar (%s)", type(f).__name__)
        return {}
    return max(kandidaten, key=lambda k: (k[0], k[1]))[2] if kandidaten else {}


def dateien(kennung: str, fassung: str, holen) -> dict[str, Path]:
    """{zu, halb, offen: Pfad} der Figur in dieser Fassung. Liegt <ablage>/<kennung>/<fassung>/ mit drei PNG vor,
    diese; sonst je Bild holen(kennung, bild) -> bytes (PNG-Signatur, hoechstens 4 MB), atomar ablegen und danach
    die aelteren Fassungen derselben Kennung entfernen. Fehlt ein Bild: {} (und der neue Ordner geht wieder; die
    alten Fassungen bleiben). Wirft nie."""
    if (not isinstance(kennung, str) or not KENNUNG_MUSTER.fullmatch(kennung)
            or not isinstance(fassung, str) or not FASSUNG_MUSTER.fullmatch(fassung)):
        log.warning("Figuren: ungueltige Kennung oder Fassung, nichts geholt")
        return {}
    try:
        wurzel = ablage()
        wurzel.mkdir(parents=True, exist_ok=True)
        figur = wurzel / kennung
        if not verknuepfung(figur):
            figur.mkdir(exist_ok=True)
        if not _ordner_ok(figur, wurzel):
            log.warning("Figuren: Ordner der Figur ist eine Verknuepfung oder liegt woanders")
            return {}
        ordner = figur / fassung
        if not verknuepfung(ordner):
            ordner.mkdir(exist_ok=True)
        if not _ordner_ok(ordner, figur):
            log.warning("Figuren: Ordner der Fassung ist eine Verknuepfung oder liegt woanders")
            return {}
        vorhanden = _bilder_in(ordner)
        if vorhanden:
            return vorhanden
        for teil in BILDER:
            roh = _holen(holen, kennung, teil)
            if not _png_ok(roh):
                log.warning("Figuren: Bild fehlt, ist kein PNG oder groesser als 4 MB")
                _entfernen(ordner, figur)
                return {}
            _atomar(ordner / f"{teil}.png", roh)
        bilder = _bilder_in(ordner)
        if not bilder:
            _entfernen(ordner, figur)
            return {}
        for e in os.scandir(figur):
            if e.name != fassung and FASSUNG_MUSTER.fullmatch(e.name):
                _entfernen(figur / e.name, figur)
        return bilder
    except OSError as f:
        log.warning("Figuren: Ablage nicht beschreibbar (%s)", type(f).__name__)
        return {}

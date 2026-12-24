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
entscheidet video_setup.figur_ablage.

Personen (Art person, Plan 2026-12-24, Aufgabe 4) liegen in derselben Ablage, erkennbar am Clip:

    <ablage>/<kennung>/<fassung>/clip.mp4, ausschnitt.txt, bereit.mp4, zu.png, halb.png, offen.png,
                                 lippen/<schluessel>.mp4

Die Fassung ist hier SHA-256 des Clips. `person_dateien` holt den Clip, prueft ihn im Speicher und laesst den
eingespritzten Vorbereiter in einem temporaeren Ordner neben dem Ziel arbeiten; erst der vollstaendige Satz wird ins
Ziel geschoben, bereit.mp4 zuletzt (fehlt es, zaehlt der Satz nicht). Das vorbereitete Material gilt nur fuer den
Ausschnitt in ausschnitt.txt; fuer einen anderen wird aus dem Clip neu vorbereitet, die Lippen-Clips gehen mit.
`personen_aufraeumen` entfernt nur Fassungs-Ordner mit einem clip.mp4, die nicht in der gelesenen Liste stehen, benennt
sie dafuer erst in .weg-<fassung> um (ein halb geloeschter Ordner wird beim naechsten Lauf wieder versucht) und raeumt
liegen gebliebene temporaere Reste unter dem Ordner einer Person. Ordner von Bildfiguren fasst es nie an, eine kaputte
Liste loescht nichts."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import stat
import tempfile
import time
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

CLIP = "clip.mp4"
BEREIT = "bereit.mp4"
CLIP_BYTES_MAX = 48 * 1024 * 1024                    # wie api/video_setup.PERSON_BYTES_MAX
CLIP_KENNZEICHEN = b"ftyp"                           # wie api/video_setup.PERSON_KENNZEICHEN, Bytes 4 bis 7
LIPPEN_ORDNER = "lippen"
LIPPEN_BEHALTEN = 40
SPERRE = "lippen.sperre"
SCHLUESSEL_MUSTER = re.compile(r"[0-9a-f]{64}")
AUSSCHNITT_DATEI = "ausschnitt.txt"                  # fuer welchen Ausschnitt bereit.mp4 und die Standbilder gelten
AUSSCHNITT_MUSTER = re.compile(r"[a-z]{1,20}")       # anfang, mitte, ende
LOESCH_PRAEFIX = ".weg-"                             # Fassungs-Ordner einer Person auf dem Weg hinaus
LOESCH_MUSTER = re.compile(r"\.weg-[0-9a-f]{64}")
REST_MUSTER = re.compile(r"\..+\.teil")              # temporaere Ordner und Dateien (mkdtemp, _atomar)
PERSON_REST_PRAEFIX = ".person-"                     # temporaerer Ordner von person_dateien; Bildfiguren haben keinen
PERSON_REST_MUSTER = re.compile(r"\.person-.+\.teil")
VORBEREITUNG_SEKUNDEN_MAX = 960                      # laenger laeuft keine Vorbereitung; aelterer Rest blieb liegen
# temporaerer Ordner eines Lippen-Laufs (workers/lippen._TEMP_PRAEFIX; lippen importiert dieses Modul, nicht
# umgekehrt): ein Lauf haelt ihn bis lippen.WARTEN_MAX_S + lippen.ZEIT_S (1920 + 900 s); ein Test vergleicht
LIPPEN_REST_PRAEFIX = ".lippen-"
LIPPEN_REST_SEKUNDEN_MAX = 3600
_LESE_BLOCK = 1024 * 1024
_AUSSCHNITT_BYTES_MAX = 64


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


# --- Personen -----------------------------------------------------------------------------------------------------

def _echte_datei(pfad: Path, ordner: Path) -> bool:
    return pfad.is_file() and not verknuepfung(pfad) and _direkt_unter(pfad, ordner)


def _person_satz_in(ordner: Path) -> dict[str, Path]:
    """{bereit, zu, halb, offen: Pfad}, wenn alle vier als echte Dateien direkt in `ordner` liegen; sonst {}."""
    pfade = {"bereit": ordner / BEREIT, **{teil: ordner / f"{teil}.png" for teil in BILDER}}
    if all(_echte_datei(p, ordner) for p in pfade.values()):
        return pfade
    return {}


def _clip_ok(roh, fassung: str) -> bool:
    return (isinstance(roh, bytes) and 0 < len(roh) <= CLIP_BYTES_MAX and roh[4:8] == CLIP_KENNZEICHEN
            and hashlib.sha256(roh).hexdigest() == fassung)


def _clip_passt(pfad: Path, ordner: Path, fassung: str) -> bool:
    """Liegt der Clip als echte Datei im Ordner und ist seine Pruefsumme die Fassung? Liest in Bloecken."""
    if not _echte_datei(pfad, ordner):
        return False
    summe = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(_LESE_BLOCK), b""):
            summe.update(block)
    return summe.hexdigest() == fassung


def _vorbereitung_ok(ordner: Path) -> bool:
    """Hat der Vorbereiter einen vollstaendigen Satz gelegt: bereit.mp4 nicht leer, drei Standbilder als PNG?"""
    satz = _person_satz_in(ordner)
    if not satz or satz["bereit"].stat().st_size == 0:
        return False
    for teil in BILDER:
        with open(satz[teil], "rb") as f:
            if f.read(len(PNG)) != PNG:
                return False
    return True


def _nur_dateien_und_lippen(ordner: Path) -> bool:
    for e in list(os.scandir(ordner)):
        st = os.lstat(e.path)
        punkt = getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if punkt or stat.S_ISLNK(st.st_mode):
            return False
        if not stat.S_ISREG(st.st_mode) and not (e.name == LIPPEN_ORDNER and stat.S_ISDIR(st.st_mode)):
            return False
    return True


def _person_entfernen(ordner: Path, eltern: Path) -> bool:
    """Fassungs-Ordner einer Person entfernen: ein echter Ordner direkt unter `eltern`, darin nur echte Dateien und
    ein echter Ordner lippen/ mit nur echten Dateien. Liegt etwas anderes darin, bleibt alles stehen. Der Ordner wird
    zuerst atomar in .weg-<fassung> umbenannt; scheitert das Loeschen danach halb (eine Datei ist gesperrt), bleibt
    er unter diesem Namen stehen, und `personen_aufraeumen` versucht es bei jedem Lauf wieder."""
    try:
        if not _ordner_ok(ordner, eltern) or not _nur_dateien_und_lippen(ordner):
            log.warning("Figuren: Ordner einer Person enthaelt Fremdes, bleibt stehen")
            return False
        if not LOESCH_MUSTER.fullmatch(ordner.name):
            weg = eltern / f"{LOESCH_PRAEFIX}{ordner.name}"
            os.rename(ordner, weg)
            ordner = weg
        lippen = ordner / LIPPEN_ORDNER
        if os.path.lexists(lippen) and not _entfernen(lippen, ordner):
            return False
        return _entfernen(ordner, eltern)
    except OSError as f:
        log.warning("Figuren: Ordner einer Person nicht entfernt (%s)", type(f).__name__)
        return False


def _baum_entfernen(ordner: Path) -> bool:
    """Echten Ordner samt echten Dateien und echten Unterordnern entfernen; trifft er auf eine Verknuepfung oder
    etwas anderes, hoert er auf (die Verknuepfung und ihr Ziel bleiben)."""
    for e in list(os.scandir(ordner)):
        st = os.lstat(e.path)
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
            return False
        if stat.S_ISDIR(st.st_mode):
            if not _baum_entfernen(Path(e.path)):
                return False
        elif stat.S_ISREG(st.st_mode):
            os.remove(e.path)
        else:
            return False
    os.rmdir(ordner)
    return True


def _rest_entfernen(pfad: Path, eltern: Path) -> bool:
    """Liegen gebliebenen temporaeren Ordner oder temporaere Datei (REST_MUSTER) direkt unter `eltern` entfernen.
    Eine Verknuepfung wird nicht angefasst (True: kein Rest von uns). False, wenn etwas stehen bleibt."""
    try:
        if verknuepfung(pfad) or not os.path.lexists(pfad):
            return True
        st = os.lstat(pfad)
        if stat.S_ISREG(st.st_mode):
            os.remove(pfad)
            return True
        return _ordner_ok(pfad, eltern) and _baum_entfernen(pfad)
    except OSError as f:
        log.warning("Figuren: temporaerer Rest nicht entfernt (%s)", type(f).__name__)
        return False


def _ausschnitt_passt(ordner: Path, ausschnitt: str) -> bool:
    marke = ordner / AUSSCHNITT_DATEI
    if not _echte_datei(marke, ordner):
        return False
    with open(marke, "rb") as f:
        roh = f.read(_AUSSCHNITT_BYTES_MAX + 1)
    try:
        return roh.decode("ascii") == ausschnitt
    except UnicodeDecodeError:
        return False


def person_vorhandene(kennung: str, fassung: str, wurzel: Path, *, ausschnitt: str | None = None) -> dict[str, Path]:
    """{bereit, zu, halb, offen: Pfad} genau aus <wurzel>/<kennung>/<fassung>/, wenn dort alle vier als echte Dateien
    liegen; sonst {}. Mit `ausschnitt` zusaetzlich nur, wenn ausschnitt.txt diesen Ausschnitt nennt (None: nicht
    pruefen). Liest nur."""
    if not _gueltig(kennung, fassung):
        return {}
    if ausschnitt is not None and (not isinstance(ausschnitt, str) or not AUSSCHNITT_MUSTER.fullmatch(ausschnitt)):
        return {}
    wurzel = Path(wurzel)
    figur, ordner = wurzel / kennung, wurzel / kennung / fassung
    try:
        if not _ordner_ok(figur, wurzel) or not _ordner_ok(ordner, figur):
            return {}
        if ausschnitt is not None and not _ausschnitt_passt(ordner, ausschnitt):
            return {}
        return _person_satz_in(ordner)
    except OSError as f:
        log.warning("Figuren: Ablage nicht lesbar (%s)", type(f).__name__)
        return {}


def _vorbereitung_verwerfen(ordner: Path) -> None:
    """Vorbereitetes Material einer Fassung entfernen (bereit.mp4 zuerst, dann ausschnitt.txt, Standbilder und alle
    Lippen-Clips, denn sie zeigen den alten Ausschnitt); der Clip bleibt. Wirft OSError, wenn etwas stehen bleibt."""
    for name in (BEREIT, AUSSCHNITT_DATEI, *(f"{teil}.png" for teil in BILDER)):
        if os.path.lexists(ordner / name):
            os.remove(ordner / name)
    lippen = ordner / LIPPEN_ORDNER
    if not os.path.lexists(lippen):
        return
    if not _ordner_ok(lippen, ordner):
        raise OSError("lippen ist kein echter Ordner")
    for e in list(os.scandir(lippen)):
        st = os.lstat(e.path)
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
            raise OSError("lippen enthaelt mehr als Dateien")
        os.remove(e.path)


def _vorbereiten_lassen(vorbereiten, quelle: Path, ordner: Path, ausschnitt: str) -> bool:
    try:
        return vorbereiten(quelle, ordner, ausschnitt) is True
    except Exception as e:  # noqa: BLE001 - ein scheiternder Vorbereiter ist ein fehlender Satz
        log.warning("Figuren: Clip nicht vorbereitet (%s)", type(e).__name__)
        return False


def person_dateien(kennung: str, fassung: str, ausschnitt: str, holen_clip, vorbereiten) -> dict[str, Path]:
    """{bereit, zu, halb, offen: Pfad} der Person genau in dieser Fassung und diesem Ausschnitt. Liegt der Satz
    vollstaendig vor, nennt ausschnitt.txt diesen Ausschnitt und passt die Pruefsumme von clip.mp4, diesen ohne Holen
    und ohne Vorbereiten. Liegt nur ein gueltiger Clip da (anderer oder fehlender Ausschnitt, halber Satz), wird aus
    ihm neu vorbereitet, ohne holen_clip. Sonst holen_clip(kennung) -> bytes, im Speicher pruefen (bytes, 1 bis
    CLIP_BYTES_MAX, ftyp in den Bytes 4 bis 7, SHA-256 gleich `fassung`). Vor dem Vorbereiten geht das alte vorbereitete
    Material samt allen Lippen-Clips der Fassung. vorbereiten(quelle, ordner, ausschnitt) -> bool arbeitet in einem
    neuen temporaeren Ordner neben dem Ziel; erst ein vollstaendiger Satz wird mit ausschnitt.txt ins Ziel geschoben
    (bereit.mp4 zuletzt), danach gehen die aelteren Fassungen derselben Kennung. Scheitert etwas: {}; der temporaere
    Ordner wird entfernt. Wirft nie."""
    if not _gueltig(kennung, fassung):
        log.warning("Figuren: ungueltige Kennung oder Fassung, kein Clip geholt")
        return {}
    if not isinstance(ausschnitt, str) or not AUSSCHNITT_MUSTER.fullmatch(ausschnitt):
        log.warning("Figuren: ungueltiger Ausschnitt, nichts vorbereitet")
        return {}
    try:
        wurzel = ablage()
        figur, ordner = wurzel / kennung, wurzel / kennung / fassung
        clip_da = (_ordner_ok(figur, wurzel) and _ordner_ok(ordner, figur)
                   and _clip_passt(ordner / CLIP, ordner, fassung))
        if clip_da:
            passend = person_vorhandene(kennung, fassung, wurzel, ausschnitt=ausschnitt)
            if passend:
                return passend
            roh = None
        else:
            try:
                roh = holen_clip(kennung)
            except Exception as e:  # noqa: BLE001 - ein Fehler beim Holen ist ein fehlender Clip
                log.warning("Figuren: Clip nicht geholt (%s)", type(e).__name__)
                return {}
            if not _clip_ok(roh, fassung):
                log.warning("Figuren: Clip fehlt, ist kein Video, zu gross oder passt nicht zur Fassung")
                return {}
        wurzel.mkdir(parents=True, exist_ok=True)
        if not verknuepfung(figur):
            figur.mkdir(exist_ok=True)
        if not _ordner_ok(figur, wurzel):
            log.warning("Figuren: Ordner der Figur ist eine Verknuepfung oder liegt woanders")
            return {}
        if os.path.lexists(ordner):
            if not _ordner_ok(ordner, figur):
                log.warning("Figuren: Ordner der Fassung ist eine Verknuepfung oder liegt woanders")
                return {}
            _vorbereitung_verwerfen(ordner)          # ab hier zaehlt der alte Satz nicht mehr
        zwischen = Path(tempfile.mkdtemp(dir=figur, prefix=PERSON_REST_PRAEFIX, suffix=".teil"))
        try:
            if roh is None:
                shutil.copyfile(ordner / CLIP, zwischen / CLIP)
            else:
                _atomar(zwischen / CLIP, roh)
            if not _vorbereiten_lassen(vorbereiten, zwischen / CLIP, zwischen, ausschnitt):
                return {}
            if not _vorbereitung_ok(zwischen):
                log.warning("Figuren: Vorbereitung ohne vollstaendigen Satz")
                return {}
            _atomar(zwischen / AUSSCHNITT_DATEI, ausschnitt.encode("ascii"))
            if not verknuepfung(ordner):
                ordner.mkdir(exist_ok=True)
            if not _ordner_ok(ordner, figur):
                log.warning("Figuren: Ordner der Fassung ist eine Verknuepfung oder liegt woanders")
                return {}
            if os.path.lexists(ordner / BEREIT):
                os.remove(ordner / BEREIT)          # ein anderer Lauf war schneller: sein Satz zaehlt erst wieder unten
            for name in (CLIP, *(f"{teil}.png" for teil in BILDER), AUSSCHNITT_DATEI, BEREIT):
                os.replace(zwischen / name, ordner / name)
        finally:
            _rest_entfernen(zwischen, figur)
        satz = _person_satz_in(ordner)
        if not satz:
            return {}
        for e in list(os.scandir(figur)):
            if e.name != fassung and FASSUNG_MUSTER.fullmatch(e.name):
                _person_entfernen(figur / e.name, figur)
        return satz
    except OSError as f:
        log.warning("Figuren: Ablage nicht beschreibbar (%s)", type(f).__name__)
        return {}


def _liste_ok(gueltig) -> bool:
    return isinstance(gueltig, (frozenset, set)) and all(
        isinstance(paar, tuple) and len(paar) == 2 and all(isinstance(wert, str) for wert in paar) for paar in gueltig)


def _figur_aufraeumen(kennung: str, figur: Path, gueltig: frozenset, jetzt: float) -> tuple[int, int]:
    """Raeumt den Ordner einer Kennung, wenn er einer Person gehoert: (entfernte Fassungs-Ordner, stehen gebliebene
    Eintraege). Einer Person gehoert er, wenn darin ein Fassungs-Ordner mit clip.mp4, ein .weg-Ordner, ein
    temporaerer Ordner von person_dateien (.person-*.teil, mit oder ohne Inhalt; der Name bleibt, auch wenn sein
    Entfernen halb scheitert) oder ein anderer temporaerer Ordner mit clip.mp4 liegt; sonst (Bildfigur) wird nichts
    angefasst."""
    eintraege = [(e.name, figur / e.name) for e in list(os.scandir(figur))]
    loesch = [p for n, p in eintraege if LOESCH_MUSTER.fullmatch(n) and _ordner_ok(p, figur)]
    personen = [p for n, p in eintraege
                if FASSUNG_MUSTER.fullmatch(n) and _ordner_ok(p, figur) and _echte_datei(p / CLIP, p)]
    reste = [p for n, p in eintraege if REST_MUSTER.fullmatch(n) and not verknuepfung(p)]
    person_reste = [p for p in reste if _ordner_ok(p, figur)
                    and (PERSON_REST_MUSTER.fullmatch(p.name) or _echte_datei(p / CLIP, p))]
    if not loesch and not personen and not person_reste:
        return 0, 0
    noch_gueltig = any(k == kennung for k, _ in gueltig)
    entfernt = bleibt = 0
    for ordner in loesch + [p for p in personen if (kennung, p.name) not in gueltig]:
        if _person_entfernen(ordner, figur):
            entfernt += 1
        else:
            bleibt += 1
    for rest in reste:
        frist = LIPPEN_REST_SEKUNDEN_MAX if rest.name.startswith(LIPPEN_REST_PRAEFIX) else VORBEREITUNG_SEKUNDEN_MAX
        if noch_gueltig and jetzt - os.lstat(rest).st_mtime <= frist:
            continue                                  # eine Vorbereitung oder ein Lippen-Lauf kann noch laufen
        if not _rest_entfernen(rest, figur):
            bleibt += 1
    if not list(os.scandir(figur)):
        try:
            os.rmdir(figur)
        except OSError:
            bleibt += 1
    return entfernt, bleibt


def personen_aufraeumen(gueltig: frozenset[tuple[str, str]], wurzel: Path | None = None) -> int:
    """Entfernt jeden Fassungs-Ordner einer Person (mit clip.mp4 als echter Datei), dessen (kennung, fassung) nicht in
    `gueltig` steht, samt lippen/, und versucht jeden halb geloeschten .weg-Ordner erneut. Unter dem Ordner einer
    Person gehen auch liegen gebliebene temporaere Ordner und Dateien: steht die Kennung nicht mehr in `gueltig`,
    alle, sonst nur die aelter als VORBEREITUNG_SEKUNDEN_MAX (die eines Lippen-Laufs, LIPPEN_REST_PRAEFIX, erst
    aelter als LIPPEN_REST_SEKUNDEN_MAX). Ein danach leerer Ordner der Kennung geht mit. Ordner
    von Bildfiguren und Verknuepfungen bleiben unberuehrt. Ist `gueltig` keine Menge aus Paaren von Texten, wird
    nichts entfernt. Gibt die Zahl der entfernten Fassungs-Ordner zurueck; bleibt etwas stehen, das weg sollte, sagt
    das eine Logzeile (nur mit Zahl). Wirft nie."""
    if not _liste_ok(gueltig):
        log.warning("Figuren: Liste der Personen nicht lesbar, nichts aufgeraeumt")
        return 0
    entfernt = bleibt = 0
    jetzt = time.time()
    try:
        wurzel = Path(wurzel) if wurzel is not None else ablage()
        if not wurzel.is_dir():
            return 0
        for k in list(os.scandir(wurzel)):
            figur = wurzel / k.name
            if not KENNUNG_MUSTER.fullmatch(k.name) or not _ordner_ok(figur, wurzel):
                continue
            try:
                weg, steht = _figur_aufraeumen(k.name, figur, gueltig, jetzt)
            except OSError as f:
                log.warning("Figuren: Ordner einer Figur nicht lesbar (%s)", type(f).__name__)
                weg, steht = 0, 1
            entfernt += weg
            bleibt += steht
    except OSError as f:
        log.warning("Figuren: Ablage nicht lesbar (%s)", type(f).__name__)
        bleibt += 1
    if entfernt:
        log.info("Figuren: %d Fassungs-Ordner von Personen entfernt", entfernt)
    if bleibt:
        log.warning("Figuren: Aufraeumen unvollstaendig, %d Eintraege von Personen bleiben stehen", bleibt)
    return entfernt


def lippen_pfad(kennung: str, fassung: str, schluessel: str, wurzel: Path | None = None) -> Path | None:
    """<wurzel>/<kennung>/<fassung>/lippen/<schluessel>.mp4; der Ordner lippen/ ist danach angelegt. None, wenn Kennung,
    Fassung oder Schluessel nicht dem Muster genuegen, der Fassungs-Ordner fehlt oder etwas eine Verknuepfung ist."""
    if not _gueltig(kennung, fassung) or not isinstance(schluessel, str) or not SCHLUESSEL_MUSTER.fullmatch(schluessel):
        return None
    try:
        wurzel = Path(wurzel) if wurzel is not None else ablage()
        figur, ordner = wurzel / kennung, wurzel / kennung / fassung
        if not _ordner_ok(figur, wurzel) or not _ordner_ok(ordner, figur):
            return None
        lippen = ordner / LIPPEN_ORDNER
        if not os.path.lexists(lippen):
            lippen.mkdir(exist_ok=True)
        if not _ordner_ok(lippen, ordner):
            log.warning("Figuren: Ordner der Lippen-Clips ist eine Verknuepfung oder liegt woanders")
            return None
        return lippen / f"{schluessel}.mp4"
    except OSError as f:
        log.warning("Figuren: Ordner der Lippen-Clips nicht angelegt (%s)", type(f).__name__)
        return None


def lippen_begrenzen(kennung: str, fassung: str, wurzel: Path | None = None) -> int:
    """Laesst in lippen/ die LIPPEN_BEHALTEN juengsten Lippen-Clips (<schluessel>.mp4, echte Dateien) und entfernt
    die aelteren; andere Eintraege bleiben. Gibt die Zahl der entfernten zurueck. Wirft nie."""
    if not _gueltig(kennung, fassung):
        return 0
    entfernt = 0
    try:
        wurzel = Path(wurzel) if wurzel is not None else ablage()
        figur, ordner = wurzel / kennung, wurzel / kennung / fassung
        lippen = ordner / LIPPEN_ORDNER
        if not _ordner_ok(figur, wurzel) or not _ordner_ok(ordner, figur) or not _ordner_ok(lippen, ordner):
            return 0
        clips: list[tuple[float, str]] = []
        for e in os.scandir(lippen):
            name, _, endung = e.name.rpartition(".")
            if endung != "mp4" or not SCHLUESSEL_MUSTER.fullmatch(name):
                continue
            st = os.lstat(e.path)
            if stat.S_ISREG(st.st_mode) and not getattr(st, "st_file_attributes", 0) & getattr(
                    stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                clips.append((st.st_mtime, e.path))
        clips.sort(reverse=True)
        for _, pfad in clips[LIPPEN_BEHALTEN:]:
            try:
                os.remove(pfad)
                entfernt += 1
            except OSError as f:
                log.warning("Figuren: Lippen-Clip nicht entfernt (%s)", type(f).__name__)
    except OSError as f:
        log.warning("Figuren: Lippen-Clips nicht begrenzt (%s)", type(f).__name__)
    return entfernt

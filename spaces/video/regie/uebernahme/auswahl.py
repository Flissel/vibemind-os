"""Auswahl-Dateien lesen und pruefen (Schritt 1) und ``stand`` setzen (Schritt 7).

Der Vorbilder-Dienst an der Zentrale schreibt ``knowledge/Vorbilder/Auswahl/<kurzname>-<nr>.json``; der
Wissens-Spiegel bringt sie an den PC. Eine Datei zaehlt nur in genau der Form des Dienstes (Entwurf, Abschnitt 1).
Alles andere bleibt liegen, mit einem festen Satz ohne fremden Text. Die Datei ist fremde Eingabe: gelesen wird nur
eine echte Datei bis ``AUSWAHL_MAX_BYTES``, und kein Pfad entsteht aus ihrem Inhalt.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from spaces.video.regie.katalog.holer import ADRESSE

from .grenzen import AUSWAHL_MAX_BYTES, AUSWAHLDATEI, FORMAT, WUNSCH_MAX, ZEITPUNKT
from .wissen import umweg

LOG = logging.getLogger("regie.uebernahme.auswahl")

OFFEN = "offen"
UEBERNOMMEN = "uebernommen"
STAENDE = (OFFEN, UEBERNOMMEN)
OHNE_NAMEN = "Datei ohne passenden Namen"

SATZ_NAME = "Der Name passt nicht auf <kurzname>-<nummer>.json."
SATZ_KEINE_DATEI = "Die Datei ist eine Verknüpfung oder keine Datei; gelesen wird sie nicht."
SATZ_GROSS = f"Die Datei ist größer als {AUSWAHL_MAX_BYTES // 1024} KB."
SATZ_JSON = "Die Datei ist kein gültiges JSON-Objekt."
SATZ_NICHT_LESBAR = "Die Datei ist nicht lesbar."
SATZ_FASSUNG = "Die Fassung der Datei ist nicht 1."
SATZ_MARKE = "Marke oder Nummer passen nicht zum Namen der Datei."
SATZ_STAND = "Der Stand ist weder offen noch uebernommen."
SATZ_ZEIT = "Die Zeit der Auswahl hat nicht die erwartete Form."
SATZ_JA = "Alte Auswahl ohne Ja zum Laden; im Chat zurücknehmen und neu auswählen."
SATZ_ADRESSE = "Die Adresse hat nicht die erlaubte Form."
SATZ_WUNSCH = f"Der Wunsch ist kein Text oder länger als {WUNSCH_MAX} Zeichen."
SATZ_STUFE_2 = "Erklärvideos übernimmt erst Stufe 2."
SATZ_FORMAT = "Unbekanntes Format."


@dataclass(frozen=True)
class Auswahl:
    """Eine gepruefte Auswahl. ``datei`` ist der Pfad im Auswahl-Ordner (aus dem Namen gebildet, nie aus dem Inhalt)."""

    marke: str
    nummer: int
    adresse: str
    format: str
    gewaehlt_am: str
    wunsch: str
    stand: str
    datei: Path
    laden_erlaubt: bool = False       # nur aus ``herunterladen_erlaubt: true`` einer offenen, gepruefte Datei

    @property
    def schluessel(self) -> str:
        """Marke, Nummer und ``gewaehlt_am``: eine neue Auswahl derselben Nummer ist ein neuer Schluessel."""
        return f"{self.marke}-{self.nummer}@{self.gewaehlt_am}"

    @property
    def anzeige(self) -> str:
        return f"{self.marke} Nummer {self.nummer}"


@dataclass(frozen=True)
class Liegen:
    """Eine Datei, die liegen bleibt: ``name`` zum Anzeigen (nie der fremde Dateiname), ``satz`` warum."""

    name: str
    satz: str


class _Ungueltig(Exception):
    pass


def _keine_konstante(_: str) -> float:
    raise ValueError("NaN und Infinity sind kein JSON")


def _echte_datei(datei: Path) -> bool:
    try:
        return (datei.is_file() and not datei.is_symlink() and not umweg(datei)
                and datei.resolve() == datei.parent.resolve() / datei.name)
    except (OSError, ValueError):
        return False


def _roh(datei: Path) -> bytes:
    if not _echte_datei(datei):
        raise _Ungueltig(SATZ_KEINE_DATEI)
    try:
        with datei.open("rb") as strom:
            return strom.read(AUSWAHL_MAX_BYTES + 1)
    except OSError:
        raise _Ungueltig(SATZ_NICHT_LESBAR) from None


def _lesen(datei: Path, roh: bytes | None = None) -> dict:
    roh = _roh(datei) if roh is None else roh
    if len(roh) > AUSWAHL_MAX_BYTES:
        raise _Ungueltig(SATZ_GROSS)
    try:
        daten = json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _Ungueltig(SATZ_JSON) from None
    if not isinstance(daten, dict):
        raise _Ungueltig(SATZ_JSON)
    return daten


def _zeitpunkt(wert: object) -> bool:
    if not isinstance(wert, str) or not ZEITPUNKT.fullmatch(wert):
        return False
    try:
        datetime.strptime(wert, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _ganzzahl(wert: object) -> bool:
    return isinstance(wert, int) and not isinstance(wert, bool)


def _pruefen(daten: dict, marke: str, nummer: int, datei: Path) -> Auswahl:
    if not _ganzzahl(daten.get("fassung")) or daten.get("fassung") != 1:
        raise _Ungueltig(SATZ_FASSUNG)
    if daten.get("marke") != marke or not _ganzzahl(daten.get("nummer")) or daten.get("nummer") != nummer:
        raise _Ungueltig(SATZ_MARKE)
    if daten.get("stand") not in STAENDE:
        raise _Ungueltig(SATZ_STAND)
    if not _zeitpunkt(daten.get("gewaehlt_am")):
        raise _Ungueltig(SATZ_ZEIT)
    stand = daten["stand"]
    adresse = daten.get("adresse")
    wunsch = daten.get("wunsch")
    format_ = daten.get("format")
    if stand == OFFEN:
        if daten.get("herunterladen_erlaubt") is not True:
            raise _Ungueltig(SATZ_JA)
        if not isinstance(adresse, str) or not ADRESSE.fullmatch(adresse):
            raise _Ungueltig(SATZ_ADRESSE)
        if not isinstance(wunsch, str) or len(wunsch) > WUNSCH_MAX:
            raise _Ungueltig(SATZ_WUNSCH)
        if format_ != FORMAT:
            raise _Ungueltig(SATZ_STUFE_2 if format_ == "erklaervideo" else SATZ_FORMAT)
    return Auswahl(marke=marke, nummer=nummer, adresse=adresse if isinstance(adresse, str) else "",
                   format=format_ if isinstance(format_, str) else "", gewaehlt_am=daten["gewaehlt_am"],
                   wunsch=wunsch if isinstance(wunsch, str) else "", stand=stand, datei=datei,
                   laden_erlaubt=stand == OFFEN and daten.get("herunterladen_erlaubt") is True)


def auswahlen(ordner: Path) -> tuple[list[Auswahl], list[Liegen]]:
    """Alle Auswahl-Dateien in ``ordner``: gepruefte (aelteste ``gewaehlt_am`` zuerst, dann nach Name) und solche,
    die liegen bleiben. Fehlt der Ordner oder ist er eine Verknuepfung, gibt es nichts."""
    ordner = Path(ordner)
    try:
        if not ordner.is_dir() or ordner.is_symlink() or umweg(ordner):
            return [], []
        namen = sorted(eintrag.name for eintrag in ordner.iterdir())
    except OSError:
        LOG.warning("Auswahl-Ordner nicht lesbar")
        return [], []
    gut: list[Auswahl] = []
    liegen: list[Liegen] = []
    for name in namen:
        if name.endswith(".tmp"):             # halb geschriebene Datei des Dienstes
            continue
        teile = AUSWAHLDATEI.fullmatch(name)
        if teile is None:
            liegen.append(Liegen(OHNE_NAMEN, SATZ_NAME))
            continue
        marke, nummer = teile[1], int(teile[2])
        datei = ordner / name
        try:
            gut.append(_pruefen(_lesen(datei), marke, nummer, datei))
        except _Ungueltig as grund:
            liegen.append(Liegen(f"{marke} Nummer {nummer}", str(grund)))
    gut.sort(key=lambda a: (a.gewaehlt_am, a.datei.name))
    return gut, liegen


FEHLT, GUT, UNKLAR = "fehlt", "gut", "unklar"


def eine_lesen(ordner: Path, name: str) -> tuple[str, Auswahl | None]:
    """Genau die Datei ``<ordner>/<name>.json`` (``name`` = ``<kurzname>-<nummer>``): ``(FEHLT, None)``, wenn sie nicht
    da ist (oder der Ordner nicht); ``(GUT, Auswahl)``, wenn sie gueltig ist; ``(UNKLAR, None)``, wenn sie da, aber
    unlesbar, halb geschrieben oder ungueltig ist (Pruefung, Fund 4: das ist kein Zuruecknehmen)."""
    teile = AUSWAHLDATEI.fullmatch(f"{name}.json") if isinstance(name, str) else None
    if teile is None:
        return UNKLAR, None
    ordner = Path(ordner)
    datei = ordner / f"{name}.json"
    try:
        if not ordner.is_dir() or ordner.is_symlink() or umweg(ordner):
            return FEHLT, None
        if not os.path.lexists(datei):
            return FEHLT, None
        return GUT, _pruefen(_lesen(datei), teile[1], int(teile[2]), datei)
    except _Ungueltig:
        return UNKLAR, None
    except OSError:
        return UNKLAR, None


def stand_setzen(auswahl: Auswahl, stand: str) -> bool:
    """Setzt ``stand`` in der Datei der Auswahl, nur wenn sie noch dieselbe Auswahl ist (Marke, Nummer,
    ``gewaehlt_am``); alle anderen Felder bleiben. Schreibt ueber eine Wegwerf-Datei daneben. Unmittelbar vor dem
    Ersetzen wird die Datei noch einmal gelesen: Ist sie weg oder anders als beim ersten Lesen (der Spiegel oder der
    Dienst war schneller), wird nichts geschrieben; eine geloeschte Auswahl entsteht so nie neu. ``True``, wenn
    geschrieben wurde."""
    if stand not in STAENDE:
        raise ValueError("unbekannter Stand")
    try:
        vorher = _roh(auswahl.datei)
        daten = _lesen(auswahl.datei, vorher)
    except _Ungueltig:
        return False
    if (daten.get("marke"), daten.get("nummer"), daten.get("gewaehlt_am")) != (
            auswahl.marke, auswahl.nummer, auswahl.gewaehlt_am):
        return False
    if daten.get("stand") == stand:
        return True
    roh = json.dumps({**daten, "stand": stand}, ensure_ascii=False, indent=1).encode("utf-8")
    try:
        nummer, wegwerf = tempfile.mkstemp(dir=auswahl.datei.parent, prefix=".uebernahme-", suffix=".tmp")
    except OSError:
        return False
    try:
        with os.fdopen(nummer, "wb") as strom:
            strom.write(roh)
            strom.flush()
            os.fsync(strom.fileno())
        try:
            gleich = _roh(auswahl.datei) == vorher
        except _Ungueltig:
            gleich = False
        if not gleich:
            os.unlink(wegwerf)
            LOG.info("Auswahl-Datei hat sich beim Setzen des Stands geaendert; nichts geschrieben")
            return False
        os.replace(wegwerf, auswahl.datei)
    except OSError:
        try:
            os.unlink(wegwerf)
        except OSError:
            pass
        return False
    return True

"""Quellenregister: welche Datei als Fachquelle gilt, vom Betreiber geprueft und eingetragen.

Eine Datei gilt nur durch einen Eintrag im Register der Ablage (``ablage.fachquellen_datei``), den der Betreiber mit
dem Befehl aus ``quellen_befehl`` schreibt, und nur solange ihre rohen Bytes genau die Pruefsumme des Eintrags haben.
Das Register liegt in der Ablage und nicht im Markenordner: Dorthin schreiben auch Agenten. Vorbild ist
``freigabe.py``.

Form, nichts sonst: ``{"version": 1, "quellen": {"<marke>": {"Fachquellen/<datei>": {"pruefsumme", "geprueft_von",
"datum"}}}}``. Fehlt die Datei, ist das Register leer. Laesst sie sich nicht lesen (Verknuepfung, andere Schreibweise,
zu gross, falsche Form, ein ungueltiger Eintrag) oder fehlt die Ablage, ist das ein ``RegisterFehler``, nie ein leeres
Register, und die Datei wird nicht ueberschrieben.

Geschrieben wird nur hier (``eintragen``, ``zuruecknehmen``), ganz oder gar nicht: in eine Nachbardatei, die mit
``os.replace`` an die Stelle tritt. Unmittelbar davor wird das Register noch einmal gelesen; hat es inzwischen ein
anderer geaendert, wird nichts geschrieben. Ein Schloss gibt es wie bei den Freigaben nicht: das kleine Fenster
zwischen diesem Lesen und ``os.replace`` bleibt.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from .ablage import ABLAGE_VAR, ablage, fachquellen_datei
from .fachquelle import Fachquelle, lesen, name_gueltig
from .freigabe import NICHT_LESBAR as _FREIGABEN_NICHT_LESBAR
from .freigabe import FreigabeFehler, _datum_gueltig, _json, _marke_gueltig, _zeigen, anzeige
from .grenzen import ALLGEMEIN

VERSION = 1
REGISTER_MAX_BYTES = 1024 * 1024
PRUEFER_MIN, PRUEFER_MAX = 2, 100               # Zeichen von geprueft_von
NICHT_LESBAR = "Das Quellenregister ist nicht lesbar: "
ANDERE_SEITE = ("Das Quellenregister wurde inzwischen von anderer Seite geändert; nichts geschrieben, bitte noch "
                "einmal versuchen.")
_EINTRAG_SCHLUESSEL = {"pruefsumme", "geprueft_von", "datum"}
_PRUEFSUMME = re.compile(r"[0-9a-f]{64}")


class RegisterFehler(ValueError):
    """Das Register ist nicht lesbar oder ein Eintrag nicht moeglich; die Nachricht ist ein Satz."""


@dataclass(frozen=True)
class Eintrag:
    """Ein Eintrag: die sha256 der geprueften Fassung, wer sie geprueft hat und wann (``JJJJ-MM-TT``)."""

    pruefsumme: str
    geprueft_von: str
    datum: str


Register = dict[str, dict[str, Eintrag]]        # Marke -> Name der Datei -> Eintrag


# --- lesen ------------------------------------------------------------------------------------


def _ort(wurzel: Path | None) -> Path:
    ort = ablage() if wurzel is None else Path(wurzel)
    if ort is None:
        raise RegisterFehler(f"Keine Ablage: {ABLAGE_VAR} fehlt oder zeigt auf keinen Ordner.")
    if not ort.is_dir():
        raise RegisterFehler("Die übergebene Ablage ist kein Ordner.")
    return ort


def _roh(ort: Path) -> bytes | None:
    """Die Bytes des Registers oder ``None``, wenn es fehlt. Wie bei den Freigaben: nur die echte Datei in genau
    dieser Schreibweise, verglichen mit dem Verzeichnis."""
    datei = fachquellen_datei(ort)
    try:
        namen = [eintrag.name for eintrag in ort.iterdir()]
        anders = sorted(n for n in namen if n != datei.name and n.casefold() == datei.name.casefold())
        if anders:
            raise RegisterFehler(f"{NICHT_LESBAR}{_zeigen(anders[0])} hat nicht genau die Schreibweise {datei.name}.")
        if datei.name not in namen:
            return None
        if datei.is_symlink() or datei.resolve() != ort.resolve() / datei.name:
            raise RegisterFehler(f"{NICHT_LESBAR}{datei.name} ist eine Verknüpfung, gelesen wird nur eine echte Datei.")
        if not datei.is_file():
            raise RegisterFehler(f"{NICHT_LESBAR}{datei.name} ist keine Datei.")
        with datei.open("rb") as strom:
            roh = strom.read(REGISTER_MAX_BYTES + 1)
    except OSError as ausnahme:
        raise RegisterFehler(f"{NICHT_LESBAR}{datei.name} ({type(ausnahme).__name__}).") from ausnahme
    if len(roh) > REGISTER_MAX_BYTES:
        raise RegisterFehler(f"{NICHT_LESBAR}{datei.name} ist größer als {REGISTER_MAX_BYTES} Bytes.")
    return roh


def _pruefer_gueltig(wert: object) -> bool:
    """Eine Zeile ohne Rand und Steuerzeichen mit ``PRUEFER_MIN`` bis ``PRUEFER_MAX`` Zeichen."""
    return (isinstance(wert, str) and PRUEFER_MIN <= len(wert) <= PRUEFER_MAX and wert == wert.strip()
            and anzeige(wert) == wert)


def _eintrag(mandant: str, name: str, wert: object) -> Eintrag:
    wo = f"{NICHT_LESBAR}Eintrag {_zeigen(name)} für {mandant}"
    if not name_gueltig(name):
        raise RegisterFehler(f"{wo}: der Name ist ungültig.")
    if not isinstance(wert, dict) or set(wert) != _EINTRAG_SCHLUESSEL:
        raise RegisterFehler(f"{wo}: erlaubt sind genau die Schlüssel pruefsumme, geprueft_von und datum.")
    if not (isinstance(wert["pruefsumme"], str) and _PRUEFSUMME.fullmatch(wert["pruefsumme"])):
        raise RegisterFehler(f"{wo}: pruefsumme muss aus 64 kleinen Hex-Zeichen bestehen.")
    if not _pruefer_gueltig(wert["geprueft_von"]):
        raise RegisterFehler(f"{wo}: geprueft_von ist ungültig.")
    if not _datum_gueltig(wert["datum"]):
        raise RegisterFehler(f"{wo}: datum ist kein gültiges Datum JJJJ-MM-TT.")
    return Eintrag(**wert)


def _form(roh: bytes) -> Register:
    try:
        daten = _json(roh)
    except FreigabeFehler as fehler:            # _json nennt die Freigaben; hier geht es um das Quellenregister
        raise RegisterFehler(NICHT_LESBAR + str(fehler).removeprefix(_FREIGABEN_NICHT_LESBAR)) from fehler
    if not isinstance(daten, dict) or set(daten) != {"version", "quellen"}:
        raise RegisterFehler(f"{NICHT_LESBAR}erlaubt sind genau die Schlüssel version und quellen.")
    if type(daten["version"]) is not int or daten["version"] != VERSION:
        raise RegisterFehler(f"{NICHT_LESBAR}version muss {VERSION} sein.")
    quellen = daten["quellen"]
    if not isinstance(quellen, dict):
        raise RegisterFehler(f"{NICHT_LESBAR}quellen muss ein Objekt sein.")
    register: Register = {}
    for mandant, eintraege in sorted(quellen.items()):
        if not _marke_gueltig(mandant) or mandant == ALLGEMEIN or not isinstance(eintraege, dict):
            raise RegisterFehler(f"{NICHT_LESBAR}Marke {_zeigen(mandant)} ist ungültig oder kein Objekt.")
        register[mandant] = {name: _eintrag(mandant, name, wert) for name, wert in sorted(eintraege.items())}
    return register


def _lesen(ort: Path) -> tuple[bytes | None, Register]:
    """Die gelesenen Bytes (``None``: das Register fehlt) und die Eintraege. Die Bytes braucht ``_schreiben``."""
    roh = _roh(ort)
    return roh, ({} if roh is None else _form(roh))


def register_lesen(wurzel: Path | None = None) -> Register:
    """Alle Eintraege der Ablage ``wurzel`` (ohne: die Ablage aus der Umgebung), je Marke und nach Namen sortiert.
    Fehlt die Datei, ``{}``; ohne Ablage oder nicht lesbar ``RegisterFehler``."""
    return _lesen(_ort(wurzel))[1]


def eintrag_fuer(mandant: str, quelle: Fachquelle, wurzel: Path | None = None) -> tuple[Eintrag | None, str | None]:
    """``(Eintrag, None)``, wenn ``quelle`` in genau dieser Fassung fuer ``mandant`` eingetragen ist, sonst
    ``(None, Grund)``. Ein nicht lesbares Register und eine fehlende Ablage sind ``RegisterFehler``."""
    eintrag = register_lesen(wurzel).get(mandant, {}).get(quelle.name)
    if eintrag is None:
        return None, f"{quelle.name} steht nicht im Quellenregister."
    if eintrag.pruefsumme != quelle.pruefsumme:
        return None, f"{quelle.name} hat sich seit der Prüfung geändert."
    return eintrag, None


# --- schreiben --------------------------------------------------------------------------------


def _noch_gelesen(ort: Path, vorher: bytes | None) -> bool:
    try:
        return _roh(ort) == vorher
    except RegisterFehler:
        return False


def _schreiben(ort: Path, register: Register, vorher: bytes | None) -> None:
    """Das ganze Register ersetzen, wenn seine Bytes noch ``vorher`` sind (``None``: es fehlte), sonst
    ``RegisterFehler`` mit ``ANDERE_SEITE``. Scheitert etwas, bleibt die alte Datei, und die Nachbardatei geht weg."""
    datei = fachquellen_datei(ort)
    daten = {"version": VERSION, "quellen": {
        mandant: {name: asdict(eintrag) for name, eintrag in eintraege.items()}
        for mandant, eintraege in register.items() if eintraege}}
    roh = (json.dumps(daten, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(roh) > REGISTER_MAX_BYTES:
        raise RegisterFehler(f"Das Quellenregister würde größer als {REGISTER_MAX_BYTES} Bytes; nichts geschrieben.")
    neu: str | None = None
    try:
        griff, neu = tempfile.mkstemp(dir=ort, prefix=f".{datei.name}.", suffix=".neu")
        with os.fdopen(griff, "wb") as strom:
            strom.write(roh)
            strom.flush()
            os.fsync(strom.fileno())
        if not _noch_gelesen(ort, vorher):
            raise RegisterFehler(ANDERE_SEITE)
        os.replace(neu, datei)
        neu = None
    except OSError as ausnahme:
        raise RegisterFehler(f"Das Quellenregister konnte nicht geschrieben werden ({type(ausnahme).__name__}); die "
                             "bisherige Datei bleibt unverändert.") from ausnahme
    finally:
        if neu is not None:
            with contextlib.suppress(OSError):
                os.unlink(neu)


def angaben_pruefen(mandant: object, geprueft_von: object) -> str:
    """Marke und Pruefer vor einem Eintrag; gibt ``geprueft_von`` ohne Rand zurueck, sonst ``RegisterFehler``."""
    if not _marke_gueltig(mandant) or mandant == ALLGEMEIN:
        raise RegisterFehler(f"Marke {_zeigen(mandant)} ist ungültig: Erlaubt ist die Kennung einer Marke, klein "
                             f"geschrieben, nicht {ALLGEMEIN}.")
    # nur Leerzeichen am Rand zaehlen nicht; ein Umbruch am Rand ist schon keine Zeile mehr
    pruefer = geprueft_von.strip(" ") if isinstance(geprueft_von, str) else geprueft_von
    if not isinstance(pruefer, str) or not _pruefer_gueltig(pruefer):
        raise RegisterFehler(f"geprueft_von muss eine Zeile mit {PRUEFER_MIN} bis {PRUEFER_MAX} Zeichen sein.")
    return pruefer


def eintragen(mandant: str, name: str, geprueft_von: str, *, heute: date, erwartet: str,
              wurzel: Path | None = None) -> Eintrag:
    """Die Datei ``name`` der Marke ``mandant`` als geprueft eintragen, genau in der Fassung, die der Betreiber gesehen
    hat: ``erwartet`` ist die Pruefsumme aus der Vorschau. Die Datei wird frisch gelesen (``FachquelleFehler``, wenn
    sie nichts taugt); hat sie eine andere Pruefsumme, ``RegisterFehler``, und nichts wird geschrieben. Ersetzt einen
    frueheren Eintrag derselben Datei und laesst alle anderen stehen. Ruft nur der Befehl des Betreibers."""
    pruefer = angaben_pruefen(mandant, geprueft_von)
    ort = _ort(wurzel)
    roh, register = _lesen(ort)
    if lesen(mandant, name).pruefsumme != erwartet:
        raise RegisterFehler(f"{name} wurde seit der Vorschau geändert, nichts geschrieben.")
    eintrag = Eintrag(pruefsumme=erwartet, geprueft_von=pruefer,
                      datum=date(heute.year, heute.month, heute.day).isoformat())
    _schreiben(ort, {**register, mandant: {**register.get(mandant, {}), name: eintrag}}, roh)
    return eintrag


def zuruecknehmen(mandant: str, name: str, *, wurzel: Path | None = None) -> bool:
    """Den Eintrag entfernen, die Datei selbst bleibt; ``False``, wenn es keinen gibt. Ruft nur der Befehl des
    Betreibers."""
    ort = _ort(wurzel)
    roh, register = _lesen(ort)
    if name not in register.get(mandant, {}):
        return False
    rest = {n: eintrag for n, eintrag in register[mandant].items() if n != name}
    _schreiben(ort, {**register, mandant: rest}, roh)
    return True

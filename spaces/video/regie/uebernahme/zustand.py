"""Eigener Zustand der Uebernahme am PC: je Auswahl (Marke, Nummer, ``gewaehlt_am``), Tageszaehler, Sperre.

Liegt unter ``<Ablage>/uebernahme/`` und nie im Wissen: Was gescheitert ist, steht hier, die Auswahl-Datei bleibt
``offen`` (Entwurf, Abschnitt 7). Eine neue Auswahl derselben Nummer hat ein neues ``gewaehlt_am`` und damit einen
frischen Eintrag. Eine kaputte Zustandsdatei wird zur Seite gelegt, nie geloescht.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import psutil

LOG = logging.getLogger("regie.uebernahme.zustand")

ORDNER = "uebernahme"
ZUSTAND = "zustand.json"
SPERRE = "sperre"
TAGE_BEHALTEN = 40
ZUSTAND_MAX_BYTES = 4 * 1024 * 1024
_FASSUNG_NAME = re.compile(r"[a-z][a-z0-9]{1,30}-[1-9][0-9]{0,8}")


def uebernahme_ordner(wurzel: Path) -> Path:
    """``<Ablage>/uebernahme``: Zustand, Sperre, Fassungen und Wegwerf-Ordner fuer Laura."""
    return Path(wurzel) / ORDNER


def _jetzt_text() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomar_schreiben(datei: Path, roh: bytes) -> None:
    nummer, wegwerf = tempfile.mkstemp(dir=datei.parent, prefix=f".{datei.name}-", suffix=".tmp")
    try:
        with os.fdopen(nummer, "wb") as strom:
            strom.write(roh)
            strom.flush()
            os.fsync(strom.fileno())
        os.replace(wegwerf, datei)
    except BaseException:
        try:
            os.unlink(wegwerf)
        except OSError:
            pass
        raise


class Zustand:
    """Inhalt von ``zustand.json``: ``auswahlen`` (Schluessel -> Eintrag) und ``tage`` (Datum -> begonnene Ladevorgaenge)."""

    def __init__(self, ordner: Path, auswahlen: dict[str, dict] | None = None,
                 tage: dict[str, int] | None = None) -> None:
        self.ordner = Path(ordner)
        self._auswahlen: dict[str, dict] = auswahlen or {}
        self._tage: dict[str, int] = tage or {}

    @classmethod
    def laden(cls, ordner: Path) -> Zustand:
        datei = Path(ordner) / ZUSTAND
        if not datei.exists():
            return cls(ordner)
        try:
            with datei.open("rb") as strom:
                roh = strom.read(ZUSTAND_MAX_BYTES + 1)
            daten = json.loads(roh.decode("utf-8"))
            if (len(roh) > ZUSTAND_MAX_BYTES or not isinstance(daten, dict) or daten.get("fassung") != 1
                    or not isinstance(daten.get("auswahlen"), dict) or not isinstance(daten.get("tage"), dict)
                    or not all(isinstance(e, dict) for e in daten["auswahlen"].values())
                    or not all(isinstance(n, int) for n in daten["tage"].values())):
                raise ValueError("Form")
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            beiseite = datei.with_name(f"{ZUSTAND}.kaputt-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}")
            try:
                os.replace(datei, beiseite)
            except OSError:
                LOG.warning("Kaputte Zustandsdatei laesst sich nicht zur Seite legen")
            LOG.warning("Zustandsdatei kaputt, beginne leer")
            return cls(ordner)
        return cls(ordner, daten["auswahlen"], daten["tage"])

    def speichern(self) -> None:
        self.ordner.mkdir(parents=True, exist_ok=True)
        roh = json.dumps({"fassung": 1, "auswahlen": self._auswahlen, "tage": self._tage}, ensure_ascii=False,
                         indent=1, sort_keys=True).encode("utf-8")
        _atomar_schreiben(self.ordner / ZUSTAND, roh)

    def eintraege(self) -> dict[str, dict]:
        return {schluessel: dict(eintrag) for schluessel, eintrag in self._auswahlen.items()}

    def eintrag(self, schluessel: str) -> dict:
        return dict(self._auswahlen.get(schluessel, {}))

    def setzen(self, schluessel: str, **werte: Any) -> None:
        eintrag = self._auswahlen.setdefault(schluessel, {})
        eintrag.update(werte)
        eintrag["aktualisiert"] = _jetzt_text()

    def entfernen(self, schluessel: str, *felder: str) -> None:
        eintrag = self._auswahlen.get(schluessel)
        if eintrag is not None:
            for feld in felder:
                eintrag.pop(feld, None)

    def versuche(self, schluessel: str) -> int:
        wert = self._auswahlen.get(schluessel, {}).get("versuche", 0)
        return wert if isinstance(wert, int) else 0

    def versuch_beginnen(self, schluessel: str, heute: date) -> None:
        """Ein Ladevorgang beginnt: zaehlt als Versuch der Auswahl und fuer den Tag."""
        self.setzen(schluessel, versuche=self.versuche(schluessel) + 1)
        tag = heute.isoformat()
        self._tage[tag] = self._tage.get(tag, 0) + 1
        grenze = (heute - timedelta(days=TAGE_BEHALTEN)).isoformat()
        self._tage = {t: n for t, n in self._tage.items() if t >= grenze}

    def versuch_zuruecknehmen(self, schluessel: str, heute: date) -> None:
        """Der eben begonnene Ladevorgang hat nie geladen (Lade-Programm fehlt): zaehlt weder als Versuch noch fuer den
        Tag (Pruefung, Fund 12b)."""
        self.setzen(schluessel, versuche=max(0, self.versuche(schluessel) - 1))
        tag = heute.isoformat()
        if self._tage.get(tag, 0) > 0:
            self._tage[tag] -= 1

    def heute_begonnen(self, heute: date) -> int:
        return self._tage.get(heute.isoformat(), 0)


def prozess_pruefen(pid: int, start: float) -> bool | None:
    """Ist ``pid`` derselbe Prozess (Startzeit auf eine Sekunde genau)? ``True`` nachweislich ja, ``False``
    nachweislich nein (kein solcher Prozess oder andere Startzeit), ``None``, wenn sich die Startzeit nicht lesen
    laesst (kein Zugriff, Zombie)."""
    try:
        return abs(psutil.Process(pid).create_time() - start) < 1.0
    except (psutil.AccessDenied, psutil.ZombieProcess):   # ZombieProcess erbt von NoSuchProcess: zuerst
        return None
    except psutil.NoSuchProcess:
        return False
    except (OSError, ValueError, OverflowError):
        return None


def prozess_lebt(pid: int, start: float) -> bool:
    """Fuer die Sperre: lebt im Zweifel (ungeklaert heisst belegt)."""
    return prozess_pruefen(pid, start) is not False


class SperreBelegt(Exception):
    """Eine andere Uebernahme laeuft gerade."""


class Sperre:
    """Eine Uebernahme zur selben Zeit: ``<ordner>/sperre`` exklusiv anlegen, mit PID, Startzeit und einer
    Zufallsmarke darin.

    Die Sperre eines Prozesses, der nicht mehr lebt, wird nur atomar uebernommen: umbenennen auf einen eigenen Namen
    (das gelingt hoechstens einem), dann pruefen, dass es noch genau die als verwaist gelesene ist. Ist sie inzwischen
    eine frische (ein anderer war schneller), kommt sie unveraendert zurueck, und diese Sperre gilt als belegt. Eine
    unlesbare gilt als belegt. Freigegeben wird nur die eigene (gleicher Inhalt)."""

    def __init__(self, ordner: Path, *, lebt: Callable[[int, float], bool] = prozess_lebt) -> None:
        self.datei = Path(ordner) / SPERRE
        self._lebt = lebt
        self._inhalt = b""

    def __enter__(self) -> Sperre:
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        eigen = psutil.Process(os.getpid())
        self._inhalt = json.dumps({"pid": eigen.pid, "start": eigen.create_time(),
                                   "marke": secrets.token_hex(8)}).encode("utf-8")
        for _ in range(2):
            try:
                nummer = os.open(self.datei, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                try:
                    alt = self.datei.read_bytes()
                except OSError:
                    raise SperreBelegt("Eine andere Übernahme läuft gerade.") from None
                if not self._verwaist():
                    raise SperreBelegt("Eine andere Übernahme läuft gerade.") from None
                self._verwaiste_entfernen(alt)
                continue
            with os.fdopen(nummer, "wb") as strom:
                strom.write(self._inhalt)
            return self
        raise SperreBelegt("Eine andere Übernahme läuft gerade.")

    def _verwaiste_entfernen(self, alt: bytes) -> None:
        """Nimmt die als verwaist gelesene Sperre (Inhalt ``alt``) weg, atomar und nur genau diese."""
        eigen = self.datei.with_name(f".{SPERRE}-{secrets.token_hex(8)}")
        try:
            os.rename(self.datei, eigen)
        except FileNotFoundError:
            return                                   # ein anderer hat sie schon genommen; neu versuchen
        except OSError:
            raise SperreBelegt("Eine andere Übernahme läuft gerade.") from None
        try:
            gleich = eigen.read_bytes() == alt
        except OSError:
            gleich = False
        if gleich:
            eigen.unlink(missing_ok=True)
            return
        try:                                         # eine frische Sperre: unveraendert zurueck, nie ueberschreiben
            os.link(eigen, self.datei)
            eigen.unlink()
        except OSError:
            LOG.warning("Fremde Sperre liess sich nicht zuruecklegen")
        raise SperreBelegt("Eine andere Übernahme läuft gerade.")

    def _verwaist(self) -> bool:
        try:
            daten = json.loads(self.datei.read_text(encoding="utf-8"))
            pid, start = daten["pid"], daten["start"]
            if not isinstance(pid, int) or not isinstance(start, (int, float)):
                return False
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return not self._lebt(pid, float(start))

    def __exit__(self, *_: object) -> None:
        try:
            if self.datei.read_bytes() == self._inhalt:
                self.datei.unlink()
        except OSError:
            LOG.warning("Sperre laesst sich nicht entfernen")


def fassung_anlegen(ordner: Path, name: str, jetzt: datetime) -> Path:
    """Neuer Ordner ``<ordner>/<kurzname>-<nr>/<Zeitstempel>``; gibt es ihn schon, mit ``-2``, ``-3`` dahinter.
    Nichts wird ueberschrieben. ``name`` muss die gepruefte Form ``<kurzname>-<nr>`` haben."""
    if not isinstance(name, str) or not _FASSUNG_NAME.fullmatch(name):
        raise ValueError("Name der Fassung hat nicht die Form <kurzname>-<nr>.")
    basis = Path(ordner) / name
    basis.mkdir(parents=True, exist_ok=True)
    stempel = jetzt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    for zaehler in range(1, 1000):
        ziel = basis / (stempel if zaehler == 1 else f"{stempel}-{zaehler}")
        try:
            ziel.mkdir()
        except FileExistsError:
            continue
        return ziel
    raise ValueError("Kein freier Name für die Fassung.")

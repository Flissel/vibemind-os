"""Eigener Zustand der Uebernahme am PC: je Auswahl (Marke, Nummer, ``gewaehlt_am``), Tageszaehler, Sperre.

Liegt unter ``<Ablage>/uebernahme/`` und nie im Wissen: Was gescheitert ist, steht hier, die Auswahl-Datei bleibt
``offen`` (Entwurf, Abschnitt 7). Eine neue Auswahl derselben Nummer hat ein neues ``gewaehlt_am`` und damit einen
frischen Eintrag. Eine kaputte Zustandsdatei wird zur Seite gelegt, nie geloescht.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import re
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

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


class SperreBelegt(Exception):
    """Eine andere Uebernahme laeuft gerade (oder es ist unklar, ob; dann haelt niemand)."""


_BELEGT = "Eine andere Übernahme läuft gerade."
_SPERRE_BELEGT = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)


def _sperren(griff: int) -> bool:
    """Ein Versuch; ``False``, wenn ein anderer die Sperre haelt."""
    try:
        if sys.platform == "win32":
            os.lseek(griff, 0, os.SEEK_SET)      # gesperrt wird das erste Byte, auch wenn die Datei leer ist
            msvcrt.locking(griff, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as ausnahme:
        if ausnahme.errno in _SPERRE_BELEGT:
            return False
        raise
    return True


def _entsperren(griff: int) -> None:
    if sys.platform == "win32":
        os.lseek(griff, 0, os.SEEK_SET)
        msvcrt.locking(griff, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(griff, fcntl.LOCK_UN)


class Sperre:
    """Eine Uebernahme zur selben Zeit: die Sperre des Betriebssystems auf ``<ordner>/sperre``.

    Gesperrt ist, was das Betriebssystem sperrt, nie das Dasein oder der Inhalt der Datei (Nachpruefung I, wie
    ``werkzeuge.lauf.sperre``). Es gibt darum keinen Schritt, der eine verwaiste Sperre uebernimmt oder zuruecklegt:
    Stirbt der Halter, gibt das Betriebssystem sie frei, und die Datei bleibt liegen; sie wird nie geloescht (ein
    Loeschen liesse einen zweiten auf einer neuen Datei sperren). Jeder unklare Fehler heisst ``SperreBelegt``: Im
    Zweifel haelt niemand. Nicht verschachtelbar: Auch derselbe Prozess bekommt sie kein zweites Mal."""

    def __init__(self, ordner: Path) -> None:
        self.datei = Path(ordner) / SPERRE
        self._griff: int | None = None

    def __enter__(self) -> Sperre:
        try:
            self.datei.parent.mkdir(parents=True, exist_ok=True)
            griff = os.open(self.datei, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            raise SperreBelegt(_BELEGT) from None
        try:
            gesperrt = _sperren(griff)
        except OSError:
            gesperrt = False
        if not gesperrt:
            os.close(griff)
            raise SperreBelegt(_BELEGT)
        self._griff = griff
        return self

    def __exit__(self, *_: object) -> None:
        griff, self._griff = self._griff, None
        if griff is None:
            return
        try:
            _entsperren(griff)
        except OSError:
            LOG.warning("Sperre laesst sich nicht entsperren; das Schliessen gibt sie frei")
        finally:
            os.close(griff)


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

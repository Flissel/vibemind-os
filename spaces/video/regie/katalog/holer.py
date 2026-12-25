"""Der zweite Holer neben ``KeinDownload``: laedt genau eine gepruefte YouTube-Adresse mit dem Lade-Programm.

Nur die Vorbild-Uebernahme (``spaces/video/regie/uebernahme/``) gibt ihn an ``eintrag.aus_adresse``, und nur fuer
eine Auswahl des Betreibers mit ``herunterladen_erlaubt: true``. Das Lade-Programm (``yt-dlp``) liegt in einer
eigenen Umgebung; sein Pfad kommt aus ``VORBILD_LADEPROGRAMM``. Fehlt er, scheitert ``holen`` mit einem Satz.

Ablauf je Adresse, beide Male derselbe eine Prozessaufruf (``_ausfuehren``) mit fester Argumentliste, ohne Shell,
mit einer Erlaubnisliste der Umgebung und im Zielordner als Arbeitsordner:

1. Angaben lesen (``--dump-json --skip-download``): genau ein Video mit dieser Kennung, nicht live, Dauer bis
   ``DAUER_MAX_S``, Bildhoehe bis ``HOEHE_MAX``, bekannte Groesse bis ``DATEI_MAX_BYTES``. Sonst wird nichts geladen.
2. Laden in ``video.<endung>``: eine Datei (kein Zusammenfuegen), keine Wiedergabeliste, keine Untertitel, keine
   Vorschaubilder, keine Cookies, keine Konfigurationsdateien, Zeitlimit ``ZEITLIMIT_S``.

Das Zeitlimit gilt fuer beide Aufrufe zusammen. Gebaut wird der Holer nur mit ``erlaubt=True``; das setzt die
Uebernahme allein aus einer geprueften Auswahl-Datei. Ohne lehnt ``holen`` ab, bevor ein Prozess startet.

Ein Aufruf mit Ende 0 und genau einer gueltigen Datei ist ein Erfolg, gleich was in der Ausgabe steht (Warnungen).
Eingeordnet wird nur ein Aufruf mit Ende ungleich 0, und nur aus seiner Fehlerausgabe.

Scheitert etwas, ist der Zielordner danach leer. ``HolenEndgueltig`` (mit ``art``) heisst: ein zweiter Versuch
aendert nichts; ``HolenAbgebrochen``: ein zweiter Versuch kann gelingen; ``LadeProgrammFehlt``: das Programm fehlt
oder startet nicht, geladen wurde nichts. Kein Satz wiederholt die Ausgabe des Programms, den Titel oder die Adresse.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path

from spaces.video.regie.katalog.eintrag import ENDUNGEN, HolenAbgelehnt, KatalogFehler

LOG = logging.getLogger("regie.katalog.holer")

PROGRAMM_VARIABLE = "VORBILD_LADEPROGRAMM"
ADRESSE = re.compile(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})")
DAUER_MAX_S = 900
HOEHE_MAX = 720
DATEI_MAX_BYTES = 300 * 1024 * 1024
MAX_FILESIZE = "300M"
ZEITLIMIT_S = 600.0
AUSGABE_MAX_BYTES = 16 * 1024 * 1024
# Eine fertige Datei mit Bild und Ton (kein Zusammenfuegen), hoechstens 720 Bildzeilen, mp4 bevorzugt.
FORMAT = "b[height<=720][ext=mp4]/b[height<=720]"
ZIELNAME = "video.%(ext)s"
ARTEN = ("weg", "anmeldung", "zu_lang", "zu_gross", "form")

# Nur diese Variablen erbt das Lade-Programm: Windows braucht sie zum Starten, keine traegt einen Schluessel.
UMGEBUNG_ERLAUBT = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT")

_GEMEINSAM = ("--ignore-config", "--no-playlist", "--no-cookies", "--no-cookies-from-browser", "--no-cache-dir",
              "--socket-timeout", "30", "-f", FORMAT)
_ANGABEN = ("--dump-json", "--skip-download", "--no-warnings")
_LADEN = ("--no-progress", "--no-write-subs", "--no-write-auto-subs", "--no-write-thumbnail", "--no-write-info-json",
          "--no-write-description", "--no-mtime", "--retries", "3", "--max-filesize", MAX_FILESIZE, "-o", ZIELNAME)

# Muster in der Ausgabe des Programms (klein geschrieben); nur zum Einordnen, nie weitergegeben.
_ANMELDUNG = ("sign in to confirm", "not a bot", "login required", "use --cookies", "cookies-from-browser")
_WEG = ("private video", "video unavailable", "this video is not available", "video has been removed",
        "account associated with this video has been terminated", "not available in your country",
        "members-only", "copyright claim")
_KEIN_FORMAT = ("requested format is not available",)
_ZU_GROSS = ("larger than max-filesize",)

SATZ_ADRESSE = "Die Adresse hat nicht die erlaubte Form; geladen wird nichts."
SATZ_PROGRAMM = (f"Das Lade-Programm ist nicht eingerichtet ({PROGRAMM_VARIABLE} fehlt oder zeigt auf keine Datei); "
                 "geladen wird nichts.")
SATZ_ZU_LANG = f"Das Video ist länger als {DAUER_MAX_S} Sekunden; geladen wird nichts."
SATZ_ZU_GROSS = "Das Video ist größer als 300 MB; geladen wird nichts."
SATZ_DATEI_ZU_GROSS = "Die geladene Datei ist größer als 300 MB und ist gelöscht."
SATZ_FORM = "Die Angaben zum Video haben nicht die erwartete Form; geladen wird nichts."
SATZ_EINZELN = "Die Adresse zeigt nicht auf ein einzelnes fertiges Video; geladen wird nichts."
SATZ_FASSUNG = (f"Das Video gibt es nicht als eine Datei mit höchstens {HOEHE_MAX} Bildzeilen; geladen wird nichts.")
SATZ_WEG = "Das Video gibt es nicht mehr, oder es ist privat oder gesperrt."
SATZ_ANMELDUNG = "YouTube verlangt eine Anmeldung oder eine Prüfung; Anmeldedaten werden nie benutzt."
SATZ_ABGEBROCHEN = "Das Laden ist abgebrochen."
SATZ_ERGEBNIS = "Das Lade-Programm hat nicht genau eine Videodatei abgelegt."
SATZ_ZIEL = "Der Zielordner ist nicht leer oder nicht lesbar; geladen wird nichts."
SATZ_START = "Das Lade-Programm lässt sich nicht starten; geladen wird nichts."
SATZ_KEINE_DATEI = "Das Lade-Programm meldet Erfolg, hat aber keine Videodatei abgelegt; geladen wird nichts."
SATZ_START_ZWEITER = "Das Lade-Programm ließ sich für das Laden nicht mehr starten."
SATZ_NICHT_ERLAUBT = "Laden ist für diese Auswahl nicht erlaubt; geladen wird nichts."


class HolenAbgebrochen(KatalogFehler):
    """Das Laden ist abgebrochen; ein zweiter Versuch kann gelingen."""


class HolenEndgueltig(HolenAbgelehnt):
    """Das Video wird nicht geladen, und ein zweiter Versuch aendert daran nichts. ``art`` sagt, warum."""

    def __init__(self, satz: str, art: str) -> None:
        super().__init__(satz)
        self.art = art if art in ARTEN else "form"


class LadeProgrammFehlt(HolenAbgelehnt):
    """Das Lade-Programm fehlt oder laesst sich nicht starten; geladen wurde nichts, ein Versuch zaehlt nicht."""


def befehl_aus_umgebung() -> tuple[str, ...]:
    """Das Lade-Programm aus ``VORBILD_LADEPROGRAMM``: eine vorhandene Datei, sonst ``HolenAbgelehnt``."""
    wert = os.environ.get(PROGRAMM_VARIABLE, "").strip()
    try:
        if wert and Path(wert).is_file():
            return (wert,)
    except (OSError, ValueError):
        pass
    raise LadeProgrammFehlt(SATZ_PROGRAMM)


def _kennung(adresse: object) -> str:
    treffer = ADRESSE.fullmatch(adresse) if isinstance(adresse, str) else None
    if treffer is None:
        raise HolenEndgueltig(SATZ_ADRESSE, "form")
    return treffer.group(1)


def _umgebung() -> dict[str, str]:
    return {name: os.environ[name] for name in UMGEBUNG_ERLAUBT if os.environ.get(name)}


def _zahl(wert: object) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert)


def _leeren(ordner: Path) -> None:
    """Alles im (eigenen, frischen) Zielordner entfernen; Verknuepfungen selbst, nie ihr Ziel."""
    try:
        eintraege = list(ordner.iterdir())
    except OSError:
        return
    for eintrag in eintraege:
        try:
            if eintrag.is_dir() and not eintrag.is_symlink():
                shutil.rmtree(eintrag, ignore_errors=True)
            else:
                eintrag.unlink(missing_ok=True)
        except OSError:
            LOG.warning("Rest im Zielordner nicht entfernbar")


def _einordnen(ausgabe: str) -> HolenEndgueltig | None:
    klein = ausgabe.lower()
    if any(muster in klein for muster in _ANMELDUNG):
        return HolenEndgueltig(SATZ_ANMELDUNG, "anmeldung")
    if any(muster in klein for muster in _WEG):
        return HolenEndgueltig(SATZ_WEG, "weg")
    if any(muster in klein for muster in _KEIN_FORMAT):
        return HolenEndgueltig(SATZ_FASSUNG, "form")
    if any(muster in klein for muster in _ZU_GROSS):
        return HolenEndgueltig(SATZ_ZU_GROSS, "zu_gross")
    return None


def _angaben_pruefen(roh: str, kennung: str) -> None:
    zeilen = [zeile for zeile in roh.splitlines() if zeile.strip()]
    if len(zeilen) != 1:
        raise HolenEndgueltig(SATZ_FORM, "form")
    try:
        angaben = json.loads(zeilen[0])
    except (ValueError, RecursionError):
        raise HolenEndgueltig(SATZ_FORM, "form") from None
    if not isinstance(angaben, dict):
        raise HolenEndgueltig(SATZ_FORM, "form")
    if angaben.get("_type", "video") != "video" or angaben.get("is_live") is True or "entries" in angaben:
        raise HolenEndgueltig(SATZ_EINZELN, "form")
    if angaben.get("id") != kennung:
        raise HolenEndgueltig(SATZ_FORM, "form")
    dauer = angaben.get("duration")
    if not _zahl(dauer) or dauer <= 0:
        raise HolenEndgueltig(SATZ_FORM, "form")
    if dauer > DAUER_MAX_S:
        raise HolenEndgueltig(SATZ_ZU_LANG, "zu_lang")
    hoehe = angaben.get("height")
    if not _zahl(hoehe) or not 0 < hoehe <= HOEHE_MAX:
        raise HolenEndgueltig(SATZ_FASSUNG, "form")
    for feld in ("filesize", "filesize_approx"):
        groesse = angaben.get(feld)
        if groesse is None:
            continue
        if not _zahl(groesse) or groesse < 0:
            raise HolenEndgueltig(SATZ_FORM, "form")
        if groesse > DATEI_MAX_BYTES:
            raise HolenEndgueltig(SATZ_ZU_GROSS, "zu_gross")


class LadeHoler:
    """Holer fuer genau eine gepruefte Adresse. ``befehl`` ist das Lade-Programm (Tests geben ein unechtes)."""

    def __init__(self, befehl: Sequence[str] | None = None, *, erlaubt: bool = False,
                 zeitlimit_s: float = ZEITLIMIT_S) -> None:
        self._befehl = tuple(befehl) if befehl is not None else None
        self._erlaubt = erlaubt is True
        self.zeitlimit_s = zeitlimit_s
        self._frist = 0.0

    def _programm(self) -> tuple[str, ...]:
        if self._befehl is None:
            return befehl_aus_umgebung()
        if not self._befehl or not all(isinstance(teil, str) and teil for teil in self._befehl):
            raise LadeProgrammFehlt(SATZ_PROGRAMM)
        return self._befehl

    def _zu_lange(self) -> HolenAbgebrochen:
        dauer = f"{self.zeitlimit_s / 60:g} Minuten" if self.zeitlimit_s >= 60 else f"{self.zeitlimit_s:g} Sekunden"
        return HolenAbgebrochen(f"Das Laden hat länger als {dauer} gedauert und ist abgebrochen.")

    def _ausfuehren(self, programm: tuple[str, ...], teile: tuple[str, ...], adresse: str,
                    ziel: Path, *, erster: bool) -> tuple[int, str, str]:
        """Der einzige Aufruf des Lade-Programms: feste Teile, dann ``--`` und die gepruefte Adresse. Beim Zeitlimit
        wird der ganze Prozessbaum beendet (Nachpruefung H(b)). Startet erst der zweite Aufruf nicht, war YouTube
        schon gefragt: das zaehlt als Versuch (Nachpruefung J)."""
        argv = [*programm, *_GEMEINSAM, *teile, "--", adresse]
        rest = self._frist - time.monotonic()
        if rest <= 0:
            raise self._zu_lange()
        try:
            prozess = subprocess.Popen(argv, cwd=str(ziel), env=_umgebung(), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                       start_new_session=os.name != "nt")
        except OSError:
            if erster:
                raise LadeProgrammFehlt(SATZ_START) from None
            raise HolenAbgebrochen(SATZ_START_ZWEITER) from None
        try:
            roh_aus, roh_fehler = prozess.communicate(timeout=rest)
        except subprocess.TimeoutExpired:
            _baum_beenden(prozess.pid)
            try:
                prozess.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                prozess.kill()
                prozess.communicate()
            raise self._zu_lange() from None
        except BaseException:
            _baum_beenden(prozess.pid)
            prozess.kill()
            raise
        aus = (roh_aus or b"")[:AUSGABE_MAX_BYTES + 1]
        fehler = (roh_fehler or b"")[-AUSGABE_MAX_BYTES:]
        return prozess.returncode, aus.decode("utf-8", "replace"), fehler.decode("utf-8", "replace")

    def holen(self, adresse: str, ziel_ordner: Path) -> Path:
        if not self._erlaubt:
            raise HolenAbgelehnt(SATZ_NICHT_ERLAUBT)
        kennung = _kennung(adresse)
        programm = self._programm()
        ziel = Path(ziel_ordner)
        try:
            leer = ziel.is_dir() and not ziel.is_symlink() and not any(ziel.iterdir())
        except OSError:
            leer = False
        if not leer:
            raise KatalogFehler(SATZ_ZIEL)
        self._frist = time.monotonic() + self.zeitlimit_s      # beide Aufrufe zusammen
        try:
            return self._holen(programm, adresse, kennung, ziel)
        except BaseException as fehler:
            _leeren(ziel)
            art = getattr(fehler, "art", type(fehler).__name__)
            LOG.info("Laden nicht gelungen (%s)", art)
            raise

    def _holen(self, programm: tuple[str, ...], adresse: str, kennung: str, ziel: Path) -> Path:
        ende, aus, fehler = self._ausfuehren(programm, _ANGABEN, adresse, ziel, erster=True)
        if ende != 0:
            raise _einordnen(fehler) or HolenAbgebrochen(SATZ_ABGEBROCHEN)
        if len(aus.encode("utf-8")) > AUSGABE_MAX_BYTES:
            raise HolenEndgueltig(SATZ_FORM, "form")
        _angaben_pruefen(aus, kennung)
        _leeren(ziel)                                    # was das Programm beim Lesen liegen liess

        ende, _, fehler = self._ausfuehren(programm, _LADEN, adresse, ziel, erster=False)
        if ende != 0:
            raise _einordnen(fehler) or HolenAbgebrochen(SATZ_ABGEBROCHEN)
        try:
            leer = not any(ziel.iterdir())
        except OSError:
            leer = False
        if leer:                                         # Nachpruefung H(a): Erfolg gemeldet, nichts da: endgueltig
            raise HolenEndgueltig(SATZ_KEINE_DATEI, "form")
        return _ergebnis(ziel)                           # Ende 0: nur die Datei zaehlt, nicht die Ausgabe


def _baum_beenden(pid: int) -> None:
    """Das Lade-Programm samt allen Kindern beenden: unter Windows ueber den Baum der Prozessnummer, sonst die eigene
    Sitzung (``start_new_session``)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    except (OSError, subprocess.SubprocessError):
        LOG.warning("Lade-Programm (PID %s) liess sich nicht ganz beenden", pid)


def _ergebnis(ziel: Path) -> Path:
    """Genau eine echte, nicht leere Datei ``video.<endung>`` bis ``DATEI_MAX_BYTES``."""
    try:
        dateien = list(ziel.iterdir())
    except OSError:
        raise HolenAbgebrochen(SATZ_ERGEBNIS) from None
    if len(dateien) != 1:
        raise HolenAbgebrochen(SATZ_ERGEBNIS)
    datei = dateien[0]
    endung = datei.suffix.lower()
    try:
        echt = datei.is_file() and not datei.is_symlink()
        groesse = datei.stat().st_size if echt else 0
    except OSError:
        echt, groesse = False, 0
    if not echt or datei.name != f"video{endung}" or endung not in ENDUNGEN or groesse == 0:
        raise HolenAbgebrochen(SATZ_ERGEBNIS)
    if groesse > DATEI_MAX_BYTES:
        raise HolenEndgueltig(SATZ_DATEI_ZU_GROSS, "zu_gross")
    return datei

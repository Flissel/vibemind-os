"""Dienst des Coding-Space am Rechner: Seite, Lesen, Anstoss und Aufsicht in einem.

Nur Standardbibliothek. Gebunden an ``127.0.0.1``.

- Lesen (GET): ``/`` (Seite), ``/health`` (ohne Dateizugriff), ``/api/liste``,
  ``/api/stand``, ``/api/ergebnis``, ``/api/protokoll``, ``/api/aufgaben``, ``/api/pruefung`` (Stand und Befunde
  der Pruefschleife) und ``/api/pruefung/bild`` (ein Screenshot, nur ``<n>.png`` aus ``pruefung/runde-<1..4>/``).
  ``/api/custom`` (eigene Spaces; ohne Schalter ``CODING_CUSTOM_AN`` leer). ``/api/dienst`` (Kennung dieses
  Dienststarts und Stand der Seitendateien: aendert sich einer, laedt sich eine offene Seite selbst neu).
- Seite (POST): ``/seite/vibe/zug``, ``/seite/vibe/rueckgaengig``, ``/seite/vorschau``, ``/seite/custom/befoerdern``, ``/seite/custom/entfernen``. Nur vom eigenen Ursprung
  (Host ``127.0.0.1``/``localhost``, Gegenstelle Loopback, ``Sec-Fetch-Site: same-origin``) und mit dem Kopf
  ``X-Vibemind-Seite``, dessen Wert ein Zufall je Dienststart ist; nur die Seite ``/`` (lokal) traegt ihn; der Vibe-Coder nur mit ``CODING_VIBE_AN``, die Vorschau nur mit
  ihrem Autostart-Schalter (beide Vorgabe aus).
- Schreiben (POST): ``/api/auftrag``, ``/api/abbrechen``, ``/api/pruefung/nachholen`` (App-Test eines fertigen,
  ungetesteten Auftrags ohne neuen Bau; nur mit Autotest und wenn sonst nichts laeuft). Nur mit dem Kopf
  ``X-Coding-Schluessel``, dessen Wert der Dienst aus ``CODING_DIENST_SCHLUESSEL``
  liest. Ist die Variable nicht gesetzt, sind die POST-Wege aus.
- Anmeldung: jeder Weg ausser ``/health`` geht durch den Einlass (``spaces.zugang.einlass``, Dienst ``coding``,
  Bereich ``projects``). Stufe ``VIBEMIND_ZUGANG_STUFE_CODING``; fehlt sie, aendert sich nichts. Auf ``scharf``
  braucht ein Schreibweg die Anmeldung und danach den Schreibschluessel.
- Marke: der Kopf ``X-VibeMind-Organisation`` waehlt sie; der Einlass entscheidet (``zugang``). Ohne Kopf gilt die
  eingestellte Organisation (leer: ``vibemind``), eine andere Marke nur mit Auskunft fuer genau sie, sonst 403.
  Die eigenen Spaces (``/api/custom``, ``/seite/custom/...``) zeigen und aendern nur Spaces dieser Marke, jeder
  Auftragsweg nur Auftraege dieser Marke (ein neuer Auftrag gehoert ihr; ein fremder antwortet wie ein fehlender).
- Anstoss: dieser Dienst ist die eine Stelle, die den Erzeuger der Engine
  startet - als Kindprozess mit sauberer Umgebung, hoechstens einer zugleich.
- Aufsicht: er kennt den Prozess. Endet der Erzeuger ohne Abschluss, gilt der
  Auftrag als fehlgeschlagen (unterbrochen); ``abbrechen`` haelt ihn samt
  Kindprozessen an.

Start:  python -m spaces.coding.dienst [--port 8163]
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from spaces.coding import abnahme as abnahme_modul
from spaces.coding import vorschau as vorschau_modul
from spaces.coding import custom_ablage, custom_space
from spaces.coding import engine_huelle, laufsicht, melden, oberflaechen, pipeline, pruefschleife, vibe
from spaces.coding import prozess as prozesse
from spaces.zugang import einlass as einlass_modul

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DEFAULT_PORT = 8163
ORDNER = Path(__file__).resolve().parent
STATISCH: Dict[str, Tuple[str, str]] = {
    "/": ("seite.html", "text/html; charset=utf-8"),
    "/seite.js": ("seite.js", "text/javascript; charset=utf-8"),
    "/seite.css": ("seite.css", "text/css; charset=utf-8"),
    "/vm-chat.js": ("vm-chat.js", "text/javascript; charset=utf-8"),
}
# Kein Inline-Skript, kein fremder Ursprung: die Seite laedt nur ihre eigenen Dateien.
# Bilder nur vom eigenen Ursprung (die Screenshots des App-Testers kommen von /api/pruefung/bild).
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'")
KOPF_SCHLUESSEL = "X-Coding-Schluessel"
GROESSTER_KOERPER = 1_000_000

# Variablen von Windows, die ein Kindprozess zum Laufen braucht. Alles andere bleibt draussen.
SYSTEM = {
    "systemroot", "systemdrive", "windir", "path", "pathext", "comspec", "temp", "tmp", "userprofile",
    "username", "userdomain", "homedrive", "homepath", "appdata", "localappdata", "programdata",
    "programfiles", "programfiles(x86)", "programw6432", "commonprogramfiles", "commonprogramfiles(x86)",
    "commonprogramw6432", "public", "os", "computername", "number_of_processors",
    "processor_architecture", "processor_identifier", "home", "lang",
}


def _zahl(name: str, vorgabe: int) -> int:
    try:
        return int(os.environ.get(name, "") or vorgabe)
    except ValueError:
        return vorgabe


def saubere_umgebung(auftrag: Dict[str, Any]) -> Dict[str, str]:
    """Umgebung des Erzeugers: Systemvariablen, OpenFang und die Grenzen dieses Auftrags - sonst nichts."""
    umgebung = {k: v for k, v in os.environ.items() if k.lower() in SYSTEM}
    umgebung.update({
        "OPENFANG_URL": os.environ.get("OPENFANG_URL", "http://127.0.0.1:4200"),
        "OPENFANG_API_KEY": os.environ.get("OPENFANG_API_KEY", ""),
        "LLM_BACKEND": "openfang",
        "OPENFANG_MAX_CALLS": str(_zahl("CODING_DIENST_MAX_AUFRUFE", 40)),
        "VIBEMIND_CODING_AGENT": os.environ.get("VIBEMIND_CODING_AGENT", "brain-coder"),
        "ENGINE_AUDIT_LOG": str(Path(auftrag["projektordner"]) / "pruefspur.log"),
        "PYTHONIOENCODING": "utf-8",
        # npm install nur fuer Auftraege mit Paketen, und nur mit genug freiem Speicher.
        "ENGINE_NPM_INSTALL": "0" if auftrag.get("ohne_npm", True) else "1",
        "ENGINE_MIN_FREE_COMMIT_GB": str(_zahl("CODING_DIENST_MIN_FREI_GB", 8)),
    })
    return umgebung


def erzeuger_befehl(auftrag: Dict[str, Any]) -> List[str]:
    """Der eine Befehl, mit dem der Erzeuger der Engine gestartet wird."""
    return [
        sys.executable, "run_generation.py",
        "--project-path", auftrag["projektordner"], "--output-dir", auftrag["zielordner"],
        "--parallelism", "1", "--no-loop", "--skip-task-gen",
        # Scheitert ein Paket, bauen die spaeteren darauf auf: die Kette endet dort.
        "--stop-on-failed-epic",
    ]


def modelldienst_bereit() -> bool:
    """Antwortet OpenFang? (GET /api/health, kurz). Wirft nie."""
    import urllib.request

    basis = os.environ.get("OPENFANG_URL", "http://127.0.0.1:4200").rstrip("/")
    try:
        with urllib.request.urlopen(basis + "/api/health", timeout=3) as antwort:  # noqa: S310 - feste lokale Adresse
            return 200 <= antwort.status < 300
    except Exception:  # noqa: BLE001 - Verbindung, Zeit, HTTP-Fehler
        return False


def engine_ordner() -> Path:
    roh = os.environ.get("CODING_ENGINE_PATH")
    return Path(roh) if roh else ORDNER.parents[1] / "coding-engine"


pruefschleife_melden_ins_log = pruefschleife.melden_ins_log


class Aufsicht:
    """Startet den Erzeuger, hoechstens einen zugleich, und weiss, wie er geendet hat."""

    def __init__(
        self,
        befehl: Callable[[Dict[str, Any]], List[str]] = erzeuger_befehl,
        arbeitsordner: Optional[Callable[[], Path]] = None,
        zeitgrenze_s: Optional[float] = None,
        bereit: Optional[Callable[[], bool]] = None,
        warten_s: Optional[float] = None,
        uhr: Callable[[], float] = time.time,
        abnahme: Callable[[Dict[str, Any]], Dict[str, Any]] = abnahme_modul.abnehmen,
        vorschau: Callable[[str, Dict[str, Any]], None] = vorschau_modul.nach_abnahme,
        vorschau_beim_start: Callable[[Dict[str, Any]], Any] = vorschau_modul.beim_start,
        pruefschleife: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        melder: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        # Mit Autotest (CODING_AUTOTEST_AN, nur VM): nach der Abnahme die Pruef- und Reparaturschleife statt der
        # Vorschau. Sie laeuft im Abnahme-Faden, also startet solange kein neuer Erzeuger.
        self._pruefschleife = pruefschleife
        # Die eine Meldung am Ende der Schleife (und beim Neustart); Vorgabe: nur ins Log.
        self._melder = melder or pruefschleife_melden_ins_log
        self._pruefung_laeuft: Optional[str] = None
        # Beim Start des Erzeugers: Vorschau schon waehrend des Baus (G2, zweiter Schalter, Vorgabe aus).
        self._vorschau_beim_start = vorschau_beim_start
        # Nach gruener Abnahme: Live-Vorschau auf den Auftrag setzen (Schalter, Vorgabe aus).
        self._vorschau = vorschau
        # Nach dem Abschluss der Engine: die unabhaengige Abnahme (siehe abnahme.py). Sie laeuft
        # in einem eigenen Faden, einer zugleich; solange startet kein neuer Erzeuger.
        self._abnahme = abnahme
        self._abnahme_reihe: Deque[str] = collections.deque()
        self._abnahme_faden: Optional[Tuple[str, threading.Thread]] = None
        self._befehl = befehl
        self._arbeitsordner = arbeitsordner or engine_ordner
        self.zeitgrenze_s = float(zeitgrenze_s if zeitgrenze_s is not None else _zahl("CODING_DIENST_ZEITGRENZE_S", 1800))
        # Vor dem Start: antwortet der Modelldienst? Sonst wartet der Auftrag (statt nach zwei
        # Fehlversuchen der Engine zu scheitern) und scheitert erst nach ``warten_s`` ehrlich.
        self._bereit = bereit
        self.warten_s = float(warten_s if warten_s is not None else _zahl("CODING_DIENST_MODELL_WARTEN_S", 300))
        self._uhr = uhr
        self._wartet_seit: Optional[float] = None
        self._naechste_probe = 0.0
        self._sperre = threading.RLock()
        self._reihe: Deque[str] = collections.deque()
        self._laufend: Optional[Tuple[str, subprocess.Popen, float]] = None

    # ── Reihe ──────────────────────────────────────────────────────────────

    def anstoss(self, auftrag: Dict[str, Any]) -> bool:
        """Die eine Stelle: nimmt den Auftrag in die Reihe und startet, wenn nichts laeuft."""
        with self._sperre:
            self._reihe.append(auftrag["id"])
        self.pruefen()
        return True

    def lage(self) -> Dict[str, Any]:
        with self._sperre:
            lage: Dict[str, Any] = {"laeuft": self._laufend[0] if self._laufend else None, "reihe": list(self._reihe)}
            if self._abnahme_faden or self._abnahme_reihe:
                lage["abnahme"] = self._abnahme_faden[0] if self._abnahme_faden else None
                lage["abnahme_reihe"] = list(self._abnahme_reihe)
            if self._pruefung_laeuft:
                lage["pruefung"] = self._pruefung_laeuft
            return lage

    # ── Lebenslauf ─────────────────────────────────────────────────────────

    def _starten(self, auftrag_id: str) -> None:
        auftrag = pipeline._laden(auftrag_id)
        if auftrag["zustand"] in pipeline.ENDZUSTAENDE:
            return  # in der Reihe abgebrochen oder schon erledigt
        ziel = Path(auftrag["zielordner"])
        ziel.mkdir(parents=True, exist_ok=True)
        with open(Path(auftrag["projektordner"]) / "lauf.log", "ab") as protokoll:
            try:
                prozess = prozesse.Popen(  # noqa: S603 - fester Befehl, keine Shell
                    self._befehl(auftrag), cwd=str(self._arbeitsordner()), env=saubere_umgebung(auftrag),
                    stdin=subprocess.DEVNULL, stdout=protokoll, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                )
            except OSError as fehler:
                pipeline.als_unterbrochen_markieren(auftrag_id, f"der Erzeuger liess sich nicht starten ({fehler})")
                return
        self._laufend = (auftrag_id, prozess, time.time())
        logger.info("Erzeuger gestartet fuer Auftrag %s (pid %s)", auftrag_id, prozess.pid)
        try:
            self._vorschau_beim_start(auftrag)
        except Exception:  # noqa: BLE001 - die Vorschau darf den Lauf nie stoeren
            logger.exception("Vorschau beim Bau fuer Auftrag %s gescheitert", auftrag_id)

    def pruefen(self) -> None:
        """Einmal nachsehen: ist der Erzeuger zu Ende, ueber der Zeit, kann der naechste starten?"""
        with self._sperre:
            if self._laufend:
                auftrag_id, prozess, beginn = self._laufend
                if prozess.poll() is None:
                    if time.time() - beginn <= self.zeitgrenze_s:
                        return
                    self._anhalten(prozess)
                    self._abschliessen(auftrag_id, f"Zeitgrenze von {int(self.zeitgrenze_s)} s ueberschritten")
                else:
                    self._abschliessen(auftrag_id, f"der Erzeuger endete ohne Abschluss (Code {prozess.returncode})")
                self._laufend = None
                self._abnahme_vormerken(auftrag_id)
            if self._abnahme_faden is not None:
                if self._abnahme_faden[1].is_alive():
                    return
                self._abnahme_faden = None
            if self._laufend is None and self._abnahme_reihe:
                self._abnahme_starten(self._abnahme_reihe.popleft())
                return
            while self._laufend is None and self._reihe:
                if not self._modell_da():
                    return
                self._starten(self._reihe.popleft())

    def _modell_da(self) -> bool:
        """Ohne Probe immer ja. Sonst: hoechstens alle 10 s fragen; nach ``warten_s`` scheitert der vorderste Auftrag."""
        if self._bereit is None:
            return True
        jetzt = self._uhr()
        if jetzt < self._naechste_probe:
            return False
        if self._bereit():
            self._wartet_seit = None
            self._naechste_probe = 0.0
            return True
        self._naechste_probe = jetzt + 10
        if self._wartet_seit is None:
            self._wartet_seit = jetzt
            logger.warning("Modelldienst antwortet nicht; Auftrag %s wartet", self._reihe[0])
        if jetzt - self._wartet_seit >= self.warten_s:
            auftrag_id = self._reihe.popleft()
            pipeline.als_unterbrochen_markieren(
                auftrag_id, f"der Modelldienst (OpenFang) war {int(self.warten_s // 60)} min nicht erreichbar; "
                            "gebaut wurde nichts")
            self._wartet_seit = None
            self._naechste_probe = 0.0
        return False

    def _abnahme_vormerken(self, auftrag_id: str) -> None:
        try:
            offen = bool(pipeline._laden(auftrag_id).get("_abnahme_offen"))
        except pipeline.PipelineFehler:
            return
        if offen and auftrag_id not in self._abnahme_reihe:
            self._abnahme_reihe.append(auftrag_id)

    def _abnahme_starten(self, auftrag_id: str) -> None:
        faden = threading.Thread(target=self._abnehmen, args=(auftrag_id,), name=f"abnahme-{auftrag_id}",
                                 daemon=True)
        self._abnahme_faden = (auftrag_id, faden)
        faden.start()

    def _abnehmen(self, auftrag_id: str) -> None:
        """Fuehrt die Abnahme aus und haelt ihr Urteil fest. Wirft nie."""
        try:
            auftrag = pipeline._laden(auftrag_id)
            if not auftrag.get("_abnahme_offen"):
                return  # abgebrochen oder schon abgenommen
            logger.info("Abnahme beginnt fuer Auftrag %s", auftrag_id)
            urteil = self._abnahme(auftrag)
        except Exception as fehler:  # noqa: BLE001 - ohne Urteil nie "fertig"
            logger.exception("Abnahme von Auftrag %s gescheitert", auftrag_id)
            urteil = abnahme_modul.urteil([], "kaputt", [f"Die Abnahme ließ sich nicht ausführen ({fehler})"], None)
        try:
            pipeline.abnahme_eintragen(auftrag_id, urteil)
            logger.info("Abnahme fuer Auftrag %s: %s", auftrag_id, urteil.get("zustand"))
        except Exception:  # noqa: BLE001
            logger.exception("Urteil der Abnahme fuer Auftrag %s nicht gespeichert", auftrag_id)
            return
        if vorschau_modul.autotest_an():
            self._schleife(auftrag_id, urteil)
            return
        try:
            self._vorschau(auftrag_id, urteil)
        except Exception:  # noqa: BLE001 - die Vorschau darf die Abnahme nie stoeren
            logger.exception("Vorschau fuer Auftrag %s gescheitert", auftrag_id)

    def _schleife(self, auftrag_id: str, urteil: Dict[str, Any]) -> None:
        """Pruef- und Reparaturschleife nach der Abnahme (im Abnahme-Faden). Wirft nie."""
        self._pruefung_laeuft = auftrag_id
        try:
            if self._pruefschleife is not None:
                self._pruefschleife(auftrag_id, urteil)
            else:
                pruefschleife.ausfuehren(auftrag_id, urteil, melden=self._melder, abnahme=self._abnahme)
        except Exception:  # noqa: BLE001 - die Schleife darf die Abnahme nie stoeren
            logger.exception("Pruefschleife fuer Auftrag %s gescheitert", auftrag_id)
        finally:
            self._pruefung_laeuft = None

    def nachholen(self, auftrag_id: Any, org: Optional[str] = None) -> Dict[str, Any]:
        """Holt die Pruef- und Reparaturschleife fuer einen fertigen Auftrag nach, dessen App nicht getestet wurde
        (z. B. weil die Sandbox keinen Speicher bekam). Kein neuer Bau, keine neue Abnahme: die Schleife bekommt das
        gespeicherte Urteil. Nur mit Autotest und nur, wenn sonst nichts laeuft; die Schleife belegt den
        Abnahme-Platz, solange startet kein Erzeuger. Wirft ``PipelineFehler`` mit dem Grund, wenn es nicht geht.
        ``org``: die Marke der Anfrage; einen Auftrag einer anderen Marke gibt es fuer sie nicht."""
        if not isinstance(auftrag_id, str) or not auftrag_id:
            raise pipeline.PipelineFehler("Angabe auftrag fehlt")
        if not vorschau_modul.autotest_an():
            raise pipeline.PipelineFehler("Nachholen gibt es nur mit Autotest (CODING_AUTOTEST_AN)")
        with self._sperre:
            if self._laufend or self._reihe or self._abnahme_faden or self._abnahme_reihe or self._pruefung_laeuft:
                raise pipeline.PipelineFehler("Der Dienst ist beschaeftigt; nachholen erst, wenn nichts laeuft")
            auftrag = pipeline._laden(auftrag_id, org)
            urteil, stand = auftrag.get("abnahme"), auftrag.get("pruefung")
            if not isinstance(urteil, dict) or urteil.get("zustand") != pipeline.FERTIG:
                raise pipeline.PipelineFehler("Nachholen nur nach bestandener Abnahme")
            if not isinstance(stand, dict) or stand.get("zustand") != pruefschleife.NICHT_GEPRUEFT:
                raise pipeline.PipelineFehler("Nachholen nur, wenn die Pruefung nicht_geprueft ist")
            if stand.get("code_geaendert") or auftrag.get("zustand") != pipeline.FERTIG:
                raise pipeline.PipelineFehler("Der Code wurde seit der Abnahme geändert; dafuer gilt das Urteil nicht")
            faden = threading.Thread(target=self._schleife, args=(auftrag_id, urteil), name=f"nachholen-{auftrag_id}",
                                     daemon=True)
            self._abnahme_faden = (auftrag_id, faden)
            self._pruefung_laeuft = auftrag_id
            faden.start()
        logger.info("Pruefung wird nachgeholt fuer Auftrag %s", auftrag_id)
        return {"auftrag": auftrag_id, "nachholen": "gestartet"}

    def _abschliessen(self, auftrag_id: str, grund: str) -> None:
        auftrag = pipeline._laden(auftrag_id)
        ziel = Path(auftrag["zielordner"])
        (ziel / engine_huelle.LAUF_DATEI).unlink(missing_ok=True)
        if not (ziel / engine_huelle.STATUS_DATEI).is_file() and auftrag["zustand"] != pipeline.ABGEBROCHEN:
            pipeline.als_unterbrochen_markieren(auftrag_id, grund)

    @staticmethod
    def _anhalten(prozess: subprocess.Popen) -> None:
        """Haelt den Erzeuger samt Kindprozessen an."""
        if prozess.poll() is not None:
            return
        if os.name == "nt":
            prozesse.run(["taskkill", "/PID", str(prozess.pid), "/T", "/F"],  # noqa: S603, S607
                           capture_output=True, check=False)
        else:
            prozess.kill()
        try:
            prozess.wait(timeout=10)
        except subprocess.TimeoutExpired:
            prozess.kill()

    def abbrechen(self, auftrag_id: Optional[str], org: Optional[str] = None) -> Dict[str, Any]:
        """Bricht ab wie ``pipeline.abbrechen`` (mit ``org`` nur einen Auftrag dieser Marke) und haelt den Erzeuger an."""
        with self._sperre:
            sicht = pipeline.abbrechen(auftrag_id, org)
            kennung = sicht["auftrag"]
            if kennung in self._reihe:
                self._reihe.remove(kennung)
            if self._laufend and self._laufend[0] == kennung:
                self._anhalten(self._laufend[1])
                self._abschliessen(kennung, "abgebrochen")
                self._laufend = None
        self.pruefen()
        return pipeline.stand(kennung)

    def verwaiste_schliessen(self) -> List[str]:
        """Beim Start des Dienstes: was noch auf ``laeuft`` steht, hat keinen Prozess mehr."""
        geschlossen: List[str] = []
        for auftrag in pipeline._alle():
            if auftrag.get("art") == "engine" and self._haengende_pruefung_schliessen(auftrag):
                continue  # Bau und Abnahme waren fertig; der Auftrag zeigt jetzt wieder das Urteil der Abnahme
            if auftrag.get("art") == "engine" and auftrag.get("_abnahme_offen"):
                # Die Engine war fertig, die Abnahme nicht: sie wird nachgeholt.
                with self._sperre:
                    self._abnahme_reihe.append(auftrag["id"])
                continue
            if auftrag.get("art") == "engine" and auftrag["zustand"] == pipeline.LAEUFT:
                (Path(auftrag["zielordner"]) / engine_huelle.LAUF_DATEI).unlink(missing_ok=True)
                pipeline.als_unterbrochen_markieren(auftrag["id"], "der Dienst wurde waehrend des Laufs neu gestartet")
                geschlossen.append(auftrag["id"])
        return geschlossen

    def _haengende_pruefung_schliessen(self, auftrag: Dict[str, Any]) -> bool:
        """Eine Pruefung, die beim Start noch aktiv heisst, hat keinen Faden mehr: ``nicht_geprueft``, eine Meldung."""
        stand = auftrag.get("pruefung")
        if not isinstance(stand, dict) or stand.get("zustand") not in pruefschleife.AKTIV:
            return False
        satz = "Der Dienst wurde während der Prüfung neu gestartet; die App wurde nicht fertig getestet."
        if stand.get("zustand") == pruefschleife.IN_REPARATUR:
            if any(isinstance(r, dict) and r.get("commit") for r in stand.get("runden") or []):
                satz += " Der Code wurde seit der letzten Abnahme durch Reparaturen geändert."
            else:
                satz += " Eine Reparatur lief gerade; der Code kann seit der letzten Abnahme geändert sein."
        stand = {**stand, "zustand": pruefschleife.NICHT_GEPRUEFT, "satz": satz}
        if auftrag["pruefung"].get("zustand") == pruefschleife.IN_REPARATUR:
            # Die alte Abnahme gilt nicht fuer reparierten Code: der Auftrag zeigt sich danach als ungeprueft.
            stand["code_geaendert"] = True
        try:
            pipeline.pruefung_eintragen(auftrag["id"], stand)
        except Exception:  # noqa: BLE001
            logger.exception("Haengende Pruefung von Auftrag %s nicht geschlossen", auftrag["id"])
            return False
        try:
            self._melder(pruefschleife.ereignis(auftrag["id"], stand, [stand["satz"]]))
        except Exception:  # noqa: BLE001 - eine Meldung darf den Start nie stoeren
            logger.warning("Meldung fuer Auftrag %s nicht abgesetzt", auftrag["id"])
        return True

    def wache(self, halt: threading.Event, takt_s: float = 1.0) -> None:
        while not halt.wait(takt_s):
            try:
                self.pruefen()
            except Exception:  # noqa: BLE001 - die Wache darf nie sterben
                logger.exception("Aufsicht: Pruefung gescheitert")


# ── HTTP ───────────────────────────────────────────────────────────────────


def host_erlaubt(kopf: Optional[str], port: int) -> bool:
    """Nur der eigene Name: lokal und der Name, unter dem ein Container den Rechner sieht."""
    weitere = [h.strip() for h in os.environ.get("CODING_DIENST_HOSTS", "host.docker.internal").split(",") if h.strip()]
    return kopf in {f"{name}:{port}" for name in (HOST, "localhost", *weitere)}


def _json(status: int, inhalt: Any) -> Tuple[int, str, bytes]:
    return status, "application/json; charset=utf-8", json.dumps(inhalt, ensure_ascii=False).encode("utf-8")


def _fehler(fehler: pipeline.PipelineFehler) -> Tuple[int, str, bytes]:
    text = str(fehler)
    unbekannt = "gibt es nicht" in text or "keinen passenden" in text
    return _json(404 if unbekannt else 400, {"error": text})


RUNDEN_MAX = pruefschleife.REPARATUREN_MAX + 1
BILD_NAME = re.compile(r"[0-9]{1,3}\.png")
BILD_RUNDE = re.compile(r"[1-{}]".format(RUNDEN_MAX))
BEFUND_MAX = 200_000
BILD_MAX = 5_000_000


def _kurz(wert: Any, n: int = 300) -> str:
    text = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False, default=str)
    return text if len(text) <= n else text[:n - 1] + "…"


def _befund_sicht(roh: Any) -> Optional[Dict[str, Any]]:
    """Der Befund eines Rundenordners, in Form und Laenge begrenzt (sein Inhalt stammt von einer fremden App)."""
    if not isinstance(roh, dict):
        return None
    funktionen = []
    for f in (roh.get("funktionen") if isinstance(roh.get("funktionen"), list) else [])[:40]:
        if not isinstance(f, dict):
            continue
        funktionen.append({
            "name": _kurz(f.get("name", ""), 120), "ergebnis": _kurz(f.get("ergebnis", ""), 30),
            "schritte": [_kurz(s, 200) for s in (f.get("schritte") if isinstance(f.get("schritte"), list) else [])[:30]],
            "screenshot": _kurz(f.get("screenshot", ""), 20), "fehler": _kurz(f.get("fehler", ""), 400)})
    return {
        "gesamt": _kurz(roh.get("gesamt", ""), 20), "funktionen": funktionen,
        "konsole": [_kurz(k) for k in (roh.get("konsole") if isinstance(roh.get("konsole"), list) else [])[:20]],
        "netz": [_kurz(k) for k in (roh.get("netz") if isinstance(roh.get("netz"), list) else [])[:20]],
        "unvollstaendig": bool(roh.get("unvollstaendig")), "grund": _kurz(roh.get("grund", ""), 300)}


def _pruefordner(auftrag: Dict[str, Any]) -> Optional[Path]:
    """``<projektordner>/pruefung``, nur wenn es ein echtes Verzeichnis im aufgeloesten Projektordner ist (kein Symlink)."""
    if not auftrag.get("projektordner"):
        return None
    try:
        projekt = Path(str(auftrag["projektordner"])).resolve()
        wurzel = projekt / "pruefung"
        if wurzel.is_symlink() or not wurzel.is_dir() or not wurzel.resolve().is_relative_to(projekt):
            return None
    except OSError:
        return None
    return wurzel


def _echte_datei(pfad: Path, wurzel: Path) -> bool:
    """Datei ohne Symlink auf dem Weg ab ``wurzel`` und aufgeloest innerhalb von ``wurzel``."""
    try:
        return (not pfad.is_symlink() and not pfad.parent.is_symlink() and pfad.is_file()
                and pfad.resolve().is_relative_to(wurzel))
    except OSError:
        return False


def pruefung_lesen(auftrag_id: str, org: Optional[str] = None) -> Dict[str, Any]:
    """Das Feld ``pruefung`` des Auftrags und je Runde Befund und Namen der Screenshots (nie Pfade). ``org``: nur ein
    Auftrag dieser Marke."""
    auftrag = pipeline._laden(auftrag_id, org)
    stand = auftrag.get("pruefung") if isinstance(auftrag.get("pruefung"), dict) else None
    runden: List[Dict[str, Any]] = []
    wurzel = _pruefordner(auftrag)
    for nr in range(1, RUNDEN_MAX + 1):
        ordner = wurzel / f"runde-{nr}" if wurzel else None
        if ordner is None or ordner.is_symlink() or not ordner.is_dir():
            continue
        befund = None
        datei = ordner / "befund.json"
        try:
            if _echte_datei(datei, wurzel) and datei.stat().st_size <= BEFUND_MAX:
                befund = _befund_sicht(json.loads(datei.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            befund = None
        bilder = sorted((p.name for p in ordner.iterdir() if BILD_NAME.fullmatch(p.name) and _echte_datei(p, wurzel)),
                        key=lambda name: int(name.split(".")[0]))
        runden.append({"runde": nr, "befund": befund, "bilder": bilder})
    return {"pruefung": stand, "runden": runden}


def pruefung_bild(auftrag_id: str, runde: str, datei: str, org: Optional[str] = None) -> Tuple[int, str, bytes]:
    """Ein Screenshot: nur ``<n>.png`` aus ``<projektordner>/pruefung/runde-<1..4>/``, nie ausserhalb. ``org``: nur
    ein Auftrag dieser Marke."""
    if not BILD_RUNDE.fullmatch(runde) or not BILD_NAME.fullmatch(datei):
        return _json(400, {"error": "ungueltige_angabe"})
    wurzel = _pruefordner(pipeline._laden(auftrag_id, org))
    if wurzel is None:
        return _json(404, {"error": "kein_bild"})
    pfad = wurzel / f"runde-{runde}" / datei
    try:
        if not _echte_datei(pfad, wurzel) or pfad.stat().st_size > BILD_MAX:
            return _json(404, {"error": "kein_bild"})
        return 200, "image/png", pfad.read_bytes()
    except OSError:
        return _json(404, {"error": "kein_bild"})


def lesen(pfad: str, org: str = custom_ablage.ORG_VORGABE) -> Tuple[int, str, bytes]:
    """Die Lesewege. ``org``: die Marke der Anfrage aus dem Einlass (``zugang``). Jeder Weg zeigt nur Auftraege und
    Spaces dieser Marke; ein Auftrag einer anderen Marke antwortet genau wie ein fehlender."""
    teile = urllib.parse.urlsplit(pfad)
    frage = {k: v[0] for k, v in urllib.parse.parse_qs(teile.query).items()}
    weg = teile.path.rstrip("/") or "/"
    if weg in STATISCH:
        name, art = STATISCH[weg]
        try:
            inhalt = (ORDNER / "seite" / name).read_bytes()
            if weg == "/":
                inhalt = inhalt.replace(SEITEN_PLATZHALTER, SEITEN_ZUFALL.encode("ascii"))
            return 200, art, inhalt
        except OSError:
            return _json(500, {"error": "seite_fehlt"})
    if weg == "/health":
        # Nur Lebenszeichen, kein Dateizugriff.
        return _json(200, {"status": "ok", "service": "coding-dienst", "stufen": list(pipeline.STUFEN),
                           "schreiben": bool(os.environ.get("CODING_DIENST_SCHLUESSEL"))})
    if weg == "/api/dienst":
        return _json(200, {"start": DIENST_START, "seite": seiten_stand()})
    try:
        if weg == "/api/liste":
            return _json(200, pipeline.liste(int(frage.get("grenze", "20")), org=org))
        if weg == "/api/stand":
            return _json(200, pipeline.stand(frage.get("auftrag"), org=org))
        if weg == "/api/ergebnis":
            return _json(200, pipeline.ergebnis(frage.get("auftrag"), org=org))
        if weg == "/api/protokoll":
            ab = frage.get("ab")
            return _json(200, laufsicht.protokoll(frage.get("auftrag"), int(ab) if ab not in (None, "") else None,
                                                  org=org))
        if weg == "/api/aufgaben":
            return _json(200, laufsicht.aufgaben(frage.get("auftrag"), org=org))
        if weg == "/api/pruefung":
            return _json(200, pruefung_lesen(str(frage.get("auftrag") or ""), org))
        if weg == "/api/pruefung/bild":
            return pruefung_bild(str(frage.get("auftrag") or ""), str(frage.get("runde") or ""),
                                 str(frage.get("datei") or ""), org)
        if weg == "/api/vibe/verlauf":
            return _json(200, vibe.verlauf(frage.get("auftrag"), org=org))
        if weg == "/api/oberflaechen":
            return _json(200, oberflaechen.stand(org))
        if weg == "/api/custom":
            if not custom_ablage.an():
                return _json(200, {"an": False, "spaces": [], "plaetze": len(custom_ablage.PORTS)})
            return _json(200, {"an": True, "spaces": custom_space.liste(org), "plaetze": len(custom_ablage.PORTS)})
    except pipeline.PipelineFehler as fehler:
        return _fehler(fehler)
    except ValueError:
        return _json(400, {"error": "ungueltige_angabe"})
    return _json(404, {"error": "unbekannter_pfad"})


def schreiben(pfad: str, koerper: bytes, schluessel: Optional[str], aufsicht: Aufsicht,
              org: str = custom_ablage.ORG_VORGABE) -> Tuple[int, str, bytes]:
    """Die Schreibwege der Dienste (mit Schreibschluessel). ``org``: die Marke der Anfrage aus dem Einlass; ein neuer
    Auftrag gehoert ihr, und ein Auftrag einer anderen Marke antwortet genau wie ein fehlender."""
    soll = os.environ.get("CODING_DIENST_SCHLUESSEL", "")
    if not soll:
        return _json(403, {"error": "schreiben_aus"})
    if not schluessel or not hmac.compare_digest(schluessel.encode("utf-8"), soll.encode("utf-8")):
        return _json(401, {"error": "schluessel_fehlt_oder_falsch"})
    try:
        angaben = json.loads(koerper.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "kein_json"})
    if not isinstance(angaben, dict):
        return _json(400, {"error": "kein_json_objekt"})
    weg = urllib.parse.urlsplit(pfad).path.rstrip("/")
    try:
        if weg == "/api/auftrag":
            return _json(200, pipeline.auftrag_starten(
                aufgabe=angaben.get("aufgabe"), entwurf=angaben.get("entwurf"), titel=angaben.get("titel"),
                arbeitspaket=angaben.get("arbeitspaket"), ohne_npm=angaben.get("ohne_npm", True) is not False,
                bestehend=angaben.get("bestehend"), pruefer=angaben.get("pruefer"),
                form=angaben.get("form"), anstoss=aufsicht.anstoss, org=org))
        if weg == "/api/abbrechen":
            return _json(200, aufsicht.abbrechen(angaben.get("auftrag"), org))
        if weg == "/api/pruefung/nachholen":
            return _json(202, aufsicht.nachholen(angaben.get("auftrag"), org))
    except pipeline.PipelineFehler as fehler:
        return _fehler(fehler)
    return _json(404, {"error": "unbekannter_pfad"})


SEITE_PFAD = "/seite/"
KOPF_SEITE = "X-Vibemind-Seite"
# Zufall je Dienststart: steht nur in der ausgelieferten Seite (``/``, lokal) und muss bei jedem Seiten-POST
# mitkommen. Ein Programm im Vorschau-Container (``host.docker.internal``) kennt ihn nicht.
SEITEN_ZUFALL = secrets.token_urlsafe(32)
SEITEN_PLATZHALTER = b"__VM_SEITE__"
# Kennung dieses Dienststarts fuer ``/api/dienst``; eigener Zufall, nie der Seiten-Zufall (der gilt fuer POSTs).
DIENST_START = secrets.token_hex(8)


def seiten_stand() -> str:
    """Kurzer Fingerabdruck der Seitendateien (``STATISCH``); ``""``, wenn eine nicht lesbar ist."""
    summe = hashlib.sha256()
    try:
        for name, _art in sorted(STATISCH.values()):
            summe.update(name.encode("utf-8") + b"|" + (ORDNER / "seite" / name).read_bytes() + b"|")
    except OSError:
        return ""
    return summe.hexdigest()[:16]


def lokaler_host(kopf: Optional[str], port: int) -> bool:
    """Nur die Namen des Rechners selbst, ohne die Namen fuer Container (``CODING_DIENST_HOSTS``)."""
    return kopf in {f"{HOST}:{port}", f"localhost:{port}"}


def loopback(adresse: str) -> bool:
    try:
        return ipaddress.ip_address(adresse).is_loopback
    except ValueError:
        return False


def _pruefung_aktiv() -> bool:
    """Steht irgendein Auftrag in einer aktiven Pruefung (wartet, prueft, repariert)? Aus den gespeicherten Auftraegen."""
    return any(isinstance(a.get("pruefung"), dict) and a["pruefung"].get("zustand") in pruefschleife.AKTIV
               for a in pipeline._alle())


SATZ_CUSTOM_FEHLER = "Das hat nicht geklappt. Bitte noch einmal versuchen."


def _custom_weg(weg: str, angaben: Dict[str, Any], org: str) -> Tuple[int, str, bytes]:
    """Die zwei Seitenwege der eigenen Spaces, fuer die Marke ``org`` der Anfrage: 202 mit dem Eintrag, 404 mit dem
    Satz fuer einen Space, den es fuer diese Marke nicht gibt, 409 mit dem Satz, sonst 500 mit einem festen Satz
    (ins Log nur der Typ der Ausnahme, nie ihr Text)."""
    try:
        if weg == "/seite/custom/befoerdern":
            fingerabdruck = angaben.get("agent_fingerabdruck")
            return _json(202, custom_space.befoerdern(
                str(angaben.get("auftrag") or ""),
                agent_fingerabdruck=fingerabdruck if isinstance(fingerabdruck, str) else None, org=org))
        return _json(202, custom_space.entfernen(str(angaben.get("kennung") or ""), org=org))
    except custom_space.CustomUnbekannt as fehler:
        return _json(404, {"error": "custom", "satz": str(fehler)})
    except custom_space.CustomFehler as fehler:
        return _json(409, {"error": "custom", "satz": str(fehler)})
    except Exception as fehler:  # noqa: BLE001 - die Seite bekommt immer eine Antwort mit Satz
        logger.warning("Weg %s gescheitert: %s", weg, type(fehler).__name__)
        return _json(500, {"error": "custom", "satz": SATZ_CUSTOM_FEHLER})


def seite_schreiben(pfad: str, koerper: bytes,
                    aufrufer: Optional[Callable[[], Optional[vibe.Aufrufer]]] = None,
                    org: str = custom_ablage.ORG_VORGABE) -> Tuple[int, str, bytes]:
    """Schreibwege der eigenen Seite: Vibe-Coder (Schalter ``CODING_VIBE_AN``), Vorschau-Knopf und die eigenen
    Spaces, alle fuer die Marke ``org`` der Anfrage aus dem Einlass (ein Auftrag einer anderen Marke antwortet genau
    wie ein fehlender)."""
    try:
        angaben = json.loads(koerper.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "kein_json"})
    if not isinstance(angaben, dict):
        return _json(400, {"error": "kein_json_objekt"})
    weg = urllib.parse.urlsplit(pfad).path.rstrip("/")
    try:
        if weg == "/seite/vibe/zug":
            return _json(200, vibe.zug(str(angaben.get("auftrag") or ""), str(angaben.get("satz") or ""),
                                       (aufrufer or vibe.abo_aufrufer)(), org=org))
        if weg == "/seite/vibe/rueckgaengig":
            if not vibe.an():
                raise vibe.VibeFehler("Nachbessern ist noch nicht angeschlossen.")
            return _json(200, vibe.rueckgaengig(str(angaben.get("auftrag") or ""), str(angaben.get("commit") or ""),
                                                org=org))
        if weg == "/seite/vorschau":
            if _pruefung_aktiv():
                # fuer_lauf wuerde die Sandbox mitten im Test fuer einen anderen Lauf neu setzen.
                raise vorschau_modul.VorschauFehler(
                    "Gerade läuft eine App-Prüfung; die Sandbox gehört ihr. Bitte danach noch einmal versuchen.")
            return _json(202, vorschau_modul.fuer_lauf(str(angaben.get("auftrag") or ""), org=org))
        if weg in ("/seite/custom/befoerdern", "/seite/custom/entfernen"):
            return _custom_weg(weg, angaben, org)
    except vibe.VibeFehler as fehler:
        return _json(409, {"error": "vibe", "satz": str(fehler)})
    except vorschau_modul.VorschauFehler as fehler:
        return _json(409, {"error": "vorschau", "satz": str(fehler)})
    except pipeline.PipelineFehler as fehler:
        return _fehler(fehler)
    return _json(404, {"error": "unbekannter_pfad"})


# ── Einlass: Anmeldung ueber den Zugangsdienst (Stufen aus, melden, scharf) ───────────────────

EINLASS_DIENST = "coding"       # VIBEMIND_ZUGANG_STUFE_CODING
EINLASS_BEREICH = "projects"    # der Bereich, den die Auskunft nennen muss
OFFEN = frozenset({"/health"})  # nie durch den Einlass: der Waechter startet den Dienst sonst immer wieder neu
SEITEN_WEGE = frozenset({"/", "/seite.js", "/seite.css"})   # Ablehnung als Satz statt JSON
_einlass_stueck: Optional[einlass_modul.Einlass] = None
_einlass_sperre = threading.Lock()

_ABLEHNUNG_JSON = {401: "anmeldung_fehlt", 403: "kein_zugang", 503: "zugang_nicht_pruefbar"}
_ABLEHNUNG_SATZ = {
    401: "Anmeldung fehlt. Bitte in der VibeMind-App anmelden.",
    403: "Mit dieser Anmeldung gibt es keinen Zugang zum Project Space.",
    503: "Der Zugang lässt sich gerade nicht prüfen. Bitte später neu laden.",
}


def einlass_setzen(einlass: Optional[einlass_modul.Einlass]) -> None:
    """Fuer Tests: ein vorbereitetes Stueck setzen; None laesst das naechste Mal neu aus der Umgebung lesen."""
    global _einlass_stueck
    with _einlass_sperre:
        _einlass_stueck = einlass


def _einlass() -> einlass_modul.Einlass:
    """Ein Stueck je Prozess, beim ersten Gebrauch aus der Umgebung gelesen."""
    global _einlass_stueck
    with _einlass_sperre:
        if _einlass_stueck is None:
            _einlass_stueck = einlass_modul.Einlass(einlass_modul.einstellungen_lesen(os.environ, EINLASS_DIENST))
        return _einlass_stueck


def zugang(pfad: str, kopf: Optional[str], *, seite: bool,
           org_kopf: Optional[str] = None) -> Tuple[Optional[Tuple[int, str, bytes]], Optional[str]]:
    """``(None, org)`` = durch fuer die Marke ``org``; sonst ``(Ablehnung, None)`` mit der fertigen Ablehnung
    (Status, Art, Koerper). ``kopf`` ist ``Authorization``, ``org_kopf`` der rohe Wert von
    ``X-VibeMind-Organisation`` (None, wenn er fehlt).

    Heute ist jeder Weg ohne Anmeldung offen, deshalb gilt der bisherige Weg immer als erlaubt
    (``alt_erlaubt``): auf ``aus`` und ``melden`` kommt alles durch, nur ``scharf`` lehnt ab.
    Die Marke kommt nur aus dem Einlass (``organisation_der_anfrage``): ohne Kopf die eingestellte Organisation
    (ist sie leer, ``vibemind``: der Bestand gehoert vibemind); eine andere Marke nur, wenn die Auskunft genau sie
    erlaubt hat, sonst 403. Die Ablehnung nennt nie den Wert der Anmeldung."""
    if (urllib.parse.urlsplit(pfad).path.rstrip("/") or "/") in OFFEN:
        return None, None
    einlass = _einlass()
    urteil = einlass.entscheiden(einlass_modul.bearer_aus(kopf), EINLASS_BEREICH, alt_erlaubt=True,
                                 organisation=einlass_modul.organisation_aus(org_kopf))
    if urteil.durch:
        eingestellt = einlass.einstellungen.organisation or custom_ablage.ORG_VORGABE
        org = einlass_modul.organisation_der_anfrage(urteil, org_kopf, eingestellt)
        if org is not None:
            return None, org
        status = 403
    else:
        status = urteil.status if urteil.status in _ABLEHNUNG_JSON else 503
    if seite:
        satz = _ABLEHNUNG_SATZ[status]
        koerper = f"<!doctype html>\n<meta charset=\"utf-8\">\n<p>{satz}</p>\n".encode("utf-8")
        return (status, "text/html; charset=utf-8", koerper), None
    return _json(status, {"error": _ABLEHNUNG_JSON[status]}), None


class Handler(BaseHTTPRequestHandler):
    server_version = "coding-dienst/1"
    aufsicht: Aufsicht

    def _antwort(self, status: int, art: str, koerper: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", art)
        self.send_header("Content-Length", str(len(koerper)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", f"{CSP}; frame-src {oberflaechen.rahmen_quellen()}")
        self.end_headers()
        self.wfile.write(koerper)

    def _ablehnen(self, status: int, fehler: str) -> None:
        self._abweisen(_json(status, {"error": fehler}))

    def _abweisen(self, antwort: Tuple[int, str, bytes]) -> None:
        """Ablehnung eines POST: erst den Rumpf verwerfen, dann antworten.

        Bleibt ungelesener Rumpf im Puffer, schickt Windows beim Schliessen ein RST, und der Client
        verliert die schon geschickte Antwort (WinError 10053). Gelesen wird hoechstens
        ``GROESSTER_KOERPER`` mit kurzer Frist; ist er groesser, schliesst die Verbindung danach.
        """
        roh = self.headers.get("Content-Length") or "0"
        rest = int(roh) if roh.isdigit() else 0
        if 0 < rest <= GROESSTER_KOERPER:
            try:
                self.connection.settimeout(2)
                while rest > 0:
                    stueck = self.rfile.read(min(rest, 65536))
                    if not stueck:
                        break
                    rest -= len(stueck)
            except OSError:
                pass
        self.close_connection = True
        self._antwort(*antwort)

    def _eigener_host(self) -> bool:
        return host_erlaubt(self.headers.get("Host"), self.server.server_address[1])

    def do_GET(self) -> None:  # noqa: N802
        if not self._eigener_host():
            return self._antwort(*_json(403, {"error": "fremder_host"}))
        weg = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
        if weg in OFFEN:
            return self._antwort(*lesen(self.path))
        # Die Seite traegt den Zufall der Seiten-POSTs: nur lokal ausliefern, nie an Container.
        if weg == "/" and not self._lokal():
            return self._antwort(*_json(403, {"error": "seite_nur_lokal"}))
        abgelehnt, org = zugang(self.path, self.headers.get("Authorization"), seite=weg in SEITEN_WEGE,
                                org_kopf=self.headers.get(einlass_modul.KOPF_ORGANISATION))
        if abgelehnt is not None or org is None:
            return self._antwort(*(abgelehnt or _json(403, {"error": "kein_zugang"})))
        self._antwort(*lesen(self.path, org))

    def _lokal(self) -> bool:
        return (lokaler_host(self.headers.get("Host"), self.server.server_address[1])
                and loopback(str(self.client_address[0])))

    def _von_eigener_seite(self) -> bool:
        """Ein Aufruf der eigenen Seite: lokaler Host und Loopback-Gegenstelle, gleicher Ursprung,
        ``Sec-Fetch-Site: same-origin`` (Pflicht, fehlt nie bei einem heutigen Browser) und der Zufall
        dieses Dienststarts im eigenen Kopf (erzwingt bei Fremden ausserdem eine Vorabfrage, die nie erlaubt wird)."""
        port = self.server.server_address[1]
        ursprung = self.headers.get("Origin") or ""
        zufall = self.headers.get(KOPF_SEITE) or ""
        return (self._lokal()
                and ursprung in {f"http://{HOST}:{port}", f"http://localhost:{port}"}
                and hmac.compare_digest(zufall.encode("utf-8"), SEITEN_ZUFALL.encode("ascii"))
                and self.headers.get("Sec-Fetch-Site") == "same-origin"
                and "application/json" in (self.headers.get("Content-Type") or ""))

    def do_POST(self) -> None:  # noqa: N802
        if not self._eigener_host():
            return self._ablehnen(403, "fremder_host")
        if urllib.parse.urlsplit(self.path).path.startswith(SEITE_PFAD):
            if not self._von_eigener_seite():
                return self._ablehnen(403, "nur_von_der_eigenen_seite")
            laenge = int(self.headers.get("Content-Length") or "0") if (self.headers.get("Content-Length") or "0").isdigit() else -1
            if laenge < 0 or laenge > GROESSTER_KOERPER:
                return self._ablehnen(413, "koerper_zu_gross")
            abgelehnt, org = zugang(self.path, self.headers.get("Authorization"), seite=False,
                                    org_kopf=self.headers.get(einlass_modul.KOPF_ORGANISATION))
            if abgelehnt is not None or org is None:
                return self._abweisen(abgelehnt or _json(403, {"error": "kein_zugang"}))
            return self._antwort(*seite_schreiben(self.path, self.rfile.read(laenge), org=org))
        # Eine Seite in einem Browser schickt "Origin" mit; dieser Weg ist fuer Dienste, nicht fuer Seiten.
        if self.headers.get("Origin") or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._ablehnen(403, "nur_json_ohne_origin")
        try:
            laenge = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            laenge = -1
        if laenge < 0 or laenge > GROESSTER_KOERPER:
            return self._ablehnen(413, "koerper_zu_gross")
        # Auf scharf braucht ein Schreibweg beides: die Anmeldung hier, danach den Schreibschluessel.
        abgelehnt, org = zugang(self.path, self.headers.get("Authorization"), seite=False,
                                org_kopf=self.headers.get(einlass_modul.KOPF_ORGANISATION))
        if abgelehnt is not None or org is None:
            return self._abweisen(abgelehnt or _json(403, {"error": "kein_zugang"}))
        self._antwort(*schreiben(self.path, self.rfile.read(laenge), self.headers.get(KOPF_SCHLUESSEL), self.aufsicht,
                                 org))

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # still: die Seite fragt alle zwei Sekunden


class _EinzigerServer(ThreadingHTTPServer):
    """Belegt den Port allein.

    HTTPServer setzt SO_REUSEADDR; unter Windows darf damit ein zweiter Prozess denselben Port
    binden. Zwei Dienste hiessen zwei Aufsichten, die je einen Erzeuger starten koennen.
    """

    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def server(port: int, aufsicht: Aufsicht) -> ThreadingHTTPServer:
    behandler = type("CodingHandler", (Handler,), {"aufsicht": aufsicht})
    return _EinzigerServer((HOST, port), behandler)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dienst des Coding-Space: Seite, Lesen, Anstoss, Aufsicht")
    parser.add_argument("--port", type=int, default=_zahl("CODING_DIENST_PORT", DEFAULT_PORT))
    port = parser.parse_args(argv).port
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    aufsicht = Aufsicht(bereit=modelldienst_bereit, melder=melden.melder())
    verwaist = aufsicht.verwaiste_schliessen()
    if verwaist:
        logger.info("Beim Start als unterbrochen markiert: %s", ", ".join(verwaist))
    if custom_ablage.an():
        try:
            geschlossen = custom_space.verwaiste_schliessen()
            if geschlossen:
                logger.info("Beim Start als unterbrochen geschlossen (eigene Spaces): %s", ", ".join(geschlossen))
        except Exception as fehler:  # noqa: BLE001 - der Dienst muss trotzdem starten
            logger.warning("Verwaiste eigene Spaces ließen sich nicht schließen: %s", type(fehler).__name__)
    # Ein ssh-Tunnel der Vorschau aus einem frueheren Dienst (Absturz, harter Abbruch) wird hier beendet.
    vorschau_modul.tunnel_aufraeumen()
    halt = threading.Event()
    threading.Thread(target=aufsicht.wache, args=(halt,), name="coding-aufsicht", daemon=True).start()
    if custom_ablage.an():   # gescheiterte Anbindungen (OpenFang, Gehirn) selbst nachholen: jetzt und im Takt
        threading.Thread(target=custom_space.nachholen_wache, args=(halt,), name="custom-nachholen",
                         daemon=True).start()
    dienst = server(port, aufsicht)
    print(f"coding-dienst bereit auf http://{HOST}:{port}", file=sys.stderr, flush=True)
    try:
        dienst.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        halt.set()
        vorschau_modul.tunnel_stoppen()
        dienst.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

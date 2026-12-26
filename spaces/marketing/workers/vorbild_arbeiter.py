"""Arbeiter der Vorbild-Uebernahme am PC (Stufe 1 und 2, Entwurf 2026-12-25 und Nachtrag 2026-12-26). Alle fuenf
Minuten ein Durchgang von ``spaces.video.regie.uebernahme.ablauf``: hoechstens eine Auswahl aus
``knowledge/Vorbilder/Auswahl`` wird geladen, vermessen, die Kopie geloescht, angesehen und abgelegt, ein Reel als
Bauanleitung, ein Erklaervideo als Skill-Entwurf der Regie (Stand ``entwurf``). Gestartet von
``marketing-dienste-starten.ps1``; Gesundheits-Port 8166 (``GET /health``, JSON).

Regeln, die hier gelten:
- Nur bei ``VORBILD_UEBERNAHME=an`` liest oder schreibt der Arbeiter etwas; sonst meldet er ``aus`` und wartet.
- Beim Start einmal ``nach_neustart`` (verwaiste Laura, liegende Kopien), auch bei Schalter aus; einmal am Tag
  ``aufraeumen`` (28 Tage).
- Keine Ausnahme toetet die Schleife; im Stand und im Log steht nur die Fehlerklasse, nie ein fremder Text.
- Meldungen an den Betreiber gehen ueber ``scripts/notify_telegram.py`` und enthalten nur eigene Saetze.
- Den Befehl der Modell-Tuer fuer die Messung der CLI (``cli_messung``) baut ``tuer_befehl`` mit dem Code der Tuer
  selbst (``claw/shim/marketing_shim.py``); der Ablauf unter ``spaces/video/regie`` importiert nichts von hier.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import ModuleType

from spaces.video.regie.uebernahme.ablauf import (
    aufraeumen,
    durchgang,
    einstellungen_aus_umgebung,
    nach_neustart,
    Werkzeuge,
    schalter_an,
    werkzeuge_aus_umgebung,
)
from spaces.video.regie.uebernahme.cli_messung import TuerBefehl
from spaces.video.regie.uebernahme.modell import MODELL

LOG = logging.getLogger("vorbild_arbeiter")
PORT = 8166            # 8162 traegt am PC schon ein anderer Dienst (25.12.2026)
TAKT_S = 300
OS_WURZEL = Path(__file__).resolve().parents[3]           # vibemind-os
WURZEL = OS_WURZEL.parent                                  # Vibemind_V1
TELEGRAM = WURZEL / "scripts" / "notify_telegram.py"
OHNE_FENSTER = 0x08000000                                  # CREATE_NO_WINDOW
TUER_CODE = OS_WURZEL / "spaces" / "marketing" / "claw" / "shim" / "marketing_shim.py"
_TUER_MODUL: dict[str, ModuleType] = {}

STAND: dict[str, object] = {"dienst": "vorbild-uebernahme", "letztes_ergebnis": None, "letzter_lauf": None}
_AUFGERAEUMT: dict[str, date | None] = {"tag": None}


def telegram(text: str) -> None:
    """Eine Meldung an den Betreiber; ein Fehler steht nur im Log."""
    try:
        ergebnis = subprocess.run([sys.executable, str(TELEGRAM), text], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30, creationflags=OHNE_FENSTER)
        if ergebnis.returncode == 0:
            LOG.info("Telegram gesendet")
        else:
            LOG.warning("Telegram nicht gesendet (rc=%s)", ergebnis.returncode)
    except Exception as fehler:  # noqa: BLE001 - die Meldung darf den Arbeiter nicht toeten
        LOG.warning("Telegram gescheitert (%s)", type(fehler).__name__)


def _tuer_modul() -> ModuleType:
    """Der Code der Tuer, einmal geladen: aus seiner Datei, unter eigenem Namen, ohne den Suchpfad des Prozesses
    zu aendern und ohne Eintrag in ``sys.modules`` (die Tuer ist ein Skript-Ordner, kein Paket, und braucht nur die
    Standardbibliothek)."""
    if "modul" not in _TUER_MODUL:
        spec = importlib.util.spec_from_file_location("vorbild_arbeiter_tuer", TUER_CODE)
        if spec is None or spec.loader is None:
            raise ImportError("Code der Modell-Tuer nicht ladbar")
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        _TUER_MODUL["modul"] = modul
    return _TUER_MODUL["modul"]


def tuer_befehl(system: str, bilder_ordner: str) -> TuerBefehl:
    """Der Befehl, den die Tuer fuer eine Anfrage mit Bildern und ``marketing_ohne_werkzeuge`` starten wuerde, gebaut
    mit ihrem eigenen ``_build_command``. Gebaut wird in der Umgebung des Arbeiters, nicht der laufenden Tuer: Beide
    startet dasselbe Startskript, aber eine Variable, die nur die Tuer hat (etwa ein eigenes ``CLAUDE_CODE_CLI``),
    sieht die Messung nicht. Die Datei mit dem System-Text loescht die Messung danach."""
    argv, systemdatei, umgebung = _tuer_modul()._build_command(
        system_prompt=system, model=MODELL, response_format=None, streaming=False, bilder_ordner=bilder_ordner,
        ohne_werkzeuge=True)
    return TuerBefehl(argv=list(argv), umgebung=dict(umgebung), aufraeumen=(systemdatei,) if systemdatei else ())


def _werkzeuge() -> Werkzeuge:
    return werkzeuge_aus_umgebung(telegram, tuer_befehl=tuer_befehl)


def ein_takt(jetzt: datetime) -> str:
    """Ein Takt: einmal am Tag aufraeumen (auch bei Schalter aus, Pruefung Fund 3), dann bei an ein Durchgang.
    Rueckgabe: kurzer Satz fuer Stand und Log."""
    an = schalter_an()
    einstellungen = einstellungen_aus_umgebung()
    if einstellungen is None:
        return "wartet: VIDEO_SKILL_ABLAGE fehlt oder zeigt auf keinen Ordner" if an else "aus"
    try:
        if _AUFGERAEUMT["tag"] != jetzt.date():
            _AUFGERAEUMT["tag"] = jetzt.date()
            anzahl = aufraeumen(einstellungen, jetzt.astimezone())
            if anzahl:
                LOG.info("%s Uebernahmen nach der Frist aufgeraeumt", anzahl)
        if not an:
            return "aus"
        return durchgang(einstellungen, _werkzeuge())
    except Exception as fehler:  # noqa: BLE001 - nichts darf die Schleife toeten
        LOG.warning("Durchgang gescheitert (%s)", type(fehler).__name__)
        return f"fehler: {type(fehler).__name__}"


class _Gesundheit(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        rumpf = json.dumps(STAND, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(rumpf)))
        self.end_headers()
        self.wfile.write(rumpf)

    def log_message(self, *_: object) -> None:
        pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    threading.Thread(target=HTTPServer(("127.0.0.1", PORT), _Gesundheit).serve_forever, daemon=True).start()
    einstellungen = einstellungen_aus_umgebung()        # Aufraeumen bei jedem Start, auch bei Schalter aus
    if einstellungen is not None:
        try:
            nach_neustart(einstellungen, _werkzeuge())
        except Exception as fehler:  # noqa: BLE001
            LOG.warning("Aufraeumen nach dem Neustart gescheitert (%s)", type(fehler).__name__)
    while True:
        STAND["letztes_ergebnis"] = ein_takt(datetime.now())
        STAND["letzter_lauf"] = time.strftime("%Y-%m-%d %H:%M:%S")
        LOG.info("Takt: %s", STAND["letztes_ergebnis"])
        time.sleep(TAKT_S)


if __name__ == "__main__":
    main()

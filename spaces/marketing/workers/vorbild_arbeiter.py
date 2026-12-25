"""Arbeiter der Vorbild-Uebernahme am PC (Stufe 1, Entwurf 2026-12-25). Alle fuenf Minuten ein Durchgang von
``spaces.video.regie.uebernahme.ablauf``: hoechstens eine Auswahl aus ``knowledge/Vorbilder/Auswahl`` wird geladen,
vermessen, die Kopie geloescht, angesehen und als Bauanleitung abgelegt. Gestartet von
``marketing-dienste-starten.ps1``; Gesundheits-Port 8166 (``GET /health``, JSON).

Regeln, die hier gelten:
- Nur bei ``VORBILD_UEBERNAHME=an`` liest oder schreibt der Arbeiter etwas; sonst meldet er ``aus`` und wartet.
- Beim Start einmal ``nach_neustart`` (verwaiste Laura, liegende Kopien), auch bei Schalter aus; einmal am Tag
  ``aufraeumen`` (28 Tage).
- Keine Ausnahme toetet die Schleife; im Stand und im Log steht nur die Fehlerklasse, nie ein fremder Text.
- Meldungen an den Betreiber gehen ueber ``scripts/notify_telegram.py`` und enthalten nur eigene Saetze.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from spaces.video.regie.uebernahme.ablauf import (
    aufraeumen,
    durchgang,
    einstellungen_aus_umgebung,
    nach_neustart,
    schalter_an,
    werkzeuge_aus_umgebung,
)

LOG = logging.getLogger("vorbild_arbeiter")
PORT = 8166            # 8162 traegt am PC schon ein anderer Dienst (25.12.2026)
TAKT_S = 300
OS_WURZEL = Path(__file__).resolve().parents[3]           # vibemind-os
WURZEL = OS_WURZEL.parent                                  # Vibemind_V1
TELEGRAM = WURZEL / "scripts" / "notify_telegram.py"
OHNE_FENSTER = 0x08000000                                  # CREATE_NO_WINDOW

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
        return durchgang(einstellungen, werkzeuge_aus_umgebung(telegram))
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
            nach_neustart(einstellungen, werkzeuge_aus_umgebung(telegram))
        except Exception as fehler:  # noqa: BLE001
            LOG.warning("Aufraeumen nach dem Neustart gescheitert (%s)", type(fehler).__name__)
    while True:
        STAND["letztes_ergebnis"] = ein_takt(datetime.now())
        STAND["letzter_lauf"] = time.strftime("%Y-%m-%d %H:%M:%S")
        LOG.info("Takt: %s", STAND["letztes_ergebnis"])
        time.sleep(TAKT_S)


if __name__ == "__main__":
    main()

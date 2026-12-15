"""Die Marketing-Oberflaeche mit zwei Marken, fuer den Beweis der App (Welle 1b, Aufgabe 5).

Kein Test und kein Teil des Dienstes: ein Hilfsmodul bei den Tests (pytest sammelt es nicht, der Name beginnt
nicht mit test_). Keine Datenbank, kein Netz: einige lesende `daten.*` sind Attrappen mit erfundenen Inhalten,
jeder andere Weg zu Pult und Datenbank ist geschlossen (antwortet 503, siehe attrappen_einsetzen), die Auskunft
des Zugangsdienstes ist eine Funktion. Bindet nur 127.0.0.1.

    python -m spaces.marketing.tests.hilfen.vorschau_marken --port 0 --ende-bei-eof

Marken (beide aktiv):
    vibemind  "VibeMind"  Newsletter "Probe A", Reel "Reel von VibeMind"
    markeb    "Marke B"   Newsletter "Probe B", Reel "Reel von Marke B"

Einlass auf Stufe `melden` fuer die eingestellte Marke vibemind mit der uebergeordneten `plattform`. Die
nachgestellte Auskunft laesst jeden nicht leeren Ausweis fuer vibemind und markeb mit dem Bereich marketing ein,
jede andere Marke nicht (403). Mit dem Kopf X-VibeMind-Organisation zeigt die Oberflaeche genau diese Marke.
Der feste Schluessel (MARKETING_UI_KEY) ist zufaellig je Start und wird nie gedruckt.

Druckt beim Start eine Zeile "vorschau-marken http://127.0.0.1:<port>"; sonst nichts.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sys
import threading
from typing import Callable

HOST = "127.0.0.1"
EINGESTELLT = "vibemind"
UEBER = "plattform"
ERLAUBT = ("vibemind", "markeb")
FIRMEN = [{"id": "vibemind", "name": "VibeMind", "aktiv": True, "einrichtung": None},
          {"id": "markeb", "name": "Marke B", "aktiv": True, "einrichtung": None}]


def _newsletter(titel: str) -> dict:
    return {"id": titel, "art": "newsletter", "titel": titel, "status": "entwurf", "offene_rueckmeldungen": 0,
            "fassungen": 1, "format": "seite", "erstellt_am": "2026-12-14T09:00:00+00:00"}


def _reel(titel: str) -> dict:
    return {"id": titel, "titel": titel, "status": "fertig", "art": "bilder", "briefing": {"format": "quadrat"},
            "dauer_s": 12.0, "erstellt_am": "2026-12-14T10:00:00"}


NEWSLETTER = {"vibemind": [_newsletter("Probe A")], "markeb": [_newsletter("Probe B")]}
REELS = {"vibemind": [_reel("Reel von VibeMind")], "markeb": [_reel("Reel von Marke B")]}


def auskunft(_adresse: str, organisation: str, wert: str) -> tuple[int, bytes]:
    """Nachgestellte Auskunft (GET /v1/zugang): jeder nicht leere Ausweis ist ein Mitglied mit dem Bereich
    marketing, fuer vibemind und markeb; sonst 401 (kein Ausweis) oder 403 (andere Marke)."""
    if not wert:
        return 401, b"{}"
    if organisation not in ERLAUBT:
        return 403, b"{}"
    return 200, json.dumps({"organization": {"id": f"org-{organisation}", "slug": organisation, "ueber": UEBER},
                            "subject": {"kind": "member", "id": "probe-mitglied"},
                            "access": {"blocked": None, "spaces": ["marketing"]}}).encode()


def attrappen_einsetzen(setzen: Callable[[object, str, object], None] = setattr) -> None:
    """Ersetzt die lesenden daten.* dieses Prozesses durch die erfundenen Inhalte (nur in der Vorschau).
    setzen: wie setattr; ein Test gibt monkeypatch.setattr, damit nach ihm alles wieder ist wie vorher.

    Vorher wird jeder Weg zu Pult und Datenbank geschlossen, damit alles, was hier nicht nachgestellt ist (jedes
    Schreiben, jedes andere Lesen), mit "nicht erreichbar" (503) endet statt die Umgebung des Prozesses zu nutzen:
    - daten._rufen: der einzige Weg von daten.* (und stil_daten) zu den Pult-Funktionen;
    - editor.pult: der Editor ruft das Pult im Prozess ueber server.app, an daten vorbei;
    - medien_mandant.sicht: die Bildregel des Editors liest die Datenbank direkt (Fehler: Bild gilt als fremd)."""
    from spaces.marketing.api import medien_mandant
    from spaces.marketing.api.oberflaeche import daten, editor

    def zu(*_werte, **_benannt):
        raise daten.DatenFehler("nicht_erreichbar")

    async def pult_zu(*_werte, **_benannt):
        raise editor.PultFehler("nicht_erreichbar")

    def sicht_zu(*_werte, **_benannt):
        raise RuntimeError("Vorschau ohne Datenbank")

    setzen(daten, "_rufen", zu)
    setzen(editor, "pult", pult_zu)
    setzen(medien_mandant, "sicht", sicht_zu)

    setzen(daten, "firmen", lambda: [dict(f) for f in FIRMEN])
    setzen(daten, "newsletter", lambda m: list(NEWSLETTER.get(m, [])))
    setzen(daten, "plan", lambda m, von, bis: [])
    setzen(daten, "kampagnen", lambda m: [])
    setzen(daten, "marke", lambda m: {"name": next((f["name"] for f in FIRMEN if f["id"] == m), m)})
    setzen(daten, "reels", lambda m, archiv: [] if archiv else list(REELS.get(m, [])))
    setzen(daten, "podcast", lambda m: [])
    setzen(daten, "chat_verlauf", lambda m, limit=40: [])


def app_bauen(setzen: Callable[[object, str, object], None] = setattr):
    """Die Oberflaeche mit den Attrappen und dem Einlass auf melden; setzt einen zufaelligen festen Schluessel.
    setzen wie bei attrappen_einsetzen."""
    from fastapi import FastAPI

    from spaces.marketing.api import oberflaeche
    from spaces.marketing.api.oberflaeche import huelle
    from spaces.zugang import einlass

    os.environ[huelle.SCHLUESSEL_ENV] = secrets.token_hex(24)
    attrappen_einsetzen(setzen)
    e = einlass.Einstellungen("marketing", "melden", "https://zugang.example.invalid", EINGESTELLT, UEBER)
    huelle.einlass_setzen(einlass.Einlass(e, holen=auskunft, melder=lambda _zeile: None))
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return app


def freier_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _warten_auf_eof(server) -> None:
    for _zeile in sys.stdin:
        pass
    server.should_exit = True


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Marketing-Oberflaeche mit zwei Marken, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0: ein freier Port")
    parser.add_argument("--ende-bei-eof", action="store_true", help="endet, sobald die Standardeingabe schliesst")
    wahl = parser.parse_args(argv)
    port = wahl.port or freier_port()
    server = uvicorn.Server(uvicorn.Config(app_bauen(), host=HOST, port=port, access_log=False, log_level="warning"))
    if wahl.ende_bei_eof:
        threading.Thread(target=_warten_auf_eof, args=(server,), daemon=True).start()
    print(f"vorschau-marken http://{HOST}:{port}", flush=True)
    server.run()


if __name__ == "__main__":
    main()

"""Die Abrechnung mit erfundenen Daten: zum Ansehen und fuer die Abnahme.

Keine Datenbank, keine Anmeldung. Die Daten kommen aus `beispiel` und sind nach dem Ende weg.
Wer fragt, steht im Cookie `sicht` (`mensch` oder `agent`, ohne Cookie `mensch`); umgeschaltet
wird ueber `/sicht/mensch` und `/sicht/agent`, mit `?weiter=` zurueck auf dasselbe Angebot.
Diese Wege gibt es nur hier, nie im Dienst.
Bindet nur 127.0.0.1. Die Datei steht bei den Tests und kommt damit nicht ins Abbild.

    python -m spaces.abrechnung.tests.vorschau [--port 8174]
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from spaces.abrechnung.beispiel import AGENT, MENSCH, ORG, beispiel
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.speicher import NichtGefunden

HOST = "127.0.0.1"
PORT = 8174
COOKIE = "sicht"
AUSSTELLER = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "",
                        "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.")
SICHTEN = {"mensch": Angemeldet(ORG, MENSCH), "agent": Angemeldet(ORG, AGENT)}
_ZURUECK = re.compile(r"/angebot(\?id=[0-9a-f]{32})?")      # nur dorthin fuehrt der Umschalter zurueck


def _jetzt() -> datetime:
    return datetime.now(timezone.utc)


def _wer(request: Request) -> Angemeldet:
    """Die Sicht aus dem Cookie; ohne Cookie Mensch, ein anderer Wert ist nicht angemeldet."""
    wer = SICHTEN.get(request.cookies.get(COOKIE, "mensch"))
    if wer is None:
        raise NichtAngemeldet()
    return wer


def vorschau_app(jetzt: datetime | None = None) -> FastAPI:
    """Mit `jetzt` stehen Daten und Uhr fest auf diesem Zeitpunkt, ohne gilt die echte Zeit."""
    uhr = _jetzt if jetzt is None else (lambda: jetzt)
    app = app_bauen(beispiel(uhr()), _wer, AUSSTELLER, uhr)

    @app.get("/sicht")
    def sicht(request: Request) -> dict[str, str]:
        return {"sicht": _wer(request).urheber.art}

    @app.get("/sicht/{art}")
    def sicht_setzen(art: str, request: Request) -> RedirectResponse:
        """Fuehrt nach `?weiter=` zurueck, aber nur auf die Angebotsseite; alles andere auf `/`."""
        if art not in SICHTEN:
            raise NichtGefunden("Diese Sicht gibt es nicht.")
        ziel = request.query_params.get("weiter", "")
        weiter = RedirectResponse(ziel if _ZURUECK.fullmatch(ziel) else "/", status_code=303)
        weiter.set_cookie(COOKIE, art, path="/", httponly=True, samesite="lax")
        return weiter

    return app


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Abrechnung mit erfundenen Daten, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    return parser


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    wahl = parser_bauen().parse_args(argv)
    print(f"vorschau http://{HOST}:{wahl.port}/", flush=True)
    uvicorn.run(vorschau_app(), host=HOST, port=wahl.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()

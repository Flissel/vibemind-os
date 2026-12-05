"""Der Portfolio-Dienst mit der Beispielfirma: zum Ansehen der zwei Seiten.

Kein Speicher auf der Platte, keine Anmeldung. Wer fragt, sagt der Cookie `portfolio_sicht_als`,
gesetzt ueber den Umschalter "Sicht als" der Seite. Der Umschalter ist kein Schutz: Jede Person
der Beispielfirma laesst sich waehlen. Deshalb bindet die Vorschau nur 127.0.0.1, und die Datei
steht bei den Tests.

    python -m spaces.portfolio.tests.vorschau --port 8184

Ohne Cookie gilt die erste Person aus `/vorschau/personen`; ein Cookie mit unbekannter Kennung
gilt als nicht angemeldet (401).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from spaces.portfolio.beispiel import ORG, BeispielPruefer, beispielfirma
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.gespraech import BeispielFuehrer, Fuehrer
from spaces.portfolio.plan import BeispielPlaner, Planer
from spaces.portfolio.pruefung import Pruefer

HOST = "127.0.0.1"
PORT = 8184
COOKIE = "portfolio_sicht_als"

PERSON_UNBEKANNT = "Diese Person gibt es hier nicht."


class SichtAls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mitglied_id: str


def _jetzt() -> datetime:
    return datetime.now(timezone.utc)


def vorschau_app(jetzt: datetime | None = None, pruefer: Pruefer | None = None,
                 fuehrer: Fuehrer | None = None, planer: Planer | None = None) -> FastAPI:
    """Ein frischer Dienst auf einer frischen Beispielfirma, dazu die zwei Wege der Vorschau.

    Bewertet wird mit dem `BeispielPruefer` (Tests geben einen anderen als `pruefer`), durchs
    Gespraech fuehrt der `BeispielFuehrer` (oder `fuehrer`), den Plan nach einer Annahme schlaegt
    der `BeispielPlaner` vor (oder `planer`), alles in der Anfrage selbst. Mit `jetzt` steht die Uhr
    des Dienstes auf diesem Zeitpunkt (fuer Tests); ohne laeuft sie mit.
    """
    speicher = beispielfirma(jetzt or _jetzt())
    uhr = (lambda: jetzt) if jetzt is not None else _jetzt

    def personen() -> list[dict]:
        abteilung = {a.id: a.name for a in speicher.abteilungen(ORG)}
        liste = [{"id": m.id, "name": m.name, "stufe": m.stufe, "abteilung": abteilung.get(m.abteilung_id, "?")}
                 for m in speicher.mitglieder(ORG)]
        return sorted(liste, key=lambda p: (p["abteilung"], p["name"]))

    def wer(request: Request) -> Angemeldet:
        kennung = request.cookies.get(COOKIE)
        if kennung is None:
            return Angemeldet(ORG, speicher.mitglied(ORG, personen()[0]["id"]))
        mitglied = speicher.mitglied(ORG, kennung)
        if mitglied is None:
            raise NichtAngemeldet()
        return Angemeldet(ORG, mitglied)

    app = app_bauen(speicher, wer, uhr=uhr, pruefer=pruefer or BeispielPruefer(),
                    fuehrer=fuehrer or BeispielFuehrer(), planer=planer or BeispielPlaner())

    @app.get("/vorschau/personen")
    def personen_lesen():
        return personen()

    @app.post("/vorschau/sicht-als")
    def sicht_als(rumpf: SichtAls):
        mitglied = speicher.mitglied(ORG, rumpf.mitglied_id)
        if mitglied is None:
            return JSONResponse(status_code=404, content={"fehler": PERSON_UNBEKANNT})
        antwort = JSONResponse({"id": mitglied.id, "name": mitglied.name})
        antwort.set_cookie(COOKIE, mitglied.id, path="/", httponly=True, samesite="lax")
        return antwort

    return app


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Portfolio mit der Beispielfirma, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    return parser


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    wahl = parser_bauen().parse_args(argv)
    print(f"vorschau auf {HOST}:{wahl.port}", flush=True)
    uvicorn.run(vorschau_app(), host=HOST, port=wahl.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()

"""Der Portfolio-Dienst mit der Beispielfirma: zum Ansehen der zwei Seiten.

Kein Speicher auf der Platte, keine Anmeldung. Wer fragt, sagt der Cookie `portfolio_sicht_als`,
gesetzt ueber den Umschalter "Sicht als" der Seite. Der Umschalter ist kein Schutz: Jede Person
der Beispielfirma laesst sich waehlen. Deshalb bindet die Vorschau nur 127.0.0.1, und die Datei
steht bei den Tests.

    python -m spaces.portfolio.tests.vorschau --port 8184
    python -m spaces.portfolio.tests.vorschau --port 8184 --abo

Ohne Cookie gilt die erste Person aus `/vorschau/personen`; ein Cookie mit unbekannter Kennung
gilt als nicht angemeldet (401). Jede Person der Beispielfirma kommt mit ihrer Zugangskennung
`member:vorschau-<n>`. Der Cookie `anwaerter` (auch ueber `POST /vorschau/sicht-als` mit
`{"mitglied_id": "anwaerter"}`) zeigt eine neue Person mit der Kennung `member:vorschau-anwaerter`: Sie
hat sich noch nicht gemeldet, sieht nichts und kann sich melden; danach ordnet die Geschaeftsfuehrung sie
ein, und derselbe Cookie zeigt sie als Mitglied. Ole, der in der Beispielfirma schon wartet, laesst sich
ueber `POST /vorschau/sicht-als` mit seiner Kennung aus `/v1/anwaerter` waehlen; derselbe Wert zeigt ihn
auch nach der Einordnung.

Ohne `--abo` bewerten, fuehren, planen und antworten die Beispiel-Umsetzungen (kein Modell, kein Netz).
Mit `--abo` kommen `AboPruefer`, `AboFuehrer`, `AboPlaner` und `AboAuskunft` ueber einen Anschluss aus der
Umgebung (`PORTFOLIO_ABO_URL`, `PORTFOLIO_ABO_SCHLUESSEL`, freiwillig `PORTFOLIO_ABO_MODELL`); reicht
sie nicht, bricht der Start mit einem Satz ab, der nur die Namen der fehlenden Variablen nennt. Mit
`--abo` laufen Gespraechsschritt, Prueflauf und Plan in einem eigenen Faden, nicht in der Anfrage; die
Auskunft antwortet immer in der Anfrage.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from spaces.portfolio.abo import anschluss_aus_umgebung
from spaces.portfolio.abo_pruefer import AboPruefer
from spaces.portfolio.auskunft import AboAuskunft, Auskunft, BeispielAuskunft
from spaces.portfolio.beispiel import ORG, BeispielPruefer, beispielfirma
from spaces.portfolio.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.portfolio.gespraech import AboFuehrer, BeispielFuehrer, Fuehrer
from spaces.portfolio.plan import AboPlaner, BeispielPlaner, Planer
from spaces.portfolio.pruefung import Pruefer

HOST = "127.0.0.1"
PORT = 8184
COOKIE = "portfolio_sicht_als"

PERSON_UNBEKANNT = "Diese Person gibt es hier nicht."
ANWAERTER = "anwaerter"  # Wert des Cookies fuer die Sicht als neue Person
ANWAERTER_KENNUNG = "member:vorschau-anwaerter"
ANWAERTER_NAME = "Neue Person"
ABO_VARIABLEN = ("PORTFOLIO_ABO_URL", "PORTFOLIO_ABO_SCHLUESSEL")
ABO_FEHLT_SATZ = "Mit --abo startet die Vorschau nur mit vollständiger Umgebung, es fehlt: {namen}."


class SichtAls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mitglied_id: str


def _jetzt() -> datetime:
    return datetime.now(timezone.utc)


def im_faden(lauf: Callable[[], None]) -> None:
    """`starten` fuer `--abo`: der Lauf geht in einen eigenen Daemon-Faden, nicht in die Anfrage.

    Ein Modell braucht fuer einen Schritt des Gespraechs, einen Prueflauf oder einen Plan bis zu
    Minuten; so wartet die Anfrage nicht darauf, und die Seite fragt den Stand nach.
    """
    threading.Thread(target=lauf, daemon=True).start()


def vorschau_app(jetzt: datetime | None = None, pruefer: Pruefer | None = None,
                 fuehrer: Fuehrer | None = None, planer: Planer | None = None,
                 starten: Callable[[Callable[[], None]], None] | None = None,
                 auskunft: Auskunft | None = None) -> FastAPI:
    """Ein frischer Dienst auf einer frischen Beispielfirma, dazu die zwei Wege der Vorschau.

    Bewertet wird mit dem `BeispielPruefer` (Tests geben einen anderen als `pruefer`), durchs
    Gespraech fuehrt der `BeispielFuehrer` (oder `fuehrer`), den Plan nach einer Annahme schlaegt
    der `BeispielPlaner` vor (oder `planer`), Fragen beantwortet die `BeispielAuskunft` (oder `auskunft`,
    mit `--abo` die `AboAuskunft`; sie laeuft immer in der Anfrage). Ohne `starten` laeuft das alles in der
    Anfrage selbst (Vorgabe des Dienstes), mit `--abo` in einem eigenen Faden (`im_faden`). Mit `jetzt` steht
    die Uhr des Dienstes auf diesem Zeitpunkt (fuer Tests); ohne laeuft sie mit.
    """
    speicher = beispielfirma(jetzt or _jetzt())
    uhr = (lambda: jetzt) if jetzt is not None else _jetzt
    # Die Anwaerter der Beispielfirma (Ole): Kennung im Umschalter -> Zugangskennung, auch nach der Einordnung.
    wartend = {a.id: a.kennung for a in speicher.anwaerter(ORG)}

    def personen() -> list[dict]:
        abteilung = {a.id: a.name for a in speicher.abteilungen(ORG)}
        liste = [{"id": m.id, "name": m.name, "stufe": m.stufe, "abteilung": abteilung.get(m.abteilung_id, "?")}
                 for m in speicher.mitglieder(ORG)]
        return sorted(liste, key=lambda p: (p["abteilung"], p["name"]))

    def wer(request: Request) -> Angemeldet:
        wahl = request.cookies.get(COOKIE)
        if wahl == ANWAERTER or wahl in wartend:  # bis zur Einordnung ohne Mitglied
            kennung = ANWAERTER_KENNUNG if wahl == ANWAERTER else wartend[wahl]
            return Angemeldet(ORG, speicher.mitglied_zu_kennung(ORG, kennung), kennung)
        mitglied = speicher.mitglied(ORG, wahl if wahl is not None else personen()[0]["id"])
        if mitglied is None or mitglied.zugang_kennung is None:
            raise NichtAngemeldet()
        return Angemeldet(ORG, mitglied, mitglied.zugang_kennung)

    mehr = {"starten": starten} if starten is not None else {}
    app = app_bauen(speicher, wer, uhr=uhr, pruefer=pruefer or BeispielPruefer(),
                    fuehrer=fuehrer or BeispielFuehrer(), planer=planer or BeispielPlaner(),
                    auskunft=auskunft or BeispielAuskunft(), **mehr)

    @app.get("/vorschau/personen")
    def personen_lesen():
        return personen()

    @app.post("/vorschau/sicht-als")
    def sicht_als(rumpf: SichtAls):
        if rumpf.mitglied_id == ANWAERTER:
            antwort = JSONResponse({"id": ANWAERTER, "name": ANWAERTER_NAME})
        elif rumpf.mitglied_id in wartend:
            kennung = wartend[rumpf.mitglied_id]
            eingeordnet = speicher.mitglied_zu_kennung(ORG, kennung)
            name = eingeordnet.name if eingeordnet is not None else next(
                (a.name for a in speicher.anwaerter(ORG) if a.kennung == kennung), None)
            if name is None:  # abgelehnt: die Kennung gehoert niemandem mehr
                return JSONResponse(status_code=404, content={"fehler": PERSON_UNBEKANNT})
            antwort = JSONResponse({"id": rumpf.mitglied_id, "name": name})
        else:
            mitglied = speicher.mitglied(ORG, rumpf.mitglied_id)
            if mitglied is None:
                return JSONResponse(status_code=404, content={"fehler": PERSON_UNBEKANNT})
            antwort = JSONResponse({"id": mitglied.id, "name": mitglied.name})
        antwort.set_cookie(COOKIE, rumpf.mitglied_id, path="/", httponly=True, samesite="lax")
        return antwort

    return app


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Portfolio mit der Beispielfirma, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--abo", action="store_true",
                        help="Pruefer, Fuehrer, Planer und Auskunft ueber das Abo "
                             "(PORTFOLIO_ABO_URL, PORTFOLIO_ABO_SCHLUESSEL)")
    return parser


def abo_fehlt(umgebung: Mapping[str, str]) -> tuple[str, ...]:
    """Die Namen der Variablen, die fuer `--abo` fehlen oder nicht taugen; nie ihre Werte.

    Eine Adresse, die nicht `http://127.0.0.1:<port>` ist, taugt nicht (wie in `anschluss_aus_umgebung`).
    """
    fehlt = tuple(name for name in ABO_VARIABLEN if not (umgebung.get(name) or "").strip())
    if not fehlt and anschluss_aus_umgebung(umgebung) is None:
        return (ABO_VARIABLEN[0],)
    return fehlt


def abo_teile(umgebung: Mapping[str, str]) -> dict | None:
    """Pruefer, Fuehrer, Planer und Auskunft ueber einen Anschluss aus `umgebung`, dazu `starten` im eigenen
    Faden (die Laeufe dauern mit einem Modell lange); oder None, wenn die Umgebung nicht reicht."""
    anschluss = anschluss_aus_umgebung(umgebung)
    if anschluss is None:
        return None
    return {"pruefer": AboPruefer(anschluss), "fuehrer": AboFuehrer(anschluss), "planer": AboPlaner(anschluss),
            "auskunft": AboAuskunft(anschluss), "starten": im_faden}


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    wahl = parser_bauen().parse_args(argv)
    teile: dict = {}
    if wahl.abo:
        abo = abo_teile(os.environ)
        if abo is None:
            print(ABO_FEHLT_SATZ.format(namen=", ".join(abo_fehlt(os.environ))), file=sys.stderr, flush=True)
            raise SystemExit(2)
        teile = abo
    print(f"vorschau auf {HOST}:{wahl.port}" + (" mit dem Abo" if wahl.abo else ""), flush=True)
    uvicorn.run(vorschau_app(**teile), host=HOST, port=wahl.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()

"""Die Abrechnung mit erfundenen Daten: zum Ansehen und fuer die Abnahme.

Keine Anmeldung. Ohne `--dsn-datei` kommen die Daten aus `beispiel`, liegen im Gedaechtnis und
sind nach dem Ende weg. Gestartet zeigt die Vorschau die Beispieldaten mit allem, was es gibt:
auch ein zurueckgezogenes, ein nach Ablauf angenommenes Angebot und eine kommende Fassung, die
eine vertippte ersetzt hat (`ersetzte_fassung`; die Tests der Seiten nehmen sie ohne diese).
Mit `--dsn-datei` liegen sie in Postgres und ueberleben einen Neustart:
Die Datei nennt die Verbindung (eine Zeile; ein Zeilenende, auch CRLF, zaehlt nicht), und zwar
nur zum eigenen Rechner, geprueft wie in den Tests (`pg.lokal_pruefen`), bevor irgendetwas
verbunden wird. Das Schema muss eingespielt sein. Hat die Organisation der Beispieldaten noch
nichts, fuellt die Vorschau sie einmal; ein spaeterer Start fuellt nichts. Brach das Fuellen
mittendrin ab, startet sie nicht und sagt das, statt mit halben Daten zu laufen oder ein zweites
Mal zu fuellen. Verbindung und Passwort stehen in keiner Ausgabe; der Pool wird beim Beenden
geschlossen.

Wer fragt, steht im Cookie `sicht` (`mensch` oder `agent`, ohne Cookie `mensch`); umgeschaltet
wird ueber `/sicht/mensch` und `/sicht/agent`, mit `?weiter=` zurueck auf dasselbe Angebot
oder die Pflegeseite.
Diese Wege gibt es nur hier, nie im Dienst.
Bindet nur 127.0.0.1. Die Datei steht bei den Tests und kommt damit nicht ins Abbild.

    python -m spaces.abrechnung.tests.vorschau [--port 8174] [--dsn-datei <pfad>]
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from psycopg_pool import ConnectionPool, PoolTimeout

from spaces.abrechnung.auftraege import Auftraege
from spaces.abrechnung.beispiel import AGENT, MENSCH, ORG, beispiel, fuellen
from spaces.abrechnung.dienst import Angemeldet, NichtAngemeldet, app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.quellen import Quellen
from spaces.abrechnung.speicher import Gestoert, NichtGefunden, Speicher
from spaces.abrechnung.tests.pg import TEST_DSN_NAME, Dsn, NichtLokal, lokal_pruefen

HOST = "127.0.0.1"
PORT = 8174
COOKIE = "sicht"
DSN_DATEI = "--dsn-datei"
VERBINDEN_SEKUNDEN = 10.0       # so lange wartet der Start auf die erste Verbindung
AUSSTELLER = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "",
                        "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.")
SICHTEN = {"mensch": Angemeldet(ORG, MENSCH), "agent": Angemeldet(ORG, AGENT)}
_ZURUECK = re.compile(r"/angebot(\?id=[0-9a-f]{32})?|/pflege")    # nur dorthin fuehrt der Umschalter zurueck


class Unvollstaendig(RuntimeError):
    """Die Beispieldaten im Speicher sind nur zum Teil da: Das Fuellen brach mittendrin ab."""


def _jetzt() -> datetime:
    return datetime.now(timezone.utc)


def _wer(request: Request) -> Angemeldet:
    """Die Sicht aus dem Cookie; ohne Cookie Mensch, ein anderer Wert ist nicht angemeldet."""
    wer = SICHTEN.get(request.cookies.get(COOKIE, "mensch"))
    if wer is None:
        raise NichtAngemeldet()
    return wer


def beispieldaten_sichern(speicher: Speicher, jetzt: datetime, ersetzte_fassung: bool = False) -> None:
    """Fuellt die Organisation der Beispieldaten, wenn sie noch nichts hat, sonst nichts.

    Jeder Schritt des Fuellens schreibt einen Eintrag in den Verlauf; ohne Eintrag ist sie leer.
    Der letzte Schritt ist der Entwurf des Agenten. Angebote lassen sich nicht loeschen, darum
    gibt es ihn nach einem vollstaendigen Fuellen fuer immer; fehlt er, brach das Fuellen ab."""
    if not speicher.verlauf(ORG, 1):
        fuellen(speicher, jetzt, ersetzte_fassung)
    elif not any(a.angelegt_von == AGENT for a in speicher.angebote(ORG)):
        raise Unvollstaendig(
            "Die Beispieldaten in der Datenbank sind unvollständig: Das Füllen brach beim letzten Start "
            "mittendrin ab. Die Vorschau füllt nicht ein zweites Mal; bitte eine frische Datenbank nehmen.")


def vorschau_app(jetzt: datetime | None = None, speicher: Speicher | None = None,
                 ersetzte_fassung: bool = False, quellen: Quellen | None = None,
                 auftraege: Auftraege | None = None) -> FastAPI:
    """Mit `jetzt` stehen Daten und Uhr fest auf diesem Zeitpunkt, ohne gilt die echte Zeit. Ohne
    `speicher` ein frischer Speicher im Gedaechtnis mit den Beispieldaten; mit `speicher` dieser,
    leer einmal gefuellt (`beispieldaten_sichern`). `ersetzte_fassung` wie bei `beispiel.fuellen`.
    `quellen` gehen an `app_bauen` (die Tests geben Attrappen hinein); ohne sind pm-claw und Sales
    nicht eingerichtet. `auftraege` ebenso (die Tests geben eine Attrappe hinein); ohne ist die Weitergabe an
    Auftraege nicht eingerichtet."""
    uhr = _jetzt if jetzt is None else (lambda: jetzt)
    if speicher is None:
        speicher = beispiel(uhr(), ersetzte_fassung)
    else:
        beispieldaten_sichern(speicher, uhr(), ersetzte_fassung)
    app = app_bauen(speicher, _wer, AUSSTELLER, uhr, quellen=quellen, auftraege=auftraege, heim=ORG)

    @app.get("/sicht")
    def sicht(request: Request) -> dict[str, str]:
        return {"sicht": _wer(request).urheber.art}

    @app.get("/sicht/{art}")
    def sicht_setzen(art: str, request: Request) -> RedirectResponse:
        """Fuehrt nach `?weiter=` zurueck, aber nur auf die Angebots- oder die Pflegeseite; alles andere auf `/`."""
        if art not in SICHTEN:
            raise NichtGefunden("Diese Sicht gibt es nicht.")
        ziel = request.query_params.get("weiter", "")
        weiter = RedirectResponse(ziel if _ZURUECK.fullmatch(ziel) else "/", status_code=303)
        weiter.set_cookie(COOKIE, art, path="/", httponly=True, samesite="lax")
        return weiter

    return app


def dsn_lesen(pfad: str) -> Dsn:
    """Die Verbindung aus der Datei, nur zum eigenen Rechner. Sonst `ValueError`; die Meldung nennt
    `--dsn-datei`, nie Pfad, Inhalt oder Passwort."""
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise ValueError(f"{DSN_DATEI}: Die Datei fehlt oder ist nicht lesbar.") from None
    if not wert:
        raise ValueError(f"{DSN_DATEI}: Die Datei ist leer.")
    try:
        return lokal_pruefen(wert)
    except NichtLokal as fehler:
        # Dieselbe Pruefung wie in den Tests; ihre festen Saetze nennen dort die Testvariable.
        raise ValueError(str(fehler).replace(TEST_DSN_NAME, DSN_DATEI)) from None


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Abrechnung mit erfundenen Daten, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument(DSN_DATEI, dest="dsn_datei", default=None, metavar="PFAD",
                        help="Datei mit der Verbindung zu einem Postgres am eigenen Rechner; "
                             "ohne liegen die Daten nur im Gedaechtnis")
    return parser


def _abbruch(text: str) -> int:
    sys.stderr.write(f"vorschau: Start abgebrochen: {text}\n")
    sys.stderr.flush()
    return 2


@contextmanager
def _pool_schweigt() -> Iterator[None]:
    """Der Pool meldet jeden Verbindungsfehler mit dem Text von libpq (Rechner, Port, Nutzer); in der
    Vorschau bleibt der ungesagt. Danach ist das Log wie vorher."""
    log = logging.getLogger("psycopg.pool")
    stumm, weitergeben = logging.NullHandler(), log.propagate
    log.addHandler(stumm)
    log.propagate = False
    try:
        yield
    finally:
        log.removeHandler(stumm)
        log.propagate = weitergeben


def _mit_datenbank(pool: ConnectionPool, port: int) -> int:
    import uvicorn

    try:
        pool.open(wait=True, timeout=VERBINDEN_SEKUNDEN)
    except PoolTimeout:
        return _abbruch(f"Keine Verbindung zur Datenbank aus {DSN_DATEI}.")
    try:
        app = vorschau_app(speicher=PgSpeicher(pool), ersetzte_fassung=True)
    except Unvollstaendig as fehler:
        return _abbruch(str(fehler))
    except Gestoert:
        return _abbruch(f"Die Datenbank aus {DSN_DATEI} antwortet nicht wie erwartet (Schema eingespielt?).")
    print(f"vorschau http://{HOST}:{port}/ (Daten in der Datenbank)", flush=True)
    uvicorn.run(app, host=HOST, port=port, access_log=False, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Startet die Vorschau; 2, wenn sie mit `--dsn-datei` nicht starten kann (eine Zeile auf stderr).
    Den Pool schliesst sie beim Beenden in jedem Fall."""
    import uvicorn

    wahl = parser_bauen().parse_args(argv)
    if wahl.dsn_datei is None:
        app = vorschau_app(ersetzte_fassung=True)
        print(f"vorschau http://{HOST}:{wahl.port}/", flush=True)
        uvicorn.run(app, host=HOST, port=wahl.port, access_log=False, log_level="warning")
        return 0

    try:
        dsn = dsn_lesen(wahl.dsn_datei)
    except ValueError as fehler:
        return _abbruch(str(fehler))
    with _pool_schweigt():
        pool = ConnectionPool(dsn, min_size=1, max_size=4, open=False)
        try:
            return _mit_datenbank(pool, wahl.port)
        finally:
            pool.close()


if __name__ == "__main__":
    sys.exit(main())

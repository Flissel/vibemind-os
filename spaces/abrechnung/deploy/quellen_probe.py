"""Probe der Lesewege: Antworten pm-claw (ueber pm-mcp) und Sales der Abrechnung?

Die Probe liest nur, mit den Zugaengen, die auch der Dienst baut:

- pm-claw: das Werkzeug `digest` (ohne Argumente) ueber `PmLeser`, mit Adresse und Token aus den
  Einstellungen. Ist `ABRECHNUNG_PM_URL` leer, ist pm-claw fuer die Abrechnung nicht eingerichtet,
  und die Probe fragt nicht.
- Sales: beide Lesefunktionen (`lead_fuer_abrechnung`, `mails_fuer_abrechnung`) ueber `SalesLeser`,
  je mit einer zufaelligen Kennung (`uuid.uuid4()`). Ob es dazu einen Kontakt gibt, ist egal; es
  zaehlt, dass Funktion, Schema und Recht da sind und die Datenbank antwortet.

Aufruf (im Abbild des Dienstes, liest dieselben Einstellungen wie der Dienst):
    python -m spaces.abrechnung.deploy.quellen_probe

Ausgabe: je Pruefung genau eine Zeile aus `ZEILEN`, nie ein Wert, ein Token, eine Adresse oder ein
Text der Datenbank. Rueckgabe 0: alles ok; 3: nichts gescheitert, aber pm-claw nicht eingerichtet;
1: etwas gescheitert; 2: die Einstellungen stimmen nicht (eine Zeile auf stderr, wie der Dienst).
"""
from __future__ import annotations

import logging
import os
import sys
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import TextIO

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

from spaces.abrechnung.dienst import ZEITGRENZEN
from spaces.abrechnung.einstellungen import Einstellungen
from spaces.abrechnung.pm_leser import PmLeser
from spaces.abrechnung.quellen import MAILS_TAGE, PmZugang, SalesZugang
from spaces.abrechnung.sales_leser import SalesLeser

PM = "pm-claw digest"
PM_AUS = "pm-claw nicht eingerichtet"
KONTAKT = "sales kontakt lesen"
MAILS = "sales mails lesen"
# Jede Zeile, die die Probe ausgeben kann, als (Wort, Name).
ZEILEN = frozenset({("ok", PM), ("FEHLER", PM), ("AUS", PM_AUS), ("ok", KONTAKT), ("FEHLER", KONTAKT),
                    ("ok", MAILS), ("FEHLER", MAILS)})
# Logger, die sonst Adresse, Benutzer oder Texte der Datenbank schrieben (wie dienst.FREMDE_LOGGER),
# dazu die Warnung des pm-Lesers: Fuer die Dauer der Probe geht von ihnen nichts auf die Ausgabe.
_STUMM = ("httpx", "httpcore", "psycopg", "psycopg.pool", "abrechnung.pm_leser")


def _pm(pm: PmZugang) -> bool:
    """`digest` antwortet mit einem Ueberblick (eine Liste `projekte`); eine Antwort `{"fehler": ...}`,
    etwa vom Rollentor, ist keiner."""
    antwort = pm.werkzeug("digest", {})
    return isinstance(antwort, dict) and "fehler" not in antwort and isinstance(antwort.get("projekte"), list)


def _kontakt(sales: SalesZugang) -> bool:
    kontakt = sales.kontakt(uuid.uuid4())
    return kontakt is None or isinstance(kontakt, dict)


def _mails(sales: SalesZugang) -> bool:
    return isinstance(sales.mails(uuid.uuid4(), MAILS_TAGE), list)


def _wort(pruefen: Callable[[], bool]) -> str:
    """`ok` oder `FEHLER`. Eine Ausnahme ist ein FEHLER; ihr Text bleibt hier, er kann Adresse oder
    Datenbanktext tragen."""
    try:
        return "ok" if pruefen() else "FEHLER"
    except Exception:  # noqa: BLE001 - die Probe meldet nur, dass es scheiterte
        return "FEHLER"


def probe(pm: PmZugang | None, sales: SalesZugang | None) -> list[tuple[str, str]]:
    """Liefert je Pruefung (Wort, Name). `sales` None heisst: keine Verbindung zur Datenbank, beide
    Sales-Pruefungen sind gescheitert."""
    ergebnis = [("AUS", PM_AUS) if pm is None else (_wort(lambda: _pm(pm)), PM)]
    for name, pruefen in ((KONTAKT, _kontakt), (MAILS, _mails)):
        ergebnis.append(("FEHLER" if sales is None else _wort(lambda: pruefen(sales)), name))
    return ergebnis


def ausgeben(ergebnis: list[tuple[str, str]], aus: TextIO) -> int:
    """Schreibt je Pruefung eine Zeile und gibt den Rueckgabewert: 0 alles ok, 3 nur pm-claw aus,
    1 etwas gescheitert (auch: keine Pruefung)."""
    for wort, name in ergebnis:
        aus.write(f"{wort} {name}\n")
    worte = {wort for wort, _ in ergebnis}
    if not ergebnis or worte - {"ok", "AUS"}:
        return 1
    return 3 if "AUS" in worte else 0


@contextmanager
def _logs_stumm() -> Iterator[None]:
    vorher = []
    for name in _STUMM:
        log = logging.getLogger(name)
        stumm = logging.NullHandler()
        vorher.append((log, stumm, log.propagate))
        log.addHandler(stumm)
        log.propagate = False
    try:
        yield
    finally:
        for log, stumm, propagate in vorher:
            log.removeHandler(stumm)
            log.propagate = propagate


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    try:
        e = Einstellungen.aus_umgebung(env)
    except ValueError as fehler:     # die Meldung nennt nur den Namen der Einstellung
        sys.stderr.write(f"abrechnung: Probe abgebrochen: {fehler}\n")
        sys.stderr.flush()
        return 2
    with _logs_stumm():
        pm = PmLeser(e.pm_url, e.pm_token) if e.pm_url is not None and e.pm_token is not None else None
        pool = ConnectionPool(e.dsn, min_size=1, max_size=1, open=False, kwargs={"options": ZEITGRENZEN})
        try:
            try:
                pool.open(wait=True, timeout=10)
                sales: SalesLeser | None = SalesLeser(pool, e.sales_schema)
            except (PoolTimeout, psycopg.Error):
                sales = None             # ohne Verbindung scheitern beide Sales-Pruefungen
            ergebnis = probe(pm, sales)
        finally:
            pool.close(timeout=5)
            if pm is not None:
                pm.schliessen()
    return ausgeben(ergebnis, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())

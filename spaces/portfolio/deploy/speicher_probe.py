"""Probe des Speichers gegen die echte Datenbank: laeuft das SQL von PgSpeicher dort, und sperrt die Datenbank, was
sie sperren soll?

Muster: spaces/abrechnung/deploy/speicher_probe.py. Eine Probe mit Wegwerf-Daten geht hier nicht: Die Datenbank
sperrt das Loeschen in jeder Tabelle des Schemas `portfolio`, also bliebe jede Probe-Zeile fuer immer stehen. Darum
schreibt diese Probe nichts:

- Jede lesende Methode des Speichers laeuft einmal fuer die Organisation des Dienstes. Wo eine Methode eine
  Kennung braucht, nimmt sie eine vorhandene, sonst eine, die es nicht gibt (dann ist "nichts" richtig).
- In einer Transaktion, die immer zurueckgerollt wird, versucht sie an jeder Tabelle, an die nur angehaengt wird
  (`NUR_ANHAENGEN`, wie die Trigger `nur_anhaengen` in db/001_portfolio.sql), einen vorhandenen Eintrag der
  Organisation zu aendern und zu loeschen und die Tabelle zu leeren. "Bestanden" heisst: Die Datenbank hat
  abgelehnt (fehlendes Recht der Rolle oder Sperre durch einen Trigger). Gibt es noch keinen Eintrag, an dem sich
  das Aendern pruefen liesse, sagt die Probe das als eigenes Ergebnis (`nicht pruefbar: ...`) und meldet es nicht
  als bestanden; das Leeren braucht keinen.

Die Isolation prueft sie nicht: Jeder schreibende Aufruf von PgSpeicher stellt READ COMMITTED selbst ein.

Aufruf (im Abbild des Dienstes, liest PORTFOLIO_DSN_FILE und VIBEMIND_ZUGANG_ORGANISATION):
    python -m spaces.portfolio.deploy.speicher_probe

Ausgabe je Schritt `ok <schritt>`, `OFFEN <schritt>` (nicht pruefbar) oder `FEHLER <schritt>`; bei einer Ausnahme
nur Schritt und Art der Ausnahme, nie ein Wert, die DSN oder ein Text der Datenbank. Rueckgabe 0: alles bestanden;
3: nichts gescheitert, aber etwas nicht pruefbar; 1: etwas gescheitert; 2: eine Einstellung fehlt.
"""
from __future__ import annotations

import logging
import os
import sys
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, LiteralString, TextIO

import psycopg
from psycopg import errors
from psycopg_pool import ConnectionPool, PoolTimeout

from spaces.portfolio.dienst import ZEITGRENZEN
from spaces.portfolio.einstellungen import dsn_lesen, organisation_lesen
from spaces.portfolio.lauf import LAEUFE
from spaces.portfolio.pg_speicher import PgSpeicher

NICHT_PRUEFBAR = "nicht pruefbar: "
_ABGELEHNT = (errors.InsufficientPrivilege, errors.RaiseException)

# Je Tabelle, an die nur angehaengt wird: die Zeile der Organisation, an der geprueft wird, dann Aendern und
# Loeschen genau dieser Zeile. Feste Texte mit Platzhaltern; die Organisation steht immer mit darin. Die
# Nachrichten eines Gespraechs tragen keine Organisation, sie gehoeren ihr ueber ihr Gespraech.
_IN_ORG = "gespraech_id in (select id from portfolio.gespraech where org = %s)"
NUR_ANHAENGEN: tuple[tuple[str, LiteralString, LiteralString, LiteralString], ...] = (
    ("verlauf",
     "select folge from portfolio.verlauf where org = %s order by folge desc limit 1",
     "update portfolio.verlauf set neu = neu where org = %s and folge = %s",
     "delete from portfolio.verlauf where org = %s and folge = %s"),
    ("org_verlauf",
     "select folge from portfolio.org_verlauf where org = %s order by folge desc limit 1",
     "update portfolio.org_verlauf set neu = neu where org = %s and folge = %s",
     "delete from portfolio.org_verlauf where org = %s and folge = %s"),
    ("zugriff",
     "select folge from portfolio.zugriff where org = %s order by folge desc limit 1",
     "update portfolio.zugriff set weg = weg where org = %s and folge = %s",
     "delete from portfolio.zugriff where org = %s and folge = %s"),
    ("entscheidung",
     "select id from portfolio.entscheidung where org = %s order by folge desc limit 1",
     "update portfolio.entscheidung set begruendung = begruendung where org = %s and id = %s",
     "delete from portfolio.entscheidung where org = %s and id = %s"),
    ("bewertung",
     "select id from portfolio.bewertung where org = %s order by folge desc limit 1",
     "update portfolio.bewertung set prozent = prozent where org = %s and id = %s",
     "delete from portfolio.bewertung where org = %s and id = %s"),
    ("gespraech_nachricht",
     "select gespraech_id || ':' || platz from portfolio.gespraech_nachricht where " + _IN_ORG
     + " order by gespraech_id, platz limit 1",
     "update portfolio.gespraech_nachricht set text = text where " + _IN_ORG
     + " and gespraech_id || ':' || platz = %s",
     "delete from portfolio.gespraech_nachricht where " + _IN_ORG + " and gespraech_id || ':' || platz = %s"),
)


def _lesen(speicher: PgSpeicher, org: str) -> list[tuple[str, Callable[[], bool]]]:
    """Jede lesende Methode des Speichers, je ein Schritt `<methode> lesen`. Methoden mit einer Kennung bekommen die
    erste vorhandene und muessen dasselbe liefern wie die Liste; ohne eine bekommen sie eine, die es nicht gibt."""
    fremd = uuid.uuid4().hex

    def erstes(liste: list[Any]) -> Any:
        return liste[0] if liste else None

    def projekt_id() -> str:
        p = erstes(speicher.projekte(org))
        return fremd if p is None else p.id

    def einzeln(liste: list[Any], holen: Callable[[str], Any]) -> bool:
        if liste:
            return bool(holen(liste[0].id) == liste[0])
        return holen(fremd) is None

    def liste(wert: object) -> bool:
        return isinstance(wert, list)

    def alle_projekte(methode: Callable[[str, str], Any]) -> list[Any]:
        return [x for p in speicher.projekte(org) for x in methode(org, p.id)]

    def projekte_der_abteilung() -> bool:
        a = erstes(speicher.abteilungen(org))
        if a is None:
            return speicher.projekte_der_abteilung(org, fremd) == []
        return liste(speicher.projekte_der_abteilung(org, a.id))

    def einreichung() -> bool:
        pid = projekt_id()
        e = speicher.einreichung(org, pid)
        return e is None or e.projekt_id == pid

    def pruefauftrag() -> bool:
        pid = projekt_id()
        a = speicher.pruefauftrag(org, pid)
        return a is None or a.projekt_id == pid

    def gespraeche() -> list[Any]:
        ids = [m.id for m in speicher.mitglieder(org)] or [fremd]
        return [g for i in ids for g in speicher.gespraeche_von(org, i)]

    def mitglied_zu_kennung() -> bool:
        m = next((m for m in speicher.mitglieder(org) if m.zugang_kennung), None)
        if m is None:
            return speicher.mitglied_zu_kennung(org, f"member:{fremd}") is None
        return speicher.mitglied_zu_kennung(org, m.zugang_kennung) == m

    jetzt = datetime.now(timezone.utc)
    return [
        ("abteilungen lesen", lambda: liste(speicher.abteilungen(org))),
        ("mitglieder lesen", lambda: liste(speicher.mitglieder(org))),
        ("mitglied lesen", lambda: einzeln(speicher.mitglieder(org), lambda i: speicher.mitglied(org, i))),
        ("projekte lesen", lambda: liste(speicher.projekte(org))),
        ("projekt lesen", lambda: einzeln(speicher.projekte(org), lambda i: speicher.projekt(org, i))),
        ("projekte_der_abteilung lesen", projekte_der_abteilung),
        ("anteile lesen", lambda: liste(speicher.anteile(org, projekt_id()))),
        ("anteil lesen", lambda: einzeln(alle_projekte(speicher.anteile), lambda i: speicher.anteil(org, i))),
        ("pakete lesen", lambda: liste(speicher.pakete(org, projekt_id()))),
        ("paket lesen", lambda: einzeln(alle_projekte(speicher.pakete), lambda i: speicher.paket(org, i))),
        ("verlauf lesen", lambda: liste(speicher.verlauf(org, projekt_id()))),
        ("einreichung lesen", einreichung),
        ("belege lesen", lambda: liste(speicher.belege(org, projekt_id()))),
        ("beleg lesen", lambda: einzeln(alle_projekte(speicher.belege), lambda i: speicher.beleg(org, i))),
        ("bewertungen lesen", lambda: liste(speicher.bewertungen(org, projekt_id()))),
        ("pruefauftrag lesen", pruefauftrag),
        ("entscheidungen lesen", lambda: liste(speicher.entscheidungen(org, projekt_id()))),
        ("vorgezogen lesen", lambda: liste(speicher.vorgezogen(org))),
        ("kapazitaeten lesen", lambda: liste(speicher.kapazitaeten(org))),
        ("ziele lesen", lambda: liste(speicher.ziele(org))),
        ("schwelle lesen", lambda: 0 <= speicher.schwelle(org) <= 100),
        ("lauf_stand lesen", lambda: all(speicher.lauf_stand(org, lauf, jetzt) >= 0  # type: ignore[arg-type]
                                         for lauf in LAEUFE)),
        ("gespraeche_von lesen", lambda: liste(gespraeche())),
        ("gespraech lesen", lambda: einzeln(gespraeche(), lambda i: speicher.gespraech(org, i))),
        ("plaene lesen", lambda: liste(speicher.plaene(org, projekt_id()))),
        ("plan lesen", lambda: einzeln(alle_projekte(speicher.plaene), lambda i: speicher.plan(org, i))),
        ("zugriffe lesen", lambda: liste(speicher.zugriffe(org, 1))),
        ("org_verlauf lesen", lambda: liste(speicher.org_verlauf(org, 1))),
        ("mitglied_zu_kennung lesen", mitglied_zu_kennung),
        ("anwaerter lesen", lambda: liste(speicher.anwaerter(org))),
        ("eingerichtet lesen", lambda: isinstance(speicher.eingerichtet(org), bool)),  # auch vor verwalten.py
    ]


def _abgelehnt(conn: psycopg.Connection, satz: LiteralString, werte: tuple[object, ...]) -> bool:
    """Ob die Datenbank die Anweisung ablehnt. Ein Sicherungspunkt haelt die Transaktion danach benutzbar; jede
    andere Ausnahme geht weiter (sie ist keine Ablehnung)."""
    try:
        with conn.transaction():
            conn.execute(satz, werte)
    except _ABGELEHNT:
        return True
    return False


def _sperren(pool: ConnectionPool, org: str) -> list[tuple[str, bool]]:
    ergebnis: list[tuple[str, bool]] = []
    with pool.connection() as conn:
        with conn.transaction(force_rollback=True):
            for tabelle, zeile, aendern, loeschen in NUR_ANHAENGEN:
                gefunden = conn.execute(zeile, (org,)).fetchone()
                if gefunden is None:
                    ergebnis.append((f"{NICHT_PRUEFBAR}{tabelle} aendern und loeschen (noch kein Eintrag)", False))
                    continue
                ergebnis.append((f"{tabelle} aendern gesperrt", _abgelehnt(conn, aendern, (org, gefunden[0]))))
                ergebnis.append((f"{tabelle} loeschen gesperrt", _abgelehnt(conn, loeschen, (org, gefunden[0]))))
            # Leeren sperrt ein Trigger je Anweisung: pruefbar auch ohne Zeile. Keine dieser Tabellen ist Ziel
            # eines Fremdschluessels, also scheitert das Leeren nur an Recht oder Trigger.
            for tabelle, *_ in NUR_ANHAENGEN:
                leeren: LiteralString = "truncate portfolio." + tabelle  # type: ignore[assignment]
                ergebnis.append((f"{tabelle} leeren gesperrt", _abgelehnt(conn, leeren, ())))
    return ergebnis


def probe(pool: ConnectionPool, org: str) -> list[tuple[str, bool]]:
    """Liefert je Schritt (Name, ok). Schreibt nichts und hinterlaesst nichts. Scheitert ein Schritt mit einer
    Ausnahme, nennt sein Name nur die Art der Ausnahme."""
    ergebnis: list[tuple[str, bool]] = []
    speicher = PgSpeicher(pool)
    for name, tun in _lesen(speicher, org):
        try:
            ergebnis.append((name, bool(tun())))
        except Exception as fehler:  # noqa: BLE001 - die Probe meldet nur die Art des Fehlers
            ergebnis.append((f"{name}: {type(fehler).__name__}", False))
    try:
        ergebnis += _sperren(pool, org)
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"sperren pruefen: {type(fehler).__name__}", False))
    return ergebnis


def ausgeben(ergebnis: list[tuple[str, bool]], aus: TextIO) -> int:
    """Schreibt je Schritt eine Zeile und gibt den Rueckgabewert: 0 alles ok, 3 nur nicht pruefbar offen, 1 etwas
    gescheitert (auch: kein Schritt)."""
    gescheitert = offen = 0
    for name, ok in ergebnis:
        if ok:
            wort = "ok"
        elif name.startswith(NICHT_PRUEFBAR):
            wort, offen = "OFFEN", offen + 1
        else:
            wort, gescheitert = "FEHLER", gescheitert + 1
        aus.write(f"{wort} {name}\n")
    if not ergebnis or gescheitert:
        return 1
    return 3 if offen else 0


@contextmanager
def _pool_log_stumm() -> Iterator[None]:
    """Der Pool schreibt Verbindungsfehler mit dem Text der Datenbank-Bibliothek ins Log (Rechner, Port, Benutzer).
    Fuer die Dauer der Probe geht davon nichts auf die Ausgabe."""
    log = logging.getLogger("psycopg.pool")
    stumm = logging.NullHandler()
    vorher = log.propagate
    log.addHandler(stumm)
    log.propagate = False
    try:
        yield
    finally:
        log.removeHandler(stumm)
        log.propagate = vorher


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    try:
        dsn = dsn_lesen(env)
        org = organisation_lesen(env)
    except ValueError as fehler:  # die Meldung nennt nur den Namen der Einstellung
        print(str(fehler), file=sys.stderr)
        return 2
    with _pool_log_stumm():
        pool = ConnectionPool(dsn, min_size=1, max_size=1, open=False, kwargs={"options": ZEITGRENZEN})
        try:
            try:
                pool.open(wait=True, timeout=10)
            except (PoolTimeout, psycopg.Error) as fehler:
                print(f"FEHLER Verbindung zur Datenbank: {type(fehler).__name__}")
                return 1
            ergebnis = probe(pool, org)
        finally:
            pool.close(timeout=5)
    return ausgeben(ergebnis, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())

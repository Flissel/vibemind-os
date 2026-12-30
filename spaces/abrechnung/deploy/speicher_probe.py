"""Probe des Speichers gegen die echte Datenbank: laeuft das SQL von PgSpeicher dort, und sperrt die
Datenbank, was sie sperren soll?

Eine Probe mit Wegwerf-Daten wie beim Zugangsdienst geht hier nicht: Die Datenbank sperrt das
Loeschen von Verlauf und Fassungen, also bliebe jede Probe-Zeile fuer immer stehen. Darum schreibt
diese Probe nichts:

- Jede lesende Methode des Speichers laeuft einmal fuer die Organisation des Dienstes; `organisationen`,
  die ueber alle Organisationen liest, laeuft ohne.
- Als Rolle des Dienstes fragt sie `show default_transaction_isolation`: Es soll `read committed`
  sein, die Vorgabe von Postgres, fuer die die schreibenden Wege des Speichers gebaut sind. Das
  Anlegen einer Fassung stellt READ COMMITTED selbst ein und gelingt auch sonst; die uebrigen
  schreibenden Wege uebernehmen die Vorgabe, und unter REPEATABLE READ oder SERIALIZABLE scheitern
  gleichzeitige Aenderungen dort oefter mit "Bitte noch einmal versuchen".
- Sie fragt, ob `db/002_projekt_und_vertrag.sql` eingespielt ist (`schema_002 eingespielt`). Fehlt
  002, meldet sie das als FEHLER und laesst die Versuche am Vertrag aus (die Tabelle gibt es nicht);
  die lesenden Methoden, die 002 brauchen, scheitern dann mit der Art ihres Fehlers.
- Ebenso fragt sie, ob `db/003_vertrag_weitergabe.sql` eingespielt ist (`schema_003 eingespielt`), und
  nur dann die Spaltenrechte der Rolle des Dienstes am Vertrag (`has_column_privilege`, gefragt fuer
  `abrechnung_dienst`, gleich mit welcher Rolle die Probe laeuft): Die drei Spalten der Weitergabe darf
  sie schreiben, `kunde_id` nicht.
- Zuletzt fragt sie, ob `db/004_aussteller_abbild.sql` eingespielt ist (`schema_004 eingespielt`). Fehlt
  004, meldet sie das als FEHLER; die Angebote lassen sich dann nicht lesen.
- In einer Transaktion, die immer zurueckgerollt wird, versucht sie, je einen vorhandenen Eintrag
  im Verlauf, eine vorhandene Fassung und einen vorhandenen Vertrag zu aendern und zu loeschen (am
  Vertrag zweimal aendern: den Namen und den Kunden), und
  Pakete, Paketzeilen, Vertraege und die beiden Tabellen, an die nur angehaengt wird (verworfene
  Fassungen, ausgeblendete Pakete), zu leeren. "Bestanden" heisst:
  Die Datenbank hat abgelehnt (fehlendes Recht der Rolle oder Sperre durch einen Trigger). Scheitert ein
  Versuch erst an einer Pruefung oder einem Fremdschluessel, hat die Sperre ihn durchgelassen: nicht
  bestanden. Gibt es
  noch keinen Eintrag, an dem sich das Aendern pruefen liesse, sagt die Probe das als eigenes
  Ergebnis (`nicht pruefbar: ...`) und meldet es nicht als bestanden; das Leeren braucht keinen.

Aufruf (im Abbild des Dienstes, liest ABRECHNUNG_DSN_FILE und VIBEMIND_ZUGANG_ORGANISATION):
    python -m spaces.abrechnung.deploy.speicher_probe

Ausgabe je Schritt `ok <schritt>`, `OFFEN <schritt>` (nicht pruefbar) oder `FEHLER <schritt>`; bei
einer Ausnahme nur Schritt und Art der Ausnahme, nie ein Wert, die DSN oder ein Text der Datenbank.
Rueckgabe 0: alles bestanden; 3: nichts gescheitert, aber etwas nicht pruefbar; 1: etwas gescheitert;
2: eine Einstellung fehlt.
"""
from __future__ import annotations

import logging
import os
import sys
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, TextIO

import psycopg
from psycopg import errors
from psycopg_pool import ConnectionPool, PoolTimeout

from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.zutritt import DIENST
from spaces.zugang.einlass import einstellungen_lesen

NICHT_PRUEFBAR = "nicht pruefbar: "
_ABGELEHNT = (errors.InsufficientPrivilege, errors.RaiseException)
_ZEITGRENZEN = "-c lock_timeout=5000 -c statement_timeout=15000"
_ISOLATION = "show default_transaction_isolation"
ISOLATION_NOETIG = "read committed"
# Ob 002 eingespielt ist: Es legt die Tabelle `vertrag` an. to_regclass gibt NULL statt eines Fehlers.
_SCHEMA_002 = "select to_regclass('abrechnung.vertrag') is not null"
SCHEMA_002 = "schema_002 eingespielt"
# Ob 003 eingespielt ist: Es legt am Vertrag die Spalte `weitergegeben_am` an. Ohne 002 ist to_regclass NULL,
# dann trifft die Abfrage keine Zeile und ergibt false, ohne Fehler.
_SCHEMA_003 = ("select exists (select 1 from pg_catalog.pg_attribute where attrelid = to_regclass('abrechnung.vertrag')"
               " and attname = 'weitergegeben_am' and not attisdropped)")
SCHEMA_003 = "schema_003 eingespielt"
# Ob 004 eingespielt ist: Es legt am Angebot die Spalte `aussteller_name` an.
_SCHEMA_004 = ("select exists (select 1 from pg_catalog.pg_attribute where attrelid = to_regclass('abrechnung.angebot')"
               " and attname = 'aussteller_name' and not attisdropped)")
SCHEMA_004 = "schema_004 eingespielt"
# Spaltenrechte der Rolle des Dienstes am Vertrag nach 003: je Spalte, ob sie sie schreiben darf. Gefragt wird
# immer fuer `abrechnung_dienst`, auch wenn die Probe als Verwalter laeuft.
_RECHT = "select has_column_privilege('abrechnung_dienst', 'abrechnung.vertrag', %s::text, 'UPDATE')"
_RECHTE_003 = (("weitergegeben_am", True), ("weitergabe_abgelehnt_am", True), ("weitergabe_abgelehnt_grund", True),
               ("kunde_id", False))

# Je Tabelle: die Zeile, an der geprueft wird, und die beiden Versuche. Feste Texte mit Platzhaltern.
_VERLAUF_ZEILE = "select folge from abrechnung.verlauf where org = %s order by folge desc limit 1"
_VERLAUF_AENDERN = "update abrechnung.verlauf set neu = neu where org = %s and folge = %s"
_VERLAUF_LOESCHEN = "delete from abrechnung.verlauf where org = %s and folge = %s"
_FASSUNG_ZEILE = "select id from abrechnung.fassung where org = %s order by gueltig_ab limit 1"
_FASSUNG_AENDERN = "update abrechnung.fassung set gueltig_ab = gueltig_ab where org = %s and id = %s"
_FASSUNG_LOESCHEN = "delete from abrechnung.fassung where org = %s and id = %s"
_VERTRAG_ZEILE = "select id from abrechnung.vertrag where org = %s order by folge limit 1"
# Ein echter Wertwechsel einer Spalte ausserhalb der Weitergabe: Ein wertgleiches UPDATE lehnte die Sperre aus
# 003 nur ueber ihren Zweig „aendert die Weitergabe nicht“ ab und pruefte die Sperre fremder Spalten nicht.
_VERTRAG_AENDERN = ("update abrechnung.vertrag set unterschrieben_von_name = unterschrieben_von_name || '.'"
                    " where org = %s and id = %s")
_VERTRAG_LOESCHEN = "delete from abrechnung.vertrag where org = %s and id = %s"
# Dazu ein Wechsel des Kunden, den 003 ebenso sperrt: Die Dienst-Rolle hat kein Recht an der Spalte, und der
# Trigger laesst nur die Weitergabe durch. Ohne Sperre scheitert er erst am Fremdschluessel (nicht bestanden).
_VERTRAG_KUNDE_AENDERN = ("update abrechnung.vertrag set kunde_id = gen_random_uuid()"
                          " where org = %s and id = %s")
# Je Tabelle: Name, Zeile, Aendern, Loeschen. Die Tabellen aus 002 nur, wenn 002 eingespielt ist.
_AENDERN = (("verlauf", _VERLAUF_ZEILE, _VERLAUF_AENDERN, _VERLAUF_LOESCHEN),
            ("fassung", _FASSUNG_ZEILE, _FASSUNG_AENDERN, _FASSUNG_LOESCHEN))
_AENDERN_002 = (("vertrag", _VERTRAG_ZEILE, _VERTRAG_AENDERN, _VERTRAG_LOESCHEN),)
# Weitere Versuche an derselben Zeile, je Tabelle: Name und Anweisung (Platzhalter wie beim Aendern).
_WEITERE_VERSUCHE = (("vertrag", "vertrag kunde aendern gesperrt", _VERTRAG_KUNDE_AENDERN),)
# Leeren sperrt ein Trigger je Anweisung: pruefbar auch ohne Zeile, und fuer jede Organisation dieselbe Tabelle.
# Ein Paket hat Zeilen und ausgeblendete Pakete, die auf es zeigen: Geleert wird es nur mit ihnen.
_LEEREN = (("fassung_verworfen", "truncate abrechnung.fassung_verworfen"),
           ("paket_ausgeblendet", "truncate abrechnung.paket_ausgeblendet"),
           ("paket", "truncate abrechnung.paket, abrechnung.paket_zeile, abrechnung.paket_ausgeblendet"),
           ("paket_zeile", "truncate abrechnung.paket_zeile"))
_LEEREN_002 = (("vertrag", "truncate abrechnung.vertrag"),)


def _lesen(speicher: PgSpeicher, org: str) -> list[tuple[str, Callable[[], bool]]]:
    """Jede lesende Methode des Speichers; `kunde` und `angebot` mit einer vorhandenen Kennung, ohne
    eine mit einer, die es nicht gibt."""
    def kunde() -> bool:
        kunden = speicher.kunden(org)
        if kunden:
            return speicher.kunde(org, kunden[0].id) == kunden[0]
        return speicher.kunde(org, uuid.uuid4().hex) is None

    def angebot() -> bool:
        angebote = speicher.angebote(org)
        if angebote:
            return speicher.angebot(org, angebote[0].id) == angebote[0]
        return speicher.angebot(org, uuid.uuid4().hex) is None

    return [
        ("fassungen lesen", lambda: isinstance(speicher.fassungen(org), list)),
        ("pakete lesen", lambda: isinstance(speicher.pakete(org), list)),
        ("kunden lesen", lambda: isinstance(speicher.kunden(org), list)),
        ("kunde lesen", kunde),
        ("angebote lesen", lambda: isinstance(speicher.angebote(org), list)),
        ("angebot lesen", angebot),
        ("verlauf lesen", lambda: isinstance(speicher.verlauf(org, 1), list)),
        ("vertraege lesen", lambda: isinstance(speicher.vertraege(org), list)),
        # ueber alle Organisationen (der Nachholer): dieselbe Rolle, ohne Organisation
        ("organisationen lesen", lambda: isinstance(speicher.organisationen(), list)),
    ]


def _abgelehnt(conn: psycopg.Connection, satz: str, werte: tuple[object, ...]) -> bool:
    """Ob die Datenbank die Anweisung ablehnt. Ein Sicherungspunkt haelt die Transaktion danach
    benutzbar. Eine verletzte Pruefung oder ein fehlender Fremdschluessel ist keine Ablehnung: Recht und
    Trigger haben die Anweisung dann durchgelassen. Jede andere Ausnahme geht weiter."""
    try:
        with conn.transaction():
            conn.execute(satz, werte)  # type: ignore[arg-type]
    except _ABGELEHNT:
        return True
    except errors.IntegrityError:
        return False
    return False


def _isolation(pool: ConnectionPool) -> bool:
    """Ob eine neue Transaktion der Rolle in READ COMMITTED beginnt, wofuer der Speicher gebaut ist."""
    with pool.connection() as conn:
        zeile = conn.execute(_ISOLATION).fetchone()
    return zeile is not None and zeile[0] == ISOLATION_NOETIG


def _schema_002(pool: ConnectionPool) -> bool:
    """Ob `db/002_projekt_und_vertrag.sql` eingespielt ist (die Tabelle `vertrag` gibt es)."""
    with pool.connection() as conn:
        zeile = conn.execute(_SCHEMA_002).fetchone()
    return zeile is not None and zeile[0] is True


def _schema_003(pool: ConnectionPool) -> bool:
    """Ob `db/003_vertrag_weitergabe.sql` eingespielt ist (der Vertrag hat `weitergegeben_am`)."""
    with pool.connection() as conn:
        zeile = conn.execute(_SCHEMA_003).fetchone()
    return zeile is not None and zeile[0] is True


def _schema_004(pool: ConnectionPool) -> bool:
    """Ob `db/004_aussteller_abbild.sql` eingespielt ist (das Angebot hat `aussteller_name`)."""
    with pool.connection() as conn:
        zeile = conn.execute(_SCHEMA_004).fetchone()
    return zeile is not None and zeile[0] is True


def _recht_name(spalte: str, soll: bool) -> str:
    return f"recht {spalte} schreiben" if soll else f"kein recht {spalte} schreiben"


def _rechte_003(pool: ConnectionPool) -> list[tuple[str, bool]]:
    """Je Spalte des Vertrags: ob die Rolle des Dienstes sie schreiben darf, wie 003 es vergibt."""
    ergebnis: list[tuple[str, bool]] = []
    with pool.connection() as conn:
        for spalte, soll in _RECHTE_003:
            zeile = conn.execute(_RECHT, (spalte,)).fetchone()
            ergebnis.append((_recht_name(spalte, soll), zeile is not None and zeile[0] is soll))
    return ergebnis


def _sperren(pool: ConnectionPool, org: str, mit_002: bool) -> list[tuple[str, bool]]:
    ergebnis: list[tuple[str, bool]] = []
    with pool.connection() as conn:
        with conn.transaction(force_rollback=True):
            for tabelle, zeile, aendern, loeschen in _AENDERN + (_AENDERN_002 if mit_002 else ()):
                gefunden = conn.execute(zeile, (org,)).fetchone()  # type: ignore[arg-type]
                if gefunden is None:
                    ergebnis.append((f"{NICHT_PRUEFBAR}{tabelle} aendern und loeschen (noch kein Eintrag)", False))
                    continue
                ergebnis.append((f"{tabelle} aendern gesperrt", _abgelehnt(conn, aendern, (org, gefunden[0]))))
                ergebnis.append((f"{tabelle} loeschen gesperrt", _abgelehnt(conn, loeschen, (org, gefunden[0]))))
                for weitere_tabelle, name, satz in _WEITERE_VERSUCHE:
                    if weitere_tabelle == tabelle:
                        ergebnis.append((name, _abgelehnt(conn, satz, (org, gefunden[0]))))
            for tabelle, leeren in _LEEREN + (_LEEREN_002 if mit_002 else ()):
                ergebnis.append((f"{tabelle} leeren gesperrt", _abgelehnt(conn, leeren, ())))
    return ergebnis


def probe(pool: ConnectionPool, org: str) -> list[tuple[str, bool]]:
    """Liefert je Schritt (Name, ok). Schreibt nichts und hinterlaesst nichts. Scheitert ein Schritt
    mit einer Ausnahme, nennt sein Name nur die Art der Ausnahme."""
    ergebnis: list[tuple[str, bool]] = []
    speicher = PgSpeicher(pool)
    for name, tun in _lesen(speicher, org):
        try:
            ergebnis.append((name, bool(tun())))
        except Exception as fehler:  # noqa: BLE001 - die Probe meldet nur die Art des Fehlers
            ergebnis.append((f"{name}: {type(fehler).__name__}", False))
    try:
        ergebnis.append(("isolation read committed", _isolation(pool)))
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"isolation pruefen: {type(fehler).__name__}", False))
    mit_002 = False
    try:
        mit_002 = _schema_002(pool)
        ergebnis.append((SCHEMA_002, mit_002))
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"schema_002 pruefen: {type(fehler).__name__}", False))
    mit_003 = False
    try:
        mit_003 = _schema_003(pool)
        ergebnis.append((SCHEMA_003, mit_003))
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"schema_003 pruefen: {type(fehler).__name__}", False))
    if mit_003:
        try:
            ergebnis += _rechte_003(pool)
        except Exception as fehler:  # noqa: BLE001
            ergebnis.append((f"rechte pruefen: {type(fehler).__name__}", False))
    try:
        ergebnis.append((SCHEMA_004, _schema_004(pool)))
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"schema_004 pruefen: {type(fehler).__name__}", False))
    try:
        ergebnis += _sperren(pool, org, mit_002)
    except Exception as fehler:  # noqa: BLE001
        ergebnis.append((f"sperren pruefen: {type(fehler).__name__}", False))
    return ergebnis


def ausgeben(ergebnis: list[tuple[str, bool]], aus: TextIO) -> int:
    """Schreibt je Schritt eine Zeile und gibt den Rueckgabewert: 0 alles ok, 3 nur nicht pruefbar
    offen, 1 etwas gescheitert (auch: kein Schritt)."""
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
    """Der Pool schreibt Verbindungsfehler mit dem Text der Datenbank-Bibliothek ins Log (Rechner,
    Port, Benutzer). Fuer die Dauer der Probe geht davon nichts auf die Ausgabe."""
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
    name = "ABRECHNUNG_DSN_FILE"
    pfad = (env.get(name) or "").strip()
    org = einstellungen_lesen(env, DIENST).organisation
    if not org:
        print("VIBEMIND_ZUGANG_ORGANISATION fehlt oder ist kein Kurzname", file=sys.stderr)
        return 2
    if not pfad:
        print(f"{name} fehlt", file=sys.stderr)
        return 2
    try:
        dsn = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        dsn = ""
    if not dsn:
        print(f"{name}: Datei nicht lesbar oder leer", file=sys.stderr)
        return 2
    with _pool_log_stumm():
        pool = ConnectionPool(dsn, min_size=1, max_size=1, open=False, kwargs={"options": _ZEITGRENZEN})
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

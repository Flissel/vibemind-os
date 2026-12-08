"""deploy/db_portfolio.py -- Hilfe fuer deploy/db_portfolio.sh (nur Standardbibliothek, Python 3.11).

Kopie von spaces/abrechnung/deploy/db_abrechnung.py (selbst eine Kopie von spaces/zugang/deploy/db_zugang.py)
mit den Namen des Portfolios: gewollt kein gemeinsames Modul, damit spaces/abrechnung unberuehrt bleibt
(tests/test_deploy.py haelt beide gleich).

Laeuft auf dem Mini-PC. Das Passwort kommt immer als eine Zeile von stdin, nie als Argument,
und erscheint in keiner Ausgabe:

  python3 deploy/db_portfolio.py wert PORTFOLIO_DB_CONTAINER
      nennt einen der (nicht geheimen) Datenbank-Werte aus laufzeit/werte.env. Ein CR am
      Zeilenende (Datei von einem Windows-Rechner) gehoert nicht zum Wert.
  printf '%s\\n' "$passwort" | python3 deploy/db_portfolio.py sql | docker exec -i ... psql ...
      SQL fuer psql: Die Rolle portfolio_dienst (aus db/001_portfolio.sql) darf sich anmelden und
      bekommt ein Passwort. Es steht darin nur als SCRAM-Verifier, nie im Klartext.
  printf '%s\\n' "$passwort" | python3 deploy/db_portfolio.py dsn-schreiben
      schreibt laufzeit/dsn (Modus 600, laufzeit/ mit 700) aus laufzeit/werte.env und dem Passwort.

Meldungen nennen nur Variablennamen, nie Werte. Exit 2 bei Bedienfehlern.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

DIENST = Path(__file__).resolve().parents[1]
ROLLE = "portfolio_dienst"
SCRAM_RUNDEN = 4096

# Die Werte aus laufzeit/werte.env und ihre Form (ein Platzhalter `<...>` passt nie).
DB_WERTE = {
    "PORTFOLIO_DB_CONTAINER": re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"),
    "PORTFOLIO_DB_HOST": re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?"),
    "PORTFOLIO_DB_PORT": re.compile(r"[1-9][0-9]{0,4}"),
    "PORTFOLIO_DB_NAME": re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}"),
}
# Erzeugt von `openssl rand -hex 24`: nur Hex-Zeichen, darum nirgends Anfuehrungszeichen noetig.
_PASSWORT = re.compile(r"[0-9a-f]{32,128}")


class PortfolioFehler(ValueError):
    """Bedienfehler; die Meldung nennt nie einen Wert."""


def scram_verifier(passwort: str, salz: bytes | None = None, runden: int = SCRAM_RUNDEN) -> str:
    """SCRAM-SHA-256-Verifier im Format von PostgreSQL (RFC 5802/7677).

    Fuer ein reines Hex-Passwort ist SASLprep die Identitaet; andere Passwoerter nimmt
    `main` nicht an.
    """
    salz = secrets.token_bytes(16) if salz is None else salz
    gesalzen = hashlib.pbkdf2_hmac("sha256", passwort.encode("utf-8"), salz, runden)
    client_key = hmac.new(gesalzen, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(gesalzen, b"Server Key", hashlib.sha256).digest()

    def b64(roh: bytes) -> str:
        return base64.b64encode(roh).decode("ascii")

    return f"SCRAM-SHA-256${runden}:{b64(salz)}${b64(stored_key)}:{b64(server_key)}"


def rollen_sql(verifier: str) -> str:
    """Bricht ab, wenn es die Rolle nicht gibt (dann fehlt db/001_portfolio.sql)."""
    if not re.fullmatch(r"SCRAM-SHA-256\$[0-9]+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+", verifier):
        raise PortfolioFehler("Verifier hat nicht die erwartete Form")
    return (
        "DO $$\nBEGIN\n"
        f"    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLLE}') THEN\n"
        f"        RAISE EXCEPTION 'Rolle {ROLLE} fehlt, zuerst db/001_portfolio.sql einspielen';\n"
        "    END IF;\nEND\n$$;\n"
        f"ALTER ROLE {ROLLE} WITH LOGIN NOINHERIT PASSWORD '{verifier}';\n"
    )


def werte_lesen(datei: Path) -> dict[str, str]:
    werte: dict[str, str] = {}
    try:
        zeilen = datei.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise PortfolioFehler("laufzeit/werte.env fehlt (Vorlage deploy/werte.beispiel.env)") from None
    for zeile in zeilen:
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, _, wert = zeile.partition("=")
        werte[name.strip()] = wert.strip()
    return werte


def db_wert(werte: Mapping[str, str], name: str) -> str:
    if name not in DB_WERTE:
        raise PortfolioFehler("Unbekannter Wert; erlaubt: " + ", ".join(sorted(DB_WERTE)))
    wert = werte.get(name, "")
    if not DB_WERTE[name].fullmatch(wert):
        raise PortfolioFehler(f"{name} fehlt in laufzeit/werte.env oder hat nicht die erwartete Form")
    return wert


def dsn_bauen(werte: Mapping[str, str], passwort: str) -> str:
    host, port, name = (db_wert(werte, n) for n in ("PORTFOLIO_DB_HOST", "PORTFOLIO_DB_PORT", "PORTFOLIO_DB_NAME"))
    return f"postgresql://{ROLLE}:{passwort}@{host}:{port}/{name}"


def dsn_schreiben(dienst: Path, passwort: str) -> Path:
    """Schreibt laufzeit/dsn in einem Zug: erst eine Nachbardatei mit Modus 600, dann umbenennen."""
    dsn = dsn_bauen(werte_lesen(dienst / "laufzeit" / "werte.env"), passwort)
    ordner = dienst / "laufzeit"
    ordner.mkdir(mode=0o700, exist_ok=True)
    ziel, neu = ordner / "dsn", ordner / "dsn.neu"
    griff = os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(griff, "w", encoding="utf-8", newline="\n") as datei:
        datei.write(dsn + "\n")
    os.replace(neu, ziel)
    return ziel


def _passwort_von(eingabe: TextIO) -> str:
    passwort = eingabe.readline().strip()
    if not _PASSWORT.fullmatch(passwort):
        raise PortfolioFehler("Passwort von stdin fehlt oder hat nicht die erwartete Form (nur Hex)")
    return passwort


def main(argv: list[str], eingabe: TextIO | None = None, ausgabe: TextIO | None = None,
         dienst: Path = DIENST) -> int:
    ein = sys.stdin if eingabe is None else eingabe
    aus = sys.stdout if ausgabe is None else ausgabe
    try:
        if len(argv) == 3 and argv[1] == "wert":
            aus.write(db_wert(werte_lesen(dienst / "laufzeit" / "werte.env"), argv[2]) + "\n")
        elif len(argv) == 2 and argv[1] == "sql":
            aus.write(rollen_sql(scram_verifier(_passwort_von(ein))))
        elif len(argv) == 2 and argv[1] == "dsn-schreiben":
            dsn_schreiben(dienst, _passwort_von(ein))
        else:
            raise PortfolioFehler("Aufruf: db_portfolio.py wert <NAME> | sql | dsn-schreiben")
    except PortfolioFehler as fehler:
        print(f"db_portfolio: {fehler}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""Wegwerf-Postgres fuer Migrationsproben am eigenen Rechner.

Legt im uebergebenen Ordner einen eigenen Datenordner an (initdb, nur Vertrauen ueber 127.0.0.1), startet ihn
auf einem freien Port und stoppt ihn danach wieder - nur ueber `pg_ctl -D <eigener Ordner> stop`, nie ueber
Prozessnamen. Andere Postgres auf dem Rechner (Dienst auf 5432, Wegwerf-Datenbanken anderer Sitzungen) werden
nicht angefasst.

Falle unter Windows: `pg_ctl start` hinterlaesst den Serverprozess, der die Standard-Kanaele erbt. Mit
`capture_output` wartet der Aufruf dann auf das Ende der Pipe und kehrt nie zurueck. Darum laeuft der Start
mit DEVNULL auf allen drei Kanaelen.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

BIN_NAME = "MARKETING_TEST_PG_BIN"

_ENDUNG = ".exe" if os.name == "nt" else ""
_FRIST_S = 180


def _programm(bin_ordner: Path, name: str) -> Path:
    return bin_ordner / f"{name}{_ENDUNG}"


def _freier_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _umgebung() -> dict[str, str]:
    env = dict(os.environ)
    # Keine fremden Verbindungsvorgaben uebernehmen; Dateien sind UTF-8.
    for name in ("PGHOST", "PGHOSTADDR", "PGPORT", "PGUSER", "PGDATABASE", "PGSERVICE", "PGSERVICEFILE",
                 "PGPASSWORD", "PGPASSFILE", "PGOPTIONS", "PGDATA"):
        env.pop(name, None)
    env["PGCLIENTENCODING"] = "UTF8"
    return env


@dataclass(frozen=True)
class Wegwerf:
    port: int
    psql: Path

    def ausfuehren(self, sql: str) -> str:
        """Fuehrt `sql` streng (ON_ERROR_STOP) aus und gibt die Ausgabe zurueck; bei Fehler RuntimeError."""
        fd, name = tempfile.mkstemp(suffix=".sql", prefix="wegwerf_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(sql)
            r = subprocess.run(
                [str(self.psql), "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", "postgres",
                 "-v", "ON_ERROR_STOP=1", "-X", "-q", "-f", name],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=_FRIST_S, env=_umgebung(),
            )
        finally:
            os.unlink(name)
        ausgabe = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 0:
            raise RuntimeError(f"psql endete mit {r.returncode}:\n{ausgabe}")
        return ausgabe


def _log(ordner: Path) -> str:
    try:
        return (ordner / "log.txt").read_text(encoding="utf-8", errors="replace")[-3000:]
    except OSError:
        return "(kein Log)"


@contextmanager
def wegwerf_postgres(bin_ordner: Path, ordner: Path) -> Iterator[Wegwerf]:
    bin_ordner = Path(bin_ordner)
    ordner = Path(ordner)
    pg_ctl = _programm(bin_ordner, "pg_ctl")
    env = _umgebung()
    try:
        r = subprocess.run(
            [str(_programm(bin_ordner, "initdb")), "-D", str(ordner), "-U", "postgres", "-A", "trust",
             "-E", "UTF8", "--locale=C"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=_FRIST_S, env=env,
        )
        if r.returncode != 0:
            raise RuntimeError(f"initdb endete mit {r.returncode}:\n{r.stdout}{r.stderr}")
        port = _freier_port()
        r = subprocess.run(
            [str(pg_ctl), "-D", str(ordner), "-l", str(ordner / "log.txt"),
             "-o", f"-p {port} -c listen_addresses=127.0.0.1", "-w", "start"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=_FRIST_S, env=env,
        )
        if r.returncode != 0:
            raise RuntimeError(f"pg_ctl start endete mit {r.returncode}:\n{_log(ordner)}")
        yield Wegwerf(port=port, psql=_programm(bin_ordner, "psql"))
    finally:
        if (ordner / "postmaster.pid").exists():
            subprocess.run(
                [str(pg_ctl), "-D", str(ordner), "-m", "fast", "-w", "stop"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=_FRIST_S, env=env,
            )
        if (ordner / "postmaster.pid").exists():
            raise RuntimeError(f"Wegwerf-Postgres in {ordner} laeuft noch - von Hand: pg_ctl -D \"{ordner}\" stop")
        shutil.rmtree(ordner, ignore_errors=True)

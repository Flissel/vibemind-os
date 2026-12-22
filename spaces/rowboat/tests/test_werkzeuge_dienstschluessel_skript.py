"""werkzeuge-dienstschluessel.sh (Rechner der Zentrale): Dienstschlüssel in werkzeuge.env und Rowboats mcp.json.

Muster: tests/test_werkzeuge_zugang_skript.py (bash finden, Pfade über die Umgebung übersteuern, ohne bash
überspringen)."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

HEADLESS = Path(__file__).resolve().parents[1] / "deploy" / "headless"
SKRIPT = HEADLESS / "werkzeuge-dienstschluessel.sh"
DREI_ZEILEN = ("Dienstschlüssel eingetragen: werkzeuge.env und mcp.json.\n"
               "Noch nichts neu gestartet. Es fehlen zwei Schritte, jeder nur mit Ja des Betreibers:\n"
               "1) Rowboat-Server neu starten (liest mcp.json), 2) danach den Dienst rowboat-werkzeuge neu erzeugen.\n")
ZEILE = re.compile(rb"^WERKZEUGE_ZUGANG=([0-9a-f]{64})$", re.M)


def _bash() -> str | None:
    pfad = shutil.which("bash")
    # WSL-bash (System32) sieht die Windows-Pfade anders - nur Git-Bash oder echtes Linux.
    if pfad is None or "system32" in pfad.lower():
        return None
    return pfad


BASH = _bash()
braucht_bash = pytest.mark.skipif(BASH is None, reason="bash nicht vorhanden")

ENV_VORHER = b"GITHUB_LESEN_FLISSEL=alt\nPC_SUCHE_KEY=abc-DEF\r\nGITEA_LESEN=xyz\n"
MCP_VORHER = {
    "mcpServers": {
        "filesystem": {"command": "npx", "args": ["-y", "server-filesystem", "/data"]},
        "vibemind-werkzeuge": {"type": "http", "url": "http://127.0.0.1:8150/mcp"},
        "rowboat-auftraege": {"type": "http", "url": "http://127.0.0.1:8156/mcp",
                              "headers": {"Authorization": "Bearer anderer-dienst"}},
    },
    "sonst": {"bleibt": True},
}


class Ort:
    def __init__(self, tmp_path: Path, env: bytes | None = ENV_VORHER, mcp: dict | None = MCP_VORHER) -> None:
        self.projekt = tmp_path / "rowboat-headless"
        self.projekt.mkdir()
        self.env = self.projekt / "werkzeuge.env"
        if env is not None:
            self.env.write_bytes(env)
        self.config = tmp_path / "rowboat-data" / "config"
        self.config.mkdir(parents=True)
        self.mcp = self.config / "mcp.json"
        if mcp is not None:
            self.mcp.write_text(json.dumps(mcp, indent=2), encoding="utf-8")
        # python3 des Skripts = der Interpreter dieses Testlaufs. Am PC ist python3 in Git Bash ein pyenv-Shim, der
        # mehrzeiligen Code in -c zerlegt; auf dem Rechner der Zentrale ist python3 ein echtes Programm.
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        (self.bin / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n',
                                          encoding="utf-8", newline="\n")
        os.chmod(self.bin / "python3", 0o755)

    def umgebung(self) -> dict[str, str]:
        return {"WERKZEUGE_ENV": self.env.as_posix(), "ROWBOAT_MCP_JSON": self.mcp.as_posix(),
                "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", "")}

    def lauf(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, **self.umgebung()}
        return subprocess.run([BASH, SKRIPT.as_posix(), *args], capture_output=True, env=env, timeout=120)

    def schluessel(self) -> str:
        treffer = ZEILE.findall(self.env.read_bytes())
        assert len(treffer) == 1, self.env.read_bytes()
        return treffer[0].decode()

    def eintrag(self) -> dict:
        return json.loads(self.mcp.read_text(encoding="utf-8"))["mcpServers"]["vibemind-werkzeuge"]

    def stand(self) -> tuple[bytes | None, bytes | None]:
        return (self.env.read_bytes() if self.env.exists() else None,
                self.mcp.read_bytes() if self.mcp.exists() else None)

    def reste(self) -> list[str]:
        ordner = [o for o in (self.projekt, self.config) if o.exists()]
        return sorted(p.name for o in ordner for p in o.iterdir() if ".neu" in p.name or ".vor-" in p.name)


def _geheim_nicht_in(r: subprocess.CompletedProcess, schluessel: str) -> None:
    for teil in (schluessel, schluessel[:16], schluessel[-16:]):
        assert teil.encode() not in r.stdout + r.stderr


@braucht_bash
def test_frisch_traegt_an_beiden_stellen_denselben_schluessel_ein(tmp_path):
    ort = Ort(tmp_path)
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert r.stdout.decode("utf-8") == DREI_ZEILEN
    assert r.stderr == b""
    k = ort.schluessel()
    # Andere Zeilen byte-gleich, die neue Zeile angehängt
    assert ort.env.read_bytes() == ENV_VORHER + f"WERKZEUGE_ZUGANG={k}\n".encode()
    # mcp.json: nur headers.Authorization des eigenen Eintrags ist neu
    neu = json.loads(ort.mcp.read_text(encoding="utf-8"))
    erwartet = json.loads(json.dumps(MCP_VORHER))
    erwartet["mcpServers"]["vibemind-werkzeuge"]["headers"] = {"Authorization": f"Bearer {k}"}
    assert neu == erwartet
    assert ort.eintrag()["url"] == "http://127.0.0.1:8150/mcp" and ort.eintrag()["type"] == "http"
    _geheim_nicht_in(r, k)
    # Keine Reste ausser genau einer Sicherung der Env-Datei
    reste = ort.reste()
    assert len(reste) == 1 and reste[0].startswith("werkzeuge.env.vor-"), reste
    assert (ort.projekt / reste[0]).read_bytes() == ENV_VORHER


@braucht_bash
def test_zweiter_lauf_ohne_neu_aendert_nichts(tmp_path):
    ort = Ort(tmp_path)
    assert ort.lauf().returncode == 0
    nach_erstem = ort.stand()
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert r.stdout.decode("utf-8") == DREI_ZEILEN
    assert ort.stand() == nach_erstem
    _geheim_nicht_in(r, ort.schluessel())


@braucht_bash
def test_neu_ersetzt_an_beiden_stellen(tmp_path):
    ort = Ort(tmp_path)
    assert ort.lauf().returncode == 0
    alt = ort.schluessel()
    r = ort.lauf("--neu")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert r.stdout.decode("utf-8") == DREI_ZEILEN
    neu = ort.schluessel()
    assert neu != alt
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {neu}"}
    assert ort.env.read_bytes() == ENV_VORHER + f"WERKZEUGE_ZUGANG={neu}\n".encode()
    _geheim_nicht_in(r, neu)
    _geheim_nicht_in(r, alt)


@braucht_bash
def test_gueltiger_vorhandener_wert_wird_weiterverwendet(tmp_path):
    vorhanden = "Vorh-" + "Q9w8E7r6" * 5                 # 45 Zeichen, druckbares ASCII
    env = b"A=1\nWERKZEUGE_ZUGANG=" + vorhanden.encode() + b"\nB=2\n"
    ort = Ort(tmp_path, env=env)
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert ort.env.read_bytes() == env                     # Zeile an ihrem Platz, Datei byte-gleich
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {vorhanden}"}
    _geheim_nicht_in(r, vorhanden)


@braucht_bash
@pytest.mark.parametrize("zeile", [b"WERKZEUGE_ZUGANG=kurz", b"WERKZEUGE_ZUGANG=", b"WERKZEUGE_ZUGANG=" + b"a" * 31,
                                   b"WERKZEUGE_ZUGANG=" + b"a" * 20 + b" " + b"b" * 20])
def test_ungueltige_zeile_wird_ersetzt(tmp_path, zeile):
    ort = Ort(tmp_path, env=b"A=1\n" + zeile + b"\nB=2\n")
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    k = ort.schluessel()
    assert ort.env.read_bytes() == f"A=1\nWERKZEUGE_ZUGANG={k}\nB=2\n".encode()
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {k}"}


@braucht_bash
def test_legt_fehlende_env_datei_an(tmp_path):
    ort = Ort(tmp_path, env=None)
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    k = ort.schluessel()
    assert ort.env.read_bytes() == f"WERKZEUGE_ZUGANG={k}\n".encode()
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {k}"}


@braucht_bash
def test_env_ohne_zeilenende_am_schluss(tmp_path):
    ort = Ort(tmp_path, env=b"A=1\nB=2")
    assert ort.lauf().returncode == 0
    assert ort.env.read_bytes() == f"A=1\nB=2\nWERKZEUGE_ZUGANG={ort.schluessel()}\n".encode()


@braucht_bash
def test_eintrag_auf_oberster_ebene(tmp_path):
    ort = Ort(tmp_path, mcp={"vibemind-werkzeuge": {"type": "http", "url": "http://127.0.0.1:8150/mcp"},
                             "anderer": {"type": "http", "url": "http://127.0.0.1:9/mcp"}})
    r = ort.lauf()
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    neu = json.loads(ort.mcp.read_text(encoding="utf-8"))
    assert neu == {"vibemind-werkzeuge": {"type": "http", "url": "http://127.0.0.1:8150/mcp",
                                          "headers": {"Authorization": f"Bearer {ort.schluessel()}"}},
                   "anderer": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}


@braucht_bash
def test_andere_kopfzeilen_des_eintrags_bleiben(tmp_path):
    mcp = json.loads(json.dumps(MCP_VORHER))
    mcp["mcpServers"]["vibemind-werkzeuge"]["headers"] = {"X-Anders": "bleibt", "Authorization": "Bearer alt"}
    ort = Ort(tmp_path, mcp=mcp)
    assert ort.lauf().returncode == 0
    assert ort.eintrag()["headers"] == {"X-Anders": "bleibt", "Authorization": f"Bearer {ort.schluessel()}"}


@braucht_bash
def test_rest_mcp_json_neu_wird_ersetzt(tmp_path):
    ort = Ort(tmp_path)
    (ort.config / ".mcp.json.neu").write_text("alter Rest", encoding="utf-8")
    assert ort.lauf().returncode == 0
    assert not (ort.config / ".mcp.json.neu").exists()
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {ort.schluessel()}"}


@braucht_bash
def test_fehlende_mcp_json_nichts_geaendert(tmp_path):
    ort = Ort(tmp_path, mcp=None)
    vorher = ort.stand()
    r = ort.lauf()
    assert r.returncode == 1
    assert ort.stand() == vorher and ort.reste() == []
    assert "mcp.json" in r.stderr.decode("utf-8") and r.stdout == b""


@pytest.mark.parametrize("mcp", [{"mcpServers": {"anderer": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}},
                                 {"mcpServers": {"vibemind-werkzeuge": "kein Objekt"}}, {}, []])
@braucht_bash
def test_fehlender_eintrag_nichts_geaendert(tmp_path, mcp):
    ort = Ort(tmp_path)
    ort.mcp.write_text(json.dumps(mcp), encoding="utf-8")
    vorher = ort.stand()
    r = ort.lauf()
    assert r.returncode == 1
    assert ort.stand() == vorher and ort.reste() == []
    assert "vibemind-werkzeuge" in r.stderr.decode("utf-8") and r.stdout == b""


@braucht_bash
def test_kaputte_mcp_json_nichts_geaendert(tmp_path):
    ort = Ort(tmp_path)
    ort.mcp.write_text('{"mcpServers": {', encoding="utf-8")
    vorher = ort.stand()
    r = ort.lauf()
    assert r.returncode == 1
    assert ort.stand() == vorher and ort.reste() == []


@braucht_bash
def test_fehlender_ordner_der_env_datei_nichts_geaendert(tmp_path):
    ort = Ort(tmp_path, env=None)
    ort.projekt.rmdir()
    mcp_vorher = ort.mcp.read_bytes()
    r = ort.lauf()
    assert r.returncode == 1
    assert not ort.projekt.exists()
    assert ort.mcp.read_bytes() == mcp_vorher
    assert list(ort.config.iterdir()) == [ort.mcp]
    assert r.stdout == b""


@braucht_bash
def test_scheitert_mcp_json_nach_env_dann_klarer_satz_und_zweiter_lauf_heilt(tmp_path):
    ort = Ort(tmp_path)
    mcp_vorher = ort.mcp.read_bytes()
    if os.name == "nt":
        # Git Bash stellt /usr/bin vor PATH, ein mv-Ersatz greift dort nicht. Unter Windows scheitert das Umbenennen
        # über eine Datei, die ein anderer Prozess offen hält; Lesen geht weiter.
        with open(ort.mcp, "rb"):
            r = ort.lauf("--neu")
    else:
        # mv scheitert nur beim Ersetzen der mcp.json; alles andere geht an das echte mv.
        (ort.bin / "mv").write_text('#!/bin/sh\nfor a in "$@"; do ziel="$a"; done\n'
                                    'case "$ziel" in *mcp.json) exit 1 ;; esac\n'
                                    'if [ -x /usr/bin/mv ]; then exec /usr/bin/mv "$@"; fi\nexec /bin/mv "$@"\n',
                                    encoding="utf-8", newline="\n")
        os.chmod(ort.bin / "mv", 0o755)
        r = ort.lauf("--neu")
        (ort.bin / "mv").unlink()
    assert r.returncode == 1
    fehler = r.stderr.decode("utf-8")
    assert "werkzeuge.env ist schon ersetzt" in fehler and "noch einmal" in fehler and r.stdout == b""
    k = ort.schluessel()                                   # Env-Datei hat schon den neuen Wert
    assert ort.mcp.read_bytes() == mcp_vorher
    assert not (ort.config / ".mcp.json.neu").exists()
    _geheim_nicht_in(r, k)
    r = ort.lauf()                                         # noch einmal, ohne --neu: Wert wird weiterverwendet
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert ort.schluessel() == k
    assert ort.eintrag()["headers"] == {"Authorization": f"Bearer {k}"}


@braucht_bash
@pytest.mark.parametrize("args", [("--alt",), ("neu",), ("--neu", "--neu"), ("--neu", "x"), ("-n",)])
def test_unbekannte_angabe_exit_2(tmp_path, args):
    ort = Ort(tmp_path)
    vorher = ort.stand()
    r = ort.lauf(*args)
    assert r.returncode == 2
    assert "Aufruf" in r.stderr.decode("utf-8") and r.stdout == b""
    assert ort.stand() == vorher and ort.reste() == []


@braucht_bash
@pytest.mark.skipif(os.name == "nt", reason="NTFS kennt keine Unix-Rechte")
def test_dateirechte_0600(tmp_path):
    ort = Ort(tmp_path)
    os.chmod(ort.env, 0o644)
    os.chmod(ort.mcp, 0o644)
    assert ort.lauf().returncode == 0
    assert stat.S_IMODE(ort.env.stat().st_mode) == 0o600
    assert stat.S_IMODE(ort.mcp.stat().st_mode) == 0o600
    for name in ort.reste():
        assert stat.S_IMODE((ort.projekt / name).stat().st_mode) == 0o600


@braucht_bash
def test_nur_juengste_sicherung_bleibt(tmp_path):
    ort = Ort(tmp_path)
    (ort.projekt / "werkzeuge.env.vor-pc_suche-20260101-000000").write_text("alt", encoding="utf-8")
    (ort.projekt / "anderes.vor-x").write_text("bleibt", encoding="utf-8")
    assert ort.lauf().returncode == 0
    sicherungen = sorted(p.name for p in ort.projekt.glob("werkzeuge.env.vor-*"))
    assert len(sicherungen) == 1 and sicherungen[0].startswith("werkzeuge.env.vor-dienstschluessel-")
    assert (ort.projekt / "anderes.vor-x").exists()


def test_skript_statisch():
    roh = SKRIPT.read_bytes()
    t = roh.decode("utf-8")
    assert b"\r\n" not in roh
    assert t.startswith("#!/usr/bin/env bash\n")
    assert "set +x" in t and "set -x" not in t.replace("set +x", "")
    assert "set -euo pipefail" in t and "umask 077" in t
    assert "python3 -c 'import secrets; print(secrets.token_hex(32))'" in t
    assert "O_EXCL" in t and ".mcp.json.neu" in t
    assert 'WERKZEUGE_ENV:-$HOME/rowboat-headless/werkzeuge.env' in t
    assert 'ROWBOAT_MCP_JSON:-$HOME/rowboat-data/config/mcp.json' in t
    # Der Schlüssel geht nie in eine Ausgabe und nie als Argument an ein Programm.
    assert not re.search(r"(echo|printf)[^\n]*\$\{?schluessel", t)
    assert not re.search(r"-v\s+\w+=\"?\$\{?schluessel", t)
    # Es startet nichts neu.
    code = "\n".join(z for z in t.splitlines() if not z.lstrip().startswith("#"))
    for wort in ("docker", "systemctl", "restart"):
        assert wort not in code.lower(), wort

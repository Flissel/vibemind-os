"""Unechte Claude-CLI fuer die Tests der Messung (``cli_messung``): schickt nach Plan Anfragen an
``ANTHROPIC_BASE_URL``, sonst nichts.

Aufruf: ``python unechte_cli.py <plan.json> <weitere argumente>``. Der Plan sagt, was sie tun soll:

- ``bericht``: Datei, in die sie als JSON schreibt, was sie vorfand: ausgewaehlte Umgebungsvariablen, Arbeitsordner,
  ob der Arbeitsordner und ``CLAUDE_CONFIG_DIR`` leer waren, die Eingabe und die Argumente;
- ``anfragen``: Liste von Anfragen, jede mit ``pfad`` (Vorgabe ``/v1/messages?beta=true``) und ``koerper`` (wird als
  JSON gesendet) oder ``roh`` (genau dieser Text); ``ohne_laenge`` sendet in Stuecken ohne Laengenangabe;
- ``kind``: Datei, in die ein gestartetes Kind (schlaeft 60 s) seine Prozessnummer schreibt;
- ``schlafen`` (Sekunden vor dem Ende) und ``ende`` (Rueckgabewert).

Sie verbindet sich nur mit der Adresse aus ``ANTHROPIC_BASE_URL`` und liest nichts ausser dem Plan.
"""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

BERICHTET = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
             "ANTHROPIC_MODEL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CONFIG_DIR", "DISABLE_TELEMETRY",
             "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "ENABLE_CLAUDEAI_MCP_SERVERS",
             "HTTPS_PROXY", "NO_PROXY")


def _senden(basis: str, anfrage: dict) -> None:
    ziel = urllib.parse.urlsplit(basis)
    verbindung = http.client.HTTPConnection(ziel.hostname, ziel.port, timeout=30)
    pfad = anfrage.get("pfad", "/v1/messages?beta=true")
    roh = anfrage["roh"].encode("utf-8") if "roh" in anfrage else json.dumps(anfrage.get("koerper", {})).encode()
    kopf = {"Content-Type": "application/json", "x-api-key": os.environ.get("ANTHROPIC_API_KEY", "")}
    if anfrage.get("ohne_laenge"):
        verbindung.request("POST", pfad, body=iter([roh]), headers=kopf, encode_chunked=True)
    else:
        verbindung.request("POST", pfad, body=roh, headers=kopf)
    verbindung.getresponse().read()
    verbindung.close()


def main(argv: list[str]) -> int:
    plan = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    eingabe = sys.stdin.read()
    if plan.get("bericht"):
        konfig = os.environ.get("CLAUDE_CONFIG_DIR")
        Path(plan["bericht"]).write_text(json.dumps({
            "umgebung": {name: os.environ.get(name) for name in BERICHTET},
            "cwd": os.getcwd(), "cwd_leer": not any(Path.cwd().iterdir()),
            "konfig_leer": bool(konfig) and Path(konfig).is_dir() and not any(Path(konfig).iterdir()),
            "eingabe": eingabe, "argv": argv[1:]}), encoding="utf-8")
    if plan.get("kind"):
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Path(plan["kind"]).write_text(str(kind.pid), encoding="utf-8")
    basis = os.environ.get("ANTHROPIC_BASE_URL", "")
    for anfrage in plan.get("anfragen", []):
        _senden(basis, anfrage)
    time.sleep(float(plan.get("schlafen", 0)))
    return int(plan.get("ende", 0))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

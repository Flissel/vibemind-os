"""Wegwerf-Heimordner fuer die Hermes-Probe (Stufe 0).

``heim_bauen`` schreibt in einen leeren Ordner die ``config.yaml`` und die ``SOUL.md`` fuer genau einen
Probelauf; der Aufrufer setzt danach ``HERMES_HOME`` auf diesen Ordner. Die Vorlagen liegen unter ``vorlagen/``,
die Gruende fuer jeden Schluessel stehen in ``vorlagen/config.yaml.tmpl``.

Der Zugang muss auf ``127.0.0.1`` liegen; auch ``localhost`` wird abgelehnt (Namensaufloesung kostet am PC
Sekunden, und die Probe darf nur den lokalen Abo-Zugang sprechen). Alle Pfade kommen als Argumente herein.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from .werkzeug_server import KENNUNG_VAR, PROTOKOLL_VAR

MODELL = "claude-code-opus"
MAX_RUNDEN = 4
ERLAUBTER_HOST = "127.0.0.1"
SERVER_NAME = "probe"

_VORLAGEN = Path(__file__).resolve().parent / "vorlagen"


def zugang_pruefen(zugang_url: str) -> None:
    """``ValueError``, wenn der Zugang nicht mit ``http`` auf ``127.0.0.1`` liegt."""
    teile = urlsplit(zugang_url)
    if (teile.scheme, teile.hostname) != ("http", ERLAUBTER_HOST):
        raise ValueError(f"zugang_url muss mit http auf {ERLAUBTER_HOST} zeigen, nicht mit {teile.scheme!r} auf "
                         f"{teile.hostname!r}")


def _config(*, zugang_url: str, python: str, server: Path, kennung: str, protokoll: Path) -> dict[str, Any]:
    config: dict[str, Any] = yaml.safe_load((_VORLAGEN / "config.yaml.tmpl").read_text(encoding="utf-8"))
    config["model"]["default"] = MODELL
    config["model"]["base_url"] = zugang_url
    config["agent"]["max_turns"] = MAX_RUNDEN
    probe = config["mcp_servers"][SERVER_NAME]
    probe["command"] = python
    probe["args"] = [str(server)]
    probe["env"] = {KENNUNG_VAR: kennung, PROTOKOLL_VAR: str(protokoll)}
    return config


def heim_bauen(ziel: Path, *, zugang_url: str, python: str, server: Path, kennung: str, protokoll: Path) -> Path:
    """Schreibt ``ziel/config.yaml`` und ``ziel/SOUL.md`` und gibt ``ziel`` zurueck.

    Wirft ``ValueError``, bevor irgendetwas geschrieben wird, wenn ``zugang_url`` nicht mit ``http`` auf
    ``127.0.0.1`` zeigt.
    """
    zugang_pruefen(zugang_url)
    config = _config(zugang_url=zugang_url, python=python, server=server, kennung=kennung, protokoll=protokoll)
    ziel.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True, default_flow_style=False)
    (ziel / "config.yaml").write_text(text, encoding="utf-8")
    shutil.copyfile(_VORLAGEN / "SOUL.md", ziel / "SOUL.md")
    return ziel

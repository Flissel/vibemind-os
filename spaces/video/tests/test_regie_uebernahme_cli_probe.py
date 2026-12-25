"""Echte CLI gegen einen oertlichen Platzhalter: In einem Lauf der Vorbild-Uebernahme kommt beim Modell ausser dem
Lese-Werkzeug nichts an (Entwurf, Schritt 5, zweiter Riegel).

Die Probe ruft dieselbe Messung wie der Arbeiter (``cli_messung.messen``) mit dem Befehl, den der Arbeiter mit dem
Code der Tuer baut (``vorbild_arbeiter.tuer_befehl``), und der echten Claude-CLI (aus ``CLAUDE_CODE_CLI`` oder wie
die Tuer sie findet). Die CLI spricht nur mit dem Platzhalter auf 127.0.0.1, mit Platzhalter-Schluessel; die echte
Anmeldung wird aus der Umgebung des Kindes entfernt. Kein Abo-Aufruf.

- ``VORBILD_UEBERNAHME_CLI_PROBE=1``: mit eigenem leerem ``CLAUDE_CONFIG_DIR``, wie der Arbeiter.
- ``VORBILD_UEBERNAHME_CLI_PROBE=echt``: zusaetzlich ohne eigenes ``CLAUDE_CONFIG_DIR``, also mit der echten
  Konfiguration des Benutzers (fuer das Ausrollen von Hand, nach jeder neuen Fassung der CLI).

Ohne die Variable wird uebersprungen. Die Probe setzt ``CAPTAIN_ARTIFACT_ROOT`` und ``SHIM_EXTRA_MCP_CONFIG``
absichtlich: Die Tuer muss beide bei ``marketing_ohne_werkzeuge`` uebergehen (Pruefung, Fund 9a). Laufen lassen in
einer Shell mit genau der Umgebung der Tuer (Ausroll-Anleitung, Schritt 5); sie ist Pflicht vor dem Einschalten.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from spaces.video.regie.uebernahme import cli_messung

PROBE = os.environ.get("VORBILD_UEBERNAHME_CLI_PROBE")
pytestmark = pytest.mark.skipif(PROBE not in ("1", "echt"),
                                reason="echte CLI nur mit VORBILD_UEBERNAHME_CLI_PROBE=1 oder =echt")


def _befehl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> cli_messung.TuerBefehlBauen:
    from spaces.marketing.workers import vorbild_arbeiter

    extra = tmp_path / "extra-mcp.json"
    extra.write_text(json.dumps({"mcpServers": {"fremd": {"command": sys.executable, "args": ["-c", "pass"]}},
                                 "allowedTools": ["mcp__fremd__alles"]}), encoding="utf-8")
    monkeypatch.setenv("SHIM_EXTRA_MCP_CONFIG", str(extra))
    monkeypatch.setenv("CAPTAIN_ARTIFACT_ROOT", str(tmp_path / "captain"))
    return vorbild_arbeiter.tuer_befehl


def test_echte_cli_mit_leerer_konfiguration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ergebnis = cli_messung.messen(_befehl(tmp_path, monkeypatch))
    assert ergebnis.bestanden, (ergebnis.satz, ergebnis.anfragen, ergebnis.namen)


@pytest.mark.skipif(PROBE != "echt", reason="echte Konfiguration nur mit VORBILD_UEBERNAHME_CLI_PROBE=echt")
def test_echte_cli_mit_echter_konfiguration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ergebnis = cli_messung.messen(_befehl(tmp_path, monkeypatch), konfig_leer=False)
    assert ergebnis.bestanden, (ergebnis.satz, ergebnis.anfragen, ergebnis.namen)

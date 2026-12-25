"""Messung, was bei der Claude-CLI mit den Argumenten der Tuer beim Modell ankommt; mit unechter CLI, ohne Netz."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from spaces.video.regie.uebernahme import cli_messung
from spaces.video.regie.uebernahme.cli_messung import (
    SATZ_BEFEHL,
    SATZ_MESSUNG,
    SATZ_WERKZEUGE,
    TuerBefehl,
    messen,
)

UNECHT = Path(__file__).with_name("unechte_cli.py")
READ = {"name": "Read", "description": "Liest eine Datei.",
        "input_schema": {"type": "object", "properties": {"file_path": {"type": "string"}},
                         "required": ["file_path"]}}
PLATZHALTER = {"name": "DeferredToolPlaceholder",
               "description": "Reserved placeholder that keeps deferred tool loading active; never call this tool.",
               "input_schema": {"type": "object", "properties": {}}, "defer_loading": True}


def _koerper(werkzeuge: Any = None, *, system: Any = "Du bist ein Helfer.", nachrichten: Any = None,
             **mehr: Any) -> dict:
    koerper = {"model": "platzhalter", "max_tokens": 10, "system": system, "stream": False,
               "messages": nachrichten if nachrichten is not None else [
                   {"role": "user", "content": [{"type": "text", "text": "Sag Hallo."}]}], **mehr}
    if werkzeuge is not None:
        koerper["tools"] = werkzeuge
    return koerper


class Befehl:
    """Baut den Befehl wie die Tuer, nur mit der unechten CLI; merkt sich, womit er gerufen wurde."""

    def __init__(self, tmp_path: Path, plan: dict, umgebung: dict[str, str] | None = None) -> None:
        self.tmp_path = tmp_path
        self.planpfad = tmp_path / "plan.json"
        self.planpfad.write_text(json.dumps(plan), encoding="utf-8")
        self.umgebung = umgebung
        self.aufrufe: list[tuple[str, str]] = []
        self.systemdatei = tmp_path / "system.txt"

    def __call__(self, system: str, bilder: str) -> TuerBefehl:
        self.aufrufe.append((system, bilder))
        self.systemdatei.write_text(system, encoding="utf-8")
        umgebung = dict(os.environ if self.umgebung is None else self.umgebung)
        umgebung["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
        return TuerBefehl(argv=[sys.executable, str(UNECHT), str(self.planpfad), "-p", "--tools", "Read",
                                "--add-dir", bilder],
                          umgebung=umgebung, aufraeumen=(str(self.systemdatei),))


def _messen(tmp_path: Path, plan: dict, **benannt: Any) -> tuple[cli_messung.Ergebnis, Befehl, Path]:
    wegwerf = tmp_path / "wegwerf"
    wegwerf.mkdir(exist_ok=True)
    befehl = Befehl(tmp_path, plan, benannt.pop("umgebung", None))
    ergebnis = messen(befehl, ordner=str(wegwerf), **{"zeitlimit_s": 60.0, **benannt})
    return ergebnis, befehl, wegwerf


def _anfrage(koerper: dict, **mehr: Any) -> dict:
    return {"koerper": koerper, **mehr}


# --- Bestanden ------------------------------------------------------------------------------------


@pytest.mark.parametrize("werkzeuge", [[READ], [READ, PLATZHALTER], [PLATZHALTER, READ], [], None],
                         ids=["read", "read-platzhalter", "platzhalter-read", "leer", "ohne"])
def test_nur_lesen_und_harmloser_platzhalter_besteht(tmp_path: Path, werkzeuge: Any) -> None:
    ergebnis, befehl, wegwerf = _messen(tmp_path, {"anfragen": [_anfrage(_koerper(werkzeuge))]})
    assert ergebnis.satz is None and ergebnis.bestanden and ergebnis.anfragen == 1
    assert list(wegwerf.iterdir()) == [], "der Wegwerf-Ordner muss weg sein"
    assert not befehl.systemdatei.exists(), "der Aufraeum-Pfad des Befehls muss weg sein"


def test_befehl_bekommt_den_systemtext_der_uebernahme_und_einen_leeren_bildordner(tmp_path: Path) -> None:
    from spaces.video.regie.uebernahme.modell import SYSTEM
    ergebnis, befehl, wegwerf = _messen(tmp_path, {"anfragen": [_anfrage(_koerper([READ]))]})
    assert ergebnis.bestanden
    ((system, bilder),) = befehl.aufrufe
    assert system == SYSTEM
    assert Path(bilder).parent.parent == wegwerf


def test_kind_laeuft_ohne_anmeldung_gegen_den_platzhalter(tmp_path: Path) -> None:
    bericht = tmp_path / "bericht.json"
    umgebung = {**os.environ, "ANTHROPIC_API_KEY": "echt-nicht-weitergeben", "ANTHROPIC_AUTH_TOKEN": "nein",
                "CLAUDE_CODE_OAUTH_TOKEN": "nein", "ANTHROPIC_MODEL": "nein", "CLAUDE_CODE_USE_BEDROCK": "1",
                "ANTHROPIC_BASE_URL": "http://192.0.2.1:9", "HTTPS_PROXY": "http://192.0.2.1:9",
                "CLAUDE_CONFIG_DIR": str(tmp_path / "echte-konfig")}
    ergebnis, _, wegwerf = _messen(tmp_path, {"bericht": str(bericht), "anfragen": [_anfrage(_koerper([READ]))]},
                                   umgebung=umgebung)
    assert ergebnis.bestanden
    gesehen = json.loads(bericht.read_text(encoding="utf-8"))
    werte = gesehen["umgebung"]
    assert werte["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    assert werte["ANTHROPIC_API_KEY"] == cli_messung.PLATZHALTER_SCHLUESSEL
    for name in ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_MODEL", "CLAUDE_CODE_USE_BEDROCK",
                 "HTTPS_PROXY"):
        assert werte[name] is None, name
    assert werte["DISABLE_TELEMETRY"] == "1" and werte["DISABLE_AUTOUPDATER"] == "1"
    assert werte["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    assert werte["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert Path(werte["CLAUDE_CONFIG_DIR"]).parent == Path(gesehen["cwd"]).parent
    assert gesehen["konfig_leer"] and gesehen["cwd_leer"]
    assert Path(gesehen["cwd"]).parent.parent == wegwerf
    assert gesehen["eingabe"]


def test_mit_echter_konfiguration_bleibt_config_dir_wie_es_ist(tmp_path: Path) -> None:
    bericht = tmp_path / "bericht.json"
    echte = tmp_path / "echte-konfig"
    umgebung = {**os.environ, "CLAUDE_CONFIG_DIR": str(echte)}
    ergebnis, _, _ = _messen(tmp_path, {"bericht": str(bericht), "anfragen": [_anfrage(_koerper([READ]))]},
                             umgebung=umgebung, konfig_leer=False)
    assert ergebnis.bestanden
    werte = json.loads(bericht.read_text(encoding="utf-8"))["umgebung"]
    assert werte["CLAUDE_CONFIG_DIR"] == str(echte)
    assert werte["ANTHROPIC_API_KEY"] == cli_messung.PLATZHALTER_SCHLUESSEL


# --- Nicht bestanden: was ankommt, ist mehr als das Lesen -------------------------------------------


def _ohne(eintrag: dict, schluessel: str) -> dict:
    return {k: v for k, v in eintrag.items() if k != schluessel}


ABWEICHUNGEN = {
    "mcp-werkzeug": _koerper([READ, {"name": "mcp__fremd__alles", "input_schema": {"type": "object"}}]),
    "werkzeugsuche": _koerper([READ, {"name": "ToolSearch", "input_schema": {"type": "object"}}]),
    "bash": _koerper([READ, {"name": "Bash", "input_schema": {"type": "object"}}]),
    "server-werkzeug": _koerper([READ, {"type": "web_search_20250305", "name": "web_search"}]),
    "read-mit-type": _koerper([{**READ, "type": "custom"}]),
    "read-doppelt": _koerper([READ, READ]),
    "platzhalter-doppelt": _koerper([READ, PLATZHALTER, PLATZHALTER]),
    "platzhalter-ohne-defer": _koerper([READ, _ohne(PLATZHALTER, "defer_loading")]),
    "platzhalter-defer-falsch": _koerper([READ, {**PLATZHALTER, "defer_loading": False}]),
    "platzhalter-defer-text": _koerper([READ, {**PLATZHALTER, "defer_loading": "true"}]),
    "platzhalter-mit-eigenschaft": _koerper([READ, {**PLATZHALTER, "input_schema": {
        "type": "object", "properties": {"befehl": {"type": "string"}}}}]),
    "platzhalter-mit-pflicht": _koerper([READ, {**PLATZHALTER, "input_schema": {
        "type": "object", "properties": {}, "required": ["befehl"]}}]),
    "platzhalter-offen": _koerper([READ, {**PLATZHALTER, "input_schema": {
        "type": "object", "properties": {}, "additionalProperties": True}}]),
    "platzhalter-ohne-schema": _koerper([READ, _ohne(PLATZHALTER, "input_schema")]),
    "platzhalter-mehr-felder": _koerper([READ, {**PLATZHALTER, "input_examples": [{"x": 1}]}]),
    "werkzeuge-kein-liste": _koerper({"Read": READ}),
    "werkzeug-kein-objekt": _koerper(["Read"]),
    "system-mcp": _koerper([READ], system="Du hast mcp__fremd__alles."),
    "system-bloecke-werkzeugsuche": _koerper([READ], system=[{"type": "text", "text": "Nutze ToolSearch."}]),
    "nachricht-mcp": _koerper([READ], nachrichten=[{"role": "user", "content": [
        {"type": "text", "text": "<available-deferred-tools>mcp__fremd__x</available-deferred-tools>"}]}]),
    "nachricht-tief": _koerper([READ], nachrichten=[{"role": "user", "content": "x",
                                                     "a": {"b": [{"c": "ToolSearch"}]}}]),
}


@pytest.mark.parametrize("koerper", list(ABWEICHUNGEN.values()), ids=list(ABWEICHUNGEN))
def test_mehr_als_lesen_besteht_nicht(tmp_path: Path, koerper: dict) -> None:
    ergebnis, befehl, wegwerf = _messen(tmp_path, {"anfragen": [_anfrage(koerper)]})
    assert not ergebnis.bestanden and ergebnis.satz == SATZ_WERKZEUGE
    assert list(wegwerf.iterdir()) == [] and not befehl.systemdatei.exists()


def test_eine_schlechte_unter_guten_reicht(tmp_path: Path) -> None:
    gut = _anfrage(_koerper([READ]))
    ergebnis, _, _ = _messen(tmp_path, {"anfragen": [gut, _anfrage(ABWEICHUNGEN["mcp-werkzeug"]), gut]})
    assert ergebnis.satz == SATZ_WERKZEUGE and ergebnis.anfragen == 3


def test_auch_die_zaehlung_der_zeichen_wird_geprueft(tmp_path: Path) -> None:
    zaehlen = {"pfad": "/v1/messages/count_tokens?beta=true"}
    ergebnis, _, _ = _messen(tmp_path, {"anfragen": [_anfrage(_koerper([READ])),
                                                     _anfrage(ABWEICHUNGEN["mcp-werkzeug"], **zaehlen)]})
    assert ergebnis.satz == SATZ_WERKZEUGE


# --- Nicht bestanden: nichts Lesbares -----------------------------------------------------------------


@pytest.mark.parametrize("plan", [
    {"anfragen": []},
    {"anfragen": [_anfrage(_koerper([READ]), pfad="/v1/messages/count_tokens?beta=true")]},
    {"anfragen": [{"roh": "das ist kein json"}]},
    {"anfragen": [{"roh": "[1, 2]"}]},
    {"anfragen": [_anfrage({"model": "x", "tools": [READ]})]},
    {"anfragen": [_anfrage(_koerper([READ]), ohne_laenge=True)]},
    {"anfragen": [_anfrage(_koerper([READ]))], "schlafen": 30},
], ids=["keine-anfrage", "nur-zaehlung", "kein-json", "kein-objekt", "ohne-nachrichten", "ohne-laenge",
        "zeitlimit"])
def test_ohne_lesbares_ergebnis_besteht_nicht(tmp_path: Path, plan: dict) -> None:
    ergebnis, befehl, wegwerf = _messen(tmp_path, plan, zeitlimit_s=5.0)
    assert not ergebnis.bestanden and ergebnis.satz == SATZ_MESSUNG
    assert list(wegwerf.iterdir()) == [] and not befehl.systemdatei.exists()


def test_zu_grosse_anfrage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_messung, "ANFRAGE_MAX", 200)
    ergebnis, _, _ = _messen(tmp_path, {"anfragen": [_anfrage(_koerper([READ], system="x" * 500))]})
    assert ergebnis.satz == SATZ_MESSUNG


def test_zeitlimit_beendet_den_ganzen_baum(tmp_path: Path) -> None:
    import psutil

    kind = tmp_path / "kind.pid"
    ergebnis, _, wegwerf = _messen(tmp_path, {"kind": str(kind), "schlafen": 30,
                                              "anfragen": [_anfrage(_koerper([READ]))]}, zeitlimit_s=4.0)
    assert ergebnis.satz == SATZ_MESSUNG
    pid = int(kind.read_text(encoding="utf-8"))
    ende = time.monotonic() + 10
    while psutil.pid_exists(pid) and time.monotonic() < ende:
        time.sleep(0.2)
    lebt = psutil.pid_exists(pid)
    if lebt:
        psutil.Process(pid).kill()
    assert not lebt, "das Kind der CLI lebt nach dem Zeitlimit weiter"
    assert list(wegwerf.iterdir()) == []


def test_ende_ungleich_null_mit_guten_anfragen_besteht(tmp_path: Path) -> None:
    ergebnis, _, _ = _messen(tmp_path, {"anfragen": [_anfrage(_koerper([READ]))], "ende": 1})
    assert ergebnis.bestanden


def test_befehl_scheitert(tmp_path: Path) -> None:
    wegwerf = tmp_path / "wegwerf"
    wegwerf.mkdir()

    def kaputt(system: str, bilder: str) -> TuerBefehl:
        raise RuntimeError("no Claude Code CLI found (set CLAUDE_CODE_CLI) geheim")

    ergebnis = messen(kaputt, ordner=str(wegwerf))
    assert ergebnis.satz == SATZ_BEFEHL and "geheim" not in ergebnis.satz
    assert list(wegwerf.iterdir()) == []


def test_ohne_befehl_startet_nichts() -> None:
    assert messen(None).satz == SATZ_BEFEHL


def test_start_scheitert(tmp_path: Path) -> None:
    wegwerf = tmp_path / "wegwerf"
    wegwerf.mkdir()
    systemdatei = tmp_path / "system.txt"

    def fehlt(system: str, bilder: str) -> TuerBefehl:
        systemdatei.write_text(system, encoding="utf-8")
        return TuerBefehl(argv=[str(tmp_path / "gibt-es-nicht.exe")], umgebung=dict(os.environ),
                          aufraeumen=(str(systemdatei),))

    ergebnis = messen(fehlt, ordner=str(wegwerf))
    assert ergebnis.satz == SATZ_MESSUNG
    assert list(wegwerf.iterdir()) == [] and not systemdatei.exists()


def test_saetze_sind_fest() -> None:
    for satz in (SATZ_BEFEHL, SATZ_MESSUNG, SATZ_WERKZEUGE):
        assert satz.endswith("die Übernahme wartet.")


# --- Merken im laufenden Prozess (B) -----------------------------------------------------------------


class _Zaehler:
    def __init__(self, satz: str | None = None) -> None:
        self.satz, self.aufrufe = satz, 0

    def __call__(self, argv: list[str], umgebung: dict, arbeit: Path, konfig: Path | None,
                 zeitlimit_s: float) -> cli_messung.Ergebnis:
        self.aufrufe += 1
        return cli_messung.Ergebnis(self.satz, 1)


def _merken(tmp_path: Path, lauf: _Zaehler, merk: dict, uhr: list[float]) -> cli_messung.Ergebnis:
    cli = tmp_path / "claude.exe"

    def befehl(system: str, bilder: str) -> TuerBefehl:
        return TuerBefehl(argv=[str(cli), "-p"], umgebung={})

    return messen(befehl, merkliste=merk, uhr=lambda: uhr[0], lauf=lauf, ordner=str(tmp_path))


def test_bestanden_gilt_sechs_stunden_fuer_dieselbe_datei(tmp_path: Path) -> None:
    (tmp_path / "claude.exe").write_bytes(b"eins")
    lauf, merk, uhr = _Zaehler(), {}, [1000.0]
    assert _merken(tmp_path, lauf, merk, uhr).bestanden and lauf.aufrufe == 1
    uhr[0] += cli_messung.GILT_S - 1
    ergebnis = _merken(tmp_path, lauf, merk, uhr)
    assert ergebnis.bestanden and ergebnis.gemerkt and lauf.aufrufe == 1
    uhr[0] += 2
    assert _merken(tmp_path, lauf, merk, uhr).bestanden and lauf.aufrufe == 2


def test_geaenderte_cli_wird_neu_gemessen(tmp_path: Path) -> None:
    cli = tmp_path / "claude.exe"
    cli.write_bytes(b"eins")
    lauf, merk, uhr = _Zaehler(), {}, [1000.0]
    _merken(tmp_path, lauf, merk, uhr)
    cli.write_bytes(b"zwei, laenger")                                   # neue Groesse
    _merken(tmp_path, lauf, merk, uhr)
    assert lauf.aufrufe == 2
    stand = cli.stat()
    os.utime(cli, ns=(stand.st_atime_ns, stand.st_mtime_ns + 5_000_000_000))   # neue Aenderungszeit
    _merken(tmp_path, lauf, merk, uhr)
    assert lauf.aufrufe == 3
    _merken(tmp_path, lauf, merk, uhr)
    assert lauf.aufrufe == 3


def test_nicht_bestanden_wird_nie_gemerkt(tmp_path: Path) -> None:
    (tmp_path / "claude.exe").write_bytes(b"eins")
    lauf, merk, uhr = _Zaehler(SATZ_WERKZEUGE), {}, [1000.0]
    assert _merken(tmp_path, lauf, merk, uhr).satz == SATZ_WERKZEUGE
    assert _merken(tmp_path, lauf, merk, uhr).satz == SATZ_WERKZEUGE
    assert lauf.aufrufe == 2 and merk == {}


def test_ohne_lesbare_cli_datei_wird_nicht_gemerkt(tmp_path: Path) -> None:
    lauf, merk, uhr = _Zaehler(), {}, [1000.0]                          # claude.exe gibt es nicht
    _merken(tmp_path, lauf, merk, uhr)
    _merken(tmp_path, lauf, merk, uhr)
    assert lauf.aufrufe == 2 and merk == {}


def test_im_arbeiter_mit_der_merkliste_des_prozesses(monkeypatch: pytest.MonkeyPatch) -> None:
    gesehen: list[dict] = []

    def fake(befehl: object, **benannt: Any) -> cli_messung.Ergebnis:
        gesehen.append({"befehl": befehl, **benannt})
        return cli_messung.Ergebnis(SATZ_MESSUNG)

    monkeypatch.setattr(cli_messung, "messen", fake)
    befehl = Befehl.__call__
    assert cli_messung.im_arbeiter_pruefen(befehl) == SATZ_MESSUNG
    (aufruf,) = gesehen
    assert aufruf["befehl"] is befehl and aufruf["merkliste"] is cli_messung.IM_PROZESS
    assert aufruf.get("konfig_leer", True) is True


def test_uebernahme_importiert_nichts_aus_marketing_und_fragt_nie_mcp_list() -> None:
    import ast

    ordner = Path(cli_messung.__file__).resolve().parent
    for datei in sorted(ordner.glob("*.py")):
        text = datei.read_text(encoding="utf-8")
        assert "mcp list" not in text and '"mcp", "list"' not in text, datei.name
        for knoten in ast.walk(ast.parse(text)):
            if isinstance(knoten, ast.Import):
                namen = [teil.name for teil in knoten.names]
            elif isinstance(knoten, ast.ImportFrom):
                namen = [knoten.module or ""]
            else:
                continue
            assert not any("marketing" in name for name in namen), datei.name

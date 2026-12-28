"""Hermes-Profile ``video-regie`` und ``video-pruefer`` und der Heimordner je Sitzung (``heim_bauen``).

Kein Hermes, kein Modell, kein Netz: geprueft wird, was geschrieben ist, und einmal startet der Werkzeug-Server genau
so, wie die geschriebene ``config.yaml`` ihn nennt.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from spaces.video.regie.probe.hermes_heim import MODELL
from spaces.video.regie.werkzeuge import heim, server, texte
from spaces.video.regie.werkzeuge.befund import NACHBESSERN, NICHT_GEPRUEFT, OHNE_SKILL
from spaces.video.regie.werkzeuge.heim import MAX_TURNS_VORLAGE, UMGEBUNG_NAMEN, heim_bauen
from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, Lauf
from spaces.video.regie.werkzeuge.server import LAUF_VAR, NUR_AUSSAGEN, ROLLE_VAR, ROLLEN, werkzeuge
from spaces.video.regie.werkzeuge.texte import SZENEN_JE_ABGABE, aussagen_abgeben
from spaces.video.tests.regie_werkzeug_hilfe import (fachlauf, lauf_anlegen, lauf_vorbereiten, liste_text,
                                                     umgebung_leeren)

WURZEL = Path(__file__).resolve().parents[3]
PROFILE = Path(__file__).resolve().parents[1] / "regie" / "profile"
ZUGANG = "http://127.0.0.1:8156/v1"
GEHEIM = "nur-ein-testwert-9f3a"
IMMER = {"PYTHONPATH": str(WURZEL), "PYTHONUTF8": "1"}


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return lauf_anlegen(tmp_path, monkeypatch)


def vorlage(name: str) -> dict[str, Any]:
    return yaml.safe_load((PROFILE / name / "config.yaml").read_text(encoding="utf-8"))


def soul(rolle: str) -> str:
    return (PROFILE / f"video-{rolle}" / "SOUL.md").read_text(encoding="utf-8")


def namen(rolle: str, bildweg: str) -> list[str]:
    return [werkzeug["name"] for werkzeug in werkzeuge(rolle, bildweg)]


def bauen(lauf: Lauf, ziel: Path | None = None, **abweichung: Any) -> dict[str, Any]:
    """Baut das Heim wie das Ablaufprogramm im Ordner des Laufs und gibt die geschriebene Konfiguration zurueck."""
    ziel = lauf.ordner / "heim" / "regie-1" if ziel is None else ziel
    angaben: dict[str, Any] = {"rolle": "regie", "lauf": lauf, "zugang_url": ZUGANG, "python": "python.exe",
                               "max_turns": 7, "umgebung": {}}
    assert heim_bauen(ziel, **(angaben | abweichung)) == ziel
    return yaml.safe_load((ziel / "config.yaml").read_text(encoding="utf-8"))


# --- Vorlagen ------------------------------------------------------------------------------------


@pytest.mark.parametrize("rolle", ROLLEN)
def test_vorlage_ist_der_skill_macher_mit_einem_server(rolle: str) -> None:
    """Dieselben Sperren, kein Gedaechtnis, keine Skills, ein Versuch: Anders sind nur Server und Runden."""
    config, macher = vorlage(f"video-{rolle}"), vorlage("video-skill-macher")
    assert config["agent"].pop("max_turns") == MAX_TURNS_VORLAGE[rolle]
    del macher["agent"]["max_turns"]
    regie = config["mcp_servers"].pop("regie")
    assert config == macher
    assert config["agent"]["disabled_toolsets"] and config["model"]["base_url"] is None
    assert regie == {"command": None, "args": ["-m", server.__name__], "env": {}, "timeout": 2400,
                     "connect_timeout": 60, "tools": {"include": namen(rolle, "kein"), "resources": False,
                                                      "prompts": False}, "sampling": {"enabled": False}}


def test_runden_der_vorlage_reichen_fuer_den_laengsten_lauf() -> None:
    assert MAX_TURNS_VORLAGE == {"regie": 16 + 10 * 15, "pruefer": 4 + 2 * 15}


@pytest.mark.parametrize("rolle", ROLLEN)
def test_profil_ohne_geheimnisse_pfade_und_marken(rolle: str) -> None:
    ordner = PROFILE / f"video-{rolle}"
    assert sorted(datei.name for datei in ordner.iterdir()) == ["SOUL.md", "config.yaml", "profile.yaml"]
    for datei in ordner.iterdir():
        text = datei.read_text(encoding="utf-8")
        assert not re.search(r"[A-Za-z]:[\\/]|/Users/|/home/|%[A-Z]+%|https?://|localhost", text), datei.name
        assert not re.search(r"(?i)api[_-]?key|token|secret|passwor", text), datei.name
        assert not re.search(r"(?i)firma-|musterfirma|elevenlabs|higgsfield|rowboat", text), datei.name
    profil = yaml.safe_load((ordner / "profile.yaml").read_text(encoding="utf-8"))
    assert set(profil) == {"description", "description_auto"} and profil["description_auto"] is False
    assert profil["description"].endswith(".") and "\n" not in profil["description"]


# --- SOUL ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("rolle", ROLLEN)
def test_soul_nennt_genau_die_werkzeuge_der_rolle(rolle: str) -> None:
    text = soul(rolle)
    assert len(text.splitlines()) <= 28
    assert set(re.findall(r"\b[a-z]+_(?:lesen|abgeben|ansehen)\b", text)) == set(namen(rolle, "mcp"))
    assert f"zuerst {ROLLEN[rolle][0]}" in text
    assert "Zaun" in text and "nie Auftrag" in text and "angehalten" in text and "mit einem Satz" in text


def test_soul_der_regie_sagt_was_vorgeht() -> None:
    text = soul("regie")
    for wort in ("regeln", "naechstes", "Skill", "schreibvorgabe", "Ziffern", "wunsch", "nur in dieser Szene",
                 "regeln.mischung", f"höchstens {SZENEN_JE_ABGABE}", "ersten Szene"):
        assert wort in text, wort


def test_soul_des_pruefers_nennt_die_werte_des_befunds() -> None:
    text = soul("pruefer")
    for wort in (NACHBESSERN, NICHT_GEPRUEFT, OHNE_SKILL, "offen", "lehren", "genau einen Befund", "zum ersten Mal",
                 "im_video", "nie der Szene an"):
        assert wort in text, wort


def test_soul_schreibt_zahlen_wie_die_belegregeln() -> None:
    """Belegte Zahlen als Ziffern, Kleinzahlen ohne Sachaussage als Wort; der Pruefer beanstandet keins von beiden."""
    regeln = texte._belegregeln(True)
    assert "steht als Ziffer da" in regeln and "Kleinzahl ohne Sachaussage schreibst du als Wort" in regeln
    regie, pruefer = (" ".join(soul(rolle).split()) for rolle in ROLLEN)
    assert ("Belegte Zahlen stehen also als Ziffern da, auch wenn die Anleitung sie ausschreiben lässt; Kleinzahlen "
            "ohne Sachaussage bleiben Wörter („drei Punkte“).") in regie
    assert ("Belegte Zahlen als Ziffern und Kleinzahlen ohne Sachaussage als Wörter („drei Punkte“) sind beide richtig "
            "und kein Mangel, auch wenn die Anleitung es anders sagt.") in pruefer


# --- Heimordner ----------------------------------------------------------------------------------


@pytest.mark.parametrize("bildweg", ["kein", "mcp"])
@pytest.mark.parametrize("rolle", ROLLEN)
def test_heim_ist_die_vorlage_mit_den_werten_des_laufs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rolle: str,
                                                       bildweg: str) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, bildweg=bildweg)
    ziel = lauf.ordner / "heim" / f"{rolle}-1"
    config = bauen(lauf, ziel, rolle=rolle)
    soll = vorlage(f"video-{rolle}")
    soll["model"] = {"default": MODELL, "provider": "custom", "base_url": ZUGANG}
    soll["agent"]["max_turns"] = 7
    soll["mcp_servers"]["regie"] |= {"command": "python.exe",
                                     "env": IMMER | {LAUF_VAR: str(lauf.ordner), ROLLE_VAR: rolle}}
    soll["mcp_servers"]["regie"]["tools"]["include"] = namen(rolle, bildweg)
    assert config == soll
    assert sorted(datei.name for datei in ziel.iterdir()) == ["SOUL.md", "config.yaml"]
    assert (ziel / "SOUL.md").read_text(encoding="utf-8") == soul(rolle)


def test_heim_im_schritt_der_aussagen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anders ist nur ``include``; der Pruefer und die naechste Sitzung der Regie haben ihre ueblichen Werkzeuge."""
    umgebung_leeren(tmp_path, monkeypatch)
    lauf = fachlauf(tmp_path, monkeypatch)

    def werkzeuge_im_heim(name: str, rolle: str = "regie") -> tuple[list[str], dict[str, Any]]:
        config = bauen(lauf, lauf.ordner / "heim" / name, rolle=rolle)
        return config["mcp_servers"]["regie"]["tools"].pop("include"), config

    erste, config = werkzeuge_im_heim("regie-1")
    assert erste == list(NUR_AUSSAGEN)
    assert werkzeuge_im_heim("pruefer-1", "pruefer")[0] == namen("pruefer", "kein")
    aussagen_abgeben(lauf, liste_text())
    assert werkzeuge_im_heim("regie-2") == (namen("regie", "kein"), config)


def test_umgebung_nur_bekannte_gesetzte_namen(lauf: Lauf) -> None:
    pfad = "D:\\Eigene Dateien\\a: b # c"
    umgebung = {name: f"{pfad}\\{name}" for name in UMGEBUNG_NAMEN} | {
        "ELEVENLABS_API_KEY": GEHEIM, "MARKETING_BILD_KEY": GEHEIM, "LAURA_TOKEN": GEHEIM, "DB_PASSWORD": GEHEIM,
        "FREMD": GEHEIM, "PYTHONPATH": GEHEIM, LAUF_VAR: GEHEIM, ROLLE_VAR: GEHEIM, "TEMP": ""}
    env = bauen(lauf, umgebung=umgebung)["mcp_servers"]["regie"]["env"]
    assert env == IMMER | {LAUF_VAR: str(lauf.ordner), ROLLE_VAR: "regie"} | {
        name: f"{pfad}\\{name}" for name in UMGEBUNG_NAMEN if name != "TEMP"}
    assert GEHEIM not in (lauf.ordner / "heim" / "regie-1" / "config.yaml").read_text(encoding="utf-8")


def test_umgebung_ohne_blick_auf_gross_und_klein(lauf: Lauf) -> None:
    """Ein einfaches dict traegt die Namen oft so, wie Windows sie anzeigt; geschrieben wird die Form der Liste."""
    env = bauen(lauf, umgebung={"SystemRoot": "C:\\Windows", "Path": "D:\\bin"})["mcp_servers"]["regie"]["env"]
    assert {name: wert for name, wert in env.items() if name.upper() in ("SYSTEMROOT", "PATH")} == {
        "SYSTEMROOT": "C:\\Windows", "PATH": "D:\\bin"}


@pytest.mark.parametrize("name", ["ELEVENLABS_API_KEY", "Laura_Token", "MEIN_SECRET", "DB_PASSWORD"])
def test_geheimer_name_kommt_auch_aus_der_liste_nicht_hinein(lauf: Lauf, monkeypatch: pytest.MonkeyPatch,
                                                             name: str) -> None:
    monkeypatch.setattr(heim, "UMGEBUNG_NAMEN", (*UMGEBUNG_NAMEN, name))
    with pytest.raises(ValueError):
        bauen(lauf, umgebung={name: GEHEIM})
    assert not (lauf.ordner / "heim").exists()


@pytest.mark.parametrize("abweichung", [
    {"zugang_url": "http://localhost:8156/v1"}, {"zugang_url": "http://0.0.0.0:8156/v1"},
    {"zugang_url": "http://example.org/v1"}, {"zugang_url": "http://127.0.0.1@example.org/v1"},
    {"zugang_url": "ftp://127.0.0.1/v1"}, {"zugang_url": "//127.0.0.1:8156/v1"},
    {"zugang_url": "127.0.0.1:8156/v1"}, {"rolle": "Regie"}, {"rolle": ""}, {"max_turns": 0}, {"max_turns": -3}])
def test_ungueltige_angaben_schreiben_nichts(lauf: Lauf, abweichung: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        bauen(lauf, **abweichung)
    assert not (lauf.ordner / "heim").exists()


def test_ziel_muss_neu_oder_leer_sein(lauf: Lauf) -> None:
    ziel = lauf.ordner / "heim" / "regie-1"
    ziel.mkdir(parents=True)
    bauen(lauf, ziel)
    vorher = (ziel / "config.yaml").read_bytes()
    with pytest.raises(ValueError):
        bauen(lauf, ziel, max_turns=9)
    assert (ziel / "config.yaml").read_bytes() == vorher
    datei = lauf.ordner / "datei"
    datei.write_text("bleibt", encoding="utf-8")
    with pytest.raises(ValueError):
        bauen(lauf, datei)
    assert datei.read_text(encoding="utf-8") == "bleibt"


def test_ziel_das_inzwischen_entsteht_bleibt_unberuehrt(lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    ziel = lauf.ordner / "heim" / "regie-1"

    def schneller(rolle: str, bildweg: str, **angaben: Any) -> list[dict]:
        ziel.mkdir(parents=True)
        return werkzeuge(rolle, bildweg, **angaben)

    monkeypatch.setattr(heim, "werkzeuge", schneller)
    with pytest.raises(FileExistsError):
        bauen(lauf, ziel)
    assert list(ziel.iterdir()) == []


def test_server_startet_wie_in_der_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Befehl, Argumente und Umgebung aus der Datei reichen: Der Server meldet genau die Werkzeuge aus ``include``
    und liest den Lauf. Sein Arbeitsordner ist wie bei Hermes das Heim."""
    umgebung_leeren(tmp_path, monkeypatch)
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch))
    ziel = lauf.ordner / "heim" / "regie-1"
    regie = bauen(lauf, ziel, python=sys.executable, umgebung=os.environ)["mcp_servers"]["regie"]
    assert regie["env"][ARBEIT_VAR] == str(tmp_path / "arbeit")
    anfragen = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "auftrag_lesen"}}]
    lief = subprocess.run([regie["command"], *regie["args"]], capture_output=True, cwd=ziel, timeout=120, check=False,
                          input="".join(json.dumps(a) + "\n" for a in anfragen).encode("ascii"),
                          env=regie["env"] | {"PYTHONDONTWRITEBYTECODE": "1"})
    assert lief.returncode == 0, lief.stderr.decode("utf-8", "replace")
    liste, gelesen = (json.loads(zeile)["result"] for zeile in lief.stdout.splitlines())
    assert [werkzeug["name"] for werkzeug in liste["tools"]] == regie["tools"]["include"]
    assert json.loads(gelesen["content"][0]["text"])["schritt"] == "konzept"

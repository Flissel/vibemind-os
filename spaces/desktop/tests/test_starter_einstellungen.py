"""Einstellungen des Starters: jedes Feld mit gutem und schlechtem Wert, dazu die Prüfung der Installation."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from spaces.desktop.sprache.einstellungen import EinstellungsFehler
from spaces.desktop.starter.einstellungen import Einstellungen, installation, laden

SCHLUESSEL = "k" * 31 + "Z"          # 32 Zeichen, gerade lang genug
STARTER, GEHIRN = "VIBEMIND_DESKTOP_STARTER_PORT", "VIBEMIND_DESKTOP_FREEFALL_PORT"
EXE, ABO = "VIBEMIND_DESKTOP_FREEFALL_EXE", "VIBEMIND_DESKTOP_FREEFALL_ABO_URL"
MODELL, RUNDEN = "VIBEMIND_DESKTOP_FREEFALL_MODELL", "VIBEMIND_DESKTOP_FREEFALL_RUNDEN"


def _abgelehnt(umgebung: dict[str, str], *namen: str) -> None:
    """Die Meldung nennt jeden Namen aus ``namen`` und keinen Wert aus ``umgebung``."""
    with pytest.raises(EinstellungsFehler) as fehler:
        laden(umgebung)
    meldung = str(fehler.value)
    assert all(name in meldung for name in namen)
    for wert in umgebung.values():       # als ganzes Wort: „0“ steckt auch in „30“
        assert not re.search(rf"(?<!\w){re.escape(wert)}(?!\w)", meldung)


def test_vorgaben_ohne_jede_angabe():
    assert laden({}) == Einstellungen(
        port=8183, gehirn_port=8184, exe=None, abo_url="", modell="sonnet", runden=10, schluessel="")


def test_ohne_umgebung_gilt_die_des_prozesses(monkeypatch):
    for name in (GEHIRN, EXE, ABO, MODELL, RUNDEN, "VIBEMIND_SPRACHE_SCHLUESSEL_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(STARTER, "8190")
    assert laden().port == 8190


def test_leere_angaben_sind_keine_angaben():
    namen = (STARTER, GEHIRN, EXE, ABO, MODELL, RUNDEN, "VIBEMIND_SPRACHE_SCHLUESSEL", "VIBEMIND_SPRACHE_SCHLUESSEL_FILE")
    assert laden(dict.fromkeys(namen, " ")) == laden({})


@pytest.mark.parametrize("name, feld", [(STARTER, "port"), (GEHIRN, "gehirn_port")])
@pytest.mark.parametrize("wert, port", [("1024", 1024), (" 9000 ", 9000), ("65535", 65535)])
def test_port_gut(name, feld, wert, port):
    assert getattr(laden({name: wert}), feld) == port


@pytest.mark.parametrize("name", [STARTER, GEHIRN])
@pytest.mark.parametrize("wert", ["1023", "65536", "8765", "8766", "0", "-8183", "abc", "81.83", "8_183", "²", "99999999"])
def test_port_schlecht(name, wert):
    _abgelehnt({name: wert}, name)


@pytest.mark.parametrize("umgebung", [{STARTER: "9000", GEHIRN: "9000"}, {STARTER: "8184"}, {GEHIRN: "8183"}])
def test_beide_ports_muessen_verschieden_sein(umgebung):
    _abgelehnt(umgebung, STARTER, GEHIRN)


def test_exe_gut(tmp_path):
    """Ob es die Datei gibt, sagt erst ``installation``: Der Dienst startet auch ohne das Programm."""
    exe = tmp_path / "bin" / "freefall-windows.exe"
    assert laden({EXE: f" {exe} "}).exe == exe


@pytest.mark.parametrize("wert", ["freefall-windows.exe", "bin/freefall-windows.exe", "../freefall-windows.exe",
                                  "C:freefall-windows.exe"])
def test_exe_muss_absolut_sein(wert):
    _abgelehnt({EXE: wert}, EXE, "Laufwerk", "Netzwerkpfad")


def test_auch_ein_netzwerkpfad_ist_vollstaendig():
    wert = r"\\rechner.invalid\freigabe\bin\freefall-windows.exe"
    assert str(laden({EXE: wert}).exe) == wert


@pytest.mark.parametrize("wert", ["http://127.0.0.1:1/v1", "http://127.0.0.1:8099/v1", "http://127.0.0.1:65535/v1"])
def test_abo_url_gut(wert):
    assert laden({ABO: wert}).abo_url == wert


@pytest.mark.parametrize("wert", [
    "https://127.0.0.1:8099/v1", "http://192.0.2.7:8099/v1", "http://example.invalid:8099/v1",
    "http://localhost:8099/v1", "http://nutzer:geheim@127.0.0.1:8099/v1", "http://127.0.0.1:8099@example.invalid/v1",
    "http://127.0.0.1/v1", "http://127.0.0.1:/v1", "http://127.0.0.1:0/v1", "http://127.0.0.1:65536/v1",
    "http://127.0.0.1:8099", "http://127.0.0.1:8099/v1/", "http://127.0.0.1:8099/v1?a=1", "http://127.0.0.1:8099/v2",
    "http://127.0.0.1:8099/v1\n/x", "127.0.0.1:8099/v1", "http://127.0.0.1:²/v1",
])
def test_abo_url_schlecht(wert):
    _abgelehnt({ABO: wert}, ABO)


@pytest.mark.parametrize("wert", ["sonnet", "a", "Modell_1.5-klein", "m" * 60])
def test_modell_gut(wert):
    assert laden({MODELL: wert}).modell == wert


@pytest.mark.parametrize("wert", ["m" * 61, "fremd/modell", "a:b", "zwei worte", "größe", "sonnet\nx"])
def test_modell_schlecht(wert):
    _abgelehnt({MODELL: wert}, MODELL)


@pytest.mark.parametrize("wert, runden", [("1", 1), ("10", 10), ("30", 30)])
def test_runden_gut(wert, runden):
    assert laden({RUNDEN: wert}).runden == runden


@pytest.mark.parametrize("wert", ["0", "31", "-1", "1.5", "viele", "²", "100"])
def test_runden_schlecht(wert):
    _abgelehnt({RUNDEN: wert}, RUNDEN)


def test_der_schluessel_ist_der_des_sprachdienstes(tmp_path):
    """Gelesen von derselben Funktion: Die Datei geht vor, ein zu kurzer gilt nicht."""
    datei = tmp_path / "schluessel"
    datei.write_text(SCHLUESSEL + "\n", encoding="utf-8")
    assert laden({"VIBEMIND_SPRACHE_SCHLUESSEL": f" {SCHLUESSEL}\n"}).schluessel == SCHLUESSEL
    assert laden({"VIBEMIND_SPRACHE_SCHLUESSEL_FILE": f" {datei} ",
                  "VIBEMIND_SPRACHE_SCHLUESSEL": "u" * 40}).schluessel == SCHLUESSEL
    assert laden({"VIBEMIND_SPRACHE_SCHLUESSEL": "k" * 31}).schluessel == ""


def test_die_darstellung_zeigt_den_schluessel_nicht():
    e = laden({"VIBEMIND_SPRACHE_SCHLUESSEL": SCHLUESSEL})
    assert e.schluessel == SCHLUESSEL
    assert SCHLUESSEL not in repr(e) and SCHLUESSEL not in str(e)


def _anlegen(pfad: Path) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(b"")
    return pfad


def test_installation_ohne_programm(tmp_path):
    ordner = tmp_path / "ordner" / "freefall-windows.exe"
    ordner.mkdir(parents=True)
    for exe in (None, tmp_path / "bin" / "freefall-windows.exe", ordner):
        assert installation(exe) == "zweiter_nicht_eingerichtet"


def test_installation_mit_anderem_programm(tmp_path):
    """Auch wenn sonst alles da ist: Gestartet wird nur das eine Programm."""
    _anlegen(tmp_path / "brain" / "python" / "python.exe")
    assert installation(_anlegen(tmp_path / "bin" / "anderes.exe")) == "zweiter_nicht_eingerichtet"


def test_installation_ohne_mitgeliefertes_gehirn(tmp_path):
    exe = _anlegen(tmp_path / "bin" / "freefall-windows.exe")
    assert installation(exe) == "zweiter_unvollstaendig"
    (tmp_path / "brain" / "python" / "python.exe").mkdir(parents=True)       # ein Ordner ist kein Programm
    assert installation(exe) == "zweiter_unvollstaendig"


def test_installation_vollstaendig(tmp_path):
    _anlegen(tmp_path / "brain" / "python" / "python.exe")
    assert installation(_anlegen(tmp_path / "bin" / "freefall-windows.exe")) is None

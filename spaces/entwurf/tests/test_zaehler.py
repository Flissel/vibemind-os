"""Tageszaehler: laedt das Zaehlmodul aus der Umgebung und sperrt im Zweifel. Hier zaehlt nur ein Ersatz-Modul."""
from __future__ import annotations

import json
import sys

import pytest

from spaces.entwurf import zaehler

# Wie das echte Modul: @dataclass braucht den Eintrag in sys.modules, sonst scheitert das Laden.
ERSATZ = '''
from __future__ import annotations
import json
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Entscheidung:
    erlaubt: bool
    grund: str
    agent: str
    heute: int = 0

def _schreiben(*zeile):
    with open(Path(__file__).with_name("rufe.jsonl"), "a", encoding="utf-8") as datei:
        datei.write(json.dumps(zeile) + "\\n")

def pruefen(agent, *, jetzt=None, umgebung=None):
    _schreiben("pruefen", agent)
    return Entscheidung({erlaubt!r}, {grund!r}, agent)

def buchen(agent, ergebnis, dauer_s, *, jetzt=None, umgebung=None):
    _schreiben("buchen", agent, ergebnis, dauer_s)
'''


@pytest.fixture
def modul(tmp_path, monkeypatch):
    """Legt ein Zaehlmodul an, traegt es in die Umgebung ein und gibt eine Funktion fuer seine Aufrufe zurueck."""
    def anlegen(quelle: str):
        pfad = tmp_path / "ersatz_zaehler.py"
        pfad.write_text(quelle, encoding="utf-8")
        monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(pfad))
        rufe = tmp_path / "rufe.jsonl"
        return lambda: [json.loads(z) for z in rufe.read_text("utf-8").splitlines()] if rufe.exists() else []
    return anlegen


def ersatz(erlaubt: object = True, grund: str = "ok") -> str:
    return ERSATZ.replace("{erlaubt!r}", repr(erlaubt)).replace("{grund!r}", repr(grund))


def test_erlaubt_und_agent_ist_fest(modul, monkeypatch):
    rufe = modul(ersatz())
    monkeypatch.setenv("VIBEMIND_AGENT", "jemand-anders")
    assert zaehler.pruefen() == (True, "ok")
    zaehler.buchen("ok", 1.5)
    assert rufe() == [["pruefen", "entwurf"], ["buchen", "entwurf", "ok", 1.5]]


def test_abgelehnt(modul):
    rufe = modul(ersatz(False, "tagesgrenze"))
    assert zaehler.pruefen() == (False, "tagesgrenze")
    assert rufe() == [["pruefen", "entwurf"]]


@pytest.mark.parametrize("wert", ["false", 1, None])
def test_nur_ein_echtes_ja_erlaubt(modul, wert):
    modul(ersatz(wert))
    assert zaehler.pruefen()[0] is False


@pytest.mark.parametrize("wert", [None, "", "   "])
def test_ohne_modul_gesperrt(monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv("VIBEMIND_BUDGET_MODUL", raising=False)
    else:
        monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", wert)
    assert zaehler.pruefen() == (False, "waechter_fehler")
    zaehler.buchen("ok", 1.0)


@pytest.mark.parametrize("name", ["fehlt.py", "", "text.txt"])
def test_modul_ins_leere_gesperrt(tmp_path, monkeypatch, name):
    (tmp_path / "text.txt").write_text("x", "utf-8")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(tmp_path / name))
    assert zaehler.pruefen() == (False, "waechter_fehler")


@pytest.mark.parametrize("quelle", [
    "raise RuntimeError('geheimer Text')",
    "das ist kein Python",
    "",
    "def pruefen(agent): raise OSError('geheimer Text')",
    "def pruefen(agent): return None",
])
def test_kaputtes_modul_sperrt_und_loggt_nur_die_klasse(modul, caplog, quelle):
    modul(quelle)
    assert zaehler.pruefen() == (False, "waechter_fehler")
    assert len(caplog.records) == 1
    assert "geheimer Text" not in caplog.text


def test_gescheitertes_laden_bleibt_nicht_haengen(modul, tmp_path):
    modul("raise RuntimeError")
    assert zaehler.pruefen() == (False, "waechter_fehler")
    assert not [m for m in sys.modules.values() if getattr(m, "__file__", None) == str(tmp_path / "ersatz_zaehler.py")]
    modul(ersatz())
    assert zaehler.pruefen() == (True, "ok")


def test_buchen_wirft_nie(modul, caplog):
    modul("def buchen(agent, ergebnis, dauer_s): raise OSError('geheimer Text')")
    zaehler.buchen("fehler", 2.0)
    assert len(caplog.records) == 1
    assert "geheimer Text" not in caplog.text


def test_satz():
    assert zaehler.satz("tagesgrenze") == "Tagesgrenze erreicht"
    assert zaehler.satz("irgendwas") == "Der Tageszähler lehnt ab"
    alle = {zaehler.satz(g) for g in ("tagesgrenze", "not_aus", "unbekannter_agent", "waechter_fehler", "irgendwas")}
    assert len(alle) == 5

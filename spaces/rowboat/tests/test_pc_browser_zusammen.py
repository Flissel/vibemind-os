"""Dienst und Erlaubnis-Stelle der Browser-Brücke zusammen (pc_browser.py mit pcb_erlaubnis.py).

Echte ``Erlaubnis`` mit einem ``fragen``-Platzhalter (Antworten der Reihe nach, merkt sich jede Anfrage) und
eingespeister Uhr, echter ``Dienst``, Platzhalter-Kind ``pc_browser_platzhalter.py`` und Platzhalter-Auflöser. Kein
Fenster, kein Netz, kein echtes Browser-Programm.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

from pc_browser import Dienst  # noqa: E402
from pcb_erlaubnis import Anfrage, Erlaubnis  # noqa: E402
from pcb_kind import Kind  # noqa: E402

PLATZHALTER = Path(__file__).resolve().parent / "pc_browser_platzhalter.py"
OEFFENTLICH = "93.184.216.34"
GA, GB = "goto https://example.org", "goto https://example.com"
HA, HB = "example.org", "example.com"


class Frager:
    """Gibt die Antworten der Reihe nach; merkt sich jede Anfrage. Fehlt eine Antwort, ist das ein Testfehler."""

    def __init__(self, *antworten: str) -> None:
        self.antworten = list(antworten)
        self.anfragen: list[Anfrage] = []

    def __call__(self, anfrage: Anfrage) -> str:
        self.anfragen.append(anfrage)
        assert self.antworten, "unerwartete Frage am PC"
        return self.antworten.pop(0)


class Uhr:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


_GESTARTET: list[Dienst] = []


@pytest.fixture(autouse=True)
def _dienste_stoppen():
    yield
    while _GESTARTET:
        _GESTARTET.pop().stoppen()


@pytest.fixture
def aufbau(tmp_path):
    """Gibt (Dienst, Frager, Uhr der Erlaubnis, Protokoll des Kindes) zurück."""
    def bauen(*antworten: str):
        datei = tmp_path / "befehle.txt"
        frager = Frager(*antworten)
        uhr = Uhr()
        erlaubnis = Erlaubnis(frager, handeln_an=lambda: False, uhr=uhr)
        kind = Kind([sys.executable, str(PLATZHALTER), "--protokoll", str(datei)])
        d = Dienst(erlaubnis=erlaubnis, kind=kind, log=logging.getLogger("test_pc_browser_zusammen"),
                   aufloesen=lambda rechner: [OEFFENTLICH])
        _GESTARTET.append(d)

        def protokoll() -> list[str]:
            zeilen = datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []
            return [z for z in zeilen if z != "[stand]"]     # ohne die Abfragen von Tab und Adresse

        return d, frager, uhr, protokoll

    return bauen


def test_15_minuten_danach_liest_snapshot_ohne_frage(aufbau):
    d, frager, _uhr, protokoll = aufbau("erlauben_15")
    assert d.ausfuehren([GA], "z")["ok"] is True
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert len(frager.anfragen) == 1
    assert protokoll() == ["tab new", GA, "snapshot"]


def test_kind_getoetet_naechster_lese_aufruf_fragt_und_oeffnet_neuen_tab(aufbau):
    d, frager, _uhr, protokoll = aufbau("erlauben_15", "erlauben")
    assert d.ausfuehren([GA], "z")["ok"] is True
    k = d._kind
    k._prozess.kill()
    k._prozess.wait(10)
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert len(frager.anfragen) == 2
    a = frager.anfragen[1]
    assert (a.tab_unbekannt, a.ziele, a.mit_dauer) == (True, (), False)
    assert protokoll() == ["tab new", GA, "tab new", "snapshot"]          # im neuen Kind: erst ``tab new``


def test_goto_einmal_erlaubt_danach_fragt_snapshot_fuer_dieses_ziel(aufbau):
    d, frager, _uhr, _protokoll = aufbau("erlauben", "erlauben")
    assert d.ausfuehren([GB], "z")["ok"] is True
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert len(frager.anfragen) == 2
    a = frager.anfragen[1]
    assert (a.ziele, a.mit_dauer, a.tab_unbekannt) == ((HB,), True, False)


def test_werkzeugfehler_danach_prueft_der_naechste_lese_aufruf_den_ort_selbst(aufbau):
    d, frager, _uhr, protokoll = aufbau("erlauben_15")
    r = d.ausfuehren([GA, "get fehler"], "z")
    assert (r["ok"], r["art"]) == (False, "fehler")
    # Der Dienst fragt das Programm, wo der Tab steht: noch auf der freigegebenen Seite, also keine neue Frage.
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert len(frager.anfragen) == 1
    assert protokoll() == ["tab new", GA, "get fehler", "snapshot"]        # das Kind lief weiter, kein neuer Tab


def test_freigabe_gilt_nicht_fuer_den_rechner_auf_den_die_seite_gesprungen_ist(aufbau):
    d, frager, _uhr, protokoll = aufbau("erlauben_15", "erlauben")
    r = d.ausfuehren([GA, "get wechsel"], "z")
    assert (r["ok"], r["art"]) == (False, "anderer_rechner")
    assert [x["befehl"] for x in r["ergebnisse"]] == [GA]
    # Der nächste Lese-Aufruf zeigt dem Betreiber den neuen Rechner; die Freigabe für den alten deckt ihn nicht.
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    a = frager.anfragen[1]
    assert (a.ziele, a.tab_unbekannt) == (("anders.example",), False)
    assert protokoll() == ["tab new", GA, "get wechsel", "snapshot"]


def test_freigabe_laeuft_nach_15_minuten_ab(aufbau):
    d, frager, uhr, _protokoll = aufbau("erlauben_15", "erlauben")
    assert d.ausfuehren([GA], "z")["ok"] is True
    uhr.t += 901.0
    assert d.ausfuehren([GA], "z")["ok"] is True
    assert len(frager.anfragen) == 2 and frager.anfragen[1].ziele == (HA,)

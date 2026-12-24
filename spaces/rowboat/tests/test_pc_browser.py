"""Dienst der Browser-Brücke am PC (spaces/rowboat/pc_browser/pc_browser.py).

Kein Test öffnet ein Fenster, nutzt das echte Netz, startet das echte Browser-Programm, liest den echten Tresor
oder legt eine Aufgabe an: die Erlaubnis-Stelle ist ein Platzhalter, Namen löst ein Platzhalter-Auflöser auf, der
Kindprozess ist ``pc_browser_platzhalter.py`` und der HTTP-Dienst bindet nur an ``127.0.0.1`` mit freiem Port.
"""
from __future__ import annotations

import functools
import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

import pc_browser  # noqa: E402
from pc_browser import Dienst, Einstellungen, handler_bauen  # noqa: E402
from pcb_erlaubnis import Entscheid, fragen_im_prozess  # noqa: E402
from pcb_kind import Kind, KindFehler  # noqa: E402

PLATZHALTER = Path(__file__).resolve().parent / "pc_browser_platzhalter.py"
# Dieselbe öffentliche Adresse wie in test_pc_browser_befehle.py.
OEFFENTLICH = "93.184.216.34"
STAND = "[stand]"          # so schreibt der Platzhalter die Abfrage von Tab und Adresse ins Protokoll


def antwort_wie_das_programm(befehl: str, ort: str = "about:blank", tab: int = 1) -> str | None:
    """Antworten für Kind-Doubles ohne Prozess: ``tab new`` und die Abfrage in der Form des echten Programms."""
    if befehl == pc_browser.TAB_NEU:
        return f"\u2713 tab new \u2014 tab {tab}"
    if befehl == pc_browser.ABFRAGE:
        return f'\u2713 tab list\n* {tab} "T" \u2014 {ort} (yours)\n\u2713 get url\n{ort}'
    return None


def oeffentlich(rechner: str) -> list[str]:
    return [OEFFENTLICH]


# --- Platzhalter der Erlaubnis-Stelle --------------------------------------------------------------------------

class Platz:
    """Merkt sich ``entscheiden``-Aufrufe und Meldungen zum Arbeits-Tab samt Stand des Kind-Protokolls."""

    antwort = Entscheid(True, "erlaubt", "")

    def __init__(self) -> None:
        self.aufrufe: list[tuple[list[str], str]] = []
        self.tab: list[tuple[str, str | None, list[str]]] = []
        self.protokoll = lambda: []

    def entscheiden(self, befehle, zweck: str) -> Entscheid:
        self.aufrufe.append(([b.text for b in befehle], zweck))
        return self.antwort

    def tab_gesetzt(self, ziel: str) -> None:
        self.tab.append(("gesetzt", ziel, self.protokoll()))

    def tab_unbekannt(self) -> None:
        self.tab.append(("unbekannt", None, self.protokoll()))


class Ja(Platz):
    antwort = Entscheid(True, "erlaubt", "")


class Nein(Platz):
    antwort = Entscheid(False, "abgelehnt", "Am PC abgelehnt.")


class Stumm(Platz):
    antwort = Entscheid(False, "keine_antwort", "Am PC hat niemand bestätigt.")


class Wartend(Stumm):
    """Ein ``Stumm``, das hängt: ``entscheiden`` blockiert, bis ``frei`` gesetzt wird."""

    def __init__(self) -> None:
        super().__init__()
        self.gestartet = threading.Event()
        self.frei = threading.Event()

    def entscheiden(self, befehle, zweck: str) -> Entscheid:
        ergebnis = super().entscheiden(befehle, zweck)
        self.gestartet.set()
        self.frei.wait(10)
        return ergebnis


# --- Hilfen ----------------------------------------------------------------------------------------------------

_GESTARTET: list[Dienst] = []


@pytest.fixture(autouse=True)
def _dienste_stoppen():
    yield
    while _GESTARTET:
        _GESTARTET.pop().stoppen()


def kind(protokoll_datei: Path) -> Kind:
    return Kind([sys.executable, str(PLATZHALTER), "--protokoll", str(protokoll_datei)])


def dienst(tmp_path: Path, erlaubnis: Platz, *, befehl_zeitlimit_s: float = pc_browser.BEFEHL_ZEITLIMIT_S,
           aufloesen=oeffentlich, kind_bauen=kind, **weiter):
    datei = tmp_path / "befehle.txt"

    def protokoll(alles: bool = False) -> list[str]:
        """Befehle, die das Kind bekam; die Abfragen von Tab und Adresse nur mit ``alles=True``."""
        zeilen = datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []
        return zeilen if alles else [z for z in zeilen if z != STAND]

    erlaubnis.protokoll = protokoll
    d = Dienst(erlaubnis=erlaubnis, kind=kind_bauen(datei), log=logging.getLogger("test_pc_browser"),
               befehl_zeitlimit_s=befehl_zeitlimit_s, aufloesen=aufloesen, **weiter)
    _GESTARTET.append(d)
    return d, protokoll


class FalschesKind:
    """Kind ohne Prozess: ``goto`` scheitert als Werkzeugfehler, alles andere gelingt."""

    starts = 1

    def __init__(self) -> None:
        self.gesendet: list[str] = []

    def laeuft(self) -> bool:
        return True

    def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
        befehl = argumente[pc_browser.ARGUMENT]
        if befehl != pc_browser.ABFRAGE:
            self.gesendet.append(befehl)
        if befehl.startswith("goto"):
            raise KindFehler("werkzeug")
        return antwort_wie_das_programm(befehl) or "ok"

    def stoppen(self) -> None:
        pass


# --- Vorgaben --------------------------------------------------------------------------------------------------

def test_vorgaben():
    assert (pc_browser.PORT, pc_browser.KOPFZEILE, pc_browser.TRESOR_NAME) == (8159, "X-PC-Browser-Key",
                                                                                "PC_BROWSER_KEY")
    assert (pc_browser.BEFEHL_ZEITLIMIT_S, pc_browser.MAX_KOERPER, pc_browser.AUFLOESEN_ZEITLIMIT_S) == (20.0, 130_000,
                                                                                                         5.0)
    assert pc_browser.AUFRUF_BUDGET_S == 50.0
    assert (pc_browser.WERKZEUG, pc_browser.ARGUMENT, pc_browser.TAB_NEU) == ("browser", "commands", "tab new")
    assert pc_browser.ABFRAGE == "tab list\nget url" and pc_browser.LEERER_TAB == "about:blank"


def test_fristen_der_kette_bleiben_unter_60_sekunden():
    """Schlusswelle A: Rowboat bricht einen MCP-Aufruf nach 60 s ab; jede Stufe der Kette muss vorher fertig sein.

    Fenster (30) + Nachlauf (5) + eine Namensauflösung (5) = 40 < 45 = Budget (50) − 5; Budget (50) < Weiterleitung
    (55) < 60.
    """
    import inspect

    import pcb_erlaubnis

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy" / "headless" / "werkzeuge"))
    import pc_browser_relay

    nachlauf = inspect.signature(fragen_im_prozess).parameters["nachlauf_s"].default
    assert (pcb_erlaubnis.FENSTER_FRIST_S, nachlauf, pc_browser_relay.READ_TIMEOUT_S) == (30.0, 5.0, 55.0)
    assert pcb_erlaubnis.FENSTER_FRIST_S + nachlauf + pc_browser.AUFLOESEN_ZEITLIMIT_S == 40.0
    assert pcb_erlaubnis.FENSTER_FRIST_S + nachlauf + pc_browser.AUFLOESEN_ZEITLIMIT_S < pc_browser.AUFRUF_BUDGET_S - 5
    assert pc_browser.AUFRUF_BUDGET_S < pc_browser_relay.READ_TIMEOUT_S < 60
    assert pc_browser_relay.CONNECT_TIMEOUT_S == 3.0


def test_einstellungen_vorgabe_von_pc_suche():
    import pc_suche

    nachbar = pc_suche.Einstellungen(wurzeln=())
    e = pc_browser.einstellungen_vorgabe()
    assert (e.host, e.vm_ip, e.port) == (nachbar.host, nachbar.vm_ip, 8159)


# --- Ablauf von ausfuehren -------------------------------------------------------------------------------------

def test_erfolg_mit_arbeits_tab(tmp_path):
    d, protokoll = dienst(tmp_path, Ja())
    r = d.ausfuehren(["goto https://example.org", "get title"], "Titel")
    assert r == {"ok": True, "abgeschnitten": False, "ergebnisse": [
        {"befehl": "goto https://example.org", "text": "ok: goto https://example.org", "abgeschnitten": False},
        {"befehl": "get title", "text": "Titel: Beispiel", "abgeschnitten": False}]}
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "goto https://example.org", "get title", "snapshot"]


def test_an_das_kind_geht_der_gepruefte_befehl(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["  goto https://EXAMPLE.org/Pfad  "], "z")
    assert r["ok"] is True and r["ergebnisse"][0]["befehl"] == "goto https://example.org/Pfad"
    assert protokoll() == ["tab new", "goto https://example.org/Pfad"]
    assert e.aufrufe == [(["goto https://example.org/Pfad"], "z")]


@pytest.mark.parametrize("erlaubnis, art", [(Nein(), "abgelehnt"), (Stumm(), "keine_antwort")])
def test_ohne_bestaetigung_erreicht_nichts_das_kind(tmp_path, erlaubnis, art):
    d, protokoll = dienst(tmp_path, erlaubnis)
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert (r["ok"], r["art"]) == (False, art) and protokoll() == []
    assert r["meldung"] == erlaubnis.antwort.meldung


def test_gesperrt_fragt_nicht(tmp_path):
    e = Ja(); d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["snapshot", "tab list"], "z")
    assert r == {"ok": False, "art": "nicht_erlaubt",
                 "meldung": "Dieser Befehl ist über die Brücke nicht erlaubt: tab."}
    assert e.aufrufe == [] and protokoll() == []


def test_nicht_eingerichtet_fragt_nicht():
    e = Ja(); d = Dienst(erlaubnis=e, kind=None, log=logging.getLogger("t"))
    assert d.ausfuehren(["snapshot"], "z") == {"ok": False, "art": "nicht_eingerichtet",
                                               "meldung": "Browser MCP ist am PC nicht eingerichtet."}
    assert e.aufrufe == []


def test_zweiter_aufruf_waehrend_das_fenster_offen_ist(tmp_path):
    e = Wartend(); d, protokoll = dienst(tmp_path, e)          # entscheiden() blockiert, bis e.frei gesetzt wird
    t = threading.Thread(target=d.ausfuehren, args=(["snapshot"], "z")); t.start(); e.gestartet.wait(5)
    try:
        r = d.ausfuehren(["snapshot"], "z")
        assert r == {"ok": False, "art": "beschaeftigt",
                     "meldung": "Der Browser ist beschäftigt – gleich noch einmal versuchen."}
        assert len(e.aufrufe) == 1
    finally:
        e.frei.set(); t.join(10)
    assert not t.is_alive() and protokoll() == []
    assert d.ausfuehren(["snapshot"], "z")["art"] == "keine_antwort"   # danach wieder frei


def test_werkzeugfehler_bricht_ab_und_behaelt_den_tab(tmp_path):
    d, protokoll = dienst(tmp_path, Ja())
    r = d.ausfuehren(["snapshot", "get fehler", "get title"], "z")
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: get.",
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "snapshot", "get fehler", "snapshot"]


@pytest.mark.parametrize("befehl", ["get sterben", "get kein-text"])
def test_andere_kindfehler_sind_fehler(tmp_path, befehl):
    d, protokoll = dienst(tmp_path, Ja())
    r = d.ausfuehren([befehl], "z")
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: get.",
                 "ergebnisse": []}


def test_zeitlimit_bricht_ab_und_neuer_tab_nach_neustart(tmp_path):
    # Schlusswelle A: nicht der erste Befehl nach ``tab new`` → die Seite war zu langsam, nicht Chrome getrennt.
    d, protokoll = dienst(tmp_path, Ja(), befehl_zeitlimit_s=1.0)
    r = d.ausfuehren(["snapshot", "get haengen", "get title"], "z")
    assert (r["ok"], r["art"]) == (False, "fehler")
    assert r["meldung"] == "Die Seite hat zu lange gebraucht bei: get."
    assert [x["befehl"] for x in r["ergebnisse"]] == ["snapshot"]
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "snapshot", "get haengen", "tab new", "snapshot"]


def test_zeitlimit_beim_ersten_befehl_nach_tab_neu_ist_chrome_nicht_verbunden(tmp_path):
    d, protokoll = dienst(tmp_path, Ja(), befehl_zeitlimit_s=1.0)
    r = d.ausfuehren(["get haengen", "get title"], "z")
    assert r == {"ok": False, "art": "chrome_nicht_verbunden",
                 "meldung": "Chrome am PC ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden.",
                 "ergebnisse": []}
    assert protokoll() == ["tab new", "get haengen"]


def test_zeitlimit_beim_ersten_befehl_eines_spaeteren_aufrufs_ist_die_seite(tmp_path):
    d, protokoll = dienst(tmp_path, Ja(), befehl_zeitlimit_s=1.0)
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    r = d.ausfuehren(["get haengen"], "z")
    assert (r["art"], r["meldung"]) == ("fehler", "Die Seite hat zu lange gebraucht bei: get.")
    assert protokoll() == ["tab new", "snapshot", "get haengen"]


def test_startfehler_ist_nicht_eingerichtet(tmp_path):
    e = Ja()
    d = Dienst(erlaubnis=e, kind=Kind(["C:/gibt/es/nicht.exe"]), log=logging.getLogger("t"))
    _GESTARTET.append(d)
    assert d.ausfuehren(["snapshot"], "z") == {"ok": False, "art": "nicht_eingerichtet",
                                               "meldung": "Browser MCP ist am PC nicht eingerichtet.",
                                               "ergebnisse": []}
    assert [art for art, _, _ in e.tab] == ["unbekannt", "unbekannt"]   # vor TAB_NEU und beim Abbruch


def test_ausblenden_und_kuerzen(tmp_path):
    d, _ = dienst(tmp_path, Ja())
    r = d.ausfuehren(["get gross", "get gross", "get gross", "get gross"], "z")
    laengen = [len(x["text"]) for x in r["ergebnisse"]]
    assert laengen == [20000, 20000, 20000, 0] and r["abgeschnitten"] is True
    assert [x["abgeschnitten"] for x in r["ergebnisse"]] == [True, True, True, True]


def test_doku_nennt_die_bedeutung_von_abgeschnitten():
    doku = " ".join((Dienst.ausfuehren.__doc__ or "").split())
    assert "``abgeschnitten`` ist wahr, sobald irgendein Text gekürzt wurde" in doku


def test_ergebnis_wird_ausgeblendet(tmp_path):
    d, _ = dienst(tmp_path, Ja())
    schluessel = "ghp_" + "a1" * 15
    r = d.ausfuehren([f"find {schluessel}"], "z")
    assert r["ok"] is True and r["ergebnisse"][0]["text"] == "ok: find [ausgeblendet]"


def test_log_ohne_inhalte(tmp_path, caplog):
    d, _ = dienst(tmp_path, Ja())
    with caplog.at_level(logging.INFO):
        d.ausfuehren(["goto https://example.org/geheim?token=abc", "get title"], "Geheimer Zweck")
    text = caplog.text
    assert "example.org" in text and "oeffnen" in text and "lesen" in text
    assert "geheim" not in text.lower() and "token" not in text and "Titel: Beispiel" not in text
    assert len(caplog.records) == 1 and "erlaubt" in caplog.records[0].getMessage()


@pytest.mark.parametrize("erlaubnis, befehle, ausgang", [
    (Nein(), ["snapshot"], "abgelehnt"), (Ja(), ["eval 1"], "nicht_erlaubt"), (Ja(), "kein Liste", "nicht_erlaubt")])
def test_log_je_aufruf_genau_eine_zeile(tmp_path, caplog, erlaubnis, befehle, ausgang):
    d, _ = dienst(tmp_path, erlaubnis)
    with caplog.at_level(logging.INFO):
        d.ausfuehren(befehle, "z")
    assert len(caplog.records) == 1 and ausgang in caplog.records[0].getMessage()
    # Das Befehlswort steht nur bei einer Ablehnung der Brücke im Log, und nur als Wort aus einer festen Liste.
    erwartet = {"abgelehnt": None, "nicht_erlaubt": "eval" if isinstance(befehle, list) else "Form"}[ausgang]
    zeile = caplog.records[0].getMessage()
    assert ("gescheitert an" in zeile) == (erwartet is not None)
    if erwartet:
        assert zeile.endswith(f"Ausgang nicht_erlaubt, gescheitert an: {erwartet}")
    assert "eval 1" not in zeile and " 1" not in zeile.split("Ausgang", 1)[1]


# --- Ort des Arbeits-Tabs an die Erlaubnis-Stelle melden ---------------------------------------------------------

def test_tab_meldungen_bei_erfolg(tmp_path):
    e = Ja()
    d, _ = dienst(tmp_path, e)
    d.ausfuehren(["goto https://example.org", "get title"], "z")
    assert e.tab == [("unbekannt", None, []),                                 # vor dem ersten Befehl (neuer Tab)
                     ("gesetzt", "example.org", ["tab new", "goto https://example.org"])]
    d.ausfuehren(["snapshot"], "z")
    assert len(e.tab) == 2                                                     # Tab bleibt, keine neue Meldung


def test_ort_nach_handeln_wird_abgefragt_statt_als_unbekannt_gemeldet(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    assert d.ausfuehren(["goto https://example.org", "click Weiter", "get title"], "z")["ok"] is True
    # Der Klick hat den Rechner nicht gewechselt: der Ort bleibt bekannt.
    assert [(art, ziel) for art, ziel, _ in e.tab] == [("unbekannt", None), ("gesetzt", "example.org")]
    # Nach jedem Befehl fragt der Dienst Tab und Adresse ab.
    assert protokoll(alles=True) == ["tab new", "goto https://example.org", STAND, "click Weiter", STAND,
                                     "get title", STAND]


def test_tab_unbekannt_nach_fehler_mitten_im_aufruf(tmp_path):
    e = Ja()
    d, _ = dienst(tmp_path, e)
    d.ausfuehren(["goto https://example.org", "get fehler"], "z")
    assert [(art, ziel) for art, ziel, _ in e.tab] == [("unbekannt", None), ("gesetzt", "example.org"),
                                                       ("unbekannt", None)]


def test_gescheitertes_goto_setzt_den_tab_nicht():
    e = Ja()
    k = FalschesKind()
    d = Dienst(erlaubnis=e, kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich)
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert (r["ok"], r["art"]) == (False, "fehler") and r["meldung"] == "Der Browser meldet einen Fehler bei: goto."
    assert k.gesendet == ["tab new", "goto https://example.org"]
    assert [art for art, _, _ in e.tab] == ["unbekannt", "unbekannt"]


# --- Arbeits-Tab an eine Instanz des Kindprozesses gebunden ---------------------------------------------------

def test_kind_zwischen_zwei_aufrufen_getoetet_neuer_tab(tmp_path):
    d, protokoll = dienst(tmp_path, Ja())
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    k = d._kind
    k._prozess.kill()
    k._prozess.wait(10)
    assert d.ausfuehren(["get title"], "z")["ok"] is True
    assert protokoll() == ["tab new", "snapshot", "tab new", "get title"]


def test_kind_stirbt_mitten_im_aufruf(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["snapshot", "get sterben", "get title"], "z")
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: get.",
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    assert protokoll() == ["tab new", "snapshot", "get sterben"] and e.tab[-1][0] == "unbekannt"
    d.ausfuehren(["get title"], "z")
    assert protokoll()[3:] == ["tab new", "get title"]


class StirbtNachSnapshot(Kind):
    """Platzhalter-Kind, das nach der Antwort auf ``snapshot`` stirbt (``tot``) oder still neu startet (``neu``)."""

    modus = "tot"

    def rufen(self, werkzeug, argumente, zeitlimit_s, **kw):
        antwort = super().rufen(werkzeug, argumente, zeitlimit_s, **kw)
        if argumente.get(pc_browser.ARGUMENT) == "snapshot" and self.modus:
            with self._sperre:
                self._prozess.kill()
                self._prozess.wait(10)
                if self.modus == "neu":
                    self._bereit()
            self.modus = ""
        return antwort


@pytest.mark.parametrize("modus", ["tot", "neu"])
def test_kind_stirbt_zwischen_zwei_befehlen_kein_befehl_ohne_tab(tmp_path, modus):
    def bauen(datei: Path) -> Kind:
        k = StirbtNachSnapshot([sys.executable, str(PLATZHALTER), "--protokoll", str(datei)])
        k.modus = modus
        return k

    e = Ja()
    d, protokoll = dienst(tmp_path, e, kind_bauen=bauen)
    r = d.ausfuehren(["snapshot", "get title"], "z")
    # Die Abfrage nach ``snapshot`` scheitert: ohne geprüften Ort geht auch dessen Ergebnis nicht zurück.
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: snapshot.",
                 "ergebnisse": []}
    assert protokoll(alles=True) == ["tab new", "snapshot"]             # nichts ging an eine neue Instanz
    assert [art for art, _, _ in e.tab] == ["unbekannt", "unbekannt"]
    assert d.ausfuehren(["get title"], "z")["ok"] is True
    assert protokoll() == ["tab new", "snapshot", "tab new", "get title"]


# --- Schlusswelle A: eine Frist je Aufruf ------------------------------------------------------------------------

ZEIT_UM = "Die Zeit für diesen Aufruf ist um. Weniger Befehle in einen Aufruf legen."


class Uhr:
    """Eingespeiste Uhr des Dienstes; ``t`` stellt der Test."""

    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


class MerkKind:
    """Kind-Double ohne Prozess: merkt sich Befehl, Frist und ``neu_starten``; ``bei`` hängt je Befehl eine Aktion an
    (Uhr vorstellen oder eine Ausnahme werfen). Die Abfragen von Tab und Adresse stehen getrennt in ``abfragen``;
    ``ort`` ist die Adresse, die sie nennen (nach einem ``goto`` dessen Adresse)."""

    starts = 1

    def __init__(self, bei: dict | None = None) -> None:
        self.gerufen: list[tuple[str, float, bool]] = []
        self.abfragen: list[tuple[float, bool]] = []
        self.bei = bei or {}
        self.ort = "about:blank"

    def laeuft(self) -> bool:
        return True

    def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
        befehl = argumente[pc_browser.ARGUMENT]
        if befehl == pc_browser.ABFRAGE:
            self.abfragen.append((zeitlimit_s, neu_starten))
            if befehl in self.bei:
                self.bei[befehl]()
            return antwort_wie_das_programm(befehl, self.ort)
        self.gerufen.append((befehl, zeitlimit_s, neu_starten))
        aktion = self.bei.get(befehl)
        if isinstance(aktion, BaseException):
            raise aktion
        if aktion is not None:
            aktion()
        if befehl.startswith("goto "):
            self.ort = befehl.split()[1]
        return antwort_wie_das_programm(befehl) or f"ok: {befehl}"

    def stoppen(self) -> None:
        pass


def test_budget_laeuft_vor_dem_zweiten_befehl_ab(tmp_path):
    datei = tmp_path / "befehle.txt"

    def uhr() -> float:            # springt um 100 s, sobald der Ort nach ``snapshot`` abgefragt ist
        zeilen = datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []
        return 100.0 if zeilen[-2:] == ["snapshot", STAND] else 0.0

    e = Ja()
    d, protokoll = dienst(tmp_path, e, uhr=uhr)
    r = d.ausfuehren(["snapshot", "get title"], "z")
    assert r == {"ok": False, "art": "zeit_um", "meldung": ZEIT_UM,
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    assert protokoll() == ["tab new", "snapshot"]                              # ``get title`` nie gesendet
    assert e.tab == [("unbekannt", None, [])]                                  # nur vor ``tab new``, nicht danach
    # Der Tab bleibt: der nächste Aufruf läuft im selben Kind ohne neuen Tab.
    assert d.ausfuehren(["get title"], "z")["ok"] is True
    assert protokoll() == ["tab new", "snapshot", "get title"]


def test_budget_laeuft_vor_einem_goto_ab_nichts_geschieht(tmp_path):
    uhr = Uhr()
    k = MerkKind()
    # Die Zeit läuft ab, sobald der Ort nach ``snapshot`` abgefragt ist.
    k.bei[pc_browser.ABFRAGE] = lambda: setattr(uhr, "t", 50.0)
    a = Aufloeser([OEFFENTLICH])
    e = Ja()
    d = Dienst(erlaubnis=e, kind=k, log=logging.getLogger("t"), aufloesen=a, uhr=uhr)
    r = d.ausfuehren(["snapshot", "goto https://example.org"], "z")
    assert (r["art"], r["meldung"], [x["befehl"] for x in r["ergebnisse"]]) == ("zeit_um", ZEIT_UM, ["snapshot"])
    assert [b for b, _, _ in k.gerufen] == ["tab new", "snapshot"]
    assert a.gefragt == ["example.org"]                                        # nur vor der Bestätigung
    assert [art for art, _, _ in e.tab] == ["unbekannt"]


def test_budget_nach_der_bestaetigung_geprueft(tmp_path):
    uhr = Uhr()

    class Langsam(Ja):
        def entscheiden(self, befehle, zweck: str) -> Entscheid:
            uhr.t = 50.0                                                       # das Fenster hat die Zeit verbraucht
            return super().entscheiden(befehle, zweck)

    k = MerkKind()
    e = Langsam()
    d = Dienst(erlaubnis=e, kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=uhr)
    assert d.ausfuehren(["snapshot"], "z") == {"ok": False, "art": "zeit_um", "meldung": ZEIT_UM, "ergebnisse": []}
    assert k.gerufen == [] and e.tab == [] and len(e.aufrufe) == 1


def test_budget_ab_eintritt_in_ausfuehren(tmp_path):
    uhr = Uhr(1000.0)
    k = MerkKind()
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=uhr)
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True                       # die Uhr muss nicht bei 0 beginnen
    assert [f for _, f, _ in k.gerufen] == [20.0, 20.0]


def test_frist_an_rufen_ist_das_kleinere_von_befehlsfrist_und_rest():
    uhr = Uhr()
    k = MerkKind(bei={"snapshot": lambda: setattr(uhr, "t", 40.0), "get a": lambda: setattr(uhr, "t", 45.0)})
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=uhr)
    assert d.ausfuehren(["snapshot", "get a", "get b"], "z")["ok"] is True
    assert k.gerufen == [("tab new", 20.0, True), ("snapshot", 20.0, False), ("get a", 10.0, False),
                         ("get b", 5.0, False)]


def test_tab_neu_bekommt_ebenfalls_den_rest():
    uhr = Uhr()

    class Langsam(Ja):
        def entscheiden(self, befehle, zweck: str) -> Entscheid:
            uhr.t = 42.0
            return super().entscheiden(befehle, zweck)

    k = MerkKind()
    d = Dienst(erlaubnis=Langsam(), kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=uhr)
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert [f for _, f, _ in k.gerufen] == [8.0, 8.0]


def test_aufloesung_bekommt_den_rest():
    uhr = Uhr()
    loslassen = threading.Event()
    gefragt: list[str] = []

    def aufloesen(rechner: str) -> list[str]:
        gefragt.append(rechner)
        if len(gefragt) > 1:                                                   # die zweite Prüfung hängt
            loslassen.wait(10)
        return [OEFFENTLICH]

    k = MerkKind(bei={"snapshot": lambda: setattr(uhr, "t", 49.7)})
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("t"), aufloesen=aufloesen, uhr=uhr)
    try:
        start = time.monotonic()
        r = d.ausfuehren(["snapshot", "goto https://example.org"], "z")
        assert time.monotonic() - start < 3                                    # 0,3 s Rest statt 5 s Frist
        assert (r["art"], [b for b, _, _ in k.gerufen]) == ("nicht_erlaubt", ["tab new", "snapshot"])
    finally:
        loslassen.set()


@pytest.mark.parametrize("fehler_bei, art", [("tab new", "chrome_nicht_verbunden"),
                                             ("snapshot", "chrome_nicht_verbunden"), ("get a", "fehler")])
def test_zeitlimit_im_kind_unterscheidet_chrome_und_seite(fehler_bei, art):
    k = MerkKind(bei={fehler_bei: KindFehler("zeit")})
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=Uhr())
    r = d.ausfuehren(["snapshot", "get a"], "z")
    assert r["art"] == art
    if art == "fehler":
        assert r["meldung"] == "Die Seite hat zu lange gebraucht bei: get."


# --- Namen auflösen vor der Bestätigung ---------------------------------------------------------------------------

class Aufloeser:
    """Gibt der Reihe nach ``antworten`` (die letzte wiederholt sich); eine Ausnahme wird geworfen."""

    def __init__(self, *antworten) -> None:
        self.antworten = antworten
        self.gefragt: list[str] = []

    def __call__(self, rechner: str) -> list[str]:
        self.gefragt.append(rechner)
        antwort = self.antworten[min(len(self.gefragt), len(self.antworten)) - 1]
        if isinstance(antwort, BaseException):
            raise antwort
        return antwort


class JaMitStand(Ja):
    """Merkt sich bei jeder Bestätigung, wie oft der Auflöser bis dahin gefragt wurde."""

    def __init__(self, aufloeser: Aufloeser) -> None:
        super().__init__()
        self.aufloeser = aufloeser
        self.stand: list[int] = []

    def entscheiden(self, befehle, zweck: str) -> Entscheid:
        self.stand.append(len(self.aufloeser.gefragt))
        return super().entscheiden(befehle, zweck)


NICHT_ERLAUBT = {"ok": False, "art": "nicht_erlaubt", "meldung": "Diese Adresse ist über die Brücke nicht erlaubt."}


def test_oeffentliche_adresse_laeuft_weiter(tmp_path):
    a = Aufloeser([OEFFENTLICH, "2606:2800:220:1:248:1893:25c8:1946"])
    e = JaMitStand(a)
    d, protokoll = dienst(tmp_path, e, aufloesen=a)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    assert e.stand == [1]                                                     # einmal vor der Bestätigung
    assert a.gefragt == ["example.org", "example.org"]                        # und noch einmal direkt vor goto
    assert protokoll() == ["tab new", "goto https://example.org"]


@pytest.mark.parametrize("zweite", [["10.0.0.5"], [OEFFENTLICH, "127.0.0.1"], [], OSError("kein Name")])
def test_zweite_pruefung_direkt_vor_goto(tmp_path, zweite):
    a = Aufloeser([OEFFENTLICH], zweite)
    e = JaMitStand(a)
    d, protokoll = dienst(tmp_path, e, aufloesen=a)
    r = d.ausfuehren(["snapshot", "goto https://example.org", "get title"], "z")
    assert r == {**NICHT_ERLAUBT,
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    assert e.stand == [1] and len(e.aufrufe) == 1                              # gefragt wurde, dann erneut geprüft
    assert protokoll() == ["tab new", "snapshot"]                              # goto nicht gesendet
    assert e.tab[-1][0] == "unbekannt"


def test_zweite_pruefung_bei_jedem_goto(tmp_path):
    a = Aufloeser([OEFFENTLICH], [OEFFENTLICH], ["10.0.0.5"])
    e = JaMitStand(a)
    d, protokoll = dienst(tmp_path, e, aufloesen=a)
    r = d.ausfuehren(["goto https://example.org/a", "goto https://example.org/b"], "z")
    assert (r["ok"], r["art"], [x["befehl"] for x in r["ergebnisse"]]) == (
        False, "nicht_erlaubt", ["goto https://example.org/a"])
    assert e.stand == [1] and a.gefragt == ["example.org"] * 3
    assert protokoll() == ["tab new", "goto https://example.org/a"]


@pytest.mark.parametrize("antwort", [[OEFFENTLICH, "10.0.0.5"], ["127.0.0.1"], [OEFFENTLICH, "::1"], [],
                                     OSError("kein Name"), ["kein-ip"]])
def test_lokale_oder_unklare_aufloesung_ist_nicht_erlaubt(tmp_path, antwort):
    a = Aufloeser(antwort)
    e = Ja()
    d, protokoll = dienst(tmp_path, e, aufloesen=a)
    assert d.ausfuehren(["snapshot", "goto https://example.org"], "z") == NICHT_ERLAUBT
    assert e.aufrufe == [] and protokoll() == []


def test_haengende_aufloesung_ist_nicht_erlaubt_und_dienst_wieder_frei(tmp_path):
    loslassen = threading.Event()

    def haengt(rechner: str) -> list[str]:
        loslassen.wait(10)
        return [OEFFENTLICH]

    e = Ja()
    d, protokoll = dienst(tmp_path, e, aufloesen=haengt, aufloesen_zeitlimit_s=0.2)
    try:
        start = time.monotonic()
        assert d.ausfuehren(["goto https://example.org"], "z") == NICHT_ERLAUBT
        assert time.monotonic() - start < 3
        assert e.aufrufe == [] and protokoll() == []
        assert d.ausfuehren(["snapshot"], "z")["ok"] is True                  # nicht mehr beschäftigt
    finally:
        loslassen.set()


@pytest.mark.parametrize("adresse", [f"https://{OEFFENTLICH}/x", "https://[2606:2800:220:1::1]/x"])
def test_ip_literal_wird_nicht_aufgeloest(tmp_path, adresse):
    a = Aufloeser(OSError("darf nicht gefragt werden"))
    d, _ = dienst(tmp_path, Ja(), aufloesen=a)
    assert d.ausfuehren([f"goto {adresse}"], "z")["ok"] is True
    assert a.gefragt == []


def test_derselbe_name_vor_der_bestaetigung_nur_einmal_aufgeloest(tmp_path):
    a = Aufloeser([OEFFENTLICH])
    e = JaMitStand(a)
    d, _ = dienst(tmp_path, e, aufloesen=a)
    assert d.ausfuehren(["goto https://example.org/a", "goto https://example.org/b"], "z")["ok"] is True
    assert e.stand == [1]                                                     # erste Prüfung: einmal je Name
    assert a.gefragt == ["example.org"] * 3                                   # zweite: vor jedem goto neu


def test_aufloesung_vor_nicht_eingerichtet():
    a = Aufloeser(["10.0.0.5"])
    d = Dienst(erlaubnis=Ja(), kind=None, log=logging.getLogger("t"), aufloesen=a)
    assert d.ausfuehren(["goto https://example.org"], "z") == NICHT_ERLAUBT


def test_adressen_von(monkeypatch):
    gefragt: list[tuple] = []

    def getaddrinfo(rechner, port, *a, **k):
        gefragt.append((rechner, port))
        return [(2, 1, 6, "", (OEFFENTLICH, 0)), (2, 2, 17, "", (OEFFENTLICH, 0)),
                (23, 1, 6, "", ("fe80::1%12", 0, 0, 12)), (23, 1, 6, "", ("2606:2800:220:1::1", 0, 0, 0))]

    monkeypatch.setattr(pc_browser.socket, "getaddrinfo", getaddrinfo)
    assert pc_browser.adressen_von("example.org") == [OEFFENTLICH, "fe80::1", "2606:2800:220:1::1"]
    assert gefragt == [("example.org", None)]


# --- HTTP ------------------------------------------------------------------------------------------------------

SCHLUESSEL = "richtiger-schluessel"


@pytest.fixture
def server():
    gestartet: list[ThreadingHTTPServer] = []

    def starten(d: Dienst, vm_ip: str = "127.0.0.1") -> str:
        einst = Einstellungen(host="127.0.0.1", vm_ip=vm_ip)
        s = ThreadingHTTPServer(("127.0.0.1", 0), handler_bauen(einst, SCHLUESSEL, d))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        gestartet.append(s)
        return f"http://127.0.0.1:{s.server_port}"

    yield starten
    for s in gestartet:
        s.shutdown()
        s.server_close()


def _anfrage(url: str, methode: str = "POST", schluessel: str | None = SCHLUESSEL, roh: bytes | None = None):
    daten = roh if roh is not None else json.dumps({"befehle": ["goto https://example.org", "get title"],
                                                    "zweck": "Titel"}).encode()
    anfrage = urllib.request.Request(url, data=daten if methode in ("POST", "PUT") else None, method=methode)
    if schluessel is not None:
        anfrage.add_header("X-PC-Browser-Key", schluessel)
    anfrage.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(anfrage, timeout=20) as a:
            return a.status, a.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


UNLESBAR = {"ok": False, "meldung": "Anfrage nicht lesbar"}


def test_http(tmp_path, server):
    d, _ = dienst(tmp_path, Ja())
    url = server(d)
    status, roh = _anfrage(url + "/health", "GET")
    assert (status, json.loads(roh)) == (200, {"status": "ok", "eingerichtet": True})
    assert _anfrage(url + "/health", "GET", schluessel=None) == (403, b"")
    assert _anfrage(url + "/health", "GET", schluessel="falsch") == (403, b"")
    assert _anfrage(url + "/befehle", schluessel=None) == (403, b"")
    assert _anfrage(url + "/befehle", schluessel="falsch") == (403, b"")
    status, roh = _anfrage(url + "/befehle")
    assert status == 200 and json.loads(roh) == {"ok": True, "abgeschnitten": False, "ergebnisse": [
        {"befehl": "goto https://example.org", "text": "ok: goto https://example.org", "abgeschnitten": False},
        {"befehl": "get title", "text": "Titel: Beispiel", "abgeschnitten": False}]}
    status, roh = _anfrage(url + "/befehle", roh=b"kein json")
    assert (status, json.loads(roh)) == (400, UNLESBAR)
    status, roh = _anfrage(url + "/befehle", roh=b'["kein", "objekt"]')
    assert (status, json.loads(roh)) == (400, UNLESBAR)
    assert _anfrage(url + "/befehle", "PUT") == (405, b"")
    status, roh = _anfrage(url + "/befehle", roh=b" " * (pc_browser.MAX_KOERPER + 1))
    assert (status, json.loads(roh)) == (400, UNLESBAR)


def test_http_groesster_erlaubter_aufruf_als_ascii_json(tmp_path, server):
    """Schlusswelle F1: 10 Befehle zu 2000 Umlauten (und 200 im Zweck) als ``\\uXXXX``-JSON passen in den Körper."""
    e = Nein()
    d, _ = dienst(tmp_path, e)
    url = server(d)
    groesster = json.dumps({"befehle": ["ä" * 2000] * 10, "zweck": "ä" * 200}).encode("ascii")
    assert 120_000 < len(groesster) <= pc_browser.MAX_KOERPER
    status, roh = _anfrage(url + "/befehle", roh=groesster)
    assert status == 200 and json.loads(roh)["art"] == "nicht_erlaubt"            # gelesen, nur der Befehl unbekannt
    lesen = json.dumps({"befehle": ["find " + "ä" * 1995] * 10, "zweck": "ä" * 200}).encode("ascii")
    status, roh = _anfrage(url + "/befehle", roh=lesen)
    assert (status, json.loads(roh)["art"]) == (200, "abgelehnt")
    assert [len(b) for b in e.aufrufe[0][0]] == [2000] * 10                       # bis zur Erlaubnis-Stelle gekommen


def test_http_abgelehnt_ist_200_mit_dem_ergebnis(tmp_path, server):
    d, _ = dienst(tmp_path, Nein())
    status, roh = _anfrage(server(d) + "/befehle")
    assert (status, json.loads(roh)) == (200, {"ok": False, "art": "abgelehnt", "meldung": "Am PC abgelehnt."})


def test_http_falscher_absender_403(tmp_path, server):
    d, _ = dienst(tmp_path, Ja())
    url = server(d, vm_ip="192.0.2.1")
    assert _anfrage(url + "/befehle") == (403, b"")
    assert _anfrage(url + "/health", "GET") == (403, b"")


@pytest.mark.parametrize("methode, pfad", [("GET", "/befehle"), ("POST", "/health"), ("GET", "/anders"),
                                           ("DELETE", "/befehle")])
def test_http_andere_wege_405(tmp_path, server, methode, pfad):
    d, _ = dienst(tmp_path, Ja())
    assert _anfrage(server(d) + pfad, methode)[0] == 405


def test_http_health_nicht_eingerichtet(server):
    d = Dienst(erlaubnis=Ja(), kind=None, log=logging.getLogger("t"))
    status, roh = _anfrage(server(d) + "/health", "GET")
    assert (status, json.loads(roh)) == (200, {"status": "ok", "eingerichtet": False})


def test_http_beschaeftigt_503(tmp_path, server):
    e = Wartend()
    d, _ = dienst(tmp_path, e)
    url = server(d)
    t = threading.Thread(target=d.ausfuehren, args=(["snapshot"], "z")); t.start(); e.gestartet.wait(5)
    try:
        status, roh = _anfrage(url + "/befehle")
        assert (status, json.loads(roh)) == (503, {"ok": False, "art": "beschaeftigt",
                                                   "meldung": "Der Browser ist beschäftigt – gleich noch einmal "
                                                              "versuchen."})
    finally:
        e.frei.set(); t.join(10)


def test_handler_ohne_zugriffslog():
    handler = handler_bauen(Einstellungen(host="127.0.0.1", vm_ip="127.0.0.1"), SCHLUESSEL,
                            Dienst(erlaubnis=Ja(), kind=None, log=logging.getLogger("t")))
    assert handler.log_message(None, "%s", "x") is None   # type: ignore[arg-type]


# --- main ------------------------------------------------------------------------------------------------------

def test_main_ohne_schluessel_endet_mit_2():
    assert pc_browser.main([], tresor=lambda name: None, schlafen=lambda s: None) == 2


def test_main_fragt_den_richtigen_namen():
    namen = []
    pc_browser.main([], tresor=lambda n: namen.append(n), schlafen=lambda s: None)
    assert set(namen) == {"PC_BROWSER_KEY"}


def test_main_wartet_zehnmal_auf_den_schluessel(tmp_path):
    pausen: list[float] = []
    assert pc_browser.main(["--log", str(tmp_path / "l.log")], tresor=lambda n: None, schlafen=pausen.append) == 2
    assert len(pausen) == 9 and set(pausen) == {30}
    assert "Schlüssel fehlt" in (tmp_path / "l.log").read_text(encoding="utf-8")


def test_main_startet_mit_schluessel_und_baut_die_erlaubnis(tmp_path, monkeypatch):
    gesehen: dict = {}

    class FalscherServer:
        def __init__(self, adresse, handler):
            gesehen["adresse"] = adresse

        def serve_forever(self):
            gesehen["laeuft"] = True

        def server_close(self):
            pass

    echte_erlaubnis = pc_browser.Erlaubnis

    def erlaubnis_merken(fragen, *, handeln_an):
        gesehen["fragen"], gesehen["handeln_an"] = fragen, handeln_an
        return echte_erlaubnis(fragen, handeln_an=handeln_an)

    def dienst_merken(**kw):
        gesehen["kind"] = kw["kind"]
        return Dienst(**kw)

    monkeypatch.setattr(pc_browser, "Erlaubnis", erlaubnis_merken)
    monkeypatch.setattr(pc_browser, "Dienst", dienst_merken)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    versuche = iter([None, "  k-geheim\r\n"])
    code = pc_browser.main(["--log", str(tmp_path / "l.log")], tresor=lambda n: next(versuche),
                           schlafen=lambda s: None, server_klasse=FalscherServer)
    vorgabe = pc_browser.einstellungen_vorgabe()
    assert code == 0 and gesehen["adresse"] == (vorgabe.host, 8159) and gesehen["laeuft"]
    assert gesehen["kind"] is None
    fragen = gesehen["fragen"]
    assert isinstance(fragen, functools.partial) and fragen.func is fragen_im_prozess
    fenster = Path(pc_browser.__file__).resolve().parent / "pcb_fenster.py"
    assert fragen.keywords == {"befehl": [sys.executable, str(fenster)]}
    einstellung = tmp_path / "VibeMind" / "pc-browser" / "einstellungen.json"
    assert gesehen["handeln_an"]() is False
    einstellung.parent.mkdir(parents=True)
    einstellung.write_text('{"handeln": true}', encoding="utf-8")
    assert gesehen["handeln_an"]() is True
    assert "k-geheim" not in (tmp_path / "l.log").read_text(encoding="utf-8")


# --- Aufgaben-Skript (nur gelesen, nie ausgeführt) --------------------------------------------------------------

def test_aufgabe_skript_vertrag():
    skript = (Path(__file__).resolve().parents[1] / "pc_browser" / "pc_browser_aufgabe.ps1").read_text(
        encoding="utf-8")
    assert "$taskName = 'VibeMind PC-Browser'" in skript
    assert "param([switch]$Install, [switch]$Remove, [switch]$Stop)" in skript
    for teil in ("-RestartCount 999", "-RestartInterval (New-TimeSpan -Minutes 1)",
                 "-ExecutionTimeLimit (New-TimeSpan -Seconds 0)", "-MultipleInstances IgnoreNew", "-AtLogOn",
                 "-Priority 4",
                 "Stop-ScheduledTask -TaskName $taskName", "Unregister-ScheduledTask", "pythonw.exe", "python.exe",
                 r"logs\rowboat\pc_browser.log", "'pc_browser.py'", "Betreiber-OK"):
        assert teil in skript, teil
    assert "Stop-Process" not in skript and "taskkill" not in skript.lower()
    assert "New-NetFirewallRule" not in skript


# --- Anschluss an das echte Programm: eigener Tab, Ort, Zustand der Erweiterung ---------------------------------

ANDERER_RECHNER = ("Der Arbeits-Tab steht jetzt auf einem anderen Rechner: anders.example. Um dort zu lesen, einen "
                   "neuen Aufruf ohne goto senden (zum Beispiel snapshot); der Betreiber bestätigt ihn am PC.")
ADRESSE_NICHT_ERLAUBT = pc_browser._ADRESSE_NICHT_ERLAUBT


def test_ergebnis_geht_nur_nach_der_abfrage_zurueck_zeit_um_dazwischen(tmp_path):
    uhr = Uhr()
    k = MerkKind(bei={"snapshot": lambda: setattr(uhr, "t", 50.0)})
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich, uhr=uhr)
    r = d.ausfuehren(["snapshot"], "z")
    assert (r["art"], r["ergebnisse"]) == ("zeit_um", [])
    assert [b for b, _, _ in k.gerufen] == ["tab new", "snapshot"] and k.abfragen == []


def test_weiterleitung_auf_anderen_rechner_bricht_ab_und_zeigt_ihn_beim_naechsten_aufruf(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://weiter.example/a", "snapshot"], "z")
    assert r == {"ok": False, "art": "anderer_rechner", "meldung": ANDERER_RECHNER, "ergebnisse": []}
    assert protokoll() == ["tab new", "goto https://weiter.example/a"]         # ``snapshot`` ging nicht hinaus
    assert (e.tab[-1][0], e.tab[-1][1]) == ("gesetzt", "anders.example")       # die Erlaubnis-Stelle kennt den Ort
    # Ein Aufruf ohne ``goto`` liest dort, im selben Tab; bestätigt hat ihn die Erlaubnis-Stelle.
    r = d.ausfuehren(["snapshot"], "z")
    assert r["ok"] is True and len(e.aufrufe) == 2
    assert protokoll() == ["tab new", "goto https://weiter.example/a", "snapshot"]


def test_weiterleitung_ins_eigene_netz_wird_nie_gelesen(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://nachinnen.example/", "snapshot"], "z")
    assert r == {"ok": False, "art": "nicht_erlaubt", "meldung": ADRESSE_NICHT_ERLAUBT, "ergebnisse": []}
    # Auch der nächste Aufruf liest dort nicht, und am PC erscheint dafür keine Frage.
    r = d.ausfuehren(["snapshot"], "z")
    assert r == {"ok": False, "art": "nicht_erlaubt", "meldung": ADRESSE_NICHT_ERLAUBT}
    assert len(e.aufrufe) == 1 and protokoll() == ["tab new", "goto https://nachinnen.example/"]


def test_ort_beim_naechsten_aufruf_mit_namensaufloesung_geprueft(tmp_path):
    antworten = {"weiter.example": [OEFFENTLICH], "anders.example": ["10.0.0.7"]}
    e = Ja()
    d, protokoll = dienst(tmp_path, e, aufloesen=lambda rechner: antworten[rechner])
    assert d.ausfuehren(["goto https://weiter.example/a"], "z")["art"] == "anderer_rechner"
    r = d.ausfuehren(["snapshot"], "z")                                       # der Name zeigt ins eigene Netz
    assert r == {"ok": False, "art": "nicht_erlaubt", "meldung": ADRESSE_NICHT_ERLAUBT}
    assert len(e.aufrufe) == 1 and "snapshot" not in protokoll()


def test_seite_springt_beim_lesen_weiter_ergebnis_bleibt_zurueck(tmp_path):
    e = Ja()
    d, _ = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://example.org", "get wechsel", "get title"], "z")
    assert (r["art"], r["meldung"]) == ("anderer_rechner", ANDERER_RECHNER)
    assert [x["befehl"] for x in r["ergebnisse"]] == ["goto https://example.org"]
    assert "anders.example" not in json.dumps(r["ergebnisse"])                # der dort gelesene Text bleibt am PC


def test_klick_fuehrt_auf_anderen_rechner_danach_wird_nicht_weitergelesen(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://example.org", "click wechsel", "snapshot"], "z")
    assert (r["art"], [x["befehl"] for x in r["ergebnisse"]]) == ("anderer_rechner", ["goto https://example.org"])
    assert protokoll() == ["tab new", "goto https://example.org", "click wechsel"]
    assert (e.tab[-1][0], e.tab[-1][1]) == ("gesetzt", "anders.example")


def test_klick_fuehrt_ins_eigene_netz(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://example.org", "click nachinnen", "snapshot"], "z")
    assert (r["art"], r["meldung"]) == ("nicht_erlaubt", ADRESSE_NICHT_ERLAUBT)
    assert "snapshot" not in protokoll() and e.tab[-1][0] == "unbekannt"


@pytest.mark.parametrize("befehl, art, meldung", [
    ("click tabtausch", "tab_gewechselt",
     "Der Arbeits-Tab der Brücke ist nicht mehr der aktuelle Tab. Den Aufruf mit goto neu senden."),
    ("click zu", "tab_geschlossen", "Der Arbeits-Tab ist geschlossen worden. Den Aufruf mit goto neu senden."),
    ("click kaputt", "fehler", "Der Browser meldet einen Fehler bei: click."),
])
def test_fremder_tab_kein_tab_oder_unklare_antwort_danach_neuer_tab(tmp_path, befehl, art, meldung):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://example.org", befehl, "snapshot"], "z")
    assert (r["ok"], r["art"], r["meldung"]) == (False, art, meldung)
    assert [x["befehl"] for x in r["ergebnisse"]] == ["goto https://example.org"]
    assert protokoll() == ["tab new", "goto https://example.org", befehl]     # kein Befehl in einem fremden Tab
    assert e.tab[-1][0] == "unbekannt"
    # Der nächste Aufruf arbeitet in einem neuen eigenen Tab.
    assert d.ausfuehren(["goto https://example.org", "get title"], "z")["ok"] is True
    assert protokoll()[3:] == ["tab new", "goto https://example.org", "get title"]


def test_fremder_tab_schon_vor_dem_aufruf_neuer_tab_ohne_befehl_im_fremden(tmp_path):
    class Tauscht(Kind):
        """Zwischen zwei Aufrufen macht der Betreiber einen anderen Tab zum aktuellen."""

        tauschen = False

        def rufen(self, werkzeug, argumente, zeitlimit_s, **kw):
            if self.tauschen:
                self.tauschen = False
                super().rufen(werkzeug, {pc_browser.ARGUMENT: "click tabtausch"}, 10, neu_starten=False)
            return super().rufen(werkzeug, argumente, zeitlimit_s, **kw)

    e = Ja()
    d, protokoll = dienst(tmp_path, e, kind_bauen=lambda datei: Tauscht(
        [sys.executable, str(PLATZHALTER), "--protokoll", str(datei)]))
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    d._kind.tauschen = True
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    # Die Abfrage vor der Bestätigung sieht den fremden Tab: ``snapshot`` läuft erst nach einem neuen ``tab new``.
    assert protokoll(alles=True)[2:] == [STAND, "click tabtausch", STAND, "tab new", "snapshot", STAND]
    assert e.tab[-1][0] == "unbekannt"
    # Dasselbe vor einem ``goto``: es lenkt nie den fremden Tab um, sondern läuft in einem neuen eigenen.
    d._kind.tauschen = True
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    assert protokoll(alles=True)[8:] == ["click tabtausch", STAND, "tab new", "goto https://example.org", STAND]


def test_tab_wird_auch_nach_der_bestaetigung_noch_einmal_geprueft(tmp_path):
    class TauschtBeimFenster(Ja):
        """Während das Fenster offen ist, macht der Betreiber einen anderen Tab zum aktuellen."""

        kind: Kind | None = None

        def entscheiden(self, befehle, zweck: str) -> Entscheid:
            if self.kind is not None:
                self.kind.rufen(pc_browser.WERKZEUG, {pc_browser.ARGUMENT: "click tabtausch"}, 10,
                                neu_starten=False)
            return super().entscheiden(befehle, zweck)

    e = TauschtBeimFenster()
    d, protokoll = dienst(tmp_path, e)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    e.kind = d._kind
    r = d.ausfuehren(["goto https://example.com", "snapshot"], "z")
    assert (r["art"], r["ergebnisse"]) == ("tab_gewechselt", [])
    assert protokoll()[2:] == ["click tabtausch"]                             # kein ``goto`` im fremden Tab


def test_ort_wird_vor_der_bestaetigung_abgefragt_und_bei_nein_geht_nichts_hinaus(tmp_path):
    class Merkt(Nein):
        def entscheiden(self, befehle, zweck: str) -> Entscheid:
            self.vorher = self.protokoll(True)
            return super().entscheiden(befehle, zweck)

    ja = Ja()
    d, protokoll = dienst(tmp_path, ja)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    nein = Merkt()
    nein.protokoll = protokoll
    d._erlaubnis = nein
    assert d.ausfuehren(["get title"], "z")["art"] == "abgelehnt"
    erstes = list(nein.vorher)
    assert erstes == ["tab new", "goto https://example.org", STAND, STAND]
    assert protokoll(alles=True) == erstes                                    # nach dem Nein: nichts
    # Auch vor einem ``goto`` fragt der Dienst, ob sein Tab noch der aktuelle ist; sonst geht nichts hinaus.
    assert d.ausfuehren(["goto https://example.org"], "z")["art"] == "abgelehnt"
    assert nein.vorher == [*erstes, STAND] and protokoll(alles=True) == nein.vorher


def test_unerwartete_antwort_auf_tab_new_kein_befehl_ohne_eigenen_tab(tmp_path):
    class OhneNummer(MerkKind):
        def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
            antwort = super().rufen(werkzeug, argumente, zeitlimit_s, neu_starten=neu_starten)
            return "ok: tab new" if argumente[pc_browser.ARGUMENT] == pc_browser.TAB_NEU else antwort

    k = OhneNummer()
    e = Ja()
    d = Dienst(erlaubnis=e, kind=k, log=logging.getLogger("t"), aufloesen=oeffentlich)
    r = d.ausfuehren(["goto https://example.org", "snapshot"], "z")
    assert (r["art"], r["meldung"]) == ("fehler", "Der Browser meldet einen Fehler bei: tab.")
    assert [b for b, _, _ in k.gerufen] == ["tab new"] and k.abfragen == []
    # Auch der nächste Aufruf versucht zuerst wieder einen eigenen Tab.
    d.ausfuehren(["goto https://example.org"], "z")
    assert [b for b, _, _ in k.gerufen] == ["tab new", "tab new"]


def _mit_zustand(tmp_path: Path):
    zustand = tmp_path / "zustand.txt"

    def bauen(datei: Path) -> Kind:
        return Kind([sys.executable, str(PLATZHALTER), "--protokoll", str(datei), "--zustand-datei", str(zustand)])

    return zustand, bauen


@pytest.mark.parametrize("zustand_text, art, teile", [
    ("kein_browser", "chrome_nicht_verbunden", ()),
    ("kopplung", "kopplung", ("Allow", "Code 123 456")),
    ("kopplung_ohne_code", "kopplung", ("Allow",)),
    ("pausiert", "pausiert", ("pausiert", "Resume")),
    ("erweiterung_alt", "version", ("passen nicht zusammen",)),
])
def test_zustand_der_erweiterung_beim_ersten_aufruf(tmp_path, zustand_text, art, teile):
    zustand, bauen = _mit_zustand(tmp_path)
    zustand.write_text(zustand_text, encoding="utf-8")
    e = Ja()
    d, protokoll = dienst(tmp_path, e, kind_bauen=bauen)
    r = d.ausfuehren(["goto https://example.org", "snapshot"], "z")
    assert (r["ok"], r["art"], r["ergebnisse"]) == (False, art, [])
    for teil in teile:
        assert teil in r["meldung"], teil
    assert "Code" in r["meldung"] or zustand_text != "kopplung"
    assert ("Code" in r["meldung"]) == (zustand_text == "kopplung")
    assert "popup" not in r["meldung"] and "chrome://" not in r["meldung"]    # nie der Wortlaut des Programms
    assert protokoll() == ["tab new"]
    # Ist die Erweiterung wieder bereit, klappt der nächste Aufruf mit einem eigenen Tab.
    zustand.write_text("", encoding="utf-8")
    assert d.ausfuehren(["goto https://example.org", "snapshot"], "z")["ok"] is True
    assert protokoll() == ["tab new", "tab new", "goto https://example.org", "snapshot"]


def test_erweiterung_pausiert_zwischen_zwei_aufrufen_keine_frage_am_pc(tmp_path):
    zustand, bauen = _mit_zustand(tmp_path)
    e = Ja()
    d, protokoll = dienst(tmp_path, e, kind_bauen=bauen)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    zustand.write_text("pausiert", encoding="utf-8")
    r = d.ausfuehren(["snapshot"], "z")
    assert (r["art"], r["ergebnisse"]) == ("pausiert", [])
    assert len(e.aufrufe) == 1 and "snapshot" not in protokoll()              # niemand wurde am PC gefragt
    zustand.write_text("", encoding="utf-8")
    assert d.ausfuehren(["snapshot"], "z")["ok"] is True
    assert protokoll() == ["tab new", "goto https://example.org", "snapshot"]  # derselbe Tab, kein neuer


def test_log_nennt_weder_adresse_noch_code(tmp_path, caplog):
    zustand, bauen = _mit_zustand(tmp_path)
    zustand.write_text("kopplung", encoding="utf-8")
    d, _ = dienst(tmp_path, Ja(), kind_bauen=bauen)
    with caplog.at_level(logging.DEBUG):
        d.ausfuehren(["goto https://example.org"], "z")
        zustand.write_text("", encoding="utf-8")
        d.ausfuehren(["goto https://weiter.example/geheim", "snapshot"], "z")
    assert "123 456" not in caplog.text and "geheim" not in caplog.text and "mail.example" not in caplog.text


def test_main_baut_das_kind_aus_der_einstellung_und_startet_es_nicht(tmp_path, monkeypatch):
    gesehen: dict = {}

    class FalscherServer:
        def __init__(self, adresse, handler):
            pass

        def serve_forever(self):
            pass

        def server_close(self):
            pass

    def dienst_merken(**kw):
        gesehen["kind"] = kw["kind"]
        return Dienst(**kw)

    ordner = tmp_path / "werkzeug"
    paket = ordner / "node_modules" / "@browsermcp" / "mcp"
    (paket / "dist").mkdir(parents=True)
    (paket / "dist" / "index.js").write_text("// Nachbau", encoding="utf-8")
    (paket / "package.json").write_text(json.dumps({"version": "2.5.0"}), encoding="utf-8")
    einstellung = tmp_path / "VibeMind" / "pc-browser" / "einstellungen.json"
    einstellung.parent.mkdir(parents=True)
    einstellung.write_text(json.dumps({"node": sys.executable, "werkzeug_ordner": str(ordner)}), encoding="utf-8")
    monkeypatch.setattr(pc_browser, "Dienst", dienst_merken)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log = tmp_path / "l.log"
    assert pc_browser.main(["--log", str(log)], tresor=lambda n: "k", schlafen=lambda s: None,
                           server_klasse=FalscherServer) == 0
    k = gesehen["kind"]
    assert isinstance(k, Kind) and k._befehl == [sys.executable, str(paket / "dist" / "index.js")]
    assert k.laeuft() is False and k.starts == 0                              # erst ein bestätigter Aufruf startet es
    text = log.read_text(encoding="utf-8")
    assert "eingerichtet: ja" in text and str(ordner) not in text and "node_modules" not in text
    # Liegt dort eine andere Version, bleibt die Brücke ohne Programm und sagt im Log nur den Grund.
    (paket / "package.json").write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
    pc_browser.main(["--log", str(log)], tresor=lambda n: "k", schlafen=lambda s: None, server_klasse=FalscherServer)
    assert gesehen["kind"] is None
    assert "eingerichtet: nein (andere Version)" in log.read_text(encoding="utf-8")


def test_dialog_auf_der_seite_klare_meldung_und_danach_neuer_tab(tmp_path):
    e = Ja()
    d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["goto https://dialog.example/", "snapshot"], "z")
    assert r == {"ok": False, "art": "dialog", "meldung": pc_browser._DIALOG, "ergebnisse": []}
    assert "Hallo" not in json.dumps(r) and protokoll() == ["tab new", "goto https://dialog.example/"]
    assert d.ausfuehren(["goto https://example.org", "get title"], "z")["ok"] is True
    assert protokoll()[2:] == ["tab new", "goto https://example.org", "get title"]


@pytest.mark.parametrize("laeuft, ok", [("2.5.0", True), ("2.6.0", False), ("2.4.9", False), (None, False)])
def test_nur_mit_der_geprueften_fassung_des_hintergrundprozesses(tmp_path, laeuft, ok, caplog, monkeypatch):
    monkeypatch.setattr(pc_browser, "FASSUNG_WARTEN_S", 0.0)
    k = MerkKind()
    d = Dienst(erlaubnis=Ja(), kind=k, log=logging.getLogger("fassung"), aufloesen=oeffentlich,
               fassung=lambda: laeuft)
    with caplog.at_level(logging.WARNING, logger="fassung"):
        r = d.ausfuehren(["goto https://example.org", "snapshot"], "z")
    if ok:
        assert r["ok"] is True and caplog.text == ""
    else:
        # Unbekannt zählt wie falsch: im Zweifel läuft kein Befehl. Die Meldung sagt, welcher der beiden Fälle es ist.
        meldung = pc_browser._FASSUNG_UNKLAR if laeuft is None else pc_browser._ANDERE_FASSUNG
        assert (r["art"], r["meldung"], r["ergebnisse"]) == ("version", meldung, [])
        assert ("nicht lesbar" in caplog.text) == (laeuft is None)
        assert "2.6.0" not in caplog.text and "2.4.9" not in caplog.text
        assert [b for b, _, _ in k.gerufen] == ["tab new"]                    # kein Befehl des Agenten ging hinaus
        d.ausfuehren(["goto https://example.org"], "z")
        assert [b for b, _, _ in k.gerufen] == ["tab new", "tab new"]         # und es bleibt dabei


def test_fassung_wird_kurz_erneut_gelesen_bevor_die_bruecke_ablehnt(tmp_path, monkeypatch):
    monkeypatch.setattr(pc_browser, "FASSUNG_WARTEN_S", 5.0)
    antworten = [None, None, "2.5.0"]
    d = Dienst(erlaubnis=Ja(), kind=MerkKind(), log=logging.getLogger("fassung"), aufloesen=oeffentlich,
               fassung=lambda: antworten.pop(0))
    assert d.ausfuehren(["goto https://example.org", "snapshot"], "z")["ok"] is True
    assert antworten == []


def test_main_gibt_dem_dienst_die_pruefung_der_fassung(tmp_path, monkeypatch):
    gesehen: dict = {}

    class FalscherServer:
        def __init__(self, adresse, handler):
            pass

        def serve_forever(self):
            pass

        def server_close(self):
            pass

    def dienst_merken(**kw):
        gesehen.update(kw)
        return Dienst(**kw)

    monkeypatch.setattr(pc_browser, "Dienst", dienst_merken)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert pc_browser.main([], tresor=lambda n: "k", schlafen=lambda s: None, server_klasse=FalscherServer) == 0
    assert gesehen["fassung"] is pc_browser.hintergrund_fassung


# --- Log nennt, woran die Prüfung der Befehle scheiterte ---------------------------------------------------------

@pytest.mark.parametrize("befehle, grund, fehlt", [
    (["scroll down"], "scroll", "down"),                                   # Befehl des Programms, nicht freigegeben
    (["cdp Page.navigate"], "cdp", "Page"),
    (["geheimeswort123 abc"], "anderes Wort", "geheimeswort123"),          # kein Befehl des Programms: nie ins Log
    (["snapshot -i"], "snapshot mit -i", "zzz"),
    (["get text --max all"], "get mit --max", "all"),
    (["get text --max=all"], "get mit --max", "all"),
    (["get text --geheim123"], "get mit anderem Schalter", "geheim123"),   # unbekannter Schalter: nie ins Log
    (["find click"], "find mit click", "zzz"),
    (["goto ftp://rechner.example/datei"], "goto", "rechner.example"),
    (["goto http://192.168.1.5/"], "goto", "192.168"),
    (["goto https://example.org", "eval 1"], "eval", "example.org"),       # der erste abgelehnte Befehl zählt
    ([], "Form", "zzz"),
])
def test_log_nennt_woran_die_pruefung_scheiterte_nur_aus_festen_listen(tmp_path, caplog, befehle, grund, fehlt):
    d, protokoll = dienst(tmp_path, Ja())
    with caplog.at_level(logging.INFO):
        r = d.ausfuehren(befehle, "Geheimer Zweck")
    assert r["art"] == "nicht_erlaubt" and protokoll() == []
    assert len(caplog.records) == 1
    zeile = caplog.records[0].getMessage()
    assert zeile.endswith(f"Ausgang nicht_erlaubt, gescheitert an: {grund}"), zeile
    assert fehlt not in zeile and "Geheimer" not in zeile


def test_log_bei_leerem_zweck_nennt_die_form_und_keinen_befehl(tmp_path, caplog):
    d, _ = dienst(tmp_path, Ja())
    with caplog.at_level(logging.INFO):
        d.ausfuehren(["snapshot"], "   ")
    assert caplog.records[0].getMessage().endswith("Ausgang nicht_erlaubt, gescheitert an: Form")


def test_log_ohne_ablehnung_der_pruefung_bleibt_wie_bisher(tmp_path, caplog):
    d, _ = dienst(tmp_path, Ja())
    with caplog.at_level(logging.INFO):
        d.ausfuehren(["goto https://example.org", "get title"], "z")
        d.ausfuehren(["goto https://nachinnen.example/"], "z")              # Adresse im eigenen Netz, kein Befehlswort
    assert [r.getMessage().split("Ausgang ", 1)[1] for r in caplog.records] == ["erlaubt", "nicht_erlaubt"]


# --- Chrome starten und nach Ruhe schließen (nur Attrappen: nichts startet, nichts schließt) ---------------------

import pcb_chrome  # noqa: E402
from pcb_chrome import Chrome, ChromeEinstellung  # noqa: E402

KEIN_BROWSER = ("No browser is connected. Install the Browser MCP extension, or update it to 2.0: open "
                "chrome://extensions, turn on Developer mode and click Update")
CHROME_STARTET = "Chrome startet gerade am PC. Den Aufruf gleich noch einmal senden."
CHROME_NICHT_VERBUNDEN = "Chrome am PC ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden."
FREMDER_TAB = '  3 "Posteingang" \u2014 https://mail.example/ (active)'


class JaMitChrome(Ja):
    """Merkt sich zusätzlich, was ``entscheiden`` zum Start von Chrome bekam."""

    def __init__(self, uhr: Uhr | None = None, fenster_s: float = 0.0) -> None:
        super().__init__()
        self.chrome: list[tuple[bool, float | None]] = []
        self.uhr, self.fenster_s = uhr, fenster_s

    def entscheiden(self, befehle, zweck: str, *, chrome_start: bool, chrome_ruhe_min: float | None) -> Entscheid:
        self.chrome.append((chrome_start, chrome_ruhe_min))
        if self.uhr is not None:
            self.uhr.t += self.fenster_s                                       # so lange stand das Fenster offen
        return super().entscheiden(befehle, zweck)


class NeinMitChrome(JaMitChrome):
    antwort = Nein.antwort


class ChromeKind(MerkKind):
    """``MerkKind`` mit Chrome-Lage: ``kein_browser`` Antworten „kein Browser“ auf ``tab new`` (oder ``alle``);
    ``abfrage`` ersetzt die Antwort auf die Abfrage (eine Ausnahme wird einmal geworfen); ``laeuft_wert`` stellt der
    Test."""

    def __init__(self, *, kein_browser: int = 0, alle: bool = False) -> None:
        super().__init__()
        self.kein_browser = kein_browser
        self.alle = alle
        self.abfrage: object = None
        self.laeuft_wert = True

    def laeuft(self) -> bool:
        return self.laeuft_wert

    def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
        befehl = argumente[pc_browser.ARGUMENT]
        if self.alle and befehl in (pc_browser.TAB_NEU, pc_browser.ABFRAGE):
            (self.gerufen if befehl == pc_browser.TAB_NEU else self.abfragen).append(
                (befehl, zeitlimit_s, neu_starten) if befehl == pc_browser.TAB_NEU else (zeitlimit_s, neu_starten))
            raise KindFehler("werkzeug", KEIN_BROWSER)
        if befehl == pc_browser.TAB_NEU and self.kein_browser > 0:
            self.kein_browser -= 1
            self.gerufen.append((befehl, zeitlimit_s, neu_starten))
            raise KindFehler("werkzeug", KEIN_BROWSER)
        if befehl == pc_browser.ABFRAGE and self.abfrage is not None:
            self.abfragen.append((zeitlimit_s, neu_starten))
            if isinstance(self.abfrage, BaseException):
                fehler, self.abfrage = self.abfrage, None
                raise fehler
            return str(self.abfrage)
        return super().rufen(werkzeug, argumente, zeitlimit_s, neu_starten=neu_starten)


class ChromeProzess:
    pid = 4242

    def __init__(self) -> None:
        self.code: int | None = None

    def poll(self) -> int | None:
        return self.code


class ChromeLage:
    """Ein echtes ``pcb_chrome.Chrome`` auf Attrappen: Starten und Schließen werden nur gemerkt."""

    def __init__(self, uhr: Uhr, *, laeuft: bool = False, starten: bool = True, schliessen: bool = True,
                 start_fehler: bool = False) -> None:
        self.einst = ChromeEinstellung(starten=starten, schliessen=schliessen, ruhe_s=300.0)
        self.laeuft = laeuft
        self.start_fehler = start_fehler
        self.starts: list[tuple[str, str | None]] = []
        self.geschlossen: list[int] = []
        self.fenster = 1
        self.prozess = ChromeProzess()
        self.chrome = Chrome(lambda: self.einst, laeuft=lambda: self.laeuft, starten=self._starten,
                             fenster_schliessen=self._schliessen, programm_finden=lambda e: "prog/chrome.exe",
                             log=logging.getLogger("test_pc_browser"), uhr=uhr)

    def _starten(self, programm: str, profil: str | None) -> ChromeProzess:
        self.starts.append((programm, profil))
        if self.start_fehler:
            raise OSError("geht nicht")
        self.laeuft = True
        self.prozess = ChromeProzess()
        return self.prozess

    def _schliessen(self, pid: int) -> int:
        self.geschlossen.append(pid)
        return self.fenster


class Gestellt:
    def __init__(self, sekunden: float, fn) -> None:
        self.sekunden, self.fn, self.verworfen = sekunden, fn, False

    def cancel(self) -> None:
        self.verworfen = True


class Wecker:
    def __init__(self) -> None:
        self.gestellt: list[Gestellt] = []

    def __call__(self, sekunden: float, fn) -> Gestellt:
        self.gestellt.append(Gestellt(sekunden, fn))
        return self.gestellt[-1]

    def aktiv(self) -> list[Gestellt]:
        return [w for w in self.gestellt if not w.verworfen]


def chrome_dienst(*, erlaubnis: Platz | None = None, kind_: ChromeKind | None = None, uhr: Uhr | None = None,
                  **lage):
    uhr = uhr or Uhr()
    c = ChromeLage(uhr, **lage)
    k = kind_ or ChromeKind()
    e = erlaubnis or JaMitChrome()
    pausen: list[float] = []

    def schlafen(s: float) -> None:
        pausen.append(s)
        uhr.t += s

    w = Wecker()
    d = Dienst(erlaubnis=e, kind=k, log=logging.getLogger("test_pc_browser"), aufloesen=oeffentlich, uhr=uhr,
               chrome=c.chrome, schlafen=schlafen, wecker=w)
    _GESTARTET.append(d)
    return d, c, k, e, w, pausen, uhr


def _agent_befehle(k: MerkKind) -> list[str]:
    return [b for b, _, _ in k.gerufen if b != pc_browser.TAB_NEU]


def test_chrome_vorgaben():
    assert (pc_browser.CHROME_WARTEN_S, pc_browser._CHROME_STARTET) == (25.0, CHROME_STARTET)


def test_chrome_laeuft_schon_nichts_aendert_sich():
    d, c, k, e, w, pausen, _ = chrome_dienst(laeuft=True)
    assert d.ausfuehren(["goto https://example.org", "get title"], "z")["ok"] is True
    assert e.chrome == [(False, None)] and c.starts == [] and pausen == []
    assert w.gestellt == [] and c.geschlossen == []                           # nie ein Wecker, nie schließen
    assert d.ausfuehren(["get title"], "z")["ok"] is True
    assert w.gestellt == [] and c.geschlossen == []


def test_chrome_laeuft_nicht_hinweis_start_nach_erlauben_und_warten_bis_verbunden():
    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=ChromeKind(kein_browser=2))
    r = d.ausfuehren(["goto https://example.org", "get title"], "z")
    assert r["ok"] is True and [x["befehl"] for x in r["ergebnisse"]] == ["goto https://example.org", "get title"]
    assert e.chrome == [(True, 5.0)]                                          # das Fenster bekam den Hinweis
    assert c.starts == [("prog/chrome.exe", None)]                            # genau ein Start
    assert [b for b, _, _ in k.gerufen] == ["tab new"] * 3 + ["goto https://example.org", "get title"]
    assert pausen == [1.0, 1.0]                                               # zwischen den Versuchen geschlafen


def test_chrome_nein_am_fenster_kein_start():
    d, c, k, e, w, pausen, _ = chrome_dienst(erlaubnis=NeinMitChrome())
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r["art"] == "abgelehnt" and e.chrome == [(True, 5.0)]
    assert c.starts == [] and k.gerufen == [] and w.gestellt == []


def test_chrome_starten_abgestellt_wie_heute():
    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=ChromeKind(alle=True), starten=False)
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r == {"ok": False, "art": "chrome_nicht_verbunden", "meldung": CHROME_NICHT_VERBUNDEN, "ergebnisse": []}
    assert e.chrome == [(False, None)] and c.starts == [] and pausen == [] and w.gestellt == []


def test_chrome_schliessen_abgestellt_hinweis_ohne_minuten():
    d, c, k, e, w, pausen, _ = chrome_dienst(schliessen=False)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    assert e.chrome == [(True, None)] and len(c.starts) == 1


def test_chrome_startet_aber_die_erweiterung_verbindet_sich_nicht_in_der_zeit():
    d, c, k, e, w, pausen, uhr = chrome_dienst(kind_=ChromeKind(alle=True))
    r = d.ausfuehren(["goto https://example.org", "get title"], "z")
    assert r == {"ok": False, "art": "chrome_startet", "meldung": CHROME_STARTET, "ergebnisse": []}
    assert _agent_befehle(k) == []                                            # kein Befehl des Aufrufers lief
    assert len(c.starts) == 1 and set(pausen) == {1.0}
    assert uhr.t == 25.0 and len(k.gerufen) == 26                             # 25 s ab dem Start, Abstand 1 s
    assert all(f <= pc_browser.BEFEHL_ZEITLIMIT_S for _, f, _ in k.gerufen)


def test_chrome_warten_endet_wenn_vom_aufruf_weniger_als_8_sekunden_bleiben():
    uhr = Uhr()
    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=ChromeKind(alle=True), uhr=uhr,
                                             erlaubnis=JaMitChrome(uhr, fenster_s=40.0))
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r["art"] == "chrome_startet" and len(c.starts) == 1
    assert uhr.t == 43.0 and len(pausen) == 3                                 # bei 7 s Rest ist Schluss
    assert [f for _, f, _ in k.gerufen] == [10.0, 9.0, 8.0, 7.0]              # jeder Versuch hält die Frist ein


def test_chrome_andere_fehlerart_bricht_das_warten_sofort_ab():
    class Kopplung(ChromeKind):
        def rufen(self, werkzeug, argumente, zeitlimit_s, *, neu_starten=True):
            if argumente[pc_browser.ARGUMENT] == pc_browser.TAB_NEU:
                self.gerufen.append((pc_browser.TAB_NEU, zeitlimit_s, neu_starten))
                raise KindFehler("werkzeug", "Click Allow in the Browser MCP extension's popup. The code is 123 456")
            return super().rufen(werkzeug, argumente, zeitlimit_s, neu_starten=neu_starten)

    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=Kopplung())
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r["art"] == "kopplung" and len(k.gerufen) == 1 and pausen == []


def test_chrome_zeitablauf_beim_tab_neu_nach_eigenem_start_wird_wiederholt():
    class Langsam(ChromeKind):
        def rufen(self, werkzeug, argumente, zeitlimit_s, *, neu_starten=True):
            if argumente[pc_browser.ARGUMENT] == pc_browser.TAB_NEU and len(self.gerufen) < 1:
                self.gerufen.append((pc_browser.TAB_NEU, zeitlimit_s, neu_starten))
                raise KindFehler("zeit")
            return super().rufen(werkzeug, argumente, zeitlimit_s, neu_starten=neu_starten)

    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=Langsam())
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    assert pausen == [1.0] and [b for b, _, _ in k.gerufen] == ["tab new", "tab new", "goto https://example.org"]


def test_chrome_ohne_eigenen_start_kein_warten():
    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=ChromeKind(alle=True), laeuft=None)   # unbekannt: kein Start
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r["art"] == "chrome_nicht_verbunden" and e.chrome == [(False, None)]
    assert c.starts == [] and pausen == [] and len(k.gerufen) == 1


def test_chrome_start_scheitert():
    d, c, k, e, w, pausen, _ = chrome_dienst(start_fehler=True)
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert r == {"ok": False, "art": "chrome_nicht_verbunden", "meldung": CHROME_NICHT_VERBUNDEN}
    assert len(c.starts) == 1 and k.gerufen == [] and w.gestellt == []


def test_chrome_frueherer_start_zweiter_aufruf_innerhalb_von_60_sekunden():
    d, c, k, e, w, pausen, uhr = chrome_dienst(kind_=ChromeKind(alle=True))
    assert d.ausfuehren(["goto https://example.org"], "z")["art"] == "chrome_startet"      # bis 25 s gewartet
    uhr.t = 59.0
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert (r["art"], r["meldung"]) == ("chrome_startet", CHROME_STARTET)
    assert len(c.starts) == 1 and len(pausen) == 25                           # kein zweiter Start, kein Warten
    uhr.t = 60.0
    assert d.ausfuehren(["goto https://example.org"], "z")["art"] == "chrome_nicht_verbunden"


def test_chrome_vom_betreiber_geschlossen_waehrend_der_tab_offen_war():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True
    c.prozess.code = 0                                                        # der Betreiber schließt Chrome
    c.laeuft = False
    k.ort = "about:blank"                                                     # ein neuer Tab ist leer
    k.abfrage = KindFehler("werkzeug", KEIN_BROWSER)
    k.kein_browser = 1
    r = d.ausfuehren(["get title"], "z")
    assert r["ok"] is True and e.chrome == [(True, 5.0), (True, 5.0)] and len(c.starts) == 2


def test_wecker_nach_jedem_aufruf_mit_eigenem_chrome_neu_gestellt():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    assert [x.sekunden for x in w.gestellt] == [300.0] and w.aktiv() == w.gestellt
    d.ausfuehren(["get title"], "z")
    assert len(w.gestellt) == 2 and w.aktiv() == [w.gestellt[1]]             # der vorige ist verworfen
    d.ausfuehren(["eval 1"], "z")                                             # auch ein abgelehnter Aufruf
    assert len(w.gestellt) == 3 and w.aktiv() == [w.gestellt[2]]


def test_wecker_mehrere_fenster_chrome_bleibt_offen(caplog):
    """Ein zweites Fenster (anderes Profil, Inkognito) zeigt die Tab-Liste nicht: dann schließt die Brücke nie."""
    d, c, k, e, w, pausen, _ = chrome_dienst()
    c.fenster = pcb_chrome.MEHRERE_FENSTER
    d.ausfuehren(["goto https://example.org"], "z")
    stand = list(e.tab)
    with caplog.at_level(logging.INFO, logger="test_pc_browser"):
        w.gestellt[-1].fn()
    assert c.chrome.selbst_gestartet() is False                               # gehört jetzt dem Betreiber
    assert "Chrome bleibt offen (mehr als ein Fenster)" in caplog.text
    assert "Chrome nach Ruhe geschlossen" not in caplog.text
    assert e.tab == stand                                                     # der Arbeits-Tab gilt weiter als offen


def test_wecker_keine_fremden_tabs_chrome_wird_geschlossen(caplog):
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    with caplog.at_level(logging.INFO, logger="test_pc_browser"):
        w.gestellt[-1].fn()
    assert c.geschlossen == [4242] and c.chrome.selbst_gestartet() is False
    assert k.abfragen[-1] == (pc_browser.VORAB_ZEITLIMIT_S, False)            # nie ein Start des Kinds
    assert "Chrome nach Ruhe geschlossen" in caplog.text
    assert e.tab[-1][0] == "unbekannt"
    # Der Arbeits-Tab gilt als geschlossen: der nächste Aufruf öffnet einen neuen.
    c.laeuft = True
    k.ort = "about:blank"
    assert d.ausfuehren(["get title"], "z")["ok"] is True
    assert [b for b, _, _ in k.gerufen] == ["tab new", "goto https://example.org", "tab new", "get title"]
    assert len(w.gestellt) == 1                                               # ohne eigenen Chrome kein Wecker mehr


@pytest.mark.parametrize("abfrage", [
    f'\u2713 tab list\n{FREMDER_TAB}\n* 1 "T" \u2014 about:blank (yours)\n\u2713 get url\nabout:blank',
    "irgendetwas anderes",
    KindFehler("werkzeug", KEIN_BROWSER),
    KindFehler("zeit"),
])
def test_wecker_fremde_tabs_oder_unlesbare_liste_bleibt_offen(caplog, abfrage):
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    k.abfrage = abfrage
    with caplog.at_level(logging.INFO, logger="test_pc_browser"):
        w.gestellt[-1].fn()
    assert c.geschlossen == [] and c.chrome.selbst_gestartet() is False      # gehört jetzt dem Betreiber
    assert "Chrome bleibt offen" in caplog.text
    d.ausfuehren(["get title"], "z")
    assert len(w.gestellt) == 1                                               # und bekommt keinen Wecker mehr


def test_wecker_kind_laeuft_nicht_kein_start_nicht_geschlossen():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    vorher = (list(k.gerufen), list(k.abfragen))
    k.laeuft_wert = False
    w.gestellt[-1].fn()
    assert (k.gerufen, k.abfragen) == vorher                                  # nichts ans Kind, kein Start
    assert c.geschlossen == [] and c.chrome.selbst_gestartet() is False


def test_wecker_waehrend_eines_aufrufs_neu_gestellt():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    abfragen = len(k.abfragen)
    assert d._sperre.acquire(blocking=False)                                  # ein Aufruf läuft gerade
    try:
        w.gestellt[-1].fn()
    finally:
        d._sperre.release()
    assert len(w.gestellt) == 2 and w.gestellt[1].sekunden == 300.0
    assert c.geschlossen == [] and len(k.abfragen) == abfragen and c.chrome.selbst_gestartet() is True
    w.gestellt[1].fn()                                                        # danach läuft er normal ab
    assert c.geschlossen == [4242]


def test_wecker_schliessen_abgestellt_tut_nichts():
    d, c, k, e, w, pausen, _ = chrome_dienst(schliessen=False)
    d.ausfuehren(["goto https://example.org"], "z")
    abfragen = len(k.abfragen)
    w.gestellt[-1].fn()
    assert c.geschlossen == [] and len(k.abfragen) == abfragen and c.chrome.selbst_gestartet() is True


def test_wecker_ausnahme_beendet_den_dienst_nicht(caplog):
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    k.abfrage = RuntimeError("geheimer Text")
    with caplog.at_level(logging.INFO, logger="test_pc_browser"):
        w.gestellt[-1].fn()
    assert c.geschlossen == [] and c.chrome.selbst_gestartet() is False
    assert "RuntimeError" in caplog.text and "geheim" not in caplog.text
    k.abfrage = None
    assert d.ausfuehren(["get title"], "z")["ok"] is True                    # der Dienst arbeitet weiter


def test_wecker_verworfener_wecker_tut_nichts():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    d.ausfuehren(["get title"], "z")
    abfragen = len(k.abfragen)
    w.gestellt[0].fn()                                                        # lief ab, kurz bevor er verworfen wurde
    assert c.geschlossen == [] and len(k.abfragen) == abfragen and len(w.gestellt) == 2


def test_stoppen_verwirft_den_wecker_und_schliesst_chrome_nicht():
    d, c, k, e, w, pausen, _ = chrome_dienst()
    d.ausfuehren(["goto https://example.org"], "z")
    d.stoppen()
    assert w.aktiv() == [] and c.geschlossen == []
    w.gestellt[0].fn()
    assert c.geschlossen == []


def test_wecker_vorgabe_ist_ein_daemon_timer(monkeypatch):
    gesehen: dict = {}

    class FalscherTimer:
        def __init__(self, sekunden, fn):
            gesehen["sekunden"], gesehen["fn"] = sekunden, fn
            self.daemon = False

        def start(self):
            gesehen["daemon"] = self.daemon

        def cancel(self):
            pass

    monkeypatch.setattr(pc_browser.threading, "Timer", FalscherTimer)
    t = pc_browser._wecker_vorgabe(300.0, print)
    assert isinstance(t, FalscherTimer) and gesehen == {"sekunden": 300.0, "fn": print, "daemon": True}


def test_chrome_log_ohne_adresse_titel_oder_zweck(caplog):
    d, c, k, e, w, pausen, _ = chrome_dienst(kind_=ChromeKind(kein_browser=1))
    with caplog.at_level(logging.INFO, logger="test_pc_browser"):
        d.ausfuehren(["goto https://geheim.example/pfad"], "Geheimer Zweck")
        k.abfrage = f'\u2713 tab list\n{FREMDER_TAB}\n* 1 "Titel" \u2014 https://geheim.example/pfad (yours)\n' \
                    "\u2713 get url\nhttps://geheim.example/pfad"
        w.gestellt[-1].fn()
    neu = [r.getMessage() for r in caplog.records if "Chrome" in r.getMessage()]
    assert neu == ["Chrome von der Brücke gestartet",
                   "Chrome bleibt offen (Tabs des Betreibers oder Liste nicht lesbar)"]
    for zeile in neu:
        for wort in ("geheim", "Geheimer", "mail.example", "Posteingang", "Titel", "prog"):
            assert wort not in zeile


def test_ohne_chrome_ruft_der_dienst_entscheiden_wie_bisher():
    e = Ja()                                                                  # kennt kein chrome_start
    d = Dienst(erlaubnis=e, kind=MerkKind(), log=logging.getLogger("t"), aufloesen=oeffentlich)
    assert d.ausfuehren(["goto https://example.org"], "z")["ok"] is True


def test_main_gibt_dem_dienst_chrome_und_nennt_die_schalter(tmp_path, monkeypatch):
    gesehen: dict = {}

    class FalscherServer:
        def __init__(self, adresse, handler):
            pass

        def serve_forever(self):
            pass

        def server_close(self):
            pass

    def dienst_merken(**kw):
        gesehen.update(kw)
        return Dienst(**kw)

    monkeypatch.setattr(pc_browser, "Dienst", dienst_merken)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log = tmp_path / "l.log"
    assert pc_browser.main(["--log", str(log)], tresor=lambda n: "k", schlafen=lambda s: None,
                           server_klasse=FalscherServer) == 0
    chrome = gesehen["chrome"]
    assert isinstance(chrome, Chrome) and chrome.selbst_gestartet() is False
    assert chrome.einstellung() == ChromeEinstellung()
    assert log.read_text(encoding="utf-8").splitlines()[0].endswith("Chrome starten: ja, schließen: ja")
    # Die Einstellung wird bei jedem Blick neu gelesen.
    einstellung = tmp_path / "VibeMind" / "pc-browser" / "einstellungen.json"
    einstellung.parent.mkdir(parents=True)
    einstellung.write_text('{"chrome_starten": false, "chrome_ruhe_minuten": 9}', encoding="utf-8")
    assert chrome.einstellung() == ChromeEinstellung(starten=False, ruhe_s=540.0)
    pc_browser.main(["--log", str(log)], tresor=lambda n: "k", schlafen=lambda s: None, server_klasse=FalscherServer)
    assert "Chrome starten: nein, schließen: ja" in log.read_text(encoding="utf-8")

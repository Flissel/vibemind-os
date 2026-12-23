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

    def protokoll() -> list[str]:
        return datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []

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
        self.gesendet.append(argumente[pc_browser.ARGUMENT])
        if argumente[pc_browser.ARGUMENT].startswith("goto"):
            raise KindFehler("werkzeug")
        return "ok"

    def stoppen(self) -> None:
        pass


# --- Vorgaben --------------------------------------------------------------------------------------------------

def test_vorgaben():
    assert (pc_browser.PORT, pc_browser.KOPFZEILE, pc_browser.TRESOR_NAME) == (8159, "X-PC-Browser-Key",
                                                                                "PC_BROWSER_KEY")
    assert (pc_browser.BEFEHL_ZEITLIMIT_S, pc_browser.MAX_KOERPER, pc_browser.AUFLOESEN_ZEITLIMIT_S) == (20.0, 130_000,
                                                                                                         5.0)
    assert pc_browser.AUFRUF_BUDGET_S == 50.0
    assert (pc_browser.WERKZEUG, pc_browser.ARGUMENT, pc_browser.TAB_NEU) == ("browser", "command", "tab new")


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
    assert "eval" not in caplog.text


# --- Ort des Arbeits-Tabs an die Erlaubnis-Stelle melden ---------------------------------------------------------

def test_tab_meldungen_bei_erfolg(tmp_path):
    e = Ja()
    d, _ = dienst(tmp_path, e)
    d.ausfuehren(["goto https://example.org", "get title"], "z")
    assert e.tab == [("unbekannt", None, []),                                 # vor dem ersten Befehl (neuer Tab)
                     ("gesetzt", "example.org", ["tab new", "goto https://example.org"])]
    d.ausfuehren(["snapshot"], "z")
    assert len(e.tab) == 2                                                     # Tab bleibt, keine neue Meldung


def test_tab_unbekannt_nach_handeln(tmp_path):
    e = Ja()
    d, _ = dienst(tmp_path, e)
    d.ausfuehren(["goto https://example.org", "click Weiter", "get title"], "z")
    assert [(art, ziel) for art, ziel, _ in e.tab] == [("unbekannt", None), ("gesetzt", "example.org"),
                                                       ("unbekannt", None)]
    assert e.tab[2][2][-1] == "click Weiter"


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
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: get.",
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    assert protokoll() == ["tab new", "snapshot"]                       # ``get title`` ging an keine neue Instanz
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
    (Uhr vorstellen oder eine Ausnahme werfen)."""

    starts = 1

    def __init__(self, bei: dict | None = None) -> None:
        self.gerufen: list[tuple[str, float, bool]] = []
        self.bei = bei or {}

    def laeuft(self) -> bool:
        return True

    def rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float, *, neu_starten: bool = True) -> str:
        befehl = argumente[pc_browser.ARGUMENT]
        self.gerufen.append((befehl, zeitlimit_s, neu_starten))
        aktion = self.bei.get(befehl)
        if isinstance(aktion, BaseException):
            raise aktion
        if aktion is not None:
            aktion()
        return f"ok: {befehl}"

    def stoppen(self) -> None:
        pass


def test_budget_laeuft_vor_dem_zweiten_befehl_ab(tmp_path):
    datei = tmp_path / "befehle.txt"

    def uhr() -> float:            # springt um 100 s, sobald das Kind ``snapshot`` bekommen hat
        return 100.0 if datei.exists() and len(datei.read_text(encoding="utf-8").splitlines()) >= 2 else 0.0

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
    k = MerkKind(bei={"snapshot": lambda: setattr(uhr, "t", 50.0)})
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
                 "Stop-ScheduledTask -TaskName $taskName", "Unregister-ScheduledTask", "pythonw.exe", "python.exe",
                 r"logs\rowboat\pc_browser.log", "'pc_browser.py'", "Betreiber-OK"):
        assert teil in skript, teil
    assert "Stop-Process" not in skript and "taskkill" not in skript.lower()
    assert "New-NetFirewallRule" not in skript

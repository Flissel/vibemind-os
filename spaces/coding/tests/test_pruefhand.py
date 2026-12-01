"""Pruefhand: die Hand des app-tester-Agenten, getestet mit einer nachgemachten Playwright-Seite.

Kein Browser, kein Docker, kein Netz, keine Ports.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

from spaces.coding.pruefhand.hand import Hand, cdp_adresse

URSPRUNG = "http://localhost:3100"


class FalscheSeite:
    """Nur das, was die Hand von einer Playwright-Seite benutzt."""

    def __init__(self) -> None:
        self.url = URSPRUNG + "/"
        self.aufrufe: List[tuple] = []
        self.texte: Dict[str, str] = {"body": "Hallo Welt " * 300, "h1": "Titel"}
        self.fehlt: set = set()
        self.klick_ziel: Dict[str, str] = {}
        self._handler: Dict[str, Callable[[Any], None]] = {}

    def on(self, ereignis: str, f: Callable[[Any], None]) -> None:
        self._handler[ereignis] = f

    def konsole_melden(self, art: str, text: str) -> None:
        class Meldung:
            type = art

            def __init__(self, t: str) -> None:
                self.text = t

        self._handler["console"](Meldung(text))

    def seitenfehler_melden(self, name: str, message: str) -> None:
        class Fehler:
            def __init__(self, n: str, m: str) -> None:
                self.name = n
                self.message = m

        self._handler["pageerror"](Fehler(name, message))

    def antwort_melden(self, url: str, status: int) -> None:
        class Antwort:
            def __init__(self, u: str, s: int) -> None:
                self.url = u
                self.status = s

        self._handler["response"](Antwort(url, status))

    def anfrage_scheitert(self, url: str) -> None:
        class Anfrage:
            def __init__(self, u: str) -> None:
                self.url = u

        self._handler["requestfailed"](Anfrage(url))

    def goto(self, url: str, **kw: Any) -> None:
        self.aufrufe.append(("goto", url))
        self.url = url

    def click(self, sel: str, **kw: Any) -> None:
        if sel in self.fehlt:
            raise TimeoutError("Timeout 5000ms exceeded")
        self.aufrufe.append(("click", sel))
        if sel in self.klick_ziel:
            self.url = self.klick_ziel[sel]

    def select_option(self, sel: str, wert: str, **kw: Any) -> None:
        if sel in self.fehlt:
            raise TimeoutError("Timeout 5000ms exceeded")
        self.aufrufe.append(("select", sel, wert))

    def fill(self, sel: str, text: str, **kw: Any) -> None:
        self.aufrufe.append(("fill", sel, text))

    def inner_text(self, sel: str, **kw: Any) -> str:
        return self.texte[sel]

    def wait_for_selector(self, sel: str, **kw: Any) -> None:
        if sel in self.fehlt:
            raise TimeoutError("Timeout")
        self.aufrufe.append(("warten", sel, kw.get("timeout")))

    def screenshot(self, path: str, **kw: Any) -> None:
        assert kw.get("full_page") is False and kw.get("type") == "png"
        Path(path).write_bytes(b"png")

    def title(self) -> str:
        return "Meine App"


@pytest.fixture
def seite() -> FalscheSeite:
    return FalscheSeite()


@pytest.fixture
def hand(seite: FalscheSeite, tmp_path: Path) -> Hand:
    return Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=lambda url: seite)


def test_oeffnen_nur_im_ursprung(hand: Hand) -> None:
    assert hand.oeffnen("/login")["ok"] is True
    assert hand.oeffnen("http://localhost:3100/a")["ok"] is True
    for fremd in ("http://fremd.example/", "//fremd.example/x", "https://localhost:3100/",
                  "http://localhost:3101/", "http://localhost.evil.example:3100/"):
        assert hand.oeffnen(fremd)["fehler"] == "fremder_ursprung", fremd


def test_oeffnen_verbindet_relativen_pfad_mit_ursprung(hand: Hand, seite: FalscheSeite) -> None:
    hand.oeffnen("/login")
    assert ("goto", "http://localhost:3100/login") in seite.aufrufe


def test_grenze_nach_60_aufrufen(hand: Hand) -> None:
    for _ in range(60):
        hand.seite()
    assert hand.seite()["fehler"] == "grenze_erreicht"


def test_befund_geht_auch_nach_der_grenze_aber_nur_fuenfmal(hand: Hand, tmp_path: Path) -> None:
    for _ in range(60):
        hand.konsole()
    voll = hand.seite()
    assert voll["fehler"] == "grenze_erreicht" and "befund_abgeben" in voll["hinweis"]
    for _ in range(4):
        assert hand.befund_abgeben({})["fehler"] == "befund_unvollstaendig"
    gruen = {"funktionen": [], "konsole": [], "netz": [], "gesamt": "gruen"}
    assert hand.befund_abgeben(gruen) == {"ok": True}
    assert (tmp_path / "befund.json").exists()
    assert hand.befund_abgeben(gruen) == {"fehler": "grenze_erreicht"}  # der sechste Versuch


def test_befund_verbraucht_keinen_werkzeugaufruf(tmp_path: Path, seite: FalscheSeite) -> None:
    h = Hand("http://x:9223", URSPRUNG, tmp_path, grenze=1, verbinden=lambda url: seite)
    assert "fehler" in h.befund_abgeben({})
    assert h.seite()["ok"] is True


def test_auswaehlen_in_einer_auswahlliste(hand: Hand, seite: FalscheSeite) -> None:
    assert hand.auswaehlen("#steuer", "7") == {"ok": True}
    assert ("select", "#steuer", "7") in seite.aufrufe
    seite.fehlt.add("#weg")
    assert "fehler" in hand.auswaehlen("#weg", "x")


def test_konsole_und_netz_nur_seit_letztem_aufruf(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()  # verbindet
    seite.konsole_melden("error", "TypeError: x is undefined")
    assert hand.konsole() == ["error: TypeError: x is undefined"]
    assert hand.konsole() == []
    seite.antwort_melden("http://localhost:3100/api/todo", 500)
    seite.antwort_melden("http://localhost:3100/api/ok", 200)
    assert hand.netz() == ["500 /api/todo"]
    assert hand.netz() == []
    seite.anfrage_scheitert("http://localhost:3100/api/weg")
    assert hand.netz() == ["fehlgeschlagen /api/weg"]


def test_klicken_tippen_text_warten(hand: Hand, seite: FalscheSeite) -> None:
    assert hand.klicken("#a")["ok"] is True
    assert hand.tippen("#b", "hi")["ok"] is True
    assert hand.text("h1") == {"ok": True, "text": "Titel"}
    assert hand.warten("#c", 2)["ok"] is True
    assert ("warten", "#c", 2000) in seite.aufrufe
    seite.fehlt.add("#weg")
    assert "fehler" in hand.klicken("#weg")
    assert "fehler" in hand.warten("#weg", 1)


def test_screenshot_nummeriert(hand: Hand, tmp_path: Path) -> None:
    assert hand.screenshot() == {"ok": True, "datei": "1.png"}
    assert hand.screenshot()["datei"] == "2.png"
    assert (tmp_path / "2.png").read_bytes() == b"png"


def test_seite_kuerzt_text(hand: Hand) -> None:
    r = hand.seite()
    assert r["titel"] == "Meine App"
    assert r["adresse"] == URSPRUNG + "/"
    assert 0 < len(r["text"]) <= 2000


def test_befund_wird_gespeichert_und_geprueft(hand: Hand, tmp_path: Path) -> None:
    gut = {"funktionen": [{"name": "Anlegen", "ergebnis": "bestanden", "schritte": ["klick"],
                           "screenshot": "1.png", "fehler": ""}], "konsole": [], "netz": [], "gesamt": "gruen"}
    hand.oeffnen("/favicon.ico")
    assert hand.befund_abgeben(gut)["ok"] is True
    # Danach zeigt der Browser (den der Mensch in der Vorschau sieht) wieder die Startseite der App.
    assert hand._page().url == URSPRUNG + "/"
    assert json.loads((tmp_path / "befund.json").read_text(encoding="utf-8"))["gesamt"] == "gruen"
    assert hand.befund_abgeben({"gesamt": "gruen"})["fehler"] == "befund_unvollstaendig"
    assert "Pflicht" in hand.befund_abgeben({"gesamt": "gruen"})["hinweis"]


def test_befund_form_streng(hand: Hand, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("spaces.coding.pruefhand.hand.BEFUND_VERSUCHE", 99)  # hier geht es um die Form
    def mit(**kw: Any) -> Dict[str, Any]:
        f = {"name": "A", "ergebnis": "rot", "schritte": ["x"], "screenshot": "1.png", "fehler": "kaputt"}
        f.update(kw)
        return {"funktionen": [f], "konsole": [], "netz": [], "gesamt": "rot"}

    assert hand.befund_abgeben(mit())["ok"] is True
    assert hand.befund_abgeben(mit(ergebnis="vielleicht"))["fehler"] == "befund_unvollstaendig"
    assert hand.befund_abgeben(mit(schritte="x"))["fehler"] == "befund_unvollstaendig"
    b = mit()
    b["gesamt"] = "blau"
    assert hand.befund_abgeben(b)["fehler"] == "befund_unvollstaendig"
    b = mit()
    b["gesamt"] = "gruen"  # gruen, aber Funktion rot
    assert hand.befund_abgeben(b)["fehler"] == "befund_unvollstaendig"
    assert hand.befund_abgeben("kein dict")["fehler"] == "befund_unvollstaendig"  # type: ignore[arg-type]


def test_bestanden_ohne_beleg_ist_ungueltig(hand: Hand) -> None:
    for schritte, shot in (([], "1.png"), (["x"], "")):
        ohne = {"funktionen": [{"name": "A", "ergebnis": "bestanden", "schritte": schritte,
                                "screenshot": shot, "fehler": ""}], "konsole": [], "netz": [], "gesamt": "gruen"}
        assert hand.befund_abgeben(ohne)["fehler"] == "bestanden_ohne_beleg"


def test_verbindungsfehler_wird_gemeldet(tmp_path: Path) -> None:
    def kaputt(url: str) -> Any:
        raise ConnectionError("nicht erreichbar")

    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=kaputt)
    assert h.seite()["fehler"].startswith("verbindung")


def test_cdp_adresse_loest_hostnamen_zu_ip_auf() -> None:
    assert cdp_adresse("http://project-space-vorschau:9223", lambda h: "192.0.2.7") == "http://192.0.2.7:9223"
    assert cdp_adresse("http://localhost:9223", lambda h: "127.0.0.1") == "http://127.0.0.1:9223"
    assert cdp_adresse("http://192.0.2.9:9223", lambda h: pytest.fail("kein Aufloesen")) == "http://192.0.2.9:9223"


def test_kein_evaluate_werkzeug() -> None:
    from spaces.coding.pruefhand import server
    assert "evaluate" not in server.WERKZEUGE
    assert set(server.WERKZEUGE) == {"oeffnen", "klicken", "tippen", "auswaehlen", "text", "warten", "screenshot",
                                     "konsole", "netz", "seite", "befund_abgeben"}
    for name in server.WERKZEUGE:
        assert callable(getattr(Hand, name))


def test_klick_auf_fremden_link_kehrt_zurueck(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.klick_ziel["a.extern"] = "http://fremd.example/"
    r = hand.klicken("a.extern")
    assert r == {"fehler": "fremder_ursprung", "adresse": "http://fremd.example/"}
    assert seite.url == URSPRUNG + "/"
    assert ("goto", URSPRUNG + "/") in seite.aufrufe
    assert hand.seite()["adresse"] == URSPRUNG + "/"


def test_lesen_auf_fremder_seite_gibt_nichts_fremdes_zurueck(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.texte["h1"] = "GEHEIM-FREMD"
    for lesen in (lambda: hand.text("h1"), hand.seite, hand.screenshot):
        seite.url = "http://fremd.example/x"
        r = lesen()
        assert r["fehler"] == "fremder_ursprung"
        assert "GEHEIM-FREMD" not in json.dumps(r) and "titel" not in r and "datei" not in r
        assert seite.url == URSPRUNG + "/"


def test_about_blank_ist_erlaubt(hand: Hand, seite: FalscheSeite) -> None:
    seite.url = "about:blank"
    assert hand.seite()["ok"] is True


def test_oeffnen_fremd_zaehlt_genau_einen_aufruf(tmp_path: Path, seite: FalscheSeite) -> None:
    h = Hand("http://x:9223", URSPRUNG, tmp_path, grenze=2, verbinden=lambda url: seite)
    assert h.oeffnen("//fremd.example/x")["fehler"] == "fremder_ursprung"
    assert h.oeffnen("/ok")["ok"] is True
    assert h.oeffnen("/ok")["fehler"] == "grenze_erreicht"


def test_konsole_der_fremden_seite_wird_nicht_gepuffert(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.url = "http://fremd.example/"
    seite.konsole_melden("log", "FREMDER-TEXT")
    seite.antwort_melden("http://fremd.example/api/x", 500)
    seite.url = URSPRUNG + "/"
    assert hand.konsole() == []
    assert hand.netz() == []


def test_fremde_anfrage_der_app_ohne_ort(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.antwort_melden("http://fremd.example/geheim/pfad?x=1", 500)
    seite.anfrage_scheitert("http://fremd.example/noch/ein/pfad")
    assert hand.netz() == ["500 fremd", "fehlgeschlagen fremd"]


def test_konsole_und_netz_auf_fremder_seite_sind_fremder_ursprung(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.konsole_melden("log", "app-meldung")
    seite.url = "http://fremd.example/"
    r = hand.konsole()
    assert r == {"fehler": "fremder_ursprung", "adresse": "http://fremd.example/"}
    assert seite.url == URSPRUNG + "/"
    seite.url = "http://fremd.example/"
    assert hand.netz()["fehler"] == "fremder_ursprung"
    assert hand.konsole() == ["log: app-meldung"]


def test_server_ruft_hand_auf_einem_eigenen_faden_ausserhalb_der_schleife() -> None:
    import asyncio
    import threading

    pytest.importorskip("mcp")
    from spaces.coding.pruefhand import server

    faeden: List[int] = []

    class FalscheHand:
        def _mark(self) -> Dict[str, Any]:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                faeden.append(threading.get_ident())
                return {"ok": True}
            raise AssertionError("Hand wurde in der Ereignisschleife aufgerufen")

        def oeffnen(self, pfad: str) -> Dict[str, Any]:
            return self._mark()

        def seite(self) -> Dict[str, Any]:
            return self._mark()

        def warten(self, selektor: str, s: float = 5) -> Dict[str, Any]:
            return self._mark() | {"s": s}

    async def lauf() -> Any:
        mcp = server.erzeuge_server(FalscheHand())  # type: ignore[arg-type]
        await mcp.call_tool("oeffnen", {"pfad": "/"})
        await mcp.call_tool("seite", {})
        return await mcp.call_tool("warten", {"selektor": "#a"}), threading.get_ident()

    ergebnis, schleifenfaden = asyncio.run(lauf())
    assert len(faeden) == 3 and len(set(faeden)) == 1
    assert faeden[0] != schleifenfaden
    assert "5" in str(ergebnis)


def test_pageerror_landet_in_der_konsole_nur_im_ursprung(hand: Hand, seite: FalscheSeite) -> None:
    hand.seite()
    seite.seitenfehler_melden("TypeError", "aufgaben.leeren is not a function")
    seite.seitenfehler_melden("Error", "Error: schon mit Namen")
    seite.url = "http://fremd.example/"
    seite.seitenfehler_melden("TypeError", "fremd")
    seite.url = URSPRUNG + "/"
    assert hand.konsole() == ["pageerror: TypeError: aufgaben.leeren is not a function",
                              "pageerror: Error: schon mit Namen"]


def test_screenshot_tool_liefert_bild_und_datei(hand: Hand, tmp_path: Path) -> None:
    import asyncio

    pytest.importorskip("mcp")
    from spaces.coding.pruefhand import server

    async def lauf() -> Any:
        return await server.erzeuge_server(hand).call_tool("screenshot", {})

    inhalt = asyncio.run(lauf())
    if isinstance(inhalt, tuple):
        inhalt = inhalt[0]
    arten = [getattr(c, "type", None) for c in inhalt]
    assert "image" in arten, inhalt
    bild = next(c for c in inhalt if c.type == "image")
    assert bild.mimeType == "image/png"
    assert (tmp_path / "1.png").exists()
    assert any("1.png" in getattr(c, "text", "") for c in inhalt)


def test_neue_marke_setzt_grenze_puffer_und_nummern_zurueck(hand: Hand, seite: FalscheSeite, tmp_path: Path) -> None:
    for _ in range(60):
        hand.seite()
    seite.konsole_melden("log", "alt")
    seite.antwort_melden(URSPRUNG + "/alt", 500)
    assert hand.seite()["fehler"] == "grenze_erreicht"
    (tmp_path / ".neu").write_text("", encoding="utf-8")
    assert hand.konsole() == []  # Marke gesehen: Puffer leer, Grenze frei
    assert hand.netz() == []
    assert not (tmp_path / ".neu").exists()
    for _ in range(58):
        hand.seite()
    assert hand.seite()["fehler"] == "grenze_erreicht"  # wieder genau 60 je Lauf


def test_neue_marke_nummeriert_screenshots_von_vorn(hand: Hand, tmp_path: Path) -> None:
    assert hand.screenshot()["datei"] == "1.png"
    assert hand.screenshot()["datei"] == "2.png"
    (tmp_path / ".neu").write_text("", encoding="utf-8")
    assert hand.screenshot()["datei"] == "1.png"


def test_befund_abgeben_nach_marke_trotz_voller_grenze(hand: Hand, tmp_path: Path) -> None:
    for _ in range(60):
        hand.seite()
    (tmp_path / ".neu").write_text("", encoding="utf-8")
    gruen = {"funktionen": [], "konsole": [], "netz": [], "gesamt": "gruen"}
    assert hand.befund_abgeben(gruen) == {"ok": True}
    assert not (tmp_path / ".neu").exists()


def test_neue_marke_stoppt_die_alte_verbindung_und_verbindet_neu(tmp_path: Path) -> None:
    seiten: List[FalscheSeite] = []
    gestoppt: List[int] = []

    def verbinden(url: str) -> FalscheSeite:
        seiten.append(FalscheSeite())
        return seiten[-1]

    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=verbinden, stoppen=lambda: gestoppt.append(1))
    h.seite()
    h.seite()
    assert len(seiten) == 1 and gestoppt == []
    (tmp_path / ".neu").write_text("", encoding="utf-8")
    h.seite()
    assert len(seiten) == 2 and gestoppt == [1]


def test_kein_werkzeug_legt_die_marke_an(hand: Hand, tmp_path: Path) -> None:
    hand.oeffnen("/.neu")
    hand.screenshot()
    hand.befund_abgeben({"funktionen": [], "konsole": [], "netz": [], "gesamt": "gruen"})
    assert not (tmp_path / ".neu").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["1.png", "befund.json"]


class _TotSeite(FalscheSeite):
    """Seite, deren Browser weg ist: jede Aktion wirft einen Verbindungsfehler."""

    def __init__(self, fehler: Exception) -> None:
        super().__init__()
        self._fehler = fehler

    def click(self, selektor: str, timeout: int = 0) -> None:
        raise self._fehler


def test_verbindungsabbruch_stoppt_verbindet_neu_und_wiederholt_einmal(tmp_path: Path) -> None:
    class TargetClosedError(Exception):
        pass

    tote = _TotSeite(TargetClosedError("Target page, context or browser has been closed"))
    frische = FalscheSeite()
    folge = [tote, frische]
    stopps: List[int] = []
    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=lambda url: folge.pop(0),
             stoppen=lambda: stopps.append(1))
    assert h.klicken("#a") == {"ok": True}
    assert stopps == [1] and not folge
    assert ("click", "#a") in frische.aufrufe
    assert h.klicken("#b") == {"ok": True}  # bleibt auf der neuen Verbindung
    assert stopps == [1]


def test_verbindungsabbruch_wird_nur_einmal_wiederholt(tmp_path: Path) -> None:
    versuche: List[int] = []

    def verbinden(url: str) -> FalscheSeite:
        versuche.append(1)
        return _TotSeite(ConnectionResetError("read ECONNRESET"))

    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=verbinden, stoppen=lambda: None)
    antwort = h.klicken("#a")
    assert antwort["fehler"].startswith("verbindung") and len(versuche) == 2
    assert h.klicken("#a")["fehler"].startswith("verbindung") and len(versuche) == 4  # zaehlt 2 Aufrufe


def test_normaler_fehler_verbindet_nicht_neu(tmp_path: Path) -> None:
    versuche: List[int] = []

    def verbinden(url: str) -> FalscheSeite:
        versuche.append(1)
        return _TotSeite(RuntimeError("Timeout 5000ms exceeded."))

    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=verbinden, stoppen=lambda: None)
    assert h.klicken("#a") == {"fehler": "Timeout 5000ms exceeded."}
    assert len(versuche) == 1


def test_geschlossene_seite_wird_vor_dem_aufruf_neu_verbunden(tmp_path: Path) -> None:
    class Zu(FalscheSeite):
        geschlossen = False

        def is_closed(self) -> bool:
            return self.geschlossen

    erste, zweite = Zu(), Zu()
    folge = [erste, zweite]
    stopps: List[int] = []
    h = Hand("http://x:9223", URSPRUNG, tmp_path, verbinden=lambda url: folge.pop(0),
             stoppen=lambda: stopps.append(1))
    h.seite()
    erste.geschlossen = True
    h.seite()
    assert stopps == [1] and not folge
    assert zweite.aufrufe or zweite.url  # zweite Seite ist die aktive


def test_verbindungsfehler_erkennung() -> None:
    from spaces.coding.pruefhand.hand import _verbindungsfehler

    class TargetClosedError(Exception):
        pass

    assert _verbindungsfehler(TargetClosedError())
    assert _verbindungsfehler(ConnectionRefusedError("x"))
    assert _verbindungsfehler(RuntimeError("BrowserType.connect_over_cdp: connect ECONNREFUSED 192.0.2.7:9223"))
    assert _verbindungsfehler(RuntimeError("Browser has been closed"))
    assert _verbindungsfehler(RuntimeError("Connection closed while reading from the driver"))
    assert not _verbindungsfehler(RuntimeError("Timeout 5000ms exceeded."))
    assert not _verbindungsfehler(RuntimeError("strict mode violation: locator resolved to 2 elements"))


def _schluessel_app() -> Any:
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    from spaces.coding.pruefhand.server import SchluesselPflicht

    async def innen(_anfrage: Any) -> Any:
        return PlainTextResponse("durch")

    return SchluesselPflicht(Starlette(routes=[Route("/mcp", innen, methods=["GET", "POST"])]), "test-schluessel")


def test_schluessel_pflicht_401_ohne_oder_mit_falschem_header() -> None:
    pytest.importorskip("starlette")
    from starlette.testclient import TestClient

    client = TestClient(_schluessel_app())
    assert client.post("/mcp").status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Bearer falsch"}).status_code == 401
    assert client.post("/mcp", headers={"Authorization": "test-schluessel"}).status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Basic test-schluessel"}).status_code == 401
    antwort = client.post("/mcp")
    assert "test-schluessel" not in antwort.text and antwort.headers["www-authenticate"] == "Bearer"


def test_schluessel_pflicht_laesst_richtigen_header_durch() -> None:
    pytest.importorskip("starlette")
    from starlette.testclient import TestClient

    antwort = TestClient(_schluessel_app()).post("/mcp", headers={"Authorization": "Bearer test-schluessel"})
    assert antwort.status_code == 200 and antwort.text == "durch"


def test_echte_mcp_app_verlangt_schluessel(hand: Hand, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    from starlette.testclient import TestClient

    from spaces.coding.pruefhand import server

    monkeypatch.delenv(server.UNGESCHUETZT, raising=False)
    app = server.erzeuge_app(server.erzeuge_server(hand), "test-schluessel")
    assert TestClient(app).post("/mcp", json={}).status_code == 401


def test_ohne_schluessel_startet_der_server_nicht(hand: Hand, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    from spaces.coding.pruefhand import server

    mcp = server.erzeuge_server(hand)
    monkeypatch.delenv(server.UNGESCHUETZT, raising=False)
    with pytest.raises(RuntimeError):
        server.erzeuge_app(mcp, "")
    monkeypatch.setenv(server.UNGESCHUETZT, "1")
    assert not isinstance(server.erzeuge_app(mcp, ""), server.SchluesselPflicht)
    monkeypatch.setenv("PRUEFHAND_SCHLUESSEL", "  ")
    assert server.schluessel_aus_umgebung() == ""


def test_selektor_mit_verbindungswort_ist_kein_verbindungsfehler() -> None:
    from spaces.coding.pruefhand.hand import _verbindungsfehler

    zeit = Exception("Timeout 5000ms exceeded.\nCall log:\n  - waiting for locator('#disconnected')")
    assert _verbindungsfehler(zeit) is False
    assert _verbindungsfehler(Exception("Browser has been closed")) is True


def test_ablehnung_nennt_die_erwartete_form(tmp_path: Path) -> None:
    from spaces.coding.pruefhand.hand import BEFUND_FORM, _pruefe_befund

    befund = {"gesamt": "rot", "funktionen": [{"name": "A", "ergebnis": "rot"}], "konsole": [], "netz": []}
    assert _pruefe_befund(befund) == "befund_unvollstaendig"
    for feld in ("gesamt", "funktionen", "konsole", "netz", "ergebnis", "schritte", "screenshot", "fehler"):
        assert feld in BEFUND_FORM

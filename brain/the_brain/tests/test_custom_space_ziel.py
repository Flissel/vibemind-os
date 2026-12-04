"""Custom Spaces im Gehirn: der Riegel im allgemeinen HTTP-Ziel (core/capability_targets.HttpExecutor).

Den Direktweg der Stufe 5 (Ausfuehrer ``custom:``) gibt es nicht mehr. Geblieben ist die Sperre: Das
allgemeine HTTP-Ziel erreicht die Ports der Custom Spaces auf keinem Host und folgt keiner Umleitung dorthin.
Ein kleiner HTTP-Server im Test spielt den Custom Space und einen zweiten Dienst. Alle Namen, Adressen
und Inhalte sind erfunden. Kein Netz ausser 127.0.0.1.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402
from test_custom_spaces import EINTRAG  # noqa: E402  (derselbe Ordner)


class _Server:
    """Spielt den Custom Space: antwortet, wie der Test es vorgibt, und merkt sich jede Anfrage."""

    def __init__(self):
        aussen = self
        self.anfragen, self._plan = [], ("roh", 200, "application/json", b"[]", {}, None)

        class Antworter(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):          # still
                pass

            def _alle(self):
                teile = urllib.parse.urlsplit(self.path)
                laenge = int(self.headers.get("Content-Length") or 0)
                aussen.anfragen.append(SimpleNamespace(
                    methode=self.command, pfad=teile.path, abfrage=urllib.parse.parse_qs(teile.query),
                    koepfe={k.lower(): v for k, v in self.headers.items()},
                    koerper=self.rfile.read(laenge).decode("utf-8") if laenge else ""))
                art = aussen._plan[0]
                if art == "weiter":
                    self.send_response(aussen._plan[1]); self.send_header("Location", aussen._plan[2])
                    self.send_header("Content-Length", "0"); self.end_headers(); return
                _art, status, typ, koerper = aussen._plan[:4]
                self.send_response(status); self.send_header("Content-Type", typ)
                for name, wert in (aussen._plan[4] if len(aussen._plan) > 4 else {}).items():
                    self.send_header(name, wert)
                angekuendigt = aussen._plan[5] if len(aussen._plan) > 5 and aussen._plan[5] is not None else len(koerper)
                self.send_header("Content-Length", str(angekuendigt)); self.end_headers()
                try:
                    self.wfile.write(koerper)
                except OSError:
                    pass

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _alle

        self._halt = threading.Event()
        self._http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Antworter)
        self._http.daemon_threads = True
        self.port = self._http.server_address[1]
        self.adresse = f"http://127.0.0.1:{self.port}"
        self._faden = threading.Thread(target=self._http.serve_forever, daemon=True)
        self._faden.start()

    def antwort(self, status, inhalt):
        self._plan = ("roh", status, "application/json", json.dumps(inhalt).encode("utf-8"), {}, None)

    def weiterleitung(self, status, wohin):
        self._plan = ("weiter", status, wohin)

    def stoppen(self):
        if self._faden.is_alive():
            self._halt.set(); self._http.shutdown(); self._http.server_close(); self._faden.join(5)


@pytest.fixture
def server():
    s = _Server()
    s.antwort(200, [])
    yield s
    s.stoppen()


@pytest.fixture
def zweiter_server():
    s = _Server()
    s.antwort(200, [])
    yield s
    s.stoppen()


@pytest.fixture
def space(server, tmp_path, monkeypatch):
    """Ein Custom Space, dessen Basis auf den Server im Test zeigt."""
    pfad = tmp_path / "custom-spaces.json"
    pfad.write_text(json.dumps({"gehirn": [{**EINTRAG, "basis": server.adresse}]}), encoding="utf-8")
    monkeypatch.setenv(cs.DATEI_ENV, str(pfad))
    monkeypatch.delenv(cs.HOST_ENV, raising=False)
    monkeypatch.setattr(cs, "_im_container", lambda: False)
    monkeypatch.setattr(cs, "PORTS", range(1, 65536))
    assert len(cs.laden(neu=True)) == 1
    yield pfad
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


def test_das_verzeichnis_loest_mit_und_ohne_zusatzdatei_wie_bisher_auf(space, monkeypatch):
    from core import capability_targets as ct
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") is None
    assert ct.resolve_registry_execution_target("bubble.create").startswith("mcp:")
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") is None
    assert ct.resolve_registry_execution_target("bubble.create").startswith("mcp:")



# ── Der Riegel im allgemeinen HTTP-Ziel (Befund der Sicherheitspruefung nach dem Zusammenfuehren) ──
# Der erste Riegel verglich den Hostnamen der genannten Adresse. Zwei Wege fuehrten daran vorbei:
# eine Umleitung von einer erlaubten Adresse auf einen Custom Space, und ein anderer Name fuer
# denselben Rechner. Jetzt gilt: Sobald Custom Spaces geladen sind, erreicht das allgemeine Ziel
# ihre Ports auf KEINEM Host, und jede Umleitung wird vor dem naechsten Sprung geprueft.

@pytest.fixture
def space_auf_eigenem_port(server, zweiter_server, tmp_path, monkeypatch):
    """``server`` ist der Custom Space, ``zweiter_server`` irgendein anderer Dienst. Nur der Port des
    Custom Space gilt als Custom-Port."""
    pfad = tmp_path / "custom-spaces.json"
    pfad.write_text(json.dumps({"gehirn": [{**EINTRAG, "basis": server.adresse}]}), encoding="utf-8")
    monkeypatch.setenv(cs.DATEI_ENV, str(pfad))
    monkeypatch.delenv(cs.HOST_ENV, raising=False)
    monkeypatch.setattr(cs, "_im_container", lambda: False)
    monkeypatch.setattr(cs, "PORTS", (server.port,))
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    assert len(cs.laden(neu=True)) == 1
    yield server
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


def _allgemein(adresse: str, methode: str = "GET"):
    from core import capability_targets as ct
    return ct.build_executor(f"http:{methode}:{adresse}").call_with_arg({})


def test_eine_umleitung_auf_einen_custom_space_wird_nicht_verfolgt(space_auf_eigenem_port, zweiter_server):
    space = space_auf_eigenem_port
    space.antwort(200, {"geheim": "erfundener Inhalt"})
    zweiter_server.weiterleitung(302, space.adresse + "/api/belege")
    r = _allgemein(zweiter_server.adresse + "/irgendwas")
    assert r["ok"] is False and cs.NUR_FESTER_WEG in r["error"]
    assert len(zweiter_server.anfragen) == 1 and space.anfragen == []
    assert "erfunden" not in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_jede_art_von_umleitung_wird_geprueft(space_auf_eigenem_port, zweiter_server, status):
    space = space_auf_eigenem_port
    zweiter_server.weiterleitung(status, space.adresse + "/api/belege")
    r = _allgemein(zweiter_server.adresse + "/x", "POST")
    assert r["ok"] is False and space.anfragen == []


def test_eine_umleitung_mit_relativem_ziel_auf_denselben_dienst_laeuft_weiter(space_auf_eigenem_port, zweiter_server):
    """Der Riegel soll nur die Custom Spaces schuetzen, nicht jede Umleitung verbieten."""
    zweiter_server.weiterleitung(302, "/zweite")

    class _ErstUmleitenDannAntworten(list):
        """Die erste Anfrage bekommt die Umleitung, jede weitere die Antwort."""
        def append(self, wert):
            list.append(self, wert)
            if len(self) == 2:
                zweiter_server.antwort(200, {"ok": True})

    zweiter_server.anfragen = _ErstUmleitenDannAntworten()
    r = _allgemein(zweiter_server.adresse + "/erste")
    assert r["ok"] is True and r["result"] == {"ok": True}
    assert [a.pfad for a in zweiter_server.anfragen] == ["/erste", "/zweite"]
    assert space_auf_eigenem_port.anfragen == []


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "LOCALHOST", "127.1", "2130706433", "0x7f.0.0.1",
                                  "[::1]", "[::ffff:127.0.0.1]", "beispiel.invalid", "nutzer:wort@127.0.0.1"])
def test_die_ports_der_custom_spaces_sind_auf_jedem_host_gesperrt(space_auf_eigenem_port, host):
    """Ein anderer Name oder eine andere Schreibweise fuer denselben Rechner oeffnet nichts."""
    space = space_auf_eigenem_port
    r = _allgemein(f"http://{host}:{space.port}/api/belege")
    assert r["ok"] is False and cs.NUR_FESTER_WEG in r["error"] and space.anfragen == []


def test_geprueft_wird_die_adresse_die_wirklich_gerufen_wird(space_auf_eigenem_port):
    """Dieselbe Zerlegung wie die Bibliothek, die sendet: kein Unterschied zwischen Pruefen und Rufen."""
    port = space_auf_eigenem_port.port
    for adresse in (f"http://127.0.0.1:{port}", f"http://127.0.0.1:{port}/", f"HTTP://127.0.0.1:{port}/x?y=1#z",
                    f"http://127.0.0.1:{port}?x=1", f"http://a@127.0.0.1:{port}/", f"http://a:b@127.0.0.1:{port}",
                    f"http://127.0.0.1:0{port}/"):
        assert cs.ist_adresse_eines_custom_space(adresse) is True, adresse
    for adresse in ("http://127.0.0.1/", "https://127.0.0.1/", f"http://127.0.0.1:{port + 1}/",
                    f"http://127.0.0.1/pfad:{port}/", f"http://127.0.0.1/?p={port}", f"http://127.0.0.1/#:{port}"):
        assert cs.ist_adresse_eines_custom_space(adresse) is False, adresse
    for kaputt in ("http://[::1", "http://127.0.0.1:99999999/", "http://127.0.0.1:port/", "", None, 7):
        assert cs.ist_adresse_eines_custom_space(kaputt) in (True, False)       # wirft nie


def test_ein_anderer_dienst_bleibt_ueber_das_allgemeine_ziel_erreichbar(space_auf_eigenem_port, zweiter_server):
    zweiter_server.antwort(200, {"ok": True})
    r = _allgemein(zweiter_server.adresse + "/x")
    assert r["ok"] is True and len(zweiter_server.anfragen) == 1 and space_auf_eigenem_port.anfragen == []


def test_ohne_zusatzdatei_folgt_das_allgemeine_ziel_umleitungen_wie_bisher(server, zweiter_server, monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    server.antwort(200, {"ok": True})
    zweiter_server.weiterleitung(302, server.adresse + "/api/belege")
    r = _allgemein(zweiter_server.adresse + "/x")
    assert r["ok"] is True and len(server.anfragen) == 1

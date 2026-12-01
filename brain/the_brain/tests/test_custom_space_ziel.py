"""Custom Spaces im Gehirn (Stufe 5): der Ausfuehrer (core/custom_space_ziel.py).

Ein kleiner HTTP-Server im Test spielt den Custom Space. Alle Namen, Adressen und Inhalte sind
erfunden. Kein Netz ausser 127.0.0.1.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_space_ziel as zm  # noqa: E402
from core import custom_spaces as cs  # noqa: E402
from test_custom_spaces import EINTRAG  # noqa: E402  (derselbe Ordner)


class _Server:
    """Spielt den Custom Space: antwortet, wie der Test es vorgibt, und merkt sich jede Anfrage."""

    def __init__(self):
        aussen = self
        self.anfragen, self.laenge, self._plan = [], 0, ("json", 200, [])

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
                if art == "tropfen":
                    self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
                    ende = time.monotonic() + aussen._plan[1]
                    try:
                        while time.monotonic() < ende and not aussen._halt.is_set():
                            self.wfile.write(b" "); self.wfile.flush(); time.sleep(0.05)
                    except OSError:
                        pass
                    return
                _art, status, typ, koerper = aussen._plan
                aussen.laenge = len(koerper)
                self.send_response(status); self.send_header("Content-Type", typ)
                self.send_header("Content-Length", str(len(koerper))); self.end_headers()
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
        self._plan = ("roh", status, "application/json", json.dumps(inhalt).encode("utf-8"))

    def roh(self, status, typ, koerper):
        self._plan = ("roh", status, typ, koerper)

    def weiterleitung(self, status, wohin):
        self._plan = ("weiter", status, wohin)

    def troepfeln(self, sekunden):
        self._plan = ("tropfen", sekunden)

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
    monkeypatch.delenv(cs.DATEI_ENV)
    cs.laden(neu=True)


def ziel(kurz: str) -> "zm.CustomSpaceZiel":
    return zm.CustomSpaceZiel(f"custom:belege_kosten:custom.belege_kosten.{kurz}")



# ── Der Ausfuehrer ──────────────────────────────────────────────────────────────────────

def test_lesen_ruft_genau_einmal_basis_und_pfad(space, server):
    server.antwort(200, {"belege": [1, 2, 3]})
    r = ziel("liste").call_with_arg({"monat": "2026-11", "fremd": "x"}, extra_params={"_plan_id": "custom_1", "_intent": "erfundener Satz"})
    assert r["ok"] is True and r["retryable"] is False
    assert r["result"] == {"status": 200, "bytes": server.laenge, "form": "objekt", "anzahl": None, "writes": False}
    (anfrage,) = server.anfragen
    assert (anfrage.methode, anfrage.pfad, anfrage.abfrage) == ("GET", "/api/belege", {"monat": ["2026-11"]})
    assert "erfunden" not in repr(anfrage) and "cookie" not in anfrage.koepfe and "authorization" not in anfrage.koepfe
    assert zm.daten_abholen("custom_1") == {"belege": [1, 2, 3]} and zm.daten_abholen("custom_1") is None


def test_eine_liste_nennt_ihre_laenge(space, server):
    server.antwort(200, [{"a": 1}, {"a": 2}])
    ergebnis = ziel("liste").call_with_arg({}, extra_params={"_plan_id": "custom_2"})["result"]
    assert (ergebnis["form"], ergebnis["anzahl"]) == ("liste", 2)


def test_ein_einzelner_wert(space, server):
    server.antwort(200, 7)
    ergebnis = ziel("liste").call_with_arg({})["result"]
    assert (ergebnis["form"], ergebnis["anzahl"]) == ("wert", None)


def test_schreiben_schickt_nur_die_geprueften_angaben_als_json(space, server):
    server.antwort(201, {"id": 7})
    r = ziel("anlegen").call_with_arg('{"betrag": 12, "text": "erfundener Text", "fremd": 1}', extra_params={"_plan_id": "custom_3"})
    assert r["ok"] is True and r["result"]["writes"] is True and r["result"]["status"] == 201
    assert server.anfragen[0].methode == "POST" and json.loads(server.anfragen[0].koerper) == {"betrag": 12, "text": "erfundener Text"}


def test_das_ergebnis_traegt_keine_daten_des_space(space, server):
    server.antwort(200, {"geheim": "erfundener Inhalt"})
    r = ziel("liste").call_with_arg({}, extra_params={"_plan_id": "custom_4"})
    assert "erfunden" not in json.dumps(r)


@pytest.mark.parametrize("status, grund", [(404, "Status 404"), (500, "Status 500")])

def test_fehlerstatus_ohne_text_der_antwort(space, server, status, grund):
    server.antwort(status, {"fehler": "erfundener Fehlertext"})
    r = ziel("liste").call_with_arg({})
    assert (r["ok"], r["error"]) == (False, grund) and "erfunden" not in json.dumps(r)


def test_weiterleitung_wird_nicht_verfolgt(space, server, zweiter_server):
    server.weiterleitung(302, zweiter_server.adresse + "/api/belege")
    r = ziel("liste").call_with_arg({})
    assert (r["ok"], r["error"]) == (False, "Weiterleitung nicht verfolgt") and zweiter_server.anfragen == []


def test_zu_grosse_antwort_wird_abgebrochen(space, server):
    server.roh(200, "application/json", b"[" + b"1," * 200_000 + b"1]")
    r = ziel("liste").call_with_arg({}, extra_params={"_plan_id": "custom_5"})
    assert (r["ok"], r["error"]) == (False, "Antwort zu groß") and zm.daten_abholen("custom_5") is None


@pytest.mark.parametrize("typ, koerper", [("text/html", b"<html>erfunden</html>"), ("application/json", b"{kaputt")])

def test_nur_json(space, server, typ, koerper):
    server.roh(200, typ, koerper)
    assert ziel("liste").call_with_arg({})["error"] == "Antwort ist kein JSON"


def test_troepfelnde_antwort_endet_an_der_zeitgrenze(space, server, monkeypatch):
    monkeypatch.setattr(zm, "ZEIT_S", 0.5)
    server.troepfeln(sekunden=5)
    beginn = time.monotonic()
    assert ziel("liste").call_with_arg({})["error"] == "Zeitgrenze" and time.monotonic() - beginn < 3


def test_nicht_erreichbar(space, server):
    server.stoppen()
    assert ziel("liste").call_with_arg({})["error"] == "nicht erreichbar"


def test_kein_proxy_aus_der_umgebung(space, server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://203.0.113.9:9"); monkeypatch.setenv("http_proxy", "http://203.0.113.9:9")
    server.antwort(200, [])
    assert ziel("liste").call_with_arg({})["ok"] is True


def test_falsche_angaben_rufen_den_space_gar_nicht(space, server):
    r = ziel("anlegen").call_with_arg({"betrag": "zwoelf"})
    assert (r["ok"], r["error"]) == (False, "Angabe hat die falsche Form: betrag.") and server.anfragen == []


def test_das_zwischenlager_ist_begrenzt_und_vergisst(space, server, monkeypatch):
    for i in range(20):
        server.antwort(200, [i]); ziel("liste").call_with_arg({}, extra_params={"_plan_id": f"custom_{i}"})
    assert zm.daten_abholen("custom_0") is None and zm.daten_abholen("custom_19") == [19]
    server.antwort(200, [1]); ziel("liste").call_with_arg({}, extra_params={"_plan_id": "custom_alt"})
    echt = time.monotonic
    monkeypatch.setattr(zm, "_jetzt", lambda: echt() + 121)
    assert zm.daten_abholen("custom_alt") is None


def test_die_zielart_ist_angemeldet(space):
    from core import capability_targets as ct
    assert isinstance(ct.build_executor("custom:belege_kosten:custom.belege_kosten.liste"), zm.CustomSpaceZiel)
    assert ct.supported_kinds()["custom"] == "custom:<kennung>:<name>"
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") == "custom:belege_kosten:custom.belege_kosten.liste"
    with pytest.raises(ValueError):
        ct.build_executor("custom:belege_kosten:custom.belege_kosten.gibts_nicht")


def test_ohne_zusatzdatei_loest_die_registry_wie_bisher_auf(monkeypatch):
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    from core import capability_targets as ct
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") is None
    assert ct.resolve_registry_execution_target("bubble.create").startswith("mcp:")

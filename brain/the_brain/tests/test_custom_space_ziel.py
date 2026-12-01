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
                if art in ("tropfen", "kopftropfen"):
                    ende = time.monotonic() + aussen._plan[1]
                    try:
                        if art == "tropfen":        # Koepfe sofort, dann ein Koerper ohne Laenge, Byte fuer Byte
                            self.send_response(200); self.send_header("Content-Type", "application/json")
                            self.end_headers()
                        else:                       # schon die Koepfe kommen Byte fuer Byte
                            self.wfile.write(b"HTTP/1.1 200 OK\r\nX-Fuell: ")
                        while time.monotonic() < ende and not aussen._halt.is_set():
                            self.wfile.write(b"a" if art == "kopftropfen" else b" "); self.wfile.flush(); time.sleep(0.05)
                    except OSError:
                        pass
                    return
                if art == "gestueckelt":
                    self.protocol_version = "HTTP/1.1"
                    self.send_response(200); self.send_header("Content-Type", "application/json")
                    self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
                    for stueck in aussen._plan[1]:
                        self.wfile.write(b"%x\r\n" % len(stueck) + stueck + b"\r\n"); self.wfile.flush()
                        if aussen._plan[2]:
                            time.sleep(aussen._plan[2])
                    self.wfile.write(b"0\r\n\r\n"); self.wfile.flush()
                    return
                _art, status, typ, koerper = aussen._plan[:4]
                aussen.laenge = len(koerper)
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

    def roh(self, status, typ, koerper, koepfe=None, laenge=None):
        self._plan = ("roh", status, typ, koerper, dict(koepfe or {}), laenge)

    def gestueckelt(self, stuecke, pause_s=0.0):
        self._plan = ("gestueckelt", list(stuecke), pause_s)

    def kopf_troepfeln(self, sekunden):
        self._plan = ("kopftropfen", sekunden)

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
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


def ziel(kurz: str) -> "zm.CustomSpaceZiel":
    return zm.CustomSpaceZiel(f"custom:belege_kosten:custom.belege_kosten.{kurz}")


def rufen(kurz: str, angaben=None, *, getippt: bool = True):
    """Stellt einen Beleg aus, wie der Eingang es tut, und ruft den Ausfuehrer damit.
    Liefert die Antwort des Ausfuehrers und den Beleg (unter ihm liegen die Daten)."""
    plan = cs.plan_ausstellen("erfundener Satz", f"custom.belege_kosten.{kurz}", angaben or {}, getippt=getippt)
    beleg = cs.beleg_von(plan.hops[0])
    return ziel(kurz).call_with_arg(None, extra_params={cs.BELEG_FELD: beleg}), beleg


# ── Der Ausfuehrer ───────────────────────────────────────────────────────────────────────

def test_lesen_ruft_genau_einmal_basis_und_pfad(space, server):
    server.antwort(200, {"belege": [1, 2, 3]})
    r, beleg = rufen("liste", {"monat": "2026-11", "fremd": "x"})
    assert r["ok"] is True and r["retryable"] is False
    assert r["result"] == {"status": 200, "bytes": server.laenge, "form": "objekt", "anzahl": None, "writes": False}
    (anfrage,) = server.anfragen
    assert (anfrage.methode, anfrage.pfad, anfrage.abfrage) == ("GET", "/api/belege", {"monat": ["2026-11"]})
    assert zm.daten_abholen(beleg) == {"belege": [1, 2, 3]} and zm.daten_abholen(beleg) is None


def test_gesendet_werden_nur_feste_koepfe(space, server):
    """Befund W2: keine Vorgaben einer Bibliothek (Komprimierung, Kennung des Programms), keine Cookies."""
    server.antwort(200, [])
    rufen("liste")
    assert set(server.anfragen[0].koepfe) == {"host", "accept", "accept-encoding", "connection"}
    assert server.anfragen[0].koepfe["accept-encoding"] == "identity"
    server.antwort(201, {})
    rufen("anlegen", {"betrag": 1})
    koepfe = server.anfragen[1].koepfe
    assert set(koepfe) == {"host", "accept", "accept-encoding", "connection", "content-type", "content-length"}
    assert koepfe["content-type"] == "application/json"


def test_eine_liste_nennt_ihre_laenge(space, server):
    server.antwort(200, [{"a": 1}, {"a": 2}])
    ergebnis = rufen("liste")[0]["result"]
    assert (ergebnis["form"], ergebnis["anzahl"]) == ("liste", 2)


def test_ein_einzelner_wert(space, server):
    server.antwort(200, 7)
    ergebnis = rufen("liste")[0]["result"]
    assert (ergebnis["form"], ergebnis["anzahl"]) == ("wert", None)


def test_schreiben_schickt_nur_die_geprueften_angaben_als_json(space, server):
    server.antwort(201, {"id": 7})
    r, _ = rufen("anlegen", {"betrag": 12, "text": "erfundener Text", "fremd": 1})
    assert r["ok"] is True and r["result"]["writes"] is True and r["result"]["status"] == 201
    assert server.anfragen[0].methode == "POST"
    assert json.loads(server.anfragen[0].koerper) == {"betrag": 12, "text": "erfundener Text"}


def test_umlaute_und_sonderzeichen_kommen_heil_an(space, server):
    server.antwort(201, {})
    rufen("anlegen", {"betrag": 1, "text": "Größe „erfunden“ \r\nX-Untergeschoben: ja"})
    assert json.loads(server.anfragen[0].koerper)["text"] == "Größe „erfunden“ \r\nX-Untergeschoben: ja"
    assert "x-untergeschoben" not in server.anfragen[0].koepfe
    server.antwort(200, [])
    rufen("liste", {"monat": "a b&c=d\r\nX-Untergeschoben: ja"})
    assert server.anfragen[1].abfrage == {"monat": ["a b&c=d\r\nX-Untergeschoben: ja"]}
    assert "x-untergeschoben" not in server.anfragen[1].koepfe


def test_der_pfadwert_geht_kodiert_ueber_die_leitung(space, server):
    spaces = cs.laden()
    assert spaces
    server.antwort(200, {})
    plan = cs.plan_ausstellen("s", "custom.belege_kosten.zeigen", {"id": 42}, getippt=True)
    ziel("zeigen").call_with_arg(None, extra_params={cs.BELEG_FELD: cs.beleg_von(plan.hops[0])})
    assert server.anfragen[0].pfad == "/api/belege/42"


def test_das_ergebnis_traegt_keine_daten_des_space(space, server):
    server.antwort(200, {"geheim": "erfundener Inhalt"})
    r, _ = rufen("liste")
    assert "erfunden" not in json.dumps(r)


@pytest.mark.parametrize("status, grund", [(404, "Status 404"), (500, "Status 500")])
def test_fehlerstatus_ohne_text_der_antwort(space, server, status, grund):
    server.antwort(status, {"fehler": "erfundener Fehlertext"})
    r, beleg = rufen("liste")
    assert (r["ok"], r["error"]) == (False, grund) and "erfunden" not in json.dumps(r)
    assert zm.daten_abholen(beleg) is None


def test_weiterleitung_wird_nicht_verfolgt(space, server, zweiter_server):
    server.weiterleitung(302, zweiter_server.adresse + "/api/belege")
    r, _ = rufen("liste")
    assert (r["ok"], r["error"]) == (False, "Weiterleitung nicht verfolgt") and zweiter_server.anfragen == []


def test_zu_grosse_antwort_wird_abgebrochen(space, server):
    server.roh(200, "application/json", b"[" + b"1," * 200_000 + b"1]")
    r, beleg = rufen("liste")
    assert (r["ok"], r["error"]) == (False, "Antwort zu groß") and zm.daten_abholen(beleg) is None


def test_zu_grosse_koepfe_werden_abgebrochen(space, server):
    server.roh(200, "application/json", b"[]", koepfe={f"X-Fuell-{i}": "a" * 1000 for i in range(30)})
    assert rufen("liste")[0]["error"] == "Antwort zu groß"


def test_eine_gestueckelte_antwort_wird_gelesen_und_begrenzt(space, server):
    server.gestueckelt([b'[1, ', b'2, ', b'3]'])
    r, beleg = rufen("liste")
    assert r["ok"] is True and zm.daten_abholen(beleg) == [1, 2, 3]
    server.gestueckelt([b"[" + b"1," * 9000] * 8 + [b"1]"])
    assert rufen("liste")[0]["error"] == "Antwort zu groß"


@pytest.mark.parametrize("typ, koerper", [("text/html", b"<html>erfunden</html>"), ("application/json", b"{kaputt"),
                                          ("application/json", b""), ("application/json", b"\xff\xfe")])
def test_nur_json(space, server, typ, koerper):
    server.roh(200, typ, koerper)
    assert rufen("liste")[0]["error"] == "Antwort ist kein JSON"


def test_eine_komprimierte_antwort_wird_nicht_entpackt(space, server):
    """Befund W2: Die Groessengrenze zaehlte erst nach dem Entpacken; 8 KB koennen 8 MB werden."""
    import gzip

    server.roh(200, "application/json", gzip.compress(b"[" + b"1," * 2_000_000 + b"1]"),
               koepfe={"Content-Encoding": "gzip"})
    r, beleg = rufen("liste")
    assert (r["ok"], r["error"]) == (False, "Antwort ist kein JSON") and zm.daten_abholen(beleg) is None


@pytest.mark.parametrize("koerper", [b"[NaN]", b'{"x": Infinity}', b"[-Infinity]", b"[1e999]", b'["\\ud800"]',
                                     b"[" * 5000 + b"]" * 5000])
def test_werte_die_sich_nicht_weitergeben_lassen_sind_kein_json(space, server, koerper):
    """Befund W1: Solche Antworten nahm json.loads an; die Antwort an den Aufrufer scheiterte dann."""
    server.roh(200, "application/json", koerper)
    r, beleg = rufen("liste")
    assert (r["ok"], r["error"]) == (False, "Antwort ist kein JSON") and zm.daten_abholen(beleg) is None


@pytest.mark.parametrize("art", ["troepfeln", "kopf_troepfeln"])
def test_troepfelnde_antwort_endet_an_der_zeitgrenze_und_laesst_nichts_liegen(space, server, monkeypatch, art):
    """Befund K4: Koepfe oder Koerper, die Byte fuer Byte kommen, hielten Faden und Verbindung offen.
    Jetzt gibt es nur den einen Faden des Aufrufers und eine Zeitgrenze fuer alles zusammen."""
    monkeypatch.setattr(zm, "ZEIT_S", 0.5)
    getattr(server, art)(sekunden=5)
    beginn = time.monotonic()
    r, _ = rufen("liste")
    dauer = time.monotonic() - beginn
    assert (r["ok"], r["error"]) == (False, "Zeitgrenze") and dauer < 2.0


def test_schreiben_das_an_der_zeitgrenze_endet_gilt_als_gesendet(space, server, monkeypatch):
    monkeypatch.setattr(zm, "ZEIT_S", 0.5)
    server.troepfeln(sekunden=3)
    r, _ = rufen("anlegen", {"betrag": 1})
    assert r["error"] == "Zeitgrenze" and r["result"]["gesendet"] is True and r["result"]["writes"] is True


def test_nicht_erreichbar(space, server):
    server.stoppen()
    r, _ = rufen("anlegen", {"betrag": 1})
    assert r["error"] == "nicht erreichbar" and r["result"]["gesendet"] is False


def test_kein_proxy_aus_der_umgebung(space, server, monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://203.0.113.9:9")
    server.antwort(200, [])
    assert rufen("liste")[0]["ok"] is True


def test_falsche_angaben_rufen_den_space_gar_nicht(space, server):
    r, _ = rufen("anlegen", {"betrag": "zwoelf"})
    assert (r["ok"], r["error"]) == (False, "Angabe hat die falsche Form: betrag.") and server.anfragen == []
    assert r["result"]["gesendet"] is False


def test_ohne_beleg_mit_falschem_oder_verbrauchtem_beleg_ruft_er_nichts(space, server):
    for extra in (None, {}, {"_plan_id": "custom_1"}, {cs.BELEG_FELD: "x" * 32}, {cs.BELEG_FELD: None}):
        r = ziel("liste").call_with_arg({"monat": "2026-11"}, extra_params=extra)
        assert (r["ok"], r["error"]) == (False, cs.NUR_FESTER_WEG)
    _, beleg = rufen("liste")
    assert len(server.anfragen) == 1
    r = ziel("liste").call_with_arg(None, extra_params={cs.BELEG_FELD: beleg})
    assert r["error"] == cs.NUR_FESTER_WEG and len(server.anfragen) == 1
    plan = cs.plan_ausstellen("s", "custom.belege_kosten.liste", {}, getippt=True)
    r = ziel("anlegen").call_with_arg(None, extra_params={cs.BELEG_FELD: cs.beleg_von(plan.hops[0])})
    assert r["error"] == cs.NUR_FESTER_WEG and len(server.anfragen) == 1     # Beleg einer anderen Faehigkeit


def test_ohne_getippt_ruft_er_nichts_auch_nicht_zum_lesen(space, server):
    from core.herkunft import ABLEHNUNG
    for kurz, angaben in (("liste", {}), ("anlegen", {"betrag": 1})):
        r, _ = rufen(kurz, angaben, getippt=False)
        assert (r["ok"], r["error"]) == (False, ABLEHNUNG)
    assert server.anfragen == []


def test_zwei_aufrufe_teilen_nie_einen_lagerplatz(space, server, monkeypatch):
    """Befund W3: Der Platz hing an der Plan-Kennung, und die war ein Zeitstempel."""
    monkeypatch.setattr(cs.time, "time", lambda: 1796126400.123)
    server.antwort(200, ["erster"])
    _, erster = rufen("liste")
    server.antwort(200, ["zweiter"])
    _, zweiter = rufen("liste")
    assert erster != zweiter
    assert zm.daten_abholen(zweiter) == ["zweiter"] and zm.daten_abholen(erster) == ["erster"]


def test_das_zwischenlager_ist_begrenzt_und_vergisst(space, server, monkeypatch):
    belege = []
    for i in range(20):
        server.antwort(200, [i])
        belege.append(rufen("liste")[1])
    assert zm.daten_abholen(belege[0]) is None and zm.daten_abholen(belege[19]) == [19]
    server.antwort(200, [1])
    _, alt = rufen("liste")
    echt = time.monotonic
    monkeypatch.setattr(zm, "_jetzt", lambda: echt() + 121)
    assert zm.daten_abholen(alt) is None


def test_die_zielart_ist_angemeldet(space):
    from core import capability_targets as ct
    assert isinstance(ct.build_executor("custom:belege_kosten:custom.belege_kosten.liste"), zm.CustomSpaceZiel)
    assert ct.supported_kinds()["custom"] == "custom:<kennung>:<name>"
    with pytest.raises(ValueError):
        ct.build_executor("custom:belege_kosten:custom.belege_kosten.gibts_nicht")


def test_das_verzeichnis_loest_mit_und_ohne_zusatzdatei_wie_bisher_auf(space, monkeypatch):
    from core import capability_targets as ct
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") is None
    assert ct.resolve_registry_execution_target("bubble.create").startswith("mcp:")
    monkeypatch.delenv(cs.DATEI_ENV, raising=False); cs.laden(neu=True)
    assert ct.resolve_registry_execution_target("custom.belege_kosten.liste") is None
    assert ct.resolve_registry_execution_target("bubble.create").startswith("mcp:")


def test_punkte_im_pfadwert_gehen_kodiert_ueber_die_leitung(server, tmp_path, monkeypatch):
    """Nachtrag 3 der Spec sagt dem Space zu, dass Punkte als %2E ankommen. Mit einer Bibliothek
    dazwischen stimmte das nicht: sie machte daraus wieder einen Punkt."""
    zeigen = {"name": "custom.belege_kosten.zeigen", "writes": False, "methode": "GET", "pfad": "/api/belege/{id}",
              "parameter": [{"name": "id", "typ": "string", "pflicht": True}]}
    pfad = tmp_path / "custom-spaces.json"
    pfad.write_text(json.dumps({"gehirn": [{**EINTRAG, "basis": server.adresse, "capabilities": [zeigen]}]}),
                    encoding="utf-8")
    monkeypatch.setenv(cs.DATEI_ENV, str(pfad))
    monkeypatch.setattr(cs, "_im_container", lambda: False)
    monkeypatch.setattr(cs, "PORTS", range(1, 65536))
    assert len(cs.laden(neu=True)) == 1
    try:
        server.antwort(200, {})
        r, _ = rufen("zeigen", {"id": "a.b c?d"})
        assert r["ok"] is True and server.anfragen[0].pfad == "/api/belege/a%2Eb%20c%3Fd"
        assert rufen("zeigen", {"id": "a/b"})[0]["error"] == "Angabe hat die falsche Form: id."
        assert len(server.anfragen) == 1
    finally:
        monkeypatch.delenv(cs.DATEI_ENV, raising=False)
        cs.laden(neu=True)


# ── Zweites Gegenlesen (Endstand 16f85bbe) ───────────────────────────────────────────────

@pytest.mark.parametrize("tiefe, gilt", [(1, True), (16, True), (zm.TIEFE_MAX, True), (zm.TIEFE_MAX + 1, False),
                                         (200, False), (970, False), (5000, False)])
@pytest.mark.parametrize("auf, zu", [(b"[", b"]"), (b'{"a":', b"}")])
def test_die_schachtelung_hat_eine_feste_grenze(space, server, tiefe, gilt, auf, zu):
    """Befund K-A: Die Tiefe war nur durch die Rekursionsgrenze des Ausfuehrers begrenzt. Zwischen
    964 und 984 nahm er die Antwort an, und die Route scheiterte beim Weitergeben mit HTTP 500."""
    server.roh(200, "application/json", auf * tiefe + b"1" + zu * tiefe)
    r, beleg = rufen("liste")
    assert r["ok"] is gilt
    if not gilt:
        assert r["error"] == "Antwort ist kein JSON" and zm.daten_abholen(beleg) is None


def test_das_ende_einer_gestueckelten_antwort_wird_gelesen_nicht_geraten(space, server):
    """Befund W-2: Ein Stueck, das zufaellig auf 0 CR LF CR LF endet, galt als Ende der Antwort."""
    server.gestueckelt([b'[1, 0\r\n\r\n', b', 2, 0\r\n\r\n', b']'], pause_s=0.3)
    r, beleg = rufen("liste")
    assert r["ok"] is True and zm.daten_abholen(beleg) == [1, 0, 2, 0]


def test_viele_winzige_stuecke_sind_keine_zu_grosse_antwort(space, server):
    inhalt = json.dumps(list(range(3000))).encode("utf-8")          # rund 17 KB in 1-Byte-Stuecken
    server.gestueckelt([inhalt[i:i + 1] for i in range(len(inhalt))])
    r, beleg = rufen("liste")
    assert r["ok"] is True and zm.daten_abholen(beleg) == list(range(3000))


def test_gestueckelt_gilt_dieselbe_grenze_fuer_den_inhalt(space, server):
    server.gestueckelt([b"[" + b"1," * 40_000 + b"1]"])
    assert rufen("liste")[0]["error"] == "Antwort zu groß"


def test_eine_abgeschnittene_antwort_ist_kein_json(space, server):
    """Laenge 100 angekuendigt, 5 Bytes geschickt, Verbindung zu: das ist keine vollstaendige Antwort."""
    server.roh(200, "application/json", b"[1,2]", koepfe={}, laenge=100)
    r, beleg = rufen("liste")
    assert (r["ok"], r["error"]) == (False, "Antwort ist kein JSON") and zm.daten_abholen(beleg) is None


def test_nach_jedem_ausgang_ist_die_verbindung_zu(space, server, monkeypatch):
    """Ersetzt den schwachen Test auf liegengebliebene Faeden: die Verbindung selbst wird geprueft."""
    offen = []
    echt = zm.socket.create_connection

    def merken(*a, **k):
        s = echt(*a, **k)
        offen.append(s)
        return s

    monkeypatch.setattr(zm.socket, "create_connection", merken)
    monkeypatch.setattr(zm, "ZEIT_S", 0.5)
    server.antwort(200, [1]); rufen("liste")
    server.antwort(500, {}); rufen("liste")
    server.roh(200, "application/json", b"[" + b"1," * 200_000 + b"1]"); rufen("liste")
    server.troepfeln(sekunden=3); rufen("liste")
    server.kopf_troepfeln(sekunden=3); rufen("liste")
    assert len(offen) == 5 and all(s.fileno() == -1 for s in offen)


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

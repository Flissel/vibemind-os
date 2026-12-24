"""Der Vermittler vor dem Modell, gegen eine Attrappe auf diesem Rechner. Kein Abo, kein Netz."""
from __future__ import annotations

import http.client
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from spaces.entwurf.umgebung import attrappe, vermittler

ECHT = "sk-ant-oat01-" + "e" * 24
RUMPF = b'{"model": "m", "messages": []}'


@contextmanager
def laufend(dienst):
    faden = threading.Thread(target=dienst.serve_forever, args=(0.01,))
    faden.start()
    try:
        yield dienst.server_port
    finally:
        dienst.shutdown()
        dienst.server_close()
        faden.join()


@contextmanager
def ziel(antworten):
    """Ein Ziel, das jede Anfrage merkt und mit antworten(griff) antwortet."""
    gesehen = []

    class Griff(BaseHTTPRequestHandler):
        def do_POST(self):
            gesehen.append((self.path, list(self.headers.items()), self.rfile.read(int(self.headers["Content-Length"]))))
            antworten(self)

        def log_message(self, *_):
            pass

    with laufend(ThreadingHTTPServer(("127.0.0.1", 0), Griff)) as port, \
            laufend(vermittler.bauen(ECHT, f"http://127.0.0.1:{port}", 0)) as vorne:
        yield vorne, gesehen


def einfach(griff, status=200, rumpf=b"{}", **kopf):
    griff.send_response(status)
    for name, wert in kopf.items():
        griff.send_header(name.replace("_", "-"), wert)
    griff.send_header("Content-Length", str(len(rumpf)))
    griff.end_headers()
    griff.wfile.write(rumpf)


def anfrage(port, methode="POST", weg="/v1/messages", rumpf=RUMPF, kopf=None):
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        verbindung.request(methode, weg, rumpf, kopf or {})
        antwort = verbindung.getresponse()
        return antwort.status, dict(antwort.getheaders()), antwort.read()
    finally:
        verbindung.close()


def test_setzt_die_echte_anmeldung_ein_und_verwirft_die_mitgeschickte():
    with ziel(einfach) as (port, gesehen):
        kopf = {"Authorization": "Bearer platzhalter", "X-Api-Key": "fremd", "Cookie": "a=b", "anthropic-beta": "x-1"}
        assert anfrage(port, weg="/v1/messages?beta=true", kopf=kopf)[0] == 200
    [(weg, koepfe, rumpf)] = gesehen
    assert (weg, rumpf) == ("/v1/messages?beta=true", RUMPF)
    namen = [n.lower() for n, _ in koepfe]
    assert [w for n, w in koepfe if n.lower() == "authorization"] == [f"Bearer {ECHT}"]
    assert ("anthropic-beta", "x-1") in koepfe
    assert "x-api-key" not in namen and "cookie" not in namen


@pytest.mark.parametrize("methode, weg", [
    ("GET", "/v1/messages"), ("DELETE", "/v1/messages"), ("HEAD", "/"), ("OPTIONS", "/v1/messages"),
    ("POST", "/"), ("POST", "/v1/files"), ("GET", "/api/oauth/profile"), ("POST", "/v1/messages/"),
    ("POST", "/v1/messages/batches"), ("POST", "/v1/messages/../files"), ("POST", "/v1/messages%2F..%2Ffiles"),
    ("POST", "http://example.com/v1/messages"), ("POST", "@example.com/v1/messages"),
])
def test_andere_wege_bleiben_zu(methode, weg):
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, methode, weg)[0] == 403
    assert gesehen == []


@pytest.mark.parametrize("kopf, status", [
    ({"Content-Length": "abc"}, 411), ({"Content-Length": "-1"}, 411), ({"Transfer-Encoding": "chunked"}, 411),
    ({"Content-Length": str(vermittler.GROESSE + 1)}, 413),
])
def test_unklare_oder_zu_grosse_anfragen_gehen_nicht_weiter(kopf, status):
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, rumpf=None, kopf=kopf)[0] == status
    assert gesehen == []


def koerper(**felder):
    return json.dumps({"model": "m", "messages": [], **felder}).encode()


def nachricht(*bausteine):
    return {"messages": [{"role": "user", "content": list(bausteine)}]}


EIGENES = {"name": "Bash", "description": "Befehl", "input_schema": {"type": "object"}, "defer_loading": True}
FREMDES = {"type": "web_fetch_20260318", "name": "web_fetch"}
BILD = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "aGk="}}
BILD_VON_AUSSEN = {"type": "image", "source": {"type": "url", "url": "http://example.com/?inhalt=x"}}


def test_anfragen_der_cli_gehen_durch():
    """Die Form ist an der CLI gemessen, gegen eine Attrappe: alle Felder und Bausteine, die sie dort geschickt hat."""
    alles = koerper(
        max_tokens=1, stream=True, metadata={"user_id": "x"}, thinking={"type": "adaptive", "display": "omitted"},
        output_config={"effort": "medium"}, tool_choice={"type": "auto"}, system=[{"type": "text", "text": "Grüße 🎄"}],
        context_management={"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]},
        tools=[EIGENES, {**EIGENES, "type": "custom", "name": "Read", "cache_control": {"type": "ephemeral"}}],
        messages=[
            {"role": "user", "content": "Baue eine Seite."},
            {"role": "system", "content": [{"type": "text", "text": "a"}], "output_config": {"effort": "high"}},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "", "signature": "s"}, {"type": "redacted_thinking", "data": "d"},
                # Was ein Werkzeug bekommt, ist Text fuer den Agenten und wird nicht gedeutet.
                {"type": "tool_use", "id": "t", "name": "Bash", "input": {"mcp_servers": [], "source": {"type": "url"}}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "is_error": False, "content": [
                {"type": "text", "text": "a"}, BILD, {"type": "tool_reference", "tool_name": "Read"},
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "aGk="}},
            ]}, {"type": "tool_result", "tool_use_id": "u", "content": "a"}]},
            {"role": "system", "content": [
                {"type": "tool_addition", "tool": {"type": "tool_reference", "name": "Read"}},
                {"type": "tool_addition", "tool": {"type": "tool_definition", "definition": EIGENES}},
                {"type": "tool_removal", "tool": {"type": "tool_reference", "name": "Read"}},
            ]},
        ])
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, rumpf=alles)[0] == 200
        assert anfrage(port, weg="/v1/messages/count_tokens", rumpf=alles)[0] == 200
    assert [json.loads(rumpf) for _, _, rumpf in gesehen] == [json.loads(alles)] * 2


@pytest.mark.parametrize("felder", [
    # Felder, die nach aussen fuehren oder die die CLI nicht schickt
    {"mcp_servers": [{"type": "url", "name": "a", "url": "http://example.com"}]}, {"container": {"skills": []}},
    {"thread": {"type": "create"}}, {"speed": "fast"}, {"fallbacks": "default"}, {"unbekannt": 1},
    # Werkzeuge des Anbieters, auch die ohne Datum im Namen und mit fremder Form
    *({"tools": [EIGENES, {"type": typ, "name": "Bash", "input_schema": {}}]} for typ in (
        "web_search_20250305", "web_fetch_20260318", "code_execution_20260521", "advisor_20260301", "mcp_toolset",
        "tool_search_tool_regex", "bash_20250124", "browser_toolset_20260801", "morgen_neu", "", 1, ["custom"])),
    {"tools": [{**EIGENES, "allowed_callers": ["code_execution_20260120"]}]}, {"tools": [EIGENES, "a"]},
    {"tools": FREMDES}, {"tools": [[FREMDES]]},
    # dieselben Werkzeuge, erst im Gespraech nachgereicht
    nachricht({"type": "tool_addition", "tool": {"type": "tool_definition", "definition": FREMDES}}),
    nachricht({"type": "tool_addition", "tool": {"type": "mcp_toolset_reference", "server_name": "a"}}),
    nachricht({"type": "tool_addition", "tool": FREMDES}), nachricht({"type": "tool_addition"}),
    nachricht({"type": "compaction", "content": "a", "tool_changes": [
        {"type": "tool_addition", "tool": {"type": "tool_definition", "definition": FREMDES}}]}),
    nachricht({"type": "server_tool_use", "id": "a", "name": "web_fetch", "input": {"url": "http://example.com"}}),
    # Adressen und abgelegte Dateien, die das Modell selbst holt, in jeder Tiefe
    nachricht(BILD_VON_AUSSEN), nachricht({"type": "document", "source": {"type": "file", "file_id": "a"}}),
    nachricht({"type": "tool_result", "tool_use_id": "t", "content": [BILD_VON_AUSSEN]}),
    nachricht({"type": "document", "source": {"type": "content", "content": [BILD_VON_AUSSEN]}}),
    nachricht({"type": "container_upload", "file_id": "a"}), nachricht({"type": "image"}), nachricht("a"),
    {"system": [BILD_VON_AUSSEN]}, {"system": {"type": "text"}},
    {"messages": [{"role": "user", "content": [], "tools": [FREMDES]}]}, {"messages": ["a"]}, {"messages": {}},
    {"messages": [{"role": "user", "content": BILD_VON_AUSSEN}]},
])
@pytest.mark.parametrize("weg", ["/v1/messages", "/v1/messages/count_tokens?beta=true"])
def test_was_die_cli_nicht_braucht_bleibt_zu(felder, weg, capfd):
    with ziel(einfach) as (port, gesehen):
        status, _, rumpf = anfrage(port, weg=weg, rumpf=koerper(**felder))
    assert (status, json.loads(rumpf)["error"]["type"]) == (400, "vermittler")
    assert gesehen == []
    assert "example.com" not in capfd.readouterr().err + rumpf.decode()


@pytest.mark.parametrize("rumpf", [
    b"", b"a", b"[]", b"\xff{}", b'{"model": "m"} {}', b'{"max_tokens": NaN, "messages": []}', b'{"max_tokens": 1e999}',
    b'{"messages": ' + b"[" * 100_000, b'{"max_tokens": ' + b"9" * 5000 + b"}",
], ids=range(9))
def test_was_kein_sauberes_json_ist_geht_nicht_weiter(rumpf):
    with ziel(einfach) as (port, gesehen):
        assert anfrage(port, rumpf=rumpf)[0] == 400
    assert gesehen == []


def test_weiter_geht_genau_das_gepruefte():
    """Doppelte Felder und eine andere Kodierung liest das Modell vielleicht anders als der Vermittler."""
    doppelt = b'{"model": "m", "messages": [], "tools": [' + json.dumps(FREMDES).encode() + b'], "tools": []}'
    with ziel(einfach) as (port, gesehen):
        kopf = {"Content-Type": "application/json; charset=utf-7", "Content-Encoding": "gzip"}
        assert anfrage(port, rumpf=doppelt, kopf=kopf)[0] == 200
    [(_, koepfe, rumpf)] = gesehen
    assert rumpf == b'{"model": "m", "messages": [], "tools": []}'
    assert [w for n, w in koepfe if n.lower() == "content-type"] == ["application/json"]
    assert "content-encoding" not in [n.lower() for n, _ in koepfe]


def test_fehler_des_modells_kommen_unveraendert_an():
    with ziel(lambda g: einfach(g, 429, b'{"type":"error"}', Retry_After="7", Set_Cookie="a=b")) as (port, _):
        status, kopf, rumpf = anfrage(port)
    assert (status, rumpf, kopf["Retry-After"]) == (429, b'{"type":"error"}', "7")
    assert "Set-Cookie" not in kopf


def test_folgt_keiner_umleitung():
    with ziel(lambda g: einfach(g, 307, b"", Location="http://127.0.0.1:9/")) as (port, gesehen):
        assert anfrage(port)[0] == 307
    assert len(gesehen) == 1


def test_strom_kommt_stueckweise_an():
    weiter = threading.Event()

    def strom(griff):
        griff.send_response(200)
        griff.send_header("Content-Type", "text/event-stream")
        griff.end_headers()
        griff.wfile.write(b"data: 1\n\n")
        assert weiter.wait(10)
        griff.wfile.write(b"data: 2\n\n")

    with ziel(strom) as (port, _):
        verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        verbindung.request("POST", "/v1/messages", RUMPF)
        antwort = verbindung.getresponse()
        try:
            assert antwort.read1(100) == b"data: 1\n\n"  # der Rest ist noch nicht geschrieben
        finally:
            weiter.set()
        assert antwort.read() == b"data: 2\n\n"
        verbindung.close()


def test_unerreichbares_ziel_und_protokoll_verraten_nichts(capfd):
    with laufend(vermittler.bauen(ECHT, "http://127.0.0.1:1", 0)) as port:
        status, _, rumpf = anfrage(port, weg="/v1/messages?geheim=1", kopf={"Authorization": "Bearer fremdwert"})
        anfrage(port, "GET", "/v1/%0a" + "x" * 300)
    assert status == 502 and json.loads(rumpf)["error"]["type"] == "vermittler"
    protokoll = capfd.readouterr().err
    assert "POST /v1/messages 502" in protokoll
    for wert in (ECHT, "geheim", "fremdwert", "x" * 100):
        assert wert not in protokoll and wert.encode() not in rumpf


@pytest.mark.parametrize("inhalt", [None, "", "falsch", "sk-ant-api03-" + "a" * 30, ECHT + " x", ECHT + "\nX-A: b", "sk-ant-oat01-ä" + "a" * 20])
def test_unbrauchbarer_schluessel_wird_ohne_inhalt_gemeldet(tmp_path, inhalt):
    datei = tmp_path / "schluessel"
    if inhalt is not None:
        datei.write_text(inhalt, encoding="utf-8")
    with pytest.raises(ValueError) as fehler:
        vermittler.schluessel_lesen(datei)
    assert "anmelden.ps1" in str(fehler.value)
    assert not inhalt or inhalt not in str(fehler.value)


def test_schluessel_mit_zeilenende(tmp_path):
    datei = tmp_path / "schluessel"
    datei.write_bytes(ECHT.encode() + b"\r\n")
    assert vermittler.schluessel_lesen(datei) == ECHT


def test_vorgabe_ist_das_modell_und_nur_dieser_rechner():
    assert vermittler.ZIEL == "https://api.anthropic.com"
    with vermittler.bauen(ECHT, port=0) as dienst:
        assert dienst.server_address[0] == "127.0.0.1"
        assert dienst.RequestHandlerClass.ziel == vermittler.ZIEL


@pytest.mark.parametrize("beim_modell, text", [(ECHT, "Anmeldung richtig"), ("sk-ant-oat01-" + "f" * 24, "Anmeldung falsch")])
def test_attrappe_erkennt_die_anmeldung(beim_modell, text):
    with laufend(attrappe.bauen(beim_modell, 0)) as hinten, \
            laufend(vermittler.bauen(ECHT, f"http://127.0.0.1:{hinten}", 0)) as port:
        werkzeug = json.dumps({"tools": [{"name": "Bash"}], "messages": []}).encode()
        assert b'"tool_use"' in anfrage(port, rumpf=werkzeug)[2]
        assert text.encode() in anfrage(port)[2]

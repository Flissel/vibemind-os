"""Tests fuer den Marketing-Shim: echtes Streaming ueber stream-json."""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

SHIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHIM_DIR))
import marketing_shim as shim  # noqa: E402

FALSCHE_CLI = Path(__file__).with_name("falsche_cli.py")

ZEILEN = [
    '{"type":"stream_event","event":{"type":"message_start"}}',
    '{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"eins"}}}',
    "das ist kein json",
    '{"type":"rate_limit_event"}',
    '{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"x"}}}',
    '{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":" zwei"}}}',
    '{"type":"assistant","message":{}}',
    '{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":" drei"}}}',
    '{"type":"result","subtype":"success","is_error":false,"result":"eins zwei drei"}',
]


def test_text_stuecke_liefert_nur_text_deltas():
    assert list(shim.text_stuecke(ZEILEN)) == ["eins", " zwei", " drei"]


def test_text_stuecke_result_fehler_wirft():
    zeilen = ZEILEN[:2] + ['{"type":"result","is_error":true,"result":"boese"}']
    gen = shim.text_stuecke(zeilen)
    assert next(gen) == "eins"
    with pytest.raises(shim.ShimError, match="boese"):
        next(gen)


def test_stream_argv_nutzt_stream_json():
    argv = shim.stream_argv("cli", "claude-code-sonnet")
    assert argv[:2] == ["cli", "-p"]
    assert "stream-json" in argv and "json" not in argv
    assert "--include-partial-messages" in argv and "--verbose" in argv
    assert argv[argv.index("--model") + 1] == "sonnet"


def _cli_huelle(tmp_path: Path) -> str:
    huelle = tmp_path / "falsche_cli.cmd"
    huelle.write_text(f'@"{sys.executable}" "{FALSCHE_CLI}" %*\r\n', encoding="utf-8")
    return str(huelle)


@pytest.fixture()
def server(tmp_path):
    def starten(modus: str = "", cli: str | None = None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = dict(os.environ, CLAUDE_CODE_CLI=cli or _cli_huelle(tmp_path), FALSCH_MODUS=modus)
        proc = subprocess.Popen(
            [sys.executable, str(SHIM_DIR / "marketing_shim.py"), "--port", str(port)],
            env=env, stderr=subprocess.DEVNULL,
        )
        procs.append(proc)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                return port
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("Shim startet nicht")

    procs: list[subprocess.Popen] = []
    yield starten
    for p in procs:
        p.kill()
        p.wait()


def _post(port: int, stream: bool, echt: bool = False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    body = {"model": "claude-code-sonnet", "stream": stream,
            "messages": [{"role": "user", "content": "hallo"}]}
    if echt:
        body["marketing_stream"] = True
    conn.request("POST", "/v1/chat/completions", json.dumps(body),
                 {"Content-Type": "application/json"})
    return conn.getresponse()


def _chunks(resp):
    """Liest SSE-Zeilen, liefert (zeit, payload)."""
    while True:
        zeile = resp.fp.readline()
        if not zeile:
            return
        zeile = zeile.decode("utf-8").strip()
        if zeile.startswith("data: "):
            yield time.monotonic(), zeile[6:]


def test_stream_echt_und_in_reihenfolge(server):
    port = server()
    start = time.monotonic()
    resp = _post(port, True, echt=True)
    assert resp.status == 200
    assert resp.getheader("Content-Type") == "text/event-stream"
    daten = list(_chunks(resp))
    assert daten[-1][1] == "[DONE]"
    chunks = [json.loads(p) for _, p in daten[:-1]]
    texte = [c["choices"][0]["delta"].get("content") for c in chunks]
    assert [t for t in texte if t] == ["eins", " zwei", " drei"]
    assert len(daten) >= 4
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    # erster Textchunk kommt, bevor die CLI fertig ist (die wartet 0,3 s nach dem letzten Delta)
    erste = next(t for (t, p), c in zip(daten, chunks) if c["choices"][0]["delta"].get("content"))
    assert daten[-1][0] - erste >= 0.25
    assert erste - start < daten[-1][0] - start


def test_ohne_stream_normale_completion(server):
    resp = _post(server(), False)
    assert resp.status == 200
    body = json.loads(resp.read())
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "eins zwei drei"


def test_cli_exit_im_stream_gibt_error_chunk(server):
    resp = _post(server("exit"), True, echt=True)
    daten = list(_chunks(resp))
    assert daten[-1][1] == "[DONE]"
    letzter = json.loads(daten[-2][1])
    assert letzter["choices"][0]["finish_reason"] == "error"
    assert "3" in letzter["choices"][0]["delta"]["content"]


def _delta(text: str) -> str:
    return ('{"type":"stream_event","event":{"type":"content_block_delta","index":0,'
            '"delta":{"type":"text_delta","text":"%s"}}}' % text)


START = '{"type":"stream_event","event":{"type":"message_start"}}'


def test_text_stuecke_trennt_zwischenturns():
    zeilen = [START, _delta("Ich suche"), START, _delta("Fertig"), START]
    assert list(shim.text_stuecke(zeilen)) == ["Ich suche", "\n\n", "Fertig"]


def test_text_stuecke_result_rueckfall_ohne_delta():
    zeilen = ['{"type":"result","is_error":false,"result":"nur result"}']
    assert list(shim.text_stuecke(zeilen)) == ["nur result"]


def test_stream_zwei_turns_e2e(server):
    daten = list(_chunks(_post(server("zweiturns"), True, echt=True)))
    texte = [json.loads(p)["choices"][0]["delta"].get("content") for _, p in daten[:-1]]
    assert "".join(t for t in texte if t) == "Ich suche\n\nFertig"


def test_fehlende_cli_gibt_error_chunk(server, tmp_path):
    nichts = str(tmp_path / "gibt-es-nicht.exe")
    daten = list(_chunks(_post(server(cli=nichts), True, echt=True)))
    assert daten[-1][1] == "[DONE]"
    inhalt = json.loads(daten[-2][1])["choices"][0]
    assert inhalt["finish_reason"] == "error"
    assert "FileNotFoundError" in inhalt["delta"]["content"]
    assert nichts not in inhalt["delta"]["content"]


def test_stream_ohne_flag_ist_ein_chunk_wie_das_original(server):
    resp = _post(server(), True)
    assert resp.status == 200
    assert resp.getheader("Content-Type") == "text/event-stream"
    daten = list(_chunks(resp))
    assert daten[-1][1] == "[DONE]"
    chunks = [json.loads(p) for _, p in daten[:-1]]
    assert len(chunks) == 2
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": "eins zwei drei"}
    assert chunks[0]["choices"][0]["finish_reason"] is None
    assert chunks[1]["choices"][0]["delta"] == {}
    assert chunks[1]["choices"][0]["finish_reason"] == "stop"


def test_stream_ohne_flag_cli_fehler_ist_502(server):
    resp = _post(server("exit"), True)
    assert resp.status == 502
    body = json.loads(resp.read())
    assert body["error"]["type"] == "shim_error"


# --- Bildteile (Task 1) ----------------------------------------------------

import base64  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


def _bild(mime: str = "png", daten: bytes = PNG) -> dict:
    url = f"data:image/{mime};base64," + base64.b64encode(daten).decode()
    return {"type": "image_url", "image_url": {"url": url}}


def test_bildteile_ablegen_ersetzt_durch_verweis_und_schreibt_datei(tmp_path):
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": [{"type": "text", "text": "Schau:"}, _bild("png"), _bild("jpeg", b"JPG!")]},
    ]
    neu, pfade = shim.bildteile_ablegen(messages, str(tmp_path))
    assert [Path(p).name for p in pfade] == ["bild-1.png", "bild-2.jpg"]
    assert Path(pfade[0]).read_bytes() == PNG and Path(pfade[1]).read_bytes() == b"JPG!"
    teile = neu[1]["content"]
    assert teile[0] == {"type": "text", "text": "Schau:"}
    assert teile[1] == {"type": "text", "text": f"\n[Bild 1: {pfade[0]} – lies die Datei mit dem Read-Werkzeug]"}
    assert teile[2]["text"].startswith("\n[Bild 2: ")
    assert neu[0] == messages[0]
    assert messages[1]["content"][1]["type"] == "image_url"  # Original unberuehrt


def test_bildteile_ablegen_webp_endung(tmp_path):
    _, pfade = shim.bildteile_ablegen([{"role": "user", "content": [_bild("webp")]}], str(tmp_path))
    assert Path(pfade[0]).name == "bild-1.webp"


@pytest.mark.parametrize("url", [
    "data:image/gif;base64,R0lGOA==",
    "https://example.com/x.png",
    "data:image/png;base64,@@@nicht-base64@@@",
    "data:image/png,rohtext",
])
def test_bildteile_ablegen_lehnt_falsches_ab(tmp_path, url):
    msg = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}]
    with pytest.raises(shim.ShimEingabeFehler):
        shim.bildteile_ablegen(msg, str(tmp_path))


def test_bildteile_ablegen_grenzen(tmp_path):
    zu_gross = [{"role": "user", "content": [_bild("png", b"x" * (10 * 1024 * 1024 + 1))]}]
    with pytest.raises(shim.ShimEingabeFehler):
        shim.bildteile_ablegen(zu_gross, str(tmp_path))
    genau = [{"role": "user", "content": [_bild("png", b"x" * (10 * 1024 * 1024))]}]
    assert len(shim.bildteile_ablegen(genau, str(tmp_path))[1]) == 1
    sechs = [{"role": "user", "content": [_bild() for _ in range(6)]}]
    assert len(shim.bildteile_ablegen(sechs, str(tmp_path))[1]) == 6
    sieben = [{"role": "user", "content": [_bild() for _ in range(7)]}]
    with pytest.raises(shim.ShimEingabeFehler):
        shim.bildteile_ablegen(sieben, str(tmp_path))


def test_render_messages_liste_nur_text_wie_string():
    als_liste = [{"role": "user", "content": [{"type": "text", "text": "hallo"}]}]
    als_text = [{"role": "user", "content": "hallo"}]
    assert shim.render_messages(als_liste) == shim.render_messages(als_text)


def _post_bilder(port: int, bilder: int, stream: bool = False, echt: bool = False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    body = {"model": "claude-code-sonnet", "stream": stream,
            "messages": [{"role": "user", "content": [{"type": "text", "text": "Was siehst du?"}]
                          + [_bild() for _ in range(bilder)]}]}
    if echt:
        body["marketing_stream"] = True
    conn.request("POST", "/v1/chat/completions", json.dumps(body),
                 {"Content-Type": "application/json"})
    return conn.getresponse()


@pytest.fixture()
def protokoll(tmp_path, monkeypatch):
    pfad = tmp_path / "protokoll.json"
    monkeypatch.setenv("FALSCH_PROTOKOLL", str(pfad))
    return pfad


def _geladen(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


def test_bild_anfrage_cli_sieht_datei_flags_und_verweis_dann_geloescht(server, protokoll):
    resp = _post_bilder(server(), 1)
    assert resp.status == 200
    p = _geladen(protokoll)
    argv = p["argv"]
    assert argv[argv.index("--add-dir") + 1] == p["ordner"]
    assert Path(p["ordner"]).name.startswith("mshim-")
    erlaubt = argv[argv.index("--allowedTools") + 1:]
    assert f"Read({p['ordner']}/**)" in erlaubt
    assert "Read" not in argv  # nie das nackte Read: sonst liest die CLI jede Datei
    gesperrt = argv[argv.index("--disallowedTools") + 1:]
    for werkzeug in ("Bash", "Write", "Edit", "WebFetch", "WebSearch"):
        assert werkzeug in gesperrt
    assert p["dateien"] == {"bild-1.png": PNG.hex()}
    assert f"[Bild 1: {os.path.join(p['ordner'], 'bild-1.png')}" in p["stdin"]
    assert "Read-Werkzeug" in p["stdin"]
    assert not os.path.exists(p["ordner"])
    # Read allein loest den Captain-Systemprompt-Zusatz NICHT aus
    assert "--system-prompt-file" not in argv


def test_read_als_einziges_werkzeug_laesst_systemprompt_unveraendert(server, protokoll):
    conn = http.client.HTTPConnection("127.0.0.1", server(), timeout=30)
    body = {"messages": [{"role": "system", "content": "Du bist Designer."},
                         {"role": "user", "content": [_bild()]}]}
    conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    assert conn.getresponse().status == 200
    p = _geladen(protokoll)
    assert p["system"] == "Du bist Designer."
    assert f"Read({p['ordner']}/**)" in p["argv"] and "Read" not in p["argv"]


def test_bild_anfrage_cli_exit_loescht_ordner_und_gibt_502(server, protokoll):
    resp = _post_bilder(server("exit"), 1)
    assert resp.status == 502
    assert not os.path.exists(_geladen(protokoll)["ordner"])


def test_bild_anfrage_im_stream_pfad(server, protokoll):
    daten = list(_chunks(_post_bilder(server(), 2, stream=True, echt=True)))
    assert daten[-1][1] == "[DONE]"
    p = _geladen(protokoll)
    assert "--add-dir" in p["argv"] and "Read" not in p["argv"]
    assert f"Read({p['ordner']}/**)" in p["argv"] and "--disallowedTools" in p["argv"]
    assert sorted(p["dateien"]) == ["bild-1.png", "bild-2.png"]
    assert not os.path.exists(p["ordner"])


def test_bild_anfrage_im_stream_pfad_cli_exit_loescht_ordner(server, protokoll):
    daten = list(_chunks(_post_bilder(server("exit"), 1, stream=True, echt=True)))
    assert json.loads(daten[-2][1])["choices"][0]["finish_reason"] == "error"
    assert not os.path.exists(_geladen(protokoll)["ordner"])


def test_sieben_bilder_ist_400(server, protokoll):
    resp = _post_bilder(server(), 7)
    assert resp.status == 400
    assert not protokoll.exists()  # CLI nie gestartet


def test_gif_ist_400(server):
    conn = http.client.HTTPConnection("127.0.0.1", server(), timeout=30)
    body = {"messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/gif;base64,R0lGOA=="}}]}]}
    conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    assert conn.getresponse().status == 400


def test_ohne_bildteile_argumente_unveraendert(server, protokoll):
    assert _post(server(), False).status == 200
    argv = _geladen(protokoll)["argv"]
    assert "--add-dir" not in argv and "--allowedTools" not in argv and "Read" not in argv
    assert "--disallowedTools" not in argv
    assert argv[:3] == ["-p", "--output-format", "json"]


# -- Budget-Waechter (Spec 2026-10-06) ---------------------------------------
def _budget_modul(tmp_path, erlaubt: bool, grund: str):
    p = tmp_path / "budget_fake.py"
    p.write_text(
        "from types import SimpleNamespace\n"
        "GEBUCHT = []\n"
        f"def pruefen(agent, *, umgebung=None):\n    return SimpleNamespace(erlaubt={erlaubt}, grund={grund!r}, agent=agent)\n"
        "def buchen(agent, ergebnis, dauer_s, *, umgebung=None):\n    GEBUCHT.append((agent, ergebnis))\n",
        encoding="utf-8")
    return p


def test_budget_modul_mit_dataclass_und_future_annotations(monkeypatch, tmp_path):
    """Regression: ohne sys.modules-Eintrag scheitert @dataclass -> alles 429."""
    p = tmp_path / "budget_dataclass.py"
    p.write_text(
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\n"
        "class Entscheidung:\n    erlaubt: bool\n    grund: str\n    agent: str\n"
        "def pruefen(agent, *, umgebung=None):\n    return Entscheidung(True, 'ok_dc', agent)\n"
        "def buchen(agent, ergebnis, dauer_s, *, umgebung=None):\n    pass\n",
        encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(p))
    shim._BUDGET_CACHE.clear()
    assert shim.budget_pruefen() == (True, "ok_dc")
    shim._BUDGET_CACHE.clear()


def test_budget_aus_ohne_agentenname(monkeypatch):
    monkeypatch.delenv("VIBEMIND_AGENT", raising=False)
    assert shim.budget_pruefen() == (True, "aus")


def test_budget_ablehnung(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(_budget_modul(tmp_path, False, "tagesgrenze")))
    shim._BUDGET_CACHE.clear()
    assert shim.budget_pruefen() == (False, "tagesgrenze")


def test_budget_erlaubt_uebergang(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(_budget_modul(tmp_path, True, "ok_uebergang")))
    shim._BUDGET_CACHE.clear()
    assert shim.budget_pruefen() == (True, "ok_uebergang")


def test_budget_modul_fehlt_ist_waechter_fehler(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(tmp_path / "gibtsnicht.py"))
    shim._BUDGET_CACHE.clear()
    assert shim.budget_pruefen() == (False, "waechter_fehler")


def test_budget_ablehnung_http_429_ohne_cli_aufruf(server, protokoll, monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(_budget_modul(tmp_path, False, "tagesgrenze")))
    resp = _post(server(), False)
    assert resp.status == 429
    err = json.loads(resp.read())["error"]
    assert err["type"] == "budget"
    assert "tagesgrenze" in err["message"] and "marketing-chat" in err["message"]
    assert not protokoll.exists()  # falsche_cli.py wurde nie gestartet


def test_budget_erlaubt_http_bucht_ok(server, protokoll, monkeypatch, tmp_path):
    modul = _budget_modul(tmp_path, True, "ok")
    log = tmp_path / "gebucht.txt"
    modul.write_text(modul.read_text(encoding="utf-8").replace(
        "GEBUCHT.append((agent, ergebnis))",
        f"open({str(log)!r}, 'a').write(agent + ':' + ergebnis + chr(10))"), encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_AGENT", "marketing-chat")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(modul))
    resp = _post(server(), False)
    assert resp.status == 200
    resp.read()
    assert protokoll.exists()
    assert log.read_text(encoding="utf-8").strip() == "marketing-chat:ok"


def _extra_config(tmp_path: Path, monkeypatch) -> None:
    datei = tmp_path / "extra-mcp.json"
    datei.write_text(json.dumps({"mcpServers": {"marketing": {"command": "x"}},
                                 "allowedTools": ["mcp__marketing__versand_beauftragen"]}), encoding="utf-8")
    monkeypatch.setenv("SHIM_EXTRA_MCP_CONFIG", str(datei))
    monkeypatch.setattr(shim, "resolve_cli", lambda: "cli")


def _bauen(**kw):
    argv, datei, _ = shim._build_command(system_prompt="S", model=None, response_format=None, streaming=False, **kw)
    if datei:
        os.unlink(datei)
    return argv


def test_ohne_flag_behaelt_marketing_werkzeuge(tmp_path, monkeypatch):
    _extra_config(tmp_path, monkeypatch)
    argv = _bauen()
    assert "marketing" in json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert "mcp__marketing__versand_beauftragen" in argv


def test_flag_ohne_werkzeuge_laesst_extra_server_weg(tmp_path, monkeypatch):
    _extra_config(tmp_path, monkeypatch)
    argv = _bauen(ohne_werkzeuge=True)
    assert json.loads(argv[argv.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert not any(a.startswith("mcp__") for a in argv) and "--allowedTools" not in argv


def test_flag_ohne_werkzeuge_behaelt_bild_read_und_sperren(tmp_path, monkeypatch):
    _extra_config(tmp_path, monkeypatch)
    argv = _bauen(ohne_werkzeuge=True, bilder_ordner=str(tmp_path))
    assert argv[argv.index("--allowedTools") + 1:argv.index("--disallowedTools")] == [f"Read({tmp_path}/**)"]
    assert "Bash" in argv[argv.index("--disallowedTools") + 1:]
    assert not any(a.startswith("mcp__") for a in argv)


@pytest.mark.parametrize("flag,stream", [(True, False), (True, True), (False, False)])
def test_body_flag_marketing_ohne_werkzeuge_erreicht_die_cli(server, protokoll, tmp_path, monkeypatch, flag, stream):
    _extra_config(tmp_path, monkeypatch)
    conn = http.client.HTTPConnection("127.0.0.1", server(), timeout=30)
    body = {"stream": stream, "messages": [{"role": "user", "content": "hi"}]}
    if stream:
        body["marketing_stream"] = True
    if flag:
        body["marketing_ohne_werkzeuge"] = True
    conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    conn.getresponse().read()
    argv = _geladen(protokoll)["argv"]
    server_cfg = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert ("marketing" in server_cfg) is (not flag)
    assert ("mcp__marketing__versand_beauftragen" in argv) is (not flag)


# --- Denken sichtbar -------------------------------------------------------
def _sse(server, body, modus: str = ""):
    port = server(modus)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("POST", "/v1/chat/completions", json.dumps(body),
                 {"Content-Type": "application/json"})
    resp = conn.getresponse()
    return [json.loads(p) for _, p in _chunks(resp) if p != "[DONE]"]


def _denk_body(**extra):
    return {"model": "claude-code-sonnet", "stream": True, "marketing_stream": True,
            "messages": [{"role": "user", "content": "hi"}], **extra}


def test_denk_schalter_nur_auf_anforderung(server, protokoll):
    _sse(server, _denk_body())
    argv = json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    assert "--thinking-display" not in argv
    _sse(server, _denk_body(marketing_denken=True))
    argv = json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    i = argv.index("--thinking-display")
    assert argv[i + 1] == "summarized"
    assert argv[argv.index("--max-thinking-tokens") + 1] == "4000"


def test_marketing_denken_0_schaltet_ab(server, protokoll, monkeypatch):
    monkeypatch.setenv("MARKETING_DENKEN", "0")
    _sse(server, _denk_body(marketing_denken=True))
    argv = json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    assert "--thinking-display" not in argv and "--max-thinking-tokens" not in argv


def test_denken_kommt_als_reasoning_content(server):
    chunks = _sse(server, _denk_body(marketing_denken=True))
    deltas = [c["choices"][0]["delta"] for c in chunks]
    denken = "".join(d.get("reasoning_content", "") for d in deltas)
    inhalt = "".join(d.get("content", "") or "" for d in deltas)
    assert denken == "Let me think about it."
    assert inhalt == "Antwort"                 # Denken nie im Inhalt


def test_rueckfall_ohne_denk_schalter(server):
    chunks = _sse(server, _denk_body(marketing_denken=True), modus="denken_abgelehnt")
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert "".join(d.get("reasoning_content", "") for d in deltas) == "(Denken nicht verfügbar)"
    assert "".join(d.get("content", "") or "" for d in deltas) == "eins zwei drei"
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"


def _laeufe(zaehler: Path) -> int:
    return len(zaehler.read_text(encoding="utf-8").splitlines()) if zaehler.exists() else 0


def test_rueckfall_bei_anderem_fehlertext(server, tmp_path, monkeypatch):
    zaehler = tmp_path / "zaehler.txt"
    monkeypatch.setenv("FALSCH_ZAEHLER", str(zaehler))
    chunks = _sse(server, _denk_body(marketing_denken=True), modus="denken_wert_ungueltig")
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert "".join(d.get("reasoning_content", "") for d in deltas) == "(Denken nicht verfügbar)"
    assert "".join(d.get("content", "") or "" for d in deltas) == "eins zwei drei"
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert _laeufe(zaehler) == 2


def test_fehler_nach_erstem_stueck_wird_nicht_wiederholt(server, tmp_path, monkeypatch):
    zaehler = tmp_path / "zaehler.txt"
    monkeypatch.setenv("FALSCH_ZAEHLER", str(zaehler))
    chunks = _sse(server, _denk_body(marketing_denken=True), modus="fehler_nach_stueck")
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert "reasoning_content" not in "".join(d for x in deltas for d in x)
    assert chunks[-1]["choices"][0]["finish_reason"] == "error"
    assert _laeufe(zaehler) == 1


def test_fehler_ohne_denken_wird_nicht_wiederholt(server, tmp_path, monkeypatch):
    zaehler = tmp_path / "zaehler.txt"
    monkeypatch.setenv("FALSCH_ZAEHLER", str(zaehler))
    chunks = _sse(server, _denk_body(), modus="exit")
    assert chunks[-1]["choices"][0]["finish_reason"] == "error"
    assert _laeufe(zaehler) == 1


def test_rueckfall_wird_nicht_selbst_wiederholt():
    aufrufe = []

    def kaputt(**kw):
        aufrufe.append(kw.get("denken"))
        raise shim.ShimError("immer kaputt")
        yield  # pragma: no cover

    original = shim.stream_claude
    shim.stream_claude = kaputt
    try:
        with pytest.raises(shim.ShimError, match="immer kaputt"):
            list(shim.stream_denkend(denken=True))
    finally:
        shim.stream_claude = original
    assert aufrufe == [True, False]


def test_text_stuecke_ohne_mit_denken_ignoriert_thinking():
    zeilen = ['{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"x"}}}',
              '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"a"}}}']
    assert list(shim.text_stuecke(zeilen)) == ["a"]
    mit = list(shim.text_stuecke(zeilen, mit_denken=True))
    assert mit == ["x", "a"] and isinstance(mit[0], shim.Denken) and not isinstance(mit[1], shim.Denken)


# --- Websuche (Spec 2026-10-09-marke-exakt §2) -------------------------------
def _web_body(**extra):
    return _denk_body(marketing_websuche=True, marketing_ohne_werkzeuge=True, **extra)


def _liste(argv, schalter):
    i, aus = argv.index(schalter) + 1, []
    while i < len(argv) and not argv[i].startswith("--"):
        aus.append(argv[i])
        i += 1
    return aus


def test_websuche_nur_mit_flag(server, protokoll):
    _sse(server, _denk_body())
    assert "WebSearch" not in json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    _sse(server, _web_body())
    argv = json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    assert "WebSearch" in _liste(argv, "--allowedTools")
    gesperrt = _liste(argv, "--disallowedTools")
    assert "WebFetch" in gesperrt and "Bash" in gesperrt and "WebSearch" not in gesperrt


def test_websuche_mit_bildern_webfetch_bleibt_gesperrt(tmp_path, monkeypatch):
    monkeypatch.setattr(shim, "resolve_cli", lambda: "cli")
    argv = _bauen(ohne_werkzeuge=True, bilder_ordner=str(tmp_path), websuche=True)
    assert _liste(argv, "--allowedTools")[-2:] == [f"Read({tmp_path}/**)", "WebSearch"]
    gesperrt = _liste(argv, "--disallowedTools")
    assert "WebFetch" in gesperrt and "WebSearch" not in gesperrt


def test_websuche_genutzt_kommt_als_marketing_werkzeug(server):
    chunks = _sse(server, _web_body(), modus="websuche_genutzt")
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert [d["marketing_werkzeug"] for d in deltas if "marketing_werkzeug" in d] == ["WebSearch"]
    assert "".join(d.get("content", "") or "" for d in deltas) == "Antwort"


def test_websuche_abgelehnt_einmal_ohne(server, tmp_path, monkeypatch):
    zaehler = tmp_path / "zaehler.txt"
    monkeypatch.setenv("FALSCH_ZAEHLER", str(zaehler))
    chunks = _sse(server, _web_body(), modus="websuche_abgelehnt")
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert [d["marketing_werkzeug"] for d in deltas if "marketing_werkzeug" in d] == ["WebSearch:aus"]
    assert "".join(d.get("content", "") or "" for d in deltas) == "eins zwei drei"
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop" and _laeufe(zaehler) == 2


def test_rueckfall_reihenfolge_erst_websuche_dann_denken():
    aufrufe = []

    def kaputt(**kw):
        aufrufe.append((kw.get("websuche"), kw.get("denken")))
        raise shim.ShimError("immer kaputt")
        yield  # pragma: no cover

    original = shim.stream_claude
    shim.stream_claude = kaputt
    try:
        with pytest.raises(shim.ShimError, match="immer kaputt"):
            list(shim.stream_denkend(websuche=True, denken=True))
    finally:
        shim.stream_claude = original
    assert aufrufe == [(True, True), (False, True), (False, False)]


def test_text_stuecke_meldet_websuche_nur_auf_wunsch():
    zeilen = ['{"type":"stream_event","event":{"type":"content_block_start","index":0,"content_block":'
              '{"type":"server_tool_use","id":"s","name":"web_search","input":{}}}}',
              '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"a"}}}']
    assert list(shim.text_stuecke(zeilen)) == ["a"]
    mit = list(shim.text_stuecke(zeilen, mit_werkzeug=True))
    assert mit == ["WebSearch", "a"] and isinstance(mit[0], shim.Werkzeug) and not isinstance(mit[1], shim.Werkzeug)


def test_websuche_ohne_ohne_werkzeuge_wird_ignoriert(server, protokoll):
    _sse(server, _denk_body(marketing_websuche=True))
    argv = json.loads(protokoll.read_text(encoding="utf-8"))["argv"]
    assert "WebSearch" not in argv and "--allowedTools" not in argv

# --- Eingebaute Werkzeuge sperren (--tools) -----------------------------------
def _tools(argv):
    i = argv.index("--tools") + 1
    aus = []
    while i < len(argv) and not (argv[i].startswith("--") and argv[i] != ""):
        aus.append(argv[i])
        i += 1
    return aus


def test_tools_leer_ohne_bilder_ohne_websuche():
    argv = _bauen(ohne_werkzeuge=True)
    assert argv[argv.index("--tools") + 1] == ""
    assert _tools(argv) == [""]


def test_tools_nur_read_mit_bildern(tmp_path):
    argv = _bauen(ohne_werkzeuge=True, bilder_ordner=str(tmp_path))
    assert _tools(argv) == ["Read"]


def test_tools_nur_websearch_mit_websuche():
    argv = _bauen(ohne_werkzeuge=True, websuche=True)
    assert _tools(argv) == ["WebSearch"]


def test_tools_read_und_websearch(tmp_path):
    argv = _bauen(ohne_werkzeuge=True, bilder_ordner=str(tmp_path), websuche=True)
    assert _tools(argv) == ["Read", "WebSearch"]


def test_tools_fehlt_ohne_ohne_werkzeuge(tmp_path):
    assert "--tools" not in _bauen()
    assert "--tools" not in _bauen(bilder_ordner=str(tmp_path))


def test_tools_websuche_rueckfall_ohne_websearch(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_CLI", _cli_huelle(tmp_path))
    monkeypatch.setenv("FALSCH_MODUS", "websuche_abgelehnt")
    monkeypatch.setenv("FALSCH_ZAEHLER", str(tmp_path / "zaehler.txt"))
    gebaut = []
    echt = shim._build_command

    def merke(**kw):
        ergebnis = echt(**kw)
        gebaut.append(list(ergebnis[0]))
        return ergebnis
    monkeypatch.setattr(shim, "_build_command", merke)
    list(shim.stream_denkend(system_prompt="S", transcript="hi", model=None, timeout=30,
                             ohne_werkzeuge=True, websuche=True))
    assert len(gebaut) == 2
    assert _tools(gebaut[0]) == ["WebSearch"] and _tools(gebaut[1]) == [""]



def test_zeitlimit_beendet_den_ganzen_baum(tmp_path, monkeypatch):
    """Video-Claw 18.10.2026: ein CLI-Lauf hing ueber eine Stunde, obwohl --timeout 1800 gesetzt war -
    subprocess.run wartete nach dem Zeitlimit endlos auf Kanaele, die ein Unterprozess offen hielt."""
    monkeypatch.setenv("CLAUDE_CODE_CLI", _cli_huelle(tmp_path))
    monkeypatch.setenv("FALSCH_MODUS", "haengen_mit_kind")
    start = time.monotonic()
    with pytest.raises(shim.ShimError, match="timed out"):
        shim.run_claude(system_prompt="s", transcript="t", model="claude-code-sonnet", timeout=3)
    assert time.monotonic() - start < 30


def test_stream_zeitlimit_beendet_den_ganzen_baum(tmp_path, monkeypatch):
    """Wie test_zeitlimit_beendet_den_ganzen_baum, fuer den Streaming-Weg (Marketing-Chat):
    proc.kill() beendete nur die CLI, das Lesen von stdout wartete auf Enkel, die es offen hielten."""
    monkeypatch.setenv("CLAUDE_CODE_CLI", _cli_huelle(tmp_path))
    monkeypatch.setenv("FALSCH_MODUS", "haengen_mit_kind")
    start = time.monotonic()
    with pytest.raises(shim.ShimError, match="timed out"):
        list(shim.stream_claude(system_prompt="s", transcript="t", model="claude-code-sonnet", timeout=3))
    assert time.monotonic() - start < 30


# --- Chat-Runde: Koerperfeld marketing_chat (Spec 2026-12-08-marketing-chat-gemeinsam-design.md Abschnitt 5) ----
WURZEL = SHIM_DIR.parents[3]                     # vibemind-os
BITTE = "0f8e2a4c-1b3d-4e5f-9a6b-7c8d9e0f1a2b"   # erfunden
BEZUG = {"bereich": "plan", "monat": "2027-05", "titel": "Mai 2027"}
CHAT_PFLICHT = ("firma", "bereich", "bezug", "bitte")


def _chat(**anders) -> dict:
    return {"firma": "alpha", "bereich": "plan", "bezug": dict(BEZUG), "bitte": BITTE, **anders}


def _chat_body(**extra) -> dict:
    return {"messages": [{"role": "user", "content": "hi"}], "marketing_chat": _chat(), **extra}


def _cw():
    if str(WURZEL) not in sys.path:
        sys.path.insert(0, str(WURZEL))
    from spaces.marketing.claw import chat_werkzeuge
    return chat_werkzeuge


def _volle_umgebung(tmp_path: Path, monkeypatch) -> Path:
    """Zusatzliste mit zwei Servern und ein aktiver Captain-Server: beides darf eine Chat-Runde nicht sehen."""
    datei = tmp_path / "extra-zwei.json"
    datei.write_text(json.dumps({
        "mcpServers": {"marketing": {"command": "x"}, "zweiter": {"command": "y"}},
        "allowedTools": ["mcp__marketing__versand_beauftragen", "mcp__zweiter__reel_beauftragen"]}), encoding="utf-8")
    captain = tmp_path / "captain_mcp.py"
    captain.write_text("", encoding="utf-8")
    monkeypatch.setenv("SHIM_EXTRA_MCP_CONFIG", str(datei))
    monkeypatch.setenv("CAPTAIN_ARTIFACT_ROOT", str(tmp_path))
    monkeypatch.setenv("CAPTAIN_ARTIFACT_MCP", str(captain))
    monkeypatch.delenv("CAPTAIN_MCP_PYTHON", raising=False)
    monkeypatch.delenv("CAPTAIN_REPO_ROOT", raising=False)
    monkeypatch.delenv("MARKETING_CHAT_MCP_PYTHON", raising=False)
    monkeypatch.setattr(shim, "resolve_cli", lambda: "cli")
    return captain


def _bauen_mit_system(**kw) -> tuple[list[str], str]:
    argv, datei, _ = shim._build_command(system_prompt="S", model=None, response_format=None, streaming=False, **kw)
    system = ""
    if datei:
        system = Path(datei).read_text(encoding="utf-8")
        os.unlink(datei)
    return argv, system


def test_chat_runde_ohne_feld_ist_none():
    assert shim.chat_runde({"messages": [], "marketing_ohne_werkzeuge": True}) is None
    assert shim.chat_runde({}) is None


def test_chat_runde_gibt_die_fuenf_angaben():
    assert shim.chat_runde({"marketing_chat": _chat()}) == {
        "firma": "alpha", "bereich": "plan", "bezug": BEZUG, "bitte": BITTE, "quelle": "leiste"}
    for quelle in ("leiste", "sprache", "uebergabe"):
        assert shim.chat_runde({"marketing_chat": _chat(quelle=quelle)})["quelle"] == quelle
    assert shim.chat_runde({"marketing_chat": _chat(firma="a", bereich="allgemein", bezug={})})["firma"] == "a"
    assert shim.chat_runde({"marketing_chat": _chat(firma="b" + "x_-9" * 10)})["firma"] == "b" + "x_-9" * 10


def _ohne(feld: str) -> dict:
    chat = _chat()
    del chat[feld]
    return chat


@pytest.mark.parametrize("feld", [
    *[_ohne(f) for f in CHAT_PFLICHT],
    "kein-objekt", ["alpha"], None, 7,
    _chat(bereich="gibt_es_nicht"), _chat(bereich=None), _chat(bereich=["plan"]),
    _chat(bitte="keine-uuid"), _chat(bitte=BITTE[:-1]), _chat(bitte=BITTE + "\n"), _chat(bitte="{" + BITTE + "}"),
    _chat(bitte=BITTE.replace("-", "")), _chat(bitte=7),
    _chat(firma="Alpha"), _chat(firma="1alpha"), _chat(firma="al pha"), _chat(firma="alpha\n"),
    _chat(firma="a" * 42), _chat(firma=""), _chat(firma=None),
    _chat(bezug="plan"), _chat(bezug=["plan"]), _chat(bezug=None),
    _chat(bezug={"bereich": "plan", "titel": "x" * 3000}),
    _chat(quelle="telegram"), _chat(quelle=None),
])
def test_chat_runde_lehnt_unvollstaendiges_ab(feld):
    with pytest.raises(shim.ShimEingabeFehler):
        shim.chat_runde({"marketing_chat": feld})


@pytest.mark.parametrize("extra", [
    {"marketing_stream": True, "stream": True},
    {"marketing_websuche": True},
    {"marketing_websuche": True, "marketing_ohne_werkzeuge": True},
    {"messages": [{"role": "user", "content": [{"type": "text", "text": "Schau"}, _bild()]}]},
])
def test_chat_runde_nicht_mit_strom_websuche_bildern(extra):
    with pytest.raises(shim.ShimEingabeFehler):
        shim.chat_runde(_chat_body(**extra))


def test_chat_runde_tief_verschachtelter_bezug_ist_400():
    """json.dumps wirft bei tiefer Verschachtelung RecursionError: das ist ein zu grosser Bezug (400), kein Absturz."""
    innen: dict = {}
    for _ in range(100_000):
        innen = {"a": innen}
    with pytest.raises(shim.ShimEingabeFehler):
        shim.chat_runde({"marketing_chat": _chat(bezug={"bereich": "plan", "a": innen})})


def test_chat_runde_mit_ohne_werkzeuge_ist_dieselbe_runde(tmp_path, monkeypatch):
    """Der Arbeiter schickt zum Feld auch marketing_ohne_werkzeuge (eine alte Tuer faellt so auf "keine Werkzeuge"
    statt auf die grosse Liste zurueck). marketing_chat gewinnt: gleiche Runde, gleiche Kommandozeile."""
    _volle_umgebung(tmp_path, monkeypatch)
    allein = shim.chat_runde(_chat_body())
    beide = shim.chat_runde(_chat_body(marketing_ohne_werkzeuge=True))
    assert beide == allein
    argv_allein, system_allein = _bauen_mit_system(chat=allein)
    argv_beide, system_beide = _bauen_mit_system(chat=beide, ohne_werkzeuge=True)
    # das letzte Stueck ist der Pfad der Systemprompt-Datei (je Aufruf eine neue Temp-Datei)
    assert argv_beide[:-1] == argv_allein[:-1] and system_beide == system_allein
    konfig = json.loads(argv_beide[argv_beide.index("--mcp-config") + 1])["mcpServers"]
    assert list(konfig) == ["mkchat"]
    assert _tools(argv_beide) == [""]


def test_chat_befehl_hat_genau_einen_server(tmp_path, monkeypatch):
    _volle_umgebung(tmp_path, monkeypatch)
    cw = _cw()
    argv, system = _bauen_mit_system(chat=shim.chat_runde({"marketing_chat": _chat()}))
    konfig = json.loads(argv[argv.index("--mcp-config") + 1])
    assert konfig == {"mcpServers": {cw.SERVER: {
        "command": sys.executable,
        "args": ["-m", "spaces.marketing.claw.chat_werkzeuge"],
        "env": {"MK_CHAT_FIRMA": "alpha", "MK_CHAT_BEREICH": "plan", "MK_CHAT_BEZUG": json.dumps(BEZUG),
                "MK_CHAT_BITTE": BITTE, "MK_CHAT_QUELLE": "leiste", "PYTHONPATH": str(WURZEL)}}}}
    assert cw.SERVER == "mkchat"
    assert json.loads(konfig["mcpServers"]["mkchat"]["env"]["MK_CHAT_BEZUG"]) == BEZUG
    assert "--strict-mcp-config" in argv
    # keine eingebauten Werkzeuge: dasselbe Muster wie bei ohne_werkzeuge
    assert argv[argv.index("--tools") + 1] == "" and _tools(argv) == [""]
    erwartet = [f"mcp__mkchat__{n}" for n in cw.namen("plan", "leiste")]
    assert "mcp__mkchat__uebergeben" in erwartet
    assert _liste(argv, "--allowedTools") == erwartet
    assert argv.count("--allowedTools") == 1 and argv.count("--mcp-config") == 1
    assert not any(a.startswith(("mcp__marketing", "mcp__captain", "mcp__zweiter")) for a in argv)
    assert "--add-dir" not in argv and "--disallowedTools" not in argv
    # Captain-Zusatz am Systemprompt entfaellt
    assert system == "S"


def test_chat_befehl_python_aus_umgebung(tmp_path, monkeypatch):
    _volle_umgebung(tmp_path, monkeypatch)
    monkeypatch.setenv("MARKETING_CHAT_MCP_PYTHON", r"C:\erfunden\python.exe")
    argv = _bauen(chat=shim.chat_runde({"marketing_chat": _chat()}))
    assert json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["mkchat"]["command"] == \
        r"C:\erfunden\python.exe"


def test_chat_befehl_ohne_schluessel(tmp_path, monkeypatch):
    _volle_umgebung(tmp_path, monkeypatch)
    werte = {"MARKETING_BILD_KEY": "bild-erfunden-7f3a91", "MARKETING_AGENT_KEY": "agent-erfunden-2c84d0",
             "MARKETING_API_KEY": "api-erfunden-5e61b7"}
    for name, wert in werte.items():
        monkeypatch.setenv(name, wert)
    argv = _bauen(chat=shim.chat_runde({"marketing_chat": _chat()}))
    for name, wert in werte.items():
        assert not any(wert in a for a in argv), name
        assert not any(name in a for a in argv), name
    env = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["mkchat"]["env"]
    assert sorted(env) == sorted(["MK_CHAT_FIRMA", "MK_CHAT_BEREICH", "MK_CHAT_BEZUG", "MK_CHAT_BITTE",
                                  "MK_CHAT_QUELLE", "PYTHONPATH"])


@pytest.mark.parametrize("quelle", ["leiste", "uebergabe"])
@pytest.mark.parametrize("rest, da", [
    ({"werk": BITTE, "szene": 3}, True), ({"werk": BITTE.upper()}, True), ({}, False), ({"werk": "kaputt"}, False),
    ({"werk": BITTE, "monat": "2027-05"}, False)])
def test_tuer_und_server_geben_dieselben_namen(tmp_path, monkeypatch, rest, da, quelle):
    """Der Server baut aus dem, was in seiner Umgebung ankommt, dieselbe Liste, die die Tuer freigibt."""
    _volle_umgebung(tmp_path, monkeypatch)
    cw = _cw()
    chat = _chat(bereich="werkbank", bezug={"bereich": "werkbank", **rest}, quelle=quelle)
    argv = _bauen(chat=shim.chat_runde({"marketing_chat": chat}))
    env = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["mkchat"]["env"]
    gebaut: list[str] = []

    class Halt(Exception):
        pass

    def merken(*a, echt=cw.werkzeuge, **kw):
        gebaut.extend(f.__name__ for f in echt(*a, **kw))
        raise Halt
    for name, wert in {**env, "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": "erfunden"}.items():
        monkeypatch.setenv(name, wert)
    monkeypatch.setattr(cw, "umgebung_laden", lambda: None)
    monkeypatch.setattr(cw, "schluessel_laden", lambda: None)
    monkeypatch.setattr(cw, "werkzeuge", merken)
    with pytest.raises(Halt):
        cw.main()
    assert _liste(argv, "--allowedTools") == [f"mcp__mkchat__{n}" for n in gebaut]
    assert ("video_wunsch_eintragen" in gebaut) is ("video_ton_vormerken" in gebaut) is (da and quelle == "leiste")


def test_uebergabe_runde_ohne_uebergeben(tmp_path, monkeypatch):
    _volle_umgebung(tmp_path, monkeypatch)
    cw = _cw()
    argv = _bauen(chat=shim.chat_runde({"marketing_chat": _chat(quelle="uebergabe")}))
    erlaubt = _liste(argv, "--allowedTools")
    assert erlaubt == [f"mcp__mkchat__{n}" for n in cw.namen("plan", "uebergabe")]
    assert "mcp__mkchat__uebergeben" not in erlaubt and erlaubt
    env = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["mkchat"]["env"]
    assert env["MK_CHAT_QUELLE"] == "uebergabe"


def test_ohne_feld_bleibt_der_befehl_wie_bisher(tmp_path, monkeypatch):
    """argv gegen die Aufnahme vor der Aenderung (Task 5): ohne marketing_chat bleibt alles, wie es war."""
    captain = _volle_umgebung(tmp_path, monkeypatch)
    captain_cfg = {"captain": {"command": sys.executable, "args": [str(captain)],
                               "env": {"CAPTAIN_ARTIFACT_ROOT": str(tmp_path)}}}
    captain_tools = ["mcp__captain__write_artifact", "mcp__captain__read_artifact", "mcp__captain__get_contract_schema"]
    kopf = ["cli", "-p", "--output-format", "json", "--strict-mcp-config", "--mcp-config"]
    for kw in ({"ohne_werkzeuge": True}, {"ohne_werkzeuge": True, "chat": None}):
        # Pruefung der Vorbild-Uebernahme, Fund 9a: ohne_werkzeuge heisst kein Server, auch nicht Captain.
        argv, system = _bauen_mit_system(**kw)
        assert argv[:-1] == kopf + ['{"mcpServers": {}}', "--setting-sources", "", "--tools", "",
                                    "--system-prompt-file"]
        assert system == "S"
    argv, _ = _bauen_mit_system(chat=None)
    alles = {**captain_cfg, "marketing": {"command": "x"}, "zweiter": {"command": "y"}}
    assert argv[:-1] == kopf + [json.dumps({"mcpServers": alles}), "--setting-sources", "", "--allowedTools",
                                *captain_tools, "mcp__marketing__versand_beauftragen",
                                "mcp__zweiter__reel_beauftragen", "--system-prompt-file"]
    monkeypatch.delenv("SHIM_EXTRA_MCP_CONFIG")
    monkeypatch.delenv("CAPTAIN_ARTIFACT_ROOT")
    argv, _ = _bauen_mit_system(ohne_werkzeuge=True, chat=None)
    assert argv[:-1] == kopf + ['{"mcpServers": {}}', "--setting-sources", "", "--tools", "", "--system-prompt-file"]


def test_run_claude_reicht_chat_durch(tmp_path, monkeypatch):
    gebaut = []
    echt = shim._build_command

    def merke(**kw):
        gebaut.append(kw.get("chat"))
        return echt(**kw)
    monkeypatch.setenv("CLAUDE_CODE_CLI", _cli_huelle(tmp_path))
    monkeypatch.setattr(shim, "_build_command", merke)
    runde = shim.chat_runde({"marketing_chat": _chat()})
    shim.run_claude(system_prompt="s", transcript="t", model=None, timeout=30, chat=runde)
    shim.run_claude(system_prompt="s", transcript="t", model=None, timeout=30)
    assert gebaut == [runde, None]


def _post_body(port: int, body: dict):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    return conn.getresponse()


def test_chat_runde_erreicht_die_cli(server, protokoll, tmp_path, monkeypatch):
    _extra_config(tmp_path, monkeypatch)
    resp = _post_body(server(), _chat_body())
    assert resp.status == 200
    resp.read()
    argv = _geladen(protokoll)["argv"]
    konfig = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert list(konfig) == ["mkchat"]
    assert konfig["mkchat"]["env"]["MK_CHAT_BITTE"] == BITTE
    assert not any(a.startswith("mcp__marketing") for a in argv)
    assert _tools(argv) == [""]


def test_chat_runde_mit_ohne_werkzeuge_erreicht_die_cli(server, protokoll, tmp_path, monkeypatch):
    _extra_config(tmp_path, monkeypatch)
    resp = _post_body(server(), _chat_body(marketing_ohne_werkzeuge=True))
    assert resp.status == 200
    resp.read()
    argv = _geladen(protokoll)["argv"]
    konfig = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert list(konfig) == ["mkchat"]
    assert not any(a.startswith("mcp__marketing") for a in argv)
    assert _tools(argv) == [""]


@pytest.mark.parametrize("body", [
    _chat_body(marketing_chat=_ohne("bitte")),
    _chat_body(marketing_chat=_chat(bereich="gibt_es_nicht")),
    _chat_body(marketing_stream=True, stream=True),
    _chat_body(marketing_websuche=True),
])
def test_chat_feld_ungueltig_ist_400_ohne_cli(server, protokoll, body):
    resp = _post_body(server(), body)
    assert resp.status == 400
    assert json.loads(resp.read())["error"]["type"] == "shim_error"
    assert not protokoll.exists()


class _HandlerAttrappe(shim.Handler):
    def __init__(self):  # kein Socket
        self.gesendet: list[tuple[int, dict]] = []

    def _send_json(self, status, body):
        self.gesendet.append((status, body))


def _ohne_mcp(monkeypatch) -> list[str]:
    """find_spec meldet das Paket mcp als fehlend; andere Namen gehen an das echte find_spec."""
    echt = shim.importlib.util.find_spec
    gefragt: list[str] = []

    def find_spec(name, *a, **kw):
        if name == "mcp":
            gefragt.append(name)
            return None
        return echt(name, *a, **kw)
    monkeypatch.setattr(shim.importlib.util, "find_spec", find_spec)
    return gefragt


def test_chat_ohne_mcp_im_python_der_tuer_ist_sauberer_fehler(monkeypatch):
    """Ohne MARKETING_CHAT_MCP_PYTHON startet der Werkzeug-Server mit dem Python der Tuer. Fehlt dort mcp, startete
    er nie und die Runde endete als "fertig" ohne Werkzeuge: stattdessen scheitert nur diese Anfrage (502), ohne
    CLI und ohne Buchung im Budget."""
    monkeypatch.delenv("MARKETING_CHAT_MCP_PYTHON", raising=False)
    gefragt = _ohne_mcp(monkeypatch)
    aufrufe, gebucht = [], []
    monkeypatch.setattr(shim, "run_claude", lambda **kw: aufrufe.append(kw) or {"result": "x"})
    monkeypatch.setattr(shim, "budget_buchen", lambda *a: gebucht.append(a))
    with pytest.raises(shim.ShimError):
        shim.chat_runde({"marketing_chat": _chat()})
    assert gefragt == ["mcp"]
    h = _HandlerAttrappe()
    h._antworten(_chat_body(), _chat_body()["messages"], "claude-code", None, time.monotonic())
    assert [s for s, _ in h.gesendet] == [502] and h.gesendet[0][1]["error"]["type"] == "shim_error"
    assert aufrufe == [] and gebucht == []
    # ungueltige Felder bleiben 400 (vor der Pruefung des Pakets)
    with pytest.raises(shim.ShimEingabeFehler):
        shim.chat_runde({"marketing_chat": _chat(firma="Alpha")})
    # Anfragen ohne das Feld fragen nicht nach mcp
    gefragt.clear()
    assert shim.chat_runde({"messages": []}) is None and gefragt == []


def test_chat_mit_eigenem_mcp_python_prueft_das_paket_nicht(monkeypatch):
    monkeypatch.setenv("MARKETING_CHAT_MCP_PYTHON", r"C:\erfunden\python.exe")
    gefragt = _ohne_mcp(monkeypatch)
    assert shim.chat_runde({"marketing_chat": _chat()})["firma"] == "alpha"
    assert gefragt == []


def test_chat_modul_nicht_ladbar_ist_sauberer_fehler(monkeypatch):
    monkeypatch.setattr(shim, "_CHAT_CACHE", {})

    def kaputt(name, *a, **kw):
        raise ImportError("erfunden: Modul fehlt")
    monkeypatch.setattr(shim.importlib, "import_module", kaputt)
    aufrufe = []

    def run_claude(**kw):
        aufrufe.append(kw.get("chat"))
        return {"result": "eins zwei drei"}
    monkeypatch.setattr(shim, "run_claude", run_claude)
    monkeypatch.setattr(shim, "budget_buchen", lambda *a: None)
    with pytest.raises(shim.ShimError):
        shim.chat_runde({"marketing_chat": _chat()})
    # Chat-Runde: nur diese Anfrage scheitert, ohne die CLI zu starten
    h = _HandlerAttrappe()
    h._antworten(_chat_body(), _chat_body()["messages"], "claude-code", None, time.monotonic())
    assert [s for s, _ in h.gesendet] == [502] and aufrufe == []
    assert h.gesendet[0][1]["error"]["type"] == "shim_error"
    # Anfragen ohne das Feld laufen wie bisher
    h = _HandlerAttrappe()
    body = {"messages": [{"role": "user", "content": "hi"}]}
    h._antworten(body, body["messages"], "claude-code", None, time.monotonic())
    assert [s for s, _ in h.gesendet] == [200] and aufrufe == [None]


# --- Chat-Runde ohne gestarteten Werkzeug-Server (23.12.2026: "fertig", obwohl nichts eingetragen war) -----------


@pytest.fixture()
def chat_cli(tmp_path, monkeypatch):
    """Falsche CLI fuer Chat-Runden. laeufe(): wie oft sie startete, modell(): welche Laeufe zu Ende dachten."""
    zaehler, modell = tmp_path / "laeufe.txt", tmp_path / "modell.txt"
    monkeypatch.setenv("CLAUDE_CODE_CLI", _cli_huelle(tmp_path))
    monkeypatch.setenv("FALSCH_ZAEHLER", str(zaehler))
    monkeypatch.setenv("FALSCH_MODELL", str(modell))

    def zeilen(datei):
        return datei.read_text(encoding="utf-8").split() if datei.exists() else []

    class Cli:
        laeufe = staticmethod(lambda: len(zeilen(zaehler)))
        modell = staticmethod(lambda: zeilen(modell))
        staende = staticmethod(lambda s: monkeypatch.setenv("FALSCH_MKCHAT", s))
        modus = staticmethod(lambda m: monkeypatch.setenv("FALSCH_MODUS", m))
    return Cli


def _chat_lauf(timeout=60):
    return shim.run_claude(system_prompt="s", transcript="t", model=None, timeout=timeout,
                           chat=shim.chat_runde({"marketing_chat": _chat()}))


def test_chat_runde_mit_werkzeugen_laeuft_einmal(chat_cli):
    antwort = shim.to_completion(_chat_lauf(), "m")
    assert antwort["choices"][0]["message"]["content"] == "Grüße: eins zwei drei"
    assert antwort["usage"]["completion_tokens"] == 3
    assert chat_cli.laeufe() == 1


@pytest.mark.parametrize("stand", ["pending", "failed", "leer"])
def test_chat_runde_ohne_werkzeuge_wird_einmal_wiederholt(chat_cli, stand):
    chat_cli.staende(stand + ",connected")
    assert _chat_lauf()["result"] == "Grüße: eins zwei drei"
    assert chat_cli.laeufe() == 2
    # der erste Lauf endet, bevor das Modell antwortet: kein verschenkter Aufruf und keine Antwort ohne Werkzeuge
    assert chat_cli.modell() == ["connected"]


def test_chat_runde_zweimal_ohne_werkzeuge_ist_ein_fehler(chat_cli):
    chat_cli.staende("pending")
    with pytest.raises(shim.WerkzeugeFehlen):
        _chat_lauf()
    assert chat_cli.laeufe() == 2 and chat_cli.modell() == []


def test_chat_runde_ohne_startmeldung_ist_ein_fehler_ohne_neuversuch(chat_cli):
    """Das Modell kann dann schon etwas eingetragen haben: nicht wiederholen und nicht "nichts eingetragen" sagen."""
    chat_cli.staende("ohne")
    with pytest.raises(shim.ShimError) as f:
        _chat_lauf()
    assert not isinstance(f.value, shim.WerkzeugeFehlen) and chat_cli.laeufe() == 1


def test_chat_runde_cli_fehler_wird_nicht_wiederholt(chat_cli):
    chat_cli.modus("exit")
    with pytest.raises(shim.ShimError, match="exited 3: kaputt") as f:
        _chat_lauf()
    assert not isinstance(f.value, shim.WerkzeugeFehlen) and chat_cli.laeufe() == 1


def test_chat_runde_gemeldeter_fehler_bleibt_ein_fehler(chat_cli):
    chat_cli.modus("angemeldet_nicht")
    with pytest.raises(shim.ShimError, match="Not logged in"):
        _chat_lauf()
    assert chat_cli.laeufe() == 1


def test_chat_runde_zeitlimit_beendet_den_lauf(chat_cli):
    chat_cli.modus("haengen_mit_kind")
    start = time.monotonic()
    with pytest.raises(shim.ShimError, match="timed out"):
        _chat_lauf(timeout=4)
    assert time.monotonic() - start < 25


def _fristen(monkeypatch, timeout: float) -> list[float]:
    """Zeitlimit je Versuch, wenn der erste 100 s braucht und beide ohne Werkzeuge enden."""
    uhr, fristen = [1000.0], []

    def versuch(argv, eingabe, *, timeout, **kw):
        fristen.append(timeout)
        uhr[0] += 100
        raise shim.WerkzeugeFehlen("x")
    monkeypatch.setattr(shim, "_chat_versuch", versuch)
    monkeypatch.setattr(shim.time, "monotonic", lambda: uhr[0])
    with pytest.raises(shim.WerkzeugeFehlen):
        shim._chat_laufen([], "", server="mkchat", timeout=timeout, cwd=".", env={})
    return fristen


def test_chat_runde_zeitlimit_gilt_fuer_beide_versuche_zusammen(monkeypatch):
    assert _fristen(monkeypatch, 200) == [200, 100]


def test_chat_runde_endet_vor_dem_arbeiter(monkeypatch):
    """Der Arbeiter gibt nach 300 s auf; die Tuer (Vorgabe 600 s) soll dann nicht weiterarbeiten."""
    from spaces.marketing.workers import chat_worker
    assert _fristen(monkeypatch, 600) == [290, 190] and 290 < chat_worker.LLM_ZEITLIMIT_S


def test_chat_runde_zweite_startmeldung_wiederholt_nichts(chat_cli):
    """Nach der ersten guten Startmeldung kann schon etwas eingetragen sein: dann nie ein zweiter Lauf."""
    chat_cli.modus("zweite_startmeldung")
    assert _chat_lauf()["result"] == "Grüße: eins zwei drei"
    assert chat_cli.laeufe() == 1


def test_chat_runde_langsames_beenden_verdeckt_den_grund_nicht(chat_cli, monkeypatch):
    """Unter Last kann auch das Beenden zu lange dauern; Neuversuch und ehrliche Meldung muessen trotzdem kommen."""
    def zu_langsam(pid):
        raise subprocess.TimeoutExpired("taskkill", 30)
    monkeypatch.setattr(shim, "_baum_beenden", zu_langsam)
    chat_cli.staende("pending")
    with pytest.raises(shim.WerkzeugeFehlen):
        _chat_lauf()
    assert chat_cli.laeufe() == 2


def test_chat_runde_ohne_werkzeuge_meldet_die_tuer_erkennbar(server, monkeypatch):
    monkeypatch.setenv("FALSCH_MKCHAT", "pending")
    resp = _post_body(server(), _chat_body())
    assert resp.status == 502
    assert json.loads(resp.read())["error"]["type"] == "werkzeuge_fehlen"


def test_chat_runde_laesst_dem_werkzeug_server_90_sekunden(tmp_path, monkeypatch):
    """Vorgabe der CLI sind 30 s, unter Last zu wenig. Zwei Versuche muessen in die 300 s des Arbeiters passen."""
    _volle_umgebung(tmp_path, monkeypatch)
    monkeypatch.delenv("MCP_TIMEOUT", raising=False)

    def frist(**kw):
        _, datei, umgebung = shim._build_command(system_prompt="", model=None, response_format=None,
                                                 streaming=False, **kw)
        return umgebung.get("MCP_TIMEOUT")
    assert frist(chat=shim.chat_runde({"marketing_chat": _chat()})) == "90000"
    assert frist() is None


@pytest.mark.skipif(os.name != "nt", reason="Prioritaetsklassen gibt es nur unter Windows")
def test_chat_runde_laeuft_mit_normaler_prioritaet(chat_cli, tmp_path, monkeypatch):
    """Die Aufgabenplanung startet die Tuer mit gesenkter Prioritaet und jedes Kind erbt sie; unter Last startete der
    Werkzeug-Server deshalb zu spaet. Nur die Chat-Runde wird angehoben, alle anderen Laeufe erben wie bisher."""
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    ich = ctypes.c_void_p(k32.GetCurrentProcess())
    datei = tmp_path / "prioritaet.txt"
    monkeypatch.setenv("FALSCH_PRIORITAET", str(datei))
    vorher = k32.GetPriorityClass(ich)
    assert k32.SetPriorityClass(ich, subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    try:
        _chat_lauf()
        chat = int(datei.read_text(encoding="utf-8"))
        shim.run_claude(system_prompt="s", transcript="t", model=None, timeout=60)
        andere = int(datei.read_text(encoding="utf-8"))
    finally:
        k32.SetPriorityClass(ich, vorher)
    assert (chat, andere) == (subprocess.NORMAL_PRIORITY_CLASS, subprocess.BELOW_NORMAL_PRIORITY_CLASS)


def test_chat_runde_nachricht_liegt_beim_start_bereit(chat_cli, protokoll):
    """Die CLI gibt nach 3 s ohne Eingabe auf. Sie laeuft normal, die Tuer mit gesenkter Prioritaet: ueber eine Pipe
    kam die Nachricht unter Last zu spaet (gemessen 23.12.2026). Als Datei ist sie vor dem Start vollstaendig da."""
    shim.run_claude(system_prompt="s", transcript="Grüße\nzweite Zeile", model=None, timeout=60,
                    chat=shim.chat_runde({"marketing_chat": _chat()}))
    p = _geladen(protokoll)
    assert p["stdin_datei"] is True and p["stdin"].endswith("\nzweite Zeile")


@pytest.mark.parametrize("bilder", [False, True], ids=["ohne-bilder", "mit-bildern"])
def test_ohne_werkzeuge_kein_server_gleich_was_die_umgebung_sagt(tmp_path, monkeypatch, bilder):
    """Pruefung der Vorbild-Uebernahme, Fund 9a: mit marketing_ohne_werkzeuge bekommt die CLI keinen Server, auch
    wenn CAPTAIN_ARTIFACT_ROOT und SHIM_EXTRA_MCP_CONFIG gesetzt sind, und keine Konto-Konnektoren."""
    _volle_umgebung(tmp_path, monkeypatch)
    monkeypatch.setenv("ENABLE_CLAUDEAI_MCP_SERVERS", "true")
    kw = {"bilder_ordner": str(tmp_path)} if bilder else {}
    argv, datei, umgebung = shim._build_command(system_prompt="S", model=None, response_format=None,
                                                streaming=False, ohne_werkzeuge=True, **kw)
    if datei:
        os.unlink(datei)
    assert json.loads(argv[argv.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert "--strict-mcp-config" in argv
    assert not any("mcp__" in a for a in argv)
    assert umgebung["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"


def test_ohne_flag_bleibt_captain(tmp_path, monkeypatch):
    """Nur das eine Verhalten aendert sich: ohne marketing_ohne_werkzeuge bleibt Captain wie bisher."""
    _volle_umgebung(tmp_path, monkeypatch)
    monkeypatch.delenv("SHIM_EXTRA_MCP_CONFIG")
    monkeypatch.delenv("ENABLE_CLAUDEAI_MCP_SERVERS", raising=False)
    argv, datei, umgebung = shim._build_command(system_prompt="S", model=None, response_format=None,
                                                streaming=False)
    if datei:
        os.unlink(datei)
    assert "captain" in json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
    assert "ENABLE_CLAUDEAI_MCP_SERVERS" not in umgebung

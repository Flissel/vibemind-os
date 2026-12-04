"""space_mcp: Anfragen bauen und Antworten pruefen - ohne Netz und ohne Node."""

from __future__ import annotations

import json
from typing import Any, Dict, List, NamedTuple

from spaces.coding import space_form, space_mcp

VERTRAG = {"id": "notizen", "description": "Notizen", "prefixes": ["custom.notizen."],
           "capabilities": [
               {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen"},
               {"name": "custom.notizen.zeigen", "writes": False, "methode": "GET", "pfad": "/api/notizen/{id}",
                "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]},
               {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
                "parameter": [{"name": "text", "typ": "string", "pflicht": True}]},
               {"name": "custom.notizen.zaehlen", "writes": False, "methode": "GET", "pfad": "/api/zahl"}]}
W = space_form.werkzeuge(VERTRAG)


class A(NamedTuple):
    """Eine Antwort nach Eigenschaften, wie space_mcp sie liest."""
    status: int
    art: str
    koerper: bytes = b""


def _ok(wert: Dict[str, Any], status: int = 200, art: str = "application/json") -> A:
    return A(status, art, json.dumps(wert).encode("utf-8"))


def _liste(namen: List[str] = ("liste", "zeigen", "anlegen", "zaehlen")) -> A:
    pflicht = {"zeigen": ["id"], "anlegen": ["text"]}
    return _ok({"jsonrpc": "2.0", "id": 2, "result": {"tools": [
        {"name": n, "description": "x", "inputSchema": {"type": "object", "properties": {}, "required": pflicht.get(n, [])}}
        for n in namen]}})


def _gut() -> List[A]:
    aufruf = _ok({"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": "[]"}], "isError": False}})
    aufruf2 = _ok({"jsonrpc": "2.0", "id": 4, "result": {"content": [{"type": "text", "text": "[]"}], "isError": False}})
    return [_ok({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "x", "capabilities": {"tools": {}}}}),
            A(202, ""), _liste(), aufruf, aufruf2]


def test_anfragen_reihenfolge_und_nur_lesende_ohne_pflicht() -> None:
    k = space_mcp.anfragen(W)
    assert [x["method"] for x in k] == ["initialize", "notifications/initialized", "tools/list", "tools/call",
                                        "tools/call"]
    assert "id" not in k[1] and k[1]["jsonrpc"] == "2.0"   # eine Benachrichtigung hat keine id
    assert [x["params"]["name"] for x in k[3:]] == ["liste", "zaehlen"]
    assert all(x["params"]["arguments"] == {} and x["jsonrpc"] == "2.0" for x in k[3:])
    assert [x["id"] for x in k if "id" in x] == [1, 2, 3, 4]


def test_antworten_pruefen_gruen() -> None:
    assert space_mcp.antworten_pruefen(W, _gut()) == []


def test_antworten_pruefen_fehlendes_und_fremdes_werkzeug() -> None:
    a = _gut()
    a[2] = _liste(["liste", "zeigen", "anlegen", "fremd"])
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 2
    assert any("zaehlen" in g and "nicht" in g for g in gruende) and any("fremd" in g and "zusätzlich" in g for g in gruende)


def test_antworten_pruefen_required_muss_pflicht_gleichen() -> None:
    a = _gut()
    a[2] = _ok({"jsonrpc": "2.0", "id": 2, "result": {"tools": [
        {"name": n, "inputSchema": {"type": "object", "properties": {}, "required": []}}
        for n in ("liste", "zeigen", "anlegen", "zaehlen")]}})
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 2 and all("required" in g for g in gruende)


def test_antworten_pruefen_zu_gross() -> None:
    a = _gut()
    a[3] = A(200, "application/json", b" " * (65 * 1024))
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 1 and "64 KB" in gruende[0] and "liste" in gruende[0]


def test_antworten_pruefen_iserror_und_rpc_fehler() -> None:
    a = _gut()
    a[3] = _ok({"jsonrpc": "2.0", "id": 3, "result": {"content": [], "isError": True}})
    a[4] = _ok({"jsonrpc": "2.0", "id": 4, "error": {"code": -32601, "message": "unbekannt"}})
    gruende = space_mcp.antworten_pruefen(W, a)
    assert any("isError" in g and "liste" in g for g in gruende)
    assert any("JSON-RPC-Fehler" in g and "zaehlen" in g for g in gruende)


def test_antworten_pruefen_status_und_art() -> None:
    a = _gut()
    a[0] = A(500, "application/json")
    a[4] = _ok({"jsonrpc": "2.0", "id": 4, "result": {"isError": False}}, art="text/plain")
    gruende = space_mcp.antworten_pruefen(W, a)
    assert any("initialize" in g and "500" in g for g in gruende)
    assert any("zaehlen" in g and "application/json" in g for g in gruende)


def test_antworten_pruefen_zeitgrenze() -> None:
    a = _gut()
    a[3] = A(0, "")
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 1 and "20 s" in gruende[0] and "liste" in gruende[0]


def test_antworten_pruefen_zu_wenige_antworten() -> None:
    assert space_mcp.antworten_pruefen(W, _gut()[:3]) == ["MCP: 2 Antwort(en) fehlen"]


def test_antworten_pruefen_zu_tief_verschachtelt_wirft_nicht() -> None:
    a = _gut()
    a[3] = A(200, "application/json", b"[" * 60000)
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 1 and "zu tief verschachtelt" in gruende[0]


def test_antworten_pruefen_kaputtes_required_wirft_nicht() -> None:
    a = _gut()
    a[2] = _ok({"jsonrpc": "2.0", "id": 2, "result": {"tools": [
        {"name": "liste", "inputSchema": {"required": [1, "a"]}},
        {"name": "zeigen", "inputSchema": {"required": [{"x": 1}]}},
        {"name": "anlegen", "inputSchema": {"required": ["text"]}},
        {"name": "zaehlen", "inputSchema": {"required": ["b", "a"]}}]}})
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 3 and sum("kein Text" in g for g in gruende) == 2 and any("zaehlen" in g for g in gruende)


def test_antworten_pruefen_umschlag_jsonrpc_und_id() -> None:
    a = _gut()
    a[3] = _ok({"jsonrpc": "1.0", "id": 3, "result": {"isError": False}})
    a[4] = _ok({"jsonrpc": "2.0", "id": 99, "result": {"isError": False}})
    gruende = space_mcp.antworten_pruefen(W, a)
    assert len(gruende) == 2 and all("Umschlag" in g for g in gruende)


def test_anfragen_hoechstens_so_viele_aufrufe_wie_capabilities() -> None:
    viele = [{"name": f"w{i}", "schreibt": False, "parameter": []} for i in range(80)]
    k = space_mcp.anfragen(viele)
    assert len(k) - 3 == space_form._MAX_CAPABILITIES



def test_initialized_202_204_oder_200_json_ist_gut() -> None:
    for antwort in (A(202, ""), A(204, ""), _ok({}), A(200, "application/json")):
        a = _gut()
        a[1] = antwort
        assert space_mcp.antworten_pruefen(W, a) == [], antwort


def test_initialized_anderer_status_ist_ein_grund() -> None:
    for antwort, teil in ((A(500, "application/json"), "500"), (A(200, "text/html"), "text/html"),
                          (A(404, ""), "404"), (A(0, ""), "keine Antwort")):
        a = _gut()
        a[1] = antwort
        gruende = space_mcp.antworten_pruefen(W, a)
        assert len(gruende) == 1 and "notifications/initialized" in gruende[0] and teil in gruende[0], gruende

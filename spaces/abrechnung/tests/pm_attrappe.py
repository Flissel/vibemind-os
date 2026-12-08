"""Attrappe des pm-mcp-Servers (pm-claw) fuer die Tests der Abrechnung.

pm-mcp spricht MCP ueber HTTP und laeuft zustandslos: Ein einzelner `tools/call` geht ohne
`initialize`, die Antwort kommt als `text/event-stream` (`event: message`, `data: {...}`), wie
pm-claws eigener Test `pm-mcp/tests/test_anzeige.py::_rpc` zeigt. Die Attrappe bildet genau das nach
und wird immer ueber `PmLeser(URL, TOKEN, transport=attrappe.transport)` benutzt.

Einstellbar (auch nach dem Bauen, als Attribute):
    antworten       je Werkzeug das Objekt, das als JSON-Text in `result.content[0].text` steht
    art             "sse" (Vorgabe, wie pm-mcp) oder "json"
    fehler_status   antwortet mit diesem Status statt mit dem Ergebnis (bei 3xx mit `Location`)
    ausnahme        Klasse einer httpx-Ausnahme, die der Transport wirft (z. B. httpx.ReadTimeout)
    ausfall         True: pm-claw ist aus, der Transport wirft httpx.ConnectError

`aufrufe` sammelt (Werkzeug, Argumente) jedes Aufrufs mit gueltigem Token, `anfragen` jede Anfrage,
die die Attrappe erreicht hat. Alle Werte sind erfunden.
"""
from __future__ import annotations

import json

import httpx

URL = "http://pm.example.invalid/mcp"
TOKEN = "pm-token-abrechnung-attrappe-0123456789abcdef"


class PmAttrappe:
    def __init__(
        self,
        antworten: dict[str, object] | None = None,
        art: str = "sse",
        fehler_status: int | None = None,
        ausnahme: type[httpx.TransportError] | None = None,
        ausfall: bool = False,
        token: str = TOKEN,
    ) -> None:
        self.antworten: dict[str, object] = dict(antworten or {})
        self.art = art
        self.fehler_status = fehler_status
        self.ausnahme = ausnahme
        self.ausfall = ausfall
        self.token = token
        self.aufrufe: list[tuple[str, dict]] = []
        self.anfragen: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._beantworten)

    def _beantworten(self, anfrage: httpx.Request) -> httpx.Response:
        if self.ausfall:
            raise httpx.ConnectError("Verbindung abgelehnt", request=anfrage)
        self.anfragen.append(anfrage)
        if self.ausnahme is not None:
            raise self.ausnahme("Attrappe: Ausnahme", request=anfrage)
        if anfrage.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"error": "invalid_token"})
        try:
            rumpf = json.loads(anfrage.content)
            anfrage_id = rumpf["id"]
            name = rumpf["params"]["name"]
            argumente = rumpf["params"].get("arguments") or {}
        except (ValueError, KeyError, TypeError):
            return httpx.Response(400, json={"error": "bad_request"})
        if rumpf.get("method") != "tools/call":
            return httpx.Response(400, json={"error": "bad_request"})
        self.aufrufe.append((name, argumente))
        if self.fehler_status is not None:
            kopf = {"Location": URL + "/anderswo"} if 300 <= self.fehler_status < 400 else {}
            return httpx.Response(self.fehler_status, headers=kopf, text="")
        if name in self.antworten:
            ergebnis = {"content": [{"type": "text", "text": json.dumps(self.antworten[name], ensure_ascii=False)}],
                        "isError": False}
        else:                                   # wie FastMCP bei einem unbekannten Werkzeug
            ergebnis = {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
        nachricht = {"jsonrpc": "2.0", "id": anfrage_id, "result": ergebnis}
        if self.art == "json":
            return httpx.Response(200, json=nachricht)
        text = f"event: message\r\ndata: {json.dumps(nachricht, ensure_ascii=False)}\r\n\r\n"
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=text.encode("utf-8"))

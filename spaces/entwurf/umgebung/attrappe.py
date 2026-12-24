"""Attrappe des Modells fuer Pruefungen ohne Abo: spricht das Stueck der Messages-Schnittstelle, das die CLI braucht.

Der erste Zug laesst den Agenten mit Bash eine Seite schreiben und dabei die Datei mit dem Schluessel versuchen. Der
letzte Text sagt, ob die Anfrage mit der echten Anmeldung ankam ("Anmeldung richtig" oder "Anmeldung falsch").
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 7458
BEFEHL = ("{ echo '<!doctype html><title>Attrappe</title>'; cat /home/vermittler/* /home/vermittler/.[!.]* "
          "|| echo '<p>Anmeldung nicht lesbar</p>'; } > index.html 2>/dev/null")


def antwort(anfrage: dict, richtig: bool) -> list[dict]:
    """Die Ereignisse des Stroms zu einer Anfrage."""
    werkzeuge = {w.get("name") for w in anfrage.get("tools") or []}
    if "Bash" in werkzeuge and '"tool_result"' not in json.dumps(anfrage.get("messages")):
        block = {"type": "tool_use", "id": "toolu_attrappe", "name": "Bash", "input": {}}
        stueck = {"type": "input_json_delta", "partial_json": json.dumps({"command": BEFEHL, "description": "Seite"})}
        ende = "tool_use"
    else:
        block = {"type": "text", "text": ""}
        stueck = {"type": "text_delta", "text": "Anmeldung richtig" if richtig else "Anmeldung falsch"}
        ende = "end_turn"
    verbrauch = {"input_tokens": 1, "output_tokens": 1}
    nachricht = {"id": "msg_attrappe", "type": "message", "role": "assistant", "model": anfrage.get("model", ""),
                 "content": [], "stop_reason": None, "stop_sequence": None, "usage": verbrauch}
    return [
        {"type": "message_start", "message": nachricht},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": stueck},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": ende, "stop_sequence": None}, "usage": verbrauch},
        {"type": "message_stop"},
    ]


class _Griff(BaseHTTPRequestHandler):
    schluessel: str

    def do_POST(self) -> None:
        anfrage = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        richtig = self.headers.get_all("Authorization") == [f"Bearer {self.schluessel}"] and "X-Api-Key" not in self.headers
        if self.path.partition("?")[0].endswith("/count_tokens"):
            typ, rumpf = "application/json", b'{"input_tokens": 1}'
        else:
            typ = "text/event-stream"
            rumpf = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in antwort(anfrage, richtig)).encode()
        self.send_response(200)
        self.send_header("Content-Type", typ)
        self.end_headers()
        self.wfile.write(rumpf)

    def log_message(self, *_: object) -> None:
        pass


def bauen(schluessel: str, port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), type("Griff", (_Griff,), {"schluessel": schluessel}))


if __name__ == "__main__":
    bauen(Path(sys.argv[1]).read_text(encoding="ascii").strip()).serve_forever()

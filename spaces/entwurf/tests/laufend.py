"""Ein gestarteter Server fuer die Tests von Steuerung und Auslieferung."""
from __future__ import annotations

import http.client
import json
import re
import socket
import threading

from spaces.entwurf import netz

SCHLUESSEL = "probe-schluessel-stadtfest"


class Laufend:
    """Ein gestarteter Server; `anfrage` nimmt http.client, `roh` schickt Bytes, wie sie sind."""

    def __init__(self, server: netz.Server) -> None:
        self.server = server
        self.port = server.server_port
        self._faden = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        self._faden.start()

    def schliessen(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._faden.join()

    def anfrage(self, methode, weg, koerper=None, *, ohne=(), **koepfe):
        """Status, Koepfe und Koerper. `ohne` laesst Koepfe weg, Unterstriche in Namen werden zu Strichen."""
        alle = {"X-Entwurf-Key": SCHLUESSEL}
        if koerper is not None:
            if not isinstance(koerper, bytes):
                koerper = json.dumps(koerper).encode()
            alle |= {"Content-Type": "application/json", "Content-Length": str(len(koerper))}
        alle |= {name.replace("_", "-"): wert for name, wert in koepfe.items()}
        verbindung = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            verbindung.putrequest(methode, weg, skip_host="Host" in alle or "Host" in ohne, skip_accept_encoding=True)
            for name, wert in alle.items():
                if name not in ohne:
                    verbindung.putheader(name, wert)
            verbindung.endheaders(koerper)
            antwort = verbindung.getresponse()
            return antwort.status, antwort.headers, antwort.read()
        finally:
            verbindung.close()

    def json(self, methode, weg, koerper=None, **rest):
        status, _, inhalt = self.anfrage(methode, weg, koerper, **rest)
        return status, json.loads(inhalt)

    def roh(self, daten: bytes, *, senden_beenden=False) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as verbindung:
            verbindung.sendall(daten)
            if senden_beenden:
                verbindung.shutdown(socket.SHUT_WR)
            antwort = b""
            while stueck := verbindung.recv(65536):
                antwort += stueck
        return antwort

    def kopf(self, zeile="POST /auftraege HTTP/1.1", *weitere) -> bytes:
        zeilen = [zeile, f"Host: 127.0.0.1:{self.port}", f"X-Entwurf-Key: {SCHLUESSEL}",
                  "Content-Type: application/json", *weitere]
        return "\r\n".join(zeilen).encode() + b"\r\n\r\n"


def status_von(antwort: bytes) -> int:
    treffer = re.match(rb"HTTP/1\.[01] ([0-9]{3}) ", antwort)
    assert treffer, antwort[:80]
    return int(treffer[1])

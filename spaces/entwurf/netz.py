"""HTTP-Grundlage fuer Steuerung und Auslieferung: nur 127.0.0.1, ein Client je Verbindung, keine Echos.

Jede Seite im Browser des Betreibers kann Anfragen hierher schicken. Fehlerantworten nennen deshalb
nie etwas aus der Anfrage, und ins Log kommt hoechstens die Klasse eines Fehlers.
"""
from __future__ import annotations

import json
import logging
import socket
import sys
import time
from collections.abc import Callable, Mapping
from http.client import HTTPMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

LOG = logging.getLogger(__name__)

HOST = "127.0.0.1"

_NACHLAUF_S = 2.0
_UNERWARTET = "Unerwarteter Fehler im Entwurfsdienst"

# Fehler, die BaseHTTPRequestHandler selbst meldet, bevor `bearbeiten` an der Reihe ist
_SAETZE = {
    414: "Die Adresse ist zu lang",
    431: "Die Kopfzeilen sind zu groß",
    505: "Diese HTTP-Version wird nicht unterstützt",
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self) -> None:
        # Nur Windows kennt das: Kein anderes Programm soll sich 127.0.0.1:<port> mit dem Dienst teilen.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)  # HTTPServer fragte hier noch das DNS nach dem eigenen Namen
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: object, client_address: object) -> None:
        fehler = sys.exc_info()[0]
        if fehler is not None and not issubclass(fehler, ConnectionError):  # der Client ist nur weggegangen
            LOG.error("Anfrage gescheitert: %s", fehler.__name__)


class _Koepfe(HTTPMessage):
    def get_content_type(self) -> str:
        # Der Mailparser zerlegte sonst je nach Content-Type auch, was auf die Koepfe folgt. So liessen
        # sich Koepfe verstecken, und kaputte Parameter braechen das Lesen ab.
        return "text/plain"


class Anfrage(BaseHTTPRequestHandler):
    """Eine Anfrage je Verbindung. Unterklassen schreiben `bearbeiten` und antworten mit `antworten` oder `fehler`."""

    timeout = 30
    MessageClass = _Koepfe

    # Diese Koepfe stehen auf jeder Antwort, auch auf den Fehlern der Basisklasse.
    koepfe: Mapping[str, str] = {}

    _gesendet = False

    def bearbeiten(self) -> None:
        raise NotImplementedError

    def host_ok(self) -> bool:
        """Falsch auch bei fehlendem oder doppeltem Host. Das haelt Seiten ab, deren Name auf 127.0.0.1 zeigt."""
        port = self.server.server_port
        return self.kopf("Host") in (f"{HOST}:{port}", f"localhost:{port}")

    def kopf(self, name: str) -> str | None:
        """Wert eines Kopfes, der genau einmal vorkommt, sonst None."""
        werte = self.headers.get_all(name, [])
        return werte[0] if len(werte) == 1 else None

    def antworten(self, status: int, inhalt: bytes, typ: str, koepfe: Mapping[str, str] | None = None) -> None:
        self._headers_buffer = []  # Reste einer Antwort, die beim Zusammenstellen gescheitert ist
        self.send_response(status)
        for name, wert in {"Content-Type": typ, "Content-Length": str(len(inhalt)), **(koepfe or {})}.items():
            self.send_header(name, wert)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(inhalt)

    def fehler(self, status: int, satz: str, koepfe: Mapping[str, str] | None = None) -> None:
        self.antworten(status, json.dumps({"fehler": satz}).encode(), "application/json", koepfe)

    def _ausfuehren(self) -> None:
        try:
            self.bearbeiten()
        except (ConnectionError, TimeoutError):  # der Client ist weg oder nimmt nichts mehr ab
            raise
        except Exception as fehler:
            self._unerwartet(fehler)

    def _unerwartet(self, fehler: Exception) -> None:
        LOG.error("Unerwarteter Fehler bei einer Anfrage: %s", type(fehler).__name__)
        if not self._gesendet:
            self.fehler(500, _UNERWARTET)

    def __getattr__(self, name: str) -> Callable[[], None]:
        # Jede Methode, auch eine erfundene, geht durch `bearbeiten` und damit durch dieselbe Pruefung.
        if name.startswith("do_"):
            return self._ausfuehren
        raise AttributeError(name)

    def parse_request(self) -> bool:
        try:
            if not super().parse_request():
                return False
        except (ConnectionError, TimeoutError):
            raise
        except Exception as fehler:
            self._unerwartet(fehler)
            return False
        # An einer unlesbaren Zeile hoert der Parser auf. Was danach kommt, etwa Origin, fehlte sonst still.
        if self.headers.get_payload():
            self.send_error(400)
            return False
        return True

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.fehler(code, _SAETZE.get(code, "Die Anfrage ist nicht lesbar"))  # `message` wiederholt die Anfrage

    def send_response(self, code: int, message: str | None = None) -> None:
        self.request_version = self.protocol_version  # bei "HTTP/0.9" fehlten sonst alle Koepfe
        super().send_response(code, message)

    def end_headers(self) -> None:
        for name, wert in self.koepfe.items():
            self.send_header(name, wert)
        self.send_header("Connection", "close")
        self._gesendet = True
        super().end_headers()

    def version_string(self) -> str:
        return "entwurf"

    def log_message(self, *_: object) -> None:
        pass

    def finish(self) -> None:
        super().finish()
        # Schliesst der Server, solange noch Ungelesenes ansteht, verwirft Windows auch die Antwort.
        # Also erst das eigene Ende melden und den Rest kurz wegwerfen.
        ende = time.monotonic() + _NACHLAUF_S
        try:
            self.connection.shutdown(socket.SHUT_WR)
            while (rest := ende - time.monotonic()) > 0:
                self.connection.settimeout(rest)
                if not self.connection.recv(65536):
                    break
        except OSError:
            pass

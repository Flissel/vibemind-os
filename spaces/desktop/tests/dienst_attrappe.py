"""Attrappe des Dienstes zum Erkennen auf 127.0.0.1 und ein Wächter, der jede andere Verbindung scheitern lässt.

Kein ``test_``-Präfix: Hier steht kein Test, nur Werkzeug für die Tests des Dienst-Erkenners. Die Attrappe merkt sich
Köpfe und Körper jeder Anfrage. Modi:

- ``ok``: 200 mit JSON in der Form des Dienstes (``antwort`` ersetzt den Inhalt)
- ``status``: der Status aus ``status``, mit einem Fehlertext im Körper, der nie im Log stehen darf
- ``langsam``: antwortet erst nach ``langsam_s``, länger als jede Frist im Test
- ``kaputt``: 200, aber kein JSON
- ``gross``: 200 mit mehr als 1 MiB
- ``umleitung``: 302 auf einen anderen Pfad derselben Attrappe; ``umgeleitet`` zählt, wie oft er gerufen wurde
"""
from __future__ import annotations

import json
import socket
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator

import pytest

PFAD = "/v1/sprache-zu-text"
ZIEL = "/anderswo"
FEHLERTEXT = "Geheimer Fehlertext der Attrappe"
ERLAUBT = ("127.0.0.1", "::1")

ANTWORT: dict[str, Any] = {
    "text": "Öffne den Rechner.", "language_code": "deu", "language_probability": 0.98,
    "words": [
        {"text": "Öffne", "type": "word", "logprob": -0.1, "start": 0.0, "end": 0.4},
        {"text": " ", "type": "spacing", "logprob": 0.0, "start": 0.4, "end": 0.45},
        {"text": "den", "type": "word", "logprob": -0.2, "start": 0.45, "end": 0.6},
        {"text": " ", "type": "spacing", "logprob": 0.0, "start": 0.6, "end": 0.65},
        {"text": "Rechner.", "type": "word", "logprob": -0.3, "start": 0.65, "end": 1.1},
    ],
}


@dataclass
class Anfrage:
    methode: str
    pfad: str
    koepfe: dict[str, str]      # Namen klein geschrieben
    koerper: bytes


class Attrappe:
    def __init__(self, modus: str = "ok", *, status: int = 401, antwort: Any = None, langsam_s: float = 5.0) -> None:
        self.modus, self.status, self.langsam_s = modus, status, langsam_s
        self.antwort = ANTWORT if antwort is None else antwort
        self.anfragen: list[Anfrage] = []
        self.umgeleitet = 0
        self._ende = threading.Event()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self._server.handle_error = lambda *_: None      # ein Abbruch des Klienten ist hier gewollt
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}{PFAD}"
        # kurz nachsehen, ob Schluss ist: Sonst wartet jedes Ende eines Tests eine halbe Sekunde
        self._faden = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.02},
                                       name="dienst-attrappe", daemon=True)

    def __enter__(self) -> Attrappe:
        self._faden.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._ende.set()                # eine langsame Antwort wartet nicht weiter
        self._server.shutdown()
        self._server.server_close()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        attrappe = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:      # nichts auf stderr: capfd prüft dort
                pass

            def do_GET(self) -> None:
                self._beantworte("GET")

            def do_POST(self) -> None:
                self._beantworte("POST")

            def _beantworte(self, methode: str) -> None:
                laenge = int(self.headers.get("Content-Length") or 0)
                koerper = self.rfile.read(laenge) if laenge else b""
                attrappe.anfragen.append(Anfrage(methode, self.path, {k.lower(): w for k, w in self.headers.items()},
                                                 koerper))
                if self.path == ZIEL:
                    attrappe.umgeleitet += 1
                    self._json(200, attrappe.antwort)
                elif attrappe.modus == "ok":
                    self._json(200, attrappe.antwort)
                elif attrappe.modus == "status":
                    self._json(attrappe.status, {"detail": {"status": "fehler", "message": FEHLERTEXT}})
                elif attrappe.modus == "langsam":
                    if not attrappe._ende.wait(attrappe.langsam_s):
                        self._json(200, attrappe.antwort)
                elif attrappe.modus == "kaputt":
                    self._roh(200, f"<html>{FEHLERTEXT}</html>".encode(), "text/html")
                elif attrappe.modus == "gross":
                    self._roh(200, b'{"text": "' + b"a" * (1024 * 1024 + 10) + b'"}', "application/json")
                elif attrappe.modus == "umleitung":
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{attrappe.port}{ZIEL}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    raise AssertionError(f"unbekannter Modus {attrappe.modus}")

            def _json(self, status: int, daten: Any) -> None:
                self._roh(status, json.dumps(daten).encode("utf-8"), "application/json")

            def _roh(self, status: int, koerper: bytes, art: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(koerper)))
                self.end_headers()
                self.wfile.write(koerper)

        return Handler


@contextmanager
def gestartet(modus: str = "ok", **angaben: Any) -> Iterator[Attrappe]:
    with Attrappe(modus, **angaben) as attrappe:
        yield attrappe


def freier_port() -> int:
    """Ein Port auf 127.0.0.1, an dem gerade niemand lauscht."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def formular(art: str, koerper: bytes) -> dict[str, bytes]:
    """Felder eines ``multipart/form-data``-Körpers nach Namen. Eigener Leser, denn der Ton ist binär."""
    grenze = b"--" + art.split("boundary=", 1)[1].encode("ascii")
    teile = koerper.split(grenze)
    assert teile[0] == b"" and teile[-1] == b"--\r\n", "Anfang oder Ende des Formulars falsch"
    felder: dict[str, bytes] = {}
    for teil in teile[1:-1]:
        assert teil.startswith(b"\r\n") and teil.endswith(b"\r\n")
        kopf, inhalt = teil[2:-2].split(b"\r\n\r\n", 1)
        zeile = kopf.split(b"\r\n")[0].decode("ascii")
        assert zeile.startswith("Content-Disposition: form-data; name=\"")
        felder[zeile.split("name=\"", 1)[1].split("\"", 1)[0]] = inhalt
    return felder


def nur_dieser_rechner(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Für eine Autouse-Fixture. Eine Verbindung außer zu 127.0.0.1 oder ::1 scheitert, und der Test mit ihr: Auch
    wenn der Erkenner die Ausnahme fängt und auf den PC zurückfällt, steht sie hinterher noch in ``verboten``."""
    verboten: list[str] = []

    def pruefe(adresse: object) -> None:
        rechner = adresse[0] if isinstance(adresse, tuple) and adresse else adresse
        if rechner not in ERLAUBT:
            verboten.append("verboten")       # ohne die Adresse: Sie gehört in kein Testprotokoll
            raise AssertionError("Verbindung außerhalb dieses Rechners")

    echt_connect, echt_connect_ex = socket.socket.connect, socket.socket.connect_ex
    echt_create = socket.create_connection

    def connect(self: socket.socket, adresse: object) -> None:
        pruefe(adresse)
        echt_connect(self, adresse)

    def connect_ex(self: socket.socket, adresse: object) -> int:
        pruefe(adresse)
        return echt_connect_ex(self, adresse)

    def create_connection(adresse: tuple[str, int], *args: Any, **angaben: Any) -> socket.socket:
        pruefe(adresse)
        return echt_create(adresse, *args, **angaben)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    yield
    assert not verboten, f"{len(verboten)} Verbindung(en) außerhalb dieses Rechners versucht"

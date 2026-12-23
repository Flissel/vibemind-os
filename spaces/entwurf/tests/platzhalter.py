"""Platzhalter des Entwurfswerkzeugs: dieselben Wege, im Speicher, ohne Modell.

Er stellt nach, was `werkzeug.py` annimmt, und beweist nichts ueber das echte Werkzeug.
"""
from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, unquote_to_bytes

ENDE = ("succeeded", "failed", "canceled")
_TEILKOPF = re.compile(rb'Content-Disposition: form-data; name="files"; filename="([^"\r\n]*)"', re.IGNORECASE)


class Platzhalter:
    def __init__(self) -> None:
        self.url = ""
        self.token = "platzhalter-token"
        self.anfragen: list[tuple[str, str]] = []
        self.projekte: dict[str, dict] = {}
        self.laeufe: dict[str, dict] = {}
        self.ergebnis: dict[str, bytes] = {"index.html": b"<!doctype html>\n<title>Stadtfest</title>\n"}
        self.verlauf: list[str] = ["queued", "running", "succeeded"]
        self.abbruch_wirkt = True
        self.haken: Callable[[str, str], None] | None = None
        self._abfragen: dict[str, int] = {}
        self._sperre = threading.Lock()

    def __enter__(self) -> Platzhalter:
        griff = type("Griff", (_Griff,), {"platzhalter": self})
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), griff)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._faden = threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True)
        self._faden.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._faden.join()

    def beantworten(self, methode: str, pfad: str, typ: str, koerper: bytes) -> tuple[int, dict | bytes]:
        with self._sperre:
            match (methode, *(unquote(teil) for teil in pfad.split("/")[1:])):
                case ("POST", "api", "projects"):
                    return self._projekt_anlegen(json.loads(koerper))
                case ("POST", "api", "projects", projekt, "upload") if projekt in self.projekte:
                    return self._hochladen(projekt, typ, koerper)
                case ("GET", "api", "projects", projekt, "files") if projekt in self.projekte:
                    return 200, {"files": [_eintrag(*datei) for datei in self._dateien(projekt).items()]}
                case ("GET", "api", "projects", projekt, ("files" | "raw") as art, *teile) if projekt in self.projekte:
                    name = "/".join(teile)
                    if name in self._dateien(projekt):
                        inhalt = self._dateien(projekt)[name]
                        # `raw` geht beim echten Werkzeug durch die Aufbereitung der Vorschau.
                        umgebaut = art == "raw" and name.endswith(".html")
                        return 200, b"<!-- Vorschau -->\n" + inhalt if umgebaut else inhalt
                case ("POST", "api", "runs"):
                    return self._lauf_starten(json.loads(koerper))
                case ("GET", "api", "runs", lauf) if lauf in self.laeufe:
                    return self._lauf_stand(lauf)
                case ("POST", "api", "runs", lauf, "cancel") if lauf in self.laeufe and self.abbruch_wirkt:
                    if self.laeufe[lauf]["status"] not in ENDE:
                        self.laeufe[lauf]["status"] = "canceled"
                    return 200, {"ok": True}
        return 404, {"error": "not found"}

    def _dateien(self, projekt: str) -> dict[str, bytes]:
        return self.projekte[projekt]["dateien"]

    def _projekt_anlegen(self, angaben: dict) -> tuple[int, dict]:
        self.projekte[angaben["id"]] = {"name": angaben["name"], "ohne_rueckfragen": angaben.get("skipDiscoveryBrief"), "dateien": {}}
        return 200, {"project": {"id": angaben["id"]}}

    def _hochladen(self, projekt: str, typ: str, koerper: bytes) -> tuple[int, dict]:
        trenner = b"\r\n--" + typ.partition("boundary=")[2].encode()
        _, *teile, schluss = (b"\r\n" + koerper).split(trenner)
        if not typ.startswith("multipart/form-data; boundary=") or schluss != b"--\r\n":
            return 400, {"error": "multipart"}
        eintraege = []
        for teil in teile:
            kopf, _, inhalt = teil.partition(b"\r\n\r\n")
            treffer = _TEILKOPF.search(kopf)
            if treffer is None:
                return 400, {"error": "field"}
            name = unquote_to_bytes(treffer[1]).decode()
            self._dateien(projekt)[name] = inhalt
            eintraege.append(_eintrag(name, inhalt) | {"originalName": name})
        return 200, {"files": eintraege}

    def _lauf_starten(self, angaben: dict) -> tuple[int, dict]:
        if angaben["projectId"] not in self.projekte or angaben["agentId"] != "claude":
            return 400, {"error": "run"}
        lauf = f"lauf-{len(self.laeufe) + 1}"
        self.laeufe[lauf] = {"projekt": angaben["projectId"], "text": angaben["message"], "status": "queued"}
        self._abfragen[lauf] = 0
        return 202, {"runId": lauf}

    def _lauf_stand(self, kennung: str) -> tuple[int, dict]:
        lauf = self.laeufe[kennung]
        if lauf["status"] not in ENDE:
            lauf["status"] = self.verlauf[min(self._abfragen[kennung], len(self.verlauf) - 1)]
            self._abfragen[kennung] += 1
            if lauf["status"] == "succeeded":
                self._dateien(lauf["projekt"]).update(self.ergebnis)
        einstieg = "index.html" if lauf["status"] == "succeeded" else None
        return 200, {"status": lauf["status"], "deliverableEntryFile": einstieg}


def _eintrag(pfad: str, inhalt: bytes) -> dict:
    return {"name": pfad.rpartition("/")[2], "path": pfad, "size": len(inhalt), "mtime": 0}


class _Griff(BaseHTTPRequestHandler):
    platzhalter: Platzhalter

    def _antworten(self) -> None:
        p = self.platzhalter
        # Erst den Koerper lesen: Schliesst der Server vorher, sieht der Client unter Windows
        # einen Verbindungsabbruch statt der Antwort.
        koerper = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        p.anfragen.append((self.command, self.path))
        if p.haken is not None:
            p.haken(self.command, self.path)
        if self.headers.get("Authorization") == f"Bearer {p.token}":
            status, antwort = p.beantworten(self.command, self.path, self.headers.get("Content-Type", ""), koerper)
        else:
            status, antwort = 401, {"error": "unauthorized"}
        roh = antwort if isinstance(antwort, bytes) else json.dumps(antwort).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    do_GET = do_POST = _antworten

    def log_message(self, *_: object) -> None:
        pass

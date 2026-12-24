"""Vermittler zwischen dem Agenten und dem Modell: Er kennt die Abo-Anmeldung, der Agent nicht.

Laeuft in der Distro als Benutzer `vermittler` (siehe abteil.sh). Der Agent spricht unverschluesselt mit 127.0.0.1,
der Vermittler ersetzt die mitgeschickte Anmeldung durch die echte und reicht nur Modellaufrufe weiter. Das Ziel steht
fest, die Datei mit dem Schluessel darf nur der Benutzer `vermittler` lesen. Ins Protokoll kommen Zeit (UTC), Weg
und Status, nie Kopfzeilen oder Inhalte. aufrufe_zaehlen.py liest daraus, wie viele Aufrufe ein Lauf gemacht hat.
"""
from __future__ import annotations

import argparse
import http.client
import json
import re
import ssl
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ZIEL = "https://api.anthropic.com"
PORT = 7457
WEGE = frozenset({"/v1/messages", "/v1/messages/count_tokens"})
GROESSE = 64 * 1024 * 1024
FRIST = 600
# Anmeldungen des Agenten gelten nicht, der Rest gehoert zur einzelnen Verbindung.
NICHT_WEITER = frozenset({
    "authorization", "x-api-key", "cookie", "host", "content-length", "connection", "keep-alive", "te", "trailer",
    "transfer-encoding", "upgrade", "expect", "proxy-authorization", "proxy-connection", "proxy-authenticate",
})
NICHT_ZURUECK = NICHT_WEITER | {"set-cookie"}


def schluessel_lesen(datei: Path) -> str:
    """Der Schluessel aus der Datei. Fehlertexte nennen nie den Inhalt."""
    try:
        wert = datei.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        raise ValueError("Die Anmeldung des Vermittlers fehlt, erst anmelden.ps1 ausfuehren") from None
    if not re.fullmatch(r"sk-ant-oat[\w-]{16,}", wert, re.ASCII):
        raise ValueError("Die Anmeldung des Vermittlers hat nicht die erwartete Form, anmelden.ps1 erneut ausfuehren")
    return wert


def melden(satz: str) -> None:
    # In einem Stueck: Mehrere Aufrufe koennen gleichzeitig enden, und zwei Zeilen duerfen sich nicht mischen.
    sys.stderr.write(f"vermittler: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {satz}\n")
    sys.stderr.flush()


class _Griff(BaseHTTPRequestHandler):
    schluessel: str
    ziel: str
    protocol_version = "HTTP/1.1"
    timeout = FRIST

    def handle_one_request(self) -> None:
        self.close_connection = True  # je Verbindung eine Anfrage, dann endet auch ein Strom ohne Laenge sauber
        super().handle_one_request()
        self.close_connection = True

    def bearbeiten(self) -> None:
        if self.command != "POST" or self.path.partition("?")[0] not in WEGE:
            return self._ablehnen(403, "Dieser Weg ist gesperrt")
        laenge = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,12}", laenge) or "Transfer-Encoding" in self.headers:
            return self._ablehnen(411, "Content-Length fehlt")
        if int(laenge) > GROESSE:
            return self._ablehnen(413, "Die Anfrage ist zu gross")
        koerper = self.rfile.read(int(laenge))
        kopf = {n: w for n, w in self.headers.items() if n.lower() not in NICHT_WEITER}
        kopf["Authorization"] = f"Bearer {self.schluessel}"
        verbindung = self._verbinden()
        try:
            try:
                verbindung.request("POST", self.path, koerper, kopf)
                antwort = verbindung.getresponse()
            except (OSError, http.client.HTTPException) as fehler:
                self.log_message("Ziel nicht erreicht: %s", type(fehler).__name__)
                return self._ablehnen(502, "Das Modell ist nicht erreichbar")
            self._durchreichen(antwort)
        finally:
            verbindung.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = bearbeiten

    def _verbinden(self) -> http.client.HTTPConnection:
        ziel = urlsplit(self.ziel)
        if ziel.scheme == "https":
            return http.client.HTTPSConnection(ziel.netloc, timeout=FRIST, context=ssl.create_default_context())
        return http.client.HTTPConnection(ziel.netloc, timeout=FRIST)

    def _durchreichen(self, antwort: http.client.HTTPResponse) -> None:
        self.send_response(antwort.status)
        for name, wert in antwort.getheaders():
            if name.lower() not in NICHT_ZURUECK | {"date", "server"}:
                self.send_header(name, wert)
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while stueck := antwort.read1(65536):
                self.wfile.write(stueck)
                self.wfile.flush()
        except (OSError, http.client.HTTPException) as fehler:
            self.log_message("Strom abgebrochen: %s", type(fehler).__name__)

    def _ablehnen(self, status: int, satz: str) -> None:
        rumpf = json.dumps({"type": "error", "error": {"type": "vermittler", "message": satz}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(rumpf)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(rumpf)

    def log_request(self, code: object = "-", size: object = "-") -> None:
        self.log_message("%s %s %s", self.command, self.path.partition("?")[0][:80], int(code))

    def log_message(self, format: str, *args: object) -> None:
        melden((format % args).encode("ascii", "backslashreplace").decode())


def bauen(schluessel: str, ziel: str = ZIEL, port: int = PORT) -> ThreadingHTTPServer:
    griff = type("Griff", (_Griff,), {"schluessel": schluessel, "ziel": ziel})
    return ThreadingHTTPServer(("127.0.0.1", port), griff)


def main() -> int:
    leser = argparse.ArgumentParser()
    leser.add_argument("--schluessel", type=Path, required=True)
    leser.add_argument("--ziel", default=ZIEL)
    angaben = leser.parse_args()
    try:
        dienst = bauen(schluessel_lesen(angaben.schluessel), angaben.ziel)
    except (ValueError, OSError) as fehler:
        print(fehler, file=sys.stderr)
        return 2
    melden("gestartet")
    dienst.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

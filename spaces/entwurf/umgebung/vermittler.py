"""Vermittler zwischen dem Agenten und dem Modell: Er kennt die Abo-Anmeldung, der Agent nicht.

Laeuft in der Distro als Benutzer `vermittler` (siehe abteil.sh). Der Agent spricht unverschluesselt mit 127.0.0.1,
der Vermittler ersetzt die mitgeschickte Anmeldung durch die echte und reicht nur Modellaufrufe weiter. Das Ziel steht
fest, die Datei mit dem Schluessel darf nur der Benutzer `vermittler` lesen. Von einer Anfrage geht nur weiter, was die
CLI braucht (`pruefen`): Werkzeuge des Anbieters, Adressen und abgelegte Dateien wuerde das Modell selbst abrufen, und
so kaeme Inhalt eines Projekts nach aussen, obwohl der Agent kein Netz hat. Ins Protokoll kommen Zeit (UTC), Weg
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
BESCHREIBUNG = frozenset({"content-type", "content-encoding"})  # setzt der Vermittler, er schreibt den Inhalt neu
# Was die CLI schickt, gemessen an ihr selbst (README, Abschnitt "Abschottung"), dazu wenige Angaben ohne Wirkung nach
# aussen aus der Doku der Schnittstelle. Alles andere wird abgelehnt, auch was es heute noch nicht gibt.
FELDER = frozenset({
    "model", "messages", "system", "max_tokens", "stream", "metadata", "thinking", "output_config",
    "context_management", "tools", "tool_choice", "stop_sequences", "temperature",
})
FELDER_NACHRICHT = frozenset({"role", "content", "output_config", "clear_at"})
FELDER_WERKZEUG = frozenset({
    "type", "name", "description", "input_schema", "cache_control", "defer_loading", "eager_input_streaming", "strict",
    "input_examples",
})
BAUSTEINE = frozenset({
    "text", "image", "document", "search_result", "thinking", "redacted_thinking", "tool_use", "tool_result",
    "tool_reference", "tool_addition", "tool_removal", "compaction",
})
QUELLEN = frozenset({"base64", "text", "content"})


class Abgelehnt(ValueError):
    """Die Anfrage enthaelt etwas, das nicht weitergeht. Der Text nennt die Art, nie den Inhalt."""


def pruefen(koerper: bytes) -> bytes:
    """Die gepruefte Anfrage, neu geschrieben: Das Modell bekommt genau das, was hier gelesen wurde."""
    try:
        anfrage = json.loads(koerper)
        _felder(anfrage, FELDER)
        for werkzeug in _liste(anfrage.get("tools", [])):
            _werkzeug(werkzeug)
        _inhalt(anfrage.get("system", ""), frozenset({"text"}))
        for nachricht in _liste(anfrage.get("messages", [])):
            _felder(nachricht, FELDER_NACHRICHT)
            _inhalt(nachricht.get("content", ""))
        return json.dumps(anfrage, allow_nan=False).encode("ascii")
    except Abgelehnt:
        raise
    except (ValueError, RecursionError):
        raise Abgelehnt("Die Anfrage ist kein sauberes JSON") from None


def _felder(wert: object, erlaubt: frozenset[str]) -> None:
    if not isinstance(wert, dict) or not wert.keys() <= erlaubt:
        raise Abgelehnt("Die Anfrage enthaelt ein Feld, das nicht vorgesehen ist")


def _liste(wert: object) -> list:
    if not isinstance(wert, list):
        raise Abgelehnt("Die Anfrage hat nicht die erwartete Form")
    return wert


def _art(wert: object) -> str | None:
    art = wert.get("type") if isinstance(wert, dict) else None
    return art if isinstance(art, str) else None


def _werkzeug(wert: object) -> None:
    """Eigene Werkzeuge fuehrt die CLI selbst aus. Die des Anbieters erkennt man am `type`."""
    if not isinstance(wert, dict) or wert.get("type", "custom") != "custom":
        raise Abgelehnt("Werkzeuge des Anbieters sind gesperrt")
    _felder(wert, FELDER_WERKZEUG)


def _inhalt(wert: object, erlaubt: frozenset[str] = BAUSTEINE) -> None:
    """Text oder eine Liste von Bausteinen, samt allem, was darin steckt."""
    if isinstance(wert, str):
        return
    for baustein in _liste(wert):
        art = _art(baustein)
        if art not in erlaubt:
            raise Abgelehnt("Die Anfrage enthaelt einen Baustein, der nicht vorgesehen ist")
        if art in ("tool_result", "search_result"):
            _inhalt(baustein.get("content") or "")
        elif art in ("image", "document"):
            quelle = baustein.get("source")
            if _art(quelle) not in QUELLEN:
                raise Abgelehnt("Bilder und Dokumente gehen nur mit ihrem Inhalt, nicht als Adresse")
            _inhalt(quelle.get("content") or "")
        elif art == "compaction":
            _inhalt(baustein.get("tool_changes") or "", frozenset({"tool_addition", "tool_removal"}))
        elif art in ("tool_addition", "tool_removal"):
            werkzeug = baustein.get("tool")
            if _art(werkzeug) == "tool_definition":
                _werkzeug(werkzeug.get("definition"))
            elif _art(werkzeug) != "tool_reference":
                raise Abgelehnt("Werkzeuge des Anbieters sind gesperrt")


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
        try:
            koerper = pruefen(self.rfile.read(int(laenge)))
        except Abgelehnt as grund:
            self.log_message("Abgelehnt: %s", grund)
            return self._ablehnen(400, str(grund))
        kopf = {n: w for n, w in self.headers.items() if n.lower() not in NICHT_WEITER | BESCHREIBUNG}
        kopf["Content-Type"] = "application/json"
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

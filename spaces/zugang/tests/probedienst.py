"""Probedienst: ein winziger Dienst hinter dem Einlass, fuer die Kette gegen die Vorschau.

Nur Standardbibliothek. Bindet nur 127.0.0.1. Die Datei steht bei den Tests und kommt damit nicht
ins Abbild.

    python -m spaces.zugang.tests.probedienst --port <n> --bereich marketing
        [--alt-schluessel-datei <pfad>] [--ende-bei-eof] [--titel <text>]

Einstellungen wie bei jedem Dienst (siehe einlass.py), Dienstname "probe":
    VIBEMIND_ZUGANG_URL, VIBEMIND_ZUGANG_ORGANISATION, VIBEMIND_ZUGANG_STUFE_PROBE

    GET /gesund   200 "ok", ohne Pruefung
    GET <sonst>   der Einlass entscheidet; durch: 200 und eine HTML-Seite mit dem Titel (Vorgabe "Probedienst"),
                  sonst der Status mit einer Zeile

Der alte Schluessel (der bisherige Weg) steht in einer Datei, nie auf der Befehlszeile. Je geprueften
Anfrage eine Zeile auf stdout, sofort geschrieben: "probe <status> <ueber oder ->". Nie ein Wert,
nie eine Adresse.
"""
from __future__ import annotations

import argparse
import hmac
import html
import http.server
import os
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Callable

from spaces.zugang.einlass import Einlass, bearer_aus, einstellungen_lesen

HOST = "127.0.0.1"
DIENST = "probe"

TITEL = "Probedienst"
TITEL_MAX = 80


def seite(titel: str = TITEL) -> bytes:
    """Die Seite fuer eine Anfrage, die durch darf; der Titel steht maskiert darin."""
    return ("<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(titel)}</title></head><body><p>Probedienst: hinein.</p></body></html>").encode()


def _titel(text: str) -> str:
    if len(text) > TITEL_MAX:
        raise argparse.ArgumentTypeError(f"hoechstens {TITEL_MAX} Zeichen")
    return text
TEXTE = {401: "nicht angemeldet", 403: "kein Zugang", 503: "Zugang gerade nicht pruefbar"}

_schreiben = threading.Lock()


def _stdout(zeile: str) -> None:
    with _schreiben:
        sys.stdout.write(zeile + "\n")
        sys.stdout.flush()


class _Anfrage(http.server.BaseHTTPRequestHandler):
    server: "_Probeserver"

    def do_GET(self):  # noqa: N802
        if urllib.parse.urlsplit(self.path).path == "/gesund":
            self._antworten(200, b"ok", "text/plain; charset=utf-8")
            return
        s = self.server
        wert = bearer_aus(self.headers.get("Authorization"))
        alt = s.alt_schluessel is not None and wert is not None and hmac.compare_digest(
            wert.encode(), s.alt_schluessel.encode())
        if alt:   # der eigene alte Schluessel geht nie an den Zugangsdienst
            entscheidung = s.einlass.entscheiden(None, s.bereich, alt_erlaubt=True, wert_ist_alt=True)
        else:
            entscheidung = s.einlass.entscheiden(wert, s.bereich, alt_erlaubt=False)
        s.ausgabe(f"probe {entscheidung.status} {entscheidung.ueber or '-'}")   # vor der Antwort: steht, wenn sie ankommt
        if entscheidung.durch:
            self._antworten(200, s.seite, "text/html; charset=utf-8")
        else:
            text = TEXTE.get(entscheidung.status, "abgelehnt") + "\n"
            self._antworten(entscheidung.status, text.encode(), "text/plain; charset=utf-8")

    def _antworten(self, status: int, koerper: bytes, art: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", art)
        self.send_header("Content-Length", str(len(koerper)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(koerper)

    def log_message(self, *_):
        return  # die Zeile mit Weg und Adresse der Anfrage bleibt weg


class _Probeserver(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, einlass: Einlass, bereich: str, alt_schluessel: "str | None", port: int,
                 ausgabe: Callable[[str], None], titel: str) -> None:
        self.einlass, self.bereich, self.alt_schluessel, self.ausgabe = einlass, bereich, alt_schluessel, ausgabe
        self.seite = seite(titel)
        super().__init__((HOST, port), _Anfrage)


def server_bauen(einlass: Einlass, bereich: str, alt_schluessel: "str | None", port: int, *,
                 ausgabe: Callable[[str], None] = _stdout, titel: str = TITEL) -> http.server.ThreadingHTTPServer:
    """Der Probedienst auf 127.0.0.1:<port>; `alt_schluessel=None`: kein bisheriger Weg; `titel`: Titel der Seite."""
    if len(titel) > TITEL_MAX:
        raise ValueError(f"Titel hoechstens {TITEL_MAX} Zeichen")
    return _Probeserver(einlass, bereich, alt_schluessel, port, ausgabe, titel)


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probedienst hinter dem Einlass, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--bereich", required=True, help="Kennung des Bereichs, z. B. marketing")
    parser.add_argument("--alt-schluessel-datei", help="Datei mit dem alten Schluessel (dem bisherigen Weg)")
    parser.add_argument("--ende-bei-eof", action="store_true",
                        help="beendet den Dienst, sobald die Standardeingabe schliesst")
    parser.add_argument("--titel", type=_titel, default=TITEL,
                        help=f"Titel der Seite fuer eine Anfrage, die durch darf (Vorgabe {TITEL}, hoechstens {TITEL_MAX} Zeichen)")
    return parser


def _bis_eof(server: http.server.ThreadingHTTPServer) -> None:
    for _zeile in sys.stdin:
        pass
    server.shutdown()


def main(argv: "list[str] | None" = None) -> int:
    wahl = parser_bauen().parse_args(argv)
    alt = None
    if wahl.alt_schluessel_datei:
        try:
            alt = Path(wahl.alt_schluessel_datei).read_text(encoding="utf-8").strip() or None
        except (OSError, UnicodeDecodeError):
            print("probe fehler: alter Schluessel nicht lesbar", file=sys.stderr, flush=True)
            return 2
    server = server_bauen(Einlass(einstellungen_lesen(os.environ, DIENST)), wahl.bereich, alt, wahl.port,
                          titel=wahl.titel)
    if wahl.ende_bei_eof:
        threading.Thread(target=_bis_eof, args=(server,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

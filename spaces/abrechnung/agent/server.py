"""stdio-Server des Abrechnungs-Agenten: `python -m spaces.abrechnung.agent.server`.

Spricht MCP (JSON-RPC 2.0, eine Nachricht je Zeile) mit Claude Code ueber den Abo-Wrapper und reicht
die sieben Werkzeuge aus `werkzeuge` durch. Eingabe wird als UTF-8 aus dem Byte-Puffer von stdin
gelesen, jede Antwort ist eine reine ASCII-Zeile (`ensure_ascii=True`). So haengt nichts an der
Kodierung der Konsole (ohne `PYTHONIOENCODING` unter Windows nicht UTF-8), und ein U+2028 in fremdem
Text trennt keine Zeile.

Die Einstellung (Umgebung, Schluesseldatei) wird bei jedem Werkzeugaufruf neu gelesen. Fehlt sie,
startet der Server trotzdem: `tools/list` geht, jedes `tools/call` antwortet `NICHT_EINGERICHTET` mit
dem Namen der Variablen.

Vor dem ersten Werkzeug fragt der Server `GET /v1/ich`. Nur `art == "agent"` laesst Werkzeuge zu,
sonst antwortet jedes mit `KEIN_AGENT` und es geht nichts weiter hinaus. Ein bestandenes `/v1/ich`
gilt fuer die Lebensdauer des Prozesses, solange Einstellung und Schluesseldatei (Groesse, Zeitstempel,
Dateikennung) gleich bleiben; ein Fehler oder eine andere Art wird beim naechsten Aufruf neu gefragt.

Ein unerwarteter Fehler wird zu `INTERN`; sein Text erreicht weder stdout noch stderr. Auf stderr
steht je Werkzeugaufruf genau eine Zeile mit Werkzeug, Ergebnis-Art und Dauer, nie Angaben, Adresse
oder Schluessel.

Nur Standardbibliothek und das Paket `agent` (laeuft unter dem Python des PC).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any

from spaces.abrechnung.agent.anschluss import (
    NICHT_ERREICHBAR,
    Abgelehnt,
    Abrechnung,
    Einstellung,
    NichtEingerichtet,
    Senden,
    einstellung,
    http_senden,
)
from spaces.abrechnung.agent.werkzeuge import INTERN, NAMEN, ausfuehren, katalog

PROTOKOLLE = ("2024-11-05", "2025-03-26", "2025-06-18")
SERVER_INFO = {"name": "abrechnung", "version": "1"}

KEIN_AGENT = ("Dieser Schlüssel gehört keinem Agenten. "
              "Der Abrechnungs-Agent arbeitet nur mit einem Agent-Schlüssel.")

_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_METHOD_NOT_FOUND = -32601
_INVALID_PARAMS = -32602
_INTERNAL_ERROR = -32603

_Kennung = tuple[Einstellung, int, int, int, int]


def _fehler(nummer: object, code: int, text: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": nummer, "error": {"code": code, "message": text}}


def _ergebnis(nummer: object, ergebnis: object) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": nummer, "result": ergebnis}


def _zeile(nachricht: dict[str, Any]) -> str:
    return json.dumps(nachricht, ensure_ascii=True, separators=(",", ":"))


def _log(name: object, ergebnis: str, dauer_ms: int) -> None:
    """Eine ASCII-Zeile auf stderr; ein fremder Werkzeugname erscheint nur als `?`."""
    werkzeug = name if isinstance(name, str) and name in NAMEN else "?"
    try:
        sys.stderr.write(f"abrechnung-agent werkzeug={werkzeug} ergebnis={ergebnis} dauer_ms={dauer_ms}\n")
        sys.stderr.flush()
    except Exception:  # ein kaputtes stderr beendet den Server nicht
        pass


def _kennung(e: Einstellung) -> _Kennung | None:
    """Kennung von Einstellung und Schluesseldatei, ohne den Schluessel zu lesen."""
    try:
        st = os.stat(e.schluessel_datei)
    except (OSError, ValueError):
        return None
    return (e, st.st_mtime_ns, st.st_size, st.st_ino, st.st_dev)


class Server:
    def __init__(self, umgebung: Mapping[str, str],
                 senden_bauen: Callable[[Einstellung], Senden] = http_senden) -> None:
        self._umgebung = umgebung
        self._senden_bauen = senden_bauen
        self._agent_fuer: _Kennung | None = None

    # --- Werkzeuge ----------------------------------------------------------------------------------

    def _agent_pruefen(self, e: Einstellung, abrechnung: Abrechnung) -> None:
        """`GET /v1/ich`, wenn fuer diese Einstellung und Schluesseldatei noch nicht bestanden."""
        kennung = _kennung(e)
        if kennung is not None and kennung == self._agent_fuer:
            return
        ich = abrechnung.anfragen("GET", "/v1/ich")
        if not isinstance(ich, dict) or not isinstance(ich.get("art"), str):
            raise Abgelehnt(NICHT_ERREICHBAR)
        if ich["art"] != "agent":
            raise Abgelehnt(KEIN_AGENT)
        self._agent_fuer = kennung

    def _werkzeug(self, name: object, argumente: object) -> tuple[str, str]:
        """Liefert (Text, Ergebnis-Art) mit Art `ok`, `abgelehnt` oder `intern`."""
        try:
            e = einstellung(self._umgebung)
            abrechnung = Abrechnung(self._senden_bauen(e))
            self._agent_pruefen(e, abrechnung)
            return ausfuehren(name, argumente, abrechnung), "ok"  # type: ignore[arg-type]
        except NichtEingerichtet as nein:
            return nein.text, "abgelehnt"
        except Abgelehnt as nein:
            # `werkzeuge` macht aus einem inneren ValueError `Abgelehnt(INTERN)`: ein Fehler hier.
            return nein.text, "intern" if nein.text == INTERN else "abgelehnt"
        except Exception:
            return INTERN, "intern"

    def _aufruf(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        beginn = time.perf_counter()
        text, art = self._werkzeug(name, params.get("arguments"))
        _log(name, art, int((time.perf_counter() - beginn) * 1000))
        return {"content": [{"type": "text", "text": text}], "isError": art != "ok"}

    # --- JSON-RPC -----------------------------------------------------------------------------------

    def _verarbeiten(self, nachricht: dict[str, Any]) -> dict[str, Any] | None:
        if "method" not in nachricht and ("result" in nachricht or "error" in nachricht):
            return None                                 # Antwort des Aufrufers; wir fragen nie
        if "id" not in nachricht:
            return None                                 # Benachrichtigung (`notifications/*`)
        nummer = nachricht["id"]
        methode = nachricht.get("method")
        if not isinstance(methode, str):
            return _fehler(nummer, _INVALID_REQUEST, "Invalid Request")
        params = nachricht.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _fehler(nummer, _INVALID_PARAMS, "Invalid params")
        if methode == "initialize":
            version = params.get("protocolVersion")
            return _ergebnis(nummer, {
                "protocolVersion": version if isinstance(version, str) and version in PROTOKOLLE else PROTOKOLLE[-1],
                "capabilities": {"tools": {}},
                "serverInfo": dict(SERVER_INFO),
            })
        if methode == "ping":
            return _ergebnis(nummer, {})
        if methode == "tools/list":
            return _ergebnis(nummer, {"tools": katalog()})
        if methode == "tools/call":
            return _ergebnis(nummer, self._aufruf(params))
        return _fehler(nummer, _METHOD_NOT_FOUND, "Method not found")

    def antwort(self, zeile: str) -> str | None:
        """Beantwortet eine Zeile; `None`, wenn keine Antwort faellig ist. Wirft nie."""
        if not zeile.strip():
            return None
        try:
            nachricht = json.loads(zeile)
        except (ValueError, RecursionError):        # tief verschachtelt: `json` wirft RecursionError
            return _zeile(_fehler(None, _PARSE_ERROR, "Parse error"))
        if not isinstance(nachricht, dict):
            return _zeile(_fehler(None, _INVALID_REQUEST, "Invalid Request"))
        try:
            antwort = self._verarbeiten(nachricht)
            return None if antwort is None else _zeile(antwort)
        except Exception:
            try:
                return _zeile(_fehler(nachricht.get("id"), _INTERNAL_ERROR, "Internal error"))
            except Exception:
                return _zeile(_fehler(None, _INTERNAL_ERROR, "Internal error"))


def main() -> int:
    """Liest stdin zeilenweise als UTF-8, schreibt je Antwort eine ASCII-Zeile; 0, wenn stdin endet,
    130 bei Strg+C (ohne Ausgabe)."""
    server = Server(os.environ)
    eingabe = sys.stdin.buffer
    ausgabe = sys.stdout.buffer
    try:
        while True:
            roh = eingabe.readline()
            if not roh:
                return 0
            try:
                antwort = server.antwort(roh.decode("utf-8"))
            except UnicodeDecodeError:
                antwort = _zeile(_fehler(None, _PARSE_ERROR, "Parse error"))
            except Exception:    # letzte Sperre: `antwort` wirft nie, und wenn doch, ohne Text weiter
                antwort = _zeile(_fehler(None, _INTERNAL_ERROR, "Internal error"))
            if antwort is None:
                continue
            try:
                ausgabe.write(antwort.encode("ascii") + b"\n")
                ausgabe.flush()
            except OSError:      # Aufrufer weg: still enden
                return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

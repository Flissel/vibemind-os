"""Probe des Abrechnungs-Agenten am PC: `python -m spaces.abrechnung.agent.probe`.

Nur lesend, in drei Schritten, mit derselben Umgebung wie der Server (`ABRECHNUNG_AGENT_URL`,
`ABRECHNUNG_AGENT_SCHLUESSEL_DATEI`, optional `ABRECHNUNG_AGENT_CA_DATEI`):

1. `ich`: `GET /v1/ich`; der Schluessel muss einem Agenten gehoeren.
2. `werkzeuge`: `tools/list` ueber den `Server`; genau die sieben Werkzeuge.
3. `preisliste`: `preisliste_lesen` ueber den `Server` (dieser fragt vorher selbst `GET /v1/ich`); es
   muss eine gueltige Fassung geben.

Ausgabe: je Schritt eine Zeile, `ok ich agent`, `ok werkzeuge 7`, `ok preisliste`. Beim ersten Fehler
steht statt der Zeile `FEHLER <schritt>: <Text>` und die Probe endet. Rueckgabe 0 nur bei drei `ok`.
Die Texte sind feste deutsche Saetze, der Name einer Variablen oder der eigene Text des Dienstes; nie
die Adresse, nie der Schluessel, nie ein Stacktrace.

Nur Standardbibliothek und das Paket `agent` (laeuft unter dem Python des PC).
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping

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
from spaces.abrechnung.agent.server import KEIN_AGENT, Server
from spaces.abrechnung.agent.werkzeuge import INTERN, NAMEN

KEINE_FASSUNG = "Die Preisliste hat keine gültige Fassung."
WERKZEUGE_ABWEICHEND = "Die Werkzeugliste des Servers weicht ab."


class _Fehler(Exception):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def _zeile(text: str) -> None:
    """Schreibt eine Zeile; Zeichen, die die Kodierung der Ausgabe nicht kennt, werden ersetzt."""
    kodierung = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(kodierung, errors="replace").decode(kodierung), flush=True)


def _ich(umgebung: Mapping[str, str], senden_bauen: Callable[[Einstellung], Senden]) -> str:
    ich = Abrechnung(senden_bauen(einstellung(umgebung))).anfragen("GET", "/v1/ich")
    if not isinstance(ich, dict) or not isinstance(ich.get("art"), str):
        raise _Fehler(NICHT_ERREICHBAR)
    if ich["art"] != "agent":
        raise _Fehler(KEIN_AGENT)
    return "ok ich agent"


def _rpc(server: Server, nummer: int, methode: str, params: dict[str, object]) -> dict[str, object]:
    antwort = server.antwort(json.dumps({"jsonrpc": "2.0", "id": nummer, "method": methode, "params": params}))
    daten = json.loads(antwort) if antwort is not None else None
    if not isinstance(daten, dict) or not isinstance(daten.get("result"), dict):
        raise _Fehler(INTERN)
    return daten["result"]


def _werkzeuge(server: Server) -> str:
    werkzeuge = _rpc(server, 1, "tools/list", {}).get("tools")
    namen = [w.get("name") for w in werkzeuge if isinstance(w, dict)] if isinstance(werkzeuge, list) else None
    if namen != list(NAMEN):
        raise _Fehler(WERKZEUGE_ABWEICHEND)
    return f"ok werkzeuge {len(namen)}"


def _preisliste(server: Server) -> str:
    ergebnis = _rpc(server, 2, "tools/call", {"name": "preisliste_lesen", "arguments": {}})
    inhalt = ergebnis.get("content")
    if not isinstance(inhalt, list) or len(inhalt) != 1 or not isinstance(inhalt[0], dict):
        raise _Fehler(INTERN)
    text = inhalt[0].get("text")
    if not isinstance(text, str):
        raise _Fehler(INTERN)
    if ergebnis.get("isError") is not False:
        raise _Fehler(text)
    daten = json.loads(text)
    if not isinstance(daten, dict) or not isinstance(daten.get("fassung"), dict):
        raise _Fehler(KEINE_FASSUNG)
    return "ok preisliste"


def main(umgebung: Mapping[str, str] | None = None,
         senden_bauen: Callable[[Einstellung], Senden] = http_senden) -> int:
    """Fuehrt die drei Schritte aus; 0 nur, wenn alle drei `ok` sind."""
    umgebung = os.environ if umgebung is None else umgebung
    server = Server(umgebung, senden_bauen=senden_bauen)
    schritte: tuple[tuple[str, Callable[[], str]], ...] = (
        ("ich", lambda: _ich(umgebung, senden_bauen)),
        ("werkzeuge", lambda: _werkzeuge(server)),
        ("preisliste", lambda: _preisliste(server)),
    )
    for name, schritt in schritte:
        try:
            zeile = schritt()
        except (_Fehler, NichtEingerichtet, Abgelehnt) as fehler:
            _zeile(f"FEHLER {name}: {fehler.text}")
            return 1
        except Exception:  # nie ein Stacktrace, nie Adresse oder Schluessel
            _zeile(f"FEHLER {name}: {INTERN}")
            return 1
        _zeile(zeile)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Platzhalter für das Browser-Programm der Brücke: spricht MCP über stdio (JSON-RPC 2.0, eine Zeile je Objekt).

Kennt wie das echte Programm ein Werkzeug ``browser`` mit dem Argument ``commands`` und antwortet in dessen Form:
``tab new`` → ``✓ tab new — tab <n>`` (eigener Tab auf ``about:blank``); die Abfrage ``tab list`` + ``get url`` in
einem Aufruf → Tab-Liste mit ``*`` vor dem eigenen Tab, dann die Adresse als letzte Zeile.

Adressen: ``goto <adresse>`` setzt die Adresse des Tabs; ``goto https://weiter.example/…`` landet auf
``https://anders.example/ziel``, ``goto https://nachinnen.example/…`` auf ``http://192.168.1.5/``.
Befehle für Tests: ``get title`` → ``Titel: Beispiel``; ``get gross`` → 50 000 mal ``x``; ``get haengen`` →
antwortet nie; ``get sterben`` → beendet sich ohne Antwort; ``get fehler`` → ``isError``; ``get kein-text`` → nur ein
Bild-Teil; ``get wechsel`` → liefert Text und steht danach auf ``anders.example``; ``click wechsel`` → Tab steht
danach auf ``anders.example``; ``click nachinnen`` → auf ``http://localhost:8080/``; ``click tabtausch`` → ein
fremder Tab (99) ist der aktuelle; ``click zu`` → kein Tab mehr; ``click kaputt`` → die Abfrage antwortet Unsinn;
``goto https://dialog.example/…`` → die Seite öffnet einen Dialog, die Abfrage scheitert daran wie im echten
Programm; alles andere → ``ok: <befehl>``.

``--zustand-datei <datei>``: steht darin ``kein_browser``, ``kopplung``, ``kopplung_ohne_code``, ``pausiert`` oder
``erweiterung_alt``, antwortet jeder Werkzeugaufruf mit der Fehlermeldung des echten Programms dazu.
Schreibt vor der ersten Antwort eine Meldung ohne ``id``. Mit ``--protokoll <datei>`` hängt es jeden empfangenen
Befehl als Zeile an die Datei an, bevor es antwortet; die Abfrage steht dort als ``[stand]``. Nur für Tests.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

WERKZEUG = {
    "name": "browser",
    "description": "Platzhalter-Browser",
    "inputSchema": {"type": "object", "properties": {"commands": {"type": "string"}}, "required": ["commands"]},
}
ABFRAGE = "tab list\nget url"
STAND_IM_PROTOKOLL = "[stand]"
LEER = "about:blank"
KEIN_TAB = ("There's no tab yet: use `goto <url>`, or `tab list` and `tab select <id>` to use one of the user's "
            "tabs")
ZUSTAENDE = {
    "kein_browser": ("No browser is connected. Install the Browser MCP extension, or update it to 2.0: open "
                     "chrome://extensions, turn on Developer mode and click Update"),
    "kopplung": "Click Allow in the Browser MCP extension's popup. The code is 123 456",
    "kopplung_ohne_code": "Click Allow in the Browser MCP extension's popup",
    "pausiert": "The user paused Browser MCP. Ask them to click Resume in its popup",
    "erweiterung_alt": ("The Browser MCP extension is outdated. Update it: open chrome://extensions, turn on "
                        "Developer mode and click Update, then accept the new permission Chrome asks for. Steps: "
                        "https://browsermcp.io"),
}
UMLEITUNG = {"weiter.example": "https://anders.example/ziel", "nachinnen.example": "http://192.168.1.5/"}


class Zustand:
    def __init__(self) -> None:
        self.tabs = 0
        self.tab: int | None = None
        self.ort = LEER
        self.kaputt = False
        self.dialog = False


def _schreiben(objekt: dict[str, Any]) -> None:
    sys.stdout.buffer.write(json.dumps(objekt, ensure_ascii=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def _fehler(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _neuer_tab(z: Zustand) -> None:
    z.tabs += 1
    z.tab, z.ort, z.kaputt, z.dialog = z.tabs, LEER, False, False


def _abfrage(z: Zustand) -> dict[str, Any]:
    if z.kaputt:
        return _text("irgendetwas anderes")
    fremd = '  3 "Posteingang" \u2014 https://mail.example/ (active)'
    if z.tab is None:
        return _fehler(f"\u2713 tab list\n{fremd}\n\u2717 step 2: get url \u2014 {KEIN_TAB}\n")
    eigen = f'* {z.tab} "Titel" \u2014 {z.ort} (yours)'
    if z.dialog:
        return _fehler(f"\u2713 tab list\n{fremd}\n{eigen}\n\u2717 step 2: get url \u2014 alert dialog "
                       '"Hallo\\nWelt" is open. Answer it with `dialog accept` or `dialog dismiss` first\n'
                       f'Page: {z.ort} \u2014 "Titel"')
    return _text(f"\u2713 tab list\n{fremd}\n{eigen}\n\u2713 get url\n{z.ort}")


def _werkzeug_ergebnis(befehl: str, z: Zustand) -> dict[str, Any]:
    if befehl == ABFRAGE:
        return _abfrage(z)
    if befehl == "tab new":
        _neuer_tab(z)
        return _text(f"\u2713 tab new \u2014 tab {z.tab}")
    if befehl.startswith("goto "):
        if z.tab is None:
            _neuer_tab(z)                      # wie das echte Programm: das erste goto öffnet einen eigenen Tab
        adresse = befehl.split()[1]
        rechner = adresse.split("://", 1)[-1].split("/", 1)[0]
        z.ort = UMLEITUNG.get(rechner, adresse)
        z.dialog = rechner == "dialog.example"
        return _text(f"ok: {befehl}")
    if befehl == "get title":
        return _text("Titel: Beispiel")
    if befehl == "get gross":
        return _text("x" * 50_000)
    if befehl == "get haengen":
        while True:
            time.sleep(3600)
    if befehl == "get sterben":
        sys.stdout.buffer.flush()
        raise SystemExit(0)
    if befehl == "get fehler":
        return _fehler("Fehler im Platzhalter")
    if befehl == "get kein-text":
        return {"content": [{"type": "image", "data": "", "mimeType": "image/png"}]}
    if befehl == "get wechsel":
        z.ort = "https://anders.example/geheim"
        return _text("Text von anders.example")
    if befehl == "click wechsel":
        z.ort = "https://anders.example/nach-klick"
    elif befehl == "click nachinnen":
        z.ort = "http://localhost:8080/"
    elif befehl == "click tabtausch":
        z.tab = 99
    elif befehl == "click zu":
        z.tab = None
    elif befehl == "click kaputt":
        z.kaputt = True
    return _text(f"ok: {befehl}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protokoll")
    parser.add_argument("--zustand-datei")
    args = parser.parse_args(argv)
    z = Zustand()

    _schreiben({"jsonrpc": "2.0", "method": "notifications/message",
                "params": {"level": "info", "data": "Platzhalter bereit"}})
    for zeile in sys.stdin.buffer:
        try:
            nachricht = json.loads(zeile.decode("utf-8"))
        except ValueError:
            continue
        if not isinstance(nachricht, dict) or "id" not in nachricht:
            continue  # Benachrichtigungen wie notifications/initialized brauchen keine Antwort
        kennung = nachricht["id"]
        methode = nachricht.get("method")
        if methode == "initialize":
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": {
                "protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                "serverInfo": {"name": "pc-browser-platzhalter", "version": "1"}}})
        elif methode == "tools/list":
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": {"tools": [WERKZEUG]}})
        elif methode == "tools/call":
            params = nachricht.get("params") or {}
            befehl = str((params.get("arguments") or {}).get("commands", ""))
            if args.protokoll:
                with open(args.protokoll, "a", encoding="utf-8") as datei:
                    datei.write((STAND_IM_PROTOKOLL if befehl == ABFRAGE else befehl) + "\n")
            if params.get("name") != "browser":
                _schreiben({"jsonrpc": "2.0", "id": kennung,
                            "error": {"code": -32602, "message": "unbekanntes Werkzeug"}})
                continue
            stoerung = ""
            if args.zustand_datei and Path(args.zustand_datei).exists():
                stoerung = Path(args.zustand_datei).read_text(encoding="utf-8").strip()
            if stoerung in ZUSTAENDE:
                _schreiben({"jsonrpc": "2.0", "id": kennung, "result": _fehler(ZUSTAENDE[stoerung])})
                continue
            _schreiben({"jsonrpc": "2.0", "id": kennung, "result": _werkzeug_ergebnis(befehl, z)})
        else:
            _schreiben({"jsonrpc": "2.0", "id": kennung, "error": {"code": -32601, "message": "unbekannte Methode"}})
    return 0


if __name__ == "__main__":
    sys.exit(main())

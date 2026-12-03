"""MCP-Weg einer Space-App (``POST /mcp``, JSON-RPC 2.0): Anfragen bauen, Antworten pruefen - ohne Netz.

Die Abnahme schickt der eigenen App ``initialize``, die Benachrichtigung ``notifications/initialized``
(ohne ``id``; erwartet 202 oder 204, auch 200 mit ``application/json`` gilt), ``tools/list`` und je lesendem Werkzeug ohne
Pflicht-Parameter ein ``tools/call``. Schreibende Werkzeuge ruft die Abnahme nicht auf; die ruft der
Node-Test des Projekts mit eigenem Datenordner auf.

Dieses Modul importiert ``abnahme`` nie (``abnahme`` importiert dieses Modul); Antworten werden
nach Eigenschaften gelesen (``status``, ``art``, ``koerper``).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from spaces.coding import space_form

MAX_ANTWORT = 64 * 1024     # wie abnahme.MAX_ANTWORT
ZEITGRENZE_S = 20           # je Aufruf
PROTOKOLL = "2025-03-26"
INITIALIZED = "notifications/initialized"


def _lesend_ohne_pflicht(w: Dict[str, Any]) -> bool:
    return not w.get("schreibt") and not any(p.get("pflicht") for p in w.get("parameter") or [])


def anfragen(werkzeuge: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """JSON-RPC-Koerper in fester Reihenfolge: ``initialize``, ``notifications/initialized`` (ohne ``id``),
    ``tools/list``, dann ``tools/call`` je lesendem Werkzeug ohne Pflicht-Parameter (``arguments: {}``).
    Die ``id`` zaehlt nur die Anfragen: 1, 2, 3, ..."""
    out: List[Dict[str, Any]] = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": PROTOKOLL, "capabilities": {},
                    "clientInfo": {"name": "abnahme", "version": "1"}}},
        {"jsonrpc": "2.0", "method": INITIALIZED},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}]
    for w in werkzeuge[:space_form._MAX_CAPABILITIES]:    # nie mehr Aufrufe als der Vertrag Capabilities haben darf
        if _lesend_ohne_pflicht(w):
            out.append({"jsonrpc": "2.0", "id": len(out), "method": "tools/call",
                        "params": {"name": w["name"], "arguments": {}}})
    return out


def _benachrichtigung_pruefen(antwort: Any) -> List[str]:
    """Die Antwort auf ``notifications/initialized``: 202 oder 204, oder 200 mit ``application/json``."""
    status = int(getattr(antwort, "status", 0))
    if status == 0:
        return [f"MCP {INITIALIZED}: keine Antwort (Zeitgrenze {ZEITGRENZE_S} s oder keine Verbindung)"]
    art = str(getattr(antwort, "art", "") or "").split(";")[0].strip().lower()
    if status in (202, 204) or (status == 200 and art == "application/json"):
        return []
    return [f"MCP {INITIALIZED} antwortet mit {status} ({art or 'ohne Content-Type'}), "
            "erwartet 202 oder 204 (oder 200 mit application/json)"]


def _json(antwort: Any, was: str, gruende: List[str], erwartete_id: Any = None) -> Optional[Dict[str, Any]]:
    """Die geparste Antwort, wenn Status, Typ, Groesse und JSON stimmen; sonst None und ein Grund."""
    status = int(getattr(antwort, "status", 0))
    if status == 0:
        gruende.append(f"MCP {was}: keine Antwort (Zeitgrenze {ZEITGRENZE_S} s oder keine Verbindung)")
        return None
    art = str(getattr(antwort, "art", "") or "").split(";")[0].strip().lower()
    if status != 200 or art != "application/json":
        gruende.append(f"MCP {was} antwortet mit {status} ({art or 'ohne Content-Type'}), "
                       "erwartet 200 mit application/json")
        return None
    koerper = getattr(antwort, "koerper", b"") or b""
    if len(koerper) > MAX_ANTWORT:
        gruende.append(f"MCP {was} antwortet mit mehr als {MAX_ANTWORT // 1024} KB")
        return None
    try:
        wert = json.loads(koerper.decode("utf-8"))
    except RecursionError:
        gruende.append(f"MCP {was} antwortet mit zu tief verschachteltem JSON")
        return None
    except ValueError:
        gruende.append(f"MCP {was} antwortet nicht mit gültigem JSON")
        return None
    if not isinstance(wert, dict):
        gruende.append(f"MCP {was} antwortet nicht mit einem JSON-Objekt")
        return None
    if wert.get("jsonrpc") != "2.0" or wert.get("id") != erwartete_id or isinstance(wert.get("id"), bool):
        gruende.append(f"MCP {was}: Umschlag falsch (jsonrpc muss \"2.0\" sein und id gleich {erwartete_id})")
        return None
    if "error" in wert:
        fehler = wert["error"]
        text = str(fehler.get("message") if isinstance(fehler, dict) else fehler)[:120]
        gruende.append(f"MCP {was} antwortet mit einem JSON-RPC-Fehler: {text}")
        return None
    return wert


def antworten_pruefen(werkzeuge: List[Dict[str, Any]], antworten: List[Any]) -> List[str]:
    """Gruende gegen die Antworten auf ``anfragen(werkzeuge)`` (gleiche Reihenfolge); leer heisst gruen."""
    soll = anfragen(werkzeuge)
    if len(antworten) < len(soll):
        return [f"MCP: {len(soll) - len(antworten)} Antwort(en) fehlen"]
    gruende: List[str] = []
    for i, antwort in enumerate(antworten[:len(soll)]):
        methode = soll[i]["method"]
        if "id" not in soll[i]:   # Benachrichtigung: keine JSON-RPC-Antwort
            gruende.extend(_benachrichtigung_pruefen(antwort))
            continue
        was = f"tools/call {soll[i]['params']['name']}" if methode == "tools/call" else methode
        wert = _json(antwort, was, gruende, soll[i]["id"])
        if wert is None:
            continue
        ergebnis = wert.get("result")
        if not isinstance(ergebnis, dict):
            gruende.append(f"MCP {was} hat kein result")
        elif methode == "tools/list":
            gruende.extend(_liste_pruefen(werkzeuge, ergebnis))
        elif methode == "tools/call" and ergebnis.get("isError") is not False:
            gruende.append(f"MCP {was} meldet isError (erwartet false)")
    return gruende


def _liste_pruefen(werkzeuge: List[Dict[str, Any]], ergebnis: Dict[str, Any]) -> List[str]:
    gruende: List[str] = []
    liste = ergebnis.get("tools")
    if not isinstance(liste, list):
        return ["MCP tools/list hat keine Liste tools"]
    gemeldet = {str(t.get("name")): t for t in liste if isinstance(t, dict)}
    soll = {w["name"]: w for w in werkzeuge}
    for name in soll:
        if name not in gemeldet:
            gruende.append(f"MCP tools/list nennt das Werkzeug {name} nicht")
    for name in gemeldet:
        if name not in soll:
            gruende.append(f"MCP tools/list nennt das zusätzliche Werkzeug {name}, das nicht im Vertrag steht")
    for name, w in soll.items():
        if name not in gemeldet:
            continue
        schema = gemeldet[name].get("inputSchema")
        pflicht = schema.get("required") if isinstance(schema, dict) else None
        erwartet = sorted(p["name"] for p in w.get("parameter") or [] if p.get("pflicht"))
        liste_ = pflicht if isinstance(pflicht, list) else []
        if any(not isinstance(x, str) for x in liste_):
            gruende.append(f"MCP tools/list: required von {name} enthält Einträge, die kein Text sind")
        elif set(liste_) != set(erwartet):
            gruende.append(f"MCP tools/list: required von {name} ist {sorted(set(liste_))}, erwartet {erwartet}")
    return gruende

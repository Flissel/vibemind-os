"""Misst, welche lokalen Dienste des PCs ohne Schluessel antworten. Laeuft in der Distro, nur lesend.

Eingabe (stdin): je Zeile ein Port. Ausgabe: je Port eine JSON-Zeile. Es gehen nur GET-Anfragen ohne Anmeldung hinaus;
Inhalte werden nicht ausgegeben, nur Status, Art, Groesse und der Name aus Seitentitel oder Schnittstellen-Beschreibung.
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import sys

PFADE = ("/", "/health", "/healthz", "/openapi.json", "/api/tags", "/v1/models", "/json/version", "/system_stats",
         "/collections", "/api/health", "/mcp")
FRIST = 10.0


class Stumm(Exception):
    """Die Gegenstelle nimmt die Verbindung an, antwortet aber nicht in der Frist. Das sagt nichts ueber Schluessel."""


def hole(adresse: str, port: int, pfad: str) -> dict | None:
    """Eine GET-Anfrage. None, wenn die Gegenstelle kein HTTP spricht oder nicht antwortet."""
    verbindung = http.client.HTTPConnection(adresse, port, timeout=FRIST)
    try:
        verbindung.request("GET", pfad, headers={"Accept": "*/*", "Connection": "close"})
        antwort = verbindung.getresponse()
        try:
            rumpf = antwort.read(200_000)
        except (OSError, http.client.HTTPException):  # offener Ereignisstrom: der Status zaehlt trotzdem
            rumpf = b""
    except TimeoutError:
        raise Stumm from None
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        verbindung.close()
    return {"pfad": pfad, "status": antwort.status, "art": (antwort.getheader("Content-Type") or "").split(";")[0],
            "bytes": len(rumpf), "name": name_aus(rumpf)}


def name_aus(rumpf: bytes) -> str:
    """Seitentitel oder Name samt Zahl der Wege aus einer OpenAPI-Beschreibung, sonst leer."""
    text = rumpf.decode("utf-8", "replace")
    try:
        daten = json.loads(text)
    except ValueError:
        treffer = re.search(r"<title[^>]*>([^<]{1,80})", text, re.I)
        return treffer.group(1).strip() if treffer else ""
    if isinstance(daten, dict) and isinstance(daten.get("paths"), dict):
        titel = daten.get("info", {}).get("title", "") if isinstance(daten.get("info"), dict) else ""
        return f"{titel} ({len(daten['paths'])} Wege)"
    return ""


def urteil(antworten: list[dict]) -> str:
    """offen: liefert ohne Schluessel Inhalt. schluessel: weist ab. unklar: HTTP, aber kein geprobter Weg sagt es."""
    if any(200 <= a["status"] < 300 for a in antworten if a["pfad"] not in ("/health", "/healthz", "/api/health")):
        return "offen"
    if any(a["status"] in (401, 403) for a in antworten):
        return "schluessel"
    if any(200 <= a["status"] < 300 for a in antworten):
        return "nur Lebenszeichen"
    return "unklar"


def messe(port: int, adresse: str = "127.0.0.1") -> dict:
    try:
        with socket.create_connection((adresse, port), FRIST) as s:
            s.settimeout(1.0)
            try:
                gruss = s.recv(64)
            except OSError:
                gruss = b""
    except OSError:
        return {"port": port, "urteil": "nicht erreichbar", "antworten": []}
    if gruss:
        return {"port": port, "urteil": "kein HTTP, meldet sich selbst", "antworten": []}
    antworten = []
    try:
        for pfad in PFADE:
            antwort = hole(adresse, port, pfad)
            if antwort is None and not antworten:
                return {"port": port, "urteil": "kein HTTP", "antworten": []}
            if antwort:
                antworten.append(antwort)
    except Stumm:
        # Was bis dahin offen war, bleibt offen. Alles andere ist ungemessen und darf nicht harmlos aussehen.
        stand = urteil(antworten)
        return {"port": port, "urteil": "offen" if stand == "offen" else "antwortet nicht", "antworten": antworten}
    return {"port": port, "urteil": urteil(antworten), "antworten": antworten}


def main() -> int:
    ports = sorted({int(z) for z in sys.stdin.read().split() if z.isdigit()})
    for port in ports:  # nacheinander: alle zugleich holte bei knappem Speicher alle Dienste auf einmal von der Platte
        print(json.dumps(messe(port), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

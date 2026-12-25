"""Probe fuer den Container rowboat-vorbilder (README, Abschnitt "Container-Test am PC").

Laeuft im Container, kommt aber nicht ins Abbild: PowerShell reicht die Datei per Standardeingabe weiter,
``Get-Content <diese Datei> -Raw | docker exec -i vorbilder-probe python3 - <schritt>``. Darum nur Standardbibliothek
und nur ASCII. Port, Ordner und Marken nimmt sie aus der Umgebung des Containers, den Dienstschluessel aus der Datei in
``VORBILDER_ZUGANG_DATEI``; sie gibt ihn nie aus. Der Dienst arbeitet zustandslos (``stateless_http``), ``tools/list``
und ``tools/call`` gehen ohne ``initialize``.

Schritte:
  speicher        freier Speicher der Docker-VM; braucht den Dienst nicht, laeuft in jedem Python-Abbild
  grund           Gesundheit 200, ohne Schluessel 401, fuenf Werkzeuge, Suche "nicht eingerichtet", Liste leer mit Hinweis
  verschachtelt   nach tief verschachtelter zustand.json: beiseitegelegt, Hinweis auf der Seite, der Dienst haelt an
  nicht-beiseite  bei nur lesend eingehaengter Ablage: eigener Satz, die Datei bleibt liegen, Hinweis auf der Seite

Rueckgabe 0, wenn alles stimmt, 1 bei einer Abweichung, 2 bei falschem Aufruf.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Mapping

WERKZEUGE = ["vorbilder_suchen", "vorbilder_eintragen", "vorbilder_liste", "vorbild_waehlen", "vorbild_abwaehlen"]
NICHT_EINGERICHTET = "Die YouTube-Suche ist noch nicht eingerichtet."
BESCHAEDIGT = "Die Datenablage ist besch\u00e4digt und wurde beiseitegelegt."
NICHT_BEISEITE = "Die Datenablage ist besch\u00e4digt und lie\u00df sich nicht beiseitelegen."
SCHADEN = "Achtung: Die Datenablage ist besch\u00e4digt. Die Suche steht, bis jemand sie wiederherstellt."
WARTEN_S = 20                                        # so lange darf der Dienst nach dem Start brauchen

Senden = Callable[[str, str, dict, "bytes | None"], "tuple[int, bytes]"]   # Methode, Pfad, Koepfe, Koerper


def http_senden(port: int) -> Senden:
    """Anfragen an 127.0.0.1 im Container, ohne Proxy; ein Fehlerstatus kommt als Status zurueck, nicht als Ausnahme."""
    oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def senden(methode: str, pfad: str, koepfe: dict, koerper: bytes | None) -> tuple[int, bytes]:
        anfrage = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}", data=koerper, headers=koepfe,
                                         method=methode)
        try:
            with oeffner.open(anfrage, timeout=10) as antwort:
                return antwort.status, antwort.read()
        except urllib.error.HTTPError as fehler:
            return fehler.code, fehler.read()

    return senden


class Probe:
    def __init__(self, senden: Senden, umgebung: Mapping[str, str]) -> None:
        self._senden = senden
        self._zugang = Path(umgebung["VORBILDER_ZUGANG_DATEI"]).read_text(encoding="utf-8").strip()
        self.seiten, self.ablage = Path(umgebung["SEITEN_ORDNER"]), Path(umgebung["ABLAGE_ORDNER"])
        marken = [t.partition("=")[0].strip() for t in (umgebung.get("VORBILDER_MARKEN") or "").split(";") if t.strip()]
        if not self._zugang or not marken:
            raise ValueError("Zugangswert oder Marke fehlt")
        self.marke = marken[0]
        self.abweichungen: list[str] = []
        self._nr = 0

    def pruefe(self, gilt: bool, was: str) -> None:
        if self._zugang:
            was = was.replace(self._zugang, "***")
        print(("ok          " if gilt else "ABWEICHUNG  ") + was)
        if not gilt:
            self.abweichungen.append(was)

    def gesund(self) -> tuple[int, bytes]:
        """``GET /health``; bis ``WARTEN_S`` wird gewartet, falls der Dienst noch startet."""
        ende = time.monotonic() + WARTEN_S
        while True:
            try:
                return self._senden("GET", "/health", {}, None)
            except OSError:
                if time.monotonic() >= ende:
                    return 0, b""
                time.sleep(0.5)

    def mcp(self, methode: str, params: dict, anmelden: bool = True) -> tuple[int, object]:
        self._nr += 1
        koepfe = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if anmelden:
            koepfe["Authorization"] = f"Bearer {self._zugang}"
        koerper = json.dumps({"jsonrpc": "2.0", "id": self._nr, "method": methode, "params": params}).encode()
        status, roh = self._senden("POST", "/mcp", koepfe, koerper)
        try:
            return status, json.loads(roh)
        except ValueError:
            return status, None

    def werkzeug(self, name: str, **argumente: object) -> object:
        """Was das Werkzeug zurueckgibt (das JSON im ersten Textteil), sonst ``None``."""
        _, daten = self.mcp("tools/call", {"name": name, "arguments": argumente})
        try:
            return json.loads(daten["result"]["content"][0]["text"])
        except (TypeError, KeyError, IndexError, ValueError):
            return None

    def schaden_auf_der_seite(self) -> bool:
        try:
            zeilen = (self.seiten / f"{self.marke}.md").read_bytes().decode("utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            return False
        return SCHADEN in zeilen


def kurz(wert: object) -> str:
    return json.dumps(wert, ensure_ascii=True)[:200]


# --- Schritte -------------------------------------------------------------------------------------------------

def grund(p: Probe) -> None:
    status, roh = p.gesund()
    p.pruefe(status == 200 and roh.strip() == b'{"status":"ok"}', f"GET /health antwortet 200 (kam {status})")
    status, _ = p.mcp("tools/list", {}, anmelden=False)
    p.pruefe(status == 401, f"/mcp ohne Schluessel 401 (kam {status})")
    status, daten = p.mcp("tools/list", {})
    try:
        namen = [t["name"] for t in daten["result"]["tools"]]
    except (TypeError, KeyError):
        namen = None
    p.pruefe(namen == WERKZEUGE, f"fuenf Werkzeuge (kam {status}, {kurz(namen)})")
    antwort = p.werkzeug("vorbilder_suchen")
    p.pruefe(antwort == {"fehler": NICHT_EINGERICHTET}, f"Suche meldet 'nicht eingerichtet' (kam {kurz(antwort)})")
    antwort = p.werkzeug("vorbilder_liste", marke=p.marke)
    leer = isinstance(antwort, dict) and antwort.get("eintraege") == [] and bool(antwort.get("hinweis"))
    p.pruefe(leer, f"Liste von {p.marke} leer mit Hinweis (kam {kurz(antwort)})")


def verschachtelt(p: Probe) -> None:
    for name, argumente in (("vorbilder_liste", {"marke": p.marke}), ("vorbilder_suchen", {})):
        antwort = p.werkzeug(name, **argumente)
        p.pruefe(antwort == {"fehler": BESCHAEDIGT}, f"{name} meldet 'beiseitegelegt' (kam {kurz(antwort)})")
    p.pruefe(p.schaden_auf_der_seite(), f"Hinweis oben auf der Seite {p.marke}.md")
    namen = sorted(os.listdir(p.ablage))
    beiseite = [n for n in namen if n.startswith("zustand.json.beschaedigt-")]
    p.pruefe("zustand.json" not in namen and len(beiseite) == 1, f"zustand.json liegt beiseite (Ablage: {kurz(namen)})")


def nicht_beiseite(p: Probe) -> None:
    vorher_namen = sorted(os.listdir(p.ablage))
    try:
        vorher = (p.ablage / "zustand.json").read_bytes()
    except OSError:
        vorher = None
    p.pruefe(vorher is not None, "zustand.json liegt in der Ablage (vor dem Start von Hand verdorben)")
    antwort = p.werkzeug("vorbilder_liste", marke=p.marke)
    p.pruefe(antwort == {"fehler": NICHT_BEISEITE}, f"Liste meldet 'nicht beiseitelegen' (kam {kurz(antwort)})")
    p.pruefe(p.schaden_auf_der_seite(), f"Hinweis oben auf der Seite {p.marke}.md")
    try:
        nachher = (p.ablage / "zustand.json").read_bytes()
    except OSError:
        nachher = None
    nachher_namen = sorted(os.listdir(p.ablage))
    p.pruefe(vorher is not None and nachher == vorher and nachher_namen == vorher_namen,
             f"zustand.json bleibt unveraendert liegen (Ablage: {kurz(nachher_namen)})")


SCHRITTE: dict[str, Callable[[Probe], None]] = {"grund": grund, "verschachtelt": verschachtelt,
                                                 "nicht-beiseite": nicht_beiseite}


def speicher() -> int:
    """MemAvailable aus /proc/meminfo: Im Container zeigt das den Speicher der Docker-VM, nicht die Grenze des Containers."""
    werte = dict(re.findall(r"^(\w+):\s+(\d+) kB$", Path("/proc/meminfo").read_text(encoding="ascii"), re.M))
    print(f"{int(werte['MemAvailable']) // 1024} MB frei von {int(werte['MemTotal']) // 1024} MB")
    return 0


def main(argv: list[str], umgebung: Mapping[str, str] = os.environ, senden: Senden | None = None) -> int:
    schritt = argv[0] if argv else ""
    if schritt == "speicher":
        return speicher()
    if schritt not in SCHRITTE:
        print(f"Aufruf: python3 - speicher|{'|'.join(SCHRITTE)}", file=sys.stderr)
        return 2
    try:
        p = Probe(senden or http_senden(int(umgebung.get("VORBILDER_PORT") or 8161)), umgebung)
    except (OSError, KeyError, ValueError) as fehler:
        print(f"ABWEICHUNG  Umgebung des Containers unvollstaendig ({type(fehler).__name__})")
        return 1
    try:
        SCHRITTE[schritt](p)
    except Exception as fehler:  # noqa: BLE001 - die Probe soll immer mit einem Ergebnis enden
        p.pruefe(False, f"Probe abgebrochen ({type(fehler).__name__})")
    print("Ergebnis: " + (f"{len(p.abweichungen)} Abweichung(en)" if p.abweichungen else "alles wie erwartet"))
    return 1 if p.abweichungen else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

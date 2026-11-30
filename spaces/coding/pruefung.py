"""Testlauf des app-tester: Nachricht ans Gateway, Befund aus dem Volumen holen, Fehlerbericht.

Der Agent ``app-tester`` (coding-claw) bedient die App der Vorschau ueber die Werkzeuge der
pruefhand wie ein Nutzer und legt am Ende genau einen Befund ab (``befund_abgeben``). Dieses
Modul stoesst einen Lauf an (``testen``), holt den Befund per ``docker cp`` aus dem Volumen
``project-space-pruefung`` und prueft seine Form mit derselben Regel wie die Hand
(``_pruefe_befund``). Fehlt der Befund oder ist er kaputt, ist das Ergebnis rot und
unvollstaendig; nie "gruen aus Mangel an Beweisen".

Der Token des Gateways kommt nur aus ``CODING_CLAW_GATEWAY_TOKEN`` und wird nie geloggt.
Kein Netz, kein Docker beim Import; alles Aeussere ist als Argument austauschbar.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from spaces.coding import vorschau
# hand.py importiert playwright erst beim ersten Verbinden, hier reicht die Pruefregel.
from spaces.coding.pruefhand.hand import _pruefe_befund

logger = logging.getLogger("coding.pruefung")

GRENZE_S = 600       # laengste Zeit fuer einen Testlauf (HTTP-Zeitgrenze)
RUNDEN_MAX = 3       # Testrunden je Auftrag
WARTEN_S = 1800      # so lange wartet der Dienst auf einen Lauf, bevor er aufgibt
BERICHT_MAX = 4000   # bleibt unter vibe.SATZ_MAX

GATEWAY = "http://127.0.0.1:18990"
MODELL = "openclaw/app-tester"
AGENT = "app-tester"
CONTAINER = "coding-pruefhand"
ABLAGE = "/pruefung"
TOKEN_VARIABLE = "CODING_CLAW_GATEWAY_TOKEN"
TAGESGRENZE_VARIABLE = "CODING_AUTOTEST_TAGESGRENZE"
TAGESGRENZE_VORGABE = 10


class PruefFehler(Exception):
    """Der Testlauf kam nicht zustande (Gateway, Agent oder Token)."""


def tagesgrenze() -> int:
    """Testlaeufe pro Tag, aus der Umgebung; Vorgabe 10. Unlesbares oder Negatives gibt die Vorgabe."""
    try:
        wert = int(os.environ.get(TAGESGRENZE_VARIABLE, "").strip())
    except ValueError:
        return TAGESGRENZE_VORGABE
    return wert if wert >= 0 else TAGESGRENZE_VORGABE


def _nachricht(auftrag: Dict[str, Any], runde: int, rote: List[str]) -> str:
    pakete = [str(p.get("titel") or p.get("paket") or "") for p in auftrag.get("pakete") or [] if isinstance(p, dict)]
    zeilen = [
        f"Teste die App des Auftrags \"{auftrag.get('titel', '')}\" (Runde {runde} von {RUNDEN_MAX}).",
        "Bediene die App in der Vorschau wie ein Nutzer, nur mit deinen Werkzeugen.",
        "Pruefe jede Funktion, die der Auftrag und seine Arbeitspakete verlangen.",
    ]
    aufgabe = str(auftrag.get("aufgabe") or "").strip()
    if aufgabe:
        zeilen.append(f"Aufgabe: {aufgabe[:1000]}")
    if pakete:
        zeilen.append("Arbeitspakete: " + "; ".join(p for p in pakete if p))
    if rote:
        zeilen.append("In der vorigen Runde waren diese Funktionen rot, teste sie zuerst erneut: " + "; ".join(rote))
    zeilen.append("Gib am Ende genau einmal den Befund mit befund_abgeben ab, mit Beleg (Schritte und Screenshot) "
                  "fuer jede bestandene Funktion.")
    return "\n".join(zeilen)


def _gateway(nachricht: str, sitzung: str) -> None:
    """Prueft, dass der Agent im Gateway bekannt ist, und stoesst dann den Lauf an. Die Antwort wird verworfen:
    der Befund kommt aus dem Volumen, nicht aus dem Text des Agenten."""
    token = os.environ.get(TOKEN_VARIABLE, "").strip()
    if not token:
        raise PruefFehler(f"{TOKEN_VARIABLE} ist nicht gesetzt")
    kopf = {"Authorization": f"Bearer {token}"}
    try:
        anfrage = urllib.request.Request(GATEWAY + "/v1/models", headers=kopf, method="GET")
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            modelle = json.loads(antwort.read().decode("utf-8", "replace"))
        ids = {m.get("id") for m in modelle.get("data") or [] if isinstance(m, dict)}
    except (urllib.error.URLError, OSError, ValueError, AttributeError) as e:
        raise PruefFehler(f"Gateway nicht erreichbar ({type(e).__name__})") from e
    if MODELL not in ids:
        raise PruefFehler(f"Agent {MODELL} fehlt im Gateway")
    koerper = json.dumps({"model": MODELL, "messages": [{"role": "user", "content": nachricht}]}).encode("utf-8")
    post = urllib.request.Request(
        GATEWAY + "/v1/chat/completions", data=koerper, method="POST",
        headers={**kopf, "Content-Type": "application/json",
                 "x-openclaw-session-key": f"agent:{AGENT}:{sitzung}"})
    try:
        with urllib.request.urlopen(post, timeout=GRENZE_S) as antwort:
            antwort.read()
    except (urllib.error.URLError, OSError) as e:
        raise PruefFehler(f"Testlauf nicht abgeschlossen ({type(e).__name__})") from e


def _befund_holen(auftrag: Dict[str, Any], runde: int,
                  ausfuehren: Callable[..., Any] = subprocess.run) -> Optional[Dict[str, Any]]:
    """Kopiert den Inhalt des Volumens nach ``<projektordner>/pruefung/runde-<n>/``, liest ``befund.json``
    und raeumt danach im Volumen auf (nur Befund und Screenshots, damit die naechste Runde sauber beginnt).
    Jeder Fehler gibt None."""
    ziel = Path(str(auftrag["projektordner"])) / "pruefung" / f"runde-{runde}"
    try:
        ziel.mkdir(parents=True, exist_ok=True)
        kopie = vorschau._docker(["docker", "cp", f"{CONTAINER}:{ABLAGE}/.", str(ziel)], ausfuehren,
                                 capture_output=True, text=True, timeout=120)
        if kopie.returncode != 0:
            logger.warning("docker cp aus %s scheiterte (Code %s)", CONTAINER, kopie.returncode)
            return None
        datei = ziel / "befund.json"
        befund = json.loads(datei.read_text(encoding="utf-8")) if datei.is_file() else None
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        logger.warning("Befund nicht lesbar (%s)", type(e).__name__)
        return None
    try:
        # feste Pfade, kein Verzeichnis geloescht: nur die Dateien, die die Hand dort ablegt
        vorschau._docker(["docker", "exec", CONTAINER, "sh", "-c", f"rm -f {ABLAGE}/befund.json {ABLAGE}/*.png"],
                         ausfuehren, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("Aufraeumen im Volumen scheiterte (%s)", type(e).__name__)
    return befund if isinstance(befund, dict) else None


def _unvollstaendig(grund: str) -> Dict[str, Any]:
    return {"gesamt": "rot", "unvollstaendig": True, "grund": grund}


def testen(auftrag: Dict[str, Any], runde: int, rote: List[str],
           rufen: Callable[[str, str], Any] = _gateway,
           holen: Callable[[Dict[str, Any], int], Optional[Dict[str, Any]]] = _befund_holen) -> Dict[str, Any]:
    """Eine Testrunde. Liefert den geprueften Befund oder ein rotes, unvollstaendiges Ergebnis mit Grund.

    Scheitert der Aufruf (auch durch Zeitgrenze), wird trotzdem nach einem Befund geschaut: der Agent kann
    ihn abgelegt haben, bevor die Antwort ausblieb. Gibt es keinen, gilt der Grund des Aufrufs."""
    sitzung = f"c-{auftrag['id']}-r{runde}"
    aufruf_fehler = ""
    try:
        rufen(_nachricht(auftrag, runde, rote), sitzung)
    except PruefFehler as e:
        aufruf_fehler = str(e)
        logger.warning("Testlauf %s: %s", sitzung, aufruf_fehler)
    befund = holen(auftrag, runde)
    if befund is None:
        return _unvollstaendig(aufruf_fehler or f"Kein Befund innerhalb der Grenze von {GRENZE_S} s abgegeben")
    kennung = _pruefe_befund(befund)
    if kennung:
        return _unvollstaendig(f"Befund unvollständig: {kennung}")
    return befund


def _kuerzen(text: str, n: int) -> str:
    return text if len(text) <= n else text[: max(0, n - 1)].rstrip() + "…"


def fehlerbericht(urteil: Optional[Dict[str, Any]], befund: Optional[Dict[str, Any]]) -> str:
    """Nur Belegtes: Gruende des Urteils, rote Funktionen mit Fehler und Schritten, Konsole und Netz aus dem Befund.
    Hoechstens ``BERICHT_MAX`` Zeichen."""
    teile: List[str] = []
    if isinstance(urteil, dict):
        for g in urteil.get("gruende") or []:
            teile.append(f"- {_kuerzen(str(g), 400)}")
    if isinstance(befund, dict):
        if befund.get("grund"):
            teile.append(f"- {_kuerzen(str(befund['grund']), 400)}")
        for f in befund.get("funktionen") or []:
            if not isinstance(f, dict) or f.get("ergebnis") == "bestanden":
                continue
            zeile = f"- Funktion \"{_kuerzen(str(f.get('name', '')), 120)}\" ist {f.get('ergebnis', 'rot')}"
            if f.get("fehler"):
                zeile += f": {_kuerzen(str(f['fehler']), 400)}"
            schritte = [str(s) for s in f.get("schritte") or []]
            if schritte:
                zeile += " (Schritte: " + _kuerzen("; ".join(schritte), 300) + ")"
            teile.append(zeile)
        for art, titel in (("konsole", "Konsole"), ("netz", "Netz")):
            for eintrag in (befund.get(art) or [])[:10]:
                teile.append(f"- {titel}: {_kuerzen(str(eintrag), 300)}")
    return _kuerzen("\n".join(teile), BERICHT_MAX)

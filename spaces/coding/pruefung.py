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
import re
import secrets
import http.client
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from spaces.coding import vorschau
# hand.py importiert playwright erst beim ersten Verbinden, hier reicht die Pruefregel.
from spaces.coding.pruefhand.hand import _pruefe_befund
from spaces.coding import prozess as prozesse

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
LEEREN_BEFEHL = "rm -f /pruefung/befund.json /pruefung/*.png && touch /pruefung/.neu"
TOKEN_VARIABLE = "CODING_CLAW_GATEWAY_TOKEN"
TAGESGRENZE_VARIABLE = "CODING_AUTOTEST_TAGESGRENZE"
TAGESGRENZE_VORGABE = 10
# Eine Funktion, die der Tester nicht pruefen konnte (etwa Aufrufe aufgebraucht), ist kein Fehler der App: sie
# kommt als rot mit diesem Anfang im Fehlertext (die Form des Befunds kennt kein eigenes Ergebnis dafuer) oder
# kuenftig als Ergebnis "nicht_geprueft".
NICHT_GEPRUEFT_ANFANG = "Nicht geprüft"
_NICHT_GEPRUEFT_ANFAENGE = ("nicht geprüft", "nicht geprueft", "nicht_geprueft")


class PruefFehler(Exception):
    """Der Testlauf kam nicht zustande (Gateway, Agent oder Token).

    ``gestartet`` sagt, ob der Lauf schon angestossen war (Fehler beim POST, etwa die Zeitgrenze). Nur dann
    kann ein Befund aus genau diesem Lauf im Volumen liegen."""

    def __init__(self, grund: str, gestartet: bool = False) -> None:
        super().__init__(grund)
        self.gestartet = gestartet


class InfrastrukturFehler(Exception):
    """Der Befund liess sich wegen der Umgebung nicht holen (docker cp oder docker selbst scheiterte).

    Anders als "der Agent hat nichts abgelegt": hier sagt der Fehler nichts ueber die App."""


def tagesgrenze() -> int:
    """Testlaeufe pro Tag, aus der Umgebung; Vorgabe 10. Unlesbares oder Negatives gibt die Vorgabe."""
    try:
        wert = int(os.environ.get(TAGESGRENZE_VARIABLE, "").strip())
    except ValueError:
        return TAGESGRENZE_VORGABE
    return wert if wert >= 0 else TAGESGRENZE_VORGABE


def hand_grenze() -> int:
    """Grenze der Werkzeugaufrufe je Testlauf, wie die Hand sie zaehlt."""
    from spaces.coding.pruefhand.hand import GRENZE
    return GRENZE


SERVER_DATEI = "src/server.js"
SERVER_MAX = 256 * 1024
WEGE_MAX = 40
# Nur einfache Wege und Namen: was aus der erzeugten Datei in die Nachricht geht, kann keine Anweisung tragen.
_WEG = re.compile(r"""['"`](/(?:api(?:/[A-Za-z0-9_.:{}\-]*)*|health))(?=[?'"`])""")
_PARAMETER = re.compile(r"""searchParams\.get\(\s*['"`]([A-Za-z_][A-Za-z0-9_]{0,40})['"`]""")


VERTRAG_DATEI = "space.vertrag.json"
_METHODEN = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Ein Weg aus dem Vertrag: nur /api/... aus einfachen Zeichen, Platzhalter als {name}.
_VERTRAG_WEG = re.compile(r"/api(?:/[A-Za-z0-9_.\-]+|/\{[A-Za-z_][A-Za-z0-9_]{0,40}\})*")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")


def _lesen(datei: Path) -> Optional[str]:
    """Eine erzeugte Datei als Text, nur wenn sie eine echte, kleine Datei ist."""
    try:
        if not datei.is_file() or datei.is_symlink() or datei.stat().st_size > SERVER_MAX:
            return None
        return datei.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _aus_vertrag(ziel: Path) -> Tuple[List[str], List[str]]:
    """Wege (``GET /api/...``) und Parameter aus ``space.vertrag.json``: bei Spaces verbindlich, auch wenn der
    Server seine Wege nach Pfadstuecken prueft und sie in src/server.js nicht als Text stehen."""
    text = _lesen(ziel / VERTRAG_DATEI)
    try:
        vertrag = json.loads(text) if text else None
    except ValueError:
        return [], []
    faehigkeiten = vertrag.get("capabilities") if isinstance(vertrag, dict) else None
    wege: List[str] = []
    parameter: List[str] = []
    for f in faehigkeiten if isinstance(faehigkeiten, list) else []:
        if not isinstance(f, dict):
            continue
        methode, pfad = str(f.get("methode") or "").upper(), f.get("pfad")
        if methode in _METHODEN and isinstance(pfad, str) and _VERTRAG_WEG.fullmatch(pfad):
            wege.append(f"{methode} {pfad}")
        for angabe in f.get("parameter") or []:
            name = angabe.get("name") if isinstance(angabe, dict) else None
            if isinstance(name, str) and _NAME.fullmatch(name) and "{" + name + "}" not in str(pfad):
                parameter.append(name)
    return wege, parameter


def schnittstelle(auftrag: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Wege und Abfrageparameter der App, ohne Doppelte: zuerst aus dem Space-Vertrag, dann ``/api/...`` und
    ``/health`` als Text aus ``src/server.js``.

    Damit der Tester den Weg hinter einem Download nicht raten muss (geratene Wege kosten Aufrufe). Fehlt beides
    oder ist es unlesbar oder zu gross: zwei leere Listen."""
    if not auftrag.get("zielordner"):
        return [], []
    ziel = Path(str(auftrag["zielordner"]))
    wege, parameter = _aus_vertrag(ziel)
    quelle = _lesen(ziel / SERVER_DATEI) or ""
    bekannt = {w.split(" ", 1)[-1] for w in wege}
    for m in _WEG.finditer(quelle):
        weg = m.group(1).rstrip("/") or "/"
        if weg != "/api" and weg not in bekannt:
            wege.append(weg)
            bekannt.add(weg)
    parameter += [m.group(1) for m in _PARAMETER.finditer(quelle)]
    return list(dict.fromkeys(wege))[:WEGE_MAX], list(dict.fromkeys(parameter))[:WEGE_MAX]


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
    zeilen.append(f"Du hast hoechstens {hand_grenze()} Werkzeugaufrufe; teile sie auf alle Funktionen auf. Auswahllisten "
                  "bedienst du mit auswaehlen. Den Befund kannst du auch danach noch abgeben. Eine Funktion, die du "
                  f"nicht pruefen konntest (etwa weil die Aufrufe aufgebraucht sind), gibst du als rot an, und ihr "
                  f"fehler beginnt mit \"{NICHT_GEPRUEFT_ANFANG}:\" und dem Grund. Rot ohne diesen Anfang heisst: "
                  "die Funktion ist kaputt.")
    zeilen.append("Den Server kannst du nicht neu starten. Verlangt die Aufgabe, dass Daten einen Neustart ueberstehen, "
                  "pruefe, dass sie ein Neuladen der Seite ueberstehen, und werte die Funktion danach. Einen Download "
                  "kannst du im Browser nicht lesen: klicke den Knopf einmal, oeffne dann den Weg der Schnittstelle "
                  "dahinter mit oeffnen und lies den Inhalt mit text(\"body\"). Lege vorher die Daten an, die er "
                  "enthalten soll. Pruefe Downloads nicht zuletzt, damit dir die Aufrufe dafuer nicht fehlen. "
                  "Fehlt dir ein Weg, oeffne GET /api: dort listet die App alle Wege ihrer Schnittstelle.")
    wege, parameter = schnittstelle(auftrag)
    if wege:
        zeilen.append("Wege der Schnittstelle laut Vertrag und src/server.js (rate keine anderen): " + ", ".join(wege)
                      + (". Abfrageparameter: " + ", ".join(parameter) if parameter else "") + ".")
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
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError, AttributeError, TypeError) as e:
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
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        raise PruefFehler(f"Testlauf nicht abgeschlossen ({type(e).__name__})", gestartet=True) from e


# Erreicht die Hand den Browser der Sandbox (CDP-Weiterleitung 9223) und lauscht ihr MCP-Server? Nur TCP: Chromium
# lehnt HTTP mit einem Host ausser IP/localhost ab. Feste Zeichenkette, keine Werte von aussen.
VORPRUEF_BEFEHL = ("import socket; socket.create_connection(('project-space-vorschau', 9223), 5).close(); "
                   "socket.create_connection(('127.0.0.1', 8790), 5).close()")


def _umgebung_pruefen(ausfuehren: Callable[..., Any] = prozesse.run) -> Optional[str]:
    """None, wenn die Hand Browser und eigenen Server erreicht; sonst der Grund (Fehler der Umgebung, kein App-Fehler)."""
    try:
        r = vorschau._docker(["docker", "exec", CONTAINER, "python", "-c", VORPRUEF_BEFEHL],
                             ausfuehren, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return f"Die Pruefhand ist nicht erreichbar ({type(e).__name__})"
    if r.returncode != 0:
        return "Die Pruefhand erreicht den Browser der Sandbox nicht (CDP 9223) oder ihr Server laeuft nicht"
    return None


def _volumen_leeren(ausfuehren: Callable[..., Any] = prozesse.run) -> bool:
    """Loescht Befund und Screenshots im Volumen (feste Pfade, kein Verzeichnis) und legt die Marke ``.neu`` ab:
    die Pruefhand beginnt beim naechsten Aufruf einen frischen Lauf (Zaehler, Puffer, Nummern). True nur bei Erfolg."""
    try:
        r = vorschau._docker(["docker", "exec", CONTAINER, "sh", "-c", LEEREN_BEFEHL],
                             ausfuehren, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("Aufraeumen im Volumen scheiterte (%s)", type(e).__name__)
        return False
    if r.returncode != 0:
        logger.warning("Aufraeumen im Volumen scheiterte (Code %s)", r.returncode)
        return False
    return True


def _befund_holen(auftrag: Dict[str, Any], runde: int,
                  ausfuehren: Callable[..., Any] = prozesse.run) -> Optional[Dict[str, Any]]:
    """Kopiert den Inhalt des Volumens nach ``<projektordner>/pruefung/runde-<n>/`` und liest ``befund.json``.
    Alte Dateien in diesem Rundenordner werden vorher entfernt (nur normale Dateien, nie Verzeichnisse oder
    Symlinks); nach jeder gelungenen Kopie wird das Volumen geleert, auch wenn der Befund kaputt ist, damit er
    nie in eine spaetere Runde rutscht. Gibt None, wenn kopiert wurde, aber kein brauchbarer Befund dalag (der
    Agent hat nichts abgegeben). Scheitert das Kopieren selbst, wirft es ``InfrastrukturFehler``."""
    ziel = Path(str(auftrag["projektordner"])) / "pruefung" / f"runde-{runde}"
    datei = ziel / "befund.json"
    try:
        ziel.mkdir(parents=True, exist_ok=True)
        for alt in ziel.iterdir():
            if alt.is_file() and not alt.is_symlink():
                alt.unlink()
        kopie = vorschau._docker(["docker", "cp", f"{CONTAINER}:{ABLAGE}/.", str(ziel)], ausfuehren,
                                 capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("Befund nicht kopierbar (%s)", type(e).__name__)
        raise InfrastrukturFehler(f"Befund liess sich nicht aus dem Volumen holen ({type(e).__name__})") from e
    if kopie.returncode != 0:
        logger.warning("docker cp aus %s scheiterte (Code %s)", CONTAINER, kopie.returncode)
        raise InfrastrukturFehler(f"Befund liess sich nicht aus dem Volumen holen (docker cp, Code {kopie.returncode})")
    try:
        befund = json.loads(datei.read_text(encoding="utf-8")) if datei.is_file() and not datei.is_symlink() else None
    except (OSError, ValueError) as e:
        logger.warning("Befund nicht lesbar (%s)", type(e).__name__)
        befund = None
    finally:
        _volumen_leeren(ausfuehren)
    return befund if isinstance(befund, dict) else None


def _unvollstaendig(grund: str, infrastruktur: bool = False) -> Dict[str, Any]:
    """Rotes, unvollstaendiges Ergebnis. ``infrastruktur``: der Test kam wegen der Umgebung nicht zustande
    (Volumen, Gateway, Agent, docker); das sagt nichts ueber die App und loest keine Reparatur aus."""
    ergebnis: Dict[str, Any] = {"gesamt": "rot", "unvollstaendig": True, "grund": grund}
    if infrastruktur:
        ergebnis["infrastruktur"] = True
    return ergebnis


def testen(auftrag: Dict[str, Any], runde: int, rote: List[str],
           rufen: Callable[[str, str], Any] = _gateway,
           holen: Callable[[Dict[str, Any], int], Optional[Dict[str, Any]]] = _befund_holen,
           leeren: Callable[[], bool] = _volumen_leeren,
           vorpruefen: Callable[[], Optional[str]] = _umgebung_pruefen) -> Dict[str, Any]:
    """Eine Testrunde. Liefert den geprueften Befund oder ein rotes, unvollstaendiges Ergebnis mit Grund.

    Vor dem Lauf wird das Volumen geleert; scheitert das, gibt es keinen Lauf (sonst koennte ein alter Befund
    als neuer gelten). Scheitert der Aufruf nach dem Anstossen (etwa die Zeitgrenze), wird trotzdem nach einem
    Befund geschaut: der Agent kann ihn abgelegt haben, bevor die Antwort ausblieb. Scheitert er vorher, wird
    kein Befund angenommen.

    Fehler der Umgebung (Ablage nicht leerbar, Hand erreicht Browser oder eigenen Server nicht, Gateway/Agent/Token
    fehlen, ``docker cp`` scheitert) kommen mit
    ``"infrastruktur": True`` zurueck; "Agent hat nichts oder Unbrauchbares abgegeben" ist ein gewoehnliches Rot.
    Der Sitzungsschluessel traegt ein kurzes Zufallsstueck, damit ein erneuter Test nie das alte Gespraech fortsetzt."""
    sitzung = f"c-{auftrag['id']}-r{runde}-{secrets.token_hex(3)}"
    if not leeren():
        return _unvollstaendig("Ablage der Pruefung liess sich vor dem Lauf nicht leeren", infrastruktur=True)
    grund = vorpruefen()
    if grund:
        return _unvollstaendig(grund, infrastruktur=True)
    aufruf_fehler = ""
    try:
        rufen(_nachricht(auftrag, runde, rote), sitzung)
    except PruefFehler as e:
        aufruf_fehler = str(e)
        logger.warning("Testlauf %s: %s", sitzung, aufruf_fehler)
        if not e.gestartet:
            return _unvollstaendig(aufruf_fehler, infrastruktur=True)
    try:
        befund = holen(auftrag, runde)
    except InfrastrukturFehler as e:
        return _unvollstaendig(str(e), infrastruktur=True)
    if befund is None:
        return _unvollstaendig(aufruf_fehler or f"Kein Befund innerhalb der Grenze von {GRENZE_S} s abgegeben")
    kennung = _pruefe_befund(befund)
    if kennung:
        return _unvollstaendig(f"Befund unvollständig: {kennung}")
    return befund


def _kuerzen(text: str, n: int) -> str:
    return text if len(text) <= n else text[: max(0, n - 1)].rstrip() + "…"


def nicht_geprueft(funktion: Any) -> bool:
    """Hat der Tester diese Funktion nicht geprueft (statt sie rot zu finden)? Nur fuer nicht bestandene."""
    if not isinstance(funktion, dict) or funktion.get("ergebnis") == "bestanden":
        return False
    if funktion.get("ergebnis") == "nicht_geprueft":
        return True
    return str(funktion.get("fehler") or "").strip().lower().startswith(_NICHT_GEPRUEFT_ANFAENGE)


def ungeprueft(befund: Optional[Dict[str, Any]]) -> List[str]:
    """Namen der Funktionen, die der Tester nicht pruefen konnte."""
    if not isinstance(befund, dict):
        return []
    return [str(f.get("name", "")) for f in befund.get("funktionen") or [] if nicht_geprueft(f)]


def fehlerbericht(urteil: Optional[Dict[str, Any]], befund: Optional[Dict[str, Any]]) -> str:
    """Nur Belegtes: Gruende des Urteils, rote Funktionen mit Fehler und Schritten, Konsole und Netz aus dem Befund.
    Hoechstens ``BERICHT_MAX`` Zeichen."""
    teile: List[str] = []
    if isinstance(urteil, dict):
        gruende = urteil.get("gruende")
        for g in gruende if isinstance(gruende, list) else ([gruende] if gruende else []):
            teile.append(f"- {_kuerzen(str(g), 400)}")
    if isinstance(befund, dict):
        if befund.get("grund"):
            teile.append(f"- {_kuerzen(str(befund['grund']), 400)}")
        for f in befund.get("funktionen") or []:
            # Nicht Gepruefte sind kein Fehler der App: nicht in den Bericht, den der Vibe-Coder reparieren soll.
            if not isinstance(f, dict) or f.get("ergebnis") == "bestanden" or nicht_geprueft(f):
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

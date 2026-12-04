"""Abnahme eines Auftrags der Engine: das letzte Tor, unabhaengig von ihrer Selbstauskunft.

Die Engine prueft nur ihre eigenen Tests. Ob ein Auftrag ``fertig`` heisst, entscheidet erst
diese Abnahme, nachdem der Erzeuger seinen Abschluss geschrieben hat:

1. Allgemein (fuer jeden Auftrag):
   - jede gemeldete Datei liegt im Zielordner, ``package.json`` ist lesbar;
   - es gibt mindestens eine Testdatei, und keine ist leer oder auskommentiert;
   - jede Testdatei laeuft einzeln (``node --test``): mindestens ein Test, keiner rot,
     keiner uebersprungen;
   - ``npm test`` endet mit 0;
   - eine App (``startbefehl``) startet und beantwortet ``GET /health`` mit 200.
2. Aufgabe: hat der Auftrag einen Pruefer (``pruefer``) und ist ein Pruefskript eingerichtet
   (``CODING_DIENST_PRUEFER``), laeuft ``python <skript> pruefen <pruefer> --ziel <zielordner>``
   und antwortet mit einer JSON-Zeile ``{"richtig": bool, "gruende": [...]}``.

Ausgang:
- ``fertig``: beides gruen.
- ``ungeprueft``: allgemein gruen, aber kein (lauffaehiger) Pruefer der Aufgabe; der Satz sagt, was fehlt.
- ``fehlgeschlagen``: eine Regel oder der Pruefer ist rot; der Satz nennt den Grund.

Nur Standardbibliothek. Der gebaute Code laeuft in Unterprozessen mit Zeitgrenze; bei
Zeitgrenze endet der ganze Prozessbaum. Er bekommt nie die Geheimnisse des Dienstes: App,
Testdateien und ``npm test`` laufen mit ``umgebung_fuer_app`` (ohne ``CODING_*``, Token, Schluessel ...);
nur das eigene Pruefskript der Aufgabe behaelt die Umgebung des Dienstes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from spaces.coding import space_form, space_mcp
from spaces.coding.pipeline import FEHLGESCHLAGEN, FERTIG, UNGEPRUEFT
from spaces.coding import prozess as prozesse

AUSLASSEN = {".git", "node_modules", "__pycache__", "coverage", ".venv"}
PRUEFER_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")

# Kommentare und Zeichenketten; Zeichenketten bleiben stehen, Kommentare fallen weg.
_KOMMENTARE = re.compile(r"(\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?\*/", re.S)
_TESTAUFRUF = re.compile(r"\b(test|it)\s*(\.\s*(only)\s*)?\(")
_TAP = re.compile(r"^# (tests|pass|fail|skipped|todo|cancelled) (\d+)\s*$", re.M)


class Zeitgrenze(Exception):
    pass


def _zahl(name: str, vorgabe: float) -> float:
    try:
        return float(os.environ.get(name, "") or vorgabe)
    except ValueError:
        return vorgabe


# Was erzeugter Code nie erben darf: Namen mit diesem Anfang oder mit diesem Teil (Gross/klein egal).
_GEHEIM_ANFANG = ("CODING_", "OPENFANG_", "ANTHROPIC_", "CLAUDE_")
_GEHEIM_TEIL = ("TOKEN", "SECRET", "PASSWORD", "PASSWORT", "SCHLUESSEL", "API_KEY")


def umgebung_fuer_app(zusatz: Dict[str, str]) -> Dict[str, str]:
    """Die Umgebung des Dienstes ohne seine Geheimnisse, ergaenzt um ``zusatz`` - fuer erzeugten Code."""
    umgebung = {name: wert for name, wert in os.environ.items()
                if not name.upper().startswith(_GEHEIM_ANFANG)
                and not any(teil in name.upper() for teil in _GEHEIM_TEIL)}
    umgebung.update(zusatz)
    return umgebung


def ausfuehren(befehl: List[str], ordner: Path, zeitgrenze_s: float,
               umgebung: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
    """Startet ``befehl`` ohne Eingabe; liefert (Code, Ausgabe). Bei Zeitgrenze endet der ganze Baum."""
    prozess = prozesse.Popen(  # noqa: S603 - feste Befehle, keine Shell
        befehl, cwd=str(ordner), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", env=umgebung)
    try:
        aus, _ = prozess.communicate(timeout=zeitgrenze_s)
        return prozess.returncode, aus or ""
    except subprocess.TimeoutExpired:
        _baum_beenden(prozess)
        raise Zeitgrenze(f"Zeitgrenze von {zeitgrenze_s:g} s überschritten") from None


def _baum_beenden(prozess: subprocess.Popen) -> None:
    if prozess.poll() is None:
        if os.name == "nt":
            prozesse.run(["taskkill", "/T", "/F", "/PID", str(prozess.pid)],  # noqa: S603, S607
                           capture_output=True, check=False)
        else:
            prozess.kill()
    try:
        prozess.communicate(timeout=10)
    except (subprocess.TimeoutExpired, ValueError):
        pass


def _node() -> str:
    return shutil.which("node") or "node"


def _npm() -> str:
    return shutil.which("npm.cmd") or shutil.which("npm") or "npm"


def _letzte(text: str, muster: Optional[re.Pattern] = None) -> str:
    zeilen = [z.strip() for z in text.splitlines() if z.strip()]
    if muster is not None:
        zeilen = [z for z in zeilen if muster.search(z)] or zeilen
    return zeilen[-1][:200] if zeilen else "ohne Ausgabe"


# ── Allgemeine Regeln ─────────────────────────────────────────────────────


def testdateien(ziel: Path) -> List[Path]:
    """Alle Testdateien (``*.test.js`` oder unter ``test/``), ohne node_modules und Pruefer-Helfer."""
    gefunden = []
    for pfad in sorted(ziel.rglob("*.js")):
        teile = pfad.relative_to(ziel).parts
        if not pfad.is_file() or AUSLASSEN.intersection(teile) or "_pruefer_" in pfad.name:
            continue
        if ".test." in pfad.name or "test" in teile[:-1] or "tests" in teile[:-1]:
            gefunden.append(pfad)
    return gefunden


def ohne_kommentare(text: str) -> str:
    return _KOMMENTARE.sub(lambda m: m.group(1) or "", text)


def hat_test(text: str) -> bool:
    """Ruft die Datei ausserhalb von Kommentaren ``test(`` oder ``it(`` auf?"""
    return bool(_TESTAUFRUF.search(ohne_kommentare(text)))


def testdatei_laufen(datei: Path, ziel: Path, zeitgrenze_s: float = 60) -> Optional[str]:
    """None, wenn die Datei einzeln gruen laeuft; sonst der Grund."""
    name = datei.relative_to(ziel).as_posix()
    try:
        code, aus = ausfuehren([_node(), "--test", "--test-reporter=tap", str(datei)], ziel, zeitgrenze_s,
                               umgebung_fuer_app({}))
    except Zeitgrenze as grenze:
        return f"Testdatei {name}: {grenze}"
    zahlen = {k: int(v) for k, v in _TAP.findall(aus)}
    if code != 0 or zahlen.get("fail", 0) or zahlen.get("cancelled", 0):
        return f"Testdatei {name} ist rot: {_letzte(aus, re.compile(r'not ok|Error|error'))}"
    if zahlen.get("pass", 0) < 1:
        return f"Testdatei {name}: kein Test ist gelaufen"
    if zahlen.get("skipped", 0) or zahlen.get("todo", 0):
        return f"Testdatei {name}: {zahlen.get('skipped', 0) + zahlen.get('todo', 0)} Test(s) übersprungen"
    return None


def _freier_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: ein 3xx bleibt als Status sichtbar (und fuehrt nie zu fremden Adressen)."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


# Ohne System-Proxy, ohne Weiterleitungen: die Abnahme spricht nur mit der eigenen App auf 127.0.0.1.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OhneWeiterleitung())


# Was das Gehirn von einer Antwort der Custom Spaces verlangt (brain/the_brain/core/custom_spaces.py).
MAX_ANTWORT = 64 * 1024
MAX_TIEFE = 32
ANTWORT_STATUS = (200, 201)


class Antwort(NamedTuple):
    """Was ein ``GET`` auf der eigenen App ergab. Die ersten beiden Felder sind Status und Content-Type;
    ``koerper`` ist auf ``MAX_ANTWORT + 1`` Bytes begrenzt (mehr heisst: zu gross)."""
    status: int
    art: str
    kodierung: str = ""
    koerper: bytes = b""


def _abrufen(port: int, weg: str) -> Antwort:
    """``GET weg`` auf der eigenen App; bei Verbindungsfehler ``Antwort(0, "")``."""
    try:
        with _OEFFNER.open(f"http://127.0.0.1:{port}{weg}", timeout=5) as antwort:  # noqa: S310
            return Antwort(int(antwort.status), str(antwort.headers.get("Content-Type") or ""),
                           str(antwort.headers.get("Content-Encoding") or ""), antwort.read(MAX_ANTWORT + 1))
    except urllib.error.HTTPError as fehler:
        return Antwort(int(fehler.code), "")
    except Exception:  # noqa: BLE001 - keine Verbindung, abgebrochene Antwort
        return Antwort(0, "")


def _senden(port: int, weg: str, koerper: Dict[str, Any], zeitgrenze_s: float,
            gesamtende: Optional[float] = None) -> Antwort:
    """``POST weg`` mit JSON-Koerper auf der eigenen App; bei Verbindungsfehler oder Zeitueberschreitung ``Antwort(0, "")``.

    ``zeitgrenze_s`` gilt fuer den ganzen Aufruf, nicht je Socket-Vorgang: der Koerper wird in Stuecken gelesen und
    nach jedem Stueck gegen die Frist des Aufrufs und gegen ``gesamtende`` (``time.monotonic()``) geprueft, damit ein
    Server, der tropfenweise antwortet, die Zeit nicht dehnt. Die Antwort ist auf ``MAX_ANTWORT + 1`` Bytes begrenzt."""
    ende = time.monotonic() + zeitgrenze_s
    if gesamtende is not None:
        ende = min(ende, gesamtende)
    if ende - time.monotonic() <= 0:
        return Antwort(0, "")
    anfrage = urllib.request.Request(f"http://127.0.0.1:{port}{weg}", data=json.dumps(koerper).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _OEFFNER.open(anfrage, timeout=max(0.1, ende - time.monotonic())) as antwort:  # noqa: S310
            teile: List[bytes] = []
            gelesen = 0
            while gelesen <= MAX_ANTWORT:
                if time.monotonic() >= ende:
                    return Antwort(0, "")
                stueck = antwort.read1(min(4096, MAX_ANTWORT + 1 - gelesen))   # kehrt mit dem ersten Stueck zurueck
                if not stueck:
                    break
                teile.append(stueck)
                gelesen += len(stueck)
            return Antwort(int(antwort.status), str(antwort.headers.get("Content-Type") or ""),
                           str(antwort.headers.get("Content-Encoding") or ""), b"".join(teile))
    except urllib.error.HTTPError as fehler:
        return Antwort(int(fehler.code), "")
    except Exception:  # noqa: BLE001 - keine Verbindung, Zeitueberschreitung, abgebrochene Antwort
        return Antwort(0, "")


def json_tiefe(wert: Any) -> int:
    """Verschachtelungstiefe eines geparsten JSON-Werts: ein Wert ohne Liste und Objekt hat Tiefe 0, eine
    flache Liste oder ein flaches Objekt Tiefe 1. Ohne Rekursion, damit auch tiefe Werte nichts sprengen."""
    tiefe = 0
    ebene = [wert] if isinstance(wert, (dict, list)) else []
    while ebene:
        tiefe += 1
        folge: List[Any] = []
        for w in ebene:
            kinder = w.values() if isinstance(w, dict) else w
            folge.extend(k for k in kinder if isinstance(k, (dict, list)))
        ebene = folge
    return tiefe


def _keine_konstante(name: str) -> Any:
    raise ValueError(f"{name} ist kein gueltiges JSON")


def _endliche_zahl(text: str) -> float:
    """Wie das Gehirn: eine Zahl, die als float ueberlaeuft (etwa 1e999), gilt nicht als JSON."""
    wert = float(text)
    if wert != wert or wert in (float("inf"), float("-inf")):
        raise ValueError("keine endliche Zahl")
    return wert


def api_antwort_pruefen(weg: str, antwort: Antwort) -> List[str]:
    """Gruende gegen die Antwort einer lesenden API: Status 200 oder 201, Content-Type application/json, keine
    Kompression, hoechstens 64 KB, gueltiges JSON ohne NaN und Infinity, Tiefe hoechstens 32."""
    gruende: List[str] = []
    art = antwort.art.split(";")[0].strip().lower()
    if antwort.status not in ANTWORT_STATUS or art != "application/json":
        gruende.append(f"GET {weg} antwortet mit {antwort.status} ({antwort.art or 'ohne Content-Type'}), "
                       "erwartet 200 oder 201 mit application/json")
        return gruende
    if antwort.kodierung.strip():
        gruende.append(f"GET {weg} antwortet mit Content-Encoding {antwort.kodierung.strip()[:40]}; "
                       "die Antwort darf nicht komprimiert sein")
    if len(antwort.koerper) > MAX_ANTWORT:
        gruende.append(f"GET {weg} antwortet mit mehr als {MAX_ANTWORT // 1024} KB")
        return gruende
    try:
        wert = json.loads(antwort.koerper.decode("utf-8"), parse_constant=_keine_konstante,
                          parse_float=_endliche_zahl)
        json.dumps(wert, ensure_ascii=False, allow_nan=False).encode("utf-8")   # wie das Gehirn: keine Ersatzzeichen
    except RecursionError:
        gruende.append(f"GET {weg} antwortet mit zu tief verschachteltem JSON (mehr als {MAX_TIEFE} Ebenen)")
        return gruende
    except ValueError:      # auch UnicodeDecodeError und UnicodeEncodeError; NaN, Infinity und -Infinity landen hier
        gruende.append(f"GET {weg} antwortet nicht mit gueltigem JSON (kein JSON, NaN, Infinity oder eine ueberlaufende Zahl)")
        return gruende
    if json_tiefe(wert) > MAX_TIEFE:
        gruende.append(f"GET {weg} antwortet mit zu tief verschachteltem JSON (mehr als {MAX_TIEFE} Ebenen)")
    return gruende


def app_abfragen(ziel: Path, wege: List[str], server: str = "src/server.js",
                 zeitgrenze_s: float = 20,
                 mcp: Sequence[Dict[str, Any]] = ()) -> Tuple[Optional[str], Dict[str, Antwort]]:
    """Startet die App einmal mit eigenem Port, wartet auf ``GET /health`` 200 und ruft dann jeden Weg ab.
    Danach geht je Koerper in ``mcp`` ein ``POST /mcp`` hinaus (Zeitgrenze 20 s je Aufruf); die Antworten liegen
    unter ``"mcp:0"``, ``"mcp:1"``, ...

    Liefert ``(Grund oder None, {weg: Antwort})``; ``Antwort`` ist ein Tupel (status, content_type, ...), bei einem
    Grund ist die Antwort leer.
    """
    if not (ziel / server).is_file():
        return f"Die App-Datei {server} fehlt", {}
    port = _freier_port()
    # Ein frischer Datenordner ausserhalb des Ziels; er wird erst entfernt, wenn der Prozessbaum beendet ist
    # (unter Windows laesst sich ein Ordner mit offenen Dateien nicht loeschen).
    try:
        daten = tempfile.mkdtemp(prefix="abnahme-daten-")
    except OSError:   # kein Platz oder gesperrter Temp-Ordner: ein Grund, kein Absturz der Abnahme
        return "Der Datenordner für die App ließ sich nicht anlegen", {}
    try:
        umgebung = umgebung_fuer_app({"PORT": str(port), "HOST": "127.0.0.1", "DATA_DIR": daten})
        prozess = prozesse.Popen(  # noqa: S603 - fester Befehl
            [_node(), server], cwd=str(ziel), env=umgebung, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            ende = time.monotonic() + zeitgrenze_s
            letzter = "keine Antwort"
            while time.monotonic() < ende:
                if prozess.poll() is not None:
                    return f"Die App ist beim Start beendet worden (Code {prozess.returncode})", {}
                try:
                    with _OEFFNER.open(f"http://127.0.0.1:{port}/health", timeout=2) as antwort:  # noqa: S310
                        if antwort.status == 200:
                            ergebnis = {weg: _abrufen(port, weg) for weg in wege}
                            # Frist fuer die ganze MCP-Phase: 20 s je Aufruf, hoechstens fuer drei Aufrufe zusammen (also
                            # nie mehr als 60 s); nach der ersten Zeitueberschreitung entfallen die uebrigen Aufrufe.
                            gesamtende = time.monotonic() + space_mcp.ZEITGRENZE_S * min(len(mcp), 3)
                            haengt = False
                            for i, koerper in enumerate(mcp):
                                antwort_mcp = Antwort(0, "") if haengt else _senden(
                                    port, space_form.MCP_WEG, koerper, space_mcp.ZEITGRENZE_S, gesamtende)
                                haengt = haengt or antwort_mcp.status == 0
                                ergebnis[f"mcp:{i}"] = antwort_mcp
                            return None, ergebnis
                        letzter = f"Status {antwort.status}"
                except Exception as fehler:  # noqa: BLE001 - noch nicht bereit
                    letzter = str(fehler)[:120]
                time.sleep(0.3)
            return f"Die App hat GET /health nicht mit 200 beantwortet ({letzter})", {}
        finally:
            _baum_beenden(prozess)
    finally:
        shutil.rmtree(daten, ignore_errors=True)


def app_antwortet(ziel: Path, server: str = "src/server.js", zeitgrenze_s: float = 20) -> Optional[str]:
    """Startet die App mit eigenem Port; None, wenn ``GET /health`` mit 200 antwortet."""
    return app_abfragen(ziel, [], server, zeitgrenze_s)[0]


def allgemein(ziel: Path, gemeldet: List[str], mit_app: bool) -> List[str]:
    """Gruende gegen den Auftrag nach den allgemeinen Regeln; leer heisst gruen."""
    if not ziel.is_dir():
        return ["Der Zielordner fehlt"]
    gruende = [f"Gemeldete Datei fehlt: {f}" for f in gemeldet if not (ziel / f).is_file()]
    skripte: Dict[str, Any] = {}
    try:
        paket = json.loads((ziel / "package.json").read_text(encoding="utf-8"))
        skripte = paket.get("scripts") or {} if isinstance(paket, dict) else {}
    except OSError:
        gruende.append("package.json fehlt")
    except ValueError:
        gruende.append("package.json ist kein gültiges JSON")

    dateien = testdateien(ziel)
    if not dateien:
        gruende.append("Es gibt keine Testdatei")
    for datei in dateien:
        name = datei.relative_to(ziel).as_posix()
        if not hat_test(datei.read_text(encoding="utf-8", errors="replace")):
            gruende.append(f"Testdatei {name} enthält keinen Test (leer oder auskommentiert)")
            continue
        grund = testdatei_laufen(datei, ziel, _zahl("CODING_ABNAHME_TEST_S", 60))
        if grund:
            gruende.append(grund)

    if skripte.get("test"):
        try:
            code, aus = ausfuehren([_npm(), "test", "--silent"], ziel, _zahl("CODING_ABNAHME_NPM_S", 180),
                                   umgebung_fuer_app({}))
            if code != 0:
                gruende.append(f"npm test endet mit Code {code}: {_letzte(aus)}")
        except Zeitgrenze as grenze:
            gruende.append(f"npm test: {grenze}")
    elif dateien:
        gruende.append("package.json hat kein Testskript")

    if mit_app:
        grund = app_antwortet(ziel)
        if grund:
            gruende.append(grund)
    return gruende


# ── Pruefer der Aufgabe ───────────────────────────────────────────────────


def aufgabe(name: Optional[str], ziel: Path) -> Tuple[str, List[str]]:
    """('gruen' | 'rot' | 'fehlt' | 'kaputt', Gruende) des Pruefers der Aufgabe."""
    if not name:
        return "fehlt", ["Für diese Aufgabe ist kein Prüfer genannt"]
    if not PRUEFER_NAME.match(name):
        return "fehlt", [f"Der Prüfername {name!r} ist ungültig"]
    skript = os.environ.get("CODING_DIENST_PRUEFER", "").strip()
    if not skript or not Path(skript).is_file():
        return "fehlt", [f"Der Prüfer „{name}“ ist genannt, aber im Dienst ist kein Prüfskript eingerichtet"]
    try:
        code, aus = ausfuehren([sys.executable, "-I", skript, "pruefen", name, "--ziel", str(ziel)],
                               Path(skript).parent, _zahl("CODING_ABNAHME_PRUEFER_S", 600))
    except Zeitgrenze as grenze:
        return "kaputt", [f"Der Prüfer „{name}“: {grenze}"]
    urteil = None
    for zeile in reversed(aus.splitlines()):
        if zeile.strip().startswith("{"):
            try:
                urteil = json.loads(zeile)
            except ValueError:
                urteil = None
            break
    if code != 0 or not isinstance(urteil, dict) or not isinstance(urteil.get("richtig"), bool):
        return "kaputt", [f"Der Prüfer „{name}“ lieferte kein Urteil (Code {code}): {_letzte(aus)}"]
    gruende = [str(g) for g in urteil.get("gruende") or []]
    if urteil["richtig"]:
        return "gruen", []
    return "rot", gruende or ["ohne Grund"]


# ── Fester Pruefer der Space-Form ─────────────────────────────────────────


def space_form_pruefen(ziel: Path, kennung: str) -> Tuple[str, List[str]]:
    """('gruen' | 'rot', Gruende) fuer einen Auftrag der Form "space"; die App startet nur bei gueltigen Dateien."""
    vertrag, gruende = space_form.vertrag_lesen(ziel)
    if vertrag is None:
        return "rot", gruende
    vertrag_gruende = space_form.vertrag_pruefen(vertrag, kennung)
    gruende = vertrag_gruende + space_form.seite_pruefen(ziel)
    agent, agent_gruende = space_form.agent_lesen(ziel)
    if agent is None:
        gruende += agent_gruende
    elif not vertrag_gruende:   # die Agenten-Datei laesst sich nur gegen einen gueltigen Vertrag pruefen
        gruende += space_form.agent_pruefen(agent, vertrag)
    if gruende:
        return "rot", gruende
    wege = ["/"] + space_form.lesende_wege(vertrag)
    werkzeuge = space_form.werkzeuge(vertrag)
    koerper = space_mcp.anfragen(werkzeuge)
    grund, antworten = app_abfragen(ziel, wege, mcp=koerper)
    if grund:
        return "rot", [grund]
    for weg in wege:
        antwort = antworten.get(weg, Antwort(0, ""))
        if weg == "/":
            if antwort.status != 200 or antwort.art.split(";")[0].strip().lower() != "text/html":
                gruende.append(f"GET / antwortet mit {antwort.status} ({antwort.art or 'ohne Content-Type'}), "
                               "erwartet 200 mit text/html")
        else:
            gruende.extend(api_antwort_pruefen(weg, antwort))
    gruende.extend(space_mcp.antworten_pruefen(
        werkzeuge, [antworten.get(f"mcp:{i}", Antwort(0, "")) for i in range(len(koerper))]))
    return ("rot", gruende) if gruende else ("gruen", [])


# ── Zusammen ──────────────────────────────────────────────────────────────


def abnehmen(auftrag: Dict[str, Any]) -> Dict[str, Any]:
    """Abnahme eines Auftrags, dessen Erzeuger sich fertig gemeldet hat."""
    beginn = time.monotonic()
    ziel = Path(auftrag["zielordner"])
    gemeldet = sorted({f for p in auftrag.get("_pakete") or [] for f in p.get("gemeldet") or []})
    regeln = allgemein(ziel, gemeldet, mit_app=bool(auftrag.get("startbefehl")))
    if auftrag.get("form") == space_form.FORM:
        name = space_form.PRUEFER_NAME
        if regeln:
            pruefer, pruefer_gruende = "fehlt", []
        else:
            pruefer, pruefer_gruende = space_form_pruefen(ziel, str(auftrag.get("space_kennung") or ""))
    else:
        name = auftrag.get("pruefer")
        pruefer, pruefer_gruende = aufgabe(name, ziel)
    return urteil(regeln, pruefer, pruefer_gruende, name, round(time.monotonic() - beginn, 2))


def urteil(regeln: List[str], pruefer: str, pruefer_gruende: List[str], name: Optional[str],
           dauer_s: Optional[float] = None) -> Dict[str, Any]:
    """Der Ausgang aus allgemeinen Regeln und Pruefer der Aufgabe, mit einem Satz fuer Menschen."""
    if regeln or pruefer == "rot":
        gruende = regeln + ([f"Prüfer der Aufgabe: {g}" for g in pruefer_gruende] if pruefer == "rot" else [])
        zustand = FEHLGESCHLAGEN
        satz = "Die Abnahme ist nicht bestanden: " + "; ".join(gruende[:3]) + (
            f" (und {len(gruende) - 3} weitere)" if len(gruende) > 3 else "") + "."
    elif pruefer == "gruen":
        gruende, zustand = [], FERTIG
        satz = "Die Abnahme ist bestanden: die allgemeinen Regeln und der Prüfer der Aufgabe sind grün."
    else:
        gruende, zustand = pruefer_gruende, UNGEPRUEFT
        satz = ("Gebaut und allgemein geprüft (Tests laufen und sind grün, Dateien da), aber ungeprüft: "
                + "; ".join(pruefer_gruende) + ".")
    return {"zustand": zustand, "satz": satz, "gruende": gruende, "allgemein": "rot" if regeln else "gruen",
            "pruefer": name, "pruefer_ausgang": pruefer, "dauer_s": dauer_s, "zeit": time.time()}

"""Werkzeug-Dienst des Desktop-Space (`spaces-desktop`).

OpenFang startet diesen Dienst über stdio. Er hat kein Modell und keinen Schlüssel.
Er spricht nur mit dem Desktop-Dienst am eigenen Rechner (Vorgabe 127.0.0.1:8007) und
führt das Aufgabenbuch (`aufgaben.py`), aus dem die App liest, was gerade geschieht.

Schritte, die Maus oder Tastatur bewegen, gehen nur
- innerhalb einer laufenden Aufgabe (`desktop_task_start`),
- solange keine Datei STOP im Aufgaben-Ordner liegt,
- und nur, wenn der Dienst mit VIBEMIND_DESKTOP_AUSFUEHREN=1 gestartet wurde.
Ohne diese Angabe läuft alles "trocken": Der Schritt wird gebucht, aber nicht ausgeführt.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping, NoReturn, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aufgaben  # noqa: E402  (Geschwisterdatei; der Dienst wird als Skript gestartet)
import app_start  # noqa: E402
import blick  # noqa: E402

SERVER_NAME = "spaces-desktop"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2024-11-05"
DEFAULT_URL = "http://127.0.0.1:8007"
LOKALE_HOSTS = ("127.0.0.1", "localhost", "::1")
LESE_TIMEOUT = 20
# Die Element-Pruefung des aktiven Fensters darf laenger dauern: Der Desktop-Dienst laeuft den
# Fensterbaum ohne eigenes Zeitlimit ab, und der erste Zugriff auf ein frisch gestartetes Fenster
# brauchte gemessen 30,6 s (30.11.2026, nach PC-Neustart; danach 0,6 s). Mit 20 s endete genau
# dieser erste Blick als "Dienst antwortet nicht". Unter den 60 s, die OpenFang dem Dienst gibt.
ELEMENTE_PRUEF_TIMEOUT = 45
SCHRITT_TIMEOUT = 30
MAX_TEXT_ZEICHEN = 2000
# Gemessen 30.11.2026: UI-Automation lieferte 7149 Zeichen und 70 Elemente fuer einen Bildschirm;
# mit 6000/60 (und 3000/40 in der Schleife) sah der denkende Agent davon gut die Haelfte.
MAX_BILDSCHIRMTEXT = 12000
MAX_WARTEN_SEKUNDEN = 5
MAX_ELEMENTE = 120
ARTEN = ("click", "type", "key", "hotkey", "scroll", "wait", "note", "vorholen", "oeffnen")
# Bewegen weder Maus noch Tastatur und brauchen deshalb keinen Blick auf den Bildschirm.
OHNE_HANDLUNG = ("wait", "note")
# "vorholen" holt ein offenes Fenster eines der festen Programme nach vorn (nie starten). Dafuer
# braucht es keinen Blick, und geprueft wird nicht das gerade aktive Fenster, sondern das Fenster,
# das nach vorn kaeme: Gesperrte Fenster holt app_start nie nach vorn.
# "oeffnen" tut dasselbe und startet das Programm, wenn kein freies Fenster offen ist. Am gerade aktiven Fenster
# geschieht dabei nichts: Darum haelt auch ein gesperrtes den Schritt nicht auf.
APP_SCHRITTE = ("vorholen", "oeffnen")
OHNE_BLICK = OHNE_HANDLUNG + APP_SCHRITTE
MAX_NOTIZ_ZEICHEN = 120
# Nur was der Agent wirklich zu lesen bekommt, zählt als Blick; ein gespeichertes Bild nicht.
# desktop_blick zählt nicht: Er zeigt keine Klickpunkte und ist für das Mitsehen gedacht.
BLICK_WERKZEUGE = ("desktop_screen_read", "desktop_elements", "desktop_find")
# desktop_blick: so viele Elemente werden auf Anmeldefelder geprüft, so viele gehen hinaus.
# 200 ist die Obergrenze des Dienstes. Gemessen in Edge: bei 60 nur Symbolleiste, das
# Passwortfeld der Seite erst bei 200 (rund 260 ms statt 210 ms).
BLICK_ELEMENTE_GEPRUEFT = 200
BLICK_ELEMENTE = 20
BLICK_TIMEOUT = 10
# desktop_fenster: so viele Fenster gehen hinaus (anzahl nennt alle).
FENSTER_HOECHSTENS = 40

_AUFGABE_ID = {"type": "string", "pattern": "^" + aufgaben.ID_MUSTER.pattern + "$"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "desktop_status",
        "description": "Read-only: is the desktop service reachable, which monitors exist, which task is running.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "desktop_blick",
        "description": (
            "Read-only, fast, no OCR: active program, window title, monitor and a short list of visible "
            "controls (name, type) of the active window, with a timestamp. Password managers, banking, "
            "private browser windows and login fields return only gesperrt=true."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "desktop_fenster",
        "description": (
            "Read-only, no OCR, no desktop service needed: the visible top-level windows (program and title), "
            "front to back. Windows on the block list (password managers, banking, private browser windows, "
            "login) appear only as gesperrt=true, without program or title."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "desktop_app",
        "description": (
            "Start a program or bring its window to the front. Only a fixed list: editor (Notepad), "
            "chrome, explorer; started without arguments. modus oeffnen: bring an open window to the "
            "front, else start it; vorholen: only bring to the front. Blocked windows are never brought "
            "to the front. Every call is booked as a task in the task book; without "
            "VIBEMIND_DESKTOP_AUSFUEHREN=1 it is booked but not done."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "programm": {"type": "string", "enum": list(app_start.PROGRAMME)},
                "modus": {"type": "string", "enum": list(app_start.MODI)},
                "beleg": {"type": "string", "maxLength": 100,
                          "description": "Set by the brain only. With VIBEMIND_DESKTOP_NUR_GETIPPT=1 the call "
                                         "is refused without a valid one."},
            },
            "required": ["programm", "modus"],
        },
    },
    {
        "name": "desktop_hand_klick",
        "description": (
            "Forward ONE left click that the person made in the desktop view to the real screen. Refused "
            "when the STOP file exists, a task is running, or the window under the point is on the block "
            "list (password managers, banking, private browser windows, login). Every forwarded or refused "
            "click is booked as its own task 'Hand: Klick'; without VIBEMIND_DESKTOP_AUSFUEHREN=1 it is "
            "booked but not clicked. Not for agents."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "minimum": -20000, "maximum": 20000},
                "y": {"type": "integer", "minimum": -20000, "maximum": 20000},
                "beleg": {"type": "string", "maxLength": 100,
                          "description": "Set by the brain only. With VIBEMIND_DESKTOP_NUR_GETIPPT=1 the call "
                                         "is refused without a valid one."},
            },
            "required": ["x", "y"],
        },
    },
    {
        "name": "desktop_screen_read",
        "description": (
            "Read-only: text currently visible on the screen (OCR) and the monitor layout. Returns only gesperrt=true "
            "while a window on the block list is visible or active (password managers, banking, private browser "
            "windows, login or payment fields) or a window cannot be read."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "desktop_elements",
        "description": (
            "Read-only: the active window (title) and its clickable controls, each with name, type "
            "and the point to click (x, y). Prefer this over desktop_screen_read to choose a click target."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "desktop_find",
        "description": (
            "Read-only: find a visible element by its text; returns click coordinates when found. Returns only "
            "gesperrt=true under the same conditions as desktop_screen_read; only a find on the "
            "screen counts as a look, not one from the cache (source pattern_store)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 200}},
            "required": ["text"],
        },
    },
    {
        "name": "desktop_screenshot",
        "description": (
            "Read-only: save a picture of one monitor (1 = primary) and return its path, size and checksum. "
            "Refused with gesperrt while a window on the block list is visible or active (password managers, "
            "banking, private browser windows, login fields) or a window cannot be read: no picture is taken."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"monitor": {"type": "integer", "minimum": 1, "maximum": 8, "default": 1}},
        },
    },
    {
        "name": "desktop_task_start",
        "description": "Open a desktop task. Returns its id at once; the app shows the task as running. Only one task runs at a time.",
        "inputSchema": {
            "type": "object",
            "properties": {"task": {"type": "string", "minLength": 1, "maxLength": aufgaben.MAX_AUFGABE_ZEICHEN},
                           "beleg": {"type": "string", "maxLength": 100,
                          "description": "Set by the brain only. With VIBEMIND_DESKTOP_NUR_GETIPPT=1 the call "
                                         "is refused without a valid one."}},
            "required": ["task"],
        },
    },
    {
        "name": "desktop_task_step",
        "description": (
            "Execute ONE step of a running task on the real screen and record it. "
            "Refused with nicht_hingesehen unless desktop_elements, desktop_screen_read or desktop_find with a find "
            "on the screen succeeded since the previous step. "
            "action: click (x, y), type (text), key (key), hotkey (keys), scroll (direction, amount), wait (seconds), "
            "note (text: a line for the journal, nothing is done on the screen)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": _AUFGABE_ID,
                "action": {"type": "string", "enum": list(ARTEN)},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "text": {"type": "string", "maxLength": MAX_TEXT_ZEICHEN},
                "key": {"type": "string", "maxLength": 20},
                "keys": {"type": "array", "items": {"type": "string", "maxLength": 20}, "minItems": 2, "maxItems": 4},
                "direction": {"type": "string", "enum": ["up", "down"]},
                "amount": {"type": "integer", "minimum": 1, "maximum": 20},
                "seconds": {"type": "number", "minimum": 0, "maximum": MAX_WARTEN_SEKUNDEN},
                "why": {"type": "string", "maxLength": 120, "description": "One short line for the person watching."},
                "programm": {"type": "string", "enum": list(app_start.PROGRAMME),
                             "description": "Only for vorholen (bring an open window of this program to the front, never "
                                            "start it) and oeffnen (the same, and start it if none is open)."},
                "beleg": {"type": "string", "maxLength": 100,
                          "description": "Set by the brain only. With VIBEMIND_DESKTOP_NUR_GETIPPT=1 the call "
                                         "is refused without a valid one."},
            },
            "required": ["task_id", "action"],
        },
    },
    {
        "name": "desktop_task_finish",
        "description": "Close a running task with its outcome: fertig, fehlgeschlagen or abgebrochen.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": _AUFGABE_ID,
                "state": {"type": "string", "enum": ["fertig", "fehlgeschlagen", "abgebrochen"]},
                "result": {"type": "string", "maxLength": aufgaben.MAX_ERGEBNIS_ZEICHEN},
            },
            "required": ["task_id", "state"],
        },
    },
    {
        "name": "desktop_task_status",
        "description": "Read-only: a task with all recorded steps. Without task_id: the most recent task.",
        "inputSchema": {"type": "object", "properties": {"task_id": _AUFGABE_ID}},
    },
]


class ToolError(Exception):
    """Fehler, dessen Text an den Aufrufer zurück darf."""


class AusgangUngewiss(ToolError):
    """Der Dienst kann die Anfrage bekommen und ausgeführt haben; eine brauchbare Antwort kam nicht.

    Text und Code sind die eines gewöhnlichen ``ToolError``: Wer nur liest, braucht den Unterschied nicht.
    """


class ProgrammUnbekannt(ToolError):
    """Windows nennt das Programm des aktiven Fensters nicht; gesperrt ist es nach Titel und Elementen nicht."""


def _basis(env: Mapping[str, str]) -> str:
    url = env.get("DESKTOP_AUTOMATION_URL", "").strip() or DEFAULT_URL
    teile = urllib.parse.urlsplit(url)
    # Dieser Dienst bewegt Maus und Tastatur. Er spricht nie mit einem anderen Rechner.
    if teile.scheme != "http" or teile.hostname not in LOKALE_HOSTS:
        raise ToolError("konfiguration: DESKTOP_AUTOMATION_URL muss auf den eigenen Rechner zeigen")
    return url.rstrip("/")


def _ausfuehren_erlaubt(env: Mapping[str, str]) -> bool:
    return env.get("VIBEMIND_DESKTOP_AUSFUEHREN", "").strip() == "1"


def _http(method: str, pfad: str, body: Mapping[str, Any] | None = None, *, timeout: int) -> Any:
    """Eine Anfrage an den Desktop-Dienst. Jeder Fehlschlag ist ein ``ToolError``.

    Ein reiner ``ToolError`` heisst: sicher nichts getan (Verbindung abgewiesen, HTTP 4xx). Kann die Anfrage
    angekommen sein, ist es ``AusgangUngewiss``.
    """
    daten = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        _basis(os.environ) + pfad,
        data=daten,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ToolError(f"dienst_veraltet: der Desktop-Dienst kennt {pfad} nicht") from None
        art = ToolError if 400 <= exc.code < 500 else AusgangUngewiss
        raise art(f"dienst_fehler: HTTP {exc.code} bei {pfad}") from None
    except OSError as exc:  # auch URLError und TimeoutError
        abgewiesen = isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, ConnectionRefusedError)
        art = ToolError if abgewiesen else AusgangUngewiss
        raise art("dienst_nicht_erreichbar: der Desktop-Dienst antwortet nicht") from None
    except (http.client.HTTPException, ValueError, RecursionError):
        # mittendrin abgerissen, keine HTTP-Antwort, kein JSON (RecursionError: endlos verschachtelt)
        raise AusgangUngewiss(f"dienst_fehler: unlesbare Antwort bei {pfad}") from None


def _handeln(pfad: str, angaben: Mapping[str, Any], eingang: float) -> Mapping[str, Any]:
    """Klick, Text, Tasten oder Mausrad an den Desktop-Dienst, genau einmal. Die Antwort sagt ja oder nein.

    Sagt sie weder das eine noch das andere, ist der Ausgang so ungewiss wie ganz ohne Antwort. Gewartet wird
    hoechstens bis ``HANDELN_FRIST_S`` nach ``eingang``. War die letzte Pruefung so langsam, dass davon nichts
    uebrig ist, bleibt eine Sekunde: Null hiesse fuer den Socket "nicht warten", weniger waere ein Fehler.
    """
    rest = eingang + HANDELN_FRIST_S - _uhr()
    antwort = _http("POST", pfad, angaben, timeout=min(SCHRITT_TIMEOUT, max(1, rest)))
    if not isinstance(antwort, Mapping) or not isinstance(antwort.get("success"), bool):
        raise AusgangUngewiss(f"dienst_fehler: Antwort ohne Ergebnis bei {pfad}")
    return antwort


def _nur(arguments: Mapping[str, Any], erlaubt: set[str]) -> None:
    fremd = sorted(set(arguments) - erlaubt)
    if fremd:
        raise ToolError(f"eingabe_ungueltig: unbekannte Angabe {fremd[0]}")


def _ganzzahl(arguments: Mapping[str, Any], name: str, *, lo: int, hi: int) -> int:
    wert = arguments.get(name)
    if isinstance(wert, bool) or not isinstance(wert, int) or not lo <= wert <= hi:
        raise ToolError(f"eingabe_ungueltig: {name} muss eine ganze Zahl von {lo} bis {hi} sein")
    return wert


def _text(arguments: Mapping[str, Any], name: str, *, hoechstens: int) -> str:
    wert = arguments.get(name)
    if not isinstance(wert, str) or not wert or len(wert) > hoechstens:
        raise ToolError(f"eingabe_ungueltig: {name} muss Text mit 1 bis {hoechstens} Zeichen sein")
    return wert


def _monitore() -> list[dict[str, Any]]:
    try:
        return list(_http("GET", "/api/desktop/monitors", timeout=LESE_TIMEOUT).get("monitors", []))
    except ToolError as exc:
        if not str(exc).startswith("dienst_veraltet"):
            raise
        return []  # älterer Dienst ohne Monitorliste


def _status() -> dict[str, Any]:
    erreichbar = True
    monitore: list[dict[str, Any]] = []
    try:
        _http("GET", "/api/health/health", timeout=5)
        monitore = _monitore()
    except ToolError:
        erreichbar = False
    letzte = aufgaben.letzte()
    return {
        "dienst_erreichbar": erreichbar,
        "monitore": monitore,
        "ausfuehren": _ausfuehren_erlaubt(os.environ),
        "not_aus": aufgaben.not_aus(),
        "aufgabe": _kurz(letzte) if letzte else None,
    }


def _kurz(aufgabe: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": aufgabe["id"],
        "zustand": aufgabe["zustand"],
        "trocken": aufgabe["trocken"],
        "schritte": len(aufgabe["schritte"]),
    }


def _fenster_eintrag(f: Any) -> dict[str, Any]:
    """Ein sichtbares Fenster, wie es hinausgeht. Gesperrt oder unlesbar: nur ``{"gesperrt": True}``."""
    if not isinstance(f, Mapping) or f.get("unlesbar"):
        return {"gesperrt": True}
    programm, titel = str(f.get("programm") or ""), " ".join(str(f.get("titel") or "").split())
    if blick.gesperrt(programm, titel):
        return {"gesperrt": True}
    return {"gesperrt": False, "programm": programm, "titel": titel[:120]}


def _sichtbare_fenster() -> tuple[list[dict[str, Any]], bool]:
    """Die sichtbaren Fenster durch die Sperrliste und ob deshalb Text und Foto zu bleiben.

    Zu bleiben sie im Zweifel: wenn eines gesperrt oder unlesbar ist, wenn eines keinen Programmnamen hat
    (dann ist nur der Titel geprueft) und wenn die ganze Liste nicht lesbar ist (dann ist sie hier leer).
    """
    roh = blick.sichtbare_fenster()
    if roh is None:
        return [], True
    liste = [_fenster_eintrag(f) for f in roh]
    return liste[:FENSTER_HOECHSTENS], any(f["gesperrt"] or not f["programm"] for f in liste)


def _ohne_programm(programm: Any) -> bool:
    """Nennt Windows das Programm nicht (``blick.programm_aus_pid`` gibt dann ""), prueft die Sperrliste nur den Titel.

    Wer handelt, muss das Fenster dann fuer nicht pruefbar halten, aber erst nach der Sperrliste: Was am Titel oder
    an einem Element schon gesperrt ist, bleibt gesperrt.
    """
    return not str(programm or "").strip()


def _aktives_fenster() -> Optional[dict[str, Any]]:
    """Wie ``_fenster_pruefen``, ohne den Grund der Sperre."""
    return _fenster_pruefen()[0]


def _fenster_pruefen() -> tuple[Optional[dict[str, Any]], Optional[dict[str, str]]]:
    """(aktives Fenster, None) oder (None, Grund der Sperre).

    Der Grund ist fuer die Meldung an den Menschen und nie ein Titel oder Elementname: ``{"grund": "fenster"}``,
    wenn Programm oder Titel gesperrt sind, sonst ``{"grund": "inhalt", "programm": ...}``. Der Programmname steht
    nur beim Inhalt: Dort ist es ein gewoehnliches Programm, das auch die Fensterliste nennt.

    Das aktive Fenster nach der vollen Sperrliste: Programm, Titel UND Elemente.

    Geprueft werden bis zu 200 Elemente (ein Kennwortfeld steht oft erst weit
    hinten). Ist das Fenster schon am Programm oder Titel gesperrt, wird der Dienst nicht gefragt.
    Wirft ToolError, wenn der Dienst die Elemente nicht liefert, und ``ProgrammUnbekannt``, wenn Windows das
    Programm des Fensters nicht nennt.
    """
    vorn = blick.vordergrund()
    if vorn is not None and blick.gesperrt(vorn.get("programm"), vorn.get("titel")):
        return None, {"grund": "fenster"}
    antwort = _http("GET", f"/api/mcp/elements?max_elements={BLICK_ELEMENTE_GEPRUEFT}",
                    timeout=ELEMENTE_PRUEF_TIMEOUT)
    if not isinstance(antwort, Mapping) or antwort.get("success") is not True:
        raise ToolError("dienst_fehler: die Bedienelemente des aktiven Fensters sind nicht lesbar")
    fenster = antwort.get("window") if isinstance(antwort.get("window"), Mapping) else {}
    titel = str(fenster.get("title") or "")
    # Hat das Fenster inzwischen gewechselt, gilt das Fenster, das der Dienst gelesen hat.
    if vorn is None or fenster.get("hwnd") != vorn.get("hwnd"):
        programm = blick.programm_aus_pid(fenster.get("pid"))
    else:
        programm = str(vorn.get("programm") or "")
    alle = [e for e in (antwort.get("elements") or []) if isinstance(e, Mapping)]
    if blick.gesperrt(programm, titel):
        return None, {"grund": "fenster"}
    if blick.gesperrt(programm, titel, alle):
        return None, {"grund": "inhalt", "programm": blick.programm_kurz(programm)}
    if _ohne_programm(programm):
        raise ProgrammUnbekannt("fenster_nicht_pruefbar: Windows nennt das Programm des aktiven Fensters nicht")
    # hwnd des Fensters, das der Dienst gelesen und das die Sperrliste geprueft hat (fuer die Pruefung,
    # ob ein Klick wirklich dieses Fenster trifft). None, wenn weder Dienst noch Windows es nennen.
    hwnd = fenster.get("hwnd") if isinstance(fenster.get("hwnd"), int) and not isinstance(fenster.get("hwnd"), bool) else None
    if hwnd is None and vorn is not None and isinstance(vorn.get("hwnd"), int):
        hwnd = vorn["hwnd"]
    return {"titel": titel, "programm": programm, "alle": alle, "hwnd": hwnd}, None


def _bildschirm_gesperrt() -> bool:
    """Darf gerade nichts hinaus, was den ganzen Bildschirm zeigt (Text, Foto, Suche)?

    Diese Dienste lesen ALLE sichtbaren Fenster. Darum wird vorher geprueft, und sie werden gar nicht gefragt, wenn

    - ein sichtbares Fenster nach Programm oder Titel auf der Sperrliste steht (Kennwortmanager,
      Bank, privates Fenster, Anmeldung),
    - die Fensterliste oder ein Fenster darin nicht lesbar ist oder ein Fenster keinen Programmnamen hat, oder
    - das aktive Fenster ein Kennwort- oder Zahlungsfeld zeigt (Element-Pruefung wie bei
      ``desktop_elements``), auch wenn Programm und Titel unverfaenglich sind.

    Die Element-Pruefung kann bis zu 45 s dauern. Danach wird die Fensterliste noch einmal gelesen: Was in
    dieser Zeit dazukam, staende sonst mit im Bild.

    Lassen sich Elemente oder Programm des aktiven Fensters nicht pruefen, ist das ein Fehler (ToolError):
    ebenfalls nichts, und der Blick zaehlt nicht als Hinsehen.

    Grenze: Die Elemente anderer sichtbarer Fenster kann der Dienst nicht liefern; dort prueft nur
    Programm und Titel.
    """
    _, eines_gesperrt = _sichtbare_fenster()
    return eines_gesperrt or _aktives_fenster() is None or _sichtbare_fenster()[1]


def _screen_read() -> dict[str, Any]:
    """Text des Bildschirms; keiner, solange ``_bildschirm_gesperrt``."""
    if _bildschirm_gesperrt():
        return {"text": "", "gekuerzt": False, "gesperrt": True, "monitore": []}
    antwort = _http("GET", "/api/mcp/read-screen", timeout=LESE_TIMEOUT)
    text = str(antwort.get("text") or "")
    return {
        "text": text[:MAX_BILDSCHIRMTEXT],
        "gekuerzt": len(text) > MAX_BILDSCHIRMTEXT,
        "gesperrt": False,
        "monitore": antwort.get("monitors", []),
    }


def _elements() -> dict[str, Any]:
    """Das aktive Fenster mit Klickpunkten, dazu Programm und die Liste der sichtbaren Fenster.

    Dieselbe Sperrliste wie ``desktop_blick``: Ein gesperrtes aktives Fenster liefert nur
    ``gesperrt`` und den Grund, keine Elemente und keinen Titel. Geprueft werden bis zu 200 Elemente (ein
    Kennwortfeld steht oft erst weit hinten), hinaus gehen hoechstens ``MAX_ELEMENTE``.

    Nennt Windows das Programm nicht, bleiben ``fenster`` und ``elemente`` leer, dazu ``programm_unbekannt``; das zaehlt
    nicht als Hinsehen. Kein Fehler: Das Gehirn holt dann noch das Zielprogramm nach vorn. In ``sichtbare_fenster`` steht
    das Fenster wie jedes andere, mit seinem Titel, sofern der nicht auf der Sperrliste steht.
    """
    try:
        aktiv, sperre = _fenster_pruefen()
    except ProgrammUnbekannt:
        return {"gesperrt": False, "programm_unbekannt": True, "fenster": "", "programm": "", "elemente": [],
                "elemente_gekuerzt": False, "sichtbare_fenster": _sichtbare_fenster()[0]}
    if aktiv is None:
        return {"gesperrt": True, "sperre": sperre, "fenster": "", "programm": "", "elemente": [], "sichtbare_fenster": []}
    titel, programm, alle = aktiv["titel"], aktiv["programm"], aktiv["alle"]
    elemente = []
    for roh in alle:
        rand = roh.get("bounds") if isinstance(roh, Mapping) else None
        if not isinstance(rand, Mapping) or rand.get("width", 0) <= 0 or rand.get("height", 0) <= 0:
            continue  # ohne sichtbare Fläche gibt es nichts zu klicken
        eintrag = {
            "name": str(roh.get("name") or "")[:80],
            "typ": str(roh.get("control_type") or "").removesuffix("Control"),
            "x": int(rand["left"] + rand["width"] // 2),
            "y": int(rand["top"] + rand["height"] // 2),
            "aktiv": roh.get("is_enabled") is not False,
        }
        # Nur wo der Dienst den Auswahlzustand kennt (SelectionItemPattern); sonst fehlt das Feld.
        if isinstance(roh.get("is_selected"), bool):
            eintrag["ausgewaehlt"] = roh["is_selected"]
        # Wohin Tippen gerade ginge. Nur am Element mit Fokus, damit die Liste klein bleibt.
        if roh.get("has_keyboard_focus") is True:
            eintrag["fokus"] = True
        elemente.append(eintrag)
    sichtbar, _ = _sichtbare_fenster()
    return {
        "gesperrt": False,
        "fenster": titel[:120],
        "programm": programm,
        "elemente": elemente[:MAX_ELEMENTE],
        "elemente_gekuerzt": len(elemente) > MAX_ELEMENTE,
        "sichtbare_fenster": sichtbar,
    }


def _jetzt() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _blick() -> dict[str, Any]:
    """Programm, Fenstertitel, Monitor, Bedienelemente des aktiven Fensters; ohne OCR.

    Gesperrte Fenster (blick.gesperrt) liefern nur ``gesperrt`` und den Zeitpunkt. Ist das
    Fenster schon am Titel oder Programm gesperrt, wird der Desktop-Dienst gar nicht gefragt.
    """
    start = time.monotonic()
    zeitpunkt = _jetzt()

    def gesperrt() -> dict[str, Any]:
        return {"gesperrt": True, "zeitpunkt": zeitpunkt, "dauer_ms": int((time.monotonic() - start) * 1000)}

    vorn = blick.vordergrund()
    if vorn is not None and blick.gesperrt(vorn.get("programm"), vorn.get("titel")):
        return gesperrt()
    antwort = _http("GET", f"/api/mcp/elements?max_elements={BLICK_ELEMENTE_GEPRUEFT}", timeout=BLICK_TIMEOUT)
    if not isinstance(antwort, Mapping):
        raise ToolError("dienst_fehler: unlesbare Antwort bei /api/mcp/elements")
    fenster = antwort.get("window") if isinstance(antwort.get("window"), Mapping) else {}
    titel = str(fenster.get("title") or "")
    # Hat das Fenster inzwischen gewechselt, gilt das Fenster, das der Dienst gelesen hat.
    if vorn is None or fenster.get("hwnd") != vorn.get("hwnd"):
        programm, monitor = blick.programm_aus_pid(fenster.get("pid")), None
    else:
        programm, monitor = str(vorn.get("programm") or ""), vorn.get("monitor")
    # Ohne UI-Automation im Desktop-Dienst (success false) gibt es keine Elemente; dann prüft die
    # Sperrliste nur Programm und Titel, und elemente_lesbar sagt es dem Aufrufer.
    lesbar = antwort.get("success") is True
    roh = [e for e in (antwort.get("elements") or []) if isinstance(e, Mapping)] if lesbar else []
    if blick.gesperrt(programm, titel, roh):
        return gesperrt()
    elemente: list[dict[str, str]] = []
    for e in roh:
        rand = e.get("bounds")
        if not isinstance(rand, Mapping) or rand.get("width", 0) <= 0 or rand.get("height", 0) <= 0:
            continue
        eintrag = {"name": " ".join(str(e.get("name") or "").split())[:60],
                   "art": str(e.get("control_type") or "").removesuffix("Control")}
        if eintrag["name"] and eintrag not in elemente:
            elemente.append(eintrag)
    return {
        "gesperrt": False,
        "programm": programm,
        "fenstertitel": titel[:120],
        "monitor": monitor if isinstance(monitor, int) and not isinstance(monitor, bool) else None,
        "elemente": elemente[:BLICK_ELEMENTE],
        "elemente_gekuerzt": len(elemente) > BLICK_ELEMENTE,
        "elemente_lesbar": lesbar,
        "zeitpunkt": zeitpunkt,
        "dauer_ms": int((time.monotonic() - start) * 1000),
    }


def _fenster() -> dict[str, Any]:
    """Die sichtbaren Fenster, durch dieselbe Sperrliste wie der Blick (nur Programm und Titel).

    Gesperrte Fenster stehen nur als ``{"gesperrt": true}`` in der Liste. Der Desktop-Dienst
    wird nicht gefragt; gelesen wird nur ueber die Windows-Schnittstelle dieses Prozesses.
    """
    start = time.monotonic()
    roh = blick.sichtbare_fenster()
    if roh is None:
        raise ToolError("fenster_unlesbar: die Fensterliste ist auf diesem Rechner nicht lesbar")
    liste = [_fenster_eintrag(f) for f in roh]
    return {
        "fenster": liste[:FENSTER_HOECHSTENS],
        "anzahl": len(liste),
        "gesperrt": sum(1 for f in liste if f["gesperrt"]),
        "gekuerzt": len(liste) > FENSTER_HOECHSTENS,
        "zeitpunkt": _jetzt(),
        "dauer_ms": int((time.monotonic() - start) * 1000),
    }


# ─── Beleg fuer den App-Start ────────────────────────────────────────────────
# Mit VIBEMIND_DESKTOP_NUR_GETIPPT=1 duerfen nur getippte Saetze den Rechner bedienen. Das Gehirn
# prueft die Herkunft des Satzes; wer das Werkzeug an ihm vorbei ruft (ein anderer Agent ueber
# OpenFang), kaeme sonst durch. Darum zeichnet das Gehirn jeden App-Start mit dem gemeinsamen
# Schluessel (derselbe wie fuer getippte Saetze), und hier wird das Zeichen geprueft: genau dieses
# Programm, genau dieser Modus, hoechstens 60 s alt, nur einmal gueltig. Ohne Schluessel: zu.
# Der Beleg steht in keiner Meldung, keinem Fehlertext und nicht im Aufgabenbuch.
NUR_GETIPPT = "VIBEMIND_DESKTOP_NUR_GETIPPT"
BELEG_SCHLUESSEL = "VIBEMIND_EINGABE_SCHLUESSEL"
BELEG_MINDESTLAENGE = 32
BELEG_FENSTER_S = 60
# Eigener Zweck, eigener Schluessel: Gezeichnet wird nicht mit dem Schluessel selbst, sondern mit
# einem daraus abgeleiteten. Die App belegt mit dem Schluessel getippte Saetze; ein getippter Satz,
# der wie ein Beleg-Satz lautet, ergaebe sonst ein gueltiges Zeichen fuer einen App-Start.
# Je handelndem Werkzeug ein eigener Zweck und damit ein eigener Schluessel: Ein Beleg fuer das eine
# Werkzeug gilt nie fuer ein anderes. Wortgleich mit ``core/desktop_beleg.py`` im Gehirn.
BELEG_ZWECKE = {
    "desktop_app": "desktop-app-beleg-v1",
    "desktop_hand_klick": "desktop-hand-klick-beleg-v1",
    "desktop_task_start": "desktop-task-start-beleg-v1",
    "desktop_task_step": "desktop-task-step-beleg-v1",
}
BELEG_ZWECK = BELEG_ZWECKE["desktop_app"]
BELEG_ORDNER = "belege"
BELEG_FELD = "beleg"
BELEG_ABGELEHNT = "nur_getippt: dieser Aufruf laeuft nur mit einem Beleg des Gehirns fuer einen getippten Satz"


def beleg_unterschluessel(schluessel: str, zweck: str = BELEG_ZWECK) -> bytes:
    import hmac

    return hmac.new(schluessel.encode("utf-8"), zweck.encode("utf-8"), hashlib.sha256).digest()


def beleg_text(werkzeug: str, argumente: Mapping[str, Any]) -> str:
    """Der gezeichnete Text: die Angaben, auf die es ankommt. Wortgleich mit dem Gehirn.

    App-Start: Programm und Modus. Hand-Klick: der Punkt. Aufgabenstart: Pruefsumme des Auftragstexts
    (nie der Text). Schritt: Aufgaben-Kennung, Art und die Pruefsumme aller uebrigen Angaben.
    """
    a = argumente
    summe = lambda text: hashlib.sha256(text.encode("utf-8")).hexdigest()  # noqa: E731
    if werkzeug == "desktop_app":
        return f"desktop-app {a.get('programm')} {a.get('modus')}"
    if werkzeug == "desktop_hand_klick":
        return f"hand-klick {a.get('x')} {a.get('y')}"
    if werkzeug == "desktop_task_start":
        return "task-start " + summe(str(a.get("task")))
    if werkzeug == "desktop_task_step":
        rest = {k: v for k, v in a.items()
                if isinstance(k, str) and k not in ("task_id", BELEG_FELD) and not k.startswith("_")}
        kanon = json.dumps(rest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return f"task-step {a.get('task_id')} {a.get('action')} " + summe(kanon)
    raise ValueError(f"kein Beleg fuer {werkzeug}")


def _beleg_einmal(zeichen: str, env: Mapping[str, str], jetzt: float) -> bool:
    """Verbraucht das Zeichen. True nur beim ersten Mal, auch ueber Prozesse und Neustarts hinweg.

    Je Zeichen eine leere Datei neben dem Aufgabenbuch (Name: Pruefsumme des Zeichens, nie das
    Zeichen selbst), exklusiv angelegt: Zwei Prozesse koennen nicht beide gewinnen. Laesst sich die
    Datei nicht anlegen, gilt der Beleg nicht (lieber zu als doppelt).
    """
    try:
        ordner = aufgaben.ordner(env) / BELEG_ORDNER
        ordner.mkdir(parents=True, exist_ok=True)
        for alt in ordner.iterdir():
            try:
                if jetzt - alt.stat().st_mtime > 2 * BELEG_FENSTER_S and time.time() - alt.stat().st_mtime > 2 * BELEG_FENSTER_S:
                    alt.unlink()
            except OSError:
                pass
        marke = ordner / hashlib.sha256(zeichen.encode("utf-8")).hexdigest()[:40]
        os.close(os.open(str(marke), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except (OSError, aufgaben.AufgabenFehler):
        return False


def beleg_satz(programm: str, modus: str) -> str:
    """Was gezeichnet wird. Muss mit ``core/desktop_app.py`` im Gehirn uebereinstimmen."""
    return f"desktop-app {programm} {modus}"


def _beleg_schluessel(env: Mapping[str, str]) -> str:
    pfad = (env.get(BELEG_SCHLUESSEL + "_FILE") or "").strip()
    if pfad:
        try:
            return Path(pfad).read_text(encoding="utf-8").strip()
        except OSError:
            return ""  # genannt, aber nicht lesbar: kein Schluessel, nie still auf die Umgebung ausweichen
    return (env.get(BELEG_SCHLUESSEL) or "").strip()


def beleg_gueltig(programm: str, modus: str, zeichen: Any, env: Mapping[str, str], *,
                  jetzt: Optional[float] = None) -> bool:
    """Beleg fuer den App-Start (siehe ``beleg_pruefen``)."""
    return beleg_pruefen("desktop_app", {"programm": programm, "modus": modus}, zeichen, env, jetzt=jetzt)


def beleg_verlangt(env: Mapping[str, str]) -> bool:
    return (env.get(NUR_GETIPPT) or "").strip() == "1"


def _ohne_beleg(werkzeug: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Prueft den Beleg (nur mit Schalter) und gibt die Angaben ohne ihn zurueck.

    Laeuft vor jeder Buchung und vor jeder Pruefung der uebrigen Angaben: Ohne gueltigen Beleg
    erfaehrt der Aufrufer nichts ausser der Ablehnung. Der Beleg erreicht danach keine weitere Stelle.
    """
    rest = {k: v for k, v in arguments.items() if k != BELEG_FELD}
    if beleg_verlangt(os.environ):
        try:
            gueltig = beleg_pruefen(werkzeug, rest, arguments.get(BELEG_FELD), os.environ)
        except Exception:  # noqa: BLE001 - z. B. nicht in Text wandelbare Angaben: zu
            gueltig = False
        if not gueltig:
            raise ToolError(BELEG_ABGELEHNT)
    return rest


def beleg_pruefen(werkzeug: str, argumente: Mapping[str, Any], zeichen: Any, env: Mapping[str, str], *,
                  jetzt: Optional[float] = None) -> bool:
    import hmac

    zweck = BELEG_ZWECKE.get(werkzeug)
    if zweck is None:
        return False
    schluessel = _beleg_schluessel(env)
    if len(schluessel) < BELEG_MINDESTLAENGE or not isinstance(zeichen, str) or len(zeichen) > 100:
        return False
    zeit_text, _, _ = zeichen.partition(".")
    if not zeit_text.isdigit() or len(zeit_text) > 12:
        return False
    jetzt = time.time() if jetzt is None else jetzt
    if abs(jetzt - int(zeit_text)) > BELEG_FENSTER_S:
        return False
    stoff = f"{int(zeit_text)}\n{beleg_text(werkzeug, argumente)}".encode("utf-8")
    erwartet = f"{int(zeit_text)}." + hmac.new(beleg_unterschluessel(schluessel, zweck), stoff, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(zeichen, erwartet):
        return False
    return _beleg_einmal(zeichen, env, jetzt)


def _stop_vor_dem_handeln() -> Optional[str]:
    """STOP noch einmal, direkt vor dem Start: Zwischen der ersten Pruefung und hier liegen Buchungen.

    None: weiter. Sonst die Meldung; ist die Datei nicht pruefbar, gilt das wie ein Halt.
    """
    try:
        return aufgaben.NOT_AUS if aufgaben.not_aus() else None
    except OSError:
        return BUCH_UNLESBAR


def _buch_belegt(exc: Exception) -> bool:
    """Jemand haelt die Datei; Windows laesst dann keinen Tausch zu. Beim Lesen macht das Buch daraus einen eigenen Fehler."""
    return isinstance(exc, OSError) or (
        isinstance(exc, aufgaben.AufgabenFehler) and str(exc).startswith("aufgabenbuch_unlesbar"))


def _eintragen(eintrag: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Ein Eintrag ins Buch mit mehreren Versuchen, solange die Datei nicht lesbar oder nicht schreibbar ist.

    Nach dem letzten Versuch kommt der Fehler durch. Jede andere Ablehnung (schon beendet, unbekannt) sofort.
    """
    for versuch in range(5):
        try:
            return eintrag()
        except (aufgaben.AufgabenFehler, OSError) as exc:
            if versuch == 4 or not _buch_belegt(exc):
                raise
            time.sleep(0.2)
    raise AssertionError("unerreichbar: der letzte Versuch kehrt zurueck oder wirft")


def _beenden(kennung: Any, *, zustand: Any, ergebnis: str) -> dict[str, Any]:
    def eintrag() -> dict[str, Any]:
        _nachtragen()
        return aufgaben.beenden(kennung, zustand=zustand, ergebnis=ergebnis)

    return _eintragen(eintrag)


def _schritt_abschliessen(kennung: str, nr: int, **ausgang: Any) -> dict[str, Any]:
    return _eintragen(lambda: aufgaben.schritt_abschliessen(kennung, nr, **ausgang))


# Getane Schritte, deren Ausgang nicht ins Buch kam: (Aufgabe, Nummer) -> Schritt. Im Buch stehen sie als "läuft" mit
# ok = None; der Denker saehe darin einen Klick ohne Ausgang und machte ihn vielleicht noch einmal. Gemerkt wird nur
# fuer eine Aufgabe (es laeuft nie mehr als eine), also hoechstens MAX_SCHRITTE Eintraege.
_NACHZUTRAGEN: dict[tuple[str, int], dict[str, Any]] = {}


def _merken(kennung: str, schritt: dict[str, Any]) -> None:
    for alt in [k for k in _NACHZUTRAGEN if k[0] != kennung]:
        del _NACHZUTRAGEN[alt]
    _NACHZUTRAGEN[(kennung, schritt["nr"])] = schritt


def _nachtragen() -> None:
    """Ein Versuch je gemerktem Schritt, ohne Warten; wirft nie. Nur eine belegte Datei laesst ihn gemerkt."""
    for (kennung, nr), schritt in list(_NACHZUTRAGEN.items()):
        try:
            aufgaben.schritt_abschliessen(
                kennung, nr, **{feld: schritt[feld] for feld in ("ok", "echt", "meldung", "dauer_ms")})
        except Exception as exc:  # noqa: BLE001 - das Nachtragen haelt weder den Stand noch einen Schritt auf
            if _buch_belegt(exc):
                continue
        del _NACHZUTRAGEN[(kennung, nr)]


def _mit_gemerkten(aufgabe: dict[str, Any]) -> dict[str, Any]:
    """Der Stand aus dem Buch, ergaenzt um die Ausgaenge, die noch nicht hineinkamen."""
    for (kennung, nr), gemerkt in _NACHZUTRAGEN.items():
        for schritt in aufgabe["schritte"] if aufgabe.get("id") == kennung else ():
            if isinstance(schritt, dict) and schritt.get("nr") == nr:
                schritt.update(gemerkt)
    return aufgabe


def _eigene_aufgabe_beenden(kennung: str, *, zustand: str, ergebnis: str) -> None:
    """Schliesst die kurze Aufgabe von ``_app`` und ``_hand_klick``. Deren Ausgang steht hier schon fest.

    Laesst sich die Datei nicht lesen oder nicht schreiben oder hat sie jemand veraendert, bleibt es bei der
    Antwort; die Aufgabe laeuft dann ab. Hat sie jemand waehrend des Wartens beendet, gilt dessen Eintrag.
    """
    try:
        _beenden(kennung, zustand=zustand, ergebnis=ergebnis)
    except Exception:  # noqa: BLE001 - gleich warum: Der Ausgang steht fest
        pass


def _app(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Programm starten oder vorholen, gebucht als eigene kurze Aufgabe im Aufgabenbuch.

    Das Buch ist die Spur, die App und Pruefer lesen: Aufgabe, ein Schritt "app" mit Programm und
    Modus, Ausgang. Not-Aus (STOP) und eine laufende Aufgabe lehnen ab, bevor etwas geschieht.
    Ohne VIBEMIND_DESKTOP_AUSFUEHREN=1 wird nur gebucht. Fenstertitel stehen nirgends.
    """
    empfangen = _uhr()
    _nur(arguments, {"programm", "modus", "beleg"})
    ohne = _ohne_beleg("desktop_app", arguments)
    eingang = min(empfangen, _eingang(arguments))
    arguments = ohne
    schluessel, modus = arguments.get("programm"), arguments.get("modus")
    if schluessel not in app_start.PROGRAMME:
        raise ToolError("eingabe_ungueltig: programm muss eines von " + ", ".join(app_start.PROGRAMME) + " sein")
    if modus not in app_start.MODI:
        raise ToolError("eingabe_ungueltig: modus muss oeffnen oder vorholen sein")
    name = app_start.PROGRAMME[schluessel]["name"]
    trocken = not _ausfuehren_erlaubt(os.environ)
    text = f"App: {name} " + ("öffnen" if modus == "oeffnen" else "nach vorn holen")
    aufgabe = aufgaben.beginnen(text, trocken=trocken)
    kennung = aufgabe["id"]
    start = time.monotonic()
    ok, echt, meldung = False, False, ""
    ergebnis = {"getan": "trocken" if trocken else "nichts", "fenster_da": None, "vorn": None, "gesperrt_uebersprungen": 0}
    try:
        _, schritt = aufgaben.schritt_beginnen(
            kennung, art="app", angaben={"programm": schluessel, "modus": modus}, braucht_blick=False)
        try:
            halt = _stop_vor_dem_handeln()
            if halt:
                meldung = halt
            elif _zu_spaet(eingang):
                meldung = "start_zu_spaet: der Rechner war zu langsam; nichts gestartet und nichts nach vorn geholt"
            elif trocken:
                ok, meldung = True, "trocken: gebucht, nicht ausgeführt"
            else:
                echt = True  # ab hier kann Windows gehandelt haben
                ergebnis = app_start.ausfuehren(schluessel, modus, darf=lambda: _darf_weiter(kennung, eingang))
                ok = ergebnis["getan"] in ("vorgeholt", "gestartet")
                meldung = app_start.meldung(ergebnis)
        except app_start.AppFehler as exc:
            meldung = str(exc)
        except OSError:
            meldung = "start_fehlgeschlagen: Windows hat das Programm nicht gestartet"
        try:
            _schritt_abschliessen(kennung, schritt["nr"], ok=ok, echt=echt, meldung=meldung,
                                  dauer_ms=int((time.monotonic() - start) * 1000))
        except Exception:  # noqa: BLE001 - gleich warum: Der Ausgang steht fest, nur das Nachtragen ist gescheitert
            pass
    except (aufgaben.AufgabenFehler, OSError) as exc:
        meldung = BUCH_UNLESBAR if isinstance(exc, OSError) else str(exc)
    _eigene_aufgabe_beenden(kennung, zustand="fertig" if ok else "fehlgeschlagen", ergebnis=f"{text}: {meldung}")
    return {
        "task_id": kennung, "programm": schluessel, "modus": modus, "trocken": trocken, "ok": ok, "echt": echt,
        "getan": ergebnis["getan"], "fenster_da": ergebnis.get("fenster_da"),
        "vorn": ergebnis.get("vorn") if isinstance(ergebnis.get("vorn"), bool) else None,
        # Programm eines Fensters, das ueber dem Fenster liegt (etwa "immer im Vordergrund"); sonst None.
        "verdeckt_von": blick.programm_kurz(ergebnis["verdeckt_von"]) if ergebnis.get("verdeckt_von") else None,
        "gesperrt_uebersprungen": int(ergebnis.get("gesperrt_uebersprungen") or 0),
        "meldung": meldung[:200], "dauer_ms": int((time.monotonic() - start) * 1000),
    }


def _hand_klick(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Einen Klick aus der Ansicht durchreichen, gebucht als kurze Aufgabe "Hand: Klick".

    Abgelehnt wird mit einem Grund-Code, nie mit einem Fenstertitel:
    ``not_aus`` (STOP), ``aufgabe_laeuft`` (Agent arbeitet), ``aufgabe_beendet`` (inzwischen von aussen
    beendet oder abgelaufen), ``aufgabenbuch_unlesbar`` (STOP oder Aufgabe nicht pruefbar oder Schritt nicht
    buchbar), ``klick_zu_spaet`` (das Gehirn wartet nicht mehr), ``gesperrt`` (Fenster unter dem Punkt steht
    auf der Sperrliste), ``fenster_unlesbar`` (Fenster oder sein Programm nicht bestimmbar, im Zweifel
    nicht klicken). Nimmt der Dienst den Klick nicht an oder meldet er keinen Erfolg, steht der Code des Fehlers
    da (etwa ``dienst_fehler``).

    ``klick_ungewiss`` ist keine Ablehnung: Der Klick ging hinaus, eine brauchbare Antwort kam nicht. Er kann
    angekommen sein, darum steht das so in der Antwort (``echt`` ist wahr), im Schritt und in der Aufgabe.

    Liegt STOP schon beim Eintritt oder laeuft eine Aufgabe, laesst sich nichts buchen (das Buch lehnt dann
    selbst ab); das kommt nur in der Antwort zurueck. Was nach dem Buchen ablehnt, steht mit Punkt im Buch.

    Reihenfolge direkt vor dem Klick, wie in ``_task_step``: erst das Buch (Lesen kann bei ueberlasteter
    Platte dauern), dann die Frist, zuletzt das Fenster unter dem Punkt; danach wird geklickt.
    """
    empfangen = _uhr()
    _nur(arguments, {"x", "y", "beleg"})
    ohne = _ohne_beleg("desktop_hand_klick", arguments)
    eingang = min(empfangen, _eingang(arguments))
    arguments = ohne
    punkt = {"x": _ganzzahl(arguments, "x", lo=-20000, hi=20000), "y": _ganzzahl(arguments, "y", lo=-20000, hi=20000)}
    trocken = not _ausfuehren_erlaubt(os.environ)
    antwort = {**punkt, "trocken": trocken, "ok": False, "echt": False, "task_id": None, "grund": None}
    if aufgaben.not_aus():
        return {**antwort, "grund": "not_aus"}
    offene = aufgaben.letzte()
    if offene and offene["zustand"] == aufgaben.OFFEN:
        return {**antwort, "grund": "aufgabe_laeuft"}
    try:
        aufgabe = aufgaben.beginnen("Hand: Klick", trocken=trocken)
    except aufgaben.AufgabenFehler as exc:
        return {**antwort, "grund": str(exc).split(":", 1)[0]}
    kennung = aufgabe["id"]
    start = time.monotonic()
    ok, echt, grund, meldung = False, False, None, ""
    ungewiss = ""  # Code des Fehlers, wenn der Klick trotzdem angekommen sein kann
    try:
        _, schritt = aufgaben.schritt_beginnen(
            kennung, art="click", angaben={**punkt, "quelle": "hand"}, braucht_blick=False)
        try:
            aufgaben.noch_erlaubt(kennung)
        except (aufgaben.AufgabenFehler, OSError) as exc:
            meldung = BUCH_UNLESBAR if isinstance(exc, OSError) else str(exc)
        if not meldung and _zu_spaet(eingang):
            meldung = "klick_zu_spaet: der Rechner war zu langsam; nichts geklickt"
        if not meldung:
            unter = blick.fenster_unter_punkt(punkt["x"], punkt["y"])
            if unter is None:
                meldung = "fenster_unlesbar: das Fenster unter dem Punkt ist nicht lesbar"
            elif blick.gesperrt(unter.get("programm"), unter.get("titel")):
                meldung = "gesperrt: das Fenster unter dem Punkt steht auf der Sperrliste"
            elif _ohne_programm(unter.get("programm")):
                meldung = "fenster_unlesbar: das Programm des Fensters unter dem Punkt ist nicht bekannt"
        if meldung:
            grund = meldung.split(":", 1)[0]
        elif trocken:
            ok, meldung = True, "trocken: gebucht, nicht ausgeführt"
        else:
            echt = True  # ab hier kann der Dienst geklickt haben
            try:
                ok = _handeln("/api/mcp/click", punkt, eingang)["success"]
                meldung = "ausgeführt" if ok else "dienst_fehler: der Desktop-Dienst meldet keinen Erfolg"
                grund = None if ok else "dienst_fehler"
            except AusgangUngewiss as exc:
                ungewiss, grund = str(exc).split(":", 1)[0], "klick_ungewiss"
                meldung = f"klick_ungewiss: der Klick kann angekommen sein ({exc})"
            except ToolError as exc:
                meldung, grund = str(exc), str(exc).split(":", 1)[0]
        try:
            _schritt_abschliessen(kennung, schritt["nr"], ok=ok, echt=echt, meldung=meldung,
                                  dauer_ms=int((time.monotonic() - start) * 1000))
        except Exception:  # noqa: BLE001 - gleich warum: Der Ausgang steht fest, nur das Nachtragen ist gescheitert
            pass
    except (aufgaben.AufgabenFehler, OSError) as exc:
        grund = (BUCH_UNLESBAR if isinstance(exc, OSError) else str(exc)).split(":", 1)[0]
    if ok:
        ausgang = "durchgereicht" if echt else "gebucht"
    else:
        ausgang = f"ungewiss ({ungewiss})" if ungewiss else f"abgelehnt ({grund})"
    _eigene_aufgabe_beenden(kennung, zustand="fertig" if ok else "fehlgeschlagen", ergebnis=f"Hand: Klick {ausgang}")
    return {**antwort, "ok": ok, "echt": echt, "task_id": kennung, "grund": grund}


def _fund_auf_dem_bildschirm(ergebnis: Mapping[str, Any]) -> bool:
    """Hat die Suche jetzt etwas auf dem Bildschirm gefunden?

    ``success`` allein genuegt nicht: Der Desktop-Dienst kann es auch ohne Fundort melden, und ein Treffer aus
    seinem Zwischenspeicher (``source`` "pattern_store") stammt aus einer frueheren Suche.
    """
    ort = ergebnis.get("element_location")
    return (ergebnis.get("success") is True
            and not str(ergebnis.get("source") or "").startswith("pattern_store")
            and isinstance(ort, Mapping) and ort.get("x") is not None and ort.get("y") is not None)


def _find(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Sucht einen Text auf dem Bildschirm; nicht, solange ``_bildschirm_gesperrt``: Schon ein Fund verriete etwas."""
    _nur(arguments, {"text"})
    gesucht = _text(arguments, "text", hoechstens=200)
    if _bildschirm_gesperrt():
        return {"success": False, "gesperrt": True}
    antwort = _http("POST", "/api/mcp/find-element", {"text": gesucht}, timeout=SCHRITT_TIMEOUT)
    if not isinstance(antwort, Mapping):
        raise ToolError("dienst_fehler: unlesbare Antwort bei /api/mcp/find-element")
    felder = ("success", "source", "element_location", "element", "matched_text", "confidence", "note", "error")
    return {k: antwort[k] for k in felder if k in antwort}


def _screenshot(arguments: Mapping[str, Any]) -> dict[str, Any]:
    _nur(arguments, {"monitor"})
    monitor = _ganzzahl({"monitor": arguments.get("monitor", 1)}, "monitor", lo=1, hi=8)
    # Gleiche Regel wie beim Bildschirmtext. Lassen sich die Elemente nicht pruefen, wirft die Pruefung:
    # ebenfalls kein Bild. Der Bild-Dienst wird dann gar nicht gefragt, und es entsteht keine Datei.
    if _bildschirm_gesperrt():
        raise ToolError("gesperrt: kein Bildschirmfoto, solange ein gesperrtes Fenster "
                        "(Kennwort, Bank, Anmeldung oder privat) sichtbar oder die Fensterliste nicht lesbar ist")
    antwort = _http("GET", f"/api/desktop/screenshot?monitor={monitor}", timeout=LESE_TIMEOUT)
    bild = (antwort.get("screenshot") or {}) if isinstance(antwort, Mapping) else {}
    try:
        roh = base64.b64decode(bild.get("data") or "", validate=True)
    except ValueError:
        roh = b""
    if not roh:
        raise ToolError("dienst_fehler: der Desktop-Dienst hat kein Bild geliefert")
    ziel = aufgaben.ordner() / "bilder"
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / (time.strftime("%Y%m%d-%H%M%S") + f"-m{monitor}.jpg")
    pfad.write_bytes(roh)
    return {
        "pfad": str(pfad),
        "bytes": len(roh),
        "sha256": hashlib.sha256(roh).hexdigest(),
        "breite": bild.get("width", 0),
        "hoehe": bild.get("height", 0),
        "monitor": monitor,
    }


def _schritt_auftrag(arguments: Mapping[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any], str]:
    """Aus den Angaben: Art, was ins Buch kommt, was an den Dienst geht, Pfad am Dienst."""
    art = arguments.get("action")
    if art == "click":
        _nur(arguments, {"task_id", "action", "x", "y", "why"})
        punkt = {"x": _ganzzahl(arguments, "x", lo=-20000, hi=20000), "y": _ganzzahl(arguments, "y", lo=-20000, hi=20000)}
        return art, punkt, punkt, "/api/mcp/click"
    if art == "type":
        _nur(arguments, {"task_id", "action", "text", "why"})
        text = _text(arguments, "text", hoechstens=MAX_TEXT_ZEICHEN)
        # Getippter Text kann vertraulich sein. Ins Buch kommt nur die Länge.
        return art, {"zeichen": len(text)}, {"text": text}, "/api/mcp/type"
    if art == "key":
        _nur(arguments, {"task_id", "action", "key", "why"})
        taste = _text(arguments, "key", hoechstens=20)
        return art, {"key": taste}, {"key": taste}, "/api/mcp/key"
    if art == "hotkey":
        _nur(arguments, {"task_id", "action", "keys", "why"})
        tasten = arguments.get("keys")
        if not isinstance(tasten, list) or not 2 <= len(tasten) <= 4 or not all(
            isinstance(t, str) and 0 < len(t) <= 20 for t in tasten
        ):
            raise ToolError("eingabe_ungueltig: keys muss 2 bis 4 Tastennamen enthalten")
        return art, {"keys": tasten}, {"keys": tasten}, "/api/mcp/hotkey"
    if art == "scroll":
        _nur(arguments, {"task_id", "action", "direction", "amount", "why"})
        richtung = arguments.get("direction")
        if richtung not in ("up", "down"):
            raise ToolError("eingabe_ungueltig: direction muss up oder down sein")
        menge = _ganzzahl({"amount": arguments.get("amount", 3)}, "amount", lo=1, hi=20)
        angaben = {"direction": richtung, "amount": menge}
        return art, angaben, angaben, "/api/mcp/scroll"
    if art == "wait":
        _nur(arguments, {"task_id", "action", "seconds", "why"})
        sekunden = arguments.get("seconds", 1)
        if isinstance(sekunden, bool) or not isinstance(sekunden, (int, float)) or not 0 <= sekunden <= MAX_WARTEN_SEKUNDEN:
            raise ToolError(f"eingabe_ungueltig: seconds muss von 0 bis {MAX_WARTEN_SEKUNDEN} sein")
        return art, {"seconds": sekunden}, {}, ""
    if art == "note":
        _nur(arguments, {"task_id", "action", "text"})
        return art, {"notiz": _text(arguments, "text", hoechstens=MAX_NOTIZ_ZEICHEN)}, {}, ""
    if art in APP_SCHRITTE:
        _nur(arguments, {"task_id", "action", "programm", "why"})
        programm = arguments.get("programm")
        if programm not in app_start.PROGRAMME:
            raise ToolError("eingabe_ungueltig: programm muss eines von " + ", ".join(app_start.PROGRAMME) + " sein")
        return art, {"programm": programm}, {}, ""
    raise ToolError("eingabe_ungueltig: action muss eine von " + ", ".join(ARTEN) + " sein")


# Ausgang eines Tipp-Schritts (Lauf 51: zwei Schritte "ok/ausgefuehrt", nichts kam an). Der
# Desktop-Dienst tippt nur noch in ein geprueftes Textfeld und sagt, ob der Text angekommen ist.
TIPP_FEHLER = {
    "kein_textziel": "kein_textziel: kein Textfeld hat den Fokus; nichts gesendet",
    "kennwortfeld": "kennwortfeld: der Fokus liegt in einem Kennwortfeld; nichts gesendet",
    "ziel_nicht_pruefbar": "ziel_nicht_pruefbar: der Fokus ist nicht lesbar; nichts gesendet",
    "zwischenablage_nicht_gesetzt": ("zwischenablage_nicht_gesetzt: der Dienst konnte den Text nicht in die "
                                     "Zwischenablage legen; nichts gesendet"),
    "nicht_angekommen": "nicht_angekommen: gesendet, aber der Text des Feldes ist unverändert",
}
TIPP_UNGEPRUEFT = "ausgeführt, Wirkung ungeprüft: der Desktop-Dienst prüft das Ziel nicht"
TIPP_NICHT_LESBAR = "ausgeführt, Wirkung nicht lesbar: das Feld zeigt seinen Text nicht"
TIPP_ANGEKOMMEN = "ausgeführt: Text im Feld angekommen"


def _tipp_ausgang(antwort: Mapping[str, Any], ok: bool, meldung: str) -> tuple[bool, str]:
    """(echt, meldung) eines Tipp-Schritts aus der Antwort des Desktop-Dienstes.

    ``echt`` ist False, wenn der Dienst ausdruecklich nichts gesendet hat. Ein aelterer Dienst
    ohne das Feld ``arrived`` hat blind getippt: Das steht dann in der Meldung.
    """
    echt = antwort.get("sent") is not False
    if not ok:
        return echt, TIPP_FEHLER.get(str(antwort.get("error")), meldung)
    if "arrived" not in antwort:
        return echt, TIPP_UNGEPRUEFT
    if antwort.get("arrived") is True:
        return echt, TIPP_ANGEKOMMEN
    return echt, TIPP_NICHT_LESBAR


BUCH_UNLESBAR = "aufgabenbuch_unlesbar: der Aufgaben-Ordner ist nicht les- oder schreibbar"
SCHRITT_GESPERRT = ("Das aktive Fenster steht auf der Sperrliste (Kennwort, Bank, Anmeldung, privat oder eine "
                    "Datei mit Zugangsdaten); dort wird nichts geklickt und nichts getippt. Klick ein anderes Fenster an "
                    "und gib den Auftrag noch einmal.")


# Ein Mausklick trifft das OBERSTE Fenster am Punkt, nicht das aktive (am Geraet gesehen, 01.12.2026:
# Die VibeMind-App lag "immer im Vordergrund" ueber dem Editor; Windows nannte den Editor aktiv, zwei
# Klicks auf Punkte des Editors landeten in der App). Sperrliste, Elementliste und Vertrag pruefen
# das aktive Fenster. Darum wird vor einem Klick geprueft, dass genau dieses Fenster unter dem Punkt
# liegt; vor dem Scrollen dasselbe fuer die Stelle des Mauszeigers (dorthin geht das Mausrad).
PUNKT_VERDECKT = "punkt_verdeckt: "
VERDECKT_HINWEIS = "; Ziel verdeckt von "


def punkt_verdeckt_meldung(programm: Any) -> str:
    """Nur der Programmname des Fensters darueber, nie sein Titel."""
    return (PUNKT_VERDECKT + f"unter dem Punkt liegt ein Fenster von {blick.programm_kurz(programm)}, "
            "nicht das geprüfte; nichts gesendet")
PUNKT_UNPRUEFBAR = "punkt_nicht_pruefbar: das Fenster unter dem Punkt ist nicht bestimmbar; nichts gesendet"


def _punkt_pruefen(aktiv: Mapping[str, Any], art: str, an_dienst: Mapping[str, Any]) -> Optional[str]:
    """None, wenn der Klick (oder das Scrollen) das gepruefte aktive Fenster trifft; sonst die Meldung.

    Steht in genau diesem Fenster inzwischen etwas Gesperrtes (Reiterwechsel), ist es ``FENSTER_GESPERRT``; ist
    sein Programm nicht bekannt, ``PUNKT_UNPRUEFBAR``.
    """
    if art == "click":
        punkt: Any = (an_dienst.get("x"), an_dienst.get("y"))
    elif art == "scroll":
        punkt = blick.mauszeiger()
    else:
        return None
    hwnd = aktiv.get("hwnd")
    if punkt is None or not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd == 0:
        return PUNKT_UNPRUEFBAR
    unter = blick.fenster_unter_punkt(punkt[0], punkt[1])
    if not isinstance(unter, Mapping) or not isinstance(unter.get("hwnd"), int):
        return PUNKT_UNPRUEFBAR
    if unter["hwnd"] != hwnd:
        return punkt_verdeckt_meldung(unter.get("programm"))
    if blick.gesperrt(unter.get("programm"), unter.get("titel")):
        return FENSTER_GESPERRT
    return PUNKT_UNPRUEFBAR if _ohne_programm(unter.get("programm")) else None


# Tasten gehen an das Fenster, das im Moment des Sendens vorn liegt. Geprueft wurde das, was zu Beginn der
# Fensterpruefung vorn lag; dazwischen liegen bis zu 45 s. Darum wird direkt vor dem Senden noch einmal gelesen.
FENSTER_GEWECHSELT = "fenster_gewechselt: das aktive Fenster ist nicht mehr das geprüfte; nichts gesendet"
FENSTER_UNPRUEFBAR = "fenster_nicht_pruefbar: das aktive Fenster ist nicht bestimmbar; nichts gesendet"
FENSTER_GESPERRT = "gesperrt: aktives Fenster auf der Sperrliste"


def _fensterkennung(wert: Any) -> Optional[int]:
    """Ein hwnd, vergleichbar gemacht; None, wenn es keines ist.

    Der Desktop-Dienst liest es als 32-Bit-Zahl mit Vorzeichen, ``blick`` als Zeiger ohne. Windows benutzt
    davon nur 32 Bit: Ohne die Angleichung waere ein Fenster ab 0x80000000 nie dasselbe.
    """
    if not isinstance(wert, int) or isinstance(wert, bool):
        return None
    return (wert & 0xFFFFFFFF) or None


def _vordergrund_pruefen(aktiv: Mapping[str, Any], art: str) -> Optional[str]:
    """None, wenn Tippen und Tasten jetzt noch das gepruefte Fenster treffen; sonst die Meldung ohne Titel und Namen.

    Fuer Klick und Scrollen gilt ``_punkt_pruefen``. Im selben Fenster kann inzwischen etwas Gesperrtes stehen
    (Reiterwechsel): Dann ``FENSTER_GESPERRT``. Geprueft werden hier nur Programm und Titel, nicht die Elemente.
    Kam der Titel nicht an (``unlesbar``), reicht das Programm fuer die Sperre, aber nie zum Senden. Ebenso reicht
    der Titel, wenn das Programm nicht bekannt ist.
    """
    if art not in ("type", "key", "hotkey"):
        return None
    vorn = blick.vordergrund()
    geprueft = _fensterkennung(aktiv.get("hwnd"))
    jetzt = _fensterkennung(vorn.get("hwnd")) if isinstance(vorn, Mapping) else None
    if geprueft is None or jetzt is None:
        return FENSTER_UNPRUEFBAR
    if jetzt != geprueft:
        return FENSTER_GEWECHSELT
    if blick.gesperrt(vorn.get("programm"), vorn.get("titel")):
        return FENSTER_GESPERRT
    return FENSTER_UNPRUEFBAR if vorn.get("unlesbar") or _ohne_programm(vorn.get("programm")) else None


# Das Gehirn wartet 60 s auf eine Antwort (CAPABILITY_HTTP_TIMEOUT_S). Dauert es hier laenger, gilt der Aufruf dort
# als gescheitert: Am 23.12.2026 brauchte das Anlegen der Aufgabendatei bei ueberlasteter Platte fast drei Minuten.
# Dann darf weder eine Aufgabe offen bleiben noch ein Klick nachkommen.
ANTWORT_FRIST_S = 45
# Bis hier, ebenfalls ab dem Eingang, wartet der Dienst auf den Ausgang eines gesendeten Schritts. Danach bleiben noch
# das Nachtragen im Buch (bis zu fuenf Versuche) und die Antwort, bevor das Gehirn aufgibt.
HANDELN_FRIST_S = 55
START_ZU_SPAET = "Zu spät angelegt: Auf diesen Start wartet niemand mehr."
_uhr = time.monotonic


def _eingang(arguments: Mapping[str, Any]) -> float:
    """Seit wann das Gehirn wartet, auf ``_uhr``. Erst nach ``_ohne_beleg`` rufen: Dann ist das Zeichen geprueft.

    OpenFang laesst Aufrufe nacheinander durch. Diese Wartezeit steht nur im Zeichen, das unmittelbar vor dem
    Aufruf entsteht; ohne Zeichen zaehlt die Zeit ab hier.
    """
    if not beleg_verlangt(os.environ):
        return _uhr()
    return _uhr() - max(0.0, time.time() - int(str(arguments[BELEG_FELD]).partition(".")[0]))


def _zu_spaet(eingang: float) -> bool:
    return _uhr() - eingang > ANTWORT_FRIST_S


def _darf_weiter(kennung: str, eingang: float) -> bool:
    """Darf ein App-Start noch auf sein Fenster warten und es nach vorn holen?

    Nein nach STOP, wenn die Aufgabe beendet oder abgelaufen ist, wenn das Buch nicht lesbar ist, und wenn das
    Gehirn bald aufgibt: Die Zeit nach ``ANTWORT_FRIST_S`` bleibt fuer das Buchen und die Antwort.
    """
    try:
        aufgaben.noch_erlaubt(kennung)
    except (aufgaben.AufgabenFehler, OSError):
        return False
    return not _zu_spaet(eingang)


def _task_start(arguments: Mapping[str, Any]) -> dict[str, Any]:
    empfangen = _uhr()
    _nur(arguments, {"task", "beleg"})
    ohne = _ohne_beleg("desktop_task_start", arguments)
    eingang = min(empfangen, _eingang(arguments))
    arguments = ohne
    aufgabe = aufgaben.beginnen(arguments.get("task"), trocken=not _ausfuehren_erlaubt(os.environ))
    if _zu_spaet(eingang):
        _beenden(aufgabe["id"], zustand="abgebrochen", ergebnis=START_ZU_SPAET)
        raise ToolError("start_zu_spaet: der Rechner war zu langsam; die Aufgabe ist geschlossen, getan wurde nichts")
    return aufgabe


def _schritt_ablehnen(kennung: str, nr: int, start: float, meldung: str) -> dict[str, Any]:
    """Schließt einen gebuchten Schritt, bei dem nichts gesendet wurde. Die Aufgabe selbst bleibt, wie sie ist."""
    schritt = _schritt_abschliessen(
        kennung, nr, ok=False, echt=False, meldung=meldung, dauer_ms=int((time.monotonic() - start) * 1000))
    return {"task_id": kennung, "schritt": schritt}


def _noch_erlaubt(kennung: str, nr: int, start: float) -> None:
    """Not-Aus, Zustand und Laufzeit unmittelbar vor dem Handeln. Wirft ToolError, der Schritt ist dann geschlossen."""
    try:
        aufgaben.noch_erlaubt(kennung)
        return
    except aufgaben.AufgabenFehler as exc:
        meldung = str(exc)
    except OSError:
        meldung = BUCH_UNLESBAR
    try:
        _schritt_ablehnen(kennung, nr, start, meldung)
    except (aufgaben.AufgabenFehler, OSError):
        pass  # der Grund der Ablehnung geht vor
    raise ToolError(meldung)


def _schritt_gesperrt(kennung: str, nr: int, start: float, sperre: Optional[Mapping[str, str]]) -> NoReturn:
    """Das Fenster steht auf der Sperrliste: Schritt und Aufgabe schließen, dann ToolError."""
    try:
        _schritt_ablehnen(kennung, nr, start, FENSTER_GESPERRT)
    except (aufgaben.AufgabenFehler, OSError):
        pass  # nur das Nachtragen ist gescheitert; der Grund geht vor, und die Aufgabe endet trotzdem
    try:
        _beenden(kennung, zustand="abgebrochen", ergebnis=SCHRITT_GESPERRT)
    except (aufgaben.AufgabenFehler, OSError):
        pass  # schon beendet oder die Datei bleibt belegt: der Schritt bleibt abgelehnt
    # In Klammern der Grund fuer die Meldung des Gehirns, feste Form (siehe _fenster_pruefen).
    zusatz = " ".join(f"{k}={v}" for k, v in (sperre or {}).items())
    raise ToolError(f"gesperrt: {SCHRITT_GESPERRT} [{zusatz}]")


def _task_step(arguments: Mapping[str, Any]) -> dict[str, Any]:
    empfangen = _uhr()
    # Zuerst der Beleg (nur mit Schalter): ohne ihn wird nichts geprueft, gebucht oder ausgefuehrt.
    ohne = _ohne_beleg("desktop_task_step", arguments)
    eingang = min(empfangen, _eingang(arguments))
    arguments = ohne
    art, ins_buch, an_dienst, pfad = _schritt_auftrag(arguments)
    kennung = arguments.get("task_id")
    warum = arguments.get("why")
    if isinstance(warum, str) and warum.strip():
        ins_buch = {**ins_buch, "warum": warum.strip()[:120]}
    _nachtragen()
    # Not-Aus, Laufzeit und Obergrenze werden hier vor jedem einzelnen Schritt geprüft.
    aufgabe, begonnen = aufgaben.schritt_beginnen(kennung, art=art, angaben=ins_buch, braucht_blick=art not in OHNE_BLICK)

    start = time.monotonic()
    # Sperrliste im Moment des Schritts (Lauf 50): Geprueft wurde bisher nur beim Lesen. Wechselt
    # danach das aktive Fenster oder der Reiter, traefe der Schritt etwas, das niemand gesehen hat.
    # Vor jedem handelnden Schritt laeuft deshalb dieselbe Pruefung wie vor dem Lesen, auch im
    # Trockenlauf. Der Schritt steht dann als nicht ausgefuehrt im Aufgabenbuch.
    if art not in OHNE_BLICK:
        try:
            aktiv, sperre = _fenster_pruefen()
        except ToolError as exc:
            # Elemente oder Programm nicht pruefbar: kein Schritt, die Aufgabe laeuft weiter (wie ein Dienstfehler).
            return _schritt_ablehnen(kennung, begonnen["nr"], start, str(exc))
        if aktiv is None:
            _schritt_gesperrt(kennung, begonnen["nr"], start, sperre)

    if art not in OHNE_HANDLUNG:
        # Die Fensterpruefung dauert bis zu 45 s. Not-Aus und Zustand gelten im Moment des Sendens, nicht des
        # Buchens. Reihenfolge: erst das Buch (Lesen kann bei ueberlasteter Platte dauern), dann die Frist,
        # zuletzt das Fenster; danach wird gesendet.
        _noch_erlaubt(kennung, begonnen["nr"], start)
        if _zu_spaet(eingang):
            return _schritt_ablehnen(kennung, begonnen["nr"], start,
                                     "schritt_zu_spaet: der Rechner war zu langsam; nichts ausgeführt")
    if art not in OHNE_BLICK:
        # Trifft der Klick, das Scrollen oder die Taste ueberhaupt das gepruefte Fenster? Sonst kein Schritt;
        # die Aufgabe laeuft weiter, der Aufrufer entscheidet (die Schleife beendet sie mit Grund).
        abweichung = _punkt_pruefen(aktiv, art, an_dienst) or _vordergrund_pruefen(aktiv, art)
        if abweichung == FENSTER_GESPERRT:
            _schritt_gesperrt(kennung, begonnen["nr"], start, {"grund": "fenster"})
        if abweichung:
            return _schritt_ablehnen(kennung, begonnen["nr"], start, abweichung)

    ok, echt, meldung = True, False, "ausgeführt"
    if art in OHNE_BLICK:
        aktiv = None
    try:
        if art in APP_SCHRITTE:
            # Ein Schritt der laufenden Aufgabe (das Werkzeug desktop_app braeuchte eine eigene Aufgabe,
            # und es laeuft nur eine). Gestartet wird nur mit "oeffnen".
            if aufgabe["trocken"] or not _ausfuehren_erlaubt(os.environ):
                meldung = "trocken: gebucht, nicht ausgeführt"
            else:
                echt = True
                ausgang = app_start.ausfuehren(ins_buch["programm"], art, darf=lambda: _darf_weiter(kennung, eingang))
                ok = ausgang["getan"] in ("vorgeholt", "gestartet")
                meldung = app_start.meldung(ausgang)
        elif art == "wait":
            time.sleep(float(ins_buch["seconds"]))
            meldung = "gewartet"
        elif art == "note":
            meldung = "vermerkt"
        elif aufgabe["trocken"] or not _ausfuehren_erlaubt(os.environ):
            meldung = "trocken: gebucht, nicht ausgeführt"
        else:
            echt = True  # ab hier kann der Dienst gehandelt haben, auch wenn die Antwort ausbleibt
            antwort = _handeln(pfad, an_dienst, eingang)
            ok = antwort["success"]
            if not ok:
                meldung = "der Desktop-Dienst meldet keinen Erfolg"
            if art == "type":
                echt, meldung = _tipp_ausgang(antwort, ok, meldung)
            # Tasten gehen an das aktive Fenster, auch wenn ein anderes darueber liegt. Dann sieht
            # niemand, was getippt wurde: Das steht beim Schritt dabei (nur der Programmname).
            if ok and echt and art in ("type", "key", "hotkey") and aktiv is not None:
                darueber = blick.verdeckt_von(aktiv.get("hwnd"))
                if darueber:
                    meldung = meldung + VERDECKT_HINWEIS + darueber
    except AusgangUngewiss as exc:
        ok, meldung = False, f"schritt_ungewiss: der Schritt kann angekommen sein ({exc})"
    except ToolError as exc:
        ok, meldung = False, str(exc)
    except app_start.AppFehler as exc:
        ok, meldung = False, str(exc)
    except OSError:
        if art not in APP_SCHRITTE:
            raise
        ok, meldung = False, "start_fehlgeschlagen: Windows hat das Programm nicht gestartet"
    dauer_ms = int((time.monotonic() - start) * 1000)
    try:
        schritt = _schritt_abschliessen(kennung, begonnen["nr"], ok=ok, echt=echt, meldung=meldung, dauer_ms=dauer_ms)
    except Exception:  # noqa: BLE001 - gleich warum: Nach dem Handeln darf nur das Nachtragen scheitern
        if not echt:
            raise
        # Ein Fehler hiesse beim Gehirn "abgelehnt", obwohl gehandelt wurde. Darum derselbe Schritt, wie er im Buch
        # stuende (Meldung ebenso gekuerzt), mit dem Merkmal, dass er dort fehlt.
        schritt = {**begonnen, "ok": bool(ok), "echt": True, "meldung": meldung[:200], "dauer_ms": dauer_ms,
                   "nicht_im_buch": True}
        _merken(kennung, schritt)
    return {"task_id": kennung, "schritt": schritt}


def call_tool(name: str, arguments: Mapping[str, Any]) -> Any:
    try:
        if name == "desktop_status":
            _nur(arguments, set())
            return _status()
        if name == "desktop_blick":
            _nur(arguments, set())
            return _blick()
        if name == "desktop_fenster":
            _nur(arguments, set())
            return _fenster()
        if name == "desktop_app":
            return _app(arguments)
        if name == "desktop_hand_klick":
            return _hand_klick(arguments)
        if name in BLICK_WERKZEUGE:
            if name == "desktop_find":
                ergebnis = _find(arguments)
                gesehen = _fund_auf_dem_bildschirm(ergebnis)
            else:
                _nur(arguments, set())
                ergebnis = _screen_read() if name == "desktop_screen_read" else _elements()
                gesehen = ergebnis.get("gesperrt") is not True and "programm_unbekannt" not in ergebnis
            # Nur ein gelungener Blick zählt. Ein gesperrtes Lesen hat nichts gesehen, ebenso eines, bei dem
            # Windows das Programm nicht nennt (die Antwort kommt dann ohne Inhalt): Danach darf
            # kein Schritt folgen, als wäre der Bildschirm geprüft worden. Eine Suche hat nur etwas
            # gesehen, wenn sie auf dem Bildschirm etwas gefunden hat.
            if gesehen:
                aufgaben.hingesehen()
            return ergebnis
        if name == "desktop_screenshot":
            return _screenshot(arguments)
        if name == "desktop_task_start":
            return _task_start(arguments)
        if name == "desktop_task_step":
            return _task_step(arguments)
        if name == "desktop_task_finish":
            _nur(arguments, {"task_id", "state", "result"})
            return _beenden(
                arguments.get("task_id"), zustand=arguments.get("state"), ergebnis=str(arguments.get("result") or "")
            )
        if name == "desktop_task_status":
            _nur(arguments, {"task_id"})
            _nachtragen()
            if arguments.get("task_id"):
                # not_aus steht dabei, damit die Schleife den Not-Aus VOR einem Modellaufruf sieht
                # (Lauf 51: nach STOP lief noch eine Runde an). Nur gemeldet, nicht ins Buch geschrieben.
                # ausfuehren ist der Schalter von heute (im Buch steht nur ``trocken`` vom Start): Daran sieht der
                # zweite Ausführer, dass jemand echte Klicks ausgeschaltet hat. Auch das steht nur hier.
                return {**_mit_gemerkten(aufgaben.lesen(arguments["task_id"])), "not_aus": aufgaben.not_aus(),
                        "ausfuehren": _ausfuehren_erlaubt(os.environ)}
            letzte = aufgaben.letzte()
            return _mit_gemerkten(letzte) if letzte else {"aufgabe": None}
    except aufgaben.AufgabenFehler as exc:
        raise ToolError(str(exc)) from None
    except OSError:
        raise ToolError(BUCH_UNLESBAR) from None
    raise ToolError(f"werkzeug_unbekannt: {name}")


def _tool_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=True, sort_keys=True)}],
        "isError": is_error,
    }


def handle_message(message: Mapping[str, Any]) -> dict[str, Any] | None:
    """Die unterstützten JSON-RPC-Methoden; schreibt nichts nach stdout."""
    request_id = message.get("id")
    method = message.get("method")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params")
        name = params.get("name") if isinstance(params, Mapping) else None
        arguments = params.get("arguments", {}) if isinstance(params, Mapping) else None
        if not isinstance(name, str) or not isinstance(arguments, Mapping):
            fehler = {"error": "eingabe_ungueltig: name und arguments sind nötig"}
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(fehler, is_error=True)}
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(call_tool(name, arguments))}
        except ToolError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "result": _tool_result({"error": str(exc)}, is_error=True)}
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "method not found"}}


def main() -> int:
    """JSON-RPC-Zeilen über stdio, bis die Eingabe endet.

    Bytes rein, Bytes raus: Die Anfrage ist UTF-8, egal was die Codepage sagt, und die
    Antwort ist reines ASCII. Unter Windows ist eine umgeleitete Ausgabe ohne
    PYTHONIOENCODING cp1252; ein Pfeil oder Emoji ließ `print` scheitern und beendete
    den Ideen-Dienst (23.11.2026). Eine fehlerhafte Anfrage beendet die Schleife nie.
    """
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    for raw_line in stdin:
        if not raw_line.strip():
            continue
        request_id = None
        try:
            message = json.loads(raw_line.decode("utf-8"))
            if not isinstance(message, Mapping):
                raise ValueError("request must be an object")
            request_id = message.get("id")
            response = handle_message(message)
        except (ValueError, UnicodeDecodeError):
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        except Exception as exc:  # noqa: BLE001 - eine Anfrage darf den Dienst nie beenden
            fehler = {"error": f"internal_error: {type(exc).__name__}"}
            response = {"jsonrpc": "2.0", "id": request_id, "result": _tool_result(fehler, is_error=True)}
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=True).encode("ascii") + b"\n")
            stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Was der Werkzeug-Dienst bucht, wenn der Desktop-Dienst nicht, zu spät oder nur halb antwortet.

Der Desktop-Dienst ist hier ein echter kleiner Server auf einem freien Port von 127.0.0.1, damit ``_http`` selbst
geprüft wird und nicht ein Nachbau. Er klickt nicht; er zählt nur, was ankommt. Die Fensterlage ist ersetzt. Titel und
Namen sind erfunden.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import tempfile
import threading
from pathlib import Path

import pytest

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
HWND = 4711
ELEMENTE = {"success": True, "window": {"title": "Notizen", "hwnd": HWND, "pid": 1}, "elements": []}


def antwort(status: str, inhalt: bytes, *, laenge: int | None = None) -> bytes:
    kopf = f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nConnection: close\r\n"
    return (kopf + f"Content-Length: {len(inhalt) if laenge is None else laenge}\r\n\r\n").encode("ascii") + inhalt


def ok(inhalt: object) -> bytes:
    return antwort("200 OK", json.dumps(inhalt).encode("utf-8"))


ABGERISSEN = antwort("200 OK", b'{"success": tr', laenge=500)
STATUSZEILE = b"Das ist kein HTTP\r\n\r\n"
STILLE = None        # nimmt die Anfrage an und antwortet erst, wenn der Test vorbei ist
GESCHLOSSEN = b""    # nimmt die Anfrage an und schließt die Verbindung ohne ein Byte


class Attrappe:
    """Ein Server, ein Faden, eine Verbindung nach der anderen. ``wege`` sagt je Pfad, welche Bytes zurückgehen."""

    def __init__(self) -> None:
        self.wege: dict = {"/api/mcp/elements": ok(ELEMENTE)}
        self.angekommen: list = []          # (Methode, Pfad, Inhalt) jeder vollständig empfangenen Anfrage
        self.nur_noch: int | None = None    # so viele Anfragen noch, dann lauscht niemand mehr
        self.ende = threading.Event()
        self.lauscher = socket.create_server(("127.0.0.1", 0))
        self.lauscher.settimeout(0.05)
        self.url = f"http://127.0.0.1:{self.lauscher.getsockname()[1]}"
        self.faden = threading.Thread(target=self._laufen, daemon=True)
        self.faden.start()

    def _laufen(self) -> None:
        while not self.ende.is_set() and self.nur_noch != 0:
            try:
                verbindung, _ = self.lauscher.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with verbindung:
                verbindung.settimeout(5)
                try:
                    self._bedienen(verbindung)
                except OSError:
                    pass    # der Anrufer hat aufgelegt

    def _bedienen(self, verbindung: socket.socket) -> None:
        strom = verbindung.makefile("rb")
        methode, pfad, _ = strom.readline().decode("ascii").split(" ", 2)
        laenge = 0
        for zeile in iter(strom.readline, b"\r\n"):
            name, _, wert = zeile.decode("ascii").partition(":")
            if name.lower() == "content-length":
                laenge = int(wert)
        inhalt = json.loads(strom.read(laenge)) if laenge else None
        pfad = pfad.split("?")[0]
        self.angekommen.append((methode, pfad, inhalt))
        if self.nur_noch is not None:
            self.nur_noch -= 1
            if self.nur_noch == 0:
                self.lauscher.close()       # vor der Antwort, damit die nächste Anfrage sicher abgewiesen wird
        bytes_ = self.wege.get(pfad, antwort("404 Not Found", b"{}"))
        if bytes_ is STILLE:
            self.ende.wait(20)
            return
        verbindung.sendall(bytes_)

    def posts(self) -> list:
        return [(pfad, inhalt) for methode, pfad, inhalt in self.angekommen if methode == "POST"]

    def zu(self) -> None:
        self.ende.set()
        self.lauscher.close()
        self.faden.join(5)
        assert not self.faden.is_alive()


@pytest.fixture
def dienst():
    attrappe = Attrappe()
    yield attrappe
    attrappe.zu()


@pytest.fixture
def server(dienst, monkeypatch):
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_ungewiss", SERVER_PATH)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    fenster = {"hwnd": HWND, "titel": "Notizen", "programm": "editor", "pid": 1, "monitor": 1}
    with tempfile.TemporaryDirectory() as ordner:
        monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", ordner)
        monkeypatch.setenv("VIBEMIND_DESKTOP_AUSFUEHREN", "1")    # dahinter steht nur die Attrappe
        monkeypatch.setenv("VIBEMIND_DESKTOP_NUR_GETIPPT", "")
        monkeypatch.setenv("DESKTOP_AUTOMATION_URL", dienst.url)
        monkeypatch.setattr(modul.blick, "vordergrund", lambda: dict(fenster))
        monkeypatch.setattr(modul.blick, "sichtbare_fenster", lambda: [dict(fenster)])
        monkeypatch.setattr(modul.blick, "programm_aus_pid", lambda pid: "editor")
        monkeypatch.setattr(modul.blick, "fenster_unter_punkt", lambda x, y: dict(fenster))
        monkeypatch.setattr(modul.blick, "mauszeiger", lambda: (5, 6))
        monkeypatch.setattr(modul.blick, "verdeckt_von", lambda hwnd: None)
        yield modul


def buch(kennung: str) -> dict:
    return json.loads((Path(os.environ["VIBEMIND_DESKTOP_AUFGABEN_DIR"]) / f"{kennung}.json").read_text(encoding="utf-8"))


def hand(server) -> tuple[dict, dict, dict]:
    """(Antwort, Aufgabe im Buch, ihr einziger Schritt) eines Hand-Klicks; danach muss sofort eine neue Aufgabe gehen."""
    stand = server.call_tool("desktop_hand_klick", {"x": 100, "y": 200})
    aufgabe = buch(stand["task_id"])
    [schritt] = aufgabe["schritte"]
    assert server.call_tool("desktop_task_start", {"task": "Die nächste"})["zustand"] == "laeuft"
    return stand, aufgabe, schritt


def schritt_senden(server, angaben: dict) -> tuple[dict, dict]:
    """(Schritt aus der Antwort, Aufgabe im Buch) eines Schritts in einer neuen Aufgabe."""
    kennung = server.call_tool("desktop_task_start", {"task": "Probe"})["id"]
    server.aufgaben.hingesehen()
    schritt = server.call_tool("desktop_task_step", {"task_id": kennung, **angaben})["schritt"]
    aufgabe = buch(kennung)
    assert aufgabe["schritte"] == [schritt]
    return schritt, aufgabe


HALB = {"abgerissen": ABGERISSEN, "statuszeile": STATUSZEILE}


# ─── Eine halbe Antwort fällt nirgends durch ─────────────────────────────────


@pytest.mark.parametrize("fall", HALB)
def test_eine_halbe_antwort_laesst_die_kurze_aufgabe_nicht_offen(server, dienst, fall):
    dienst.wege["/api/mcp/click"] = HALB[fall]
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"]) == (False, True)
    assert (aufgabe["zustand"], schritt["ok"], schritt["echt"]) == ("fehlgeschlagen", False, True)
    assert dienst.posts() == [("/api/mcp/click", {"x": 100, "y": 200})]


@pytest.mark.parametrize("fall", HALB)
def test_eine_halbe_antwort_schliesst_den_schritt_ab(server, dienst, fall):
    dienst.wege["/api/mcp/key"] = HALB[fall]
    schritt, aufgabe = schritt_senden(server, {"action": "key", "key": "enter"})
    assert (schritt["ok"], schritt["echt"], aufgabe["zustand"]) == (False, True, "laeuft")
    assert dienst.posts() == [("/api/mcp/key", {"key": "enter"})]


@pytest.mark.parametrize("fall", HALB)
@pytest.mark.parametrize("werkzeug, argumente, pfad", [
    ("desktop_elements", {}, "/api/mcp/elements"),
    ("desktop_blick", {}, "/api/mcp/elements"),
    ("desktop_screen_read", {}, "/api/mcp/read-screen"),
    ("desktop_find", {"text": "Speichern"}, "/api/mcp/find-element"),
    ("desktop_screenshot", {}, "/api/desktop/screenshot"),
])
def test_wer_nur_liest_bekommt_einen_gewoehnlichen_fehler(server, dienst, werkzeug, argumente, pfad, fall):
    dienst.wege[pfad] = HALB[fall]
    with pytest.raises(server.ToolError) as fehler:
        server.call_tool(werkzeug, argumente)
    assert str(fehler.value) == f"dienst_fehler: unlesbare Antwort bei {dienst.angekommen[-1][1]}" + (
        {"/api/mcp/elements": "?max_elements=200", "/api/desktop/screenshot": "?monitor=1"}.get(pfad, ""))


@pytest.mark.parametrize("fall", HALB)
def test_der_stand_nennt_den_dienst_dann_nicht_erreichbar(server, dienst, fall):
    dienst.wege["/api/health/health"] = HALB[fall]
    assert server.call_tool("desktop_status", {})["dienst_erreichbar"] is False


# ─── Der Ausgang: sicher nichts getan, Aussage des Dienstes oder ungewiss ────

# Fall: (Bytes der Attrappe, ursprünglicher Code)
UNGEWISS = {
    "zu langsam": (STILLE, "dienst_nicht_erreichbar"),
    "vor der Antwort geschlossen": (GESCHLOSSEN, "dienst_nicht_erreichbar"),
    "mittendrin abgerissen": (ABGERISSEN, "dienst_fehler"),
    "kaputte Statuszeile": (STATUSZEILE, "dienst_fehler"),
    "HTTP 500": (antwort("500 Internal Server Error", b"{}"), "dienst_fehler"),
    "HTTP 503": (antwort("503 Service Unavailable", b"{}"), "dienst_fehler"),
    "kein JSON": (antwort("200 OK", b"<html>"), "dienst_fehler"),
    "kein UTF-8": (antwort("200 OK", b"\xff\xfe"), "dienst_fehler"),
    "endlos verschachtelt": (antwort("200 OK", b"[" * 200_000), "dienst_fehler"),
    "leere Abbildung": (ok({}), "dienst_fehler"),
    "success leer": (ok({"success": None}), "dienst_fehler"),
    "Liste": (ok([]), "dienst_fehler"),
}
# Fall: (Bytes, Code, Meldung im Buch wie bisher)
SICHER = {
    "HTTP 404": (antwort("404 Not Found", b"{}"), "dienst_veraltet", "dienst_veraltet: der Desktop-Dienst kennt {pfad} nicht"),
    "HTTP 422": (antwort("422 Unprocessable Entity", b"{}"), "dienst_fehler", "dienst_fehler: HTTP 422 bei {pfad}"),
}
NIEMAND = "dienst_nicht_erreichbar: der Desktop-Dienst antwortet nicht"


@pytest.fixture
def ungeduldig(server, monkeypatch, fall):
    """Kurze Zeitgrenze nur dort, wo sie geprüft wird: Auf einem ausgelasteten Rechner träfe sie sonst jeden Fall."""
    if fall == "zu langsam":
        monkeypatch.setattr(server, "SCHRITT_TIMEOUT", 1)


@pytest.mark.parametrize("fall", UNGEWISS)
def test_hand_klick_ohne_brauchbare_antwort_ist_ungewiss(server, dienst, ungeduldig, fall):
    dienst.wege["/api/mcp/click"], code = UNGEWISS[fall]
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"], stand["grund"]) == (False, True, "klick_ungewiss")
    assert (schritt["ok"], schritt["echt"]) == (False, True)
    assert schritt["meldung"].startswith("klick_ungewiss: ") and "kann angekommen sein" in schritt["meldung"]
    assert code in schritt["meldung"]
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("fehlgeschlagen", f"Hand: Klick ungewiss ({code})")
    assert dienst.posts() == [("/api/mcp/click", {"x": 100, "y": 200})]    # genau einmal gesendet


@pytest.mark.parametrize("fall", SICHER)
def test_hand_klick_den_der_dienst_nicht_annimmt_ist_abgelehnt(server, dienst, fall):
    dienst.wege["/api/mcp/click"], code, meldung = SICHER[fall]
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"], stand["grund"]) == (False, True, code)
    assert schritt["meldung"] == meldung.format(pfad="/api/mcp/click")
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("fehlgeschlagen", f"Hand: Klick abgelehnt ({code})")


def test_hand_klick_wenn_niemand_lauscht_ist_abgelehnt(server, dienst):
    dienst.zu()
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"], stand["grund"]) == (False, True, "dienst_nicht_erreichbar")
    assert schritt["meldung"] == NIEMAND
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == (
        "fehlgeschlagen", "Hand: Klick abgelehnt (dienst_nicht_erreichbar)")


def test_hand_klick_success_false_bleibt_die_aussage_des_dienstes(server, dienst):
    dienst.wege["/api/mcp/click"] = ok({"success": False, "error": "x"})
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"], stand["grund"]) == (False, True, "dienst_fehler")
    assert schritt["meldung"] == "dienst_fehler: der Desktop-Dienst meldet keinen Erfolg"
    assert aufgabe["ergebnis"] == "Hand: Klick abgelehnt (dienst_fehler)"


def test_hand_klick_mit_erfolg_bleibt_wie_er_war(server, dienst):
    dienst.wege["/api/mcp/click"] = ok({"success": True})
    stand, aufgabe, schritt = hand(server)
    assert (stand["ok"], stand["echt"], stand["grund"], schritt["meldung"]) == (True, True, None, "ausgeführt")
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("fertig", "Hand: Klick durchgereicht")


SCHRITTE = {
    "click": ({"action": "click", "x": 1, "y": 2}, {"x": 1, "y": 2}),
    "type": ({"action": "type", "text": "hallo"}, {"text": "hallo"}),
    "key": ({"action": "key", "key": "enter"}, {"key": "enter"}),
    "hotkey": ({"action": "hotkey", "keys": ["ctrl", "s"]}, {"keys": ["ctrl", "s"]}),
    "scroll": ({"action": "scroll", "direction": "down", "amount": 1}, {"direction": "down", "amount": 1}),
}


@pytest.mark.parametrize("fall", ["zu langsam", "mittendrin abgerissen", "HTTP 500", "leere Abbildung"])
@pytest.mark.parametrize("art", SCHRITTE)
def test_schritt_ohne_brauchbare_antwort_ist_ungewiss(server, dienst, ungeduldig, art, fall):
    angaben, gesendet = SCHRITTE[art]
    dienst.wege[f"/api/mcp/{art}"], code = UNGEWISS[fall]
    schritt, aufgabe = schritt_senden(server, angaben)
    assert (schritt["ok"], schritt["echt"], aufgabe["zustand"]) == (False, True, "laeuft")
    assert schritt["meldung"].startswith("schritt_ungewiss: ") and "kann angekommen sein" in schritt["meldung"]
    assert code in schritt["meldung"]
    assert dienst.posts() == [(f"/api/mcp/{art}", gesendet)]


@pytest.mark.parametrize("fall", SICHER)
def test_schritt_den_der_dienst_nicht_annimmt_bleibt_wie_er_war(server, dienst, fall):
    dienst.wege["/api/mcp/click"], _, meldung = SICHER[fall]
    schritt, aufgabe = schritt_senden(server, SCHRITTE["click"][0])
    assert (schritt["ok"], schritt["echt"], aufgabe["zustand"]) == (False, True, "laeuft")
    assert schritt["meldung"] == meldung.format(pfad="/api/mcp/click")


def test_schritt_wenn_niemand_mehr_lauscht_bleibt_wie_er_war(server, dienst):
    dienst.nur_noch = 1    # die Fensterprüfung bekommt noch ihre Antwort, der Klick nicht mehr
    schritt, _ = schritt_senden(server, SCHRITTE["click"][0])
    assert (schritt["ok"], schritt["echt"], schritt["meldung"]) == (False, True, NIEMAND)
    assert dienst.posts() == []


@pytest.mark.parametrize("art, inhalt, echt, meldung", [
    ("click", {"success": False}, True, "der Desktop-Dienst meldet keinen Erfolg"),
    ("type", {"success": False, "sent": False, "error": "kein_textziel"}, False,
     "kein_textziel: kein Textfeld hat den Fokus; nichts gesendet"),
])
def test_schritt_success_false_bleibt_die_aussage_des_dienstes(server, dienst, art, inhalt, echt, meldung):
    dienst.wege[f"/api/mcp/{art}"] = ok(inhalt)
    schritt, _ = schritt_senden(server, SCHRITTE[art][0])
    assert (schritt["ok"], schritt["echt"], schritt["meldung"]) == (False, echt, meldung)


@pytest.mark.parametrize("fall, meldung", [
    ("vor der Antwort geschlossen", NIEMAND),
    ("HTTP 500", "dienst_fehler: HTTP 500 bei /api/mcp/read-screen"),
    ("kein JSON", "dienst_fehler: unlesbare Antwort bei /api/mcp/read-screen"),
])
def test_wer_nur_liest_bekommt_dieselben_texte_wie_bisher(server, dienst, fall, meldung):
    dienst.wege["/api/mcp/read-screen"] = UNGEWISS[fall][0]
    ergebnis = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "desktop_screen_read", "arguments": {}}})["result"]
    assert ergebnis["isError"] is True and json.loads(ergebnis["content"][0]["text"]) == {"error": meldung}

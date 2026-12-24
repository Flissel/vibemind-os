"""App-Start: "nichts geändert" nur, wenn der Aufruf sicher nichts bewirkt hat (core/desktop_app.py).

Der Fehlertext entsteht im echten McpExecutor gegen einen nachgebauten Dienst auf einem freien Port dieses
Rechners. Kein Test erreicht OpenFang, startet ein Programm oder ruft ein Modell.
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from core import desktop_app as d  # noqa: E402

FRIST_S = 10            # reichlich: Ein kurz stockender Rechner darf keinen Fall in den Fristablauf treiben
FRIST_HAENGT_S = 0.4    # nur fuer "haengt": Dort wartet der Test auf den Ablauf


class Gegenstelle:
    """Antwortet wie OpenFang; was bei ``/mcp`` geschieht, bestimmt ``wie``."""

    def __init__(self, wie):
        self.wie, self.aufrufe, self.ende = wie, [], threading.Event()
        aussen = self

        class Griff(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def json(self, wert, status=200):
                self.roh(json.dumps(wert).encode(), status)

            def roh(self, daten, status=200, laenge=None):
                self.send_response(status)
                self.send_header("Content-Length", str(len(daten) if laenge is None else laenge))
                self.end_headers()
                self.wfile.write(daten)

            def do_GET(self):
                self.json([{"name": "brain-desktop", "id": "agent-desk"}])

            def do_POST(self):
                anfrage = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path.endswith("/admit"):
                    if aussen.wie == "zulassung_502":
                        return self.json({}, 502)
                    return self.json({"status": "approved", "approval_ref": "zulassung-geheim"})
                if self.path.endswith("/cost-reservations"):
                    if aussen.wie == "abgewiesen":
                        aussen.http.socket.close()     # der naechste Verbindungsaufbau wird abgewiesen
                    return self.json({"status": "reserved", "reservation": {"cost_ref": "kosten-geheim"}})
                assert self.path == "/mcp"
                aussen.aufrufe.append(anfrage["params"]["arguments"])
                aussen.mcp(self, anfrage)

        self.http = HTTPServer(("127.0.0.1", 0), Griff)
        self.adresse = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.faden = threading.Thread(target=self.laufen, daemon=True)
        self.faden.start()

    def laufen(self):
        try:
            self.http.serve_forever(poll_interval=0.02)
        except (OSError, ValueError):
            pass    # "abgewiesen" hat den Anschluss geschlossen

    def mcp(self, griff, anfrage):
        def fertig(**inhalt):
            griff.json({"jsonrpc": "2.0", "id": anfrage["id"], **inhalt})

        def werkzeug(text, fehler):
            fertig(result={"content": [{"type": "text", "text": text}], "isError": fehler})

        art, _, wert = self.wie.partition("|")
        if art == "haengt":
            self.ende.wait(FRIST_S)     # laenger als die Frist des Aufrufers; schliessen() beendet es sofort
        elif art == "reisst_ab":
            griff.connection.close()
        elif art == "halbe_antwort":
            griff.roh(b'{"jsonrpc"', laenge=500)
        elif art == "status":
            griff.json({}, int(wert))
        elif art == "kein_json":
            griff.roh(b"<html>")
        elif art == "fremde_id":
            griff.json({"jsonrpc": "2.0", "id": "andere", "result": {}})
        elif art == "stand":           # so meldet OpenFang die Zulassung (code -32040)
            fertig(error={"code": -32040, "message": "Runtime authority denied tool execution",
                          "data": {"authority_status": wert}})
        elif art == "nicht_erlaubt":
            fertig(error={"code": -32602, "message": "Tool not permitted for caller agent: x"})
        elif art == "openfang_fehler":  # Transportfehler zum Werkzeug-Dienst, auch seine Frist
            werkzeug(wert, True)
        elif art == "dienst":          # OpenFang laesst isError des Werkzeug-Dienstes weg
            werkzeug(json.dumps({"error": wert}), False)
        elif art == "ergebnis":
            werkzeug(wert, False)
        else:
            raise AssertionError(self.wie)

    def schliessen(self):
        self.ende.set()
        if self.wie != "abgewiesen":
            self.http.shutdown()
        self.http.server_close()
        self.faden.join(5)


@pytest.fixture
def gegenstelle(monkeypatch):
    from core import capability_targets, openfang_runtime_authority
    offen = []
    monkeypatch.setenv("OPENFANG_API_KEY", "test-schluessel")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    for name in ("VIBEMIND_DESKTOP_NUR_GETIPPT", "VIBEMIND_EINGABE_SCHLUESSEL", "VIBEMIND_EINGABE_SCHLUESSEL_FILE"):
        monkeypatch.delenv(name, raising=False)
    for klasse in (capability_targets.McpExecutor, openfang_runtime_authority.RuntimeAuthorityClient):
        monkeypatch.setattr(klasse, "_RETRY_DELAYS_S", (0.0,) * len(klasse._RETRY_DELAYS_S))

    def bauen(wie):
        g = Gegenstelle(wie)
        offen.append(g)
        monkeypatch.setenv("OPENFANG_URL", g.adresse)
        monkeypatch.setenv("CAPABILITY_HTTP_TIMEOUT_S", str(FRIST_HAENGT_S if wie == "haengt" else FRIST_S))
        return g

    yield bauen
    for g in offen:
        g.schliessen()


UNBEKANNT = "ausgang_unbekannt"
NICHTS = "nicht_ausgefuehrt"

# Was bei /mcp geschieht, und die Art, die daraus wird. Der Fehlertext von McpExecutor ist bei abgewiesener Verbindung,
# abgelaufener Frist, Abriss und 5xx derselbe ("OpenFang unavailable at ..."): Dann gilt der Ausgang als unbekannt.
FAELLE = [
    ("haengt", UNBEKANNT), ("abgewiesen", UNBEKANNT), ("reisst_ab", UNBEKANNT), ("halbe_antwort", UNBEKANNT),
    ("status|500", UNBEKANNT), ("status|502", UNBEKANNT), ("status|504", UNBEKANNT), ("status|429", UNBEKANNT),
    ("stand|outcome_unknown", UNBEKANNT), ("stand|in_progress", UNBEKANNT),
    ("openfang_fehler|Error: MCP tool call failed: request timeout", UNBEKANNT),
    ("openfang_fehler|Error: MCP server 'spaces-desktop' not connected", UNBEKANNT),
    # Es kam eine Antwort, aber keine, aus der der Ausgang hervorgeht.
    ("kein_json", "unlesbar"), ("fremde_id", "unlesbar"), ("ergebnis|kein json", "unlesbar"), ("ergebnis|{}", "unlesbar"),
    ("dienst|internal_error: KeyError", "unlesbar"),
    # Sicher nicht angekommen: OpenFang hat vor der Weitergabe abgelehnt.
    ("zulassung_502", NICHTS), ("status|401", NICHTS), ("stand|denied", NICHTS), ("stand|cost_unavailable", NICHTS),
    ("nicht_erlaubt", "nicht_freigegeben"), ("stand|pending_approval", "freigabe_ausstehend"),
    # Der Werkzeug-Dienst selbst hat mit einem Grund abgelehnt, bevor er etwas tat.
    ("dienst|aufgabenbuch_unlesbar: x", NICHTS), ("dienst|eingabe_ungueltig: x", NICHTS), ("dienst|konfiguration: x", NICHTS),
    ("dienst|werkzeug_unbekannt: x", NICHTS), ("dienst|not_aus: x", "not_aus"), ("dienst|aufgabe_laeuft: x", "aufgabe_laeuft"),
]
OFFEN = {UNBEKANNT, "unlesbar"}


@pytest.mark.parametrize("wie, art", FAELLE)
def test_nichts_geaendert_steht_nur_wo_es_sicher_ist(gegenstelle, wie, art):
    g = gegenstelle(wie)
    ergebnis = d.app("Öffne Word")
    assert (ergebnis["success"], ergebnis["error"]) == (False, art)
    assert len(g.aufrufe) == (0 if wie in ("abgewiesen", "zulassung_502") else 1)
    satz = d.fehlersatz(ergebnis)
    assert ("weiß ich nicht" in satz and "sieh am Bildschirm nach" in satz) is (art in OFFEN), satz
    if art in OFFEN:
        assert "nichts" not in satz and "nicht angefasst" not in satz and "antwortet nicht" not in satz, satz


@pytest.mark.parametrize("satz, erwartet", [
    ("Öffne Word", "Ob ich Word geöffnet habe, weiß ich nicht: Der Werkzeug-Dienst hat nicht rechtzeitig geantwortet. "
                   "Bitte sieh am Bildschirm nach."),
    ("Hol den Editor nach vorn", "Ob ich den Editor nach vorn geholt habe, weiß ich nicht: Der Werkzeug-Dienst hat nicht "
                                 "rechtzeitig geantwortet. Bitte sieh am Bildschirm nach."),
])
def test_der_satz_zum_unbekannten_ausgang_nennt_was_verlangt_war(gegenstelle, satz, erwartet):
    gegenstelle("haengt")
    assert d.fehlersatz(d.app(satz)) == erwartet


def test_ohne_ergebnis_stimmt_der_satz_auch():
    assert d.fehlersatz(None, "outcome_unknown").startswith("Ob ich das Programm geöffnet oder nach vorn geholt habe, weiß")
    assert d.fehlersatz(None, "ValueError: x") == d.ALLGEMEIN and "nichts" not in d.ALLGEMEIN


@pytest.mark.parametrize("text, art", [
    ("OPENFANG_URL is required for OpenFang runtime authority", "dienst_aus"),
    ("OPENFANG_API_KEY is required for OpenFang runtime authority", NICHTS),
    ("OpenFang agent resolution unavailable", NICHTS), ("OpenFang runtime authority agent is not registered", NICHTS),
    ("OpenFang runtime approval was not approved", "freigabe_ausstehend"),
    ("OpenFang runtime cost reservation was not reserved", NICHTS),
    ("MCP agent/server/tool tuple is not registered; execution denied", NICHTS),
    ("connection refused", "dienst_aus"), ("Connection aborted.", "unlesbar"), ("Read timed out.", UNBEKANNT),
])
def test_uebrige_texte_vor_und_nach_dem_senden(text, art):
    assert d.fehlerart(text) == art


@pytest.mark.parametrize("meldung, echt, art", [
    ("start_zu_spaet: der Rechner war zu langsam", False, NICHTS), ("aufgabe_beendet: Zustand ist abgebrochen", False, NICHTS),
    ("etwas Neues", True, "unlesbar"), ("etwas Neues", None, "unlesbar"),
    ("start_fehlgeschlagen: x", True, "start_fehlgeschlagen"),
])
def test_hat_der_dienst_geantwortet_gilt_seine_angabe_ob_er_gehandelt_hat(gegenstelle, meldung, echt, art):
    gegenstelle("ergebnis|" + json.dumps({"ok": False, "echt": echt, "getan": "nichts", "meldung": meldung}))
    assert d.app("Öffne Word")["error"] == art


@pytest.mark.parametrize("wie", ["stand|outcome_unknown", "stand|in_progress", "haengt"])
def test_ein_unbekannter_ausgang_loest_keinen_zweiten_start_aus(gegenstelle, monkeypatch, wie):
    """Auch dann nicht, wenn der Plan mehrere Versuche erlaubt."""
    from core.plan_executor import PlanExecutor
    from core.plan_schema import HopSpec, Plan
    from verzeichnis_attrappe import Verzeichnis, fuer_jeden_ausfuehrer
    verzeichnis = Verzeichnis()
    fuer_jeden_ausfuehrer(monkeypatch, verzeichnis)
    verzeichnis.eintragen("desktop_app", "direct:core.desktop_app:app")
    g = gegenstelle(wie)
    schritt = HopSpec(step_id="app", description="Öffne Word", capability="desktop_app", arg_template="Öffne Word",
                      execution_target="direct:core.desktop_app:app", retries=3)
    hop = PlanExecutor().execute(Plan(plan_id="p", intent="Öffne Word", rationale="t", hops=[schritt]))["executed"]["app"]
    assert hop["result"]["error"] == UNBEKANNT and len(g.aufrufe) == 1

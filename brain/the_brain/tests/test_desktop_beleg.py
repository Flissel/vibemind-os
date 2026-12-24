"""Beleg des Gehirns fuer Hand-Klick, Aufgabenstart und Schritt (core/desktop_beleg.py).

Gehirn und Werkzeug-Dienst rechnen getrennt; hier wird gegen den echten Werkzeug-Dienst
(spaces/desktop/mcp_server.py) geprueft, dass beide gleich rechnen. Kein Test klickt oder tippt:
Der Desktop-Dienst dahinter ist eine Attrappe. Schluessel und Texte sind erfunden.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import desktop_beleg as b  # noqa: E402
from core.desktop_schleife import WerkzeugFehler, fuehre_aufgabe, werkzeug_inhalt  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
SCHLUESSEL = "erfundener-testschluessel-mit-mehr-als-32-zeichen"
AUFTRAG = "Schreibe Hallo Welt"


def j(**felder) -> str:
    return json.dumps(felder, ensure_ascii=False)


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path))
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUSFUEHREN", "1")
    monkeypatch.setenv("VIBEMIND_DESKTOP_NUR_GETIPPT", "1")
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", SCHLUESSEL)
    monkeypatch.delenv("VIBEMIND_EINGABE_SCHLUESSEL_FILE", raising=False)
    monkeypatch.delenv("DESKTOP_AUTOMATION_URL", raising=False)
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_gehirnbeleg", ROOT / "spaces/desktop/mcp_server.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.posts = []
    modul.bildschirm = ["leer"]

    def dienst(method, pfad, body=None, *, timeout):
        if method == "POST":
            modul.posts.append((pfad, body))
            if pfad == "/api/mcp/type":
                modul.bildschirm[0] += " " + str((body or {}).get("text"))
            return {"success": True}
        if pfad.startswith("/api/mcp/elements"):
            return {"success": True, "window": {"title": "Notizen"}, "elements": [
                {"name": "Textbereich", "control_type": "DocumentControl", "is_enabled": True,
                 "bounds": {"left": 90, "top": 190, "width": 20, "height": 20}}]}
        return {"success": True, "text": modul.bildschirm[0], "monitors": []}

    monkeypatch.setattr(modul, "_http", dienst)
    monkeypatch.setattr(modul, "_punkt_pruefen", lambda aktiv, art, an_dienst: None)
    monkeypatch.setattr(modul.blick, "vordergrund", lambda: {"hwnd": 7, "titel": "Notizen", "programm": "notepad"})
    monkeypatch.setattr(modul.blick, "sichtbare_fenster", lambda: [])
    monkeypatch.setattr(modul.blick, "programm_aus_pid", lambda pid: "notepad")
    monkeypatch.setattr(modul.blick, "fenster_unter_punkt",
                        lambda x, y: {"hwnd": 7, "titel": "Unbenannt - Editor", "programm": "notepad"})
    return modul


def _ruf(server, name, argumente):
    antwort = server.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": argumente}})
    return werkzeug_inhalt(antwort["result"])


# ── Beide Seiten rechnen gleich ──────────────────────────────────────────────

BEISPIELE = [
    ("desktop_app", {"programm": "editor", "modus": "oeffnen"}),
    ("desktop_hand_klick", {"x": -120, "y": 20000}),
    ("desktop_task_start", {"task": "Schreibe „Grüße“ in den Editor"}),
    ("desktop_task_step", {"task_id": "dt-20260101-000000-abcdef", "action": "type", "text": "Grüße – 你好", "why": "Text"}),
    ("desktop_task_step", {"task_id": "dt-20260101-000000-abcdef", "action": "click", "x": 3, "y": 4}),
    ("desktop_task_step", {"task_id": "dt-20260101-000000-abcdef", "action": "hotkey", "keys": ["ctrl", "s"], "why": "x"}),
    ("desktop_task_step", {"task_id": "dt-20260101-000000-abcdef", "action": "wait", "seconds": 0.5}),
    ("desktop_task_step", {"task_id": "dt-20260101-000000-abcdef", "action": "scroll", "direction": "down", "amount": 2}),
]


@pytest.mark.parametrize("werkzeug, argumente", BEISPIELE)
def test_gehirn_und_werkzeug_dienst_zeichnen_denselben_text(server, werkzeug, argumente):
    assert b.beleg_text(werkzeug, argumente) == server.beleg_text(werkzeug, argumente)
    # auch nach dem Weg ueber JSON (so reisen die Angaben wirklich)
    gereist = json.loads(json.dumps(argumente, ensure_ascii=False))
    assert b.beleg_text(werkzeug, argumente) == server.beleg_text(werkzeug, gereist)
    assert b.ZWECKE == server.BELEG_ZWECKE and b.FELD == server.BELEG_FELD


@pytest.mark.parametrize("werkzeug, argumente", BEISPIELE)
def test_der_beleg_des_gehirns_wird_vom_werkzeug_dienst_angenommen_und_nur_dort(server, werkzeug, argumente):
    import os
    zeichen = b.beleg_fuer(werkzeug, argumente, jetzt_ts=1_800_000_000)
    assert isinstance(zeichen, str) and SCHLUESSEL not in zeichen
    for fremd in b.ZWECKE:
        if fremd != werkzeug:
            assert server.beleg_pruefen(fremd, argumente, zeichen, os.environ, jetzt=1_800_000_005) is False
    assert server.beleg_pruefen(werkzeug, argumente, zeichen, os.environ, jetzt=1_800_000_005) is True
    assert server.beleg_pruefen(werkzeug, argumente, zeichen, os.environ, jetzt=1_800_000_006) is False  # einmal


def test_der_gezeichnete_text_traegt_keinen_auftrag_und_keinen_tipptext():
    assert "Geheim" not in b.beleg_text("desktop_task_start", {"task": "Geheimer Auftrag"})
    text = b.beleg_text("desktop_task_step", {"task_id": "dt-1", "action": "type", "text": "Geheimer Text", "why": "Geheim"})
    assert "Geheim" not in text and text.startswith("task-step dt-1 type ")


def test_ohne_schalter_oder_schluessel_gibt_es_keinen_beleg_und_lesende_werkzeuge_nie():
    kurz = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": "zu-kurz"}
    voll = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": SCHLUESSEL}
    assert b.beleg_fuer("desktop_hand_klick", {"x": 1, "y": 2}, umgebung={"VIBEMIND_EINGABE_SCHLUESSEL": SCHLUESSEL}) is None
    assert b.beleg_fuer("desktop_hand_klick", {"x": 1, "y": 2}, umgebung=kurz) is None
    assert b.beleg_fuer("desktop_hand_klick", {"x": 1, "y": 2}, umgebung=voll)
    for lesend in ("desktop_elements", "desktop_screen_read", "desktop_task_status", "desktop_task_finish", "desktop_fenster"):
        assert b.beleg_fuer(lesend, {}, umgebung=voll) is None
        assert b.mit_beleg(lesend, {"task_id": "x"}, umgebung=voll) == {"task_id": "x"}


def test_mit_beleg_ersetzt_einen_mitgebrachten_beleg():
    voll = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": SCHLUESSEL}
    daten = b.mit_beleg("desktop_hand_klick", {"x": 1, "y": 2, "beleg": "von-aussen"}, umgebung=voll)
    assert daten["beleg"] != "von-aussen" and daten["beleg"].split(".", 1)[0].isdigit()
    assert b.mit_beleg("desktop_hand_klick", {"x": 1, "y": 2, "beleg": "von-aussen"}, umgebung={}) == {"x": 1, "y": 2}


# ── Der feste Aufruf zeichnet selbst ─────────────────────────────────────────


def test_der_feste_aufruf_gibt_handelnden_werkzeugen_einen_beleg_und_lesenden_keinen(server, monkeypatch):
    from core import capability_targets, desktop_schleife
    gesehen = []

    def call_with_arg(self, arg, arg_kwarg=None, extra_params=None):
        gesehen.append((self.target.rsplit(":", 1)[-1], dict(arg)))
        return {"ok": True, "result": {"content": [{"type": "text", "text": "{}"}]}}

    monkeypatch.setattr(capability_targets.McpExecutor, "call_with_arg", call_with_arg)
    for name, argumente in (("desktop_hand_klick", {"x": 1, "y": 2}),
                            ("desktop_task_step", {"task_id": "dt-1", "action": "key", "key": "enter"}),
                            ("desktop_elements", {}), ("desktop_task_status", {"task_id": "dt-1"}),
                            ("desktop_task_finish", {"task_id": "dt-1", "state": "fertig", "result": "x"})):
        desktop_schleife.fester_aufruf(name, argumente, object())
    mit = {name for name, a in gesehen if "beleg" in a}
    assert mit == {"desktop_hand_klick", "desktop_task_step"}
    import os
    for name, a in gesehen:
        if name in mit:
            rest = {k: v for k, v in a.items() if k != "beleg"}
            assert server.beleg_pruefen(name, rest, a["beleg"], os.environ) is True


# ── Schleife gegen den echten Werkzeug-Dienst, mit Schalter ──────────────────


def _werkzeug_mit_beleg(server, aufrufe=None):
    def werkzeug(name, argumente):
        if aufrufe is not None:
            aufrufe.append(name)
        return _ruf(server, name, b.mit_beleg(name, argumente))
    return werkzeug


def _agent(*antworten):
    folge = list(antworten)
    return lambda nachricht: folge.pop(0)


def test_die_schleife_laeuft_mit_schalter_jeder_schritt_mit_frischem_beleg(server, tmp_path):
    werkzeug = _werkzeug_mit_beleg(server)
    kennung = werkzeug("desktop_task_start", {"task": AUFTRAG})["id"]
    ergebnis = fuehre_aufgabe(kennung, AUFTRAG, werkzeug=werkzeug, uhr=lambda: 0.0, budget_rest=lambda: 30,
                              agent=_agent(j(aktion="type", text="Hallo Welt", warum="Text schreiben"),
                                           j(aktion="wait", seconds=0, warum="kurz"),
                                           j(aktion="fertig", ergebnis="Geschrieben.")))
    assert (ergebnis["zustand"], ergebnis["grund"]) == ("fertig", "agent_meldet_fertig")
    assert server.posts == [("/api/mcp/type", {"text": "Hallo Welt"})]
    buch = json.loads((tmp_path / f"{kennung}.json").read_text(encoding="utf-8"))
    assert [s["art"] for s in buch["schritte"]] == ["type", "wait"] and "beleg" not in json.dumps(buch)
    # je handelndem Aufruf eine eigene Marke: Start, type, wait
    assert len(list((tmp_path / "belege").iterdir())) == 3


def test_ohne_beleg_haelt_der_werkzeug_dienst_die_schleife_an_und_sie_endet_sauber(server, tmp_path):
    """Ein Aufrufer am Gehirn vorbei (oder ein abgelaufener Beleg): kein Schritt, die Aufgabe haengt nicht."""
    kennung = _werkzeug_mit_beleg(server)("desktop_task_start", {"task": AUFTRAG})["id"]

    def werkzeug(name, argumente):   # zeichnet nicht
        return _ruf(server, name, dict(argumente))

    ergebnis = fuehre_aufgabe(kennung, AUFTRAG, werkzeug=werkzeug, uhr=lambda: 0.0, budget_rest=lambda: 30,
                              agent=_agent(j(aktion="type", text="Hallo Welt", warum="Text schreiben")))
    assert (ergebnis["zustand"], ergebnis["grund"], ergebnis["agentenlaeufe"]) == ("fehlgeschlagen", "beleg_abgelehnt", 1)
    assert server.posts == []
    buch = json.loads((tmp_path / f"{kennung}.json").read_text(encoding="utf-8"))
    assert buch["zustand"] == "fehlgeschlagen" and buch["schritte"] == []


def test_ein_abgelaufener_beleg_beendet_die_aufgabe_mit_grund(server, tmp_path):
    import time as zeit
    frisch = _werkzeug_mit_beleg(server)
    kennung = frisch("desktop_task_start", {"task": AUFTRAG})["id"]

    def werkzeug(name, argumente):
        if name == "desktop_task_step":   # der Aufruf wartete laenger als das Zeitfenster
            return _ruf(server, name, b.mit_beleg(name, argumente, jetzt_ts=zeit.time() - 120))
        return frisch(name, argumente)

    ergebnis = fuehre_aufgabe(kennung, AUFTRAG, werkzeug=werkzeug, uhr=lambda: 0.0, budget_rest=lambda: 30,
                              agent=_agent(j(aktion="type", text="Hallo Welt", warum="Text schreiben")))
    assert ergebnis["grund"] == "beleg_abgelehnt" and server.posts == []
    assert json.loads((tmp_path / f"{kennung}.json").read_text(encoding="utf-8"))["zustand"] == "fehlgeschlagen"
    # danach kann eine neue Aufgabe starten: nichts haengt
    assert frisch("desktop_task_start", {"task": "Danach"})["id"] != kennung


def test_der_aufgabenstart_ohne_beleg_ist_ein_werkzeugfehler_mit_festem_text(server):
    with pytest.raises(WerkzeugFehler, match="^nur_getippt: "):
        _ruf(server, "desktop_task_start", {"task": AUFTRAG})


# ── Der Planausfuehrer zeichnet den Aufgabenstart ────────────────────────────


def test_der_planausfuehrer_gibt_dem_aufgabenstart_einen_beleg_fuer_genau_den_auftragstext(server, monkeypatch):
    import os
    from core import capability_targets
    from core.desktop_schleife import START_ZIEL
    from core.plan_executor import PlanExecutor
    from core.plan_schema import HopSpec, Plan
    gesehen = []

    def call(self, *args, **kwargs):
        gesehen.append(dict(args[0]) if args and isinstance(args[0], dict) else dict(kwargs))
        return {"ok": False, "error": "hier endet der Test", "retryable": False}

    monkeypatch.setattr(capability_targets.McpExecutor, "call", call)
    satz = "Desktop-Aufgabe: " + AUFTRAG
    plan = Plan(plan_id="beleg-start", intent=satz, rationale="test",
                hops=[HopSpec(step_id="start", description=satz, capability="desktop_task_start",
                              arg_template=satz, execution_target=START_ZIEL)])
    PlanExecutor().execute(plan, eingabe_herkunft="getippt")
    assert gesehen, "der feste Aufruf wurde nicht erreicht"
    angaben = {k: v for k, v in gesehen[0].items() if not k.startswith("_")}
    assert set(angaben) == {"task", "beleg"} and angaben["task"] == AUFTRAG
    assert server.beleg_pruefen("desktop_task_start", {"task": AUFTRAG}, angaben["beleg"], os.environ) is True
    # ohne belegte Herkunft kommt es gar nicht zum Aufruf
    davor = len(gesehen)
    PlanExecutor().execute(plan)
    assert len(gesehen) == davor

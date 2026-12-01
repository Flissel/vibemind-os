"""Desktop frei, ein Hauptschalter (core/desktop_freigabe.py), Vorgabe des Betreibers 24.11.2026."""
from __future__ import annotations

from pathlib import Path

import pytest

from core.desktop_freigabe import (
    FREI, GETIPPT, RUECKFRAGE, ZUGELASSEN, bestaetigung_noetig, desktop_herkunft, rueckfrage_an,
)

ROOT = Path(__file__).resolve().parents[3]

from verzeichnis_attrappe import Verzeichnis, fuer_jeden_ausfuehrer  # noqa: E402  (derselbe Ordner)

# Riegel core/plan_ziele: ein Ziel aus dem Plan gilt nur, wenn es das Ziel der Faehigkeit im
# Verzeichnis ist. Die Schritte unten tragen ihr Ziel dort ein, wie es im Betrieb stuende.
_VERZEICHNIS = Verzeichnis()


@pytest.fixture(autouse=True)
def _verzeichnis(monkeypatch):
    _VERZEICHNIS.eintraege.clear()
    return fuer_jeden_ausfuehrer(monkeypatch, _VERZEICHNIS)


def test_standard_ist_frei():
    assert rueckfrage_an({}) is False


@pytest.mark.parametrize("wert", ["", "0", "nein", "aus", "true", "an", " 2 "])
def test_nur_1_schaltet_den_hauptschalter_ein(wert):
    assert rueckfrage_an({RUECKFRAGE: wert}) is False
    assert rueckfrage_an({RUECKFRAGE: " 1 "}) is True


@pytest.mark.parametrize("herkunft", [None, "", "autonom", "gesprochen", "telegram", "Getippt"])
def test_frei_laeuft_jede_herkunft_als_frei(herkunft):
    assert desktop_herkunft(herkunft, {}) == FREI
    assert desktop_herkunft(herkunft, {}) in ZUGELASSEN


def test_getippt_bleibt_getippt_auch_mit_hauptschalter():
    assert desktop_herkunft("getippt", {}) == GETIPPT
    assert desktop_herkunft("getippt", {RUECKFRAGE: "1"}) == GETIPPT


@pytest.mark.parametrize("herkunft", [None, "autonom", "telegram"])
def test_mit_hauptschalter_braucht_die_aufgabe_wieder_getippt(herkunft):
    assert desktop_herkunft(herkunft, {RUECKFRAGE: "1"}) is None


@pytest.mark.parametrize("herkunft", [None, "getippt", "autonom"])
def test_frei_braucht_keine_bestaetigung(herkunft):
    assert bestaetigung_noetig(True, False, herkunft, {}) is False


@pytest.mark.parametrize("herkunft", [None, "getippt", "autonom"])
def test_hauptschalter_holt_die_bestaetigungspflicht_zurueck(herkunft):
    umgebung = {RUECKFRAGE: "1"}
    assert bestaetigung_noetig(True, False, herkunft, umgebung) is True
    assert bestaetigung_noetig(True, True, herkunft, umgebung) is False


@pytest.mark.parametrize("kanal", [{"art": "telegram"}, {"art": " Telegram "}])
@pytest.mark.parametrize("herkunft", [None, "getippt", "autonom"])
def test_von_aussen_startet_nie_eine_desktop_aufgabe(kanal, herkunft):
    assert desktop_herkunft(herkunft, {}, kanal=kanal) is None
    assert desktop_herkunft(herkunft, {RUECKFRAGE: "1"}, kanal=kanal) is None


@pytest.mark.parametrize("kanal", [None, {}, {"art": "api"}, {"art": "dashboard"}, "telegram", {"art": 5}])
def test_eigene_kanaele_bleiben_frei(kanal):
    assert desktop_herkunft(None, {}, kanal=kanal) == FREI


def test_von_aussen_braucht_bestaetigung_auch_ohne_hauptschalter():
    aussen = {"art": "telegram"}
    assert bestaetigung_noetig(True, False, None, {}, kanal=aussen) is True
    assert bestaetigung_noetig(True, True, None, {}, kanal=aussen) is False
    assert bestaetigung_noetig(False, False, None, {}, kanal=aussen) is False
    assert bestaetigung_noetig(True, False, None, {}, kanal={"art": "api"}) is False


def test_von_aussen_haelt_der_plan_ausfuehrer_den_desktop_hop_an(monkeypatch):
    monkeypatch.delenv(RUECKFRAGE, raising=False)
    from core.plan_executor import PlanExecutor
    hop = PlanExecutor().execute(_klick_hop(), antwortkanal={"art": "telegram"})["executed"]["click"]
    assert hop["error"] == "confirmation required for mutating desktop event 'desktop.task'"


def test_ohne_pflicht_nie_warten():
    assert bestaetigung_noetig(False, False, None, {RUECKFRAGE: "1"}) is False


def test_es_gibt_nur_noch_einen_schalter():
    quelle = (ROOT / "brain/the_brain/core/desktop_freigabe.py").read_text(encoding="utf-8")
    assert "VIBEMIND_DESKTOP_HERKUNFT" not in quelle


def test_der_plan_ausfuehrer_nutzt_den_hauptschalter():
    quelle = (ROOT / "brain/the_brain/core/plan_executor.py").read_text(encoding="utf-8")
    assert "bestaetigung_noetig(desktop_route.requires_confirmation, confirmed," in quelle
    assert quelle.count('kanal=plan_ctx.get("antwortkanal")') == 2
    assert 'kanal=(plan_ctx or {}).get("antwortkanal"))' in quelle
    assert 'desktop_herkunft(plan_ctx.get("eingabe_herkunft"),' in quelle
    assert 'herkunft=desktop_herkunft((plan_ctx or {}).get("eingabe_herkunft"),' in quelle
    assert "spur=self._desktop_spur(plan_ctx)" in quelle
    assert "if desktop_route.requires_confirmation and not confirmed:" not in quelle


def _klick_hop():
    from core.plan_schema import HopSpec, Plan
    _VERZEICHNIS.eintragen("desktop_skill", "openfang:skill-coordinator")
    return Plan(plan_id="desktop-freigabe-test", intent="click the OK button", rationale="test",
                hops=[HopSpec(step_id="click", description="click the OK button", capability="desktop_skill",
                              execution_target="openfang:skill-coordinator")])


def test_mit_hauptschalter_haelt_der_plan_ausfuehrer_den_desktop_hop_an(monkeypatch):
    monkeypatch.setenv(RUECKFRAGE, "1")
    from core.plan_executor import PlanExecutor
    hop = PlanExecutor().execute(_klick_hop())["executed"]["click"]
    assert hop["error"] == "confirmation required for mutating desktop event 'desktop.task'"


@pytest.mark.parametrize(("satz", "auftrag"), [
    ("Öffne Chrome", "Öffne Chrome"),
    ("  öffne   chrome  ", "öffne chrome"),
    ("Desktop-Aufgabe: Öffne Chrome", "Öffne Chrome"),
    ("", None),
    ("x" * 501, None),
    (None, None),
])
def test_ueber_desktop_skill_ist_der_ganze_satz_der_auftrag(satz, auftrag):
    from core.desktop_schleife_contract import auftrag_aus_satz
    assert auftrag_aus_satz(satz) == auftrag


@pytest.mark.parametrize(("schritt", "name", "ziel"), [
    ({"action": "click", "x": 10, "y": 20}, "Adressleiste", "click 'Adressleiste' @10,20"),
    ({"action": "type", "text": "geheim123"}, None, "type (9 Zeichen)"),
    ({"action": "key", "key": "enter"}, None, "key enter"),
    ({"action": "hotkey", "keys": ["ctrl", "s"]}, None, "hotkey ctrl+s"),
    ({"action": "scroll", "direction": "down", "amount": 3}, None, "scroll down 3"),
])
def test_das_protokoll_nennt_das_ziel_ohne_getippten_text(schritt, name, ziel):
    from core.desktop_schleife_contract import protokoll_ziel
    assert protokoll_ziel(schritt, name) == ziel
    assert "geheim" not in protokoll_ziel(schritt, name)


def test_jede_aktion_landet_in_log_und_spur(caplog):
    from core import desktop_schleife
    zeilen = []
    with caplog.at_level("INFO", logger="core.desktop_schleife"):
        zeile = desktop_schleife._protokolliere(
            "dt-1", {"action": "click", "x": 5, "y": 6}, [{"name": "Speichern", "x": 5, "y": 6}], True,
            zeilen.append, "frei")
    assert zeilen == [zeile]
    for teil in ("agent=brain-desktop", "werkzeug=desktop_task_step", "aufgabe=dt-1",
                 "ziel=click 'Speichern' @5,6", "ok=ja", "herkunft=frei"):
        assert teil in zeile
    assert zeile[:4].isdigit() and zeile[10] == "T"
    assert any("[desktop] aktion" in r.getMessage() for r in caplog.records)


def test_eine_kaputte_spur_stoert_die_aufgabe_nicht():
    from core import desktop_schleife

    def kaputt(_zeile):
        raise RuntimeError("weg")
    desktop_schleife._protokolliere("dt-1", {"action": "key", "key": "tab"}, [], None, kaputt, "getippt")


def test_die_spur_des_plan_ausfuehrers_haengt_an_der_trace_id():
    from core.plan_executor import PlanExecutor

    class Recorder:
        def __init__(self):
            self.stufen = []

        def append_stage(self, *args):
            self.stufen.append(args)

    pe = PlanExecutor(recorder=Recorder())
    assert pe._desktop_spur({}) is None
    pe._desktop_spur({"trace_id": "t-7"})("zeile")
    assert pe.recorder.stufen == [("t-7", "desktop", "brain-desktop/desktop_task_step", "zeile")]


def test_die_anweisung_reist_mit_jeder_frage():
    # Gemessen 24.11.2026: Der Agent in OpenFang kannte den Vertrag nicht und erfand ein eigenes Format.
    from core.desktop_schleife import _frage
    from core.desktop_schleife_contract import ANWEISUNG
    frage = _frage("Öffne Chrome", 1, 8, [], "", [], "eval-a.txt", None)
    assert frage.startswith(ANWEISUNG)
    assert "in EINER Zeile, ohne Codeblock" in ANWEISUNG
    assert frage.rstrip().endswith("in einer Zeile, ohne Codeblock.")


# ── Eigener Schalter nur fuer die Herkunft (Betreiber 01.12.2026: "Ja, nur getippte") ─────────────


@pytest.mark.parametrize("wert", ["", "0", "nein", "true", "an", " 2 "])
def test_nur_getippt_schaltet_nur_bei_1(wert):
    from core.desktop_freigabe import NUR_GETIPPT, nur_getippt_an
    assert nur_getippt_an({}) is False
    assert nur_getippt_an({NUR_GETIPPT: wert}) is False
    assert nur_getippt_an({NUR_GETIPPT: " 1 "}) is True


@pytest.mark.parametrize("herkunft", [None, "", "autonom", "gesprochen", "frei", "Getippt"])
def test_nur_getippt_laesst_nur_belegte_saetze_eine_aufgabe_starten(herkunft):
    from core.desktop_freigabe import NUR_GETIPPT
    umgebung = {NUR_GETIPPT: "1"}
    assert desktop_herkunft(herkunft, umgebung) is None
    assert desktop_herkunft("getippt", umgebung) == GETIPPT
    # von aussen bleibt ausgeschlossen, auch mit Beleg
    assert desktop_herkunft("getippt", umgebung, kanal={"art": "telegram"}) is None


@pytest.mark.parametrize("herkunft", [None, "getippt", "gesprochen"])
def test_nur_getippt_beruehrt_die_bestaetigungspflicht_nicht(herkunft):
    from core.desktop_freigabe import NUR_GETIPPT
    umgebung = {NUR_GETIPPT: "1"}
    assert rueckfrage_an(umgebung) is False
    assert bestaetigung_noetig(True, False, herkunft, umgebung) is False
    # der Hauptschalter behaelt seine Bedeutung: beides
    beides = {RUECKFRAGE: "1"}
    assert bestaetigung_noetig(True, False, herkunft, beides) is True
    assert desktop_herkunft("gesprochen", beides) is None


def test_ohne_beide_schalter_bleibt_es_frei():
    from core.desktop_freigabe import NUR_GETIPPT
    assert desktop_herkunft(None, {NUR_GETIPPT: "0", RUECKFRAGE: "0"}) == FREI


def test_nur_getippt_haelt_im_plan_ausfuehrer_die_aufgabe_an_ohne_bestaetigung_zu_verlangen(monkeypatch):
    """Ein nicht belegter Satz startet keine Desktop-Aufgabe; nach einer Bestaetigung wird nicht gefragt."""
    from core.desktop_freigabe import NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.delenv(RUECKFRAGE, raising=False)
    monkeypatch.setenv(NUR_GETIPPT, "1")
    hop = PlanExecutor().execute(_klick_hop())["executed"]["click"]
    assert hop["ok"] is False
    assert hop["error"] == "desktop.task: nur aus getippter Eingabe"
    # mit Beleg geht es an dieser Sperre vorbei (der Lauf endet spaeter, ohne OpenFang, an anderer Stelle)
    mit = PlanExecutor().execute(_klick_hop(), eingabe_herkunft="getippt")["executed"]["click"]
    assert mit["error"] != "desktop.task: nur aus getippter Eingabe"
    assert "confirmation required" not in str(mit["error"])


def test_feste_lesesaetze_fragen_die_herkunft_nicht():
    """Der Schalter gilt fuer Desktop-Aufgaben und den App-Start (Planausfuehrer). Die Lese-Wege bleiben frei."""
    for datei in ("desktop_fenster.py", "desktop_antwort.py", "desktop_sicht.py", "desktop_augen.py"):
        quelle = (ROOT / "brain/the_brain/core" / datei).read_text(encoding="utf-8")
        assert "desktop_herkunft" not in quelle and "nur_getippt_an" not in quelle, datei


# ── Fester App-Start nur aus getippter Eingabe (Koordination 01.12.2026) ─────────────────────────


@pytest.mark.parametrize("herkunft", [None, "", "gesprochen", "autonom", "frei", "Getippt"])
def test_app_start_ohne_schalter_bleibt_wie_bisher_frei(herkunft):
    from core.desktop_freigabe import NUR_GETIPPT, app_start_erlaubt
    assert app_start_erlaubt(herkunft, {}) is True
    assert app_start_erlaubt(herkunft, {NUR_GETIPPT: "0"}) is True
    # der Hauptschalter (Bestaetigungspflicht) aendert am App-Start nichts
    assert app_start_erlaubt(herkunft, {RUECKFRAGE: "1"}) is True


@pytest.mark.parametrize("herkunft", [None, "", "gesprochen", "autonom", "frei", "Getippt"])
def test_app_start_mit_schalter_nur_mit_beleg(herkunft):
    from core.desktop_freigabe import NUR_GETIPPT, app_start_erlaubt
    umgebung = {NUR_GETIPPT: "1"}
    assert app_start_erlaubt(herkunft, umgebung) is False
    assert app_start_erlaubt("getippt", umgebung) is True
    assert app_start_erlaubt("getippt", umgebung, {"art": "telegram"}) is False


def _app_hop(satz="Öffne den Editor"):
    from core.plan_schema import HopSpec, Plan
    _VERZEICHNIS.eintragen("desktop_app", "direct:core.desktop_app:app")
    return Plan(plan_id="desktop-app-test", intent=satz, rationale="test",
                hops=[HopSpec(step_id="app", description=satz, capability="desktop_app", arg_template=satz,
                              execution_target="direct:core.desktop_app:app")])


@pytest.fixture
def app_aufrufe(monkeypatch):
    """Der Werkzeug-Aufruf des App-Starts als Attrappe: merkt nur, womit er gerufen wurde."""
    from types import SimpleNamespace
    from core import desktop_app
    aufrufe = []

    def fester_aufruf(werkzeug, argumente, kontext):
        aufrufe.append((werkzeug, dict(argumente)))
        return {"ok": True, "getan": "gestartet", "trocken": False, "fenster_da": True, "task_id": "dt-test"}

    monkeypatch.setattr(desktop_app, "fester_aufruf", fester_aufruf)
    monkeypatch.setattr(desktop_app, "kontext", lambda: SimpleNamespace(plan_id="plan-test"))
    monkeypatch.delenv(RUECKFRAGE, raising=False)
    return aufrufe


@pytest.mark.parametrize("satz", ["Öffne den Editor", "Hol Chrome nach vorn"])
def test_app_start_mit_schalter_ohne_beleg_ruft_kein_werkzeug(monkeypatch, app_aufrufe, satz):
    from core.desktop_freigabe import APP_START_ABLEHNUNG, NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.setenv(NUR_GETIPPT, "1")
    hop = PlanExecutor().execute(_app_hop(satz))["executed"]["app"]
    assert (hop["ok"], hop["error"]) == (False, APP_START_ABLEHNUNG)
    assert app_aufrufe == []
    gesprochen = PlanExecutor().execute(_app_hop(satz), eingabe_herkunft="gesprochen")["executed"]["app"]
    assert gesprochen["error"] == APP_START_ABLEHNUNG and app_aufrufe == []


def test_app_start_mit_schalter_und_beleg_laeuft(monkeypatch, app_aufrufe):
    from core.desktop_freigabe import NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.setenv(NUR_GETIPPT, "1")
    hop = PlanExecutor().execute(_app_hop(), eingabe_herkunft="getippt")["executed"]["app"]
    assert hop["ok"] is True, hop
    assert app_aufrufe == [("desktop_app", {"programm": "editor", "modus": "oeffnen"})]


def test_app_start_mit_schalter_und_beleg_aber_von_aussen_laeuft_nicht(monkeypatch, app_aufrufe):
    from core.desktop_freigabe import APP_START_ABLEHNUNG, NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.setenv(NUR_GETIPPT, "1")
    hop = PlanExecutor().execute(_app_hop(), eingabe_herkunft="getippt",
                                 antwortkanal={"art": "telegram"})["executed"]["app"]
    assert hop["error"] == APP_START_ABLEHNUNG and app_aufrufe == []


def test_app_start_ohne_schalter_laeuft_auch_ohne_beleg(monkeypatch, app_aufrufe):
    from core.desktop_freigabe import NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.delenv(NUR_GETIPPT, raising=False)
    hop = PlanExecutor().execute(_app_hop())["executed"]["app"]
    assert hop["ok"] is True, hop
    assert len(app_aufrufe) == 1


def test_die_ablehnung_des_app_starts_hat_einen_eigenen_satz():
    from core import desktop_app
    from core.desktop_freigabe import APP_START_ABLEHNUNG
    assert desktop_app.fehlerart(APP_START_ABLEHNUNG) == "nur_getippt"
    satz = desktop_app.fehlersatz(None, APP_START_ABLEHNUNG)
    assert satz == "Programme öffne oder hole ich nur aus einem getippten Satz nach vorn. Ich habe am Desktop nichts angefasst."


# ── App-Start: jede Schreibung des Ziels und jeder Aufrufweg (Sicherheitspruefung 01.12.2026) ────


@pytest.mark.parametrize("ziel, faehigkeit", [
    ("direct:core.desktop_app:app", None),
    ("  Direct:Core.Desktop_App:App ", None),
    ("direct:the_brain.core.desktop_app:app", None),
    ("direct:brain.the_brain.core.desktop_app:app", None),
    ("direct:core.desktop_app:irgendwas", None),
    ("direct:core.desktop_app", None),
    ("mcp:brain-desktop:spaces-desktop:desktop_app", None),
    ("mcp:ein-anderer:spaces-desktop:Desktop_App", None),
    ("direct:egal.modul:funktion", "desktop_app"),
    ("openfang:irgendein-agent", " Desktop_App "),
    (None, "desktop_app"),
])
def test_app_start_wird_in_jeder_schreibung_erkannt(ziel, faehigkeit):
    from core.desktop_freigabe import ist_app_start
    assert ist_app_start(ziel, faehigkeit) is True


@pytest.mark.parametrize("ziel, faehigkeit", [
    ("direct:core.desktop_fenster:fenster", "desktop_fenster"),
    ("direct:core.desktop_app_liste:lesen", "andere"),
    ("mcp:brain-desktop:spaces-desktop:desktop_fenster", None),
    ("mcp:brain-desktop:spaces-desktop:desktop_task_start", "desktop_skill"),
    ("openfang:skill-coordinator", "desktop_skill"),
    ("", ""), (None, None), (7, 7),
])
def test_andere_ziele_sind_kein_app_start(ziel, faehigkeit):
    from core.desktop_freigabe import ist_app_start
    assert ist_app_start(ziel, faehigkeit) is False


def _hop_mit(ziel, faehigkeit="desktop_app", satz="Öffne den Editor"):
    from core.plan_schema import HopSpec, Plan
    _VERZEICHNIS.eintragen(faehigkeit, ziel)
    return Plan(plan_id="desktop-app-weg", intent=satz, rationale="test",
                hops=[HopSpec(step_id="app", description=satz, capability=faehigkeit, arg_template=satz,
                              execution_target=ziel)])


@pytest.mark.parametrize("ziel, faehigkeit", [
    ("direct:the_brain.core.desktop_app:app", "etwas_anderes"),   # anders geschriebenes Ziel
    ("Direct:Core.Desktop_App:App", "etwas_anderes"),
    ("direct:core.desktop_fenster:fenster", "desktop_app"),       # ueber die Faehigkeit
    ("mcp:brain-desktop:spaces-desktop:desktop_app", "etwas_anderes"),
])
def test_planausfuehrer_sperrt_den_app_start_auf_jedem_weg(monkeypatch, app_aufrufe, ziel, faehigkeit):
    from core.desktop_freigabe import APP_START_ABLEHNUNG, NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.setenv(NUR_GETIPPT, "1")
    hop = PlanExecutor().execute(_hop_mit(ziel, faehigkeit))["executed"]["app"]
    assert (hop["ok"], hop["error"]) == (False, APP_START_ABLEHNUNG)
    assert app_aufrufe == []


def test_direkter_aufruf_ohne_plan_kontext_ist_mit_schalter_zu(monkeypatch, app_aufrufe):
    """Wer core.desktop_app.app am Planausfuehrer vorbei ruft, traegt keine Herkunft: zu."""
    from core import desktop_app
    from core.desktop_freigabe import NUR_GETIPPT
    monkeypatch.setenv(NUR_GETIPPT, "1")
    for aufruf in ("Öffne den Editor", {"value": "Öffne den Editor"}, {"value": "Hol Chrome nach vorn", "_intent": "x"},
                   None, {"value": {"_eingabe_herkunft": "getippt", "value": "Öffne den Editor"}},   # verschachtelt
                   {"value": "Öffne den Editor", "_eingabe_herkunft": "gesprochen"},
                   {"value": "Öffne den Editor", "_eingabe_herkunft": "getippt", "_app_start_kanal": {"art": "telegram"}}):
        assert desktop_app.app(aufruf) == {"success": False, "error": "nur_getippt"}, aufruf
    assert desktop_app.app("Öffne den Editor", "Öffne den Editor", _eingabe_herkunft="getippt") == {
        "success": False, "error": "nur_getippt"}  # nur der Aufruf selbst zaehlt, kein Schluesselwort daneben
    assert app_aufrufe == []
    assert desktop_app.fehlersatz({"success": False, "error": "nur_getippt"}).startswith("Programme öffne oder hole ich nur")


def test_direkter_aufruf_mit_beleg_laeuft_und_ohne_schalter_wie_bisher(monkeypatch, app_aufrufe):
    from core import desktop_app
    from core.desktop_freigabe import NUR_GETIPPT
    monkeypatch.setenv(NUR_GETIPPT, "1")
    ergebnis = desktop_app.app({"value": "Öffne den Editor", "_eingabe_herkunft": "getippt"})
    assert ergebnis["success"] is True and len(app_aufrufe) == 1
    monkeypatch.delenv(NUR_GETIPPT, raising=False)
    assert desktop_app.app("Öffne den Editor")["success"] is True and len(app_aufrufe) == 2


def test_der_planausfuehrer_reicht_die_herkunft_selbst_an_den_app_start(monkeypatch, app_aufrufe):
    """Der Beleg kommt aus dem Plan-Kontext, nicht aus dem Plan: Ein Argument mit dem Feld zaehlt nicht."""
    from core import desktop_app
    from core.desktop_freigabe import APP_START_ABLEHNUNG, NUR_GETIPPT
    from core.plan_executor import PlanExecutor
    monkeypatch.setenv(NUR_GETIPPT, "1")
    gesehen = []
    echt_app = desktop_app.app

    def app(value=None, _intent=None, **mehr):
        gesehen.append(dict(value) if isinstance(value, dict) else value)
        return echt_app(value, _intent, **mehr)

    monkeypatch.setattr(desktop_app, "app", app)
    hop = PlanExecutor().execute(_hop_mit("direct:core.desktop_app:app"), eingabe_herkunft="getippt")["executed"]["app"]
    assert hop["ok"] is True, hop
    assert gesehen and gesehen[0].get("_eingabe_herkunft") == "getippt"
    ohne = PlanExecutor().execute(_hop_mit("direct:core.desktop_app:app"))["executed"]["app"]
    assert ohne["error"] == APP_START_ABLEHNUNG and len(gesehen) == 1  # die Funktion wurde gar nicht gerufen

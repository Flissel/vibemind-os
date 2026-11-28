"""Desktop frei, ein Hauptschalter (core/desktop_freigabe.py), Vorgabe des Betreibers 24.11.2026."""
from __future__ import annotations

from pathlib import Path

import pytest

from core.desktop_freigabe import (
    FREI, GETIPPT, RUECKFRAGE, ZUGELASSEN, bestaetigung_noetig, desktop_herkunft, rueckfrage_an,
)

ROOT = Path(__file__).resolve().parents[3]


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


# ─── Rueckfrage vor jedem Befehl (Desktop Commander, Betreiber 28.11.2026) ─────
# Gilt immer, auch wenn der Hauptschalter "frei" steht: Befehle laufen nur nach einem Ja-Knopf,
# den der Hauptprozess der App zeichnet (echter Mausdruck). Kein gesprochenes oder getipptes Ja.
SCHLUESSEL = "s" * 40
UMGEBUNG = {"VIBEMIND_EINGABE_SCHLUESSEL": SCHLUESSEL}
BEFEHL = {"befehl": "Get-ChildItem", "ordner": "C:\\Arbeit\\Desktop", "shell": "powershell.exe",
          "timeout_ms": 60000, "text": "Set-Location -LiteralPath 'C:\\Arbeit\\Desktop'; Get-ChildItem"}
TASK = "dt-20261128-120000-abcdef"


def _ja(frage, zeit):
    from core.desktop_freigabe import befehl_satz
    from core.desktop_tagesrest import eingabe_zeichen
    return eingabe_zeichen(SCHLUESSEL, befehl_satz(frage["kennung"], frage["hash"]), zeit)


def test_die_rueckfrage_zeigt_den_ganzen_befehl_ordner_shell_und_zeit():
    from core.desktop_freigabe import BEFEHL_GILT_S, BefehlRueckfragen
    frage = BefehlRueckfragen().stellen(TASK, BEFEHL, trocken=False, jetzt=1000.0)
    assert frage["anzeige"] == {"befehl": "Get-ChildItem", "text": BEFEHL["text"], "ordner": BEFEHL["ordner"],
                                "shell": "powershell.exe", "zeit_s": 60, "trocken": False}
    assert frage["ablauf"] == 1000.0 + BEFEHL_GILT_S
    assert len(frage["kennung"]) >= 16 and len(frage["hash"]) == 64


def test_nur_ein_gezeichnetes_ja_gibt_genau_diesen_befehl_einmal_frei():
    from core.desktop_freigabe import BefehlRueckfragen
    r = BefehlRueckfragen()
    frage = r.stellen(TASK, BEFEHL, trocken=False, jetzt=1000.0)
    assert r.freigegeben(TASK, frage["kennung"]) is None
    assert r.antworten(frage["kennung"], True, "1000.falsch", umgebung=UMGEBUNG, jetzt=1001.0) == "zeichen_ungueltig"
    assert r.antworten(frage["kennung"], True, _ja(frage, 1001), umgebung=UMGEBUNG, jetzt=1001.0) == "ja"
    assert r.freigegeben(TASK, frage["kennung"]) == BEFEHL
    assert r.freigegeben(TASK, frage["kennung"]) is None
    assert r.antworten(frage["kennung"], True, _ja(frage, 1002), umgebung=UMGEBUNG, jetzt=1002.0) == "unbekannt"


def test_ohne_schluessel_zaehlt_kein_ja():
    from core.desktop_freigabe import BefehlRueckfragen
    r = BefehlRueckfragen()
    frage = r.stellen(TASK, BEFEHL, trocken=False, jetzt=1000.0)
    assert r.antworten(frage["kennung"], True, _ja(frage, 1001), umgebung={}, jetzt=1001.0) == "zeichen_ungueltig"


def test_ein_ja_fuer_einen_anderen_befehl_oder_eine_andere_frage_zaehlt_nicht():
    from core.desktop_freigabe import BefehlRueckfragen
    r = BefehlRueckfragen()
    erste = r.stellen(TASK, BEFEHL, trocken=False, jetzt=1000.0)
    zweite = r.stellen("dt-20261128-120001-abcdef", {**BEFEHL, "befehl": "dir", "text": "x; dir"}, trocken=False,
                       jetzt=1000.0)
    assert r.antworten(zweite["kennung"], True, _ja(erste, 1001), umgebung=UMGEBUNG, jetzt=1001.0) == "zeichen_ungueltig"


def test_abgelaufen_verworfen_oder_nein_heisst_nichts_laeuft():
    from core.desktop_freigabe import BEFEHL_GILT_S, BefehlRueckfragen
    r = BefehlRueckfragen()
    frage = r.stellen(TASK, BEFEHL, trocken=False, jetzt=1000.0)
    spaet = 1000 + BEFEHL_GILT_S + 1
    assert r.antworten(frage["kennung"], True, _ja(frage, spaet), umgebung=UMGEBUNG, jetzt=float(spaet)) == "abgelaufen"
    frage = r.stellen(TASK, BEFEHL, trocken=False, jetzt=2000.0)
    neu = r.stellen(TASK, BEFEHL, trocken=False, jetzt=2001.0)  # neue Frage derselben Aufgabe verwirft die alte
    assert r.antworten(frage["kennung"], True, _ja(frage, 2002), umgebung=UMGEBUNG, jetzt=2002.0) == "unbekannt"
    r.verwerfen(TASK)
    assert r.antworten(neu["kennung"], True, _ja(neu, 2003), umgebung=UMGEBUNG, jetzt=2003.0) == "unbekannt"
    frage = r.stellen(TASK, BEFEHL, trocken=False, jetzt=3000.0)
    assert r.antworten(frage["kennung"], False, None, umgebung=UMGEBUNG, jetzt=3001.0) == "nein"
    assert r.freigegeben(TASK, frage["kennung"]) is None


def test_im_trockenlauf_gibt_auch_ein_ja_nichts_frei():
    from core.desktop_freigabe import BefehlRueckfragen
    r = BefehlRueckfragen()
    frage = r.stellen(TASK, BEFEHL, trocken=True, jetzt=1000.0)
    assert frage["anzeige"]["trocken"] is True
    assert r.antworten(frage["kennung"], True, _ja(frage, 1001), umgebung=UMGEBUNG, jetzt=1001.0) == "trocken"
    assert r.freigegeben(TASK, frage["kennung"]) is None


def test_die_rueckfrage_haengt_nicht_am_hauptschalter():
    from core import desktop_freigabe
    quelle = (ROOT / "brain/the_brain/core/desktop_freigabe.py").read_text(encoding="utf-8")
    teil = quelle.split("class BefehlRueckfragen", 1)[1]
    assert "rueckfrage_an" not in teil and "RUECKFRAGE" not in teil
    assert desktop_freigabe.BEFEHL_GILT_S == 120

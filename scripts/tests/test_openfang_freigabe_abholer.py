"""OpenFang-Freigabe-Abholer (Plan 2026-12-04, Tests H1-H3), ohne echte Dienste."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "openfang_freigabe_abholer.py"


def _modul():
    spec = importlib.util.spec_from_file_location("openfang_freigabe_abholer", SCRIPT)
    assert spec and spec.loader
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul  # dataclasses mit `from __future__ import annotations`
    spec.loader.exec_module(modul)
    return modul


ab = _modul()
OF = "http://openfang.test"
SALES = "http://sales.test"
SUMMARY = 'shell_exec: {"command":"curl -H \\"Authorization: Bearer abcdef0123456789xyz\\" x"}'


class FakeDienste:
    """OpenFang und Sales als Speicher; zeichnet jeden Aufruf auf."""

    def __init__(self):
        self.werkzeug = []          # OpenFang: wartende Werkzeug-Freigaben
        self.plaene = []            # OpenFang: wartende Plaene
        self.plaene_status = 200
        self.openfang_status = 200
        self.decide_antwort = (200, {"status": "resolved"})
        self.sales = {}             # quelle_ref -> {"kennung", "details", "offen"}
        self.auftraege = []
        self.aufrufe = []

    def __call__(self, methode, url, kopf, rumpf):
        daten = json.loads(rumpf) if rumpf else None
        self.aufrufe.append((methode, url, daten, rumpf))
        if url.startswith("https://api.telegram.org/"):
            return 200, b"{}"
        if url == OF + "/api/approvals":
            return self.openfang_status, json.dumps({"approvals": self.werkzeug}).encode()
        if url == OF + "/api/runtime/approvals":
            return self.plaene_status, json.dumps({"approvals": self.plaene}).encode()
        if url == OF + "/api/approvals/decide":
            status, antwort = self.decide_antwort
            return status, json.dumps(antwort).encode()
        pfad = url.removeprefix(SALES + "/api/freigaben/")
        if pfad == "eintrag":
            ref = daten["quelle_ref"]
            if ref in self.sales and self.sales[ref]["offen"]:
                return 200, json.dumps({"kennung": self.sales[ref]["kennung"], "neu": False}).encode()
            kennung = f"fg-{len(self.sales):010d}".replace("0", "a")
            self.sales[ref] = {"kennung": kennung, "details": daten["details"], "titel": daten["titel"],
                               "offen": True}
            return 201, json.dumps({"kennung": kennung, "neu": True}).encode()
        if pfad == "offen":
            return 200, json.dumps({"eintraege": [{"quelle_ref": r, "kennung": e["kennung"]}
                                                  for r, e in self.sales.items() if e["offen"]]}).encode()
        if pfad == "schliessen":
            self.sales[daten["quelle_ref"]]["offen"] = False
            return 200, b'{"geschlossen": 1}'
        if pfad == "auftraege":
            liste, self.auftraege = self.auftraege, []
            return 200, json.dumps({"auftraege": liste}).encode()
        if pfad.startswith("auftraege/"):
            return 200, b'{"ok": true}'
        raise AssertionError(f"unerwarteter Aufruf {methode} {url}")

    def an(self, ziel):
        return [a for a in self.aufrufe if a[1].endswith(ziel)]


@pytest.fixture
def dienste():
    return FakeDienste()


@pytest.fixture
def abholer(dienste, tmp_path):
    e = ab.Einstellungen(openfang_url=OF, openfang_schluessel="of-test", sales_url=SALES,
                         sales_schluessel="sales-test", link_basis="https://laden.example",
                         telegram_token="tg-test", telegram_chat="1",
                         stand_datei=str(tmp_path / "stand"), herzschlag_datei=str(tmp_path / "herz"))
    return ab.Abholer(e, http=dienste)


def _werkzeug(i="5b0e2c1a-0000-4000-8000-0000000000aa", summary=SUMMARY):
    return {"id": i, "agent_id": "0f7c1d2e-0000-4000-8000-000000000001", "agent_name": "coder",
            "tool_name": "shell_exec", "action_summary": summary, "risk_level": "high",
            "requested_at": "2026-12-04T12:00:00Z", "timeout_secs": 300, "status": "pending"}


# H1 ----------------------------------------------------------------------------

def test_h1_wartende_werden_einmal_eingetragen_und_gemeldet(abholer, dienste):
    dienste.werkzeug = [_werkzeug()]
    dienste.plaene = [{"approval_ref": "ar-1", "agent_id": "a1", "plan_id": "p-1", "plan_revision": 2,
                       "space_id": "s-1", "max_plan_cost_microusd": 5000,
                       "expires_at": "2026-12-04T12:10:00Z"}]
    assert abholer.takt(1000.0)["neu"] == 2
    werkzeug = dienste.sales["werkzeug:5b0e2c1a-0000-4000-8000-0000000000aa"]["details"]
    assert werkzeug["laeuft_ab"] == "2026-12-04T12:05:00Z" and werkzeug["weg"] == "werkzeug"
    assert dienste.sales["plan:ar-1"]["details"]["plan_revision"] == 2
    hinweise = [a for a in dienste.aufrufe if "telegram" in a[1]]
    assert len(hinweise) == 2
    assert "/freigaben?tab=technik&art=agenten#fg-" in hinweise[0][2]["text"]
    # Zweiter Takt und ein neuer Abholer (Neustart): kein zweiter Eintrag, kein zweiter Hinweis.
    assert abholer.takt(1005.0)["neu"] == 0
    neu = ab.Abholer(abholer.e, http=dienste)
    assert neu.takt(1010.0)["neu"] == 0
    assert len([a for a in dienste.aufrufe if "telegram" in a[1]]) == 2


def test_h1_verschwundene_werden_geschlossen(abholer, dienste):
    dienste.werkzeug = [_werkzeug()]
    abholer.takt(1000.0)
    dienste.werkzeug = []
    assert abholer.takt(1005.0)["geschlossen"] == 1
    assert not any(e["offen"] for e in dienste.sales.values())


def test_h1_ohne_openfang_wird_nichts_geschlossen(abholer, dienste):
    dienste.werkzeug = [_werkzeug()]
    abholer.takt(1000.0)
    dienste.openfang_status = 500
    ergebnis = abholer.takt(1005.0)
    assert ergebnis["fehler"] == "status_500" and ergebnis["geschlossen"] == 0
    assert all(e["offen"] for e in dienste.sales.values())


def test_h1_unlesbare_planliste_schliesst_keine_plaene(abholer, dienste):
    dienste.plaene = [{"approval_ref": "ar-1", "agent_id": "a1", "plan_id": "p", "plan_revision": 1,
                       "space_id": "s", "max_plan_cost_microusd": 1, "expires_at": "x"}]
    abholer.takt(1000.0)
    dienste.plaene_status = 503
    assert abholer.takt(1005.0)["geschlossen"] == 0
    assert dienste.sales["plan:ar-1"]["offen"]


# H2 ----------------------------------------------------------------------------

def _auftrag(text='{"v":1,"weg":"werkzeug","ergebnis":"zustimmen","nonce":"ä-ü"}'):
    return {"id": "11111111-2222-3333-4444-555555555555", "art": "openfang_entscheidung",
            "nutzlast": {"entscheidung": text, "schluessel_id": "sales-1", "signatur": "ab" * 64}}


def test_h2_entscheidung_wird_unveraendert_weitergereicht(abholer, dienste):
    auftrag = _auftrag()
    dienste.auftraege = [auftrag]
    abholer.takt(1000.0)
    (_, _, gesendet, roh), = dienste.an("/api/approvals/decide")
    assert gesendet == auftrag["nutzlast"]
    assert json.loads(roh)["entscheidung"].encode("utf-8") == auftrag["nutzlast"]["entscheidung"].encode("utf-8")
    (_, _, rueck, _), = dienste.an("/auftraege/" + auftrag["id"])
    assert rueck == {"ok": True, "fehler": None}


def test_h2_ablehnung_durch_openfang_landet_als_fehler_in_sales(abholer, dienste):
    dienste.auftraege = [_auftrag()]
    dienste.decide_antwort = (403, {"error": "unterschrift_ungueltig"})
    abholer.takt(1000.0)
    (_, _, rueck, _), = dienste.an("/auftraege/11111111-2222-3333-4444-555555555555")
    assert rueck == {"ok": False, "fehler": "openfang 403 unterschrift_ungueltig"}


def test_h2_der_abholer_stimmt_nie_selbst_zu(abholer, dienste):
    dienste.werkzeug = [_werkzeug()]
    abholer.takt(1000.0)
    assert not any(a[1].endswith("/approve") for a in dienste.aufrufe)
    assert not dienste.an("/api/approvals/decide")


# H3 ----------------------------------------------------------------------------

def test_h3_geheimnisse_werden_ausgeblendet_die_bindung_bleibt_am_original(abholer, dienste):
    geheim = 'deploy --token=ghp_1234567890abcdef password: "hunter2hunter" key=sk-0123456789abcdefABCDEF0123456789'
    dienste.werkzeug = [_werkzeug(summary=geheim)]
    abholer.takt(1000.0)
    details = next(iter(dienste.sales.values()))["details"]
    for teil in ("ghp_1234567890abcdef", "hunter2hunter", "sk-0123456789abcdefABCDEF0123456789"):
        assert teil not in details["zusammenfassung"]
        assert teil not in json.dumps([a[2] for a in dienste.aufrufe if a[2]])
    assert ab.AUSGEBLENDET in details["zusammenfassung"]
    assert details["summary_sha256"] == ab.summary_sha256(geheim)


def test_h3_bearer_und_uuid():
    text = "Authorization: Bearer abcdef0123456789xyz agent 0f7c1d2e-0000-4000-8000-000000000001"
    aus = ab.ausblenden(text)
    assert "abcdef0123456789xyz" not in aus and "0f7c1d2e-0000-4000-8000-000000000001" in aus


# F7, Herzschlag ------------------------------------------------------------------

def test_konfig_aenderung_wird_gemeldet(abholer, dienste, tmp_path):
    konfig = tmp_path / "config.toml"
    konfig.write_text("[human_approval]\nrequired = true\n", encoding="utf-8")
    abholer.e.konfig_datei = str(konfig)
    assert abholer.konfig_pruefen(1000.0) is False           # erste Messung
    konfig.write_text("[human_approval]\nrequired = false\n", encoding="utf-8")
    assert abholer.konfig_pruefen(1010.0) is False           # erst nach 60 s wieder
    assert abholer.konfig_pruefen(1070.0) is True
    meldung = [a for a in dienste.aufrufe if "telegram" in a[1]][-1][2]["text"]
    assert "required" not in meldung and "geändert" in meldung


def test_herzschlag_nur_nach_erfolgreichem_takt(abholer, dienste):
    assert abholer.takt(1000.0)["fehler"] is None
    assert ab.gesund(abholer.e, 1020.0) and not ab.gesund(abholer.e, 1040.0)
    dienste.openfang_status = 500
    abholer.takt(1100.0)
    assert not ab.gesund(abholer.e, 1101.0)


def test_ohne_schluessel_startet_er_nicht(monkeypatch):
    for name in ("OPENFANG_API_KEY", "SALES_FREIGABE_URL", "SALES_FREIGABE_SCHLUESSEL"):
        monkeypatch.delenv(name, raising=False)
    assert ab.main(["--einmal"]) == 2

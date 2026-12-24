"""Stand einer Prototyp-Karte beim Oeffnen der Idee (POST /api/ideas/prototyp-stand).

Ohne Netz: OpenFang ist ersetzt. Das Werkzeug selbst pruefen die Tests in spaces/ideas/tests/test_idea_prototyp.py.
Alle Kennungen sind erfunden.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capability_targets, prototyp_stand  # noqa: E402
from core.openfang_runtime_authority import RuntimeAuthorityPending, RuntimeAuthorityRefs  # noqa: E402
from web.routers import prototyp_stand as route  # noqa: E402

KARTE = "0123456789abcdef0123456789abcdef"
WEG = "/api/ideas/prototyp-stand"
QUITTUNG = {"karte": KARTE, "stand": "fertig", "stand_am": "2026-12-24T16:05:00+00:00", "geschrieben": True}


@pytest.fixture
def app():
    anwendung = FastAPI()
    anwendung.include_router(route.router)
    return TestClient(anwendung, base_url="http://127.0.0.1:5000")


@pytest.fixture
def openfang(monkeypatch):
    """Der echte McpExecutor mit einer Attrappe von OpenFang; merkt Kontext und Aufruf."""
    stand = SimpleNamespace(kontexte=[], aufrufe=[], inhalt=QUITTUNG, ist_fehler=False, wartet=False)

    class Zulassung:
        def prepare_invocation(self, kontext):
            stand.kontexte.append(kontext)
            if stand.wartet:
                return RuntimeAuthorityPending("abc", kontext.invocation_id)
            return RuntimeAuthorityRefs("agent-1", "freigabe", "kosten", kontext.invocation_id)

    def anfrage(self, method, url, *, headers, payload, retry_transient):
        stand.aufrufe.append(payload["params"])
        assert retry_transient is False
        return {"jsonrpc": "2.0", "id": payload["id"], "result": {
            "content": [{"type": "text", "text": json.dumps(stand.inhalt)}], "isError": stand.ist_fehler}}

    monkeypatch.setattr(capability_targets.RuntimeAuthorityClient, "from_environment", classmethod(lambda cls: Zulassung()))
    monkeypatch.setattr(capability_targets.McpExecutor, "_configuration", lambda self: ("http://openfang.test", "x"))
    monkeypatch.setattr(capability_targets.McpExecutor, "_request_json", anfrage)
    return stand


def test_genau_ein_aufruf_des_werkzeugs_ohne_kennung_der_aenderung(app, openfang):
    antwort = app.post(WEG, json={"karte": KARTE})
    assert (antwort.status_code, antwort.json()) == (200, {"ok": True, "stand": "fertig", "geschrieben": True})
    [aufruf] = openfang.aufrufe
    assert aufruf["name"].endswith("idea_prototyp_stand") and aufruf["arguments"] == {"id": KARTE}
    [kontext] = openfang.kontexte
    assert (kontext.space_id, kontext.agent_name) == ("ideas", "brain-ideas")


def test_jeder_abruf_ist_ein_eigener_vorgang(app, openfang):
    app.post(WEG, json={"karte": KARTE})
    app.post(WEG, json={"karte": KARTE})
    assert len({k.invocation_id for k in openfang.kontexte}) == len({k.plan_id for k in openfang.kontexte}) == 2


@pytest.mark.parametrize("ist_fehler", [True, False])
@pytest.mark.parametrize("meldung", ["configuration_error: ENTWURF_SCHLUESSEL must be set", "idea_not_found"])
def test_fehler_des_werkzeugs(app, openfang, ist_fehler, meldung):
    openfang.inhalt, openfang.ist_fehler = {"error": meldung}, ist_fehler
    antwort = app.post(WEG, json={"karte": KARTE})
    assert (antwort.status_code, antwort.json()) == (200, {"ok": False, "grund": "werkzeug_fehler"})


@pytest.mark.parametrize("inhalt", [[], {}, {"stand": 7}, {"stand": "fertig"}, "fertig"])
def test_unbrauchbare_quittung(app, openfang, inhalt):
    openfang.inhalt = inhalt
    assert app.post(WEG, json={"karte": KARTE}).json() == {"ok": False, "grund": "werkzeug_fehler"}


def test_wartende_freigabe(app, openfang):
    openfang.wartet = True
    assert app.post(WEG, json={"karte": KARTE}).json() == {"ok": False, "grund": "freigabe_ausstehend"}
    assert openfang.aufrufe == []


def test_openfang_nicht_erreichbar(app, openfang, monkeypatch):
    def weg(cls):
        raise RuntimeError("OPENFANG_URL is required")
    monkeypatch.setattr(capability_targets.RuntimeAuthorityClient, "from_environment", classmethod(weg))
    assert app.post(WEG, json={"karte": KARTE}).json() == {"ok": False, "grund": "werkzeug_fehler"}


@pytest.mark.parametrize("koerper", [
    {}, [], {"karte": ""}, {"karte": 7}, {"karte": "a b"}, {"karte": KARTE + "\n"}, {"karte": KARTE, "stand": "fertig"}])
def test_unbrauchbare_eingabe(app, openfang, koerper):
    assert app.post(WEG, json=koerper).status_code == 400
    assert openfang.kontexte == []


@pytest.mark.parametrize("koepfe", [
    {"Origin": "http://127.0.0.1:5000"}, {"Sec-Fetch-Site": "same-origin"}, {"Host": "fremd.example"}])
def test_nur_lokal_und_nie_aus_einer_webseite(app, openfang, koepfe):
    assert app.post(WEG, json={"karte": KARTE}, headers=koepfe).status_code == 403
    assert openfang.kontexte == []


def test_solange_ein_abruf_laeuft_startet_kein_zweiter(openfang, monkeypatch):
    zweite = []
    echt = capability_targets.McpExecutor._request_json

    def waehrenddessen(self, *args, **kwargs):
        zweite.append(prototyp_stand.holen(KARTE))
        return echt(self, *args, **kwargs)

    monkeypatch.setattr(capability_targets.McpExecutor, "_request_json", waehrenddessen)
    assert prototyp_stand.holen(KARTE)["ok"] is True
    assert zweite == [{"ok": False, "grund": "laeuft"}]
    monkeypatch.setattr(capability_targets.McpExecutor, "_request_json", echt)
    assert prototyp_stand.holen(KARTE)["ok"] is True  # danach wieder frei

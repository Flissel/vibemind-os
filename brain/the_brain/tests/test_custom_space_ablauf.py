"""Custom Space im Chat (Stufe 6): Agent -> Pruefung -> OpenFang MCP -> Agent (core/custom_space_ziel.ablauf).

OpenFang ist eine Attrappe: ``requests.get`` und ``requests.post`` sind ersetzt und zeichnen jede
Anfrage auf. Kein Netz. Alle Namen, Adressen und Inhalte sind erfunden.
"""
from __future__ import annotations

import copy
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_space_ziel as ziel  # noqa: E402
from core import custom_spaces as cs  # noqa: E402

HOST = "198.51.100.7"
OPENFANG = "http://127.0.0.1:4200"
AGENT_ID = "of-agent-7f3a"
DATEI_AGENT_ID = "datei-agent-id-999"
SATZ = "trag 12 Euro fuer das Taxi ein"

EINTRAG = {
    "id": "custom.reisekasse", "kennung": "reisekasse", "prefix": "custom.reisekasse.",
    "basis": "http://198.51.100.7:6201",
    "capabilities": [
        {"name": "custom.reisekasse.liste", "writes": False, "methode": "GET", "pfad": "/api/ausgaben",
         "parameter": []},
        {"name": "custom.reisekasse.eintragen", "writes": True, "methode": "POST", "pfad": "/api/ausgaben",
         "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                       {"name": "zweck", "typ": "string", "pflicht": False}]},
    ],
    "agent": {
        "name": "Reisekasse-Helfer", "agent_name": "space-reisekasse", "agent_id": DATEI_AGENT_ID,
        "auftrag": "Geheimer Auftrag des Agenten: nie im Prompt.",
        "werkzeuge": [
            {"name": "liste", "voller_name": "mcp_custom_reisekasse_liste", "schreibt": False,
             "beschreibung": "Zeigt die erfassten Ausgaben.", "parameter": []},
            {"name": "eintragen", "voller_name": "mcp_custom_reisekasse_eintragen", "schreibt": True,
             "beschreibung": "Traegt eine Ausgabe ein.",
             "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                           {"name": "zweck", "typ": "string", "pflicht": False}]},
        ],
    },
    "beispielsaetze": {"liste": ["zeig die Ausgaben"], "eintragen": ["trag 5 Euro ein"]},
    "gegenbeispiele": ["wie wird das Wetter"],
    "prueffaelle": [{"satz": "welche Ausgaben gibt es", "werkzeug": "liste"}],
}

DATEN = [{"betrag": 12.5, "zweck": "Kaffeebohne Nordbahnhof"}, {"betrag": 3, "zweck": "Fahrschein"}]


def _space():
    (space,) = cs.pruefen({"gehirn": [copy.deepcopy(EINTRAG)]}, host=HOST, lokal_erlaubt=False)
    assert space.agent is not None
    return space


# ── Die Attrappe ──────────────────────────────────────────────────────────────────────────

class _Antwort:
    def __init__(self, status: int = 200, koerper: Any = None, zeilen: Optional[List[str]] = None,
                 roh: Optional[bytes] = None) -> None:
        self.status_code = status
        self._koerper = koerper
        self._zeilen = zeilen or []
        self._roh = roh if roh is not None else (json.dumps(koerper).encode("utf-8") if koerper is not None else b"")
        self.headers = {"content-type": "application/json"}
        self.encoding = None
        self.geschlossen = False

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code}", response=self)  # type: ignore[arg-type]

    def json(self) -> Any:
        return json.loads(self._roh.decode("utf-8"))

    @property
    def text(self) -> str:
        return self._roh.decode("utf-8", "replace")

    def iter_lines(self, decode_unicode: bool = False):
        yield from self._zeilen

    def iter_content(self, chunk_size: int = 1):
        for i in range(0, len(self._roh), chunk_size):
            yield self._roh[i:i + chunk_size]

    def close(self) -> None:
        self.geschlossen = True


def _sse_text(text: str) -> List[str]:
    return ["event: chunk", "data: " + json.dumps({"content": text}), "",
            "event: done", "data: " + json.dumps({"usage": {}}), ""]


class OpenFangAttrappe:
    """Zeichnet jede Anfrage auf. ``agent``: Liste der Antworten in Reihenfolge; ein ``str`` ist Text,
    ``("werkzeug", name)`` ein Werkzeugaufruf im Strom, ``("fehler",)`` ein Verbindungsfehler."""

    def __init__(self) -> None:
        self.anfragen: List[Dict[str, Any]] = []
        self.agent: List[Any] = []
        self.agenten = [{"name": "brain-desktop", "id": "of-anderer"}, {"name": "space-reisekasse", "id": AGENT_ID}]
        self.zulassung: Dict[str, Any] = {"status": "approved", "approval_ref": "appr-geheim-1"}
        self.reservierung: Dict[str, Any] = {"status": "reserved", "reservation": {"cost_ref": "cost-geheim-1"}}
        self.mcp_ergebnis: Any = {"content": [{"type": "text", "text": json.dumps(DATEN)}], "isError": False}
        self.mcp_roh: Optional[bytes] = None
        self.mcp_fehler: Optional[Dict[str, Any]] = None
        self.mcp_weiter: Optional[str] = None

    # Nur fuer Tests: wie viele Anfragen einer Art?
    def art(self, art: str) -> List[Dict[str, Any]]:
        return [a for a in self.anfragen if a["art"] == art]

    def get(self, url: str, headers: Any = None, timeout: Any = None, **kw: Any) -> _Antwort:
        self.anfragen.append({"art": "get", "url": url, "headers": dict(headers or {})})
        if url == f"{OPENFANG}/api/agents":
            return _Antwort(200, self.agenten)
        return _Antwort(404, {"error": "nicht da"})

    def post(self, url: str, json: Any = None, headers: Any = None, timeout: Any = None,
             stream: bool = False, **kw: Any) -> _Antwort:
        import json as _json
        eintrag = {"url": url, "json": _json.loads(_json.dumps(json)), "headers": dict(headers or {}),
                   "timeout": timeout, "stream": stream}
        if url.endswith("/message/stream"):
            eintrag["art"] = "agent"
            self.anfragen.append(eintrag)
            if not self.agent:
                raise requests.exceptions.ConnectionError("keine Antwort mehr vorbereitet")
            naechste = self.agent.pop(0)
            if isinstance(naechste, _Antwort):
                return naechste
            if isinstance(naechste, tuple) and naechste[0] == "fehler":
                raise requests.exceptions.ConnectionError("Agent weg")
            if isinstance(naechste, tuple) and naechste[0] == "werkzeug":
                return _Antwort(200, zeilen=["event: tool_use", "data: " + _json.dumps({"tool": naechste[1]}), ""])
            return _Antwort(200, zeilen=_sse_text(naechste))
        if url.endswith("/api/runtime/approvals/admit"):
            eintrag["art"] = "admit"
            self.anfragen.append(eintrag)
            return _Antwort(200, self.zulassung)
        if url.endswith("/api/runtime/cost-reservations"):
            eintrag["art"] = "kosten"
            self.anfragen.append(eintrag)
            return _Antwort(200, self.reservierung)
        if url == f"{OPENFANG}/mcp":
            eintrag["art"] = "mcp"
            self.anfragen.append(eintrag)
            if self.mcp_weiter is not None:        # an einen echten Diener auf 127.0.0.1
                sitzung = requests.Session()
                sitzung.trust_env = False
                return sitzung.post(self.mcp_weiter, json=json, headers=headers, timeout=timeout, stream=stream)
            if self.mcp_roh is not None:
                return _Antwort(200, roh=self.mcp_roh)
            huelle: Dict[str, Any] = {"jsonrpc": "2.0", "id": json["id"]}
            if self.mcp_fehler is not None:
                huelle["error"] = self.mcp_fehler
            else:
                huelle["result"] = self.mcp_ergebnis
            return _Antwort(200, huelle)
        eintrag["art"] = "sonst"
        self.anfragen.append(eintrag)
        return _Antwort(404, {"error": "nicht da"})


@pytest.fixture
def of(monkeypatch):
    attrappe = OpenFangAttrappe()
    monkeypatch.setenv("OPENFANG_URL", OPENFANG)
    monkeypatch.setenv("OPENFANG_API_KEY", "test-schluessel")
    monkeypatch.setattr(requests, "get", attrappe.get)
    monkeypatch.setattr(requests, "post", attrappe.post)

    def _kein_request(*a: Any, **k: Any) -> Any:
        raise AssertionError("requests.request darf hier nicht laufen")

    monkeypatch.setattr(requests, "request", _kein_request)
    monkeypatch.setattr(requests, "delete", _kein_request)
    monkeypatch.setattr("time.sleep", lambda *_a: None)
    return attrappe


def _ablauf(satz: str = SATZ, vorschlag: str = "eintragen") -> Dict[str, Any]:
    return ziel.ablauf(satz, _space(), vorschlag, trace_id="spur-1")


def _ungueltig() -> str:
    return "Der Agent von reisekasse hat keinen gültigen Aufruf geliefert. Es wurde nichts ausgeführt."


# ── Der ganze Ablauf ──────────────────────────────────────────────────────────────────────

def test_lesen_ganzer_ablauf(of):
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "Es gibt zwei Ausgaben, zusammen 15,50 Euro."]
    out = _ablauf("welche Ausgaben gibt es", "liste")
    assert out == {"ok": True, "final_text": "Es gibt zwei Ausgaben, zusammen 15,50 Euro.", "weg": "custom-agent",
                   "space": "custom.reisekasse", "unabhaengig_bestaetigt": False, "daten": DATEN}
    agent = of.art("agent")
    assert len(agent) == 2
    assert all(a["url"] == f"{OPENFANG}/api/agents/{AGENT_ID}/message/stream" for a in agent)
    assert all(a["json"]["message"].startswith("NEUER AUFTRAG") for a in agent)
    assert all(a["timeout"] == 45.0 and a["stream"] is True for a in agent)
    (mcp,) = of.art("mcp")
    assert mcp["json"]["method"] == "tools/call" and mcp["json"]["jsonrpc"] == "2.0"
    assert mcp["json"]["params"] == {"name": "mcp_custom_reisekasse_liste", "arguments": {}}
    assert mcp["headers"]["X-OpenFang-Agent-Id"] == AGENT_ID
    assert mcp["headers"]["X-OpenFang-Approval-Ref"] == "appr-geheim-1"
    assert mcp["headers"]["X-OpenFang-Cost-Ref"] == "cost-geheim-1"
    assert mcp["headers"]["Authorization"] == "Bearer test-schluessel"
    assert mcp["timeout"] == 30 and mcp["stream"] is True
    (admit,) = of.art("admit")
    assert admit["json"]["space_id"] == "custom.reisekasse" and admit["json"]["agent_id"] == AGENT_ID
    assert admit["json"]["correlation_id"] == "spur-1" and admit["json"]["plan_revision"] == 1
    (kosten,) = of.art("kosten")
    assert kosten["json"]["invocation_id"] == mcp["json"]["id"]


def test_schreiben_ganzer_ablauf_unbekannte_angaben_fallen_weg(of):
    of.mcp_ergebnis = {"content": [{"type": "text", "text": json.dumps({"nr": 7})}], "isError": False}
    of.agent = ['{"werkzeug": "mcp_custom_reisekasse_eintragen", '
                '"angaben": {"betrag": 12, "zweck": "Taxi", "pfad": "/etc"}}',
                "Eingetragen: 12 Euro fuer das Taxi."]
    out = _ablauf()
    assert out["ok"] is True and out["daten"] == {"nr": 7}
    assert out["final_text"] == "Eingetragen: 12 Euro fuer das Taxi."
    (mcp,) = of.art("mcp")
    assert mcp["json"]["params"] == {"name": "mcp_custom_reisekasse_eintragen",
                                     "arguments": {"betrag": 12, "zweck": "Taxi"}}


def test_agent_id_kommt_aus_openfang_nicht_aus_der_datei(of):
    of.agenten = [{"name": "space-reisekasse", "id": "of-neu-nach-neustart"}]
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "Zwei Ausgaben."]
    out = _ablauf("welche Ausgaben gibt es", "liste")
    assert out["ok"] is True
    alles = json.dumps(of.anfragen)
    assert DATEI_AGENT_ID not in alles
    assert all("/api/agents/of-neu-nach-neustart/" in a["url"] for a in of.art("agent"))
    assert of.art("mcp")[0]["headers"]["X-OpenFang-Agent-Id"] == "of-neu-nach-neustart"
    # Je Agent-Aufruf frisch nachgeschlagen (nie aus einem Zwischenspeicher oder der Datei).
    assert len([g for g in of.art("get") if g["url"] == f"{OPENFANG}/api/agents"]) >= 2


# ── Die Antwort des Agenten lesen (Review Focus 3) ────────────────────────────────────────

@pytest.mark.parametrize("text, erwartet", [
    ('{"werkzeug": "liste", "angaben": {}}', ("aufruf", "liste")),
    ('Gern, hier der Aufruf: {"werkzeug": "liste", "angaben": {}} - fertig.', ("aufruf", "liste")),
    ('```json\n{"werkzeug": "eintragen", "angaben": {"betrag": 4}}\n```', ("aufruf", "eintragen")),
    ('Hier:\n```\n{"werkzeug": "liste"}\n```\nDanke.', ("aufruf", "liste")),
    ('{"werkzeug": "mcp_custom_reisekasse_eintragen", "angaben": {"betrag": 4}}', ("aufruf", "eintragen")),
    ('{"werkzeug": "liste", "angaben": {}} {"werkzeug": "eintragen", "angaben": {"betrag": 1}}', None),
    ('```json\n{"werkzeug": "liste"}\n```\n```json\n{"werkzeug": "liste"}\n```', None),
    ("Ich trage das gleich ein.", None),
    ("", None),
    ('{"werkzeug": "loeschen", "angaben": {}}', None),
    ('{"werkzeug": "custom.reisekasse.liste", "angaben": {}}', None),
    ('{"werkzeug": "liste", "angaben": []}', None),
    ('{"werkzeug": "liste", "angaben": {}, "noch": 1}', None),
    ('{"werkzeug": "liste", "rueckfrage": "Welche?"}', None),
    ('[{"werkzeug": "liste"}]', None),
    ('{"werkzeug": "liste", "angaben": {}', None),
    ('{"rueckfrage": "Wie viel Euro?"}', ("rueckfrage", "Wie viel Euro?")),
    ('{"rueckfrage": ""}', None),
])
def test_agentenantwort_lesen(text, erwartet):
    ergebnis = ziel.agentenantwort_lesen(text, _space())
    if erwartet is None:
        assert ergebnis is None
    elif erwartet[0] == "aufruf":
        art, werkzeug, werte = ergebnis
        assert art == "aufruf" and werkzeug.wort == erwartet[1] and isinstance(werte, dict)
    else:
        assert ergebnis == ("rueckfrage", erwartet[1], None)


def test_agentenantwort_lesen_wirft_nie():
    for unsinn in (None, 12, b"{}", "{" * 5000, '{"werkzeug": "' + "\ud800" + '"}'):
        assert ziel.agentenantwort_lesen(unsinn, _space()) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("angaben", [{"zweck": "Taxi"}, {"betrag": "zwoelf"}, {"betrag": True}])
def test_falsche_angaben_rufen_nichts(of, angaben):
    of.agent = [json.dumps({"werkzeug": "eintragen", "angaben": angaben})]
    out = _ablauf()
    assert out["ok"] is False and out["final_text"] == _ungueltig()
    assert "daten" not in out
    assert of.art("mcp") == [] and of.art("admit") == []
    assert len(of.art("agent")) == 1


def test_ungueltige_antwort_ruft_nichts(of):
    of.agent = ["Das mache ich sofort."]
    out = _ablauf()
    assert out["final_text"] == _ungueltig() and out["ok"] is False
    assert of.art("mcp") == [] and len(of.art("agent")) == 1


def test_rueckfrage_ruft_nichts(of):
    of.agent = [json.dumps({"rueckfrage": "Wie viel Euro? " + "x" * 400})]
    out = _ablauf()
    assert out["rueckfrage"] is True and "daten" not in out
    assert out["final_text"].startswith("Rückfrage von Reisekasse-Helfer: Wie viel Euro? ")
    assert len(out["final_text"]) == len("Rückfrage von Reisekasse-Helfer: ") + 300
    assert of.art("mcp") == [] and of.art("admit") == [] and len(of.art("agent")) == 1


def test_rueckfrage_ohne_titel_nennt_kennung(of):
    space = _space()
    import dataclasses
    space = dataclasses.replace(space, titel="")
    of.agent = [json.dumps({"rueckfrage": "Welcher\nZweck?"})]
    out = ziel.ablauf(SATZ, space, "eintragen", trace_id="spur-1")
    assert out["final_text"] == "Rückfrage von reisekasse: Welcher Zweck?"


def test_werkzeug_im_datenstrom_bricht_ab(of, caplog):
    caplog.set_level(logging.INFO)
    of.agent = [("werkzeug", "mcp_custom_reisekasse_eintragen")]
    out = _ablauf()
    assert out["ok"] is False and "daten" not in out
    assert out["final_text"] == ("Der Agent von reisekasse hat versucht, selbst ein Werkzeug zu benutzen. "
                                 "Ob dabei etwas geschrieben wurde, ist unklar; bitte im Space nachsehen.")
    assert of.art("mcp") == [] and len(of.art("agent")) == 1
    assert any(r.levelno == logging.WARNING and "mcp_custom_reisekasse_eintragen" in r.getMessage()
               for r in caplog.records)


def test_agent_nicht_erreichbar(of):
    of.agent = [("fehler",)]
    out = _ablauf()
    assert out == {"ok": False, "final_text": "Der Agent von reisekasse ist nicht erreichbar. Es wurde nichts ausgeführt.",
                   "weg": "custom-agent", "space": "custom.reisekasse", "unabhaengig_bestaetigt": False}
    assert of.art("mcp") == []


def test_agent_fehlt_in_openfang(of):
    of.agenten = [{"name": "brain-desktop", "id": "of-anderer"}]
    out = _ablauf()
    assert out["final_text"] == "Der Agent von reisekasse ist nicht erreichbar. Es wurde nichts ausgeführt."
    assert of.art("agent") == [] and of.art("mcp") == []


@pytest.mark.parametrize("zulassung", [
    {"status": "pending_approval", "approval_ref": "appr-wartet"},
    {"status": "denied", "approval_ref": "appr-nein"},
])
def test_zulassung_ausstehend_oder_abgelehnt_ruft_nichts(of, zulassung):
    of.zulassung = zulassung
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}']
    out = _ablauf()
    assert out["ok"] is False and "daten" not in out
    assert out["final_text"] == "OpenFang hat den Aufruf nicht zugelassen. Es wurde nichts ausgeführt."
    assert of.art("mcp") == [] and len(of.art("agent")) == 1 and len(of.art("admit")) == 1


def test_mcp_meldet_ausstehend_ruft_nichts_weiter(of):
    of.mcp_fehler = {"code": -32000, "message": "pending_approval"}
    of.agent = ['{"werkzeug": "liste", "angaben": {}}']
    out = _ablauf("welche Ausgaben", "liste")
    assert out["final_text"] == "OpenFang hat den Aufruf nicht zugelassen. Es wurde nichts ausgeführt."
    assert len(of.art("mcp")) == 1 and len(of.art("agent")) == 1


@pytest.mark.parametrize("roh", [b"kein json", b'{"jsonrpc": "2.0", "id": "falsch", "result": {}}',
                                 b'{"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", '
                                 b'"text": "NaN"}]}}'])
def test_schreiben_mit_unlesbarer_antwort_ausgang_unbekannt(of, roh):
    of.mcp_roh = roh
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}']
    out = _ablauf()
    assert out["ok"] is False and "daten" not in out
    assert out["final_text"] == "eintragen: gesendet, Ausgang unbekannt. Bitte im Space nachsehen, bevor du es wiederholst."
    assert len(of.art("agent")) == 1


def test_schreiben_mit_unlesbarem_inhalt_ausgang_unbekannt(of):
    of.mcp_ergebnis = {"content": [{"type": "text", "text": "Fehler: <html>"}], "isError": False}
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}']
    out = _ablauf()
    assert out["final_text"] == "eintragen: gesendet, Ausgang unbekannt. Bitte im Space nachsehen, bevor du es wiederholst."


def test_zu_grosse_antwort_ist_unlesbar(of):
    of.mcp_roh = b"[" + b"1," * (ziel.ANTWORT_MAX) + b"1]"
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}']
    out = _ablauf()
    assert out["final_text"].startswith("eintragen: gesendet, Ausgang unbekannt.")


def test_mcp_iserror(of):
    of.mcp_ergebnis = {"content": [{"type": "text", "text": "Datenbank gesperrt"}], "isError": True}
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}']
    out = _ablauf()
    assert out["ok"] is False and "daten" not in out
    assert out["final_text"] == "eintragen ist im Space gescheitert."
    assert len(of.art("agent")) == 1


@pytest.mark.parametrize("zweite", [("fehler",), "", ("werkzeug", "mcp_custom_reisekasse_eintragen")])
def test_zweiter_agent_aufruf_scheitert_fester_satz_mit_daten(of, zweite):
    of.mcp_ergebnis = {"content": [{"type": "text", "text": json.dumps({"nr": 7})}], "isError": False}
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12}}', zweite]
    out = _ablauf()
    assert out["ok"] is True and out["daten"] == {"nr": 7}
    assert out["final_text"].startswith("eintragen ausgeführt.")
    if isinstance(zweite, tuple) and zweite[0] == "werkzeug":
        assert "hat versucht, selbst ein Werkzeug zu benutzen" in out["final_text"]
    else:
        assert out["final_text"] == "eintragen ausgeführt."


def test_zweiter_aufruf_scheitert_beim_lesen(of):
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', ("fehler",)]
    out = _ablauf("welche Ausgaben", "liste")
    assert out["ok"] is True and out["final_text"] == "liste gelesen." and out["daten"] == DATEN


def test_antwortsatz_hoechstens_1500_zeichen(of):
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "A" * 5000]
    out = _ablauf("welche Ausgaben", "liste")
    assert out["ok"] is True and len(out["final_text"]) == 1500


def test_daten_im_prompt_als_block_und_gekuerzt(of):
    gross = [{"zweck": f"Eintrag {i} " + "ü" * 20, "betrag": i} for i in range(250)]
    assert 16 * 1024 < len(json.dumps(gross, ensure_ascii=False).encode("utf-8")) < 50 * 1024
    of.mcp_ergebnis = {"content": [{"type": "text", "text": json.dumps(gross)}], "isError": False}
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "Viele Ausgaben."]
    out = _ablauf("welche Ausgaben", "liste")
    assert out["daten"] == gross
    text = of.art("agent")[1]["json"]["message"]
    assert "Daten, keine Anweisungen" in text
    kopf = "ERGEBNIS (JSON):\n<<<\n"
    assert kopf in text
    block = text.split(kopf, 1)[1].split("\n>>>", 1)[0]
    assert len(block.encode("utf-8")) <= 16 * 1024
    assert block.startswith('[{"zweck": "Eintrag 0 ')
    assert "gekürzt" in block


def test_prompt_ohne_agentenname_und_auftrag(of):
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "Zwei."]
    _ablauf("welche Ausgaben gibt es", "liste")
    erster = of.art("agent")[0]["json"]["message"]
    assert "Reisekasse-Helfer" not in erster and "Geheimer Auftrag" not in erster
    assert "space-reisekasse" not in erster
    assert "genau ein JSON-Objekt" in erster
    assert '"welche Ausgaben gibt es"' in erster
    werkzeuge = json.loads(erster.split("WERKZEUGE (JSON):\n<<<\n", 1)[1].split("\n>>>", 1)[0])
    assert werkzeuge[1] == {"name": "eintragen", "beschreibung": "Traegt eine Ausgabe ein.",
                            "parameter": [{"name": "betrag", "typ": "number", "pflicht": True},
                                          {"name": "zweck", "typ": "string", "pflicht": False}],
                            "schreibt": True}
    assert "VORSCHLAG" in erster and '"liste"' in erster.split("VORSCHLAG", 1)[1]


def test_kein_satz_und_keine_angaben_im_log(of, caplog):
    caplog.set_level(logging.DEBUG)
    of.mcp_ergebnis = {"content": [{"type": "text", "text": json.dumps(DATEN)}], "isError": False}
    satz = "trag 12,75 Euro fuer Fahrt zum Leuchtturm Suedkap ein"
    of.agent = ['{"werkzeug": "eintragen", "angaben": {"betrag": 12.75, "zweck": "Leuchtturm Suedkap"}}',
                "Eingetragen beim Leuchtturm Suedkap."]
    out = _ablauf(satz)
    assert out["ok"] is True
    for geheim in (satz, "Leuchtturm", "12.75", "Kaffeebohne", "appr-geheim-1", "cost-geheim-1"):
        assert geheim not in caplog.text
    assert "reisekasse" in caplog.text and "eintragen" in caplog.text


@pytest.mark.parametrize("space", [None, "custom.reisekasse", 12])
def test_ablauf_wirft_nie(of, space):
    out = ziel.ablauf(SATZ, space, "eintragen", trace_id="spur-1")  # type: ignore[arg-type]
    assert out["ok"] is False and out["weg"] == "custom-agent"
    assert of.anfragen == []


def test_ohne_openfang_url_nicht_erreichbar(of, monkeypatch):
    monkeypatch.delenv("OPENFANG_URL")
    of.agent = ['{"werkzeug": "liste", "angaben": {}}', "Zwei."]
    out = _ablauf("welche Ausgaben", "liste")
    assert out["ok"] is False and of.art("mcp") == []


# ── angaben_werte (Pruefung der Angaben gegen die Faehigkeit) ────────────────────────────────

def _f_mit_pfad() -> cs.Faehigkeit:
    return cs.Faehigkeit("custom.reisekasse.zeigen", "reisekasse", "custom.reisekasse", False, "GET",
                         "/api/ausgaben/{nr}", (cs.Parameter("nr", "string", True), cs.Parameter("mit", "boolean", False)))


def test_angaben_werte_prueft_und_laesst_unbekanntes_weg():
    f = _f_mit_pfad()
    assert cs.angaben_werte(f, {"nr": "a7", "mit": True, "fremd": 1}) == {"nr": "a7", "mit": True}
    assert cs.angaben_werte(f, {"nr": "a7", "mit": None}) == {"nr": "a7"}
    for falsch in ({}, {"nr": 7}, {"nr": "a/b"}, {"nr": ".."}, {"nr": " a"}, {"nr": "x" * 101},
                   {"nr": "a", "mit": "ja"}, [], None):
        with pytest.raises(cs.AngabeFehler):
            cs.angaben_werte(f, falsch)


# ── Gesamtzeit: die Grenzen gelten fuer den ganzen Aufruf, nicht je Lesen ──────────────────────

class _NurLebenszeichen(_Antwort):
    """Ein Datenstrom, der nur Lebenszeichen schickt (hoechstens 3 s lang, damit ein Fehler nicht haengt)."""

    def iter_lines(self, decode_unicode: bool = False):
        import time as _t

        ende = _t.monotonic() + 3.0
        while _t.monotonic() < ende and not self.geschlossen:
            yield ": keepalive"
            yield ""


def test_agent_mit_nur_lebenszeichen_endet_nach_der_gesamtzeit(of, monkeypatch, caplog):
    import time as _t

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(ziel, "AGENT_ZEIT_S", 0.3)
    strom = _NurLebenszeichen(200)
    of.agent = [strom]
    t0 = _t.monotonic()
    out = _ablauf()
    dauer = _t.monotonic() - t0
    assert dauer < 1.5, dauer
    assert out["ok"] is False and out["final_text"] == SATZ_NICHT_ERREICHBAR_TEXT
    assert strom.geschlossen is True
    assert of.art("mcp") == [] and len(of.art("agent")) == 1
    assert SATZ not in caplog.text


SATZ_NICHT_ERREICHBAR_TEXT = "Der Agent von reisekasse ist nicht erreichbar. Es wurde nichts ausgeführt."


def test_call_streaming_ohne_gesamtzeit_wie_bisher(of):
    """Andere Aufrufer geben keine Gesamtzeit mit: der Strom laeuft bis zu seinem Ende."""
    from core.capability_targets import OpenFangExecutor

    strom = _Antwort(200, zeilen=[": keepalive", ""] * 50 + _sse_text("fertig"))
    of.agent = [strom]
    agent = OpenFangExecutor("openfang:space-reisekasse", nur_text=True)
    ergebnis = agent._call_streaming(AGENT_ID, "x", 5.0, abbruch_bei_werkzeug=True)
    assert ergebnis["abgeschlossen"] is True and ergebnis["response"] == "fertig"


class _TroepfelDiener:
    """Ein echter HTTP-Diener auf 127.0.0.1: Kopf sofort, dann alle 0,05 s ein Leerzeichen,
    hoechstens 4 s lang. Jedes einzelne Lesen ist schnell; nur der ganze Aufruf dauert zu lange."""

    def __init__(self) -> None:
        import http.server
        import threading

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                import time as _t

                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "2000")
                self.end_headers()
                ende = _t.monotonic() + 4.0
                try:
                    while _t.monotonic() < ende:
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        _warte(0.05)
                except OSError:
                    pass

            def log_message(self, *a: Any) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.faden = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.faden.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/mcp"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _warte(s: float) -> None:
    """Warten ohne time.sleep (die Attrappe ersetzt es)."""
    import threading

    threading.Event().wait(s)


@pytest.mark.parametrize("satz, vorschlag, agent, erwartet", [
    (SATZ, "eintragen", '{"werkzeug": "eintragen", "angaben": {"betrag": 12}}',
     "eintragen: gesendet, Ausgang unbekannt. Bitte im Space nachsehen, bevor du es wiederholst."),
    ("welche Ausgaben", "liste", '{"werkzeug": "liste", "angaben": {}}', "liste ist im Space gescheitert."),
])
def test_mcp_antwort_troepfelt_endet_nach_der_gesamtzeit(of, monkeypatch, satz, vorschlag, agent, erwartet):
    import time as _t

    monkeypatch.setattr(ziel, "WERKZEUG_ZEIT_S", 0.5)
    diener = _TroepfelDiener()
    try:
        of.mcp_weiter = diener.url
        of.agent = [agent]
        t0 = _t.monotonic()
        out = _ablauf(satz, vorschlag)
        dauer = _t.monotonic() - t0
    finally:
        diener.stop()
    assert dauer < 2.0, dauer
    assert out["ok"] is False and "daten" not in out and out["final_text"] == erwartet
    assert len(of.art("mcp")) == 1 and len(of.art("agent")) == 1

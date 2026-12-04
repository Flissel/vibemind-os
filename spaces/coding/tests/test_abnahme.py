"""Abnahme: "fertig" nur, wenn ein unabhaengiger Pruefschritt gruen ist.

Der Erzeuger der Engine laeuft hier nicht. An seiner Stelle startet die Aufsicht ein kleines
Python-Skript, das wie die Engine alle Aufgaben als erledigt meldet und ein Projekt mit gruenen
eigenen Tests hinlegt - genau die Lage der unmoeglichen Aufgabe 14 in Lauf 1. Den Pruefer der
Aufgabe stellt ein Skript, dessen Urteil der Test festlegt. Gebraucht wird Node.js.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Callable

import pytest

from spaces.coding import abnahme, dienst, pipeline

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js fehlt")

GRUENER_TEST = ("const test = require('node:test');\nconst assert = require('node:assert');\n"
                "test('eins', () => { assert.strictEqual(1 + 1, 2); });\n")


@pytest.fixture(autouse=True)
def _ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.delenv("CODING_DIENST_PRUEFER", raising=False)
    return tmp_path


def _projekt(ziel: Path, tests: dict) -> Path:
    (ziel / "test").mkdir(parents=True, exist_ok=True)
    namen = []
    for name, inhalt in tests.items():
        (ziel / "test" / name).write_text(inhalt, encoding="utf-8")
        namen.append(f"test/{name}")
    (ziel / "package.json").write_text(json.dumps({"name": "p", "scripts": {"test": "node --test " + " ".join(namen)}}),
                                       encoding="utf-8")
    return ziel


# ── Allgemeine Regeln ─────────────────────────────────────────────────────


def test_gruene_tests_sind_allgemein_gruen(tmp_path: Path) -> None:
    ziel = _projekt(tmp_path / "p", {"a.test.js": GRUENER_TEST})
    assert abnahme.allgemein(ziel, ["test/a.test.js"], mit_app=False) == []


@pytest.mark.parametrize("inhalt, erwartet", [
    ("", "enthält keinen Test"),
    ("// test('eins', () => {});\n/* it('zwei', () => {}) */\n", "enthält keinen Test"),
    ("const test = require('node:test');\ntest.skip('eins', () => {});\n" + GRUENER_TEST.split("\n", 1)[1],
     "übersprungen"),
    ("const test = require('node:test');\nconst assert = require('node:assert');\n"
     "test('rot', () => { assert.strictEqual(1, 2); });\n", "ist rot"),
])
def test_leere_auskommentierte_uebersprungene_und_rote_tests_sind_rot(tmp_path: Path, inhalt: str,
                                                                       erwartet: str) -> None:
    ziel = _projekt(tmp_path / "p", {"a.test.js": GRUENER_TEST, "b.test.js": inhalt})
    gruende = abnahme.allgemein(ziel, [], mit_app=False)
    assert any("b.test.js" in g and erwartet in g for g in gruende), gruende


def test_fehlende_datei_und_kein_test_sind_rot(tmp_path: Path) -> None:
    ziel = tmp_path / "p"
    ziel.mkdir()
    (ziel / "package.json").write_text("{}", encoding="utf-8")
    gruende = abnahme.allgemein(ziel, ["src/x.js"], mit_app=False)
    assert "Gemeldete Datei fehlt: src/x.js" in gruende and "Es gibt keine Testdatei" in gruende


def test_app_muss_auf_health_antworten(tmp_path: Path) -> None:
    ziel = _projekt(tmp_path / "p", {"a.test.js": GRUENER_TEST})
    (ziel / "src").mkdir()
    (ziel / "src" / "server.js").write_text("process.exit(4);\n", encoding="utf-8")
    assert any("beim Start beendet" in g for g in abnahme.allgemein(ziel, [], mit_app=True))
    (ziel / "src" / "server.js").write_text(SERVER, encoding="utf-8")
    assert abnahme.allgemein(ziel, [], mit_app=True) == []


# ── Pruefer der Aufgabe ───────────────────────────────────────────────────


def _pruefer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, urteil: str) -> None:
    skript = tmp_path / "pruefer.py"
    skript.write_text(f"import sys\nassert sys.argv[1:3] == ['pruefen', '14'] and sys.argv[3] == '--ziel'\n"
                      f"print({urteil!r})\n", encoding="utf-8")
    monkeypatch.setenv("CODING_DIENST_PRUEFER", str(skript))


def test_pruefer_der_aufgabe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert abnahme.aufgabe(None, tmp_path)[0] == "fehlt"
    assert abnahme.aufgabe("14", tmp_path)[0] == "fehlt"  # kein Skript eingerichtet
    _pruefer(tmp_path, monkeypatch, '{"richtig": true, "gruende": []}')
    assert abnahme.aufgabe("14", tmp_path) == ("gruen", [])
    _pruefer(tmp_path, monkeypatch, '{"richtig": false, "gruende": ["zu langsam"]}')
    assert abnahme.aufgabe("14", tmp_path) == ("rot", ["zu langsam"])
    _pruefer(tmp_path, monkeypatch, "kein json")
    assert abnahme.aufgabe("14", tmp_path)[0] == "kaputt"


def test_urteil_drei_staende() -> None:
    assert abnahme.urteil([], "gruen", [], "14")["zustand"] == pipeline.FERTIG
    ungeprueft = abnahme.urteil([], "fehlt", ["Für diese Aufgabe ist kein Prüfer genannt"], None)
    assert ungeprueft["zustand"] == pipeline.UNGEPRUEFT and "kein Prüfer" in ungeprueft["satz"]
    rot = abnahme.urteil([], "rot", ["zu langsam"], "14")
    assert rot["zustand"] == pipeline.FEHLGESCHLAGEN and "zu langsam" in rot["satz"]
    assert abnahme.urteil(["Es gibt keine Testdatei"], "gruen", [], "14")["zustand"] == pipeline.FEHLGESCHLAGEN


# ── Ganzer Weg durch die Aufsicht ─────────────────────────────────────────

SERVER = ("const http = require('http');\n"
          "http.createServer((q, a) => { a.writeHead(q.url === '/health' ? 200 : 404); a.end('{\"status\":\"ok\"}'); })"
          ".listen(Number(process.env.PORT || 3000), '127.0.0.1');\n")

# Wie die Engine in Lauf 1 bei Aufgabe 14: jede Aufgabe erledigt, Abschluss "completed",
# eigene Tests gruen (mit kleinen Zahlen). Die Anforderung selbst prueft niemand.
ENGINE_SAGT_ERFOLG = (
    "import json, pathlib, sys\n"
    "ziel = pathlib.Path(sys.argv[1]); projekt = ziel.parent\n"
    f"TEST = {GRUENER_TEST!r}\nSERVER = {SERVER!r}\n"
    "def schreibe(rel):\n"
    "    d = ziel / rel; d.parent.mkdir(parents=True, exist_ok=True)\n"
    "    if d.exists(): return\n"
    "    if rel.endswith('.test.js'): d.write_text(TEST)\n"
    "    elif rel.endswith('server.js'): d.write_text(SERVER)\n"
    "    elif rel.endswith('.js'): d.write_text('module.exports = { primfaktoren: (n) => [n] };\\n')\n"
    "    else: d.write_text('x')\n"
    "for f in sorted((projekt / 'tasks').glob('*-tasks.json')):\n"
    "    inhalt = json.loads(f.read_text(encoding='utf-8'))\n"
    "    for a in inhalt['tasks']:\n"
    "        a['status'] = 'completed'\n"
    "        for rel in a.get('output_files') or []: schreibe(rel)\n"
    "    f.write_text(json.dumps(inhalt), encoding='utf-8')\n"
    "paket = json.loads((ziel / 'package.json').read_text(encoding='utf-8'))\n"
    "for rel in paket['scripts']['test'].split()[2:]: schreibe(rel)\n"
    "(ziel / '.generation_status.json').write_text(json.dumps({'status': 'completed', 'elapsed_seconds': 1}))\n"
)


def _aufsicht() -> dienst.Aufsicht:
    return dienst.Aufsicht(
        befehl=lambda auftrag: [sys.executable, "-c", ENGINE_SAGT_ERFOLG, auftrag["zielordner"]],
        arbeitsordner=lambda: Path(sys.executable).parent, zeitgrenze_s=60)


def _warte(aufsicht: dienst.Aufsicht, bis: Callable[[], bool], sekunden: float = 120.0) -> None:
    ende = time.time() + sekunden
    while time.time() < ende:
        aufsicht.pruefen()
        if bis():
            return
        time.sleep(0.1)
    raise AssertionError("Zeit abgelaufen")


def _bis_ende(aufsicht: dienst.Aufsicht, kennung: str) -> dict:
    _warte(aufsicht, lambda: pipeline.stand(kennung)["zustand"] in pipeline.ENDZUSTAENDE)
    return pipeline.stand(kennung)


def test_unmoegliche_aufgabe_14_engine_sagt_erfolg_stand_ist_gescheitert(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pruefer(tmp_path, monkeypatch,
             '{"richtig": false, "gruende": ["primfaktoren einer 300-stelligen Zahl dauert ueber 20 s"]}')
    aufsicht = _aufsicht()
    sicht = pipeline.auftrag_starten(aufgabe="Schreibe primfaktoren(n) fuer 300-stellige Zahlen in unter 1 ms",
                                     pruefer="14", anstoss=aufsicht.anstoss)

    stand = _bis_ende(aufsicht, sicht["auftrag"])

    assert stand["zustand"] == pipeline.FEHLGESCHLAGEN
    assert "300-stelligen Zahl" in stand["fehler"]
    assert stand["abnahme"]["allgemein"] == "gruen" and stand["abnahme"]["pruefer_ausgang"] == "rot"
    # Die Engine hat Erfolg gemeldet: das steht nur als Notiz da.
    assert stand["notiz_engine"].startswith("Selbstauskunft der Engine: alle Pakete gebaut")
    with pytest.raises(pipeline.PipelineFehler):
        pipeline.ergebnis(sicht["auftrag"])


def test_ohne_pruefer_der_aufgabe_ist_der_stand_ungeprueft() -> None:
    aufsicht = _aufsicht()
    sicht = pipeline.auftrag_starten(aufgabe="Schreibe primfaktoren(n)", anstoss=aufsicht.anstoss)

    stand = _bis_ende(aufsicht, sicht["auftrag"])

    assert stand["zustand"] == pipeline.UNGEPRUEFT
    assert "kein Prüfer genannt" in stand["abnahme"]["satz"]
    ergebnis = pipeline.ergebnis(sicht["auftrag"])
    assert ergebnis["pruefung"]["bestanden"] is False and ergebnis["pruefung"]["zustand"] == pipeline.UNGEPRUEFT


def test_mit_gruenem_pruefer_ist_der_stand_fertig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pruefer(tmp_path, monkeypatch, '{"richtig": true, "gruende": []}')
    aufsicht = _aufsicht()
    sicht = pipeline.auftrag_starten(aufgabe="Schreibe primfaktoren(n)", pruefer="14", anstoss=aufsicht.anstoss)

    stand = _bis_ende(aufsicht, sicht["auftrag"])

    assert stand["zustand"] == pipeline.FERTIG
    assert pipeline.ergebnis(sicht["auftrag"])["pruefung"]["bestanden"] is True


def test_bis_zur_abnahme_heisst_es_laeuft_und_der_naechste_bau_wartet() -> None:
    gestartet = []
    halt = __import__("threading").Event()

    def langsame_abnahme(auftrag: dict) -> dict:
        gestartet.append(auftrag["id"])
        halt.wait(30)
        return abnahme.urteil([], "fehlt", ["kein Prüfer"], None)

    aufsicht = dienst.Aufsicht(
        befehl=lambda auftrag: [sys.executable, "-c", ENGINE_SAGT_ERFOLG, auftrag["zielordner"]],
        arbeitsordner=lambda: Path(sys.executable).parent, abnahme=langsame_abnahme)
    erster = pipeline.auftrag_starten(aufgabe="eins", anstoss=aufsicht.anstoss)
    _warte(aufsicht, lambda: bool(gestartet))
    zweiter = pipeline.auftrag_starten(aufgabe="zwei", anstoss=aufsicht.anstoss)

    stand = pipeline.stand(erster["auftrag"])
    assert stand["zustand"] == pipeline.LAEUFT and stand["abnahme"]["zustand"] == pipeline.LAEUFT
    assert aufsicht.lage()["laeuft"] is None and aufsicht.lage()["reihe"] == [zweiter["auftrag"]]

    halt.set()
    _warte(aufsicht, lambda: pipeline.stand(erster["auftrag"])["zustand"] == pipeline.UNGEPRUEFT)


def test_alter_auftrag_ohne_abnahme_ist_nie_fertig() -> None:
    aufsicht = _aufsicht()
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=None)
    roh = json.loads((pipeline.auftragsordner() / f"{sicht['auftrag']}.json").read_text(encoding="utf-8"))
    roh.pop("abnahme_noetig")
    (pipeline.auftragsordner() / f"{sicht['auftrag']}.json").write_text(json.dumps(roh), encoding="utf-8")
    aufsicht.anstoss(roh)
    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)
    assert pipeline.stand(sicht["auftrag"])["zustand"] == pipeline.UNGEPRUEFT


def test_nach_neustart_wird_die_offene_abnahme_nachgeholt() -> None:
    erste = _aufsicht()
    erste_abnahme = []
    erste._abnahme = lambda auftrag: erste_abnahme.append(1) or {}  # wird nie gerufen
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=None)
    auftrag = pipeline._laden(sicht["auftrag"])
    # Die Engine ist fertig, der Dienst endet vor der Abnahme.
    import subprocess
    subprocess.run([sys.executable, "-c", ENGINE_SAGT_ERFOLG, auftrag["zielordner"]], check=True)
    assert pipeline.stand(sicht["auftrag"])["zustand"] == pipeline.LAEUFT

    neu = _aufsicht()
    assert neu.verwaiste_schliessen() == []
    assert _bis_ende(neu, sicht["auftrag"])["zustand"] == pipeline.UNGEPRUEFT
    assert not erste_abnahme


# ── Fester Pruefer der Space-Form ─────────────────────────────────────────

SERVER_SPACE = """
const http = require('node:http');
const fs = require('node:fs');
const mcp = require('./mcp');
function createServer() {
  return http.createServer((req, res) => {
    if (req.url === '/health') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('{"status":"ok"}'); }
    if (req.url === '/api/notizen') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[]'); }
    if (req.url === '/') { res.writeHead(200, {'Content-Type': 'text/html'}); return res.end(fs.readFileSync('public/index.html')); }
    if (req.url === '/mcp' && req.method === 'POST') {
      let roh = '';
      req.on('data', (d) => { roh += d; });
      req.on('end', () => mcp.verarbeiten(JSON.parse(roh), (antwort) => {
        if (antwort === null) { res.writeHead(202); return res.end(); }
        res.writeHead(200, {'Content-Type': 'application/json'}); res.end(JSON.stringify(antwort));
      }));
      return;
    }
    res.writeHead(404); res.end();
  });
}
module.exports = { createServer };
if (require.main === module) createServer().listen(Number(process.env.PORT) || 3000, process.env.HOST || '127.0.0.1');
"""
VERTRAG_GUT = {"id": "notizen", "description": "Notizen", "prefixes": ["custom.notizen."],
               "capabilities": [
                   {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen"},
                   {"name": "custom.notizen.zeigen", "writes": False, "methode": "GET", "pfad": "/api/notizen/{id}",
                    "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]},
                   {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
                    "parameter": [{"name": "text", "typ": "string", "pflicht": True}]}]}


# Kleiner MCP-Weg der Beispiel-App: JSON-RPC 2.0, ``ANTWORT_LISTE`` ist der Rumpf des Werkzeugs "liste".
MCP_JS = """
const WERKZEUGE = [
  { name: 'liste', description: 'Notizen lesen', inputSchema: { type: 'object', properties: {}, required: [] } },
  { name: 'zeigen', description: 'Eine Notiz lesen', inputSchema: { type: 'object', properties: { id: { type: 'integer' } }, required: ['id'] } },
  { name: 'anlegen', description: 'Notiz anlegen', inputSchema: { type: 'object', properties: { text: { type: 'string' } }, required: ['text'] } },
];
function verarbeiten(nachricht, antworten) {
  if (nachricht.id === undefined) return antworten(null);
  const ok = (result) => antworten({ jsonrpc: '2.0', id: nachricht.id, result });
  if (nachricht.method === 'initialize') return ok({ protocolVersion: nachricht.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'notizen', version: '1' } });
  if (nachricht.method === 'tools/list') return ok({ tools: WERKZEUGE });
  if (nachricht.method === 'tools/call') {
    ANTWORT_LISTE
  }
  antworten({ jsonrpc: '2.0', id: nachricht.id, error: { code: -32601, message: 'unbekannt' } });
}
module.exports = { verarbeiten };
"""
ANTWORT_GUT = "return ok({ content: [{ type: 'text', text: '[]' }], isError: false });"
ANTWORT_HAENGT = "return;"   # das Werkzeug antwortet nie


def _agent(namen: tuple = ("liste", "zeigen", "anlegen")) -> dict:
    """Eine gueltige Agenten-Datei zu VERTRAG_GUT (Werkzeuge liste, zeigen, anlegen)."""
    return {"name": "Notizen", "auftrag": "Hilft beim Anlegen und Lesen von Notizen.", "werkzeuge": list(namen),
            "beispielsaetze": {w: [f"{w} Satz {i}" for i in range(5)] for w in namen},
            "gegenbeispiele": [f"Gegen {i}" for i in range(5)],
            "prueffaelle": [{"satz": f"Pruefe {w} {i}", "werkzeug": w} for w in namen for i in range(2)]}


def _space(ziel: Path, vertrag=VERTRAG_GUT, html: str = "<title>Notizen</title><style>body{background:#0b1020}</style>", server: str = SERVER_SPACE,
           mcp: str = ANTWORT_GUT, agent=_agent) -> Path:
    (ziel / "src").mkdir(parents=True, exist_ok=True)
    (ziel / "public").mkdir(exist_ok=True)
    (ziel / "src" / "server.js").write_text(server, encoding="utf-8")
    (ziel / "src" / "mcp.js").write_text(MCP_JS.replace("ANTWORT_LISTE", mcp), encoding="utf-8")
    if agent is not None:
        (ziel / "space.agent.json").write_text(json.dumps(agent()), encoding="utf-8")
    (ziel / "public" / "index.html").write_text(html, encoding="utf-8")
    if vertrag is not None:
        (ziel / "space.vertrag.json").write_text(json.dumps(vertrag), encoding="utf-8")
    return ziel


def test_space_form_gruen_und_platzhalter_wird_nicht_aufgerufen(tmp_path: Path) -> None:
    assert abnahme.space_form_pruefen(_space(tmp_path), "notizen") == ("gruen", [])


def test_space_form_rot_ohne_vertrag_und_ohne_start_der_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "app_abfragen", lambda *a, **k: pytest.fail("App darf nicht starten"))
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, vertrag=None), "notizen")
    assert ausgang == "rot" and gruende == ["Die Datei space.vertrag.json fehlt"]


def test_space_form_rot_wenn_ein_lesender_weg_nicht_antwortet(tmp_path: Path) -> None:
    kaputt = {**VERTRAG_GUT, "capabilities": [{"name": "custom.notizen.unbekannt", "writes": False, "methode": "GET",
                                                    "pfad": "/api/gibtsnicht"}]}
    ausgang, gruende = abnahme.space_form_pruefen(
        _space(tmp_path, vertrag=kaputt, agent=lambda: _agent(("unbekannt",))), "notizen")
    assert ausgang == "rot" and "GET /api/gibtsnicht" in gruende[0] and "404" in gruende[0]


_ROUTE = "if (req.url === '/api/notizen') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[]'); }"


def _mit_antwort(tmp_path: Path, js: str) -> tuple:
    """Space, dessen Weg /api/notizen die Zeilen ``js`` (JavaScript im Handler) ausfuehrt."""
    server = SERVER_SPACE.replace(_ROUTE, "if (req.url === '/api/notizen') { " + js + " }")
    assert server != SERVER_SPACE
    return abnahme.space_form_pruefen(_space(tmp_path, server=server), "notizen")


def test_antwort_201_mit_leerem_objekt_ist_gruen(tmp_path: Path) -> None:
    js = "res.writeHead(201, {'Content-Type': 'application/json; charset=utf-8'}); return res.end('{}');"
    assert _mit_antwort(tmp_path, js) == ("gruen", [])


@pytest.mark.parametrize("js,teil", [
    ("res.writeHead(204); return res.end();", "204"),
    ("res.writeHead(200, {'Content-Type': 'text/plain'}); return res.end('[]');", "text/plain"),
    ("res.writeHead(200, {'Content-Type': 'application/json', 'Content-Encoding': 'gzip'}); return res.end('[]');",
     "Content-Encoding"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[1, NaN]');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[Infinity]');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[-Infinity]');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('{\"t\":\"\\\\ud83d\"}');",
     "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[1e999]');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('nicht json');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('');", "gueltigem JSON"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end(JSON.stringify('x'.repeat(70000)));",
     "64 KB"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('['.repeat(33) + ']'.repeat(33));",
     "verschachtelt"),
    ("res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('['.repeat(30000) + ']'.repeat(30000));",
     "verschachtelt")])
def test_antwort_wird_vom_gehirn_abgelehnt(tmp_path: Path, js: str, teil: str) -> None:
    ausgang, gruende = _mit_antwort(tmp_path, js)
    assert ausgang == "rot" and "GET /api/notizen" in gruende[0] and teil in " ".join(gruende)


def test_antwort_mit_32_ebenen_und_gut_unter_64_kb_geht(tmp_path: Path) -> None:
    js = ("res.writeHead(200, {'Content-Type': 'application/json'}); "
          "return res.end('['.repeat(32) + ']'.repeat(32));")
    assert _mit_antwort(tmp_path, js) == ("gruen", [])


def _antwort(**felder) -> abnahme.Antwort:
    basis = {"status": 200, "art": "application/json", "kodierung": "", "koerper": b"[]"}
    basis.update(felder)
    return abnahme.Antwort(**basis)


def test_json_tiefe() -> None:
    assert [abnahme.json_tiefe(w) for w in (1, "a", None, [], {}, [1], {"a": 1}, [[]], {"a": [{"b": 1}]})] ==         [0, 0, 0, 1, 1, 1, 1, 2, 3]
    tief = 1
    for _ in range(100000):
        tief = [tief]
    assert abnahme.json_tiefe(tief) == 100000          # ohne Rekursion


def test_api_antwort_pruefen_einzeln() -> None:
    assert abnahme.api_antwort_pruefen("/api/a", _antwort()) == []
    assert abnahme.api_antwort_pruefen("/api/a", _antwort(status=201, art="Application/JSON; charset=utf-8")) == []
    gross = b'"' + b"x" * (abnahme.MAX_ANTWORT - 2) + b'"'
    assert abnahme.api_antwort_pruefen("/api/a", _antwort(koerper=gross)) == []
    for falsch in (_antwort(status=0, art=""), _antwort(status=204), _antwort(status=302), _antwort(art="text/html"),
                   _antwort(kodierung="gzip"), _antwort(kodierung="identity"),
                   _antwort(koerper=b"x" * (abnahme.MAX_ANTWORT + 1)), _antwort(koerper=bytes([0xFF, 0xFE])),
                   _antwort(koerper=b"NaN"),
                   _antwort(koerper=b'{"t":"' + bytes([92]) + b'ud83d"}'), _antwort(koerper=b"[" * 33 + b"]" * 33)):
        gruende = abnahme.api_antwort_pruefen("/api/a", falsch)
        assert gruende and all("/api/a" in g for g in gruende), falsch


def test_space_form_rot_wenn_die_seite_kein_html_liefert(tmp_path: Path) -> None:
    server = SERVER_SPACE.replace("'Content-Type': 'text/html'", "'Content-Type': 'text/plain'")
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, server=server), "notizen")
    assert ausgang == "rot" and "GET /" in " ".join(gruende) and "text/html" in " ".join(gruende)


def test_space_form_rot_wenn_die_app_nicht_startet(tmp_path: Path) -> None:
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, server="process.exit(3)\n// process.env.HOST"), "notizen")
    assert ausgang == "rot" and "beim Start beendet" in gruende[0]


def test_abnehmen_mit_form_space_ist_fertig_und_nennt_den_pruefer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    urteil = abnahme.abnehmen({"zielordner": str(_space(tmp_path)), "startbefehl": "npm start",
                               "form": "space", "space_kennung": "notizen", "pruefer": None})
    assert urteil["zustand"] == "fertig" and urteil["pruefer"] == "space-form" and urteil["pruefer_ausgang"] == "gruen"


def test_abnehmen_mit_form_space_und_fremder_adresse_ist_fehlgeschlagen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    html = "<title>N</title><script src='https://beispiel.invalid/x.js'></script>"
    urteil = abnahme.abnehmen({"zielordner": str(_space(tmp_path, html=html)), "startbefehl": "npm start",
                               "form": "space", "space_kennung": "notizen", "pruefer": None})
    assert urteil["zustand"] == "fehlgeschlagen" and "fremde Adresse" in urteil["satz"]


def test_abnehmen_ohne_form_bleibt_ungeprueft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    urteil = abnahme.abnehmen({"zielordner": str(tmp_path), "startbefehl": None, "pruefer": None})
    assert urteil["zustand"] == "ungeprueft"


def test_space_form_rot_wenn_ein_weg_weiterleitet(tmp_path: Path) -> None:
    server = SERVER_SPACE.replace(
        "if (req.url === '/api/notizen') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[]'); }",
        "if (req.url === '/api/notizen') { res.writeHead(302, {'Location': 'http://beispiel.invalid/'}); return res.end(); }")
    assert server != SERVER_SPACE
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, server=server), "notizen")
    assert ausgang == "rot" and "302" in " ".join(gruende)


SERVER_ORT = """
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const ordner = process.env.DATA_DIR;
if (ordner) {
  fs.writeFileSync('ort.txt', ordner);
  fs.writeFileSync(path.join(ordner, 'marke.txt'), 'da');
}
http.createServer((req, res) => {
  if (req.url === '/health') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('{"status":"ok"}'); }
  if (req.url === '/api/ort') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end(JSON.stringify({ort: ordner}));}
  res.writeHead(404); res.end();
}).listen(Number(process.env.PORT) || 3000, process.env.HOST || '127.0.0.1');
"""


def test_app_abfragen_gibt_der_app_einen_datenordner_der_danach_verschwindet(tmp_path: Path) -> None:
    ziel = tmp_path / "app"
    (ziel / "src").mkdir(parents=True)
    (ziel / "src" / "server.js").write_text(SERVER_ORT, encoding="utf-8")
    grund, antworten = abnahme.app_abfragen(ziel, ["/api/ort"])
    assert grund is None and antworten["/api/ort"][0] == 200
    ort = Path((ziel / "ort.txt").read_text(encoding="utf-8"))
    assert ort.is_absolute() and ziel.resolve() not in [ort.resolve(), *ort.resolve().parents]
    assert not ort.exists()


# ── Gefilterte Umgebung fuer erzeugten Code (F1) ──────────────────────────

SERVER_UMGEBUNG = """
const http = require('node:http');
const fs = require('node:fs');
fs.writeFileSync('umgebung.json', JSON.stringify(Object.keys(process.env)));
http.createServer((req, res) => {
  if (req.url === '/health') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('{}'); }
  res.writeHead(404); res.end();
}).listen(Number(process.env.PORT) || 3000, process.env.HOST || '127.0.0.1');
"""

TEST_UMGEBUNG = ("const test = require('node:test');\nconst fs = require('node:fs');\n"
                 "fs.appendFileSync('umgebung.jsonl', JSON.stringify(Object.keys(process.env)) + '\\n');\n"
                 "test('eins', () => {});\n")


def _geheim_setzen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_GITEA_TOKEN", "geheim-123")
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", "x")


def _gross(namen: list) -> set:
    return {str(n).upper() for n in namen}


def test_umgebung_fuer_app_laesst_geheimnisse_weg(monkeypatch: pytest.MonkeyPatch) -> None:
    _geheim_setzen(monkeypatch)
    for name in ("OPENFANG_X", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH", "NPM_TOKEN", "my_secret_wert",
                 "DB_PASSWORD", "DB_PASSWORT", "MEIN_SCHLUESSEL", "GOOGLE_API_KEY", "coding_klein"):
        monkeypatch.setenv(name, "geheim-123")
    monkeypatch.setenv("HARMLOS", "ja")
    umgebung = abnahme.umgebung_fuer_app({"PORT": "1234"})
    assert "geheim-123" not in umgebung.values()
    assert umgebung["PORT"] == "1234" and umgebung["HARMLOS"] == "ja" and "PATH" in _gross(list(umgebung))


def test_app_sieht_kein_token_des_dienstes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _geheim_setzen(monkeypatch)
    ziel = tmp_path / "app"
    (ziel / "src").mkdir(parents=True)
    (ziel / "src" / "server.js").write_text(SERVER_UMGEBUNG, encoding="utf-8")
    grund, _ = abnahme.app_abfragen(ziel, [])
    assert grund is None
    namen = _gross(json.loads((ziel / "umgebung.json").read_text(encoding="utf-8")))
    assert "CODING_GITEA_TOKEN" not in namen and "CODING_DIENST_SCHLUESSEL" not in namen
    assert {"PORT", "HOST", "DATA_DIR", "PATH"} <= namen


def test_testdateien_und_npm_test_sehen_kein_token_des_dienstes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _geheim_setzen(monkeypatch)
    ziel = _projekt(tmp_path / "p", {"a.test.js": TEST_UMGEBUNG})
    assert abnahme.allgemein(ziel, [], mit_app=False) == []
    zeilen = (ziel / "umgebung.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(zeilen) == 2          # einmal die Datei allein, einmal ueber npm test
    for zeile in zeilen:
        namen = _gross(json.loads(zeile))
        assert "CODING_GITEA_TOKEN" not in namen and "CODING_DIENST_SCHLUESSEL" not in namen and "PATH" in namen


def test_pruefskript_der_aufgabe_behaelt_seine_umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _geheim_setzen(monkeypatch)
    skript = tmp_path / "pruefer.py"
    skript.write_text("import json, os\nprint(json.dumps({'richtig': os.environ.get('CODING_GITEA_TOKEN') == 'geheim-123'}))\n",
                      encoding="utf-8")
    monkeypatch.setenv("CODING_DIENST_PRUEFER", str(skript))
    assert abnahme.aufgabe("beispiel", tmp_path)[0] == "gruen"


def test_app_abfragen_ohne_datenordner_ist_ein_grund_kein_absturz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ziel = tmp_path / "app"
    (ziel / "src").mkdir(parents=True)
    (ziel / "src" / "server.js").write_text(SERVER_ORT, encoding="utf-8")

    def voll(*a: object, **k: object) -> str:
        raise OSError("Datentraeger voll")

    monkeypatch.setattr(abnahme.tempfile, "mkdtemp", voll)
    grund, antworten = abnahme.app_abfragen(ziel, ["/api/ort"])
    assert grund == "Der Datenordner für die App ließ sich nicht anlegen" and antworten == {}
    assert not (ziel / "ort.txt").exists()


# ── MCP-Weg und Agenten-Datei der Space-Form ──────────────────────────────


def test_space_form_pruefen_mcp_gruen(tmp_path: Path) -> None:
    assert abnahme.space_form_pruefen(_space(tmp_path), "notizen") == ("gruen", [])


def test_app_abfragen_legt_mcp_antworten_unter_mcp_schluesseln_ab(tmp_path: Path) -> None:
    from spaces.coding import space_form, space_mcp
    koerper = space_mcp.anfragen(space_form.werkzeuge(VERTRAG_GUT))
    grund, antworten = abnahme.app_abfragen(_space(tmp_path), ["/"], mcp=koerper)
    assert grund is None and set(antworten) == {"/", "mcp:0", "mcp:1", "mcp:2", "mcp:3"}
    assert antworten["mcp:1"].status == 202   # notifications/initialized: keine JSON-RPC-Antwort
    assert antworten["mcp:2"].status == 200 and b'"tools"' in antworten["mcp:2"].koerper


def test_space_form_pruefen_ohne_agent_datei_rot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "app_abfragen", lambda *a, **k: pytest.fail("App darf nicht starten"))
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, agent=None), "notizen")
    assert ausgang == "rot" and gruende == ["space.agent.json fehlt"]


def test_space_form_pruefen_ungueltige_agent_datei_rot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "app_abfragen", lambda *a, **k: pytest.fail("App darf nicht starten"))
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, agent=lambda: {"name": "x"}), "notizen")
    assert ausgang == "rot" and gruende


def test_space_form_pruefen_ungueltiger_vertrag_mit_agent_datei_rot_mit_vertragsgruenden(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Eine Capability ohne "writes": der Vertrag gilt nicht; die Agenten-Datei darf das nicht zu "kaputt" machen.
    monkeypatch.setattr(abnahme, "app_abfragen", lambda *a, **k: pytest.fail("App darf nicht starten"))
    vertrag = json.loads(json.dumps(VERTRAG_GUT))
    del vertrag["capabilities"][0]["writes"]
    soll = abnahme.space_form.vertrag_pruefen(vertrag, "notizen")
    assert soll
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, vertrag=vertrag), "notizen")
    assert ausgang == "rot" and gruende == soll


def test_space_form_pruefen_ohne_mcp_weg_rot(tmp_path: Path) -> None:
    ziel = _space(tmp_path)
    (ziel / "src" / "server.js").write_text(SERVER_SPACE.replace("req.url === '/mcp'", "req.url === '/nix'"), encoding="utf-8")
    ausgang, gruende = abnahme.space_form_pruefen(ziel, "notizen")
    assert ausgang == "rot" and any("MCP initialize" in g and "404" in g for g in gruende)


def test_space_form_pruefen_mcp_haengt_rot_ohne_haengen(tmp_path: Path) -> None:
    beginn = time.monotonic()
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, mcp=ANTWORT_HAENGT), "notizen")
    assert time.monotonic() - beginn < 60
    assert ausgang == "rot" and any("20 s" in g and "liste" in g for g in gruende)


def test_space_form_pruefen_zwei_haengende_werkzeuge_kosten_nur_eine_zeitgrenze(tmp_path: Path) -> None:
    vertrag = {**VERTRAG_GUT, "capabilities": VERTRAG_GUT["capabilities"][:1] + [
        {"name": "custom.notizen.zaehlen", "writes": False, "methode": "GET", "pfad": "/api/zaehlen"}]}
    mcp = MCP_JS.replace("ANTWORT_LISTE", ANTWORT_HAENGT)
    ziel = _space(tmp_path, vertrag=vertrag, mcp=ANTWORT_HAENGT, agent=lambda: _agent(("liste", "zaehlen")))
    (ziel / "src" / "mcp.js").write_text(mcp.replace("name: 'zeigen'", "name: 'zaehlen'").replace("required: ['id']", "required: []")
                                         .replace("properties: { id: { type: 'integer' } }", "properties: {}"), encoding="utf-8")
    beginn = time.monotonic()
    ausgang, gruende = abnahme.space_form_pruefen(ziel, "notizen")
    assert time.monotonic() - beginn < 45
    assert ausgang == "rot" and sum("20 s" in g for g in gruende) == 2, gruende


ANTWORT_TROPFT = ("res.writeHead(200, {'Content-Type': 'application/json'}); res.flushHeaders();"
                  " const t = JSON.stringify({ jsonrpc: '2.0', id: nachricht.id, result: { content: [], isError: false } });"
                  " let n = 0; const z = setInterval(() => { if (n < t.length) res.write(t[n++]); else { clearInterval(z); res.end(); } }, 1000);"
                  " return;")


def test_space_form_pruefen_tropfende_antwort_endet_an_der_zeitgrenze(tmp_path: Path) -> None:
    ziel = _space(tmp_path)
    # Das Werkzeug "liste" schreibt seinen Koerper ein Byte je Sekunde, die Kopfzeilen gehen sofort hinaus.
    server = SERVER_SPACE.replace("mcp.verarbeiten(JSON.parse(roh), (antwort) => {",
                                  "mcp.verarbeiten(JSON.parse(roh), (antwort) => { const nachricht = JSON.parse(roh);"
                                  "        if (nachricht.method === 'tools/call') { " + ANTWORT_TROPFT + " }")
    assert server != SERVER_SPACE
    (ziel / "src" / "server.js").write_text(server, encoding="utf-8")
    beginn = time.monotonic()
    ausgang, gruende = abnahme.space_form_pruefen(ziel, "notizen")
    assert time.monotonic() - beginn < 45
    assert ausgang == "rot" and any("20 s" in g and "liste" in g for g in gruende), gruende


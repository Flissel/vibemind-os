"""Tests des Dienstes: Lesen, Schreiben nur mit Schluessel, Anstoss und Aufsicht.

Der Erzeuger der Engine laeuft hier nicht. An seiner Stelle startet die Aufsicht
einen winzigen Python-Prozess, der tut, was der Test ueber den Erzeuger wissen
will (enden mit oder ohne Abschluss, haengen bleiben, seine Umgebung aufschreiben).
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

from spaces.coding import dienst, pipeline

BEISPIEL = Path(__file__).resolve().parents[1] / "beispiele" / "aufgabenliste.entwurf.json"
SCHLUESSEL = "nur-fuer-den-test"


@pytest.fixture(autouse=True)
def _ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.delenv("CODING_DIENST_SCHLUESSEL", raising=False)
    # Keine echte Sandbox aus Tests, auch wenn am Rechner die Schalterdateien liegen.
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "0")
    return tmp_path


def _aufsicht(skript: str, zeitgrenze_s: float = 60.0) -> dienst.Aufsicht:
    """Aufsicht, deren "Erzeuger" das gegebene Skript ist; es bekommt den Zielordner als Argument."""
    return dienst.Aufsicht(
        befehl=lambda auftrag: [sys.executable, "-c", skript, auftrag["zielordner"]],
        arbeitsordner=lambda: Path(sys.executable).parent, zeitgrenze_s=zeitgrenze_s)


def _warte(aufsicht: dienst.Aufsicht, bis: Callable[[], bool], sekunden: float = 20.0) -> None:
    ende = time.time() + sekunden
    while time.time() < ende:
        aufsicht.pruefen()
        if bis():
            return
        time.sleep(0.05)
    raise AssertionError("Zeit abgelaufen")


MIT_ABSCHLUSS = (
    "import json, pathlib, sys\n"
    "z = pathlib.Path(sys.argv[1]); z.mkdir(parents=True, exist_ok=True)\n"
    "(z / '.generation_running').write_text('x')\n"
    "(z / '.generation_status.json').write_text(json.dumps({'status': 'completed_with_errors'}))\n"
)
OHNE_ABSCHLUSS = (
    "import pathlib, sys\n"
    "z = pathlib.Path(sys.argv[1]); z.mkdir(parents=True, exist_ok=True)\n"
    "(z / '.generation_running').write_text('x')\nsys.exit(3)\n"
)
HAENGT = "import time\ntime.sleep(120)\n"


def test_erzeuger_endet_ohne_abschluss_heisst_unterbrochen_und_sperrdatei_ist_weg() -> None:
    aufsicht = _aufsicht(OHNE_ABSCHLUSS)
    sicht = pipeline.auftrag_starten(aufgabe="Schreib hallo.js", anstoss=aufsicht.anstoss)
    assert sicht["angestossen"] is True

    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)

    ende = pipeline.stand(sicht["auftrag"])
    assert ende["zustand"] == pipeline.FEHLGESCHLAGEN
    assert ende["fehler"] == "unterbrochen: der Erzeuger endete ohne Abschluss (Code 3)"
    assert not (Path(pipeline._laden(sicht["auftrag"])["zielordner"]) / ".generation_running").exists()


def test_erzeuger_mit_abschluss_wird_nicht_als_unterbrochen_markiert() -> None:
    aufsicht = _aufsicht(MIT_ABSCHLUSS)
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)

    assert "unterbrochen" not in pipeline._laden(sicht["auftrag"])
    # Der Abschluss der Engine meldet Fehler, also gescheitert - aber aus ihrem Grund, nicht "unterbrochen".
    assert pipeline.stand(sicht["auftrag"])["zustand"] == pipeline.FEHLGESCHLAGEN
    assert not (Path(pipeline._laden(sicht["auftrag"])["zielordner"]) / ".generation_running").exists()


def test_beim_start_des_erzeugers_wird_die_vorschau_gefragt_und_ein_fehler_stoert_nicht() -> None:
    gefragt: List[str] = []

    def vorschau(auftrag: Dict[str, Any]) -> None:
        gefragt.append(auftrag["id"])
        raise RuntimeError("docker weg")

    aufsicht = dienst.Aufsicht(
        befehl=lambda auftrag: [sys.executable, "-c", MIT_ABSCHLUSS, auftrag["zielordner"]],
        arbeitsordner=lambda: Path(sys.executable).parent, vorschau_beim_start=vorschau)
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)
    assert gefragt == [sicht["auftrag"]]


def test_hoechstens_ein_erzeuger_zugleich_der_zweite_wartet_in_der_reihe() -> None:
    aufsicht = _aufsicht(HAENGT)
    erster = pipeline.auftrag_starten(aufgabe="eins", anstoss=aufsicht.anstoss)
    zweiter = pipeline.auftrag_starten(aufgabe="zwei", anstoss=aufsicht.anstoss)

    assert aufsicht.lage() == {"laeuft": erster["auftrag"], "reihe": [zweiter["auftrag"]]}

    aufsicht.abbrechen(erster["auftrag"])
    assert aufsicht.lage() == {"laeuft": zweiter["auftrag"], "reihe": []}
    aufsicht.abbrechen(zweiter["auftrag"])
    assert aufsicht.lage() == {"laeuft": None, "reihe": []}


def test_ohne_modelldienst_wartet_der_auftrag_und_startet_wenn_er_antwortet() -> None:
    zeit, bereit = [1000.0], [False]
    aufsicht = dienst.Aufsicht(
        befehl=lambda auftrag: [sys.executable, "-c", HAENGT], arbeitsordner=lambda: Path(sys.executable).parent,
        bereit=lambda: bereit[0], warten_s=300, uhr=lambda: zeit[0])
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    assert aufsicht.lage() == {"laeuft": None, "reihe": [sicht["auftrag"]]}
    zeit[0] += 5
    bereit[0] = True
    aufsicht.pruefen()                                   # vor Ablauf der 10 s wird nicht erneut gefragt
    assert aufsicht.lage()["laeuft"] is None
    zeit[0] += 10
    aufsicht.pruefen()
    assert aufsicht.lage() == {"laeuft": sicht["auftrag"], "reihe": []}
    aufsicht.abbrechen(sicht["auftrag"])


def test_modelldienst_bleibt_weg_dann_scheitert_der_auftrag_ehrlich() -> None:
    zeit = [1000.0]
    aufsicht = dienst.Aufsicht(
        befehl=lambda auftrag: pytest.fail("ohne Modelldienst startet nichts"),
        arbeitsordner=lambda: Path(sys.executable).parent, bereit=lambda: False, warten_s=300, uhr=lambda: zeit[0])
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    for _ in range(31):
        zeit[0] += 10
        aufsicht.pruefen()
    assert aufsicht.lage() == {"laeuft": None, "reihe": []}
    ende = pipeline.stand(sicht["auftrag"])
    assert ende["zustand"] == pipeline.FEHLGESCHLAGEN
    assert "Modelldienst (OpenFang) war 5 min nicht erreichbar" in ende["fehler"]


def test_modelldienst_probe_ohne_dienst_ist_nein(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENFANG_URL", "http://127.0.0.1:9")
    assert dienst.modelldienst_bereit() is False


def test_abbrechen_haelt_den_erzeuger_wirklich_an() -> None:
    aufsicht = _aufsicht(HAENGT)
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    prozess = aufsicht._laufend[1]
    assert prozess.poll() is None

    ende = aufsicht.abbrechen(sicht["auftrag"])

    assert prozess.poll() is not None
    assert ende["zustand"] == pipeline.ABGEBROCHEN
    assert "unterbrochen" not in pipeline._laden(sicht["auftrag"])


def test_abbrechen_in_der_reihe_startet_den_auftrag_nie() -> None:
    aufsicht = _aufsicht(HAENGT)
    erster = pipeline.auftrag_starten(aufgabe="eins", anstoss=aufsicht.anstoss)
    zweiter = pipeline.auftrag_starten(aufgabe="zwei", anstoss=aufsicht.anstoss)

    aufsicht.abbrechen(zweiter["auftrag"])
    aufsicht.abbrechen(erster["auftrag"])

    assert aufsicht.lage() == {"laeuft": None, "reihe": []}
    # Angelegt ist nur das package.json des Auftrags; der Erzeuger hat dort nie etwas geschrieben.
    ziel = Path(pipeline._laden(zweiter["auftrag"])["zielordner"])
    assert [d.name for d in ziel.iterdir()] == ["package.json"]


def test_zeitgrenze_haelt_den_erzeuger_an() -> None:
    aufsicht = _aufsicht(HAENGT, zeitgrenze_s=0.3)
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    prozess = aufsicht._laufend[1]

    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)

    assert prozess.poll() is not None
    assert pipeline.stand(sicht["auftrag"])["fehler"] == "unterbrochen: Zeitgrenze von 0 s ueberschritten"


def test_umgebung_des_erzeugers_kennt_nur_system_und_openfang(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SUPERMEMORY_CC_API_KEY", "CODING_DIENST_SCHLUESSEL"):
        monkeypatch.setenv(name, "darf-nicht-mitgehen")
    monkeypatch.setenv("OPENFANG_API_KEY", "platzhalter")
    skript = ("import json, os, pathlib, sys\n"
              "z = pathlib.Path(sys.argv[1]); z.mkdir(parents=True, exist_ok=True)\n"
              "(z / 'umgebung.json').write_text(json.dumps(dict(os.environ)))\n")
    aufsicht = _aufsicht(skript)
    sicht = pipeline.auftrag_starten(aufgabe="x", anstoss=aufsicht.anstoss)
    _warte(aufsicht, lambda: aufsicht.lage()["laeuft"] is None)

    auftrag = pipeline._laden(sicht["auftrag"])
    umgebung = json.loads((Path(auftrag["zielordner"]) / "umgebung.json").read_text(encoding="utf-8"))
    assert "darf-nicht-mitgehen" not in json.dumps(umgebung)
    assert umgebung["LLM_BACKEND"] == "openfang" and umgebung["OPENFANG_MAX_CALLS"] == "40"
    assert umgebung["VIBEMIND_CODING_AGENT"] == "brain-coder" and umgebung["OPENFANG_API_KEY"] == "platzhalter"
    assert umgebung["ENGINE_AUDIT_LOG"] == str(Path(auftrag["projektordner"]) / "pruefspur.log")
    erlaubt = dienst.SYSTEM | {"openfang_url", "openfang_api_key", "llm_backend", "openfang_max_calls",
                               "vibemind_coding_agent", "engine_audit_log", "pythonioencoding",
                               "engine_npm_install", "engine_min_free_commit_gb"}
    assert {name.lower() for name in umgebung} <= erlaubt
    # Ein getippter Satz laeuft ohne Pakete: npm install bleibt aus.
    assert umgebung["ENGINE_NPM_INSTALL"] == "0" and umgebung["ENGINE_MIN_FREE_COMMIT_GB"] == "8"


def test_npm_install_nur_fuer_auftraege_mit_paketen() -> None:
    basis = {"projektordner": "P"}
    assert dienst.saubere_umgebung({**basis, "ohne_npm": True})["ENGINE_NPM_INSTALL"] == "0"
    assert dienst.saubere_umgebung({**basis, "ohne_npm": False})["ENGINE_NPM_INSTALL"] == "1"
    assert dienst.saubere_umgebung(basis)["ENGINE_NPM_INSTALL"] == "0"


def test_erzeuger_befehl_ist_der_des_gemessenen_laufs() -> None:
    befehl = dienst.erzeuger_befehl({"projektordner": "P", "zielordner": "Z"})
    assert befehl[1:] == ["run_generation.py", "--project-path", "P", "--output-dir", "Z",
                          "--parallelism", "1", "--no-loop", "--skip-task-gen", "--stop-on-failed-epic"]


def test_beim_start_werden_verwaiste_laufende_auftraege_unterbrochen(tmp_path: Path) -> None:
    sicht = pipeline.auftrag_starten(aufgabe="x")
    ziel = Path(pipeline._laden(sicht["auftrag"])["zielordner"])
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / ".generation_running").write_text("x", encoding="utf-8")
    wartend = pipeline.auftrag_starten(aufgabe="y")
    assert pipeline.stand(sicht["auftrag"])["zustand"] == pipeline.LAEUFT

    assert dienst.Aufsicht().verwaiste_schliessen() == [sicht["auftrag"]]

    ende = pipeline.stand(sicht["auftrag"])
    assert ende["zustand"] == pipeline.FEHLGESCHLAGEN and ende["fehler"].startswith("unterbrochen: der Dienst")
    assert not (ziel / ".generation_running").exists()
    assert pipeline.stand(wartend["auftrag"])["zustand"] == pipeline.WARTET


# ── HTTP ───────────────────────────────────────────────────────────────────


@pytest.fixture
def laufend() -> Iterator[Tuple[str, dienst.Aufsicht]]:
    aufsicht = _aufsicht(HAENGT)
    server = dienst.server(0, aufsicht)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", aufsicht
    for kennung in [aufsicht.lage()["laeuft"], *aufsicht.lage()["reihe"]]:
        if kennung:
            aufsicht.abbrechen(kennung)
    server.shutdown()
    server.server_close()


def _frage(url: str, daten: Optional[Dict[str, Any]] = None, kopf: Optional[Dict[str, str]] = None,
           ) -> Tuple[int, Dict[str, str], bytes]:
    koepfe = dict(kopf or {})
    koerper = None
    if daten is not None:
        koerper = json.dumps(daten).encode("utf-8")
        koepfe.setdefault("Content-Type", "application/json")
    anfrage = urllib.request.Request(url, data=koerper, headers=koepfe, method="POST" if daten is not None else "GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310 - lokale Adresse
            return antwort.status, dict(antwort.headers), antwort.read()
    except urllib.error.HTTPError as fehler:
        return fehler.code, dict(fehler.headers), fehler.read()


def test_lesen_seite_health_und_strenge_koepfe(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend

    status, koepfe, koerper = _frage(url + "/")
    assert status == 200 and b"<title>Project Space</title>" in koerper
    assert "script-src 'self'" in koepfe["Content-Security-Policy"]
    assert "unsafe-inline" not in koepfe["Content-Security-Policy"]
    assert koepfe["X-Content-Type-Options"] == "nosniff" and koepfe["Cache-Control"] == "no-store"
    for pfad, art in (("/seite.js", "text/javascript"), ("/seite.css", "text/css")):
        status, koepfe, _ = _frage(url + pfad)
        assert status == 200 and koepfe["Content-Type"].startswith(art)

    status, _, koerper = _frage(url + "/health")
    assert status == 200
    assert json.loads(koerper) == {"status": "ok", "service": "coding-dienst",
                                   "stufen": ["annahme", "plan", "bau", "pruefung", "abschluss"], "schreiben": False}


def test_seite_setzt_inhalte_nur_als_text() -> None:
    ordner = Path(dienst.__file__).parent / "seite"
    seite = (ordner / "seite.html").read_text(encoding="utf-8")
    for datei in ("seite.js", "vm-chat.js"):
        skript = (ordner / datei).read_text(encoding="utf-8")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "attachShadow"):
            assert verboten not in skript, (datei, verboten)
    # Nur die eigenen Skripte, keine Inline-Skripte; vm-chat vor seite.js.
    assert seite.count("<script") == 2
    assert seite.index('<script src="/vm-chat.js"></script>') < seite.index('<script src="/seite.js"></script>')
    assert "style=" not in seite and "onclick" not in seite


def test_fremder_hostname_wird_abgelehnt(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    port = url.rsplit(":", 1)[1]
    assert _frage(url + "/api/liste", kopf={"Host": f"boese.example:{port}"})[0] == 403
    assert _frage(url + "/api/liste", kopf={"Host": f"host.docker.internal:{port}"})[0] == 200
    assert _frage(url + "/api/liste", kopf={"Host": f"localhost:{port}"})[0] == 200


def test_lesen_liste_stand_ergebnis(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    assert _frage(url + "/api/stand")[0] == 404
    sicht = pipeline.auftrag_starten(entwurf=json.loads(BEISPIEL.read_text(encoding="utf-8")))

    status, _, koerper = _frage(url + "/api/liste")
    assert status == 200 and json.loads(koerper)["anzahl"] == 1
    stand = json.loads(_frage(url + f"/api/stand?auftrag={sicht['auftrag']}")[2])
    assert stand["kurz"] == {"stufe": "bau", "zustand": "wartet", "paket_nr": 1, "pakete_gesamt": 4}
    status, _, koerper = _frage(url + "/api/ergebnis")
    assert status == 404 and "keinen passenden" in json.loads(koerper)["error"]
    assert _frage(url + "/api/stand?auftrag=../x")[0] == 400
    assert _frage(url + "/api/gibtsnicht")[0] == 404


def test_schreiben_ist_ohne_gesetzten_schluessel_aus(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, aufsicht = laufend
    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "x"}, {dienst.KOPF_SCHLUESSEL: "egal"})
    assert status == 403 and json.loads(koerper) == {"error": "schreiben_aus"}
    assert pipeline.liste()["anzahl"] == 0 and aufsicht.lage()["laeuft"] is None


def test_schreiben_nur_mit_richtigem_schluessel(laufend: Tuple[str, dienst.Aufsicht],
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    url, aufsicht = laufend
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    recht = {dienst.KOPF_SCHLUESSEL: SCHLUESSEL}

    assert _frage(url + "/api/auftrag", {"aufgabe": "x"})[0] == 401
    assert _frage(url + "/api/auftrag", {"aufgabe": "x"}, {dienst.KOPF_SCHLUESSEL: "falsch"})[0] == 401
    assert _frage(url + "/api/auftrag", {"aufgabe": "x"}, {**recht, "Origin": "http://boese.example"})[0] == 403
    assert _frage(url + "/api/auftrag", {"aufgabe": "x"}, {**recht, "Content-Type": "text/plain"})[0] == 403
    assert pipeline.liste()["anzahl"] == 0

    status, _, koerper = _frage(url + "/api/auftrag", {"aufgabe": "Schreib hallo.js", "titel": "Hallo"}, recht)
    sicht = json.loads(koerper)
    assert status == 200 and sicht["titel"] == "Hallo" and sicht["angestossen"] is True
    assert aufsicht.lage()["laeuft"] == sicht["auftrag"]
    assert SCHLUESSEL not in koerper.decode("utf-8")

    status, _, koerper = _frage(url + "/api/abbrechen", {"auftrag": sicht["auftrag"]}, recht)
    assert status == 200 and json.loads(koerper)["zustand"] == "abgebrochen"
    assert aufsicht.lage()["laeuft"] is None
    assert _frage(url + "/api/auftrag", {}, recht)[0] == 400
    assert json.loads(_frage(url + "/health")[2])["schreiben"] is True


def test_zweiter_dienst_bekommt_den_belegten_port_nicht() -> None:
    # Zwei Dienste auf einem Port hiessen zwei Aufsichten, die je einen Erzeuger starten koennen.
    erster = dienst.server(0, dienst.Aufsicht())
    try:
        with pytest.raises(OSError):
            zweiter = dienst.server(erster.server_address[1], dienst.Aufsicht())
            zweiter.server_close()
    finally:
        erster.server_close()


def _seite(url: str) -> Dict[str, str]:
    return {"Origin": url, dienst.KOPF_SEITE: dienst.SEITEN_ZUFALL, "Sec-Fetch-Site": "same-origin"}


def test_seite_traegt_den_zufall_nur_lokal(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    port = url.rsplit(":", 1)[1]
    status, _, koerper = _frage(url + "/")
    assert status == 200 and dienst.SEITEN_ZUFALL.encode("ascii") in koerper and b"__VM_SEITE__" not in koerper
    # Ein Container sieht den Rechner als host.docker.internal: die Seite (und damit der Zufall) bleibt zu,
    # die Lesewege der API bleiben offen.
    status, _, koerper = _frage(url + "/", kopf={"Host": f"host.docker.internal:{port}"})
    assert status == 403 and json.loads(koerper) == {"error": "seite_nur_lokal"}
    status, _, _ = _frage(url + "/health", kopf={"Host": f"host.docker.internal:{port}"})
    assert status == 200


@pytest.mark.parametrize("pfad,kopf,fehler", [
    ("/auftrag", {"Origin": "http://127.0.0.1", "Content-Type": "application/json"}, "nur_json_ohne_origin"),
    ("/seite/vibe/zug", {"Content-Type": "application/json"}, "nur_von_der_eigenen_seite"),
    ("/auftrag", {"Host": "fremd.example", "Content-Type": "application/json"}, "fremder_host"),
])
def test_ablehnung_kommt_auch_mit_ungelesenem_koerper_an(laufend: Tuple[str, dienst.Aufsicht], pfad: str,
                                                         kopf: Dict[str, str], fehler: str) -> None:
    """Ohne den Rumpf zu lesen, schickt Windows beim Schliessen ein RST und die 403 geht verloren (10053)."""
    import http.client

    url, _ = laufend
    port = int(url.rsplit(":", 1)[1])
    koerper = b"x" * 400_000  # unter GROESSTER_KOERPER, aber weit ueber jeden Puffer
    for _ in range(3):
        verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            verbindung.request("POST", pfad, body=koerper, headers=kopf)
            antwort = verbindung.getresponse()
            assert antwort.status == 403 and json.loads(antwort.read()) == {"error": fehler}
        finally:
            verbindung.close()


def test_seiten_post_verlangt_zufall_lokalen_host_und_sec_fetch(laufend: Tuple[str, dienst.Aufsicht],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.delenv("CODING_VIBE_AN", raising=False)
    port = url.rsplit(":", 1)[1]
    zug = url + "/seite/vibe/zug"
    daten = {"auftrag": "c-test-0001", "satz": "x"}
    alter_kopf = {**_seite(url), dienst.KOPF_SEITE: "1"}
    falsch = {**_seite(url), dienst.KOPF_SEITE: dienst.SEITEN_ZUFALL[:-1] + "x"}
    ohne_sec_fetch = {k: v for k, v in _seite(url).items() if k != "Sec-Fetch-Site"}
    container = {**_seite(url), "Host": f"host.docker.internal:{port}"}
    for kopf in (alter_kopf, falsch, ohne_sec_fetch, container):
        status, _, koerper = _frage(zug, daten, kopf)
        assert status == 403 and json.loads(koerper) == {"error": "nur_von_der_eigenen_seite"}, kopf


def test_loopback_erkennt_nur_den_rechner_selbst() -> None:
    assert dienst.loopback("127.0.0.1") and dienst.loopback("::1")
    assert not dienst.loopback("172.17.0.2") and not dienst.loopback("192.168.65.1") and not dienst.loopback("")


def test_seiten_schreibweg_nur_von_der_eigenen_seite(laufend: Tuple[str, dienst.Aufsicht],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.delenv("CODING_VIBE_AN", raising=False)
    zug = url + "/seite/vibe/zug"
    daten = {"auftrag": "c-test-0001", "satz": "x"}
    fremd = {**_seite(url), "Origin": "http://boese.example"}
    ohne_kopf = {k: v for k, v in _seite(url).items() if k != dienst.KOPF_SEITE}
    quer = {**_seite(url), "Sec-Fetch-Site": "cross-site"}
    for kopf in ({}, fremd, ohne_kopf, quer):
        status, _, koerper = _frage(zug, daten, kopf)
        assert status == 403 and json.loads(koerper) == {"error": "nur_von_der_eigenen_seite"}, kopf
    # Von der eigenen Seite, aber der Schalter ist aus: ehrlich 409, nichts passiert.
    status, _, koerper = _frage(zug, daten, _seite(url))
    assert status == 409 and "nicht angeschlossen" in json.loads(koerper)["satz"]
    status, _, koerper = _frage(url + "/seite/vibe/rueckgaengig", {"auftrag": "c-test-0001", "commit": "abc1234"},
                                _seite(url))
    assert status == 409


def test_vorschau_knopf_nur_von_der_eigenen_seite_und_mit_schalter(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    knopf = url + "/seite/vorschau"
    daten = {"auftrag": "c-test-0001"}
    status, _, koerper = _frage(knopf, daten, {**_seite(url), "Origin": "http://boese.example"})
    assert status == 403 and json.loads(koerper) == {"error": "nur_von_der_eigenen_seite"}
    # conftest.py haelt den Autostart aus: der Knopf sagt das, statt eine Sandbox zu starten.
    status, _, koerper = _frage(knopf, daten, _seite(url))
    assert status == 409 and json.loads(koerper)["error"] == "vorschau"
    assert "Autostart" in json.loads(koerper)["satz"]


def test_vibe_verlauf_sagt_ob_angeschlossen(laufend: Tuple[str, dienst.Aufsicht],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.delenv("CODING_VIBE_AN", raising=False)
    sicht = pipeline.auftrag_starten(entwurf=json.loads(BEISPIEL.read_text(encoding="utf-8")))
    status, _, koerper = _frage(url + f"/api/vibe/verlauf?auftrag={sicht['auftrag']}")
    assert status == 200 and json.loads(koerper) == {"auftrag": sicht["auftrag"], "paare": [], "an": False}


# ── Pruef- und Reparaturschleife nach der Abnahme ─────────────────────────────────────────────────────────


def _engine_auftrag(auftrag_id: str = "c-dienst-0001", **felder: Any) -> str:
    """Ein Engine-Auftrag, dessen Erzeuger fertig ist (Paket gebaut und geprueft)."""
    projekt = pipeline.arbeitswurzel() / auftrag_id
    out = projekt / "out"
    out.mkdir(parents=True)
    (out / ".generation_status.json").write_text('{"status": "completed"}', encoding="utf-8")
    (projekt / "tasks").mkdir()
    (projekt / "tasks" / "e1-tasks.json").write_text(json.dumps({"tasks": [
        {"type": "build", "status": "completed"}, {"type": "verify", "status": "completed"}]}), encoding="utf-8")
    daten = {"id": auftrag_id, "art": "engine", "titel": "Probe", "herkunft": "test", "angelegt": 1.0,
             "zustand": pipeline.LAEUFT, "stufe": "abschluss", "projektordner": str(projekt), "zielordner": str(out),
             "pakete": [{"paket": "P1", "titel": "Anlegen", "epic": "E1"}], "abnahme_noetig": True, **felder}
    pipeline.auftragsordner().mkdir(parents=True, exist_ok=True)
    (pipeline.auftragsordner() / f"{auftrag_id}.json").write_text(json.dumps(daten), encoding="utf-8")
    return auftrag_id


GRUEN_URTEIL = {"zustand": "fertig", "satz": "bestanden", "gruende": [], "allgemein": "gruen", "pruefer": "x",
                "pruefer_ausgang": "gruen", "dauer_s": 0.1, "zeit": 1.0}


@pytest.mark.parametrize("zustand", ["wartet_auf_sandbox", "in_pruefung", "in_reparatur"])
def test_neustart_schliesst_haengende_pruefung_und_meldet_einmal(zustand: str) -> None:
    kennung = _engine_auftrag(abnahme=GRUEN_URTEIL,
                              pruefung={"zustand": zustand, "runde": 1, "runden": [], "satz": ""})
    assert pipeline.stand(kennung)["zustand"] == pipeline.LAEUFT  # die Pruefung zeigt sich als laufend
    gemeldet: List[Dict[str, Any]] = []
    aufsicht = dienst.Aufsicht(melder=gemeldet.append)

    assert aufsicht.verwaiste_schliessen() == []  # nicht als "unterbrochen" markiert: der Bau war ja fertig

    sicht = pipeline.stand(kennung)
    assert sicht["pruefung"]["zustand"] == "nicht_geprueft" and sicht["pruefung"]["runde"] == 1
    # Mitten in einer Reparatur kann der Code geändert sein: dann gilt die alte Abnahme nicht mehr.
    erwartet = pipeline.UNGEPRUEFT if zustand == "in_reparatur" else pipeline.FERTIG
    assert sicht["zustand"] == erwartet and not sicht["fehler"]
    assert len(gemeldet) == 1 and gemeldet[0]["zustand"] == "nicht_geprueft" and gemeldet[0]["stufe"] == "pruefung"
    assert gemeldet[0]["auftrag"] == kennung and gemeldet[0]["runden"] == 1 and len(gemeldet[0]["offen"]) == 1

    assert aufsicht.verwaiste_schliessen() == [] and len(gemeldet) == 1  # ein zweiter Start meldet nichts mehr


def test_neustart_laesst_beendete_pruefungen_in_ruhe() -> None:
    kennung = _engine_auftrag(abnahme=GRUEN_URTEIL, pruefung={"zustand": "gescheitert", "runde": 4, "runden": [],
                                                              "satz": "Nicht bestanden."})
    gemeldet: List[Dict[str, Any]] = []
    dienst.Aufsicht(melder=gemeldet.append).verwaiste_schliessen()
    assert gemeldet == [] and pipeline.stand(kennung)["pruefung"]["zustand"] == "gescheitert"


def _abnehmen_mit(monkeypatch: pytest.MonkeyPatch, autotest: bool) -> Tuple[dienst.Aufsicht, List[str]]:
    monkeypatch.setattr(dienst.vorschau_modul, "autotest_an", lambda: autotest)
    aufrufe: List[str] = []
    kennung = _engine_auftrag()
    aufsicht = dienst.Aufsicht(
        abnahme=lambda auftrag: GRUEN_URTEIL,
        vorschau=lambda i, u: aufrufe.append(f"vorschau:{i}:{u['zustand']}"),
        pruefschleife=lambda i, u: aufrufe.append(f"schleife:{i}:{u['zustand']}:"
                                                  f"{pipeline.stand(i)['abnahme']['zustand']}:{aufsicht.lage().get('pruefung')}"))
    aufsicht._abnehmen(kennung)
    return aufsicht, aufrufe


def test_ohne_autotest_bleibt_abnahme_wie_heute(monkeypatch: pytest.MonkeyPatch) -> None:
    aufsicht, aufrufe = _abnehmen_mit(monkeypatch, autotest=False)
    assert aufrufe == ["vorschau:c-dienst-0001:fertig"] and "pruefung" not in aufsicht.lage()
    assert pipeline.stand("c-dienst-0001")["zustand"] == pipeline.FERTIG


def test_mit_autotest_laeuft_die_schleife_nach_der_eingetragenen_abnahme_statt_der_vorschau(
        monkeypatch: pytest.MonkeyPatch) -> None:
    aufsicht, aufrufe = _abnehmen_mit(monkeypatch, autotest=True)
    # Beim Aufruf stand das Urteil schon im Auftrag, und die Lage nannte die Schleife; danach nennt sie nichts mehr.
    assert aufrufe == ["schleife:c-dienst-0001:fertig:fertig:c-dienst-0001"]
    assert "pruefung" not in aufsicht.lage()


def test_schleife_die_wirft_stoert_die_abnahme_nicht(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dienst.vorschau_modul, "autotest_an", lambda: True)
    kennung = _engine_auftrag()

    def wirft(i: str, u: Dict[str, Any]) -> None:
        raise RuntimeError("Beispiel")

    aufsicht = dienst.Aufsicht(abnahme=lambda auftrag: GRUEN_URTEIL, pruefschleife=wirft)
    aufsicht._abnehmen(kennung)
    assert pipeline.stand(kennung)["abnahme"]["zustand"] == "fertig" and aufsicht.lage().get("pruefung") is None


# ── Reiter Pruefung: Lesen von Stand, Befund und Screenshots ──────────────────────────────────────────────

PNG = b"\x89PNG\r\n\x1a\n" + b"nicht-wirklich-ein-bild"


def _pruefung_auftrag(auftrag_id: str = "c-test-0001") -> Path:
    kennung = _engine_auftrag(auftrag_id, pruefung={
        "zustand": "in_reparatur", "runde": 2, "satz": "",
        "runden": [{"runde": 1, "abnahme": "fertig", "befund_verweis": "pruefung/runde-1/befund.json",
                    "commit": "a" * 40, "rote": ["Hinzufuegen"]}, {"runde": 2, "abnahme": "fertig",
                                                                  "befund_verweis": None, "commit": None, "rote": []}]})
    projekt = pipeline.arbeitswurzel() / kennung
    runde = projekt / "pruefung" / "runde-1"
    runde.mkdir(parents=True)
    (runde / "1.png").write_bytes(PNG)
    (runde / "2.png").write_bytes(PNG)
    (runde / "notizen.txt").write_text("kein Bild", encoding="utf-8")
    (runde / "befund.json").write_text(json.dumps({
        "gesamt": "rot", "konsole": ["TypeError: x"], "netz": [],
        "funktionen": [{"name": "Hinzufuegen", "ergebnis": "fehlgeschlagen", "schritte": ["klicke Plus"],
                        "screenshot": "2.png", "fehler": "<img src=x onerror=alert(1)>"}]}), encoding="utf-8")
    return projekt


def test_api_pruefung_liefert_stand_befund_und_namen_ohne_pfade() -> None:
    projekt = _pruefung_auftrag()
    status, art, koerper = dienst.lesen("/api/pruefung?auftrag=c-test-0001")
    assert status == 200 and art.startswith("application/json")
    daten = json.loads(koerper)
    assert daten["pruefung"]["zustand"] == "in_reparatur"
    assert [r["runde"] for r in daten["runden"]] == [1]
    runde = daten["runden"][0]
    assert runde["bilder"] == ["1.png", "2.png"]  # nur Namen nach dem Muster, keine notizen.txt
    assert runde["befund"]["funktionen"][0]["name"] == "Hinzufuegen" and runde["befund"]["konsole"] == ["TypeError: x"]
    assert str(projekt) not in koerper.decode("utf-8") and str(projekt.parent) not in koerper.decode("utf-8")


def test_api_pruefung_ohne_feld_und_mit_schlechter_kennung() -> None:
    _engine_auftrag("c-test-0002")
    status, _, koerper = dienst.lesen("/api/pruefung?auftrag=c-test-0002")
    assert status == 200 and json.loads(koerper) == {"pruefung": None, "runden": []}
    assert dienst.lesen("/api/pruefung?auftrag=../x")[0] == 400
    assert dienst.lesen("/api/pruefung")[0] == 400
    assert dienst.lesen("/api/pruefung?auftrag=c-gibt-es-nicht")[0] == 404


def test_kaputter_befund_gibt_none_statt_fehler() -> None:
    projekt = _pruefung_auftrag()
    (projekt / "pruefung" / "runde-1" / "befund.json").write_text("{kein json", encoding="utf-8")
    status, _, koerper = dienst.lesen("/api/pruefung?auftrag=c-test-0001")
    assert status == 200 and json.loads(koerper)["runden"][0]["befund"] is None


def test_bild_nur_mit_sicherem_namen() -> None:
    _pruefung_auftrag()
    basis = "/api/pruefung/bild?auftrag=c-test-0001"
    for schlecht in ("runde=1&datei=../x.png", "runde=1&datei=..%2Fbefund.json", "runde=1&datei=befund.json",
                     "runde=1&datei=1.PNG", "runde=1&datei=1234.png", "runde=1&datei=", "runde=1",
                     "runde=0&datei=1.png", "runde=5&datei=1.png", "runde=..&datei=1.png", "runde=1%2F..&datei=1.png",
                     "datei=1.png"):
        assert dienst.lesen(f"{basis}&{schlecht}")[0] == 400, schlecht
    status, art, koerper = dienst.lesen(f"{basis}&runde=1&datei=1.png")
    assert status == 200 and art == "image/png" and koerper == PNG
    assert dienst.lesen(f"{basis}&runde=1&datei=9.png")[0] == 404  # gibt es nicht
    assert dienst.lesen(f"{basis}&runde=2&datei=1.png")[0] == 404  # Runde ohne Ordner
    assert dienst.lesen("/api/pruefung/bild?auftrag=../x&runde=1&datei=1.png")[0] == 400


def test_bild_ausserhalb_des_pruefordners_wird_nicht_geliefert(tmp_path: Path) -> None:
    projekt = _pruefung_auftrag()
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / "1.png").write_bytes(PNG)
    ziel = projekt / "pruefung" / "runde-3"
    try:
        ziel.symlink_to(fremd, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks nicht erlaubt")
    assert dienst.lesen("/api/pruefung/bild?auftrag=c-test-0001&runde=3&datei=1.png")[0] == 404


def test_pruefordner_als_symlink_wird_nicht_gelesen(tmp_path: Path) -> None:
    import shutil

    projekt = _pruefung_auftrag()
    fremd = tmp_path / "fremd"
    (fremd / "runde-1").mkdir(parents=True)
    (fremd / "runde-1" / "1.png").write_bytes(PNG)
    shutil.rmtree(projekt / "pruefung")
    try:
        (projekt / "pruefung").symlink_to(fremd, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks nicht erlaubt")
    assert dienst.lesen("/api/pruefung/bild?auftrag=c-test-0001&runde=1&datei=1.png")[0] == 404
    assert dienst.pruefung_lesen("c-test-0001")["runden"] == []


def test_bild_kommt_ueber_http_mit_bildtyp_und_csp(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    url, _ = laufend
    _pruefung_auftrag()
    status, koepfe, koerper = _frage(url + "/api/pruefung/bild?auftrag=c-test-0001&runde=1&datei=1.png")
    assert status == 200 and koepfe["Content-Type"] == "image/png" and koerper == PNG
    assert "img-src 'self'" in koepfe["Content-Security-Policy"] and koepfe["X-Content-Type-Options"] == "nosniff"
    status, _, _ = _frage(url + "/api/pruefung/bild?auftrag=c-test-0001&runde=1&datei=../x.png",
                          kopf={"Host": "fremd.example"})
    assert status == 403


def test_seite_baut_den_reiter_pruefung_ohne_html_und_ohne_fremde_adressen() -> None:
    ordner = Path(dienst.__file__).parent / "seite"
    skript = (ordner / "seite.js").read_text(encoding="utf-8")
    seite = (ordner / "seite.html").read_text(encoding="utf-8")
    assert 'data-reiter="pruefung"' in seite and 'id="reiter-pruefung"' in seite
    # Kein Wert des Befunds wird je zu einer Adresse: nur das Rahmen-Ziel der Vorschau und das geprüfte Bild.
    assert ".href" not in skript and "setAttribute(\"href\"" not in skript and "setAttribute('src'" not in skript
    zuweisungen = [zeile.strip() for zeile in skript.splitlines() if ".src =" in zeile or ".src=" in zeile]
    assert sorted(zuweisungen) == ["bild.src = adresse;",
                                   "if (rahmen.getAttribute(\"src\") !== eintrag.url) rahmen.src = eintrag.url;"]
    assert r"const BILD_NAME = /^[0-9]{1,3}\.png$/;" in skript


def test_neustart_in_reparatur_nennt_den_geaenderten_code() -> None:
    mit = _engine_auftrag(abnahme=GRUEN_URTEIL, pruefung={
        "zustand": "in_reparatur", "runde": 2, "satz": "",
        "runden": [{"runde": 1, "commit": "abc1234", "rote": []}, {"runde": 2, "commit": None, "rote": []}]})
    gemeldet: List[Dict[str, Any]] = []
    dienst.Aufsicht(melder=gemeldet.append).verwaiste_schliessen()
    assert "seit der letzten Abnahme durch Reparaturen geändert" in pipeline.stand(mit)["pruefung"]["satz"]
    # Die alte Abnahme gilt nicht für den reparierten Code: der Auftrag ist ungeprüft, nicht fertig.
    sicht = pipeline.stand(mit)
    assert sicht["zustand"] == pipeline.UNGEPRUEFT and sicht["pruefung"]["code_geaendert"] is True
    # Beim Test selbst (nicht in der Reparatur) steht der Hinweis nicht da.
    kennung = _engine_auftrag(auftrag_id="c-dienst-0002", abnahme=GRUEN_URTEIL,
                              pruefung={"zustand": "in_pruefung", "runde": 1, "runden": [], "satz": ""})
    dienst.Aufsicht(melder=gemeldet.append).verwaiste_schliessen()
    assert "Reparatur" not in pipeline.stand(kennung)["pruefung"]["satz"]
    assert pipeline.stand(kennung)["zustand"] == pipeline.FERTIG


def test_neustart_in_reparatur_ohne_commit_ist_trotzdem_ungeprueft() -> None:
    kennung = _engine_auftrag(abnahme=GRUEN_URTEIL, pruefung={
        "zustand": "in_reparatur", "runde": 1, "satz": "", "runden": [{"runde": 1, "commit": None, "rote": []}]})
    dienst.Aufsicht(melder=lambda e: None).verwaiste_schliessen()
    sicht = pipeline.stand(kennung)
    assert sicht["pruefung"]["zustand"] == "nicht_geprueft" and sicht["zustand"] == pipeline.UNGEPRUEFT


def test_vorschau_knopf_wird_waehrend_einer_pruefung_abgelehnt(laufend: Tuple[str, dienst.Aufsicht],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    _engine_auftrag(abnahme=GRUEN_URTEIL, pruefung={"zustand": "in_pruefung", "runde": 1, "runden": [], "satz": ""})
    aufgerufen: List[str] = []
    monkeypatch.setattr(dienst.vorschau_modul, "fuer_lauf", lambda *a, **k: aufgerufen.append("x") or {})
    status, _, koerper = _frage(url + "/seite/vorschau", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 409 and json.loads(koerper)["error"] == "vorschau"
    assert "App-Prüfung" in json.loads(koerper)["satz"] and aufgerufen == []


def test_vorschau_knopf_laeuft_wenn_keine_pruefung_aktiv_ist(laufend: Tuple[str, dienst.Aufsicht],
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    _engine_auftrag(abnahme=GRUEN_URTEIL, pruefung={"zustand": "gescheitert", "runde": 4, "runden": [], "satz": ""})
    monkeypatch.setattr(dienst.vorschau_modul, "fuer_lauf", lambda *a, **k: {"angestossen": True})
    status, _, koerper = _frage(url + "/seite/vorschau", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 202 and json.loads(koerper) == {"angestossen": True}


def test_api_auftrag_nimmt_form_space_an_und_lehnt_unbekannte_ab(laufend: Tuple[str, dienst.Aufsicht],
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    recht = {dienst.KOPF_SCHLUESSEL: SCHLUESSEL}
    status, _, roh = _frage(url + "/api/auftrag", {"aufgabe": "Notizen anlegen.", "titel": "Notizen", "form": "space"}, recht)
    koerper = json.loads(roh)
    assert status == 200 and koerper["form"] == "space" and koerper["space_kennung"] == "notizen"
    status, _, _ = _frage(url + "/api/auftrag", {"aufgabe": "Notizen.", "form": "plugin"}, recht)
    assert status == 400


def test_custom_wege_sind_ohne_schalter_zu(laufend: Tuple[str, dienst.Aufsicht], monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.delenv("CODING_CUSTOM_AN", raising=False)
    assert json.loads(_frage(url + "/api/custom")[2]) == {"an": False, "spaces": [], "plaetze": 3}
    status, _, koerper = _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 409 and "noch nicht eingeschaltet" in json.loads(koerper)["satz"]


def test_befoerdern_ueber_die_seite_gibt_202_und_ruft_den_ablauf(laufend: Tuple[str, dienst.Aufsicht],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    gerufen: List[str] = []
    monkeypatch.setattr(dienst.custom_space, "befoerdern",
                        lambda auftrag, **kw: gerufen.append(auftrag) or {"kennung": "notizen", "zustand": "wird_befoerdert"})
    status, _, koerper = _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 202 and gerufen == ["c-dienst-0009"] and json.loads(koerper)["zustand"] == "wird_befoerdert"


def test_entfernen_ueber_die_seite_gibt_202_und_ruft_den_ablauf(laufend: Tuple[str, dienst.Aufsicht],
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    gerufen: List[str] = []
    monkeypatch.setattr(dienst.custom_space, "entfernen",
                        lambda kennung, **kw: gerufen.append(kennung) or {"kennung": kennung, "zustand": "wird_entfernt"})
    status, _, koerper = _frage(url + "/seite/custom/entfernen", {"kennung": "notizen"}, _seite(url))
    assert status == 202 and gerufen == ["notizen"] and json.loads(koerper)["zustand"] == "wird_entfernt"


def test_befoerdern_ohne_seitenkopf_wird_abgelehnt(laufend: Tuple[str, dienst.Aufsicht],
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setattr(dienst.custom_space, "befoerdern", lambda auftrag, **kw: pytest.fail("darf nicht laufen"))
    assert _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"})[0] == 403


@pytest.mark.parametrize("weg,angaben,name", [("/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, "befoerdern"),
                                               ("/seite/custom/entfernen", {"kennung": "notizen"}, "entfernen")])
def test_unerwarteter_fehler_auf_den_custom_wegen_ist_ein_satz(laufend: Tuple[str, dienst.Aufsicht],
                                                               monkeypatch: pytest.MonkeyPatch,
                                                               caplog: pytest.LogCaptureFixture,
                                                               weg: str, angaben: Dict[str, Any], name: str) -> None:
    url, _ = laufend

    def kaputt(_wert: str, **_kw: Any) -> Dict[str, Any]:
        raise KeyError("geheim-123")

    monkeypatch.setattr(dienst.custom_space, name, kaputt)
    with caplog.at_level("WARNING"):
        status, _, koerper = _frage(url + weg, angaben, _seite(url))
    assert status == 500
    assert json.loads(koerper) == {"error": "custom", "satz": "Das hat nicht geklappt. Bitte noch einmal versuchen."}
    assert "KeyError" in caplog.text and "geheim-123" not in caplog.text


def test_entfernen_ohne_seitenkopf_wird_abgelehnt(laufend: Tuple[str, dienst.Aufsicht],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setattr(dienst.custom_space, "entfernen", lambda kennung: pytest.fail("darf nicht laufen"))
    assert _frage(url + "/seite/custom/entfernen", {"kennung": "notizen"})[0] == 403


def test_api_custom_mit_schalter_zeigt_die_eintraege(laufend: Tuple[str, dienst.Aufsicht], tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    dienst.custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft", marke="v1",
                                url="http://100.64.0.1:6201/")
    status, _, koerper = _frage(url + "/api/custom")
    antwort = json.loads(koerper)
    assert status == 200 and antwort["an"] is True and antwort["plaetze"] == 3
    assert [(e["kennung"], e["zustand"], e["marke"]) for e in antwort["spaces"]] == [("notizen", "laeuft", "v1")]


def test_sicht_zeigt_befoerderbar_nur_fuer_space_auftraege(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    ohne = _engine_auftrag(abnahme=GRUEN_URTEIL)
    mit = _engine_auftrag(auftrag_id="c-dienst-0010", abnahme=GRUEN_URTEIL, form="space", space_kennung="notizen",
                          pruefung={"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""})
    assert pipeline.stand(ohne)["befoerderbar"] is None
    assert pipeline.stand(mit)["befoerderbar"] == {"ja": True, "satz": None}


def test_sicht_ohne_schalter_hat_kein_befoerderbar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN", raising=False)
    mit = _engine_auftrag(auftrag_id="c-dienst-0011", abnahme=GRUEN_URTEIL, form="space", space_kennung="notizen")
    assert pipeline.stand(mit)["befoerderbar"] is None


def test_seite_hat_den_knopf_und_setzt_keine_fremde_adresse() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    assert "Als eigenen Space übernehmen" in skript and "/seite/custom/befoerdern" in skript
    assert "/seite/custom/entfernen" in skript and "await fragen(" in skript
    assert ".href" not in skript            # die Adresse des Space erscheint als Text, nie als Link aus Daten
    assert skript.count(".src") == 2        # nur Vorschaubild und Vorschaurahmen, keine neue Quelle aus Daten
    # F5: laufender Eintrag zeigt Marke und Satz, die letzte Meldung eines Klicks bleibt sichtbar,
    # "Space entfernen" auch fuer gescheiterte Eintraege, beide Werte von neue_fassung gelten als in Arbeit.
    assert '"Dein Space läuft. Nach einem Neustart der App erscheint er dort."' in skript
    assert '"Fassung " + eintrag.marke' in skript
    assert 'const NEUE_FASSUNG_IN_ARBEIT = ["wird_befoerdert", "wird_gestartet"];' in skript
    assert 'entfernen.hidden = !((zustand === "laeuft" && !neu) || zustand === "gescheitert");' in skript
    assert "if (customMeldung.auftrag === stand.auftrag && customMeldung.satz)" in skript
    assert "textContent" in skript and "createTextNode" in skript
    # F6: eine neue Fassung ersetzt den laufenden Space erst nach einem ausdruecklichen Ja.
    assert '"Neue Fassung übernehmen"' in skript and '"Als eigenen Space übernehmen"' in skript
    assert ('"„" + titel + "“ läuft schon als eigener Space (Fassung " + marke + "). Durch die neue Fassung '
            'ersetzen? Seine Daten bleiben erhalten."') in skript
    assert '{ warnung: "Achtung: Der laufende Space stammt aus einem anderen Auftrag." }' in skript


def test_seite_sagt_wenn_die_vorschau_einen_anderen_lauf_zeigt() -> None:
    import shutil
    import subprocess

    ordner = Path(dienst.__file__).parent / "seite"
    skript = (ordner / "seite.js").read_text(encoding="utf-8")
    assert 'id="vorschau-fremd"' in (ordner / "seite.html").read_text(encoding="utf-8")
    assert 'fremdHinweis(vorschau, gewaehlt, gewaehltZustand, gewaehltTitel)' in skript
    node = shutil.which("node")
    if not node:
        pytest.skip("node fehlt; die Funktion laesst sich nicht ausfuehren")
    anfang = skript.index("function fremdHinweis(")
    funktion = skript[anfang:skript.index("\nfunction zeigeStartKnopf()", anfang)]
    probe = funktion + """
const v = { laeuft: true, auftrag: { id: "c-1", titel: "Alte App" } };
const faelle = [
  fremdHinweis(v, "c-1", "fertig", "Alte App"),
  fremdHinweis(v, null, null, ""),
  fremdHinweis({ laeuft: false, auftrag: null }, "c-2", "laeuft", "Neue App"),
  fremdHinweis(null, "c-2", "laeuft", "Neue App"),
  fremdHinweis(v, "c-2", "laeuft", "Neue App"),
  fremdHinweis(v, "c-2", "fertig", "Neue App"),
  fremdHinweis(v, "c-2", "fehlgeschlagen", ""),
  fremdHinweis(v, "c-2", "laeuft", "Alte App"),
];
process.stdout.write(JSON.stringify(faelle));
"""
    lauf = subprocess.run([node, "-e", probe], capture_output=True, timeout=30)
    assert lauf.returncode == 0, lauf.stderr.decode("utf-8", "replace")
    gleich, ohne_wahl, vorschau_aus, vorschau_fehlt, baut, fertig, gescheitert, gleicher_titel = json.loads(lauf.stdout.decode("utf-8"))
    assert gleich == ohne_wahl == vorschau_aus == vorschau_fehlt == ""
    for satz in (baut, fertig, gescheitert):
        assert satz.startswith("Die Vorschau zeigt gerade „Alte App“, nicht den gewählten Lauf.")
    assert "„Neue App“ wird noch gebaut und geprüft" in baut and "App-Test" in baut
    assert "Der Knopf darunter holt „Neue App“ in die Vorschau." in fertig
    assert "Der gewählte Lauf ist nicht als fertig abgeschlossen" in gescheitert
    assert gleicher_titel.startswith("Die Vorschau zeigt gerade einen anderen Lauf von „Alte App“, nicht den gewählten Lauf.")
    # Der Rahmen neben dem Lauf zeigt nie die App eines anderen Laufs; er folgt Wahl und Vorschau.
    seiten = skript[skript.index("function zeigeSeitenRahmen()"):skript.index("function zeigeAnsicht(")]
    assert 'ansicht !== "vorschau" && !fremd' in seiten
    assert skript.count("zeigeSeitenRahmen();") == 2  # beim Wechsel der Ansicht und bei jedem neuen Stand


@pytest.mark.parametrize("weg,angaben,name", [("/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, "befoerdern"),
                                               ("/seite/custom/entfernen", {"kennung": "notizen"}, "entfernen")])
def test_oserror_auf_den_custom_wegen_ist_ein_satz_ohne_pfad(laufend: Tuple[str, dienst.Aufsicht],
                                                             monkeypatch: pytest.MonkeyPatch,
                                                             weg: str, angaben: Dict[str, Any], name: str) -> None:
    url, _ = laufend

    def gesperrt(_wert: str) -> Dict[str, Any]:
        raise PermissionError(13, "gesperrt", "C:/geheimer/pfad/custom-spaces.json")

    monkeypatch.setattr(dienst.custom_space, name, gesperrt)
    status, _, koerper = _frage(url + weg, angaben, _seite(url))
    assert status == 500 and "geheimer" not in koerper.decode("utf-8")
    assert json.loads(koerper)["satz"] == dienst.SATZ_CUSTOM_FEHLER


# ── Pruefung nachholen (App-Test ohne neuen Bau) ──────────────────────────────────────────────────────────

NICHT_GEPRUEFT = {"zustand": "nicht_geprueft", "runde": 1, "runden": [], "satz": "Sandbox liess sich nicht setzen."}


def _nachholbar(auftrag_id: str = "c-dienst-0001", **felder: Any) -> str:
    return _engine_auftrag(auftrag_id, abnahme=GRUEN_URTEIL, pruefung=dict(NICHT_GEPRUEFT), **felder)


def _mit_schleife(monkeypatch: pytest.MonkeyPatch, aufrufe: List[str], halt: Optional[threading.Event] = None,
                  autotest: bool = True) -> dienst.Aufsicht:
    monkeypatch.setattr(dienst.vorschau_modul, "autotest_an", lambda: autotest)

    def schleife(i: str, u: Dict[str, Any]) -> None:
        aufrufe.append(f"schleife:{i}:{u['satz']}:{aufsicht.lage().get('pruefung')}")
        if halt is not None:
            halt.wait(10)

    aufsicht = dienst.Aufsicht(abnahme=lambda auftrag: pytest.fail("keine neue Abnahme"), pruefschleife=schleife)
    return aufsicht


def test_nachholen_startet_die_schleife_mit_dem_gespeicherten_urteil_ohne_bau(monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe: List[str] = []
    halt = threading.Event()
    aufsicht = _mit_schleife(monkeypatch, aufrufe, halt)
    kennung = _nachholbar()

    assert aufsicht.nachholen(kennung) == {"auftrag": kennung, "nachholen": "gestartet"}
    _warte(aufsicht, lambda: bool(aufrufe))
    # Solange die Schleife laeuft, belegt sie den Abnahme-Platz: kein Erzeuger, kein zweites Nachholen.
    assert aufsicht.lage()["pruefung"] == kennung and aufsicht.lage()["abnahme"] == kennung
    with pytest.raises(pipeline.PipelineFehler, match="beschaeftigt"):
        aufsicht.nachholen(kennung)
    halt.set()
    _warte(aufsicht, lambda: "abnahme" not in aufsicht.lage() and "pruefung" not in aufsicht.lage())
    assert aufrufe == [f"schleife:{kennung}:bestanden:{kennung}"]


@pytest.mark.parametrize("felder, grund", [
    ({"pruefung": {"zustand": "gescheitert", "runde": 4, "runden": [], "satz": "rot"}}, "nicht_geprueft"),
    ({"pruefung": {"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""}}, "nicht_geprueft"),
    ({"pruefung": {**NICHT_GEPRUEFT, "code_geaendert": True}}, "geändert"),
    ({"abnahme": {**GRUEN_URTEIL, "zustand": "fehlgeschlagen", "allgemein": "rot"}}, "Abnahme"),
])
def test_nachholen_nur_fuer_fertige_ungetestete_auftraege(monkeypatch: pytest.MonkeyPatch, felder: Dict[str, Any],
                                                          grund: str) -> None:
    aufrufe: List[str] = []
    aufsicht = _mit_schleife(monkeypatch, aufrufe)
    daten = {"abnahme": GRUEN_URTEIL, "pruefung": dict(NICHT_GEPRUEFT), **felder}
    kennung = _engine_auftrag(**daten)
    with pytest.raises(pipeline.PipelineFehler, match=grund):
        aufsicht.nachholen(kennung)
    assert aufrufe == [] and "pruefung" not in aufsicht.lage()


def test_nachholen_ohne_autotest_unbekannt_oder_ohne_kennung(monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe: List[str] = []
    kennung = _nachholbar()
    with pytest.raises(pipeline.PipelineFehler, match="Autotest"):
        _mit_schleife(monkeypatch, aufrufe, autotest=False).nachholen(kennung)
    aufsicht = _mit_schleife(monkeypatch, aufrufe)
    with pytest.raises(pipeline.PipelineFehler, match="gibt es nicht"):
        aufsicht.nachholen("c-gibt-es-nicht")
    for falsch in (None, "", 7):
        with pytest.raises(pipeline.PipelineFehler, match="auftrag"):
            aufsicht.nachholen(falsch)
    assert aufrufe == []


def test_nachholen_wartet_nicht_neben_einem_bau(monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe: List[str] = []
    kennung = _nachholbar()
    aufsicht = _mit_schleife(monkeypatch, aufrufe)
    aufsicht._reihe.append("c-anderer")
    with pytest.raises(pipeline.PipelineFehler, match="beschaeftigt"):
        aufsicht.nachholen(kennung)
    assert aufrufe == []


def test_api_nachholen_nur_mit_schluessel_und_mit_klarer_ablehnung(laufend: Tuple[str, dienst.Aufsicht],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    url, aufsicht = laufend
    gerufen: List[Any] = []
    monkeypatch.setattr(aufsicht, "nachholen",
                        lambda k, org=None: gerufen.append(k) or {"auftrag": k, "nachholen": "gestartet"})
    weg = url + "/api/pruefung/nachholen"
    assert _frage(weg, {"auftrag": "c-x"})[0] == 403  # ohne gesetzten Schluessel aus
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", SCHLUESSEL)
    assert _frage(weg, {"auftrag": "c-x"}, {dienst.KOPF_SCHLUESSEL: "falsch"})[0] == 401
    status, _, roh = _frage(weg, {"auftrag": "c-x"}, {dienst.KOPF_SCHLUESSEL: SCHLUESSEL})
    assert status == 202 and json.loads(roh) == {"auftrag": "c-x", "nachholen": "gestartet"} and gerufen == ["c-x"]

    def lehnt_ab(k: Any, org: Any = None) -> Dict[str, Any]:
        raise pipeline.PipelineFehler("Der Dienst ist beschaeftigt")

    monkeypatch.setattr(aufsicht, "nachholen", lehnt_ab)
    status, _, roh = _frage(weg, {"auftrag": "c-x"}, {dienst.KOPF_SCHLUESSEL: SCHLUESSEL})
    assert status == 400 and "beschaeftigt" in json.loads(roh)["error"]


def _space_auftrag(auftrag_id: str, mit_agent: bool) -> str:
    kennung = _engine_auftrag(auftrag_id=auftrag_id, abnahme=GRUEN_URTEIL, form="space", space_kennung="notizen",
                              pruefung={"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""})
    if mit_agent:
        out = pipeline.arbeitswurzel() / auftrag_id / "out"
        (out / "space.vertrag.json").write_text(json.dumps({
            "id": "notizen", "description": "Notizen", "prefixes": ["custom.notizen."],
            "capabilities": [
                {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen"},
                {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen"}]}),
            encoding="utf-8")
        (out / "space.agent.json").write_text(json.dumps({"name": "Notizen", "auftrag": "Hilft bei Notizen."}),
                                              encoding="utf-8")
    return kennung


def test_custom_stand_hat_agent_vorschau_und_fingerabdruck(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    mit = _space_auftrag("c-dienst-0020", True)
    sicht = pipeline.stand(mit)
    assert sicht["agent_vorschau"] == {"name": "Notizen", "auftrag": "Hilft bei Notizen.", "werkzeuge": [
        {"name": "liste", "schreibt": False, "beschreibung": "GET /api/notizen"},
        {"name": "anlegen", "schreibt": True, "beschreibung": "POST /api/notizen"}]}
    ziel = pipeline.arbeitswurzel() / "c-dienst-0020" / "out"
    assert sicht["agent_fingerabdruck"] == dienst.custom_space.space_form.agent_fingerabdruck(ziel)
    ohne = pipeline.stand(_space_auftrag("c-dienst-0021", False))
    assert ohne["agent_vorschau"] is None and ohne["agent_fingerabdruck"] is None
    assert "agent_vorschau" not in pipeline.stand(_engine_auftrag(auftrag_id="c-dienst-0022", abnahme=GRUEN_URTEIL))


def test_befoerdern_reicht_den_fingerabdruck_durch(laufend: Tuple[str, dienst.Aufsicht],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    url, _ = laufend
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    gerufen: List[Any] = []
    monkeypatch.setattr(dienst.custom_space, "befoerdern",
                        lambda auftrag, **kw: gerufen.append((auftrag, kw.get("agent_fingerabdruck"))) or {"kennung": "n"})
    _frage(url + "/seite/custom/befoerdern", {"auftrag": "a", "agent_fingerabdruck": "ab12"}, _seite(url))
    _frage(url + "/seite/custom/befoerdern", {"auftrag": "b", "agent_fingerabdruck": 5}, _seite(url))
    _frage(url + "/seite/custom/befoerdern", {"auftrag": "c"}, _seite(url))
    assert gerufen == [("a", "ab12"), ("b", None), ("c", None)]


def test_seite_bestaetigt_die_agenten_beschreibung() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    assert "agent_fingerabdruck" in skript and '" (schreibt)"' in skript
    assert "Die Agenten-Datei ist nicht gültig; der Space läuft ohne Agent. Übernehmen?" in skript
    assert "kurz(vorschau.auftrag, 400)" in skript and "Number.isFinite(g.treffer)" in skript
    assert "kurz(w.beschreibung, 80)" in skript   # je Werkzeug die kurze Beschreibung aus dem Vertrag
    assert "anbindung.satz" in skript and "Gehirn: frei" in skript and "Gehirn: nicht frei (" in skript


def test_ungueltige_agenten_datei_gibt_fingerabdruck_ohne_vorschau(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    kennung = _space_auftrag("c-dienst-0023", True)
    (pipeline.arbeitswurzel() / "c-dienst-0023" / "out" / "space.agent.json").write_text("{kaputt", encoding="utf-8")
    sicht = pipeline.stand(kennung)
    assert sicht["agent_vorschau"] is None and isinstance(sicht["agent_fingerabdruck"], str)


def test_vorschau_scheitert_der_fingerabdruck_bleibt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    kennung = _space_auftrag("c-dienst-0024", True)
    ziel = pipeline.arbeitswurzel() / "c-dienst-0024" / "out"

    def kaputt(*a: Any, **k: Any) -> Any:
        raise RuntimeError("x")

    monkeypatch.setattr(dienst.custom_space.space_form, "agent_vorschau", kaputt)
    sicht = pipeline.stand(kennung)
    assert sicht["agent_vorschau"] is None
    assert sicht["agent_fingerabdruck"] == dienst.custom_space.space_form.agent_fingerabdruck(ziel)


def test_seite_fragt_im_dokument_und_abbrechen_ist_die_vorgabe() -> None:
    # Die App zeigte confirm() nicht; Klicks in der App kamen nie an. Die Seite fragt deshalb mit einem <dialog>.
    ordner = Path(dienst.__file__).parent / "seite"
    skript = (ordner / "seite.js").read_text(encoding="utf-8")
    seite = (ordner / "seite.html").read_text(encoding="utf-8")
    assert re.search(r"\b(?:window\.)?(?:confirm|alert|prompt)\(\s*[^)\s]", skript) is None
    assert skript.count("await fragen(") == 5      # neue Fassung, Agent, ungueltige Agenten-Datei, erstes Mal, Entfernen
    dialog = seite[seite.index('<dialog id="frage"'):seite.index("</dialog>")]
    nein, ja = dialog.index('id="frage-nein"'), dialog.index('id="frage-ja"')
    assert nein < ja and "autofocus" in dialog[nein:ja] and ">Abbrechen<" in dialog[nein:ja]
    assert 'value="nein"' in dialog and 'value="ja"' in dialog and 'method="dialog"' in dialog
    # Nur "ja" bestaetigt; Escape und Abbrechen ergeben false; der Agent erscheint mit Name, Auftrag, Werkzeugen.
    fragen = skript[skript.index("function fragen("):skript.index("const kurz =")]
    assert 'dialog.returnValue === "ja"' in fragen and 'dialog.returnValue = ""' in fragen
    assert "innerHTML" not in fragen and "textContent" in fragen
    assert all(teil in skript for teil in ('stark: "Name:"', 'stark: "Auftrag:"', 'stark: "Werkzeuge:"', '" (schreibt)"'))


def test_seite_zeigt_das_nachholen_und_fragt_weiter_nach() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    assert "function nachholenOffen(e)" in skript and "e.nachholen.aufgegeben === false" in skript
    assert "|| nachholenOffen(e)" in skript          # zaehlt fuer customInArbeit: die Seite laedt weiter nach
    assert "zeilen.push(eintrag.nachholen.satz)" in skript
    assert "innerHTML" not in skript


def test_dienst_startet_die_nachhol_wache() -> None:
    quelle = Path(dienst.__file__).read_text(encoding="utf-8")
    assert "target=custom_space.nachholen_wache" in quelle and 'name="custom-nachholen"' in quelle


# --- Neue Fassung: die offene Seite laedt sich selbst neu; Klicks verschwinden nie still ----------

def test_api_dienst_nennt_start_und_stand_der_seite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    status, art, koerper = dienst.lesen("/api/dienst")
    daten = json.loads(koerper)
    assert status == 200 and "json" in art
    assert daten == {"start": dienst.DIENST_START, "seite": dienst.seiten_stand()}
    assert len(daten["seite"]) == 16 and daten["start"] != dienst.SEITEN_ZUFALL   # nie der Zufall fuer POSTs
    assert dienst.SEITEN_ZUFALL not in koerper.decode("utf-8")
    # Aendert sich eine Seitendatei, aendert sich der Stand; fehlt eine, ist er leer.
    ordner = tmp_path / "seite"
    ordner.mkdir()
    for name, _art in dienst.STATISCH.values():
        (ordner / name).write_bytes(b"a")
    monkeypatch.setattr(dienst, "ORDNER", tmp_path)
    vorher = dienst.seiten_stand()
    (ordner / "seite.js").write_bytes(b"b")
    assert dienst.seiten_stand() not in ("", vorher)
    (ordner / "seite.css").unlink()
    assert dienst.seiten_stand() == ""


def test_seite_laedt_bei_neuem_dienst_selbst_neu_aber_nicht_mitten_im_tun() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    assert 'holen("/api/dienst")' in skript and "location.reload()" in skript
    assert "if (await pruefeDienst()) return;" in skript
    # nie bei offener Frage, beim Tippen oder mit einem Klick unterwegs
    assert "frage && frage.open" in skript and "klicksUnterwegs === 0" in skript and "!tipptGerade()" in skript
    assert '"INPUT", "TEXTAREA", "SELECT", "VM-CHAT"' in skript
    seite = (Path(dienst.__file__).parent / "seite" / "seite.html").read_text(encoding="utf-8")
    assert '<p id="seite-hinweis" class="verbindung" role="alert" hidden></p>' in seite


def test_seite_zeigt_jeden_gescheiterten_klick() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    teil = skript[skript.index("async function sendeSeite("):]
    teil = teil[:teil.index("\n}\n")]
    # wirft nie: Netzfehler, kaputte Antwort und Ablehnung ergeben je einen Satz
    assert "Der Klick ist nicht angekommen" in teil and "Der Dienst hat den Klick abgelehnt (Status " in teil
    assert "await antwort.json()" in teil and "inhalt = {}" in teil
    assert 'inhalt.error === "nur_von_der_eigenen_seite"' in teil and "neuLadenOffen = true" in teil
    assert "klicksUnterwegs -= 1" in teil and "finally" in teil
    # ohne <dialog> keine stille Ablehnung
    assert "Die Bestätigung lässt sich hier nicht anzeigen." in skript


def test_alte_seite_wird_als_fremde_seite_abgelehnt(laufend: Tuple[str, dienst.Aufsicht]) -> None:
    """Nach einem Neustart hat eine offene Seite den alten Zufall: der Dienst lehnt mit dem Fehler ab, an dem
    die Seite erkennt, dass sie neu laden muss."""
    url, _ = laufend
    kopf = dict(_seite(url), **{dienst.KOPF_SEITE: "alter-zufall"})
    status, _koepfe, koerper = _frage(url + "/seite/custom/befoerdern", {"auftrag": "c"}, kopf)
    assert status == 403 and json.loads(koerper) == {"error": "nur_von_der_eigenen_seite"}

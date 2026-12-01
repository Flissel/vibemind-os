"""Knoepfe der Seite: Adressen, Antwort, Rahmen-Erlaubnis."""

from __future__ import annotations

import socket

from spaces.coding import dienst, oberflaechen


def test_nur_die_vorschau_ist_ein_rahmen(monkeypatch) -> None:
    monkeypatch.delenv("CODING_OBERFLAECHE_VORSCHAU", raising=False)
    namen = [e["name"] for e in oberflaechen.adressen()]
    # Vibe-Coder und Engine sind keine Rahmen auf :5180 mehr (P6 a); die fremde Oberflaeche ist nicht eingebunden.
    assert namen == ["vorschau"]
    assert oberflaechen.adressen()[0]["url"].startswith("http://localhost:6090/vnc_lite.html")
    assert "5180" not in oberflaechen.rahmen_quellen()


def test_nur_lokale_adressen(monkeypatch) -> None:
    monkeypatch.setenv("CODING_OBERFLAECHE_VORSCHAU", "http://127.0.0.1:6099/vnc.html")
    assert oberflaechen.adressen()[0]["url"] == "http://127.0.0.1:6099/vnc.html"
    monkeypatch.setenv("CODING_OBERFLAECHE_VORSCHAU", "https://fremd.example:443/")
    assert oberflaechen.adressen()[0]["url"].startswith("http://localhost:6090/")
    assert "fremd.example" not in oberflaechen.rahmen_quellen()


def _lauscher(verhalten: str):
    """Ein lokaler Port, der stumm bleibt, sofort schliesst (wie der Tunnel ohne noVNC) oder HTTP antwortet."""
    import threading

    lauscher = socket.socket()
    lauscher.bind(("127.0.0.1", 0))
    lauscher.listen(4)
    lauscher.settimeout(5)
    pfade = []

    def _los() -> None:
        try:
            while True:
                verbindung, _ = lauscher.accept()
                with verbindung:
                    if verhalten == "schliesst":
                        continue
                    anfrage = verbindung.recv(4096).decode("latin-1")
                    pfade.append(anfrage.split(" ")[1] if " " in anfrage else "")
                    if verhalten == "stumm":
                        threading.Event().wait(3)
                        continue
                    status, koerper = ("200 OK", b"<html>vnc</html>") if verhalten == "seite" else ("404 Not Found", b"x")
                    verbindung.sendall(f"HTTP/1.1 {status}\r\nContent-Length: {len(koerper)}\r\n"
                                       "Connection: close\r\n\r\n".encode("latin-1") + koerper)
        except OSError:
            pass

    threading.Thread(target=_los, daemon=True).start()
    return lauscher, pfade


def test_antwortet_erst_wenn_die_seite_wirklich_kommt() -> None:
    for verhalten, erwartet in (("schliesst", False), ("stumm", False), ("fehlt", False), ("seite", True)):
        lauscher, pfade = _lauscher(verhalten)
        port = lauscher.getsockname()[1]
        try:
            url = f"http://127.0.0.1:{port}/vnc_lite.html?scale=true"
            assert oberflaechen.antwortet(url, lesen=0.5) is erwartet, verhalten
            if verhalten in ("seite", "fehlt"):
                assert pfade == ["/vnc_lite.html?scale=true"]
        finally:
            lauscher.close()
    assert oberflaechen.antwortet(f"http://127.0.0.1:{port}/") is False  # geschlossen
    assert oberflaechen.antwortet("http://fremd.example:80/") is False


def test_api_liefert_stand(monkeypatch) -> None:
    monkeypatch.delenv("CODING_OBERFLAECHE_VORSCHAU", raising=False)
    monkeypatch.setattr(oberflaechen, "antwortet", lambda url, warten=0.3: False)
    status, art, koerper = dienst.lesen("/api/oberflaechen")
    assert status == 200 and art.startswith("application/json")
    import json
    daten = {e["name"]: e for e in json.loads(koerper)}
    assert daten["vorschau"]["laeuft"] is False and daten["vorschau"]["satz_aus"] == oberflaechen.KEINE
    assert daten["vorschau"]["hinweis"] and daten["vorschau"]["auftrag"] is None
    assert set(daten) == {"vorschau"}


def _sandbox(monkeypatch, ordner, laeuft=True) -> None:
    monkeypatch.setattr(oberflaechen, "antwortet", lambda url, warten=0.3: True)
    monkeypatch.setattr(oberflaechen.vorschau, "lage",
                        lambda: {"laeuft": laeuft, "gesund": "healthy", "ordner": str(ordner) if ordner else None})


def _auftrag(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    from spaces.coding import pipeline
    out = pipeline.arbeitswurzel() / "c-test-0001" / "out"
    out.mkdir(parents=True)
    pipeline.auftragsordner().mkdir(parents=True, exist_ok=True)
    (pipeline.auftragsordner() / "c-test-0001.json").write_text(json.dumps({
        "id": "c-test-0001", "art": "engine", "titel": "Rechner reparieren", "angelegt": 1.0, "zustand": "fertig",
        "projektordner": str(out.parent), "zielordner": str(out), "pakete": []}), encoding="utf-8")
    return out


def test_vorschau_eines_bekannten_laufs_nennt_ihn(tmp_path, monkeypatch) -> None:
    out = _auftrag(tmp_path, monkeypatch)
    _sandbox(monkeypatch, out)
    eintrag = oberflaechen.stand()[0]
    assert eintrag["laeuft"] is True and eintrag["auftrag"] == {"id": "c-test-0001", "titel": "Rechner reparieren"}
    assert "vnc_lite.html" in eintrag["url"] and "vnc.html" not in eintrag["url"]


def test_sandbox_mit_fremdem_ordner_ist_keine_vorschau(tmp_path, monkeypatch) -> None:
    _auftrag(tmp_path, monkeypatch)
    _sandbox(monkeypatch, tmp_path / "pytest-rest" / "out")
    eintrag = oberflaechen.stand()[0]
    assert eintrag["laeuft"] is False and eintrag["auftrag"] is None
    assert "keine App eines Laufs" in eintrag["hinweis"]


def test_ohne_laufende_sandbox_karte_mit_hinweis(tmp_path, monkeypatch) -> None:
    _auftrag(tmp_path, monkeypatch)
    _sandbox(monkeypatch, None, laeuft=False)
    eintrag = oberflaechen.stand()[0]
    assert eintrag["laeuft"] is False and eintrag["satz_aus"] == "Gerade läuft keine Vorschau."
    assert "Autostart" in eintrag["hinweis"]
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "1")
    assert "Abnahme besteht" in oberflaechen.stand()[0]["hinweis"]


def test_auf_der_vm_bleibt_der_rahmen_lokal_und_der_tunnel_heilt_sich(tmp_path, monkeypatch) -> None:
    from spaces.coding import vorschau

    monkeypatch.delenv("CODING_OBERFLAECHE_VORSCHAU", raising=False)
    monkeypatch.delenv("CODING_VORSCHAU_VNC_PORT", raising=False)
    monkeypatch.setenv("CODING_VORSCHAU_VM", "vm-test")
    # Der Tunnel endet am PC: Rahmen und CSP bleiben bei localhost, keine Adresse der VM.
    assert oberflaechen.adressen()[0]["url"] == "http://localhost:6090/vnc_lite.html?scale=true"
    assert oberflaechen.rahmen_quellen() == "http://localhost:6090"
    assert oberflaechen._lokal("http://100.100.12.34:6090/") is None  # erfunden; nie ein Rahmen
    # Antwortet nichts, zieht die Seite den Tunnel nach; ohne Sandbox stoppt sie ihn.
    gerufen = []
    monkeypatch.setattr(vorschau, "tunnel_nachziehen", lambda: gerufen.append("nachziehen") or False)
    monkeypatch.setattr(vorschau, "tunnel_stoppen", lambda: gerufen.append("stopp"))
    monkeypatch.setattr(vorschau, "tunnel_laeuft", lambda: True)
    monkeypatch.setattr(oberflaechen, "antwortet", lambda url, warten=0.3: False)
    assert oberflaechen.stand()[0]["laeuft"] is False and gerufen == ["nachziehen"]
    _auftrag(tmp_path, monkeypatch)
    _sandbox(monkeypatch, None, laeuft=False)
    assert oberflaechen.stand()[0]["laeuft"] is False and gerufen == ["nachziehen", "stopp"]
    vorschau.letzter_versuch.clear()
    vorschau.letzter_versuch.update({"gestartet": False, "grund": "Port 6090 am PC ist schon belegt"})
    try:
        assert "Port 6090 am PC ist schon belegt" in oberflaechen._wann()
    finally:
        vorschau.letzter_versuch.clear()


def test_karte_warnt_waehrend_pruefung(tmp_path, monkeypatch) -> None:
    import json

    from spaces.coding import pipeline

    out = _auftrag(tmp_path, monkeypatch)
    _sandbox(monkeypatch, out)
    pfad = pipeline.auftragsordner() / "c-test-0001.json"
    daten = json.loads(pfad.read_text(encoding="utf-8"))

    assert oberflaechen.stand()[0]["hinweis"] is None  # ohne Pruefung: unveraendert
    for zustand, warnt in (("in_pruefung", True), ("wartet_auf_sandbox", False), ("in_reparatur", False),
                           ("fertig_zum_testen", False)):
        pfad.write_text(json.dumps({**daten, "pruefung": {"zustand": zustand, "runde": 1, "runden": [], "satz": ""}}),
                        encoding="utf-8")
        eintrag = oberflaechen.stand()[0]
        assert eintrag["laeuft"] is True, zustand
        assert ("Bitte nicht klicken" in (eintrag["hinweis"] or "")) is warnt, zustand
    pfad.write_text(json.dumps({**daten, "pruefung": {"zustand": "in_pruefung", "runde": 1, "runden": [], "satz": ""}}),
                    encoding="utf-8")
    assert oberflaechen.stand()[0]["hinweis"] == "Der App-Tester bedient die App gerade. Bitte nicht klicken."

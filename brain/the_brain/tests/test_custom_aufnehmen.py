"""Custom Space aufnehmen und entfernen (Stufe 6): die Auswertung der Prüffälle und die zwei Wege.

Alle Namen, Adressen und Sätze sind erfunden. Einbetter ist ein Wortbeutel, kein Netz außer 127.0.0.1-TestClient.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import threading
from collections import OrderedDict
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402
from core import weiche as w  # noqa: E402
from tests.test_weiche import KARTEN, Wortbeutel, _schalter  # noqa: E402,F401  (_schalter: autouse)
from web.routers import routing  # noqa: E402

HOST = "198.51.100.7"
KENNUNG = "reisekasse"
PFAD_A, PFAD_E = "/api/cortex/custom/aufnehmen", "/api/cortex/custom/entfernen"
JSON_KOPF = {"Content-Type": "application/json"}

LISTE = [f"zeige die ausgaben der reisekasse nummer {i}" for i in range(3)]
EINTRAGEN = [f"buche einen betrag auf die reisekasse konto{i}" for i in range(3)]


def _eintrag(prueffaelle, gegenbeispiele=None):
    return {"gehirn": [{
        "id": "custom.reisekasse", "kennung": KENNUNG, "prefix": "custom.reisekasse.",
        "basis": f"http://{HOST}:6201",
        "capabilities": [
            {"name": "custom.reisekasse.liste", "writes": False, "methode": "GET", "pfad": "/api/ausgaben",
             "parameter": []},
            {"name": "custom.reisekasse.eintragen", "writes": True, "methode": "POST", "pfad": "/api/ausgaben",
             "parameter": []},
        ],
        "agent": {
            "name": "Reisekasse-Helfer", "agent_name": "space-reisekasse",
            "agent_id": "00000000-0000-0000-0000-000000000000",
            "werkzeuge": [
                {"name": "liste", "voller_name": "mcp_custom_reisekasse_liste", "schreibt": False,
                 "beschreibung": "Zeigt Ausgaben.", "parameter": []},
                {"name": "eintragen", "voller_name": "mcp_custom_reisekasse_eintragen", "schreibt": True,
                 "beschreibung": "Bucht einen Betrag.", "parameter": []},
            ],
        },
        "beispielsaetze": {"liste": LISTE, "eintragen": EINTRAGEN},
        "gegenbeispiele": gegenbeispiele if gegenbeispiele is not None else ["wie wird das wetter an tag 7"],
        "prueffaelle": [{"satz": s, "werkzeug": wz} for s, wz in prueffaelle],
    }]}


GUT = [(LISTE[0], "liste"), (LISTE[1], "liste"), (EINTRAGEN[0], "eintragen"), (EINTRAGEN[1], "eintragen")]


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    zusatz, freigabe = tmp_path / "custom-spaces.json", tmp_path / "custom_freigabe.json"
    monkeypatch.setenv(cs.DATEI_ENV, str(zusatz))
    monkeypatch.setenv(cs.HOST_ENV, HOST)
    monkeypatch.setenv(cs.FREIGABE_ENV, str(freigabe))
    monkeypatch.setattr(cs, "_im_container", lambda: True)
    cs.laden(neu=True)
    weiche = w.custom_weiche()
    monkeypatch.setattr(weiche, "_embedder", Wortbeutel())
    monkeypatch.setattr(weiche, "_karten", w.Karten(KARTEN))
    monkeypatch.setattr(weiche, "_matrix", None)
    monkeypatch.setattr(weiche, "_zusatz_cache", OrderedDict())
    yield zusatz, freigabe
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routing.router)
    return TestClient(app)


def _schreiben(umgebung, inhalt):
    umgebung[0].write_text(json.dumps(inhalt), encoding="utf-8")


def _aufnehmen(client, kennung=KENNUNG):
    return client.post(PFAD_A, json={"kennung": kennung})


def test_aufnehmen_gibt_genau_den_vertrag_zurueck(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT))
    r = _aufnehmen(client)
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"frei", "treffer", "faelle", "gegen_treffer", "satz"}
    assert d["frei"] is True and (d["treffer"], d["faelle"], d["gegen_treffer"]) == (4, 4, 0)
    assert d["satz"] == "Gehirn: frei (4 von 4 Prüffällen, kein Gegenbeispiel)."
    assert [s.kennung for s in cs.freie_spaces("vibemind")] == [KENNUNG]


def _pruefer(tmp_path):
    try:
        text = subprocess.run(
            ["git", "show", "origin/cc/stufe6-entwurf:spaces/coding/gehirn_anbindung.py"],
            capture_output=True, check=True, cwd=str(Path(__file__).resolve().parent), timeout=30,
        ).stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError):
        pytest.skip("Zweig origin/cc/stufe6-entwurf nicht vorhanden")
    datei = tmp_path / "gehirn_anbindung_gegenseite.py"
    datei.write_text(text, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("gehirn_anbindung_gegenseite", datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul._pruefen


def test_aufnehmen_besteht_den_pruefer_der_gegenseite(umgebung, client, tmp_path):
    pruefen = _pruefer(tmp_path)
    _schreiben(umgebung, _eintrag(GUT))
    r = _aufnehmen(client)
    assert pruefen(r.text) == r.json()


def test_gegenbeispiel_beim_space_heisst_nicht_frei(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT, gegenbeispiele=[LISTE[2]]))
    d = _aufnehmen(client).json()
    assert d["frei"] is False and d["gegen_treffer"] == 1
    assert d["satz"] == "Gehirn: nicht frei (4 von 4 Prüffällen; 1 Gegenbeispiele landen beim Space)."
    assert cs.freie_spaces("vibemind") == ()


def test_lesender_pruefffall_verfehlt_heisst_nicht_frei(umgebung, client):
    # 9 von 10 = 90 Prozent, aber der verfehlte Fall gehört einem lesenden Werkzeug
    faelle = [(LISTE[0], "liste"), ("ganz anderes thema ohne bezug", "liste")] + [(EINTRAGEN[i % 3], "eintragen")
                                                                                 for i in range(8)]
    _schreiben(umgebung, _eintrag(faelle))
    d = _aufnehmen(client).json()
    assert d["frei"] is False and (d["treffer"], d["faelle"]) == (9, 10)
    assert d["satz"] == "Gehirn: nicht frei (9 von 10 Prüffällen; lesende Werkzeuge nicht alle getroffen)."


def test_89_prozent_heisst_nicht_frei(umgebung, client):
    faelle = [(LISTE[0], "liste")] + [(EINTRAGEN[i % 3], "eintragen") for i in range(7)] \
        + [("ganz anderes thema ohne bezug", "eintragen")]
    _schreiben(umgebung, _eintrag(faelle))
    d = _aufnehmen(client).json()
    assert (d["treffer"], d["faelle"]) == (8, 9)
    assert d["frei"] is False
    assert d["satz"] == "Gehirn: nicht frei (8 von 9 Prüffällen)."


def test_90_prozent_mit_schreibendem_fehlfall_ist_frei(umgebung, client):
    faelle = [(LISTE[i % 3], "liste") for i in range(5)] + [(EINTRAGEN[i % 3], "eintragen") for i in range(4)] \
        + [("ganz anderes thema ohne bezug", "eintragen")]
    _schreiben(umgebung, _eintrag(faelle))
    d = _aufnehmen(client).json()
    assert (d["treffer"], d["faelle"]) == (9, 10) and d["frei"] is True


def test_nicht_frei_ueberschreibt_alte_freigabe(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT))
    assert _aufnehmen(client).json()["frei"] is True
    _schreiben(umgebung, _eintrag(GUT, gegenbeispiele=[LISTE[2]]))
    assert _aufnehmen(client).json()["frei"] is False
    assert cs.freie_spaces("vibemind") == ()


def test_unbekannte_kennung_gibt_200_nicht_frei(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT))
    r = _aufnehmen(client, "gibtesnicht")
    assert r.status_code == 200
    assert r.json() == {"frei": False, "treffer": 0, "faelle": 0, "gegen_treffer": 0,
                        "satz": "Gehirn: Space nicht in der Liste."}


def test_ohne_agent_gibt_200_nicht_frei(umgebung, client):
    roh = _eintrag(GUT)
    for feld in ("agent", "beispielsaetze", "gegenbeispiele", "prueffaelle"):
        roh["gehirn"][0].pop(feld)
    _schreiben(umgebung, roh)
    r = _aufnehmen(client)
    assert r.status_code == 200
    assert r.json()["frei"] is False and r.json()["satz"] == "Gehirn: kein gültiger Agent-Teil."


def test_ohne_prueffaelle_gibt_200_nicht_frei(umgebung, client):
    _schreiben(umgebung, _eintrag([]))
    r = _aufnehmen(client)
    assert r.status_code == 200
    assert r.json() == {"frei": False, "treffer": 0, "faelle": 0, "gegen_treffer": 0,
                        "satz": "Gehirn: keine Prüffälle."}
    assert cs.freie_spaces("vibemind") == ()
    assert json.loads(umgebung[1].read_text(encoding="utf-8"))[KENNUNG]["frei"] is False


def test_mit_origin_kopf_403(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT))
    r = client.post(PFAD_A, json={"kennung": KENNUNG}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json() == {"fehler": "nicht erlaubt"}
    r = client.post(PFAD_E, json={"kennung": KENNUNG}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert cs.freie_spaces("vibemind") == ()


def test_ohne_json_kopf_403(umgebung, client):
    r = client.post(PFAD_A, content=json.dumps({"kennung": KENNUNG}), headers={"Content-Type": "text/plain"})
    assert r.status_code == 403 and r.json() == {"fehler": "nicht erlaubt"}
    r = client.post(PFAD_E, content=json.dumps({"kennung": KENNUNG}))
    assert r.status_code == 403


@pytest.mark.parametrize("roh", [b"kein json", b"[]", b'{"kennung": 5}', b'{"kennung": ""}', b"{}", b'"x"'])
def test_falscher_koerper_400(umgebung, client, roh):
    for pfad in (PFAD_A, PFAD_E):
        assert client.post(pfad, content=roh, headers=JSON_KOPF).status_code == 400


def _arbeiter_beobachten(monkeypatch):
    """Ein Ereignis, das gesetzt wird, sobald der Arbeits-Thread von ``aufnehmen`` wirklich fertig ist."""
    fertig = threading.Event()
    echt = routing._custom_aufnehmen

    def beobachtet(*args):
        try:
            return echt(*args)
        finally:
            fertig.set()

    monkeypatch.setattr(routing, "_custom_aufnehmen", beobachtet)
    return fertig


class _LangsamerStapel(Wortbeutel):
    """Wortbeutel, dessen Stapel langsam ist (Pruefsaetze werden im Stapel eingebettet)."""

    def __init__(self, warten_s: float) -> None:
        super().__init__()
        self.stapel_warten_s = warten_s

    def encode_batch(self, texte: list) -> list:
        threading.Event().wait(self.stapel_warten_s)
        return super().encode_batch(texte)


class _ZaehlStapel(Wortbeutel):
    """Zaehlt Einzelaufrufe (``aufrufe``) und merkt sich die Groesse jedes Stapels."""

    def __init__(self) -> None:
        super().__init__()
        self.stapel: list = []

    def encode_batch(self, texte: list) -> list:
        self.stapel.append(len(texte))
        return super().encode_batch(texte)


def test_aufnehmen_bettet_pruefsaetze_und_gegenbeispiele_in_einem_stapel_ein(umgebung, client, monkeypatch):
    """Befund 6: bisher ein Aufruf je Satz (bis zu 500 in 15 s). Jetzt ein Stapel, dasselbe Ergebnis."""
    modell = _ZaehlStapel()
    monkeypatch.setattr(w.custom_weiche(), "_embedder", modell)
    gegen = ["wie wird das wetter an tag 7", "spiel musik im wohnzimmer"]
    _schreiben(umgebung, _eintrag(GUT, gegen))
    d = _aufnehmen(client).json()
    assert d["frei"] is True and (d["treffer"], d["faelle"], d["gegen_treffer"]) == (4, 4, 0)
    assert modell.aufrufe == 0                                   # kein einzelner Satz mehr
    assert modell.stapel[-1] == len(GUT) + len(gegen)             # Pruefsaetze und Gegenbeispiele zusammen


def test_zu_lange_auswertung_ist_nicht_frei_und_schreibt_nichts(umgebung, client, monkeypatch):
    _schreiben(umgebung, _eintrag(GUT))
    fertig = _arbeiter_beobachten(monkeypatch)
    # Auswertung braucht ~1 s (drei Stapel je 0,35 s: Karten, Zusatzkarte, Pruefsaetze), die Grenze liegt bei 0,2 s
    monkeypatch.setattr(w.custom_weiche(), "_embedder", _LangsamerStapel(0.35))
    monkeypatch.setattr(cs, "AUFNEHMEN_ZEIT_S", 0.2)
    r = _aufnehmen(client)
    assert r.status_code == 200
    assert r.json() == {"frei": False, "treffer": 0, "faelle": 0, "gegen_treffer": 0,
                        "satz": "Gehirn: Auswertung dauerte zu lange."}
    assert fertig.wait(30), "der Arbeits-Thread wurde nicht fertig"   # erst jetzt ist ein spaetes Schreiben ausgeschlossen
    assert not umgebung[1].exists()
    assert cs.freie_spaces("vibemind") == ()


def test_schreiben_knapp_vor_der_grenze_und_antwort_stimmen_ueberein(umgebung, client, monkeypatch):
    # Der Thread ist mit der Auswertung fertig und schreibt (langsam), als die Grenze reisst:
    # die Antwort muss das Geschriebene zeigen, nicht "zu lange".
    _schreiben(umgebung, _eintrag(GUT))
    fertig = _arbeiter_beobachten(monkeypatch)
    echt = cs.freigabe_setzen

    def langsam(space, ergebnis):
        import time
        time.sleep(0.6)
        echt(space, ergebnis)

    monkeypatch.setattr(cs, "freigabe_setzen", langsam)
    monkeypatch.setattr(cs, "AUFNEHMEN_ZEIT_S", 0.3)
    d = _aufnehmen(client).json()
    assert fertig.wait(30)
    assert d["frei"] is True and d["satz"].startswith("Gehirn: frei")
    assert [s.kennung for s in cs.freie_spaces("vibemind")] == [KENNUNG]


def test_unerwarteter_fehler_ist_nicht_einbetten(umgebung, client, monkeypatch):
    _schreiben(umgebung, _eintrag(GUT))

    def kaputt(*, neu=False):
        raise KeyError("Satz aus der Datei")

    with monkeypatch.context() as m:              # vor dem Abbau der Umgebung zurueck (sie ruft laden())
        m.setattr(cs, "laden", kaputt)
        r = _aufnehmen(client)
    assert r.status_code == 200
    assert r.json() == {"frei": False, "treffer": 0, "faelle": 0, "gegen_treffer": 0,
                        "satz": "Gehirn: Auswertung fehlgeschlagen."}
    assert "Satz aus der Datei" not in r.text
    assert not umgebung[1].exists()


def test_einbetten_gestoert_ist_nicht_frei(umgebung, client, monkeypatch):
    _schreiben(umgebung, _eintrag(GUT))

    class Kaputt:
        def encode(self, text):
            raise RuntimeError("Einbett-Dienst weg")

        encode_batch = None

    monkeypatch.setattr(w.custom_weiche(), "_embedder", Kaputt())
    r = _aufnehmen(client)
    assert r.status_code == 200
    assert r.json() == {"frei": False, "treffer": 0, "faelle": 0, "gegen_treffer": 0,
                        "satz": "Gehirn: Einbetten nicht erreichbar."}
    assert not umgebung[1].exists()


def test_entfernen_nimmt_aus_dem_chat(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT))
    assert _aufnehmen(client).json()["frei"] is True
    r = client.post(PFAD_E, json={"kennung": KENNUNG})
    assert r.status_code == 200
    assert cs.freie_spaces("vibemind") == ()


def test_entfernen_unbekannt_200(umgebung, client):
    r = client.post(PFAD_E, json={"kennung": "gibtesnicht"})
    assert r.status_code == 200


def test_antwort_enthaelt_keine_saetze_der_datei(umgebung, client):
    _schreiben(umgebung, _eintrag(GUT, gegenbeispiele=[LISTE[2]]))
    r = _aufnehmen(client)
    for satz in LISTE + EINTRAGEN + [s for s, _ in GUT]:
        assert satz not in r.text
    assert "Reisekasse-Helfer" not in r.text and HOST not in r.text
    assert len(r.content) <= 64 * 1024 and len(r.json()["satz"]) <= 300


_EINSCHUB = "x\n2026-12-04 INFO gefaelschte Zeile"


@pytest.mark.parametrize("kennung", [_EINSCHUB, "Reise Kasse", "a" * 99])
def test_eine_fremde_kennung_steht_nie_roh_im_log(umgebung, client, monkeypatch, caplog, kennung):
    """Befund 7: die Kennung aus dem Koerper ging roh ins Log (Zeilen einschleusen). Nur eine Kennung
    in der Form der Custom Spaces wird genannt, sonst "?"."""
    import logging

    def kaputt(*a, **k):
        raise RuntimeError("weg")

    def loeschen_kaputt(k):
        raise OSError("weg")

    monkeypatch.setattr(routing, "_custom_aufnehmen", kaputt)
    monkeypatch.setattr(cs, "freigabe_loeschen", loeschen_kaputt)
    with caplog.at_level(logging.WARNING):
        assert client.post(PFAD_A, json={"kennung": kennung}).json()["satz"] == "Gehirn: Auswertung fehlgeschlagen."
        assert client.post(PFAD_E, json={"kennung": kennung}).status_code == 500
    zeilen = [r.getMessage() for r in caplog.records if r.getMessage().startswith("custom ")]
    assert len(zeilen) == 2
    for zeile in zeilen:
        assert kennung not in zeile and "gefaelschte" not in zeile and "\n" not in zeile and "?" in zeile


def test_eine_gueltige_kennung_steht_im_log(umgebung, client, monkeypatch, caplog):
    import logging

    monkeypatch.setattr(routing, "_custom_aufnehmen", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("weg")))
    with caplog.at_level(logging.WARNING):
        client.post(PFAD_A, json={"kennung": KENNUNG})
    assert any(KENNUNG in r.getMessage() for r in caplog.records)

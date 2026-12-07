"""Bauauftrag an den Project Space (core/coding_auftrag). Ohne Netz, ohne echten Lauf; Namen erfunden.

Teil 1: Bausteine mit Attrappen (Erkennen, Rueckfrage, Bestaetigung, Start, Nachfassen, Nachfasser).
Teil 2: Router: "Bau mir ..." ist eine Rueckfrage, "Ja, bauen" startet genau einmal, der Stand der
Zeile laeuft ueber /api/agent-auftraege/{id}/stand. Teil 3: ein echter kleiner HTTP-Dienst auf
127.0.0.1 statt des Project Space (prueft Kopf, Schluessel und Koerper des POST).
"""
from __future__ import annotations

import copy
import json
import socket
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_BRAIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_BRAIN))

from core import coding_auftrag as ca  # noqa: E402
from core.agent_auftraege import AuftragsTabelle  # noqa: E402

KENNUNG = "c-20261124-0a1b2c3d"
SATZ = "Bau mir eine Funktion istSchaltjahr(jahr), mit Tests."
GESUND = (200, {"status": "ok", "service": "coding-dienst", "schreiben": True})


EINGABE = "e" * 40  # erfundener Schluessel der App, nur im Test
LOKAL = {"Host": "localhost:5000"}


@pytest.fixture(autouse=True)
def _leer(monkeypatch):
    ca.verwerfen()
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", "nur-im-test")
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", EINGABE)
    monkeypatch.delenv("VIBEMIND_EINGABE_SCHLUESSEL_FILE", raising=False)
    monkeypatch.delenv("CODING_DIENST_SCHLUESSEL_FILE", raising=False)
    yield
    ca.verwerfen()


def _zeichen(frage_id, zeit=None, schluessel=EINGABE):
    from core.desktop_tagesrest import eingabe_zeichen
    return eingabe_zeichen(schluessel, ca.beleg_satz(frage_id), int(ca._jetzt() if zeit is None else zeit))


def _frage():
    return ca.rueckfrage(SATZ, gesund=lambda: GESUND)["frage_id"]


def _ja(frage_id, zeichen=None, satz="Ja, bauen", riegel=True):
    return ca.satz_pruefen(satz, frage_id=frage_id, riegel=riegel,
                           zeichen=_zeichen(frage_id) if zeichen is None else zeichen)


def _bestaetigt():
    return _ja(_frage())["offen"]


class _Tabelle:
    """Auftragstabelle im Speicher, mit denselben Methoden wie AuftragsTabelle."""

    def __init__(self, anlegen_geht=True):
        self.zeilen = {}
        self.anlegen_geht = anlegen_geht

    def anlegen(self, **kw):
        if not self.anlegen_geht:
            raise RuntimeError("weg")
        auftrag_id = f"00000000-0000-4000-8000-00000000000{len(self.zeilen) + 1}"
        self.zeilen[auftrag_id] = {"id": auftrag_id, **kw, "pruefung": None}
        return auftrag_id

    def uebergabe_setzen(self, auftrag_id, uebergabe):
        self.zeilen[auftrag_id]["uebergabe"] = uebergabe

    def coding_laufend(self):
        return [copy.deepcopy(z) for z in self.zeilen.values()
                if z["status"] == "laeuft" and (z.get("uebergabe") or {}).get("coding")]

    def recherche_abschliessen(self, auftrag_id, status, pruefung):
        zeile = self.zeilen[auftrag_id]
        if zeile["status"] != "laeuft":
            return False
        zeile.update({"status": status, "pruefung": pruefung})
        return True

    def lesen(self, auftrag_id):
        return copy.deepcopy(self.zeilen.get(auftrag_id))


def _angenommen(gesendet=None):
    def senden(satz):
        if gesendet is not None:
            gesendet.append(satz)
        return 200, {"auftrag": KENNUNG, "angestossen": True, "zustand": "laeuft", "modellaufrufe_hoechstens": 20}
    return senden


def _laufend(tabelle):
    ca.starten(_bestaetigt(), tabelle=tabelle, trace_id="tr_1", senden=_angenommen())
    (auftrag_id,) = tabelle.zeilen
    return auftrag_id


# ── Teil 1: Bausteine ────────────────────────────────────────────────────────

@pytest.mark.parametrize("satz,space", [
    ("Bau mir eine Funktion istSchaltjahr(jahr), die sagt, ob ein Jahr ein Schaltjahr ist, mit Tests.", None),
    ("Schreib mir ein kleines Kommandozeilenprogramm, das Woerter zaehlt.", None),
    ("Baue eine REST-API fuer Notizen.", "ideas"),
    ("bitte programmiere mir einen Rechner", None),
    ("Bau mir was, das Termine sortiert.", "projects"),
])
def test_bauauftraege_werden_erkannt(satz, space) -> None:
    assert ca.ist_bauauftrag(satz, space)


@pytest.mark.parametrize("satz,space", [
    ("Schreib mir eine Notiz zum Stadtfest.", None),
    ("Bau mir was, das Termine sortiert.", None),          # ohne Project Space und ohne Programm-Wort
    ("Schreib ein Python-Skript, das CSV liest.", "projects"),  # andere Sprache: bisheriger Weg
    ("Wie ist der Stand im Project Space?", "projects"),
    ("Bau die Funktion aus Java nach.", None),
    ("Erstelle eine Bubble zur App-Idee.", None),
    ("erstelle eine idee für APIs und Microservices", "ideas"),
    ("Schreib eine Mail an das Team zum neuen Programm.", None),
    ("Erstelle eine Rechnung für das Spiel.", None),
    ("", "projects"),
    (None, "projects"),
])
def test_andere_saetze_sind_kein_bauauftrag(satz, space) -> None:
    assert not ca.ist_bauauftrag(satz, space)


def test_vorschau_ist_rueckfrage_ohne_lauf_und_wird_gemerkt() -> None:
    antwort = ca.rueckfrage(SATZ, gesund=lambda: GESUND)
    assert antwort["satz"].startswith("Soll der Project Space das bauen: „Bau mir eine Funktion istSchaltjahr")
    assert "Ja, bauen" in antwort["satz"]
    assert len(antwort["frage_id"]) == 32 and ca._offen[antwort["frage_id"]]["satz"] == SATZ


@pytest.mark.parametrize("gesund,satz", [
    ((0, None), ca.NICHT_ERREICHBAR),
    ((200, {"service": "anderer"}), ca.NICHT_ERREICHBAR),
    ((200, {"service": "coding-dienst", "schreiben": False}), ca.NIMMT_NICHTS),
])
def test_vorschau_ohne_dienst_oder_schreibrecht_fragt_nicht(gesund, satz) -> None:
    assert ca.vorschau(SATZ, gesund=lambda: gesund) == satz
    assert ca._offen == {}


def test_vorschau_ohne_schluessel_fragt_nicht(monkeypatch) -> None:
    monkeypatch.delenv("CODING_DIENST_SCHLUESSEL")
    assert ca.vorschau(SATZ, gesund=lambda: GESUND) == ca.OHNE_SCHLUESSEL
    assert ca._offen == {}


def test_ja_gilt_nur_nach_der_rueckfrage_und_nur_einmal() -> None:
    assert _ja("0" * 32) == {"satz": ca.OHNE_FRAGE}
    fid = _frage()
    assert _ja(fid, satz="Ja, bau es!")["offen"]["satz"] == SATZ
    assert _ja(fid) == {"satz": ca.OHNE_FRAGE}


def test_anderer_satz_laesst_die_rueckfrage_stehen() -> None:
    fid = _frage()
    assert ca.satz_pruefen("Wie ist der Stand?", riegel=True) is None
    assert _ja(fid)["offen"]["satz"] == SATZ


def test_rueckfrage_verfaellt(monkeypatch) -> None:
    fid = _frage()
    monkeypatch.setattr(ca, "_jetzt", lambda: 10 ** 12)
    assert _ja(fid) == {"satz": ca.OHNE_FRAGE}


# ── K8: Riegel, Zeichen, Bindung an die Rueckfrage ──────────────────────────

def test_ohne_riegel_startet_nichts_und_die_rueckfrage_bleibt() -> None:
    fid = _frage()
    assert _ja(fid, riegel=False) == {"satz": ca.NUR_AUS_DER_APP, "grund": "nur_aus_der_app"}
    assert _ja(fid)["offen"]["satz"] == SATZ


@pytest.mark.parametrize("zeichen", [None, "", "abc", "123.", "kaputt.1234"])
def test_ohne_gueltiges_zeichen_startet_nichts(zeichen) -> None:
    fid = _frage()
    antwort = ca.satz_pruefen("Ja, bauen", frage_id=fid, zeichen=zeichen, riegel=True)
    assert antwort == {"satz": ca.NICHT_BELEGT, "grund": "nicht_belegt"}
    assert _ja(fid)["offen"]["satz"] == SATZ, "ein falscher Versuch verbraucht die Rueckfrage nicht"


def test_zeichen_fuer_eine_andere_frage_gilt_nicht() -> None:
    erste, zweite = _frage(), _frage()
    assert _ja(zweite, zeichen=_zeichen(erste))["grund"] == "nicht_belegt"
    assert _ja(erste)["offen"] and _ja(zweite)["offen"]


def test_zeichen_mit_falschem_schluessel_oder_zu_alt() -> None:
    fid = _frage()
    assert _ja(fid, zeichen=_zeichen(fid, schluessel="f" * 40))["grund"] == "nicht_belegt"
    assert _ja(fid, zeichen=_zeichen(fid, zeit=ca._jetzt() - 120))["grund"] == "nicht_belegt"


def test_zeichen_gilt_nur_einmal() -> None:
    fid = _frage()
    zeichen = _zeichen(fid)
    assert _ja(fid, zeichen=zeichen)["offen"]
    ca._offen[fid] = {"satz": SATZ, "bis": ca._jetzt() + 60}  # dieselbe Frage kuenstlich wieder offen
    assert _ja(fid, zeichen=zeichen)["grund"] == "nicht_belegt"


def test_ohne_schluessel_im_gehirn_nie(monkeypatch) -> None:
    fid = _frage()
    monkeypatch.delenv("VIBEMIND_EINGABE_SCHLUESSEL")
    assert _ja(fid)["grund"] == "nicht_belegt"
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", "zu-kurz")
    assert ca.satz_pruefen("Ja, bauen", frage_id=fid, riegel=True,
                           zeichen=_zeichen(fid, schluessel="zu-kurz"))["grund"] == "nicht_belegt"


def test_unsinnige_frage_id_wird_nicht_gesucht() -> None:
    _frage()
    assert _ja("../x") == {"satz": ca.OHNE_FRAGE}
    assert ca.satz_pruefen("Ja, bauen", frage_id={"a": 1}, zeichen="1.x", riegel=True) == {"satz": ca.OHNE_FRAGE}


def test_hoechstens_offen_max_rueckfragen() -> None:
    ids = [_frage() for _ in range(ca.OFFEN_MAX + 3)]
    assert len(ca._offen) == ca.OFFEN_MAX and ids[-1] in ca._offen


@pytest.mark.parametrize("kopf,erlaubt", [
    ({"Host": "localhost:5000"}, True),
    ({"host": "127.0.0.1:5000"}, True),
    ({"Host": "[::1]:5000"}, True),
    ({"Host": "brain-core:5000"}, False),
    ({"Host": "192.0.2.10:5000"}, False),
    ({}, False),
    ({"Host": "localhost:5000", "Origin": "https://beispiel.example"}, False),
    ({"Host": "localhost:5000", "Sec-Fetch-Site": "cross-site"}, False),
    ({"Host": "localhost:5000", "Sec-Fetch-Site": "same-origin"}, False),
])
def test_riegel(kopf, erlaubt) -> None:
    assert ca.riegel_offen(kopf, umgebung={}) is erlaubt


def test_schluessel_als_datei_geht_vor(tmp_path, monkeypatch) -> None:
    from core.geheimnis import geheimnis
    datei = tmp_path / "geheim"
    datei.write_text("aus-der-datei\n", encoding="utf-8")
    assert geheimnis("X", {"X": "aus-env", "X_FILE": str(datei)}) == "aus-der-datei"
    assert geheimnis("X", {"X": "aus-env"}) == "aus-env"
    assert geheimnis("X", {"X": "aus-env", "X_FILE": str(tmp_path / "fehlt")}) == ""
    monkeypatch.delenv("VIBEMIND_EINGABE_SCHLUESSEL")
    (tmp_path / "eingabe").write_text(EINGABE, encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL_FILE", str(tmp_path / "eingabe"))
    assert _ja(_frage())["offen"]["satz"] == SATZ


@pytest.mark.parametrize("satz", ["ja", "Ja, recherchieren", "Ja, erstellen", "ja bauen wir morgen"])
def test_andere_ja_saetze_sind_keine_bestaetigung(satz) -> None:
    assert not ca.ist_bestaetigung(satz)


def test_starten_legt_erst_die_zeile_an_dann_den_auftrag() -> None:
    tabelle, gesendet = _Tabelle(), []

    def senden(satz):
        assert len(tabelle.zeilen) == 1, "die Zeile muss vor dem Start stehen"
        return _angenommen(gesendet)(satz)

    felder = ca.starten(_bestaetigt(), tabelle=tabelle, trace_id="tr_1", senden=senden)
    (zeile,) = tabelle.zeilen.values()
    assert gesendet == [SATZ]
    assert zeile["status"] == "laeuft" and zeile["capability"] == ca.EREIGNIS_START and zeile["agent"] == ca.AGENT
    assert zeile["uebergabe"] == {"coding": {"satz": SATZ, "auftrag": KENNUNG}}
    assert felder["status"] == "angenommen" and felder["pending"] is True and felder["ok"] is True
    assert felder["space"] == "projects" and felder["auftraege"][0]["auftrag_id"] == zeile["id"]
    assert "Höchstens 20 Modellaufrufe" in felder["final_text"]


def test_ohne_tabelle_startet_nichts() -> None:
    gesendet = []
    with pytest.raises(ca.CodingFehler) as fehler:
        ca.starten(_bestaetigt(), tabelle=_Tabelle(anlegen_geht=False), trace_id="t",
                   senden=_angenommen(gesendet))
    assert str(fehler.value) == ca.TABELLE_FEHLT and gesendet == []


@pytest.mark.parametrize("antwort,satz", [
    ((403, {"error": "schreiben_aus"}), ca.NICHT_GESTARTET),
    ((0, None), ca.NICHT_GESTARTET),
    ((200, {"auftrag": "../boese", "angestossen": True}), ca.NICHT_GESTARTET),
    ((200, {"auftrag": KENNUNG, "angestossen": False}), ca.BESCHAEFTIGT),
])
def test_abgelehnter_start_schliesst_die_zeile(antwort, satz) -> None:
    tabelle = _Tabelle()
    with pytest.raises(ca.CodingFehler) as fehler:
        ca.starten(_bestaetigt(), tabelle=tabelle, trace_id="t", senden=lambda s: antwort)
    assert str(fehler.value) == satz
    (zeile,) = tabelle.zeilen.values()
    assert zeile["status"] == "fehler" and zeile["pruefung"]["meldung"] == satz


def test_senden_ohne_schluessel_wirft(monkeypatch) -> None:
    monkeypatch.delenv("CODING_DIENST_SCHLUESSEL")
    with pytest.raises(ca.CodingFehler):
        ca.auftrag_senden(SATZ)


def test_runde_laesst_laufenden_bau_weiterlaufen() -> None:
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    z = ca.runde(tabelle, stand=lambda k: (200, {"zustand": "laeuft"}), ergebnis=lambda k: pytest.fail("zu frueh"))
    assert z["coding_wartet"] == 1 and tabelle.zeilen[auftrag_id]["status"] == "laeuft"


ERGEBNIS = {"dateien": ["src/schaltjahr.js", "test/schaltjahr.test.js"], "pruefung": {"bestanden": True},
            "start": None}


def test_runde_fertig_heisst_abnahme_gruen_und_ist_fertig() -> None:
    from core.auftrag_stand import stand_einer_zeile
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    z = ca.runde(tabelle, stand=lambda k: (200, {"zustand": "fertig", "titel": "Schaltjahr",
                                                 "abnahme": {"zustand": "fertig"}}),
                 ergebnis=lambda k: (200, ERGEBNIS))
    zeile = tabelle.zeilen[auftrag_id]
    assert z["coding_fertig"] == 1 and zeile["status"] == "fertig"
    assert zeile["pruefung"]["verified"] is True and zeile["pruefung"]["rueckweg"] == "abgenommen"
    stand = stand_einer_zeile(zeile)
    assert stand["stand"] == "fertig" and stand["ok"] is True
    assert "Abnahme ist bestanden" in stand["meldung"] and "2 Datei(en)" in stand["meldung"]


def test_runde_ungeprueft_nennt_was_fehlt() -> None:
    from core.auftrag_stand import stand_einer_zeile
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    sicht = {"zustand": "ungeprueft", "titel": "Schaltjahr",
             "abnahme": {"zustand": "ungeprueft", "gruende": ["Für diese Aufgabe ist kein Prüfer genannt"]}}
    z = ca.runde(tabelle, stand=lambda k: (200, sicht), ergebnis=lambda k: (200, ERGEBNIS))
    zeile = tabelle.zeilen[auftrag_id]
    assert z["coding_fertig"] == 1 and zeile["pruefung"]["verified"] is None
    stand = stand_einer_zeile(zeile)
    assert stand["stand"] == "ungeprueft" and stand["hinweis"] is True and stand["ok"] is False
    assert "ungeprüft: Für diese Aufgabe ist kein Prüfer genannt" in stand["meldung"]


def test_unmoegliche_aufgabe_engine_sagt_erfolg_abnahme_rot_ist_fehler() -> None:
    # Aufgabe 14: die Engine meldet Erfolg, der Dienst sagt nach der Abnahme "fehlgeschlagen".
    from core.auftrag_stand import stand_einer_zeile
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    sicht = {"zustand": "fehlgeschlagen", "titel": "Primfaktoren",
             "notiz_engine": "Selbstauskunft der Engine: alle Pakete gebaut, ihre eigenen Prüfungen bestanden.",
             "fehler": "Die Abnahme ist nicht bestanden: Prüfer der Aufgabe: 300 Stellen dauern über 20 s."}
    ca.runde(tabelle, stand=lambda k: (200, sicht), ergebnis=lambda k: pytest.fail("kein Ergebnis"))
    stand = stand_einer_zeile(tabelle.zeilen[auftrag_id])
    assert stand["stand"] == "fehler" and stand["ok"] is False
    assert "300 Stellen" in stand["meldung"] and "Selbstauskunft" not in stand["meldung"]


def test_abgenommen_ohne_bestaetigung_ist_nie_fertig() -> None:
    from core.auftrag_stand import stand_einer_zeile
    zeile = {"status": "fertig", "pruefung": {"rueckweg": "abgenommen", "verified": None, "meldung": "x"}}
    assert stand_einer_zeile(zeile)["stand"] != "fertig"


def test_runde_mit_startbefehl_nennt_ihn() -> None:
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    ca.runde(tabelle, stand=lambda k: (200, {"zustand": "ungeprueft", "titel": "Notizen"}),
             ergebnis=lambda k: (200, {"dateien": ["src/server.js"], "pruefung": {"bestanden": False},
                                       "start": "npm start"}))
    meldung = tabelle.zeilen[auftrag_id]["pruefung"]["meldung"]
    assert "„npm start“" in meldung and "ungeprüft" in meldung


@pytest.mark.parametrize("sicht,teil", [
    ({"zustand": "fehlgeschlagen", "fehler": "Die Engine hat keine Datei geschrieben."}, "keine Datei geschrieben"),
    ({"zustand": "abgebrochen"}, "abgebrochen"),
])
def test_runde_fehler_und_abbruch(sicht, teil) -> None:
    from core.auftrag_stand import stand_einer_zeile
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    z = ca.runde(tabelle, stand=lambda k: (200, sicht), ergebnis=lambda k: pytest.fail("kein Ergebnis"))
    zeile = tabelle.zeilen[auftrag_id]
    assert z["coding_fehler"] == 1 and zeile["status"] == "fehler"
    stand = stand_einer_zeile(zeile)
    assert stand["stand"] == "fehler" and teil in stand["meldung"]


def test_runde_ohne_verbindung_bleibt_offen() -> None:
    tabelle = _Tabelle()
    auftrag_id = _laufend(tabelle)
    z = ca.runde(tabelle, stand=lambda k: (0, None), ergebnis=lambda k: (0, None))
    assert z["fehler"] == 1 and tabelle.zeilen[auftrag_id]["status"] == "laeuft"


def test_runde_ohne_kennung_schliesst_ehrlich() -> None:
    tabelle = _Tabelle()
    auftrag_id = tabelle.anlegen(capability=ca.EREIGNIS_START, agent=ca.AGENT, auftrag="x", trace_id="t",
                                 plan_id="p", hop_id="s1", uebergabe={"coding": {"satz": SATZ}}, status="laeuft")
    ca.runde(tabelle, stand=lambda k: pytest.fail("kein Aufruf ohne Kennung"), ergebnis=lambda k: None)
    assert tabelle.zeilen[auftrag_id]["status"] == "fehler"


def test_nachfasser_fasst_bauauftraege_nach() -> None:
    from core.nachfasser import Nachfasser

    class _NTabelle(_Tabelle):
        def zu_pruefen(self):
            return []

        def beendete_ohne_meldung(self):
            return []

        def abgelaufene_markieren(self):
            return 0

    tabelle = _NTabelle()
    auftrag_id = _laufend(tabelle)
    n = Nachfasser(tabelle, validator=None, router=None, plan_executor=None,
                   recherche_anschluss=lambda: {"status_abfragen": lambda j: {}, "karte_lesen": lambda i: None},
                   coding_anschluss=lambda: {"stand": lambda k: (200, {"zustand": "fertig", "titel": "T"}),
                                             "ergebnis": lambda k: (200, {"dateien": [], "pruefung": {}})})
    z = n.runde()
    assert z["coding_fertig"] == 1 and tabelle.zeilen[auftrag_id]["status"] == "fertig"


def test_tabelle_fragt_laufende_bauauftraege() -> None:
    gesendet = []

    class _Antwort:
        def raise_for_status(self):
            pass

        def json(self):
            return []

    class _Http:
        def request(self, methode, url, *, headers, params, json, timeout):
            gesendet.append((methode, params))
            return _Antwort()

    AuftragsTabelle("http://db.test", "schluessel-nur-im-test", http=_Http()).coding_laufend()
    assert gesendet[-1][1]["uebergabe->coding"] == "not.is.null" and gesendet[-1][1]["status"] == "eq.laeuft"


def test_hoeflichkeit_sieht_die_offene_rueckfrage() -> None:
    from core import hoeflichkeit
    ca.vorschau(SATZ, gesund=lambda: GESUND)
    assert hoeflichkeit.etwas_offen() is True


# ── Teil 2: Router ───────────────────────────────────────────────────────────

def _router_client(monkeypatch, tabelle, gesendet):
    import core.difficulty_router as dr
    from core import agent_auftraege as aa
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from web.routers.introspection import router

    class _K:
        def classify(self, intent):
            return {"level": "medium", "score": 0.9, "method": "qwen-cosine", "reason": "x"}

    class _Ausfuehrer:
        class recorder:  # noqa: N801
            def __getattr__(self, _n):
                return lambda *a, **k: None
        recorder = recorder()

        def execute(self, plan, **kw):
            raise AssertionError("kein Plan fuer einen Bau")

    class _Planer:
        async def aplan(self, intent, context=None):
            raise AssertionError("kein Planer")

    monkeypatch.setattr(dr, "get_router", lambda: _K())
    monkeypatch.setattr(aa, "tabelle_aus_umgebung", lambda: tabelle)
    monkeypatch.setattr(ca, "gesundheit", lambda: GESUND)
    monkeypatch.setattr(ca, "auftrag_senden", _angenommen(gesendet))
    monkeypatch.setenv("SOM_NOPLAN_FALLBACK", "0")
    monkeypatch.setenv("MULTI_VERB_ROUTING", "0")
    app = FastAPI()
    app.include_router(router)
    app.state.plan_executor = _Ausfuehrer()
    app.state.multihop_planner = _Planer()
    app.state.final_synthesizer = None
    client = TestClient(app, base_url="http://localhost:5000")

    def satz(text, frage_id=None, kopf=None):
        kontext = {"space": "projects", **({"frage_id": frage_id} if frage_id else {})}
        return client.post("/api/multihop/execute", json={"intent": text, "context": kontext},
                           headers=kopf or {}).json()
    return client, satz


def _zeichen_kopf(frage_id):
    return {"X-Vibemind-Eingabe": _zeichen(frage_id)}


def test_router_rueckfrage_dann_ja_startet_genau_einmal(monkeypatch) -> None:
    tabelle, gesendet = _Tabelle(), []
    client, satz = _router_client(monkeypatch, tabelle, gesendet)
    body = satz(SATZ)
    assert body["rueckfrage"] is True and body["space"] == "projects", body
    assert body["final_text"].startswith("Soll der Project Space das bauen") and gesendet == []
    fid = body["frage_id"]
    body = satz("Ja, bauen", fid, _zeichen_kopf(fid))
    assert body["status"] == "angenommen" and body["ok"] is True and body["pending"] is True, body
    assert gesendet == [SATZ] and len(tabelle.zeilen) == 1
    auftrag_id = body["auftraege"][0]["auftrag_id"]
    stand = client.get(f"/api/agent-auftraege/{auftrag_id}/stand").json()
    assert stand["stand"] == "laeuft", stand
    body = satz("Ja, bauen", fid, _zeichen_kopf(fid))
    assert body["final_text"] == ca.OHNE_FRAGE and gesendet == [SATZ]


def test_router_anderer_satz_laesst_die_rueckfrage_stehen(monkeypatch) -> None:
    tabelle, gesendet = _Tabelle(), []
    _client, satz = _router_client(monkeypatch, tabelle, gesendet)
    fid = satz(SATZ)["frage_id"]
    satz("Ja, erstellen")
    body = satz("Ja, bauen", fid, _zeichen_kopf(fid))
    assert body["status"] == "angenommen" and gesendet == [SATZ]


def test_router_ja_ohne_zeichen_startet_nichts(monkeypatch) -> None:
    tabelle, gesendet = _Tabelle(), []
    _client, satz = _router_client(monkeypatch, tabelle, gesendet)
    fid = satz(SATZ)["frage_id"]
    body = satz("Ja, bauen", fid)
    assert body["final_text"] == ca.NICHT_BELEGT and body["grund"] == "nicht_belegt"
    assert gesendet == [] and tabelle.zeilen == {}
    body = satz("Ja, bauen")  # ohne frage_id: gar keine Rueckfrage
    assert body["final_text"] == ca.OHNE_FRAGE and gesendet == []


@pytest.mark.parametrize("kopf", [
    {"Origin": "https://beispiel.example"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Host": "brain-core:5000"},
])
def test_router_aus_webseite_oder_fremdem_host_weder_rueckfrage_noch_start(monkeypatch, kopf) -> None:
    tabelle, gesendet = _Tabelle(), []
    _client, satz = _router_client(monkeypatch, tabelle, gesendet)
    body = satz(SATZ, kopf=kopf)
    assert body["final_text"] == ca.NUR_AUS_DER_APP and "frage_id" not in body and ca._offen == {}
    fid = satz(SATZ)["frage_id"]
    body = satz("Ja, bauen", fid, {**_zeichen_kopf(fid), **kopf})
    assert body["final_text"] == ca.NUR_AUS_DER_APP and gesendet == [] and tabelle.zeilen == {}


# ── Teil 3: echter HTTP-Weg ──────────────────────────────────────────────────

@pytest.fixture()
def dienst(monkeypatch):
    empfangen = []

    class _Halter(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _senden(self, status, daten):
            roh = json.dumps(daten).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                return self._senden(200, GESUND[1])
            if self.path == f"/api/stand?auftrag={KENNUNG}":
                return self._senden(200, {"zustand": "laeuft"})
            return self._senden(404, {"error": "x"})

        def do_POST(self):  # noqa: N802
            laenge = int(self.headers.get("Content-Length") or 0)
            empfangen.append((self.headers.get(ca.KOPF_SCHLUESSEL), json.loads(self.rfile.read(laenge))))
            if self.headers.get(ca.KOPF_SCHLUESSEL) != "nur-im-test":
                return self._senden(403, {"error": "schreiben_aus"})
            return self._senden(200, {"auftrag": KENNUNG, "angestossen": True})

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Halter)
    faden = threading.Thread(target=server.serve_forever, daemon=True)
    faden.start()
    monkeypatch.setenv("CODING_DIENST_URL", f"http://127.0.0.1:{server.server_address[1]}")
    yield empfangen
    server.shutdown()
    server.server_close()


def test_echter_http_weg_sendet_schluessel_und_satz(dienst) -> None:
    assert ca.gesundheit()[1]["schreiben"] is True
    status, antwort = ca.auftrag_senden(SATZ)
    assert status == 200 and antwort["auftrag"] == KENNUNG
    assert dienst == [("nur-im-test", {"aufgabe": SATZ, "ohne_npm": True})]
    assert ca.stand_abfragen(KENNUNG) == (200, {"zustand": "laeuft"})


def test_echter_http_weg_falscher_schluessel_wird_abgelehnt(dienst, monkeypatch) -> None:
    monkeypatch.setenv("CODING_DIENST_SCHLUESSEL", "falsch")
    assert ca.auftrag_senden(SATZ)[0] == 403

# ── Teil 4: Zugangsschluessel der Organisation (Authorization) ───────────────

ORG_SCHLUESSEL = "vmk_" + 43 * "k"  # erfunden, nur im Test


class _Zugangsdienst:
    """Kleiner Dienst auf 127.0.0.1: merkt sich die Koepfe, antwortet fest oder leitet mit 302 weiter."""

    def __init__(self):
        self.koepfe = []                 # je Anfrage {name klein: wert}
        self.antwort = (200, {"auftrag": KENNUNG, "angestossen": True})
        self.weiter_nach = None
        dienst = self

        class _Halter(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _beantworten(self):
                laenge = int(self.headers.get("Content-Length") or 0)
                if laenge:
                    self.rfile.read(laenge)
                dienst.koepfe.append({k.lower(): v for k, v in self.headers.items()})
                if dienst.weiter_nach:
                    self.send_response(302)
                    self.send_header("Location", dienst.weiter_nach)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status, daten = dienst.antwort
                roh = json.dumps(daten).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            do_GET = do_POST = _beantworten  # noqa: N815

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Halter)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def schliessen(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture()
def zugang(monkeypatch):
    """Der Project Space als Testdienst; nur sein Ursprung steht in der Liste. ``neu()`` macht einen weiteren."""
    dienste = []

    def neu():
        dienste.append(_Zugangsdienst())
        return dienste[-1]

    erster = neu()
    monkeypatch.setenv("CODING_DIENST_URL", f"http://127.0.0.1:{erster.port}")
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL", ORG_SCHLUESSEL)
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", f"http://127.0.0.1:{erster.port}")
    monkeypatch.delenv("VIBEMIND_ZUGANG_SCHLUESSEL_FILE", raising=False)
    yield erster, neu
    for d in dienste:
        d.schliessen()


def test_auftrag_schickt_den_schluessel(zugang) -> None:
    dienst, _ = zugang
    status, antwort = ca.auftrag_senden(SATZ)
    assert status == 200 and antwort["auftrag"] == KENNUNG
    (kopf,) = dienst.koepfe
    assert kopf["authorization"] == f"Bearer {ORG_SCHLUESSEL}"
    assert kopf[ca.KOPF_SCHLUESSEL.lower()] == "nur-im-test"


def test_stand_und_gesundheit_schicken_den_schluessel(zugang) -> None:
    dienst, _ = zugang
    dienst.antwort = (200, {"zustand": "laeuft"})
    assert ca.stand_abfragen(KENNUNG)[0] == 200
    assert ca.gesundheit()[0] == 200
    assert [k.get("authorization") for k in dienst.koepfe] == [f"Bearer {ORG_SCHLUESSEL}"] * 2


def test_ohne_liste_kein_kopf(zugang, monkeypatch) -> None:
    dienst, _ = zugang
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", "")
    assert ca.auftrag_senden(SATZ)[0] == 200
    assert ca.stand_abfragen(KENNUNG)[0] == 200
    assert len(dienst.koepfe) == 2 and all("authorization" not in k for k in dienst.koepfe)
    assert dienst.koepfe[0][ca.KOPF_SCHLUESSEL.lower()] == "nur-im-test"


def test_weiterleitung_ohne_kopf(zugang) -> None:
    dienst, neu = zugang
    fremd = neu()
    fremd.antwort = (200, {"auftrag": KENNUNG, "angestossen": True})
    dienst.weiter_nach = f"http://localhost:{fremd.port}/api/auftrag"
    ca.auftrag_senden(SATZ)
    assert dienst.koepfe[0]["authorization"] == f"Bearer {ORG_SCHLUESSEL}"
    assert len(fremd.koepfe) == 1 and "authorization" not in fremd.koepfe[0]


@pytest.mark.parametrize("antwort", [
    (401, {"error": "anmeldung_fehlt"}),
    (403, {"error": "kein_zugang"}),
    (401, {"error": "kein_zugang"}),
])
def test_abgelehnt_sagt_ohne_zugang(antwort) -> None:
    tabelle = _Tabelle()
    with pytest.raises(ca.CodingFehler) as fehler:
        ca.starten(_bestaetigt(), tabelle=tabelle, trace_id="t", senden=lambda s: antwort)
    assert str(fehler.value) == ca.OHNE_ZUGANG
    (zeile,) = tabelle.zeilen.values()
    assert zeile["status"] == "fehler" and zeile["pruefung"]["meldung"] == ca.OHNE_ZUGANG


@pytest.mark.parametrize("antwort", [
    (503, {"error": "zugang_nicht_pruefbar"}),
    (403, {"error": "schreiben_aus"}),
    (401, None),
    (401, {"error": ["anmeldung_fehlt"]}),
    (500, {"error": "kein_zugang"}),
])
def test_andere_ablehnung_bleibt_nicht_gestartet(antwort) -> None:
    with pytest.raises(ca.CodingFehler) as fehler:
        ca.starten(_bestaetigt(), tabelle=_Tabelle(), trace_id="t", senden=lambda s: antwort)
    assert str(fehler.value) == ca.NICHT_GESTARTET


def test_abgelehnt_ueber_http_sagt_ohne_zugang(zugang) -> None:
    dienst, _ = zugang
    dienst.antwort = (401, {"error": "anmeldung_fehlt"})
    with pytest.raises(ca.CodingFehler) as fehler:
        ca.starten(_bestaetigt(), tabelle=_Tabelle(), trace_id="t")
    assert str(fehler.value) == ca.OHNE_ZUGANG
    assert dienst.koepfe[0]["authorization"] == f"Bearer {ORG_SCHLUESSEL}"


# ── Kein Proxy mit Kopf, kein Schreibschluessel ueber eine Weiterleitung ─────

class _ProxyFalle:
    """Ein Proxy auf 127.0.0.1, der nur zaehlt: jede Verbindung wird gezaehlt und sofort geschlossen."""

    def __init__(self):
        self.verbindungen = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
        self._sock.settimeout(0.1)
        self.adresse = f"http://127.0.0.1:{self._sock.getsockname()[1]}"
        self._halt = threading.Event()
        self._faden = threading.Thread(target=self._annehmen, daemon=True)
        self._faden.start()

    def _annehmen(self):
        while not self._halt.is_set():
            try:
                verbindung, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.verbindungen += 1
            verbindung.close()

    def schliessen(self):
        self._halt.set()
        self._faden.join(2)
        self._sock.close()


def _proxy_setzen(monkeypatch, falle):
    """Alle Proxy-Einstellungen der Umgebung zeigen auf die Falle; keine Ausnahme fuer 127.0.0.1.

    ``urlopen`` merkt sich seinen Oeffner samt der Proxys vom ersten Aufruf im Prozess; ohne Zuruecksetzen
    saehe der Test die Umgebung nicht, die ein frisch gestarteter Prozess saehe."""
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, falle.adresse)
    monkeypatch.setattr(urllib.request, "_opener", None)


@pytest.fixture()
def proxy_falle(monkeypatch):
    falle = _ProxyFalle()
    _proxy_setzen(monkeypatch, falle)
    yield falle
    falle.schliessen()


def test_mit_kopf_geht_nichts_ueber_den_proxy(zugang, proxy_falle) -> None:
    dienst, _ = zugang
    assert ca.auftrag_senden(SATZ)[0] == 200
    assert ca.gesundheit()[0] == 200
    assert proxy_falle.verbindungen == 0
    assert [k.get("authorization") for k in dienst.koepfe] == [f"Bearer {ORG_SCHLUESSEL}"] * 2


def test_ohne_kopf_bleibt_der_proxy_wie_bisher(zugang, proxy_falle, monkeypatch) -> None:
    dienst, _ = zugang
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", "")
    assert ca.gesundheit() == (0, None)
    assert proxy_falle.verbindungen >= 1 and dienst.koepfe == []


def test_weiterleitung_ohne_schreibschluessel(zugang) -> None:
    dienst, neu = zugang
    zweiter = neu()
    zweiter.antwort = (200, {"auftrag": KENNUNG, "angestossen": True})
    dienst.weiter_nach = f"http://127.0.0.1:{zweiter.port}/api/auftrag"
    ca.auftrag_senden(SATZ)
    assert dienst.koepfe[0][ca.KOPF_SCHLUESSEL.lower()] == "nur-im-test"
    assert len(zweiter.koepfe) == 1
    assert ca.KOPF_SCHLUESSEL.lower() not in zweiter.koepfe[0]
    assert "authorization" not in zweiter.koepfe[0]

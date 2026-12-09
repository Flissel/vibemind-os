"""Marketing-Oberflaeche, gemeinsame Chat-Leiste: Grenze des Koerpers beim Lesen, eigener Text fuer Sendefehler und
die Hoehe der Leiste. Ohne Datenbank und ohne Modell: daten.* sind Attrappen, Firmen und Saetze sind erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Koerper, der erst ganz gelesen und dann gemessen wird (ein grosser oder endloser Strom belegt Speicher); ein
ehrliches Content-Length ueber der Grenze, das trotzdem gelesen wird; ein Koerper genau an der Grenze, der abgelehnt
wird; ein Sendefehler, der vom Lesen des Verlaufs spricht; eine Leiste, die hoeher als das Fenster ist.
"""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import assistent, daten, huelle
from spaces.marketing.api.oberflaeche import sprache as sprache_modul
from spaces.marketing.chat import verteiler

KEY = "test-ui-schluessel-koerper"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
NEU = "neu-5678"
B1 = "dddddddd-4444-4444-8444-444444444444"
GRENZE = assistent.LEISTE_KOERPER_MAX


class Strom:
    """Unechte Anfrage fuer _koerper: Kopfzeilen und ein Strom, der zaehlt, wie viele Stuecke er herausgegeben hat."""

    def __init__(self, stuecke: list[bytes], kopf: dict | None = None):
        self.headers = kopf or {}
        self._stuecke = stuecke
        self.gegeben = 0

    async def stream(self):
        for s in self._stuecke:
            self.gegeben += 1
            yield s


def _lesen(anfrage: Strom) -> dict:
    return asyncio.run(assistent._koerper(anfrage))


def _genau(groesse: int) -> bytes:
    """Gueltiges JSON mit einer Nachricht, aufgefuellt auf genau `groesse` Bytes."""
    leer = json.dumps({"nachricht": "Hallo", "f": ""}).encode()
    roh = json.dumps({"nachricht": "Hallo", "f": "x" * (groesse - len(leer))}).encode()
    assert len(roh) == groesse
    return roh


# --- Grenze beim Lesen --------------------------------------------------------------------------

def test_ehrliches_content_length_ueber_der_grenze_liest_nichts():
    anfrage = Strom([b"x" * 1024] * 20, {"content-length": str(GRENZE + 1)})
    assert _lesen(anfrage) == {} and anfrage.gegeben == 0


@pytest.mark.parametrize("kopf", [{}, {"content-length": "10"}, {"content-length": "kaputt"}],
                         ids=["ohne_laenge", "falsche_laenge", "unlesbare_laenge"])
def test_strom_ohne_brauchbare_laenge_bricht_an_der_grenze_ab(kopf):
    anfrage = Strom([b"x" * 1024] * 100, kopf)                     # 100 KB, chunked oder mit falschem Kopf
    assert _lesen(anfrage) == {}
    assert anfrage.gegeben == GRENZE // 1024 + 1                    # das erste Stueck ueber der Grenze, dann Schluss


def test_koerper_genau_an_der_grenze_gilt():
    roh = _genau(GRENZE)
    stuecke = [roh[i:i + 1000] for i in range(0, len(roh), 1000)]
    anfrage = Strom(stuecke, {"content-length": str(len(roh))})
    assert _lesen(anfrage)["nachricht"] == "Hallo" and anfrage.gegeben == len(stuecke)
    assert _lesen(Strom([roh]))["nachricht"] == "Hallo"            # auch ohne Content-Length


@pytest.mark.parametrize("roh", [b"", b"kein json", b"[1, 2]"], ids=["leer", "kein_json", "liste"])
def test_unbrauchbarer_koerper_ist_leer(roh):
    assert _lesen(Strom([roh])) == {}


# --- Ueber die Wege -----------------------------------------------------------------------------

@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    gerufen = {"bitten": [], "marke_chat": []}

    def _anlegen(felder):
        gerufen["bitten"].append(felder)
        return {"id": B1, "status": "offen", "weitergereicht": None}

    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": NEU, "name": "Beispiel", "aktiv": False}])
    monkeypatch.setattr(daten, "chat_bitte", lambda m, bezug, n, quelle="leiste":
                        verteiler.annehmen(_anlegen, m, bezug, n, quelle=quelle))
    monkeypatch.setattr(daten, "chat_verlauf", lambda m, limit=40: [])
    monkeypatch.setattr(daten, "marke_chat", lambda m, n: gerufen["marke_chat"].append((m, n)) or B1)
    return gerufen


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, roh: bytes):
    return c.post(pfad, headers={**H, "X-CSRF": huelle.csrf_marke()}, content=roh)


@pytest.mark.parametrize("pfad", ["/oberflaeche/chat", "/oberflaeche/chat/marke"])
def test_wege_lehnen_zu_grossen_koerper_ab_und_nehmen_ihn_an_der_grenze(c, d, pfad):
    r = _post(c, pfad, _genau(GRENZE + 1))
    assert r.status_code == 422 and r.json()["grund"] == assistent.TEXTE["de"]["f_leer"] and d["bitten"] == []
    r = _post(c, pfad, _genau(GRENZE))
    assert r.status_code == 200 and r.json() == {"kennung": f"bitte:{B1}"} and len(d["bitten"]) == 1


def test_einrichtung_lehnt_zu_grossen_koerper_ab(c, d):
    r = _post(c, f"/oberflaeche/chat/marke?einrichtung={NEU}", _genau(GRENZE + 1))
    assert r.status_code == 422 and d["marke_chat"] == []
    assert _post(c, f"/oberflaeche/chat/marke?einrichtung={NEU}", _genau(GRENZE)).status_code == 200


# --- Sendefehler mit eigenem Text ---------------------------------------------------------------

def _weg(*_w, **_k):
    raise daten.DatenFehler("nicht_erreichbar")


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_sendefehler_spricht_vom_senden_lesen_vom_lesen(c, d, monkeypatch, sprache):
    c.cookies.set(sprache_modul.COOKIE, sprache)
    senden = assistent.TEXTE[sprache]["js_nicht_angekommen"]
    lesen = assistent.TEXTE[sprache]["f_nicht_lesbar"]
    assert senden != lesen
    koerper = json.dumps({"nachricht": "Hallo", "bezug": {"bereich": "plan"}}).encode()
    monkeypatch.setattr(daten, "chat_bitte", _weg)                          # Speichern scheitert
    r = _post(c, "/oberflaeche/chat", koerper)
    assert r.status_code == 503 and r.json()["grund"] == senden
    monkeypatch.setattr(daten, "firmen", _weg)                              # Firmenliste beim Senden nicht lesbar
    r = _post(c, "/oberflaeche/chat", koerper)
    assert r.status_code == 503 and r.json()["grund"] == senden
    r = c.get("/oberflaeche/chat.json", headers=H)                          # Lesen behaelt seinen Text
    assert r.status_code == 503 and r.json()["grund"] == lesen


def test_sendefehler_in_der_einrichtung(c, d, monkeypatch):
    senden = assistent.TEXTE["de"]["js_nicht_angekommen"]
    koerper = json.dumps({"nachricht": "Hallo"}).encode()
    monkeypatch.setattr(daten, "marke_chat", _weg)
    r = _post(c, f"/oberflaeche/chat/marke?einrichtung={NEU}", koerper)
    assert r.status_code == 503 and r.json()["grund"] == senden
    monkeypatch.setattr(daten, "einrichtungen", _weg)
    r = _post(c, f"/oberflaeche/chat/marke?einrichtung={NEU}", koerper)
    assert r.status_code == 503 and r.json()["grund"] == senden
    r = c.get(f"/oberflaeche/chat/marke.json?einrichtung={NEU}", headers=H)
    assert r.status_code == 503 and r.json()["grund"] == assistent.TEXTE["de"]["f_nicht_lesbar"]


# --- Hoehe der Leiste ---------------------------------------------------------------------------

def test_leiste_passt_ins_fenster():
    stil = huelle.STIL
    block = stil[stil.index("/* Gemeinsame Chat-Leiste (08.12.)"):]
    # Klappe (min-height 2.2rem) und Abstand (gap 6px) stehen ueber dem Chatfenster, die Leiste klebt bei top: 1rem
    assert "min-height: 2.2rem" in block and "gap: 6px" in block
    assert ".mit-chat .vm-chat { height: calc(100vh - 2rem - 2.2rem - 6px); }" in block
    # unter 1100 px gilt weiter die niedrigere Hoehe (die neue Regel ist spezifischer als die alte in der Abfrage)
    assert "@media (max-width: 1100px) { .mit-chat .vm-chat { height: 60vh; } }" in block
    alt = stil[:stil.index("/* Gemeinsame Chat-Leiste (08.12.)")]
    assert ".vm-chat { display: flex; flex-direction: column; height: calc(100vh - 2rem);" in alt   # unveraendert

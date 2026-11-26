"""Marketing-Oberflaeche, K13: Uebergaben aus Rowboat mit Ja/Nein. Ohne Netz und ohne sales-claw: der einzige
Netzgriff (`uebergaben._sales`) ist eine Attrappe. Firmen und Konzepte sind erfunden; es entsteht kein Auftrag.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Ja ohne Kosten-Schalter, ohne CSRF oder fuer eine Uebergabe, die die Seite nicht gezeigt hat (fremde
Firma, nicht mehr offen); ein Konzepttext, der ungemaskiert in die Seite gelangt; eine Seite, die ohne
Verbindung etwas anfragt; ein Schluessel, der in der Seite steht.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, uebergaben

KEY = "test-ui-schluessel"
SALES_KEY = "test-sales-uebergabe-schluessel"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
UID = "abcdef01-2345-4678-8abc-def012345678"
FREMD = "abcdef01-2345-4678-8abc-def0123456ff"
SEITE = "/oberflaeche/uebergaben"


def uebergabe(**ueber):
    u = {"id": UID, "vorgang": UID[:8], "erstellt_am": "2026-11-26T09:00:00+00:00", "alter_s": 60,
         "thema": "Frühjahrsputz <b>jetzt</b>", "minuten": 4, "zielgruppe": "Nachbarn", "hook": "Schon gewusst?",
         "kernaussage": "Sauber spart Zeit.", "abschluss": "Komm vorbei.", "firma": "alpha", "name": "putz",
         "pfad": "knowledge/Konzepte/putz.html", "konzept_auftrag": "",
         "stufen": [{"name": "Start", "szenen": [{"kurz": "Besen", "bildart": "slide", "notiz": ""}]}],
         "fehler": "", "frueher_auftrag": "", "doppelt": False, "doppelt_satz": ""}
    u.update(ueber)
    return u


class Sales:
    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.mandant = "alpha"
        self.liste = [uebergabe()]
        self.antworten = {"/api/uebergaben/ja": (200, {"ergebnis": "ok", "auftrag": "0badc0de", "id": "x"}),
                          "/api/uebergaben/nein": (200, {"ergebnis": "verworfen"})}
        self.kaputt = False

    def __call__(self, methode, pfad, rumpf=None):
        self.aufrufe.append((methode, pfad, rumpf))
        if self.kaputt:
            raise uebergaben.SalesFehler("nicht_erreichbar")
        if methode == "GET":
            return 200, {"mandant": self.mandant, "uebergaben": self.liste}
        return self.antworten[pfad]

    def posts(self):
        return [x for x in self.aufrufe if x[0] == "POST"]


@pytest.fixture
def s(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setenv(uebergaben.URL_ENV, "http://sales.example:8791")
    monkeypatch.setenv(uebergaben.KEY_ENV, SALES_KEY)
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    sales = Sales()
    monkeypatch.setattr(uebergaben, "_sales", sales)
    return sales


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, werte):
    return c.post(pfad, headers=H, data={"csrf": huelle.csrf_marke(), **werte}, follow_redirects=False)


def test_seite_zeigt_karte_maskiert_mit_knoepfen(c, s):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    assert "Frühjahrsputz &lt;b&gt;jetzt&lt;/b&gt;" in r.text and "<b>jetzt</b>" not in r.text
    assert f'action="{SEITE}/ja"' in r.text and f'action="{SEITE}/nein"' in r.text
    assert f'value="{UID}"' in r.text and "Besen" in r.text
    assert SALES_KEY not in r.text
    assert 'href="/oberflaeche/uebergaben"' in r.text           # im Menue


def test_menue_und_sprachen():
    assert ("/uebergaben", "menue_uebergaben") in huelle.MENUE
    assert set(uebergaben.TEXTE["de"]) == set(uebergaben.TEXTE["en"])
    assert uebergaben in oberflaeche.MODULE_MIT_TEXTEN


def test_schalter_aus_ja_gesperrt_nein_offen(c, s, monkeypatch):
    monkeypatch.delenv(bestellen.SCHALTER_ENV)
    t = c.get(SEITE, headers=H).text
    assert "das Ja ist gesperrt" in t
    r = _post(c, f"{SEITE}/ja", {"id": UID})
    assert r.status_code == 422 and s.posts() == []
    assert _post(c, f"{SEITE}/nein", {"id": UID}).status_code == 303
    assert s.posts() == [("POST", "/api/uebergaben/nein", {"id": UID})]


def test_ohne_verbindung_keine_anfrage(c, s, monkeypatch):
    monkeypatch.delenv(uebergaben.KEY_ENV)
    assert "noch nicht eingerichtet" in c.get(SEITE, headers=H).text
    assert _post(c, f"{SEITE}/nein", {"id": UID}).status_code == 422
    assert s.aufrufe == []


def test_andere_firma_keine_knoepfe_und_kein_ja(c, s):
    s.mandant = "beta"
    t = c.get(SEITE, headers=H).text
    assert "„beta“" in t and f"{SEITE}/ja" not in t
    assert _post(c, f"{SEITE}/ja", {"id": UID}).status_code == 422
    assert s.posts() == []


def test_ja_nur_fuer_gezeigte_offene_uebergabe(c, s):
    assert _post(c, f"{SEITE}/ja", {"id": FREMD}).status_code == 422
    assert _post(c, f"{SEITE}/ja", {"id": "kein-uuid"}).status_code == 422
    assert s.posts() == []


def test_ja_legt_an_und_meldet(c, s):
    r = _post(c, f"{SEITE}/ja", {"id": UID})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?u=ok&a=0badc0de"
    assert s.posts() == [("POST", "/api/uebergaben/ja", {"id": UID})]
    assert "Auftrag 0badc0de ist angelegt" in c.get(r.headers["location"], headers=H).text


def test_ja_abgelehnt_zeigt_satz_aus_sales(c, s):
    s.antworten["/api/uebergaben/ja"] = (409, {"fehler": "Heute sind schon genug Videos bestellt.",
                                              "ergebnis": "abgelehnt"})
    r = _post(c, f"{SEITE}/ja", {"id": UID})
    assert r.status_code == 422 and "Heute sind schon genug Videos bestellt." in r.text


def test_ja_ausfall_sagt_unklar(c, s):
    s.antworten["/api/uebergaben/ja"] = (503, {"fehler": "x"})
    r = _post(c, f"{SEITE}/ja", {"id": UID})
    assert r.status_code == 503 and "unklar" in r.text


def test_ohne_csrf_nichts(c, s):
    r = c.post(f"{SEITE}/ja", headers=H, data={"id": UID}, follow_redirects=False)
    assert r.status_code == 403 and s.aufrufe == []


def test_sales_nicht_erreichbar_seite_bleibt(c, s):
    s.kaputt = True
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and "lassen sich gerade nicht abrufen" in r.text


def test_netzgriff_folgt_keiner_umleitung_und_traegt_schluessel(monkeypatch):
    """_sales selbst, gegen einen eingesetzten Oeffner: Schluessel im Kopf, Ziel nur unter der eingestellten URL."""
    monkeypatch.setenv(uebergaben.URL_ENV, "http://sales.example:8791/")
    monkeypatch.setenv(uebergaben.KEY_ENV, SALES_KEY)
    gesehen = {}

    class Antwort:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b'{"mandant": "alpha", "uebergaben": []}'

    class Oeffner:
        def open(self, anfrage, timeout):
            gesehen["url"], gesehen["kopf"] = anfrage.full_url, anfrage.get_header("Authorization")
            return Antwort()

    monkeypatch.setattr(uebergaben.urllib.request, "build_opener", lambda *h: Oeffner())
    assert uebergaben.offene() == ("alpha", [])
    assert gesehen == {"url": "http://sales.example:8791/api/uebergaben", "kopf": f"Bearer {SALES_KEY}"}

"""Marketing-Oberflaeche, M2: Chat-Leiste mit dem gemeinsamen Chatfenster <vm-chat>. Ohne Datenbank und ohne
Modell: daten.* sind Attrappen, Firmen und Saetze sind erfunden; es entsteht keine Runde und nichts geht hinaus.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Skript auf einer Seite ohne Leiste; zwei Leisten auf einer Seite (CM1); der Faden Allgemein mit laufender Einrichtung
oder ungeprueftem Seitennamen; eine Kopie von vm-chat.js statt der gemeinsamen Datei; eine Bitte ohne
CSRF oder ohne Schluessel; ein Befehl (Marke anlegen), der ueber die Leiste durchgeht; ein Verlauf, der
Bearbeitungs-Auftraege oder fremde Firmen zeigt; ein Schluessel in der Seite.
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import assistent, daten, huelle

KEY = "test-ui-schluessel-leiste"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}, {"id": "beta", "name": "Beta KG", "aktiv": True}]
R1 = "aaaaaaaa-1111-4111-8111-111111111111"


def marke(**ueber):
    d = {"name": "Alpha", "laeuft": False, "auftraege": [
        {"id": R1, "art": "chat", "nachricht": "Wärmer bitte", "antwort": "Vorschlag liegt oben.",
         "hinweise": ["Kontrast geprüft"], "status": "fertig"},
        {"id": "b", "art": "bearbeitung", "nachricht": "Formular", "status": "fertig"},
        {"id": "c", "art": "chat", "nachricht": "Und die Schrift?", "antwort": None, "status": "in_arbeit"}]}
    d.update(ueber)
    return d


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    gerufen = {"marke": [], "chat": []}

    def _marke(m):
        gerufen["marke"].append(m)
        return marke()

    def _chat(m, n):
        gerufen["chat"].append((m, n))
        return "bbbbbbbb-2222-4222-8222-222222222222"

    monkeypatch.setattr(daten, "marke", _marke)
    monkeypatch.setattr(daten, "marke_chat", _chat)
    return gerufen


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _senden(c, text, csrf=True, firma=None):
    kopf = {**H, **({"X-CSRF": huelle.csrf_marke()} if csrf else {})}
    if firma:
        c.cookies.set(huelle.COOKIE_FIRMA, firma)
    return c.post("/oberflaeche/chat/marke", headers=kopf, content=json.dumps({"nachricht": text}))


def test_marke_seite_hat_leiste_und_nur_sie_skript(c, d):
    r = c.get("/oberflaeche/marke", headers=H)
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1]
    assert '<vm-chat titel="Marken-Assistent"' in r.text and 'data-stand="/oberflaeche/chat/marke.json"' in r.text
    assert '<script src="/oberflaeche/chat/vm-chat.js" defer></script>' in r.text
    assert f'data-csrf="{huelle.csrf_marke()}"' in r.text and KEY not in r.text
    assert "<script>" not in r.text                                    # kein Inline-Skript
    assert r.text.count("<vm-chat ") == 1 and "chat/allgemein" not in r.text   # CM1: Marke behaelt ihren Faden


def test_skripte_sind_die_gemeinsame_datei(c, d):
    r = c.get("/oberflaeche/chat/vm-chat.js", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.content == assistent.VM_CHAT.read_bytes()
    assert assistent.VM_CHAT.as_posix().endswith("spaces/coding/seite/vm-chat.js")
    assert c.get("/oberflaeche/chat/leiste.js", headers=H).status_code == 200
    assert c.get("/oberflaeche/chat/andere.js", headers=H).status_code == 404
    assert c.get("/oberflaeche/chat/vm-chat.js").status_code == 401



def test_ohne_gemeinsame_datei_bleibt_die_seite_ohne_leiste(c, d, monkeypatch, tmp_path):
    # Schlanker Checkout (nur spaces/marketing): keine Leiste, kein Skript, Seite bleibt heil
    monkeypatch.setattr(assistent, "VM_CHAT", tmp_path / "fehlt.js")
    r = c.get("/oberflaeche/marke", headers=H)
    assert r.status_code == 200
    assert "<vm-chat" not in r.text and "mit-chat" not in r.text and "<script" not in r.text
    assert "script-src" not in r.headers.get("content-security-policy", "")

def test_stand_zeigt_nur_chat_runden_der_gewaehlten_firma(c, d):
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    r = c.get("/oberflaeche/chat/marke.json", headers=H)
    assert r.status_code == 200 and d["marke"] == ["beta"]
    v = r.json()["verlauf"]
    assert [z["satz"] for z in v] == ["Wärmer bitte", "Und die Schrift?"]
    assert v[0] == {"id": R1, "satz": "Wärmer bitte", "text": "Vorschlag liegt oben.\nKontrast geprüft", "status": "fertig"}
    assert c.get("/oberflaeche/chat/unbekannt.json", headers=H).status_code == 404
    assert c.get("/oberflaeche/chat/marke.json").status_code == 401


def test_senden_nur_mit_csrf(c, d):
    assert _senden(c, "Hallo", csrf=False).status_code == 403
    kopf = {**H, "X-CSRF": huelle.csrf_marke(), "Sec-Fetch-Site": "cross-site"}
    assert c.post("/oberflaeche/chat/marke", headers=kopf, content='{"nachricht": "x"}').status_code == 403
    assert d["chat"] == []


def test_senden_legt_runde_fuer_die_firma_an(c, d):
    r = _senden(c, "  Mach die Farben wärmer  ", firma="beta")
    assert r.status_code == 200 and r.json() == {"auftrag": "bbbbbbbb-2222-4222-8222-222222222222"}
    assert d["chat"] == [("beta", "Mach die Farben wärmer")]


@pytest.mark.parametrize("text,teil", [("/marke_neu Neue Firma", "Befehle"), ("", "Ohne Bitte"),
                                       ("x" * 2001, "zu lang")])
def test_senden_lehnt_befehle_und_unsinn_ab(c, d, text, teil):
    r = _senden(c, text)
    assert r.status_code == 422 and teil in r.json()["grund"] and d["chat"] == []


def test_senden_abgelehnt_zeigt_grund(c, d, monkeypatch):
    def _abgelehnt(m, n):
        raise daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    monkeypatch.setattr(daten, "marke_chat", _abgelehnt)
    r = _senden(c, "Noch was")
    assert r.status_code == 422 and r.json()["grund"] == "Der Assistent arbeitet gerade"


def test_daten_marke_chat_ruft_den_pult_weg(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    gesehen = {}

    def _pult(payload, x_pult_key=None):
        gesehen.update(payload)
        return {"auftrag": R1}

    monkeypatch.setattr(api_marke, "marke_chat", _pult)
    assert daten.marke_chat("alpha", "Wärmer") == R1
    assert gesehen == {"mandant": "alpha", "nachricht": "Wärmer", "kontext": {}}


def test_texte_beider_sprachen():
    assert set(assistent.TEXTE["de"]) == set(assistent.TEXTE["en"])


# --- Faden Allgemein (CM1) ----------------------------------------------------------------------

ALLGEMEIN = {"verlauf": [{"id": R1, "nachricht": "Was steht an?", "antwort": "Zwei Reels.", "hinweise": [],
                          "status": "fertig"}], "laeuft": False, "belegt": None}


@pytest.fixture
def g(d, monkeypatch):
    gerufen = {"stand": [], "chat": []}
    monkeypatch.setattr(daten, "allgemein", lambda m: gerufen["stand"].append(m) or ALLGEMEIN)
    monkeypatch.setattr(daten, "allgemein_chat", lambda m, n, seite="": gerufen["chat"].append((m, n, seite))
                        or "cccccccc-3333-4333-8333-333333333333")
    monkeypatch.setattr(daten, "plan", lambda m, von, bis: [])
    monkeypatch.setattr(daten, "kampagnen", lambda m: [])
    return gerufen


def test_plan_seite_hat_die_leiste_allgemein(c, g):
    r = c.get("/oberflaeche/plan", headers=H)
    assert r.status_code == 200
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.text.count("<vm-chat ") == 1 and '<vm-chat titel="Marketing-Assistent"' in r.text
    assert 'data-stand="/oberflaeche/chat/allgemein.json"' in r.text
    assert 'data-senden="/oberflaeche/chat/allgemein?seite=plan"' in r.text
    assert '<div class="mit-chat"><div class="haupt">' in r.text and "<script>" not in r.text and KEY not in r.text


def test_mit_leiste_bleibt_aus_wo_ein_eigener_assistent_steht():
    from starlette.requests import Request
    k = huelle.Kontext(request=Request({"type": "http", "path": "/", "query_string": b"", "headers": []}),
                       sprache="de")
    k.leiste = False                                     # Entwurf mit Assistent zum Entwurf
    assert huelle.mit_leiste(k, "/entwuerfe", "<p>x</p>") == "<p>x</p>" and not k.skript
    k.leiste, k.skript = True, True                      # Seite mit eigener Leiste (Marke)
    assert huelle.mit_leiste(k, "/marke", "<p>x</p>") == "<p>x</p>"
    k.skript = False
    aus = huelle.mit_leiste(k, "/unbekannt", "<p>x</p>")
    assert 'data-senden="/oberflaeche/chat/allgemein"' in aus and k.skript        # unbekannte Seite: kein Hinweis


def test_stand_allgemein_ohne_einrichtung(c, g):
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    r = c.get("/oberflaeche/chat/allgemein.json?einrichtung=fremd", headers=H)   # Einrichtung zaehlt hier nicht
    assert r.status_code == 200 and g["stand"] == ["beta"]
    assert r.json() == {"verlauf": [{"id": R1, "satz": "Was steht an?", "text": "Zwei Reels.", "status": "fertig"}],
                        "laeuft": False}


def test_senden_allgemein_mit_geprueftem_seitennamen(c, g):
    kopf = {**H, "X-CSRF": huelle.csrf_marke()}
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    r = c.post("/oberflaeche/chat/allgemein?seite=reels", headers=kopf,
               content=json.dumps({"nachricht": " Was fehlt? "}))
    assert r.status_code == 200 and r.json() == {"auftrag": "cccccccc-3333-4333-8333-333333333333"}
    c.post("/oberflaeche/chat/allgemein?seite=../x", headers=kopf, content=json.dumps({"nachricht": "Und?"}))
    assert g["chat"] == [("beta", "Was fehlt?", "reels"), ("beta", "Und?", "")]
    r = c.post("/oberflaeche/chat/allgemein", headers=kopf, content=json.dumps({"nachricht": "/plan_neu"}))
    assert r.status_code == 422 and "ändert nichts" in r.json()["grund"] and len(g["chat"]) == 2
    assert c.post("/oberflaeche/chat/allgemein", headers=H, content='{"nachricht": "x"}').status_code == 403


def test_daten_allgemein_chat_ruft_den_pult_weg(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    gesehen = []
    monkeypatch.setattr(api_marke, "allgemein_chat",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"auftrag": R1})
    assert daten.allgemein_chat("alpha", "Plan?", "plan") == R1
    assert daten.allgemein_chat("alpha", "Plan?") == R1
    assert gesehen == [{"mandant": "alpha", "nachricht": "Plan?", "kontext": {"seite": "plan"}},
                       {"mandant": "alpha", "nachricht": "Plan?", "kontext": {}}]

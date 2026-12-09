"""Marketing-Oberflaeche, M3: Marke anlegen ueber die Einrichtung (wie /marke_neu in Sales). Ohne Datenbank und
ohne Modell: daten.* sind Attrappen, Firmen und Namen sind erfunden; es entsteht keine Marke und nichts geht hinaus.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
"+ Neue Marke" ohne CSRF oder mit leerem Namen/kaputter Webseite; eine Einrichtung, die nicht laeuft, aber
trotzdem angezeigt, angelegt oder abgebrochen wird; Anlegen, waehrend der Assistent arbeitet oder bevor die API
es erlaubt; die Leiste einer Einrichtung, die mit der gewaehlten Firma spricht (oder mit einer beliebigen id);
ein Vorschlag der Einrichtung, der an der gewaehlten Firma landet; nach dem Anlegen kein Wechsel der Firma.
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import assistent, daten, huelle, marke

KEY = "test-ui-schluessel-m3"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
NEU = "neu-1234"
OFFEN = [{"id": NEU, "name": "Beispiel Werkstatt", "aktiv": False, "einrichtung": "laeuft"}]
V1 = "cccccccc-3333-4333-8333-333333333333"
STAND = {"schritte": [{"nr": 1, "titel": "Name", "erledigt": True, "offen": []},
                      {"nr": 2, "titel": "Rechtsangaben", "erledigt": False, "offen": ["Impressum"]}],
         "naechster": 2, "abschliessbar": False}


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    gerufen = {"marke": [], "neu": [], "ab": [], "abbr": [], "chat": [], "ueb": []}
    werte = {"stand": dict(STAND), "laeuft": False, "vorschlag": None}

    def _marke(m):
        gerufen["marke"].append(m)
        if m == NEU:
            return {"name": "Beispiel Werkstatt", "laeuft": werte["laeuft"], "einrichtung": "laeuft",
                    "einrichtung_stand": werte["stand"], "auftraege": [], "vorschlag": werte["vorschlag"]}
        return {"name": "Alpha", "laeuft": False, "auftraege": []}

    monkeypatch.setattr(daten, "marke", _marke)
    monkeypatch.setattr(daten, "einrichtungen", lambda: OFFEN)
    monkeypatch.setattr(daten, "marken_alle", lambda: [{**FIRMEN[0], "einrichtung": None}, *OFFEN])   # 09.12.
    monkeypatch.setattr(daten, "marke_neu", lambda n, w, v: gerufen["neu"].append((n, w, v)) or NEU)
    monkeypatch.setattr(daten, "einrichtung_abschliessen", lambda m, v: gerufen["ab"].append(m))
    monkeypatch.setattr(daten, "einrichtung_abbrechen", lambda m, v: gerufen["abbr"].append(m))
    monkeypatch.setattr(daten, "marke_chat", lambda m, n: gerufen["chat"].append((m, n)) or V1)
    monkeypatch.setattr(daten, "marke_uebernehmen", lambda m, vid, v: gerufen["ueb"].append((m, vid)))
    gerufen["werte"] = werte
    return gerufen


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, felder, csrf=True):
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(pfad, headers=H, data=felder, follow_redirects=False)


def test_marke_seite_hat_neue_marke_und_liste_in_einrichtung(c, d):
    # seit 09.12. stehen "Neue Marke" und der Weg in die Einrichtung im Reiter "Alle Marken"
    r = c.get("/oberflaeche/marke?ansicht=alle", headers=H)
    assert r.status_code == 200
    assert 'action="/oberflaeche/marke/neu"' in r.text and 'name="name"' in r.text
    assert f'href="/oberflaeche/marke?einrichtung={NEU}"' in r.text and "Beispiel Werkstatt" in r.text
    assert d["marke"] == []                                           # die Liste liest kein Profil


def test_neue_marke_startet_einrichtung_und_fuehrt_hin(c, d):
    r = _post(c, "/oberflaeche/marke/neu", {"name": "  Beispiel   Werkstatt ", "webseite": "https://beispiel.test"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/marke?einrichtung={NEU}"
    assert d["neu"] == [("Beispiel Werkstatt", "https://beispiel.test", marke.VON)]


@pytest.mark.parametrize("felder", [{"name": ""}, {"name": "x" * (marke.NAME_MAX + 1)},
                                    {"name": "Gut", "webseite": "beispiel.test"},
                                    {"name": "Gut", "webseite": "javascript:alert(1)"},
                                    {"name": "Gut", "webseite": "https://anna:erfunden@beispiel.test/"}])
def test_neue_marke_lehnt_falsches_ab(c, d, felder):
    assert _post(c, "/oberflaeche/marke/neu", felder).status_code == 422
    assert d["neu"] == []


def test_neue_marke_ohne_csrf_oder_schluessel(c, d):
    assert _post(c, "/oberflaeche/marke/neu", {"name": "Gut"}, csrf=False).status_code == 403
    assert c.post("/oberflaeche/marke/neu", data={"name": "Gut", "csrf": huelle.csrf_marke()},
                  follow_redirects=False).status_code == 401
    assert d["neu"] == []


def test_einrichtungsseite_zeigt_schritte_und_leiste_der_einrichtung(c, d):
    r = c.get(f"/oberflaeche/marke?einrichtung={NEU}", headers=H)
    assert r.status_code == 200
    # seit Task 7 Fortschritt "n von m fertig" statt "Schritt n von m"; Unbekanntes wie "Impressum" bleibt stehen
    assert "Beispiel Werkstatt – in Einrichtung" in r.text and "1 von 2 fertig" in r.text
    assert "Schritt 2 von 2" not in r.text and "es fehlt: Impressum" in r.text
    assert 'action="/oberflaeche/marke/einrichtung/abschliessen"' not in r.text      # noch nicht abschliessbar
    assert 'action="/oberflaeche/marke/einrichtung/abbrechen"' in r.text
    assert f'data-stand="/oberflaeche/chat/marke.json?einrichtung={NEU}"' in r.text
    assert f'data-senden="/oberflaeche/chat/marke?einrichtung={NEU}"' in r.text
    assert 'action="/oberflaeche/marke/neu"' not in r.text and "Profil bearbeiten" not in r.text
    assert d["marke"] == [NEU]


def test_anlegen_nur_wenn_erlaubt_und_assistent_frei(c, d):
    d["werte"]["stand"] = {**STAND, "abschliessbar": True}
    assert 'einrichtung/abschliessen' in c.get(f"/oberflaeche/marke?einrichtung={NEU}", headers=H).text
    d["werte"]["laeuft"] = True
    r = c.get(f"/oberflaeche/marke?einrichtung={NEU}", headers=H)
    assert 'einrichtung/abschliessen' not in r.text and "arbeitet gerade" in r.text


def test_unbekannte_einrichtung_zeigt_die_gewaehlte_firma(c, d):
    r = c.get("/oberflaeche/marke?einrichtung=gibt-es-nicht", headers=H)
    # "– in Einrichtung" ist der Kopf der Einrichtungsseite (der Hinweis "1 Marke ist in Einrichtung" bleibt)
    assert r.status_code == 200 and "– in Einrichtung" not in r.text and d["marke"] == ["alpha"]
    assert "einrichtung/abbrechen" not in r.text


def test_anlegen_setzt_firma_und_abbrechen_loescht_nichts(c, d):
    r = _post(c, "/oberflaeche/marke/einrichtung/abschliessen", {"einrichtung": NEU})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?angelegt=1"
    assert f"{huelle.COOKIE_FIRMA}={NEU}" in r.headers["set-cookie"] and d["ab"] == [NEU]
    r = _post(c, "/oberflaeche/marke/einrichtung/abbrechen", {"einrichtung": NEU})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?ansicht=alle&abgebrochen=1"
    assert "set-cookie" not in r.headers and d["abbr"] == [NEU]


@pytest.mark.parametrize("aktion", ["abschliessen", "abbrechen"])
def test_einrichtung_aktion_nur_fuer_laufende(c, d, aktion):
    assert _post(c, f"/oberflaeche/marke/einrichtung/{aktion}", {"einrichtung": "alpha"}).status_code == 422
    assert _post(c, f"/oberflaeche/marke/einrichtung/{aktion}", {"einrichtung": NEU}, csrf=False).status_code == 403
    assert d["ab"] == [] and d["abbr"] == []


def test_abschluss_abgelehnt_zeigt_grund(c, d, monkeypatch):
    def _nein(m, v):
        raise daten.DatenFehler("abgelehnt", "Impressum fehlt")
    monkeypatch.setattr(daten, "einrichtung_abschliessen", _nein)
    r = _post(c, "/oberflaeche/marke/einrichtung/abschliessen", {"einrichtung": NEU})
    assert r.status_code == 422 and "Impressum fehlt" in r.text and "set-cookie" not in r.headers


def test_leiste_spricht_nur_mit_laufender_einrichtung(c, d):
    kopf = {**H, "X-CSRF": huelle.csrf_marke()}
    r = c.post(f"/oberflaeche/chat/marke?einrichtung={NEU}", headers=kopf, content=json.dumps({"nachricht": "Hallo"}))
    assert r.status_code == 200 and d["chat"] == [(NEU, "Hallo")]
    r = c.post("/oberflaeche/chat/marke?einrichtung=alpha", headers=kopf, content=json.dumps({"nachricht": "Hallo"}))
    assert r.status_code == 422 and len(d["chat"]) == 1
    assert c.get(f"/oberflaeche/chat/marke.json?einrichtung={NEU}", headers=H).status_code == 200
    assert d["marke"][-1] == NEU
    assert c.get("/oberflaeche/chat/marke.json?einrichtung=fremd", headers=H).status_code == 422


def test_vorschlag_der_einrichtung_bleibt_bei_ihr(c, d):
    d["werte"]["vorschlag"] = {"id": V1, "vorschlag": {"akzent": "#123456"}}
    seite = c.get(f"/oberflaeche/marke?einrichtung={NEU}", headers=H).text
    assert f'name="einrichtung" value="{NEU}"' in seite and f'value="{V1}"' in seite
    r = _post(c, "/oberflaeche/marke/vorschlag", {"id": V1, "wahl": "uebernehmen", "einrichtung": NEU})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/marke?einrichtung={NEU}&uebernommen=1"
    assert d["ueb"] == [(NEU, V1)]
    assert _post(c, "/oberflaeche/marke/vorschlag",
                 {"id": V1, "wahl": "uebernehmen", "einrichtung": "fremd"}).status_code == 422


def test_daten_marke_neu_baut_den_befehl(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    gesehen = {}

    def _pult(payload, x_pult_key=None):
        gesehen.update(payload)
        return {"auftrag": V1, "einrichtung": {"id": NEU, "name": "Beispiel Werkstatt"}}

    monkeypatch.setattr(api_marke, "marke_chat", _pult)
    assert daten.marke_neu("Beispiel Werkstatt", "https://beispiel.test", "Betreiber") == NEU
    assert gesehen["nachricht"] == "/marke_neu Beispiel Werkstatt https://beispiel.test"
    assert gesehen["von"] == "Betreiber" and "mandant" not in gesehen
    monkeypatch.setattr(api_marke, "marke_chat", lambda payload, x_pult_key=None: {"auftrag": V1})
    with pytest.raises(daten.DatenFehler):
        daten.marke_neu("X", "", "Betreiber")


def test_texte_beider_sprachen():
    for texte in (marke.TEXTE, assistent.TEXTE):
        assert set(texte["de"]) == set(texte["en"])

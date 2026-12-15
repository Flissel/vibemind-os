"""Die Vorschau mit zwei Marken (hilfen/vorschau_marken.py, Welle 1b) baut, zeigt die Marke des Kopfs und schliesst
alles andere ab: was die Vorschau nicht nachstellt, erreicht weder Pult noch Datenbank (503).

Dazu der Querschnitts-Waechter: mit fester Marke nennt keine der Haupt-Seiten und JSON-Routen der Oberflaeche die
andere aktive Marke (weder Kennung noch Name noch ihre Inhalte).

Alle Marken, Kennungen und Adressen sind erfunden (vibemind, markeb, example.invalid). Die Attrappen der Vorschau
setzt der Test ueber monkeypatch ein, danach ist alles wieder wie vorher.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import plan as api_plan
from spaces.marketing.api import server
from spaces.marketing.api.oberflaeche import daten, editor, huelle
from spaces.marketing.tests.hilfen import vorschau_marken
from spaces.zugang import einlass

AUSWEIS = {"Authorization": "Bearer probe-ausweis"}
N_A = "11111111-aaaa-4bbb-8ccc-0000000000a1"     # Newsletter von vibemind
N_B = "22222222-aaaa-4bbb-8ccc-0000000000b2"     # Newsletter von markeb
FREMD = ("vibemind", "Probe A", "Reel von VibeMind")   # alles, was markeb nie sehen darf (ohne Gross/Klein)


def kopf(marke: str) -> dict:
    return {**AUSWEIS, einlass.KOPF_ORGANISATION: marke}


@pytest.fixture
def aufrufe(monkeypatch) -> list:
    """Ein echter Schreibweg (Pult: Plan anlegen) mit Zaehler; erreicht ihn die Vorschau, steht er hier."""
    gesehen: list = []
    monkeypatch.setattr(api_plan, "pult_anlegen", lambda **werte: gesehen.append(werte) or {"id": "x"})
    return gesehen


@pytest.fixture
def c(monkeypatch, aufrufe):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, "vorher")        # app_bauen setzt einen eigenen, danach gilt der alte
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-vorschau")   # mit Schluessel ginge ein echter Aufruf durch
    app = vorschau_marken.app_bauen(setzen=monkeypatch.setattr)
    yield TestClient(app)
    huelle.einlass_setzen(None)


def test_vorschau_baut_und_zeigt_die_marke_des_kopfs(c):
    r = c.get("/oberflaeche/newsletter", headers=kopf("markeb"))
    assert r.status_code == 200, r.text
    assert "Probe B" in r.text and "Probe A" not in r.text
    r = c.get("/oberflaeche/newsletter", headers=kopf("vibemind"))
    assert r.status_code == 200 and "Probe A" in r.text and "Probe B" not in r.text


def test_vorschau_schreibweg_antwortet_503_ohne_aufruf(c, aufrufe):
    form = {"csrf": huelle.csrf_marke(), "datum": "2026-12-20", "art": "newsletter", "titel": "Neu", "notiz": ""}
    r = c.post("/oberflaeche/plan/anlegen", headers=kopf("markeb"), data=form, follow_redirects=False)
    assert r.status_code == 503, r.text
    assert aufrufe == [], "nichts, was die Vorschau nicht nachstellt, erreicht das Pult"


def test_vorschau_editor_erreicht_das_pult_nicht(c, monkeypatch):
    """Der Editor ruft das Pult im Prozess ueber server.app (editor.pult), nicht ueber daten: auch das ist zu."""
    gerufen: list = []

    async def app(scope, empfangen, senden):
        gerufen.append(scope["path"])
        rumpf = b'{"inhalt": {"art": "newsletter", "status": "entwurf", "mandant": "markeb"}, "fassungen": []}'
        await senden({"type": "http.response.start", "status": 200,
                      "headers": [(b"content-type", b"application/json")]})
        await senden({"type": "http.response.body", "body": rumpf})
    monkeypatch.setattr(server, "app", app)
    r = c.get(f"/oberflaeche/editor/{N_B}", headers=kopf("markeb"))
    assert r.status_code == 503, r.text
    assert gerufen == []


# --- Querschnitts-Waechter: feste Marke nennt nie die andere -----------------------------------

INHALT = {N_A: ("vibemind", "Probe A"), N_B: ("markeb", "Probe B")}


async def _pult_zwei_marken(methode, pfad, koerper=None, roh=False):
    """Pult des Editors mit zwei Marken: /inhalte/<iid> wie die API, /medien/sichtbar nennt jede aktive Marke."""
    weg = pfad.partition("?")[0]
    teile = weg.split("/")
    if len(teile) > 2 and teile[1] == "inhalte":
        if teile[2] not in INHALT:
            raise editor.PultFehler("abgelehnt", "Unbekannter Inhalt")
        if methode == "GET" and len(teile) == 3:
            mandant, titel = INHALT[teile[2]]
            return {"inhalt": {"id": teile[2], "art": "newsletter", "status": "entwurf", "mandant": mandant,
                               "titel": titel},
                    "fassungen": [{"fassung": 1, "format": "bloecke", "bloecke": {"root": {}}, "felder": {},
                                   "urheber": "agent", "erstellt_am": "2026-12-14T09:00:00+00:00"}],
                    "rueckmeldungen": [], "pflichtteil": {}}
    if weg == "/medien/sichtbar":
        return {"sichtbar": [], "zuordnung": {},
                "mandanten": [{"id": f["id"], "name": f["name"]} for f in vorschau_marken.FIRMEN]}
    if weg == "/vorlagen":
        return {"vorlagen": []}
    raise editor.PultFehler("nicht_erreichbar")


# Haupt-Seiten (GET ohne Kennung im Pfad) und JSON-Routen; dazu der Editor eines eigenen Newsletters
WAECHTER_WEGE = ("/oberflaeche", "/oberflaeche/", "/oberflaeche/newsletter", "/oberflaeche/entwuerfe",
                 "/oberflaeche/editor", "/oberflaeche/vorlagen", "/oberflaeche/plan", "/oberflaeche/marke",
                 "/oberflaeche/reels", "/oberflaeche/podcast", "/oberflaeche/werkbank", "/oberflaeche/merkzettel",
                 "/oberflaeche/chat.json", f"/oberflaeche/editor/{N_B}",
                 f"/oberflaeche/editor/medien.json?iid={N_B}", f"/oberflaeche/editor/{N_B}/vorlagen.json",
                 f"/oberflaeche/editor/{N_B}/stand.json", f"/oberflaeche/editor/{N_B}/chat.json")
# Diese zeigen mit den Attrappen der Vorschau echten Inhalt (200), nicht nur eine Absage
WAECHTER_MIT_INHALT = ("/oberflaeche/newsletter", "/oberflaeche/reels", "/oberflaeche/plan", "/oberflaeche/marke",
                       "/oberflaeche/podcast", f"/oberflaeche/editor/{N_B}",
                       f"/oberflaeche/editor/medien.json?iid={N_B}")


def test_feste_marke_nennt_nie_die_andere(c, monkeypatch):
    monkeypatch.setattr(editor, "pult", _pult_zwei_marken)
    monkeypatch.setattr(editor, "_alle_bilder", lambda: [])
    gesehen = {}
    for weg in WAECHTER_WEGE:
        r = c.get(weg, headers=kopf("markeb"), follow_redirects=False)
        gesehen[weg] = r.status_code
        text = (r.text + " " + r.headers.get("location", "")).casefold()
        for fremd in FREMD:
            assert fremd.casefold() not in text, (weg, r.status_code, fremd)
    for weg in WAECHTER_MIT_INHALT:
        assert gesehen[weg] == 200, (weg, gesehen[weg])
    assert "Probe B" in c.get("/oberflaeche/newsletter", headers=kopf("markeb")).text
    # Gegenprobe: dieselben Wege nennen die andere Marke, wenn sie die Marke der Anfrage ist
    assert "Probe A" in c.get("/oberflaeche/newsletter", headers=kopf("vibemind")).text
    medien = c.get(f"/oberflaeche/editor/medien.json?iid={N_A}", headers=kopf("vibemind")).json()
    assert medien["mandanten"] == [{"id": "vibemind", "name": "VibeMind"}]

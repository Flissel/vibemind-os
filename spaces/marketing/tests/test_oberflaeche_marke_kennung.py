"""Editor und Wege ueber eine Kennung pruefen die Marke der Anfrage (Welle 1b, Aufgabe 4).

Legt der Einlass die Marke fest (Kopf `X-VibeMind-Organisation` oder Stufe scharf), oeffnen Editor, Plan,
Kampagne, Folge und Entwurf nur, was dieser Marke gehoert. Was einer anderen Marke gehoert, antwortet genau wie
eine unbekannte Kennung: 404, ohne einen Text, der es unterscheidet, und ohne einen aendernden Aufruf. Bilder
folgen der Regel aus medien_mandant (keine Zeile oder NULL = gemeinsam, logo-<marke>-<hex10> gehoert der Marke).
Ohne Kopf auf aus und melden bleibt alles wie bisher.

Ohne Datenbank und ohne Netz: das Pult des Editors (editor.pult), daten.* und medien_mandant.sicht sind Attrappen.
Alle Marken, Kennungen und Adressen sind erfunden (vibemind, markeb, example.invalid).
"""
from __future__ import annotations

import json
import re
import urllib.parse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import medien_mandant, oberflaeche
from spaces.marketing.api.oberflaeche import daten, editor, huelle
from spaces.marketing.tests.test_oberflaeche import KEY
from spaces.marketing.tests.test_oberflaeche_marke import FIRMEN, anmeldung, schluessel, stufe

PULT = "test-pult-schluessel-kennung"
N1 = "11111111-aaaa-4bbb-8ccc-000000000001"     # Newsletter von vibemind
N2 = "22222222-aaaa-4bbb-8ccc-000000000002"     # Newsletter von markeb
NX = "99999999-aaaa-4bbb-8ccc-000000000009"     # gibt es nicht
PID, PID_X = "33333333-aaaa-4bbb-8ccc-000000000003", "33333333-aaaa-4bbb-8ccc-00000000000f"
KID, KID_X = "44444444-aaaa-4bbb-8ccc-000000000004", "44444444-aaaa-4bbb-8ccc-00000000000f"
AID, AID_X = "55555555-aaaa-4bbb-8ccc-000000000005", "55555555-aaaa-4bbb-8ccc-00000000000f"
EDITOR = "/oberflaeche/editor"
FREMDES_LOGO = "logo-vibemind-0123456789.png"
GETEILT = "ast.jpg"
FEHLT = "nicht-da.png"
MANDANT = {N1: "vibemind", N2: "markeb"}


def inhalt(iid: str) -> dict:
    return {"inhalt": {"id": iid, "art": "newsletter", "status": "entwurf", "mandant": MANDANT[iid],
                       "titel": "Wintergruss"},
            "fassungen": [{"fassung": 3, "format": "bloecke", "bloecke": {"root": {"type": "EmailLayout", "data": {}}},
                           "felder": {"betreff": "Hallo", "vorschautext": "Neu"}, "urheber": "agent",
                           "erstellt_am": "2026-12-01T10:00:00+00:00"}],
            "rueckmeldungen": [], "pflichtteil": {"impressum": "Beispielweg 1"}}


class Pult:
    """Attrappe fuer editor.pult: N1 und N2 gibt es, jede andere Kennung ist unbekannt (wie die API: 404)."""

    def __init__(self):
        self.aufrufe: list[tuple] = []

    async def __call__(self, methode, pfad, koerper=None, roh=False):
        self.aufrufe.append((methode, pfad, koerper))
        weg = pfad.partition("?")[0]
        teile = weg.split("/")
        if len(teile) > 2 and teile[1] == "inhalte" and teile[2] not in MANDANT and teile[2] != "aus_vorlage":
            raise editor.PultFehler("abgelehnt", "Unbekannter Inhalt")
        if methode == "GET" and len(teile) == 3 and teile[1] == "inhalte":
            return inhalt(teile[2])
        if roh:
            return b"<p>Vorschau</p>", "text/html; charset=utf-8"
        if weg == "/medien/sichtbar":         # wie die API: jede aktive Marke in "mandanten"
            return {"sichtbar": [], "zuordnung": {}, "mandanten": [{"id": f["id"], "name": f["name"]}
                                                                   for f in FIRMEN if f["aktiv"]]}
        if weg == "/vorlagen":
            return {"vorlagen": []}
        if weg.endswith("/pruefung"):
            return {"befunde": []}
        return {"fassung": 4}

    def schreibend(self):
        return [a for a in self.aufrufe if a[0] == "POST"]


class Daten:
    """Attrappe fuer daten.*: Plan, Kampagne, Folge und Entwurf gehoeren vibemind; merkt sich jeden Aufruf."""

    def __init__(self):
        self.aufrufe: list[tuple] = []

    def einsetzen(self, monkeypatch):
        def mach(name, holen):
            def f(*werte):
                self.aufrufe.append((name, *werte))
                return holen(*werte)
            monkeypatch.setattr(daten, name, f)
        eintrag = {"id": PID, "datum": "2026-12-20", "art": "newsletter", "titel": "Alt", "notiz": "",
                   "status": "geplant"}
        mach("firmen", lambda: list(FIRMEN))
        mach("plan", lambda m, von, bis: [eintrag] if m == "vibemind" else [])
        mach("plan_aendern", lambda pid, aenderung: "geplant")
        mach("kampagnen", lambda m: [{"id": KID, "status": "geplant"}] if m == "vibemind" else [])
        mach("kampagne_status", lambda kid, status: None)
        mach("podcast", lambda m: [{"id": AID, "status": "offen", "titel": "Folge"}] if m == "vibemind" else [])
        mach("folge_abbrechen", lambda aid: None)

        def entwurf(iid):
            if iid not in MANDANT:
                raise daten.DatenFehler("abgelehnt", "Unbekannter Inhalt")
            return inhalt(iid)
        mach("entwurf", entwurf)
        mach("einreichen", lambda iid, von: None)
        mach("chat_senden", lambda iid, nachricht: {"auftrag": "a1"})
        mach("chat_stand", lambda iid: {"laeuft": False, "verlauf": []})
        mach("bilder", lambda m: [])

    def aendernd(self) -> list[tuple]:
        return [x for x in self.aufrufe
                if x[0] in ("plan_aendern", "kampagne_status", "folge_abbrechen", "einreichen", "chat_senden")]


@pytest.fixture(autouse=True)
def _einlass_zuruecksetzen():
    yield
    huelle.einlass_setzen(None)


@pytest.fixture
def p(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setenv(daten.PULT_ENV, PULT)
    monkeypatch.delenv(editor.BASIS_ENV, raising=False)
    attrappe = Pult()
    monkeypatch.setattr(editor, "pult", attrappe)
    return attrappe


@pytest.fixture
def d(monkeypatch, p):
    attrappe = Daten()
    attrappe.einsetzen(monkeypatch)
    return attrappe


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


@pytest.fixture
def bilder(monkeypatch, tmp_path):
    """Jedes Bild ausser nicht-da.png liegt als Datei vor; markeb hat keine eigene Zeile in medien_mandant."""
    datei = tmp_path / "bild.png"
    datei.write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(editor.medien, "_bild_datei", lambda n: None if n == FEHLT else str(datei))
    gefragt: list[str] = []

    def sicht(mandant):
        gefragt.append(mandant)
        return {"name": mandant, "eigene": set(), "fremde": set(), "gemeinsam": set()}
    monkeypatch.setattr(medien_mandant, "sicht", sicht)
    return gefragt


def json_post(c, pfad, koerper, kopf):
    return c.post(pfad, headers={**kopf, "X-CSRF": huelle.csrf_marke()}, content=json.dumps(koerper))


def form_post(c, pfad, werte, kopf):
    return c.post(pfad, headers=kopf, data={"csrf": huelle.csrf_marke(), **werte}, follow_redirects=False)


SPEICHERN = {"basis_fassung": 3, "dokument": {"root": {}}, "betreff": "B", "vorschautext": "V"}
SCHREIBEND = (("speichern", SPEICHERN), ("seite", {**SPEICHERN, "seite": {"ebenen": []}}), ("einreichen", {}),
              ("zurueckziehen", {}), ("marke-hinweis-aus", {}), ("gestaltung", {"gestaltung": {}}),
              ("chat", {"nachricht": "Mach den Titel größer"}),
              ("chat/rueckgaengig", {"auftrag": AID}), ("chat/stopp", {"art": "behalten"}),
              ("export/vorschau", {"flaechen": []}), ("export", {"bestaetigt": True, "flaechen": []}),
              ("vorlage", {"vorlage": "herbst", "art": "neu", "titel": "Neu"}),
              ("wiederherstellen", {"fassung": 2, "basis_fassung": 3}),
              ("medien/zuordnung", {"name": GETEILT, "mandant": None}))
LESEND = ("chat.json", "stand.json", "vorlagen.json", "pruefung?fassung=3")


# --- Editor ------------------------------------------------------------------------------------

def test_editor_fremder_inhalt_404(c, p, d, bilder):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    fremd, unbekannt = c.get(f"{EDITOR}/{N1}", headers=kopf), c.get(f"{EDITOR}/{NX}", headers=kopf)
    assert fremd.status_code == 404 and "<script" not in fremd.text
    assert (unbekannt.status_code, unbekannt.text) == (fremd.status_code, fremd.text)
    assert "vibemind" not in fremd.text and "Wintergruss" not in fremd.text
    for weg, koerper in SCHREIBEND:
        r = json_post(c, f"{EDITOR}/{N1}/{weg}", koerper, kopf)
        assert r.status_code == 404, (weg, r.text)
        u = json_post(c, f"{EDITOR}/{NX}/{weg}", koerper, kopf)
        assert (u.status_code, u.json()) == (404, r.json()), weg
    for weg in LESEND:
        r = c.get(f"{EDITOR}/{N1}/{weg}", headers=kopf)
        assert r.status_code == 404, (weg, r.text)
    assert c.get(f"{EDITOR}/medien.json?iid={N1}", headers=kopf).status_code == 404
    for weg in ("vorschau?fassung=3&format=mail", "vorlage-bild/herbst"):
        r, u = c.get(f"{EDITOR}/{N1}/{weg}", headers=kopf), c.get(f"{EDITOR}/{NX}/{weg}", headers=kopf)
        assert r.status_code == 404 and (u.status_code, u.text) == (404, r.text), weg
        assert r.headers["content-security-policy"].startswith("sandbox")
    assert p.schreibend() == [], "kein schreibender Aufruf fuer einen fremden Inhalt"
    assert all(a[1] == f"/inhalte/{N1}" or a[1] == f"/inhalte/{NX}" for a in p.aufrufe), p.aufrufe


def test_editor_eigener_inhalt_geht(c, p, d, bilder, monkeypatch):
    stufe("melden", {"vibemind", "markeb"})
    monkeypatch.setenv(editor.BASIS_ENV, "https://marketing.example.invalid")
    kopf = anmeldung("markeb")
    r = c.get(f"{EDITOR}/{N2}", headers=kopf)
    assert r.status_code == 200, r.text
    assert '"mandant": {"id": "markeb"' in r.text
    r = json_post(c, f"{EDITOR}/{N2}/speichern", SPEICHERN, kopf)
    assert r.status_code == 200 and r.json() == {"fassung": 4}
    assert p.schreibend()[-1][1] == f"/inhalte/{N2}/bloecke"
    assert json_post(c, f"{EDITOR}/{N2}/chat", {"nachricht": "Kürzer"}, kopf).status_code == 200
    assert json_post(c, f"{EDITOR}/{N2}/einreichen", {}, kopf).status_code == 200
    assert c.get(f"{EDITOR}/{N2}/stand.json", headers=kopf).status_code == 200
    # die Vorschau holt ihre Bilder ueber eine Adresse, die an markeb gebunden ist
    r = c.get(f"{EDITOR}/{N2}/vorschau?fassung=3&format=mail", headers=kopf)
    assert r.status_code == 200
    abfrage = urllib.parse.parse_qs(p.aufrufe[-1][1].partition("?")[2])
    assert re.fullmatch(r"https://marketing\.example\.invalid/oberflaeche/editor/bild/\d+\.[0-9a-f]{64}/markeb/",
                        abfrage["bild_basis"][0])


def test_editor_medien_fremd_404(c, p, d, bilder, monkeypatch):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    r = c.get(f"{EDITOR}/medien/{FREMDES_LOGO}", headers=kopf)
    u = c.get(f"{EDITOR}/medien/{FEHLT}", headers=kopf)
    assert r.status_code == 404 and (u.status_code, u.text) == (404, r.text), "fremd wie fehlend"
    assert c.get(f"{EDITOR}/medien/{GETEILT}", headers=kopf).status_code == 200
    assert c.get(f"{EDITOR}/medien/logo-markeb-0123456789.png", headers=kopf).status_code == 200
    assert bilder and set(bilder) == {"markeb"}
    # die abgeschottete Vorschau (ohne Schluessel): die an markeb gebundene Adresse zeigt nur Bilder von markeb
    monkeypatch.setenv(editor.BASIS_ENV, "https://marketing.example.invalid")
    basis = urllib.parse.urlsplit(editor.bild_basis("markeb")).path
    assert c.get(f"{basis}{GETEILT}").status_code == 200
    assert c.get(f"{basis}{FREMDES_LOGO}").status_code == 404
    umgeschrieben = basis.replace("/markeb/", "/vibemind/")
    assert c.get(f"{umgeschrieben}{FREMDES_LOGO}").status_code == 404, "die Marke ist Teil der Signatur"
    assert c.get(f"{EDITOR}/bild/{editor.bild_token(marke='markeb')}/{GETEILT}").status_code == 404
    # ohne Marke bleibt die bisherige Adresse, wie sie ist
    assert c.get(f"{EDITOR}/bild/{editor.bild_token()}/{FREMDES_LOGO}").status_code == 200
    assert editor.bild_basis().endswith(f"/oberflaeche/editor/bild/{editor.bild_token()}/")


def test_editor_medien_json_nennt_nur_die_eigene_marke(c, p, d, bilder, monkeypatch):
    """/medien/sichtbar nennt jede aktive Marke; bei fester Marke reicht der Editor nur ihren Eintrag weiter."""
    stufe("melden", {"vibemind", "markeb"})
    monkeypatch.setattr(editor, "_alle_bilder", lambda: [])
    r = c.get(f"{EDITOR}/medien.json?iid={N2}", headers=anmeldung("markeb"))
    assert r.status_code == 200, r.text
    assert r.json()["mandanten"] == [{"id": "markeb", "name": "Marke B"}]
    assert r.json()["mandant"] == "markeb" and r.json()["hinweis"] is None
    assert "vibemind" not in r.text.lower()
    # ohne Kopf wie bisher: jede aktive Marke
    r = c.get(f"{EDITOR}/medien.json?iid={N1}", headers=schluessel())
    assert r.status_code == 200, r.text
    assert sorted(m["id"] for m in r.json()["mandanten"]) == ["markeb", "vibemind"]


def test_editor_zuordnung_mandant_aus_body_zaehlt_nicht(c, p, d, bilder):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    for mandant in ("vibemind", None):
        r = json_post(c, f"{EDITOR}/{N2}/medien/zuordnung", {"name": GETEILT, "mandant": mandant}, kopf)
        assert r.status_code == 200, r.text
        assert p.schreibend()[-1] == ("POST", "/medien/zuordnung", {"dateiname": GETEILT, "mandant": "markeb"})
    vorher = len(p.schreibend())
    r = json_post(c, f"{EDITOR}/{N2}/medien/zuordnung", {"name": FREMDES_LOGO, "mandant": "markeb"}, kopf)
    u = json_post(c, f"{EDITOR}/{N2}/medien/zuordnung", {"name": FEHLT, "mandant": "markeb"}, kopf)
    assert r.status_code == 422, "ein Bild einer anderen Marke laesst sich nicht an sich ziehen"
    assert (u.status_code, u.json()) == (422, r.json()), "es antwortet wie eine unbekannte Datei"
    assert len(p.schreibend()) == vorher
    assert all(a[2] is None or a[2].get("mandant") != "vibemind" for a in p.schreibend())


def test_editor_ohne_kopf_wie_bisher(c, p, d, bilder):
    stufe("melden", {"vibemind", "markeb"})
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    r = c.get(f"{EDITOR}/{N1}", headers=schluessel())
    assert r.status_code == 200, r.text
    assert '"mandant": {"id": "vibemind"' in r.text
    assert p.aufrufe == [("GET", f"/inhalte/{N1}", None)], "kein Aufruf mehr als bisher"
    assert json_post(c, f"{EDITOR}/{N1}/speichern", SPEICHERN, schluessel()).status_code == 200
    assert c.get(f"{EDITOR}/medien/{FREMDES_LOGO}", headers=schluessel()).status_code == 200
    r = json_post(c, f"{EDITOR}/{N1}/medien/zuordnung", {"name": GETEILT, "mandant": "vibemind"}, schluessel())
    assert r.status_code == 200
    assert p.schreibend()[-1] == ("POST", "/medien/zuordnung", {"dateiname": GETEILT, "mandant": "vibemind"})
    assert bilder == [], "ohne feste Marke fragt der Editor die Bildregel nicht"
    # unbekannt antwortet wie bisher ueber das Pult (422), nicht 404
    assert c.get(f"{EDITOR}/{NX}", headers=schluessel()).status_code == 422


# --- Plan, Kampagne, Folge, Entwurf -------------------------------------------------------------

def _gleich_unbekannt(fremd, unbekannt):
    assert fremd.status_code == 404, fremd.text
    assert (unbekannt.status_code, unbekannt.text) == (404, fremd.text)


def test_plan_aendern_fremd_404(c, d):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    werte = {"alt": "2026-12-20", "titel": "Neu"}
    _gleich_unbekannt(form_post(c, "/oberflaeche/plan/aendern", {**werte, "id": PID}, kopf),
                      form_post(c, "/oberflaeche/plan/aendern", {**werte, "id": PID_X}, kopf))
    assert d.aendernd() == []
    assert ("plan", "markeb", "2026-12-20", "2026-12-20") in d.aufrufe


def test_kampagne_status_fremd_404(c, d):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    _gleich_unbekannt(form_post(c, "/oberflaeche/plan/kampagne/status", {"id": KID, "status": "laeuft"}, kopf),
                      form_post(c, "/oberflaeche/plan/kampagne/status", {"id": KID_X, "status": "laeuft"}, kopf))
    assert d.aendernd() == [] and ("kampagnen", "markeb") in d.aufrufe


def test_folge_abbrechen_fremd_404(c, d):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    _gleich_unbekannt(form_post(c, f"/oberflaeche/podcast/{AID}/abbrechen", {}, kopf),
                      form_post(c, f"/oberflaeche/podcast/{AID_X}/abbrechen", {}, kopf))
    assert d.aendernd() == [] and ("podcast", "markeb") in d.aufrufe


def test_entwurf_fremd_404(c, d):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    for weg in (f"/oberflaeche/entwuerfe/{{}}", f"/oberflaeche/vorlagen/entwurf/{{}}"):
        _gleich_unbekannt(c.get(weg.format(N1), headers=kopf), c.get(weg.format(NX), headers=kopf))
    for weg, werte in (("einreichen", {}), ("zurueckziehen", {}), ("assistent", {"nachricht": "Kürzer"}),
                       ("assistent/stopp", {"art": "behalten", "auftrag": AID}),
                       ("assistent/rueckgaengig", {"auftrag": AID}), ("speichern", {"basis": "3"}),
                       ("umwandeln", {})):
        _gleich_unbekannt(form_post(c, f"/oberflaeche/entwuerfe/{N1}/{weg}", werte, kopf),
                          form_post(c, f"/oberflaeche/entwuerfe/{NX}/{weg}", werte, kopf))
    assert d.aendernd() == []
    # der eigene Entwurf oeffnet, ohne Kopf ein fremder wie bisher (422 mit dem bisherigen Text)
    assert c.get(f"/oberflaeche/entwuerfe/{N2}", headers=kopf).status_code == 200
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    r = form_post(c, f"/oberflaeche/entwuerfe/{N1}/einreichen", {}, schluessel())
    assert r.status_code == 422 and "anderen Firma" in r.text
    assert d.aendernd() == []


def test_ohne_kopf_plan_kampagne_folge_wie_bisher(c, d):
    stufe("melden", {"vibemind", "markeb"})
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    kopf = schluessel()
    assert form_post(c, "/oberflaeche/plan/aendern", {"alt": "2026-12-20", "titel": "N", "id": PID},
                     kopf).status_code == 422
    assert form_post(c, "/oberflaeche/plan/kampagne/status", {"id": KID, "status": "laeuft"}, kopf).status_code == 422
    assert form_post(c, f"/oberflaeche/podcast/{AID}/abbrechen", {}, kopf).status_code == 422
    assert d.aendernd() == []

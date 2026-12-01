"""Marketing-Oberflaeche, M1: Newsletter-Editor aus Sales. Ohne Datenbank und ohne Netz: das Pult ist eine
Attrappe (editor.pult), Firmen, Titel und Bilder sind erfunden; es wird nichts gespeichert und nichts versendet.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Paket, das nicht zu seinem MANIFEST passt oder noch Sales-Adressen oder fremde Quellen enthaelt; Skript
auf einer anderen Seite als dem Editor; Startdaten, die das Daten-Element schliessen koennen oder einen
Schluessel tragen; eine schreibende Route ohne CSRF oder ohne Schluessel; ein Speichern ueber 300 KB; ein
Hochladen, das an den Medien von Sales vorbei eine Datei ablegt; eine Vorschau-Bildadresse ohne gueltige
Signatur; ein Pult-Aufruf, der Fehler falsch abbildet.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, editor, huelle

KEY = "test-ui-schluessel-editor"
PULT = "test-pult-schluessel-editor"
H = {"Authorization": f"Bearer {KEY}"}
IID = "12345678-aaaa-4bbb-8ccc-1234567890ab"
NEU = "87654321-aaaa-4bbb-8ccc-1234567890ab"
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
SEITE = f"/oberflaeche/editor/{IID}"


def inhalt(**ueber):
    d = {"inhalt": {"id": IID, "art": "newsletter", "status": "entwurf", "mandant": "alpha",
                    "titel": "Frühling </script><!-- x"},
         "fassungen": [{"fassung": 3, "format": "bloecke", "bloecke": {"root": {"type": "EmailLayout", "data": {}}},
                        "felder": {"betreff": "Hallo", "vorschautext": "Neu"}, "urheber": "agent",
                        "erstellt_am": "2026-11-28T10:00:00+00:00"},
                       {"fassung": 2, "format": "bloecke", "urheber": "betreiber"}],
         "rueckmeldungen": [], "pflichtteil": {"impressum": "Beispielweg 1"}}
    d.update(ueber)
    return d


class Pult:
    """Attrappe fuer editor.pult: merkt sich jeden Aufruf, antwortet je Pfad."""

    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.antworten: dict = {}
        self.fehler: dict = {}

    async def __call__(self, methode, pfad, koerper=None, roh=False):
        self.aufrufe.append((methode, pfad, koerper))
        weg = pfad.partition("?")[0]
        if weg in self.fehler:
            raise self.fehler[weg]
        if weg in self.antworten:
            return self.antworten[weg]
        if methode == "GET" and weg == f"/inhalte/{IID}":
            return inhalt()
        if roh:
            return b"<p>Vorschau</p>", "text/html; charset=utf-8"
        return {"fassung": 4}

    def schreibend(self):
        return [a for a in self.aufrufe if a[0] == "POST"]


@pytest.fixture
def p(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setenv(daten.PULT_ENV, PULT)
    monkeypatch.delenv(editor.BASIS_ENV, raising=False)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    attrappe = Pult()
    monkeypatch.setattr(editor, "pult", attrappe)
    return attrappe


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, koerper=None, csrf=True, **mehr):
    kopf = dict(H)
    if csrf:
        kopf["X-CSRF"] = huelle.csrf_marke()
    return c.post(pfad, headers=kopf, content=json.dumps(koerper or {}), **mehr)


def _start(text: str) -> dict:
    roh = re.search(r'<script type="application/json" id="editor-start">(.*?)</script>', text, re.S).group(1)
    return json.loads(roh)


# --- Paket -------------------------------------------------------------------------------------

def test_paket_passt_zum_manifest_ohne_sales_adressen_und_fremde_quellen():
    m = json.loads((editor.PAKET / "MANIFEST.json").read_text(encoding="utf-8"))
    for datei in ("editor.js", "editor.css"):
        assert hashlib.sha256((editor.PAKET / datei).read_bytes()).hexdigest() == m["sha256"][datei]
    js = (editor.PAKET / "editor.js").read_text(encoding="utf-8")
    assert "/marketing/" not in js and "/medien/datei/" not in js and r"\/marketing\/" not in js
    css = (editor.PAKET / "editor.css").read_text(encoding="utf-8")
    assert "/marketing/" not in css and css.count("url(/oberflaeche/editor/schrift/") == 2
    for datei in editor.SCHRIFT_DATEIEN:
        assert hashlib.sha256((editor.PAKET / datei).read_bytes()).hexdigest() == m["sha256"][datei]
    assert '"/oberflaeche/editor/medien/"' in js and "t.slice(27)" in js
    assert "**Vorname** " in js and ("Fel" + "ix") not in js        # Mustergruss ohne echten Namen
    for fremd in ("fonts.googleapis", "fonts.gstatic", "cdnjs", "unpkg", "jsdelivr", "placehold.co"):
        assert fremd not in js
    assert (editor.PAKET / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_paket_nur_zwei_dateien_und_nur_mit_schluessel(c, p):
    assert c.get("/oberflaeche/editor/paket/editor.js", headers=H).status_code == 200
    assert c.get("/oberflaeche/editor/paket/MANIFEST.json", headers=H).status_code == 404
    assert c.get("/oberflaeche/editor/paket/anpassen.py", headers=H).status_code == 404
    assert c.get("/oberflaeche/editor/paket/editor.js").status_code == 401
    r = c.get("/oberflaeche/editor/schrift/dm-sans-400-normal.woff2", headers=H)
    assert r.status_code == 200 and r.headers["content-type"] == "font/woff2"
    assert c.get("/oberflaeche/editor/schrift/OFL-dm-sans.txt", headers=H).status_code == 404


# --- Seiten ------------------------------------------------------------------------------------

def test_editor_seite_mit_skript_und_sicheren_startdaten(c, p):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-eval" not in csp and "script-src 'self' 'unsafe-inline'" not in csp
    assert "</script><!--" not in r.text.split('id="editor-start">', 1)[1].split("</script>", 1)[0]
    s = _start(r.text)
    assert s["mandant"] == {"id": "alpha", "name": "Alpha GmbH"}
    assert s["speichern_url"] == f"{SEITE}/speichern" and s["chat_url"] == f"{SEITE}/chat"
    assert s["medien_url"] == f"/oberflaeche/editor/medien.json?iid={IID}"
    assert s["zurueck_url"] == f"/oberflaeche/entwuerfe/{IID}"
    assert all(v.startswith("/oberflaeche/") for k, v in s.items() if k.endswith("_url"))
    assert s["csrf"] == huelle.csrf_marke() and s["basis_fassung"] == 3 and s["iid"] == IID
    assert [f["urheber"] for f in s["fassungen"]] == ["agent", "betreiber"]
    assert KEY not in r.text and PULT not in r.text


def test_collage_speichert_ueber_seite(c, p):
    p.antworten[f"/inhalte/{IID}"] = inhalt(fassungen=[{"fassung": 5, "format": "seite", "seite": {"ebenen": []}}])
    s = _start(c.get(SEITE, headers=H).text)
    assert s["format"] == "seite" and s["speichern_url"] == f"{SEITE}/seite" and s["dokument"] is None


@pytest.mark.parametrize("ueber", [
    {"fassungen": [{"fassung": 1, "format": "felder", "felder": {}}]},
    {"inhalt": {"id": IID, "art": "post", "status": "entwurf", "mandant": "alpha"}},
    {"inhalt": {"id": IID, "art": "newsletter", "status": "freigegeben", "mandant": "alpha"}},
])
def test_nicht_im_editor_ohne_skript(c, p, ueber):
    p.antworten[f"/inhalte/{IID}"] = inhalt(**ueber)
    r = c.get(SEITE, headers=H)
    assert r.status_code == 422 and "<script" not in r.text
    assert "script-src" not in r.headers["content-security-policy"]


def test_ohne_schluessel_nichts(c, p):
    assert c.get(SEITE).status_code == 401
    assert c.get(f"{SEITE}/chat.json").status_code == 401
    assert c.post(f"{SEITE}/speichern", content="{}").status_code == 401
    assert p.aufrufe == []


def test_editor_liste_ist_die_newsletter_seite(c, p, monkeypatch):
    """Navigation 30.11.: kein eigener Menuepunkt mehr; die Karten der Newsletter-Seite fuehren in den Editor."""
    monkeypatch.setattr(daten, "newsletter", lambda m: [
        {"id": IID, "art": "newsletter", "status": "entwurf", "format": "bloecke", "titel": "Herbst <b>neu</b>"},
        {"id": NEU, "art": "newsletter", "status": "freigegeben", "format": "bloecke", "titel": "Alt"}])
    r = c.get("/oberflaeche/editor", headers=H, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/newsletter"
    assert c.get("/oberflaeche/editor", follow_redirects=False).status_code == 401
    r = c.get("/oberflaeche/newsletter", headers=H)
    # CM1: Skript nur fuer die Leiste des Fadens Allgemein; Rahmen nur fuer die Vorschaubilder der Karten
    assert r.status_code == 200 and r.headers["content-security-policy"] == huelle.CSP_RAHMEN + "; script-src 'self'; connect-src 'self'"
    assert r.text.lower().count("<script") == r.text.count('<script src="/oberflaeche/chat/') == 2
    assert f'href="/oberflaeche/editor/{IID}"' in r.text and f'href="/oberflaeche/editor/{NEU}"' not in r.text
    assert "Herbst &lt;b&gt;neu&lt;/b&gt;" in r.text
    assert all(pfad != "/editor" for pfad, _ in huelle.MENUE) and huelle.MENUE_UNTER["/editor"] == "/newsletter"
    assert set(editor.TEXTE["de"]) == set(editor.TEXTE["en"]) and editor in oberflaeche.MODULE_MIT_TEXTEN


# --- Schreiben ---------------------------------------------------------------------------------

def test_speichern_nur_mit_csrf_und_als_betreiber(c, p):
    koerper = {"basis_fassung": 3, "dokument": {"root": {}}, "betreff": "B", "vorschautext": "V"}
    assert _post(c, f"{SEITE}/speichern", koerper, csrf=False).status_code == 403
    assert c.post(f"{SEITE}/speichern", headers={**H, "X-CSRF": "falsch"},
                  content=json.dumps(koerper)).status_code == 403
    assert p.schreibend() == []
    r = _post(c, f"{SEITE}/speichern", koerper)
    assert r.status_code == 200 and r.json() == {"fassung": 4}
    ((_, pfad, nutzlast),) = p.schreibend()
    assert pfad == f"/inhalte/{IID}/bloecke" and nutzlast["urheber"] == "betreiber" and nutzlast["bloecke"] == {"root": {}}


def test_speichern_fremde_seite_abgewiesen(c, p):
    kopf = {**H, "X-CSRF": huelle.csrf_marke(), "Sec-Fetch-Site": "cross-site"}
    assert c.post(f"{SEITE}/speichern", headers=kopf, content="{}").status_code == 403 and p.aufrufe == []


def test_speichern_konflikt_409_und_zu_gross_413(c, p):
    p.fehler[f"/inhalte/{IID}/bloecke"] = editor.PultFehler("abgelehnt", "Inzwischen gibt es Fassung 5")
    r = _post(c, f"{SEITE}/speichern", {"basis_fassung": 3, "dokument": {}})
    assert r.status_code == 409 and r.json()["konflikt"] is True
    gross = {"basis_fassung": 3, "dokument": {"x": "a" * (editor.KOERPER_MAX + 10)}}
    assert _post(c, f"{SEITE}/speichern", gross).status_code == 413


def test_chat_grenzen_und_weiterleitung(c, p):
    assert _post(c, f"{SEITE}/chat", {"nachricht": "x" * 2001}).status_code == 422
    assert _post(c, f"{SEITE}/chat", {"nachricht": "  "}).status_code == 422
    assert p.schreibend() == []
    assert _post(c, f"{SEITE}/chat", {"nachricht": "Mach den Titel größer"}).status_code == 200
    assert p.schreibend()[-1][1:] == (f"/inhalte/{IID}/chat", {"nachricht": "Mach den Titel größer", "kontext": {}})


def test_export_nur_mit_bestaetigung(c, p):
    assert _post(c, f"{SEITE}/export", {"newsletter": True}).status_code == 422 and p.schreibend() == []
    assert _post(c, f"{SEITE}/export", {"newsletter": True, "bestaetigt": True}).status_code == 200


def test_einreichen_mit_marketing_akteur(c, p):
    assert _post(c, f"{SEITE}/einreichen").status_code == 200
    assert p.schreibend() == [("POST", f"/inhalte/{IID}/einreichen", {"von": editor.VON})]


def test_hochladen_und_loeschen_bleiben_in_sales(c, p):
    for pfad in (f"{SEITE}/anhang", "/oberflaeche/editor/medien/loeschen"):
        r = _post(c, pfad, {"name": "ast.jpg", "bestaetigt": True})
        assert r.status_code == 422 and "Sales" in r.json()["grund"]
    assert p.aufrufe == []


def test_vorlage_neu_fuehrt_in_den_editor_der_oberflaeche(c, p):
    p.antworten["/inhalte/aus_vorlage"] = {"id": NEU, "warnungen": ["Bild fehlt", 5]}
    r = _post(c, f"{SEITE}/vorlage", {"vorlage": "herbst", "art": "neu", "titel": "Neu"})
    assert r.json() == {"editor_url": f"/oberflaeche/editor/{NEU}", "warnungen": ["Bild fehlt"]}
    assert p.schreibend()[-1][2] == {"vorlage": "herbst", "titel": "Neu", "mandant": "alpha"}
    assert _post(c, f"{SEITE}/vorlage", {"vorlage": "../x", "art": "neu", "titel": "N"}).status_code == 422


def test_wiederherstellen_prueft_zahlen(c, p):
    assert _post(c, f"{SEITE}/wiederherstellen", {"fassung": 0, "basis_fassung": 3}).status_code == 422
    assert _post(c, f"{SEITE}/wiederherstellen", {"fassung": True, "basis_fassung": 3}).status_code == 422
    p.antworten[f"/inhalte/{IID}/wiederherstellen"] = {"fassung": 6, "platzhalter": ["weg.jpg", 7]}
    assert _post(c, f"{SEITE}/wiederherstellen", {"fassung": 2, "basis_fassung": 3}).json() == {
        "fassung": 6, "platzhalter": ["weg.jpg"]}


# --- Lesen -------------------------------------------------------------------------------------

def test_vorschau_gerahmt_und_abgeschottet(c, p):
    r = c.get(f"{SEITE}/vorschau?fassung=3&format=handy", headers=H)
    assert r.status_code == 200 and r.headers["content-security-policy"].startswith("sandbox")
    assert p.aufrufe[-1][1].startswith(f"/inhalte/{IID}/vorschau?fassung=3&format=handy&bild_basis=")
    assert c.get(f"{SEITE}/vorschau?fassung=²&format=mail", headers=H).status_code == 422


def test_pruefung_filtert_befunde(c, p):
    p.antworten[f"/inhalte/{IID}/pruefung"] = {"befunde": [{"schwere": "hart", "punkt": "kontrast", "satz": "Zu blass"},
                                                           {"schwere": "egal", "punkt": "x", "satz": "y"}]}
    assert c.get(f"{SEITE}/pruefung?fassung=3", headers=H).json() == {
        "befunde": [{"schwere": "hart", "punkt": "kontrast", "satz": "Zu blass"}]}


def test_medienwahl_folgt_der_firma_des_newsletters(c, p, monkeypatch):
    monkeypatch.setattr(editor, "_alle_bilder", lambda: ["ast.jpg", "fremd.png"])
    p.antworten["/medien/sichtbar"] = {"sichtbar": ["ast.jpg"], "zuordnung": {"ast.jpg": "alpha"}, "mandanten": ["alpha"]}
    d = c.get(f"/oberflaeche/editor/medien.json?iid={IID}", headers=H).json()
    assert d["bilder"] == ["ast.jpg"] and d["mandant"] == "alpha" and d["hinweis"] is None
    assert p.aufrufe[-1] == ("POST", "/medien/sichtbar", {"mandant": "alpha", "namen": ["ast.jpg", "fremd.png"]})


def test_bilder_im_editor_und_signiert_in_der_vorschau(c, p, monkeypatch, tmp_path):
    datei = tmp_path / "ast.jpg"
    datei.write_bytes(b"\xff\xd8\xff")
    monkeypatch.setattr(editor.medien, "_bild_datei", lambda n: str(datei) if n == "ast.jpg" else None)
    assert c.get("/oberflaeche/editor/medien/ast.jpg", headers=H).status_code == 200
    assert c.get("/oberflaeche/editor/medien/ast.jpg").status_code == 401
    assert c.get("/oberflaeche/editor/medien/kunde.pdf", headers=H).status_code == 404
    assert c.get(f"/oberflaeche/editor/bild/{editor.bild_token()}/ast.jpg").status_code == 200
    assert c.get("/oberflaeche/editor/bild/1.abc/ast.jpg").status_code == 404
    abgelaufen = editor.bild_token(jetzt=1000)
    assert c.get(f"/oberflaeche/editor/bild/{abgelaufen}/ast.jpg").status_code == 404


def test_bild_basis_nur_mit_https(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setenv(editor.BASIS_ENV, "http://marketing.example")
    assert editor.bild_basis() == ""
    monkeypatch.setenv(editor.BASIS_ENV, "https://marketing.example/")
    assert re.fullmatch(r"https://marketing\.example/oberflaeche/editor/bild/\d+\.[0-9a-f]{64}/", editor.bild_basis())


# --- Pult im Prozess ---------------------------------------------------------------------------

class FalscheApp:
    def __init__(self, status, koerper, typ=b"application/json"):
        self.status, self.koerper, self.typ, self.scope, self.rumpf = status, koerper, typ, None, b""

    async def __call__(self, scope, empfangen, senden):
        self.scope = scope
        self.rumpf = (await empfangen())["body"]
        await senden({"type": "http.response.start", "status": self.status, "headers": [(b"content-type", self.typ)]})
        await senden({"type": "http.response.body", "body": self.koerper})


@pytest.mark.parametrize("status,detail,art", [
    (401, "Unauthorized", "nicht_verbunden"), (503, "misconfigured: x", "nicht_verbunden"),
    (500, "kaputt", "nicht_erreichbar"), (422, "Fassung veraltet", "abgelehnt")])
def test_pult_bildet_fehler_ab(monkeypatch, status, detail, art):
    from spaces.marketing.api import server
    monkeypatch.setattr(server, "app", FalscheApp(status, json.dumps({"detail": detail}).encode()))
    with pytest.raises(editor.PultFehler) as f:
        asyncio.run(editor.pult("GET", f"/inhalte/{IID}"))
    assert f.value.art == art
    if art == "abgelehnt":
        assert f.value.grund == detail


def test_pult_traegt_schluessel_und_pfad(monkeypatch):
    from spaces.marketing.api import server
    monkeypatch.setenv(daten.PULT_ENV, PULT)
    app = FalscheApp(200, b'{"fassung": 7}')
    monkeypatch.setattr(server, "app", app)
    assert asyncio.run(editor.pult("POST", f"/inhalte/{IID}/chat?x=1", {"nachricht": "ä"})) == {"fassung": 7}
    assert app.scope["path"] == f"/api/pult/inhalte/{IID}/chat" and app.scope["query_string"] == b"x=1"
    assert (b"x-pult-key", PULT.encode()) in app.scope["headers"]
    assert json.loads(app.rumpf) == {"nachricht": "ä"}


def test_entwurfsseite_verweist_auf_den_editor(monkeypatch):
    """Die skriptfreie Entwurfsseite bekommt einen Knopf in den Editor (Bloecke und Collagen)."""
    from spaces.marketing.tests import test_oberflaeche_entwuerfe as te
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, te.KEY)
    te.Attrappe().einsetzen(monkeypatch)
    app = FastAPI()
    app.include_router(oberflaeche.router)
    r = TestClient(app).get(te.EDITOR, headers=te.H)
    assert r.status_code == 200 and f'href="/oberflaeche/editor/{te.IID}"' in r.text
    assert "script-src" not in r.headers["content-security-policy"]

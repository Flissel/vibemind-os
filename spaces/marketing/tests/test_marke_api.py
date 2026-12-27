"""Marken-Routen (Pult + Arbeiter) ohne echte DB (FalscheDB wie test_pult_api)."""
import base64
import io
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from spaces.marketing.api import server
from spaces.marketing.claw import marken_prompt, markenprofil, schriften, video_steuerung
from spaces.marketing.tests.test_marke_loeschen_waechter import _UNSICHTBAR, hoechste_loesch_migration
from spaces.marketing.tests.test_medien_mandant import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

PK, BK, AK = "pult-k", "bild-k", "api-k"
IID = "11111111-1111-1111-1111-111111111111"
AID = "22222222-2222-2222-2222-222222222222"
VID = "33333333-3333-3333-3333-333333333333"
H = {"X-Pult-Key": PK}
HB = {"X-Bild-Key": BK}
MARKE = Path(__file__).resolve().parents[1]
STUDIO = json.loads((MARKE / "vorlagen" / "newsletter" / "studio.json").read_text(encoding="utf-8"))["bloecke"]
VORSCHLAG = {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
             "schrift_anzeige": "playfair", "schrift_text": "manrope", "logo": None, "abschnitte": {},
             "mustertext": {"betreff": "Betreff Muster", "ueberschrift": "Ueberschrift Muster",
                            "absatz": "Absatz Muster"}}
JOB = {"mandant": "radhaus", "art": "chat", "status": "in_arbeit", "gueltig": True}
BASIS = "https://h.ts.net/marketing/bild/t/"


def _sicht(eigene=(), fremde=(), gemeinsam=()):
    return [{"name": "Radhaus", "eigene": list(eigene), "fremde": list(fremde), "gemeinsam": list(gemeinsam)}]


def _bild(fmt="PNG", groesse=(40, 30)):
    puffer = io.BytesIO()
    Image.new("RGB", groesse, "#b45309").save(puffer, fmt)
    return puffer.getvalue()


def _db_fehler(text):
    return RuntimeError(f"ERROR:  {text}")


@pytest.fixture
def umg(monkeypatch, tmp_path):
    from spaces.marketing.sync import _db
    f = FalscheDB()
    f.psql = FalschePsql()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(tmp_path))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.setattr(server, "API_KEY", AK)
    return f, tmp_path, TestClient(server.app)


# ─── Register-Abgleich ──────────────────────────────────────────────────


def test_sql_register_gleich_python_register():
    sql = (MARKE / "db" / "064_marke.sql").read_text(encoding="utf-8")
    block = re.search(r"marke_schriften\(\) RETURNS text\[\].*?ARRAY\[(.*?)\]::text\[\]", sql, re.S).group(1)
    ids = re.findall(r"'([^']+)'", block)
    assert ids == list(schriften.REGISTER.keys())


# ─── Schluessel (401) fuer jede Route ───────────────────────────────────

PULT_ROUTEN = [
    ("get", "/api/pult/marke?mandant=radhaus"),
    ("post", "/api/pult/marke/chat"),
    ("post", f"/api/pult/marke/vorschlaege/{VID}/uebernehmen"),
    ("post", f"/api/pult/marke/vorschlaege/{VID}/verwerfen"),
    ("post", f"/api/pult/marke/vorschlaege/{VID}/rueckgaengig"),
    ("get", f"/api/pult/marke/vorschlaege/{VID}/vorschau"),
    ("post", f"/api/pult/inhalte/{IID}/marke_hinweis_aus"),
    ("get", "/api/pult/stimmen"),
    ("post", "/api/pult/marke/einrichtung/abschliessen"),
    ("post", "/api/pult/marke/einrichtung/abbrechen"),
    ("post", "/api/pult/marke/loeschen"),
]
ARBEITER_ROUTEN = [
    ("post", "/api/marke/arbeiter/naechster"),
    ("post", f"/api/marke/arbeiter/{AID}/weiter"),
    ("post", f"/api/marke/arbeiter/{AID}/vorschlag"),
    ("post", f"/api/marke/arbeiter/{AID}/denken"),
    ("post", f"/api/marke/arbeiter/{AID}/quellen"),
    ("post", f"/api/marke/arbeiter/{AID}/fertig"),
    ("post", f"/api/marke/arbeiter/{AID}/zurueck"),
    ("get", f"/api/marke/arbeiter/{AID}/medien/foto.jpg"),
    ("post", f"/api/marke/arbeiter/{AID}/logo"),
    ("post", "/api/marke/arbeiter/spiegeln"),
    ("post", "/api/marke/arbeiter/markieren"),
    ("get", "/api/marke/arbeiter/firmen"),
    ("post", "/api/marke/arbeiter/hinweise"),
    ("post", "/api/marke/arbeiter/profil"),
    ("post", f"/api/marke/arbeiter/{AID}/pflichtteil"),
    ("post", "/api/marke/arbeiter/stil"),
    ("get", "/api/marke/arbeiter/unterlagen_namen?mandant=radhaus"),
]


def _anfrage(c, methode):
    """POST mit leerem JSON-Body: FastAPI prueft Body-Formen vor dem Schluessel."""
    if methode == "get":
        return c.get
    return lambda pfad, **kw: c.post(pfad, json={}, **kw)


@pytest.mark.parametrize("methode,pfad", PULT_ROUTEN)
def test_pult_routen_ohne_schluessel_401(umg, methode, pfad):
    f, _, c = umg
    anfrage = _anfrage(c, methode)
    assert anfrage(pfad).status_code == 401
    assert anfrage(pfad, headers={"X-Pult-Key": "falsch"}).status_code == 401
    assert f.sql == []


@pytest.mark.parametrize("methode,pfad", ARBEITER_ROUTEN)
def test_arbeiter_routen_ohne_schluessel_401(umg, methode, pfad):
    f, _, c = umg
    anfrage = _anfrage(c, methode)
    assert anfrage(pfad).status_code == 401              # Middleware laesst durch, eigener Schluessel greift
    assert anfrage(pfad, headers={"X-Bild-Key": "falsch"}).status_code == 401
    assert anfrage(pfad, headers=H).status_code == 401   # Pult-Schluessel ist kein Bild-Schluessel
    assert f.sql == []


def _arbeiter_tabellen():
    from spaces.marketing.tests.test_video_setup_api import ARBEITER_ROUTEN as VIDEO_SETUP_ARBEITER_ROUTEN
    return ARBEITER_ROUTEN + VIDEO_SETUP_ARBEITER_ROUTEN


def test_arbeiter_praefix_vollstaendig():
    """/api/marke/arbeiter/ ist vom X-API-Key ausgenommen: jede Route darunter in der wirklichen App muss in einer der
    beiden Tabellen stehen (ARBEITER_ROUTEN hier fuer marke.py, ARBEITER_ROUTEN in test_video_setup_api fuer das
    Video-Setup) und damit im 401-Test; umgekehrt zeigt keine Tabellenzeile ins Leere."""
    from starlette.routing import Match
    praefix = "/api/marke/arbeiter/"
    in_der_app = {(m.lower(), r.path) for r in server.app.routes if getattr(r, "path", "").startswith(praefix)
                  for m in (getattr(r, "methods", None) or ())}
    getroffen = set()
    for methode, pfad in _arbeiter_tabellen():
        scope = {"type": "http", "method": methode.upper(), "path": pfad.split("?")[0], "root_path": "",
                 "query_string": b"", "headers": []}
        route = next((r for r in server.app.routes if r.matches(scope)[0] == Match.FULL), None)
        assert route is not None and route.path.startswith(praefix), (methode, pfad, "zeigt ins Leere")
        getroffen.add((methode, route.path))
    assert in_der_app - getroffen == set(), "Route unter /api/marke/arbeiter/ ohne Zeile im 401-Test"
    assert len(in_der_app) >= 24


# ─── Pult: Stand ────────────────────────────────────────────────────────


def test_stand_liefert_alles(umg):
    f, _, c = umg
    gestalt = {"akzent": "#b45309", "flaeche": "#3b2f2f", "logo": "data:image/png;base64,AAAA",
               "schriften": {"anzeige": "playfair", "text": "manrope"}, "grund": "#fff", "text": "#000"}
    f.antworten += [[{"ok": True}],
                    [{"name": "Radhaus", "stand": "2026-10-07 10:00 von Anna", "gespiegelt_am": "2026-10-07 10:01:00+00",
                      "fehler": None, "gestalt": gestalt}],
                    [{"id": AID, "nachricht": "Hallo", "antwort": "Hi", "status": "fertig", "hinweise": [],
                      "vorschlag": VID, "erstellt_am": "x", "sortiert_am": "y"}],
                    [{"art": "chat", "erstellt_am": "2026-10-07 10:02:00+00"}],
                    [{"id": VID, "vorschlag": VORSCHLAG, "erstellt_am": "z"}],
                    []]
    r = c.get("/api/pult/marke?mandant=radhaus", headers=H)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["mandant"] == "radhaus" and j["name"] == "Radhaus"
    assert j["spiegel"] == {"gestalt": {"akzent": "#b45309", "flaeche": "#3b2f2f", "logo": "data:image/png;base64,AAAA",
                                        "schriften": {"anzeige": "playfair", "text": "manrope"}},
                            "stand": "2026-10-07 10:00 von Anna", "gespiegelt_am": "2026-10-07 10:01:00+00",
                            "fehler": None}
    assert j["auftraege"][0]["id"] == AID and "sortiert_am" not in j["auftraege"][0]
    assert j["laeuft"] is True and j["uebernahme"] is None
    assert j["uebernahme_seit"] is None and j["aktuell"] is None
    assert j["vorschlag"] == {"id": VID, "vorschlag": VORSCHLAG, "erstellt_am": "z", "ist_rueckgaengig": False}
    assert "_marke_aufraeumen('radhaus')" in f.sql[0]
    assert "LIMIT 10" in f.sql[2] and "art IN ('chat', 'bearbeitung')" in f.sql[2]


def test_stand_liefert_abschnitt_namen_und_faehigkeiten(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], [{"name": "Radhaus", "stand": None, "gespiegelt_am": None, "fehler": None}],
                    [], [], [], []]
    r = c.get("/api/pult/marke?mandant=radhaus", headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["abschnitt_namen"] == list(markenprofil.ABSCHNITT_REIHENFOLGE)
    assert r.json()["faehigkeiten"] == {"kann": list(marken_prompt.FAEHIGKEITEN),
                                        "nicht": list(marken_prompt.GRENZEN)}


def test_stand_liefert_den_letzten_wissens_lauf(umg):
    f, _, c = umg
    kopf = [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None, "gestalt": {}}]
    lauf = {"status": "fertig", "antwort": "Wissen aktualisiert: 1 Datei\n- Projekte/Plan.md", "hinweise": [],
            "denken": "", "schritte": [], "geaendert_am": "2026-10-09 14:31:00+00"}
    f.antworten += [[{"ok": True}], kopf, [], [], [], [], [], [], [lauf]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["wissen"] == lauf
    assert "art = 'wissen'" in f.sql[8] and "Ersetzt durch einen neueren Wissens-Lauf." in f.sql[8]
    f.antworten += [[{"ok": True}], kopf]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).json()["wissen"] is None


def test_stand_ohne_spiegel_uebernahme_laeuft(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], [{"name": "Radhaus", "stand": None, "gespiegelt_am": None, "fehler": "kaputt",
                                       "gestalt": None}], [], [{"art": "uebernehmen", "erstellt_am": "2026-10-07 10:05:00+00"}],
                    [], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["spiegel"] == {"gestalt": {}, "stand": "", "gespiegelt_am": None, "fehler": "kaputt"}
    assert j["laeuft"] is False and j["uebernahme"] == "laeuft" and j["vorschlag"] is None and j["auftraege"] == []
    assert j["uebernahme_seit"] == "2026-10-07 10:05:00+00" and j["aktuell"] is None


def test_stand_aktuell_aus_juengstem_angenommenen_vorschlag(umg):
    f, _, c = umg
    angenommen = {**VORSCHLAG, "abschnitte": {"Ton": "warm", "Zielgruppe": "Radfahrer"}}
    f.antworten += [[{"ok": True}], [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None,
                                       "gestalt": {}}], [], [], [], [{"vorschlag": angenommen}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["aktuell"]["abschnitte"] == {"Ton": "warm", "Zielgruppe": "Radfahrer"}
    assert j["aktuell"]["werte"]["akzent"] == "#b45309" and "mustertext" not in j["aktuell"]["werte"]
    assert j["uebernahme_seit"] is None
    assert "status = 'angenommen'" in f.sql[5] and "ORDER BY v.entschieden_am DESC LIMIT 1" in f.sql[5]


def test_stand_unbekannter_mandant_404_ohne_mandant_422_db_weg_503(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], []]
    assert c.get("/api/pult/marke?mandant=gibtsnicht", headers=H).status_code == 404
    assert c.get("/api/pult/marke", headers=H).status_code == 422          # kein Rueckfall auf vibemind
    assert c.get("/api/pult/marke?mandant=GROSS", headers=H).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).status_code == 503


# ─── Pult: Chat, Uebernehmen, Verwerfen, Hinweis ────────────────────────


def test_chat_reicht_durch_und_prueft(umg):
    f, _, c = umg
    f.antworten.append([{"id": AID}])
    r = c.post("/api/pult/marke/chat", headers=H, json={"mandant": "radhaus", "nachricht": "Wir sind Radhaus",
                                                          "kontext": {"anhaenge": [{"art": "bild", "name": "a.png"}]}})
    assert r.status_code == 200 and r.json() == {"auftrag": AID}
    assert "marketing.pult_marke_anlegen('radhaus', 'Wir sind Radhaus'" in f.sql[0] and "a.png" in f.sql[0]
    n = len(f.sql)
    for body in ({"nachricht": "x"}, {"mandant": "radhaus"}, {"mandant": "radhaus", "nachricht": "  "},
                 {"mandant": "radhaus", "nachricht": "x" * 2001}, {"mandant": "radhaus", "nachricht": "x", "kontext": "x"}):
        assert c.post("/api/pult/marke/chat", headers=H, json=body).status_code == 422, body
    assert len(f.sql) == n


def test_chat_db_ablehnung_422_ausfall_503(umg):
    f, _, c = umg
    body = {"mandant": "radhaus", "nachricht": "x"}
    f.fehler += [_db_fehler("Der Assistent arbeitet gerade")]
    r = c.post("/api/pult/marke/chat", headers=H, json=body)
    assert r.status_code == 422 and r.json()["detail"] == "Der Assistent arbeitet gerade"
    f.fehler += [RuntimeError("ssh weg")]
    assert c.post("/api/pult/marke/chat", headers=H, json=body).status_code == 503


def test_uebernehmen_erfolg(umg):
    f, _, c = umg
    f.antworten.append([{"id": AID}])
    r = c.post(f"/api/pult/marke/vorschlaege/{VID}/uebernehmen", headers=H, json={"von": "Anna", "mandant": "radhaus"})
    assert r.status_code == 200 and r.json() == {"auftrag": AID}
    assert f"pult_marke_uebernehmen('{VID}'::uuid, 'Anna', 'radhaus')" in f.sql[0]


def test_uebernehmen_konflikt_422_mit_meldung(umg):
    """Review Focus 3: ein inzwischen ersetzter Vorschlag kommt als 422 mit der Meldung der DB an."""
    f, _, c = umg
    f.fehler += [_db_fehler("Inzwischen gibt es ein neueres Profil – bitte neu laden")]
    r = c.post(f"/api/pult/marke/vorschlaege/{VID}/uebernehmen", headers=H, json={"von": "Anna", "mandant": "radhaus"})
    assert r.status_code == 422
    assert r.json()["detail"] == "Inzwischen gibt es ein neueres Profil – bitte neu laden"


def test_uebernehmen_form_und_ausfall(umg):
    f, _, c = umg
    assert c.post("/api/pult/marke/vorschlaege/kaputt/uebernehmen", headers=H, json={"von": "A", "mandant": "radhaus"}).status_code == 404
    for body in ({}, {"von": ""}, {"von": 3}):
        assert c.post(f"/api/pult/marke/vorschlaege/{VID}/uebernehmen", headers=H, json=body).status_code == 422
    assert f.sql == []
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/uebernehmen", headers=H, json={"von": "A", "mandant": "radhaus"}).status_code == 503


def test_verwerfen(umg):
    f, _, c = umg
    f.antworten.append([{"status": "verworfen"}])
    r = c.post(f"/api/pult/marke/vorschlaege/{VID}/verwerfen", headers=H, json={"von": "Anna", "mandant": "radhaus"})
    assert r.status_code == 200 and r.json() == {"status": "verworfen"}
    assert f"pult_marke_verwerfen('{VID}'::uuid, 'Anna', 'radhaus')" in f.sql[0]
    f.fehler += [_db_fehler("Inzwischen gibt es ein neueres Profil – bitte neu laden")]
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/verwerfen", headers=H, json={"von": "Anna", "mandant": "radhaus"}).status_code == 422
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/verwerfen", headers=H, json={}).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/verwerfen", headers=H, json={"von": "A", "mandant": "radhaus"}).status_code == 503


def test_hinweis_aus(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = c.post(f"/api/pult/inhalte/{IID}/marke_hinweis_aus", headers=H)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert f"pult_marke_hinweis_aus('{IID}'::uuid)" in f.sql[0]
    f.antworten.append([{"ok": False}])
    assert c.post(f"/api/pult/inhalte/{IID}/marke_hinweis_aus", headers=H).status_code == 404
    assert c.post("/api/pult/inhalte/kaputt/marke_hinweis_aus", headers=H).status_code == 404
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/pult/inhalte/{IID}/marke_hinweis_aus", headers=H).status_code == 503


# ─── Pult: Vorschau ─────────────────────────────────────────────────────


def _vorschau_antworten(f, vorschlag=VORSCHLAG, sicht=None):
    f.antworten += [[{"vorschlag": vorschlag, "mandant": "radhaus", "name": "Radhaus Jena",
                      "pflichtteil": {"impressum": "Impressum X"}}],
                    [{"bloecke": STUDIO}]]
    if sicht is not None:
        f.antworten.append(sicht)


def test_vorschau_rendert_mit_vorschlagsfarben_schriften_mustertext(umg):
    f, _, c = umg
    _vorschau_antworten(f)
    r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&format=mail&bild_basis={BASIS}", headers=H)
    assert r.status_code == 200, r.text
    assert "#b45309" in r.text                                   # Akzent (Knopf)
    assert "Playfair Display" in r.text and "Manrope" in r.text  # Schriftpaar
    assert "Betreff Muster" in r.text and "Ueberschrift Muster" in r.text and "Absatz Muster" in r.text
    assert "Radhaus Jena" in r.text and "[Laden]" not in r.text  # ohne Logo: Wortmarke
    assert "name = 'studio'" in f.sql[1] and "fuer_alle" in f.sql[1]


def test_vorschau_handy_und_logo_aus_anhang(umg):
    f, ordner, c = umg
    (ordner / "firmenlogo.png").write_bytes(_bild())
    _vorschau_antworten(f, dict(VORSCHLAG, logo="anhang:firmenlogo.png"), _sicht(eigene=["firmenlogo.png"]))
    r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&format=handy&bild_basis={BASIS}", headers=H)
    assert r.status_code == 200, r.text
    assert "firmenlogo.png" in r.text and "[Laden]" not in r.text


def test_vorschau_logo_eines_web_abgleichs_und_fremdes_logo(umg):
    f, ordner, c = umg
    for n in ("marke-radhaus-logo-0123456789.png", "fremd.png"):
        (ordner / n).write_bytes(_bild())
    _vorschau_antworten(f, dict(VORSCHLAG, logo="marke-radhaus-logo-0123456789.png"),
                        _sicht(gemeinsam=["marke-radhaus-logo-0123456789.png"]))
    r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&bild_basis={BASIS}", headers=H)
    assert r.status_code == 200 and "marke-radhaus-logo-0123456789.png" in r.text
    # fremdes Bild und noch nicht geladenes web:<n> erscheinen nie
    for logo, sicht in (("fremd.png", _sicht(fremde=["fremd.png"])), ("web:2", None)):
        _vorschau_antworten(f, dict(VORSCHLAG, logo=logo), sicht)
        r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&bild_basis={BASIS}", headers=H)
        assert r.status_code == 200 and "fremd.png" not in r.text and "web:2" not in r.text and "Radhaus Jena" in r.text


def test_vorschau_unbekannt_vorlage_fehlt_form_db_weg(umg):
    f, _, c = umg
    f.antworten.append([])
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus", headers=H).status_code == 404
    assert c.get("/api/pult/marke/vorschlaege/kaputt/vorschau?mandant=radhaus", headers=H).status_code == 404
    f.antworten += [[{"vorschlag": VORSCHLAG, "mandant": "radhaus", "name": "R", "pflichtteil": {}}], []]
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus", headers=H).status_code == 422
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&format=pdf", headers=H).status_code == 422
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&bild_basis=http://x/", headers=H).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus", headers=H).status_code == 503


# ─── Arbeiter: Warteschlange ────────────────────────────────────────────


def test_naechster(umg):
    f, _, c = umg
    f.antworten.append([{"a": None}])
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).json() == {"auftrag": None}
    job = {"id": AID, "art": "chat", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "x", "kontext": {},
           "verlauf": [], "vorschlag": None}
    f.antworten.append([{"a": job}])
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).json() == {"auftrag": job}
    assert "pult_marke_naechster('5 minutes'::interval, NULL::text[])" in f.sql[-1]   # Marken-Faden (R7)
    f.fehler += [_db_fehler("kaputt")]
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).status_code == 503


def test_weiter(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    assert c.post(f"/api/marke/arbeiter/{AID}/weiter", headers=HB).json() == {"ok": True}
    assert f"pult_marke_verlaengern('{AID}'::uuid, '5 minutes'::interval)" in f.sql[0]
    assert c.post("/api/marke/arbeiter/kaputt/weiter", headers=HB).status_code == 404
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/marke/arbeiter/{AID}/weiter", headers=HB).status_code == 503


def test_vorschlag_ablegen(umg):
    f, _, c = umg
    f.antworten.append([{"id": VID}])
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
               json={"vorschlag": VORSCHLAG, "antwort": "Hier", "hinweise": ["Webseite x nicht lesbar: y"]})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": False}
    assert len(f.sql) == 1
    assert f"pult_marke_vorschlag('{AID}'::uuid" in f.sql[0] and "Betreff Muster" in f.sql[0] and "Hier" in f.sql[0]
    n = len(f.sql)
    for body in ({"antwort": "a"}, {"vorschlag": [], "antwort": "a"}, {"vorschlag": {}, "antwort": 1},
                 {"vorschlag": {}, "antwort": "a", "hinweise": "x"}, {"vorschlag": {}, "antwort": "a", "hinweise": [1]}):
        assert c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json=body).status_code == 422, body
    assert len(f.sql) == n
    f.fehler += [_db_fehler("Auftrag ist nicht (mehr) in Arbeit")]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": {}, "antwort": "a"})
    assert r.status_code == 422 and "nicht (mehr) in Arbeit" in r.json()["detail"]
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
                  json={"vorschlag": {}, "antwort": "a"}).status_code == 503


def test_fertig(umg):
    f, _, c = umg
    f.antworten.append([{"n": 3}])
    r = c.post(f"/api/marke/arbeiter/{AID}/fertig", headers=HB, json={"antwort": "Fertig", "hinweise": []})
    assert r.status_code == 200 and r.json() == {"markiert": 3}
    assert f"pult_marke_fertig('{AID}'::uuid, 'Fertig'" in f.sql[0]
    assert c.post(f"/api/marke/arbeiter/{AID}/fertig", headers=HB, json={"hinweise": []}).status_code == 422
    f.fehler += [_db_fehler("Auftrag ist nicht (mehr) in Arbeit")]
    assert c.post(f"/api/marke/arbeiter/{AID}/fertig", headers=HB, json={"antwort": "a"}).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/marke/arbeiter/{AID}/fertig", headers=HB, json={"antwort": "a"}).status_code == 503


def test_zurueck(umg):
    f, _, c = umg
    f.antworten.append([{"s": "fehler"}])
    r = c.post(f"/api/marke/arbeiter/{AID}/zurueck", headers=HB, json={"antwort": "Logo kaputt"})
    assert r.status_code == 200 and r.json() == {"status": "fehler"}
    assert f"pult_marke_zurueck('{AID}'::uuid, 'Logo kaputt')" in f.sql[0]
    assert c.post(f"/api/marke/arbeiter/{AID}/zurueck", headers=HB, json={}).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/marke/arbeiter/{AID}/zurueck", headers=HB, json={"antwort": "a"}).status_code == 503


# ─── Arbeiter: Medien ───────────────────────────────────────────────────


def test_medien_firma_und_gemeinsam_ja_fremd_404(umg):
    f, ordner, c = umg
    for n in ("fremd.jpg", "eigen.jpg", "gemeinsam.jpg", "logo-laura-0123456789.png"):
        (ordner / n).write_bytes(b"BILD")
    sicht = _sicht(eigene=["eigen.jpg"], fremde=["fremd.jpg"], gemeinsam=["gemeinsam.jpg"])
    for name, status in (("fremd.jpg", 404), ("eigen.jpg", 200), ("gemeinsam.jpg", 200),
                         ("logo-laura-0123456789.png", 404)):
        f.antworten += [[JOB], sicht]
        r = c.get(f"/api/marke/arbeiter/{AID}/medien/{name}", headers=HB)
        assert r.status_code == status, name
        if status == 200:
            assert r.content == b"BILD"


def test_medien_nur_in_arbeit_und_nur_schlichte_namen(umg):
    f, ordner, c = umg
    (ordner / "foto.jpg").write_bytes(b"BILD")
    assert c.get(f"/api/marke/arbeiter/{AID}/medien/foto.jpg", headers=HB).status_code == 404     # Auftrag unbekannt
    f.antworten.append([dict(JOB, status="fertig")])
    assert c.get(f"/api/marke/arbeiter/{AID}/medien/foto.jpg", headers=HB).status_code == 404
    f.antworten.append([dict(JOB, gueltig=False)])
    assert c.get(f"/api/marke/arbeiter/{AID}/medien/foto.jpg", headers=HB).status_code == 404
    for boese in ("..%2Fx", ".versteckt.jpg", "x.exe"):
        assert c.get(f"/api/marke/arbeiter/{AID}/medien/{boese}", headers=HB).status_code == 404
    f.antworten += [[JOB], _sicht()]
    assert c.get(f"/api/marke/arbeiter/{AID}/medien/fehlt.jpg", headers=HB).status_code == 404


def test_medien_sicht_ausfall_503(umg):
    f, ordner, c = umg
    (ordner / "foto.jpg").write_bytes(b"BILD")
    f.antworten += [[JOB]]
    f.fehler += [None, RuntimeError("db weg")]
    assert c.get(f"/api/marke/arbeiter/{AID}/medien/foto.jpg", headers=HB).status_code == 503


# ─── Arbeiter: Logo ─────────────────────────────────────────────────────


def _logo(c, roh, hb=HB):
    return c.post(f"/api/marke/arbeiter/{AID}/logo", content=roh, headers=hb)


def test_logo_png_und_jpeg_werden_abgelegt_und_zugeordnet(umg):
    f, ordner, c = umg
    namen = {}
    for fmt, endung in (("PNG", "png"), ("JPEG", "jpg")):
        roh = _bild(fmt)
        f.antworten.append([JOB])
        r = _logo(c, roh)
        assert r.status_code == 200, r.text
        name = namen[fmt] = r.json()["name"]
        assert re.fullmatch(rf"marke-radhaus-logo-[0-9a-f]{{10}}\.{endung}", name)
        assert (ordner / name).read_bytes() == roh
        assert name in f.psql.sql[-1] and "'radhaus'" in f.psql.sql[-1] and "medien_mandant" in f.psql.sql[-1]
    # gleicher Inhalt -> gleicher Name (idempotent), keine zweite Datei
    f.antworten.append([JOB])
    assert _logo(c, _bild("PNG")).json()["name"] == namen["PNG"]
    assert len(list(ordner.iterdir())) == 2


def test_logo_zuordnung_scheitert_datei_wird_entfernt(umg):
    f, ordner, c = umg
    f.antworten.append([JOB])
    f.psql.fehler.append(RuntimeError("psql weg"))
    assert _logo(c, _bild()).status_code == 503
    assert list(ordner.iterdir()) == []


def test_logo_abgelehnt(umg):
    f, ordner, c = umg
    assert _logo(c, b"GIF89a....").status_code == 422                           # keine Signatur
    assert _logo(c, b"\x89PNG\r\n\x1a\nkaputt").status_code == 422              # Signatur, aber kein Bild
    assert _logo(c, _bild("PNG")[:-20]).status_code == 422                      # abgeschnitten
    assert _logo(c, _bild("PNG") + b"\0" * (2 * 1024 * 1024)).status_code == 422  # > 2 MB
    assert _logo(c, b"").status_code == 422
    assert f.sql == [] and list(ordner.iterdir()) == []


def test_logo_verfaelschte_idat_pruefsumme_422(umg):
    # Pillow wirft hier SyntaxError ("broken PNG file"), nicht OSError: auch das ist ein kaputtes Logo, kein 500
    f, ordner, c = umg
    roh = bytearray(_bild("PNG"))
    i = roh.index(b"IDAT")
    roh[i + 4 + int.from_bytes(roh[i - 4:i], "big")] ^= 0xFF      # erstes Byte der Pruefsumme
    r = _logo(c, bytes(roh))
    assert r.status_code == 422 and r.json()["detail"] == "Logo ist kaputt"
    assert f.sql == [] and list(ordner.iterdir()) == []


def test_logo_jede_ausnahme_von_pillow_ist_kaputt(umg, monkeypatch):
    # andere Ausnahmen aus Pillow (struct.error, KeyError aus Aufnahmedaten) ebenso
    import struct
    from PIL import ImageFile
    f, ordner, c = umg
    for fehler in (SyntaxError("not a TIFF file"), struct.error("unpack"), KeyError(274)):
        def laden(self, fehler=fehler):
            raise fehler
        monkeypatch.setattr(ImageFile.ImageFile, "load", laden)
        r = _logo(c, _bild("PNG"))
        assert r.status_code == 422 and r.json()["detail"] == "Logo ist kaputt"
    assert f.sql == [] and list(ordner.iterdir()) == []


def test_logo_nur_im_laufenden_chat_auftrag(umg):
    f, ordner, c = umg
    assert _logo(c, _bild()).status_code == 404                                  # Auftrag unbekannt
    f.antworten.append([dict(JOB, status="fertig")])
    assert _logo(c, _bild()).status_code == 409
    f.antworten.append([dict(JOB, art="uebernehmen")])
    assert _logo(c, _bild()).status_code == 422
    assert list(ordner.iterdir()) == []


def test_logo_ordner_fehlt_503(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.delenv("MARKETING_BILD_ORDNER")
    assert _logo(c, _bild()).status_code == 503


# ─── Arbeiter: Spiegeln und Markieren ───────────────────────────────────

GESTALT = {"akzent": "#b45309", "flaeche": "#3b2f2f", "schriften": {"anzeige": "playfair", "text": "manrope"}}


def test_spiegeln_erfolg(umg):
    f, _, c = umg
    f.antworten.append([{"n": 4}])
    r = c.post("/api/marke/arbeiter/spiegeln", headers=HB,
               json={"mandant": "radhaus", "gestalt": GESTALT, "stand": "2026-10-07 10:00 von Anna"})
    assert r.status_code == 200 and r.json() == {"ok": True, "fassung": 4}
    assert "pult_marke_spiegeln('radhaus'" in f.sql[0] and "'2026-10-07 10:00 von Anna'" in f.sql[0]


def test_spiegeln_ungueltig_ist_ok_false_mit_text_aus_dem_spiegel(umg):
    """R5: die DB gibt NULL zurueck und legt den Grund in marken_spiegel.fehler ab - kein Erfolg."""
    f, _, c = umg
    f.antworten += [[{"n": None}], [{"fehler": "Layout ungueltig: schriften.anzeige ist keine Schrift aus dem Register"}]]
    r = c.post("/api/marke/arbeiter/spiegeln", headers=HB,
               json={"mandant": "radhaus", "gestalt": {"akzent": "#b45309"}, "stand": "s"})
    assert r.status_code == 200
    assert r.json() == {"ok": False,
                        "fehler": "Layout ungueltig: schriften.anzeige ist keine Schrift aus dem Register"}
    assert "FROM marketing.marken_spiegel WHERE mandant = 'radhaus'" in f.sql[1]


def test_spiegeln_ungueltig_ohne_fehlertext_bleibt_ok_false(umg):
    f, _, c = umg
    f.antworten += [[{"n": None}], []]
    r = c.post("/api/marke/arbeiter/spiegeln", headers=HB, json={"mandant": "radhaus", "gestalt": {}, "stand": ""})
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["fehler"]


def test_spiegeln_form_ablehnung_ausfall_und_groesse(umg):
    f, _, c = umg
    for body in ({"gestalt": {}, "stand": ""}, {"mandant": "radhaus", "stand": ""},
                 {"mandant": "radhaus", "gestalt": [], "stand": ""}, {"mandant": "radhaus", "gestalt": {}},
                 {"mandant": "radhaus", "gestalt": {}, "stand": "x" * 201}, {"mandant": "BIG", "gestalt": {}, "stand": ""}):
        assert c.post("/api/marke/arbeiter/spiegeln", headers=HB, json=body).status_code == 422, body
    assert c.post("/api/marke/arbeiter/spiegeln", headers=HB, content=b"kein json").status_code == 422
    assert f.sql == []
    gross = {"mandant": "radhaus", "gestalt": {"logo": "x" * (500 * 1024)}, "stand": ""}
    assert c.post("/api/marke/arbeiter/spiegeln", headers=HB, json=gross).status_code == 413
    f.fehler += [_db_fehler("Gestalt muss ein Objekt sein")]
    ok = {"mandant": "radhaus", "gestalt": {}, "stand": ""}
    assert c.post("/api/marke/arbeiter/spiegeln", headers=HB, json=ok).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post("/api/marke/arbeiter/spiegeln", headers=HB, json=ok).status_code == 503


def test_markieren(umg):
    f, _, c = umg
    f.antworten.append([{"n": 2}])
    r = c.post("/api/marke/arbeiter/markieren", headers=HB, json={"mandant": "radhaus"})
    assert r.status_code == 200 and r.json() == {"markiert": 2}
    assert "pult_marke_markieren('radhaus')" in f.sql[0]
    assert c.post("/api/marke/arbeiter/markieren", headers=HB, json={}).status_code == 422
    f.fehler += [_db_fehler("Unbekannt")]
    assert c.post("/api/marke/arbeiter/markieren", headers=HB, json={"mandant": "radhaus"}).status_code == 422
    f.fehler += [RuntimeError("db weg")]
    assert c.post("/api/marke/arbeiter/markieren", headers=HB, json={"mandant": "radhaus"}).status_code == 503


# ─── Fix-Runde 1 ────────────────────────────────────────────────────────


def test_vorschau_logo_ohne_datei_wortmarke(umg):
    f, _, c = umg
    _vorschau_antworten(f, dict(VORSCHLAG, logo="anhang:weg.png"), _sicht(eigene=["weg.png"]))
    r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus&bild_basis={BASIS}", headers=H)
    assert r.status_code == 200 and "weg.png" not in r.text and "Radhaus Jena" in r.text


def test_logo_zwei_getrennte_meldungen(umg, monkeypatch):
    f, _, c = umg
    from spaces.marketing.api import marke
    f.antworten.append([JOB])
    assert "Bildpunkte" not in _logo(c, _bild("PNG")).text
    monkeypatch.setattr(marke, "LOGO_PIXEL_MAX", 10)
    f.antworten.append([JOB])
    r = _logo(c, _bild("PNG"))
    assert r.status_code == 422 and "Bildpunkte" in r.json()["detail"]
    f.antworten.append([JOB])
    r = _logo(c, b"\x89PNG\r\n\x1a\nkaputt")
    assert r.status_code == 422 and "Bildpunkte" not in r.json()["detail"]


def test_spiegeln_413_meldung_passt(umg):
    _, _, c = umg
    gross = {"mandant": "radhaus", "gestalt": {"logo": "x" * (500 * 1024)}, "stand": ""}
    r = c.post("/api/marke/arbeiter/spiegeln", headers=HB, json=gross)
    assert r.status_code == 413 and "Zwischenstand" not in r.json()["detail"]


def test_stand_aufraeumen_ablehnung_422(umg):
    f, _, c = umg
    f.fehler += [_db_fehler("Aufraeumen abgelehnt")]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).status_code == 422


def test_hinweis_aus_ablehnung_422(umg):
    f, _, c = umg
    f.fehler += [_db_fehler("Hinweis abgelehnt")]
    assert c.post(f"/api/pult/inhalte/{IID}/marke_hinweis_aus", headers=H).status_code == 422


# ─── Task 5: Firmenliste fuer den Abgleich, Urheber beim Uebernehmen ────


def test_firmen_fuer_den_abgleich(umg):
    """Der Arbeiter vergleicht Marke.md mit dem Spiegel: aktive Firmen + Spiegel-Teil des Standard-Layouts."""
    f, _, c = umg
    f.antworten.append([
        {"id": "radhaus", "name": "Radhaus", "stand": "2026-10-07 10:00 von Anna",
         "gestalt": {**GESTALT, "grund": "#ffffff", "logo": "data:image/png;base64,AAAA"},
         "hinweise": ["Marke.md: akzent ungültig"], "fehler": "Layout ungueltig: x",
         "profil": {"werte": {"akzent": "#b45309", "logo": "logo.png"}, "abschnitte": {"Ton": "warm", "x": "y"}}},
        {"id": "fin2gether", "name": "fin2gether", "stand": None, "gestalt": None, "hinweise": None, "fehler": None}])
    r = c.get("/api/marke/arbeiter/firmen", headers=HB)
    assert r.status_code == 200
    assert r.json() == {"firmen": [
        {"id": "radhaus", "name": "Radhaus", "stand": "2026-10-07 10:00 von Anna",
         "gestalt": {**GESTALT, "logo": "data:image/png;base64,AAAA"},
         "hinweise": ["Marke.md: akzent ungültig"], "fehler": "Layout ungueltig: x",
         "profil": {"werte": {"akzent": "#b45309"}, "abschnitte": {"Ton": "warm"}}},
        {"id": "fin2gether", "name": "fin2gether", "stand": "", "gestalt": {}, "hinweise": [], "fehler": None,
         "profil": None}]}
    assert "s.hinweise" in f.sql[0] and "s.fehler" in f.sql[0] and "s.profil" in f.sql[0]
    assert "m.aktiv" in f.sql[0] and "marken_spiegel" in f.sql[0] and "l.standard" in f.sql[0]
    f.fehler += [RuntimeError("db weg")]
    assert c.get("/api/marke/arbeiter/firmen", headers=HB).status_code == 503


def test_naechster_uebernehmen_traegt_den_urheber(umg):
    f, _, c = umg
    job = {"id": AID, "art": "uebernehmen", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "",
           "kontext": {}, "verlauf": [], "vorschlag": {"id": VID, "vorschlag": VORSCHLAG}}
    f.antworten += [[{"a": job}], [{"von": "Anna"}]]
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).json() == {"auftrag": {**job, "von": "Anna"}}
    assert "entschieden_von" in f.sql[1] and VID in f.sql[1]


def test_naechster_urheber_nicht_lesbar_liefert_auftrag_trotzdem(umg):
    """Der Auftrag ist schon vergeben: ein Lesefehler beim Urheber darf ihn nicht verlieren."""
    f, _, c = umg
    job = {"id": AID, "art": "uebernehmen", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "",
           "kontext": {}, "verlauf": [], "vorschlag": {"id": VID, "vorschlag": VORSCHLAG}}
    f.antworten.append([{"a": job}])
    f.fehler += [None, RuntimeError("db weg")]
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).json() == {"auftrag": job}


# ─── Schlussrunde (final-review.md) ─────────────────────────────────────


def _stand_kopf(**mehr):
    return [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None, "gestalt": {}, **mehr}]


def test_stand_profil_hinweise_und_letzte_uebernahme(umg):
    """I3/I6: Lese-Hinweise der Marke.md und das Ergebnis der letzten Uebernahme (auch ein Fehlschlag)."""
    f, _, c = umg
    letzte = {"status": "fehler", "antwort": "Übernehmen nicht möglich: Logo x.png nicht gefunden",
              "hinweise": [], "geaendert_am": "2026-10-07 11:00:00+00"}
    f.antworten += [[{"ok": True}], _stand_kopf(hinweise=["Marke.md: akzent ungültig"]), [], [], [], [], [letzte]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["profil_hinweise"] == ["Marke.md: akzent ungültig"]
    assert j["letzte_uebernahme"] == letzte
    assert "s.hinweise" in f.sql[1]
    sql = f.sql[6]
    assert "art = 'uebernehmen'" in sql and "status IN ('fertig', 'fehler')" in sql
    assert "ORDER BY geaendert_am DESC LIMIT 1" in sql and "mandant = 'radhaus'" in sql


def test_stand_ohne_hinweise_und_ohne_uebernahme(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(hinweise=None), [], [], [], [], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["profil_hinweise"] == [] and j["letzte_uebernahme"] is None


def test_stand_aktuell_nur_nach_fertiger_uebernahme(umg):
    """Minor 5: ein angenommener Vorschlag, dessen Uebernahme noch laeuft, ist noch nicht das Profil."""
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], [], []]
    c.get("/api/pult/marke?mandant=radhaus", headers=H)
    sql = f.sql[5]
    assert "a.art = 'uebernehmen'" in sql and "a.status = 'fertig'" in sql and "a.vorschlag = v.id" in sql


def test_entscheiden_braucht_die_firma_der_oberflaeche(umg):
    """Minor 4: ohne oder mit ungueltiger Firma kein Aufruf; die DB vergleicht sie mit dem Vorschlag."""
    f, _, c = umg
    for aktion in ("uebernehmen", "verwerfen"):
        for body in ({"von": "A"}, {"von": "A", "mandant": "GROSS"}, {"von": "A", "mandant": 3}):
            assert c.post(f"/api/pult/marke/vorschlaege/{VID}/{aktion}", headers=H, json=body).status_code == 422
    assert f.sql == []
    f.fehler += [_db_fehler("Der Vorschlag gehört zu einer anderen Firma – bitte neu laden")]
    r = c.post(f"/api/pult/marke/vorschlaege/{VID}/uebernehmen", headers=H, json={"von": "A", "mandant": "fin2gether"})
    assert r.status_code == 422 and r.json()["detail"] == "Der Vorschlag gehört zu einer anderen Firma – bitte neu laden"
    assert "'fin2gether')" in f.sql[0]


def test_vorschau_nur_fuer_die_firma_der_oberflaeche(umg):
    f, _, c = umg
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau", headers=H).status_code == 422
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=GROSS", headers=H).status_code == 422
    assert f.sql == []
    f.antworten.append([])                    # Vorschlag einer anderen Firma: wie unbekannt
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=fin2gether", headers=H).status_code == 404
    assert "v.mandant = 'fin2gether'" in f.sql[0]


def test_arbeiter_profil_hinweise(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = c.post("/api/marke/arbeiter/hinweise", headers=HB,
               json={"mandant": "radhaus", "hinweise": ["Marke.md: akzent ungültig"]})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "marketing.pult_marke_profil_hinweise('radhaus', '[\"Marke.md: akzent ungültig\"]'::jsonb)" in f.sql[0]
    n = len(f.sql)
    for body in ({"hinweise": []}, {"mandant": "radhaus"}, {"mandant": "radhaus", "hinweise": "x"},
                 {"mandant": "radhaus", "hinweise": [1]}, {"mandant": "radhaus", "hinweise": ["x"] * 51}):
        assert c.post("/api/marke/arbeiter/hinweise", headers=HB, json=body).status_code == 422, body
    assert len(f.sql) == n
    assert c.post("/api/marke/arbeiter/hinweise", headers=H, json={"mandant": "radhaus", "hinweise": []}).status_code == 401
    f.fehler += [RuntimeError("db weg")]
    assert c.post("/api/marke/arbeiter/hinweise", headers=HB, json={"mandant": "radhaus", "hinweise": []}).status_code == 503


def test_naechster_chat_traegt_den_offenen_vorschlag(umg):
    """C1/R14: die DB liefert dem Chat-Auftrag den offenen Vorschlag; die Route reicht ihn unveraendert durch."""
    f, _, c = umg
    job = {"id": AID, "art": "chat", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "Ton ruhiger",
           "kontext": {}, "verlauf": [{"nachricht": "Hallo", "antwort": "Hier"}],
           "vorschlag": {"id": VID, "vorschlag": dict(VORSCHLAG, logo="anhang:logo.png")}}
    f.antworten.append([{"a": job}])
    assert c.post("/api/marke/arbeiter/naechster", headers=HB).json() == {"auftrag": job}
    assert len(f.sql) == 1                   # kein Urheber-Lesen beim Chat


# ─── Denkspur (Spec 2026-10-09, Migration 065) ──────────────────────────

DENKEN = f"/api/marke/arbeiter/{AID}/denken"
SCHRITT = {"zeit": "08:03:41", "text": "Frage an Claude"}


def test_denken_route_schreibt_und_meldet_ok(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = c.post(DENKEN, headers=HB, json={"denken": "Let me think", "schritte": [SCHRITT]})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(f.sql) == 1 and "marketing.pult_marke_denken(" in f.sql[0]
    assert f"'{AID}'::uuid" in f.sql[0] and "Let me think" in f.sql[0] and "Frage an Claude" in f.sql[0]


def test_denken_route_verloren_ist_409(umg):
    f, _, c = umg
    f.antworten.append([{"ok": False}])
    r = c.post(DENKEN, headers=HB, json={"denken": "", "schritte": []})
    assert r.status_code == 409 and r.json()["detail"] == "Auftrag nicht mehr in Arbeit"


@pytest.mark.parametrize("body", [
    {"denken": 5, "schritte": []},
    {"denken": "x", "schritte": {}},
    {"denken": "x" * 20101, "schritte": []},
    {"denken": "x", "schritte": [{"zeit": "08:00:00", "text": "t" * 201}]},
    {"denken": "x", "schritte": [{"zeit": "08:00:00"}]},
    {"denken": "x", "schritte": [{"zeit": "08:00:00", "text": "s"}] * 61},
])
def test_denken_route_form_422(umg, body):
    f, _, c = umg
    assert c.post(DENKEN, headers=HB, json=body).status_code == 422
    assert f.sql == []


def test_denken_route_ohne_schluessel_401(umg):
    f, _, c = umg
    assert c.post(DENKEN, json={"denken": "", "schritte": []}).status_code == 401
    assert f.sql == []


def test_denken_route_zu_gross_413(umg):
    f, _, c = umg
    assert c.post(DENKEN, headers=HB, json={"denken": "x" * (300 * 1024), "schritte": []}).status_code == 413
    assert f.sql == []


def test_marke_stand_liefert_spur_und_laufend(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(),
                    [{"id": AID, "nachricht": "Hallo", "antwort": "Hi", "status": "fertig", "hinweise": [],
                      "vorschlag": VID, "denken": "Gedanke",
                      "schritte": [{"zeit": "08:00:00", "text": "Webseite gelesen (3 Seiten)"}],
                      "erstellt_am": "x", "sortiert_am": "y"}],
                    [], [], [],
                    [{"status": "fertig", "antwort": "ok", "hinweise": [], "geaendert_am": "t",
                      "schritte": [{"zeit": "08:05:00", "text": "Rowboat geschrieben"}]}],
                    [{"art": "chat", "denken": "Let me", "schritte": [SCHRITT]}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["auftraege"][0]["denken"] == "Gedanke"
    assert j["auftraege"][0]["schritte"][0]["text"] == "Webseite gelesen (3 Seiten)"
    assert j["letzte_uebernahme"]["schritte"][0]["text"] == "Rowboat geschrieben"
    assert j["laufend"] == {"art": "chat", "denken": "Let me", "schritte": [SCHRITT]}
    assert "coalesce(a.denken, '')" in f.sql[2] and "coalesce(a.schritte" in f.sql[2]
    assert "coalesce(schritte" in f.sql[6]
    assert "status = 'in_arbeit'" in f.sql[7] and "ORDER BY geaendert_am DESC LIMIT 1" in f.sql[7]


def test_marke_stand_ohne_laufenden_auftrag(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], [], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["laufend"] is None


def test_spiegel_schluessel_kennen_logo_dunkel(umg):
    from spaces.marketing.api import marke
    assert marke.SPIEGEL_SCHLUESSEL == ("akzent", "flaeche", "logo", "logo_dunkel", "schriften")
    f, _, c = umg
    gestalt = {"akzent": "#b45309", "logo": "data:image/png;base64,AAAA", "logo_dunkel": "data:image/png;base64,BBBB"}
    f.antworten += [[{"ok": True}], [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None,
                                       "gestalt": gestalt}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["spiegel"]["gestalt"]["logo_dunkel"] == "data:image/png;base64,BBBB"


def test_logo_auch_im_bearbeitungs_auftrag(umg):
    f, _, c = umg
    f.antworten.append([dict(JOB, art="bearbeitung")])
    r = _logo(c, _bild())
    assert r.status_code == 200 and re.fullmatch(r"marke-radhaus-logo-[0-9a-f]{10}\.png", r.json()["name"])


TECH = json.loads((MARKE / "vorlagen" / "newsletter" / "tech.json").read_text(encoding="utf-8"))["bloecke"]


def test_vorlage_nimmt_logo_dunkel_auf_dunklem_grund(umg):
    from spaces.marketing.api import pult
    from spaces.marketing.claw import vorlagen_marke
    _, ordner, _ = umg
    hell_b64 = base64.b64encode(_bild()).decode()
    dunkel_b64 = base64.b64encode(_bild(groesse=(41, 30))).decode()
    gestalt = {"akzent": "#b45309", "logo": f"data:image/png;base64,{hell_b64}",
               "logo_dunkel": f"data:image/png;base64,{dunkel_b64}"}
    laden = {"laden": "Radhaus", "layout": None, "gestalt": gestalt}
    hell = vorlagen_marke.logo_ablegen(gestalt, "radhaus", str(ordner))
    dunkel = vorlagen_marke.logo_ablegen(gestalt, "radhaus", str(ordner), "logo_dunkel")
    fertig, _ = pult._vorlage_fuellen(TECH, "radhaus", laden)
    assert fertig["marke_logo"]["data"]["props"]["url"] == dunkel          # tech: Kopf #080b13
    fertig, _ = pult._vorlage_fuellen(STUDIO, "radhaus", laden)
    assert fertig["marke_logo"]["data"]["props"]["url"] == hell            # studio: heller Grund
    ohne = {**laden, "gestalt": {"akzent": "#b45309", "logo": gestalt["logo"]}}
    fertig, _ = pult._vorlage_fuellen(TECH, "radhaus", ohne)
    assert fertig["marke_logo"]["data"]["props"]["url"] == hell            # ohne logo_dunkel wie heute


def test_vorschau_reicht_logo_dunkel_des_vorschlags_weiter(umg, monkeypatch):
    from spaces.marketing.api import marke
    f, _, c = umg
    gesehen = {}
    monkeypatch.setattr(marke, "_logo_verweis", lambda v, m, schluessel="logo": v.get(schluessel))

    def fuellen(dok, m, laden, logo=None, logo_dunkel=None):
        gesehen.update(logo=logo, logo_dunkel=logo_dunkel)
        return json.loads(json.dumps(dok)), None          # Kopie: STUDIO bleibt fuer andere Tests unberuehrt
    monkeypatch.setattr(marke, "_vorlage_fuellen", fuellen)
    _vorschau_antworten(f, dict(VORSCHLAG, logo="hell.png", logo_dunkel="dunkel.png"))
    assert c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus", headers=H).status_code == 200
    assert gesehen == {"logo": "medien:hell.png", "logo_dunkel": "medien:dunkel.png"}


# --- Task 9: Formular -> Agent ---------------------------------------------------

FORM = {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
        "schrift_anzeige": "playfair", "schrift_text": "manrope", "webseite": "https://radhaus.example/",
        "abschnitte": {"Ton": "Ruhig, per Du.", "Bildstil": "Warme Werkstattfotos, Tageslicht."}}


def test_bearbeiten_legt_nur_den_auftrag_an(umg):
    f, ordner, c = umg
    f.antworten.append([{"id": AID}])
    r = c.post("/api/pult/marke/bearbeiten", headers=H, json={"mandant": "radhaus", "formular": FORM})
    assert r.status_code == 200 and r.json() == {"auftrag": AID}
    assert len(f.sql) == 1 and "marketing.pult_marke_bearbeitung_anlegen('radhaus'" in f.sql[0]
    assert "Warme Werkstattfotos" in f.sql[0] and '"Angebote": ""' in f.sql[0]
    assert list(ordner.iterdir()) == []                         # kein direktes Speichern, keine Datei


@pytest.mark.parametrize("formular", [
    None, [], {**FORM, "akzent": 5}, {**FORM, "akzent": "x" * 21}, {**FORM, "webseite": "x" * 301},
    {**FORM, "abschnitte": {"Geheim": "x"}}, {**FORM, "abschnitte": {"Ton": "x" * 8001}},
    {**FORM, "logo": "a.png"}, {**FORM, "abschnitte": []}])
def test_bearbeiten_form_422(umg, formular):
    f, _, c = umg
    assert c.post("/api/pult/marke/bearbeiten", headers=H,
                  json={"mandant": "radhaus", "formular": formular}).status_code == 422
    assert f.sql == []


def test_bearbeiten_db_ablehnung_422(umg):
    f, _, c = umg
    f.fehler += [_db_fehler("Der Assistent arbeitet gerade")]
    r = c.post("/api/pult/marke/bearbeiten", headers=H, json={"mandant": "radhaus", "formular": FORM})
    assert r.status_code == 422 and r.json()["detail"] == "Der Assistent arbeitet gerade"


# --- Video-Vorgaben (27.12.2026): eigenes Formular {"video": ...} --------------------------

VIDEO_LEER = {s: "" for s in video_steuerung.MARKE_SCHLUESSEL}


def test_bearbeiten_nimmt_das_video_formular(umg):
    f, _, c = umg
    video = {**VIDEO_LEER, "video_buendel": "fortbildung", "video_ton": "locker"}
    for formular in (video, VIDEO_LEER, {**VIDEO_LEER, "video_buendel": "bisher"}):
        f.antworten.append([{"id": AID}])
        r = c.post("/api/pult/marke/bearbeiten", headers=H,
                   json={"mandant": "radhaus", "formular": {"video": formular}})
        assert r.status_code == 200 and r.json() == {"auftrag": AID}
        # genau die neun Schluessel, sonst nichts (keine leeren Abschnitte: die hiessen "loeschen")
        gesendet = re.search(r"pult_marke_bearbeitung_anlegen\('radhaus', '(.*)'::jsonb\)", f.sql[-1]).group(1)
        assert json.loads(gesendet) == {"video": formular}


@pytest.mark.parametrize("formular", [
    {**FORM, "video": VIDEO_LEER}, {"video": VIDEO_LEER, "abschnitte": {}}, {"video": VIDEO_LEER, "x": 1},
    {"video": {}}, {"video": None}, {"video": []}, {"video": {**VIDEO_LEER, "video_fremd": ""}},
    {"video": {k: w for k, w in VIDEO_LEER.items() if k != "video_belege"}},
    {"video": {**VIDEO_LEER, "video_ton": "lustig"}}, {"video": {**VIDEO_LEER, "video_ton": "du"}},
    {"video": {**VIDEO_LEER, "video_ton": None}}, {"video": {**VIDEO_LEER, "video_ton": ["locker"]}},
    {"video": {**VIDEO_LEER, "video_ton": " locker"}}, {"video": {**VIDEO_LEER, "video_buendel": "keins"}},
    dict(VIDEO_LEER), {**FORM, "video_ton": "locker"}])
def test_video_formular_422_vor_jedem_sql(umg, formular):
    f, _, c = umg
    r = c.post("/api/pult/marke/bearbeiten", headers=H, json={"mandant": "radhaus", "formular": formular})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert f.sql == []


def test_profil_mit_video_werten(umg):
    from spaces.marketing.api import marke
    f, _, c = umg
    profil = {"werte": {"akzent": "#123456", "video_buendel": "fortbildung", "video_ton": "locker"}, "abschnitte": {}}
    f.antworten.append([{"ok": True}])
    r = c.post("/api/marke/arbeiter/profil", headers=HB, json={"mandant": "radhaus", "profil": profil})
    assert r.status_code == 200 and '"video_ton": "locker"' in f.sql[-1]
    assert marke._profil_lesen(profil) == profil
    n = len(f.sql)
    for falsch in ({"video_ton": "lustig"}, {"video_ton": ""}, {"video_ton": 5}, {"video_fremd": "x"}):
        r = c.post("/api/marke/arbeiter/profil", headers=HB,
                   json={"mandant": "radhaus", "profil": {"werte": falsch, "abschnitte": {}}})
        assert r.status_code == 422, falsch
        # aus der Datenbank gelesen faellt nur der fremde Wert weg
        gelesen = marke._profil_lesen({"werte": {"akzent": "#123456", **falsch}, "abschnitte": {}})
        assert gelesen == {"werte": {"akzent": "#123456"}, "abschnitte": {}}, falsch
    assert len(f.sql) == n


def test_profil_werte_wie_der_arbeiter():
    """Server und PC kennen dieselben Werte: meldete der PC einen mehr, lehnte der Server das ganze Profil ab."""
    from spaces.marketing.api import marke
    from spaces.marketing.workers import marken_arbeiter
    assert set(marke.PROFIL_WERTE) == set(marken_arbeiter.PROFIL_WERTE)


def test_video_werte_sind_kein_text():
    """Kein Rueckgaengig und nie direkt: Video-Vorgaben zaehlen als Werte, auch neben einem Abschnitt."""
    from spaces.marketing.api import marke
    video = {"feld": "video_ton", "vorher": "", "nachher": "locker"}
    text = {"feld": "Ton", "vorher": "", "nachher": "Ruhig"}
    assert marke._nur_abschnitte([text]) is True
    assert marke._nur_abschnitte([video]) is False and marke._nur_abschnitte([text, video]) is False
    assert marke._nur_text({"video_ton": "locker", "aenderungen": [video]}) is False
    assert marke._nur_text({"video_ton": "locker"}) is False
    assert marke._nur_text({"video_ton": "locker", "abschnitte": {"Ton": "Ruhig"},
                            "aenderungen": [text, video]}) is False


def test_kein_direktes_speichern_des_profils():
    pfade = {getattr(r, "path", "") for r in server.app.routes}
    assert "/api/pult/marke/bearbeiten" in pfade
    assert not any(p.startswith("/api/pult/marke") and any(w in p for w in ("speichern", "profil", "schreiben"))
                   for p in pfade)


def test_abschnitte_gleich_markenprofil():
    from spaces.marketing.api import marke
    assert marke.ABSCHNITTE == markenprofil.ABSCHNITT_REIHENFOLGE


def test_stand_laeuft_auch_bei_bearbeitung(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None,
                                       "gestalt": {}}], [], [{"art": "bearbeitung", "erstellt_am": "x"}]]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).json()["laeuft"] is True


def test_stand_laufend_ohne_wissen_lauf(umg):
    """Task-1-Review: ein laufender Wissen-Lauf zeigt sein Denken nicht im Chat-Bereich."""
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], [], []]
    c.get("/api/pult/marke?mandant=radhaus", headers=H)
    assert "art IN ('chat', 'bearbeitung', 'uebernehmen')" in f.sql[7] and "wissen" not in f.sql[7]


# ─── Schlussrunde (final-review.md I1/I2, T13) ──────────────────────────


def test_naechster_waehlt_arten_nur_aus_erlaubten(umg):
    """R7: der Wissens-Faden holt mit ?arten=wissen nur Wissens-Laeufe; Unbekanntes geht nie an die DB."""
    f, _, c = umg
    f.antworten.append([{"a": None}])
    assert c.post("/api/marke/arbeiter/naechster?arten=wissen", headers=HB).json() == {"auftrag": None}
    assert "pult_marke_naechster('5 minutes'::interval, ARRAY['wissen']::text[])" in f.sql[-1]
    f.antworten.append([{"a": None}])
    c.post("/api/marke/arbeiter/naechster?arten=chat,wissen,chat", headers=HB)
    assert "ARRAY['chat', 'wissen']::text[]" in f.sql[-1]
    n = len(f.sql)
    for falsch in ("", "unsinn", "wissen,unsinn", "wissen'); DROP TABLE x; --"):
        r = c.post("/api/marke/arbeiter/naechster", params={"arten": falsch}, headers=HB)
        assert r.status_code == 422, falsch
    assert len(f.sql) == n


def test_stand_wissen_laufender_vor_wartendem(umg):
    """T13: ein laufender Wissens-Lauf steht vor einem neueren wartenden, sonst der neueste abgeschlossene."""
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], [], [], [], []]
    c.get("/api/pult/marke?mandant=radhaus", headers=H)
    assert ("ORDER BY CASE status WHEN 'in_arbeit' THEN 0 WHEN 'offen' THEN 1 ELSE 2 END, erstellt_am DESC"
            in f.sql[8])
    assert "Ersetzt durch einen neueren Wissens-Lauf." in f.sql[8]


def test_stand_profil_aus_dem_spiegel_nicht_aus_dem_vorschlag(umg):
    """R8: das Formular wird aus dem echten Profil der Marke.md vorbefuellt (marken_spiegel.profil)."""
    f, _, c = umg
    echt = {"werte": {"akzent": "#123456", "webseite": "https://radhaus.example"},
            "abschnitte": {"Ton": "Aus Marke.md", "Bildstil": "Nur in Rowboat"}}
    angenommen = {**VORSCHLAG, "abschnitte": {"Ton": "Aus dem Vorschlag"}}
    f.antworten += [[{"ok": True}], _stand_kopf(profil=echt), [], [], [], [{"vorschlag": angenommen}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["profil"] == echt
    assert j["aktuell"]["abschnitte"] == {"Ton": "Aus dem Vorschlag"}
    assert "s.profil" in f.sql[1]


def test_stand_profil_rueckfall_auf_den_letzten_angenommenen(umg):
    f, _, c = umg
    angenommen = {**VORSCHLAG, "abschnitte": {"Ton": "warm"}}
    f.antworten += [[{"ok": True}], _stand_kopf(profil=None), [], [], [], [{"vorschlag": angenommen}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["profil"] == j["aktuell"] and j["profil"]["abschnitte"] == {"Ton": "warm"}
    f.antworten += [[{"ok": True}], _stand_kopf(profil={"werte": "kaputt"}), [], [], [], []]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).json()["profil"] is None


def test_arbeiter_profil_meldet_das_echte_profil(umg):
    f, _, c = umg
    profil = {"werte": {"akzent": "#123456", "webseite": "https://radhaus.example"},
              "abschnitte": {"Ton": "Ruhig, per Du – \"klar\"."}}
    f.antworten.append([{"ok": True}])
    r = c.post("/api/marke/arbeiter/profil", headers=HB, json={"mandant": "radhaus", "profil": profil})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "pult_marke_profil_melden('radhaus'" in f.sql[-1] and "Ruhig, per Du" in f.sql[-1]


@pytest.mark.parametrize("profil", [
    None, [], {"werte": {}}, {"werte": {}, "abschnitte": {}, "x": 1},
    {"werte": {"logo": "logo.png"}, "abschnitte": {}},
    {"werte": {"akzent": "data:image/png;base64,AAAA"}, "abschnitte": {}},
    {"werte": {"akzent": 5}, "abschnitte": {}}, {"werte": {"akzent": "x" * 301}, "abschnitte": {}},
    {"werte": {}, "abschnitte": {"Geheim": "x"}}, {"werte": {}, "abschnitte": {"Ton": 1}},
    {"werte": {}, "abschnitte": {n: "x" * 9000 for n in ("Kurz gesagt", "Wer wir sind", "Menschen", "Zielgruppe", "Ton", "Wörter", "Angebote",
                                                           "Abgrenzung", "Do & Don'ts", "Fakten und Zahlen", "Bildstil", "Kanäle",
                                                           "Kontakt und Impressum", "Stimme")}}])
def test_arbeiter_profil_form_422(umg, profil):
    f, _, c = umg
    r = c.post("/api/marke/arbeiter/profil", headers=HB, json={"mandant": "radhaus", "profil": profil})
    assert r.status_code == 422
    assert f.sql == []


# --- Aussehen der Laden-Oberflaeche (Paket C4, 19.10.2026) -------------------------------------------

LOGO_URL = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nlogo").decode()


def test_aussehen_liefert_gueltige_werte_und_logo(umg):
    f, _, c = umg
    f.antworten += [[{"name": "fin2gether", "werte": {"akzent": "#f66c1e", "zweitfarbe": "#95c11f",
                                                      "grund": "#ffffff", "text": "#383838",
                                                      "schrift_anzeige": "montserrat", "schrift_text": "dm-sans",
                                                      "webseite": "https://x"},
                      "logo": LOGO_URL, "logo_dunkel": None}]]
    r = c.get("/api/pult/marke/aussehen?mandant=radhaus", headers=H)
    assert r.status_code == 200
    assert r.json() == {"name": "fin2gether", "akzent": "#f66c1e", "zweitfarbe": "#95c11f", "grund": "#ffffff",
                        "text": "#383838", "schrift_anzeige": "montserrat", "schrift_text": "dm-sans",
                        "logo": LOGO_URL, "logo_dunkel": None}
    assert len(f.sql) == 1 and "UPDATE" not in f.sql[0].upper() and "_marke_aufraeumen" not in f.sql[0]


def test_aussehen_verwirft_ungueltiges(umg):
    f, _, c = umg
    f.antworten += [[{"name": "X", "werte": {"akzent": "rot", "zweitfarbe": "#12", "schrift_anzeige": "comic",
                                             "schrift_text": "<b>"}, "logo": "javascript:alert(1)",
                     "logo_dunkel": "data:image/svg+xml;base64,PHN2Zz4="}]]
    j = c.get("/api/pult/marke/aussehen?mandant=radhaus", headers=H).json()
    assert j == {"name": "X", "akzent": None, "zweitfarbe": None, "grund": None, "text": None,
                 "schrift_anzeige": None, "schrift_text": None, "logo": None, "logo_dunkel": None}


def test_aussehen_ohne_spiegel(umg):
    f, _, c = umg
    f.antworten += [[{"name": "Radhaus", "werte": None, "logo": None}]]
    assert c.get("/api/pult/marke/aussehen?mandant=radhaus", headers=H).json()["akzent"] is None


def test_aussehen_unbekannte_firma_und_schluessel(umg):
    f, _, c = umg
    f.antworten += [[]]
    assert c.get("/api/pult/marke/aussehen?mandant=radhaus", headers=H).status_code == 404
    assert c.get("/api/pult/marke/aussehen?mandant=radhaus").status_code in (401, 403)


def test_aussehen_mit_eigenem_schmalem_schluessel(umg, monkeypatch):
    """Ivans Laden (C4, User-Entscheid "nur Aussehen"): ein eigener Schluessel, der NUR das Aussehen liest -
    der Pult-Schluessel wuerde die Marketingdaten aller Firmen oeffnen."""
    f, _, c = umg
    monkeypatch.setenv("MARKETING_AUSSEHEN_KEY", "aussehen-k")
    f.antworten += [[{"name": "fin2gether", "werte": {"akzent": "#f66c1e"}, "logo": None, "logo_dunkel": None}]]
    r = c.get("/api/pult/marke/aussehen?mandant=radhaus", headers={"X-Aussehen-Key": "aussehen-k"})
    assert r.status_code == 200 and r.json()["akzent"] == "#f66c1e"
    assert c.get("/api/pult/marke/aussehen?mandant=radhaus",
                 headers={"X-Aussehen-Key": "falsch"}).status_code == 401
    # Er oeffnet nichts sonst
    assert c.get("/api/pult/marke?mandant=radhaus", headers={"X-Pult-Key": "aussehen-k"}).status_code == 401
    assert c.get("/api/pult/inhalte?mandant=radhaus", headers={"X-Pult-Key": "aussehen-k"}).status_code == 401
    assert c.get("/api/pult/marke?mandant=radhaus", headers={"X-Aussehen-Key": "aussehen-k"}).status_code == 401


def test_aussehen_ohne_eingerichteten_schmalen_schluessel(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.delenv("MARKETING_AUSSEHEN_KEY", raising=False)
    assert c.get("/api/pult/marke/aussehen?mandant=radhaus", headers={"X-Aussehen-Key": ""}).status_code == 401


# ─── Quellen, direkte Uebernahme, Rueckgaengig, erweiterter Stand (Task 3) ──

QUELLE = {"titel": "Radhaus", "url": "https://radhaus.example/ueber-uns", "art": "gelesen"}


def test_quellen_route_speichert(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    liste = [QUELLE, {"titel": "Suche", "url": "http://x.example/a?b=1", "art": "websuche"}]
    r = c.post(f"/api/marke/arbeiter/{AID}/quellen", headers=HB, json={"quellen": liste})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert f"pult_marke_quellen('{AID}'::uuid" in f.sql[0] and "radhaus.example" in f.sql[0]
    f.antworten.append([{"ok": False}])
    r = c.post(f"/api/marke/arbeiter/{AID}/quellen", headers=HB, json={"quellen": []})
    assert r.json() == {"ok": False}


@pytest.mark.parametrize("quellen", [
    [{**QUELLE, "url": "javascript:alert(1)"}],
    [{**QUELLE, "url": "ftp://x.example/a"}],
    [QUELLE] * 13,
    [{"url": QUELLE["url"], "art": "gelesen"}],
    [{**QUELLE, "titel": "   "}],
    [{**QUELLE, "titel": ""}],
    [{**QUELLE, "titel": "t" * 121}],
    [{**QUELLE, "url": "https://x.example/" + "a" * 500}],
    [{**QUELLE, "art": "geraten"}],
    [{**QUELLE, "extra": "x"}],
    [{**QUELLE, "titel": 5}],
    ["https://x.example"],
    {"titel": "x"},
    "keine liste",
    None,
])
def test_quellen_route_lehnt_ab(umg, quellen):
    f, _, c = umg
    r = c.post(f"/api/marke/arbeiter/{AID}/quellen", headers=HB, json={"quellen": quellen})
    assert r.status_code == 422, quellen
    assert f.sql == []


def test_quellen_grenzen_wie_sql():
    from spaces.marketing.api.marke import quellen_pruefen
    assert quellen_pruefen([QUELLE] * 12) == [QUELLE] * 12
    assert quellen_pruefen([{**QUELLE, "titel": "t" * 120}])[0]["titel"] == "t" * 120
    assert quellen_pruefen([{**QUELLE, "url": "https://" + "a" * 492}])      # genau 500 Zeichen
    assert quellen_pruefen([]) == []


def test_vorschlag_direkt_nimmt_sofort_an(umg):
    f, _, c = umg
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus"}], [{"id": AID}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
               json={"vorschlag": {"abschnitte": {"Ton": "warm"}, "direkt": True}, "antwort": "Hier", "direkt": True})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": True}
    assert "pult_marke_vorschlag" in f.sql[0]
    assert f"pult_marke_uebernehmen('{VID}'::uuid, 'Agent (direkt)', 'radhaus')" in f.sql[2]


def test_vorschlag_direkt_scheitert_bleibt_offen(umg):
    f, _, c = umg
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus"}]]
    f.fehler += [None, None, _db_fehler("Inzwischen gibt es ein neueres Profil – bitte neu laden")]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
               json={"vorschlag": {"abschnitte": {"Ton": "warm"}, "direkt": True}, "antwort": "Hier", "direkt": True})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": False}
    assert "pult_marke_uebernehmen" in f.sql[2]


def test_vorschlag_direkt_muss_bool_sein(umg):
    f, _, c = umg
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
               json={"vorschlag": {}, "antwort": "a", "direkt": "ja"})
    assert r.status_code == 422 and f.sql == []


def test_rueckgaengig_route(umg):
    f, _, c = umg
    f.antworten.append([{"id": AID}])
    r = c.post(f"/api/pult/marke/vorschlaege/{VID}/rueckgaengig", headers=H, json={"von": "Anna", "mandant": "radhaus"})
    assert r.status_code == 200 and r.json() == {"auftrag": AID}
    assert f"pult_marke_rueckgaengig('{VID}'::uuid, 'Anna', 'radhaus')" in f.sql[0]
    for text in ("Inzwischen gibt es eine neuere Änderung – Rückgängig geht nur für die letzte.",
                 "Der Assistent arbeitet gerade", "Vorschlag zu groß"):
        f.fehler += [_db_fehler(text)]
        r = c.post(f"/api/pult/marke/vorschlaege/{VID}/rueckgaengig", headers=H,
                   json={"von": "Anna", "mandant": "radhaus"})
        assert r.status_code == 422 and r.json()["detail"] == text
    f.fehler += [RuntimeError("db weg")]
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/rueckgaengig", headers=H,
                  json={"von": "Anna", "mandant": "radhaus"}).status_code == 503
    n = len(f.sql)
    assert c.post("/api/pult/marke/vorschlaege/kaputt/rueckgaengig", headers=H,
                  json={"von": "A", "mandant": "radhaus"}).status_code == 404
    assert c.post(f"/api/pult/marke/vorschlaege/{VID}/rueckgaengig", headers=H,
                  json={"mandant": "radhaus"}).status_code == 422
    assert len(f.sql) == n


V1, V2 = "44444444-4444-4444-4444-444444444444", "55555555-5555-5555-5555-555555555555"
KOPF = [{"name": "Radhaus", "stand": "s", "gespiegelt_am": None, "fehler": None, "gestalt": {}}]
AEND = [{"feld": "Ton", "vorher": "", "nachher": "warm"}]


def _runde(aid, vid, **mehr):
    return {"id": aid, "nachricht": "n", "antwort": "a", "status": "fertig", "hinweise": [], "vorschlag": vid,
            "erstellt_am": "x", "sortiert_am": "y", "quellen": [QUELLE], "art": "chat", "vid": vid,
            "v_status": "angenommen", "v_direkt": True, "v_aenderungen": AEND, **mehr}


def _stand(f, c, runden, jung, gesamt=2):
    # Reihenfolge: aufraeumen, kopf, runden, offen, v, ang, letzte, laufend, wissen, gesamt, juengste
    f.antworten += [[{"ok": True}], KOPF, runden, [], [], [], [], [], [], [{"n": gesamt}], jung]
    return c.get("/api/pult/marke?mandant=radhaus", headers=H).json()


def test_stand_rueckgaengig_nur_juengster(umg):
    f, _, c = umg
    runden = [_runde(AID, V1), _runde("66666666-6666-6666-6666-666666666666", V2)]
    j = _stand(f, c, runden, [{"id": V2, "erstellt_am": "2026-10-20 10:05:00+00"},
                              {"id": V1, "erstellt_am": "2026-10-20 10:00:00+00"}])
    a1, a2 = j["auftraege"]
    assert a1["aenderung"]["rueckgaengig_moeglich"] is False and a2["aenderung"]["rueckgaengig_moeglich"] is True
    assert a2["aenderung"] == {"vid": V2, "status": "angenommen", "direkt": True, "aenderungen": AEND,
                               "rueckgaengig_moeglich": True, "rueckgaengig_gemacht": False}
    assert "status = 'angenommen'" in f.sql[10] and "ORDER BY erstellt_am DESC" in f.sql[10]
    assert "entschieden_am" not in f.sql[10]


def test_stand_rueckgaengig_gleichstand_keiner(umg):
    f, _, c = umg
    runden = [_runde(AID, V1), _runde("66666666-6666-6666-6666-666666666666", V2)]
    j = _stand(f, c, runden, [{"id": V2, "erstellt_am": "t"}, {"id": V1, "erstellt_am": "t"}])
    assert [a["aenderung"]["rueckgaengig_moeglich"] for a in j["auftraege"]] == [False, False]


def test_stand_rueckgaengig_nur_direkt_und_angenommen(umg):
    f, _, c = umg
    j = _stand(f, c, [_runde(AID, V2, v_direkt=False)], [{"id": V2, "erstellt_am": "t"}])
    assert j["auftraege"][0]["aenderung"]["rueckgaengig_moeglich"] is False
    f.antworten.clear()
    j = _stand(f, c, [_runde(AID, V2, v_direkt=None, v_status="offen")], [{"id": V2, "erstellt_am": "t"}])
    assert j["auftraege"][0]["aenderung"]["direkt"] is False
    assert j["auftraege"][0]["aenderung"]["rueckgaengig_moeglich"] is False


@pytest.mark.parametrize("aend, logo", [
    ([{"feld": "akzent", "vorher": "#000000", "nachher": "#9a3412"}], None),
    ([{"feld": "Ton", "vorher": "", "nachher": "warm"}, {"feld": "webseite", "vorher": "", "nachher": "https://x.de"}],
     None),
    ([{"feld": "schrift_text", "vorher": "", "nachher": "Inter"}], None),
    ([{"feld": "Ton", "vorher": "", "nachher": "warm"}], True),      # Logo geaendert (steht nie in der Liste)
    ([], None)])
def test_stand_rueckgaengig_nur_fuer_abschnitte(umg, aend, logo):
    """Rueckgaengig (078/086) setzt nur Abschnittstexte zurueck: eine direkte Wert-Aenderung waehrend der
    Einrichtung (Farbe, Schrift, Webseite, Logo) bekommt keinen Knopf."""
    f, _, c = umg
    j = _stand(f, c, [_runde(AID, V2, v_aenderungen=aend, v_logo=logo)], [{"id": V2, "erstellt_am": "t"}])
    assert j["auftraege"][0]["aenderung"]["rueckgaengig_moeglich"] is False
    assert "v_logo" not in j["auftraege"][0]
    assert "jsonb_strip_nulls(v.vorschlag) ?| ARRAY['logo', 'logo_bearbeiten', 'logo_dunkel', 'logo_original']" \
        in f.sql[2]


def test_stand_runde_hat_quellen_und_art(umg):
    f, _, c = umg
    roh = {"id": AID, "nachricht": "n", "antwort": "a", "status": "fertig", "hinweise": [], "vorschlag": None,
           "erstellt_am": "x", "sortiert_am": "y", "quellen": None, "art": "bearbeitung", "vid": None,
           "v_status": None, "v_direkt": None, "v_aenderungen": None}
    j = _stand(f, c, [_runde(AID, V1), roh], [{"id": V1, "erstellt_am": "t"}])
    a1, a2 = j["auftraege"]
    assert a1["quellen"] == [QUELLE] and a1["art"] == "chat"
    assert a2["quellen"] == [] and a2["art"] == "bearbeitung" and a2["aenderung"] is None
    for k in ("vid", "v_status", "v_direkt", "v_aenderungen", "sortiert_am"):
        assert k not in a1 and k not in a2
    assert "LEFT JOIN marketing.marken_vorschlaege v ON v.id = a.vorschlag" in f.sql[2]


def test_stand_alle_hebt_grenze(umg):
    f, _, c = umg
    j = _stand(f, c, [], [], gesamt=37)
    assert "LIMIT 10)" in f.sql[2] and "LIMIT 100" not in f.sql[2] and j["runden_gesamt"] == 37
    assert "count(*)" in f.sql[9] and "art IN ('chat', 'bearbeitung')" in f.sql[9]
    f.antworten += [[{"ok": True}], KOPF, [], [], [], [], [], [], [], [{"n": 37}], []]
    c.get("/api/pult/marke?mandant=radhaus&alle=1", headers=H)
    assert "LIMIT 100)" in f.sql[13]


def test_stand_rueckgaengig_gemacht(umg):
    """Review Task 5: die Seite zeigt "Rückgängig gemacht", wenn ein Gegenvorschlag (rueckgaengig_von) existiert."""
    f, _, c = umg
    runden = [_runde(AID, V1), _runde("66666666-6666-6666-6666-666666666666", V2)]
    f.antworten += [[{"ok": True}], KOPF, runden, [], [], [], [], [], [], [{"n": 2}],
                    [{"id": "77777777-7777-7777-7777-777777777777", "erstellt_am": "2026-10-20 10:09:00+00"}],
                    [{"von": V1}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    a1, a2 = j["auftraege"]
    assert a1["aenderung"]["rueckgaengig_gemacht"] is True and a1["aenderung"]["rueckgaengig_moeglich"] is False
    assert a2["aenderung"]["rueckgaengig_gemacht"] is False
    sql = f.sql[11]
    assert "rueckgaengig_von" in sql and "mandant = 'radhaus'" in sql
    assert f"'{V1}'" in sql and f"'{V2}'" in sql and len(f.sql) == 12


def test_stand_rueckgaengig_gemacht_ohne_vorschlaege_keine_abfrage(umg):
    f, _, c = umg
    roh = {"id": AID, "nachricht": "n", "antwort": "a", "status": "fertig", "hinweise": [], "vorschlag": None,
           "erstellt_am": "x", "sortiert_am": "y", "quellen": None, "art": "chat", "vid": None,
           "v_status": None, "v_direkt": None, "v_aenderungen": None}
    j = _stand(f, c, [roh], [])
    assert j["auftraege"][0]["aenderung"] is None
    assert not any("rueckgaengig_von' IN" in q for q in f.sql)


# ─── Abschluss-Review (Final-Fix) ───────────────────────────────────────


def test_stand_rueckgaengig_gemacht_zaehlt_nur_angenommene_gegenvorschlaege(umg):
    """I1: ein offener, verworfener oder ersetzter Gegenvorschlag macht nichts rueckgaengig."""
    f, _, c = umg
    runden = [_runde(AID, V1)]
    f.antworten += [[{"ok": True}], KOPF, runden, [], [], [], [], [], [], [{"n": 1}],
                    [{"id": V1, "erstellt_am": "t"}], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["auftraege"][0]["aenderung"]["rueckgaengig_gemacht"] is False
    sql = f.sql[11]
    assert "rueckgaengig_von" in sql and "status = 'angenommen'" in sql


def test_stand_offener_vorschlag_meldet_ist_rueckgaengig(umg):
    """I1: die Seite erkennt einen offenen Gegenvorschlag (rueckgaengig_von gesetzt)."""
    f, _, c = umg
    gegen = {"abschnitte": {"Ton": ""}, "direkt": True, "aenderungen": AEND, "rueckgaengig_von": V1}
    f.antworten += [[{"ok": True}], KOPF, [], [], [{"id": V2, "vorschlag": gegen, "erstellt_am": "z"}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["vorschlag"] == {"id": V2, "vorschlag": gegen, "erstellt_am": "z", "ist_rueckgaengig": True}
    for roh in ({**VORSCHLAG}, {**VORSCHLAG, "rueckgaengig_von": ""}, {**VORSCHLAG, "rueckgaengig_von": None}):
        f.antworten += [[{"ok": True}], KOPF, [], [], [{"id": V2, "vorschlag": roh, "erstellt_am": "z"}]]
        j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
        assert j["vorschlag"]["ist_rueckgaengig"] is False, roh


def test_stand_aktuell_ueberspringt_teilweise_rueckgaengig_vorschlaege(umg):
    """Minor 2: ein angenommener Gegenvorschlag ist nur ein Teilprofil und taugt nicht als Rueckfall."""
    f, _, c = umg
    f.antworten += [[{"ok": True}], KOPF, [], [], [], []]
    c.get("/api/pult/marke?mandant=radhaus", headers=H)
    sql = f.sql[5]
    assert "status = 'angenommen'" in sql and "vorschlag->>'rueckgaengig_von' IS NULL" in sql


@pytest.mark.parametrize("url", [
    "https://user:pw@x.example/",
    "https://x.example@boese.example/a",
    "http://@x.example",
    "https://x.example /a",
    "https://x.example/a\tb",
    "https://x.example/a\nb",
    "https://x.example/a\rb",
    "https://x.example/a\x01b",
    "https://x.example/a\x7fb",
    "https://x.example/a\x85b",
    "https://x.example/a\u00a0b",
    "https://x.example/a\u2028b",
    " https://x.example/",
])
def test_quellen_route_lehnt_zugangsdaten_und_steuerzeichen_ab(umg, url):
    """I2: Zugangsdaten in der Adresse und Leer-/Steuerzeichen irgendwo in der url."""
    f, _, c = umg
    r = c.post(f"/api/marke/arbeiter/{AID}/quellen", headers=HB, json={"quellen": [{**QUELLE, "url": url}]})
    assert r.status_code == 422, url
    assert f.sql == []


def test_quellen_at_im_pfad_oder_suche_bleibt_gueltig():
    from spaces.marketing.api.marke import quellen_pruefen
    for url in ("https://x.example/a@b", "https://x.example?mail=a@b", "https://x.example#a@b",
                "https://x.example/p?q=1@2#f"):
        assert quellen_pruefen([{**QUELLE, "url": url}])[0]["url"] == url


def test_vorschlag_direkt_nur_wenn_auch_der_vorschlag_direkt_ist(umg):
    """Minor 3: body.direkt allein reicht nicht - der gespeicherte Vorschlag muss direkt: true tragen."""
    f, _, c = umg
    for vorschlag in ({"abschnitte": {"Ton": "warm"}}, {"abschnitte": {"Ton": "warm"}, "direkt": False},
                      {"abschnitte": {"Ton": "warm"}, "direkt": "true"}):
        f.sql.clear()
        f.antworten += [[{"id": VID}]]
        r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
                   json={"vorschlag": vorschlag, "antwort": "Hier", "direkt": True})
        assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": False}, vorschlag
        assert len(f.sql) == 1 and not any("pult_marke_uebernehmen" in q for q in f.sql)
    f.sql.clear()
    f.antworten += [[{"id": VID}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB,
               json={"vorschlag": {"abschnitte": {"Ton": "warm"}, "direkt": True}, "antwort": "Hier",
                     "direkt": False})
    assert r.json() == {"vorschlag": VID, "direkt": False} and len(f.sql) == 1


# ─── Stimmen fuer Reels und Podcast (Reels Stufe 1, E2) ──────────────────


def test_stimmen_route(umg, monkeypatch):
    f, _, c = umg
    monkeypatch.setenv("MARKETING_STIMMEN", " eigene-a,eigene-b\r\n")
    r = c.get("/api/pult/stimmen", headers=H)
    assert r.status_code == 200 and r.json() == {"stimmen": ["eigene-a", "eigene-b"]}
    assert f.sql == []


def test_stimmen_vorgabe_und_ungueltige_namen(umg, monkeypatch):
    _, _, c = umg
    monkeypatch.delenv("MARKETING_STIMMEN", raising=False)
    assert c.get("/api/pult/stimmen", headers=H).json() == {"stimmen": ["eigene-a", "eigene-b", "eigene-c"]}
    monkeypatch.setenv("MARKETING_STIMMEN", "Anna,../x,ok_1,,ok_1, b ")
    assert c.get("/api/pult/stimmen", headers=H).json() == {"stimmen": ["ok_1", "b"]}


def test_stimmen_ungueltige_namen_werden_gemeldet(umg, monkeypatch, caplog):
    import logging
    _, _, c = umg
    monkeypatch.setenv("MARKETING_STIMMEN", "Anna,ok,../x")
    with caplog.at_level(logging.WARNING, logger="spaces.marketing.claw.stimmen"):
        assert c.get("/api/pult/stimmen", headers=H).json() == {"stimmen": ["ok"]}
    meldung = " ".join(r.getMessage() for r in caplog.records if r.name == "spaces.marketing.claw.stimmen")
    assert "Anna" in meldung and "../x" in meldung


# --- Markenstimme (Reels Stufe 1, E2) ----------------------------------------------

def test_formular_nimmt_stimme(umg):
    f, _, c = umg
    f.antworten.append([{"id": AID}])
    r = c.post("/api/pult/marke/bearbeiten", headers=H,
               json={"mandant": "radhaus", "formular": {**FORM, "stimme": "eigene-a"}})
    assert r.status_code == 200 and '"stimme": "eigene-a"' in f.sql[0]
    # ohne das Feld bleibt die Stimme unberührt: kein "stimme" im Formular (sonst hieße es "entfernen")
    f.antworten.append([{"id": AID}])
    assert c.post("/api/pult/marke/bearbeiten", headers=H, json={"mandant": "radhaus", "formular": FORM}).status_code == 200
    assert '"stimme"' not in f.sql[1]
    # leer = entfernen, zu lang oder kein Text = 422
    f.antworten.append([{"id": AID}])
    assert c.post("/api/pult/marke/bearbeiten", headers=H,
                  json={"mandant": "radhaus", "formular": {**FORM, "stimme": ""}}).status_code == 200
    assert '"stimme": ""' in f.sql[2]
    for schlecht in ("x" * 41, 5):
        assert c.post("/api/pult/marke/bearbeiten", headers=H,
                      json={"mandant": "radhaus", "formular": {**FORM, "stimme": schlecht}}).status_code == 422


def test_stand_liefert_stimme_im_profil(umg):
    f, _, c = umg
    echt = {"werte": {"akzent": "#123456", "stimme": "eigene-b", "gibt-es-nicht": "x"}, "abschnitte": {"Ton": "T"}}
    f.antworten += [[{"ok": True}], _stand_kopf(profil=echt), [], [], [], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["profil"]["werte"] == {"akzent": "#123456", "stimme": "eigene-b"}


def test_arbeiter_profil_nimmt_stimme(umg):
    f, _, c = umg
    profil = {"werte": {"akzent": "#123456", "stimme": "eigene-a"}, "abschnitte": {"Ton": "T"}}
    f.antworten.append([{"ok": True}])
    r = c.post("/api/marke/arbeiter/profil", headers=HB, json={"mandant": "radhaus", "profil": profil})
    assert r.status_code == 200 and "eigene-a" in f.sql[-1]

def test_vorschau_nimmt_nur_block_vorlage(umg):
    """082: eine Collage-Vorlage namens studio hat keine bloecke - die Mustervorschau liest nur Block-Vorlagen und
    sagt sonst VORLAGE_FEHLT (422), statt an bloecke=None zu scheitern."""
    f, _, c = umg
    f.antworten += [[{"vorschlag": VORSCHLAG, "mandant": "radhaus", "name": "R", "pflichtteil": {}}],
                    [{"bloecke": None}]]
    r = c.get(f"/api/pult/marke/vorschlaege/{VID}/vorschau?mandant=radhaus", headers=H)
    assert r.status_code == 422
    assert "format = 'bloecke'" in f.sql[1]


# ─── /marke_neu: Befehle, Einrichtung, Pflichtteil, Abschluss (Task 6) ────

EINGERICHTET = {"id": "probe_gmbh", "name": "Probe GmbH", "fortgesetzt": False}


def _chat(c, nachricht, **mehr):
    return c.post("/api/pult/marke/chat", headers=H, json={"mandant": "radhaus", "nachricht": nachricht, **mehr})


def test_befehl_unbekannt_400_ohne_sql(umg):
    f, _, c = umg
    for text in ("/foo", "/new", "/neu", "  /skill gibt-es-nicht x"):
        r = _chat(c, text)
        assert r.status_code == 400, text
        assert r.json()["detail"].startswith("Unbekannter Befehl. Verfügbar: /marke_neu – ")
    assert f.sql == []


def test_befehl_skill_datei_kaputt_503(umg, monkeypatch):
    from spaces.marketing.claw import skills
    f, _, c = umg

    def kaputt(*a, **k):
        raise skills.SkillFehler("x/SKILL.md: kaputt")
    monkeypatch.setattr(skills, "aufloesen", kaputt)
    r = _chat(c, "/marke_neu Probe")
    assert r.status_code == 503 and r.json()["detail"] == "Befehle gerade nicht verfügbar – Skill-Datei fehlerhaft"
    assert f.sql == []


def test_marke_neu_ohne_namen_400(umg):
    f, _, c = umg
    for text in ("/marke_neu", "/marke_neu   ", "/marke_neu https://probe.de", "/skill marke-neu"):
        r = _chat(c, text)
        assert r.status_code == 400, text
        assert r.json()["detail"] == "Bitte so: /marke_neu Firmenname [Webseite]"
    assert f.sql == []


def test_marke_neu_mit_anhaengen_400(umg):
    f, _, c = umg
    r = _chat(c, "/marke_neu Probe GmbH", kontext={"anhaenge": [{"art": "bild", "name": "a.png"}]})
    assert r.status_code == 400 and r.json()["detail"] == "Dateien bitte erst in der Einrichtung schicken"
    assert f.sql == []


def test_marke_neu_legt_einrichtung_und_runde_an(umg):
    f, _, c = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
    r = _chat(c, "/marke_neu Probe GmbH https://probe.de", von="Anna")
    assert r.status_code == 200, r.text
    assert r.json() == {"auftrag": AID, "einrichtung": EINGERICHTET}
    assert "marketing.pult_mandant_einrichten('Probe GmbH', 'Anna')" in f.sql[0]
    assert ("marketing.pult_marke_anlegen('probe_gmbh', 'Neue Marke einrichten: Probe GmbH Webseite: "
            "https://probe.de'") in f.sql[1]
    assert '"skill": "marke-neu"' in f.sql[1]
    assert len(f.sql) == 2


def test_marke_neu_ohne_webseite_und_von(umg):
    f, _, c = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
    r = _chat(c, "/marke_neu Probe GmbH")
    assert r.status_code == 200, r.text
    assert "pult_mandant_einrichten('Probe GmbH', 'Marken-Chat')" in f.sql[0]
    assert "pult_marke_anlegen('probe_gmbh', 'Neue Marke einrichten: Probe GmbH'," in f.sql[1]


def test_skill_form_gleich(umg):
    f, _, c = umg
    for text in ("/skill marke-neu Probe GmbH", "/skill marke_neu Probe GmbH", "/skill marke neu Probe GmbH"):
        f.sql.clear()
        f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
        r = _chat(c, text)
        assert r.status_code == 200, (text, r.text)
        assert "pult_mandant_einrichten('Probe GmbH', 'Marken-Chat')" in f.sql[0], text
        assert "pult_marke_anlegen('probe_gmbh', 'Neue Marke einrichten: Probe GmbH'," in f.sql[1]


def test_marke_neu_aktive_marke_422(umg):
    f, _, c = umg
    grund = "Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten"
    f.fehler += [_db_fehler(grund)]
    r = _chat(c, "/marke_neu Radhaus")
    assert r.status_code == 422 and r.json()["detail"] == grund
    assert len(f.sql) == 1


def test_marke_neu_name_ungueltig_422(umg):
    f, _, c = umg
    f.fehler += [_db_fehler("Ungültiger Firmenname")]
    r = _chat(c, "/marke_neu a<b")
    assert r.status_code == 422 and r.json()["detail"] == "Ungültiger Firmenname"


def test_marke_neu_fortsetzen_waehrend_runde(umg):
    f, _, c = umg
    fortgesetzt = {**EINGERICHTET, "fortgesetzt": True}
    f.antworten += [[{"e": fortgesetzt}]]
    f.fehler += [None, _db_fehler("Der Assistent arbeitet gerade")]
    r = _chat(c, "/marke_neu Probe GmbH")
    assert r.status_code == 200, r.text
    assert r.json() == {"auftrag": None, "einrichtung": fortgesetzt}
    # andere Ablehnung beim Anlegen bleibt 422
    f.antworten += [[{"e": fortgesetzt}]]
    f.fehler += [None, _db_fehler("Die Nachricht ist zu lang (hoechstens 2000 Zeichen)")]
    assert _chat(c, "/marke_neu Probe GmbH").status_code == 422


def test_chat_ohne_schraegstrich_unveraendert(umg):
    f, _, c = umg
    f.antworten.append([{"id": AID}])
    r = _chat(c, "Bitte /marke_neu erklären")
    assert r.status_code == 200 and r.json() == {"auftrag": AID}
    assert "pult_marke_anlegen('radhaus', 'Bitte /marke_neu erklären'" in f.sql[0]


def test_stand_liefert_befehle_und_einrichtung(umg):
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["befehle"][0]["befehl"] == "/marke_neu" and j["befehle"][0]["beschreibung"]
    assert j["einrichtung"] is None and j["einrichtung_stand"] is None and j["pflichtteil"] == {}
    assert "einrichtung" in f.sql[1] and "pflichtteil" in f.sql[1]
    pflicht = {"impressum": "Probe GmbH, Weg 1", "abmelde_hinweis": "Abmelden: {abmeldelink}",
               "vermittlerangaben": ""}
    profil = {"werte": {"webseite": "https://probe.de"}, "abschnitte": {}}
    f.antworten += [[{"ok": True}],
                    _stand_kopf(name="Probe GmbH", einrichtung="laeuft", pflichtteil=pflicht, profil=profil,
                                einrichtung_stand={"vermittler": False},
                                gestalt={"logo": "data:image/png;base64,AAAA"}),
                    [], [], [], []]
    j = c.get("/api/pult/marke?mandant=probe_gmbh", headers=H).json()
    assert j["einrichtung"] == "laeuft" and j["pflichtteil"] == pflicht
    s = j["einrichtung_stand"]
    assert len(s["schritte"]) == 7
    assert s["schritte"][0]["erledigt"] is True and s["schritte"][1]["erledigt"] is True
    assert "logo" not in s["schritte"][3]["offen"]
    assert s["abschliessbar"] is True
    assert j["einrichtung_vermittler"] is False


@pytest.mark.parametrize("stand, erwartet", [({"vermittler": True}, True), ({"vermittler": False}, False),
                                             ({"vermittler": None}, None), ({}, None), ({"vermittler": "ja"}, None)])
def test_stand_einrichtung_vermittler(umg, stand, erwartet):
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(name="Probe GmbH", einrichtung="laeuft", pflichtteil={},
                                                 einrichtung_stand=stand), [], [], [], []]
    j = c.get("/api/pult/marke?mandant=probe_gmbh", headers=H).json()
    assert j["einrichtung_vermittler"] is erwartet
    f.antworten += [[{"ok": True}], _stand_kopf(einrichtung_stand={"vermittler": True}), [], [], [], []]
    assert c.get("/api/pult/marke?mandant=radhaus", headers=H).json()["einrichtung_vermittler"] is None


def test_stand_befehle_leer_wenn_skill_kaputt(umg, monkeypatch):
    from spaces.marketing.claw import skills
    f, _, c = umg

    def kaputt(*a, **k):
        raise skills.SkillFehler("kaputt")
    monkeypatch.setattr(skills, "befehle", kaputt)
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], []]
    r = c.get("/api/pult/marke?mandant=radhaus", headers=H)
    assert r.status_code == 200 and r.json()["befehle"] == []


def test_abschliessen_und_abbrechen(umg):
    f, _, c = umg
    f.antworten.append([{"ok": True}])
    r = c.post("/api/pult/marke/einrichtung/abschliessen", headers=H, json={"mandant": "probe_gmbh", "von": "Anna"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "marketing.pult_mandant_aktivieren('probe_gmbh', 'Anna')" in f.sql[-1]
    f.antworten.append([{"ok": True}])
    r = c.post("/api/pult/marke/einrichtung/abbrechen", headers=H, json={"mandant": "probe_gmbh", "von": "Anna"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "marketing.pult_mandant_einrichtung_abbrechen('probe_gmbh', 'Anna')" in f.sql[-1]
    f.fehler += [_db_fehler("Das Impressum fehlt noch")]
    r = c.post("/api/pult/marke/einrichtung/abschliessen", headers=H, json={"mandant": "probe_gmbh", "von": "Anna"})
    assert r.status_code == 422 and r.json()["detail"] == "Das Impressum fehlt noch"
    n = len(f.sql)
    for pfad in ("abschliessen", "abbrechen"):
        for body in ({"mandant": "probe_gmbh"}, {"von": "Anna"}, {"mandant": "x y", "von": "Anna"}):
            assert c.post(f"/api/pult/marke/einrichtung/{pfad}", headers=H, json=body).status_code == 422
    assert len(f.sql) == n


ANDERE_AKTIV = [{"aktiv": True, "andere_aktiv": True}]      # Pruefung "einzige aktive Marke?" vor dem Loeschen


def test_marke_loeschen(umg):
    """094 (Betreiber 28.10.2026): endgueltig loeschen mit woertlicher Bestaetigung; die Regeln
    (Verteiler, laufende Auftraege) setzt die DB durch, ihre Ablehnung ist 422 mit Grund."""
    f, _, c = umg
    f.antworten += [ANDERE_AKTIV, [{"ergebnis": {"inhalte": 2, "mandant": "probe_gmbh"}}]]   # erst die Pruefung
    r = c.post("/api/pult/marke/loeschen", headers=H,
               json={"mandant": "probe_gmbh", "von": "Anna", "bestaetigung": "probe_gmbh"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "marketing.pult_mandant_loeschen('probe_gmbh', 'probe_gmbh', 'Anna')" in f.sql[-1]
    f.antworten += [ANDERE_AKTIV]
    f.fehler += [None, _db_fehler("Marke versendet ueber einen Laden (Verteiler {sales}) - erst den Verteiler leeren")]
    r = c.post("/api/pult/marke/loeschen", headers=H,
               json={"mandant": "vibemind", "von": "Anna", "bestaetigung": "vibemind"})
    assert r.status_code == 422 and r.json()["detail"].startswith("Marke versendet")
    n = len(f.sql)
    for body in ({"von": "Anna"}, {"mandant": "probe_gmbh"}, {"mandant": "x y", "von": "Anna"}):
        assert c.post("/api/pult/marke/loeschen", headers=H, json=body).status_code == 422
    assert len(f.sql) == n


def test_marke_loeschen_entfernt_ihre_figur_ordner(umg, monkeypatch):
    """117 (Aufgabe 3b): vor dem Loeschen die Ablage-Figuren der Marke lesen, danach genau ihre Ordner entfernen.
    Lehnt die DB ab, bleibt jeder Ordner; ein Fehler beim Entfernen aendert die Antwort nicht."""
    f, tmp, c = umg
    figuren = tmp / "ablage" / "_figuren"
    for name in ("eule", "fuchs", "tux"):
        (figuren / name).mkdir(parents=True)
        (figuren / name / "zu.png").write_bytes(b"png")
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(tmp / "ablage"))
    body = {"mandant": "probe_gmbh", "von": "Anna", "bestaetigung": "probe_gmbh"}
    # die DB lehnt ab: gelesen, aber nichts entfernt
    f.antworten += [ANDERE_AKTIV, [{"kennung": "eule"}]]
    f.fehler += [None, None, _db_fehler("Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen")]
    assert c.post("/api/pult/marke/loeschen", headers=H, json=body).status_code == 422
    assert (figuren / "eule" / "zu.png").is_file()
    # Reihenfolge: pruefen, Figuren der Marke lesen, loeschen, dann genau deren Ordner entfernen
    f.sql.clear()
    f.antworten += [ANDERE_AKTIV, [{"kennung": "eule"}], GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=body)
    assert r.status_code == 200 and r.json() == {"ok": True, "geloescht": GELOESCHT[0]["ergebnis"]}
    assert len(f.sql) == 3
    assert "marketing.video_figuren" in f.sql[1] and "besitzer = 'probe_gmbh'" in f.sql[1]
    assert "marketing.pult_mandant_loeschen('probe_gmbh', 'probe_gmbh', 'Anna')" in f.sql[2]
    assert sorted(p.name for p in figuren.iterdir()) == ["fuchs", "tux"]
    # ein Fehler beim Entfernen: die Antwort bleibt dieselbe, der Ordner liegt noch
    from spaces.marketing.api import video_setup

    def kaputt(*args, **kwargs):
        raise OSError("gesperrt")
    monkeypatch.setattr(video_setup.shutil, "rmtree", kaputt)
    f.antworten += [ANDERE_AKTIV, [{"kennung": "fuchs"}], GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=body)
    assert r.status_code == 200 and r.json() == {"ok": True, "geloescht": GELOESCHT[0]["ergebnis"]}
    assert (figuren / "fuchs" / "zu.png").is_file()


def test_arbeiter_pflichtteil(umg):
    f, _, c = umg
    erg = {"pflichtteil": {"impressum": "Probe GmbH", "abmelde_hinweis": "", "vermittlerangaben": ""},
           "stand": {"vermittler": True}}
    f.antworten += [[{**JOB, "mandant": "probe_gmbh"}], [{"e": erg}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB,
               json={"pflichtteil": {"impressum": "Probe GmbH"}, "stand": {"vermittler": True, "uebersprungen": [3]}})
    assert r.status_code == 200, r.text
    assert r.json() == erg
    assert f"id = '{AID}'::uuid" in f.sql[0]
    assert "marketing.pult_mandant_pflichtteil_setzen('probe_gmbh', '{\"impressum\": \"Probe GmbH\"}'::jsonb" in f.sql[1]
    assert '"uebersprungen": [3]' in f.sql[1]
    # nur Stand: Pflichtteil NULL
    f.antworten += [[{**JOB, "mandant": "probe_gmbh"}], [{"e": erg}]]
    c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB, json={"stand": {"vermittler": None}})
    assert "pult_mandant_pflichtteil_setzen('probe_gmbh', NULL::jsonb, " in f.sql[-1]
    # nicht in Arbeit -> 409
    f.antworten.append([{**JOB, "status": "fertig"}])
    n = len(f.sql)
    r = c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB, json={"pflichtteil": {"impressum": "x"}})
    assert r.status_code == 409 and len(f.sql) == n + 1
    # keine Chat-Runde -> 422
    f.antworten.append([{**JOB, "art": "bearbeitung"}])
    r = c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB, json={"pflichtteil": {"impressum": "x"}})
    assert r.status_code == 422
    # DB-Ablehnung -> 422 mit Grund
    f.antworten.append([JOB])
    f.fehler += [None, _db_fehler("Der Abmeldehinweis braucht {abmeldelink}")]
    r = c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB, json={"pflichtteil": {"abmelde_hinweis": "x"}})
    assert r.status_code == 422 and r.json()["detail"] == "Der Abmeldehinweis braucht {abmeldelink}"
    # Form falsch -> 422 ohne SQL
    n = len(f.sql)
    for body in ({}, {"pflichtteil": "x"}, {"pflichtteil": {"foo": "x"}}, {"pflichtteil": {"impressum": 1}},
                 {"stand": "x"}, {"stand": {"foo": 1}}, {"stand": {"uebersprungen": [2]}},
                 {"stand": {"uebersprungen": [3, 3]}}, {"stand": {"uebersprungen": "3"}},
                 {"stand": {"uebersprungen": [True]}}, {"stand": {"vermittler": "ja"}},
                 {"pflichtteil": {}, "anderes": 1}):
        r = c.post(f"/api/marke/arbeiter/{AID}/pflichtteil", headers=HB, json=body)
        assert r.status_code == 422, body
    assert len(f.sql) == n


def test_vorschlag_direkt_farben_nur_in_einrichtung(umg):
    f, _, c = umg
    v = {"akzent": "#123456", "abschnitte": {}, "direkt": True}
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus", "einrichtung": None}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v, "antwort": "a", "direkt": True})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": False}
    assert not any("pult_marke_uebernehmen" in q for q in f.sql)
    assert "einrichtung" in f.sql[1]
    f.sql.clear()
    f.antworten += [[{"id": VID}], [{"mandant": "probe_gmbh", "einrichtung": "laeuft"}], [{"id": AID}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v, "antwort": "a", "direkt": True})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": True}
    assert f"pult_marke_uebernehmen('{VID}'::uuid, 'Agent (direkt)', 'probe_gmbh')" in f.sql[2]


def test_stand_liefert_pflichtteil_fuer_aktive_marke(umg):
    """091: Pflichtangaben auch ausserhalb der Einrichtung; die Vorschlagskarte traegt pflichtteil unveraendert."""
    f, _, c = umg
    pflicht = {"impressum": "Radhaus GmbH, Weg 1", "abmelde_hinweis": "", "vermittlerangaben": ""}
    karte = {"abschnitte": {}, "pflichtteil": {"impressum": "Radhaus GmbH, Weg 2"}, "direkt": False,
             "aenderungen": []}
    f.antworten += [[{"ok": True}], _stand_kopf(pflichtteil=pflicht, einrichtung=None), [], [],
                    [{"id": VID, "vorschlag": karte, "erstellt_am": "2026-10-24 10:00:00+00"}], []]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert j["einrichtung"] is None and j["einrichtung_stand"] is None
    assert j["pflichtteil"] == pflicht
    assert j["vorschlag"]["vorschlag"]["pflichtteil"] == {"impressum": "Radhaus GmbH, Weg 2"}


def test_stand_aktuell_ueberspringt_reine_pflichtteil_vorschlaege(umg):
    """Ein angenommener Vorschlag nur mit Pflichtangaben ist kein Profil: 'aktuell' bleibt beim letzten Profil."""
    f, _, c = umg
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], []]
    c.get("/api/pult/marke?mandant=radhaus", headers=H)
    ang = next(q for q in f.sql if "v.status = 'angenommen'" in q and "rueckgaengig_von" in q)
    assert "v.vorschlag ? 'abschnitte'" in ang


def test_stand_aktuell_ohne_pflichtteil_in_den_werten(umg):
    f, _, c = umg
    angenommen = {**VORSCHLAG, "abschnitte": {"Ton": "warm"}, "pflichtteil": {"impressum": "Radhaus GmbH"}}
    f.antworten += [[{"ok": True}], _stand_kopf(), [], [], [], [{"vorschlag": angenommen}]]
    j = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert "pflichtteil" not in j["aktuell"]["werte"] and j["aktuell"]["werte"]["akzent"] == VORSCHLAG["akzent"]


def test_vorschlag_mit_pflichtteil_ausserhalb_einrichtung_nie_direkt(umg):
    f, _, c = umg
    v = {**VORSCHLAG, "abschnitte": {"Ton": "warm"}, "mustertext": None, "direkt": True,
         "aenderungen": [{"feld": "Ton", "vorher": "", "nachher": "warm"}],
         "pflichtteil": {"impressum": "Radhaus GmbH, Weg 1"}}
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus", "einrichtung": None}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v, "antwort": "a", "direkt": True})
    assert r.status_code == 200 and r.json() == {"vorschlag": VID, "direkt": False}
    assert not any("pult_marke_uebernehmen" in q for q in f.sql)
    # nur pflichtteil (leere Aenderungsliste) ebenso nie direkt
    v2 = {"pflichtteil": {"impressum": "x"}, "direkt": True, "aenderungen": []}
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus", "einrichtung": None}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v2, "antwort": "a", "direkt": True})
    assert r.json() == {"vorschlag": VID, "direkt": False}
    assert not any("pult_marke_uebernehmen" in q for q in f.sql)


def test_vorschlag_direkt_text_mit_unveraenderten_werten(umg):
    """Nur Text laut Aenderungsliste (unveraenderte Werte im Vorschlag) gilt weiter auch ausserhalb der Einrichtung."""
    f, _, c = umg
    v = {**VORSCHLAG, "abschnitte": {"Ton": "warm"}, "mustertext": None, "direkt": True,
         "aenderungen": [{"feld": "Ton", "vorher": "", "nachher": "warm"}]}
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus", "einrichtung": None}], [{"id": AID}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v, "antwort": "a", "direkt": True})
    assert r.json() == {"vorschlag": VID, "direkt": True}
    # Farbe laut Liste geaendert -> ausserhalb der Einrichtung nicht direkt
    v2 = {**v, "aenderungen": [{"feld": "akzent", "vorher": "#000000", "nachher": "#b45309"}]}
    f.antworten += [[{"id": VID}], [{"mandant": "radhaus", "einrichtung": None}]]
    r = c.post(f"/api/marke/arbeiter/{AID}/vorschlag", headers=HB, json={"vorschlag": v2, "antwort": "a", "direkt": True})
    assert r.json() == {"vorschlag": VID, "direkt": False}


# ─── Pult: alle Marken, Vorschau fuers Loeschen (08.12.) ────────────────


def test_marken_uebersicht_liefert_stand_je_marke(umg):
    from spaces.marketing.api import marke as api_marke
    f, _, c = umg
    ton = markenprofil.ABSCHNITT_REIHENFOLGE[0]
    profil = {"werte": {"akzent": "#b45309", "fremd": "x", "grund": 7}, "abschnitte": {ton: "warm", "Fremd": "y"}}
    # seit 09.12. die Gestalt des Spiegels statt einer eigenen Logo-Spalte (dieselbe Quelle wie marke_stand)
    f.antworten.append([
        {"id": "alpha_gmbh", "name": "Alpha GmbH", "aktiv": True, "einrichtung": None, "einrichtung_stand": None,
         "pflichtteil": {"impressum": "Alpha GmbH, Musterweg 1"}, "profil": profil,
         "gestalt": {"logo": LOGO_URL}, "angenommen": None},
        {"id": "beispiel_werkstatt", "name": "Beispiel Werkstatt", "aktiv": False, "einrichtung": "laeuft",
         "einrichtung_stand": {"vermittler": False}, "pflichtteil": {}, "profil": None,
         "gestalt": {"logo": ""}, "angenommen": None},
        {"id": "gamma_laden", "name": "Gamma Laden", "aktiv": False, "einrichtung": "abgebrochen",
         "einrichtung_stand": {"vermittler": False}, "pflichtteil": None, "profil": None, "gestalt": None},
    ])
    r = c.get("/api/pult/marken", headers=H)
    assert r.status_code == 200, r.text
    marken = r.json()["marken"]
    assert [m["id"] for m in marken] == ["alpha_gmbh", "beispiel_werkstatt", "gamma_laden"]   # Reihenfolge der DB
    assert [m["name"] for m in marken] == ["Alpha GmbH", "Beispiel Werkstatt", "Gamma Laden"]
    assert [m["aktiv"] for m in marken] == [True, False, False]
    assert [m["hat_logo"] for m in marken] == [True, False, False]
    assert [m["einrichtung"] for m in marken] == [None, "laeuft", "abgebrochen"]
    assert marken[0]["profil"] == {"werte": {"akzent": "#b45309"}, "abschnitte": {ton: "warm"}}
    assert marken[1]["profil"] is None and marken[2]["profil"] is None
    assert [m["pflichtteil"] for m in marken] == [{"impressum": "Alpha GmbH, Musterweg 1"}, {}, {}]
    assert marken[0]["einrichtung_stand"] is None and marken[2]["einrichtung_stand"] is None
    stand = marken[1]["einrichtung_stand"]
    assert stand["abschliessbar"] is False and "impressum" in stand["schritte"][1]["offen"]
    assert "logo" in stand["schritte"][3]["offen"]                          # hat_logo False reicht bis in den Stand
    assert len(f.sql) == 1                                                  # eine Abfrage fuer alle
    sql = f.sql[0]
    assert "FROM marketing.mandanten m LEFT JOIN marketing.marken_spiegel s ON s.mandant = m.id" in sql
    # Gestalt und Rueckfall-Profil aus denselben Abfrage-Teilen wie marke_stand (09.12.)
    assert ("(SELECT l.gestalt FROM marketing.layout_vorlagen l WHERE l.mandant = m.id AND l.standard "
            "AND l.inhaltsart = 'newsletter' AND l.art = 'layout') AS gestalt") in sql
    assert f"({api_marke._angenommen_sql('m.id')}) AS angenommen" in sql and "AS hat_logo" not in sql
    assert "data:image" not in r.text                                       # nie Bilddaten in der Liste
    assert marken[0]["gestalt"] == {} and marken[2]["gestalt"] == {} and marken[2]["aktuell"] is None
    assert "IS NOT NULL" not in sql
    assert "ORDER BY m.aktiv DESC, m.name" in sql
    assert "_marke_aufraeumen" not in sql


def test_marken_uebersicht_zaehlt_aus_denselben_quellen_wie_marke_stand(umg):
    """09.12.: Farben und Schriften des Spiegels ohne Bilddaten, Logo nach der Regel der Markenseite (gueltiges Bild,
    auch nur das dunkle), Rueckfall-Profil aus dem angenommenen Vorschlag ohne Logo-Felder."""
    from spaces.marketing.api import marke as api_marke
    f, _, c = umg
    gestalt = {"akzent": "#c2185b", "flaeche": "#fce4ec", "schriften": {"anzeige": "playfair", "text": 7, "x": "y"},
               "logo": "javascript:alert(1)", "logo_dunkel": LOGO_URL, "grund": "#ffffff"}
    angenommen = {"abschnitte": {"Ton": "warm", "Fremd": "y"}, "akzent": "#123456", "logo": LOGO_URL,
                  "mustertext": "m", "pflichtteil": {"impressum": "x"}}
    f.antworten.append([
        {"id": "alpha_gmbh", "name": "Alpha GmbH", "aktiv": True, "profil": None, "gestalt": gestalt,
         "angenommen": angenommen},
        {"id": "beta", "name": "Beta", "aktiv": True, "profil": None, "gestalt": {"logo": "data:image/gif;base64,R0"},
         "angenommen": {"vermittler": True}},                               # ohne Abschnitte: kein ganzes Profil
    ])
    marken = c.get("/api/pult/marken", headers=H).json()["marken"]
    alpha, beta = marken
    assert alpha["gestalt"] == {"akzent": "#c2185b", "flaeche": "#fce4ec", "schriften": {"anzeige": "playfair"}}
    assert alpha["hat_logo"] is True and beta["hat_logo"] is False
    assert alpha["aktuell"] == {"werte": {"akzent": "#123456"}, "abschnitte": {"Ton": "warm"}}
    assert beta["aktuell"] == {"werte": {}, "abschnitte": {}}
    # dieselben Regeln wie marke_stand und die Markenseite
    assert api_marke.spiegel_hat_logo(gestalt) is True and api_marke.spiegel_hat_logo({"logo": ""}) is False
    assert api_marke.logo_gueltig(LOGO_URL) and not api_marke.logo_gueltig("data:image/png;base64," + "A" * 210_001)
    f.antworten += [[{"ok": True}], [{**KOPF[0], "gestalt": gestalt}], [], [], [], []]
    stand = c.get("/api/pult/marke?mandant=radhaus", headers=H).json()
    assert stand["spiegel"]["gestalt"] == api_marke.spiegel_gestalt(gestalt)
    assert api_marke.GESTALT_SQL in f.sql[2]                    # Kopf-Abfrage von marke_stand (nach dem Aufraeumen)
    assert f.sql[6] == api_marke._angenommen_sql(f.sql[6].split("v.mandant = ", 1)[1].split(" ", 1)[0])


def test_marken_uebersicht_braucht_schluessel(umg):
    f, _, c = umg
    for pfad in ("/api/pult/marken", "/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh"):
        assert c.get(pfad).status_code == 401
        assert c.get(pfad, headers={"X-Pult-Key": "falsch"}).status_code == 401
    assert f.sql == []


AUFGERAEUMT = [{"ok": True}]          # Antwort auf marketing._marke_aufraeumen (erste Abfrage der Vorschau)
VORSCHAU_ZEILE = {"name": "Alpha GmbH", "aktiv": True, "inhalte": 0, "plan": 0, "kampagnen": 0, "reels": 0,
                  "folgen": 0, "lange_videos": 0, "vorlagen": 0, "unterlagen": 0, "auftraege_offen": 0,
                  "verteiler": False, "laeuft": False}


def test_loeschen_vorschau_zaehlt(umg):
    f, _, c = umg
    f.antworten += [AUFGERAEUMT, [{"name": "Alpha GmbH", "aktiv": "t", "inhalte": "3", "plan": 2, "kampagnen": "1",
                                   "reels": 0, "folgen": "4", "lange_videos": "5", "vorlagen": "6",
                                   "unterlagen": "8", "auftraege_offen": "7", "verteiler": "f", "laeuft": True}]]
    r = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j == {"mandant": "alpha_gmbh", "name": "Alpha GmbH", "aktiv": True,
                 "zahlen": {"inhalte": 3, "plan": 2, "kampagnen": 1, "reels": 0, "folgen": 4, "lange_videos": 5,
                            "vorlagen": 6, "unterlagen": 8, "auftraege_offen": 7},
                 "verteiler": False, "laeuft": True}
    assert all(type(v) is int for v in j["zahlen"].values())
    assert type(j["aktiv"]) is bool and type(j["verteiler"]) is bool and type(j["laeuft"]) is bool
    sql = f.sql[1]
    assert len(f.sql) == 2 and "WHERE m.id = 'alpha_gmbh'" in sql
    for tabelle in ("inhalte", "kampagnen_plan", "kampagnen", "video_auftraege", "ton_auftraege", "video_werke",
                    "newsletter_vorlagen", "layout_vorlagen", "marken_unterlagen"):
        assert f"FROM marketing.{tabelle} " in sql, tabelle
    assert ("(SELECT count(*) FROM auftrag.auftraege WHERE mandant = 'alpha_gmbh' AND an = 'marketing'"
            in re.sub(r"\s+", " ", sql))
    # umgekehrt: verteiler, laeuft und aktiv als Text wahr; "0" als Text ist 0
    f.antworten += [AUFGERAEUMT, [{**VORSCHAU_ZEILE, "aktiv": False, "plan": "0", "verteiler": "t", "laeuft": "f"}]]
    j = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H).json()
    assert j["aktiv"] is False and j["verteiler"] is True and j["laeuft"] is False
    assert j["zahlen"]["plan"] == 0 and j["zahlen"]["auftraege_offen"] == 0


@pytest.mark.parametrize("wert", [None, "", "x", "-1", -1, "3.5", 3.5, True, "１"])
def test_loeschen_vorschau_unlesbarer_zaehler_503(umg, wert):
    """Fail closed: eine Bestaetigungsseite zeigt nie still eine 0, wenn die DB keine lesbare Zahl liefert."""
    f, _, c = umg
    f.antworten += [AUFGERAEUMT, [{**VORSCHAU_ZEILE, "reels": wert}]]
    r = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H)
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"


@pytest.mark.parametrize("feld", ["auftraege_offen", "unterlagen"])
def test_loeschen_vorschau_fehlender_zaehler_503(umg, feld):
    f, _, c = umg
    zeile = {k: v for k, v in VORSCHAU_ZEILE.items() if k != feld}
    f.antworten += [AUFGERAEUMT, [zeile]]
    r = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H)
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"


@pytest.mark.parametrize("wert", [None, "x", -1, True])
def test_loeschen_vorschau_unterlagen_streng_wie_die_nachbarn(umg, wert):
    f, _, c = umg
    f.antworten += [AUFGERAEUMT, [{**VORSCHAU_ZEILE, "unterlagen": wert}]]
    r = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H)
    assert r.status_code == 503 and "zahlen" not in r.json()


def test_loeschen_vorschau_zaehlt_die_unterlagen_die_die_loesch_funktion_loescht(umg):
    """Die Vorschau zaehlt unter "unterlagen" genau die Zeilen, die die neueste pult_mandant_loeschen loescht und unter
    demselben Schluessel zaehlt (108): gleiche Tabelle, gleiche Bedingung."""
    f, _, c = umg
    datei, rumpf = hoechste_loesch_migration()
    sauber = _flach(_ohne_kommentare(rumpf))
    assert ("DELETE FROM marketing.marken_unterlagen WHERE mandant = p_mandant; GET DIAGNOSTICS k = ROW_COUNT; "
            "n := n || jsonb_build_object('unterlagen', k);") in sauber, datei
    f.antworten += [AUFGERAEUMT, [{**VORSCHAU_ZEILE, "unterlagen": 2}]]
    r = c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H)
    assert r.status_code == 200 and r.json()["zahlen"]["unterlagen"] == 2
    assert ("(SELECT count(*) FROM marketing.marken_unterlagen WHERE mandant = 'alpha_gmbh') AS unterlagen"
            in _flach(f.sql[1]))


def test_marken_uebersicht_db_weg_503(umg):
    f, _, c = umg
    f.fehler += [RuntimeError("db weg")]
    r = c.get("/api/pult/marken", headers=H)
    assert r.status_code == 503 and "marken" not in r.json()


def _flach(text):
    return re.sub(r"\s+", " ", text).strip()


def _ohne_kommentare(sql):
    """Nur Kommentare durch Leerzeichen ersetzen. _UNSICHTBAR des Waechters erkennt Zeichenketten zuerst ('--' in
    einer Zeichenkette ist kein Kommentar); die Zeichenketten selbst bleiben stehen, denn die Staende und
    'marketing' sind Zeichenketten und gehoeren zum Vergleich (darum nicht _ausblenden)."""
    return _UNSICHTBAR.sub(lambda t: re.sub(r"[^\n]", " ", t.group(0)) if t.group(0).startswith(("--", "/*"))
                           else t.group(0), sql)


def _sperren_der_loesch_funktion(rumpf, mandant):
    """(laeuft, verteiler, schliessen) aus dem Rumpf von pult_mandant_loeschen, flach, p_mandant -> Kennung."""
    sauber = _ohne_kommentare(rumpf).replace("p_mandant", mandant)
    laeuft = re.search(r"IF (EXISTS .*?) THEN\s+RAISE EXCEPTION 'Ein Auftrag dieser Marke", sauber, re.S)
    verteiler = re.search(r"IF (coalesce\(cardinality\(m\.verteiler\), 0\) > 0) THEN", sauber)
    schliessen = re.search(r"UPDATE auftrag\.auftraege\s+SET stand = 'fehler'.*?WHERE (mandant = \S+ .*?\));",
                           sauber, re.S)
    assert laeuft and verteiler and schliessen, "Sperre, Verteiler-Regel oder Schliessen nicht gefunden"
    return _flach(laeuft.group(1)), _flach(verteiler.group(1)), _flach(schliessen.group(1))


def test_loeschen_vorschau_gleiche_sperren_wie_die_loesch_funktion(umg):
    """verteiler und laeuft pruefen dieselben Tabellen mit denselben Bedingungen wie die neueste Definition von
    pult_mandant_loeschen (hoechste Migration, die sie definiert): die Vorschau sagt nie "geht", wo die DB dann
    ablehnt. auftraege_offen zaehlt genau die Zeilen, die das UPDATE dort schliesst (gleiche Bedingung, gleiche
    Staende)."""
    f, _, c = umg
    datei, rumpf = hoechste_loesch_migration()
    laeuft, verteiler, schliessen = _sperren_der_loesch_funktion(rumpf, "'alpha_gmbh'")
    assert "stand IN (" in schliessen, datei                                # die Staendeliste ist mit im Vergleich
    # ein Kommentar mitten in Sperre oder UPDATE einer spaeteren Migration stoert den Vergleich nicht
    mit_kommentar = (rumpf.replace("\n     OR EXISTS", "\n     -- Hinweis; mit 'Text' und ) THEN\n     OR EXISTS", 1)
                     .replace("AND an = 'marketing'\n", "AND an = 'marketing' /* offen; ) */\n"))
    assert mit_kommentar != rumpf
    assert _sperren_der_loesch_funktion(mit_kommentar, "'alpha_gmbh'") == (laeuft, verteiler, schliessen)
    f.antworten += [AUFGERAEUMT, [VORSCHAU_ZEILE]]
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H).status_code == 200
    sql = _flach(f.sql[1])
    assert laeuft + ") AS laeuft" in sql, datei
    assert verteiler + " AS verteiler" in sql, datei
    assert "(SELECT count(*) FROM auftrag.auftraege WHERE " + schliessen + ") AS auftraege_offen" in sql, datei


def test_loeschen_vorschau_unbekannt_404(umg):
    """_marke_aufraeumen (066) ist fuer eine unbekannte Kennung harmlos (aendert keine Zeile, wirft nicht): wie in
    marke_stand erst aufraeumen, dann lesen; keine Zeile -> 404."""
    f, _, c = umg
    f.antworten += [AUFGERAEUMT, []]
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=gibtsnicht", headers=H).status_code == 404
    assert "_marke_aufraeumen('gibtsnicht')" in f.sql[0] and len(f.sql) == 2
    n = len(f.sql)
    assert c.get("/api/pult/marke/loeschen/vorschau", headers=H).status_code == 422
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=x y", headers=H).status_code == 422
    assert len(f.sql) == n
    f.fehler += [RuntimeError("db weg")]                                    # schon das Aufraeumen scheitert
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H).status_code == 503
    f.antworten += [AUFGERAEUMT]
    f.fehler += [None, RuntimeError("db weg")]                              # erst das Lesen scheitert
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H).status_code == 503


def test_loeschen_vorschau_raeumt_nur_auf(umg):
    """Die Vorschau raeumt wie marke_stand zuerst verwaiste Marken-Auftraege auf (sonst stuende ein haengender
    in_arbeit-Auftrag als "laeuft gerade" auf der Loeschseite) - das ist ihr einziger Schreibvorgang. Die Liste aller
    Marken schreibt gar nicht."""
    f, _, c = umg
    f.antworten += [AUFGERAEUMT, [VORSCHAU_ZEILE]]
    assert c.get("/api/pult/marke/loeschen/vorschau?mandant=alpha_gmbh", headers=H).status_code == 200
    assert len(f.sql) == 2
    assert f.sql[0] == "SELECT marketing._marke_aufraeumen('alpha_gmbh') IS NULL AS ok"   # zuerst, nur diese Marke
    assert "_marke_aufraeumen" not in f.sql[1]
    f.antworten.append([{"id": "alpha_gmbh", "name": "Alpha GmbH", "aktiv": True}])
    assert c.get("/api/pult/marken", headers=H).status_code == 200
    assert len(f.sql) == 3 and "_marke_aufraeumen" not in f.sql[2]
    for sql in f.sql:
        assert "DELETE" not in sql.upper() and "UPDATE" not in sql.upper()
        assert "pult_mandant_loeschen" not in sql


# ─── Loeschen: die einzige aktive Marke bleibt (Task 6, Fix-Runde 1) ─────
# Ohne aktive Marke zeigt die Marketing-Oberflaeche nur "keine Firma" und kein Formular geht mehr. Die Regel steht
# deshalb in der Pult-Route selbst, nicht nur auf der Bestaetigungsseite.

EINZIGE = "Die einzige aktive Marke lässt sich nicht löschen; lege zuerst eine andere an und schließe ihre " \
          "Einrichtung ab"
LOESCH_BODY = {"mandant": "probe_gmbh", "von": "Anna", "bestaetigung": "probe_gmbh"}
GELOESCHT = [{"ergebnis": {"inhalte": 0, "mandant": "probe_gmbh"}}]


def _keine_loeschung(f):
    assert not any("pult_mandant_loeschen" in sql for sql in f.sql), f.sql


@pytest.mark.parametrize("zeile", [{"aktiv": True, "andere_aktiv": False}, {"aktiv": "t", "andere_aktiv": "f"}])
def test_marke_loeschen_einzige_aktive_422(umg, zeile):
    f, _, c = umg
    f.antworten += [[zeile], GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=LOESCH_BODY)
    assert r.status_code == 422 and r.json()["detail"] == EINZIGE
    _keine_loeschung(f)
    # eine Abfrage, nur lesend: diese Marke aktiv? eine andere aktiv?
    assert len(f.sql) == 1
    sql = _flach(f.sql[0])
    assert "id = 'probe_gmbh'" in sql and "id <> 'probe_gmbh'" in sql and "marketing.mandanten" in sql
    assert "DELETE" not in sql.upper() and "UPDATE" not in sql.upper()


@pytest.mark.parametrize("zeile", [
    {"aktiv": True, "andere_aktiv": True},          # aktiv, eine andere bleibt aktiv
    {"aktiv": "f", "andere_aktiv": "t"},            # nicht aktiv (Einrichtung, abgebrochen, ruht) neben einer aktiven
    {"aktiv": False, "andere_aktiv": False},        # nicht aktiv und gar keine aktive: aendert nichts an der Lage
])
def test_marke_loeschen_erlaubt(umg, zeile):
    f, _, c = umg
    f.antworten += [[zeile], GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=LOESCH_BODY)
    assert r.status_code == 200 and r.json()["ok"] is True
    assert len(f.sql) == 2 and "marketing.pult_mandant_loeschen('probe_gmbh', 'probe_gmbh', 'Anna')" in f.sql[1]


def test_marke_loeschen_unbekannte_marke_entscheidet_die_db(umg):
    """Unbekannt ist nicht aktiv: die Pruefung haelt nicht auf, die DB-Funktion antwortet wie bisher."""
    f, _, c = umg
    f.antworten += [[{"aktiv": False, "andere_aktiv": True}]]
    f.fehler += [None, _db_fehler("Unbekannter Mandant")]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=LOESCH_BODY)
    assert r.status_code == 422 and r.json()["detail"] == "Unbekannter Mandant"


@pytest.mark.parametrize("fall", ["db_weg", "keine_zeile", "aktiv_unlesbar", "andere_unlesbar"])
def test_marke_loeschen_pruefung_scheitert_503(umg, fall):
    """Fail closed: scheitert die Pruefung oder ist sie unlesbar, wird nie geloescht."""
    f, _, c = umg
    if fall == "db_weg":
        f.fehler += [RuntimeError("db weg")]
    elif fall == "keine_zeile":
        f.antworten += [[]]
    else:
        f.antworten += [[{"aktiv": None if fall == "aktiv_unlesbar" else True,
                          "andere_aktiv": "vielleicht" if fall == "andere_unlesbar" else True}]]
    f.antworten += [GELOESCHT]
    r = c.post("/api/pult/marke/loeschen", headers=H, json=LOESCH_BODY)
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"
    _keine_loeschung(f)

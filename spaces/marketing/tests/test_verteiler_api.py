"""Verteiler-API (Kanaele beliefern, Stufe A) ohne echte DB - FalscheDB wie test_auftrag_api."""
import json

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import medien_mandant, server, verteiler
from spaces.marketing.claw import kanaele
from spaces.marketing.sync import _db
from spaces.marketing.tests.test_bilder_api import FalschePsql
from spaces.marketing.tests.test_pult_api import FalscheDB

BK, AK = "bild-k", "api-k"
B = {"X-Bild-Key": BK}
PID = "0123abcd-6666-6666-6666-666666666666"
MARKEN = {"marke-a": {"kanaele": ["bluesky_post", "mastodon_post"], "link": "https://example.invalid/a"}}
STUECK = {"art": "textbeitrag", "kennung": PID, "marke": "marke-a", "titel": "Titel", "kampagne": "Herbst",
          "texte": {"titel": "Titel", "text_lang": "Lang.", "text_kurz": "Kurz."}, "medium": None,
          "zeigt_person": False}
REEL_STUECK = {**STUECK, "art": "reel", "medium": {"name": "vid-0123abcd-reel.mp4", "art": "video",
                                                   "bytes": 1000, "dauer_s": 30.0, "hochkant": True}}
RUMPF = {"art": "textbeitrag", "kennung": PID, "kanal": "bluesky_post", "nachricht": "Kurz.", "betreff": "Titel"}
OK = {"ok": True, "id": "0123abcd-7777-7777-7777-777777777777", "wiederholung": False, "grund": "liegt bereit"}


@pytest.fixture
def db(monkeypatch, tmp_path):
    f = FalscheDB()
    f.psql = FalschePsql(f)
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", f.psql)
    monkeypatch.setenv("MARKETING_BILD_KEY", BK)
    monkeypatch.setenv("MARKETING_BILD_ORDNER", str(tmp_path))
    monkeypatch.setattr(server, "API_KEY", AK)
    monkeypatch.setattr(medien_mandant, "sicht", lambda m: {"name": m, "eigene": set(), "gemeinsam": set(),
                                                            "fremde": set()})
    monkeypatch.setenv("MARKETING_VERTEILER", "an")
    monkeypatch.setenv("MARKETING_KALENDER", "an")
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    monkeypatch.setenv("MARKETING_VERTEILER_AB", "2026-12-24T00:00:00+01:00")
    monkeypatch.delenv("MARKETING_VERTEILER_TAG_JE_MARKE", raising=False)
    return f


@pytest.fixture
def c():
    return TestClient(server.app)


@pytest.fixture
def leser(monkeypatch):
    """Test-Leser fuer textbeitrag und reel: liefert das Stueck nur fuer PID."""
    def baue(stueck):
        return lambda kennung: dict(stueck) if kennung == PID else None
    monkeypatch.setitem(verteiler.LESER, "textbeitrag", baue(STUECK))
    monkeypatch.setitem(verteiler.LESER, "reel", baue(REEL_STUECK))


def abgeben(c, **kw):
    return c.post("/api/verteiler/arbeiter/abgeben", json={**RUMPF, **kw}, headers=B)


ROUTEN = [("post", "/api/verteiler/arbeiter/abgeben", RUMPF)]


@pytest.mark.parametrize("methode, pfad, rumpf", ROUTEN)
def test_ohne_bild_key_401(db, c, methode, pfad, rumpf):
    kw = {"json": rumpf} if rumpf is not None else {}
    assert getattr(c, methode)(pfad, **kw).status_code == 401
    assert getattr(c, methode)(pfad, headers={"X-Bild-Key": "falsch"}, **kw).status_code == 401
    assert db.sql == []


def test_ohne_x_api_key_erreichbar(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER", "aus")
    r = abgeben(c)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "aus"}


def test_andere_routen_brauchen_weiter_x_api_key(db, c):
    assert c.get("/api/versandauftraege").status_code == 401


@pytest.mark.parametrize("wert", [None, "aus", "AN ", "ja", "an an", ""])
def test_schalter_aus_abgeben_lehnt_ab_ohne_sql(db, c, leser, monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv("MARKETING_VERTEILER", raising=False)
    else:
        monkeypatch.setenv("MARKETING_VERTEILER", wert)
    r = abgeben(c)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "aus"}
    assert db.sql == []


@pytest.mark.parametrize("wert", ["an", " an ", "an\r"])
def test_schalter_an_nur_mit_an(monkeypatch, wert):
    monkeypatch.setenv("MARKETING_VERTEILER", wert)
    monkeypatch.setenv("MARKETING_KALENDER", wert)
    assert verteiler.verteiler_an() and verteiler.kalender_an()


def test_abgeben_unbekanntes_stueck_404(db, c, leser):
    r = abgeben(c, kennung="0123abcd-6666-6666-6666-000000000000")
    assert r.status_code == 404 and db.sql == []


@pytest.mark.parametrize("feld, wert", [("art", "werkbank"), ("art", None), ("kanal", "fax"), ("kanal", 5)])
def test_abgeben_unbekannte_art_oder_kanal(db, c, leser, feld, wert):
    r = abgeben(c, **{feld: wert})
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "unbekannt"} and db.sql == []


def test_abgeben_kanal_ausserhalb_der_marke_abgelehnt(db, c, leser):
    r = abgeben(c, kanal="discord_post")
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "kanal_nicht_erlaubt"}
    assert not any("versandauftrag_anlegen" in s for s in db.sql)


def test_abgeben_marke_ohne_einstellung_abgelehnt(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps({"marke-b": {"kanaele": ["bluesky_post"]}}))
    assert abgeben(c).json() == {"ok": False, "grund": "kanal_nicht_erlaubt"} and db.sql == []


def test_abgeben_kanal_nicht_fuer_art_abgelehnt(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke-a": {"kanaele": ["bluesky_post", "devto_post", "youtube_post"]}}))
    monkeypatch.setitem(verteiler.LESER, "bildbeitrag", lambda k: {
        **STUECK, "art": "bildbeitrag", "medium": {"name": "bild.png", "art": "bild", "bytes": 1000}})
    r = abgeben(c, art="bildbeitrag", kanal="devto_post")
    assert r.json() == {"ok": False, "grund": "kanal_nicht_erlaubt"} and db.sql == []
    r = abgeben(c, art="reel", kanal="bluesky_post")       # Bluesky nimmt kein Video
    assert r.json() == {"ok": False, "grund": "kanal_nicht_erlaubt"} and db.sql == []


def test_abgeben_ignoriert_marke_im_rumpf(db, c, leser):
    db.antworten = [[{"r": OK}]]
    r = abgeben(c, marke="marke-b", medien_datei="boese.mp4", quelle="x")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert len(db.sql) == 1
    assert f"verteiler:marke-a:textbeitrag:{PID}" in db.sql[0]
    assert "marke-b" not in db.sql[0] and "boese" not in db.sql[0]


def test_abgeben_zu_lang_422(db, c, leser):
    r = abgeben(c, nachricht="x" * 301)
    assert r.status_code == 422 and db.sql == []
    assert abgeben(c, nachricht="   ").status_code == 422
    assert abgeben(c, betreff="").status_code == 422
    assert abgeben(c, betreff="b" * 301).status_code == 422
    assert db.sql == []


def test_abgeben_ein_sql_mit_quelle_kanal_und_datei(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps({"marke-a": {"kanaele": ["mastodon_post"]}}))
    db.antworten = [[{"r": OK}]]
    r = c.post("/api/verteiler/arbeiter/abgeben", json={**RUMPF, "art": "reel", "kanal": "mastodon_post"},
               headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True, "id": OK["id"], "wiederholung": False}
    assert len(db.sql) == 1
    sql = db.sql[0]
    for teil in ("quelle", "kanal", "medien_datei", "created_at", "Europe/Berlin", "versandauftrag_anlegen",
                 f"'verteiler:marke-a:reel:{PID}'", "'vid-0123abcd-reel.mp4'", "'mastodon_post'", "'Herbst'"):
        assert teil in sql, teil
    assert sql.startswith("SELECT CASE WHEN")


def test_abgeben_zweimal_legt_einmal_an(db, c, leser):
    db.antworten = [[{"r": OK}], [{"r": {"ok": False, "grund": "schon_da"}}]]
    assert abgeben(c).json()["ok"] is True
    zweite = abgeben(c)
    assert zweite.status_code == 200 and zweite.json() == {"ok": False, "grund": "schon_da"}
    assert db.sql[0] == db.sql[1]
    assert "schon_da" in db.sql[0]


def test_abgeben_nach_teilen_von_hand_legt_nichts_an(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps({"marke-a": {"kanaele": ["mastodon_post"]}}))
    db.antworten = [[{"r": {"ok": False, "grund": "schon_da"}}]]
    r = abgeben(c, art="reel", kanal="mastodon_post")
    assert r.json() == {"ok": False, "grund": "schon_da"}
    sql = db.sql[0]
    doppel = sql[:sql.index("THEN")]
    assert "medien_datei = 'vid-0123abcd-reel.mp4'" in doppel
    # die Datei-Pruefung steht fuer sich (OR), nicht unter der Bedingung auf quelle
    assert "OR medien_datei = 'vid-0123abcd-reel.mp4'" in doppel


def test_abgeben_textbeitrag_ohne_datei_prueft_nur_quelle(db, c, leser):
    db.antworten = [[{"r": OK}]]
    abgeben(c)
    doppel = db.sql[0][:db.sql[0].index("THEN")]
    assert "medien_datei" not in doppel and f"quelle = 'verteiler:marke-a:textbeitrag:{PID}'" in doppel


def test_abgeben_tagesgrenze_zaehlt_verschiedene_quellen_der_marke(db, c, leser):
    db.antworten = [[{"r": {"ok": False, "grund": "tagesgrenze"}}]]
    r = abgeben(c)
    assert r.json() == {"ok": False, "grund": "tagesgrenze"}
    sql = db.sql[0]
    assert "count(DISTINCT quelle)" in sql and "'verteiler:marke-a:'" in sql and ">= 3" in sql
    # dieselbe quelle (ein weiterer Kanal desselben Stuecks) zaehlt nicht als neues Stueck
    grenze = sql[sql.index("THEN"):sql.index("tagesgrenze")]
    assert f"NOT EXISTS (SELECT 1 FROM marketing.versandauftraege WHERE quelle = 'verteiler:marke-a:textbeitrag:{PID}')" in grenze


def test_abgeben_tagesgrenze_aus_der_einstellung(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "7")
    db.antworten = [[{"r": OK}]]
    abgeben(c)
    assert ">= 7" in db.sql[0]


def test_abgeben_tagesgrenze_null_lehnt_alles_ab(db, c, leser, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "0")
    assert abgeben(c).json() == {"ok": False, "grund": "tagesgrenze"}
    assert db.sql == []


def test_abgeben_reicht_grund_der_db_funktion_durch(db, c, leser):
    db.antworten = [[{"r": json.dumps({"ok": False, "grund": "Die Nachricht ist leer."})}]]
    assert abgeben(c).json() == {"ok": False, "grund": "Die Nachricht ist leer."}


def test_abgeben_wiederholung_der_db_funktion(db, c, leser):
    db.antworten = [[{"r": {**OK, "wiederholung": True}}]]
    assert abgeben(c).json() == {"ok": True, "id": OK["id"], "wiederholung": True}


def test_quelle_form():
    assert verteiler.quelle("marke-a", "reel", PID) == f"verteiler:marke-a:reel:{PID}"
    assert verteiler.QUELLE == "verteiler"


@pytest.mark.parametrize("roh, erwartet", [(None, 3), ("", 3), ("5", 5), ("0", 0), ("20", 20), ("21", 3),
                                           ("-1", 3), ("drei", 3), (" 4 ", 4)])
def test_tag_je_marke(monkeypatch, roh, erwartet):
    if roh is None:
        monkeypatch.delenv("MARKETING_VERTEILER_TAG_JE_MARKE", raising=False)
    else:
        monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", roh)
    assert verteiler.tag_je_marke() == erwartet


@pytest.mark.parametrize("roh, erwartet", [
    (None, None), ("", None), ("gestern", None), ("2026-12-24T00:00:00", None),
    ("2026-12-24T00:00:00+01:00", "2026-12-24T00:00:00+01:00"), ("2026-12-24T00:00:00Z", "2026-12-24T00:00:00+00:00")])
def test_stichtag(monkeypatch, roh, erwartet):
    if roh is None:
        monkeypatch.delenv("MARKETING_VERTEILER_AB", raising=False)
    else:
        monkeypatch.setenv("MARKETING_VERTEILER_AB", roh)
    assert verteiler.stichtag() == erwartet


# ---------------------------------------------------------------- Task 3: Textbeitrag aus dem Kalender

PLAN_ZEILE = {"id": PID, "mandant": "marke-a", "datum": "2026-12-25", "art": "post", "titel": "Neues Angebot",
              "notiz": "Kurz vorstellen, was neu ist.", "inhalt": None, "kampagne": "Winter",
              "kernbotschaft": "Einfach anfangen."}


@pytest.fixture
def nur_text(monkeypatch):
    monkeypatch.setattr(verteiler, "REIHENFOLGE", ("textbeitrag",))


def stuecke(c, limit=1):
    return c.get(f"/api/verteiler/arbeiter/stuecke?limit={limit}", headers=B)


def test_stuecke_ohne_bild_key_401(db, c):
    assert c.get("/api/verteiler/arbeiter/stuecke").status_code == 401
    assert c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": PID}).status_code == 401
    assert db.sql == []


@pytest.mark.parametrize("wert", [None, "aus", "AN"])
def test_stuecke_schalter_aus_leer_ohne_sql(db, c, monkeypatch, wert):
    if wert is None:
        monkeypatch.delenv("MARKETING_VERTEILER", raising=False)
    else:
        monkeypatch.setenv("MARKETING_VERTEILER", wert)
    r = stuecke(c)
    assert r.status_code == 200 and r.json() == {"stuecke": []} and db.sql == []


def test_stuecke_ohne_stichtag_leer_ohne_sql(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_AB", "irgendwann")
    assert stuecke(c).json() == {"stuecke": []} and db.sql == []


def test_stuecke_ohne_marke_leer_ohne_sql(db, c, monkeypatch, nur_text):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", "{kaputt")
    assert stuecke(c).json() == {"stuecke": []} and db.sql == []


def test_stuecke_textbeitrag_nur_mit_kalender_an(db, c, monkeypatch, nur_text):
    monkeypatch.setenv("MARKETING_KALENDER", "aus")
    assert stuecke(c).json() == {"stuecke": []}
    assert not any("kampagnen_plan" in s for s in db.sql)


def test_stuecke_textbeitrag_liefert_stueck(db, c, nur_text):
    db.antworten = [[PLAN_ZEILE], []]
    r = stuecke(c)
    assert r.status_code == 200
    (st,) = r.json()["stuecke"]
    assert st["art"] == "textbeitrag" and st["kennung"] == PID and st["marke"] == "marke-a"
    assert st["titel"] == "Neues Angebot" and st["kampagne"] == "Winter"
    assert st["texte"]["titel"] == "Neues Angebot"
    assert "Kurz vorstellen" in st["texte"]["text_lang"] and "Einfach anfangen." in st["texte"]["text_lang"]
    assert st["texte"]["text_kurz"].startswith("Neues Angebot") and len(st["texte"]["text_kurz"]) <= 280
    assert st["medium"] is None and st["zeigt_person"] is False
    assert st["link"] == "https://example.invalid/a" and st["schlagworte"] == []
    assert st["kanaele"] == [
        {"kanal": "bluesky_post", "mit_medium": False, "grenze": 300, "titel_max": 0, "markdown": False},
        {"kanal": "mastodon_post", "mit_medium": False, "grenze": 500, "titel_max": 0, "markdown": False}]
    assert "kampagnen_plan" in db.sql[0] and "'marke-a'" in db.sql[0]
    assert f"'verteiler:marke-a:textbeitrag:{PID}'" in db.sql[1]


def test_stuecke_textbeitrag_vermerke_gehen_nicht_hinaus(db, c, nur_text):
    notiz = "Erst das.\n" + verteiler.VERMERKE["nicht_automatisch"] + "\nAutomatisch ausgefuehrt am 2026-12-24"
    db.antworten = [[{**PLAN_ZEILE, "notiz": notiz}], []]
    texte = stuecke(c).json()["stuecke"][0]["texte"]
    assert "Erst das." in texte["text_lang"]
    assert verteiler.VERMERKE["nicht_automatisch"] not in texte["text_lang"]
    assert "Automatisch" not in texte["text_lang"]


def test_faellig_sql_nur_bestaetigte_kampagnen(monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    sql = verteiler._faellig_sql(["post"], 1)
    assert "k.status IN ('geplant', 'laeuft')" in sql
    assert "p.status IN ('geplant', 'verschoben')" in sql
    assert "JOIN marketing.kampagnen k ON k.id = p.kampagne" in sql and "LEFT JOIN marketing.kampagnen" not in sql
    assert "vorschlag" not in sql
    assert "p.art IN ('post')" in sql and "p.mandant IN ('marke-a')" in sql and "LIMIT 1" in sql


def test_faellig_sql_hoechstens_zwei_tage_zurueck(monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    sql = verteiler._faellig_sql(["post"], 1)
    assert "p.datum BETWEEN (now() AT TIME ZONE 'Europe/Berlin')::date - 2 AND (now() AT TIME ZONE 'Europe/Berlin')::date" in sql
    assert "ORDER BY p.datum, p.erstellt_am" in sql


def test_faellig_sql_zaehlt_erledigte_heute(monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(MARKEN))
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "2")
    sql = verteiler._faellig_sql(["post"], 1)
    assert "e.mandant = p.mandant AND e.status = 'erledigt'" in sql
    assert "(e.geaendert_am AT TIME ZONE 'Europe/Berlin')::date = (now() AT TIME ZONE 'Europe/Berlin')::date) < 2" in sql


def test_faellig_sql_ohne_marke_findet_nichts(monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", "{}")
    assert "AND FALSE" in verteiler._faellig_sql(["post"], 1)


def test_stuecke_textbeitrag_ohne_marke_mit_bild(db, c, monkeypatch, nur_text):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke-a": {"kanaele": ["bluesky_post"], "bild": "1:1"}, "marke-b": {"kanaele": ["bluesky_post"]}}))
    db.antworten = [[]]
    assert stuecke(c).json() == {"stuecke": []}
    assert "p.mandant IN ('marke-b')" in db.sql[0] and "marke-a" not in db.sql[0]


def test_stuecke_nennt_nur_offene_kanaele(db, c, nur_text):
    db.antworten = [[PLAN_ZEILE], [{"kanal": "bluesky_post", "eigen": True, "datei": False}]]
    (st,) = stuecke(c).json()["stuecke"]
    assert [k["kanal"] for k in st["kanaele"]] == ["mastodon_post"]


def test_stuecke_ohne_offene_kanaele_faellt_weg(db, c, nur_text):
    zweite = {**PLAN_ZEILE, "id": "0123abcd-6666-6666-6666-777777777777"}
    db.antworten = [[PLAN_ZEILE, zweite], [{"kanal": "bluesky_post", "eigen": True, "datei": False},
                                           {"kanal": "mastodon_post", "eigen": True, "datei": False}], []]
    (st,) = stuecke(c).json()["stuecke"]
    assert st["kennung"] == zweite["id"]


def test_stuecke_limit_begrenzt(db, c, nur_text):
    zweite = {**PLAN_ZEILE, "id": "0123abcd-6666-6666-6666-777777777777"}
    db.antworten = [[PLAN_ZEILE, zweite], [], []]
    assert len(stuecke(c, limit=1).json()["stuecke"]) == 1
    assert c.get("/api/verteiler/arbeiter/stuecke?limit=11", headers=B).status_code == 422


def test_leser_textbeitrag_liest_nur_faelligen_post(db, monkeypatch):
    db.antworten = [[PLAN_ZEILE]]
    st = verteiler.LESER["textbeitrag"](PID)
    assert st["marke"] == "marke-a"
    sql = db.sql[0]
    assert f"p.id = '{PID}'::uuid" in sql and "p.art IN ('post')" in sql and "k.status IN ('geplant', 'laeuft')" in sql
    db.antworten = [[]]
    assert verteiler.LESER["textbeitrag"](PID) is None


def test_abgeschlossen_textbeitrag_setzt_erledigt_ueber_plan_aendern(db, c):
    db.antworten = [[PLAN_ZEILE], [{"s": "erledigt"}]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": PID}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True, "stand": "erledigt"}
    sql = db.sql[1]
    assert f"marketing.plan_aendern(p.id, 'erledigt', NULL, NULL, " in sql
    assert "Automatisch ausgefuehrt am" in sql
    assert "p.status IN ('geplant', 'verschoben')" in sql
    assert "p.notiz = 'Kurz vorstellen, was neu ist.'" in sql      # nur, wenn niemand die Notiz inzwischen aenderte
    assert sql.count("SELECT") >= 2 and "UPDATE" not in sql and "INSERT" not in sql


def test_abgeschlossen_wartet_auf_alle_kanaele(db, c):
    db.antworten = [[PLAN_ZEILE], [{"s": None}]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": PID}, headers=B)
    assert r.json() == {"ok": False, "grund": "offen"}
    sql = db.sql[1]
    assert "unnest(ARRAY['bluesky_post', 'mastodon_post']::text[])" in sql
    assert f"v.quelle = 'verteiler:marke-a:textbeitrag:{PID}' AND v.kanal = w.kanal" in sql


def test_abgeschlossen_schalter_aus_und_unbekannt(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER", "aus")
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": PID}, headers=B)
    assert r.json() == {"ok": False, "grund": "aus"} and db.sql == []
    monkeypatch.setenv("MARKETING_VERTEILER", "an")
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "werkbank", "kennung": PID}, headers=B)
    assert r.json() == {"ok": False, "grund": "unbekannt"} and db.sql == []
    db.antworten = [[]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "textbeitrag", "kennung": PID}, headers=B)
    assert r.status_code == 404


def test_notiz_mit_satz_nur_einmal():
    satz = "Automatisch ausgefuehrt am 2026-12-25"
    assert verteiler.notiz_mit("", satz) == satz
    assert verteiler.notiz_mit("Alt.", satz) == "Alt.\n" + satz
    assert verteiler.notiz_mit("Alt.\n" + satz, satz) is None


def test_notiz_mit_ueber_1000_gibt_none():
    assert verteiler.notiz_mit("x" * 990, "Ein langer Satz.") is None
    assert verteiler.notiz_mit("x" * 980, "Kurz.") == "x" * 980 + "\nKurz."


# ---------------------------------------------------------------- Task 5: Newsletter-Anriss, Reels, eigene Auftraege

IID = "0123abcd-8888-8888-8888-888888888888"
VID = "0123abcd-5555-5555-5555-555555555555"
AID = "0123abcd-4444-4444-4444-444444444444"
NL_BILD = "winter.jpg"
VIDEO = f"vid-{VID[:8]}-reel.mp4"
NL_DOK = {"root": {"type": "EmailLayout", "data": {"childrenIds": ["h", "gruss", "t", "b", "k"]}},
          "h": {"type": "Heading", "data": {"props": {"text": "Neu im Winter"}}},
          "gruss": {"type": "Text", "data": {"props": {"text": "Hallo {vorname},"}}},
          "t": {"type": "Text", "data": {"props": {"text": "Alles **Wichtige** in Kuerze."}}},
          "b": {"type": "Image", "data": {"props": {"url": f"medien:{NL_BILD}"}}},
          "k": {"type": "Button", "data": {"props": {"text": "Mehr", "url": "https://example.invalid/mehr"}}}}
TEASER_ZEILE = {"id": IID, "mandant": "marke-a", "titel": "Winterbrief", "format": "bloecke",
                "felder": {"betreff": "Neu im Winter", "vorschautext": "Was sich aendert."}, "bloecke": NL_DOK,
                "seite": None}
REEL_ZEILE = {"id": VID, "mandant": "marke-a", "titel": "Reel zum Winter", "datei": VIDEO, "dauer_s": 30,
              "briefing": {"thema": "Winter", "hook": "Schon gesehen?", "sprechertext": "Alles neu im Winter."}}
AUFTRAG_ZEILE = {"id": AID, "mandant": "marke-a", "von": "marketing", "an": "marketing", "datei": VIDEO,
                 "dauer_s": 30, "ergebnis": {"video": VID, "datei": VIDEO, "titel": "Reel aus dem Kalender",
                                             "text_lang": "Langer Text.", "text_kurz": "Kurzer Text."}}


def _sicht(monkeypatch, eigene=(), gemeinsam=(), fremde=()):
    monkeypatch.setattr(medien_mandant, "sicht", lambda m: {"name": m, "eigene": set(eigene),
                                                            "gemeinsam": set(gemeinsam), "fremde": set(fremde)})


def _ablegen(ordner, name, groesse=2048):
    (ordner / name).write_bytes(b"\xff" * groesse)


@pytest.fixture
def nur(monkeypatch):
    def setzen(*arten):
        monkeypatch.setattr(verteiler, "REIHENFOLGE", arten)
    return setzen


def test_stuecke_reihenfolge_der_arten(db, c, monkeypatch):
    assert verteiler.REIHENFOLGE == ("auftrag", "reel", "teaser", "bildbeitrag", "textbeitrag")
    for art in verteiler.REIHENFOLGE:
        assert art in verteiler.LESER and art in verteiler.LISTEN
    gesehen = []
    for art in verteiler.REIHENFOLGE:
        monkeypatch.setitem(verteiler.LISTEN, art, lambda n, a=art, **kw: gesehen.append(a) or [])
    stuecke(c, limit=5)
    assert gesehen == list(verteiler.REIHENFOLGE)


def test_stuecke_teaser_nur_freigegeben_nach_stichtag(db, c, nur):
    nur("teaser")
    db.antworten = [[]]
    assert stuecke(c).json() == {"stuecke": []}
    sql = db.sql[0]
    assert "i.art = 'newsletter'" in sql and "i.status = 'freigegeben'" in sql
    assert "f.fassung = i.freigegebene_fassung" in sql
    assert "i.entschieden_am > '2026-12-24T00:00:00+01:00'::timestamptz" in sql
    assert "i.mandant IN ('marke-a')" in sql and "i.entschieden_am, i.id LIMIT" in sql


def test_stuecke_teaser_ohne_stichtag_leer(db, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_AB", "")
    assert verteiler.LISTEN["teaser"](5) == [] and verteiler.LESER["teaser"](IID) is None
    assert db.sql == []


def test_stuecke_teaser_texte_aus_versandfassung(db, c, nur, monkeypatch, tmp_path):
    nur("teaser")
    _sicht(monkeypatch, eigene={NL_BILD})
    _ablegen(tmp_path, NL_BILD)
    db.antworten = [[TEASER_ZEILE], []]
    (st,) = stuecke(c).json()["stuecke"]
    assert st["art"] == "teaser" and st["kennung"] == IID and st["marke"] == "marke-a"
    assert st["texte"] == {"titel": "Neu im Winter", "text_kurz": "Was sich aendert.",
                           "text_lang": "Neu im Winter\n\nAlles Wichtige in Kuerze.\n\nMehr: https://example.invalid/mehr"}
    assert "{vorname}" not in json.dumps(st) and "--" not in st["texte"]["text_lang"]
    assert f"'verteiler:marke-a:teaser:{IID}'" in db.sql[1]


def test_stuecke_teaser_geht_immer_ohne_bild(db, c, nur, monkeypatch, tmp_path):
    """Festlegung der Koordination (25.12.): der Anriss geht ohne Bild hinaus, nur Text mit Link. Sales haengt nur
    Dateien nach dem Namensmuster erzeugter Stuecke an; das Bild eines Newsletters kann jeder Name sein."""
    nur("teaser")
    _ablegen(tmp_path, NL_BILD)
    for sicht in ({"eigene": {NL_BILD}}, {"gemeinsam": {NL_BILD}}, {"fremde": {NL_BILD}}, {}):
        _sicht(monkeypatch, **sicht)
        db.sql.clear()
        db.antworten = [[TEASER_ZEILE], []]
        (st,) = stuecke(c).json()["stuecke"]
        assert st["medium"] is None
        assert [(k["kanal"], k["mit_medium"]) for k in st["kanaele"]] == [("bluesky_post", False),
                                                                          ("mastodon_post", False)]
        assert "medien_datei" not in db.sql[1]


def test_stuecke_teaser_ohne_datei_ohne_bild(db, c, nur, monkeypatch):
    nur("teaser")
    _sicht(monkeypatch, eigene={NL_BILD})
    db.antworten = [[TEASER_ZEILE], []]
    (st,) = stuecke(c).json()["stuecke"]
    assert st["medium"] is None and [k["mit_medium"] for k in st["kanaele"]] == [False, False]


def test_leser_teaser_nennt_kennung(db):
    db.antworten = [[TEASER_ZEILE]]
    st = verteiler.LESER["teaser"](IID)
    assert st["kennung"] == IID and f"i.id = '{IID}'::uuid" in db.sql[0]
    db.antworten = [[]]
    assert verteiler.LESER["teaser"](IID) is None


def test_stuecke_reel_ohne_auftrag_nur_fertig_und_nicht_archiviert(db, c, nur, monkeypatch, tmp_path):
    nur("reel")
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO, 4096)
    db.antworten = [[REEL_ZEILE], []]
    (st,) = stuecke(c).json()["stuecke"]
    sql = db.sql[0]
    assert "v.status = 'fertig'" in sql and "NOT v.archiviert" in sql and "v.datei IS NOT NULL" in sql
    assert "v.geaendert_am > '2026-12-24T00:00:00+01:00'::timestamptz" in sql and "v.mandant IN ('marke-a')" in sql
    assert st["art"] == "reel" and st["kennung"] == VID and st["titel"] == "Reel zum Winter"
    assert st["texte"] == {"titel": "Reel zum Winter", "text_kurz": "Schon gesehen? Winter",
                           "text_lang": "Alles neu im Winter."}
    assert st["medium"] == {"name": VIDEO, "art": "video", "bytes": 4096, "dauer_s": 30.0, "hochkant": True}
    assert st["zeigt_person"] is False
    assert [k["kanal"] for k in st["kanaele"]] == ["mastodon_post"]          # Bluesky nimmt kein Video


def test_stuecke_reel_mit_briefing_auftrag_ausgeschlossen(db, c, nur, monkeypatch, tmp_path):
    nur("reel")
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO)
    db.antworten = [[{**REEL_ZEILE, "briefing": {**REEL_ZEILE["briefing"], "auftrag": AID}}]]
    assert stuecke(c).json() == {"stuecke": []}
    assert "NOT (v.briefing ? 'auftrag')" in db.sql[0]


def test_stuecke_reel_ohne_datei_oder_fremd_kein_stueck(db, c, nur, monkeypatch, tmp_path):
    nur("reel")
    _sicht(monkeypatch, eigene={VIDEO})
    db.antworten = [[REEL_ZEILE]]
    assert stuecke(c).json() == {"stuecke": []}                    # Datei fehlt
    _ablegen(tmp_path, VIDEO)
    _sicht(monkeypatch, fremde={VIDEO})
    db.antworten = [[REEL_ZEILE]]
    assert stuecke(c).json() == {"stuecke": []}
    _sicht(monkeypatch, eigene={VIDEO})
    db.antworten = [[{**REEL_ZEILE, "datei": "vid-ffffffff-reel.mp4"}]]   # Datei eines anderen Auftrags
    _ablegen(tmp_path, "vid-ffffffff-reel.mp4")
    assert stuecke(c).json() == {"stuecke": []}


@pytest.mark.parametrize("dauer, youtube", [(180, True), (181, False)])
def test_stuecke_reel_youtube_nur_bis_180_s(db, c, nur, monkeypatch, tmp_path, dauer, youtube):
    nur("reel")
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke-a": {"kanaele": ["mastodon_post", "youtube_post"]}}))
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO)
    db.antworten = [[{**REEL_ZEILE, "dauer_s": dauer}], []]
    (st,) = stuecke(c).json()["stuecke"]
    assert ("youtube_post" in [k["kanal"] for k in st["kanaele"]]) is youtube


def test_stuecke_auftrag_nur_von_marketing(db, c, nur, monkeypatch, tmp_path):
    nur("auftrag")
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO, 4096)
    db.antworten = [[AUFTRAG_ZEILE], []]
    (st,) = stuecke(c).json()["stuecke"]
    sql = db.sql[0]
    assert "a.von = 'marketing'" in sql and "a.an = 'marketing'" in sql
    assert "a.art = 'reel'" in sql and "a.stand = 'erzeugt'" in sql and "v.status = 'fertig'" in sql
    assert "a.geaendert > '2026-12-24T00:00:00+01:00'::timestamptz" in sql and "a.mandant IN ('marke-a')" in sql
    assert "'sales'" not in sql
    assert st["art"] == "auftrag" and st["kennung"] == AID
    assert st["texte"] == {"titel": "Reel aus dem Kalender", "text_lang": "Langer Text.", "text_kurz": "Kurzer Text."}
    assert st["medium"] == {"name": VIDEO, "art": "video", "bytes": 4096, "dauer_s": 30.0, "hochkant": True}
    assert f"'verteiler:marke-a:auftrag:{AID}'" in db.sql[1]


def test_stuecke_auftrag_von_sales_nie(db, monkeypatch, tmp_path):
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO)
    for zeile in ({**AUFTRAG_ZEILE, "von": "sales"}, {**AUFTRAG_ZEILE, "an": "sales"},
                  {**AUFTRAG_ZEILE, "ergebnis": {**AUFTRAG_ZEILE["ergebnis"], "datei": "vid-ffffffff-x.mp4"}},
                  {**AUFTRAG_ZEILE, "ergebnis": {**AUFTRAG_ZEILE["ergebnis"], "text_lang": ""}}):
        db.antworten = [[zeile]]
        assert verteiler.LESER["auftrag"](AID) is None
    assert all("a.von = 'marketing'" in s for s in db.sql)


def test_abgeschlossen_auftrag_setzt_wartet_freigabe(db, c, monkeypatch, tmp_path):
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO)
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps({"marke-a": {"kanaele": ["mastodon_post"]}}))
    db.antworten = [[AUFTRAG_ZEILE], [{"ok": True}]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "auftrag", "kennung": AID}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True, "stand": "wartet_freigabe"}
    sql = db.sql[1]
    assert "auftrag.stand_setzen(a.id, 'erzeugt', 'wartet_freigabe')" in sql
    assert "a.stand = 'erzeugt'" in sql and "a.von = 'marketing'" in sql
    assert "unnest(ARRAY['mastodon_post']::text[])" in sql
    assert f"v.quelle = 'verteiler:marke-a:auftrag:{AID}' AND v.kanal = w.kanal" in sql
    db.antworten = [[AUFTRAG_ZEILE], [{"ok": None}]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "auftrag", "kennung": AID}, headers=B)
    assert r.json() == {"ok": False, "grund": "offen"}


def test_abgeschlossen_reel_und_teaser_brauchen_keinen_abschluss(db, c, monkeypatch, tmp_path):
    _sicht(monkeypatch, eigene={VIDEO})
    _ablegen(tmp_path, VIDEO)
    db.antworten = [[REEL_ZEILE]]
    r = c.post("/api/verteiler/arbeiter/abgeschlossen", json={"art": "reel", "kennung": VID}, headers=B)
    assert r.json() == {"ok": True, "stand": ""} and len(db.sql) == 1


def test_auftrag_fertig_erst_wenn_kein_versandauftrag_offen(db, c):
    db.antworten = [[{"n": 2}]]
    r = c.post("/api/verteiler/arbeiter/aufraeumen", headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True, "fertig": 2}
    (sql,) = db.sql
    assert "auftrag.stand_setzen(a.id, 'wartet_freigabe', 'fertig')" in sql
    assert "a.stand = 'wartet_freigabe'" in sql and "a.von = 'marketing'" in sql and "a.an = 'marketing'" in sql
    assert "a.art = 'reel'" in sql and "'sales'" not in sql
    assert "'verteiler:' || a.mandant || ':auftrag:' || a.id::text" in sql
    assert "v.status = 'offen'" in sql and "NOT EXISTS" in sql and "EXISTS (SELECT 1" in sql


def test_aufraeumen_schalter_aus_und_schluessel(db, c, monkeypatch):
    assert c.post("/api/verteiler/arbeiter/aufraeumen").status_code == 401
    monkeypatch.setenv("MARKETING_VERTEILER", "aus")
    assert c.post("/api/verteiler/arbeiter/aufraeumen", headers=B).json() == {"ok": False, "grund": "aus"}
    assert db.sql == []


# ---------------------------------------------------------------- Behebungsrunde 1: kein Aushungern

@pytest.mark.parametrize("art,kopf", [
    ("teaser", "i"), ("bildbeitrag", "i"), ("reel", "v"), ("auftrag", "a"), ("textbeitrag", "p")])
def test_stuecke_laesst_verteilte_stuecke_schon_in_der_abfrage_weg(db, c, nur, monkeypatch, art, kopf):
    """Ein Stueck, das auf jedem passenden Kanal der Marke einen Versandauftrag mit seiner quelle hat, faellt schon
    in der Abfrage weg (sonst belegen zehn verteilte die zehn Plaetze und das elfte kommt nie); unberuehrte Stuecke
    kommen zuerst."""
    nur(art)
    monkeypatch.setenv("MARKETING_KALENDER", "an")
    db.antworten = [[]]
    stuecke(c)
    sql = db.sql[0]
    q = f"'verteiler:' || {kopf}.mandant || ':{art}:' || {kopf}.id::text"
    passend = [k for k in kanaele.ARTEN[art] if k in MARKEN["marke-a"]["kanaele"]]
    feld = "ARRAY[" + ", ".join(f"'{k}'" for k in passend) + "]::text[]"
    assert f"CASE {kopf}.mandant WHEN 'marke-a' THEN {feld} ELSE ARRAY[]::text[] END" in sql
    assert f"x.quelle = {q}" in sql
    assert f"ORDER BY EXISTS (SELECT 1 FROM marketing.versandauftraege x WHERE x.quelle = {q})" in sql


def test_stuecke_einzelnes_stueck_lesen_ohne_ausschluss(db, monkeypatch):
    """abgeben liest das Stueck einzeln: dort kein Ausschluss (sonst 404 statt schon_da)."""
    db.antworten = [[]]
    verteiler.LESER["reel"](IID)
    assert "unnest(CASE" not in db.sql[0]


def test_stuecke_reel_youtube_zu_lang_zaehlt_nicht_als_offen(db, c, nur, monkeypatch):
    """Ein Kanal, auf den das Medium nachweislich nicht passt (YouTube ueber 180 s), haelt das Stueck nicht in der
    Liste."""
    nur("reel")
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke-a": {"kanaele": ["mastodon_post", "youtube_post"], "link": "https://example.invalid/a"}}))
    db.antworten = [[]]
    stuecke(c)
    assert "CASE w.kanal WHEN 'youtube_post' THEN (v.dauer_s IS NULL OR NOT (v.dauer_s > 0 AND v.dauer_s <= 180))" \
        in db.sql[0]


# ---------------------------------------------------------------- Behebungsrunde 2: Tagesgrenze vor dem Modell

def test_stuecke_marke_an_der_tagesgrenze_nur_angefangene(db, c, nur, monkeypatch):
    """Eine Marke, die heute schon tag_je_marke() verschiedene Stuecke abgegeben hat, bekommt kein neues angeboten
    (der Arbeiter wuerde sonst das Modell fragen und dann tagesgrenze hoeren); ein angefangenes geht weiter."""
    nur("reel")
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "2")
    db.antworten = [[]]
    stuecke(c)
    sql = db.sql[0]
    q = "'verteiler:' || v.mandant || ':reel:' || v.id::text"
    vorsatz = "'verteiler:' || v.mandant || ':'"
    assert (f"(EXISTS (SELECT 1 FROM marketing.versandauftraege x WHERE x.quelle = {q}) OR "
            f"(SELECT count(DISTINCT x.quelle) FROM marketing.versandauftraege x WHERE "
            f"left(x.quelle, length({vorsatz})) = {vorsatz} AND (x.created_at AT TIME ZONE 'Europe/Berlin')::date = "
            "(now() AT TIME ZONE 'Europe/Berlin')::date) < 2)") in sql


def test_stuecke_tagesgrenze_null_nichts(db, c, nur, monkeypatch):
    nur("reel")
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "0")
    db.antworten = [[]]
    assert stuecke(c).json() == {"stuecke": []}
    assert db.sql == [] or " AND FALSE" in db.sql[0]


# ---------------------------------------------------------------- Behebungsrunde 2/1: weiterblaettern

def _kaputte_teaser(n: int) -> list[dict]:
    """Zeilen, die die SQL-Abfrage liefert, der Leser aber verwirft (unlesbarer Anriss)."""
    return [{**TEASER_ZEILE, "id": f"0123abcd-1111-1111-1111-{k:012x}", "format": None} for k in range(n)]


def _seiten(zeilen: list[dict]) -> list[list[dict]]:
    n = verteiler.KANDIDATEN_MAX
    seiten = [zeilen[i:i + n] for i in range(0, len(zeilen), n)]
    return seiten if seiten and len(seiten[-1]) < n else seiten + [[]]


@pytest.mark.parametrize("verworfen", [10, 25])
def test_stuecke_blaettert_ueber_verworfene_stuecke(db, c, nur, monkeypatch, verworfen):
    """Verwirft der Leser aeltere Stuecke (Datei fehlt, nicht zugeordnet, unlesbar), blaettert stuecke weiter, statt
    nach der ersten Seite aufzuhoeren - sonst stuenden zehn solche Stuecke dauerhaft vor jedem brauchbaren."""
    nur("teaser")
    _sicht(monkeypatch)
    seiten = _seiten(_kaputte_teaser(verworfen) + [TEASER_ZEILE])
    db.antworten = [*seiten, []]                                  # zuletzt: _offen des brauchbaren Stuecks
    (st,) = stuecke(c).json()["stuecke"]
    assert st["kennung"] == IID
    listen = [s for s in db.sql if "FROM marketing.inhalte i" in s]
    assert len(listen) == len(seiten)
    assert f"OFFSET {verteiler.KANDIDATEN_MAX}" in listen[1]


def test_stuecke_nur_verworfene_endet_nach_endlich_vielen_abfragen(db, c, nur, monkeypatch):
    nur("teaser")
    _sicht(monkeypatch)
    db.antworten = [_kaputte_teaser(verteiler.KANDIDATEN_MAX)] * (verteiler.SEITEN_MAX + 5)
    assert stuecke(c).json() == {"stuecke": []}
    assert len(db.sql) == verteiler.SEITEN_MAX
    db.sql.clear()
    db.antworten = _seiten(_kaputte_teaser(23))                   # kurze letzte Seite: dort ist Schluss
    assert stuecke(c).json() == {"stuecke": []} and len(db.sql) == 3


# ---------------------------------------------------------------- Behebungsrunde 2/3: Stand ohne Werte

def test_stand_ohne_schluessel_401(db, c):
    r = c.get("/api/verteiler/arbeiter/stand")
    assert r.status_code == 401 and db.sql == []


def test_stand_zeigt_nur_namen_und_zaehlungen(db, c, monkeypatch):
    """Was der Dienst wirklich liest, ohne einen Wert von MARKETING_VERTEILER_MARKEN (Link, Schlagworte, Vorlage)
    zu zeigen: Schalter an/aus, ob ein Stichtag gilt, die Tagesgrenze, je Marke die Zahl der Kanaele und ja/nein."""
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke-a": {"kanaele": ["bluesky_post", "mastodon_post"], "link": "https://example.invalid/geheim",
                     "schlagworte": ["#wort"], "bild": "1:1", "newsletter_vorlage": "vorlage-x"}}))
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", "3")
    monkeypatch.setenv("MARKETING_KALENDER", "aus")
    r = c.get("/api/verteiler/arbeiter/stand", headers=B)
    assert r.status_code == 200 and db.sql == []
    assert r.json() == {"verteiler": "an", "kalender": "aus", "bestellen": "aus", "stichtag": True,
                        "tag_je_marke": 3, "marken_gesetzt": True,
                        "marken": {"marke-a": {"kanaele": 2, "link": True, "schlagworte": 1, "bild": True,
                                               "newsletter_vorlage": True}}}
    for wert in ("example.invalid", "#wort", "1:1", "vorlage-x", "bluesky"):
        assert wert not in r.text


def test_stand_unlesbare_marken_gesetzt_aber_leer(db, c, monkeypatch):
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", "{kaputt")
    j = c.get("/api/verteiler/arbeiter/stand", headers=B).json()
    assert j["marken_gesetzt"] is True and j["marken"] == {}


# ---------------------------------------------------------------- Haertung 1: Inhaltsregeln am Server

@pytest.mark.parametrize("art", ["textbeitrag", "reel"])
@pytest.mark.parametrize("feld, wert", [
    ("nachricht", "Mehr unter https://fremd.example.invalid/x"), ("nachricht", "Schreib an @jemand"),
    ("nachricht", "Fragen an hallo@example.invalid"), ("nachricht", "Kurz: t.me/kanal"),
    ("betreff", "Siehe https://fremd.example.invalid/x"), ("betreff", "Hallo @jemand")])
def test_abgeben_fremder_link_abgelehnt_ohne_auftrag(db, c, leser, art, feld, wert):
    """Die API ist die Vertrauensgrenze: fuer jede Art, Nachricht und Betreff, gleich ob Modell oder Ersatz."""
    r = abgeben(c, art=art, kanal="mastodon_post", **{feld: wert})
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "fremder_link"}
    assert db.sql == []


def test_abgeben_link_der_marke_kommt_vom_server_nicht_aus_dem_rumpf(db, c, leser):
    db.antworten = [[{"r": OK}]]
    assert abgeben(c, nachricht="Mehr dazu\nhttps://example.invalid/a").json()["ok"] is True
    r = abgeben(c, nachricht="Mehr dazu\nhttps://fremd.example.invalid/b", link="https://fremd.example.invalid/b")
    assert r.json() == {"ok": False, "grund": "fremder_link"} and len(db.sql) == 1


def test_abgeben_person_ohne_ki_zeile_abgelehnt(db, c, monkeypatch):
    person = {**STUECK, "zeigt_person": True}
    monkeypatch.setitem(verteiler.LESER, "textbeitrag", lambda k: dict(person) if k == PID else None)
    r = abgeben(c, nachricht="Kurz.")
    assert r.json() == {"ok": False, "grund": "ki_zeile_fehlt"} and db.sql == []
    assert abgeben(c, nachricht="Kurz. KI-generiert ist das").json()["grund"] == "ki_zeile_fehlt"   # eigene Zeile
    db.antworten = [[{"r": OK}]]
    assert abgeben(c, nachricht=f"Kurz.\n{kanaele.KI_ZEILE}").json()["ok"] is True


def test_abgeben_ohne_person_braucht_keine_ki_zeile(db, c, leser):
    db.antworten = [[{"r": OK}]]
    assert abgeben(c, nachricht="Kurz.").json()["ok"] is True


# ---------------------------------------------------------------- Haertung 4: Index aus 123

def test_abgeben_eindeutigkeit_des_index_ist_schon_da(db, c, leser):
    """Mit dem Index aus 123 scheitert eine zweite gleichzeitige Abgabe in der Datenbank - das ist "schon da", kein
    Fehler. Die Meldung kann je nach Sprache des Servers anders lauten; massgeblich ist der Name des Index."""
    db.fehler = [RuntimeError('psql failed: ERROR:  duplicate key value violates unique constraint '
                              '"versandauftraege_verteiler_einmal"')]
    r = abgeben(c)
    assert r.status_code == 200 and r.json() == {"ok": False, "grund": "schon_da"}


def test_abgeben_andere_db_absage_bleibt_422(db, c, leser):
    db.fehler = [RuntimeError('psql failed: ERROR:  duplicate key value violates unique constraint "anderer_index"')]
    assert abgeben(c).status_code == 422


def test_abgeben_endung_in_grossschrift_ist_fremd(db, c, leser):
    """Haertung 2/1: am Server ist die Schreibweise der Endung keine Ausnahme (Plattformen verlinken ohne Ruecksicht
    auf Gross/Klein). Den fehlenden Leerraum nach dem Punkt setzt der Arbeiter vor der Abgabe."""
    for text in ("Mehr auf fremd.Com", "Das war es.Info folgt"):
        assert abgeben(c, kanal="mastodon_post", nachricht=text).json() == {"ok": False, "grund": "fremder_link"}
    assert db.sql == []

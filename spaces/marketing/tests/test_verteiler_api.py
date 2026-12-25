"""Verteiler-API (Kanaele beliefern, Stufe A) ohne echte DB - FalscheDB wie test_auftrag_api."""
import json

import pytest
from fastapi.testclient import TestClient

from spaces.marketing.api import medien_mandant, server, verteiler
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

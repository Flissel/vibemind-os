"""Leser fuer Newsletter-Anriss, Reel und eigenen Reel-Auftrag samt Abschluss und Aufraeumen gegen die echte Kette
(Wegwerf-Postgres, Task 5). Ohne MARKETING_TEST_PG_BIN uebersprungen wie die Nachbarn; nie gegen eine echte DB."""
import json

import pytest

from spaces.marketing.api import medien_mandant, verteiler
from spaces.marketing.claw import kanaele
from spaces.marketing.tests.test_migration_122 import _eintrag, api, pg  # noqa: F401 - Fixtures

VID = "0123abcd-5555-5555-5555-555555555555"
VID2 = "0123abce-5555-5555-5555-555555555555"
AID = "0123abcd-4444-4444-4444-444444444444"
VIDEO = f"vid-{VID[:8]}-live.mp4"
VIDEO2 = f"vid-{VID2[:8]}-live.mp4"
NL_BILD = "winter-live.jpg"
BRIEFING = {"thema": "Winter", "hook": "Schon gesehen?", "sprechertext": "Alles neu im Winter.", "dauer_s": 30}


def _ablegen(ordner, name, groesse=4096):
    (ordner / name).write_bytes(b"\x00" * groesse)


def _nur(monkeypatch, art):
    monkeypatch.setattr(verteiler, "REIHENFOLGE", (art,))


def _stuecke(api, art):
    return [s for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"] if s["art"] == art]


def _video_sql(vid: str, datei: str, briefing: dict, titel: str) -> str:
    roh = json.dumps(briefing).replace("'", "''")
    return ("INSERT INTO marketing.video_auftraege (id, mandant, art, titel, briefing, angelegt_von, status, datei, "
            f"dauer_s, bytes) VALUES ('{vid}', 'marke_a', 'bilder', '{titel}', '{roh}'::jsonb, 'betreiber', 'fertig', "
            f"'{datei}', 30, 4096) ON CONFLICT (id) DO NOTHING;")


def test_live_reel_ohne_auftrag(pg, api, monkeypatch):
    _nur(monkeypatch, "reel")
    pg.roh(_video_sql(VID, VIDEO, BRIEFING, "Reel live"))
    _ablegen(api.ordner, VIDEO)
    assert _stuecke(api, "reel") == []                              # noch niemandem zugeordnet
    medien_mandant.zuordnen([VIDEO], "marke_a")
    (st,) = [s for s in _stuecke(api, "reel") if s["kennung"] == VID]
    assert st["medium"] == {"name": VIDEO, "art": "video", "bytes": 4096, "dauer_s": 30.0, "hochkant": True}
    assert st["texte"]["text_kurz"] == "Schon gesehen? Winter"
    assert [k["kanal"] for k in st["kanaele"]] == ["mastodon_post"]
    r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "reel", "kennung": VID, "kanal": "mastodon_post",
                                                         "nachricht": "Schon gesehen?", "betreff": "Reel live"})
    assert r.json()["ok"] is True
    assert pg.roh(f"SELECT medien_datei FROM marketing.versandauftraege WHERE quelle = "
                  f"'verteiler:marke_a:reel:{VID}';").strip() == VIDEO
    assert [s for s in _stuecke(api, "reel") if s["kennung"] == VID] == []          # kein Kanal mehr offen
    pg.roh(f"UPDATE marketing.video_auftraege SET archiviert = true WHERE id = '{VID}';")


def test_live_eigener_auftrag_bis_fertig(pg, api, monkeypatch):
    _nur(monkeypatch, "auftrag")
    pg.roh(_video_sql(VID2, VIDEO2, {**BRIEFING, "auftrag": AID}, "Reel zum Auftrag"))
    ergebnis = json.dumps({"video": VID2, "datei": VIDEO2, "titel": "Reel aus dem Kalender",
                           "text_lang": "Langer Text.", "text_kurz": "Kurzer Text."})
    pg.roh("INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, eingabe, wurzel_id, stand, frist_bis, "
           f"ergebnis) VALUES ('{AID}', 'marketing', 'marketing', 'marke_a', 'marke_a', 'reel', '{{}}', '{AID}', "
           f"'erzeugt', now() + interval '2 hours', '{ergebnis}'::jsonb);")
    _ablegen(api.ordner, VIDEO2)
    medien_mandant.zuordnen([VIDEO2], "marke_a")
    monkeypatch.setattr(verteiler, "REIHENFOLGE", ("reel",))
    assert [s for s in _stuecke(api, "reel") if s["kennung"] == VID2] == []        # laeuft ueber den Auftrag
    _nur(monkeypatch, "auftrag")
    (st,) = _stuecke(api, "auftrag")
    assert st["kennung"] == AID and st["texte"]["titel"] == "Reel aus dem Kalender"
    abschluss = {"art": "auftrag", "kennung": AID}
    assert api.post("/api/verteiler/arbeiter/abgeschlossen", json=abschluss).json() == {"ok": False, "grund": "offen"}
    r = api.post("/api/verteiler/arbeiter/abgeben", json={**abschluss, "kanal": "mastodon_post",
                                                         "nachricht": "Langer Text.", "betreff": "Reel"})
    assert r.json()["ok"] is True
    assert api.post("/api/verteiler/arbeiter/abgeschlossen", json=abschluss).json() == {
        "ok": True, "stand": "wartet_freigabe"}
    assert api.post("/api/verteiler/arbeiter/aufraeumen").json() == {"ok": True, "fertig": 0}     # noch offen
    vid = pg.roh(f"SELECT id FROM marketing.versandauftraege WHERE quelle = 'verteiler:marke_a:auftrag:{AID}';").strip()
    pg.roh(f"SELECT marketing.versandauftrag_erledigen('{vid}'::uuid, 'angenommen', 'entwurf-1', NULL);")
    assert api.post("/api/verteiler/arbeiter/aufraeumen").json() == {"ok": True, "fertig": 1}
    assert pg.roh(f"SELECT stand FROM auftrag.auftraege WHERE id = '{AID}';").strip() == "fertig"
    assert api.post("/api/verteiler/arbeiter/aufraeumen").json() == {"ok": True, "fertig": 0}


def test_live_auftrag_von_sales_nie(pg, api, monkeypatch):
    _nur(monkeypatch, "auftrag")
    sid = "0123abcd-3333-3333-3333-333333333333"
    ergebnis = json.dumps({"video": VID2, "datei": VIDEO2, "titel": "T", "text_lang": "L", "text_kurz": "K"})
    pg.roh("INSERT INTO auftrag.auftraege (id, von, an, laden, mandant, art, eingabe, wurzel_id, stand, frist_bis, "
           f"ergebnis) VALUES ('{sid}', 'sales', 'marketing', 'laden', 'marke_a', 'reel', '{{}}', '{sid}', "
           f"'erzeugt', now() + interval '2 hours', '{ergebnis}'::jsonb);")
    assert [s for s in _stuecke(api, "auftrag") if s["kennung"] == sid] == []
    r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "auftrag", "kennung": sid, "kanal": "mastodon_post",
                                                         "nachricht": "x", "betreff": "x"})
    assert r.status_code == 404


def test_live_newsletter_anriss(pg, api, monkeypatch):
    _nur(monkeypatch, "teaser")
    dok = kanaele.bildbeitrag_dokument("Winterbrief", "Hallo {vorname},\n\nAlles neu im Winter.", "1:1")
    dok["bild"]["data"]["props"]["url"] = f"medien:{NL_BILD}"
    roh = json.dumps(dok).replace("'", "''")
    pg.roh("INSERT INTO marketing.inhalte (mandant, art, titel) VALUES ('marke_a', 'newsletter', 'Winterbrief live');")
    iid = pg.roh("SELECT id FROM marketing.inhalte WHERE titel = 'Winterbrief live';").strip()
    pg.roh("INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
           f"bloecke) VALUES ('{iid}', 1, '{{\"betreff\":\"Neu im Winter\",\"vorschautext\":\"Was sich aendert.\"}}', "
           "'dunkel', (SELECT fassung FROM marketing.layout_vorlagen WHERE name = 'dunkel'), 'betreiber', 'bloecke', "
           f"'{roh}'::jsonb);")
    assert [s for s in _stuecke(api, "teaser") if s["kennung"] == iid] == []         # Entwurf geht nie
    pg.roh(f"SELECT marketing.pult_einreichen('{iid}'::uuid, 'betreiber');")
    assert [s for s in _stuecke(api, "teaser") if s["kennung"] == iid] == []         # eingereicht auch nicht
    pg.roh(f"SELECT marketing.pult_entscheiden('{iid}'::uuid, 1, 'freigeben', 'betreiber', NULL);")
    _ablegen(api.ordner, NL_BILD)
    medien_mandant.zuordnen([NL_BILD], "marke_a")
    (st,) = [s for s in _stuecke(api, "teaser") if s["kennung"] == iid]
    assert st["texte"] == {"titel": "Neu im Winter", "text_kurz": "Was sich aendert.",
                           "text_lang": "Winterbrief\n\nAlles neu im Winter."}
    assert st["medium"] is None                                   # der Anriss geht immer ohne Bild
    assert all(k["mit_medium"] is False for k in st["kanaele"])
    r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "teaser", "kennung": iid, "kanal": "bluesky_post",
                                                         "nachricht": "Neu im Winter", "betreff": "Neu im Winter"})
    assert r.json()["ok"] is True
    assert pg.roh(f"SELECT coalesce(medien_datei, '') FROM marketing.versandauftraege "
                  f"WHERE quelle = 'verteiler:marke_a:teaser:{iid}';").strip() == ""


# ---------------------------------------------------------------- Task 6 gegen die echte Kette

def _pid(pg, titel):
    return pg.roh(f"SELECT id FROM marketing.kampagnen_plan WHERE titel = '{titel}';").strip()


def test_live_kalender_video_mit_und_ohne_kostenschalter(pg, api, monkeypatch):
    pg.roh(_eintrag("Video live", art="video", notiz="Worum es geht"))
    pid = _pid(pg, "Video live")
    monkeypatch.delenv("MARKETING_BESTELLEN", raising=False)
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/video").json() == {"ok": False, "grund": "kostenschalter"}
    assert pg.roh(f"SELECT count(*) FROM auftrag.auftraege WHERE eingabe->>'plan' = '{pid}';").strip() == "0"
    monkeypatch.setenv("MARKETING_BESTELLEN", "an")
    r = api.post(f"/api/verteiler/arbeiter/kalender/{pid}/video").json()
    assert r["ok"] is True
    zeile = pg.roh(f"SELECT von || '|' || an || '|' || laden || '|' || mandant || '|' || art || '|' || stand || '|' || "
                   f"(eingabe->>'thema') FROM auftrag.auftraege WHERE id = '{r['auftrag']}';").strip()
    assert zeile == "marketing|marketing|marke_a|marke_a|reel|offen|Video live\nWorum es geht"
    stand = pg.roh(f"SELECT status || '|' || (strpos(notiz, 'Automatisch ausgefuehrt am') > 0)::text "
                   f"FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip()
    assert stand == "erledigt|true"
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/video").json()["ok"] is False      # nie zweimal
    assert pg.roh(f"SELECT count(*) FROM auftrag.auftraege WHERE eingabe->>'plan' = '{pid}';").strip() == "1"


def test_live_kalender_vermerk_und_faellig(pg, api):
    pg.roh(_eintrag("Podcast live", art="podcast", notiz="Folge"))
    pid = _pid(pg, "Podcast live")
    ids = [e["id"] for e in api.get("/api/verteiler/arbeiter/kalender/faellig?limit=10").json()["eintraege"]]
    assert pid in ids
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/vermerk", json={"satz": "nicht_automatisch"}).json() == {
        "ok": True}
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/vermerk", json={"satz": "nicht_automatisch"}).json() == {
        "ok": False, "grund": "schon_da"}
    assert pg.roh(f"SELECT status FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip() == "geplant"
    ids = [e["id"] for e in api.get("/api/verteiler/arbeiter/kalender/faellig?limit=10").json()["eintraege"]]
    assert pid not in ids                                       # nicht automatisch: verdraengt niemanden mehr


def _probe_anlegen(pg, dok: str) -> None:
    """Steht im Wegwerf-Postgres fuer pult_inhalt_aus_vorlage: ein SQL-Ausdruck, der Inhalt und Fassung 1 anlegt
    und die Kennung liefert - so laeuft das echte Verknuepfen (eine Anweisung) um ihn herum."""
    pg.roh("CREATE OR REPLACE FUNCTION public.probe_nl_anlegen(p_titel text, p_mandant text) RETURNS uuid "
           "LANGUAGE plpgsql AS $f$ DECLARE v uuid; BEGIN "
           "INSERT INTO marketing.inhalte (mandant, art, titel) VALUES (p_mandant, 'newsletter', p_titel) "
           "RETURNING id INTO v; "
           "INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
           "bloecke) VALUES (v, 1, '{\"betreff\":\"Brief\",\"vorschautext\":\"\"}', 'dunkel', "
           "(SELECT fassung FROM marketing.layout_vorlagen WHERE name = 'dunkel'), 'agent', 'bloecke', "
           f"'{dok}'::jsonb); RETURN v; END $f$;")


def _anlegen_ueber_huelle(v, vorlage_soll: str, marke_soll: str, vorher=None, ersetzen=None):
    """newsletter_anlegen wie im Pult, nur mit dem Probe-Ausdruck: die Huelle der Kalender-Ausfuehrung baut daraus
    EINE Anweisung, die ueber _schreiben laeuft."""
    def anlegen(vorlage, titel, mandant, verknuepfen=None):
        assert (vorlage, mandant) == (vorlage_soll, marke_soll) and verknuepfen is not None
        if vorher:
            vorher()
        sql = verknuepfen(f"public.probe_nl_anlegen({v.lit(titel)}, {v.lit(mandant)})")
        zeile = v._pult._schreiben(lambda: ersetzen(sql) if ersetzen else sql)
        return None if zeile.get("id") is None else str(zeile["id"])
    return anlegen


def test_live_kalender_newsletter_ohne_verknuepfen_kein_entwurf(pg, api, monkeypatch):
    """Behebungsrunde 6: aendert sich der Eintrag zwischen Lesen und Anlegen oder scheitert das Verknuepfen, legt die
    eine Anweisung keinen Entwurf an - der naechste Takt findet also nie einen verwaisten Entwurf vor."""
    from spaces.marketing.api import verteiler as v
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke_a": {"kanaele": ["bluesky_post"], "newsletter_vorlage": "probe-vorlage"}}))
    dok = json.dumps(kanaele.bildbeitrag_dokument("Brief sechs", "Alles neu.", "1:1")).replace("'", "''")
    _probe_anlegen(pg, dok)
    pg.roh(_eintrag("Brief sechs", art="newsletter", notiz="Erste Notiz"))
    pid = _pid(pg, "Brief sechs")
    anzahl = f"SELECT count(*) FROM marketing.inhalte WHERE titel = 'Brief sechs';"
    # 1) jemand aendert die Notiz, waehrend der Takt anlegt: nichts angelegt, Eintrag unberuehrt
    monkeypatch.setattr(v._pult, "newsletter_anlegen", _anlegen_ueber_huelle(
        v, "probe-vorlage", "marke_a",
        vorher=lambda: pg.roh(f"UPDATE marketing.kampagnen_plan SET notiz = 'Zweite Notiz' WHERE id = '{pid}';")))
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter").json() == {"ok": False, "grund": "schon_da"}
    assert pg.roh(anzahl).strip() == "0"
    assert pg.roh(f"SELECT status || '|' || coalesce(inhalt::text, '-') FROM marketing.kampagnen_plan "
                  f"WHERE id = '{pid}';").strip() == "geplant|-"
    # 2) das Verknuepfen scheitert in der Datenbank: auch der Entwurf ist weg (eine Anweisung, eine Transaktion)
    pg.roh("CREATE OR REPLACE FUNCTION public.probe_kaputt(uuid, text, date, text, text, uuid) RETURNS text "
           "LANGUAGE plpgsql AS $f$ BEGIN RAISE EXCEPTION 'Verknuepfen gescheitert'; END $f$;")
    monkeypatch.setattr(v._pult, "newsletter_anlegen", _anlegen_ueber_huelle(
        v, "probe-vorlage", "marke_a", ersetzen=lambda sql: sql.replace("marketing.plan_aendern(", "public.probe_kaputt(")))
    try:
        api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter")
    except Exception:  # noqa: BLE001 - nur der Zustand danach zaehlt
        pass
    assert pg.roh(anzahl).strip() == "0"
    # 3) danach ein heiler Takt: genau ein Entwurf, verknuepft
    monkeypatch.setattr(v._pult, "newsletter_anlegen", _anlegen_ueber_huelle(v, "probe-vorlage", "marke_a"))
    r = api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter").json()
    assert r["ok"] is True and pg.roh(anzahl).strip() == "1"
    assert pg.roh(f"SELECT inhalt FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip() == r["inhalt"]


def test_live_kalender_newsletter_verknuepft_und_reicht_nach_der_runde_ein(pg, api, monkeypatch):
    from spaces.marketing.api import verteiler as v
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke_a": {"kanaele": ["bluesky_post"], "newsletter_vorlage": "probe-vorlage"}}))
    pg.roh(_eintrag("Brief live", art="newsletter", notiz="Was drinstehen soll"))
    pid = _pid(pg, "Brief live")
    dok = json.dumps(kanaele.bildbeitrag_dokument("Brief live", "Alles neu.", "1:1")).replace("'", "''")

    _probe_anlegen(pg, dok)
    monkeypatch.setattr(v._pult, "newsletter_anlegen", _anlegen_ueber_huelle(v, "probe-vorlage", "marke_a"))
    r = api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter").json()
    assert r["ok"] is True
    i = r["inhalt"]
    assert pg.roh(f"SELECT status || '|' || inhalt FROM marketing.kampagnen_plan WHERE id = '{pid}';").strip() == \
        f"erledigt|{i}"
    assert pg.roh(f"SELECT kontext->>'von' || '|' || (kontext->>'plan') || '|' || status FROM marketing.chat_auftraege "
                  f"WHERE inhalt = '{i}';").strip() in (f"kalender|{pid}|offen", f"kalender|{pid}|wartet")
    assert api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter").json() == {"ok": False,
                                                                              "grund": "nicht_faellig"}  # erledigt
    # solange die Runde laeuft, wird nichts eingereicht
    assert api.post("/api/verteiler/arbeiter/kalender/einreichen").json() == {"ok": False, "grund": "nicht_faellig"}
    # der Chat-Arbeiter schreibt Fassung 2 (Bild eingesetzt) und beendet die Runde
    gefuellt = json.loads(dok.replace("''", "'"))
    for b in gefuellt.values():
        if isinstance(b, dict) and b.get("type") == "Image":
            b["data"]["props"]["url"] = "medien:nl-0123abcd-bild.jpg"
    pg.roh("INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
           f"bloecke) SELECT inhalt, 2, felder, layout, layout_fassung, 'agent', format, "
           f"{v.lit(json.dumps(gefuellt))}::jsonb FROM marketing.inhalt_fassungen WHERE inhalt = '{i}' AND fassung = 1;")
    pg.roh(f"UPDATE marketing.chat_auftraege SET status = 'fertig', fassung_vorher = 1, fassung_nachher = 2 "
           f"WHERE inhalt = '{i}';")
    notiz = f"SELECT notiz FROM marketing.kampagnen_plan WHERE id = '{pid}';"
    # Behebungsrunde 4b: ein offener Bildauftrag -> warten, ohne Vermerk (pult_einreichen wuerde ihn verwerfen)
    pg.roh("INSERT INTO marketing.bild_auftraege (inhalt, platz, grund_fassung, urheber) "
           f"VALUES ('{i}', NULL, 2, 'system');")
    assert api.post("/api/verteiler/arbeiter/kalender/einreichen").json() == {"ok": False, "grund": "nicht_faellig"}
    assert "Automatisch eingereicht" not in pg.roh(notiz)
    pg.roh(f"UPDATE marketing.bild_auftraege SET status = 'fertig' WHERE inhalt = '{i}';")
    # Behebungsrunde 4a: scheitert das Einreichen in der Datenbank, steht kein Vermerk - der naechste Takt versucht es
    pg.roh("CREATE OR REPLACE FUNCTION public.probe_einreichen_kaputt(uuid, text) RETURNS int "
           "LANGUAGE plpgsql AS $f$ BEGIN RAISE EXCEPTION 'Einreichen gescheitert'; END $f$;")
    echt = v._einreichen_mit_vermerk_sql
    monkeypatch.setattr(v, "_einreichen_mit_vermerk_sql", lambda *a: echt(*a).replace(
        "marketing.pult_einreichen(", "public.probe_einreichen_kaputt("))
    assert api.post("/api/verteiler/arbeiter/kalender/einreichen").json() == {"ok": False,
                                                                           "grund": "Einreichen gescheitert"}
    assert "Automatisch eingereicht" not in pg.roh(notiz)
    assert pg.roh(f"SELECT status FROM marketing.inhalte WHERE id = '{i}';").strip() == "entwurf"
    monkeypatch.setattr(v, "_einreichen_mit_vermerk_sql", echt)
    r = api.post("/api/verteiler/arbeiter/kalender/einreichen").json()
    assert r == {"ok": True, "inhalt": i, "fassung": 2}
    assert "Automatisch eingereicht am" in pg.roh(notiz)
    assert pg.roh(f"SELECT status || '|' || eingereicht_von || '|' || eingereichte_fassung "
                  f"FROM marketing.inhalte WHERE id = '{i}';").strip() == "eingereicht|kalender|2"
    # ein Mensch zieht zurueck: der Kalender reicht nie wieder ein
    pg.roh(f"SELECT marketing.pult_zurueckziehen('{i}'::uuid, 'betreiber');")
    assert api.post("/api/verteiler/arbeiter/kalender/einreichen").json() == {"ok": False, "grund": "nicht_faellig"}
    assert pg.roh(f"SELECT status FROM marketing.inhalte WHERE id = '{i}';").strip() == "entwurf"


# ---------------------------------------------------------------- Behebungsrunde 7

def test_live_bildbeitrag_ist_kein_newsletter(pg, api, monkeypatch):
    """Ein Bildbeitrag (art post) laesst sich im Pult weder einreichen noch als Newsletter versenden; ein Newsletter
    durch dieselbe Abfrage schon (die Pruefung aendert den Newsletter-Weg nicht)."""
    from spaces.marketing.tests.test_migration_122 import AUFBAU, _anlegen
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    kopf = {"X-API-Key": "api-k", "X-Pult-Key": "pult-k"}
    if "Marke A" not in pg.roh("SELECT string_agg(name, ',') FROM marketing.mandanten;"):
        pg.roh(AUFBAU)
    pg.roh(_eintrag("Post live 7"))
    pg.roh(_anlegen("Post live 7"))
    post = pg.roh("SELECT inhalt FROM marketing.kampagnen_plan WHERE titel = 'Post live 7';").strip()
    r = api.post(f"/api/pult/inhalte/{post}/einreichen", json={"von": "betreiber"}, headers=kopf)
    assert r.status_code == 422 and r.json()["detail"] == "Ein Bildbeitrag ist kein Newsletter"
    assert pg.roh(f"SELECT status FROM marketing.inhalte WHERE id = '{post}';").strip() == "entwurf"
    assert api.get(f"/api/pult/inhalte/{post}/versand", headers=kopf).status_code == 422
    pg.roh("INSERT INTO marketing.inhalte (mandant, art, titel) VALUES ('marke_a', 'newsletter', 'Brief live 7');")
    nl = pg.roh("SELECT id FROM marketing.inhalte WHERE titel = 'Brief live 7';").strip()
    pg.roh("INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
           f"bloecke) SELECT '{nl}', 1, felder, layout, layout_fassung, 'betreiber', 'bloecke', bloecke "
           f"FROM marketing.inhalt_fassungen WHERE inhalt = '{post}' AND fassung = 1;")
    r = api.post(f"/api/pult/inhalte/{nl}/einreichen", json={"von": "betreiber"}, headers=kopf)
    assert r.status_code == 200 and r.json() == {"status": "eingereicht", "fassung": 1}, r.text


# ---------------------------------------------------------------- Behebungsrunde 1

def test_live_elftes_reel_kommt_dran(pg, api, monkeypatch):
    """Zehn Reels sind verteilt (ihr einziger passender Kanal hat einen Auftrag), das elfte noch nicht: es wird
    angeboten, die zehn nicht mehr."""
    _nur(monkeypatch, "reel")
    ids = [f"{0xb0000000 + n:08x}-7777-7777-7777-777777777777" for n in range(11)]
    for vid in ids:
        datei = f"vid-{vid[:8]}-live.mp4"
        pg.roh(_video_sql(vid, datei, BRIEFING, "Reel"))
        _ablegen(api.ordner, datei)
        medien_mandant.zuordnen([datei], "marke_a")
    for vid in ids[:10]:
        r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "reel", "kennung": vid, "kanal": "mastodon_post",
                                                             "nachricht": f"Text {vid}", "betreff": "Reel"})
        assert r.json()["ok"] is True, r.json()
    angeboten = [s["kennung"] for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]]
    assert ids[10] in angeboten and not set(ids[:10]) & set(angeboten)


# ---------------------------------------------------------------- Behebungsrunde 2

def test_live_tagesgrenze_schon_beim_anbieten(pg, api, monkeypatch):
    """Grenze erreicht: nach dem Reel, das sie voll macht, bietet /stuecke der Marke heute kein neues an; mit einer
    um eins hoeheren Grenze schon."""
    _nur(monkeypatch, "reel")
    ids = [f"{0xc0000000 + n:08x}-7777-7777-7777-777777777777" for n in range(2)]
    # Reels anderer Tests (ihre Dateien liegen in deren Ordnern) aus dem Weg; die Grenze relativ zu heute
    pg.roh("UPDATE marketing.video_auftraege SET archiviert = true WHERE id::text NOT IN "
           f"('{ids[0]}', '{ids[1]}');")
    heute = int(pg.roh("SELECT count(DISTINCT quelle) FROM marketing.versandauftraege WHERE "
                       "left(quelle, 18) = 'verteiler:marke_a:' AND (created_at AT TIME ZONE 'Europe/Berlin')::date "
                       "= (now() AT TIME ZONE 'Europe/Berlin')::date;").strip())
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", str(heute + 1))
    for vid in ids:
        datei = f"vid-{vid[:8]}-live.mp4"
        pg.roh(_video_sql(vid, datei, BRIEFING, "Reel"))
        _ablegen(api.ordner, datei)
        medien_mandant.zuordnen([datei], "marke_a")
    r = api.post("/api/verteiler/arbeiter/abgeben", json={"art": "reel", "kennung": ids[0], "kanal": "mastodon_post",
                                                         "nachricht": "Text eins", "betreff": "Reel"})
    assert r.json()["ok"] is True, r.json()
    assert api.get("/api/verteiler/arbeiter/stuecke?limit=10").json() == {"stuecke": []}
    monkeypatch.setenv("MARKETING_VERTEILER_TAG_JE_MARKE", str(heute + 2))
    assert [s["kennung"] for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]] == [ids[1]]


# ---------------------------------------------------------------- Behebungsrunde 3: zwei Sitzungen gleichzeitig

def _zwei_sitzungen(pg, kennung: str, datei: str, mit_sperre: bool) -> str:
    """Zwei psql-Sitzungen geben dasselbe Stueck auf denselben Kanal ab; die erste haelt ihre Transaktion 3 s offen.
    mit_sperre: jede Sitzung nimmt vorher in DERSELBEN Transaktion, als eigene Anweisung, die Sperre der Marke.
    Liefert die Zahl der Auftraege mit der quelle."""
    import os
    import subprocess
    import tempfile
    import time
    st = {"marke": "marke_a", "art": "reel", "kennung": kennung, "_datei": datei, "kampagne": ""}
    # je Test ein eigener Text: derselbe Text auf demselben Kanal waere sonst ein Treffer der 24-h-Wiederholung
    sql = verteiler._abgeben_sql(st, "mastodon_post", f"Gleicher Text {kennung[-4:]}", "Thema", 20)
    sperre = "SELECT pg_advisory_xact_lock(hashtext('verteiler:' || 'marke_a'));\n" if mit_sperre else ""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}

    def datei_mit(inhalt: str) -> str:
        fd, name = tempfile.mkstemp(suffix=".sql", prefix="gleichzeitig_")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(inhalt)
        return name

    def argv(name: str) -> list[str]:
        return [str(pg.p.psql), "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", str(pg.p.port), "-U", "postgres",
                "-d", "postgres", "-X", "-q", "-tA", "-f", name]
    a = datei_mit(f"BEGIN;\n{sperre}{sql};\nSELECT pg_sleep(3);\nCOMMIT;\n")
    b = datei_mit(f"BEGIN;\n{sperre}{sql};\nCOMMIT;\n")
    try:
        erster = subprocess.Popen(argv(a), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, env=env)
        time.sleep(1.0)
        subprocess.run(argv(b), stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=60)
        erster.communicate(timeout=60)
    finally:
        os.unlink(a)
        os.unlink(b)
    return pg.roh(f"SELECT count(*) FROM marketing.versandauftraege WHERE quelle = 'verteiler:marke_a:reel:{kennung}' "
                  "AND kanal = 'mastodon_post';").strip()


@pytest.mark.xfail(strict=True, reason="offen: der DB-Helfer (sync/_db.query_via_docker) fuehrt nur EINE Anweisung "
                   "im Autocommit aus; die Sperre als eigene Anweisung in derselben Transaktion geht damit nicht")
def test_live_zwei_gleichzeitige_abgaben_ein_auftrag(pg):
    """So wie abgeben heute schreibt (eine Anweisung, keine Sperre davor): zwei Sitzungen legen ZWEI Auftraege an.
    Wird der Helfer erweitert und abgeben nimmt die Sperre, faellt dieser Test um (strict) - dann Markierung weg.
    Zwilling mit dem Index aus Migration 123: test_migration_123.test_123_zwei_gleichzeitige_abgaben_ein_auftrag."""
    assert _zwei_sitzungen(pg, "0123abcd-9999-9999-9999-99999999aa01", "vid-0123abcd-gleich-a.mp4", False) == "1"


def test_live_sperre_als_eigene_anweisung_haelt_zwei_sitzungen_auseinander(pg):
    """Nachweis fuer den Weg, den die Koordination vorgibt: SELECT pg_advisory_xact_lock(...) als eigene Anweisung
    vor der Abgabe, in derselben Transaktion -> genau ein Auftrag (die zweite Abgabe sieht die erste: schon_da)."""
    assert _zwei_sitzungen(pg, "0123abcd-9999-9999-9999-99999999aa02", "vid-0123abcd-gleich-b.mp4", True) == "1"


# ---------------------------------------------------------------- Behebungsrunde 2/1

@pytest.mark.parametrize("verworfen", [10, 25])
def test_live_verworfene_aeltere_reels_halten_das_neue_nicht_auf(pg, api, monkeypatch, verworfen):
    """Aeltere Reels, deren Datei keiner Marke zugeordnet ist, verwirft der Leser; stuecke blaettert weiter, das neue
    zugeordnete Reel kommt."""
    _nur(monkeypatch, "reel")
    pg.roh("UPDATE marketing.video_auftraege SET archiviert = true;")   # Reels anderer Tests aus dem Weg
    for n in range(verworfen):
        vid = f"0124{verworfen:02x}{n:02x}-6666-6666-6666-666666666666"
        pg.roh(_video_sql(vid, f"vid-{vid[:8]}-x.mp4", BRIEFING, f"alt{n}"))
        _ablegen(api.ordner, f"vid-{vid[:8]}-x.mp4")                  # liegt, aber keiner Marke zugeordnet
    neu = f"0125ff{verworfen:02x}-7777-7777-7777-777777777777"
    pg.roh(_video_sql(neu, f"vid-{neu[:8]}-x.mp4", BRIEFING, "neu"))
    pg.roh(f"UPDATE marketing.video_auftraege SET geaendert_am = now() + interval '1 minute' WHERE id = '{neu}';")
    _ablegen(api.ordner, f"vid-{neu[:8]}-x.mp4")
    medien_mandant.zuordnen([f"vid-{neu[:8]}-x.mp4"], "marke_a")
    gefunden = [s["kennung"] for s in api.get("/api/verteiler/arbeiter/stuecke?limit=10").json()["stuecke"]]
    assert gefunden == [neu]


# ---------------------------------------------------------------- Haertung 3: Einreichen an die gepruefte Fassung

def _kalender_newsletter_bereit(pg, api, monkeypatch, titel: str) -> tuple[str, str]:
    """Ein Kalender-Newsletter, dessen Chat-Runde mit Fassung 2 (Bild gefuellt) fertig ist: bereit zum Einreichen."""
    from spaces.marketing.api import verteiler as v
    monkeypatch.setenv("MARKETING_VERTEILER_MARKEN", json.dumps(
        {"marke_a": {"kanaele": ["bluesky_post"], "newsletter_vorlage": "probe-vorlage"}}))
    pg.roh(_eintrag(titel, art="newsletter", notiz="Was drinstehen soll"))
    pid = _pid(pg, titel)
    dok = json.dumps(kanaele.bildbeitrag_dokument(titel, "Alles neu.", "1:1")).replace("'", "''")
    _probe_anlegen(pg, dok)
    monkeypatch.setattr(v._pult, "newsletter_anlegen", _anlegen_ueber_huelle(v, "probe-vorlage", "marke_a"))
    i = api.post(f"/api/verteiler/arbeiter/kalender/{pid}/newsletter").json()["inhalt"]
    gefuellt = json.loads(dok.replace("''", "'"))
    for b in gefuellt.values():
        if isinstance(b, dict) and b.get("type") == "Image":
            b["data"]["props"]["url"] = "medien:nl-0123abcd-bild.jpg"
    pg.roh(_fassung_sql(v, i, 2, gefuellt))
    pg.roh(f"UPDATE marketing.chat_auftraege SET status = 'fertig', fassung_vorher = 1, fassung_nachher = 2 "
           f"WHERE inhalt = '{i}';")
    return i, pid


def _fassung_sql(v, i: str, n: int, dok: dict) -> str:
    return ("INSERT INTO marketing.inhalt_fassungen (inhalt, fassung, felder, layout, layout_fassung, urheber, format, "
            f"bloecke) SELECT inhalt, {n}, felder, layout, layout_fassung, 'agent', format, "
            f"{v.lit(json.dumps(dok))}::jsonb FROM marketing.inhalt_fassungen WHERE inhalt = '{i}' AND fassung = 1;")


def test_live_einreichen_neue_fassung_nach_der_pruefung_wird_nicht_eingereicht(pg, api, monkeypatch):
    """Zwischen Schoenheitspruefung und Einreichen entsteht Fassung 3: eingereicht wird nicht (die gepruefte Fassung
    ist nicht mehr die hoechste), kein Vermerk, der Inhalt bleibt Entwurf."""
    from spaces.marketing.api import verteiler as v
    i, pid = _kalender_newsletter_bereit(pg, api, monkeypatch, "Brief haertung eins")
    echt = v.schoenheit.bloecke_pruefen

    def pruefen_und_weiterschreiben(dok):
        befunde = echt(dok)
        pg.roh(_fassung_sql(v, i, 3, dok))           # ein Mensch schreibt waehrenddessen weiter
        return befunde
    monkeypatch.setattr(v.schoenheit, "bloecke_pruefen", pruefen_und_weiterschreiben)
    r = api.post("/api/verteiler/arbeiter/kalender/einreichen").json()
    assert r == {"ok": False, "grund": "nicht_faellig"}
    assert pg.roh(f"SELECT status || '|' || coalesce(eingereichte_fassung::text, '-') FROM marketing.inhalte "
                  f"WHERE id = '{i}';").strip() == "entwurf|-"
    assert "Automatisch eingereicht" not in pg.roh(f"SELECT notiz FROM marketing.kampagnen_plan WHERE id = '{pid}';")


def test_live_einreichen_neue_fassung_waehrend_der_anweisung_wird_nicht_eingereicht(pg, api, monkeypatch):
    """Die engere Luecke: eine zweite Sitzung sperrt den Inhalt, schreibt Fassung 3 und gibt erst frei, waehrend die
    Anweisung des Einreichens schon laeuft (pult_einreichen wartet auf die Sperre und saehe danach Fassung 3). Die
    Anweisung prueft die Fassung, die pult_einreichen eingereicht haette, und faellt als Ganzes."""
    import os
    import subprocess
    import tempfile
    import time
    from spaces.marketing.api import verteiler as v
    i, pid = _kalender_newsletter_bereit(pg, api, monkeypatch, "Brief haertung zwei")
    dok = json.loads(pg.roh(f"SELECT bloecke FROM marketing.inhalt_fassungen WHERE inhalt = '{i}' AND fassung = 2;"))
    fd, name = tempfile.mkstemp(suffix=".sql", prefix="fassung_")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"BEGIN;\nSELECT 1 FROM marketing.inhalte WHERE id = '{i}' FOR UPDATE;\n{_fassung_sql(v, i, 3, dok)}\n"
                "SELECT pg_sleep(3);\nCOMMIT;\n")
    env = {k: w for k, w in os.environ.items() if not k.startswith("PG")}
    try:
        zweite = subprocess.Popen([str(pg.p.psql), "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", str(pg.p.port),
                                   "-U", "postgres", "-d", "postgres", "-X", "-q", "-tA", "-f", name],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  env=env)
        time.sleep(1.0)
        r = api.post("/api/verteiler/arbeiter/kalender/einreichen").json()
        zweite.communicate(timeout=60)
    finally:
        os.unlink(name)
    assert r["ok"] is False and v.FASSUNG_GEWECHSELT.strip() in r["grund"]
    assert pg.roh(f"SELECT max(fassung) FROM marketing.inhalt_fassungen WHERE inhalt = '{i}';").strip() == "3"
    assert pg.roh(f"SELECT status || '|' || coalesce(eingereichte_fassung::text, '-') FROM marketing.inhalte "
                  f"WHERE id = '{i}';").strip() == "entwurf|-"
    assert "Automatisch eingereicht" not in pg.roh(f"SELECT notiz FROM marketing.kampagnen_plan WHERE id = '{pid}';")

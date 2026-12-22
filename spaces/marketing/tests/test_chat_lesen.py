"""Lesewege des Agenten (/api/agent/chat/...): nur lesen, nur die eigene, aktive Firma, gekuerzt statt zu gross.

Ohne echte Datenbank: die DB-Hilfen (sync._db) beantwortet eine Faelschung nach dem SQL, die Lesefunktionen der
Oberflaeche (oberflaeche.daten) sind Faelschungen mit zwei Firmen. Testdaten erfunden.
"""
from __future__ import annotations

import datetime as _dt
import json
import re

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Match

from spaces.marketing.api import chat_lesen, server
from spaces.marketing.api.oberflaeche import daten
from spaces.marketing.api.oberflaeche import werkbank as oberflaeche_werkbank
from spaces.marketing.sync import _db

AGENT = {"X-Agent-Key": "agent-k"}
PULT = {"X-Pult-Key": "pult-k"}

A_KAMPAGNE = "aaaaaaaa-0000-4000-8000-000000000001"
B_KAMPAGNE = "bbbbbbbb-0000-4000-8000-000000000001"
A_INHALT = "aaaaaaaa-0000-4000-8000-000000000002"
B_INHALT = "bbbbbbbb-0000-4000-8000-000000000002"
A_REEL = "aaaaaaaa-0000-4000-8000-000000000003"
A_REEL_ARCHIV = "aaaaaaaa-0000-4000-8000-000000000013"
B_REEL = "bbbbbbbb-0000-4000-8000-000000000003"
A_FOLGE = "aaaaaaaa-0000-4000-8000-000000000004"
B_FOLGE = "bbbbbbbb-0000-4000-8000-000000000004"
A_WERK = "aaaaaaaa-0000-4000-8000-000000000005"
A_WERK_ZWEI = "aaaaaaaa-0000-4000-8000-000000000015"
A_WERK_ENDE = "aaaaaaaa-0000-4000-8000-000000000025"
A_WERK_RUHIG = "aaaaaaaa-0000-4000-8000-000000000035"
A_WERK_GROSS = "aaaaaaaa-0000-4000-8000-000000000045"
A_WERK_OHNE = "aaaaaaaa-0000-4000-8000-000000000055"
A_WERK_ALT = "aaaaaaaa-0000-4000-8000-000000000065"      # gehoert firma-a, steht aber in keiner Liste
B_WERK = "bbbbbbbb-0000-4000-8000-000000000005"

HEUTE = _dt.date.today()


def _tag(n: int) -> str:
    return (HEUTE + _dt.timedelta(days=n)).isoformat()


# ─── Faelschungen ───────────────────────────────────────────────────────


class SqlDB:
    """Antwortet nach dem SQL: Firma aktiv?, Merkzettel, gehoert ein Stueck der Firma?"""

    FIRMEN = {"firma-a": True, "firma-b": True, "firma-ruht": False}
    MERKZETTEL = {
        "firma-a": {"gilt": [{"id": "m1", "text": "Du-Form nur-a", "erstellt_am": "2026-12-01"}],
                    "vorschlaege": [{"id": "m2", "text": "Kurze Saetze nur-a", "erstellt_am": "2026-12-02"},
                                    {"id": "m3", "text": "Keine Emojis nur-a", "erstellt_am": "2026-12-03"}]},
        "firma-b": {"gilt": [{"id": "m9", "text": "Sie-Form firma-b", "erstellt_am": "2026-12-01"}],
                    "vorschlaege": []},
    }
    STUECKE = {
        ("marketing.kampagnen", A_KAMPAGNE): "firma-a", ("marketing.kampagnen", B_KAMPAGNE): "firma-b",
        ("marketing.inhalte", A_INHALT): "firma-a", ("marketing.inhalte", B_INHALT): "firma-b",
        ("marketing.video_auftraege", A_REEL): "firma-a", ("marketing.video_auftraege", B_REEL): "firma-b",
        ("marketing.ton_auftraege", A_FOLGE): "firma-a", ("marketing.ton_auftraege", B_FOLGE): "firma-b",
        ("auftrag.auftraege", A_WERK): "firma-a", ("auftrag.auftraege", A_WERK_ALT): "firma-a",
        ("auftrag.auftraege", B_WERK): "firma-b",
    }

    def __init__(self):
        self.sql: list[str] = []
        self.fehler: Exception | None = None

    def _antwort(self, sql: str) -> list[dict]:
        self.sql.append(sql)
        if self.fehler is not None:
            raise self.fehler
        if "FROM marketing.mandanten" in sql:
            m = re.search(r"id = '([^']*)'", sql).group(1)
            return [{"da": 1}] if self.FIRMEN.get(m) and "aktiv" in sql else []
        if "marketing.chat_merkzettel_lesen(" in sql:
            m = re.search(r"chat_merkzettel_lesen\('([^']*)'\)", sql).group(1)
            return [{"z": self.MERKZETTEL.get(m, {"gilt": [], "vorschlaege": []})}]
        t = re.search(r"FROM (\S+) WHERE id = '([^']*)'::uuid AND mandant = '([^']*)'", sql)
        if t:
            if t.group(1) == "auftrag.auftraege":
                assert "an = 'marketing'" in sql and "art = 'video'" in sql
            return [{"da": 1}] if self.STUECKE.get((t.group(1), t.group(2))) == t.group(3) else []
        raise AssertionError(f"unerwartetes SQL: {sql}")

    def query(self, sql, params=None, container=None, streng=False):
        return self._antwort(sql)

    def one(self, sql, params=None, container=None, streng=False):
        zeilen = self._antwort(sql)
        return zeilen[0] if zeilen else None


def _bloecke(*texte: str) -> dict:
    ids = [f"b{n}" for n in range(len(texte))]
    dok = {"root": {"type": "EmailLayout", "data": {"childrenIds": ids}}}
    for bid, text in zip(ids, texte):
        dok[bid] = {"type": "Text", "data": {"props": {"text": text}}}
    return dok


def _werk_liste(aid, thema, stand="werkbank", werkbank=None, gliederung_stand=None):
    return {"id": aid, "stand": stand, "thema": thema, "titel": None, "angelegt": "2026-12-01",
            "werkbank": werkbank, "gliederung_stand": gliederung_stand, "datei": None}


def _szene(nr, sprechtext, stand="text_wartet"):
    return {"id": f"s{nr}", "auftrag": A_WERK, "nr": nr, "kurz": f"Szene {nr}", "sprechtext": sprechtext,
            "stand": stand, "belege": [], "wuensche": []}


class FalscheDaten:
    """Lesefunktionen der Oberflaeche je Firma; entwurf prueft die Firma nicht (wie das Original)."""

    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.plan_daten = {
            "firma-a": [
                {"id": "p1", "mandant": "firma-a", "datum": _tag(3), "art": "post", "titel": "Vorschlag nur-a",
                 "status": "vorschlag", "notiz": "Notiz", "inhalt": None, "kampagne": None},
                {"id": "p2", "mandant": "firma-a", "datum": _tag(5), "art": "newsletter", "titel": "Geplant nur-a",
                 "status": "geplant", "notiz": "", "inhalt": None, "kampagne": None},
            ],
            "firma-b": [{"id": "p9", "mandant": "firma-b", "datum": _tag(3), "art": "post",
                         "titel": "Vorschlag firma-b", "status": "vorschlag", "notiz": "", "inhalt": None}],
        }
        self.kampagnen_daten = {
            "firma-a": [{"id": A_KAMPAGNE, "mandant": "firma-a", "name": "Fruehling nur-a", "status": "geplant",
                         "von": _tag(1), "bis": _tag(30), "ziel": "Mehr Termine", "zielgruppe": "sales",
                         "filter": {}, "kernbotschaft": "Jetzt", "anlass": "", "kanaele": ["post"], "wunsch": None,
                         "angelegt_von": "betreiber", "erstellt_am": "2026-12-01",
                         "pflichtteil": {"impressum": "geheim"},
                         "beitraege": [{"id": "k1", "kampagne": A_KAMPAGNE, "datum": _tag(2), "art": "post",
                                        "titel": "Beitrag nur-a", "notiz": "", "status": "vorschlag",
                                        "inhalt": None, "inhalt_status": None}]}],
            "firma-b": [{"id": B_KAMPAGNE, "mandant": "firma-b", "name": "Herbst firma-b", "status": "geplant",
                         "von": _tag(1), "bis": _tag(9), "beitraege": []}],
        }
        self.newsletter_daten = {
            "firma-a": [{"id": A_INHALT, "art": "newsletter", "titel": "Dezember nur-a", "status": "entwurf",
                         "erstellt_am": "2026-12-01", "fassungen": 2, "layout": None, "format": "mail",
                         "offene_rueckmeldungen": 0}],
            "firma-b": [{"id": B_INHALT, "art": "newsletter", "titel": "Dezember firma-b", "status": "entwurf",
                         "erstellt_am": "2026-12-01", "fassungen": 1, "layout": None, "format": "mail",
                         "offene_rueckmeldungen": 0}],
        }
        self.entwuerfe = {
            A_INHALT: {"inhalt": {"id": A_INHALT, "mandant": "firma-a", "titel": "Dezember nur-a",
                                  "status": "entwurf", "pflichtteil": {"impressum": "geheim"}},
                       "fassungen": [{"fassung": 2, "felder": {"betreff": "Betreff nur-a"}, "format": "mail",
                                      "bloecke": _bloecke("Hallo nur-a", "Zweiter Absatz"), "seite": None},
                                     {"fassung": 1, "felder": {}, "format": "mail", "bloecke": None, "seite": None}],
                       "rueckmeldungen": [], "alter_weg": None,
                       "pflichtteil": {"impressum": "Impressum", "abmelde_hinweis": "", "vermittlerangaben": ""}},
            B_INHALT: {"inhalt": {"id": B_INHALT, "mandant": "firma-b", "titel": "Dezember firma-b",
                                  "status": "entwurf"},
                       "fassungen": [{"fassung": 1, "felder": {}, "format": "mail",
                                      "bloecke": _bloecke("Hallo firma-b"), "seite": None}],
                       "rueckmeldungen": [], "alter_weg": None, "pflichtteil": {}},
        }
        self.reels_daten = {
            ("firma-a", False): [{"id": A_REEL, "mandant": "firma-a", "art": "bilder", "titel": "Reel nur-a",
                                  "status": "fertig", "befund": "ok", "befund_text": "Alles gut",
                                  "erstellt_am": "2026-12-01", "protokoll": "lang",
                                  "briefing": {"thema": "Winter nur-a", "pflichtteil": {"impressum": "geheim"}}}],
            ("firma-a", True): [{"id": A_REEL_ARCHIV, "mandant": "firma-a", "art": "bilder",
                                 "titel": "Altes Reel nur-a", "status": "fertig", "befund": "",
                                 "befund_text": "", "erstellt_am": "2026-10-01", "briefing": "{\"thema\": \"Alt\"}"}],
            ("firma-b", False): [{"id": B_REEL, "mandant": "firma-b", "titel": "Reel firma-b", "status": "fertig",
                                  "befund": "", "befund_text": "", "erstellt_am": "2026-12-01", "briefing": {}}],
            ("firma-b", True): [],
        }
        self.podcast_daten = {
            "firma-a": [{"id": A_FOLGE, "mandant": "firma-a", "titel": "Folge nur-a", "sprache": "de",
                         "status": "fertig", "dauer_s": 120, "befund": "ok", "erstellt_am": "2026-12-01",
                         "skript": [{"sprecher": "Moderation", "text": "Willkommen nur-a"}]}],
            "firma-b": [{"id": B_FOLGE, "mandant": "firma-b", "titel": "Folge firma-b", "status": "fertig",
                         "dauer_s": 60, "befund": "", "skript": []}],
        }
        self.werke_daten = {
            "firma-a": [
                _werk_liste(A_WERK, "Werk nur-a", werkbank={"je_stand": {"text_wartet": 2, "clip_wartet": 1}},
                            gliederung_stand="text_wartet"),
                _werk_liste(A_WERK_ZWEI, "Altes Zaehlen nur-a", werkbank={"wartet": 3}),
                _werk_liste(A_WERK_ENDE, "Beendet nur-a", stand="fehler",
                            werkbank={"je_stand": {"text_wartet": 5}}),
                _werk_liste(A_WERK_RUHIG, "Ruhig nur-a", werkbank={"je_stand": {"fertig": 4}}),
                _werk_liste("keine-uuid", "Kaputt nur-a", werkbank={"wartet": 7}),
            ],
            "firma-b": [_werk_liste(B_WERK, "Werk firma-b", werkbank={"wartet": 2})],
        }
        self.uebergaben_daten = {
            "firma-a": {"uebergaben": [{"id": "u1", "thema": "Konzept nur-a", "minuten": "4", "hook": "Hook",
                                        "firma_fehlt": False}], "ohne_firma": 1, "nicht_eingerichtet": 0},
            "firma-b": {"uebergaben": [{"id": "u9", "thema": "Konzept firma-b"}], "ohne_firma": 0,
                        "nicht_eingerichtet": 0},
        }
        self.werke_einzeln = {
            ("firma-a", A_WERK): {
                "werk": {"auftrag": A_WERK, "mandant": "firma-a", "eingabe": {"thema": "Werk nur-a"},
                         "gliederung_stand": "text_wartet", "gliederung": {"stufen": ["Einstieg", "Schluss"]},
                         "szenen": [_szene(1, "Erster Text nur-a"), _szene(2, "Zweiter Text", "fertig")]},
                "stand": "werkbank", "werkbank": {"wartet": 2}, "gliederung_kennung": "wb-aaaaaaaaaa",
                "kennungen": {"1": "wb-bbbbbbbbbb"}},
            ("firma-a", A_WERK_GROSS): {
                "werk": {"auftrag": A_WERK_GROSS, "mandant": "firma-a", "eingabe": {"thema": "Gross"},
                         "gliederung_stand": "text_ok", "gliederung": {"stufen": ["Teil"]},
                         "szenen": [_szene(n, ("Langer Sprechtext nur-a " * 160)[:3500]) for n in range(1, 41)]},
                "stand": "werkbank", "werkbank": {}, "gliederung_kennung": None, "kennungen": {}},
        }

    def plan(self, mandant, von, bis):
        self.aufrufe.append(("plan", mandant, von, bis))
        return [e for e in self.plan_daten.get(mandant, []) if von <= e["datum"] <= bis]

    def kampagnen(self, mandant):
        self.aufrufe.append(("kampagnen", mandant))
        return self.kampagnen_daten.get(mandant, [])

    def kampagne(self, mandant, kid):
        self.aufrufe.append(("kampagne", mandant, kid))
        return next((k for k in self.kampagnen_daten.get(mandant, []) if k["id"] == kid), None)

    def newsletter(self, mandant):
        self.aufrufe.append(("newsletter", mandant))
        return self.newsletter_daten.get(mandant, [])

    def entwurf(self, iid):
        self.aufrufe.append(("entwurf", iid))
        if iid not in self.entwuerfe:
            raise daten.DatenFehler("abgelehnt", "Unbekannter Inhalt")
        return self.entwuerfe[iid]

    def reels(self, mandant, archiv):
        self.aufrufe.append(("reels", mandant, archiv))
        return self.reels_daten.get((mandant, archiv), [])

    def podcast(self, mandant):
        self.aufrufe.append(("podcast", mandant))
        return self.podcast_daten.get(mandant, [])

    def werke(self, mandant):
        self.aufrufe.append(("werke", mandant))
        return self.werke_daten.get(mandant, [])

    def uebergaben(self, mandant):
        self.aufrufe.append(("uebergaben", mandant))
        return self.uebergaben_daten.get(mandant, {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 0})

    def werk(self, mandant, aid):
        self.aufrufe.append(("werk", mandant, aid))
        if (mandant, aid) == ("firma-a", A_WERK_OHNE):
            raise daten.DatenFehler("abgelehnt", "Der Auftrag hat noch kein Werk")
        if (mandant, aid) not in self.werke_einzeln:
            raise daten.DatenFehler("abgelehnt", "Unbekannter Auftrag")
        return self.werke_einzeln[(mandant, aid)]


LESEN = ("plan", "kampagnen", "kampagne", "newsletter", "entwurf", "reels", "podcast", "werke", "uebergaben", "werk")


def _psql_verboten(*args, **kwargs):
    raise AssertionError("kein echter psql-Aufruf im Test")


@pytest.fixture
def umg(monkeypatch):
    db, fake = SqlDB(), FalscheDaten()
    monkeypatch.setattr(_db, "query_via_docker", db.query)
    monkeypatch.setattr(_db, "query_one", db.one)
    monkeypatch.setattr(_db, "_run_psql", _psql_verboten)
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    monkeypatch.setenv("MARKETING_AGENT_KEY", "agent-k")
    monkeypatch.setattr(server, "API_KEY", "")     # PC: kein globaler Schluessel, Agent-Weg mit eigenem Schluessel
    for name in LESEN:
        monkeypatch.setattr(daten, name, getattr(fake, name))
    return db, fake, TestClient(server.app)


def _get(c, pfad, firma="firma-a", headers=AGENT, **params):
    return c.get(f"/api/agent/chat{pfad}", params={"firma": firma, **params}, headers=headers)


LISTEN = ["/plan", "/kampagnen", "/newsletter", "/reels", "/podcast", "/werkbank", "/wartet", "/merkzettel"]
A_STUECKE = [f"/kampagnen/{A_KAMPAGNE}", f"/newsletter/{A_INHALT}", f"/reels/{A_REEL}", f"/podcast/{A_FOLGE}",
             f"/werkbank/{A_WERK}"]
ALLE = LISTEN + A_STUECKE


# ─── Schluessel und Firma ───────────────────────────────────────────────


@pytest.mark.parametrize("pfad", ALLE)
def test_ohne_agent_schluessel_401(umg, pfad):
    db, fake, c = umg
    assert _get(c, pfad, headers={}).status_code == 401
    assert _get(c, pfad, headers={"X-Agent-Key": "falsch"}).status_code == 401
    assert _get(c, pfad, headers=PULT).status_code == 401           # Pult-Schluessel ist kein Agent-Schluessel
    assert db.sql == [] and fake.aufrufe == []


@pytest.mark.parametrize("pfad", ALLE)
def test_inaktive_firma_404(umg, pfad):
    db, fake, c = umg
    r = _get(c, pfad, firma="firma-ruht")
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannte Firma"
    assert fake.aufrufe == []
    assert any("FROM marketing.mandanten" in s and "'firma-ruht'" in s and "aktiv" in s for s in db.sql)


@pytest.mark.parametrize("pfad", ALLE)
def test_unbekannte_firma_404(umg, pfad):
    db, fake, c = umg
    assert _get(c, pfad, firma="gibtsnicht").status_code == 404
    assert fake.aufrufe == []


def test_firma_pflicht_und_format_422_ohne_sql(umg):
    db, fake, c = umg
    assert c.get("/api/agent/chat/plan", headers=AGENT).status_code == 422
    assert _get(c, "/plan", firma="GROSS").status_code == 422
    assert _get(c, "/plan", firma="a'b").status_code == 422
    assert db.sql == [] and fake.aufrufe == []


def test_db_weg_503(umg):
    db, fake, c = umg
    db.fehler = RuntimeError("db weg")
    assert _get(c, "/plan").status_code == 503
    assert fake.aufrufe == []


# ─── nur die eigene Firma ───────────────────────────────────────────────


@pytest.mark.parametrize("pfad", LISTEN)
def test_liste_nur_eigene_firma(umg, pfad):
    db, fake, c = umg
    r = _get(c, pfad)
    assert r.status_code == 200, r.text
    daten_text = json.dumps(r.json(), ensure_ascii=False)
    assert "firma-b" not in daten_text
    assert "nur-a" in daten_text                       # nicht leer: die eigene Firma kommt an
    assert all(a[1] == "firma-a" for a in fake.aufrufe)


@pytest.mark.parametrize("pfad", [f"/kampagnen/{B_KAMPAGNE}", f"/newsletter/{B_INHALT}", f"/werkbank/{B_WERK}",
                                  f"/reels/{B_REEL}", f"/podcast/{B_FOLGE}"])
def test_stueck_fremder_firma_404(umg, pfad):
    db, fake, c = umg
    r = _get(c, pfad)
    assert r.status_code == 404, r.text
    assert "firma-b" not in r.text
    assert ("entwurf", B_INHALT) not in fake.aufrufe   # fremder Entwurf wird gar nicht erst gelesen


@pytest.mark.parametrize("pfad", A_STUECKE)
def test_stueck_eigener_firma_200(umg, pfad):
    db, fake, c = umg
    r = _get(c, pfad)
    assert r.status_code == 200, r.text
    assert "nur-a" in r.text and r.json()["gekuerzt"] is False


@pytest.mark.parametrize("pfad", ["/kampagnen/kein-uuid", "/newsletter/kein-uuid", "/reels/kein-uuid",
                                  "/podcast/kein-uuid", "/werkbank/kein-uuid"])
def test_ungueltige_kennung_404_ohne_sql(umg, pfad):
    db, fake, c = umg
    assert _get(c, pfad).status_code == 404
    assert db.sql == [] and fake.aufrufe == []


def test_reel_aus_dem_archiv_und_nicht_unter_den_letzten(umg):
    db, fake, c = umg
    r = _get(c, f"/reels/{A_REEL_ARCHIV}")
    assert r.status_code == 200
    reel = r.json()["reel"]
    assert reel["id"] == A_REEL_ARCHIV and reel["briefing"] == {"thema": "Alt"}
    assert ("reels", "firma-a", False) in fake.aufrufe and ("reels", "firma-a", True) in fake.aufrufe
    r = _get(c, f"/reels/{B_REEL}")
    assert r.status_code == 404 and "nicht unter den letzten Reels" in r.json()["detail"]


def test_reel_mit_briefing_und_befund(umg):
    db, fake, c = umg
    reel = _get(c, f"/reels/{A_REEL}").json()["reel"]
    assert reel["briefing"] == {"thema": "Winter nur-a"} and reel["befund"] == "ok"
    assert reel["befund_text"] == "Alles gut" and "protokoll" not in reel and "mandant" not in reel


def test_folge_mit_skript(umg):
    db, fake, c = umg
    folge = _get(c, f"/podcast/{A_FOLGE}").json()["folge"]
    assert folge["skript"] == [{"sprecher": "Moderation", "text": "Willkommen nur-a"}] and folge["dauer_s"] == 120


def test_kampagne_mit_beitraegen(umg):
    db, fake, c = umg
    k = _get(c, f"/kampagnen/{A_KAMPAGNE}").json()["kampagne"]
    assert k["name"] == "Fruehling nur-a" and "mandant" not in k
    assert k["beitraege"][0]["titel"] == "Beitrag nur-a"


def test_kampagnen_liste_zaehlt_beitraege(umg):
    db, fake, c = umg
    d = _get(c, "/kampagnen").json()
    assert d["kampagnen"] == [{"id": A_KAMPAGNE, "name": "Fruehling nur-a", "status": "geplant",
                               "zeitraum": {"von": _tag(1), "bis": _tag(30)}, "beitraege": 1}]


def test_newsletter_liste_und_entwurf(umg):
    db, fake, c = umg
    d = _get(c, "/newsletter").json()
    assert d["newsletter"] == [{"id": A_INHALT, "titel": "Dezember nur-a", "status": "entwurf",
                                "erstellt_am": "2026-12-01", "fassung": 2}]
    n = _get(c, f"/newsletter/{A_INHALT}").json()["newsletter"]
    assert n["titel"] == "Dezember nur-a" and n["status"] == "entwurf" and n["fassung"] == 2
    assert n["betreff"] == "Betreff nur-a" and n["texte"] == ["Hallo nur-a", "Zweiter Absatz"]


def test_collage_texte(umg):
    db, fake, c = umg
    fake.entwuerfe[A_INHALT]["fassungen"][0].update(bloecke=None, format="seite", seite={
        "version": 1, "ebenen": [{"id": "t", "art": "text", "text": "Titel nur-a"}, {"id": "b", "art": "bild"},
                                 {"id": "k", "art": "knopf", "text": "Mehr", "link": "https://example.com"}]})
    n = _get(c, f"/newsletter/{A_INHALT}").json()["newsletter"]
    assert n["texte"] == ["Titel nur-a", "Mehr"]


def test_plan_tage_und_eintraege(umg):
    db, fake, c = umg
    d = _get(c, "/plan").json()
    assert ("plan", "firma-a", HEUTE.isoformat(), _tag(60)) in fake.aufrufe
    assert d["eintraege"][0] == {"datum": _tag(3), "art": "post", "titel": "Vorschlag nur-a",
                                 "status": "vorschlag", "notiz": "Notiz"}
    _get(c, "/plan", tage=7)
    assert ("plan", "firma-a", HEUTE.isoformat(), _tag(7)) in fake.aufrufe
    n = len(fake.aufrufe)
    assert _get(c, "/plan", tage=0).status_code == 422
    assert _get(c, "/plan", tage=121).status_code == 422
    assert len(fake.aufrufe) == n


def test_werkbank_liste_mit_uebergaben(umg):
    db, fake, c = umg
    d = _get(c, "/werkbank").json()
    ids = [w["id"] for w in d["werke"]]
    assert ids == [A_WERK, A_WERK_ZWEI, A_WERK_ENDE, A_WERK_RUHIG]         # nur gueltige Kennungen
    assert d["werke"][0] == {"id": A_WERK, "thema": "Werk nur-a", "stand": "werkbank", "wartet": 4}
    assert d["werke"][2]["wartet"] == 0                                      # beendet: nichts zu entscheiden
    assert d["uebergaben"][0]["thema"] == "Konzept nur-a" and "firma_fehlt" not in d["uebergaben"][0]


def test_uebergaben_nur_bekannte_felder(umg):
    """Erlaubnisliste statt Sperrliste: eine Spalte, die Sales spaeter dazunimmt (etwa Kontaktdaten), geht nicht
    ungefragt an das Modell. Bleiben: die Felder der Werkbank-Karte und die Konzepttexte."""
    db, fake, c = umg
    fake.uebergaben_daten["firma-a"]["uebergaben"] = [{
        "id": "u1", "erstellt_am": "2026-12-09T10:00:00Z", "alter_s": 120, "thema": "Konzept nur-a", "minuten": "4",
        "stufen": 3, "szenen": 9, "zielgruppe": "Z", "hook": "Hook", "kernaussage": "K", "abschluss": "A",
        "fehler": None, "schon_uebergeben": False, "firma_fehlt": False, "mandant": "firma-a", "firma": "firma-a",
        "kontakt_email": "neu@example.invalid", "telefon": "0000"}]
    u = _get(c, "/werkbank").json()["uebergaben"]
    assert u == [{"id": "u1", "alter_s": 120, "thema": "Konzept nur-a", "minuten": "4", "stufen": 3, "szenen": 9,
                  "zielgruppe": "Z", "hook": "Hook", "kernaussage": "K", "abschluss": "A", "fehler": None,
                  "schon_uebergeben": False}]


def test_werk_mit_gliederung_szenen_und_vorschlag(umg):
    db, fake, c = umg
    w = _get(c, f"/werkbank/{A_WERK}").json()["werk"]
    assert w["id"] == A_WERK and w["thema"] == "Werk nur-a" and w["stand"] == "werkbank"
    assert w["gliederung"] == {"stufen": ["Einstieg", "Schluss"]} and w["gliederung_vorschlag"] == "wb-aaaaaaaaaa"
    assert w["szenen"] == [
        {"nr": 1, "kurz": "Szene 1", "sprechtext": "Erster Text nur-a", "stand": "text_wartet",
         "vorschlag": "wb-bbbbbbbbbb", "wunsch_entwurf": None, "ton_vorgemerkt": False, "fassung": None},
        {"nr": 2, "kurz": "Szene 2", "sprechtext": "Zweiter Text", "stand": "fertig", "vorschlag": None,
         "wunsch_entwurf": None, "ton_vorgemerkt": False, "fassung": None}]


def test_werk_mit_vorgemerktem_und_stand_des_videos(umg):
    """Migration 118: was an den Szenen vorgemerkt ist, dazu gesendet und die Fassung des Videos."""
    db, fake, c = umg
    antwort = fake.werke_einzeln[("firma-a", A_WERK)]
    antwort["gesendet"] = True
    antwort["werk"]["video_fassung"] = 4
    eins, zwei = antwort["werk"]["szenen"]
    eins.update(wunsch_entwurf="Kürzer\r\nDirekter", fassung=3, ton_vorgemerkt=False)
    zwei.update(wunsch_entwurf=None, fassung=1, ton_vorgemerkt=True)
    w = _get(c, f"/werkbank/{A_WERK}").json()["werk"]
    assert [(s["wunsch_entwurf"], s["fassung"], s["ton_vorgemerkt"]) for s in w["szenen"]] == [
        ("Kürzer\nDirekter", 3, False), (None, 1, True)]
    assert w["gesendet"] is True and w["video_fassung"] == 4


@pytest.mark.parametrize("staende, in_arbeit", [
    (("fertig", "clip_wartet"), False), (("fertig", "fertig"), False), (("fertig", "geplant"), True),
    (("text_wartet", "fertig"), True), (("text_ok", "clip_wartet"), True), (("wird_erzeugt", "fertig"), True)])
def test_werk_in_arbeit(umg, staende, in_arbeit):
    db, fake, c = umg
    for s, stand in zip(fake.werke_einzeln[("firma-a", A_WERK)]["werk"]["szenen"], staende):
        s["stand"] = stand
    assert _get(c, f"/werkbank/{A_WERK}").json()["werk"]["in_arbeit"] is in_arbeit


def test_ohne_118_fehlt_nur_das_neue(umg):
    """Ohne die Spalte ton_vorgemerkt liest der Chat weiter; der Vermerk ist dann einfach nicht gesetzt."""
    db, fake, c = umg
    szenen = fake.werke_einzeln[("firma-a", A_WERK)]["werk"]["szenen"]
    szenen[0]["wunsch_entwurf"] = "Kürzer"
    assert all("ton_vorgemerkt" not in s for s in szenen)
    r = _get(c, f"/werkbank/{A_WERK}")
    assert r.status_code == 200
    w = r.json()["werk"]
    assert [s["ton_vorgemerkt"] for s in w["szenen"]] == [False, False] and w["gesendet"] is False
    assert w["szenen"][0]["wunsch_entwurf"] == "Kürzer" and w["szenen"][0]["sprechtext"] == "Erster Text nur-a"


def test_werk_ohne_werk_404_mit_grund(umg):
    db, fake, c = umg
    r = _get(c, f"/werkbank/{A_WERK_OHNE}")
    assert r.status_code == 404 and r.json()["detail"] == "Der Auftrag hat noch kein Werk"


# ─── Kuerzen ────────────────────────────────────────────────────────────


def test_werk_mit_40_langen_szenen_wird_gekuerzt(umg):
    db, fake, c = umg
    r = _get(c, f"/werkbank/{A_WERK_GROSS}")
    assert r.status_code == 200
    d = r.json()
    assert d["gekuerzt"] is True and len(json.dumps(d, ensure_ascii=False)) <= 40_000
    assert len(d["werk"]["szenen"]) == 40                  # gekuerzt wird der Text, die Szenen bleiben


def test_video_lesen_kuerzt_den_entwurf_nie(umg):
    """Der Chat ersetzt nur, was er ganz kennt: jeder Entwurf kommt ganz an, auch wenn sonst alles gekuerzt wird."""
    db, fake, c = umg
    szenen = fake.werke_einzeln[("firma-a", A_WERK_GROSS)]["werk"]["szenen"]
    entwuerfe = [f"{s['nr']:02d}" + "ß" * 1997 + "!" for s in szenen]
    for s, text in zip(szenen, entwuerfe):
        s["wunsch_entwurf"] = text
    d = _get(c, f"/werkbank/{A_WERK_GROSS}").json()
    assert d["gekuerzt"] is True and all(len(s["sprechtext"]) < 3500 for s in d["werk"]["szenen"])
    assert [s["wunsch_entwurf"] for s in d["werk"]["szenen"]] == entwuerfe


def test_kuerzen_grenzen():
    kurz = chat_lesen._kuerzen({"a": "x" * 10, "b": list(range(10))})
    assert kurz == {"a": "x" * 10, "b": list(range(10)), "gekuerzt": False}
    lang = chat_lesen._kuerzen({"a": "x" * 5000, "b": list(range(60))})
    assert lang["gekuerzt"] is True and len(lang["a"]) == 4000 and lang["a"].endswith("…")
    assert lang["b"] == list(range(50))
    tief = chat_lesen._kuerzen({"liste": [{"text": "y" * 4500}]})
    assert tief["gekuerzt"] is True and len(tief["liste"][0]["text"]) == 4000
    riesig = chat_lesen._kuerzen({"liste": [{"text": "z" * 3000, "nr": n} for n in range(50)]})
    assert riesig["gekuerzt"] is True and len(json.dumps(riesig, ensure_ascii=False)) <= 40_000


def test_pflichtteil_nie_in_der_antwort(umg):
    db, fake, c = umg
    for pfad in ALLE + [f"/reels/{A_REEL}"]:
        r = _get(c, pfad)
        assert r.status_code == 200 and "pflichtteil" not in r.text and "geheim" not in r.text, pfad
    weg = chat_lesen._kuerzen({"pflichtteil": 1, "a": {"pflichtteil": {"x": 1}, "b": [{"pflichtteil": 2, "c": 3}]}})
    assert weg == {"a": {"b": [{"c": 3}]}, "gekuerzt": False}


# ─── Was wartet ─────────────────────────────────────────────────────────


def test_wartet_zaehlt_wie_die_seite(umg):
    db, fake, c = umg
    d = _get(c, "/wartet").json()
    werke = {w["id"]: w for w in fake.werke_daten["firma-a"]}
    assert oberflaeche_werkbank.wartet_zahl(werke[A_WERK]) == 4
    assert oberflaeche_werkbank.wartet_zahl(werke[A_WERK_ENDE]) == 5     # die Seite zeigt bei "fehler" trotzdem 0
    assert d["werkbank"] == [
        {"werk": A_WERK, "thema": "Werk nur-a", "wartet": oberflaeche_werkbank.wartet_zahl(werke[A_WERK])},
        {"werk": A_WERK_ZWEI, "thema": "Altes Zaehlen nur-a",
         "wartet": oberflaeche_werkbank.wartet_zahl(werke[A_WERK_ZWEI])}]
    assert d["plan"] == [{"datum": _tag(3), "art": "post", "titel": "Vorschlag nur-a", "status": "vorschlag",
                          "notiz": "Notiz"}]
    assert ("plan", "firma-a", HEUTE.isoformat(), _tag(60)) in fake.aufrufe
    assert d["uebergaben"] == 1 and d["merkzettel_vorschlaege"] == 2 and d["gekuerzt"] is False


def test_merkzettel(umg):
    db, fake, c = umg
    d = _get(c, "/merkzettel").json()
    assert d["gilt"] == SqlDB.MERKZETTEL["firma-a"]["gilt"]
    assert d["vorschlaege"] == SqlDB.MERKZETTEL["firma-a"]["vorschlaege"]
    assert "SELECT marketing.chat_merkzettel_lesen('firma-a') AS z" in db.sql


# ─── DatenFehler ────────────────────────────────────────────────────────


@pytest.mark.parametrize("fehler,code", [
    (daten.DatenFehler("abgelehnt", "Unbekannter Auftrag"), 404),
    (daten.DatenFehler("abgelehnt", "404: nicht da"), 404),
    (daten.DatenFehler("abgelehnt", "limit muss zwischen 1 und 100 liegen"), 422),
    (daten.DatenFehler("nicht_verbunden"), 503),
    (daten.DatenFehler("nicht_erreichbar"), 502),
])
def test_daten_fehler_wird_zu_http(umg, monkeypatch, fehler, code):
    db, fake, c = umg

    def wirft(*args):
        raise fehler
    monkeypatch.setattr(daten, "kampagnen", wirft)
    r = _get(c, "/kampagnen")
    assert r.status_code == code
    if code in (404, 422):
        assert r.json()["detail"] == fehler.grund


# ─── stueck_gehoert (fuer Task 5) ───────────────────────────────────────


def test_stueck_gehoert(umg):
    db, fake, c = umg
    assert chat_lesen.stueck_gehoert("firma-a", {"werk": B_WERK}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"werk": A_WERK_ALT}) is True     # auch ausserhalb jeder Liste
    assert chat_lesen.stueck_gehoert("firma-a", {"monat": "2027-01"}) is True
    assert chat_lesen.stueck_gehoert("firma-a", {"kampagne": A_KAMPAGNE}) is True
    assert chat_lesen.stueck_gehoert("firma-a", {"kampagne": B_KAMPAGNE}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"inhalt": A_INHALT}) is True
    assert chat_lesen.stueck_gehoert("firma-b", {"inhalt": A_INHALT}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"video": A_REEL}) is True
    assert chat_lesen.stueck_gehoert("firma-a", {"video": B_REEL}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"folge": A_FOLGE}) is True
    assert chat_lesen.stueck_gehoert("firma-a", {"folge": B_FOLGE}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"bereich": "plan"}) is True       # kein Stueck genannt
    assert fake.aufrufe == []                                                       # nur die Lesart, keine Listen


def test_stueck_gehoert_ungueltig_ohne_sql(umg):
    db, fake, c = umg
    assert chat_lesen.stueck_gehoert("firma-a", {"werk": "kein-uuid"}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"werk": 5}) is False
    assert chat_lesen.stueck_gehoert("firma-a", {"werk": A_WERK, "kampagne": "x'; DROP"}) is False
    assert chat_lesen.stueck_gehoert("GROSS'", {"werk": A_WERK}) is False
    assert chat_lesen.stueck_gehoert("firma-a", "kein dict") is False
    assert chat_lesen.stueck_gehoert("firma-a", {"monat": "Januar"}) is False
    assert db.sql == []


# ─── Router ─────────────────────────────────────────────────────────────


def _erster_treffer(app, pfad: str):
    scope = {"type": "http", "method": "GET", "path": pfad, "root_path": "", "query_string": b"", "headers": []}
    for route in app.routes:
        treffer, _ = route.matches(scope)
        if treffer == Match.FULL:
            return route
    return None


@pytest.mark.parametrize("pfad", ALLE)
def test_jeder_weg_trifft_dieses_modul(pfad):
    route = _erster_treffer(server.app, f"/api/agent/chat{pfad}")
    assert route is not None and route.endpoint.__module__ == chat_lesen.__name__, (pfad, route)
    assert "GET" in route.methods and route.methods <= {"GET", "HEAD"}

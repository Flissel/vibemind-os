"""Rueckweg des fertigen Videos nach Rowboat: Durchgang mit Fake-DB und Fake-RPC.

Ohne Netz, ohne Datenbank, ohne echtes Rowboat. Der Merker liegt in tmp_path.
"""
import json
import logging
import os

import pytest

from spaces.marketing.workers import konzept_lesen
from spaces.marketing.workers import video_rueckweg as vr
from spaces.marketing.workers.video_rueckweg import Fertig, notiz_pfad, notiz_text

MANDANT = "11111111-2222-4333-8444-555555555555"
FREMD = "99999999-2222-4333-8444-555555555555"
URL = "https://anzeige.example.test"
AID = "50bbaab3-1111-4222-8333-444455556666"
AID2 = "7c0ffee0-1111-4222-8333-444455556666"
NAME = "Technologie Probe LiteLLM kurz"

BLOCK = """
{
  "art": "videokonzept",
  "titel": "Probe",
  "bezuege": ["[[Marke/Marke]]"],
  "video": {"thema": "Technologie Probe", "auftrag": "50bbaab3", "minuten": 3,
            "stufen": [{"name": "A", "szenen": []}]}
}
"""


def seite(block=BLOCK):
    return ("<!DOCTYPE html>\n<html lang=\"de\"><head><meta charset=\"utf-8\"><title>Konzept</title>\n"
            f'<script id="rowboat-konzept" type="application/json">{block}</script>\n'
            "</head>\n<body>\n<h1>Konzept</h1>\n<p>Text</p>\n</body>\n</html>\n")


OHNE_BLOCK = "<!DOCTYPE html>\n<html><head><title>x</title></head>\n<body>\n<p>frei</p>\n</body>\n</html>\n"


def kpfad(name=NAME):
    return f"knowledge/Konzepte/{name}.html"


def zeile(auftrag=AID, name=NAME, fassung=1, ts=1_765_814_700.0, mandant=MANDANT, **kw):
    z = {"id": auftrag, "mandant": mandant, "konzept_pfad": kpfad(name),
         "datei": f"wb-{auftrag[:8]}-video-f{fassung}.mp4", "fassung": fassung, "dauer_s": 187.4,
         "angelegt_ts": ts, "fertig_um": "15.12.2026 17:05"}
    z.update(kw)
    return z


def fertig_aus(z):
    return Fertig(auftrag_id=z["id"], konzept_pfad=z["konzept_pfad"], datei=z["datei"], fassung=z["fassung"],
                  dauer_s=z["dauer_s"], fertig_um=z["fertig_um"], angelegt_ts=z["angelegt_ts"])


class FakeDB:
    def __init__(self, zeilen=None, fehler=None):
        self.zeilen = list(zeilen or [])
        self.fehler = fehler
        self.aufrufe = []

    def query_via_docker(self, sql, params=None, container=None, streng=False):
        self.aufrufe.append((sql, params, streng))
        if self.fehler is not None:
            raise self.fehler
        return [dict(z) for z in self.zeilen]


class FakeRPC:
    """Rowboat-Arbeitsordner im Speicher: readFile/writeFile mit Etag; Fehler gezielt je (kanal, pfad)."""

    def __init__(self, dateien=None):
        self.dateien = {}
        self.zaehler = 0
        for p, text in (dateien or {}).items():
            self._setzen(p, text)
        self.aufrufe = []
        self.wirft = set()        # {(kanal, pfad)}

    def _setzen(self, p, text):
        self.zaehler += 1
        self.dateien[p] = (text, f"etag-{self.zaehler}")

    def __call__(self, kanal, body):
        self.aufrufe.append((kanal, json.loads(json.dumps(body))))
        p = body["path"]
        if (kanal, p) in self.wirft:
            raise RuntimeError("HTTP 409")
        if kanal == "workspace:readFile":
            if p not in self.dateien:
                raise RuntimeError("HTTP 404")
            text, etag = self.dateien[p]
            return {"path": p, "encoding": "utf8", "data": text, "stat": {}, "etag": etag}
        if kanal == "workspace:writeFile":
            opts = body.get("opts") or {}
            if "expectedEtag" in opts and (p not in self.dateien or self.dateien[p][1] != opts["expectedEtag"]):
                raise RuntimeError("HTTP 409")
            self._setzen(p, body["data"])
            return {"path": p, "stat": {}, "etag": self.dateien[p][1]}
        raise AssertionError(f"unerwarteter Kanal {kanal}")

    def kanaele(self):
        return [(k, b["path"]) for k, b in self.aufrufe]

    def schreiben(self):
        return [(b["path"], b) for k, b in self.aufrufe if k == "workspace:writeFile"]


def merker_lesen(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def lauf(db, rpc, merker, mandant=MANDANT, url=URL):
    return vr.rueckweg_durchgang(db, rpc, str(merker), url, mandant)


NULL = {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 0}


# --- fertige_lesen ---------------------------------------------------------------------------------------

def test_fertige_lesen_sql_und_parameter():
    db = FakeDB([zeile()])
    fertige = vr.fertige_lesen(db, MANDANT)
    assert fertige == [fertig_aus(zeile())]
    (sql, params, streng), = db.aufrufe
    assert streng is True
    assert params == {"mandant": MANDANT}
    assert sql.lstrip().upper().startswith("SELECT")
    assert not sql.rstrip().endswith(";")
    assert sql.count(";") == 0
    for teil in ("%(mandant)s", "a.mandant::text", "a.art = 'video'", "auftrag.auftraege a",
                 "marketing.video_werke w", "w.auftrag = a.id", "knowledge/Konzepte/", "ergebnis ? 'datei'",
                 "interval '14 days'", "Europe/Berlin", "DD.MM.YYYY HH24:MI", "epoch from a.angelegt",
                 "now() AT TIME ZONE 'Europe/Berlin'"):
        assert teil in sql, teil
    assert "w.geaendert" not in sql            # geaendert springt auch bei Nacharbeit, Aufrufzaehler, Hinweisen
    for verboten in ("INSERT", "UPDATE", "DELETE"):
        assert verboten not in sql.upper()


def test_fertige_lesen_filtert_mandant_in_python():
    db = FakeDB([zeile(mandant=FREMD), zeile(auftrag=AID2, mandant=None), zeile(auftrag=AID2, name="B")])
    assert [f.konzept_pfad for f in vr.fertige_lesen(db, MANDANT)] == [kpfad("B")]


@pytest.mark.parametrize("aenderung", [
    {"datei": None}, {"datei": ""}, {"datei": 5},
    {"fassung": None}, {"fassung": "1"}, {"fassung": True}, {"fassung": 0}, {"fassung": 1.5},
    {"dauer_s": None}, {"dauer_s": "187"}, {"dauer_s": True}, {"dauer_s": float("nan")}, {"dauer_s": -1},
    {"angelegt_ts": None}, {"angelegt_ts": "x"}, {"fertig_um": None}, {"id": None}, {"id": ""},
    {"konzept_pfad": None},
])
def test_fertige_lesen_ueberspringt_kaputte_zeilen(aenderung):
    db = FakeDB([zeile(**aenderung), zeile(auftrag=AID2, name="Gut")])
    assert [f.auftrag_id for f in vr.fertige_lesen(db, MANDANT)] == [AID2]


def test_fertige_lesen_ganzzahlige_fassung_als_float():
    f, = vr.fertige_lesen(FakeDB([zeile(fassung=2.0, dauer_s=60)]), MANDANT)
    assert f.fassung == 2 and isinstance(f.fassung, int)
    assert f.dauer_s == 60.0


# --- Durchgang: Grundfall ----------------------------------------------------------------------------------

def test_neuer_auftrag_notiz_und_konzept_dann_ruhe(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    etag_vorher = rpc.dateien[kpfad()][1]

    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}

    npfad = notiz_pfad(NAME)
    assert rpc.kanaele() == [("workspace:writeFile", npfad), ("workspace:readFile", kpfad()),
                             ("workspace:writeFile", kpfad())]
    _, notiz_body = rpc.aufrufe[0]
    assert notiz_body["data"] == notiz_text(fertig_aus(zeile()), NAME, URL)
    assert notiz_body["opts"] == {"encoding": "utf8", "atomic": True}
    _, konzept_body = rpc.aufrufe[2]
    assert konzept_body["opts"] == {"encoding": "utf8", "atomic": True, "expectedEtag": etag_vorher}
    assert konzept_body["data"] == vr.konzept_ergaenzen(seite(), NAME, fertig_aus(zeile()))
    daten, fehler = konzept_lesen.lesen(rpc.dateien[kpfad()][0])
    assert fehler is None and f"[[Konzepte/{NAME} – Video]]" in daten["bezuege"]
    assert merker_lesen(merker) == {npfad: {"auftrag": AID, "fassung": 1, "konzept": True, "versuche": 0}}

    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL
    assert rpc.aufrufe == []


def test_zweiter_durchgang_speichert_merker_nicht_neu(tmp_path, monkeypatch):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    lauf(db, rpc, merker)
    ersetzt = []
    echt = os.replace
    monkeypatch.setattr(vr.os, "replace", lambda a, b: (ersetzt.append((a, b)), echt(a, b)))
    lauf(db, rpc, merker)
    assert ersetzt == []


# --- Fassungen und juengster Auftrag -----------------------------------------------------------------------

def test_neue_fassung_desselben_auftrags_schreibt_beides_neu(tmp_path):
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    lauf(FakeDB([zeile(fassung=1)]), rpc, merker)
    rpc.aufrufe.clear()

    z2 = zeile(fassung=2)                        # derselbe Auftrag: gleiches angelegt
    assert lauf(FakeDB([z2]), rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert rpc.aufrufe[0][1]["data"] == notiz_text(fertig_aus(z2), NAME, URL)
    konzept = rpc.dateien[kpfad()][0]
    assert konzept.count('id="rowboat-video-rueckweg"') == 1
    assert "Fassung 2" in konzept and "Fassung 1" not in konzept
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID, "fassung": 2, "konzept": True, "versuche": 0}


def test_juengerer_auftrag_zum_selben_konzept_schreibt_beides_neu(tmp_path):
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    lauf(FakeDB([zeile()]), rpc, merker)
    rpc.aufrufe.clear()

    alt, jung = zeile(), zeile(auftrag=AID2, ts=1_765_900_000.0, dauer_s=61)
    assert lauf(FakeDB([alt, jung]), rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert rpc.aufrufe[0][1]["data"] == notiz_text(fertig_aus(jung), NAME, URL)
    assert "Fassung 1, 1:01" in rpc.dateien[kpfad()][0]
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID2, "fassung": 1, "konzept": True, "versuche": 0}


def test_juengerer_auftrag_gleicher_kasten_nur_notiz(tmp_path):
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    lauf(FakeDB([zeile()]), rpc, merker)
    rpc.aufrufe.clear()
    jung = zeile(auftrag=AID2, ts=1_765_900_000.0)           # Kasten gleich (Fassung 1, 3:07)
    assert lauf(FakeDB([jung]), rpc, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 0, "fehler": 0}
    assert ("workspace:writeFile", kpfad()) not in rpc.kanaele()
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID2, "fassung": 1, "konzept": True, "versuche": 0}


def test_spaeter_angelegter_auftrag_gewinnt_auch_gegen_spaeter_geaenderten(tmp_path):
    """A frueher angelegt, aber spaeter angefasst (Nacharbeit, Aufrufzaehler); B spaeter angelegt -> B zaehlt."""
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    a = zeile(fassung=3, ts=100.0, w_geaendert_ts=9_999.0)
    b = zeile(auftrag=AID2, fassung=1, ts=200.0, w_geaendert_ts=150.0, dauer_s=61)
    for zeilen in ([a, b], [b, a]):
        assert vr._juengste_je_konzept([fertig_aus(z) for z in zeilen]) == [(NAME, fertig_aus(b))]
    assert lauf(FakeDB([a, b]), rpc, merker)["notizen"] == 1
    assert rpc.aufrufe[0][1]["data"] == notiz_text(fertig_aus(b), NAME, URL)
    assert merker_lesen(merker)[notiz_pfad(NAME)]["auftrag"] == AID2
    rpc.aufrufe.clear()
    assert lauf(FakeDB([b, a]), rpc, merker) == NULL
    assert rpc.aufrufe == []


def test_aelterer_auftrag_nach_juengerem_schreibt_nichts(tmp_path):
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    jung, alt = zeile(auftrag=AID2, fassung=3, ts=1_765_900_000.0), zeile(fassung=7)
    assert lauf(FakeDB([alt, jung]), rpc, merker)["notizen"] == 1
    assert rpc.aufrufe[0][1]["data"] == notiz_text(fertig_aus(jung), NAME, URL)
    assert all(b["data"] != notiz_text(fertig_aus(alt), NAME, URL) for _, b in rpc.schreiben())
    rpc.aufrufe.clear()

    assert lauf(FakeDB([jung, alt]), rpc, merker) == NULL
    assert rpc.aufrufe == []
    assert merker_lesen(merker)[notiz_pfad(NAME)]["auftrag"] == AID2


# --- Konzept: Konflikt, None, schon fertig ---------------------------------------------------------------

def test_konzept_konflikt_zaehlt_und_wird_naechstes_mal_wiederholt(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    rpc.wirft.add(("workspace:writeFile", kpfad()))

    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 1, "fehler": 0}
    assert rpc.dateien[kpfad()][0] == seite()
    assert merker_lesen(merker) == {notiz_pfad(NAME): {"auftrag": AID, "fassung": 1, "konzept": False, "versuche": 1}}

    rpc.wirft.clear()
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == {"notizen": 0, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert rpc.kanaele() == [("workspace:readFile", kpfad()), ("workspace:writeFile", kpfad())]
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is True


def test_konzept_zwischen_lesen_und_schreiben_geaendert_wird_nicht_ueberschrieben(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    echt = rpc.__call__

    def dazwischen(kanal, body):
        antwort = echt(kanal, body)
        if kanal == "workspace:readFile" and body["path"] == kpfad():
            rpc._setzen(kpfad(), seite() + "<!-- fremd -->")
        return antwort

    assert lauf(db, dazwischen, merker)["konflikte"] == 1
    assert rpc.dateien[kpfad()][0] == seite() + "<!-- fremd -->"
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is False


def test_konzept_ergaenzen_none_nur_notiz_und_kein_endloses_wiederholen(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): OHNE_BLOCK})
    merker = tmp_path / "stand.json"
    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 0, "fehler": 0}
    assert rpc.kanaele() == [("workspace:writeFile", notiz_pfad(NAME)), ("workspace:readFile", kpfad())]
    assert rpc.dateien[kpfad()][0] == OHNE_BLOCK
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID, "fassung": 1, "konzept": True, "versuche": 0}
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL
    assert rpc.aufrufe == []


def test_konzept_schon_vollstaendig_wird_nicht_geschrieben(tmp_path):
    fertig_html = vr.konzept_ergaenzen(seite(), NAME, fertig_aus(zeile()))
    rpc = FakeRPC({kpfad(): fertig_html})
    merker = tmp_path / "stand.json"
    assert lauf(FakeDB([zeile()]), rpc, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 0, "fehler": 0}
    assert ("workspace:writeFile", kpfad()) not in rpc.kanaele()
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is True


def test_konzept_lesen_scheitert_zaehlt_fehler_und_wiederholt(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({})                         # Konzept fehlt -> readFile wirft
    merker = tmp_path / "stand.json"
    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 0, "fehler": 1}
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is False
    rpc._setzen(kpfad(), seite())
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == {"notizen": 0, "konzepte": 1, "konflikte": 0, "fehler": 0}


@pytest.mark.parametrize("antwort", [None, [], {"data": "x"}, {"etag": "e"}, {"data": 5, "etag": "e"},
                                     {"data": "x", "etag": ""}, {"data": "x", "etag": "e", "encoding": "base64"}])
def test_konzept_lesen_unbrauchbare_antwort_ist_fehler(tmp_path, antwort):
    rpc = FakeRPC({kpfad(): seite()})
    echt = rpc.__call__

    def kaputt(kanal, body):
        if kanal == "workspace:readFile":
            rpc.aufrufe.append((kanal, body))
            return antwort
        return echt(kanal, body)

    merker = tmp_path / "stand.json"
    assert lauf(FakeDB([zeile()]), kaputt, merker) == {"notizen": 1, "konzepte": 0, "konflikte": 0, "fehler": 1}
    assert rpc.dateien[kpfad()][0] == seite()
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is False


def test_konzept_nach_zehn_fehlschlaegen_aufgegeben(tmp_path, caplog):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    rpc.wirft.add(("workspace:writeFile", kpfad()))
    merker = tmp_path / "stand.json"
    with caplog.at_level(logging.DEBUG):
        for i in range(1, 10):
            assert lauf(db, rpc, merker)["konflikte"] == 1
            assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID, "fassung": 1, "konzept": False,
                                                              "versuche": i}
        assert "aufgegeben" not in caplog.text
        assert lauf(db, rpc, merker)["konflikte"] == 1                          # 10. Fehlschlag
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID, "fassung": 1, "konzept": True, "versuche": 10}
    aufgegeben = [r.getMessage() for r in caplog.records if "aufgegeben" in r.getMessage()]
    assert len(aufgegeben) == 1 and AID[:8] in aufgegeben[0] and AID not in aufgegeben[0]
    assert NAME not in caplog.text
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL
    assert rpc.aufrufe == []
    rpc.wirft.clear()                                                           # neue Fassung: neuer Anlauf
    assert lauf(FakeDB([zeile(fassung=2)]), rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert merker_lesen(merker)[notiz_pfad(NAME)] == {"auftrag": AID, "fassung": 2, "konzept": True, "versuche": 0}


def test_lesefehler_zaehlen_als_versuch(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({})                                 # Konzept fehlt dauerhaft -> readFile wirft
    merker = tmp_path / "stand.json"
    for _ in range(10):
        assert lauf(db, rpc, merker)["fehler"] == 1
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is True
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL and rpc.aufrufe == []


def test_aufgeben_gibt_den_platz_frei(tmp_path):
    namen = [f"K{i}" for i in range(6)]
    zeilen = [zeile(auftrag=f"{i:08d}-1111-4222-8333-444455556666", name=n, ts=float(100 + i))
              for i, n in enumerate(namen)]
    merker = tmp_path / "stand.json"
    merker.write_text(json.dumps({notiz_pfad(z["konzept_pfad"][19:-5]): {"auftrag": z["id"], "fassung": 1,
                                                                        "konzept": False, "versuche": 9}
                                  for z in zeilen[1:]}), encoding="utf-8")
    rpc = FakeRPC({kpfad(n): seite() for n in namen})
    for n in namen[1:]:
        rpc.wirft.add(("workspace:writeFile", kpfad(n)))
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 0, "konzepte": 0, "konflikte": 5, "fehler": 0}
    assert notiz_pfad("K0") not in merker_lesen(merker)                        # Platz war belegt
    rpc.aufrufe.clear()
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert {p for _, p in rpc.kanaele()} == {notiz_pfad("K0"), kpfad("K0")}


def test_erfolg_vor_dem_zehnten_versuch(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    rpc.wirft.add(("workspace:writeFile", kpfad()))
    merker = tmp_path / "stand.json"
    for _ in range(3):
        lauf(db, rpc, merker)
    rpc.wirft.clear()
    assert lauf(db, rpc, merker)["konzepte"] == 1
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is True
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL and rpc.aufrufe == []


@pytest.mark.parametrize("versuche", ["x", None, -1, True, 1.5])
def test_merker_versuche_kaputt_oder_fehlend_ist_null(tmp_path, versuche):
    merker = tmp_path / "stand.json"
    eintrag = {"auftrag": AID, "fassung": 1, "konzept": False}
    if versuche is not None:
        eintrag["versuche"] = versuche
    merker.write_text(json.dumps({notiz_pfad(NAME): eintrag}), encoding="utf-8")
    rpc = FakeRPC({kpfad(): seite()})
    rpc.wirft.add(("workspace:writeFile", kpfad()))
    assert lauf(FakeDB([zeile()]), rpc, merker) == {"notizen": 0, "konzepte": 0, "konflikte": 1, "fehler": 0}
    assert merker_lesen(merker)[notiz_pfad(NAME)]["versuche"] == 1


# --- Notiz scheitert ---------------------------------------------------------------------------------------

def test_notiz_schreiben_scheitert_fehler_kein_konzept_merker_unveraendert(tmp_path):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    rpc.wirft.add(("workspace:writeFile", notiz_pfad(NAME)))
    assert lauf(db, rpc, merker) == {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 1}
    assert rpc.kanaele() == [("workspace:writeFile", notiz_pfad(NAME))]
    assert not merker.exists()
    rpc.wirft.clear()
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}


def test_notiz_antwort_ohne_dict_ist_fehler(tmp_path):
    def rpc(kanal, body):
        return None
    merker = tmp_path / "stand.json"
    assert lauf(FakeDB([zeile()]), rpc, merker) == {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 1}
    assert not merker.exists()


def test_ein_kaputtes_konzept_haelt_die_anderen_nicht_auf(tmp_path):
    db = FakeDB([zeile(name="A", ts=3.0), zeile(auftrag=AID2, name="B", ts=2.0)])
    rpc = FakeRPC({kpfad("A"): seite(), kpfad("B"): seite()})
    rpc.wirft.add(("workspace:writeFile", notiz_pfad("A")))
    merker = tmp_path / "stand.json"
    assert lauf(db, rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 1}
    assert list(merker_lesen(merker)) == [notiz_pfad("B")]


# --- Pfad, Mandant, DB -----------------------------------------------------------------------------------

@pytest.mark.parametrize("pfad", ["knowledge/Konzepte/a/b.html", "knowledge/Konzepte/../x.html",
                                  "knowledge/Konzepte/x.md", "knowledge/Konzepte/x[y].html",
                                  "knowledge/Konzepte/.versteckt.html", "knowledge/Konzepte/a\nb.html",
                                  "knowledge/Kanal/x.html", "knowledge/Konzepte/" + "x" * 161 + ".html"])
def test_ungueltiger_konzeptpfad_kein_rpc(tmp_path, pfad):
    rpc = FakeRPC()
    merker = tmp_path / "stand.json"
    assert lauf(FakeDB([zeile(konzept_pfad=pfad)]), rpc, merker) == NULL
    assert rpc.aufrufe == []
    assert not merker.exists()


def test_fremder_mandant_kein_rpc(tmp_path):
    db = FakeDB([zeile(mandant=FREMD)])          # SQL-Filter versagt: Python prueft trotzdem
    rpc = FakeRPC({kpfad(): seite()})
    merker = tmp_path / "stand.json"
    assert lauf(db, rpc, merker) == NULL
    assert rpc.aufrufe == []
    (_, params, _), = db.aufrufe
    assert params == {"mandant": MANDANT}


@pytest.mark.parametrize("mandant", ["", None, "   "])
def test_ohne_mandant_weder_db_noch_rpc(tmp_path, mandant):
    db = FakeDB([zeile()])
    rpc = FakeRPC({kpfad(): seite()})
    assert lauf(db, rpc, tmp_path / "stand.json", mandant=mandant) == NULL
    assert db.aufrufe == [] and rpc.aufrufe == []


def test_db_wirft_fehler_ohne_rpc(tmp_path, caplog):
    db = FakeDB(fehler=RuntimeError("psql: passwort=geheim"))
    rpc = FakeRPC({kpfad(): seite()})
    with caplog.at_level(logging.DEBUG):
        assert lauf(db, rpc, tmp_path / "stand.json") == {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 1}
    assert rpc.aufrufe == []
    assert "geheim" not in caplog.text
    assert "RuntimeError" in caplog.text


# --- Hoechstens 5 je Durchgang -------------------------------------------------------------------------------

def test_sieben_neue_konzepte_fuenf_jetzt_zwei_danach(tmp_path):
    namen = [f"K{i}" for i in range(7)]
    zeilen = [zeile(auftrag=f"{i:08d}-1111-4222-8333-444455556666", name=n, ts=float(100 + i))
              for i, n in enumerate(namen)]
    db = FakeDB(zeilen)
    rpc = FakeRPC({kpfad(n): seite() for n in namen})
    merker = tmp_path / "stand.json"

    assert vr.MAX_JE_DURCHGANG == 5
    assert lauf(db, rpc, merker) == {"notizen": 5, "konzepte": 5, "konflikte": 0, "fehler": 0}
    assert set(merker_lesen(merker)) == {notiz_pfad(n) for n in namen[2:]}     # juengste zuerst
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == {"notizen": 2, "konzepte": 2, "konflikte": 0, "fehler": 0}
    assert set(merker_lesen(merker)) == {notiz_pfad(n) for n in namen}
    rpc.aufrufe.clear()
    assert lauf(db, rpc, merker) == NULL
    assert rpc.aufrufe == []


def test_grenze_zaehlt_auch_offene_konzepte(tmp_path):
    namen = [f"K{i}" for i in range(7)]
    zeilen = [zeile(auftrag=f"{i:08d}-1111-4222-8333-444455556666", name=n, ts=float(100 + i))
              for i, n in enumerate(namen)]
    rpc = FakeRPC({kpfad(n): seite() for n in namen})
    for n in namen:
        rpc.wirft.add(("workspace:writeFile", kpfad(n)))
    merker = tmp_path / "stand.json"
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 5, "konzepte": 0, "konflikte": 5, "fehler": 0}
    rpc.aufrufe.clear()
    # die 5 juengsten Konzepte sind noch offen und belegen die Plaetze; K1, K0 warten
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 0, "konzepte": 0, "konflikte": 5, "fehler": 0}
    assert len([1 for k, _ in rpc.kanaele() if k == "workspace:readFile"]) == 5
    assert set(merker_lesen(merker)) == {notiz_pfad(n) for n in namen[2:]}
    rpc.wirft.clear()
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 0, "konzepte": 5, "konflikte": 0, "fehler": 0}
    assert lauf(FakeDB(zeilen), rpc, merker) == {"notizen": 2, "konzepte": 2, "konflikte": 0, "fehler": 0}


# --- Merker-Datei --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("inhalt", ["{kaputt", "[]", "null", '"text"', "", "\x00\x01",
                                    pytest.param('{"a":' + "[" * 200_000 + "]" * 200_000 + "}", id="tief")])
def test_kaputter_merker_wie_leer(tmp_path, inhalt):
    merker = tmp_path / "stand.json"
    merker.write_text(inhalt, encoding="utf-8")
    rpc = FakeRPC({kpfad(): seite()})
    assert lauf(FakeDB([zeile()]), rpc, merker) == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert merker_lesen(merker) == {notiz_pfad(NAME): {"auftrag": AID, "fassung": 1, "konzept": True, "versuche": 0}}


@pytest.mark.parametrize("eintrag", [None, "x", [], {"auftrag": AID}, {"auftrag": AID, "fassung": "1", "konzept": True},
                                     {"auftrag": 5, "fassung": 1, "konzept": True},
                                     {"auftrag": AID, "fassung": True, "konzept": True},
                                     {"auftrag": AID, "fassung": 1, "konzept": "ja"}])
def test_kaputter_merker_eintrag_wird_ignoriert(tmp_path, eintrag):
    merker = tmp_path / "stand.json"
    merker.write_text(json.dumps({notiz_pfad(NAME): eintrag}), encoding="utf-8")
    rpc = FakeRPC({kpfad(): seite()})
    assert lauf(FakeDB([zeile()]), rpc, merker)["notizen"] == 1


def test_merker_atomar_gespeichert_und_ordner_angelegt(tmp_path, monkeypatch):
    merker = tmp_path / "neu" / "tief" / "stand.json"
    ersetzt = []
    echt = os.replace

    def replace(a, b):
        ersetzt.append((str(a), str(b)))
        assert os.path.exists(a)
        echt(a, b)

    monkeypatch.setattr(vr.os, "replace", replace)
    lauf(FakeDB([zeile()]), FakeRPC({kpfad(): seite()}), merker)
    (quelle, ziel), = ersetzt
    assert ziel == str(merker)
    assert os.path.dirname(quelle) == str(merker.parent) and quelle != ziel
    assert merker_lesen(merker)[notiz_pfad(NAME)]["konzept"] is True
    assert sorted(os.listdir(merker.parent)) == ["stand.json"]


def test_merker_speichern_scheitert_ohne_absturz(tmp_path, monkeypatch):
    def kaputt(a, b):
        raise OSError("voll")
    monkeypatch.setattr(vr.os, "replace", kaputt)
    merker = tmp_path / "stand.json"
    z = lauf(FakeDB([zeile()]), FakeRPC({kpfad(): seite()}), merker)
    assert z["notizen"] == 1 and z["fehler"] == 1
    assert not merker.exists()
    assert os.listdir(tmp_path) == []


# --- Log ------------------------------------------------------------------------------------------------------

def test_log_ohne_notiztext_url_und_volle_kennung(tmp_path, caplog):
    rpc = FakeRPC({kpfad(): seite()})
    rpc.wirft.add(("workspace:writeFile", kpfad()))
    with caplog.at_level(logging.DEBUG):
        lauf(FakeDB([zeile()]), rpc, tmp_path / "stand.json")
    assert caplog.text
    assert URL not in caplog.text
    assert AID not in caplog.text
    assert NAME not in caplog.text
    assert AID[:8] in caplog.text

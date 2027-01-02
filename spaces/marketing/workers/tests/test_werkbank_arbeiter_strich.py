"""Strich-Reel im Werkbank-Arbeiter: Gliederung ohne Modell, Schalter, Grenzen, Sprechen je Rolle, zwei Teile. Kein
Netz, keine Stimme; gezeichnet wird nur in einem Test."""
import json
from datetime import date

import pytest

from spaces.marketing.workers import strich_lesen, strich_stimmen, strichfilm, video_stimme, werkbank_ablage, werkbank_strich
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.strich_hilfen import AUFTRAG, auftrag, strich_sprecher
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, AID_B, F, FakeApi,  # noqa: F401 - Fixture
                                                                   werk, wirft, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import KurzApi
from spaces.marketing.workers.video_stimme import Tageszaehler, ZaehlerFehler
from spaces.marketing.workers.werkbank_kurzform import KurzformFehler

EIGEN, FERTIG = "konto:EigeneStimme01", "konto:FertigeStimme01"
KURZVIDEO = {"form": "strich", "strich": AUFTRAG, "pfad": "knowledge/Konzepte/Strich/Probe.html", "name": "Probe"}
EINGABE = {"thema": "Handy am Esstisch", "kurzvideo": KURZVIDEO}
TEXTE = strichfilm.sprechtexte(AUFTRAG)


def strich_zeile(nr, aid=AID_A, stand="text_ok", **kw):
    return zeile(nr, aid=aid, stand=stand, **{"sprechtext": TEXTE[nr - 1], **kw})


def strich_werk(nr=1, aid=AID_A, **kw):
    w = {"eingabe": EINGABE, "stand": "text_ok", "mandant_name": "Beispiel",
         "szenen": [strich_zeile(1, aid, "clip_ok" if nr == 2 else "text_ok"), strich_zeile(2, aid)]}
    return werk(aid, **{**w, **kw})


def strich_api(nr=1, aid=AID_A, **kw):
    return KurzApi([strich_werk(nr, aid, **kw)], nehmen={aid: strich_zeile(nr, aid)})


class Lauf:
    """Alles Eingespritzte eines Durchlaufs, dazu die nachgebaute Stimme und die beiden Zaehler."""

    def __init__(self, f, tmp_path):
        self.sprecher, self.gezeichnet = strich_sprecher(), []
        self.stimme, self.reels = Tageszaehler(tmp_path / "stimme"), Tageszaehler(tmp_path / "reels")
        self.kw = {**f, "sprechen": self.sprecher, "tageszaehler": self.stimme, "strich_zaehler": self.reels,
                   "deutsche_stimmen": lambda: frozenset({"FertigeStimme01"}), "heute": lambda: date(2026, 12, 31)}

    def __call__(self, api, **kw):
        return wa.ein_durchlauf(api, fragen=wirft(AssertionError("Modellweg beruehrt")), **{**self.kw, **kw})


@pytest.fixture
def lauf(F, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv(werkbank_strich.AN_ENV, "1")
    for name in (werkbank_strich.ZEICHEN_ENV, werkbank_strich.TAG_ENV, "WERKBANK_ELEVENLABS_TAG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(strich_stimmen.EIGENE_ENV, EIGEN)
    monkeypatch.setenv(strich_stimmen.STIMMEN_ENV, json.dumps({"uwe": FERTIG}))
    monkeypatch.setattr(wa, "direkt_elevenlabs", lambda: True)
    monkeypatch.setattr(wa, "nur_lokal", lambda: False)
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path / "ablage")
    l = Lauf(F, tmp_path)

    def rendern(plan, ziel, teil=None, marke=""):
        l.gezeichnet.append((ziel.name, teil, marke))
        ziel.write_bytes(b"mp4")
        return 12.345
    monkeypatch.setattr(strichfilm, "rendern", rendern)
    return l


def api_pruefung():
    pytest.importorskip("reportlab")          # die API zieht den PDF-Teil mit
    from spaces.marketing.api import werkbank
    return werkbank._kurzform_pruefen


# --- Gliederung und Szenen --------------------------------------------------------------------------------------

def test_kurzform_besteht_die_pruefung_der_werkbank_api():
    k = werkbank_strich.kurzform(KURZVIDEO)
    gliederung, szenen = api_pruefung()({"gliederung": k.gliederung, "szenen": k.szenen})
    assert [s["sprechtext"] for s in szenen] == list(TEXTE) and gliederung["titel"] == "Handy am Esstisch"
    assert k.szenen[0]["vorgabe"][0]["sagt"] == "Kopfzeile: PROBE  ·  FOLGE 1"
    assert k.szenen[1]["vorgabe"][-1]["sagt"].startswith("Schlusstafel: Das waren {s} Sekunden deines Lebens.")
    assert [v["nr"] for s in k.szenen for v in s["vorgabe"]] == [1, 2, 3, 4]


@pytest.mark.parametrize("sketche", range(2, 8))
def test_jede_erlaubte_zahl_von_sketchen_besteht_die_pruefung(sketche):
    a = auftrag(sketche=[AUFTRAG["sketche"][i % 2] for i in range(sketche)])
    assert strich_lesen.pruefen(a) == []
    k = werkbank_strich.kurzform({**KURZVIDEO, "strich": a})
    api_pruefung()({"gliederung": k.gliederung, "szenen": k.szenen})
    gesagt = " ".join(v["sagt"] for s in k.szenen for v in s["vorgabe"] if ":" in v["sagt"][:8])
    assert all(t in gesagt for _, t in strich_lesen.zeilen(a))


def test_auftrag_strenge(monkeypatch):
    with pytest.raises(KurzformFehler, match='Unbekanntes Feld "stimme"'):
        werkbank_strich.auftrag({**KURZVIDEO, "stimme": "x"})
    with pytest.raises(KurzformFehler):
        werkbank_strich.auftrag({**KURZVIDEO, "strich": None})
    monkeypatch.setenv(werkbank_strich.ZEICHEN_ENV, "20")
    with pytest.raises(KurzformFehler, match="erlaubt sind 20"):
        werkbank_strich.auftrag(KURZVIDEO)


@pytest.mark.parametrize("roh, wert", [("", 2), ("0", 0), ("5", 5), ("viele", 0), ("-1", 0)])
def test_tagesgrenze_ungueltig_heisst_null(monkeypatch, roh, wert):
    monkeypatch.setenv(werkbank_strich.TAG_ENV, roh)
    assert werkbank_strich.tagesgrenze() == wert


def test_zeichengrenze_nie_ueber_der_harten(monkeypatch):
    monkeypatch.setenv(werkbank_strich.ZEICHEN_ENV, "999999")
    assert werkbank_strich.zeichen_max() == strich_lesen.ZEICHEN_HOECHST
    monkeypatch.delenv(werkbank_strich.ZEICHEN_ENV)
    assert werkbank_strich.zeichen_max() == 600


def test_ein_strich_auftrag_wird_ohne_modell_zu_zwei_szenen(lauf):
    api = KurzApi([werk(eingabe=EINGABE)])
    assert lauf(api) == "gliederung"
    (aufruf,) = api.rufe("kurzform")
    assert [s["sprechtext"] for s in aufruf["szenen"]] == list(TEXTE) and lauf.sprecher.gerufen == []


def test_ausgeschaltet_wartet_der_auftrag_mit_einem_hinweis(lauf, monkeypatch):
    monkeypatch.delenv(werkbank_strich.AN_ENV)
    api = KurzApi([werk(eingabe=EINGABE)])
    lauf(api)
    lauf(api)
    assert api.rufe("kurzform") == [] and api.rufe("gliederung_aufgegeben") == []
    assert [(h["key"], h["satz"]) for h in api.rufe("hinweis")] == [("strich_aus_2026_12_31", werkbank_strich.SATZ_AUS)]
    api = strich_api()
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and api.zaehlt("hinweis") == 1 and lauf.sprecher.gerufen == []


def test_zu_langer_text_wird_aufgegeben(lauf, monkeypatch):
    monkeypatch.setenv(werkbank_strich.ZEICHEN_ENV, "20")
    api = KurzApi([werk(eingabe=EINGABE)])
    assert lauf(api) == "fehler"
    assert "erlaubt sind 20" in api.rufe("gliederung_aufgegeben")[0]["grund"]


# --- Szenen -----------------------------------------------------------------------------------------------------

def test_beide_teile_und_jede_rolle_nur_einmal_gesprochen(lauf):
    api = strich_api(1)
    assert lauf(api) == "clip"
    assert [s for _, s in lauf.sprecher.gerufen] == [FERTIG, EIGEN, EIGEN]
    assert lauf.stimme.stand()[0] == 3 and lauf.reels.stand()[0] == 1
    (clip,) = api.rufe("szene_clip")
    assert (clip["datei"], clip["dauer_s"], clip["stimme"], clip["engine"]) == ("wb-0123abcd-s01-f0.mp4", round(12.345, 2), "strich", "elevenlabs")
    assert api.rufe("hochladen")[0]["existiert"] and api.zaehlt("selbst") >= 1
    api = strich_api(2)
    assert lauf(api) == "clip"
    assert lauf.gezeichnet == [("wb-0123abcd-s01-f0.mp4", 1, "Beispiel"), ("wb-0123abcd-s02-f0.mp4", 2, "Beispiel")]
    assert len(lauf.sprecher.gerufen) == 3 and lauf.stimme.stand()[0] == 3 and lauf.reels.stand()[0] == 1


def test_echter_film_beider_teile(lauf, monkeypatch, tmp_path):
    monkeypatch.undo()
    monkeypatch.setenv(werkbank_strich.AN_ENV, "1")
    monkeypatch.setenv(strich_stimmen.EIGENE_ENV, EIGEN)
    monkeypatch.setenv(strich_stimmen.STIMMEN_ENV, json.dumps({"uwe": FERTIG}))
    monkeypatch.setattr(wa, "direkt_elevenlabs", lambda: True)
    monkeypatch.setattr(wa, "nur_lokal", lambda: False)
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path / "ablage")
    api = strich_api(2)
    assert lauf(api) == "clip"
    assert api.rufe("szene_clip")[0]["dauer_s"] > 2 and api.rufe("hochladen")[0]["existiert"]


@pytest.mark.parametrize("name, wert, schluessel", [
    (werkbank_strich.TAG_ENV, "0", "strich_tag_g0_2026_12_31"),
    ("WERKBANK_ELEVENLABS_TAG", "2", "strich_stimme_g2_2026_12_31"),
])
def test_tagesgrenzen_halten_vor_dem_nehmen(lauf, monkeypatch, name, wert, schluessel):
    monkeypatch.setenv(name, wert)
    api = strich_api()
    lauf(api)
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and lauf.sprecher.gerufen == [] and lauf.stimme.stand()[0] == 0
    assert [h["key"] for h in api.rufe("hinweis")] == [schluessel]


def test_das_naechste_reel_wartet_an_der_tagesgrenze_das_begonnene_nicht(lauf, monkeypatch):
    monkeypatch.setenv(werkbank_strich.TAG_ENV, "1")
    assert lauf(strich_api(1)) == "clip"
    api = strich_api(1, AID_B)
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and api.rufe("hinweis")[0]["key"].startswith("strich_tag_g1")
    assert lauf(strich_api(2)) == "clip"


def test_fehlende_oder_fremde_stimme_haelt_an_ohne_die_liste_dauernd_zu_lesen(lauf):
    gelesen = []

    def liste():
        gelesen.append(1)
        return frozenset({"AndereStimme01"})
    api = strich_api()
    for _ in range(3):
        lauf(api, deutsche_stimmen=liste)
    assert len(gelesen) == 1 and api.zaehlt("szene_nehmen") == 0 and lauf.sprecher.gerufen == []
    (h,) = api.rufe("hinweis")
    assert "keine fertige deutsche Stimme" in h["satz"] and "FertigeStimme01" not in h["satz"]


@pytest.mark.parametrize("name, wert", [("direkt_elevenlabs", False), ("nur_lokal", True)])
def test_nur_auf_dem_direkten_bezahlten_weg(lauf, monkeypatch, name, wert):
    monkeypatch.setattr(wa, name, lambda: wert)
    api = strich_api()
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and api.rufe("hinweis")[0]["satz"] == werkbank_strich.SATZ_WEG


def test_ohne_schluessel_kein_vermerk(lauf, monkeypatch):
    monkeypatch.setattr(video_stimme, "_schluessel_laden", lambda: False)
    api = strich_api()
    lauf(api, sprechen=video_stimme.szene_sprechen, konto_stimmen=lambda: [])
    assert api.zaehlt("szene_nehmen") == 0 and werkbank_strich.SATZ_SCHLUESSEL in [h["satz"] for h in api.rufe("hinweis")]
    assert not strich_stimmen.begonnen(AUFTRAG, werkbank_ablage.strich_ordner(AID_A))


def test_abbruch_beim_sprechen_wird_nie_noch_einmal_bezahlt(lauf):
    lauf.sprecher = lauf.kw["sprechen"] = strich_sprecher(scheitert_bei=2)
    api = strich_api()
    assert lauf(api) == "fehler" and len(lauf.sprecher.gerufen) == 2
    assert lauf(api) == "fehler" and len(lauf.sprecher.gerufen) == 2
    assert "nichts noch einmal bezahlt" in api.rufe("szene_fehler")[-1]["grund"] and api.rufe("szene_clip") == []


def test_kaputter_zaehler_haelt_an(lauf):
    class Kaputt:
        def stand(self):
            raise ZaehlerFehler("PermissionError")
        schreibbar = stand
    api = strich_api()
    lauf(api, strich_zaehler=Kaputt())
    assert api.zaehlt("szene_nehmen") == 0 and lauf.sprecher.gerufen == []
    assert api.rufe("hinweis")[0]["key"].startswith("elevenlabs_zaehler")


def test_geaenderter_szenentext_scheitert_vor_dem_sprechen(lauf):
    api = KurzApi([strich_werk()], nehmen={AID_A: strich_zeile(1, sprechtext="Etwas anderes.")})
    assert lauf(api) == "fehler"
    assert api.rufe("szene_fehler")[0]["grund"] == werkbank_strich.SATZ_TEXT and lauf.sprecher.gerufen == []


def test_filmfehler_kommt_als_satz_an(lauf, monkeypatch):
    def rendern(*a, **k):
        raise strichfilm.FilmFehler("Der Film ließ sich nicht zeichnen.")
    monkeypatch.setattr(strichfilm, "rendern", rendern)
    api = strich_api()
    assert lauf(api) == "fehler"
    assert api.rufe("szene_fehler")[0]["grund"] == "Der Film ließ sich nicht zeichnen."


def test_ueberholter_clip_ist_kein_fehler(lauf):
    class Ueberholt(KurzApi):
        def szene_clip(self, *a):
            raise ApiFehler(409, wa.STALE_CLIP)
    api = Ueberholt([strich_werk()], nehmen={AID_A: strich_zeile(1)})
    lauf(api)
    assert api.rufe("szene_fehler") == []


def test_ein_gewoehnliches_reel_geht_nicht_in_den_strich_zweig():
    assert wa._ist_strich(werk(eingabe=EINGABE)) is True
    for kv in (None, [], {}, {"form": "x"}, {"abschnitte": []}):
        assert wa._ist_strich(werk(eingabe={"kurzvideo": kv})) is False
    assert wa._ist_strich(werk()) is False


def test_aufraeumen_laesst_bezahlten_ton_liegen(lauf):
    ton = werkbank_ablage.strich_ordner(AID_A) / "TIM"
    ton.mkdir(parents=True)
    (ton / "gesendet.txt").write_text("x", encoding="utf-8")
    werkbank_ablage.aufraeumen(4_000_000_000)
    assert (ton / "gesendet.txt").exists()

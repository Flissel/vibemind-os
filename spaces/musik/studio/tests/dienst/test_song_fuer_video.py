"""Der Song fuer den Video-Planer: Werkzeuge, Route, Auftrag `song_messen`."""

import json
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from djset.dienst.auftraege import Ablage
from djset.dienst.laeufer import _argumente
from djset.dienst.server import app_bauen, bauen
from djset.dienst.werkzeuge import Werkzeuge
from tests.fixtures.make_audio import click_track
from tests.fixtures.trenner import HalbTrenner

TEXT = "[verse]\nBlaue Wagen rollen\nGruene Tueren stehen offen"


def _erkenner(pfad: Path, sprache: str):
    return [(1.0, 1.4, "Blaue"), (1.5, 1.9, "Wagen"), (2.0, 2.4, "rollen")]


@pytest.fixture
def w(tmp_path) -> Werkzeuge:
    werkzeuge = Werkzeuge(tmp_path, Ablage(tmp_path), None, None, None, None,
                          reel_ordner=tmp_path / "reels")
    click_track(werkzeuge.bestand.eingang / "lied.wav", bpm=120.0, bars=4)
    werkzeuge.bestand.aufnehmen("lied.wav", "Mein Lied", "suno-eigen", date(2027, 1, 2))
    return werkzeuge


def test_ungemessener_song_sagt_was_fehlt_und_misst_nicht(w, monkeypatch):
    def verboten(*a, **k):
        raise AssertionError("song_fuer_video darf nicht messen")

    monkeypatch.setattr("djset.bestand.beat_times", verboten)
    r = w.song_fuer_video("mein-lied")
    assert r == {
        "ok": True, "version": 1, "id": "mein-lied", "titel": "Mein Lied",
        "herkunft": "suno-eigen", "sekunden": 9.0, "bpm": None,
        "song": str(w.bestand.songs / "mein-lied.wav"), "stimme": None, "sprache": None,
        "schlaege": None, "textzeilen": None, "wortzeiten": None, "wortzeiten_quelle": None,
        "fehlt": ["songtext", "schlaege", "wortzeiten"],
    }


def test_gemessener_song_liefert_alles(w):
    w.bestand.trennen("mein-lied", HalbTrenner())
    w.bestand.songtext_nachtragen("mein-lied", TEXT, sprache="de")
    w.bestand.woerter_messen("mein-lied", _erkenner)
    w.bestand.schlaege_messen("mein-lied")

    r = w.song_fuer_video("mein-lied")

    assert r["fehlt"] == []
    assert r["stimme"] == str(w.bestand.songs / "mein-lied.stimme.wav")
    assert (r["sprache"], r["wortzeiten_quelle"]) == ("de", "stimme")
    assert r["textzeilen"] == [
        {"text": "Blaue Wagen rollen", "ab": 1.0, "bis": 2.4,
         "woerter": 3, "treffer": 3, "sicher": True},
        {"text": "Gruene Tueren stehen offen", "ab": None, "bis": None,
         "woerter": 4, "treffer": 0, "sicher": False},
    ]
    assert r["wortzeiten"][0] == {"ab": 1.0, "bis": 1.4, "wort": "Blaue"}
    assert len(r["schlaege"]) >= 14
    json.dumps(r, allow_nan=False)


def test_ungueltige_herkunft_liefert_nichts(w):
    pfad = w.bestand.songs / "mein-lied.json"
    daten = json.loads(pfad.read_text(encoding="utf-8")) | {"herkunft": "aus dem netz"}
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    r = w.song_fuer_video("mein-lied")
    assert r["ok"] is False and "Herkunft" in r["fehler"]
    assert "song" not in r


@pytest.mark.parametrize("song", ["gibtsnicht", "../x", "", None, 7])
def test_unbekannter_song(w, song):
    for antwort in (w.song_fuer_video(song), w.song_messen(song, "de"),
                    w.songtext_nachtragen(song, TEXT)):
        assert antwort["ok"] is False
    assert w.ablage.alle() == []


def test_songtext_nachtragen(w):
    r = w.songtext_nachtragen("mein-lied", TEXT, "de")
    assert r == {"ok": True, "zeilen": 2, "sprache": "de"}
    assert w.bestand.hole("mein-lied").songtext == TEXT
    ohne = w.songtext_nachtragen("mein-lied")  # leer: aus dem Tag der Eingangsdatei
    assert ohne["ok"] is False and "Tag" in ohne["fehler"]
    assert w.songtext_nachtragen("mein-lied", 5)["ok"] is False


def test_song_messen_bestellt_einen_auftrag(w):
    r = w.song_messen("mein-lied", "de", kanal="telegram")
    assert r["ok"] is True
    a = w.ablage.hole(r["auftrag"])
    assert (a.art, a.kanal) == ("song_messen", "telegram")
    assert a.eingabe == {"song": "mein-lied", "sprache": "de"}
    assert _argumente(a) == ["song-messen", "--song=mein-lied", "--sprache=de"]


def test_song_messen_braucht_eine_sprache(w):
    assert "Sprache" in w.song_messen("mein-lied")["fehler"]
    assert w.song_messen("mein-lied", "Deutsch")["ok"] is False
    assert w.ablage.alle() == []
    w.songtext_nachtragen("mein-lied", TEXT, "de")
    r = w.song_messen("mein-lied")
    assert w.ablage.hole(r["auftrag"]).eingabe["sprache"] == "de"


def test_routen(w):
    with TestClient(app_bauen(bauen(w), 8148), base_url="http://127.0.0.1:8148") as client:
        r = client.get("/songs/mein-lied/video")
        assert r.status_code == 200 and r.json()["titel"] == "Mein Lied"
        assert client.get("/songs/..%5Cx/video").status_code == 404
        assert client.get("/songs/gibtsnicht/video").json()["ok"] is False

        r = client.post("/songs/mein-lied/messen", json={"sprache": "en", "kanal": "app"})
        assert w.ablage.hole(r.json()["auftrag"]).kanal == "app"
        assert client.post("/songs/A%20b/messen", json={}).status_code == 404
        assert client.post("/songs/mein-lied/messen", json=[1]).status_code == 400

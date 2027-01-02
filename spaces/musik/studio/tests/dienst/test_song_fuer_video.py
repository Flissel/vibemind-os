"""Der Song fuer den Video-Planer: Werkzeuge, Route, Auftrag `song_messen`."""

import json
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from djset.dienst.auftraege import Ablage
from djset.dienst.laeufer import _argumente
from djset.dienst.server import app_bauen, bauen
from djset.dienst.werkzeuge import PLANER_KANAL, Werkzeuge
from tests.dienst.test_server import _werkzeug_rufen
from tests.fixtures.make_audio import click_track
from tests.fixtures.trenner import HalbTrenner

TEXT = "[verse]\nBlaue Wagen rollen\nGruene Tueren stehen offen"


def _erkenner(pfad: Path, sprache: str):
    return [(1.0, 1.4, "Blaue"), (1.5, 1.9, "Wagen"), (2.0, 2.4, "rollen")]


@pytest.fixture
def w(tmp_path) -> Werkzeuge:
    tmp_path = tmp_path / "Daten Ordner"  # Leerzeichen: daran rissen Pfade im Fehlertext ab
    werkzeuge = Werkzeuge(tmp_path, Ablage(tmp_path), None, None, None, None,
                          reel_ordner=tmp_path / "reels")
    click_track(werkzeuge.bestand.eingang / "lied.wav", bpm=120.0, bars=4)
    werkzeuge.bestand.aufnehmen("lied.wav", "Mein Lied", "suno-eigen", date(2027, 1, 2))
    return werkzeuge


def test_ungemessener_song_sagt_was_fehlt_und_misst_nicht(w, monkeypatch):
    def verboten(*a, **k):
        raise AssertionError("song_fuer_video darf nicht messen")

    monkeypatch.setattr("djset.bestand.beat_times", verboten)
    r = w.song_fuer_video("mein-lied", kanal=PLANER_KANAL)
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

    r = w.song_fuer_video("mein-lied", kanal=PLANER_KANAL)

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


# ---------------------------------------------------------------- Pfade nur fuer den Planer


@pytest.fixture
def client(w):
    with TestClient(app_bauen(bauen(w), 8148), base_url="http://127.0.0.1:8148") as c:
        yield c


def _ohne_ordner(w, antwort: object) -> None:
    text = json.dumps(antwort, ensure_ascii=False)
    for teil in ("Daten Ordner", "Ordner", "songs", w.daten.parent.name, "/"):
        assert teil not in text, (teil, text)
    assert "\\" not in text, text


@pytest.mark.parametrize("kanal", ["telegram", "video-claw", "app", "mcp", "", "quatsch", None])
def test_jeder_andere_kanal_bekommt_nur_dateinamen(w, kanal):
    w.bestand.trennen("mein-lied", HalbTrenner())
    r = w.song_fuer_video("mein-lied", kanal=kanal)
    assert (r["song"], r["stimme"]) == ("mein-lied.wav", "mein-lied.stimme.wav")
    _ohne_ordner(w, r)


def test_ohne_kanal_gibt_es_nur_dateinamen(w):
    r = w.song_fuer_video("mein-lied")
    assert (r["song"], r["stimme"]) == ("mein-lied.wav", None)


@pytest.mark.parametrize("kopf", [
    {"X-Musik-Kanal": "telegram"}, {}, {"X-Musik-Kanal": "video-claw"}, {"X-Musik-Kanal": PLANER_KANAL},
])
def test_mcp_gibt_nie_einen_ordner_heraus(w, client, kopf):
    """Auch nicht, wer den Planer-Kanal in den Kopf schreibt."""
    w.bestand.trennen("mein-lied", HalbTrenner())
    ergebnis = _werkzeug_rufen(client, "song_fuer_video", {"song": "mein-lied"}, kopf)["result"]
    assert ergebnis["isError"] is False
    r = json.loads(ergebnis["content"][0]["text"])
    assert (r["song"], r["stimme"]) == ("mein-lied.wav", "mein-lied.stimme.wav")
    assert w.daten.name not in json.dumps(ergebnis)


def test_planer_route_liefert_volle_pfade(w, client):
    w.bestand.trennen("mein-lied", HalbTrenner())
    r = client.get("/songs/mein-lied/video").json()
    assert r["song"] == str(w.bestand.songs / "mein-lied.wav")
    assert r["stimme"] == str(w.bestand.songs / "mein-lied.stimme.wav")


def test_song_routen_haben_den_schutz_der_anderen(w, client):
    for kopf in ({"Host": "evil.example:8148"}, {"Origin": "http://evil.example"}):
        r = client.get("/songs/mein-lied/video", headers=kopf)
        assert r.status_code == 403 and "song" not in r.json()
        r = client.post("/songs/mein-lied/messen", json={"sprache": "de"}, headers=kopf)
        assert r.status_code == 403
    assert client.post("/songs/mein-lied/messen", content=b"{}",
                       headers={"Content-Type": "text/plain"}).status_code == 415
    assert w.ablage.alle() == []


def test_fehlertexte_verraten_keinen_ordner(w, monkeypatch):
    wav = w.bestand.songs / "mein-lied.wav"
    wav.write_bytes(b"kein ton")
    r = w.song_fuer_video("mein-lied")
    assert r["ok"] is False and "mein-lied.wav" in r["fehler"]
    _ohne_ordner(w, r)

    for pfad in (str(wav), wav.as_posix(), repr(str(wav)), str(wav).upper()):
        def kaputt(*a, pfad=pfad, **k):
            raise OSError(f"Zugriff verweigert: {pfad}")

        monkeypatch.setattr(w.bestand, "songtext_nachtragen", kaputt)
        monkeypatch.setattr(w.ablage, "anlegen", kaputt)
        for antwort in (w.songtext_nachtragen("mein-lied", TEXT), w.song_messen("mein-lied", "de")):
            assert antwort["ok"] is False
            _ohne_ordner(w, antwort)


def test_antworten_von_nachtragen_und_messen_ohne_ordner(w):
    _ohne_ordner(w, w.songtext_nachtragen("mein-lied", TEXT, "de"))
    bestellt = w.song_messen("mein-lied")
    _ohne_ordner(w, bestellt)
    a = w.ablage.hole(bestellt["auftrag"])
    a.zustand, a.grund = "gescheitert", f"Exit 1: Fehler: {w.bestand.songs / 'mein-lied.wav'}"
    w.ablage.speichern(a)
    _ohne_ordner(w, w.auftrag_zeigen(a.id))

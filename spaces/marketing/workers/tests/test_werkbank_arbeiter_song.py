"""Song-Reel im Werkbank-Arbeiter: Gliederung ohne Modell, Schalter, Musik-Dienst, Teile, Ton aus einem Guss. Kein Netz;
der Musik-Dienst ist nachgebaut, der Song erzeugt."""
import json
import subprocess
from datetime import date

import numpy as np
import pytest

from spaces.marketing.video_claw import musik_studio
from spaces.marketing.workers import songfiguren, songfilm, video_rendern, video_zusammen, werkbank_ablage, werkbank_song
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.strichfilm import FilmFehler
from spaces.marketing.workers.tests.song_hilfen import AUFTRAG, TEXTZEILEN, auftrag, song_daten
from spaces.marketing.workers.tests.test_werkbank_arbeiter import AID_A, F, werk, zeile  # noqa: F401 - Fixture
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import KurzApi
from spaces.marketing.workers.werkbank_kurzform import KurzformFehler

KURZVIDEO = {"form": "song", "song": AUFTRAG, "pfad": "knowledge/Konzepte/Song/Probe.html", "name": "Probe"}
EINGABE = {"thema": "Ampellied", "kurzvideo": KURZVIDEO}


def wirft(fehler):
    def f(*_a, **_kw):
        raise fehler
    return f


@pytest.fixture(scope="module")
def daten(tmp_path_factory):
    return song_daten(tmp_path_factory.mktemp("song"))


@pytest.fixture(scope="module")
def texte(daten):
    return songfilm.sprechtexte(songfilm.planen(AUFTRAG, daten))


class Lauf:
    """Ein Durchlauf mit nachgebautem Musik-Dienst; gezaehlt wird, wie oft er gefragt wird."""

    def __init__(self, f, daten):
        self.geholt, self.gezeichnet, self.antwort, self.hinweise = [], [], daten, []
        self.kw = {**f, "heute": lambda: date(2027, 1, 2), "song_holen": self.holen}

    def holen(self, song):
        self.geholt.append(song)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return self.antwort

    def __call__(self, api, **kw):
        return wa.ein_durchlauf(api, fragen=wirft(AssertionError("Modellweg beruehrt")), **{**self.kw, **kw})


@pytest.fixture
def lauf(F, tmp_path, monkeypatch, daten):  # noqa: F811
    monkeypatch.setenv(werkbank_song.AN_ENV, "1")
    monkeypatch.delenv(songfiguren.ORDNER_ENV, raising=False)
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path / "ablage")
    l = Lauf(F, daten)

    def rendern(film, ziel, teil=None):
        l.gezeichnet.append((ziel.name, teil, film.marke))
        ziel.write_bytes(b"mp4")
        return songfilm.Ergebnis(12.345, l.hinweise)
    monkeypatch.setattr(songfilm, "rendern", rendern)
    return l


@pytest.fixture
def api_mit(texte):
    def bauen(nr=1, **kw):
        z = [zeile(k, stand="clip_ok" if k < nr else "text_ok", sprechtext=t) for k, t in enumerate(texte, start=1)]
        w = werk(**{"eingabe": EINGABE, "stand": "text_ok", "mandant_name": "Beispiel", "szenen": z, **kw})
        return KurzApi([w], nehmen={AID_A: z[nr - 1]})
    return bauen


# --- Gliederung und Szenen --------------------------------------------------------------------------------------------

def test_kurzform_besteht_die_pruefung_der_werkbank_api(daten, texte, tmp_path, monkeypatch):
    pytest.importorskip("reportlab")          # die API zieht den PDF-Teil mit
    from spaces.marketing.api import werkbank
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path)
    k = werkbank_song.kurzform(AID_A, KURZVIDEO, lambda s: daten)
    gliederung, szenen = werkbank._kurzform_pruefen({"gliederung": k.gliederung, "szenen": k.szenen})
    assert [s["sprechtext"] for s in szenen] == texte and gliederung["titel"] == "AMPELLIED"
    punkte = [v["sagt"] for s in k.szenen for v in s["vorgabe"]]
    assert punkte[0] == "Kopfzeile: AMPELLIED" and punkte[1] == "Szenen: party, spiel, nah"
    assert punkte[-1] == "Schlusskarte: Immer noch rot? Schreib es auf."
    assert [v["nr"] for s in k.szenen for v in s["vorgabe"]] == list(range(1, len(punkte) + 1))


def test_langer_song_besteht_die_pruefung(daten, tmp_path, monkeypatch):
    pytest.importorskip("reportlab")
    from spaces.marketing.api import werkbank
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path)
    zeiten = [(t, t + 2.0) for t in range(4, 350, 4)]
    lang = {**daten, "sekunden": 355.0, "schlaege": [0.5 * i for i in range(710)],
            "textzeilen": [{"text": "Wir warten alle zusammen auf das gruene Licht", "ab": a, "bis": b, "sicher": True} for a, b in zeiten],
            "wortzeiten": [{"ab": a, "bis": b, "wort": "x"} for a, b in zeiten]}
    k = werkbank_song.kurzform(AID_A, KURZVIDEO, lambda s: lang)
    assert len(k.szenen) == 6
    werkbank._kurzform_pruefen({"gliederung": k.gliederung, "szenen": k.szenen})


def test_ein_song_auftrag_wird_ohne_modell_zu_szenen(lauf, texte):
    api = KurzApi([werk(eingabe=EINGABE)])
    assert lauf(api) == "gliederung"
    (aufruf,) = api.rufe("kurzform")
    assert [s["sprechtext"] for s in aufruf["szenen"]] == texte and lauf.geholt == ["ampellied"]
    assert json.loads(werkbank_ablage.song_datei(AID_A).read_text(encoding="utf-8"))["id"] == "ampellied"


@pytest.mark.parametrize("wert", ["", "0", "ja"])
def test_ausgeschaltet_wartet_alles_mit_einem_hinweis(lauf, api_mit, monkeypatch, wert):
    monkeypatch.setenv(werkbank_song.AN_ENV, wert)
    api = KurzApi([werk(eingabe=EINGABE)])
    lauf(api)
    lauf(api)
    assert api.rufe("kurzform") == [] and api.rufe("gliederung_aufgegeben") == [] and lauf.geholt == []
    assert [(h["key"], h["satz"]) for h in api.rufe("hinweis")] == [("song_aus_2027_01_02", werkbank_song.SATZ_AUS)]
    api = api_mit()
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and lauf.gezeichnet == []


def test_musik_dienst_weg_das_reel_wartet(lauf, api_mit):
    lauf.antwort = werkbank_song.SongWartet()
    api = KurzApi([werk(eingabe=EINGABE)])
    lauf(api)
    assert api.rufe("kurzform") == [] and api.rufe("gliederung_aufgegeben") == []
    assert [h["key"] for h in api.rufe("hinweis")] == ["song_dienst_2027_01_02"]
    api = api_mit()
    lauf(api)
    assert api.zaehlt("szene_nehmen") == 0 and api.zaehlt("szene_fehler") == 0


@pytest.mark.parametrize("kurzvideo, antwort, satz", [
    ({**KURZVIDEO, "song": auftrag(titel="")}, None, '"titel"'),
    ({**KURZVIDEO, "stimme": "x"}, None, 'Unbekanntes Feld "stimme"'),
    (KURZVIDEO, KurzformFehler(werkbank_song.SATZ_UNBEKANNT), "kennt diesen Song nicht"),
    (KURZVIDEO, "ohne_takt", "fehlen die Schläge"),
])
def test_unbrauchbarer_auftrag_wird_mit_satz_aufgegeben(lauf, daten, kurzvideo, antwort, satz):
    if antwort is not None:
        lauf.antwort = {**daten, "fehlt": ["schlaege"], "schlaege": None} if antwort == "ohne_takt" else antwort
    api = KurzApi([werk(eingabe={**EINGABE, "kurzvideo": kurzvideo})])
    assert lauf(api) == "fehler"
    assert satz in api.rufe("gliederung_aufgegeben")[0]["grund"]


@pytest.mark.parametrize("antwort, ausnahme", [
    ({"ok": False, "fehler": "x", "unerreichbar": True}, werkbank_song.SongWartet), ({"ok": False, "fehler": "C:/geheim"}, KurzformFehler)])
def test_song_holen_trennt_dienst_weg_von_unbekannt(monkeypatch, antwort, ausnahme):
    monkeypatch.setattr(musik_studio, "song_fuer_video", lambda s: antwort)
    with pytest.raises(ausnahme) as e:
        werkbank_song.song_holen("ampellied")
    assert "geheim" not in str(e.value)


# --- Szenen --------------------------------------------------------------------------------------------------------------

def test_teile_werden_gezeichnet_und_gemeldet(lauf, api_mit):
    for nr in (1, 2):
        api = api_mit(nr)
        assert lauf(api) == "clip"
        (clip,) = api.rufe("szene_clip")
        assert (clip["datei"], clip["dauer_s"], clip["stimme"], clip["engine"]) == (
            f"wb-0123abcd-s0{nr}-f0.mp4", round(12.345, 2), "song", "song")
        assert api.rufe("hochladen")[0]["existiert"] and api.zaehlt("selbst") >= 1
    assert lauf.gezeichnet == [("wb-0123abcd-s01-f0.mp4", 1, "Beispiel"), ("wb-0123abcd-s02-f0.mp4", 2, "Beispiel")]
    assert lauf.geholt == ["ampellied"]                            # der zweite Teil nimmt den abgelegten Stand


def test_hinweise_am_werk_nur_einmal_und_kurz_genug(lauf, api_mit):
    lauf.hinweise = ["Der Ordner fehlt. " * 30]
    api, zweiter = api_mit(1), api_mit(2)
    assert lauf(api) == "clip"
    api.werke, api.nehmen = zweiter.werke, zweiter.nehmen
    assert lauf(api) == "clip"
    (satz,) = [h["satz"] for h in api.rufe("hinweis") if h["key"] == "song_ersatz"]
    assert len(satz) <= 300


def test_geaenderter_song_ohne_ablage_laesst_die_szene_scheitern(lauf, api_mit, daten):
    lauf.antwort = {**daten, "textzeilen": [{**z, "text": z["text"] + " neu"} for z in daten["textzeilen"]]}
    api = api_mit()
    assert lauf(api) == "fehler"
    assert api.rufe("szene_fehler")[0]["grund"] == werkbank_song.SATZ_TEXT and lauf.gezeichnet == []


def test_filmfehler_wird_als_satz_gemeldet(lauf, api_mit, monkeypatch):
    monkeypatch.setattr(songfilm, "rendern", wirft(FilmFehler("Ein Satz.")))
    api = api_mit()
    assert lauf(api) == "fehler" and api.rufe("szene_fehler")[0]["grund"] == "Ein Satz."


def test_veralteter_clip_ist_kein_fehler(lauf, api_mit, monkeypatch):
    api = api_mit()
    monkeypatch.setattr(api, "szene_clip", wirft(ApiFehler(409, wa.STALE_CLIP)))
    lauf(api)
    assert api.zaehlt("szene_fehler") == 0


# --- fertiges Video ------------------------------------------------------------------------------------------------------

def test_ton_des_ganzen_nur_beim_song_reel(tmp_path):
    for eingabe in (None, {}, {"kurzvideo": {"form": "strich"}}, {"kurzvideo": {"punkte": []}}):
        assert werkbank_song.ton_des_ganzen({"auftrag": AID_A, "eingabe": eingabe}, tmp_path / "x.wav") is None
    assert list(tmp_path.iterdir()) == []


def test_ton_des_ganzen_ohne_dienst_ist_ein_klarer_fehler(tmp_path, monkeypatch):
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path)
    with pytest.raises(FilmFehler, match="Musik-Dienst"):
        werkbank_song.ton_des_ganzen({"auftrag": AID_A, "eingabe": EINGABE}, tmp_path / "x.wav",
                                     wirft(werkbank_song.SongWartet()))


def _klicks(pfad):
    """Die Zeiten der Klicks (1000 Hz) in einer Datei, in Sekunden ab Dateianfang."""
    roh = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(pfad), "-ac", "1", "-ar", "48000", "-af",
                          "highpass=f=900,highpass=f=900", "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL).stdout
    laut = np.abs(np.frombuffer(roh, dtype=np.int16).astype(float))
    i, aus = 0, []
    while i < len(laut):
        treffer = np.argmax(laut[i:] > 0.3 * laut.max())
        if laut[i + treffer] <= 0.3 * laut.max():
            break
        aus.append((i + treffer) / 48000)
        i += treffer + 9600
    return aus


def test_echte_teile_ergeben_ein_video_mit_dem_ganzen_song(daten, texte, tmp_path, monkeypatch):
    """Beide Teile wirklich zeichnen und zusammenfuegen: kein Bild zu viel oder zu wenig, jeder Klick an seinem Schlag."""
    monkeypatch.setattr(werkbank_ablage, "wurzel", lambda: tmp_path / "ablage")
    werkbank_song.kurzform(AID_A, KURZVIDEO, lambda s: daten)
    clips, dauern = [], []
    for nr, text in enumerate(texte, start=1):
        clips.append(tmp_path / f"wb-0123abcd-s{nr:02d}-f0.mp4")
        dauern.append(werkbank_song.teil_bauen(AUFTRAG, daten, nr, text, clips[-1]).dauer_s)

    class Api:
        fehler, fertig_teil, video = [], None, None
        def holen(self, aid, name, ziel):
            ziel.write_bytes(next(c for c in clips if c.name == name).read_bytes())
            return ziel.stat().st_size
        def hochladen(self, aid, name, pfad):
            self.video = tmp_path / "fertig.mp4"
            self.video.write_bytes(pfad.read_bytes())
        def fertig(self, aid, teil):
            self.fertig_teil = teil
        def hinweis(self, aid, key, satz):
            self.fehler.append(satz)
        def video_gescheitert(self, aid, versuch, grund):
            self.fehler.append(grund)
    api = Api()
    monkeypatch.setattr(video_zusammen, "musik_datei", wirft(AssertionError("Musikbett unter einem Song")))
    w = werk(eingabe=EINGABE, gliederung={"titel": "AMPELLIED", "hook": "x", "stufen": []}, szenen=[
        zeile(k, stand="clip_ok", sprechtext=t, clip_datei=c.name, dauer_s=round(d, 2))
        for k, (t, c, d) in enumerate(zip(texte, clips, dauern), start=1)])
    assert video_zusammen.fertigstellen(api, w, tmp_path / "bau") == "video", api.fehler
    p = video_rendern.pruefen(api.video)
    assert p["dauer_s"] == pytest.approx(14.0, abs=0.06) and p["fps"] == 30
    zahl = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries",
                           "stream=nb_read_packets,duration", "-of", "json", str(api.video)], capture_output=True, text=True).stdout
    spur = json.loads(zahl)["streams"][0]
    assert int(spur["nb_read_packets"]) == 420 and float(spur["duration"]) == pytest.approx(14.0, abs=0.005)
    klicks = _klicks(api.video)
    assert len(klicks) >= 24
    assert all(min(abs(k - s) for s in daten["schlaege"]) < 0.012 for k in klicks)
    assert not (tmp_path / "bau" / "wb-0123abcd-song.wav").exists()

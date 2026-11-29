"""Video-Stimme: Szene Satz fuer Satz sprechen lassen, Dauern aus den geschriebenen Daten, keine gemischten Stimmen."""
import io
import wave

import pytest

from spaces.marketing.workers import video_stimme as vs


def _wav(dauer_s: float, rate: int = 24000) -> bytes:
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * round(dauer_s * rate))
    return puffer.getvalue()


class Fake:
    """Ersetzt den HTTP-Aufruf: (status, kopf, rumpf). Merkt sich jede Nutzlast."""

    def __init__(self, dauer=(1.0,), ausfall_bei=None, rate=24000, raten=None, lokal=False, engine_je_satz=None):
        self.dauer, self.ausfall_bei, self.rate, self.raten, self.lokal = dauer, ausfall_bei, rate, raten, lokal
        self.engine_je_satz = engine_je_satz
        self.nutzlasten: list[dict] = []

    def __call__(self, nutzlast):
        self.nutzlasten.append(nutzlast)
        n = len(self.nutzlasten)
        if nutzlast["engine"] == "chatterbox" or self.lokal:
            nr = sum(1 for p in self.nutzlasten if p["engine"] == "chatterbox" or self.lokal)
            return 200, {"X-Ton-Engine": "chatterbox"}, _wav(self.dauer[(nr - 1) % len(self.dauer)], self.rate)
        if self.ausfall_bei == n:
            return 502, {"X-Ton-Engine-Fehler": "elevenlabs"}, b"ElevenLabs HTTP 429 geheim"
        engine = (self.engine_je_satz or {}).get(n, "elevenlabs")
        rate = (self.raten or {}).get(n, 44100 if engine == "elevenlabs" else self.rate)
        return 200, {"X-Ton-Engine": engine}, _wav(self.dauer[(n - 1) % len(self.dauer)], rate)

    def aufrufe_mit_engine(self, engine):
        return sum(1 for p in self.nutzlasten if p["engine"] == engine)


def test_dauern_und_startzeiten(tmp_path):
    fake = Fake(dauer=[1.0, 2.0, 0.5], lokal=True)
    g = vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert [round(s.start_s, 2) for s in g.saetze] == [0.0, 1.15, 3.3]
    assert [round(s.dauer_s, 2) for s in g.saetze] == [1.0, 2.0, 0.5]
    assert round(g.dauer_s, 2) == 3.8 and [s.text for s in g.saetze] == ["Eins.", "Zwei.", "Drei."]
    assert g.engine == "chatterbox" and g.rueckfall is False
    with wave.open(str(g.wav)) as w:    # Dauer kommt aus der geschriebenen Datei
        assert round(w.getnframes() / w.getframerate(), 2) == 3.8


def test_jeder_satz_bekommt_voriges_und_naechstes_als_kontext(tmp_path):
    fake = Fake(dauer=[0.5])
    vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert [(p["vorher"], p["text"], p["nachher"]) for p in fake.nutzlasten] == [
        ("", "Eins.", "Zwei."), ("Eins.", "Zwei.", "Drei."), ("Zwei.", "Drei.", "")]
    assert all(p["stimme"] == "eigene-c" and p["sprache"] == "de" and p["engine"] == "auto"
               for p in fake.nutzlasten)


def test_elevenlabs_szene_meldet_engine_ohne_rueckfall(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path, senden=Fake(dauer=[1.0, 1.0]))
    assert g.engine == "elevenlabs" and g.rueckfall is False


def test_ausfall_mitten_in_der_szene_spricht_alles_lokal(tmp_path):
    fake = Fake(dauer=[1.0, 1.0, 1.0], ausfall_bei=2)
    g = vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert g.engine == "chatterbox" and g.rueckfall is True
    assert fake.aufrufe_mit_engine("chatterbox") == 3        # alle drei neu, nichts gemischt
    assert len(g.saetze) == 3 and round(g.dauer_s, 2) == 3.3


def test_unterschiedliche_engines_in_einer_szene_werden_nicht_gemischt(tmp_path):
    fake = Fake(dauer=[1.0], engine_je_satz={2: "chatterbox"})
    g = vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert g.engine == "chatterbox" and g.rueckfall is True and fake.aufrufe_mit_engine("chatterbox") == 3


def test_abweichende_rate_wird_auf_48k_vereinheitlicht(tmp_path, monkeypatch):
    aufgerufen = []

    def resample(quelle, ziel):
        aufgerufen.append(quelle.name)
        with wave.open(str(quelle)) as w:
            sekunden = w.getnframes() / w.getframerate()
        ziel.write_bytes(_wav(sekunden, 48000))

    monkeypatch.setattr(vs, "_auf_48k", resample)
    fake = Fake(dauer=[1.0, 1.0], raten={1: 44100, 2: 24000}, engine_je_satz={1: "chatterbox", 2: "chatterbox"})
    g = vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path, senden=fake)
    assert aufgerufen and round(g.dauer_s, 2) == 2.15
    with wave.open(str(g.wav)) as w:
        assert w.getframerate() == 48000


def test_dienst_weg_ist_stimmefehler(tmp_path):
    def weg(nutzlast):
        raise ConnectionRefusedError("127.0.0.1:8138 /pfad/zum/geheimen/Text")
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins.", "eigene-c", tmp_path, senden=weg)
    assert "ConnectionRefusedError" in str(e.value) or "nicht erreichbar" in str(e.value)
    assert "geheim" not in str(e.value) and "8138" not in str(e.value)


def test_fehlerantwort_ist_stimmefehler_ohne_text_und_pfad(tmp_path):
    def kaputt(nutzlast):
        return 500, {}, b"Traceback C:\\geheim\\x.py Text: Eins."
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins.", "eigene-c", tmp_path, senden=kaputt)
    assert "500" in str(e.value) and "geheim" not in str(e.value) and "Eins" not in str(e.value)


def test_502_im_lokalen_durchlauf_ist_stimmefehler(tmp_path):
    def immer_502(nutzlast):
        return 502, {"X-Ton-Engine-Fehler": "elevenlabs"}, b""
    with pytest.raises(vs.StimmeFehler):
        vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path, senden=immer_502)


def test_leerer_text_und_kaputtes_audio(tmp_path):
    with pytest.raises(vs.StimmeFehler):
        vs.szene_sprechen("  ", "eigene-c", tmp_path, senden=Fake())
    with pytest.raises(vs.StimmeFehler):
        vs.szene_sprechen("Eins.", "eigene-c", tmp_path, senden=lambda p: (200, {"X-Ton-Engine": "chatterbox"}, b"kein wav"))


# --- Ohne Sprech-Dienst: direkt ueber ElevenLabs (WERKBANK_STIMME=elevenlabs) -------------------------------

def _wav(sekunden=1.0, rate=44100):
    import io
    import wave
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(sekunden * rate))
    return puffer.getvalue()


@pytest.fixture
def direkt(monkeypatch):
    from spaces.marketing.claw import ton_dienst
    monkeypatch.setenv("WERKBANK_STIMME", "ElevenLabs")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-schluessel")
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", '{"standard": "abcDEF123456"}')
    monkeypatch.setattr(ton_dienst, "_stille_gekuerzt", lambda wav: wav)
    rufe = []

    def sprechen(text, sprache, stimme, oeffnen=None, vorher="", nachher=""):
        rufe.append({"text": text, "sprache": sprache, "stimme": stimme, "vorher": vorher, "nachher": nachher})
        return _wav()
    monkeypatch.setattr(ton_dienst, "sprechen_elevenlabs", sprechen)
    return rufe


def test_direkt_spricht_jeden_satz_ueber_elevenlabs_ohne_dienst(tmp_path, direkt, monkeypatch):
    monkeypatch.setattr(vs, "_post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("der Sprech-Dienst wurde gerufen")))
    g = vs.szene_sprechen("Eins. Zwei. Drei.", "standard", tmp_path)
    assert g.engine == "elevenlabs" and g.rueckfall is False and len(g.saetze) == 3
    assert [r["text"] for r in direkt] == ["Eins.", "Zwei.", "Drei."]
    assert direkt[1]["vorher"] == "Eins." and direkt[1]["nachher"] == "Drei." and direkt[0]["stimme"] == "standard"
    assert abs(g.dauer_s - (3.0 + 2 * vs.PAUSE_S)) < 0.01 and g.wav.is_file()


def test_direkt_ausfall_von_elevenlabs_ist_ein_klarer_fehler_ohne_lokale_stimme(tmp_path, direkt, monkeypatch):
    from spaces.marketing.claw import ton_dienst

    def kaputt(*a, **k):
        raise ton_dienst.ElevenLabsFehler("ElevenLabs HTTP 401")
    monkeypatch.setattr(ton_dienst, "sprechen_elevenlabs", kaputt)
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins. Zwei.", "standard", tmp_path)
    assert "ElevenLabs" in e.value.grund and "lokale Stimme" in e.value.grund and "Eins" not in e.value.grund


def test_direkt_ohne_schluessel_scheitert_vor_dem_ersten_aufruf(tmp_path, direkt, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(vs, "_schluessel_laden", lambda: False)
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins.", "standard", tmp_path)
    assert "Schluessel" in e.value.grund and direkt == []


def test_direkt_bereit_nur_mit_schluessel_und_stimme(direkt, monkeypatch):
    assert vs.stimme_bereit() is True
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", "")
    assert vs.stimme_bereit() is False
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", '{"standard": "abcDEF123456"}')
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(vs, "_schluessel_laden", lambda: False)
    assert vs.stimme_bereit() is False


def test_ohne_schalter_bleibt_der_weg_ueber_den_dienst(tmp_path, monkeypatch):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    gerufen = []

    def dienst(nutzlast, url=None):
        gerufen.append(nutzlast["engine"])
        return 200, {"X-Ton-Engine": "chatterbox"}, _wav(rate=24000)
    monkeypatch.setattr(vs, "_post", dienst)
    g = vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path)
    assert gerufen == ["auto", "auto"] and g.engine == "chatterbox"


def test_schluessel_wird_aus_der_env_datei_gelesen_und_nie_gezeigt(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    wurzel = tmp_path / "a" / "b" / "c" / "d"
    wurzel.mkdir(parents=True)
    (tmp_path / ".env").write_text("ANDERES=1\r\nELEVENLABS_API_KEY= 'geheim-123' \r\n", encoding="utf-8")
    monkeypatch.setattr(vs, "__file__", str(wurzel / "video_stimme.py"))
    assert vs._schluessel_laden() is True
    import os
    assert os.environ["ELEVENLABS_API_KEY"] == "geheim-123"
    assert "geheim" not in capsys.readouterr().out
    monkeypatch.delenv("ELEVENLABS_API_KEY")

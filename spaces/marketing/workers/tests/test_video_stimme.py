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


def test_ausfall_mitten_in_der_szene_ist_stimmefehler_ohne_ersatzstimme(tmp_path):
    """Pruefer 15.12.: in der Werkbank gibt es keine Ersatzstimme. Faellt ElevenLabs im Dienst-Modus aus, endet die
    Szene mit einem klaren Satz (wie im Direktmodus); "Nochmal versuchen" loest sie erneut aus."""
    fake = Fake(dauer=[1.0, 1.0, 1.0], ausfall_bei=2)
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert fake.aufrufe_mit_engine("chatterbox") == 0 and len(fake.nutzlasten) == 2     # nach dem Ausfall nichts mehr
    assert "ElevenLabs" in e.value.grund and "Ersatzstimme" in e.value.grund and "Eins" not in e.value.grund
    assert "geheim" not in e.value.grund and e.value.elevenlabs is True
    assert not (tmp_path / "stimme.wav").exists()


def test_elevenlabs_liefert_nichts_kein_lokales_sprechen(tmp_path):
    def immer_ausfall(nutzlast):
        assert nutzlast["engine"] == "auto", "lokal nachgesprochen"
        return 502, {"X-Ton-Engine-Fehler": "elevenlabs"}, b""
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path, senden=immer_ausfall)
    assert e.value.elevenlabs is True


def test_unterschiedliche_engines_in_einer_szene_sind_stimmefehler(tmp_path):
    fake = Fake(dauer=[1.0], engine_je_satz={2: "chatterbox"})
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Eins. Zwei. Drei.", "eigene-c", tmp_path, senden=fake)
    assert fake.aufrufe_mit_engine("chatterbox") == 0 and "einheitliche" in e.value.grund
    assert e.value.elevenlabs is True                       # ElevenLabs hat Saetze gesprochen (bezahlt)


def test_lokale_stimme_von_anfang_an_bleibt_unberuehrt(tmp_path):
    fake = Fake(dauer=[1.0], lokal=True)
    g = vs.szene_sprechen("Eins. Zwei.", "eigene-c", tmp_path, senden=fake)
    assert g.engine == "chatterbox" and g.rueckfall is False and len(fake.nutzlasten) == 2
    assert all(p["engine"] == "auto" for p in fake.nutzlasten)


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


# --- Tagesgrenze fuer ElevenLabs (Brief 5, 15.12.): Zaehler am PC, eine Zeile je gesprochener Szene ----------

def test_tagesgrenze_aus_der_einstellung(monkeypatch, caplog):
    monkeypatch.setattr(vs, "_GRENZE_GEWARNT", False)
    monkeypatch.delenv("WERKBANK_ELEVENLABS_TAG", raising=False)
    assert vs.tagesgrenze() == 40
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", " 12 ")
    assert vs.tagesgrenze() == 12
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "0")
    assert vs.tagesgrenze() == 0
    caplog.set_level("WARNING")
    for kaputt in ("vierzig-x7", "-3", "1.5", "1e3", "99999999"):
        monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", kaputt)
        assert vs.tagesgrenze() == 40, kaputt
    warnungen = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnungen) == 1 and "WERKBANK_ELEVENLABS_TAG" in warnungen[0]
    assert not any(k in warnungen[0] for k in ("vierzig", "-3", "1.5", "1e3", "9999"))    # ohne Inhalt


def test_zaehler_zeile_ohne_text_und_zaehlt_nur_sprechen(tmp_path):
    from datetime import date, datetime
    z = vs.Tageszaehler(ordner=tmp_path / "el", heute=lambda: date(2026, 12, 15),
                        jetzt=lambda: datetime(2026, 12, 15, 9, 30, 0))
    assert z.stand() == (0, False)                                # noch keine Datei: nichts gezaehlt
    z.buchen("sprechen", "0123abcd", 3, "direkt", "begonnen")
    z.buchen("ergebnis", "0123abcd", 3, "direkt", "ok")
    z.buchen("sprechen", "feedbeef", 1, "dienst", "ok")
    datei = tmp_path / "el" / "2026-12-15.jsonl"
    zeilen = [__import__("json").loads(r) for r in datei.read_text(encoding="utf-8").splitlines() if r.strip()]
    assert zeilen[0] == {"art": "sprechen", "zeit": "2026-12-15T09:30:00", "auftrag": "0123abcd", "szene": 3,
                         "weg": "direkt", "ergebnis": "begonnen"}
    assert z.stand() == (2, True)
    datei.write_text(datei.read_text(encoding="utf-8") + "{halb", encoding="utf-8")
    assert z.stand()[0] == 3                                      # eine kaputte Zeile zaehlt vorsichtshalber mit


def test_zaehler_neuer_tag_beginnt_bei_null(tmp_path):
    from datetime import date
    tag = {"d": date(2026, 12, 15)}
    z = vs.Tageszaehler(ordner=tmp_path, heute=lambda: tag["d"])
    for nr in range(5):
        z.buchen("sprechen", "0123abcd", nr, "direkt", "begonnen")
    assert z.stand()[0] == 5
    tag["d"] = date(2026, 12, 16)
    assert z.stand() == (0, False)


def test_zaehler_kaputt_oder_nicht_schreibbar_ist_zaehlerfehler(tmp_path):
    from datetime import date
    heute = date(2026, 12, 15)
    (tmp_path / "a" / "2026-12-15.jsonl").mkdir(parents=True)      # die Tagesdatei ist ein Ordner: nicht lesbar
    z = vs.Tageszaehler(ordner=tmp_path / "a", heute=lambda: heute)
    with pytest.raises(vs.ZaehlerFehler):
        z.stand()
    with pytest.raises(vs.ZaehlerFehler):
        z.buchen("sprechen", "0123abcd", 1, "direkt", "begonnen")
    (tmp_path / "b").write_text("kein Ordner", encoding="utf-8")   # der Zaehlordner ist eine Datei
    z = vs.Tageszaehler(ordner=tmp_path / "b", heute=lambda: heute)
    with pytest.raises(vs.ZaehlerFehler):
        z.schreibbar()
    with pytest.raises(vs.ZaehlerFehler):
        z.buchen("sprechen", "0123abcd", 1, "direkt", "begonnen")


def test_zaehler_liegt_neben_der_abo_tagesdatei(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert vs.Tageszaehler().ordner() == tmp_path / "VibeMind" / "elevenlabs_tag"


# --- Aussprache je Firma (Brief 6): beide Sprechwege bekommen dieselbe verbundene Liste, Untertitel Originaltext ---

def _gemeinsame_datei(tmp_path, monkeypatch, eintraege: dict):
    import json
    datei = tmp_path / "gemeinsam.json"
    datei.write_text(json.dumps(eintraege), encoding="utf-8")
    monkeypatch.setenv("TON_AUSSPRACHE", str(datei))
    return datei


def test_dienst_weg_bekommt_die_verbundene_liste_und_untertitel_bleiben(tmp_path, monkeypatch):
    datei = _gemeinsame_datei(tmp_path, monkeypatch, {"Abc": "gemeinsam", "Xyz": "iks"})
    vorher = datei.read_bytes()
    fake = Fake(dauer=[0.5], lokal=True)
    g = vs.szene_sprechen("Abc ist da. Xyz auch.", "eigene-c", tmp_path / "s", senden=fake,
                          aussprache={"Abc": "a-be-ze"})
    soll = {"Abc": "a-be-ze", "Xyz": "iks"}                       # die Firma geht vor
    assert [p["aussprache"] for p in fake.nutzlasten] == [soll, soll]
    assert [p["text"] for p in fake.nutzlasten] == ["Abc ist da.", "Xyz auch."]     # ersetzt wird im Dienst
    assert [s.text for s in g.saetze] == ["Abc ist da.", "Xyz auch."]               # Untertitel: Originaltext
    assert datei.read_bytes() == vorher


def test_dienst_weg_ohne_firmenliste_gilt_die_gemeinsame(tmp_path, monkeypatch):
    _gemeinsame_datei(tmp_path, monkeypatch, {"Xyz": "iks"})
    fake = Fake(dauer=[0.5], lokal=True)
    vs.szene_sprechen("Xyz.", "eigene-c", tmp_path / "s", senden=fake, aussprache={})
    assert fake.nutzlasten[0]["aussprache"] == {"Xyz": "iks"}
    fake = Fake(dauer=[0.5], lokal=True)
    vs.szene_sprechen("Xyz.", "eigene-c", tmp_path / "t", senden=fake)          # ohne Angabe wie bisher: kein Feld
    assert "aussprache" not in fake.nutzlasten[0]


def test_direkt_weg_bekommt_dieselbe_verbundene_liste(tmp_path, monkeypatch):
    from spaces.marketing.claw import ton_dienst
    _gemeinsame_datei(tmp_path, monkeypatch, {"Abc": "gemeinsam", "Xyz": "iks"})
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-schluessel")
    monkeypatch.setattr(ton_dienst, "_stille_gekuerzt", lambda wav: wav)
    rufe = []

    def sprechen(text, sprache, stimme, oeffnen=None, vorher="", nachher="", aussprache=None):
        rufe.append((text, aussprache))
        return _wav()
    monkeypatch.setattr(ton_dienst, "sprechen_elevenlabs", sprechen)
    g = vs.szene_sprechen("Abc ist da. Xyz auch.", "standard", tmp_path / "s", aussprache={"Abc": "a-be-ze"})
    soll = {"Abc": "a-be-ze", "Xyz": "iks"}
    assert rufe == [("Abc ist da.", soll), ("Xyz auch.", soll)]
    assert [s.text for s in g.saetze] == ["Abc ist da.", "Xyz auch."]


def test_firmenliste_mit_rueckstrich_geht_woertlich_an_elevenlabs(tmp_path, monkeypatch):
    """Durch szene_sprechen (Direktmodus): Eine Lautung mit Rueckstrich aus der Firmenliste geht woertlich in den
    Text an ElevenLabs; kein Fehler, die Untertitel behalten den Originaltext."""
    import json
    from spaces.marketing.claw import ton_dienst
    _gemeinsame_datei(tmp_path, monkeypatch, {})
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-schluessel")
    monkeypatch.setenv("ELEVENLABS_FORMAT", "pcm_44100")
    monkeypatch.setattr(ton_dienst, "_stille_gekuerzt", lambda wav: wav)
    monkeypatch.setattr(ton_dienst, "elevenlabs_stimme", lambda stimme: "stimme-test")
    gesendet = []

    class _Antwort:
        def __init__(self, anfrage):
            gesendet.append(json.loads(anfrage.data.decode("utf-8"))["text"])

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"\x01\x00" * 4410

    echt = ton_dienst.sprechen_elevenlabs
    monkeypatch.setattr(ton_dienst, "sprechen_elevenlabs",
                        lambda *a, **k: echt(*a, **{**k, "oeffnen": lambda anfrage, timeout=None: _Antwort(anfrage)}))
    g = vs.szene_sprechen("Abc ist da.", "standard", tmp_path / "s", aussprache={"Abc": "x\\1 a\\b"})
    assert gesendet == ["x\\1 a\\b ist da."]
    assert [s.text for s in g.saetze] == ["Abc ist da."]


# --- Bekannte Stimmen am Sprech-Rechner (Brief 9): nur Schluesselnamen, nie IDs ---------------------------------------
# Die Werte unten sind erfundene Platzhalter in der Form einer ID; sie duerfen nirgends im Ergebnis auftauchen.

PLATZHALTER_A, PLATZHALTER_B = "PlatzhalterIdEins1", "PlatzhalterIdZwei2"


def test_bekannte_stimmen_direkt_nur_namen(monkeypatch):
    import json
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", json.dumps({
        "standard": PLATZHALTER_A, "eigene-b": PLATZHALTER_B, "Gross": PLATZHALTER_A, "kaputt": "kurz",
        "leer": "", "zahl": 5, "x" * 33: PLATZHALTER_A}))
    st = vs.bekannte_stimmen()
    assert st.namen == frozenset({"standard", "eigene-b"}) and st.standard_ersatz is True
    assert PLATZHALTER_A not in repr(st) and PLATZHALTER_B not in repr(st)


@pytest.mark.parametrize("roh", ["", "kein json", "[1, 2]", '"text"'])
def test_bekannte_stimmen_direkt_ohne_liste(monkeypatch, roh):
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", roh)
    assert vs.bekannte_stimmen() == vs.Stimmen(frozenset(), True)


def test_bekannte_stimmen_dienst_aus_dem_stimmenordner(monkeypatch, tmp_path):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    for name in ("eigene-a.wav", "eigene_b.wav", "Gross.wav", "notiz.txt", "a b.wav"):
        (tmp_path / name).write_bytes(b"RIFF")
    (tmp_path / "ordner.wav").mkdir()
    monkeypatch.setenv("TON_STIMMEN_ORDNER", str(tmp_path))
    st = vs.bekannte_stimmen()
    assert st.namen == frozenset({"eigene-a", "eigene_b", "standard"}) and st.standard_ersatz is False


def test_bekannte_stimmen_dienst_ohne_ordner_nicht_feststellbar(monkeypatch, tmp_path):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    monkeypatch.delenv("TON_STIMMEN_ORDNER", raising=False)
    assert vs.bekannte_stimmen() == vs.Stimmen(None, False)
    monkeypatch.setenv("TON_STIMMEN_ORDNER", str(tmp_path / "fehlt"))
    assert vs.bekannte_stimmen() == vs.Stimmen(None, False)

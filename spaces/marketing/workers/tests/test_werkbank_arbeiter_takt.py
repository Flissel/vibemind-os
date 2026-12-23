"""Werkbank-Arbeiter im Takt (22.12.2026): hochkant spricht er jede Szene im Takt, die letzte Szene des Werks
bekommt den Endhalt; quer bleibt der Aufruf von `sprechen` wie bisher. Stimme und Rendern sind Attrappen."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.workers import video_takt
from spaces.marketing.workers import werkbank_arbeiter as arbeiter
from spaces.marketing.workers.tests.test_werkbank_arbeiter import BILD, KONTEXT, SATZ, FakeApi, werk, zeile


class TaktApi(FakeApi):
    """Wie FakeApi; szene_nehmen vergibt wie der Server die offene Szene mit der kleinsten nr und stellt sie auf
    wird_erzeugt (ohne Leihe), so nimmt ein zweiter Aufruf die naechste."""

    def anlegen(self, w: dict) -> dict:
        self.werke.append(w)
        return w

    def szene_nehmen(self, aid):
        self._("szene_nehmen", aid=aid)
        for w in self.werke:
            if w["auftrag"] != aid:
                continue
            offen = [s for s in w["szenen"] if s.get("stand") == "text_ok" and s.get("fehler") is None]
            if offen:
                s = min(offen, key=lambda s: s["nr"])
                s["stand"] = "wird_erzeugt"
                return dict(s)
        return None


class Sprechen:
    """Attrappe fuer szene_sprechen: merkt die Schluesselwoerter jedes Aufrufs und, ob vorher schon eine Aufnahme im
    Ordner lag. Im Takt liefert sie takt=True und die eingestellte Herkunft der Wort-Zeiten."""

    def __init__(self, quelle: str):
        self.quelle, self.schluessel, self.vorher_da = quelle, [], []

    def __call__(self, text, stimme, ordner, **kw):
        self.schluessel.append(kw)
        wav = Path(ordner) / "stimme.wav"
        self.vorher_da.append(wav.exists())
        Path(ordner).mkdir(parents=True, exist_ok=True)
        wav.write_bytes(b"RIFF")
        takt = kw.get("takt") is True
        return SimpleNamespace(saetze=[1, 2, 3, 4], engine="elevenlabs", rueckfall=False, wav=wav, dauer_s=12.0,
                               takt=takt, worte_quelle=self.quelle if takt else "")


class Rendern:
    def __init__(self):
        self.gesprochen = []

    def __call__(self, szene, gesprochen, marke, ordner, ziel):
        self.gesprochen.append(gesprochen)
        Path(ziel).write_bytes(b"mp4")
        return 12.04


def _lauf(api, tmp_path, quelle: str) -> arbeiter._Lauf:
    return arbeiter._Lauf(api, fragen=None, kontext=lambda *a, **k: KONTEXT, sprechen=Sprechen(quelle),
                          rendern=Rendern(), fertigstellen=None, warte=lambda s: None, marke=lambda m: {},
                          ordner=lambda aid8, nr: tmp_path / aid8 / f"s{nr}", brief=lambda: "Brief",
                          jetzt=lambda: 0.0, heute=date.today)


def _szene(nr: int, stand: str = "text_ok", **kw) -> dict:
    return zeile(nr, stand=stand, sprechtext=SATZ, bild=BILD, **kw)


@pytest.fixture
def api():
    return TaktApi()


@pytest.fixture
def lauf(api, tmp_path):
    return _lauf(api, tmp_path, "erkannt")


@pytest.fixture
def lauf_geschaetzt(api, tmp_path):
    return _lauf(api, tmp_path, "geschaetzt")


@pytest.fixture
def werk_quer(api):
    return api.anlegen(werk(stand="text_ok", szenen=[_szene(1), _szene(2, stand="geplant")]))


@pytest.fixture
def werk_hoch(api):
    return api.anlegen(werk(stand="text_ok", szenen=[_szene(1, format="hoch"), _szene(2, "geplant", format="hoch")]))


@pytest.fixture
def werk_hoch_zwei_szenen(api):
    return api.anlegen(werk(stand="text_ok", szenen=[_szene(1, format="hoch"), _szene(2, format="hoch")]))


# --- Tests des Auftrags ----------------------------------------------------------------------------------------

def test_querformat_ruft_sprechen_wie_bisher(lauf, werk_quer):
    arbeiter._erzeugen(lauf, werk_quer)
    assert set(lauf.sprechen.schluessel[0]) == {"aussprache"}


def test_hochformat_spricht_im_takt_und_nur_die_letzte_szene_haelt(lauf, werk_hoch_zwei_szenen):
    arbeiter._erzeugen(lauf, werk_hoch_zwei_szenen)                 # nimmt Szene 1
    assert lauf.sprechen.schluessel[0]["takt"] is True and lauf.sprechen.schluessel[0]["endhalt_s"] == 0
    arbeiter._erzeugen(lauf, werk_hoch_zwei_szenen)                 # nimmt Szene 2, die letzte
    assert lauf.sprechen.schluessel[1]["endhalt_s"] == video_takt.ENDHALT_S


def test_geschaetzte_wort_zeiten_geben_eine_warnzeile_und_einen_clip(lauf_geschaetzt, werk_hoch, caplog):
    assert arbeiter._erzeugen(lauf_geschaetzt, werk_hoch) == "clip"
    assert any("geschaetzt" in r.message and "Szene 1" in r.message for r in caplog.records)


# --- Randfaelle --------------------------------------------------------------------------------------------------

def test_querformat_ausdruecklich_ruft_sprechen_wie_bisher(lauf, api):
    w = api.anlegen(werk(stand="text_ok", szenen=[_szene(1, format="quer")]))
    assert arbeiter._erzeugen(lauf, w) == "clip"
    assert lauf.sprechen.schluessel == [{"aussprache": {}}]


def test_hochformat_takt_geht_ans_rendern(lauf, werk_hoch):
    """Das Ergebnis des Sprechens im Takt geht unveraendert an rendern (dort entscheidet gesprochen.takt)."""
    assert arbeiter._erzeugen(lauf, werk_hoch) == "clip"
    assert set(lauf.sprechen.schluessel[0]) == {"aussprache", "takt", "endhalt_s"}
    assert lauf.rendern.gesprochen[0].takt is True


def test_mittlere_von_drei_szenen_haelt_nicht(lauf, api):
    """Die letzte Szene ist die hoechste nr unter allen Szenen des Werks (wie erklaer_rahmen sie zaehlt), nicht die
    letzte der Liste und nicht die letzte noch offene."""
    w = api.anlegen(werk(stand="text_ok", szenen=[_szene(3, "geplant", format="hoch"),
                                                  _szene(1, "fertig", format="hoch"), _szene(2, format="hoch")]))
    assert arbeiter._erzeugen(lauf, w) == "clip"
    assert lauf.sprechen.schluessel == [{"aussprache": {}, "takt": True, "endhalt_s": 0.0}]


def test_letzte_szene_haelt_auch_wenn_sie_vorne_in_der_liste_steht(lauf, api):
    w = api.anlegen(werk(stand="text_ok", szenen=[_szene(3, format="hoch"), _szene(1, "fertig", format="hoch"),
                                                  _szene(2, "fertig", format="hoch")]))
    assert arbeiter._erzeugen(lauf, w) == "clip"
    assert lauf.sprechen.schluessel[0]["endhalt_s"] == video_takt.ENDHALT_S


def test_warnzeile_einmal_je_szene_ohne_text(lauf_geschaetzt, werk_hoch, caplog):
    caplog.set_level(logging.INFO, logger="werkbank_arbeiter")
    arbeiter._erzeugen(lauf_geschaetzt, werk_hoch)
    zeilen = [r for r in caplog.records if "geschaetzt" in r.message]
    assert len(zeilen) == 1 and zeilen[0].levelno == logging.WARNING
    assert zeilen[0].message == "Wort-Zeiten geschaetzt (Szene 1)"
    assert SATZ.split()[0] not in zeilen[0].message and "anna" not in zeilen[0].message


def test_erkannte_wort_zeiten_ohne_warnzeile(lauf, werk_hoch, caplog):
    assert arbeiter._erzeugen(lauf, werk_hoch) == "clip"
    assert not any("geschaetzt" in r.message for r in caplog.records)


@pytest.mark.parametrize("szenen, nr, haelt", [
    ([], 1, True),                                                  # Momentaufnahme ohne Szenen: die eigene ist letzte
    ([{"nr": 1}, {"nr": 2}], 3, True),                              # die eigene fehlt noch in der Momentaufnahme
    ([{"nr": 1}, {"nr": 3}], 3, True),
    ([{"nr": 1}, {"nr": 3}], 2, False),
    ([{"nr": "4"}, None, {"nr": 1}], 2, True),                      # nur ganzzahlige nr zaehlen
])
def test_takt_fuer_zaehlt_die_eigene_szene_mit(szenen, nr, haelt):
    """Schlusswelle D3: die eigene Szene zaehlt immer mit, auch wenn die Momentaufnahme des Werks sie nicht (mehr)
    nennt oder leer ist."""
    takt = arbeiter._takt_fuer({"szenen": szenen}, {"format": "hoch"}, nr)
    assert takt == {"takt": True, "endhalt_s": video_takt.ENDHALT_S if haelt else 0.0}


def _stille_wav_bytes(sekunden: float = 1.0, rate: int = 24000) -> bytes:
    import io
    import wave
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * round(sekunden * rate))
    return puffer.getvalue()


def test_bezahlt_gesprochen_und_zuschnitt_scheitert_wird_gebucht(api, werk_hoch, tmp_path, monkeypatch):
    """Schlusswelle C: der Dienst spricht ueber die bezahlte Stimme, der Zuschnitt im Takt findet keine Sprache. Die
    Szene scheitert, aber das Sprechen ist gebucht und der Tageszaehler gilt ab jetzt auch fuer den Dienst."""
    from spaces.marketing.workers import video_stimme
    from spaces.marketing.workers.tests.test_werkbank_arbeiter import _tag_zeilen, _zaehler
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)                 # ueber den Sprech-Dienst
    gesendet = []

    def senden(nutzlast):
        gesendet.append(nutzlast["engine"])
        return 200, {"X-Ton-Engine": "elevenlabs"}, _stille_wav_bytes()

    def sprechen(text, stimme, ordner, aussprache=None, **kw):     # der echte Weg, nur der Sendeweg ist ersetzt
        return video_stimme.szene_sprechen(text, stimme, ordner, senden=senden, **kw)

    zaehler = _zaehler(tmp_path / "el")
    c = arbeiter._Lauf(api, fragen=None, kontext=lambda *a, **k: KONTEXT, sprechen=sprechen, rendern=Rendern(),
                       fertigstellen=None, warte=lambda s: None, marke=lambda m: {},
                       ordner=lambda aid8, nr: tmp_path / aid8 / f"s{nr}", brief=lambda: "Brief", jetzt=lambda: 0.0,
                       heute=date.today, tageszaehler=zaehler)
    assert arbeiter._erzeugen(c, werk_hoch) == "fehler"
    assert gesendet and c.rendern.gesprochen == []
    assert [(r["art"], r["weg"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")] == [
        ("sprechen", "dienst", "fehler")]
    assert c.gedaechtnis["tag_dienst"] == date.today().isoformat()


def test_bezahlt_gesprochen_und_schreiben_scheitert_wird_gebucht(api, werk_hoch, tmp_path, monkeypatch):
    """Nachrunde: scheitert nach dem bezahlten Sprechen das Schreiben der Aufnahme im Takt (OSError), ist das Sprechen
    trotzdem gebucht und der Tageszaehler gilt ab jetzt auch fuer den Dienst."""
    from spaces.marketing.workers import video_stimme
    from spaces.marketing.workers.tests.test_werkbank_arbeiter import _tag_zeilen, _zaehler
    from spaces.marketing.workers.tests.ton_helfer import als_wav, stille, ton
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)

    def senden(nutzlast):
        return 200, {"X-Ton-Engine": "elevenlabs"}, als_wav(stille(0.05) + ton(1.0) + stille(0.24))

    def sprechen(text, stimme, ordner, aussprache=None, **kw):
        (Path(ordner) / "satz-01.wav").mkdir(parents=True)         # dort laesst sich keine Datei schreiben
        return video_stimme.szene_sprechen(text, stimme, ordner, senden=senden, **kw)

    zaehler = _zaehler(tmp_path / "el")
    c = arbeiter._Lauf(api, fragen=None, kontext=lambda *a, **k: KONTEXT, sprechen=sprechen, rendern=Rendern(),
                       fertigstellen=None, warte=lambda s: None, marke=lambda m: {},
                       ordner=lambda aid8, nr: tmp_path / aid8 / f"s{nr}", brief=lambda: "Brief", jetzt=lambda: 0.0,
                       heute=date.today, tageszaehler=zaehler)
    assert arbeiter._erzeugen(c, werk_hoch) == "fehler"
    assert [(r["art"], r["weg"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")] == [
        ("sprechen", "dienst", "fehler")]
    assert c.gedaechtnis["tag_dienst"] == date.today().isoformat()


@pytest.mark.parametrize("engine, bezahlt", [("elevenlabs", True), ("lokal", False)])
def test_schreibfehler_im_takt_wird_stimmefehler_mit_dem_weg(tmp_path, engine, bezahlt):
    from spaces.marketing.workers import video_stimme
    from spaces.marketing.workers.tests.ton_helfer import als_wav, stille, ton
    (tmp_path / "satz-01.wav").mkdir(parents=True)                # die Aufnahme laesst sich nicht schreiben
    roh = als_wav(stille(0.05) + ton(1.0) + stille(0.24))
    with pytest.raises(video_stimme.StimmeFehler) as fehler:
        video_stimme.szene_sprechen("Eins.", "s", tmp_path, senden=lambda n: (200, {"X-Ton-Engine": engine}, roh),
                                    takt=True, erkenner=lambda p, s: None)
    assert fehler.value.elevenlabs is bezahlt and str(tmp_path) not in fehler.value.grund


def test_takt_fehler_traegt_die_wahrheit_ueber_den_gesprochenen_weg(tmp_path):
    from spaces.marketing.workers import video_stimme
    for engine, bezahlt in (("elevenlabs", True), ("chatterbox", False)):
        with pytest.raises(video_stimme.StimmeFehler) as fehler:
            video_stimme.szene_sprechen("Ein Satz.", "x", tmp_path / engine, takt=True,
                                        senden=lambda n, e=engine: (200, {"X-Ton-Engine": e}, _stille_wav_bytes()))
        assert "ohne hörbare Sprache" in fehler.value.grund and fehler.value.elevenlabs is bezahlt


def test_alte_aufnahme_ohne_takt_wird_nicht_wiederverwendet(lauf, werk_hoch, tmp_path):
    """Liegt von einem frueheren Versuch noch eine Aufnahme (ohne Takt) im Ordner der Szene, wird sie vor dem Sprechen
    entfernt und die Szene im Takt neu gesprochen; sie gilt nie als Takt-Aufnahme."""
    alt = tmp_path / "0123abcd" / "s1"
    alt.mkdir(parents=True)
    (alt / "stimme.wav").write_bytes(b"RIFF-alt")
    assert arbeiter._erzeugen(lauf, werk_hoch) == "clip"
    assert lauf.sprechen.vorher_da == [False]
    assert lauf.sprechen.schluessel[0]["takt"] is True and lauf.rendern.gesprochen[0].takt is True

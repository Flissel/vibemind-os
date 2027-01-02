"""Stimmen der Strich-Reels: Zuordnung, Erlaubnis und der Vermerk vor dem Senden. Gesprochen wird nie."""
import functools
import io
import json
import wave

import pytest

from spaces.marketing.workers import strich_lesen, strich_stimmen, strichfilm, video_stimme
from spaces.marketing.workers.strich_stimmen import EIGENE_ENV, STIMMEN_ENV, StrichStimmenFehler
from spaces.marketing.workers.tests.strich_hilfen import AUFTRAG, auftrag, aufnahmen_erzeugen, strich_sprecher, wav_schreiben

EIGEN, FERTIG, GEKLONT = "konto:EigeneStimme01", "konto:FertigeStimme01", "konto:GeklonteStimme01"
FERTIGE = frozenset({"FertigeStimme01"})


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    monkeypatch.setenv(EIGENE_ENV, EIGEN)
    monkeypatch.setenv(STIMMEN_ENV, json.dumps({"uwe": FERTIG}))


def fuer(deutsche=lambda: FERTIGE, namen=lambda: frozenset()):
    return strich_stimmen.stimmen_fuer(AUFTRAG, deutsche, namen)


def test_jede_rolle_bekommt_ihre_stimme():
    assert fuer() == {"UWE": FERTIG, "TIM": EIGEN, "ERSTER": EIGEN}


def test_eigene_stimme_mit_namen_nur_wenn_eingetragen(monkeypatch):
    monkeypatch.setenv(EIGENE_ENV, "inhaber")
    assert fuer(namen=lambda: frozenset({"inhaber"}))["TIM"] == "inhaber"
    for namen in (lambda: frozenset(), lambda: None):
        with pytest.raises(StrichStimmenFehler, match="keine eigene Stimme"):
            fuer(namen=namen)
    for kaputt in ("", "konto:", "konto:kurz"):
        monkeypatch.setenv(EIGENE_ENV, kaputt)
        with pytest.raises(StrichStimmenFehler, match="keine eigene Stimme"):
            fuer()


@pytest.mark.parametrize("tabelle, satz", [
    ({}, "„uwe“ ist keine Stimme eingetragen"),
    ({"uwe": "standard"}, "„uwe“ ist keine Stimme eingetragen"),
    ({"uwe": 7}, "„uwe“ ist keine Stimme eingetragen"),
    ({"uwe": GEKLONT}, "keine fertige deutsche Stimme"),
    ({"uwe": FERTIG, "tim": GEKLONT}, "keine fertige deutsche Stimme"),
])
def test_nie_still_eine_andere_stimme(monkeypatch, tabelle, satz):
    monkeypatch.setenv(STIMMEN_ENV, json.dumps(tabelle))
    with pytest.raises(StrichStimmenFehler, match=satz) as f:
        fuer()
    assert "Stimme01" not in f.value.grund                    # nie eine Kennung


@pytest.mark.parametrize("roh", ["kein json", "[1]", '"x"'])
def test_unlesbare_zuordnung(monkeypatch, roh):
    monkeypatch.setenv(STIMMEN_ENV, roh)
    with pytest.raises(StrichStimmenFehler, match="nicht lesbar"):
        fuer()


def test_ohne_lesbare_liste_spricht_keine_fremde_stimme():
    def kaputt():
        raise RuntimeError("Netz weg")
    for quelle in (None, kaputt):
        with pytest.raises(StrichStimmenFehler, match="gerade nicht lesbar"):
            fuer(quelle)


def test_nur_die_sprechenden_rollen_brauchen_eine_stimme():
    a = auftrag()
    a["rollen"]["LISA"] = {"art": "lisa", "farbe": [1, 2, 3]}
    assert set(strich_stimmen.stimmen_fuer(a, lambda: FERTIGE)) == {"UWE", "TIM", "ERSTER"}


def test_jede_rolle_geht_genau_einmal_hinaus(tmp_path):
    sprecher, vorher = strich_sprecher(), []
    aus = strich_stimmen.sprechen(AUFTRAG, tmp_path, fuer(), sprecher, vorher.append)
    assert sprecher.gerufen == [("Dein Essen wird kalt. Hochkant oder quer?", FERTIG), ("Gleich. Erst ein Foto.", EIGEN),
                                ("Erster!", EIGEN)]
    assert vorher == [1, 2, 3] and [t for t, _ in aus["TIM"]] == ["Gleich.", "Erst ein Foto."]
    assert strichfilm.planen(AUFTRAG, aus).gesamt > 0
    noch_einmal = strich_stimmen.sprechen(AUFTRAG, tmp_path, {}, sprecher, vorher.append)
    assert noch_einmal == aus and len(sprecher.gerufen) == 3 and vorher == [1, 2, 3]


def test_vermerk_steht_vor_dem_senden(tmp_path):
    echt = strich_sprecher()

    def sprecher(text, stimme, ordner, **kw):
        assert (ordner / strich_stimmen.VERMERK).is_file()
        return echt(text, stimme, ordner, **kw)
    strich_stimmen.sprechen(AUFTRAG, tmp_path, fuer(), sprecher, lambda n: None)
    assert strich_stimmen.begonnen(AUFTRAG, tmp_path)


def test_nach_einem_abbruch_wird_nichts_noch_einmal_bezahlt(tmp_path):
    """Die zweite Rolle geht hinaus und stuerzt ab: danach geht fuer den ganzen Auftrag nichts mehr hinaus, auch nicht
    die dritte Rolle, die noch nie gesendet wurde."""
    sprecher = strich_sprecher(scheitert_bei=2)
    with pytest.raises(video_stimme.StimmeFehler):
        strich_stimmen.sprechen(AUFTRAG, tmp_path, fuer(), sprecher, lambda n: None)
    assert len(sprecher.gerufen) == 2
    for _ in range(2):
        with pytest.raises(StrichStimmenFehler, match="nichts noch einmal bezahlt"):
            strich_stimmen.sprechen(AUFTRAG, tmp_path, fuer(), sprecher, lambda n: None)
    assert len(sprecher.gerufen) == 2


def test_ohne_buchung_geht_nichts_hinaus_und_es_bleibt_kein_vermerk(tmp_path):
    sprecher = strich_sprecher()

    def vorher(nummer):
        raise video_stimme.ZaehlerFehler("PermissionError")
    with pytest.raises(video_stimme.ZaehlerFehler):
        strich_stimmen.sprechen(AUFTRAG, tmp_path, fuer(), sprecher, vorher)
    assert sprecher.gerufen == [] and not strich_stimmen.begonnen(AUFTRAG, tmp_path)
    assert strich_stimmen.offene_rollen(AUFTRAG, tmp_path) == ["UWE", "TIM", "ERSTER"]


def test_aufnahmen_mit_anderem_text_gelten_nicht_und_werden_nicht_ersetzt(tmp_path):
    aufnahmen_erzeugen(tmp_path)
    a = auftrag()
    a["sketche"][0]["ablauf"][0]["text"] = "Dein Essen ist weg."
    with pytest.raises(StrichStimmenFehler, match="nichts noch einmal bezahlt"):
        strich_stimmen.offene_rollen(a, tmp_path)


def test_passt_zum_echten_szene_sprechen(tmp_path, monkeypatch):
    """Derselbe Vertrag wie im Betrieb: video_stimme.szene_sprechen, nur das Senden ist nachgebaut."""
    monkeypatch.setattr(video_stimme, "_post_elevenlabs", lambda n: pytest.fail("echter Sendeweg"))
    monkeypatch.setattr(video_stimme, "_post", lambda *a, **k: pytest.fail("echter Sendeweg"))
    gesendet = []
    rohton = wav_schreiben(tmp_path / "roh.wav", 0.4).read_bytes()

    def senden(nutzlast):
        gesendet.append((nutzlast["text"], nutzlast["stimme"]))
        return 200, {"X-Ton-Engine": "elevenlabs"}, rohton
    aus = strich_stimmen.sprechen(AUFTRAG, tmp_path / "ton", fuer(),
                                  functools.partial(video_stimme.szene_sprechen, senden=senden), lambda n: None)
    assert [t for t, _ in gesendet] == ["Dein Essen wird kalt.", "Hochkant oder quer?", "Gleich.", "Erst ein Foto.",
                                        "Erster!"]
    with wave.open(io.BytesIO(aus["TIM"][0][1].read_bytes())) as w:
        assert w.getnframes() > 0
    assert len(strichfilm.planen(AUFTRAG, aus).saetze) == sum(len(strich_lesen.saetze_der_zeile(t))
                                                               for _, t in strich_lesen.zeilen(AUFTRAG))

"""Video-Stimme im Takt: Saetze am echten Ton zugeschnitten, feste Atempause, Wort-Zeiten in Szenenzeit.

Ohne Takt bleibt die Ausgabe wie bisher. Kein Dienst wird angesprochen: der Sender und der Erkenner sind Fakes."""
import wave

import pytest

from spaces.marketing.workers import video_stimme as vs
from spaces.marketing.workers import video_takt
from spaces.marketing.workers.tests.ton_helfer import als_wav, stille, ton


class Aufnahmen:
    """Ersetzt den HTTP-Aufruf: liefert je Satz eine vorbereitete Aufnahme."""
    def __init__(self, *aufnahmen): self.aufnahmen, self.nutzlasten = aufnahmen, []
    def __call__(self, nutzlast):
        self.nutzlasten.append(nutzlast)
        return 200, {"X-Ton-Engine": "lokal"}, als_wav(self.aufnahmen[len(self.nutzlasten) - 1])


ROH = stille(0.05) + ton(1.0) + stille(0.24)          # so kommt ein Satz aus dem Sprech-Dienst


def test_ohne_takt_bleibt_alles_wie_bisher(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH))
    assert g.takt is False and g.worte_quelle == "" and all(s.worte == [] and s.schnitt is None for s in g.saetze)
    assert round(g.saetze[1].start_s, 2) == 1.44 and not list(tmp_path.glob("satz-*.wav"))


def test_takt_vorlauf_atempause_nachlauf(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True,
                          erkenner=lambda p, s: None)
    assert g.takt and g.worte_quelle == "geschaetzt"
    assert [round(s.start_s, 2) for s in g.saetze] == [0.30, 1.70]
    assert [round(s.dauer_s, 2) for s in g.saetze] == [1.10, 1.10]
    assert round(g.dauer_s * 30, 6) == round(g.dauer_s * 30) and 3.13 <= g.dauer_s <= 3.17      # ganze Bilder
    assert [s.aufnahme for s in g.saetze] == ["satz-01.wav", "satz-02.wav"] and (tmp_path / "satz-02.wav").is_file()
    assert [round(x, 2) for x in g.saetze[0].schnitt] == [0.01, 1.11]


def test_takt_stille_zwischen_den_saetzen_ist_die_des_musters(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True,
                          erkenner=lambda p, s: None)
    with wave.open(str(g.wav)) as w:
        p = video_takt.pegel(w.readframes(w.getnframes()), w.getframerate())
    still = [i for i, x in enumerate(p) if x < 0.03 * video_takt.laut(p)]
    mitte = [i for i in still if 130 < i < 180]                      # Luecke zwischen Satz 1 und Satz 2
    assert 38 <= len(mitte) <= 42


def test_takt_endhalt_statt_nachlauf(tmp_path):
    kurz = vs.szene_sprechen("Eins.", "s", tmp_path / "a", senden=Aufnahmen(ROH), takt=True, erkenner=lambda p, s: None)
    lang = vs.szene_sprechen("Eins.", "s", tmp_path / "b", senden=Aufnahmen(ROH), takt=True, endhalt_s=1.0,
                             erkenner=lambda p, s: None)
    assert 0.62 <= lang.dauer_s - kurz.dauer_s <= 0.70


def test_takt_worte_in_szenenzeit_aus_der_erkennung(tmp_path):
    roh = stille(0.05) + ton(0.5) + stille(0.24) + ton(0.5) + stille(0.2)
    erk = lambda p, s: [("Eins", 0.05, 0.55), ("zwei", 0.55, 1.29)]          # Zeiten in der Aufnahme
    g = vs.szene_sprechen("Eins zwei.", "s", tmp_path, senden=Aufnahmen(roh), takt=True, erkenner=erk)
    w = g.saetze[0].worte
    assert g.worte_quelle == "erkannt" and [x.text for x in w] == ["Eins", "zwei."]
    # Vorlauf 0,30 + Rand 0,04; "zwei" nach der Pause
    assert round(w[0].start_s, 2) == 0.34 and round(w[1].start_s, 2) == 1.08


def test_takt_satz_ohne_sprache_scheitert_mit_einem_satz(tmp_path):
    with pytest.raises(vs.StimmeFehler):
        vs.szene_sprechen("Eins.", "s", tmp_path, senden=Aufnahmen(stille(1.0)), takt=True, erkenner=lambda p, s: None)


def test_zwei_tempi_gleiche_luft(tmp_path):
    for nr, dauer in enumerate((1.4, 0.7)):                # derselbe Satz langsam und schnell
        roh = stille(0.05) + ton(dauer) + stille(0.24)
        g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path / str(nr), senden=Aufnahmen(roh, roh), takt=True,
                              erkenner=lambda p, s: None)
        ende_1 = g.saetze[0].start_s + g.saetze[0].dauer_s - 0.06
        assert round(g.saetze[1].start_s + 0.04 - ende_1, 2) == 0.40


# --- Ergaenzungen: Verschiebung der erkannten Zeiten, Fehlertext, Erkenner-Aufruf ----------------------------------

def test_takt_erkannte_zeiten_um_den_schnitt_verschoben(tmp_path):
    # 0,30 s Stille vor dem Ton: der Schnitt liegt bei 0,26 s. Durchgehender Ton, also rastet nichts ein: der Anfang
    # von "zwei" kommt allein aus der Erkennung und muss um den Schnitt verschoben in der Szene liegen.
    roh = stille(0.30) + ton(1.0) + stille(0.24)
    erk = lambda p, s: [("Eins", 0.30, 0.60), ("zwei", 0.60, 1.30)]
    g = vs.szene_sprechen("Eins zwei.", "s", tmp_path, senden=Aufnahmen(roh), takt=True, erkenner=erk)
    satz = g.saetze[0]
    assert round(satz.schnitt[0], 2) == 0.26 and g.worte_quelle == "erkannt"
    # Szene: Vorlauf 0,30 + Rand 0,04 bis zum Ton, "zwei" 0,30 s nach Tonbeginn
    assert round(satz.worte[0].start_s, 2) == 0.34 and round(satz.worte[1].start_s, 2) == 0.64


def test_takt_erkannte_zeiten_bei_aufgefuelltem_rand(tmp_path):
    # Der Ton beginnt sofort: vor dem Satz wird RAND_VOR_S Stille angefuegt, der Schnitt liegt bei 0.
    roh = ton(1.0) + stille(0.24)
    erk = lambda p, s: [("Eins", 0.0, 0.50), ("zwei", 0.50, 1.00)]
    g = vs.szene_sprechen("Eins zwei.", "s", tmp_path, senden=Aufnahmen(roh), takt=True, erkenner=erk)
    satz = g.saetze[0]
    assert satz.schnitt[0] == 0.0 and round(satz.worte[1].start_s, 2) == 0.84      # 0,30 + 0,04 + 0,50


def test_takt_erkennung_vor_dem_schnitt_beginnt_bei_null(tmp_path):
    roh = stille(0.30) + ton(1.0) + stille(0.24)
    erk = lambda p, s: [("Eins", 0.0, 0.60), ("zwei", 0.60, 1.30)]               # beginnt vor dem Schnitt (0,26)
    g = vs.szene_sprechen("Eins zwei.", "s", tmp_path, senden=Aufnahmen(roh), takt=True, erkenner=erk)
    w = g.saetze[0].worte
    assert g.worte_quelle == "erkannt" and round(w[0].start_s, 2) == 0.34 and round(w[1].start_s, 2) == 0.64


def test_takt_erkenner_bekommt_die_rohe_aufnahme(tmp_path):
    aufrufe = []

    def erk(pfad, sprache):
        aufrufe.append((pfad, sprache))
        return None

    vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True, sprache="en", erkenner=erk)
    assert aufrufe == [(tmp_path / "satz-01.wav", "en"), (tmp_path / "satz-02.wav", "en")]
    with wave.open(str(tmp_path / "satz-01.wav")) as w:             # unveraendert, nicht zugeschnitten
        assert w.readframes(w.getnframes()) == ROH and w.getframerate() == 24000


def test_takt_ein_geschaetzter_satz_macht_die_szene_geschaetzt(tmp_path):
    def erk(pfad, sprache):
        if pfad.name == "satz-02.wav":
            raise RuntimeError("kaputt")
        return [("Eins", 0.05, 1.05)]

    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True, erkenner=erk)
    assert g.worte_quelle == "geschaetzt"
    assert [x.text for x in g.saetze[1].worte] == ["Zwei."] and round(g.saetze[1].worte[0].start_s, 2) == 1.74


# --- Nachrunde N1: die Atempause gleicht leises Ausklingen aus ------------------------------------------------------

def _luecke(g) -> tuple[float, float]:
    """Luecke zwischen Satz 1 und 2 in der Szene: vom Ende des ersten (samt Rand) bis zum Anfang des zweiten."""
    return g.saetze[0].start_s + g.saetze[0].dauer_s, g.saetze[1].start_s


def test_leises_ausklingen_kuerzt_die_pause_und_p4_misst_die_luft_des_musters(tmp_path):
    from spaces.marketing.workers import video_pruefgroessen as vp
    from spaces.marketing.workers.tests.ton_helfer import ausklang
    roh = stille(0.05) + ton(1.0) + ausklang(0.15, 0.02) + stille(0.24)
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(roh, ROH), takt=True,
                          erkenner=lambda p, s: None)
    ende, anfang = _luecke(g)
    assert round(anfang - ende, 2) == round(video_takt.ATEMPAUSE_S - 0.15, 2)      # um das leise Ende gekuerzt
    daten, rate = vp.wav_lesen(g.wav)
    e = vp.p4(daten, rate, [(ende, anfang)])
    assert e["bestanden"] is True and 0.38 <= e["schlechtester"] <= 0.42
    aufnahme, r = vp.wav_lesen(tmp_path / "satz-01.wav")
    assert vp.p2(aufnahme, r, g.saetze[0].schnitt)["bestanden"] is True                   # das Satzende bleibt
    # Wort-Zeiten folgen der gekuerzten Pause
    assert round(g.saetze[1].worte[0].start_s, 2) == round(anfang + video_takt.RAND_VOR_S, 2)


def test_langes_leises_ausklingen_laesst_die_pause_min(tmp_path):
    from spaces.marketing.workers.tests.ton_helfer import ausklang
    roh = stille(0.05) + ton(1.0) + ausklang(0.5, 0.02) + stille(0.24)
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(roh, ROH), takt=True,
                          erkenner=lambda p, s: None)
    ende, anfang = _luecke(g)
    assert abs((anfang - ende) - video_takt.PAUSE_MIN_S) < 1 / 24000 + 1e-9


def test_hartes_ende_laesst_die_atempause_ganz(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True,
                          erkenner=lambda p, s: None)
    ende, anfang = _luecke(g)
    assert abs((anfang - ende) - video_takt.ATEMPAUSE_S) < 1 / 24000 + 1e-9


def test_takt_fehler_nennt_die_nummer_nicht_den_text(tmp_path):
    with pytest.raises(vs.StimmeFehler) as e:
        vs.szene_sprechen("Geheimer Text. Noch einer.", "s", tmp_path, senden=Aufnahmen(ROH, stille(1.0)), takt=True,
                          erkenner=lambda p, s: None)
    assert "Satz 2" in e.value.grund and "Geheim" not in e.value.grund and "einer" not in e.value.grund

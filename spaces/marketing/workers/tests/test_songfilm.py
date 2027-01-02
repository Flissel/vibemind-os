"""Planer und Zeichenprogramm der Song-Reels: Schnitte auf gemessenen Schlaegen, Mund nur in Wortzeiten, echter Film aus
einem erzeugten Song."""
import json
import subprocess

import numpy as np
import pytest

from spaces.marketing.workers import song_lesen, songfiguren, songfilm, video_rendern
from spaces.marketing.workers.strichfilm import BILDER_S, RASTER, FilmFehler
from spaces.marketing.workers.tests.song_hilfen import (AUFTRAG, SCHLAEGE, SEKUNDEN, TEXTZEILEN, WORTE, auftrag,
                                                         figuren_ordner, song_daten)


@pytest.fixture(scope="module")
def daten(tmp_path_factory):
    return song_daten(tmp_path_factory.mktemp("song"))


@pytest.fixture(scope="module")
def plan(daten):
    return songfilm.planen(AUFTRAG, daten)


@pytest.fixture(scope="module")
def film(plan, tmp_path_factory):
    return songfilm.film_vorbereiten(plan, figuren_ordner(tmp_path_factory.mktemp("figuren")))


def naechster(t):
    return min(SCHLAEGE, key=lambda s: abs(s - t))


def _zeilen(*zeiten, text="Wort hier"):
    return [{"text": f"{text} {i}", "ab": z and z[0], "bis": z and z[1], "woerter": 3, "treffer": 3, "sicher": z is not None}
            for i, z in enumerate(zeiten)]


def _worte(*zeiten):
    return [{"ab": a, "bis": b, "wort": "x"} for a, b in zeiten]


# --- Zeitplan ---------------------------------------------------------------------------------------------------------

def test_jeder_schnitt_liegt_auf_einem_gemessenen_schlag(plan):
    assert [(s.was, s.angabe["art"]) for s in plan.szenen] == [
        ("vorspiel", "party"), ("szene", "spiel"), ("szene", "nah"), ("szene", "tanz"), ("szene", "wolke")]
    assert plan.szenen[0].ab == 0.0 and all(s.ab in SCHLAEGE for s in plan.szenen[1:])
    # Szene 3 beginnt bei der unsicheren Zeile 2, also erst mit der sicheren Zeile 3
    assert [s.ab for s in plan.szenen[1:]] == [naechster(TEXTZEILEN[i][1]) for i in (0, 1, 3, 4)]
    assert all(a.bis == b.ab for a, b in zip(plan.szenen, plan.szenen[1:])) and plan.szenen[-1].bis == plan.schluss_ab


def test_das_erste_bild_einer_szene_steht_hoechstens_ein_halbes_bild_neben_dem_schlag(plan):
    for s in plan.szenen[1:]:
        nr = next(n for n in range(round(plan.gesamt * BILDER_S)) if songfilm.szene_bei(plan, songfilm.zeit(n)) is s)
        assert abs(nr / BILDER_S - s.ab) <= 0.5 / BILDER_S + 1e-9 and nr == songfilm._erstes_bild(s)


def test_der_song_bleibt_ganz_und_die_karte_liegt_am_ende(plan):
    assert plan.gesamt >= SEKUNDEN and plan.gesamt - SEKUNDEN < 1 / RASTER
    assert SEKUNDEN - 4.7 <= plan.schluss_ab <= SEKUNDEN - 3.0 and plan.schluss_ab in SCHLAEGE


def test_singt_er_bis_zuletzt_steht_die_karte_danach(daten):
    z = _zeilen((2.0, 3.0), (12.0, 13.9))
    p = songfilm.planen(auftrag(szenen=[{"ab_zeile": 0, "art": "nah"}]),
                        {**daten, "textzeilen": z, "wortzeiten": _worte((2.0, 3.0), (12.0, 13.9))})
    assert p.schluss_ab == pytest.approx(14.6) and p.gesamt >= p.schluss_ab + 3.0


def test_text_nur_bei_sicheren_zeilen_und_nur_solange_sie_gesungen_werden(plan):
    assert songfilm.text_bei(plan, 1.9) == "" and songfilm.text_bei(plan, 2.5) == "Rote Ampeln gehen"
    assert songfilm.text_bei(plan, 3.5) == "Rote Ampeln gehen" and songfilm.text_bei(plan, 3.7) == ""
    gezeigt = {songfilm.text_bei(plan, songfilm.zeit(n)) for n in range(round(plan.gesamt * BILDER_S))}
    assert gezeigt == {"", *(t for t, ab, _ in TEXTZEILEN if ab is not None)}


def test_szene_ohne_sichere_zeile_entfaellt_mit_hinweis(daten):
    a = auftrag(szenen=[{"ab_zeile": 0, "art": "spiel"}, {"ab_zeile": 2, "art": "tanz"}, {"ab_zeile": 3, "art": "wolke"}])
    p = songfilm.planen(a, daten)
    assert [s.angabe["art"] for s in p.szenen] == ["party", "spiel", "wolke"]
    assert len(p.hinweise) == 1 and "Szene 2 entfällt" in p.hinweise[0]


def test_zwischenspiel_nur_in_langen_pausen_ohne_wort(daten):
    z = _zeilen((1.0, 2.0), (9.5, 10.0))
    a = auftrag(szenen=[{"ab_zeile": 0, "art": "nah"}], zwischenspiel={"art": "party"})
    pause = {**daten, "textzeilen": z, "wortzeiten": _worte((1.0, 2.0), (9.5, 10.0))}
    p = songfilm.planen(a, pause)
    assert [(s.was, s.angabe["art"]) for s in p.szenen if s.was != "vorspiel"] == [
        ("szene", "nah"), ("zwischenspiel", "party"), ("szene", "nah")]
    zwischen = next(s for s in p.szenen if s.was == "zwischenspiel")
    assert zwischen.ab in SCHLAEGE and zwischen.ab >= 2.5 and zwischen.bis == naechster(9.5)
    gesungen = {**pause, "wortzeiten": _worte((1.0, 2.0), (5.5, 6.0), (9.5, 10.0))}
    assert "zwischenspiel" not in [s.was for s in songfilm.planen(a, gesungen).szenen]
    ohne = auftrag(szenen=a["szenen"])
    assert "zwischenspiel" not in [s.was for s in songfilm.planen(ohne, pause).szenen]


def test_teile_decken_film_und_zeilen_genau_einmal(plan):
    assert len(plan.teile) == 2
    assert plan.teile[0].ab == 0 and plan.teile[-1].bis == plan.gesamt
    assert all(a.bis == b.ab and a.zeilen.stop == b.zeilen.start for a, b in zip(plan.teile, plan.teile[1:]))
    assert all(abs(t.ab * RASTER - round(t.ab * RASTER)) < 1e-9 for t in plan.teile)
    assert " ".join(songfilm.sprechtexte(plan)) == " ".join(t for t, _, _ in TEXTZEILEN)
    assert all(songfilm.sprechtexte(plan))


def test_langer_song_hat_mehr_teile_aber_hoechstens_sechs(daten):
    for sekunden, teile in ((130.0, 3), (190.0, 4), (360.0, 6)):
        zeiten = [(t, t + 2.0) for t in range(4, int(sekunden) - 6, 4)]
        p = songfilm.planen(auftrag(), {**daten, "sekunden": sekunden, "textzeilen": _zeilen(*zeiten),
                                        "wortzeiten": _worte(*zeiten), "schlaege": [0.5 * i for i in range(int(sekunden * 2))]})
        assert len(p.teile) == teile and max(t.bis - t.ab for t in p.teile) < 75


@pytest.mark.parametrize("oben, satz", [
    ({"fehlt": ["songtext"], "textzeilen": None}, "fehlt der Songtext"),
    ({"fehlt": ["schlaege", "wortzeiten"]}, "fehlen die Wortzeiten und die Schläge"),
    ({"schlaege": None}, "fehlen die Schläge"), ({"schlaege": []}, "keine Schläge"),
    ({"wortzeiten": []}, "keine Textzeile sicher"),
    ({"textzeilen": [{"text": "a", "ab": None, "bis": None, "sicher": False}]}, "keine Textzeile sicher"),
    ({"textzeilen": [{"text": "a", "ab": 1, "bis": 2, "sicher": True}] }, "nur die Zeilen 0 bis 0"),
    ({"sekunden": 400}, "erlaubt sind 360"), ({"sekunden": "14"}, "nicht lesbar"), ({"version": 2}, "nicht lesbar"),
    ({"song": None}, "nicht lesbar"), ({"schlaege": [1, float("nan")]}, "nicht lesbar"),
])
def test_unvollstaendige_song_daten_brechen_mit_klarem_satz_ab(daten, oben, satz):
    with pytest.raises(FilmFehler) as f:
        songfilm.planen(AUFTRAG, {**daten, **oben})
    assert satz in f.value.grund


def test_eine_einzige_sichere_zeile_reicht_nicht(daten):
    with pytest.raises(FilmFehler, match="mindestens zwei"):
        songfilm.planen(auftrag(szenen=[{"ab_zeile": 0, "art": "nah"}]), {**daten, "textzeilen": _zeilen((2.0, 3.0), None)})


# --- Takt und Mund ----------------------------------------------------------------------------------------------------

def test_takt_folgt_den_echten_schlaegen():
    s = (1.0, 1.5, 2.3)
    assert songfilm.takt(s, 0.5).nr == -1 and songfilm.takt(s, 0.5).puls == 0
    auf, halb, ende = songfilm.takt(s, 1.5), songfilm.takt(s, 1.9), songfilm.takt(s, 9.0)
    assert (auf.nr, auf.anteil, auf.puls) == (1, 0.0, 1.0)
    assert halb.nr == 1 and halb.anteil == pytest.approx(0.5) and 0 < halb.puls < 0.2
    assert ende.nr == 2 and ende.anteil == 0
    assert songfilm.auf_schlag(s, 1.8) == 1.5 and songfilm.auf_schlag(s, 2.0) == 2.3 and songfilm.auf_schlag(s, 9) == 2.3


def test_wer_den_ball_spielt_ist_auf_dem_schlag_in_der_luft():
    def moment(t):
        return songfilm.Moment(0, songfilm.takt(tuple(SCHLAEGE), t), 0.0, {}, 0, 0.0)
    for n in (4, 5):
        m = moment(SCHLAEGE[n])
        assert songfilm._sprung(m, n % 2) == 90 and songfilm._sprung(m, 1 - n % 2) < 1


def test_mund_nur_in_wortzeiten_offen(film):
    offen = [songfilm.zeit(n) for n, auf in enumerate(film.mund) if auf > 0]
    assert offen and all(any(a <= t <= b for a, b, _ in WORTE) for t in offen)
    for a, b, _ in WORTE:                                          # und in jedem Wort geht er auch wirklich auf
        assert any(a <= t <= b for t in offen)
    assert all(0 <= auf <= 1 for auf in film.mund)


def test_mund_folgt_der_lautstaerke_der_stimme(plan, daten):
    ton = songfilm.stimme_lesen(plan).copy()
    leise = (round(7.0 * 48000), round(7.7 * 48000))
    ton[leise[0]:leise[1]] *= 0.1
    kurve = songfilm.mund_kurve(plan, ton)
    def mittel(a, b):
        return np.mean([k for n, k in enumerate(kurve) if a <= songfilm.zeit(n) <= b])
    assert mittel(7.1, 7.55) < 0.5 * mittel(6.6, 6.85)


def test_ohne_getrennte_stimme_zaehlt_der_song(daten):
    p = songfilm.planen(AUFTRAG, {**daten, "stimme": None})
    assert len(songfilm.stimme_lesen(p)) == round(SEKUNDEN * 48000)
    weg = songfilm.planen(AUFTRAG, {**daten, "song": daten["song"] + ".weg", "stimme": None})
    with pytest.raises(FilmFehler, match="liegt nicht auf diesem Rechner"):
        songfilm.stimme_lesen(weg)


# --- Bilder und Film ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("gaeste", [[], ["g1"], ["g1", "g2"], ["g1", "g2", "g3"], ["g1", "g2", "g3", "g4"]])
def test_jede_art_laesst_sich_zeichnen_und_lebt_im_takt(daten, gaeste):
    buehne = None
    for art in song_lesen.ARTEN:
        a = auftrag(szenen=[{"ab_zeile": 0, "art": art}], rollen={"saenger": "a", "partner": "b", "gaeste": gaeste})
        plan = songfilm.planen(a, daten)
        buehne = buehne or songfiguren.buehne_laden(a, None)
        f = songfilm.Film(plan, buehne, [0.0] * 400)
        schlag = SCHLAEGE[6]
        bilder = {songfilm.bild_zeichnen(f, round((schlag + d) * BILDER_S)).tobytes() for d in (0.0, 0.25)}
        assert len(bilder) == 2


def test_nah_mit_jedem_zeichen_und_beiden_figuren(film, daten):
    gesehen = set()
    for wer in song_lesen.WER:
        for zeichen in (None, *song_lesen.ZEICHEN):
            angabe = {"art": "nah", "wer": wer, **({"zeichen": zeichen} if zeichen else {})}
            m = songfilm.Moment(30, songfilm.takt(tuple(SCHLAEGE), 2.6), 0.5, angabe, 1, 0.3)
            gesehen.add(songfilm.ZEICHNER["nah"](film, m).tobytes())
    assert len(gesehen) == 8


def test_bilder_sind_wiederholbar_auch_am_schnitt(film, plan):
    nr = songfilm._erstes_bild(plan.szenen[2])
    assert songfilm.bild_zeichnen(film, nr).tobytes() == songfilm.bild_zeichnen(film, nr).tobytes()


def test_kennzeichnung_steht_auf_jedem_bild(film, plan):
    streifen = {songfilm.bild_zeichnen(film, n).crop((770, 222, 925, 258)).tobytes()
                for n in (0, 30, 60, round(plan.gesamt * BILDER_S) - 1)}
    assert len(streifen) == 1


def _ton(pfad):
    roh = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(pfad), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, stdin=subprocess.DEVNULL).stdout
    return np.frombuffer(roh, dtype=np.int16).astype(float)


def test_echter_film_aus_dateien(daten, tmp_path, capsys):
    """Der Weg des Probe-Reels: zwei JSON-Dateien und ein Figuren-Ordner."""
    (tmp_path / "auftrag.json").write_text(json.dumps(AUFTRAG), encoding="utf-8")
    (tmp_path / "song.json").write_text(json.dumps(daten), encoding="utf-8")
    ziel = tmp_path / "reel.mp4"
    argumente = [str(tmp_path / "auftrag.json"), str(tmp_path / "song.json")]
    assert songfilm.main(argumente) == 0 and not ziel.exists()
    assert songfilm.main([*argumente, str(ziel), "--figuren", str(figuren_ordner(tmp_path / "f"))]) == 0
    assert "Film fertig: 14.0 Sekunden" in capsys.readouterr().out
    p = video_rendern.pruefen(ziel)
    assert (p["breite"], p["hoehe"], p["fps"], p["ton"], p["takt"]) == (1080, 1920, 30, True, False)
    assert p["dauer_s"] == pytest.approx(SEKUNDEN, abs=0.06)
    ton = np.abs(_ton(ziel))
    assert ton[16000:80000].mean() > 500 and ton[-800:].mean() < 0.1 * ton[16000:80000].mean()     # zu hoeren, dann aus
    assert not [x for x in tmp_path.iterdir() if x.name.startswith("song-")]


def test_ton_der_teile_ist_genau_der_ausschnitt(plan, tmp_path):
    ganz = songfilm.ton_schreiben(plan, tmp_path / "ganz.wav")
    stuecke = [songfilm.ton_schreiben(plan, tmp_path / f"t{k}.wav", t.ab, t.bis, quelle=ganz)
               for k, t in enumerate(plan.teile)]
    import wave
    def proben(pfad):
        with wave.open(str(pfad)) as w:
            assert (w.getframerate(), w.getnchannels()) == (48000, 2)
            return w.readframes(w.getnframes())
    assert b"".join(proben(s) for s in stuecke) == proben(ganz)
    assert len(proben(ganz)) == round(plan.gesamt * 48000) * 4


def test_fehlerhafte_eingaben_am_aufruf(daten, tmp_path, capsys):
    (tmp_path / "a.json").write_text(json.dumps(auftrag(titel="")), encoding="utf-8")
    (tmp_path / "s.json").write_text(json.dumps({**daten, "fehlt": ["schlaege"], "schlaege": None}), encoding="utf-8")
    (tmp_path / "gut.json").write_text(json.dumps(AUFTRAG), encoding="utf-8")
    assert songfilm.main([str(tmp_path / "a.json"), str(tmp_path / "s.json")]) == 1
    assert '"titel"' in capsys.readouterr().out
    assert songfilm.main([str(tmp_path / "gut.json"), str(tmp_path / "s.json")]) == 1
    assert "Schläge" in capsys.readouterr().out
    assert songfilm.main([str(tmp_path / "weg.json"), str(tmp_path / "s.json")]) == 1


def test_teil_den_es_nicht_gibt(film, tmp_path):
    with pytest.raises(FilmFehler, match="2 Teile"):
        songfilm.rendern(film, tmp_path / "x.mp4", 3)

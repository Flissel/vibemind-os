"""Zeichenprogramm der Strich-Reels: Film aus erzeugten Aufnahmen, ohne Stimm-Dienst und ohne Netz."""
import copy
import json
import subprocess
import sys
import wave

import numpy as np
import pytest

from spaces.marketing.workers import strich_lesen, strichfilm, video_rendern, video_zusammen
from spaces.marketing.workers.strichfilm import FilmFehler
from spaces.marketing.workers.tests.strich_hilfen import AUFTRAG, aufnahmen_erzeugen, auftrag, wav_schreiben


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    return strichfilm.planen(AUFTRAG, aufnahmen_erzeugen(tmp_path_factory.mktemp("ton")))


def _auf_raster(t):
    return abs(t * strichfilm.RASTER - round(t * strichfilm.RASTER)) < 1e-6


def test_zeitplan_folgt_dem_auftrag(plan):
    assert [s.text for s in plan.saetze] == ["Dein Essen wird kalt.", "Gleich.", "Erst ein Foto.",
                                             "Hochkant oder quer?", "Erster!"]
    assert [s.wer for s in plan.saetze] == ["UWE", "TIM", "TIM", "UWE", "ERSTER"]
    assert all(a.bis <= b.ab for a, b in zip(plan.saetze, plan.saetze[1:]))
    assert all(_auf_raster(a.ab) for a in plan.abschnitte)
    assert _auf_raster(plan.stimme_ende) and _auf_raster(plan.gesamt)
    assert plan.grenze == plan.abschnitte[1].ab > plan.abschnitte[0].bis
    assert [art for _, art in plan.klaenge] == ["klick", "bumm", "plopp"]


def test_beide_teile_und_ganzes_haben_masse_dauer_und_ton_und_passen_zusammen(plan, tmp_path):
    """Der Nachweis fuer die Werkbank: beide Teile sind 1080x1920 mit 30 Bildern und Ton, und das echte Zusammenfuegen
    ohne Neukodierung nimmt sie an."""
    clips = []
    for teil in (1, 2):
        ziel = tmp_path / f"wb-probe-s{teil:02d}-f0.mp4"
        dauer = strichfilm.rendern(plan, ziel, teil, "Muster")
        von, bis = strichfilm.spanne(plan, teil)
        p = video_rendern.pruefen(ziel)
        assert (p["breite"], p["hoehe"], p["fps"], p["ton"], p["takt"]) == (1080, 1920, 30, True, False)
        assert dauer == pytest.approx(bis - von) and p["dauer_s"] == pytest.approx(dauer, abs=0.06)
        clips.append(ziel)
    film = tmp_path / "film.mp4"
    video_zusammen.zusammenfuegen(clips, film)
    p = video_rendern.pruefen(film)
    assert (p["breite"], p["hoehe"], p["fps"], p["ton"]) == (1080, 1920, 30, True)
    assert p["dauer_s"] == pytest.approx(plan.gesamt, abs=0.12)
    roh = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(film), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, stdin=subprocess.DEVNULL).stdout
    ton = np.abs(np.frombuffer(roh, dtype=np.int16).astype(float))
    satz = plan.saetze[0]
    assert ton[int(satz.ab * 8000):int(satz.bis * 8000)].mean() > 500             # es ist wirklich etwas zu hoeren
    assert not [x for x in tmp_path.iterdir() if x.name.startswith("strich-")]      # keine Reste


def test_bilder_sind_fuer_denselben_auftrag_immer_gleich(plan):
    nr = int(plan.abschnitte[0].ab * strichfilm.BILDER_S) + 5
    assert strichfilm.bild_zeichnen(plan, nr).tobytes() == strichfilm.bild_zeichnen(plan, nr).tobytes()
    code = ("from spaces.marketing.workers.strichfilm import zitter; print(zitter('TIM', 4, 2).tolist())")
    zahlen = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                             cwd=str(strichfilm.Path(strichfilm.__file__).parents[3])).stdout for _ in range(2)}
    assert zahlen == {f"{strichfilm.zitter('TIM', 4, 2).tolist()}\n"}               # auch in einem anderen Prozess


def test_schwarz_zwischen_den_sketchen_und_marke_nur_vom_aufrufer(plan):
    luecke = strichfilm.bild_zeichnen(plan, round(plan.grenze * strichfilm.BILDER_S) - 1)
    assert luecke.getextrema() == ((0, 0), (0, 0), (0, 0))
    ende = round(plan.gesamt * strichfilm.BILDER_S) - 1
    streifen = (0, 1630, strichfilm.B, 1800)
    ohne = strichfilm.bild_zeichnen(plan, ende).crop(streifen)
    mit = strichfilm.bild_zeichnen(plan, ende, "Muster").crop(streifen)
    assert ohne.tobytes() != mit.tobytes()


@pytest.mark.parametrize("pose", strich_lesen.POSEN)
def test_jede_pose_und_figur_laesst_sich_zeichnen(pose):
    bild = strichfilm.Image.new("RGB", (strichfilm.B * 2, strichfilm.H * 2), strichfilm.PAPIER)
    d = strichfilm.ImageDraw.Draw(bild)
    vorher = bild.tobytes()
    for art in strich_lesen.ARTEN:
        strichfilm.figur(d, art.upper(), {"art": art, "farbe": [200, 0, 0]}, 540, 1500, pose, 1, 0.5, 7)
    assert bild.tobytes() != vorher


def test_programm_kennt_genau_die_erlaubten_posen():
    assert set(strichfilm.ARM_VORN) == set(strich_lesen.POSEN)
    assert strichfilm.MIT_HANDY | set(strichfilm.ARM_HINTEN) <= set(strich_lesen.POSEN)


def test_teilung_haelt_beide_haelften_etwa_gleich_lang():
    def sketch(n):
        return {"figuren": {}, "ablauf": [{"wer": "TIM", "text": "x" * n}]}
    assert strichfilm.teilung({"sketche": [sketch(n) for n in (10, 10, 10, 10)]}) == 2
    assert strichfilm.teilung({"sketche": [sketch(n) for n in (60, 10, 10)]}) == 1
    assert strichfilm.teilung({"sketche": [sketch(n) for n in (5, 5, 60)]}) == 2


def test_sprechtexte_nennen_die_figuren():
    assert strichfilm.sprechtexte(AUFTRAG) == ("Uwe: Dein Essen wird kalt. Tim: Gleich. Erst ein Foto.",
                                               "Uwe: Hochkant oder quer? Erster: Erster!")


def test_aufnahmen_die_nicht_zum_text_passen_werden_abgelehnt(tmp_path):
    gut = aufnahmen_erzeugen(tmp_path)
    falsch = {**gut, "TIM": [("Etwas ganz anderes.", gut["TIM"][0][1])]}
    with pytest.raises(FilmFehler, match="Rolle TIM passen nicht"):
        strichfilm.planen(AUFTRAG, falsch)
    with pytest.raises(FilmFehler, match="Rolle UWE passen nicht"):
        strichfilm.planen(AUFTRAG, {**gut, "UWE": []})
    with pytest.raises(FilmFehler, match="in keiner Zeile"):
        strichfilm.planen(AUFTRAG, {**gut, "TIM": gut["TIM"] + [("Zuviel.", gut["TIM"][0][1])]})


def test_stille_aufnahme_und_zu_langer_film_werden_abgelehnt(tmp_path):
    gut = aufnahmen_erzeugen(tmp_path)
    leer = tmp_path / "leer.wav"
    with wave.open(str(leer), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(b"\0" * 24000)
    with pytest.raises(FilmFehler, match="leer oder nicht lesbar"):
        strichfilm.planen(AUFTRAG, {**gut, "ERSTER": [("Erster!", leer)]})
    lang = wav_schreiben(tmp_path / "lang.wav", 130, 200, 8000)
    with pytest.raises(FilmFehler, match="erlaubt sind 90"):
        strichfilm.planen(AUFTRAG, {**gut, "ERSTER": [("Erster!", lang)]})


def test_ungueltiger_auftrag_wird_vor_dem_bau_abgelehnt():
    a = auftrag()
    a["rollen"]["TIM"]["art"] = "hund"
    with pytest.raises(FilmFehler, match='"art" muss einer von'):
        strichfilm.planen(a, {})
    with pytest.raises(FilmFehler, match="erlaubt sind 20"):
        strichfilm.planen(AUFTRAG, {}, zeichen_max=20)


def test_gescheitertes_schreiben_hinterlaesst_keinen_film(plan, tmp_path, monkeypatch):
    monkeypatch.setattr(strichfilm, "_kodieren", lambda *a: ["ffmpeg", "-gibt-es-nicht"])
    with pytest.raises(FilmFehler):
        strichfilm.rendern(plan, tmp_path / "x.mp4", 1)
    assert list(tmp_path.iterdir()) == []


def test_kommandozeile_prueft_den_auftrag(tmp_path, capsys):
    datei = tmp_path / "a.json"
    datei.write_text(json.dumps(AUFTRAG), encoding="utf-8")
    assert strichfilm.main([str(datei)]) == 0 and "2 Sketche" in capsys.readouterr().out
    schlecht = copy.deepcopy(AUFTRAG)
    schlecht["sketche"][0]["szene"] = "strand"
    datei.write_text(json.dumps(schlecht), encoding="utf-8")
    assert strichfilm.main([str(datei)]) == 1 and '"szene"' in capsys.readouterr().out
    assert strichfilm.main([]) == 2

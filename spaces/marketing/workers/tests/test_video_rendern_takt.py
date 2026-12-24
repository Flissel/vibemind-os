"""szene_rendern im Takt (Hochformat): Bildplan mit Wortzahlen, Zeitplan im Takt, Komposition mit Untertiteln und die
Datei ablauf.json, an der P3 misst. Gerendert wird nie: Renderer, ffmpeg und ffprobe sind ersetzt."""
import json
import re
import wave
from pathlib import Path

import pytest

from spaces.marketing.claw import video_slides, video_untertitel
from spaces.marketing.workers import video_pruefgroessen, video_rendern
from spaces.marketing.workers.video_stimme import Gesprochen, Satz
from spaces.marketing.workers.video_worte import Wort

B = lambda *schritte: {"schritte": list(schritte)}
bs = lambda datei, **k: {"vorlage": "bildszene", "datei": datei, "schlagwort": "Ein Schlagwort", **k}

# drei Schritte, zwei Bilder: der zweite beginnt mitten im ersten Satz, der dritte mit dem zweiten Satz
BILD = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/1.png", ab_satz=1))
BILD_ALT = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1))
DAUER_S = 4.0


def _stille_wav(pfad: Path, dauer_s: float) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * round(dauer_s * 24000))
    return pfad


def _satz(nr, start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start, worte=[Wort(*w) for w in worte],
                aufnahme=f"satz-{nr:02d}.wav", schnitt=(0.01, 0.01 + worte[-1][2] + 0.06 - start))


@pytest.fixture
def gesprochen_takt(tmp_path):
    saetze = [_satz(1, 0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
              _satz(2, 2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]
    return Gesprochen(saetze, "chatterbox", False, _stille_wav(tmp_path / "ton" / "stimme.wav", DAUER_S), DAUER_S,
                      takt=True, worte_quelle="geschaetzt")


@pytest.fixture
def gesprochen_alt(tmp_path):
    saetze = [Satz("Null Server stehen.", 0.3, 1.6), Satz("Alles laeuft.", 2.2, 1.16)]
    return Gesprochen(saetze, "chatterbox", False, _stille_wav(tmp_path / "ton" / "stimme.wav", DAUER_S), DAUER_S)


@pytest.fixture
def bilder(monkeypatch, tmp_path):
    """Zwei PNG in einem freigegebenen Ordner; Renderer, ffmpeg und ffprobe ersetzt (wie in test_video_rendern)."""
    (tmp_path / "bilder").mkdir()
    for nr in (1, 2):
        (tmp_path / "bilder" / f"{nr}.png").write_bytes(b"\x89PNG-" + str(nr).encode())
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"a={tmp_path / 'bilder'}")
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": DAUER_S})


def test_takt_schreibt_ablauf_und_komposition_mit_untertiteln(monkeypatch, tmp_path, gesprochen_takt, bilder):
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    a = json.loads((tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8"))
    assert a["takt"] is True and a["quelle"] == "geschaetzt" and len(a["saetze"]) == 2 and a["saetze"][0]["aufnahme"] == "satz-01.wav"
    assert [s["blende_s"] for s in a["schritte"]] == [0.0, 0.233, 0.333] and a["bloecke"] and a["saetze"][0]["worte"][0][0] == "Null"
    assert "ut-block" in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    assert video_pruefgroessen.p3(a)["bestanden"] is True


def test_ohne_takt_kein_ablauf_und_altes_html(monkeypatch, tmp_path, gesprochen_alt, bilder):
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD_ALT}, gesprochen_alt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    assert not (tmp_path / "s" / "ablauf.json").exists() and "ut-block" not in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")


def test_ab_wort_hinter_dem_letzten_wort_ist_renderfehler(monkeypatch, tmp_path, gesprochen_takt, bilder):
    plan = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=9))
    with pytest.raises(video_rendern.RenderFehler):
        video_rendern.szene_rendern({"format": "hoch", "bild": plan}, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")


# --- ergaenzt -----------------------------------------------------------------------------------------------------

def test_ablauf_hat_die_form_des_auftrags(tmp_path, gesprochen_takt, bilder):
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, {}, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    a = json.loads((tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8"))
    assert set(a) == {"takt", "dauer_s", "quelle", "saetze", "schritte", "bloecke", "einblendungen"}
    assert a["dauer_s"] == 4.0
    assert a["saetze"][1] == {"text": "Alles laeuft.", "start_s": 2.2, "dauer_s": 1.16, "aufnahme": "satz-02.wav",
                              "schnitt": [0.01, 1.17], "worte": [["Alles", 2.24, 2.7], ["laeuft.", 2.7, 3.3]]}
    assert a["schritte"][1] == {"vorlage": "bildszene", "start_s": 1.1, "dauer_s": 1.067, "schnitt_s": 1.233,
                                "blende_s": 0.233, "ab_satz": 0, "ab_wort": 2}
    assert a["bloecke"][0] == {"satz": 0, "text": "NULL SERVER", "start_s": 0.34, "ende_s": 1.3}
    assert a["einblendungen"][0] == {"schritt": 0, "text": "Ein Schlagwort", "start_s": 0.34, "ende_s": 1.18}
    assert str(tmp_path) not in (tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8")


def test_ablauf_nennt_nur_den_dateinamen_der_aufnahme(tmp_path, gesprochen_takt, bilder):
    gesprochen_takt.saetze[0].aufnahme = str(tmp_path / "ton" / "satz-01.wav")
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, {}, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    a = json.loads((tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8"))
    assert a["saetze"][0]["aufnahme"] == "satz-01.wav"


def test_quer_bleibt_ohne_takt_auch_mit_takt_stimme(tmp_path, gesprochen_takt, bilder):
    with pytest.raises(video_rendern.RenderFehler, match="Bildplan"):     # ab_wort gibt es quer nicht
        video_rendern.szene_rendern({"bild": BILD}, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    video_rendern.szene_rendern({"bild": BILD_ALT}, gesprochen_takt, {}, tmp_path / "q", tmp_path / "q" / "c.mp4")
    assert not (tmp_path / "q" / "ablauf.json").exists()
    assert "ut-block" not in (tmp_path / "q" / "index.html").read_text(encoding="utf-8")


def test_zu_kurze_szene_im_takt_ist_renderfehler_ohne_text(tmp_path, gesprochen_takt, bilder):
    gesprochen_takt.dauer_s = 0.05          # zwei Bilder fuer drei Schritte
    with pytest.raises(video_rendern.RenderFehler) as fehler:
        video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, {}, tmp_path / "s",
                                    tmp_path / "s" / "c.mp4")
    assert "Server" not in fehler.value.grund and str(tmp_path) not in fehler.value.grund and fehler.value.grund
    assert not (tmp_path / "s" / "index.html").exists() and not (tmp_path / "s" / "ablauf.json").exists()


# --- Nachbesserung 1 ----------------------------------------------------------------------------------------------

def test_satz_ohne_wort_zeiten_im_takt_ist_renderfehler(tmp_path, gesprochen_takt, bilder):
    gesprochen_takt.saetze[1].worte = []
    with pytest.raises(video_rendern.RenderFehler, match="Satz 2") as fehler:
        video_rendern.szene_rendern({"format": "hoch", "bild": BILD_ALT}, gesprochen_takt, {}, tmp_path / "s",
                                    tmp_path / "s" / "c.mp4")
    assert "Alles" not in fehler.value.grund and str(tmp_path) not in fehler.value.grund
    assert not (tmp_path / "s" / "index.html").exists() and not (tmp_path / "s" / "ablauf.json").exists()


def test_alle_saetze_ohne_wort_zeiten_im_takt_ist_renderfehler(tmp_path, gesprochen_takt, bilder):
    for satz in gesprochen_takt.saetze:
        satz.worte = []
    with pytest.raises(video_rendern.RenderFehler, match="Satz 1"):
        video_rendern.szene_rendern({"format": "hoch", "bild": BILD_ALT}, gesprochen_takt, {}, tmp_path / "s",
                                    tmp_path / "s" / "c.mp4")
    assert not (tmp_path / "s" / "index.html").exists() and not (tmp_path / "s" / "ablauf.json").exists()


@pytest.mark.parametrize("format, stimme, bild", [("hoch", "gesprochen_takt", BILD), ("hoch", "gesprochen_alt", BILD_ALT),
                                                  ("quer", "gesprochen_takt", BILD_ALT),
                                                  ("quer", "gesprochen_alt", BILD_ALT)])
def test_ablauf_nur_mit_untertitel_ebene(request, tmp_path, bilder, format, stimme, bild):
    video_rendern.szene_rendern({"format": format, "bild": bild}, request.getfixturevalue(stimme), {}, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    html = (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    assert (tmp_path / "s" / "ablauf.json").exists() == ('<div class="untertitel"' in html)
    assert (tmp_path / "s" / "ablauf.json").exists() == (format == "hoch" and stimme == "gesprochen_takt")


@pytest.mark.parametrize("stimme", ["gesprochen_takt", "gesprochen_alt"])
def test_alte_ablauf_datei_geht_auch_bei_ungueltigem_bildplan(request, tmp_path, bilder, stimme):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "ablauf.json").write_text("{}", encoding="utf-8")
    with pytest.raises(video_rendern.RenderFehler, match="Bildplan"):
        video_rendern.szene_rendern({"format": "hoch", "bild": B(bs("a/1.png", ab_satz=1))},
                                    request.getfixturevalue(stimme), {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    assert not (tmp_path / "s" / "ablauf.json").exists()


def test_ablauf_und_html_tragen_dieselbe_groesse_aus_der_schrift_der_marke(monkeypatch, tmp_path, gesprochen_takt,
                                                                           bilder):
    """Schlusswelle A1: die Bloecke, aus denen ablauf.json entsteht, rechnen mit derselben Anzeigeschrift wie die
    Seite. ablauf.json selbst traegt keine Groesse (seine Form halten die Tests oben fest); verglichen werden darum
    die Bloecke, die `ablauf` bekommt, mit der Groesse im HTML."""
    gefangen = []
    echt = video_rendern.ablauf
    monkeypatch.setattr(video_rendern, "ablauf", lambda g, p, b, e: (gefangen.extend(b), echt(g, p, b, e))[1])
    marke = {"schrift_anzeige": "young-serif"}
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, marke, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    html = (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    groessen = [int(x) for x in re.findall(r'class="ut-block[^"]*" style="font-size:(\d+)px', html)]
    assert gefangen and groessen == [b.groesse_px for b in gefangen]
    vorgabe = video_untertitel.bloecke(gesprochen_takt.saetze,
                                       video_slides.zeitplan(BILD, gesprochen_takt.saetze, DAUER_S, takt=True))
    assert groessen != [b.groesse_px for b in vorgabe]
    a = json.loads((tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8"))
    assert [x["text"] for x in a["bloecke"]] == [" ".join(b.zeilen) for b in gefangen]


def test_figur_schritt_ohne_figur_rechnet_in_ablauf_und_html_gleich(monkeypatch, tmp_path, gesprochen_takt, bilder):
    """Schlusswelle D2: fehlen die Mundbilder der Figur, stehen die Bloecke des Figur-Schritts in der Mitte, auf der
    Seite wie in den Bloecken, aus denen ablauf.json entsteht."""
    monkeypatch.setattr(video_slides, "FIGUREN_ORDNER", tmp_path / "keine_figuren")
    gefangen = []
    echt = video_rendern.ablauf
    monkeypatch.setattr(video_rendern, "ablauf", lambda g, p, b, e: (gefangen.extend(b), echt(g, p, b, e))[1])
    szene = {"format": "hoch", "bild": B({"vorlage": "avatar", "ab_satz": 0}, bs("a/2.png", ab_satz=1)),
             "erklaer": {"firma": "Beispiel", "titel": "Thema", "figur": "fehlt", "figur_gross": True}}
    video_rendern.szene_rendern(szene, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    html = (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    groessen = [int(x) for x in re.findall(r'class="ut-block[^"]*" style="font-size:(\d+)px', html)]
    assert gefangen and groessen == [b.groesse_px for b in gefangen]
    assert "lage-figur" not in html.split("<body>")[1] and {b.lage for b in gefangen} == {"mitte"}


def test_normal_argumente_schreiben_die_kennung_nur_im_takt():
    """Schlusswelle B: der Clip sagt selbst, dass er im Takt gebaut ist; ohne Takt bleiben die Argumente gleich."""
    a, z, t = Path("a.mp4"), Path("b.mp4"), Path("ton.wav")
    mit = video_rendern.normal_argumente(a, z, t, "hoch", takt=True)
    ohne = video_rendern.normal_argumente(a, z, t, "hoch")
    assert ohne == video_rendern.normal_argumente(a, z, t, "hoch", takt=False)
    i = mit.index("-metadata")
    assert mit[i + 1] == f"{video_rendern.TAKT_FELD}={video_rendern.TAKT_KENNUNG}"
    assert mit[:i] + mit[i + 2:] == ohne and mit[-1] == str(z)
    assert "-metadata" not in video_rendern.normal_argumente(a, z, t)


@pytest.mark.parametrize("stimme, bild, kennung", [("gesprochen_takt", BILD, True), ("gesprochen_alt", BILD_ALT, False)])
def test_szene_rendern_normalisiert_im_takt_mit_kennung(request, monkeypatch, tmp_path, bilder, stimme, bild, kennung):
    laeufe = []
    monkeypatch.setattr(video_rendern, "_lauf",
                        lambda args, *a, **k: (laeufe.append(list(args)), Path(args[-1]).write_bytes(b"x"), 0)[2])
    video_rendern.szene_rendern({"format": "hoch", "bild": bild}, request.getfixturevalue(stimme), {}, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    assert ("-metadata" in laeufe[-1]) is kennung and laeufe[-1][-1].endswith("c.mp4")


def test_takt_je_avatar_schritt(tmp_path, gesprochen_takt, bilder):
    """Lippen-Clips (24.12.2026): hochkant im Takt mit zwei avatar-Schritten wird `lippen` je Fenster aus
    figur_fenster einmal gerufen; der Clip liegt als lippen-<Schritt>.mp4 daneben, ablauf.json bleibt gleich."""
    erklaer = {"firma": "Acme", "titel": "Thema", "figur": "tux", "figur_name": "Tux", "figur_gross": False}
    bild = B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "EINS"},
             {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "ZWEI"})
    szene = {"format": "hoch", "bild": bild, "erklaer": erklaer}
    ergebnis = tmp_path / "speicher" / "ergebnis.mp4"
    ergebnis.parent.mkdir()
    ergebnis.write_bytes(b"lippen-video")
    aufrufe = []
    lippen = lambda wav, ab_s, dauer_s: (aufrufe.append((wav, ab_s, dauer_s)), ergebnis)[1]
    video_rendern.szene_rendern(szene, gesprochen_takt, {}, tmp_path / "ohne", tmp_path / "ohne" / "c.mp4")
    video_rendern.szene_rendern(szene, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4", lippen=lippen)
    plan = video_slides.zeitplan(bild, gesprochen_takt.saetze, DAUER_S, takt=True)
    fenster = video_slides.figur_fenster(plan, DAUER_S, erklaer, szene)
    assert [i for i, _, _ in fenster] == [1, 2]
    assert aufrufe == [(gesprochen_takt.wav, start, dauer) for _, start, dauer in fenster]
    html = (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    for i, start, dauer in fenster:
        assert (tmp_path / "s" / f"lippen-{i}.mp4").read_bytes() == b"lippen-video"
        assert (f'<video class="figurclip" muted playsinline src="lippen-{i}.mp4" data-start="{start:.3f}" '
                f'data-duration="{dauer:.3f}"') in html
    assert not (tmp_path / "s" / "lippen-0.mp4").exists()
    assert ((tmp_path / "s" / "ablauf.json").read_bytes() == (tmp_path / "ohne" / "ablauf.json").read_bytes())
    assert "figurclip" not in (tmp_path / "ohne" / "index.html").read_text(encoding="utf-8")


def test_alte_ablauf_datei_geht_auf_dem_weg_ohne_takt(tmp_path, gesprochen_alt, bilder):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "ablauf.json").write_text("{}", encoding="utf-8")
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD_ALT}, gesprochen_alt, {}, tmp_path / "s",
                                tmp_path / "s" / "c.mp4")
    assert not (tmp_path / "s" / "ablauf.json").exists() and (tmp_path / "s" / "index.html").exists()

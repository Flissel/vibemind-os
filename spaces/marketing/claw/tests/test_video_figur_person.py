"""Figur einer Person in der Komposition (Avatar mit Lippen-Bewegung, Aufgabe 7): der Lippen-Clip liegt als stummes
<video> ueber den Mundbildern der Figur (im Rahmen und im Schritt der Vorlage avatar), jede Szene mit einer Person
traegt das sichtbare Kennzeichen, und figur_fenster nennt genau die Strecken, in denen die Figur gross erscheint.
Ohne die neuen Felder bleibt alles wie bisher (claw/tests/test_video_komposition_gleich.py)."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw import video_untertitel as vu
from spaces.marketing.claw.tests.slide_hilfen import S
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort

ERKLAER = {"firma": "Acme", "titel": "Thema", "stufe": "", "stufe_nr": None, "stufen": 0,
           "figur": "tux", "figur_name": "Tux", "figur_gross": True}
SAETZE = [Satz("Eins.", 0.0, 2.5), Satz("Zwei.", 2.7, 2.5), Satz("Drei.", 5.4, 2.4)]
FASSUNG = "a" * 64


def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])


TAKT_SAETZE = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
               _satz(2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]


@pytest.fixture
def szene():
    return {"bildart": "slide", "uebergang": "schnitt", "variante": 0}


@pytest.fixture
def plan():
    return video_slides.zeitplan({"schritte": [S("titel", 0), S("stichpunkte", 1)]}, SAETZE, 8.0)


@pytest.fixture
def marke():
    return {"akzent": "#22AA66"}


def _plan(*schritte, takt=False):
    if takt:
        return video_slides.zeitplan({"schritte": list(schritte)}, TAKT_SAETZE, 4.0, takt=True)
    return video_slides.zeitplan({"schritte": list(schritte)}, SAETZE, 8.0)


def _wurzel_klassen(html: str) -> list[str]:
    return re.search(r'<div id="szene" class="([^"]*)"', html).group(1).split()


def _video(name: str, start: float, dauer: float, spur: int) -> str:
    return (f'<video class="figurclip" muted playsinline src="{name}" data-start="{start:.3f}" '
            f'data-duration="{dauer:.3f}" data-track-index="{spur}"></video>')


# --- Komposition: Clip und Kennzeichen --------------------------------------------------------------------------------

def test_ohne_neue_felder_wie_bisher(szene, plan, marke):
    alt = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer=dict(ERKLAER))
    assert "figurclip" not in alt and "kennzeichen" not in alt


def test_figur_clip_im_rahmen(szene, plan, marke):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "figur_clip": "lippen-0.mp4"})
    assert ('<video class="figurclip" muted playsinline src="lippen-0.mp4" data-start="0.000" '
            'data-duration="8.000" data-track-index="6"></video>') in html
    assert html.count("figur_zu.png") == 1          # die Bilder bleiben darunter
    # das Video steht nach den drei Bildern in der wippenden Ebene der Figur
    assert ('<img class="m2" src="figur_offen.png" alt=""><video class="figurclip"' in html)
    assert video_slides.FIGUR_CLIP_SPUR == 6


@pytest.mark.parametrize("name", ["../x.mp4", "lippen-1.mov", "clip-1.mp4", 7, "lippen-1.mp4\" onerror=\"x"])
def test_figur_clip_nur_schlichter_name(szene, plan, marke, name):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "figur_clip": name})
    assert "figurclip" not in html


@pytest.mark.parametrize("format_", ["quer", "hoch"])
def test_kennzeichen_in_jedem_format(szene, plan, marke, format_):
    html = video_slides.komposition({**szene, "format": format_}, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "kennzeichen": "KI-generiert"})
    assert html.count('<div class="kennzeichen">KI-generiert</div>') == 1


def test_kennzeichen_wird_maskiert(szene, plan, marke):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "kennzeichen": "<b>"})
    assert '<div class="kennzeichen">&lt;b&gt;</div>' in html


def test_kennzeichen_auch_ohne_grosse_figur(szene, plan, marke):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "figur_gross": False, "kennzeichen": "KI-generiert"})
    assert "figur-gross" not in _wurzel_klassen(html)
    assert html.count('<div class="kennzeichen">KI-generiert</div>') == 1


def test_figur_clip_im_takt_schritt(marke):
    plan = _plan({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "EINS"},
                 {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "ZWEI"}, takt=True)
    assert [p.vorlage for p in plan] == ["avatar", "avatar"]
    plan[0].felder = {**plan[0].felder, "figur_clip": "lippen-2.mp4"}
    html = video_slides.komposition({"format": "hoch"}, plan, marke, "ton.wav", 4.0, erklaer=dict(ERKLAER),
                                    saetze=TAKT_SAETZE)
    assert video_slides.im_takt({"format": "hoch"}, TAKT_SAETZE)
    erster = html.split('id="schritt1"', 1)[1].split('id="schritt2"', 1)[0]
    zweiter = html.split('id="schritt2"', 1)[1].split('<div class="kopfzeile">', 1)[0]
    p = plan[0]
    clip = (f'<video class="figurclip" muted playsinline src="lippen-2.mp4" data-start="{p.start_s:.3f}" '
            f'data-duration="{p.dauer_s:.3f}"')
    assert clip in erster and '<div class="figur mitte">' in erster
    assert erster.index('<div class="figur mitte">') < erster.index(clip)       # in der Figur des Schritts
    assert '<div class="figur mitte">' in zweiter and "figurclip" not in zweiter
    assert html.count("figurclip\"") == 1


# --- figur_fenster ----------------------------------------------------------------------------------------------------

def test_figur_fenster():
    titel = _plan(S("titel", 0), S("stichpunkte", 1))
    assert video_slides.figur_fenster(titel, 8.0, dict(ERKLAER)) == [(None, 0.0, 8.0)]
    assert video_slides.figur_fenster(titel, 8.0, {**ERKLAER, "figur_gross": False}) == []
    mit_ausgaengen = _plan(S("titel", 0), S("ausgaenge", 1))
    assert video_slides.figur_fenster(mit_ausgaengen, 8.0, dict(ERKLAER)) == []
    for takt in (False, True):
        zwei = _plan({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "EINS"},
                     {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "ZWEI"}, takt=takt)
        assert video_slides.figur_fenster(zwei, 8.0, {**ERKLAER, "figur_gross": False}) == [
            (1, zwei[0].start_s, zwei[0].dauer_s), (2, zwei[1].start_s, zwei[1].dauer_s)]
    gemischt = _plan(S("titel", 0), {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "ZWEI"})
    assert video_slides.figur_fenster(gemischt, 8.0, dict(ERKLAER)) == [
        (None, 0.0, 8.0), (2, gemischt[1].start_s, gemischt[1].dauer_s)]
    assert video_slides.figur_fenster(gemischt, 8.0, None) == []
    assert video_slides.figur_fenster(gemischt, 8.0, {**ERKLAER, "figur": "keine_figur_da"}) == []


LAGEN = {
    "gross": (lambda: _plan(S("titel", 0), S("stichpunkte", 1)), dict(ERKLAER)),
    "klein": (lambda: _plan(S("titel", 0), S("stichpunkte", 1)), {**ERKLAER, "figur_gross": False}),
    "gross_mit_ausgaengen": (lambda: _plan(S("titel", 0), S("ausgaenge", 1)), dict(ERKLAER)),
    "gross_mit_avatar": (lambda: _plan(S("titel", 0), {"vorlage": "avatar", "ab_satz": 1}), dict(ERKLAER)),
    "klein_mit_avatar": (lambda: _plan(S("titel", 0), {"vorlage": "avatar", "ab_satz": 1}),
                         {**ERKLAER, "figur_gross": False}),
    "ohne_rahmen": (lambda: _plan(S("titel", 0), S("stichpunkte", 1)), None),
    "ohne_bilder": (lambda: _plan(S("titel", 0), S("stichpunkte", 1)), {**ERKLAER, "figur": "keine_figur_da"}),
}


@pytest.mark.parametrize("lage", sorted(LAGEN))
@pytest.mark.parametrize("format_", ["quer", "hoch"])
def test_fenster_und_komposition_einig(lage, format_, marke):
    baue, erklaer = LAGEN[lage]
    plan = baue()
    html = video_slides.komposition({"format": format_}, plan, marke, "ton.wav", 8.0, erklaer=erklaer)
    rahmen = (None, 0.0, 8.0) in video_slides.figur_fenster(plan, 8.0, erklaer)
    gross = "figur-gross" in _wurzel_klassen(html)
    assert gross == rahmen
    assert ('<div class="figur gross">' in html) == rahmen


# --- figur_von --------------------------------------------------------------------------------------------------------

def test_figur_von(tmp_path):
    ordner = tmp_path / "eule" / FASSUNG
    ordner.mkdir(parents=True)
    for name in video_slides.MUNDBILDER:
        (ordner / f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    mit = {**ERKLAER, "figur": "eule", "figur_ablage": str(tmp_path), "figur_fassung": FASSUNG}
    assert video_slides.figur_von(mit) == {f"figur_{n}.png": ordner / f"{n}.png" for n in video_slides.MUNDBILDER}
    ohne = video_slides.figur_von(dict(ERKLAER))
    assert ohne == video_slides.figur_dateien("tux") != {}
    assert all(video_slides.FIGUREN_ORDNER in p.parents for p in ohne.values())
    leer = tmp_path / "leer"
    leer.mkdir()
    assert video_slides.figur_von({**mit, "figur_ablage": str(leer)}) == {}
    assert video_slides.figur_von(None) == {}


# --- Stilblaetter -----------------------------------------------------------------------------------------------------

def _regel(css: str, selektor: str) -> str:
    m = re.search(r"(?:^|\})\s*([^{}]*" + re.escape(selektor) + r"[^{}]*)\{([^}]*)\}", css)
    assert m, selektor
    return m.group(2)


def test_css_hat_die_regeln():
    erklaer = (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")
    hoch = (video_slides._ORDNER / "hoch.css").read_text(encoding="utf-8")
    clip = _regel(erklaer, ".figurclip")
    for teil in ("position: absolute", "inset: 0", "width: 100%", "height: 100%", "object-fit: cover",
                 "border-radius: inherit"):
        assert teil in clip, teil
    zeichen = _regel(erklaer, ".kennzeichen")
    assert "right:" in zeichen and "bottom:" in zeichen
    assert int(re.search(r"font-size: (\d+)px", zeichen).group(1)) >= 22 * 1920 / 1080   # quer 1920 breit
    assert re.search(r"background: rgba\(0, ?0, ?0, ?\.\d+\)", zeichen)                   # halb deckend
    assert _regel(hoch, ".hoch .kennzeichen")


# --- ueber den Brief hinaus -------------------------------------------------------------------------------------------

def _px(regel: str, name: str) -> list[int]:
    return [int(x) for x in re.findall(r"(\d+)px", re.search(name + r": ([^;]+);", regel).group(1))]


def test_kennzeichen_hochkant_ausserhalb_untertitel_und_fortschritt():
    hoch = (video_slides._ORDNER / "hoch.css").read_text(encoding="utf-8")
    regel = _regel(hoch, ".hoch .kennzeichen")
    groesse, zeile, unten = _px(regel, "font-size")[0], _px(regel, "line-height")[0], _px(regel, "bottom")[0]
    innen = _px(regel, "padding")[0]
    assert groesse >= 22
    unterkante = 1920 - unten
    oberkante = unterkante - zeile - 2 * innen - 2                     # mit Rand 1 px
    # Bloecke der Untertitel: zwei Zeilen um MITTE_Y (Folie) und MITTE_Y_FIGUR (Figur-Schritt), mit Kontur
    folie = vu.MITTE_Y + vu.GROESSE_MAX_PX * 1.02 + vu.RAND_PX
    figur = vu.MITTE_Y_FIGUR + vu.GROESSE_FIGUR_MAX_PX * 1.02 + vu.RAND_PX
    assert oberkante > max(folie, figur)
    assert unterkante < 1920 - 6                                       # ueber dem Fortschrittsbalken (6 px)


def test_stil_der_person_nur_mit_person(szene, plan, marke):
    roh = (video_slides._ORDNER / "erklaer.css").read_text(encoding="utf-8")
    ohne = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer=dict(ERKLAER))
    mit = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "kennzeichen": "KI"})
    assert roh not in ohne and video_slides._baustein("erklaer.css") in ohne
    assert roh in mit and ".kennzeichen" in mit
    hoch_roh = (video_slides._ORDNER / "hoch.css").read_text(encoding="utf-8")
    hoch = video_slides.komposition({**szene, "format": "hoch"}, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "kennzeichen": "KI"})
    assert hoch_roh in hoch


@pytest.mark.parametrize("wert", ["", "   ", "x" * 41, 7, None])
def test_kein_kennzeichen_ohne_gueltigen_wert(szene, plan, marke, wert):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "kennzeichen": wert})
    assert "kennzeichen" not in html


def test_kein_clip_im_rahmen_ohne_grosse_figur(szene, plan, marke):
    # ohne grosse Figur gibt es kein Fenster fuer den Rahmen, also auch keinen Clip darin
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "figur_gross": False, "figur_clip": "lippen-0.mp4"})
    assert "figurclip" not in html


def test_rahmen_und_schritt_clip_auf_verschiedenen_spuren(marke):
    plan = _plan(S("titel", 0), {"vorlage": "avatar", "ab_satz": 1, "figur_clip": "lippen-2.mp4"})
    html = video_slides.komposition({}, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "figur_clip": "lippen-0.mp4"})
    spuren = re.findall(r'class="figurclip"[^>]*data-track-index="(\d+)"', html)
    assert len(spuren) == 2 and len(set(spuren)) == 2 and spuren.count(str(video_slides.FIGUR_CLIP_SPUR)) == 1
    p = plan[1]
    assert f'src="lippen-2.mp4" data-start="{p.start_s:.3f}" data-duration="{p.dauer_s:.3f}"' in html


def test_schritt_clip_ohne_figur_entfaellt(marke):
    plan = _plan(S("titel", 0), {"vorlage": "avatar", "ab_satz": 1, "figur_clip": "lippen-2.mp4"})
    for erklaer in (None, {**ERKLAER, "figur": "keine_figur_da"}):
        html = video_slides.komposition({}, plan, marke, "ton.wav", 8.0, erklaer=erklaer)
        assert "figurclip" not in html

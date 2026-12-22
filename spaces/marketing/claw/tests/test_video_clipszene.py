"""Vorlage clipszene (22.12.2026): ein kurzes Video fuellt das ganze Bild, darueber wie bei der Bildszene ein
Schlagwort auf dunklem Balken; der Clip ist stumm, der Ton der Szene bleibt die Stimme. Der Schritt liegt ueber dem
Rahmen des Erklaervideos (VOLLBILD_VORLAGEN) und zeigt das Logo der Marke in der Ecke."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import FELDER, VORLAGEN, ZEILE_MAX, bild_pruefen, komposition, zeitplan

ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}


def _bild(ohne: tuple[str, ...] = (), **felder):
    schritt = S("clipszene", 1, **felder)
    for name in ohne:
        schritt.pop(name, None)
    return {"schritte": [S("titel", 0), schritt, S("zahl", 2)]}


def _html(marke=None, erklaer=None, ohne: tuple[str, ...] = (), **felder):
    extra = {k: felder.pop(k) for k in ("format", "nr", "variante", "bildart") if k in felder}   # gehoeren zur Szene
    plan = zeitplan(_bild(ohne, **felder), SAETZE_1_2_3, 6.0)
    return komposition(szene(**extra), plan, marke or {}, "ton.wav", 6.0, erklaer=erklaer)


def _schritt(html: str, nr: int = 2) -> str:
    """HTML des Schritts `nr` (bis zum naechsten Schritt)."""
    return html.split(f'<div id="schritt{nr}" ', 1)[1].split(f'<div id="schritt{nr + 1}" ', 1)[0]


def _css_regeln(css: str) -> list[tuple[list[str], str]]:
    """(Selektoren, Rumpf) je Regel, ohne Kommentare."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [([s.strip() for s in kopf.split(",")], rumpf) for kopf, rumpf in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def _geteilt(css: str, a: str, b: str) -> bool:
    """Steht `a` in derselben Selektorliste wie `b` (eine Regel fuer beide, keine Kopie)?"""
    return any(a in sel and b in sel for sel, _ in _css_regeln(css))


# --- Pruefung -------------------------------------------------------------------------------

def test_vorlage_und_felder():
    assert "clipszene" in VORLAGEN and "clipszene" in video_slides.HOCH_VORLAGEN
    assert "clipszene" in video_slides.VOLLBILD_VORLAGEN
    assert FELDER["clipszene"] == ("datei", "ab_s", "schlagwort", "unterzeile")


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_gueltig_in_beiden_formaten(format):
    assert bild_pruefen(_bild(), 3, format=format) == []
    assert bild_pruefen(_bild(ab_s=0), 3, format=format) == []
    assert bild_pruefen(_bild(ab_s=2.5), 3, format=format) == []
    assert bild_pruefen(_bild(ab_s=600), 3, format=format) == []
    assert bild_pruefen(_bild(ohne=("schlagwort",)), 3, format=format) == []          # alles ausser datei freiwillig
    assert bild_pruefen(_bild(schlagwort="", unterzeile=""), 3, format=format) == []
    assert bild_pruefen(_bild(schlagwort="x" * 28, unterzeile="y" * ZEILE_MAX), 3, format=format) == []


def test_datei_pflicht_und_grenze():
    def fehler(**felder):
        return bild_pruefen(_bild(**felder), 3)
    assert "Schritt 2, clipszene: datei fehlt" in bild_pruefen(_bild(ohne=("datei",)), 3)
    assert "Schritt 2, clipszene: datei fehlt" in fehler(datei="")
    assert "Schritt 2, clipszene: datei fehlt" in fehler(datei=5)
    assert "Schritt 2, clipszene: datei fehlt" in fehler(datei=["test/a.mp4"])
    assert any("clipszene: datei ist zu lang" in f for f in fehler(datei="t/" + "x" * 119))
    assert fehler(datei="t/" + "x" * 118) == []


@pytest.mark.parametrize("ab_s", ["2", True, False, -0.1, -1, 600.5, 601, None, float("nan")])
def test_ab_s_ist_eine_zahl_von_0_bis_600(ab_s):
    assert "Schritt 2, clipszene: ab_s ist eine Zahl von 0 bis 600" in bild_pruefen(_bild(ab_s=ab_s), 3)


def test_schlagwort_und_unterzeile_grenzen():
    assert "Schritt 2, clipszene: schlagwort ist zu lang (29 statt hoechstens 28 Zeichen)" in bild_pruefen(
        _bild(schlagwort="x" * 29), 3)
    zu_lang = bild_pruefen(_bild(unterzeile="y" * (ZEILE_MAX + 1)), 3)
    assert any("clipszene: unterzeile ist zu lang" in f for f in zu_lang)


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_mehr_und_bilder_nie(format):
    assert "Schritt 2, clipszene: mehr gibt es auf dieser Folie nicht" in bild_pruefen(
        _bild(mehr="Ein anderes Video"), 3, format=format)
    assert "Schritt 2, clipszene: bilder gibt es auf dieser Folie nicht" in bild_pruefen(
        _bild(bilder=["a.png"]), 3, format=format)


# --- HTML -----------------------------------------------------------------------------------

@pytest.mark.parametrize("erklaer", [None, ERKLAER])
@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_video_mit_start_und_dauer_des_schritts(erklaer, format):
    teil = _schritt(_html(erklaer=erklaer, format=format, clip_name="clip-2.mp4"))
    # Schritt 2 beginnt mit Satz 1 (2,15 s) und steht bis Satz 2 (4,3 s)
    assert ('<video class="vollclip" muted playsinline src="clip-2.mp4" data-start="2.150" data-duration="2.150" '
            'data-track-index="3"></video>') in teil
    assert re.match(r'class="clip schritt v0 t-clipszene vollschritt" ', teil)


def test_kein_zoom_auf_dem_clip():
    """Auch ein langer Schritt, der sonst langsam heranfuehre (_steht_still), bekommt keinen Zoom."""
    plan = zeitplan({"schritte": [S("titel", 0), S("clipszene", 1, clip_name="clip-2.mp4")]}, SAETZE_1_2_3, 12.0)
    assert video_slides._steht_still(plan[1])
    teil = _schritt(komposition(szene(), plan, {}, "ton.wav", 12.0))
    assert "zoom" not in teil and '<div class="bewegung">' in teil


@pytest.mark.parametrize("fremd", ["../clip.mp4", "a/clip.mp4", "a\\clip.mp4", "clip.mov", "clip.png", 'c"lip.mp4',
                                   "clip.mp4\" onerror=\"x", "clip .mp4", "", 5, None])
def test_kein_video_bei_fremdem_namen(fremd):
    teil = _schritt(_html(clip_name=fremd))
    assert "<video" not in teil and "onerror" not in teil


def test_ohne_clip_name_kein_video():
    assert "<video" not in re.sub(r"<style>.*?</style>", "", _html(), flags=re.S)


@pytest.mark.parametrize("nr", [1, 2, 3])
def test_ohne_deko_in_jedem_layout(nr):
    html = _html(nr=nr, clip_name="clip-2.mp4")
    if nr > 1:
        assert 'class="deko"' in _schritt(html, 1)                 # die anderen Schritte behalten sie
    assert "deko" not in _schritt(html) and 'class="nummer"' not in _schritt(html)
    assert re.match(rf'class="clip schritt v{nr - 1} t-clipszene vollschritt" ', _schritt(html))


@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_ecklogo_nur_mit_logo(tmp_path, erklaer):
    (tmp_path / "marke.png").write_bytes(b"\x89PNG")
    marke = {"logo": str(tmp_path / "marke.png")}
    assert '<img class="ecklogo" src="logo.png" alt="">' in _schritt(_html(marke=marke, erklaer=erklaer))
    assert "ecklogo" not in _schritt(_html(marke=marke, erklaer=erklaer), 1)
    assert 'class="ecklogo"' not in _html(erklaer=erklaer)


def test_schlagwort_und_unterzeile_escaped():
    teil = _schritt(_html(clip_name="clip-2.mp4", schlagwort="Klein <b>fett</b>", unterzeile="Und <i>drunter</i>"))
    assert "Klein &lt;b&gt;fett&lt;/b&gt;" in teil and "<b>fett" not in teil
    assert "Und &lt;i&gt;drunter&lt;/i&gt;" in teil and "<i>drunter" not in teil
    assert 'class="schleier"' in teil
    assert re.search(r'<h2 class="schlagwort rein" style="--d:.2s; --s:[0-9.]+">', teil)


def test_ohne_schlagwort_und_unterzeile_kein_balken():
    teil = _schritt(_html(clip_name="clip-2.mp4", ohne=("schlagwort",)))
    assert "<video" in teil and "schleier" not in teil and "schlagwort" not in teil and "unterzeile" not in teil
    teil = _schritt(_html(clip_name="clip-2.mp4", schlagwort="  ", unterzeile=""))
    assert "schleier" not in teil


def test_nur_unterzeile_oder_nur_schlagwort():
    nur_unter = _schritt(_html(ohne=("schlagwort",), unterzeile="Nur darunter"))
    assert 'class="schleier"' in nur_unter and "<h2" not in nur_unter and ">Nur darunter</p>" in nur_unter
    nur_wort = _schritt(_html(schlagwort="Nur oben"))
    assert 'class="schleier"' in nur_wort and ">Nur oben</h2>" in nur_wort and "unterzeile" not in nur_wort


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_schlagwort_skala_wie_bildszene(format):
    text = "Schnell und einfach zum Ziel"
    s = float(re.search(r'--s:([0-9.]+)"', _schritt(_html(format=format, schlagwort=text))).group(1))
    assert s == video_slides._s_schlagwort(text, format)


def test_hochformat_wurzel_und_vollbild_css():
    html = _html(format="hoch", clip_name="clip-2.mp4")
    assert re.search(r'class="wurzel[^"]*\bhoch\b', html)
    assert video_slides._baustein("vollbild.css") in html
    assert video_slides._baustein("vollbild.css") in _html(clip_name="clip-2.mp4")


def test_clip_szene_beginnt_mit_titel_aus_dem_schlagwort():
    plan = zeitplan({"schritte": [S("clipszene", 0, unterzeile="Und drunter"), S("zahl", 1)]}, SAETZE_1_2_3, 6.0)
    teil = _schritt(komposition(szene(bildart="clip"), plan, {}, "ton.wav", 6.0), 1)
    assert re.match(r'class="clip schritt v0 t-titel" ', teil)
    assert ">Ein Schlagwort</h1>" in teil and ">Und drunter</p>" in teil and "<video" not in teil


# --- Stil -----------------------------------------------------------------------------------

def test_stil_geteilt_mit_der_bildszene():
    """Balken, Strich, Schlagwort und Unterzeile teilen sich die Regeln mit der Bildszene (Selektorlisten)."""
    stil, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    for a, b in ((".t-clipszene .clipszene", ".t-bildszene .bildszene"),
                 (".t-clipszene .vollclip", ".t-bildszene .vollbild"),
                 (".t-clipszene .schleier", ".t-bildszene .schleier"),
                 (".t-clipszene .schleier::before", ".t-bildszene .schleier::before"),
                 (".t-clipszene .schlagwort", ".t-bildszene .schlagwort"),
                 (".t-clipszene .unterzeile", ".t-bildszene .unterzeile")):
        assert _geteilt(stil, a, b), a
    for a, b in ((".hoch .t-clipszene .schleier", ".hoch .t-bildszene .schleier"),
                 (".hoch .t-clipszene .schleier::before", ".hoch .t-bildszene .schleier::before"),
                 (".hoch .t-clipszene .schlagwort", ".hoch .t-bildszene .schlagwort"),
                 (".hoch .t-clipszene .unterzeile", ".hoch .t-bildszene .unterzeile")):
        assert _geteilt(hoch, a, b), a
    # weiss mit harter Schattenkante wie die Bildszene: die Farbregel gilt fuer beide
    assert any(".t-clipszene .schlagwort" in sel and "#FFFFFF" in rumpf and "text-shadow" in rumpf
               for sel, rumpf in _css_regeln(stil))
    assert any(".t-clipszene .vollclip" in sel and "object-fit: cover" in rumpf for sel, rumpf in _css_regeln(stil))
    assert "gradient" not in stil and "gradient" not in hoch


def test_stil_hoch_beginnt_immer_mit_hoch():
    for selektoren, _ in _css_regeln(video_slides._baustein("hoch.css")):
        assert all(s.startswith(".hoch") for s in selektoren), selektoren

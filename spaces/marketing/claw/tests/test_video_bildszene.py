"""Vorlage bildszene (22.12.2026): ein Bild fuellt das ganze Bild, darauf Schlagwort und Unterzeile; der Schritt
liegt ueber dem Rahmen des Erklaervideos und zeigt das Logo der Marke in der Ecke."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import FELDER, VORLAGEN, ZEILE_MAX, bild_pruefen, komposition, zeitplan

ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}


def _bild(**felder):
    return {"schritte": [S("titel", 0), S("bildszene", 1, **felder), S("zahl", 2)]}


def _html(marke=None, erklaer=None, **felder):
    extra = {k: felder.pop(k) for k in ("format", "nr", "variante") if k in felder}     # gehoeren zur Szene
    plan = zeitplan(_bild(**felder), SAETZE_1_2_3, 6.0)
    return komposition(szene(**extra), plan, marke or {}, "ton.wav", 6.0, erklaer=erklaer)


def _schritt(html: str, nr: int = 2) -> str:
    """HTML des Schritts `nr` (bis zum naechsten Schritt)."""
    return html.split(f'<div id="schritt{nr}" ', 1)[1].split(f'<div id="schritt{nr + 1}" ', 1)[0]


def _regel(css: str, selektor: str) -> str:
    """Rumpf der ersten Regel, deren Selektorliste `selektor` enthaelt."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for kopf, rumpf in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selektor in kopf:
            return rumpf
    raise AssertionError(f"keine Regel fuer {selektor}")


def _regeln(css: str, selektor: str) -> str:
    """Ruempfe aller Regeln, deren Selektorliste genau `selektor` nennt, in der Reihenfolge der Datei."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    teile = [rumpf for kopf, rumpf in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
             if selektor in (k.strip() for k in kopf.split(","))]
    assert teile, f"keine Regel fuer {selektor}"
    return " ".join(teile)


# --- Pruefung -------------------------------------------------------------------------------

def test_vorlage_und_felder():
    assert "bildszene" in VORLAGEN
    assert FELDER["bildszene"] == ("datei", "schlagwort", "unterzeile")
    assert video_slides.SCHLAGWORT_MAX == 28
    assert video_slides.VOLLBILD_VORLAGEN == ("bildszene", "avatar", "clipszene")


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_gueltig_in_beiden_formaten(format):
    assert bild_pruefen(_bild(), 3, format=format) == []
    assert bild_pruefen(_bild(unterzeile=""), 3, format=format) == []          # unterzeile freiwillig
    ohne = _bild()
    del ohne["schritte"][1]["unterzeile"]
    assert bild_pruefen(ohne, 3, format=format) == []
    assert bild_pruefen(_bild(schlagwort="x" * 28, unterzeile="y" * ZEILE_MAX), 3, format=format) == []


def test_pflichtfelder_und_grenzen():
    def fehler(**felder):
        return bild_pruefen(_bild(**felder), 3)
    ohne = _bild()
    del ohne["schritte"][1]["schlagwort"]
    assert "Schritt 2, bildszene: schlagwort fehlt" in bild_pruefen(ohne, 3)
    assert "Schritt 2, bildszene: schlagwort fehlt" in fehler(schlagwort="  ")
    assert "Schritt 2, bildszene: schlagwort ist zu lang (29 statt hoechstens 28 Zeichen)" in fehler(schlagwort="x" * 29)
    assert "Schritt 2, bildszene: datei fehlt" in fehler(datei="")
    ohne_datei = _bild()
    del ohne_datei["schritte"][1]["datei"]
    assert "Schritt 2, bildszene: datei fehlt" in bild_pruefen(ohne_datei, 3)
    assert any("bildszene: unterzeile ist zu lang" in f for f in fehler(unterzeile="y" * (ZEILE_MAX + 1)))


def test_mehr_nur_quer_bilder_nie():
    assert bild_pruefen(_bild(mehr="Ein anderes Video"), 3) == []
    assert "Schritt 2, bildszene: mehr gibt es im Hochformat nicht" in bild_pruefen(
        _bild(mehr="Ein anderes Video"), 3, format="hoch")
    assert "Schritt 2, bildszene: bilder gibt es auf dieser Folie nicht" in bild_pruefen(_bild(bilder=["a.png"]), 3)


# --- HTML -----------------------------------------------------------------------------------

@pytest.mark.parametrize("erklaer", [None, ERKLAER])
@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_bild_schlagwort_und_unterzeile(erklaer, format):
    teil = _schritt(_html(erklaer=erklaer, bild_name="bild1.jpg", format=format,
                          schlagwort="Klein <b>fett</b>", unterzeile="Und <i>drunter</i>"))
    assert re.match(r'class="clip schritt v0 t-bildszene vollschritt" ', teil)
    assert '<img class="vollbild" src="bild1.jpg" alt="">' in teil
    assert "Klein &lt;b&gt;fett&lt;/b&gt;" in teil and "<b>fett" not in teil   # gross nur per CSS, nie in Python
    assert "Und &lt;i&gt;drunter&lt;/i&gt;" in teil and "<i>drunter" not in teil
    assert 'class="schleier"' in teil


def test_faehrt_immer_langsam_heran():
    teil = _schritt(_html(bild_name="bild1.jpg"))                  # 2,15 s: stuende sonst nicht still genug
    assert 'class="bewegung zoom" style="--zoom-dauer:2.15s"' in teil
    assert 'class="bewegung zoom"' not in _schritt(_html(), 1)     # der kurze Titel davor nicht


def test_ohne_bild_name_leerer_grund():
    assert '<img class="vollbild"' not in _html()
    for fremd in ("../x.png", "a b.png", "x.gif", 5):
        assert '<img class="vollbild"' not in _html(bild_name=fremd), fremd


def test_ohne_unterzeile_kein_leerer_absatz():
    assert 'class="unterzeile' not in _schritt(_html(unterzeile=""))
    assert 'class="unterzeile' in _schritt(_html())


@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_ecklogo_nur_mit_logo(tmp_path, erklaer):
    (tmp_path / "marke.png").write_bytes(b"\x89PNG")
    marke = {"logo": str(tmp_path / "marke.png")}
    teil = _schritt(_html(marke=marke, erklaer=erklaer, bild_name="bild1.jpg"))
    assert '<img class="ecklogo" src="logo.png" alt="">' in teil
    assert "ecklogo" not in _schritt(_html(marke=marke, erklaer=erklaer), 1)   # nur die Bildszene
    assert 'class="ecklogo"' not in _html(erklaer=erklaer, bild_name="bild1.jpg")      # ohne Logo


@pytest.mark.parametrize("nr", [2, 3])
def test_ohne_deko_in_jedem_layout(nr):
    html = _html(nr=nr)
    assert 'class="deko"' in _schritt(html, 1)                     # die anderen Schritte behalten sie
    assert "deko" not in _schritt(html) and 'class="nummer"' not in _schritt(html)
    assert re.match(rf'class="clip schritt v{nr - 1} t-bildszene vollschritt" ', _schritt(html))


def test_mehr_karte_quer_im_schritt():
    teil = _schritt(_html(mehr="Ein anderes Video"))
    assert '<div class="mehr"><span>Mehr dazu im Video</span><b>Ein anderes Video</b></div>' in teil


def test_figur_momente_ohne_sonderfall():
    plan = zeitplan(_bild(), SAETZE_1_2_3, 6.0)
    assert (round(plan[1].start_s + 0.3, 3), video_slides.NEIGUNG_FOLIE) in video_slides.figur_momente(plan)


def test_ohne_bildszene_bleibt_das_html_gleich():
    """Der Zusatz an der Komposition greift nur bei VOLLBILD_VORLAGEN."""
    html = komposition(szene(), zeitplan({"schritte": [S("titel", 0), S("zahl", 1)]}, SAETZE_1_2_3, 6.0), {},
                       "ton.wav", 6.0)
    assert "vollschritt" not in re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    assert "ecklogo" not in re.sub(r"<style>.*?</style>", "", html, flags=re.S)


# --- Stil -----------------------------------------------------------------------------------

def test_stil_vollschritt_deckt_den_rahmen():
    stil = video_slides._baustein("vollbild.css")
    regel = _regel(stil, ".vollschritt")
    assert "z-index: 7" in regel and "background: var(--grund)" in regel and "inset: 0" in regel
    assert "top: 0" in _regel(video_slides._baustein("hoch.css"), ".vollschritt")


def test_stil_schlagwort_gross_per_css_ohne_verlauf():
    """Nach dem ersten echten Render (22.12.): weiss mit harter Schattenkante auf dem dunkleren Schleier, in jedem
    Format und bei jeder Marke (hoch.css setzt keine eigene Farbe)."""
    stil, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    regel = _regeln(stil, ".t-bildszene .schlagwort")
    assert "text-transform: uppercase" in regel and "color: #FFFFFF" in regel and "var(--akzent)" not in regel
    assert "text-shadow: 0 4px 0 rgba(0,0,0,.6)" in regel                  # flache Kante: kein Weichzeichner
    assert "text-transform: uppercase" in _regeln(stil, ".t-bildszene .unterzeile")
    assert "#FFFFFF" in _regeln(stil, ".t-bildszene .unterzeile").upper()
    assert "rgba(0,0,0,.72)" in _regeln(stil, ".t-bildszene .schleier").replace(" ", "")
    assert "color" not in _regeln(hoch, ".hoch .t-bildszene .schlagwort")
    assert "gradient" not in stil and "gradient" not in hoch


def test_stil_akzentstrich_ueber_dem_text():
    stil, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    quer = _regeln(stil, ".t-bildszene .schleier::before")
    assert 'content: ""' in quer and "background: var(--akzent)" in quer
    assert "width: 120px" in quer and "height: 12px" in quer
    hochkant = _regeln(hoch, ".hoch .t-bildszene .schleier::before")
    assert "width: 140px" in hochkant and "height: 14px" in hochkant


def test_stil_groessen_passen_zur_skala():
    """Grundgroessen im CSS und in _SCHLAGWORT_PLATZ sind dieselben: quer 120, hoch 132 (Unterzeile 46 und 52)."""
    stil, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    assert video_slides._SCHLAGWORT_PLATZ["quer"] == (1480, 120)
    assert video_slides._SCHLAGWORT_PLATZ["hoch"] == (836, 132)
    assert "font-size: calc(120px * var(--s, 1))" in _regeln(stil, ".t-bildszene .schlagwort")
    assert "font-size: calc(132px * var(--s, 1))" in _regeln(hoch, ".hoch .t-bildszene .schlagwort")
    assert "font-size: 46px" in _regeln(stil, ".t-bildszene .unterzeile")
    assert "font-size: 52px" in _regeln(hoch, ".hoch .t-bildszene .unterzeile")


def test_schlagwort_im_schwersten_geladenen_gewicht():
    """Die Anzeigeschrift steht im schwersten Gewicht, dessen Datei vorliegt; nie ein erfundenes (font-synthesis)."""
    stil = video_slides._baustein("stil.css")
    assert "font-weight: var(--gewicht-anzeige)" in _regeln(video_slides._baustein("vollbild.css"),
                                                            ".t-bildszene .schlagwort")
    assert "font-synthesis: none" in _regel(stil, ".wurzel")
    for sid in video_slides.REGISTER:
        if video_slides._gewichte(sid):
            variablen = video_slides._schriften_css({"schrift_anzeige": sid})[1]
            assert f"--gewicht-anzeige: {max(video_slides._gewichte(sid))};" in variablen, sid


def _s(html: str) -> float:
    return float(re.search(r'class="schlagwort rein" style="--d:.2s; --s:([0-9.]+)"', _schritt(html)).group(1))


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_schlagwort_skala(format):
    """Kurz bleibt voll; ein Wort bricht nie, und hoechstens zwei Zeilen (geschaetzt wie stil.css und hoch.css)."""
    assert _s(_html(format=format, schlagwort="Mehr Zeit")) == 1.0
    breite, px = video_slides._SCHLAGWORT_PLATZ[format]
    s = _s(_html(format=format, schlagwort="x" * 28))                  # ein Wort aus 28 Zeichen: eine Zeile
    assert s < 1.0 and 28 * video_slides.SCHLAGWORT_EM * px * s <= breite
    for text in ("Schnell und einfach zum Ziel", "Wir bauen Ihnen den Prototyp", "Ab ins Netz mit einem Klick"):
        s = _s(_html(format=format, schlagwort=text))
        pro = int(breite / (px * s * video_slides.SCHLAGWORT_EM))
        # + 0,5 Zeichen: sonst rundet int() in _zeilen genau an der Grenze (15 Zeichen) auf 14 ab
        assert video_slides._zeilen(text, (pro + .5) * px * s * video_slides._ZEICHEN_EM, px * s) <= 2, (format, text)
    assert (_s(_html(format="hoch", schlagwort="Schnell und einfach zum Ziel"))
            < _s(_html(format="quer", schlagwort="Schnell und einfach zum Ziel")))


def test_clip_szene_beginnt_mit_titel_aus_dem_schlagwort():
    """Eine Bildszene als erster Schritt einer clip-Szene wird ein Titel mit dem Schlagwort, nicht ein leerer."""
    plan = zeitplan({"schritte": [S("bildszene", 0, unterzeile="Und drunter"), S("zahl", 1)]}, SAETZE_1_2_3, 6.0)
    teil = _schritt(komposition(szene(bildart="clip"), plan, {}, "ton.wav", 6.0), 1)
    assert re.match(r'class="clip schritt v0 t-titel" ', teil)
    assert ">Ein Schlagwort</h1>" in teil and ">Und drunter</p>" in teil
    assert video_slides._als_titel({"schlagwort": "Kurz"}) == {"zeile": "Kurz", "unterzeile": ""}

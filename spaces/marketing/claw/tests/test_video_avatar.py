"""Vorlage avatar (22.12.2026): die Figur steht gross in der Bildmitte und spricht, mit freiwilligem Schlagwort und
freiwilliger Unterzeile; der Schritt liegt wie die Bildszene ueber dem Rahmen des Erklaervideos. Ohne Figur erscheint
er als Titel mit dem Schlagwort, ohne Schlagwort bleibt er leer bis auf den Grund."""
import re

import pytest

from spaces.marketing.claw import video_mund, video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import FELDER, VORLAGEN, ZEILE_MAX, bild_pruefen, komposition, zeitplan

ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}
OHNE_FIGUR = {**ERKLAER, "figur": "gibt_es_nicht"}
FIGUR = ('<div class="figur mitte"><div class="wippe"><img class="m0" src="figur_zu.png" alt="">'
         '<img class="m1" src="figur_halb.png" alt=""><img class="m2" src="figur_offen.png" alt=""></div></div>')


def _bild(ohne: tuple[str, ...] = (), **felder):
    schritt = S("avatar", 1, **felder)
    for name in ohne:
        schritt.pop(name, None)
    return {"schritte": [S("titel", 0), schritt, S("zahl", 2)]}


def _html(marke=None, erklaer=None, ohne: tuple[str, ...] = (), mund_css: str = "", **felder):
    extra = {k: felder.pop(k) for k in ("format", "nr", "variante", "bildart") if k in felder}   # gehoeren zur Szene
    plan = zeitplan(_bild(ohne, **felder), SAETZE_1_2_3, 6.0)
    return komposition(szene(**extra), plan, marke or {}, "ton.wav", 6.0, erklaer=erklaer, mund_css=mund_css)


def _schritt(html: str, nr: int = 2) -> str:
    """HTML des Schritts `nr` (bis zum naechsten Schritt)."""
    return html.split(f'<div id="schritt{nr}" ', 1)[1].split(f'<div id="schritt{nr + 1}" ', 1)[0]


def _ohne_stil(html: str) -> str:
    return re.sub(r"<style>.*?</style>", "", html, flags=re.S)


def _klassen(html: str) -> list[list[str]]:
    return [k.split() for k in re.findall(r'class="([^"]*)"', _ohne_stil(html))]


def _css_regeln(css: str) -> list[tuple[list[str], str]]:
    """(Selektoren, Rumpf) je Regel, ohne Kommentare."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [([s.strip() for s in kopf.split(",")], rumpf) for kopf, rumpf in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def _regeln(css: str, selektor: str) -> str:
    """Ruempfe aller Regeln, deren Selektorliste genau `selektor` nennt."""
    teile = [rumpf for selektoren, rumpf in _css_regeln(css) if selektor in selektoren]
    assert teile, f"keine Regel fuer {selektor}"
    return " ".join(teile)


def _s(html: str) -> float:
    return float(re.search(r'class="kopf schlagwort rein" style="--d:.2s; --s:([0-9.]+)"', _schritt(html)).group(1))


# --- Pruefung -------------------------------------------------------------------------------

def test_vorlage_und_felder():
    assert "avatar" in VORLAGEN
    assert FELDER["avatar"] == ("schlagwort", "unterzeile")
    assert "avatar" in video_slides.VOLLBILD_VORLAGEN and "avatar" in video_slides.HOCH_VORLAGEN


@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_gueltig_ohne_mit_schlagwort_mit_beiden(format):
    assert bild_pruefen(_bild(("schlagwort",)), 3, format=format) == []                   # ganz ohne Felder
    assert bild_pruefen(_bild(), 3, format=format) == []                                   # nur das Schlagwort
    assert bild_pruefen(_bild(schlagwort="x" * 28, unterzeile="y" * ZEILE_MAX), 3, format=format) == []
    assert bild_pruefen(_bild(schlagwort="", unterzeile=""), 3, format=format) == []      # leer = nicht da


def test_grenzen():
    assert "Schritt 2, avatar: schlagwort ist zu lang (29 statt hoechstens 28 Zeichen)" in bild_pruefen(
        _bild(schlagwort="x" * 29), 3)
    assert any("avatar: unterzeile ist zu lang" in f for f in bild_pruefen(_bild(unterzeile="y" * (ZEILE_MAX + 1)), 3))
    assert "Schritt 2, avatar: schlagwort fehlt" in bild_pruefen(_bild(schlagwort="  "), 3)   # nur Leerraum
    assert "Schritt 2, avatar: bilder gibt es auf dieser Folie nicht" in bild_pruefen(_bild(bilder=["a.png"]), 3)
    assert "Schritt 2, avatar: mehr gibt es im Hochformat nicht" in bild_pruefen(
        _bild(mehr="Ein anderes Video"), 3, format="hoch")


# --- HTML mit Figur -------------------------------------------------------------------------

@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_grosse_figur_im_schritt(format):
    html = _html(erklaer=ERKLAER, format=format, schlagwort="Klein <b>fett</b>", unterzeile="Und <i>drunter</i>")
    teil = _schritt(html)
    assert re.match(r'class="clip schritt v0 t-avatar vollschritt" ', teil)
    assert teil.count('class="figur') == 1 and FIGUR in teil
    assert "Klein &lt;b&gt;fett&lt;/b&gt;" in teil and "<b>fett" not in teil
    assert "Und &lt;i&gt;drunter&lt;/i&gt;" in teil and "<i>drunter" not in teil
    assert sum("figur" in k for k in _klassen(html)) == 2               # Rahmenfigur und die im Schritt
    assert 'class="avatar mit-figur"' in teil


def test_figur_ohne_schlagwort():
    teil = _schritt(_html(erklaer=ERKLAER, ohne=("schlagwort",)))
    assert FIGUR in teil and "<h2" not in teil and "<p" not in teil


def test_mund_trifft_auch_die_figur_im_schritt():
    """Die Regeln aus video_mund.keyframes (.figur .m0 ...) gelten fuer jede Figur; die im Schritt hat dieselben
    drei Bilder, also bewegt sich ihr Mund im Takt der Stimme."""
    mund = video_mund.keyframes([(0.0, 0), (0.5, 2), (1.0, 1)], 6.0)
    html = _html(erklaer=ERKLAER, mund_css=mund)
    assert mund in html
    for bild in ("m0", "m1", "m2"):
        assert f".figur .{bild} {{ animation: mund" in mund
        assert f'<img class="{bild}"' in _schritt(html).split('class="figur mitte"', 1)[1]


def test_kein_stil_ueberschreibt_den_mund_der_figur_im_schritt():
    for datei in ("stil.css", "erklaer.css", "vollbild.css", "hoch.css"):
        for selektoren, rumpf in _css_regeln(video_slides._baustein(datei)):
            for s in selektoren:
                if ".mitte" in s and re.search(r"(img|\.m[012])\s*$", s):
                    assert not re.search(r"(^|[;\s])(animation|opacity)\s*:", rumpf), (datei, s)


def test_figur_im_schritt_huepft_nicht_wippt_aber():
    """Die Huepf-Animation des Rahmens (@keyframes tux an .erklaer .figur, nach vollbild.css im Stil) gilt fuer
    die Figur im Schritt nicht: ihre Regel ist spezifischer. Das Wippen der inneren .wippe bleibt."""
    erklaer = video_slides._baustein("vollbild.css")
    treffer = [(s, rumpf) for selektoren, rumpf in _css_regeln(erklaer) for s in selektoren
               if s.endswith(".figur.mitte") and "animation: none" in rumpf]
    assert treffer
    selektor = treffer[0][0]
    assert selektor.count(".") > ".erklaer .figur".count(".")          # schlaegt figur_bewegung_css
    bewegung = video_slides.figur_bewegung_css([(1.0, 8.0)], 6.0)
    assert ".erklaer .figur {" in bewegung
    for datei in ("erklaer.css", "vollbild.css", "hoch.css"):
        for selektoren, rumpf in _css_regeln(video_slides._baustein(datei)):
            assert not any(".mitte" in s and ".wippe" in s for s in selektoren) or "animation" not in rumpf


def test_schritt_liegt_ueber_dem_rahmen():
    stil, erklaer = video_slides._baustein("vollbild.css"), video_slides._baustein("erklaer.css")
    voll = _regeln(stil, ".wurzel .schritt.vollschritt")
    rahmenfigur = _regeln(erklaer, ".erklaer .figur")
    z_voll = int(re.search(r"z-index:\s*(\d+)", voll).group(1))
    z_figur = int(re.search(r"z-index:\s*(\d+)", rahmenfigur).group(1))
    assert z_voll > z_figur and "background: var(--grund)" in voll
    assert "vollschritt" in _schritt(_html(erklaer=ERKLAER))


def test_figur_groessen():
    erklaer, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    quer = _regeln(erklaer, ".erklaer .t-avatar .figur.mitte")
    assert "width: 620px" in quer and "height: 620px" in quer
    hochkant = _regeln(hoch, ".hoch .t-avatar .figur.mitte")
    assert "width: var(--figur, 760px)" in hochkant and "height: var(--figur, 760px)" in hochkant
    assert "order: -1" in _regeln(hoch, ".hoch .t-avatar .mit-figur .avatartext")      # Schlagwort ueber der Figur


# --- HTML ohne Figur ------------------------------------------------------------------------

@pytest.mark.parametrize("erklaer", [None, OHNE_FIGUR])
@pytest.mark.parametrize("format", ["quer", "hoch"])
def test_ohne_figur_als_titel(erklaer, format):
    teil = _schritt(_html(erklaer=erklaer, format=format, schlagwort="Ein <b>Schlagwort</b>"))
    assert re.match(r'class="clip schritt v0 t-avatar vollschritt" ', teil)
    assert 'class="figur' not in teil and "<img" not in teil
    assert 'class="kopf schlagwort rein"' in teil and "Ein &lt;b&gt;Schlagwort&lt;/b&gt;" in teil
    assert 'class="avatar ohne-figur"' in teil


@pytest.mark.parametrize("erklaer", [None, OHNE_FIGUR])
def test_ohne_figur_ohne_schlagwort_leer(erklaer):
    for ohne, felder in ((("schlagwort",), {}), (("schlagwort",), {"unterzeile": "Nur darunter"})):
        teil = _schritt(_html(erklaer=erklaer, ohne=ohne, **felder))
        assert 'class="figur' not in teil and "<img" not in teil and "<h2" not in teil and "<p" not in teil
        assert "Nur darunter" not in teil
        assert re.search(r'<div class="avatar ohne-figur">\s*</div>', teil)


# --- Schlagwort: derselbe Look wie die Bildszene, Text- statt Weiss ----------------------------

def test_stil_schlagwort_wie_bildszene_in_textfarbe():
    stil, hoch = video_slides._baustein("vollbild.css"), video_slides._baustein("hoch.css")
    regel = _regeln(stil, ".t-avatar .schlagwort")
    assert "font-size: calc(120px * var(--s, 1))" in regel and "font-weight: var(--gewicht-anzeige)" in regel
    assert "text-transform: uppercase" in regel and "color: var(--text)" in regel
    assert "text-shadow" not in regel and "#FFFFFF" not in regel.upper()
    # Groesse, Strich und Unterzeile teilen sich die Regeln mit der Bildszene (eine Stelle je Wert)
    for a, b in ((".t-avatar .schlagwort", ".t-bildszene .schlagwort"),
                 (".t-avatar .avatartext::before", ".t-bildszene .schleier::before"),
                 (".t-avatar .unterzeile", ".t-bildszene .unterzeile")):
        assert any(a in sel and b in sel for sel, _ in _css_regeln(stil)), a
    for a, b in ((".hoch .t-avatar .schlagwort", ".hoch .t-bildszene .schlagwort"),
                 (".hoch .t-avatar .avatartext::before", ".hoch .t-bildszene .schleier::before"),
                 (".hoch .t-avatar .unterzeile", ".hoch .t-bildszene .unterzeile")):
        assert any(a in sel and b in sel for sel, _ in _css_regeln(hoch)), a
    assert "color: var(--text)" in _regeln(stil, ".t-avatar .unterzeile")
    assert "gradient" not in stil and "gradient" not in hoch


def test_schlagwort_skala_je_platz():
    """Dieselbe Rechnung wie bei der Bildschirm-Szene, je nach Platz: quer neben der Figur schmaler als ohne."""
    text = "Schnell und einfach zum Ziel"
    assert _s(_html(erklaer=ERKLAER, schlagwort=text)) == video_slides._s_schlagwort(text, "neben_figur")
    assert _s(_html(schlagwort=text)) == video_slides._s_schlagwort(text, "quer")
    for erklaer in (None, ERKLAER):
        assert _s(_html(erklaer=erklaer, format="hoch", schlagwort=text)) == video_slides._s_schlagwort(text, "hoch")
    assert _s(_html(erklaer=ERKLAER, schlagwort=text)) < _s(_html(schlagwort=text))
    assert _s(_html(erklaer=ERKLAER, schlagwort="Mehr Zeit")) == 1.0
    breite, px = video_slides._SCHLAGWORT_PLATZ["neben_figur"]
    assert px == video_slides._SCHLAGWORT_PLATZ["quer"][1]                   # dieselbe Grundgroesse
    assert f"width: {breite}px" in _regeln(video_slides._baustein("vollbild.css"),
                                           ".erklaer .t-avatar .mit-figur .avatartext")
    s = _s(_html(erklaer=ERKLAER, schlagwort="x" * 28))
    assert 28 * video_slides.SCHLAGWORT_EM * px * s <= breite


# --- Sonst wie die Bildszene ----------------------------------------------------------------

@pytest.mark.parametrize("erklaer", [None, ERKLAER])
def test_ecklogo_nur_mit_logo(tmp_path, erklaer):
    (tmp_path / "marke.png").write_bytes(b"\x89PNG")
    marke = {"logo": str(tmp_path / "marke.png")}
    assert '<img class="ecklogo" src="logo.png" alt="">' in _schritt(_html(marke=marke, erklaer=erklaer))
    assert 'class="ecklogo"' not in _html(erklaer=erklaer)


@pytest.mark.parametrize("nr", [2, 3])
def test_ohne_deko_in_jedem_layout(nr):
    html = _html(erklaer=ERKLAER, nr=nr)
    assert 'class="deko"' in _schritt(html, 1)
    assert "deko" not in _schritt(html) and 'class="nummer"' not in _schritt(html)


def test_clip_szene_beginnt_mit_titel_aus_dem_schlagwort():
    plan = zeitplan({"schritte": [S("avatar", 0), S("zahl", 1)]}, SAETZE_1_2_3, 6.0)
    teil = _schritt(komposition(szene(bildart="clip"), plan, {}, "ton.wav", 6.0, erklaer=ERKLAER), 1)
    assert re.match(r'class="clip schritt v0 t-titel" ', teil) and ">Ein Schlagwort</h1>" in teil


def test_figur_momente_ohne_sonderfall():
    plan = zeitplan(_bild(), SAETZE_1_2_3, 6.0)
    assert (round(plan[1].start_s + 0.3, 3), video_slides.NEIGUNG_FOLIE) in video_slides.figur_momente(plan)



# --- Hoehe der Spalte hochkant (Review 22.12.): Figur, Luecke, Strich, Schlagwort und Unterzeile ------------------

SPALTE_OBEN, SPALTE_UNTEN = 232, 1516           # hoch.css: mit dem Zoom 1,04 um y 960 genau y 200-1540
LANGE_UNTERZEILEN = (
    "Eine Unterzeile mit genau sechzig Zeichen fuer die Messung.x",                  # drei geschaetzte Zeilen
    "a " + "b" * 21 + " c " + "d" * 21 + " e " + "f" * 10,         # fuenf, mehr gehen in 60 Zeichen nicht
)


def _hoch(**felder) -> tuple[str, int]:
    """(Schritt-HTML, Figur in px) einer Avatar-Szene hochkant mit Figur."""
    teil = _schritt(_html(erklaer=ERKLAER, format="hoch", **felder))
    return teil, int(re.search(r'<div class="avatar mit-figur" style="--figur:(\d+)px"', teil).group(1))


def _spalte(teil: str, figur: int, schlagwort: str, unterzeile: str) -> float:
    """Geschaetzte Hoehe der Spalte, mit der Zeilenrechnung des Codes (_zeilen) und den Groessen aus hoch.css:
    Strich 14 + 32, Schlagwort 132 px * --s mit Zeilenhoehe 1,04, Unterzeile 52 px mit 1,3 und 20 px Abstand,
    Luecke 48 zwischen Text und Figur. Eine gekappte Unterzeile zaehlt mit ihrer Kappe."""
    breite, px = video_slides._SCHLAGWORT_PLATZ["hoch"]
    s = float(re.search(r'--s:([0-9.]+)', teil).group(1))
    zeilen_sw = video_slides._zeilen(schlagwort, breite * video_slides._ZEICHEN_EM / video_slides.SCHLAGWORT_EM, px * s)
    zeilen_uz = video_slides._zeilen(unterzeile, breite * video_slides._ZEICHEN_EM / video_slides.SCHLAGWORT_EM, 52)
    kappe = re.search(r'class="unterzeile gekappt rein" style="--d:.45s; --zeilen:(\d+)"', teil)
    if kappe:
        zeilen_uz = min(zeilen_uz, int(kappe.group(1)))
    return figur + 48 + 14 + 32 + zeilen_sw * px * s * 1.04 + 20 + zeilen_uz * 52 * 1.3


def test_spalte_hochkant_passt_in_die_sichere_zone():
    """Schlagworte bis SCHLAGWORT_MAX in zwei Zeilen (auch die, die schon bei voller Groesse zwei Zeilen brauchen)
    mit einer Unterzeile aus ZEILE_MAX Zeichen: die Spalte bleibt im Platz y 232-1516, die Figur schrumpft dafuer,
    aber nie unter AVATAR_FIGUR_MIN."""
    assert (video_slides.AVATAR_FIGUR_MIN, video_slides.AVATAR_FIGUR_MAX) == (520, 760)
    assert video_slides.AVATAR_HOCH_SPALTE == SPALTE_UNTEN - SPALTE_OBEN
    for unterzeile in LANGE_UNTERZEILEN:
        assert len(unterzeile) == ZEILE_MAX
        for schlagwort in ("Mehr Zeit", "Schnell und einfach zum Ziel", "Wir bauen Ihnen den Prototyp", "x" * 28,
                           "Ab ins Netz mit einem Klick"):
            teil, figur = _hoch(schlagwort=schlagwort, unterzeile=unterzeile)
            assert 520 <= figur <= 760, (schlagwort, unterzeile)
            hoehe = _spalte(teil, figur, schlagwort, unterzeile)
            assert hoehe <= SPALTE_UNTEN - SPALTE_OBEN, (schlagwort, unterzeile, hoehe)


def test_schlimmster_fall_schrumpft_die_figur():
    """Ein kurzes Schlagwort, das schon bei voller Groesse zwei Zeilen braucht (geschaetzt), dazu eine lange
    Unterzeile: die Figur schrumpft, bleibt aber ueber AVATAR_FIGUR_MIN, ohne dass die Unterzeile gekappt wird."""
    teil, figur = _hoch(schlagwort="Mehr Zeit", unterzeile=LANGE_UNTERZEILEN[0])
    assert figur < 760 and "gekappt" not in teil
    teil, figur = _hoch(schlagwort="Mehr Zeit", unterzeile=LANGE_UNTERZEILEN[1])
    assert 520 < figur < 760 and "gekappt" not in teil


def test_kurzes_schlagwort_volle_figur():
    assert _hoch(schlagwort="Mehr Zeit")[1] == 760
    assert _hoch(ohne=("schlagwort",))[1] == 760


def test_unterzeile_wird_nur_gekappt_wenn_es_sonst_nicht_passt():
    """Mit gueltigen Feldern passt es immer bei einer Figur ab 520 px. komposition prueft die Felder aber nicht:
    eine zu lange Unterzeile wird auf die Zeilen gekappt, die bei 520 px noch Platz haben."""
    zu_lang = " ".join(["Unterzeile"] * 20)
    teil, figur = _hoch(schlagwort="Mehr Zeit", unterzeile=zu_lang)
    assert 'class="unterzeile gekappt rein" style="--d:.45s; --zeilen:5"' in teil and 520 <= figur < 760
    assert _spalte(teil, figur, "Mehr Zeit", zu_lang) <= SPALTE_UNTEN - SPALTE_OBEN
    for unterzeile in LANGE_UNTERZEILEN:
        assert "gekappt" not in _hoch(schlagwort="Mehr Zeit", unterzeile=unterzeile)[0]
    regel = _regeln(video_slides._baustein("hoch.css"), ".hoch .t-avatar .unterzeile.gekappt")
    assert "-webkit-line-clamp: var(--zeilen)" in regel and "overflow: hidden" in regel


def test_hoehe_nur_hochkant_mit_figur():
    assert "--figur" not in _schritt(_html(erklaer=ERKLAER, schlagwort="Mehr Zeit"))            # quer
    assert "--figur" not in _schritt(_html(format="hoch", schlagwort="Mehr Zeit"))              # ohne Figur
    assert "gekappt" not in _schritt(_html(format="hoch", unterzeile=LANGE_UNTERZEILEN[1]))

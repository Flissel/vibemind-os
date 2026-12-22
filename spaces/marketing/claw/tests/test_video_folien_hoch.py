"""Folien hochkant (Feinschliff 22.12.2026, Wunsch des Betreibers: groesser und mittig): ohne Rahmen steht der Block
senkrecht mittig in der sicheren Zone und nutzt ihre Hoehe; im Erklaervideo nutzt er den Platz zwischen
Stufenanzeige und Figur (kleine oder grosse Figur). Titel, Zahl und Zitat bekommen hochkant wie die Stichpunkte eine
Dichte --k, damit auch der laengste erlaubte Text mit dem Zoom 1,04 im Platz bleibt. Die Rechnung in video_slides
und die Masse in hoch.css sind dieselben; das Querformat bleibt unberuehrt."""
import re

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_slides import DICHTE_MIN, PUNKT_MAX, ZEILE_MAX, bild_pruefen, komposition, zeitplan

ERKLAER = {"firma": "Eine Firma", "titel": "Ein Thema", "stufe": "Der erste Schritt", "stufe_nr": 2, "stufen": 4,
           "figur": "tux", "figur_name": "Figur"}
RAHMEN = {"hoch": None, "hoch_erklaer": ERKLAER, "hoch_gross": {**ERKLAER, "figur_gross": True}}
ZOOM = 1.04
ZONE_X0, ZONE_Y0, ZONE_X1, ZONE_Y1 = 70, 200, 940, 1540         # sichere Zone hochkant (1080x1920)
ABSTAND = 6                  # Luft zwischen Block (mit Zoom) und Stufenanzeige oder huepfender Figur
STRECKUNG = 0.08 * 0.9       # beim Sprung scale(.94, 1.08) um den Ursprung bei 90 % (video_slides._pose)


def _text(laenge: int, wort: str = "Wortlaut") -> str:
    """Satz aus gewoehnlichen Woertern, genau `laenge` Zeichen lang."""
    s = ""
    while len(s) < laenge:
        s += (" " if s else "") + wort
    return s[:laenge].rstrip() + "x" * (laenge - len(s[:laenge].rstrip()))


Z60, P80 = _text(ZEILE_MAX), _text(PUNKT_MAX)
LAENGSTE = {
    "titel": {"zeile": Z60, "unterzeile": Z60},
    "zahl": {"zahl": "12.345.678 €", "einheit": Z60, "erklaerung": P80},
    "zitat": {"zitat": P80, "von": Z60},
    "stichpunkte": {"ueberschrift": Z60, "punkte": [P80] * 5},
}
# neben der grossen Figur hochkant verlangt die Pruefung kuerzere Stichpunkte (Nachbesserung 22.12.2026)
# (hoechstens 3 Punkte zu je 30 Zeichen, video_slides.HOCH_GROSS_PUNKTE_MAX und HOCH_GROSS_PUNKT_MAX)
LAENGSTE_GROSS = {"stichpunkte": {"ueberschrift": Z60, "punkte": [_text(30)] * 3}}
# lange deutsche Woerter (18 und 22 Zeichen): sie duerfen nicht mitten im Wort brechen
BREIT = {
    "titel": {"zeile": "Geschäftsprozessoptimierung einfach", "unterzeile": "Darunter"},
    "zitat": {"zitat": "Unsere Geschäftsführungsebene ist begeistert", "von": "Jemand"},
}


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", video_slides._baustein("hoch.css"), flags=re.S)


def _regel(selektor: str) -> str:
    """Rumpf der Regeln, deren Selektorliste genau `selektor` nennt (zusammengefasst)."""
    teile = [rumpf for kopf, rumpf in re.findall(r"([^{}]+)\{([^{}]*)\}", _css())
             if selektor in [s.strip() for s in kopf.split(",")]]
    assert teile, f"keine Regel fuer {selektor}"
    return " ".join(teile)


def _px(selektor: str, eigenschaft: str) -> float:
    treffer = re.findall(rf"(?:^|[;\s{{]){eigenschaft}:\s*(-?\d+)px", _regel(selektor))
    assert treffer, f"{selektor}: {eigenschaft} fehlt"
    return float(treffer[-1])


def _platz(modus: str) -> tuple[float, float]:
    """(oben, unten) des Schritts im Bild, aus hoch.css."""
    oben, unten = _px(".hoch .schritt", "top"), 1920 - _px(".hoch .schritt", "bottom")
    if modus != "hoch":
        oben, unten = _px(".hoch.erklaer .schritt", "top"), 1920 - _px(".hoch.erklaer .schritt", "bottom")
    if modus == "hoch_gross":
        unten = 1920 - _px(".hoch.erklaer.figur-gross .schritt", "bottom")
    return oben, unten


def _figur_oben(gross: bool) -> float:
    sel = ".hoch .figur.gross" if gross else ".hoch .figur"
    return 1920 - _px(sel, "bottom") - _px(sel, "height")


def _schritt_html(html: str, nr: int = 1) -> str:
    return html.split(f'id="schritt{nr}"', 1)[1].split('id="schritt', 1)[0]


def _k(html: str, nr: int = 1) -> float | None:
    treffer = re.search(r'<div class="inhalt" style="--k:([0-9.]+)"', _schritt_html(html, nr))
    return float(treffer.group(1)) if treffer else None


def _html(vorlage: str, felder: dict, modus: str = "hoch") -> str:
    plan = zeitplan({"schritte": [S(vorlage, 0, **felder), S("titel", 1)]}, SAETZE_1_2_3, 6.0)
    return komposition(szene(format="hoch"), plan, {}, "ton.wav", 6.0, erklaer=RAHMEN[modus])


# --- Platz: mittig in der sicheren Zone, im Rahmen zwischen Stufenanzeige und Figur ----------------------------

def test_ohne_rahmen_ist_der_platz_die_sichere_zone():
    assert _platz("hoch") == (ZONE_Y0, ZONE_Y1)
    # der Zoom waechst um die Mitte der Zone, waagrecht und senkrecht
    assert "transform-origin: 505px 50%" in _regel(".hoch .bewegung.zoom")
    assert (ZONE_X0 + ZONE_X1) / 2 == 505


@pytest.mark.parametrize("modus", list(RAHMEN))
def test_hoechster_block_bleibt_mit_zoom_im_platz(modus):
    """Ein Block der Hoehe _HOEHE[modus] steht mittig im Schritt; mit dem Zoom 1,04 um die Mitte bleibt er ohne Rahmen
    in der sicheren Zone und im Rahmen unter der Stufenanzeige (auch zweizeilig) und ueber der Figur, auch wenn sie
    huepft und sich dabei streckt."""
    oben, unten = _platz(modus)
    mitte, h = (oben + unten) / 2, video_slides._HOEHE[modus][0]
    assert video_slides._HOEHE[modus] == (h, h, h)           # hochkant immer Layout 0
    von, bis = mitte - ZOOM * h / 2, mitte + ZOOM * h / 2
    if modus == "hoch":
        assert ZONE_Y0 + 40 <= von and bis <= ZONE_Y1 - 40, (von, bis)      # mit Luft zum Rand der Zone
    else:
        assert von >= _px(".hoch .stufen", "top") + _px(".hoch .stufen", "max-height") + ABSTAND, (von, modus)
        gross = modus == "hoch_gross"
        hoehe = _px(".hoch .figur.gross" if gross else ".hoch .figur", "height")
        figur = _figur_oben(gross) - video_slides.HUEPF_HOEHE_PX - STRECKUNG * hoehe    # hoechster Punkt im Sprung
        assert bis <= figur - ABSTAND, (bis, figur)


def test_der_platz_nutzt_die_hoehe():
    """Ohne Rahmen fast die ganze Zone, im Rahmen mit kleiner Figur mehr als mit grosser. Seit Kopfzeile, Schild
    und Stufenanzeige hochkant groesser sind (Nachbesserung 22.12.2026), rueckt der Inhalt im Rahmen etwas nach unten."""
    h = {m: video_slides._HOEHE[m][0] for m in RAHMEN}
    assert h["hoch"] >= 1100
    assert h["hoch"] > h["hoch_erklaer"] >= 680
    assert h["hoch_erklaer"] > h["hoch_gross"] >= 520
    for m in RAHMEN:
        assert video_slides._BREITE[m] == (802, 802, 802)


@pytest.mark.parametrize("modus", list(RAHMEN))
def test_komposition_waehlt_den_platz_nach_rahmen_und_figur(modus):
    lang = {"ueberschrift": Z60, "punkte": [P80] * 5}
    k = _k(_html("stichpunkte", lang, modus))
    assert k == video_slides._dichte("stichpunkte", S("stichpunkte", 0, **lang), 0, modus)


# --- Dichte hochkant auch fuer Titel, Zahl und Zitat ---------------------------------------------------------

@pytest.mark.parametrize("modus", list(RAHMEN))
@pytest.mark.parametrize("vorlage", list(LAENGSTE))
def test_laengster_erlaubter_text_passt(vorlage, modus):
    gross = modus == "hoch_gross"
    felder = LAENGSTE_GROSS.get(vorlage, LAENGSTE[vorlage]) if gross else LAENGSTE[vorlage]
    assert bild_pruefen({"schritte": [S(vorlage, 0, **felder), S("titel", 1)]}, 3, format="hoch",
                        figur_gross=gross) == []
    k = _k(_html(vorlage, felder, modus))
    assert k is not None and video_slides.DICHTE_MIN_HOCH <= k <= 1.0
    if not gross:                                              # nur neben der grossen Figur unter DICHTE_MIN
        assert k >= DICHTE_MIN
    f = {key: v for key, v in S(vorlage, 0, **felder).items() if key not in ("vorlage", "ab_satz")}
    assert video_slides._hoehe(vorlage, f, 0, modus, k) <= video_slides._HOEHE[modus][0]


@pytest.mark.parametrize("vorlage, felder", [
    ("titel", {"zeile": "Mehr Zeit", "unterzeile": "Für das, was zählt"}),
    ("titel", {"zeile": "So sparen Teams jede Woche Stunden", "unterzeile": "Drei Schritte, die sofort wirken"}),
    ("zahl", {"zahl": "40 %", "einheit": "weniger", "erklaerung": "Aufwand"}),
    ("zitat", {"zitat": "Seit der Umstellung finden wir jede Datei in Sekunden.", "von": "Leitung Vertrieb"}),
    ("stichpunkte", {"ueberschrift": "So läuft es ab", "punkte": ["Anfrage kommt per Mail oder Formular",
                                                                  "Die Werkbank sortiert sie vor",
                                                                  "Das Team antwortet mit einem Klick"]}),
])
def test_gewoehnlicher_text_bleibt_in_voller_groesse(vorlage, felder):
    """Ohne Rahmen wird gewoehnlicher Text nicht verkleinert, im Rahmen mit kleiner Figur kaum."""
    assert _k(_html(vorlage, felder, "hoch")) == 1.0
    assert _k(_html(vorlage, felder, "hoch_erklaer")) >= 0.94


def test_querformat_bekommt_keine_dichte_fuer_titel_zahl_zitat():
    for vorlage in ("titel", "zahl", "zitat"):
        plan = zeitplan({"schritte": [S(vorlage, 0, **LAENGSTE[vorlage]), S("titel", 1)]}, SAETZE_1_2_3, 6.0)
        for erklaer in (None, ERKLAER):
            assert _k(komposition(szene(), plan, {}, "ton.wav", 6.0, erklaer=erklaer)) is None, vorlage
        for modus in ("ohne", "erklaer", "gross"):
            assert video_slides._dichte(vorlage, LAENGSTE[vorlage], 0, modus) == 1.0


# --- Schriftgroessen: CSS und Rechnung sind dieselben --------------------------------------------------------

def test_schriftgroessen_in_css_und_rechnung_gleich():
    px = video_slides._HOCH_PX
    erwartet = {
        ".hoch .t-titel .kopf": f"calc({px['titel']}px * var(--s, 1) * var(--k, 1))",
        ".hoch .t-titel .unter": f"calc({px['unter']}px * var(--k, 1))",
        ".hoch .t-zahl .unter": f"calc({px['unter']}px * var(--k, 1))",
        ".hoch .t-zahl .zahl": f"calc({px['zahl']}px * var(--s, 1) * var(--k, 1))",
        ".hoch .t-zahl .einheit": f"calc({px['einheit']}px * var(--s, 1) * var(--k, 1))",
        ".hoch .t-zitat .zitat": f"calc({px['zitat']}px * var(--s, 1) * var(--k, 1))",
        ".hoch .t-zitat .von": f"calc({px['von']}px * var(--k, 1))",
        ".hoch .t-stichpunkte .kopf.mittel": f"calc({px['ueberschrift']}px * var(--s, 1) * var(--k, 1))",
    }
    for selektor, groesse in erwartet.items():
        assert f"font-size: {groesse}" in _regel(selektor), selektor
    # die Stichpunkte selbst behalten die Groesse aus stil.css (64 px * --k), mit der die Rechnung arbeitet
    assert px["punkt"] == 64 and "font-size: calc(64px * var(--k, 1))" in video_slides._baustein("stil.css")


def test_hierarchie_ein_element_dominiert():
    px = video_slides._HOCH_PX
    assert px["titel"] >= 2 * px["unter"]
    assert px["zahl"] >= 3 * px["einheit"] and px["einheit"] > px["unter"]
    assert px["zitat"] > px["von"]
    assert px["ueberschrift"] >= 1.4 * px["punkt"]
    assert min(px.values()) >= 44                       # am Telefon auf Armlaenge lesbar


@pytest.mark.parametrize("vorlage", list(BREIT))
def test_langes_wort_passt_in_die_zeile(vorlage):
    """Die Skala --s haelt das laengste Wort in der Spalte (breite Anzeigeschrift, Reserve), Titel in hoechstens
    TITEL_HOCH_ZEILEN Zeilen."""
    feld = {"titel": "zeile", "zitat": "zitat"}[vorlage]
    text = BREIT[vorlage][feld]
    teil = _schritt_html(_html(vorlage, BREIT[vorlage]))
    s = float(re.search(r'--s:([0-9.]+)', teil).group(1))
    k = _k(_html(vorlage, BREIT[vorlage]))
    px = video_slides._HOCH_PX[vorlage] * s * k
    wort = max(len(w) for w in text.split())
    assert wort * video_slides.HOCH_WORT_EM * px <= 802
    if vorlage == "titel":
        assert video_slides._zeilen_hoch(text, px) <= video_slides.TITEL_HOCH_ZEILEN


def test_kurzer_titel_steht_gross():
    teil = _schritt_html(_html("titel", {"zeile": "Mehr Zeit", "unterzeile": "Für das, was zählt"}))
    assert 'style="--s:1.00"' in teil and _k(_html("titel", {"zeile": "Mehr Zeit", "unterzeile": "x"})) == 1.0
    assert video_slides._HOCH_PX["titel"] >= 120


def test_regeln_bleiben_hochkant():
    """Jede Regel in hoch.css beginnt mit .hoch (auch die neuen); kein Verlauf."""
    selektoren = [s.strip() for block in re.findall(r"([^{}]+)\{[^{}]*\}", _css()) for s in block.split(",")]
    assert all(s.startswith(".hoch") for s in selektoren), selektoren
    assert "gradient" not in _css()


# --- Neben der grossen Figur: weniger Text, damit die Punkte lesbar bleiben (Nachbesserung 22.12.2026) ----------
# Befund: beim laengsten bisher erlaubten Text (Ueberschrift 60, fuenf Punkte zu 80 Zeichen) sank die Dichte neben
# der grossen Figur auf 0,48, die Punkte also auf rund 31 px. Jetzt verlangt die Pruefung hochkant mit grosser Figur
# hoechstens HOCH_GROSS_PUNKTE_MAX Punkte zu je HOCH_GROSS_PUNKT_MAX Zeichen, und die Punkte bleiben ab 44 px.
PUNKT_PX_MIN = 44
ALT_LANG = {"ueberschrift": Z60, "punkte": [P80] * 5}


def _plan(schritt: dict) -> dict:
    return {"schritte": [schritt, S("titel", 1)]}


def _woerter(laenge: int, muster: tuple[int, ...]) -> str:
    """Text mit Woertern der Laengen aus `muster` (reihum), hoechstens `laenge` Zeichen."""
    s, i = "", 0
    while True:
        w = "x" * muster[i % len(muster)]
        t = f"{s} {w}" if s else w
        if len(t) > laenge:
            return s
        s, i = t, i + 1


def test_befund_alter_laengster_text_neben_grosser_figur_zu_klein():
    k = video_slides._dichte("stichpunkte", ALT_LANG, 0, "hoch_gross")
    assert 64 * k < PUNKT_PX_MIN                         # so klein waren die Punkte bisher (rund 31 px)


def test_grosse_figur_hochkant_verlangt_weniger_und_kuerzere_punkte():
    fehler = bild_pruefen(_plan(S("stichpunkte", 0, **ALT_LANG)), 3, format="hoch", figur_gross=True)
    n, z = video_slides.HOCH_GROSS_PUNKTE_MAX, video_slides.HOCH_GROSS_PUNKT_MAX
    assert (n, z) == (3, 30)
    # der Satz sagt dem Textmodell, was zu kuerzen ist: Zahl der Punkte und Laenge je Punkt, mit dem Grund
    assert any("grossen Figur" in f and f"hoechstens {n} Punkte" in f for f in fehler), fehler
    assert any("grossen Figur" in f and f"80 statt hoechstens {z} Zeichen" in f for f in fehler), fehler
    assert all(f.startswith("Schritt 1, stichpunkte:") for f in fehler), fehler
    # ohne grosse Figur, quer (auch mit grosser Figur) und mit kurzem Text bleibt alles wie bisher
    assert bild_pruefen(_plan(S("stichpunkte", 0, **ALT_LANG)), 3, format="hoch") == []
    assert bild_pruefen(_plan(S("stichpunkte", 0, **ALT_LANG)), 3, figur_gross=True) == []
    assert bild_pruefen(_plan(S("stichpunkte", 0, **ALT_LANG)), 3, format="quer", figur_gross=True) == []
    assert bild_pruefen(_plan(S("stichpunkte", 0, **LAENGSTE_GROSS["stichpunkte"])), 3, format="hoch",
                        figur_gross=True) == []


@pytest.mark.parametrize("muster", [(8,), (2,), (3, 9), (5, 12), (14,), (2, 16), (4, 6, 11)])
@pytest.mark.parametrize("anzahl", [2, 3])
def test_erlaubter_text_neben_grosser_figur_bleibt_lesbar(muster, anzahl):
    """Jeder Text in den neuen Grenzen (verschiedene Wortlaengen) hat neben der grossen Figur eine Dichte von
    mindestens HOCH_GROSS_DICHTE_MIN: die Punkte stehen mit 64 px * --k nicht unter 44 px."""
    f = {"ueberschrift": _woerter(video_slides.ZEILE_MAX, muster),
         "punkte": [_woerter(video_slides.HOCH_GROSS_PUNKT_MAX, muster)] * anzahl}
    assert bild_pruefen(_plan(S("stichpunkte", 0, **f)), 3, format="hoch", figur_gross=True) == []
    k = _k(_html("stichpunkte", f, "hoch_gross"))
    assert k >= video_slides.HOCH_GROSS_DICHTE_MIN and 64 * k >= PUNKT_PX_MIN, (k, f)
    assert video_slides._hoehe("stichpunkte", f, 0, "hoch_gross", k) <= video_slides._HOEHE["hoch_gross"][0]


def test_dichte_unter_der_grenze_wird_abgelehnt(monkeypatch):
    """Rueckhalt: passt ein Text in den Grenzen trotzdem nur kleiner als HOCH_GROSS_DICHTE_MIN (enger Platz),
    lehnt die Pruefung ihn mit einem Satz ab, der sagt, was zu kuerzen ist."""
    monkeypatch.setitem(video_slides._HOEHE, "hoch_gross", (300, 300, 300))
    fehler = bild_pruefen(_plan(S("stichpunkte", 0, **LAENGSTE_GROSS["stichpunkte"])), 3, format="hoch",
                          figur_gross=True)
    assert len(fehler) == 1 and "grossen Figur" in fehler[0] and "kuerze" in fehler[0], fehler


# --- Rahmen hochkant: Kopfzeile, Schild und Stufenanzeige lesbar gross (Nachbesserung 22.12.2026) ---------------
# Befund: Firma 22 px, Schild 24 px, Stufenanzeige 20 px (aus erklaer.css). Hochkant jetzt mindestens 34 px; sie
# stehen untereinander in der sicheren Zone, ohne sich oder den Inhalt zu beruehren. Firma und Schild bleiben in einer
# Zeile (zu lang: "..."), die Stufenanzeige bricht um und ist auf zwei Zeilen begrenzt.
RAHMEN_PX_MIN = 34
RING = 4                     # Ring des Schilds in Grundfarbe (erklaer.css: box-shadow 0 0 0 4px)


def _padding_oben(selektor: str) -> float:
    treffer = re.findall(r"(?:^|[;\s{])padding:\s*(\d+)px", _regel(selektor))
    assert treffer, f"{selektor}: padding fehlt"
    return float(treffer[-1])


def _wert(selektor: str, eigenschaft: str) -> str:
    treffer = re.findall(rf"(?:^|[;\s{{]){eigenschaft}:\s*([^;]+?)\s*(?:;|$)", _regel(selektor))
    assert treffer, f"{selektor}: {eigenschaft} fehlt"
    return treffer[-1]


@pytest.mark.parametrize("selektor", [".hoch .firma", ".hoch .schild", ".hoch .stufen"])
def test_rahmen_schrift_hochkant_mindestens_34px(selektor):
    assert _px(selektor, "font-size") >= RAHMEN_PX_MIN


def test_rahmen_steht_untereinander_in_der_sicheren_zone():
    """Kopfzeile, Schild (mit Ring) und Stufenanzeige (hoechstens zwei Zeilen) folgen untereinander, jede ganz in
    x 70-940 und ab y 200; der Inhalt im Rahmen beginnt erst darunter."""
    kopf_oben = _px(".hoch .kopfzeile", "top")
    kopf_unten = kopf_oben + _px(".hoch .kopfzeile", "height")
    assert kopf_oben >= ZONE_Y0 and _px(".hoch .firma", "font-size") <= _px(".hoch .kopfzeile", "height")
    # das Logo bleibt in der Kopfzeile, auch mit der Plakette auf hellem Grund (Innenabstand im Mass enthalten)
    assert _px(".hoch.erklaer .kopfzeile .logo", "max-height") <= _px(".hoch .kopfzeile", "height")
    assert _wert(".hoch.erklaer .kopfzeile .logo", "box-sizing") == "border-box"
    schild_oben = _px(".hoch .schild", "top") - RING
    schild_unten = (_px(".hoch .schild", "top") + _px(".hoch .schild", "line-height")
                    + 2 * _padding_oben(".hoch .schild") + RING)
    stufen_oben = _px(".hoch .stufen", "top")
    stufen_unten = stufen_oben + _px(".hoch .stufen", "max-height")
    assert kopf_unten <= schild_oben, (kopf_unten, schild_oben)
    assert schild_unten <= stufen_oben, (schild_unten, stufen_oben)
    assert stufen_unten + ABSTAND <= _platz("hoch_erklaer")[0], (stufen_unten, _platz("hoch_erklaer"))
    # waagrecht: x 70-940 (Breiten mit Rand und Innenabstand, .wurzel * ist border-box)
    assert ".wurzel * { box-sizing: border-box; }" in video_slides._baustein("stil.css")
    for selektor in (".hoch .kopfzeile", ".hoch .stufen"):
        assert _px(selektor, "left") == ZONE_X0 and _px(selektor, "right") == 1080 - ZONE_X1
    assert _px(".hoch .schild", "left") == ZONE_X0
    assert _px(".hoch .schild", "left") + _px(".hoch .schild", "max-width") <= ZONE_X1


def test_rahmen_laeuft_nie_ueber():
    """Firma und Schild in einer Zeile, zu lang mit "..."; die Stufenanzeige darf umbrechen, hoechstens zwei Zeilen."""
    for selektor in (".hoch .firma", ".hoch .schild"):
        assert _wert(selektor, "white-space") == "nowrap"
        assert _wert(selektor, "overflow") == "hidden" and _wert(selektor, "text-overflow") == "ellipsis"
    assert _wert(".hoch .stufen span", "white-space") == "normal"
    assert _px(".hoch .stufen", "max-height") == 2 * _px(".hoch .stufen", "line-height")
    assert _wert(".hoch .stufen", "overflow") == "hidden"
    assert _px(".hoch .schild", "line-height") >= _px(".hoch .schild", "font-size")
    assert _px(".hoch .stufen", "line-height") >= _px(".hoch .stufen", "font-size")

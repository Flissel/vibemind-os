"""Komposition im Takt (Hochformat mit Wort-Zeiten): Spuren, Blenden, Fahrt und die Ebene der Untertitel."""
import re

from spaces.marketing.claw import video_slides as vsl
from spaces.marketing.claw import video_untertitel as vu
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort


def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])


S = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
     _satz(2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]
B = lambda *schritte: {"schritte": list(schritte)}
bs = lambda datei, **k: {"vorlage": "bildszene", "datei": datei, **k}

MARKE = {"akzent": "#22AA66"}


def _html(bild, saetze=S, dauer=4.0, **szene):
    plan = vsl.zeitplan(bild, saetze, dauer, takt=True)
    for i, p in enumerate(plan, 1):
        if p.vorlage == "bildszene": p.felder = {**p.felder, "bild_name": f"bild{i}.png"}
    return vsl.komposition({"format": "hoch", **szene}, plan, MARKE, "ton.wav", dauer, saetze=saetze)


BILD = B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1))


def test_ohne_saetze_ist_hochformat_byte_gleich_wie_bisher():
    alt = B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B"))
    plan = vsl.zeitplan(alt, S, 4.0)
    a = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0)
    assert "untertitel" not in a and "schleier" in a
    assert a == vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=None)


def test_quer_mit_saetzen_bleibt_ohne_takt():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"},
                          {"vorlage": "titel", "ab_satz": 1, "titel": "B"}), S, 4.0)
    assert vsl.komposition({}, plan, MARKE, "ton.wav", 4.0, saetze=S) == vsl.komposition({}, plan, MARKE, "ton.wav", 4.0)


def test_takt_spuren_blende_und_fahrt():
    h = _html(BILD)
    assert re.search(r'id="schritt2"[^>]*data-track-index="4"', h)
    assert re.search(r'id="schritt3"[^>]*data-track-index="1"', h)
    assert re.search(r'id="schritt2" class="[^"]*einblenden[^"]*"[^>]*--blende:0\.233s', h)
    assert 'class="bewegung fahrt"' in h and "--von:1.000" in h and "--bis:1.140" in h
    assert "zoom" not in h.split("<body>")[1]


def test_takt_kein_balken_und_keine_unterzeile():
    h = _html(B(bs("a/1.png", ab_satz=0, schlagwort="TEMPO", unterzeile="Zeile darunter"), bs("a/2.png", ab_satz=1)))
    koerper = h.split("<body>")[1]
    assert "schleier" not in koerper and "Zeile darunter" not in koerper and koerper.count("TEMPO") == 1
    assert 'class="ut-einblendung' in koerper and "auf-grund" not in koerper


def test_takt_untertitel_ebene_mit_gelbem_wort():
    h = _html(BILD)
    koerper = h.split("<body>")[1]
    assert koerper.count('class="ut-block') == 3 and ">NULL</span>" in koerper and ">SERVER</span>" in koerper
    assert "#FFE600" in h and koerper.index('class="ut-block') > koerper.index('id="schritt3"')
    # die Farbe des gesprochenen Worts ist fest und haengt nicht an der Marke
    css = vu.ebene(vu.bloecke(S, vsl.zeitplan(BILD, S, 4.0, takt=True)), [], 4.0)[1]
    assert "#FFE600" in css and "var(--akzent" not in css and "22AA66" not in css


def test_takt_block_keyframes_liegen_an_den_blockzeiten():
    plan = vsl.zeitplan(BILD, S, 4.0, takt=True)
    b = vu.bloecke(S, plan)
    _, css = vu.ebene(b, [], 4.0)
    assert f"{b[0].start_s / 4.0 * 100:.4f}%" in css and f"{b[0].ende_s / 4.0 * 100:.4f}%" in css


def test_takt_uebergang_blende_wird_uebergangen():
    assert 'class="blende' not in _html(BILD, uebergang="blende")


def test_takt_texte_sind_maskiert():
    boese = [_satz(0.30, ("<b>", 0.34, 0.80), ("&", 0.80, 1.30), ("x.", 1.30, 1.84))]
    h = _html(B(bs("a/1.png", ab_satz=0, schlagwort="<i>"), bs("a/2.png", ab_satz=0, ab_wort=2)), boese, 2.5)
    # Brief: `"&lt;I&gt;" in h.upper()` kann nie gelten (upper macht aus &lt; ein &LT;); gemeint ist: maskiert, gleich
    # in welcher Schreibung
    assert "<b>" not in h.split("<body>")[1] and "&lt;B&gt;" in h and "&LT;I&GT;" in h.upper()
    assert "<i>" not in h.split("<body>")[1]


def test_takt_css_nur_im_takt():
    assert "ut-block" in _html(BILD).split("<body>")[0]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B")), S, 4.0)
    assert "ut-block" not in vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0)


# --- ueber den Brief hinaus ------------------------------------------------------------------------------------------

def _stufen(css, name):
    """[(Prozent, {Eigenschaft: Wert})] der Keyframes `name` (eine Zeile je @keyframes, wie ebene sie schreibt)."""
    m = re.search(r"@keyframes " + re.escape(name) + r" \{((?:\s*[\d.]+% \{[^}]*\})*)\s*\}", css)
    assert m, name
    stufen = []
    for pct, dekl in re.findall(r"([\d.]+)% \{([^}]*)\}", m.group(1)):
        werte = dict(tuple(x.strip() for x in teil.split(":", 1)) for teil in dekl.split(";") if teil.strip())
        stufen.append((float(pct), werte))
    return stufen


def _wert_halten(stufen, pct, eigenschaft):
    """Wert bei `pct`, wenn jede Stufe bis zur naechsten haelt (step-end): der der letzten Stufe bis `pct`."""
    return [w for p, w in stufen if p <= pct][-1][eigenschaft]


def test_zwei_woerter_eines_blocks_sind_nie_zugleich_gelb_und_der_block_ist_danach_weg():
    dauer = 4.0
    b = vu.bloecke(S, vsl.zeitplan(BILD, S, dauer, takt=True))
    html_text, css = vu.ebene(b, [], dauer)
    for n, block in enumerate(b, 1):
        worte = [_stufen(css, f"ut-b{n}-w{k}") for k in range(1, len(block.worte) + 1)]
        for stufen in worte:     # Farbe springt: jede Stufe haelt bis zur naechsten
            assert all(w.get("animation-timing-function") == "step-end" for _, w in stufen[:-1])
        for erstes, zweites in zip(worte, worte[1:]):
            gelb_ende = next(p for p, w in erstes if p > 0 and w["color"] == "#FFFFFF"
                             and _wert_halten(erstes, p - 1e-9, "color") == vu.GELB)
            gelb_anfang = next(p for p, w in zweites if w["color"] == vu.GELB)
            assert gelb_ende == gelb_anfang
        for t in [i / 300 * dauer for i in range(301)]:      # nie zwei gelbe Woerter zugleich
            pct = t / dauer * 100
            assert sum(_wert_halten(s, pct, "color") == vu.GELB for s in worte) <= 1
        ende = round(block.ende_s / dauer * 100, 4)
        stufen = _stufen(css, f"ut-b{n}")
        assert [w["opacity"] for p, w in stufen if p >= ende] and all(
            w["opacity"] == "0" for p, w in stufen if p >= ende)
        assert stufen[-1][0] == 100.0
    assert html_text.count('class="ut-wort"') == sum(len(x.worte) for x in b)


def test_block_erscheint_mit_aufploppen_und_blendet_aus():
    b = vu.bloecke(S, vsl.zeitplan(BILD, S, 4.0, takt=True))
    stufen = dict(_stufen(vu.ebene(b, [], 4.0)[1], "ut-b1"))
    start, ende = (round(x / 4.0 * 100, 4) for x in (b[0].start_s, b[0].ende_s))
    voll = round((b[0].start_s + vu.AUFPLOPPEN_S) / 4.0 * 100, 4)
    aus = round((b[0].ende_s - vu.AUSBLENDEN_S) / 4.0 * 100, 4)
    assert stufen[0.0]["opacity"] == "0" and stufen[0.0]["animation-timing-function"] == "step-end"
    assert stufen[start] == {"opacity": "1", "transform": f"scale({vu.AUFPLOPPEN_SKALA:.2f})"}
    assert stufen[voll]["transform"] == "scale(1)" and stufen[aus]["opacity"] == "1" and stufen[ende]["opacity"] == "0"


def test_takt_spaetere_schritte_liegen_oben_und_die_ebene_ueber_allen():
    h = _html(BILD)
    z = [int(re.search(rf'id="schritt{i}"[^>]*z-index:(\d+)', h).group(1)) for i in (1, 2, 3)]
    ebene = int(re.search(r'class="untertitel" style="z-index:(\d+)"', h).group(1))
    assert z == sorted(z) and len(set(z)) == 3 and z[0] >= 7 and ebene > max(z)


def test_takt_clipszene_auf_spur_zwei_ohne_balken():
    bild = B(bs("a/1.png", ab_satz=0), {"vorlage": "clipszene", "ab_satz": 1, "datei": "c/1.mp4",
                                         "clip_name": "c2.mp4", "schlagwort": "LOS", "unterzeile": "Darunter"})
    koerper = _html(bild).split("<body>")[1]
    assert re.search(r'id="schritt2"[^>]*data-track-index="4"', koerper)
    assert re.search(r'<video class="vollclip"[^>]*data-track-index="5"', koerper)
    assert "schleier" not in koerper and "Darunter" not in koerper and koerper.count("LOS") == 1


def test_takt_folie_sieht_aus_wie_heute():
    bild = B({"vorlage": "titel", "ab_satz": 0, "zeile": "Hallo Welt"}, bs("a/2.png", ab_satz=1))
    plan = vsl.zeitplan(bild, S, 4.0, takt=True)
    h = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=S)
    assert vsl._inhalt(plan[0], 0, "hoch", False) in h
    assert re.search(r'id="schritt1" class="clip schritt v0 t-titel" data-start="0.000"', h)


def test_ohne_wort_zeiten_kein_takt():
    ohne = [Satz("A b.", 0.3, 1.5), Satz("C d.", 2.2, 1.1)]
    bild = B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B"))
    plan = vsl.zeitplan(bild, ohne, 4.0)
    alt = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0)
    assert vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=ohne) == alt
    assert vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=[]) == alt
    halb = [S[0], Satz("C d.", 2.2, 1.1)]
    assert vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=halb) == alt


def test_ebene_kennt_lage_der_figur_und_einblendung_auf_grund():
    w = [Wort("Hallo", 0.5, 0.9)]
    html_text, _ = vu.ebene([vu.Block(0, w, 0.5, 1.0, ["HALLO"], 120, "figur")],
                            [vu.Einblendung(0, "Wort", 0.4, 1.0, True)], 2.0)
    assert 'class="ut-block lage-figur"' in html_text and 'class="ut-einblendung auf-grund"' in html_text
    mitte, _ = vu.ebene([vu.Block(0, w, 0.5, 1.0, ["HALLO"], 120, "mitte")], [], 2.0)
    assert 'class="ut-block"' in mitte and "lage-figur" not in mitte


def test_einblendung_hat_skala_des_schlagworts_und_zwei_zeilen_im_block():
    w = [Wort("Verfuegbarkeit", 0.5, 0.9), Wort("zaehlt.", 0.9, 1.4)]
    html_text, _ = vu.ebene([vu.Block(0, w, 0.5, 1.5, ["VERFUEGBARKEIT", "ZAEHLT."], 117, "mitte")],
                            [vu.Einblendung(0, "Ein langes Schlagwort hier", 0.4, 1.0, False)], 2.0)
    assert f"--s:{vsl._s_schlagwort('Ein langes Schlagwort hier', 'hoch'):.2f}" in html_text
    assert ">VERFUEGBARKEIT</span><br><span" in html_text and "font-size:117px" in html_text


def test_takt_css_steht_mittig_um_die_konstanten():
    css = (vsl._ORDNER / "takt.css").read_text(encoding="utf-8")

    def regel(sel):
        m = re.search(r"(?m)^" + re.escape(sel) + r" \{([^}]*)\}", css)
        assert m, sel
        return {k.strip(): int(v.strip().removesuffix("px")) for k, v in
                (t.split(":", 1) for t in m.group(1).split(";") if t.strip())
                if k.strip() in ("left", "width", "top", "height")}

    block, figur, einbl = regel(".ut-block"), regel(".ut-block.lage-figur"), regel(".ut-einblendung")
    assert block["left"] + block["width"] / 2 == vu.MITTE_X and block["top"] + block["height"] / 2 == vu.MITTE_Y
    assert figur["top"] + block["height"] / 2 == vu.MITTE_Y_FIGUR
    assert einbl["left"] + einbl["width"] / 2 == vu.MITTE_X and einbl["top"] == 232
    assert einbl["width"] == vsl._SCHLAGWORT_PLATZ["hoch"][0]

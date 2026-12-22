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
    alt = vsl.komposition({}, plan, MARKE, "ton.wav", 4.0)
    assert vsl.komposition({}, plan, MARKE, "ton.wav", 4.0, saetze=S) == alt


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
    bild = B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B"))
    plan = vsl.zeitplan(bild, S, 4.0)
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
    css = vu.ebene(b, [], 4.0)[1]
    stufen = dict(_stufen(css, "ut-b1"))
    start = round(b[0].start_s / 4.0 * 100, 4)
    voll = round((b[0].start_s + vu.AUFPLOPPEN_S) / 4.0 * 100, 4)
    assert stufen[0.0]["opacity"] == "0" and stufen[0.0]["animation-timing-function"] == "step-end"
    assert stufen[start] == {"opacity": "1", "transform": f"scale({vu.AUFPLOPPEN_SKALA:.2f})"}
    assert stufen[voll]["transform"] == "scale(1)"
    # Schlusswelle A2: ausgeblendet wird nur der letzte Block des Satzes (b[1]), b[0] wechselt hart
    letzter = dict(_stufen(css, "ut-b2"))
    aus = round((b[1].ende_s - vu.AUSBLENDEN_S) / 4.0 * 100, 4)
    ende = round(b[1].ende_s / 4.0 * 100, 4)
    assert letzter[aus]["opacity"] == "1" and letzter[ende]["opacity"] == "0"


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


def _deckkraft_bei(stufen, pct):
    """Deckkraft bei `pct`: eine Stufe mit step-end haelt ihren Wert bis zur naechsten, sonst linear dazwischen."""
    vorher = [x for x in stufen if x[0] <= pct][-1]
    nachher = [x for x in stufen if x[0] >= pct][0]
    a, z = float(vorher[1]["opacity"]), float(nachher[1]["opacity"])
    if nachher[0] == vorher[0] or vorher[1].get("animation-timing-function") == "step-end":
        return a
    return a + (z - a) * (pct - vorher[0]) / (nachher[0] - vorher[0])


def test_nur_der_letzte_block_eines_satzes_blendet_aus():
    """Schlusswelle A2: Bloecke vor dem letzten eines Satzes stehen voll bis zum naechsten und wechseln hart; nur der
    letzte blendet AUSBLENDEN_S aus. Einblendungen blenden weiter aus."""
    dauer = 4.0
    b = vu.bloecke(S, vsl.zeitplan(BILD, S, dauer, takt=True))
    assert [x.satz for x in b] == [0, 0, 1] and [x.letzter for x in b] == [False, True, True]
    css = vu.ebene(b, [vu.Einblendung(0, "NULL", 0.34, 1.18, False)], dauer)[1]
    erster = _stufen(css, "ut-b1")
    start, ende = b[0].start_s / dauer * 100, b[0].ende_s / dauer * 100
    for i in range(1, 200):
        pct = start + (ende - start) * i / 200
        assert _deckkraft_bei(erster, pct) == 1, pct
    assert _deckkraft_bei(erster, round(ende, 4)) == 0
    for n, block in ((2, b[1]), (3, b[2])):
        stufen = _stufen(css, f"ut-b{n}")
        aus, zu = (round(t / dauer * 100, 4) for t in (block.ende_s - vu.AUSBLENDEN_S, block.ende_s))
        assert _deckkraft_bei(stufen, aus) == 1 and _deckkraft_bei(stufen, zu) == 0
        assert 0 < _deckkraft_bei(stufen, (aus + zu) / 2) < 1
    einbl = _stufen(css, "ut-e1")
    aus, zu = (round(t / dauer * 100, 4) for t in (1.18 - vu.AUSBLENDEN_S, 1.18))
    assert 0 < _deckkraft_bei(einbl, (aus + zu) / 2) < 1


def test_zeile_eines_blocks_bricht_nie_selbst_um():
    """Schlusswelle A1: Zeilen trennt nur das <br> aus video_untertitel, nie der Browser (etwa am Bindestrich)."""
    css = (vsl._ORDNER / "takt.css").read_text(encoding="utf-8")
    m = re.search(r"(?m)^\.ut-block p \{([^}]*)\}", css)
    assert m and "white-space: nowrap" in m.group(1)


def test_komposition_rechnet_die_groesse_mit_der_anzeigeschrift_der_marke():
    plan = vsl.zeitplan(BILD, S, 4.0, takt=True)
    for i, p in enumerate(plan, 1):
        p.felder = {**p.felder, "bild_name": f"bild{i}.png"}
    marke = {**MARKE, "schrift_anzeige": "young-serif"}
    h = vsl.komposition({"format": "hoch"}, plan, marke, "ton.wav", 4.0, saetze=S)
    groessen = [int(x) for x in re.findall(r'class="ut-block[^"]*" style="font-size:(\d+)px', h)]
    assert groessen == [b.groesse_px for b in vu.bloecke(S, plan, "young-serif")]
    assert groessen != [b.groesse_px for b in vu.bloecke(S, plan)]


def test_ebene_rechnet_mit_der_auf_drei_stellen_gerundeten_dauer():
    b = vu.bloecke(S, vsl.zeitplan(BILD, S, 4.0, takt=True))
    html_text, css = vu.ebene(b, [], 4.0004)
    assert "4.000s linear both" in html_text and "4.0004" not in html_text
    assert f"{b[0].start_s / 4.0 * 100:.4f}%" in css and f"{b[0].ende_s / 4.0 * 100:.4f}%" in css


# --- Nachbesserung 1: Ueberblendung Vollbild -> Folie, Balken und Logo im Takt ---------------------------------------

TITEL = lambda ab_satz, **k: {"vorlage": "titel", "ab_satz": ab_satz, "zeile": "Hallo Welt", **k}


def _tag(h, n):
    return re.search(rf'<div id="schritt{n}"[^>]*>', h).group(0)


def _deckkraft(stufen, pct):
    """Deckkraft bei `pct` zwischen linearen Stufen."""
    (p0, w0), (p1, w1) = [x for x in stufen if x[0] <= pct][-1], [x for x in stufen if x[0] >= pct][0]
    a, z = float(w0["opacity"]), float(w1["opacity"])
    return a if p1 == p0 else a + (z - a) * (pct - p0) / (p1 - p0)


def test_bild_vor_folie_blendet_aus_waehrend_die_folie_einblendet():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), TITEL(1)), S, 4.0, takt=True)
    h = _html(B(bs("a/1.png", ab_satz=0), TITEL(1)))
    d, blende = round(plan[0].dauer_s, 3), plan[1].blende_s
    assert blende > 0
    assert f"animation:blende-schritt1 {d:.3f}s linear both" in _tag(h, 1)
    stufen = _stufen(h.split("<body>")[0], "blende-schritt1")
    beginn = (d - blende) / d * 100
    assert dict(stufen)[round(beginn, 4)]["opacity"] == "1" and dict(stufen)[100.0]["opacity"] == "0"
    assert _deckkraft(stufen, 0) == 1 and _deckkraft(stufen, beginn - 1) == 1
    assert abs(_deckkraft(stufen, (d - blende / 2) / d * 100) - 0.5) < 0.01
    folie = _tag(h, 2)
    assert "einblenden" in folie and f"--blende:{blende:.3f}s" in folie and "animation:" not in folie


def test_folie_vor_bild_blendet_nicht_aus():
    h = _html(B(TITEL(0), bs("a/2.png", ab_satz=1)))
    assert "animation:" not in _tag(h, 1) and "@keyframes blende-schritt" not in h
    assert "einblenden" in _tag(h, 2)


def test_bild_vor_bild_blendet_nicht_aus():
    h = _html(BILD)
    assert "@keyframes blende-schritt" not in h and "animation:" not in _tag(h, 1) + _tag(h, 2) + _tag(h, 3)


def test_bild_blendet_ein_und_in_die_folie_aus():
    bild = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), TITEL(1))
    plan = vsl.zeitplan(bild, S, 4.0, takt=True)
    h = _html(bild)
    assert plan[1].blende_s > 0 and plan[2].blende_s > 0 and "einblenden" in _tag(h, 2)
    stufen = _stufen(h.split("<body>")[0], "blende-schritt2")
    d = round(plan[1].dauer_s, 3)
    assert _deckkraft(stufen, 0) == 0 and _deckkraft(stufen, 100) == 0 and _deckkraft(stufen, 50) == 1
    # Prozentwerte stehen mit vier Stellen im CSS: an den Raendern der Blenden auf 1e-4 genau
    assert abs(_deckkraft(stufen, plan[1].blende_s / d * 100) - 1) < 1e-4
    assert abs(_deckkraft(stufen, (d - plan[2].blende_s) / d * 100) - 1) < 1e-4
    assert abs(_deckkraft(stufen, plan[1].blende_s / 2 / d * 100) - 0.5) < 0.01


def _z_balken(h):
    m = re.search(r"\.hoch\.wurzel > \.fortschritt \{ z-index: (\d+); \}", h.split("<body>")[0])
    return int(m.group(1)) if m else None


def test_takt_balken_ueber_allen_schritten_und_unter_der_ebene():
    for erklaer in (None, {"firma": "Firma", "titel": "Thema"}):
        bild = B(bs("a/1.png", ab_satz=0), TITEL(0, ab_wort=2), bs("a/3.png", ab_satz=1))
        plan = vsl.zeitplan(bild, S, 4.0, takt=True)
        h = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, erklaer=erklaer, saetze=S)
        kopf, koerper = h.split("<body>")
        schritte = [int(z) for z in re.findall(r'id="schritt\d+"[^>]*z-index:(\d+)', koerper)]
        ebene = int(re.search(r'class="untertitel" style="z-index:(\d+)"', koerper).group(1))
        assert max(schritte) < _z_balken(h) < ebene
        if erklaer:      # die Regel steht nach der aus erklaer.css und schlaegt sie
            assert kopf.index(".erklaer .fortschritt") < kopf.index(".hoch.wurzel > .fortschritt")
        alt = vsl.komposition({"format": "hoch"}, vsl.zeitplan(bild, S, 4.0), MARKE, "ton.wav", 4.0, erklaer=erklaer)
        assert _z_balken(alt) is None


def test_takt_logo_liegt_wie_ohne_takt_ueber_folien_und_unter_vollbildern(tmp_path):
    (tmp_path / "logo.png").write_bytes(b"\x89PNG")
    marke = {**MARKE, "logo": str(tmp_path / "logo.png")}
    bild = B(TITEL(0), bs("a/2.png", ab_satz=1))
    for takt in (True, False):
        plan = vsl.zeitplan(bild, S, 4.0, takt=takt)
        h = vsl.komposition({"format": "hoch"}, plan, marke, "ton.wav", 4.0, saetze=S if takt else None)
        koerper = h.split("<body>")[1]
        assert '<img class="logo" src="logo.png"' in koerper
        # Folie ohne z-index (unter dem Logo, z 5 aus stil.css), Vollbild-Schritt darueber (z 7 bzw. ab 7)
        assert "z-index" not in _tag(h, 1)
        z = re.search(r"z-index:(\d+)", _tag(h, 2))
        assert (int(z.group(1)) >= 7) if takt else z is None

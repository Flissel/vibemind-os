"""Bildplan und Zeitplan im Takt (Hochformat): Schritt am Wortanfang, Blenden, zwei Spuren, Fahrt der Bildszene."""
import pytest

from spaces.marketing.claw import video_slides as vsl
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort


def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])


S = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
     _satz(2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]
B = lambda *schritte: {"schritte": list(schritte)}
bs = lambda datei, **k: {"vorlage": "bildszene", "datei": datei, **k}


def test_quer_kennt_kein_ab_wort_und_keine_bewegung():
    f = vsl.bild_pruefen(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"},
                           {"vorlage": "titel", "ab_satz": 1, "ab_wort": 1, "titel": "B"}), 2)
    assert any("ab_wort" in x and "Hochformat" in x for x in f)


def test_quer_bewegung_ist_ein_fehler():
    f = vsl.bild_pruefen(B(bs("a/1.png", ab_satz=0, schlagwort="A", bewegung="nah"),
                           bs("a/2.png", ab_satz=1, schlagwort="B")), 2)
    assert "Schritt 1: bewegung gibt es nur im Hochformat" in f


def test_hoch_erlaubt_sechzehn_schritte_und_schritt_mitten_im_satz():
    plan = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1))
    assert vsl.bild_pruefen(plan, 2, "hoch", worte=[3, 2]) == []
    assert vsl.bild_pruefen(B(*[bs("a/1.png", ab_satz=0, ab_wort=i) for i in range(17)]), 1, "hoch") != []


def test_hoch_sechzehn_schritte_sind_genau_die_grenze():
    assert vsl.SCHRITTE_MAX_HOCH == 16
    assert vsl.bild_pruefen(B(*[bs("a/1.png", ab_satz=0, ab_wort=i) for i in range(16)]), 1, "hoch") == []
    assert vsl.bild_pruefen(B(*[bs("a/1.png", ab_satz=i) for i in range(6)]), 6) != []      # quer bleibt bei 5


@pytest.mark.parametrize("zweiter", [dict(ab_satz=0, ab_wort=0), dict(ab_satz=0, ab_wort=3),
                                     dict(ab_satz=0, ab_wort=-1), dict(ab_satz=0, ab_wort=True),
                                     dict(ab_satz=0, ab_wort=1, bewegung="quer")])
def test_hoch_falsches_ab_wort_oder_bewegung_ist_ein_fehler(zweiter):
    assert vsl.bild_pruefen(B(bs("a/1.png", ab_satz=0), bs("a/2.png", **zweiter)), 2, "hoch", worte=[3, 2]) != []


def test_hoch_bewegung_nur_auf_der_bildszene_und_erster_schritt_bei_wort_null():
    titel = {"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B", "bewegung": "rein"}
    assert any("bewegung" in x for x in vsl.bild_pruefen(B(titel, bs("a/1.png", ab_satz=1)), 2, "hoch"))
    assert vsl.bild_pruefen(B(bs("a/1.png", ab_satz=0, bewegung="raus"), bs("a/2.png", ab_satz=1)), 2, "hoch") == []
    assert "Schritt 1 muss bei Wort 0 beginnen" in vsl.bild_pruefen(
        B(bs("a/1.png", ab_satz=0, ab_wort=1), bs("a/2.png", ab_satz=1)), 2, "hoch")


def test_takt_schnitt_am_wort_und_blenden():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1)),
                        S, 4.0, takt=True)
    assert [round(p.schnitt_s, 3) for p in plan] == [0.0, 1.233, 2.167]         # 1,30-0,06 und 2,24-0,06 auf Bilder
    assert [round(p.blende_s * 30) for p in plan] == [0, 7, 10]
    assert round(plan[1].start_s, 3) == round(1.233 - 4 / 30, 3)                # mittig um den Schnitt
    assert round(plan[2].start_s + plan[2].blende_s, 3) == 2.167                # endet am Schnitt
    assert round(plan[0].start_s + plan[0].dauer_s, 3) == round(plan[1].start_s + plan[1].blende_s, 3)
    assert round(plan[2].start_s + plan[2].dauer_s, 3) == 4.0 and [p.spur for p in plan] == [0, 1, 0]
    assert [(p.ab_satz, p.ab_wort) for p in plan] == [(0, 0), (0, 2), (1, 0)]


def test_takt_gleiches_bild_ohne_blende_mit_durchgehender_fahrt():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/1.png", ab_satz=0, ab_wort=2), bs("a/2.png", ab_satz=1)),
                        S, 4.0, takt=True)
    assert plan[1].blende_s == 0 and round(plan[0].start_s + plan[0].dauer_s, 3) == round(plan[1].start_s, 3)
    assert plan[0].fahrt[0] == 1.00 and plan[0].fahrt[1] == plan[1].fahrt[0] and plan[1].fahrt[1] == 1.14
    assert plan[2].fahrt == (1.17, 1.04)


def test_takt_bewegung_aus_dem_feld():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, bewegung="nah"), bs("a/2.png", ab_satz=1)), S, 4.0, takt=True)
    assert plan[0].fahrt == (1.24, 1.32) and "bewegung" in plan[0].felder


def test_takt_kurzer_schritt_kuerzt_die_blende_und_nichts_beginnt_vor_null():
    eng = [_satz(0.05, ("A", 0.09, 0.19), ("B", 0.19, 0.29), ("C.", 0.29, 0.60))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=1),
                          bs("a/3.png", ab_satz=0, ab_wort=2)), eng, 1.0, takt=True)
    assert all(p.start_s >= 0 and p.dauer_s > 0 and p.blende_s >= 0 for p in plan)
    for a, b in zip(plan, plan[2:]):                                           # gleiche Spur ueberlappt nie
        assert a.start_s + a.dauer_s <= b.start_s + 1e-9
    # Schnitte 0/4/7 (0,13 und 0,23 s auf Bilder); Kappe min(7, 4//2, 3//2) = 1 und min(7, 3//2, 23//2) = 1
    assert [round(p.schnitt_s * 30) for p in plan] == [0, 4, 7]
    assert [round(p.blende_s * 30) for p in plan] == [0, 1, 1]
    assert [round(p.start_s * 30) for p in plan] == [0, 3, 6]                  # aufgerundete Haelfte vor dem Schnitt


def test_takt_folie_auf_folie_wechselt_hart():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"},
                          {"vorlage": "zahl", "ab_satz": 1, "zahl": "0", "einheit": "x", "erklaerung": "y"}),
                        S, 4.0, takt=True)
    assert plan[1].blende_s == 0


VIER = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1),
         bs("a/4.png", ab_satz=1, ab_wort=1))


def test_takt_schnitte_hinter_dem_ende_bekommen_je_ein_bild():
    # rechnerisch bei 37, 65 und 79 Bildern, die Szene hat aber nur 6: begrenzt auf 3, 4 und 5
    plan = vsl.zeitplan(VIER, S, 0.2, takt=True)
    assert [round(p.schnitt_s * 30) for p in plan] == [0, 3, 4, 5]
    assert all(p.dauer_s > 0 for p in plan)
    assert all(a.start_s < b.start_s for a, b in zip(plan, plan[1:]))
    assert round(plan[-1].start_s + plan[-1].dauer_s, 3) == 0.2


def test_takt_weniger_bilder_als_schritte_ist_ein_fehler():
    with pytest.raises(ValueError, match="4 Schritte"):
        vsl.zeitplan(VIER, S, 0.1, takt=True)                                  # 3 Bilder fuer 4 Schritte


def test_takt_ohne_wort_zeiten_faellt_auf_den_satzanfang_zurueck():
    ohne = [Satz("Null Server stehen.", 0.30, 1.60), Satz("Alles laeuft.", 2.20, 1.16)]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1)),
                        ohne, 4.0, takt=True)
    assert [round(p.schnitt_s, 3) for p in plan] == [0.0, 0.3, 2.2]
    jenseits = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=9)), S, 4.0, takt=True)
    assert round(jenseits[1].schnitt_s, 3) == 1.233                             # letztes Wort "stehen."


def test_ohne_takt_bleiben_die_neuen_felder_auf_vorgabe():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B")), S, 4.0)
    assert plan[1] == vsl.Schritt("bildszene", {"datei": "a/2.png", "schlagwort": "B"}, 2.2, 1.8, [])

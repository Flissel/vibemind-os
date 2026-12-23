"""Untertitel-Bloecke und Einblendungen am Wort (Hochformat im Takt): Rechnung ohne HTML."""
import pytest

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

PLAN = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=0, ab_wort=2),
                      bs("a/3.png", ab_satz=1, schlagwort="LAEUFT")), S, 4.0, takt=True)


def test_block_bricht_am_schritt_und_am_satz():
    b = vu.bloecke(S, PLAN)
    assert [[w.text for w in x.worte] for x in b] == [["Null", "Server"], ["stehen."], ["Alles", "laeuft."]]
    assert [x.satz for x in b] == [0, 0, 1]


def test_block_bricht_nach_drei_woertern_nach_satzzeichen_und_ueber_fuenfzehn_zeichen():
    lang = [_satz(0.3, ("Ja,", .34, .5), ("wir", .5, .6), ("sind", .6, .7), ("da", .7, .8), ("und", .8, .9),
                  ("Verfuegbarkeit", .9, 1.5), ("zaehlt.", 1.5, 2.0))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=6)), lang, 2.6, takt=True)
    # Schlusswelle D1: die Bruchregeln gelten fuer die Gruppen; "Ja," und "und" stehen dort unter 0,2 s und werden
    # danach angehaengt (test_nach_dem_zusammenlegen_ist_kein_block_zu_kurz)
    assert [[w.text for w in g] for _, g in vu._gruppen(lang, plan)] == [
        ["Ja,"], ["wir", "sind", "da"], ["und"], ["Verfuegbarkeit"], ["zaehlt."]]
    assert [[w.text for w in x.worte] for x in vu.bloecke(lang, plan)] == [
        ["Ja,", "wir", "sind", "da", "und"], ["Verfuegbarkeit"], ["zaehlt."]]


def test_blockzeiten_und_satzende():
    b = vu.bloecke(S, PLAN)
    assert round(b[0].start_s, 2) == 0.34 and round(b[0].ende_s, 2) == 1.30      # bis zum naechsten Block
    grenze = vu.satz_grenze(0, S, PLAN)
    assert round(grenze, 3) == round(min(1.84 + 0.10, PLAN[2].start_s + 0.08), 3)
    assert round(b[1].ende_s, 3) == round(grenze, 3)
    assert round(b[2].ende_s, 2) == 3.40                                          # letzter Satz: Ausklingen + 0,10


def test_block_steht_nie_ueber_dem_bild_des_naechsten_satzes():
    for x in vu.bloecke(S, PLAN):
        assert x.ende_s <= vu.satz_grenze(x.satz, S, PLAN) + 1e-9


def test_zeilen_und_groesse():
    b = vu.bloecke(S, PLAN)
    # Schlusswelle A1: statt 850 / (0,52 je Zeichen) die echte Breite der Vorgabe-Schrift (_erwartet)
    assert b[0].zeilen == ["NULL SERVER"] and b[0].groesse_px == _erwartet("NULL SERVER")
    zwei = [_satz(0.3, ("Verfuegbarkeit", .34, 1.0), ("zaehlt.", 1.0, 1.5))]
    zwei_bild = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=1))
    lang = vu.bloecke(zwei, vsl.zeitplan(zwei_bild, zwei, 2.0, takt=True))
    assert lang[0].zeilen == ["VERFUEGBARKEIT"] and lang[0].groesse_px == _erwartet("VERFUEGBARKEIT")
    kurz = [_satz(0.3, ("KI", .34, 1.0), ("hilft.", 1.0, 1.5))]
    gross = vu.bloecke(kurz, vsl.zeitplan(zwei_bild, kurz, 2.0, takt=True))
    assert gross[0].zeilen == ["KI"] and gross[0].groesse_px == 172           # Obergrenze


def test_zwei_zeilen_ab_zwoelf_zeichen():
    s = [_satz(0.3, ("Ohne", .34, .6), ("jeden", .6, .9), ("Server.", .9, 1.5)), _satz(1.9, ("Gut.", 1.94, 2.3))]
    b = vu.bloecke(s, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), s, 3.0, takt=True))
    assert [w.text for w in b[0].worte] == ["Ohne", "jeden"] and b[0].zeilen == ["OHNE JEDEN"]
    t = [_satz(0.3, ("Null", .34, .6), ("Ausfaelle", .6, 1.5)), _satz(1.9, ("Gut.", 1.94, 2.3))]
    c = vu.bloecke(t, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), t, 3.0, takt=True))
    assert c[0].zeilen == ["NULL", "AUSFAELLE"]                               # 14 Zeichen, zwei Zeilen


def test_kein_block_auf_folien_und_kleiner_auf_der_figur():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"}, {"vorlage": "avatar", "ab_satz": 1}),
                        S, 4.0, takt=True)
    b = vu.bloecke(S, plan)
    assert [x.satz for x in b] == [1] and b[0].lage == "figur" and b[0].groesse_px <= 120


def test_einblendung_endet_mit_satz_oder_schritt():
    e = vu.einblendungen(S, PLAN)
    assert [(x.schritt, x.text) for x in e] == [(0, "NULL"), (2, "LAEUFT")]
    assert round(e[0].ende_s, 3) == round(PLAN[1].start_s + 0.08, 3)             # ihr Schritt endet mitten im Satz
    assert round(e[1].ende_s, 2) == 3.40 and e[0].auf_grund is False


def test_einblendung_ueber_mehrere_saetze_endet_mit_dem_ersten():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=1, ab_wort=1)),
                        S, 4.0, takt=True)
    assert round(vu.einblendungen(S, plan)[0].ende_s, 2) == 1.94                  # Ausklingen Satz 1 + 0,10


def test_satz_mit_einem_wort():
    eins = [_satz(0.3, ("Nein!", 0.34, 0.9)), _satz(1.3, ("Doch.", 1.34, 1.9))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), eins, 2.5, takt=True)
    b = vu.bloecke(eins, plan)
    assert len(b) == 2 and all(x.ende_s > x.start_s and x.zeilen for x in b)


# --- Randfaelle ------------------------------------------------------------------------------

def test_satz_ohne_woerter_gibt_keinen_block():
    s = [S[0], Satz("Pause.", 2.0, 0.1), S[1]]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=1, schlagwort="LEER"),
                          bs("a/3.png", ab_satz=2)), s, 4.0, takt=True)
    b = vu.bloecke(s, plan)
    assert [x.satz for x in b] == [0, 0, 2]
    assert vu.satz_grenze(0, s, plan) <= 2.0 + 1e-9                              # naechster Satz ohne Wort: sein Anfang
    for x in vu.einblendungen(s, plan):
        assert x.ende_s > x.start_s


def test_nur_folien_gibt_keine_bloecke_und_keine_einblendungen():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "zeile": "A", "schlagwort": "X"},
                          {"vorlage": "zahl", "ab_satz": 1, "zahl": "0", "einheit": "x", "erklaerung": "y"}),
                        S, 4.0, takt=True)
    assert vu.bloecke(S, plan) == [] and vu.einblendungen(S, plan) == []


def test_letzter_satz_endet_mit_ausklingen_und_nachlauf():
    assert vu.satz_grenze(1, S, PLAN) == pytest.approx(3.30 + vu.SATZENDE_NACH_S)
    assert vu.bloecke(S, PLAN)[-1].ende_s == pytest.approx(3.30 + vu.SATZENDE_NACH_S)


ENG = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.20), ("fallen,", 1.20, 1.60), ("aus.", 1.60, 1.70)),
       _satz(1.72, ("Alles", 1.76, 2.20), ("laeuft.", 2.20, 2.80))]
ENG_PLAN = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), ENG, 3.4, takt=True)


def test_enger_satzwechsel_kuerzt_den_block_und_haengt_den_zu_spaeten_an():
    grenze = vu.satz_grenze(0, ENG, ENG_PLAN)
    assert grenze == pytest.approx(ENG_PLAN[1].start_s + vu.NACH_BLENDENBEGINN_S) and grenze < 1.60
    b = vu.bloecke(ENG, ENG_PLAN)
    # Schlusswelle D1: "aus." kaeme erst nach der Grenze, faellt aber nicht mehr weg, sondern haengt am Block davor
    assert [[w.text for w in x.worte] for x in b] == [["Null", "Server"], ["fallen,", "aus."], ["Alles", "laeuft."]]
    assert b[1].ende_s == pytest.approx(grenze)                                 # nicht erst am naechsten Block


def test_einblendung_auf_der_figur_liegt_auf_dem_grund():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "LAEUFT"}),
                        S, 4.0, takt=True)
    e = vu.einblendungen(S, plan)
    assert [(x.schritt, x.auf_grund) for x in e] == [(1, True)]
    assert e[0].start_s == pytest.approx(plan[1].schnitt_s)


def test_erste_einblendung_beginnt_mit_dem_ersten_wort():
    assert vu.einblendungen(S, PLAN)[0].start_s == pytest.approx(0.34)


# --- Zusicherung ueber viele Plaene ----------------------------------------------------------

def _tempo(saetze, f):
    return [Satz(s.text, s.start_s * f, s.dauer_s * f,
                 worte=[Wort(w.text, w.start_s * f, w.ende_s * f) for w in s.worte]) for s in saetze]


LANG = [_satz(0.30, ("Jeden", 0.34, 0.70), ("Tag", 0.70, 0.95), ("fallen", 0.95, 1.30), ("Server", 1.30, 1.70),
              ("aus.", 1.70, 2.10)),
        _satz(2.50, ("Niemand", 2.54, 3.00), ("merkt", 3.00, 3.30), ("es,", 3.30, 3.60), ("bis", 3.60, 3.80),
              ("Kunden", 3.80, 4.20), ("anrufen.", 4.20, 4.80)),
        _satz(5.20, ("Verfuegbarkeitspruefung", 5.24, 6.20), ("hilft.", 6.20, 6.70)),
        _satz(7.10, ("Wir", 7.14, 7.30), ("messen", 7.30, 7.70), ("jede", 7.70, 7.95), ("Minute", 7.95, 8.40),
              ("und", 8.40, 8.60), ("melden", 8.60, 9.00), ("sofort.", 9.00, 9.60)),
        _satz(10.00, ("Ja!", 10.04, 10.40))]
LANG_BILD = B(bs("a/1.png", ab_satz=0, schlagwort="AUSFALL"), bs("a/1.png", ab_satz=0, ab_wort=3),
              {"vorlage": "avatar", "ab_satz": 1, "schlagwort": "NIEMAND"}, bs("a/2.png", ab_satz=1, ab_wort=4),
              {"vorlage": "stichpunkte", "ab_satz": 2, "ueberschrift": "A", "punkte": ["b"]},
              {"vorlage": "clipszene", "ab_satz": 3, "datei": "c.mp4", "schlagwort": "MESSEN"},
              bs("a/3.png", ab_satz=3, ab_wort=5, schlagwort="MELDEN"), bs("a/4.png", ab_satz=4, schlagwort="JA"))
FAELLE = [(S, PLAN), (ENG, ENG_PLAN), (LANG, vsl.zeitplan(LANG_BILD, LANG, 11.0, takt=True))]
for _f in (0.8, 1.25):
    _s = _tempo(LANG, _f)
    FAELLE.append((_s, vsl.zeitplan(LANG_BILD, _s, 11.0 * _f, takt=True)))


@pytest.mark.parametrize("saetze,plan", FAELLE)
def test_zusicherung_ueber_alle_faelle(saetze, plan):
    b = vu.bloecke(saetze, plan)
    assert b
    for x in b:
        assert x.ende_s > x.start_s
        assert x.ende_s <= vu.satz_grenze(x.satz, saetze, plan) + 1e-9
        assert all(any(w is v for v in saetze[x.satz].worte) for w in x.worte)   # ein Block, ein Satz
    for nr in range(len(saetze)):
        eigene = sorted((x for x in b if x.satz == nr), key=lambda x: x.start_s)
        for a, c in zip(eigene, eigene[1:]):
            assert a.ende_s <= c.start_s + 1e-9
    e = vu.einblendungen(saetze, plan)
    for x in e:
        assert x.ende_s > x.start_s
        if x.schritt + 1 < len(plan):
            assert x.ende_s <= plan[x.schritt + 1].start_s + vu.NACH_BLENDENBEGINN_S + 1e-9


def test_langer_plan_zeigt_keine_bloecke_auf_der_folie():
    plan = vsl.zeitplan(LANG_BILD, LANG, 11.0, takt=True)
    b = vu.bloecke(LANG, plan)
    assert 2 not in {x.satz for x in b}                                         # Satz 3 liegt auf den Stichpunkten
    assert {x.lage for x in b if x.satz == 1 and x.worte[0].text == "Niemand"} == {"figur"}
    assert [x.text for x in vu.einblendungen(LANG, plan)] == ["AUSFALL", "NIEMAND", "MESSEN", "MELDEN", "JA"]


# --- Schlusswelle A1: Groesse aus der echten Breite der Anzeigeschrift -----------------------------------------------

NUTZBAR_PX = vu.BREITE_PX - vu.RAND_PX


def _breite_px(zeile, familie, px):
    """Breite einer Zeile in px, aus der Tabelle nachgerechnet: Zeichen (unbekannt: breitestes) plus Laufweite."""
    eintrag = vu._breiten()[familie]
    tausendstel = sum(eintrag["zeichen"].get(z, eintrag["breitestes"]) for z in zeile)
    return px * (tausendstel / 1000 + vu.LAUFWEITE_EM * len(zeile))


def _erwartet(zeile, familie=vsl.VORGABE_SCHRIFT, obergrenze=vu.GROESSE_MAX_PX):
    return min(obergrenze, int(NUTZBAR_PX // _breite_px(zeile, familie, 1)))


def test_rand_ist_kontur_und_schatten():
    assert vu.RAND_PX == 2 * 8 + 4 and NUTZBAR_PX == 830 and not hasattr(vu, "ZEICHEN_EM")


@pytest.mark.parametrize("familie", sorted(vu._breiten()))
@pytest.mark.parametrize("zeile", ["KUNDENDATEN,", "W" * 15, "STANDARD-ABO"])
@pytest.mark.parametrize("figur", [False, True])
def test_jede_zeile_passt_in_die_nutzbare_breite(familie, zeile, figur):
    px = vu._groesse([zeile], figur, familie)
    assert 0 < px <= (vu.GROESSE_FIGUR_MAX_PX if figur else vu.GROESSE_MAX_PX)
    assert _breite_px(zeile, familie, px) <= NUTZBAR_PX
    assert _breite_px(zeile, familie, px + 1) > NUTZBAR_PX or px == (vu.GROESSE_FIGUR_MAX_PX if figur
                                                                     else vu.GROESSE_MAX_PX)


def test_jede_schriftdatei_hat_ihre_breiten_im_schwersten_gewicht():
    schwerstes: dict[str, int] = {}
    for datei in vsl.SCHRIFTEN.glob("*-normal.woff2"):
        familie, gewicht = datei.name.removesuffix("-normal.woff2").rsplit("-", 1)
        schwerstes[familie] = max(schwerstes.get(familie, 0), int(gewicht))
    tabelle = vu._breiten()
    assert schwerstes and set(schwerstes) <= set(tabelle)
    for familie, gewicht in schwerstes.items():
        assert tabelle[familie]["gewicht"] == gewicht, familie
        assert all(z in tabelle[familie]["zeichen"] for z in "ABCDEFGHIJKLMNOPQRSTUVWXYZ ,.-"), familie


def test_unbekannte_familie_rechnet_mit_der_breitesten():
    breiteste = max(vu._breiten(), key=lambda f: vu._breiten()[f]["mittel"])
    assert breiteste == "young-serif"
    for zeile in ("KUNDENDATEN,", "NULL SERVER", "W" * 15):
        assert vu._groesse([zeile], False, "gibt-es-nicht") == vu._groesse([zeile], False, breiteste)
    assert vu._groesse(["KUNDENDATEN,"], False, "gibt-es-nicht") < vu._groesse(["KUNDENDATEN,"], False, "rajdhani")


def test_unbekanntes_zeichen_zaehlt_als_breitestes():
    eintrag = vu._breiten()["manrope"]
    assert "\u0416" not in eintrag["zeichen"]
    px = vu._groesse(["\u0416" * 10], False, "manrope")
    assert px == min(vu.GROESSE_MAX_PX, int(NUTZBAR_PX // (10 * (eintrag["breitestes"] / 1000 + vu.LAUFWEITE_EM))))


# --- Nachrunde M6: Auslassung, typografische Anfuehrungen und Striche; breitestes ueber alle Zeichen ----------------

NEUE_ZEICHEN = "\u2026\u201e\u201c\u201a\u2018\u00bb\u00ab\"'\u2014\u2013"     # … „ “ ‚ ‘ » « " ' — –


def _messskript():
    import importlib.util
    from pathlib import Path
    pfad = Path(vu.__file__).resolve().parent / "scripts" / "schriftbreiten.py"
    spec = importlib.util.spec_from_file_location("schriftbreiten_test", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_messskript_misst_die_neuen_zeichen_und_laesst_fehlende_weg(tmp_path, monkeypatch):
    pytest.importorskip("fontTools")
    skript = _messskript()
    assert all(z in skript.ZEICHEN for z in NEUE_ZEICHEN)
    breiten = {z: 500 for z in skript.ZEICHEN} | {"\u2014": 1100}             # Geviertstrich breiter als jedes A-Z

    class Schrift:                       # Stelle einer Schriftdatei: Auslassungszeichen fehlt
        def __init__(self, datei): pass
        def __getitem__(self, teil):
            return type("Kopf", (), {"unitsPerEm": 1000})() if teil == "head" else {
                f"g{ord(z)}": (b, 0) for z, b in breiten.items()}
        def getBestCmap(self): return {ord(z): f"g{ord(z)}" for z in skript.ZEICHEN if z != "\u2026"}

    monkeypatch.setattr(skript, "TTFont", Schrift)
    (tmp_path / "probe-700-normal.woff2").write_bytes(b"")
    eintrag = skript.messen(tmp_path)["probe"]
    assert "\u2026" not in eintrag["zeichen"] and eintrag["zeichen"]["\u201e"] == 500
    assert eintrag["breitestes"] == 1100 and eintrag["mittel"] == 500


def test_tabelle_hat_die_neuen_zeichen_und_das_breiteste_ueber_alle():
    tabelle = vu._breiten()
    for familie, eintrag in tabelle.items():
        assert eintrag["breitestes"] == max(eintrag["zeichen"].values()), familie
    vorhanden = {z for e in tabelle.values() for z in e["zeichen"]}
    assert set(NEUE_ZEICHEN) <= vorhanden


def test_bloecke_rechnen_mit_der_familie_und_der_vorgabe():
    vorgabe, breit = vu.bloecke(S, PLAN), vu.bloecke(S, PLAN, "young-serif")
    assert [x.groesse_px for x in vorgabe] == [vu._groesse(x.zeilen, False, vsl.VORGABE_SCHRIFT) for x in vorgabe]
    assert [x.groesse_px for x in breit] == [vu._groesse(x.zeilen, False, "young-serif") for x in breit]
    assert breit[0].groesse_px < vorgabe[0].groesse_px


# --- Schlusswelle D1: kurze Bloecke werden angehaengt, nicht weggelassen ----------------------------------------------

def test_kurzes_letztes_wort_bleibt_im_untertitel():
    s = [_satz(0.30, ("Wir", 0.34, 0.60), ("messen", 0.60, 1.00), ("jede", 1.00, 1.30), ("Minute,", 1.30, 1.70),
               ("ja.", 1.70, 1.75))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0)), s, 2.2, takt=True)
    assert [[w.text for w in g] for _, g in vu._gruppen(s, plan)][-1] == ["ja."]       # allein waere er 0,15 s kurz
    b = vu.bloecke(s, plan)
    assert [w.text for x in b for w in x.worte] == ["Wir", "messen", "jede", "Minute,", "ja."]
    assert [w.text for w in b[-1].worte] == ["Minute,", "ja."] and b[-1].zeilen == ["MINUTE, JA."]
    assert b[-1].groesse_px == vu._groesse(b[-1].zeilen, False) and b[-1].letzter


def test_erster_kurzer_block_geht_an_den_naechsten():
    s = [_satz(0.30, ("Ja,", 0.34, 0.45), ("wir", 0.45, 0.80), ("sind", 0.80, 1.10), ("hier", 1.10, 1.40),
               ("da.", 1.40, 1.90))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0)), s, 2.5, takt=True)
    assert [[w.text for w in g] for _, g in vu._gruppen(s, plan)][0] == ["Ja,"]
    b = vu.bloecke(s, plan)
    assert [[w.text for w in x.worte] for x in b] == [["Ja,", "wir", "sind", "hier"], ["da."]]
    assert b[0].start_s == pytest.approx(0.34) and b[0].zeilen == vu._zeilen(b[0].worte)


def test_einziger_kurzer_block_eines_satzes_bleibt():
    s = [_satz(0.30, ("Ja!", 0.34, 0.40)), _satz(0.80, ("Gut.", 0.84, 1.40))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), s, 2.0, takt=True)
    b = vu.bloecke(s, plan)
    assert [[w.text for w in x.worte] for x in b] == [["Ja!"], ["Gut."]]
    assert b[0].ende_s - b[0].start_s < vu.BLOCK_MIN_S


# --- Nachrunde M2: zusammengelegt wird nur auf demselben Schritt -----------------------------------------------------

FIG = {"vorlage": "avatar", "ab_satz": 0}


def test_kurzer_block_am_schrittwechsel_geht_an_den_nachbarn_auf_seinem_schritt():
    # Bild -> Figur: der Figur-Schritt beginnt mit "ja," (0,15 s); ohne die Regel hinge er am Bild-Block davor
    s = [_satz(0.30, ("Wir", 0.34, 0.55), ("sehen", 0.55, 0.80), ("es,", 0.80, 1.00), ("ja,", 1.00, 1.15),
               ("sofort", 1.15, 1.50), ("klar.", 1.50, 1.90))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), {**FIG, "ab_wort": 3}), s, 2.5, takt=True)
    b = vu.bloecke(s, plan)
    assert [[w.text for w in x.worte] for x in b] == [["Wir", "sehen", "es,"], ["ja,", "sofort", "klar."]]
    assert [x.lage for x in b] == ["mitte", "figur"] and b[1].groesse_px <= 120


def test_kurzer_block_ohne_nachbarn_auf_seinem_schritt_bleibt_allein():
    # "ja." allein auf dem Figur-Schritt, gleich danach der naechste Satz auf einem Bild: "ja." steht kurz
    s = [_satz(0.30, ("Wir", 0.34, 0.55), ("sehen", 0.55, 0.80), ("es,", 0.80, 1.00), ("ja.", 1.00, 1.10)),
         _satz(1.12, ("Gut.", 1.16, 1.80))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), {**FIG, "ab_wort": 3}, bs("a/2.png", ab_satz=1)), s, 2.4,
                        takt=True)
    b = vu.bloecke(s, plan)
    assert [[w.text for w in x.worte] for x in b] == [["Wir", "sehen", "es,"], ["ja."], ["Gut."]]
    assert [x.lage for x in b] == ["mitte", "figur", "mitte"] and b[1].ende_s - b[1].start_s < vu.BLOCK_MIN_S


@pytest.mark.parametrize("saetze,plan", FAELLE + [
    ([_satz(0.3, ("Ja,", .34, .5), ("wir", .5, .6), ("sind", .6, .7), ("da", .7, .8), ("und", .8, .9),
             ("Verfuegbarkeit", .9, 1.5), ("zaehlt.", 1.5, 2.0))], None)])
def test_nach_dem_zusammenlegen_ist_kein_block_zu_kurz(saetze, plan):
    if plan is None:
        plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=6)), saetze, 2.6, takt=True)
    b = vu.bloecke(saetze, plan)
    for nr in {x.satz for x in b}:
        eigene = [x for x in b if x.satz == nr]
        if len(eigene) > 1:
            assert all(x.ende_s - x.start_s >= vu.BLOCK_MIN_S - 1e-9 for x in eigene), nr
    gezeigt = [w for x in b for w in x.worte]
    assert len(gezeigt) == len({id(w) for w in gezeigt})                       # kein Wort in zwei Bloecken
    assert vu.BLOCK_MIN_S == 0.2


def test_familie_der_marke_auf_dem_weg_der_komposition():
    assert vu.familie_der_marke({}) == vsl.VORGABE_SCHRIFT
    assert vu.familie_der_marke(None) == vsl.VORGABE_SCHRIFT
    assert vu.familie_der_marke({"schrift_anzeige": "young-serif"}) == "young-serif"
    assert vu.familie_der_marke({"schrift_anzeige": "gibt-es-nicht"}) == vsl._schrift("gibt-es-nicht")

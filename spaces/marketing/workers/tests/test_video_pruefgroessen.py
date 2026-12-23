"""Pruefgroessen am Ton: Wortanfang am Ton (P1), Satzende ausgeklungen (P2), stille Luft zwischen Saetzen (P4);
am Ablauf: kein Untertitel ueber dem naechsten Bild (P3)."""
import json
import sys
import wave
from array import array

import pytest

from spaces.marketing.workers import video_pruefgroessen as vp
from spaces.marketing.workers.tests.ton_helfer import als_wav, stille, ton

R = 24000


def test_p1_besteht_wenn_das_wort_am_ton_beginnt():
    daten = ton(0.5) + stille(0.3) + ton(0.5)
    assert vp.p1(daten, R, [0.0, 0.80])["bestanden"] is True


def test_p1_faellt_durch_wenn_das_wort_in_der_pause_beginnt():
    e = vp.p1(ton(0.5) + stille(0.3) + ton(0.5), R, [0.0, 0.55])
    assert e["bestanden"] is False and round(e["schlechtester"], 2) == 0.25 and len(e["faelle"]) == 1


def test_p2_besteht_am_ausgeklungenen_satz_und_faellt_am_abgeschnittenen():
    aufnahme = stille(0.05) + ton(1.0) + stille(0.24)
    assert vp.p2(aufnahme, R, (0.01, 1.11))["bestanden"] is True
    assert vp.p2(aufnahme, R, (0.01, 0.90))["bestanden"] is False        # 0,15 s Sprache hinter dem Schnitt


def test_p4_misst_die_stille_um_die_luecke():
    daten = ton(1.0) + stille(0.40) + ton(1.0)
    assert vp.p4(daten, R, [(1.0, 1.40)])["bestanden"] is True
    zu_kurz = vp.p4(ton(1.0) + stille(0.20) + ton(1.0), R, [(1.0, 1.20)])
    assert zu_kurz["bestanden"] is False and round(zu_kurz["schlechtester"], 2) == 0.20
    assert vp.p4(ton(1.0) + stille(0.70) + ton(1.0), R, [(1.0, 1.70)])["bestanden"] is False


def test_schwellen_haengen_an_der_lautstaerke_nicht_am_absoluten_pegel():
    leise = ton(0.5, pegel=800) + stille(0.3) + ton(0.5, pegel=800)
    assert vp.p1(leise, R, [0.0, 0.80])["bestanden"] is True and vp.p1(leise, R, [0.0, 0.55])["bestanden"] is False


# --- Fall-Angaben und Grenzen ---

def test_p1_nennt_nur_den_durchgefallenen_wortanfang_mit_zeit_und_messwert():
    e = vp.p1(ton(0.5) + stille(0.3) + ton(0.5), R, [0.0, 0.55, 0.80])
    assert [(f["zeit_s"], round(f["wert_s"], 2)) for f in e["faelle"]] == [(0.55, 0.25)]


def test_p1_grenze_zaehlt_als_durchgefallen():
    daten = ton(0.5) + stille(0.3) + ton(0.5)
    assert vp.p1(daten, R, [0.70])["bestanden"] is False                 # genau 0,10 s bis zum Ton
    assert vp.p1(daten, R, [0.71])["bestanden"] is True                  # 0,09 s


def test_p2_schnitt_am_ende_der_aufnahme_besteht_trotz_rundung_im_ablauf():
    # die Aufnahme endet mit der Sprache (68514 Samples = 2,85475 s); ablauf.json fuehrt den Schnitt gerundet als 2,855
    aufnahme = (ton(3.0))[:2 * 68514]
    assert vp.p2(aufnahme, R, (0.0, 2.855))["bestanden"] is True
    e = vp.p2(aufnahme, R, (0.0, 2.90))                                  # klar hinter dem Ende: kein Messwert
    assert e["bestanden"] is False and e["faelle"][0]["wert_s"] is None


def test_p2_nennt_die_sprache_hinter_dem_schnitt():
    e = vp.p2(stille(0.05) + ton(1.0) + stille(0.24), R, (0.01, 0.90))
    assert [(f["zeit_s"], round(f["wert_s"], 2)) for f in e["faelle"]] == [(0.90, 0.15)]
    assert round(e["schlechtester"], 2) == 0.15


def test_p2_faellt_durch_wenn_vor_dem_schnitt_am_anfang_sprache_liegt():
    e = vp.p2(stille(0.05) + ton(1.0) + stille(0.24), R, (0.20, 1.11))
    assert e["bestanden"] is False
    assert [(f["zeit_s"], round(f["wert_s"], 2)) for f in e["faelle"]] == [(0.20, 0.15)]


def test_p2_leises_ausklingen_unter_der_leisen_schwelle_besteht():
    # 2 Prozent der lauten Sprache hinter dem Schnitt: unter der leisen Schwelle (5 Prozent)
    aufnahme = ton(1.0) + ton(0.20, pegel=160) + stille(0.10)
    assert vp.p2(aufnahme, R, (0.0, 1.0))["bestanden"] is True


def test_p4_schlechtester_ist_die_luecke_am_weitesten_neben_der_spanne():
    daten = ton(1.0) + stille(0.40) + ton(1.0) + stille(0.70) + ton(1.0)
    e = vp.p4(daten, R, [(1.0, 1.40), (2.40, 3.10)])
    assert e["bestanden"] is False and round(e["schlechtester"], 2) == 0.70
    assert [(f["zeit_s"], round(f["wert_s"], 2)) for f in e["faelle"]] == [(2.40, 0.70)]


def test_p4_ohne_stille_in_der_mitte_misst_null():
    e = vp.p4(ton(2.0), R, [(1.0, 1.40)])
    assert e["bestanden"] is False and e["schlechtester"] == 0.0


@pytest.mark.parametrize("pruefung, liste", [(vp.p1, []), (vp.p4, [])])
def test_leere_liste_besteht(pruefung, liste):
    e = pruefung(ton(1.0), R, liste)
    assert e == {"bestanden": True, "schlechtester": None, "faelle": []}


def test_wortanfang_hinter_dem_ende_faellt_durch_ohne_absturz():
    e = vp.p1(ton(0.5), R, [0.0, 2.0])
    assert e["bestanden"] is False and len(e["faelle"]) == 1
    f = e["faelle"][0]
    assert f["zeit_s"] == 2.0 and f["wert_s"] is None and f["grund"]
    assert e["schlechtester"] == 0.0                                    # gemessen wurde nur der erste Wortanfang


def test_wortanfang_ohne_ton_danach_faellt_durch():
    e = vp.p1(ton(0.5) + stille(0.5), R, [0.6])
    assert e["bestanden"] is False and e["faelle"][0]["wert_s"] is None and e["schlechtester"] is None


def test_luecke_hinter_dem_ende_faellt_durch_ohne_absturz():
    e = vp.p4(ton(1.0), R, [(3.0, 3.4)])
    assert e["bestanden"] is False and e["faelle"][0]["wert_s"] is None and e["faelle"][0]["grund"]


def test_schnitt_hinter_dem_ende_der_aufnahme_faellt_durch():
    e = vp.p2(ton(1.0), R, (0.0, 2.0))
    assert e["bestanden"] is False and e["faelle"][0]["zeit_s"] == 2.0 and e["faelle"][0]["grund"]


@pytest.mark.parametrize("aufruf", [
    lambda d: vp.p1(d, R, [0.0]),
    lambda d: vp.p2(d, R, (0.0, 0.5)),
    lambda d: vp.p4(d, R, [(0.2, 0.6)]),
    lambda d: vp.p1(d, R, []),
])
def test_ohne_laute_sprache_faellt_jede_pruefung_mit_grund_durch(aufruf):
    for daten in (stille(1.0), b""):
        e = aufruf(daten)
        assert e["bestanden"] is False and e["schlechtester"] is None and e["faelle"] == [] and e["grund"]


# --- WAV lesen ---

def test_wav_lesen_liefert_rohe_daten_und_rate(tmp_path):
    daten = ton(0.3) + stille(0.1)
    pfad = tmp_path / "satz.wav"
    pfad.write_bytes(als_wav(daten, 16000))
    assert vp.wav_lesen(pfad) == (daten, 16000)


def _wav(pfad, kanaele, breite, daten=None):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(breite)
        w.setframerate(R)
        w.writeframes(bytes(kanaele * breite * 100) if daten is None else daten)


def _stereo(links: array, rechts: array) -> bytes:
    s = array("h", bytes(4 * len(links)))
    s[0::2], s[1::2] = links, rechts
    if sys.byteorder == "big":
        s.byteswap()
    return s.tobytes()


def _mono(daten: bytes) -> array:
    s = array("h", daten)
    if sys.byteorder == "big":
        s.byteswap()
    return s


def test_wav_lesen_mittelt_stereo_zu_mono(tmp_path):
    links = _mono(ton(0.1))                                    # Scheitel 8000
    pfad = tmp_path / "stereo.wav"
    _wav(pfad, 2, 2, _stereo(links, array("h", bytes(2 * len(links)))))
    daten, rate = vp.wav_lesen(pfad)
    mono = _mono(daten)
    assert rate == R and len(mono) == len(links)
    assert all(abs(m - x / 2) <= 0.5 for m, x in zip(mono, links)) and max(mono) > 3900   # halber Pegel


def test_wav_lesen_mittelt_ohne_ueberlauf(tmp_path):
    voll = array("h", [32767, -32768, 32767])
    pfad = tmp_path / "voll.wav"
    _wav(pfad, 2, 2, _stereo(voll, voll))
    assert list(_mono(vp.wav_lesen(pfad)[0])) == [32767, -32768, 32767]


@pytest.mark.parametrize("kanaele, breite", [(3, 2), (1, 1), (1, 3)])
def test_wav_lesen_lehnt_mehrkanal_und_andere_breite_ab(tmp_path, kanaele, breite):
    pfad = tmp_path / "fremd.wav"
    _wav(pfad, kanaele, breite)
    with pytest.raises(ValueError):
        vp.wav_lesen(pfad)


def _als_gleitkomma(wav: bytes) -> bytes:
    # Formatkennung im fmt-Block (Byte 20, little endian) auf 3 = Gleitkomma, wie sie manche Werkzeuge schreiben
    return wav[:20] + (3).to_bytes(2, "little") + wav[22:]


@pytest.mark.parametrize("inhalt", [_als_gleitkomma(als_wav(ton(0.1))), b"RIFF"])
def test_wav_lesen_lehnt_fremdes_format_und_abgebrochene_datei_mit_valueerror_ab(tmp_path, inhalt):
    pfad = tmp_path / "fremd.wav"
    pfad.write_bytes(inhalt)
    with pytest.raises(ValueError):
        vp.wav_lesen(pfad)


# --- P3: kein Untertitel ueber dem naechsten Bild (am Ablauf) ---

def _schritt(start, dauer, schnitt, blende, ab_satz, ab_wort=0):
    return {"vorlage": "bildszene", "start_s": start, "dauer_s": dauer, "schnitt_s": schnitt, "blende_s": blende,
            "ab_satz": ab_satz, "ab_wort": ab_wort}


@pytest.fixture
def ablauf_gut():
    """Von Hand gebaut wie ablauf.json: zwei Saetze, drei Schritte (der zweite mitten im ersten Satz)."""
    return {"takt": True, "dauer_s": 4.0, "quelle": "erkannt",
            "saetze": [{"text": "Null Server stehen.", "start_s": 0.3, "dauer_s": 1.6, "aufnahme": "satz-01.wav",
                        "schnitt": [0.01, 1.61], "worte": [["Null", 0.34, 0.8], ["Server", 0.8, 1.3],
                                                           ["stehen.", 1.3, 1.84]]},
                       {"text": "Alles laeuft.", "start_s": 2.2, "dauer_s": 1.16, "aufnahme": "satz-02.wav",
                        "schnitt": [0.01, 1.17], "worte": [["Alles", 2.24, 2.7], ["laeuft.", 2.7, 3.3]]}],
            "schritte": [_schritt(0.0, 1.333, 0.0, 0.0, 0), _schritt(1.1, 1.067, 1.233, 0.233, 0, 2),
                         _schritt(1.833, 2.167, 2.167, 0.333, 1)],
            "bloecke": [{"satz": 0, "text": "NULL SERVER", "start_s": 0.34, "ende_s": 1.3},
                        {"satz": 0, "text": "STEHEN.", "start_s": 1.3, "ende_s": 1.913},
                        {"satz": 1, "text": "ALLES LAEUFT.", "start_s": 2.24, "ende_s": 3.4}],
            "einblendungen": [{"schritt": 0, "text": "NULL", "start_s": 0.34, "ende_s": 1.18},
                              {"schritt": 1, "text": "STEHEN", "start_s": 1.233, "ende_s": 1.913},
                              {"schritt": 2, "text": "ALLES", "start_s": 2.167, "ende_s": 3.4}]}


def test_p3_besteht_am_guten_ablauf(ablauf_gut):
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is True and e["faelle"] == [] and e["schlechtester"] == 0.0
    json.dumps(e)


def test_p3_faellt_durch_wenn_ein_block_ueber_dem_naechsten_bild_steht(ablauf_gut):
    schlecht = json.loads(json.dumps(ablauf_gut)); schlecht["bloecke"][1]["ende_s"] += 0.5
    e = vp.p3(schlecht)
    assert e["bestanden"] is False and len(e["faelle"]) == 1


def test_p3_faellt_durch_wenn_eine_einblendung_ihren_schritt_ueberlebt(ablauf_gut):
    schlecht = json.loads(json.dumps(ablauf_gut)); schlecht["einblendungen"][0]["ende_s"] += 0.5
    assert vp.p3(schlecht)["bestanden"] is False


def test_p3_block_ueber_den_blendenbeginn_des_naechsten_satz_schritts(ablauf_gut):
    # 1,95 liegt vor dem ersten Wort des naechsten Satzes (2,24), aber hinter 1,833 + 0,08
    ablauf_gut["bloecke"][1]["ende_s"] = 1.95
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False and len(e["faelle"]) == 1
    fall = e["faelle"][0]
    assert (fall["art"], fall["nr"], fall["text"], fall["zeit_s"]) == ("block", 1, "STEHEN.", 1.3)
    assert round(fall["wert_s"], 3) == round(1.95 - 1.913, 3) == round(e["schlechtester"], 3)


def test_p3_block_ueber_dem_ersten_wort_des_naechsten_satzes(ablauf_gut):
    ablauf_gut["schritte"] = ablauf_gut["schritte"][:2]          # kein Satz-Schritt mehr, nur das Wort begrenzt
    ablauf_gut["einblendungen"] = ablauf_gut["einblendungen"][:1]
    ablauf_gut["bloecke"][1]["ende_s"] = 2.3
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False and round(e["faelle"][0]["wert_s"], 3) == 0.06


def test_p3_block_vor_dem_ersten_wort_seines_satzes(ablauf_gut):
    ablauf_gut["bloecke"][2]["start_s"] = 2.1
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False and e["faelle"][0]["nr"] == 2 and round(e["faelle"][0]["wert_s"], 3) == 0.14


def test_p3_einblendung_zu_lang_ueber_dem_naechsten_schritt(ablauf_gut):
    ablauf_gut["einblendungen"][1]["ende_s"] = 1.95
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False and len(e["faelle"]) == 1
    assert (e["faelle"][0]["art"], e["faelle"][0]["nr"], e["faelle"][0]["text"]) == ("einblendung", 1, "STEHEN")


def test_p3_rundung_auf_drei_stellen_ist_kein_fehlschlag(ablauf_gut):
    ablauf_gut["bloecke"][1]["ende_s"] = 1.9135              # Grenze 1,833 + 0,08 = 1,913, ein halbes Tausendstel
    ablauf_gut["einblendungen"][0]["ende_s"] = 1.1805
    assert vp.p3(ablauf_gut)["bestanden"] is True
    ablauf_gut["bloecke"][1]["ende_s"] = 1.915
    assert vp.p3(ablauf_gut)["bestanden"] is False


def test_p3_leerer_ablauf_besteht():
    e = vp.p3({"takt": True, "dauer_s": 1.0, "quelle": "erkannt", "saetze": [], "schritte": [], "bloecke": [],
               "einblendungen": []})
    assert e == {"bestanden": True, "schlechtester": None, "faelle": []}


def test_p3_ein_satz_ein_schritt(ablauf_gut):
    ablauf_gut["saetze"] = ablauf_gut["saetze"][:1]
    ablauf_gut["schritte"] = [_schritt(0.0, 2.0, 0.0, 0.0, 0)]
    ablauf_gut["bloecke"] = [{"satz": 0, "text": "NULL SERVER", "start_s": 0.34, "ende_s": 1.3},
                             {"satz": 0, "text": "STEHEN.", "start_s": 1.3, "ende_s": 1.94}]
    ablauf_gut["einblendungen"] = [{"schritt": 0, "text": "NULL", "start_s": 0.34, "ende_s": 1.94}]
    assert vp.p3(ablauf_gut)["bestanden"] is True


def test_p3_verweis_ausserhalb_des_ablaufs_faellt_ohne_messwert_durch(ablauf_gut):
    ablauf_gut["bloecke"][0]["satz"] = 5
    ablauf_gut["einblendungen"][0]["schritt"] = 7
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False and len(e["faelle"]) == 2
    assert all(f["wert_s"] is None and f["grund"] for f in e["faelle"])


@pytest.mark.parametrize("feld, wert", [("ab_satz", None), ("ab_satz", "1"), ("ab_satz", True), ("start_s", None),
                                        ("start_s", "1.833")])
def test_p3_schritt_ohne_brauchbares_feld_faellt_ohne_messwert_durch(ablauf_gut, feld, wert):
    if wert is None:
        del ablauf_gut["schritte"][2][feld]
    else:
        ablauf_gut["schritte"][2][feld] = wert
    e = vp.p3(ablauf_gut)
    assert e["bestanden"] is False
    schritt = [f for f in e["faelle"] if f["art"] == "schritt"]
    assert len(schritt) == 1 and schritt[0]["nr"] == 2 and schritt[0]["wert_s"] is None and schritt[0]["grund"]
    # die Einblendung auf dem Schritt verweist damit ins Leere
    assert any(f["art"] == "einblendung" and f["nr"] == 2 and f["wert_s"] is None for f in e["faelle"])
    json.dumps(e)


# --- Pruefung am fertigen Video (Aufgabe 12) ----------------------------------------------------------------------

def _szene(ordner, worte, dauer_s):
    """Szenenordner mit einem Satz: Aufnahme mit 0,05 s Stille, 0,9 s Ton, 0,24 s Stille; im Ablauf beginnt der Satz
    nach dem Vorlauf (0,30 s), der Ton 0,04 s spaeter."""
    ordner.mkdir(parents=True)
    (ordner / "satz-01.wav").write_bytes(als_wav(stille(0.05) + ton(0.9) + stille(0.24)))
    ablauf = {"takt": True, "dauer_s": dauer_s, "quelle": "geschaetzt",
              "saetze": [{"text": " ".join(w[0] for w in worte), "start_s": 0.3, "dauer_s": 1.0,
                          "aufnahme": "satz-01.wav", "schnitt": [0.01, 1.01], "worte": worte}],
              "schritte": [], "bloecke": [], "einblendungen": []}
    (ordner / "ablauf.json").write_text(json.dumps(ablauf), encoding="utf-8")
    return ordner


def _probe_ordner(tmp_path, dauer_a=1.633, vorn=0.04):
    """Zwei Szenen und der Ton des Videos, von Hand gebaut. Szene 1 dauert 1,30 s bis zum Ende des Satzes plus den
    Nachlauf (10/30 s); im Video beginnt Szene 2 nach der Formel bei 1,633 - 10/30 - 0,30 = 0,9997 s, ihr Ton also bei
    1,34 s, 0,40 s nach dem Ende des ersten Tons. `vorn`: Stille vor dem ersten Ton im Video."""
    probe = tmp_path / "probe"
    a = _szene(probe / "szene-01", [["Eins", 0.34, 0.79], ["zwei.", 0.79, 1.24]], dauer_a)
    b = _szene(probe / "szene-02", [["Drei", 0.34, 0.79], ["vier.", 0.79, 1.24]], 2.3)
    (probe / "video.wav").write_bytes(als_wav(stille(vorn) + ton(0.9) + stille(0.40) + ton(0.9) + stille(1.06)))
    return probe, [a, b]


def test_video_pruefen_besteht_mit_der_lage_aus_den_ablaeufen(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["bestanden"] is True and set(e) == {"p1", "p2", "p3", "p4", "bestanden"}
    assert round(e["p4"]["schlechtester"], 2) == 0.40 and e["p1"]["schlechtester"] < 0.01
    json.dumps(e)


@pytest.mark.parametrize("dauer_a, vorn", [(1.433, 0.04),     # Szene 1 laut Ablauf 0,2 s kuerzer als im Video
                                           (1.633, 0.34)])    # der Vorlauf ist im Video nicht abgeschnitten
def test_video_pruefen_faellt_durch_wenn_die_lage_nicht_stimmt(tmp_path, dauer_a, vorn):
    probe, szenen = _probe_ordner(tmp_path, dauer_a, vorn)
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["bestanden"] is False and e["p1"]["bestanden"] is False


def test_video_pruefen_nennt_die_szene_und_den_satz_eines_falls(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    a = json.loads((szenen[1] / "ablauf.json").read_text(encoding="utf-8"))
    a["saetze"][0]["schnitt"] = [0.01, 0.80]               # 0,15 s Sprache hinter dem Schnitt
    (szenen[1] / "ablauf.json").write_text(json.dumps(a), encoding="utf-8")
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["bestanden"] is False and e["p2"]["bestanden"] is False
    assert [(f["szene"], f["satz"]) for f in e["p2"]["faelle"]] == [(2, 1)]


def test_video_pruefen_ohne_aufnahme_faellt_p2_ohne_messwert_durch(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    (szenen[0] / "satz-01.wav").unlink()
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["p2"]["bestanden"] is False and e["p2"]["faelle"][0]["wert_s"] is None and e["p2"]["faelle"][0]["grund"]


# --- Schlusswelle D5: ohne Messwert besteht die Pruefung nicht --------------------------------------------------------

def test_video_pruefen_ohne_szenen_besteht_nicht(tmp_path):
    probe, _ = _probe_ordner(tmp_path)
    e = vp.video_pruefen(probe / "video.wav", [])
    assert e["bestanden"] is False and e["grund"]
    json.dumps(e)


def test_szene_mit_saetzen_ohne_gemessenen_wortanfang_faellt_an_p1_durch(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    a = json.loads((szenen[1] / "ablauf.json").read_text(encoding="utf-8"))
    a["saetze"][0]["worte"] = []                                 # der Satz traegt keine Wort-Zeiten
    (szenen[1] / "ablauf.json").write_text(json.dumps(a), encoding="utf-8")
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["p1"]["schlechtester"] is not None                  # Szene 1 ist gemessen, das reicht nicht
    assert e["bestanden"] is False and e["p1"]["bestanden"] is False
    fall = [f for f in e["p1"]["faelle"] if f.get("szene") == 2]
    assert len(fall) == 1 and fall[0]["wert_s"] is None and fall[0]["grund"]


def test_szene_mit_saetzen_ohne_gemessenes_satzende_faellt_an_p2_durch(tmp_path, monkeypatch):
    probe, szenen = _probe_ordner(tmp_path)
    echt = vp._p2_satz
    monkeypatch.setattr(vp, "_p2_satz", lambda o, s: {"bestanden": True, "schlechtester": None, "faelle": []}
                        if o == szenen[0] else echt(o, s))
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["bestanden"] is False and e["p2"]["bestanden"] is False
    assert [(f["szene"], f["wert_s"]) for f in e["p2"]["faelle"]] == [(1, None)]


def test_ohne_jeden_satz_besteht_weder_p1_noch_p2(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    for o in szenen:
        a = json.loads((o / "ablauf.json").read_text(encoding="utf-8"))
        a["saetze"] = []
        (o / "ablauf.json").write_text(json.dumps(a), encoding="utf-8")
    e = vp.video_pruefen(probe / "video.wav", szenen)
    assert e["bestanden"] is False and e["p1"]["bestanden"] is False and e["p2"]["bestanden"] is False
    assert e["p1"]["faelle"][0]["grund"] and e["p2"]["faelle"][0]["grund"]


def test_p3_und_p4_ohne_messwert_bestehen_und_melden_nicht_gemessen(tmp_path):
    probe, szenen = _probe_ordner(tmp_path)
    e = vp.video_pruefen(probe / "video.wav", szenen[:1])         # ein Satz: keine Luecke; ohne Bloecke: kein P3
    assert e["bestanden"] is True
    for k in ("p3", "p4"):
        assert e[k]["bestanden"] is True and e[k]["schlechtester"] is None and e[k]["nicht_gemessen"] is True
    for k in ("p1", "p2"):
        assert "nicht_gemessen" not in e[k]
    zwei = vp.video_pruefen(probe / "video.wav", szenen)
    assert "nicht_gemessen" not in zwei["p4"] and zwei["p3"]["nicht_gemessen"] is True


def test_modulaufruf_gibt_json_aus_und_endet_mit_0_oder_1(tmp_path, capsys):
    probe, _ = _probe_ordner(tmp_path)
    assert vp.main([str(probe)]) == 0
    assert json.loads(capsys.readouterr().out)["bestanden"] is True
    probe2, _ = _probe_ordner(tmp_path / "zwei", 1.433)
    assert vp.main([str(probe2)]) == 1
    assert json.loads(capsys.readouterr().out)["bestanden"] is False


def test_modulaufruf_ohne_probe_endet_mit_1(tmp_path, capsys):
    assert vp.main([str(tmp_path / "fehlt")]) == 1
    assert str(tmp_path) not in capsys.readouterr().out

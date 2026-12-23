"""Video-Takt: Zuschnitt eines gesprochenen Satzes an der Lautstaerke, mit festen Raendern und weichen Kanten."""
from array import array

import pytest

from spaces.marketing.workers import video_takt as vt
from spaces.marketing.workers.tests.ton_helfer import stille, ton

R = 24000


def test_pegel_je_zehn_millisekunden():
    p = vt.pegel(stille(0.05) + ton(0.10), R)
    assert len(p) == 15 and max(p[:5]) == 0 and min(p[5:]) > 5000


def test_zuschnitt_laesst_genau_die_raender():
    z = vt.zuschneiden(stille(0.30) + ton(1.00) + stille(0.50), R)
    assert round(z.ab_s, 2) == 0.26 and round(z.bis_s, 2) == 1.36
    assert round(len(z.daten) / 2 / R, 2) == 1.10


def test_zuschnitt_fuellt_fehlenden_rand_mit_stille():
    z = vt.zuschneiden(ton(1.00), R)                      # Aufnahme ohne Rand
    assert z.ab_s == 0.0 and round(z.bis_s, 2) == 1.00
    assert round(len(z.daten) / 2 / R, 2) == 1.10         # trotzdem 0,04 davor und 0,06 danach


def test_leises_ausklingen_bleibt_drin():
    # Ausklang bei 2 Prozent der lauten Sprache liegt ueber der Ausklang-Schwelle (1,2 Prozent)
    z = vt.zuschneiden(ton(1.00) + ton(0.20, pegel=160) + stille(0.50), R)
    assert round(z.bis_s, 2) == 1.26


def test_kanten_sind_geblendet():
    # Aufnahme ohne Rand: Die Kanten des Tonstuecks liegen mitten im Ton, nur die Blende macht sie leise.
    roh = array("h", ton(1.00))
    s = array("h", vt.zuschneiden(ton(1.00), R).daten)
    vor, m = round(vt.RAND_VOR_S * R), round(vt.TONBLENDE_S * R)   # 960 Samples Stille davor, 288 Samples Blende
    stueck = s[vor:vor + len(roh)]
    assert not any(s[:vor]) and not any(s[vor + len(roh):])
    # linear ansteigend am Anfang, linear abfallend am Ende, dazwischen unveraendert
    assert list(stueck[:m]) == [round(roh[k] * k / m) for k in range(m)]
    assert list(stueck[-m:]) == [round(roh[len(roh) - m + j] * (m - 1 - j) / m) for j in range(m)]
    assert stueck[m:-m] == roh[m:-m]
    # ohne Blende laege an beiden Kanten voller Ton an (Probe, dass der Fall die Blende wirklich braucht)
    assert max(abs(x) for x in roh[:m]) > 4000 and max(abs(x) for x in roh[-m:]) > 4000


# eigene Namen: aus den Bytes gebaute Test-Namen sprengen unter Windows die Laenge einer Umgebungsvariable
@pytest.mark.parametrize("daten", [b"", stille(1.0), ton(1.0, pegel=40)], ids=["leer", "stille", "zu_leise"])
def test_ohne_sprache_taktfehler(daten):
    with pytest.raises(vt.TaktFehler):
        vt.zuschneiden(daten, R)


def test_vorlauf_und_nachlauf_ergeben_die_luft_des_musters():
    assert round(vt.RAND_NACH_S + vt.ATEMPAUSE_S + vt.RAND_VOR_S, 2) == 0.40
    assert round(vt.VORLAUF_S * vt.FPS) == 9 and round(vt.NACHLAUF_S * vt.FPS) == 10


# --- Nachrunde N1: leises Ausklingen hinter dem Satz -----------------------------------------------------------------

def test_leise_nach_ist_bei_hartem_ende_der_rand():
    from spaces.marketing.workers.tests.ton_helfer import ausklang
    for daten in (stille(0.30) + ton(1.00) + stille(0.50), ton(1.00), stille(0.05) + ton(0.73) + stille(0.24)):
        assert abs(vt.zuschneiden(daten, R).leise_nach_s - vt.RAND_NACH_S) <= vt.ABSCHNITT_S + 1e-9
    z = vt.zuschneiden(stille(0.05) + ton(1.0) + ausklang(0.15, 0.02) + stille(0.24), R)
    assert abs(z.leise_nach_s - (0.15 + vt.RAND_NACH_S)) <= vt.ABSCHNITT_S + 1e-9


def test_pause_min_ist_wahre_stille_unter_der_atempause():
    assert 0 < vt.PAUSE_MIN_S == 0.15 < vt.ATEMPAUSE_S

"""Herkunft "gesprochen_belegt": Nachweis des Sprachdienstes (core/desktop_sprache.py)."""
from __future__ import annotations

import pytest

from core import desktop_sprache
from core.desktop_freigabe import (
    FREI, GESPROCHEN, NUR_GETIPPT, RUECKFRAGE, ZUGELASSEN, app_start_erlaubt, desktop_herkunft,
)
from core.desktop_sprache import (
    KOPF_SPRACHE, SCHLUESSEL_NAME, gesprochen_pruefen, lese_zeichen, lesen_pruefen, sprach_zeichen,
)
from core.desktop_tagesrest import eingabe_zeichen

K = "k" * 32
ZEIT = 1_700_000_000
SATZ = "Öffne den Editor"
FEST = "845ea770ea1b7dc6bfd123a8f006b11fa27ac2495511e00baf909146e0973bfe"
U = {"VIBEMIND_SPRACHE_SCHLUESSEL": K}

STRENG = [{RUECKFRAGE: "1"}, {NUR_GETIPPT: "1"}, {RUECKFRAGE: "1", NUR_GETIPPT: "1"}]
KEIN_ZEICHEN = [None, 5, "", "abc", f"{ZEIT}.", f"²{ZEIT}.abc", f"{ZEIT}.ü"]


@pytest.fixture(autouse=True)
def _nichts_verbraucht(monkeypatch):
    monkeypatch.setattr(desktop_sprache, "_VERBRAUCHT", {})


def test_die_namen_stehen_fest():
    assert KOPF_SPRACHE == "X-Vibemind-Sprache"
    assert SCHLUESSEL_NAME == "VIBEMIND_SPRACHE_SCHLUESSEL"
    assert GESPROCHEN == "gesprochen_belegt"


def test_das_zeichen_ist_festgeschrieben():        # derselbe Wert steht im Test des Sprachdienstes
    assert sprach_zeichen(K, SATZ, ZEIT) == f"{ZEIT}.{FEST}"


def test_ein_gueltiges_zeichen_gilt_genau_einmal():
    z = sprach_zeichen(K, SATZ, ZEIT)
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 5) == GESPROCHEN
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 6) is None


def test_auch_am_anderen_ende_des_fensters_gilt_es_kein_zweites_mal():
    """Aufgeräumt wird erst, wenn das Zeichen ohnehin abgelaufen ist."""
    z = sprach_zeichen(K, SATZ, ZEIT)
    anderes = sprach_zeichen(K, "Hol Chrome nach vorn", ZEIT + 60)
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT - 60) == GESPROCHEN
    assert gesprochen_pruefen("Hol Chrome nach vorn", anderes, umgebung=U, jetzt_ts=ZEIT + 60) == GESPROCHEN
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 60) is None


def test_abgelaufene_zeichen_werden_aufgeraeumt():
    alt, neu = sprach_zeichen(K, SATZ, ZEIT), sprach_zeichen(K, SATZ, ZEIT + 200)
    assert gesprochen_pruefen(SATZ, alt, umgebung=U, jetzt_ts=ZEIT) == GESPROCHEN
    assert gesprochen_pruefen(SATZ, neu, umgebung=U, jetzt_ts=ZEIT + 200) == GESPROCHEN
    assert list(desktop_sprache._VERBRAUCHT) == [neu]


def test_ein_abgelehntes_zeichen_verbraucht_nichts():
    z = sprach_zeichen(K, SATZ, ZEIT)
    assert gesprochen_pruefen("Lösche alles", z, umgebung=U, jetzt_ts=ZEIT) is None
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 61) is None
    assert gesprochen_pruefen(SATZ, z, umgebung={}, jetzt_ts=ZEIT) is None
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT) == GESPROCHEN


@pytest.mark.parametrize("versatz", [61, -61])
def test_ausserhalb_des_fensters_gilt_nichts(versatz):
    z = sprach_zeichen(K, SATZ, ZEIT)
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + versatz) is None
    assert lesen_pruefen(lese_zeichen(K, ZEIT), umgebung=U, jetzt_ts=ZEIT + versatz) is False


def test_ohne_brauchbaren_schluessel_gilt_nichts(tmp_path):
    kurz = "k" * 31
    for schluessel, umgebung in (
        (kurz, {SCHLUESSEL_NAME: kurz}),
        (K, {}),
        ("", {}),
        # eine genannte, aber fehlende Datei weicht nie auf die Umgebung aus
        (K, {SCHLUESSEL_NAME: K, f"{SCHLUESSEL_NAME}_FILE": str(tmp_path / "fehlt")}),
    ):
        z = sprach_zeichen(schluessel, SATZ, ZEIT)
        assert gesprochen_pruefen(SATZ, z, umgebung=umgebung, jetzt_ts=ZEIT) is None
        assert lesen_pruefen(lese_zeichen(schluessel, ZEIT), umgebung=umgebung, jetzt_ts=ZEIT) is False


def test_eine_schluesseldatei_in_utf16_zaehlt_als_kein_schluessel(tmp_path, caplog):
    """So schreibt sie ``Out-File`` in der alten PowerShell. Ein Fehler daraus wäre eine 500."""
    datei = tmp_path / "schluessel"
    datei.write_text(K, encoding="utf-16")
    umgebung = {SCHLUESSEL_NAME: K, f"{SCHLUESSEL_NAME}_FILE": str(datei)}
    assert gesprochen_pruefen(SATZ, sprach_zeichen(K, SATZ, ZEIT), umgebung=umgebung, jetzt_ts=ZEIT) is None
    assert lesen_pruefen(lese_zeichen(K, ZEIT), umgebung=umgebung, jetzt_ts=ZEIT) is False
    assert "UTF-8" in caplog.text and K not in caplog.text and str(datei) not in caplog.text


def test_ein_zeichen_der_app_gilt_nicht_als_gesprochen():
    z = eingabe_zeichen(K, SATZ, ZEIT)
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT) is None


@pytest.mark.parametrize("zeichen", KEIN_ZEICHEN)
def test_was_kein_zeichen_ist_wird_abgelehnt_und_wirft_nicht(zeichen):
    assert gesprochen_pruefen(SATZ, zeichen, umgebung=U, jetzt_ts=ZEIT) is None
    assert lesen_pruefen(zeichen, umgebung=U, jetzt_ts=ZEIT) is False


def test_ein_satz_mit_einzelnem_surrogat_ist_nie_belegt_und_wirft_nicht():
    assert gesprochen_pruefen("Öffne \ud800", f"{ZEIT}.{FEST}", umgebung=U, jetzt_ts=ZEIT) is None


def test_ein_leerer_satz_ist_nie_belegt():
    assert gesprochen_pruefen("", sprach_zeichen(K, "", ZEIT), umgebung=U, jetzt_ts=ZEIT) is None


def test_das_lesezeichen_ist_festgeschrieben_und_kein_auftrag():
    z = lese_zeichen(K, ZEIT)
    assert z == f"{ZEIT}.376ec45c3dd4aa0b76900cda052f4f0f3ca52f75e1b3b2d8c512336662d0ab99"
    assert lesen_pruefen(z, umgebung=U, jetzt_ts=ZEIT) and lesen_pruefen(z, umgebung=U, jetzt_ts=ZEIT)
    assert gesprochen_pruefen("bericht", z, umgebung=U, jetzt_ts=ZEIT) is None


def test_ein_auftragszeichen_ist_kein_lesezeichen():
    assert lesen_pruefen(sprach_zeichen(K, "bericht", ZEIT), umgebung=U, jetzt_ts=ZEIT) is False


@pytest.mark.parametrize("umgebung", STRENG)
def test_die_belegte_herkunft_kommt_durch_die_strengen_schalter(umgebung):
    assert desktop_herkunft(GESPROCHEN, umgebung) == GESPROCHEN
    assert GESPROCHEN in ZUGELASSEN


@pytest.mark.parametrize("umgebung", [{}, *STRENG])
def test_von_aussen_hilft_auch_der_nachweis_nicht(umgebung):
    assert desktop_herkunft(GESPROCHEN, umgebung, kanal={"art": "telegram"}) is None


@pytest.mark.parametrize("umgebung", STRENG)
def test_die_unbelegte_angabe_gesprochen_bleibt_gesperrt(umgebung):
    assert desktop_herkunft("gesprochen", umgebung) is None
    assert desktop_herkunft("gesprochen", {}) == FREI
    assert "gesprochen" not in ZUGELASSEN


def test_der_feste_app_start_bleibt_den_getippten_saetzen_vorbehalten():
    assert app_start_erlaubt(GESPROCHEN, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}) is False

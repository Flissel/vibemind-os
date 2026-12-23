"""Auftragsablage: Stand-Uebergaenge, ein offener Auftrag je Herkunft, Reihenfolge."""
from __future__ import annotations

import threading

import pytest

from spaces.entwurf.ablage import STAENDE, Ablage
from spaces.entwurf.pfade import KENNUNG


class Uhr:
    def __init__(self, jetzt: float = 1000.0) -> None:
        self.jetzt = jetzt

    def __call__(self) -> float:
        return self.jetzt


@pytest.fixture
def uhr():
    return Uhr()


@pytest.fixture
def ablage(tmp_path, uhr):
    return Ablage(tmp_path / "daten", uhr)


def bestellen(ablage, herkunft="idee-1", titel="Stadtfest"):
    return ablage.anlegen(titel, "Eine Seite zum Stadtfest", "", "ideen", herkunft)


def im_stand(ablage, stand, herkunft="idee-1"):
    kennung = bestellen(ablage, herkunft)[0].kennung
    if stand != "wartet":
        assert ablage.beginnen(kennung)
    if stand in ("fertig", "fehler"):
        assert ablage.beenden(kennung, stand)
    if stand == "abgebrochen":
        assert ablage.abbrechen(kennung)
    assert ablage.hole(kennung).stand == stand
    return kennung


def test_staende():
    assert STAENDE == ("wartet", "baut", "fertig", "fehler", "abgebrochen")


def test_anlegen(ablage):
    auftrag, neu = ablage.anlegen("Stadtfest", "Text", "beispiel", "rowboat", "konzept/fest.md")
    assert neu is True
    assert KENNUNG.fullmatch(auftrag.kennung)
    assert (auftrag.titel, auftrag.beschreibung, auftrag.marke) == ("Stadtfest", "Text", "beispiel")
    assert (auftrag.herkunft_art, auftrag.herkunft_kennung) == ("rowboat", "konzept/fest.md")
    assert (auftrag.stand, auftrag.fassung, auftrag.fehler) == ("wartet", 0, "")
    assert (auftrag.projekt_id, auftrag.lauf_id, auftrag.vermerke) == ("", "", ())
    assert auftrag.ohne_marke is False
    assert auftrag.lauf_offen is False
    assert auftrag.gezaehlt is False
    assert auftrag.gebucht is False
    assert (auftrag.erstellt, auftrag.gestartet, auftrag.beendet) == (1000.0, None, None)
    assert ablage.hole(auftrag.kennung) == auftrag


@pytest.mark.parametrize("stand", ["wartet", "baut"])
def test_offene_herkunft_liefert_denselben_auftrag(ablage, stand):
    kennung = im_stand(ablage, stand)
    auftrag, neu = bestellen(ablage, titel="Anderer Titel")
    assert neu is False
    assert auftrag == ablage.hole(kennung)
    assert auftrag.titel == "Stadtfest"


@pytest.mark.parametrize("stand", ["fertig", "fehler", "abgebrochen"])
def test_beendete_herkunft_wird_neu_bestellt(ablage, stand):
    kennung = im_stand(ablage, stand)
    auftrag, neu = bestellen(ablage)
    assert neu is True
    assert auftrag.kennung != kennung
    assert ablage.hole(kennung).stand == stand


def test_gleiche_kennung_anderer_art_ist_andere_herkunft(ablage):
    erster, _ = ablage.anlegen("A", "x", "", "ideen", "1")
    zweiter, neu = ablage.anlegen("A", "x", "", "rowboat", "1")
    assert neu is True
    assert zweiter.kennung != erster.kennung


def test_gleichzeitige_bestellungen_ergeben_einen_auftrag(ablage):
    anzahl = 8
    schranke = threading.Barrier(anzahl)
    ergebnisse, fehler = [], []

    def lauf():
        try:
            schranke.wait(timeout=10)
            ergebnisse.append(bestellen(ablage))
        except Exception as e:
            fehler.append(e)

    faeden = [threading.Thread(target=lauf) for _ in range(anzahl)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(timeout=30)
    assert fehler == []
    assert len(ergebnisse) == anzahl
    assert len({auftrag.kennung for auftrag, _ in ergebnisse}) == 1
    assert [neu for _, neu in ergebnisse].count(True) == 1


def test_reihenfolge_auch_bei_gleicher_uhrzeit(ablage):
    kennungen = [bestellen(ablage, f"idee-{i}")[0].kennung for i in range(12)]
    gebaut = []
    while (auftrag := ablage.naechster()) is not None:
        gebaut.append(auftrag.kennung)
        assert ablage.beginnen(auftrag.kennung)
    assert gebaut == kennungen


def test_reihenfolge_haengt_nicht_an_der_uhr(ablage, uhr):
    erster = bestellen(ablage, "idee-1")[0]
    uhr.jetzt = 500.0
    bestellen(ablage, "idee-2")
    assert ablage.naechster().kennung == erster.kennung


def test_beginnen_nur_einmal(ablage, uhr):
    kennung = bestellen(ablage)[0].kennung
    uhr.jetzt = 1010.0
    assert ablage.beginnen(kennung) is True
    uhr.jetzt = 1020.0
    assert ablage.beginnen(kennung) is False
    assert ablage.hole(kennung).gestartet == 1010.0


def test_beenden_fertig(ablage, uhr):
    kennung = im_stand(ablage, "baut")
    uhr.jetzt = 1060.0
    assert ablage.beenden(kennung, "fertig", fassung=1) is True
    auftrag = ablage.hole(kennung)
    assert (auftrag.stand, auftrag.fassung, auftrag.fehler, auftrag.beendet) == ("fertig", 1, "", 1060.0)


def test_beenden_mit_fehler_laesst_fassung(ablage):
    kennung = im_stand(ablage, "baut")
    assert ablage.beenden(kennung, "fehler", fehler="Tagesgrenze erreicht") is True
    auftrag = ablage.hole(kennung)
    assert (auftrag.stand, auftrag.fassung, auftrag.fehler) == ("fehler", 0, "Tagesgrenze erreicht")


@pytest.mark.parametrize("stand", ["wartet", "fertig", "fehler", "abgebrochen"])
def test_beenden_nur_aus_baut(ablage, stand):
    kennung = im_stand(ablage, stand)
    vorher = ablage.hole(kennung)
    assert ablage.beenden(kennung, "fertig", fassung=3) is False
    assert ablage.hole(kennung) == vorher


@pytest.mark.parametrize("stand", ["wartet", "baut", "sonst"])
def test_beenden_nur_mit_endstand(ablage, stand):
    kennung = im_stand(ablage, "baut")
    with pytest.raises(ValueError):
        ablage.beenden(kennung, stand)
    assert ablage.hole(kennung).stand == "baut"


def test_abbruch_gewinnt_gegen_fertig(ablage, uhr):
    kennung = im_stand(ablage, "baut")
    uhr.jetzt = 1030.0
    assert ablage.abbrechen(kennung) is True
    uhr.jetzt = 1040.0
    assert ablage.beenden(kennung, "fertig", fassung=1) is False
    auftrag = ablage.hole(kennung)
    assert (auftrag.stand, auftrag.fassung, auftrag.beendet) == ("abgebrochen", 0, 1030.0)


def test_abgebrochener_wartender_wird_nicht_gebaut(ablage):
    kennung = bestellen(ablage)[0].kennung
    assert ablage.abbrechen(kennung) is True
    assert ablage.naechster() is None
    assert ablage.beginnen(kennung) is False


@pytest.mark.parametrize("stand", ["fertig", "fehler", "abgebrochen"])
def test_abbrechen_nach_dem_ende(ablage, stand):
    kennung = im_stand(ablage, stand)
    assert ablage.abbrechen(kennung) is False
    assert ablage.hole(kennung).stand == stand


@pytest.mark.parametrize("kennung", ["../../etc", "", "A" * 16, "a" * 16 + "\n", "a" * 16])
def test_hole_unbekannt(ablage, kennung):
    with pytest.raises(KeyError):
        ablage.hole(kennung)


def test_uebergaenge_bei_unbekannter_kennung(ablage):
    assert ablage.beginnen("a" * 16) is False
    assert ablage.abbrechen("a" * 16) is False
    assert ablage.beenden("a" * 16, "fehler") is False


def test_merken(ablage):
    kennung = im_stand(ablage, "baut")
    ablage.merken(kennung, projekt_id="p1", lauf_id="l1", lauf_offen=True)
    ablage.merken(kennung, gezaehlt=True, ohne_marke=True, vermerke=["Größe weicht ab", "zwei"])
    auftrag = ablage.hole(kennung)
    assert (auftrag.projekt_id, auftrag.lauf_id) == ("p1", "l1")
    assert auftrag.lauf_offen is True
    assert auftrag.gezaehlt is True
    assert auftrag.ohne_marke is True
    assert auftrag.vermerke == ("Größe weicht ab", "zwei")
    assert auftrag.stand == "baut"


@pytest.mark.parametrize("felder", [{"stand": "fertig"}, {"fassung": 2}, {"gebucht": True},
                                    {"lauf_id": "l1", "kennung": "b" * 16}, {"lauf_id = '', stand": "fertig"}])
def test_merken_nimmt_nur_erlaubte_felder(ablage, felder):
    kennung = im_stand(ablage, "baut")
    vorher = ablage.hole(kennung)
    with pytest.raises((TypeError, ValueError)):
        ablage.merken(kennung, **felder)
    assert ablage.hole(kennung) == vorher


def test_merken_bei_unbekannter_kennung(ablage):
    with pytest.raises(KeyError):
        ablage.merken("a" * 16, lauf_offen=False)


def test_unterbrochene_und_offene_laeufe(ablage):
    baut = im_stand(ablage, "baut", "idee-1")
    abgebrochen = im_stand(ablage, "abgebrochen", "idee-2")
    fehler = im_stand(ablage, "fehler", "idee-3")
    im_stand(ablage, "abgebrochen", "idee-4")
    im_stand(ablage, "wartet", "idee-5")
    for kennung in (baut, abgebrochen, fehler):
        ablage.merken(kennung, lauf_id="l", lauf_offen=True)
    assert [a.kennung for a in ablage.unterbrochene()] == [baut]
    assert [a.kennung for a in ablage.offene_laeufe()] == [abgebrochen, fehler]
    ablage.merken(abgebrochen, lauf_offen=False)
    assert [a.kennung for a in ablage.offene_laeufe()] == [fehler]


def test_ungebuchte(ablage):
    baut = im_stand(ablage, "baut", "idee-1")
    beendet = [im_stand(ablage, stand, f"idee-{stand}") for stand in ("fertig", "fehler", "abgebrochen")]
    im_stand(ablage, "abgebrochen", "idee-ohne-lauf")
    for kennung in (baut, *beendet):
        ablage.merken(kennung, gezaehlt=True)
    assert [a.kennung for a in ablage.ungebuchte()] == beendet
    assert ablage.buchung_festhalten(beendet[0]) is True
    assert ablage.hole(beendet[0]).gebucht is True
    assert [a.kennung for a in ablage.ungebuchte()] == beendet[1:]


def test_buchung_nur_einmal_festhalten(ablage):
    kennung = im_stand(ablage, "fehler")
    assert ablage.buchung_festhalten(kennung) is True
    assert ablage.buchung_festhalten(kennung) is False
    assert ablage.buchung_festhalten("a" * 16) is False


def test_neue_ablage_liest_alte_auftraege(tmp_path, uhr):
    daten = tmp_path / "tief" / "daten"
    alt = Ablage(daten, uhr)
    kennung = im_stand(alt, "baut")
    alt.merken(kennung, vermerke=("eins",))
    assert (daten / "auftraege.sqlite").is_file()
    neu = Ablage(daten, uhr)
    assert neu.hole(kennung) == alt.hole(kennung)
    assert neu.hole(kennung).vermerke == ("eins",)
    spaeter = bestellen(neu, "idee-2")[0]
    assert neu.naechster().kennung == spaeter.kennung


def test_daten(ablage, tmp_path):
    assert ablage.daten == tmp_path / "daten"


def test_fassung_ordner(ablage, tmp_path):
    kennung = bestellen(ablage)[0].kennung
    ordner = ablage.fassung_ordner(kennung, 2)
    assert ordner == tmp_path / "daten" / kennung / "fassung-2"
    assert not ordner.exists()


def test_fassung_ordner_bleibt_im_datenordner(ablage):
    with pytest.raises(KeyError):
        ablage.fassung_ordner("../../etc", 1)
    with pytest.raises(ValueError):
        ablage.fassung_ordner("a" * 16, 0)

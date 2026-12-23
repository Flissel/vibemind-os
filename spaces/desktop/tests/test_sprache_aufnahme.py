"""Aufnahme mit nachgebautem Strom. Kein Test öffnet ein Gerät, ``sounddevice`` wird nie wirklich geladen."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest

from spaces.desktop.sprache import aufnahme
from spaces.desktop.sprache.aufnahme import AufnahmeFehler, KeinMikrofon, SounddeviceMikrofon

WURZEL = Path(__file__).resolve().parents[3]


class Strom:
    """Wie ``sounddevice.InputStream``, nur dass der Test die Blöcke liefert."""

    def __init__(self, scheitert: str = "", **angaben) -> None:
        self.scheitert, self.angaben = scheitert, angaben
        self.laeuft = False
        self.geschlossen = 0
        self.letzter_block: list[float] | None = None          # kommt erst beim Anhalten

    def start(self) -> None:
        if self.scheitert == "start":
            raise RuntimeError("Gerät weg")
        self.laeuft = True

    def stop(self, ignore_errors: bool = True) -> None:
        assert not self.geschlossen
        if self.letzter_block is not None:
            self.liefere(self.letzter_block)
        if self.scheitert == "stop" and not ignore_errors:
            raise RuntimeError("Gerät weg")

    def close(self, ignore_errors: bool = True) -> None:
        self.geschlossen += 1
        if self.scheitert == "close" and not ignore_errors:     # sonst verschluckt sounddevice den Fehler
            raise RuntimeError("Gerät weg")

    def liefere(self, werte, status=None) -> None:
        block = numpy.array(werte, dtype="float32").reshape(-1, 1)
        self.angaben["callback"](block, len(block), None, status)
        block[:] = 99                                           # der Speicher gehört dem Gerät und wird neu benutzt


class Geraet:
    """Stellt die Uhr und baut je Aufnahme einen Strom."""

    def __init__(self) -> None:
        self.jetzt = 100.0
        self.scheitert = ""
        self.stroeme: list[Strom] = []

    def __call__(self, **angaben) -> Strom:
        if self.scheitert == "oeffnen":
            raise OSError("kein Gerät")
        self.stroeme.append(Strom(self.scheitert, **angaben))
        return self.stroeme[-1]

    @property
    def strom(self) -> Strom:
        return self.stroeme[-1]


@pytest.fixture
def geraet(monkeypatch) -> Geraet:
    g = Geraet()
    monkeypatch.setattr(aufnahme, "time", SimpleNamespace(monotonic=lambda: g.jetzt))
    return g


@pytest.fixture
def mikrofon(geraet) -> SounddeviceMikrofon:
    return SounddeviceMikrofon(stream_fabrik=geraet)


def nimmt_wieder_auf(mikrofon: SounddeviceMikrofon, geraet: Geraet) -> bool:
    geraet.scheitert = ""
    mikrofon.beginnen()
    geraet.strom.liefere([0.5])
    return mikrofon.beenden().tolist() == [0.5]


def test_die_bloecke_werden_ein_stueck_ton(mikrofon, geraet):
    mikrofon.beginnen()
    assert geraet.strom.laeuft
    geraet.strom.liefere([0.25, 0.5])
    geraet.strom.liefere([-0.5])
    ton = mikrofon.beenden()
    assert (ton.tolist(), ton.dtype, ton.shape) == ([0.25, 0.5, -0.5], numpy.float32, (3,))
    assert geraet.strom.geschlossen == 1


def test_der_letzte_block_kommt_erst_beim_anhalten_und_zaehlt_mit(mikrofon, geraet):
    mikrofon.beginnen()
    geraet.strom.liefere([0.25])
    geraet.strom.letzter_block = [0.5]
    assert mikrofon.beenden().tolist() == [0.25, 0.5]


def test_das_geraet_wird_mit_16_khz_mono_geoeffnet(mikrofon, geraet):
    mikrofon.beginnen()
    angaben = dict(geraet.strom.angaben)
    assert callable(angaben.pop("callback"))
    assert angaben == {"samplerate": 16000, "channels": 1, "dtype": "float32"}
    assert aufnahme.ABTASTRATE == 16000


def test_ohne_fabrik_kommt_der_strom_aus_sounddevice(monkeypatch, geraet):
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(InputStream=geraet))
    assert nimmt_wieder_auf(SounddeviceMikrofon(), geraet)


def test_fehlt_sounddevice_gibt_es_einen_satz(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)       # der Import scheitert
    with pytest.raises(AufnahmeFehler, match="Mikrofon"):
        SounddeviceMikrofon().beginnen()


def test_nach_der_hoechstdauer_wird_nichts_mehr_gespeichert(geraet):
    mikrofon = SounddeviceMikrofon(stream_fabrik=geraet, hoechstens_s=3 / 16000)
    mikrofon.beginnen()
    geraet.strom.liefere([0.1, 0.2])
    geraet.strom.liefere([0.3, 0.4])
    geraet.strom.liefere([0.5])
    assert mikrofon.beenden().tolist() == pytest.approx([0.1, 0.2, 0.3])


def test_die_vorgabe_sind_60_sekunden(mikrofon, geraet):
    mikrofon.beginnen()
    geraet.strom.liefere(numpy.zeros(61 * 16000))
    assert len(mikrofon.beenden()) == 60 * 16000


def test_verwerfen_schliesst_und_vergisst(mikrofon, geraet):
    mikrofon.beginnen()
    geraet.strom.liefere([0.1])
    mikrofon.verwerfen()
    assert geraet.strom.geschlossen == 1
    with pytest.raises(AufnahmeFehler):
        mikrofon.beenden()
    assert nimmt_wieder_auf(mikrofon, geraet)


def test_verwerfen_ohne_aufnahme_tut_nichts(mikrofon):
    mikrofon.verwerfen()


def test_ein_spaeter_block_landet_nicht_in_der_naechsten_aufnahme(mikrofon, geraet):
    mikrofon.beginnen()
    alt = geraet.strom
    alt.liefere([0.1])
    mikrofon.beenden()
    mikrofon.beginnen()
    alt.liefere([0.2])
    geraet.strom.liefere([0.5])
    assert mikrofon.beenden().tolist() == [0.5]


@pytest.mark.parametrize("ende", ["beenden", "verwerfen"])
def test_nach_dem_ende_bleibt_kein_ton_im_speicher(mikrofon, geraet, ende):
    mikrofon.beginnen()
    geraet.strom.liefere([0.1])
    geraet.strom.letzter_block = [0.2]
    getattr(mikrofon, ende)()
    geraet.strom.liefere([0.3])
    assert mikrofon._puffer._bloecke == []


def test_zweimal_beginnen_laesst_keinen_strom_offen(mikrofon, geraet):
    mikrofon.beginnen()
    geraet.strom.liefere([0.1])
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert [s.geschlossen for s in geraet.stroeme] == [1, 1]


@pytest.mark.parametrize("wo, stroeme", [("oeffnen", []), ("start", [1])])
def test_fehler_beim_oeffnen(mikrofon, geraet, wo, stroeme):
    geraet.scheitert = wo
    with pytest.raises(AufnahmeFehler, match="öffnen"):
        mikrofon.beginnen()
    assert [s.geschlossen for s in geraet.stroeme] == stroeme   # halb Geöffnetes bleibt nicht offen
    mikrofon.verwerfen()
    assert nimmt_wieder_auf(mikrofon, geraet)


def bloecke_mit_status(mikrofon: SounddeviceMikrofon, geraet: Geraet, alle: int, gestoert: int) -> None:
    mikrofon.beginnen()
    for nr in range(alle):
        geraet.strom.liefere([0.1], status="input overflow" if nr < gestoert else None)


@pytest.mark.parametrize("alle, gestoert", [(10, 1), (30, 3)])
def test_status_an_hoechstens_jedem_zehnten_block_wird_hingenommen(mikrofon, geraet, alle, gestoert):
    bloecke_mit_status(mikrofon, geraet, alle, gestoert)
    assert len(mikrofon.beenden()) == alle


@pytest.mark.parametrize("alle, gestoert", [(9, 1), (30, 4)])
def test_status_an_mehr_bloecken_verwirft_die_aufnahme(mikrofon, geraet, alle, gestoert):
    bloecke_mit_status(mikrofon, geraet, alle, gestoert)
    with pytest.raises(AufnahmeFehler, match="Lücken"):
        mikrofon.beenden()
    assert geraet.strom.geschlossen == 1
    assert nimmt_wieder_auf(mikrofon, geraet)


@pytest.mark.parametrize("bloecke_nach_s, letzter_block, satz", [
    ((), None, "kein Ton"),                     # gar nichts
    ((0.1,), None, "kein Ton"),                 # verstummt
    ((0.1,), [0.1], "kein Ton"),                # verstummt, erst das Anhalten holt noch einen Rest
    ((0.1, 1.0), None, "kein Ton"),             # Lücke, danach verstummt
    ((0.1, 2.9), None, "Lücken"),               # Lücke in der Mitte
    ((2.9,), None, "Lücken"),                   # der Anfang fehlt
])
def test_ausbleibende_daten(mikrofon, geraet, bloecke_nach_s, letzter_block, satz):
    mikrofon.beginnen()
    geraet.strom.letzter_block = letzter_block
    for nach in bloecke_nach_s:
        geraet.jetzt = 100.0 + nach
        geraet.strom.liefere([0.1])
    geraet.jetzt = 103.0
    with pytest.raises(AufnahmeFehler, match=satz):
        mikrofon.beenden()
    assert geraet.strom.geschlossen == 1
    assert nimmt_wieder_auf(mikrofon, geraet)


def test_langsames_oeffnen_ist_kein_ausbleiben(mikrofon, geraet, monkeypatch):
    def start(strom) -> None:
        geraet.jetzt += 2.0

    monkeypatch.setattr(Strom, "start", start)
    assert nimmt_wieder_auf(mikrofon, geraet)


@pytest.mark.parametrize("wo", ["stop", "close"])
@pytest.mark.parametrize("ende", ["beenden", "verwerfen"])
def test_fehler_beim_anhalten_oder_schliessen(mikrofon, geraet, ende, wo):
    geraet.scheitert = wo
    mikrofon.beginnen()
    geraet.strom.liefere([0.1])
    with pytest.raises(AufnahmeFehler, match="schließen"):
        getattr(mikrofon, ende)()
    assert geraet.strom.geschlossen == 1
    assert nimmt_wieder_auf(mikrofon, geraet)


def test_ist_das_mikrofon_weg_nennt_die_meldung_das_und_nicht_das_schliessen(mikrofon, geraet):
    geraet.scheitert = "stop"
    mikrofon.beginnen()
    geraet.jetzt += 3.0
    with pytest.raises(AufnahmeFehler, match="kein Ton"):
        mikrofon.beenden()
    assert geraet.strom.geschlossen == 1


def test_langsames_anhalten_ist_keine_luecke(mikrofon, geraet, monkeypatch):
    def stop(strom, ignore_errors=True) -> None:
        geraet.jetzt += 2.0
        strom.liefere([0.5])

    monkeypatch.setattr(Strom, "stop", stop)
    mikrofon.beginnen()
    geraet.strom.liefere([0.25])
    assert mikrofon.beenden().tolist() == [0.25, 0.5]


@pytest.mark.parametrize("ende", ["beenden", "verwerfen"])
def test_das_ende_wartet_auf_den_ton_faden_ohne_sich_zu_verklemmen(mikrofon, geraet, monkeypatch, ende):
    """Das echte Anhalten und Schließen wartet, bis der laufende Aufruf im Ton-Faden zurück ist."""
    verklemmt = []

    def warten(strom, ignore_errors=True) -> None:
        faden = threading.Thread(target=strom.liefere, args=([0.9],), daemon=True)
        faden.start()
        faden.join(timeout=2)
        verklemmt.append(faden.is_alive())

    monkeypatch.setattr(Strom, "stop", warten)
    monkeypatch.setattr(Strom, "close", warten)
    mikrofon.beginnen()
    geraet.strom.liefere([0.5])
    getattr(mikrofon, ende)()
    assert verklemmt == [False, False]


# sounddevice kennt nur die Geräte, die beim Initialisieren da waren

class Sounddevice:
    """Wie das Modul: ``_initialize`` liest die Geräteliste, sonst nichts."""

    def __init__(self, geraet: Geraet) -> None:
        self.geraet = geraet
        self.angesteckt = self.bekannt = True
        self.scheitert = ""
        self.neu_gelesen = 0
        self._initialized = 1

    def InputStream(self, **angaben) -> Strom:
        if not self._initialized or not self.bekannt:
            raise RuntimeError("kein Gerät")
        return self.geraet(**angaben)

    def _terminate(self) -> None:
        assert all(s.geschlossen for s in self.geraet.stroeme)
        if self.scheitert == "_terminate" or not self._initialized:
            raise RuntimeError("PortAudio not initialized")
        self._initialized -= 1

    def _initialize(self) -> None:
        if self.scheitert == "_initialize":
            raise RuntimeError("PortAudio")
        self._initialized += 1
        self.neu_gelesen += 1
        self.bekannt = self.angesteckt


@pytest.fixture
def modul(monkeypatch, geraet) -> Sounddevice:
    m = Sounddevice(geraet)
    monkeypatch.setitem(sys.modules, "sounddevice", m)
    return m


def test_ein_spaeter_angestecktes_mikrofon_wird_beim_naechsten_versuch_gefunden(modul, geraet):
    modul.angesteckt = modul.bekannt = False
    mikrofon = SounddeviceMikrofon()
    with pytest.raises(AufnahmeFehler, match="öffnen"):
        mikrofon.beginnen()
    modul.angesteckt = True
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert modul.neu_gelesen == 1                               # nur nach dem Fehlschlag


@pytest.mark.parametrize("ende", ["beenden", "verwerfen"])
def test_nach_einer_verstummten_aufnahme_wird_die_geraeteliste_neu_gelesen(modul, geraet, ende):
    mikrofon = SounddeviceMikrofon()
    mikrofon.beginnen()
    geraet.strom.liefere([0.1])
    geraet.jetzt += 3.0
    if ende == "beenden":
        with pytest.raises(AufnahmeFehler, match="kein Ton"):
            mikrofon.beenden()
    else:
        mikrofon.verwerfen()
    assert modul.neu_gelesen == 0                               # erst beim nächsten Versuch
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert modul.neu_gelesen == 1


def test_antippen_liest_die_geraeteliste_nicht_neu(modul, geraet):
    """Sonst öffnete das Mikrofon nach jedem versehentlichen Antippen langsamer."""
    mikrofon = SounddeviceMikrofon()
    mikrofon.beginnen()
    geraet.jetzt += 0.1
    mikrofon.verwerfen()
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert modul.neu_gelesen == 0


@pytest.mark.parametrize("wo", ["_terminate", "_initialize"])
def test_scheitert_das_neu_lesen_geht_der_naechste_versuch(modul, geraet, wo):
    modul.bekannt = False
    mikrofon = SounddeviceMikrofon()
    with pytest.raises(AufnahmeFehler):
        mikrofon.beginnen()
    modul.scheitert = wo
    for _ in range(2):
        with pytest.raises(AufnahmeFehler, match="öffnen"):
            mikrofon.beginnen()
    modul.scheitert = ""
    assert nimmt_wieder_auf(mikrofon, geraet)
    assert modul._initialized == 1


def test_ohne_schalter_nennt_die_meldung_den_schalter():
    mikrofon = KeinMikrofon()
    with pytest.raises(AufnahmeFehler, match="VIBEMIND_SPRACHE_MIKROFON=1"):
        mikrofon.beginnen()
    with pytest.raises(AufnahmeFehler):
        mikrofon.beenden()
    mikrofon.verwerfen()


def test_kein_modul_oeffnet_beim_import_geraete():
    code = ("import sys; from spaces.desktop.sprache import anzeige, aufnahme, taste; "
            "aufnahme.SounddeviceMikrofon(); anzeige.FensterAnzeige().zeige(anzeige.Meldung('hoert', '')); "
            "print([m for m in ('sounddevice', 'tkinter') if m in sys.modules])")
    lauf = subprocess.run([sys.executable, "-c", code], cwd=WURZEL, capture_output=True, text=True, timeout=60)
    assert (lauf.stdout.strip(), lauf.returncode) == ("[]", 0), lauf.stderr

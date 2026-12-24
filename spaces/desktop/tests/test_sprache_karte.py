"""Erkenner auf der Grafikkarte: Vorrang für andere, Rückfall auf den Prozessor. Kein Test berührt eine echte Karte."""

from __future__ import annotations

import ctypes
import logging
import threading

import pytest

from spaces.desktop.sprache import erkenner as erkenner_modul, karte
from spaces.desktop.sprache.erkenner import KARTE_PAUSE_S, ErkennerFehler, WhisperErkenner
from spaces.desktop.tests.test_sprache_erkenner import TON, Modell, Uhr, abschnitt

VIEL = 9000


class Karte(Modell):
    """Ein Modell auf der Karte. ``verlauf`` hält fest, wann es dort lag; ``bruch`` lässt einen Schritt scheitern.

    ``taub``: So oft kehrt das Freigeben still zurück, ohne etwas zu tun, wie ctranslate2 bei einem noch aktiven Lauf.
    """

    def __init__(self, *abschnitte, bruch=None, **mehr):
        super().__init__(*abschnitte, **mehr)
        self.model_is_loaded, self.taub = True, 0
        self.verlauf, self.bruch, self.model = [], bruch, self

    def _schritt(self, name):
        self.verlauf.append(name)
        if self.bruch == name:
            raise RuntimeError("CUDA failed with error out of memory")

    def load_model(self):
        self._schritt("holen")
        self.model_is_loaded = True

    def unload_model(self, *, to_cpu):
        assert to_cpu is True
        if self.taub:
            self.taub -= 1
            return
        self._schritt("parken")
        self.model_is_loaded = False

    def _lies(self, abschnitte):
        self._schritt("erkennen")
        yield from super()._lies(abschnitte)


class Rechner:
    """Beide Modelle, der freie Speicher der Karte und die Uhr."""

    def __init__(self, geraet="automatisch", *, frei=VIEL, laden=None, bruch=None, modell="small"):
        self.frei, self.laden, self.uhr = frei, laden, Uhr()
        self.prozessor, self.karte = Modell(abschnitt(" Prozessor")), Karte(abschnitt(" Karte"), bruch=bruch)
        self.orte: list[str] = []
        self.erkenner = WhisperErkenner(modell, geraet=geraet, fabrik=self.fabrik, uhr=self.uhr, frei=lambda: self.frei)

    def fabrik(self, *args, **angaben):
        self.orte.append(angaben["device"])
        if angaben["device"] == "cpu":
            return self.prozessor.fabrik(*args, **angaben)
        if self.laden is not None:
            raise self.laden
        return self.karte.fabrik(*args, **angaben)

    def satz(self):
        return self.erkenner.erkenne(TON).text


def test_vorgabe_ist_der_prozessor_und_die_karte_wird_nicht_einmal_gefragt():
    def frage():
        raise AssertionError("nach der Karte gefragt")

    modell = Modell(abschnitt(" Hallo"))
    WhisperErkenner("small", fabrik=modell.fabrik, frei=frage).erkenne(TON)
    assert modell.geladen[0][1]["device"] == "cpu"


@pytest.mark.parametrize("geraet", ["grafikkarte", "automatisch"])
def test_mit_platz_erkennt_die_karte_und_gibt_sie_nach_jedem_satz_frei(geraet):
    r = Rechner(geraet)
    assert [r.satz(), r.satz()] == ["Karte", "Karte"]
    assert r.orte == ["cuda"]                       # einmal geladen, der Prozessor gar nicht
    assert r.karte.geladen == [(("small",), {"device": "cuda", "compute_type": "int8_float16", "local_files_only": True})]
    assert r.karte.verlauf == ["erkennen", "parken", "holen", "erkennen", "parken"]
    assert r.erkenner.stand() == "geladen"


@pytest.mark.parametrize("geraet", ["grafikkarte", "automatisch"])
@pytest.mark.parametrize("frei", [0, 2047, None])
def test_ohne_platz_oder_ohne_karte_erkennt_der_prozessor(geraet, frei):
    r = Rechner(geraet, frei=frei)
    assert r.satz() == "Prozessor" and r.orte == ["cpu"]


def test_ein_groesseres_modell_braucht_mehr_platz():
    assert Rechner(modell="small", frei=2048).satz() == "Karte"
    assert Rechner(modell="large-v3", frei=6143).satz() == "Prozessor"
    assert Rechner(modell="large-v3", frei=6144).satz() == "Karte"


def test_wird_die_karte_knapp_bleibt_das_modell_geparkt_und_kommt_danach_zurueck():
    r = Rechner()
    saetze = [r.satz()]
    r.frei = 500
    saetze += [r.satz(), r.satz()]
    assert r.karte.verlauf == ["erkennen", "parken"]          # der knappen Karte nichts genommen
    r.frei = VIEL
    saetze.append(r.satz())
    assert saetze == ["Karte", "Prozessor", "Prozessor", "Karte"]
    assert r.orte == ["cuda", "cpu"]


@pytest.mark.parametrize("ursache", [RuntimeError("Library cublas64_12.dll is not found"), ValueError("kein CUDA")])
def test_laesst_sich_die_karte_nicht_laden_erkennt_der_prozessor_und_es_ruht_eine_weile(ursache):
    r = Rechner(laden=ursache)
    assert [r.satz(), r.satz()] == ["Prozessor", "Prozessor"]
    assert r.orte == ["cuda", "cpu"]                # der zweite Satz versucht es nicht gleich wieder
    r.laden = None
    r.uhr.jetzt += KARTE_PAUSE_S
    assert r.satz() == "Karte"


@pytest.mark.parametrize("bruch", ["erkennen", "holen"])
def test_bricht_die_karte_mitten_im_satz_weg_geht_er_nicht_verloren(bruch):
    r = Rechner(bruch=bruch)
    saetze = [r.satz(), r.satz()]
    assert saetze[1] == "Prozessor"
    assert saetze[0] == ("Prozessor" if bruch == "erkennen" else "Karte")
    r.karte.bruch = None
    r.uhr.jetzt += KARTE_PAUSE_S
    assert r.satz() == "Karte" and r.orte.count("cuda") == 2       # frisch geladen, nicht das kaputte weiter


def test_laesst_sich_die_karte_nicht_freigeben_gilt_der_satz_trotzdem():
    r = Rechner(bruch="parken")
    assert [r.satz(), r.satz()] == ["Karte", "Prozessor"]


def test_kehrt_das_freigeben_still_zurueck_wird_es_wiederholt(monkeypatch):
    pausen = []
    monkeypatch.setattr(erkenner_modul.time, "sleep", pausen.append)
    r = Rechner()
    r.karte.taub = 3
    assert r.satz() == "Karte" and pausen == [0.02] * 3
    assert r.karte.model_is_loaded is False and r.erkenner._karte is r.karte


def test_bleibt_das_modell_auf_der_karte_liegen_wird_es_verworfen_und_der_satz_gilt(monkeypatch, caplog):
    monkeypatch.setattr(erkenner_modul.time, "sleep", lambda _: None)
    r = Rechner()
    r.karte.taub = 10_000
    assert [r.satz(), r.satz()] == ["Karte", "Prozessor"]
    assert r.erkenner._karte is None and "Fehler auf der Karte" in caplog.text


def test_die_auf_der_karte_verlorene_zeit_steht_im_log(caplog):
    r = Rechner(bruch="erkennen")
    schritt = r.karte._schritt

    def langsam(name):
        r.uhr.jetzt += 15
        schritt(name)

    r.karte._schritt = langsam
    assert r.satz() == "Prozessor" and "nach 15.0 s" in caplog.text


def test_auch_die_zeit_des_ladens_zaehlt_dazu(caplog):
    r = Rechner(laden=RuntimeError("weg"))
    echte = r.erkenner._fabrik

    def langsam(*args, **angaben):
        r.uhr.jetzt += 4
        return echte(*args, **angaben)

    r.erkenner._fabrik = langsam
    assert r.satz() == "Prozessor" and "nach 4.0 s" in caplog.text


def test_fehlt_das_paket_kommt_der_gewohnte_fehler(monkeypatch):
    def fehlt():
        raise ImportError("faster_whisper")

    monkeypatch.setattr(erkenner_modul, "_paket", fehlt)
    for frei in (VIEL, 0, None):
        with pytest.raises(ErkennerFehler, match="nichts nachgeladen"):
            WhisperErkenner("small", geraet="automatisch", frei=lambda: frei).erkenne(TON)


def test_das_paket_wird_geladen_bevor_nach_dem_freien_speicher_gesehen_wird(monkeypatch):
    folge = []
    monkeypatch.setattr(erkenner_modul, "_paket", lambda: folge.append("paket"))
    erkenner = WhisperErkenner("small", geraet="automatisch", frei=lambda: folge.append("frei"))
    assert erkenner._auf_der_karte(TON) is None
    assert folge == ["paket", "frei"]


def test_ist_die_karte_gerade_mit_einem_satz_beschaeftigt_wartet_der_naechste_nicht():
    r, laeuft, weiter = Rechner(), threading.Event(), threading.Event()

    def frei():
        laeuft.set()
        assert weiter.wait(5)
        return VIEL

    r.erkenner._frei = frei
    erster = []
    faden = threading.Thread(target=lambda: erster.append(r.satz()))
    faden.start()
    assert laeuft.wait(5)
    try:
        assert r.satz() == "Prozessor"
    finally:
        weiter.set()
        faden.join(5)
    assert erster == ["Karte"]


def test_scheitern_beide_kommt_der_gewohnte_fehler():
    def fehlt(*_, **__):
        raise RuntimeError("weg")

    erkenner = WhisperErkenner("small", geraet="grafikkarte", fabrik=fehlt, frei=lambda: VIEL)
    with pytest.raises(ErkennerFehler, match="nichts nachgeladen"):
        erkenner.erkenne(TON)
    assert erkenner.stand() == "fehlt"


def test_das_log_nennt_ort_und_grund_aber_den_grund_nicht_bei_jedem_satz(caplog):
    r = Rechner(frei=500)
    with caplog.at_level(logging.INFO, "desktop.sprache.erkenner"):
        r.satz()
        r.satz()
        r.frei = VIEL
        r.satz()
        r.frei = 400
        r.satz()
    saetze = [z.getMessage() for z in caplog.records if z.getMessage().startswith("Erkannt")]
    assert [s.split("ort=")[1].split()[0] for s in saetze] == ["prozessor", "prozessor", "karte", "prozessor"]
    gruende = [z for z in caplog.records if "Prozessor" in z.getMessage() and z.levelno == logging.WARNING]
    assert len(gruende) == 2 and "2048 MiB" in gruende[0].getMessage()


@pytest.mark.parametrize("geraet, stufe", [("grafikkarte", logging.WARNING), ("automatisch", logging.INFO)])
def test_ohne_karte_warnt_nur_wer_sie_ausdruecklich_verlangt(caplog, geraet, stufe):
    with caplog.at_level(logging.INFO, "desktop.sprache.erkenner"):
        Rechner(geraet, frei=None).satz()
    assert [z.levelno for z in caplog.records if "keine Karte" in z.getMessage()] == [stufe]


def test_ein_fehler_der_karte_steht_mit_seiner_art_im_log_und_ohne_seinen_text(caplog):
    Rechner(laden=RuntimeError("geheimer Ordner")).satz()
    assert "RuntimeError" in caplog.text and "geheim" not in caplog.text


# --- freier Speicher ------------------------------------------------------------------------


class Nvml:
    def __init__(self, *, init=0, griff=0, info=0, frei=3 * 2**30):
        self.codes, self.frei, self.inits = (init, griff, info), frei, 0

    def nvmlInit_v2(self):
        self.inits += 1
        return self.codes[0]

    def nvmlDeviceGetHandleByIndex_v2(self, nummer, griff):
        assert nummer == 0
        return self.codes[1]

    def nvmlDeviceGetMemoryInfo(self, griff, speicher):
        ctypes.cast(speicher, ctypes.POINTER(ctypes.c_ulonglong))[1] = self.frei
        return self.codes[2]


@pytest.fixture
def treiber(monkeypatch):
    def setze(nvml):
        def oeffne():
            if isinstance(nvml, Exception):
                raise nvml
            return nvml
        monkeypatch.setattr(karte, "_oeffne", oeffne)
        monkeypatch.setattr(karte, "_nvml", None)
        return nvml
    return setze


def test_freier_speicher_in_mib_und_der_treiber_wird_einmal_geoeffnet(treiber):
    nvml = treiber(Nvml())
    assert (karte.frei_mib(), karte.frei_mib(), nvml.inits) == (3072, 3072, 1)


@pytest.mark.parametrize("nvml", [OSError("nvml.dll"), AttributeError("nvmlInit_v2"), Nvml(init=1), Nvml(griff=1),
                                  Nvml(info=1)])
def test_ohne_treiber_oder_karte_ist_der_speicher_unbekannt(treiber, nvml):
    treiber(nvml)
    assert karte.frei_mib() is None

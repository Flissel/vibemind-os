"""Die ganze Kette: Taste, Ton, Satz, Übergabe, Leitstelle, Plan-Ausführer, Schleife, Buch, Bericht, Anzeige.

Attrappen stehen nur an den Rändern: Mikrofon und Erkenner vorn, Agent, OpenFang und Maus-Dienst hinten.
Dazwischen läuft der wirkliche Code beider Seiten, im Trockenlauf und mit beiden strengen Schaltern.
"""
from __future__ import annotations

import sys
import threading

import numpy
import pytest

from core.desktop_leitstelle import leitstelle
from test_desktop_leitstelle_weg import (  # noqa: F401 - Vorrichtungen
    AUFTRAG, SPRACHE, brain, buecher, j, openfang, pe, streng, umgebung, warte_bis,
    _kein_test_leert_einen_echten_verlauf,
)
from test_desktop_schleife import ROOT, Aufbau

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))      # hinten: Vorn könnte ein Ordner der Wurzel einen des Gehirns verdecken

from spaces.desktop.sprache.ablauf import ABGELEHNT, Ablauf  # noqa: E402
from spaces.desktop.sprache.anzeige import StilleAnzeige  # noqa: E402
from spaces.desktop.sprache.erkenner import Erkannt  # noqa: E402
from spaces.desktop.sprache.uebergabe import Klient  # noqa: E402

ADRESSE = "http://127.0.0.1:5000"


@pytest.fixture
def echt(tmp_path, monkeypatch):
    """Die übernommenen Vorrichtungen verlangen den Aufbau unter diesem Namen; hier ist es der Trockenlauf."""
    return Aufbau(tmp_path, monkeypatch, ausfuehren=False)


class Mikrofon:
    def beginnen(self) -> None:
        pass

    def beenden(self) -> numpy.ndarray:
        return numpy.zeros(16000, dtype="float32")

    def verwerfen(self) -> None:
        pass


class Erkenner:
    def erkenne(self, ton) -> Erkannt:
        assert len(ton) == 16000
        return Erkannt(AUFTRAG, "de", -0.2, 0.0)

    def stand(self) -> str:
        return "geladen"


class Anzeige(StilleAnzeige):
    def __init__(self) -> None:
        super().__init__()
        self.verlauf = []

    def zeige(self, m) -> None:
        super().zeige(m)
        self.verlauf.append((m.art, m.text))


@pytest.fixture
def sprachdienst(brain):  # noqa: F811
    """Baut den Ablauf mit echtem Klienten; dessen Anfragen gehen ohne Netz an den echten Router."""
    offen = []

    def bauen(schluessel):
        def senden(methode, url, koerper, koepfe, zeit_s):
            antwort = brain.request(methode, url, content=koerper, headers=koepfe)
            return antwort.status_code, antwort.content

        anzeige = Anzeige()
        offen.append(Ablauf(erkenner=Erkenner(), mikrofon=Mikrofon(), klient=Klient(ADRESSE, schluessel, senden=senden),
                            zeige=anzeige.zeige, bedenkzeit_s=0.0, abfrage_s=0.02,
                            not_aus=lambda: pytest.fail("Not-Aus")))
        return offen[-1], anzeige

    yield bauen
    for ablauf in offen:
        ablauf.schliessen()
    assert not [f for f in threading.enumerate() if f.name.startswith("sprache-")]


def test_vom_tastendruck_bis_zum_bericht(sprachdienst, echt, openfang, monkeypatch, caplog):  # noqa: F811
    streng(monkeypatch)
    openfang.agent_antworten = [j(aktion="click", x=100, y=200, ziel="Editor", warum="öffnen"),
                                j(aktion="fertig", ergebnis="Editor ist offen.")]
    ablauf, anzeige = sprachdienst(SPRACHE)
    ablauf.druck()
    ablauf.los()
    warte_bis(lambda: anzeige.letzte.art == "bericht")
    assert anzeige.verlauf[:3] == [("hoert", ""), ("erkennt", ""), ("verstanden", AUFTRAG)]
    assert anzeige.letzte.text.startswith("Trockenlauf, nichts ausgeführt")
    warte_bis(lambda: not ablauf.offen())
    [buch] = buecher(echt)
    assert (buch["aufgabe"], buch["zustand"], buch["trocken"]) == (AUFTRAG, "fertig", True)
    assert [(s["art"], s["echt"]) for s in buch["schritte"]] == [("click", False)]
    assert echt.dienst_aufrufe == []                        # gebucht, aber nirgends geklickt
    assert AUFTRAG not in "".join(z.getMessage() for z in caplog.records if z.name.startswith("desktop.sprache"))


def test_mit_falschem_schluessel_nennt_die_anzeige_den_grund(sprachdienst, echt, openfang, monkeypatch):  # noqa: F811
    streng(monkeypatch)
    ablauf, anzeige = sprachdienst("ein-anderer-erfundener-schluessel-0123456789")
    ablauf.druck()
    ablauf.los()
    warte_bis(lambda: anzeige.letzte.art == "fehler")
    assert anzeige.letzte.text == ABGELEHNT["nicht_belegt"]
    warte_bis(lambda: not ablauf.offen())
    assert buecher(echt) == [] and openfang.werkzeuge == [] and echt.dienst_aufrufe == []
    assert leitstelle().bericht()["offen"] == leitstelle().bericht()["beendet"] == 0

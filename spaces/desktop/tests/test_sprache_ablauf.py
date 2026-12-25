"""Der Weg vom Tastendruck bis zum Bericht, mit Attrappen für Mikrofon, Erkenner, Gehirn, schnelle Spur und Not-Aus.

Die Uhr stellt der Test. Gewartet wird nur auf Fäden, und nie länger als nötig.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import weakref
from dataclasses import replace

import numpy as np
import pytest

from spaces.desktop import aufgaben
from spaces.desktop.sprache import ablauf as modul
from spaces.desktop.sprache import dienst
from spaces.desktop.sprache.ablauf import Ablauf, befehl
from spaces.desktop.sprache.anzeige import Meldung, StilleAnzeige, fenstertext
from spaces.desktop.sprache.aufnahme import AufnahmeFehler
from spaces.desktop.sprache.befehle import Befehl
from spaces.desktop.sprache.einstellungen import laden
from spaces.desktop.sprache.erkenner import Erkannt, ErkennerFehler
from spaces.desktop.sprache.protokoll import Protokoll
from spaces.desktop.sprache.schnell import Ausgang, SchnelleSpur
from spaces.desktop.sprache.uebergabe import LeitstelleSagtNein, LeitstelleWeg

SATZ = "Öffne den Editor"
ZWEITER = "Hol Chrome nach vorn"
ABGEBROCHEN = "Abgebrochen, nichts gestartet."
NOT_AUS = ("Not-Aus gesetzt: Es wird kein Schritt mehr ausgeführt. Zum Weitermachen die Datei STOP im "
           "Aufgaben-Ordner löschen.")
FREMD = "Not-Aus gesetzt, aber das fremde Programm reagiert nicht. Bitte selbst eingreifen."
SELBST = "Anhalten hat nicht geklappt. Bitte selbst eingreifen."
VERGESSEN = "Das Gehirn kennt den Auftrag nicht mehr (neu gestartet?). Ich verfolge ihn nicht weiter."
STUMM = "Das Gehirn antwortet nicht. Ob die Aufgabe noch läuft, weiß ich nicht."
NICHT_NEU = "Der neue Satz wurde nicht gestartet, weil das Anhalten nicht bestätigt ist."
ERSETZT = "Der vorige Satz wurde nicht gestartet."
ANDERE_TASTE = "Aufnahme verworfen: Es kam eine andere Taste dazu."
NICHT_ZU = "Das Mikrofon ließ sich nicht richtig schließen."


def bis(bedingung, was="") -> None:
    ende = time.monotonic() + 5
    while not bedingung():
        assert time.monotonic() < ende, f"kam nicht: {was}"
        time.sleep(0.001)


class Tor:
    """Hält einen Aufruf an, bis der Test ihn durchlässt. Offen, solange niemand ``zu`` ruft."""

    def __init__(self) -> None:
        self.da, self._frei = threading.Event(), threading.Event()
        self._frei.set()

    def zu(self) -> None:
        self.da.clear()
        self._frei.clear()

    def auf(self) -> None:
        self._frei.set()

    def durch(self) -> None:
        self.da.set()
        assert self._frei.wait(10)


class Mikrofon:
    def __init__(self) -> None:
        self.verlauf: list[str] = []
        self.faeden: list[int] = []
        self.fehler: dict[str, Exception] = {}
        self.tore = {"beginnen": Tor(), "beenden": Tor(), "verwerfen": Tor()}
        self.toene: list[weakref.ref] = []

    def _ruf(self, was: str) -> None:
        self.verlauf.append(was)
        self.faeden.append(threading.get_ident())
        self.tore[was].durch()
        if was in self.fehler:
            raise self.fehler.pop(was)

    def beginnen(self) -> None:
        self._ruf("beginnen")

    def beenden(self) -> np.ndarray:
        self._ruf("beenden")
        ton = np.zeros(1600, dtype="float32")
        self.toene.append(weakref.ref(ton))
        return ton

    def verwerfen(self) -> None:
        self._ruf("verwerfen")


class Erkenner:
    def __init__(self) -> None:
        self.saetze: list = []      # je Aufnahme ein Satz, ein Erkannt oder eine Ausnahme
        self.tor = Tor()
        self.gerufen = 0

    def erkenne(self, ton) -> Erkannt:
        self.gerufen += 1
        self.tor.durch()
        was = self.saetze.pop(0)
        if isinstance(was, Exception):
            raise was
        return was if isinstance(was, Erkannt) else Erkannt(was, "de", -0.2, 0.0)

    def stand(self) -> str:
        return "geladen"


def stand(zustand, text=SATZ, platz=None, bericht=None) -> dict:
    return {"id": "x", "zustand": zustand, "platz": platz, "text": text, "task_id": None,
            "fertig": zustand not in ("wartet", "laeuft"), "bericht": bericht}


ANGEHALTEN = {"ok": True, "angehalten": "dt-1", "verworfen": 0, "text": "Angehalten, es folgt kein weiterer Schritt."}
HAENGT = {"ok": False, "angehalten": None, "verworfen": 0, "text": "Das Anhalten hat nicht geklappt.",
          "grund": "reagiert_nicht"}
NICHTS_LIEF = {"ok": True, "angehalten": None, "verworfen": 0, "text": "Es lief keine Desktop-Aufgabe."}


class Klient:
    def __init__(self) -> None:
        self.auftraege: list[str] = []
        self.verlauf: list[str] = []
        self.staende: dict = {}             # Kennung -> Stand, None oder Ausnahme
        self.abgefragt: list[str] = []
        self.auftrag_fehler: Exception | None = None
        self.stopp_antworten: list = []     # leer: angehalten
        self.berichte: list = []
        self.da = True
        self.gefragt = 0                    # wie oft „Bist du da?“ kam
        self.tore = {"auftrag": Tor(), "stopp": Tor()}

    def erreichbar(self) -> bool:
        self.gefragt += 1
        return self.da

    def auftrag(self, text, ausfuehrer=None) -> dict:
        assert ausfuehrer is None
        self.verlauf.append("auftrag")
        self.tore["auftrag"].durch()
        if self.auftrag_fehler is not None:
            raise self.auftrag_fehler
        self.auftraege.append(text)
        kennung = f"da-{len(self.auftraege)}"
        self.staende.setdefault(kennung, stand("laeuft", text))
        self.verlauf.append("angenommen")
        return {"ok": True, "id": kennung, "zustand": "wartet", "platz": 1}

    def stand(self, auftrag_id):
        self.abgefragt.append(auftrag_id)
        return self._gib(self.staende[auftrag_id])

    def stopp(self) -> dict:
        self.verlauf.append("stopp")
        self.tore["stopp"].durch()
        return self._gib(self.stopp_antworten.pop(0) if self.stopp_antworten else ANGEHALTEN)

    def bericht(self) -> dict:
        self.verlauf.append("bericht")
        return self._gib(self.berichte.pop(0))

    @staticmethod
    def _gib(was):
        if isinstance(was, Exception):
            raise was
        return was


class Spur:
    """Steht für ``SchnelleSpur``: Der Test sagt mit ``ende``, wann und wie ein Befehl ausgeht."""

    def __init__(self) -> None:
        self.verlauf: list = []
        self.laufend: list = []         # je Befehl sein ``fertig``
        self.kein_faden = False
        self.geloest = True
        self.tor = Tor()                # hält ``loese_ab`` an
        self.gesperrt = lambda: False   # hält der rufende Faden die Sperre des Ablaufs?

    def beginne(self, befehl, fertig) -> None:
        if self.kein_faden:
            raise RuntimeError("kein Faden")
        self.verlauf.append(befehl)
        self.laufend.append(fertig)

    def ende(self, code="geoeffnet", text="Editor ist offen.", *, art="hinweis", wartezeit_ms=None, nr=0) -> None:
        """Der Ausgang des ältesten Befehls oder des mit dieser Nummer, aus einem eigenen Faden."""
        faden = threading.Thread(target=self.laufend.pop(nr), args=(Ausgang(code, art, text, wartezeit_ms),))
        faden.start()
        faden.join(5)
        assert not faden.is_alive()

    def angehalten(self) -> None:
        self.ende("abgebrochen", "Angehalten.")

    def halte_an(self) -> bool:
        self.verlauf.append("halte_an")
        return bool(self.laufend)

    def loese_ab(self) -> bool:
        assert not self.gesperrt()
        self.verlauf.append("loese_ab")
        self.tor.durch()
        return self.geloest

    def schliessen(self, sekunden) -> None:
        assert not self.gesperrt()
        self.verlauf.append("schliessen")
        while self.laufend:
            self.angehalten()


class Buehne:
    def __init__(self, **angaben) -> None:
        self.jetzt = 1000.0
        self.mikrofon, self.erkenner, self.klient = Mikrofon(), Erkenner(), Klient()
        self.gezeigt: list[Meldung] = []
        self.not_aus_gerufen = 0
        self.not_aus_ergebnis: object = True
        self.ablauf = Ablauf(**{**dict(
            erkenner=self.erkenner, mikrofon=self.mikrofon, klient=self.klient, zeige=self.gezeigt.append,
            bedenkzeit_s=0.0, not_aus=self._not_aus, abfrage_s=0.002, uhr=lambda: self.jetzt), **angaben})
        self.spur = angaben.get("schnell")
        if isinstance(self.spur, Spur):
            self.spur.gesperrt = self.ablauf._sperre._is_owned

    def _not_aus(self):
        self.not_aus_gerufen += 1
        if isinstance(self.not_aus_ergebnis, Exception):
            raise self.not_aus_ergebnis
        return self.not_aus_ergebnis

    @property
    def letzte(self) -> tuple[str, str]:
        meldung = self.ablauf.letzte
        return meldung.art, meldung.text

    def texte(self, art=None) -> list[str]:
        return [m.text for m in self.gezeigt if art in (None, m.art)]

    def arten(self) -> list[str]:
        return [m.art for m in self.gezeigt]

    def sprich(self, satz) -> None:
        self.erkenner.saetze.append(satz)
        self.ablauf.druck()
        self.ablauf.los()

    def bis_zeigt(self, art, text) -> None:
        bis(lambda: self.letzte == (art, text), f"{art}: {text!r}")

    def satz_vorbei(self) -> None:
        bis(lambda: self.ablauf._satz is None, "Ende des Satzes")

    def gib_auftrag(self, satz=SATZ, **zustand) -> str:
        """Spricht einen Auftrag und wartet, bis er verfolgt wird. Gibt die Kennung."""
        kennung = f"da-{len(self.klient.auftraege) + 1}"
        self.klient.staende[kennung] = stand(**{"zustand": "laeuft", "text": satz, **zustand})
        self.sprich(satz)
        bis(lambda: kennung in self.klient.abgefragt, "Verfolgung")
        return kennung

    def befiehl(self, satz=SATZ) -> None:
        """Spricht einen Befehl für die schnelle Spur und wartet, bis er läuft."""
        zahl = len(self.spur.laufend)
        self.sprich(satz)
        bis(lambda: len(self.spur.laufend) > zahl, "Befehl läuft")
        self.satz_vorbei()

    def runden(self, zahl=3) -> None:
        """Lässt die Verfolgung ein paar Runden drehen; dafür muss ein Auftrag offen sein."""
        vorher = len(self.klient.abgefragt)
        bis(lambda: len(self.klient.abgefragt) >= vorher + zahl, "Runden")

    def lesezeit_vorbei(self) -> None:
        self.jetzt += modul.LESEZEIT_S

    def ruhig(self) -> None:
        bis(lambda: not self.ablauf.offen(), "Ruhe")

    def ende(self) -> None:
        for tor in (*self.mikrofon.tore.values(), self.erkenner.tor, *self.klient.tore.values()):
            tor.auf()
        if isinstance(self.spur, Spur):
            self.spur.tor.auf()
        self.ablauf.schliessen()


@pytest.fixture
def buehne():
    offen: list[Buehne] = []
    vorher = set(threading.enumerate())

    def bauen(**angaben) -> Buehne:
        offen.append(Buehne(**angaben))
        return offen[-1]

    yield bauen
    for b in offen:
        b.ende()
    assert set(threading.enumerate()) <= vorher     # kein Faden bleibt zurück


@pytest.fixture
def b(buehne) -> Buehne:
    return buehne()


@pytest.fixture
def s(buehne) -> Buehne:
    """Mit schneller Spur."""
    return buehne(schnell=Spur())


# --- Befehle -------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["stopp", "Stop.", " HALT! ", "Anhalten", "abbrechen…", "Cancel",
                                  "Stopp, stopp!", "Halt, stopp", "Stopp! Stopp! Stopp!"])
def test_ein_zuruf_zum_anhalten(text):
    assert befehl(text) == "stopp"


@pytest.mark.parametrize("text", ["Was ist fertig?", "was ist erledigt", "Bericht!", "What is done?",
                                  "Status  report."])
def test_ein_zuruf_nach_dem_bericht(text):
    assert befehl(text) == "bericht"


@pytest.mark.parametrize("text", ["", "…", SATZ, "Stopp die Musik", "Stopp Bericht", "Schreib einen Bericht",
                                  "nicht abbrechen"])
def test_alles_andere_ist_kein_befehl(text):
    assert befehl(text) is None


# --- Der gerade Weg ------------------------------------------------------------------------


def test_vom_tastendruck_bis_zum_bericht(b):
    kennung = b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)
    assert b.ablauf.offen()
    b.klient.staende[kennung] = stand("fertig", bericht="Erledigt: Öffne den Editor. (2 Schritte, 7 s)")
    b.bis_zeigt("bericht", "Erledigt: Öffne den Editor. (2 Schritte, 7 s)")
    b.ruhig()
    assert b.arten() == ["hoert", "erkennt", "verstanden", "laeuft", "bericht"]
    assert b.texte("verstanden") == [SATZ]
    assert b.klient.auftraege == [SATZ]
    assert b.mikrofon.verlauf == ["beginnen", "beenden"]


def test_vor_dem_ersten_druck_ist_alles_bereit(b):
    assert b.letzte == ("bereit", "") and not b.ablauf.offen() and b.gezeigt == []


def test_erkannter_leerraum_wird_vor_anzeige_und_uebergabe_geglaettet(b):
    b.sprich("  Öffne  den\nEditor ")
    bis(lambda: b.klient.auftraege)
    assert b.klient.auftraege == [SATZ] and b.texte("verstanden") == [SATZ]


def test_die_bedenkzeit_liegt_zwischen_anzeige_und_uebergabe(buehne):
    gewartet = []

    def warten(ereignis, sekunden):
        if sekunden == 1.5:
            gewartet.append((b.letzte, list(b.klient.verlauf)))
            return False
        return ereignis.wait(sekunden)

    b = buehne(bedenkzeit_s=1.5, warten=warten)
    b.gib_auftrag()
    assert gewartet == [(("verstanden", SATZ), [])]


def test_verarbeite_geht_auch_ohne_aufnahme(b):
    """Für die Probe von Hand: Ton ohne Mikrofon."""
    b.erkenner.saetze.append(SATZ)
    b.ablauf.verarbeite(np.zeros(16, dtype="float32"))
    assert b.klient.auftraege == [SATZ]
    assert b.mikrofon.verlauf == []
    b.bis_zeigt("laeuft", SATZ)


def test_verarbeite_haelt_den_ton_in_der_bedenkzeit_nicht_fest(buehne):
    ton_da = []

    def warten(ereignis, sekunden):
        if sekunden == 1.5:
            ton_da.append(b.mikrofon.toene[0]() is not None)
        return ereignis.wait(0.002)

    b = buehne(bedenkzeit_s=1.5, warten=warten)
    b.erkenner.saetze.append(SATZ)
    b.ablauf.verarbeite(b.mikrofon.beenden())
    assert ton_da == [False]


# --- Nichts startet ------------------------------------------------------------------------


@pytest.mark.parametrize("erkannt", [
    Erkannt("", "de", -9.0, 1.0), Erkannt("Hm ja", "de", -1.0, 0.9), Erkannt(SATZ, "de", -1.5, 0.0),
    Erkannt("Vielen Dank fürs Zuschauen!", "de", -0.1, 0.0)],
    ids=["nichts_verstanden", "kein_ton", "unsicher", "floskel"])
def test_aus_unsinn_wird_ein_hinweis_und_kein_auftrag(b, erkannt):
    b.sprich(erkannt)
    b.ruhig()
    assert b.letzte[0] == "hinweis" and b.letzte[1].endswith("Nichts gestartet.")
    assert b.klient.verlauf == [] and "verstanden" not in b.arten()


def test_ein_zu_langer_satz_startet_nichts(b):
    b.sprich("a" * 501)
    b.ruhig()
    assert b.letzte == ("hinweis", "Der Satz ist zu lang: höchstens 500 Zeichen. Nichts gestartet.")
    assert b.klient.verlauf == []
    b.sprich("a" * 500)
    bis(lambda: b.klient.auftraege == ["a" * 500])


def test_ein_fehlender_erkenner_sagt_warum_und_der_naechste_satz_geht(b):
    b.sprich(ErkennerFehler("Das Modell fehlt."))
    b.bis_zeigt("fehler", "Das Modell fehlt.")
    b.ruhig()
    b.gib_auftrag()
    assert b.klient.auftraege == [SATZ]


def test_eine_unerwartete_ausnahme_wird_eine_meldung_und_beendet_nichts(b, caplog):
    b.sprich(RuntimeError(SATZ))
    b.ruhig()
    assert b.letzte == ("fehler", "Unerwarteter Fehler im Sprachdienst (RuntimeError).")
    assert "RuntimeError" in caplog.text and SATZ not in caplog.text
    b.gib_auftrag()


def test_eine_gescheiterte_anzeige_beendet_nichts(buehne):
    def zeige(meldung):
        raise RuntimeError(meldung.text)

    b = buehne(zeige=zeige)
    b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)


# --- Mikrofon ------------------------------------------------------------------------------


def test_mikrofon_faellt_aus_und_der_naechste_versuch_geht(b):
    b.mikrofon.fehler["beenden"] = AufnahmeFehler("Vom Mikrofon kommt kein Ton.")
    b.ablauf.druck()
    b.ablauf.los()
    b.bis_zeigt("fehler", "Vom Mikrofon kommt kein Ton.")
    b.ruhig()
    b.gib_auftrag()
    assert b.klient.auftraege == [SATZ]


def test_ein_mikrofon_das_nicht_aufgeht_sagt_warum(b):
    b.mikrofon.fehler["beginnen"] = AufnahmeFehler("Das Mikrofon ist ausgeschaltet.")
    b.ablauf.druck()
    b.ablauf.los()
    assert b.letzte == ("fehler", "Das Mikrofon ist ausgeschaltet.") and "hoert" not in b.arten()
    b.ruhig()
    b.gib_auftrag()
    assert b.mikrofon.verlauf == ["beginnen", "beginnen", "beenden"]


def test_ein_haengendes_mikrofon_haelt_den_tastenfaden_nicht_auf(b):
    """Der Treiber kann beim Schließen hängen. Esc muss trotzdem weiter wirken, auch für die laufende Aufgabe."""
    b.gib_auftrag()
    b.mikrofon.tore["beenden"].zu()
    beginn = time.monotonic()
    b.sprich(ZWEITER)
    assert b.mikrofon.tore["beenden"].da.wait(5)
    b.ablauf.druck()                        # kein Griff nach dem Mikrofon, das noch hängt
    b.ablauf.los()
    b.ablauf.stopp()
    assert time.monotonic() - beginn < 2
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.mikrofon.verlauf == ["beginnen", "beenden", "beginnen", "beenden"]
    assert b.mikrofon.faeden[1] == b.mikrofon.faeden[3] != threading.get_ident()
    b.mikrofon.tore["beenden"].auf()
    b.satz_vorbei()
    assert b.klient.auftraege == [SATZ]


def test_auch_verwerfen_haelt_den_tastenfaden_nicht_auf(b, monkeypatch):
    monkeypatch.setattr(modul, "VERWERFEN_S", 0.01)
    b.mikrofon.tore["verwerfen"].zu()
    b.ablauf.druck()
    beginn = time.monotonic()
    b.ablauf.abbruch("zu_kurz")
    b.ablauf.druck()
    assert time.monotonic() - beginn < 2
    assert b.mikrofon.tore["verwerfen"].da.wait(5)
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]


def test_nach_kurzem_antippen_geht_der_naechste_druck_sofort(b):
    """Das Mikrofon schließt noch, wenn die Taste schon wieder unten ist."""
    b.mikrofon.tore["verwerfen"].zu()
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    assert b.mikrofon.tore["verwerfen"].da.wait(5)
    oeffner = threading.Timer(0.02, b.mikrofon.tore["verwerfen"].auf)
    oeffner.start()
    b.ablauf.druck()
    oeffner.join()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen", "beginnen"] and b.letzte[0] == "hoert"


def test_der_ton_wird_nach_der_erkennung_freigegeben(buehne):
    b = buehne(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    assert len(b.mikrofon.toene) == 1 and b.mikrofon.toene[0]() is None


def test_auch_nach_einer_gescheiterten_erkennung_ist_der_ton_frei(b):
    b.sprich(ErkennerFehler("x"))
    b.ruhig()
    bis(lambda: all(ton() is None for ton in b.mikrofon.toene), "Ton frei")


@pytest.mark.parametrize("grund, meldung", [
    ("zu_kurz", ("bereit", "")), ("kombination", ("bereit", "")),
    ("zu_lang", ("hinweis", "Die Aufnahme war zu lang: höchstens 60 Sekunden. Nichts gestartet."))])
def test_abbruch_verwirft_die_aufnahme(b, grund, meldung):
    b.ablauf.druck()
    b.ablauf.abbruch(grund)
    b.ablauf.los()
    b.ruhig()
    assert b.letzte == meldung
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"] and b.erkenner.gerufen == 0


def test_eine_andere_taste_nach_der_mindestdauer_sagt_es(b):
    b.ablauf.druck()
    b.jetzt += 0.4
    b.ablauf.abbruch("kombination")
    b.ruhig()
    assert b.letzte == ("hinweis", ANDERE_TASTE) and b.mikrofon.verlauf == ["beginnen", "verwerfen"]


def test_eine_kurze_kombination_bleibt_still_solange_nichts_offen_ist(b):
    b.ablauf.druck()
    b.jetzt += 0.2
    b.ablauf.abbruch("kombination")
    b.ruhig()
    assert b.letzte == ("bereit", "")


@pytest.mark.parametrize("ungewiss", [False, True])
def test_ist_etwas_offen_sagt_es_auch_eine_kurze_kombination(b, ungewiss):
    if ungewiss:
        b.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
        b.sprich(SATZ)
        b.satz_vorbei()
    else:
        b.gib_auftrag()
    b.ablauf.druck()
    b.ablauf.abbruch("kombination")
    assert ANDERE_TASTE in b.texte("hinweis")


def test_das_abgelehnte_zeichen_nennt_auch_die_uhren(b):
    b.klient.auftrag_fehler = LeitstelleSagtNein("nicht_belegt")
    b.sprich(SATZ)
    b.ruhig()
    assert "Schlüssel" in b.letzte[1] and "die Uhren gehen mehr als eine Minute auseinander" in b.letzte[1]


def test_los_und_abbruch_ohne_aufnahme_tun_nichts(b):
    b.ablauf.los()
    b.ablauf.abbruch("zu_kurz")
    b.ablauf.abbruch("zu_lang")
    assert b.gezeigt == [] and b.mikrofon.verlauf == [] and not b.ablauf.offen()


def test_scheitert_das_verwerfen_wird_es_nachgereicht(b):
    b.mikrofon.fehler["verwerfen"] = AufnahmeFehler(NICHT_ZU)
    b.ablauf.druck()
    b.ablauf.stopp()
    b.satz_vorbei()
    assert b.letzte == ("hinweis", ABGEBROCHEN)     # was der Stopp sagt, bleibt lesbar
    b.lesezeit_vorbei()
    b.bis_zeigt("fehler", NICHT_ZU)


# --- Neuer Druck, solange der vorige Satz noch unterwegs ist --------------------------------


def test_druck_waehrend_der_erkennung_mischt_nichts(b):
    b.erkenner.tor.zu()
    b.sprich(SATZ)
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.druck()
    assert b.letzte == ("hinweis", "Der vorige Satz ist noch in Arbeit. Bitte gleich noch einmal sprechen.")
    b.ablauf.los()
    b.erkenner.tor.auf()
    bis(lambda: b.klient.auftraege == [SATZ])
    assert b.mikrofon.verlauf == ["beginnen", "beenden"] and b.erkenner.gerufen == 1


def test_druck_waehrend_der_uebergabe_wird_abgelehnt(b):
    b.klient.tore["auftrag"].zu()
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.ablauf.druck()
    assert b.letzte[1].startswith("Der vorige Satz ist noch in Arbeit.")
    b.klient.tore["auftrag"].auf()
    b.satz_vorbei()
    assert b.klient.auftraege == [SATZ] and b.mikrofon.verlauf == ["beginnen", "beenden"]


def test_druck_in_der_bedenkzeit_ersetzt_den_vorigen_satz(buehne):
    """Wer da noch einmal spricht, verbessert sich oder ruft „Stopp“: Der alte Satz darf nicht mehr losgehen."""
    b = buehne(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    b.sprich(ZWEITER)
    b.bis_zeigt("verstanden", ZWEITER)
    assert b.klient.auftraege == []
    b.ablauf.stopp()
    b.satz_vorbei()
    b.lesezeit_vorbei()
    b.bis_zeigt("hinweis", ERSETZT)
    assert b.klient.verlauf == []


def test_ein_zweiter_druck_waehrend_der_aufnahme_aendert_nichts(b):
    b.ablauf.druck()
    b.ablauf.druck()
    assert b.mikrofon.verlauf == ["beginnen"] and b.arten() == ["hoert"]


# --- Verfolgen -----------------------------------------------------------------------------


def test_zweiter_auftrag_waehrend_einer_laeuft_wartet_und_wird_angezeigt(b):
    erster = b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)
    zweiter = b.gib_auftrag(ZWEITER, zustand="wartet", platz=1)
    b.bis_zeigt("wartet", f"Läuft: {SATZ}\nWartet auf Platz 1: {ZWEITER}")
    # Der Bericht des ersten bleibt lesbar, auch wenn der zweite gleich danach beginnt.
    b.klient.staende[erster] = stand("fertig", bericht="Erledigt: eins.")
    b.klient.staende[zweiter] = stand("laeuft", ZWEITER)
    b.bis_zeigt("bericht", "Erledigt: eins.")
    b.runden()
    assert b.letzte == ("bericht", "Erledigt: eins.")
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", ZWEITER)


def test_wartet_nur_einer_steht_sein_platz_da(b):
    b.gib_auftrag(zustand="wartet", platz=2)
    b.bis_zeigt("wartet", f"Wartet auf Platz 2: {SATZ}")


def test_dieselbe_anzeige_kommt_nur_einmal(b):
    b.gib_auftrag()
    b.runden(10)
    assert b.arten().count("laeuft") == 1


def test_die_verfolgung_ueberschreibt_aufnahme_und_erkennung_nicht_und_holt_berichte_nach(b):
    erster = b.gib_auftrag()
    zweiter = b.gib_auftrag(ZWEITER)
    b.ablauf.druck()
    b.klient.staende[erster] = stand("fertig", bericht="Erledigt: eins.")
    b.klient.staende[zweiter] = stand("fertig", bericht="Erledigt: zwei.")
    bis(lambda: not b.ablauf._offen)
    time.sleep(0.02)
    assert b.letzte[0] == "hoert" and b.ablauf.offen()
    b.erkenner.tor.zu()
    b.erkenner.saetze.append(Erkannt("", "de", -9.0, 1.0))
    b.ablauf.los()
    assert b.erkenner.tor.da.wait(5)
    time.sleep(0.02)
    assert b.letzte[0] == "erkennt"
    b.erkenner.tor.auf()
    b.satz_vorbei()
    assert b.letzte[0] == "hinweis"
    b.lesezeit_vorbei()
    bis(lambda: b.letzte[0] == "bericht", "Berichte")
    assert sorted(b.letzte[1].split("\n")) == ["Erledigt: eins.", "Erledigt: zwei."]
    b.ruhig()


def test_nach_einem_hinweis_kommt_der_laufende_auftrag_wieder(b):
    b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)
    b.sprich(Erkannt("", "de", -9.0, 1.0))
    bis(lambda: b.letzte[0] == "hinweis")
    b.runden()
    assert b.letzte[0] == "hinweis"
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", SATZ)


def test_neu_gestartetes_gehirn_beendet_die_verfolgung(b):
    kennung = b.gib_auftrag()
    b.klient.staende[kennung] = None
    b.bis_zeigt("hinweis", VERGESSEN)
    b.ruhig()
    abgefragt = len(b.klient.abgefragt)
    time.sleep(0.02)
    assert len(b.klient.abgefragt) == abgefragt


def test_gehirn_weg_beendet_die_verfolgung_nach_30_s(b):
    kennung = b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)
    b.klient.staende[kennung] = LeitstelleWeg("weg")
    b.runden()
    b.jetzt += 29
    b.runden()
    assert b.letzte == ("laeuft", SATZ)
    b.jetzt += 1
    b.bis_zeigt("hinweis", STUMM)
    b.ruhig()


def test_eine_antwort_dazwischen_beginnt_die_30_s_von_vorn(b):
    kennung = b.gib_auftrag()
    for _ in range(2):
        b.klient.staende[kennung] = LeitstelleWeg("weg")
        b.runden()
        b.jetzt += 20
        b.runden()
        b.klient.staende[kennung] = stand("laeuft")
        b.runden()
    assert b.letzte == ("laeuft", SATZ)


@pytest.mark.parametrize("kaputt", [RuntimeError(SATZ), {}, {"zustand": "tanzt"}, LeitstelleSagtNein("nur_lokal")],
                         ids=["ausnahme", "leer", "unbekannter_zustand", "ablehnung"])
def test_ein_fehler_bei_einem_auftrag_haelt_die_anderen_nicht_auf(b, caplog, kaputt):
    erster = b.gib_auftrag()
    zweiter = b.gib_auftrag(ZWEITER)
    b.klient.staende[erster] = kaputt
    b.runden(6)
    b.klient.staende[zweiter] = stand("fertig", bericht="Erledigt: zwei.")
    b.bis_zeigt("bericht", "Erledigt: zwei.")
    b.jetzt += 30
    b.bis_zeigt("hinweis", STUMM)       # und auch er wird nicht endlos verfolgt
    b.ruhig()
    assert SATZ not in caplog.text


# --- Stopp ---------------------------------------------------------------------------------


def test_stopp_in_der_bedenkzeit_sendet_nichts(buehne):
    b = buehne(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    b.ablauf.stopp()
    b.ruhig()
    assert b.letzte == ("hinweis", ABGEBROCHEN)
    assert b.klient.auftraege == [] and b.klient.verlauf == []


@pytest.mark.parametrize("wie", ["taste", "zuruf", "http"])
def test_stopp_in_der_bedenkzeit_haelt_auch_den_laufenden_auftrag_an(b_zweiter, wie):
    b = b_zweiter
    neuer_satz(b, "bedenkzeit")
    if wie == "http":
        with dienst.server_bauen(replace(laden({}), port=0), b.ablauf, StilleAnzeige(), b.erkenner) as server:
            assert server.wege["/stopp"][1]() == {"ok": True}
    else:
        b.ablauf.stopp(zuruf=wie == "zuruf")
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    b.satz_vorbei()
    assert b.klient.verlauf.count("stopp") == 1 and b.klient.auftraege == [SATZ]


def test_ein_zuruf_in_der_bedenkzeit_haelt_an_auch_wenn_hier_nichts_offen_ist(buehne):
    """Im Gehirn kann eine getippte Aufgabe laufen."""
    b = buehne(bedenkzeit_s=30)
    neuer_satz(b, "bedenkzeit")
    b.ablauf.stopp(zuruf=True)
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["stopp"]


def test_antippen_in_der_bedenkzeit_verwirft_nur_den_neuen_satz(b_zweiter):
    b = b_zweiter
    neuer_satz(b, "bedenkzeit")
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("hinweis", ERSETZT)
    b.satz_vorbei()
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", SATZ)
    assert "stopp" not in b.klient.verlauf and b.klient.auftraege == [SATZ]


def test_stopp_waehrend_der_uebergabe_haelt_danach_an(b):
    b.klient.tore["auftrag"].zu()
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.klient.stopp_antworten = [NICHTS_LIEF, ANGEHALTEN]
    beginn = time.monotonic()
    b.ablauf.stopp()
    assert time.monotonic() - beginn < 1
    bis(lambda: b.klient.verlauf == ["auftrag", "stopp"])       # was schon läuft, hält sofort an
    b.klient.tore["auftrag"].auf()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["auftrag", "stopp", "angenommen", "stopp"]
    assert NICHTS_LIEF["text"] not in b.texte()


def test_nach_der_uebergabe_zaehlt_was_wirklich_angehalten_wurde(b):
    """Der erste Stopp hielt die laufende Aufgabe an, der zweite fand nichts mehr."""
    b.gib_auftrag()
    b.klient.tore["auftrag"].zu()
    b.sprich(ZWEITER)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.klient.stopp_antworten = [ANGEHALTEN, NICHTS_LIEF]
    b.ablauf.stopp()
    bis(lambda: "stopp" in b.klient.verlauf)
    b.klient.tore["auftrag"].auf()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf.count("stopp") == 2


def test_scheitert_der_stopp_waehrend_der_uebergabe_greift_der_not_aus_sofort_und_bleibt_stehen(b):
    b.klient.tore["auftrag"].zu()
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.klient.stopp_antworten = [LeitstelleWeg("weg"), NICHTS_LIEF]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    b.klient.tore["auftrag"].auf()
    bis(lambda: b.klient.verlauf.count("stopp") == 2)
    bis(lambda: b.ablauf._halt_bei is None)
    assert b.letzte == ("fehler", NOT_AUS)


def test_stopp_haelt_die_laufende_aufgabe_an(b):
    kennung = b.gib_auftrag()
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf[-1] == "stopp" and b.not_aus_gerufen == 0
    b.klient.staende[kennung] = stand("abgebrochen", bericht="Angehalten: Öffne den Editor. Bis dahin: 2 Schritte.")
    bis(lambda: not b.ablauf._offen)
    b.lesezeit_vorbei()
    b.bis_zeigt("bericht", "Angehalten: Öffne den Editor. Bis dahin: 2 Schritte.")


def test_stopp_per_taste_ohne_offenes_tut_nichts(b):
    b.ablauf.stopp()
    b.ruhig()
    assert b.klient.verlauf == [] and b.gezeigt == []


def test_stopp_per_zuruf_haelt_immer_an(b):
    b.klient.stopp_antworten = [NICHTS_LIEF]
    b.sprich("Stopp!")
    b.bis_zeigt("hinweis", NICHTS_LIEF["text"])
    b.ruhig()
    assert b.klient.verlauf == ["stopp"] and "verstanden" not in b.arten()
    b.ablauf.stopp(zuruf=True)
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["stopp", "stopp"]


def test_stopp_waehrend_der_aufnahme_verwirft_sie(b):
    b.ablauf.druck()
    b.ablauf.stopp()
    b.ablauf.los()
    b.ruhig()
    assert b.letzte == ("hinweis", ABGEBROCHEN)
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]
    assert b.erkenner.gerufen == 0 and b.klient.verlauf == []


def test_stopp_waehrend_der_aufnahme_haelt_auch_die_laufende_aufgabe_an(b):
    b.gib_auftrag()
    b.ablauf.druck()
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf[-1] == "stopp"


def test_stopp_waehrend_das_mikrofon_oeffnet_verwirft_die_aufnahme(b):
    b.mikrofon.tore["beginnen"].zu()
    faden = threading.Thread(target=b.ablauf.druck)
    faden.start()
    assert b.mikrofon.tore["beginnen"].da.wait(5)
    b.ablauf.stopp()
    b.mikrofon.tore["beginnen"].auf()
    faden.join(5)
    b.ablauf.los()
    b.ruhig()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"] and "hoert" not in b.arten()


def test_stopp_waehrend_der_erkennung_wartet_nicht_und_verwirft_den_satz(b):
    b.gib_auftrag()
    b.erkenner.tor.zu()
    b.sprich(ZWEITER)
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])          # obwohl der Erkenner noch rechnet
    b.erkenner.tor.auf()
    b.satz_vorbei()
    assert b.klient.auftraege == [SATZ] and ZWEITER not in b.texte()


def test_nach_dem_stopp_sagt_der_verworfene_satz_nichts_mehr(b):
    b.erkenner.tor.zu()
    b.sprich(Erkannt("", "de", -9.0, 1.0))
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.stopp()
    b.erkenner.tor.auf()
    b.ruhig()
    assert b.letzte == ("hinweis", ABGEBROCHEN)


def test_ein_haengendes_gehirn_haelt_den_tastenfaden_nicht_auf(b):
    b.gib_auftrag()
    b.klient.tore["stopp"].zu()
    beginn = time.monotonic()
    for _ in range(3):                  # wer mehrmals drückt, meint denselben Stopp
        b.ablauf.stopp()
    assert time.monotonic() - beginn < 1
    assert b.klient.tore["stopp"].da.wait(5) and b.ablauf.offen()
    b.klient.tore["stopp"].auf()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf.count("stopp") == 1


def test_ein_neuer_auftrag_waehrend_eines_stopps_laesst_sich_wieder_anhalten(b):
    b.gib_auftrag()
    b.klient.tore["stopp"].zu()
    b.ablauf.stopp()
    assert b.klient.tore["stopp"].da.wait(5)
    b.gib_auftrag(ZWEITER)
    b.ablauf.stopp()
    bis(lambda: b.klient.verlauf.count("stopp") == 2, "zweiter Stopp")


@pytest.mark.parametrize("antwort", [
    LeitstelleWeg("weg"), LeitstelleSagtNein("nur_lokal"), RuntimeError(SATZ), {"ok": False, "text": "Klappt nicht."},
    {"ok": False, "grund": "mehrere_prozesse"}, {"ok": 1, "text": "x"}, {}, None],
    ids=["weg", "nein", "ausnahme", "nicht_ok", "mehrere_prozesse", "ok_ist_zahl", "leer", "nichts"])
def test_ohne_bestaetigtes_anhalten_kommt_der_not_aus(b, caplog, antwort):
    b.gib_auftrag()
    b.klient.stopp_antworten = [antwort]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    assert b.not_aus_gerufen == 1 and SATZ not in caplog.text


def test_reagiert_das_fremde_programm_nicht_verspricht_niemand_einen_halt(b):
    """Der Not-Aus steht, aber ein fremdes Programm klickt an ihm vorbei. Esc wirkt weiter, bis es wirklich steht."""
    kennung = b.gib_auftrag()
    b.klient.stopp_antworten = [HAENGT, HAENGT, NICHTS_LIEF]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", FREMD)
    assert b.not_aus_gerufen == 1 and NOT_AUS not in b.texte()
    b.klient.staende[kennung] = stand("fehlgeschlagen", bericht="Nicht geschafft.")
    bis(lambda: not b.ablauf._offen, "Ende des Auftrags")
    b.ablauf.stopp()
    bis(lambda: b.not_aus_gerufen == 2, "zweiter Versuch")
    bis(lambda: b.ablauf._halt_bei is None, "Ende des Stopps")
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", NICHTS_LIEF["text"])
    bis(lambda: b.ablauf._halt_bei is None, "Ende des Stopps")
    b.ablauf.stopp()                        # jetzt steht es: Esc bleibt ohne Folgen
    assert b.klient.verlauf.count("stopp") == 3
    gezeigt = len(b.gezeigt)
    b.lesezeit_vorbei()
    b.gib_auftrag(ZWEITER)
    b.bis_zeigt("bericht", "Nicht geschafft.")
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", ZWEITER)
    assert not [m for m in b.gezeigt[gezeigt:] if FREMD in m.text]      # die überholte Meldung kommt nicht wieder


def test_scheitert_beim_haengenden_programm_auch_der_not_aus_heisst_es_wie_sonst(b):
    b.gib_auftrag()
    b.klient.stopp_antworten = [HAENGT]
    b.not_aus_ergebnis = False
    b.ablauf.stopp()
    b.bis_zeigt("fehler", SELBST)


@pytest.mark.parametrize("ergebnis", [False, None, OSError("weg")], ids=["falsch", "nichts", "ausnahme"])
def test_scheitert_auch_der_not_aus_muss_der_betreiber_ran(b, ergebnis):
    b.gib_auftrag()
    b.klient.stopp_antworten = [LeitstelleWeg("weg")]
    b.not_aus_ergebnis = ergebnis
    b.ablauf.stopp()
    b.bis_zeigt("fehler", SELBST)


def test_nach_einem_gescheiterten_zuruf_wirkt_auch_die_taste(b):
    b.klient.stopp_antworten = [LeitstelleWeg("weg")]
    b.not_aus_ergebnis = False
    b.sprich("Stopp")
    b.bis_zeigt("fehler", SELBST)
    b.ruhig()
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])


def test_scheitert_der_faden_zum_anhalten_geht_der_naechste_versuch(b, monkeypatch):
    b.gib_auftrag()
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", lambda faden: (_ for _ in ()).throw(RuntimeError("kein Speicher")))
        with pytest.raises(RuntimeError):
            b.ablauf.stopp()
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])


def test_bestaetigt_ohne_text_gilt_als_angehalten(b):
    b.gib_auftrag()
    b.klient.stopp_antworten = [{"ok": True}]
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", "Angehalten.")
    assert b.not_aus_gerufen == 0


@pytest.mark.parametrize("satz", [
    "Stopp, stopp!", Erkannt("Stopp", "de", -1.5, 0.1), Erkannt("Halt, stopp", "de", -1.0, 0.9)],
    ids=["wiederholt", "undeutlich", "kaum_ton"])
def test_ein_zuruf_zum_anhalten_wird_nie_auftrag_und_faellt_nie_durch_den_filter(b, satz):
    b.sprich(satz)
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["stopp"] and b.klient.auftraege == []


def test_ein_erkannter_stopp_gilt_auch_nach_esc(b):
    """Hier ist nichts offen, also sendet Esc nichts. Im Gehirn kann aber eine getippte Aufgabe laufen."""
    b.erkenner.tor.zu()
    b.sprich("Stopp")
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.stopp()
    assert b.letzte == ("hinweis", ABGEBROCHEN) and b.klient.verlauf == []
    b.erkenner.tor.auf()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["stopp"]


def test_nach_dem_schliessen_haelt_auch_ein_erkannter_stopp_nichts_mehr_an(b, monkeypatch):
    monkeypatch.setattr(modul, "SCHLIESSEN_S", 0.01)
    b.erkenner.tor.zu()
    b.sprich("Stopp")
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.schliessen()
    b.erkenner.tor.auf()
    b.satz_vorbei()
    assert b.klient.verlauf == []


# --- Ohne Anzeige --------------------------------------------------------------------------


def test_ohne_anzeige_wird_ein_gerade_oeffnendes_mikrofon_gleich_wieder_zugemacht(b):
    b.mikrofon.tore["beginnen"].zu()
    b.erkenner.saetze.append(SATZ)
    taste = threading.Thread(target=b.ablauf.druck)
    taste.start()
    assert b.mikrofon.tore["beginnen"].da.wait(5)
    b.ablauf.anzeige_ausgefallen()
    b.mikrofon.tore["beginnen"].auf()
    taste.join(5)
    b.ablauf.los()
    b.satz_vorbei()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]
    assert b.erkenner.gerufen == 0 and b.klient.verlauf == []


def test_ohne_anzeige_wird_die_laufende_aufnahme_verworfen(b):
    b.ablauf.druck()
    b.ablauf.anzeige_ausgefallen()
    b.ablauf.los()
    b.satz_vorbei()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"] and b.klient.verlauf == []
    assert b.letzte == ("hinweis", ABGEBROCHEN)


@pytest.mark.parametrize("satz, danach", [(SATZ, []), ("Stopp", ["stopp"])])
def test_ohne_anzeige_wird_aus_einem_satz_beim_erkennen_nur_noch_ein_stopp(b, satz, danach):
    b.erkenner.tor.zu()
    b.sprich(satz)
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.anzeige_ausgefallen()
    b.erkenner.tor.auf()
    b.satz_vorbei()
    b.ruhig()
    assert b.klient.verlauf == danach and b.texte("verstanden") == []


def test_ohne_anzeige_endet_die_bedenkzeit_ohne_auftrag(buehne):
    b = buehne(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    b.ablauf.anzeige_ausgefallen()
    b.satz_vorbei()
    assert b.klient.verlauf == [] and b.letzte == ("hinweis", ABGEBROCHEN)


def test_ohne_anzeige_laeuft_uebergebenes_weiter_und_laesst_sich_anhalten(b):
    b.gib_auftrag()
    b.klient.tore["auftrag"].zu()
    b.sprich(ZWEITER)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.ablauf.anzeige_ausgefallen()
    b.klient.tore["auftrag"].auf()
    bis(lambda: "da-2" in b.klient.abgefragt, "Verfolgung des zweiten")
    assert "stopp" not in b.klient.verlauf and b.klient.auftraege == [SATZ, ZWEITER]
    b.ablauf.stopp()
    bis(lambda: "stopp" in b.klient.verlauf, "Stopp")


def test_ohne_anzeige_beginnt_keine_aufnahme_mehr(b):
    assert not b.ablauf.blind
    b.ablauf.anzeige_ausgefallen()
    b.ablauf.anzeige_ausgefallen()
    assert b.ablauf.blind and b.letzte == ("bereit", "")
    b.ablauf.druck()
    b.ablauf.los()
    b.ablauf.verarbeite(np.zeros(16, dtype="float32"))
    assert b.mikrofon.verlauf == [] and b.erkenner.gerufen == 0 and not b.ablauf.offen()


def test_faellt_die_anzeige_aus_waehrend_ein_druck_noch_wartet_beginnt_er_nicht(b, monkeypatch):
    """Nach einem Antippen wartet der nächste Druck, bis das Mikrofon zu ist."""
    monkeypatch.setattr(modul, "VERWERFEN_S", 5.0)
    b.mikrofon.tore["verwerfen"].zu()
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    assert b.mikrofon.tore["verwerfen"].da.wait(5)
    taste = threading.Thread(target=b.ablauf.druck)
    taste.start()
    b.ablauf.anzeige_ausgefallen()
    b.mikrofon.tore["verwerfen"].auf()
    taste.join(5)
    b.satz_vorbei()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]


@pytest.fixture
def b_zweiter(buehne) -> Buehne:
    """Der erste Auftrag geht sofort los, ab dem zweiten bleibt der Satz in der Bedenkzeit stehen."""
    b = buehne(bedenkzeit_s=30, warten=lambda e, s: e.wait(s if s < 1 or b.klient.auftraege else 0))
    b.gib_auftrag()
    b.bis_zeigt("laeuft", SATZ)
    return b


def neuer_satz(b, phase) -> tuple[str, str]:
    """Bringt einen neuen Satz bis in die Phase und gibt, was dann in der Anzeige steht."""
    if phase == "aufnahme":
        b.ablauf.druck()
        return "hoert", ""
    if phase == "erkennung":
        b.erkenner.tor.zu()
    b.sprich(ZWEITER)
    if phase == "erkennung":
        assert b.erkenner.tor.da.wait(5)
        return "erkennt", ""
    b.bis_zeigt("verstanden", ZWEITER)
    return "verstanden", ZWEITER


def alter_stopp(b, antwort) -> None:
    b.klient.tore["stopp"].zu()
    b.klient.stopp_antworten = [antwort]
    b.ablauf.stopp()
    assert b.klient.tore["stopp"].da.wait(5)


@pytest.mark.parametrize("phase", ["aufnahme", "erkennung", "bedenkzeit"])
def test_ein_gelungener_alter_stopp_ueberschreibt_den_neuen_satz_nicht(b_zweiter, phase):
    b = b_zweiter
    alter_stopp(b, ANGEHALTEN)
    steht = neuer_satz(b, phase)
    b.klient.tore["stopp"].auf()
    bis(lambda: b.ablauf._halt_bei is None)
    b.runden()
    assert b.letzte == steht and not b.ablauf._satz.abbruch.is_set()
    b.erkenner.tor.auf()
    b.ablauf.abbruch("zu_kurz")
    if phase == "erkennung":
        b.bis_zeigt("verstanden", ZWEITER)
    if phase != "aufnahme":
        b.ablauf.stopp()
    b.satz_vorbei()
    b.lesezeit_vorbei()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])      # nachgeholt, nicht verschluckt


@pytest.mark.parametrize("not_aus, meldung", [(True, NOT_AUS), (False, SELBST)], ids=["not_aus", "nicht_einmal_der"])
@pytest.mark.parametrize("phase", ["erkennung", "bedenkzeit"])
def test_ein_gescheiterter_alter_stopp_laesst_den_neuen_satz_nicht_los(b_zweiter, phase, not_aus, meldung):
    b = b_zweiter
    b.not_aus_ergebnis = not_aus
    alter_stopp(b, LeitstelleWeg("weg"))
    neuer_satz(b, phase)
    b.klient.tore["stopp"].auf()
    b.bis_zeigt("fehler", f"{meldung}\n{NICHT_NEU}")
    b.erkenner.tor.auf()
    b.satz_vorbei()
    assert b.klient.auftraege == [SATZ] and b.letzte == ("fehler", f"{meldung}\n{NICHT_NEU}")


def test_ein_gescheiterter_alter_stopp_steht_auch_waehrend_der_aufnahme_sofort_da(b_zweiter):
    b = b_zweiter
    alter_stopp(b, LeitstelleWeg("weg"))
    neuer_satz(b, "aufnahme")
    b.klient.tore["stopp"].auf()
    b.bis_zeigt("fehler", NOT_AUS)


def test_ein_alter_stopp_verspricht_nichts_ueber_einen_schon_uebergebenen_auftrag(b):
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    b.gib_auftrag(ZWEITER)
    b.klient.tore["stopp"].auf()
    bis(lambda: b.ablauf._halt_bei is None and not any(f.is_alive() for f in b.ablauf._stopps))
    # Was aus dem angehaltenen wurde, sagt sein eigener Bericht.
    b.klient.staende["da-1"] = stand("abgebrochen", bericht="Angehalten: eins.")
    b.lesezeit_vorbei()
    b.bis_zeigt("bericht", "Angehalten: eins.")
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", ZWEITER)
    assert ANGEHALTEN["text"] not in b.texte()


def test_ein_wartender_alter_erfolg_verfaellt_mit_der_naechsten_uebergabe(buehne):
    los = threading.Event()

    def warten(ereignis, sekunden):
        if sekunden < 1:
            return ereignis.wait(sekunden)
        return bool(b.klient.auftraege) and not los.wait(5)

    b = buehne(bedenkzeit_s=30, warten=warten)
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    b.klient.staende["da-2"] = stand("laeuft", ZWEITER)
    neuer_satz(b, "bedenkzeit")
    b.klient.tore["stopp"].auf()
    bis(lambda: b.ablauf._halt_bei is None)
    assert [m.text for m in b.ablauf._nachrichten] == [ANGEHALTEN["text"]]      # fällig erst nach dem neuen Satz
    los.set()
    b.bis_zeigt("laeuft", f"{SATZ}\n{ZWEITER}")
    b.lesezeit_vorbei()
    b.runden()
    assert ANGEHALTEN["text"] not in b.texte()


@pytest.mark.parametrize("not_aus, meldung", [(True, NOT_AUS), (False, SELBST)], ids=["not_aus", "nicht_einmal_der"])
def test_ein_spaeter_alter_erfolg_verdraengt_den_neueren_fehlschlag_nicht(b, not_aus, meldung):
    b.not_aus_ergebnis = not_aus
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    b.gib_auftrag(ZWEITER)

    def neuer_stopp():
        raise LeitstelleWeg("weg")

    b.klient.stopp = neuer_stopp        # der alte hängt noch in der Attrappe
    b.ablauf.stopp()
    b.bis_zeigt("fehler", meldung)
    b.klient.tore["stopp"].auf()
    for faden in list(b.ablauf._stopps):
        faden.join(5)
    assert b.letzte == ("fehler", meldung)
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("fehler", meldung)      # auch die Unterbrechung nimmt ihn nicht weg
    b.lesezeit_vorbei()
    b.runden()
    assert ANGEHALTEN["text"] not in b.texte()


def test_ein_wartender_erfolg_kommt_nach_einem_neueren_fehlschlag_nicht_mehr(b):
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    b.ablauf.druck()
    b.klient.tore["stopp"].auf()
    bis(lambda: b.ablauf._halt_bei is None)
    b.klient.stopp_antworten = [LeitstelleWeg("weg")]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    b.satz_vorbei()
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", SATZ)
    assert ANGEHALTEN["text"] not in b.texte()


def test_nach_einem_bestaetigten_stopp_kommt_selbst_eingreifen_nicht_wieder(b):
    b.not_aus_ergebnis = False
    b.klient.stopp_antworten = [LeitstelleWeg("weg"), NICHTS_LIEF]
    b.sprich("Stopp")
    b.bis_zeigt("fehler", SELBST)
    b.ruhig()
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", NICHTS_LIEF["text"])
    b.lesezeit_vorbei()
    b.ruhig()
    assert b.texte("fehler") == [SELBST]


def test_ob_der_auftrag_gestartet_ist_bleibt_nach_einem_leeren_stopp_offen(b):
    b.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
    b.sprich(SATZ)
    b.satz_vorbei()
    ungewiss = b.letzte
    b.klient.stopp_antworten = [NICHTS_LIEF]
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", NICHTS_LIEF["text"])
    b.lesezeit_vorbei()
    b.bis_zeigt(*ungewiss)


def test_kehrt_die_uebergabe_nicht_zurueck_kommt_der_not_aus(b, monkeypatch):
    monkeypatch.setattr(modul, "UEBERGABE_S", 0.02)
    b.klient.tore["auftrag"].zu()
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    assert b.not_aus_gerufen == 1


@pytest.mark.parametrize("wirkung", [
    {"angehalten": "dt-1"}, {"verworfen": 2}], ids=["angehalten", "verworfen"])
def test_ungewiss_bleibt_es_bis_ein_stopp_etwas_bewirkt(b, wirkung):
    b.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
    b.sprich(SATZ)
    b.satz_vorbei()
    b.klient.stopp_antworten = [NICHTS_LIEF, {**NICHTS_LIEF, **wirkung, "text": "Gewirkt."}]
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", NICHTS_LIEF["text"])
    b.ablauf.stopp()            # der Auftrag kann später noch angekommen sein
    b.bis_zeigt("hinweis", "Gewirkt.")
    b.ablauf.stopp()
    b.ruhig()                   # auch „weiß ich nicht“ ist damit erledigt und kommt nicht wieder
    assert b.klient.verlauf == ["auftrag", "stopp", "stopp"] and b.letzte == ("hinweis", "Gewirkt.")


def test_nach_dem_not_aus_ist_nichts_mehr_ungewiss(b):
    b.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
    b.sprich(SATZ)
    b.satz_vorbei()
    b.klient.stopp_antworten = [LeitstelleWeg("weg")]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    b.ruhig()
    b.ablauf.stopp()
    b.ruhig()
    assert b.klient.verlauf == ["auftrag", "stopp"]


def test_ein_alter_stopp_klaert_keinen_spaeteren_ungewissen_auftrag(b):
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    b.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
    b.sprich(ZWEITER)
    b.satz_vorbei()
    b.klient.staende["da-1"] = stand("abgebrochen", bericht="Angehalten: eins.")
    bis(lambda: not b.ablauf._offen)
    b.klient.tore["stopp"].auf()
    bis(lambda: b.ablauf._halt_bei is None)
    b.ablauf.stopp()
    bis(lambda: b.klient.verlauf.count("stopp") == 2, "Esc wirkt noch")


def test_auch_verworfene_auftraege_sind_eine_wirkung(b):
    b.klient.tore["auftrag"].zu()
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.klient.stopp_antworten = [{**NICHTS_LIEF, "verworfen": 2, "text": "Zwei verworfen."}, NICHTS_LIEF]
    b.ablauf.stopp()
    bis(lambda: "stopp" in b.klient.verlauf)
    b.klient.tore["auftrag"].auf()
    b.bis_zeigt("hinweis", "Zwei verworfen.")


# --- Was gerade zu lesen war, kommt wieder --------------------------------------------------


def zeige_bericht(b, text="Erledigt: eins.") -> None:
    kennung = b.gib_auftrag()
    b.klient.staende[kennung] = stand("fertig", bericht=text)
    b.bis_zeigt("bericht", text)


def test_ein_bericht_kommt_nach_dem_antippen_wieder_und_nur_einmal(b):
    zeige_bericht(b)
    b.ablauf.druck()
    assert b.letzte[0] == "hoert" and b.ablauf.offen()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("bericht", "Erledigt: eins.")
    b.ruhig()
    b.lesezeit_vorbei()
    b.ablauf.druck()                        # diesmal war Zeit zum Lesen
    b.ablauf.abbruch("zu_kurz")
    b.ruhig()
    assert b.letzte == ("bereit", "") and b.texte("bericht") == ["Erledigt: eins."] * 2


def test_ein_bericht_kommt_nach_der_naechsten_aufnahme_wieder(b):
    zeige_bericht(b)
    b.gib_auftrag(ZWEITER)
    b.bis_zeigt("bericht", "Erledigt: eins.")
    b.runden()
    assert b.letzte[0] == "bericht"
    b.lesezeit_vorbei()
    b.bis_zeigt("laeuft", ZWEITER)


def test_ein_bericht_kommt_nach_der_antwort_auf_einen_stopp_wieder(b):
    erster = b.gib_auftrag()
    b.gib_auftrag(ZWEITER)
    b.klient.staende[erster] = stand("fertig", bericht="Erledigt: eins.")
    b.bis_zeigt("bericht", "Erledigt: eins.")
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    b.lesezeit_vorbei()
    b.bis_zeigt("bericht", "Erledigt: eins.")


def test_auch_ein_fehler_kommt_wieder(b):
    b.klient.auftrag_fehler = LeitstelleSagtNein("voll")
    b.sprich(SATZ)
    b.bis_zeigt("fehler", modul.ABGELEHNT["voll"])
    b.satz_vorbei()
    b.ablauf.druck()
    b.ablauf.abbruch("kombination")
    b.bis_zeigt("fehler", modul.ABGELEHNT["voll"])


def test_auch_das_ende_der_verfolgung_kommt_wieder(b):
    kennung = b.gib_auftrag()
    b.klient.staende[kennung] = None
    b.bis_zeigt("hinweis", VERGESSEN)
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("hinweis", VERGESSEN)


def test_was_unterbrochen_wurde_kommt_vor_dem_neueren(b):
    erster, zweiter = b.gib_auftrag(), b.gib_auftrag(ZWEITER)
    b.klient.staende[erster] = stand("fertig", bericht="Erledigt: eins.")
    b.bis_zeigt("bericht", "Erledigt: eins.")
    b.klient.staende[zweiter] = stand("fertig", bericht="Erledigt: zwei.")
    bis(lambda: not b.ablauf._offen)
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("bericht", "Erledigt: eins.\nErledigt: zwei.")


def test_dasselbe_ende_der_verfolgung_steht_nur_einmal_da(b):
    kennungen = [b.gib_auftrag(), b.gib_auftrag(ZWEITER)]
    b.ablauf.druck()
    b.klient.staende.update(dict.fromkeys(kennungen))
    bis(lambda: not b.ablauf._offen)
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("hinweis", VERGESSEN)
    b.ruhig()


def test_ein_belangloser_hinweis_kommt_nicht_wieder(b):
    b.sprich(Erkannt("", "de", -9.0, 1.0))
    b.ruhig()
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.ruhig()
    assert b.letzte == ("bereit", "")


def test_der_not_aus_steht_nicht_doppelt_an(b):
    b.klient.tore["auftrag"].zu()
    b.klient.auftrag_fehler = LeitstelleSagtNein("geschlossen")
    b.sprich(SATZ)
    assert b.klient.tore["auftrag"].da.wait(5)
    b.klient.stopp_antworten = [LeitstelleWeg("weg"), NICHTS_LIEF]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)
    b.klient.tore["auftrag"].auf()
    bis(lambda: b.ablauf._halt_bei is None)
    assert b.letzte == ("fehler", NOT_AUS)
    b.lesezeit_vorbei()
    b.bis_zeigt("fehler", modul.ABGELEHNT["geschlossen"])
    b.ruhig()


def berichte_auf_einmal(b, *texte) -> None:
    """Alle Aufträge enden während einer Aufnahme; danach kommen die Berichte zusammen."""
    kennungen = [b.gib_auftrag() for _ in texte]
    b.ablauf.druck()
    for kennung, text in zip(kennungen, texte):
        b.klient.staende[kennung] = stand("fertig", bericht=text)
        bis(lambda: kennung not in [a.id for a in b.ablauf._offen], "Ende eines Auftrags")
    b.ablauf.abbruch("zu_kurz")


@pytest.mark.parametrize("texte", [
    ["a" * 500, "b" * 500, "c" * 500], ["a\n" * 9 + "a", "b\n" * 9 + "b", "c"]], ids=["zeichen", "zeilen"])
def test_es_stehen_nur_so_viele_berichte_da_wie_ganz_hineinpassen(b, texte):
    berichte_auf_einmal(b, *texte)
    b.bis_zeigt("bericht", "\n".join(texte[:2]))
    assert fenstertext(b.ablauf.letzte) == "\n".join(texte[:2])
    b.lesezeit_vorbei()
    b.bis_zeigt("bericht", texte[2])
    b.ruhig()


def test_ein_bericht_der_allein_zu_lang_ist_haelt_die_naechsten_nicht_auf(b):
    berichte_auf_einmal(b, "a" * 1500, "b")
    b.bis_zeigt("bericht", "a" * 1500)
    b.lesezeit_vorbei()
    b.bis_zeigt("bericht", "b")


def test_gleiche_berichte_zweier_auftraege_bleiben_zwei(b):
    berichte_auf_einmal(b, "Erledigt: eins.", "Erledigt: eins.")
    b.bis_zeigt("bericht", "Erledigt: eins.\nErledigt: eins.")


# --- Bericht auf Zuruf und Ablehnungen -----------------------------------------------------


def test_der_bericht_auf_zuruf(b):
    b.klient.berichte = [{"text": "Erledigt (1)\n- Editor", "offen": 0, "beendet": 1}]
    b.sprich("Was ist fertig?")
    b.bis_zeigt("bericht", "Erledigt (1)\n- Editor")
    assert b.klient.verlauf == ["bericht"] and "verstanden" not in b.arten()


@pytest.mark.parametrize("antwort, text", [
    (LeitstelleWeg("weg"), "Das Gehirn ist nicht erreichbar."),
    (LeitstelleSagtNein("nicht_belegt"), modul.ABGELEHNT["nicht_belegt"]),
    ({}, "Unerwarteter Fehler im Sprachdienst (KeyError).")], ids=["weg", "nein", "leer"])
def test_ein_bericht_der_nicht_kommt_sagt_warum(b, antwort, text):
    b.klient.berichte = [antwort]
    b.sprich("Bericht")
    b.bis_zeigt("fehler", text)


def test_jede_ablehnung_wird_ein_eigener_satz(b):
    gruende = ("herkunft", "nicht_belegt", "kein_schluessel", "voll", "zu_lang", "kein_ausfuehrer", "mehrere_prozesse",
               "geschlossen", "nur_lokal", "leer", "ausfuehrer_unbekannt")
    for grund in gruende:
        b.klient.auftrag_fehler = LeitstelleSagtNein(grund)
        b.sprich(SATZ)
        b.satz_vorbei()
        assert b.letzte == ("fehler", modul.ABGELEHNT[grund])
    assert len(set(modul.ABGELEHNT.values())) == len(gruende)


def test_ein_unbekannter_grund_steht_in_klammern(b):
    b.klient.auftrag_fehler = LeitstelleSagtNein("http_404")
    b.sprich(SATZ)
    b.bis_zeigt("fehler", "Die Leitstelle hat abgelehnt (http_404).")


def test_ein_gehirn_das_nicht_laeuft_hat_nichts_gestartet(b):
    b.klient.auftrag_fehler = LeitstelleWeg("aus", ungewiss=False)
    b.sprich(SATZ)
    b.bis_zeigt("fehler", "Das Gehirn ist nicht erreichbar. Nichts gestartet.")
    b.ruhig()
    b.ablauf.stopp()
    b.ruhig()
    assert b.klient.verlauf == ["auftrag"]      # auch kein Not-Aus für nichts


@pytest.mark.parametrize("fehler", [LeitstelleWeg("Zeit um"), RuntimeError("x")], ids=["weg", "ausnahme"])
def test_ist_der_start_ungewiss_sagt_er_es_und_esc_haelt_an(b, fehler):
    b.klient.auftrag_fehler = fehler
    b.sprich(SATZ)
    b.bis_zeigt("fehler", "Das Gehirn hat nicht geantwortet. Ob die Aufgabe gestartet ist, weiß ich nicht. "
                          "Anhalten: zweimal Esc.")
    b.ruhig()
    assert b.klient.verlauf == ["auftrag"]      # nie von selbst noch einmal
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    b.ruhig()
    b.ablauf.stopp()
    b.ruhig()
    assert b.klient.verlauf == ["auftrag", "stopp"]     # bestätigt angehalten: Es ist nichts mehr offen


def test_auch_nach_dem_ende_der_verfolgung_haelt_esc_noch_an(b):
    """Die Anzeige sagt, dass die Aufgabe noch laufen kann. Dann muss Esc auch wirken."""
    kennung = b.gib_auftrag()
    b.klient.staende[kennung] = LeitstelleWeg("weg")
    b.runden()
    b.jetzt += 30
    b.bis_zeigt("hinweis", STUMM)
    b.ruhig()
    b.klient.stopp_antworten = [LeitstelleWeg("weg")]
    b.ablauf.stopp()
    b.bis_zeigt("fehler", NOT_AUS)


# --- Not-Aus und Gehirn vor dem Start ------------------------------------------------------

AUFTRAG = "Schreib einen Brief"                 # kein Befehl der schnellen Spur
LIEGT = "Der Not-Aus ist gesetzt. Nichts gestartet. Zum Weitermachen die Datei STOP im Aufgaben-Ordner löschen."
WEG = "Das Gehirn ist nicht erreichbar. Nichts gestartet."


@pytest.mark.parametrize("mit_spur", [False, True])
@pytest.mark.parametrize("satz", [SATZ, AUFTRAG, "Öffne Xylofon"])
def test_liegt_der_not_aus_startet_nichts(buehne, mit_spur, satz):
    b = buehne(schnell=Spur() if mit_spur else None, not_aus_liegt=lambda: True)
    b.sprich(satz)
    b.bis_zeigt("fehler", LIEGT)
    b.ruhig()
    assert b.klient.verlauf == [] and b.klient.gefragt == 0 and "verstanden" not in b.arten()
    assert not mit_spur or b.spur.verlauf == []


def test_trotz_not_aus_gehen_stopp_und_bericht(buehne):
    b = buehne(schnell=Spur(), not_aus_liegt=lambda: True)
    b.klient.berichte = [{"text": "Erledigt (0)"}]
    b.sprich("Bericht")
    b.bis_zeigt("bericht", "Erledigt (0)")
    b.satz_vorbei()
    b.sprich("Stopp")
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["bericht", "stopp"] and b.spur.verlauf == ["halte_an"]


def test_ist_der_not_aus_nicht_lesbar_geht_es_weiter(buehne, caplog):
    """Aufgabenbuch und Werkzeug-Dienst prüfen selbst noch einmal."""
    def liegt():
        raise OSError(SATZ)

    b = buehne(schnell=Spur(), not_aus_liegt=liegt)
    b.befiehl()
    b.gib_auftrag(AUFTRAG)
    assert b.klient.auftraege == [AUFTRAG] and "OSError" in caplog.text and SATZ not in caplog.text


@pytest.mark.parametrize("mit_spur", [False, True])
def test_ohne_gehirn_startet_kein_auftrag_und_nichts_ist_ungewiss(buehne, mit_spur):
    b = buehne(schnell=Spur() if mit_spur else None, bedenkzeit_s=30)
    b.klient.da = False
    b.sprich(AUFTRAG)
    b.bis_zeigt("fehler", WEG)
    b.ruhig()
    b.ablauf.stopp()
    b.ruhig()
    assert b.klient.verlauf == [] and b.not_aus_gerufen == 0 and "verstanden" not in b.arten()


def test_nach_esc_fragt_niemand_mehr_nach_dem_gehirn(b):
    b.erkenner.tor.zu()
    b.sprich(AUFTRAG)
    assert b.erkenner.tor.da.wait(5)
    b.ablauf.stopp()
    b.erkenner.tor.auf()
    b.ruhig()
    assert b.klient.gefragt == 0 and b.letzte == ("hinweis", ABGEBROCHEN)


def test_ohne_schnelle_spur_geht_jeder_befehl_ans_gehirn(b):
    for satz in (SATZ, "Öffne Xylofon"):
        b.gib_auftrag(satz)
    assert b.klient.auftraege == [SATZ, "Öffne Xylofon"]


# --- Schnelle Spur -------------------------------------------------------------------------

EDITOR = Befehl("editor", "oeffnen")
UNBEKANNT = ("Das Programm kenne ich nicht: Xylofon. Ich kann Editor, Chrome, Explorer, Word, Excel und PowerPoint "
             "öffnen.")
BELEGT = "Es läuft gerade eine andere Desktop-Aufgabe. Nichts gestartet. Anhalten: „Stopp“ sagen."
NICHT_ABGESCHLOSSEN = ("Der vorige Befehl ist noch nicht abgeschlossen. Nichts gestartet. Bitte gleich noch einmal "
                       "sprechen.")
FEHLT = "Word ließ sich nicht öffnen: Es ist auf diesem Rechner nicht installiert."


def test_ein_befehl_geht_ohne_gehirn(s):
    s.klient.da = False
    s.befiehl()
    assert s.letzte == ("laeuft", SATZ) and s.ablauf.offen()
    s.spur.ende()
    assert s.letzte == ("hinweis", "Editor ist offen.")
    s.ruhig()
    assert s.arten() == ["hoert", "erkennt", "laeuft", "hinweis"]
    assert s.spur.verlauf == [EDITOR] and s.klient.verlauf == [] and s.klient.gefragt == 0


def test_ein_befehl_wartet_keine_bedenkzeit(buehne):
    def warten(ereignis, sekunden):
        assert sekunden != 30
        return ereignis.wait(sekunden)

    b = buehne(schnell=Spur(), bedenkzeit_s=30, warten=warten)
    b.befiehl()
    assert b.letzte == ("laeuft", SATZ) and "verstanden" not in b.arten()


def test_nach_dem_befehl_kann_sofort_gesprochen_werden(s):
    s.befiehl()
    s.befiehl(ZWEITER)
    assert s.spur.verlauf == [EDITOR, Befehl("chrome", "vorholen")] and s.letzte == ("laeuft", ZWEITER)
    s.spur.ende("abgeloest", "")
    assert s.letzte == ("laeuft", ZWEITER) and s.ablauf.offen()
    s.spur.ende("vorgeholt", "Chrome ist vorn.")
    assert s.letzte == ("hinweis", "Chrome ist vorn.")
    s.ruhig()
    assert s.texte("hinweis") == ["Chrome ist vorn."]


def test_ein_unbekanntes_programm_geht_nicht_ans_gehirn(s, caplog):
    caplog.set_level(logging.DEBUG)
    s.sprich("Öffne Xylofon")
    s.bis_zeigt("hinweis", UNBEKANNT)
    s.ruhig()
    assert s.klient.verlauf == [] and s.klient.gefragt == 0 and s.spur.verlauf == []
    assert "Xylofon" not in caplog.text and "Xylofon" not in repr(s.ablauf.letzte)


def test_startet_kein_faden_sagt_er_es_und_der_naechste_befehl_geht(s):
    s.spur.kein_faden = True
    s.sprich(SATZ)
    s.bis_zeigt("fehler", "Der Befehl ließ sich nicht ausführen. Nichts gestartet.")
    s.ruhig()
    assert "laeuft" not in s.arten()
    s.spur.kein_faden = False
    s.befiehl()


def test_ohne_anzeige_startet_auch_die_schnelle_spur_nichts(s):
    s.erkenner.tor.zu()
    s.sprich(SATZ)
    assert s.erkenner.tor.da.wait(5)
    s.ablauf.anzeige_ausgefallen()
    s.erkenner.tor.auf()
    s.ruhig()
    assert s.spur.verlauf == [] and s.klient.verlauf == []


@pytest.mark.parametrize("wie", ["taste", "zuruf"])
def test_stopp_waehrend_der_erkennung_verhindert_den_start(s, wie):
    s.erkenner.tor.zu()
    s.sprich(SATZ)
    assert s.erkenner.tor.da.wait(5)
    s.ablauf.stopp(zuruf=wie == "zuruf")
    s.erkenner.tor.auf()
    s.satz_vorbei()
    s.ruhig()
    assert s.spur.verlauf == ["halte_an"] and s.klient.verlauf == ([] if wie == "taste" else ["stopp"])


def test_ein_stopp_im_letzten_augenblick_trifft_den_satz_oder_die_spur(buehne, monkeypatch):
    """Vor dem Start hält ihn der Satz auf. Sobald der Satz vorbei ist, läuft der Befehl schon und wird angehalten."""
    tor, echt = Tor(), modul.verstehe

    def verstehe(text):
        tor.durch()
        return echt(text)

    monkeypatch.setattr(modul, "verstehe", verstehe)
    b = buehne(schnell=Spur())
    tor.zu()
    b.sprich(SATZ)
    assert tor.da.wait(5)
    b.ablauf.stopp()
    tor.auf()
    b.ruhig()
    assert b.spur.verlauf == ["halte_an"] and b.letzte == ("hinweis", ABGEBROCHEN)
    b.befiehl()
    b.ablauf.stopp()
    assert b.spur.verlauf == ["halte_an", EDITOR, "halte_an"]


def test_esc_bei_schneller_spur_fragt_das_gehirn_nicht(s):
    s.befiehl()
    s.ablauf.stopp()
    assert s.spur.verlauf == [EDITOR, "halte_an"]
    s.spur.angehalten()
    assert s.letzte == ("hinweis", "Angehalten.")
    s.ruhig()
    assert s.klient.verlauf == [] and s.not_aus_gerufen == 0


@pytest.mark.parametrize("ungewiss", [False, True])
def test_ist_auch_beim_gehirn_etwas_offen_haelt_esc_beides_an(s, ungewiss):
    if ungewiss:
        s.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
        s.sprich(AUFTRAG)
        s.satz_vorbei()
    else:
        s.gib_auftrag(AUFTRAG)
    s.befiehl()
    s.klient.tore["stopp"].zu()
    s.ablauf.stopp()
    assert s.spur.verlauf[-1] == "halte_an"         # sofort, auch wenn das Gehirn nicht antwortet
    assert s.klient.tore["stopp"].da.wait(5)
    s.spur.angehalten()
    assert s.letzte == ("hinweis", "Angehalten.")
    s.klient.tore["stopp"].auf()
    s.bis_zeigt("hinweis", f"{ANGEHALTEN['text']}\nAngehalten.")


@pytest.mark.parametrize("wie", ["zuruf", "http"])
def test_ein_zuruf_haelt_die_spur_und_das_gehirn_an(s, wie):
    s.befiehl()
    if wie == "http":
        with dienst.server_bauen(replace(laden({}), port=0), s.ablauf, StilleAnzeige(), s.erkenner) as server:
            assert server.wege["/stopp"][1]() == {"ok": True}
    else:
        s.sprich("Stopp")
    bis(lambda: s.klient.verlauf == ["stopp"])
    assert s.spur.verlauf == [EDITOR, "halte_an"]


def test_scheitert_der_faden_zum_anhalten_steht_die_spur_trotzdem(s, monkeypatch):
    s.befiehl()
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", lambda faden: (_ for _ in ()).throw(RuntimeError("kein Speicher")))
        with pytest.raises(RuntimeError):
            s.ablauf.stopp(zuruf=True)
    assert s.spur.verlauf[-1] == "halte_an"


@pytest.mark.parametrize("zuerst", ["spur", "gehirn"])
@pytest.mark.parametrize("antwort, art, text", [
    (NICHTS_LIEF, "hinweis", NICHTS_LIEF["text"]), (LeitstelleWeg("weg"), "fehler", NOT_AUS),
    (HAENGT, "fehler", FREMD)],
    ids=["gelungen", "not_aus", "fremd"])
def test_angehalten_und_die_antwort_des_gehirns_stehen_zusammen(s, zuerst, antwort, art, text):
    s.befiehl()
    s.klient.stopp_antworten = [antwort]
    s.klient.tore["stopp"].zu()
    s.sprich("Stopp")
    assert s.klient.tore["stopp"].da.wait(5)
    if zuerst == "spur":
        s.spur.angehalten()
        s.bis_zeigt("hinweis", "Angehalten.")
        s.klient.tore["stopp"].auf()
    else:
        s.klient.tore["stopp"].auf()
        s.bis_zeigt(art, text)
        s.spur.angehalten()
    s.bis_zeigt(art, f"{text}\nAngehalten.")
    s.ruhig()
    s.lesezeit_vorbei()
    assert s.ablauf._nachrichten == [] and s.letzte == (art, f"{text}\nAngehalten.")


@pytest.mark.parametrize("zuerst", ["spur", "gehirn"])
def test_auch_mit_einem_neuen_satz_verdraengt_angehalten_den_fehlschlag_nicht(s, zuerst):
    s.befiehl()
    s.klient.stopp_antworten = [LeitstelleWeg("weg")]
    s.klient.tore["stopp"].zu()
    s.ablauf.stopp(zuruf=True)
    assert s.klient.tore["stopp"].da.wait(5)
    s.erkenner.tor.zu()
    s.sprich(AUFTRAG)
    assert s.erkenner.tor.da.wait(5)
    if zuerst == "spur":            # „Angehalten.“ wartet dann hinter dem neuen Satz
        s.spur.angehalten()
        assert s.letzte == ("erkennt", "")
        s.klient.tore["stopp"].auf()
    else:
        s.klient.tore["stopp"].auf()
        s.bis_zeigt("fehler", f"{NOT_AUS}\n{NICHT_NEU}")
        s.erkenner.tor.auf()
        s.satz_vorbei()
        s.spur.angehalten()
    s.bis_zeigt("fehler", f"{NOT_AUS}\n{NICHT_NEU}\nAngehalten.")
    s.erkenner.tor.auf()
    s.satz_vorbei()
    assert s.klient.auftraege == [] and s.ablauf._nachrichten == []


def test_ein_alter_erfolg_verspricht_nichts_ueber_einen_neueren_befehl(s):
    s.gib_auftrag(AUFTRAG)
    alter_stopp(s, ANGEHALTEN)
    s.befiehl()
    s.klient.tore["stopp"].auf()
    bis(lambda: s.ablauf._halt_bei is None and not any(f.is_alive() for f in s.ablauf._stopps))
    assert s.letzte == ("laeuft", SATZ) and ANGEHALTEN["text"] not in s.texte()


def test_der_fehler_eines_abgeloesten_befehls_verdraengt_den_neueren_nicht_und_geht_nicht_verloren(s):
    s.gib_auftrag(AUFTRAG)
    s.befiehl("Öffne Word")
    s.befiehl()
    s.spur.ende("gescheitert", FEHLT, art="fehler")
    s.runden()
    assert s.letzte == ("laeuft", SATZ)
    s.spur.ende()
    assert s.letzte == ("hinweis", "Editor ist offen.")
    s.runden()
    assert s.letzte == ("hinweis", "Editor ist offen.")
    s.lesezeit_vorbei()
    s.bis_zeigt("fehler", FEHLT)
    s.lesezeit_vorbei()
    s.bis_zeigt("laeuft", AUFTRAG)


def test_auch_ein_schon_fertiger_neuerer_befehl_bleibt_lesbar(s):
    s.befiehl("Öffne Word")
    s.befiehl()
    s.spur.ende("belegt", BELEGT, nr=1)
    s.spur.ende("gescheitert", FEHLT, art="fehler")
    assert s.letzte == ("hinweis", BELEGT)
    s.lesezeit_vorbei()
    s.bis_zeigt("fehler", FEHLT)


def test_ein_ausgang_waehrend_der_naechsten_aufnahme_kommt_danach(s):
    s.befiehl()
    s.ablauf.druck()
    s.spur.ende()
    assert s.letzte == ("hoert", "") and s.ablauf.offen()
    s.ablauf.abbruch("zu_kurz")
    s.bis_zeigt("hinweis", "Editor ist offen.")
    s.ruhig()


def test_ein_ausgang_waehrend_das_mikrofon_oeffnet_geht_nicht_verloren(s):
    s.befiehl()
    s.mikrofon.tore["beginnen"].zu()
    taste = threading.Thread(target=s.ablauf.druck)
    taste.start()
    assert s.mikrofon.tore["beginnen"].da.wait(5)
    s.spur.ende()
    s.mikrofon.tore["beginnen"].auf()
    taste.join(5)
    assert s.texte("hinweis") == [] and s.letzte == ("hoert", "")
    s.ablauf.abbruch("zu_kurz")
    s.bis_zeigt("hinweis", "Editor ist offen.")


@pytest.mark.parametrize("grund", ["zu_kurz", "kombination"])
def test_nach_dem_antippen_steht_der_laufende_befehl_wieder_da(s, grund):
    s.befiehl()
    s.ablauf.druck()
    s.ablauf.abbruch(grund)
    s.bis_zeigt("laeuft", SATZ)
    s.spur.ende()
    assert s.letzte == ("hinweis", "Editor ist offen.")


def test_nach_dem_antippen_geht_ein_auftrag_beim_gehirn_dem_befehl_vor(s):
    s.gib_auftrag(AUFTRAG)
    s.befiehl()
    s.ablauf.druck()
    s.ablauf.abbruch("zu_kurz")
    s.bis_zeigt("laeuft", AUFTRAG)


def test_nach_einem_gescheiterten_alten_stopp_steht_der_neuere_befehl_wieder_da(s):
    s.klient.stopp_antworten = [LeitstelleWeg("weg")]
    s.klient.tore["stopp"].zu()
    s.ablauf.stopp(zuruf=True)
    assert s.klient.tore["stopp"].da.wait(5)
    s.befiehl()
    s.klient.tore["stopp"].auf()
    s.bis_zeigt("fehler", NOT_AUS)
    s.lesezeit_vorbei()
    s.bis_zeigt("laeuft", SATZ)


def test_ein_angehaltener_befehl_verdraengt_den_fehlschlag_des_gehirns_nicht(s):
    """Er hängt noch in Windows. „Läuft“ stünde sonst da, wo „Not-Aus gesetzt“ stehen bleiben soll."""
    s.befiehl()
    s.klient.stopp_antworten = [LeitstelleWeg("weg")]
    s.sprich("Stopp")
    s.bis_zeigt("fehler", NOT_AUS)
    s.lesezeit_vorbei()
    with s.ablauf._sperre:
        s.ablauf._zeige_stand()
    assert s.letzte == ("fehler", NOT_AUS)
    s.spur.angehalten()
    assert s.letzte == ("fehler", f"{NOT_AUS}\nAngehalten.")


def test_ein_abgeloester_befehl_nimmt_sein_laeuft_wieder_weg(s):
    """Er hing in Windows, der neuere war belegt. Danach stand der ältere wieder da."""
    s.befiehl("Öffne Word")
    s.befiehl()
    s.spur.ende("belegt", NICHT_ABGESCHLOSSEN, nr=1)
    s.lesezeit_vorbei()
    s.bis_zeigt("laeuft", "Öffne Word")
    s.spur.ende("abgeloest", "")
    assert s.letzte == ("bereit", "")
    s.ruhig()


def test_kurz_vor_seinem_ende_kommt_das_laeuft_eines_befehls_nicht_zurueck(mit_protokoll):
    """Zwischen Ausgang und Ende schreibt er seine Zeile. Genau da dreht der Verfolger eine Runde."""
    b = mit_protokoll(schnell=Spur())
    reihe_ein = b.ablauf._schreiber.reihe_ein

    def dazwischen(**werte):
        with b.ablauf._sperre:
            b.ablauf._zeige_stand()
        reihe_ein(**werte)

    b.ablauf._schreiber.reihe_ein = dazwischen
    b.befiehl()
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.bis_zeigt("laeuft", SATZ)
    b.spur.ende("abgeloest", "")
    b.ruhig()
    assert b.letzte == ("bereit", "")


OHNE_FENSTER = "Word ist gestartet, das Fenster ist noch nicht zu sehen."


def test_ein_ueberholter_hinweis_entfaellt_sobald_der_neuere_befehl_fertig_ist(mit_protokoll):
    b = mit_protokoll(schnell=Spur())
    b.befiehl("Öffne Word")
    b.erkenner.saetze.append("Hol Word nach vorn")
    b.ablauf.druck()
    b.spur.ende("gestartet_ohne_fenster", OHNE_FENSTER)
    b.ablauf.los()
    bis(lambda: b.spur.laufend)
    b.satz_vorbei()
    b.spur.ende("vorgeholt", "Word ist vorn.")
    b.ruhig()                   # ohne Lesezeit: Es wartet nichts mehr
    assert b.texte("hinweis") == ["Word ist vorn."]
    assert [z["ausgang"] for z in b.zeilen()] == ["gestartet_ohne_fenster", "vorgeholt"]


def test_auch_ein_hinweis_der_erst_nach_dem_neueren_befehl_kommt_entfaellt(s):
    s.befiehl("Öffne Word")
    s.befiehl()
    s.spur.ende(nr=1)
    s.spur.ende("vorgeholt", "Word ist vorn.")
    s.ruhig()
    assert s.texte("hinweis") == ["Editor ist offen."]


def test_ein_belegter_befehl_ueberholt_den_vorigen_nicht(s):
    """Er hat nichts gestartet: Was aus dem vorigen wurde, stimmt noch."""
    s.befiehl("Hol Word nach vorn")
    s.befiehl()
    s.spur.ende("belegt", NICHT_ABGESCHLOSSEN, nr=1)
    s.spur.ende("vorgeholt", "Word ist vorn.")
    assert s.letzte == ("hinweis", NICHT_ABGESCHLOSSEN)
    s.lesezeit_vorbei()
    s.bis_zeigt("hinweis", "Word ist vorn.")


NICHT_OFFEN = "Word ist nicht offen."


def test_nach_einem_erfolg_kommt_der_fehler_des_vorigen_befehls_nicht_wieder(s):
    s.befiehl("Geh zu Word")
    s.spur.ende("gescheitert", NICHT_OFFEN, art="fehler")
    assert s.letzte == ("fehler", NICHT_OFFEN)
    s.jetzt += 2
    s.befiehl("Öffne Word")
    s.spur.ende("geoeffnet", "Word ist offen.")
    s.ruhig()                   # ohne Lesezeit: Es wartet nichts mehr
    assert s.letzte == ("hinweis", "Word ist offen.") and s.texte("fehler") == [NICHT_OFFEN]


@pytest.mark.parametrize("ursache", ["gehirn_weg", "erst_bei_der_uebergabe", "not_aus", "kein_faden"])
def test_nach_einem_erfolg_kommt_nichts_gestartet_nicht_wieder(buehne, ursache):
    liegt = [ursache == "not_aus"]
    s = buehne(schnell=Spur(), not_aus_liegt=lambda: liegt[0])
    s.klient.da = ursache != "gehirn_weg"
    s.klient.auftrag_fehler = LeitstelleWeg("aus", ungewiss=False)
    s.spur.kein_faden = ursache == "kein_faden"
    s.sprich(SATZ if ursache == "kein_faden" else AUFTRAG)
    s.satz_vorbei()
    art, fehler = s.letzte
    assert art == "fehler" and "Nichts gestartet." in fehler
    liegt[0] = s.spur.kein_faden = False
    s.jetzt += 2
    s.befiehl()
    s.spur.ende()
    s.ruhig()
    assert s.letzte == ("hinweis", "Editor ist offen.") and s.texte("fehler") == [fehler]


def test_ein_belegter_befehl_nimmt_den_fehler_davor_nicht_weg(s):
    s.befiehl("Geh zu Word")
    s.spur.ende("gescheitert", NICHT_OFFEN, art="fehler")
    s.befiehl()
    s.spur.ende("belegt", BELEGT)
    s.lesezeit_vorbei()
    s.bis_zeigt("fehler", NICHT_OFFEN)


def test_ein_aelterer_befehl_nimmt_einen_neueren_fehler_nicht_weg(s):
    s.befiehl()
    s.klient.da = False
    s.sprich(AUFTRAG)
    s.bis_zeigt("fehler", WEG)
    s.satz_vorbei()
    s.ablauf.druck()
    s.spur.ende()
    s.ablauf.abbruch("zu_kurz")
    s.bis_zeigt("fehler", f"{WEG}\nEditor ist offen.")


def test_derselbe_fehler_steht_auch_nach_einer_unterbrechung_nur_einmal_an(s):
    s.klient.da = False
    for _ in range(2):
        s.sprich(AUFTRAG)
        s.bis_zeigt("fehler", WEG)
        s.satz_vorbei()
    s.ruhig()
    assert s.texte("fehler") == [WEG] * 2


def test_zwei_gleiche_fehler_der_spur_stehen_nicht_doppelt_da(s):
    for _ in range(2):
        s.befiehl("Geh zu Word")
    s.ablauf.druck()
    for _ in range(2):
        s.spur.ende("gescheitert", NICHT_OFFEN, art="fehler")
    s.ablauf.abbruch("zu_kurz")
    s.bis_zeigt("fehler", NICHT_OFFEN)


@pytest.mark.parametrize("was", ["ungewiss", "not_aus", "selbst_eingreifen", "bericht"])
def test_was_noch_gilt_kommt_auch_nach_einem_neueren_befehl_wieder(s, was):
    if was == "bericht":
        s.klient.staende[s.gib_auftrag(AUFTRAG)] = stand("fertig", bericht="Erledigt: eins.")
        s.bis_zeigt("bericht", "Erledigt: eins.")
    elif was == "ungewiss":
        s.klient.auftrag_fehler = LeitstelleWeg("Zeit um")
        s.sprich(AUFTRAG)
        s.satz_vorbei()
    else:
        s.klient.stopp_antworten = [LeitstelleWeg("weg")]
        s.not_aus_ergebnis = was == "not_aus"
        s.sprich("Stopp")
        bis(lambda: s.letzte[0] == "fehler")
        bis(lambda: s.ablauf._halt_bei is None)
    steht = s.letzte
    assert steht[1] in (modul._UNGEWISS, NOT_AUS, SELBST, "Erledigt: eins.")
    s.jetzt += 2
    s.befiehl()
    s.spur.ende()
    assert s.letzte == ("hinweis", "Editor ist offen.")
    s.lesezeit_vorbei()
    s.bis_zeigt(*steht)


def test_ein_haengender_befehl_haelt_die_berichte_des_gehirns_nicht_ewig_auf(s):
    kennung = s.gib_auftrag(AUFTRAG)
    s.befiehl()
    s.klient.staende[kennung] = stand("fertig", bericht="Erledigt: eins.")
    bis(lambda: not s.ablauf._offen)
    assert s.letzte == ("laeuft", SATZ)
    s.jetzt += modul.BEFEHL_S
    s.bis_zeigt("bericht", "Erledigt: eins.")


def test_offen_zaehlt_einen_befehl_bis_seine_zeile_im_protokoll_ist(buehne):
    offen = []

    class Schreibt:
        def schreibe(self, **werte):
            pass

    b = buehne(schnell=Spur(), protokoll=Schreibt())
    reihe_ein = b.ablauf._schreiber.reihe_ein
    b.ablauf._schreiber.reihe_ein = lambda **werte: (offen.append(b.ablauf.offen()), reihe_ein(**werte))
    b.befiehl()
    assert b.ablauf.offen()
    b.spur.ende("abgeloest", "")
    assert offen == [True] and not b.ablauf.offen()


# --- Schnelle Spur und Gehirn --------------------------------------------------------------


def test_vor_der_uebergabe_wird_die_schnelle_spur_abgeloest(s):
    s.befiehl()
    s.klient.tore["auftrag"].zu()
    s.sprich(AUFTRAG)
    assert s.klient.tore["auftrag"].da.wait(5)
    assert s.spur.verlauf == [EDITOR, "loese_ab"] and s.klient.verlauf == ["auftrag"]
    s.spur.ende("abgeloest", "")
    s.klient.tore["auftrag"].auf()
    s.bis_zeigt("laeuft", AUFTRAG)


def test_wer_in_der_bedenkzeit_verwirft_loest_nichts_ab(buehne):
    b = buehne(schnell=Spur(), bedenkzeit_s=30)
    b.sprich(AUFTRAG)
    b.bis_zeigt("verstanden", AUFTRAG)
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.satz_vorbei()
    assert b.spur.verlauf == []


def test_laesst_sich_die_spur_nicht_abloesen_wird_nichts_uebergeben(s):
    s.spur.geloest = False
    s.sprich(AUFTRAG)
    s.bis_zeigt("hinweis", NICHT_ABGESCHLOSSEN)
    s.ruhig()
    assert s.klient.verlauf == []


@pytest.mark.parametrize("geloest", [True, False])
@pytest.mark.parametrize("wie", ["stopp", "anzeige_ausgefallen"])
def test_ein_stopp_beim_abloesen_verhindert_die_uebergabe(s, geloest, wie):
    s.spur.geloest = geloest
    s.spur.tor.zu()
    s.sprich(AUFTRAG)
    assert s.spur.tor.da.wait(5)
    getattr(s.ablauf, wie)()
    s.spur.tor.auf()
    s.ruhig()
    assert s.klient.verlauf == [] and s.letzte == ("hinweis", ABGEBROCHEN)


def test_druck_beim_abloesen_wird_abgelehnt(s):
    """Der Arbeiter wartet da und könnte die Aufnahme nicht beenden."""
    s.spur.tor.zu()
    s.sprich(AUFTRAG)
    assert s.spur.tor.da.wait(5)
    s.ablauf.druck()
    assert s.letzte[1].startswith("Der vorige Satz ist noch in Arbeit.")
    s.spur.tor.auf()
    bis(lambda: s.klient.auftraege == [AUFTRAG])
    assert s.mikrofon.verlauf == ["beginnen", "beenden"]


def test_ein_gescheiterter_alter_stopp_verhindert_auch_beim_abloesen_die_uebergabe(s):
    s.klient.tore["stopp"].zu()
    s.klient.stopp_antworten = [LeitstelleWeg("weg")]
    s.ablauf.stopp(zuruf=True)
    assert s.klient.tore["stopp"].da.wait(5)
    s.spur.tor.zu()
    s.sprich(AUFTRAG)
    assert s.spur.tor.da.wait(5)
    s.klient.tore["stopp"].auf()
    s.bis_zeigt("fehler", f"{NOT_AUS}\n{NICHT_NEU}")
    s.spur.tor.auf()
    s.ruhig()
    assert s.klient.verlauf == ["stopp"]


def test_schliessen_haelt_die_schnelle_spur_an_und_wartet_auf_sie(s):
    s.befiehl()
    s.ablauf.schliessen()
    assert s.spur.verlauf == [EDITOR, "halte_an", "schliessen"] and not s.spur.laufend


def test_schliessen_haelt_die_spur_an_bevor_es_auf_einen_stopp_wartet(s, monkeypatch):
    monkeypatch.setattr(modul, "STOPP_ENDE_S", 0.05)
    s.gib_auftrag(AUFTRAG)
    alter_stopp(s, ANGEHALTEN)
    s.befiehl()
    gehalten = []
    monkeypatch.setattr(s.ablauf._stopps[0], "join", lambda sekunden: gehalten.append(s.spur.verlauf[-1]))
    s.ablauf.schliessen()
    assert gehalten == ["halte_an"]


@pytest.fixture
def eigenes_buch(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path / "buch"))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)


def test_eine_fremde_aufgabe_haelt_der_zuruf_an_und_nicht_esc(buehne, eigenes_buch):
    """Sie kommt aus dem Chat oder von einem anderen Agenten: Hier ist nichts offen, also bliebe Esc örtlich."""
    aufgaben.beginnen("Probe", trocken=True)
    rufe = []
    b = buehne(schnell=SchnelleSpur(trocken=False, starten=lambda *a, **k: rufe.append(a)))
    b.sprich(SATZ)
    b.bis_zeigt("hinweis", BELEGT)
    b.ruhig()
    assert rufe == [] and b.klient.verlauf == []
    b.sprich("Stopp")
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert b.klient.verlauf == ["stopp"]


def test_mit_der_echten_schnellen_spur(buehne, eigenes_buch):
    """Eigenes Aufgabenbuch, eine Attrappe statt Windows: Der wartende Befehl weicht dem Auftrag ans Gehirn."""
    rufe = []

    def starten(programm, modus, *, darf):
        rufe.append((programm, modus))
        if programm == "word":
            bis(lambda: not darf(), "darf sagt nein")
        return {"getan": "gestartet", "fenster_da": programm != "word", "vorn": programm != "word",
                "verdeckt_von": None, "gesperrt_uebersprungen": 0}

    b = buehne(schnell=SchnelleSpur(trocken=False, starten=starten))
    b.sprich(SATZ)
    b.bis_zeigt("hinweis", "Editor ist offen.")
    b.ruhig()
    b.sprich("Öffne Word")
    bis(lambda: len(rufe) == 2)
    b.gib_auftrag(AUFTRAG)
    b.bis_zeigt("laeuft", AUFTRAG)
    b.klient.staende["da-1"] = stand("fertig", bericht="Erledigt.")
    b.bis_zeigt("bericht", "Erledigt.")
    b.lesezeit_vorbei()
    b.sprich("Öffne Word")
    bis(lambda: len(rufe) == 3)
    b.ablauf.stopp()
    b.bis_zeigt("hinweis", "Angehalten.")
    b.ruhig()
    assert rufe == [("editor", "oeffnen"), ("word", "oeffnen"), ("word", "oeffnen")]
    assert "stopp" not in b.klient.verlauf


# --- Ende, Protokoll -----------------------------------------------------------------------


def test_schliessen_verwirft_die_aufnahme_und_danach_geht_nichts_mehr(b):
    b.ablauf.druck()
    b.ablauf.schliessen()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]
    b.ablauf.druck()
    b.ablauf.los()
    b.ablauf.stopp(zuruf=True)
    b.ablauf.verarbeite(np.zeros(4))
    b.ablauf.schliessen()
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]
    assert b.erkenner.gerufen == 0 and b.klient.verlauf == []


def test_schliessen_in_der_bedenkzeit_startet_nichts(buehne):
    b = buehne(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    beginn = time.monotonic()
    b.ablauf.schliessen()
    assert time.monotonic() - beginn < 2 and b.klient.verlauf == []


def test_schliessen_waehrend_das_mikrofon_oeffnet_laesst_es_nicht_offen(b):
    b.mikrofon.tore["beginnen"].zu()
    faden = threading.Thread(target=b.ablauf.druck)
    faden.start()
    assert b.mikrofon.tore["beginnen"].da.wait(5)
    b.ablauf.schliessen()
    b.mikrofon.tore["beginnen"].auf()
    faden.join(5)
    assert b.mikrofon.verlauf == ["beginnen", "verwerfen"]


def test_schliessen_wartet_nicht_endlos_auf_einen_haengenden_treiber(b, monkeypatch):
    monkeypatch.setattr(modul, "SCHLIESSEN_S", 0.05)
    b.mikrofon.tore["beenden"].zu()
    b.sprich(SATZ)
    assert b.mikrofon.tore["beenden"].da.wait(5)
    beginn = time.monotonic()
    b.ablauf.schliessen()
    assert time.monotonic() - beginn < 2


def test_ein_haengender_treiber_schneidet_beim_schliessen_keinen_stopp_ab(b, monkeypatch):
    monkeypatch.setattr(modul, "SCHLIESSEN_S", 0.01)
    b.gib_auftrag()
    b.mikrofon.tore["beenden"].zu()
    b.sprich(ZWEITER)
    assert b.mikrofon.tore["beenden"].da.wait(5)
    alter_stopp(b, LeitstelleWeg("weg"))
    oeffner = threading.Timer(0.1, b.klient.tore["stopp"].auf)
    oeffner.start()
    b.ablauf.schliessen()
    assert b.not_aus_gerufen == 1
    oeffner.join()


def test_schliessen_wartet_auch_auf_einen_haengenden_stopp_nicht_endlos(b, monkeypatch):
    monkeypatch.setattr(modul, "STOPP_ENDE_S", 0.05)
    b.gib_auftrag()
    alter_stopp(b, ANGEHALTEN)
    beginn = time.monotonic()
    b.ablauf.schliessen()
    assert time.monotonic() - beginn < 2


def test_kein_satz_und_kein_schluessel_im_log(b, caplog):
    caplog.set_level(logging.DEBUG)
    schluessel = "k" * 32
    geheim = f"{SATZ} {schluessel}"
    b.klient.staende["da-1"] = RuntimeError(geheim)
    b.sprich(SATZ)
    b.runden()
    b.klient.stopp_antworten = [RuntimeError(geheim)]
    b.not_aus_ergebnis = RuntimeError(geheim)
    b.ablauf.stopp()
    b.bis_zeigt("fehler", SELBST)
    for fehler in (RuntimeError(geheim), LeitstelleWeg(geheim), LeitstelleSagtNein("voll")):
        b.klient.auftrag_fehler = fehler
        b.sprich(SATZ)
        b.satz_vorbei()
    b.sprich(RuntimeError(geheim))
    b.satz_vorbei()
    offene = list(b.ablauf._offen)
    assert offene and "RuntimeError" in caplog.text
    for text in (caplog.text, repr(b.ablauf), repr(offene), repr(b.ablauf.letzte)):
        assert SATZ not in text and schluessel not in text


# --- Protokoll je Satz ---------------------------------------------------------------------

KENNWORT = "Kirschbaum"


@pytest.fixture
def mit_protokoll(buehne, tmp_path):
    """Eine Bühne mit Protokoll. ``zeilen`` beendet sie zuerst: Dann ist alles geschrieben."""
    datei = tmp_path / "protokoll.jsonl"

    def bauen(**angaben) -> Buehne:
        b = buehne(**{"protokoll": Protokoll(datei), **angaben})

        def zeilen() -> list[dict]:
            b.ende()
            for name in ("sprache-arbeiter", "sprache-protokoll"):      # erst wer einreiht, dann wer schreibt
                for faden in [f for f in threading.enumerate() if f.name == name]:
                    faden.join(5)
            return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()] if datei.exists() else []

        b.zeilen, b.datei = zeilen, datei
        return b

    return bauen


def test_eine_zeile_je_satz_ohne_den_satz(mit_protokoll):
    b = mit_protokoll()
    b.gib_auftrag(f"Öffne den Editor und schreibe {KENNWORT}")
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["programm"]) == ("uebergeben", "gehirn", None)
    assert KENNWORT not in b.datei.read_text(encoding="utf-8")


def test_die_zeile_nennt_messwerte_und_zeiten(mit_protokoll):
    def warten(ereignis, sekunden):
        if sekunden == 1.5:
            b.jetzt += 1.5
            return False
        return ereignis.wait(sekunden)

    b = mit_protokoll(bedenkzeit_s=1.5, warten=warten)
    b.erkenner.tor.zu()
    b.klient.tore["auftrag"].zu()
    b.sprich(Erkannt(SATZ, "de", -0.25, 0.125, geraten="en", anteil=0.5, dauer_s=2.0, durchgaenge=2, ort="dienst"))
    assert b.erkenner.tor.da.wait(5)
    b.jetzt += 2
    b.erkenner.tor.auf()
    assert b.klient.tore["auftrag"].da.wait(5)
    b.jetzt += 0.25
    b.klient.tore["auftrag"].auf()
    b.satz_vorbei()
    b.jetzt += 60                       # was danach geschieht, zählt nicht mehr
    (zeile,) = b.zeilen()
    del zeile["zeit"]
    assert zeile == {
        "ton_s": 0.1, "erkennung_s": 2.0, "durchgaenge": 2, "geraten": "en", "anteil": 0.5, "sprache": "de",
        "sicherheit": -0.25, "kein_ton": 0.125, "ort": "dienst", "spur": "gehirn", "ausgang": "uebergeben",
        "programm": None, "bis_start_ms": 3500, "seit_loslassen_ms": 3750}


def test_ohne_bekannten_ort_ist_er_in_der_zeile_leer(mit_protokoll):
    b = mit_protokoll()
    b.sprich(Erkannt(SATZ, "de", -0.25, 0.125))
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["ort"]) == ("uebergeben", None)


@pytest.mark.parametrize("satz, ausgang", [
    ("Stopp", "stopp"), ("Was ist fertig?", "bericht"), (Erkannt("", "de", -9.0, 1.0), "nichts_verstanden"),
    (Erkannt("Hm ja", "de", -1.0, 0.9), "kein_ton"), (Erkannt(SATZ, "de", -1.5, 0.0), "unsicher"),
    ("Vielen Dank fürs Zuschauen!", "floskel"), ("a" * 501, "zu_lang")],
    ids=["stopp", "bericht", "nichts_verstanden", "kein_ton", "unsicher", "floskel", "zu_lang"])
def test_was_kein_auftrag_wird_steht_mit_seinem_grund_da(mit_protokoll, satz, ausgang):
    b = mit_protokoll()
    b.klient.berichte = [{"text": "Erledigt (0)"}]
    b.sprich(satz)
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["bis_start_ms"]) == (ausgang, "keine", None)
    assert zeile["seit_loslassen_ms"] == 0 and zeile["ton_s"] == 0.1 and zeile["sprache"] == "de"


@pytest.mark.parametrize("fehler, ausgang", [
    (LeitstelleSagtNein("voll"), "abgelehnt"), (LeitstelleWeg("aus", ungewiss=False), "gehirn_weg"),
    (LeitstelleWeg("Zeit um"), "ungewiss"), (RuntimeError(KENNWORT), "ungewiss")],
    ids=["abgelehnt", "gehirn_weg", "zeit_um", "ausnahme"])
def test_eine_gescheiterte_uebergabe_steht_mit_ihrem_grund_da(mit_protokoll, fehler, ausgang):
    b = mit_protokoll()
    b.klient.auftrag_fehler = fehler
    b.sprich(SATZ)
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["bis_start_ms"]) == (ausgang, "gehirn", 0)


@pytest.mark.parametrize("antwort, ausgang", [
    (LeitstelleSagtNein("nicht_belegt"), "abgelehnt"), (LeitstelleWeg("Zeit um"), "gehirn_weg"), ({}, "fehler")],
    ids=["nein", "weg", "leer"])
def test_ein_bericht_der_nicht_kommt_steht_mit_seinem_grund_da(mit_protokoll, antwort, ausgang):
    b = mit_protokoll()
    b.klient.berichte = [antwort]
    b.sprich("Bericht")
    b.satz_vorbei()
    assert [z["ausgang"] for z in b.zeilen()] == [ausgang]


@pytest.mark.parametrize("wo", ["beginnen", "beenden", "erkennen"])
def test_ein_ausfall_von_mikrofon_oder_erkenner_ist_ein_fehler_ohne_messwerte(mit_protokoll, wo):
    b = mit_protokoll()
    if wo == "erkennen":
        b.sprich(ErkennerFehler("Das Modell fehlt."))
    else:
        b.mikrofon.fehler[wo] = AufnahmeFehler("Kein Ton.")
        b.ablauf.druck()
        b.ablauf.los()
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["erkennung_s"], zeile["durchgaenge"]) == ("fehler", "keine", None, None)
    assert zeile["ton_s"] == (0.1 if wo == "erkennen" else None)
    assert zeile["seit_loslassen_ms"] == (None if wo == "beginnen" else 0)


@pytest.mark.parametrize("ende", ["stopp", "anzeige_ausgefallen", "schliessen"])
@pytest.mark.parametrize("phase", ["aufnahme", "erkennen", "unsinn", "bedenkzeit"])
def test_ein_abgebrochener_satz_steht_als_abgebrochen_da(mit_protokoll, monkeypatch, phase, ende):
    monkeypatch.setattr(modul, "SCHLIESSEN_S", 0.05)
    b = mit_protokoll(bedenkzeit_s=30)
    if phase == "aufnahme":
        b.ablauf.druck()
    elif phase == "bedenkzeit":
        b.sprich(SATZ)
        b.bis_zeigt("verstanden", SATZ)
    else:
        b.erkenner.tor.zu()
        b.sprich(SATZ if phase == "erkennen" else Erkannt("", "de", -9.0, 1.0))
        assert b.erkenner.tor.da.wait(5)
    getattr(b.ablauf, ende)()
    b.erkenner.tor.auf()
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["bis_start_ms"]) == ("abgebrochen", "keine", None)
    assert zeile["seit_loslassen_ms"] == (None if phase == "aufnahme" else 0)


def test_ein_ersetzter_satz_und_sein_nachfolger_haben_je_eine_zeile(mit_protokoll):
    b = mit_protokoll(bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    b.sprich("Stopp")
    b.bis_zeigt("hinweis", ANGEHALTEN["text"])
    assert [z["ausgang"] for z in b.zeilen()] == ["abgebrochen", "stopp"]


@pytest.mark.parametrize("grund, gehalten_s, ausgaenge", [
    ("zu_kurz", 0.1, []), ("zu_kurz", 0.31, []),        # gemessen hat der Tastenwächter, etwas früher
    ("kombination", 0.1, []), ("kombination", 0.4, ["abgebrochen"]), ("zu_lang", 60, ["zu_lang"])])
def test_verworfene_aufnahmen_zaehlen_nur_wenn_jemand_gesprochen_haben_kann(mit_protokoll, grund, gehalten_s, ausgaenge):
    """Sonst schriebe mit ``strg_rechts`` jedes Kopieren eine Zeile."""
    b = mit_protokoll()
    b.ablauf.druck()
    b.jetzt += gehalten_s
    b.ablauf.abbruch(grund)
    b.satz_vorbei()
    assert [z["ausgang"] for z in b.zeilen()] == ausgaenge


@pytest.mark.parametrize("gehalten_s, ausgaenge", [(0.1, ["uebergeben"]), (0.4, ["uebergeben", "abgebrochen"])])
def test_ob_jemand_gesprochen_hat_sagt_allein_die_dauer(mit_protokoll, gehalten_s, ausgaenge):
    """Ist etwas offen, zeigt auch eine kurze Kombination einen Hinweis. Gesprochen hat trotzdem niemand."""
    b = mit_protokoll()
    b.gib_auftrag()
    b.ablauf.druck()
    b.jetzt += gehalten_s
    b.ablauf.abbruch("kombination")
    assert ANDERE_TASTE in b.texte("hinweis")
    b.satz_vorbei()
    assert [z["ausgang"] for z in b.zeilen()] == ausgaenge


def test_laesst_sich_das_mikrofon_nach_dem_antippen_nicht_schliessen_steht_es_da(mit_protokoll):
    b = mit_protokoll()
    b.mikrofon.fehler["verwerfen"] = AufnahmeFehler(NICHT_ZU)
    b.ablauf.druck()
    b.ablauf.abbruch("zu_kurz")
    b.satz_vorbei()
    assert [z["ausgang"] for z in b.zeilen()] == ["fehler"]


def test_auch_beim_schliessen_geht_keine_zeile_verloren(mit_protokoll):
    """Der Arbeiter ist da schon weg."""
    b = mit_protokoll()
    b.mikrofon.tore["beginnen"].zu()
    b.mikrofon.fehler["beginnen"] = AufnahmeFehler("Geht nicht auf.")
    taste = threading.Thread(target=b.ablauf.druck)
    taste.start()
    assert b.mikrofon.tore["beginnen"].da.wait(5)
    b.ablauf.schliessen()
    b.mikrofon.tore["beginnen"].auf()
    taste.join(5)
    assert [z["ausgang"] for z in b.zeilen()] == ["fehler"]


def test_verarbeite_schreibt_auch_eine_zeile(mit_protokoll):
    b = mit_protokoll()
    b.erkenner.saetze.append(SATZ)
    b.ablauf.verarbeite(np.zeros(8000, dtype="float32"))
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["ton_s"], zeile["seit_loslassen_ms"]) == ("uebergeben", 0.5, 0)


def test_ein_schreibfehler_haelt_keinen_satz_auf(mit_protokoll, caplog):
    b = mit_protokoll()
    b.datei.mkdir()
    b.gib_auftrag()
    b.gib_auftrag(ZWEITER)
    b.ende()
    assert b.klient.auftraege == [SATZ, ZWEITER] and b.texte("fehler") == []
    assert "Protokoll" in caplog.text and SATZ not in caplog.text


class HaengendesProtokoll:
    def __init__(self) -> None:
        self.tor = Tor()
        self.tor.zu()

    def schreibe(self, **werte) -> None:
        self.tor.durch()


def test_haengt_das_schreiben_kommt_ein_gesprochenes_stopp_trotzdem_an(buehne):
    protokoll = HaengendesProtokoll()
    b = buehne(protokoll=protokoll)
    try:
        b.sprich(Erkannt("", "de", -9.0, 1.0))
        assert protokoll.tor.da.wait(5)
        b.satz_vorbei()
        b.sprich("Stopp")
        b.bis_zeigt("hinweis", ANGEHALTEN["text"])
        assert b.klient.verlauf == ["stopp"] and b.mikrofon.verlauf == ["beginnen", "beenden"] * 2
        b.mikrofon.fehler["beginnen"] = AufnahmeFehler("Geht nicht auf.")
        beginn = time.monotonic()
        b.ablauf.druck()                # auch der Tasten-Faden wartet nicht
        assert time.monotonic() - beginn < 1
        b.gib_auftrag()
    finally:
        protokoll.tor.auf()


def test_ein_haengendes_schreiben_haelt_das_beenden_nicht_auf(buehne, monkeypatch):
    monkeypatch.setattr(modul, "PROTOKOLL_ENDE_S", 0.05, raising=False)
    protokoll = HaengendesProtokoll()
    b = buehne(protokoll=protokoll)
    try:
        b.sprich(SATZ)
        assert protokoll.tor.da.wait(5)
        beginn = time.monotonic()
        b.ablauf.schliessen()
        assert time.monotonic() - beginn < 2
    finally:
        protokoll.tor.auf()
        monkeypatch.undo()


def test_schliessen_wartet_auf_die_letzte_zeile(buehne):
    geschrieben = []

    class Traege:
        def schreibe(self, **werte):
            time.sleep(0.2)
            geschrieben.append(werte["ausgang"])

    b = buehne(protokoll=Traege(), bedenkzeit_s=30)
    b.sprich(SATZ)
    b.bis_zeigt("verstanden", SATZ)
    b.ablauf.schliessen()
    assert geschrieben == ["abgebrochen"]


def test_geschrieben_wird_ohne_sperre_und_nur_im_eigenen_faden(buehne):
    """Hängt die Platte, müssen Esc, der Arbeiter und der Verfolger weiter gehen."""
    frei, faeden = [], []

    class Langsam:
        def schreibe(self, **werte):
            faeden.append(threading.current_thread().name)

            def greif():
                frei.append(b.ablauf._sperre.acquire(timeout=2))
                if frei[-1]:
                    b.ablauf._sperre.release()

            anderer = threading.Thread(target=greif)
            anderer.start()
            anderer.join(5)

    b = buehne(protokoll=Langsam())
    b.gib_auftrag()
    for satz in ("Stopp", Erkannt("", "de", -9.0, 1.0), RuntimeError("x")):
        b.sprich(satz)
        b.satz_vorbei()
        bis(lambda: b.ablauf._halt_bei is None, "Ende des Stopps")
    b.mikrofon.fehler["beginnen"] = AufnahmeFehler("Geht nicht auf.")
    b.ablauf.druck()
    b.ende()
    assert frei == [True] * 5 and faeden == ["sprache-protokoll"] * 5


# --- Protokoll der schnellen Spur ----------------------------------------------------------


@pytest.mark.parametrize("wartezeit_ms, bis_start_ms", [(250, 2250), (0, 2000), (None, None)])
def test_die_zeile_eines_befehls_kommt_mit_seinem_ausgang(mit_protokoll, wartezeit_ms, bis_start_ms):
    b = mit_protokoll(schnell=Spur())
    b.erkenner.tor.zu()
    b.sprich(Erkannt(SATZ, "de", -0.25, 0.125, dauer_s=2.0, durchgaenge=1))
    assert b.erkenner.tor.da.wait(5)
    b.jetzt += 2
    b.erkenner.tor.auf()
    bis(lambda: b.spur.laufend)
    b.satz_vorbei()
    b.jetzt += 1.5
    b.spur.ende("geoeffnet", wartezeit_ms=wartezeit_ms)
    b.jetzt += 60
    (zeile,) = b.zeilen()
    assert (zeile["spur"], zeile["ausgang"], zeile["programm"]) == ("schnell", "geoeffnet", "editor")
    assert (zeile["bis_start_ms"], zeile["seit_loslassen_ms"]) == (bis_start_ms, 3500)
    assert (zeile["erkennung_s"], zeile["sprache"], zeile["ton_s"]) == (2.0, "de", 0.1)


@pytest.mark.parametrize("satz, angaben, erwartet", [
    (SATZ, {"not_aus_liegt": lambda: True}, ("not_aus", "keine", None)),
    ("Öffne Xylofon", {}, ("unbekanntes_programm", "keine", None)),
    (AUFTRAG, {}, ("gehirn_weg", "gehirn", None))], ids=["not_aus", "unbekannt", "gehirn_weg"])
def test_was_gar_nicht_erst_startet_steht_mit_seinem_grund_da(mit_protokoll, satz, angaben, erwartet):
    b = mit_protokoll(schnell=Spur(), **angaben)
    b.klient.da = False
    b.sprich(satz)
    b.satz_vorbei()
    (zeile,) = b.zeilen()
    assert (zeile["ausgang"], zeile["spur"], zeile["programm"]) == erwartet and zeile["bis_start_ms"] is None
    assert "Xylofon" not in b.datei.read_text(encoding="utf-8")


def test_belegt_vor_der_uebergabe_und_kein_faden_haben_auch_eine_zeile(mit_protokoll):
    b = mit_protokoll(schnell=Spur())
    b.spur.geloest, b.spur.kein_faden = False, True
    for satz in (AUFTRAG, SATZ):
        b.sprich(satz)
        b.satz_vorbei()
    assert [(z["ausgang"], z["spur"], z["programm"], z["bis_start_ms"]) for z in b.zeilen()] == [
        ("belegt", "gehirn", None, None), ("gescheitert", "schnell", "editor", None)]


def test_auch_beim_schliessen_hat_jeder_befehl_genau_eine_zeile(mit_protokoll):
    b = mit_protokoll(schnell=Spur())
    b.befiehl()
    b.befiehl(ZWEITER)
    b.spur.ende("abgeloest", "")
    assert [(z["ausgang"], z["programm"]) for z in b.zeilen()] == [("abgeloest", "editor"), ("abgebrochen", "chrome")]

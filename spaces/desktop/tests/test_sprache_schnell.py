"""Schnelle Spur: startet das verstandene Programm und bucht es, mit Attrappe statt Windows und eigenem Aufgabenbuch.

Gewartet wird auf Ereignisse, nie auf feste Pausen. Am Ende jedes Tests ist kein Faden mehr übrig.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.desktop import app_start, aufgaben
from spaces.desktop.app_start import PROGRAMME, AppFehler
from spaces.desktop.sprache import schnell as modul
from spaces.desktop.sprache.befehle import Befehl
from spaces.desktop.sprache.protokoll import AUSGAENGE
from spaces.desktop.sprache.schnell import Ausgang, SchnelleSpur

WORD, EXCEL, CHROME = Befehl("word", "oeffnen"), Befehl("excel", "oeffnen"), Befehl("chrome", "oeffnen")
WORD_VOR = Befehl("word", "vorholen")
NOT_AUS = "Der Not-Aus ist gesetzt. Nichts gestartet. Zum Weitermachen die Datei STOP im Aufgaben-Ordner löschen."
BELEGT = "Es läuft gerade eine andere Desktop-Aufgabe. Nichts gestartet. Anhalten: „Stopp“ sagen."
NICHT_ABGESCHLOSSEN = ("Der vorige Befehl ist noch nicht abgeschlossen. Nichts gestartet. Bitte gleich noch einmal "
                       "sprechen.")
UNERWARTET = "Word ließ sich nicht öffnen: Es gab einen unerwarteten Fehler."
BUCH_KAPUTT = "Word ließ sich nicht öffnen: Das Aufgabenbuch lässt sich gerade nicht lesen oder schreiben."
GEHEIM = "Kirschbaum"

OFFEN = {"getan": "gestartet", "fenster_da": True, "vorn": True, "verdeckt_von": None, "gesperrt_uebersprungen": 0}
OHNE_FENSTER = OFFEN | {"fenster_da": False, "vorn": False}
VORGEHOLT = OFFEN | {"getan": "vorgeholt"}


def bis(bedingung, was="") -> None:
    ende = time.monotonic() + 5
    while not bedingung():
        assert time.monotonic() < ende, f"kam nicht: {was}"
        time.sleep(0.001)


class Rufe:
    """Nimmt die Ausgänge an, in der Reihenfolge, in der sie kommen."""

    def __init__(self) -> None:
        self.alle: list[tuple[str, Ausgang]] = []
        self.faeden: list[int] = []

    def fuer(self, name: str):
        def fertig(ausgang: Ausgang) -> None:
            self.faeden.append(threading.get_ident())
            self.alle.append((name, ausgang))
        return fertig

    def warte(self, name: str = "a") -> Ausgang:
        bis(lambda: any(n == name for n, _ in self.alle), f"Ausgang {name}")
        return next(a for n, a in self.alle if n == name)


class Starter:
    """Steht für ``app_start.ausfuehren``. Ein Programm in ``warten`` bekommt kein Fenster, bis ``darf`` nein sagt."""

    def __init__(self, ergebnis=OFFEN, *, warten=(), waehrend=lambda: None) -> None:
        self.ergebnis, self.warten, self.waehrend = ergebnis, warten, waehrend
        self.rufe: list[tuple[str, str]] = []

    def __call__(self, programm, modus, *, darf):
        self.rufe.append((programm, modus))
        self.waehrend()
        if programm in self.warten:
            bis(lambda: not darf(), "darf sagt nein")
            return OHNE_FENSTER
        if isinstance(self.ergebnis, BaseException):
            raise self.ergebnis
        return self.ergebnis


@pytest.fixture(autouse=True)
def buch(tmp_path):
    """Der Ordner des Tests. Kein Test erreicht Windows oder das echte Aufgabenbuch.

    Die schnelle Spur fängt Fehler ab. Darum wird jeder Versuch hier vermerkt und am Ende gemeldet. Lebt dann noch ein
    Faden, bleiben Attrappen und Ordner stehen: Er soll auch danach nichts Echtes erreichen.
    """
    mp, versuche, ordner = pytest.MonkeyPatch(), [], tmp_path / "buch"
    vorher = set(threading.enumerate())

    def verboten(name):
        def ruf(*_, **__):
            versuche.append(name)
            raise AssertionError(f"{name} darf im Test nicht laufen")
        return ruf

    for name in ("ausfuehren", "starten", "nach_vorn", "fenster_von", "programmdatei"):
        mp.setattr(app_start, name, verboten(name))
    # Die Vorgabe wurde beim Laden gebunden und ist noch die echte Funktion.
    mp.setitem(SchnelleSpur.__init__.__kwdefaults__, "starten", verboten("Vorgabe für starten"))
    mp.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(ordner))
    mp.delenv("LOCALAPPDATA", raising=False)
    echter_ordner = aufgaben.ordner

    def nur_im_test(env=None):
        pfad = echter_ordner(env)
        if pfad != ordner:
            versuche.append("fremdes Aufgabenbuch")
            raise AssertionError("Das ist nicht der Ordner des Tests")
        return pfad

    mp.setattr(aufgaben, "ordner", nur_im_test)
    yield ordner
    ende = time.monotonic() + 10
    for faden in set(threading.enumerate()) - vorher:
        faden.join(max(0.0, ende - time.monotonic()))
    uebrig = [f.name for f in set(threading.enumerate()) - vorher]
    assert not uebrig, f"Fäden übrig: {uebrig}"
    mp.undo()
    assert not versuche, versuche


@pytest.fixture
def baue(buch):
    """Baut eine schnelle Spur und schließt sie am Ende; ``tor`` geht vorher auf, auch wenn der Test scheitert."""
    spuren, tore = [], []

    def bau(starten, *, trocken=False) -> SchnelleSpur:
        spuren.append(SchnelleSpur(trocken=trocken, starten=starten))
        return spuren[-1]

    def tor() -> threading.Event:
        tore.append(threading.Event())
        return tore[-1]

    bau.tor = tor
    yield bau
    for offen in tore:
        offen.set()
    for spur in spuren:
        spur.schliessen(10)


@pytest.fixture
def rufe() -> Rufe:
    return Rufe()


@pytest.fixture
def ohne_pause(monkeypatch):
    """Schlafen kostet nichts und wird mitgeschrieben."""
    pausen: list[float] = []
    monkeypatch.setattr(modul, "time", SimpleNamespace(monotonic=time.monotonic, sleep=pausen.append))
    return pausen


def eintraege(buch: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(buch.glob("dt-*.json"))]


def stop(buch: Path) -> None:
    buch.mkdir(parents=True, exist_ok=True)
    (buch / "STOP").touch()


# --- Je Ausgang ein Text und ein Stand im Buch --------------------------------------------


@pytest.mark.parametrize(("befehl", "ergebnis", "code", "text", "im_schritt"), [
    (WORD, OFFEN, "geoeffnet", "Word ist offen.", "gestartet"),
    (WORD, OFFEN | {"verdeckt_von": "notepad"}, "geoeffnet",
     "Word ist offen. Ein anderes Fenster liegt darüber.", "gestartet, verdeckt von notepad"),
    (WORD, OFFEN | {"vorn": False}, "geoeffnet",
     "Word ist offen. Das Fenster kam nicht nach vorn.", "gestartet, Fenster nicht vorn"),
    (WORD, VORGEHOLT, "vorgeholt", "Word ist vorn.", "vorgeholt"),
    (WORD_VOR, VORGEHOLT, "vorgeholt", "Word ist vorn.", "vorgeholt"),
    (WORD_VOR, VORGEHOLT | {"verdeckt_von": "notepad"}, "vorgeholt",
     "Word ist vorn. Ein anderes Fenster liegt darüber.", "vorgeholt, verdeckt von notepad"),
    (WORD, OHNE_FENSTER, "gestartet_ohne_fenster",
     "Word ist gestartet, das Fenster ist noch nicht zu sehen.", "gestartet, kein Fenster erschienen"),
])
def test_gelungen(baue, rufe, buch, befehl, ergebnis, code, text, im_schritt):
    starter = Starter(ergebnis)
    baue(starter).beginne(befehl, rufe.fuer("a"))
    ausgang = rufe.warte()
    assert (ausgang.code, ausgang.art, ausgang.text) == (code, "hinweis", text)
    assert ausgang.wartezeit_ms is not None and 0 <= ausgang.wartezeit_ms < 5000
    assert starter.rufe == [(befehl.programm, befehl.modus)]
    (aufgabe,) = eintraege(buch)
    assert (aufgabe["zustand"], aufgabe["ergebnis"], aufgabe["trocken"]) == ("fertig", text, False)
    (schritt,) = aufgabe["schritte"]
    assert (schritt["art"], schritt["angaben"]) == ("app", {"programm": "word", "modus": befehl.modus})
    assert (schritt["ok"], schritt["echt"], schritt["meldung"]) == (True, True, im_schritt)


@pytest.mark.parametrize(("befehl", "ergebnis", "text"), [
    (WORD_VOR, {"getan": "nicht_offen", "fenster_da": False, "vorn": False}, "Word ist nicht offen."),
    (WORD_VOR, {"getan": "nicht_vorn", "fenster_da": True, "vorn": False}, "Word ist offen, kam aber nicht nach vorn."),
    (WORD, {"getan": "nicht_vorn", "fenster_da": True, "vorn": False}, "Word ist offen, kam aber nicht nach vorn."),
    (WORD, AppFehler(f"programm_fehlt: {GEHEIM}"),
     "Word ließ sich nicht öffnen: Es ist auf diesem Rechner nicht installiert."),
    (WORD, AppFehler(f"fenster_unlesbar: {GEHEIM}"),
     "Word ließ sich nicht öffnen: Die Liste der offenen Fenster ist gerade nicht lesbar."),
    (WORD_VOR, AppFehler("fenster_unlesbar: x"),
     "Word ließ sich nicht nach vorn holen: Die Liste der offenen Fenster ist gerade nicht lesbar."),
    (WORD, AppFehler(GEHEIM), UNERWARTET),
    (WORD, FileNotFoundError(2, GEHEIM, f"C:\\{GEHEIM}\\winword.exe"),
     "Word ließ sich nicht öffnen: Windows hat das Programm nicht gestartet."),
    (WORD_VOR, OSError(GEHEIM), "Word ließ sich nicht nach vorn holen: Es gab einen unerwarteten Fehler."),
    (WORD, ValueError(GEHEIM), UNERWARTET),
    (WORD, {"getan": GEHEIM}, UNERWARTET),
    (WORD, None, UNERWARTET),
], ids=str)
def test_gescheitert(baue, rufe, buch, caplog, befehl, ergebnis, text):
    caplog.set_level(logging.DEBUG)
    baue(Starter(ergebnis)).beginne(befehl, rufe.fuer("a"))
    assert rufe.warte() == Ausgang("gescheitert", "fehler", text, None)
    (aufgabe,) = eintraege(buch)
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("fehlgeschlagen", text)
    (schritt,) = aufgabe["schritte"]
    assert (schritt["ok"], schritt["echt"], schritt["meldung"]) == (False, True, text)
    assert GEHEIM not in caplog.text + json.dumps(aufgabe)


@pytest.mark.parametrize(("befehl", "vorhaben"), [(WORD, "Word öffnen"), (WORD_VOR, "Word nach vorn holen")])
def test_trocken_ruft_windows_nie(baue, rufe, buch, befehl, vorhaben):
    starter = Starter()
    baue(starter, trocken=True).beginne(befehl, rufe.fuer("a"))
    text = f"Trockenlauf: {vorhaben}. Nichts ausgeführt."
    assert rufe.warte() == Ausgang("trocken", "hinweis", text, None) and starter.rufe == []
    (aufgabe,) = eintraege(buch)
    assert (aufgabe["aufgabe"], aufgabe["zustand"], aufgabe["trocken"]) == (f"Sprache: {vorhaben}", "fertig", True)
    assert [(s["ok"], s["echt"]) for s in aufgabe["schritte"]] == [(True, False)]


def test_belegt_wenn_eine_fremde_aufgabe_laeuft(baue, rufe, buch):
    fremde = aufgaben.beginnen("Probe", trocken=True)
    starter = Starter()
    baue(starter).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte() == Ausgang("belegt", "hinweis", BELEGT, None) and starter.rufe == []
    assert [(a["id"], a["zustand"]) for a in eintraege(buch)] == [(fremde["id"], "laeuft")]


def test_not_aus_vor_dem_buchen(baue, rufe, buch):
    stop(buch)
    starter = Starter()
    baue(starter).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte() == Ausgang("not_aus", "fehler", NOT_AUS, None)
    assert starter.rufe == [] and eintraege(buch) == []


@pytest.mark.parametrize("trocken", [False, True])
def test_not_aus_zwischen_buchen_und_start_haelt_auf(baue, rufe, buch, monkeypatch, trocken):
    buchen = aufgaben.schritt_beginnen

    def dann_stop(*args, **kwargs):
        ergebnis = buchen(*args, **kwargs)
        stop(buch)
        return ergebnis

    monkeypatch.setattr(aufgaben, "schritt_beginnen", dann_stop)
    starter = Starter()
    baue(starter, trocken=trocken).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte() == Ausgang("not_aus", "fehler", NOT_AUS, None) and starter.rufe == []
    (aufgabe,) = eintraege(buch)
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("abgebrochen", NOT_AUS)
    assert [(s["ok"], s["echt"], s["meldung"]) for s in aufgabe["schritte"]] == [(False, False, NOT_AUS)]


def test_not_aus_waehrend_des_wartens_heisst_angehalten(baue, rufe, buch):
    """Gestartet ist da schon etwas. „Nichts gestartet“ wäre falsch."""
    baue(Starter(warten=("word",), waehrend=lambda: stop(buch))).beginne(WORD, rufe.fuer("a"))
    ausgang = rufe.warte()
    assert (ausgang.code, ausgang.art, ausgang.text) == ("abgebrochen", "hinweis", "Angehalten.")
    assert ausgang.wartezeit_ms is not None
    (aufgabe,) = eintraege(buch)
    assert (aufgabe["zustand"], aufgabe["ergebnis"]) == ("abgebrochen", "Angehalten.")
    assert [(s["ok"], s["echt"], s["meldung"]) for s in aufgabe["schritte"]] == [
        (True, True, "gestartet, kein Fenster erschienen")]


def test_beendet_jemand_die_aufgabe_endet_das_warten_und_sein_eintrag_bleibt(baue, rufe, buch, caplog):
    def beenden():
        aufgaben.beenden(aufgaben.letzte()["id"], zustand="abgebrochen", ergebnis="Von außen beendet.")

    baue(Starter(warten=("word",), waehrend=beenden)).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte().code == "abgebrochen"
    assert [(a["zustand"], a["ergebnis"]) for a in eintraege(buch)] == [("abgebrochen", "Von außen beendet.")]
    assert caplog.records == []


def test_laeuft_die_aufgabe_beim_warten_ab_hat_niemand_angehalten(baue, rufe, buch, monkeypatch):
    """So nach einem Ruhezustand: Der Rechner wacht auf, und die zehn Minuten sind um."""
    def verschlafen():
        monkeypatch.setattr(aufgaben, "_jetzt", lambda: time.time() + aufgaben.LAUFZEIT_SEKUNDEN + 1)

    baue(Starter(warten=("word",), waehrend=verschlafen)).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte().code == "gestartet_ohne_fenster"
    assert [a["zustand"] for a in eintraege(buch)] == ["abgelaufen"]


# --- Anhalten -----------------------------------------------------------------------------


def test_anhalten_beendet_das_warten(baue, rufe, buch):
    starter = Starter(warten=("word",))
    spur = baue(starter)
    assert not spur.laeuft() and not spur.halte_an()
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.rufe, "Start")
    assert spur.laeuft() and spur.halte_an()
    ausgang = rufe.warte()
    assert (ausgang.code, ausgang.art, ausgang.text) == ("abgebrochen", "hinweis", "Angehalten.")
    assert not spur.laeuft() and not spur.halte_an()
    assert [a["zustand"] for a in eintraege(buch)] == ["abgebrochen"]


@pytest.mark.parametrize("stelle", ["beginnen", "schritt_beginnen", "noch_erlaubt"])
@pytest.mark.parametrize("grund", ["halt", "neuer"])
def test_halt_oder_abloesung_vor_dem_start_startet_nichts(baue, rufe, buch, monkeypatch, stelle, grund):
    """Das Buch hängt an ``stelle``. Was währenddessen kommt, hält den Start noch auf."""
    da, weiter, echt = threading.Event(), baue.tor(), getattr(aufgaben, stelle)

    def haengt(*args, **kwargs):
        ergebnis = echt(*args, **kwargs)
        if not da.is_set():
            da.set()
            assert weiter.wait(10)
        return ergebnis

    monkeypatch.setattr(aufgaben, stelle, haengt)
    starter = Starter()
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    assert da.wait(5)
    if grund == "halt":
        assert spur.halte_an()
        weiter.set()
        assert rufe.warte() == Ausgang("abgebrochen", "hinweis", "Angehalten.", None) and starter.rufe == []
    else:
        spur.beginne(EXCEL, rufe.fuer("b"))
        weiter.set()
        assert rufe.warte() == Ausgang("abgeloest", "hinweis", "", None)
        assert rufe.warte("b").code == "geoeffnet" and starter.rufe == [("excel", "oeffnen")]
    erste = eintraege(buch)[0]
    assert erste["zustand"] == "abgebrochen" and erste["ergebnis"]
    assert all((s["ok"], s["echt"]) == (False, False) for s in erste["schritte"])


# --- Ablösen ------------------------------------------------------------------------------


def test_ein_neuer_befehl_loest_das_warten_ab(baue, rufe, buch):
    starter = Starter(warten=("word",))
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.rufe, "Start")
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet"
    erster = rufe.warte()
    assert (erster.code, erster.text) == ("abgeloest", "") and erster.wartezeit_ms is not None
    erste, zweite = eintraege(buch)
    assert (erste["aufgabe"], erste["zustand"]) == ("Sprache: Word öffnen", "fertig")
    assert (zweite["aufgabe"], zweite["zustand"]) == ("Sprache: Excel öffnen", "fertig")
    assert [(s["ok"], s["echt"]) for s in erste["schritte"]] == [(True, True)]


class HaengtImStart:
    """Das erste Programm kehrt erst zurück, wenn ``weiter`` aufgeht, und fragt ``darf`` bis dahin nicht."""

    def __init__(self, weiter: threading.Event) -> None:
        self.weiter, self.gestartet = weiter, []

    def __call__(self, programm, modus, *, darf):
        self.gestartet.append(programm)
        if len(self.gestartet) > 1:
            return OFFEN
        assert self.weiter.wait(10)
        return OHNE_FENSTER


def test_von_drei_schnellen_befehlen_laeuft_am_ende_der_letzte(baue, rufe, buch, monkeypatch):
    """Der mittlere wartet noch auf den ersten, wenn der dritte kommt. Auch der dritte wartet dann auf den ersten."""
    monkeypatch.setattr(modul, "ABLOESEN_S", 60)
    starter = HaengtImStart(baue.tor())
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.gestartet, "Start")
    spur.beginne(EXCEL, rufe.fuer("b"))
    spur.beginne(CHROME, rufe.fuer("c"))
    assert rufe.warte("b") == Ausgang("abgeloest", "hinweis", "", None)
    assert [n for n, _ in rufe.alle] == ["b"] and spur.laeuft()
    starter.weiter.set()
    assert rufe.warte("c").code == "geoeffnet" and rufe.warte("a").code == "abgeloest"
    assert starter.gestartet == ["word", "chrome"] and [a["zustand"] for a in eintraege(buch)] == ["fertig", "fertig"]


def test_wird_der_vorgaenger_nicht_fertig_ist_belegt(baue, rufe, buch, monkeypatch):
    assert modul.ABLOESEN_S == 2.0
    monkeypatch.setattr(modul, "ABLOESEN_S", 0.05)
    starter = HaengtImStart(baue.tor())
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.gestartet, "Start")
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b") == Ausgang("belegt", "hinweis", NICHT_ABGESCHLOSSEN, None)
    assert starter.gestartet == ["word"] and len(eintraege(buch)) == 1
    starter.weiter.set()
    assert rufe.warte("a").code == "abgeloest"


def test_anhalten_trifft_auch_den_der_auf_seinen_vorgaenger_wartet(baue, rufe, monkeypatch):
    monkeypatch.setattr(modul, "ABLOESEN_S", 60)
    starter = HaengtImStart(baue.tor())
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.gestartet, "Start")
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert spur.halte_an()
    assert rufe.warte("b") == Ausgang("abgebrochen", "hinweis", "Angehalten.", None)
    starter.weiter.set()
    assert rufe.warte("a").code == "abgeloest"          # der erste Grund gilt


def test_loese_ab_wartet_bis_die_aufgabe_geschlossen_ist(baue, rufe, buch):
    starter = Starter(warten=("word",))
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.rufe, "Start")
    assert spur.loese_ab() and not spur.laeuft()
    assert [a["zustand"] for a in eintraege(buch)] == ["fertig"]        # schon jetzt, nicht erst mit ``fertig``
    assert rufe.warte().code == "abgeloest"
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet"


def test_loese_ab_ohne_lauf_fasst_das_buch_nicht_an(baue, buch, monkeypatch):
    monkeypatch.setattr(modul, "aufgaben", None)
    assert baue(Starter()).loese_ab() and not buch.exists()


def test_loese_ab_wartet_nicht_laenger_als_vorgesehen(baue, rufe, monkeypatch):
    monkeypatch.setattr(modul, "ABLOESEN_S", 0.05)
    starter = HaengtImStart(baue.tor())
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.gestartet, "Start")
    assert not spur.loese_ab() and spur.laeuft()
    starter.weiter.set()
    assert rufe.warte().code == "abgeloest" and spur.loese_ab()


# --- Das Buch hakt ------------------------------------------------------------------------


@pytest.mark.parametrize(("befehl", "ergebnis", "code"), [
    (WORD, OFFEN, "geoeffnet"), (WORD_VOR, {"getan": "nicht_offen"}, "gescheitert")])
def test_gesperrtes_buch_aendert_den_ausgang_nicht(baue, rufe, buch, monkeypatch, caplog, ohne_pause, befehl, ergebnis,
                                                  code):
    versuche = []

    def gesperrt(pfad, aufgabe):
        versuche.append(aufgabe["zustand"])
        raise PermissionError(13, GEHEIM, str(pfad))

    baue(Starter(ergebnis, waehrend=lambda: monkeypatch.setattr(aufgaben, "_schreiben", gesperrt))).beginne(
        befehl, rufe.fuer("a"))
    ausgang = rufe.warte()
    assert ausgang.code == code and "buch" not in ausgang.text.lower()
    # Fünf Versuche für den Schritt und danach fünf für die Aufgabe.
    assert versuche[:5] == ["laeuft"] * 5 and len(versuche) == 10 and "laeuft" not in versuche[5:]
    assert ohne_pause == [0.2] * 8
    assert [r.levelno for r in caplog.records] == [logging.WARNING] * 2 and "PermissionError" in caplog.text
    assert GEHEIM not in caplog.text and str(buch) not in caplog.text


@pytest.mark.parametrize("wo", ["_schreiben", "lesen"])
def test_ein_kurz_gesperrtes_buch_wird_doch_geschlossen(baue, rufe, buch, monkeypatch, caplog, ohne_pause, wo):
    """Beim Lesen macht das Buch aus der Sperre einen eigenen Fehler."""
    echt, scharf, uebrig = getattr(aufgaben, wo), threading.Event(), [4]
    fehler = PermissionError(13, "x") if wo == "_schreiben" else aufgaben.AufgabenFehler("aufgabenbuch_unlesbar: x")

    def erst_gesperrt(*args, **kwargs):
        if scharf.is_set() and uebrig[0]:
            uebrig[0] -= 1
            raise fehler
        return echt(*args, **kwargs)

    monkeypatch.setattr(aufgaben, wo, erst_gesperrt)
    # Nach „vorgeholt“ fragt niemand mehr ins Buch: Die vier Fehler treffen das Schließen.
    baue(Starter(VORGEHOLT, waehrend=scharf.set)).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte().code == "vorgeholt" and caplog.records == [] and ohne_pause == [0.2] * 4
    (aufgabe,) = eintraege(buch)
    assert aufgabe["zustand"] == "fertig" and aufgabe["schritte"][0]["ok"] is True


class Riegel:
    """Solange er ``zu`` ist, lässt sich im Aufgabenbuch nichts schreiben."""

    def __init__(self, monkeypatch) -> None:
        self.zu, self.versuche, self._schreiben = False, 0, aufgaben._schreiben
        monkeypatch.setattr(aufgaben, "_schreiben", self._schreibe)

    def _schreibe(self, pfad, aufgabe) -> None:
        if self.zu:
            self.versuche += 1
            raise PermissionError(13, GEHEIM, str(pfad))
        self._schreiben(pfad, aufgabe)

    def schliessen(self) -> None:
        self.zu = True


@pytest.fixture
def offen_geblieben(baue, rufe, buch, monkeypatch, ohne_pause):
    """Word ist gestartet, aber seine Aufgabe ließ sich nicht schließen. Der Riegel ist noch zu."""
    riegel = Riegel(monkeypatch)
    spur = baue(Starter(waehrend=riegel.schliessen))
    spur.beginne(WORD, rufe.fuer("a"))
    assert rufe.warte().code == "geoeffnet" and [a["zustand"] for a in eintraege(buch)] == ["laeuft"]
    ohne_pause.clear()
    riegel.versuche = 0
    spur._starten.waehrend = lambda: None
    return spur, riegel


def test_der_naechste_befehl_schliesst_eine_offen_gebliebene_aufgabe(offen_geblieben, rufe, buch):
    spur, riegel = offen_geblieben
    riegel.zu = False
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet"
    assert [(a["zustand"], a["ergebnis"]) for a in eintraege(buch)] == [
        ("fertig", "Word ist offen."), ("fertig", "Excel ist offen.")]


def test_geht_es_wieder_nicht_liegt_es_am_buch_und_nicht_an_einer_anderen_aufgabe(offen_geblieben, rufe, caplog,
                                                                                 ohne_pause):
    spur, riegel = offen_geblieben
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b") == Ausgang("gescheitert", "fehler", BUCH_KAPUTT.replace("Word", "Excel"), None)
    assert not spur.loese_ab() and not spur.laeuft()
    assert riegel.versuche == 2 and ohne_pause == []        # je Anlass nur einer
    assert spur._starten.rufe == [("word", "oeffnen")] and GEHEIM not in caplog.text
    riegel.zu = False
    spur.beginne(EXCEL, rufe.fuer("c"))
    assert rufe.warte("c").code == "geoeffnet"


def test_loese_ab_schliesst_eine_offen_gebliebene_aufgabe(offen_geblieben, buch, monkeypatch):
    spur, riegel = offen_geblieben
    riegel.zu = False
    assert spur.loese_ab()
    assert [(a["zustand"], a["ergebnis"]) for a in eintraege(buch)] == [("fertig", "Word ist offen.")]
    monkeypatch.setattr(modul, "aufgaben", None)
    assert spur.loese_ab()                                  # vergessen: kein Griff ins Buch mehr


@pytest.mark.parametrize("wie", ["beendet", "geloescht"])
def test_hat_sich_die_offene_aufgabe_erledigt_geht_es_weiter(offen_geblieben, rufe, buch, wie):
    spur, riegel = offen_geblieben
    riegel.zu = False
    davor = ["Von außen beendet."] if wie == "beendet" else []
    if davor:
        aufgaben.beenden(aufgaben.letzte()["id"], zustand="abgebrochen", ergebnis="Von außen beendet.")
    else:
        (buch / f"{aufgaben.letzte()['id']}.json").unlink()
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet" and spur.loese_ab()
    assert [a["ergebnis"] for a in eintraege(buch)] == davor + ["Excel ist offen."]


def test_beim_nachholen_bleibt_die_spur_frei_und_ein_halt_gilt(offen_geblieben, baue, rufe, monkeypatch):
    """Das Buch hängt beim Nachholen. Unter der Sperre dürfte das nicht geschehen: ``halte_an`` käme nicht zurück."""
    spur, riegel = offen_geblieben
    da, weiter, beenden = threading.Event(), baue.tor(), aufgaben.beenden

    def haengt(*args, **kwargs):
        da.set()
        assert weiter.wait(10)
        return beenden(*args, **kwargs)

    riegel.zu = False
    monkeypatch.setattr(aufgaben, "beenden", haengt)
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert da.wait(5) and spur.halte_an()
    weiter.set()
    assert rufe.warte("b") == Ausgang("abgebrochen", "hinweis", "Angehalten.", None)
    assert spur._starten.rufe == [("word", "oeffnen")]


@pytest.mark.parametrize("fehler", [PermissionError(13, GEHEIM), ValueError(GEHEIM)], ids=["gesperrt", "unerwartet"])
def test_scheitert_nur_der_schritt_wird_die_aufgabe_trotzdem_geschlossen(baue, rufe, buch, monkeypatch, caplog,
                                                                        ohne_pause, fehler):
    def kaputt(*_, **__):
        raise fehler

    monkeypatch.setattr(aufgaben, "schritt_abschliessen", kaputt)
    baue(Starter()).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte().code == "geoeffnet" and [a["zustand"] for a in eintraege(buch)] == ["fertig"]
    assert GEHEIM not in caplog.text


@pytest.mark.parametrize(("stelle", "fehler", "text"), [
    ("beginnen", PermissionError(13, GEHEIM), BUCH_KAPUTT),
    ("beginnen", aufgaben.AufgabenFehler(f"konfiguration: {GEHEIM}"), BUCH_KAPUTT),
    ("beginnen", ValueError(GEHEIM), UNERWARTET),
    ("schritt_beginnen", PermissionError(13, GEHEIM), BUCH_KAPUTT),
    ("schritt_beginnen", ValueError(GEHEIM), UNERWARTET),
    ("noch_erlaubt", aufgaben.AufgabenFehler(f"aufgabenbuch_unlesbar: {GEHEIM}"), BUCH_KAPUTT),
    ("noch_erlaubt", ValueError(GEHEIM), UNERWARTET),
], ids=str)
def test_hakt_das_buch_vor_dem_start_bleibt_nichts_offen(baue, rufe, buch, monkeypatch, caplog, stelle, fehler, text):
    def kaputt(*_, **__):
        raise fehler

    monkeypatch.setattr(aufgaben, stelle, kaputt)
    starter = Starter()
    baue(starter).beginne(WORD, rufe.fuer("a"))
    assert rufe.warte() == Ausgang("gescheitert", "fehler", text, None) and starter.rufe == []
    aufgaben_im_buch = eintraege(buch)
    assert [a["zustand"] for a in aufgaben_im_buch] == ([] if stelle == "beginnen" else ["fehlgeschlagen"])
    assert GEHEIM not in caplog.text + json.dumps(aufgaben_im_buch)


def test_ein_unlesbares_buch_beim_warten_heisst_nicht_angehalten(baue, rufe, monkeypatch):
    def kaputt(*_, **__):
        raise aufgaben.AufgabenFehler("aufgabenbuch_unlesbar: x")

    baue(Starter(warten=("word",), waehrend=lambda: monkeypatch.setattr(aufgaben, "noch_erlaubt", kaputt))).beginne(
        WORD, rufe.fuer("a"))
    assert rufe.warte().code == "gestartet_ohne_fenster"


def test_im_buch_steht_kein_satz(baue, rufe, buch):
    """Nur der feste Text und die festen Schlüssel."""
    baue(Starter()).beginne(CHROME, rufe.fuer("a"))
    rufe.warte()
    (aufgabe,) = eintraege(buch)
    assert {w for w in aufgabe.values() if isinstance(w, str)} == {
        aufgabe["id"], "desktop", "Sprache: Chrome öffnen", "fertig", "Chrome ist offen."}
    (schritt,) = aufgabe["schritte"]
    assert schritt["angaben"] == {"programm": "chrome", "modus": "oeffnen"}
    assert {w for w in schritt.values() if isinstance(w, str)} == {"app", "gestartet"}


@pytest.mark.parametrize("befehl", [Befehl(GEHEIM, "oeffnen"), Befehl("word", GEHEIM)])
def test_was_nicht_auf_der_liste_steht_erreicht_weder_buch_noch_windows(baue, rufe, buch, caplog, befehl):
    starter = Starter()
    baue(starter).beginne(befehl, rufe.fuer("a"))
    ausgang = rufe.warte()
    assert ausgang.code == "gescheitert" and GEHEIM not in ausgang.text + caplog.text
    assert starter.rufe == [] and eintraege(buch) == []


def test_jedes_programm_hat_seinen_namen(baue, rufe):
    spur = baue(Starter())
    for programm, eintrag in PROGRAMME.items():
        spur.beginne(Befehl(programm, "oeffnen"), rufe.fuer(programm))
        assert rufe.warte(programm).text == f"{eintrag['name']} ist offen."


# --- fertig, Fäden und Ende ---------------------------------------------------------------


def test_beginne_und_halte_an_kehren_zurueck_auch_wenn_das_buch_haengt(baue, rufe, monkeypatch):
    da, weiter = threading.Event(), baue.tor()

    def haengt(*_, **__):
        da.set()
        assert weiter.wait(10)
        raise PermissionError(13, "x")

    monkeypatch.setattr(aufgaben, "beginnen", haengt)
    spur = baue(Starter())
    spur.beginne(WORD, rufe.fuer("a"))
    assert da.wait(5)
    spur.beginne(EXCEL, rufe.fuer("b"))         # hinge es hier, käme der Test nie zu weiter.set()
    assert spur.halte_an() and rufe.warte("b").code == "abgebrochen"
    spur.schliessen(0.01)                       # wartet höchstens so lange
    assert spur.laeuft()
    weiter.set()
    assert rufe.warte("a").code == "abgeloest"


def test_fertig_kommt_aus_eigenem_faden_und_ohne_sperre(baue, rufe):
    """Der Aufrufer darf bei ``beginne`` seine Sperre halten und in ``fertig`` die Spur aus jedem Faden rufen."""
    spur, sperre, fremd = baue(Starter()), threading.Lock(), []

    def fertig(ausgang: Ausgang) -> None:
        with sperre:
            faden = threading.Thread(target=lambda: fremd.append((spur.laeuft(), spur.halte_an())))
            faden.start()
            faden.join(5)
        spur.beginne(EXCEL, rufe.fuer("b"))
        rufe.fuer("a")(ausgang)

    with sperre:
        spur.beginne(WORD, fertig)
    assert rufe.warte("a").code == "geoeffnet" and rufe.warte("b").code == "geoeffnet"
    assert fremd == [(False, False)] and threading.get_ident() not in rufe.faeden


def test_wirft_fertig_bleibt_die_spur_benutzbar(baue, rufe, caplog):
    spur, gerufen = baue(Starter()), []

    def wirft(ausgang: Ausgang) -> None:
        gerufen.append(ausgang)
        raise RuntimeError(GEHEIM)

    spur.beginne(WORD, wirft)
    bis(lambda: caplog.records, "Zeile im Log")
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet" and len(gerufen) == 1
    assert "RuntimeError" in caplog.text and GEHEIM not in caplog.text


def test_ein_haengendes_fertig_haelt_den_naechsten_nicht_auf(baue, rufe):
    da, weiter = threading.Event(), baue.tor()

    def haengt(_: Ausgang) -> None:
        da.set()
        weiter.wait(10)

    spur = baue(Starter())
    spur.beginne(WORD, haengt)
    assert da.wait(5)
    spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.warte("b").code == "geoeffnet"


def test_schliessen_haelt_an_wartet_und_danach_startet_nichts_mehr(baue, rufe, buch):
    starter = Starter(warten=("word",))
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.rufe, "Start")
    spur.schliessen(10)
    assert [(n, a.code) for n, a in rufe.alle] == [("a", "abgebrochen")]
    assert [a["zustand"] for a in eintraege(buch)] == ["abgebrochen"]
    spur.beginne(EXCEL, rufe.fuer("b"))
    spur.schliessen(10)
    assert [(n, a.code) for n, a in rufe.alle] == [("a", "abgebrochen"), ("b", "abgebrochen")]
    assert len(starter.rufe) == len(eintraege(buch)) == 1


def test_startet_kein_faden_wirft_beginne_und_der_vorgaenger_laeuft_weiter(baue, rufe, monkeypatch):
    starter = Starter(warten=("word",))
    spur = baue(starter)
    spur.beginne(WORD, rufe.fuer("a"))
    bis(lambda: starter.rufe, "Start")

    def kein_platz(self) -> None:
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as kurz:
        kurz.setattr(threading.Thread, "start", kein_platz)
        with pytest.raises(RuntimeError):
            spur.beginne(EXCEL, rufe.fuer("b"))
    assert rufe.alle == [] and spur.laeuft()
    assert spur.halte_an() and rufe.warte().code == "abgebrochen"
    assert [n for n, _ in rufe.alle] == ["a"]


def test_viele_faeden_zugleich_und_jedes_fertig_kommt_genau_einmal(baue, rufe, buch):
    spur, zusammen = baue(Starter(warten=("word",))), threading.Barrier(9)

    def rufer(nummer: int) -> None:
        zusammen.wait(5)
        for runde in range(3):
            spur.beginne(WORD if nummer % 2 else EXCEL, rufe.fuer(f"{nummer}.{runde}"))

    def halter() -> None:
        zusammen.wait(5)
        for _ in range(20):
            spur.halte_an()

    faeden = [threading.Thread(target=rufer, args=(n,)) for n in range(8)] + [threading.Thread(target=halter)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(10)
    spur.schliessen(20)
    assert sorted(n for n, _ in rufe.alle) == sorted(f"{n}.{r}" for n in range(8) for r in range(3))
    assert {a.code for _, a in rufe.alle} <= set(AUSGAENGE)
    assert not spur.laeuft() and all(a["zustand"] != "laeuft" for a in eintraege(buch))

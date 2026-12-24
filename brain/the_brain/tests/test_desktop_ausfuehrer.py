"""Der zweite Ausführer (core/desktop_ausfuehrer.py) gegen den echten Werkzeug-Dienst.

Das fremde Programm ist immer eine Attrappe. Aufgabenbuch, Schleife, Leitstelle und Plan-Ausführer sind
der wirkliche Code (Aufbau und OpenFang aus test_desktop_schleife). Kein Agentenlauf, kein Klick, und außer
zu Sockets dieses Tests keine Verbindung.
"""
from __future__ import annotations

import ast
import logging
import re
import socket
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

from core import desktop_ausfuehrer as modul
from core import desktop_leitstelle
from core.desktop_antwort import antwort_fuer_desktop
from core.desktop_ausfuehrer import (
    ADRESSE, SCHALTER, SCHLEIFE, ZWEITER, ZweiterAusfuehrer, fahrer, fremd_fahren, gewaehlt, haengt, halt_setzen,
)
from core.desktop_bericht import GRUND_UNBEKANNT, einzelbericht, eintrag_aus_abschluss, grund_satz
from core.desktop_freigabe import GETIPPT
from core.desktop_leitstelle import PROZESSE, anhalten, leitstelle
from core.desktop_schleife import (
    FreigabeAusstehend, WerkzeugFehler, laufende_aufgabe, laufende_schleife, nach_aufgabenstart,
)
from core.plan_schema import HopSpec, Plan
from test_desktop_leitstelle_weg import (  # noqa: F401 - Vorrichtungen
    bestellen, brain, buecher, pe, umgebung, warte_bis,
)
from test_desktop_schleife import (  # noqa: F401 - Vorrichtungen
    AUFTRAG, LAUFZEIT, ROOT, _kein_test_leert_einen_echten_verlauf, _start_umschlag, echt, j, openfang, trocken,
)

FREMDE_KENNUNG = "dt-20260101-000000-abcdef"


class Attrappe:
    """Ein fremdes Programm. ``art``: schafft, wartet (hört auf ``halt``), taub (hört auf nichts), wirft."""

    name = ZWEITER
    kann_trocken = False

    def __init__(self, art="schafft", antwort=None, meldungen=()):
        self.art, self.meldungen = art, meldungen
        self.antwort = {"zustand": "fertig", "ergebnis": "Editor ist offen."} if antwort is None else antwort
        self.auftraege, self.gestoppt = [], 0
        self.begonnen, self.loslassen, self.zurueck = threading.Event(), threading.Event(), threading.Event()
        self.beim_bereit = None

    def bereit(self):
        if self.beim_bereit:
            self.beim_bereit()
        return None

    def fuehre(self, auftrag, *, melden, halt):
        self.auftraege.append(auftrag)
        self.melden = melden
        for text in self.meldungen:
            melden(text)
        self.begonnen.set()
        try:
            if self.art == "wartet":
                halt.wait(20)
            elif self.art == "taub":
                self.loslassen.wait(20)
            elif self.art == "wirft":
                raise RuntimeError("geheimer Satz")
            return self.antwort
        finally:
            self.zurueck.set()

    def stoppen(self):
        self.gestoppt += 1


@pytest.fixture(autouse=True)
def _kurze_takte(monkeypatch):
    for name in (SCHALTER, ADRESSE):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(modul, "TAKT_S", 0.01)
    monkeypatch.setattr(modul, "BUCH_TAKT_S", 0.02)
    monkeypatch.setattr(modul, "HALT_WARTET_S", 0.3)
    monkeypatch.setattr(modul, "NACHWACHT_S", 0.02)


@pytest.fixture
def bauen():
    """Attrappen, die am Ende des Tests sicher loslassen. Kein fremder Faden überlebt den Test."""
    alle = []

    def neu(*args, **kwargs):
        alle.append(Attrappe(*args, **kwargs))
        return alle[-1]

    yield neu
    for attrappe in alle:
        attrappe.loslassen.set()
    warte_bis(lambda: laufende_schleife() is None and not haengt())


@pytest.fixture
def zweiter(monkeypatch, bauen):
    """Setzt eine Attrappe an die Stelle des Platzhalters."""
    def einsetzen(*args, **kwargs):
        attrappe = bauen(*args, **kwargs)
        monkeypatch.setattr(modul, "ZweiterAusfuehrer", lambda adresse: attrappe)
        return attrappe
    return einsetzen


def fahren(aufbau, attrappe, **mehr):
    """Eine offene Aufgabe direkt mit der Attrappe fahren: (Abschluss, Buch)."""
    kennung = aufbau.start()
    mehr.setdefault("werkzeug", aufbau.werkzeug)
    ergebnis = fremd_fahren(attrappe)(kennung, AUFTRAG, agent=None, budget_rest=lambda: 0, denker="x", **mehr)
    return ergebnis, aufbau.buch(kennung)


def im_faden(arbeit):
    faden = threading.Thread(target=arbeit, daemon=True)
    faden.start()
    return faden


def start(aufbau, fahrer_=None, *, agent=None, **mehr):
    """Der Eingriff des Plan-Ausführers, im Hintergrund wie im Betrieb."""
    return nach_aufgabenstart(
        _start_umschlag(aufbau), herkunft="getippt", tagesrest=5, laufzeit=LAUFZEIT, hintergrund=True, fahrer=fahrer_,
        bindungen=lambda tagesrest: {"werkzeug": aufbau.werkzeug, "agent": agent or aufbau.agent_mit(),
                                     "budget_rest": tagesrest}, **mehr)


def kennung_im_ordner(aufbau):
    [kennung] = [p.stem for p in aufbau.ordner.glob("dt-*.json")]
    return kennung


def von_aussen_schliessen(aufbau, kennung):
    aufbau.werkzeug("desktop_task_finish", {"task_id": kennung, "state": "abgebrochen", "result": "x"})


# --- Wahl ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("wunsch", "schalter", "erwartet"), [
    (None, None, SCHLEIFE), (None, "", SCHLEIFE), (None, "  ", SCHLEIFE), (None, "schleife", SCHLEIFE),
    (None, " Zweiter ", ZWEITER), ("zweiter", None, ZWEITER), ("schleife", "zweiter", SCHLEIFE),
    ("zweiter", "quatsch", ZWEITER), (None, "quatsch", "quatsch"), ("", "zweiter", ""),
])
def test_der_wunsch_geht_vor_dem_schalter_und_der_vor_der_vorgabe(wunsch, schalter, erwartet):
    werte = {} if schalter is None else {SCHALTER: schalter}
    assert gewaehlt(wunsch, werte) == erwartet
    assert (fahrer(wunsch, werte) is None) is (erwartet == SCHLEIFE)


def test_ohne_schalter_faehrt_die_heutige_schleife_unveraendert(echt):  # noqa: F811
    ablaeufe = []
    for angaben in ({}, {"fahrer": fahrer()}):
        echt.aufrufe.clear()
        agent = echt.agent_mit(j(aktion="click", x=100, y=200, ziel="Editor", warum="öffnen"),
                               j(aktion="fertig", ergebnis="Editor ist offen."))
        ok, ergebnis, fehler = nach_aufgabenstart(
            _start_umschlag(echt), herkunft="getippt", tagesrest=5, **angaben,
            bindungen=lambda tagesrest: {"werkzeug": echt.werkzeug, "agent": agent, "budget_rest": tagesrest})
        assert (ok, fehler, "ausfuehrer" in ergebnis) == (True, None, False)
        # Der Dienst nimmt die Aufgabe mit dem größten Namen als die letzte. In derselben Sekunde entscheidet
        # der Zufallsteil, darum darf die erste hier nicht liegen bleiben.
        (echt.ordner / f"{ergebnis.pop('task_id')}.json").unlink()
        ablaeufe.append((ergebnis, list(echt.aufrufe)))
    runde = ["desktop_task_status", "desktop_elements", "desktop_screen_read", "desktop_task_status"]
    aufrufe = runde + ["desktop_task_step"] + runde + ["desktop_task_finish"]
    ergebnis = {"zustand": "fertig", "grund": "agent_meldet_fertig", "ergebnis": "Editor ist offen.",
                "agentenlaeufe": 2, "aufrufe": 0, "trocken": False, "geplant": ["auf „Editor“ klicken"],
                "auftrag": AUFTRAG,
                "nachweis": dict.fromkeys(("plan_id", "plan_revision", "correlation_id", "step_id"))}
    assert ablaeufe == [(ergebnis, aufrufe)] * 2


def test_ein_unbekannter_schalter_schliesst_die_aufgabe_und_faehrt_nichts(brain, echt, openfang, monkeypatch):  # noqa: F811
    monkeypatch.setenv(SCHALTER, "drittes")
    kennung = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    [buch] = buecher(echt)
    assert buch["zustand"] == "fehlgeschlagen" and openfang.nachrichten == []
    bericht = leitstelle().stand(kennung)["bericht"]
    assert grund_satz("ausfuehrer_unbekannt") in bericht and "zweiter Ausführer" not in bericht


# --- Platzhalter ---------------------------------------------------------------------------


@pytest.mark.parametrize("adresse", [
    "https://127.0.0.1:8183", "http://192.0.2.7:8183", "http://boese.example:8183",
    "http://127.0.0.1.boese.example:8183", "http://127.0.0.1:8183@boese.example", "http://nutzer@127.0.0.1:8183",
    "http://127.0.0.1:8765", "http://127.0.0.1:8766/", "http://127.0.0.1:08765", "http://[::1]:8766",
    "http://127.0.0.1:0", "http://127.0.0.1:65536", "127.0.0.1:8183", "http://", "http://127.0.0.1:８１８３",
])
def test_unzulaessige_adressen_werden_nie_angesprochen(adresse, monkeypatch):
    versucht = []
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: versucht.append(a))
    assert ZweiterAusfuehrer(adresse).bereit() == "zweiter_adresse_unzulaessig" and versucht == []


@pytest.mark.parametrize("adresse", [None, "", "   "])
def test_ohne_adresse_ist_er_nicht_eingerichtet(adresse):
    assert ZweiterAusfuehrer(adresse).bereit() == "zweiter_nicht_eingerichtet"


@pytest.mark.parametrize(("adresse", "ziel"), [
    ("http://127.0.0.1:8183", ("127.0.0.1", 8183)), ("http://localhost:8183/", ("127.0.0.1", 8183)),
    ("HTTP://[::1]:8183", ("::1", 8183)), ("http://host.docker.internal:8183/weg", ("host.docker.internal", 8183)),
])
def test_erlaubte_adressen_werden_angesprochen(adresse, ziel, monkeypatch):
    versucht = []

    def verbinden(wohin, timeout):
        versucht.append(wohin)
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "create_connection", verbinden)
    assert ZweiterAusfuehrer(adresse).bereit() == "zweiter_nicht_erreichbar"
    assert versucht[0] == ziel


class Verbindung:
    def __init__(self):
        self.auftraege, self.gestoppt = [], 0

    def auftrag(self, text, melden, halt):
        self.auftraege.append((text, melden, halt))
        return {"zustand": "fertig", "ergebnis": "ok"}

    def stopp(self):
        self.gestoppt += 1


def test_der_platzhalter_haengt_nicht_an_einer_stummen_adresse():
    with socket.socket() as stumm:
        stumm.bind(("127.0.0.1", 0))
        stumm.listen(5)                                    # nimmt nie an und antwortet nie
        adresse = f"http://127.0.0.1:{stumm.getsockname()[1]}"
        beginn = time.monotonic()
        assert ZweiterAusfuehrer(adresse).bereit() == "zweiter_anbindung_fehlt"
        assert ZweiterAusfuehrer(adresse, verbindung=Verbindung()).bereit() is None
        assert time.monotonic() - beginn < 4


def test_auch_eine_haengende_namensaufloesung_haelt_niemanden_auf(monkeypatch):
    frei = threading.Event()
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: frei.wait(10))
    beginn = time.monotonic()
    try:
        assert ZweiterAusfuehrer("http://host.docker.internal:8183", zeit_s=0.1).bereit() == "zweiter_nicht_erreichbar"
        assert time.monotonic() - beginn < 2
    finally:
        frei.set()


def test_die_verbindung_bekommt_auftrag_und_stopp():
    verbindung, halt, gemeldet = Verbindung(), threading.Event(), []
    platzhalter = ZweiterAusfuehrer("http://127.0.0.1:8183", verbindung=verbindung)
    assert (platzhalter.name, platzhalter.kann_trocken) == (ZWEITER, False)
    assert platzhalter.fuehre("A", melden=gemeldet.append, halt=halt)["zustand"] == "fertig"
    [(text, melden, derselbe)] = verbindung.auftraege
    melden("x")
    platzhalter.stoppen()
    assert (text, derselbe is halt, gemeldet, verbindung.gestoppt) == ("A", True, ["x"], 1)
    ZweiterAusfuehrer("").stoppen()                        # ohne Verbindung nichts zu tun, kein Fehler


def test_nicht_erreichbar_wird_gemeldet_und_die_schleife_faehrt_nicht_ersatzweise(
        brain, echt, openfang, monkeypatch):  # noqa: F811
    monkeypatch.setenv(ADRESSE, "http://127.0.0.1:8183")

    def abgewiesen(*_, **__):
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "create_connection", abgewiesen)
    status, daten = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "zweiter"})
    assert status == 202
    warte_bis(lambda: leitstelle().stand(daten["id"])["fertig"])
    muster = re.escape(f"{AUFTRAG}. Der zweite Ausführer läuft nicht. ") + r"\(zweiter Ausführer, 0 Schritte, \d+ s\)"
    assert re.fullmatch("Nicht geschafft: " + muster, leitstelle().stand(daten["id"])["bericht"])
    assert re.search("- " + muster, leitstelle().bericht()["text"])
    [buch] = buecher(echt)
    assert (buch["zustand"], buch["ergebnis"]) == ("fehlgeschlagen", "Der zweite Ausführer läuft nicht.")
    assert openfang.nachrichten == [] and echt.dienst_aufrufe == []


# --- Eine Fahrt ----------------------------------------------------------------------------


def test_ein_gelungener_auftrag(echt, bauen):  # noqa: F811
    spur = []
    attrappe = bauen(meldungen=["Editor gestartet", "Text\ngetippt"])
    ergebnis, buch = fahren(echt, attrappe, spur=spur.append)
    assert ergebnis == {"task_id": buch["id"], "zustand": "fertig", "grund": "zweiter_meldet_fertig",
                        "ergebnis": "Editor ist offen.", "agentenlaeufe": 0, "aufrufe": 2, "trocken": False,
                        "geplant": [], "ausfuehrer": ZWEITER}
    assert (buch["zustand"], buch["ergebnis"]) == ("fertig", "Editor ist offen.")
    assert attrappe.auftraege == [AUFTRAG] and attrappe.gestoppt == 0
    assert len(spur) == 2 and '"Text getippt"' in spur[1] and buch["id"] in spur[1]
    text = einzelbericht(eintrag_aus_abschluss({**ergebnis, "aufgabe": {**buch, "begonnen": 1.0, "beendet": 21.0}}))
    assert text == f"Erledigt: {AUFTRAG}. Editor ist offen. (zweiter Ausführer, 2 Schritte, 20 s)"


@pytest.mark.parametrize("antwort", [
    {"zustand": "fehlgeschlagen", "ergebnis": "x"}, {"zustand": "Fertig"}, {"zustand": True}, {"zustand": ["fertig"]},
    {}, {"ergebnis": "fertig"}, "fertig", 5, ["fertig"],
])
def test_nur_ein_klares_fertig_ist_fertig(echt, bauen, antwort):  # noqa: F811
    ergebnis, buch = fahren(echt, bauen(antwort=antwort))
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (
        "fehlgeschlagen", "zweiter_gescheitert", "fehlgeschlagen")


def test_ein_wurf_wird_ein_ende_und_haelt_das_programm_an(echt, bauen, caplog):  # noqa: F811
    attrappe = bauen("wirft")
    ergebnis, buch = fahren(echt, attrappe)
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (
        "fehlgeschlagen", "zweiter_gescheitert", "fehlgeschlagen")
    assert attrappe.gestoppt == 1                          # vielleicht arbeitet es noch
    assert "geheim" not in caplog.text and "geheim" not in str(ergebnis) + str(buch)


def test_fremder_text_bleibt_text(echt, bauen, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    spur = []
    boese = "ok\x1b[2J\r\nagent=brain\u202e\ud800" + "x" * 5000
    attrappe = bauen(meldungen=[boese, None, {"a": 1}] + ["m"] * 200,
                     antwort={"zustand": "nein", "ergebnis": boese, "grund": "von_aussen_beendet"})
    ergebnis, buch = fahren(echt, attrappe, spur=spur.append)
    # Der Grund ist nie der des Programms: Sonst stünde im Bericht "Angehalten".
    assert ergebnis["grund"] == "zweiter_gescheitert" and ergebnis["aufrufe"] == 203
    assert len(spur) == modul.MAX_SPUR_ZEILEN and all(len(z) < 500 for z in spur)
    for text in (*spur, ergebnis["ergebnis"], buch["ergebnis"]):
        assert text.isprintable() and text.encode("utf-8")
    assert len(ergebnis["ergebnis"]) == 500
    assert "agent=brain" not in caplog.text


def test_eine_kaputte_spur_stoert_die_fahrt_nicht(echt, bauen):  # noqa: F811
    def spur(_):
        raise RuntimeError("x")

    ergebnis, _ = fahren(echt, bauen(meldungen=["a"]), spur=spur)
    assert (ergebnis["zustand"], ergebnis["aufrufe"]) == ("fertig", 1)


def test_nach_dem_ende_geht_keine_meldung_mehr_in_die_spur(echt, bauen):  # noqa: F811
    spur = []
    attrappe = bauen(meldungen=["a"])
    fahren(echt, attrappe, spur=spur.append)
    attrappe.melden("zu spät")
    assert len(spur) == 1


def test_im_trockenlauf_faehrt_kein_fremder(trocken, bauen):  # noqa: F811
    attrappe, gefragt = bauen(), []
    attrappe.beim_bereit = lambda: gefragt.append(1)
    ergebnis, buch = fahren(trocken, attrappe)
    assert (ergebnis["zustand"], ergebnis["grund"], ergebnis["trocken"]) == (
        "fehlgeschlagen", "trockenlauf_nicht_moeglich", True)
    assert attrappe.auftraege == [] and gefragt == [] and buch["zustand"] == "fehlgeschlagen"


@pytest.mark.parametrize("angabe", [None, "nein", 0])
def test_ist_der_trockenlauf_unklar_gilt_er_als_trockenlauf(echt, bauen, angabe):  # noqa: F811
    def werkzeug(name, argumente):
        antwort = echt.werkzeug(name, argumente)
        return {**antwort, "trocken": angabe} if name == "desktop_task_status" else antwort

    attrappe = bauen()
    ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    assert (ergebnis["grund"], attrappe.auftraege) == ("trockenlauf_nicht_moeglich", [])


def test_wer_trockenlauf_kann_faehrt_ihn_und_der_bericht_sagt_es(trocken, bauen):  # noqa: F811
    attrappe = bauen(meldungen=["würde klicken"])
    attrappe.kann_trocken = True
    ergebnis, buch = fahren(trocken, attrappe)
    assert (ergebnis["zustand"], ergebnis["trocken"]) == ("fertig", True)
    assert buch["ergebnis"] == "Trockenlauf – nichts ausgeführt. Editor ist offen."
    assert einzelbericht(eintrag_aus_abschluss({**ergebnis, "aufgabe": buch})).startswith(
        f"Trockenlauf, nichts ausgeführt: {AUFTRAG}. Editor ist offen. (zweiter Ausführer, 1 Schritt, ")


def test_vor_dem_start_wird_das_buch_gefragt(echt, bauen):  # noqa: F811
    attrappe = bauen()
    kennung = echt.start()
    von_aussen_schliessen(echt, kennung)
    ergebnis = fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug)
    assert (ergebnis["zustand"], ergebnis["grund"]) == ("abgebrochen", "von_aussen_beendet")

    kennung = echt.start()
    (echt.ordner / "STOP").touch()
    ergebnis = fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug)
    assert (ergebnis["zustand"], ergebnis["grund"]) == ("abgebrochen", "not_aus")
    assert echt.buch(kennung)["zustand"] == "abgebrochen" and attrappe.auftraege == []


@pytest.mark.parametrize(("fehler", "zustand", "grund"), [
    (WerkzeugFehler("weg"), "fehlgeschlagen", "aufgabenbuch_nicht_lesbar"),
    (FreigabeAusstehend("wartet"), "abgebrochen", "freigabe_ausstehend")])
def test_ohne_lesbares_buch_faehrt_nichts(echt, bauen, fehler, zustand, grund):  # noqa: F811
    def werkzeug(name, argumente):
        if name == "desktop_task_status":
            raise fehler
        return echt.werkzeug(name, argumente)

    attrappe = bauen()
    ergebnis, buch = fahren(echt, attrappe, werkzeug=werkzeug)
    assert (ergebnis["zustand"], ergebnis["grund"], attrappe.auftraege) == (zustand, grund, [])
    assert buch["zustand"] == zustand


@pytest.mark.parametrize("was", ["stopp", "not_aus", "buch"])
def test_was_waehrend_der_vorpruefung_kommt_verhindert_den_start(echt, bauen, was):  # noqa: F811
    attrappe, gehalten = bauen(), []

    def dazwischen():
        if was == "stopp":
            gehalten.append(halt_setzen(kennung_im_ordner(echt)))
        elif was == "not_aus":
            (echt.ordner / "STOP").touch()
        else:
            von_aussen_schliessen(echt, kennung_im_ordner(echt))

    attrappe.beim_bereit = dazwischen
    ergebnis, buch = fahren(echt, attrappe)
    assert attrappe.auftraege == [] and attrappe.gestoppt == 0 and gehalten in ([], [True])
    assert (ergebnis["zustand"], buch["zustand"]) == ("abgebrochen", "abgebrochen")


def test_ein_stopp_im_letzten_augenblick_verhindert_den_start(echt, bauen, monkeypatch):  # noqa: F811
    attrappe, echt_los = bauen(), modul._losfahren

    def losfahren(fahrt, *args):
        assert halt_setzen(fahrt.task_id) is True          # nach der letzten Prüfung, vor dem Faden
        return echt_los(fahrt, *args)

    monkeypatch.setattr(modul, "_losfahren", losfahren)
    ergebnis, _ = fahren(echt, attrappe)
    assert (ergebnis["grund"], attrappe.auftraege) == ("gestoppt", [])


# --- Anhalten ------------------------------------------------------------------------------


@pytest.mark.parametrize("ueber_datei", [True, False], ids=["datei", "dienst"])
@pytest.mark.parametrize(("was", "zustand", "grund"), [
    ("halt", "abgebrochen", "gestoppt"), ("not_aus", "abgebrochen", "not_aus"),
    ("buch", "abgebrochen", "von_aussen_beendet"), ("zeit", "fehlgeschlagen", "zeitgrenze")])
def test_stopp_und_not_aus_und_zeitgrenze_rufen_stoppen(
        echt, bauen, monkeypatch, was, zustand, grund, ueber_datei):  # noqa: F811
    if not ueber_datei:                                    # wie im Container ohne eingehängten Ordner
        monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe = bauen("wartet")

    def eingreifen():
        attrappe.begonnen.wait(5)
        if was == "halt":
            halt_setzen(kennung_im_ordner(echt))
        elif was == "not_aus":
            (echt.ordner / "STOP").touch()
        elif was == "buch":
            von_aussen_schliessen(echt, kennung_im_ordner(echt))
        else:
            echt.zeit = modul.ZEITGRENZE_SEKUNDEN + 1.0

    faden = im_faden(eingreifen)
    ergebnis, buch = fahren(echt, attrappe, uhr=lambda: echt.zeit)
    faden.join(5)
    # Die Attrappe sagt nach dem Anhalten noch "fertig": Das zählt nicht.
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (zustand, grund, zustand)
    assert attrappe.gestoppt >= 1 and attrappe.zurueck.is_set()


KLICKS = "VIBEMIND_DESKTOP_AUSFUEHREN"                     # liest der Werkzeug-Dienst, hier im selben Prozess


@pytest.mark.parametrize("ueber_datei", [True, False], ids=["datei", "dienst"])
def test_wer_echte_klicks_ausschaltet_haelt_den_laufenden_auftrag_an(echt, bauen, monkeypatch, ueber_datei):  # noqa: F811
    if not ueber_datei:
        monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe = bauen("wartet")

    def ausschalten():
        attrappe.begonnen.wait(5)
        monkeypatch.setenv(KLICKS, "0")

    faden = im_faden(ausschalten)
    ergebnis, buch = fahren(echt, attrappe)
    faden.join(5)
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == ("abgebrochen", "klicks_ausgeschaltet", "abgebrochen")
    assert ergebnis["trocken"] is False and attrappe.gestoppt >= 1 and attrappe.zurueck.is_set()
    assert buch["ergebnis"] == "Echte Klicks wurden ausgeschaltet, darum wurde der Auftrag angehalten."


@pytest.mark.parametrize("wann", ["vor der Fahrt", "bei der Vorprüfung"])
def test_sind_echte_klicks_vor_dem_start_schon_aus_beginnt_nichts(echt, bauen, monkeypatch, wann):  # noqa: F811
    monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe, kennung = bauen(), echt.start()              # im Buch steht: echte Klicks
    if wann == "vor der Fahrt":
        monkeypatch.setenv(KLICKS, "0")
    else:
        attrappe.beim_bereit = lambda: monkeypatch.setenv(KLICKS, "0")
    ergebnis = fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug)
    assert (ergebnis["grund"], attrappe.auftraege) == ("klicks_ausgeschaltet", [])


@pytest.mark.parametrize("angabe", ["fehlt", None, 0, "", "nein", True])
@pytest.mark.parametrize("ueber_datei", [True, False], ids=["datei", "dienst"])
def test_nur_ein_klares_aus_haelt_an(echt, bauen, monkeypatch, angabe, ueber_datei):  # noqa: F811
    """Ein älterer Werkzeug-Dienst nennt den Schalter nicht: Dann bleibt alles wie bisher."""
    if not ueber_datei:
        monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe, fragen = bauen("taub"), []

    def werkzeug(name, argumente):
        antwort = echt.werkzeug(name, argumente)
        if name == "desktop_task_status":
            antwort = {k: v for k, v in antwort.items() if k != "ausfuehren"}
            if angabe != "fehlt":
                antwort["ausfuehren"] = angabe
            if attrappe.begonnen.is_set():
                fragen.append(1)
                if len(fragen) == 4:
                    attrappe.loslassen.set()
        return antwort

    ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    assert ergebnis["zustand"] == "fertig" and len(fragen) >= 4 and attrappe.gestoppt == 0


@pytest.mark.parametrize("schalter", ["0", "1"])
def test_der_schalter_aendert_an_einem_trockenlauf_nichts(trocken, bauen, monkeypatch, schalter):  # noqa: F811
    attrappe = bauen("taub")
    attrappe.kann_trocken = True

    def spaeter():
        attrappe.begonnen.wait(5)
        monkeypatch.setenv(KLICKS, schalter)
        time.sleep(0.2)
        attrappe.loslassen.set()

    faden = im_faden(spaeter)
    ergebnis, _ = fahren(trocken, attrappe)
    faden.join(5)
    assert (ergebnis["zustand"], ergebnis["trocken"], attrappe.gestoppt) == ("fertig", True, 0)


def test_haengt_die_frage_nach_dem_schalter_wirkt_ein_stopp_trotzdem_sofort(echt, bauen, monkeypatch):  # noqa: F811
    attrappe, frei, fragen = bauen("wartet"), threading.Event(), []

    def werkzeug(name, argumente):
        if name == "desktop_task_status" and attrappe.begonnen.is_set():
            fragen.append(1)
            frei.wait(10)
        return echt.werkzeug(name, argumente)

    def anhalten_():
        warte_bis(lambda: fragen)
        time.sleep(0.2)                                    # viele Takte: Es bleibt bei der einen Frage
        halt_setzen(kennung_im_ordner(echt))

    faden, beginn = im_faden(anhalten_), time.monotonic()
    try:
        ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
        assert ergebnis["grund"] == "gestoppt" and time.monotonic() - beginn < 3 and len(fragen) == 1
    finally:
        frei.set()
        faden.join(5)


def test_wird_das_buch_unterwegs_unlesbar_wird_angehalten(echt, bauen, monkeypatch):  # noqa: F811
    monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe = bauen("wartet")

    def werkzeug(name, argumente):
        if name == "desktop_task_status" and attrappe.begonnen.is_set():
            raise WerkzeugFehler("weg")
        return echt.werkzeug(name, argumente)

    ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    assert ergebnis["grund"] == "aufgabenbuch_nicht_lesbar" and attrappe.gestoppt >= 1


@pytest.mark.parametrize("ausfall", ["wirft", "leer"])
def test_ein_einzelner_fehlversuch_beim_stand_beendet_die_fahrt_nicht(echt, bauen, monkeypatch, ausfall):  # noqa: F811
    """Erst zwei hintereinander: Jeder zweite scheitert hier, und die Fahrt geht trotzdem zu Ende."""
    monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe, fragen = bauen("taub"), []

    def werkzeug(name, argumente):
        if name == "desktop_task_status" and attrappe.begonnen.is_set():
            fragen.append(1)
            if len(fragen) == 8:
                attrappe.loslassen.set()
            if len(fragen) % 2:
                if ausfall == "leer":
                    return None
                raise WerkzeugFehler("weg")
        return echt.werkzeug(name, argumente)

    ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    assert ergebnis["zustand"] == "fertig" and len(fragen) >= 8 and attrappe.gestoppt == 0


def test_vor_dem_start_genuegt_ein_fehlversuch(echt, bauen, monkeypatch):  # noqa: F811
    monkeypatch.setattr(modul, "ordner", lambda: None)
    attrappe, gefragt = bauen(), []

    def werkzeug(name, argumente):
        if name == "desktop_task_status":
            gefragt.append(1)
            if len(gefragt) == 2:                          # nach ``bereit``, unmittelbar vor dem Start
                raise WerkzeugFehler("weg")
        return echt.werkzeug(name, argumente)

    ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    assert (ergebnis["grund"], attrappe.auftraege) == ("aufgabenbuch_nicht_lesbar", [])


def test_ein_haengendes_buch_haelt_den_waechter_nicht_auf(echt, bauen, monkeypatch):  # noqa: F811
    monkeypatch.setattr(modul, "ordner", lambda: None)
    monkeypatch.setattr(modul, "BUCH_ZEIT_S", 0.05)
    attrappe, frei = bauen("wartet"), threading.Event()

    def werkzeug(name, argumente):
        if name == "desktop_task_status" and attrappe.begonnen.is_set():
            frei.wait(10)
        return echt.werkzeug(name, argumente)

    beginn = time.monotonic()
    try:
        ergebnis, _ = fahren(echt, attrappe, werkzeug=werkzeug)
    finally:
        frei.set()
    assert ergebnis["grund"] == "aufgabenbuch_nicht_lesbar" and attrappe.gestoppt >= 1
    assert time.monotonic() - beginn < 5


def test_scheitert_der_waechter_selbst_faehrt_das_programm_nicht_unbewacht_weiter(echt, bauen):  # noqa: F811
    attrappe = bauen("wartet")

    def uhr():
        if attrappe.begonnen.is_set():
            raise ZeroDivisionError
        return 0.0

    with pytest.raises(ZeroDivisionError):                 # schließt ``nach_aufgabenstart`` im Buch
        fahren(echt, attrappe, uhr=uhr)
    assert attrappe.gestoppt >= 1 and attrappe.zurueck.is_set() and not haengt()


def test_ein_stoppen_das_haengt_haelt_niemanden_auf(echt, bauen):  # noqa: F811
    attrappe, frei, rufe = bauen("wartet"), threading.Event(), []

    def stoppen():
        rufe.append(1)
        frei.wait(10)

    attrappe.stoppen = stoppen
    kennung = echt.start()
    lauf = im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug))
    assert attrappe.begonnen.wait(5)
    beginn = time.monotonic()
    for _ in range(5):
        halt_setzen(kennung)
    lauf.join(5)
    frei.set()
    assert not lauf.is_alive() and time.monotonic() - beginn < 4
    assert len(rufe) == 1                                  # nicht je Stopp ein weiterer hängender Faden


def test_halt_trifft_nur_die_eigene_aufgabe(echt, bauen):  # noqa: F811
    assert halt_setzen(FREMDE_KENNUNG) is False
    attrappe = bauen("wartet")
    kennung = echt.start()
    lauf = im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug))
    assert attrappe.begonnen.wait(5)
    assert halt_setzen(FREMDE_KENNUNG) is False and attrappe.gestoppt == 0
    assert halt_setzen(kennung) is True
    lauf.join(5)
    assert halt_setzen(kennung) is False


# --- Nie zwei an der Maus ------------------------------------------------------------------


def test_nie_zwei_ausfuehrer_gleichzeitig(echt, bauen):  # noqa: F811
    # Erst der zweite, dann die Schleife. Das Buch ist schon zu, sein Faden arbeitet noch.
    attrappe = bauen("taub")
    ok, erste, _ = start(echt, fremd_fahren(attrappe))
    assert ok is True and attrappe.begonnen.wait(5)
    von_aussen_schliessen(echt, erste["task_id"])
    ok, abgelehnt, _ = start(echt)
    assert ok is False and abgelehnt["grund"] in ("schon_eine_aufgabe", "maus_nicht_frei") and echt.fragen == []
    attrappe.loslassen.set()
    warte_bis(lambda: laufende_schleife() is None and not haengt())

    # Erst die Schleife, dann der zweite.
    gefragt, weiter = threading.Event(), threading.Event()

    def agent(_):
        gefragt.set()
        weiter.wait(10)
        return j(aktion="fertig", ergebnis="offen")

    anderer = bauen()
    ok, erste, _ = start(echt, agent=agent)
    assert ok is True and gefragt.wait(5)
    von_aussen_schliessen(echt, erste["task_id"])
    ok, abgelehnt, _ = start(echt, fremd_fahren(anderer))
    weiter.set()
    assert (ok, abgelehnt["grund"], anderer.auftraege) == (False, "schon_eine_aufgabe", [])


def test_ein_haengender_fremder_haelt_die_maus_und_sperrt_auch_die_schleife(echt, bauen):  # noqa: F811
    enden = []
    attrappe = bauen("taub")
    ok, erste, _ = start(echt, fremd_fahren(attrappe), ende=enden.append)
    assert ok is True and attrappe.begonnen.wait(5)
    (echt.ordner / "STOP").touch()
    warte_bis(lambda: laufende_schleife() is None)
    (echt.ordner / "STOP").unlink()
    assert (enden[0]["zustand"], enden[0]["grund"]) == ("fehlgeschlagen", "reagiert_nicht")
    assert echt.buch(erste["task_id"])["zustand"] == "fehlgeschlagen" and attrappe.gestoppt >= 1
    assert haengt() and not attrappe.zurueck.is_set()

    anderer = bauen()
    for fahrer_ in (None, fremd_fahren(anderer)):          # Schleife und zweiter, im Hintergrund
        ok, ergebnis, fehler = start(echt, fahrer_)
        assert (ok, ergebnis["grund"]) == (False, "maus_nicht_frei")
        assert antwort_fuer_desktop("desktop_task_start", ok, ergebnis, fehler) == grund_satz("maus_nicht_frei", ZWEITER)
        buch = echt.buch(ergebnis["task_id"])              # auch der Schleife sagt das Buch, was hilft
        assert (buch["zustand"], buch["ergebnis"]) == ("abgebrochen", grund_satz("maus_nicht_frei", ZWEITER))
    ok, ergebnis, _ = nach_aufgabenstart(                  # die Schleife ohne Hintergrund
        _start_umschlag(echt), herkunft="getippt", tagesrest=5,
        bindungen=lambda tagesrest: {"werkzeug": echt.werkzeug, "agent": echt.agent_mit(), "budget_rest": tagesrest})
    assert (ok, ergebnis["grund"]) == (False, "maus_nicht_frei")
    ergebnis, buch = fahren(echt, anderer)                 # und fremd_fahren selbst
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (
        "fehlgeschlagen", "maus_nicht_frei", "fehlgeschlagen")
    assert echt.fragen == [] and anderer.auftraege == []

    attrappe.loslassen.set()                               # endet er doch noch, geht es weiter
    warte_bis(lambda: not haengt())
    ergebnis, _ = fahren(echt, anderer)
    assert ergebnis["zustand"] == "fertig" and len(enden) == 1


def test_wer_nicht_reagiert_wird_weiter_angehalten_bis_er_steht(echt, bauen):  # noqa: F811
    attrappe, zugleich, hoechstens, sperre = bauen("taub"), [0], [0], threading.Lock()

    def stoppen():
        with sperre:
            zugleich[0] += 1
            hoechstens[0] = max(hoechstens[0], zugleich[0])
        time.sleep(0.05)                                   # länger als der Abstand der Nachwache
        with sperre:
            zugleich[0] -= 1
            attrappe.gestoppt += 1

    attrappe.stoppen = stoppen
    lauf = im_faden(lambda: fahren(echt, attrappe))
    assert attrappe.begonnen.wait(5)
    (echt.ordner / "STOP").touch()
    lauf.join(5)
    assert not lauf.is_alive() and haengt() and modul.reagiert_nicht()
    vorher = attrappe.gestoppt
    warte_bis(lambda: attrappe.gestoppt >= vorher + 4)     # ohne dass jemand noch einmal Stopp sagt
    assert hoechstens == [1]
    attrappe.loslassen.set()
    warte_bis(lambda: not haengt())
    warte_bis(lambda: not [f for f in threading.enumerate() if f.name.startswith(("desktop-nach", "desktop-stoppen"))])
    vorher = attrappe.gestoppt
    time.sleep(0.1)
    assert attrappe.gestoppt == vorher and not modul.reagiert_nicht()


def test_wirft_er_und_scheitert_das_anhalten_bleibt_der_platz_belegt(echt, bauen, caplog):  # noqa: F811
    """Sein Faden ist zu Ende, aber niemand weiß, ob das Programm die Maus losgelassen hat."""
    attrappe, rufe, geht = bauen("wirft"), [], threading.Event()

    def stoppen():
        rufe.append(1)
        if not geht.is_set():
            raise OSError("geheimer Satz")

    attrappe.stoppen = stoppen
    try:
        ergebnis, buch = fahren(echt, attrappe)
        assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (
            "fehlgeschlagen", "reagiert_nicht", "fehlgeschlagen")
        assert buch["ergebnis"] == grund_satz("reagiert_nicht", ZWEITER)
        assert haengt() and modul.reagiert_nicht() and modul.steht(ergebnis["task_id"]) is False
        ergebnis, buch = fahren(echt, bauen())
        assert (ergebnis["grund"], buch["ergebnis"]) == ("maus_nicht_frei", grund_satz("maus_nicht_frei", ZWEITER))
        warte_bis(lambda: len(rufe) >= 5)
        assert haengt() and caplog.text.count("stoppen: OSError") == 1 and "geheim" not in caplog.text
    finally:
        geht.set()
    warte_bis(lambda: not haengt())                        # die Nachwache holt es nach
    assert fahren(echt, bauen())[0]["zustand"] == "fertig"


def test_solange_er_noch_anhaelt_heisst_es_nicht_reagiert_nicht(echt, bauen):  # noqa: F811
    attrappe = bauen("taub")
    lauf = im_faden(lambda: fahren(echt, attrappe))
    assert attrappe.begonnen.wait(5)
    assert haengt() and not modul.reagiert_nicht()         # niemand hat angehalten
    attrappe.loslassen.set()
    lauf.join(5)
    assert not modul.reagiert_nicht()


def test_viele_starts_zugleich_fahren_nie_zu_zweit(echt):  # noqa: F811
    """Ohne das Buch als Hilfe: Nur die Sperre von ``fremd_fahren`` trennt die Fäden."""
    gleichzeitig, hoechstens, sperre = [0], [0], threading.Lock()

    class Zaehlt(Attrappe):
        def fuehre(self, auftrag, *, melden, halt):
            with sperre:
                gleichzeitig[0] += 1
                hoechstens[0] = max(hoechstens[0], gleichzeitig[0])
            time.sleep(0.005)
            with sperre:
                gleichzeitig[0] -= 1
            return self.antwort

    def werkzeug(name, argumente):
        return {"id": argumente["task_id"], "zustand": "laeuft", "trocken": False, "not_aus": False}

    schranke, ergebnisse = threading.Barrier(8), []

    def lauf(nr):
        schranke.wait(5)
        for n in range(5):
            ergebnisse.append(fremd_fahren(Zaehlt())(f"dt-20260101-00000{nr}-00000{n}", "A", werkzeug=werkzeug))

    faeden = [im_faden(lambda nr=nr: lauf(nr)) for nr in range(8)]
    for faden in faeden:
        faden.join(15)
    assert len(ergebnisse) == 40 and hoechstens == [1]
    assert {e["grund"] for e in ergebnisse} <= {"zweiter_meldet_fertig", "maus_nicht_frei"}


def test_ein_gescheiterter_start_des_fadens_gibt_die_maus_frei(echt, bauen, monkeypatch):  # noqa: F811
    class KeinFaden(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    kennung = echt.start()
    with monkeypatch.context() as m:
        m.setattr(threading, "Thread", KeinFaden)
        with pytest.raises(RuntimeError):
            fremd_fahren(bauen())(kennung, AUFTRAG, werkzeug=echt.werkzeug)
    assert not haengt() and halt_setzen(kennung) is False


# --- Leitstelle, Plan-Ausführer, Aufgabenbuch -----------------------------------------------


def getippte_aufgabe(plan_ausfuehrer, **mehr):
    """Wie die Abkürzung im Chat, an der Leitstelle vorbei; wartet, bis nichts mehr läuft."""
    plan_ausfuehrer.execute(Plan("shortcut_1", f"Desktop-Aufgabe: {AUFTRAG}", "", [
        HopSpec(step_id="s1", description="x", capability="desktop_task_start", arg_kwarg="task",
                arg_template=AUFTRAG)]), eingabe_herkunft=GETIPPT, **mehr)
    warte_bis(lambda: laufende_aufgabe() is None)


def test_der_gewuenschte_zweite_faehrt_und_beide_berichte_nennen_ihn(brain, openfang, zweiter):  # noqa: F811
    attrappe = zweiter(meldungen=["a", "b", "c", "d"])
    kennung = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "zweiter"})[1]["id"]
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    muster = re.escape(f"{AUFTRAG}. Editor ist offen. ") + r"\(zweiter Ausführer, 4 Schritte, \d+ s\)"
    assert re.fullmatch("Erledigt: " + muster, leitstelle().stand(kennung)["bericht"])
    assert re.search("- " + muster, leitstelle().bericht()["text"])
    assert attrappe.auftraege == [AUFTRAG] and openfang.nachrichten == []


def test_eine_getippte_aufgabe_folgt_nur_dem_schalter(pe, openfang, zweiter, monkeypatch):  # noqa: F811
    attrappe = zweiter()
    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    # Auch ein Bündel vom Aufrufer wählt keinen Ausführer.
    getippte_aufgabe(pe, openfang_handoff_bundle={"desktop_ausfuehrer": "zweiter"},
                     start_state={"desktop_ausfuehrer": "zweiter"})
    assert len(openfang.nachrichten) == 1 and attrappe.auftraege == []

    monkeypatch.setenv(SCHALTER, "zweiter")
    getippte_aufgabe(pe)
    assert len(openfang.nachrichten) == 1 and attrappe.auftraege == [AUFTRAG]


def test_die_gewoehnlichen_planwege_kennen_die_wahl_nicht():
    quelle = (ROOT / "brain/the_brain/web/routers/introspection.py").read_text(encoding="utf-8")
    assert "desktop_ausfuehrer" not in quelle


def test_der_wunsch_schleife_geht_vor_dem_schalter(brain, openfang, zweiter, monkeypatch):  # noqa: F811
    monkeypatch.setenv(SCHALTER, "zweiter")
    attrappe = zweiter()
    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    kennung = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "schleife"})[1]["id"]
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    assert len(openfang.nachrichten) == 1 and attrappe.auftraege == []
    assert "zweiter Ausführer" not in leitstelle().stand(kennung)["bericht"]


def test_ein_stopp_haelt_den_zweiten_an_und_ist_erst_danach_ok(brain, echt, zweiter):  # noqa: F811
    attrappe = zweiter("wartet", meldungen=["a", "b"])
    kennung = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "zweiter"})[1]["id"]
    assert attrappe.begonnen.wait(10)
    antwort = brain.post("/api/desktop/stopp").json()
    assert antwort["ok"] is True and attrappe.zurueck.is_set() and attrappe.gestoppt >= 1
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    assert leitstelle().stand(kennung)["bericht"] == (
        f"Angehalten: {AUFTRAG}. Bis dahin: 2 Schritte (zweiter Ausführer).")
    assert [b["zustand"] for b in buecher(echt)] == ["abgebrochen"]


def test_haengt_der_zweite_ist_kein_stopp_ok_und_nichts_neues_startet(brain, pe, openfang, zweiter):  # noqa: F811
    attrappe = zweiter("taub")
    erster = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "zweiter"})[1]["id"]
    assert attrappe.begonnen.wait(10)
    warte_bis(lambda: leitstelle().stand(erster)["zustand"] == "laeuft")
    antwort = brain.post("/api/desktop/stopp").json()
    assert (antwort["ok"], antwort["grund"]) == (False, "reagiert_nicht")
    warte_bis(lambda: laufende_aufgabe() is None)
    # Das Buch hat der Stopp geschlossen. Trotzdem darf nirgends "Angehalten" stehen.
    assert leitstelle().stand(erster)["bericht"].startswith("Nicht geschafft: ")
    assert grund_satz("reagiert_nicht") in leitstelle().stand(erster)["bericht"]
    # Auch jetzt, wo keine Aufgabe mehr offen ist, wäre "es lief nichts" falsch.
    vorher = attrappe.gestoppt
    antwort = brain.post("/api/desktop/stopp").json()
    assert (antwort["ok"], antwort["text"], antwort["grund"]) == (
        False, "Das Anhalten hat nicht geklappt.", "reagiert_nicht")
    assert attrappe.gestoppt > vorher                      # und jeder Stopp versucht es noch einmal

    getippte_aufgabe(pe)
    naechster = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    warte_bis(lambda: leitstelle().stand(naechster)["fertig"])
    assert leitstelle().stand(naechster)["zustand"] == "abgelehnt"
    # Der Auftrag ging an die Schleife. Aufgehalten hat ihn der zweite, und den Ausweg liest man auch hier.
    bericht = leitstelle().stand(naechster)["bericht"]
    assert grund_satz("maus_nicht_frei", ZWEITER) in bericht and "(zweiter Ausführer)" not in bericht
    assert openfang.nachrichten == [] and len(attrappe.auftraege) == 1

    attrappe.loslassen.set()
    warte_bis(lambda: not haengt())
    antwort = brain.post("/api/desktop/stopp").json()
    assert antwort["ok"] is True and "grund" not in antwort
    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    dritter = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    warte_bis(lambda: leitstelle().stand(dritter)["fertig"])
    assert leitstelle().stand(dritter)["zustand"] == "fertig"


def test_ein_stopp_kurz_vor_der_fahrt_wird_nachgeholt(echt, openfang, bauen, monkeypatch):  # noqa: F811
    """Der erste Halt kommt zu früh, die Fahrt liest das Buch noch offen und beginnt, dann schließt der Stopp es."""
    monkeypatch.setattr(modul, "TAKT_S", 3)                # der Wächter allein sähe es zu spät
    attrappe = bauen("wartet")
    kennung, laeufe = echt.start(), []
    echter_aufruf = desktop_leitstelle.fester_aufruf

    def schliessen(*args):
        laeufe.append(im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug)))
        assert attrappe.begonnen.wait(5)
        return echter_aufruf(*args)

    monkeypatch.setattr(desktop_leitstelle, "fester_aufruf", schliessen)
    assert anhalten(kennung) is True
    assert attrappe.zurueck.is_set()
    laeufe[0].join(5)


def test_ein_stopp_wartet_bis_das_programm_wirklich_steht(echt, openfang, bauen):  # noqa: F811
    attrappe = bauen("taub")
    attrappe.stoppen = lambda: threading.Timer(0.15, attrappe.loslassen.set).start()
    kennung = echt.start()
    lauf = im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug))
    assert attrappe.begonnen.wait(5)
    assert anhalten(kennung) is True and attrappe.zurueck.is_set()
    lauf.join(5)


class WirftBeimHalt(Attrappe):
    """Beendet sich auf den Halt hin mit einem Fehler; anhalten lässt es sich immer."""

    def fuehre(self, auftrag, *, melden, halt):
        self.begonnen.set()
        halt.wait(20)
        time.sleep(0.02)                                   # da wartet der Stopp schon auf das Ende
        raise RuntimeError("angehalten")


def offenes_buch(name, argumente):
    return {"id": argumente["task_id"], "zustand": "laeuft", "trocken": False, "not_aus": False}


def test_wer_auf_den_halt_hin_wirft_gilt_jedes_mal_als_angehalten(monkeypatch):
    """Das Programm endet, und die Fahrt ruft ihr eigenes ``stoppen``, gerade bevor der Stopp nachsieht. Damit das
    jedes Mal zusammentrifft, wartet der Stopp hier darauf, und der neue Faden beginnt 5 ms, nachdem er eingetragen ist."""
    echtes_start, echtes_join, eingetragen = threading.Thread.start, threading.Thread.join, threading.Event()
    stoppt = threading.current_thread()

    def start(faden):
        if faden.name.startswith("desktop-stoppen") and threading.current_thread() is not stoppt:
            eingetragen.set()
            time.sleep(0.005)
        echtes_start(faden)

    def join(faden, timeout=None):
        echtes_join(faden, timeout)
        if faden.name.startswith("desktop-zweiter") and threading.current_thread() is stoppt:
            assert eingetragen.wait(5)

    monkeypatch.setattr(modul, "ordner", lambda: None)
    monkeypatch.setattr(desktop_leitstelle, "_im_buch_schliessen", lambda *_, **__: True)
    bestaetigt = []
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", start)
        m.setattr(threading.Thread, "join", join)
        for nr in range(100):
            attrappe, kennung = WirftBeimHalt(), f"dt-20260101-000000-{nr:06x}"
            eingetragen.clear()
            lauf = im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=offenes_buch))
            assert attrappe.begonnen.wait(5)
            try:
                bestaetigt.append(anhalten(kennung))
            except RuntimeError as fehler:
                bestaetigt.append(str(fehler))
            lauf.join(5)
            warte_bis(lambda: not haengt())
    assert Counter(bestaetigt) == {True: 100}


def test_ein_weiterer_stopp_macht_aus_einem_gelungenen_kein_reagiert_nicht(monkeypatch):
    """Er kommt, wenn die Fahrt ihr eigenes ``stoppen`` gerade abgewartet hat, und läuft noch, wenn sie nachsieht."""
    monkeypatch.setattr(modul, "ordner", lambda: None)
    kennung, attrappe, weitere = "dt-20260101-000000-abcdef", WirftBeimHalt(), []
    attrappe.stoppen = lambda: time.sleep(0.05)
    echtes_join = threading.Thread.join

    def join(faden, timeout=None):
        echtes_join(faden, timeout)
        if faden.name.startswith("desktop-stoppen") and not weitere:
            weitere.append(halt_setzen(kennung))

    monkeypatch.setattr(threading.Thread, "join", join)
    im_faden(lambda: attrappe.begonnen.wait(5) and halt_setzen(kennung))
    ergebnis = fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=offenes_buch)
    assert (weitere, ergebnis["grund"]) == ([True], "gestoppt")
    warte_bis(lambda: not haengt())


def test_der_eigene_stopp_gilt_auch_bei_mehreren_prozessen(echt, openfang, bauen, monkeypatch):  # noqa: F811
    monkeypatch.setenv(PROZESSE, "2")
    attrappe = bauen("wartet")
    kennung = echt.start()
    lauf = im_faden(lambda: fremd_fahren(attrappe)(kennung, AUFTRAG, werkzeug=echt.werkzeug))
    assert attrappe.begonnen.wait(5)
    echter_aufruf = desktop_leitstelle.fester_aufruf

    def nach_dem_waechter(*args):
        lauf.join(5)                                       # der Wächter hat das Buch zuerst geschlossen
        assert not lauf.is_alive()
        return echter_aufruf(*args)

    monkeypatch.setattr(desktop_leitstelle, "fester_aufruf", nach_dem_waechter)
    assert anhalten(kennung) is True


def test_schreiben_stopp_und_waechter_zugleich_ins_buch_versucht_es_jeder_noch_einmal(
        echt, openfang, bauen, monkeypatch):  # noqa: F811
    """Unter Windows scheitert dabei einer von beiden an der Datei des anderen."""
    fehler = {"waechter": 1, "stopp": 1}

    def werkzeug(name, argumente):
        if name == "desktop_task_finish" and fehler["waechter"]:
            fehler["waechter"] -= 1
            raise WerkzeugFehler("RuntimeError: aufgabenbuch_unlesbar: x")
        return echt.werkzeug(name, argumente)

    ergebnis, buch = fahren(echt, bauen(), werkzeug=werkzeug)
    assert (ergebnis["zustand"], buch["zustand"]) == ("fertig", "fertig")

    echter_aufruf = desktop_leitstelle.fester_aufruf

    def aufruf(*args):
        if fehler["stopp"]:
            fehler["stopp"] -= 1
            raise WerkzeugFehler("RuntimeError: aufgabenbuch_unlesbar: x")
        return echter_aufruf(*args)

    monkeypatch.setattr(desktop_leitstelle, "fester_aufruf", aufruf)
    assert anhalten(echt.start()) is True


@pytest.mark.parametrize("art", ["schafft", "wirft", "taub", "wartet"])
def test_jede_aufgabe_des_zweiten_steht_im_buch_mit_ende(brain, echt, zweiter, art):  # noqa: F811
    attrappe = zweiter(art)
    kennung = bestellen(brain, {"text": AUFTRAG, "ausfuehrer": "zweiter"})[1]["id"]
    assert attrappe.begonnen.wait(10)
    if art in ("taub", "wartet"):
        (echt.ordner / "STOP").touch()
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    [buch] = buecher(echt)
    assert buch["aufgabe"] == AUFTRAG and buch["beendet"] is not None and buch["ergebnis"]
    assert buch["zustand"] == {"schafft": "fertig", "wartet": "abgebrochen"}.get(art, "fehlgeschlagen")


# --- Gründe --------------------------------------------------------------------------------


def test_jeder_grund_hat_einen_satz():
    quelle = Path(modul.__file__).read_text(encoding="utf-8")
    codes = set(re.findall(r'"((?:zweiter|trockenlauf|ausfuehrer|reagiert|maus)_[a-z_]+)"', quelle))
    assert {"zweiter_gescheitert", "zweiter_adresse_unzulaessig", "reagiert_nicht", "maus_nicht_frei"} <= codes
    assert [c for c in codes - {"zweiter_meldet_fertig"} if grund_satz(c).startswith(GRUND_UNBEKANNT)] == []


@pytest.mark.parametrize(("code", "satz"), [
    ("zweiter_nicht_eingerichtet", "Der zweite Ausführer ist nicht eingerichtet."),
    ("zweiter_nicht_erreichbar", "Der zweite Ausführer läuft nicht."),
    ("zweiter_anbindung_fehlt", "Der zweite Ausführer läuft, ist aber noch nicht angebunden."),
    ("trockenlauf_nicht_moeglich", "Der zweite Ausführer kann keinen Trockenlauf; echte Klicks sind aus."),
    ("klicks_ausgeschaltet", "Echte Klicks wurden ausgeschaltet, darum wurde der Auftrag angehalten."),
])
def test_die_saetze_sind_woertlich_vereinbart(code, satz):
    assert grund_satz(code) == satz


# --- Trockenlauf, Gründe und Schritte des zweiten --------------------------------------------


class Anschluss(Verbindung):
    """Eine Verbindung, die Trockenlauf kann und wie der Starter antwortet."""

    kann_trocken = True

    def __init__(self, antwort=None, grund=None):
        super().__init__()
        self.antwort = {"zustand": "fertig", "ergebnis": "ok"} if antwort is None else antwort
        self.grund, self.trocken = grund, []

    def bereit(self):
        return self.grund

    def auftrag(self, text, melden, halt, **mehr):
        self.auftraege.append(text)
        self.trocken.append(mehr)
        melden("läuft seit 15 s")
        return self.antwort


@pytest.fixture
def angeschlossen(monkeypatch):
    monkeypatch.setattr(modul, "_erreichbar", lambda ziel, zeit_s: True)
    return lambda verbindung: ZweiterAusfuehrer("http://127.0.0.1:8183", verbindung=verbindung)


@pytest.mark.parametrize(("angabe", "kann"), [(True, True), (False, False), (1, False), ("ja", False), (None, False)])
def test_trockenlauf_kann_er_nur_wenn_seine_verbindung_es_klar_sagt(angabe, kann):
    verbindung = Anschluss()
    verbindung.kann_trocken = angabe
    zweiter_ = ZweiterAusfuehrer("http://127.0.0.1:8183", verbindung=verbindung)
    assert (zweiter_.nimmt_trocken, zweiter_.kann_trocken) == (kann, kann)
    zweiter_.fuehre("A", melden=print, halt=threading.Event(), trocken=False)
    assert verbindung.trocken == [{"trocken": False} if kann else {}]


def test_ohne_verbindung_oder_ohne_angabe_kann_er_keinen_trockenlauf():
    for verbindung in (None, Verbindung()):
        zweiter_ = ZweiterAusfuehrer("http://127.0.0.1:8183", verbindung=verbindung)
        assert (zweiter_.nimmt_trocken, zweiter_.kann_trocken) == (False, False)


def test_ohne_angabe_beim_aufruf_ist_es_ein_trockenlauf():
    verbindung = Anschluss()
    ZweiterAusfuehrer("x", verbindung=verbindung).fuehre("A", melden=print, halt=threading.Event())
    assert verbindung.trocken == [{"trocken": True}]


@pytest.mark.parametrize(("im_buch", "erwartet"), [
    (True, True), (False, False), (None, True), ("nein", True), ("False", True), (0, True)])
def test_nur_ein_klares_nein_im_buch_ist_kein_trockenlauf(echt, angeschlossen, im_buch, erwartet):  # noqa: F811
    def werkzeug(name, argumente):
        antwort = echt.werkzeug(name, argumente)
        return {**antwort, "trocken": im_buch} if name == "desktop_task_status" else antwort

    verbindung = Anschluss()
    ergebnis, buch = fahren(echt, angeschlossen(verbindung), werkzeug=werkzeug)
    assert verbindung.trocken == [{"trocken": erwartet}] and ergebnis["zustand"] == "fertig"
    assert buch["ergebnis"] == ("Trockenlauf – nichts ausgeführt. ok" if erwartet else "ok")


def test_fehlt_die_angabe_im_buch_ist_es_ein_trockenlauf(echt, angeschlossen):  # noqa: F811
    def werkzeug(name, argumente):
        antwort = echt.werkzeug(name, argumente)
        return {k: v for k, v in antwort.items() if k != "trocken"} if name == "desktop_task_status" else antwort

    verbindung = Anschluss()
    ergebnis, _ = fahren(echt, angeschlossen(verbindung), werkzeug=werkzeug)
    assert (verbindung.trocken, ergebnis["trocken"]) == ([{"trocken": True}], None)


@pytest.mark.parametrize("nimmt", [None, False, 1, "ja"])
def test_wer_trocken_nicht_klar_nimmt_bekommt_es_nicht(trocken, bauen, nimmt):  # noqa: F811
    attrappe = bauen()                                     # ihr ``fuehre`` würfe bei einer Angabe mehr
    attrappe.kann_trocken = True
    if nimmt is not None:
        attrappe.nimmt_trocken = nimmt
    assert fahren(trocken, attrappe)[0]["zustand"] == "fertig" and attrappe.auftraege == [AUFTRAG]


GRUENDE = {
    "keine_ziel_app", "braucht_bestaetigung", "ziel_app_startet_nicht", "ziel_app_nicht_offen", "fenster_gesperrt",
    "zweiter_beschaeftigt", "zweiter_nicht_eingerichtet", "zweiter_unvollstaendig", "zweiter_port_belegt",
    "zweiter_abo_nicht_erreichbar", "zweiter_nicht_erreichbar", "zweiter_schluessel", "zweiter_aufruf_falsch",
    "zweiter_anderer_laeuft", "zweiter_abgebrochen", "budget_erschoepft", "zeitgrenze", "gestoppt", "not_aus",
}
# Gründe der Schleife und dieses Moduls, ein erfundener und was gar kein Text ist.
FREMDE_GRUENDE = ["rundengrenze", "agent_meldet_fertig", "von_aussen_beendet", "reagiert_nicht", "maus_nicht_frei",
                  "zweiter_meldet_fertig", "ganz_neu", " gestoppt", "Not_Aus", "", None, True, ["gestoppt"], {"a": 1}]


def test_die_erlaubten_gruende_sind_vereinbart():
    assert modul.GRUENDE_DES_ZWEITEN == GRUENDE and isinstance(modul.GRUENDE_DES_ZWEITEN, frozenset)


@pytest.mark.parametrize("grund", sorted(GRUENDE))
def test_ein_erlaubter_grund_kommt_durch(echt, bauen, grund):  # noqa: F811
    ergebnis, buch = fahren(echt, bauen(antwort={"zustand": "fehlgeschlagen", "grund": grund, "ergebnis": ""}))
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == ("fehlgeschlagen", grund, "fehlgeschlagen")
    assert buch["ergebnis"] == ergebnis["ergebnis"] == grund_satz(grund, ZWEITER)


@pytest.mark.parametrize("grund", FREMDE_GRUENDE, ids=repr)
@pytest.mark.parametrize("zustand", ["fehlgeschlagen", "abgebrochen"])
def test_ein_anderer_grund_kommt_nie_durch(echt, bauen, zustand, grund):  # noqa: F811
    ergebnis, buch = fahren(echt, bauen(antwort={"zustand": zustand, "grund": grund, "ergebnis": "x"}))
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (
        "fehlgeschlagen", "zweiter_gescheitert", "fehlgeschlagen")
    assert buch["ergebnis"] == "x"


def test_zu_einem_erlaubten_grund_bleibt_der_text_des_programms(echt, bauen):  # noqa: F811
    antwort = {"zustand": "fehlgeschlagen", "grund": "braucht_bestaetigung", "ergebnis": "Soll\nich senden?"}
    assert fahren(echt, bauen(antwort=antwort))[1]["ergebnis"] == "Soll ich senden?"


@pytest.mark.parametrize("grund", ["gestoppt", "not_aus", "budget_erschoepft", "rundengrenze"])
def test_fertig_mit_einem_grund_bleibt_fertig(echt, bauen, grund):  # noqa: F811
    ergebnis, _ = fahren(echt, bauen(antwort={"zustand": "fertig", "grund": grund, "ergebnis": "ok"}))
    assert (ergebnis["zustand"], ergebnis["grund"]) == ("fertig", "zweiter_meldet_fertig")


@pytest.mark.parametrize("grund", sorted(GRUENDE))
def test_abgebrochen_ist_nur_was_angehalten_wurde(echt, bauen, grund):  # noqa: F811
    attrappe = bauen(antwort={"zustand": "abgebrochen", "grund": grund, "schritte": 2})
    ergebnis, buch = fahren(echt, attrappe)
    zustand = "abgebrochen" if grund in ("gestoppt", "not_aus") else "fehlgeschlagen"
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == (zustand, grund, zustand)
    assert attrappe.gestoppt == 1
    if grund == "gestoppt":                                # etwa zweimal Esc, vom Programm selbst bemerkt
        assert einzelbericht(eintrag_aus_abschluss({**ergebnis, "aufgabe": buch})) == (
            f"Angehalten: {AUFTRAG}. Bis dahin: 2 Schritte (zweiter Ausführer).")


@pytest.mark.parametrize(("grund", "erwartet"), [
    (None, None), *((g, g) for g in sorted(GRUENDE)),
    *((g, "zweiter_gescheitert") for g in FREMDE_GRUENDE if g is not None),
    ("zweiter_anbindung_fehlt", "zweiter_gescheitert"), (False, "zweiter_gescheitert")], ids=repr)
def test_die_verbindung_sagt_ob_sie_bereit_ist(angeschlossen, grund, erwartet):
    assert angeschlossen(Anschluss(grund=grund)).bereit() == erwartet


def test_die_verbindung_wird_erst_nach_den_eigenen_pruefungen_gefragt(monkeypatch):
    verbindung, gefragt = Anschluss(), []
    verbindung.bereit = lambda: gefragt.append(1)
    monkeypatch.setattr(modul, "_erreichbar", lambda ziel, zeit_s: False)
    adressen = ("", "http://192.0.2.7", "http://127.0.0.1:1")
    assert [ZweiterAusfuehrer(a, verbindung=verbindung).bereit() for a in adressen] == [
        "zweiter_nicht_eingerichtet", "zweiter_adresse_unzulaessig", "zweiter_nicht_erreichbar"]
    assert gefragt == []


def test_ist_die_verbindung_nicht_bereit_faehrt_nichts(echt, angeschlossen):  # noqa: F811
    verbindung = Anschluss(grund="zweiter_port_belegt")
    ergebnis, buch = fahren(echt, angeschlossen(verbindung))
    assert (ergebnis["zustand"], ergebnis["grund"], verbindung.auftraege) == ("fehlgeschlagen", "zweiter_port_belegt", [])
    assert buch["ergebnis"] == "Der Port, den der zweite Ausführer braucht, ist belegt."


@pytest.mark.parametrize("zustand", ["fertig", "fehlgeschlagen"])
@pytest.mark.parametrize(("schritte", "erwartet"), [
    (3, 3), (0, 0), (True, 2), (False, 2), (-1, 2), ("5", 2), (3.0, 2), (None, 2), ([1], 2)], ids=repr)
def test_echte_schritte_gehen_vor_der_zahl_der_meldungen(echt, bauen, schritte, erwartet, zustand):  # noqa: F811
    attrappe = bauen(meldungen=["läuft seit 15 s", "läuft seit 30 s"],
                     antwort={"zustand": zustand, "ergebnis": "ok", "schritte": schritte})
    assert fahren(echt, attrappe)[0]["aufrufe"] == erwartet


def test_auch_nach_einem_stopp_zaehlen_die_echten_schritte(echt, bauen):  # noqa: F811
    attrappe = bauen("wartet", meldungen=["läuft seit 15 s"], antwort={"zustand": "abgebrochen", "schritte": 4})
    im_faden(lambda: attrappe.begonnen.wait(5) and halt_setzen(kennung_im_ordner(echt)))
    ergebnis, _ = fahren(echt, attrappe)
    assert (ergebnis["grund"], ergebnis["aufrufe"]) == ("gestoppt", 4)


def test_jeder_grund_des_starters_ist_bekannt_und_hat_einen_satz():
    """Alles, was dort wie ein Grund aussieht. Kommt einer dazu, fällt er hier auf."""
    andere = {"haelt_an", "seit_s"}               # ein Zustand und ein Feld
    gefunden = set()
    for name in ("auswertung", "lauf", "zielapp", "einstellungen"):
        baum = ast.parse((ROOT / f"spaces/desktop/starter/{name}.py").read_text(encoding="utf-8"))
        texte = {k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        gefunden |= {s for s in texte if re.fullmatch(r"[a-z]+(_[a-z]+)+|gestoppt|zeitgrenze", s)}
    gefunden -= andere
    assert {"ziel_app_nicht_offen", "zweiter_port_belegt", "zweiter_unvollstaendig", "gestoppt"} <= gefunden
    assert gefunden <= GRUENDE | {"zweiter_gescheitert", "zweiter_meldet_fertig"}
    assert [g for g in GRUENDE | {"zweiter_gescheitert"} if grund_satz(g).startswith(GRUND_UNBEKANNT)] == []


# --- Lebenszeichen und Fehler mit Grund ------------------------------------------------------


@pytest.mark.parametrize("antwort", [{"zustand": "fehlgeschlagen", "grund": "zeitgrenze"}, {"zustand": "fertig"}, None])
def test_lebenszeichen_einer_verbindung_sind_nie_schritte(echt, angeschlossen, antwort):  # noqa: F811
    verbindung = Anschluss()
    verbindung.antwort = antwort
    ergebnis, _ = fahren(echt, angeschlossen(verbindung))
    assert ergebnis["aufrufe"] == 0


@pytest.mark.parametrize(("angabe", "erwartet"), [
    ("zweiter_abgebrochen", "zweiter_abgebrochen"), ("nur_lokal", "zweiter_gescheitert"),
    (None, "zweiter_gescheitert"), (5, "zweiter_gescheitert")])
def test_ein_fehler_kann_einen_erlaubten_grund_tragen(echt, bauen, angabe, erwartet):  # noqa: F811
    class MitGrund(RuntimeError):
        grund = angabe

    attrappe = bauen()

    def fuehre(auftrag, *, melden, halt):
        raise MitGrund("geheimer Satz")

    attrappe.fuehre = fuehre
    ergebnis, buch = fahren(echt, attrappe)
    assert (ergebnis["zustand"], ergebnis["grund"], buch["zustand"]) == ("fehlgeschlagen", erwartet, "fehlgeschlagen")
    assert attrappe.gestoppt == 1 and "geheim" not in str(ergebnis) + str(buch)


def test_ein_gesperrtes_fenster_heisst_beim_zweiten_anders(echt, bauen, angeschlossen):  # noqa: F811
    satz = "Ein Fenster der App steht auf der Sperrliste."
    antwort = {"zustand": "fehlgeschlagen", "grund": "fenster_gesperrt", "ergebnis": ""}
    for ausfuehrer in (bauen(antwort=antwort), angeschlossen(Anschluss(grund="fenster_gesperrt"))):
        assert fahren(echt, ausfuehrer)[1]["ergebnis"] == satz

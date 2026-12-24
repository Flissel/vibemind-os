"""Die ganze Kette des zweiten Ausführers: HTTP, Leitstelle, Plan-Ausführer, Fahrt, Anschluss, Starter, Programm.

Der Starter läuft als eigener Prozess und fährt ein Stellvertreter-Programm mit dem wirklichen ``Programm`` samt Job.
Attrappen stehen nur an den Rändern: OpenFang vor dem Aufgabenbuch, Fensterliste, Start der App und Abo-Auskunft im
Starter (``starter_fuer_die_kette.py``). Kein Modell, kein echtes Fenster, kein Klick.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys

import psutil
import pytest

from core import desktop_ausfuehrer, desktop_freefall, desktop_leitstelle
from core.desktop_ausfuehrer import ADRESSE, haengt
from core.desktop_bericht import grund_satz
from core.desktop_schleife import laufende_schleife
from test_desktop_freefall import UNERREICHBAR, ZIEL, adressen  # noqa: F401 - Vorrichtung
from test_desktop_leitstelle_weg import (  # noqa: F401 - Vorrichtungen
    AUFTRAG, SPRACHE, bestellen, brain, buecher, openfang, pe, umgebung, warte_bis,
    _kein_test_leert_einen_echten_verlauf,
)
from test_desktop_schleife import ROOT, Aufbau

from spaces.desktop.starter.prozess import port_frei  # den Suchpfad ergänzt test_desktop_freefall

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Den Job des Starters gibt es nur unter Windows")

STARTER = ROOT / "brain/the_brain/tests/starter_fuer_die_kette.py"
EDITOR = {"programm": "notepad", "titel": "Unbenannt"}
FERTIG = "a1 ok=true\na2 ok=true\nsay: Hallo Welt steht da.\n"
GEDULD_S = 20


@pytest.fixture
def echt(tmp_path, monkeypatch, request):
    """Der Werkzeug-Dienst mit echtem Aufgabenbuch; mit ``indirect`` und ``False`` sind echte Klicks aus."""
    return Aufbau(tmp_path, monkeypatch, ausfuehren=getattr(request, "param", True))


mit_klicks_und_trocken = pytest.mark.parametrize("echt", [True, False], indirect=True, ids=["echt", "trocken"])


def zwei_freie_ports() -> list[int]:
    with socket.socket() as a, socket.socket() as b:
        for einer in (a, b):
            einer.bind(("127.0.0.1", 0))
        return [a.getsockname()[1], b.getsockname()[1]]


def weg(pid: int) -> bool:
    try:
        psutil.Process(pid).wait(GEDULD_S)
    except psutil.NoSuchProcess:
        pass
    except psutil.TimeoutExpired:
        return False
    return True


class Werkstatt:
    """Die Seite am PC: ein Starter als eigener Prozess und das, was sein Programm tun soll."""

    def __init__(self, ordner) -> None:
        self.ordner = ordner
        self.port, self.gehirn_port = zwei_freie_ports()
        self.exe = ordner / "bin" / "freefall-windows.exe"
        for datei in (self.exe, ordner / "brain" / "python" / "python.exe"):
            datei.parent.mkdir(parents=True)
            datei.touch()                                  # leer: Es muss nur da sein, gestartet wird es nie
        self.fenster(EDITOR)
        self.prozesse: list[subprocess.Popen] = []
        self.protokolle: list = []

    def fenster(self, *liste) -> None:
        (self.ordner / "fenster.json").write_text(json.dumps(liste), "utf-8")

    def programm(self, **angabe) -> None:
        """Legt fest, was das Programm bei jedem weiteren Start tut (Felder: ``stellvertreter_freefall.py``)."""
        self.protokolle.append(self.ordner / f"protokoll{len(self.protokolle)}.json")
        (self.ordner / "angabe.json").write_text(json.dumps({"protokoll": str(self.protokolle[-1]), **angabe}), "utf-8")

    def starten(self, schluessel: str = SPRACHE, *mehr: str) -> subprocess.Popen:
        werte = {k: v for k, v in os.environ.items() if not k.startswith("VIBEMIND_")} | {
            "__PYVENV_LAUNCHER__": sys.executable,         # so findet das eigentliche Python die Pakete der venv
            "VIBEMIND_DESKTOP_AUFGABEN_DIR": os.environ["VIBEMIND_DESKTOP_AUFGABEN_DIR"],
            "VIBEMIND_SPRACHE_SCHLUESSEL": schluessel,
            "VIBEMIND_DESKTOP_STARTER_PORT": str(self.port),
            "VIBEMIND_DESKTOP_FREEFALL_PORT": str(self.gehirn_port),
            "VIBEMIND_DESKTOP_FREEFALL_EXE": str(self.exe),
            "VIBEMIND_DESKTOP_FREEFALL_ABO_URL": "http://127.0.0.1:9/v1",
        }
        vorher = self.log().count("Starter läuft auf")
        with (self.ordner / "starter.log").open("ab") as log:
            # Nicht die python.exe der venv: Die startet das eigentliche Python erst als Kindprozess.
            prozess = subprocess.Popen([sys._base_executable, "-X", "utf8", str(STARTER), str(self.ordner), *mehr],
                                       cwd=ROOT, env=werte, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        self.prozesse.append(prozess)
        warte_bis(lambda: self.log().count("Starter läuft auf") > vorher or prozess.poll() is not None)
        assert prozess.poll() is None, self.log()
        return prozess

    def log(self) -> str:
        datei = self.ordner / "starter.log"
        return datei.read_text("utf-8") if datei.exists() else ""

    def zeilen(self, datei: str) -> list:
        pfad = self.ordner / datei
        return [json.loads(z) for z in pfad.read_text("utf-8").splitlines()] if pfad.exists() else []

    def protokoll(self) -> dict:
        """Was beim Programm ankam, sobald es läuft."""
        warte_bis(self.protokolle[-1].exists)
        return json.loads(self.protokolle[-1].read_text("utf-8"))

    def abraeumen(self) -> None:
        for prozess in self.prozesse:
            prozess.kill()
            prozess.wait(GEDULD_S)
        for datei in self.protokolle:
            pids = json.loads(datei.read_text("utf-8")) if datei.exists() else {}
            for pid in filter(None, (pids.get("pid"), pids.get("kind_pid"))):
                try:                                       # die PID kann inzwischen jemand anderem gehören
                    rest = psutil.Process(pid)
                    if any("stellvertreter_freefall.py" in teil for teil in rest.cmdline()):
                        rest.kill()
                except psutil.Error:
                    pass


@pytest.fixture
def werkstatt(echt, pe, monkeypatch, tmp_path):  # noqa: F811 - ``pe`` zuerst, damit hier zuerst aufgeräumt wird
    monkeypatch.setattr(desktop_freefall, "TAKT_S", 0.05)
    monkeypatch.setattr(desktop_freefall, "STILLE_S", 2.0)
    monkeypatch.setattr(desktop_ausfuehrer, "TAKT_S", 0.05)
    monkeypatch.setattr(desktop_ausfuehrer, "NACHWACHT_S", 0.1)
    w = Werkstatt(tmp_path / "pc")
    monkeypatch.setenv(ADRESSE, f"http://127.0.0.1:{w.port}")
    try:
        yield w
    finally:
        w.abraeumen()
        warte_bis(lambda: not haengt() and laufende_schleife() is None)


def auftrag(brain, text=AUFTRAG) -> str:  # noqa: F811
    status, daten = bestellen(brain, {"text": text, "ausfuehrer": "zweiter"})
    assert status == 202
    return daten["id"]


def ende(brain, kennung) -> dict:  # noqa: F811
    """Der Stand nach dem Ende, so wie ihn der Betreiber abfragt."""
    def stand():
        return brain.get(f"/api/desktop/auftrag/{kennung}").json()

    warte_bis(lambda: stand()["fertig"])
    return stand()


def wert(argumente: list[str], name: str) -> str:
    return argumente[argumente.index(name) + 1]


def test_ein_auftrag_bis_fertig(brain, echt, openfang, werkstatt, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG, logger="core")
    werkstatt.fenster()                                    # Der Editor ist zu, der Starter öffnet ihn.
    werkstatt.programm(ausgabe=FERTIG)
    werkstatt.starten()
    stand = ende(brain, auftrag(brain))

    assert (stand["zustand"], stand["trocken"], stand["ausfuehrer"]) == ("fertig", False, "zweiter")
    assert stand["bericht"].startswith(f"Erledigt: {AUFTRAG}. Hallo Welt steht da. (zweiter Ausführer, 2 Schritte, ")
    [buch] = buecher(echt)
    assert (buch["zustand"], buch["ergebnis"]) == ("fertig", "Hallo Welt steht da.")

    [befehl] = werkstatt.zeilen("starts.jsonl")
    angekommen = werkstatt.protokoll()
    assert befehl[0] == str(werkstatt.exe) and angekommen["argumente"] == befehl[1:]
    assert wert(befehl, "--text") == AUFTRAG and wert(befehl, "--mode") == "background"
    assert wert(befehl, "--private") == "notepad" and "--yes" in befehl
    assert wert(befehl, "--brain") == f"ws://127.0.0.1:{werkstatt.gehirn_port}/v1/session"
    assert 350 <= int(wert(befehl, "--seconds")) <= 400
    assert werkstatt.zeilen("apps.jsonl") == ["notepad.exe"]
    assert not [n for n in angekommen["umgebung"] if "VIBEMIND" in n.upper()]
    assert SPRACHE not in json.dumps(angekommen)

    assert openfang.nachrichten == [] and echt.dienst_aufrufe == []        # weder die Schleife noch ein eigener Klick
    unsere = werkstatt.log() + "".join(z.getMessage() for z in caplog.records
                                       if z.name.startswith(("core.desktop_freefall", "core.desktop_ausfuehrer")))
    assert not [satz for satz in (AUFTRAG, "Hallo Welt", SPRACHE) if satz in unsere]


@pytest.mark.parametrize("echt", [False], indirect=True)
def test_ein_trockenlauf_kommt_als_dry_run_beim_programm_an(brain, echt, werkstatt):  # noqa: F811
    werkstatt.programm(ausgabe=FERTIG)
    werkstatt.starten()
    stand = ende(brain, auftrag(brain))
    assert (stand["zustand"], stand["trocken"]) == ("fertig", True)
    assert stand["bericht"].startswith(f"Trockenlauf, nichts ausgeführt: {AUFTRAG}. Hallo Welt steht da. (")
    [befehl] = werkstatt.zeilen("starts.jsonl")
    assert wert(befehl, "--mode") == "dry-run" and wert(werkstatt.protokoll()["argumente"], "--mode") == "dry-run"

    werkstatt.fenster()                                    # Ist die App zu, bleibt sie im Trockenlauf zu.
    stand = ende(brain, auftrag(brain))
    assert (stand["grund"], stand["trocken"]) == ("ziel_app_nicht_offen", True)
    assert werkstatt.zeilen("apps.jsonl") == [] and len(werkstatt.zeilen("starts.jsonl")) == 1


@mit_klicks_und_trocken
def test_ein_auftrag_ohne_ziel_app_sagt_ob_trocken_ist_und_faehrt_nichts(brain, echt, werkstatt, request):  # noqa: F811
    """Darauf beruht die Prüfung vor dem ersten Versuch in ``spaces/desktop/starter/README.md``."""
    werkstatt.programm(ausgabe=FERTIG)
    werkstatt.starten()
    stand = ende(brain, auftrag(brain, "Sage nur, ob echte Klicks an sind"))
    trocken = request.node.callspec.params["echt"] is False
    assert (stand["zustand"], stand["grund"], stand["trocken"]) == ("fehlgeschlagen", "keine_ziel_app", trocken)
    assert werkstatt.zeilen("starts.jsonl") == werkstatt.zeilen("apps.jsonl") == []


def test_ein_stopp_mitten_im_lauf_raeumt_alles_ab(brain, echt, werkstatt):  # noqa: F811
    werkstatt.programm(kind_port=werkstatt.gehirn_port, dauer_s=60)
    werkstatt.starten()
    kennung = auftrag(brain)
    pids = werkstatt.protokoll()
    assert not port_frei(werkstatt.gehirn_port)
    antwort = brain.post("/api/desktop/stopp").json()
    assert antwort["ok"] is True
    # Schon die Antwort heißt, dass nichts mehr läuft. Darum hier ohne Warten.
    assert not psutil.pid_exists(pids["pid"]) and not psutil.pid_exists(pids["kind_pid"])
    assert port_frei(werkstatt.gehirn_port)
    stand = ende(brain, kennung)
    assert (stand["zustand"], stand["grund"]) in (("abgebrochen", "gestoppt"), ("abgebrochen", "von_aussen_beendet"))
    assert stand["bericht"] == f"Angehalten: {AUFTRAG}. Bis dahin: 0 Schritte (zweiter Ausführer)."
    assert [b["zustand"] for b in buecher(echt)] == ["abgebrochen"] and not haengt()

    werkstatt.programm(ausgabe=FERTIG)
    assert ende(brain, auftrag(brain))["zustand"] == "fertig"


def test_auch_ein_neues_gehirn_haelt_den_lauf_an(brain, echt, werkstatt, monkeypatch):  # noqa: F811
    """Nach einem Neustart kennt es die Fahrt nicht mehr, das Programm klickt aber noch."""
    werkstatt.programm(kind_port=werkstatt.gehirn_port, dauer_s=60)
    werkstatt.starten()
    kennung = auftrag(brain)
    pids = werkstatt.protokoll()
    with monkeypatch.context() as vergessen:
        vergessen.setattr(desktop_ausfuehrer, "_FAHRT", None)
        neu = desktop_leitstelle.Leitstelle(starten=None, anhalten=None, laufende=lambda: None,
                                            rest_anhalten=desktop_ausfuehrer.rest_anhalten, mit_faden=False)
        antwort = neu.stopp()
        assert not psutil.pid_exists(pids["pid"]) and not psutil.pid_exists(pids["kind_pid"])
    assert (antwort["ok"], antwort["text"]) == (True, "Angehalten, es folgt kein weiterer Schritt.")
    assert ende(brain, kennung)["zustand"] == "abgebrochen"
    warte_bis(lambda: not haengt())


def test_nimmt_ein_fremder_den_port_waehrend_des_laufs_bleibt_der_desktop_nicht_gesperrt(  # noqa: F811
        brain, echt, werkstatt):
    werkstatt.programm(ausgabe=FERTIG, dauer_s=1)
    werkstatt.starten()
    kennung = auftrag(brain)
    werkstatt.protokoll()
    with socket.create_server(("127.0.0.1", werkstatt.gehirn_port)):       # erst jetzt: Es läuft schon
        assert ende(brain, kennung)["zustand"] == "fertig"
        assert ende(brain, auftrag(brain))["grund"] == "zweiter_port_belegt"
        assert not haengt() and brain.post("/api/desktop/stopp").json()["ok"] is True
    assert ende(brain, auftrag(brain))["zustand"] == "fertig"
    assert len(werkstatt.zeilen("starts.jsonl")) == 2


def test_eine_abgelehnte_bestaetigung_steht_im_bericht(brain, echt, werkstatt):  # noqa: F811
    werkstatt.programm(ausgabe="a1 ok=true\nlog: confirm false\nsay: Alles gesendet.\n")
    werkstatt.starten()
    stand = ende(brain, auftrag(brain))
    assert (stand["zustand"], stand["grund"]) == ("fehlgeschlagen", "braucht_bestaetigung")
    assert stand["bericht"].startswith(f"Nicht geschafft: {AUFTRAG}. {grund_satz('braucht_bestaetigung')} (")
    assert "Alles gesendet" not in stand["bericht"]


@pytest.mark.parametrize("wie_im_container", [False, True], ids=["am_pc", "wie_im_container"])
def test_stirbt_der_starter_mitten_im_lauf_geht_es_nach_dem_neustart_weiter(  # noqa: F811
        brain, echt, werkstatt, adressen, monkeypatch, wie_im_container):
    if wie_im_container:                                   # IPv4 führt zum Starter, zu IPv6 führt kein Weg.
        adressen(("127.0.0.1", werkstatt.port), UNERREICHBAR)
        monkeypatch.setenv(ADRESSE, f"http://{ZIEL[0]}:{werkstatt.port}")
    werkstatt.programm(kind_port=werkstatt.gehirn_port, dauer_s=60)
    starter = werkstatt.starten()
    kennung = auftrag(brain)
    pids = werkstatt.protokoll()
    assert starter.poll() is None and not port_frei(werkstatt.gehirn_port)
    starter.kill()                                         # hart: Er räumt nichts mehr auf
    assert weg(pids["pid"]) and weg(pids["kind_pid"]) and port_frei(werkstatt.gehirn_port)

    stand = ende(brain, kennung)
    assert (stand["zustand"], stand["grund"]) == ("fehlgeschlagen", "zweiter_abgebrochen")
    assert grund_satz("zweiter_abgebrochen") in stand["bericht"]
    warte_bis(lambda: not haengt())
    assert ende(brain, auftrag(brain))["grund"] == "zweiter_nicht_erreichbar"

    werkstatt.programm(ausgabe=FERTIG)
    werkstatt.starten()
    assert ende(brain, auftrag(brain))["zustand"] == "fertig"
    assert len(werkstatt.zeilen("starts.jsonl")) == 2 and len(buecher(echt)) == 3


def test_ein_falscher_schluessel_faehrt_nichts_und_steht_im_bericht(brain, echt, werkstatt):  # noqa: F811
    werkstatt.programm(ausgabe=FERTIG)
    werkstatt.starten("ein-anderer-erfundener-schluessel-0123456789")
    stand = ende(brain, auftrag(brain))
    assert (stand["zustand"], stand["grund"]) == ("fehlgeschlagen", "zweiter_schluessel")
    assert grund_satz("zweiter_schluessel") in stand["bericht"]
    assert werkstatt.zeilen("starts.jsonl") == [] and not haengt()


def test_der_starter_dieser_tests_endet_von_selbst(werkstatt):
    """Wird pytest hart beendet, räumt ``abraeumen`` nicht mehr auf."""
    assert werkstatt.starten(SPRACHE, "3").wait(GEDULD_S) == 98

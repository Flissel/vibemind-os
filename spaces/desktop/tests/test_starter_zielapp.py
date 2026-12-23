"""Ziel-App des Starters: Schlüssel, Sperrliste, Start und Warten. Fensterliste, Start und Zeit sind Attrappen."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from spaces.desktop import app_start, blick
from spaces.desktop.starter import zielapp
from spaces.desktop.starter.zielapp import WARTEN_S, ZIELE, programmdatei

WORD = {"hwnd": 11, "titel": "Brief - Word", "programm": "winword"}
GESPERRT = {"hwnd": 12, "titel": "Meine Passwörter - Word", "programm": "winword"}
FREMD = {"hwnd": 13, "titel": "Bei Beispielbank anmelden", "programm": "chrome"}


@pytest.fixture(autouse=True)
def schranke(monkeypatch):
    """Kein Test startet ein Programm oder rührt ein Fenster an. Der Verstoß zählt auch, wenn der Code ihn schluckt."""
    verstoesse = []

    def verboten(name):
        def rufen(*_, **__):
            verstoesse.append(name)
            raise AssertionError(f"Echter Aufruf: {name}")
        return rufen

    monkeypatch.setattr(subprocess, "Popen", verboten("Popen"))
    monkeypatch.setattr(app_start, "starten", verboten("starten"))
    monkeypatch.setattr(app_start, "nach_vorn", verboten("nach_vorn"))
    monkeypatch.setattr(blick, "sichtbare_fenster", verboten("sichtbare_fenster"))
    yield
    assert verstoesse == []


class Halt(threading.Event):
    """Das Warten auf den Halt ist zugleich das Schlafen: Hier stellt es nur die Uhr vor."""

    def __init__(self) -> None:
        super().__init__()
        self.jetzt = 100.0

    def wait(self, timeout=None):
        assert timeout and timeout > 0
        self.jetzt += timeout
        return self.is_set()


class Buehne:
    def __init__(self, monkeypatch) -> None:
        self.halt = Halt()
        self.fenster: list[dict] | None = []
        self.nach_start = lambda vergangen: self.fenster      # was die Liste nach dem Start zeigt
        self.gestartet: list[Path] = []
        self.gestartet_um = 0.0
        self.pfad: Path | None = Path("C:/fest/WINWORD.EXE")
        monkeypatch.setattr(zielapp, "programmdatei", lambda programm: self.pfad)

    def _liste(self):
        return self.nach_start(self.halt.jetzt - self.gestartet_um) if self.gestartet else self.fenster

    def _starten(self, pfad: Path) -> int:
        self.gestartet.append(pfad)
        self.gestartet_um = self.halt.jetzt
        return 4242

    def vorbereiten(self, schluessel="textverarbeitung", *, trocken=False, starten=None):
        return zielapp.vorbereiten(schluessel, trocken=trocken, halt=self.halt, liste=self._liste,
                                   starten=starten or self._starten, uhr=lambda: self.halt.jetzt)


@pytest.fixture
def buehne(monkeypatch):
    return Buehne(monkeypatch)


# --- Schlüssel und Fenster ------------------------------------------------------------------------------------------


def test_die_tabelle():
    assert ZIELE == {"textverarbeitung": "winword", "tabellenkalkulation": "excel", "editor": "notepad"}


@pytest.mark.parametrize("schluessel", ["", "winword", "chrome", "Editor", "C:/Windows/notepad.exe"])
def test_unbekannter_schluessel(buehne, schluessel):
    """Auch ein Programmname ist kein Schlüssel."""
    buehne.fenster = [WORD]
    assert buehne.vorbereiten(schluessel) == "keine_ziel_app"
    assert buehne.gestartet == []


@pytest.mark.parametrize("trocken", [True, False])
@pytest.mark.parametrize("schluessel, programm", ZIELE.items())
def test_ein_offenes_fenster_genuegt(buehne, schluessel, programm, trocken):
    buehne.fenster = [FREMD, {"hwnd": 5, "titel": "Neu", "programm": programm}]
    assert buehne.vorbereiten(schluessel, trocken=trocken) is None
    assert buehne.gestartet == []


def test_ein_offenes_fenster_genuegt_auch_ohne_bekannte_programmdatei(buehne):
    buehne.fenster, buehne.pfad = [WORD], None
    assert buehne.vorbereiten() is None


@pytest.mark.parametrize("trocken", [True, False])
def test_fensterliste_unlesbar(buehne, trocken):
    buehne.fenster = None
    assert buehne.vorbereiten(trocken=trocken) == "ziel_app_startet_nicht"
    assert buehne.gestartet == []


@pytest.mark.parametrize("trocken", [True, False])
@pytest.mark.parametrize("fenster", [[GESPERRT], [WORD, GESPERRT], [GESPERRT, WORD], [WORD, WORD | {"hwnd": 14}, GESPERRT]])
def test_ein_gesperrtes_fenster_des_programms_sperrt_die_app(buehne, fenster, trocken):
    buehne.fenster = fenster
    assert buehne.vorbereiten(trocken=trocken) == "fenster_gesperrt"
    assert buehne.gestartet == []


def test_ein_gesperrtes_fenster_eines_anderen_programms_zaehlt_nicht(buehne):
    buehne.fenster = [FREMD, WORD]
    assert buehne.vorbereiten() is None


def test_die_echte_liste_ist_die_vorgabe(monkeypatch):
    """``blick.sichtbare_fenster`` nennt auch minimierte Fenster. Gefragt wird sie bei jedem Aufruf neu."""
    monkeypatch.setattr(blick, "sichtbare_fenster", lambda: [WORD, GESPERRT])
    assert zielapp.vorbereiten("textverarbeitung", trocken=True, halt=threading.Event()) == "fenster_gesperrt"


# --- Start ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("trocken", [True, None, 0, "false"])
def test_im_trockenlauf_startet_nichts(buehne, trocken):
    buehne.fenster = [FREMD]
    assert buehne.vorbereiten(trocken=trocken) == "ziel_app_nicht_offen"
    assert buehne.gestartet == []


def test_start_und_warten_auf_das_fenster(buehne):
    buehne.nach_start = lambda vergangen: [WORD] if vergangen >= 3 else []
    assert buehne.vorbereiten() is None
    assert buehne.gestartet == [buehne.pfad]
    assert 3 <= buehne.halt.jetzt - buehne.gestartet_um < 4


def test_kein_fenster_binnen_der_frist(buehne):
    assert buehne.vorbereiten() == "ziel_app_startet_nicht"
    assert len(buehne.gestartet) == 1
    assert WARTEN_S == 20.0 and WARTEN_S <= buehne.halt.jetzt - buehne.gestartet_um < WARTEN_S + 1


@pytest.mark.parametrize("danach, grund", [([GESPERRT], "fenster_gesperrt"), ([WORD, GESPERRT], "fenster_gesperrt"),
                                           (None, "ziel_app_startet_nicht")])
def test_nach_dem_start_wird_erneut_geprueft(buehne, danach, grund):
    """Die App kann beim Start die letzte Sitzung wiederherstellen."""
    buehne.nach_start = lambda vergangen: danach
    assert buehne.vorbereiten() == grund


def test_programmdatei_fehlt(buehne):
    buehne.pfad = None
    assert buehne.vorbereiten() == "ziel_app_startet_nicht"
    assert buehne.gestartet == []


def test_der_start_scheitert(buehne):
    def scheitern(pfad):
        raise PermissionError("nachgestellt")

    assert buehne.vorbereiten(starten=scheitern) == "ziel_app_startet_nicht"


def test_angehalten_vor_dem_start(buehne):
    buehne.halt.set()
    assert buehne.vorbereiten() == "gestoppt"
    assert buehne.gestartet == []


def test_angehalten_waehrend_des_wartens(buehne):
    def liste(vergangen):
        if vergangen >= 2:
            buehne.halt.set()
        return []

    buehne.nach_start = liste
    assert buehne.vorbereiten() == "gestoppt"
    assert buehne.halt.jetzt - buehne.gestartet_um < 3


# --- Programmdatei --------------------------------------------------------------------------------------------------


@pytest.fixture
def rechner(monkeypatch, tmp_path):
    """Ein Rechner ohne Office: leere Registry, leerer Programmordner."""
    eintraege: dict[str, Path] = {}
    monkeypatch.setattr(app_start, "_app_pfad_aus_registry", eintraege.get)
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Programme"))
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    return eintraege, tmp_path


def _anlegen(pfad: Path) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(b"")
    return pfad


@pytest.mark.parametrize("programm", ["winword", "excel"])
def test_office_aus_der_registry_sonst_vom_festen_ort(rechner, programm):
    eintraege, ordner = rechner
    assert programmdatei(programm) is None
    fest = _anlegen(ordner / "Programme" / "Microsoft Office" / "root" / "Office16" / f"{programm}.exe")
    assert programmdatei(programm) == fest
    eintraege[f"{programm}.exe"] = _anlegen(ordner / "anderswo" / f"{programm.upper()}.EXE")
    assert programmdatei(programm) == eintraege[f"{programm}.exe"]


def test_nur_eine_datei_mit_dem_erwarteten_namen(rechner):
    eintraege, ordner = rechner
    for pfad in (_anlegen(ordner / "anderes.exe"), ordner / "fehlt" / "winword.exe"):
        eintraege["winword.exe"] = pfad
        assert programmdatei("winword") is None
    eintraege["winword.exe"] = ordner / "ordner" / "winword.exe"
    eintraege["winword.exe"].mkdir(parents=True)
    assert programmdatei("winword") is None


def test_ohne_programmordner_in_der_umgebung(rechner, monkeypatch):
    monkeypatch.delenv("ProgramFiles")
    assert programmdatei("excel") is None


def test_der_editor_kommt_von_seinem_festen_ort(rechner):
    eintraege, ordner = rechner
    eintraege["notepad.exe"] = _anlegen(ordner / "anderswo" / "notepad.exe")
    assert programmdatei("notepad") is None
    fest = _anlegen(ordner / "Windows" / "System32" / "notepad.exe")
    assert programmdatei("notepad") == fest


# --- app_start als Teil des Pakets ----------------------------------------------------------------------------------


def test_app_start_teilt_sich_blick_mit_dem_paket():
    """Flach geladen, wie im Werkzeug-Dienst, prüft es ``test_app.py``."""
    assert app_start.blick is blick


def test_die_auswahl_des_vorhandenen_werkzeugs_bleibt():
    assert set(app_start.PROGRAMME) == {"editor", "chrome", "explorer"}

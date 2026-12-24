"""Chrome als Programm für die Browser-Brücke (spaces/rowboat/pc_browser/pcb_chrome.py).

Kein Test startet ein Programm, schließt etwas oder ruft echte Fensterfunktionen: ``Popen``, die Fensterfunktionen
und der Prozess sind Attrappen. Nur ``laeuft`` liest in einem Test einmal die echte Prozessliste (nur lesend).
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

import pcb_chrome  # noqa: E402
from pcb_chrome import Chrome, ChromeEinstellung, einstellung_lesen, programm_finden  # noqa: E402

VORGABE = ChromeEinstellung()


# --- Einstellung --------------------------------------------------------------------------------------------------

def _datei(tmp_path: Path, inhalt: object) -> Path:
    datei = tmp_path / "einstellungen.json"
    datei.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")
    return datei


def test_vorgaben():
    assert (VORGABE.starten, VORGABE.schliessen, VORGABE.ruhe_s, VORGABE.programm, VORGABE.profil) == (
        True, True, 300.0, None, None)


def test_einstellung_datei_fehlt(tmp_path):
    assert einstellung_lesen(tmp_path / "gibt-es-nicht.json") == VORGABE


@pytest.mark.parametrize("inhalt", ["kaputt", "[1, 2]", '"text"', "null", ""])
def test_einstellung_kein_json_objekt(tmp_path, inhalt):
    assert einstellung_lesen(_datei(tmp_path, inhalt)) == VORGABE


def test_einstellung_alle_werte_und_fremde_schluessel_bleiben_unbeachtet(tmp_path):
    programm = str(tmp_path / "Chrome" / "chrome.exe")
    datei = _datei(tmp_path, {"handeln": True, "node": "x", "chrome_starten": False, "chrome_schliessen": False,
                              "chrome_ruhe_minuten": 10, "chrome_programm": programm, "chrome_profil": "Profile 1"})
    assert einstellung_lesen(datei) == ChromeEinstellung(starten=False, schliessen=False, ruhe_s=600.0,
                                                         programm=programm, profil="Profile 1")


@pytest.mark.parametrize("schluessel, wert", [
    ("chrome_starten", "false"), ("chrome_starten", 0), ("chrome_starten", None),
    ("chrome_schliessen", "nein"), ("chrome_schliessen", 1),
    ("chrome_ruhe_minuten", "5"), ("chrome_ruhe_minuten", True), ("chrome_ruhe_minuten", None),
    ("chrome_programm", 5), ("chrome_programm", ""), ("chrome_programm", "chrome.exe"),   # kein voller Pfad
    ("chrome_profil", 3), ("chrome_profil", ["Default"]),
])
def test_einstellung_falsche_art_gibt_die_vorgabe_fuer_diesen_wert(tmp_path, schluessel, wert):
    assert einstellung_lesen(_datei(tmp_path, {schluessel: wert})) == VORGABE


@pytest.mark.parametrize("minuten, ruhe_s", [
    (1, 60.0), (120, 7200.0), (5, 300.0), (2.5, 150.0),
    (0, 300.0), (0.5, 300.0), (121, 300.0), (-5, 300.0), (1e9, 300.0),
])
def test_einstellung_grenzen_der_minuten(tmp_path, minuten, ruhe_s):
    assert einstellung_lesen(_datei(tmp_path, {"chrome_ruhe_minuten": minuten})).ruhe_s == ruhe_s


def test_einstellung_minuten_nan_ist_die_vorgabe(tmp_path):
    assert einstellung_lesen(_datei(tmp_path, '{"chrome_ruhe_minuten": NaN}')).ruhe_s == 300.0


@pytest.mark.parametrize("profil, gut", [
    ("Default", True), ("Profile 1", True), ("a_b-c", True), ("x" * 40, True),
    ("", False), ("x" * 41, False), ("../Default", False), ("Profil\\1", False), ("Pröfil", False),
    ("Default\n", False), ("--remote-debugging-port=1", False), ("a=b", False),
])
def test_einstellung_profilname(tmp_path, profil, gut):
    assert einstellung_lesen(_datei(tmp_path, {"chrome_profil": profil})).profil == (profil if gut else None)


def test_einstellung_wird_jedes_mal_neu_gelesen_und_nie_geschrieben(tmp_path):
    datei = _datei(tmp_path, {"chrome_starten": True})
    assert einstellung_lesen(datei).starten is True
    datei.write_text('{"chrome_starten": false}', encoding="utf-8")
    assert einstellung_lesen(datei).starten is False
    assert datei.read_text(encoding="utf-8") == '{"chrome_starten": false}'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["einstellungen.json"]


# --- Programm finden ------------------------------------------------------------------------------------------------

def _orte(tmp_path: Path) -> dict[str, str]:
    return {name: str(tmp_path / name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")}


def _chrome_unter(basis: str) -> str:
    return str(Path(basis, "Google", "Chrome", "Application", "chrome.exe"))


def test_programm_aus_der_einstellung_gewinnt(tmp_path):
    eigen = str(tmp_path / "Eigen" / "CHROME.EXE")
    orte = _orte(tmp_path)
    da = {eigen, _chrome_unter(orte["PROGRAMFILES"])}
    assert programm_finden(ChromeEinstellung(programm=eigen), umgebung=orte, gibt_es=da.__contains__) == eigen


@pytest.mark.parametrize("name", ["msedge.exe", "chrome.exe.bak", "notchrome.exe", "chrome"])
def test_programm_aus_der_einstellung_nur_chrome_exe(tmp_path, name):
    fremd = str(tmp_path / "Eigen" / name)
    orte = _orte(tmp_path)
    standard = _chrome_unter(orte["PROGRAMFILES"])
    assert programm_finden(ChromeEinstellung(programm=fremd), umgebung=orte,
                           gibt_es={fremd, standard}.__contains__) == standard


def test_programm_aus_der_einstellung_muss_es_geben(tmp_path):
    orte = _orte(tmp_path)
    standard = _chrome_unter(orte["LOCALAPPDATA"])
    assert programm_finden(ChromeEinstellung(programm=str(tmp_path / "fehlt" / "chrome.exe")), umgebung=orte,
                           gibt_es={standard}.__contains__) == standard


@pytest.mark.parametrize("vorhanden, erwartet", [
    (("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"), "PROGRAMFILES"),
    (("PROGRAMFILES(X86)", "LOCALAPPDATA"), "PROGRAMFILES(X86)"),
    (("LOCALAPPDATA",), "LOCALAPPDATA"),
])
def test_programm_suche_ueber_die_umgebungsvariablen(tmp_path, vorhanden, erwartet):
    orte = _orte(tmp_path)
    da = {_chrome_unter(orte[name]) for name in vorhanden}
    assert programm_finden(VORGABE, umgebung=orte, gibt_es=da.__contains__) == _chrome_unter(orte[erwartet])


def test_programm_nichts_gefunden(tmp_path):
    assert programm_finden(VORGABE, umgebung=_orte(tmp_path), gibt_es=lambda p: False) is None
    assert programm_finden(VORGABE, umgebung={}, gibt_es=lambda p: True) is None
    assert programm_finden(VORGABE, umgebung={"PROGRAMFILES": ""}, gibt_es=lambda p: True) is None


def test_kein_fester_laufwerksbuchstabe_im_code():
    import re

    quelle = Path(pcb_chrome.__file__).read_text(encoding="utf-8")
    assert re.search(r"\b[A-Za-z]:[\\/]", quelle) is None


# --- Starten --------------------------------------------------------------------------------------------------------

class FalschesPopen:
    """Merkt sich jeden Aufruf; wirft der Reihe nach die Ausnahmen aus ``fehler``, danach ein Prozess-Objekt."""

    def __init__(self, *fehler: BaseException) -> None:
        self.fehler = list(fehler)
        self.aufrufe: list[tuple[list[str], dict]] = []

    def __call__(self, argumente, **kw):
        self.aufrufe.append((list(argumente), kw))
        if self.fehler:
            raise self.fehler.pop(0)
        return "prozess"


MIT_AUSBRECHEN = 0x00000008 | 0x00000200 | 0x01000000
OHNE_AUSBRECHEN = 0x00000008 | 0x00000200


def test_starten_genau_das_programm_ohne_schalter():
    p = FalschesPopen()
    assert pcb_chrome.starten("prog/chrome.exe", None, popen=p) == "prozess"
    [(argumente, kw)] = p.aufrufe
    assert argumente == ["prog/chrome.exe"]
    assert kw == {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                  "close_fds": True, "creationflags": MIT_AUSBRECHEN}


def test_starten_mit_profil_nur_dieser_eine_schalter():
    p = FalschesPopen()
    pcb_chrome.starten("prog/chrome.exe", "Profile 1", popen=p)
    assert p.aufrufe[0][0] == ["prog/chrome.exe", "--profile-directory=Profile 1"]


def test_starten_zweiter_versuch_ohne_ausbrechen_nach_oserror():
    p = FalschesPopen(PermissionError("Zugriff verweigert"))
    assert pcb_chrome.starten("prog/chrome.exe", None, popen=p) == "prozess"
    assert [kw["creationflags"] for _, kw in p.aufrufe] == [MIT_AUSBRECHEN, OHNE_AUSBRECHEN]
    assert p.aufrufe[0][0] == p.aufrufe[1][0]


def test_starten_scheitert_zweimal():
    p = FalschesPopen(OSError("a"), OSError("b"))
    with pytest.raises(OSError):
        pcb_chrome.starten("prog/chrome.exe", None, popen=p)
    assert len(p.aufrufe) == 2


def test_starten_nie_mit_shell_und_nie_mit_debug_port_oder_anderem_datenordner():
    p = FalschesPopen(OSError("a"))
    pcb_chrome.starten("prog/chrome.exe", "Default", popen=p)
    for argumente, kw in p.aufrufe:
        assert kw.get("shell", False) is False
        assert not any("remote-debugging" in a or "user-data-dir" in a for a in argumente)


def test_starten_unerlaubter_profilname_startet_nichts():
    p = FalschesPopen()
    with pytest.raises(ValueError):
        pcb_chrome.starten("prog/chrome.exe", "--remote-debugging-port=9222", popen=p)
    assert p.aufrufe == []


@pytest.mark.skipif(sys.platform != "win32", reason="Konstanten von subprocess gibt es nur unter Windows")
def test_schalter_sind_die_des_betriebssystems():
    assert MIT_AUSBRECHEN == (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                              | subprocess.CREATE_BREAKAWAY_FROM_JOB)


# --- Läuft Chrome? --------------------------------------------------------------------------------------------------

def test_laeuft_ausserhalb_von_windows_unbekannt(monkeypatch):
    monkeypatch.setattr(pcb_chrome, "_WINDOWS", False)
    assert pcb_chrome.laeuft() is None


@pytest.mark.skipif(sys.platform != "win32", reason="liest die Prozessliste unter Windows")
def test_laeuft_liest_die_prozessliste():
    # Nur lesend: die Liste der Prozesse; nichts wird gestartet, geschlossen oder angesprochen.
    assert pcb_chrome.laeuft() in (True, False)


# --- Fenster schließen (mit falschen Fensterfunktionen) ------------------------------------------------------------

class FalschesUser32:
    """Steht für die Fensterfunktionen: ``fenster`` sind (Kennung, PID, sichtbar, Besitzer)."""

    def __init__(self, fenster: list[tuple[int, int, bool, int]], *, post_ok: bool = True) -> None:
        self.fenster = {f[0]: f for f in fenster}
        self.post_ok = post_ok
        self.gepostet: list[tuple[int, int, int, int]] = []

    def EnumWindows(self, rueckruf, lparam):  # noqa: N802 - Name der echten Funktion
        for kennung in self.fenster:
            if not rueckruf(kennung, lparam):
                break
        return 1

    def GetWindowThreadProcessId(self, kennung, zeiger):  # noqa: N802
        zeiger.contents.value = self.fenster[kennung][1]
        return 1

    def IsWindowVisible(self, kennung):  # noqa: N802
        return 1 if self.fenster[kennung][2] else 0

    def GetWindow(self, kennung, art):  # noqa: N802
        assert art == 4                                                   # GW_OWNER
        return self.fenster[kennung][3] or None

    def PostMessageW(self, kennung, nachricht, wparam, lparam):  # noqa: N802
        self.gepostet.append((kennung, nachricht, wparam, lparam))
        return 1 if self.post_ok else 0


def test_fenster_schliessen_nur_das_sichtbare_hauptfenster_des_prozesses():
    u = FalschesUser32([(11, 4242, True, 0), (12, 4242, False, 0), (13, 4242, True, 11), (14, 777, True, 0)])
    assert pcb_chrome.fenster_schliessen(4242, user32=u) == 1
    assert u.gepostet == [(11, 0x0010, 0, 0)]                           # WM_CLOSE, nichts sonst


def test_fenster_schliessen_mehrere_fenster_schliesst_keines():
    """Ein zweites Fenster hat der Betreiber geöffnet (anderes Profil, Inkognito): die Tab-Liste zeigt es nicht."""
    u = FalschesUser32([(11, 4242, True, 0), (12, 4242, False, 0), (15, 4242, True, 0)])
    assert pcb_chrome.fenster_schliessen(4242, user32=u) == pcb_chrome.MEHRERE_FENSTER == -1
    assert u.gepostet == []


def test_fenster_schliessen_zaehlt_nur_angekommene_nachrichten():
    u = FalschesUser32([(11, 4242, True, 0)], post_ok=False)
    assert pcb_chrome.fenster_schliessen(4242, user32=u) == 0


def test_fenster_schliessen_ohne_fenster():
    assert pcb_chrome.fenster_schliessen(4242, user32=FalschesUser32([(14, 777, True, 0)])) == 0


def test_fenster_schliessen_ausserhalb_von_windows_nichts(monkeypatch):
    monkeypatch.setattr(pcb_chrome, "_WINDOWS", False)
    assert pcb_chrome.fenster_schliessen(4242) == 0


def test_nie_den_prozess_beenden():
    quelle = Path(pcb_chrome.__file__).read_text(encoding="utf-8")
    for wort in ("TerminateProcess", "taskkill", ".kill(", ".terminate(", "shell=True"):
        assert wort not in quelle, wort


# --- Chrome: Zustand „von der Brücke gestartet“ ---------------------------------------------------------------------

class Prozess:
    pid = 4242

    def __init__(self) -> None:
        self.code: int | None = None

    def poll(self) -> int | None:
        return self.code


class Uhr:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


class Aufbau:
    """Ein echtes ``Chrome`` auf Attrappen; die Felder stellt der Test."""

    def __init__(self, *, starten: bool = True, schliessen: bool = True, laeuft: bool | None = False,
                 programm: str | None = "prog/chrome.exe", profil: str | None = None, fenster: int = 1,
                 start_fehler: BaseException | None = None) -> None:
        self.einst = ChromeEinstellung(starten=starten, schliessen=schliessen, profil=profil)
        self.laeuft = laeuft
        self.programm = programm
        self.fenster = fenster
        self.start_fehler = start_fehler
        self.gestartet: list[tuple[str, str | None]] = []
        self.geschlossen: list[int] = []
        self.prozess = Prozess()
        self.uhr = Uhr(100.0)
        self.log = logging.getLogger("test_pc_browser_chrome")
        self.chrome = Chrome(lambda: self.einst, laeuft=lambda: self.laeuft, starten=self._starten,
                             fenster_schliessen=self._schliessen, programm_finden=lambda e: self.programm,
                             log=self.log, uhr=self.uhr)

    def _starten(self, programm: str, profil: str | None) -> Prozess:
        self.gestartet.append((programm, profil))
        if self.start_fehler is not None:
            raise self.start_fehler
        return self.prozess

    def _schliessen(self, pid: int) -> int:
        self.geschlossen.append(pid)
        return self.fenster


@pytest.mark.parametrize("starten, programm, laeuft, startbar", [
    (True, "prog/chrome.exe", False, True),
    (True, "prog/chrome.exe", True, False),
    (True, "prog/chrome.exe", None, False),
    (True, None, False, False),
    (False, "prog/chrome.exe", False, False),
    (False, None, None, False),
])
def test_startbar_in_allen_kombinationen(starten, programm, laeuft, startbar):
    a = Aufbau(starten=starten, programm=programm, laeuft=laeuft)
    assert a.chrome.startbar() is startbar
    assert a.chrome.starten() is startbar
    assert a.gestartet == ([("prog/chrome.exe", None)] if startbar else [])


def test_starten_merkt_sich_den_prozess(caplog):
    a = Aufbau(profil="Profile 1")
    assert a.chrome.selbst_gestartet() is False and a.chrome.seit_start_s() is None
    with caplog.at_level(logging.INFO, logger="test_pc_browser_chrome"):
        assert a.chrome.starten() is True
    assert a.gestartet == [("prog/chrome.exe", "Profile 1")]
    assert a.chrome.selbst_gestartet() is True
    a.uhr.t = 104.5
    assert a.chrome.seit_start_s() == 4.5
    assert [r.getMessage() for r in caplog.records] == ["Chrome von der Brücke gestartet"]
    assert "prog" not in caplog.text and "Profile" not in caplog.text


def test_starten_scheitert_nur_der_fehlertyp_ins_log(caplog):
    a = Aufbau(start_fehler=PermissionError("geheimer Pfad prog/chrome.exe"))
    with caplog.at_level(logging.INFO, logger="test_pc_browser_chrome"):
        assert a.chrome.starten() is False
    assert a.chrome.selbst_gestartet() is False and a.chrome.seit_start_s() is None
    assert "PermissionError" in caplog.text and "geheim" not in caplog.text and "prog" not in caplog.text


def test_selbst_gestartet_wird_falsch_wenn_der_prozess_endet():
    a = Aufbau()
    a.chrome.starten()
    a.prozess.code = 0
    assert a.chrome.selbst_gestartet() is False
    a.prozess.code = None                                                # vergessen bleibt vergessen
    assert a.chrome.selbst_gestartet() is False and a.chrome.seit_start_s() is None


def test_schliessen_nur_den_eigenen_prozess():
    a = Aufbau()
    assert a.chrome.schliessen() == 0 and a.geschlossen == []            # nie gestartet: nichts
    a.chrome.starten()
    assert a.chrome.schliessen() == 1 and a.geschlossen == [4242]
    assert a.chrome.selbst_gestartet() is False                          # danach vergessen
    assert a.chrome.schliessen() == 0 and a.geschlossen == [4242]


def test_schliessen_abgestellt_tut_nichts_und_vergisst_nichts():
    a = Aufbau(schliessen=False)
    a.chrome.starten()
    assert a.chrome.schliessen() == 0 and a.geschlossen == []
    assert a.chrome.selbst_gestartet() is True


def test_schliessen_ohne_fenster_vergisst_trotzdem():
    a = Aufbau(fenster=0)
    a.chrome.starten()
    assert a.chrome.schliessen() == 0 and a.geschlossen == [4242]
    assert a.chrome.selbst_gestartet() is False


def test_schliessen_nachdem_der_prozess_endete_ruft_nichts():
    a = Aufbau()
    a.chrome.starten()
    a.prozess.code = 0
    assert a.chrome.schliessen() == 0 and a.geschlossen == []


def test_aufgeben():
    a = Aufbau()
    a.chrome.starten()
    a.chrome.aufgeben()
    assert a.chrome.selbst_gestartet() is False and a.chrome.seit_start_s() is None
    assert a.chrome.schliessen() == 0 and a.geschlossen == []


def test_einstellung_wird_bei_jedem_blick_neu_geholt():
    a = Aufbau()
    assert a.chrome.einstellung() is a.einst
    a.einst = ChromeEinstellung(starten=False)
    assert a.chrome.einstellung().starten is False and a.chrome.startbar() is False


def test_schliessen_mit_mehreren_fenstern_gibt_auf_und_meldet_es():
    a = Aufbau(fenster=pcb_chrome.MEHRERE_FENSTER)
    a.chrome.starten()
    assert a.chrome.schliessen() == pcb_chrome.MEHRERE_FENSTER and a.geschlossen == [4242]
    assert a.chrome.selbst_gestartet() is False                          # gehört jetzt dem Betreiber


class _Popen:
    def __init__(self, fehler_beim_ersten: bool) -> None:
        self.fehler = fehler_beim_ersten
        self.rufe: list[int] = []

    def __call__(self, argumente, **kw):
        self.rufe.append(kw["creationflags"])
        if self.fehler and len(self.rufe) == 1:
            raise PermissionError(5, "verweigert")
        return object()


class _Merker(logging.Handler):
    """Hängt direkt am Logger der Brücke: ein anderer Test kann dessen Weiterreichen abgeschaltet haben."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.zeilen: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.zeilen.append(record.getMessage())


@pytest.fixture
def warnungen():
    logger = logging.getLogger("pc_browser")
    merker, stufe = _Merker(), logger.level
    logger.addHandler(merker)
    logger.setLevel(logging.WARNING)
    try:
        yield merker.zeilen
    finally:
        logger.removeHandler(merker)
        logger.setLevel(stufe)


def test_starten_ohne_ausbrechen_steht_im_log(warnungen):
    """Erlaubt die Aufgabenplanung das Ausbrechen nicht, endet Chrome mit dem Stoppen der Brücke: das muss man sehen."""
    popen = _Popen(True)
    pcb_chrome.starten("prog/chrome.exe", None, popen=popen)
    assert len(popen.rufe) == 2 and popen.rufe[0] & 0x01000000 and not popen.rufe[1] & 0x01000000
    assert len(warnungen) == 1 and "innerhalb des Auftrags" in warnungen[0]


def test_starten_mit_ausbrechen_schreibt_keine_warnung(warnungen):
    popen = _Popen(False)
    pcb_chrome.starten("prog/chrome.exe", None, popen=popen)
    assert len(popen.rufe) == 1 and warnungen == []

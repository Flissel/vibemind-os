"""Das fremde Programm fahren: Aufruf, Umgebung, Lesen und Beenden samt Kindprozessen, gegen ein Stellvertreter-Programm."""

from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import psutil
import pytest

from spaces.desktop.starter import prozess
from spaces.desktop.starter.einstellungen import Einstellungen
from spaces.desktop.starter.prozess import PORT_FRIST_S, Programm, aufruf, port_frei, umgebung

nur_windows = pytest.mark.skipif(sys.platform != "win32", reason="Das fremde Programm und der Job gibt es nur unter Windows")

WURZEL = Path(__file__).resolve().parents[3]
STELLVERTRETER = Path(__file__).with_name("stellvertreter_freefall.py")
# Nicht die python.exe einer venv: Die startet das eigentliche Python erst als Kindprozess.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
E = Einstellungen(port=8183, gehirn_port=8184, exe=Path("C:/Programme/F/bin/freefall-windows.exe"),
                  abo_url="http://127.0.0.1:9999/v1", modell="sonnet", runden=10, schluessel="k" * 32)
GEDULD_S = 20.0


# --- Hilfen ---------------------------------------------------------------------------------------------------------


def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _bis(bedingung, was: str, frist_s: float = GEDULD_S):
    ende = time.monotonic() + frist_s
    while not (wert := bedingung()):
        assert time.monotonic() < ende, f"nicht eingetreten: {was}"
        time.sleep(0.02)
    return wert


def _weg(pid: int, frist_s: float = GEDULD_S) -> bool:
    try:
        psutil.Process(pid).wait(frist_s)
    except psutil.NoSuchProcess:
        pass
    except psutil.TimeoutExpired:
        return False
    return True


class Buehne:
    """Startet Stellvertreter und räumt am Ende alles ab, auch was der geprüfte Code übrig ließ."""

    def __init__(self, ordner: Path) -> None:
        self.ordner = ordner
        self._programme: list[Programm] = []
        self._protokolle: list[Path] = []

    def befehl(self, argumente: list[str] | None = None, **angabe) -> list[str]:
        nr = len(self._protokolle)
        self._protokolle.append(self.ordner / f"protokoll{nr}.json")
        datei = self.ordner / f"angabe{nr}.json"
        datei.write_text(json.dumps({"protokoll": str(self._protokolle[-1]), **angabe}), "utf-8")
        if argumente is None:
            argumente = aufruf(E, auftrag="schreibe Hallo", programm="notepad", trocken=True, sekunden=30)[1:]
        return [PYTHON, str(STELLVERTRETER), str(datei), *argumente]

    def starten(self, argumente: list[str] | None = None, *, port: int | None = None, **angabe) -> Programm:
        arbeitsordner = self.ordner / "arbeit"
        arbeitsordner.mkdir(exist_ok=True)
        p = Programm(self.befehl(argumente, **angabe), umgebung(E, sekunden=30, ordner=arbeitsordner), arbeitsordner,
                     gehirn_port=port or angabe.get("kind_port") or _freier_port())
        self._programme.append(p)
        return p

    def gestartet(self) -> bool:
        return self._protokolle[-1].exists()

    def protokoll(self) -> dict:
        _bis(self.gestartet, "Der Stellvertreter hat sein Protokoll geschrieben")
        return json.loads(self._protokolle[-1].read_text("utf-8"))

    def abraeumen(self) -> None:
        for p in self._programme:
            p.beenden()
        for p in self._programme:
            p.aufgeraeumt(5)
        # Direkte Kinder auch ohne Protokoll: Ein angehaltenes schreibt keins. Verwaiste kennt nur das Protokoll.
        pids = [kind.pid for kind in psutil.Process().children(recursive=True)]
        for datei in self._protokolle:
            daten = json.loads(datei.read_text("utf-8")) if datei.exists() else {}
            pids += filter(None, (daten.get("pid"), daten.get("kind_pid")))
        for pid in pids:
            try:                                     # die PID kann inzwischen jemand anderem gehören
                rest = psutil.Process(pid)
                if str(STELLVERTRETER) in rest.cmdline():
                    rest.kill()
            except psutil.Error:
                pass


@pytest.fixture
def buehne(tmp_path):
    b = Buehne(tmp_path)
    try:
        yield b
    finally:
        b.abraeumen()


# --- Aufruf und Umgebung --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("trocken, modus", [(True, "dry-run"), (False, "background")])
def test_aufruf_genau(trocken, modus):
    assert aufruf(E, auftrag="Schreibe Hallo", programm="winword", trocken=trocken, sekunden=385) == [
        str(E.exe), "--brain", "ws://127.0.0.1:8184/v1/session", "--text", "Schreibe Hallo", "--mode", modus,
        "--private", "winword", "--seconds", "385", "--yes"]


@pytest.mark.parametrize("trocken", [None, 0, "", "false"])
def test_nur_ein_echtes_false_ist_kein_trockenlauf(trocken):
    befehl = aufruf(E, auftrag="x", programm="excel", trocken=trocken, sekunden=30)
    assert befehl[befehl.index("--mode") + 1] == "dry-run"


def test_aufruf_ohne_programm_ist_ein_startfehler():
    with pytest.raises(OSError):
        aufruf(Einstellungen(8183, 8184, None, "", "sonnet", 10, ""), auftrag="x", programm="excel", trocken=True, sekunden=30)


def test_umgebung_vollstaendig():
    durchgereicht = {
        "SystemRoot": r"C:\Windows", "SystemDrive": "C:", "windir": r"C:\Windows", "ComSpec": r"C:\Windows\System32\cmd.exe",
        "PATHEXT": ".COM;.EXE", "TEMP": r"C:\T", "TMP": r"C:\T", "USERPROFILE": r"C:\U", "HOMEDRIVE": "C:", "HOMEPATH": r"\U",
        "LOCALAPPDATA": r"C:\U\L", "APPDATA": r"C:\U\R", "ProgramData": r"C:\PD", "ProgramFiles": r"C:\PF",
        "ProgramFiles(x86)": r"C:\PF86", "NUMBER_OF_PROCESSORS": "8", "PROCESSOR_ARCHITECTURE": "AMD64", "OS": "Windows_NT"}
    fremd = {
        "ANTHROPIC_API_KEY": "geheim", "OPENAI_API_KEY": "geheim", "GITHUB_TOKEN": "geheim",
        "VIBEMIND_SPRACHE_SCHLUESSEL": "geheim", "FREEFALL_API_KEY": "geheim", "FREEFALL_DRIVE_ALLOWED": "true",
        "FREEFALL_CONFIRMATIONS": "false", "HTTP_PROXY": "http://192.0.2.1:1", "NO_PROXY": "*", "Path": r"C:\fremd",
        "PYTHONPATH": r"C:\fremd", "USERNAME": "jemand"}
    # Wie ``os.environ`` unter Windows: alle Namen groß.
    quelle = {name.upper(): wert for name, wert in durchgereicht.items()} | fremd
    ergebnis = umgebung(E, sekunden=385, ordner=Path("C:/arbeit"), quelle=quelle)
    assert ergebnis == durchgereicht | {
        "PATH": r"C:\Windows\System32;C:\Windows",
        "NO_PROXY": "127.0.0.1",
        "FREEFALL_PROVIDER": "openai-compatible:sonnet",
        "FREEFALL_OPENAI_COMPATIBLE_BASE_URL": "http://127.0.0.1:9999/v1",
        "FREEFALL_MAX_TURNS": "10",
        "FREEFALL_MAX_SECONDS": "385",
        "FREEFALL_DECIDER": "local",
        "FREEFALL_STT": "off",
        "FREEFALL_CONFIRMATIONS": "true",
        "FREEFALL_RISK_CHECK": "mutating",
        "FREEFALL_DRIVE_ALLOWED": "false",
        "FREEFALL_LOG_SESSIONS": "false",
        "FREEFALL_RUNS_DIR": str(Path("C:/arbeit"))}
    assert not [n for n in ergebnis if any(wort in n.upper() for wort in ("KEY", "TOKEN", "VIBEMIND"))]


def test_umgebung_ohne_quelle_ist_die_des_prozesses(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"D:\Win")
    monkeypatch.setenv("EIN_TOKEN", "geheim")
    ergebnis = umgebung(E, sekunden=30, ordner=Path("C:/arbeit"))
    assert ergebnis["PATH"] == r"D:\Win\System32;D:\Win"
    assert "geheim" not in ergebnis.values()


def test_was_in_der_quelle_fehlt_fehlt_auch_danach():
    ergebnis = umgebung(E, sekunden=30, ordner=Path("C:/arbeit"), quelle={})
    assert "PATH" not in ergebnis and "TEMP" not in ergebnis


# --- Port -----------------------------------------------------------------------------------------------------------


@nur_windows
@pytest.mark.parametrize("familie, adresse, teilen", [
    (socket.AF_INET, "127.0.0.1", False), (socket.AF_INET, "127.0.0.1", True), (socket.AF_INET, "0.0.0.0", False),
    (socket.AF_INET6, "::", False)], ids=["lokal", "lokal-geteilt", "alle", "alle-ueber-ipv6"])
def test_port_frei(familie, adresse, teilen):
    with socket.socket(familie) as halter:          # nur gebunden, nie ``listen``: sonst fragt die Firewall
        if teilen:
            halter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if familie == socket.AF_INET6:              # nimmt auch Verbindungen an 127.0.0.1 an
            halter.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        halter.bind((adresse, 0))
        port = halter.getsockname()[1]
        assert port_frei(port) is False
    assert port_frei(port) is True
    assert port_frei(port) is True                  # die Frage selbst belegt ihn nicht


# --- Start ----------------------------------------------------------------------------------------------------------


@nur_windows
@pytest.mark.parametrize("auftrag", [
    "--mode drive",
    "Schreibe \"Grüße\" an 'alle'\nund \\\"noch\\\" eine Zeile\\",
    " & calc.exe | %PATH% ^ > x",
], ids=["wie-ein-schalter", "anfuehrung-umlaut-umbruch", "wie-eine-shell"])
def test_der_auftrag_kommt_als_ein_wert_an(buehne, auftrag):
    argumente = aufruf(E, auftrag=auftrag, programm="notepad", trocken=False, sekunden=30)[1:]
    p = buehne.starten(argumente)
    assert buehne.protokoll()["argumente"] == argumente
    assert p.aufgeraeumt(GEDULD_S) and p.endwert() == 0


@nur_windows
def test_umgebung_und_ordner_kommen_an(buehne, monkeypatch):
    monkeypatch.setenv("EIN_API_KEY", "geheim")
    buehne.starten()
    gesehen = buehne.protokoll()
    erwartet = umgebung(E, sekunden=30, ordner=buehne.ordner / "arbeit")
    assert gesehen["umgebung"] == {name.upper(): wert for name, wert in erwartet.items()}
    assert Path(gesehen["ordner"]) == buehne.ordner / "arbeit"


@nur_windows
@pytest.mark.parametrize("wert", [0, 1, 2, 3])
def test_endwert(buehne, wert):
    p = buehne.starten(endwert=wert)
    assert p.aufgeraeumt(GEDULD_S) is True
    assert (p.endwert(), p.laeuft()) == (wert, False)


@nur_windows
def test_solange_es_laeuft_gibt_es_keinen_endwert(buehne):
    p = buehne.starten(dauer_s=60)
    assert p.laeuft() is True and p.endwert() is None
    beginn = time.monotonic()
    assert p.aufgeraeumt(0.3) is False
    assert time.monotonic() - beginn < 2
    assert p.laeuft() is True                       # Aufräumen wartet auf den Hauptprozess, es beendet ihn nicht


@nur_windows
def test_fehlendes_programm_ist_ein_oserror(tmp_path):
    with pytest.raises(OSError):
        Programm([str(tmp_path / "gibt-es-nicht.exe")], {}, tmp_path, gehirn_port=_freier_port())


@nur_windows
def test_nullzeichen_im_auftrag_ist_ein_oserror_ohne_den_auftrag(buehne):
    with pytest.raises(OSError) as fehler:
        buehne.starten(["--text", "vertraulich\0"])
    assert "vertraulich" not in str(fehler.value)


@nur_windows
def test_das_programm_laeuft_erst_an_wenn_es_im_job_ist(buehne, monkeypatch):
    echt, gerufen = prozess._Job.aufnehmen, []

    def spaet(job, griff):
        gerufen.append(griff)
        time.sleep(1.5)                             # reichlich für einen Start von Python
        assert not buehne.gestartet()
        echt(job, griff)

    monkeypatch.setattr(prozess._Job, "aufnehmen", spaet)
    p = buehne.starten()
    assert p.aufgeraeumt(GEDULD_S) is True and buehne.gestartet() and gerufen


@nur_windows
@pytest.mark.parametrize("stelle", ["aufnehmen", "fortsetzen"])
def test_scheitert_der_job_bleibt_nichts_uebrig(buehne, monkeypatch, stelle):
    griffe = []

    def scheitern(*argumente):
        griffe.append(psutil.Process(ctypes.WinDLL("kernel32").GetProcessId(ctypes.c_void_p(argumente[-1]))))
        raise OSError("nachgestellt")

    monkeypatch.setattr(*((prozess._Job, "aufnehmen") if stelle == "aufnehmen" else (prozess, "_fortsetzen")), scheitern)
    with pytest.raises(OSError, match="nachgestellt"):
        buehne.starten(dauer_s=60)
    assert _weg(griffe[0].pid) and not buehne.gestartet()


@nur_windows
def test_der_griff_des_jobs_wird_nicht_vererbt_und_am_ende_geschlossen(buehne):
    p = buehne.starten(dauer_s=60)
    zeichen = ctypes.c_ulong(99)
    assert ctypes.WinDLL("kernel32").GetHandleInformation(ctypes.c_void_p(p._job._griff), ctypes.byref(zeichen))
    assert zeichen.value & 1 == 0                   # HANDLE_FLAG_INHERIT
    p.beenden()
    assert p.aufgeraeumt(GEDULD_S) is True and p._job._griff is None


# --- Beenden und Aufräumen ------------------------------------------------------------------------------------------


@nur_windows
def test_beenden_mitten_im_lauf_nimmt_den_kindprozess_mit(buehne):
    port = _freier_port()
    p = buehne.starten(kind_port=port, dauer_s=60)
    pids = buehne.protokoll()
    assert p.laeuft() and not port_frei(port)
    beginn = time.monotonic()
    p.beenden()
    p.beenden()
    assert time.monotonic() - beginn < 1            # wartet nicht
    assert p.aufgeraeumt(GEDULD_S) is True
    assert port_frei(port) and _weg(pids["pid"], 0.5) and _weg(pids["kind_pid"], 0.5)
    assert p.endwert() not in (None, 0, 1, 2, 3)    # keine Aussage des Programms
    p.beenden()                                     # auch danach ohne Fehler
    assert p.aufgeraeumt(1) is True


@nur_windows
def test_ein_kind_das_den_port_noch_haelt_wird_abgeraeumt(buehne):
    port = _freier_port()
    p = buehne.starten(kind_port=port, ausgabe="say: fertig\n")
    kind = buehne.protokoll()["kind_pid"]
    _bis(lambda: not p.laeuft(), "Hauptprozess zu Ende")
    assert not port_frei(port) and psutil.pid_exists(kind)
    assert p.aufgeraeumt(GEDULD_S) is True
    assert port_frei(port) and _weg(kind, 0.5)
    assert p.endwert() == 0 and p.merkmale().gesagt == "fertig"


@pytest.fixture
def fremder():
    """Ein Prozess außerhalb des Jobs, der einen freien Port hält."""
    port = _freier_port()
    halter = subprocess.Popen([PYTHON, str(STELLVERTRETER), "--kind", str(port)], stdin=subprocess.DEVNULL)
    try:
        _bis(lambda: not port_frei(port), "Der Fremde hält den Port")
        yield halter, port
    finally:
        halter.kill()
        halter.wait(GEDULD_S)


@nur_windows
def test_ein_fremder_halter_des_ports_haelt_nichts_auf_und_bleibt_unberuehrt(buehne, fremder):
    """Ist der Job leer, gehört der Port jemand anderem. Eine kurze Frist bekommt er trotzdem."""
    halter, port = fremder
    p = buehne.starten(port=port, ausgabe="say: fertig\n")
    _bis(lambda: not p.laeuft(), "Hauptprozess zu Ende")
    beginn = time.monotonic()
    assert p.aufgeraeumt(0) is False
    assert p.aufgeraeumt(PORT_FRIST_S / 2) is False         # Die Frist gilt über mehrere Aufrufe hinweg.
    assert p.aufgeraeumt(GEDULD_S) is True
    assert PORT_FRIST_S <= time.monotonic() - beginn < PORT_FRIST_S + 3
    assert p.endwert() == 0 and p.merkmale().gesagt == "fertig"
    assert halter.poll() is None and not port_frei(port)
    socket.create_connection(("127.0.0.1", port), timeout=2).close()
    assert p.aufgeraeumt(0) is True


@nur_windows
def test_solange_der_job_nicht_leer_ist_laeuft_die_frist_nicht(buehne, fremder, monkeypatch):
    _, port = fremder
    p = buehne.starten(port=port)
    leer = p._job.leer
    monkeypatch.setattr(p._job, "leer", lambda: False)
    assert p.aufgeraeumt(PORT_FRIST_S + 0.5) is False
    monkeypatch.setattr(p._job, "leer", leer)
    assert p.aufgeraeumt(PORT_FRIST_S / 2) is False
    assert p.aufgeraeumt(GEDULD_S) is True


@nur_windows
def test_eine_offen_gehaltene_leitung_haelt_nichts_auf(buehne):
    """Jemand außerhalb des Jobs (hier der Test selbst) hält die Ausgabe offen: Der Lesefaden kommt nicht zurück."""
    p = buehne.starten(leitung_an=os.getpid(), ausgabe="say: da\n", dauer_s=60)
    griff = buehne.protokoll()["griff"]
    try:
        _bis(lambda: p.merkmale().gesagt == "da", "Ausgabe gelesen")
        beginn = time.monotonic()
        p.beenden()
        assert p.aufgeraeumt(1) is False
        assert time.monotonic() - beginn < 3
        assert p.laeuft() is False and p.merkmale().gesagt == "da"
    finally:
        assert ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(griff))
    assert p.aufgeraeumt(GEDULD_S) is True


@nur_windows
def test_stirbt_der_starter_sterben_programm_und_kind_mit(buehne):
    port = _freier_port()
    befehl = buehne.befehl(kind_port=port, dauer_s=60)
    skript = ("import json, sys, time\nfrom pathlib import Path\nfrom spaces.desktop.starter.prozess import Programm\n"
              "befehl, umgebung, ordner, port = json.loads(sys.argv[1])\n"
              "p = Programm(befehl, umgebung, Path(ordner), gehirn_port=port)\ntime.sleep(60)\n")
    werte = json.dumps([befehl, umgebung(E, sekunden=30, ordner=buehne.ordner), str(buehne.ordner), port])
    halter = subprocess.Popen([PYTHON, "-c", skript, werte], cwd=WURZEL, stdin=subprocess.DEVNULL)
    try:
        pids = buehne.protokoll()
        assert halter.poll() is None and not port_frei(port)
    finally:
        halter.kill()                               # hart: kein Aufräumen in Python
        halter.wait(GEDULD_S)
    assert _weg(pids["pid"]) and _weg(pids["kind_pid"])
    assert port_frei(port)


# --- Lesen ----------------------------------------------------------------------------------------------------------


@nur_windows
def test_eine_flut_ohne_zeilenende_wird_gelesen_und_nicht_behalten(buehne):
    tracemalloc.start()
    try:
        p = buehne.starten(flut=20_000_000, ausgabe="\nlog: confirm false: x\n")
        assert p.aufgeraeumt(60) is True
        hoechstens = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert p.merkmale().bestaetigung is True
    assert hoechstens < 2_000_000


@nur_windows
def test_von_einer_ueberlangen_zeile_zaehlt_nur_der_anfang(buehne):
    esc = "stopped: Esc pressed twice\n"
    p = buehne.starten(ausgabe="".join([
        "a1 ok=true " + "x" * 30_000 + "\n",
        *("x" * laenge + esc for laenge in (8191, 8192, 8193, 16384)),      # Rest beginnt genau an einer Grenze
        "say: Anfang" + "ü" * 30_000 + "\n",
        "x" * 8191 + "\n" + "a2 ok=false\n" + "x" * 8192 + "\n" + "a3 ok=true\n",
    ]), fehler="error: Anfang" + "x" * 30_000 + "budget: abgelehnt (tagesgrenze)\n")
    assert p.aufgeraeumt(GEDULD_S) is True
    m = p.merkmale()
    assert (m.esc, m.budget, m.schritte) == (False, False, 3)
    assert m.gesagt.startswith("Anfangü") and m.fehler.startswith("Anfangx")


@nur_windows
@pytest.mark.parametrize("trenner", ["\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"],
                         ids=lambda z: f"U+{ord(z):04X}")
def test_zeilenende_ist_nur_der_zeilenvorschub(buehne, trenner):
    p = buehne.starten(ausgabe=f"say: eins{trenner}stopped: Esc pressed twice\r\na1 ok=true\r\nstopped: Esc pressed twice",
                       fehler=f"brain: x{trenner}error: vorgetäuscht\nerror: echt")
    assert p.aufgeraeumt(GEDULD_S) is True
    m = p.merkmale()
    assert m.gesagt.split() == ["eins", "stopped:", "Esc", "pressed", "twice"]
    assert m.esc is True and m.schritte == 1        # aus der letzten Zeile, auch ohne Zeilenende
    assert m.fehler == "echt"


@nur_windows
def test_kaputtes_utf8_wird_ersetzt(buehne):
    p = buehne.starten(ausgabe="\udcff\udcc3\nsay: Gr\udcc3\n", fehler="\udc80\nerror: k\udcffputt ü\n")
    assert p.aufgeraeumt(GEDULD_S) is True
    assert (p.merkmale().gesagt, p.merkmale().fehler) == ("Gr\ufffd", "k\ufffdputt ü")

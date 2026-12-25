"""Laura fuer einen Messlauf starten, bereit warten und beenden; ohne echte Laura, ohne Prozess."""
from __future__ import annotations

from pathlib import Path

import pytest

from spaces.video.regie.katalog.laura_client import LauraFehler
from spaces.video.regie.uebernahme import laura_lauf
from spaces.video.regie.uebernahme.laura_lauf import LauraLauf, LauraStartFehler, kind_umgebung, verwaist_beenden


class _Prozess:
    def __init__(self, pid: int = 4242, stirbt_nach: int | None = None) -> None:
        self.pid = pid
        self._abfragen = 0
        self._stirbt_nach = stirbt_nach
        self.beendet = False

    def poll(self) -> int | None:
        self._abfragen += 1
        if self.beendet or (self._stirbt_nach is not None and self._abfragen > self._stirbt_nach):
            return 1
        return None

    def wait(self, timeout: float | None = None) -> int:
        return 0


class _Client:
    def __init__(self, bereit_nach: int) -> None:
        self.versuche = 0
        self.bereit_nach = bereit_nach

    def erreichbar(self) -> None:
        self.versuche += 1
        if self.versuche <= self.bereit_nach:
            raise LauraFehler("noch nicht")


class _Aufbau:
    def __init__(self, tmp_path: Path, *, bereit_nach: int = 2, stirbt_nach: int | None = None) -> None:
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.python = tmp_path / "python.exe"
        self.python.write_bytes(b"x")
        self.ordner = tmp_path / "ablage" / "uebernahme" / ".laura-1"
        self.prozess = _Prozess(stirbt_nach=stirbt_nach)
        self.client = _Client(bereit_nach)
        self.gestartet: list[dict] = []
        self.beendet: list[int] = []
        self.zeit = 0.0

    def starten(self, argv: list[str], *, cwd: Path, env: dict[str, str]) -> _Prozess:
        self.gestartet.append({"argv": argv, "cwd": cwd, "env": env, "ordner_da": cwd.is_dir()})
        return self.prozess

    def beenden(self, pid: int) -> None:
        self.beendet.append(pid)
        self.prozess.beendet = True

    def client_fuer(self, basis: str, token: str) -> _Client:
        self.basis, self.token = basis, token
        return self.client

    def schlafen(self, sekunden: float) -> None:
        self.zeit += sekunden

    def lauf(self, **mehr: object) -> LauraLauf:
        return LauraLauf(self.python, self.ordner, starten=self.starten, beenden=self.beenden,
                         client_fuer=self.client_fuer, schlafen=self.schlafen, uhr=lambda: self.zeit,
                         startzeit_von=lambda pid: 123.0, **mehr)


def test_start_bereit_und_ende(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)
    with aufbau.lauf() as lauf:
        assert lauf.client is aufbau.client
        assert aufbau.client.versuche == 3
        assert (lauf.pid, lauf.startzeit) == (4242, 123.0)
        (start,) = aufbau.gestartet
        assert start["argv"] == [str(aufbau.python), "-m", "laura.main"]
        assert start["cwd"] == aufbau.ordner and start["ordner_da"]
        env = start["env"]
        assert env["LAURA_WORKSPACE"] == str(aufbau.ordner)
        assert env["LAURA_HOST"] == "127.0.0.1"
        assert aufbau.basis == f"http://127.0.0.1:{env['LAURA_PORT']}"
        assert env["LAURA_TOKEN"] == aufbau.token and len(aufbau.token) >= 20
        assert aufbau.ordner.is_dir()
    assert aufbau.beendet == [4242]
    assert not aufbau.ordner.exists()


def test_token_je_lauf_neu(tmp_path: Path) -> None:
    eins, zwei = _Aufbau(tmp_path / "a"), _Aufbau(tmp_path / "b")
    with eins.lauf():
        pass
    with zwei.lauf():
        pass
    assert eins.token != zwei.token


def test_umgebung_nur_erlaubtes() -> None:
    quelle = {"SYSTEMROOT": "C:\\Windows", "PATH": "C:\\bin", "ANTHROPIC_API_KEY": "geheim",
              "LAURA_IRGENDEIN_API_KEY": "geheim", "DATABASE_URL": "postgresql://geheim", "LAURA_FFMPEG": "C:\\ff.exe",
              "HF_HOME": "C:\\hf", "IRGENDWAS": "x"}
    env = kind_umgebung(quelle, port=9999, token="t", ordner=Path("C:/w"))
    assert env["SYSTEMROOT"] == "C:\\Windows" and env["PATH"] == "C:\\bin"
    assert env["LAURA_FFMPEG"] == "C:\\ff.exe" and env["HF_HOME"] == "C:\\hf"
    assert "IRGENDWAS" not in env and "LAURA_IRGENDEIN_API_KEY" not in env
    assert "geheim" not in "".join(env.values())
    for leer in ("DATABASE_URL", "LAURA_ANALYSIS_URL", "LAURA_STORAGE_URL", "LAURA_STORAGE_KEY", "ANTHROPIC_API_KEY"):
        assert env[leer] == ""
    assert env["LAURA_ASR_DEVICE"] == "cpu"
    assert env["LAURA_AUTO_ANALYZE"] == "0" and env["LAURA_AUTO_ROUGH_CUT"] == "0"
    assert env["HF_HUB_OFFLINE"] == "1"
    assert (env["LAURA_PORT"], env["LAURA_TOKEN"], env["LAURA_WORKSPACE"]) == ("9999", "t", str(Path("C:/w")))


def test_nicht_bereit_in_der_frist(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path, bereit_nach=10_000)
    with pytest.raises(LauraStartFehler) as fehler:
        with aufbau.lauf(bereit_s=5.0):
            pytest.fail("darf nicht bereit sein")
    assert "bereit" in str(fehler.value)
    assert aufbau.beendet == [4242]
    assert not aufbau.ordner.exists()


def test_prozess_stirbt_beim_start(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path, bereit_nach=10_000, stirbt_nach=2)
    with pytest.raises(LauraStartFehler):
        with aufbau.lauf():
            pass
    assert not aufbau.ordner.exists()


def test_ohne_python(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)
    aufbau.python.unlink()
    with pytest.raises(LauraStartFehler) as fehler:
        with aufbau.lauf():
            pass
    assert laura_lauf.PYTHON_VARIABLE in str(fehler.value)
    assert aufbau.gestartet == []


def test_env_datei_ueber_dem_ordner_verhindert_den_start(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)
    (tmp_path / "ablage" / ".env").parent.mkdir(parents=True)
    (tmp_path / "ablage" / ".env").write_text("X=1", encoding="utf-8")
    with pytest.raises(LauraStartFehler) as fehler:
        with aufbau.lauf():
            pass
    assert ".env" in str(fehler.value)
    assert aufbau.gestartet == []


def test_ordner_muss_neu_sein(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)
    aufbau.ordner.mkdir(parents=True)
    with pytest.raises(LauraStartFehler):
        with aufbau.lauf():
            pass
    assert aufbau.gestartet == []


def test_fehler_im_lauf_beendet_laura(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)
    with pytest.raises(RuntimeError):
        with aufbau.lauf():
            raise RuntimeError("Messung scheitert")
    assert aufbau.beendet == [4242] and not aufbau.ordner.exists()


def test_verwaist_beenden_nur_bei_passender_startzeit() -> None:
    beendet: list[int] = []
    assert verwaist_beenden(77, 5.0, beenden=beendet.append, pruefen=lambda pid, start: False) is False
    assert beendet == []
    assert verwaist_beenden(77, 5.0, beenden=beendet.append, pruefen=lambda pid, start: True) is True
    assert beendet == [77]


@pytest.mark.parametrize("fehler", ["AccessDenied", "ZombieProcess"])
def test_ohne_lesbare_startzeit_wird_nichts_beendet(monkeypatch: pytest.MonkeyPatch, fehler: str,
                                                    caplog: pytest.LogCaptureFixture) -> None:
    """Pruefung, Nachpruefung E: nur bei nachweislich passender Prozessnummer und Startzeit."""
    import psutil

    from spaces.video.regie.uebernahme import zustand

    def prozess(pid: int) -> object:
        raise getattr(psutil, fehler)(pid)

    monkeypatch.setattr(zustand.psutil, "Process", prozess)
    assert zustand.prozess_pruefen(77, 5.0) is None
    beendet: list[int] = []
    caplog.set_level("INFO")
    assert verwaist_beenden(77, 5.0, beenden=beendet.append) is False
    assert beendet == [] and laura_lauf.SATZ_UNGEPRUEFT in caplog.text


def test_taskkill_mit_fester_argumentliste(monkeypatch: pytest.MonkeyPatch) -> None:
    gesehen: list[list[str]] = []
    monkeypatch.setattr(laura_lauf.subprocess, "run", lambda argv, **_: gesehen.append(argv))
    monkeypatch.setattr(laura_lauf.os, "name", "nt")
    laura_lauf.baum_beenden(4242)
    assert gesehen == [["taskkill", "/PID", "4242", "/T", "/F"]]


# --- Pruefung der Vorbild-Uebernahme, Fund 2 ---------------------------------------------------


def test_gestartet_kommt_vor_dem_warten(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path, bereit_nach=3)
    gemeldet: list[tuple[int, float, int]] = []
    with aufbau.lauf(gestartet=lambda pid, start: gemeldet.append((pid, start, aufbau.client.versuche))):
        pass
    assert gemeldet == [(4242, 123.0, 0)]


def test_gestartet_auch_wenn_laura_nie_bereit_wird(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path, bereit_nach=10_000)
    gemeldet: list[tuple[int, float]] = []
    with pytest.raises(LauraStartFehler):
        with aufbau.lauf(bereit_s=3.0, gestartet=lambda pid, start: gemeldet.append((pid, start))):
            pass
    assert gemeldet == [(4242, 123.0)]


def test_wirft_gestartet_wird_laura_beendet(tmp_path: Path) -> None:
    aufbau = _Aufbau(tmp_path)

    def kaputt(pid: int, start: float) -> None:
        raise OSError("Zustand nicht schreibbar")

    with pytest.raises(OSError):
        with aufbau.lauf(gestartet=kaputt):
            pytest.fail("darf nicht laufen")
    assert aufbau.beendet == [4242] and not aufbau.ordner.exists()

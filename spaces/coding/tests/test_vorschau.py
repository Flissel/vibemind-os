"""Vorschau nach gruener Abnahme: Schalter, Ordner, Speicher, Docker-Befehl."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from spaces.coding import pipeline, vorschau


class _Docker:
    def __init__(self, code: int = 0) -> None:
        self.aufrufe: List[List[str]] = []
        self.code = code

    def __call__(self, befehl: List[str], **_: Any) -> subprocess.CompletedProcess:
        self.aufrufe.append(befehl)
        return subprocess.CompletedProcess(befehl, self.code if befehl[1] == "run" else 0, "id\n", "kaputt")


@pytest.fixture()
def wurzel(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(pipeline, "arbeitswurzel", lambda: tmp_path)
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "1")
    ordner = tmp_path / "c-1" / "out"
    ordner.mkdir(parents=True)
    return ordner


def test_schalterdatei_schaltet_ein(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("CODING_VORSCHAU_AUTOSTART", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert vorschau.an() is False
    vorschau.schalterdatei().parent.mkdir(parents=True)
    vorschau.schalterdatei().touch()
    assert vorschau.an() is True
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "0")
    assert vorschau.an() is False


def test_aus_ist_vorgabe(monkeypatch, tmp_path: Path, wurzel: Path) -> None:
    monkeypatch.delenv("CODING_VORSCHAU_AUTOSTART")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "leer"))
    docker = _Docker()
    assert vorschau.starten({"zielordner": str(wurzel)}, ausfuehren=docker) == {"gestartet": False, "grund": "aus"}
    assert docker.aufrufe == []


def test_startet_mit_ordner_und_lokalen_ports(wurzel: Path) -> None:
    docker = _Docker()
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker, speicher=lambda: 5.0)
    assert stand["gestartet"] is True
    assert docker.aufrufe[0] == ["docker", "rm", "-f", vorschau.NAME]
    run = docker.aufrufe[1]
    assert f"{wurzel.resolve()}:/workspace/app" in run
    assert "127.0.0.1:6090:6090" in run and "127.0.0.1:3100:3100" in run
    assert run[-1] == vorschau.IMAGE


def test_ordner_ausserhalb_der_wurzel(tmp_path: Path, wurzel: Path) -> None:
    fremd = tmp_path.parent / "anderswo"
    fremd.mkdir(exist_ok=True)
    docker = _Docker()
    stand = vorschau.starten({"zielordner": str(fremd)}, ausfuehren=docker, speicher=lambda: 5.0)
    assert stand["gestartet"] is False and docker.aufrufe == []


def test_zu_wenig_speicher(wurzel: Path) -> None:
    docker = _Docker()
    stand = vorschau.starten({"zielordner": str(wurzel)}, ausfuehren=docker, speicher=lambda: 2.5)
    assert stand["gestartet"] is False and "2.5 GB" in stand["grund"] and docker.aufrufe == []


def test_docker_scheitert(wurzel: Path) -> None:
    stand = vorschau.starten({"zielordner": str(wurzel)}, ausfuehren=_Docker(code=125), speicher=lambda: 5.0)
    assert stand == {"gestartet": False, "grund": "kaputt"}


def test_nach_abnahme_nur_bei_fertig(monkeypatch, wurzel: Path) -> None:
    gestartet: List[str] = []
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id, org=None: {"id": auftrag_id, "zielordner": str(wurzel)})
    monkeypatch.setattr(vorschau, "starten", lambda auftrag: gestartet.append(auftrag["id"]) or {})
    vorschau.nach_abnahme("c-1", {"zustand": "fehlgeschlagen"})
    vorschau.nach_abnahme("c-2", {"zustand": "fertig"})
    assert gestartet == ["c-2"]


def test_speicher_messung_liefert_zahl() -> None:
    frei = vorschau.freier_speicher_gb()
    assert frei is None or 0 < frei < 1024


def test_lage_liest_zustand_und_eingehaengten_ordner() -> None:
    import subprocess as sp

    def docker(ausgabe: str, code: int = 0):
        return lambda argv, **_: sp.CompletedProcess(argv, code, ausgabe, "")

    # Zustand|Gesundheit|Label des Auftrags|Quelle des Mounts
    assert vorschau.lage(docker("true|healthy|c-1|C:/arbeit/c-1/out\n")) == {
        "laeuft": True, "gesund": "healthy", "ordner": "C:/arbeit/c-1/out", "auftrag": "c-1"}
    assert vorschau.lage(docker("true|||\n")) == {"laeuft": True, "gesund": None, "ordner": None, "auftrag": None}
    assert vorschau.lage(docker("false|||x\n"))["laeuft"] is False
    assert vorschau.lage(docker("", code=1))["laeuft"] is False

    def kaputt(argv, **_):
        raise OSError("kein docker")

    assert vorschau.lage(kaputt)["laeuft"] is False


def test_tests_starten_nie_eine_echte_vorschau() -> None:
    # Die Sperre aus conftest.py gilt, auch wenn am Rechner die Schalterdatei liegt.
    assert vorschau.an() is False


def test_beim_bau_braucht_beide_schalter(monkeypatch, tmp_path: Path, wurzel: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "leer"))
    gestartet: List[Any] = []
    auftrag = {"id": "c-1", "zielordner": str(wurzel)}
    assert vorschau.beim_start(auftrag, starter=gestartet.append, faden=False) is False  # beim Bau: aus
    monkeypatch.setenv("CODING_VORSCHAU_BEIM_BAU", "1")
    assert vorschau.beim_start(auftrag, starter=gestartet.append, faden=False) is True
    assert gestartet == [auftrag]
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "0")  # ohne Autostart nie
    assert vorschau.beim_start(auftrag, starter=gestartet.append, faden=False) is False


def test_beim_bau_schalterdatei(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("CODING_VORSCHAU_BEIM_BAU", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert vorschau.beim_bau_an() is False
    vorschau.schalterdatei_bau().parent.mkdir(parents=True)
    vorschau.schalterdatei_bau().touch()
    assert vorschau.beim_bau_an() is True


def test_beim_bau_fehler_wird_geschluckt(monkeypatch, wurzel: Path) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_BEIM_BAU", "1")

    def kaputt(_: Any) -> Any:
        raise RuntimeError("docker weg")

    assert vorschau.beim_start({"id": "c-1"}, starter=kaputt, faden=False) is True


def test_label_nennt_den_auftrag(wurzel: Path) -> None:
    docker = _Docker()
    vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker, speicher=lambda: 5.0)
    run = docker.aufrufe[1]
    assert run[run.index("--label") + 1] == "vibemind.auftrag=c-1"


def test_knopf_startet_nur_fertige_laeufe(monkeypatch, wurzel: Path) -> None:
    laeufe = {"c-1": {"id": "c-1", "zustand": "fertig", "zielordner": str(wurzel)},
              "c-2": {"id": "c-2", "zustand": "fehlgeschlagen", "zielordner": str(wurzel)},
              "c-3": {"id": "c-3", "zustand": "fertig", "zielordner": str(wurzel.parent / "fehlt")}}
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id, org=None: laeufe[auftrag_id])
    gestartet: List[str] = []

    def knopf(auftrag_id: str, frei: float = 5.0):
        return vorschau.fuer_lauf(auftrag_id, starter=lambda a: gestartet.append(a["id"]) or {},
                                  speicher=lambda: frei, faden=False)

    assert knopf("c-1")["angestossen"] is True and gestartet == ["c-1"]
    for auftrag_id, frei, satz in (("c-2", 5.0, "Abnahme"), ("c-3", 5.0, "Ordner"), ("c-1", 2.0, "GB")):
        with pytest.raises(vorschau.VorschauFehler, match=satz):
            knopf(auftrag_id, frei)
    assert gestartet == ["c-1"]


def test_knopf_ohne_schalter(monkeypatch, tmp_path: Path, wurzel: Path) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_AUTOSTART", "0")
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id, org=None: pytest.fail("darf nicht laden"))
    with pytest.raises(vorschau.VorschauFehler, match="Autostart"):
        vorschau.fuer_lauf("c-1", starter=lambda a: pytest.fail("darf nicht starten"), faden=False)


# --- Sandbox auf der VM (Adressen und Namen sind erfunden) ---------------------------------------

import io as _io
import os as _os
import tarfile as _tarfile

# Die echte Funktion, bevor die Vorrichtung ``vm`` sie durch eine Attrappe ersetzt.
_ECHT_TUNNEL_STARTEN = vorschau.tunnel_starten


class _VmDocker:
    """Gefaelschtes ssh/docker fuer die VM: Speicher, Label und Rueckgaben einstellbar."""

    def __init__(self, frei_kb: int = 8_000_000, label: str = "c-1", code: int = 0) -> None:
        self.frei_kb, self.label, self.code = frei_kb, label, code
        self.aufrufe: List[Any] = []

    def __call__(self, argv: List[str], **kw: Any) -> subprocess.CompletedProcess:
        self.aufrufe.append((argv, kw))
        if argv[0] == "ssh":
            return subprocess.CompletedProcess(argv, 0, f"MemTotal: 24000000 kB\nMemAvailable: {self.frei_kb} kB\n", "")
        if argv[1] == "inspect":
            return subprocess.CompletedProcess(argv, 0, f"true {self.label}\n", "")
        return subprocess.CompletedProcess(argv, self.code, b"" if "input" in kw else "", b"" if "input" in kw else "")

    def docker(self) -> List[Any]:
        return [(a, k) for a, k in self.aufrufe if a[0] == "docker"]


@pytest.fixture()
def vm(monkeypatch, tmp_path: Path) -> List[str]:
    """VM eingestellt; kein echtes ssh: Starten und Stoppen des Tunnels werden nur mitgeschrieben."""
    monkeypatch.setenv("CODING_VORSCHAU_VM", "vm-test")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal"))
    for name in ("CODING_VORSCHAU_VNC_PORT", "CODING_VORSCHAU_APP_PORT", "CODING_VORSCHAU_VM_VNC_PORT",
                 "CODING_VORSCHAU_VM_APP_PORT"):
        monkeypatch.delenv(name, raising=False)
    vorschau.letzter_versuch.clear()
    monkeypatch.setattr(vorschau, "_tunnel", None)
    monkeypatch.setattr(vorschau, "_tunnel_versuch", -vorschau.TUNNEL_PAUSE)
    tunnel: List[str] = []
    monkeypatch.setattr(vorschau, "tunnel_starten", lambda **kw: tunnel.append("start") or {"laeuft": True})
    monkeypatch.setattr(vorschau, "tunnel_stoppen", lambda: tunnel.append("stopp"))
    return tunnel


def _namen(daten: bytes) -> List[str]:
    with _tarfile.open(fileobj=_io.BytesIO(daten)) as tar:
        return sorted(m.name for m in tar.getmembers() if m.isfile())


def test_vm_ist_aus_in_der_vorgabe(monkeypatch, wurzel: Path) -> None:
    monkeypatch.delenv("CODING_VORSCHAU_VM", raising=False)
    assert vorschau.auf_vm() is False and vorschau.docker_umgebung() is None and vorschau.vm_fehler() is None
    docker = _Docker()
    vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker, speicher=lambda: 5.0)
    assert docker.aufrufe[-1][:2] == ["docker", "run"] and "127.0.0.1:6090:6090" in docker.aufrufe[-1]


def test_falsche_vm_einstellung_laeuft_nie_still_lokal(monkeypatch, wurzel: Path) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_VM", "-oProxyCommand=x")
    assert vorschau.vm_ziel() is None and "ssh-Ziel" in vorschau.vm_fehler()
    with pytest.raises(OSError):
        vorschau.docker_umgebung()
    docker = _VmDocker()
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)
    assert stand["gestartet"] is False and "ssh-Ziel" in stand["grund"] and docker.aufrufe == []
    assert vorschau.tunnel_befehl() is None
    monkeypatch.setenv("CODING_VORSCHAU_VM", "vm-test")
    monkeypatch.setenv("CODING_VORSCHAU_APP_PORT", "6090")  # am PC gleich dem noVNC-Port
    assert "Ports am PC" in vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)["grund"]
    assert docker.aufrufe == []


def test_docker_umgebung_zeigt_auf_die_vm(monkeypatch, vm) -> None:
    monkeypatch.setenv("DOCKER_CONTEXT", "anders")
    umgebung = vorschau.docker_umgebung()
    assert umgebung["DOCKER_HOST"] == "ssh://vm-test" and "DOCKER_CONTEXT" not in umgebung


def test_befehl_vm_harte_grenze_volume_und_ports_nur_an_loopback(vm) -> None:
    argv = vorschau.befehl_vm("c-1")
    assert "PORT=3100" in argv and "PORT=3100" in vorschau.befehl("c:/x", "c-1")  # App lauscht, wo Vorschau und Tester suchen
    text = " ".join(argv)
    assert argv[:2] == ["docker", "create"]
    assert "--memory 1536m --memory-swap 1536m" in text
    volumes = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
    assert volumes == [f"{vorschau.VOLUME}:/workspace/app"]  # kein Ordner der VM als Mount
    # Die App liegt auf der VM auf 6091 (3100 ist dort vergeben); im Container bleibt sie auf 3100.
    ports = [argv[i + 1] for i, a in enumerate(argv) if a == "-p"]
    assert ports == ["127.0.0.1:6090:6090", "127.0.0.1:6091:3100"]  # nur an der Loopback der VM
    assert "0.0.0.0" not in text and "100." not in text


def test_vm_ports_einstellbar_und_geprueft(monkeypatch, vm, wurzel: Path) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_APP_PORT", "3100")  # der lokale Wert gilt auf der VM nicht
    assert vorschau.vm_ports() == (6090, 6091)
    monkeypatch.setenv("CODING_VORSCHAU_VM_APP_PORT", "6195")
    assert "127.0.0.1:6195:3100" in vorschau.befehl_vm("c-1")
    for falsch in ("6090", "80", "70000", "x"):
        monkeypatch.setenv("CODING_VORSCHAU_VM_APP_PORT", falsch)
        if falsch == "x":
            assert vorschau.vm_ports() == (6090, 6091)  # unlesbar: Vorgabe
            continue
        assert vorschau.vm_ports() is None and "Ports der VM" in vorschau.vm_fehler()
        docker = _VmDocker()
        stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)
        assert stand["gestartet"] is False and docker.aufrufe == []


def test_vm_startet_nicht_unter_der_schwelle(vm, wurzel: Path) -> None:
    docker = _VmDocker(frei_kb=3_000_000)  # etwa 2,9 GB
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)
    assert stand["gestartet"] is False and "3.5 GB" in stand["grund"] and docker.docker() == []
    assert vorschau.letzter_versuch["grund"] == stand["grund"]
    # Laesst sich der Speicher nicht lesen, startet ebenfalls nichts.
    stumm = lambda argv, **kw: subprocess.CompletedProcess(argv, 255, "", "keine Verbindung")  # noqa: E731
    assert "nicht lesen" in vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=stumm)["grund"]


def test_vm_start_legt_frisch_an_spiegelt_und_startet(vm: List[str], wurzel: Path) -> None:
    (wurzel / "src").mkdir()
    (wurzel / "src" / "app.js").write_text("x", encoding="utf-8")
    (wurzel / "package.json").write_text("{}", encoding="utf-8")
    (wurzel / "node_modules" / "paket").mkdir(parents=True)
    (wurzel / "node_modules" / "paket" / "index.js").write_text("y", encoding="utf-8")
    docker = _VmDocker()
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)
    assert stand["gestartet"] is True and stand["vm"] is True and stand["dateien"] == 2
    schritte = [a[1] if a[1] != "volume" else "volume rm" for a, _ in docker.docker()]
    assert schritte == ["rm", "volume rm", "create", "cp", "start"]
    assert all(k["env"]["DOCKER_HOST"] == "ssh://vm-test" for _, k in docker.docker())
    cp_argv, cp_kw = docker.docker()[3]
    assert cp_argv == ["docker", "cp", "-", f"{vorschau.NAME}:/workspace/app"]
    assert _namen(cp_kw["input"]) == ["package.json", "src/app.js"]
    assert docker.aufrufe[0][0][:1] == ["ssh"] and docker.aufrufe[0][0][-1] == "cat /proc/meminfo"
    assert vm == ["stopp", "start"]  # alter Tunnel weg vor docker rm, neuer erst nach docker start


def test_vm_start_ohne_tunnel_sagt_es(monkeypatch, vm: List[str], wurzel: Path) -> None:
    monkeypatch.setattr(vorschau, "tunnel_starten", lambda **kw: {"laeuft": False, "grund": "Port 6090 belegt"})
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=_VmDocker())
    assert stand["gestartet"] is False and "Tunnel zum PC fehlt: Port 6090 belegt" in stand["grund"]
    assert vorschau.letzter_versuch["grund"] == stand["grund"]


def test_archiv_nimmt_nur_sichere_normale_dateien(wurzel: Path, tmp_path: Path) -> None:
    (wurzel / "a.txt").write_text("a", encoding="utf-8")
    (wurzel / "neu").mkdir()
    (wurzel / "neu" / "b.txt").write_text("b", encoding="utf-8")
    (wurzel / ".git").mkdir()
    (wurzel / ".git" / "config").write_text("c", encoding="utf-8")
    draussen = tmp_path / "geheim.txt"
    draussen.write_text("geheim", encoding="utf-8")
    try:
        _os.symlink(draussen, wurzel / "link.txt")
    except OSError:
        pass  # ohne Recht fuer Symlinks: der Rest des Tests gilt trotzdem
    daten, gepackt, fehlend = vorschau.archiv(wurzel)
    assert _namen(daten) == ["a.txt", "neu/b.txt"] and "link.txt" not in gepackt
    with _tarfile.open(fileobj=_io.BytesIO(daten)) as tar:
        assert all(not m.issym() and not m.islnk() and ".." not in m.name and not m.name.startswith("/")
                   for m in tar.getmembers())
    # Aus git status: Umbenennung, neuer Ordner, geloeschte Datei.
    daten, gepackt, fehlend = vorschau.archiv(wurzel, ["alt.txt -> a.txt", "neu/", "weg.txt"])
    assert sorted(gepackt) == ["a.txt", "neu/b.txt"] and sorted(fehlend) == ["alt.txt", "weg.txt"]
    for boese in ("../x.txt", "/etc/passwd", "C:/Windows/x", "a/../../x"):
        with pytest.raises(vorschau.SpiegelFehler):
            vorschau.archiv(wurzel, [boese])


def test_archiv_grenzen(monkeypatch, wurzel: Path) -> None:
    (wurzel / "gross.bin").write_bytes(b"x" * 2048)
    monkeypatch.setattr(vorschau, "SPIEGEL_MAX_BYTES", 1024)
    with pytest.raises(vorschau.SpiegelFehler, match="größer"):
        vorschau.archiv(wurzel)


def test_spiegeln_nur_auf_der_vm_und_nur_in_den_eigenen_lauf(monkeypatch, vm, wurzel: Path) -> None:
    (wurzel / "index.html").write_text("<h1>neu</h1>", encoding="utf-8")
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id, org=None: {"id": auftrag_id, "zielordner": str(wurzel)})
    fremd = _VmDocker(label="c-2")
    assert vorschau.spiegeln("c-1", ["index.html"], ausfuehren=fremd)["gespiegelt"] is False
    assert [a[1] for a, _ in fremd.docker()] == ["inspect"]
    docker = _VmDocker()
    ergebnis = vorschau.spiegeln("c-1", ["index.html", "weg.css"], ausfuehren=docker)
    assert ergebnis == {"gespiegelt": True, "dateien": 1, "geloescht": 1}
    (inspect, _), (cp, cp_kw), (rm, _) = docker.docker()
    assert cp[:3] == ["docker", "cp", "-"] and _namen(cp_kw["input"]) == ["index.html"]
    assert rm == ["docker", "exec", vorschau.NAME, "rm", "-f", "--", "/workspace/app/weg.css"]
    monkeypatch.delenv("CODING_VORSCHAU_VM")
    assert vorschau.spiegeln("c-1", ["index.html"], ausfuehren=docker) == {"gespiegelt": False, "grund": "lokal"}


def test_knopf_auf_der_vm_misst_deren_speicher(monkeypatch, vm, wurzel: Path) -> None:
    monkeypatch.setattr(pipeline, "_laden",
                        lambda auftrag_id, org=None: {"id": auftrag_id, "zielordner": str(wurzel),
                                                      "zustand": pipeline.FERTIG})
    monkeypatch.setattr(vorschau, "vm_speicher_gb", lambda ausfuehren=None: 2.0)
    with pytest.raises(vorschau.VorschauFehler, match="VM sind nur 2.0 GB"):
        vorschau.fuer_lauf("c-1", starter=lambda a: pytest.fail("darf nicht starten"), speicher=lambda: 99.0,
                           faden=False)
    monkeypatch.setattr(vorschau, "vm_speicher_gb", lambda ausfuehren=None: 7.0)
    gestartet: List[str] = []
    antwort = vorschau.fuer_lauf("c-1", starter=lambda a: gestartet.append(a["id"]) or {}, speicher=lambda: 0.1,
                                 faden=False)
    assert gestartet == ["c-1"] and "auf der VM" in antwort["satz"]


# --- Tunnel vom PC zur VM --------------------------------------------------------------------------

class _Ssh:
    """Gefaelschter ssh-Prozess: laeuft, bis er beendet wird, oder endet sofort mit einer Meldung."""

    def __init__(self, ende: Optional[int] = None, meldung: bytes = b"") -> None:
        self.ende, self.stderr, self.pid = ende, _io.BytesIO(meldung), 4242
        self.beendet = False

    def poll(self) -> Optional[int]:
        return self.ende

    def terminate(self) -> None:
        self.beendet, self.ende = True, -15

    def kill(self) -> None:
        self.terminate()

    def wait(self, timeout: Optional[float] = None) -> Optional[int]:
        return self.ende


def test_tunnel_befehl_sicher_und_nur_loopback(vm) -> None:
    argv = vorschau.tunnel_befehl()
    assert argv[0] == "ssh" and argv[-2:] == ["--", "vm-test"]
    for schalter in ("-N", "-T", "-a", "-x", "BatchMode=yes", "ExitOnForwardFailure=yes", "ForwardAgent=no",
                     "ForwardX11=no", "ServerAliveInterval=15"):
        assert schalter in argv
    wege = [argv[i + 1] for i, a in enumerate(argv) if a == "-L"]
    assert wege == ["127.0.0.1:6090:127.0.0.1:6090", "127.0.0.1:3100:127.0.0.1:6091"]
    assert "-R" not in argv and "-D" not in argv and "ForwardAgent=yes" not in argv


def test_tunnel_startet_wartet_auf_die_ports_und_stoppt(vm) -> None:
    gestartet: List[Any] = []
    prozess = _Ssh()

    def starter(argv: List[str], **kw: Any) -> _Ssh:
        gestartet.append((argv, kw))
        return prozess

    offen = lambda port: bool(gestartet)  # noqa: E731 - vor dem Start frei, danach antworten beide
    assert _ECHT_TUNNEL_STARTEN(starter=starter, offen=offen, frist=2) == {"laeuft": True}
    argv, kw = gestartet[0]
    assert kw["stdin"] is subprocess.DEVNULL and kw["stderr"] is subprocess.PIPE
    assert vorschau.tunnel_laeuft() is True
    stand = json.loads(vorschau.tunnel_datei().read_text(encoding="utf-8"))
    assert stand == {"pid": 4242, "weg": "127.0.0.1:6090:127.0.0.1:6090", "ziel": "vm-test"}
    with vorschau._tunnel_sperre:
        vorschau._stoppen_ohne_sperre()  # was tunnel_stoppen tut (in der Vorrichtung ersetzt)
    assert prozess.beendet is True and vorschau.tunnel_laeuft() is False and not vorschau.tunnel_datei().exists()


def test_tunnel_scheitert_mit_satz(vm) -> None:
    abbruch = _Ssh(ende=255, meldung=b"Permission denied (publickey).")
    stand = _ECHT_TUNNEL_STARTEN(starter=lambda argv, **kw: abbruch, offen=lambda port: False, frist=2)
    assert stand["laeuft"] is False and "endete sofort" in stand["grund"] and "publickey" in stand["grund"]
    assert vorschau.tunnel_laeuft() is False and not vorschau.tunnel_datei().exists()
    # Port am PC schon belegt (etwa eine lokale Sandbox): ssh startet gar nicht erst.
    stand = _ECHT_TUNNEL_STARTEN(starter=lambda argv, **kw: pytest.fail("darf nicht starten"),
                                 offen=lambda port: port == 3100, frist=2)
    assert stand == {"laeuft": False, "grund": "Port 3100 am PC ist schon belegt; der Tunnel startet nicht."}
    # Kommt der Tunnel nicht zustande, wird ssh beendet und nicht gehalten.
    haengt = _Ssh()
    stand = _ECHT_TUNNEL_STARTEN(starter=lambda argv, **kw: haengt, offen=lambda port: False, frist=0)
    assert stand["laeuft"] is False and "nicht rechtzeitig" in stand["grund"] and haengt.beendet is True


def test_aufraeumen_beendet_nur_den_eigenen_alten_tunnel(vm) -> None:
    datei = vorschau.tunnel_datei()
    datei.parent.mkdir(parents=True, exist_ok=True)
    eintrag = json.dumps({"pid": 4242, "weg": "127.0.0.1:6090:127.0.0.1:6090", "ziel": "vm-test"})
    passend = "ssh -N -T -o BatchMode=yes -L 127.0.0.1:6090:127.0.0.1:6090 -L 127.0.0.1:3100:127.0.0.1:6091 -- vm-test"
    for zeile, erwartet in ((passend, True), ("notepad.exe", False), ("", False),
                            (passend.replace("vm-test", "anderes-ziel"), False)):
        datei.write_text(eintrag, encoding="utf-8")
        beendet: List[int] = []
        assert vorschau.tunnel_aufraeumen(befehlszeile=lambda pid: zeile, beenden=beendet.append) is erwartet
        assert beendet == ([4242] if erwartet else []) and not datei.exists()
    assert vorschau.tunnel_aufraeumen(befehlszeile=lambda pid: pytest.fail("ohne Datei nichts"),
                                      beenden=lambda pid: pytest.fail("ohne Datei nichts")) is False


def test_nachziehen_nur_auf_der_vm_mit_laufender_sandbox_und_gedrosselt(monkeypatch, vm: List[str]) -> None:
    lagen: List[int] = []

    def laeuft() -> Dict[str, Any]:
        lagen.append(1)
        return {"laeuft": True}

    assert vorschau.tunnel_nachziehen(laeuft, faden=False) is True and vm == ["start"]
    assert vorschau.tunnel_nachziehen(laeuft, faden=False) is False and len(lagen) == 1  # 30 s Pause
    monkeypatch.setattr(vorschau, "_tunnel_versuch", -vorschau.TUNNEL_PAUSE)
    assert vorschau.tunnel_nachziehen(lambda: {"laeuft": False}, faden=False) is False and vm == ["start"]
    # Tunnel steht: laeuft die Sandbox, bleibt er (noVNC startet noch); ist sie weg, endet er.
    monkeypatch.setattr(vorschau, "_tunnel", _Ssh())
    monkeypatch.setattr(vorschau, "_tunnel_versuch", -vorschau.TUNNEL_PAUSE)
    assert vorschau.tunnel_nachziehen(laeuft, faden=False) is False and vm == ["start"]
    monkeypatch.setattr(vorschau, "_tunnel_versuch", -vorschau.TUNNEL_PAUSE)
    assert vorschau.tunnel_nachziehen(lambda: {"laeuft": False}, faden=False) is False and vm == ["start", "stopp"]
    monkeypatch.setattr(vorschau, "_tunnel", None)
    monkeypatch.setattr(vorschau, "_tunnel_versuch", -vorschau.TUNNEL_PAUSE)
    monkeypatch.delenv("CODING_VORSCHAU_VM")
    assert vorschau.tunnel_nachziehen(lambda: pytest.fail("lokal kein Blick auf die VM"), faden=False) is False


def test_vm_mit_autotest_bekommt_cdp_netz_und_gateway_tunnel(monkeypatch, vm: List[str], wurzel: Path) -> None:
    # Ohne Schalter: alles wie bisher.
    assert "ENABLE_CDP=true" not in vorschau.befehl_vm("c-1") and len(vorschau._weiterleitungen()) == 2
    monkeypatch.setenv("CODING_AUTOTEST_AN", "1")
    assert vorschau.autotest_an() is True
    assert "ENABLE_CDP=true" in vorschau.befehl_vm("c-1")
    wege = vorschau._weiterleitungen()
    assert len(wege) == 3 and wege[2] == "127.0.0.1:18990:127.0.0.1:18990"
    argv = vorschau.tunnel_befehl()
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "-L"] == wege
    docker = _VmDocker()
    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=docker)
    assert stand["gestartet"] is True and "pruefnetz" not in stand
    schritte = [a[1] for a, _ in docker.docker()]
    assert schritte[-2:] == ["start", "network"]
    assert docker.docker()[-1][0] == ["docker", "network", "connect", "coding-pruefung", vorschau.NAME]


def test_autotest_ohne_vm_oder_ohne_schalter_bleibt_aus(monkeypatch, vm: List[str]) -> None:
    monkeypatch.setenv("CODING_AUTOTEST_AN", "0")
    assert vorschau.autotest_an() is False
    monkeypatch.setenv("CODING_AUTOTEST_AN", "1")
    monkeypatch.delenv("CODING_VORSCHAU_VM")
    assert vorschau.autotest_an() is False


def test_pruefnetz_fehler_stoppt_den_start_nicht(monkeypatch, vm: List[str], wurzel: Path) -> None:
    monkeypatch.setenv("CODING_AUTOTEST_AN", "1")

    class _OhneNetz(_VmDocker):
        def __call__(self, argv: List[str], **kw: Any) -> subprocess.CompletedProcess:
            if argv[:3] == ["docker", "network", "connect"]:
                self.aufrufe.append((argv, kw))
                return subprocess.CompletedProcess(argv, 1, "", "network not found")
            return super().__call__(argv, **kw)

    stand = vorschau.starten({"id": "c-1", "zielordner": str(wurzel)}, ausfuehren=_OhneNetz())
    assert stand["gestartet"] is True and stand["pruefnetz"] == "network not found"


# ── Pruefumgebung einer wiederverwendeten Sandbox ──────────────────────────────────────────────────────────


class _NetzDocker:
    def __init__(self, netze: Any, connect_code: int = 0) -> None:
        self.netze, self.connect_code, self.aufrufe = netze, connect_code, []

    def __call__(self, argv: List[str], **kw: Any) -> subprocess.CompletedProcess:
        self.aufrufe.append(argv)
        if argv[1] == "inspect":
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.netze), "")
        return subprocess.CompletedProcess(argv, self.connect_code, "", "network not found" if self.connect_code else "")


def test_pruefumgebung_ohne_autotest_tut_nichts(vm: List[str]) -> None:
    assert vorschau.pruefumgebung_sichern(ausfuehren=lambda *a, **k: pytest.fail("nichts zu pruefen")) is None


def test_pruefumgebung_verbindet_fehlendes_pruefnetz_und_prueft_den_tunnel(monkeypatch, vm: List[str]) -> None:
    monkeypatch.setenv("CODING_AUTOTEST_AN", "1")
    gateway = "127.0.0.1:18990:127.0.0.1:18990"
    monkeypatch.setattr(vorschau, "_tunnel", _Ssh())
    monkeypatch.setattr(vorschau, "_tunnel_wege", ["127.0.0.1:6090:127.0.0.1:6090", gateway])
    docker = _NetzDocker({"bridge": {}})
    assert vorschau.pruefumgebung_sichern(ausfuehren=docker, tunnel_neu=lambda: pytest.fail("Tunnel ist ok")) is None
    assert docker.aufrufe[-1] == ["docker", "network", "connect", "coding-pruefung", vorschau.NAME]
    # Schon im Pruefnetz: nichts zu verbinden.
    docker = _NetzDocker({"bridge": {}, "coding-pruefung": {}})
    assert vorschau.pruefumgebung_sichern(ausfuehren=docker, tunnel_neu=lambda: pytest.fail("Tunnel ist ok")) is None
    assert [a[1] for a in docker.aufrufe] == ["inspect"]
    # Verbinden scheitert: ein Grund.
    grund = vorschau.pruefumgebung_sichern(ausfuehren=_NetzDocker({"bridge": {}}, connect_code=1),
                                           tunnel_neu=lambda: pytest.fail("vorher Schluss"))
    assert grund and "network not found" in grund
    # Netze nicht lesbar: ein Grund.
    assert vorschau.pruefumgebung_sichern(ausfuehren=_NetzDocker(None)) is not None


def test_pruefumgebung_erneuert_einen_tunnel_von_vor_der_umstellung(monkeypatch, vm: List[str]) -> None:
    monkeypatch.setenv("CODING_AUTOTEST_AN", "1")
    docker = _NetzDocker({"coding-pruefung": {}})
    # Tunnel laeuft, kennt aber den Weg zum Gateway nicht.
    monkeypatch.setattr(vorschau, "_tunnel", _Ssh())
    monkeypatch.setattr(vorschau, "_tunnel_wege", ["127.0.0.1:6090:127.0.0.1:6090"])
    neu: List[str] = []
    assert vorschau.pruefumgebung_sichern(ausfuehren=docker, tunnel_neu=lambda: neu.append("x") or {"laeuft": True}) is None
    assert neu == ["x"]
    # Der Neustart gelingt nicht: ein klarer Grund.
    grund = vorschau.pruefumgebung_sichern(ausfuehren=docker,
                                           tunnel_neu=lambda: {"laeuft": False, "grund": "Port 18990 belegt"})
    assert grund and "Port 18990 belegt" in grund
    # Ganz ohne Tunnel gilt dasselbe.
    monkeypatch.setattr(vorschau, "_tunnel", None)
    assert vorschau.pruefumgebung_sichern(ausfuehren=docker, tunnel_neu=lambda: {"laeuft": True}) is None


def test_tunnel_merkt_sich_seine_wege(vm) -> None:
    prozess = _Ssh()
    offen_ab = []
    _ECHT_TUNNEL_STARTEN(starter=lambda argv, **kw: offen_ab.append(1) or prozess,
                         offen=lambda port: bool(offen_ab), frist=2)
    assert vorschau._tunnel_wege == ["127.0.0.1:6090:127.0.0.1:6090", "127.0.0.1:3100:127.0.0.1:6091"]
    with vorschau._tunnel_sperre:
        vorschau._stoppen_ohne_sperre()
    assert vorschau._tunnel_wege == []

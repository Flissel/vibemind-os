"""Vorschau nach gruener Abnahme: Schalter, Ordner, Speicher, Docker-Befehl."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, List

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
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id: {"id": auftrag_id, "zielordner": str(wurzel)})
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

    assert vorschau.lage(docker("true|healthy|C:/arbeit/c-1/out\n")) == {
        "laeuft": True, "gesund": "healthy", "ordner": "C:/arbeit/c-1/out"}
    assert vorschau.lage(docker("true||\n")) == {"laeuft": True, "gesund": None, "ordner": None}
    assert vorschau.lage(docker("false||x\n"))["laeuft"] is False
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
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id: laeufe[auftrag_id])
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
    monkeypatch.setattr(pipeline, "_laden", lambda auftrag_id: pytest.fail("darf nicht laden"))
    with pytest.raises(vorschau.VorschauFehler, match="Autostart"):
        vorschau.fuer_lauf("c-1", starter=lambda a: pytest.fail("darf nicht starten"), faden=False)

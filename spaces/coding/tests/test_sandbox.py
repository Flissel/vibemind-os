"""Befehle nur in der Sandbox des Auftrags; docker wird hier nur nachgestellt."""

from __future__ import annotations

import subprocess
from typing import Any, List

from spaces.coding import sandbox, vorschau


class Docker:
    """Gefaelschtes docker: ``inspect`` meldet Zustand und Label, ``exec`` eine feste Antwort."""

    def __init__(self, laeuft: str = "true", label: str = "c-test-0001", code: int = 0, ausgabe: str = "ok\n",
                 zeitgrenze: bool = False) -> None:
        self.laeuft, self.label, self.code, self.ausgabe, self.zeitgrenze = laeuft, label, code, ausgabe, zeitgrenze
        self.aufrufe: List[List[str]] = []

    def __call__(self, argv: List[str], **_: Any) -> subprocess.CompletedProcess:
        self.aufrufe.append(argv)
        if argv[1] == "inspect":
            return subprocess.CompletedProcess(argv, 0, f"{self.laeuft} {self.label}\n", "")
        if self.zeitgrenze:
            raise subprocess.TimeoutExpired(argv, 1)
        return subprocess.CompletedProcess(argv, self.code, self.ausgabe, "")


def test_befehl_laeuft_nur_im_container_mit_zeitgrenze() -> None:
    docker = Docker()
    ergebnis = sandbox.befehl("c-test-0001", "npm test", zeit_s=60, ausfuehren=docker)
    assert ergebnis == {"befehl": "npm test", "ausgefuehrt": True, "code": 0, "ausgabe": "ok\n"}
    argv = docker.aufrufe[-1]
    assert argv[:5] == ["docker", "exec", "-w", "/workspace/app", vorschau.NAME]
    assert argv[5:] == ["timeout", "-k", "5", "60", "sh", "-lc", "npm test"]
    assert "-e" not in argv and "--env" not in argv


def test_anderer_auftrag_oder_gestoppt_heisst_nicht_ausgefuehrt() -> None:
    fremd = Docker(label="c-anderer-0002")
    ergebnis = sandbox.befehl("c-test-0001", "npm test", ausfuehren=fremd)
    assert ergebnis["ausgefuehrt"] is False and "anderer Auftrag" in ergebnis["grund"]
    assert all(a[1] != "exec" for a in fremd.aufrufe)
    aus = Docker(laeuft="false")
    assert sandbox.befehl("c-test-0001", "npm test", ausfuehren=aus)["ausgefuehrt"] is False
    assert all(a[1] != "exec" for a in aus.aufrufe)


def test_leer_zu_lang_oder_mehrzeilig_wird_abgelehnt() -> None:
    docker = Docker()
    for text in ("", "a" * (sandbox.BEFEHL_MAX + 1), "npm test\nrm -rf /"):
        assert sandbox.befehl("c-test-0001", text, ausfuehren=docker)["ausgefuehrt"] is False
    assert docker.aufrufe == []


def test_zeitgrenze_und_kuerzung() -> None:
    assert sandbox.befehl("c-test-0001", "sleep 999", ausfuehren=Docker(zeitgrenze=True))["code"] == 124
    assert sandbox.befehl("c-test-0001", "x", ausfuehren=Docker(code=124))["grund"] == "Zeitgrenze überschritten."
    lang = sandbox.befehl("c-test-0001", "x", ausfuehren=Docker(ausgabe="z" * (sandbox.AUSGABE_MAX + 50)))
    assert lang["ausgabe"].startswith("… (50 Zeichen ausgelassen)") and lang["ausgabe"].endswith("z")


def test_zeit_wird_begrenzt() -> None:
    docker = Docker()
    sandbox.befehl("c-test-0001", "x", zeit_s=99999, ausfuehren=docker)
    assert docker.aufrufe[-1][8] == "600"


def test_auf_der_vm_wird_vor_jedem_befehl_gespiegelt(monkeypatch) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_VM", "vm-test")
    monkeypatch.setenv("CODING_VORSCHAU_VM_ADRESSE", "100.100.12.34")
    gespiegelt: List[str] = []
    monkeypatch.setattr(vorschau, "spiegeln",
                        lambda auftrag_id, dateien=None, ausfuehren=None: gespiegelt.append(auftrag_id)
                        or {"gespiegelt": True})
    docker = Docker()
    ergebnis = sandbox.befehl("c-test-0001", "npm test", ausfuehren=docker)
    assert gespiegelt == ["c-test-0001"] and ergebnis["ausgefuehrt"] is True
    assert docker.aufrufe[-1][:2] == ["docker", "exec"]
    # Scheitert das Spiegeln, laeuft der Befehl nicht (sonst liefe er auf einem alten Stand).
    monkeypatch.setattr(vorschau, "spiegeln",
                        lambda auftrag_id, dateien=None, ausfuehren=None: {"gespiegelt": False, "grund": "weg"})
    docker = Docker()
    ergebnis = sandbox.befehl("c-test-0001", "npm test", ausfuehren=docker)
    assert ergebnis["ausgefuehrt"] is False and "weg" in ergebnis["grund"]
    assert all(a[1] != "exec" for a in docker.aufrufe)

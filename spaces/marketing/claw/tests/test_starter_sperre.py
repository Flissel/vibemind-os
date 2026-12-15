"""Zwei Starter zugleich starten keinen Dienst doppelt (14.12.2026: Anmelde-Aufgabe und Waechter liefen in
derselben Sekunde, beide lasen die Prozessliste, bevor einer etwas gestartet hatte -> sechs Dienste doppelt).

Das Startskript nimmt deshalb eine Windows-Sperre und liest die Prozessliste erst danach."""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from spaces.marketing.claw import dienst_waechter as w

SKRIPT = Path(w.__file__).parent / "scripts" / "marketing-dienste-starten.ps1"
PWSH = shutil.which("pwsh")

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not PWSH, reason="braucht Windows und pwsh")


def _sperrname() -> str:
    treffer = re.search(r"\$SperrName\s*=\s*'([^']+)'", SKRIPT.read_text(encoding="utf-8"))
    assert treffer, "Startskript nennt keinen Sperrnamen"
    return treffer.group(1)


def _sperre_halten(sekunden: int) -> subprocess.Popen:
    """Haelt die Sperre in einem eigenen pwsh, bis er endet; meldet 'gehalten', sobald er sie hat."""
    halter = subprocess.Popen(
        [PWSH, "-NoProfile", "-Command",
         f"$m = [Threading.Mutex]::new($false, '{_sperrname()}'); $null = $m.WaitOne(); "
         f"[Console]::Out.WriteLine('gehalten'); [Console]::Out.Flush(); Start-Sleep {sekunden}; $m.ReleaseMutex()"],
        stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
    assert halter.stdout.readline().strip() == "gehalten"
    return halter


def _starter(*argumente: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run([PWSH, "-NoProfile", "-File", str(SKRIPT), *argumente], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)


def test_zweiter_start_wartet_auf_die_sperre_und_bricht_ohne_start_ab():
    halter = _sperre_halten(30)
    try:
        beginn = time.monotonic()
        r = _starter("-Nur", "marketing_api", "-SperreWartenS", "2")
        dauer = time.monotonic() - beginn
    finally:
        halter.kill()
    assert r.returncode == 3, r.stdout + r.stderr
    assert "Sperre" in r.stdout + r.stderr
    assert "gestartet" not in r.stdout
    assert dauer >= 2


def test_liste_braucht_die_sperre_nicht():
    halter = _sperre_halten(30)
    try:
        r = _starter("-Liste")
    finally:
        halter.kill()
    assert r.returncode == 0, r.stderr
    assert '"name":"marketing_api"' in r.stdout


def test_prozessliste_wird_erst_nach_der_sperre_gelesen():
    text = SKRIPT.read_text(encoding="utf-8")
    assert text.index(".WaitOne(") < text.index("$Kommandozeilen = ")


def test_wartezeit_bleibt_unter_der_frist_des_waechters():
    """Der Waechter gibt dem Startskript 180 s (dienst_waechter.py, -Nur); wartet es laenger, bricht er ab."""
    vorgabe = re.search(r"\[int\]\$SperreWartenS\s*=\s*(\d+)", SKRIPT.read_text(encoding="utf-8"))
    assert vorgabe and int(vorgabe.group(1)) <= 120

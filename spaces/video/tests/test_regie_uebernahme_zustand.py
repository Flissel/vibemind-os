"""Zustand der Vorbild-Uebernahme am PC: je Auswahl, Tageszaehler, Sperre, Fassungs-Ordner."""
from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from spaces.video.regie.uebernahme import zustand as z
from spaces.video.regie.uebernahme.zustand import Sperre, SperreBelegt, Zustand, fassung_anlegen, uebernahme_ordner

S1 = "muster-2@2026-12-25T08:00:00Z"
S2 = "muster-2@2026-12-26T08:00:00Z"


def test_ordner(tmp_path: Path) -> None:
    assert uebernahme_ordner(tmp_path) == tmp_path / "uebernahme"


def test_leer_ohne_datei(tmp_path: Path) -> None:
    zustand = Zustand.laden(tmp_path)
    assert zustand.eintrag(S1) == {}
    assert zustand.versuche(S1) == 0
    assert zustand.heute_begonnen(date(2026, 12, 25)) == 0
    assert not (tmp_path / z.ZUSTAND).exists()


def test_setzen_und_speichern(tmp_path: Path) -> None:
    zustand = Zustand.laden(tmp_path)
    zustand.setzen(S1, stand="gescheitert", satz="Satz.")
    zustand.speichern()
    neu = Zustand.laden(tmp_path)
    assert neu.eintrag(S1)["stand"] == "gescheitert"
    assert neu.eintrag(S1)["satz"] == "Satz."
    assert neu.eintrag(S2) == {}                     # neue Auswahl derselben Nummer: frisch
    neu.eintrag(S1)["stand"] = "geaendert"           # eine Kopie
    assert neu.eintrag(S1)["stand"] == "gescheitert"
    assert [p.name for p in tmp_path.iterdir()] == [z.ZUSTAND]


def test_versuche_und_tage(tmp_path: Path) -> None:
    zustand = Zustand.laden(tmp_path)
    heute, morgen = date(2026, 12, 25), date(2026, 12, 26)
    zustand.versuch_beginnen(S1, heute)
    zustand.versuch_beginnen(S1, heute)
    zustand.versuch_beginnen(S2, morgen)
    zustand.speichern()
    neu = Zustand.laden(tmp_path)
    assert (neu.versuche(S1), neu.versuche(S2)) == (2, 1)
    assert (neu.heute_begonnen(heute), neu.heute_begonnen(morgen)) == (2, 1)


def test_alte_tage_fallen_weg(tmp_path: Path) -> None:
    zustand = Zustand.laden(tmp_path)
    zustand.versuch_beginnen(S1, date(2026, 10, 1))
    zustand.versuch_beginnen(S2, date(2026, 12, 25))
    assert zustand.heute_begonnen(date(2026, 10, 1)) == 0


@pytest.mark.parametrize("roh", [b"kein json", b"[]", b'{"fassung": 2}', b'{"fassung": 1, "auswahlen": []}'])
def test_kaputter_zustand_wird_zur_seite_gelegt(tmp_path: Path, roh: bytes) -> None:
    (tmp_path / z.ZUSTAND).write_bytes(roh)
    zustand = Zustand.laden(tmp_path)
    assert zustand.eintrag(S1) == {}
    beiseite = [p for p in tmp_path.iterdir() if p.name.startswith(z.ZUSTAND + ".kaputt-")]
    assert len(beiseite) == 1 and beiseite[0].read_bytes() == roh


# --- Sperre ----------------------------------------------------------------------------------


def test_sperre_haelt_einen_zweiten_ab(tmp_path: Path) -> None:
    with Sperre(tmp_path):
        with pytest.raises(SperreBelegt):
            with Sperre(tmp_path):
                pass
    with Sperre(tmp_path):                                   # nach dem Austritt wieder frei
        pass


@pytest.mark.parametrize("roh", [b"", b"kein json", json.dumps({"pid": os.getpid(), "start": 1.0}).encode()])
def test_liegende_datei_ohne_halter_ist_frei(tmp_path: Path, roh: bytes) -> None:
    """Nachpruefung I: ob jemand haelt, sagt die Sperre des Betriebssystems, nie das Dasein oder der Inhalt der Datei.
    Eine liegende Datei ohne Halter (leer, kaputt, mit fremder Nummer) haelt niemanden ab und wird nie geloescht."""
    (tmp_path / z.SPERRE).write_bytes(roh)
    with Sperre(tmp_path):
        pass
    assert (tmp_path / z.SPERRE).exists()


_HALTER = """
import sys, time
from pathlib import Path
from spaces.video.regie.uebernahme.zustand import Sperre
with Sperre(Path(sys.argv[1])):
    Path(sys.argv[2]).write_text("haelt", encoding="utf-8")
    time.sleep(60)
"""


def test_zweiter_prozess_bekommt_die_sperre_nie_und_der_tod_gibt_sie_frei(tmp_path: Path) -> None:
    """Nachpruefung I: kein Weg ergibt zwei Halter; stirbt der Halter, ist die Sperre ohne Raten frei."""
    import subprocess
    import sys
    import time as zeit

    wurzel = Path(__file__).resolve().parents[3]
    zeichen = tmp_path / "haelt.txt"
    halter = subprocess.Popen([sys.executable, "-c", _HALTER, str(tmp_path / "u"), str(zeichen)], cwd=wurzel,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ende = zeit.monotonic() + 30
        while not zeichen.exists() and zeit.monotonic() < ende:
            zeit.sleep(0.1)
        assert zeichen.exists(), "der Halter ist nicht angelaufen"
        for _ in range(3):
            with pytest.raises(SperreBelegt):
                with Sperre(tmp_path / "u"):
                    pass
    finally:
        halter.kill()
        halter.wait(timeout=30)
    ende = zeit.monotonic() + 10                             # Windows gibt die Sperre eines Toten kurz danach frei
    while True:
        try:
            with Sperre(tmp_path / "u"):
                break
        except SperreBelegt:
            if zeit.monotonic() > ende:
                raise
            zeit.sleep(0.2)


def test_unklarer_fehler_heisst_niemand_haelt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nachpruefung I: im Zweifel bekommt niemand die Sperre."""
    def kaputt(griff: int) -> bool:
        raise OSError(5, "unklar")

    monkeypatch.setattr(z, "_sperren", kaputt)
    with pytest.raises(SperreBelegt):
        with Sperre(tmp_path):
            pass


def test_pruefen_erkennt_den_eigenen_prozess() -> None:
    import psutil
    start = psutil.Process(os.getpid()).create_time()
    assert z.prozess_pruefen(os.getpid(), start) is True
    assert z.prozess_pruefen(os.getpid(), start - 100) is False
    assert z.prozess_pruefen(999_999_999, start) is False


# --- Fassungen -------------------------------------------------------------------------------


def test_fassung_wird_nie_ueberschrieben(tmp_path: Path) -> None:
    jetzt = datetime(2026, 12, 25, 8, 30, 0, tzinfo=UTC)
    erste = fassung_anlegen(tmp_path, "muster-2", jetzt)
    zweite = fassung_anlegen(tmp_path, "muster-2", jetzt)
    assert erste == tmp_path / "muster-2" / "20261225T083000Z"
    assert zweite == tmp_path / "muster-2" / "20261225T083000Z-2"
    assert erste.is_dir() and zweite.is_dir()


@pytest.mark.parametrize("name", ["../muster-2", "Muster-2", "muster", "muster-2/x", ""])
def test_fassung_nur_mit_geprueftem_namen(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        fassung_anlegen(tmp_path, name, datetime(2026, 12, 25, tzinfo=UTC))

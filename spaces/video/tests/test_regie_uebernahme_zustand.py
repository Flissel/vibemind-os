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
    assert not (tmp_path / z.SPERRE).exists()
    with Sperre(tmp_path):
        assert (tmp_path / z.SPERRE).exists()


def test_sperre_eines_toten_prozesses_wird_uebernommen(tmp_path: Path) -> None:
    (tmp_path / z.SPERRE).write_text(json.dumps({"pid": 999_999_999, "start": 1.0}), encoding="utf-8")
    with Sperre(tmp_path, lebt=lambda pid, start: False):
        daten = json.loads((tmp_path / z.SPERRE).read_text(encoding="utf-8"))
        assert daten["pid"] == os.getpid()


def test_verwaiste_sperre_gewinnt_hoechstens_einer(tmp_path: Path) -> None:
    """Pruefung, Fund 10a: A haelt die Sperre fuer verwaist, B uebernimmt sie zuerst und legt eine frische an.
    A darf die frische Sperre von B nicht loeschen; A bekommt SperreBelegt, B behaelt seine Sperre."""
    (tmp_path / z.SPERRE).write_text(json.dumps({"pid": 999_999_999, "start": 1.0}), encoding="utf-8")
    tot = lambda pid, start: start == 1.0                  # noqa: E731 - nur die alte Sperre ist verwaist
    b = Sperre(tmp_path, lebt=lambda pid, start: not tot(pid, start))
    a = Sperre(tmp_path, lebt=lambda pid, start: not tot(pid, start))
    echt = a._verwaist

    def b_kommt_dazwischen() -> bool:
        ergebnis = echt()
        b.__enter__()
        return ergebnis

    a._verwaist = b_kommt_dazwischen  # type: ignore[method-assign]
    with pytest.raises(SperreBelegt):
        a.__enter__()
    assert (tmp_path / z.SPERRE).read_bytes() == b._inhalt
    assert sorted(p.name for p in tmp_path.iterdir()) == [z.SPERRE]
    a.__exit__(None, None, None)
    assert (tmp_path / z.SPERRE).exists()
    b.__exit__(None, None, None)
    assert not (tmp_path / z.SPERRE).exists()


def test_kaputte_sperre_gilt_als_belegt(tmp_path: Path) -> None:
    (tmp_path / z.SPERRE).write_text("kein json", encoding="utf-8")
    with pytest.raises(SperreBelegt):
        with Sperre(tmp_path, lebt=lambda pid, start: False):
            pass


def test_lebt_erkennt_den_eigenen_prozess() -> None:
    import psutil
    start = psutil.Process(os.getpid()).create_time()
    assert z.prozess_lebt(os.getpid(), start) is True
    assert z.prozess_lebt(os.getpid(), start - 100) is False
    assert z.prozess_lebt(999_999_999, start) is False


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

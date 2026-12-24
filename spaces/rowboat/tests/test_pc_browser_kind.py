"""Kindprozess der Browser-Brücke (spaces/rowboat/pc_browser/pcb_kind.py): MCP über stdio mit dem Platzhalter."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

from pcb_kind import Kind, KindFehler  # noqa: E402

PLATZHALTER = Path(__file__).resolve().parent / "pc_browser_platzhalter.py"


def K(*a: str) -> Kind:
    return Kind([sys.executable, str(PLATZHALTER), *a])


def test_rufen_und_werkzeuge():
    k = K()
    try:
        assert not k.laeuft()
        assert k.rufen("browser", {"commands": "get title"}, 10) == "Titel: Beispiel"
        assert k.laeuft() and k.werkzeuge() == ["browser"]
    finally:
        k.stoppen()


@pytest.mark.parametrize("befehl, art", [("get fehler", "werkzeug"), ("get kein-text", "antwort"),
                                         ("get sterben", "beendet")])
def test_fehlerarten(befehl, art):
    k = K()
    try:
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": befehl}, 10)
        assert e.value.art == art and befehl not in str(e.value)
    finally:
        k.stoppen()


def test_zeitlimit_beendet_und_startet_neu():
    k = K()
    try:
        start = time.monotonic()
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "get haengen"}, 1.0)
        assert e.value.art == "zeit" and time.monotonic() - start < 6 and not k.laeuft()
        assert k.rufen("browser", {"commands": "snapshot"}, 10) == "ok: snapshot"
    finally:
        k.stoppen()


def test_nach_werkzeugfehler_laeuft_es_weiter():
    k = K()
    try:
        with pytest.raises(KindFehler):
            k.rufen("browser", {"commands": "get fehler"}, 10)
        assert k.laeuft()
    finally:
        k.stoppen()


def test_start_scheitert():
    k = Kind(["C:/gibt/es/nicht.exe"])
    try:
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "x"}, 5)
        assert e.value.art == "start"
    finally:
        k.stoppen()


def test_grosse_antwort_und_protokoll_in_utf8(tmp_path: Path):
    protokoll = tmp_path / "befehle.txt"
    k = K("--protokoll", str(protokoll))
    try:
        assert k.rufen("browser", {"commands": "get gross"}, 10) == "x" * 50_000
        assert k.rufen("browser", {"commands": "find Grüße"}, 10) == "ok: find Grüße"
        assert protokoll.read_text(encoding="utf-8").splitlines() == ["get gross", "find Grüße"]
    finally:
        k.stoppen()


def test_starts_zaehlt_jeden_erfolgreichen_start():
    k = K()
    try:
        assert k.starts == 0
        k.rufen("browser", {"commands": "snapshot"}, 10)
        k.rufen("browser", {"commands": "snapshot"}, 10)
        assert k.starts == 1
        with pytest.raises(KindFehler):
            k.rufen("browser", {"commands": "get sterben"}, 10)
        k.rufen("browser", {"commands": "snapshot"}, 10)
        assert k.starts == 2
    finally:
        k.stoppen()


def test_starts_zaehlt_gescheiterten_start_nicht():
    k = Kind(["C:/gibt/es/nicht.exe"])
    try:
        with pytest.raises(KindFehler):
            k.rufen("browser", {"commands": "x"}, 5)
        assert k.starts == 0
    finally:
        k.stoppen()


def test_ohne_neu_starten_startet_nichts(tmp_path: Path):
    protokoll = tmp_path / "befehle.txt"
    k = K("--protokoll", str(protokoll))
    try:
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "snapshot"}, 10, neu_starten=False)
        assert e.value.art == "beendet" and k.starts == 0 and not k.laeuft()
        k.rufen("browser", {"commands": "get title"}, 10)
        k.stoppen()
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "snapshot"}, 10, neu_starten=False)
        assert e.value.art == "beendet" and k.starts == 1 and not k.laeuft()
        assert protokoll.read_text(encoding="utf-8").splitlines() == ["get title"]
    finally:
        k.stoppen()


def test_ohne_neu_starten_toter_prozess_wird_nicht_ersetzt():
    k = K()
    try:
        k.rufen("browser", {"commands": "snapshot"}, 10)
        k._prozess.kill()  # stirbt zwischen zwei Aufrufen
        k._prozess.wait(10)
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "snapshot"}, 10, neu_starten=False)
        assert e.value.art == "beendet" and k.starts == 1 and not k.laeuft()
    finally:
        k.stoppen()


def test_ohne_neu_starten_laufendes_kind_antwortet():
    k = K()
    try:
        k.rufen("browser", {"commands": "snapshot"}, 10)
        assert k.rufen("browser", {"commands": "get title"}, 10, neu_starten=False) == "Titel: Beispiel"
        assert k.starts == 1
    finally:
        k.stoppen()


def test_stoppen_mehrfach():
    k = K()
    try:
        k.rufen("browser", {"commands": "snapshot"}, 10)
        k.stoppen()
        k.stoppen()
        assert not k.laeuft()
    finally:
        k.stoppen()


def test_fehlertext_des_programms_steht_am_fehler_aber_nie_in_der_nachricht():
    k = K()
    try:
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "get fehler"}, 10)
        assert (e.value.art, e.value.text) == ("werkzeug", "Fehler im Platzhalter")
        assert "Platzhalter" not in str(e.value)
        with pytest.raises(KindFehler) as e:
            k.rufen("anderes", {"commands": "x"}, 10)
        assert (e.value.art, e.value.text) == ("werkzeug", None)
    finally:
        k.stoppen()


def test_start_zaehlt_in_die_frist_des_aufrufs():
    # Ein Programm, das nie antwortet: die Frist des Aufrufs (0,5 s) gilt, nicht die Startfrist (15 s).
    k = Kind([sys.executable, "-c", "import time; time.sleep(30)"], start_zeitlimit_s=15.0)
    try:
        beginn = time.monotonic()
        with pytest.raises(KindFehler) as e:
            k.rufen("browser", {"commands": "snapshot"}, 0.5)
        assert e.value.art == "zeit" and time.monotonic() - beginn < 5
        assert k.laeuft() is False
    finally:
        k.stoppen()

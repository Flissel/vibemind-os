"""Erlaubnis-Stelle der Browser-Brücke (spaces/rowboat/pc_browser/pcb_erlaubnis.py, pcb_fenster.py).

Kein Test öffnet ein Fenster: ``pcb_fenster.main()`` wird nie gerufen, ``fragen_im_prozess`` läuft mit einem
Stellvertreter-Kind (``python -c …``).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc_browser"))

import pcb_fenster  # noqa: E402
from pcb_befehle import Befehl, einordnen  # noqa: E402
from pcb_erlaubnis import Anfrage, Entscheid, Erlaubnis, einstellung_handeln, fragen_im_prozess  # noqa: E402


def B(*texte: str) -> list[Befehl]:
    return einordnen(list(texte), "z")[0]


class Frager:
    """Merkt sich jede Anfrage und gibt ``antwort`` zurück; ist sie eine Ausnahme, wird sie geworfen."""

    def __init__(self, antwort: object) -> None:
        self.antwort = antwort
        self.anfragen: list[Anfrage] = []

    def __call__(self, anfrage: Anfrage) -> object:
        self.anfragen.append(anfrage)
        if isinstance(self.antwort, BaseException):
            raise self.antwort
        return self.antwort


class Uhr:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_handeln_aus_fragt_nicht():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: False)
    assert e.entscheiden(B("click 3"), "z") == Entscheid(False, "nicht_erlaubt",
        "Klicken und Tippen ist über die Brücke noch ausgeschaltet.")
    assert f.anfragen == []


def test_erlauben_einmal_fragt_jedes_mal():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: False)
    assert e.entscheiden(B("goto https://example.org", "get title"), "Titel").erlaubt
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 2
    a = f.anfragen[0]
    assert (a.zweck, a.befehle, a.ziele, a.mit_dauer) == ("Titel", ("goto https://example.org", "get title"),
                                                         ("example.org",), True)


def test_erlaubt_hat_leere_meldung_und_ziele_einmal():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: True)
    assert e.entscheiden(B("goto https://example.org/a", "goto https://example.org/b", "click 2"), "z") == \
        Entscheid(True, "erlaubt", "")
    assert f.anfragen[0].ziele == ("example.org",) and f.anfragen[0].mit_dauer is False


def test_15_minuten_nur_lesen_und_oeffnen_und_laeuft_ab():
    uhr = Uhr(100.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 1
    uhr.t = 999.0
    assert e.entscheiden(B("goto https://example.org"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B("click 1"), "z").erlaubt and len(f.anfragen) == 2 and f.anfragen[1].mit_dauer is False
    uhr.t = 1000.1
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 3


def test_erlauben_15_bei_handeln_oeffnet_keine_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B("click 1"), "z"); e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 2


def test_ablehnen_beendet_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B("snapshot"), "z"); f.antwort = "ablehnen"
    assert e.entscheiden(B("click 1"), "z") == Entscheid(False, "abgelehnt", "Am PC abgelehnt.")
    f.antwort = "erlauben"; e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 3


@pytest.mark.parametrize("antwort", ["keine_antwort", "", "ja", None, RuntimeError("x")])
def test_alles_andere_ist_keine_antwort(antwort):
    e = Erlaubnis(Frager(antwort), handeln_an=lambda: False)
    r = e.entscheiden(B("snapshot"), "z")
    assert (r.erlaubt, r.art) == (False, "keine_antwort") and r.meldung.startswith("Am PC hat niemand bestätigt.")


def test_keine_antwort_meldung_genau():
    r = Erlaubnis(Frager("keine_antwort"), handeln_an=lambda: False).entscheiden(B("snapshot"), "z")
    assert r.meldung == "Am PC hat niemand bestätigt. Die Brücke geht nur, wenn jemand am PC sitzt."


def test_einstellung_handeln(tmp_path):
    d = tmp_path / "e.json"
    assert einstellung_handeln(d) is False
    for inhalt, soll in [('{"handeln": true}', True), ('{"handeln": true, "x": 1}', True),
                         ('{"handeln": "true"}', False), ('{"handeln": 1}', False), ('{}', False), ('kaputt', False),
                         ('[true]', False)]:
        d.write_text(inhalt, encoding="utf-8"); assert einstellung_handeln(d) is soll, inhalt


@pytest.mark.parametrize("skript, soll", [
    ("import sys; sys.stdin.readline(); print('erlauben')", "erlauben"),
    ("import sys; sys.stdin.readline(); print('erlauben_15')", "erlauben_15"),
    ("print('ablehnen')", "ablehnen"),
    ("print('vielleicht')", "keine_antwort"),
    ("print('erlauben'); raise SystemExit(1)", "keine_antwort"),
    ("raise RuntimeError('x')", "keine_antwort"),
    ("import time; time.sleep(60)", "keine_antwort"),
])
def test_fragen_im_prozess(skript, soll):
    a = Anfrage("z", ("snapshot",), (), True)
    start = time.monotonic()
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=2.0, nachlauf_s=0.0) == soll
    assert time.monotonic() - start < 8


def test_fragen_im_prozess_uebergibt_die_anfrage(tmp_path):
    ziel = tmp_path / "anfrage.json"
    skript = (f"import sys, pathlib; pathlib.Path({str(ziel)!r}).write_text(sys.stdin.readline(), encoding='utf-8'); "
              f"print('ablehnen')")
    fragen_im_prozess(Anfrage("Titel", ("goto https://example.org",), ("example.org",), True),
                      befehl=[sys.executable, "-c", skript], frist_s=3.0)
    assert json.loads(ziel.read_text(encoding="utf-8")) == {"zweck": "Titel", "befehle": ["goto https://example.org"],
                                                            "ziele": ["example.org"], "mit_dauer": True, "frist_s": 3.0}


def test_fragen_im_prozess_ohne_startbaren_befehl(tmp_path):
    assert fragen_im_prozess(Anfrage("z", ("snapshot",), (), True), befehl=[str(tmp_path / "gibt-es-nicht.exe")],
                             frist_s=1.0) == "keine_antwort"


@pytest.mark.skipif(sys.platform != "win32", reason="prüft taskkill unter Windows")
def test_fragen_im_prozess_beendet_kind_und_enkel_nach_frist(tmp_path):
    pids = tmp_path / "pids.txt"
    enkel = "import time; time.sleep(60)"
    skript = (f"import os, pathlib, subprocess, sys, time; "
              f"k = subprocess.Popen([sys.executable, '-c', {enkel!r}]); "
              f"pathlib.Path({str(pids)!r}).write_text(f'{{os.getpid()}} {{k.pid}}', encoding='utf-8'); "
              f"time.sleep(60)")
    a = Anfrage("z", ("snapshot",), (), True)
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=2.0, nachlauf_s=0.0) == "keine_antwort"
    for pid in pids.read_text(encoding="utf-8").split():
        liste = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True,
                               text=True, check=False, timeout=30).stdout
        assert f'"{pid}"' not in liste


def test_fenster_text():
    assert pcb_fenster.fenster_text({"zweck": "Titel", "befehle": ["goto https://example.org", "get title"],
                                     "ziele": ["example.org"]}) == \
        "Zweck: Titel\n\n1. goto https://example.org\n2. get title\n\nZiele: example.org"
    assert pcb_fenster.fenster_text({"zweck": "z", "befehle": ["snapshot"], "ziele": []}) == "Zweck: z\n\n1. snapshot"


def test_fenster_text_nimmt_werte_woertlich():
    t = pcb_fenster.fenster_text({"zweck": "{0} %s [list] $x", "befehle": ["find {zweck}"], "ziele": []})
    assert t == "Zweck: {0} %s [list] $x\n\n1. find {zweck}"


def test_fenster_importiert_tkinter_nicht_beim_laden():
    ergebnis = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import pcb_fenster; "
                               "print('tkinter' in sys.modules)", str(Path(pcb_fenster.__file__).parent)],
                              capture_output=True, text=True, check=True, timeout=30)
    assert ergebnis.stdout.strip() == "False"

"""Erlaubnis-Stelle der Browser-Brücke (spaces/rowboat/pc_browser/pcb_erlaubnis.py, pcb_fenster.py).

Kein Test zeigt ein Fenster: ``pcb_fenster.main()`` wird nie gerufen, ``fragen_im_prozess`` läuft mit einem
Stellvertreter-Kind (``python -c …``). Die Fenster-Tests bauen das echte Fenster auf einer sofort zurückgezogenen
Wurzel (``withdraw``, nie ``deiconify``, kein ``mainloop``) und prüfen, dass sie nie sichtbar wird.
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


GA, GB, GC = "goto https://example.org", "goto https://example.com", "goto https://example.net"
HA, HB, HC = "example.org", "example.com", "example.net"


def test_15_minuten_nur_lesen_und_oeffnen_und_laeuft_ab():
    uhr = Uhr(100.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    assert e.entscheiden(B(GA), "z").erlaubt and len(f.anfragen) == 1
    e.tab_gesetzt(HA)
    uhr.t = 999.0
    assert e.entscheiden(B("get title"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B("click 1"), "z").erlaubt and len(f.anfragen) == 2 and f.anfragen[1].mit_dauer is False
    uhr.t = 1000.1
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 3


# --- Freigabe an die gezeigten Ziele und an den Ort des Arbeits-Tabs gebunden ------------------------------------

def test_frischer_tab_ist_unbekannt():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B("snapshot"), "z")
    a = f.anfragen[0]
    assert (a.ziele, a.mit_dauer, a.tab_unbekannt) == ((), False, True)
    e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 2


def test_tab_ort_bestimmt_lese_aufrufe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.tab_gesetzt(HA)
    assert f.anfragen[0].tab_unbekannt is False and f.anfragen[0].mit_dauer is True
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B(GA), "z").erlaubt and len(f.anfragen) == 1
    f.antwort = "erlauben"
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 2
    e.tab_gesetzt(HB)
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 3
    a = f.anfragen[2]
    assert (a.ziele, a.mit_dauer, a.tab_unbekannt) == ((HB,), True, False)
    assert e.entscheiden(B(GA, "snapshot"), "z").erlaubt and len(f.anfragen) == 3
    e.tab_unbekannt()
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 4
    assert f.anfragen[3].tab_unbekannt is True and f.anfragen[3].ziele == ()
    assert e.entscheiden(B(GA, "snapshot"), "z").erlaubt and len(f.anfragen) == 4


def test_lesen_vor_goto_nimmt_den_tab_ort_mit():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.tab_gesetzt(HC)
    e.entscheiden(B("snapshot", GA), "z")
    assert len(f.anfragen) == 2
    a = f.anfragen[1]
    assert (a.ziele, a.mit_dauer, a.tab_unbekannt) == ((HC, HA), True, False)


def test_tab_ort_doppelt_nur_einmal():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.tab_gesetzt(HA)
    e.entscheiden(B("snapshot", GA, GB), "z")
    assert f.anfragen[0].ziele == (HA, HB)


def test_frist_je_rechner():
    uhr = Uhr(0.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    e.entscheiden(B(GA), "z")
    uhr.t = 600.0
    e.entscheiden(B(GB), "z")
    assert len(f.anfragen) == 2
    uhr.t = 899.0
    assert e.entscheiden(B(GA), "z").erlaubt and len(f.anfragen) == 2
    uhr.t = 950.0
    e.entscheiden(B(GA), "z")
    assert len(f.anfragen) == 3  # die Freigabe für b hat die Frist von a nicht verlängert
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 3


def test_frist_je_rechner_bei_1000():
    uhr = Uhr(0.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    e.entscheiden(B(GA), "z")
    uhr.t = 600.0
    e.entscheiden(B(GB), "z")
    uhr.t = 1000.0
    f.antwort = "erlauben"
    e.entscheiden(B(GA), "z")
    assert len(f.anfragen) == 3
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 3


def test_erlauben_15_setzt_frist_nur_fuer_gezeigte_rechner():
    uhr = Uhr(0.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    e.entscheiden(B(GA), "z")
    uhr.t = 800.0
    e.entscheiden(B(GA, GB), "z")  # fragt wegen b; zeigt a und b, also gelten beide neu bis 1700
    assert len(f.anfragen) == 2
    uhr.t = 1600.0
    assert e.entscheiden(B(GA, GB), "z").erlaubt and len(f.anfragen) == 2


def test_freigabe_gilt_fuer_gezeigtes_ziel_und_lesen():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.tab_gesetzt(HA)
    assert e.entscheiden(B(GA + "/seite"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B("snapshot", "get title"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 2
    assert e.entscheiden(B(GA, "click 1"), "z").erlaubt and len(f.anfragen) == 3


def test_freigabe_waechst_mit_erlauben_15():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.entscheiden(B(GB), "z")
    assert len(f.anfragen) == 2 and f.anfragen[1].ziele == ("example.com",)
    assert e.entscheiden(B(GA, GB, "snapshot"), "z").erlaubt and len(f.anfragen) == 2


def test_erlauben_einmal_laesst_freigabe_unveraendert():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); f.antwort = "erlauben"
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 2
    assert e.entscheiden(B(GB), "z").erlaubt and len(f.anfragen) == 3
    assert e.entscheiden(B(GA), "z").erlaubt and len(f.anfragen) == 3


def test_teilweise_freigegebene_ziele_fragen_mit_allen_zielen():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.entscheiden(B(GA, GB), "z")
    assert len(f.anfragen) == 2 and f.anfragen[1].ziele == ("example.org", "example.com")


def test_ziele_werden_genau_verglichen():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z")
    e.entscheiden(B("goto https://sub.example.org"), "z")
    e.entscheiden(B("goto https://example.org.example.com"), "z")
    assert len(f.anfragen) == 3


def test_ablehnen_leert_die_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=Uhr(0.0))
    e.entscheiden(B(GA), "z"); e.tab_gesetzt(HA); f.antwort = "ablehnen"
    e.entscheiden(B(GB), "z"); f.antwort = "erlauben"
    e.entscheiden(B(GA), "z"); e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 4 and f.anfragen[3].ziele == (HA,)


def test_nach_ablauf_fragt_alles_und_die_ziele_sind_leer():
    uhr = Uhr(0.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    e.entscheiden(B(GA), "z")
    uhr.t = 899.9
    assert e.entscheiden(B(GA), "z").erlaubt and len(f.anfragen) == 1
    uhr.t = 900.0
    e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 2
    e.entscheiden(B(GB), "z")
    assert len(f.anfragen) == 3
    # Die alte Freigabe für example.org ist mit dem Ablauf verfallen und wird nicht mit übernommen.
    e.entscheiden(B(GA), "z")
    assert len(f.anfragen) == 4


def test_erlauben_15_bei_handeln_oeffnet_keine_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B("click 1"), "z"); e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 2


def test_ablehnen_beendet_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B(GA), "z"); e.tab_gesetzt(HA); f.antwort = "ablehnen"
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


# Schlusswelle E3: Die Frist von ``fragen_im_prozess`` zählt ab ``Popen``, also samt Start des Python-Kindes. Bei
# fast vollem Speicher dauerte dieser Start länger als die früheren 2 s, und ein richtig antwortendes Kind ergab
# ``keine_antwort``. Tests, die NICHT die Frist prüfen, geben dem Kind darum reichlich Zeit; nur der Fristtest bleibt
# knapp und prüft weiter, dass ein hängendes Kind nach der Frist beendet wird.
GROSSZUEGIG_S = 30.0


@pytest.mark.parametrize("skript, soll", [
    ("import sys; sys.stdin.readline(); print('erlauben')", "erlauben"),
    ("import sys; sys.stdin.readline(); print('erlauben_15')", "erlauben_15"),
    ("print('ablehnen')", "ablehnen"),
    ("print('vielleicht')", "keine_antwort"),
    ("print('erlauben'); raise SystemExit(1)", "keine_antwort"),
    ("raise RuntimeError('x')", "keine_antwort"),
])
def test_fragen_im_prozess(skript, soll):
    a = Anfrage("z", ("snapshot",), (), False, True)
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=GROSSZUEGIG_S) == soll


def test_fragen_im_prozess_frist_beendet_haengendes_kind():
    a = Anfrage("z", ("snapshot",), (), False, True)
    start = time.monotonic()
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", "import time; time.sleep(60)"], frist_s=2.0,
                             nachlauf_s=0.0) == "keine_antwort"
    assert time.monotonic() - start < 8


def test_fragen_im_prozess_frist_zaehlt_den_start_des_kindes_mit():
    """Belegt die Ursache: ist die Frist kürzer als der Start des Kindes, gilt auch eine richtige Antwort nicht."""
    a = Anfrage("z", ("snapshot",), (), False, True)
    skript = "import sys; sys.stdin.readline(); print('erlauben')"
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=0.001, nachlauf_s=0.0) == \
        "keine_antwort"


def test_fragen_im_prozess_uebergibt_die_anfrage(tmp_path):
    ziel = tmp_path / "anfrage.json"
    skript = (f"import sys, pathlib; pathlib.Path({str(ziel)!r}).write_text(sys.stdin.readline(), encoding='utf-8'); "
              f"print('ablehnen')")
    fragen_im_prozess(Anfrage("Titel", ("goto https://example.org",), ("example.org",), True, False),
                      befehl=[sys.executable, "-c", skript], frist_s=GROSSZUEGIG_S)
    assert json.loads(ziel.read_text(encoding="utf-8")) == {"zweck": "Titel", "befehle": ["goto https://example.org"],
                                                            "ziele": ["example.org"], "mit_dauer": True,
                                                            "tab_unbekannt": False, "frist_s": GROSSZUEGIG_S}


def test_fragen_im_prozess_vorgabe_frist_ist_die_konstante(tmp_path):
    """Schlusswelle A: das Fenster bekommt ``FENSTER_FRIST_S`` (30 s) als Frist; sein Fristende folgt ihr."""
    import pcb_erlaubnis

    ziel = tmp_path / "anfrage.json"
    skript = (f"import sys, pathlib; pathlib.Path({str(ziel)!r}).write_text(sys.stdin.readline(), encoding='utf-8'); "
              f"print('ablehnen')")
    fragen_im_prozess(Anfrage("z", ("snapshot",), (), False, True), befehl=[sys.executable, "-c", skript])
    assert pcb_erlaubnis.FENSTER_FRIST_S == 30.0
    assert json.loads(ziel.read_text(encoding="utf-8"))["frist_s"] == 30.0


def test_fragen_im_prozess_ohne_startbaren_befehl(tmp_path):
    assert fragen_im_prozess(Anfrage("z", ("snapshot",), (), False, True), befehl=[str(tmp_path / "gibt-es-nicht.exe")],
                             frist_s=1.0) == "keine_antwort"


@pytest.mark.skipif(sys.platform != "win32", reason="prüft taskkill unter Windows")
def test_fragen_im_prozess_beendet_kind_und_enkel_nach_frist(tmp_path):
    pids = tmp_path / "pids.txt"
    enkel = "import time; time.sleep(60)"
    skript = (f"import os, pathlib, subprocess, sys, time; "
              f"k = subprocess.Popen([sys.executable, '-c', {enkel!r}]); "
              f"pathlib.Path({str(pids)!r}).write_text(f'{{os.getpid()}} {{k.pid}}', encoding='utf-8'); "
              f"time.sleep(60)")
    a = Anfrage("z", ("snapshot",), (), False, True)
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=2.0, nachlauf_s=0.0) == "keine_antwort"
    for pid in pids.read_text(encoding="utf-8").split():
        # Als Bytes lesen: die Ausgabe von tasklist hat je nach System eine andere Kodierung. Erst Exit-Code 0 und
        # eine Ausgabe (bei keinem Treffer eine Info-Zeile) machen „PID fehlt in der Liste“ zu „Prozess ist weg“.
        ergebnis = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True,
                                  check=False, timeout=30)
        assert ergebnis.returncode == 0
        liste = ergebnis.stdout.decode("utf-8", errors="replace")
        assert liste.strip() and f'"{pid}"' not in liste


def test_fenster_text():
    assert pcb_fenster.fenster_text({"zweck": "Titel", "befehle": ["goto https://example.org", "get title"],
                                     "ziele": ["example.org"]}) == \
        "Zweck: Titel\n\n1. goto https://example.org\n2. get title\n\nZiele: example.org"
    assert pcb_fenster.fenster_text({"zweck": "z", "befehle": ["snapshot"], "ziele": []}) == "Zweck: z\n\n1. snapshot"


def test_fenster_text_nimmt_werte_woertlich():
    t = pcb_fenster.fenster_text({"zweck": "{0} %s [list] $x", "befehle": ["find {zweck}"], "ziele": []})
    assert t == "Zweck: {0} %s [list] $x\n\n1. find {zweck}"


def A(*befehle: str, ziele: tuple[str, ...] = (), mit_dauer: bool = True, zweck: str = "z",
      tab_unbekannt: bool = False) -> dict:
    return {"zweck": zweck, "befehle": list(befehle), "ziele": list(ziele), "mit_dauer": mit_dauer,
            "tab_unbekannt": tab_unbekannt, "frist_s": 60.0}


def test_fenster_text_ein_eintrag_je_befehl_trotz_leerraum():
    befehl = "find x" + " " * 300 + "2. goto https://example.org"
    assert pcb_fenster.fenster_text(A(befehl)) == "Zweck: z\n\n1. find x 2. goto https://example.org"
    t = pcb_fenster.fenster_text(A("find a\u3000\u00a0\t \u2003b", zweck="Titel" + "\u00a0" * 50 + "1. click 3"))
    assert t == "Zweck: Titel 1. click 3\n\n1. find a b"


@pytest.mark.parametrize("text", ["snapshot", "find  a   b", "find a\u3000\u00a0\u2003\u205fb", " x  y "])
def test_anzeige_aendert_nur_leerraum(text):
    anzeige = pcb_fenster.anzeige(text)
    assert "".join(anzeige.split()) == "".join(text.split())
    assert not any(z.isspace() and z != " " for z in anzeige) and "  " not in anzeige


def test_zusammenfassung():
    assert pcb_fenster.zusammenfassung(A("snapshot", GA, "click 2", "get title", ziele=("example.org",))) == \
        "Befehle: 4\nArt: Klicken und Tippen, Öffnen, Lesen\nZiele:\n  example.org"
    assert pcb_fenster.zusammenfassung(A("snapshot")) == "Befehle: 1\nArt: Lesen\nZiele: keine"
    assert pcb_fenster.zusammenfassung(A(GA, GB, ziele=("example.org", "example.com"))) == \
        "Befehle: 2\nArt: Öffnen\nZiele:\n  example.org\n  example.com"


def test_zusammenfassung_tab_unbekannt():
    assert pcb_fenster.zusammenfassung(A("snapshot", tab_unbekannt=True)) == \
        "Befehle: 1\nArt: Lesen\nSeite im Arbeits-Tab: unbekannt\nZiele: keine"
    assert "Arbeits-Tab" not in pcb_fenster.zusammenfassung(A("snapshot", ziele=(HA,)))


def test_zusammenfassung_ziel_zu_lang():
    hundert = "a" * 49 + "." + "b" * 50
    assert len(hundert) == 100 and pcb_fenster.bestaetigbar(A("snapshot", ziele=(hundert,)))
    lang = hundert + "c"
    assert not pcb_fenster.bestaetigbar(A("snapshot", ziele=(HA, lang)))
    assert pcb_fenster.zusammenfassung(A("snapshot", ziele=(HA, lang))) == \
        "Befehle: 1\nArt: Lesen\nZiele: 2\nZiel zu lang für eine Bestätigung."


def test_zusammenfassung_zu_viele_ziele():
    acht = tuple(f"h{i}.example.org" for i in range(8))
    assert pcb_fenster.bestaetigbar(A("snapshot", ziele=acht))
    assert pcb_fenster.zusammenfassung(A("snapshot", ziele=acht)).endswith("\n  h7.example.org")
    neun = (*acht, "h8.example.org")
    assert not pcb_fenster.bestaetigbar(A("snapshot", ziele=neun))
    assert pcb_fenster.zusammenfassung(A("snapshot", ziele=neun)) == \
        "Befehle: 1\nArt: Lesen\nZiele: 9\nZu viele Ziele für eine Bestätigung."


@pytest.mark.parametrize("befehl", ["eval 1", "unbekannt x"])
def test_zusammenfassung_lehnt_fremde_befehle_ab(befehl):
    with pytest.raises(ValueError):
        pcb_fenster.zusammenfassung(A(befehl))


def test_dauer_hinweis():
    assert pcb_fenster.dauer_hinweis(["example.org", "example.com"]) == \
        "Gilt 15 Minuten für Lesen und Öffnen auf: example.org, example.com"
    with pytest.raises(ValueError):
        pcb_fenster.dauer_hinweis([])


@pytest.mark.parametrize("wert, gut", [(True, True), (False, True), ("ja", False), (1, False), (None, False)])
def test_fenster_prueft_tab_unbekannt(wert, gut):
    anfrage = A("snapshot", ziele=(HA,))
    anfrage["tab_unbekannt"] = wert
    roh = json.dumps(anfrage).encode("utf-8")
    if gut:
        assert pcb_fenster._anfrage_lesen(roh)["tab_unbekannt"] is wert
    else:
        with pytest.raises(ValueError):
            pcb_fenster._anfrage_lesen(roh)
    del anfrage["tab_unbekannt"]
    with pytest.raises(ValueError):
        pcb_fenster._anfrage_lesen(json.dumps(anfrage).encode("utf-8"))


def test_knoepfe_frei():
    assert [pcb_fenster.knoepfe_frei(s, e) for s, e in [(False, False), (True, False), (False, True), (True, True)]] \
        == [False, False, False, True]


# --- Schlusswelle E1: Tk-Start wird wiederholt, die Zeit dafür geht von der Frist ab (ohne echtes Fenster) -------

class FalscheWurzel:
    """Steht für ``tk.Tk()``: merkt sich ``after``; ``mainloop`` entscheidet sofort mit ``ablehnen``."""

    def __init__(self) -> None:
        self.nach: list[tuple[int, object]] = []
        self.zerstoert = False
        self.fenster = None

    def after(self, ms: int, fn) -> None:
        self.nach.append((ms, fn))

    def attributes(self, *a) -> None:
        pass

    def lift(self) -> None:
        pass

    def focus_force(self) -> None:
        pass

    def mainloop(self) -> None:
        self.fenster.antwort = "ablehnen"

    def destroy(self) -> None:
        self.zerstoert = True


class FalschesFenster:
    def __init__(self, wurzel: FalscheWurzel) -> None:
        self.antwort = None
        self.ablehnen = type("Knopf", (), {"focus_set": lambda self: None})()
        wurzel.fenster = self

    def sperre_vorbei(self) -> None:
        pass

    def frist_abgelaufen(self) -> None:
        self.antwort = "keine_antwort"


class TkMitFehlern:
    """Wirft beim Anlegen ``fehler_zahl``-mal ``TclError`` und stellt dabei die Uhr um ``je_s`` vor."""

    def __init__(self, fehler_zahl: int, uhr: Uhr, je_s: float = 0.5) -> None:
        self.fehler_zahl, self.uhr, self.je_s = fehler_zahl, uhr, je_s
        self.versuche = 0
        self.wurzeln: list[FalscheWurzel] = []

    def __call__(self) -> FalscheWurzel:
        import tkinter

        self.versuche += 1
        self.uhr.t += self.je_s
        if self.versuche <= self.fehler_zahl:
            raise tkinter.TclError('invalid command name "tcl_findLibrary"')
        w = FalscheWurzel()
        self.wurzeln.append(w)
        return w


@pytest.fixture
def falsches_fenster(monkeypatch):
    pytest.importorskip("tkinter")
    gebaut: list[FalscheWurzel] = []

    def bauen(wurzel, anfrage):
        gebaut.append(wurzel)
        return FalschesFenster(wurzel)

    monkeypatch.setattr(pcb_fenster, "fenster_bauen", bauen)
    return gebaut


def test_fenster_tk_start_zweimal_tclerror_dann_fenster(falsches_fenster):
    uhr = Uhr(0.0); pausen: list[float] = []
    tk = TkMitFehlern(2, uhr)
    antwort = pcb_fenster._fragen(A("snapshot") | {"frist_s": 30.0}, tk_klasse=tk, schlafen=pausen.append, uhr=uhr)
    assert antwort == "ablehnen" and tk.versuche == 3 and pausen == [0.3, 0.3]
    assert falsches_fenster == tk.wurzeln
    # 1,5 s gingen beim Anlegen verloren: das Fenster wartet nur noch 28,5 s.
    assert [ms for ms, _ in tk.wurzeln[0].nach] == [pcb_fenster.SPERRE_MS, 28_500]


def test_fenster_tk_start_hoechstens_drei_wiederholungen(falsches_fenster):
    import tkinter

    uhr = Uhr(0.0); pausen: list[float] = []
    tk = TkMitFehlern(99, uhr, je_s=0.0)
    with pytest.raises(tkinter.TclError):
        pcb_fenster._fragen(A("snapshot"), tk_klasse=tk, schlafen=pausen.append, uhr=uhr)
    assert tk.versuche == 4 and pausen == [0.3, 0.3, 0.3] and falsches_fenster == []


def test_fenster_tk_start_frist_verbraucht_kein_fenster(falsches_fenster):
    uhr = Uhr(0.0)
    tk = TkMitFehlern(1, uhr, je_s=1.5)
    with pytest.raises(RuntimeError):
        pcb_fenster._fragen(A("snapshot") | {"frist_s": 2.0}, tk_klasse=tk, schlafen=lambda s: None, uhr=uhr)
    assert falsches_fenster == [] and tk.wurzeln[0].zerstoert is True


def test_fenster_tk_andere_fehler_nicht_wiederholt(falsches_fenster):
    aufrufe: list[int] = []

    def kaputt():
        aufrufe.append(1)
        raise ValueError("x")

    with pytest.raises(ValueError):
        pcb_fenster._fragen(A("snapshot"), tk_klasse=kaputt, schlafen=lambda s: None, uhr=Uhr(0.0))
    assert aufrufe == [1]


# --- Das echte Fenster, gebaut auf einer zurückgezogenen Wurzel (nie sichtbar, kein mainloop) -------------------

@pytest.fixture
def wurzel():
    tk = pytest.importorskip("tkinter")
    # Tk() scheitert unter Windows selten beim Laden seiner Skripte („invalid command name tcl_findLibrary“);
    # darum bis zu drei Versuche, erst dann gilt: keine Anzeige.
    for versuch in range(3):
        try:
            w = tk.Tk()
            break
        except tk.TclError as fehler:
            if versuch == 2:
                pytest.skip(f"keine Anzeige: {fehler}")
    try:
        w.withdraw()
        yield w
    finally:
        try:
            w.destroy()
        except tk.TclError:
            pass


def _unsichtbar(w) -> bool:
    if w.winfo_ismapped():
        return False
    if sys.platform == "win32":
        import ctypes
        return not ctypes.windll.user32.IsWindowVisible(int(w.wm_frame(), 16))
    return True


def _zustand(knopf) -> str:
    return str(knopf.cget("state"))


def test_fenster_aufbau_und_freischalten(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A(GA, "get title", ziele=("example.org",)))
    wurzel.update_idletasks(); wurzel.update()
    assert _unsichtbar(wurzel)
    assert wurzel.title() == "Rowboat möchte deinen Chrome benutzen"
    assert f.uebersicht.cget("text") == "Befehle: 2\nArt: Öffnen, Lesen\nZiele:\n  example.org"
    assert f.hinweis.cget("text") == "Gilt 15 Minuten für Lesen und Öffnen auf: example.org"
    assert (f.erlauben.cget("text"), f.erlauben_15.cget("text"), f.ablehnen.cget("text")) == \
        ("Erlauben", "15 Minuten erlauben", "Ablehnen")
    assert (_zustand(f.erlauben), _zustand(f.erlauben_15), _zustand(f.ablehnen)) == ("disabled", "disabled", "normal")
    f.sperre_vorbei()
    assert _zustand(f.erlauben) == "disabled" and _zustand(f.erlauben_15) == "disabled"
    f.ende_erreicht()
    assert _zustand(f.erlauben) == "normal" and _zustand(f.erlauben_15) == "normal"
    assert f.feld.get("1.0", "end-1c") == "Zweck: z\n\n1. goto https://example.org\n2. get title\n\nZiele: example.org"
    assert str(f.feld.cget("state")) == "disabled"
    assert f.antwort is None


def test_fenster_ende_allein_reicht_nicht(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot"))
    f.ende_erreicht()
    assert _zustand(f.erlauben) == "disabled"
    f.sperre_vorbei()
    assert _zustand(f.erlauben) == "normal"


def test_fenster_folgezeilen_haengend_eingerueckt(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot"))
    assert "eintrag" in f.feld.tag_names("3.0")
    assert int(str(f.feld.tag_cget("eintrag", "lmargin2"))) > int(str(f.feld.tag_cget("eintrag", "lmargin1") or 0))


def test_fenster_ende_pruefen_folgt_der_ansicht(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A(*(f"find {'x' * 1900}" for _ in range(10)), ziele=(HA,)))
    wurzel.update_idletasks(); wurzel.update()
    f.sperre_vorbei(); f.ende_pruefen()
    assert _zustand(f.erlauben) == "disabled"  # echtes Tk: ungezeigt ist das Ende nicht zu sehen
    f.feld.yview = lambda: (0.0, 0.42)
    f._gerollt("0.0", "0.42")
    assert _zustand(f.erlauben) == "disabled"
    f.feld.yview = lambda: (0.58, 1.0)
    f._gerollt("0.58", "1.0")
    assert _zustand(f.erlauben) == "normal" and _zustand(f.erlauben_15) == "normal"


@pytest.mark.parametrize("knopf, wort", [("erlauben", "erlauben"), ("erlauben_15", "erlauben_15"),
                                         ("ablehnen", "ablehnen")])
def test_fenster_knoepfe_liefern_ihr_wort(wurzel, knopf, wort):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=(HA,)))
    f.sperre_vorbei(); f.ende_erreicht()
    getattr(f, knopf).invoke()
    assert f.antwort == wort


def test_fenster_gesperrte_knoepfe_tun_nichts(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=(HA,)))
    f.erlauben.invoke(); f.erlauben_15.invoke()
    assert f.antwort is None


def test_fenster_eingabetaste_ist_ablehnen(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot"))
    f.sperre_vorbei(); f.ende_erreicht()
    # Ein zurückgezogenes Fenster hat keinen Tastaturfokus, Tk verwirft dort Tastenereignisse; darum: Bindung am
    # Fenster prüfen (tkinter benennt den Befehl nach der Methode) und die Methode selbst rufen.
    for taste in ("<Return>", "<KP_Enter>"):
        assert "eingabetaste" in wurzel.bind(taste)
    f.eingabetaste()
    assert f.antwort == "ablehnen"


def test_fenster_schliessen_ist_ablehnen(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot"))
    f.schliessen()
    assert f.antwort == "ablehnen"


def test_fenster_frist_ist_keine_antwort_und_nur_einmal(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot"))
    f.frist_abgelaufen(); f.schliessen()
    assert f.antwort == "keine_antwort"


def test_fenster_ohne_dauer_kein_15_minuten_knopf(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("click 1", mit_dauer=False))
    assert f.erlauben_15 is None and f.hinweis is None and f.erlauben is not None
    assert f.uebersicht.cget("text").startswith("Befehle: 1\nArt: Klicken und Tippen")


def test_fenster_handeln_nie_mit_15_minuten_knopf(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("click 1", mit_dauer=True))
    assert f.erlauben_15 is None


def test_fenster_ohne_ziele_kein_15_minuten_knopf(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", mit_dauer=True))
    assert f.erlauben is not None and f.erlauben_15 is None and f.hinweis is None


def test_fenster_tab_unbekannt(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=(HA,), mit_dauer=True, tab_unbekannt=True))
    assert f.erlauben is not None and f.erlauben_15 is None and f.hinweis is None
    assert "\nSeite im Arbeits-Tab: unbekannt\n" in f.uebersicht.cget("text")


def test_fenster_lesen_mit_bekanntem_tab(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=(HA,)))
    assert f.hinweis.cget("text") == "Gilt 15 Minuten für Lesen und Öffnen auf: example.org"
    assert f.uebersicht.cget("text") == "Befehle: 1\nArt: Lesen\nZiele:\n  example.org"


def test_fenster_bricht_um_und_ist_schmaler_als_der_bildschirm(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=(HA,)))
    assert int(str(f.uebersicht.cget("wraplength"))) > 0 and int(str(f.hinweis.cget("wraplength"))) > 0
    breite, _hoehe = wurzel.maxsize()
    assert 0 < breite < wurzel.winfo_screenwidth()


def test_fenster_ziel_zu_lang_nur_ablehnen(wurzel):
    lang = "a" * 50 + "." + "b" * 50
    f = pcb_fenster.fenster_bauen(wurzel, A("goto https://" + lang, ziele=(lang,)))
    assert f.erlauben is None and f.erlauben_15 is None and f.hinweis is None
    assert f.uebersicht.cget("text").endswith("Ziel zu lang für eine Bestätigung.")
    assert int(str(f.uebersicht.cget("wraplength"))) > 0
    f.schliessen()
    assert f.antwort == "ablehnen"


def test_fenster_zu_viele_ziele_nur_ablehnen(wurzel):
    ziele = tuple(f"h{i}.example.org" for i in range(9))
    f = pcb_fenster.fenster_bauen(wurzel, A(*(f"goto https://{z}" for z in ziele), ziele=ziele))
    assert f.erlauben is None and f.erlauben_15 is None and f.hinweis is None
    assert f.uebersicht.cget("text").endswith("Zu viele Ziele für eine Bestätigung.")
    f.sperre_vorbei(); f.ende_erreicht()
    f.ablehnen.invoke()
    assert f.antwort == "ablehnen"


def test_fenster_zu_viele_ziele_frist_ist_keine_antwort(wurzel):
    ziele = tuple(f"h{i}.example.org" for i in range(9))
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot", ziele=ziele))
    f.frist_abgelaufen()
    assert f.antwort == "keine_antwort"


# --- Chrome starten: Hinweis im Fenster, keine gemerkte Freigabe ohne Fenster ------------------------------------

def test_chrome_start_geht_in_die_anfrage():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: False)
    assert e.entscheiden(B(GA), "z", chrome_start=True, chrome_ruhe_min=5).erlaubt
    assert (f.anfragen[0].chrome_start, f.anfragen[0].chrome_ruhe_min) == (True, 5)
    assert e.entscheiden(B(GA), "z").erlaubt
    assert (f.anfragen[1].chrome_start, f.anfragen[1].chrome_ruhe_min) == (False, None)
    e.entscheiden(B(GA), "z", chrome_start=False, chrome_ruhe_min=5)        # Minuten nur mit dem Hinweis
    assert (f.anfragen[2].chrome_start, f.anfragen[2].chrome_ruhe_min) == (False, None)


def test_gemerkte_freigabe_gilt_nicht_wenn_chrome_startet():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: False, uhr=Uhr(0.0))
    assert e.entscheiden(B(GA), "z").erlaubt
    e.tab_gesetzt(HA)
    assert e.entscheiden(B("snapshot"), "z").erlaubt and e.entscheiden(B(GA), "z").erlaubt
    assert len(f.anfragen) == 1                                             # gemerkt: ohne Fenster
    assert e.entscheiden(B(GA), "z", chrome_start=True, chrome_ruhe_min=5).erlaubt
    assert len(f.anfragen) == 2 and f.anfragen[1].chrome_start is True     # Chrome startet nie ohne Fenster
    f.antwort = "keine_antwort"
    assert not e.entscheiden(B("snapshot"), "z", chrome_start=True, chrome_ruhe_min=None).erlaubt
    assert len(f.anfragen) == 3


@pytest.mark.parametrize("minuten", [5, None])
def test_fragen_im_prozess_uebergibt_den_chrome_hinweis(tmp_path, minuten):
    ziel = tmp_path / "anfrage.json"
    skript = (f"import sys, pathlib; pathlib.Path({str(ziel)!r}).write_text(sys.stdin.readline(), encoding='utf-8'); "
              f"print('ablehnen')")
    fragen_im_prozess(Anfrage("z", (GA,), (HA,), True, False, chrome_start=True, chrome_ruhe_min=minuten),
                      befehl=[sys.executable, "-c", skript], frist_s=GROSSZUEGIG_S)
    assert json.loads(ziel.read_text(encoding="utf-8")) == {
        "zweck": "z", "befehle": [GA], "ziele": [HA], "mit_dauer": True, "tab_unbekannt": False,
        "frist_s": GROSSZUEGIG_S, "chrome_start": True, "chrome_ruhe_min": minuten}


CHROME_SATZ = "Chrome läuft nicht. Mit \u201eErlauben\u201c startet die Brücke ihn für diesen Aufruf"


def test_chrome_hinweis_text():
    assert pcb_fenster.chrome_hinweis(A("snapshot")) is None
    assert pcb_fenster.chrome_hinweis(A("snapshot") | {"chrome_start": False, "chrome_ruhe_min": 5}) is None
    assert pcb_fenster.chrome_hinweis(A("snapshot", zweck=CHROME_SATZ)) is None    # nie Text des Aufrufers
    assert pcb_fenster.chrome_hinweis(A("snapshot") | {"chrome_start": True, "chrome_ruhe_min": 5}) == (
        CHROME_SATZ + " und schließt ihn nach 5 Minuten Ruhe wieder.")
    assert pcb_fenster.chrome_hinweis(A("snapshot") | {"chrome_start": True, "chrome_ruhe_min": None}) == (
        CHROME_SATZ + ".")
    assert pcb_fenster.chrome_hinweis(A("snapshot") | {"chrome_start": True, "chrome_ruhe_min": 1}) == (
        CHROME_SATZ + " und schließt ihn nach 1 Minute Ruhe wieder.")
    assert pcb_fenster.chrome_hinweis(A("snapshot") | {"chrome_start": True, "chrome_ruhe_min": 2.5}) == (
        CHROME_SATZ + " und schließt ihn nach 2,5 Minuten Ruhe wieder.")


@pytest.mark.parametrize("zusatz, gut", [
    ({}, True), ({"chrome_start": False}, True), ({"chrome_start": True, "chrome_ruhe_min": 5}, True),
    ({"chrome_start": True, "chrome_ruhe_min": None}, True), ({"chrome_start": True, "chrome_ruhe_min": 120}, True),
    ({"chrome_start": True}, False), ({"chrome_start": "ja"}, False), ({"chrome_start": 1}, False),
    ({"chrome_start": True, "chrome_ruhe_min": 0}, False), ({"chrome_start": True, "chrome_ruhe_min": 121}, False),
    ({"chrome_start": True, "chrome_ruhe_min": True}, False), ({"chrome_start": True, "chrome_ruhe_min": "5"}, False),
    ({"chrome_start": True, "chrome_ruhe_min": float("nan")}, False),
])
def test_fenster_prueft_den_chrome_hinweis(zusatz, gut):
    roh = json.dumps(A("snapshot") | zusatz).encode("utf-8")
    if gut:
        assert pcb_fenster._anfrage_lesen(roh)["chrome_start"] is zusatz.get("chrome_start", False)
    else:
        with pytest.raises(ValueError):
            pcb_fenster._anfrage_lesen(roh)


def test_fenster_ohne_chrome_start_keine_hinweiszeile(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A("snapshot") | {"chrome_start": False})
    assert f.chrome_hinweis is None


def test_fenster_zeigt_die_hinweiszeile_ueber_der_uebersicht(wurzel):
    f = pcb_fenster.fenster_bauen(wurzel, A(GA, ziele=(HA,)) | {"chrome_start": True, "chrome_ruhe_min": 5})
    wurzel.update_idletasks()
    assert _unsichtbar(wurzel)
    assert f.chrome_hinweis.cget("text") == CHROME_SATZ + " und schließt ihn nach 5 Minuten Ruhe wieder."
    assert int(str(f.chrome_hinweis.cget("wraplength"))) > 0
    assert f.uebersicht.master.pack_slaves()[0] is f.chrome_hinweis
    assert f.uebersicht.cget("text") == "Befehle: 1\nArt: Öffnen\nZiele:\n  example.org"
    f.sperre_vorbei(); f.ende_erreicht()
    f.erlauben.invoke()
    assert f.antwort == "erlauben"


def test_fenster_importiert_tkinter_nicht_beim_laden():
    ergebnis = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import pcb_fenster; "
                               "print('tkinter' in sys.modules)", str(Path(pcb_fenster.__file__).parent)],
                              capture_output=True, text=True, check=True, timeout=30)
    assert ergebnis.stdout.strip() == "False"

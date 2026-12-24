"""Aufgabenbuch: Zwei Dienste schreiben in denselben Ordner, und es beginnt nie mehr als eine Aufgabe zugleich.

Die Kindprozesse hier laden nur das Aufgabenbuch und schreiben nur in den Ordner des Tests.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.desktop import aufgaben

WURZEL = Path(__file__).resolve().parents[3]
# Der Starter der virtuellen Umgebung wäre ein eigener Prozess; beendet werden soll der, der die Sperre hält.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
BEGINNT_GERADE = "aufgabe_laeuft: gerade beginnt eine andere Aufgabe"
MITTAG = datetime(2026, 3, 4, 12, 0, 0).timestamp()

# So lädt der Werkzeug-Dienst das Aufgabenbuch, und so der Sprachdienst.
FLACH = f"import sys; sys.path.insert(0, {str(WURZEL / 'spaces' / 'desktop')!r}); import aufgaben\n"
PAKET = f"import sys; sys.path.insert(0, {str(WURZEL)!r}); from spaces.desktop import aufgaben\n"

# Beginnt je Zeile auf stdin eine Aufgabe. Die Pause zwischen Prüfen und Schreiben macht den Wettlauf sicher.
BEGINNER = """
import json, time
schreiben = aufgaben._schreiben
def langsam(pfad, aufgabe):
    time.sleep(0.2)
    schreiben(pfad, aufgabe)
aufgaben._schreiben = langsam
print("bereit", flush=True)
for _ in sys.stdin:
    try:
        print(json.dumps({"id": aufgaben.beginnen("Probe", trocken=True)["id"]}), flush=True)
    except aufgaben.AufgabenFehler as exc:
        print(json.dumps({"fehler": str(exc)}), flush=True)
"""

# Bleibt mitten im Anlegen stehen und hält dabei die Sperre, bis der Test ihn beendet.
HALTER = """
def stehenbleiben(pfad, aufgabe):
    print("haelt", flush=True)
    sys.stdin.read()
    raise SystemExit
aufgaben._schreiben = stehenbleiben
aufgaben.beginnen("Halter", trocken=True)
"""


@pytest.fixture
def env(tmp_path):
    return {"VIBEMIND_DESKTOP_AUFGABEN_DIR": str(tmp_path / "buch")}


@pytest.fixture
def kind(env):
    """Startet Kindprozesse mit fast leerer Umgebung und beendet sie am Ende, auch wenn der Test scheitert."""
    gestartet = []

    def starte(code: str, erste_zeile: str) -> subprocess.Popen:
        umgebung = {**env, **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}}
        prozess = subprocess.Popen([PYTHON, "-B", "-c", code], env=umgebung, text=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        wecker = threading.Timer(60, prozess.kill)  # ein hängendes Kind hält den Lauf nicht auf
        wecker.start()
        gestartet.append((prozess, wecker))
        assert prozess.stdout.readline().strip() == erste_zeile
        return prozess

    yield starte
    for prozess, wecker in gestartet:
        wecker.cancel()
        prozess.kill()
        prozess.wait(10)
        prozess.stdout.close()
        try:
            prozess.stdin.close()
        except OSError:
            pass


class GestellteUhr:
    """Steht für ``time`` im Aufgabenbuch: Schlafen kostet nichts und wird mitgeschrieben."""

    def __init__(self, beim_schlafen=lambda: None) -> None:
        self.jetzt, self.geschlafen, self.beim_schlafen = 100.0, [], beim_schlafen
        self.time, self.localtime, self.strftime = time.time, time.localtime, time.strftime

    def monotonic(self) -> float:
        return self.jetzt

    def sleep(self, sekunden: float) -> None:
        self.geschlafen.append(sekunden)
        self.jetzt += sekunden
        self.beim_schlafen()


@pytest.fixture
def uhr(monkeypatch):
    uhr = GestellteUhr()
    monkeypatch.setattr(aufgaben, "time", uhr)
    return uhr


@pytest.fixture
def zufall(monkeypatch):
    """Gibt den Zufallsteil der nächsten Kennungen vor."""
    teile = []
    monkeypatch.setattr(aufgaben, "uuid", SimpleNamespace(uuid4=lambda: SimpleNamespace(hex=teile.pop(0) * 32)))
    return teile


def buch(env) -> list[str]:
    return sorted(p.stem for p in aufgaben.ordner(env).glob("dt-*.json"))


def fertig(aufgabe, env) -> None:
    aufgaben.beenden(aufgabe["id"], zustand="fertig", ergebnis="", env=env)


# --- Nur einer beginnt ---------------------------------------------------------------------


def test_von_zwei_prozessen_beginnt_nur_einer(env, kind):
    beide = [kind(FLACH + BEGINNER, "bereit"), kind(PAKET + BEGINNER, "bereit")]
    begonnen = []
    for _ in range(10):
        for prozess in beide:
            prozess.stdin.write("los\n")
            prozess.stdin.flush()
        antworten = [json.loads(prozess.stdout.readline()) for prozess in beide]
        kennungen = [a["id"] for a in antworten if "id" in a]
        fehler = [a["fehler"] for a in antworten if "fehler" in a]
        assert len(kennungen) == 1 and fehler[0].startswith("aufgabe_laeuft: "), antworten
        assert aufgaben.letzte(env)["id"] == kennungen[0]
        begonnen += kennungen
        aufgaben.beenden(kennungen[0], zustand="fertig", ergebnis="", env=env)
    assert buch(env) == begonnen


def test_von_zwei_faeden_eines_prozesses_beginnt_nur_einer(env, monkeypatch):
    """Der erste schreibt erst, wenn der zweite an der Sperre steht. Ohne Sperre stünde auch der schon beim Schreiben:
    Es wären zwei."""
    schreiben, sperren, antworten = aufgaben._schreiben, aufgaben._sperren, []
    zusammen, beide_da, schreibende = threading.Barrier(2), threading.Event(), []

    def schreibe(pfad, aufgabe):
        schreibende.append(pfad)
        if len(schreibende) == 2:
            beide_da.set()
        assert beide_da.wait(5)
        schreiben(pfad, aufgabe)

    def sperre(fd):
        try:
            sperren(fd)
        except OSError:
            beide_da.set()
            raise

    def beginne():
        zusammen.wait(5)
        try:
            antworten.append(aufgaben.beginnen("Probe", trocken=True, env=env)["id"])
        except aufgaben.AufgabenFehler as exc:
            antworten.append(str(exc))

    monkeypatch.setattr(aufgaben, "_schreiben", schreibe)
    monkeypatch.setattr(aufgaben, "_sperren", sperre)
    faeden = [threading.Thread(target=beginne) for _ in range(2)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(10)
    (kennung,) = buch(env)
    assert sorted(antworten) == [f"aufgabe_laeuft: {kennung} ist noch nicht abgeschlossen", kennung]


def test_eine_gehaltene_sperre_meldet_aufgabe_laeuft(env, kind, uhr):
    kind(FLACH + HALTER, "haelt")
    with pytest.raises(aufgaben.AufgabenFehler) as fehler:
        aufgaben.beginnen("Probe", trocken=True, env=env)
    assert str(fehler.value) == BEGINNT_GERADE
    assert set(uhr.geschlafen) == {0.05} and len(uhr.geschlafen) in (39, 40)  # höchstens 2 s
    assert buch(env) == []


def test_ein_toter_halter_haelt_nichts_auf(env, kind, uhr):
    halter = kind(FLACH + HALTER, "haelt")
    with pytest.raises(aufgaben.AufgabenFehler):
        aufgaben.beginnen("Probe", trocken=True, env=env)
    halter.kill()
    halter.wait(10)
    aufgabe = aufgaben.beginnen("Probe", trocken=True, env=env)
    assert buch(env) == [aufgabe["id"]]
    assert (aufgaben.ordner(env) / "beginnen.sperre").is_file()  # die Datei bleibt, die Sperre nicht


def test_wer_wartet_beginnt_sobald_die_sperre_frei_ist(env, kind, uhr):
    halter = kind(FLACH + HALTER, "haelt")

    def beenden():
        halter.kill()
        halter.wait(10)

    uhr.beim_schlafen = beenden
    assert aufgaben.beginnen("Probe", trocken=True, env=env)["zustand"] == "laeuft"
    assert 1 <= len(uhr.geschlafen) < 40


def test_auch_ein_abgelehnter_beginn_gibt_die_sperre_frei(env, uhr):
    erste = aufgaben.beginnen("Eins", trocken=True, env=env)
    with pytest.raises(aufgaben.AufgabenFehler, match=f"aufgabe_laeuft: {erste['id']} ist noch nicht abgeschlossen"):
        aufgaben.beginnen("Zwei", trocken=True, env=env)
    fertig(erste, env)
    aufgaben.beginnen("Drei", trocken=True, env=env)
    assert uhr.geschlafen == []


def test_schritte_lesen_und_beenden_warten_nicht_auf_die_sperre(env, kind, uhr):
    offen = aufgaben.beginnen("Probe", trocken=True, env=env)
    fertig(offen, env)
    kind(FLACH + HALTER, "haelt")
    pfad = aufgaben.ordner(env) / f"{offen['id']}.json"
    pfad.write_text(json.dumps(offen), encoding="utf-8")  # wieder offen, während ein anderer die Sperre hält
    aufgaben.hingesehen(env)
    _, schritt = aufgaben.schritt_beginnen(offen["id"], art="click", angaben={}, env=env)
    aufgaben.schritt_abschliessen(offen["id"], schritt["nr"], ok=True, echt=False, meldung="", dauer_ms=1, env=env)
    fertig(offen, env)
    assert aufgaben.letzte(env)["zustand"] == "fertig" and uhr.geschlafen == []


# --- Was vorgeht und was kein "aufgabe_laeuft" ist -----------------------------------------


def test_not_aus_geht_vor(env, kind, uhr):
    kind(FLACH + HALTER, "haelt")
    (aufgaben.ordner(env) / "STOP").touch()
    with pytest.raises(aufgaben.AufgabenFehler) as fehler:
        aufgaben.beginnen("Probe", trocken=True, env=env)
    assert str(fehler.value) == aufgaben.NOT_AUS
    with pytest.raises(aufgaben.AufgabenFehler, match="eingabe_ungueltig"):
        aufgaben.beginnen("  ", trocken=True, env=env)
    assert uhr.geschlafen == [] and buch(env) == []


def test_not_aus_waehrend_des_wartens_haelt_den_beginn_auf(env, kind, uhr):
    halter = kind(FLACH + HALTER, "haelt")

    def stopp_und_freigabe():
        (aufgaben.ordner(env) / "STOP").touch()
        halter.kill()
        halter.wait(10)

    uhr.beim_schlafen = stopp_und_freigabe
    with pytest.raises(aufgaben.AufgabenFehler) as fehler:
        aufgaben.beginnen("Probe", trocken=True, env=env)
    assert str(fehler.value) == aufgaben.NOT_AUS and buch(env) == []


def test_ein_unbrauchbarer_ordner_ist_ein_schreibfehler(env, uhr):
    aufgaben.ordner(env).write_text("", encoding="utf-8")  # eine Datei, wo der Ordner sein müsste
    with pytest.raises(FileExistsError):
        aufgaben.beginnen("Probe", trocken=True, env=env)
    assert uhr.geschlafen == []


def test_eine_sperrdatei_die_nicht_aufgeht_ist_ein_schreibfehler(env, uhr):
    (aufgaben.ordner(env) / "beginnen.sperre").mkdir(parents=True)
    with pytest.raises(OSError):
        aufgaben.beginnen("Probe", trocken=True, env=env)
    assert uhr.geschlafen == [] and buch(env) == []


# --- Reihenfolge der Kennungen -------------------------------------------------------------


def test_zwei_in_einer_sekunde_bleiben_in_reihenfolge(env, monkeypatch, zufall):
    monkeypatch.setattr(aufgaben, "_jetzt", lambda: MITTAG)
    zufall += ["f", "0", "0"]
    for sekunde in ("120000-ffffff", "120001-000000", "120002-000000"):
        aufgabe = aufgaben.beginnen("Probe", trocken=True, env=env)
        assert aufgabe["id"] == f"dt-20260304-{sekunde}" and aufgabe["begonnen"] == MITTAG
        assert aufgaben.letzte(env)["id"] == aufgabe["id"]
        fertig(aufgabe, env)


def test_die_verschobene_kennung_geht_ueber_mitternacht(env, monkeypatch, zufall):
    monkeypatch.setattr(aufgaben, "_jetzt", lambda: datetime(2026, 12, 31, 23, 59, 59).timestamp())
    zufall += ["f", "0"]
    fertig(aufgaben.beginnen("Eins", trocken=True, env=env), env)
    zweite = aufgaben.beginnen("Zwei", trocken=True, env=env)
    assert zweite["id"] == "dt-20270101-000000-000000" and aufgaben.ID_MUSTER.fullmatch(zweite["id"])
    assert aufgaben.letzte(env)["id"] == zweite["id"]


def test_die_zurueckgestellte_uhr_macht_die_neue_aufgabe_nicht_zur_alten(env, monkeypatch, uhr):
    """Ende der Sommerzeit: Die Ortszeit springt eine Stunde zurück, die echte Zeit läuft weiter."""
    echt = [MITTAG]
    monkeypatch.setattr(aufgaben, "_jetzt", lambda: echt[0])
    uhr.localtime = lambda sekunden: time.localtime(sekunden if sekunden == MITTAG else sekunden - 3600)
    fertig(aufgaben.beginnen("Eins", trocken=True, env=env), env)
    echt[0] += 5
    zweite = aufgaben.beginnen("Zwei", trocken=True, env=env)
    assert zweite["id"].startswith("dt-20260304-120001-") and zweite["begonnen"] == MITTAG + 5
    with pytest.raises(aufgaben.AufgabenFehler, match="aufgabe_laeuft"):  # vorher galt die alte, fertige als letzte
        aufgaben.beginnen("Drei", trocken=True, env=env)


def test_nach_einer_aelteren_aufgabe_traegt_die_kennung_die_echte_sekunde(env, monkeypatch):
    echt = [MITTAG]
    monkeypatch.setattr(aufgaben, "_jetzt", lambda: echt[0])
    fertig(aufgaben.beginnen("Eins", trocken=True, env=env), env)
    echt[0] += 1
    assert aufgaben.beginnen("Zwei", trocken=True, env=env)["id"].startswith("dt-20260304-120001-")

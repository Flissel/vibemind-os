"""Lauf und Stand der Video-Regie: Arbeitsordner, lauf.json, stand.json, Protokoll, Sperre, naechster Schritt."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from spaces.video.regie.werkzeuge import lauf as modul
from spaces.video.regie.werkzeuge.lauf import (ARBEIT_VAR, Abgelehnt, Auftragsdaten, Lauf, LaufFehler,
                                               arbeit_wurzel, sperre)
from spaces.video.tests.regie_werkzeug_hilfe import AUFTRAG, QUELLE_1, QUELLE_2, lauf_anlegen

REPO = Path(__file__).resolve().parents[3]
LEERER_STAND = {"version": 1, "halt": None, "konzept": None, "konzept_versuche": 0, "konzept_frei": False,
                "gliederung": None, "gliederung_versuche": 0, "szenen": [], "befunde": [], "bilder_pruefer": [],
                "aufrufe": {"regie": 0, "pruefer": 0}, "video": None}


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return lauf_anlegen(tmp_path, monkeypatch)


def _verknuepfen(link: Path, ziel: Path) -> None:
    """Symbolischer Link, fuer Ordner unter Windows eine Junction (braucht keine besonderen Rechte)."""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))
    else:
        link.symlink_to(ziel, target_is_directory=True)


def _zeilen(lauf: Lauf) -> list[dict]:
    datei = lauf.ordner / "protokoll.jsonl"
    if not datei.exists():
        return []
    return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]


def _szene(nr: int, **felder: Any) -> dict:
    return {"nr": nr, "stufe": "Kern", "kurz": "Satz", "bildart": "slide", "runde": 0, "versuche": 0, "text": None,
            "bisher": None, "wunsch": None, "clip": None, "bilder_gezeigt": 0} | felder


# --- Arbeitsordner und lauf.json ---------------------------------------------------------------


@pytest.mark.parametrize("wert", [None, "", "  ", "fehlt"])
def test_wurzel_fehlt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wert: str | None) -> None:
    if wert is None:
        monkeypatch.delenv(ARBEIT_VAR, raising=False)
    else:
        monkeypatch.setenv(ARBEIT_VAR, str(tmp_path / wert) if wert.strip() else wert)
    with pytest.raises(LaufFehler) as fehler:
        arbeit_wurzel()
    assert str(tmp_path) not in str(fehler.value)


def test_anlegen_und_laden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf_anlegen(tmp_path, monkeypatch)
    daten = Auftragsdaten(mandant="firma-a", **AUFTRAG, beschreibung="Zeile 1\nZeile 2", firma="Musterfirma",
                          skill="ruhig-erklaert", art="erklaerung", foliensatz="hell", auch_entwurf=True,
                          stimme="setup", bildweg="mcp", halt_nach_konzept=True, mischung=True, credits=100)
    neu = Lauf.anlegen(daten, jetzt=lambda: datetime(2026, 1, 2, 3, 4, 5))
    assert neu.ordner.parent == arbeit_wurzel() == (tmp_path / "arbeit").resolve()
    assert re.fullmatch(r"20260102-0304-[0-9a-f]{4}", neu.kennung)
    assert neu.ordner.name == neu.kennung
    geladen = Lauf.laden(neu.ordner)
    assert geladen.daten == neu.daten == daten
    assert geladen.kennung == neu.kennung
    assert geladen.stand() == LEERER_STAND


def test_alter_lauf_ohne_die_felder_der_mischung(lauf: Lauf) -> None:
    datei = lauf.ordner / "lauf.json"
    alt = {k: v for k, v in json.loads(datei.read_bytes()).items() if k not in ("mischung", "credits")}
    datei.write_text(json.dumps(alt), encoding="utf-8")
    geladen = Lauf.laden(lauf.ordner)
    assert geladen.daten == lauf.daten and (geladen.daten.mischung, geladen.daten.credits) == (False, 0)


def test_alter_lauf_ohne_das_feld_der_fachquellen(lauf: Lauf) -> None:
    datei = lauf.ordner / "lauf.json"
    roh = json.loads(datei.read_bytes())
    assert roh.pop("fachquellen") == []                 # ein neuer Lauf ohne Kennzeichen traegt es leer
    datei.write_text(json.dumps(roh), encoding="utf-8")
    assert Lauf.laden(lauf.ordner).daten == lauf.daten and lauf.daten.fachquellen == ()


def test_fachquellen_laden_als_tupel_in_ihrer_reihenfolge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, fachquellen=(QUELLE_2, QUELLE_1))
    assert json.loads((lauf.ordner / "lauf.json").read_bytes())["fachquellen"] == [QUELLE_2, QUELLE_1]
    geladen = Lauf.laden(lauf.ordner)
    assert geladen.daten.fachquellen == (QUELLE_2, QUELLE_1) and geladen.daten == lauf.daten
    assert geladen.stand() == LEERER_STAND


ZEHN = tuple(f"Fachquellen/teil-{nr}.md" for nr in range(10))


@pytest.mark.parametrize(("felder", "satz"), [
    ({"fachquellen": (QUELLE_1, QUELLE_2, QUELLE_1)}, "Die Fachquelle Fachquellen/leitfaden-1.md steht doppelt im "
                                                      "Auftrag."),
    ({"fachquellen": (*ZEHN, QUELLE_1)}, "Der Auftrag nennt 11 Fachquellen, erlaubt sind höchstens 10."),
    *(({"fachquellen": (QUELLE_1, name)}, "Die Fachquelle Nr. 2 im Auftrag hat keinen gültigen Namen, erwartet wird "
                                          "Fachquellen/<datei>.md oder .txt.")
      for name in ("Marke.md", "Fachquellen/../Marke.md", "Fachquellen/a/b.md", "Fachquellen/a.pdf", "", None, ["a"])),
    ({"fachquellen": QUELLE_1}, "Die Fachquellen müssen eine Liste sein."),
    ({"fachquellen": None}, "Die Fachquellen müssen eine Liste sein."),
    ({"fachquellen": (QUELLE_1,), "mandant": "allgemein"}, "Fachquellen gehören zu einer Marke, mit allgemein gibt es "
                                                           "keine."),
    ({"fachquellen": (QUELLE_1,), "konzept_pfad": "konzept.html", "thema": "", "zielgruppe": "", "minuten": None},
     "Fachquellen gehen nicht mit einem fertigen Konzept, es wäre eine zweite, ungeprüfte Quelle."),
])
def test_unpassende_fachquellen_haben_je_einen_satz(felder: dict, satz: str) -> None:
    with pytest.raises(LaufFehler) as fehler:
        Auftragsdaten(**({"mandant": "firma-a"} | AUFTRAG | felder))
    assert str(fehler.value) == satz


def test_zehn_fachquellen_sind_erlaubt() -> None:
    assert Auftragsdaten(mandant="firma-a", **AUFTRAG, fachquellen=ZEHN).fachquellen == ZEHN


BILD: dict[str, Any] = {"mandant": "firma-a", "thema": "Werkbank einrichten", "zielgruppe": "Lehrlinge",
                        "minuten": 3, "machart": "bild", "bestand": "C:/bestand"}


def test_alter_lauf_ohne_machart_laedt_als_folienfilm(lauf: Lauf) -> None:
    datei = lauf.ordner / "lauf.json"
    roh = json.loads(datei.read_bytes())
    assert [roh.pop(feld) for feld in ("machart", "bestand", "steuerung")] == ["folien", None, []]
    datei.write_text(json.dumps(roh), encoding="utf-8")
    geladen = Lauf.laden(lauf.ordner)
    assert (geladen.daten.machart, geladen.daten.bestand, geladen.daten.steuerung) == ("folien", None, ())
    assert geladen.daten == lauf.daten and geladen.stand() == LEERER_STAND


def test_bildfilm_hat_eigene_minuten() -> None:
    for minuten in (2, 4):
        assert Auftragsdaten(**BILD | {"minuten": minuten}).minuten == minuten
    for minuten in (1, 5, 3.0, True, None):
        with pytest.raises(LaufFehler, match="2 bis 4"):
            Auftragsdaten(**BILD | {"minuten": minuten})
    with pytest.raises(LaufFehler, match="3 bis 5"):
        Auftragsdaten(mandant="firma-a", thema="Werkbank einrichten", zielgruppe="Lehrlinge", minuten=2)


KONZEPT = {"konzept_pfad": "konzept.html", "thema": "", "zielgruppe": "", "minuten": None}
FOLIEN = {"machart": "folien", "bestand": None}


@pytest.mark.parametrize(("felder", "satz"), [
    *(({"machart": wert}, "Die Machart muss folien oder bild sein.") for wert in ("film", "", None, ["bild"])),
    (KONZEPT, "Ein Bildfilm entsteht aus Thema, Zielgruppe und Minuten, nicht aus einem fertigen Konzept."),
    ({"mischung": True}, "Ein Bildfilm hat keine Einschübe, die Mischung gibt es nur im Folienfilm."),
    *(({"credits": wert}, "Die Obergrenze der Credits ist eine ganze Zahl von 0 bis 100.")
      for wert in (-1, 101, True, 4.0, "4", None)),
    ({"bildweg": "mcp"}, "Im Bildfilm sieht der Prüfer keine Bilder, der Bildweg muss kein sein."),
    ({"foliensatz": "hell"}, "Ein Bildfilm hat keine Folien, einen Foliensatz gibt es nur im Folienfilm."),
    ({"bestand": None}, "Ein Bildfilm braucht --bestand oder --credits über 0."),
    ({"bestand": "", "credits": 5}, "Die Angabe des Bestands ist nicht gültig."),
    ({"vorlage": "C:/vorlage.jpg"}, "Eine Vorlage gibt es nur mit --credits über 0, ohne bestellt der Bildfilm "
                                    "nichts."),
    *(({"vorlage": wert, "credits": 5}, "Die Angabe der Vorlage ist nicht gültig.")
      for wert in ("C:/vor\nlage.jpg", "", "  ", 5)),
    (FOLIEN | {"vorlage": "C:/vorlage.jpg"}, "Eine Vorlage gibt es nur im Bildfilm."),
    (FOLIEN | {"vorlage": "C:/vorlage.jpg", "mischung": True, "credits": 5}, "Eine Vorlage gibt es nur im Bildfilm."),
    (FOLIEN | {"credits": 5}, "Credits gibt es nur mit Bildern und Clips, nicht nur mit Folien."),
    *(({"bestand": wert}, "Die Angabe des Bestands ist nicht gültig.") for wert in ("C:/be\nstand", "", "  ", 5)),
    (FOLIEN | {"bestand": "C:/bestand"}, "Einen Bestand gibt es nur im Bildfilm."),
    (FOLIEN | {"steuerung": (("ton", "locker"),)}, "Eine Steuerung gibt es nur im Bildfilm."),
    ({"steuerung": (("tempo", "hoch"),)}, "Das Steuerungsfeld „tempo“ gibt es nicht, erlaubt sind vorwissen, ziel, "
                                          "ton, anrede, humor, spannung, erzaehlform und belege."),
    ({"steuerung": (("anrede", "du"), ("ton", "laut"))}, "Das Steuerungsfeld ton hat keinen gültigen Wert, erlaubt "
                                                         "sind locker, freundlich_sachlich und nuechtern."),
    ({"steuerung": (("ton", "locker"), ("ton", "locker"))}, "Das Steuerungsfeld ton steht doppelt im Auftrag."),
    *(({"steuerung": wert}, "Die Steuerung muss eine Liste aus Feld und Wert sein.")
      for wert in (None, "ton=locker", {"ton": "locker"}, ("ab",), (("ton",),), (("ton", 1),), (("to\nn", "locker"),))),
])
def test_unpassende_machart_hat_je_einen_satz(felder: dict, satz: str) -> None:
    with pytest.raises(LaufFehler) as fehler:
        Auftragsdaten(**BILD | felder)
    assert str(fehler.value) == satz


def test_bildfilm_uebersteht_schreiben_und_lesen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand="C:/bestand", fachquellen=(QUELLE_1,),
                        steuerung=(("anrede", "du"), ("ton", "locker")))
    assert json.loads((lauf.ordner / "lauf.json").read_bytes())["steuerung"] == [["anrede", "du"], ["ton", "locker"]]
    geladen = Lauf.laden(lauf.ordner)
    assert geladen.daten.steuerung == (("anrede", "du"), ("ton", "locker")) and geladen.daten == lauf.daten
    assert geladen.stand() == LEERER_STAND


def test_bildfilm_mit_credits_braucht_keinen_bestand() -> None:
    daten = Auftragsdaten(**BILD | {"bestand": None, "credits": 20})
    assert modul.kann_bestellen(daten) and daten.mischung is False


@pytest.mark.parametrize(("felder", "kann"), [
    ({}, False), ({"credits": 1}, True), (FOLIEN, False), (FOLIEN | {"mischung": True}, False),
    (FOLIEN | {"mischung": True, "credits": 1}, True)])
def test_bestellen_kann_nur_ein_lauf_mit_credits(felder: dict, kann: bool) -> None:
    assert modul.kann_bestellen(Auftragsdaten(**BILD | felder)) is kann


# die Schluessel einer lauf.json von cc87b071, in ihrer Reihenfolge
FELDER_STUFE_2 = ["mandant", "thema", "beschreibung", "zielgruppe", "minuten", "konzept_pfad", "skill", "art",
                  "foliensatz", "firma", "auch_entwurf", "stimme", "bildweg", "halt_nach_konzept", "mischung",
                  "credits", "fachquellen", "machart", "bestand", "steuerung"]


@pytest.mark.parametrize("felder", [{}, {"mischung": True, "credits": 5}, {"machart": "bild", "bestand": "C:/bestand"}])
def test_lauf_json_ohne_vorlage_hat_das_feld_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   felder: dict) -> None:
    """So sieht auch ein Lauf aus Stufe 2 aus, und so laedt er."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, **felder)
    assert list(json.loads((lauf.ordner / "lauf.json").read_bytes())) == FELDER_STUFE_2
    geladen = Lauf.laden(lauf.ordner)
    assert geladen.daten == lauf.daten and geladen.daten.vorlage is None and geladen.stand() == LEERER_STAND


def test_vorlage_uebersteht_schreiben_und_lesen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", credits=20, vorlage="C:/vorlage.jpg")
    assert json.loads((lauf.ordner / "lauf.json").read_bytes())["vorlage"] == "C:/vorlage.jpg"
    assert Lauf.laden(lauf.ordner).daten == lauf.daten


def test_anlegen_weicht_vergebener_kennung_aus(lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    werte = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(modul.secrets, "token_hex", lambda _: next(werte))
    kennungen = [Lauf.anlegen(lauf.daten, jetzt=lambda: datetime(2026, 1, 2, 3, 4)).kennung for _ in range(2)]
    assert kennungen == ["20260102-0304-aaaa", "20260102-0304-bbbb"]


@pytest.mark.parametrize("felder", [
    {"mandant": "Firma A"}, {"mandant": "../x"}, {"mandant": ""}, {"mandant": None}, {"mandant": "firma-a\n"},
    {"thema": "", "zielgruppe": "", "minuten": None},
    {"thema": ""}, {"thema": "ab"}, {"thema": "  a  "}, {"thema": "a" * 301}, {"thema": 5},
    {"zielgruppe": ""}, {"zielgruppe": "  "}, {"zielgruppe": "a" * 301},
    {"minuten": None}, {"minuten": 2}, {"minuten": 6}, {"minuten": 3.0}, {"minuten": True}, {"minuten": "3"},
    {"konzept_pfad": "konzept.html"},
    {"konzept_pfad": "konzept.html", "zielgruppe": "", "minuten": None},
    {"konzept_pfad": "  ", "thema": "", "zielgruppe": "", "minuten": None},
    {"stimme": "elevenlabs"}, {"stimme": None}, {"bildweg": "lesen"}, {"bildweg": ["kein"]},
    {"skill": "Mein Skill"}, {"skill": "../x"}, {"skill": ""}, {"foliensatz": "a/b"}, {"foliensatz": 3},
    {"art": "Eine Art"}, {"art": 1},
    {"beschreibung": "a" * 8001}, {"beschreibung": None},
    {"firma": "a" * 81}, {"firma": "Muster\nfirma"}, {"firma": "Muster\u202efirma"}, {"firma": None},
    {"auch_entwurf": "ja"}, {"halt_nach_konzept": 1}, {"mischung": "ja"}, {"mischung": None}, {"credits": 1},
    *({"mischung": True, "credits": wert} for wert in (-1, 101, True, 4.0, "4", None)),
])
def test_auftragsdaten_werden_geprueft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, felder: dict) -> None:
    lauf_anlegen(tmp_path, monkeypatch)
    vorher = sorted((tmp_path / "arbeit").iterdir())
    with pytest.raises(LaufFehler) as fehler:
        Lauf.anlegen(Auftragsdaten(**({"mandant": "firma-a"} | AUFTRAG | felder)))
    assert str(fehler.value).endswith(".")
    assert sorted((tmp_path / "arbeit").iterdir()) == vorher


@pytest.mark.parametrize("felder", [
    AUFTRAG | {"mandant": "allgemein"},
    AUFTRAG | {"thema": "abc", "zielgruppe": "a", "minuten": 5},
    AUFTRAG | {"thema": "a" * 300, "zielgruppe": "a" * 300, "beschreibung": "a" * 8000, "firma": "ä" * 80},
    {"konzept_pfad": "konzept.html"},
    {"konzept_pfad": "konzept.html", "beschreibung": "Bitte ruhig."},
])
def test_grenzwerte_sind_erlaubt(felder: dict) -> None:
    Auftragsdaten(**({"mandant": "firma-a"} | felder))


def test_laden_lehnt_fremden_ordner_ab(lauf: Lauf, tmp_path: Path) -> None:
    wurzel = lauf.ordner.parent
    inhalt = (lauf.ordner / "lauf.json").read_bytes()
    kennung = "20260102-0304-abcd"

    def ordner(eltern: Path, name: str = kennung, daten: bytes | None = inhalt) -> Path:
        (eltern / name).mkdir(parents=True)
        if daten is not None:
            (eltern / name / "lauf.json").write_bytes(daten)
        return eltern / name

    auftrag = json.loads(inhalt)
    draussen = ordner(tmp_path / "draussen")
    _verknuepfen(wurzel / "20260102-0304-0001", draussen)
    faelle = {
        "ausserhalb": draussen,
        "verknuepft": wurzel / "20260102-0304-0001",
        "tiefer": ordner(wurzel / "20260102-0304-0002"),
        "die Wurzel": wurzel,
        "fehlt": wurzel / "20260102-0304-0003",
        "keine Kennung": ordner(wurzel, "irgendwas"),
        "ohne lauf.json": ordner(wurzel, "20260102-0304-0004", None),
        "unbekannter Schluessel": ordner(wurzel, "20260102-0304-0005", json.dumps(auftrag | {"x": 1}).encode()),
        "ohne Mandant": ordner(wurzel, "20260102-0304-0006",
                               json.dumps({k: v for k, v in auftrag.items() if k != "mandant"}).encode()),
        "ungueltiger Wert": ordner(wurzel, "20260102-0304-0007", json.dumps(auftrag | {"minuten": 9}).encode()),
        "kein Objekt": ordner(wurzel, "20260102-0304-0008", b"[]"),
        "kein JSON": ordner(wurzel, "20260102-0304-0009", b"{"),
        "kein UTF-8": ordner(wurzel, "20260102-0304-0010", b"\xff\xfe"),
    }
    for fall, pfad in faelle.items():
        with pytest.raises(LaufFehler) as fehler:
            Lauf.laden(pfad)
            pytest.fail(fall)
        assert str(tmp_path) not in str(fehler.value), fall
    # Gegenprobe: derselbe Inhalt in einem echten Lauf-Ordner laedt, auch mit BOM aus einem Editor
    assert Lauf.laden(ordner(wurzel, daten=b"\xef\xbb\xbf" + inhalt)).daten == lauf.daten


# --- Pfade und JSON-Dateien --------------------------------------------------------------------


def test_pfad_bleibt_im_ordner(lauf: Lauf, tmp_path: Path) -> None:
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    _verknuepfen(lauf.ordner / "raus", draussen)
    for teile in [("..", "x"), ("a/../../x",), (str(draussen),), (str(lauf.ordner / "x"),), ("/x",), ("raus",),
                  ("raus", "x"), ("a\0b",), ("ton.wav:strom",)]:
        with pytest.raises(LaufFehler) as fehler:
            lauf.pfad(*teile)
        assert str(tmp_path) not in str(fehler.value)
    assert lauf.pfad("szenen", "s1-r0", "ton.wav") == lauf.ordner / "szenen" / "s1-r0" / "ton.wav"
    assert lauf.pfad("szenen/s1-r0") == lauf.ordner / "szenen" / "s1-r0"


def test_json_dateien(lauf: Lauf) -> None:
    assert lauf.lesen_json("vorgaben.json") is None
    daten = {"firma": "Übung", "zeilen": "a\nb", "halb": "\ud800"}
    lauf.schreiben_json("vorgaben.json", daten)
    assert lauf.lesen_json("vorgaben.json") == daten
    assert "Übung" in (lauf.ordner / "vorgaben.json").read_text(encoding="utf-8")
    vorher = (lauf.ordner / "vorgaben.json").read_bytes()
    with pytest.raises(LaufFehler):
        lauf.schreiben_json("vorgaben.json", {"dauer": float("nan")})
    assert (lauf.ordner / "vorgaben.json").read_bytes() == vorher
    for name in ("../x.json", "fehlt/x.json"):
        with pytest.raises(LaufFehler):
            lauf.schreiben_json(name, daten)
    for inhalt in ("{", "[]", '{"a": NaN}'):
        (lauf.ordner / "kaputt.json").write_text(inhalt, encoding="utf-8")
        with pytest.raises(LaufFehler, match="kaputt.json ist nicht lesbar.*Sicherung"):
            lauf.lesen_json("kaputt.json")


# --- stand.json --------------------------------------------------------------------------------


def test_aendern_schreibt_und_gibt_zurueck(lauf: Lauf) -> None:
    def eintragen(stand: dict) -> str:
        stand["konzept_versuche"] += 1
        return "fertig"

    assert lauf.aendern(eintragen) == "fertig"
    assert Lauf.laden(lauf.ordner).stand() == LEERER_STAND | {"konzept_versuche": 1}


def test_aendern_ist_atomar(lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    datei = lauf.ordner / "stand.json"
    vorher = datei.read_bytes()

    def wirft(stand: dict) -> None:
        stand["konzept_versuche"] = 7
        raise Abgelehnt("Nein.")

    def nicht_speicherbar(stand: dict) -> None:
        stand["konzept"] = {"zahl": float("inf")}

    def scheitert(*_: object) -> None:
        raise OSError("Platte voll")

    with pytest.raises(Abgelehnt):
        lauf.aendern(wirft)
    with pytest.raises(LaufFehler):
        lauf.aendern(nicht_speicherbar)
    with monkeypatch.context() as ersetzt:
        ersetzt.setattr(modul.os, "replace", scheitert)
        with pytest.raises(LaufFehler) as fehler:
            lauf.aendern(lambda stand: stand.update(konzept_versuche=7))
        assert "Platte" not in str(fehler.value)
    assert datei.read_bytes() == vorher
    assert [p.name for p in lauf.ordner.iterdir() if p.name.endswith(".teil")] == []


def test_aendern_gleichzeitig_verliert_nichts(lauf: Lauf) -> None:
    """Vier Schreiber und ein Leser ohne Sperre: Jede Aenderung bleibt, kein Leser sieht einen halben Stand."""
    fehler: list[BaseException] = []
    ende = threading.Event()

    def sicher(fn: Callable[[], None]) -> Callable[[], None]:
        def lauft() -> None:
            try:
                fn()
            except BaseException as ausnahme:  # noqa: BLE001  der Test meldet jede Ausnahme aus dem Faden
                fehler.append(ausnahme)
        return lauft

    def zaehlen() -> None:
        for _ in range(15):
            lauf.aendern(lambda stand: stand["aufrufe"].update(regie=stand["aufrufe"]["regie"] + 1))

    def lesen() -> None:
        while not ende.is_set():
            assert set(lauf.stand()) == set(LEERER_STAND)

    leser = threading.Thread(target=sicher(lesen))
    schreiber = [threading.Thread(target=sicher(zaehlen)) for _ in range(4)]
    for faden in (leser, *schreiber):
        faden.start()
    for faden in schreiber:
        faden.join()
    ende.set()
    leser.join()
    assert fehler == []
    assert lauf.stand()["aufrufe"]["regie"] == 60


@pytest.mark.parametrize("inhalt", ["{", "", "[]", "{}", '{"version": 1}',
                                    json.dumps(LEERER_STAND | {"version": 2}),
                                    *(json.dumps(LEERER_STAND | kaputt) for kaputt in (
                                        {"szenen": None}, {"szenen": {}}, {"befunde": None}, {"befunde": "x"},
                                        {"szenen": [None]}, {"szenen": ["eins"]}, {"szenen": [{}]},
                                        {"szenen": [_szene(1), {"nr": "2"}]}, {"szenen": [{"nr": True}]},
                                        {"szenen": [{"nr": 1.0}]}))])
def test_kaputter_stand_haelt(lauf: Lauf, inhalt: str) -> None:
    datei = lauf.ordner / "stand.json"
    datei.write_text(inhalt, encoding="utf-8")
    gerufen: list[dict] = []
    for versuch in (lauf.stand, lauf.schritt, lambda: lauf.aendern(gerufen.append),
                    lambda: lauf.halten("bau", "Satz.")):
        with pytest.raises(LaufFehler, match="nicht lesbar.*Sicherung"):
            versuch()
    assert gerufen == []
    assert datei.read_text(encoding="utf-8") == inhalt


def test_fehlender_stand_haelt(lauf: Lauf) -> None:
    (lauf.ordner / "stand.json").unlink()
    with pytest.raises(LaufFehler):
        lauf.stand()
    with pytest.raises(LaufFehler):
        lauf.aendern(lambda stand: None)
    assert not (lauf.ordner / "stand.json").exists()


FERTIG = {"text": {"titel": "A"}, "clip": {"datei": "a.mp4", "dauer_s": 3.0, "engine": "stumm", "stimme": ""}}
GEBAUT = {"konzept": {"titel": "K"}, "gliederung": {"titel": "G"}, "szenen": [_szene(1, **FERTIG), _szene(2, **FERTIG)]}
ZWEITE_RUNDE = GEBAUT | {"szenen": [_szene(1, **FERTIG), _szene(2, **FERTIG, runde=1)]}


@pytest.mark.parametrize(("daten", "stand", "schritt"), [
    ({}, {}, "konzept"),
    ({"halt_nach_konzept": True}, {}, "konzept"),
    ({"halt_nach_konzept": True}, {"konzept": {}}, "halt_konzept"),
    ({"halt_nach_konzept": True}, {"konzept": {}, "konzept_frei": True}, "gliederung"),
    ({"halt_nach_konzept": True, "konzept_pfad": "k.html"}, {"konzept": {}}, "gliederung"),
    ({}, {"konzept": {}}, "gliederung"),
    ({}, {"konzept": {}, "gliederung": {}}, "szenen"),
    ({}, GEBAUT | {"szenen": [_szene(1, **FERTIG), _szene(2)]}, "szenen"),
    ({}, GEBAUT | {"szenen": [_szene(1, **FERTIG), _szene(2, text={"titel": "B"})]}, "bauen"),
    ({}, GEBAUT, "pruefung"),
    ({}, GEBAUT | {"befunde": [{}]}, "zusammenfuegen"),
    ({}, ZWEITE_RUNDE | {"befunde": [{}]}, "pruefung"),
    ({}, ZWEITE_RUNDE | {"befunde": [{}, {}]}, "zusammenfuegen"),
    ({}, GEBAUT | {"befunde": [{}], "video": {"datei": "video.mp4"}}, "fertig"),
    ({}, ZWEITE_RUNDE | {"befunde": [{}], "video": {"datei": "video.mp4"}}, "pruefung"),
])
def test_schritt_reihenfolge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, daten: dict, stand: dict,
                             schritt: str) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, **daten)
    lauf.aendern(lambda alt: alt.update(stand))
    assert lauf.schritt() == schritt


def test_schritte_als_konstanten() -> None:
    assert (modul.KONZEPT, modul.HALT_KONZEPT, modul.GLIEDERUNG, modul.SZENEN, modul.BAUEN, modul.PRUEFUNG,
            modul.ZUSAMMENFUEGEN, modul.FERTIG) == (
        "konzept", "halt_konzept", "gliederung", "szenen", "bauen", "pruefung", "zusammenfuegen", "fertig")


def test_halten(lauf: Lauf) -> None:
    lauf.halten("versuche", "Szene 4 wurde zweimal abgelehnt.")
    halt = {"grund": "versuche", "satz": "Szene 4 wurde zweimal abgelehnt."}
    assert lauf.stand() == LEERER_STAND | {"halt": halt}
    lauf.halten("bau", "Etwas anderes.")
    assert lauf.stand()["halt"] == halt
    zeilen = _zeilen(lauf)
    assert [{k: z[k] for k in ("art", "grund", "satz")} for z in zeilen] == [{"art": "halt"} | halt]


# --- Sperre und Protokoll ----------------------------------------------------------------------

_KIND = """
import sys, time
from pathlib import Path
from spaces.video.regie.werkzeuge.lauf import LaufFehler, sperre
try:
    with sperre(Path(sys.argv[1])):
        print("frei", flush=True)
        time.sleep(float(sys.argv[2]))
except LaufFehler as fehler:
    print(ascii(str(fehler)), flush=True)
"""


def _kind(pfad: Path, halten_s: float) -> subprocess.Popen[str]:
    return subprocess.Popen([sys.executable, "-c", _KIND, str(pfad), str(halten_s)], cwd=REPO, text=True,
                            stdout=subprocess.PIPE, env=os.environ | {"PYTHONPATH": str(REPO)})


def test_sperre_schliesst_zweiten_aus(tmp_path: Path) -> None:
    pfad = tmp_path / "lauf.sperre"
    with sperre(pfad):
        assert _kind(pfad, 0).communicate(timeout=60)[0].strip() == "'Dieser Lauf wird gerade bearbeitet.'"
        with pytest.raises(LaufFehler, match="^Die Werkbank baut gerade.$"):
            with sperre(pfad, satz="Die Werkbank baut gerade."):
                pytest.fail("zweite Sperre im selben Prozess")
    assert _kind(pfad, 0).communicate(timeout=60)[0].strip() == "frei"


def test_sperre_faellt_mit_dem_prozess(tmp_path: Path) -> None:
    pfad = tmp_path / "lauf.sperre"
    kind = _kind(pfad, 60)
    try:
        assert kind.stdout is not None and kind.stdout.readline().strip() == "frei"
        with pytest.raises(LaufFehler):
            with sperre(pfad):
                pytest.fail("Das Kind haelt die Sperre noch.")
    finally:
        kind.kill()
        kind.communicate(timeout=60)
    with sperre(pfad, warten_s=10):      # die Datei liegt noch da und sperrt niemanden aus
        assert pfad.exists()


def test_sperre_wartet_und_gibt_bei_ausnahme_frei(tmp_path: Path) -> None:
    pfad = tmp_path / "lauf.sperre"
    with pytest.raises(RuntimeError):
        with sperre(pfad):
            raise RuntimeError
    gehalten, frei = threading.Event(), threading.Event()

    def halten() -> None:
        with sperre(pfad):
            gehalten.set()
            frei.wait(30)

    faden = threading.Thread(target=halten)
    faden.start()
    assert gehalten.wait(30)
    threading.Timer(0.3, frei.set).start()
    with sperre(pfad, warten_s=30):
        assert frei.is_set()
    faden.join()


def test_sperre_ohne_ordner(tmp_path: Path) -> None:
    with pytest.raises(LaufFehler) as fehler:
        with sperre(tmp_path / "fehlt" / "lauf.sperre"):
            pytest.fail("ohne Ordner keine Sperre")
    assert str(fehler.value) != "Dieser Lauf wird gerade bearbeitet."
    assert str(tmp_path) not in str(fehler.value)


def test_aendern_haelt_die_sperre(lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(modul, "WARTEN_S", 0.1)
    vorher = (lauf.ordner / "stand.json").read_bytes()
    with sperre(lauf.ordner / "stand.sperre"):
        with pytest.raises(LaufFehler):
            lauf.aendern(lambda stand: stand.update(konzept_versuche=1))
        with pytest.raises(LaufFehler):
            lauf.halten("bau", "Satz.")
    assert (lauf.ordner / "stand.json").read_bytes() == vorher


def test_die_sperre_wartet_laenger_als_ein_belegter_zugriff() -> None:
    """In der Sperre wird gelesen und ersetzt, beides darf bis zu ``ZUGRIFF_S`` dauern."""
    assert modul.WARTEN_S > 2 * modul.ZUGRIFF_S


def test_nicht_speicherbare_werte_sind_ein_lauffehler(lauf: Lauf) -> None:
    vorher = (lauf.ordner / "stand.json").read_bytes()
    for wert in (Path("x"), {1}, float("nan")):
        with pytest.raises(LaufFehler, match="lassen sich nicht speichern"):
            lauf.aendern(lambda stand, wert=wert: stand.update(video=wert))
        with pytest.raises(LaufFehler, match="lassen sich nicht speichern"):
            lauf.protokoll("bau", wert=wert)
    assert (lauf.ordner / "stand.json").read_bytes() == vorher and _zeilen(lauf) == []


def test_kein_feld_ersetzt_die_zeit(lauf: Lauf) -> None:
    lauf.protokoll("bau", zeit="gestern", szene=1)
    (zeile,) = _zeilen(lauf)
    assert datetime.fromisoformat(zeile["zeit"]) and zeile["szene"] == 1 and list(zeile)[:2] == ["zeit", "art"]


def test_protokoll_zeile(lauf: Lauf) -> None:
    lauf.protokoll("sitzung", rolle="regie", text="eins\nzwei\u2028drei\x85vier", aufrufe=3)
    lauf.protokoll("bau", szene=2, text="Übergabe")
    roh = (lauf.ordner / "protokoll.jsonl").read_bytes()
    assert roh.count(b"\n") == 2 and roh.endswith(b"\n") and b"\r" not in roh
    erste, zweite = _zeilen(lauf)
    assert datetime.fromisoformat(erste.pop("zeit")).tzinfo is not None
    assert erste == {"art": "sitzung", "rolle": "regie", "text": "eins\nzwei\u2028drei\x85vier", "aufrufe": 3}
    assert zweite.pop("zeit")
    assert zweite == {"art": "bau", "szene": 2, "text": "Übergabe"}


# --- Fehler ------------------------------------------------------------------------------------


def test_abgelehnt_traegt_saetze() -> None:
    einer, mehrere = Abgelehnt("Satz"), Abgelehnt(["Satz 1", "Satz 2"])
    assert (einer.saetze, str(einer)) == (["Satz"], "Satz")
    assert (mehrere.saetze, str(mehrere)) == (["Satz 1", "Satz 2"], "Satz 1 Satz 2")
    assert not issubclass(Abgelehnt, LaufFehler) and not issubclass(LaufFehler, Abgelehnt)

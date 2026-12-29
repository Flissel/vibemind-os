"""Bauen und Zusammenfuegen: wann gebaut wird, dieselbe Seite wie die Werkbank, jeder Ton nur einmal, Saetze ohne
Pfade.

Kein Netz, kein HyperFrames, keine Stimme: Bauteile sind Attrappen (``regie_werkzeug_hilfe.BauteileAttrappe``), der
Projektordner der Werkbank und der Tageszaehler liegen unter ``tmp_path``. ffmpeg laeuft nur fuer das stumme
Zusammenfuegen und nur, wenn es da ist.
"""
from __future__ import annotations

import dataclasses
import io
import json
import random
import re
import shutil
import struct
import subprocess
import urllib.error
import wave
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.workers import video_rendern, video_zusammen
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.marketing.workers.video_stimme import StimmeFehler, Tageszaehler, ZaehlerFehler
from spaces.video.regie.skills.skill import skill_laden
from spaces.video.regie.werkzeuge import bauen, bildfilm, medien, mischung
from spaces.video.regie.werkzeuge import bauteile as bauteile_modul
from spaces.video.regie.werkzeuge import lauf as lauf_modul
from spaces.video.regie.werkzeuge.ablauf import _weiter
from spaces.video.regie.werkzeuge.bauen import (Angehalten, alle_bauen, karten_zeilen, medien_holen, standbilder,
                                                szene_bauen, video_zusammenfuegen, warten, werkbank_frei)
from spaces.video.regie.werkzeuge.bauteile import Bauteile, stille_sprechen
from spaces.video.regie.werkzeuge.lauf import Lauf, LaufFehler, sperre
from spaces.video.regie.werkzeuge.person import Personen
from spaces.video.regie.werkzeuge.vorgaben import vorgaben
from spaces.video.tests.regie_skill_hilfe import skill_kopieren, skill_stil
from spaces.video.tests.regie_werkzeug_hilfe import (MARKE, BauteileAttrappe, bildlauf, bis_bauen, einschub,
                                                     lauf_anlegen, lauf_vorbereiten, malen, szene_bild, szene_text,
                                                     ton_dauer, umgebung_leeren)

JETZT = datetime(2026, 12, 22, 18, 0)
PFADE = ("\\", "/", "C:", "Traceback")


@pytest.fixture(autouse=True)
def umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    for name in ("WERKBANK_ELEVENLABS_TAG", "MARKETING_VIDEO_MUSIK_ORDNER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler")


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Stumm, ohne Skill, acht Szenen mit Text."""
    return bis_bauen(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch)))


@pytest.fixture
def mit_stimme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Wie ``lauf``, aber gesprochen, und zwar direkt ueber ElevenLabs."""
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    return bis_bauen(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, stimme="setup")))


def zeile(lauf: Lauf, nr: int) -> dict:
    return next(szene for szene in lauf.stand()["szenen"] if szene["nr"] == nr)


def szene_setzen(lauf: Lauf, nr: int, **felder: Any) -> None:
    lauf.aendern(lambda stand: stand["szenen"][nr - 1].update(felder))


def gebucht(teile: BauteileAttrappe) -> list[tuple[str, str, str, str]]:
    """Alle Zeilen des Tageszaehlers: Art, Kennung des Laufs, Weg, Ergebnis."""
    zeilen = [json.loads(z) for datei in teile.ordner.glob("*.jsonl")
              for z in datei.read_text(encoding="utf-8").splitlines() if z]
    return [(z["art"], z["auftrag"], z["weg"], z["ergebnis"]) for z in zeilen]


def protokoll(lauf: Lauf, art: str) -> list[dict]:
    zeilen = (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8").splitlines()
    return [z for z in map(json.loads, zeilen) if z["art"] == art]


def angehalten(lauf: Lauf, aufruf: Any, *args: Any) -> dict:
    """``aufruf`` haelt den Lauf an; zurueck kommt der Halt aus dem Stand, mit demselben Satz wie die Ausnahme."""
    with pytest.raises(Angehalten) as fehler:
        aufruf(*args)
    halt = lauf.stand()["halt"]
    assert halt["satz"] == str(fehler.value)
    return halt


# --- Warten --------------------------------------------------------------------------------------


def antwort(alter_s: float = 10, ergebnis: object = "leer") -> dict:
    return {"letzter_lauf": f"{JETZT - timedelta(seconds=alter_s):%Y-%m-%d %H:%M:%S}", "letztes_ergebnis": ergebnis}


@pytest.mark.parametrize(("daten", "frei"), [
    *((antwort(ergebnis=ergebnis), True)
      for ergebnis in ("leer", "wartet", "deckel", "tagesgrenze", "stimme_fehlt", "budget")),
    (None, True),
    ({}, False),
    (antwort(45), True),
    (antwort(46), False),
    (antwort(-60), False),
    (antwort(ergebnis="clip"), False),
    (antwort(ergebnis="video"), False),
    (antwort(ergebnis="fehler: ApiFehler"), False),
    (antwort(ergebnis=None), False),
    (antwort(ergebnis=["leer"]), False),
    ({"letzter_lauf": None, "letztes_ergebnis": None}, False),
    ({"letzter_lauf": None, "letztes_ergebnis": "leer"}, False),
    ({"letzter_lauf": "gestern", "letztes_ergebnis": "leer"}, False),
    ({"letzter_lauf": "2026-12-22T18:00:00+01:00", "letztes_ergebnis": "leer"}, False),
    ({"letztes_ergebnis": "leer"}, False),
])
def test_werkbank_frei(daten: dict | None, frei: bool) -> None:
    assert werkbank_frei(daten, JETZT) is frei


@pytest.mark.parametrize(("rumpf", "erwartet"), [
    (b'{"letztes_ergebnis": "leer"}', {"letztes_ergebnis": "leer"}), (b"<html>", {}), (b"[]", {}), (b"\xff", {})])
def test_werkbank_antwort_lesen(monkeypatch: pytest.MonkeyPatch, rumpf: bytes, erwartet: dict) -> None:
    gefragt: list[tuple] = []

    def oeffnen(url: str, timeout: float) -> io.BytesIO:
        gefragt.append((url, timeout))
        return io.BytesIO(rumpf)

    monkeypatch.setattr(bauteile_modul.urllib.request, "urlopen", oeffnen)
    assert bauteile_modul._werkbank_fragen() == erwartet
    assert gefragt == [("http://127.0.0.1:8155/healthz", 5)]


@pytest.mark.parametrize(("fehler", "erwartet"), [
    (urllib.error.URLError(ConnectionRefusedError()), None), (urllib.error.URLError(TimeoutError()), {}),
    (TimeoutError(), {}), (ConnectionResetError(), {})])
def test_werkbank_nicht_erreichbar(monkeypatch: pytest.MonkeyPatch, fehler: Exception, erwartet: dict | None) -> None:
    def oeffnen(url: str, timeout: float) -> io.BytesIO:
        raise fehler

    monkeypatch.setattr(bauteile_modul.urllib.request, "urlopen", oeffnen)
    assert bauteile_modul._werkbank_fragen() == erwartet


def test_wartet_dann_haelt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    teile.werkbank = {}
    assert warten(lauf, teile.bauteile(), hoechstens_s=60) is False
    assert teile.von("schlafen") == [(15,)] * 4
    assert lauf.stand()["halt"] == {
        "grund": "werkbank",
        "satz": "Die Werkbank arbeitet noch. Der Lauf wartet und lässt sich später fortsetzen."}


def test_wartet_bis_frei(lauf: Lauf, teile: BauteileAttrappe) -> None:
    antworten: list[dict | None] = [{}, {}, None]
    bauteile = teile.bauteile()
    bauteile.werkbank = lambda: antworten.pop(0)
    assert warten(lauf, bauteile) is True
    assert len(teile.von("schlafen")) == 2 and lauf.stand()["halt"] is None


def test_zu_wenig_speicher_haelt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    teile.speicher = 3 * 1024 ** 3 - 1
    halt = angehalten(lauf, szene_bauen, lauf, 1, teile.bauteile())
    assert halt["grund"] == "speicher" and "3 GB" in halt["satz"]
    assert len(teile.von("schlafen")) == 120                    # 30 Minuten
    assert teile.von("rendern") == [] and zeile(lauf, 1)["clip"] is None

    _weiter(lauf)
    teile.speicher += 1
    assert szene_bauen(lauf, 1, teile.bauteile())["nr"] == 1


def test_belegte_werkbank_bucht_und_baut_nichts(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    teile.werkbank = {}
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())["grund"] == "werkbank"
    assert gebucht(teile) == [] and teile.von("sprechen") == [] and zeile(mit_stimme, 1)["clip"] is None


def test_nach_dem_warten_gilt_der_frische_stand(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    """Waehrend des Wartens haelt jemand den Lauf an, oder die Szene ist schon gebaut: nichts wird gesprochen."""
    bauteile = teile.bauteile()
    clip = {"datei": "szenen/s1-r0/fertig.mp4", "dauer_s": 7.5, "engine": "elevenlabs", "stimme": "standard"}

    def von_hand_anhalten() -> None:
        mit_stimme.halten("betreiber", "Bitte warten.")

    bauteile.werkbank = von_hand_anhalten                       # liefert None: Die Werkbank ist frei
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, bauteile)["grund"] == "betreiber"
    _weiter(mit_stimme)

    def anderswo_gebaut() -> None:
        datei = mit_stimme.ordner / clip["datei"]
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(b"clip")
        szene_setzen(mit_stimme, 1, clip=clip)

    bauteile.werkbank = anderswo_gebaut
    assert szene_bauen(mit_stimme, 1, bauteile) == {"nr": 1, "dauer_s": 7.5, "engine": "elevenlabs"}
    assert zeile(mit_stimme, 1)["clip"] == clip
    assert teile.von("sprechen") == [] and teile.von("rendern") == [] and gebucht(teile) == []


def test_nur_ein_lauf_baut(lauf: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bauen, "SPERRE_WARTEN_S", 0.0)
    with sperre(lauf.ordner.parent / "bau.sperre"):
        halt = angehalten(lauf, szene_bauen, lauf, 1, teile.bauteile())
    assert halt["grund"] == "werkbank" and "anderer Lauf" in halt["satz"] and teile.aufrufe == []

    _weiter(lauf)
    szene_bauen(lauf, 1, teile.bauteile())                      # die Sperre ist wieder frei, auch fuer die naechste
    szene_bauen(lauf, 2, teile.bauteile())


# --- Dieselbe Seite wie die Werkbank -------------------------------------------------------------


def reden(ordner: Path, text: str) -> Any:
    """Eine Tonspur, in der sich der Mund bewegt."""
    gesprochen = stille_sprechen(text, ordner)
    zufall = random.Random(1)
    with wave.open(str(gesprochen.wav), "rb") as ton:
        art, rahmen = ton.getparams(), ton.getnframes()
    werte = [round(9000 * (i // 9600 % 3) / 2 * zufall.uniform(-1, 1)) for i in range(rahmen)]
    with wave.open(str(gesprochen.wav), "wb") as ton:
        ton.setparams(art)
        ton.writeframes(struct.pack(f"<{rahmen}h", *werte))
    return gesprochen


def mit_datei(szene: dict) -> dict:
    """``szene`` mit einer Bildschirm-Folie und einer Code-Folie, wie sie nach ``aufloesen`` aussehen."""
    szene["bild"]["schritte"] = [
        {"vorlage": "bildschirm", "ab_satz": 0, "datei": "screens/start.PNG", "unterschrift": "Die Startseite"},
        {"vorlage": "code", "ab_satz": 1, "ueberschrift": "So geht es", "datei": "x.py:1-2",
         "quelle": {"datei": "repo/x.py", "von": 1, "bis": 2}, "zeilen": ["a = 1", "b = 2"], "ab_zeile": 1,
         "markiert": [0]}]
    return szene


RAHMEN = {"firma": "Firma A", "titel": "Die Übergabe", "stufe": "Einstieg", "stufe_nr": 1, "stufen": 2,
          "figur": "tux", "figur_name": "", "figur_gross": False}


@pytest.mark.parametrize(("szene", "rahmen"), [
    (szene_text(1), None),
    (szene_text(2, uebergang="blende"), RAHMEN),
    (szene_text(3, bildart="avatar_gross"), RAHMEN | {"figur_gross": True}),
    (szene_text(4, bildart="clip", folien=["stichpunkte", "zahl"]), RAHMEN | {"figur": None}),
    (mit_datei(szene_text(5)), RAHMEN),
], ids=["ohne_rahmen", "blende", "figur_gross", "ohne_figur", "bild_und_code"])
def test_html_wie_werkbank_ohne_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                      szene: dict, rahmen: dict | None) -> None:
    """Dieselbe Szene durch die Huelle der Werkbank und durch die eigene: gleiche Dateien, Byte fuer Byte."""
    bilder = tmp_path / "bilder"
    bilder.mkdir()
    (bilder / "start.PNG").write_bytes(b"ein Bild")
    (tmp_path / "marke.png").write_bytes(b"ein Logo")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"screens={bilder}")
    marke = MARKE | {"logo": str(tmp_path / "marke.png")}
    gesprochen = reden(tmp_path / "ton", szene["sprechtext"])
    werkbank = BauteileAttrappe(tmp_path / "unbenutzt")

    def lauf_ersatz(args: list[str], *_: Any) -> int:           # ffmpeg der Werkbank: der Clip ist die Tonspur
        shutil.copyfile(gesprochen.wav, args[-1])
        return 0

    monkeypatch.setattr(video_rendern, "rendern", werkbank._rendern)
    monkeypatch.setattr(video_rendern, "_lauf", lauf_ersatz)
    monkeypatch.setattr(video_rendern, "pruefen", lambda pfad: {"dauer_s": ton_dauer(pfad)})
    extra = {"variante": 0, "bild_ordner": ["screens"]} | ({} if rahmen is None else {"erklaer": rahmen})
    dauer = video_rendern.szene_rendern(szene | extra, gesprochen, marke, tmp_path / "a", tmp_path / "a.mp4")

    eigene = bauen._clip(szene, gesprochen, marke, tmp_path / "b", tmp_path / "b.mp4", teile.bauteile(),
                         erklaer=rahmen, bild_ordner=frozenset({"screens"}))
    (soll,), (ist,) = werkbank.seiten, teile.seiten
    assert list(ist) == list(soll) and ist["index.html"] == soll["index.html"]
    assert ist == soll and eigene == dauer
    assert "logo.png" in ist and ("figur_zu.png" in ist) == bool(rahmen and rahmen["figur"])
    assert ("bild1.png" in ist) == (szene["nr"] == 5)
    assert (b"@keyframes mund2" in ist["index.html"]) == bool(rahmen and rahmen["figur"])


def test_html_mit_skill_traegt_das_stilblatt(tmp_path: Path, teile: BauteileAttrappe) -> None:
    skill = skill_laden(skill_kopieren(tmp_path / "ablage", "erklaer-a", akzent="#AA3300"))
    aussehen = skill.stil["aussehen"]                           # andere Schriften als die Vorgabe der Werkbank
    aussehen["schrift_anzeige"]["wert"], aussehen["schrift_text"]["wert"] = "playfair", "dm-sans"
    szene = szene_text(1)
    gesprochen = stille_sprechen(szene["sprechtext"], tmp_path / "ton")
    bauen._clip(szene, gesprochen, {}, tmp_path / "bau", tmp_path / "clip.mp4", teile.bauteile(), aussehen=skill)
    (seite,) = teile.seiten
    html = seite["index.html"].decode("utf-8")
    assert skill.stilblatt in (skill_stil(html) or "")
    assert "--akzent: #AA3300" in html                          # Ersatzwert, weil die Marke keinen Akzent nennt
    assert {name for name in seite if name.startswith("schriften/")} == {
        "schriften/playfair-900-normal.woff2", "schriften/dm-sans-400-normal.woff2",
        "schriften/dm-sans-700-normal.woff2"}


def test_skill_des_laufs_gibt_das_aussehen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           teile: BauteileAttrappe) -> None:
    ablage = tmp_path / "ablage"
    ablage.mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(ablage))
    ordner = skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    lauf = bis_bauen(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, foliensatz="erklaer-a")))
    szene_bauen(lauf, 1, teile.bauteile())
    assert skill_stil(teile.seiten[0]["index.html"].decode("utf-8")) is not None

    with (ordner / "stilblatt.css").open("a", encoding="utf-8") as datei:
        datei.write("\n/* anders */\n")
    halt = angehalten(lauf, szene_bauen, lauf, 2, teile.bauteile())
    assert halt["grund"] == "bau" and "geändert" in halt["satz"] and len(teile.seiten) == 1


def test_figur_ohne_beschriftung(lauf: Lauf, teile: BauteileAttrappe) -> None:
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"figur": "tux", "firma": "Firma A"})
    szene_setzen(lauf, 3, bildart="avatar_gross")
    alle_bauen(lauf, teile.bauteile())
    seiten = [seite["index.html"].decode("utf-8") for seite in teile.seiten]
    assert len(seiten) == 8
    for seite in seiten:
        assert 'class="figurname' not in seite and "KI-Figur" not in seite
        assert '<span class="firma">Firma A</span>' in seite and "Stufe 1/1" in seite
        assert "Eine Übergabe, die hält" in seite and '<div class="schild">Einstieg</div>' in seite
    assert [nr for nr, seite in enumerate(seiten, 1) if 'class="figur gross"' in seite] == [1, 3, 8]


def test_spiegel_wird_entfernt(tmp_path: Path, lauf: Lauf, teile: BauteileAttrappe) -> None:
    renders = tmp_path / "werkbank" / "renders"
    szene_bauen(lauf, 1, teile.bauteile())
    assert teile.von("rendern")[0][0].parent.parent == renders and list(renders.iterdir()) == []

    teile.render_fehler = RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
    halt = angehalten(lauf, szene_bauen, lauf, 2, teile.bauteile())
    assert halt == {"grund": "bau", "satz": "Szene 2: HyperFrames-Render ist fehlgeschlagen."}
    assert list(renders.iterdir()) == []


# --- Mischung ------------------------------------------------------------------------------------

BILD, CLIP = einschub(1), einschub(0, "clip", unterzeile="Schritt für Schritt")
FIGUR = einschub(3, "figur", schlagwort="Kurz gesagt")


@pytest.fixture
def gemischt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Stumm, mit Figur und Mischung; Szene 1: Clip, Bild, Folie, Figur. Beschafft ist noch nichts."""
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40))
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"figur": "tux"})
    bis_bauen(lauf)
    text = szene_text(1, ["titel", "stichpunkte", "zitat"]) | {"mischung": [CLIP, BILD, FIGUR]}
    szene_setzen(lauf, 1, text=text)
    return lauf


def beschafft(lauf: Lauf, teile: BauteileAttrappe) -> dict[str, tuple[str, str]]:
    medien.beschaffen(lauf, teile.quellen.quellen(), mit_kosten=True)
    return medien.fertige(lauf)


def html(teile: BauteileAttrappe, nr: int = -1) -> str:
    return teile.seiten[nr]["index.html"].decode("utf-8")


def test_gemischte_szene(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    da = beschafft(gemischt, teile)
    clip_datei, bild_datei = (da[mischung.motiv_schluessel(e)][1] for e in (CLIP, BILD))
    szene_bauen(gemischt, 1, teile.bauteile())
    seite = teile.seiten[0]
    assert seite["clip-1.mp4"] == (gemischt.ordner / clip_datei).read_bytes()
    assert seite["bild2.jpg"] == (gemischt.ordner / bild_datei).read_bytes()
    ((quelle, _, dauer_s),) = teile.von("clip_zuschneiden")
    assert quelle == gemischt.ordner / clip_datei and dauer_s == pytest.approx(6.15)
    text = html(teile)
    for wort in ('src="clip-1.mp4"', 'src="bild2.jpg"', "In Ruhe übergeben", "Schritt für Schritt", "Kurz gesagt",
                 'class="figur mitte"', "Was fehlt mir heute?"):
        assert wort in text, wort
    assert 'class="figurname' not in text and "medien/" not in text
    clip = zeile(gemischt, 1)["clip"]
    assert [(s["vorlage"], s["ab_satz"]) for s in clip["bild"]["schritte"]] == [
        ("clipszene", 0), ("bildszene", 1), ("zitat", 2), ("avatar", 3)]
    assert sorted(p.name for p in (gemischt.ordner / "szenen" / "s1-r0").iterdir()) == [
        "clip.mp4", "gesprochen.json", "ton.wav"]


def test_weiche_blende_an_jeder_grenze_eines_vollbilds(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    beschafft(gemischt, teile)
    szene_bauen(gemischt, 1, teile.bauteile())
    text = html(teile)
    assert text.count("@keyframes blende-wechsel") == text.count("</style>") == 1
    # die Schritte beginnen bei 6,15, 12,3 und 18,45 s; die Blende ist dort am dichtesten
    assert re.findall(r"animation:blende-wechsel 0.400s linear ([\d.]+)s both", text) == ["5.950", "12.100", "18.250"]


def raender(teile: BauteileAttrappe) -> list[str]:
    """Die Blenden am Rand der Szene: ``ein`` ohne, ``aus`` mit dem Beginn."""
    return re.findall(r'<div class="blende ((?:ein|aus)"(?: style="animation-delay:[\d.]+s)?)', html(teile))


AUS = 'aus" style="animation-delay:24.250s'                     # 0,2 Sekunden vor dem Ende des Tons


@pytest.mark.parametrize("uebergang", ["schnitt", "blende"])
def test_vollbild_am_rand_blendet_auf_und_ab(gemischt: Lauf, teile: BauteileAttrappe, uebergang: str) -> None:
    """Sonst springt das letzte Vollbild einer Szene in das erste der naechsten; doppelt blendet nichts."""
    for nr, erwartet in ((1, [AUS]), (2, ['ein"', AUS])):       # Bild 1 des Videos steht sofort da
        text = szene_text(nr, uebergang=uebergang) | {"mischung": [einschub(0), FIGUR]}
        szene_setzen(gemischt, nr, text=text)
        beschafft(gemischt, teile)
        szene_bauen(gemischt, nr, teile.bauteile())
        assert raender(teile) == erwartet
        assert zeile(gemischt, nr)["text"]["uebergang"] == uebergang


def test_folie_am_rand_bleibt_ohne_blende(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    for nr, mischung_, erwartet in ((2, [einschub(1)], [AUS]), (3, [einschub(0)], ['ein"'])):
        text = szene_text(nr, ["titel", "stichpunkte", "zitat"] if nr == 3 else None) | {"mischung": mischung_}
        szene_setzen(gemischt, nr, text=text)
        beschafft(gemischt, teile)
        szene_bauen(gemischt, nr, teile.bauteile())
        assert raender(teile) == erwartet


def test_zwischen_zwei_folien_keine_blende(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    text = szene_text(1, ["titel", "stichpunkte", "zitat"]) | {"mischung": [FIGUR]}
    szene_setzen(gemischt, 1, text=text)
    szene_bauen(gemischt, 1, teile.bauteile())
    assert re.findall(r"animation:blende-wechsel 0.400s linear ([\d.]+)s both", html(teile)) == ["18.250"]


def test_ohne_mischung_gleiche_seite_und_gleicher_stand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         lauf: Lauf, gemischt: Lauf) -> None:
    """Fehlen alle Medien, ist die Seite die der Folien, und ein Lauf ohne Mischung merkt von ihr nichts."""
    ohne, mit = (BauteileAttrappe(tmp_path / name) for name in ("ohne", "mit"))
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"figur": "tux"})
    szene_bauen(lauf, 2, ohne.bauteile())
    szene_bauen(gemischt, 2, mit.bauteile())
    assert ohne.seiten == mit.seiten and "blende-wechsel" not in html(ohne)
    assert "bild" not in zeile(lauf, 2)["clip"]
    assert zeile(gemischt, 2)["clip"]["bild"] == zeile(gemischt, 2)["text"]["bild"]


def test_clip_am_anfang_bleibt_auch_bei_bildart_clip(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    """Die Seite macht aus dem ersten Schritt der Bildart clip sonst einen Titel."""
    szene_setzen(gemischt, 1, text=zeile(gemischt, 1)["text"] | {"bildart": "clip"}, bildart="clip")
    beschafft(gemischt, teile)
    szene_bauen(gemischt, 1, teile.bauteile())
    assert 'src="clip-1.mp4"' in html(teile)


def test_medium_fehlt_beim_bauen(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    """Weg vor dem Bauen oder erst dazwischen: Dort laeuft die Folie, der Lauf haelt nicht."""
    da = beschafft(gemischt, teile)
    (gemischt.ordner / da[mischung.motiv_schluessel(CLIP)][1]).unlink()
    echt = medien.fertige(gemischt)
    bild_datei = gemischt.ordner / echt[mischung.motiv_schluessel(BILD)][1]

    def dann_weg(lauf: Lauf) -> dict[str, tuple[str, str]]:
        bild_datei.unlink()
        return echt

    with pytest.MonkeyPatch.context() as flick:
        flick.setattr(bauen, "fertige", dann_weg)
        szene_bauen(gemischt, 1, teile.bauteile())
    assert gemischt.stand()["halt"] is None
    schritte = zeile(gemischt, 1)["clip"]["bild"]["schritte"]
    assert ("bildszene", 1) not in {(s["vorlage"], s["ab_satz"]) for s in schritte}
    assert ("stichpunkte", 1) in {(s["vorlage"], s["ab_satz"]) for s in schritte}
    (vermerk,) = protokoll(gemischt, "medium_fehlt")
    assert vermerk["nr"] == 1 and vermerk["datei"].startswith("medien/")
    assert "bild2.jpg" not in teile.seiten[-1]


def test_zuschnitt_scheitert(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    beschafft(gemischt, teile)
    teile.zuschnitt_fehler = RenderFehler("C:/geheim")
    szene_bauen(gemischt, 1, teile.bauteile())
    schritte = zeile(gemischt, 1)["clip"]["bild"]["schritte"]
    assert [s["vorlage"] for s in schritte] == ["bildszene", "bildszene", "zitat", "avatar"]
    assert schritte[0]["datei"] == medien.startbild(gemischt, mischung.motiv_schluessel(CLIP))
    assert schritte[0]["schlagwort"] == CLIP["schlagwort"] and "bild1.jpg" in teile.seiten[-1]
    assert gemischt.stand()["halt"] is None and "geheim" not in json.dumps(protokoll(gemischt, "medium_fehlt"))


def test_clip_und_startbild_fehlen(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    beschafft(gemischt, teile)
    teile.zuschnitt_fehler = RenderFehler("kaputt")
    (gemischt.ordner / medien.startbild(gemischt, mischung.motiv_schluessel(CLIP))).unlink()
    szene_bauen(gemischt, 1, teile.bauteile())
    schritte = zeile(gemischt, 1)["clip"]["bild"]["schritte"]
    assert [s["vorlage"] for s in schritte] == ["titel", "bildszene", "zitat", "avatar"]


def test_folien_bilder_kommen_weiter_aus_den_ordnern(tmp_path: Path, gemischt: Lauf, teile: BauteileAttrappe,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    bilder = tmp_path / "bilder"
    bilder.mkdir()
    (bilder / "start.png").write_bytes(b"ein Bildschirmbild")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"screens={bilder}")
    gemischt.schreiben_json("vorgaben.json", vorgaben(gemischt) | {"bild_ordner": None})
    text = szene_text(1, ["titel", "stichpunkte"]) | {"mischung": [einschub(2)]}
    text["bild"]["schritte"][1] = {"vorlage": "bildschirm", "ab_satz": 1, "datei": "screens/start.png",
                                   "unterschrift": "Die Startseite"}
    szene_setzen(gemischt, 1, text=text)
    beschafft(gemischt, teile)
    szene_bauen(gemischt, 1, teile.bauteile())
    assert teile.seiten[0]["bild2.png"] == b"ein Bildschirmbild" and "bild3.jpg" in teile.seiten[0]


def test_ungueltige_mischung_ergibt_die_folien(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    text = zeile(gemischt, 2)["text"]
    szene_setzen(gemischt, 2, text=text | {"mischung": [einschub(99, "figur")]})
    szene_bauen(gemischt, 2, teile.bauteile())
    assert zeile(gemischt, 2)["clip"]["bild"] == text["bild"] and len(protokoll(gemischt, "mischung_ungueltig")) == 1


def test_standbilder_folgen_dem_gemischten_plan(gemischt: Lauf, teile: BauteileAttrappe) -> None:
    szene_setzen(gemischt, 1, text=szene_text(1, ["titel", "stichpunkte"]) | {"mischung": [einschub(2)]})
    beschafft(gemischt, teile)
    szene_bauen(gemischt, 1, teile.bauteile())
    standbilder(gemischt, 1, teile.bauteile())
    assert [sekunde for _, sekunde, _ in teile.von("standbild")] == pytest.approx([5.9, 12.05, 24.2])


def test_medien_holen_unter_der_bausperre(gemischt: Lauf, teile: BauteileAttrappe,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    belegt: list[str] = []

    def beschaffen(*_: Any, mit_kosten: bool) -> None:
        with pytest.raises(LaufFehler) as fehler, sperre(gemischt.ordner.parent / "bau.sperre", "belegt"):
            pass
        belegt.append(f"{fehler.value} {mit_kosten}")

    monkeypatch.setattr(bauen, "beschaffen", beschaffen)
    medien_holen(gemischt, teile.bauteile(), mit_kosten=True)
    assert belegt == ["belegt True"]
    teile.speicher = 0
    halt = angehalten(gemischt, lambda: medien_holen(gemischt, teile.bauteile(), mit_kosten=True))
    assert halt["grund"] == "speicher"
    assert len(belegt) == 1


@pytest.mark.parametrize(("fehler", "satz"), [
    (LaufFehler("Das Bestellbuch des Laufs ist nicht lesbar."), "Das Bestellbuch des Laufs ist nicht lesbar."),
    (OSError("C:/geheim"), bauen.SATZ_MEDIEN)])
def test_beschaffen_scheitert(gemischt: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                              fehler: Exception, satz: str) -> None:
    def beschaffen(*_: Any, **__: Any) -> None:
        raise fehler

    monkeypatch.setattr(bauen, "beschaffen", beschaffen)
    halt = angehalten(gemischt, lambda: medien_holen(gemischt, teile.bauteile(), mit_kosten=False))
    assert halt == {"grund": "medien", "satz": satz}
    assert "noch einmal" in bauen.SATZ_MEDIEN and "--nur-folien" in bauen.SATZ_MEDIEN


def test_ohne_mischung_wird_nichts_geholt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    teile.speicher = 0                                          # nicht einmal der Bauplatz wird gefragt
    medien_holen(lauf, teile.bauteile(), mit_kosten=True)
    assert lauf.stand()["halt"] is None and teile.quellen.aufrufe == [] and not (lauf.ordner / "medien").exists()


# --- Ton -----------------------------------------------------------------------------------------


def test_stille_sprechen(tmp_path: Path) -> None:
    text = "Ja. " + "Wort " * 9 + "Ende. Genug davon."
    gesprochen = stille_sprechen(text, tmp_path / "neu")
    with wave.open(str(gesprochen.wav), "rb") as ton:
        assert (ton.getframerate(), ton.getnchannels(), ton.getsampwidth()) == (48000, 1, 2)
        assert not any(ton.readframes(ton.getnframes()))
    assert [satz.dauer_s for satz in gesprochen.saetze] == pytest.approx([1.0, 4.0, 1.0])       # 1, 10 und 2 Woerter
    assert [satz.start_s for satz in gesprochen.saetze] == pytest.approx([0.0, 1.15, 5.3])
    assert gesprochen.dauer_s == pytest.approx(6.3) and gesprochen.dauer_s == ton_dauer(gesprochen.wav)
    assert (gesprochen.engine, gesprochen.rueckfall) == ("stumm", False)


def test_szene_gebaut(lauf: Lauf, teile: BauteileAttrappe) -> None:
    ergebnis = szene_bauen(lauf, 2, teile.bauteile())
    clip = zeile(lauf, 2)["clip"]
    assert clip == {"datei": "szenen/s2-r0/clip.mp4", "dauer_s": ergebnis["dauer_s"], "engine": "stumm",
                    "stimme": "stumm"}
    assert ergebnis == {"nr": 2, "dauer_s": pytest.approx(24.45), "engine": "stumm"}            # 60 Woerter, 3 Pausen
    assert sorted(p.name for p in (lauf.ordner / "szenen" / "s2-r0").iterdir()) == [
        "clip.mp4", "gesprochen.json", "ton.wav"]
    assert zeile(lauf, 1)["clip"] is None


def test_ton_wird_nach_absturz_wiederverwendet(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    teile.render_fehler = OSError("Absturz")
    angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())
    _weiter(mit_stimme)
    teile.render_fehler = None
    assert szene_bauen(mit_stimme, 1, teile.bauteile())["engine"] == "elevenlabs"
    assert len(teile.von("sprechen")) == 1 and len(teile.von("rendern")) == 2
    kennung = mit_stimme.kennung.replace("-", "")[-8:]
    assert gebucht(teile) == [("sprechen", kennung, "direkt", "begonnen"), ("ergebnis", kennung, "direkt", "ok")]
    assert teile.von("sprechen")[0][1:] == ("standard", {})


def test_neuer_text_wird_neu_gesprochen(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    alt = szene_bauen(mit_stimme, 1, teile.bauteile())
    szene_setzen(mit_stimme, 1, text=szene_text(1, woerter=80), clip=None)
    neu = szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 2 and neu["dauer_s"] > alt["dauer_s"]
    assert [art for art, *_ in gebucht(teile)].count("sprechen") == 2


def test_ton_ueberlebt_eine_fortsetzung_mit_falscher_umgebung(mit_stimme: Lauf, teile: BauteileAttrappe,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """Direkt gesprochen, dann ohne den Schalter und ohne Dienst fortgesetzt, dann wieder richtig: Der alte Ton bleibt,
    bis ein neuer da ist, also wird nichts zweimal gesprochen und gebucht."""
    teile.render_fehler = RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
    angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())
    teile.render_fehler = None

    _weiter(mit_stimme)
    monkeypatch.delenv("WERKBANK_STIMME")
    teile.bereit = False
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())["grund"] == "stimme"
    _weiter(mit_stimme)
    teile.bereit, teile.sprech_fehler = True, StimmeFehler("Der Dienst antwortet nicht.")
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())["grund"] == "bau"

    _weiter(mit_stimme)
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    teile.sprech_fehler = None
    szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 2                      # der erste Ton und der gescheiterte Versuch
    assert [(art, ergebnis) for art, _, _, ergebnis in gebucht(teile)] == [("sprechen", "begonnen"), ("ergebnis", "ok")]


def test_gesperrte_angaben_zum_ton_halten(mit_stimme: Lauf, teile: BauteileAttrappe,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Ton ist vermutlich da, nur gerade nicht lesbar: anhalten statt still noch einmal bezahlen."""
    szene_bauen(mit_stimme, 1, teile.bauteile())
    szene_setzen(mit_stimme, 1, clip=None)
    echt = Path.read_bytes

    def gesperrt(pfad: Path) -> bytes:
        if pfad.name == "gesprochen.json":
            raise PermissionError(13, "geheim", str(pfad))
        return echt(pfad)

    with monkeypatch.context() as gestellt:
        gestellt.setattr(lauf_modul, "ZUGRIFF_S", 0.0)
        gestellt.setattr(Path, "read_bytes", gesperrt)
        halt = angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())
    assert halt["grund"] == "bau" and "Ton von Szene 1" in halt["satz"] and "geheim" not in halt["satz"]
    assert len(teile.von("sprechen")) == 1 and len(gebucht(teile)) == 2

    _weiter(mit_stimme)
    szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 1


@pytest.mark.parametrize("kaputt", [
    lambda daten: "{", lambda daten: "[]", lambda daten: "{}", lambda daten: json.dumps(daten | {"saetze": [1]}),
    lambda daten: json.dumps(daten | {"saetze": []}), lambda daten: json.dumps(daten | {"dauer_s": "lang"})],
    ids=["kein_json", "liste", "leer", "satz_ist_zahl", "ohne_saetze", "dauer_ist_text"])
def test_kaputte_angaben_zum_ton_stehen_im_protokoll(mit_stimme: Lauf, teile: BauteileAttrappe, kaputt: Any) -> None:
    szene_bauen(mit_stimme, 1, teile.bauteile())
    szene_setzen(mit_stimme, 1, clip=None)
    datei = mit_stimme.ordner / "szenen" / "s1-r0" / "gesprochen.json"
    datei.write_text(kaputt(json.loads(datei.read_text(encoding="utf-8"))), encoding="utf-8")
    szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 2
    assert [eintrag["nr"] for eintrag in protokoll(mit_stimme, "ton_unlesbar")] == [1]


def test_anderer_sprechweg_wird_neu_gesprochen(mit_stimme: Lauf, teile: BauteileAttrappe,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Dieselbe Stimme klingt ueber den Sprech-Dienst anders als direkt."""
    szene_bauen(mit_stimme, 1, teile.bauteile())
    szene_setzen(mit_stimme, 1, clip=None)
    monkeypatch.delenv("WERKBANK_STIMME")
    szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 2


class KaputterZaehler(Tageszaehler):
    """Laesst sich lesen, aber nichts buchen."""

    def buchen(self, *_: Any) -> None:
        raise ZaehlerFehler("PermissionError")


def test_ohne_buchung_kein_sprechen(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    bauteile = teile.bauteile()
    bauteile.zaehler = KaputterZaehler(teile.ordner)
    halt = angehalten(mit_stimme, szene_bauen, mit_stimme, 1, bauteile)
    assert halt["grund"] == "zaehler" and "Zähler" in halt["satz"] and "PermissionError" not in halt["satz"]
    assert teile.von("sprechen") == [] and teile.von("rendern") == [] and zeile(mit_stimme, 1)["clip"] is None


@pytest.mark.parametrize("direkt", [True, False])
def test_unbrauchbarer_zaehler_haelt(mit_stimme: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                     direkt: bool) -> None:
    if not direkt:
        monkeypatch.delenv("WERKBANK_STIMME")
    teile.ordner.write_text("kein Ordner", encoding="utf-8")
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())["grund"] == "zaehler"
    assert teile.von("sprechen") == []


def test_tagesgrenze_haelt_ohne_sprechen(mit_stimme: Lauf, teile: BauteileAttrappe,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "2")
    alle_bauen(mit_stimme, teile.bauteile())
    halt = mit_stimme.stand()["halt"]
    assert halt["grund"] == "tagesgrenze" and "2 Szenen" in halt["satz"]
    assert len(teile.von("sprechen")) == 2 and len(gebucht(teile)) == 4 and zeile(mit_stimme, 3)["clip"] is None


def test_stimme_nicht_bereit_haelt(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    teile.bereit = False
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())["grund"] == "stimme"
    assert teile.von("sprechen") == [] and gebucht(teile) == []


@pytest.mark.parametrize(("engine", "zeilen"), [("chatterbox", 0), ("elevenlabs", 1)])
def test_dienst_zaehlt_nur_elevenlabs(mit_stimme: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                      engine: str, zeilen: int) -> None:
    """Ueber den Dienst zeigt erst die Antwort, wer sprach; begrenzt wird, sobald es ElevenLabs war."""
    monkeypatch.delenv("WERKBANK_STIMME")
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "1")
    teile.engine = engine
    alle_bauen(mit_stimme, teile.bauteile())
    assert [z[0] for z in gebucht(teile)] == ["sprechen"] * zeilen
    assert len(teile.von("sprechen")) == (1 if zeilen else 8)
    assert (mit_stimme.stand()["halt"] is None) == (zeilen == 0)


def test_dienst_ohne_buchung_behaelt_den_ton(mit_stimme: Lauf, teile: BauteileAttrappe,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """Gesprochen ist gesprochen: Der Lauf haelt, der Ton bleibt fuer die Fortsetzung."""
    monkeypatch.delenv("WERKBANK_STIMME")
    bauteile = teile.bauteile()
    bauteile.zaehler = KaputterZaehler(teile.ordner)
    assert angehalten(mit_stimme, szene_bauen, mit_stimme, 1, bauteile)["grund"] == "zaehler"
    _weiter(mit_stimme)
    szene_bauen(mit_stimme, 1, bauteile)
    assert len(teile.von("sprechen")) == 1


@pytest.mark.parametrize(("direkt", "elevenlabs", "zeilen"), [
    (True, True, ["begonnen", "fehler"]), (False, True, ["fehler"]), (False, False, [])])
def test_sprechfehler_wird_gebucht(mit_stimme: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                   direkt: bool, elevenlabs: bool, zeilen: list[str]) -> None:
    if not direkt:
        monkeypatch.delenv("WERKBANK_STIMME")
    teile.sprech_fehler = StimmeFehler("ElevenLabs hat die Szene nicht gesprochen.", elevenlabs=elevenlabs)
    halt = angehalten(mit_stimme, szene_bauen, mit_stimme, 1, teile.bauteile())
    assert halt == {"grund": "bau", "satz": "Szene 1: ElevenLabs hat die Szene nicht gesprochen."}
    assert [z[-1] for z in gebucht(teile)] == zeilen
    assert not (mit_stimme.ordner / "szenen" / "s1-r0" / "gesprochen.json").exists()


def test_stumm_beruehrt_zaehler_nicht(lauf: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    teile.bereit = False
    alle_bauen(lauf, teile.bauteile())
    assert lauf.schritt() == "pruefung" and lauf.stand()["halt"] is None
    assert teile.von("sprechen") == [] and not teile.ordner.exists()


# --- Welche Szenen, und was ein Fehler hinterlaesst ----------------------------------------------


def test_gebaute_szene_nicht_noch_einmal(lauf: Lauf, teile: BauteileAttrappe) -> None:
    erste = szene_bauen(lauf, 1, teile.bauteile())
    teile.werkbank = {}                                         # fuer Gebautes wird nicht einmal gewartet
    assert szene_bauen(lauf, 1, teile.bauteile()) == erste
    assert len(teile.von("rendern")) == 1 and lauf.stand()["halt"] is None


def test_fehlende_clipdatei_wird_neu_gebaut(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    alle_bauen(mit_stimme, teile.bauteile())
    (mit_stimme.ordner / "szenen" / "s3-r0" / "clip.mp4").unlink()
    alle_bauen(mit_stimme, teile.bauteile())
    assert len(teile.von("rendern")) == 9 and len(teile.von("sprechen")) == 8
    assert (mit_stimme.ordner / zeile(mit_stimme, 3)["clip"]["datei"]).is_file()


def test_alle_bauen_haelt_an_der_kaputten_szene(lauf: Lauf, teile: BauteileAttrappe) -> None:
    szene_setzen(lauf, 2, text=None)
    kaputt = szene_text(4)
    kaputt["bild"]["schritte"][1]["ab_satz"] = 9
    szene_setzen(lauf, 4, text=kaputt)
    alle_bauen(lauf, teile.bauteile())
    assert [z["nr"] for z in lauf.stand()["szenen"] if z["clip"] is not None] == [1, 3]
    assert lauf.stand()["halt"]["satz"].startswith("Szene 4: Der Bildplan der Szene ist ungültig: ")

    alle_bauen(lauf, teile.bauteile())                          # angehalten: nichts passiert
    assert len(teile.von("rendern")) == 2


def test_szene_ohne_nummer_oder_text(lauf: Lauf, teile: BauteileAttrappe) -> None:
    with pytest.raises(LaufFehler, match="gibt es in diesem Lauf nicht"):
        szene_bauen(lauf, 9, teile.bauteile())
    szene_setzen(lauf, 5, text=None)
    with pytest.raises(LaufFehler, match="keinen Text"):
        szene_bauen(lauf, 5, teile.bauteile())
    assert lauf.stand()["halt"] is None


@pytest.mark.parametrize("fehler", [OSError(r"C:\geheim\index.html"), KeyError("geheim"), ValueError("geheim /x/y"),
                                    RuntimeError("geheim")])
def test_fehlertext_ohne_pfad(lauf: Lauf, teile: BauteileAttrappe, fehler: Exception) -> None:
    teile.render_fehler = fehler
    halt = angehalten(lauf, szene_bauen, lauf, 1, teile.bauteile())
    assert halt == {"grund": "bau", "satz": "Szene 1 ließ sich nicht bauen."}
    (eintrag,) = protokoll(lauf, "baufehler")
    assert (eintrag["nr"], eintrag["ausnahme"]) == (1, type(fehler).__name__)
    assert "geheim" not in (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8")


def test_falsche_laenge_ist_kein_clip(lauf: Lauf, teile: BauteileAttrappe) -> None:
    bauteile = teile.bauteile()
    bauteile.pruefen = lambda pfad: {"dauer_s": ton_dauer(pfad) - 0.6}
    assert "nicht so lang" in angehalten(lauf, szene_bauen, lauf, 1, bauteile)["satz"]
    assert zeile(lauf, 1)["clip"] is None and not list(lauf.ordner.rglob("*.mp4"))


def test_bilder_und_code_gelten_beim_bauen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lauf: Lauf,
                                           teile: BauteileAttrappe) -> None:
    """Bild und Code kommen beim Bauen noch einmal aus den erlaubten Ordnern, nicht aus dem Stand."""
    for name in ("screens", "repo"):
        (tmp_path / name).mkdir()
    (tmp_path / "screens" / "start.PNG").write_bytes(b"ein Bild")
    (tmp_path / "repo" / "x.py").write_text("neu = 1\nzeile = 2\n", encoding="utf-8")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"screens={tmp_path / 'screens'}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"repo={tmp_path / 'repo'}")
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"bild_ordner": ["screens"], "code_ordner": ["repo"]})
    for nr in (1, 2, 3):
        szene_setzen(lauf, nr, text=mit_datei(szene_text(nr)))
    szene_bauen(lauf, 1, teile.bauteile())
    seite = teile.seiten[0]
    assert seite["bild1.png"] == b"ein Bild"
    assert "neu = 1" in seite["index.html"].decode("utf-8") and "a = 1" not in seite["index.html"].decode("utf-8")

    for nr, gesperrt, wort in ((2, "bild_ordner", "Bild"), (3, "code_ordner", "Code")):
        lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"bild_ordner": ["screens"], "code_ordner": ["repo"]}
                            | {gesperrt: []})
        satz = angehalten(lauf, szene_bauen, lauf, nr, teile.bauteile())["satz"]
        assert satz.startswith(f"Szene {nr}: ") and wort in satz
        assert not any(zeichen in satz for zeichen in PFADE) and len(teile.seiten) == 1
        _weiter(lauf)


def test_clip_folie_wird_abgelehnt(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "screens").mkdir()
    (tmp_path / "screens" / "film.mp4").write_bytes(b"ein Film")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"screens={tmp_path / 'screens'}")
    szene = szene_text(1)
    szene["bild"]["schritte"][0] = {"vorlage": "clipszene", "ab_satz": 0, "datei": "screens/film.mp4"}
    szene_setzen(lauf, 1, text=szene)
    halt = angehalten(lauf, szene_bauen, lauf, 1, teile.bauteile())
    assert halt["satz"].startswith("Szene 1: ") and "Clip-Folien" in halt["satz"] and teile.seiten == []


# --- Standbilder ---------------------------------------------------------------------------------


def test_standbilder(lauf: Lauf, teile: BauteileAttrappe) -> None:
    szene_setzen(lauf, 1, text=szene_text(1, ["titel", "stichpunkte", "zitat"], uebergang="blende"))
    szene_setzen(lauf, 2, text=szene_text(2, ["titel", "stichpunkte", "zitat", "vergleich"]))
    for nr in (1, 2):
        szene_bauen(lauf, nr, teile.bauteile())
    bilder = standbilder(lauf, 1, teile.bauteile())
    # je Satz 15 Woerter: 6 s und 0,15 s Pause; die Schritte beginnen bei 0, 6,15 und 12,3 s und enden bei 24,45 s
    assert [sekunde for _, sekunde, _ in teile.von("standbild")] == pytest.approx([5.9, 12.05, 24.2])
    assert [bild.parent for bild in bilder] == [lauf.ordner / "szenen" / "s1-r0"] * 3
    assert len(set(bilder)) == 3 and all(bild.is_file() for bild in bilder)
    assert teile.von("standbild")[0][0] == lauf.ordner / "szenen" / "s1-r0" / "clip.mp4"

    teile.aufrufe.clear()
    assert len(standbilder(lauf, 2, teile.bauteile())) == 3     # vier Schritte: der erste, einer dazwischen, der letzte
    assert [sekunde for _, sekunde, _ in teile.von("standbild")] == pytest.approx([5.9, 18.2, 24.2])


def test_standbilder_nur_von_gebautem(lauf: Lauf, teile: BauteileAttrappe) -> None:
    with pytest.raises(LaufFehler, match="noch nicht gebaut"):
        standbilder(lauf, 1, teile.bauteile())
    szene_bauen(lauf, 1, teile.bauteile())

    def kaputt(*_: Any) -> None:
        raise RenderFehler("Das Standbild fehlt.")

    bauteile = teile.bauteile()
    bauteile.standbild = kaputt
    with pytest.raises(LaufFehler, match="Szene 1: Das Standbild fehlt."):
        standbilder(lauf, 1, bauteile)


# --- Zusammenfuegen ------------------------------------------------------------------------------


def geprueft(lauf: Lauf, teile: BauteileAttrappe) -> Lauf:
    """Alles gebaut, ein Befund: Als Naechstes wird zusammengefuegt."""
    alle_bauen(lauf, teile.bauteile())
    lauf.aendern(lambda stand: stand["befunde"].append({"konzept": "getroffen"}))
    assert lauf.schritt() == "zusammenfuegen"
    return lauf


def test_zusammenfuegen_nur_wenn_fertig(lauf: Lauf, teile: BauteileAttrappe) -> None:
    with pytest.raises(LaufFehler):
        video_zusammenfuegen(lauf, teile.bauteile())
    geprueft(lauf, teile)
    ergebnis = video_zusammenfuegen(lauf, teile.bauteile())
    ((clips, ziel, musik, stumm),) = teile.von("zusammenfuegen")
    assert [clip.parent.name for clip in clips] == [f"s{nr}-r0" for nr in range(1, 9)]
    assert (ziel, musik, stumm) == (lauf.ordner / "video.mp4", None, True)
    assert lauf.schritt() == "fertig"
    assert ergebnis == lauf.lesen_json("video.json")
    assert (ergebnis["datei"], ergebnis["probe"], ergebnis["titel"]) == ("video.mp4", False, "Eine Übergabe, die hält")
    assert ergebnis["zeitmarken"] == [{"zeit": "0:00", "name": "Einstieg"}] and ergebnis["dauer_s"] > 0
    assert ergebnis["hinweise"] == []
    assert lauf.stand()["video"] == {feld: ergebnis[feld] for feld in ("datei", "dauer_s", "probe")}
    # ohne Fachquellen weder Aufdruck noch Quellenkarte, auch nicht als leere Angabe
    assert set(ergebnis) == {"datei", "dauer_s", "probe", "titel", "beschreibung", "zeitmarken", "hinweise"}
    assert teile.von("karte") == teile.von("abschliessen") == []

    with pytest.raises(LaufFehler):
        video_zusammenfuegen(lauf, teile.bauteile())            # schon fertig
    assert len(teile.von("zusammenfuegen")) == 1


def test_probe_im_dateinamen(lauf: Lauf, teile: BauteileAttrappe) -> None:
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"probe": True})
    ergebnis = video_zusammenfuegen(geprueft(lauf, teile), teile.bauteile())
    assert (ergebnis["datei"], ergebnis["probe"]) == ("probe-video.mp4", True)
    assert (lauf.ordner / "probe-video.mp4").is_file() and not (lauf.ordner / "video.mp4").exists()


@pytest.mark.parametrize("stimme", ["stumm", "setup"])
def test_musik_nur_mit_stimme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                              stimme: str) -> None:
    musik = tmp_path / "musik" / "firma-a.mp3"
    musik.parent.mkdir()
    musik.write_bytes(b"Musik")
    monkeypatch.setenv("MARKETING_VIDEO_MUSIK_ORDNER", str(musik.parent))
    lauf = bis_bauen(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, stimme=stimme)))
    video_zusammenfuegen(geprueft(lauf, teile), teile.bauteile())
    ((_, _, bett, stumm),) = teile.von("zusammenfuegen")
    assert (bett, stumm) == ((None, True) if stimme == "stumm" else (musik, False))


def test_zusammenfuegen_wartet_auch(lauf: Lauf, teile: BauteileAttrappe) -> None:
    geprueft(lauf, teile)
    teile.werkbank = {}
    assert angehalten(lauf, video_zusammenfuegen, lauf, teile.bauteile())["grund"] == "werkbank"
    assert teile.von("zusammenfuegen") == [] and lauf.stand()["video"] is None


def test_fehlender_clip_oeffnet_die_szene(lauf: Lauf, teile: BauteileAttrappe) -> None:
    geprueft(lauf, teile)
    (lauf.ordner / "szenen" / "s3-r0" / "clip.mp4").unlink()
    halt = angehalten(lauf, video_zusammenfuegen, lauf, teile.bauteile())
    assert halt["grund"] == "bau" and "Szene 3" in halt["satz"] and lauf.schritt() == "bauen"
    _weiter(lauf)
    alle_bauen(lauf, teile.bauteile())
    assert lauf.schritt() == "zusammenfuegen"


@pytest.mark.parametrize(("fehler", "satz"), [
    (video_zusammen.ZusammenFehler("Szene 3 hat keinen Ton."),
     "Das Video ließ sich nicht zusammenfügen. Szene 3 hat keinen Ton."),
    (OSError(r"C:\geheim"), "Das Video ließ sich nicht zusammenfügen.")])
def test_fehler_beim_zusammenfuegen(lauf: Lauf, teile: BauteileAttrappe, fehler: Exception, satz: str) -> None:
    def werfen(*_: Any) -> None:
        raise fehler

    geprueft(lauf, teile)
    bauteile = teile.bauteile()
    bauteile.zusammenfuegen = werfen
    assert angehalten(lauf, video_zusammenfuegen, lauf, bauteile) == {"grund": "bau", "satz": satz}
    assert lauf.stand()["video"] is None and lauf.lesen_json("video.json") is None


@pytest.mark.parametrize("probe", [False, True])
@pytest.mark.parametrize("stelle", ["zusammenfuegen", "pruefen"])
def test_kein_halbes_video(lauf: Lauf, teile: BauteileAttrappe, stelle: str, probe: bool) -> None:
    """Scheitert das Verbinden mittendrin oder die Pruefung danach, bleibt kein Video liegen."""
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"probe": probe})
    geprueft(lauf, teile)
    vorher = {pfad for pfad in lauf.ordner.rglob("*") if pfad.is_file()}
    bauteile = teile.bauteile()

    def halb(clips: list[Path], ziel: Path, musik: Path | None, stumm: bool) -> None:
        ziel.write_bytes(b"halb")
        if stelle == "zusammenfuegen":
            raise video_zusammen.ZusammenFehler("Das Verbinden der Clips ist gescheitert.")

    def pruefen(pfad: Path) -> dict:
        raise RenderFehler("Die Datei ist nicht lesbar.")

    bauteile.zusammenfuegen, bauteile.pruefen = halb, pruefen
    assert angehalten(lauf, video_zusammenfuegen, lauf, bauteile)["grund"] == "bau"
    neu = {pfad.name for pfad in lauf.ordner.rglob("*") if pfad.is_file() and pfad not in vorher}
    assert neu <= {"stand.sperre", "protokoll.sperre", "protokoll.jsonl"}


def test_hinweis_bei_verschiedenen_stimmen(lauf: Lauf, teile: BauteileAttrappe) -> None:
    alle_bauen(lauf, teile.bauteile())
    for nr in range(1, 9):
        szene_setzen(lauf, nr, clip=zeile(lauf, nr)["clip"] | {"engine": "chatterbox" if nr == 3 else "elevenlabs"})
    ergebnis = video_zusammenfuegen(geprueft(lauf, teile), teile.bauteile())
    assert ergebnis["hinweise"] == lauf.lesen_json("video.json")["hinweise"] == [
        "Nicht alle Szenen haben dieselbe Stimme: 7 Szenen mit ElevenLabs, 1 Szene mit Chatterbox."]


def test_zu_kurzes_video_bleibt_nicht_liegen(lauf: Lauf, teile: BauteileAttrappe) -> None:
    geprueft(lauf, teile)
    bauteile = teile.bauteile()
    bauteile.zusammenfuegen = lambda clips, ziel, musik, stumm: teile._zusammenfuegen(clips[:-1], ziel, musik, stumm)
    halt = angehalten(lauf, video_zusammenfuegen, lauf, bauteile)
    assert halt["grund"] == "bau" and "nicht so lang" in halt["satz"]
    assert not (lauf.ordner / "video.mp4").exists() and lauf.stand()["video"] is None


def quellenkopf(**felder: Any) -> dict[str, Any]:
    return {"titel": "Leitfaden Beispiel 2024", "herausgeber": "Muster GmbH", "jahr": "2024"} | felder


def test_karte_nennt_je_quelle_eine_zeile() -> None:
    assert karten_zeilen([quellenkopf()]) == ["Muster GmbH (2024): Leitfaden Beispiel 2024"]
    sechs = karten_zeilen([quellenkopf(jahr=str(2020 + nr)) for nr in range(6)])
    assert len(sechs) == 6 and sechs[-1].startswith("Muster GmbH (2025)")


@pytest.mark.parametrize(("zahl", "rest"), [(7, 2), (8, 3), (12, 7)])
def test_karte_mit_zu_vielen_quellen_verweist_aufs_blatt(zahl: int, rest: int) -> None:
    zeilen = karten_zeilen([quellenkopf(jahr=str(2000 + nr)) for nr in range(1, zahl + 1)])
    assert zeilen[:-1] == [f"Muster GmbH (200{nr}): Leitfaden Beispiel 2024" for nr in range(1, 6)]
    assert zeilen[-1] == f"und {rest} weitere, siehe Quellenblatt"


LANGER_TITEL = "Handbuch für die Übergabe am Morgen und am Abend in Betrieben mit mehreren Schichten " * 4
LANGER_VERBAND = "Musterverband der Betriebe und Werkstätten mit mehreren Schichten " * 4


def karten_eintrag(**felder: Any) -> str:
    (eintrag,) = karten_zeilen([quellenkopf(**felder)])
    return eintrag


def ganze_woerter(gezeigt: str, text: str) -> bool:
    """Ob ``gezeigt`` vor dem Auslassungszeichen aus den ersten Woertern von ``text`` besteht."""
    woerter = gezeigt.removesuffix("…").split()
    return bool(woerter) and woerter == text.split()[:len(woerter)]


def test_karte_nutzt_die_breite_und_eine_zweite_zeile() -> None:
    """Was in zwei Zeilen passt, steht ungekuerzt da, umbrochen zwischen zwei Woertern."""
    titel = LANGER_TITEL[:85].strip()
    eintrag = karten_eintrag(titel=titel, herausgeber="Musterverband der Betriebe und Werkstätten")
    assert eintrag.count("\n") == 1 and "…" not in eintrag
    assert eintrag.replace("\n", " ") == f"Musterverband der Betriebe und Werkstätten (2024): {titel}"
    assert len(eintrag.split("\n")[0]) > 75


def test_karte_kuerzt_den_titel_am_wort() -> None:
    eintrag = karten_eintrag(titel=LANGER_TITEL)
    assert eintrag.count("\n") == 1 and eintrag.endswith("…") and len(eintrag) > 150
    assert ganze_woerter(eintrag.replace("\n", " ").removeprefix("Muster GmbH (2024): "), LANGER_TITEL)


def test_langer_herausgeber_wird_am_wort_gekuerzt_und_laesst_dem_titel_eine_zeile() -> None:
    for titel in ("Leitfaden Beispiel 2024", LANGER_TITEL):
        eintrag = karten_eintrag(herausgeber=LANGER_VERBAND, titel=titel)
        herausgeber, _, rest = eintrag.replace("\n", " ").partition(" (2024): ")
        assert eintrag.count("\n") == 1 and herausgeber.endswith("…") and ganze_woerter(herausgeber, LANGER_VERBAND)
        assert ganze_woerter(rest, titel) and len(rest) >= min(len(titel), 60)
    assert "Leitfaden Beispiel 2024" in karten_eintrag(herausgeber=LANGER_VERBAND).replace("\n", " ")


def test_vor_dem_auslassungszeichen_steht_kein_satzzeichen() -> None:
    eintrag = karten_eintrag(titel="Übergabe, " * 60)
    assert eintrag.endswith("Übergabe…")


@pytest.mark.parametrize(("feld", "gezeigt"), [
    ("Muster GmbH. Mitgewirkt haben drei Betriebe aus der Region.", "Muster GmbH"),
    ("Muster AG. Mitgewirkt haben drei Betriebe", "Muster AG"),
    ("Amt Muster, Stand 2024. Mitgewirkt haben drei Betriebe", "Amt Muster, Stand 2024"),
    ("Muster GmbH.\nMitgewirkt haben drei Betriebe", "Muster GmbH"),
    ("Muster GmbH.", "Muster GmbH."),
    ("Musterverband e. V.", "Musterverband e. V."),
    ("Musterverband e. V. Mitgewirkt haben drei Betriebe.", "Musterverband e. V."),
    ("Musterverband e.V. Mitgewirkt haben drei Betriebe.", "Musterverband e.V."),
    ("Musterverband e. V. und Muster GmbH", "Musterverband e. V. und Muster GmbH"),
    ("Muster GmbH & Co. KG", "Muster GmbH & Co. KG"),
    ("Verlag Dr. Muster. Zweite Fassung", "Verlag Dr. Muster"),
    ("Muster 2.0 GmbH", "Muster 2.0 GmbH"),
    *((name, name) for name in (
        "Dt. Ges. für Muster", "Bundesinst. für Muster", "Arbeitsgem. Muster", "Med. Verlag Muster", "Akad. Muster",
        "Muster bzw. Beispiel GmbH", "Muster GmbH, 12. Auflage", "Prof. Dr. Muster", "Muster GmbH. und andere"))])
def test_vom_herausgeber_zaehlt_der_erste_satz(feld: str, gezeigt: str) -> None:
    """Auch wenn alles in die Zeile passte. Eine Abkuerzung beendet keinen Satz: Lieber steht zu viel da als „Dt“."""
    assert karten_eintrag(herausgeber=feld) == f"{gezeigt} (2024): Leitfaden Beispiel 2024"


def test_ein_wort_laenger_als_die_zeile_verschwindet_nicht() -> None:
    """Nur hier geht der Schnitt mitten durch: An einer Wortgrenze bliebe vom Titel nichts uebrig."""
    eintrag = karten_eintrag(titel="x" * 500)
    assert eintrag.startswith("Muster GmbH (2024):") and eintrag.count("x") > 60 and eintrag.endswith("x…")
    assert karten_eintrag(titel="Leitfaden " + "x" * 500) == "Muster GmbH (2024): Leitfaden…"
    assert karten_eintrag(herausgeber="x" * 500).endswith("x… (2024):\nLeitfaden Beispiel 2024")


@pytest.mark.parametrize("zeichen", ["\n", "\r\n", "\t", "\x00", "\x1b", "\x85", "\u2028", " \n\n "])
def test_karte_ohne_umbruch_und_steuerzeichen(zeichen: str) -> None:
    kopf = quellenkopf(titel=f"Leitfaden{zeichen}Beispiel{zeichen}", herausgeber=f"Muster{zeichen}GmbH")
    (zeile,) = karten_zeilen([kopf])
    assert zeile == "Muster GmbH (2024): Leitfaden Beispiel"


@pytest.mark.parametrize("zeichen", ["\u00ad", "\u200b", "\u202e", "\ufeff"])
def test_karte_streicht_formatzeichen_ersatzlos(zeichen: str) -> None:
    """Ein weiches Trennzeichen steht mitten im Wort; ein Leerzeichen dafuer zerrisse es."""
    (zeile,) = karten_zeilen([quellenkopf(titel=f"Leit{zeichen}faden", herausgeber=f"Mus{zeichen}ter GmbH")])
    assert zeile == "Muster GmbH (2024): Leitfaden"


# --- Bildfilm ------------------------------------------------------------------------------------


@pytest.fixture
def film(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Ein stummer Bildfilm, sechs Szenen mit Text; die drei Bilder wechseln sich ab."""
    return bis_bauen(bildlauf(tmp_path, monkeypatch), szenen=6)


@pytest.fixture
def film_mit_stimme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Wie ``film``, aber gesprochen, und zwar direkt ueber ElevenLabs."""
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    return bis_bauen(bildlauf(tmp_path, monkeypatch, stimme="setup"), szenen=6)


def bild_bauen(lauf: Lauf, teile: BauteileAttrappe, bauteile: Bauteile | None = None) -> None:
    """Der Schritt ``bauen`` eines Bildfilms; haelt der Lauf, kommt ``Angehalten``."""
    bauteile = bauteile or teile.bauteile()
    bauen.ton_vorab(lauf, bauteile)
    bauen.bestand_holen(lauf, bauteile)
    alle_bauen(lauf, bauteile)
    if lauf.stand()["halt"] is not None:
        raise Angehalten(lauf.stand()["halt"]["satz"])


def quelle(lauf: Lauf, name: str) -> Path:
    return next(Path(bild["quelle"]) for bild in vorgaben(lauf)["bestand"] if bild["name"] == name)


def test_bildszene_aus_bild_ebenen_und_ton(film: Lauf, teile: BauteileAttrappe,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    tafel = {"art": "tafel", "ab_satz": 0, "ueberschrift": "Ablauf", "punkte": ["Schreiben", "Lesen"]}
    szene_setzen(film, 2, text=zeile(film, 2)["text"] | szene_bild(2, einblendung=tafel))
    bauteile, gesehen = teile.bauteile(), []

    def bildszene(bild: Path, ebenen: Any, ton: Path, dauer_s: float, ziel: Path) -> None:
        gesehen.append((bild.is_file(), [ebene.datei.is_file() for ebene in ebenen]))       # danach sind sie weg
        teile._bildszene(bild, ebenen, ton, dauer_s, ziel)

    bauteile.bildszene = bildszene
    bild_bauen(film, teile, bauteile)
    aufrufe = teile.von("bildszene")
    assert [bild for bild, *_ in aufrufe] == [film.ordner / "medien" / f"bestand-{name}.jpg"
                                              for name in ("werkbank-weit", "werkbank-nah", "regal") * 2]
    assert gesehen == [(True, []), (True, [True] * 3), *[(True, [])] * 4]

    _, ebenen, ton, dauer_s, ziel = aufrufe[1]
    ordner = film.ordner / "szenen" / "s2-r0"
    gesprochen = json.loads((ordner / "gesprochen.json").read_text(encoding="utf-8"))
    assert (ton, ziel) == (ordner / "ton.wav", ordner / "clip.mp4")
    assert dauer_s == gesprochen["dauer_s"] == pytest.approx(ton_dauer(ton))
    soll = bildfilm.auftritte(zeile(film, 2)["text"]["bildplan"], [bauen.Satz(**satz) for satz in gesprochen["saetze"]],
                              dauer_s)
    assert [(e.start_s, e.ende_s) for e in ebenen] == [(a.start_s, a.ende_s) for a in soll]
    assert zeile(film, 2)["clip"] == {"datei": "szenen/s2-r0/clip.mp4", "dauer_s": pytest.approx(24.45),
                                      "engine": "stumm", "stimme": "stumm"}
    assert sorted(p.name for p in ordner.iterdir()) == ["clip.mp4", "gesprochen.json", "ton.wav"]
    assert teile.von("rendern") == [] and film.schritt() == "pruefung"


def test_gemessene_dauer_der_bildszene(film: Lauf, teile: BauteileAttrappe) -> None:
    bauteile = teile.bauteile()
    bauteile.pruefen = lambda pfad: {"dauer_s": ton_dauer(pfad) - 0.4}
    bild_bauen(film, teile, bauteile)
    assert zeile(film, 1)["clip"]["dauer_s"] == pytest.approx(24.05)

    szene_setzen(film, 1, clip=None)
    bauteile.pruefen = lambda pfad: {"dauer_s": ton_dauer(pfad) - 0.6}
    halt = angehalten(film, bild_bauen, film, teile, bauteile)
    assert halt["grund"] == "bau" and "nicht so lang" in halt["satz"]
    assert zeile(film, 1)["clip"] is None and not (film.ordner / "szenen" / "s1-r0" / "clip.mp4").exists()


def test_gebaute_bildszene_nicht_noch_einmal(film: Lauf, teile: BauteileAttrappe) -> None:
    bild_bauen(film, teile)
    alle_bauen(film, teile.bauteile())
    bild_bauen(film, teile)
    assert len(teile.von("bildszene")) == 6


def test_ein_bild_wird_nur_einmal_eingetragen(film: Lauf, teile: BauteileAttrappe,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    for nr in (1, 3, 5):
        szene_setzen(film, nr, text=zeile(film, nr)["text"] | szene_bild(nr, "regal"))
    eingetragen, eintragen = [], medien.bestand_eintragen
    monkeypatch.setattr(bauen, "bestand_eintragen",
                        lambda lauf, name, roh: (eingetragen.append(name), eintragen(lauf, name, roh))[1])
    bild_bauen(film, teile)
    bauen.bestand_holen(film, teile.bauteile())
    assert sorted(eingetragen) == ["regal", "werkbank-nah", "werkbank-weit"]
    assert {(e["weg"], e["preis"]) for e in medien.bestellungen(film)} == {("bestand", 0)}

    szene_setzen(film, 1, clip=None)                            # beschaedigt: neu aus dem Bestand
    (film.ordner / "medien" / "bestand-regal.jpg").write_bytes(b"kaputt")
    bild_bauen(film, teile)
    assert eingetragen.count("regal") == 2 and len(medien.bestellungen(film)) == 3


@pytest.mark.parametrize("weg", [False, True])
def test_geaendertes_bild_haelt_den_lauf_und_nennt_es(film: Lauf, teile: BauteileAttrappe, weg: bool) -> None:
    datei = quelle(film, "werkbank-weit")
    if weg:
        datei.unlink()
    else:
        malen(datei, 1920, 1080, farbe=(9, 9, 9))
    halt = angehalten(film, bauen.bestand_holen, film, teile.bauteile())
    assert halt["grund"] == "medien" and "werkbank-weit" in halt["satz"]
    assert not any(zeichen in halt["satz"] for zeichen in PFADE)
    assert teile.von("bildszene") == []


def test_ungebrauchtes_bild_haelt_nicht(film: Lauf, teile: BauteileAttrappe) -> None:
    for nr in (3, 6):
        szene_setzen(film, nr, text=zeile(film, nr)["text"] | szene_bild(nr, "werkbank-weit"))
    quelle(film, "regal").unlink()
    bild_bauen(film, teile)
    assert film.schritt() == "pruefung"
    assert sorted(e["datei"] for e in medien.bestellungen(film)) == [
        "medien/bestand-werkbank-nah.jpg", "medien/bestand-werkbank-weit.jpg"]


@pytest.mark.parametrize("fehler", [LaufFehler("Das Bild ist fast leer."), RuntimeError(r"C:\geheim")])
def test_eintragen_scheitert(film: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                             fehler: Exception) -> None:
    def werfen(*_: Any) -> str:
        raise fehler

    monkeypatch.setattr(bauen, "bestand_eintragen", werfen)
    halt = angehalten(film, bauen.bestand_holen, film, teile.bauteile())
    assert halt["grund"] == "medien" and "geheim" not in halt["satz"]
    if isinstance(fehler, LaufFehler):
        assert halt["satz"] == "Bild werkbank-weit: Das Bild ist fast leer."
    else:
        assert [z["ausnahme"] for z in protokoll(film, "medienfehler")] == ["RuntimeError"]


def test_eingetragen_gilt_nur_eine_unversehrte_datei(film: Lauf, teile: BauteileAttrappe,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(medien, "_pruefsumme", lambda datei: "")        # so steht es im Buch, wenn das Lesen scheitert
    halt = angehalten(film, bauen.bestand_holen, film, teile.bauteile())
    assert halt["grund"] == "medien" and "werkbank-weit" in halt["satz"]


def test_bild_verschwindet_vor_dem_bau(film_mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    """Kein anderes rueckt nach, und ohne Bild wird auch nichts gesprochen."""
    halt = angehalten(film_mit_stimme, szene_bauen, film_mit_stimme, 1, teile.bauteile())
    assert halt["grund"] == "medien" and "werkbank-weit" in halt["satz"]
    assert teile.von("sprechen") == [] and teile.von("bildszene") == []


@pytest.mark.parametrize("fehler", [RenderFehler("Eine Bildszene ließ sich nicht rendern."), OSError(r"C:\geheim")])
def test_bildszene_scheitert_und_raeumt_auf(film: Lauf, teile: BauteileAttrappe, fehler: Exception) -> None:
    titel = {"art": "titel", "titel": "Die Übergabe", "unterzeile": ""}
    szene_setzen(film, 1, text=zeile(film, 1)["text"] | szene_bild(1, einblendung=titel))
    ordner = film.ordner / "szenen" / "s1-r0"
    bauteile, da = teile.bauteile(), []

    def halb(bild: Path, ebenen: Any, ton: Path, dauer_s: float, ziel: Path) -> None:
        da.append((ordner / "bau").is_dir())
        ziel.write_bytes(b"halb")
        raise fehler

    bauteile.bildszene = halb
    halt = angehalten(film, bild_bauen, film, teile, bauteile)
    assert halt["grund"] == "bau" and halt["satz"].startswith("Szene 1") and "geheim" not in halt["satz"]
    assert da == [True] and sorted(p.name for p in ordner.iterdir()) == ["gesprochen.json", "ton.wav"]
    _weiter(film)
    bild_bauen(film, teile)
    assert film.schritt() == "pruefung"


@pytest.mark.parametrize("halt_bei", ["bild", "bau"])
def test_ton_wird_nach_einem_halt_nicht_noch_einmal_bezahlt(film_mit_stimme: Lauf, teile: BauteileAttrappe,
                                                            halt_bei: str) -> None:
    lauf, datei = film_mit_stimme, quelle(film_mit_stimme, "regal")
    inhalt = datei.read_bytes()
    bauen.ton_vorab(lauf, teile.bauteile())
    assert len(teile.von("sprechen")) == 6
    if halt_bei == "bild":
        datei.unlink()
    else:
        teile.bild_fehler = RenderFehler("Eine Bildszene ließ sich nicht rendern.")
    assert angehalten(lauf, bild_bauen, lauf, teile)["grund"] == {"bild": "medien", "bau": "bau"}[halt_bei]

    datei.write_bytes(inhalt)
    teile.bild_fehler = None
    _weiter(lauf)
    bild_bauen(lauf, teile)
    assert lauf.schritt() == "pruefung"
    gesprochen = [text for text, *_ in teile.von("sprechen")]
    assert gesprochen == [szene["text"]["sprechtext"] for szene in lauf.stand()["szenen"]]
    assert [art for art, *_ in gebucht(teile)].count("sprechen") == 6


@pytest.mark.parametrize("mangel", ["bild weg", "bild anders", "bildplan", "bestellbuch"])
def test_mangel_faellt_vor_dem_bezahlten_sprechen_auf(film_mit_stimme: Lauf, teile: BauteileAttrappe,
                                                      mangel: str) -> None:
    lauf, grund, wort = film_mit_stimme, "medien", "regal"
    if mangel == "bild weg":
        quelle(lauf, "regal").unlink()
    elif mangel == "bild anders":
        malen(quelle(lauf, "regal"), 1920, 1080, farbe=(9, 9, 9))
    elif mangel == "bildplan":
        grund, wort = "bau", "Szene 6: Bildplan"
        szene_setzen(lauf, 6, text=zeile(lauf, 6)["text"] | szene_bild(6, "lager"))
    else:
        wort = ""
        (lauf.ordner / "medien").mkdir()
        (lauf.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    halt = angehalten(lauf, bauen.ton_vorab, lauf, teile.bauteile())
    assert halt["grund"] == grund and wort in halt["satz"]
    assert teile.von("sprechen") == [] and gebucht(teile) == []


def test_sperren_gelten_auch_fuer_den_ton_vorab(film_mit_stimme: Lauf, teile: BauteileAttrappe,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    teile.bereit = False
    assert angehalten(film_mit_stimme, bauen.ton_vorab, film_mit_stimme, teile.bauteile())["grund"] == "stimme"
    _weiter(film_mit_stimme)
    teile.bereit = True
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "2")
    assert angehalten(film_mit_stimme, bauen.ton_vorab, film_mit_stimme, teile.bauteile())["grund"] == "tagesgrenze"
    assert len(teile.von("sprechen")) == 2
    _weiter(film_mit_stimme)
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "9")
    bauen.ton_vorab(film_mit_stimme, teile.bauteile())
    assert len(teile.von("sprechen")) == 6


def test_halt_waehrend_des_sprechens_stoppt_die_naechste_szene(film_mit_stimme: Lauf,
                                                               teile: BauteileAttrappe) -> None:
    bauteile = teile.bauteile()

    def sprechen(*args: Any, **angaben: Any) -> Any:
        film_mit_stimme.halten("betreiber", "Bitte warten.")
        return teile._sprechen(*args, **angaben)

    bauteile.sprechen = sprechen
    assert angehalten(film_mit_stimme, bauen.ton_vorab, film_mit_stimme, bauteile)["grund"] == "betreiber"
    assert len(teile.von("sprechen")) == 1


def test_abgeschnittener_ton_haelt(film_mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    """ffmpeg fuellte das Fehlende mit Stille auf, am Clip fiele es nicht auf. Neu bezahlt wird es nicht von selbst."""
    bauen.ton_vorab(film_mit_stimme, teile.bauteile())
    ton = film_mit_stimme.ordner / "szenen" / "s3-r0" / "ton.wav"
    ton.write_bytes(ton.read_bytes()[:-200_000])
    halt = angehalten(film_mit_stimme, bild_bauen, film_mit_stimme, teile)
    assert halt["grund"] == "bau" and halt["satz"].startswith("Szene 3: ") and "Ton" in halt["satz"]
    assert "szenen/s3-r0/ton.wav" in halt["satz"] and str(film_mit_stimme.ordner) not in halt["satz"]
    assert len(teile.von("sprechen")) == 6 and teile.von("bildszene") == []

    ton.unlink()                                        # was der Satz raet, hilft auch
    _weiter(film_mit_stimme)
    bild_bauen(film_mit_stimme, teile)
    assert len(teile.von("sprechen")) == 7 and film_mit_stimme.schritt() == "pruefung"


def zurueckgegeben(lauf: Lauf, teile: BauteileAttrappe, nr: int = 2, **text: Any) -> None:
    """Der Film ist gebaut, und Szene ``nr`` kam vom Pruefer zurueck; ``text`` nennt, was an ihr neu ist."""
    bild_bauen(lauf, teile)
    assert len(teile.von("sprechen")) == 6
    szene_setzen(lauf, nr, text=zeile(lauf, nr)["text"] | text, runde=1, clip=None)


def test_zurueckgegebene_szene_mit_gleichem_text_behaelt_ihren_ton(film_mit_stimme: Lauf,
                                                                   teile: BauteileAttrappe) -> None:
    """Nur das Bild entsteht neu: keine Stimme, keine Buchung, und ob sie bereit waere, ist egal."""
    zurueckgegeben(film_mit_stimme, teile)
    buch, teile.bereit = gebucht(teile), False
    bild_bauen(film_mit_stimme, teile)
    assert len(teile.von("sprechen")) == 6 and gebucht(teile) == buch
    assert zeile(film_mit_stimme, 2)["clip"]["datei"] == "szenen/s2-r1/clip.mp4"
    assert zeile(film_mit_stimme, 2)["clip"]["engine"] == "elevenlabs"
    erste, zweite = (film_mit_stimme.ordner / "szenen" / f"s2-r{runde}" for runde in (0, 1))
    assert sorted(p.name for p in zweite.iterdir()) == ["clip.mp4", "gesprochen.json", "ton.wav"]
    for name in ("gesprochen.json", "ton.wav"):
        assert (erste / name).read_bytes() == (zweite / name).read_bytes()


def test_zurueckgegebene_szene_mit_neuem_text_wird_einmal_gesprochen(film_mit_stimme: Lauf,
                                                                     teile: BauteileAttrappe) -> None:
    neu = "So geht es besser. Und so bleibt es auch."
    zurueckgegeben(film_mit_stimme, teile, sprechtext=neu)
    bild_bauen(film_mit_stimme, teile)
    assert [text for text, *_ in teile.von("sprechen")][6:] == [neu]


def test_zurueckgegebene_szene_wird_bei_anderem_sprechweg_neu_gesprochen(film_mit_stimme: Lauf,
                                                                         teile: BauteileAttrappe,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    zurueckgegeben(film_mit_stimme, teile)
    monkeypatch.delenv("WERKBANK_STIMME")
    bauen.ton_vorab(film_mit_stimme, teile.bauteile())
    assert len(teile.von("sprechen")) == 7

    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")         # zurueckgestellt gilt wieder der Ton der ersten Runde
    bild_bauen(film_mit_stimme, teile)
    assert len(teile.von("sprechen")) == 7


@pytest.mark.parametrize("runde", [0, 1])
def test_abgeschnittener_ton_einer_zurueckgegebenen_szene_haelt(film_mit_stimme: Lauf, teile: BauteileAttrappe,
                                                                runde: int) -> None:
    """Der Satz nennt die Datei, an der es liegt. Ist sie geloescht, wird einmal gesprochen, und auch das nur, wenn aus
    der ersten Runde kein ganzer Ton mehr da ist."""
    zurueckgegeben(film_mit_stimme, teile)
    if runde == 1:
        bauen.ton_vorab(film_mit_stimme, teile.bauteile())
    ton = film_mit_stimme.ordner / "szenen" / f"s2-r{runde}" / "ton.wav"
    ton.write_bytes(ton.read_bytes()[:-200_000])
    for _ in range(2):                                          # auch beim zweiten Mal kostet es nichts
        halt = angehalten(film_mit_stimme, bild_bauen, film_mit_stimme, teile)
        assert f"szenen/s2-r{runde}/ton.wav" in halt["satz"] and len(teile.von("sprechen")) == 6
        _weiter(film_mit_stimme)
    ton.unlink()
    bild_bauen(film_mit_stimme, teile)
    assert len(teile.von("sprechen")) == 7 - runde and film_mit_stimme.schritt() == "pruefung"


@pytest.mark.parametrize("fehlt", ["ton.wav", "gesprochen.json"])
def test_ohne_ton_der_ersten_runde_wird_gesprochen(film_mit_stimme: Lauf, teile: BauteileAttrappe,
                                                   fehlt: str) -> None:
    zurueckgegeben(film_mit_stimme, teile)
    (film_mit_stimme.ordner / "szenen" / "s2-r0" / fehlt).unlink()
    bild_bauen(film_mit_stimme, teile)
    assert len(teile.von("sprechen")) == 7


def test_folienfilm_spricht_eine_zurueckgegebene_szene_wie_bisher(mit_stimme: Lauf, teile: BauteileAttrappe) -> None:
    szene_bauen(mit_stimme, 1, teile.bauteile())
    szene_setzen(mit_stimme, 1, runde=1, clip=None)
    szene_bauen(mit_stimme, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 2


def test_bildschritte_unter_der_bausperre(film: Lauf, teile: BauteileAttrappe,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bauen, "SPERRE_WARTEN_S", 0.0)
    for schritt in (bauen.ton_vorab, bauen.bestand_holen):
        with sperre(film.ordner.parent / "bau.sperre"):
            assert angehalten(film, schritt, film, teile.bauteile())["grund"] == "werkbank"
        _weiter(film)
        teile.werkbank = {}
        assert angehalten(film, schritt, film, teile.bauteile())["grund"] == "werkbank"
        _weiter(film)
        teile.werkbank = None
    assert not list(film.ordner.rglob("ton.wav")) and medien.bestellungen(film) == []


def test_folienfilm_kennt_die_bildschritte_nicht(lauf: Lauf, teile: BauteileAttrappe) -> None:
    teile.werkbank = {}                                         # nicht einmal gewartet wird
    bauen.ton_vorab(lauf, teile.bauteile())
    bauen.bestand_holen(lauf, teile.bauteile())
    assert teile.aufrufe == [] and lauf.stand()["halt"] is None and not (lauf.ordner / "szenen").exists()


def test_bildfilm_wird_zusammengefuegt(film: Lauf, teile: BauteileAttrappe) -> None:
    bild_bauen(film, teile)
    film.aendern(lambda stand: stand["befunde"].append({"konzept": "getroffen"}))
    ergebnis = video_zusammenfuegen(film, teile.bauteile())
    assert film.schritt() == "fertig" and ergebnis["dauer_s"] == pytest.approx(6 * 24.45)


def test_vom_bildfilm_gibt_es_keine_standbilder(film: Lauf, teile: BauteileAttrappe) -> None:
    bild_bauen(film, teile)
    assert standbilder(film, 1, teile.bauteile()) == [] and teile.von("standbild") == []


# --- Echte Bauteile ------------------------------------------------------------------------------


def test_kein_bauteil_hat_eine_vorgabe() -> None:
    """Sonst fragte ein Test, der eines vergisst, still den echten Dienst."""
    assert [feld.name for feld in dataclasses.fields(Bauteile) if feld.default is not dataclasses.MISSING
            or feld.default_factory is not dataclasses.MISSING] == []


def test_echte_bauteile_ohne_aufruf(monkeypatch: pytest.MonkeyPatch) -> None:
    def verboten(*_: Any, **__: Any) -> None:
        raise AssertionError("echt() darf nichts aufrufen")

    monkeypatch.setattr(subprocess, "Popen", verboten)
    monkeypatch.setattr(bauteile_modul.urllib.request, "urlopen", verboten)
    monkeypatch.setattr(Tageszaehler, "stand", verboten)
    teile = vars(Bauteile.echt())
    assert isinstance(teile["quellen"], medien.Quellen)
    assert isinstance(teile["personen"], Personen)
    assert all(callable(teil) for name, teil in teile.items() if name not in ("zaehler", "quellen", "personen"))


@pytest.mark.parametrize(("clip_s", "dauer_s", "faktor"), [(5, 6, "1.2000"), (5, 9, "1.4000"), (5, 4, "1.0000")])
def test_clip_zuschneiden_dehnt_hoechstens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clip_s: float,
                                           dauer_s: float, faktor: str) -> None:
    gerufen: list[list[str]] = []
    monkeypatch.setattr(video_rendern, "pruefen", lambda _: {"dauer_s": clip_s})
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *_: gerufen.append(args) or 0)
    quelle, ziel = tmp_path / "a.mp4", tmp_path / "b.mp4"
    bauteile_modul._clip_zuschneiden(quelle, ziel, dauer_s)
    soll = video_rendern.clip_argumente(quelle, ziel, 0.0, dauer_s)
    ort = soll.index("-vf") + 1
    soll[ort] = f"setpts={faktor}*PTS,{soll[ort]}"
    assert gerufen == [soll]
    monkeypatch.setattr(video_rendern, "_lauf", lambda *_: 1)
    with pytest.raises(RenderFehler):
        bauteile_modul._clip_zuschneiden(quelle, ziel, dauer_s)


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg fehlt")
def test_clip_zuschneiden_mit_ffmpeg(tmp_path: Path) -> None:
    """Ein Clip von 1 s auf 2 s: gedehnt auf 1,4 s, danach steht sein letztes Bild."""
    quelle, ziel = tmp_path / "a.mp4", tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=1",
                    "-pix_fmt", "yuv420p", str(quelle)], check=True, stdin=subprocess.DEVNULL)
    bauteile_modul._clip_zuschneiden(quelle, ziel, 2.0)
    gemessen = video_rendern.pruefen(ziel)
    assert gemessen["dauer_s"] == pytest.approx(2.0, abs=0.05)
    assert (gemessen["breite"], gemessen["hoehe"]) == (1920, 1080)


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg fehlt")
def test_stumm_zusammenfuegen_mit_ffmpeg(tmp_path: Path) -> None:
    """Stille Clips im Einheitsformat verbinden: Eine Lautheitsmessung scheiterte an ihnen."""
    clips = []
    for nr in (1, 2):
        clip = tmp_path / f"s{nr}'r0" / "clip.mp4"              # ein Hochkomma im Pfad gehoert maskiert
        clip.parent.mkdir()
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=30:d=1",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)], check=True, stdin=subprocess.DEVNULL)
        clips.append(clip)
    ziel = tmp_path / "video.mp4"
    bauteile_modul._zusammenfuegen(clips, ziel, None, True)
    gemessen = video_rendern.pruefen(ziel)
    assert gemessen["ton"] is True and gemessen["dauer_s"] == pytest.approx(2.0, abs=0.15)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["s1'r0", "s2'r0", "video.mp4"]

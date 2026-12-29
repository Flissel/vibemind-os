"""Abnahme des Bildfilms ohne Modell: vom Befehl ``neu`` ueber den Trockenlauf bis zu Quellenblatt und Bericht.

Gebaut wird mit ``BauteileAttrappe``, nur die letzten beiden Tests rendern mit dem echten ffmpeg. Auf dem echten Weg
(ohne ``--trocken``) spielt ``Bildrollen`` das Modell und ``QuellenAttrappe`` den Bilddienst. Kein Netz, keine
Bestellung.
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import shutil
import wave
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.marketing.workers.video_stimme import Gesprochen
from spaces.video.regie.werkzeuge import ablauf, bauen, bauteile, medien, trocken
from spaces.video.regie.werkzeuge.bericht import BERICHT_DATEN, BERICHT_TEXT
from spaces.video.regie.werkzeuge.lauf import FERTIG, Lauf
from spaces.video.regie.werkzeuge.quellenblatt import QUELLENBLATT
from spaces.video.tests.regie_werkzeug_hilfe import (QUELLE_1, QUELLE_2, BauteileAttrappe, Rollen, _nichts_vom_rechner,
                                                     ablage, angelegt, befehl, bestand_ordner, blatt, eingetragen,
                                                     im_prozess, lauf_vorbereiten, los, malen, szene_bild, teile,
                                                     ton_dauer)

# Fixtures, pytest findet sie ueber den Namen
__all__ = ["_nichts_vom_rechner", "ablage", "eingetragen", "im_prozess", "teile"]


def bildfilm(eingetragen: Path, *quellen: str, bilder: tuple[str, ...] = ("werkbank-weit", "werkbank-nah", "regal"),
             minuten: int = 2) -> Lauf:
    """Ein Bildfilm, wie ihn der Befehl ``neu`` anlegt, mit einem Bestand aus ``bilder``."""
    ordner = bestand_ordner(eingetragen, bilder)
    return angelegt(eingetragen, *quellen, schalter=("--machart", "bild", "--bestand", str(ordner), "--minuten",
                                                     str(minuten)))


def plaene(lauf: Lauf) -> list[dict[str, Any]]:
    return [szene["text"]["bildplan"] for szene in lauf.stand()["szenen"]]


# --- Ein ganzer Lauf ueber den echten Werkzeug-Server ----------------------------------------------


def test_trockenlauf_baut_einen_bildfilm_ohne_modell_und_ohne_bestellung(
        eingetragen: Path, teile: BauteileAttrappe, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ordner = bestand_ordner(tmp_path)
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--bestand", str(ordner), "--minuten", "2"))
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    stand = lauf.stand()
    assert lauf.schritt() == FERTIG and len(stand["szenen"]) == 6 and stand["video"]["karte_s"] == 5.0
    assert set(stand["aufrufe"].values()) == {0}
    assert len(teile.von("bildszene")) >= 6 and len(teile.von("karte")) == len(teile.von("abschliessen")) == 1
    assert teile.von("rendern") == [] and {e["weg"] for e in medien.bestellungen(lauf)} == {"bestand"}
    assert "Einblendung" in blatt(lauf) and "Bild aus dem Bestand" in blatt(lauf)
    assert teile.quellen.aufrufe == [] and teile.von("sprechen") == []
    bericht = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    assert "- Machart: Bildfilm. 3 Bilder aus dem Bestand, nichts bestellt.\n" in bericht


# --- Texte und Bilder ------------------------------------------------------------------------------


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize("minuten", [2, 3, 4])
def test_mustertexte_zeigen_jede_einblendung(eingetragen: Path, teile: BauteileAttrappe, minuten: int) -> None:
    lauf = bildfilm(eingetragen, QUELLE_1, minuten=minuten)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    einblendungen = [plan["einblendung"] for plan in plaene(lauf)]
    assert [e and e["art"] for e in einblendungen] == ["titel", "wortreihe", "tafel", None, "wortreihe", "tafel"]
    texte = [szene["text"] for szene in lauf.stand()["szenen"]]
    assert not any("Folie" in text["sprechtext"] for text in texte)
    assert [[beleg["nr"] for beleg in text["belege"]] for text in texte] == [[1]] * 6
    for text, einblendung in zip(texte, einblendungen, strict=True):
        if einblendung is not None and einblendung["art"] == "wortreihe":
            # nur so wird jedes Wort hell, wenn es gesprochen wird; sonst teilen sie sich die Zeit gleichmaessig
            satz = saetze(text["sprechtext"])[einblendung["ab_satz"]]
            stellen = [satz.index(wort) for wort in einblendung["woerter"]]
            assert stellen == sorted(stellen)


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize("bilder", [("werkbank-weit", "werkbank-nah"), ("werkbank-weit", "werkbank-nah", "regal"),
                                    tuple(f"werkbank-{i}" for i in range(1, 9))])
def test_bilder_gehen_der_reihe_nach_durch_den_bestand(eingetragen: Path, teile: BauteileAttrappe,
                                                       bilder: tuple[str, ...]) -> None:
    """Mit zwei Bildern muessen sie sich streng abwechseln, auch wenn der Pruefer Szene 2 zurueckgibt."""
    lauf = bildfilm(eingetragen, bilder=bilder)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    gezeigt = [plan["motiv"]["bestand"] for plan in plaene(lauf)]
    assert gezeigt == [bilder[i % len(bilder)] for i in range(6)]
    assert all(davor != danach for davor, danach in pairwise(gezeigt))
    bericht = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    assert f"- Machart: Bildfilm. {min(6, len(bilder))} Bilder aus dem Bestand, nichts bestellt.\n" in bericht


@pytest.mark.usefixtures("im_prozess")
def test_pruefer_gibt_szene_zwei_einmal_zurueck(eingetragen: Path, teile: BauteileAttrappe) -> None:
    lauf = bildfilm(eingetragen, QUELLE_1)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    stand = lauf.stand()
    assert [befund["runde"] for befund in stand["befunde"]] == [0, 1]
    assert [szene["nr"] for szene in stand["szenen"] if szene["runde"] == 1] == [2]
    assert [ziel.parent.name for *_, ziel in teile.von("bildszene")] == [
        *(f"s{nr}-r0" for nr in range(1, 7)), "s2-r1"]


@pytest.mark.usefixtures("im_prozess")
def test_ohne_fachquellen_gibt_es_weder_karte_noch_aufdruck(eingetragen: Path, teile: BauteileAttrappe) -> None:
    lauf = bildfilm(eingetragen)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert teile.von("karte") == teile.von("abschliessen") == [] and "karte_s" not in lauf.stand()["video"]
    assert len(teile.von("bildszene")) == 7 and not lauf.pfad(QUELLENBLATT).exists()
    assert all(szene["text"]["ohne_sachaussage"] for szene in lauf.stand()["szenen"])


@pytest.mark.usefixtures("im_prozess")
def test_folienfilm_bleibt_ein_folienfilm(eingetragen: Path, teile: BauteileAttrappe) -> None:
    lauf = angelegt(eingetragen, QUELLE_1)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert teile.von("bildszene") == [] and len(teile.von("rendern")) == 9
    assert not any("bildplan" in szene["text"] for szene in lauf.stand()["szenen"])
    assert "Machart" not in lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    assert "machart" not in json.loads(lauf.pfad(BERICHT_DATEN).read_text(encoding="utf-8"))
    assert "aus dem Bestand" not in blatt(lauf) and "Einblendung" not in blatt(lauf)


SZENEN_WIE_BISHER = [
    {"motiv": {"bestand": name}, "bewegung": "zoom", "einblendung": art}
    for name, art in zip(("werkbank-weit", "werkbank-nah", "regal") * 2,
                         ("titel", "wortreihe", "tafel", None, "wortreihe", "tafel"), strict=True)]


@pytest.mark.usefixtures("im_prozess")
def test_trockenlauf_ohne_credits_schreibt_die_szenen_wie_bisher(eingetragen: Path, teile: BauteileAttrappe) -> None:
    lauf = bildfilm(eingetragen)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    gekuerzt = [plan | {"einblendung": plan["einblendung"] and plan["einblendung"]["art"]} for plan in plaene(lauf)]
    assert gekuerzt == SZENEN_WIE_BISHER
    assert teile.von("paarclip") == [] and teile.quellen.aufrufe == []


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize(("bilder", "muster"), [
    (("werkbank-weit", "werkbank-nah", "regal"), {1, 3, 4}), (("werkbank-weit", "werkbank-nah"), {1, 3, 4}),
    ((), {1, 2, 3, 4, 5, 6})])
def test_trockenlauf_eines_bestellenden_bildfilms(eingetragen: Path, teile: BauteileAttrappe, bilder: tuple[str, ...],
                                                  muster: set[int]) -> None:
    """Bis FERTIG, mit einem gerechneten Bildpaar, ohne Bestellung und ohne Preisfrage."""
    bestand = ("--bestand", str(bestand_ordner(eingetragen, bilder))) if bilder else ()
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--minuten", "2", "--credits", "20",
                                                     *bestand))
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    gezeigt = plaene(lauf)
    assert {nr for nr, plan in enumerate(gezeigt, 1) if "text" in plan["motiv"]} == muster
    assert all("workbench" in plan["motiv"].get("text", "workbench") for plan in gezeigt)
    assert all(davor["motiv"] != danach["motiv"] for davor, danach in pairwise(gezeigt))
    assert [plan["bewegung"] for plan in gezeigt] == ["zoom"] * 3 + ["bildpaar"] + ["zoom"] * 2
    vier = gezeigt[3]
    assert (vier["bezug_auf_szene"], vier["paar"]["form"], vier["paar"]["stellen"]) == (3, "erscheinen", 2)

    (paar,) = teile.von("paarclip")
    assert len(paar[2].orte) == 2 and len(teile.von("paarszene")) == 1
    assert teile.quellen.bezahltes() == [] and set(teile.quellen.aufrufe) == {"muster_bild"}
    vermerkt = {nr: lauf.lesen_json(f"{Path(szene['clip']['datei']).parent.as_posix()}/{medien.BILD_VERMERK}")
                for nr, szene in enumerate(lauf.stand()["szenen"], 1)}
    assert {nr for nr, eintrag in vermerkt.items() if eintrag is not None} == muster
    assert {e["weg"] for e in medien.bestellungen(lauf)} <= {"muster", "bestand"}
    text = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    satz = f"{len(muster)} Musterbilder, nichts bestellt. 1 Bildpaar gerechnet.\n"
    assert satz in text and "Credits" not in text and "Ersatzbild" not in text
    assert blatt(lauf).count("| Musterbild | ") == len(muster) and "Bestelltes Bild" not in blatt(lauf)


# --- Bestellte Bilder ------------------------------------------------------------------------------

ZUGAENGE = ("--zugang-regie", "http://127.0.0.1:1/v1", "--zugang-pruefer", "http://127.0.0.1:2/v1", "--budget", "b.py")
MOTIVE = {1: "an empty workbench in soft daylight, seen from the front", 3: "a steel shelf with folded cloths",
          4: "two small bright lamps now hang in front of the shelf", 6: "a wooden toolbox on a clean floor"}
PAAR = {"form": "erscheinen", "ab_satz": 1, "stellen": 2, "folge": "links"}
SCHEIBEN = ((500, 400), (1300, 700))


class Bildrollen(Rollen):
    """Beide Rollen eines Bildfilms: Die Szenen aus ``MOTIVE`` haben ein Motiv als Text, die uebrigen eines aus dem
    Bestand, und Szene 4 ist ein Bildpaar mit Szene 3."""

    def _szene(self, lauf: Lauf, nr: int) -> dict[str, Any]:
        mehr = {"bezug": 3, "paar": PAAR} if nr == 4 else {}
        return szene_bild(nr, motiv_text=MOTIVE.get(nr), **mehr)


class NeuesRegal(Bildrollen):
    """Der Pruefer gibt Szene 3 zurueck, und die Regie schreibt ihr ein neues Motiv. Szene 4 bleibt, wie sie ist."""

    def __init__(self) -> None:
        super().__init__([{3: "Bitte ein anderes Bild."}])

    def _szene(self, lauf: Lauf, nr: int) -> dict[str, Any]:
        if lauf.stand()["szenen"][nr - 1]["runde"]:
            assert nr == 3
            return szene_bild(nr, motiv_text="a low wooden shelf with two baskets")
        return super()._szene(lauf, nr)


class Bestandsrollen(Rollen):
    """Zwei Bilder aus dem Bestand im Wechsel, Szene 2 ist ein Bildpaar mit Szene 1."""

    def _szene(self, lauf: Lauf, nr: int) -> dict[str, Any]:
        mehr = {"bezug": 1, "paar": PAAR} if nr == 2 else {}
        return szene_bild(nr, ("werkbank-weit", "werkbank-nah")[(nr - 1) % 2], **mehr)


def scheiben(bild: Image.Image) -> Image.Image:
    """Dasselbe Bild in der Groesse des Films mit zwei kleinen hellen Scheiben, also ein deckendes Paar dazu."""
    gemalt = bild.convert("RGB").resize((1920, 1080))
    for x, y in SCHEIBEN:
        ImageDraw.Draw(gemalt).ellipse((x - 40, y - 40, x + 40, y + 40), fill=(250, 250, 240))
    return gemalt


def bestellender_film(eingetragen: Path, credits: int = 30) -> Lauf:
    ordner = bestand_ordner(eingetragen)
    return angelegt(eingetragen, QUELLE_1, QUELLE_2, schalter=(
        "--machart", "bild", "--bestand", str(ordner), "--credits", str(credits), "--minuten", "2"))


def bildfilm_bis_bauen(eingetragen: Path) -> Lauf:
    """``bestellender_film`` mit angenommenem Konzept und angenommenen Szenen: Vier Bilder sind noch zu bestellen."""
    lauf, rollen = lauf_vorbereiten(bestellender_film(eingetragen)), Bildrollen()
    for _ in ("aussagen", "konzept und szenen"):
        rollen(lauf, "regie", 100)
    assert lauf.schritt() == "bauen"
    return lauf


def echt_fahren(teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch, name: str, lauf: Lauf, *schalter: str,
                rollen: Rollen | None = None) -> int:
    """``starten`` oder ``fortsetzen`` ohne ``--trocken``; statt Hermes antwortet ``rollen``."""
    monkeypatch.setattr(ablauf, "_hermes_sitzung", lambda *_: rollen or Bildrollen())
    return befehl(teile, name, lauf.kennung, *ZUGAENGE, *schalter)


@pytest.fixture
def bilddienst(teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Der Bilddienst liefert zu einer Abwandlung dasselbe Bild mit zwei Scheiben, sonst jedes Mal ein anderes. Die
    Liste nennt je Bestellung Nummer und Datei des Vorlagenbildes, das mitging."""
    quellen, bestellt, fertig = teile.quellen, [], {}
    nummer_ziehen, laden = quellen._nummer, quellen._laden

    def nummer(art: str, vorlage: Path | None = None) -> str:
        gezogen = nummer_ziehen(art, vorlage)
        stil = next((datei for _, datei in bestellt if datei is not None), None)
        if vorlage is not None and stil not in (None, vorlage.name):     # nicht die Vorlage des Films
            with Image.open(vorlage) as offen:
                scheiben(offen).save(strom := io.BytesIO(), "JPEG", quality=95)
            fertig[gezogen] = strom.getvalue()
        bestellt.append((gezogen, None if vorlage is None else vorlage.name))
        return gezogen

    monkeypatch.setattr(quellen, "_nummer", nummer)
    monkeypatch.setattr(quellen, "_laden",
                        lambda url, grenze: fertig.get(url.rpartition("/")[2]) or laden(url, grenze))
    return bestellt


def test_bildfilm_mit_bestellten_bildern_und_bildpaar_ohne_modell(
        eingetragen: Path, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    """Mit den Befehlen und dem echten Werkzeug-Server, ohne ``--mit-kosten``."""
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--credits", "30", "--minuten", "2"))
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and teile.quellen.bezahltes() == [] and medien.ausgegeben(lauf) == 0
    assert {e["weg"] for e in medien.bestellungen(lauf)} == {"muster"}
    assert len(teile.von("paarclip")) == 1 and lauf.lesen_json(bauen.PAARE_DATEI)["4"]["gerechnet"] is True
    # Bezahlt ist nichts, darum heissen sie auch nicht bestellt
    assert blatt(lauf).count("| Musterbild | ") == 6 and "Bestelltes Bild" not in blatt(lauf)


@pytest.mark.parametrize("ab", ["neu", "bauen"])
def test_echter_weg_mit_attrappen_bezahlt_jedes_bild_einmal(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
        bilddienst: list[tuple[str, str | None]], ab: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Auch wenn der Pruefer eine Szene mit bestelltem Bild zurueckgibt und der fertige Lauf noch einmal faehrt."""
    lauf, name = ((bestellender_film(eingetragen), "starten") if ab == "neu"
                  else (bildfilm_bis_bauen(eingetragen), "fortsetzen"))
    rollen = Bildrollen([{6: "Bitte klarer."}])
    assert echt_fahren(teile, monkeypatch, name, lauf, "--mit-kosten", rollen=rollen) == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and medien.ausgegeben(lauf) == 8.0
    assert [teile.quellen.aufrufe.count(ruf) for ruf in ("bild_bestellen", "bild_bestellen_mit")] == [1, 3]

    # die Vorlage allein, dann die uebrigen mit ihr, zuletzt die Abwandlung mit dem Bild ihrer Bezugsszene
    bilder = {nr: medien.gebaute_bilder(lauf)[nr] for nr in MOTIVE}
    assert {bild.art for bild in bilder.values()} == {"bestellt"} and len({b.datei for b in bilder.values()}) == 4
    vorlage, regal = (Path(bilder[nr].datei).name for nr in (1, 3))
    assert [datei for _, datei in bilddienst] == [None, vorlage, vorlage, regal]
    assert Path(medien.vorlage(lauf)["datei"]).name == vorlage
    ((a, b, *_),) = teile.von("paarclip")
    assert [a, b] == [lauf.pfad(bilder[nr].datei) for nr in (3, 4)]
    assert lauf.lesen_json(bauen.PAARE_DATEI)["4"]["gerechnet"] is True

    assert blatt(lauf).count("| Bestelltes Bild | ") == 4 and "Ersatzbild" not in blatt(lauf)
    bericht = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    satz = "- Machart: Bildfilm. 1 Bild aus dem Bestand, 4 bestellt für 8 Credits. 1 Bildpaar gerechnet.\n"
    assert satz in bericht and "Ersatzbild" not in bericht

    teile.quellen.aufrufe.clear()
    assert echt_fahren(teile, monkeypatch, "fortsetzen", lauf, "--mit-kosten") == 0, capsys.readouterr().out
    assert teile.quellen.aufrufe == [] and medien.ausgegeben(lauf) == 8.0


@pytest.mark.usefixtures("bilddienst")
def test_fortsetzen_nach_einem_halt_im_bau_bestellt_nichts(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """Alle Bilder sind bezahlt, aber noch keine Szene ist gebaut."""
    lauf = bildfilm_bis_bauen(eingetragen)
    teile.bild_fehler = RenderFehler("Eine Bildszene ließ sich nicht rendern.")
    assert echt_fahren(teile, monkeypatch, "fortsetzen", lauf, "--mit-kosten") == 1
    assert lauf.stand()["halt"]["grund"] == "bau", capsys.readouterr().out
    assert [szene["clip"] for szene in lauf.stand()["szenen"]] == [None] * 6
    bestellt = medien.bestellungen(lauf)
    assert teile.quellen.bestellt == 4 and medien.ausgegeben(lauf) == 8.0

    teile.bild_fehler = None
    teile.quellen.aufrufe.clear()
    assert echt_fahren(teile, monkeypatch, "fortsetzen", lauf, "--mit-kosten") == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and teile.quellen.aufrufe == []
    assert medien.bestellungen(lauf) == bestellt and medien.ausgegeben(lauf) == 8.0
    assert blatt(lauf).count("| Bestelltes Bild | ") == 4


@pytest.mark.parametrize(("credits", "bezahlt"), [(30, 12.0), (12, 12.0), (11, 10.0)])
def test_neues_bild_der_bezugsszene_kostet_auch_das_bild_mit_bezug(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
        bilddienst: list[tuple[str, str | None]], credits: int, bezahlt: float,
        capsys: pytest.CaptureFixture[str]) -> None:
    """Szene 3 bekommt nach der Pruefung ein neues Motiv, Szene 4 aendert deren Bild und behaelt ihren Text. Reicht die
    Obergrenze nicht fuer beide, zeigt Szene 4 Ersatz."""
    lauf = bestellender_film(eingetragen, credits)
    assert echt_fahren(teile, monkeypatch, "starten", lauf, "--mit-kosten",
                       rollen=NeuesRegal()) == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and medien.ausgegeben(lauf) == bezahlt <= credits
    bilder = medien.gebaute_bilder(lauf)
    vorlage, regal = (Path(bilder[nr].datei).name for nr in (1, 3))
    voll = bezahlt == 12.0
    nachbestellt = [vorlage, regal] if voll else [vorlage]
    assert len(bilddienst) == 4 + len(nachbestellt)
    assert [datei for _, datei in bilddienst[4:]] == nachbestellt and regal != bilddienst[3][1]
    assert (bilder[3].art, bilder[4].art) == ("bestellt", "bestellt" if voll else "ersatz")
    assert lauf.lesen_json(bauen.PAARE_DATEI)["4"]["gerechnet"] is voll


@pytest.mark.parametrize("name", ["starten", "fortsetzen"])
def test_ohne_mit_kosten_endet_der_echte_weg_vor_jeder_arbeit(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch, name: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    lauf, rollen = bildfilm_bis_bauen(eingetragen), Bildrollen()
    vorher = {datei: datei.read_bytes() for datei in lauf.ordner.rglob("*") if datei.suffix == ".json"}
    capsys.readouterr()
    assert echt_fahren(teile, monkeypatch, name, lauf, rollen=rollen) == 1
    assert capsys.readouterr().out.endswith(
        "Bilder und Clips dürfen in diesem Film mit allen seinen Vertonungen bis zu 30 Credits kosten. Weiter geht es "
        "nur mit --mit-kosten.\n")
    assert teile.aufrufe == [] and teile.quellen.aufrufe == [] and rollen.sitzungen == []
    assert {datei: datei.read_bytes() for datei in lauf.ordner.rglob("*") if datei.suffix == ".json"} == vorher


def test_bildpaar_aus_zwei_eigenen_bildern_fragt_keine_quelle(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """Der echte Weg ohne Credits: Zwei deckende Bilder des Betreibers werden zum Bildpaar, und nichts kostet."""
    ordner = bestand_ordner(eingetragen, ("werkbank-weit", "werkbank-nah"))
    with Image.open(ordner / "werkbank-weit.jpg") as offen:
        scheiben(offen).save(ordner / "werkbank-nah.jpg", quality=95)
    lauf = angelegt(eingetragen, QUELLE_1, QUELLE_2, schalter=("--machart", "bild", "--bestand", str(ordner),
                                                               "--minuten", "2"))
    assert echt_fahren(teile, monkeypatch, "starten", lauf, rollen=Bestandsrollen()) == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and teile.quellen.aufrufe == []
    ((a, b, plan, *_),) = teile.von("paarclip")
    assert [a.name, b.name] == ["bestand-werkbank-weit.jpg", "bestand-werkbank-nah.jpg"]
    assert [ort == pytest.approx(soll, abs=8) for ort, soll in zip(plan.orte, SCHEIBEN, strict=True)] == [True, True]
    assert lauf.lesen_json(bauen.PAARE_DATEI)["2"]["gerechnet"] is True
    assert lauf.lesen_json("medien/bestellbuch.json")["version"] == 1
    bericht = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    assert "- Machart: Bildfilm. 2 Bilder aus dem Bestand, nichts bestellt. 1 Bildpaar gerechnet.\n" in bericht


@pytest.mark.usefixtures("bilddienst")
def test_vertonung_bezahlt_kein_bild_und_rechnet_das_paar_neu(
        eingetragen: Path, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    stumm = bildfilm_bis_bauen(eingetragen)
    assert echt_fahren(teile, monkeypatch, "fortsetzen", stumm, "--mit-kosten") == 0, capsys.readouterr().out
    vorher = set(stumm.ordner.parent.iterdir())
    teile.engine = "chatterbox"
    teile.aufrufe.clear()
    teile.quellen.aufrufe.clear()
    assert befehl(teile, "vertonen", stumm.kennung) == 0, capsys.readouterr().out
    (ordner,) = {pfad for pfad in set(stumm.ordner.parent.iterdir()) - vorher if pfad.is_dir()}
    neu = Lauf.laden(ordner)
    assert medien.bestellungen(neu) == medien.bestellungen(stumm) and medien.vorlage(neu) == medien.vorlage(stumm)
    datei = medien.vorlage(neu)["datei"]
    assert neu.pfad(datei).read_bytes() == stumm.pfad(datei).read_bytes()
    assert not neu.pfad(bauen.PAARE_DATEI).exists()

    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    assert neu.schritt() == FERTIG and len(teile.von("sprechen")) == 6
    assert teile.quellen.aufrufe == [] and medien.ausgegeben(neu) == medien.ausgegeben(stumm) == 8.0
    ((a, b, *_),) = teile.von("paarclip")
    assert [a, b] == [neu.pfad(medien.gebaute_bilder(neu)[nr].datei) for nr in (3, 4)]
    assert neu.lesen_json(bauen.PAARE_DATEI)["4"]["gerechnet"] is True


# --- Ein Lauf von frueher --------------------------------------------------------------------------

ALTE_KENNUNG = "20261229-1200-0a1b"
ALTE_BILDER = {"werkbank-weit": "3bd8c552d7206c78", "werkbank-nah": "af2fb2ffe96a0d32", "regal": "655f9b06ffb0760a"}


def alter_lauf(eingetragen: Path) -> Lauf:
    """Ein Bildfilm, angehalten vor dem ersten Clip: seine fuenf JSON-Dateien in genau der Form, in der sie ``cc87b071``
    (Stufe 2) auf die Platte schrieb, und die Bilder. Ton, Konzeptseite und Protokoll, die es damals bei diesem Halt
    schon gab, fehlen; der Ton entsteht neu. Alles steht hier ausgeschrieben und kommt nicht aus den Funktionen von
    heute; nur die Pruefsummen rechnet der Test, sie haengen an der Fassung von Pillow. Szene 2 hat 80 Woerter, das
    war damals erlaubt."""
    ordner = eingetragen / "arbeit" / ALTE_KENNUNG
    (ordner / "medien").mkdir(parents=True)
    bestand = eingetragen / "bestand"
    bestand.mkdir()
    eintraege, bilder = [], []
    for i, (name, motiv) in enumerate(ALTE_BILDER.items()):
        for ziel in (bestand / f"{name}.jpg", ordner / "medien" / f"bestand-{name}.jpg"):
            malen(ziel, 1920, 1080, farbe=(60 + 40 * i, 130, 200 - 40 * i))
        summe = hashlib.sha256((bestand / f"{name}.jpg").read_bytes()).hexdigest()
        bilder.append({"name": name, "zeigt": f"Ansicht {name} in einer hellen Werkstatt.",
                       "quelle": str(bestand / f"{name}.jpg"), "pruefsumme": summe})
        eintraege.append({
            "motiv": motiv, "art": "bild", "weg": "bestand", "zustand": "bestanden", "preis": 0, "nummer": None,
            "zeit": "2026-12-29T11:07:19+00:00", "prompt": "", "modell": "", "grund": "", "ladeversuche": 0,
            "pruefsumme": summe, "datei": f"medien/bestand-{name}.jpg"})

    def text(nr: int) -> dict[str, Any]:
        titel = {"art": "titel", "titel": "Die Übergabe", "unterzeile": "kurz und klar"}
        return {"nr": nr, "sprechtext": " ".join(["Und" + " so" * (19 if nr == 2 else 14) + "."] * 4),
                "bildart": "bild", "bild": {"schritte": []}, "uebergang": "blende", "belege": [],
                "ohne_sachaussage": True, "aendert_text": True,
                "bildplan": {"einblendung": titel if nr == 1 else None,
                             "motiv": {"bestand": list(ALTE_BILDER)[(nr - 1) % 3]}, "bewegung": "zoom"}}

    kurz = [f"Gedanke {buchstabe}" for buchstabe in "abcdef"]
    dateien: dict[str, dict[str, Any]] = {
        "lauf.json": {
            "mandant": "firma-a", "thema": "Wie eine Übergabe gelingt", "beschreibung": "",
            "zielgruppe": "Teams im Schichtbetrieb", "minuten": 2, "konzept_pfad": None, "skill": None, "art": None,
            "foliensatz": None, "firma": "", "auch_entwurf": False, "stimme": "stumm", "bildweg": "kein",
            "halt_nach_konzept": False, "mischung": False, "credits": 0, "fachquellen": [], "machart": "bild",
            "bestand": str(bestand), "steuerung": []},
        "stand.json": {
            "version": 1, "halt": {"grund": "bau", "satz": "Szene 1: ffmpeg fehlt."},
            "konzept": {"thema": "Eine Übergabe, die hält", "zielgruppe": "Teams im Schichtbetrieb", "minuten": 2,
                        "hook": "Was fehlt mir heute?", "kernaussage": "Eine Übergabe braucht feste Punkte.",
                        "abschluss": "Morgen anfangen.", "auftrag": None,
                        "stufen": [{"name": "Einstieg", "szenen": [{"kurz": k, "bildart": "bild"} for k in kurz]}]},
            "konzept_versuche": 0, "konzept_frei": False,
            "gliederung": {"titel": "Eine Übergabe, die hält", "hook": "Was fehlt mir heute?", "stufen": [
                {"name": "Einstieg", "szenen": [{"kurz": k, "bildart": "bild", "quellen": []} for k in kurz]}],
                "fehlt": []},
            "gliederung_versuche": 0,
            "szenen": [{"nr": nr, "stufe": "Einstieg", "kurz": k, "bildart": "bild", "runde": 0, "versuche": 0,
                        "text": text(nr), "bisher": None, "wunsch": None, "clip": None, "bilder_gezeigt": 0}
                       for nr, k in enumerate(kurz, 1)],
            "befunde": [], "bilder_pruefer": [], "aufrufe": {"regie": 3, "pruefer": 0}, "video": None,
            "trocken": False, "unlesbar": 0},
        "vorgaben.json": {
            "marke": {"akzent": "#1F6FEB", "schrift_anzeige": "manrope", "schrift_text": "manrope", "logo": "",
                      "grund_art": "hell"},
            "stimme": "stumm", "figur": None, "skill": None, "aussehen": None, "probe": False, "bauplan": None,
            "bild_ordner": None, "code_ordner": None, "firma": "firma-a", "hinweise": ["Ohne Video-Skill: kein Skill."],
            "bestand": bilder},
        "material.json": {"dokumente": [{"name": "Marke.md", "text": "Wir liefern 12 Schichten."}], "hinweise": []},
        "medien/bestellbuch.json": {"version": 1, "bestellungen": eintraege, "hinweise": {}, "film": ALTE_KENNUNG}}
    for name, inhalt in dateien.items():
        (ordner / name).write_text(json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                   newline="\n")
    (bestand / "bestand.json").write_text(json.dumps({"version": 1, "bilder": [
        {"name": bild["name"], "datei": f"{bild['name']}.jpg", "zeigt": bild["zeigt"]} for bild in bilder]}),
        encoding="utf-8")
    return Lauf.laden(ordner)


def test_ein_lauf_von_stufe_zwei_baut_denselben_film(eingetragen: Path, teile: BauteileAttrappe,
                                                    monkeypatch: pytest.MonkeyPatch,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """Aufrufe und Dateien sind die, die der Stand ``cc87b071`` selbst zu diesem Lauf ergab."""
    lauf = alter_lauf(eingetragen)
    bleibt = {name: lauf.pfad(name).read_bytes() for name in ("lauf.json", "vorgaben.json", "medien/bestellbuch.json")}
    assert echt_fahren(teile, monkeypatch, "fortsetzen", lauf, rollen=Rollen()) == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and teile.quellen.aufrufe == []

    def rel(pfad: Path) -> str:
        return pfad.relative_to(lauf.ordner).as_posix()

    gebaut = [(rel(bild), [(rel(e.datei), e.start_s, e.ende_s) for e in ebenen], rel(ton), dauer_s, rel(ziel))
              for bild, ebenen, ton, dauer_s, ziel in teile.von("bildszene")]
    namen = ["werkbank-weit", "werkbank-nah", "regal"] * 2
    assert gebaut == [
        (f"medien/bestand-{name}.jpg", [("szenen/s1-r0/bau/ebene-0.png", 0.4, 6.0)] if nr == 1 else [],
         f"szenen/s{nr}-r0/ton.wav", 32.45 if nr == 2 else 24.45, f"szenen/s{nr}-r0/clip.mp4")
        for nr, name in enumerate(namen, 1)]
    assert [aufruf[0] for aufruf in teile.aufrufe] == ["bildszene"] * 6 + ["zusammenfuegen"]
    ((clips, ziel, musik, stumm),) = teile.von("zusammenfuegen")
    assert ([rel(clip) for clip in clips], rel(ziel), musik, stumm) == (
        [f"szenen/s{nr}-r0/clip.mp4" for nr in range(1, 7)], "video.mp4", None, True)

    assert {name: lauf.pfad(name).read_bytes() for name in bleibt} == bleibt
    dateien = {rel(datei) for datei in lauf.ordner.rglob("*") if datei.is_file() and datei.suffix != ".sperre"}
    assert dateien == {
        *bleibt, "stand.json", "material.json", "protokoll.jsonl", "bericht.json", "bericht.md", "video.json",
        "video.mp4", *(f"medien/bestand-{name}.jpg" for name in ALTE_BILDER),
        *(f"szenen/s{nr}-r0/{name}" for nr in range(1, 7) for name in ("clip.mp4", "gesprochen.json", "ton.wav"))}
    bericht = lauf.pfad(BERICHT_TEXT).read_text(encoding="utf-8")
    assert "- Machart: Bildfilm. 3 Bilder aus dem Bestand, nichts bestellt.\n" in bericht


# --- Mit ffmpeg ------------------------------------------------------------------------------------

CLIP_MAX_S = 3.0            # kurze Clips, sonst rendert dieser Test minutenlang


def _kurz_sprechen(text: str, ordner: Path) -> Gesprochen:
    """``stille_sprechen``, nur schneller: Die Zeiten aller Saetze und die WAV sind auf ``CLIP_MAX_S`` gestaucht."""
    lang = bauteile.stille_sprechen(text, ordner)
    faktor = min(1.0, CLIP_MAX_S / lang.dauer_s)
    with wave.open(str(lang.wav), "rb") as ton:
        form = ton.getparams()
    with wave.open(str(lang.wav), "wb") as ton:
        ton.setparams(form._replace(nframes=0))
        ton.writeframes(bytes(form.sampwidth * form.nchannels * int(form.nframes * faktor)))
    zeiten = [dataclasses.replace(s, start_s=s.start_s * faktor, dauer_s=s.dauer_s * faktor) for s in lang.saetze]
    return dataclasses.replace(lang, saetze=zeiten, dauer_s=ton_dauer(lang.wav))


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg fehlt")
@pytest.mark.usefixtures("im_prozess")
def test_ganzer_film_mit_echtem_ffmpeg(eingetragen: Path, teile: BauteileAttrappe,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildfilm(eingetragen, QUELLE_1)
    monkeypatch.setattr(bauen, "stille_sprechen", _kurz_sprechen)
    echt = dataclasses.replace(
        teile.bauteile(), pruefen=video_rendern.pruefen, zusammenfuegen=bauteile._zusammenfuegen,
        bildszene=bauteile._bildszene, karte=bauteile._karte, abschliessen=bauteile._abschliessen)
    monkeypatch.setattr(teile, "bauteile", lambda: echt)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    stand = lauf.stand()
    szenen_s = [szene["clip"]["dauer_s"] for szene in stand["szenen"]]
    assert len(szenen_s) == 6 and max(szenen_s) <= CLIP_MAX_S + 0.1
    film = video_rendern.pruefen(lauf.pfad(stand["video"]["datei"]))
    assert (film["breite"], film["hoehe"], film["ton"]) == (1920, 1080, True)
    assert stand["video"]["datei"] == "video.mp4" and stand["video"]["karte_s"] == 5.0
    assert film["dauer_s"] == pytest.approx(sum(szenen_s) + 5.0, abs=0.5)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg fehlt")
@pytest.mark.usefixtures("im_prozess")
def test_ganzer_film_mit_bildpaar_und_echtem_ffmpeg(eingetragen: Path, teile: BauteileAttrappe,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Trockenlauf mit Credits: Auch das Bildpaar aus zwei Musterbildern rechnet das echte Bauteil."""
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--credits", "30", "--minuten", "2"))
    monkeypatch.setattr(bauen, "stille_sprechen", _kurz_sprechen)
    echt = dataclasses.replace(
        teile.bauteile(), pruefen=video_rendern.pruefen, zusammenfuegen=bauteile._zusammenfuegen,
        bildszene=bauteile._bildszene, paarclip=bauteile._paarclip, paarszene=bauteile._paarszene,
        karte=bauteile._karte, abschliessen=bauteile._abschliessen)
    monkeypatch.setattr(teile, "bauteile", lambda: echt)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    stand = lauf.stand()
    paare = lauf.lesen_json(bauen.PAARE_DATEI)
    assert set(paare) == {"4"} and (paare["4"]["gerechnet"], paare["4"]["rueckfall"]) == (True, "")
    szenen_s = [szene["clip"]["dauer_s"] for szene in stand["szenen"]]
    assert len(szenen_s) == 6 and max(szenen_s) <= CLIP_MAX_S + 0.1
    for datei in (stand["szenen"][3]["clip"]["datei"], stand["video"]["datei"]):
        film = video_rendern.pruefen(lauf.pfad(datei))
        assert (film["breite"], film["hoehe"], film["ton"]) == (1920, 1080, True)
    assert stand["video"]["datei"] == "video.mp4" and stand["video"]["karte_s"] == 5.0
    assert film["dauer_s"] == pytest.approx(sum(szenen_s) + 5.0, abs=0.5)
    assert teile.quellen.bezahltes() == [] and medien.ausgegeben(lauf) == 0

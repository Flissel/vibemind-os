"""Ablaufprogramm der Video-Regie: Trockenlauf durch den echten Werkzeug-Server, Halt, Deckel, Zaehlung und Bericht.

Kein Hermes, kein Modell, kein HyperFrames: Gebaut wird mit ``BauteileAttrappe``, die Rollen spielt der Trockenlauf im
echten Kindprozess, eine Attrappe im selben Prozess oder ein falscher Hermes, der nur Text schreibt.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest
import yaml

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.probe import lauf as probe_lauf
from spaces.video.regie.skills.ablage import werkbuch_ordner
from spaces.video.regie.werkzeuge import ablauf, bauen, bildbau, medien, mischung, sichtpruefung, sitzung, trocken
from spaces.video.regie.werkzeuge import bericht as bericht_modul
from spaces.video.regie.werkzeuge.ablauf import HALT, Sitzung, deckel, fahren, main
from spaces.video.regie.werkzeuge.bauteile import Bauteile
from spaces.video.regie.werkzeuge.befund import befund_abgeben
from spaces.video.regie.werkzeuge.lauf import (DECKEL_AUSSAGEN, FERTIG, HALT_KONZEPT, Abgelehnt, Lauf, LaufFehler,
                                               sperre)
from spaces.video.regie.werkzeuge.texte import aussagen_abgeben, konzept_abgeben, konzept_html
from spaces.video.regie.werkzeuge.vorgaben import WURZEL, vorbereiten, vorgaben
from spaces.video.tests.regie_skill_hilfe import BILDSTIL, bild_bestanden, skill_kopieren
from spaces.video.tests.regie_werkzeug_hilfe import (AUFTRAG_ANGABEN as AUFTRAG, LUECKE, MARKE, QUELLE_1, QUELLE_2,
                                                     BauteileAttrappe, Rollen, _nichts_vom_rechner, ablage, bausteine,
                                                     befehl, befund_text, bestand_ordner, bildlauf, bis_bauen,
                                                     bis_pruefung, einschub, fachlauf, im_prozess, konzept_text,
                                                     lauf_anlegen, lauf_vorbereiten, liste_text, los, malen, protokoll,
                                                     szene_bild, teile)

# Fixtures, pytest findet sie ueber den Namen
__all__ = ["_nichts_vom_rechner", "ablage", "im_prozess", "teile"]

ZUGANG_REGIE, ZUGANG_PRUEFER = "http://127.0.0.1:8156/v1", "http://127.0.0.1:8157/v1"


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return lauf_anlegen(tmp_path, monkeypatch)


def bericht(lauf: Lauf) -> tuple[str, dict[str, Any]]:
    daten = json.loads((lauf.ordner / "bericht.json").read_text(encoding="utf-8"))
    return (lauf.ordner / "bericht.md").read_text(encoding="utf-8"), daten


# --- Trockenlauf -----------------------------------------------------------------------------------------------------


def trocken_fertig(lauf: Lauf) -> dict[str, Any]:
    stand = lauf.stand()
    assert (lauf.schritt(), stand["halt"]) == (FERTIG, None)
    assert [befund["runde"] for befund in stand["befunde"]] == [0, 1]
    assert [szene["runde"] for szene in stand["szenen"]].count(1) == 1
    assert stand["aufrufe"] == {"regie": 0, "pruefer": 0} and stand["trocken"] is True
    text, daten = bericht(lauf)
    assert text.startswith("# Trockenlauf") and daten["trocken"] is True
    return daten


def test_ganzer_lauf_trocken_mit_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                       teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    daten = trocken_fertig(lauf)
    assert daten["skill"]["name"] == "erklaer-a" and daten["befund"]["skill"] == "getroffen"
    plaetze = vorgaben(lauf)["bauplan"]["szenen"]
    assert [[s["vorlage"] for s in szene["text"]["bild"]["schritte"]] for szene in lauf.stand()["szenen"]] == [
        platz["folien"] for platz in plaetze]
    assert "Trockenlauf" in capsys.readouterr().out
    assert not werkbuch_ordner(ablage).exists()                 # nichts davon wird eine Lehre


def test_ganzer_lauf_trocken_ohne_skill(lauf: Lauf, teile: BauteileAttrappe) -> None:
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0
    daten = trocken_fertig(lauf)
    assert daten["skill"] is None and daten["befund"]["skill"] == "ohne_skill"
    assert len(teile.von("rendern")) == len(lauf.stand()["szenen"]) + 1          # eine Szene zweimal
    assert teile.von("sprechen") == []


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize(("minuten", "mandant"), [(3, "allgemein"), (4, "firma-a"), (5, "firma-a")])
def test_trocken_mit_jeder_laenge_und_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                            teile: BauteileAttrappe, minuten: int, mandant: str) -> None:
    """Der mitgelieferte Muster-Skill als Entwurf, auf jede erlaubte Laenge gebracht, mit und ohne Marke."""
    skill_kopieren(ablage, "muster-erklaer", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, mandant=mandant, skill="muster-erklaer", minuten=minuten,
                        auch_entwurf=True)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert trocken_fertig(lauf)["video"]["probe"] is True


def konzept_ablegen(tmp_path: Path) -> Path:
    ordner = tmp_path / "rowboat" / "knowledge" / "Konzepte"
    ordner.mkdir(parents=True)
    video = konzept_text(["slide"] * 9, zielgruppe="Teams", minuten=4, auftrag=None)
    datei = ordner / "uebergabe.html"
    datei.write_text(konzept_html(video, "Übergabe"), encoding="utf-8")
    return datei


@pytest.mark.usefixtures("im_prozess")
def test_trocken_mit_konzept_des_betreibers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            teile: BauteileAttrappe) -> None:
    """Die Gliederung kommt eins zu eins aus dem Konzept, bevor eine Sitzung beginnt."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(konzept_ablegen(tmp_path)))
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert [szene["bildart"] for szene in lauf.stand()["szenen"]] == ["slide"] * 9
    assert {zeile["werkzeug"] for zeile in protokoll(lauf, "werkzeug")} == {
        "auftrag_lesen", "szenen_abgeben", "pruefstoff_lesen", "befund_abgeben"}


@pytest.mark.usefixtures("im_prozess")
def test_trocken_konzept_passt_nicht_zum_bauplan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                                 teile: BauteileAttrappe) -> None:
    """Dann schreibt die Regie die Gliederung, mit den Plaetzen des Bauplans."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(konzept_ablegen(tmp_path)), skill="erklaer-a")
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert "gliederung_abgeben" in {zeile["werkzeug"] for zeile in protokoll(lauf, "werkzeug")}


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize("mit_figur", [False, True])
@pytest.mark.parametrize("skill", [None, "erklaer-a"])
@pytest.mark.parametrize("minuten", [3, 5])
def test_trocken_mit_mischung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path, teile: BauteileAttrappe,
                              mit_figur: bool, skill: str | None, minuten: int) -> None:
    """Der Werkzeug-Server nimmt alle Mustertexte mit Einschueben an, mit und ohne Bauplan und Figur."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    dateien = {"figur_zu.png": tmp_path / "zu.png"} if mit_figur else {}
    monkeypatch.setattr(video_slides, "figur_dateien", lambda *_: dateien)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill=skill, minuten=minuten, mischung=True)
    vorbereiten(lauf, bausteine())
    for _ in range(2):                                          # erst das Konzept, dann alle Szenen
        assert trocken.sitzung(lauf, "regie", 40).abbruch is None
    assert lauf.schritt() == "bauen"
    szenen = lauf.stand()["szenen"]
    arten = [e["art"] for szene in szenen for e in szene["text"]["mischung"]]
    assert "bild" in arten and 1 <= arten.count("clip") <= 2
    assert 0.3 * len(szenen) <= arten.count("figur") <= 0.5 * len(szenen) if mit_figur else "figur" not in arten


# --- Bildfilm --------------------------------------------------------------------------------------------------------


def ton_merken(monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> None:
    """Haengt je stumm gesprochener Szene ``("ton", nr)`` an ``teile.aufrufe``."""
    sprechen = bauen.stille_sprechen

    def merken(text: str, ordner: Path) -> Any:
        teile.aufrufe.append(("ton", int(ordner.name[1:].partition("-")[0])))
        return sprechen(text, ordner)

    monkeypatch.setattr(bauen, "stille_sprechen", merken)


def test_erst_der_ton_aller_szenen_dann_die_bilder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   teile: BauteileAttrappe) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch), szenen=6)
    ton_merken(monkeypatch, teile)
    eintragen = medien.bestand_eintragen
    monkeypatch.setattr(bauen, "bestand_eintragen", lambda lauf, name, roh: (
        teile.aufrufe.append(("eintragen", name)), eintragen(lauf, name, roh))[1])
    assert los(lauf, teile) == FERTIG
    arten = [aufruf[0] for aufruf in teile.aufrufe if aufruf[0] in ("ton", "eintragen", "bildszene")]
    assert arten == ["ton"] * 6 + ["eintragen"] * 3 + ["bildszene"] * 6
    assert {e["weg"] for e in medien.bestellungen(lauf)} == {"bestand"}
    assert teile.quellen.aufrufe == [] and teile.von("rendern") == []


def test_bildfilm_geht_durch_dieselben_schritte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                teile: BauteileAttrappe) -> None:
    """Der Pruefer gibt Szene 2 zurueck: Nur sie wird neu gebaut. Ihr Sprechtext bleibt, also auch ihr Ton."""
    lauf = bildlauf(tmp_path, monkeypatch)
    ton_merken(monkeypatch, teile)
    assert los(lauf, teile, Rollen([{2: "Bitte klarer."}])) == FERTIG, lauf.stand()["halt"]
    assert [zeile["schritt"] for zeile in protokoll(lauf, "schritt")] == [
        "konzept", "bauen", "pruefung", "szenen", "bauen", "pruefung", "zusammenfuegen"]
    assert [nr for nr, in teile.von("ton")] == [1, 2, 3, 4, 5, 6]
    assert [ziel.parent.name for *_, ziel in teile.von("bildszene")] == [
        *(f"s{nr}-r0" for nr in range(1, 7)), "s2-r1"]
    assert (lauf.ordner / "bericht.md").is_file()


@pytest.mark.parametrize(("neuer_text", "gesprochen"), [(False, 6), (True, 7)])
def test_nachgebessert_kostet_die_stimme_nur_neuer_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        teile: BauteileAttrappe, neuer_text: bool,
                                                        gesprochen: int) -> None:
    """Der ganze Weg mit bezahlter Stimme, von der Rueckgabe bis zum fertigen Film."""
    class Schreibt(Rollen):
        def _szene(self, lauf: Lauf, nr: int) -> dict[str, Any]:
            szene = super()._szene(lauf, nr)
            if neuer_text and lauf.stand()["szenen"][nr - 1]["runde"]:
                szene["sprechtext"] = "Jetzt " + szene["sprechtext"][0].lower() + szene["sprechtext"][1:]
            return szene

    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    lauf = bildlauf(tmp_path, monkeypatch, stimme="setup")
    assert los(lauf, teile, Schreibt([{2: "Bitte klarer."}]), mit_kosten=True) == FERTIG, lauf.stand()["halt"]
    assert len(teile.von("sprechen")) == gesprochen and len(teile.von("bildszene")) == 7


def test_halt_beim_bild_und_fortsetzen_bezahlt_keinen_ton_zweimal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                  teile: BauteileAttrappe) -> None:
    """Das Bild wird erst anders, als schon alles gesprochen ist."""
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    lauf = bildlauf(tmp_path, monkeypatch, stimme="setup")
    datei = Path(vorgaben(lauf)["bestand"][0]["quelle"])
    inhalt, bauteile = datei.read_bytes(), teile.bauteile()
    sprechen = bauteile.sprechen

    def dann_anders(*args: Any, **angaben: Any) -> Any:
        if len(teile.von("sprechen")) == 5:
            malen(datei, 1920, 1080, farbe=(9, 9, 9))
        return sprechen(*args, **angaben)

    bauteile.sprechen = dann_anders
    assert fahren(lauf, Rollen(), bausteine(), bauteile, mit_kosten=True) == HALT
    halt = lauf.stand()["halt"]
    assert halt["grund"] == "medien" and "werkbank-weit" in halt["satz"] and teile.von("bildszene") == []

    datei.write_bytes(inhalt)
    ablauf._weiter(lauf)
    teile.bild_fehler = RenderFehler("Eine Bildszene ließ sich nicht rendern.")
    assert los(lauf, teile, mit_kosten=True) == HALT and lauf.stand()["halt"]["grund"] == "bau"
    ablauf._weiter(lauf)
    teile.bild_fehler = None
    assert los(lauf, teile, mit_kosten=True) == FERTIG
    assert len(teile.von("sprechen")) == 6


def test_folienfilm_ruft_die_schritte_des_bildfilms_nicht(lauf: Lauf, teile: BauteileAttrappe,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    def nie(*_: Any) -> None:
        raise AssertionError("Das gibt es nur im Bildfilm.")

    monkeypatch.setattr(ablauf, "ton_vorab", nie)
    monkeypatch.setattr(ablauf, "bestand_holen", nie)
    monkeypatch.setattr(ablauf, "bilder_holen", nie)
    ton_merken(monkeypatch, teile)
    assert los(lauf, teile) == FERTIG
    arten = [aufruf[0] for aufruf in teile.aufrufe if aufruf[0] in ("ton", "rendern", "bildszene")]
    assert arten == ["ton", "rendern"] * 8


def test_gesprochener_bildfilm_braucht_den_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    teile: BauteileAttrappe,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)), stimme="setup")
    assert starten_lassen(teile, tmp_path, lauf) == (1, 0)
    assert "--mit-kosten" in capsys.readouterr().out and teile.von("sprechen") == []


SATZ_CREDITS = "Bilder und Clips dürfen in diesem Film mit allen seinen Vertonungen bis zu 20 Credits kosten"


@pytest.mark.parametrize("bilder", [0, 3])
def test_bildfilm_mit_credits_haelt_ohne_den_schalter_vor_allem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                teile: BauteileAttrappe, bilder: int,
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    ordner = str(bestand_ordner(tmp_path)) if bilder else None
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=ordner, credits=20)
    vorher = lauf.stand()
    for name in ("starten", "fortsetzen"):
        assert starten_lassen(teile, tmp_path, lauf, name=name) == (1, 0)
        assert capsys.readouterr().out.endswith(f"{SATZ_CREDITS}. Weiter geht es nur mit --mit-kosten.\n")
    assert teile.aufrufe == [] and teile.quellen.aufrufe == []
    assert lauf.stand() == vorher and lauf.lesen_json("vorgaben.json") is None

    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten")[1] == 1
    assert f"{SATZ_CREDITS}, ausgegeben sind 0.\n" in capsys.readouterr().out
    assert len(vorgaben(lauf)["bestand"]) == bilder


@pytest.mark.usefixtures("im_prozess")
def test_bildfilm_mit_credits_laeuft_trocken_ohne_den_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               teile: BauteileAttrappe,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    """Er sagt dasselbe wie einer ohne Credits und schreibt nur seine Muster, sein Bildpaar und je Muster, wo es zu
    sehen ist, dazu; was nur zum Bestellen noetig ist, darf fehlen."""
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path))       # sonst nennt ihn nur der mit Credits
    teile.quellen.vorlagen, teile.quellen.pruefung_fehlt = False, sichtpruefung.SATZ_MODELL_FEHLT
    gesagt, dateien = [], []
    for felder in ({}, {"credits": 20}):
        lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)), **felder)
        assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0
        trocken_fertig(lauf)
        gesagt.append(capsys.readouterr().out.replace(lauf.kennung, "X").splitlines())
        dateien.append({datei.relative_to(lauf.ordner).as_posix() for datei in lauf.ordner.rglob("*")})
    ordner = tmp_path / "arbeit" / "X"
    assert gesagt[0][0].startswith("In dieser Umgebung nicht gesetzt: ") and "FASTEMBED" not in gesagt[0][0]
    assert gesagt[0][1] == "Trockenlauf: Es antwortet kein Modell, die Texte sind Muster."
    assert gesagt[0][2].startswith("Dieser Lauf läuft ohne Video-Skill.")
    assert gesagt[0][3:] == [f"Fertig: {ordner / 'video.mp4'}", f"Bericht: {ordner / 'bericht.md'}"]
    assert gesagt[1] == gesagt[0] and teile.quellen.bezahltes() == []
    ohne, mit = ({name for name in namen if not name.startswith("medien/")} for namen in dateien)
    vermerkt = {name for name in mit if name.endswith(f"/{medien.BILD_VERMERK}")}
    assert {name.split("-")[0] for name in vermerkt} == {f"szenen/s{nr}" for nr in (1, 3, 4)}
    assert mit - ohne == {"bildpaare.json"} | vermerkt and ohne <= mit


@pytest.mark.usefixtures("im_prozess")
def test_trockenlauf_ohne_bestand_stuerzt_nicht_ab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   teile: BauteileAttrappe,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    """Zu jedem Motiv liegt ein Musterbild da, und jede Szene baut mit ihrem; das von Szene 4 ist das von Szene 3 mit
    zwei Aenderungen und wird darum nicht eigens gezeichnet."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", credits=20)
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    trocken_fertig(lauf)
    stand = lauf.stand()
    assert teile.quellen.bezahltes() == []
    motive = [szene["text"]["bildplan"]["motiv"] for szene in stand["szenen"]]
    assert len(motive) == 6 and all(set(motiv) == {"text"} for motiv in motive)
    assert teile.quellen.aufrufe == ["muster_bild"] * 5 and medien.vorlage(lauf) is not None
    assert {(e["weg"], e["preis"]) for e in medien.bestellungen(lauf)} == {("muster", 0)}
    muster = {lauf.pfad(e["datei"]) for e in medien.bestellungen(lauf)}
    ((a, b, *_),) = teile.von("paarclip")
    assert len(muster) == 6 and {bild for bild, *_ in teile.von("bildszene")} == muster - {b} and a in muster


@pytest.mark.parametrize(("mit_kosten", "trockenlauf"), [(True, False), (False, False), (True, True)])
def test_bestellte_bilder_kommen_nach_dem_ton_und_vor_dem_bau(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                              teile: BauteileAttrappe, mit_kosten: bool,
                                                              trockenlauf: bool) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=20), szenen=6)
    reihe: list[Any] = []
    for name in ("ton_vorab", "bestand_holen", "alle_bauen"):
        echt = getattr(ablauf, name)
        monkeypatch.setattr(ablauf, name, lambda *a, name=name, echt=echt: (reihe.append(name), echt(*a))[1])
    monkeypatch.setattr(ablauf, "bilder_holen", lambda *_, mit_kosten: reihe.append(mit_kosten))
    los(lauf, teile, mit_kosten=mit_kosten, trockenlauf=trockenlauf)
    assert reihe[:4] == ["ton_vorab", "bestand_holen", mit_kosten and not trockenlauf, "alle_bauen"]


@pytest.mark.parametrize("name", ["starten", "fortsetzen"])
@pytest.mark.parametrize("fehlt", ["schalter", "antwort", "pruefung"])
def test_wer_nicht_bestellen_koennte_faengt_nicht_an(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str],
                                                     name: str, fehlt: str) -> None:
    """Kein Modellaufruf fuer Texte zu einem Film, dessen Bilder es nie geben kann."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", credits=20)
    satz = {"schalter": medien.SATZ_KEIN_SCHALTER, "antwort": medien.SATZ_KEINE_ANTWORT,
            "pruefung": sichtpruefung.SATZ_MODELL_FEHLT}[fehlt]
    teile.quellen.vorlagen = {"schalter": False, "antwort": None, "pruefung": True}[fehlt]
    teile.quellen.pruefung_fehlt = satz if fehlt == "pruefung" else None
    vorher = lauf.stand()
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten", name=name) == (1, 0)
    ausgabe = capsys.readouterr().out
    assert satz in ausgabe and ("FASTEMBED_CACHE_PATH auf" in ausgabe) is (fehlt == "pruefung")
    assert lauf.stand() == vorher and lauf.lesen_json("vorgaben.json") is None and teile.quellen.bezahltes() == []


def test_sind_texte_und_bilder_fertig_haelt_der_fehlende_schalter_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                        teile: BauteileAttrappe,
                                                                        capsys: pytest.CaptureFixture[str]) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=20), szenen=6)
    teile.quellen.vorlagen = False
    plan = szene_bild(2, motiv_text="A tidy workbench seen from the front")["bildplan"]
    alter = lauf.stand()["szenen"][1]["text"]
    lauf.aendern(lambda stand: stand["szenen"][1].update(text=alter | {"bildplan": plan}))
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten", name="fortsetzen") == (1, 0)
    assert medien.SATZ_KEIN_SCHALTER in capsys.readouterr().out         # ein Bild ist noch offen
    lauf.aendern(lambda stand: stand["szenen"][1].update(text=alter))
    starten_lassen(teile, tmp_path, lauf, "--mit-kosten", name="fortsetzen")
    assert medien.SATZ_KEIN_SCHALTER not in capsys.readouterr().out
    assert all(zeile["clip"] is not None for zeile in lauf.stand()["szenen"])


def fassung_unlesbar(lauf: Lauf) -> str:
    """Ein Lauf daneben, von dem niemand sagen kann, ob er zum Film gehoert; zurueck kommt der Sperrsatz dazu."""
    fremd = lauf.ordner.parent / "20260101-0000-abcd"
    (fremd / "medien").mkdir(parents=True)
    (fremd / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    return medien.SATZ_UNKLAR.format(kennung=fremd.name)


@pytest.mark.parametrize("schalter", [(), ("--mit-kosten",)])
@pytest.mark.parametrize("name", ["starten", "fortsetzen"])
@pytest.mark.parametrize("stelle", ["vor den Texten", "vor dem Bau"])
def test_unzaehlbare_fassungen_halten_den_bildfilm_vor_der_ersten_rolle(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str],
        schalter: tuple[str, ...], name: str, stelle: str) -> None:
    """Auch ohne den Schalter: Der Lauf wuerde sonst mit Ersatz fertig."""
    if stelle == "vor den Texten":
        lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", credits=20)
    else:
        lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=20), szenen=6)
        plan = szene_bild(2, motiv_text="A tidy workbench seen from the front")["bildplan"]
        lauf.aendern(lambda stand: stand["szenen"][1]["text"].update(bildplan=plan))
    satz, vorher = fassung_unlesbar(lauf), lauf.stand()
    assert starten_lassen(teile, tmp_path, lauf, *schalter, name=name) == (1, 0)
    assert satz in capsys.readouterr().out and lauf.stand() == vorher and teile.quellen.aufrufe == []


def test_ohne_offene_bilder_haelt_die_sperre_den_bildfilm_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               teile: BauteileAttrappe,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=20), szenen=6)
    satz = fassung_unlesbar(lauf)
    starten_lassen(teile, tmp_path, lauf, name="fortsetzen")
    assert satz in capsys.readouterr().out and all(zeile["clip"] is not None for zeile in lauf.stand()["szenen"])


@pytest.mark.parametrize("wie", ["preis", "steht aus"])
def test_fehlt_ein_bild_nur_vorerst_empfiehlt_der_halt_fortsetzen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                  teile: BauteileAttrappe,
                                                                  capsys: pytest.CaptureFixture[str],
                                                                  wie: str) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=20), szenen=6)
    plaene = {nr: szene_bild(nr, motiv_text=text)["bildplan"] for nr, text in (
        (2, "A tidy workbench seen from the front"), (4, "A steel shelf with folded cloths"))}
    lauf.aendern(lambda stand: [stand["szenen"][nr - 1]["text"].update(bildplan=plan) for nr, plan in plaene.items()])
    fertig = teile.quellen._stand
    if wie == "preis":
        monkeypatch.setattr(teile.quellen, "_preis", lambda art, vorlage=None: 2.0 if vorlage is None else None)
    else:
        monkeypatch.setattr(teile.quellen, "_stand", lambda nummer: fertig(nummer) if nummer == "bild-1" else {
            "zustand": "laeuft", "url": None})
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten") == (1, 0)
    ausgabe = capsys.readouterr().out
    assert "Szene 4" in ausgabe and "Szene 2" not in ausgabe and medien.SATZ_AUSWEG not in ausgabe
    weiter = next(zeile for zeile in ausgabe.splitlines() if "Weiter mit" in zeile)
    assert "fortsetzen" in weiter and "--mit-kosten" in weiter
    assert "neuer Lauf" in ausgabe and ("Anmeldung" in ausgabe) is (wie == "preis")
    assert all(zeile["clip"] is None for zeile in lauf.stand()["szenen"])


@pytest.mark.parametrize("wie", ["gescheitert", "rest"])
def test_ein_endgueltiger_halt_empfiehlt_kein_fortsetzen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         teile: BauteileAttrappe,
                                                         capsys: pytest.CaptureFixture[str], wie: str) -> None:
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch, credits=1 if wie == "rest" else 20), szenen=6)
    ausweg = medien.SATZ_AUSWEG_CREDITS if wie == "rest" else medien.SATZ_AUSWEG
    plan = szene_bild(2, motiv_text="A tidy workbench seen from the front")["bildplan"]
    lauf.aendern(lambda stand: stand["szenen"][1]["text"].update(bildplan=plan))
    monkeypatch.setattr(teile.quellen, "_stand", lambda _: {"zustand": "gescheitert", "url": None})
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten") == (1, 0)
    ausgabe = capsys.readouterr().out
    assert ausweg in ausgabe and "--vorlage <datei>" in ausgabe and "Weiter mit" not in ausgabe
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten") == (1, 0)      # er steht noch, und auch hier nicht
    ausgabe = capsys.readouterr().out
    assert ausweg in ausgabe and "Weiter mit" not in ausgabe


# --- Mischung --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("skill", [None, "erklaer-a"])
def test_ganzer_lauf_trocken_mit_mischung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                          teile: BauteileAttrappe, skill: str | None,
                                          capsys: pytest.CaptureFixture[str]) -> None:
    """Ueber ``main``, mit Obergrenze und ohne ``--mit-kosten``: Muster statt Bestellungen."""
    if skill is not None:
        skill_kopieren(ablage, skill, mandant="firma-a", stand="freigegeben", marke=MARKE)
    monkeypatch.setenv("WERKBANK_FIGUR", "tux")
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40, skill=skill)
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    daten = trocken_fertig(lauf)
    assert set(teile.quellen.aufrufe) == {"muster_bild", "muster_clip"}
    gezeigt = [s["vorlage"] for szene in lauf.stand()["szenen"] for s in szene["clip"]["bild"]["schritte"]]
    assert {"bildszene", "clipszene", "avatar"} <= set(gezeigt)
    assert daten["mischung"]["credits"] == 0 and daten["mischung"]["entfallen"] == []
    assert daten["mischung"]["bilder"] == {"Muster": gezeigt.count("bildszene")}
    assert "## Mischung" in bericht(lauf)[0]


def test_beschafft_vor_dem_bauen_und_danach_nur_neues(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    bauteile, rendern, geholt = teile.bauteile(), teile.bauteile().rendern, []

    def mitzaehlen(komposition: Path, roh: Path) -> None:
        geholt.append(teile.quellen.aufrufe.count("lokal_bild"))
        rendern(komposition, roh)

    bauteile.rendern = mitzaehlen
    assert fahren(lauf, Rollen([{3: "Bitte klarer."}]), bausteine(), bauteile, mit_kosten=True) == FERTIG
    assert geholt == [16] * 8 + [17]                            # je Szene zwei Motive, nachgebessert eines neu
    assert teile.quellen.bezahltes() == []                      # Obergrenze 0: nicht einmal ein Preis
    _, daten = bericht(lauf)
    assert daten["mischung"]["bilder"] == {"am PC erzeugt": 16}
    assert "bild1.jpg" in teile.seiten[0]


def test_bilderzeugung_faellt_waehrend_des_laufs_aus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     teile: BauteileAttrappe) -> None:
    """Beim Start lief sie noch: Dann haelt der Lauf nicht mehr, dort bleibt die Folie."""
    monkeypatch.setenv("WERKBANK_FIGUR", "tux")
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    figur = [einschub(0, motiv="a quiet hall with tall windows"), einschub(3, "figur")]
    rollen = Rollen(einschuebe={4: figur})

    def dann_aus(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        teile.quellen.lokal_an = False
        return rollen(lauf, rolle, max_turns)

    assert los(lauf, teile, dann_aus, mit_kosten=False) == FERTIG
    text, daten = bericht(lauf)
    mischung = daten["mischung"]
    assert (mischung["bilder"], mischung["clips"], mischung["credits"]) == ({}, {}, 0)
    assert mischung["anteile"]["Bilder"] == mischung["anteile"]["Clips"] == 0 < mischung["anteile"]["Figur"]
    assert len(mischung["entfallen"]) == 15 and all("am PC läuft nicht" in satz for satz in mischung["entfallen"])
    assert "Szene 4, „In Ruhe übergeben“" in text


def starten_lassen(teile: BauteileAttrappe, tmp_path: Path, lauf: Lauf, *schalter: str,
                   name: str = "starten") -> tuple[int, int]:
    """Was der Befehl zurueckgibt und wie viele Modellaufrufe er begann; Hermes gibt dabei nie etwas ab."""
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    ende = befehl(teile, name, lauf.kennung, *echte_angaben(tmp_path), *schalter, starten=hermes, abrufen=antwortet)
    return ende, len(hermes.chats)


@pytest.mark.parametrize("name", ["starten", "fortsetzen"])
def test_ohne_jede_bildquelle_haelt_schon_der_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str],
                                                    name: str) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    teile.quellen.lokal_an = False
    vorher = lauf.stand()
    assert starten_lassen(teile, tmp_path, lauf, name=name) == (1, 0)
    ausgabe = capsys.readouterr().out
    for wort in ("Bilderzeugung am PC", "--credits", "--nur-folien", f"{name} {lauf.kennung}"):
        assert wort in ausgabe, wort
    assert lauf.stand() == vorher and lauf.lesen_json("vorgaben.json") is None and teile.quellen.bezahltes() == []
    teile.quellen.lokal_an = True
    assert starten_lassen(teile, tmp_path, lauf, name=name)[1] == 1


def test_mit_credits_oder_nur_folien_beginnt_er_ohne_pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        teile: BauteileAttrappe) -> None:
    teile.quellen.lokal_an = False
    bezahlt = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    assert starten_lassen(teile, tmp_path, bezahlt, "--mit-kosten")[1] == 1
    teile.quellen.pruefung_fehlt = sichtpruefung.SATZ_MODELL_FEHLT
    assert starten_lassen(teile, tmp_path, lauf_anlegen(tmp_path, monkeypatch))[1] == 1
    muster = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    assert befehl(teile, "starten", muster.kennung, "--trocken") == 0


def test_gescheiterte_bilder_halten_den_folienfilm_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         teile: BauteileAttrappe,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    """Der Lauf hielt nach dem Beschaffen; bezahlt gibt es keines der Bilder mehr. Er baut trotzdem, dann mit Folien."""
    lauf = bis_bauen(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)))
    teile.quellen.lokal_an = False
    monkeypatch.setattr(teile.quellen, "_stand", lambda _: {"zustand": "gescheitert", "url": None})
    medien.beschaffen(lauf, teile.quellen.quellen(), mit_kosten=True)
    bestellt = teile.quellen.bestellt
    assert bestellt == 16 and {e["zustand"] for e in medien.bestellungen(lauf)} == {"gescheitert"}
    starten_lassen(teile, tmp_path, lauf, "--mit-kosten", name="fortsetzen")
    assert "Statt der fehlenden Bilder" not in capsys.readouterr().out and teile.quellen.bestellt == bestellt
    assert all(zeile["clip"] is not None for zeile in lauf.stand()["szenen"])


@pytest.mark.parametrize(("satz", "abhilfe"), [
    (sichtpruefung.SATZ_MODELL_FEHLT, "FASTEMBED_CACHE_PATH"), (sichtpruefung.SATZ_SCHRIFT_FEHLT, "powershell"),
    (sichtpruefung.SATZ_SPRACHE_FEHLT, "Einstellungen"), (sichtpruefung.SATZ_FFMPEG_FEHLT, "PATH")])
def test_ohne_bildpruefung_haelt_schon_der_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str],
                                                 satz: str, abhilfe: str) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    teile.quellen.pruefung_fehlt = satz
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten") == (1, 0)
    ausgabe = capsys.readouterr().out
    assert satz in ausgabe and abhilfe in ausgabe and "--nur-folien" in ausgabe and teile.quellen.bezahltes() == []


def test_ist_schon_eine_szene_gebaut_haelt_der_start_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    assert los(lauf, teile) == FERTIG
    lauf.aendern(lambda stand: stand["szenen"][7].update(clip=None))
    for datei in lauf.ordner.glob("medien/*.jpg"):
        datei.unlink()
    teile.quellen.lokal_an = False
    assert starten_lassen(teile, tmp_path, lauf, name="fortsetzen") == (0, 0)
    assert "am PC läuft nicht" in " ".join(bericht(lauf)[1]["mischung"]["entfallen"])


@pytest.mark.parametrize("medien_da", [True, False])
def test_alle_szenen_zurueck_haelt_der_start_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   teile: BauteileAttrappe, medien_da: bool) -> None:
    """Der Pruefer gibt alles zurueck, und der Lauf bricht vor den neuen Texten ab."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    rollen = Rollen([{nr: "Bitte kürzer." for nr in range(1, 9)}])

    def bricht_ab(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        if rolle == "regie" and lauf.stand()["befunde"]:
            return Sitzung(0, "", "Abgebrochen.")
        return rollen(lauf, rolle, max_turns)

    los(lauf, teile, bricht_ab)
    assert lauf.schritt() == "szenen" and not any(szene["clip"] for szene in lauf.stand()["szenen"])
    if not medien_da:
        (lauf.ordner / "medien" / "bestellbuch.json").unlink()
    teile.quellen.lokal_an = False
    teile.quellen.pruefung_fehlt = sichtpruefung.SATZ_MODELL_FEHLT
    assert starten_lassen(teile, tmp_path, lauf, name="fortsetzen")[1] >= 1


def test_hat_der_film_schon_bilder_haelt_der_start_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    assert los(lauf, teile) == FERTIG
    lauf.aendern(lambda stand: (stand.update(befunde=[]), [szene.update(clip=None) for szene in stand["szenen"]]))
    next(lauf.ordner.glob("medien/*.jpg")).unlink()
    teile.quellen.lokal_an = False
    assert starten_lassen(teile, tmp_path, lauf, name="fortsetzen")[1] >= 1


def test_unklarer_lauf_haelt_vor_dem_ersten_modellaufruf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         teile: BauteileAttrappe,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    fremd = lauf.ordner.parent / "20260101-0000-abcd"
    (fremd / "medien").mkdir(parents=True)
    (fremd / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    assert starten_lassen(teile, tmp_path, lauf, "--mit-kosten") == (1, 0)
    assert medien.SATZ_UNKLAR.format(kennung=fremd.name) in capsys.readouterr().out
    assert starten_lassen(teile, tmp_path, lauf)[1] == 1                # ohne den Schalter war nichts zu bezahlen
    assert medien.SATZ_UNKLAR.format(kennung=fremd.name) in capsys.readouterr().out


def test_kaputtes_bestellbuch_haelt_mit_einem_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    (lauf.ordner / "medien").mkdir()
    (lauf.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    assert los(lauf, teile) == HALT and lauf.stand()["halt"]["grund"] == "medien"
    assert teile.von("rendern") == []


def test_obergrenze_braucht_den_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    angaben = echte_angaben(tmp_path)
    for name in ("starten", "fortsetzen"):
        assert befehl(teile, name, lauf.kennung, *angaben, starten=hermes, abrufen=antwortet) == 1
        ausgabe = capsys.readouterr().out
        assert "40 Credits" in ausgabe and "--mit-kosten" in ausgabe
    assert hermes.chats == [] and lauf.lesen_json("vorgaben.json") is None
    assert befehl(teile, "starten", lauf.kennung, *angaben, "--mit-kosten", starten=hermes, abrufen=antwortet) == 1
    assert len(hermes.chats) == 1
    fertig = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    assert los(fertig, teile, mit_kosten=True) == FERTIG
    capsys.readouterr()                                         # nichts mehr zu bestellen: Es geht auch ohne
    assert befehl(teile, "fortsetzen", fertig.kennung, *angaben, starten=hermes, abrufen=antwortet) == 0


def test_weiter_mit_nennt_den_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    """Der Satz laesst sich abtippen: Er nennt ``--mit-kosten``, wenn es ohne nicht weitergeht."""
    def weiter(stand: dict[str, Any] | None = None, **auftrag: Any) -> list[str]:
        lauf = lauf_anlegen(tmp_path, monkeypatch, **auftrag)
        lauf.halten("werkbank", "Der Lauf wartet.")
        lauf.aendern(lambda alt: alt.update(stand or {}))
        return [satz.replace(lauf.kennung, "X") for satz in ablauf._halt_saetze(lauf, lauf.stand()["halt"])[1:]]

    assert weiter(mischung=True, credits=40) == weiter(stimme="setup") == ["Weiter mit: fortsetzen X --mit-kosten"]
    assert weiter(machart="bild", credits=20) == ["Weiter mit: fortsetzen X --mit-kosten"]
    assert weiter(mischung=True) == weiter() == weiter(machart="bild", bestand="C:/bestand") == [
        "Weiter mit: fortsetzen X"]
    assert weiter({"trocken": True}, mischung=True, credits=40) == ["Weiter mit: fortsetzen X"]
    assert weiter({"vertont_von": "20260101-0000-abcd"}, stimme="setup") == [
        "Weiter mit: fortsetzen X --nur-bauen --mit-kosten"]

    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    (lauf.ordner / "medien").mkdir()
    (lauf.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    assert ablauf._halt_saetze(lauf, {"grund": "medien", "satz": "Kaputt."}) == [
        "Kaputt.", f"Weiter mit: fortsetzen {lauf.kennung}"]            # das Buch darf den Satz nicht verhindern
    deckel = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    assert "--mit-kosten" in " ".join(ablauf._halt_saetze(deckel, {"grund": "deckel", "satz": "Voll."})[1:])

    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40, halt_nach_konzept=True)

    def antwort(_: str) -> str:
        hermes.buchen("video-regie", 2)
        konzept_abgeben(lauf, konzept_text())
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    mehr = {"starten": hermes, "abrufen": antwortet}
    satz = f"weiter mit: fortsetzen {lauf.kennung} --mit-kosten"
    capsys.readouterr()
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), "--mit-kosten", **mehr) == 0
    assert satz in capsys.readouterr().out.lower()
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), "--mit-kosten", **mehr) == 1
    assert satz in capsys.readouterr().out.lower()


def test_obergrenze_null_braucht_keinen_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True)
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet)
    assert len(hermes.chats) == 1


def gemischt_fertig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe, credits: int) -> Lauf:
    """Fertig und bezahlt: Szene 1 mit Clip und Figur, Szene 2 mit Clip, die uebrigen mit zwei Bildern."""
    monkeypatch.setenv("WERKBANK_FIGUR", "tux")
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=credits)
    clip = [einschub(0, "clip", motiv="two hands folding a sheet of paper"), einschub(3, "figur")]
    zwei = [einschub(2, "clip", motiv="a wooden wheel turning slowly"), einschub(3, motiv="a tidy shelf in a workshop")]
    assert los(lauf, teile, Rollen(einschuebe={1: clip, 2: zwei}), mit_kosten=True) == FERTIG
    return lauf


def test_bericht_zur_mischung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> None:
    lauf = gemischt_fertig(tmp_path, monkeypatch, teile, 48)
    text, daten = bericht(lauf)
    mischung = daten["mischung"]
    assert sum(mischung["anteile"].values()) == pytest.approx(round(daten["video"]["dauer_s"], 1))
    assert list(mischung["anteile"]) == ["Folien", "Bilder", "Clips", "Figur"]
    assert mischung["clips"] == {"bezahlt": 2} and mischung["bilder"] == {"bezahlt": 13}
    assert (mischung["credits"], mischung["grenze"], mischung["entfallen"]) == (47.5, 48, [])
    assert mischung["nicht_im_video"] == ""                     # ein Startbild steckt in seinem Clip
    assert "- Credits: 47,5 von höchstens 48 ausgegeben" in text and "- Clips: 2 bezahlt" in text
    assert text.index("## Befund") < text.index("## Mischung") < text.index("## Aufwand")


def test_obergrenze_reicht_nicht_fuer_den_clip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               teile: BauteileAttrappe) -> None:
    lauf = gemischt_fertig(tmp_path, monkeypatch, teile, 5)
    text, daten = bericht(lauf)
    assert daten["mischung"]["clips"] == {} and daten["mischung"]["credits"] == 4
    assert len(daten["mischung"]["entfallen"]) == 2 and "Statt des Clips steht dort sein Startbild" in text


def test_bericht_nennt_was_nach_dem_bauen_kam(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              teile: BauteileAttrappe) -> None:
    """Der Clip ist bezahlt, wird aber erst fertig, als seine Szene schon gebaut ist: Im Video steht das Startbild."""
    teile.quellen.clip_zustand = "laeuft"
    lauf = gemischt_fertig(tmp_path, monkeypatch, teile, 22)
    assert bericht(lauf)[1]["mischung"]["nicht_im_video"] == "2 Clips, zusammen 17,5 Credits"
    teile.quellen.clip_zustand = "fertig"
    lauf.aendern(lambda stand: stand["szenen"][7].update(clip=None))
    assert los(lauf, teile, mit_kosten=True) == FERTIG
    text, daten = bericht(lauf)
    assert daten["mischung"]["clips"] == {} and daten["mischung"]["credits"] == 21.5
    clips = [satz for satz in daten["mischung"]["entfallen"] if satz.startswith(("Szene 1,", "Szene 2,"))]
    assert len(clips) == 2
    assert all("Startbild" in satz and "Der Clip ließ sich nicht einbauen." in satz for satz in clips)
    assert "- Bezahlt, aber nicht im Video: 2 Clips, zusammen 17,5 Credits" in text


@pytest.mark.parametrize("alt", [False, True])
def test_bericht_nach_dem_wechsel_vom_clip_zum_bild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    teile: BauteileAttrappe, alt: bool) -> None:
    """Das Startbild gilt weiter, auch wenn es in einem alten Buch noch nach seinem Clip heisst."""
    lauf = gemischt_fertig(tmp_path, monkeypatch, teile, 48)
    pfad = lauf.ordner / "medien" / "bestellbuch.json"
    clip = dict(lauf.stand()["szenen"][0]["text"]["mischung"][0])
    buch = json.loads(pfad.read_text(encoding="utf-8"))
    bild = next(e for e in buch["bestellungen"] if e["art"] == "bild" and e["prompt"].startswith(clip["motiv"]))
    if alt:
        name = f"medien/{mischung.motiv_schluessel(clip)}-1.jpg"
        (lauf.ordner / bild["datei"]).replace(lauf.ordner / name)
        bild.update(motiv=mischung.motiv_schluessel(clip), datei=name)
        pfad.write_text(json.dumps(buch), encoding="utf-8")
    assert bericht_modul._mischung(lauf, lauf.stand(), 60.0)["nicht_im_video"] == ""
    del clip["bewegung"]

    def wechseln(stand: dict[str, Any]) -> None:
        stand["szenen"][0]["text"]["mischung"][0] = clip | {"art": "bild"}
        stand["szenen"][0]["clip"] = None

    lauf.aendern(wechseln)
    assert los(lauf, teile, mit_kosten=True) == FERTIG
    daten = bericht(lauf)[1]["mischung"]
    assert (daten["entfallen"], daten["credits"]) == ([], 47.5)
    assert daten["nicht_im_video"] == "1 Clip, zusammen 8,75 Credits"


def test_sperrsatz_steht_im_bericht_einmal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=40)
    teile.quellen.lokal_an = False
    fremd = lauf.ordner.parent / "20260101-0000-abcd"
    (fremd / "medien").mkdir(parents=True)
    (fremd / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    assert los(lauf, teile, mit_kosten=True) == FERTIG          # die Sperre kam erst nach dem Start
    text, daten = bericht(lauf)
    assert text.count(medien.SATZ_UNKLAR.format(kennung=fremd.name)) == 1
    assert text.index("## Mischung") < text.index(fremd.name) < text.index("Anteile am Video")
    assert len(daten["mischung"]["entfallen"]) == 16
    assert all(medien.SATZ_GESPERRT in satz for satz in daten["mischung"]["entfallen"])


def test_startbild_eines_gezeigten_clips_fehlt_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     teile: BauteileAttrappe) -> None:
    """Seine Datei ging nach dem Clip verloren und wird neu geladen: bezahlt und im Video, weil es im Clip steckt."""
    lauf = gemischt_fertig(tmp_path, monkeypatch, teile, 48)
    pfad = lauf.ordner / "medien" / "bestellbuch.json"
    buch = json.loads(pfad.read_text(encoding="utf-8"))
    motiv = next(e["motiv"] for e in buch["bestellungen"] if e["art"] == "clip")
    nach = next(i for i, e in enumerate(buch["bestellungen"]) if (e["art"], e["motiv"]) == ("clip", motiv))
    bild = buch["bestellungen"][nach - 1]                       # gleich davor bestellt
    bild.update(zustand="bestellt", war_bestanden=True, pruefsumme="")
    pfad.write_text(json.dumps(buch), encoding="utf-8")
    stand = lauf.stand()
    assert bericht_modul._mischung(lauf, stand, 60.0)["nicht_im_video"] == ""
    del bild["war_bestanden"]
    pfad.write_text(json.dumps(buch), encoding="utf-8")
    assert bericht_modul._mischung(lauf, stand, 60.0)["nicht_im_video"] == "1 Bild, zusammen 2 Credits"


def test_bericht_ohne_mischung_hat_keinen_abschnitt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    assert los(lauf, teile) == FERTIG
    text, daten = bericht(lauf)
    assert "Mischung" not in text and "Credits" not in text and daten["mischung"] is None


@pytest.mark.parametrize("folien", [2, 3, 4, 5])
@pytest.mark.parametrize("woerter", [35, 60, 110])
@pytest.mark.parametrize("mit_figur", [False, True])
def test_einschuebe_des_trockenlaufs_gelten_fuer_jeden_platz(folien: int, woerter: int, mit_figur: bool) -> None:
    platz = {"folien": ["titel", "stichpunkte", "zitat", "vergleich", "agenda"][:folien], "uebergang": "schnitt",
             "woerter": {"min": woerter, "max": woerter}}
    for nr, clip in ((1, True), (2, False)):
        szene = trocken._szene(nr, "slide", platz, 0, {"bild_ordner": None, "code_ordner": None})
        szene["mischung"] = trocken._einschuebe(szene, mit_figur=mit_figur, clip=clip)
        assert mischung.pruefen(szene, mit_figur=mit_figur, clip_erlaubt=clip) == []


@pytest.mark.parametrize("vorlage", trocken.MUSTER)
def test_mustertexte_gelten_und_sind_ohne_zahlen(vorlage: str) -> None:
    felder = trocken.MUSTER[vorlage]
    assert video_slides._felder_fehler(vorlage, felder) == []
    texte = json.dumps({name: wert for name, wert in felder.items() if name != "aktiv"})
    assert not any(zeichen.isdigit() for zeichen in texte.encode().decode("unicode_escape"))


def test_folien_aus_dateien(tmp_path: Path, lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    """Bild und Code kommen aus den erlaubten Ordnern; gibt es nichts, sagt ein Satz, was fehlt."""
    for vorlage, wort in (("bildschirm", "Bild"), ("code", "Code")):
        with pytest.raises(LaufFehler, match=wort):
            trocken._felder(vorlage, None, None)
    ordner = tmp_path / "quellen"
    (ordner / ".git").mkdir(parents=True)
    (ordner / ".git" / "a.py").write_text("eins\nzwei\n", encoding="utf-8")
    (ordner / "b.py").write_text("eins\n", encoding="utf-8")        # eine Zeile reicht nicht
    (ordner / "c.py").write_text("eins\nzwei\n", encoding="utf-8")
    (ordner / "bild.png").write_bytes(b"png")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"quellen={ordner}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"quellen={ordner}")
    assert trocken._felder("bildschirm", None, None)["datei"] == "quellen/bild.png"
    assert trocken._felder("code", None, None)["quelle"] == {"datei": "quellen/c.py", "von": 1, "bis": 2}
    with pytest.raises(LaufFehler):
        trocken._felder("code", None, frozenset())


def test_trocken_nie_mit_stimme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, stimme="setup")
    with pytest.raises(LaufFehler, match="stumm"):
        trocken.sitzung(lauf, "regie", 10)
    assert befehl(teile, "starten", lauf.kennung, "--trocken", "--mit-kosten") == 1
    assert "stumm" in capsys.readouterr().out
    assert lauf.lesen_json("vorgaben.json") is None and teile.aufrufe == []


def test_trocken_und_echt_mischen_sich_nicht(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert befehl(teile, "fortsetzen", lauf.kennung, *echte_angaben(tmp_path)) == 1
    assert "Trockenlauf" in capsys.readouterr().out
    lauf.aendern(lambda stand: stand.update(trocken=False))
    assert befehl(teile, "fortsetzen", lauf.kennung, "--trocken") == 1
    assert "echte" in capsys.readouterr().out
    assert lauf.stand()["konzept"] is None


# --- Halt und Fortsetzen ---------------------------------------------------------------------------------------------


def test_eigenes_konzept_haelt_und_laeuft_weiter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, halt_nach_konzept=True)
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0
    assert "fortsetzen" in capsys.readouterr().out
    assert (lauf.schritt(), lauf.stand()["gliederung"]) == (HALT_KONZEPT, None)

    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 1             # freigeben kann nur fortsetzen
    assert "fortsetzen" in capsys.readouterr().out and lauf.schritt() == HALT_KONZEPT

    seite = lauf.stand()["konzept"] | {"minuten": 5, "hook": "Vom Betreiber geändert."}
    (lauf.ordner / "konzept.html").write_text(konzept_html(seite, "Neu"), encoding="utf-8")
    assert befehl(teile, "fortsetzen", lauf.kennung, "--trocken") == 0
    assert "Minuten" in capsys.readouterr().out                                 # sie bleiben die des Auftrags
    konzept = lauf.stand()["konzept"]
    assert (konzept["hook"], konzept["minuten"], lauf.schritt()) == ("Vom Betreiber geändert.", 3, FERTIG)


def test_fahren_gibt_ein_konzept_nie_von_selbst_frei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     teile: BauteileAttrappe) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, halt_nach_konzept=True)
    assert los(lauf, teile) == HALT_KONZEPT
    assert los(lauf, teile) == HALT_KONZEPT and lauf.stand()["konzept_frei"] is False


def test_abbruch_wegen_budget_haelt_einmal(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    hermes = FalscherHermes(tmp_path, lambda rolle: "HTTP 503: Budget: abgelehnt (tagesgrenze)")
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    halt = lauf.stand()["halt"]
    assert halt["grund"] == "sitzung" and "Budget" in halt["satz"] and "503" not in halt["satz"]
    assert capsys.readouterr().out.count(halt["satz"]) == 1
    assert len(hermes.chats) == 1 and len(protokoll(lauf, "halt")) == 1
    assert lauf.stand()["trocken"] is False


@pytest.mark.parametrize("fehler", [RenderFehler("HyperFrames kam nicht zurecht."), KeyboardInterrupt()])
def test_fortsetzen_nach_absturz_wiederholt_nichts(lauf: Lauf, teile: BauteileAttrappe, fehler: BaseException) -> None:
    def bei_szene_3(komposition: Path, roh: Path) -> None:
        if len(teile.von("rendern")) == 2:
            raise fehler
        teile._rendern(komposition, roh)

    kaputt = teile.bauteile()
    kaputt.rendern = bei_szene_3
    if isinstance(fehler, KeyboardInterrupt):                   # wie ein Absturz: Niemand schreibt einen Halt
        with pytest.raises(KeyboardInterrupt):
            fahren(lauf, Rollen(), bausteine(), kaputt)
        assert lauf.stand()["halt"] is None
    else:
        assert fahren(lauf, Rollen(), bausteine(), kaputt) == HALT and lauf.stand()["halt"]["grund"] == "bau"
        ablauf._weiter(lauf)
    clips = {szene["nr"]: szene["clip"] for szene in lauf.stand()["szenen"]}
    assert [nr for nr, clip in clips.items() if clip] == [1, 2]

    def zeiten() -> list[int]:
        return [(lauf.ordner / clips[nr]["datei"]).stat().st_mtime_ns for nr in (1, 2)]

    vorher = zeiten()
    assert los(lauf, teile) == FERTIG
    assert len(teile.von("rendern")) == 8                       # zwei vorher, sechs danach
    assert zeiten() == vorher


def test_fortsetzen_setzt_die_versuche_der_stelle_zurueck(lauf: Lauf) -> None:
    def halten(grund: str, **stand_werte: Any) -> dict[str, Any]:
        lauf.aendern(lambda stand: stand.update(stand_werte))
        lauf.halten(grund, "Satz.")
        ablauf._weiter(lauf)
        stand = lauf.stand()
        assert stand["halt"] is None
        return stand

    voll = {"konzept_versuche": 3, "gliederung_versuche": 3, "befund_versuche": 3}
    stand = halten("versuche", **voll)
    assert (stand["konzept_versuche"], stand["gliederung_versuche"]) == (0, 3)
    stand = halten("versuche", **voll, konzept={"thema": "T"})
    assert (stand["konzept_versuche"], stand["gliederung_versuche"]) == (3, 0)
    szenen = [{"nr": 1, "text": None, "versuche": 2}, {"nr": 2, "text": {"nr": 2}, "versuche": 1}]
    stand = halten("versuche", **voll, gliederung={"titel": "T"}, szenen=szenen)
    assert [szene["versuche"] for szene in stand["szenen"]] == [0, 1] and stand["befund_versuche"] == 3
    assert halten("befund", **voll)["befund_versuche"] == 0
    stand = halten("angehalten", **voll)
    assert (stand["konzept_versuche"], stand["befund_versuche"]) == (3, 3)
    assert "aussagen_versuche" not in stand


def test_fortsetzen_setzt_die_versuche_der_aussagenliste_zurueck(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    lauf.aendern(lambda stand: stand.update(aussagen_versuche=3, konzept_versuche=2))
    lauf.halten("versuche", "Satz.")
    ablauf._weiter(lauf)
    stand = lauf.stand()
    assert (stand["halt"], stand["aussagen_versuche"], stand["konzept_versuche"]) == (None, 0, 2)
    aussagen_abgeben(lauf, liste_text())
    lauf.halten("versuche", "Satz.")
    ablauf._weiter(lauf)
    assert lauf.stand()["konzept_versuche"] == 0


def test_aussagenliste_in_eigener_sitzung_vor_dem_konzept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         teile: BauteileAttrappe) -> None:
    lauf, rollen = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), Rollen()
    assert los(lauf, teile, rollen) == HALT_KONZEPT
    assert [rolle for rolle, _ in rollen.sitzungen] == ["regie", "regie"]
    assert [zeile["schritt"] for zeile in protokoll(lauf, "schritt")] == ["aussagen", "konzept"]


def test_nur_luecken_beginnt_kein_konzept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                         teile: BauteileAttrappe) -> None:
    lauf, sitzungen = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), []

    def nur_luecken(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        sitzungen.append(rolle)
        with pytest.raises(Abgelehnt):
            aussagen_abgeben(lauf, {"lernziele": ["Ablauf kennen"], "aussagen": [LUECKE]})
        return Sitzung(3, "", None)

    for _ in range(2):                                          # ohne bessere Quellen haelt er wieder genauso
        assert los(lauf, teile, nur_luecken) == HALT
        assert lauf.stand()["halt"]["grund"] == "quellen" and lauf.stand()["konzept"] is None
        ablauf._weiter(lauf)
    assert sitzungen == ["regie", "regie"]
    assert los(lauf, teile, Rollen()) == HALT_KONZEPT


def test_stand_nennt_die_luecken_nur_an_diesem_halt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    teile: BauteileAttrappe,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    boese = LUECKE | {"aussage": "Zur\u202e Nacht\nfehlt \u2028alles."}
    with pytest.raises(Abgelehnt):
        aussagen_abgeben(lauf, {"lernziele": ["Ablauf kennen"], "aussagen": [LUECKE, boese]})
    assert befehl(teile, "stand", lauf.kennung) == 0
    zeilen = capsys.readouterr().out.splitlines()
    ab = zeilen.index(f"Angehalten: {lauf.stand()['halt']['satz']}")
    assert zeilen[ab + 1:ab + 3] == [f"Lücke: {LUECKE['aussage']}", "Lücke: ZurU+202E Nacht fehlt alles."]
    ablauf._weiter(lauf)
    lauf.halten("sitzung", "Die Sitzung brach ab.")
    assert befehl(teile, "stand", lauf.kennung) == 0
    assert "Lücke: " not in capsys.readouterr().out


def test_starten_verweist_bei_halt_auf_fortsetzen(lauf: Lauf, teile: BauteileAttrappe,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    lauf.halten("bau", "Szene 3 ließ sich nicht bauen.")
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 1
    ausgabe = capsys.readouterr().out
    assert "Szene 3 ließ sich nicht bauen." in ausgabe and "fortsetzen" in ausgabe
    assert lauf.stand()["halt"] is not None and lauf.lesen_json("vorgaben.json") is None


def test_gliederung_nach_absturz_ohne_sitzung(lauf: Lauf, teile: BauteileAttrappe) -> None:
    """Zwischen Konzept und Gliederung abgestuerzt: Sie wird abgeleitet, bevor eine Sitzung etwas kostet."""
    def nur_konzept(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        konzept_abgeben(lauf, konzept_text())
        lauf.aendern(lambda stand: stand.update(gliederung=None, szenen=[]))
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        los(lauf, teile, nur_konzept)
    assert lauf.schritt() == "gliederung"
    rollen = Rollen()
    assert los(lauf, teile, rollen) == FERTIG
    # 96 und nicht 166: Die Gliederung war schon da, als die Sitzung begann
    assert rollen.sitzungen == [("regie", 96), ("pruefer", 20)]


def test_zweiter_start_gleichzeitig(lauf: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    with sperre(lauf.ordner / "lauf.sperre"):
        for name in ("starten", "fortsetzen"):
            assert befehl(teile, name, lauf.kennung, "--trocken") == 1
            assert "gerade bearbeitet" in capsys.readouterr().out
    assert lauf.lesen_json("vorgaben.json") is None


# --- Deckel und Sitzungen --------------------------------------------------------------------------------------------


def test_deckel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> None:
    assert [deckel("regie", n) for n in (8, 15)] == [96, 166]
    assert [deckel("pruefer", n) for n in (8, 15)] == [20, 34]

    lauf = lauf_anlegen(tmp_path, monkeypatch)
    rollen = Rollen([{2: "Bitte klarer."}])
    assert los(lauf, teile, rollen) == FERTIG
    # vor der Gliederung zaehlt die groesste Szenenzahl, danach die echte
    assert rollen.sitzungen == [("regie", 166), ("pruefer", 20), ("regie", 93), ("pruefer", 17)]
    assert lauf.stand()["aufrufe"] == {"regie": 6, "pruefer": 6}

    voll = lauf_anlegen(tmp_path, monkeypatch)
    voll.aendern(lambda stand: stand["aufrufe"].update(regie=166))
    rollen = Rollen()
    assert los(voll, teile, rollen) == HALT
    halt = voll.stand()["halt"]
    assert halt["grund"] == "deckel" and halt["satz"].startswith("Der Deckel dieses Laufs ist erreicht.")
    assert f"fortsetzen {voll.kennung} --deckel-plus" in halt["satz"]
    ablauf._weiter(voll)                                        # fortsetzen setzt den Deckel nicht zurueck
    assert los(voll, teile, rollen) == HALT and rollen.sitzungen == []


def test_deckel_folgt_der_machart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Solange noch keine Szene feststeht, zaehlt die groesste Szenenzahl der Machart, wie ``neu`` sie nennt."""
    for machart, felder, szenen in (("folien", {}, 15), ("bild", {"bestand": "C:/bestand"}, 12)):
        lauf = lauf_anlegen(tmp_path, monkeypatch, machart=machart, **felder)
        lauf.schreiben_json("vorgaben.json", {"bauplan": None})
        stand = lauf.stand()
        assert ablauf._szenenzahl(lauf, stand) == szenen
        assert ablauf._grenze(lauf, stand, "regie") == deckel("regie", szenen)
        assert ablauf._szenenzahl(lauf, stand | {"szenen": [{"nr": nr} for nr in range(1, 8)]}) == 7


def test_liste_hat_ihr_eigenes_konto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> None:
    lauf, rollen, konten = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), Rollen(aufrufe=4), []

    def spielen(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        konten.append(lauf.stand()["sitzung_konto"])            # steht schon da, bevor die Sitzung beginnt
        return rollen(lauf, rolle, max_turns)

    assert los(lauf, teile, spielen) == HALT_KONZEPT
    assert rollen.sitzungen == [("regie", 12), ("regie", 166)] and DECKEL_AUSSAGEN == 12
    assert konten == ["aussagen", "regie"]
    assert lauf.stand()["aufrufe"] == {"regie": 4, "pruefer": 0, "aussagen": 4}


def test_deckel_der_liste_und_plus_nur_fuer_sie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                teile: BauteileAttrappe) -> None:
    lauf, rechte = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), []

    def abgelehnt(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        rechte.append((rolle, max_turns))
        with pytest.raises(Abgelehnt):
            aussagen_abgeben(lauf, liste_text(lernziele=[]))
        return Sitzung(6, "", None)

    assert los(lauf, teile, abgelehnt) == HALT
    halt = lauf.stand()["halt"]
    assert rechte == [("regie", 12), ("regie", 6)] and halt["grund"] == "deckel"
    assert halt["satz"].startswith("Der Deckel für die Aussagenliste ist erreicht.")
    assert f"fortsetzen {lauf.kennung} --deckel-plus" in halt["satz"]
    assert lauf.stand()["aufrufe"] == {"regie": 0, "pruefer": 0, "aussagen": 12}

    ablauf._weiter(lauf)                                        # ohne --deckel-plus bleibt es dabei
    assert los(lauf, teile, abgelehnt) == HALT and len(rechte) == 2
    ablauf._weiter(lauf, 5)
    assert lauf.stand()["deckel_bis"] == {"aussagen": 17}
    assert [(z["rolle"], z["plus"]) for z in protokoll(lauf, "deckel_plus")] == [("aussagen", 5)]
    rollen = Rollen()
    assert los(lauf, teile, rollen) == HALT_KONZEPT
    assert rollen.sitzungen == [("regie", 5), ("regie", 166)]


def test_am_deckel_der_regie_bleibt_das_konto_der_liste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        teile: BauteileAttrappe) -> None:
    lauf, rollen = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), Rollen()
    lauf.aendern(lambda stand: stand["aufrufe"].update(regie=166))
    assert los(lauf, teile, rollen) == HALT
    halt = lauf.stand()["halt"]
    assert rollen.sitzungen == [("regie", 12)] and halt["grund"] == "deckel"
    assert halt["satz"].startswith("Der Deckel dieses Laufs ist erreicht.")
    ablauf._weiter(lauf, 5)
    assert lauf.stand()["deckel_bis"] == {"regie": 171}
    assert lauf.stand()["aufrufe"] == {"regie": 166, "pruefer": 0, "aussagen": 3}


def test_ohne_kennzeichen_kein_konto_im_stand(lauf: Lauf, teile: BauteileAttrappe) -> None:
    rollen, vorher, beginn = Rollen(), lauf.stand(), []

    def spielen(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        beginn.append(lauf.stand())
        return rollen(lauf, rolle, max_turns)

    assert los(lauf, teile, spielen) == FERTIG
    assert beginn[0] == vorher | {"trocken": False}
    assert not any("sitzung_konto" in stand for stand in (*beginn, lauf.stand()))
    assert lauf.stand()["aufrufe"] == {"regie": 3, "pruefer": 3}


def test_ohne_fortschritt_haelt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    def nichts(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        return Sitzung(2, "Fertig.", None)

    assert los(lauf, teile, nichts) == HALT
    assert lauf.stand()["halt"]["satz"] == "Die Sitzung endete ohne Fortschritt."
    assert lauf.stand()["aufrufe"]["regie"] == 2


def test_hoechstens_sechs_sitzungen(lauf: Lauf, teile: BauteileAttrappe) -> None:
    anzahl = 0

    def langsam(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        nonlocal anzahl
        anzahl += 1
        lauf.aendern(lambda stand: stand.update(unlesbar=anzahl))
        return Sitzung(1, "", None)

    assert los(lauf, teile, langsam) == HALT
    assert anzahl == 6 and lauf.stand()["halt"]["grund"] == "sitzungen"


def test_pruefer_beginnt_ohne_alte_bilder(lauf: Lauf, teile: BauteileAttrappe) -> None:
    rollen, gesehen = Rollen(), []

    def alt(stand: dict[str, Any]) -> None:
        stand["bilder_pruefer"] = [1]
        stand["szenen"][0]["bilder_gezeigt"] = 3

    def spielen(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        if rolle == "pruefer":
            stand = lauf.stand()
            gesehen.append((stand["bilder_pruefer"], {szene["bilder_gezeigt"] for szene in stand["szenen"]}))
        ergebnis = rollen(lauf, rolle, max_turns)
        if rolle == "regie":
            lauf.aendern(alt)
        return ergebnis

    assert los(lauf, teile, spielen) == FERTIG
    assert gesehen == [([], {0})]


def test_uneinigkeit_beendet_trotzdem(lauf: Lauf, teile: BauteileAttrappe) -> None:
    rollen = Rollen([{2: "Der Einstieg fehlt."}, {2: "Der Einstieg fehlt noch immer."}])
    assert los(lauf, teile, rollen) == FERTIG
    assert [rolle for rolle, _ in rollen.sitzungen] == ["regie", "pruefer", "regie", "pruefer"]
    text, daten = bericht(lauf)
    assert (lauf.ordner / "video.mp4").is_file()
    assert "Szene 2: Der Einstieg fehlt noch immer." in daten["befund"]["offen"]
    assert "Szene 2: Der Einstieg fehlt noch immer." in text


@pytest.mark.usefixtures("im_prozess")
def test_bildpruefung_wartet_wie_ein_bau(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                         teile: BauteileAttrappe) -> None:
    ordner = skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    bausperre, geprueft = tmp_path / "arbeit" / "bau.sperre", []

    def probe(skill: str, mandant: str, marke: dict | None, _: Path) -> str | None:
        with pytest.raises(LaufFehler), sperre(bausperre):      # derweil baut kein anderer
            pass
        geprueft.append(skill)
        bild_bestanden(ordner, ablage, mandanten=(mandant,), marke=marke)
        return None

    t = teile.bauteile()
    schlafen = t.schlafen

    def schlafen_ohne_sperre(sekunden: float) -> None:
        with sperre(bausperre):                                 # beim Warten haelt sie dieser Lauf nicht
            schlafen(sekunden)

    t.schlafen, teile.speicher = schlafen_ohne_sperre, 0
    assert fahren(lauf, Rollen(), bausteine(probe), t) == HALT
    assert lauf.stand()["halt"]["grund"] == "speicher" and geprueft == [] and teile.von("schlafen")

    ablauf._weiter(lauf)
    teile.speicher = 8 * 1024 ** 3
    with sperre(bausperre):
        assert fahren(lauf, Rollen(), bausteine(probe), teile.bauteile()) == HALT
    assert lauf.stand()["halt"]["grund"] == "werkbank" and geprueft == []

    ablauf._weiter(lauf)
    assert fahren(lauf, trocken.sitzung, bausteine(probe), t, trockenlauf=True) == FERTIG
    assert geprueft == ["erklaer-a"]


def test_halt_vor_der_bildpruefung_ist_ein_halt_wie_jeder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                          ablage: Path, teile: BauteileAttrappe,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    teile.speicher = 0
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [
        f"Angehalten: {lauf.stand()['halt']['satz']}", f"Weiter mit: fortsetzen {lauf.kennung}"]


def test_kaputte_bausperre_ist_nicht_belegt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                            teile: BauteileAttrappe) -> None:
    """Nur eine gehaltene Sperre heisst warten; laesst sie sich gar nicht setzen, sagt der Lauf das sofort."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    (tmp_path / "arbeit" / "bau.sperre").mkdir()
    with pytest.raises(LaufFehler, match="nicht setzen"):
        fahren(lauf, Rollen(), bausteine(lambda *_: None), teile.bauteile())
    assert teile.von("schlafen") == [] and lauf.stand()["halt"] is None


# --- Echte Sitzungen mit falschem Hermes -----------------------------------------------------------------------------


class FalscherHermes:
    """Steht fuer ``subprocess.Popen``: ``hermes mcp test regie`` ist gruen, ``hermes chat`` schreibt, was ``antwort``
    fuer die Rolle liefert. Der Budgetstand liegt daneben in ``stand.json``."""

    def __init__(self, tmp_path: Path, antwort: Callable[[str], str], mcp: str | None = None, code: int = 0) -> None:
        self.stand, self.antwort, self.mcp, self.code = tmp_path / "stand.json", antwort, mcp, code
        self.chats: list[tuple[list[str], dict[str, Any]]] = []
        self.tests: list[list[str]] = []
        self.umgebungen: list[dict[str, str]] = []
        self.pid = -1

    def buchen(self, agent: str, anzahl: int) -> None:
        stand = json.loads(self.stand.read_text(encoding="utf-8"))
        stand[agent] += anzahl
        self.stand.write_text(json.dumps(stand), encoding="utf-8")

    def __call__(self, args: list[str], **kwargs: Any) -> FalscherHermes:
        self.umgebungen.append(kwargs["env"])
        config = yaml.safe_load((Path(kwargs["env"]["HERMES_HOME"]) / "config.yaml").read_text(encoding="utf-8"))
        server = config["mcp_servers"]["regie"]
        if args[1:3] == ["mcp", "test"]:
            self.tests.append(args)
            text = f"Connected\n  {server['tools']['include'][0]}\n" if self.mcp is None else self.mcp
        else:
            self.chats.append((args, config))
            text = self.antwort(server["env"]["VIDEO_REGIE_ROLLE"])
        kwargs["stdout"].write(text.encode("utf-8"))
        kwargs["stdout"].flush()
        return self

    def wait(self, timeout: float | None = None) -> int:
        return self.code if self.chats else 0


def antwortet(url: str, zeitlimit_s: float) -> int:
    return 200


def echte_angaben(tmp_path: Path, agenten: tuple[str, ...] = ("video-regie", "video-pruefer")) -> list[str]:
    hermes = tmp_path / "hermes.exe"
    hermes.write_bytes(b"")
    hermes.chmod(0o755)
    (tmp_path / "stand.json").write_text(json.dumps(dict.fromkeys(agenten, 5)), encoding="utf-8")
    skript = tmp_path / "budget_attrappe.py"
    skript.write_text(
        "import json\nfrom pathlib import Path\n\n"
        "def tagesstand(*, jetzt=None):\n"
        "    name = 'stand.json' if jetzt is None else f'stand-{jetzt:%Y-%m-%d}.json'\n"
        "    stand = json.loads((Path(__file__).parent / name).read_text(encoding='utf-8'))\n"
        "    datum = stand.pop('datum', '2026-01-01')\n"
        "    return {'datum': datum, 'agenten': [{'agent': name, 'heute': heute} for name, heute in stand.items()]}\n",
        encoding="utf-8")
    return ["--zugang-regie", ZUGANG_REGIE, "--zugang-pruefer", ZUGANG_PRUEFER, "--hermes", str(hermes),
            "--python-hermes", "py.exe", "--budget", str(skript)]


def test_echte_sitzungen_zaehlen_und_trennen_die_rollen(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MARKETING_BILD_KEY", "nur-ein-testwert")
    rollen = Rollen()

    def antwort(rolle: str) -> str:
        rollen(lauf, rolle, 0)
        hermes.buchen(f"video-{rolle}", {"regie": 7, "pruefer": 2}[rolle])
        return "Alles abgegeben."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 0
    assert lauf.stand()["aufrufe"] == {"regie": 7, "pruefer": 2} and lauf.stand()["trocken"] is False
    assert len(hermes.tests) == 1 and hermes.tests[0][1:] == ["mcp", "test", "regie"]
    (regie, regie_config), (pruefer, pruefer_config) = hermes.chats
    assert regie[1:3] == ["chat", "-q"] and regie[4:] == ["-Q", "--max-turns", "166"]
    assert pruefer[4:] == ["-Q", "--max-turns", "20"]
    assert (regie_config["model"]["base_url"], pruefer_config["model"]["base_url"]) == (ZUGANG_REGIE, ZUGANG_PRUEFER)
    assert regie_config["mcp_servers"]["regie"]["command"] == "py.exe"
    assert sorted(ordner.name for ordner in (lauf.ordner / "heim").iterdir()) == ["pruefer-1", "regie-1"]
    assert not any("MARKETING_BILD_KEY" in umgebung for umgebung in hermes.umgebungen)
    text, daten = bericht(lauf)
    assert "Trockenlauf" not in text and daten["aufrufe"] == {"regie": 7, "pruefer": 2}


@pytest.mark.parametrize("nachher", ["kaputt", '{"video-regie": 1, "video-pruefer": 5}', '{"video-pruefer": 5}'])
def test_zaehlung_unlesbar_zaehlt_voll(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, nachher: str) -> None:
    """Unlesbar, weniger als vorher (Mitternacht) oder ohne den Agenten: Es zaehlt, was die Sitzung hoechstens
    durfte."""
    def antwort(rolle: str) -> str:
        (tmp_path / "stand.json").write_text(nachher, encoding="utf-8")
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert lauf.stand()["aufrufe"]["regie"] == 166


def test_sitzung_ohne_buchung_haelt(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path) -> None:
    """Zeigt ein Zugang auf einen anderen Agenten, zaehlt niemand mit: Dann ist nach einer Sitzung Schluss."""
    rollen = Rollen()
    hermes = FalscherHermes(tmp_path, lambda rolle: rollen(lauf, rolle, 0).ausgabe)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert "nichts gebucht" in lauf.stand()["halt"]["satz"] and len(hermes.chats) == 1


def test_unbekannter_agent_startet_nicht(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    angaben = echte_angaben(tmp_path, ("video-regie",))
    assert befehl(teile, "starten", lauf.kennung, *angaben, starten=hermes, abrufen=antwortet) == 1
    assert "video-pruefer" in capsys.readouterr().out
    assert hermes.chats == hermes.tests == [] and lauf.lesen_json("vorgaben.json") is None


@pytest.mark.parametrize("tot", [ZUGANG_REGIE, ZUGANG_PRUEFER])
def test_toter_zugang_haelt_vor_dem_vorbereiten(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, tot: str,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    """Auch der des Pruefers zaehlt schon jetzt, nicht erst nach dem Bauen."""
    def einer_weg(url: str, zeitlimit_s: float) -> int:
        if url.startswith(tot):
            raise ConnectionRefusedError
        return 200

    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=einer_weg) == 1
    ausgabe = capsys.readouterr().out
    assert {ZUGANG_REGIE: "video-regie", ZUGANG_PRUEFER: "video-pruefer"}[tot] in ausgabe
    assert "127.0.0.1" not in ausgabe and hermes.tests == hermes.chats == []
    assert lauf.lesen_json("vorgaben.json") is None and lauf.stand()["halt"] is None


def test_fehlendes_hermes_haelt_vor_dem_vorbereiten(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    angaben = echte_angaben(tmp_path)
    (tmp_path / "hermes.exe").unlink()
    assert befehl(teile, "starten", lauf.kennung, *angaben, abrufen=antwortet) == 1
    assert "--hermes" in capsys.readouterr().out and lauf.lesen_json("vorgaben.json") is None


def test_server_laedt_nicht_startet_keine_sitzung(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path) -> None:
    hermes = FalscherHermes(tmp_path, lambda rolle: "",
                            mcp="MCP server 'regie' requires the 'mcp' Python SDK, but it is not installed.")
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert "--paket-ordner" in lauf.stand()["halt"]["satz"] and hermes.chats == []
    assert lauf.stand()["aufrufe"] == {"regie": 0, "pruefer": 0}


def test_haengende_sitzung_haelt_mit_satz(lauf: Lauf, monkeypatch: pytest.MonkeyPatch) -> None:
    grenzen = []

    def haengt(heim: Path, argumente: list[str], zeitlimit_s: float, *_: Any) -> dict[str, Any]:
        grenzen.append(zeitlimit_s)
        return {"sekunden": zeitlimit_s, "ausgabe": "", "code": None, "haengt": True}

    monkeypatch.setattr(sitzung, "_hermes_lauf", haengt)
    monkeypatch.setattr(sitzung, "mcp_bereit", lambda *_, **__: {"ok": True})
    hermes = sitzung.HermesSitzung({"regie": ZUGANG_REGIE}, "hermes", "py.exe", None,
                                   lambda: {"agenten": [{"agent": "video-regie", "heute": 1}]}, abrufen=antwortet)
    assert "Zeitlimit" in (hermes(lauf, "regie", 10).abbruch or "") and grenzen == [5400]
    assert "sitzung_offen" in lauf.stand()                      # den Vermerk loescht, wer die Aufrufe bucht


def test_starten_ohne_oder_mit_falschem_zugang_ist_ein_bedienfehler(lauf: Lauf, teile: BauteileAttrappe,
                                                                    tmp_path: Path) -> None:
    assert befehl(teile, "starten", lauf.kennung) == 2
    angaben = echte_angaben(tmp_path)
    angaben[1] = "http://localhost:8156/v1"
    assert befehl(teile, "starten", lauf.kennung, *angaben) == 2


def test_fehlercode_von_hermes_haelt_und_behaelt_die_arbeit(lauf: Lauf, teile: BauteileAttrappe,
                                                           tmp_path: Path) -> None:
    def antwort(rolle: str) -> str:
        konzept_abgeben(lauf, konzept_text())
        hermes.buchen("video-regie", 2)
        return "Traceback"

    hermes = FalscherHermes(tmp_path, antwort, code=3)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    stand = lauf.stand()
    assert stand["halt"]["grund"] == "sitzung" and "Fehlercode 3" in stand["halt"]["satz"]
    assert stand["konzept"] is not None and stand["aufrufe"]["regie"] == 2 and len(hermes.chats) == 1


# --- Freigabe des Konzepts -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("ende", ["budget", "getoetet"])
def test_ungemeldetes_konzept_wird_nicht_freigegeben(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ende: str,
                                                    teile: BauteileAttrappe,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """Das Konzept lag vor, aber der Betreiber las nur einen Halt oder gar nichts: Erst sagen, dann freigeben."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, halt_nach_konzept=True)
    rollen = Rollen()

    def antwort(rolle: str) -> str:
        hermes.buchen("video-regie", 2)
        if lauf.stand()["konzept"] is None:
            konzept_abgeben(lauf, konzept_text())
            if ende == "getoetet":
                raise SystemExit                                # so weit kommt das Programm dann nicht mehr
            return "HTTP 503: Budget: abgelehnt (tagesgrenze)"
        rollen(lauf, rolle, 0)
        return "Budget: abgelehnt"

    hermes = FalscherHermes(tmp_path, antwort)
    angaben, mehr = echte_angaben(tmp_path), {"starten": hermes, "abrufen": antwortet}
    if ende == "getoetet":
        with pytest.raises(SystemExit):
            befehl(teile, "starten", lauf.kennung, *angaben, **mehr)
    else:
        assert befehl(teile, "starten", lauf.kennung, *angaben, **mehr) == 1
    assert "Das Konzept ist fertig" not in capsys.readouterr().out

    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, **mehr) == 0
    assert "Das Konzept ist fertig" in capsys.readouterr().out
    assert (lauf.schritt(), len(hermes.chats), lauf.stand()["konzept_frei"]) == (HALT_KONZEPT, 1, False)
    assert lauf.stand()["halt"] is None and lauf.stand()["aufrufe"]["regie"] == 2

    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, **mehr) == 1
    assert lauf.stand()["konzept_frei"] is True and len(hermes.chats) == 2


@pytest.mark.parametrize("geaendert", [True, False])
def test_material_kommt_zum_freigegebenen_konzept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, geaendert: bool,
                                                  teile: BauteileAttrappe) -> None:
    """Hat der Betreiber das Konzept geaendert, wird das Material dafuer noch einmal geholt, vor der Gliederung."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, halt_nach_konzept=True)
    fragen: list[str] = []

    def kontext(mandant: str, frage: str, **_: Any) -> Kontext:
        assert lauf.stand()["gliederung"] is None
        fragen.append(frage)
        return Kontext([Dokument("Neu.md" if "Neuer Gedanke" in frage else "Marke.md", "12 Schichten.", "marke")], [])

    teile_von_aussen = bausteine()
    teile_von_aussen.kontext = kontext
    assert fahren(lauf, Rollen(), teile_von_aussen, teile.bauteile()) == HALT_KONZEPT
    if geaendert:
        seite = lauf.stand()["konzept"]
        seite["stufen"][0]["szenen"][0]["kurz"] = "Neuer Gedanke"
        (lauf.ordner / "konzept.html").write_text(konzept_html(seite, "Neu"), encoding="utf-8")
    fragen.clear()

    def nichts(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        return Sitzung(0, "", "Ende.")

    assert fahren(lauf, nichts, teile_von_aussen, teile.bauteile(), konzept_frei=True) == HALT
    assert lauf.stand()["gliederung"] is not None
    assert ["Neuer Gedanke" in frage for frage in fragen] == ([False, True] if geaendert else [False])
    unterlagen = lauf.lesen_json("material.json")
    assert unterlagen is not None and unterlagen["dokumente"][0]["name"] == ("Neu.md" if geaendert else "Marke.md")


# --- Zaehlung und Deckel ---------------------------------------------------------------------------------------------


def test_eine_kurze_lesestoerung_kostet_nichts(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    def antwort(rolle: str) -> str:
        hermes.buchen("video-regie", 4)
        gut = hermes.stand.read_text(encoding="utf-8")
        hermes.stand.write_text("kaputt", encoding="utf-8")
        monkeypatch.setattr(sitzung.time, "sleep", lambda s: hermes.stand.write_text(gut, encoding="utf-8"))
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert lauf.stand()["aufrufe"]["regie"] == 4


@pytest.mark.parametrize(("neu", "alt", "aufrufe"), [(2, 9, 6), (2, None, 2), (0, None, 1), (0, 5, 1), (900, 9, 166)])
def test_sitzung_ueber_mitternacht(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, neu: int, alt: int | None,
                                   aufrufe: int) -> None:
    """Vorher standen 5 am alten Tag. Es zaehlt der neue Tag und was vom alten noch zu lesen ist, mindestens 1."""
    def antwort(rolle: str) -> str:
        def tag(datum: str, heute: int) -> str:
            return json.dumps({"datum": datum, "video-regie": heute, "video-pruefer": 0})
        hermes.stand.write_text(tag("2026-01-02", neu), encoding="utf-8")
        if alt is not None:
            (tmp_path / "stand-2026-01-01.json").write_text(tag("2026-01-01", alt), encoding="utf-8")
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert lauf.stand()["aufrufe"]["regie"] == aufrufe


def test_unlesbare_zaehlung_geht_nie_ueber_den_deckel_und_der_laesst_sich_heben(
        lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Die erste Sitzung durfte 166, mit acht Szenen gilt 96: Geschaetzt wird hoechstens bis dahin."""
    def antwort(rolle: str) -> str:
        if lauf.stand()["konzept"] is None:
            konzept_abgeben(lauf, konzept_text())
            hermes.stand.write_text("kaputt", encoding="utf-8")
        else:
            hermes.buchen("video-regie", 10)
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    angaben, mehr = echte_angaben(tmp_path), {"starten": hermes, "abrufen": antwortet}
    assert befehl(teile, "starten", lauf.kennung, *angaben, **mehr) == 1
    assert lauf.stand()["aufrufe"]["regie"] == 96
    halt, ausgabe = lauf.stand()["halt"], capsys.readouterr().out
    assert halt["grund"] == "deckel" and "--deckel-plus" in halt["satz"]
    assert "Weiter mit" not in ausgabe
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), **mehr) == 1
    assert "Weiter mit" not in capsys.readouterr().out

    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, "--deckel-plus", "10", **mehr) == 1
    assert len(hermes.chats) == 2 and hermes.chats[-1][0][-1] == "10"
    assert lauf.stand()["deckel_bis"] == {"regie": 106} and lauf.stand()["aufrufe"]["regie"] == 106
    assert [(z["rolle"], z["plus"]) for z in protokoll(lauf, "deckel_plus")] == [("regie", 10)]


def test_deckel_plus_zaehlt_ab_dem_verbrauch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             teile: BauteileAttrappe) -> None:
    """Wer schon ueber dem Deckel liegt, bekommt trotzdem so viele neue Aufrufe, wie er angibt; und nur die Rolle,
    die ihn erreicht hat."""
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    lauf.aendern(lambda stand: stand["aufrufe"].update(regie=200))
    assert los(lauf, teile) == HALT
    ablauf._weiter(lauf, 5)
    rollen = Rollen()
    assert los(lauf, teile, rollen) == FERTIG
    assert rollen.sitzungen == [("regie", 5), ("pruefer", 20)] and lauf.stand()["deckel_bis"] == {"regie": 205}


def test_hermes_bekommt_den_deckel_der_liste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             teile: BauteileAttrappe) -> None:
    """Der Rest der Liste steht im Aufruf und im Heim der Sitzung, die naechste hat wieder den der Regie."""
    lauf, rollen = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True), Rollen()
    lauf.aendern(lambda stand: stand["aufrufe"].update(aussagen=3))

    def antwort(rolle: str) -> str:
        rollen(lauf, rolle, 0)
        hermes.buchen("video-regie", 5)
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 0
    assert [(args[-2:], config["agent"]["max_turns"]) for args, config in hermes.chats] == [
        (["--max-turns", "9"], 9), (["--max-turns", "166"], 166)]
    assert lauf.stand()["aufrufe"] == {"regie": 5, "pruefer": 0, "aussagen": 8}


def test_unlesbare_zaehlung_fuellt_nur_das_konto_der_liste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           teile: BauteileAttrappe) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)

    def antwort(rolle: str) -> str:
        aussagen_abgeben(lauf, liste_text())                    # der Schritt ist danach schon das Konzept
        hermes.stand.write_text("kaputt", encoding="utf-8")
        return "Ende."

    hermes = FalscherHermes(tmp_path, antwort)
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert lauf.stand()["aufrufe"] == {"regie": 0, "pruefer": 0, "aussagen": 12}


@pytest.mark.parametrize(("konto", "gebucht"), [
    ({"sitzung_konto": "aussagen"}, {"regie": 0, "pruefer": 0, "aussagen": 5}),
    ({}, {"regie": 5, "pruefer": 0})])                          # ein Stand von vor dem eigenen Konto
def test_abgestuerzte_sitzung_bucht_auf_das_konto_mit_dem_sie_begann(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, konto: dict[str, str], gebucht: dict[str, int]) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    offen = {"rolle": "regie", "vorher": 5, "datum": "2026-01-01", "max_turns": 12, "heim": "h", "pid": None,
             "gestartet": None}
    lauf.aendern(lambda stand: stand.update(sitzung_offen=offen, **konto))
    aussagen_abgeben(lauf, liste_text())                        # angenommen, dann starb das Programm

    def tagesstand(**_: Any) -> dict[str, Any]:
        return {"datum": "2026-01-01", "agenten": [{"agent": "video-regie", "heute": 10}]}

    ablauf._nachzaehlen(lauf, sitzung.HermesSitzung({}, None, "py.exe", None, tagesstand))
    assert lauf.stand()["aufrufe"] == gebucht and "sitzung_offen" not in lauf.stand()
    assert [(zeile["rolle"], zeile["aufrufe"]) for zeile in protokoll(lauf, "sitzung_nachgezaehlt")] == [
        (konto.get("sitzung_konto", "regie"), 5)]


def test_abgestuerzter_pruefer_bucht_nicht_auf_die_aussagenliste(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    aussagen_abgeben(lauf, liste_text())
    bis_pruefung(lauf).aendern(lambda stand: stand.update(sitzung_konto="aussagen"))        # von der ersten Sitzung

    def sterben(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        lauf.aendern(lambda stand: stand.update(sitzung_offen={
            "rolle": rolle, "vorher": 5, "datum": "2026-01-01", "max_turns": max_turns, "heim": "h", "pid": None,
            "gestartet": None}))
        raise SystemExit

    with pytest.raises(SystemExit):
        ablauf._sitzung(lauf, "pruefer", sterben, trockenlauf=False)

    def tagesstand(**_: Any) -> dict[str, Any]:
        return {"datum": "2026-01-01", "agenten": [{"agent": "video-pruefer", "heute": 9}]}

    ablauf._nachzaehlen(lauf, sitzung.HermesSitzung({}, None, "py.exe", None, tagesstand))
    assert lauf.stand()["aufrufe"] == {"regie": 0, "pruefer": 4} and "sitzung_offen" not in lauf.stand()


@pytest.mark.parametrize("wert", ["0", "51", "viel"])
def test_deckel_plus_hat_grenzen(lauf: Lauf, teile: BauteileAttrappe, wert: str) -> None:
    assert befehl(teile, "fortsetzen", lauf.kennung, "--trocken", "--deckel-plus", wert) == 2


def test_deckel_plus_nur_am_deckel(lauf: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    lauf.halten("bau", "Szene 3 ließ sich nicht bauen.")
    assert befehl(teile, "fortsetzen", lauf.kennung, "--trocken", "--deckel-plus", "5") == 1
    assert "--deckel-plus" in capsys.readouterr().out and lauf.stand()["halt"]["grund"] == "bau"


# --- Abgebrochene Sitzungen ------------------------------------------------------------------------------------------


def test_strg_c_beendet_bucht_und_haelt(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    beendet: list[int] = []
    monkeypatch.setattr(probe_lauf, "_baum_beenden", beendet.append)

    class Unterbrochen(FalscherHermes):
        def wait(self, timeout: float | None = None) -> int:
            if not self.chats:
                return 0
            assert lauf.stand()["sitzung_offen"] | {"heim": "", "pid": 0, "gestartet": 0} == {
                "rolle": "regie", "vorher": 5, "datum": "2026-01-01", "max_turns": 166, "heim": "", "pid": 0,
                "gestartet": 0}
            self.buchen("video-regie", 4)
            raise KeyboardInterrupt

    hermes = Unterbrochen(tmp_path, lambda rolle: "")
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    stand = lauf.stand()
    assert beendet == [hermes.pid] and stand["aufrufe"]["regie"] == 4 and "sitzung_offen" not in stand
    assert stand["halt"]["grund"] == "sitzung" and "Strg+C" in stand["halt"]["satz"]


@pytest.mark.parametrize("stelle", ["bauen", "server"])
def test_strg_c_ausserhalb_einer_sitzung(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, stelle: str,
                                         im_prozess: None, capsys: pytest.CaptureFixture[str],
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Satz und Rueckgabe 1, kein Stapel von Aufrufen; die Sperre ist danach frei und nichts angehalten."""
    def abbrechen(*_: Any, **__: Any) -> Any:
        raise KeyboardInterrupt

    if stelle == "bauen":
        kaputt = teile.bauteile()
        kaputt.rendern = abbrechen
        ergebnis = main(["starten", lauf.kennung, "--trocken"], bausteine=bausteine(), bauteile=kaputt)
    else:
        monkeypatch.setattr(sitzung, "mcp_bereit", abbrechen)
        ergebnis = befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), abrufen=antwortet)
    assert ergebnis == 1 and "Strg+C" in capsys.readouterr().out.splitlines()[-1]
    with sperre(lauf.pfad("lauf.sperre")):
        assert lauf.stand()["halt"] is None and "sitzung_offen" not in lauf.stand()


@pytest.mark.parametrize(("ende_passt", "fehler", "laeuft"), [
    (True, psutil.AccessDenied(77), True), (False, psutil.AccessDenied(77), False),
    (True, psutil.NoSuchProcess(77), False), (True, None, False)])
def test_hermes_mit_unlesbarer_umgebung(monkeypatch: pytest.MonkeyPatch, ende_passt: bool, fehler: Exception | None,
                                        laeuft: bool) -> None:
    """Laesst sich der Heimordner nicht lesen, zaehlen die Argumente: Nur genau unsere heissen, dass sie noch laeuft."""
    offen = {"rolle": "regie", "max_turns": 9, "heim": "h", "pid": None, "gestartet": None}

    class Prozess:
        pid = 77
        info = {"cmdline": ["hermes.exe", *(sitzung._argumente("regie", 9) if ende_passt else ["chat"])]}

        def environ(self) -> dict[str, str]:
            if fehler is not None:
                raise fehler
            return {"HERMES_HOME": "ein anderer"}

    monkeypatch.setattr(sitzung.psutil, "process_iter", lambda _: iter([Prozess()]))
    assert sitzung.laufende(offen) == (77 if laeuft else None)


def test_ohne_vermerk_bleibt_kein_hermes_zurueck(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """Laesst sich die PID nicht vermerken, endet der eben gestartete Prozess wieder."""
    beendet: list[int] = []
    monkeypatch.setattr(sitzung, "_baum_beenden", beendet.append)

    def kaputt(pid: int) -> float | None:
        raise LaufFehler("Der Stand ließ sich nicht schreiben.")

    monkeypatch.setattr(sitzung, "_startzeit", kaputt)
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    assert befehl(teile, "starten", lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
    assert beendet == [hermes.pid]


FALSCHES_PROGRAMM = """
import json, os, sys, time
from pathlib import Path

ordner = Path(__file__).parent
if sys.argv[1:3] == ["mcp", "test"]:
    print("Connected auftrag_lesen")
    sys.exit(0)
with (ordner / "starts.txt").open("a", encoding="utf-8") as strom:
    strom.write(f"{os.getpid()}\\n")
stand = json.loads((ordner / "stand.json").read_text(encoding="utf-8"))
stand["video-regie"] += 2
(ordner / "stand.json").write_text(json.dumps(stand), encoding="utf-8")
(ordner / "gebucht").touch()
frist = time.monotonic() + 180                  # endet auch dann, wenn der Test nicht aufraeumt
while not (ordner / "ende").exists() and time.monotonic() < frist:
    time.sleep(0.1)
"""
ELTERNPROGRAMM = """
import os, sys
from pathlib import Path
from spaces.video.regie.werkzeuge.ablauf import main
from spaces.video.tests.test_regie_werkzeug_ablauf import BauteileAttrappe, antwortet, bausteine

ordner = Path(sys.argv[1])
(ordner / "eltern.txt").write_text(str(os.getpid()), encoding="utf-8")
main(sys.argv[2:], bausteine=bausteine(), bauteile=BauteileAttrappe(ordner / "eltern").bauteile(), abrufen=antwortet)
"""


def warten_auf(was: Callable[[], object], sekunden: float, satz: str) -> None:
    frist = time.monotonic() + sekunden
    while not was():
        assert time.monotonic() < frist, satz
        time.sleep(0.1)


@pytest.fixture
def aufraeumen(tmp_path: Path) -> Iterator[list[subprocess.Popen[bytes]]]:
    """Beendet am Ende genau die Prozesse dieses Tests, auch wenn er scheitert."""
    kinder: list[subprocess.Popen[bytes]] = []
    baum: dict[int, psutil.Process] = {}
    yield kinder
    (tmp_path / "ende").touch()
    pids = [kind.pid for kind in kinder]
    for name in ("eltern.txt", "starts.txt"):
        if (tmp_path / name).is_file():
            pids += map(int, (tmp_path / name).read_text(encoding="utf-8").split())
    for pid in pids:
        try:
            prozess = psutil.Process(pid)
            if str(tmp_path) in " ".join(prozess.cmdline()):    # die PID koennte schon jemand anderem gehoeren
                baum |= {p.pid: p for p in (prozess, *prozess.children(recursive=True))}
        except psutil.Error:
            continue
    _, offen = psutil.wait_procs(list(baum.values()), timeout=5)
    for prozess in offen:
        prozess.kill()
    psutil.wait_procs(offen, timeout=10)
    for kind in kinder:
        kind.wait(timeout=10)


def mit_falschem_programm(tmp_path: Path) -> list[str]:
    """Die Angaben fuer einen Lauf mit einem kleinen echten Programm als Hermes, wie bei Hermes hinter einer Huelle."""
    angaben = echte_angaben(tmp_path)
    programm = tmp_path / "falsch.py"
    programm.write_text(FALSCHES_PROGRAMM, encoding="utf-8")
    huelle = tmp_path / ("hermes.cmd" if os.name == "nt" else "hermes")
    huelle.write_text(f'@"{sys.executable}" "{programm}" %*\r\n' if os.name == "nt"
                      else f'#!/bin/sh\n"{sys.executable}" "{programm}" "$@"\n', encoding="utf-8", newline="")
    huelle.chmod(0o755)
    angaben[angaben.index("--hermes") + 1] = str(huelle)
    return angaben


def test_getoetetes_programm_startet_keine_zweite_sitzung(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                          aufraeumen: list[subprocess.Popen[bytes]],
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    """Mit echten Prozessen: Das Programm stirbt, sein Hermes laeuft weiter und bucht."""
    angaben = mit_falschem_programm(tmp_path)
    (tmp_path / "eltern.py").write_text(ELTERNPROGRAMM, encoding="utf-8")
    with (tmp_path / "eltern.log").open("wb") as log:
        aufraeumen.append(subprocess.Popen(
            [sys.executable, str(tmp_path / "eltern.py"), str(tmp_path), "starten", lauf.kennung, *angaben],
            cwd=WURZEL, env=os.environ | {"PYTHONPATH": str(WURZEL)}, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT))
    warten_auf(lambda: (tmp_path / "gebucht").exists() or aufraeumen[0].poll() is not None, 150, "Hermes begann nicht")
    assert (tmp_path / "gebucht").exists(), (tmp_path / "eltern.log").read_text(encoding="utf-8", errors="replace")
    psutil.Process(int((tmp_path / "eltern.txt").read_text())).kill()
    aufraeumen[0].wait(timeout=30)

    offen = lauf.stand()["sitzung_offen"]
    assert psutil.Process(offen["pid"]).create_time() == offen["gestartet"]
    for name in ("starten", "fortsetzen"):
        assert befehl(teile, name, lauf.kennung, *angaben, abrufen=antwortet) == 1
        satz = capsys.readouterr().out
        assert f"PID {offen['pid']}" in satz and "nichts gestartet" in satz
    starts = tmp_path / "starts.txt"
    [kind] = map(int, starts.read_text(encoding="utf-8").split())
    assert psutil.pid_exists(kind) and lauf.stand()["aufrufe"]["regie"] == 0

    aussen = psutil.Process(offen["pid"])                       # nur die Huelle; Hermes darunter lebt noch
    aussen.kill()
    aussen.wait(timeout=10)
    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, abrufen=antwortet) == 1
    assert "nichts gestartet" in capsys.readouterr().out and len(starts.read_text().split()) == 1

    (tmp_path / "ende").touch()
    warten_auf(lambda: not psutil.pid_exists(kind), 20, "Hermes endete nicht")
    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, abrufen=antwortet) == 1
    assert [zeile["aufrufe"] for zeile in protokoll(lauf, "sitzung_nachgezaehlt")] == [2]
    stand = lauf.stand()
    assert stand["aufrufe"]["regie"] == 4 and "sitzung_offen" not in stand      # die alte und die neue Sitzung
    assert len(starts.read_text().split()) == 2 and stand["halt"]["grund"] == "ohne_fortschritt"


def test_strg_c_beendet_den_echten_baum(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                        aufraeumen: list[subprocess.Popen[bytes]]) -> None:
    def starten(argumente: list[str], **angaben: Any) -> subprocess.Popen[bytes]:
        kind = subprocess.Popen(argumente, **angaben)
        if "chat" in argumente:
            aufraeumen.append(kind)
            warten_auf((tmp_path / "gebucht").exists, 60, "Hermes begann nicht")

            def wait(timeout: float | None = None) -> int:
                raise KeyboardInterrupt

            kind.wait = wait                                    # type: ignore[method-assign]
        return kind

    angaben = mit_falschem_programm(tmp_path)
    try:
        assert befehl(teile, "starten", lauf.kennung, *angaben, starten=starten, abrufen=antwortet) == 1
    finally:
        for kind in aufraeumen:
            del kind.wait                                       # type: ignore[method-assign]
    [pid] = map(int, (tmp_path / "starts.txt").read_text(encoding="utf-8").split())
    stand = lauf.stand()
    assert not psutil.pid_exists(pid) and "Strg+C" in stand["halt"]["satz"]
    assert stand["aufrufe"]["regie"] == 2 and "sitzung_offen" not in stand


# --- Aufdruck und Quellenkarte ---------------------------------------------------------------------------------------

ENDE = ("zusammenfuegen", "karte", "abschliessen")
ENDE_DATEIEN = ("video.mp4", "probe-video.mp4", "zusammen.mp4", "quellenkarte.mp4")


def am_ende(teile: BauteileAttrappe) -> list[str]:
    return [aufruf[0] for aufruf in teile.aufrufe if aufruf[0] in ENDE]


def dateien_am_ende(lauf: Lauf) -> list[str]:
    return [name for name in ENDE_DATEIEN if lauf.pfad(name).exists()]


def szenen_dauer(lauf: Lauf) -> float:
    return sum(szene["clip"]["dauer_s"] for szene in lauf.stand()["szenen"])


def am_zusammenfuegen(lauf: Lauf, teile: BauteileAttrappe, bauteile: Bauteile | None = None) -> dict[str, Any]:
    """Texte, Clips und Befund stehen; nur der letzte Schritt laeuft, mit ``bauteile`` oder der Attrappe."""
    aussagen_abgeben(lauf, liste_text())
    bis_pruefung(lauf)
    lauf.aendern(lambda stand: [szene.update(clip=None) for szene in stand["szenen"]])
    bauen.alle_bauen(lauf, teile.bauteile())
    befund_abgeben(lauf, befund_text(lauf))
    return bauen.video_zusammenfuegen(lauf, bauteile or teile.bauteile())


def test_film_aus_fachquellen_wird_nur_mit_aufdruck_fertig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                           teile: BauteileAttrappe) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    teile.abschluss_fehler = RenderFehler("kaputt")
    assert los(lauf, teile) == HALT
    assert lauf.stand()["video"] is None and lauf.stand()["halt"]["grund"] == "bau"
    assert dateien_am_ende(lauf) == [] and lauf.lesen_json("video.json") is None
    teile.abschluss_fehler = None
    ablauf._weiter(lauf)
    assert los(lauf, teile) == FERTIG
    video = lauf.lesen_json("video.json")
    assert video["aufdruck"] == bildbau.AUFDRUCK and video["karte_s"] == 5.0
    assert am_ende(teile)[-3:] == list(ENDE)
    assert dateien_am_ende(lauf) == ["video.mp4"]
    assert video["dauer_s"] == pytest.approx(szenen_dauer(lauf) + 5)
    assert lauf.stand()["video"] == {feld: video[feld] for feld in ("datei", "dauer_s", "probe", "karte_s", "aufdruck")}

    zusammen, karte = lauf.pfad("zusammen.mp4"), lauf.pfad("quellenkarte.mp4")
    assert teile.von("zusammenfuegen")[-1][1] == zusammen
    assert teile.von("karte")[-1] == (["Muster GmbH (2024): Leitfaden Beispiel 2024"] * 2, karte)
    assert teile.von("abschliessen")[-1] == (zusammen, karte, lauf.pfad("video.mp4"))


def test_bildfilm_aus_fachquellen_traegt_aufdruck_und_karte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                            teile: BauteileAttrappe) -> None:
    lauf = fachlauf(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)))
    assert los(lauf, teile) == FERTIG, lauf.stand()["halt"]
    assert am_ende(teile) == list(ENDE) and dateien_am_ende(lauf) == ["video.mp4"]
    assert lauf.stand()["video"]["aufdruck"] == bildbau.AUFDRUCK


@pytest.mark.parametrize("machart", ["folien", "bild"])
def test_ohne_fachquellen_kein_abschluss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                         machart: str) -> None:
    lauf = bildlauf(tmp_path, monkeypatch) if machart == "bild" else lauf_anlegen(tmp_path, monkeypatch)
    assert los(lauf, teile) == FERTIG, lauf.stand()["halt"]
    assert am_ende(teile) == ["zusammenfuegen"] and teile.von("zusammenfuegen")[0][1] == lauf.pfad("video.mp4")
    assert set(lauf.stand()["video"]) == {"datei", "dauer_s", "probe"} and dateien_am_ende(lauf) == ["video.mp4"]
    assert "Aufdruck" not in bericht(lauf)[0] and "Quellenkarte" not in bericht(lauf)[0]


def test_musik_liegt_nicht_unter_der_karte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           teile: BauteileAttrappe) -> None:
    musik = tmp_path / "musik" / "firma-a.mp3"
    musik.parent.mkdir()
    musik.write_bytes(b"Musik")
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    lauf = fachlauf(tmp_path, monkeypatch, stimme="setup")
    monkeypatch.setenv("MARKETING_VIDEO_MUSIK_ORDNER", str(musik.parent))
    assert los(lauf, teile, mit_kosten=True) == FERTIG, lauf.stand()["halt"]
    assert am_ende(teile) == list(ENDE)
    ((_, _, bett, stumm),) = teile.von("zusammenfuegen")
    assert (bett, stumm) == (musik, False)
    assert all(musik not in aufruf for name in ENDE[1:] for aufruf in teile.von(name))


def test_probe_aus_fachquellen_traegt_den_aufdruck(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   teile: BauteileAttrappe) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"probe": True})
    video = am_zusammenfuegen(lauf, teile)
    assert video["datei"] == "probe-video.mp4" and video["aufdruck"] == bildbau.AUFDRUCK
    assert teile.von("abschliessen")[0][2] == lauf.pfad("probe-video.mp4")
    assert dateien_am_ende(lauf) == ["probe-video.mp4"]


@pytest.mark.parametrize("stelle", ["zusammenfuegen", "karte", "abschliessen", "pruefen"])
@pytest.mark.parametrize("fehler", [RenderFehler("Das ging nicht."), OSError("Platte voll"), KeyboardInterrupt()],
                         ids=["render", "fremd", "abbruch"])
def test_nach_einem_fehler_liegt_kein_film_da(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              teile: BauteileAttrappe, stelle: str, fehler: BaseException) -> None:
    """ffmpeg laesst eine halbe Datei liegen."""
    lauf, bauteile = fachlauf(tmp_path, monkeypatch), teile.bauteile()
    if stelle == "pruefen":
        messen = bauteile.pruefen

        def pruefen(pfad: Path) -> dict[str, Any]:
            if pfad.name == "video.mp4":
                raise fehler
            return messen(pfad)

        bauteile.pruefen = pruefen
    else:
        def halb(*argumente: Any) -> None:
            argumente[-1 if stelle != "zusammenfuegen" else 1].write_bytes(b"halb")
            raise fehler

        setattr(bauteile, stelle, halb)
    erwartet = KeyboardInterrupt if isinstance(fehler, KeyboardInterrupt) else bauen.Angehalten
    with pytest.raises(erwartet):
        am_zusammenfuegen(lauf, teile, bauteile)
    assert dateien_am_ende(lauf) == []
    assert lauf.stand()["video"] is None and lauf.lesen_json("video.json") is None
    if erwartet is bauen.Angehalten:
        halt = lauf.stand()["halt"]
        assert halt["grund"] == "bau" and "Platte" not in halt["satz"]


def test_film_ohne_karte_bleibt_nicht_liegen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             teile: BauteileAttrappe) -> None:
    """Bei acht Szenen ist der Spielraum beim Verbinden vier Sekunden; eine fehlende Karte faellt trotzdem auf, auch
    wenn die Szenen zusammen etwas laenger sind als gemeldet."""
    lauf, bauteile = fachlauf(tmp_path, monkeypatch), teile.bauteile()
    bauteile.abschliessen = lambda film, karte, ziel: teile._aneinander([film], ziel)
    messen = bauteile.pruefen
    bauteile.pruefen = lambda pfad: {
        "dauer_s": messen(pfad)["dauer_s"] + (3 if pfad.name in ("zusammen.mp4", "video.mp4") else 0)}
    with pytest.raises(bauen.Angehalten, match="Quellenkarte"):
        am_zusammenfuegen(lauf, teile, bauteile)
    assert dateien_am_ende(lauf) == [] and lauf.stand()["video"] is None


def test_reste_eines_absturzes_zaehlen_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             teile: BauteileAttrappe) -> None:
    """Beim Verbinden liegt kein alter Film mehr unter dem Namen des Videos, und die Zwischendateien sind neu."""
    lauf, bauteile = fachlauf(tmp_path, monkeypatch), teile.bauteile()
    for name in ENDE_DATEIEN[0], *ENDE_DATEIEN[2:]:
        lauf.pfad(name).write_bytes(b"alt")
    verbinden, gesehen = bauteile.zusammenfuegen, []

    def zusammenfuegen(*argumente: Any) -> None:
        gesehen.append(lauf.pfad("video.mp4").exists())
        verbinden(*argumente)

    bauteile.zusammenfuegen = zusammenfuegen
    video = am_zusammenfuegen(lauf, teile, bauteile)
    assert gesehen == [False] and dateien_am_ende(lauf) == ["video.mp4"]
    assert video["dauer_s"] == pytest.approx(szenen_dauer(lauf) + 5)


def test_stand_nennt_das_video_erst_nach_dem_letzten_durchgang(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               teile: BauteileAttrappe) -> None:
    lauf, bauteile = fachlauf(tmp_path, monkeypatch), teile.bauteile()
    abschliessen, gesehen = bauteile.abschliessen, []

    def merken(film: Path, karte: Path, ziel: Path) -> None:
        gesehen.append((lauf.stand()["video"], lauf.lesen_json("video.json"), ziel.exists()))
        abschliessen(film, karte, ziel)

    bauteile.abschliessen = merken
    am_zusammenfuegen(lauf, teile, bauteile)
    assert gesehen == [(None, None, False)] and lauf.stand()["video"] is not None


def test_bericht_nennt_aufdruck_und_karte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                          teile: BauteileAttrappe) -> None:
    """Die Anteile gelten den Szenen: Mit Karte sind es dieselben Sekunden wie ohne."""
    lauf = fachlauf(tmp_path, monkeypatch, mischung=True)
    assert los(lauf, teile) == FERTIG, lauf.stand()["halt"]
    text, daten = bericht(lauf)
    assert text.count(f"\n- Aufdruck: „{bildbau.AUFDRUCK}“, am Ende 5 Sekunden Quellenkarte\n") == 1
    mit_karte = daten["mischung"]["anteile"]
    assert sum(mit_karte.values()) == pytest.approx(round(szenen_dauer(lauf), 1))

    video = lauf.lesen_json("video.json")
    ohne = {feld: wert for feld, wert in video.items() if feld not in ("karte_s", "aufdruck")}
    lauf.schreiben_json("video.json", ohne | {"dauer_s": video["dauer_s"] - 5})
    bericht_modul.schreiben(lauf)
    text, daten = bericht(lauf)
    assert daten["mischung"]["anteile"] == mit_karte and "Aufdruck" not in text and "Quellenkarte" not in text


# --- Bericht, Stimme und Befehle -------------------------------------------------------------------------------------


@pytest.mark.usefixtures("im_prozess")
def test_probe_steht_im_bericht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                teile: BauteileAttrappe) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5, auch_entwurf=True)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG
    text, daten = bericht(lauf)
    assert daten["video"]["probe"] is True and daten["video"]["datei"] == "probe-video.mp4"
    assert "- Probe: ja" in text and "probe-video.mp4" in text


def test_bericht_nennt_alles(lauf: Lauf, teile: BauteileAttrappe, ablage: Path) -> None:
    assert los(lauf, teile, Rollen([{3: "Bitte klarer."}])) == FERTIG
    text, daten = bericht(lauf)
    assert text.startswith("# Video fertig\n")
    assert text.index("video.mp4") < text.index("Skill") < text.index("Befund") < text.index("Aufrufe")
    assert "- Probe: nein" in text and "Regie 6" in text and "Prüfer 6" in text and "stumm" in text
    assert set(daten["dauer_je_schritt"]) == {"Schreiben", "Bauen", "Prüfen", "Zusammenfügen"}
    assert daten["nachgebessert"] == [3] and "Ohne Video-Skill" in text
    assert str(lauf.ordner) not in text
    (zeile,) = (werkbuch_ordner(ablage) / "firma-a.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(zeile)["lauf"] == lauf.kennung

    (lauf.ordner / "bericht.md").unlink()                       # nach einem Absturz am Ende holt es ein Start nach
    assert los(lauf, teile) == FERTIG and bericht(lauf)[0] == text
    assert "\n- Aufrufe: Regie 6, Prüfer 6\n- Schreiben: " in text


def test_ganzer_lauf_mit_fachquellen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> None:
    """Liste, Konzept, Szenen mit Belegen nach Nummer, eine Nachbesserung: am Ende steht das Video."""
    lauf, rollen = fachlauf(tmp_path, monkeypatch), Rollen([{2: "Bitte klarer."}])
    assert los(lauf, teile, rollen) == FERTIG, lauf.stand()["halt"]
    assert [rolle for rolle, _ in rollen.sitzungen] == ["regie", "regie", "pruefer", "regie", "pruefer"]
    stand = lauf.stand()
    assert stand["aufrufe"] == {"regie": 6, "pruefer": 6, "aussagen": 3}
    beleg = {"aussage": "Der Betrieb plant 12 Schichten je Woche.", "quelle": QUELLE_2, "nr": 2}
    assert [szene["text"]["belege"] for szene in stand["szenen"]] == [
        [beleg] if szene["nr"] % 3 == 2 else [] for szene in stand["szenen"]]
    text, daten = bericht(lauf)
    assert "\n- Aufrufe: Regie 6, Prüfer 6, Aussagenliste 3\n" in text and "\n- Aussagenliste: " in text
    assert daten["aufrufe"] == stand["aufrufe"] and "Muster Prüfer" not in text


def test_bericht_nennt_die_aussagenliste(lauf: Lauf, teile: BauteileAttrappe) -> None:
    assert los(lauf, teile) == FERTIG
    lauf.aendern(lambda stand: stand["aufrufe"].update(aussagen=4))
    lauf.protokoll("schritt", schritt="aussagen", dauer_s=61.0)
    bericht_modul.schreiben(lauf)
    text, daten = bericht(lauf)
    assert "\n- Aufrufe: Regie 3, Prüfer 3, Aussagenliste 4\n" in text and "\n- Aussagenliste: 1:01 Minuten\n" in text
    assert daten["aufrufe"] == {"regie": 3, "pruefer": 3, "aussagen": 4}


@pytest.mark.usefixtures("im_prozess")
def test_satz_zum_wortlaut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                           teile: BauteileAttrappe) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG
    text, daten = bericht(lauf)
    assert "Der Wortlaut ist nicht deterministisch, Aufbau und Aussehen kommen aus dem Skill." in text
    assert f"Stufe {daten['skill']['stufe']}" in text


@pytest.mark.usefixtures("im_prozess")
@pytest.mark.parametrize(("skill", "satz"), [
    ("erklaer-a", "Wortlaut und Aufbau sind nicht deterministisch. Vom Skill kommt nur die Anleitung, Aufbau und "
                  "Aussehen nicht."),
    (None, "Wortlaut und Aufbau sind nicht deterministisch.")])
def test_satz_zum_wortlaut_im_bildfilm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                                       teile: BauteileAttrappe, skill: str | None, satz: str) -> None:
    """Der Bauplan eines Skills gilt hier nie: Der Aufbau ist mit Skill so offen wie ohne."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE, bildstil=BILDSTIL)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill=skill, machart="bild", bestand=str(bestand_ordner(tmp_path)))
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    text, daten = bericht(lauf)
    assert (daten["skill"] and daten["skill"]["name"]) == skill
    abschnitt = text.split("## Skill\n\n")[1].split("\n\n## ")[0]
    assert abschnitt.split("\n\n")[1:] == [satz]


def test_stimme_nennt_kosten_und_braucht_den_schalter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      teile: BauteileAttrappe,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", '{"standard": "geheimerwert123"}')
    lauf = lauf_anlegen(tmp_path, monkeypatch, stimme="setup")
    teile.bauteile().zaehler.buchen("sprechen", "abcdefgh", 1, "direkt", "ok")
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    angaben = echte_angaben(tmp_path)
    assert befehl(teile, "starten", lauf.kennung, *angaben, starten=hermes, abrufen=antwortet) == 1
    ausgabe = capsys.readouterr().out
    for wort in ("direkt über ElevenLabs", "40 Szenen", "heute schon 1", "WERKBANK_ELEVENLABS_TAG", "--mit-kosten",
                 "WERKBANK_BILD_WURZELN", "MARKETING_STIL_ABLAGE", "VIDEO_SKILL_ABLAGE"):
        assert wort in ausgabe, wort
    assert "geheimerwert123" not in ausgabe and "TON_ELEVENLABS_STIMMEN" not in ausgabe
    assert hermes.chats == [] and lauf.lesen_json("vorgaben.json") is None

    assert befehl(teile, "starten", lauf.kennung, *angaben, "--mit-kosten", starten=hermes, abrufen=antwortet) == 1
    assert len(hermes.chats) == 1


def neu(teile: BauteileAttrappe, *argumente: str) -> int:
    return befehl(teile, "neu", *argumente)


def test_mandant_ist_pflicht(lauf: Lauf, teile: BauteileAttrappe) -> None:
    assert neu(teile, *AUFTRAG) == 2
    assert [ordner for ordner in lauf.ordner.parent.iterdir() if ordner.is_dir()] == [lauf.ordner]


def test_neu_legt_nur_an(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                         capsys: pytest.CaptureFixture[str]) -> None:
    def neuer(*argumente: str) -> Lauf:
        vorher = set(lauf.ordner.parent.iterdir())
        assert neu(teile, "--mandant", "firma-a", *argumente) == 0
        (ordner,) = set(lauf.ordner.parent.iterdir()) - vorher
        return Lauf.laden(ordner)

    stumm = neuer(*AUFTRAG, "--auch-entwurf", "--halt-nach-konzept")
    ausgabe = capsys.readouterr().out
    assert stumm.kennung in ausgabe and "starten" in ausgabe and "ElevenLabs" not in ausgabe
    assert (stumm.daten.auch_entwurf, stumm.daten.halt_nach_konzept, stumm.daten.stimme) == (True, True, "stumm")

    laut = neuer(*AUFTRAG, "--stimme", "setup")
    ausgabe = capsys.readouterr().out
    assert laut.daten.stimme == "setup" and "8 bis 15 Szenen" in ausgabe and "40 Szenen" in ausgabe

    monkeypatch.chdir(tmp_path)
    (tmp_path / "plan.html").write_text("", encoding="utf-8")
    assert neuer("--konzept-pfad", "plan.html").daten.konzept_pfad == str(tmp_path / "plan.html")
    assert teile.aufrufe == [] and stumm.lesen_json("vorgaben.json") is None
    capsys.readouterr()
    assert neu(teile, "--mandant", "Firma A!", *AUFTRAG) == 1
    assert "Kennung" in capsys.readouterr().out


def test_neu_mit_mischung_und_obergrenze(lauf: Lauf, teile: BauteileAttrappe,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    def angelegt(*argumente: str) -> tuple[bool, int, str]:
        vorher = set(lauf.ordner.parent.iterdir())
        assert neu(teile, "--mandant", "firma-a", *AUFTRAG, *argumente) == 0
        (ordner,) = set(lauf.ordner.parent.iterdir()) - vorher
        daten, ausgabe = Lauf.laden(ordner).daten, capsys.readouterr().out
        return daten.mischung, daten.credits, ausgabe.replace(ordner.name, "X")

    *werte, ausgabe = angelegt()
    assert werte == [True, 0] and "Obergrenze 0 Credits" in ausgabe and ausgabe.endswith("Weiter mit: starten X\n")
    *werte, ausgabe = angelegt("--credits", "40")
    assert werte == [True, 40] and "Obergrenze 40 Credits" in ausgabe
    assert ausgabe.endswith("Weiter mit: starten X --mit-kosten\n")
    assert angelegt("--stimme", "setup")[2].endswith("Weiter mit: starten X --mit-kosten\n")
    *werte, ausgabe = angelegt("--nur-folien")
    assert werte == [False, 0] and "Credits" not in ausgabe

    vorher = set(lauf.ordner.parent.iterdir())
    for argumente in (["--credits", "40", "--nur-folien"], ["--credits", "101"], ["--credits", "-1"]):
        assert neu(teile, "--mandant", "firma-a", *AUFTRAG, *argumente) == 1
        assert "Credits" in capsys.readouterr().out
    assert set(lauf.ordner.parent.iterdir()) == vorher


def test_neu_mit_fachquellen(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                             capsys: pytest.CaptureFixture[str]) -> None:
    def angelegt(*argumente: str) -> tuple[tuple[str, ...], str]:
        vorher = set(lauf.ordner.parent.iterdir())
        assert neu(teile, "--mandant", "firma-a", *AUFTRAG, *argumente) == 0
        (ordner,) = set(lauf.ordner.parent.iterdir()) - vorher
        return Lauf.laden(ordner).daten.fachquellen, capsys.readouterr().out.replace(ordner.name, "X")

    ohne, ausgabe = angelegt()
    assert ohne == () and ausgabe.splitlines() == [
        "Angelegt: X", f"Ordner: {lauf.ordner.parent / 'X'}",
        f"Kosten: höchstens {deckel('regie', 15)} Aufrufe der Regie und {deckel('pruefer', 15)} des Prüfers.",
        "Bilder und Clips: Obergrenze 0 Credits für dieses Video. Es wird nichts Bezahltes bestellt.",
        "Es läuft noch nichts. Weiter mit: starten X"]
    mit, ausgabe_mit = angelegt("--fachquelle", QUELLE_2, "--fachquelle", QUELLE_1)
    assert mit == (QUELLE_2, QUELLE_1)
    zeilen = ausgabe.splitlines()
    assert ausgabe_mit.splitlines() == [*zeilen[:3], "Dazu höchstens 12 Aufrufe für die Aussagenliste.", *zeilen[3:]]
    assert angelegt()[0] == ()                          # die Vorgabe des Schalters sammelt nichts an

    plan = tmp_path / "plan.html"
    plan.write_text("", encoding="utf-8")
    vorher = set(lauf.ordner.parent.iterdir())
    for argumente, wort in ((["--mandant", "firma-a", "--konzept-pfad", str(plan)], "fertigen Konzept"),
                            (["--mandant", "allgemein", *AUFTRAG], "allgemein"),
                            (["--mandant", "firma-a", *AUFTRAG, "--fachquelle", QUELLE_1], "doppelt")):
        assert neu(teile, *argumente, "--fachquelle", QUELLE_1) == 1
        assert wort in capsys.readouterr().out
    assert set(lauf.ordner.parent.iterdir()) == vorher


def test_neu_legt_einen_bildfilm_an(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "bestand").mkdir()
    monkeypatch.chdir(tmp_path)
    bild = ["--mandant", "firma-a", *AUFTRAG[:-1], "2", "--machart", "bild"]

    def angelegt(*argumente: str) -> tuple[Lauf, list[str]]:
        vorher = set(lauf.ordner.parent.iterdir())
        assert neu(teile, *bild, "--bestand", "bestand", *argumente) == 0
        (ordner,) = set(lauf.ordner.parent.iterdir()) - vorher
        return Lauf.laden(ordner), capsys.readouterr().out.replace(ordner.name, "X").splitlines()

    kosten = f"Kosten: höchstens {deckel('regie', 12)} Aufrufe der Regie und {deckel('pruefer', 12)} des Prüfers."
    film, zeilen = angelegt()
    assert (film.daten.machart, film.daten.mischung, film.daten.credits, film.daten.minuten) == ("bild", False, 0, 2)
    assert film.daten.bestand == str(tmp_path / "bestand") and film.daten.steuerung == ()
    assert zeilen == ["Angelegt: X", f"Ordner: {lauf.ordner.parent / 'X'}", kosten,
                      "Es läuft noch nichts. Weiter mit: starten X"]
    assert angelegt("--nur-folien")[0].daten == film.daten

    film, zeilen = angelegt("--steuerung", "anrede=du", "--steuerung", "ton=locker", "--stimme", "setup")
    assert film.daten.steuerung == (("anrede", "du"), ("ton", "locker"))
    assert any(zeile.startswith("Mit Stimme: 6 bis 12 Szenen werden gesprochen, nachgebesserte nur mit neuem Text noch "
                                "einmal. Über ElevenLabs") for zeile in zeilen)
    assert angelegt()[0].daten.steuerung == ()          # die Vorgabe des Schalters sammelt nichts an

    vorher = set(lauf.ordner.parent.iterdir())
    (tmp_path / "datei").write_text("", encoding="utf-8")
    da = ["--bestand", "bestand"]
    for argumente, satz in (([*da, "--credits", "101"], "Die Obergrenze der Credits"),
                            ([*da, "--vorlage", "datei"], "Eine Vorlage gibt es nur mit --credits über 0"),
                            (["--credits", "5", "--vorlage", "fehlt"], "Die Datei der Vorlage gibt es nicht."),
                            (["--credits", "5", "--vorlage", "bestand"], "Die Datei der Vorlage gibt es nicht."),
                            (["--credits", "5", "--vorlage", ""], "Die Datei der Vorlage gibt es nicht."),
                            ([*da, "--foliensatz", "hell"], "einen Foliensatz gibt es nur im Folienfilm."),
                            (["--bestand", "fehlt"], "Den Ordner des Bestands gibt es nicht."),
                            (["--bestand", "datei"], "Den Ordner des Bestands gibt es nicht."),
                            (["--bestand", ""], "Den Ordner des Bestands gibt es nicht."),
                            ([], "Ein Bildfilm braucht --bestand oder --credits über 0."),
                            ([*da, "--steuerung", "ton"], "--steuerung braucht die Form feld=wert."),
                            ([*da, "--steuerung", "ton=laut"], "Das Steuerungsfeld ton ")):
        assert neu(teile, *bild, *argumente) == 1, argumente
        ausgabe = capsys.readouterr().out
        assert satz in ausgabe and str(tmp_path) not in ausgabe
    assert neu(teile, "--mandant", "firma-a", *AUFTRAG, *da) == 1
    assert "nur im Bildfilm" in capsys.readouterr().out
    assert neu(teile, "--mandant", "firma-a", *AUFTRAG, "--credits", "5", "--vorlage", "datei") == 1
    assert "Eine Vorlage gibt es nur im Bildfilm." in capsys.readouterr().out
    assert neu(teile, "--mandant", "firma-a", *AUFTRAG, "--machart", "film") == 2
    assert set(lauf.ordner.parent.iterdir()) == vorher


def test_neu_legt_einen_bildfilm_mit_credits_an(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "vorlage.jpg").write_bytes(b"")
    monkeypatch.chdir(tmp_path)
    vorher = set(lauf.ordner.parent.iterdir())
    assert neu(teile, "--mandant", "firma-a", *AUFTRAG, "--machart", "bild", "--credits", "20", "--vorlage",
               "vorlage.jpg") == 0
    (ordner,) = set(lauf.ordner.parent.iterdir()) - vorher
    daten = Lauf.laden(ordner).daten
    assert (daten.bestand, daten.credits, daten.mischung) == (None, 20, False)
    assert daten.vorlage == str(tmp_path / "vorlage.jpg")
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Bilder und Clips: Obergrenze 20 Credits für dieses Video. Der Lauf geht dann nur mit --mit-kosten.",
        f"Es läuft noch nichts. Weiter mit: starten {ordner.name} --mit-kosten"]


def test_neu_lehnt_unpassendes_konzept_sofort_ab(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    plan = tmp_path / "plan.html"
    vorher = set(lauf.ordner.parent.iterdir())
    for argumente, wort in ((["--konzept-pfad", str(plan)], "Konzeptdatei"),
                            (["--konzept-pfad", str(tmp_path)], "Konzeptdatei"),
                            (["--konzept-pfad", str(plan), "--halt-nach-konzept"], "--halt-nach-konzept")):
        if len(argumente) == 3:
            plan.write_text("", encoding="utf-8")
        assert neu(teile, "--mandant", "firma-a", *argumente) == 1
        ausgabe = capsys.readouterr().out
        assert wort in ausgabe and str(tmp_path) not in ausgabe
    assert set(lauf.ordner.parent.iterdir()) == vorher


def test_stand_ohne_texte_des_modells(lauf: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    teile.render_fehler = RenderFehler("HyperFrames kam nicht zurecht.")
    assert los(lauf, teile) == HALT
    assert befehl(teile, "stand", lauf.kennung) == 0
    ausgabe = capsys.readouterr().out
    assert lauf.stand()["halt"]["satz"] in ausgabe and "Eine Übergabe, die hält" in ausgabe
    assert "Szene 1: Text ja, gebaut nein" in ausgabe and ausgabe.endswith("\nAufrufe: Regie 3, Prüfer 0\n")
    assert "Und so so" not in ausgabe and "feste Punkte" not in ausgabe
    assert befehl(teile, "stand", "20260101-0000-abcd") == 1
    assert capsys.readouterr().out.strip() == "Diesen Lauf gibt es nicht."


def test_stand_nennt_die_aussagenliste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    lauf = fachlauf(tmp_path, monkeypatch, halt_nach_konzept=True)
    assert los(lauf, teile, Rollen(aufrufe=4)) == HALT_KONZEPT
    assert befehl(teile, "stand", lauf.kennung) == 0
    assert capsys.readouterr().out.endswith("\nAufrufe: Regie 4, Prüfer 0, Aussagenliste 4\n")


def test_urteil_kommt_ins_werkbuch(lauf: Lauf, teile: BauteileAttrappe, ablage: Path,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    assert los(lauf, teile) == FERTIG
    assert befehl(teile, "urteil", lauf.kennung, "Der Einstieg war stark.") == 0
    assert "Der Einstieg war stark." in (werkbuch_ordner(ablage) / "firma-a.jsonl").read_text(encoding="utf-8")
    capsys.readouterr()
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert befehl(teile, "urteil", lauf.kennung, "Muster.") == 1
    assert "Trockenlauf" in capsys.readouterr().out


def test_titel_in_stand_ohne_steuerzeichen(lauf: Lauf, teile: BauteileAttrappe,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    lauf.aendern(lambda stand: stand.update(gliederung={"titel": "Ein\x1b[2J\nTitel", "stufen": []}))
    assert befehl(teile, "stand", lauf.kennung) == 0
    assert "Titel: Ein [2J Titel\n" in capsys.readouterr().out


def test_genannter_skill_braucht_eine_ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(tmp_path / "gibt-es-nicht"))
    for angaben in (["--trocken"], echte_angaben(tmp_path)):
        assert befehl(teile, "starten", lauf.kennung, *angaben, starten=hermes, abrufen=antwortet) == 1
        assert "VIDEO_SKILL_ABLAGE" in capsys.readouterr().out.splitlines()[-1]
    assert lauf.lesen_json("vorgaben.json") is None and hermes.tests == []


def test_bildweg_mcp_geht_nur_trocken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, bildweg="mcp")
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    for name in ("starten", "fortsetzen"):
        assert befehl(teile, name, lauf.kennung, *echte_angaben(tmp_path), starten=hermes, abrufen=antwortet) == 1
        assert "--bildweg" in capsys.readouterr().out
    assert hermes.tests == [] and lauf.lesen_json("vorgaben.json") is None
    lauf.halten("bau", "Pause.")                                # trocken kommt er bis zu seinem Halt
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 1
    assert "Pause." in capsys.readouterr().out


@pytest.mark.parametrize(("stimme", "weg", "genannt"), [
    ("stumm", "", {"WERKBANK_ROWBOAT_QUELLEN"}),
    ("setup", "", {"WERKBANK_ROWBOAT_QUELLEN", "MARKETING_VIDEO_MUSIK_ORDNER", "TON_STIMMEN_ORDNER"}),
    ("setup", "elevenlabs", {"WERKBANK_ROWBOAT_QUELLEN", "MARKETING_VIDEO_MUSIK_ORDNER"})])
def test_fehlende_variablen_werden_genannt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stimme: str, weg: str,
                                           genannt: set[str]) -> None:
    monkeypatch.delenv("MARKETING_VIDEO_MUSIK_ORDNER", raising=False)
    monkeypatch.setenv("WERKBANK_STIMME", weg)
    monkeypatch.setenv("MARKETING_STIL_ABLAGE", str(tmp_path / "geheimer-ordner"))
    saetze: list[str] = []
    ablauf._umgebung_nennen(lauf_anlegen(tmp_path, monkeypatch, stimme=stimme), saetze.append)
    (satz,) = saetze
    namen = set(satz.split(": ")[1].split(", "))
    assert namen & {"WERKBANK_ROWBOAT_QUELLEN", "MARKETING_VIDEO_MUSIK_ORDNER", "TON_STIMMEN_ORDNER"} == genannt
    assert "MARKETING_STIL_ABLAGE" not in namen and "geheim" not in satz


@pytest.mark.parametrize(("felder", "genannt"), [
    ({"mischung": True}, True), ({"mischung": False}, False), ({"machart": "bild", "credits": 20}, True),
    ({"machart": "bild", "bestand": "C:/bestand"}, False)])
def test_messmodell_wird_nur_genannt_wenn_bilder_beschafft_werden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                  felder: dict[str, Any], genannt: bool) -> None:
    saetze: list[str] = []
    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)
    lauf = lauf_anlegen(tmp_path, monkeypatch, **felder)
    ablauf._umgebung_nennen(lauf, saetze.append)
    assert ("FASTEMBED_CACHE_PATH" in " ".join(saetze)) is genannt
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path))
    saetze.clear()
    ablauf._umgebung_nennen(lauf, saetze.append)
    assert "FASTEMBED_CACHE_PATH" not in " ".join(saetze)


def test_ohne_skill_wird_vor_der_ersten_sitzung_gesagt(lauf: Lauf, teile: BauteileAttrappe) -> None:
    gemeldet: list[str] = []

    def nichts(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        assert any("ohne Video-Skill" in satz for satz in gemeldet)
        return Sitzung(0, "", "Ende.")

    assert los(lauf, teile, nichts, melden=gemeldet.append) == HALT


def test_pfade_werden_beim_start_absolut(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Hermes und der Werkzeug-Server laufen in einem anderen Ordner als dieses Programm."""
    angaben = echte_angaben(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ablage").mkdir()
    monkeypatch.setenv("VIDEO_REGIE_ARBEIT", "arbeit")
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", "ablage")
    monkeypatch.setenv("MARKETING_STIL_ABLAGE", "stil")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"a=bilder; b={tmp_path / 'fest'}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", "c=code")
    angaben[angaben.index("--hermes") + 1] = os.path.join(".", "hermes.exe")
    angaben[angaben.index("--python-hermes") + 1] = os.path.join("venv", "py.exe")
    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    assert befehl(teile, "starten", lauf.kennung, *angaben, "--paket-ordner", "pakete", starten=hermes,
                  abrufen=antwortet) == 1
    [(argumente, config)] = hermes.chats
    server_eintrag = config["mcp_servers"]["regie"]
    assert os.path.normcase(argumente[0]) == os.path.normcase(tmp_path / "hermes.exe")
    assert server_eintrag["command"] == str(tmp_path / "venv" / "py.exe")
    assert hermes.umgebungen[-1]["PYTHONPATH"].split(os.pathsep)[0] == str(tmp_path / "pakete")
    assert {name: server_eintrag["env"][name] for name in (
        "VIDEO_REGIE_ARBEIT", "VIDEO_SKILL_ABLAGE", "MARKETING_STIL_ABLAGE", "WERKBANK_BILD_WURZELN",
        "WERKBANK_CODE_WURZELN")} == {
        "VIDEO_REGIE_ARBEIT": str(tmp_path / "arbeit"), "VIDEO_SKILL_ABLAGE": str(tmp_path / "ablage"),
        "MARKETING_STIL_ABLAGE": str(tmp_path / "stil"),
        "WERKBANK_BILD_WURZELN": f"a={tmp_path / 'bilder'};b={tmp_path / 'fest'}",
        "WERKBANK_CODE_WURZELN": f"c={tmp_path / 'code'}"}


def test_vorbereiten_scheitert_mit_satz(teile: BauteileAttrappe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        ablage: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fremd = lauf_anlegen(tmp_path, monkeypatch, skill="gibt-es-nicht")
    assert befehl(teile, "starten", fremd.kennung, "--trocken") == 1
    letzte = capsys.readouterr().out.strip().splitlines()[-1]
    assert letzte.endswith(".") and str(tmp_path) not in letzte and fremd.stand()["konzept"] is None


def test_unerwarteter_fehler_nennt_nur_seinen_typ(lauf: Lauf, teile: BauteileAttrappe,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    def kaputt(_: str) -> dict | None:
        raise RuntimeError("C:/geheim/pfad")

    eigene = bausteine()
    eigene.setup_holen = kaputt
    assert main(["starten", lauf.kennung, "--trocken"], bausteine=eigene, bauteile=teile.bauteile()) == 1
    ausgabe = capsys.readouterr().out
    assert "RuntimeError" in ausgabe and "geheim" not in ausgabe

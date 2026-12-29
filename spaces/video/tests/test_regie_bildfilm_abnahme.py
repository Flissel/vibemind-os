"""Abnahme des Bildfilms ohne Modell: vom Befehl ``neu`` ueber den Trockenlauf bis zu Quellenblatt und Bericht.

Gebaut wird mit ``BauteileAttrappe``, nur der letzte Test rendert mit dem echten ffmpeg. Kein Netz, keine Bestellung.
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import wave
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_stimme import Gesprochen
from spaces.video.regie.werkzeuge import bauen, bauteile, medien, trocken
from spaces.video.regie.werkzeuge.bericht import BERICHT_DATEN, BERICHT_TEXT
from spaces.video.regie.werkzeuge.lauf import FERTIG, Lauf
from spaces.video.regie.werkzeuge.quellenblatt import QUELLENBLATT
from spaces.video.tests.regie_werkzeug_hilfe import (QUELLE_1, BauteileAttrappe, _nichts_vom_rechner, ablage, angelegt,
                                                     befehl, bestand_ordner, blatt, eingetragen, im_prozess, los,
                                                     teile, ton_dauer)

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

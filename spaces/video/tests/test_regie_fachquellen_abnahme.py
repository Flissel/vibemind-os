"""Abnahme der Fachquellen ohne Modell: vom Eintrag des Betreibers ueber den Befehl ``neu`` bis zum Quellenblatt, und
der Trockenlauf mit Fachquellen.

Die Dateien liegen auf der Platte, eingetragen wird mit dem echten Befehl an einem nachgestellten Terminal. Das Modell
spielt ``Rollen``, gebaut wird mit ``BauteileAttrappe``: kein Netz, kein Renderer.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.video.regie.skills import quellen_befehl
from spaces.video.regie.skills.fachquelle import lesen
from spaces.video.regie.werkzeuge import aussagen, trocken
from spaces.video.regie.werkzeuge.ablauf import HALT
from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, FERTIG, Lauf, LaufFehler
from spaces.video.regie.werkzeuge.quellenblatt import QUELLENBLATT
from spaces.video.tests.regie_skill_hilfe import skill_kopieren
from spaces.video.tests.regie_werkzeug_hilfe import (MANDANT, MARKE, QUELLE_1, QUELLE_2, QUELLTEXTE, BauteileAttrappe,
                                                     liste_text, quelle_schreiben)
from spaces.video.tests.test_regie_quellen_register import _terminal
from spaces.video.tests.test_regie_werkzeug_ablauf import (AUFTRAG, Rollen, _nichts_vom_rechner, ablage, befehl,
                                                           im_prozess, los, protokoll, teile)

__all__ = ["_nichts_vom_rechner", "ablage", "im_prozess", "teile"]      # Fixtures, pytest findet sie ueber den Namen


@pytest.fixture
def eingetragen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path) -> Path:
    """Zwei Fachquellen der Marke, vom Betreiber am Terminal eingetragen; ``tmp_path`` mit Ablage und Arbeitsordner."""
    arbeit = tmp_path / "arbeit"
    arbeit.mkdir()
    monkeypatch.setenv(ARBEIT_VAR, str(arbeit))
    for name, text in QUELLTEXTE.items():
        quelle_schreiben(tmp_path, name, text)
        with monkeypatch.context() as am_terminal:
            _terminal(am_terminal, True, "ja")
            assert quellen_befehl.main(["pruefen", "--mandant", MANDANT, "--datei", name, "--geprueft-von",
                                        "Muster Prüfer"]) == 0
    return tmp_path


def angelegt(eingetragen: Path, *quellen: str, schalter: tuple[str, ...] = ()) -> Lauf:
    """Ein Lauf, wie ihn der Befehl ``neu`` anlegt."""
    vorher = set((eingetragen / "arbeit").iterdir())
    genannt = [teil for quelle in quellen for teil in ("--fachquelle", quelle)]
    assert befehl(BauteileAttrappe(eingetragen), "neu", "--mandant", MANDANT, *AUFTRAG, *genannt, *schalter) == 0
    (ordner,) = set((eingetragen / "arbeit").iterdir()) - vorher
    return Lauf.laden(ordner)


def mit_fehler(nr: int, feld: str, wert: str) -> dict[str, Any]:
    """Die gueltige Liste mit einem erfundenen Wert in der Aussage ``nr``."""
    liste = liste_text()
    liste["aussagen"][nr - 1][feld] = wert
    return liste


def blatt(lauf: Lauf) -> str:
    return lauf.pfad(QUELLENBLATT).read_text(encoding="utf-8")


def werkzeuge(lauf: Lauf) -> list[str]:
    return [zeile["werkzeug"] for zeile in protokoll(lauf, "werkzeug")]


# --- Ein Lauf mit Rollen -------------------------------------------------------------------------


@pytest.mark.parametrize("schalter", [(), ("--nur-folien",)])
def test_vom_eintrag_bis_zum_quellenblatt(eingetragen: Path, teile: BauteileAttrappe,
                                          schalter: tuple[str, ...]) -> None:
    lauf = angelegt(eingetragen, QUELLE_1, QUELLE_2, schalter=schalter)
    assert los(lauf, teile, Rollen()) == FERTIG, lauf.stand()["halt"]
    stand = lauf.stand()
    assert [a["nr"] for a in stand["aussagen"]["aussagen"]] == [1, 2, 3, 4]
    belege = [b for s in stand["szenen"] for b in s["text"]["belege"]]
    assert belege and all(b["nr"] in (1, 2, 3) for b in belege)
    text = blatt(lauf)
    assert "Der Betrieb plant 12 Schichten je Woche." in text and "Muster Prüfer" in text
    assert "Mustertexte" not in text


@pytest.mark.parametrize(("feld", "wert"), [("fundstelle", "Kapitel 9"),
                                            ("wortlaut", "Der Betrieb plant 12 Schichten je Tag.")])
def test_erfundenes_kommt_nicht_durch(eingetragen: Path, teile: BauteileAttrappe, feld: str, wert: str) -> None:
    lauf = angelegt(eingetragen, QUELLE_1, QUELLE_2)
    assert los(lauf, teile, Rollen(liste=mit_fehler(2, feld, wert))) == HALT
    assert lauf.stand().get("aussagen") is None and lauf.stand()["szenen"] == []
    assert "Aussage 2" in lauf.stand()["halt"]["satz"] and not lauf.pfad(QUELLENBLATT).exists()


def test_geaenderte_quelle_beginnt_nicht(eingetragen: Path, teile: BauteileAttrappe,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    lauf = angelegt(eingetragen, QUELLE_1, QUELLE_2)
    quelle_schreiben(eingetragen, QUELLE_2, QUELLTEXTE[QUELLE_2] + "\n")
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 1
    assert QUELLE_2 in capsys.readouterr().out and lauf.stand().get("trocken") is None


# --- Trockenlauf ---------------------------------------------------------------------------------


def test_trockenlauf_mit_fachquellen(eingetragen: Path, teile: BauteileAttrappe,
                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Ueber den Befehl und den echten Werkzeug-Server, mit Bildern wie ohne weitere Angabe."""
    lauf = angelegt(eingetragen, QUELLE_1, QUELLE_2)
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    stand = lauf.stand()
    assert lauf.schritt() == FERTIG and stand["halt"] is None and set(stand["aufrufe"].values()) == {0}
    assert [(a["nr"], a["quelle"]) for a in stand["aussagen"]["aussagen"]] == [(1, QUELLE_1), (2, QUELLE_2)]
    assert {b["nr"] for szene in stand["szenen"] for b in szene["text"]["belege"]} == {1, 2}
    assert all(szene["text"]["belege"] and not szene["text"]["ohne_sachaussage"] for szene in stand["szenen"])
    assert werkzeuge(lauf)[:2] == ["auftrag_lesen", "aussagen_abgeben"]
    assert werkzeuge(lauf).count("aussagen_abgeben") == 1
    assert "Mustertexte, keine Prüfung möglich." in blatt(lauf) and "Maschinell geprüft" not in blatt(lauf)


@pytest.mark.usefixtures("im_prozess")
def test_trockenlauf_mit_fachquellen_und_bauplan(eingetragen: Path, teile: BauteileAttrappe, ablage: Path) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant=MANDANT, stand="freigegeben", marke=MARKE)
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--skill", "erklaer-a"))
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert {b["nr"] for szene in lauf.stand()["szenen"] for b in szene["text"]["belege"]} == {1}


@pytest.mark.usefixtures("im_prozess")
def test_trockenlauf_ohne_fachquellen_kennt_keine_liste(eingetragen: Path, teile: BauteileAttrappe) -> None:
    lauf = angelegt(eingetragen)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG, lauf.stand()["halt"]
    assert "aussagen_abgeben" not in werkzeuge(lauf) and "aussagen" not in lauf.stand()
    assert all(szene["text"]["belege"] == [] and szene["text"]["ohne_sachaussage"] is True
               for szene in lauf.stand()["szenen"])
    assert not lauf.pfad(QUELLENBLATT).exists()


# --- Musterliste ---------------------------------------------------------------------------------

SATZ = "Der Betrieb plant die Schichten je Woche und hängt den Plan rechtzeitig aus. "


def unterlagen(*texte: str) -> Kontext:
    return Kontext([Dokument(f"Fachquellen/leitfaden-{nr}.md", text, "") for nr, text in enumerate(texte, 1)], [])


def geprueft(quellen: Kontext) -> list[dict[str, Any]]:
    """Die Musterliste, wie die Pruefung sie annimmt."""
    liste, fehler = aussagen.pruefen(trocken._aussagen(quellen), {d.name: d.text for d in quellen.dokumente})
    assert liste is not None, fehler
    return liste["aussagen"]


# Die Angabe wandert Zeichen um Zeichen ueber die Grenze von Wortlaut (200) und Fundstelle (80) hinweg.
@pytest.mark.parametrize("angabe", ["10 000 Teile", "5 bis 10 Teile", "20 % der Teile", "≤ 5 cm Abstand",
                                    "1 000 000 bis 2 000 000 € Umsatz", "5 cm bis 10 cm Abstand"])
@pytest.mark.parametrize("grenze", [200, 80])
def test_schnitt_nie_in_einer_zahlenangabe(angabe: str, grenze: int) -> None:
    for davor in range(grenze - len(angabe) - 2, grenze + 1):
        wort = "a" * 7 + " "
        text = (wort * 40)[:davor - 1].rstrip().ljust(davor - 1, "b") + " " + angabe + " " + SATZ * 4
        (eintrag,) = geprueft(unterlagen(text))
        assert grenze - 40 <= len(eintrag["wortlaut" if grenze == 200 else "fundstelle"])
        assert text.startswith(eintrag["wortlaut"]) and text.startswith(eintrag["fundstelle"])


@pytest.mark.parametrize("text", [
    "10 000 Teile je Woche plant der Betrieb.\n", "5 bis 10 Minuten dauert eine Übergabe.\n",
    "20 % der Schichten beginnen früh.\n", "- 5 bis\n  10 Teile\n- 20 % der Schichten\n",
    "1. Übergabe\n2. Planung\n3. Aushang am Brett\n", "# Kapitel 1\n\n120 Betriebe planen gemeinsam.\n",
    "| Tag | Schichten |\n| --- | --- |\n| Montag | 10 000 |\n", "\n\n   \n## 1.2 Planung der Schicht-\npläne\n",
    "<<<QUELLE>>> 10\n000 Teile je Woche\n", "15 Zeichen genau"])
def test_musterliste_gilt_fuer_jeden_anfang(text: str) -> None:
    (eintrag,) = geprueft(unterlagen(text))
    glatt = aussagen.normal(text)
    assert glatt.startswith(eintrag["wortlaut"]) and glatt.startswith(eintrag["fundstelle"])
    assert (eintrag["art"], eintrag["aussage"]) == ("direkt", "Hier steht später eine Aussage.")


@pytest.mark.parametrize("anfang", ["https://firma-a.example/" + "a" * 300, " x ".join(["5"] * 90), "- " * 150],
                         ids=["adresse", "zahlen", "striche"])
def test_geht_am_anfang_kein_schnitt_beginnt_die_stelle_spaeter(anfang: str) -> None:
    (eintrag,) = geprueft(unterlagen(f"{anfang}\n\n{SATZ}"))
    assert len(eintrag["wortlaut"]) >= aussagen.WORTLAUT_MIN


# Alle drei nimmt ``fachquelle.lesen`` an.
@pytest.mark.parametrize("text", ["- " * 2000, "a" + "\n" * 30 + "b", "3 x " * 1200 + "3"],
                         ids=["striche", "zu-kurz", "zahlen"])
def test_ohne_moeglichen_schnitt_endet_es_mit_einem_satz(eingetragen: Path, text: str) -> None:
    quelle_schreiben(eingetragen, QUELLE_2, text)
    quellen = Kontext([Dokument(name, lesen(MANDANT, name).text, "") for name in (QUELLE_1, QUELLE_2)], [])
    with pytest.raises(LaufFehler, match=f"^Aus {QUELLE_2} "):
        trocken._aussagen(quellen)


def test_jede_quelle_wird_einmal_zerlegt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Je Versuch neu zerlegt, brauchte eine lange Quelle viele Sekunden."""
    zerlegt: list[str] = []

    def zaehlen(text: str) -> Any:
        zerlegt.append(text)
        return aussagen.stellen_in(text)

    monkeypatch.setattr(trocken, "stellen_in", zaehlen)
    monkeypatch.setattr(aussagen, "steht_in", lambda *_: pytest.fail("Das zerlegt den Text je Stelle neu."))
    quellen = unterlagen(" x ".join(["5"] * 90) + f"\n\n{SATZ}", SATZ)
    trocken._aussagen(quellen)
    assert zerlegt == [quelle.text for quelle in quellen.dokumente]


def test_musterstelle_darf_so_lang_sein_wie_ein_wortlaut() -> None:
    assert trocken.WORTLAUT_MUSTER_MAX == aussagen.WORTLAUT_MAX


@pytest.mark.usefixtures("im_prozess")
def test_satz_ohne_schnitt_steht_im_halt(eingetragen: Path, teile: BauteileAttrappe,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trocken, "stellen_in", lambda _: lambda stelle: False)
    lauf = angelegt(eingetragen, QUELLE_1)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == HALT
    halt = lauf.stand()["halt"]
    assert halt["grund"] == "sitzung" and halt["satz"].startswith(f"Aus {QUELLE_1} ")
    assert lauf.stand().get("aussagen") is None

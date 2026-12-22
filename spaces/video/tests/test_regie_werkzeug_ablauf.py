"""Ablaufprogramm der Video-Regie: Trockenlauf durch den echten Werkzeug-Server, Halt, Deckel, Zaehlung und Bericht.

Kein Hermes, kein Modell, kein HyperFrames: Gebaut wird mit ``BauteileAttrappe``, die Rollen spielt der Trockenlauf im
echten Kindprozess, eine Attrappe im selben Prozess oder ein falscher Hermes, der nur Text schreibt.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.ablage import werkbuch_ordner
from spaces.video.regie.werkzeuge import ablauf, server, sitzung, trocken
from spaces.video.regie.werkzeuge.ablauf import HALT, Sitzung, deckel, fahren, main
from spaces.video.regie.werkzeuge.befund import befund_abgeben
from spaces.video.regie.werkzeuge.lauf import FERTIG, HALT_KONZEPT, Lauf, LaufFehler, sperre
from spaces.video.regie.werkzeuge.texte import SZENEN_JE_ABGABE, konzept_abgeben, konzept_html, szenen_abgeben
from spaces.video.regie.werkzeuge.vorgaben import Bausteine, vorgaben
from spaces.video.tests.regie_skill_hilfe import bild_bestanden, skill_kopieren
from spaces.video.tests.regie_werkzeug_hilfe import (MARKE, BauteileAttrappe, befund_text, konzept_text, lauf_anlegen,
                                                     szene_text, umgebung_leeren)

ZUGANG_REGIE, ZUGANG_PRUEFER = "http://127.0.0.1:8156/v1", "http://127.0.0.1:8157/v1"
AUFTRAG = ["--thema", "Wie eine Übergabe gelingt", "--zielgruppe", "Teams im Schichtbetrieb", "--minuten", "3"]


@pytest.fixture(autouse=True)
def _nichts_vom_rechner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    monkeypatch.delenv("WERKBANK_ELEVENLABS_TAG", raising=False)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return lauf_anlegen(tmp_path, monkeypatch)


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler")


@pytest.fixture
def ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ort = tmp_path / "ablage"
    ort.mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(ort))
    return ort


@pytest.fixture
def im_prozess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Trockenlauf spricht mit demselben Server-Code, aber ohne Kindprozess: Der braucht je Start Sekunden."""
    class ImProzess(trocken._Server):
        def __init__(self, lauf: Lauf, rolle: str) -> None:
            self.dienst, self.aufrufe = server.Dienst(lauf, rolle, server._standbilder), 0

        def __exit__(self, *_: object) -> None:
            pass

        def _fragen(self, anfrage: dict[str, Any]) -> dict[str, Any]:
            return json.loads(json.dumps(server.handle_message(anfrage, self.dienst)))

    monkeypatch.setattr(trocken, "_Server", ImProzess)


def bausteine(probe: Callable[..., str | None] | None = None) -> Bausteine:
    def keine_probe(*_: Any) -> str | None:
        raise AssertionError("In diesem Test gehört keine Bildprüfung zum Lauf.")

    kontext = Kontext([Dokument("Marke.md", "Wir liefern 12 Schichten.", "marke")], [])
    return Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(MARKE), kontext=lambda *_, **__: kontext,
                     probe=probe or keine_probe)


class Rollen:
    """Spielt beide Rollen im selben Prozess mit den echten Abgaben. ``zurueck`` nennt je Befund die Szenen zum
    Nachbessern, danach ist alles gut."""

    def __init__(self, zurueck: list[dict[int, str]] | None = None, aufrufe: int = 3) -> None:
        self.zurueck, self.aufrufe = list(zurueck or []), aufrufe
        self.sitzungen: list[tuple[str, int]] = []

    def __call__(self, lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        self.sitzungen.append((rolle, max_turns))
        if rolle == "pruefer":
            befund_abgeben(lauf, befund_text(lauf, self.zurueck.pop(0) if self.zurueck else None))
            return Sitzung(self.aufrufe, "", None)
        if lauf.schritt() == "konzept":
            konzept_abgeben(lauf, konzept_text())
        while lauf.schritt() == "szenen":
            offen = [szene["nr"] for szene in lauf.stand()["szenen"] if szene["text"] is None]
            assert szenen_abgeben(lauf, [szene_text(nr) for nr in offen[:SZENEN_JE_ABGABE]])["abgelehnt"] == {}
        return Sitzung(self.aufrufe, "", None)


def los(lauf: Lauf, teile: BauteileAttrappe, rolle: Any = None, **angaben: Any) -> str:
    return fahren(lauf, rolle or Rollen(), bausteine(), teile.bauteile(), **angaben)


def befehl(teile: BauteileAttrappe, *argumente: str, **mehr: Any) -> int:
    return main(list(argumente), bausteine=bausteine(), bauteile=teile.bauteile(), **mehr)


def protokoll(lauf: Lauf, art: str) -> list[dict[str, Any]]:
    zeilen = map(json.loads, (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8").splitlines())
    return [zeile for zeile in zeilen if zeile["art"] == art]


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
    assert voll.stand()["halt"] == {"grund": "deckel", "satz": "Der Deckel dieses Laufs ist erreicht."}
    ablauf._weiter(voll)                                        # fortsetzen setzt den Deckel nicht zurueck
    assert los(voll, teile, rollen) == HALT and rollen.sitzungen == []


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
    with pytest.raises(LaufFehler, match="Arbeitsspeicher"):
        fahren(lauf, Rollen(), bausteine(probe), t)
    assert lauf.stand()["halt"]["grund"] == "speicher" and geprueft == [] and teile.von("schlafen")

    ablauf._weiter(lauf)
    teile.speicher = 8 * 1024 ** 3
    with sperre(bausperre), pytest.raises(LaufFehler, match="anderer Lauf"):
        fahren(lauf, Rollen(), bausteine(probe), teile.bauteile())
    assert lauf.stand()["halt"]["grund"] == "werkbank" and geprueft == []

    ablauf._weiter(lauf)
    assert fahren(lauf, trocken.sitzung, bausteine(probe), t, trockenlauf=True) == FERTIG
    assert geprueft == ["erklaer-a"]


# --- Echte Sitzungen mit falschem Hermes -----------------------------------------------------------------------------


class FalscherHermes:
    """Steht fuer ``subprocess.Popen``: ``hermes mcp test regie`` ist gruen, ``hermes chat`` schreibt, was ``antwort``
    fuer die Rolle liefert. Der Budgetstand liegt daneben in ``stand.json``."""

    def __init__(self, tmp_path: Path, antwort: Callable[[str], str], mcp: str | None = None) -> None:
        self.stand, self.antwort, self.mcp = tmp_path / "stand.json", antwort, mcp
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
        return 0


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
        "def tagesstand():\n"
        "    stand = json.loads((Path(__file__).parent / 'stand.json').read_text(encoding='utf-8'))\n"
        "    return {'agenten': [{'agent': name, 'heute': heute} for name, heute in stand.items()]}\n",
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


def test_hindernis_startet_keine_sitzung(lauf: Lauf, teile: BauteileAttrappe, tmp_path: Path) -> None:
    def weg(url: str, zeitlimit_s: float) -> int:
        raise ConnectionRefusedError

    hermes = FalscherHermes(tmp_path, lambda rolle: "")
    angaben = echte_angaben(tmp_path)
    assert befehl(teile, "starten", lauf.kennung, *angaben, starten=hermes, abrufen=weg) == 1
    satz = lauf.stand()["halt"]["satz"]
    assert "Zugang" in satz and "127.0.0.1" not in satz and hermes.tests == hermes.chats == []

    hermes.mcp = "MCP server 'regie' requires the 'mcp' Python SDK, but it is not installed."
    assert befehl(teile, "fortsetzen", lauf.kennung, *angaben, starten=hermes, abrufen=antwortet) == 1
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


def test_starten_ohne_oder_mit_falschem_zugang_ist_ein_bedienfehler(lauf: Lauf, teile: BauteileAttrappe,
                                                                    tmp_path: Path) -> None:
    assert befehl(teile, "starten", lauf.kennung) == 2
    angaben = echte_angaben(tmp_path)
    angaben[1] = "http://localhost:8156/v1"
    assert befehl(teile, "starten", lauf.kennung, *angaben) == 2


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


@pytest.mark.usefixtures("im_prozess")
def test_satz_zum_wortlaut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path,
                           teile: BauteileAttrappe) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand="freigegeben", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5)
    assert los(lauf, teile, trocken.sitzung, trockenlauf=True) == FERTIG
    text, daten = bericht(lauf)
    assert "Der Wortlaut ist nicht deterministisch, Aufbau und Aussehen kommen aus dem Skill." in text
    assert f"Stufe {daten['skill']['stufe']}" in text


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
    assert neuer("--konzept-pfad", "plan.html").daten.konzept_pfad == str(tmp_path / "plan.html")
    assert teile.aufrufe == [] and stumm.lesen_json("vorgaben.json") is None
    capsys.readouterr()
    assert neu(teile, "--mandant", "Firma A!", *AUFTRAG) == 1
    assert "Kennung" in capsys.readouterr().out


def test_stand_ohne_texte_des_modells(lauf: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    teile.render_fehler = RenderFehler("HyperFrames kam nicht zurecht.")
    assert los(lauf, teile) == HALT
    assert befehl(teile, "stand", lauf.kennung) == 0
    ausgabe = capsys.readouterr().out
    assert lauf.stand()["halt"]["satz"] in ausgabe and "Eine Übergabe, die hält" in ausgabe
    assert "Szene 1: Text ja, gebaut nein" in ausgabe and "Regie 3" in ausgabe
    assert "Und so so" not in ausgabe and "feste Punkte" not in ausgabe
    assert befehl(teile, "stand", "20260101-0000-abcd") == 1
    assert capsys.readouterr().out.strip() == "Diesen Lauf gibt es nicht."


def test_urteil_kommt_ins_werkbuch(lauf: Lauf, teile: BauteileAttrappe, ablage: Path,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    assert los(lauf, teile) == FERTIG
    assert befehl(teile, "urteil", lauf.kennung, "Der Einstieg war stark.") == 0
    assert "Der Einstieg war stark." in (werkbuch_ordner(ablage) / "firma-a.jsonl").read_text(encoding="utf-8")
    capsys.readouterr()
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert befehl(teile, "urteil", lauf.kennung, "Muster.") == 1
    assert "Trockenlauf" in capsys.readouterr().out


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

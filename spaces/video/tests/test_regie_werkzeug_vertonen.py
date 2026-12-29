"""Vertonen: Aus einem fertigen stummen Lauf entsteht ein eigener Lauf mit denselben Texten und einer Stimme.

Kein Modell, kein Ton, kein Renderer: Gebaut wird mit ``BauteileAttrappe``, die Texte des ersten Laufs schreibt der
Trockenlauf-Ersatz aus ``Rollen``.
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers import video_rendern
from spaces.video.regie.skills.ablage import werkbuch_ordner
from spaces.video.regie.werkzeuge import ablauf, bauen, bericht, medien, sichtpruefung
from spaces.video.regie.werkzeuge.ablauf import fahren, main
from spaces.video.regie.werkzeuge.befund import befund_abgeben
from spaces.video.regie.werkzeuge.lauf import FERTIG, Lauf
from spaces.video.regie.werkzeuge.sitzung import Sitzung
from spaces.video.regie.werkzeuge.texte import SZENEN_JE_ABGABE, aussagen_abgeben, konzept_abgeben, szenen_abgeben
from spaces.video.regie.werkzeuge.vorgaben import QUELLEN_GEAENDERT, Bausteine, vorgaben
from spaces.video.tests.regie_werkzeug_hilfe import (MARKE, QUELLE_2, QUELLTEXTE, BauteileAttrappe, Rollen,
                                                     befund_text, belege_aus_liste, bestand_ordner, fachlauf,
                                                     konzept_text, lauf_anlegen, liste_text, mit_mischung,
                                                     quelle_eintragen, quelle_schreiben, szene_bild, szene_text,
                                                     umgebung_leeren)


@pytest.fixture(autouse=True)
def _nichts_vom_rechner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")
    (tmp_path / "ablage").mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(tmp_path / "ablage"))


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler", engine="chatterbox")


def bausteine(marke: dict[str, Any] | None = None) -> Bausteine:
    def keine_probe(*_: Any) -> str | None:
        raise AssertionError("In diesem Test gehört keine Bildprüfung zum Lauf.")

    kontext = Kontext([Dokument("Marke.md", "Wir liefern 12 Schichten.", "marke")], [])
    return Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(marke or MARKE), kontext=lambda *_, **__: kontext,
                     probe=keine_probe)


def rollen(lauf: Lauf, rolle: str, _: int) -> Sitzung:
    """Beide Rollen mit den echten Abgaben; der erste Befund gibt Szene 2 zurueck."""
    if rolle == "pruefer":
        befund_abgeben(lauf, befund_text(lauf, {} if lauf.stand()["befunde"] else {2: "Bitte kürzer."}))
        return Sitzung(1, "", None)
    if lauf.schritt() == "aussagen":
        aussagen_abgeben(lauf, liste_text())
        return Sitzung(1, "", None)
    if lauf.schritt() == "konzept":
        konzept = konzept_text()
        szenen = konzept["stufen"][0]["szenen"]
        konzept["stufen"] = [{"name": "Einstieg", "szenen": szenen[:5]}, {"name": "Schluss", "szenen": szenen[5:]}]
        konzept_abgeben(lauf, konzept)
    while lauf.schritt() == "szenen":
        offen = [szene["nr"] for szene in lauf.stand()["szenen"] if szene["text"] is None]
        szenen_abgeben(lauf, [mit_mischung(szene_text(nr)) if lauf.daten.mischung
                              else belege_aus_liste(lauf, szene_text(nr)) for nr in offen[:SZENEN_JE_ABGABE]])
    return Sitzung(1, "", None)


@pytest.fixture
def stumm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> Lauf:
    """Ein fertiger stummer Lauf; die Zaehlung der Bauteile beginnt danach neu."""
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    assert fahren(lauf, rollen, bausteine(), teile.bauteile()) == FERTIG
    teile.aufrufe.clear()
    teile.seiten.clear()
    return lauf


def befehl(teile: BauteileAttrappe, *argumente: str, **angaben: Any) -> int:
    def nie(*_: Any, **__: Any) -> Any:
        raise AssertionError("Vertonen startet kein Programm.")

    return main(list(argumente), bausteine=bausteine(**angaben), bauteile=teile.bauteile(), starten=nie, abrufen=nie)


def dateien(lauf: Lauf) -> dict[str, bytes]:
    return {datei.relative_to(lauf.ordner).as_posix(): datei.read_bytes()
            for datei in lauf.ordner.rglob("*") if datei.is_file()}


def vertont(teile: BauteileAttrappe, quelle: Lauf, *argumente: str) -> Lauf:
    vorher = set(quelle.ordner.parent.iterdir())
    assert befehl(teile, "vertonen", quelle.kennung, *argumente) == 0
    (ordner,) = {pfad for pfad in set(quelle.ordner.parent.iterdir()) - vorher if pfad.is_dir()}
    return Lauf.laden(ordner)


def test_gleiche_texte_mit_stimme_ohne_modell(stumm: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    vorher, alt = dateien(stumm), stumm.stand()
    werkbuch = {datei: datei.read_bytes() for datei in werkbuch_ordner(tmp_path / "ablage").glob("*.jsonl")}
    neu = vertont(teile, stumm)
    ausgabe = capsys.readouterr().out
    assert neu.kennung in ausgabe and f"starten {neu.kennung} --nur-bauen --mit-kosten" in ausgabe
    assert teile.aufrufe == [] and neu.schritt() == "bauen"             # anlegen baut und spricht nichts
    assert neu.daten.stimme == "setup" and vorgaben(neu)["stimme"] == "standard"

    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    stand = neu.stand()
    assert [szene["text"] for szene in stand["szenen"]] == [szene["text"] for szene in alt["szenen"]]
    assert [aufruf[0] for aufruf in teile.von("sprechen")] == [s["text"]["sprechtext"] for s in alt["szenen"]]
    assert {szene["clip"]["engine"] for szene in stand["szenen"]} == {"chatterbox"}
    assert (stand["gliederung"], stand["befunde"]) == (alt["gliederung"], alt["befunde"])
    assert stand["aufrufe"] == {"regie": 0, "pruefer": 0}

    bericht = (neu.ordner / "bericht.md").read_text(encoding="utf-8")
    assert f"Vertonte Fassung von Lauf {stumm.kennung}" in bericht and "(Chatterbox)" in bericht
    assert dateien(stumm) == vorher                                     # der erste Lauf bleibt, wie er war
    assert {datei: datei.read_bytes() for datei in werkbuch} == werkbuch    # derselbe Befund ist keine zweite Lehre


@pytest.fixture
def bebildert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> Lauf:
    """Ein fertiger stummer Lauf mit Mischung, dessen Obergrenze fast verbraucht ist: Der Rest reicht fuer nichts."""
    lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=5)
    assert fahren(lauf, rollen, bausteine(), teile.bauteile(), mit_kosten=True) == FERTIG
    teile.aufrufe.clear()
    teile.quellen.aufrufe.clear()
    return lauf


def test_medien_kommen_mit_und_werden_nicht_neu_bestellt(bebildert: Lauf, teile: BauteileAttrappe,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    (bebildert.ordner / "medien" / "rest.jpg.teil").write_bytes(b"x")
    vorher = dateien(bebildert)
    neu = vertont(teile, bebildert)
    capsys.readouterr()
    kopiert = {name: inhalt for name, inhalt in vorher.items()
               if name.startswith("medien/") and not name.endswith(".teil")}
    assert len(kopiert) > 16 and {n: i for n, i in dateien(neu).items() if n.startswith("medien/")} == kopiert
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    assert teile.quellen.aufrufe == []
    assert dateien(neu)["medien/bestellbuch.json"] == kopiert["medien/bestellbuch.json"]
    daten = json.loads((neu.ordner / "bericht.json").read_text(encoding="utf-8"))
    assert (daten["mischung"]["credits"], daten["mischung"]["entfallen"]) == (4, [])
    assert dateien(bebildert) == vorher


def test_obergrenze_gilt_ueber_beide_laeufe(bebildert: Lauf, teile: BauteileAttrappe) -> None:
    """Ein am PC erzeugtes Bild geht verloren, und der PC ist aus: Der Rest von 1 Credit kauft keines."""
    neu = vertont(teile, bebildert)
    buch = json.loads((neu.ordner / "medien" / "bestellbuch.json").read_text(encoding="utf-8"))
    lokal = next(eintrag for eintrag in buch["bestellungen"] if eintrag["weg"] == "lokal")
    for lauf in (bebildert, neu):                       # sonst kaeme es von dort
        (lauf.ordner / lokal["datei"]).unlink()
    teile.quellen.lokal_an = False
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert "bild_preis" in teile.quellen.aufrufe and "bild_bestellen" not in teile.quellen.aufrufe


def test_zweite_vertonung_kauft_nichts_doppelt_und_der_bericht_nennt_den_film(
        bebildert: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    """Den stummen Lauf hebt keiner mehr an: Was die erste Vertonung nachkauft, zaehlt fuer die zweite mit."""
    auftrag = json.loads((bebildert.ordner / "lauf.json").read_text(encoding="utf-8"))
    (bebildert.ordner / "lauf.json").write_text(json.dumps(auftrag | {"credits": 7}), encoding="utf-8")
    quelle = Lauf.laden(bebildert.ordner)
    for eintrag in [e for e in medien.bestellungen(quelle) if e["weg"] == "lokal"][:2]:
        (quelle.ordner / eintrag["datei"]).unlink()
    erste, zweite = vertont(teile, quelle), vertont(teile, quelle)
    teile.quellen.lokal_an = False
    assert befehl(teile, "starten", erste.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert teile.quellen.aufrufe.count("bild_bestellen") == 1           # 3 Credits Rest: ein Bild fuer 2
    capsys.readouterr()
    assert befehl(teile, "starten", zweite.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert teile.quellen.aufrufe.count("bild_bestellen") == 1           # es kommt herueber, der Rest kauft keins
    assert "ausgegeben sind 6" in capsys.readouterr().out
    text = (zweite.ordner / "bericht.md").read_text(encoding="utf-8")
    assert "- Credits: 6 von höchstens 7 ausgegeben, mit denen des stummen Laufs" in text
    assert bericht._mischung(quelle, quelle.stand(), 60.0)["credits_film"] == 6
    zeilen = "\n".join(bericht._mischung_text(bericht._mischung(quelle, quelle.stand(), 60.0), False))
    assert "- Credits: 4 in diesem Lauf, 6 mit allen Fassungen dieses Films, höchstens 7" in zeilen
    (erste.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    zeilen = "\n".join(bericht._mischung_text(bericht._mischung(quelle, quelle.stand(), 60.0), False))
    satz = medien.SATZ_FASSUNG.format(kennung=erste.kennung)
    assert zeilen.count(satz) == 1 and zeilen.index(satz) < zeilen.index("Anteile am Video:")
    assert "- Credits: 4 in diesem Lauf, höchstens 7; was die anderen Fassungen ausgaben, ist offen" in zeilen


def test_unlesbare_fassung_wird_beim_start_genannt(bebildert: Lauf, teile: BauteileAttrappe,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    erste, zweite = vertont(teile, bebildert), vertont(teile, bebildert)
    (erste.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert befehl(teile, "starten", zweite.kennung, "--nur-bauen", "--mit-kosten") == 0
    ausgabe = capsys.readouterr().out
    assert medien.SATZ_FASSUNG.format(kennung=erste.kennung) in ausgabe and "ausgegeben sind 0" not in ausgabe
    assert not {"bild_preis", "bild_bestellen"} & set(teile.quellen.aufrufe)


def test_unklarer_lauf_wird_beim_start_genannt(bebildert: Lauf, teile: BauteileAttrappe,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    neu = vertont(teile, bebildert)
    fremd = bebildert.ordner.parent / "20260101-0000-abcd"
    (fremd / "medien").mkdir(parents=True)
    (fremd / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    ausgabe, text = capsys.readouterr().out, (neu.ordner / "bericht.md").read_text(encoding="utf-8")
    for wo in (ausgabe, text):
        assert fremd.name in wo and "einer anderen Fassung" not in wo


def bild_verlieren(*laeufe: Lauf) -> None:
    """Ein am PC erzeugtes Bild ist in allen Fassungen weg."""
    lokal = next(e for e in medien.bestellungen(laeufe[0]) if e["weg"] == "lokal")
    for lauf in laeufe:
        (lauf.ordner / lokal["datei"]).unlink()


def test_unlesbare_fassung_haelt_solange_etwas_fehlt(bebildert: Lauf, teile: BauteileAttrappe,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Der Satz sagt, was zu tun ist; wer dem folgt, soll nicht schon einen fertigen Folienfilm haben."""
    erste, zweite = vertont(teile, bebildert), vertont(teile, bebildert)
    bild_verlieren(bebildert, erste, zweite)
    datei = erste.ordner / "medien" / "bestellbuch.json"
    gut = datei.read_bytes()
    datei.write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert befehl(teile, "starten", zweite.kennung, "--nur-bauen", "--mit-kosten") == 1
    assert medien.SATZ_FASSUNG.format(kennung=erste.kennung) in capsys.readouterr().out
    assert teile.aufrufe == [] and teile.quellen.aufrufe == [] and zweite.schritt() == "bauen"
    datei.write_bytes(gut)
    assert befehl(teile, "starten", zweite.kennung, "--nur-bauen", "--mit-kosten") == 0


def obergrenze(lauf: Lauf, credits: int) -> Lauf:
    auftrag = json.loads((lauf.ordner / "lauf.json").read_text(encoding="utf-8"))
    (lauf.ordner / "lauf.json").write_text(json.dumps(auftrag | {"credits": credits}), encoding="utf-8")
    return Lauf.laden(lauf.ordner)


@pytest.mark.parametrize("credits", [0, 4])
def test_unlesbare_fassung_haelt_nicht_wenn_nichts_zu_bezahlen_ist(bebildert: Lauf, teile: BauteileAttrappe,
                                                                   capsys: pytest.CaptureFixture[str],
                                                                   credits: int) -> None:
    quelle = obergrenze(bebildert, credits)
    erste, zweite = vertont(teile, quelle), vertont(teile, quelle)
    bild_verlieren(quelle, erste, zweite)
    (erste.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert befehl(teile, "starten", zweite.kennung, "--nur-bauen", "--mit-kosten") == 0
    if credits:
        assert medien.SATZ_FASSUNG.format(kennung=erste.kennung) in capsys.readouterr().out
    assert teile.quellen.bezahltes() == []


def test_vertonung_haelt_ohne_bildquelle_nicht_und_sagt_was_fehlt(bebildert: Lauf, teile: BauteileAttrappe,
                                                                  capsys: pytest.CaptureFixture[str]) -> None:
    """Der stumme Film ist bekannt, es fehlt nur die Stimme."""
    quelle = obergrenze(bebildert, 4)
    ganz = vertont(teile, quelle)
    teile.quellen.lokal_an = False
    teile.quellen.pruefung_fehlt = sichtpruefung.SATZ_FFMPEG_FEHLT
    capsys.readouterr()
    assert befehl(teile, "starten", ganz.kennung, "--nur-bauen", "--mit-kosten") == 0       # alles schon beschafft
    assert "Der Vertonung fehlt" not in capsys.readouterr().out
    bild_verlieren(quelle, ganz)
    for fehlt, grund in ((sichtpruefung.SATZ_FFMPEG_FEHLT, sichtpruefung.SATZ_FFMPEG_FEHLT),
                         (None, medien.SATZ_PC_AUS)):
        teile.quellen.pruefung_fehlt = fehlt
        neu = vertont(teile, quelle)
        capsys.readouterr()
        assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
        ausgabe = capsys.readouterr().out
        assert ablauf.SATZ_VERTONUNG_LUECKE.format(grund=grund) in ausgabe and "--nur-folien" not in ausgabe
    assert not {"bild_bestellen", "clip_bestellen"} & set(teile.quellen.aufrufe)


def test_kaputtes_bestellbuch_legt_nichts_an(bebildert: Lauf, teile: BauteileAttrappe,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    (bebildert.ordner / "medien" / "bestellbuch.json").write_text("{", encoding="utf-8")
    vorher = set(bebildert.ordner.parent.iterdir())
    assert befehl(teile, "vertonen", bebildert.kennung) == 1
    assert "lesbar" in capsys.readouterr().out and set(bebildert.ordner.parent.iterdir()) == vorher


def test_gescheitertes_kopieren_laesst_keinen_ordner(bebildert: Lauf, teile: BauteileAttrappe,
                                                     monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    def voll(*_: Any, **__: Any) -> None:
        raise OSError("C:/geheim")

    monkeypatch.setattr("spaces.video.regie.werkzeuge.medien.shutil.copytree", voll)
    vorher = set(bebildert.ordner.parent.iterdir())
    assert befehl(teile, "vertonen", bebildert.kennung) == 1
    assert "geheim" not in capsys.readouterr().out and set(bebildert.ordner.parent.iterdir()) == vorher


def test_schild_aendert_nur_diesen_abschnitt(stumm: Lauf, teile: BauteileAttrappe,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    alt = stumm.stand()
    ziel = alt["szenen"][-1]["stufe"]
    neu = vertont(teile, stumm, "--schild", str(alt["szenen"][-1]["nr"]), "Kurz gesagt")
    ausgabe = capsys.readouterr().out
    assert f"„{ziel}“" in ausgabe and "„Kurz gesagt“" in ausgabe
    stand = neu.stand()
    assert [s["stufe"] for s in stand["szenen"]] == ["Kurz gesagt" if s["stufe"] == ziel else s["stufe"]
                                                     for s in alt["szenen"]]
    assert [s["name"] for s in stand["gliederung"]["stufen"]] == [
        "Kurz gesagt" if s["name"] == ziel else s["name"] for s in alt["gliederung"]["stufen"]]
    assert stand["konzept"] == alt["konzept"]           # das abgenommene Konzept bleibt, auch bei ``--konzept-pfad``
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    letzte = teile.seiten[-1]["index.html"].decode("utf-8")
    assert '<div class="schild">Kurz gesagt</div>' in letzte
    anzahl = len(alt["gliederung"]["stufen"])
    assert f"Stufe {anzahl}/{anzahl}" in letzte         # der Zaehler findet den umbenannten Abschnitt


@pytest.mark.parametrize(("schild", "wort"), [
    (("99", "Kurz"), "Szene 99"), (("eins", "Kurz"), "Nummer"), (("1", "x" * 29), "28"), (("1", "  "), "1 bis 28"),
    (("1", "a\nb"), "Steuerzeichen")])
def test_unpassendes_schild_legt_nichts_an(stumm: Lauf, teile: BauteileAttrappe, schild: tuple[str, str], wort: str,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    vorher = set(stumm.ordner.parent.iterdir())
    assert befehl(teile, "vertonen", stumm.kennung, "--schild", *schild) == 1
    assert wort in capsys.readouterr().out and set(stumm.ordner.parent.iterdir()) == vorher


def test_schild_nie_wie_ein_anderer_abschnitt(stumm: Lauf, teile: BauteileAttrappe,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    szenen = stumm.stand()["szenen"]
    assert szenen[0]["stufe"] != szenen[-1]["stufe"]
    assert befehl(teile, "vertonen", stumm.kennung, "--schild", "1", szenen[-1]["stufe"]) == 1
    assert "schon" in capsys.readouterr().out


def test_nur_ein_fertiger_stummer_echter_lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stumm: Lauf,
                                              teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    offen = lauf_anlegen(tmp_path, monkeypatch)
    assert befehl(teile, "vertonen", offen.kennung) == 1 and "fertig" in capsys.readouterr().out
    neu = vertont(teile, stumm)
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    capsys.readouterr()
    assert befehl(teile, "vertonen", neu.kennung) == 1 and "Stimme" in capsys.readouterr().out
    stumm.aendern(lambda stand: stand.update(trocken=True))
    assert befehl(teile, "vertonen", stumm.kennung) == 1 and "Trockenlauf" in capsys.readouterr().out


def test_nur_bauen_gehoert_zum_vertonen(stumm: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    frisch = lauf_anlegen(tmp_path, monkeypatch)
    assert befehl(teile, "starten", frisch.kennung, "--nur-bauen") == 1
    assert "--nur-bauen" in capsys.readouterr().out and frisch.schritt() == "konzept"
    neu = vertont(teile, stumm)
    capsys.readouterr()
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen") == 1        # die Stimme braucht weiter ihren Schalter
    assert "--mit-kosten" in capsys.readouterr().out and teile.aufrufe == []
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--trocken") == 2


def test_nie_eine_sitzung(stumm: Lauf, teile: BauteileAttrappe, capsys: pytest.CaptureFixture[str]) -> None:
    """Fehlt wider Erwarten ein Befund, haelt der Lauf, statt ein Modell zu rufen."""
    neu = vertont(teile, stumm)
    neu.aendern(lambda stand: stand["befunde"].clear())
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 1
    assert ablauf.SATZ_NUR_BAUEN in capsys.readouterr().out and neu.stand()["halt"]["grund"] == "sitzung"


def test_nach_einem_halt_geht_es_weiter(stumm: Lauf, teile: BauteileAttrappe,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    neu = vertont(teile, stumm)
    teile.render_fehler = video_rendern.RenderFehler("Der Browser ist weg.")
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 1
    teile.render_fehler = None
    assert befehl(teile, "fortsetzen", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    assert len(teile.von("sprechen")) == len(stumm.stand()["szenen"])       # fertiger Ton wird nicht neu gesprochen


def test_unbekannte_stimme_legt_nichts_an(stumm: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                          capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ablauf.vertonen, "stimme_der_marke", _wartende_stimme)
    vorher = set(stumm.ordner.parent.iterdir())
    assert befehl(teile, "vertonen", stumm.kennung) == 1
    assert "nicht eingerichtet" in capsys.readouterr().out and set(stumm.ordner.parent.iterdir()) == vorher


def _wartende_stimme(*_: Any) -> str:
    raise ablauf.LaufFehler("Die Stimme der Marke ist hier nicht eingerichtet.")


def test_geaenderte_marke_haelt_vor_dem_sprechen(stumm: Lauf, teile: BauteileAttrappe,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    neu = vertont(teile, stumm)
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten",
                  marke=MARKE | {"akzent": "#AA0000"}) == 1
    assert "geändert" in capsys.readouterr().out and teile.von("sprechen") == []


def test_protokoll_nennt_die_herkunft(stumm: Lauf, teile: BauteileAttrappe) -> None:
    zeilen = (vertont(teile, stumm).ordner / "protokoll.jsonl").read_text(encoding="utf-8").splitlines()
    (eintrag,) = [zeile for zeile in map(json.loads, zeilen) if zeile["art"] == "vertont"]
    assert (eintrag["von"], eintrag["schilder"]) == (stumm.kennung, {})


# --- Fachquellen -----------------------------------------------------------------------------------------------------


@pytest.fixture
def belegt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> Lauf:
    """Ein fertiger stummer Lauf mit Fachquellen."""
    lauf = fachlauf(tmp_path, monkeypatch)
    assert fahren(lauf, rollen, bausteine(), teile.bauteile()) == FERTIG
    teile.aufrufe.clear()
    return lauf


def test_vertonung_behaelt_liste_quellen_und_blatt(belegt: Lauf, teile: BauteileAttrappe,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    vorher, alt = dateien(belegt), belegt.stand()
    neu = vertont(teile, belegt)
    assert neu.schritt() == "bauen" and neu.stand()["aussagen"] == alt["aussagen"]
    assert neu.daten.fachquellen == belegt.daten.fachquellen
    assert vorgaben(neu)["fachquellen"] == vorgaben(belegt)["fachquellen"]
    assert not (neu.ordner / "quellenblatt.md").exists()                # das alte Blatt wird nicht kopiert

    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    assert neu.stand()["aufrufe"] == {"regie": 0, "pruefer": 0}         # keine Sitzung
    blatt = (neu.ordner / "quellenblatt.md").read_text(encoding="utf-8")
    assert neu.kennung in blatt and belegt.kennung not in blatt
    assert blatt.replace(neu.kennung, belegt.kennung) == vorher["quellenblatt.md"].decode("utf-8")
    assert dateien(belegt) == vorher


def test_neues_schild_steht_im_blatt_der_vertonung(belegt: Lauf, teile: BauteileAttrappe) -> None:
    neu = vertont(teile, belegt, "--schild", "1", "Kurz gesagt")
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert "| Schild | Kurz gesagt |  |" in (neu.ordner / "quellenblatt.md").read_text(encoding="utf-8")


def test_geaenderte_quelle_haelt_die_vertonung_vor_dem_sprechen(belegt: Lauf, teile: BauteileAttrappe, tmp_path: Path,
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    """Auch neu geprueft und eingetragen: Die Liste gilt nur fuer die Fassung, aus der sie entstand."""
    neu = vertont(teile, belegt)
    quelle_schreiben(tmp_path, QUELLE_2, QUELLTEXTE[QUELLE_2] + "Nachtrag.\n")
    quelle_eintragen(QUELLE_2)
    capsys.readouterr()
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 1
    assert QUELLEN_GEAENDERT in capsys.readouterr().out and teile.aufrufe == []
    assert not (neu.ordner / "quellenblatt.md").exists()


def test_ohne_kennzeichen_keine_liste_und_kein_blatt(stumm: Lauf, teile: BauteileAttrappe) -> None:
    neu = vertont(teile, stumm)
    assert set(neu.stand()) == set(stumm.stand()) - {"unlesbar", "befund_versuche"} | {"vertont_von"}
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert "aussagen" not in neu.stand() and "fachquellen" not in vorgaben(neu)
    assert not (neu.ordner / "quellenblatt.md").exists()


# --- Bildfilm ------------------------------------------------------------------------------------


@pytest.fixture
def stummer_bildfilm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe) -> Lauf:
    """Ein fertiger stummer Bildfilm mit Fachquellen und Steuerung; die Zaehlung der Bauteile beginnt danach neu."""
    lauf = fachlauf(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)),
                    steuerung=(("ton", "nuechtern"),))
    assert fahren(lauf, Rollen([{2: "Bitte klarer."}]), bausteine(), teile.bauteile()) == FERTIG, lauf.stand()["halt"]
    teile.aufrufe.clear()
    return lauf


def test_vertonung_rechnet_das_bildpaar_mit_ihren_zeiten_neu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                             teile: BauteileAttrappe) -> None:
    ordner = bestand_ordner(tmp_path)
    with Image.open(ordner / "werkbank-nah.jpg") as offen:
        bild = offen.convert("RGB")
    ImageDraw.Draw(bild).ellipse((860, 760, 940, 840), fill=(250, 250, 240))
    bild.save(ordner / "regal.jpg", quality=95)
    lauf = fachlauf(tmp_path, monkeypatch, machart="bild", bestand=str(ordner))
    paar = {"form": "erscheinen", "ab_satz": 1, "stellen": 1, "folge": "links"}
    echt = Rollen._szene
    monkeypatch.setattr(Rollen, "_szene", lambda selbst, lauf, nr: (
        szene_bild(3, bezug=2, paar=paar) if nr == 3 else echt(selbst, lauf, nr)))
    assert fahren(lauf, Rollen(), bausteine(), teile.bauteile()) == FERTIG, lauf.stand()["halt"]
    (stumm,) = teile.von("paarclip")
    assert lauf.lesen_json(bauen.PAARE_DATEI)["3"]["gerechnet"] is True

    neu = vertont(teile, lauf)
    assert not neu.pfad(bauen.PAARE_DATEI).exists()
    bauteile, sprechen = teile.bauteile(), teile._sprechen

    def langsam(*angaben: Any, **mehr: Any) -> Any:             # jeder Satz beginnt eine halbe Sekunde spaeter
        ton = sprechen(*angaben, **mehr)
        return replace(ton, saetze=[replace(satz, start_s=satz.start_s + 0.5) for satz in ton.saetze])

    bauteile.sprechen = langsam
    assert main(["starten", neu.kennung, "--nur-bauen", "--mit-kosten"], bausteine=bausteine(), bauteile=bauteile) == 0
    _, vertonte = teile.von("paarclip")
    assert vertonte[2].zeiten == pytest.approx([zeit + 0.5 for zeit in stumm[2].zeiten])
    assert vertonte[0] == neu.pfad(stumm[0].relative_to(lauf.ordner).as_posix())
    assert neu.lesen_json(bauen.PAARE_DATEI)["3"]["gerechnet"] is True


def test_vertonung_vermerkt_selbst_womit_sie_baut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  teile: BauteileAttrappe) -> None:
    """Der Vermerk des stummen Laufs gehoert zu dessen Clip und kommt nicht mit."""
    lauf = fachlauf(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)), credits=20)
    echt = Rollen._szene
    monkeypatch.setattr(Rollen, "_szene", lambda selbst, lauf, nr: (
        szene_bild(3, motiv_text="a tidy workbench seen from the front") if nr == 3 else echt(selbst, lauf, nr)))
    assert fahren(lauf, Rollen(), bausteine(), teile.bauteile(), mit_kosten=True) == FERTIG, lauf.stand()["halt"]
    name = f"szenen/s3-r0/{medien.BILD_VERMERK}"
    assert lauf.lesen_json(name)["art"] == "bestellt"
    neu = vertont(teile, lauf)
    assert neu.lesen_json(name) is None
    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0
    assert neu.lesen_json(name) == lauf.lesen_json(name)
    text = (neu.ordner / "bericht.md").read_text(encoding="utf-8")
    assert "1 für den Film bestellt, 2 Credits mit denen des stummen Laufs.\n" in text


def test_vertonter_bildfilm_nimmt_bilder_und_bildplan_mit(stummer_bildfilm: Lauf, teile: BauteileAttrappe,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    vorher, alt = dateien(stummer_bildfilm), stummer_bildfilm.stand()
    neu = vertont(teile, stummer_bildfilm)
    assert (neu.daten.machart, neu.daten.bestand, neu.daten.steuerung) == (
        "bild", stummer_bildfilm.daten.bestand, stummer_bildfilm.daten.steuerung)
    assert vorgaben(neu)["bestand"] == vorgaben(stummer_bildfilm)["bestand"]
    assert medien.bestellungen(neu) == medien.bestellungen(stummer_bildfilm) != []
    assert teile.aufrufe == []

    assert befehl(teile, "starten", neu.kennung, "--nur-bauen", "--mit-kosten") == 0, capsys.readouterr().out
    stand = neu.stand()
    assert [s["text"]["bildplan"] for s in stand["szenen"]] == [s["text"]["bildplan"] for s in alt["szenen"]]
    assert [aufruf[0] for aufruf in teile.von("sprechen")] == [s["text"]["sprechtext"] for s in alt["szenen"]]
    assert len(teile.von("bildszene")) == 6 and teile.von("rendern") == [] and teile.quellen.aufrufe == []
    assert len(teile.von("karte")) == len(teile.von("abschliessen")) == 1
    assert stand["video"]["karte_s"] == 5.0 and stand["video"]["aufdruck"] == alt["video"]["aufdruck"]
    text = (neu.ordner / "bericht.md").read_text(encoding="utf-8")
    assert "- Machart: Bildfilm. 3 Bilder aus dem Bestand, nichts bestellt.\n" in text and "(Chatterbox)" in text
    assert dateien(stummer_bildfilm) == vorher

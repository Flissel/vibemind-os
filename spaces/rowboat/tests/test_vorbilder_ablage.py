"""Ablage, Filter und Fristen der Vorbilder-Suche (deploy/headless/vorbilder/vorbilder_ablage.py).

Alle Videos sind erfunden, geschrieben wird nur unter ``tmp_path``.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
sys.path.insert(0, str(ORDNER))

import vorbilder_ablage  # noqa: E402
from vorbilder_ablage import (  # noqa: E402
    ABGELEHNT, AUSGEWAEHLT, ERKLAERVIDEO, FORMATE, OFFEN, REEL, UEBERNOMMEN, VORGESCHLAGEN, WEGGEFALLEN, Ablage,
    VORSATZ_ERKLAER, AblageFehler, Suchstand, brauchbar, reihum)
from vorbilder_themen import Suchsatz  # noqa: E402
from vorbilder_youtube import Video  # noqa: E402

JETZT = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)
SATZ = "Rad im Winter"
GRUND = "Zeigt den Fehler zuerst."


def video(**abweichung) -> Video:
    werte = {"id": "v1", "titel": "Titel", "beschreibung": "Text", "kanal": "Werkstatt", "kanal_id": "k1",
             "veroeffentlicht": "2026-12-10T08:00:00Z", "tonspur": "de", "sekunden": 45, "breite": 405, "hoehe": 720,
             "aufrufe": 30_000, "likes": 300, "kommentare": None, "abos": 900, "oeffentlich": True, "einbettbar": True}
    return Video(**{**werte, **abweichung})


def videos(*kennungen: str) -> list[tuple[Video, str]]:
    """Je Kennung ein Video eines eigenen Kanals, gefunden mit ``SATZ``."""
    return [(video(id=k, kanal_id=f"kanal-{k}"), SATZ) for k in kennungen]


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    a = Ablage(tmp_path / "zustand.json")
    a.laden()
    a.lauf_beginnen(JETZT)
    return a


def vorschlagen(a: Ablage, marke: str, *kennungen: str, jetzt: datetime = JETZT) -> None:
    """Findet und bejaht die Kennungen, jede in einem eigenen Lauf."""
    for k in kennungen:
        a.lauf_beginnen(jetzt)
        a.nimm_auf(marke, videos(k), jetzt)
        assert a.urteilen(marke, k, True, GRUND, jetzt) is None


# --- Filter und Auswahl der Kandidaten ------------------------------------------------------------------------

@pytest.mark.parametrize("abw,sprache,ok", [
    ({}, "de", True), ({"breite": 720, "hoehe": 405}, "de", False), ({"breite": 720, "hoehe": 720}, "de", False),
    ({"sekunden": 9}, "de", False), ({"sekunden": 10}, "de", True), ({"sekunden": 180}, "de", True),
    ({"sekunden": 181}, "de", False), ({"aufrufe": 4999}, "de", False), ({"aufrufe": 5000}, "de", True),
    ({"aufrufe": 5000}, "en", False), ({"aufrufe": 20000}, "en", True), ({"aufrufe": None}, "de", False),
    ({"oeffentlich": False}, "de", False), ({"tonspur": "hi"}, "de", False), ({"tonspur": "en-IN"}, "de", True),
    ({"tonspur": "de-AT"}, "en", True), ({"tonspur": None}, "de", True), ({"tonspur": "zxx"}, "de", True)])
def test_brauchbar(abw, sprache, ok):
    assert brauchbar(video(**abw), sprache) is ok
    assert brauchbar(video(**abw), sprache, REEL) is ok


QUER = {"breite": 720, "hoehe": 405, "sekunden": 600}


@pytest.mark.parametrize("abw,sprache,ok", [
    ({}, "de", True), ({"breite": 405, "hoehe": 720}, "de", False), ({"breite": 720, "hoehe": 720}, "de", False),
    ({"sekunden": 239}, "de", False), ({"sekunden": 240}, "de", True), ({"sekunden": 900}, "de", True),
    ({"sekunden": 901}, "de", False), ({"sekunden": 45}, "de", False), ({"aufrufe": 4999}, "de", False),
    ({"aufrufe": 5000}, "de", True), ({"aufrufe": 5000}, "en", False), ({"aufrufe": 20000}, "en", True),
    ({"aufrufe": None}, "de", False), ({"oeffentlich": False}, "de", False), ({"tonspur": "zxx"}, "de", False),
    ({"tonspur": "ZXX"}, "de", False), ({"tonspur": None}, "de", True), ({"tonspur": "de-AT"}, "en", True),
    ({"tonspur": "en-IN"}, "de", True), ({"tonspur": "hi"}, "de", False)])
def test_brauchbar_erklaervideo(abw, sprache, ok):
    """Querformat von 240 bis 900 s, Tonspur de oder en; ohne Angabe zur Tonspur urteilt der Agent."""
    assert brauchbar(video(**{**QUER, **abw}), sprache, ERKLAERVIDEO) is ok


def test_kurzvideo_ist_kein_erklaervideo():
    assert not brauchbar(video(), "de", ERKLAERVIDEO) and not brauchbar(video(**QUER), "de", REEL)
    assert FORMATE == (REEL, ERKLAERVIDEO) == ("reel", "erklaervideo")


def test_reihum_laesst_keinen_satz_verdraengen():
    laut = [video(id=f"l{i}", aufrufe=900_000 - i) for i in range(20)]
    leise = [video(id="s1", aufrufe=6000), video(id="s2", aufrufe=5500)]
    assert [v.id for v in reihum([laut, leise])][:4] == ["l0", "s1", "l1", "s2"]
    assert len(reihum([laut, leise])) == 10


def test_reihum_ohne_doppelte():
    beide = video(id="b", aufrufe=50_000)
    erster = [beide, video(id="e", aufrufe=40_000)]
    zweiter = [beide, video(id="z", aufrufe=30_000)]
    assert [v.id for v in reihum([erster, zweiter])] == ["b", "z", "e"]


def test_reihum_meistgesehene_zuerst():
    satz = [video(id="wenig", aufrufe=6000), video(id="viel", aufrufe=90_000)]
    assert [v.id for v in reihum([satz])] == ["viel", "wenig"]


# --- Aufnehmen und Urteilen -----------------------------------------------------------------------------------

def test_nimm_auf_liefert_nur_neue(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    neue = ablage.nimm_auf("radhaus", videos("a", "b", "b"), JETZT)
    assert [(f.id, f.stand, f.nummer, f.thema) for f in neue] == [("b", OFFEN, None, SATZ)]
    assert neue[0].gefunden_am == neue[0].abgerufen_am == "2026-12-22T06:00:00Z"
    assert list(ablage.funde["radhaus"]) == ["a", "b"]


def test_nimm_auf_mit_format(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    [neu] = ablage.nimm_auf("radhaus", [(video(id="b", **QUER), SATZ)], JETZT, ERKLAERVIDEO)
    assert (neu.format, ablage.funde["radhaus"]["a"].format) == (ERKLAERVIDEO, REEL)
    assert ablage.nimm_auf("radhaus", videos("b"), JETZT) == []            # die Kennung zaehlt ueber beide Klassen


def test_nummern_eine_folge_ueber_beide_klassen(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    ablage.nimm_auf("radhaus", [(video(id="b", kanal_id="kanal-b", **QUER), SATZ)], JETZT, ERKLAERVIDEO)
    ablage.nimm_auf("radhaus", videos("c"), JETZT)
    for k in "bac":
        assert ablage.urteilen("radhaus", k, True, GRUND, JETZT) is None
    assert [(k, f.nummer, f.format) for k, f in ablage.funde["radhaus"].items()] == [
        ("a", 2, REEL), ("b", 1, ERKLAERVIDEO), ("c", 3, REEL)]


def test_ja_grenze_gilt_fuer_beide_klassen(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a", "b"), JETZT)
    ablage.nimm_auf("radhaus", [(video(id=k, kanal_id=f"kanal-{k}", **QUER), SATZ) for k in "cd"], JETZT, ERKLAERVIDEO)
    assert [ablage.urteilen("radhaus", k, True, GRUND, JETZT) for k in "acbd"] == [
        None, None, None, "Höchstens drei je Marke und Lauf."]


def test_gleiches_video_zwei_marken(ablage: Ablage):
    for marke in ("radhaus", "kaffeeeck"):
        assert len(ablage.nimm_auf(marke, videos("a"), JETZT)) == 1
    assert ablage.urteilen("radhaus", "a", True, GRUND, JETZT) is None
    assert ablage.funde["radhaus"]["a"].stand == VORGESCHLAGEN
    assert ablage.funde["kaffeeeck"]["a"].stand == OFFEN
    assert ablage.urteilen("kaffeeeck", "a", True, GRUND, JETZT) is None
    assert [ablage.funde[m]["a"].nummer for m in ("radhaus", "kaffeeeck")] == [1, 1]


def test_nummern_je_marke_fortlaufend_nie_neu(ablage: Ablage, tmp_path: Path):
    ablage.nimm_auf("radhaus", videos("a", "b", "c"), JETZT)
    for k in "abc":
        assert ablage.urteilen("radhaus", k, True, GRUND, JETZT) is None
    assert [f.nummer for f in ablage.funde["radhaus"].values()] == [1, 2, 3]
    spaeter = JETZT + timedelta(days=30)
    ablage.aufraeumen("radhaus", spaeter)
    assert ablage.funde["radhaus"] == {}
    ablage.speichern()
    neu = Ablage(tmp_path / "zustand.json")
    neu.laden()
    vorschlagen(neu, "radhaus", "d", jetzt=spaeter)
    assert neu.funde["radhaus"]["d"].nummer == 4


def test_urteilen_lehnt_ab(ablage: Ablage):
    assert ablage.urteilen("radhaus", "fremd", True, GRUND, JETZT) == "Unbekannte Kennung."
    ablage.nimm_auf("radhaus", [*videos("a", "b", "c", "d"), (video(id="a2", kanal_id="kanal-a"), SATZ)], JETZT)
    for grund in ("", "  \n", "x" * 201):
        assert ablage.urteilen("radhaus", "a", True, grund, JETZT) == "Begründung fehlt oder ist zu lang."
    assert ablage.funde["radhaus"]["a"].stand == OFFEN
    assert ablage.urteilen("radhaus", "a", True, "x" * 200, JETZT) is None
    assert ablage.urteilen("radhaus", "a2", True, GRUND, JETZT) == "Höchstens einer je Kanal."
    assert ablage.urteilen("radhaus", "b", True, GRUND, JETZT) is None
    assert ablage.urteilen("radhaus", "c", True, GRUND, JETZT) is None
    assert ablage.urteilen("radhaus", "d", True, GRUND, JETZT) == "Höchstens drei je Marke und Lauf."
    assert [ablage.funde["radhaus"][k].stand for k in ("a2", "d")] == [OFFEN, OFFEN]


def test_urteilen_nur_offene(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a", "b"), JETZT)
    ablage.urteilen("radhaus", "a", True, GRUND, JETZT)
    ablage.urteilen("radhaus", "b", False, "", JETZT)
    assert ablage.urteilen("radhaus", "a", False, "", JETZT) == "Diese Kennung ist schon beurteilt."
    assert ablage.urteilen("radhaus", "b", True, GRUND, JETZT) == "Diese Kennung ist schon beurteilt."
    assert [f.stand for f in ablage.funde["radhaus"].values()] == [VORGESCHLAGEN, ABGELEHNT]


def test_neuer_lauf_hebt_die_grenzen_auf(ablage: Ablage):
    ablage.nimm_auf("radhaus", [*videos("a", "b", "c"), (video(id="a2", kanal_id="kanal-a"), SATZ)], JETZT)
    for k in "abc":
        ablage.urteilen("radhaus", k, True, GRUND, JETZT)
    ablage.lauf_beenden(JETZT)
    assert ablage.urteilen("radhaus", "a2", True, GRUND, JETZT) is not None
    ablage.lauf_beginnen(JETZT)                      # auch in derselben Sekunde zaehlt das alte Ja nicht mehr
    assert ablage.urteilen("radhaus", "a2", True, GRUND, JETZT) is None


def test_offene_verwerfen(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a", "b", "c"), JETZT)
    ablage.nimm_auf("kaffeeeck", videos("a"), JETZT)
    ablage.urteilen("radhaus", "a", True, GRUND, JETZT)
    ablage.urteilen("radhaus", "b", False, "", JETZT)
    ablage.offene_verwerfen("radhaus")
    ablage.offene_verwerfen("fremd")
    funde = ablage.funde["radhaus"]
    assert [f.stand for f in funde.values()] == [VORGESCHLAGEN, ABGELEHNT, WEGGEFALLEN] and funde["c"].video is None
    assert ablage.funde["kaffeeeck"]["a"].stand == OFFEN and "fremd" not in ablage.funde
    assert ablage.nimm_auf("radhaus", videos("c"), JETZT) == []


def test_abgelehnt_behaelt_nur_kennung(ablage: Ablage):
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    assert ablage.urteilen("radhaus", "a", False, "x" * 500, JETZT) is None
    fund = ablage.funde["radhaus"]["a"]
    assert (fund.id, fund.stand, fund.video, fund.thema, fund.grund) == ("a", ABGELEHNT, None, "", "")
    assert ablage.nimm_auf("radhaus", videos("a"), JETZT) == []


# --- Aufraeumen -----------------------------------------------------------------------------------------------

def test_ueber_zwanzig_faellt_weg(ablage: Ablage):
    vorschlagen(ablage, "radhaus", *(f"v{n}" for n in range(1, 22)))
    funde = ablage.funde["radhaus"]
    funde["v2"].stand, funde["v2"].ausgewaehlt_am = AUSGEWAEHLT, "2026-12-22T06:00:00Z"
    ablage.aufraeumen("radhaus", JETZT)
    assert funde["v1"].stand == VORGESCHLAGEN        # zwanzig Vorschlaege, der ausgewaehlte zaehlt nicht mit
    vorschlagen(ablage, "radhaus", "v22")
    ablage.aufraeumen("radhaus", JETZT)
    assert (funde["v1"].stand, funde["v1"].video) == (WEGGEFALLEN, None)
    assert sum(f.stand == VORGESCHLAGEN for f in funde.values()) == 20
    assert funde["v2"].stand == AUSGEWAEHLT
    assert ablage.nimm_auf("radhaus", videos("v1"), JETZT) == []


def test_nach_28_tagen_weg(ablage: Ablage, tmp_path: Path):
    ablage.nimm_auf("radhaus", videos("offen", "abgelehnt", "vorgeschlagen"), JETZT)
    ablage.urteilen("radhaus", "abgelehnt", False, "", JETZT)
    ablage.urteilen("radhaus", "vorgeschlagen", True, GRUND, JETZT)
    ablage.aufraeumen("radhaus", JETZT + timedelta(days=27, hours=23))
    assert set(ablage.funde["radhaus"]) == {"offen", "abgelehnt", "vorgeschlagen"}
    ablage.aufraeumen("radhaus", JETZT + timedelta(days=28))
    ablage.speichern()
    text = (tmp_path / "zustand.json").read_text("utf-8")
    assert not re.search("offen|abgelehnt|vorgeschlagen", text)       # auch keine Kanalkennung aus dem Lauf


def test_ausgewaehlt_bleibt_uebernommen_laeuft_ab(ablage: Ablage):
    vorschlagen(ablage, "radhaus", "a", "b")
    a, b = ablage.funde["radhaus"].values()
    a.stand, a.ausgewaehlt_am = AUSGEWAEHLT, "2026-12-22T07:00:00Z"
    b.stand, b.ausgewaehlt_am, b.uebernommen_am = UEBERNOMMEN, "2026-12-22T07:00:00Z", "2027-01-31T06:00:00Z"
    uebernommen = datetime(2027, 1, 31, 6, 0, tzinfo=UTC)
    ablage.aufraeumen("radhaus", uebernommen + timedelta(days=27, hours=23))
    assert list(ablage.funde["radhaus"]) == ["a", "b"]
    ablage.aufraeumen("radhaus", uebernommen + timedelta(days=28))    # 68 Tage nach dem Finden
    assert list(ablage.funde["radhaus"]) == ["a"] and a.video is not None


# --- Suchaufrufe ----------------------------------------------------------------------------------------------

def test_achtzig_je_pazifiktag(ablage: Ablage):
    vor_mitternacht = datetime(2026, 12, 22, 7, 59, tzinfo=UTC)
    assert ablage.suchaufrufe_frei(vor_mitternacht) == 80
    ablage.zaehle_suche("radhaus", Suchsatz(SATZ, "de"), datetime(2026, 12, 21, 8, 0, tzinfo=UTC))
    assert ablage.suchaufrufe_frei(vor_mitternacht) == 79
    for _ in range(79):
        ablage.zaehle_suche("radhaus", Suchsatz(SATZ, "de"), vor_mitternacht)
    assert ablage.suchaufrufe_frei(vor_mitternacht) == 0
    nach_mitternacht = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    assert ablage.suchaufrufe_frei(nach_mitternacht) == 80
    ablage.zaehle_suche("radhaus", Suchsatz(SATZ, "de"), nach_mitternacht)
    assert ablage.suchaufrufe_frei(nach_mitternacht) == 79


def test_aelteste_zuerst(ablage: Ablage):
    frueh, spaet = ("radhaus", Suchsatz("Kette", "de")), ("radhaus", Suchsatz(SATZ, "de"))
    nie = [("kaffeeeck", Suchsatz(SATZ, "de")), ("radhaus", Suchsatz(SATZ, "en"))]
    ablage.zaehle_suche(*spaet, JETZT)
    ablage.zaehle_suche(*frueh, JETZT - timedelta(hours=10))
    assert ablage.aelteste_zuerst([spaet, nie[0], frueh, nie[1]]) == [*nie, frueh, spaet]


def test_zaehlung_je_klasse(ablage: Ablage):
    """Zuletzt gesucht je Satz und Klasse; die Tagesmenge zaehlt beide zusammen."""
    satz = Suchsatz(SATZ, "de")
    ablage.zaehle_suche("radhaus", satz, JETZT)
    ablage.zaehle_suche("radhaus", satz, JETZT + timedelta(minutes=1), ERKLAERVIDEO)
    assert ablage.laeufe["gesucht"] == {"radhaus": {"de:Rad im Winter": "2026-12-22T06:00:00Z",
                                                    "*erklaer:de:Rad im Winter": "2026-12-22T06:01:00Z"}}
    assert ablage.suchaufrufe_frei(JETZT) == 78 and VORSATZ_ERKLAER == "*erklaer:"


def test_aelteste_zuerst_je_klasse(ablage: Ablage):
    """Die zweite Klasse hat ihre eigene Reihenfolge; ein Kurzvideo-Satz zaehlt dort als nie gesucht."""
    kette, winter = ("radhaus", Suchsatz("Kette", "de")), ("radhaus", Suchsatz(SATZ, "de"))
    ablage.zaehle_suche(*kette, JETZT)
    ablage.zaehle_suche(*winter, JETZT - timedelta(hours=1))
    ablage.zaehle_suche(*winter, JETZT, ERKLAERVIDEO)
    assert ablage.aelteste_zuerst([kette, winter]) == [winter, kette]
    assert ablage.aelteste_zuerst([winter, kette], ERKLAERVIDEO) == [kette, winter]


def test_vorsatz_ist_kein_suchsatz():
    """Ein Satz aus dem Profil beginnt nie mit dem Vorsatz; so bleiben die Schluessel eindeutig."""
    from vorbilder_themen import themen_lesen
    themen = themen_lesen("## Themen\n- *erklaer: Kette\n* *erklaer:x\n-*-erklaer:y\nen: *erklaer:z\n")
    assert themen.saetze and not any(s.satz.startswith(VORSATZ_ERKLAER[0]) for s in themen.saetze)


# --- Sperre und Auffrischen ------------------------------------------------------------------------------------

def test_sperre(ablage: Ablage):
    assert not ablage.gesperrt(JETZT)
    ablage.sperren(JETZT + timedelta(minutes=30))
    assert ablage.gesperrt(JETZT + timedelta(minutes=29, seconds=59))
    assert not ablage.gesperrt(JETZT + timedelta(minutes=30))


def test_auffrischen_alle_mit_video(ablage: Ablage):
    vorschlagen(ablage, "radhaus", "bleibt", "weg", "privat")
    ablage.nimm_auf("radhaus", videos("offen", "abgelehnt"), JETZT)
    ablage.urteilen("radhaus", "abgelehnt", False, "", JETZT)
    ablage.nimm_auf("kaffeeeck", videos("bleibt"), JETZT)
    ablage.auffrischen({"bleibt": video(id="bleibt", aufrufe=77_000), "offen": video(id="offen", aufrufe=88_000),
                        "privat": video(id="privat", oeffentlich=False)}, JETZT + timedelta(hours=10))
    funde = ablage.funde["radhaus"]
    assert list(funde) == ["bleibt", "offen", "abgelehnt"]
    alle = funde["bleibt"], funde["offen"], ablage.funde["kaffeeeck"]["bleibt"]
    assert [(f.video.aufrufe, f.abgerufen_am) for f in alle] == [
        (77_000, "2026-12-22T16:00:00Z"), (88_000, "2026-12-22T16:00:00Z"), (77_000, "2026-12-22T16:00:00Z")]
    assert (funde["bleibt"].nummer, funde["bleibt"].gefunden_am) == (1, "2026-12-22T06:00:00Z")


def test_auffrischen_laesst_unklare_stehen(ablage: Ablage):
    vorschlagen(ablage, "radhaus", "unklar", "weg")
    vorher = ablage.als_daten()["funde"]["radhaus"]["unklar"]
    ablage.auffrischen({}, JETZT + timedelta(hours=10), {"unklar"})
    assert ablage.als_daten()["funde"]["radhaus"] == {"unklar": vorher}


def test_verschwundene_auswahl_wird_vermerkt(ablage: Ablage, tmp_path: Path):
    vorschlagen(ablage, "radhaus", "weg", "privat", "vorschlag", "unklar", "da")
    for k in ("weg", "privat", "unklar", "da"):
        ablage.funde["radhaus"][k].stand = AUSGEWAEHLT
    ablage.funde["radhaus"]["privat"].stand = UEBERNOMMEN
    ablage.funde["radhaus"]["privat"].uebernommen_am = "2026-12-22T06:00:00Z"
    spaeter = JETZT + timedelta(hours=10)
    ablage.auffrischen({"privat": video(id="privat", oeffentlich=False), "da": video(id="da")}, spaeter, {"unklar"})
    assert ablage.verschwunden == {"radhaus": [[1, "2026-12-22T16:00:00Z"], [2, "2026-12-22T16:00:00Z"]]}
    ablage.speichern()
    neu = Ablage(tmp_path / "zustand.json")
    neu.laden()
    neu.aufraeumen("radhaus", spaeter + timedelta(days=28, seconds=-1))
    assert neu.verschwunden == ablage.verschwunden
    neu.aufraeumen("radhaus", spaeter + timedelta(days=28))
    assert neu.verschwunden["radhaus"] == []


def test_ablage_ohne_vermerke_bleibt_lesbar(tmp_path: Path):
    """Eine Datei aus der Zeit vor den Vermerken ist nicht beschaedigt."""
    daten = _daten()
    del daten["verschwunden"]
    (tmp_path / "zustand.json").write_text(json.dumps(daten), "utf-8")
    a = Ablage(tmp_path / "zustand.json")
    a.laden()
    assert a.verschwunden == {} and list(a.funde["radhaus"]) == ["a"]


# --- Datei ----------------------------------------------------------------------------------------------------

def test_fehlende_datei_beginnt_leer(tmp_path: Path):
    a = Ablage(tmp_path / "zustand.json")
    a.laden()
    assert a.funde == {} and a.laeufe["begonnen_am"] is None and list(tmp_path.iterdir()) == []


def test_speichern_ersetzt_und_laedt_gleich(ablage: Ablage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    rechte = []
    oeffnen = os.open
    monkeypatch.setattr(vorbilder_ablage.os, "open",
                        lambda pfad, art, recht: rechte.append(recht) or oeffnen(pfad, art, recht))
    datei = tmp_path / "zustand.json"
    datei.write_text("alt", "utf-8")
    ablage.nimm_auf("radhaus", [(video(titel="Größe \u202e \U0001f6b2", tonspur=None), SATZ)], JETZT)
    vorschlagen(ablage, "kaffeeeck", "a", "b")
    ablage.funde["kaffeeeck"]["a"].stand = UEBERNOMMEN
    ablage.funde["kaffeeeck"]["a"].ausgewaehlt_am = "2026-12-22T07:00:00Z"
    ablage.funde["kaffeeeck"]["a"].uebernommen_am = "2026-12-23T07:00:00Z"
    ablage.zaehle_suche("radhaus", Suchsatz(SATZ, "de"), JETZT)
    ablage.lauf_beenden(JETZT + timedelta(minutes=5))
    ablage.sperren(JETZT + timedelta(minutes=35))
    ablage.laeufe.update(durchsucht=1, hinweise=["Zeit abgelaufen."], nicht_gesucht="Nicht neu gesucht.")
    ablage.suchstaende["radhaus"] = Suchstand("2026-12-22T06:00:00Z", 2, [[SATZ, 4]], ["zu lang"], "Grund.")
    ablage.speichern()
    neu = Ablage(datei)
    neu.laden()
    assert neu.als_daten() == ablage.als_daten() and neu.funde == ablage.funde
    assert neu.laeufe["begonnen_am"] == "2026-12-22T06:00:00Z"
    assert neu.laeufe["beendet_am"] == "2026-12-22T06:05:00Z"
    assert [p.name for p in tmp_path.iterdir()] == ["zustand.json"] and rechte == [0o600]


def test_ersetzen_legt_die_temporaerdatei_neu_an(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    arten = []
    oeffnen = os.open
    monkeypatch.setattr(vorbilder_ablage.os, "open", lambda pfad, art, recht: arten.append(art) or oeffnen(pfad, art,
                                                                                                          recht))
    vorbilder_ablage.ersetzen(tmp_path / "zustand.json", b"neu", 0o600)
    assert arten and all(art & os.O_CREAT and art & os.O_EXCL for art in arten)
    assert all(art & getattr(os, "O_NOFOLLOW", 0) == getattr(os, "O_NOFOLLOW", 0) for art in arten)


def test_liegengebliebene_temporaerdatei_stoert_nicht(ablage: Ablage, tmp_path: Path):
    """Ein ``.tmp`` von einem abgebrochenen Schreiben wird ersetzt, samt seiner Rechte."""
    rest = tmp_path / "zustand.json.tmp"
    rest.write_bytes(b"halb geschrieben" * 1000)
    os.chmod(rest, 0o644)
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    ablage.speichern()
    neu = Ablage(tmp_path / "zustand.json")
    neu.laden()
    assert list(neu.funde["radhaus"]) == ["a"] and [p.name for p in tmp_path.iterdir()] == ["zustand.json"]
    if os.name != "nt":                              # unter Windows gibt es diese Rechte nicht
        assert (tmp_path / "zustand.json").stat().st_mode & 0o777 == 0o600


def test_ersetzen_folgt_keiner_verknuepfung(ablage: Ablage, tmp_path: Path):
    """Liegt an der Stelle der Temporaerdatei eine Verknuepfung, bleibt ihr Ziel unberuehrt."""
    ziel = tmp_path / "fremd.txt"
    ziel.write_bytes(b"fremd")
    try:
        (tmp_path / "zustand.json.tmp").symlink_to(ziel)
    except OSError:
        pytest.skip("Verknuepfungen brauchen hier besondere Rechte")
    ablage.nimm_auf("radhaus", videos("a"), JETZT)
    ablage.speichern()
    assert ziel.read_bytes() == b"fremd"
    datei = tmp_path / "zustand.json"
    assert not datei.is_symlink() and json.loads(datei.read_bytes())["funde"]["radhaus"]["a"]["id"] == "a"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fremd.txt", "zustand.json"]


def _daten() -> dict:
    """Kleinste gueltige Datei mit einem offenen Fund."""
    a = Ablage(Path("ungenutzt"))
    a.nimm_auf("radhaus", videos("a"), JETZT)
    a.suchstand("radhaus").saetze = [[SATZ, 1]]
    return a.als_daten()


def _ohne(teil: dict, feld: str) -> None:
    del teil[feld]


def _daten_fassung_1() -> dict:
    """Dieselbe Datei, wie sie ein Dienst der Stufe 1 schrieb: Fassung 1, Funde ohne ``format``."""
    daten = _daten()
    daten["fassung"] = 1
    for funde in daten["funde"].values():
        for fund in funde.values():
            del fund["format"]
    return daten


def test_fassung_1_wird_umgestellt(tmp_path: Path):
    datei = tmp_path / "zustand.json"
    roh = json.dumps(_daten_fassung_1()).encode()
    datei.write_bytes(roh)
    a = Ablage(datei)
    a.laden()
    assert a.funde["radhaus"]["a"].format == REEL and a.funde["radhaus"]["a"].stand == OFFEN
    assert sorted(p.name for p in tmp_path.iterdir()) == ["zustand.json", "zustand.json.fassung-1"]
    assert (tmp_path / "zustand.json.fassung-1").read_bytes() == roh             # unveraendert daneben
    gespeichert = json.loads(datei.read_bytes())
    assert gespeichert["fassung"] == 2 and gespeichert == _daten() == a.als_daten()
    a.speichern()                                    # nicht gesperrt
    neu = Ablage(datei)
    neu.laden()                                      # Fassung 2: keine zweite Umstellung
    assert neu.als_daten() == a.als_daten() and (tmp_path / "zustand.json.fassung-1").read_bytes() == roh


EINGEFROREN = Path(__file__).resolve().parent / "vorbilder_zustand_fassung_1.json"


def test_eingefrorene_fassung_1_wird_vollstaendig_umgestellt(tmp_path: Path):
    """Die Datei hat der Code der Stufe 1 geschrieben (Funde in allen Staenden, Nummern, zuletzt gesucht fuer de und en,
    Gruende, Treffer, Ja-Liste, Vermerke); erfundene Werte. Die Umstellung erhaelt jedes Feld."""
    roh = EINGEFROREN.read_bytes()
    alt = json.loads(roh)
    assert alt["fassung"] == 1
    assert {f["stand"] for funde in alt["funde"].values() for f in funde.values()} == vorbilder_ablage.STAENDE
    assert {s.split(":", 1)[0] for s in alt["laeufe"]["gesucht"]["radhaus"]} == {"de", "en"}
    datei = tmp_path / "zustand.json"
    datei.write_bytes(roh)
    a = Ablage(datei)
    a.laden()
    erwartet = {**alt, "fassung": 2,
                "funde": {m: {k: {**f, "format": "reel"} for k, f in funde.items()} for m, funde in alt["funde"].items()}}
    assert json.loads(datei.read_bytes()) == erwartet == a.als_daten()
    assert (tmp_path / "zustand.json.fassung-1").read_bytes() == roh             # byte-gleich
    nachher = datei.read_bytes()
    Ablage(datei).laden()                            # zweites Laden: nichts mehr umzustellen
    assert datei.read_bytes() == nachher and (tmp_path / "zustand.json.fassung-1").read_bytes() == roh
    assert sorted(p.name for p in tmp_path.iterdir()) == ["zustand.json", "zustand.json.fassung-1"]


def test_umstellung_laesst_vorhandene_sicherung_stehen(tmp_path: Path):
    (tmp_path / "zustand.json.fassung-1").write_bytes(b"aeltere Sicherung")
    (tmp_path / "zustand.json").write_text(json.dumps(_daten_fassung_1()), "utf-8")
    Ablage(tmp_path / "zustand.json").laden()
    assert (tmp_path / "zustand.json.fassung-1").read_bytes() == b"aeltere Sicherung"
    assert json.loads((tmp_path / "zustand.json").read_bytes())["fassung"] == 2


@pytest.mark.parametrize("scheitert_bei", ["zustand.json.fassung-1", "zustand.json"])
def test_umstellung_scheitert_wie_unlesbar(tmp_path: Path, monkeypatch, scheitert_bei):
    """Laesst sich die Sicherung oder die neue Fassung nicht schreiben, bleibt die alte Datei, wie sie war."""
    datei = tmp_path / "zustand.json"
    roh = json.dumps(_daten_fassung_1()).encode()
    datei.write_bytes(roh)
    echt = vorbilder_ablage.ersetzen

    def ersetzen(ziel, inhalt, rechte):
        if ziel.name == scheitert_bei:
            raise PermissionError(13, "verweigert")
        echt(ziel, inhalt, rechte)
    a = Ablage(datei)
    with monkeypatch.context() as m:
        m.setattr(vorbilder_ablage, "ersetzen", ersetzen)
        with pytest.raises(AblageFehler, match="^Die Datenablage ist nicht lesbar.$"):
            a.laden()
        with pytest.raises(AblageFehler):
            a.speichern()
    assert datei.read_bytes() == roh and not any("beschaedigt" in p.name for p in tmp_path.iterdir())
    assert a.funde == {}                             # nichts Halbes geladen
    a.laden()                                        # beim naechsten Aufruf gelingt es
    assert (tmp_path / "zustand.json.fassung-1").read_bytes() == roh and a.funde["radhaus"]["a"].format == REEL


def test_kaputte_fassung_1_ist_beschaedigt(tmp_path: Path):
    """Passt auch die umgestellte Datei nicht, ist sie beschaedigt wie jede andere; eine Sicherung entsteht nicht."""
    daten = _daten_fassung_1()
    daten["funde"]["radhaus"]["a"]["stand"] = "erledigt"
    (tmp_path / "zustand.json").write_text(json.dumps(daten), "utf-8")
    with pytest.raises(AblageFehler, match="beiseitegelegt"):
        Ablage(tmp_path / "zustand.json").laden()
    assert [p.name.split("-")[0] for p in tmp_path.iterdir()] == ["zustand.json.beschaedigt"]


@pytest.mark.parametrize("verderben", [
    lambda d: d.update(fassung=3),
    lambda d: d.update(fassung="2"),
    lambda d: _ohne(d, "fassung"),
    lambda d: d["funde"]["radhaus"]["a"].update(format="kurz"),                      # unbekanntes Format
    lambda d: _ohne(d["funde"]["radhaus"]["a"], "format"),
    lambda d: d.update(funde=[]),
    lambda d: d["funde"].update(radhaus=None),
    lambda d: d["funde"]["radhaus"].update(b=d["funde"]["radhaus"]["a"]),           # Kennung passt nicht zum Eintrag
    lambda d: _ohne(d["funde"]["radhaus"]["a"], "thema"),
    lambda d: d["funde"]["radhaus"]["a"].update(stand="erledigt"),
    lambda d: d["funde"]["radhaus"]["a"].update(gefunden_am="gestern"),
    lambda d: d["funde"]["radhaus"]["a"].update(video=None),                        # offen, aber ohne Video
    lambda d: d["funde"]["radhaus"]["a"].update(stand=VORGESCHLAGEN),               # ohne Nummer
    lambda d: d["funde"]["radhaus"]["a"].update(stand=UEBERNOMMEN, nummer=1),       # ohne Zeitpunkt
    lambda d: d["funde"]["radhaus"]["a"]["video"].update(aufrufe="viele"),
    lambda d: d.update(nummern={"radhaus": "1"}),
    lambda d: _ohne(d, "laeufe"),
    lambda d: d["laeufe"].update(ja=[]),
    lambda d: d["laeufe"].update(ja={"radhaus": None}),
    lambda d: d["laeufe"].update(begonnen_am="gestern"),
    lambda d: d["laeufe"].update(gesucht={"radhaus": []}),
    lambda d: d["laeufe"].update(suchaufrufe={}),
    lambda d: d["laeufe"].update(gesperrt_bis="gleich"),
    lambda d: d["laeufe"].update(durchsucht="2"),
    lambda d: d["laeufe"].update(hinweise=[1]),
    lambda d: d["laeufe"].update(nicht_gesucht=1),
    lambda d: _ohne(d["laeufe"], "nicht_gesucht"),
    lambda d: _ohne(d, "suchstaende"),
    lambda d: d["suchstaende"]["radhaus"].update(letzte_suche="gestern"),
    lambda d: d["suchstaende"]["radhaus"].update(saetze=[[SATZ]]),
    lambda d: d["suchstaende"]["radhaus"].update(ausgelassen=[None]),
    lambda d: d.update(verschwunden=[]),
    lambda d: d.update(verschwunden={"radhaus": [["1", "2026-12-22T06:00:00Z"]]}),
    lambda d: d.update(verschwunden={"radhaus": [[1, "gestern"]]}),
])
def test_falsche_form_gilt_als_beschaedigt(tmp_path: Path, verderben):
    datei = tmp_path / "zustand.json"
    daten = _daten()
    datei.write_text(json.dumps(daten), "utf-8")
    Ablage(datei).laden()                            # unverdorben laedt sie
    verderben(daten)
    datei.write_text(json.dumps(daten), "utf-8")
    with pytest.raises(AblageFehler):
        Ablage(datei).laden()
    assert not datei.exists()


@pytest.mark.parametrize("roh", [b'{"fassung": 1, "fun', b"", b"[]", b"\xff\xfe\x00", b"[" * 200_000],
                         ids=["abgebrochen", "leer", "liste", "kein-utf8", "tief-verschachtelt"])
def test_beschaedigt(tmp_path: Path, roh: bytes):
    datei = tmp_path / "zustand.json"
    datei.write_bytes(roh)
    geaendert = datetime(2026, 12, 21, 16, 5, 9, tzinfo=UTC).timestamp()
    os.utime(datei, (geaendert, geaendert))
    a = Ablage(datei)
    with pytest.raises(AblageFehler, match="^Die Datenablage ist beschädigt und wurde beiseitegelegt.$"):
        a.laden()
    for versuch in (a.speichern, a.laden):           # auch der naechste Aufruf beginnt nicht still von vorn
        with pytest.raises(AblageFehler):
            versuch()
    beiseite = tmp_path / "zustand.json.beschaedigt-20261221-160509"
    assert list(tmp_path.iterdir()) == [beiseite] and beiseite.read_bytes() == roh


def _scheitert_bei(monkeypatch, name: str, trifft) -> None:
    """``os.<name>`` wirft fuer Pfade, auf die ``trifft`` zutrifft; alles andere geht an das Original."""
    original = getattr(os, name)

    def ersatz(*args, **kwargs):
        if trifft(*(str(a) for a in args[:2])):
            raise PermissionError(13, "verweigert")
        return original(*args, **kwargs)
    monkeypatch.setattr(os, name, ersatz)


@pytest.mark.parametrize("name,trifft", [
    ("replace", lambda quelle, ziel="": ".beschaedigt-" in ziel),
    ("stat", lambda pfad, *_: pfad.endswith("zustand.json"))], ids=["umbenennen", "stat"])
def test_beiseitelegen_scheitert(tmp_path: Path, monkeypatch, name, trifft):
    """Die Datei bleibt, wo sie ist, und die Ablage haelt an wie bei jeder beschaedigten."""
    datei = tmp_path / "zustand.json"
    datei.write_bytes(b"kaputt")
    a = Ablage(datei)
    with monkeypatch.context() as m:
        _scheitert_bei(m, name, trifft)
        with pytest.raises(AblageFehler, match="^Die Datenablage ist beschädigt und ließ sich nicht beiseitelegen.$"):
            a.laden()
        with pytest.raises(AblageFehler):
            a.speichern()
    assert os.listdir(tmp_path) == ["zustand.json"] and datei.read_bytes() == b"kaputt"
    with pytest.raises(AblageFehler, match="^Die Datenablage ist beschädigt und wurde beiseitegelegt.$"):
        a.laden()                                    # gelingt es spaeter, kommt die Datei beiseite
    assert [p.name.split("-")[0] for p in tmp_path.iterdir()] == ["zustand.json.beschaedigt"]


def test_nach_schaden_beginnt_auch_ein_neustart_nicht_leer(tmp_path: Path):
    beiseite = tmp_path / "zustand.json.beschaedigt-20261221-160509"
    beiseite.write_text("kaputt", "utf-8")
    a = Ablage(tmp_path / "zustand.json")
    with pytest.raises(AblageFehler, match="^Die Datenablage ist beschädigt und wurde beiseitegelegt.$"):
        a.laden()
    with pytest.raises(AblageFehler):
        a.speichern()
    assert list(tmp_path.iterdir()) == [beiseite]


def test_gueltige_datei_laedt_neben_beiseitegelegter(tmp_path: Path):
    (tmp_path / "zustand.json.beschaedigt-20261221-160509").write_text("kaputt", "utf-8")
    (tmp_path / "zustand.json").write_text(json.dumps(_daten()), "utf-8")
    a = Ablage(tmp_path / "zustand.json")
    a.laden()
    a.speichern()
    assert list(a.funde["radhaus"]) == ["a"]


def test_wegraeumen_erlaubt_den_neuanfang(tmp_path: Path):
    datei = tmp_path / "zustand.json"
    datei.write_text("kaputt", "utf-8")
    a = Ablage(datei)
    with pytest.raises(AblageFehler):
        a.laden()
    next(tmp_path.iterdir()).unlink()
    a.laden()                                        # ohne Neustart des Dienstes
    a.speichern()
    assert a.funde == {} and list(tmp_path.iterdir()) == [datei]


def test_nach_reparatur_geht_es_weiter(tmp_path: Path):
    datei = tmp_path / "zustand.json"
    datei.write_text("kaputt", "utf-8")
    a = Ablage(datei)
    with pytest.raises(AblageFehler):
        a.laden()
    datei.write_text(json.dumps(_daten()), "utf-8")
    a.laden()
    a.speichern()
    assert list(a.funde["radhaus"]) == ["a"]


def test_unlesbar_ist_nicht_beschaedigt(tmp_path: Path):
    datei = tmp_path / "zustand.json"
    datei.mkdir()                                    # Lesen scheitert, ohne dass der Inhalt falsch waere
    a = Ablage(datei)
    with pytest.raises(AblageFehler, match="nicht lesbar"):
        a.laden()
    with pytest.raises(AblageFehler):
        a.speichern()
    assert list(tmp_path.iterdir()) == [datei]

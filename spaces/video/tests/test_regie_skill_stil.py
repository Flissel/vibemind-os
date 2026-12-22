"""Skill-Ablage, Grenzen aus der Werkbank und die Pruefung von stil.json.

Kein Modell, kein Netz: geprueft werden nur Dateien und reine Funktionen.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from spaces.marketing.claw import video_slides, video_texte
from spaces.video.regie.skills import ablage, grenzen, stil

MUSTER = Path(__file__).resolve().parents[1] / "regie" / "skills" / "muster" / "muster-erklaer" / "stil.json"


def _muster() -> dict[str, Any]:
    return json.loads(MUSTER.read_text(encoding="utf-8-sig"))


def test_ablage_aus_umgebung(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    assert ablage.ablage() is None
    monkeypatch.setenv(ablage.ABLAGE_VAR, "")
    assert ablage.ablage() is None
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    assert ablage.ablage() == tmp_path
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path / "fehlt"))
    assert ablage.ablage() is None
    datei = tmp_path / "datei.txt"
    datei.write_text("x", encoding="utf-8")
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(datei))
    assert ablage.ablage() is None


def test_ablage_unterordner(tmp_path: Path) -> None:
    assert ablage.ABLAGE_VAR == "VIDEO_SKILL_ABLAGE"
    assert ablage.skills_ordner(tmp_path) == tmp_path / "skills"
    assert ablage.katalog_ordner(tmp_path) == tmp_path / "katalog"
    assert ablage.eingang_ordner(tmp_path) == tmp_path / "eingang"
    assert ablage.zuordnung_datei(tmp_path) == tmp_path / "zuordnung.json"
    assert ablage.bildpruefung_ordner(tmp_path) == tmp_path / "bildpruefung"


def test_grenzen_folgen_der_werkbank() -> None:
    assert grenzen.VORLAGEN == ("titel", "stichpunkte", "zahl", "zitat", "vergleich", "agenda", "code", "ausgaenge",
                                "bildschirm")
    assert set(video_slides.VORLAGEN) == set(grenzen.VORLAGEN) | set(video_slides.VOLLBILD_VORLAGEN)
    assert not set(grenzen.VORLAGEN) & set(video_slides.VOLLBILD_VORLAGEN)
    assert grenzen.BILDARTEN == video_texte.BILDARTEN
    assert grenzen.UEBERGAENGE == video_texte.UEBERGAENGE
    assert (grenzen.SZENEN_MIN, grenzen.SZENEN_MAX) == (8, 15)
    assert (grenzen.WOERTER_MIN, grenzen.WOERTER_MAX) == (35, 110)
    assert grenzen.WOERTER_JE_MINUTE == 150
    assert grenzen.VIELFALT_VORLAGEN == 4
    assert grenzen.woerter_fuer(grenzen.DAUER_MIN_S) == 35
    assert grenzen.woerter_fuer(grenzen.DAUER_MAX_S) == 110
    assert grenzen.woerter_fuer(36) == 90
    assert grenzen.runden(87.5) == 88
    assert grenzen.runden(2.5) == 3


def test_grenzen_muster() -> None:
    assert grenzen.NAME.fullmatch("muster-erklaer")
    assert not grenzen.NAME.fullmatch("Muster")
    assert grenzen.ROLLE.fullmatch("stufe")
    assert not grenzen.ROLLE.fullmatch("s")
    assert grenzen.MANDANT.fullmatch("musterfirma")
    assert "freigegeben" in grenzen.STAENDE and grenzen.FORMAT_STUFE_1 in grenzen.FORMATE


@pytest.mark.parametrize("kuerzel, passt", [
    ("erklaer-001", True),
    ("reel-012", True),
    ("podcast-999", True),
    ("001-erklaervideo", False),
    ("erklaer-1", False),
    ("erklaer-0001", False),
    ("erklaervideo-001", False),
])
def test_kuerzel_form(kuerzel: str, passt: bool) -> None:
    assert bool(grenzen.KUERZEL.fullmatch(kuerzel)) is passt


def test_kuerzel_vorsatz_je_format() -> None:
    assert set(grenzen.KUERZEL_VORSATZ) == set(grenzen.FORMATE)
    for vorsatz in grenzen.KUERZEL_VORSATZ.values():
        assert grenzen.KUERZEL.fullmatch(f"{vorsatz}-001")


def test_schema_enums_wie_grenzen() -> None:
    schema = stil.stil_schema()
    platz = schema["$defs"]["platz"]["properties"]
    assert platz["folien"]["items"]["enum"] == list(grenzen.VORLAGEN)
    assert platz["bildart"]["enum"] == list(grenzen.BILDARTEN)
    assert platz["uebergang"]["enum"] == list(grenzen.UEBERGAENGE)
    assert schema["properties"]["format"]["enum"] == list(grenzen.FORMATE)
    assert schema["$defs"]["herkunft"]["enum"] == list(grenzen.HERKUENFTE)
    assert schema["$defs"]["rolle"]["pattern"] == f"^{grenzen.ROLLE.pattern}$"


def test_muster_stil_besteht() -> None:
    assert stil.stil_pruefen(_muster()) == []


def test_wert_ohne_herkunft_faellt_durch() -> None:
    muster = _muster()
    muster["tempo"]["woerter_je_minute"] = {"wert": 150}
    fehler = stil.stil_pruefen(muster)
    assert len(fehler) == 1 and "herkunft" in fehler[0]
    assert fehler[0].startswith("stil.json ")


def test_unbekannte_herkunft_faellt_durch() -> None:
    muster = _muster()
    muster["ton"]["anrede"]["herkunft"] = "geraten"
    fehler = stil.stil_pruefen(muster)
    assert fehler and any("geraten" in satz for satz in fehler)


def test_reel_ist_in_stufe_1_nicht_gebaut() -> None:
    muster = _muster()
    muster["format"] = "reel"
    fehler = stil.stil_pruefen(muster)
    assert any("Stufe 1" in satz and satz.startswith("stil.json:") for satz in fehler)


def test_unbekannte_schrift() -> None:
    muster = _muster()
    muster["aussehen"]["schrift_text"]["wert"] = "comic"
    fehler = stil.stil_pruefen(muster)
    assert any("Schrift" in satz and "comic" in satz for satz in fehler)


def _szenen(m: dict[str, Any]) -> list[dict[str, Any]]:
    return m["bauplan"]["szenen"]


def _wortspanne_verkehrt(m: dict[str, Any]) -> None:
    _szenen(m)[0]["woerter"] = {"min": 70, "max": 50}


def _wortspanne_zu_klein(m: dict[str, Any]) -> None:
    _szenen(m)[0]["woerter"] = {"min": 35, "max": 40}


def _eine_folie_doppelt(m: dict[str, Any]) -> None:
    _szenen(m)[0]["folien"] = ["titel", "titel"]


def _nachbar_gleich(m: dict[str, Any]) -> None:
    _szenen(m)[1]["folien"] = list(_szenen(m)[0]["folien"])


def _zu_wenig_vielfalt(m: dict[str, Any]) -> None:
    for i, platz in enumerate(_szenen(m)):
        platz["folien"] = ["titel", "zahl"] if i % 2 == 0 else ["zahl", "titel"]


def _ziel_weit_weg(m: dict[str, Any]) -> None:
    m["bauplan"]["ziel_s"] = 200


def _clip_ohne_titel(m: dict[str, Any]) -> None:
    _szenen(m)[2]["bildart"] = "clip"


def _ausgaenge_vorne(m: dict[str, Any]) -> None:
    _szenen(m)[0]["folien"] = ["titel", "ausgaenge"]


def _wiederholbar_fehlt(m: dict[str, Any]) -> None:
    m["bauplan"]["wiederholbar"] = ["stufe", "pause"]


def _sieben_plaetze(m: dict[str, Any]) -> None:
    m["bauplan"]["szenen"] = _szenen(m)[:7]


@pytest.mark.parametrize("aenderung, satzteil", [
    (_wortspanne_verkehrt, "Bauplan Szene 1: Wortspanne"),
    (_wortspanne_zu_klein, "passt nicht zur Dauer"),
    (_eine_folie_doppelt, "zwei verschiedene"),
    (_nachbar_gleich, "Bauplan Szene 2: dieselbe Folienfolge wie Szene 1"),
    (_zu_wenig_vielfalt, "vier verschiedene"),
    (_ziel_weit_weg, "Ziel-Länge"),
    (_clip_ohne_titel, "Bauplan Szene 3: bildart clip"),
    (_ausgaenge_vorne, "ausgaenge"),
    (_wiederholbar_fehlt, "wiederholbar"),
    (_sieben_plaetze, "stil.json $.bauplan.szenen:"),
])
def test_bauplan_regeln(aenderung: Callable[[dict[str, Any]], None], satzteil: str) -> None:
    muster = _muster()
    assert stil.stil_pruefen(muster) == []
    aenderung(muster)
    fehler = stil.stil_pruefen(muster)
    assert any(satzteil in satz for satz in fehler), fehler
    assert all(len(satz) <= 300 for satz in fehler), fehler


def _szene_s_verkehrt(m: dict[str, Any]) -> None:
    m["tempo"]["szene_s"]["min"]["wert"] = 40


def _anteile_zu_gross(m: dict[str, Any]) -> None:
    m["aufbau"]["abschnitte"]["wert"][0]["anteil"] = 0.5


def _stelle_ohne_platz(m: dict[str, Any]) -> None:
    m["bewegtbild"]["stellen"]["wert"][0]["rolle"] = "abspann"


@pytest.mark.parametrize("aenderung, satzteil", [
    (_szene_s_verkehrt, "tempo.szene_s"),
    (_anteile_zu_gross, "Anteile"),
    (_stelle_ohne_platz, "abspann"),
])
def test_stil_regeln(aenderung: Callable[[dict[str, Any]], None], satzteil: str) -> None:
    muster = _muster()
    aenderung(muster)
    fehler = stil.stil_pruefen(muster)
    assert any(satzteil in satz and satz.startswith("stil.json:") for satz in fehler), fehler


def test_leere_abschnitte_sind_erlaubt() -> None:
    muster = _muster()
    muster["aufbau"]["abschnitte"]["wert"] = []
    assert stil.stil_pruefen(muster) == []


def test_bauplan_pruefen_ignoriert_zusatzschluessel() -> None:
    bauplan = copy.deepcopy(_muster()["bauplan"])
    for nr, platz in enumerate(bauplan["szenen"], start=1):
        platz["nr"] = nr
    bauplan["skaliert"] = False
    assert stil.bauplan_pruefen(bauplan) == []


def test_falsche_szenenzahl_nennt_zahl_und_spanne() -> None:
    muster = _muster()
    _sieben_plaetze(muster)
    fehler = stil.stil_pruefen(muster)
    satz = next(s for s in fehler if s.startswith("stil.json $.bauplan.szenen:"))
    assert "7" in satz and "8" in satz and "15" in satz, satz
    assert "einstieg" not in satz and "avatar_gross" not in satz and "{" not in satz, satz


def test_zu_langer_text_nennt_laenge_und_grenze() -> None:
    muster = _muster()
    muster["fuehrt_zu"]["satz"] = "Musterfirma " * 25          # 300 Zeichen
    fehler = stil.stil_pruefen(muster)
    assert len(fehler) == 1, fehler
    assert fehler[0].startswith("stil.json $.fuehrt_zu.satz:")
    assert "300" in fehler[0] and "200" in fehler[0] and "Musterfirma" not in fehler[0], fehler[0]


def test_zu_langer_eintrag_nennt_laenge_und_grenze() -> None:
    muster = _muster()
    muster["nicht_uebertragbar"] = ["x" * 201]
    fehler = stil.stil_pruefen(muster)
    assert len(fehler) == 1 and "201" in fehler[0] and "200" in fehler[0] and "xxx" not in fehler[0], fehler


def _rolle_mit_umbruch(m: dict[str, Any]) -> None:
    _szenen(m)[3]["rolle"] = "stufe\n"


def _wiederholbar_mit_umbruch(m: dict[str, Any]) -> None:
    m["bauplan"]["wiederholbar"] = ["stufe\n"]


def _art_mit_umbruch(m: dict[str, Any]) -> None:
    m["fuehrt_zu"]["art"] = "produkt-erklaerung\n"


def _akzent_mit_umbruch(m: dict[str, Any]) -> None:
    m["aussehen"]["akzent"]["wert"] = "#4C8DFF\n"


@pytest.mark.parametrize("aenderung, pfad", [
    (_rolle_mit_umbruch, "$.bauplan.szenen[3].rolle"),
    (_wiederholbar_mit_umbruch, "$.bauplan.wiederholbar[0]"),
    (_art_mit_umbruch, "$.fuehrt_zu.art"),
    (_akzent_mit_umbruch, "$.aussehen.akzent.wert"),
])
def test_muster_gilt_fuer_den_ganzen_text(aenderung: Callable[[dict[str, Any]], None], pfad: str) -> None:
    muster = _muster()
    aenderung(muster)
    fehler = stil.stil_pruefen(muster)
    assert any(satz.startswith(f"stil.json: {pfad} ") for satz in fehler), fehler


@pytest.mark.parametrize("anteil, gut", [(0.48, True), (0.52, True), (0.47, False), (0.53, False)])
def test_anteile_an_der_grenze(anteil: float, gut: bool) -> None:
    muster = _muster()                      # Summe 0.5 + anteil: 0.98 und 1.02 liegen genau auf der Grenze
    muster["aufbau"]["abschnitte"]["wert"] = [{"name": "stufe", "anteil": 0.5}, {"name": "schluss", "anteil": anteil}]
    assert (stil.stil_pruefen(muster) == []) is gut


@pytest.mark.parametrize("dauer, gut", [(32, True), (33, False)])
def test_ziel_laenge_an_der_grenze(dauer: int, gut: bool) -> None:
    muster = _muster()
    muster["bauplan"]["ziel_s"] = 280                       # erlaubt 252 bis 308
    _szenen(muster)[0]["dauer_s"] = dauer                   # Summe 300 - 24 + dauer
    _szenen(muster)[0]["woerter"] = {"min": 70, "max": 90}
    fehler = stil.stil_pruefen(muster)
    assert (fehler == []) is gut, fehler
    if not gut:
        assert any("Ziel-Länge" in satz for satz in fehler), fehler


def test_stil_pruefen_wirft_nie() -> None:
    assert stil.stil_pruefen([])
    assert stil.stil_pruefen(None)
    assert stil.stil_pruefen({"version": 1})

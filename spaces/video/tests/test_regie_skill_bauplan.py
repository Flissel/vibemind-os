"""Deterministischer Bauplan eines Videos aus Auftrag und Skill; Szene gegen ihren Platz.

Kein Modell, kein Netz, keine Uhr: gerechnet wird nur mit dem Muster-Skill im Repository und Kopien in ``tmp_path``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bauplan import BauplanFehler, bauplan_fuer, bauplan_json, szene_passt
from spaces.video.regie.skills.skill import MUSTER_SKILL, skill_laden
from spaces.video.tests.regie_skill_hilfe import skill_kopieren

ROLLEN_MUSTER = ["einstieg", "einwand", "agenda"] + ["stufe"] * 5 + ["grenzen", "schluss"]


def _auftrag(minuten: object = None) -> Auftrag:
    return Auftrag(mandant="musterfirma", minuten=minuten)  # type: ignore[arg-type]


def _rollen(bauplan: dict) -> list[str]:
    return [platz["rolle"] for platz in bauplan["szenen"]]


def _summe(bauplan: dict) -> int:
    return sum(platz["dauer_s"] for platz in bauplan["szenen"])


def test_ohne_minuten_ist_es_der_bauplan_des_skills() -> None:
    skill = skill_laden(MUSTER_SKILL)
    plan = bauplan_fuer(_auftrag(), skill)
    assert plan["skill"] == "muster-erklaer"
    assert plan["format"] == "erklaervideo"
    assert plan["ziel_s"] == 300
    assert plan["skaliert"] is False
    assert plan["wiederholbar"] == ["stufe"]
    assert [platz["nr"] for platz in plan["szenen"]] == list(range(1, 11))
    assert _rollen(plan) == ROLLEN_MUSTER
    for platz, vorlage in zip(plan["szenen"], skill.stil["bauplan"]["szenen"], strict=True):
        assert {k: v for k, v in platz.items() if k != "nr"} == vorlage
        assert set(platz) == {"nr", "rolle", "bildart", "folien", "dauer_s", "woerter", "uebergang", "bewegtbild"}


def test_skill_bleibt_unveraendert() -> None:
    skill = skill_laden(MUSTER_SKILL)
    vorher = json.dumps(skill.stil, sort_keys=True)
    for minuten in (None, 4, 6):
        plan = bauplan_fuer(_auftrag(minuten), skill)
        plan["szenen"][0]["folien"].append("code")
        plan["wiederholbar"].append("andere")
    assert json.dumps(skill.stil, sort_keys=True) == vorher


@pytest.mark.parametrize("minuten", [None, 4, 6])
def test_zweimal_byte_gleich(minuten: object) -> None:
    s1 = skill_laden(MUSTER_SKILL)
    a = _auftrag(minuten)
    erst = bauplan_json(bauplan_fuer(a, s1))
    assert erst == bauplan_json(bauplan_fuer(a, skill_laden(MUSTER_SKILL)))
    assert erst == bauplan_json(bauplan_fuer(a, s1))
    assert "\n" not in erst and " " not in erst


def test_bauplan_json_feste_form() -> None:
    assert bauplan_json({"b": 1, "a": ["ü", 2]}) == '{"a":["ü",2],"b":1}'


def test_sechs_minuten() -> None:
    plan = bauplan_fuer(_auftrag(6), skill_laden(MUSTER_SKILL))
    assert len(plan["szenen"]) == 12
    assert _rollen(plan) == ["einstieg", "einwand", "agenda"] + ["stufe"] * 7 + ["grenzen", "schluss"]
    assert [platz["nr"] for platz in plan["szenen"]] == list(range(1, 13))
    assert _summe(plan) == 360
    assert plan["ziel_s"] == 360
    assert plan["szenen"][8]["folien"] == ["titel", "stichpunkte"]
    assert plan["szenen"][9]["folien"] == ["stichpunkte", "zahl"]
    assert plan["szenen"][0]["dauer_s"] == 23
    for platz in plan["szenen"]:
        if platz["rolle"] == "stufe":
            assert platz["dauer_s"] == 35
            assert platz["woerter"] == {"min": 77, "max": 98}
    assert plan["skaliert"] is True


def test_vier_minuten() -> None:
    plan = bauplan_fuer(_auftrag(4), skill_laden(MUSTER_SKILL))
    assert len(plan["szenen"]) == 8
    assert _rollen(plan) == ["einstieg", "einwand", "agenda", "stufe", "stufe", "stufe", "grenzen", "schluss"]
    assert _summe(plan) == 239
    assert plan["ziel_s"] == 240
    for platz in plan["szenen"]:
        if platz["rolle"] == "stufe":
            assert platz["dauer_s"] == 38
            assert platz["woerter"] == {"min": 84, "max": 106}
    assert plan["skaliert"] is True


def test_fuenf_minuten_ist_unskaliert() -> None:
    skill = skill_laden(MUSTER_SKILL)
    assert bauplan_json(bauplan_fuer(_auftrag(5), skill)) == bauplan_json(bauplan_fuer(_auftrag(), skill))


def test_ohne_wiederholbar_nur_dauer(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "ohne-wiederholung")
    stil_datei = ordner / "stil.json"
    stil = json.loads(stil_datei.read_text(encoding="utf-8-sig"))
    stil["bauplan"]["wiederholbar"] = []
    stil_datei.write_text(json.dumps(stil, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    plan = bauplan_fuer(_auftrag(5.5), skill_laden(ordner))
    assert len(plan["szenen"]) == 10
    assert _rollen(plan) == ROLLEN_MUSTER
    assert _summe(plan) == 331
    assert plan["ziel_s"] == 330
    assert plan["wiederholbar"] == []
    assert plan["skaliert"] is True


def test_fuenfeinhalb_minuten_rundet_halb_nach_oben() -> None:
    plan = bauplan_fuer(_auftrag(5.5), skill_laden(MUSTER_SKILL))
    assert len(plan["szenen"]) == 11
    assert plan["szenen"][9]["rolle"] == "grenzen"
    assert plan["szenen"][9]["dauer_s"] == 28        # 28 * 330 / 336 = 27,5 genau
    assert _summe(plan) == 330


def _folien_setzen(tmp_path: Path, name: str, folien: dict[int, list[str]]) -> Path:
    ordner = skill_kopieren(tmp_path, name)
    stil_datei = ordner / "stil.json"
    stil = json.loads(stil_datei.read_text(encoding="utf-8-sig"))
    for index, liste in folien.items():
        stil["bauplan"]["szenen"][index]["folien"] = liste
    stil_datei.write_text(json.dumps(stil, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return ordner


def test_kopie_gleich_dem_nachbarn_wird_gedreht(tmp_path: Path) -> None:
    ordner = _folien_setzen(tmp_path, "drehen", {7: ["titel", "stichpunkte"]})
    plan = bauplan_fuer(_auftrag(5.5), skill_laden(ordner))
    assert plan["szenen"][7]["folien"] == ["titel", "stichpunkte"]
    assert plan["szenen"][8]["folien"] == ["stichpunkte", "titel"]
    assert plan["szenen"][8]["rolle"] == "stufe"


def test_ohne_passende_drehung_wird_abgelehnt(tmp_path: Path) -> None:
    ordner = _folien_setzen(tmp_path, "nicht-drehbar", {7: ["titel", "stichpunkte"], 8: ["stichpunkte", "titel"]})
    with pytest.raises(BauplanFehler, match="330 Sekunden bringen: Bauplan Szene 9: dieselbe Folienfolge"):
        bauplan_fuer(_auftrag(5.5), skill_laden(ordner))


@pytest.mark.parametrize("minuten", [0, -1, float("nan"), float("inf"), "7,5", True])
def test_ungueltige_minuten(minuten: object) -> None:
    with pytest.raises(BauplanFehler, match="Minuten"):
        bauplan_fuer(_auftrag(minuten), skill_laden(MUSTER_SKILL))


def test_anderes_format_ist_fehler() -> None:
    auftrag = Auftrag(mandant="musterfirma", format="reel")
    with pytest.raises(BauplanFehler, match="Format"):
        bauplan_fuer(auftrag, skill_laden(MUSTER_SKILL))


def test_zu_lang_wird_abgelehnt() -> None:
    with pytest.raises(BauplanFehler, match="1200 Sekunden") as fehler:
        bauplan_fuer(_auftrag(20), skill_laden(MUSTER_SKILL))
    assert "Bauplan: die Szenen dauern zusammen" in str(fehler.value)


def test_von_hand_gebauter_skill_wird_geprueft() -> None:
    skill = skill_laden(MUSTER_SKILL)
    stil = json.loads(json.dumps(skill.stil))
    stil["bauplan"]["szenen"][0]["rolle"] = "einstieg\n"
    falsch = type(skill)(name=skill.name, ordner=skill.ordner, anleitung=skill.anleitung, stil=stil,
                         stilblatt=skill.stilblatt, herkunft=skill.herkunft)
    with pytest.raises(BauplanFehler, match="stil.json"):
        bauplan_fuer(_auftrag(), falsch)


# --- Szene gegen Platz ------------------------------------------------------------------------


def _platz() -> dict:
    return bauplan_fuer(_auftrag(), skill_laden(MUSTER_SKILL))["szenen"][0]


def _szene(**anders: object) -> dict:
    szene: dict = {
        "nr": 1,
        "bildart": "avatar_gross",
        "bild": {"schritte": [{"vorlage": "titel"}, {"vorlage": "zahl"}]},
        "sprechtext": " ".join(["Wort"] * 60),
        "uebergang": "schnitt",
    }
    szene.update(anders)
    return szene


def test_szene_passt() -> None:
    platz = _platz()
    assert szene_passt(_szene(), platz) == []
    faelle = {
        "Folienfolge": _szene(bild={"schritte": [{"vorlage": "zahl"}, {"vorlage": "titel"}]}),
        "Wörter": _szene(sprechtext=" ".join(["Wort"] * 30)),
        "Bildart": _szene(bildart="slide"),
        "Übergang": _szene(uebergang="blende"),
        "Szene": _szene(nr=2),
    }
    for stichwort, szene in faelle.items():
        saetze = szene_passt(szene, platz)
        assert len(saetze) == 1, (stichwort, saetze)
        assert stichwort in saetze[0], (stichwort, saetze)


def test_szene_passt_nimmt_muell_ohne_absturz() -> None:
    platz = _platz()
    saetze = szene_passt({"nr": True, "bild": "kein Plan", "sprechtext": 7}, platz)
    assert len(saetze) == 5
    assert szene_passt("keine Szene", platz)  # type: ignore[arg-type]

"""Zuordnung eines Skills zum Auftrag, Wahl des Aussehens und Liste der freigegebenen Skills.

Kein Modell, kein Netz: die Ablage liegt in ``tmp_path``, Skills kommen per ``skill_kopieren``.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from spaces.video.regie.skills import ablage
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.skill import skill_laden, skill_pruefen
from spaces.video.regie.skills.zuordnung import (
    MELDE_MAX,
    Aussehen,
    Zuordnung,
    ZuordnungFehler,
    aussehen_waehlen,
    freigegebene_skills,
    ist_probe,
    nicht_nutzbar,
    stand_hindernis,
    zuordnen,
    zuordnung_lesen,
)
from spaces.video.tests.regie_skill_hilfe import bild_bestanden, freigabe_eintragen, skill_kopieren

FREI = "freigegeben"


def _zuordnung_schreiben(wurzel: Path, daten: object) -> None:
    text = daten if isinstance(daten, str) else json.dumps(daten, ensure_ascii=False)
    ablage.zuordnung_datei(wurzel).write_text(text, encoding="utf-8", newline="\n")


# --- Reihenfolge -----------------------------------------------------------------------------


def test_reihenfolge(tmp_path: Path) -> None:
    for name in ("s-eins", "s-zwei", "s-vier", "s-fuenf"):
        skill_kopieren(tmp_path, name, mandant="firma-a", stand=FREI)
    skill_kopieren(tmp_path, "s-drei", mandant="firma-a", stand=FREI, art="art-drei")
    _zuordnung_schreiben(tmp_path, {
        "version": 1,
        "muster": [{"muster": "*produkt*", "skill": "s-vier", "mandanten": ["firma-a"]}],
        "standard": {"firma-a": {"erklaervideo": "s-fuenf"}},
    })
    voll = dict(mandant="firma-a", skill="s-eins", konzept_skill="s-zwei", konzept_art="art-drei",
                konzept_name="Unser Produkt")
    erwartet = [("skill", "s-eins", 1), ("konzept_skill", "s-zwei", 2), ("konzept_art", "s-drei", 3),
                ("konzept_name", "s-vier", 4), (None, "s-fuenf", 5)]
    for feld, name, stufe in erwartet:
        z = zuordnen(Auftrag(**voll), wurzel=tmp_path, marke={})
        assert isinstance(z, Zuordnung)
        assert (z.skill.name if z.skill else None, z.stufe) == (name, stufe), z
        assert z.grund
        if feld == "konzept_name":
            voll[feld] = "etwas anderes"
        elif feld is not None:
            voll[feld] = None


def test_ohne_alles_keiner(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "da", mandant="firma-a", stand=FREI)
    assert zuordnen(Auftrag(mandant="firma-a"), wurzel=tmp_path, marke={}) == Zuordnung(None, 6, "kein Skill")


def test_ohne_ablage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    z = zuordnen(Auftrag(mandant="firma-a", skill="irgendein"))
    assert z == Zuordnung(None, 6, "keine Ablage")


def test_ablage_aus_der_umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(tmp_path, "aus-umgebung", mandant="firma-a", stand=FREI)
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    z = zuordnen(Auftrag(mandant="firma-a", skill="aus-umgebung"), marke={})
    assert (z.skill.name, z.stufe) == ("aus-umgebung", 1)


def test_leerer_mandant(tmp_path: Path) -> None:
    for mandant in ("", "   "):
        with pytest.raises(ZuordnungFehler, match="Ohne Mandant gilt kein Skill."):
            zuordnen(Auftrag(mandant=mandant), wurzel=tmp_path, marke={})


# --- Mandantengrenze -------------------------------------------------------------------------


def test_mandantengrenze_genannt(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    for auftrag in (Auftrag(mandant="firma-a", skill="b-skill"),
                    Auftrag(mandant=" Firma-A ", skill="b-skill"),
                    Auftrag(mandant="firma-a", konzept_skill="b-skill")):
        with pytest.raises(ZuordnungFehler) as fehler:
            zuordnen(auftrag, wurzel=tmp_path, marke={})
        assert "b-skill" in str(fehler.value) and "Mandant" in str(fehler.value)
        assert "firma-b" not in str(fehler.value)      # der fremde Mandant wird nicht genannt
    # die eigene Marke darf ihn nutzen
    assert zuordnen(Auftrag(mandant="firma-b", skill="b-skill"), wurzel=tmp_path, marke={}).skill.name == "b-skill"


@pytest.mark.parametrize("name", ["B-Skill", " b-skill", "b-skill ", "../skills/b-skill", "skills/b-skill", "standard"])
def test_genannter_name_ohne_tricks(tmp_path: Path, name: str) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    with pytest.raises(ZuordnungFehler):
        zuordnen(Auftrag(mandant="firma-b", skill=name), wurzel=tmp_path, marke={})


def test_mandantengrenze_art(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI, art="art-x")
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="art-x"), wurzel=tmp_path, marke={})
    assert z == Zuordnung(None, 6, "kein Skill")


def test_mandantengrenze_muster(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    for mandanten in (["firma-a"], [" Firma-A "]):
        _zuordnung_schreiben(tmp_path, {"version": 1,
                                        "muster": [{"muster": "*", "skill": "b-skill", "mandanten": mandanten}]})
        with pytest.raises(ZuordnungFehler) as fehler:
            zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={})
        assert "b-skill" in str(fehler.value) and "firma-b" not in str(fehler.value)
    # ein Muster nur fuer firma-b gilt fuer firma-a nicht
    _zuordnung_schreiben(tmp_path, {"version": 1,
                                    "muster": [{"muster": "*", "skill": "b-skill", "mandanten": ["firma-b"]}]})
    assert zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path,
                    marke={}) == Zuordnung(None, 6, "kein Skill")


def test_mandantengrenze_standard(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    for schluessel in ("firma-a", " FIRMA-A"):
        _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {schluessel: {"erklaervideo": "b-skill"}}})
        z = zuordnen(Auftrag(mandant="Firma-a"), wurzel=tmp_path, marke={})
        assert z.skill is None and z.stufe == 6
        assert z.grund.startswith("Standard-Skill b-skill nicht nutzbar: "), z.grund
        assert "firma-b" not in z.grund
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {"firma-b": {"erklaervideo": "b-skill"}}})
    assert zuordnen(Auftrag(mandant="firma-a"), wurzel=tmp_path, marke={}) == Zuordnung(None, 6, "kein Skill")


def test_mandantengrenze_foliensatz(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    a = skill_laden(skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI))
    z = Zuordnung(a, 1, "Auftrag")
    for auftrag, marke in ((Auftrag(mandant="firma-a", foliensatz="b-skill"), None),
                           (Auftrag(mandant=" FIRMA-A "), "b-skill")):
        aussehen = aussehen_waehlen(auftrag, z, foliensatz_marke=marke, wurzel=tmp_path, marke={})
        skill, hinweise = aussehen.skill, aussehen.hinweise
        assert skill is not None and skill.name == "a-skill"
        assert len(hinweise) == 1 and hinweise[0].startswith("Foliensatz b-skill nicht vorgegeben: "), hinweise
        assert "firma-b" not in hinweise[0]


def test_zuordnung_mandant_doppelt_ist_fehler(tmp_path: Path) -> None:
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {"firma-a": {"erklaervideo": "x"},
                                                               "Firma-A": {"erklaervideo": "y"}}})
    with pytest.raises(ZuordnungFehler, match="firma-a"):
        zuordnung_lesen(tmp_path)


def test_mandant_ohne_gross_klein(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI)
    z = zuordnen(Auftrag(mandant="Firma-A ", skill="a-skill"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("a-skill", 1)


def test_allgemein_gilt_fuer_alle(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "fuer-alle", mandant="allgemein", stand=FREI)
    for mandant in ("firma-a", "firma-b"):
        z = zuordnen(Auftrag(mandant=mandant, skill="fuer-alle"), wurzel=tmp_path, marke={})
        assert z.skill.name == "fuer-alle"


# --- Stand, Art, Muster, Pruefung, Format ----------------------------------------------------


def test_entwurf_nur_mit_schalter(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "roh", mandant="firma-a")
    auftrag = Auftrag(mandant="firma-a", skill="roh")
    with pytest.raises(ZuordnungFehler, match="Entwurf"):
        zuordnen(auftrag, wurzel=tmp_path, marke={})
    assert zuordnen(auftrag, wurzel=tmp_path, marke={}, auch_entwurf=True).skill.name == "roh"


def test_art_eigener_mandant_vor_allgemein(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "a-allgemein", mandant="allgemein", stand=FREI, art="art-x")
    skill_kopieren(tmp_path, "z-eigen", mandant="firma-a", stand=FREI, art="art-x")
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="art-x"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("z-eigen", 3)
    z = zuordnen(Auftrag(mandant="firma-c", konzept_art="art-x"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("a-allgemein", 3)


def test_art_zwei_treffer_ist_fehler(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "zwei-b", mandant="firma-a", stand=FREI, art="art-x")
    skill_kopieren(tmp_path, "zwei-a", mandant="firma-a", stand=FREI, art="art-x")
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnen(Auftrag(mandant="firma-a", konzept_art="art-x"), wurzel=tmp_path, marke={})
    satz = str(fehler.value)
    assert "zwei-a" in satz and "zwei-b" in satz and satz.index("zwei-a") < satz.index("zwei-b"), satz


def test_art_entwurf_zaehlt_nicht(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "art-frei", mandant="firma-a", stand=FREI, art="art-x")
    skill_kopieren(tmp_path, "art-roh", mandant="firma-a", art="art-x")
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="art-x"), wurzel=tmp_path, marke={})
    assert z.skill.name == "art-frei"


def test_art_ohne_treffer_faellt_weiter(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "muster-a", mandant="firma-a", stand=FREI)
    _zuordnung_schreiben(tmp_path, {"version": 1,
                                    "muster": [{"muster": "*produkt*", "skill": "muster-a", "mandanten": ["firma-a"]}]})
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="art-gibt-es-nicht", konzept_name="Das PRODUKT"),
                 wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("muster-a", 4)


def test_muster_erstes_gilt(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "zuerst", mandant="firma-a", stand=FREI)
    skill_kopieren(tmp_path, "danach", mandant="firma-a", stand=FREI)
    _zuordnung_schreiben(tmp_path, {"version": 1, "muster": [
        {"muster": "*", "skill": "zuerst", "mandanten": ["firma-a"]},
        {"muster": "*", "skill": "danach", "mandanten": ["firma-a"]},
    ]})
    assert zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={}).skill.name == "zuerst"


def test_muster_ohne_mandanten_gilt_fuer_niemand(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "niemand", mandant="firma-a", stand=FREI)
    for eintrag in ({"muster": "*", "skill": "niemand"}, {"muster": "*", "skill": "niemand", "mandanten": []}):
        _zuordnung_schreiben(tmp_path, {"version": 1, "muster": [eintrag]})
        z = zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={})
        assert z == Zuordnung(None, 6, "kein Skill")


def test_muster_genannter_fehlt_ist_fehler(tmp_path: Path) -> None:
    eintrag = {"muster": "*", "skill": "weg", "mandanten": ["firma-a"]}
    _zuordnung_schreiben(tmp_path, {"version": 1, "muster": [eintrag]})
    with pytest.raises(ZuordnungFehler, match="weg"):
        zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={})


def test_genannter_skill_fehlt(tmp_path: Path) -> None:
    with pytest.raises(ZuordnungFehler, match="weg"):
        zuordnen(Auftrag(mandant="firma-a", skill="weg"), wurzel=tmp_path, marke={})


def test_genannter_skill_faellt_durch_pruefung(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "kaputt", mandant="firma-a", stand=FREI)
    (ordner / "stilblatt.css").write_text("kein stilblatt {", encoding="utf-8")
    erster = skill_pruefen(ordner)[0]
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnen(Auftrag(mandant="firma-a", skill="kaputt"), wurzel=tmp_path, marke={})
    assert "kaputt" in str(fehler.value) and erster in str(fehler.value), str(fehler.value)


def test_anderes_format_ist_fehler(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "erklaer-a", mandant="firma-a", stand=FREI)
    with pytest.raises(ZuordnungFehler, match="Format"):
        zuordnen(Auftrag(mandant="firma-a", format="reel", skill="erklaer-a"), wurzel=tmp_path, marke={})


def test_standard_nicht_nutzbar_ist_nicht_vorgegeben(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "std-roh", mandant="firma-a")
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {"firma-a": {"erklaervideo": "std-roh"}}})
    z = zuordnen(Auftrag(mandant="firma-a"), wurzel=tmp_path, marke={})
    assert z.skill is None and z.stufe == 6
    assert z.grund.startswith("Standard-Skill std-roh nicht nutzbar: ") and "Entwurf" in z.grund, z.grund
    # fehlt er ganz, gilt dasselbe
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {"firma-a": {"erklaervideo": "weg"}}})
    z = zuordnen(Auftrag(mandant="firma-a"), wurzel=tmp_path, marke={})
    assert z.skill is None and z.stufe == 6 and z.grund.startswith("Standard-Skill weg nicht nutzbar: ")


def test_standard_aus_dem_setup_ersetzt_die_datei(tmp_path: Path) -> None:
    """``standard`` (der Skill aus dem Setup der Marke) gilt in Stufe 5 statt des Eintrags in ``zuordnung.json``."""
    for name in ("aus-datei", "aus-setup", "genannt"):
        skill_kopieren(tmp_path, name, mandant="firma-a", stand=FREI)
    skill_kopieren(tmp_path, "setup-roh", mandant="firma-a")
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {"firma-a": {"erklaervideo": "aus-datei"}}})
    auftrag = Auftrag(mandant="firma-a")

    z = zuordnen(auftrag, wurzel=tmp_path, marke={}, standard="aus-setup")
    assert z.skill is not None and (z.skill.name, z.stufe) == ("aus-setup", 5) and "aus-setup" in z.grund

    # nicht nutzbar: Stufe 6 mit dem Satz, nie still der Eintrag der Datei
    z = zuordnen(auftrag, wurzel=tmp_path, marke={}, standard="setup-roh")
    assert z.skill is None and z.stufe == 6
    assert z.grund == "Standard-Skill setup-roh nicht nutzbar: Skill setup-roh ist ein Entwurf, nicht freigegeben."

    # None: wie bisher der Eintrag der Datei
    z = zuordnen(auftrag, wurzel=tmp_path, marke={}, standard=None)
    assert z.skill is not None and (z.skill.name, z.stufe) == ("aus-datei", 5)

    # ein genannter Skill geht weiter vor
    z = zuordnen(dataclasses.replace(auftrag, skill="genannt"), wurzel=tmp_path, marke={}, standard="aus-setup")
    assert z.skill is not None and (z.skill.name, z.stufe) == ("genannt", 1)


# --- zuordnung.json --------------------------------------------------------------------------


def test_zuordnung_fehlt_ist_leer(tmp_path: Path) -> None:
    assert zuordnung_lesen(tmp_path) == {"version": 1, "muster": [], "standard": {}}


def test_zuordnung_mit_bom(tmp_path: Path) -> None:
    daten = {"version": 1, "muster": [{"muster": "*a*", "skill": "s", "mandanten": ["Firma-A"]}],
             "standard": {"firma-a": {"erklaervideo": "s"}}}
    ablage.zuordnung_datei(tmp_path).write_bytes(b"\xef\xbb\xbf" + json.dumps(daten).encode("utf-8"))
    gelesen = zuordnung_lesen(tmp_path)
    assert gelesen["muster"] == [{"muster": "*a*", "skill": "s", "mandanten": ["firma-a"]}]
    assert gelesen["standard"] == {"firma-a": {"erklaervideo": "s"}}


@pytest.mark.parametrize("inhalt", [
    "{",
    "[]",
    '{"version": 2}',
    '{"muster": []}',
    '{"version": 1, "standart": {}}',
    '{"version": 1, "muster": {}}',
    '{"version": 1, "muster": [{"muster": "*", "skill": 1, "mandanten": ["firma-a"]}]}',
    '{"version": 1, "muster": [{"muster": "", "skill": "s", "mandanten": ["firma-a"]}]}',
    '{"version": 1, "muster": [{"muster": "*", "skill": "s", "mandanten": "firma-a"}]}',
    '{"version": 1, "muster": [{"muster": "*", "skill": "s", "mandanten": ["Firma A"]}]}',
    '{"version": 1, "muster": [{"muster": "*", "skill": "s", "fuer": ["firma-a"]}]}',
    '{"version": 1, "standard": {"firma-a": {"film": "s"}}}',
    '{"version": 1, "standard": {"firma-a": "s"}}',
    '{"version": 1, "standard": {" ": {"erklaervideo": "s"}}}',
    '{"version": 1, "standard": {"firma-a": {"erklaervideo": NaN}}}',
])
def test_kaputte_zuordnungsdatei(tmp_path: Path, inhalt: str) -> None:
    _zuordnung_schreiben(tmp_path, inhalt)
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnung_lesen(tmp_path)
    assert str(fehler.value).startswith("zuordnung.json"), str(fehler.value)
    with pytest.raises(ZuordnungFehler):
        zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={})


# --- Aussehen --------------------------------------------------------------------------------


def test_aussehen_reihenfolge(tmp_path: Path) -> None:
    for name in ("auftrag-blatt", "marken-blatt", "zugeordnet"):
        skill_kopieren(tmp_path, name, mandant="firma-a", stand=FREI)
    zugeordnet = skill_laden(ablage.skills_ordner(tmp_path) / "zugeordnet")
    z = Zuordnung(zugeordnet, 1, "Auftrag")

    def wahl(foliensatz: str | None, marke: str | None, zuordnung: Zuordnung) -> tuple[str | None, list[str]]:
        aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz=foliensatz), zuordnung,
                                    foliensatz_marke=marke, wurzel=tmp_path, marke={})
        skill, hinweise = aussehen.skill, aussehen.hinweise
        return (skill.name if skill else None), hinweise

    assert wahl("auftrag-blatt", "marken-blatt", z) == ("auftrag-blatt", [])
    assert wahl(None, "marken-blatt", z) == ("marken-blatt", [])
    assert wahl(None, None, z) == ("zugeordnet", [])
    assert wahl(None, None, Zuordnung(None, 6, "kein Skill")) == (None, [])


def test_aussehen_hauswert_und_unbekannt(tmp_path: Path) -> None:
    zugeordnet = skill_laden(skill_kopieren(tmp_path, "zugeordnet", mandant="firma-a", stand=FREI))
    z = Zuordnung(zugeordnet, 5, "Standard")
    for hauswert in ("standard", "erklaer"):
        aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz=hauswert), z,
                                    foliensatz_marke=hauswert, wurzel=tmp_path, marke={})
        skill, hinweise = aussehen.skill, aussehen.hinweise
        assert (skill.name, hinweise) == ("zugeordnet", [])
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a"), z, foliensatz_marke="fehlt-x", wurzel=tmp_path,
                                marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill.name == "zugeordnet"
    assert len(hinweise) == 1 and hinweise[0].startswith("Foliensatz fehlt-x nicht vorgegeben"), hinweise


def test_aussehen_entwurf_und_format(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "blatt-roh", mandant="firma-a")
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="blatt-roh"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and len(hinweise) == 1 and "Entwurf" in hinweise[0]
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="blatt-roh"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke={}, auch_entwurf=True)
    skill = aussehen.skill
    assert skill.name == "blatt-roh"
    skill_kopieren(tmp_path, "blatt-frei", mandant="firma-a", stand=FREI)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", format="reel", foliensatz="blatt-frei"),
                                Zuordnung(None, 6, "x"), wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and len(hinweise) == 1 and "Format" in hinweise[0]


def test_aussehen_ohne_ablage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="irgendein"),
                                Zuordnung(None, 6, "keine Ablage"))
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and len(hinweise) == 1 and hinweise[0].startswith("Foliensatz irgendein nicht vorgegeben")


# --- Meldung der freigegebenen Skills --------------------------------------------------------


def test_freigegebene_skills_ohne_inhalte(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "frei-a", mandant="firma-a", stand=FREI)
    skill_kopieren(tmp_path, "roh-b", mandant="firma-a")
    liste = freigegebene_skills(tmp_path)
    assert len(liste) == 1
    eintrag = liste[0]
    assert set(eintrag) == {"name", "format", "fuehrt_zu", "mandant"}
    stil = json.loads((ordner / "stil.json").read_text(encoding="utf-8-sig"))
    assert eintrag == {"name": "frei-a", "format": "erklaervideo", "fuehrt_zu": stil["fuehrt_zu"]["satz"],
                       "mandant": "firma-a"}
    assert isinstance(eintrag["fuehrt_zu"], str) and len(eintrag["fuehrt_zu"]) <= 200


def test_freigegebene_skills_mandant_aus_der_freigabe(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "haus", mandant="allgemein", stand=FREI)
    ordner = skill_kopieren(tmp_path, "marke-a", mandant="firma-a", stand=FREI)
    # ein Modell schreibt SKILL.md: eine zusaetzliche Zeile mandant im Kopf aendert die Marke nicht
    skill_md = (ordner / "SKILL.md").read_text(encoding="utf-8")
    (ordner / "SKILL.md").write_text(skill_md.replace("\nname: ", "\nmandant: firma-b\nname: ", 1), encoding="utf-8")
    assert "mandant: firma-b" in (ordner / "SKILL.md").read_text(encoding="utf-8")
    assert skill_pruefen(ordner) == []
    bild_bestanden(ordner)            # SKILL.md ist eine andere Fassung: sie braucht ihre eigene Bildpruefung
    with pytest.raises(ZuordnungFehler, match="marke-a"):                     # und ihre eigene Freigabe
        freigegebene_skills(tmp_path)
    freigabe_eintragen(tmp_path, "marke-a", "firma-a")
    liste = freigegebene_skills(tmp_path)
    assert [(e["name"], e["mandant"]) for e in liste] == [("haus", "allgemein"), ("marke-a", "firma-a")]
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="firma-b")] == ["haus"]


def test_freigegebene_skills_mandant_in_stil_json_wird_abgelehnt(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "marke-a", mandant="firma-a", stand=FREI)
    stil = json.loads((ordner / "stil.json").read_text(encoding="utf-8-sig"))
    stil["mandant"] = "firma-b"
    (ordner / "stil.json").write_text(json.dumps(stil, ensure_ascii=False), encoding="utf-8")
    assert skill_pruefen(ordner), "stil.json mit Schluessel mandant muss die Pruefung nicht bestehen"
    with pytest.raises(ZuordnungFehler, match="Skill marke-a besteht die Prüfung nicht: "):
        freigegebene_skills(tmp_path)


def test_freigegebene_skills_sortiert_und_ohne_ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("c-frei", "a-frei", "b-frei"):
        skill_kopieren(tmp_path, name, mandant="allgemein", stand=FREI)
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["a-frei", "b-frei", "c-frei"]
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    with pytest.raises(ZuordnungFehler, match="Ohne Ablage"):
        freigegebene_skills()


def test_freigegebene_skills_obergrenze(tmp_path: Path) -> None:
    for i in range(MELDE_MAX):
        skill_kopieren(tmp_path, f"frei-{i:03d}", stand=FREI)
    assert len(freigegebene_skills(tmp_path)) == MELDE_MAX
    skill_kopieren(tmp_path, "frei-zuviel", stand=FREI)
    with pytest.raises(ZuordnungFehler, match="100"):
        freigegebene_skills(tmp_path)


# --- eine Stelle fuer "nutzbar" --------------------------------------------------------------


def test_nicht_nutzbar_eine_stelle(tmp_path: Path) -> None:
    s = skill_laden(skill_kopieren(tmp_path, "pruef", mandant="firma-a"))
    assert "Entwurf" in nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False,
                                      wurzel=tmp_path, marke={})
    assert nicht_nutzbar(s, mandant=" FIRMA-A", zielformat="erklaervideo", auch_entwurf=True, wurzel=tmp_path,
                         marke={}) is None
    assert "Mandant" in nicht_nutzbar(s, mandant="firma-b", zielformat="erklaervideo", auch_entwurf=True,
                                      wurzel=tmp_path, marke={})
    assert "Format" in nicht_nutzbar(s, mandant="firma-a", zielformat="reel", auch_entwurf=True, wurzel=tmp_path,
                                     marke={})


@pytest.mark.parametrize("mandant, zielformat", [(None, "erklaervideo"), ("", "erklaervideo"), ("  ", "erklaervideo"),
                                                 ("firma-a", None), ("firma-a", ""), ("ﬁrma-a", "erklaervideo")])
def test_nicht_nutzbar_verlangt_mandant_und_format(tmp_path: Path, mandant: object, zielformat: object) -> None:
    s = skill_laden(skill_kopieren(tmp_path, "pruef", mandant="firma-a", stand=FREI))
    with pytest.raises(ZuordnungFehler):
        nicht_nutzbar(s, mandant=mandant, zielformat=zielformat, auch_entwurf=True)  # type: ignore[arg-type]


def test_stand_hindernis_wird_zuerst_gefragt(tmp_path: Path) -> None:
    roh = skill_laden(skill_kopieren(tmp_path, "roh-b", mandant="firma-b"))
    assert "Entwurf" in stand_hindernis(roh, auch_entwurf=False, wurzel=tmp_path)
    assert stand_hindernis(roh, auch_entwurf=True, wurzel=tmp_path) is None
    # nicht_nutzbar nutzt dieselbe Stelle zuerst: ein fremder Entwurf scheitert schon am Stand
    assert nicht_nutzbar(roh, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=False, wurzel=tmp_path,
                         marke={}) == stand_hindernis(roh, auch_entwurf=False, wurzel=tmp_path)


# --- Fix-Runde 1: Doppelgaenger, Meldung je Mandant, uebergebene Ablage, Hinweise ------------


@pytest.mark.parametrize("mandant", ["ﬁrma-a", "FIRMA-A​", "firma-а"])
def test_mandant_nur_ascii_im_auftrag(tmp_path: Path, mandant: str) -> None:
    skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI)
    for auftrag in (Auftrag(mandant=mandant, skill="a-skill"), Auftrag(mandant=mandant)):
        with pytest.raises(ZuordnungFehler, match="ASCII"):
            zuordnen(auftrag, wurzel=tmp_path, marke={})
    with pytest.raises(ZuordnungFehler, match="ASCII"):
        aussehen_waehlen(Auftrag(mandant=mandant, foliensatz="a-skill"), Zuordnung(None, 6, "x"), wurzel=tmp_path,
                         marke={})


@pytest.mark.parametrize("daten", [
    {"version": 1, "muster": [{"muster": "*", "skill": "a-skill", "mandanten": ["ﬁrma-a"]}]},
    {"version": 1, "standard": {"ﬁrma-a": {"erklaervideo": "a-skill"}}},
])
def test_mandant_nur_ascii_in_zuordnungsdatei(tmp_path: Path, daten: dict) -> None:
    skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI)
    _zuordnung_schreiben(tmp_path, daten)
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnung_lesen(tmp_path)
    assert str(fehler.value).startswith("zuordnung.json") and "ASCII" in str(fehler.value)
    with pytest.raises(ZuordnungFehler):
        zuordnen(Auftrag(mandant="firma-a", konzept_name="x"), wurzel=tmp_path, marke={})


@pytest.mark.parametrize("marke", ["1marke", "0", "x" * 42])
def test_marke_in_zuordnungsdatei_nach_muster(tmp_path: Path, marke: str) -> None:
    for daten in ({"version": 1, "muster": [{"muster": "*", "skill": "a-skill", "mandanten": [marke]}]},
                  {"version": 1, "standard": {marke: {"erklaervideo": "a-skill"}}}):
        _zuordnung_schreiben(tmp_path, daten)
        with pytest.raises(ZuordnungFehler, match="erfüllt das Muster"):
            zuordnung_lesen(tmp_path)
    lang = "m" + "x" * 40
    _zuordnung_schreiben(tmp_path, {"version": 1, "standard": {lang: {"erklaervideo": "a-skill"}}})
    assert list(zuordnung_lesen(tmp_path)["standard"]) == [lang]


def test_freigegebene_skills_je_mandant(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI)
    skill_kopieren(tmp_path, "a-roh", mandant="firma-a")
    skill_kopieren(tmp_path, "b-skill", mandant="firma-b", stand=FREI)
    skill_kopieren(tmp_path, "g-skill", mandant="allgemein", stand=FREI)
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant=" Firma-A ")] == ["a-skill", "g-skill"]
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="firma-b")] == ["b-skill", "g-skill"]
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["a-skill", "b-skill", "g-skill"]
    assert [(e["name"], e["mandant"]) for e in freigegebene_skills(tmp_path, mandant="firma-a")] == \
        [("a-skill", "firma-a"), ("g-skill", "allgemein")]
    assert all(set(e) == {"name", "format", "fuehrt_zu", "mandant"} for e in freigegebene_skills(tmp_path))
    for falsch in ("ﬁrma-a", "", "  "):
        with pytest.raises(ZuordnungFehler):
            freigegebene_skills(tmp_path, mandant=falsch)


def test_uebergebene_ablage_muss_ordner_sein(tmp_path: Path) -> None:
    falsch = tmp_path / "vertippt"
    with pytest.raises(ZuordnungFehler, match="Ablage"):
        zuordnen(Auftrag(mandant="firma-a", skill="a-skill"), wurzel=falsch)
    with pytest.raises(ZuordnungFehler, match="Ablage"):
        aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="a-skill"), Zuordnung(None, 6, "x"), wurzel=falsch)
    with pytest.raises(ZuordnungFehler, match="Ablage"):
        freigegebene_skills(falsch)


def test_aussehen_zugeordneter_entwurf(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "roh", mandant="firma-a")
    auftrag = Auftrag(mandant="firma-a", skill="roh")
    z = zuordnen(auftrag, wurzel=tmp_path, marke={}, auch_entwurf=True)
    assert z.skill.name == "roh" and z.probelauf is True
    aussehen = aussehen_waehlen(auftrag, z, wurzel=tmp_path, marke={}, auch_entwurf=True)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert (skill.name, hinweise) == ("roh", ["Probelauf: Skill roh ist nicht freigegeben."])
    aussehen = aussehen_waehlen(auftrag, z, wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill is None and len(hinweise) == 1, hinweise
    assert hinweise[0].startswith("Zugeordneter Skill roh gibt das Aussehen nicht vor: ") and "Entwurf" in hinweise[0]


# --- Probe-Kennzeichen am Aussehen ------------------------------------------------------------


def test_entwurf_als_aussehen_zu_freigegebenem_skill_ist_probe(tmp_path: Path) -> None:
    frei = skill_laden(skill_kopieren(tmp_path, "frei", mandant="firma-a", stand=FREI))
    skill_kopieren(tmp_path, "roh", mandant="firma-a")                # Entwurf der Marke, Bildpruefung bestanden
    auftrag = Auftrag(mandant="firma-a", skill="frei", foliensatz="roh")
    z = zuordnen(auftrag, wurzel=tmp_path, marke={}, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == ("frei", False)              # die Zuordnung allein sieht nichts
    aussehen = aussehen_waehlen(auftrag, z, wurzel=tmp_path, marke={}, auch_entwurf=True)
    assert isinstance(aussehen, Aussehen)
    assert (aussehen.skill.name, aussehen.probelauf) == ("roh", True)
    assert aussehen.hinweise == ["Probelauf: Skill roh ist nicht freigegeben."]
    assert ist_probe(z, aussehen) is True
    # ueber foliensatz_marke genauso
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", skill="frei"), z, foliensatz_marke="roh", wurzel=tmp_path,
                                marke={}, auch_entwurf=True)
    assert (aussehen.skill.name, aussehen.probelauf, ist_probe(z, aussehen)) == ("roh", True, True)
    # ohne auch_entwurf: der Entwurf wird mit Hinweis uebersprungen, es gilt der freigegebene Skill
    z = zuordnen(auftrag, wurzel=tmp_path, marke={})
    aussehen = aussehen_waehlen(auftrag, z, wurzel=tmp_path, marke={})
    assert (aussehen.skill.name, aussehen.probelauf, ist_probe(z, aussehen)) == ("frei", False, False)
    assert len(aussehen.hinweise) == 1 and aussehen.hinweise[0].startswith("Foliensatz roh nicht vorgegeben: ")
    assert "Entwurf" in aussehen.hinweise[0]
    # freigegebenes Aussehen zu freigegebener Zuordnung, auch mit auch_entwurf
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="frei"), Zuordnung(frei, 1, "x"),
                                wurzel=tmp_path, marke={}, auch_entwurf=True)
    assert (aussehen.skill.name, aussehen.hinweise, aussehen.probelauf) == ("frei", [], False)
    assert ist_probe(Zuordnung(frei, 1, "x"), aussehen) is False
    # kein Skill
    leer = Zuordnung(None, 6, "kein Skill")
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a"), leer, wurzel=tmp_path, marke={}, auch_entwurf=True)
    assert aussehen == Aussehen(skill=None, hinweise=[], probelauf=False)
    assert ist_probe(leer, aussehen) is False
    # eine Zuordnung im Probelauf ist Probe, auch wenn das Aussehen freigegeben ist
    assert ist_probe(Zuordnung(frei, 1, "x", probelauf=True), aussehen) is True


def test_aussehen_ist_nicht_auszupacken(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "frei", mandant="firma-a", stand=FREI)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="frei"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke={})
    assert [f.name for f in dataclasses.fields(Aussehen)] == ["skill", "hinweise", "probelauf"]
    assert isinstance(aussehen.hinweise, list)
    with pytest.raises(TypeError):
        skill, hinweise = aussehen                                     # type: ignore[misc]
    with pytest.raises(TypeError):
        aussehen[1]                                                    # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        aussehen.probelauf = True                                      # type: ignore[misc]
    assert "Veröffentlichung" in (ist_probe.__doc__ or "")                # die eine Frage vor der Annahme


def test_aussehen_gleiche_hinweise_einmal(tmp_path: Path) -> None:
    zugeordnet = skill_laden(skill_kopieren(tmp_path, "zugeordnet", mandant="firma-a", stand=FREI))
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="fehlt-x"), Zuordnung(zugeordnet, 5, "x"),
                                foliensatz_marke="fehlt-x", wurzel=tmp_path, marke={})
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill.name == "zugeordnet"
    assert len(hinweise) == 1 and hinweise[0].startswith("Foliensatz fehlt-x nicht vorgegeben"), hinweise


# --- Fix-Runde 6: ein Skill mit leerem Stilblatt aendert das Bild ueber seine Ersatzwerte --------------------

_VOLL = {"akzent": "#123456", "schrift_anzeige": "playfair", "schrift_text": "dm-sans", "grund_art": "hell"}


def _leer_freigegeben(wurzel: Path, name: str, **anpassung: object) -> Path:
    """Ein freigegebener Skill der Marke firma-a mit leerem Stilblatt, ohne Ergebnis der Bildpruefung."""
    ordner = skill_kopieren(wurzel, name, mandant="firma-a", bild=False, **anpassung)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    freigabe_eintragen(wurzel, name, "firma-a")
    return ordner


def test_leeres_stilblatt_nur_mit_ergebnis_fuer_eine_marke_ohne_wert(tmp_path: Path) -> None:
    """Ohne jedes Ergebnis gilt die Freigabe nicht (die Frage der Freigabe kennt keine Ausnahme). Mit einem Ergebnis
    fuer eine andere Marke: frei fuer eine Marke mit allen vier gueltigen Werten (der Skill aendert dort nichts),
    nicht fuer eine Marke, der ein Wert fehlt, bis es ein Ergebnis fuer genau ihre Werte gibt."""
    ordner = _leer_freigegeben(tmp_path, "leer")
    auftrag = Auftrag(mandant="firma-a", skill="leer")
    teil = {k: v for k, v in _VOLL.items() if k != "schrift_text"}
    with pytest.raises(ZuordnungFehler, match="Die Freigabe gilt nicht mehr: Skill leer: Bildprüfung fehlt"):
        zuordnen(auftrag, wurzel=tmp_path, marke=_VOLL)
    bild_bestanden(ordner, tmp_path, mandanten=("firma-b",), marke=_VOLL)
    assert zuordnen(auftrag, wurzel=tmp_path, marke=_VOLL).skill.name == "leer"      # aendert nichts: frei
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt für Marke firma-a"):
        zuordnen(auftrag, wurzel=tmp_path, marke=teil)
    bild_bestanden(ordner, tmp_path, mandanten=("firma-a",), marke=teil)
    assert zuordnen(auftrag, wurzel=tmp_path, marke=teil).skill.name == "leer"


def test_gelber_ersatz_akzent_wird_nicht_zugeordnet(tmp_path: Path) -> None:
    """Der Fall aus dem Review: Gelb auf hellem Grund, firma-a nennt keinen Akzent. Ohne Ordner bildpruefung nicht
    nutzbar; mit einem Ergebnis nur fuer eine andere Marke auch nicht fuer firma-a."""
    ordner = _leer_freigegeben(tmp_path, "gelb", akzent="#FFFF00", grund="hell")
    marke = {"schrift_anzeige": "playfair", "schrift_text": "dm-sans", "grund_art": "hell"}
    auftrag = Auftrag(mandant="firma-a", skill="gelb")
    with pytest.raises(ZuordnungFehler, match="Skill gelb: Bildprüfung fehlt"):
        zuordnen(auftrag, wurzel=tmp_path, marke=marke)
    assert not (tmp_path / "bildpruefung").exists()
    bild_bestanden(ordner, tmp_path, mandanten=("firma-b",), marke=_VOLL)
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt für Marke firma-a"):
        zuordnen(auftrag, wurzel=tmp_path, marke=marke)
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="gelb"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, marke=marke)
    assert aussehen.skill is None and "Bildprüfung fehlt für Marke firma-a" in aussehen.hinweise[0], aussehen


# --- Schlusspruefung: die Liste der freigegebenen Skills kommt aus dem Register -----------------


def _zwei_freigegeben(wurzel: Path) -> None:
    skill_kopieren(wurzel, "eins", mandant="allgemein", stand=FREI)
    skill_kopieren(wurzel, "zwei", mandant="firma-a", stand=FREI)


def test_freigegebene_skills_gueltiges_register_mit_zwei(tmp_path: Path) -> None:
    _zwei_freigegeben(tmp_path)
    assert [(e["name"], e["mandant"]) for e in freigegebene_skills(tmp_path)] == [("eins", "allgemein"),
                                                                                   ("zwei", "firma-a")]


def test_freigegebene_skills_leeres_register_ist_die_einzige_leere_liste(tmp_path: Path) -> None:
    ablage.skills_ordner(tmp_path).mkdir()
    assert freigegebene_skills(tmp_path) == []                                   # kein Register
    ablage.freigaben_datei(tmp_path).write_text('{"version": 1, "freigaben": {}}', encoding="utf-8")
    assert freigegebene_skills(tmp_path) == []                                   # Register ohne Eintrag
    skill_kopieren(tmp_path, "roh", mandant="firma-a")                           # ein Entwurf zaehlt nicht
    assert freigegebene_skills(tmp_path) == []


def test_freigegebene_skills_ohne_ablage_wirft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    with pytest.raises(ZuordnungFehler, match="Ablage"):
        freigegebene_skills()


def test_freigegebene_skills_falscher_ordner_als_ablage_wirft(tmp_path: Path) -> None:
    leer = tmp_path / "leer"
    leer.mkdir()
    with pytest.raises(ZuordnungFehler, match="skills"):
        freigegebene_skills(leer)


def test_freigegebene_skills_ohne_skills_ordner_wirft(tmp_path: Path) -> None:
    _zwei_freigegeben(tmp_path)
    ablage.skills_ordner(tmp_path).rename(tmp_path / "skills_weg")
    with pytest.raises(ZuordnungFehler, match="skills"):
        freigegebene_skills(tmp_path)
    ablage.skills_ordner(tmp_path).write_text("kein Ordner", encoding="utf-8")
    with pytest.raises(ZuordnungFehler, match="skills"):
        freigegebene_skills(tmp_path)


def test_freigegebene_skills_ordner_eines_eintrags_fehlt_wirft(tmp_path: Path) -> None:
    import shutil
    _zwei_freigegeben(tmp_path)
    shutil.rmtree(ablage.skills_ordner(tmp_path) / "zwei")
    with pytest.raises(ZuordnungFehler) as fehler:
        freigegebene_skills(tmp_path)
    assert str(fehler.value) == "Skill zwei: freigegeben, aber der Ordner fehlt."
    # mit Marken-Filter: ein Eintrag einer anderen Marke gehoert nicht dazu
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="firma-b")] == ["eins"]
    with pytest.raises(ZuordnungFehler):
        freigegebene_skills(tmp_path, mandant="firma-a")


def test_freigegebene_skills_kaputtes_ergebnis_wirft(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "drei", mandant="allgemein", stand=FREI, bild_fuer=("allgemein",))
    assert [e["name"] for e in freigegebene_skills(tmp_path)] == ["drei"]
    (ablage.bildpruefung_ordner(tmp_path) / "drei" / "allgemein" / "ergebnis.json").write_text("{kaputt",
                                                                                             encoding="utf-8")
    with pytest.raises(ZuordnungFehler, match="Skill drei: Die Freigabe gilt nicht mehr: "):
        freigegebene_skills(tmp_path)


def test_freigegebene_skills_geaenderter_skill_wirft_mit_satz_der_freigabe(tmp_path: Path) -> None:
    _zwei_freigegeben(tmp_path)
    with (ablage.skills_ordner(tmp_path) / "eins" / "stilblatt.css").open("a", encoding="utf-8") as strom:
        strom.write(" ")
    with pytest.raises(ZuordnungFehler) as fehler:
        freigegebene_skills(tmp_path)
    assert str(fehler.value) == "Skill eins: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert."


@pytest.mark.parametrize("falsch", ["Foo Bar", "../x", "a/../firma-a", "1marke", "x" * 42])
def test_marke_nach_muster(tmp_path: Path, falsch: str) -> None:
    skill_kopieren(tmp_path, "a-skill", mandant="firma-a", stand=FREI)
    with pytest.raises(ZuordnungFehler, match="Muster"):
        freigegebene_skills(tmp_path, mandant=falsch)
    with pytest.raises(ZuordnungFehler, match="Muster"):
        zuordnen(Auftrag(mandant=falsch, skill="a-skill"), wurzel=tmp_path, marke={})
    with pytest.raises(ZuordnungFehler, match="Muster"):
        nicht_nutzbar(skill_laden(ablage.skills_ordner(tmp_path) / "a-skill"), mandant=falsch,
                      zielformat="erklaervideo", auch_entwurf=False, wurzel=tmp_path, marke={})
    # allgemein und eine gueltige Marke mit Rand und gross gelten weiter
    assert zuordnen(Auftrag(mandant=" Firma-A ", skill="a-skill"), wurzel=tmp_path, marke={}).skill.name == "a-skill"
    assert [e["name"] for e in freigegebene_skills(tmp_path, mandant="allgemein")] == []


def test_fuehrt_zu_gesaeubert(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "vier", mandant="allgemein", bild=False)
    stil = json.loads((ordner / "stil.json").read_text(encoding="utf-8-sig"))
    stil["fuehrt_zu"]["satz"] = "Zeile\neins\u202e\x1b[31mrot"
    (ordner / "stil.json").write_text(json.dumps(stil, ensure_ascii=False), encoding="utf-8")
    assert skill_pruefen(ordner) == [], skill_pruefen(ordner)
    bild_bestanden(ordner, tmp_path)
    freigabe_eintragen(tmp_path, "vier", "allgemein")
    eintrag = freigegebene_skills(tmp_path)[0]
    assert eintrag["fuehrt_zu"] == "Zeile eins [31mrot", eintrag
    stil["fuehrt_zu"]["satz"] = " " * 10
    (ordner / "stil.json").write_text(json.dumps(stil, ensure_ascii=False), encoding="utf-8")
    if skill_pruefen(ordner):
        pytest.skip("stil.json nimmt einen leeren Satz nicht an; der Fall entsteht nicht")
    bild_bestanden(ordner, tmp_path)
    freigabe_eintragen(tmp_path, "vier", "allgemein")
    eintrag = freigegebene_skills(tmp_path)[0]
    assert set(eintrag) == {"name", "format", "mandant"}, eintrag


# --- Schlusspruefung: Probelauf aus demselben Stand, Stufe 3 weicht nicht aus, Entwurf auf der Platte -----


def test_probelauf_aus_demselben_stand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from spaces.video.regie.skills import zuordnung as zuordnung_modul
    from spaces.video.regie.skills.freigabe import Freigabe
    skill_kopieren(tmp_path, "entw", mandant="firma-a")
    echt = zuordnung_modul.freigabe_stand
    aufrufe = {"n": 0}

    def wechselnd(skill: object, wurzel: object = None) -> tuple:
        aufrufe["n"] += 1
        if aufrufe["n"] == 1:
            return echt(skill, wurzel)                                             # erste Lesung: Entwurf
        return Freigabe(skill="entw", mandant="firma-b", pruefsumme="0" * 64, datum="2026-12-16"), None

    monkeypatch.setattr(zuordnung_modul, "freigabe_stand", wechselnd)
    z = zuordnen(Auftrag(mandant="firma-a", skill="entw"), wurzel=tmp_path, auch_entwurf=True, marke={})
    assert (z.skill.name, z.probelauf) == ("entw", True)
    aufrufe["n"] = 0
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="entw"), Zuordnung(None, 6, "x"),
                                wurzel=tmp_path, auch_entwurf=True, marke={})
    assert (aussehen.skill.name, aussehen.probelauf) == ("entw", True)
    assert aussehen.hinweise == ["Probelauf: Skill entw ist nicht freigegeben."]


def test_stufe_drei_weicht_nicht_still_aus(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "marke-art", mandant="firma-a", stand=FREI, art="produkt", bild_fuer=("allgemein",))
    skill_kopieren(tmp_path, "haus-art", mandant="allgemein", stand=FREI, art="produkt")
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnen(Auftrag(mandant="firma-a", konzept_art="produkt"), wurzel=tmp_path, marke={})
    assert str(fehler.value).startswith("Skill marke-art der Marke firma-a passt zur Art produkt, ist für diese Marke "
                                        "gesperrt: Skill marke-art: Bildprüfung"), str(fehler.value)
    # mit bestandenem Ergebnis der Marke kommt der Skill der Marke
    bild_bestanden(ablage.skills_ordner(tmp_path) / "marke-art", tmp_path)
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="produkt"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("marke-art", 3)
    # ohne Skill der Marke mit dieser Art: der Skill des Hauses wie bisher
    z = zuordnen(Auftrag(mandant="firma-b", konzept_art="produkt"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("haus-art", 3)


def test_stufe_drei_anderer_grund_bleibt_still(tmp_path: Path) -> None:
    skill_kopieren(tmp_path, "marke-roh", mandant="firma-a", art="produkt")          # Entwurf, nicht freigegeben
    skill_kopieren(tmp_path, "haus-art", mandant="allgemein", stand=FREI, art="produkt")
    z = zuordnen(Auftrag(mandant="firma-a", konzept_art="produkt"), wurzel=tmp_path, marke={})
    assert (z.skill.name, z.stufe) == ("haus-art", 3)


def test_entwurf_im_speicher_wird_mit_der_platte_verglichen(tmp_path: Path) -> None:
    s = skill_laden(skill_kopieren(tmp_path, "entw", mandant="firma-a"))
    satz = "Skill entw: Der Entwurf im Speicher ist nicht der auf der Platte."
    anders = dataclasses.replace(s, stilblatt=s.stilblatt + "\n.titel { text-decoration: underline; }")
    assert nicht_nutzbar(anders, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=True, wurzel=tmp_path,
                         marke={}) == satz
    fremd = dataclasses.replace(s, herkunft={**s.herkunft, "mandant": "firma-b"})
    assert nicht_nutzbar(fremd, mandant="firma-b", zielformat="erklaervideo", auch_entwurf=True, wurzel=tmp_path,
                         marke={}) == satz
    assert stand_hindernis(anders, auch_entwurf=True, wurzel=tmp_path) == satz
    # der unveraenderte Entwurf geht wie bisher
    assert nicht_nutzbar(s, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=True, wurzel=tmp_path,
                         marke={}) is None
    # ein Entwurf aus einem anderen Ordner gilt nicht als der in der Ablage
    andere = tmp_path / "andere"
    kopie = skill_laden(skill_kopieren(andere, "entw", mandant="firma-a"))
    assert nicht_nutzbar(kopie, mandant="firma-a", zielformat="erklaervideo", auch_entwurf=True, wurzel=tmp_path,
                         marke={}) == satz

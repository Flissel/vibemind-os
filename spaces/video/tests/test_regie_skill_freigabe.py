"""Freigabe-Register und Befehl des Betreibers (Task 14).

Kein Modell, kein Netz, kein Kindprozess: die Ablage liegt in ``tmp_path``, Skills kommen per ``skill_kopieren``,
der Befehl laeuft ueber ``main`` mit nachgebildetem Terminal.
"""
from __future__ import annotations

import ast
import copy
import dataclasses
import inspect
import io
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

from spaces.video.regie.skills import ablage, bildpruefung, freigabe, freigabe_befehl
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bildpruefung import ergebnis_ordner
from spaces.video.regie.skills.freigabe import (Freigabe, FreigabeFehler, freigabe_stand, freigaben_lesen, freigeben,
                                                fremde_eintraege, uebersicht, vorschau, zuruecknehmen)
from spaces.video.regie.skills.skill import GEPRUEFTE_DATEIEN, skill_laden
from spaces.video.regie.skills.zuordnung import (Zuordnung, ZuordnungFehler, aussehen_waehlen, freigegebene_skills,
                                                 zuordnen)
from spaces.video.tests.regie_skill_hilfe import bild_bestanden, freigabe_eintragen, skill_kopieren

HEUTE = date(2026, 12, 16)
REGIE = Path(__file__).resolve().parents[1] / "regie"
SKILLS_CODE = REGIE / "skills"


@pytest.fixture(autouse=True)
def wurzel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Die Ablage aus der Umgebung ist ``tmp_path/ablage``; die echte wird nie beruehrt."""
    ort = tmp_path / "ablage"
    ort.mkdir()
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(ort))
    return ort


def _datei(wurzel: Path) -> Path:
    return ablage.freigaben_datei(wurzel)


def _register(wurzel: Path) -> dict:
    return json.loads(_datei(wurzel).read_text(encoding="utf-8"))


def _aendern(datei: Path, alt: str, neu: str) -> None:
    text = datei.read_text(encoding="utf-8")
    assert alt in text, (datei.name, alt)
    datei.write_text(text.replace(alt, neu, 1), encoding="utf-8", newline="\n")


def _ein_zeichen_mehr(ordner: Path, datei: str) -> None:
    """Ein Zeichen mehr in ``datei``; bei ``stil.json`` ein gueltiger anderer Wert. Der Skill bleibt gueltig."""
    if datei == "stil.json":
        stil = json.loads((ordner / datei).read_text(encoding="utf-8"))
        stil["fuehrt_zu"]["satz"] += "!"
        (ordner / datei).write_text(json.dumps(stil, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        with (ordner / datei).open("a", encoding="utf-8", newline="\n") as strom:
            strom.write(" " if datei == "stilblatt.css" else "x")


def _summe(wurzel: Path, name: object) -> str:
    """Die Pruefsumme, die die Vorschau des Betreibers fuer ``name`` jetzt zeigen wuerde; ``0`` * 64, wenn der Skill
    nicht laedt (dann scheitert ``freigeben`` ohnehin vorher)."""
    try:
        return skill_laden(ablage.skills_ordner(wurzel) / str(name)).pruefsumme
    except Exception:   # noqa: BLE001 - nur fuer Tests, die an etwas anderem scheitern
        return "0" * 64


# --- freigeben und freigabe_stand ------------------------------------------------------------


def test_freigeben_schreibt_eintrag_und_gilt(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    eintrag = freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    summe = skill_laden(ordner).pruefsumme
    assert eintrag == Freigabe(skill="s1", mandant="firma-a", pruefsumme=summe, datum="2026-12-16")
    assert _register(wurzel) == {"version": 1, "freigaben": {
        "s1": {"datum": "2026-12-16", "mandant": "firma-a", "pruefsumme": summe}}}
    text = _datei(wurzel).read_text(encoding="utf-8")
    assert text.endswith("}\n") and "\r" not in text and text.startswith('{\n  "freigaben"')
    assert freigabe_stand(skill_laden(ordner), wurzel) == (eintrag, None)
    assert freigabe_stand(skill_laden(ordner)) == (eintrag, None)                  # Ablage aus der Umgebung
    # ein zweiter Skill dazu: beide Eintraege, der erste unveraendert
    skill_kopieren(wurzel, "s2", mandant="allgemein")
    zweiter = freigeben("s2", "allgemein", erwartet=_summe(wurzel, "s2"), heute=date(2026, 12, 17), wurzel=wurzel)
    gelesen = freigaben_lesen(wurzel)
    assert gelesen == {"s1": eintrag, "s2": zweiter} and list(gelesen) == ["s1", "s2"]
    assert freigabe_stand(skill_laden(ordner), wurzel) == (eintrag, None)
    assert [e["name"] for e in freigegebene_skills()] == ["s1", "s2"]
    # herkunft.json bleibt Auskunft: der Stand dort bleibt entwurf
    assert skill_laden(ordner).herkunft["stand"] == "entwurf"


@pytest.mark.parametrize("datei", GEPRUEFTE_DATEIEN)
def test_jede_aenderung_macht_die_freigabe_ungueltig(wurzel: Path, datei: str) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    _ein_zeichen_mehr(ordner, datei)
    s = skill_laden(ordner)                                   # der Skill selbst bleibt gueltig
    satz = "Skill s1: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert."
    assert freigabe_stand(s, wurzel) == (None, satz)
    with pytest.raises(ZuordnungFehler) as fehler:
        zuordnen(Auftrag(mandant="firma-a", skill="s1"), wurzel=wurzel, marke={})
    assert satz in str(fehler.value)
    with pytest.raises(ZuordnungFehler) as fehler:                  # die Liste wird nie still kuerzer
        freigegebene_skills()
    assert str(fehler.value) == satz


def test_fremde_datei_im_ordner(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    assert fremde_eintraege(ordner) == []
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    (ordner / "notiz.md").write_text("notiz", encoding="utf-8")
    assert fremde_eintraege(ordner) == ["notiz.md"]
    s = skill_laden(ordner)
    assert freigabe_stand(s, wurzel) == (None, "Skill s1: Die Freigabe gilt nicht mehr, im Ordner liegt notiz.md.")
    with pytest.raises(ZuordnungFehler, match="im Ordner liegt notiz.md"):
        freigegebene_skills()
    alt = _datei(wurzel).read_bytes()
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert any("notiz.md" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert _datei(wurzel).read_bytes() == alt
    # auch probe und belege sind fremd, sortiert
    (ordner / "probe").mkdir()
    (ordner / "belege").mkdir()
    assert fremde_eintraege(ordner) == ["belege", "notiz.md", "probe"]


def test_kopierter_ordner_bringt_keine_freigabe_mit(wurzel: Path, tmp_path: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    zweite = tmp_path / "zweite"
    shutil.copytree(ordner, ablage.skills_ordner(zweite) / "s1")
    shutil.copytree(ablage.bildpruefung_ordner(wurzel), ablage.bildpruefung_ordner(zweite))   # Bildpruefung mit
    kopie = ablage.skills_ordner(zweite) / "s1"
    _aendern(kopie / "herkunft.json", '"entwurf"', '"freigegeben"')
    s = skill_laden(kopie)
    assert s.herkunft["stand"] == "freigegeben"
    entwurf = "Skill s1 ist ein Entwurf, nicht freigegeben."
    assert freigabe_stand(s, zweite) == (None, entwurf)
    assert freigabe_stand(s, wurzel) == (None, entwurf)     # die Kopie liegt nicht dort, wo die Freigabe gilt
    with pytest.raises(ZuordnungFehler, match="Entwurf"):
        zuordnen(Auftrag(mandant="firma-a", skill="s1"), wurzel=zweite, marke={})
    assert freigegebene_skills(zweite) == []
    assert [e["name"] for e in freigegebene_skills()] == ["s1"]          # das Original bleibt freigegeben


def test_freigeben_nur_mit_bestandener_bildpruefung(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a", bild=False)
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert any("Bildprüfung" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert not _datei(wurzel).exists()
    with pytest.raises(FreigabeFehler, match="Bildprüfung"):
        vorschau("s1", "firma-a", wurzel)


def test_bildpruefung_wird_ungueltig_freigabe_auch(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    # das Ergebnis jeder Marke geloescht
    for datei in (ablage.bildpruefung_ordner(wurzel) / "s1").glob("*/ergebnis.json"):
        datei.unlink()
    satz = freigabe_stand(skill_laden(ordner), wurzel)
    assert satz[0] is None and satz[1].startswith("Skill s1: Die Freigabe gilt nicht mehr: Skill s1: Bildprüfung "
                                                  "fehlt"), satz
    # der ganze Ordner der Bildpruefung geloescht
    shutil.rmtree(ablage.bildpruefung_ordner(wurzel) / "s1")
    assert freigabe_stand(skill_laden(ordner), wurzel) == (
        None, "Skill s1: Die Freigabe gilt nicht mehr: Skill s1: Bildprüfung fehlt.")
    with pytest.raises(ZuordnungFehler, match="Bildprüfung fehlt"):
        freigegebene_skills()


@pytest.mark.parametrize("datei", ["stilblatt.css", "SKILL.md", "stil.json"])
def test_freigeben_rechnet_die_pruefsumme_neu(wurzel: Path, datei: str) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")       # Bildpruefung bestanden fuer diese Fassung
    _ein_zeichen_mehr(ordner, datei)
    skill_laden(ordner)
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert any("veraltet" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert not _datei(wurzel).exists()


def test_ergebnis_einer_alten_messung_gilt_nicht(wurzel: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    for datei in (ablage.bildpruefung_ordner(wurzel) / "s1").glob("*/ergebnis.json"):
        daten = json.loads(datei.read_text(encoding="utf-8"))
        daten["womit"]["skript"] = "0" * 64
        datei.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert any("veraltet" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert not _datei(wurzel).exists()
    # eine schon eingetragene Freigabe gilt nicht mehr, sobald sich das Messskript aendert
    bild_bestanden(ordner)
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert freigabe_stand(skill_laden(ordner), wurzel)[1] is None
    monkeypatch.setattr(bildpruefung, "skript_summe", lambda: "1" * 64)
    satz = freigabe_stand(skill_laden(ordner), wurzel)[1]
    assert satz is not None and "gilt nicht mehr" in satz and "veraltet" in satz, satz


def test_probe_ordner_im_skill_aendert_nichts(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a", bild=False)
    s = skill_laden(ordner)
    (ordner / "probe").mkdir()
    (ordner / "probe" / "ergebnis.json").write_text(json.dumps({
        "skill": "s1", "mandant": "allgemein", "version": bildpruefung.PRUEF_VERSION, "pruefsumme": s.pruefsumme,
        "womit": {}, "bestanden": True, "folien": {}, "fehler": []}), encoding="utf-8")
    assert not ablage.bildpruefung_ordner(wurzel).exists()
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert any("Bildprüfung fehlt" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert any("probe" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert not _datei(wurzel).exists()


def test_marke_kommt_aus_der_freigabe(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-b")             # Herkunft firma-b
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)    # fuer firma-a
    assert zuordnen(Auftrag(mandant="firma-a", skill="s1"), wurzel=wurzel, marke={}).skill.name == "s1"
    with pytest.raises(ZuordnungFehler, match="Mandant"):
        zuordnen(Auftrag(mandant="firma-b", skill="s1"), wurzel=wurzel, marke={})
    with pytest.raises(ZuordnungFehler, match="Mandant"):           # auch im Probelauf zaehlt die Freigabe
        zuordnen(Auftrag(mandant="firma-b", skill="s1"), wurzel=wurzel, marke={}, auch_entwurf=True)
    assert freigegebene_skills()[0]["mandant"] == "firma-a"
    assert freigegebene_skills(mandant="firma-b") == []
    freigeben("s1", "allgemein", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    for mandant in ("firma-a", "firma-b"):
        assert zuordnen(Auftrag(mandant=mandant, skill="s1"), wurzel=wurzel, marke={}).skill.name == "s1"
    assert freigegebene_skills()[0]["mandant"] == "allgemein"
    assert len(_register(wurzel)["freigaben"]) == 1                 # ersetzt, nicht verdoppelt


@pytest.mark.parametrize("falsch", ["ﬁrma-a", "", "   ", "Firma A!", "firma/a", "../x", "x" * 42, "1marke", None, 7],
                         ids=repr)
def test_marke_nur_ascii_und_form(wurzel: Path, falsch: object) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", falsch, erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)  # type: ignore[arg-type]
    assert any("Marke" in satz for satz in fehler.value.fehler), fehler.value.fehler
    assert not _datei(wurzel).exists()
    assert freigeben("s1", " Firma-A ", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel).mandant == "firma-a"


def test_marke_mit_41_zeichen(wurzel: Path) -> None:
    marke = "m" + "x" * 40                                           # die laengste Marke nach grenzen.MANDANT
    ordner = skill_kopieren(wurzel, "s1", mandant=marke, bild_fuer=(marke,))
    eintrag = freigeben("s1", marke, erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert eintrag.mandant == marke and freigabe_stand(skill_laden(ordner), wurzel) == (eintrag, None)
    assert freigegebene_skills(mandant=marke)[0]["mandant"] == marke


@pytest.mark.parametrize("name", ["S1", " s1", "../s1", "s1/..", "", "standard", None], ids=repr)
def test_name_nur_nach_muster(wurzel: Path, name: object) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    with pytest.raises(FreigabeFehler):
        freigeben(name, "firma-a", erwartet=_summe(wurzel, name), heute=HEUTE, wurzel=wurzel)  # type: ignore[arg-type]
    assert not _datei(wurzel).exists()


def test_freigeben_ohne_ablage_und_ohne_datum(wurzel: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    with pytest.raises(FreigabeFehler):
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute="2026-12-16",  # type: ignore[arg-type]
                  wurzel=wurzel)
    monkeypatch.delenv(ablage.ABLAGE_VAR)
    with pytest.raises(FreigabeFehler, match="Ablage"):
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE)
    assert not _datei(wurzel).exists()
    assert freigaben_lesen() == {}


def test_zuruecknehmen(wurzel: Path) -> None:
    a = skill_kopieren(wurzel, "s1", mandant="firma-a")
    skill_kopieren(wurzel, "s2", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    zweiter = freigeben("s2", "firma-a", erwartet=_summe(wurzel, "s2"), heute=HEUTE, wurzel=wurzel)
    assert zuruecknehmen("s1", wurzel=wurzel) is True
    assert freigabe_stand(skill_laden(a), wurzel) == (None, "Skill s1 ist ein Entwurf, nicht freigegeben.")
    assert zuruecknehmen("s1", wurzel=wurzel) is False
    assert zuruecknehmen("gibt-es-nicht") is False
    assert freigaben_lesen(wurzel) == {"s2": zweiter}
    assert zuruecknehmen("s2", wurzel=wurzel) is True
    assert _register(wurzel) == {"version": 1, "freigaben": {}}


_KAPUTT = [
    "{",
    "[]",
    "",
    '{"version": 1}',
    '{"freigaben": {}}',
    '{"version": 2, "freigaben": {}}',
    '{"version": true, "freigaben": {}}',
    '{"version": 1, "freigaben": {}, "mehr": 1}',
    '{"version": 1, "freigaben": []}',
    '{"version": 1, "freigaben": {"S1": {"mandant": "firma-a", "pruefsumme": "%s", "datum": "2026-12-16"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "Firma-A", "pruefsumme": "%s", "datum": "2026-12-16"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "ﬁrma-a", "pruefsumme": "%s", "datum": "2026-12-16"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "%s", "datum": "2026-02-30"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "%s", "datum": "16.12.2026"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "ABC", "datum": "2026-12-16"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "%s", "datum": "2026-12-16", "x": 1}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "%s"}}}',
    '{"version": 1, "freigaben": {"s1": {"mandant": "firma-a", "pruefsumme": "%s", "datum": "2026-12-16"}, '
    '"s1": {"mandant": "firma-b", "pruefsumme": "%s", "datum": "2026-12-16"}}}',
    '{"version": NaN, "freigaben": {}}',
]


@pytest.mark.parametrize("inhalt", _KAPUTT)
def test_kaputte_datei_gilt_nichts_und_bleibt(wurzel: Path, inhalt: str) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    summe = skill_laden(ordner).pruefsumme
    _datei(wurzel).write_text(inhalt.replace("%s", summe).replace("ABC", summe.upper()), encoding="utf-8")
    alt = _datei(wurzel).read_bytes()
    stand = freigabe_stand(skill_laden(ordner), wurzel)
    assert stand[0] is None and stand[1].startswith("Die Freigaben sind nicht lesbar: "), stand
    assert len(stand[1]) <= len("Die Freigaben sind nicht lesbar: ") + 200
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        freigaben_lesen(wurzel)
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert _datei(wurzel).read_bytes() == alt
    # zuruecknehmen nimmt genau den genannten Eintrag heraus, auch wenn nur er ungueltig ist; sonst bleibt alles
    if inhalt.startswith('{"version": 1, "freigaben": {"s1": {') and inhalt.count('"s1"') == 1:
        assert zuruecknehmen("s1", wurzel=wurzel) is True
        assert _register(wurzel) == {"version": 1, "freigaben": {}}
        return
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        zuruecknehmen("s1", wurzel=wurzel)
    assert _datei(wurzel).read_bytes() == alt


def test_zu_grosse_datei_und_verknuepfung(wurzel: Path, tmp_path: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    _datei(wurzel).write_bytes(b'{"version": 1, "freigaben": {}}' + b" " * (256 * 1024))
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        freigaben_lesen(wurzel)
    _datei(wurzel).unlink()
    _datei(wurzel).mkdir()
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        freigaben_lesen(wurzel)
    _datei(wurzel).rmdir()
    anderswo = tmp_path / "anderswo.json"
    freigabe_eintragen(wurzel, "s1", "firma-a")
    shutil.move(_datei(wurzel), anderswo)
    try:
        os.symlink(anderswo, _datei(wurzel))
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    assert freigabe_stand(skill_laden(ordner), wurzel)[1].startswith("Die Freigaben sind nicht lesbar: ")


def test_unlesbare_freigaben_sind_nicht_keine_skills(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a", stand="freigegeben")
    assert [e["name"] for e in freigegebene_skills()] == ["s1"]
    _datei(wurzel).write_text("{", encoding="utf-8")
    with pytest.raises(ZuordnungFehler, match="Die Freigaben sind nicht lesbar: "):
        freigegebene_skills()
    with pytest.raises(ZuordnungFehler, match="Die Freigaben sind nicht lesbar: "):
        freigegebene_skills(mandant="firma-a")
    shutil.rmtree(ablage.skills_ordner(wurzel))                       # auch ohne einen Skill-Ordner
    with pytest.raises(ZuordnungFehler, match="Die Freigaben sind nicht lesbar: "):
        freigegebene_skills()
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    _datei(wurzel).write_text("{", encoding="utf-8")
    with pytest.raises(ZuordnungFehler, match="Die Freigaben sind nicht lesbar: "):
        zuordnen(Auftrag(mandant="firma-a", skill="s1"), wurzel=wurzel, marke={})
    ablage.zuordnung_datei(wurzel).write_text(json.dumps({"version": 1, "standard": {
        "firma-a": {"erklaervideo": "s1"}}}), encoding="utf-8")
    z = zuordnen(Auftrag(mandant="firma-a"), wurzel=wurzel, marke={})
    assert z.skill is None and "Die Freigaben sind nicht lesbar: " in z.grund


def test_schreiben_ist_ganz_oder_gar_nicht(wurzel: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    skill_kopieren(wurzel, "s2", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    alt = _datei(wurzel).read_bytes()
    vorher = sorted(p.name for p in wurzel.iterdir())

    def ersetzen(*args: object, **kwargs: object) -> None:
        raise OSError("Platte voll")

    monkeypatch.setattr(freigabe.os, "replace", ersetzen)
    with pytest.raises(FreigabeFehler, match="geschrieben"):
        freigeben("s2", "firma-a", erwartet=_summe(wurzel, "s2"), heute=HEUTE, wurzel=wurzel)
    with pytest.raises(FreigabeFehler, match="geschrieben"):
        zuruecknehmen("s1", wurzel=wurzel)
    assert _datei(wurzel).read_bytes() == alt
    assert sorted(p.name for p in wurzel.iterdir()) == vorher


# --- Fix-Runde 1: Freigabe nur fuer die gezeigte Fassung ------------------------------------


GEAENDERT_SEIT_VORSCHAU = "Skill s1 wurde seit der Vorschau geändert, nichts geschrieben."
ERWARTET_FORM = "Die erwartete Prüfsumme muss aus 64 kleinen Hex-Zeichen bestehen, nichts geschrieben."
ANDERE_SEITE = ("Die Freigaben wurden inzwischen von anderer Seite geändert; nichts geschrieben, bitte noch einmal "
                "versuchen.")


def test_vorschau_nennt_die_ganze_pruefsumme(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    gezeigt = freigabe.vorschau_mit_summe("s1", "firma-a", wurzel)
    summe = skill_laden(ordner).pruefsumme
    assert gezeigt.pruefsumme == summe
    assert list(gezeigt.zeilen) == vorschau("s1", "firma-a", wurzel)
    text = "\n".join(gezeigt.zeilen)
    assert f"Prüfsumme: {summe[:12]}" in text and summe not in text            # gezeigt werden nur 12 Zeichen
    with pytest.raises(dataclasses.FrozenInstanceError):
        gezeigt.pruefsumme = "0" * 64                                            # type: ignore[misc]
    assert not _datei(wurzel).exists()


def test_freigabe_nur_fuer_die_gezeigte_fassung(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    gezeigt = freigabe.vorschau_mit_summe("s1", "firma-a", wurzel)
    # nach der Vorschau, vor dem Freigeben: Fassung B mit eigenem bestandenem Ergebnis
    _ein_zeichen_mehr(ordner, "SKILL.md")
    bild_bestanden(ordner)
    assert skill_laden(ordner).pruefsumme != gezeigt.pruefsumme
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=gezeigt.pruefsumme, heute=HEUTE, wurzel=wurzel)
    assert fehler.value.fehler == [GEAENDERT_SEIT_VORSCHAU]
    assert not _datei(wurzel).exists()                                          # nicht angelegt
    # ein vorhandenes Register bleibt Byte fuer Byte
    skill_kopieren(wurzel, "s2", mandant="firma-a")
    freigeben("s2", "firma-a", erwartet=_summe(wurzel, "s2"), heute=HEUTE, wurzel=wurzel)
    alt = _datei(wurzel).read_bytes()
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=gezeigt.pruefsumme, heute=HEUTE, wurzel=wurzel)
    assert fehler.value.fehler == [GEAENDERT_SEIT_VORSCHAU]
    assert _datei(wurzel).read_bytes() == alt
    # Fassung B selbst, nachdem sie gezeigt wurde
    b = freigabe.vorschau_mit_summe("s1", "firma-a", wurzel)
    assert freigeben("s1", "firma-a", erwartet=b.pruefsumme, heute=HEUTE, wurzel=wurzel).pruefsumme == b.pruefsumme


_FALSCH_ERWARTET = {
    "63 Zeichen": lambda s: s[:63],
    "65 Zeichen": lambda s: s + "0",
    "gross": lambda s: s.upper(),
    "mit Rand": lambda s: s + "\n",
    "leer": lambda s: "",
    "None": lambda s: None,
    "Zahl": lambda s: 7,
    "andere": lambda s: ("b" if s.startswith("a") else "a") * 64,
}


@pytest.mark.parametrize("art", list(_FALSCH_ERWARTET))
def test_falsche_erwartete_pruefsumme_wird_abgelehnt(wurzel: Path, art: str) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    erwartet = _FALSCH_ERWARTET[art](skill_laden(ordner).pruefsumme)
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=erwartet, heute=HEUTE, wurzel=wurzel)
    assert fehler.value.fehler == [GEAENDERT_SEIT_VORSCHAU if art == "andere" else ERWARTET_FORM]
    assert not _datei(wurzel).exists()


def test_freigeben_ohne_erwartet_ist_ein_typfehler(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    with pytest.raises(TypeError):
        freigeben("s1", "firma-a", heute=HEUTE, wurzel=wurzel)                 # type: ignore[call-arg]
    parameter = inspect.signature(freigeben).parameters["erwartet"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is inspect.Parameter.empty
    assert not _datei(wurzel).exists()


def test_skill_im_speicher_anders_als_auf_der_platte(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    s = skill_laden(ordner)
    assert freigabe_stand(s, wurzel)[1] is None
    stil = copy.deepcopy(s.stil)
    stil["fuehrt_zu"]["satz"] += "!"
    satz = "Skill s1: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert."
    for anders in (dataclasses.replace(s, stil=stil), dataclasses.replace(s, stilblatt=s.stilblatt + " "),
                   dataclasses.replace(s, anleitung=s.anleitung + "x")):
        assert anders.pruefsumme == s.pruefsumme                    # die Pruefsumme allein verraet es nicht
        assert freigabe_stand(anders, wurzel) == (None, satz)


# --- Fix-Runde 1: das Register aendert sich zwischen Lesen und Ersetzen ----------------------


def _zwischendurch(monkeypatch: pytest.MonkeyPatch, tun: object) -> None:
    """Fuehrt ``tun`` aus, nachdem das Register gelesen und bevor es ersetzt wird (beim Anlegen der Nachbardatei)."""
    echt = freigabe.tempfile.mkstemp

    def mkstemp(*args: object, **kwargs: object) -> tuple[int, str]:
        tun()                                                              # type: ignore[operator]
        return echt(*args, **kwargs)                                       # type: ignore[arg-type]

    monkeypatch.setattr(freigabe.tempfile, "mkstemp", mkstemp)


def test_register_aendert_sich_zwischendurch(wurzel: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    skill_kopieren(wurzel, "s2", mandant="firma-a")
    leer = b'{"version": 1, "freigaben": {}}\n'
    # angelegt: vorher fehlte das Register
    with monkeypatch.context() as m:
        _zwischendurch(m, lambda: _datei(wurzel).write_bytes(leer))
        with pytest.raises(FreigabeFehler) as fehler:
            freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert fehler.value.fehler == [ANDERE_SEITE]
    assert _datei(wurzel).read_bytes() == leer
    # andere Bytes
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    alt = _datei(wurzel).read_bytes()
    with monkeypatch.context() as m:
        _zwischendurch(m, lambda: _datei(wurzel).write_bytes(alt + b" "))
        with pytest.raises(FreigabeFehler) as fehler:
            freigeben("s2", "firma-a", erwartet=_summe(wurzel, "s2"), heute=HEUTE, wurzel=wurzel)
    assert fehler.value.fehler == [ANDERE_SEITE]
    assert _datei(wurzel).read_bytes() == alt + b" "
    # verschwunden, beim Zuruecknehmen
    with monkeypatch.context() as m:
        _zwischendurch(m, lambda: _datei(wurzel).unlink())
        with pytest.raises(FreigabeFehler) as fehler:
            zuruecknehmen("s1", wurzel=wurzel)
    assert fehler.value.fehler == [ANDERE_SEITE]
    assert not _datei(wurzel).exists()
    assert sorted(p.name for p in wurzel.iterdir()) == ["bildpruefung", "skills"]     # keine Nachbardatei blieb


# --- Fix-Runde 1: eine andere Schreibweise des Registers -------------------------------------


def test_register_in_anderer_schreibweise_ist_nicht_lesbar(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    anders = wurzel / "Freigaben.json"
    anders.write_text(json.dumps({"version": 1, "freigaben": {"s1": {
        "mandant": "firma-a", "pruefsumme": skill_laden(ordner).pruefsumme, "datum": "2026-12-16"}}}),
        encoding="utf-8")
    alt = anders.read_bytes()
    satz = "Die Freigaben sind nicht lesbar: Freigaben.json hat nicht genau die Schreibweise freigaben.json."
    with pytest.raises(FreigabeFehler) as fehler:
        freigaben_lesen(wurzel)
    assert fehler.value.fehler == [satz]
    assert freigabe_stand(skill_laden(ordner), wurzel) == (None, satz)
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    assert satz in fehler.value.fehler
    with pytest.raises(FreigabeFehler) as fehler:
        zuruecknehmen("s1", wurzel=wurzel)
    assert fehler.value.fehler == [satz]
    with pytest.raises(ZuordnungFehler, match="Freigaben.json"):
        freigegebene_skills()
    assert anders.read_bytes() == alt
    assert "freigaben.json" not in [p.name for p in wurzel.iterdir()]


def test_uebersicht(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s-frei", mandant="firma-a")
    freigeben("s-frei", "firma-a", erwartet=_summe(wurzel, "s-frei"), heute=HEUTE, wurzel=wurzel)
    skill_kopieren(wurzel, "s-roh", mandant="firma-b")
    alt = skill_kopieren(wurzel, "s-alt", mandant="firma-a")
    freigeben("s-alt", "allgemein", erwartet=_summe(wurzel, "s-alt"), heute=HEUTE, wurzel=wurzel)
    _ein_zeichen_mehr(alt, "SKILL.md")
    kaputt = skill_kopieren(wurzel, "s-kaputt", mandant="firma-a")
    (kaputt / "stil.json").write_text("{", encoding="utf-8")
    freigabe_eintragen(wurzel, "s-weg", "firma-c", pruefsumme="a" * 64)
    assert uebersicht(wurzel) == [
        {"name": "s-alt", "stand": "ungueltig", "mandant": "allgemein",
         "satz": "Skill s-alt: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert."},
        {"name": "s-frei", "stand": "freigegeben", "mandant": "firma-a", "satz": None},
        {"name": "s-kaputt", "stand": "ungueltig", "mandant": None,
         "satz": "Skill s-kaputt besteht die Prüfung nicht: stil.json: ist kein gültiges JSON (Zeile 1, Spalte 2)."},
        {"name": "s-roh", "stand": "entwurf", "mandant": None,
         "satz": "Skill s-roh ist ein Entwurf, nicht freigegeben."},
        {"name": "s-weg", "stand": "ungueltig", "mandant": "firma-c",
         "satz": "Skill s-weg: freigegeben, aber der Ordner fehlt."},
    ]
    assert uebersicht() == uebersicht(wurzel)


def test_vorschau(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-b", bild_fuer=("firma-a", "firma-b"))
    datei = ergebnis_ordner(wurzel, "s1", "firma-b") / "ergebnis.json"
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["Probe-Folie zitat-v0: verdeckt."]}),
                     encoding="utf-8")
    ablage.zuordnung_datei(wurzel).write_text(json.dumps({
        "version": 1, "muster": [{"muster": "*", "skill": "s1", "mandanten": ["firma-c", "firma-a"]}],
        "standard": {"firma-d": {"erklaervideo": "s1"}, "firma-e": {"erklaervideo": "anders"}}}), encoding="utf-8")
    s = skill_laden(ordner)
    womit = json.loads((ergebnis_ordner(wurzel, "s1", "firma-a") / "ergebnis.json").read_text(encoding="utf-8"))
    zeilen = vorschau("s1", " Firma-A ", wurzel)
    assert all(isinstance(z, str) and "\n" not in z for z in zeilen)
    text = "\n".join(zeilen)
    for teil in ("s1", "erklaervideo", s.art, s.stil["fuehrt_zu"]["satz"], "Marke firma-a",
                 "Entwurf entstand für: firma-b", f"Plätze: {len(s.stil['bauplan']['szenen'])}",
                 f"Ziel-Länge: {s.stil['bauplan']['ziel_s']} s", s.pruefsumme[:12],
                 "firma-a: bestanden", "firma-b: nicht bestanden",
                 "Skill s1: Bildprüfung für Marke firma-b nicht bestanden: Probe-Folie zitat-v0: verdeckt.",
                 "firma-c: noch nicht geprüft", "firma-d: noch nicht geprüft",
                 str(ergebnis_ordner(wurzel, "s1", "firma-a")), str(ergebnis_ordner(wurzel, "s1", "firma-b")),
                 "Regie"):
        assert teil in text, (teil, text)
    assert "firma-e" not in text and s.pruefsumme not in text
    for schluessel in bildpruefung.WOMIT_SCHLUESSEL:
        assert f"{schluessel} {womit['womit'][schluessel][:12]}" in text, (schluessel, text)
    assert "alle Marken" in "\n".join(vorschau("s1", "allgemein", wurzel))
    # ein Ergebnis, das sich nicht lesen laesst, zeigt einen Strich statt der Summen und wirft nicht
    datei.write_bytes(b"x" * (bildpruefung.ERGEBNIS_MAX_BYTES + 10))
    text = "\n".join(vorschau("s1", "firma-a", wurzel))
    assert "firma-b: nicht bestanden" in text and "skript –" in text
    datei.write_text("[1, 2]", encoding="utf-8")
    assert "skript –" in "\n".join(vorschau("s1", "firma-a", wurzel))
    # zuordnung.json kaputt: die Vorschau sagt es und wirft nicht
    ablage.zuordnung_datei(wurzel).write_text("{", encoding="utf-8")
    assert "zuordnung.json" in "\n".join(vorschau("s1", "firma-a", wurzel))
    assert not _datei(wurzel).exists()                      # die Vorschau schreibt nichts


# --- Befehl ----------------------------------------------------------------------------------


class _Strom(io.StringIO):
    """Ein Strom, der ein Terminal sein kann oder nicht."""

    def __init__(self, terminal: bool) -> None:
        super().__init__()
        self.terminal = terminal

    def isatty(self) -> bool:
        return self.terminal


def _terminal(monkeypatch: pytest.MonkeyPatch, terminal: bool, antwort: str | None = None) -> tuple[_Strom, list]:
    """stdin und stdout als (kein) Terminal; ``input`` liefert ``antwort`` und merkt sich die Fragen."""
    aus = _Strom(terminal)
    monkeypatch.setattr(sys, "stdin", _Strom(terminal))
    monkeypatch.setattr(sys, "stdout", aus)
    fragen: list[str] = []

    def eingabe(frage: str = "") -> str:
        fragen.append(frage)
        if antwort is None:
            raise AssertionError("ohne Terminal wird nichts gefragt")
        return antwort

    monkeypatch.setattr("builtins.input", eingabe)
    return aus, fragen


def test_befehl_nur_am_terminal(wurzel: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    aufruf = ["freigeben", "s1", "--mandant", "firma-a"]
    satz = "Diesen Befehl führt der Betreiber selbst im Terminal aus."
    # kein Terminal (auch nur eines der beiden nicht): 2, nichts geschrieben, nichts gefragt
    for stdin_tty, stdout_tty in ((False, False), (True, False), (False, True)):
        aus, fragen = _terminal(monkeypatch, stdout_tty)
        monkeypatch.setattr(sys, "stdin", _Strom(stdin_tty))
        assert freigabe_befehl.main(aufruf) == 2 and fragen == []
        assert satz in capsys.readouterr().err
        assert not _datei(wurzel).exists()
    # Terminal, Antwort nein: 1, nichts geschrieben; die Ausgabe zeigt die Vorschau
    for antwort in ("nein", "", "j", "JA", "ja bitte", "yes"):
        aus, fragen = _terminal(monkeypatch, True, antwort)
        assert freigabe_befehl.main(aufruf) == 1 and len(fragen) == 1
        assert not _datei(wurzel).exists()
    for zeile in vorschau("s1", "firma-a", wurzel):
        assert zeile in aus.getvalue()
    # kein Argument ueberspringt die Rueckfrage
    for schalter in (["--ja"], ["-y"], ["--yes"], ["--force"], ["--ohne-rueckfrage"], ["ja"]):
        aus, fragen = _terminal(monkeypatch, False)
        assert freigabe_befehl.main(aufruf + schalter) == 2 and fragen == []
        aus, fragen = _terminal(monkeypatch, True, "nein")
        assert freigabe_befehl.main(aufruf + schalter) != 0
        assert not _datei(wurzel).exists()
    capsys.readouterr()
    # Antwort ja: 0, Eintrag da
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(aufruf) == 0 and len(fragen) == 1
    assert freigaben_lesen(wurzel)["s1"].mandant == "firma-a"


def test_befehl_zuruecknehmen_und_liste(wurzel: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    skill_kopieren(wurzel, "s2", mandant="firma-a")
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    _terminal(monkeypatch, False)
    assert freigabe_befehl.main(["zuruecknehmen", "s1"]) == 2
    assert "Terminal" in capsys.readouterr().err
    aus, fragen = _terminal(monkeypatch, True, "nein")
    assert freigabe_befehl.main(["zuruecknehmen", "s1"]) == 1 and len(fragen) == 1
    assert "s1" in freigaben_lesen(wurzel) and "firma-a" in aus.getvalue()
    # liste braucht kein Terminal
    aus, _ = _terminal(monkeypatch, False)
    assert freigabe_befehl.main(["liste"]) == 0
    assert "s1" in aus.getvalue() and "freigegeben" in aus.getvalue() and "s2" in aus.getvalue()
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(["zuruecknehmen", "s1"]) == 0
    assert freigaben_lesen(wurzel) == {}
    # kein Eintrag: nichts zu tun, nichts gefragt
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(["zuruecknehmen", "s1"]) == 1 and fragen == []
    # freigeben, was nicht freigegeben werden kann: 1, nichts gefragt, die Saetze stehen da
    (ablage.skills_ordner(wurzel) / "s2" / "notiz.md").write_text("x", encoding="utf-8")
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(["freigeben", "s2", "--mandant", "firma-a"]) == 1 and fragen == []
    assert "notiz.md" in capsys.readouterr().err
    # ohne Ablage
    monkeypatch.delenv(ablage.ABLAGE_VAR)
    aus, _ = _terminal(monkeypatch, False)
    assert freigabe_befehl.main(["liste"]) == 1
    assert "Ablage" in capsys.readouterr().err


def test_befehl_schreibt_nur_die_gezeigte_fassung(wurzel: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture) -> None:
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-a")
    aufruf = ["freigeben", "s1", "--mandant", "firma-a"]
    # waehrend der Rueckfrage wird Fassung B mit eigenem bestandenem Ergebnis eingelegt
    aus, fragen = _terminal(monkeypatch, True)

    def tauschen(frage: str = "") -> str:
        fragen.append(frage)
        _ein_zeichen_mehr(ordner, "SKILL.md")
        bild_bestanden(ordner)
        return "ja"

    monkeypatch.setattr("builtins.input", tauschen)
    assert freigabe_befehl.main(aufruf) == 1 and len(fragen) == 1
    assert not _datei(wurzel).exists()
    assert "Nichts geschrieben." in capsys.readouterr().err
    # auch wenn die zweite Vorschau den Tausch nicht saehe: freigeben bekommt die gezeigte Pruefsumme
    vorschauen: list = []
    echte_vorschau = freigabe_befehl.vorschau_mit_summe

    def immer_die_erste(*args: object, **kwargs: object) -> object:
        if not vorschauen:
            vorschauen.append(echte_vorschau(*args, **kwargs))             # type: ignore[arg-type]
        return vorschauen[0]

    monkeypatch.setattr(freigabe_befehl, "vorschau_mit_summe", immer_die_erste)
    monkeypatch.setattr("builtins.input", tauschen)
    assert freigabe_befehl.main(aufruf) == 1
    assert GEAENDERT_SEIT_VORSCHAU in capsys.readouterr().err
    assert not _datei(wurzel).exists()
    # ohne Tausch: der Eintrag traegt genau die Pruefsumme, deren Anfang gezeigt wurde
    monkeypatch.setattr(freigabe_befehl, "vorschau_mit_summe", echte_vorschau)
    gesehen: dict = {}
    echt_freigeben = freigabe_befehl.freigeben

    def merken(*args: object, **kwargs: object) -> Freigabe:
        gesehen.update(kwargs)
        return echt_freigeben(*args, **kwargs)                             # type: ignore[arg-type]

    monkeypatch.setattr(freigabe_befehl, "freigeben", merken)
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(aufruf) == 0
    summe = skill_laden(ordner).pruefsumme
    assert gesehen["erwartet"] == summe and f"Prüfsumme: {summe[:12]}" in aus.getvalue()
    assert freigaben_lesen(wurzel)["s1"].pruefsumme == summe


# --- Fix-Runde 1: Anzeige ohne Steuerzeichen -------------------------------------------------


_STEUER = ("\x1b", "‮", "​", "\x08", "\x07", "\r")
_ERSATZ = ("U+001B", "U+202E", "U+200B", "U+0008", "U+0007", "U+000D")


def _ohne_steuer(text: str) -> None:
    for zeichen in _STEUER:
        assert zeichen not in text, (zeichen, text)


def test_anzeige_ersetzt_steuerzeichen() -> None:
    assert freigabe.ANZEIGE_KATEGORIEN == ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
    assert freigabe.anzeige("a\x1b[8mb") == "aU+001B[8mb"
    assert freigabe.anzeige("a\nb\rc\td") == "aU+000AbU+000DcU+0009d"            # nie eine zweite Zeile
    assert freigabe.anzeige("  \U000f0000\ud800͸‮​­") == (
        "U+2028U+2029U+E000U+F0000U+D800U+0378U+202EU+200BU+00AD")
    for harmlos in ("Prüfung – bestanden, „gut“ é ß", "a b c", "", "U+001B"):
        assert freigabe.anzeige(harmlos) == harmlos
    text = "x\x07‮y"
    assert freigabe.anzeige(freigabe.anzeige(text)) == freigabe.anzeige(text)


def _steuer_im_skill(wurzel: Path) -> Path:
    """``s1`` mit Steuerzeichen in ``fuehrt_zu.satz``; firma-a besteht, firma-b nicht, mit ESC im ersten Fehler."""
    ordner = skill_kopieren(wurzel, "s1", mandant="firma-b", bild=False)
    stil = json.loads((ordner / "stil.json").read_text(encoding="utf-8"))
    stil["fuehrt_zu"]["satz"] = "Weiter\x1b[8m zum‮ Termin​ jetzt\x08 und\x07 hier\r fertig."
    (ordner / "stil.json").write_text(json.dumps(stil, ensure_ascii=False), encoding="utf-8")
    bild_bestanden(ordner, mandanten=("firma-a", "firma-b"))
    datei = ergebnis_ordner(wurzel, "s1", "firma-b") / "ergebnis.json"
    daten = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**daten, "bestanden": False, "fehler": ["Probe-Folie zitat-v0:\x1b[2J verdeckt."]}),
                     encoding="utf-8")
    return ordner


def test_vorschau_zeigt_keine_steuerzeichen(wurzel: Path) -> None:
    ordner = _steuer_im_skill(wurzel)
    assert "\x1b" in skill_laden(ordner).stil["fuehrt_zu"]["satz"]                # gespeichert wird nichts ersetzt
    zeilen = vorschau("s1", "firma-a", wurzel)
    for zeile in zeilen:
        _ohne_steuer(zeile)
        assert "\n" not in zeile
    text = "\n".join(zeilen)
    for ersatz in _ERSATZ:
        assert ersatz in text, (ersatz, text)
    for teil in ("firma-a: bestanden", "firma-b: nicht bestanden", "zitat-v0:U+001B[2J verdeckt", "Regie"):
        assert teil in text, (teil, text)


def test_befehl_zeigt_keine_steuerzeichen(wurzel: Path, monkeypatch: pytest.MonkeyPatch,
                                          capsys: pytest.CaptureFixture) -> None:
    ordner = _steuer_im_skill(wurzel)
    # freigeben: Vorschau auf stdout
    aus, fragen = _terminal(monkeypatch, True, "nein")
    assert freigabe_befehl.main(["freigeben", "s1", "--mandant", "firma-a"]) == 1 and len(fragen) == 1
    ausgabe = aus.getvalue() + capsys.readouterr().err
    _ohne_steuer(ausgabe)
    for teil in (*_ERSATZ, "firma-b: nicht bestanden", "Nichts geschrieben."):
        assert teil in ausgabe, (teil, ausgabe)
    # freigeben, was nicht geht (auch firma-a nicht bestanden): die Saetze des FreigabeFehler auf stderr
    fremd = (ergebnis_ordner(wurzel, "s1", "firma-b") / "ergebnis.json").read_bytes()
    (ergebnis_ordner(wurzel, "s1", "firma-a") / "ergebnis.json").write_bytes(fremd.replace(b"firma-b", b"firma-a"))
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert freigabe_befehl.main(["freigeben", "s1", "--mandant", "firma-a"]) == 1 and fragen == []
    ausgabe = aus.getvalue() + capsys.readouterr().err
    _ohne_steuer(ausgabe)
    assert "zitat-v0:U+001B[2J verdeckt" in ausgabe, ausgabe
    # zuruecknehmen: der Stand heute nennt den Satz der Bildpruefung
    freigabe_eintragen(wurzel, "s1", "firma-a")
    aus, fragen = _terminal(monkeypatch, True, "nein")
    assert freigabe_befehl.main(["zuruecknehmen", "s1"]) == 1 and len(fragen) == 1
    ausgabe = aus.getvalue() + capsys.readouterr().err
    _ohne_steuer(ausgabe)
    assert "U+001B" in ausgabe and "Nach dem Zurücknehmen" in ausgabe, ausgabe
    # liste: ein Skill-Ordner mit Steuerzeichen im Namen und der Satz der Bildpruefung
    (ablage.skills_ordner(wurzel) / "a‮b").mkdir()
    aus, _ = _terminal(monkeypatch, False)
    assert freigabe_befehl.main(["liste"]) == 0
    ausgabe = aus.getvalue() + capsys.readouterr().err
    _ohne_steuer(ausgabe)
    assert "aU+202Eb" in ausgabe and "U+001B" in ausgabe and "s1 | ungueltig" in ausgabe, ausgabe
    assert len(ausgabe.splitlines()) == 2, ausgabe                     # je Skill genau eine Zeile
    assert ordner.is_dir()


def test_fehler_der_argumente_ohne_steuerzeichen(monkeypatch: pytest.MonkeyPatch,
                                                 capsys: pytest.CaptureFixture) -> None:
    _terminal(monkeypatch, False)
    for aufruf in (["liste", "x\x1b[8m"], ["zuruecknehmen", "s1", "y‮z"], ["freigeben", "s1"],
                   ["un\x07bekannt"], []):
        assert freigabe_befehl.main(aufruf) == 2, aufruf
        fehler = capsys.readouterr().err
        _ohne_steuer(fehler)
        assert "usage:" in fehler and "Fehler:" in fehler, fehler
    freigabe_befehl.main(["liste", "x\x1b[8m"])
    fehler = capsys.readouterr().err
    zeilen = [z for z in fehler.splitlines() if "Fehler:" in z]
    assert len(zeilen) == 1 and "xU+001B[8m" in zeilen[0], fehler                   # der Fehler ist eine Zeile


def test_befehl_hat_genau_eine_ausgabe() -> None:
    baum = ast.parse((SKILLS_CODE / "freigabe_befehl.py").read_text(encoding="utf-8"))
    aufrufe = [k for k in ast.walk(baum) if isinstance(k, ast.Call) and isinstance(k.func, ast.Name)
               and k.func.id == "print"]
    assert len(aufrufe) == 1, [ast.unparse(k) for k in aufrufe]
    assert "anzeige" in ast.unparse(aufrufe[0])
    assert not {"unicodedata", "write", "writelines"} & (_importiert(baum) | _aufgerufen(baum))
    # die Hilfe sagt, dass genau die gezeigte Fassung freigegeben wird
    text = (SKILLS_CODE / "freigabe_befehl.py").read_text(encoding="utf-8")
    assert "jetzt in der Ablage liegt" not in text and "gezeigt" in (freigabe_befehl.__doc__ or "")
    for funktion in ("vorschau_mit_summe", "uebersicht"):                      # liefern schon gefilterte Zeilen
        assert "anzeige" in _aufgerufen(ast.parse(inspect.getsource(getattr(freigabe, funktion)))), funktion


# --- Quelltext -------------------------------------------------------------------------------


def _module() -> dict[str, ast.Module]:
    return {p.relative_to(REGIE).as_posix(): ast.parse(p.read_text(encoding="utf-8-sig"))
            for p in sorted(REGIE.rglob("*.py"))}


def _bezeichner(baum: ast.AST) -> set[str]:
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Name):
            namen.add(knoten.id)
        elif isinstance(knoten, ast.Attribute):
            namen.add(knoten.attr)
        elif isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            namen.add(knoten.name)
        elif isinstance(knoten, ast.alias):
            namen.update(n for n in (knoten.name.rsplit(".", 1)[-1], knoten.asname) if n)
        elif isinstance(knoten, ast.keyword) and knoten.arg:
            namen.add(knoten.arg)
    return namen


def _aufgerufen(baum: ast.AST) -> set[str]:
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Call):
            ziel = knoten.func
            namen.add(ziel.id if isinstance(ziel, ast.Name) else ziel.attr if isinstance(ziel, ast.Attribute) else "")
    return namen


def _importiert(baum: ast.AST) -> set[str]:
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen.update(a.name.rsplit(".", 1)[-1] for a in knoten.names)
        elif isinstance(knoten, ast.ImportFrom):
            namen.add((knoten.module or "").rsplit(".", 1)[-1])
            namen.update(a.name for a in knoten.names)
    return namen


GRAFIKSPEICHER = ("werkzeuge/medien.py", "spaces.marketing.claw", "bild_comfy")


def _verbotene(pfad: str, baum: ast.AST) -> set[str]:
    """Die Namen der Freigabe, die ``pfad`` nicht kennen darf. Erlaubt ist nur der Zugriff ``bild_comfy.freigeben`` in
    ``werkzeuge/medien.py``: Er leert den Grafikspeicher der Bilderzeugung und hat mit der Freigabe von Skills nichts zu
    tun. Er zaehlt nur, solange ``bild_comfy`` dort ueberall genau dieses Modul ist."""
    datei, paket, modul = GRAFIKSPEICHER
    herkunft = [(k.module, k.level, a.name, a.asname) for k in ast.walk(baum) if isinstance(k, ast.ImportFrom)
                for a in k.names if modul in (a.name, a.asname) or a.name == "*"]
    umgewidmet = [k for k in ast.walk(baum)
                  if isinstance(k, ast.Name) and k.id == modul and not isinstance(k.ctx, ast.Load)
                  or isinstance(k, ast.arg) and k.arg == modul
                  or isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and k.name == modul
                  or isinstance(k, ast.ExceptHandler) and k.name == modul
                  or isinstance(k, (ast.MatchAs, ast.MatchStar)) and k.name == modul
                  or isinstance(k, ast.MatchMapping) and k.rest == modul
                  or isinstance(k, ast.Import) and any(modul in (a.name, a.asname) for a in k.names)]
    if pfad == datei and herkunft == [(paket, 0, modul, None)] and not umgewidmet:
        class OhneZugriff(ast.NodeTransformer):
            def visit_Attribute(self, knoten: ast.Attribute) -> ast.AST:
                if (knoten.attr == "freigeben" and isinstance(knoten.ctx, ast.Load)
                        and isinstance(knoten.value, ast.Name) and knoten.value.id == modul):
                    return knoten.value
                return self.generic_visit(knoten)

        baum = OhneZugriff().visit(copy.deepcopy(baum))
    return _bezeichner(baum) & {"freigeben", "zuruecknehmen"}


def test_ausnahme_fuer_den_grafikspeicher_gilt_nur_genau_so() -> None:
    datei, holen = GRAFIKSPEICHER[0], "from spaces.marketing.claw import bild_comfy\n"
    assert not _verbotene(datei, ast.parse(holen + "x = dict(leeren=bild_comfy.freigeben)\nbild_comfy.freigeben()"))
    assert _verbotene("werkzeuge/bauen.py", ast.parse(holen + "bild_comfy.freigeben()"))
    for text in ("from spaces.marketing.claw.bild_comfy import freigeben",
                 "from spaces.marketing.claw.bild_comfy import freigeben as leeren",
                 "from spaces.marketing.claw import bild_comfy as b\nb.freigeben()",
                 "from spaces.video.regie.skills import freigabe as bild_comfy\nbild_comfy.freigeben()",
                 "from spaces.video.regie.skills import bild_comfy\nbild_comfy.freigeben()",
                 "import spaces.video.regie.skills.freigabe as bild_comfy\nbild_comfy.freigeben()",
                 "bild_comfy.freigeben()", holen + "from x import *\nbild_comfy.freigeben()",
                 *(holen + rest for rest in (
                     "from spaces.video.regie.skills import freigabe as bild_comfy\nbild_comfy.freigeben()",
                     "bild_comfy = freigabe\nbild_comfy.freigeben()", "def f(bild_comfy):\n    bild_comfy.freigeben()",
                     "bild_comfy.freigeben = 1", "freigabe.freigeben()", "a.bild_comfy.freigeben()", "freigeben()",
                     "def freigeben(): pass", "f(freigeben=1)", "bild_comfy.freigeben.freigeben()",
                     "bild_comfy.zuruecknehmen()", "bild_comfy.freigeben()\nfreigabe.freigeben()"))):
        assert _verbotene(datei, ast.parse(text)), text


# Das Quellenregister hat ein eigenes ``zuruecknehmen``. Erlaubt ist der Name dort nur, weil die beiden Module aus der
# Freigabe nichts holen ausser diesen Hilfen: weder das Modul selbst noch etwas, das eine Freigabe schreibt. Auch ueber
# ein drittes Modul nicht: Ihr ``zuruecknehmen`` ist immer der blosse Name aus ``quellenregister``.
QUELLENREGISTER = ("skills/quellenregister.py", "skills/quellen_befehl.py")
HILFEN_DER_FREIGABE = {"FreigabeFehler", "NICHT_LESBAR", "_datum_gueltig", "_json", "_marke_gueltig", "_zeigen",
                       "anzeige"}


def _aus_der_freigabe(baum: ast.AST) -> set[str]:
    """Was ``baum`` aus ``freigabe`` holt; das Modul selbst (oder alles) zaehlt als ``freigabe`` (oder ``*``). Ein
    Zugriff wie ``x.zuruecknehmen`` oder ``x.freigabe`` zaehlt immer, denn was ``x`` ist, sieht man ihm nicht an."""
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.ImportFrom):
            aus_ihr = (knoten.module or "").rsplit(".", 1)[-1] == "freigabe"
            aus_dem_register = (knoten.module, knoten.level) == ("quellenregister", 1)
            namen.update(a.name for a in knoten.names if aus_ihr or a.name in ("freigabe", "*")
                         or a.name == "zuruecknehmen" and not aus_dem_register)
        elif isinstance(knoten, ast.Import):
            namen.update("freigabe" for a in knoten.names if "freigabe" in a.name.split("."))
        elif isinstance(knoten, ast.Attribute) and knoten.attr in ("freigabe", "freigeben", "zuruecknehmen"):
            namen.add(knoten.attr)
    return namen


def test_ausnahme_fuer_das_quellenregister_gilt_nur_genau_so() -> None:
    assert _aus_der_freigabe(ast.parse("from .freigabe import anzeige\nfrom .grenzen import NAME")) == {"anzeige"}
    assert not _aus_der_freigabe(ast.parse("from .quellenregister import zuruecknehmen\nzuruecknehmen('a', 'b')"))
    for text in ("from .freigabe import zuruecknehmen", "from .freigabe import freigeben as f",
                 "from . import freigabe", "from . import freigabe as f", "from .freigabe import *", "from .x import *",
                 "import spaces.video.regie.skills.freigabe as f", "from .freigabe import _schreiben",
                 "freigabe.zuruecknehmen('a')", "import spaces.video.regie.skills as s\ns.freigabe.zuruecknehmen('a')",
                 "from . import freigabe_befehl as b\nb.zuruecknehmen('a')", "x = freigabe_befehl.freigabe",
                 "from .freigabe_befehl import zuruecknehmen", "from x.quellenregister import zuruecknehmen"):
        assert _aus_der_freigabe(ast.parse(text)) - HILFEN_DER_FREIGABE, text


def test_nur_freigabe_schreibt_die_datei() -> None:
    module = _module()
    assert "skills/freigabe.py" in module and "skills/freigabe_befehl.py" in module and len(module) > 10
    for pfad, baum in module.items():
        if pfad not in ("skills/freigabe.py", "skills/freigabe_befehl.py"):
            eigene = {"zuruecknehmen"} if pfad in QUELLENREGISTER else set()
            assert not _verbotene(pfad, baum) - eigene, pfad
            assert not eigene or not _aus_der_freigabe(baum) - HILFEN_DER_FREIGABE, pfad
        if pfad != "skills/ablage.py":
            texte = [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            assert not [t for t in texte if "freigaben.json" in t], pfad
        if pfad != "skills/freigabe.py":
            assert "freigaben_datei" not in _aufgerufen(baum), pfad
        if pfad != "skills/freigabe_befehl.py":
            assert "freigabe_befehl" not in _importiert(baum), pfad
    assert "freigaben_datei" in _aufgerufen(module["skills/freigabe.py"])
    assert ablage.freigaben_datei(Path("x")) == Path("x") / "freigaben.json"


def test_zuordnung_liest_stand_und_marke_nicht_mehr_direkt() -> None:
    baum = ast.parse((SKILLS_CODE / "zuordnung.py").read_text(encoding="utf-8"))
    zugriffe = [k for k in ast.walk(baum) if isinstance(k, ast.Attribute) and k.attr in ("stand", "mandant")]
    assert not [k for k in zugriffe if k.attr == "stand"]
    # .mandant nur am Auftrag und an der gueltigen Freigabe, nie an einem Skill
    fremd = [ast.unparse(k) for k in zugriffe if not (isinstance(k.value, ast.Name)
                                                       and k.value.id in ("auftrag", "freigabe"))]
    assert fremd == []
    # und der Probelauf-Schalter ist kein Feld des Auftrags
    from spaces.video.regie.skills.auftrag import Auftrag as AuftragKlasse
    assert "auch_entwurf" not in {f.name for f in dataclasses.fields(AuftragKlasse)}


# --- Probelauf -------------------------------------------------------------------------------


def test_probelauf_ist_gekennzeichnet_und_bleibt_in_der_marke(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")                   # Entwurf mit bestandener Bildpruefung
    auftrag = Auftrag(mandant="firma-a", skill="s1")
    z = zuordnen(auftrag, wurzel=wurzel, marke={}, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == ("s1", True)
    hinweis = "Probelauf: Skill s1 ist nicht freigegeben."
    aussehen = aussehen_waehlen(auftrag, z, wurzel=wurzel, marke={}, auch_entwurf=True)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill.name == "s1" and hinweise == [hinweis] and aussehen.probelauf is True
    aussehen = aussehen_waehlen(Auftrag(mandant="firma-a", foliensatz="s1"), Zuordnung(None, 6, "x"),
                                wurzel=wurzel, marke={}, auch_entwurf=True)
    skill, hinweise = aussehen.skill, aussehen.hinweise
    assert skill.name == "s1" and hinweise == [hinweis] and aussehen.probelauf is True
    # derselbe Skill freigegeben: kein Probelauf
    freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    z = zuordnen(auftrag, wurzel=wurzel, marke={}, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == ("s1", False)
    assert zuordnen(auftrag, wurzel=wurzel, marke={}).probelauf is False
    aussehen = aussehen_waehlen(auftrag, z, wurzel=wurzel, marke={}, auch_entwurf=True)
    assert (aussehen.hinweise, aussehen.probelauf) == ([], False)
    zuruecknehmen("s1", wurzel=wurzel)
    # im Probelauf bleibt die Marke aus dem Herkunftsblatt die Grenze
    with pytest.raises(ZuordnungFehler, match="Mandant"):
        zuordnen(Auftrag(mandant="firma-b", skill="s1"), wurzel=wurzel, marke={}, auch_entwurf=True)
    with pytest.raises(ZuordnungFehler, match="Entwurf"):
        zuordnen(auftrag, wurzel=wurzel, marke={})
    # ein allgemeiner Entwurf laeuft im Probelauf fuer jede Marke, als Probelauf gekennzeichnet
    skill_kopieren(wurzel, "s-alle", mandant="allgemein")
    z = zuordnen(Auftrag(mandant="firma-b", skill="s-alle"), wurzel=wurzel, marke={}, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == ("s-alle", True)
    # eine Freigabe, die nicht mehr gilt, ist im Probelauf ein Entwurf der Herkunftsmarke
    ordner = skill_kopieren(wurzel, "s-alt", mandant="firma-a")
    freigeben("s-alt", "firma-b", erwartet=_summe(wurzel, "s-alt"), heute=HEUTE, wurzel=wurzel)
    _ein_zeichen_mehr(ordner, "SKILL.md")
    bild_bestanden(ordner)
    z = zuordnen(Auftrag(mandant="firma-a", skill="s-alt"), wurzel=wurzel, marke={}, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == ("s-alt", True)
    with pytest.raises(ZuordnungFehler, match="danach geändert"):
        zuordnen(Auftrag(mandant="firma-b", skill="s-alt"), wurzel=wurzel, marke={})


# --- Fix-Runde 6: auch ein Skill mit leerem Stilblatt braucht fuer die Freigabe ein Ergebnis -------------------


def test_leeres_stilblatt_ohne_ergebnis_wird_nicht_freigegeben(wurzel: Path) -> None:
    ordner = skill_kopieren(wurzel, "leer", mandant="firma-a", bild=False)
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("leer", "firma-a", erwartet=_summe(wurzel, "leer"), heute=HEUTE, wurzel=wurzel)
    assert "Skill leer: Bildprüfung fehlt." in fehler.value.fehler, fehler.value.fehler
    assert not _datei(wurzel).exists()
    bild_bestanden(ordner, wurzel, mandanten=("firma-a",), marke={"akzent": "#123456"})
    assert freigeben("leer", "firma-a", erwartet=_summe(wurzel, "leer"), heute=HEUTE, wurzel=wurzel).mandant == \
        "firma-a"


def test_gelber_ersatz_akzent_wird_nicht_freigegeben(wurzel: Path) -> None:
    """Der Fall aus dem Review: Gelb auf hellem Grund als Ersatz-Akzent, kein Ordner bildpruefung."""
    ordner = skill_kopieren(wurzel, "gelb", mandant="firma-a", bild=False, akzent="#FFFF00", grund="hell")
    (ordner / "stilblatt.css").write_text("", encoding="utf-8")
    with pytest.raises(FreigabeFehler) as fehler:
        freigeben("gelb", "firma-a", erwartet=_summe(wurzel, "gelb"), heute=HEUTE, wurzel=wurzel)
    assert "Skill gelb: Bildprüfung fehlt." in fehler.value.fehler, fehler.value.fehler
    with pytest.raises(FreigabeFehler, match="Bildprüfung"):
        vorschau("gelb", "firma-a", wurzel)
    assert not _datei(wurzel).exists() and not ablage.bildpruefung_ordner(wurzel).exists()


# --- Schlusspruefung: zuruecknehmen nimmt einen ungueltigen Eintrag heraus -------------------------------------


def test_zuruecknehmen_entfernt_einen_ungueltigen_eintrag(wurzel: Path) -> None:
    skill_kopieren(wurzel, "s1", mandant="firma-a")
    gut = freigeben("s1", "firma-a", erwartet=_summe(wurzel, "s1"), heute=HEUTE, wurzel=wurzel)
    daten = _register(wurzel)
    daten["freigaben"]["alt"] = {"mandant": "9alt", "pruefsumme": "0" * 64, "datum": "2026-12-01"}
    _datei(wurzel).write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        freigaben_lesen(wurzel)
    vorher = _datei(wurzel).read_bytes()
    # ein anderer Eintrag laesst sich nicht entfernen, solange "alt" ungueltig ist; die Datei bleibt
    with pytest.raises(FreigabeFehler, match="Eintrag alt: Marke '9alt' ist ungültig"):
        zuruecknehmen("s1", wurzel=wurzel)
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        zuruecknehmen("gibt-es-nicht", wurzel=wurzel)
    assert _datei(wurzel).read_bytes() == vorher
    # der ungueltige selbst schon
    assert zuruecknehmen("alt", wurzel=wurzel) is True
    assert freigaben_lesen(wurzel) == {"s1": gut}


@pytest.mark.parametrize("inhalt", ['{"version": 1, "freigaben": {"alt": 7}}',
                                    '{"version": 1, "freigaben": {"alt": {"mandant": "x"}}, "mehr": 1}',
                                    '{"version": 2, "freigaben": {"alt": {}}}',
                                    '{"version": 1, "freigaben": {"alt": {}, "alt": {}}}', "{"])
def test_zuruecknehmen_nur_aus_wohlgeformtem_register(wurzel: Path, inhalt: str) -> None:
    _datei(wurzel).write_text(inhalt, encoding="utf-8")
    if inhalt == '{"version": 1, "freigaben": {"alt": 7}}':
        assert zuruecknehmen("alt", wurzel=wurzel) is True          # der Eintrag selbst darf kaputt sein
        assert _register(wurzel) == {"version": 1, "freigaben": {}}
        return
    with pytest.raises(FreigabeFehler, match="nicht lesbar"):
        zuruecknehmen("alt", wurzel=wurzel)
    assert _datei(wurzel).read_text(encoding="utf-8") == inhalt

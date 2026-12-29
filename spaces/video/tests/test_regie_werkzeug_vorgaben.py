"""Vorgaben eines Laufs: Setup, Zuordnung, Bildpruefung je Marke, Bauplan und Material, ohne Modell und ohne Netz.

Skills liegen in einer Ablage unter ``tmp_path`` (``skill_kopieren``), Setup, Marke, Material und Bildpruefung sind
Attrappen, die jeden Aufruf vermerken. Rendern kommt nirgends vor.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil
import pytest

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.rowboat.deploy.headless.auftraege import konzept_lesen
from spaces.video.regie.skills.skill import skill_laden
from spaces.video.regie.werkzeuge import probe_prozess
from spaces.video.regie.werkzeuge import vorgaben as modul
from spaces.video.regie.werkzeuge.lauf import Lauf, LaufFehler
from spaces.video.regie.werkzeuge.vorgaben import (GEAENDERT, QUELLEN_GEAENDERT, Bausteine, aussehen_des_laufs,
                                                   eigenes_konzept, eingabe, material, material_erneuern,
                                                   skill_des_laufs, vorbereiten, vorgaben)
from spaces.video.tests.regie_skill_hilfe import BILDSTIL, bild_bestanden, freigabe_eintragen, skill_kopieren
from spaces.video.tests.regie_werkzeug_hilfe import (AUFTRAG, QUELLE_1, QUELLE_2, QUELLEN_KOPF, QUELLTEXTE,
                                                     bestand_ordner, bildlauf, fachlauf, lauf_anlegen,
                                                     lauf_vorbereiten, malen, quelle_eintragen, quelle_schreiben)

FREI = "freigegeben"
MARKE = {"akzent": "#1F6FEB", "schrift_anzeige": "manrope", "schrift_text": "manrope", "logo": "", "grund_art": "hell"}
SETUP: dict[str, Any] = {"foliensatz": None, "figur": None, "ohne_figur": True, "stimme": None,
                         "bild_ordner": ["screens"], "code_ordner": [], "skills": {}, "hinweise": [],
                         "figuren_gesperrt": []}
FIGUR = {"kennung": "robo", "name": "Robo", "schild": "KI-Figur", "nennung": "", "quelle": "haus", "fassung": ""}
UMGEBUNG = ("VIDEO_SKILL_ABLAGE", "WERKBANK_FIGUR", "WERKBANK_ERKLAER", "WERKBANK_STIMME", "TON_ELEVENLABS_STIMMEN",
            "TON_STIMMEN_ORDNER", "MARKETING_BILD_URL", "MARKETING_BILD_KEY", "WERKBANK_ROWBOAT_QUELLEN")


@pytest.fixture(autouse=True)
def umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nichts vom Rechner: keine Ablage, keine Stimmen, die Rowboat-Ablage unter ``tmp_path``."""
    for name in UMGEBUNG:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "rowboat" / "knowledge" / "companys"))


@pytest.fixture
def ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ort = tmp_path / "ablage"
    ort.mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(ort))
    return ort


@dataclasses.dataclass
class Attrappe:
    """Alle Bausteine; ``aufrufe`` haelt je Aufruf ``(Baustein, *Argumente)``. Die Probe legt ohne ``probe_satz`` ein
    bestandenes Ergebnis ab, wie die echte; ``probe_ohne_ergebnis`` behauptet nur, bestanden zu haben."""

    ablage: Path | None = None
    setup: dict | None = dataclasses.field(default_factory=lambda: dict(SETUP))
    marke: dict = dataclasses.field(default_factory=lambda: dict(MARKE))
    probe_satz: str | None = None
    probe_ohne_ergebnis: bool = False
    kontext: Kontext = dataclasses.field(default_factory=lambda: Kontext(
        [Dokument("Marke.md", "Wir liefern 12 Schichten.", "marke")], ["1 Datei nicht gelesen"]))
    aufrufe: list[tuple] = dataclasses.field(default_factory=list)

    def bausteine(self) -> Bausteine:
        return Bausteine(setup_holen=self._setup, marke=self._marke, kontext=self._kontext, probe=self._probe)

    def namen(self) -> list[str]:
        return [aufruf[0] for aufruf in self.aufrufe]

    def proben(self) -> list[tuple]:
        return [aufruf[1:] for aufruf in self.aufrufe if aufruf[0] == "probe"]

    def _setup(self, mandant: str) -> dict | None:
        self.aufrufe.append(("setup", mandant))
        return self.setup

    def _marke(self, mandant: str) -> dict:
        self.aufrufe.append(("marke", mandant))
        return dict(self.marke)

    def _kontext(self, mandant: str, frage: str, *, konzept_pfad: str | None = None) -> Kontext:
        self.aufrufe.append(("kontext", mandant, frage, konzept_pfad))
        return self.kontext

    def _probe(self, name: str, mandant: str, marke: dict | None, ordner: Path) -> str | None:
        self.aufrufe.append(("probe", name, mandant, marke, ordner))
        if self.probe_satz is None and not self.probe_ohne_ergebnis:
            assert self.ablage is not None
            bild_bestanden(self.ablage / "skills" / name, mandanten=(mandant,), marke=marke)
        return self.probe_satz


def konzept(szenen: int = 8, **felder: Any) -> dict:
    """Ein gueltiges Videokonzept in der Form von Rowboat."""
    return {"thema": " Übergabe im Schichtbetrieb ", "zielgruppe": "Teams", "minuten": 4, "hook": "Was fehlt?",
            "kernaussage": "Eine Übergabe braucht drei Punkte. ", "abschluss": " Morgen anfangen.", "auftrag": None,
            "stufen": [{"name": "Teil", "szenen": [{"kurz": f"Szene {n}", "bildart": "slide"}
                                                   for n in range(1, szenen + 1)]}]} | felder


def konzept_ablegen(tmp_path: Path, video: object, name: str = "uebergabe-plan.html") -> Path:
    """Die Konzeptdatei, wie Rowboat sie schreibt, unter ``knowledge/Konzepte/``."""
    ordner = tmp_path / "rowboat" / "knowledge" / "Konzepte"
    ordner.mkdir(parents=True, exist_ok=True)
    block = json.dumps({"art": "videokonzept", "bezuege": [], "video": video}, ensure_ascii=False)
    datei = ordner / name
    datei.write_text(f'<html><body><script type="application/json" id="rowboat-konzept">{block}</script></body></html>',
                     encoding="utf-8")
    return datei


def zuordnung_ablegen(ablage: Path, **daten: Any) -> None:
    (ablage / "zuordnung.json").write_text(json.dumps({"version": 1} | daten), encoding="utf-8")


def gliederung_annehmen(lauf: Lauf) -> None:
    lauf.aendern(lambda stand: stand.update(konzept=stand["konzept"] or konzept(), gliederung={"titel": "T"}))


# --- Bildpruefung zuerst ---------------------------------------------------------------------


def test_probe_laeuft_zuerst_wenn_das_ergebnis_fehlt(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage)
    echt = modul.zuordnen

    def zuordnen(*args: Any, **kwargs: Any) -> Any:
        attrappe.aufrufe.append(("zuordnen",))
        return echt(*args, **kwargs)

    monkeypatch.setattr(modul, "zuordnen", zuordnen)
    vorbereiten(lauf, attrappe.bausteine())

    assert [name for name in attrappe.namen() if name in ("probe", "zuordnen")] == ["probe", "zuordnen"]
    assert attrappe.proben() == [("erklaer-a", "firma-a", MARKE, lauf.ordner)]
    skill = skill_laden(ablage / "skills" / "erklaer-a")
    daten = vorgaben(lauf)
    assert daten["skill"] == {"name": "erklaer-a", "pruefsumme": skill.pruefsumme, "stufe": 1,
                              "grund": "Der Auftrag nennt Skill erklaer-a."}
    assert daten["aussehen"] == {"name": "erklaer-a", "pruefsumme": skill.pruefsumme}
    assert daten["probe"] is False and daten["marke"] == MARKE
    assert daten["bauplan"]["skill"] == "erklaer-a" and daten["bauplan"]["ziel_s"] == AUFTRAG["minuten"] * 60
    zeilen = [json.loads(z) for z in (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [zeile["art"] for zeile in zeilen] == ["bildpruefung", "vorbereitet"]
    assert (zeilen[0]["skill"], zeilen[0]["bestanden"], zeilen[0]["satz"]) == ("erklaer-a", True, None)


def test_durchgefallene_probe_beendet_mit_ihrem_satz(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",))
    skill_kopieren(ablage, "ersatz", stand=FREI, marke=MARKE)
    zuordnung_ablegen(ablage, standard={"firma-a": {"erklaervideo": "ersatz"}})
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage, probe_satz="Probe-Folie zahl-v1: Text läuft über.")

    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())

    assert str(fehler.value) == "Probe-Folie zahl-v1: Text läuft über."
    assert len(attrappe.proben()) == 1
    assert not (lauf.ordner / "vorgaben.json").exists() and not (lauf.ordner / "material.json").exists()
    with pytest.raises(LaufFehler):
        vorgaben(lauf)


def test_probe_ohne_ergebnis_gilt_nicht_als_bestanden(tmp_path: Path, ablage: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """Nach der Probe entscheidet allein die Ablage, nicht die Antwort des Bausteins."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage, probe_ohne_ergebnis=True)
    with pytest.raises(LaufFehler, match="^Skill erklaer-a: Bildprüfung fehlt für Marke firma-a"):
        vorbereiten(lauf, attrappe.bausteine())
    assert len(attrappe.proben()) == 1


def test_geaenderte_markenwerte_lassen_neu_pruefen(tmp_path: Path, ablage: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    neu = MARKE | {"akzent": "#0B7A4B"}
    attrappe = Attrappe(ablage, marke=neu)
    vorbereiten(lauf, attrappe.bausteine())
    assert [aufruf[:3] for aufruf in attrappe.proben()] == [("erklaer-a", "firma-a", neu)]
    assert vorgaben(lauf)["marke"] == neu


def test_ergebnis_einer_anderen_marke_zaehlt_nicht(tmp_path: Path, ablage: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Dieselben Werte, aber geprueft fuer ``firma-b``: fuer ``firma-a`` wird trotzdem geprobt."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",), marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    assert [aufruf[:2] for aufruf in attrappe.proben()] == [("erklaer-a", "firma-a")]


def test_bestandenes_ergebnis_ohne_neue_probe(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.proben() == []
    assert vorgaben(lauf)["skill"]["name"] == "erklaer-a"


@pytest.mark.parametrize(("auftrag", "setup", "zuordnung", "stufe"), [
    ({"art": "art-a"}, {}, {}, 3),
    ({}, {}, {"muster": [{"muster": "*übergabe*", "skill": "erklaer-a", "mandanten": ["firma-a"]}]}, 4),
    ({}, {}, {"standard": {"firma-a": {"erklaervideo": "erklaer-a"}}}, 5),
    ({}, {"skills": {"erklaervideo": "erklaer-a"}}, {}, 5),
])
def test_jeder_weg_zum_skill_wird_vorher_geprueft(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch,
                                                  auftrag: dict, setup: dict, zuordnung: dict, stufe: int) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, art="art-a", bild_fuer=("firma-b",))
    if zuordnung:
        zuordnung_ablegen(ablage, **zuordnung)
    lauf = lauf_anlegen(tmp_path, monkeypatch, **auftrag)
    attrappe = Attrappe(ablage, setup=SETUP | setup)
    vorbereiten(lauf, attrappe.bausteine())
    assert [aufruf[0] for aufruf in attrappe.proben()] == ["erklaer-a"]
    daten = vorgaben(lauf)
    assert (daten["skill"]["name"], daten["skill"]["stufe"]) == ("erklaer-a", stufe)


def test_setup_skill_ersetzt_den_standard_der_datei(tmp_path: Path, ablage: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Standard der Datei gilt dann fuer diesen Lauf nicht, also wird er auch nicht geprobt."""
    skill_kopieren(ablage, "aus-setup", mandant="firma-a", stand=FREI, marke=MARKE)
    skill_kopieren(ablage, "aus-datei", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",))
    zuordnung_ablegen(ablage, standard={"firma-a": {"erklaervideo": "aus-datei"}})
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "aus-setup"}})
    vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.proben() == [] and vorgaben(lauf)["skill"]["name"] == "aus-setup"


OHNE_BILD = ("firma-b",)     # Bildpruefung nur fuer eine andere Marke: fuer firma-a fehlt sie


def _geprobt(attrappe: Attrappe) -> list[str]:
    return [aufruf[0] for aufruf in attrappe.proben()]


def test_genannter_skill_laesst_nichts_anderes_pruefen(tmp_path: Path, ablage: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("genannt", "gleiche-art", "aus-setup", "aus-muster"):
        skill_kopieren(ablage, name, mandant="firma-a", stand=FREI, art="art-a", bild_fuer=OHNE_BILD)
    zuordnung_ablegen(ablage, muster=[{"muster": "*", "skill": "aus-muster", "mandanten": ["firma-a"]}])
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="genannt", art="art-a")
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "aus-setup"}})
    vorbereiten(lauf, attrappe.bausteine())
    assert _geprobt(attrappe) == ["genannt"] and vorgaben(lauf)["skill"]["name"] == "genannt"


@pytest.mark.parametrize("bild_fuer", [("firma-a",), OHNE_BILD])
def test_treffer_ueber_die_art_laesst_den_standard_ungeprueft(tmp_path: Path, ablage: Path,
                                                              monkeypatch: pytest.MonkeyPatch,
                                                              bild_fuer: tuple[str, ...]) -> None:
    """Ein Skill der Marke geht bei der Art auch dem gleichen fuer alle vor."""
    skill_kopieren(ablage, "passt", mandant="firma-a", stand=FREI, art="art-a", bild_fuer=bild_fuer, marke=MARKE)
    skill_kopieren(ablage, "fuer-alle", stand=FREI, art="art-a", bild_fuer=OHNE_BILD)
    skill_kopieren(ablage, "aus-setup", mandant="firma-a", stand=FREI, art="art-b", bild_fuer=OHNE_BILD)
    lauf = lauf_anlegen(tmp_path, monkeypatch, art="art-a")
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "aus-setup"}})
    vorbereiten(lauf, attrappe.bausteine())
    assert _geprobt(attrappe) == ([] if bild_fuer == ("firma-a",) else ["passt"])
    assert (vorgaben(lauf)["skill"]["name"], vorgaben(lauf)["skill"]["stufe"]) == ("passt", 3)


def test_unbrauchbarer_skill_der_art_sperrt_die_spaeteren_stufen_nicht(tmp_path: Path, ablage: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "fremd", mandant="firma-b", stand=FREI, art="art-a", bild_fuer=OHNE_BILD)
    skill_kopieren(ablage, "entwurf", mandant="firma-a", art="art-a", bild_fuer=OHNE_BILD)
    skill_kopieren(ablage, "aus-setup", mandant="firma-a", stand=FREI, art="art-b", bild_fuer=OHNE_BILD)
    lauf = lauf_anlegen(tmp_path, monkeypatch, art="art-a")
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "aus-setup"}})
    vorbereiten(lauf, attrappe.bausteine())
    assert _geprobt(attrappe) == ["aus-setup"] and vorgaben(lauf)["skill"]["stufe"] == 5


def test_mehrere_skills_der_art_enden_ohne_pruefung(tmp_path: Path, ablage: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Lauf endet so oder so, also ohne einen einzigen Render."""
    for name in ("eins", "zwei"):
        skill_kopieren(ablage, name, mandant="firma-a", stand=FREI, art="art-a", bild_fuer=OHNE_BILD)
    attrappe = Attrappe(ablage)
    with pytest.raises(LaufFehler, match="Skills: eins, zwei. Bitte im Auftrag einen Skill nennen"):
        vorbereiten(lauf_anlegen(tmp_path, monkeypatch, art="art-a"), attrappe.bausteine())
    assert attrappe.proben() == []


def test_nur_das_erste_passende_muster_wird_geprueft(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("erstes", "zweites", "aus-setup"):
        skill_kopieren(ablage, name, mandant="firma-a", stand=FREI, bild_fuer=OHNE_BILD)
    zuordnung_ablegen(ablage, muster=[{"muster": "passt-nicht", "skill": "zweites", "mandanten": ["firma-a"]},
                                      {"muster": "*übergabe*", "skill": "erstes", "mandanten": ["firma-a"]},
                                      {"muster": "*", "skill": "zweites", "mandanten": ["firma-a"]}])
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "aus-setup"}})
    vorbereiten(lauf, attrappe.bausteine())
    assert _geprobt(attrappe) == ["erstes"] and vorgaben(lauf)["skill"]["stufe"] == 4


@pytest.mark.parametrize(("im_auftrag", "im_setup", "geprobt", "aussehen"), [
    ("folien-a", "folien-b", ["folien-a"], "folien-a"),
    ("erklaer", "folien-b", ["folien-b"], "folien-b"),        # Wert des Hauses
    ("gibt-es-nicht", "folien-b", ["folien-b"], "folien-b"),
    ("fremd", "folien-b", ["folien-b"], "folien-b"),          # nicht nutzbar: dann gilt der des Setups
    (None, "standard", [], "erklaer-a"),
])
def test_nur_der_foliensatz_der_gilt_wird_geprueft(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch,
                                                   im_auftrag: str | None, im_setup: str, geprobt: list[str],
                                                   aussehen: str) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    for name, mandant in (("folien-a", "firma-a"), ("folien-b", "firma-a"), ("fremd", "firma-b")):
        skill_kopieren(ablage, name, mandant=mandant, stand=FREI, bild_fuer=OHNE_BILD)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", foliensatz=im_auftrag)
    attrappe = Attrappe(ablage, setup=SETUP | {"foliensatz": im_setup})
    vorbereiten(lauf, attrappe.bausteine())
    assert _geprobt(attrappe) == geprobt and vorgaben(lauf)["aussehen"]["name"] == aussehen


def test_fremder_skill_wird_nie_geprueft(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scheitert ein genannter Skill an der Markengrenze, endet der Lauf, auch ohne Bildpruefung des Foliensatzes."""
    skill_kopieren(ablage, "fremd", mandant="firma-b", stand=FREI, bild_fuer=OHNE_BILD)
    skill_kopieren(ablage, "folien-a", mandant="firma-a", stand=FREI, bild_fuer=OHNE_BILD)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="fremd", foliensatz="folien-a")
    attrappe = Attrappe(ablage)
    with pytest.raises(LaufFehler, match="gehört einem anderen Mandanten"):
        vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.proben() == []


def test_allgemein_ohne_setup_und_ohne_werte(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", stand=FREI, bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, mandant="allgemein", skill="erklaer-a")
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.namen() == ["probe", "kontext"]
    assert attrappe.proben() == [("erklaer-a", "allgemein", None, lauf.ordner)]
    daten = vorgaben(lauf)
    assert daten["marke"] is None and daten["firma"] == "" and daten["skill"]["name"] == "erklaer-a"
    skill = skill_des_laufs(lauf)
    assert skill is not None and skill.name == "erklaer-a"


# --- Entwurf und Probe -----------------------------------------------------------------------


def test_entwurf_nur_mit_einstellung(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "roh", mandant="firma-a", marke=MARKE)
    ohne = lauf_anlegen(tmp_path, monkeypatch, skill="roh")
    with pytest.raises(LaufFehler, match="Skill roh ist ein Entwurf, nicht freigegeben"):
        vorbereiten(ohne, Attrappe(ablage).bausteine())
    mit = lauf_anlegen(tmp_path, monkeypatch, skill="roh", auch_entwurf=True)
    vorbereiten(mit, Attrappe(ablage).bausteine())
    assert vorgaben(mit)["probe"] is True
    assert [s and s.name for s in (skill_des_laufs(mit), aussehen_des_laufs(mit))] == ["roh", "roh"]


def test_nie_gepruefter_entwurf_wird_nur_mit_einstellung_geprueft(tmp_path: Path, ablage: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "roh", mandant="firma-a", bild=False)
    attrappe = Attrappe(ablage)
    with pytest.raises(LaufFehler):
        vorbereiten(lauf_anlegen(tmp_path, monkeypatch, skill="roh"), attrappe.bausteine())
    assert attrappe.proben() == []
    mit = lauf_anlegen(tmp_path, monkeypatch, skill="roh", auch_entwurf=True)
    vorbereiten(mit, attrappe.bausteine())
    assert [aufruf[0] for aufruf in attrappe.proben()] == ["roh"] and vorgaben(mit)["probe"] is True


def test_foliensatz_als_entwurf_macht_den_lauf_zur_probe(tmp_path: Path, ablage: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    skill_kopieren(ablage, "roh", mandant="firma-a", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", foliensatz="roh", auch_entwurf=True)
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    daten = vorgaben(lauf)
    assert (daten["skill"]["name"], daten["aussehen"]["name"], daten["probe"]) == ("erklaer-a", "roh", True)
    assert "Probelauf: Skill roh ist nicht freigegeben." in daten["hinweise"]


def test_foliensatz_aus_dem_setup_gibt_das_aussehen(tmp_path: Path, ablage: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    skill_kopieren(ablage, "folien-a", mandant="firma-a", stand=FREI, bild_fuer=("firma-b",))
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    attrappe = Attrappe(ablage, setup=SETUP | {"foliensatz": "folien-a"})
    vorbereiten(lauf, attrappe.bausteine())
    assert [aufruf[0] for aufruf in attrappe.proben()] == ["folien-a"]
    aussehen = aussehen_des_laufs(lauf)
    assert vorgaben(lauf)["aussehen"]["name"] == "folien-a" and aussehen is not None and aussehen.name == "folien-a"


# --- Setup -----------------------------------------------------------------------------------


def test_setup_nicht_lesbar_haelt(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    attrappe = Attrappe(ablage, setup={"nicht_lesbar": True})
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == ("Das Video-Setup der Marke ist nicht lesbar. Der Lauf beginnt erst, wenn es lesbar "
                                 "ist.")
    assert not (lauf.ordner / "vorgaben.json").exists()


def test_ohne_ablage_wie_heute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    attrappe = Attrappe()
    vorbereiten(lauf, attrappe.bausteine())
    daten = vorgaben(lauf)
    assert set(daten) == {"marke", "skill", "aussehen", "probe", "bauplan", "stimme", "figur", "bild_ordner",
                          "code_ordner", "firma", "hinweise"}
    assert daten["skill"] is None and daten["bauplan"] is None and daten["aussehen"] is None
    assert daten["probe"] is False and attrappe.proben() == []
    assert any("keine Ablage" in satz for satz in daten["hinweise"])
    assert skill_des_laufs(lauf) is None and aussehen_des_laufs(lauf) is None


def test_ordner_aus_dem_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Leer heisst keine, ``null`` heisst alle wie heute (kein Setup)."""
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(lauf, Attrappe(setup=SETUP | {"bild_ordner": ["screens", "logos"]}).bausteine())
    assert vorgaben(lauf)["bild_ordner"] == ["logos", "screens"] and vorgaben(lauf)["code_ordner"] == []
    vorbereiten(lauf, Attrappe(setup=None).bausteine())
    assert vorgaben(lauf)["bild_ordner"] is None and vorgaben(lauf)["code_ordner"] is None


def test_figur(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    setup = SETUP | {"ohne_figur": False, "figur": FIGUR}
    vorbereiten(lauf, Attrappe(setup=setup).bausteine())
    assert vorgaben(lauf)["figur"] == "robo"

    eigene = FIGUR | {"quelle": "ablage", "fassung": "0123456789abcdef"}
    vorbereiten(lauf, Attrappe(setup=setup | {"figur": eigene}).bausteine())
    daten = vorgaben(lauf)
    assert daten["figur"] is None
    assert "Die eigene Figur der Marke zeigt dieser Weg noch nicht." in daten["hinweise"]

    vorbereiten(lauf, Attrappe(setup=SETUP | {"hinweise": ["figur_nicht_mehr_erlaubt"]}).bausteine())
    assert "Die gewählte Figur ist nicht mehr freigegeben, das Video läuft ohne Figur." in vorgaben(lauf)["hinweise"]


def test_unbekannter_hinweis_des_setups_steht_im_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    caplog: pytest.LogCaptureFixture) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    setup = SETUP | {"hinweise": ["skill_nicht_gemeldet", "ganz_neu"], "stimme": "geheim"}
    with caplog.at_level("WARNING", logger=modul.__name__):
        vorbereiten(lauf, Attrappe(setup=setup).bausteine())
    [zeile] = [eintrag.getMessage() for eintrag in caplog.records if eintrag.name == modul.__name__]
    assert "ganz_neu" in zeile and "skill_nicht_gemeldet" not in zeile and "geheim" not in zeile
    assert not any("ganz_neu" in satz for satz in vorgaben(lauf)["hinweise"])


def test_stimme_nur_mit_einstellung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.setenv("TON_ELEVENLABS_STIMMEN", json.dumps({"standard": "abcdefgh1234", "klar": "abcdefgh5678"}))
    stumm = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(stumm, Attrappe(setup=SETUP | {"stimme": "unbekannt"}).bausteine())
    assert vorgaben(stumm)["stimme"] == "stumm"

    lauf = lauf_anlegen(tmp_path, monkeypatch, stimme="setup")
    vorbereiten(lauf, Attrappe(setup=SETUP | {"stimme": "klar"}).bausteine())
    assert vorgaben(lauf)["stimme"] == "klar"
    vorbereiten(lauf, Attrappe().bausteine())
    assert vorgaben(lauf)["stimme"] == "standard"
    for name in ("unbekannt", "konto:AbCdEfGh1234"):
        with pytest.raises(LaufFehler) as fehler:
            vorbereiten(lauf, Attrappe(setup=SETUP | {"stimme": name}).bausteine())
        assert name in str(fehler.value)


# --- Konzept und Material --------------------------------------------------------------------


def test_konzept_aus_datei_wird_geprueft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video = konzept(szenen=7)
    datei = konzept_ablegen(tmp_path, video)
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(datei))
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, Attrappe().bausteine())
    assert str(fehler.value) == konzept_lesen.video_pruefen_objekt(video)
    assert "7" in str(fehler.value) and lauf.stand()["konzept"] is None


@pytest.mark.parametrize("absolut", [True, False])
def test_konzept_aus_datei_steht_im_stand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, absolut: bool) -> None:
    video = konzept()
    datei = konzept_ablegen(tmp_path, video)
    rel = "knowledge/Konzepte/uebergabe-plan.html"
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(datei) if absolut else rel)
    attrappe = Attrappe()
    vorbereiten(lauf, attrappe.bausteine())
    assert lauf.stand()["konzept"] == video
    [(_, mandant, frage, pfad)] = [a for a in attrappe.aufrufe if a[0] == "kontext"]
    assert mandant == "firma-a" and Path(pfad) == Path(rel)
    assert "Übergabe im Schichtbetrieb" in frage and "Szene 1" in frage and "Szene 8" in frage
    assert eigenes_konzept(lauf) is False
    assert eingabe(lauf) == {"thema": "Übergabe im Schichtbetrieb", "zielgruppe": "Teams", "minuten": 4,
                             "beschreibung": "Eine Übergabe braucht drei Punkte.\n\nMorgen anfangen.",
                             "konzept": video}


def test_konzept_nicht_lesbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fehlt die Datei oder liegt sie nicht im Ordner der Konzepte, ein kurzer Satz ohne Pfad."""
    draussen = tmp_path / "geheim" / "plan.html"
    draussen.parent.mkdir()
    draussen.write_bytes(konzept_ablegen(tmp_path, konzept()).read_bytes())
    for pfad in (tmp_path / "rowboat" / "knowledge" / "Konzepte" / "fehlt.html", draussen, "../geheim/plan.html"):
        lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(pfad))
        with pytest.raises(LaufFehler) as fehler:
            vorbereiten(lauf, Attrappe().bausteine())
        assert "nicht lesbar" in str(fehler.value) and "geheim" not in str(fehler.value)
        assert str(tmp_path) not in str(fehler.value)


def test_konzeptname_waehlt_das_muster(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Konzeptname ist der Dateiname ohne Endung, die Minuten kommen aus dem Konzept."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    zuordnung_ablegen(ablage, muster=[{"muster": "uebergabe-*n", "skill": "erklaer-a", "mandanten": ["firma-a"]}])
    datei = konzept_ablegen(tmp_path, konzept(minuten=5))
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(datei))
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    daten = vorgaben(lauf)
    assert daten["skill"]["stufe"] == 4 and daten["bauplan"]["ziel_s"] == 300


def test_marke_kommt_nie_aus_dem_konzept(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", stand=FREI, bild_fuer=("firma-b",))
    datei = konzept_ablegen(tmp_path, konzept(firma="firma-b", marke="firma-b", mandant="firma-b"))
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(datei), skill="erklaer-a")
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.namen() == ["setup", "marke", "probe", "kontext"]
    marken = {aufruf[2] if aufruf[0] == "probe" else aufruf[1] for aufruf in attrappe.aufrufe}
    assert marken == {"firma-a"}
    assert vorgaben(lauf)["firma"] == "firma-a"


def test_material_und_eingabe_ohne_konzept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, beschreibung="Bitte mit einem Beispiel.")
    attrappe = Attrappe()
    vorbereiten(lauf, attrappe.bausteine())
    kontext = material(lauf)
    assert isinstance(kontext, Kontext)
    assert [(d.name, d.text) for d in kontext.dokumente] == [("Marke.md", "Wir liefern 12 Schichten.")]
    assert kontext.hinweise == ["1 Datei nicht gelesen"]
    assert attrappe.aufrufe[-1] == ("kontext", "firma-a", f"{AUFTRAG['thema']}\nBitte mit einem Beispiel.", None)
    assert eigenes_konzept(lauf) is True
    assert eingabe(lauf) == AUFTRAG | {"beschreibung": "Bitte mit einem Beispiel.", "konzept": None}
    lauf.aendern(lambda stand: stand.update(konzept=konzept()))
    assert eingabe(lauf)["konzept"] == konzept() and eingabe(lauf)["thema"] == AUFTRAG["thema"]


def test_vor_dem_vorbereiten_ein_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad="knowledge/Konzepte/x.html")
    for lesen in (vorgaben, material, skill_des_laufs, aussehen_des_laufs, eingabe):
        with pytest.raises(LaufFehler, match="noch nicht vorbereitet"):
            lesen(lauf)


@pytest.mark.parametrize("anzahl", [7, 16])
def test_bauplan_ohne_moegliches_konzept_haelt(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch,
                                               anzahl: int) -> None:
    """Die Form von Rowboat nimmt nur 8 bis 15 Szenen. Heute laesst das Schema der Skills nichts anderes zu, darum ist
    der Bauplan hier gestellt. Mit einem Konzept des Betreibers gilt die Regel nicht."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    monkeypatch.setattr(modul, "bauplan_fuer", lambda auftrag, skill: {"szenen": [{"nr": n} for n in range(anzahl)]})
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    with pytest.raises(LaufFehler, match=rf"\b{anzahl} Szenen"):
        vorbereiten(lauf, Attrappe(ablage).bausteine())
    datei = konzept_ablegen(tmp_path, konzept())
    mit_konzept = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", konzept_pfad=str(datei))
    vorbereiten(mit_konzept, Attrappe(ablage).bausteine())
    assert len(vorgaben(mit_konzept)["bauplan"]["szenen"]) == anzahl


def test_firma_aus_dem_lauf_sonst_mandant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for auftrag, erwartet in (({"firma": "Musterfirma GmbH"}, "Musterfirma GmbH"), ({}, "firma-a"),
                              ({"mandant": "allgemein"}, ""),
                              ({"mandant": "allgemein", "firma": "Musterfirma"}, "Musterfirma")):
        lauf = lauf_anlegen(tmp_path, monkeypatch, **auftrag)
        vorbereiten(lauf, Attrappe().bausteine())
        assert vorgaben(lauf)["firma"] == erwartet


# --- Aenderungen waehrend des Laufs ----------------------------------------------------------


def test_vor_der_gliederung_gelten_die_neuen_werte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(lauf, Attrappe().bausteine())
    neu = MARKE | {"akzent": "#0B7A4B"}
    vorbereiten(lauf, Attrappe(marke=neu).bausteine())
    assert vorgaben(lauf)["marke"] == neu


def _markenwerte(attrappe: Attrappe, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attrappe.marke["akzent"] = "#0B7A4B"


def _figur(attrappe: Attrappe, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attrappe.setup = SETUP | {"ohne_figur": False, "figur": FIGUR}


def _anderer_skill(attrappe: Attrappe, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "zweiter", mandant="firma-a", stand=FREI, marke=MARKE)
    zuordnung_ablegen(ablage, standard={"firma-a": {"erklaervideo": "zweiter"}})


def _anderer_inhalt(attrappe: Attrappe, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = ablage / "skills" / "erklaer-a"
    with (ordner / "SKILL.md").open("a", encoding="utf-8", newline="\n") as datei:
        datei.write("\nNoch ein Satz.\n")
    bild_bestanden(ordner, mandanten=("firma-b",))     # fuer firma-a waere eine neue Probe faellig
    freigabe_eintragen(ablage, "erklaer-a", "firma-a")


def _anderer_bauplan(attrappe: Attrappe, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    echt = modul.bauplan_fuer
    monkeypatch.setattr(modul, "bauplan_fuer", lambda auftrag, skill: echt(auftrag, skill) | {"ziel_s": 200})


@pytest.mark.parametrize("aendern", [_markenwerte, _figur, _anderer_skill, _anderer_inhalt, _anderer_bauplan])
def test_aenderung_nach_der_gliederung_haelt(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch,
                                             aendern: Any) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    zuordnung_ablegen(ablage, standard={"firma-a": {"erklaervideo": "erklaer-a"}})
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    gliederung_annehmen(lauf)
    vorbereiten(lauf, attrappe.bausteine())            # nichts geaendert: der Lauf geht weiter
    vorher = (lauf.ordner / "vorgaben.json").read_bytes()

    aendern(attrappe, ablage, monkeypatch)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == GEAENDERT
    assert GEAENDERT == "Skill oder Marke haben sich seit Beginn des Laufs geändert. Bitte einen neuen Lauf anlegen."
    assert (lauf.ordner / "vorgaben.json").read_bytes() == vorher
    assert attrappe.proben() == []                     # ein Lauf, der ohnehin haelt, kostet keine Bildpruefung


def _ungeprueft(ablage: Path, name: str, **felder: Any) -> None:
    skill_kopieren(ablage, name, mandant="firma-a", stand=FREI, bild_fuer=OHNE_BILD, **felder)


def _zweiter_standard(ablage: Path) -> dict:
    _ungeprueft(ablage, "zweiter")
    return {"skills": {"erklaervideo": "zweiter"}}


def _foliensatz_dazu(ablage: Path) -> dict:
    _ungeprueft(ablage, "folien-a")
    return {"foliensatz": "folien-a"}


def _muster_dazu(ablage: Path) -> dict:
    """Ein Muster nennt jetzt einen anderen Skill, und der ist nicht einmal nutzbar."""
    skill_kopieren(ablage, "roh", mandant="firma-a")
    zuordnung_ablegen(ablage, muster=[{"muster": "*", "skill": "roh", "mandanten": ["firma-a"]}])
    return {}


@pytest.mark.parametrize("aendern", [_zweiter_standard, _foliensatz_dazu, _muster_dazu])
@pytest.mark.parametrize("probe_satz", [None, "Probe-Folie zahl-v1: Text läuft über."])
def test_andere_auswahl_nach_der_gliederung_haelt_vor_der_bildpruefung(
        tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch, aendern: Any, probe_satz: str | None) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    setup = SETUP | {"skills": {"erklaervideo": "erklaer-a"}}
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(lauf, Attrappe(ablage, setup=setup).bausteine())
    gliederung_annehmen(lauf)
    attrappe = Attrappe(ablage, setup=setup | aendern(ablage), probe_satz=probe_satz)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == GEAENDERT and attrappe.proben() == []


def test_zweiter_skill_der_art_nach_der_gliederung_haelt(tmp_path: Path, ablage: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, art="art-a", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, art="art-a")
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    gliederung_annehmen(lauf)
    _ungeprueft(ablage, "zweiter", art="art-a")
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == GEAENDERT and attrappe.proben() == []


@pytest.mark.parametrize("mit_bild", [True, False])
def test_zurueckgenommene_freigabe_macht_den_lauf_nicht_zur_probe(tmp_path: Path, ablage: Path,
                                                                  monkeypatch: pytest.MonkeyPatch,
                                                                  mit_bild: bool) -> None:
    ordner = skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", auch_entwurf=True)
    attrappe = Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    gliederung_annehmen(lauf)
    (ablage / "freigaben.json").unlink()
    if not mit_bild:
        bild_bestanden(ordner, mandanten=("firma-a",), marke=MARKE | {"akzent": "#0B7A4B"})
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == GEAENDERT and attrappe.proben() == []
    assert vorgaben(lauf)["probe"] is False
    with pytest.raises(LaufFehler, match="nicht freigegeben"):
        skill_des_laufs(lauf)


def test_probe_bleibt_probe_nach_einer_freigabe(tmp_path: Path, ablage: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "roh", mandant="firma-a", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="roh", auch_entwurf=True)
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    gliederung_annehmen(lauf)
    freigabe_eintragen(ablage, "roh", "firma-a")
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    assert vorgaben(lauf)["probe"] is True
    skill = skill_des_laufs(lauf)
    assert skill is not None and skill.name == "roh"


def test_probe_bleibt_probe_schon_vor_der_gliederung(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Was die Regie als Probe geschrieben hat, wird durch eine Freigabe waehrend der Pause kein richtiges Video."""
    skill_kopieren(ablage, "roh", mandant="firma-a", marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="roh", auch_entwurf=True)
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    freigabe_eintragen(ablage, "roh", "firma-a")
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    assert lauf.stand()["gliederung"] is None and vorgaben(lauf)["probe"] is True


def test_material_bleibt_nach_der_gliederung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(lauf, Attrappe().bausteine())
    neu = Kontext([Dokument("Marke.md", "Wir liefern 14 Schichten.", "marke")], [])
    vorbereiten(lauf, Attrappe(kontext=neu).bausteine())
    assert material(lauf).dokumente[0].text == "Wir liefern 14 Schichten."      # vorher gilt das neue

    gliederung_annehmen(lauf)
    datei = lauf.ordner / "material.json"
    vorher = datei.read_bytes()
    spaeter = Attrappe()
    vorbereiten(lauf, spaeter.bausteine())
    assert "kontext" not in spaeter.namen() and datei.read_bytes() == vorher

    datei.unlink()                                      # fehlt es, wird es geholt
    vorbereiten(lauf, spaeter.bausteine())
    assert spaeter.namen().count("kontext") == 1 and material(lauf).dokumente[0].text == "Wir liefern 12 Schichten."


def test_konzept_nach_der_gliederung_geaendert_haelt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    datei = konzept_ablegen(tmp_path, konzept())
    lauf = lauf_anlegen(tmp_path, monkeypatch, konzept_pfad=str(datei))
    vorbereiten(lauf, Attrappe().bausteine())
    konzept_ablegen(tmp_path, konzept(hook="Neu?"))
    vorbereiten(lauf, Attrappe().bausteine())
    assert lauf.stand()["konzept"]["hook"] == "Neu?"
    gliederung_annehmen(lauf)
    vorbereiten(lauf, Attrappe().bausteine())
    konzept_ablegen(tmp_path, konzept(hook="Noch einmal neu?"))
    with pytest.raises(LaufFehler, match="Das Konzept hat sich"):
        vorbereiten(lauf, Attrappe().bausteine())
    assert lauf.stand()["konzept"]["hook"] == "Neu?"


def test_zurueckgenommene_freigabe_haelt(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    mit_entwurf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", auch_entwurf=True)
    for einer in (lauf, mit_entwurf):
        vorbereiten(einer, Attrappe(ablage).bausteine())
        assert vorgaben(einer)["probe"] is False
        assert [s and s.name for s in (skill_des_laufs(einer), aussehen_des_laufs(einer))] == ["erklaer-a"] * 2
    (ablage / "freigaben.json").unlink()
    # auch mit auch_entwurf: Der Lauf begann nicht als Probe und wird es nicht still unterwegs
    for einer in (lauf, mit_entwurf):
        for lesen in (skill_des_laufs, aussehen_des_laufs):
            with pytest.raises(LaufFehler, match="nicht freigegeben"):
                lesen(einer)


def test_geaenderter_skill_haelt(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE)
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
    vorbereiten(lauf, Attrappe(ablage).bausteine())
    ordner = skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, akzent="#0B7A4B")
    with pytest.raises(LaufFehler) as fehler:            # neu geprueft und freigegeben, aber nicht mehr derselbe
        skill_des_laufs(lauf)
    assert str(fehler.value) == GEAENDERT
    (ordner / "stil.json").write_text("{", encoding="utf-8")
    with pytest.raises(LaufFehler, match="stil.json"):
        skill_des_laufs(lauf)
    monkeypatch.delenv("VIDEO_SKILL_ABLAGE")
    with pytest.raises(LaufFehler, match="Ablage"):
        skill_des_laufs(lauf)


# --- Fachquellen -----------------------------------------------------------------------------


def _ohne_kontext(attrappe: Attrappe) -> Bausteine:
    """Die Auswahl nach Relevanz hat in einem gekennzeichneten Lauf nichts zu suchen."""
    def verboten(*_: Any, **__: Any) -> Kontext:
        raise AssertionError("Das Markenwissen gehört nicht in einen Lauf mit Fachquellen.")

    return dataclasses.replace(attrappe.bausteine(), kontext=verboten)


def _dateien(lauf: Lauf) -> dict[str, bytes]:
    return {name: (lauf.ordner / name).read_bytes() for name in ("vorgaben.json", "material.json")}


def _aussagen_annehmen(lauf: Lauf) -> None:
    lauf.aendern(lambda stand: stand.update(aussagen={"lernziele": [], "aussagen": []}))


def test_gekennzeichneter_lauf_hat_nur_seine_quellen_als_material(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    assert [d.name for d in material(lauf).dokumente] == [QUELLE_1, QUELLE_2]       # keine Marke.md
    assert material(lauf).dokumente[1].text.strip() == QUELLTEXTE[QUELLE_2].strip()    # ohne den Kopf
    assert material(lauf).hinweise == []
    quellen = vorgaben(lauf)["fachquellen"]
    assert [q["geprueft_von"] for q in quellen] == ["Muster Prüfer"] * 2
    assert [q["name"] for q in quellen] == [QUELLE_1, QUELLE_2]
    assert all(set(q) == {"name", "pruefsumme", "kopf", "geprueft_von", "datum"} for q in quellen)
    assert quellen[0]["kopf"] == QUELLEN_KOPF and quellen[0]["datum"] == "2026-12-28"
    assert quellen[0]["pruefsumme"] != quellen[1]["pruefsumme"]


def test_ohne_kennzeichen_bleibt_die_vorbereitung_wie_sie_war(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_anlegen(tmp_path, monkeypatch)

    def verboten(*_: Any) -> list:
        raise AssertionError("Ohne Kennzeichen wird keine Fachquelle geladen.")

    vorbereiten(lauf, dataclasses.replace(Attrappe().bausteine(), fachquellen=verboten))
    assert set(vorgaben(lauf)) == {"marke", "stimme", "figur", "skill", "aussehen", "probe", "bauplan", "bild_ordner",
                                   "code_ordner", "firma", "hinweise"}
    assert [d.name for d in material(lauf).dokumente] == ["Marke.md"]
    assert set(lauf.stand()) == {"version", "halt", "konzept", "konzept_versuche", "konzept_frei", "gliederung",
                                 "gliederung_versuche", "szenen", "befunde", "bilder_pruefer", "aufrufe", "video"}


def test_kontext_wird_mit_fachquellen_nie_geholt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    bausteine = _ohne_kontext(Attrappe())
    vorbereiten(lauf, bausteine)
    vorher = _dateien(lauf)
    material_erneuern(lauf, bausteine)
    assert _dateien(lauf) == vorher
    _aussagen_annehmen(lauf)
    gliederung_annehmen(lauf)
    (lauf.ordner / "material.json").unlink()            # fehlt es, kommt es wieder aus den Quellen
    vorbereiten(lauf, bausteine)
    assert _dateien(lauf) == vorher


def test_untaugliche_quelle_haelt_vor_jeder_bildpruefung(tmp_path: Path, ablage: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=OHNE_BILD)
    quelle_schreiben(tmp_path, QUELLE_1, QUELLTEXTE[QUELLE_1])
    lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", fachquellen=(QUELLE_1,))
    attrappe = Attrappe(ablage)
    with pytest.raises(LaufFehler, match=f"^{QUELLE_1} steht nicht im Quellenregister"):
        vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.aufrufe == []
    assert not (lauf.ordner / "vorgaben.json").exists() and not (lauf.ordner / "material.json").exists()


def test_vor_der_aussagenliste_gilt_die_neue_fassung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    vorher = vorgaben(lauf)["fachquellen"]
    quelle_schreiben(tmp_path, QUELLE_2, QUELLTEXTE[QUELLE_2].replace("12", "13"))
    quelle_eintragen(QUELLE_2)
    lauf_vorbereiten(lauf)
    assert "13 Schichten" in material(lauf).dokumente[1].text
    nachher = vorgaben(lauf)["fachquellen"]
    assert nachher[0] == vorher[0] and nachher[1]["pruefsumme"] != vorher[1]["pruefsumme"]


@pytest.mark.parametrize(("mit_aussagen", "mit_gliederung"), [(True, False), (True, True), (False, True)])
def test_geaenderte_quelle_nach_der_aussagenliste_haelt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        mit_aussagen: bool, mit_gliederung: bool) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    if mit_aussagen:
        _aussagen_annehmen(lauf)
    if mit_gliederung:
        gliederung_annehmen(lauf)
    vorher = _dateien(lauf)
    lauf_vorbereiten(lauf)                              # nichts geaendert: der Lauf geht weiter
    assert _dateien(lauf) == vorher

    quelle_schreiben(tmp_path, QUELLE_2, QUELLTEXTE[QUELLE_2].replace("12", "13"))
    with pytest.raises(LaufFehler, match=f"^{QUELLE_2} hat sich seit der Prüfung geändert"):
        lauf_vorbereiten(lauf)                          # ohne neuen Eintrag gilt sie gar nicht
    quelle_eintragen(QUELLE_2)
    for _ in range(2):                                  # der zweite Start haelt genauso
        with pytest.raises(LaufFehler) as fehler:
            lauf_vorbereiten(lauf)
        assert str(fehler.value) == QUELLEN_GEAENDERT
    assert _dateien(lauf) == vorher
    assert QUELLEN_GEAENDERT == ("Eine Fachquelle hat sich seit der Aussagenliste geändert. Bitte einen neuen Lauf "
                                 "anlegen.")


def test_aussagenliste_ohne_fruehere_vorgaben_haelt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Womit die Liste entstand, ist dann nicht mehr festzustellen."""
    lauf = fachlauf(tmp_path, monkeypatch)
    _aussagen_annehmen(lauf)
    (lauf.ordner / "vorgaben.json").unlink()
    with pytest.raises(LaufFehler) as fehler:
        lauf_vorbereiten(lauf)
    assert str(fehler.value) == QUELLEN_GEAENDERT


# --- Bildfilm --------------------------------------------------------------------------------


def _liste_aendern(ordner: Path, aendern: Callable[[list[dict]], object]) -> None:
    datei = ordner / "bestand.json"
    daten = json.loads(datei.read_text(encoding="utf-8"))
    aendern(daten["bilder"])
    datei.write_text(json.dumps(daten), encoding="utf-8")


def test_bildfilm_kennt_keine_figur(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Er zeigt keine: Eine andere oder nicht mehr freigegebene Figur der Marke haelt ihn nicht und steht nirgends."""
    lauf = bildlauf(tmp_path, monkeypatch)
    setup = SETUP | {"ohne_figur": False, "figur": FIGUR}
    vorbereiten(lauf, Attrappe(setup=setup).bausteine())
    assert vorgaben(lauf)["figur"] is None
    gliederung_annehmen(lauf)
    eigene = setup | {"figur": FIGUR | {"quelle": "ablage", "fassung": "0123456789abcdef"}}
    for anders in (eigene, SETUP | {"hinweise": ["figur_nicht_mehr_erlaubt"]}):
        vorbereiten(lauf, Attrappe(setup=anders).bausteine())
        assert vorgaben(lauf)["figur"] is None and not any("Figur" in satz for satz in vorgaben(lauf)["hinweise"])


def test_bildfilm_haelt_seinen_bestand_fest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folien = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch))
    lauf = bildlauf(tmp_path, monkeypatch)
    daten = vorgaben(lauf)
    assert set(daten) == set(vorgaben(folien)) | {"bestand"} and "bestand" not in vorgaben(folien)
    assert [bild["name"] for bild in daten["bestand"]] == ["werkbank-weit", "werkbank-nah", "regal"]
    assert all(set(bild) == {"name", "zeigt", "quelle", "pruefsumme"} for bild in daten["bestand"])
    assert Path(daten["bestand"][2]["quelle"]) == tmp_path / "bestand" / "regal.jpg"
    assert daten["bauplan"] is None and daten["aussehen"] is None

    vorher = _dateien(lauf)
    lauf_vorbereiten(lauf)                              # nichts geaendert: der Lauf geht weiter
    gliederung_annehmen(lauf)
    lauf_vorbereiten(lauf)
    assert _dateien(lauf) == vorher


@pytest.mark.parametrize("bild_fuer", [("firma-a",), OHNE_BILD])
def test_im_bildfilm_wirkt_kein_bauplan_und_nichts_wird_gerendert(tmp_path: Path, ablage: Path,
                                                                  monkeypatch: pytest.MonkeyPatch,
                                                                  bild_fuer: tuple[str, ...]) -> None:
    """Bauplan und Bildpruefung eines Skills gelten seinen Folien; im Folienfilm wirkt beides."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bild_fuer=bild_fuer, marke=MARKE)
    attrappe = Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "erklaer-a"}})
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)))
    vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.proben() == []
    assert vorgaben(lauf)["bauplan"] is None and vorgaben(lauf)["aussehen"] is None

    folien = lauf_anlegen(tmp_path, monkeypatch)
    vorbereiten(folien, attrappe.bausteine())
    assert vorgaben(folien)["bauplan"]["skill"] == vorgaben(folien)["aussehen"]["name"] == "erklaer-a"


def _bildfilm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **felder: Any) -> Lauf:
    return lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)), **felder)


NUR_ANLEITUNG = "Bildfilm: Vom Skill gelten Anleitung und Stilvorlage, sein Bauplan für Folien nicht."
AUSWEG = (" Ein Bildfilm lässt sie nicht selbst laufen. Leg mit diesem Skill einen Folienfilm dieser Marke an und "
          "starte ihn, am billigsten mit --trocken. Danach geht der Bildfilm.")
SPERRE = "Skill erklaer-a: Bildprüfung fehlt für Marke firma-a." + AUSWEG


def test_bildfilm_nimmt_anleitung_und_stilvorlage_des_skills(tmp_path: Path, ablage: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, bildstil=BILDSTIL)
    lauf, attrappe = _bildfilm(tmp_path, monkeypatch, skill="erklaer-a"), Attrappe(ablage)
    vorbereiten(lauf, attrappe.bausteine())
    daten = vorgaben(lauf)
    assert daten["skill"]["name"] == "erklaer-a" and daten["bildstil"] == BILDSTIL
    assert daten["bauplan"] is None and daten["aussehen"] is None and daten["probe"] is False
    assert attrappe.proben() == [] and daten["hinweise"] == [NUR_ANLEITUNG]
    skill = skill_des_laufs(lauf)
    assert skill is not None and "# Muster" in skill.anleitung

    vorher = _dateien(lauf)
    gliederung_annehmen(lauf)
    vorbereiten(lauf, attrappe.bausteine())             # nichts geaendert: der Lauf geht weiter
    assert _dateien(lauf) == vorher


@pytest.mark.parametrize(("felder", "zuordnung"), [
    ({"skill": "erklaer-a"}, {}), ({"art": "art-a"}, {}),
    ({}, {"muster": [{"muster": "*", "skill": "erklaer-a", "mandanten": ["firma-a"]}], "standard": {}})])
@pytest.mark.parametrize("bild_fuer", [("firma-a",), OHNE_BILD])
def test_genannter_skill_ohne_stilvorlage_haelt_den_bildfilm(tmp_path: Path, ablage: Path,
                                                             monkeypatch: pytest.MonkeyPatch, felder: dict,
                                                             zuordnung: dict, bild_fuer: tuple[str, ...]) -> None:
    """Auch ohne Bildpruefung: Sonst holte der Betreiber sie nach und erfuehre erst dann, dass die Vorlage fehlt."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, art="art-a", bild_fuer=bild_fuer, marke=MARKE)
    if zuordnung:
        zuordnung_ablegen(ablage, **zuordnung)
    lauf, attrappe = _bildfilm(tmp_path, monkeypatch, **felder), Attrappe(ablage)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == "Der Skill erklaer-a hat keine Stilvorlage für den Bildfilm."
    assert attrappe.proben() == [] and not (lauf.ordner / "vorgaben.json").exists()


def test_standard_ohne_stilvorlage_gilt_im_bildfilm_nicht(tmp_path: Path, ablage: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Den Standard hat fuer diesen Film niemand gewaehlt: Er faellt weg wie einer, der nicht nutzbar ist."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", marke=MARKE)
    lauf = _bildfilm(tmp_path, monkeypatch, auch_entwurf=True)
    vorbereiten(lauf, Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "erklaer-a"}}).bausteine())
    daten = vorgaben(lauf)
    assert daten["skill"] is None and "bildstil" not in daten and daten["probe"] is False
    assert daten["hinweise"] == ["Ohne Video-Skill: Standard-Skill erklaer-a nicht nutzbar: Der Skill erklaer-a hat "
                                 "keine Stilvorlage für den Bildfilm."]


def test_standard_mit_stilvorlage_gilt_im_bildfilm(tmp_path: Path, ablage: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, bildstil=BILDSTIL)
    lauf = _bildfilm(tmp_path, monkeypatch)
    vorbereiten(lauf, Attrappe(ablage, setup=SETUP | {"skills": {"erklaervideo": "erklaer-a"}}).bausteine())
    assert vorgaben(lauf)["skill"]["stufe"] == 5 and vorgaben(lauf)["bildstil"] == BILDSTIL


@pytest.mark.parametrize(("felder", "anfang"), [
    ({"skill": "erklaer-a"}, "Der Auftrag nennt Skill erklaer-a, er ist nicht nutzbar: "),
    ({"art": "art-a"}, "Skill erklaer-a der Marke firma-a passt zur Art art-a, ist für diese Marke gesperrt: ")])
def test_sperre_der_bildpruefung_bleibt_im_bildfilm(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch,
                                                    felder: dict, anfang: str) -> None:
    """Der Weg aus dem Satz traegt: Der Folienfilm laesst sie laufen, danach geht der Bildfilm."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, art="art-a", bild_fuer=OHNE_BILD,
                   bildstil=BILDSTIL)
    lauf, attrappe = _bildfilm(tmp_path, monkeypatch, **felder), Attrappe(ablage)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(lauf, attrappe.bausteine())
    assert str(fehler.value) == anfang + SPERRE and attrappe.proben() == []

    vorbereiten(lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a"), attrappe.bausteine())
    assert _geprobt(attrappe) == ["erklaer-a"]
    vorbereiten(lauf, attrappe.bausteine())
    assert vorgaben(lauf)["bildstil"] == BILDSTIL


def _satz_der_sperre(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch, **felder: Any) -> str:
    """Der Satz, mit dem ein Bildfilm mit dem genannten Skill ``erklaer-a`` haelt, ohne den Anfang von
    ``zuordnen``."""
    attrappe = Attrappe(ablage)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(_bildfilm(tmp_path, monkeypatch, skill="erklaer-a", **felder), attrappe.bausteine())
    anfang = "Der Auftrag nennt Skill erklaer-a, er ist nicht nutzbar: "
    assert str(fehler.value).startswith(anfang) and attrappe.proben() == []
    return str(fehler.value).removeprefix(anfang)


def _durchgefallen(ablage: Path) -> None:
    datei = ablage / "bildpruefung" / "erklaer-a" / "firma-a" / "ergebnis.json"
    daten = json.loads(datei.read_text(encoding="utf-8"))
    daten |= {"bestanden": False, "fehler": ["Probe-Folie zahl-v1: Text läuft über."]}
    datei.write_text(json.dumps(daten), encoding="utf-8")


def test_durchgefallene_bildpruefung_schickt_nicht_im_kreis(tmp_path: Path, ablage: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Folienfilm scheiterte am selben Befund, jedes Mal nach bis zu 145 Renders."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, bildstil=BILDSTIL)
    _durchgefallen(ablage)
    assert _satz_der_sperre(tmp_path, ablage, monkeypatch) == (
        "Skill erklaer-a: Bildprüfung für Marke firma-a nicht bestanden: Probe-Folie zahl-v1: Text läuft über. "
        "Ändere den Skill oder nenn einen anderen.")


def test_veraltete_bildpruefung_nennt_den_ausweg_auch_nach_einem_durchfall(tmp_path: Path, ablage: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """Der alte Befund sagt ueber den geaenderten Skill oder andere Werte der Marke nichts mehr."""
    ordner = skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, bildstil=BILDSTIL,
                            marke=MARKE | {"akzent": "#0B7A4B"})
    _durchgefallen(ablage)
    veraltet = "Skill erklaer-a: Bildprüfung für Marke firma-a ist veraltet "
    assert _satz_der_sperre(tmp_path, ablage, monkeypatch) == (
        veraltet + "(die Werte der Marke wurden seither geändert)." + AUSWEG)

    bild_bestanden(ordner, mandanten=("firma-a",), marke=MARKE)
    _durchgefallen(ablage)
    datei = ordner / "SKILL.md"
    datei.write_text(datei.read_text(encoding="utf-8") + "\nKurze Sätze.\n", encoding="utf-8", newline="\n")
    bild_bestanden(ordner, mandanten=("allgemein",))    # die Freigabe verlangt eine Marke mit gueltigem Ergebnis
    freigabe_eintragen(ablage, "erklaer-a", "firma-a")
    assert _satz_der_sperre(tmp_path, ablage, monkeypatch) == (
        veraltet + "(der Skill wurde seit der Probe geändert)." + AUSWEG)


def test_ausweg_nennt_beim_entwurf_den_schalter(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne ihn hielte auch der Folienfilm, an der fehlenden Freigabe."""
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", bild_fuer=OHNE_BILD, bildstil=BILDSTIL)
    assert _satz_der_sperre(tmp_path, ablage, monkeypatch, auch_entwurf=True) == SPERRE.replace(
        "mit diesem Skill", "mit diesem Skill und --auch-entwurf")


def test_anderes_hindernis_behaelt_im_bildfilm_seinen_satz(tmp_path: Path, ablage: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-b", stand=FREI, bildstil=BILDSTIL)
    with pytest.raises(LaufFehler) as fehler:
        vorbereiten(_bildfilm(tmp_path, monkeypatch, skill="erklaer-a"), Attrappe(ablage).bausteine())
    assert str(fehler.value) == ("Der Auftrag nennt Skill erklaer-a, er ist nicht nutzbar: Skill erklaer-a gehört "
                                 "einem anderen Mandanten.")


def test_folienfilm_merkt_von_der_stilvorlage_nichts(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Bis auf die Pruefsumme des Skills, die sich mit seinem Inhalt aendert, bleibt jedes Byte."""
    abgelegt = []
    for vorlage in (None, BILDSTIL):
        skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, bildstil=vorlage)
        lauf = lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a")
        vorbereiten(lauf, Attrappe(ablage).bausteine())
        summe = skill_laden(ablage / "skills" / "erklaer-a").pruefsumme
        abgelegt.append((summe, (lauf.ordner / "vorgaben.json").read_text(encoding="utf-8").replace(summe, "SUMME")))
    (ohne, vorgaben_ohne), (mit, vorgaben_mit) = abgelegt
    assert ohne != mit and vorgaben_ohne == vorgaben_mit and "bildstil" not in vorgaben_mit


def test_untauglicher_bestand_haelt_vor_allem_anderen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = bestand_ordner(tmp_path)
    malen(ordner / "regal.jpg", 800, 450)
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(ordner))
    attrappe = Attrappe()
    with pytest.raises(LaufFehler, match="^Bild regal: "):
        vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.aufrufe == []
    assert not (lauf.ordner / "vorgaben.json").exists() and not (lauf.ordner / "material.json").exists()


def _anderes_bild(ordner: Path) -> None:
    malen(ordner / "regal.jpg", 1920, 1080, farbe=(9, 9, 9))


def _anderes_zeigt(ordner: Path) -> None:
    _liste_aendern(ordner, lambda bilder: bilder[2].update(zeigt="Ein leeres Regal."))


def _bild_dazu(ordner: Path) -> None:
    _liste_aendern(ordner, lambda bilder: bilder.append(bilder[0] | {"name": "fenster"}))


def _bild_weg(ordner: Path) -> None:
    _liste_aendern(ordner, lambda bilder: bilder.pop())


@pytest.mark.parametrize("begonnen", [False, True])
@pytest.mark.parametrize(("aendern", "name"), [(_anderes_bild, "regal"), (_anderes_zeigt, "regal"),
                                               (_bild_dazu, "fenster"), (_bild_weg, "regal")])
def test_geaenderter_bestand_haelt_und_nennt_das_bild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      aendern: Callable[[Path], None], name: str,
                                                      begonnen: bool) -> None:
    """Von der ersten Vorbereitung an, nicht erst ab der Gliederung."""
    lauf = bildlauf(tmp_path, monkeypatch)
    if begonnen:
        gliederung_annehmen(lauf)
    vorher = _dateien(lauf)
    aendern(tmp_path / "bestand")
    for _ in range(2):                                  # der zweite Start haelt genauso
        with pytest.raises(LaufFehler) as fehler:
            lauf_vorbereiten(lauf)
        assert str(fehler.value) == (f"Der Bestand hat sich seit Beginn des Laufs geändert, betroffen: {name}. Bitte "
                                     "den alten Bestand wiederherstellen oder einen neuen Lauf anlegen.")
    assert _dateien(lauf) == vorher
    bestand_ordner(tmp_path)                            # wiederhergestellt geht es weiter
    lauf_vorbereiten(lauf)
    assert _dateien(lauf) == vorher


@pytest.mark.parametrize("begonnen", [False, True])
def test_andere_reihenfolge_im_bestand_haelt_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   begonnen: bool) -> None:
    lauf = bildlauf(tmp_path, monkeypatch)
    if begonnen:
        gliederung_annehmen(lauf)
    vorher = vorgaben(lauf)["bestand"]
    _liste_aendern(tmp_path / "bestand", lambda bilder: bilder.reverse())
    lauf_vorbereiten(lauf)
    assert sorted(vorgaben(lauf)["bestand"], key=str) == sorted(vorher, key=str)


# --- Bildfilm, der bestellen kann ------------------------------------------------------------


def _vorlage(tmp_path: Path, farbe: tuple[int, int, int] = (90, 120, 150)) -> tuple[str, str]:
    """Eine taugliche Vorlage des Betreibers: ihr Pfad und ihre Pruefsumme."""
    datei = tmp_path / "vorlage.jpg"
    malen(datei, 1920, 1080, farbe=farbe)
    return str(datei), hashlib.sha256(datei.read_bytes()).hexdigest()


def test_bildfilm_ohne_bestand_hat_eine_leere_liste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildlauf(tmp_path, monkeypatch, bestand=None, credits=20)
    assert vorgaben(lauf)["bestand"] == [] and "vorlage" not in vorgaben(lauf)
    vorher = _dateien(lauf)
    gliederung_annehmen(lauf)
    lauf_vorbereiten(lauf)
    assert _dateien(lauf) == vorher


@pytest.mark.parametrize("begonnen", [False, True])
def test_geaenderte_vorlage_haelt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, begonnen: bool) -> None:
    """Wie der Bestand: von der ersten Vorbereitung an."""
    pfad, summe = _vorlage(tmp_path)
    lauf = bildlauf(tmp_path, monkeypatch, bestand=None, credits=20, vorlage=pfad)
    assert vorgaben(lauf)["vorlage"] == {"quelle": pfad, "pruefsumme": summe}
    if begonnen:
        gliederung_annehmen(lauf)
    vorher = _dateien(lauf)
    _vorlage(tmp_path, farbe=(9, 9, 9))
    for _ in range(2):                                  # der zweite Start haelt genauso
        with pytest.raises(LaufFehler) as fehler:
            lauf_vorbereiten(lauf)
        assert str(fehler.value) == ("Die Vorlage hat sich seit Beginn des Laufs geändert. Bitte die alte Datei "
                                     "wiederherstellen oder einen neuen Lauf anlegen.")
    assert _dateien(lauf) == vorher
    _vorlage(tmp_path)                                  # wiederhergestellt geht es weiter
    lauf_vorbereiten(lauf)
    assert _dateien(lauf) == vorher


def test_untaugliche_vorlage_haelt_vor_allem_anderen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    malen(tmp_path / "schmal.jpg", 800, 450)
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", credits=20, vorlage=str(tmp_path / "schmal.jpg"))
    attrappe = Attrappe()
    with pytest.raises(LaufFehler, match="^Vorlage: "):
        vorbereiten(lauf, attrappe.bausteine())
    assert attrappe.aufrufe == [] and not (lauf.ordner / "vorgaben.json").exists()


def test_skill_mit_fester_vorlage_verlangt_genau_sie(tmp_path: Path, ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    pfad, summe = _vorlage(tmp_path)
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE,
                   bildstil=BILDSTIL | {"vorlage_pruefsumme": summe})

    def vorbereitet(**felder: Any) -> Lauf:
        lauf = _bildfilm(tmp_path, monkeypatch, skill="erklaer-a", **felder)
        vorbereiten(lauf, Attrappe(ablage).bausteine())
        return lauf

    assert vorgaben(vorbereitet(credits=20, vorlage=pfad))["vorlage"]["pruefsumme"] == summe
    assert "vorlage" not in vorgaben(vorbereitet())     # ohne Credits wird nichts bestellt, also braucht es keine
    _vorlage(tmp_path, farbe=(9, 9, 9))
    vorher = set((tmp_path / "arbeit").glob("*/vorgaben.json"))
    for felder, satz in (
            ({}, "Der Skill erklaer-a verlangt eine feste Vorlage. Bitte einen neuen Lauf mit --vorlage anlegen."),
            ({"vorlage": pfad}, "Die Vorlage ist nicht die, die der Skill erklaer-a verlangt. Bitte einen neuen Lauf "
                                "mit der richtigen Datei anlegen.")):
        with pytest.raises(LaufFehler) as fehler:
            vorbereitet(credits=20, **felder)
        assert str(fehler.value) == satz
    assert set((tmp_path / "arbeit").glob("*/vorgaben.json")) == vorher


def test_ohne_feste_vorlage_im_skill_ist_sie_freiwillig(tmp_path: Path, ablage: Path,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", stand=FREI, marke=MARKE, bildstil=BILDSTIL)
    pfad, summe = _vorlage(tmp_path)
    for felder in ({}, {"vorlage": pfad}):
        lauf = _bildfilm(tmp_path, monkeypatch, skill="erklaer-a", credits=20, **felder)
        vorbereiten(lauf, Attrappe(ablage).bausteine())
        assert vorgaben(lauf).get("vorlage", {}).get("pruefsumme") == (summe if felder else None)


# --- Bildpruefung im eigenen Prozess ---------------------------------------------------------


def _probe_auftrag(tmp_path: Path, **daten: Any) -> Path:
    datei = tmp_path / "bildpruefung-erklaer-a.json"
    datei.write_text(json.dumps({"skill": "erklaer-a", "mandant": "firma-a", "marke": MARKE} | daten),
                     encoding="utf-8")
    return datei


def test_probe_prozess_schreibt_ergebnis(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", bild=False)
    gesehen: list[tuple] = []
    antwort: dict[str, Any] = {"bestanden": True, "fehler": []}

    def probe_folien(skill: Any, *, mandant: str, marke: dict | None) -> dict:
        gesehen.append((skill.name, mandant, marke))
        return antwort

    monkeypatch.setattr(probe_prozess, "probe_folien", probe_folien)
    datei = _probe_auftrag(tmp_path)
    ergebnis = probe_prozess.ergebnis_datei(datei)
    assert ergebnis.parent == datei.parent and ergebnis != datei
    assert probe_prozess.main([str(datei)]) == 0
    assert gesehen == [("erklaer-a", "firma-a", MARKE)]
    assert json.loads(ergebnis.read_text(encoding="utf-8")) == {"bestanden": True, "satz": ""}

    antwort = {"bestanden": False, "fehler": ["Probe-Folie zahl-v1: Text läuft über.", "Probe-Folie zitat-v0: x"]}
    assert probe_prozess.main([str(datei)]) == 1
    assert json.loads(ergebnis.read_text(encoding="utf-8")) == {
        "bestanden": False, "satz": "Probe-Folie zahl-v1: Text läuft über."}

    antwort = {"bestanden": False, "fehler": []}
    assert probe_prozess.main([str(datei)]) == 1
    assert json.loads(ergebnis.read_text(encoding="utf-8"))["satz"]


def test_probe_prozess_fehler_ohne_ergebnis(tmp_path: Path, ablage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rueckgabe 2, und auch ein altes Ergebnis bleibt nicht liegen."""
    def kaputt(*args: Any, **kwargs: Any) -> dict:
        raise RuntimeError("kaputt")

    skill_kopieren(ablage, "erklaer-a", mandant="firma-a", bild=False)
    monkeypatch.setattr(probe_prozess, "probe_folien", kaputt)
    datei = _probe_auftrag(tmp_path)
    ergebnis = probe_prozess.ergebnis_datei(datei)
    for daten in ({}, {"skill": "fehlt"}, {"skill": "../x"}, {"skill": None}):
        _probe_auftrag(tmp_path, **daten)
        ergebnis.write_text('{"bestanden": true, "satz": ""}', encoding="utf-8")
        assert probe_prozess.main([str(datei)]) == 2
        assert not ergebnis.exists()
    datei.write_text("{", encoding="utf-8")
    assert probe_prozess.main([str(datei)]) == 2
    assert probe_prozess.main([]) == 2
    assert probe_prozess.main([str(tmp_path / "fehlt.json")]) == 2


def _kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rumpf: str) -> None:
    """Statt der Bildpruefung laeuft ein kleines Programm; ``ziel`` ist die Ergebnis-Datei."""
    programm = tmp_path / "kind.py"
    programm.write_text("import json, os, sys, time\nfrom pathlib import Path\nauftrag = Path(sys.argv[1])\n"
                        "ziel = Path(sys.argv[2])\n" + rumpf, encoding="utf-8")
    monkeypatch.setattr(modul, "_probe_befehl", lambda datei: [sys.executable, str(programm), str(datei),
                                                               str(probe_prozess.ergebnis_datei(datei))])


NICHT_FERTIG = "Die Bildprüfung von Skill erklaer-a lief nicht zu Ende."
GUT = "ziel.write_text(json.dumps({'bestanden': True, 'satz': ''}))"
SCHLECHT = "ziel.write_text(json.dumps({'bestanden': False, 'satz': 'Folie eins.'}))"


@pytest.mark.parametrize(("rumpf", "erwartet"), [
    (GUT, None),
    (f"{SCHLECHT}; sys.exit(1)", "Folie eins."),
    ("sys.exit(2)", NICHT_FERTIG),
    ("pass", NICHT_FERTIG),                         # Rueckgabe 0 ohne Ergebnis
    (f"{GUT}; sys.exit(2)", NICHT_FERTIG),
    (f"{GUT}; sys.exit(1)", NICHT_FERTIG),
    (SCHLECHT, NICHT_FERTIG),
    (GUT.replace("True", "'ja'"), NICHT_FERTIG),
    ("ziel.write_text('{')", NICHT_FERTIG),
])
def test_probe_baustein_deutet_das_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rumpf: str,
                                        erwartet: str | None) -> None:
    """Bestanden nur mit Rueckgabe 0 und passendem Ergebnis; alles Unklare ist ein Satz."""
    _kind(tmp_path, monkeypatch, "print('viel Text')\n" + rumpf)
    ordner = tmp_path / "lauf"
    ordner.mkdir()
    assert Bausteine.echt().probe("erklaer-a", "firma-a", MARKE, ordner) == erwartet
    [auftrag] = [p for p in ordner.glob("*.json") if "ergebnis" not in p.name]
    assert json.loads(auftrag.read_text(encoding="utf-8")) == {"skill": "erklaer-a", "mandant": "firma-a",
                                                               "marke": MARKE}
    [protokoll] = ordner.glob("*.log")
    assert "viel Text" in protokoll.read_text(encoding="utf-8")


def test_probe_baustein_nimmt_kein_altes_ergebnis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = tmp_path / "lauf"
    ordner.mkdir()
    probe = Bausteine.echt().probe
    _kind(tmp_path, monkeypatch, GUT)
    assert probe("erklaer-a", "firma-a", MARKE, ordner) is None
    _kind(tmp_path, monkeypatch, "pass")
    assert probe("erklaer-a", "firma-a", MARKE, ordner) == NICHT_FERTIG


def test_probe_baustein_beendet_den_baum_nach_dem_zeitlimit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = tmp_path / "lauf"
    ordner.mkdir()
    _kind(tmp_path, monkeypatch,
          "import subprocess\n"
          "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
          "Path(str(auftrag) + '.pids').write_text(f'{os.getpid()} {enkel.pid}')\ntime.sleep(60)")
    monkeypatch.setattr(modul, "PROBE_ZEITLIMIT_S", 3.0)
    beginn = time.monotonic()
    assert Bausteine.echt().probe("erklaer-a", "firma-a", MARKE, ordner) == (
        "Die Bildprüfung von Skill erklaer-a hat das Zeitlimit überschritten.")
    assert time.monotonic() - beginn < 40
    [pids] = ordner.glob("*.pids")
    ende = time.monotonic() + 10
    while any(psutil.pid_exists(int(pid)) for pid in pids.read_text().split()):
        assert time.monotonic() < ende, "ein Prozess der Bildpruefung laeuft noch"
        time.sleep(0.1)


def test_probe_baustein_startet_das_echte_modul(tmp_path: Path, ablage: Path) -> None:
    """Der wirkliche Befehl findet Paket und Modul; ohne den Skill endet er mit 2, bevor etwas gerendert wird."""
    ordner = tmp_path / "lauf"
    ordner.mkdir()
    assert Bausteine.echt().probe("erklaer-a", "firma-a", MARKE, ordner) == NICHT_FERTIG
    [protokoll] = ordner.glob("*.log")
    text = protokoll.read_text(encoding="utf-8")
    assert "Bildpruefung" in text and "No module named" not in text


def test_echte_bausteine_bauen_ohne_aufruf(monkeypatch: pytest.MonkeyPatch) -> None:
    def verboten(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("beim Bauen darf nichts laufen")

    monkeypatch.setattr(modul.bild_worker, "umgebung_laden", verboten)
    monkeypatch.setattr(modul.video_setup, "holen", verboten)
    monkeypatch.setattr(modul.video_kontext, "holen", verboten)
    monkeypatch.setattr(modul.video_slides, "marke_fuer", verboten)
    monkeypatch.setattr(modul.subprocess, "Popen", verboten)
    bausteine = Bausteine.echt()
    assert all(callable(getattr(bausteine, feld.name)) for feld in dataclasses.fields(Bausteine))


def test_echtes_setup_laedt_erst_die_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    aufrufe: list[tuple] = []

    def umgebung_laden() -> None:
        monkeypatch.setenv("MARKETING_BILD_URL", "http://127.0.0.1:1")
        monkeypatch.setenv("MARKETING_BILD_KEY", "test")

    def holen(*args: Any) -> dict:
        aufrufe.append(args)
        return SETUP

    monkeypatch.setattr(modul.bild_worker, "umgebung_laden", umgebung_laden)
    monkeypatch.setattr(modul.video_setup, "holen", holen)
    assert Bausteine.echt().setup_holen("firma-a") == SETUP
    assert aufrufe == [("http://127.0.0.1:1", "test", "firma-a")]

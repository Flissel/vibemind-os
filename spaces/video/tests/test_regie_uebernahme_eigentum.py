"""Name und Eigentum eines Skill-Entwurfs der Uebernahme (Stufe 2): eigen ist nur, was der Zustand genau so kennt."""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from uebernahme_hilfen import entwurf, gemessener_eintrag  # noqa: E402

from spaces.video.regie.skills.ablage import skills_ordner  # noqa: E402
from spaces.video.regie.skills.annahme import entwurf_annehmen  # noqa: E402
from spaces.video.regie.skills.freigabe import fremde_eintraege  # noqa: E402
from spaces.video.regie.uebernahme import eigentum  # noqa: E402
from spaces.video.regie.uebernahme.eigentum import EIGEN, FEHLT, FREMD, UNLESBAR, ordner_stand  # noqa: E402

HEUTE = date(2026, 12, 26)
TRANSKRIPT = "heute zeige ich euch wie man in drei schritten einen guten kaffee kocht"
NAME = "vb-muster-2"


@pytest.mark.parametrize("marke, nummer, name", [
    ("muster", 2, "vb-muster-2"),
    ("m" * 31, 99999, "vb-" + "m" * 31 + "-99999"),
    ("m" * 31, 100000, None),
    ("muster", 0, None),
    ("muster", True, None),
    ("Muster", 2, None),
    ("muster-x", 2, None),
])
def test_name_nach_der_regel(marke: object, nummer: object, name: str | None) -> None:
    assert eigentum.skill_name(marke, nummer) == name                         # type: ignore[arg-type]


def test_zu_langer_name() -> None:
    assert len("vb-" + "m" * 31 + "-99999") == 40
    assert eigentum.skill_name("m" * 31, 123456) is None


def _abgelegt(tmp_path: Path) -> tuple[Path, Path, dict]:
    """Ein von der Annahme abgelegter Entwurf und der Eintrag, den die Uebernahme vorher in ihren Zustand schrieb."""
    ablage = tmp_path / "ablage"
    ablage.mkdir()
    kuerzel = gemessener_eintrag(ablage, tmp_path, TRANSKRIPT)
    teil = entwurf(NAME)
    eintrag = eigentum.eintrag_bauen(NAME, teil, kuerzel, HEUTE)
    annahme = entwurf_annehmen(teil, name=NAME, mandant="allgemein", vorbild=kuerzel, heute=HEUTE, wurzel=ablage)
    assert annahme.angenommen, annahme.fehler
    return ablage, skills_ordner(ablage) / NAME, eintrag


def test_herkunft_wie_die_annahme_sie_schreibt(tmp_path: Path) -> None:
    ablage, ordner, eintrag = _abgelegt(tmp_path)
    herkunft = json.loads((ordner / "herkunft.json").read_text(encoding="utf-8"))
    assert herkunft == eintrag["herkunft"]
    assert herkunft["mandant"] == "allgemein" and herkunft["stand"] == "entwurf"
    assert eigentum.eintrag_gueltig(eintrag) and eintrag["angenommen"] is False


def test_eigener_unveraenderter_entwurf(tmp_path: Path) -> None:
    _, ordner, eintrag = _abgelegt(tmp_path)
    assert ordner_stand(ordner, {"muster-2@a": eintrag}) == (EIGEN, "muster-2@a")
    anderer = {**eintrag, "pruefsumme": "0" * 64}
    assert ordner_stand(ordner, {"muster-2@a": anderer, "muster-2@b": eintrag}) == (EIGEN, "muster-2@b")


def test_fremde_eintraege_leer_fuer_fertigen_entwurf(tmp_path: Path) -> None:
    _, ordner, _ = _abgelegt(tmp_path)
    assert fremde_eintraege(ordner) == []
    assert sorted(p.name for p in ordner.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json", "stilblatt.css"]


@pytest.mark.parametrize("art", ["datei", "herkunft", "zusatz", "fehlt", "ohne-eintrag", "anderer-name",
                                 "eintrag-kaputt"])
def test_fremd(tmp_path: Path, art: str) -> None:
    _, ordner, eintrag = _abgelegt(tmp_path)
    eigene = {"muster-2@a": eintrag}
    if art == "datei":
        (ordner / "SKILL.md").write_text((ordner / "SKILL.md").read_text(encoding="utf-8") + "\nvon Hand\n",
                                         encoding="utf-8")
    elif art == "herkunft":
        daten = json.loads((ordner / "herkunft.json").read_text(encoding="utf-8"))
        (ordner / "herkunft.json").write_text(json.dumps({**daten, "mandant": "andere"}), encoding="utf-8")
    elif art == "zusatz":
        (ordner / "notiz.txt").write_text("x", encoding="utf-8")
    elif art == "fehlt":
        (ordner / "stilblatt.css").unlink()
    elif art == "ohne-eintrag":
        eigene = {}
    elif art == "anderer-name":
        eigene = {"muster-2@a": {**eintrag, "name": "vb-muster-3"}}
    else:
        eigene = {"muster-2@a": {**eintrag, "angenommen": "ja"}}
    vorher = {p.name: p.read_bytes() for p in ordner.iterdir()}
    assert ordner_stand(ordner, eigene) == (FREMD, None)
    assert {p.name: p.read_bytes() for p in ordner.iterdir()} == vorher            # nichts angefasst


def test_geaenderte_zeilenenden_bleiben_eigen(tmp_path: Path) -> None:
    """Die Pruefsumme der Regie liest ``\\r\\n`` wie ``\\n``: fuer sie ist es dieselbe Fassung."""
    _, ordner, eintrag = _abgelegt(tmp_path)
    css = ordner / "stilblatt.css"
    css.write_bytes(css.read_bytes().replace(b"\n", b"\r\n"))
    assert ordner_stand(ordner, {"k": eintrag})[0] == EIGEN


def test_ordner_fehlt(tmp_path: Path) -> None:
    assert ordner_stand(tmp_path / "skills" / NAME, {}) == (FEHLT, None)


def test_datei_statt_ordner_ist_fremd(tmp_path: Path) -> None:
    (tmp_path / NAME).write_text("x", encoding="utf-8")
    assert ordner_stand(tmp_path / NAME, {}) == (FREMD, None)


def test_verknuepfung_ist_fremd(tmp_path: Path) -> None:
    _, ordner, eintrag = _abgelegt(tmp_path)
    link = ordner.parent / "vb-muster-9"
    try:
        os.symlink(ordner, link, target_is_directory=True)
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    assert ordner_stand(link, {"k": {**eintrag, "name": "vb-muster-9"}}) == (FREMD, None)


def test_nicht_lesbar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, ordner, eintrag = _abgelegt(tmp_path)

    def gesperrt(_: Path) -> object:
        raise PermissionError("gesperrt")

    monkeypatch.setattr(Path, "iterdir", gesperrt)
    assert ordner_stand(ordner, {"k": eintrag}) == (UNLESBAR, None)

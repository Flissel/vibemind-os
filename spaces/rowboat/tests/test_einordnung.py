"""Zusatzregeln und Ebenen-Rechnung der Ordnungs-Karte. Alle Namen sind erfunden."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ORDNER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ORDNER / "wissens_pruefung"))
sys.path.insert(0, str(ORDNER / "schema"))

import pytest  # noqa: E402

import einordnung  # noqa: E402
import karte  # noqa: E402
from ehl_schema.build import RULES_NOTE  # noqa: E402
from ehl_schema.model import DEFAULT_SCHEMA, SchemaError, load_schema  # noqa: E402
from ehl_schema.profile import load_profile  # noqa: E402

DOKU = ("Doku/Index", "Doku/Aufbau/VibeMind", "Doku/Aufbau/a", "Doku/Aufbau/a/b", "Doku/Dienste/x")


def _notiz(wd: Path, pfad: str, text: str = "# x\n") -> None:
    datei = wd / "knowledge" / f"{pfad}.md"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(text, encoding="utf-8", newline="\n")


def _lauf(wd: Path) -> dict[str, dict]:
    assert karte.main(["--workdir", str(wd)]) == 0
    return json.loads((wd / "config" / "vault-map.json").read_text(encoding="utf-8"))["notes"]


def _kette(notes: dict[str, dict], pfad: str) -> list[str]:
    kette: list[str] = []
    while (eltern := notes[pfad]["parent"]) is not None:
        assert eltern not in kette
        kette.append(eltern)
        pfad = eltern
    return kette


@pytest.fixture
def wd(tmp_path: Path) -> Path:
    for pfad in DOKU:
        _notiz(tmp_path, pfad)
    return tmp_path


def test_doku_kette_endet_bei_company(wd):
    assert _kette(_lauf(wd), "Doku/Aufbau/a/b") == [
        "Doku/Aufbau/a", "Doku/Aufbau/VibeMind", "Doku/Index", "Areas/Products",
        "Domains/Product & engineering", "Company"]


def test_ebene_ist_eltern_plus_eins(wd):
    notes = _lauf(wd)
    assert [notes[p]["level"] for p in DOKU] == [3, 4, 5, 6, 4]
    assert {notes[p]["domain"] for p in DOKU} == {"product"}


def test_ebene_nie_kleiner_als_typ(wd):
    _notiz(wd, "Projects/p/_overview")
    _notiz(wd, "Projects/p/teil")
    _notiz(wd, "Mitschriften/Kurse/k")
    notes = _lauf(wd)
    schema = load_schema(DEFAULT_SCHEMA)
    for pfad, n in notes.items():
        eltern = notes[n["parent"]]["level"] + 1 if n["parent"] else 0
        assert n["level"] == max(schema.types[n["type"]].level, eltern), pfad
    assert notes["Mitschriften/Kurse/k"]["type"] == "Meetings"


def test_ebene_im_kopf_gewinnt(wd):
    _notiz(wd, "Doku/Aufbau/a", "---\nlevel: 9\n---\n# a\n")
    notes = _lauf(wd)
    assert notes["Doku/Aufbau/a"]["level"] == 9 and notes["Doku/Aufbau/a/b"]["level"] == 10


def test_kreis_endet(wd):
    _notiz(wd, "Topics/eins", '---\nparent: "[[Topics/zwei]]"\n---\n')
    _notiz(wd, "Topics/zwei", '---\nparent: "[[Topics/eins]]"\n---\n')
    _notiz(wd, "Topics/selbst", '---\nparent: "[[Topics/selbst]]"\n---\n')
    notes = _lauf(wd)
    assert all(isinstance(notes[f"Topics/{n}"]["level"], int) for n in ("eins", "zwei", "selbst"))


def test_eltern_im_kopf_gibt_es_nicht(wd):
    _notiz(wd, "Topics/lose", '---\nparent: "[[Topics/weg]]"\n---\n')
    assert _lauf(wd)["Topics/lose"]["level"] == 3


def test_sehr_lange_kette_endet(wd):
    for i in range(1500):
        _notiz(wd, f"Topics/k{i}", f'---\nparent: "[[Topics/k{i + 1}]]"\n---\n')
    _notiz(wd, "Topics/k1500")
    assert _lauf(wd)["Topics/k0"]["level"] == 1503


def test_vorhandene_regel_gewinnt(wd):
    _notiz(wd, "companys/f/Marke")
    _notiz(wd, "companys/f/Bereiche/x")
    notes = _lauf(wd)
    assert notes["companys/f/Marke"]["type"] == "Brands"
    assert notes["companys/f/Bereiche/x"]["type"] == "Segments"


def test_kontakt_behaelt_parent_aus_kopf(wd):
    """Rowboat nimmt `parent` aus dem Kopf zuerst; die Karte steuert Bereich und passende Ebene bei."""
    _notiz(wd, "companys/f/Bereiche/x")
    kopf = '---\nparent: "[[companys/f/Bereiche/x]]"\n---\n'
    _notiz(wd, "companys/f/Kontakte/k", kopf)
    notes = _lauf(wd)
    kontakt = notes["companys/f/Kontakte/k"]
    assert kontakt["domain"] == "sales"
    assert kontakt["level"] == notes["companys/f/Bereiche/x"]["level"] + 1
    assert (wd / "knowledge/companys/f/Kontakte/k.md").read_text(encoding="utf-8") == kopf


def test_regelnotiz_nennt_die_zusatzregeln_nicht(wd):
    """Rowboats Agenten legen neue Notizen nach dieser Notiz ab; Doku/ gehoert aber dem Doku-Lauf."""
    _lauf(wd)
    assert "Doku/" not in (wd / "knowledge" / f"{RULES_NOTE}.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("inhalt", [None, "", "rules: [", "company: X\nrules:\n  - {match: 'a', type: Gibtsnicht}\n"])
def test_regeldatei_fehlt_oder_kaputt(wd, tmp_path, monkeypatch, capsys, inhalt):
    datei = tmp_path / "regeln" / "einordnung.yaml"
    if inhalt is not None:
        datei.parent.mkdir()
        datei.write_text(inhalt, encoding="utf-8")
    monkeypatch.setattr(karte, "ZUSATZ", datei)
    notes = _lauf(wd)
    assert notes["Doku/Aufbau/a"]["parent"] == "Areas/Topics" and notes["Doku/Aufbau/a"]["type"] == "Topics"
    assert "Zusatzregeln" in capsys.readouterr().err


def test_zusatz_kommt_nach_den_regeln_des_profils():
    schema = load_schema(DEFAULT_SCHEMA)
    profil = load_profile("vibemind", schema)
    neu = einordnung.profil_mit_zusatz(profil, karte.ZUSATZ, schema)
    assert neu.rules[:len(profil.rules)] == profil.rules and len(neu.rules) == len(profil.rules) + 10
    assert neu.company == profil.company and neu.exclude == profil.exclude
    with pytest.raises(SchemaError):
        einordnung.profil_mit_zusatz(profil, Path("gibtsnicht.yaml"), schema)

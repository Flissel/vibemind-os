"""Skill-Ordner pruefen, laden und auflisten; Muster-Skill und Testhilfe.

Kein Modell, kein Netz: geprueft werden nur Dateien in ``tmp_path`` und der Muster-Skill im Repository.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from spaces.video.regie.skills import ablage, grenzen, skill
from spaces.video.regie.skills.skill import (
    MUSTER_SKILL,
    Skill,
    SkillFehler,
    skill_laden,
    skill_md_pruefen,
    skill_pruefen,
    skills,
)
from spaces.video.tests.regie_skill_hilfe import skill_kopieren


def _json(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8-sig"))


def _json_schreiben(pfad: Path, daten: dict) -> None:
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def test_muster_besteht_alle_pruefungen() -> None:
    assert skill_pruefen(MUSTER_SKILL) == []
    s = skill_laden(MUSTER_SKILL)
    assert isinstance(s, Skill)
    assert s.name == "muster-erklaer"
    assert (s.stand, s.herkunft_mandant, s.format, s.art) == ("entwurf", "allgemein", "erklaervideo",
                                                               "produkt-erklaerung")
    assert s.herkunft == {"vorbild": None, "datum": "2026-12-16", "mandant": "allgemein", "auswertung": "keine",
                          "stand": "entwurf"}
    assert s.anleitung.strip() and not s.anleitung.startswith("---")


def test_muster_hat_keine_belege() -> None:
    assert not (MUSTER_SKILL / "belege").exists()


def test_muster_skill_md_form() -> None:
    text = (MUSTER_SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 120
    for abschnitt in ("Wann nutzen", "Aufbau", "Tempo", "Bildfolge", "Bewegtbild", "Fallen", "Prüfpunkte"):
        assert f"## {abschnitt}" in text, abschnitt
    assert "bauplan" in text


def test_skill_hat_keine_marke_nur_eine_herkunft() -> None:
    s = skill_laden(MUSTER_SKILL)
    assert not hasattr(s, "mandant") and not hasattr(Skill, "mandant")
    assert s.herkunft_mandant == s.herkunft["mandant"]
    doku = Skill.herkunft_mandant.__doc__ or ""
    for teil in ("herkunft.json", "Auftrag.mandant", "Freigabe.mandant", "nie"):
        assert teil in doku, (teil, doku)


def test_doku_der_freigabe() -> None:
    # belege/ und probe/ sind nur im Entwurf erlaubt; der Stand in herkunft.json entscheidet nichts
    assert "freiwillig" not in (skill.__doc__ or "") and "belege/" in (skill.__doc__ or "")
    beschreibung = _json(skill.HERKUNFT_SCHEMA)["description"]
    assert "von Hand" not in beschreibung and "Freigabe-Register" in beschreibung, beschreibung


def test_herkunft_schema_wie_grenzen() -> None:
    schema = _json(skill.HERKUNFT_SCHEMA)
    eigenschaften = schema["properties"]
    assert eigenschaften["vorbild"]["pattern"] == f"^{grenzen.KUERZEL.pattern}$"
    assert eigenschaften["mandant"]["pattern"] == f"^{grenzen.MANDANT.pattern}$"
    assert grenzen.MANDANT.fullmatch(grenzen.ALLGEMEIN)
    assert eigenschaften["stand"]["enum"] == list(grenzen.STAENDE)
    assert set(schema["required"]) == {"vorbild", "datum", "mandant", "auswertung", "stand"}


def test_marken_muster_wie_die_annahme_der_meldung() -> None:
    # Muss genau dem Muster entsprechen, mit dem die Annahme der Meldung eine Marke annimmt; eine einzige Marke, die
    # dort nicht passt, verwirft die ganze Liste der freigegebenen Skills.
    assert grenzen.MANDANT.pattern == "[a-z][a-z0-9_-]{0,40}"
    for gut in ("a", grenzen.ALLGEMEIN, "firma-a", "m_1", "a" + "x" * 40):
        assert grenzen.MANDANT.fullmatch(gut), gut
    for falsch in ("1marke", "0", "_a", "-a", "a" * 42, "", "Firma", "a.b", "..", "a/b", "a\\b", "märke", " a"):
        assert not grenzen.MANDANT.fullmatch(falsch), falsch


def test_name_muss_zum_ordner_passen(tmp_path: Path) -> None:
    ordner = ablage.skills_ordner(tmp_path) / "anders"
    shutil.copytree(MUSTER_SKILL, ordner)
    fehler = skill_pruefen(ordner)
    assert fehler and all("name" in satz for satz in fehler), fehler


@pytest.mark.parametrize("name, satzteil", [
    ("standard", "gesperrt"),
    ("erklaer", "gesperrt"),
    ("Gross", "Ordnername"),
    ("-a", "Ordnername"),
    ("a" * 41, "Ordnername"),
    ("a_1", None),
])
def test_gesperrte_und_falsche_namen(tmp_path: Path, name: str, satzteil: str | None) -> None:
    fehler = skill_pruefen(skill_kopieren(tmp_path, name))
    if satzteil is None:
        assert fehler == []
    else:
        assert fehler and any(satzteil in satz for satz in fehler), fehler


def test_fehlende_datei(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "ohne-blatt")
    (ordner / "stilblatt.css").unlink()
    assert skill_pruefen(ordner) == ["stilblatt.css fehlt."]


def test_datei_nur_in_genauer_schreibweise(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "klein")
    (ordner / "SKILL.md").rename(ordner / "skill.md")
    assert "SKILL.md fehlt." in skill_pruefen(ordner)


def test_windows_dateien_bestehen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "windows")
    for datei in ("SKILL.md", "stilblatt.css"):
        text = (ordner / datei).read_text(encoding="utf-8")
        (ordner / datei).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    for datei in ("stil.json", "herkunft.json"):
        text = (ordner / datei).read_text(encoding="utf-8")
        (ordner / datei).write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
    assert skill_pruefen(ordner) == []
    s = skill_laden(ordner)
    assert "\r" not in s.anleitung and "\r" not in s.stilblatt


def test_unbekannter_stand(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "stand-falsch", stand="fertig")
    fehler = skill_pruefen(ordner)
    assert len(fehler) == 1 and fehler[0].startswith("herkunft.json $.stand:"), fehler


def test_gemessen_ohne_vorbild(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "gemessen")
    stil = _json(ordner / "stil.json")
    stil["tempo"]["woerter_je_minute"]["herkunft"] = "gemessen"
    _json_schreiben(ordner / "stil.json", stil)
    fehler = skill_pruefen(ordner)
    assert len(fehler) == 1 and "gemessen" in fehler[0] and "tempo.woerter_je_minute" in fehler[0], fehler
    herkunft = _json(ordner / "herkunft.json")
    herkunft["vorbild"] = "erklaer-001"
    _json_schreiben(ordner / "herkunft.json", herkunft)
    assert skill_pruefen(ordner) == []


@pytest.mark.parametrize("feld, wert", [
    ("datum", "2026-02-30"),
    ("datum", "2026-12-16\n"),
    ("vorbild", "erklaer-001\n"),
    ("vorbild", "001-erklaervideo"),
    ("mandant", "Firma A"),
    ("grund", "x" * 1001),
])
def test_herkunft_felder(tmp_path: Path, feld: str, wert: str) -> None:
    ordner = skill_kopieren(tmp_path, "herkunft")
    herkunft = _json(ordner / "herkunft.json")
    herkunft[feld] = wert
    _json_schreiben(ordner / "herkunft.json", herkunft)
    fehler = skill_pruefen(ordner)
    assert len(fehler) == 1 and fehler[0].startswith("herkunft.json") and feld in fehler[0], fehler
    assert len(fehler[0]) <= 300, fehler


@pytest.mark.parametrize("grund", ["", "x", "Stilblatt: „@import“ ist nicht erlaubt.", 5, None])
def test_herkunft_mit_grund_ist_nicht_nutzbar(tmp_path: Path, grund: object) -> None:
    ordner = skill_kopieren(tmp_path, "abgelegt")
    assert [s.name for s in skills(tmp_path)] == ["abgelegt"]
    herkunft = _json(ordner / "herkunft.json")
    herkunft["grund"] = grund
    _json_schreiben(ordner / "herkunft.json", herkunft)
    fehler = skill_pruefen(ordner)
    if isinstance(grund, str):                      # wohlgeformt: genau der feste Satz, der grund wird nicht gezeigt
        assert fehler == [skill.ENTWURF_MIT_GRUND]
        assert skill.ENTWURF_MIT_GRUND == ("Der Entwurf wurde mit Fehlern abgelegt und ist nicht nutzbar "
                                           "(herkunft.json nennt einen Grund).")
        assert not grund or grund not in " ".join(fehler)
    else:                                           # kein Text: der Satz des Schemas bleibt
        assert len(fehler) == 1 and fehler[0].startswith("herkunft.json $.grund"), fehler
    with pytest.raises(SkillFehler):
        skill_laden(ordner)
    assert skills(tmp_path) == []


def test_herkunft_pruefen_wirft_nie() -> None:
    assert skill.herkunft_pruefen(None, None)
    assert skill.herkunft_pruefen([], {"x": [1]})
    assert skill.herkunft_pruefen({"stand": "entwurf"}, None)


def _kopf(name: str = "x", beschreibung: str = "Ein Satz.", rumpf: str = "## Wann nutzen\nImmer.\n") -> str:
    return f"---\nname: {name}\ndescription: {beschreibung}\n---\n{rumpf}"


def test_skill_md_kopf() -> None:
    assert skill_md_pruefen(_kopf(), "x") == []
    assert skill_md_pruefen("## Wann nutzen\nImmer.\n", "x")
    assert skill_md_pruefen("---\nname: x\ndescription: Ein Satz.\n", "x")
    assert any("description" in s for s in skill_md_pruefen(_kopf(beschreibung="a" * 1025), "x"))
    assert skill_md_pruefen(_kopf(beschreibung="a" * 1024), "x") == []
    assert any("description" in s for s in skill_md_pruefen("---\nname: x\n---\nText\n", "x"))
    assert any("name" in s for s in skill_md_pruefen(_kopf(name="y"), "x"))
    assert any("Anleitung" in s for s in skill_md_pruefen(_kopf(rumpf="\n  \n"), "x"))
    assert any("YAML" in s for s in skill_md_pruefen(_kopf(beschreibung="[offen"), "x"))
    assert any("20000" in s for s in skill_md_pruefen(_kopf(rumpf="a" * 20_000), "x"))
    assert skill_md_pruefen(_kopf().replace("\n", "\r\n"), "x") == []


def test_skill_laden_wirft_skillfehler_mit_allen_saetzen(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "zwei-fehler", stand="fertig")
    (ordner / "stilblatt.css").unlink()
    with pytest.raises(SkillFehler) as info:
        skill_laden(ordner)
    assert len(info.value.fehler) == 2, info.value.fehler
    assert isinstance(info.value, ValueError)


def test_kaputtes_json_und_zu_grosse_datei(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "kaputt-json")
    (ordner / "stil.json").write_text('{"version": NaN}', encoding="utf-8")
    (ordner / "SKILL.md").write_bytes(b"a" * (skill.DATEI_MAX_BYTES + 1))
    fehler = skill_pruefen(ordner)
    assert any(s.startswith("stil.json:") and "JSON" in s for s in fehler), fehler
    assert any(s.startswith("SKILL.md:") and str(skill.DATEI_MAX_BYTES) in s for s in fehler), fehler


def _verknuepfen(link: Path, ziel: Path) -> None:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))
    else:
        os.symlink(ziel, link, target_is_directory=True)


def test_verknuepfter_ordner_wird_nicht_geladen(tmp_path: Path) -> None:
    draussen = skill_kopieren(tmp_path / "draussen", "fremd")
    link = ablage.skills_ordner(tmp_path / "ablage") / "fremd"
    link.parent.mkdir(parents=True)
    _verknuepfen(link, draussen)
    try:
        fehler = skill_pruefen(link)
        assert fehler and "Verknüpfung" in fehler[0], fehler
        assert skills(tmp_path / "ablage") == []
    finally:
        os.rmdir(link) if sys.platform == "win32" else link.unlink()
    assert (draussen / "SKILL.md").exists()


def test_skills_ueberspringt_kaputte_und_wirft_nie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    skill_kopieren(tmp_path, "gut-a")
    kaputt = ablage.skills_ordner(tmp_path) / "kaputt"
    kaputt.mkdir()
    (kaputt / "SKILL.md").write_text("kein Kopf\n", encoding="utf-8")
    (ablage.skills_ordner(tmp_path) / "lose.txt").write_text("x", encoding="utf-8")
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    assert [s.name for s in skills()] == ["gut-a"]
    assert [s.name for s in skills(tmp_path)] == ["gut-a"]
    assert skills(tmp_path / "fehlt") == []


def test_skills_nach_name_sortiert(tmp_path: Path) -> None:
    for name in ("c-3", "a-1", "b-2"):
        skill_kopieren(tmp_path, name)
    assert [s.name for s in skills(tmp_path)] == ["a-1", "b-2", "c-3"]


def test_skills_ohne_ablage_leer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    assert skills() == []


def test_skill_kopieren_passt_an(tmp_path: Path) -> None:
    ordner = skill_kopieren(tmp_path, "angepasst", mandant="firma-a", stand="freigegeben", art="anleitung",
                            akzent="#22AA66", grund="hell")
    assert ordner == ablage.skills_ordner(tmp_path) / "angepasst"
    s = skill_laden(ordner)
    # freigegeben heisst seit Task 14: ein Eintrag im Freigabe-Register der Ablage; herkunft.json bleibt Entwurf
    assert (s.name, s.herkunft_mandant, s.stand, s.art) == ("angepasst", "firma-a", "entwurf", "anleitung")
    register = json.loads(ablage.freigaben_datei(tmp_path).read_text(encoding="utf-8"))
    assert register["freigaben"]["angepasst"]["mandant"] == "firma-a"
    assert register["freigaben"]["angepasst"]["pruefsumme"] == s.pruefsumme
    assert s.stil["aussehen"]["akzent"]["wert"] == "#22AA66"
    assert s.stil["aussehen"]["grund"]["wert"] == "hell"
    assert _json(MUSTER_SKILL / "herkunft.json")["stand"] == "entwurf"


# --- Schlusspruefung: der Kopf von SKILL.md ist dreifach begrenzt ------------------------------------------------


def _bombe(tiefe: int) -> str:
    """Ein Kopf, dessen Verweise sich je Stufe verzehnfachen (``name: *a<tiefe>``)."""
    zeilen = ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    for i in range(1, tiefe + 1):
        zeilen.append(f"a{i}: &a{i} [" + ", ".join([f"*a{i - 1}"] * 10) + "]")
    zeilen += [f"name: *a{tiefe}", "description: x"]
    return "---\n" + "\n".join(zeilen) + "\n---\nAnleitung\n"


def test_kopf_mit_ankern_wird_schnell_abgelehnt() -> None:
    import time
    anfang = time.perf_counter()
    fehler = skill_md_pruefen(_bombe(9), "x")
    assert time.perf_counter() - anfang < 5
    assert fehler == ["SKILL.md: der Kopf darf keine Anker oder Verweise enthalten."]
    # auch ein einzelner Anker ohne Verweis und ein Verweis allein
    assert skill_md_pruefen("---\nname: &n x\ndescription: Ein Satz.\n---\nText\n", "x") == [
        "SKILL.md: der Kopf darf keine Anker oder Verweise enthalten."]
    assert skill_md_pruefen("---\nname: *n\ndescription: Ein Satz.\n---\nText\n", "x")


def test_kopf_zu_tief_verschachtelt() -> None:
    satz = f"SKILL.md: der Kopf ist tiefer verschachtelt als {skill.KOPF_TIEFE_MAX} Ebenen."
    flach = "---\nname: x\ndescription: Ein Satz.\nmetadata:\n  a: b\nallowed-tools: [eins, zwei]\n---\nText\n"
    assert skill_md_pruefen(flach, "x") == []                       # zwei Ebenen braucht ein gueltiger Kopf
    tief = "---\nname: x\ndescription: Ein Satz.\nmetadata:\n  a:\n    b: c\n---\nText\n"
    assert skill_md_pruefen(tief, "x") == [satz]
    assert skill_md_pruefen("---\nname: x\ndescription: Ein Satz.\nliste: [[x]]\n---\nText\n", "x") == [satz]


def test_kopf_aus_zehntausend_klammern_ohne_rekursion() -> None:
    import time
    anfang = time.perf_counter()
    fehler = skill_md_pruefen("---\nname: " + "[" * 10_000 + "\n---\nText\n", "x")
    assert time.perf_counter() - anfang < 5
    assert fehler == [f"SKILL.md: der Kopf ist tiefer verschachtelt als {skill.KOPF_TIEFE_MAX} Ebenen."]
    fehler = skill_md_pruefen("---\n" + "- " * 5_000 + "x\n---\nText\n", "x")
    assert fehler == [f"SKILL.md: der Kopf ist tiefer verschachtelt als {skill.KOPF_TIEFE_MAX} Ebenen."]


def test_grosser_kopf_wird_vor_dem_yaml_abgelehnt(monkeypatch: pytest.MonkeyPatch) -> None:
    def nie(*args: object, **kwargs: object) -> None:
        raise AssertionError("YAML darf hier nicht gelesen werden")

    monkeypatch.setattr(skill.yaml, "parse", nie)
    monkeypatch.setattr(skill.yaml, "safe_load", nie)
    gross = "---\nname: x\ndescription: " + "a" * skill.SKILL_MD_MAX + "\n---\nText\n"
    assert skill_md_pruefen(gross, "x") == [
        f"SKILL.md: hat {len(gross)} Zeichen, erlaubt sind höchstens {skill.SKILL_MD_MAX}."]


def test_zeigen_reprt_nur_text_und_kuerzt_vorher() -> None:
    assert skill._zeigen("abc") == "'abc'"
    lang = skill._zeigen("x" * 10_000)
    assert len(lang) <= 60 and lang.endswith("…")
    assert skill._zeigen(["x"] * 10_000) == "<list>"
    assert skill._zeigen(None) == "<NoneType>" and skill._zeigen(7) == "<int>"

    class Teuer:
        def __repr__(self) -> str:
            raise AssertionError("repr darf nicht laufen")

    assert skill._zeigen(Teuer()) == "<Teuer>"

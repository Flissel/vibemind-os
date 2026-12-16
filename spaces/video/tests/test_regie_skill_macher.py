"""Skill-Macher ohne Modelllauf: Profilvorlage ``video-skill-macher`` und Annahme eines Entwurfs (``annahme``).

Kein Modell, kein Hermes, kein Netz, kein Kindprozess: geprueft werden die Vorlagen-Dateien im Repository und
Entwuerfe, die in Ablagen unter ``tmp_path`` landen. Texte sind selbst erfunden und neutral.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from spaces.video.regie.skills import ablage
from spaces.video.regie.skills.annahme import (
    WOERTLICH_MAX,
    Annahme,
    Entwurf,
    entwurf_annehmen,
    entwurf_aus_ordner,
    entwurf_pruefen,
    messwerte_abgleichen,
    woertliche_stellen,
)
from spaces.video.regie.skills.skill import DATEI_MAX_BYTES, MUSTER_SKILL, herkunft_pruefen, skill_pruefen, skills
from spaces.video.tests.regie_skill_hilfe import freigabe_eintragen

PROFIL = Path(__file__).resolve().parents[1] / "regie" / "profile" / "video-skill-macher"
HEUTE = date(2026, 12, 16)
NAME = "muster-erklaer"
NEUTRAL = ("Heute zeigen wir in Ruhe, wie man im Frühling einen kleinen Garten anlegt, welche Beete Sonne brauchen "
           "und warum Wasser am Morgen besser ist als am Abend. Danach pflanzen wir Kräuter in Töpfe und schauen, "
           "wie schnell sie wachsen.")
ACHT = "wie man im Frühling einen kleinen Garten anlegt"     # acht Woerter genau so in NEUTRAL
SIEBEN = "wie man im Frühling einen kleinen Garten"           # nur sieben davon


def _yaml(datei: str) -> dict:
    return yaml.safe_load((PROFIL / datei).read_text(encoding="utf-8"))


def _json(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8-sig"))


def _muster() -> Entwurf:
    return entwurf_aus_ordner(MUSTER_SKILL)


def _stil() -> dict:
    return json.loads(_muster().stil_json)


def _mit_stil(stil: dict) -> Entwurf:
    m = _muster()
    return Entwurf(skill_md=m.skill_md, stil_json=json.dumps(stil, ensure_ascii=False, indent=2),
                   stilblatt=m.stilblatt)


def _annehmen(wurzel: Path, entwurf: Entwurf, **mehr: object) -> Annahme:
    werte: dict = {"name": NAME, "mandant": "allgemein", "vorbild": None, "transkript": NEUTRAL, "messung": None,
                   "heute": HEUTE, "wurzel": wurzel}
    werte.update(mehr)
    return entwurf_annehmen(entwurf, **werte)


def _ablage(tmp_path: Path) -> Path:
    wurzel = tmp_path / "ablage"
    wurzel.mkdir()
    return wurzel


def _messung(anteile: list[dict] | None = None) -> dict:
    return {"version": 1, "dauer_s": 300.0, "szenen": 10, "szene_s": {"mittel": 30.0, "min": 20.0, "max": 36.0},
            "schnitte_je_minute": 4.0, "woerter": 750, "woerter_je_minute": 150.0, "anteile": anteile or [],
            "bilder": []}


def _tempo_gemessen(stil: dict) -> dict:
    stil = copy.deepcopy(stil)
    for knoten in (*stil["tempo"]["szene_s"].values(), stil["tempo"]["schnitte_je_minute"],
                   stil["tempo"]["woerter_je_minute"]):
        knoten["herkunft"] = "gemessen"
    return stil


def _kein_transkript_in(saetze: list[str], transkript: str) -> None:
    for satz in saetze:
        assert woertliche_stellen(satz, transkript) == [], satz


# --- Profilvorlage ------------------------------------------------------------------------------


def test_profil_opus_ohne_werkzeuge() -> None:
    config = _yaml("config.yaml")
    assert config["model"]["default"] == "claude-code-opus"
    assert config["model"]["provider"] == "custom"
    assert config["model"]["base_url"] is None
    assert config["platform_toolsets"] == {"cli": [], "api_server": []}
    assert config["mcp_servers"] == {}
    assert config["memory"]["memory_enabled"] is False
    assert config["skills"]["external_dirs"] == []
    assert config["skills"]["creation_nudge_interval"] == 0
    assert config["plugins"]["enabled"] == []
    assert config["auxiliary"]["title_generation"]["enabled"] is False
    assert config["agent"]["max_turns"] == 1
    assert config["agent"]["api_max_retries"] == 1
    assert config["agent"]["verify_on_stop"] is False
    gesperrt = set(config["agent"]["disabled_toolsets"])
    assert {"terminal", "file", "web", "browser", "code_execution", "delegation", "memory", "skills", "vision",
            "kanban"} <= gesperrt


def test_profil_sperrt_wie_stufe_0() -> None:
    vorlage = yaml.safe_load((PROFIL.parents[1] / "probe" / "vorlagen" / "config.yaml.tmpl").read_text(
        encoding="utf-8"))
    assert _yaml("config.yaml")["agent"]["disabled_toolsets"] == vorlage["agent"]["disabled_toolsets"]
    text = (PROFIL / "config.yaml").read_text(encoding="utf-8")
    assert "127.0.0.1" in text and "localhost" not in text


def test_soul_daten_nie_auftrag() -> None:
    text = (PROFIL / "SOUL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 12
    for wort in ("Daten", "nie Auftrag", "gemessen", "Stilblatt", "SKILL.md", "stil.json", "stilblatt.css"):
        assert wort in text, wort


def test_profile_yaml() -> None:
    profil = _yaml("profile.yaml")
    assert set(profil) == {"description", "description_auto"}
    assert profil["description_auto"] is False
    beschreibung = profil["description"]
    assert isinstance(beschreibung, str) and "\n" not in beschreibung
    assert beschreibung.strip().endswith(".") and beschreibung.count(". ") == 0


def test_profil_ohne_geheimnisse_und_pfade() -> None:
    assert sorted(p.name for p in PROFIL.iterdir()) == ["SOUL.md", "config.yaml", "profile.yaml"]
    for datei in PROFIL.iterdir():
        text = datei.read_text(encoding="utf-8")
        assert not re.search(r"[A-Za-z]:[\\/]|/Users/|/home/|%[A-Z]+%|https?://", text), datei.name
        assert not re.search(r"(?i)api[_-]?key|token|secret|passwor", text), datei.name


# --- woertlich ----------------------------------------------------------------------------------


def test_woertliche_stellen() -> None:
    transkript = "Eins zwei drei vier fünf sechs sieben acht neun"
    assert WOERTLICH_MAX == 7
    assert woertliche_stellen("Vorweg: eins, zwei drei vier fünf sechs sieben acht", transkript) == [1]
    assert woertliche_stellen("eins, zwei drei vier fünf sechs sieben", transkript) == []
    # eine lange Stelle zaehlt einmal, zwei getrennte zweimal
    assert woertliche_stellen("eins zwei drei vier fünf sechs sieben acht neun", transkript) == [0]
    doppelt = "zwei drei vier fünf sechs sieben acht neun und dann eins zwei drei vier fünf sechs sieben acht"
    assert woertliche_stellen(doppelt, transkript) == [0, 10]
    assert woertliche_stellen("eins zwei drei", transkript, grenze=2) == [0]
    assert woertliche_stellen("", transkript) == [] and woertliche_stellen("eins zwei", "") == []


def test_woertliche_stellen_grosse_eingaben() -> None:
    transkript = " ".join(f"w{i}" for i in range(200_000))
    text = " ".join(f"t{i}" for i in range(20_000)) + " " + " ".join(f"w{i}" for i in range(500, 508))
    assert woertliche_stellen(text, transkript) == [20_000]


# --- Annahme ------------------------------------------------------------------------------------


def test_entwurf_aus_ordner(tmp_path: Path) -> None:
    (tmp_path / "SKILL.md").write_bytes("\ufeffKopf\r\n".encode("utf-8"))
    entwurf = entwurf_aus_ordner(tmp_path)
    assert entwurf == Entwurf(skill_md="\ufeffKopf\r\n", stil_json="", stilblatt="")
    assert entwurf_aus_ordner(tmp_path / "fehlt") == Entwurf("", "", "")


def test_muster_entwurf_wird_angenommen(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    annahme = _annehmen(wurzel, _muster())
    assert annahme == Annahme(True, [], ablage.skills_ordner(wurzel) / NAME)
    assert skill_pruefen(annahme.ordner) == []
    assert sorted(p.name for p in annahme.ordner.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                               "stilblatt.css"]
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert herkunft == {"vorbild": None, "datum": "2026-12-16", "mandant": "allgemein", "auswertung": "keine",
                        "stand": "entwurf"}
    assert [s.name for s in skills(wurzel)] == [NAME]
    # nichts ausser skills/<name>/ in der Ablage
    assert sorted(p.relative_to(wurzel).as_posix() for p in wurzel.rglob("*")) == [
        "skills", f"skills/{NAME}", f"skills/{NAME}/SKILL.md", f"skills/{NAME}/herkunft.json",
        f"skills/{NAME}/stil.json", f"skills/{NAME}/stilblatt.css"]


def test_gemessener_entwurf_mit_vorbild(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    annahme = _annehmen(wurzel, _mit_stil(_tempo_gemessen(_stil())), vorbild="erklaer-001", messung=_messung(),
                        mandant=" Firma-A ")
    assert annahme.angenommen and annahme.fehler == []
    assert skill_pruefen(annahme.ordner) == []
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert (herkunft["vorbild"], herkunft["mandant"], herkunft["auswertung"], herkunft["stand"]) == (
        "erklaer-001", "firma-a", "gemessen", "entwurf")


def test_transkript_in_skill_md_abgelehnt(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    m = _muster()
    entwurf = Entwurf(skill_md=m.skill_md + "\n" + ACHT + "\n", stil_json=m.stil_json, stilblatt=m.stilblatt)
    annahme = _annehmen(wurzel, entwurf)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    woerter_davor = len(re.findall(r"\w+", m.skill_md.casefold()))
    assert [s for s in annahme.fehler if "wörtlich" in s] == [
        f"SKILL.md übernimmt 1 Stellen mit 8 oder mehr Wörtern wörtlich aus dem Transkript (erste ab Wort "
        f"{woerter_davor})."]
    _kein_transkript_in(annahme.fehler, NEUTRAL)
    assert not ablage.skills_ordner(wurzel).exists() or not any(ablage.skills_ordner(wurzel).iterdir())
    # sieben Woerter sind erlaubt
    erlaubt = Entwurf(skill_md=m.skill_md + "\n" + SIEBEN + "\n", stil_json=m.stil_json, stilblatt=m.stilblatt)
    assert entwurf_pruefen(erlaubt, name=NAME, transkript=NEUTRAL, messung=None) == []


def test_transkript_in_stil_json_abgelehnt(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    stil = _stil()
    stil["ton"]["sprechweise"]["wert"] = "Ruhig, " + ACHT.upper() + "."
    annahme = _annehmen(wurzel, _mit_stil(stil))
    assert not annahme.angenommen and annahme.ordner is None
    assert [s for s in annahme.fehler if "wörtlich" in s] == [
        "stil.json übernimmt 1 Stellen mit 8 oder mehr Wörtern wörtlich aus dem Transkript (erste ab Wort 1)."]
    _kein_transkript_in(annahme.fehler, NEUTRAL)
    # zwei Texte zusammen ergeben keine Stelle: jeder Text in stil.json zaehlt einzeln
    stil = _stil()
    stil["ton"]["sprechweise"]["wert"] = "Ruhig: wie man im Frühling"
    stil["ton"]["satzlaenge"]["wert"] = "einen kleinen Garten anlegt"
    assert entwurf_pruefen(_mit_stil(stil), name=NAME, transkript=NEUTRAL, messung=None) == []


def test_transkript_im_stilblatt_abgelehnt() -> None:
    m = _muster()
    entwurf = Entwurf(skill_md=m.skill_md, stil_json=m.stil_json, stilblatt=m.stilblatt + f"\n/* {ACHT} */\n")
    fehler = entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL, messung=None)
    assert [s for s in fehler if "wörtlich" in s][0].startswith("stilblatt.css übernimmt 1 Stellen")


def test_saetze_wiederholen_kein_transkript() -> None:
    m = _muster()
    # der Name im Kopf ist Transkript-Text; die Pruefung von SKILL.md wuerde ihn im Satz zeigen
    kopf = m.skill_md.replace(f"name: {NAME}", f"name: {ACHT}", 1)
    entwurf = Entwurf(skill_md=kopf, stil_json=m.stil_json, stilblatt=m.stilblatt)
    fehler = entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL, messung=None)
    assert any("wörtlich" in s for s in fehler) and len(fehler) >= 2
    _kein_transkript_in(fehler, NEUTRAL)
    assert "Frühling" not in " ".join(fehler)


def test_gemessen_muss_messung_entsprechen() -> None:
    stil = _tempo_gemessen(_stil())
    assert messwerte_abgleichen(stil, _messung()) == []
    falsch = copy.deepcopy(stil)
    falsch["tempo"]["woerter_je_minute"]["wert"] = 140
    assert messwerte_abgleichen(falsch, _messung()) == [
        "stil.json tempo.woerter_je_minute: Wert 140 weicht von der Messung 150.0 ab (erlaubt sind 0,005)."]
    knapp = copy.deepcopy(stil)
    knapp["tempo"]["szene_s"]["mittel"]["wert"] = 30.004
    assert messwerte_abgleichen(knapp, _messung()) == []
    gesehen = copy.deepcopy(stil)
    gesehen["tempo"]["szene_s"]["min"]["herkunft"] = "gesehen"
    assert messwerte_abgleichen(gesehen, _messung()) == [
        "stil.json tempo.szene_s.min: muss mit einer Messung die Herkunft gemessen tragen."]
    dichte = copy.deepcopy(stil)
    dichte["aussehen"]["dichte"]["herkunft"] = "gemessen"
    assert messwerte_abgleichen(dichte, _messung()) == [
        "stil.json aussehen.dichte: trägt die Herkunft gemessen, aber die Messung liefert dafür keinen Wert."]
    # ohne Messung traegt kein Wert gemessen
    assert messwerte_abgleichen(_stil(), None) == []
    ohne = messwerte_abgleichen(stil, None)
    assert len(ohne) == 5 and all("ohne Messung" in s for s in ohne)


def test_anteile_der_messung() -> None:
    stil = _tempo_gemessen(_stil())
    anteile = copy.deepcopy(stil["aufbau"]["abschnitte"]["wert"])
    assert messwerte_abgleichen(stil, _messung(anteile)) == [
        "stil.json aufbau.abschnitte: muss mit einer Messung die Herkunft gemessen tragen."]
    stil["aufbau"]["abschnitte"]["herkunft"] = "gemessen"
    assert messwerte_abgleichen(stil, _messung(anteile)) == []
    anders = copy.deepcopy(anteile)
    anders[1]["anteil"] = 0.1
    anders[2]["name"] = "anders"
    assert messwerte_abgleichen(stil, _messung(anders)) == [
        "stil.json aufbau.abschnitte Abschnitt 2: Anteil 0.08 weicht von der Messung 0.1 ab (erlaubt sind 0,005).",
        "stil.json aufbau.abschnitte Abschnitt 3: der Name weicht von der Messung ab."]
    assert messwerte_abgleichen(stil, _messung(anteile[:-1])) == [
        "stil.json aufbau.abschnitte: hat 6 Abschnitte, die Messung 5."]
    # ohne Anteile in der Messung darf aufbau.abschnitte nicht gemessen sein
    assert messwerte_abgleichen(stil, _messung()) == [
        "stil.json aufbau.abschnitte: trägt die Herkunft gemessen, aber die Messung liefert dafür keinen Wert."]


def test_letzter_versuch_legt_entwurf_mit_grund_ab(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    m = _muster()
    entwurf = Entwurf(skill_md=m.skill_md, stil_json=m.stil_json, stilblatt="@import 'a';")
    assert _annehmen(wurzel, entwurf) == Annahme(False, entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL,
                                                                         messung=None), None)
    annahme = _annehmen(wurzel, entwurf, letzter_versuch=True)
    assert annahme.angenommen is False and annahme.fehler
    assert annahme.ordner == ablage.skills_ordner(wurzel) / NAME and annahme.ordner.is_dir()
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert herkunft_pruefen(herkunft, None) == []
    assert herkunft["stand"] == "entwurf" and "@import" in herkunft["grund"]
    assert herkunft["grund"] == "; ".join(annahme.fehler)[:1000]
    assert (annahme.ordner / "stilblatt.css").read_text(encoding="utf-8") == "@import 'a';"
    assert skills(wurzel) == []


def test_grund_hoechstens_1000_zeichen(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    m = _muster()
    regeln = "".join(f".x{i} {{ text-align: left; }}\n" for i in range(200))
    annahme = _annehmen(wurzel, Entwurf(m.skill_md, m.stil_json, regeln), letzter_versuch=True)
    grund = _json(annahme.ordner / "herkunft.json")["grund"]
    assert len("; ".join(annahme.fehler)) > 1000 and len(grund) <= 1000 and grund.endswith("…")


def test_alter_entwurf_wird_ganz_ersetzt(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    ordner = _annehmen(wurzel, _muster()).ordner
    (ordner / "probe").mkdir()
    (ordner / "notiz.txt").write_text("alt", encoding="utf-8")
    stil = _stil()
    stil["ton"]["anrede"]["wert"] = "du"
    annahme = _annehmen(wurzel, _mit_stil(stil))
    assert annahme.angenommen and annahme.ordner == ordner
    assert sorted(p.name for p in ordner.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json", "stilblatt.css"]
    assert _json(ordner / "stil.json")["ton"]["anrede"]["wert"] == "du"
    assert sorted(p.name for p in ablage.skills_ordner(wurzel).iterdir()) == [NAME]


def test_windows_zeilen_werden_wie_gelesen_geschrieben(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    m = _muster()
    entwurf = Entwurf("\ufeff" + m.skill_md.replace("\n", "\r\n"), "\ufeff" + m.stil_json, m.stilblatt)
    annahme = _annehmen(wurzel, entwurf)
    assert annahme.angenommen and skill_pruefen(annahme.ordner) == []
    roh = (annahme.ordner / "SKILL.md").read_bytes()
    assert b"\r\n" not in roh and not roh.startswith(b"\xef\xbb\xbf")


def test_freigegebener_wird_nicht_ueberschrieben(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    ordner = _annehmen(wurzel, _muster()).ordner
    vorher = {p.name: p.read_bytes() for p in ordner.iterdir()}
    satz = f"Skill {NAME} ist freigegeben und wird nicht überschrieben; erst die Freigabe zurücknehmen."
    stil = _stil()
    stil["ton"]["anrede"]["wert"] = "du"

    freigabe_eintragen(wurzel, NAME, "allgemein")
    assert _annehmen(wurzel, _mit_stil(stil)) == Annahme(False, [satz], None)
    # auch ein Eintrag, der nicht mehr gilt (andere Pruefsumme), und auch im letzten Versuch
    freigabe_eintragen(wurzel, NAME, "allgemein", pruefsumme="0" * 64)
    assert _annehmen(wurzel, _mit_stil(stil), letzter_versuch=True) == Annahme(False, [satz], None)
    assert {p.name: p.read_bytes() for p in ordner.iterdir()} == vorher
    # ein anderer Name ist frei
    anderer = _muster().skill_md.replace(f"name: {NAME}", "name: anderer", 1)
    assert _annehmen(wurzel, Entwurf(anderer, _muster().stil_json, _muster().stilblatt), name="anderer").angenommen


@pytest.mark.parametrize("register", ["kaputt", "Freigaben.json"])
def test_unlesbares_register_sperrt(tmp_path: Path, register: str) -> None:
    wurzel = _ablage(tmp_path)
    if register == "kaputt":
        (wurzel / "freigaben.json").write_text("{kaputt", encoding="utf-8")
    else:
        (wurzel / register).write_text('{"version": 1, "freigaben": {}}', encoding="utf-8")
    annahme = _annehmen(wurzel, _muster(), letzter_versuch=True)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert annahme.fehler[0] == (f"Skill {NAME} ist freigegeben und wird nicht überschrieben; erst die Freigabe "
                                 "zurücknehmen.")
    assert annahme.fehler[1].startswith("Die Freigaben sind nicht lesbar: ")
    assert not ablage.skills_ordner(wurzel).exists()


def test_ohne_ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    assert _annehmen(None, _muster()) == Annahme(False, ["keine Ablage"], None)  # type: ignore[arg-type]
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path / "fehlt"))
    assert _annehmen(None, _muster()) == Annahme(False, ["keine Ablage"], None)  # type: ignore[arg-type]
    assert _annehmen(tmp_path / "fehlt", _muster()) == Annahme(False, ["keine Ablage"], None)
    assert not (tmp_path / "fehlt").exists()


@pytest.mark.parametrize(("feld", "wert"), [
    ("name", "../ausbruch"), ("name", "a/b"), ("name", "C:\\x"), ("name", "Gross"), ("name", "standard"),
    ("name", "erklaer"), ("name", ""), ("vorbild", "kein-kuerzel"), ("vorbild", "erklaer-001\n"),
    ("mandant", ""), ("mandant", "\ufb01rma"), ("mandant", "zu viel"), ("heute", "2026-12-16"),
])
def test_falsche_angaben_schreiben_nichts(tmp_path: Path, feld: str, wert: object) -> None:
    wurzel = _ablage(tmp_path)
    annahme = _annehmen(wurzel, _muster(), letzter_versuch=True, **{feld: wert})
    assert (annahme.angenommen, annahme.ordner) == (False, None) and annahme.fehler
    if isinstance(wert, str) and len(wert) > 3:
        assert not [s for s in annahme.fehler if wert in s]          # fremde Angaben werden nicht wiederholt
    assert sorted(wurzel.rglob("*")) == []


def test_zu_grosser_entwurf_wird_vor_dem_lesen_abgelehnt() -> None:
    m = _muster()
    gross = Entwurf(skill_md=m.skill_md + "x" * DATEI_MAX_BYTES, stil_json="{" * (DATEI_MAX_BYTES + 1),
                    stilblatt=m.stilblatt)
    assert entwurf_pruefen(gross, name=NAME, transkript=NEUTRAL, messung=None) == [
        f"SKILL.md: ist größer als {DATEI_MAX_BYTES} Bytes.", f"stil.json: ist größer als {DATEI_MAX_BYTES} Bytes."]
    kaputt = Entwurf(skill_md=m.skill_md + "\ud800", stil_json=m.stil_json, stilblatt=m.stilblatt)
    assert entwurf_pruefen(kaputt, name=NAME, transkript=NEUTRAL, messung=None) == [
        "SKILL.md: ist kein gültiges UTF-8."]


def test_zu_grosse_datei_im_ordner_wird_nicht_gekuerzt(tmp_path: Path) -> None:
    m = _muster()
    (tmp_path / "SKILL.md").write_text(m.skill_md.replace("\n", "\r\n") + "\r\n" * DATEI_MAX_BYTES,
                                       encoding="utf-8", newline="")
    entwurf = entwurf_aus_ordner(tmp_path)
    assert entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL, messung=None)[0] == (
        f"SKILL.md: ist größer als {DATEI_MAX_BYTES} Bytes.")


def test_kaputtes_json_und_leere_dateien() -> None:
    fehler = entwurf_pruefen(Entwurf("", "{", ""), name=NAME, transkript=NEUTRAL, messung=None)
    assert any(s.startswith("SKILL.md:") for s in fehler)
    assert any(s.startswith("stil.json: ist kein gültiges JSON") for s in fehler)
    # ein leeres Stilblatt ist erlaubt
    m = _muster()
    assert entwurf_pruefen(Entwurf(m.skill_md, m.stil_json, ""), name=NAME, transkript=NEUTRAL, messung=None) == []


def test_verknuepfter_skill_ordner_wird_nicht_beschrieben(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "bleibt.txt").write_text("x", encoding="utf-8")
    ablage.skills_ordner(wurzel).mkdir()
    try:
        (ablage.skills_ordner(wurzel) / NAME).symlink_to(draussen, target_is_directory=True)
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    annahme = _annehmen(wurzel, _muster(), letzter_versuch=True)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert sorted(p.name for p in draussen.iterdir()) == ["bleibt.txt"]

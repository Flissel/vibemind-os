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
from jsonschema import Draft202012Validator

from spaces.video.regie.skills import ablage, annahme as annahme_modul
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
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.freigabe import FreigabeFehler, vorschau
from spaces.video.regie.skills.skill import (
    DATEI_MAX_BYTES,
    ENTWURF_MIT_GRUND,
    HERKUNFT_SCHEMA,
    MUSTER_SKILL,
    herkunft_pruefen,
    skill_laden,
    skill_pruefen,
    skills,
)
from spaces.video.regie.skills.zuordnung import ZuordnungFehler, zuordnen
from spaces.video.tests.regie_skill_hilfe import bild_bestanden, freigabe_eintragen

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
    werte: dict = {"name": NAME, "mandant": "allgemein", "vorbild": None, "heute": HEUTE, "wurzel": wurzel}
    werte.update(mehr)
    return entwurf_annehmen(entwurf, **werte)


def _katalog(wurzel: Path, kuerzel: str = "erklaer-001", *, transkript: str = NEUTRAL, messung: object = None,
             auswertung: str = "gemessen") -> str:
    """Ein Katalog-Eintrag ``<wurzel>/katalog/<kuerzel>/``, wie ``katalog.messen`` ihn nach einem gelungenen Lauf
    hinterlaesst (``quelle.json``, ``transkript.json``, ``messung.json``); gibt das Kuerzel zurueck."""
    ordner = ablage.katalog_ordner(wurzel) / kuerzel
    ordner.mkdir(parents=True)
    quelle = {"kuerzel": kuerzel, "format": "erklaervideo", "herkunft": {"art": "datei", "name": "vorbild.mp4"},
              "geholt_am": "2026-12-01", "rechte": "eigene Aufnahme", "auswertung": auswertung}
    (ordner / "quelle.json").write_text(json.dumps(quelle), encoding="utf-8")
    zeilen = [{"ab_s": 0.0, "bis_s": 5.0, "text": transkript}]
    (ordner / "transkript.json").write_text(json.dumps(zeilen), encoding="utf-8")       # ASCII, auch Surrogate
    (ordner / "messung.json").write_text(json.dumps(_messung() if messung is None else messung), encoding="utf-8")
    return kuerzel


def _gemessen_entwurf(entwurf: Entwurf) -> Entwurf:
    """``entwurf`` mit den fuenf Tempo-Werten als gemessen (sie gleichen ``_messung()``)."""
    stil = _tempo_gemessen(json.loads(entwurf.stil_json))
    return Entwurf(entwurf.skill_md, json.dumps(stil, ensure_ascii=False, indent=2), entwurf.stilblatt)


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


def _baum(wurzel: Path) -> dict[str, bytes | None]:
    """Der ganze Baum der Ablage: relativer Pfad -> Bytes (Ordner: None)."""
    return {p.relative_to(wurzel).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(wurzel.rglob("*"))}


def _schema_gueltig(herkunft: dict) -> bool:
    return Draft202012Validator(_json(HERKUNFT_SCHEMA)).is_valid(herkunft)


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
    annahme = _annehmen(wurzel, _mit_stil(_tempo_gemessen(_stil())), vorbild=_katalog(wurzel), mandant=" Firma-A ")
    assert annahme.angenommen and annahme.fehler == []
    assert skill_pruefen(annahme.ordner) == []
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert (herkunft["vorbild"], herkunft["mandant"], herkunft["auswertung"], herkunft["stand"]) == (
        "erklaer-001", "firma-a", "gemessen", "entwurf")


def test_transkript_in_skill_md_abgelehnt(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    m = _muster()
    entwurf = _gemessen_entwurf(Entwurf(skill_md=m.skill_md + "\n" + ACHT + "\n", stil_json=m.stil_json,
                                        stilblatt=m.stilblatt))
    annahme = _annehmen(wurzel, entwurf, vorbild=_katalog(wurzel))
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    woerter_davor = len(re.findall(r"\w+", m.skill_md.casefold()))
    assert [s for s in annahme.fehler if "wörtlich" in s] == [
        f"SKILL.md übernimmt 1 Stellen mit 8 oder mehr Wörtern wörtlich aus dem Transkript (erste ab Wort "
        f"{woerter_davor})."]
    _kein_transkript_in(annahme.fehler, NEUTRAL)
    assert sorted(_baum(wurzel)) == ["katalog", "katalog/erklaer-001", "katalog/erklaer-001/messung.json",
                                      "katalog/erklaer-001/quelle.json", "katalog/erklaer-001/transkript.json"]
    # ohne Vorbild gibt es kein Transkript: derselbe Entwurf geht durch
    assert _annehmen(wurzel, Entwurf(m.skill_md + "\n" + ACHT + "\n", m.stil_json, m.stilblatt)).angenommen
    # sieben Woerter sind erlaubt
    erlaubt = Entwurf(skill_md=m.skill_md + "\n" + SIEBEN + "\n", stil_json=m.stil_json, stilblatt=m.stilblatt)
    assert entwurf_pruefen(erlaubt, name=NAME, transkript=NEUTRAL, messung=None) == []


def test_transkript_in_stil_json_abgelehnt(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    vorbild = _katalog(wurzel)
    leer = _baum(wurzel)
    stil = _tempo_gemessen(_stil())
    stil["ton"]["sprechweise"]["wert"] = "Ruhig, " + ACHT.upper() + "."
    annahme = _annehmen(wurzel, _mit_stil(stil), vorbild=vorbild)
    assert not annahme.angenommen and annahme.ordner is None
    assert [s for s in annahme.fehler if "wörtlich" in s] == [
        "stil.json übernimmt 1 Stellen mit 8 oder mehr Wörtern wörtlich aus dem Transkript (erste ab Wort 1)."]
    _kein_transkript_in(annahme.fehler, NEUTRAL)
    assert _baum(wurzel) == leer
    # auch ueber einem vorhandenen Entwurf bleibt die Ablage, wie sie war
    assert _annehmen(wurzel, _muster()).angenommen
    vorher = _baum(wurzel)
    assert not _annehmen(wurzel, _mit_stil(stil), vorbild=vorbild).angenommen
    assert _baum(wurzel) == vorher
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
    assert _schema_gueltig(herkunft) and herkunft_pruefen(herkunft, None) == [ENTWURF_MIT_GRUND]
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
    baum = _baum(wurzel)
    assert _annehmen(wurzel, _mit_stil(stil)) == Annahme(False, [satz], None)
    assert _baum(wurzel) == baum
    # auch ein Eintrag, der nicht mehr gilt (andere Pruefsumme), und auch im letzten Versuch
    freigabe_eintragen(wurzel, NAME, "allgemein", pruefsumme="0" * 64)
    baum = _baum(wurzel)
    assert _annehmen(wurzel, _mit_stil(stil), letzter_versuch=True) == Annahme(False, [satz], None)
    assert _baum(wurzel) == baum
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
    baum = _baum(wurzel)
    annahme = _annehmen(wurzel, _muster(), letzter_versuch=True)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert annahme.fehler[0] == (f"Skill {NAME} ist freigegeben und wird nicht überschrieben; erst die Freigabe "
                                 "zurücknehmen.")
    assert annahme.fehler[1].startswith("Die Freigaben sind nicht lesbar: ")
    assert _baum(wurzel) == baum and not ablage.skills_ordner(wurzel).exists()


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
    ("mandant", ""), ("mandant", "\ufb01rma"), ("mandant", "zu viel"), ("mandant", "1marke"), ("mandant", "x" * 42),
    ("heute", "2026-12-16"),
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


# --- Fix-Runde 1: abgelegte Entwuerfe mit Fehlern sind nie nutzbar -------------------------------


def _mit_fehlern(fall: str, wurzel: Path) -> tuple[Entwurf, dict, str]:
    """Ein Entwurf, dessen einziger Fehler einer ist, den ``skill_laden`` selbst nicht sieht; dazu die Angaben (ein
    Vorbild liegt dann im Katalog von ``wurzel``) und ein Stueck des erwarteten Satzes."""
    m = _muster()
    if fall == "transkript":
        stil = _tempo_gemessen(_stil())
        stil["ton"]["sprechweise"]["wert"] = "Ruhig, " + ACHT + "."
        return _mit_stil(stil), {"vorbild": _katalog(wurzel)}, "wörtlich"
    if fall == "messung":
        stil = _tempo_gemessen(_stil())
        stil["tempo"]["woerter_je_minute"]["wert"] = 140
        return _mit_stil(stil), {"vorbild": _katalog(wurzel)}, "weicht von der Messung"
    if fall == "leere_messung":
        return _mit_stil(_tempo_gemessen(_stil())), {"vorbild": _katalog(wurzel, messung={})}, "keinen gültigen Wert"
    assert fall == "stilblatt_zu_gross"
    return Entwurf(m.skill_md, m.stil_json, "/*" + "x" * DATEI_MAX_BYTES + "*/"), {}, "größer als"


@pytest.mark.parametrize("fall", ["transkript", "messung", "leere_messung", "stilblatt_zu_gross"])
def test_abgelegter_entwurf_mit_fehlern_ist_nicht_nutzbar(tmp_path: Path, fall: str) -> None:
    wurzel = _ablage(tmp_path)
    entwurf, angaben, satzteil = _mit_fehlern(fall, wurzel)
    annahme = _annehmen(wurzel, entwurf, letzter_versuch=True, **angaben)
    assert annahme.angenommen is False and any(satzteil in s for s in annahme.fehler), annahme.fehler
    assert annahme.ordner == ablage.skills_ordner(wurzel) / NAME
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert _schema_gueltig(herkunft) and herkunft["grund"] and herkunft["stand"] == "entwurf"
    assert skill_pruefen(annahme.ordner) == [ENTWURF_MIT_GRUND]
    assert skills(wurzel) == []
    with pytest.raises(Exception, match="nicht nutzbar"):
        skill_laden(annahme.ordner)
    # Gegenprobe: ohne grund waere der Ordner ladbar, es sperrt allein die Regel des Laders
    ohne = {k: v for k, v in herkunft.items() if k != "grund"}
    assert herkunft_pruefen(ohne, _json(annahme.ordner / "stil.json")) == []
    if fall == "stilblatt_zu_gross":
        assert (annahme.ordner / "stilblatt.css").read_bytes() == b""        # nichts vom Inhalt abgelegt


def _abgelegt_mit_bild(wurzel: Path, entwurf: Entwurf, **angaben: object) -> Path:
    annahme = _annehmen(wurzel, entwurf, **angaben)
    bild_bestanden(annahme.ordner, wurzel)          # die Bildpruefung waere bestanden
    return annahme.ordner


def test_zuordnung_gibt_abgelegten_entwurf_nicht_heraus(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    entwurf, angaben, _ = _mit_fehlern("transkript", wurzel)
    _abgelegt_mit_bild(wurzel, entwurf, letzter_versuch=True, **angaben)
    with pytest.raises(ZuordnungFehler, match=re.escape(ENTWURF_MIT_GRUND)):
        zuordnen(Auftrag(mandant="allgemein", skill=NAME), wurzel=wurzel, auch_entwurf=True)
    nach_art = zuordnen(Auftrag(mandant="allgemein", konzept_art="produkt-erklaerung"), wurzel=wurzel,
                        auch_entwurf=True)
    assert nach_art.skill is None
    # Gegenprobe: ein sauberer Entwurf an derselben Stelle gilt im Probelauf
    _abgelegt_mit_bild(wurzel, _muster())
    z = zuordnen(Auftrag(mandant="allgemein", skill=NAME), wurzel=wurzel, auch_entwurf=True)
    assert (z.skill.name, z.probelauf) == (NAME, True)


def test_vorschau_und_freigabe_verweigern_abgelegten_entwurf(tmp_path: Path) -> None:
    from spaces.video.regie.skills import freigabe
    wurzel = _ablage(tmp_path)
    entwurf, angaben, _ = _mit_fehlern("transkript", wurzel)
    ordner = _abgelegt_mit_bild(wurzel, entwurf, letzter_versuch=True, **angaben)
    with pytest.raises(FreigabeFehler) as fehler:
        vorschau(NAME, "allgemein", wurzel)
    assert f"Skill {NAME}: {ENTWURF_MIT_GRUND}" in fehler.value.fehler
    summe = "0" * 64
    with pytest.raises(FreigabeFehler) as fehler:
        getattr(freigabe, "freigeben")(NAME, "allgemein", heute=HEUTE, erwartet=summe, wurzel=wurzel)
    assert f"Skill {NAME}: {ENTWURF_MIT_GRUND}" in fehler.value.fehler
    assert sorted(p.name for p in wurzel.iterdir()) == ["bildpruefung", "katalog", "skills"]  # kein Register
    assert ordner.is_dir()
    # Gegenprobe: der saubere Entwurf kommt in die Vorschau
    _abgelegt_mit_bild(wurzel, _muster())
    assert vorschau(NAME, "allgemein", wurzel)[0] == f"Skill: {NAME}"


def test_sauberer_entwurf_ersetzt_abgelegten_mit_fehlern(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    entwurf, angaben, _ = _mit_fehlern("transkript", wurzel)
    ordner = _annehmen(wurzel, entwurf, letzter_versuch=True, **angaben).ordner
    assert "grund" in _json(ordner / "herkunft.json") and skills(wurzel) == []
    annahme = _annehmen(wurzel, _muster())
    assert annahme == Annahme(True, [], ordner)
    assert "grund" not in _json(ordner / "herkunft.json")
    assert skill_pruefen(ordner) == [] and [s.name for s in skills(wurzel)] == [NAME]


def test_ungueltiges_utf8_im_ordner(tmp_path: Path) -> None:
    quelle = tmp_path / "quelle"
    quelle.mkdir()
    m = _muster()
    (quelle / "SKILL.md").write_bytes(m.skill_md.encode("utf-8") + b"\xff\xfe")
    (quelle / "stil.json").write_text(m.stil_json, encoding="utf-8")
    (quelle / "stilblatt.css").write_text(m.stilblatt, encoding="utf-8")
    entwurf = entwurf_aus_ordner(quelle)
    assert entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL, messung=None) == [
        "SKILL.md: ist kein gültiges UTF-8."]
    wurzel = _ablage(tmp_path)
    annahme = _annehmen(wurzel, entwurf, letzter_versuch=True)
    assert annahme.angenommen is False and annahme.ordner is not None
    assert (annahme.ordner / "SKILL.md").read_bytes() == b""
    assert "UTF-8" in _json(annahme.ordner / "herkunft.json")["grund"]
    assert ENTWURF_MIT_GRUND in skill_pruefen(annahme.ordner)
    # ein Transkript mit Ersatzzeichen im Katalog wirft auch nicht
    vorbild = _katalog(wurzel, transkript="\udcff " + NEUTRAL)
    assert _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild=vorbild).angenommen


def test_zu_grosse_datei_mit_angeschnittenem_zeichen(tmp_path: Path) -> None:
    (tmp_path / "stilblatt.css").write_text("ä" * (DATEI_MAX_BYTES // 2 + 1), encoding="utf-8")
    entwurf = entwurf_aus_ordner(tmp_path)
    fehler = entwurf_pruefen(entwurf, name=NAME, transkript=NEUTRAL, messung=None)
    assert f"stilblatt.css: ist größer als {DATEI_MAX_BYTES} Bytes." in fehler


@pytest.mark.parametrize("vorher_da", [False, True])
def test_spaete_sperre_laesst_die_ablage_wie_sie_war(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     vorher_da: bool) -> None:
    from spaces.video.regie.skills.freigabe import Freigabe
    wurzel = _ablage(tmp_path)
    if vorher_da:
        assert _annehmen(wurzel, _muster()).angenommen
    baum = _baum(wurzel)
    antworten = [{}, {NAME: Freigabe(skill=NAME, mandant="allgemein", pruefsumme="0" * 64, datum="2026-12-16")}]
    monkeypatch.setattr(annahme_modul, "freigaben_lesen", lambda _ort: antworten.pop(0))
    annahme = _annehmen(wurzel, _muster(), letzter_versuch=True)
    assert annahme == Annahme(False, [f"Skill {NAME} ist freigegeben und wird nicht überschrieben; erst die "
                                      "Freigabe zurücknehmen."], None)
    assert antworten == [] and _baum(wurzel) == baum


@pytest.mark.parametrize("fehlschlaege", [(1,), (2,), (2, 3)])
def test_umsetzen_scheitert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fehlschlaege: tuple[int, ...]) -> None:
    wurzel = _ablage(tmp_path)
    skills_ordner = ablage.skills_ordner(wurzel)
    alt = _annehmen(wurzel, _muster()).ordner
    alt_inhalt = {p.name: p.read_bytes() for p in alt.iterdir()}
    echt = annahme_modul.os.replace
    aufrufe: list[int] = []

    def ersetzen(quelle: object, ziel: object) -> None:
        aufrufe.append(len(aufrufe) + 1)
        if aufrufe[-1] in fehlschlaege:
            raise PermissionError("gesperrt")
        echt(quelle, ziel)

    stil = _stil()
    stil["ton"]["anrede"]["wert"] = "du"
    monkeypatch.setattr(annahme_modul.os, "replace", ersetzen)
    annahme = _annehmen(wurzel, _mit_stil(stil))
    monkeypatch.undo()
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert str(tmp_path) not in " ".join(annahme.fehler)
    if fehlschlaege == (2, 3):
        versteckt = [p for p in skills_ordner.iterdir() if p.name.startswith(f".{NAME}.alt-")]
        assert len(versteckt) == 1 and not alt.exists()
        assert annahme.fehler == [f"Ordner {NAME}: nicht geschrieben (PermissionError); der bisherige Entwurf liegt "
                                  f"jetzt in skills/{versteckt[0].name}."]
        assert {p.name: p.read_bytes() for p in versteckt[0].iterdir()} == alt_inhalt
        assert sorted(p.name for p in skills_ordner.iterdir()) == [versteckt[0].name]
        assert skills(wurzel) == []
    else:
        assert annahme.fehler == [f"Ordner {NAME}: nicht geschrieben (PermissionError)."]
        assert {p.name: p.read_bytes() for p in alt.iterdir()} == alt_inhalt and skill_pruefen(alt) == []
        assert sorted(p.name for p in skills_ordner.iterdir()) == [NAME]
        assert [s.name for s in skills(wurzel)] == [NAME]


# --- Schlusspruefung: Transkript und Messung kommen aus dem Katalog --------------------------------


def test_entwurf_annehmen_hat_kein_transkript_und_keine_messung() -> None:
    import inspect
    assert not {"transkript", "messung"} & set(inspect.signature(entwurf_annehmen).parameters)


def test_vorbild_ohne_katalog(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    annahme = _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild="erklaer-042", letzter_versuch=True)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert annahme.fehler == ["Vorbild aus dem Katalog nicht lesbar: erklaer-042: fehlt, ist kein Ordner oder eine "
                              "Verknüpfung."]
    assert _baum(wurzel) == {}


def test_vorbild_nicht_gemessen(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    vorbild = _katalog(wurzel, auswertung="offen")
    baum = _baum(wurzel)
    annahme = _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild=vorbild, letzter_versuch=True)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert annahme.fehler == ["Vorbild aus dem Katalog nicht lesbar: erklaer-001: ist nicht gemessen (auswertung ist "
                              "nicht gemessen)."]
    assert _baum(wurzel) == baum


@pytest.mark.parametrize("transkript", ["", "   ", "\u200b\n"])
def test_vorbild_mit_leerem_transkript(tmp_path: Path, transkript: str) -> None:
    wurzel = _ablage(tmp_path)
    vorbild = _katalog(wurzel, transkript=transkript)
    baum = _baum(wurzel)
    annahme = _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild=vorbild, letzter_versuch=True)
    assert annahme == Annahme(False, ["Vorbild aus dem Katalog nicht lesbar: erklaer-001: das Transkript ist leer."],
                              None)
    assert _baum(wurzel) == baum


def test_vorbild_ohne_messung_oder_transkript_datei(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    vorbild = _katalog(wurzel)
    (ablage.katalog_ordner(wurzel) / vorbild / "messung.json").unlink()
    annahme = _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild=vorbild)
    assert annahme.fehler == ["Vorbild aus dem Katalog nicht lesbar: erklaer-001: messung.json fehlt; der Eintrag ist "
                              "nicht fertig gemessen."]
    (ablage.katalog_ordner(wurzel) / vorbild / "transkript.json").write_bytes(b" " * (2 * 1024 * 1024 + 1))
    annahme = _annehmen(wurzel, _gemessen_entwurf(_muster()), vorbild=vorbild)
    assert annahme.fehler == [f"Vorbild aus dem Katalog nicht lesbar: erklaer-001: transkript.json ist größer als "
                              f"{2 * 1024 * 1024} Bytes."]


def test_woertlich_gegen_das_transkript_des_katalogs(tmp_path: Path) -> None:
    wurzel = _ablage(tmp_path)
    vorbild = _katalog(wurzel)
    m = _muster()
    acht = _gemessen_entwurf(Entwurf(m.skill_md + "\n" + ACHT + "\n", m.stil_json, m.stilblatt))
    annahme = _annehmen(wurzel, acht, vorbild=vorbild)
    assert (annahme.angenommen, annahme.ordner) == (False, None)
    assert [s for s in annahme.fehler if "wörtlich" in s] and len(annahme.fehler) == 1, annahme.fehler
    sieben = _gemessen_entwurf(Entwurf(m.skill_md + "\n" + SIEBEN + "\n", m.stil_json, m.stilblatt))
    annahme = _annehmen(wurzel, sieben, vorbild=vorbild)
    assert annahme.angenommen, annahme.fehler
    herkunft = _json(annahme.ordner / "herkunft.json")
    assert (herkunft["vorbild"], herkunft["auswertung"]) == ("erklaer-001", "gemessen")


@pytest.mark.parametrize("text", [
    "eins zwei drei vier fünf sechs sieben acht",
    "eins zwei\u200b drei vier fünf sechs sieben acht",          # Nullbreite in einem Wort
    "ein\u200bs zwei drei vier fünf sechs sieben acht",
    "eins zwei drei vier fün\u00adf sechs sieben acht",          # weiches Trennzeichen
    "EINS ZWEI DREI VIER FUENF SECHS SIEBEN ACHT",
    "ｅｉｎｓ zwei drei vier fünf sechs sieben acht",              # Vollbreite (NFKC)
])
def test_woertlich_gefaltet(text: str) -> None:
    assert woertliche_stellen(text, "Eins zwei drei vier fünf sechs sieben acht neun") == [0]


def test_woertlich_umlaute_beidseitig_gefaltet() -> None:
    transkript = "Viele Grüße an alle, die heute mit uns den Garten anlegen"
    assert woertliche_stellen("viele Gruesse an alle, die heute mit uns", transkript) == [0]
    assert woertliche_stellen("Viele Grüße an alle, die heute mit uns", transkript.replace("Grüße", "Gruesse")) == [0]
    assert woertliche_stellen("Viele Gru\u0308ße an alle, die heute mit uns", transkript) == [0]    # zerlegtes ü
    assert woertliche_stellen("Viele Grüße an alle, die morgen mit uns", transkript) == []

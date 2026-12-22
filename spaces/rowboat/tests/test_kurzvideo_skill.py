"""Disk-Skill kurzvideo-konzept (deploy/headless/skills/kurzvideo-konzept/SKILL.md) mit eingebetteter Seitenvorlage.

Die Zahlen im Skill kommen aus den Konstanten des Pruefprogramms ``kurzvideo_lesen``; das Beispiel der Vorlage muss
dessen Pruefung bestehen.
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

TESTS = Path(__file__).resolve().parent
ROWBOAT = TESTS.parent
WURZEL = ROWBOAT.parents[1]
HEADLESS = ROWBOAT / "deploy" / "headless"
SKILL = HEADLESS / "skills" / "kurzvideo-konzept" / "SKILL.md"
AUFTRAEGE = HEADLESS / "auftraege"
RUNTIME = ROWBOAT / "rowboat" / "apps" / "x" / "packages" / "core" / "src" / "runtime"
WORKER = WURZEL / "spaces" / "marketing" / "workers"

WERKZEUGE = ["file-readText", "file-writeText", "file-editText", "file-mkdir", "file-list", "file-grep", "file-glob"]
UEBERSCHRIFTEN = ["## Wann", "## Ablauf", "## Harte Regeln", "## Datenblock", "## Bildart wählen", "## Vorlage",
                  "## Ändern", "## Übergabe", "## Vor dem Abschluss"]
BLOCK = '<script type="application/json" id="rowboat-konzept">'


def _laden(name: str, datei: Path):
    spec = importlib.util.spec_from_file_location(name, datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl = _laden("auftraege_konzept_lesen_fuer_skill", AUFTRAEGE / "konzept_lesen.py")
kv = _laden("auftraege_kurzvideo_lesen_fuer_skill", AUFTRAEGE / "kurzvideo_lesen.py")

_HTML_BLOCK = re.compile(r"```html\n(.*?)```", re.S)


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _kopf() -> dict:
    return yaml.safe_load(_text().split("---")[1])


def _vorlage() -> str:
    bloecke = _HTML_BLOCK.findall(_text())
    assert len(bloecke) == 1
    return bloecke[0]


def _ohne_vorlage() -> str:
    return _HTML_BLOCK.sub("", _text())


def _abschnitt(ueberschrift: str) -> str:
    text = _ohne_vorlage()
    start = text.index(f"\n{ueberschrift}\n")
    ende = text.find("\n## ", start + 1)
    return text[start:] if ende < 0 else text[start:ende]


def _skript() -> str:
    html = _vorlage()
    anfang = html.rindex("<script>") + len("<script>")
    return html[anfang:html.index("</script>", anfang)]


def test_kopf():
    kopf = _kopf()
    assert kopf["name"] == "kurzvideo-konzept"
    assert isinstance(kopf["description"], str) and kopf["description"].strip()
    assert "Reel" in kopf["description"]
    assert kopf["tools"] == WERKZEUGE


def test_werkzeuge_gibt_es_im_fork():
    if not RUNTIME.is_dir():
        pytest.skip("Fork-Quellen fehlen")
    quellen = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in RUNTIME.rglob("*.ts"))
    for name in _kopf()["tools"]:
        assert f'"{name}"' in quellen or f"'{name}'" in quellen, name


def test_laenge():
    assert len(_text()) <= 19000


def test_ueberschriften_in_reihenfolge():
    text = _ohne_vorlage()
    positionen = []
    for u in UEBERSCHRIFTEN:
        treffer = [m.start() for m in re.finditer(rf"^{re.escape(u)}$", text, re.M)]
        assert len(treffer) == 1, u
        positionen.append(treffer[0])
    assert positionen == sorted(positionen)


def test_genau_eine_vorlage():
    assert _text().count("```html") == 1
    assert len(_HTML_BLOCK.findall(_text())) == 1
    assert _vorlage().lstrip().lower().startswith("<!doctype html>")


def test_reihenfolge_der_teile():
    html = _vorlage()
    stellen = [html.index("<title>"), html.index(BLOCK), html.index("<style>"), html.index("<h1"),
               html.rindex("<script>")]
    assert stellen == sorted(stellen) and len(set(stellen)) == len(stellen)


def test_titel_zweimal_gleich():
    html = _vorlage()
    titel = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
    h1 = re.search(r"<h1>(.*?)</h1>", html, re.S).group(1).strip()
    assert titel and titel == h1
    assert re.search(r'<p id="zusammenfassung">[^<]{20,}</p>', html)


def test_beispiel_ist_gueltig():
    html = _vorlage()
    objekt, satz = kv.lesen(html, kl)
    assert satz is None and objekt is not None
    assert kv.pruefen(objekt) == []
    assert objekt["sekunden"] == 60 and len(objekt["abschnitte"]) == 8
    abschnitte = objekt["abschnitte"]
    assert {a["bild"] for a in abschnitte} == set(kv.BILDER)
    assert any(a["bild"] == "bild" and "datei" in a for a in abschnitte)
    assert any(a["bild"] == "bild" and "motiv" in a for a in abschnitte)
    assert any(a["bild"] == "clip" and "motiv" in a and "bewegung" in a for a in abschnitte)
    daten = kl._json_parse(kl._block_finden(html))
    assert f"[[{objekt['bauanleitung']}]]" in daten["bezuege"]


def test_nichts_externes():
    html = _vorlage().lower()
    for verboten in ("http://", "https://", "href=", "src=", "<form", "<img", "<link", "<iframe", "@import", "url(",
                     "innerhtml", "eval(", "new function", "document.write"):
        assert verboten not in html, verboten


def test_vorlage_faengt_kaputtes_json():
    skript = _skript()
    assert "try" in skript and "JSON.parse" in skript
    assert "Der Datenblock ist kein gültiges JSON." in skript


def test_vorlage_zeichnet_kopf_tabelle_und_fusszeile():
    skript = _skript()
    for teil in ("textContent", "Bauanleitung öffnen", "rowboat:notiz-oeffnen", "'knowledge/' + ", "'.md'",
                 "Nr", "Was gesagt wird", "Bildart", "Was zu sehen ist", "Figur", "Bild", "Clip", "Folie",
                 "Datei: ", "Motiv: ", "Bewegung: ", "Keine Clip-Stellen.",
                 "Jeder Clip wird erst nach deinem Ja mit Preis bestellt.", "Sekunden", "Zielgruppe"):
        assert teil in skript, teil
    stil = _vorlage().split("<style>", 1)[1].split("</style>", 1)[0]
    assert "prefers-color-scheme: dark" in stil and "max-width: 600px" in stil and "--" in stil


def test_skript_ist_gueltiges_javascript(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    datei = tmp_path / "seite.js"
    datei.write_text(_skript(), encoding="utf-8")
    lauf = subprocess.run([node, "--check", str(datei)], capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr


def test_zahlen_im_skill_folgen_dem_pruefprogramm():
    text = _ohne_vorlage()
    erwartet = [
        f"{kv.SEKUNDEN_MIN} bis {kv.SEKUNDEN_MAX}",
        f"{kv.ABSCHNITTE_MIN} bis {kv.ABSCHNITTE_MAX}",
        str(kv.SCHLAGWORT_MAX),
        str(kv.UNTERZEILE_MAX),
        f"{kv.MOTIV_MIN} bis {kv.MOTIV_MAX}",
        f"{kv.SAGT_MIN} bis {kv.SAGT_MAX}",
        f"{kv.ZEIGT_MIN} bis {kv.ZEIGT_MAX}",
        str(kv.DATEI_MAX),
        f"höchstens {kv.CLIPS_MAX}",
    ] + [f"`{b}`" for b in kv.BILDER] + [f"`{f}`" for f in kv.FOLIEN]
    for teil in erwartet:
        assert teil in text, teil


def test_uebergabe_gibt_es_noch_nicht():
    teil = _abschnitt("## Übergabe")
    assert "gibt es noch nicht" in teil
    assert "video_auftrag_aus_konzept" in teil and "nie" in teil


def test_datei_nur_auf_nennung():
    assert "nur, wenn der Betreiber die Datei im Gespräch nennt" in _abschnitt("## Bildart wählen")


def test_keine_fremden_namen():
    if not WORKER.is_dir():
        pytest.skip("Marketing-Worker fehlen")
    sperrliste = sorted({p.name[: -len("_cli.py")].lower() for p in WORKER.glob("*_cli.py")} - {""})
    if not sperrliste:
        pytest.skip("keine *_cli.py-Dateien")
    text = _text().lower()
    for name in sperrliste:
        assert name not in text

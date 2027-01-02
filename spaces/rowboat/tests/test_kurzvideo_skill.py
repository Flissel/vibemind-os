"""Disk-Skill kurzvideo-konzept (deploy/headless/skills/kurzvideo-konzept/SKILL.md) mit eingebetteter Seitenvorlage.

Die Zahlen im Skill kommen aus den Konstanten des Pruefprogramms ``kurzvideo_lesen``; das Beispiel der Vorlage muss
dessen Pruefung bestehen.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import math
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

WERKZEUGE = ["file-readText", "file-writeText", "file-editText", "file-mkdir", "file-list", "file-grep", "file-glob",
             "executeMcpTool"]
UEBERSCHRIFTEN = ["## Wann", "## Ablauf", "## Harte Regeln", "## Datenblock", "## Steuerung", "## Bildart wählen",
                  "## Vorlage", "## Ändern", "## Übergabe", "## Vor dem Abschluss"]
BLOCK = '<script type="application/json" id="rowboat-konzept">'


def _laden(name: str, datei: Path):
    spec = importlib.util.spec_from_file_location(name, datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl = _laden("auftraege_konzept_lesen_fuer_skill", AUFTRAEGE / "konzept_lesen.py")
kv = _laden("auftraege_kurzvideo_lesen_fuer_skill", AUFTRAEGE / "kurzvideo_lesen.py")
vs = _laden("video_steuerung_fuer_skill", WURZEL / "spaces" / "marketing" / "claw" / "video_steuerung.py")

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
    # Harte Grenze: Der Shim schneidet jedes Werkzeugergebnis bei SHIM_RESULT_LIMIT ab (60000 in
    # deploy/headless/compose.yml, ohne Einstellung 20000, siehe Commit 47a302d9); was dahinter steht, sieht das
    # Modell nie. Die drei Zahlen hier sind nur ein Kontextbudget, weil der Skill bei jeder Nutzung ganz gelesen
    # wird: eine fuer die Steuerung, eine fuer die Uebergabe (Stufe 4, 31.12.2026), eine fuer alles andere (bis dahin
    # 25500 samt dem alten Hinweis zur Uebergabe). Nicht weiter anheben, sondern kuerzen.
    steuerung, uebergabe = len(_abschnitt("## Steuerung")), len(_abschnitt("## Übergabe"))
    assert steuerung <= 6200
    assert uebergabe <= 800
    assert len(_text()) - steuerung - uebergabe <= 25250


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
    assert objekt["version"] == kv.VERSION
    assert objekt["sekunden"] == 30 and len(objekt["abschnitte"]) == 8
    assert objekt["bauanleitung"] == "Bauanleitungen/Schnelles-Reel"
    abschnitte = objekt["abschnitte"]
    assert {a["bild"] for a in abschnitte} == set(kv.BILDER)
    assert abschnitte[0]["bild"] == "avatar"
    assert any(a["bild"] == "bild" and "datei" in a for a in abschnitte)
    assert any(a["bild"] == "bild" and "motiv" in a for a in abschnitte)
    bilder = [b for a in abschnitte for b in [a] + a.get("weitere", [])]
    assert len(bilder) == 14          # wie das abgenommene Muster-Reel: 8 Saetze, 14 Bilder
    clips = [i for i, a in enumerate(abschnitte) for b in [a] + a.get("weitere", [])
             if b["bild"] == "clip" and "bewegung" in b]
    assert clips == [1] and "motiv" in abschnitte[1]
    assert any("weitere" in a and len(a["weitere"]) == 2 and all("bei" in e for e in a["weitere"])
               for a in abschnitte)
    assert any("weitere" in a and not any("bei" in e for e in a["weitere"]) for a in abschnitte)
    assert [a["folie"] for a in abschnitte if a["bild"] == "folie"] == ["zahl"]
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
                 "Datei: ", "Motiv: ", "Bewegung: ", "'ab »'", "'dann: '", "' · '", "Keine Clip-Stellen.",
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


def _zahl(z: float) -> str:
    """Zahl wie im Skill: Komma statt Punkt, Tausender mit Punkt."""
    return f"{z:,}".replace(",", "#").replace(".", ",").replace("#", ".")


def _punkt(feld: str) -> str:
    """Der Listenpunkt ``- `feld`: ...`` unter den Grenzen, ueber Zeilenumbrueche hinweg zu einer Zeile."""
    text = _ohne_vorlage()
    start = text.index(f"\n- `{feld}`:")
    ende = text.find("\n- ", start + 1)
    return " ".join(text[start:ende].split())


def _listenpunkt(anfang: str) -> str:
    """Der Listenpunkt ``- <anfang>...`` bis zum naechsten Punkt oder Absatz, zu einer Zeile."""
    text = _ohne_vorlage()
    start = text.index(f"\n- {anfang}")
    ende = min(i for i in (text.find("\n- ", start + 1), text.find("\n\n", start + 1), len(text)) if i >= 0)
    return " ".join(text[start:ende].split())


def test_zahlen_im_skill_folgen_dem_pruefprogramm():
    text = " ".join(_ohne_vorlage().split())
    endungen = ", ".join(f"`{e}`" for e in kv.BILD_ENDUNGEN[:-1]) + f" oder `{kv.BILD_ENDUNGEN[-1]}`"
    erwartet = [
        f"{kv.SEKUNDEN_MIN} bis {kv.SEKUNDEN_MAX}",
        f"{kv.ABSCHNITTE_MIN} bis {kv.ABSCHNITTE_MAX}",
        str(kv.SCHLAGWORT_MAX),
        f"{kv.MOTIV_MIN} bis {kv.MOTIV_MAX}",
        f"{kv.SAGT_MIN} bis {kv.SAGT_MAX}",
        f"{kv.WORTE_MIN} bis {kv.WORTE_MAX} Wörter",
        f"höchstens {kv.MOTIVE_MAX} Motive",
        f"1 bis {kv.WEITERE_MAX} weiteren Bildern",
        f"{kv.PUNKTE_MIN} bis {kv.PUNKTE_MAX} Texten zu je {kv.PUNKT_MAX}",
        str(kv.DATEI_MAX),
        f"höchstens {kv.CLIPS_MAX}",
        f"`thema`: {kv.THEMA_MIN} bis {kv.THEMA_MAX} Zeichen",
        f"`zielgruppe`: Text mit höchstens {kv.ZIELGRUPPE_MAX} Zeichen",
        f"zusammen höchstens {_zahl(kv.KOPF_MAX)} Zeichen",
        f"`sekunden / {_zahl(kv.ABSCHNITT_S_MAX)}`",
        f"`sekunden / {_zahl(kv.ABSCHNITT_S_MIN)}`",
        f"ein Abschnitt dauert {_zahl(kv.ABSCHNITT_S_MIN)} bis {_zahl(kv.ABSCHNITT_S_MAX)} Sekunden",
        f"Ein Bild endet auf {endungen}, ein eigener Clip auf `{kv.CLIP_ENDUNG}`",
    ] + [f"`{b}`" for b in kv.BILDER] + [f"`{f}`" for f in kv.FOLIEN] + [
        f"`{feld}`" for felder in kv.FOLIEN_FELDER.values() for feld in felder
    ] + [f"`{feld}` {groesst}" for feld, groesst in kv.FELD_MAX.items()]
    for teil in erwartet:
        assert teil in text, teil
    assert f"höchstens {kv.BAUANLEITUNG_MAX} Zeichen" in _punkt("bauanleitung")
    # Grenzen, deren Zahl auch anderswo steht (60), nur an ihrer eigenen Stelle binden.
    assert f"1 bis {kv.BEI_MAX} Zeichen" in _listenpunkt("`bei`")
    assert f"`unterzeile` höchstens {kv.UNTERZEILE_MAX} Zeichen" in _listenpunkt("`schlagwort`")
    # Die Beispiel-Spannen je Laenge folgen aus denselben Grenzen.
    abschnitte, worte = [], []
    for s in (20, 30, 45, 60, 90):
        kleinst = max(kv.ABSCHNITTE_MIN, math.ceil(s / kv.ABSCHNITT_S_MAX))
        groesst = min(kv.ABSCHNITTE_MAX, math.floor(s / kv.ABSCHNITT_S_MIN))
        abschnitte.append(f"{s} s {kleinst} bis {groesst}")
        worte.append(f"{s} s {(s * kv.WORTE_JE_10S_MIN + 5) // 10} bis {(s * kv.WORTE_JE_10S_MAX + 5) // 10}")
    for teil in abschnitte + worte:
        assert teil in text, teil
    assert f"`sekunden × {_zahl(kv.WORTE_JE_10S_MIN / 10)}`" in text
    assert f"`sekunden × {_zahl(kv.WORTE_JE_10S_MAX / 10)}`" in text


def test_regeln_im_skill_folgen_dem_pruefprogramm():
    text = " ".join(_abschnitt("## Datenblock").split())
    # Mindestlaengen ohne Leerraum an den Raendern, Hoechstlaengen roh; U+0000 und einzelne Surrogate verboten.
    assert "Mindestlängen" in text and "Höchstlängen" in text
    assert "U+0000" in text and "Surrogat" in text
    datei = _punkt("datei")
    for teil in ('`\\ : * ? " < > |`', "Steuerzeichen", "nicht mit `.` beginnen",
                 "nicht mit `.` oder Leerzeichen enden"):
        assert teil in datei, teil
    bauanleitung = _punkt("bauanleitung")
    for teil in ("`Bauanleitungen/<Name>`", "nicht mit `.` beginnen", "ohne `..`", "ohne `.md` am Ende",
                 "wie bei `datei`"):
        assert teil in bauanleitung, teil


def test_schlagwort_wird_vor_dem_abschluss_gezaehlt():
    # Probe im Chat: Das Modell schrieb ein Schlagwort mit 35 Zeichen, obwohl die Grenze im Datenblock steht.
    # Darum nennt der Skill ein Mass in Woertern und laesst vor dem Schreiben nachzaehlen.
    regel = " ".join(_abschnitt("## Datenblock").split())
    assert "ein bis drei Wörter" in regel and "Leerzeichen zählen mit" in regel
    schluss = " ".join(_abschnitt("## Vor dem Abschluss").split())
    assert f"Jedes `schlagwort` nachgezählt: höchstens {kv.SCHLAGWORT_MAX} Zeichen" in schluss
    assert "kürzen, bevor die Datei entsteht" in schluss


def test_wortlaut_und_bildfolge_stehen_im_skill():
    text = " ".join(_ohne_vorlage().split())
    assert "die Werkbank ändert kein Wort" in text
    assert "nenne mit `bei` das Wort" in text
    assert "`auftrag`" in _punkt("datei")
    schluss = " ".join(_abschnitt("## Vor dem Abschluss").split())
    assert "Wörter gezählt" in schluss and "`bei`" in schluss


def test_hinweise_satzende_stichpunkte_und_schlussliste():
    text = " ".join(_ohne_vorlage().split())
    assert ("`sagt` endet nie auf einer Abkürzung oder Ordnungszahl mit Punkt („usw.“, „31.“), denn dort erkennt "
            "die Werkbank das Satzende nicht.") in text
    assert "Schreib in eine `stichpunkte`-Folie höchstens 3 Punkte zu je höchstens 30 Zeichen: Steht die Figur groß im Bild, nimmt die Werkbank nicht mehr an, auch wenn die Tabelle mehr erlaubt." in text
    schluss = " ".join(_abschnitt("## Vor dem Abschluss").split())
    for teil in ("Jedes `sagt` beginnt mit Großbuchstabe, Ziffer oder Anführungszeichen und endet auf `.`, `!` oder "
                 "`?`", "jedes `bei` steht wörtlich in seinem `sagt` hinter dem Beginn des Bildes davor",
                 "alle oder keine weiteren Bilder eines Abschnitts tragen `bei`",
                 "jede Folie hat genau die Felder ihrer Art"):
        assert teil in schluss, teil


def test_takt_steht_bei_der_bildart():
    teil = " ".join(_abschnitt("## Bildart wählen").split())
    assert ("Wechselt das Bild im Satz, nenne mit `bei` das Wort, mit dem das neue Bild beginnt. Ohne `bei` "
            "verteilt die Werkbank die Bilder gleichmäßig über die Wörter.") in teil
    assert "Ein Bild darf auf einem einzigen Wort stehen; spar dir das für Aufzählungen." in teil


def test_alte_form_wird_neu_geschrieben():
    assert "`\"version\": 1`" in _abschnitt("## Ändern")


def test_clip_stelle_meint_bestellte_clips():
    text = " ".join(_ohne_vorlage().split())
    assert "Clip-Stelle" in text and "eigene Clips zählen nicht" in text


def test_beispielpfad_wird_nie_uebernommen():
    teil = " ".join(_abschnitt("## Vorlage").split())
    assert "`datei`" in teil and "nie übernommen" in teil


def _stil_regel(selektor: str) -> str:
    stil = _vorlage().split("<style>", 1)[1].split("</style>", 1)[0]
    oben = stil.split("@media (max-width", 1)[0]
    treffer = re.findall(rf"^{re.escape(selektor)} \{{([^}}]*)\}}", oben, re.M)
    assert len(treffer) == 1, selektor
    return treffer[0]


def test_spaltenkoepfe_brechen_nicht_um():
    regel = _stil_regel("th")
    assert "white-space: nowrap" in regel and "overflow-wrap: normal" in regel


# --- Seitenvorlage im Lauf: Skript mit kleinem DOM-Ersatz unter node -----------------------------------------

_DOM_ERSATZ = r"""
'use strict';
const fs = require('fs');
const vm = require('vm');
const [skriptDatei, faelleDatei] = process.argv.slice(2);
const skript = fs.readFileSync(skriptDatei, 'utf8');
const faelle = JSON.parse(fs.readFileSync(faelleDatei, 'utf8'));
class Knoten {
  constructor(tag) { this.tag = tag; this.kinder = []; this.eigen = ''; this.className = ''; this.attribute = {}; }
  get textContent() { return this.eigen + this.kinder.map((k) => k.textContent).join(''); }
  set textContent(w) { this.kinder = []; this.eigen = String(w); }
  get firstChild() { return this.kinder[0] || (this.eigen ? { text: this.eigen } : null); }
  appendChild(k) { this.kinder.push(k); return k; }
  setAttribute(n, w) { this.attribute[n] = String(w); }
  addEventListener() {}
}
function baum(k) {
  return { tag: k.tag, klasse: k.className, text: k.eigen, kinder: k.kinder.map(baum) };
}
const ergebnis = {};
for (const [name, block] of Object.entries(faelle)) {
  const stellen = { kopf: new Knoten('div'), tabelle: new Knoten('div'), fuss: new Knoten('p') };
  const document = {
    getElementById(id) { return id === 'rowboat-konzept' ? { textContent: block } : stellen[id] || null; },
    createElement(tag) { return new Knoten(tag); },
  };
  vm.runInNewContext(skript, { document, parent: { postMessage() {} } });
  ergebnis[name] = { kopf: baum(stellen.kopf), tabelle: baum(stellen.tabelle), fuss: stellen.fuss.textContent };
}
process.stdout.write(JSON.stringify(ergebnis));
"""


def _knoten(baum: dict):
    yield baum
    for kind in baum["kinder"]:
        yield from _knoten(kind)


def _texte(baum: dict) -> list[str]:
    return [k["text"] for k in _knoten(baum) if k["text"]]


def _tags(baum: dict) -> list[str]:
    return [k["tag"] for k in _knoten(baum)]


def _beispiel() -> dict:
    return kl._json_parse(kl._block_finden(_vorlage()))


def _mit(aendern) -> str:
    daten = copy.deepcopy(_beispiel())
    aendern(daten["kurzvideo"])
    return json.dumps(daten, ensure_ascii=False)


def _eigener_clip(nr: int, datei: str = "clips/eigen.mp4") -> dict:
    return {"sagt": f"Ein eigener Clip, Nummer {nr}, ohne Bestellung.", "bild": "clip", "datei": datei}


def _seiten(tmp_path, faelle: dict) -> dict:
    """Das Skript der Vorlage je Fall (Name -> Datenblock als Text) mit node gegen den DOM-Ersatz ausfuehren."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    (tmp_path / "ersatz.js").write_text(_DOM_ERSATZ, encoding="utf-8")
    (tmp_path / "seite.js").write_text(_skript(), encoding="utf-8")
    (tmp_path / "faelle.json").write_text(json.dumps(faelle, ensure_ascii=False), encoding="utf-8")
    dateien = [str(tmp_path / n) for n in ("ersatz.js", "seite.js", "faelle.json")]
    lauf = subprocess.run([node, *dateien], capture_output=True, timeout=60, check=False)
    assert lauf.returncode == 0, lauf.stderr.decode("utf-8", "replace")
    return json.loads(lauf.stdout.decode("utf-8"))


def _zeichnen(tmp_path, daten: dict) -> str:
    """Eine Seite aus dem Datenblock ``daten`` zeichnen; Ergebnis als JSON-Text (Umlaute und » unmaskiert)."""
    seite = _seiten(tmp_path, {"seite": json.dumps(daten, ensure_ascii=False)})["seite"]
    return json.dumps(seite, ensure_ascii=False)


def _zeilen(seite: dict) -> list[list[dict]]:
    """Die Zeilen der Tabelle (ohne Kopfzeile), je Zeile die vier Zellen."""
    rumpf = next(k for k in _knoten(seite["tabelle"]) if k["tag"] == "tbody")
    return [zeile["kinder"] for zeile in rumpf["kinder"]]


BILDART = {"avatar": "Figur", "bild": "Bild", "clip": "Clip", "folie": "Folie"}
FOLIE = {"titel": "Titel", "zahl": "Zahl", "zitat": "Zitat", "stichpunkte": "Stichpunkte"}


def test_vorlage_zeichnet_das_beispiel(tmp_path):
    seite = json.loads(_zeichnen(tmp_path, _beispiel()))
    kopf = _texte(seite["kopf"])
    assert "Thema: Den Schreibtisch mit fünf Minuten am Tag frei halten" in kopf
    assert "Länge: 30 Sekunden" in kopf and "Bauanleitung öffnen" in kopf
    assert _tags(seite["tabelle"]).count("tr") == 9 and "warnung" not in json.dumps(seite)
    assert seite["fuss"] == "1 Clip-Stelle. Jeder Clip wird erst nach deinem Ja mit Preis bestellt."


def test_vorlage_zeichnet_weitere_bilder(tmp_path):
    ausgabe = _zeichnen(tmp_path, _beispiel())
    assert "ab \u00bb" in ausgabe and "dann: " in ausgabe
    abschnitte = _beispiel()["kurzvideo"]["abschnitte"]
    zeilen = _zeilen(json.loads(ausgabe))
    assert len(zeilen) == len(abschnitte)
    for a, zeile in zip(abschnitte, zeilen):
        weitere = a.get("weitere", [])
        assert _texte(zeile[2]) == [BILDART[b["bild"]] for b in [a] + weitere]
        # Je weiterem Bild eine Zeile, in derselben Reihenfolge ("dann: " kann mehrmals vorkommen).
        zeilen_w = [t for t in _texte(zeile[3]) if t.startswith(("ab \u00bb", "dann: "))]
        assert len(zeilen_w) == len(weitere), a["sagt"]
        for e, zeile_e in zip(weitere, zeilen_w):
            anfang = f"ab \u00bb{e['bei']}\u00ab: " if "bei" in e else "dann: "
            assert zeile_e.startswith(anfang), (a["sagt"], anfang)
            for k, vorn in (("datei", "Datei: "), ("motiv", "Motiv: "), ("bewegung", "Bewegung: ")):
                if k in e:
                    assert vorn + e[k] in zeile_e
            if e["bild"] == "avatar":
                assert "Figur" in zeile_e


def test_vorlage_zeichnet_folien_mit_feldern(tmp_path):
    abschnitte = _beispiel()["kurzvideo"]["abschnitte"]
    zeilen = _zeilen(json.loads(_zeichnen(tmp_path, _beispiel())))
    folien = [(a, z) for a, z in zip(abschnitte, zeilen) if a["bild"] == "folie"]
    assert folien
    for a, zeile in folien:
        sichtbar = _texte(zeile[3])
        assert FOLIE[a["folie"]] in sichtbar
        for k, w in a["felder"].items():
            assert (" \u00b7 ".join(w) if k == "punkte" else w) in sichtbar, k


def test_fusszeile_zaehlt_clips_in_weitere(tmp_path):
    daten = _beispiel()
    daten["kurzvideo"]["abschnitte"][0]["weitere"] = [
        {"bild": "clip", "motiv": "Ein Glas Wasser auf einem Tisch", "bewegung": "Wasser schwappt, Kamera ruhig"}]
    assert "2 Clip-Stellen." in _zeichnen(tmp_path, daten)


def test_vorlage_laesst_fehlende_kopfangaben_weg(tmp_path):
    def falsche_typen(v):
        v.update(thema=3, sekunden="60", zielgruppe=5, bauanleitung=7, hook=None, kernaussage=[], abschluss={})

    def falsche_bilder(v):
        v["abschnitte"][0]["weitere"] = "x"
        v["abschnitte"][4]["felder"] = None

    seiten = _seiten(tmp_path, {
        "leer": json.dumps({"art": "konzept", "bezuege": [], "kurzvideo": {}}),
        "falsche_typen": _mit(falsche_typen),
        "abschnitte_text": _mit(lambda v: v.update(abschnitte="x")),
        "falsche_bilder": _mit(falsche_bilder),
    })
    for name, seite in seiten.items():
        alles = json.dumps(seite, ensure_ascii=False)
        assert "undefined" not in alles and "null" not in " ".join(_texte(seite["kopf"])), name
        assert "warnung" not in alles, name
    for name in ("leer", "falsche_typen"):
        kopf = " ".join(_texte(seiten[name]["kopf"]))
        for weg in ("Thema:", "Länge:", "Zielgruppe:", "Bauanleitung öffnen", "Hook", "Kernaussage", "Abschluss"):
            assert weg not in kopf, (name, weg)
    for name in ("leer", "abschnitte_text"):
        tabelle = seiten[name]["tabelle"]
        assert "table" not in _tags(tabelle), name
        assert any("„abschnitte“" in t for t in _texte(tabelle)), name
        assert seiten[name]["fuss"] == "", name
    assert "Thema: Den Schreibtisch mit fünf Minuten am Tag frei halten" in _texte(seiten["abschnitte_text"]["kopf"])


def test_fusszeile_zaehlt_eigene_clips_extra(tmp_path):
    def nur_eigener(v):
        v["abschnitte"][1] = _eigener_clip(1)

    def zwei_eigene(v):
        v["abschnitte"][1] = _eigener_clip(1)
        v["abschnitte"][3] = _eigener_clip(2, "clips/ZWEI.MP4")

    def einer_und_eigener(v):
        v["abschnitte"][3] = _eigener_clip(1)

    def zwei_und_zwei(v):
        v["abschnitte"][2] = dict(v["abschnitte"][1])
        v["abschnitte"][3] = _eigener_clip(1)
        v["abschnitte"][5] = _eigener_clip(2)

    def keiner(v):
        v["abschnitte"][1] = {"sagt": "Kennst du das: Du suchst einen Zettel?", "bild": "avatar"}

    ja = "Jeder Clip wird erst nach deinem Ja mit Preis bestellt."
    erwartet = {
        "nur_eigener": (nur_eigener, "Keine Clip-Stellen zum Bestellen. 1 eigener Clip."),
        "zwei_eigene": (zwei_eigene, "Keine Clip-Stellen zum Bestellen. 2 eigene Clips."),
        "einer_und_eigener": (einer_und_eigener, f"1 Clip-Stelle. {ja} Dazu 1 eigener Clip."),
        "zwei_und_zwei": (zwei_und_zwei, f"2 Clip-Stellen. {ja} Dazu 2 eigene Clips."),
        "keiner": (keiner, "Keine Clip-Stellen."),
    }
    faelle = {name: _mit(aendern) for name, (aendern, _) in erwartet.items()}
    for name, block in faelle.items():
        assert kv.pruefen(json.loads(block)["kurzvideo"]) == [], name
    seiten = _seiten(tmp_path, faelle)
    for name, (_, fuss) in erwartet.items():
        assert seiten[name]["fuss"] == fuss, name


# --- Steuerung: acht Vorgaben fuer Ton und Aufbau ------------------------------------------------------------

STEUERUNG_NAMEN = {
    "vorwissen": ("Vorwissen", {"laie": "Laie", "praktiker": "Praktiker", "fachperson": "Fachperson"}),
    "ziel": ("Ziel", {"neugier": "Neugier", "entscheiden": "Entscheiden", "lernen": "Lernen", "handeln": "Handeln"}),
    "ton": ("Ton", {"locker": "locker", "freundlich_sachlich": "freundlich-sachlich", "nuechtern": "nüchtern"}),
    "anrede": ("Anrede", {"du": "du", "sie": "Sie"}),
    "humor": ("Humor", {"keiner": "keiner", "leicht": "leicht", "deutlich": "deutlich"}),
    "spannung": ("Spannung", {"ruhig": "ruhig", "mittel": "mittel", "aufregend": "aufregend"}),
    "erzaehlform": ("Erzählform", {"erklaerung": "Erklärung", "fallgeschichte": "Fallgeschichte",
                                   "frage_antwort": "Frage und Antwort",
                                   "schritt_fuer_schritt": "Schritt für Schritt"}),
    "belege": ("Belege", {"unterlagen": "aus den Unterlagen"}),
}


def _steuerung_text() -> str:
    return " ".join(_abschnitt("## Steuerung").split())


def _grundsatz() -> dict:
    """Die Steuerung im JSON-Beispiel des Abschnitts."""
    (block,) = re.findall(r"```json\n(.*?)```", _abschnitt("## Steuerung"), re.S)
    return json.loads("{" + block + "}")["steuerung"]


def test_steuerung_hat_je_wert_genau_einen_baustein():
    teil = _abschnitt("## Steuerung")
    gefunden = []
    for zeile in teil.splitlines():
        feld = re.match(r"^\*\*`(\w+)`\*\*", zeile)
        wert = re.match(r"^- `(\w+)`: \S", zeile)
        if feld:
            gefunden.append((feld.group(1), []))
        elif wert and gefunden:          # davor stehen die Buendel
            gefunden[-1][1].append(wert.group(1))
    # genau die Werte des Pruefprogramms, in seiner Reihenfolge; bei "belege" also nur "unterlagen"
    assert [(k, tuple(w)) for k, w in gefunden] == list(kv.STEUERUNG_WERTE)


def test_steuerung_beispiel_ist_der_grundsatz_und_gueltig():
    grundsatz = _grundsatz()
    assert kv.steuerung_fehler(grundsatz) == []
    assert list(grundsatz) == list(vs.SCHLUESSEL) and grundsatz == vs.GRUNDSATZ


BUENDEL_NAMEN = {"bisher": "wie bisher", "fortbildung": "Fortbildung", "entscheider": "Entscheider",
                 "jung_locker": "Jung und locker"}


def test_steuerung_nennt_die_buendel():
    teil = _steuerung_text()
    assert set(BUENDEL_NAMEN) == set(vs.BUENDEL)
    assert f"`bisher` („{BUENDEL_NAMEN['bisher']}“)" in teil
    ohne_belege = [s for s in vs.SCHLUESSEL if s != "belege"]
    for name, werte in vs.BUENDEL.items():
        if werte:
            assert f"`{name}` („{BUENDEL_NAMEN[name]}“): {', '.join(werte[s] for s in ohne_belege)}" in teil, name
    assert "`belege` ist im Kurzvideo immer `unterlagen`, auch wenn bei der Marke `quelle_nennen` steht" in teil


def test_steuerung_wann_sie_geschrieben_wird():
    teil = _steuerung_text()
    for satz in ("`knowledge/companys/<Firma>/Marke.md`", "`video_buendel`", "`video_<schluessel>`",
                 "eigene Wert, sonst der des Bündels, sonst der Grundsatz",
                 "„Marke steht auf Sie und nüchtern, für diese Zielgruppe schlage ich du und leichten Humor vor.“",
                 "nur `video_buendel: bisher`", "der Betreiber Werte nennt oder bestätigt", "alle acht", "lass den Schlüssel weg, auch in einer Hintergrundaufgabe",
                 "deutschen Namen"):
        assert satz in teil, satz


def test_steuerung_ohne_vorgaben_der_marke_kein_vorschlag():
    # Sonst loeste jedes gewoehnliche Reel einen Vorschlag und eine Wartezeit aus.
    teil = _steuerung_text()
    assert "3. **Abweichung.** Hat die Marke Vorgaben und legt die Zielgruppe etwas anderes nahe" in teil
    assert "Hat die Marke keine Vorgaben, frag nichts und schlag nichts vor." in teil
    assert "eine Hintergrundaufgabe nimmt ihn ohne Frage" in teil


def test_steuerung_liest_den_kopfteil_der_marke():
    teil = _steuerung_text()
    assert "Lies mit `file-readText` den Kopfteil ihrer `knowledge/companys/<Firma>/Marke.md`" in teil
    assert "nur er zählt" in teil


def test_steuerung_auf_aelteren_seiten():
    teil = " ".join(_abschnitt("## Ändern").split())
    # Sonst gilt "nie die ganze Datei neu"; das alte Skript zeigt den Block aber nicht.
    assert "nie die ganze Datei neu" in teil
    assert ("passe die betroffenen Texte an. Ausnahme: Fehlt im Skript der Seite `STEUERUNG` (ältere Seite), schreib sie mit "
            "`file-writeText` am selben Ort neu aus der Vorlage; Titel, Zusammenfassung und der übrige Datenblock "
            "bleiben.") in teil


def test_steuerung_loest_widersprueche_auf():
    teil = _steuerung_text()
    for satz in ("vor `Ton` und `Aufbau` der Bauanleitung", "Ein Wunsch des Betreibers geht den Bausteinen vor",
                 "Einen nächsten Schritt am Ende gibt es nur bei `handeln`"):
        assert satz in teil, satz
    # Ein Reel braucht immer einen Einstieg, der haelt: "ruhig" nimmt nur die Lautstaerke, nicht den Hook.
    ruhig = next(z for z in _abschnitt("## Steuerung").splitlines() if z.startswith("- `ruhig`:"))
    assert "Der Hook bleibt" in ruhig


def test_steuerung_ist_der_einzige_freiwillige_schluessel():
    regel = " ".join(_abschnitt("## Datenblock").split())
    assert "Alle Schlüssel von `kurzvideo` müssen da sein, nur `steuerung` ist freiwillig" in regel
    schluss = " ".join(_abschnitt("## Vor dem Abschluss").split())
    assert "`steuerung`" in schluss and "alle acht" in schluss
    # Das Beispiel bleibt ohne: es wird uebernommen und wuerde sonst jede Marke umstellen.
    assert "steuerung" not in _beispiel()["kurzvideo"]
    daten = _beispiel()["kurzvideo"]
    daten["steuerung"] = _grundsatz()
    assert kv.pruefen(daten) == []


def _steuerung_zeilen(seite: dict) -> list[str] | None:
    """Die Eintraege des Blocks "Steuerung" im Kopf oder None, wenn es ihn nicht gibt."""
    kinder = seite["kopf"]["kinder"]
    stelle = next((i for i, k in enumerate(kinder) if k["tag"] == "h2" and k["text"] == "Steuerung"), None)
    return None if stelle is None else [k["text"] for k in kinder[stelle + 1]["kinder"]]


def _seite_mit_steuerung(tmp_path, steuerung) -> dict:
    return _seiten(tmp_path, {"s": _mit(lambda v: v.update(steuerung=steuerung))})["s"]


def test_vorlage_kennt_jeden_erlaubten_wert(tmp_path):
    assert {k: tuple(w) for k, (_, w) in STEUERUNG_NAMEN.items()} == dict(kv.STEUERUNG_WERTE)
    faelle, erwartet = {}, {}
    for feld, werte in kv.STEUERUNG_WERTE:
        for wert in werte:
            steuerung = {**_grundsatz(), feld: wert}
            faelle[f"{feld}.{wert}"] = _mit(lambda v, s=steuerung: v.update(steuerung=s))
            erwartet[f"{feld}.{wert}"] = [f"{name}: {namen[steuerung[k]]}"
                                          for k, (name, namen) in STEUERUNG_NAMEN.items()]
    seiten = _seiten(tmp_path, faelle)
    for fall, zeilen in erwartet.items():
        assert _steuerung_zeilen(seiten[fall]) == zeilen, fall


def test_vorlage_ohne_steuerung_bleibt_wie_sie_war(tmp_path):
    seiten = _seiten(tmp_path, {"ohne": _mit(lambda v: None),
                                "mit": _mit(lambda v: v.update(steuerung=_grundsatz()))})
    ohne, mit = seiten["ohne"], seiten["mit"]
    assert _steuerung_zeilen(ohne) is None and "Steuerung" not in json.dumps(ohne, ensure_ascii=False)
    # Der Block steht am Ende des Kopfs; alles andere ist gleich.
    assert [k["text"] for k in mit["kopf"]["kinder"][-2:]] == ["Steuerung", ""]
    del mit["kopf"]["kinder"][-2:]
    assert mit == ohne


@pytest.mark.parametrize("steuerung", [None, "x", 3, [], {}, ["ton"], {"ton": None}, {"ton": 3}, {"fremd": "x"}],
                         ids=repr)
def test_vorlage_laesst_unbrauchbare_steuerung_weg(tmp_path, steuerung):
    seite = _seite_mit_steuerung(tmp_path, steuerung)
    assert _steuerung_zeilen(seite) is None and "warnung" not in json.dumps(seite)


def test_vorlage_zeigt_unbekannten_wert_als_text(tmp_path):
    seite = _seite_mit_steuerung(tmp_path, {**_grundsatz(), "ton": "<b>lustig</b>", "ziel": "constructor"})
    zeilen = _steuerung_zeilen(seite)
    assert "Ton: <b>lustig</b>" in zeilen and "Ziel: constructor" in zeilen and len(zeilen) == 8


def _dienst():
    return (AUFTRAEGE / "server.py").read_text(encoding="utf-8")


def test_uebergabe_ruft_das_kurzvideo_werkzeug():
    teil = _abschnitt("## Übergabe")
    dienst = _dienst()
    aufruf = re.search(r'executeMcpTool\(\{serverName: "([^"]+)", toolName: "([^"]+)", arguments: \{(\w+):', teil)
    assert aufruf.groups() == ("rowboat-auftraege", "kurzvideo_auftrag_aus_konzept", "pfad")
    assert f'WERKZEUG_KURZVIDEO = "{aufruf[2]}"' in dienst and f'FastMCP("{aufruf[1]}"' in dienst
    assert "video_auftrag_aus_konzept` ist für lange Videos, nie für ein Kurzvideo-Konzept" in teil


def test_uebergabe_nur_auf_bitte_und_marke_nur_auf_nennung():
    teil = " ".join(_abschnitt("## Übergabe").split())
    assert "Nur wenn der Betreiber ausdrücklich darum bittet" in teil and "nie von selbst" in teil
    assert "nur dazu, wenn der Betreiber sie im Gespräch nennt" in teil
    assert "Nie selbst noch einmal rufen" in teil and "Marketing → Lange Videos" in teil
    assert "Bei „nicht eingeschaltet“ sag: Es ist nichts bestellt." in teil      # Schalter in Sales aus (409)


def test_uebergabe_nennt_den_satz_des_dienstes():
    satz = re.search(r'^SATZ_ANGELEGT = "(.+)"$', _dienst(), re.M).group(1)
    assert f"„{satz}“" in " ".join(_abschnitt("## Übergabe").split())


def test_datei_nur_auf_nennung():
    assert "nur, wenn der Betreiber die Datei im Gespräch nennt" in _abschnitt("## Bildart wählen")


def test_clip_obergrenze_auch_bei_bauanleitung():
    teil = " ".join(_abschnitt("## Bildart wählen").split())
    assert f"wie die Bauanleitung erlaubt, nie mehr als {kv.CLIPS_MAX}" in teil


def test_keine_fremden_namen():
    if not WORKER.is_dir():
        pytest.skip("Marketing-Worker fehlen")
    sperrliste = sorted({p.name[: -len("_cli.py")].lower() for p in WORKER.glob("*_cli.py")} - {""})
    if not sperrliste:
        pytest.skip("keine *_cli.py-Dateien")
    text = _text().lower()
    for name in sperrliste:
        assert name not in text


# --- Task 3: Muster-Bauanleitung, Verteilung durch bauen.ps1, Ausroll-Anleitung ---

BAUANLEITUNGEN = SKILL.parent / "Bauanleitungen"
ERKLAER_REEL = BAUANLEITUNGEN / "Erklaer-Reel.md"
SCHNELLES_REEL = BAUANLEITUNGEN / "Schnelles-Reel.md"
BAUEN = HEADLESS / "bauen.ps1"
AUSROLLEN = WURZEL / "docs" / "operations" / "2026-12-22-kurzvideo-stufe-1-ausrollen.md"
_TEILE = ["## Wofür", "## Aufbau", "## Bildfolge", "## Bewegtbild", "## Ton", "## Nicht"]
# Muster-Bauanleitung -> Ueberschriften in Reihenfolge und die Stelle, an der ein Clip lohnt.
MUSTER = {
    ERKLAER_REEL: (["# Erklär-Reel"] + _TEILE, "an der Frage"),
    SCHNELLES_REEL: (["# Schnelles Reel"] + _TEILE, "an der Zuspitzung"),
}
_JE_MUSTER = pytest.mark.parametrize("datei", list(MUSTER), ids=[d.stem for d in MUSTER])
_TAKT = re.compile(r"alle (\d+) bis (\d+) Sekunden ein (Bild)?[wW]echsel")


def _muster_abschnitt(datei: Path, ueberschrift: str) -> str:
    text = datei.read_text(encoding="utf-8")
    start = text.index(f"\n{ueberschrift}\n")
    ende = text.find("\n## ", start + 1)
    return text[start:] if ende < 0 else text[start:ende]


def _vom_beispiel_genannt(datei: Path) -> bool:
    return _beispiel()["kurzvideo"]["bauanleitung"] == f"Bauanleitungen/{datei.stem}"


def test_beispiel_nennt_eine_muster_bauanleitung():
    genannt = [d for d in MUSTER if _vom_beispiel_genannt(d)]
    assert genannt == [SCHNELLES_REEL]
    assert SCHNELLES_REEL.is_file()


def _bauen_code() -> list[str]:
    """bauen.ps1 ohne Kommentarblock und Kommentarzeilen, Zeile fuer Zeile."""
    code = re.sub(r"<#.*?#>", "", BAUEN.read_text(encoding="utf-8"), flags=re.S)
    return [z for z in code.splitlines() if not z.lstrip().startswith("#")]


@_JE_MUSTER
def test_muster_bauanleitung_ueberschriften(datei):
    ueberschriften = MUSTER[datei][0]
    text = datei.read_text(encoding="utf-8")
    positionen = []
    for u in ueberschriften:
        treffer = [m.start() for m in re.finditer(rf"^{re.escape(u)}$", text, re.M)]
        assert len(treffer) == 1, u
        positionen.append(treffer[0])
    assert positionen == sorted(positionen)
    assert len(re.findall(r"^#{1,2} ", text, re.M)) == len(ueberschriften)


@_JE_MUSTER
def test_muster_bauanleitung_passt_zu_den_grenzen(datei):
    zahlen = [int(z) for z in re.findall(r"(?i)höchstens (\d+)", _muster_abschnitt(datei, "## Bewegtbild"))]
    assert zahlen, "## Bewegtbild nennt keine Höchstzahl"
    assert all(z <= kv.CLIPS_MAX for z in zahlen), zahlen
    # Laenge in Sekunden: eine Bauanleitung darf enger sein als das Pruefprogramm, nie weiter.
    laenge = re.search(r"(\d+) bis (\d+) Sekunden", _muster_abschnitt(datei, "## Wofür"))
    assert laenge, "## Wofür nennt keine Länge"
    assert kv.SEKUNDEN_MIN <= int(laenge.group(1)) <= int(laenge.group(2)) <= kv.SEKUNDEN_MAX
    anzahl = re.search(r"(\d+) bis (\d+) Abschnitte", _muster_abschnitt(datei, "## Aufbau"))
    if anzahl:
        assert kv.ABSCHNITTE_MIN <= int(anzahl.group(1)) <= int(anzahl.group(2)) <= kv.ABSCHNITTE_MAX
    takt = _TAKT.search(" ".join(_muster_abschnitt(datei, "## Bildfolge").split()))
    assert takt, "## Bildfolge nennt keinen Takt"
    kurz, lang, je_bild = int(takt.group(1)), int(takt.group(2)), takt.group(3) is not None
    assert kurz <= lang
    if je_bild:
        # Takt je Bild: Ein Abschnitt traegt 1 bis 1 + WEITERE_MAX Bilder, seine Dauer muss dazu passen.
        assert kurz <= kv.ABSCHNITT_S_MAX and lang * (1 + kv.WEITERE_MAX) >= kv.ABSCHNITT_S_MIN
    else:
        # Takt je Abschnitt: liegt in den Grenzen des Pruefprogramms.
        assert kv.ABSCHNITT_S_MIN <= kurz <= lang <= kv.ABSCHNITT_S_MAX
    if _vom_beispiel_genannt(datei):
        # Das Beispiel der Vorlage (30 s, 8 Abschnitte, 14 Bilder) folgt dem Takt der Bauanleitung, die es nennt.
        assert je_bild, "die vom Beispiel genannte Bauanleitung misst den Wechsel je Bild"
        beispiel = _beispiel()["kurzvideo"]
        bilder = sum(1 + len(a.get("weitere", [])) for a in beispiel["abschnitte"])
        assert kurz <= beispiel["sekunden"] / bilder <= lang


@_JE_MUSTER
def test_muster_bauanleitung_einstieg_ist_figur_clip_stelle(datei):
    stelle = MUSTER[datei][1]
    bildfolge = " ".join(_muster_abschnitt(datei, "## Bildfolge").split())
    bewegtbild = " ".join(_muster_abschnitt(datei, "## Bewegtbild").split())
    assert "Einstieg immer als Figur" in bildfolge
    assert stelle in bewegtbild and "Einstieg" not in bewegtbild.replace("nie am Einstieg", "")
    if _vom_beispiel_genannt(datei):
        beispiel = _beispiel()["kurzvideo"]["abschnitte"]
        assert beispiel[0]["bild"] == "avatar" and beispiel[1]["bild"] == "clip"


@_JE_MUSTER
def test_muster_bauanleitung_ohne_fremde_namen(datei):
    if not WORKER.is_dir():
        pytest.skip("Marketing-Worker fehlen")
    sperrliste = sorted({p.name[: -len("_cli.py")].lower() for p in WORKER.glob("*_cli.py")} - {""})
    text = datei.read_text(encoding="utf-8").lower()
    for name in sperrliste:
        assert name not in text


def test_erklaer_reel_verbietet_keine_blenden():
    assert "Übergangseffekte" not in ERKLAER_REEL.read_text(encoding="utf-8")
    assert "45 bis 75 Sekunden" in _muster_abschnitt(ERKLAER_REEL, "## Wofür")


def test_schnelles_reel_nennt_die_bildfolge():
    bildfolge = " ".join(_muster_abschnitt(SCHNELLES_REEL, "## Bildfolge").split())
    for teil in ("alle 2 bis 3 Sekunden ein Bildwechsel", "Im Schnitt knapp zwei Bilder je Satz",
                 "bekommt der Abschnitt ein `weitere` mit `bei`", "ein Bild je Wort", "`motiv`",
                 "ohne Text im Bild", "höchstens eine Folie"):
        assert teil in bildfolge, teil
    assert "ein bis zwei Bilder" not in bildfolge and "zwei Folien" not in bildfolge
    # Ein Bild je Wort endet an der Grenze des Pruefprogramms: ein Abschnitt plus seine weiteren Bilder.
    je_abschnitt = re.search(r"höchstens (\d+) Bilder je Abschnitt", bildfolge)
    assert je_abschnitt and int(je_abschnitt.group(1)) == 1 + kv.WEITERE_MAX
    aufbau = " ".join(_muster_abschnitt(SCHNELLES_REEL, "## Aufbau").split())
    # Clip an Stelle 2 liegt in der Zuspitzung, weil der Einstieg genau ein Satz ist.
    assert "Einstieg mit der Überraschung (ein Satz)" in aufbau
    assert ("6 bis 10 Abschnitte, im Schnitt mindestens 2,5 Sekunden je Abschnitt, jeder ein kurzer ganzer Satz."
            in aufbau)
    nicht = " ".join(_muster_abschnitt(SCHNELLES_REEL, "## Nicht").split())
    assert "Keine Folie am Einstieg" in nicht


_ZAHLWORT = {"eine": 1, "einer": 1, "zwei": 2, "drei": 3, "vier": 4}   # "höchstens eine Folie" -> 1


def test_beispiel_folgt_der_bauanleitung_die_es_nennt():
    """Das Beispiel der Vorlage haelt alles Zaehlbare der Bauanleitung ein, die es nennt."""
    datei = next(d for d in MUSTER if _vom_beispiel_genannt(d))
    abschnitte = _beispiel()["kurzvideo"]["abschnitte"]
    bildfolge = " ".join(_muster_abschnitt(datei, "## Bildfolge").split())
    bewegtbild = " ".join(_muster_abschnitt(datei, "## Bewegtbild").split())
    nicht = " ".join(_muster_abschnitt(datei, "## Nicht").split())
    folien = re.search(r"höchstens (\w+) Folien?\b", bildfolge)
    assert folien and folien.group(1) in _ZAHLWORT, "## Bildfolge nennt keine Höchstzahl der Folien"
    assert sum(a["bild"] == "folie" for a in abschnitte) <= _ZAHLWORT[folien.group(1)]
    # "Im Schnitt knapp zwei Bilder je Satz": je Satz (Abschnitt) im Mittel 1,5 bis 2 Bilder.
    assert "Im Schnitt knapp zwei Bilder je Satz" in bildfolge
    je_satz = sum(1 + len(a.get("weitere", [])) for a in abschnitte) / len(abschnitte)
    assert 1.5 <= je_satz <= 2.0, je_satz
    clip_max = re.search(r"Höchstens (\d+) Clip-Stellen?", bewegtbild)
    assert clip_max and "nie am Einstieg" in bewegtbild
    clips = [i for i, a in enumerate(abschnitte) for b in [a] + a.get("weitere", [])
             if b["bild"] == "clip" and "bewegung" in b]
    assert len(clips) <= int(clip_max.group(1)) and 0 not in clips
    assert "Einstieg immer als Figur" in bildfolge and abschnitte[0]["bild"] == "avatar"
    assert "Keine Folie am Einstieg" in nicht
    assert all(b["bild"] != "folie" for b in [abschnitte[0]] + abschnitte[0].get("weitere", []))


def _programm_verwirft_anzahl(sekunden: int, anzahl: int) -> bool:
    """Fragt das Pruefprogramm selbst, ob es diese Zahl Abschnitte fuer diese Laenge ablehnt.

    Nur die Regel zur Anzahl der Abschnitte zaehlt; andere Saetze (etwa Woerter in "sagt") gehoeren nicht dazu.
    """
    daten = copy.deepcopy(_beispiel()["kurzvideo"])
    einstieg = {k: v for k, v in daten["abschnitte"][0].items() if k != "weitere"}
    daten["sekunden"], daten["abschnitte"] = sekunden, [copy.deepcopy(einstieg) for _ in range(anzahl)]
    return any(f.startswith(f'Für {sekunden} Sekunden braucht "abschnitte"') for f in kv.pruefen(daten))


def test_schnelles_reel_nie_weiter_als_das_pruefprogramm():
    wofuer = " ".join(_muster_abschnitt(SCHNELLES_REEL, "## Wofür").split())
    aufbau = " ".join(_muster_abschnitt(SCHNELLES_REEL, "## Aufbau").split())
    laenge = re.search(r"(\d+) bis (\d+) Sekunden", wofuer)
    anzahl = re.search(r"(\d+) bis (\d+) Abschnitte", aufbau)
    mindestens = re.search(r"mindestens (\d+(?:,\d+)?) Sekunden je Abschnitt", aufbau)
    assert laenge and anzahl and mindestens
    # Die Mindestdauer je Abschnitt ist die des Pruefprogramms, nicht eine eigene Zahl.
    s_min = float(mindestens.group(1).replace(",", "."))
    assert s_min == kv.ABSCHNITT_S_MIN
    verworfen = []
    for s in range(int(laenge.group(1)), int(laenge.group(2)) + 1):
        for n in range(int(anzahl.group(1)), int(anzahl.group(2)) + 1):
            if s / n < s_min:          # schliesst die Bauanleitung selbst aus
                continue
            if _programm_verwirft_anzahl(s, n):
                verworfen.append((s, n))
    assert verworfen == [], f"Die Bauanleitung erlaubt, was das Prüfprogramm verwirft: {verworfen}"
    # Gegenprobe: ohne die Mindestdauer wuerde das Programm Faelle verwerfen, die Pruefung oben greift also.
    assert _programm_verwirft_anzahl(int(laenge.group(1)), int(anzahl.group(2)))


def test_bauen_kopiert_den_skill():
    code = _bauen_code()
    text = "\n".join(code)
    assert "skills/kurzvideo-konzept" in text
    ordner = re.search(r"^\$(\w+) = Join-Path \$PSScriptRoot 'skills/kurzvideo-konzept'$", text, re.M)
    ziel = re.search(r"^\$(\w+) = '~/rowboat-data/skills/kurzvideo-konzept'$", text, re.M)
    assert ordner and ziel
    ordner, ziel = ordner.group(1), ziel.group(1)
    # Vor dem Bauen geprueft, auf der VM angelegt, genau ein Kopierschritt nur fuer SKILL.md.
    assert any(f"Join-Path ${ordner} 'SKILL.md'" in z and "throw" in z for z in code)
    assert any("'ssh'" in z and "mkdir -p" in z and f"${ziel}" in z for z in code)
    kopieren = [z for z in code if z.lstrip().startswith(f"Invoke-Schritt ${ordner} ")]
    assert len(kopieren) == 1
    assert "'scp'" in kopieren[0] and "'SKILL.md'" in kopieren[0] and f"${ziel}/" in kopieren[0]
    assert "'-r'" not in kopieren[0]
    # Die Muster-Bauanleitungen legt der Betreiber selbst in knowledge ab; bauen.ps1 kopiert sie nie.
    assert "Bauanleitungen" not in text


def _ausroll_abschnitt(ueberschrift: str) -> str:
    text = AUSROLLEN.read_text(encoding="utf-8")
    start = text.index(f"\n{ueberschrift}\n")
    ende = text.find("\n## ", start + 1)
    return text[start:] if ende < 0 else text[start:ende]


def _befehle(teil: str) -> list[str]:
    return re.findall(r"```\n(.*?)```", teil, re.S)


def test_ausroll_schritt_1_legt_ordner_und_datei_in_einem_aufruf_an():
    (befehl,) = _befehle(_ausroll_abschnitt("## Schritt 1: Skill kopieren"))
    zeilen = [z for z in befehl.splitlines() if z.strip()]
    assert len(zeilen) == 1 and zeilen[0].startswith("ssh <host> ")
    assert "mkdir -p" in zeilen[0] and "&&" in zeilen[0] and "skills/kurzvideo-konzept/SKILL.md" in zeilen[0]
    assert "scp" not in befehl


def test_ausroll_schritt_3_zaehlt_nur_zeilen_nach_dem_kopieren():
    teil = " ".join(_ausroll_abschnitt("## Schritt 3: Neu geladen?").split())
    assert "nach dem Kopieren" in teil and "zählt nicht" in teil


def test_ausroll_uhrzeit_aus_schritt_1_und_zeitstempel_in_schritt_3():
    schritt_1 = " ".join(_ausroll_abschnitt("## Schritt 1: Skill kopieren").split())
    assert "Uhrzeit" in schritt_1 and "notieren" in schritt_1
    text = AUSROLLEN.read_text(encoding="utf-8")
    assert "docker compose logs -t " in text
    beispiele = _befehle(_ausroll_abschnitt("## Schritt 3: Neu geladen?"))
    assert any(re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\S*Z \[disk-skills\] reloaded", b) for b in beispiele)


def test_ausroll_bedingungen_vor_dem_befehl():
    for ueberschrift, bedingung in (("## Schritt 2: Muster-Bauanleitung ablegen", "Nur, wenn Schritt 0"),
                                    ("## Rücknahme", "Vor dem Löschen fragen")):
        teil = _ausroll_abschnitt(ueberschrift)
        assert bedingung in teil and teil.index(bedingung) < teil.index("```"), ueberschrift


def test_ausroll_probe_ohne_pycache_und_umlautfest():
    text = " ".join(AUSROLLEN.read_text(encoding="utf-8").split())
    assert "Git Bash" in text
    (befehl,) = _befehle(_ausroll_abschnitt("## Schritt 4: Probe im Chat"))
    assert "<python> -B " in befehl and "sys.stdin.buffer" in befehl


def test_ausroll_anleitung_ohne_adressen():
    text = AUSROLLEN.read_text(encoding="utf-8")
    assert "<host>" in text
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)
    assert "@" not in text

"""Weg A im Browser: eine Probe-Folie, deren Kopf so umgeschrieben ist, wie HyperFrames es beim Rendern tut
(``regie_skill_hilfe.wie_hyperframes``), laedt den Stil des Skills ueber das Lade-Skript, und das Pruefskript setzt
"lief".

Kein Render, kein Video, kein Netz, kein Download: nur ``node`` mit ``puppeteer-core`` aus den ``node_modules`` der
Werkbank (nur gelesen) und dem Headless-Browser, den HyperFrames schon in seinem Cache hat. Fehlt eins davon, wird der
Test uebersprungen. Alle Dateien entstehen unter ``tmp_path``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills.bildpruefung import MARKER, SKILL_STIL_ATTRIBUT, SKILL_STIL_ID
from spaces.video.regie.skills.huelle import marke_mit_skill
from spaces.video.regie.skills.probe import probe_html
from spaces.video.regie.skills.skill import MUSTER_SKILL, skill_laden
from spaces.video.tests.regie_skill_hilfe import skill_stil, wie_hyperframes

_WERKBANK = Path(video_slides.__file__).resolve().parent.parent / "video_werkbank"
_PUPPETEER = _WERKBANK / "node_modules" / "puppeteer-core"
_HF_BROWSER = Path.home() / ".cache" / "hyperframes" / "chrome" / "chrome-headless-shell"
_ZEITLIMIT_S = 180
_LIEF_LINKS = f"{MARKER['lief'][0] - 12}px"

# Laedt jede Seite (Datei) im Headless-Browser, wartet auf die Schriften und das Pruefskript und schreibt je Seite,
# was zu sehen ist, als JSON in die Ergebnisdatei. Argumente: puppeteer-core, Browser, Ergebnisdatei, Seiten.
_LAEUFER = r"""
const [puppeteerPfad, browserPfad, ergebnisPfad, ...seiten] = process.argv.slice(2);
const fs = require("fs");
const url = require("url");
const puppeteer = require(puppeteerPfad);
(async () => {
  const browser = await puppeteer.launch({executablePath: browserPfad, headless: "shell",
                                          args: ["--allow-file-access-from-files"]});
  const ergebnis = [];
  try {
    for (const seite of seiten) {
      const tab = await browser.newPage();
      const fehler = [];
      tab.on("pageerror", (e) => fehler.push(String(e && e.message || e)));
      await tab.setViewport({width: 1920, height: 1080});
      await tab.goto(url.pathToFileURL(seite).href, {waitUntil: "load"});
      const stand = await tab.evaluate(async (id) => {
        await document.fonts.ready;
        await new Promise((r) => setTimeout(r, 200));
        const block = document.getElementById(id);
        return {
          marker: Array.from(document.querySelectorAll(".probe-marker")).map((m) => m.style.left),
          block_text: block === null ? null : block.textContent,
          block_art: block === null ? null : block.tagName.toLowerCase(),
          block_zuletzt: document.head.lastElementChild === block,
          stile_im_kopf: document.head.querySelectorAll("style").length,
        };
      }, process.env.SKILL_STIL_ID);
      stand.fehler = fehler;
      ergebnis.push(stand);
      await tab.close();
    }
  } finally {
    await browser.close();
  }
  fs.writeFileSync(ergebnisPfad, JSON.stringify(ergebnis));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def _browser() -> Path | None:
    namen = ("chrome-headless-shell.exe", "chrome-headless-shell")
    treffer = sorted(p for p in _HF_BROWSER.glob("*/chrome-headless-shell-*/*") if p.name in namen and p.is_file())
    return treffer[-1] if treffer else None


def _voraussetzungen() -> tuple[str, Path] | None:
    node = shutil.which("node")
    browser = _browser()
    if node is None or browser is None or not (_PUPPETEER / "package.json").is_file():
        return None
    return node, browser


def _seiten_laden(tmp_path: Path, seiten: list[str]) -> list[dict]:
    voraus = _voraussetzungen()
    assert voraus is not None
    node, browser = voraus
    dateien = []
    for i, html in enumerate(seiten):
        ordner = tmp_path / f"seite-{i}"
        (ordner / "schriften").mkdir(parents=True)
        for name in video_slides.schrift_dateien(marke_mit_skill({}, skill_laden(MUSTER_SKILL))):
            shutil.copyfile(video_slides.SCHRIFTEN / name, ordner / "schriften" / name)
        datei = ordner / "index.html"
        datei.write_text(html, encoding="utf-8", newline="\n")
        dateien.append(str(datei))
    laeufer = tmp_path / "laeufer.cjs"
    laeufer.write_text(_LAEUFER, encoding="utf-8")
    ergebnis = tmp_path / "ergebnis.json"
    umgebung = {**os.environ, "SKILL_STIL_ID": SKILL_STIL_ID}
    with tempfile.TemporaryFile() as protokoll:       # nie eine Pipe: der Browser erbt sonst ihr Ende
        lauf = subprocess.run([node, str(laeufer), str(_PUPPETEER), str(browser), str(ergebnis), *dateien],
                              stdin=subprocess.DEVNULL, stdout=protokoll, stderr=subprocess.STDOUT,
                              timeout=_ZEITLIMIT_S, check=False, cwd=tmp_path, env=umgebung)
        protokoll.seek(0)
        ausgabe = protokoll.read().decode("utf-8", "replace")[-2000:]
    assert lauf.returncode == 0, ausgabe
    return json.loads(ergebnis.read_text(encoding="utf-8"))


@pytest.mark.skipif(_voraussetzungen() is None,
                    reason="node, puppeteer-core der Werkbank oder der Browser von HyperFrames fehlt")
def test_umgeschriebene_probe_folie_laedt_den_stil_und_das_pruefskript_laeuft(tmp_path: Path) -> None:
    s = skill_laden(MUSTER_SKILL)
    mit = wie_hyperframes(probe_html("agenda", s, None, 1))
    ohne_attribut = mit.replace(f' {SKILL_STIL_ATTRIBUT}="', ' data-kein-stil="', 1)
    assert ohne_attribut != mit
    nein = wie_hyperframes(probe_html("agenda", None, marke_mit_skill({}, s), 1))
    mit_stand, ohne_stand, nein_stand = _seiten_laden(tmp_path, [mit, ohne_attribut, nein])

    # mit dem Skill: das Lade-Skript legt den Block am Ende des Kopfs an, das Pruefskript findet ihn und laeuft
    assert mit_stand["fehler"] == [], mit_stand
    assert mit_stand["block_art"] == "style" and mit_stand["block_text"] == skill_stil(mit)
    assert mit_stand["block_zuletzt"] is True
    assert _LIEF_LINKS in mit_stand["marker"], mit_stand
    # Gegenprobe: ohne das Datenattribut wirft das Lade-Skript, der Block fehlt, das Pruefskript laeuft nicht
    assert ohne_stand["block_text"] is None and ohne_stand["marker"] == [], ohne_stand
    assert any("Stil des Skills" in f for f in ohne_stand["fehler"]), ohne_stand
    # ohne Skill ("nein"): kein Block, das Pruefskript laeuft
    assert nein_stand["block_text"] is None and nein_stand["fehler"] == [], nein_stand
    assert _LIEF_LINKS in nein_stand["marker"], nein_stand

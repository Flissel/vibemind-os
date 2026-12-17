"""Weg A im Browser: eine Probe-Folie, deren Kopf so umgeschrieben ist, wie HyperFrames es beim Rendern tut
(``regie_skill_hilfe.wie_hyperframes``), laedt den Stil des Skills ueber das Lade-Skript, und das Pruefskript setzt
"lief".

Kein Render, kein Video, kein Netz, kein Download: nur ``node`` mit ``puppeteer-core`` aus den ``node_modules`` der
Werkbank (nur gelesen) und dem Headless-Browser, den HyperFrames schon in seinem Cache hat. Fehlt eins davon, wird der
Test uebersprungen. Alle Dateien entstehen unter ``tmp_path``. Beim Zeitlimit wird der ganze Prozessbaum beendet.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills.bildpruefung import MARKER, SKILL_STIL_ATTRIBUT, SKILL_STIL_ID
from spaces.video.regie.skills.huelle import marke_mit_skill, stil_lader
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
          bloecke: document.querySelectorAll("#" + id).length,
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
    code, ausgabe = _laufen([node, str(laeufer), str(_PUPPETEER), str(browser), str(ergebnis), *dateien],
                            tmp_path, umgebung, _ZEITLIMIT_S)
    assert code == 0, ausgabe
    return json.loads(ergebnis.read_text(encoding="utf-8"))


def _baum_beenden(lauf: subprocess.Popen) -> None:
    """Beendet den Prozess samt allen Kindern (der Browser startet eigene Prozesse); unter Windows mit
    ``taskkill /T /F /PID``, sonst die eigene Prozessgruppe."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(lauf.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=60)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(lauf.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        lauf.wait(timeout=60)


def _laufen(befehl: list[str], ordner: Path, umgebung: dict[str, str], zeitlimit_s: float) -> tuple[int | None, str]:
    """Startet ``befehl`` ohne Shell und ohne Pipe (Ausgabe in eine Temp-Datei: der Browser erbte sonst ihr Ende).
    Beim Zeitlimit wird der ganze Prozessbaum beendet (``_baum_beenden``); dann ist der Code ``None``."""
    with tempfile.TemporaryFile() as protokoll:
        lauf = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=protokoll, stderr=subprocess.STDOUT,
                                cwd=ordner, env=umgebung, start_new_session=os.name != "nt")
        try:
            code: int | None = lauf.wait(timeout=zeitlimit_s)
        except subprocess.TimeoutExpired:
            _baum_beenden(lauf)
            code = None
        protokoll.seek(0)
        return code, protokoll.read().decode("utf-8", "replace")[-2000:]


def _lebt(pid: int) -> bool:
    if os.name == "nt":
        with tempfile.TemporaryFile() as aus:
            subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], stdin=subprocess.DEVNULL,
                           stdout=aus, stderr=subprocess.DEVNULL, check=False, timeout=60)
            aus.seek(0)
            return f'"{pid}"' in aus.read().decode("utf-8", "replace")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# Startet ein Kind, das lange schlaeft, schreibt dessen PID in eine Datei und wartet selbst
_SCHLAEFER = r"""
const {spawn} = require("child_process");
const fs = require("fs");
const kind = spawn(process.execPath, ["-e", "setTimeout(() => {}, 120000)"], {stdio: "ignore"});
fs.writeFileSync(process.argv[2], String(kind.pid));
setTimeout(() => {}, 120000);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_zeitlimit_beendet_den_ganzen_prozessbaum(tmp_path: Path) -> None:
    """M2: beim Zeitlimit bleibt kein Kindprozess stehen (unter Windows beendete ``subprocess.run`` nur node)."""
    skript = tmp_path / "schlaefer.cjs"
    skript.write_text(_SCHLAEFER, encoding="utf-8")
    pid_datei = tmp_path / "kind.pid"
    node = shutil.which("node")
    assert node is not None
    code, _ = _laufen([node, str(skript), str(pid_datei)], tmp_path, dict(os.environ), 5)
    assert code is None
    kind = int(pid_datei.read_text(encoding="utf-8"))
    assert not _lebt(kind)


def _zweiter_block_danach(html: str) -> str:
    """Ein fremdes Skript nach dem Lade-Skript legt einen zweiten Block mit derselben id an (wie ein zweiter Lauf
    ohne die Sperre im Lade-Skript)."""
    fremd = ('<script>(function () { var s = document.createElement("style"); s.id = "' + SKILL_STIL_ID +
             '"; s.textContent = ""; document.head.appendChild(s); })();</script>\n')
    return html.replace(stil_lader() + "\n", stil_lader() + "\n" + fremd, 1)


@pytest.mark.skipif(_voraussetzungen() is None,
                    reason="node, puppeteer-core der Werkbank oder der Browser von HyperFrames fehlt")
def test_umgeschriebene_probe_folie_laedt_den_stil_und_das_pruefskript_laeuft(tmp_path: Path) -> None:
    s = skill_laden(MUSTER_SKILL)
    mit = wie_hyperframes(probe_html("agenda", s, None, 1))
    wert = re.search(rf' {SKILL_STIL_ATTRIBUT}="([^"]*)"', mit)
    assert wert is not None

    def mit_wert(neu: str) -> str:
        return mit.replace(wert.group(0), f' {SKILL_STIL_ATTRIBUT}="{neu}"', 1)

    ohne_attribut = mit.replace(f' {SKILL_STIL_ATTRIBUT}="', ' data-kein-stil="', 1)
    gegenproben = {"ohne-attribut": ohne_attribut, "leer": mit_wert(""), "kein-base64": mit_wert("ab!c"),
                   "laenge": mit_wert("abc"), "kein-utf8": mit_wert("/w==")}
    zweimal_lader = mit.replace(stil_lader() + "\n", stil_lader() + "\n" + stil_lader() + "\n", 1)
    zwei_bloecke = _zweiter_block_danach(mit)
    nein = wie_hyperframes(probe_html("agenda", None, marke_mit_skill({}, s), 1))
    assert len({mit, zweimal_lader, zwei_bloecke, nein, *gegenproben.values()}) == 4 + len(gegenproben)
    stand = _seiten_laden(tmp_path, [mit, zweimal_lader, zwei_bloecke, nein, *gegenproben.values()])
    mit_stand, zweimal_stand, zwei_stand, nein_stand = stand[:4]

    # mit dem Skill: das Lade-Skript legt den Block am Ende des Kopfs an, das Pruefskript findet ihn und laeuft
    assert mit_stand["fehler"] == [], mit_stand
    assert mit_stand["block_art"] == "style" and mit_stand["block_text"] == skill_stil(mit)
    assert mit_stand["block_zuletzt"] is True and mit_stand["bloecke"] == 1
    assert _LIEF_LINKS in mit_stand["marker"], mit_stand
    # Lade-Skript zweimal (I1 b): der zweite Lauf wirft vor dem Anlegen, der erste Block bleibt der einzige
    assert zweimal_stand["bloecke"] == 1 and zweimal_stand["block_text"] == skill_stil(mit), zweimal_stand
    assert any("schon" in f for f in zweimal_stand["fehler"]), zweimal_stand
    assert _LIEF_LINKS in zweimal_stand["marker"], zweimal_stand
    # zwei Bloecke mit derselben id (I1 c): das Pruefskript laeuft nicht, kein "lief"
    assert zwei_stand["bloecke"] == 2 and zwei_stand["marker"] == [], zwei_stand
    # ohne Skill ("nein"): kein Block, das Pruefskript laeuft
    assert nein_stand["block_text"] is None and nein_stand["fehler"] == [], nein_stand
    assert _LIEF_LINKS in nein_stand["marker"], nein_stand
    # Gegenproben (M1, M2): fehlt, leer, kein Base64, falsche Laenge, kein UTF-8 -> Lade-Skript wirft, kein Block,
    # das Pruefskript laeuft nicht
    for name, g in zip(gegenproben, stand[4:], strict=True):
        assert g["bloecke"] == 0 and g["block_text"] is None and g["marker"] == [], (name, g)
        assert g["fehler"], (name, g)
        if name != "kein-utf8":                                     # dort wirft TextDecoder mit eigenem Text
            assert any("Stil des Skills" in f for f in g["fehler"]), (name, g)

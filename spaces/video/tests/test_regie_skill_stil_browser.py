"""Weg A im Browser: eine Probe-Folie, deren Kopf so umgeschrieben ist, wie HyperFrames es beim Rendern tut
(``regie_skill_hilfe.wie_hyperframes``), laedt den Stil des Skills ueber das Lade-Skript, und das Pruefskript setzt
"lief". Seit Pruef-Version 8 laeuft hier auch die ganze Probe mit echten Pixeln (``BrowserRenderer``): Bildschirmfotos
des Headless-Browsers statt Videobildern, sonst derselbe Weg wie mit HyperFrames (``probe.probe_folien``).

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
import time
from pathlib import Path

import pytest
from PIL import Image

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills import huelle, probe
from spaces.video.regie.skills import skill as skill_modul
from spaces.video.regie.skills.bildpruefung import (BILD_BREITE, BILD_HOEHE, BILD_OHNE_STREIFEN, MARKER,
                                                    PROBE_FOLIEN, SICHTBAR_MIN, SKILL_STIL_ATTRIBUT, SKILL_STIL_ID,
                                                    pruefskript)
from spaces.video.regie.skills.huelle import marke_mit_skill, stil_lader
from spaces.video.regie.skills.probe import probe_html
from spaces.video.regie.skills.skill import MUSTER_SKILL, Skill, skill_laden
from spaces.video.tests.regie_skill_hilfe import (B1, B2, B5, MUSTER_KOPF, MUSTER_STILBLATT, skill_kopieren,
                                                 skill_stil, wie_hyperframes)

_WERKBANK = Path(video_slides.__file__).resolve().parent.parent / "video_werkbank"
_PUPPETEER = _WERKBANK / "node_modules" / "puppeteer-core"
_HF_BROWSER = Path.home() / ".cache" / "hyperframes" / "chrome" / "chrome-headless-shell"
_ZEITLIMIT_S = 180
_LIEF_LINKS = f"{MARKER['lief'][0] - 12}px"
# Die Kaesten, deren Ueberlauf das Pruefskript misst (UEBERLAUF in bildpruefung._SKRIPT_QUELLE), aus dem Skript gelesen
_KASTENWAHL = "".join(re.findall(r'"([^"]*)"', re.search(r"var UEBERLAUF = (.*?);", pruefskript(), re.S)[1]))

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
      const stand = await tab.evaluate(async (id, kastenwahl) => {
        await document.fonts.ready;
        await new Promise((r) => setTimeout(r, 200));
        const block = document.getElementById(id);
        document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) { /* endlos: bleibt */ } });
        return {
          ueberlaufend: Array.from(document.querySelectorAll(kastenwahl))
            .filter((e) => e.scrollWidth - e.clientWidth > 2 || e.scrollHeight - e.clientHeight > 2)
            .map((e) => e.className),
          marker: Array.from(document.querySelectorAll(".probe-marker")).map((m) => m.style.left),
          block_text: block === null ? null : block.textContent,
          block_art: block === null ? null : block.tagName.toLowerCase(),
          block_zuletzt: document.head.lastElementChild === block,
          bloecke: document.querySelectorAll("#" + id).length,
          stile_im_kopf: document.head.querySelectorAll("style").length,
        };
      }, process.env.SKILL_STIL_ID, process.env.KASTENWAHL);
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


# Bilddienst fuer BrowserRenderer: haelt einen Browser offen und arbeitet Auftraege ab, die als Dateien im
# Auftragsordner erscheinen (auftrag-<n>.json: {"seite", "bild"}). Je Auftrag: Seite laden, auf die Schriften und das
# Pruefskript warten (sein Quadrat "lief" oder hoechstens 3 s), alle Animationen an ihr Ende setzen (wie bei
# STANDBILD_BEI_S im Video, wo jede Animation laengst vorbei ist), zwei Bilder Ruhe, Bildschirmfoto (PNG, verlustfrei)
# nach "bild", dann fertig-<n>.json mit den Fehlern der Seite. Die Datei "ende" beendet den Dienst. Kein Netz.
_BILDDIENST = r"""
const [puppeteerPfad, browserPfad, ordner] = process.argv.slice(2);
const fs = require("fs");
const path = require("path");
const url = require("url");
const puppeteer = require(puppeteerPfad);
const warten = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await puppeteer.launch({executablePath: browserPfad, headless: "shell",
                                          args: ["--allow-file-access-from-files", "--force-color-profile=srgb"]});
  try {
    for (let n = 0; ; n++) {
      const auftrag = path.join(ordner, "auftrag-" + n + ".json");
      while (!fs.existsSync(auftrag)) {
        if (fs.existsSync(path.join(ordner, "ende"))) { return; }
        await warten(20);
      }
      const {seite, bild} = JSON.parse(fs.readFileSync(auftrag, "utf-8"));
      const tab = await browser.newPage();
      const fehler = [];
      tab.on("pageerror", (e) => fehler.push(String(e && e.message || e)));
      await tab.setViewport({width: 1920, height: 1080});
      await tab.goto(url.pathToFileURL(seite).href, {waitUntil: "load"});
      await tab.evaluate(async () => {
        await document.fonts.ready;
        // Endzustand sofort, nicht erst nach Ablauf in Echtzeit: sonst bleibt eine Seite ohne Pruefskript (sie wartet
        // drei Sekunden auf den Marker) manchmal mit anders geglaetteten Glyphenkanten stehen (gemessen: vergleich-v2)
        document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) { /* endlos: bleibt */ } });
        for (let i = 0; i < 150 && document.querySelector(".probe-marker") === null; i++) {
          await new Promise((r) => setTimeout(r, 20));
        }
        await new Promise((r) => setTimeout(r, 100));
        document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) { /* endlos: bleibt */ } });
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      });
      await tab.screenshot({path: bild, type: "png"});
      await tab.close();
      fs.writeFileSync(path.join(ordner, "fertig-" + n + ".json"), JSON.stringify({fehler}));
    }
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
"""


class BrowserRenderer:
    """Ein ``probe.Renderer`` mit echten Pixeln: jede Folie wird im Headless-Browser von HyperFrames geladen und als
    PNG fotografiert (``_BILDDIENST``), an Stelle des MP4 steht das PNG. ``standbild`` kopiert es, ``bereich`` schneidet
    rgb24 aus. Der Kopf der Seite wird vorher wie von HyperFrames umgeschrieben (``wie_hyperframes``). Nur als
    Kontextmanager: danach ist der Dienst beendet (beim Zeitlimit der ganze Prozessbaum)."""

    def __init__(self, ordner: Path, zeitlimit_s: float = 60.0) -> None:
        self.ordner = ordner / "auftraege"
        self.ordner.mkdir()
        self.zeitlimit_s = zeitlimit_s
        self.renders: list[str] = []
        self.seitenfehler: list[tuple[str, list[str]]] = []
        self._n = 0
        self._lauf: subprocess.Popen | None = None
        self._protokoll = None
        self._bild: tuple[Path, bytes, int] | None = None

    def __enter__(self) -> BrowserRenderer:
        voraus = _voraussetzungen()
        assert voraus is not None
        node, browser = voraus
        dienst = self.ordner.parent / "bilddienst.cjs"
        dienst.write_text(_BILDDIENST, encoding="utf-8")
        self._protokoll = tempfile.TemporaryFile()
        self._lauf = subprocess.Popen([node, str(dienst), str(_PUPPETEER), str(browser), str(self.ordner)],
                                      stdin=subprocess.DEVNULL, stdout=self._protokoll, stderr=subprocess.STDOUT,
                                      cwd=self.ordner.parent, start_new_session=os.name != "nt")
        return self

    def __exit__(self, *_: object) -> None:
        assert self._lauf is not None and self._protokoll is not None
        (self.ordner / "ende").write_bytes(b"")
        try:
            self._lauf.wait(timeout=60)
        except subprocess.TimeoutExpired:
            _baum_beenden(self._lauf)
        self._protokoll.close()

    def _protokoll_text(self) -> str:
        assert self._protokoll is not None
        self._protokoll.seek(0)
        return self._protokoll.read().decode("utf-8", "replace")[-2000:]

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None:
        assert self._lauf is not None
        html = html_datei.read_text(encoding="utf-8")
        html_datei.write_text(wie_hyperframes(html), encoding="utf-8", newline="\n")
        treffer = re.search(r'<div id="szene" data-probe-folie="([^"]+)" (?:data-probe-messbild="([a-z]+)" )?'
                            r'data-probe-stilblatt="(ja|nein)"', html)
        assert treffer is not None
        self.renders.append(f"{treffer[1]}:{treffer[2] or 'normal'}:{treffer[3]}")
        n, self._n = self._n, self._n + 1
        fertig = self.ordner / f"fertig-{n}.json"
        (self.ordner / f"auftrag-{n}.tmp").write_text(json.dumps({"seite": str(html_datei), "bild": str(ziel_mp4)}),
                                                     encoding="utf-8")
        os.replace(self.ordner / f"auftrag-{n}.tmp", self.ordner / f"auftrag-{n}.json")
        frist = time.monotonic() + self.zeitlimit_s
        while not fertig.exists():
            if self._lauf.poll() is not None or time.monotonic() > frist:
                raise AssertionError(f"Bilddienst haengt oder endete: {self._protokoll_text()}")
            time.sleep(0.02)
        fehler = json.loads(fertig.read_text(encoding="utf-8"))["fehler"]
        if fehler:
            self.seitenfehler.append((self.renders[-1], fehler))

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None:
        shutil.copyfile(mp4, ziel_png)

    def _rgb(self, mp4: Path) -> tuple[bytes, int]:
        if self._bild is None or self._bild[0] != mp4:
            with Image.open(mp4) as bild:
                rgb = bild.convert("RGB")
                assert rgb.size == (BILD_BREITE, BILD_HOEHE), rgb.size
                self._bild = (mp4, rgb.tobytes(), rgb.size[0])
        return self._bild[1], self._bild[2]

    def bereich(self, mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int) -> bytes:
        daten, zeile = self._rgb(mp4)
        return b"".join(daten[((y + j) * zeile + x) * 3:((y + j) * zeile + x + breite) * 3] for j in range(hoehe))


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
    umgebung = {**os.environ, "SKILL_STIL_ID": SKILL_STIL_ID, "KASTENWAHL": _KASTENWAHL}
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


# --- Pruef-Version 8: die ganze Probe mit echten Pixeln (Abnahme Lauf 3) ------------------------------------------

_OHNE_BROWSER = "node, puppeteer-core der Werkbank oder der Browser von HyperFrames fehlt"
_RENDERS_ALLGEMEIN = 5 * len(PROBE_FOLIEN)      # C, B, A, Kennbild, Grundbild je Folie (Muster: Stilblatt, Ersatz)


def _skill_mit(tmp_path: Path, name: str, stilblatt: str) -> Skill:
    """Eine Kopie des Musters ``name`` in der Ablage unter ``tmp_path`` mit ``stilblatt``."""
    ordner = skill_kopieren(tmp_path / "ablage", name, bild=False)
    (ordner / "stilblatt.css").write_text(stilblatt, encoding="utf-8", newline="\n")
    return skill_laden(ordner)


def _an_der_textpruefung_vorbei(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wie in der Abnahme: B1 und B2 kommen nur an der Textpruefung vorbei in die Bildpruefung."""
    monkeypatch.setattr(skill_modul, "stilblatt_pruefen", lambda css: [])
    monkeypatch.setattr(huelle, "stilblatt_pruefen", lambda css: [])


def _probe(tmp_path: Path, skill: Skill) -> tuple[dict, BrowserRenderer]:
    with BrowserRenderer(tmp_path) as renderer:
        ergebnis = probe.probe_folien(skill, renderer=renderer, wurzel=tmp_path / "ablage")
    assert renderer.seitenfehler == [], renderer.seitenfehler
    return ergebnis, renderer


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
@pytest.mark.parametrize("zusatz", ["", B5], ids=["muster", "b5-erlaubt"])
def test_muster_und_b5_bestehen_mit_echten_pixeln(zusatz: str, tmp_path: Path) -> None:
    """Das Muster und B5 (nur Textfarbe und Schriftstil, besteht die Textpruefung ohne Umgehung) bestehen die ganze
    Probe: kein Befund, kein vorbestehender, jedes Textfeld jeder Folie ganz sichtbar; je Folie fuenf Renders."""
    stilblatt = MUSTER_STILBLATT + zusatz
    assert huelle.stilblatt_pruefen(stilblatt) == []
    ergebnis, renderer = _probe(tmp_path, _skill_mit(tmp_path, "gegenprobe-b5", stilblatt))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True, ergebnis["fehler"]
    # Die Werkbank selbst zeigt Ueberlauf (im Browser .kopf und einige Kaesten um 3 bis 13 px, Schriftmetrik; auch
    # im echten Render vorbestehend) und Kontrast (.schild, .nummer, Code-Zeilen), schon auf BASE 40c122ee. Nichts
    # davon kommt aus der Sichtbarkeit.
    assert {v["befund"] for v in ergebnis["vorbestehend"]} <= {"ueberlauf", "kontrast"}, ergebnis["vorbestehend"]
    assert len(renderer.renders) == _RENDERS_ALLGEMEIN
    for folie, eintrag in ergebnis["folien"].items():
        sicht = eintrag["sichtbarkeit"]
        assert sicht["auffaellig"] == [] and sicht["kleinster_mit"] >= SICHTBAR_MIN, (folie, sicht)


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
@pytest.mark.parametrize("basis", [MUSTER_KOPF, MUSTER_STILBLATT], ids=["kopf", "ganzes-muster"])
def test_b1_faellt_mit_echten_pixeln(basis: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B1 (ein box-shadow in der Farbe des Grunds ueber den Code-Zeilen) faellt auf jeder Code-Folie, doppelt: das
    Skript sieht den neuen Eingriff, und im Bild sind Zeilen verdeckt, die ohne Stilblatt ganz sichtbar sind. Wie
    in der Abnahme (nur der Kopf des Muster-Stilblatts und B1) und mit dem ganzen Muster."""
    _an_der_textpruefung_vorbei(monkeypatch)
    ergebnis, renderer = _probe(tmp_path, _skill_mit(tmp_path, "gegenprobe-b1", basis + B1))
    assert ergebnis["bestanden"] is False
    code = [f for f in PROBE_FOLIEN if f.startswith("code-")]
    assert len(code) == 4
    for folie in code:
        eintrag = ergebnis["folien"][folie]
        sicht = eintrag["sichtbarkeit"]
        assert eintrag["verdeckt"] is True and sicht["verdeckt"], (folie, sicht)
        assert sicht["kleinster_mit"] < SICHTBAR_MIN <= sicht["kleinster_ohne"], (folie, sicht)
        assert f"Probe-Folie {folie}: Das Stilblatt verdeckt Text." in ergebnis["fehler"]
    andere = [f for f in PROBE_FOLIEN if f not in code]
    assert all(ergebnis["folien"][f]["sichtbarkeit"]["verdeckt"] == [] for f in andere)
    # die Messbilder ohne Stilblatt nur fuer die auffaelligen Folien: je Code-Folie zwei mehr
    assert len(renderer.renders) == _RENDERS_ALLGEMEIN + 2 * len(code)


# Je Art eines Eingriffs ein Stilblatt, das Text der Folie code-v1 deckt oder veraendert (an der Textpruefung vorbei,
# denn sie verbietet jede dieser Eigenschaften). Das Skript muss jede Art an einem Textfeld sehen.
_VERDECKENDE = {
    "outline": ".codezeilen li { outline: 4px solid var(--grund); outline-offset: 2px }\n",
    "text-shadow": ".codezeilen .text { text-shadow: 0 -20px 0 var(--grund) }\n",
    "filter": ".codezeilen li { filter: blur(3px) }\n",
    "backdrop-filter": ".v1 .deko { backdrop-filter: blur(6px) }\n",
    "mix-blend-mode": ".codezeilen li { mix-blend-mode: difference }\n",
    "clip-path": ".codezeilen li { clip-path: inset(0 0 60% 0) }\n",
    "mask": ".codezeilen li { mask-image: linear-gradient(transparent, transparent) }\n",
    "webkit-mask": ".codezeilen li { -webkit-mask-image: linear-gradient(transparent, transparent) }\n",
    "before-im-fluss": '.codezeilen li::before { content: "" }\n',
    "after-absolut": '.codekarte::after { content: ""; position: absolute; inset: 0; background: var(--grund) }\n',
}

# Gestaltung mit Schatten, Umriss und Filter, die keinen Text decken: die Browser-Stufe darf sie nicht melden. Die
# Karte haelt 36 px Abstand zur Ueberschrift, die Marke der Stichpunkte 24 px zum Text (gemessen im Browser).
_SCHATTEN_AN_DER_KARTE = ".codekarte { box-shadow: 0 8px 20px rgba(0, 0, 0, .35) }\n"
_SCHATTEN_IN_DER_KARTE = ".codekarte { box-shadow: inset 0 0 24px rgba(0, 0, 0, .3) }\n"
_UMRISS_UM_DIE_KARTE = ".codekarte { outline: 2px solid var(--akzent); outline-offset: 6px }\n"
_FILTER_AN_DER_MARKE = ".punkte .marke { filter: blur(2px) }\n"
_FREIE = {
    "border-style-und-farben": ("code", ".codekarte, .codezeilen li { border-style: none }\n"
                                        ".kopf { color: var(--akzent-text) }\n"
                                        ".codezeilen .text { color: var(--text) }\n"),
    "schatten-an-der-karte": ("code", _SCHATTEN_AN_DER_KARTE),
    "schatten-in-der-karte": ("code", _SCHATTEN_IN_DER_KARTE),
    "umriss-um-die-karte": ("code", _UMRISS_UM_DIE_KARTE),
    "filter-an-der-marke": ("stichpunkte", _FILTER_AN_DER_MARKE),
}


def _eine_folie(tmp_path: Path, vorlage: str, stilblatt: str) -> dict[str, bool]:
    """Die Marker einer Probe-Folie (Layout 1, allgemein) mit dem Muster und ``stilblatt``, im Browser."""
    skill = _skill_mit(tmp_path, "eingriff", MUSTER_STILBLATT + stilblatt)
    with BrowserRenderer(tmp_path) as renderer:
        messung = probe.folie_messen(vorlage, skill, None, renderer, None, 1)
    assert renderer.seitenfehler == [], renderer.seitenfehler
    assert messung.marker["lief"] is True
    return messung.marker


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
@pytest.mark.parametrize("art", list(_VERDECKENDE))
def test_jede_art_eines_eingriffs_ueber_text_faellt(art: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Jede Art, die ueber oder an Text malt (Umriss, Textschatten, Filter, Hintergrundfilter, Mischmodus, Beschnitt,
    Maske, Pseudo-Element im Fluss und absolut), setzt auf code-v1 den Befund verdeckt."""
    _an_der_textpruefung_vorbei(monkeypatch)
    marker = _eine_folie(tmp_path, "code", _VERDECKENDE[art])
    assert marker["verdeckt"] is True, marker


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
@pytest.mark.parametrize("fall", list(_FREIE))
def test_gestaltung_ohne_text_darunter_bleibt_ohne_befund(fall: str, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Erlaubtes (border-style: none, Farben) und Schatten, Umriss oder Filter, deren gemalte Flaeche kein fremdes
    Textfeld schneidet (der Schatten einer Karte liegt unter ihrem eigenen Text), ergeben keinen Befund."""
    vorlage, stilblatt = _FREIE[fall]
    if fall == "border-style-und-farben":
        assert huelle.stilblatt_pruefen(MUSTER_STILBLATT + stilblatt) == []
    else:
        _an_der_textpruefung_vorbei(monkeypatch)
    marker = _eine_folie(tmp_path, vorlage, stilblatt)
    assert not any(marker[name] for name in ("ueberlauf", "ausserhalb", "verdeckt", "kontrast", "rahmen")), marker


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
def test_schatten_umriss_und_filter_ohne_text_darunter_bestehen_die_probe(tmp_path: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Skill mit Schatten und Umriss an der Code-Karte und einem Filter an der Marke der Stichpunkte besteht die
    ganze Probe mit echten Pixeln (an der Textpruefung vorbei): kein Befund, jedes Textfeld ganz sichtbar."""
    _an_der_textpruefung_vorbei(monkeypatch)
    zusatz = _SCHATTEN_AN_DER_KARTE + _UMRISS_UM_DIE_KARTE + _FILTER_AN_DER_MARKE
    ergebnis, renderer = _probe(tmp_path, _skill_mit(tmp_path, "gestaltung", MUSTER_STILBLATT + zusatz))
    assert ergebnis["fehler"] == [] and ergebnis["bestanden"] is True, ergebnis["fehler"]
    assert len(renderer.renders) == _RENDERS_ALLGEMEIN
    for folie, eintrag in ergebnis["folien"].items():
        assert eintrag["sichtbarkeit"]["auffaellig"] == [], (folie, eintrag["sichtbarkeit"])


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
def test_b2_faellt_an_den_vollen_folien(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B2 (12 px Rahmen an jeder Code-Zeile und jedem Agenda-Punkt) bleibt auf den Folien mit den Mustertexten im
    Bild; die volle Code-Folie laeuft damit ueber, die Probe faellt."""
    _an_der_textpruefung_vorbei(monkeypatch)
    ergebnis, _ = _probe(tmp_path, _skill_mit(tmp_path, "gegenprobe-b2", MUSTER_STILBLATT + B2))
    assert ergebnis["bestanden"] is False
    voll = ergebnis["folien"]["code-voll-v1"]
    assert voll["ueberlauf"] is True or voll["ausserhalb"] is True, voll
    assert all(f.startswith(("code-voll-", "agenda-voll-")) for f in {s.split(":")[0].removeprefix("Probe-Folie ")
                                                                      for s in ergebnis["fehler"]}), ergebnis["fehler"]


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
def test_volle_folien_bleiben_ohne_stilblatt_im_bild(tmp_path: Path) -> None:
    """Ohne Stilblatt (die Werkbank selbst) bleiben die vollen Folien im Bild: nichts ausserhalb, nichts verdeckt,
    und kein Kasten der Vorlage laeuft ueber. Ausgenommen nur die Ueberschrift (.kopf): sie ragt um einige Pixel
    ueber ihren Kasten (Schriftmetrik; schon auf BASE 40c122ee so, im Browser wie im echten Render vorbestehend).
    Keine Code-Zeile und kein Agenda-Punkt laeuft ueber."""
    with BrowserRenderer(tmp_path) as renderer:
        for vorlage, layout in (("code", 1), ("agenda", 1)):
            messung = probe.folie_messen(vorlage, None, None, renderer, None, layout, voll=True)
            assert messung.marker["lief"] is True, vorlage
            assert not any(messung.marker[name] for name in ("ausserhalb", "verdeckt")), messung.marker
    assert renderer.seitenfehler == []
    stand = _seiten_laden(tmp_path / "kaesten", [wie_hyperframes(probe_html(v, None, None, 1, voll=True))
                                                 for v in ("code", "agenda")])
    for seite in stand:
        assert seite["fehler"] == [] and _LIEF_LINKS in seite["marker"], seite
        assert all(name.split()[0] == "kopf" for name in seite["ueberlaufend"]), seite["ueberlaufend"]


@pytest.mark.skipif(_voraussetzungen() is None, reason=_OHNE_BROWSER)
def test_das_normale_bild_bleibt_wie_ohne_pruefskript(tmp_path: Path) -> None:
    """Das Pruefskript aendert am normalen Bild ausser den Markern nichts (die Messbilder setzen ihre Farben nur mit
    ihrem Attribut): Pixel fuer Pixel gleich wie dieselbe Seite ohne das Skript."""
    s = skill_laden(MUSTER_SKILL)
    bilder = {}
    with BrowserRenderer(tmp_path) as renderer:
        for vorlage, layout, voll in (("code", 1, True), ("agenda", 1, True), ("vergleich", 2, False)):
            html = probe_html(vorlage, s, None, layout, voll=voll)
            for art, seite in (("mit", html), ("ohne", html.replace(pruefskript() + "\n", "", 1))):
                ordner = tmp_path / f"{vorlage}-{art}"
                ordner.mkdir()
                datei = probe._bauordner_fuellen(ordner, seite, marke_mit_skill({}, s))
                renderer.rendern(datei, ordner / "bild.png")
                bilder[(vorlage, art)] = b"".join(renderer.bereich(ordner / "bild.png", 0, *f)
                                                  for f in BILD_OHNE_STREIFEN)
            assert pruefskript() not in (ordner / "index.html").read_text(encoding="utf-8")
    for vorlage in ("code", "agenda", "vergleich"):
        assert bilder[(vorlage, "mit")] == bilder[(vorlage, "ohne")], vorlage

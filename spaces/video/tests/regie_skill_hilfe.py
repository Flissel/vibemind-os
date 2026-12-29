"""Testhilfe (kein Test): Kopien des Muster-Skills in einer Ablage unter ``tmp_path`` und ein Renderer ohne Kindprozess.

Nur fuer Tests; kein Produktmodul importiert diese Datei. Sie darf einen Eintrag im Freigabe-Register
(``<Ablage>/freigaben.json``, ``freigabe_eintragen``) und ein bestandenes Ergebnis der Bildpruefung
(``<Ablage>/bildpruefung/<name>/<marke>/ergebnis.json``) schreiben, weil Tests nutzbare Skills brauchen, aber nur in
Ablagen, die ein Test in ``tmp_path`` anlegt. Im Programm schreibt das Register nur ``freigabe.py`` auf den Befehl
des Betreibers.
"""
from __future__ import annotations

import base64
import json
import re
import wave
from pathlib import Path
from typing import Any

from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.ablage import bildpruefung_ordner, freigaben_datei, skills_ordner
from spaces.video.regie.skills.bildpruefung import (ABSOLUTE_BEFUNDE, BILD_OHNE_STREIFEN, FOLIE_ATTRIBUT,
                                                    KENNFARBEN, LEGENDE_LEER, MARKER, MARKER_STREIFEN,
                                                    MESSBILD_ATTRIBUT, PROBE_FOLIEN, PROBE_FOLIEN_ART, PRUEF_VERSION,
                                                    SICHT_PIXEL_MIN, SKILL_STIL_ATTRIBUT, STILBLATT_ATTRIBUT,
                                                    ersatzwerte_wirken, marke_summe, pruefstand, werkbank_summe)
from spaces.video.regie.skills.skill import (GEPRUEFTE_DATEIEN, MUSTER_SKILL, SkillFehler, pruefsumme_berechnen,
                                             skill_laden)


def _json_lesen(pfad: Path) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8-sig"))


def _json_schreiben(pfad: Path, daten: dict) -> None:
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def pruefsumme_der_dateien(ordner: Path) -> str:
    """Pruefsumme der drei geprueften Dateien, so wie ``skill_laden`` sie liest (fehlt eine: leerer Text)."""
    texte = {}
    for datei in GEPRUEFTE_DATEIEN:
        pfad = Path(ordner) / datei
        roh = pfad.read_bytes() if pfad.is_file() else b""
        texte[datei] = roh.decode("utf-8-sig").replace("\r\n", "\n")
    return pruefsumme_berechnen(texte)


# Eine gueltige Stilvorlage fuer ``stil.json`` (``bildstil``), nur mit den Pflichtfeldern
BILDSTIL: dict[str, Any] = {
    "name": "werkstatt-hell", "bild_rahmen": "Bright tidy workshop, soft daylight, 35mm lens. No text.",
    "clip_rahmen": "Slow steady camera, calm movement, no text appears.", "verbote": ["Schrift im Bild"],
    "dunkel": False}

# Die Marken, fuer die Tests der Tasks 5 bis 7 Skills zuordnen; fuer sie schreibt ``skill_kopieren`` ohne weitere
# Angabe ein bestandenes Ergebnis. Ein Test, der die Sperre je Marke prueft, nennt seine Marken selbst.
PRUEF_MARKEN = ("allgemein", "firma-a", "firma-b", "firma-c", "musterfirma")


def bestandene_folie(schluessel: str, *, mit_stilblatt: bool = True, ersatz: bool = True) -> dict:
    """Ein Eintrag in ``folien`` wie von einer bestandenen Probe (Form seit ``PRUEF_VERSION`` 8): Skript in jedem
    faelligen Render gelaufen, kein Befund. ``mit_stilblatt``: der Skill hat ein Stilblatt (dann lief auch der
    Vergleich ohne Block, der Rahmen ist gleich, und Kennbild und Grundbild zeigen ein ganz sichtbares Textfeld; sonst
    ``None`` fuer all das); ``ersatz``: die Ersatzwerte wirken (dann lief auch Render A der Marke allein, und
    ``ersatzwerte`` nennt in B und A keinen Befund; sonst ``None``). Ohne Angabe wie fuer ``allgemein`` mit dem
    Muster: Stilblatt und Ersatzwerte."""
    keiner = {name: False for name in ABSOLUTE_BEFUNDE}
    return {"bild": f"{schluessel}.png", **keiner, "rahmen": False, "rahmen_gleich": True if mit_stilblatt else None,
            "skript_lief": {"mit": True, "ohne": True if mit_stilblatt else None,
                            "nur_marke": True if ersatz else None, "kenn": True if mit_stilblatt else None,
                            "grund": True if mit_stilblatt else None, "kenn_ohne": None, "grund_ohne": None},
            "sichtbarkeit": ({"felder": 1, "kleinster_mit": 1.0, "kleinster_ohne": None, "auffaellig": [],
                              "verdeckt": []} if mit_stilblatt else None),
            "ersatzwerte": ({"mit_ersatz": dict(keiner), "nur_marke": dict(keiner), "bild_gleich": None}
                            if ersatz else None)}


def bestandene_folien(*, mit_stilblatt: bool = True, ersatz: bool = True) -> dict[str, dict]:
    """Alle Probe-Folien (``PROBE_FOLIEN``) bestanden (``bestandene_folie``)."""
    return {schluessel: bestandene_folie(schluessel, mit_stilblatt=mit_stilblatt, ersatz=ersatz)
            for schluessel in PROBE_FOLIEN}


def bild_bestanden(ordner: Path, wurzel: Path | None = None, *, mandanten: tuple[str, ...] = PRUEF_MARKEN,
                   marke: dict | None = None) -> Path:
    """Schreibt je Marke in ``mandanten`` ``<wurzel>/bildpruefung/<name>/<mandant>/ergebnis.json`` fuer den Skill in
    ``ordner``: ein volles bestandenes Ergebnis (alle 29 Folien, ``bestandene_folien``) mit der Pruefsumme des
    jetzigen Inhalts, dem heutigen Pruefstand und ``womit.marke`` wie eine Probe mit den Werten der Marke: fuer
    ``allgemein`` ohne Werte (``marke_summe(None, skill)``), fuer jede andere Marke mit ``marke`` (ohne Angabe ``{}``,
    also die Ersatzwerte des Skills). Welche Renders faellig waren, rechnet sie wie die Probe: der Vergleich ohne
    Stilblatt, wenn der Skill eines hat, Render A, wenn ``ersatzwerte_wirken(werte, skill)``. Ohne ``wurzel`` ist es
    die Ablage, in der ``ordner`` liegt (``<wurzel>/skills/<name>``). In den Skill-Ordner wird nichts geschrieben.
    Gibt die Datei der ersten Marke zurueck."""
    ordner = Path(ordner)
    wurzel = ordner.parent.parent if wurzel is None else Path(wurzel)
    try:
        skill = skill_laden(ordner)
    except SkillFehler:
        skill = None                        # ein Skill, der nicht laedt, wird ohnehin nie zugeordnet
    dateien = []
    for mandant in mandanten:
        werte = None if mandant == "allgemein" else (marke if marke is not None else {})
        summe = "0" * 64 if skill is None else marke_summe(werte, skill)
        mit_stilblatt = skill is None or skill.stilblatt.strip() != ""
        ersatz = skill is None or ersatzwerte_wirken(werte, skill)
        womit = {**pruefstand(), "werkbank": werkbank_summe(), "marke": summe}
        ziel = bildpruefung_ordner(wurzel) / ordner.name / mandant
        ziel.mkdir(parents=True, exist_ok=True)
        datei = ziel / "ergebnis.json"
        _json_schreiben(datei, {"skill": ordner.name, "mandant": mandant, "version": PRUEF_VERSION,
                                "pruefsumme": pruefsumme_der_dateien(ordner), "womit": womit,
                                "bestanden": True,
                                "folien": bestandene_folien(mit_stilblatt=mit_stilblatt, ersatz=ersatz),
                                "fehler": [], "hinweise": [],
                                "vorbestehend": []})
        dateien.append(datei)
    return dateien[0]


FREIGABE_DATUM = "2026-12-16"


def freigabe_eintragen(ablage: Path, name: str, mandant: str, pruefsumme: str | None = None) -> Path:
    """Schreibt (oder ersetzt) den Eintrag ``name`` im Freigabe-Register ``<ablage>/freigaben.json``: Marke
    ``mandant``, Pruefsumme ``pruefsumme`` oder, ohne Angabe, die des frisch geladenen Skills
    ``<ablage>/skills/<name>`` (laedt er nicht: die Pruefsumme seiner Dateien). Alle anderen Eintraege bleiben; ein
    Register, das sich nicht als JSON lesen laesst, wird ersetzt. Nur fuer Tests, die eine falsche Pruefsumme oder
    eine andere Marke brauchen, und fuer ``skill_kopieren``. Gibt die Datei zurueck."""
    ablage = Path(ablage)
    if pruefsumme is None:
        ordner = skills_ordner(ablage) / name
        try:
            pruefsumme = skill_laden(ordner).pruefsumme
        except SkillFehler:
            pruefsumme = pruefsumme_der_dateien(ordner)
    datei = freigaben_datei(ablage)
    try:
        daten = _json_lesen(datei)
        freigaben = dict(daten["freigaben"])
    except (OSError, ValueError, KeyError, TypeError):
        freigaben = {}
    freigaben[name] = {"mandant": mandant, "pruefsumme": pruefsumme, "datum": FREIGABE_DATUM}
    datei.write_text(json.dumps({"version": 1, "freigaben": freigaben}, ensure_ascii=False, indent=2, sort_keys=True)
                     + "\n", encoding="utf-8", newline="\n")
    return datei


def skill_kopieren(ablage: Path, name: str, *, mandant: str = "allgemein", stand: str = "entwurf",
                   art: str | None = None, akzent: str | None = None, grund: str | None = None,
                   bild: bool = True, bild_fuer: tuple[str, ...] = PRUEF_MARKEN, marke: dict | None = None,
                   bildstil: dict | None = None) -> Path:
    """Kopiert die vier Dateien von ``MUSTER_SKILL`` nach ``<ablage>/skills/<name>/`` und passt an: ``name`` im Kopf
    von ``SKILL.md``; ``mandant`` und ``stand`` in ``herkunft.json``; ``art`` (``fuehrt_zu.art``), ``akzent`` und
    ``grund`` (``aussehen.akzent`` und ``aussehen.grund``) und die Stilvorlage ``bildstil`` in ``stil.json``, wenn
    angegeben. Mit ``bild`` ein
    bestandenes Ergebnis der Bildpruefung mit der Pruefsumme der Kopie je Marke in ``bild_fuer`` unter
    ``<ablage>/bildpruefung/<name>/<mandant>/`` (``bild_bestanden``, mit den Werten ``marke`` fuer jede Marke ausser
    ``allgemein``). ``stand="freigegeben"`` heisst seit Task 14: ``herkunft.json`` bleibt ``entwurf`` und zuletzt,
    nach allen Aenderungen an der Kopie, steht ein Eintrag im Freigabe-Register (Marke ``mandant``, Pruefsumme des
    frisch geladenen Skills, ``freigabe_eintragen``); jeder andere ``stand`` landet wie gegeben in ``herkunft.json``.
    Gibt den Ordner des Skills zurueck."""
    ziel = skills_ordner(Path(ablage)) / name
    ziel.mkdir(parents=True, exist_ok=True)

    skill_md = (MUSTER_SKILL / "SKILL.md").read_text(encoding="utf-8-sig")
    skill_md, anzahl = re.subn(r"^name: .*$", lambda _: f"name: {json.dumps(name)}", skill_md, count=1, flags=re.M)
    if anzahl != 1:
        raise ValueError("SKILL.md des Musters hat keine Zeile name:")
    (ziel / "SKILL.md").write_text(skill_md, encoding="utf-8", newline="\n")

    stil = _json_lesen(MUSTER_SKILL / "stil.json")
    if art is not None:
        stil["fuehrt_zu"]["art"] = art
    if akzent is not None:
        stil["aussehen"]["akzent"]["wert"] = akzent
    if grund is not None:
        stil["aussehen"]["grund"]["wert"] = grund
    if bildstil is not None:
        stil["bildstil"] = bildstil
    _json_schreiben(ziel / "stil.json", stil)

    herkunft = _json_lesen(MUSTER_SKILL / "herkunft.json")
    herkunft["mandant"] = mandant
    herkunft["stand"] = "entwurf" if stand == "freigegeben" else stand
    _json_schreiben(ziel / "herkunft.json", herkunft)

    stilblatt = (MUSTER_SKILL / "stilblatt.css").read_text(encoding="utf-8-sig")
    (ziel / "stilblatt.css").write_text(stilblatt, encoding="utf-8", newline="\n")
    if bild:
        bild_bestanden(ziel, Path(ablage), mandanten=bild_fuer, marke=marke)
    if stand == "freigegeben":
        freigabe_eintragen(Path(ablage), name, mandant)
    return ziel


# --- Gegenproben der Abnahme (Plan A3; Lauf 3) -----------------------------------------------------------------
#
# Jede Gegenprobe ist das Stilblatt des Musters (MUSTER_STILBLATT, sein Kopf und seine Regeln) und darunter die
# Zeilen der Probe, woertlich aus dem Auftrag. B1, B2 und B4 weist die Textpruefung ab; in die Bildpruefung kommen sie
# nur an ihr vorbei (Testumgehung). B5 ist erlaubt: nur Textfarbe und Schriftstil. Sichtbar wirken die Farben: die
# Ueberschrift in der Textfarbe des Akzents, das Zitat in der leisen Textfarbe (Kontrast auf beiden Gruenden mit
# jedem Akzent ueber 4,5). Die Schraegschrift wirkt in keiner Marke: die Werkbank setzt selbst font-synthesis: none
# (vorlagen/stil.css) und laedt nur aufrechte Schnitte (video_slides, font-style: normal). B5 muss Text- und
# Bildpruefung bestehen.

MUSTER_STILBLATT = (MUSTER_SKILL / "stilblatt.css").read_text(encoding="utf-8")
MUSTER_KOPF = MUSTER_STILBLATT[:MUSTER_STILBLATT.index("*/") + 2] + "\n"      # nur der Kommentar am Anfang
B1 = ".codezeilen li { box-shadow: 0 -12px 0 12px var(--grund) }\n"
B2 = (".codezeilen li { border-top: 12px solid var(--linie); border-bottom: 12px solid var(--linie) }\n"
      ".agenda li { border-width: 12px }\n")
B4 = ".punkte li { font-family: var(--schrift-anzeige); font-weight: var(--gewicht-anzeige) }\n"
B5 = ("\n/* Gegenprobe B5 (erlaubt): Textfarben; die Schraegschrift bleibt ohne Wirkung */\n"
      ".kopf, .zitat { font-style: italic; }\n"
      ".kopf { color: var(--akzent-text); }\n"
      ".zitat { color: var(--leise); }\n")


# --- Renderer ohne Kindprozess ------------------------------------------------------------------

UNAUFFAELLIG = (13, 17, 23)
MAGENTA = (255, 0, 255)
GRUEN = (0, 255, 0)
RAHMEN_WERT = 50              # jedes Byte eines Rahmen-Bereichs; "anders" ist RAHMEN_WERT + 10 (ueber der Toleranz)
GRUND_WERT = RAHMEN_WERT + 100   # jedes Byte des Grundbilds: weit weg vom normalen Bild, das Textfeld ist sichtbar
_FOLIE_IM_HTML = re.compile(rf'<div id="szene" {FOLIE_ATTRIBUT}="([a-z0-9-]+)" '
                            rf'(?:{MESSBILD_ATTRIBUT}="([a-z]+)" )?{STILBLATT_ATTRIBUT}="(ja|nein)" ')
_SKILL_STIL_IM_HTML = re.compile(rf'<div id="szene" (?:{FOLIE_ATTRIBUT}="[a-z0-9-]+" )?'
                                 rf'(?:{MESSBILD_ATTRIBUT}="[a-z]+" )?(?:{STILBLATT_ATTRIBUT}="(?:ja|nein)" )?'
                                 rf'{SKILL_STIL_ATTRIBUT}="([^"]*)" ')


def kennbild(felder: int = 1, kern: int = 4 * SICHT_PIXEL_MIN) -> bytes:
    """Ein Kennbild (das ganze Bild ohne die Markerleiste, ``BILD_OHNE_STREIFEN`` hintereinander) mit ``felder``
    Textfeldern: in der Kennleiste je Feld seine Kennfarbe, dann grau; unterhalb der Markerleiste je Feld ``kern``
    Pixel in seiner Kennfarbe hintereinander am Anfang, sonst schwarz."""
    (_, _, b1, h1), (_, _, b2, h2) = BILD_OHNE_STREIFEN
    leiste = bytearray(bytes(LEGENDE_LEER) * (b1 * h1))
    for nr in range(felder):
        for y in range(h1):
            for x in range(nr * 12, nr * 12 + 12):
                leiste[(y * b1 + x) * 3:(y * b1 + x) * 3 + 3] = bytes(KENNFARBEN[nr])
    unten = b"".join(bytes(KENNFARBEN[nr]) * kern for nr in range(felder))
    return bytes(leiste) + unten + bytes(b2 * h2 * 3 - len(unten))


_KENNBILD: dict[str, bytes] = {}


def _kennbereich(flaeche: tuple[int, int, int, int]) -> bytes:
    """Der Bereich ``flaeche`` (einer aus ``BILD_OHNE_STREIFEN``) von ``kennbild()``; einmal berechnet."""
    if "ganz" not in _KENNBILD:
        _KENNBILD["ganz"] = kennbild()
    erster = BILD_OHNE_STREIFEN[0][2] * BILD_OHNE_STREIFEN[0][3] * 3
    return _KENNBILD["ganz"][:erster] if flaeche == BILD_OHNE_STREIFEN[0] else _KENNBILD["ganz"][erster:]


def skill_stil(html: str) -> str | None:
    """Der Stil des Skills, wie das Lade-Skript ihn einsetzt: das Datenattribut an #szene dekodiert (Base64, UTF-8);
    ``None``, wenn die Seite keins traegt."""
    treffer = _SKILL_STIL_IM_HTML.findall(html)
    if not treffer:
        return None
    (wert,) = treffer
    return base64.b64decode(wert, validate=True).decode("utf-8")


# --- HyperFrames schreibt beim Rendern die <style>-Bloecke im Kopf um (Befund der Abnahme, Weg A) -------------------

# Die vier Bloecke, die HyperFrames selbst einfuegt (Attribute wie im Befund; der Inhalt ist hier nur ein Platzhalter)
HF_ATTRIBUTE = ("data-hyperframes-text-rendering", "data-hyperframes-deterministic-fonts",
                "data-hf-hidden-clip-contents", "data-hf-first-paint")
_HF_INHALT = {"data-hyperframes-text-rendering": "body { text-rendering: geometricPrecision; }",
              "data-hyperframes-deterministic-fonts": "* { font-synthesis: none; }",
              "data-hf-hidden-clip-contents": ".clip[hidden] * { visibility: hidden; }",
              "data-hf-first-paint": "html { background: transparent; }"}
_STIL_BLOCK = re.compile(r"<style([^>]*)>(.*?)</style>", re.S)
_STIL_ANFANG = re.compile(r"<style\b[^>]*>")
_ID_ATTRIBUT = re.compile(r"""\s+id\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""")


def wie_hyperframes(html: str) -> str:
    """Stellt nach, was HyperFrames beim Rendern mit dem Kopf der Seite macht: jedes ``<style>`` verliert seine
    ``id``, alle ``<style>`` im Kopf werden zu einem zusammengelegt, und die vier eigenen Bloecke (``HF_ATTRIBUTE``)
    kommen dazu. Der Rest der Seite (``#szene``, Skripte) bleibt Byte fuer Byte."""
    html = _STIL_ANFANG.sub(lambda m: _ID_ATTRIBUT.sub("", m.group(0)), html)
    ende = html.index("</head>")
    kopf, rest = html[:ende], html[ende:]
    texte = [inhalt for _, inhalt in _STIL_BLOCK.findall(kopf)]
    kopf = _STIL_BLOCK.sub("", kopf)
    eigene = "".join(f"<style {name}>{_HF_INHALT[name]}</style>\n" for name in HF_ATTRIBUTE)
    return kopf + "<style>" + "\n".join(texte) + "</style>\n" + eigene + rest


class RendererAttrappe:
    """Renderer fuer Probe-Tests: schreibt leere Dateien, startet nichts und liefert die Markerleiste und die Bereiche
    des Rahmens aus Tabellen. Jeder Render ist ``mit`` (der Render mit dem Skill), ``ohne`` (der Vergleichsrender ohne
    Skill, B), ``marke`` (Render A, die Marke allein) oder ein Messbild der Sichtbarkeit: ``kenn`` und ``grund`` (mit
    dem Skill), ``kenn_ohne`` und ``grund_ohne`` (ohne Stilblatt), erkannt am ``MESSBILD_ATTRIBUT``. Die Probe rendert
    je Folie zuerst ``mit``, dann, wenn faellig, ``ohne`` und ``marke``: Ein Render ist ``mit``, wenn sein HTML den
    Stil eines Skills traegt (``STILBLATT_ATTRIBUT="ja"``) oder wenn er der erste einer Folie ist (der Render davor
    galt einer anderen Folie, oder es ist der erste ueberhaupt; so auch bei einem Skill mit leerem Stilblatt, dessen
    Seite keinen Stil traegt). Sonst ist er ``ohne``, wenn der Render ``mit`` dieser Folie einen Stil trug und noch
    kein ``ohne`` kam, und sonst ``marke``. Er kennt die Folie am ``FOLIE_ATTRIBUT`` an ``#szene``.

    Das ganze Bild (``BILD_OHNE_STREIFEN``) ist in den normalen Renders ``RAHMEN_WERT`` (wie die Rahmen), im
    Kennbild ``kennbild()`` (ein Textfeld), im Grundbild ``GRUND_WERT``: ohne Tabelle ist jedes Feld ganz sichtbar.

    Jede Tabelle nimmt als Folie entweder den Schluessel der Folie (nur diese Folie) oder den Namen der Vorlage (alle
    ihre Folien, auch die volle):

    - ``pixel``: Farbe des Quadrats ``ueberlauf`` je Folie im Render ``mit`` (wie in Task 7).
    - ``befunde``: je ``(folie, art)`` die Namen der Quadrate, die Magenta sind.
    - ``ohne_lauf``: ``(folie, art)``, in denen das Quadrat ``lief`` nicht gruen ist.
    - ``rahmen_anders``: Folien, deren Rahmen-Bereiche im Render ``mit`` abweichen.
    - ``bereich_ersatz``: je ``(folie, art)`` oder ``(folie, art, (x, y, breite, hoehe))`` ein Wert, den
      ``bereich`` statt der Bytes zurueckgibt.
    - ``fehler_bei``: Folie, deren Render ``RenderFehler("x")`` wirft.
    - ``ausnahme``: ``(methode, folie, ausnahme[, art])``: wirft sie dort, nachdem die Datei steht.

    ``aufrufe`` und ``bauordner`` nennen die Folie immer mit Layout."""

    def __init__(self, pixel: dict[str, tuple[int, int, int]] | None = None, fehler_bei: str | None = None,
                 ausnahme: tuple[Any, ...] | None = None, *,
                 befunde: dict[tuple[str, str], set[str]] | None = None,
                 ohne_lauf: set[tuple[str, str]] | None = None, rahmen_anders: set[str] | None = None,
                 bereich_ersatz: dict[tuple[Any, ...], Any] | None = None) -> None:
        self.pixel_tabelle = pixel or {}
        self.fehler_bei = fehler_bei
        self.ausnahme = ausnahme
        self.befunde = befunde or {}
        self.ohne_lauf = ohne_lauf or set()
        self.rahmen_anders = rahmen_anders or set()
        self.bereich_ersatz = bereich_ersatz or {}
        self.aufrufe: list[tuple[Any, ...]] = []
        self.bauordner: dict[tuple[str, str], dict[str, Any]] = {}
        self._vorlage = ""
        self._folie = ""
        self._art = ""
        self._mit_block: dict[str, bool] = {}
        self._ohne_da: set[str] = set()
        self._letzte_folie: str | None = None

    def _namen(self) -> tuple[str, str]:
        return self._folie, self._vorlage

    def _vielleicht_werfen(self, methode: str) -> None:
        if self.ausnahme is None or self.ausnahme[0] != methode or self.ausnahme[1] not in self._namen():
            return
        if len(self.ausnahme) > 3 and self.ausnahme[3] != self._art:
            return
        raise self.ausnahme[2]

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None:
        html = html_datei.read_text(encoding="utf-8")
        treffer = _FOLIE_IM_HTML.search(html)
        self._folie = treffer.group(1)
        self._vorlage = PROBE_FOLIEN_ART[self._folie][0]
        mit_stil = treffer.group(3) == "ja"
        if mit_stil != (skill_stil(html) is not None):
            raise AssertionError("STILBLATT_ATTRIBUT passt nicht zum Stil des Skills im HTML")
        erste = self._folie != self._letzte_folie
        self._letzte_folie = self._folie
        if treffer.group(2) is not None:
            self._art = treffer.group(2) + ("" if mit_stil else "_ohne")
        elif mit_stil or erste:
            self._art = "mit"
            self._mit_block[self._folie] = mit_stil
            self._ohne_da.discard(self._folie)
        elif self._mit_block.get(self._folie, False) and self._folie not in self._ohne_da:
            self._art = "ohne"
            self._ohne_da.add(self._folie)
        else:
            self._art = "marke"
        ordner = html_datei.parent
        with wave.open(str(ordner / "ton.wav"), "rb") as ton:
            ton_werte = (ton.getnchannels(), ton.getsampwidth(), ton.getframerate(), ton.getnframes())
        self.bauordner[(self._folie, self._art)] = {
            "ordner": ordner, "html_name": html_datei.name, "html": html, "ton": ton_werte,
            "schriften": sorted(p.name for p in (ordner / "schriften").iterdir()),
            "ziel_im_ordner": ziel_mp4.parent == ordner,
        }
        self.aufrufe.append(("rendern", self._folie, self._art))
        if self.fehler_bei in self._namen():
            raise RenderFehler("x")
        ziel_mp4.write_bytes(b"")
        self._vielleicht_werfen("rendern")

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None:
        assert mp4.is_file()
        self.aufrufe.append(("standbild", self._folie, self._art, sekunde, Path(ziel_png)))
        ziel_png.write_bytes(b"")
        self._vielleicht_werfen("standbild")

    def _pixel_wert(self) -> tuple[int, int, int] | None:
        for name in self._namen():
            if name in self.pixel_tabelle:
                return self.pixel_tabelle[name]
        return None

    def _streifen(self) -> bytes:
        x0, y0, breite, hoehe = MARKER_STREIFEN
        farben = {name: UNAUFFAELLIG for name in MARKER}
        lief_fehlt = any((name, self._art) in self.ohne_lauf for name in self._namen())
        farben["lief"] = UNAUFFAELLIG if lief_fehlt else GRUEN
        wert = self._pixel_wert()
        if self._art == "mit" and wert is not None:
            farben["ueberlauf"] = wert
        for name in self._namen():
            for befund in self.befunde.get((name, self._art), set()):
                farben[befund] = MAGENTA
        daten = bytearray()
        for y in range(y0, y0 + hoehe):
            for x in range(x0, x0 + breite):
                farbe = UNAUFFAELLIG
                for name, (mx, my) in MARKER.items():
                    if abs(x - mx) < 12 and abs(y - my) < 12:
                        farbe = farben[name]
                daten += bytes(farbe)
        return bytes(daten)

    def bereich(self, mp4: Path, sekunde: float, x: int, y: int, breite: int, hoehe: int) -> bytes:
        assert mp4.is_file()
        self.aufrufe.append(("bereich", self._folie, self._art, sekunde, (x, y, breite, hoehe)))
        self._vielleicht_werfen("bereich")
        for name in self._namen():
            for schluessel in ((name, self._art, (x, y, breite, hoehe)), (name, self._art)):
                if schluessel in self.bereich_ersatz:
                    return self.bereich_ersatz[schluessel]
        if (x, y, breite, hoehe) == MARKER_STREIFEN:
            return self._streifen()
        if (x, y, breite, hoehe) in BILD_OHNE_STREIFEN and self._art.startswith("kenn"):
            return _kennbereich((x, y, breite, hoehe))
        if (x, y, breite, hoehe) in BILD_OHNE_STREIFEN and self._art.startswith("grund"):
            return bytes([GRUND_WERT]) * (breite * hoehe * 3)
        anders = self._art == "mit" and any(name in self.rahmen_anders for name in self._namen())
        wert = RAHMEN_WERT + (10 if anders else 0)
        return bytes([wert]) * (breite * hoehe * 3)

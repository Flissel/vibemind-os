"""Testhilfe (kein Test): Kopien des Muster-Skills in einer Ablage unter ``tmp_path`` und ein Renderer ohne Kindprozess.

Nur fuer Tests; kein Produktmodul importiert diese Datei. Sie darf den Stand ``freigegeben`` und ein bestandenes
Ergebnis der Bildpruefung (``<Ablage>/bildpruefung/<name>/ergebnis.json``) schreiben, weil Tests nutzbare Skills
brauchen, aber nur in Ablagen, die ein Test in ``tmp_path`` anlegt.
"""
from __future__ import annotations

import json
import re
import wave
from pathlib import Path
from typing import Any

from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.ablage import bildpruefung_ordner, skills_ordner
from spaces.video.regie.skills.bildpruefung import (MARKER, MARKER_STREIFEN, PRUEF_VERSION, marke_summe,
                                                    pruefstand, werkbank_summe)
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


# Die Marken, fuer die Tests der Tasks 5 bis 7 Skills zuordnen; fuer sie schreibt ``skill_kopieren`` ohne weitere
# Angabe ein bestandenes Ergebnis. Ein Test, der die Sperre je Marke prueft, nennt seine Marken selbst.
PRUEF_MARKEN = ("allgemein", "firma-a", "firma-b", "firma-c", "musterfirma")


def bild_bestanden(ordner: Path, wurzel: Path | None = None, *, mandanten: tuple[str, ...] = PRUEF_MARKEN) -> Path:
    """Schreibt je Marke in ``mandanten`` ``<wurzel>/bildpruefung/<name>/<mandant>/ergebnis.json`` fuer den Skill in
    ``ordner``: bestanden, mit der Pruefsumme des jetzigen Inhalts, dem heutigen Pruefstand und ``womit.marke`` wie
    eine Probe ohne Werte der Marke (``marke_summe(None, skill)``). Ohne ``wurzel`` ist es die Ablage, in der
    ``ordner`` liegt (``<wurzel>/skills/<name>``). In den Skill-Ordner wird nichts geschrieben. Gibt die Datei der
    ersten Marke zurueck."""
    ordner = Path(ordner)
    wurzel = ordner.parent.parent if wurzel is None else Path(wurzel)
    try:
        marke = marke_summe(None, skill_laden(ordner))
    except SkillFehler:
        marke = "0" * 64                    # ein Skill, der nicht laedt, wird ohnehin nie zugeordnet
    womit = {**pruefstand(), "werkbank": werkbank_summe(), "marke": marke}
    dateien = []
    for mandant in mandanten:
        ziel = bildpruefung_ordner(wurzel) / ordner.name / mandant
        ziel.mkdir(parents=True, exist_ok=True)
        datei = ziel / "ergebnis.json"
        _json_schreiben(datei, {"skill": ordner.name, "mandant": mandant, "version": PRUEF_VERSION,
                                "pruefsumme": pruefsumme_der_dateien(ordner), "womit": womit,
                                "bestanden": True, "folien": {}, "fehler": [], "hinweise": [], "vorbestehend": []})
        dateien.append(datei)
    return dateien[0]


def skill_kopieren(ablage: Path, name: str, *, mandant: str = "allgemein", stand: str = "entwurf",
                   art: str | None = None, akzent: str | None = None, grund: str | None = None,
                   bild: bool = True, bild_fuer: tuple[str, ...] = PRUEF_MARKEN) -> Path:
    """Kopiert die vier Dateien von ``MUSTER_SKILL`` nach ``<ablage>/skills/<name>/`` und passt an: ``name`` im Kopf
    von ``SKILL.md``; ``mandant`` und ``stand`` in ``herkunft.json``; ``art`` (``fuehrt_zu.art``), ``akzent`` und
    ``grund`` (``aussehen.akzent`` und ``aussehen.grund``) in ``stil.json``, wenn angegeben. Mit ``bild`` zuletzt ein
    bestandenes Ergebnis der Bildpruefung mit der Pruefsumme der Kopie je Marke in ``bild_fuer`` unter
    ``<ablage>/bildpruefung/<name>/<mandant>/`` (``bild_bestanden``). Gibt den Ordner des Skills zurueck."""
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
    _json_schreiben(ziel / "stil.json", stil)

    herkunft = _json_lesen(MUSTER_SKILL / "herkunft.json")
    herkunft["mandant"] = mandant
    herkunft["stand"] = stand
    _json_schreiben(ziel / "herkunft.json", herkunft)

    stilblatt = (MUSTER_SKILL / "stilblatt.css").read_text(encoding="utf-8-sig")
    (ziel / "stilblatt.css").write_text(stilblatt, encoding="utf-8", newline="\n")
    if bild:
        bild_bestanden(ziel, Path(ablage), mandanten=bild_fuer)
    return ziel


# --- Renderer ohne Kindprozess ------------------------------------------------------------------

UNAUFFAELLIG = (13, 17, 23)
MAGENTA = (255, 0, 255)
GRUEN = (0, 255, 0)
RAHMEN_WERT = 50              # jedes Byte eines Rahmen-Bereichs; "anders" ist RAHMEN_WERT + 10 (ueber der Toleranz)
_VORLAGE_IM_HTML = re.compile(r'class="clip schritt v0 t-([a-z]+)"')
_SKILL_IM_HTML = "/* skill: "


class RendererAttrappe:
    """Renderer fuer Probe-Tests: schreibt leere Dateien, startet nichts und liefert die Markerleiste und die Bereiche
    des Rahmens aus Tabellen. Jeder Render ist ``mit`` (das HTML traegt den Block eines Skills, auch einen leeren) oder
    ``ohne`` (der Vergleichsrender ohne Skill).

    - ``pixel``: Farbe des Quadrats ``ueberlauf`` je Vorlage im Render ``mit`` (wie in Task 7).
    - ``befunde``: je ``(vorlage, art)`` die Namen der Quadrate, die Magenta sind.
    - ``ohne_lauf``: ``(vorlage, art)``, in denen das Quadrat ``lief`` nicht gruen ist.
    - ``rahmen_anders``: Vorlagen, deren Rahmen-Bereiche im Render ``mit`` abweichen.
    - ``bereich_ersatz``: je ``(vorlage, art)`` oder ``(vorlage, art, (x, y, breite, hoehe))`` ein Wert, den
      ``bereich`` statt der Bytes zurueckgibt.
    - ``fehler_bei``: Vorlage, deren Render ``RenderFehler("x")`` wirft.
    - ``ausnahme``: ``(methode, vorlage, ausnahme[, art])``: wirft sie dort, nachdem die Datei steht."""

    def __init__(self, pixel: dict[str, tuple[int, int, int]] | None = None, fehler_bei: str | None = None,
                 ausnahme: tuple[Any, ...] | None = None, *,
                 befunde: dict[tuple[str, str], set[str]] | None = None,
                 ohne_lauf: set[tuple[str, str]] | None = None, rahmen_anders: set[str] | None = None,
                 bereich_ersatz: dict[tuple[str, str], Any] | None = None) -> None:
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
        self._art = ""

    def _vielleicht_werfen(self, methode: str) -> None:
        if self.ausnahme is None or tuple(self.ausnahme[:2]) != (methode, self._vorlage):
            return
        if len(self.ausnahme) > 3 and self.ausnahme[3] != self._art:
            return
        raise self.ausnahme[2]

    def rendern(self, html_datei: Path, ziel_mp4: Path) -> None:
        html = html_datei.read_text(encoding="utf-8")
        self._vorlage = _VORLAGE_IM_HTML.search(html).group(1)
        self._art = "mit" if _SKILL_IM_HTML in html else "ohne"
        ordner = html_datei.parent
        with wave.open(str(ordner / "ton.wav"), "rb") as ton:
            ton_werte = (ton.getnchannels(), ton.getsampwidth(), ton.getframerate(), ton.getnframes())
        self.bauordner[(self._vorlage, self._art)] = {
            "ordner": ordner, "html_name": html_datei.name, "html": html, "ton": ton_werte,
            "schriften": sorted(p.name for p in (ordner / "schriften").iterdir()),
            "ziel_im_ordner": ziel_mp4.parent == ordner,
        }
        self.aufrufe.append(("rendern", self._vorlage, self._art))
        if self._vorlage == self.fehler_bei:
            raise RenderFehler("x")
        ziel_mp4.write_bytes(b"")
        self._vielleicht_werfen("rendern")

    def standbild(self, mp4: Path, sekunde: float, ziel_png: Path) -> None:
        assert mp4.is_file()
        self.aufrufe.append(("standbild", self._vorlage, self._art, sekunde, Path(ziel_png)))
        ziel_png.write_bytes(b"")
        self._vielleicht_werfen("standbild")

    def pixel(self, mp4: Path, sekunde: float, x: int, y: int) -> tuple[int, int, int]:
        assert mp4.is_file()
        self.aufrufe.append(("pixel", self._vorlage, self._art, sekunde, (x, y)))
        return self.pixel_tabelle.get(self._vorlage, UNAUFFAELLIG)

    def _streifen(self) -> bytes:
        x0, y0, breite, hoehe = MARKER_STREIFEN
        farben = {name: UNAUFFAELLIG for name in MARKER}
        farben["lief"] = UNAUFFAELLIG if (self._vorlage, self._art) in self.ohne_lauf else GRUEN
        if self._art == "mit" and self._vorlage in self.pixel_tabelle:
            farben["ueberlauf"] = self.pixel_tabelle[self._vorlage]
        for name in self.befunde.get((self._vorlage, self._art), set()):
            farben[name] = MAGENTA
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
        self.aufrufe.append(("bereich", self._vorlage, self._art, sekunde, (x, y, breite, hoehe)))
        self._vielleicht_werfen("bereich")
        for schluessel in ((self._vorlage, self._art, (x, y, breite, hoehe)), (self._vorlage, self._art)):
            if schluessel in self.bereich_ersatz:
                return self.bereich_ersatz[schluessel]
        if (x, y, breite, hoehe) == MARKER_STREIFEN:
            return self._streifen()
        wert = RAHMEN_WERT + (10 if self._art == "mit" and self._vorlage in self.rahmen_anders else 0)
        return bytes([wert]) * (breite * hoehe * 3)

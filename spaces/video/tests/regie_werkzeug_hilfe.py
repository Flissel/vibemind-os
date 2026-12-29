"""Testhilfe (kein Test): ein Lauf der Video-Regie in einem Arbeitsordner unter ``tmp_path``, auf Wunsch vorbereitet,
Konzept, Gliederung und Szenen, wie das Modell sie abgibt, Bauteile, die nichts sprechen und nichts rendern, und was die
Tests zum Ablauf und die Abnahmen teilen: Fixtures, beide Rollen und die Befehle.

Nur fuer Tests; kein Produktmodul importiert diese Datei.
"""
from __future__ import annotations

import copy
import dataclasses
import io
import json
import random
import shutil
import sys
import wave
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image, ImageDraw

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_stimme import ZIEL_RATE, Gesprochen, Tageszaehler
from spaces.video.regie.skills import quellen_befehl
from spaces.video.regie.skills.ablage import ABLAGE_VAR
from spaces.video.regie.skills.fachquelle import lesen
from spaces.video.regie.skills.quellenregister import eintragen
from spaces.video.regie.werkzeuge import server, sitzung, trocken
from spaces.video.regie.werkzeuge.ablauf import Sitzung, fahren, main
from spaces.video.regie.werkzeuge.bauteile import Bauteile, stille_sprechen
from spaces.video.regie.werkzeuge.bildbau import KARTE_S, Ebene
from spaces.video.regie.werkzeuge.befund import befund_abgeben
from spaces.video.regie.werkzeuge.bildpaar import Paarplan
from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, Abgelehnt, Auftragsdaten, Lauf
from spaces.video.regie.werkzeuge.medien import Quellen
from spaces.video.regie.werkzeuge.person import Personen
from spaces.video.regie.werkzeuge.quellenblatt import QUELLENBLATT
from spaces.video.regie.werkzeuge.sichtpruefung import Augen, PruefungFehlt
from spaces.video.regie.werkzeuge.texte import (SZENEN_JE_ABGABE, aussagen_abgeben, konzept_abgeben,
                                                szenen_abgeben)
from spaces.video.regie.werkzeuge.vorgaben import Bausteine, vorbereiten, vorgaben

MANDANT = "firma-a"
AUFTRAG: dict[str, Any] = {"thema": "Wie eine Übergabe gelingt", "zielgruppe": "Teams im Schichtbetrieb",
                           "minuten": 3}


def lauf_anlegen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **auftragsdaten: Any) -> Lauf:
    """Ein frischer Lauf unter ``tmp_path/arbeit``; ``VIDEO_REGIE_ARBEIT`` zeigt danach dorthin. Ohne
    ``konzept_pfad`` traegt er den Auftrag ``AUFTRAG``, jede Angabe laesst sich ueberschreiben."""
    wurzel = tmp_path / "arbeit"
    wurzel.mkdir(exist_ok=True)
    monkeypatch.setenv(ARBEIT_VAR, str(wurzel))
    vorgabe = {} if auftragsdaten.get("konzept_pfad") is not None else AUFTRAG
    return Lauf.anlegen(Auftragsdaten(**({"mandant": MANDANT} | vorgabe | auftragsdaten)))


# --- vorbereiteter Lauf ----------------------------------------------------------------------

MARKE = {"akzent": "#1F6FEB", "schrift_anzeige": "manrope", "schrift_text": "manrope", "logo": "", "grund_art": "hell"}
BELEG = {"aussage": "Wir liefern 12 Schichten.", "quelle": "Marke.md"}
UMGEBUNG = ("VIDEO_SKILL_ABLAGE", "WERKBANK_FIGUR", "WERKBANK_ERKLAER", "WERKBANK_STIMME", "TON_ELEVENLABS_STIMMEN",
            "TON_STIMMEN_ORDNER", "MARKETING_BILD_URL", "MARKETING_BILD_KEY", "MARKETING_STIL_ABLAGE",
            "WERKBANK_ROWBOAT_QUELLEN", "WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN", "WERKBANK_LIPPEN_URL",
            "WERKBANK_LIPPEN_MAX_S")


def _marken_ordner(tmp_path: Path) -> Path:
    return tmp_path / "rowboat" / "knowledge" / "companys"


def umgebung_leeren(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nichts vom Rechner: keine Ablage, keine Bild- und Code-Ordner, die Rowboat-Ablage unter ``tmp_path``."""
    for name in UMGEBUNG:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(_marken_ordner(tmp_path)))


def lauf_vorbereiten(lauf: Lauf, dokumente: dict[str, str] | None = None) -> Lauf:
    """``vorbereiten`` mit Attrappen: kein Setup, Werte ``MARKE``, Material aus ``dokumente`` (Name: Text)."""
    texte = {"Marke.md": "Wir liefern 12 Schichten."} if dokumente is None else dokumente
    kontext = Kontext([Dokument(name, text, "marke") for name, text in texte.items()], ["1 Datei nicht gelesen"])

    def keine_probe(*_: Any) -> str | None:
        raise AssertionError("In diesem Test gehört keine Bildprüfung zum Lauf.")

    vorbereiten(lauf, Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(MARKE),
                                kontext=lambda *_, **__: kontext, probe=keine_probe))
    return lauf


# --- Lauf mit Fachquellen ----------------------------------------------------------------------

QUELLE_1, QUELLE_2 = "Fachquellen/leitfaden-1.md", "Fachquellen/leitfaden-2.md"
QUELLTEXTE = {
    QUELLE_1: "# Kapitel 1 Übergabe\n\nEine Übergabe dauert höchstens 15 Minuten. Der Schicht-\nplan liegt vor Beginn "
              "aus.\n\n## Abschnitt 1.2\n\nDer Abstand beträgt 0,5 cm an jeder Kante.\n",
    QUELLE_2: "# Kapitel 2 Planung\n\nDer Betrieb plant 12 Schichten je Woche.\n"}
QUELLEN_KOPF = {"titel": "Leitfaden Beispiel 2024", "herausgeber": "Muster GmbH", "jahr": "2024", "kennung": "MU-1",
                "adresse": "", "abgerufen_am": "2026-12-28", "umfang": "volltext"}


def quelle_schreiben(tmp_path: Path, name: str, text: str, mandant: str = MANDANT) -> None:
    """Die Datei ``name`` der Marke mit Kopf anlegen oder ersetzen; ein frueherer Eintrag gilt danach nicht mehr."""
    datei = _marken_ordner(tmp_path) / mandant / name
    datei.parent.mkdir(parents=True, exist_ok=True)
    kopf = "".join(f"{feld}: {wert}\n" for feld, wert in QUELLEN_KOPF.items())
    datei.write_bytes(f"---\n{kopf}---\n{text}".encode())


def quelle_eintragen(name: str, mandant: str = MANDANT) -> None:
    """Die Datei in ihrer jetzigen Fassung als geprueft eintragen, wie es der Betreiber mit seinem Befehl tut."""
    eintragen(mandant, name, "Muster Prüfer", heute=date(2026, 12, 28), erwartet=lesen(mandant, name).pruefsumme)


def fachlauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quellen: dict[str, str] | None = None,
             **auftragsdaten: Any) -> Lauf:
    """Ein vorbereiteter Lauf mit Fachquellen (Name: Text, ohne Angabe ``QUELLTEXTE``), alle eingetragen. Ablage und
    Markenordner liegen danach unter ``tmp_path``, auch in der Umgebung."""
    texte = QUELLTEXTE if quellen is None else quellen
    ablage = tmp_path / "ablage"
    ablage.mkdir(exist_ok=True)
    monkeypatch.setenv(ABLAGE_VAR, str(ablage))
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(_marken_ordner(tmp_path)))
    mandant = auftragsdaten.get("mandant", MANDANT)
    for name, text in texte.items():
        quelle_schreiben(tmp_path, name, text, mandant)
        quelle_eintragen(name, mandant)
    return lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, **({"fachquellen": tuple(texte)} | auftragsdaten)))


LUECKE = {"aussage": "Zur Übergabe am Wochenende sagen die Quellen nichts.", "quelle": "", "fundstelle": "",
          "wortlaut": "", "art": "luecke"}


def liste_text(**felder: Any) -> dict[str, Any]:
    """Eine gueltige Aussagenliste zu ``QUELLTEXTE``, wie das Modell sie abgibt; das Programm zaehlt sie von 1 bis 4."""
    def aussage(text: str, quelle: str, fundstelle: str, wortlaut: str, art: str = "direkt") -> dict[str, str]:
        return {"aussage": text, "quelle": quelle, "fundstelle": fundstelle, "wortlaut": wortlaut, "art": art}

    dauer, plan = "Eine Übergabe dauert höchstens 15 Minuten.", "Der Betrieb plant 12 Schichten je Woche."
    return {"lernziele": ["Ablauf einer Übergabe kennen"], "aussagen": [
        aussage(dauer, QUELLE_1, "Kapitel 1", dauer), aussage(plan, QUELLE_2, "Kapitel 2", plan),
        aussage("Wer pünktlich übergibt, hat mehr Ruhe.", QUELLE_1, "Kapitel 1",
                "Der Schichtplan liegt vor Beginn aus.", "uebertrag"), dict(LUECKE)]} | felder


def belege_aus_liste(lauf: Lauf, szene: dict[str, Any]) -> dict[str, Any]:
    """Die Szene, wie die Regie sie in ``lauf`` abgibt: Mit Fachquellen nennt ein Beleg nur ``nr``, hier die Aussage
    mit den 12 Schichten aus ``liste_text``."""
    return szene | {"belege": [{"nr": 2}]} if lauf.daten.fachquellen and szene["belege"] else szene


# --- Bildfilm ------------------------------------------------------------------------------------


def malen(ziel: Path, breite: int, hoehe: int, farbe: tuple[int, int, int] = (90, 120, 150)) -> None:
    """Ein Bild in ``farbe`` mit einem hellen und einem dunklen Feld: Ein einfarbiges legt ``bild_zurichten`` nicht
    ab. Die Endung von ``ziel`` bestimmt das Format."""
    bild = Image.new("RGB", (breite, hoehe), farbe)
    stift = ImageDraw.Draw(bild)
    stift.rectangle((0, 0, breite // 4, hoehe // 2), fill=(245, 245, 245))
    stift.rectangle((breite * 3 // 4, hoehe // 2, breite, hoehe), fill=(10, 10, 10))
    bild.save(ziel)


def bestand_ordner(tmp_path: Path, namen: tuple[str, ...] = ("werkbank-weit", "werkbank-nah", "regal")) -> Path:
    """Ein gueltiger Bestand unter ``tmp_path/bestand``: je Name ein Bild 1920x1080 in eigener Farbe und die Liste."""
    ordner = tmp_path / "bestand"
    ordner.mkdir(exist_ok=True)
    for i, name in enumerate(namen):
        malen(ordner / f"{name}.jpg", 1920, 1080, farbe=(60 + 70 * i % 180, 130, 200 - 50 * i % 180))
    bilder = [{"name": name, "datei": f"{name}.jpg", "zeigt": f"Ansicht {name} in einer hellen Werkstatt."}
              for name in namen]
    (ordner / "bestand.json").write_text(json.dumps({"version": 1, "bilder": bilder}, ensure_ascii=False),
                                         encoding="utf-8")
    return ordner


def bildlauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch | None = None, **felder: Any) -> Lauf:
    """Ein vorbereiteter Bildfilm, ohne eigenen ``bestand`` mit dem aus ``bestand_ordner``.

    Mit ``monkeypatch`` zeigt ``VIDEO_REGIE_ARBEIT`` danach auf den Arbeitsordner (noetig fuer ``Lauf.laden`` und die
    Befehle), und die uebrige Umgebung ist die des Tests. Ohne gilt nur hier eine leere Umgebung, danach die alte."""
    if monkeypatch is None:
        with pytest.MonkeyPatch.context() as eigen:
            umgebung_leeren(tmp_path, eigen)
            return bildlauf(tmp_path, eigen, **felder)
    if "bestand" not in felder:
        felder["bestand"] = str(bestand_ordner(tmp_path))
    return lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, machart="bild", **felder))


# --- Texte, wie das Modell sie abgibt ----------------------------------------------------------

_FOLIEN: dict[str, dict[str, Any]] = {
    "titel": {"zeile": "Die Übergabe", "unterzeile": "kurz und klar"},
    "stichpunkte": {"ueberschrift": "Ablauf", "punkte": ["Schreiben", "Lesen"]},
    "zahl": {"zahl": "12", "einheit": "Schichten", "erklaerung": "laufen im Betrieb"},
    "zitat": {"zitat": "Was fehlt mir heute?", "von": "die Frühschicht"},
    "vergleich": {"links": {"titel": "Ohne", "punkte": ["Rückfragen"]}, "rechts": {"titel": "Mit", "punkte": ["Ruhe"]}},
    "agenda": {"punkte": ["Schreiben", "Lesen", "Fragen"], "aktiv": 1},
}
_FOLGEN = (["titel", "stichpunkte"], ["zahl", "vergleich"], ["zitat", "titel"])


def sprechtext(woerter: int) -> str:
    """Vier Saetze mit zusammen ``woerter`` Woertern, ohne Zahl."""
    je = [woerter // 4 + (1 if i < woerter % 4 else 0) for i in range(4)]
    return " ".join("Und" + " so" * (n - 1) + "." for n in je)


def szene_text(nr: int, folien: list[str] | None = None, *, woerter: int = 60, **felder: Any) -> dict[str, Any]:
    """Eine gueltige Szene; ohne ``folien`` wechselt die Folge mit der Nummer. Die Zahl 12 traegt ``BELEG``."""
    folge = _FOLGEN[(nr - 1) % len(_FOLGEN)] if folien is None else folien
    schritte = [{"vorlage": v, "ab_satz": i} | copy.deepcopy(_FOLIEN[v]) for i, v in enumerate(folge)]
    mit_zahl = "zahl" in folge
    return {"nr": nr, "sprechtext": sprechtext(woerter), "bildart": "slide", "bild": {"schritte": schritte},
            "uebergang": "schnitt", "belege": [dict(BELEG)] if mit_zahl else [], "ohne_sachaussage": not mit_zahl,
            "aendert_text": True} | felder


def szene_fuer(platz: dict[str, Any], **felder: Any) -> dict[str, Any]:
    """Eine Szene, die genau auf ``platz`` im Bauplan passt."""
    mitte = (platz["woerter"]["min"] + platz["woerter"]["max"]) // 2
    return szene_text(platz["nr"], platz["folien"], woerter=mitte, bildart=platz["bildart"],
                      uebergang=platz["uebergang"]) | felder


def einschub(ab_satz: int, art: str = "bild", /, **felder: Any) -> dict[str, Any]:
    """Ein gueltiger Einschub; das Motiv haengt an Satz und Art, ``felder`` ueberschreiben."""
    eigen = {"bild": {"motiv": f"two colleagues at a workbench, view {ab_satz}"},
             "clip": {"motiv": f"hands sorting tools, view {ab_satz}", "bewegung": "the hands move slowly"},
             "figur": {}}
    return {"ab_satz": ab_satz, "art": art, "schlagwort": "In Ruhe übergeben"} | eigen[art] | felder


def mit_mischung(szene: dict[str, Any], *einschuebe: dict[str, Any]) -> dict[str, Any]:
    """Die Szene mit gueltigen Einschueben, ohne Angabe zwei Bilder mit eigenen Motiven."""
    motiv = f"an empty workshop in morning light, scene {szene['nr']}"
    return szene | {"mischung": list(einschuebe) or [einschub(0, motiv=motiv), einschub(2, motiv=f"{motiv}, close")]}


def konzept_text(bildarten: list[str] | None = None, **felder: Any) -> dict[str, Any]:
    """Ein Konzept, wie die Regie es abgibt: ohne Zielgruppe, Minuten und Auftrag. Eine Szene je Bildart."""
    arten = ["slide"] * 8 if bildarten is None else bildarten
    return {"thema": "Eine Übergabe, die hält", "hook": "Was fehlt mir heute?",
            "kernaussage": "Eine Übergabe braucht feste Punkte.", "abschluss": "Morgen anfangen.",
            "stufen": [{"name": "Einstieg", "szenen": [{"kurz": f"Gedanke {'abcdefghijklmno'[i]}", "bildart": art}
                                                       for i, art in enumerate(arten)]}]} | felder


def gliederung_text(bildarten: list[str] | None = None, **felder: Any) -> dict[str, Any]:
    """Eine Gliederung, wie die Regie sie abgibt, eine Szene je Bildart."""
    konzept = konzept_text(bildarten)
    stufen = [{"name": stufe["name"], "szenen": [szene | {"quellen": ["auftrag"]} for szene in stufe["szenen"]]}
              for stufe in konzept["stufen"]]
    return {"titel": "Die Übergabe", "hook": konzept["hook"], "stufen": stufen, "fehlt": []} | felder


def konzept_bild(szenen: int = 6, **felder: Any) -> dict[str, Any]:
    """Ein Konzept fuer den Bildfilm, wie die Regie es abgibt: Die Szenen nennen keine Bildart."""
    konzept = konzept_text(["bild"] * szenen)
    for stufe in konzept["stufen"]:
        stufe["szenen"] = [{"kurz": szene["kurz"]} for szene in stufe["szenen"]]
    return konzept | felder


def szene_bild(nr: int, bild: str | None = None, einblendung: dict[str, Any] | None = None, *, woerter: int = 60,
               motiv_text: str | None = None, bezug: Any = None, paar: Any = None, **felder: Any) -> dict[str, Any]:
    """Eine gueltige Szene des Bildfilms, wie die Regie sie abgibt. Ohne ``bild`` wechseln die Bilder aus
    ``bestand_ordner`` mit der Nummer, Nachbarinnen zeigen also nie dasselbe. Mit ``motiv_text`` ist das Motiv ein
    Text, mit ``paar`` die Bewegung ein Bildpaar; ``bezug`` ist die Nummer in ``bezug_auf_szene``."""
    name = ("werkbank-weit", "werkbank-nah", "regal")[(nr - 1) % 3] if bild is None else bild
    plan = {"motiv": {"bestand": name} if motiv_text is None else {"text": motiv_text},
            "bewegung": "zoom" if paar is None else "bildpaar", "einblendung": einblendung}
    plan |= {feld: wert for feld, wert in (("bezug_auf_szene", bezug), ("paar", paar)) if wert is not None}
    return {"nr": nr, "sprechtext": sprechtext(woerter), "belege": [], "ohne_sachaussage": True, "aendert_text": True,
            "bildplan": plan} | felder


def bildlauf_mit_gliederung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch | None = None, szenen: int = 6,
                            **felder: Any) -> Lauf:
    """``bildlauf``, das Konzept ist angenommen: Als Naechstes kommen die Szenen."""
    lauf = bildlauf(tmp_path, monkeypatch, **felder)
    konzept_abgeben(lauf, konzept_bild(szenen))
    assert lauf.schritt() == "szenen"
    return lauf


# --- Pruefen -------------------------------------------------------------------------------------


def bis_pruefung(lauf: Lauf) -> Lauf:
    """Alle Szenen angenommen und gebaut (Clips nur im Stand, ohne Dateien): Als Naechstes kommt der Pruefer. Mit
    Bauplan passen die Szenen auf ihre Plaetze, ohne sind es acht."""
    bauplan = vorgaben(lauf)["bauplan"]
    szenen = [szene_text(nr) for nr in range(1, 9)] if bauplan is None else [szene_fuer(p) for p in bauplan["szenen"]]
    szenen = [belege_aus_liste(lauf, szene) for szene in szenen]
    konzept_abgeben(lauf, konzept_text([szene["bildart"] for szene in szenen]))
    for ab in range(0, len(szenen), SZENEN_JE_ABGABE):
        assert szenen_abgeben(lauf, szenen[ab:ab + SZENEN_JE_ABGABE])["abgelehnt"] == {}
    clips_setzen(lauf)
    assert lauf.schritt() == "pruefung"
    return lauf


def clips_setzen(lauf: Lauf) -> None:
    """Jede Szene mit Text und ohne Clip gilt als gebaut."""
    def setzen(stand: dict) -> None:
        for szene in stand["szenen"]:
            if szene["text"] is not None and szene["clip"] is None:
                szene["clip"] = {"datei": f"szenen/s{szene['nr']}-r{szene['runde']}/clip.mp4", "dauer_s": 21.04,
                                 "engine": "stumm", "stimme": "stumm"}

    lauf.aendern(setzen)


def befund_text(lauf: Lauf, nachbessern: dict[int, str] | None = None, **felder: Any) -> dict[str, Any]:
    """Ein gueltiger Befund, wie der Pruefer ihn abgibt; ``nachbessern`` nennt je Nummer den Grund."""
    gruende = nachbessern or {}
    szenen = [{"nr": szene["nr"], "urteil": "nachbessern" if szene["nr"] in gruende else "gut",
               "grund": gruende.get(szene["nr"], "")} for szene in lauf.stand()["szenen"]]
    return {"konzept": "getroffen", "skill": "ohne_skill" if vorgaben(lauf)["skill"] is None else "getroffen",
            "aussehen": "nicht_geprueft", "szenen": szenen, "offen": [], "lehren": []} | felder


# --- Bauen ---------------------------------------------------------------------------------------


def bis_bauen(lauf: Lauf, szenen: int = 8, einschuebe: dict[int, list[dict[str, Any]]] | None = None) -> Lauf:
    """Konzept und alle Szenen angenommen (ohne Skill, eigenes Konzept): Als Naechstes wird gebaut. In einem Lauf mit
    Mischung nennt ``einschuebe`` je Nummer eigene, sonst sind es die aus ``mit_mischung``. In einem Bildfilm sind es
    die aus ``szene_bild``."""
    bildfilm = lauf.daten.machart == "bild"

    def szene(nr: int) -> dict[str, Any]:
        if bildfilm:
            return szene_bild(nr)
        return mit_mischung(szene_text(nr), *(einschuebe or {}).get(nr, ())) if lauf.daten.mischung else szene_text(nr)

    konzept_abgeben(lauf, konzept_bild(szenen) if bildfilm else konzept_text(["slide"] * szenen))
    for ab in range(1, szenen + 1, SZENEN_JE_ABGABE):
        antwort = szenen_abgeben(lauf, [szene(nr) for nr in range(ab, min(ab + SZENEN_JE_ABGABE, szenen + 1))])
        assert antwort["abgelehnt"] == {}
    assert lauf.schritt() == "bauen"
    return lauf


def ton_dauer(pfad: Path) -> float:
    with wave.open(str(pfad), "rb") as ton:
        return ton.getnframes() / ton.getframerate()


@dataclasses.dataclass
class QuellenAttrappe:
    """Der Bilddienst und die Bilderzeugung am PC, bei denen alles gelingt und jedes Medium die Pruefung besteht;
    ``aufrufe`` nennt der Reihe nach, was gefragt wurde, und nach einem Ruf mit Vorlagenbild den Namen seiner Datei.
    Fuer Stoerungen gibt es ``Welt`` in den Tests zu ``medien``."""

    lokal_an: bool = True
    vorlagen: bool | None = True
    preise: dict[str, float] = dataclasses.field(default_factory=lambda: {"bild": 2.0, "clip": 8.75})
    clip_zustand: str = "fertig"
    pruefung_fehlt: str | None = None
    aufrufe: list[str] = dataclasses.field(default_factory=list)
    uhr: datetime = datetime(2026, 12, 23, 18, 0, tzinfo=UTC)
    bilder: int = 0
    bestellt: int = 0

    def quellen(self) -> Quellen:
        return Quellen(
            augen=Augen(schrift=self._schrift, stellen=lambda bilder: [0] * len(bilder), motiv=lambda *_: 0.3,
                        clip=lambda _: {"breite": 1920, "hoehe": 1080, "dauer_s": 5.0},
                        clipbild=lambda _, sekunde, ziel: ziel.write_bytes(self._bild(round(sekunde * 100)))),
            bild_preis=lambda _: self._preis("bild"), bild_bestellen=lambda _: (self._nummer("bild"), None),
            bild_preis_mit=lambda _, vorlage: self._preis("bild", vorlage),
            bild_bestellen_mit=lambda _, vorlage: (self._nummer("bild", vorlage), None),
            vorlagen_moeglich=lambda: self.vorlagen,
            clip_preis=lambda *_: self._preis("clip"), clip_bestellen=lambda *_: self._nummer("clip"),
            nummer_suchen=lambda *_: None, stand=self._stand, laden=self._laden, lokal_laeuft=self._lokal_laeuft,
            lokal_bild=lambda *_: self._neues("lokal_bild"), lokal_freigeben=lambda: self.aufrufe.append("freigeben"),
            muster_bild=self._muster_bild, muster_clip=self._muster_clip,
            schlafen=self._schlafen, jetzt=lambda: self.uhr)

    def bezahltes(self) -> list[str]:
        return [name for name in self.aufrufe
                if name in ("bild_preis", "bild_preis_mit", "bild_bestellen", "bild_bestellen_mit", "clip_preis",
                            "clip_bestellen")]

    def _schrift(self, bilder: list[Path]) -> list[str]:
        if self.pruefung_fehlt is not None:
            raise PruefungFehlt(self.pruefung_fehlt)
        return [""] * len(bilder)

    def _merken(self, name: str, vorlage: Path | None) -> None:
        self.aufrufe.extend([name] if vorlage is None else [f"{name}_mit", vorlage.name])

    def _preis(self, art: str, vorlage: Path | None = None) -> float:
        self._merken(f"{art}_preis", vorlage)
        return self.preise[art]

    def _nummer(self, art: str, vorlage: Path | None = None) -> str:
        self._merken(f"{art}_bestellen", vorlage)
        self.bestellt += 1
        return f"{art}-{self.bestellt}"

    def _stand(self, nummer: str) -> dict[str, Any]:
        zustand = self.clip_zustand if nummer.startswith("clip") else "fertig"
        return {"zustand": zustand, "url": f"https://ablage.example/{nummer}" if zustand == "fertig" else None}

    def _laden(self, url: str, _: int) -> bytes:
        return b"clip" if "/clip-" in url else self._neues("laden")

    def _lokal_laeuft(self) -> bool:
        self.aufrufe.append("lokal_laeuft")
        return self.lokal_an

    def _neues(self, name: str) -> bytes:
        self.aufrufe.append(name)
        self.bilder += 1
        return self._bild(1000 + self.bilder)

    @staticmethod
    def _bild(saat: int) -> bytes:
        """Je Zahl ein anderes, damit keines als Wiederholung durchfaellt."""
        zufall, klein, strom = random.Random(saat), Image.new("RGB", (9, 6)), io.BytesIO()
        klein.putdata([tuple(zufall.randrange(256) for _ in range(3)) for _ in range(54)])
        klein.resize((1376, 768), Image.Resampling.BICUBIC).save(strom, "JPEG")
        return strom.getvalue()

    def _muster_bild(self, nummer: int) -> bytes:
        """Das echte: Es hat schon die Groesse des Films, die ein Bildpaar braucht."""
        self.aufrufe.append("muster_bild")
        return Quellen.echt().muster_bild(nummer)

    def _muster_clip(self, ziel: Path) -> None:
        self.aufrufe.append("muster_clip")
        ziel.write_bytes(b"musterclip")

    def _schlafen(self, sekunden: float) -> None:
        self.uhr += timedelta(seconds=sekunden)


@dataclasses.dataclass
class PersonenAttrappe:
    """Keine Person, solange ``felder`` leer ist. Ihre Lippen-Clips sind ein paar Bytes; ``grund`` laesst sie ausfallen
    (``ausgefallen``, ``gekappt``, ``eingestellt``). Zaehlt wie ``lippen.Lippen``."""

    felder: dict[str, Any] = dataclasses.field(default_factory=dict)
    laeuft: bool = True
    grund: str | None = None
    aufrufe: list[tuple] = dataclasses.field(default_factory=list)

    def personen(self) -> Personen:
        return Personen(felder=self._felder, laeuft=self._laeuft, laeufe=self._laeufe)

    def von(self, name: str) -> list[tuple]:
        return [aufruf[1:] for aufruf in self.aufrufe if aufruf[0] == name]

    def _felder(self, mandant: str) -> dict[str, Any]:
        self.aufrufe.append(("felder", mandant))
        return dict(self.felder)

    def _laeuft(self) -> bool:
        self.aufrufe.append(("laeuft",))
        return self.laeuft

    def _laeufe(self, felder: dict[str, Any]) -> Any:
        self.aufrufe.append(("laeufe", felder["figur"]))
        zaehler = SimpleNamespace(ausfaelle=0, gekappt=0, eingestellt=False)

        def clip(wav: Path, ab_s: float, dauer_s: float) -> Path | None:
            self.aufrufe.append(("clip", wav, ab_s, dauer_s))
            if self.grund is None:
                ziel = Path(felder["figur_bereit"]).with_name("lippen.mp4")
                ziel.write_bytes(b"lippen")
                return ziel
            zaehler.gekappt += self.grund == "gekappt"
            zaehler.ausfaelle += self.grund != "gekappt"
            zaehler.eingestellt = self.grund == "eingestellt"
            return None

        zaehler.clip = clip
        return zaehler


@dataclasses.dataclass
class BauteileAttrappe:
    """Alle Bauteile ohne Netz, HyperFrames und ffmpeg; ``aufrufe`` haelt je Aufruf ``(Bauteil, *Argumente)``.

    ``rendern`` merkt sich die Seite und alle Dateien daneben (``seiten``), ein Clip ist die Tonspur selbst, damit
    ``pruefen`` seine Laenge kennt. Die Uhr steht und geht nur in ``schlafen`` weiter."""

    ordner: Path
    engine: str = "elevenlabs"
    render_fehler: Exception | None = None
    sprech_fehler: Exception | None = None
    werkbank: dict | None = None
    speicher: int = 8 * 1024 ** 3
    bereit: bool = True
    uhr: datetime = datetime(2026, 12, 22, 18, 0)
    aufrufe: list[tuple] = dataclasses.field(default_factory=list)
    seiten: list[dict[str, bytes]] = dataclasses.field(default_factory=list)
    quellen: QuellenAttrappe = dataclasses.field(default_factory=QuellenAttrappe)
    zuschnitt_fehler: Exception | None = None
    personen: PersonenAttrappe = dataclasses.field(default_factory=PersonenAttrappe)
    bild_fehler: Exception | None = None
    paar_fehler: Exception | None = None
    abschluss_fehler: Exception | None = None

    def bauteile(self) -> Bauteile:
        return Bauteile(sprechen=self._sprechen, rendern=self._rendern, normalisieren=self._normalisieren,
                        pruefen=lambda pfad: {"dauer_s": ton_dauer(pfad)}, zusammenfuegen=self._zusammenfuegen,
                        standbild=self._standbild, zaehler=Tageszaehler(self.ordner), werkbank=lambda: self.werkbank,
                        speicher_frei=lambda: self.speicher, schlafen=self._schlafen, jetzt=lambda: self.uhr,
                        stimme_bereit=lambda: self.bereit, quellen=self.quellen.quellen(),
                        clip_zuschneiden=self._clip_zuschneiden, personen=self.personen.personen(),
                        bildszene=self._bildszene, karte=self._karte, abschliessen=self._abschliessen,
                        paarclip=self._paarclip, paarszene=self._paarszene)

    def von(self, name: str) -> list[tuple]:
        return [aufruf[1:] for aufruf in self.aufrufe if aufruf[0] == name]

    def _sprechen(self, text: str, stimme: str, ordner: Path, *, aussprache: dict | None = None) -> Gesprochen:
        self.aufrufe.append(("sprechen", text, stimme, aussprache))
        if self.sprech_fehler is not None:
            raise self.sprech_fehler
        return dataclasses.replace(stille_sprechen(text, ordner), engine=self.engine)

    def _rendern(self, komposition: Path, roh: Path) -> None:
        self.aufrufe.append(("rendern", komposition))
        daneben = komposition.parent
        self.seiten.append({datei.relative_to(daneben).as_posix(): datei.read_bytes()
                            for datei in sorted(daneben.rglob("*")) if datei.is_file()})
        if self.render_fehler is not None:
            raise self.render_fehler
        roh.write_bytes(b"roh")

    def _normalisieren(self, roh: Path, ziel: Path, ton: Path) -> None:
        self.aufrufe.append(("normalisieren", ziel))
        assert roh.read_bytes() == b"roh"
        shutil.copyfile(ton, ziel)

    def _clip_zuschneiden(self, quelle: Path, ziel: Path, dauer_s: float) -> None:
        self.aufrufe.append(("clip_zuschneiden", quelle, ziel, dauer_s))
        if self.zuschnitt_fehler is not None:
            raise self.zuschnitt_fehler
        shutil.copyfile(quelle, ziel)

    def _zusammenfuegen(self, clips: list[Path], ziel: Path, musik: Path | None, stumm: bool) -> None:
        self.aufrufe.append(("zusammenfuegen", clips, ziel, musik, stumm))
        self._aneinander(clips, ziel)

    def _bildszene(self, bild: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> None:
        self.aufrufe.append(("bildszene", bild, list(ebenen), ton, dauer_s, ziel))
        if self.bild_fehler is not None:
            raise self.bild_fehler
        shutil.copyfile(ton, ziel)

    def _paarclip(self, a: Path, b: Path, plan: Paarplan, dauer_s: float, ziel: Path) -> None:
        self.aufrufe.append(("paarclip", a, b, plan, dauer_s, ziel))
        ziel.write_bytes(b"paar")
        if self.paar_fehler is not None:
            raise self.paar_fehler

    def _paarszene(self, clip: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> None:
        self.aufrufe.append(("paarszene", clip, list(ebenen), ton, dauer_s, ziel))
        assert clip.read_bytes() == b"paar"
        if self.bild_fehler is not None:
            raise self.bild_fehler
        shutil.copyfile(ton, ziel)

    def _karte(self, zeilen: Sequence[str], ziel: Path) -> None:
        self.aufrufe.append(("karte", list(zeilen), ziel))
        with wave.open(str(ziel), "wb") as karte:
            karte.setparams((1, 2, ZIEL_RATE, 0, "NONE", "not compressed"))
            karte.writeframes(bytes(2 * round(KARTE_S * ZIEL_RATE)))

    def _abschliessen(self, film: Path, karte: Path, ziel: Path) -> None:
        self.aufrufe.append(("abschliessen", film, karte, ziel))
        if self.abschluss_fehler is not None:
            raise self.abschluss_fehler
        self._aneinander([film, karte], ziel)

    @staticmethod
    def _aneinander(clips: list[Path], ziel: Path) -> None:
        with wave.open(str(ziel), "wb") as video:
            for i, clip in enumerate(clips):
                with wave.open(str(clip), "rb") as teil:
                    if i == 0:
                        video.setparams(teil.getparams())
                    video.writeframes(teil.readframes(teil.getnframes()))

    def _standbild(self, clip: Path, sekunde: float, ziel: Path) -> None:
        self.aufrufe.append(("standbild", clip, sekunde, ziel))
        ziel.write_bytes(b"bild")

    def _schlafen(self, sekunden: float) -> None:
        self.aufrufe.append(("schlafen", sekunden))
        self.uhr += timedelta(seconds=sekunden)


# --- Ablauf --------------------------------------------------------------------------------------

# derselbe Auftrag, wie ihn der Betreiber beim Befehl ``neu`` angibt
AUFTRAG_ANGABEN = ["--thema", AUFTRAG["thema"], "--zielgruppe", AUFTRAG["zielgruppe"], "--minuten",
                   str(AUFTRAG["minuten"])]


@pytest.fixture(autouse=True)
def _nichts_vom_rechner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    monkeypatch.delenv("WERKBANK_ELEVENLABS_TAG", raising=False)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")
    monkeypatch.setattr(sitzung, "LESEN_PAUSEN_S", (0.0, 0.0))


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler")


@pytest.fixture
def ablage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ort = tmp_path / "ablage"
    ort.mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(ort))
    return ort


@pytest.fixture
def im_prozess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Trockenlauf spricht mit demselben Server-Code, aber ohne Kindprozess: Der braucht je Start Sekunden."""
    class ImProzess(trocken._Server):
        def __init__(self, lauf: Lauf, rolle: str) -> None:
            self.dienst, self.aufrufe = server.dienst_fuer(lauf, rolle), 0

        def __exit__(self, *_: object) -> None:
            pass

        def _fragen(self, anfrage: dict[str, Any]) -> dict[str, Any]:
            return json.loads(json.dumps(server.handle_message(anfrage, self.dienst)))

    monkeypatch.setattr(trocken, "_Server", ImProzess)


def bausteine(probe: Callable[..., str | None] | None = None) -> Bausteine:
    def keine_probe(*_: Any) -> str | None:
        raise AssertionError("In diesem Test gehört keine Bildprüfung zum Lauf.")

    kontext = Kontext([Dokument("Marke.md", "Wir liefern 12 Schichten.", "marke")], [])
    return Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(MARKE), kontext=lambda *_, **__: kontext,
                     probe=probe or keine_probe)


class Rollen:
    """Spielt beide Rollen im selben Prozess mit den echten Abgaben. ``zurueck`` nennt je Befund die Szenen zum
    Nachbessern, danach ist alles gut. ``liste`` ist eine Aussagenliste, die nicht gilt: Sie kommt wieder, bis der Lauf
    haelt."""

    def __init__(self, zurueck: list[dict[int, str]] | None = None, aufrufe: int = 3,
                 einschuebe: dict[int, list[dict[str, Any]]] | None = None,
                 liste: dict[str, Any] | None = None) -> None:
        self.zurueck, self.aufrufe, self.einschuebe = list(zurueck or []), aufrufe, einschuebe or {}
        self.liste = liste
        self.sitzungen: list[tuple[str, int]] = []

    def __call__(self, lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        self.sitzungen.append((rolle, max_turns))
        if rolle == "pruefer":
            befund_abgeben(lauf, befund_text(lauf, self.zurueck.pop(0) if self.zurueck else None))
            return Sitzung(self.aufrufe, "", None)
        if lauf.schritt() == "aussagen":        # mehr darf diese Sitzung nicht
            if self.liste is None:
                aussagen_abgeben(lauf, liste_text())
            while self.liste is not None and lauf.stand()["halt"] is None:
                with pytest.raises(Abgelehnt):
                    aussagen_abgeben(lauf, self.liste)
            return Sitzung(self.aufrufe, "", None)
        if lauf.schritt() == "konzept":
            konzept_abgeben(lauf, konzept_bild() if lauf.daten.machart == "bild" else konzept_text())
        while lauf.schritt() == "szenen":
            offen = [szene["nr"] for szene in lauf.stand()["szenen"] if szene["text"] is None]
            szenen = [self._szene(lauf, nr) for nr in offen[:SZENEN_JE_ABGABE]]
            assert szenen_abgeben(lauf, szenen)["abgelehnt"] == {}
        return Sitzung(self.aufrufe, "", None)

    def _szene(self, lauf: Lauf, nr: int) -> dict[str, Any]:
        """In einem Lauf mit Mischung zwei Bilder oder ``einschuebe``; nachgebessert hat das zweite ein neues Motiv.
        In einem Lauf mit Fachquellen nennen die Belege nur die Nummer ihrer Aussage."""
        if lauf.daten.machart == "bild":
            return szene_bild(nr)
        szene = belege_aus_liste(lauf, szene_text(nr))
        if not lauf.daten.mischung:
            return szene
        szene = mit_mischung(szene, *self.einschuebe.get(nr, []))
        if lauf.stand()["szenen"][nr - 1]["runde"]:
            szene["mischung"][-1]["motiv"] = f"a window at dusk, scene {nr}"
        return szene


def los(lauf: Lauf, teile: BauteileAttrappe, rolle: Any = None, **angaben: Any) -> str:
    return fahren(lauf, rolle or Rollen(), bausteine(), teile.bauteile(), **angaben)


def befehl(teile: BauteileAttrappe, *argumente: str, **mehr: Any) -> int:
    return main(list(argumente), bausteine=bausteine(), bauteile=teile.bauteile(), **mehr)


def protokoll(lauf: Lauf, art: str) -> list[dict[str, Any]]:
    zeilen = map(json.loads, (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8").splitlines())
    return [zeile for zeile in zeilen if zeile["art"] == art]


class _Strom(io.StringIO):
    """Ein Strom, der ein Terminal sein kann oder nicht."""

    def __init__(self, terminal: bool) -> None:
        super().__init__()
        self.terminal = terminal

    def isatty(self) -> bool:
        return self.terminal


def _terminal(monkeypatch: pytest.MonkeyPatch, terminal: bool, antwort: str | None = None,
              waehrend: Callable[[], object] | None = None) -> tuple[_Strom, list[str]]:
    """stdin und stdout als (kein) Terminal; ``input`` merkt sich die Frage, ruft ``waehrend`` und gibt ``antwort``."""
    aus = _Strom(terminal)
    monkeypatch.setattr(sys, "stdin", _Strom(terminal))
    monkeypatch.setattr(sys, "stdout", aus)
    fragen: list[str] = []

    def eingabe(frage: str = "") -> str:
        fragen.append(frage)
        if antwort is None:
            raise AssertionError("hier wird nichts gefragt")
        if waehrend is not None:
            waehrend()
        return antwort

    monkeypatch.setattr("builtins.input", eingabe)
    return aus, fragen


@pytest.fixture
def eingetragen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablage: Path) -> Path:
    """Zwei Fachquellen der Marke, vom Betreiber am Terminal eingetragen; ``tmp_path`` mit Ablage und Arbeitsordner."""
    arbeit = tmp_path / "arbeit"
    arbeit.mkdir()
    monkeypatch.setenv(ARBEIT_VAR, str(arbeit))
    for name, text in QUELLTEXTE.items():
        quelle_schreiben(tmp_path, name, text)
        with monkeypatch.context() as am_terminal:
            _terminal(am_terminal, True, "ja")
            assert quellen_befehl.main(["pruefen", "--mandant", MANDANT, "--datei", name, "--geprueft-von",
                                        "Muster Prüfer"]) == 0
    return tmp_path


def angelegt(eingetragen: Path, *quellen: str, schalter: tuple[str, ...] = ()) -> Lauf:
    """Ein Lauf, wie ihn der Befehl ``neu`` anlegt."""
    vorher = set((eingetragen / "arbeit").iterdir())
    genannt = [teil for quelle in quellen for teil in ("--fachquelle", quelle)]
    assert befehl(BauteileAttrappe(eingetragen), "neu", "--mandant", MANDANT, *AUFTRAG_ANGABEN, *genannt,
                  *schalter) == 0
    (ordner,) = set((eingetragen / "arbeit").iterdir()) - vorher
    return Lauf.laden(ordner)


def blatt(lauf: Lauf) -> str:
    return lauf.pfad(QUELLENBLATT).read_text(encoding="utf-8")


def werkzeuge(lauf: Lauf) -> list[str]:
    return [zeile["werkzeug"] for zeile in protokoll(lauf, "werkzeug")]

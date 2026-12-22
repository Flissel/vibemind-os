"""Testhilfe (kein Test): ein Lauf der Video-Regie in einem Arbeitsordner unter ``tmp_path``, auf Wunsch vorbereitet,
und Konzept, Gliederung und Szenen, wie das Modell sie abgibt.

Nur fuer Tests; kein Produktmodul importiert diese Datei.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, Auftragsdaten, Lauf
from spaces.video.regie.werkzeuge.vorgaben import Bausteine, vorbereiten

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
            "WERKBANK_ROWBOAT_QUELLEN", "WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN")


def umgebung_leeren(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nichts vom Rechner: keine Ablage, keine Bild- und Code-Ordner, die Rowboat-Ablage unter ``tmp_path``."""
    for name in UMGEBUNG:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "rowboat" / "knowledge" / "companys"))


def lauf_vorbereiten(lauf: Lauf, dokumente: dict[str, str] | None = None) -> Lauf:
    """``vorbereiten`` mit Attrappen: kein Setup, Werte ``MARKE``, Material aus ``dokumente`` (Name: Text)."""
    texte = {"Marke.md": "Wir liefern 12 Schichten."} if dokumente is None else dokumente
    kontext = Kontext([Dokument(name, text, "marke") for name, text in texte.items()], ["1 Datei nicht gelesen"])

    def keine_probe(*_: Any) -> str | None:
        raise AssertionError("In diesem Test gehört keine Bildprüfung zum Lauf.")

    vorbereiten(lauf, Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(MARKE),
                                kontext=lambda *_, **__: kontext, probe=keine_probe))
    return lauf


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

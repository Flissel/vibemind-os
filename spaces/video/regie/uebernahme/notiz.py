"""Stand-Notiz im Wissen (Schritt 7): ``knowledge/Vorbilder/Uebernahme-Stand.md``, je Auswahl eine Zeile.

Ort und Name (Entscheidung im Plan): ``Vorbilder/`` gehoert der Zentrale, und der Wissens-Spiegel traegt eine nur am
PC geaenderte Datei dorthin. Der Name kann kein Kurzname einer Marke sein (Grossbuchstabe, Bindestrich), der
Vorbilder-Dienst raeumt nur ``Auswahl/`` auf, und ``kurzvideo-konzept`` listet nur ``Bauanleitungen/``.

Die Seite wird jedes Mal ganz neu gebaut; geschrieben wird nur, wenn sich eine Zeile geaendert hat, damit der Spiegel
nicht alle fuenf Minuten eine neue Fassung traegt. Jede Zeile besteht aus eigenen Saetzen, nie aus fremdem Text.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from spaces.video.regie.skills.grenzen import NAME

from .grenzen import NEU_VERSUCHEN

NOTIZ = "Uebernahme-Stand.md"
STAENDE = ("wartet", "läuft", "fertig", "gescheitert", "zurückgenommen", "liegt")
_BAUANLEITUNG = re.compile(r"Vorbild-[a-z][a-z0-9]{1,30}-[1-9][0-9]{0,8}")
_SKILL = re.compile(r"vb-[a-z][a-z0-9]{1,30}-[1-9][0-9]{0,8}")
_ZEITZEILE = "Zuletzt geändert: "


@dataclass(frozen=True)
class Zeile:
    name: str
    stand: str
    satz: str = ""
    bauanleitung: str = ""
    skill: str = ""                    # Stufe 2: Name des Skill-Entwurfs statt einer Bauanleitung


def _einzeilig(text: str) -> bool:
    return isinstance(text, str) and not any(z in text for z in "\r\n\u2028\u2029")


def _zeile(zeile: Zeile) -> str:
    if zeile.stand not in STAENDE or not _einzeilig(zeile.name) or not _einzeilig(zeile.satz) or not zeile.name:
        raise ValueError("Zeile der Stand-Notiz hat nicht die eigene Form.")
    satz = f" {zeile.satz}" if zeile.satz else ""
    if zeile.stand == "fertig" and zeile.skill:
        if zeile.bauanleitung or not _SKILL.fullmatch(zeile.skill) or not NAME.fullmatch(zeile.skill):
            raise ValueError("Name des Skill-Entwurfs hat nicht die eigene Form.")
        return (f"- {zeile.name}: fertig: Skill-Entwurf `{zeile.skill}` liegt bereit, Bildprüfung und Freigabe "
                f"stehen aus.{satz}")
    if zeile.stand == "fertig":
        if zeile.bauanleitung and not _BAUANLEITUNG.fullmatch(zeile.bauanleitung):
            raise ValueError("Name der Bauanleitung hat nicht die eigene Form.")
        verweis = f", Bauanleitung `Bauanleitungen/{zeile.bauanleitung}`" if zeile.bauanleitung else ""
        return f"- {zeile.name}: fertig{verweis}.{satz}"
    if zeile.stand == "gescheitert":
        return f"- {zeile.name}: gescheitert.{satz} {NEU_VERSUCHEN}"
    wort = "bleibt liegen" if zeile.stand == "liegt" else zeile.stand
    return f"- {zeile.name}: {wort}.{satz}"


def _ohne_zeit(text: str) -> str:
    return "\n".join(z for z in text.split("\n") if not z.startswith(_ZEITZEILE))


def notiz_schreiben(ordner: Path, zeilen: list[Zeile], jetzt: datetime) -> Path:
    """Baut die Notiz neu und ersetzt ``<ordner>/Uebernahme-Stand.md`` ueber eine Wegwerf-Datei (``.tmp``, die der
    Spiegel uebergeht); bei gleichem Inhalt bleibt die Datei, wie sie ist."""
    koerper = [_zeile(zeile) for zeile in zeilen] or ["Keine Auswahl."]
    text = "\n".join([
        "# Vorbild-Übernahme: Stand",
        "",
        "Diese Seite schreibt die Übernahme am PC neu, sobald sich etwas ändert. Je Auswahl eine Zeile.",
        f"{_ZEITZEILE}{jetzt.strftime('%d.%m.%Y %H:%M')}",
        "",
        *koerper,
        "",
    ])
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / NOTIZ
    try:
        if _ohne_zeit(datei.read_text(encoding="utf-8")) == _ohne_zeit(text):
            return datei
    except (OSError, UnicodeDecodeError):
        pass
    nummer, wegwerf = tempfile.mkstemp(dir=ordner, prefix=f".{NOTIZ}-", suffix=".tmp")
    try:
        with os.fdopen(nummer, "wb") as strom:
            strom.write(text.encode("utf-8"))
            strom.flush()
            os.fsync(strom.fileno())
        os.replace(wegwerf, datei)
    except BaseException:
        try:
            os.unlink(wegwerf)
        except OSError:
            pass
        raise
    return datei

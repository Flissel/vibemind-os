"""Name und Eigentum eines Skill-Entwurfs der Uebernahme (Stufe 2, Abschnitt „Name und Eigentum“ des Nachtrags).

Name: ``vb-<kurzname>-<nummer>``, nur wenn er ``skills.grenzen.NAME`` erfuellt (hoechstens 40 Zeichen) und nicht
gesperrt ist. Der Vorsatz ``vb-`` haelt die Entwuerfe von den Skills des Betreibers getrennt.

Eigentum steht nur im Zustand der Uebernahme, nie als Datei im Skill-Ordner (die Freigabe verweigert jeden Ordner
mit einer fuenften Datei). Je Auswahl fuehrt der Zustand einen Eintrag ``skill`` (``eintrag_bauen``): den Namen, die
Pruefsumme der drei Texte (``skill.pruefsumme_berechnen``), den Inhalt der ``herkunft.json``, die die Annahme
schreiben wird (``herkunft_erwartet``), und ob die Annahme ihn schon abgelegt hat. „Eigener unveraenderter
Entwurf“ (``ordner_stand``) heisst: ein echter Ordner (keine Verknuepfung, keine Junction) mit genau den vier
Dateien, als UTF-8 lesbar, Pruefsumme und ``herkunft.json`` (als JSON gelesen) gleich einem solchen Eintrag. Alles
andere ist fremd. Dieses Modul schreibt und loescht nichts.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from spaces.video.regie.skills.annahme import Entwurf
from spaces.video.regie.skills.grenzen import ALLGEMEIN, GESPERRTE_NAMEN, KUERZEL, NAME
from spaces.video.regie.skills.skill import DATEI_MAX_BYTES, GEPRUEFTE_DATEIEN, PFLICHT_DATEIEN, pruefsumme_berechnen

from .grenzen import KURZNAME
from .wissen import umweg

VORSATZ = "vb-"
FEHLT, EIGEN, FREMD, UNLESBAR = "fehlt", "eigen", "fremd", "unlesbar"
_SCHLUESSEL = {"name", "pruefsumme", "herkunft", "angenommen"}
_PRUEFSUMME = re.compile(r"[0-9a-f]{64}")


def skill_name(marke: str, nummer: int) -> str | None:
    """``vb-<marke>-<nummer>`` oder ``None``, wenn das kein erlaubter Name eines Skills ist (zu lang, falsche Form)."""
    if not isinstance(marke, str) or not KURZNAME.fullmatch(marke):
        return None
    if not isinstance(nummer, int) or isinstance(nummer, bool) or nummer < 1:
        return None
    name = f"{VORSATZ}{marke}-{nummer}"
    return name if NAME.fullmatch(name) and name not in GESPERRTE_NAMEN else None


def herkunft_erwartet(vorbild: str, heute: date) -> dict:
    """Der Inhalt der ``herkunft.json``, die ``annahme.entwurf_annehmen`` mit Mandant ``allgemein``, diesem Vorbild
    und diesem Tag fuer einen fehlerfreien Entwurf schreibt (ein Test haelt beide gleich)."""
    if not isinstance(vorbild, str) or not KUERZEL.fullmatch(vorbild):
        raise ValueError("Das Vorbild ist kein Katalog-Kürzel.")
    return {"vorbild": vorbild, "datum": f"{heute.year:04d}-{heute.month:02d}-{heute.day:02d}",
            "mandant": ALLGEMEIN, "auswertung": "gemessen", "stand": "entwurf"}


def pruefsumme(entwurf: Entwurf) -> str:
    return pruefsumme_berechnen(dict(zip(GEPRUEFTE_DATEIEN, (entwurf.skill_md, entwurf.stil_json, entwurf.stilblatt))))


def eintrag_bauen(name: str, entwurf: Entwurf, vorbild: str, heute: date) -> dict:
    """Der Eintrag ``skill`` im Zustand, bevor geschrieben wird."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Der Name des Skills hat nicht die erlaubte Form.")
    return {"name": name, "pruefsumme": pruefsumme(entwurf), "herkunft": herkunft_erwartet(vorbild, heute),
            "angenommen": False}


def eintrag_gueltig(wert: object) -> bool:
    """Hat ``wert`` genau die Form von ``eintrag_bauen``?"""
    return (isinstance(wert, dict) and set(wert) == _SCHLUESSEL and isinstance(wert["name"], str)
            and NAME.fullmatch(wert["name"]) is not None and isinstance(wert["pruefsumme"], str)
            and _PRUEFSUMME.fullmatch(wert["pruefsumme"]) is not None and isinstance(wert["herkunft"], dict)
            and isinstance(wert["angenommen"], bool))


class _Fremd(Exception):
    pass


def _lesen(datei: Path) -> str:
    if umweg(datei) or not datei.is_file():
        raise _Fremd
    with datei.open("rb") as strom:
        roh = strom.read(DATEI_MAX_BYTES + 1)
    if len(roh) > DATEI_MAX_BYTES:
        raise _Fremd
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError:
        raise _Fremd from None


def _keine_konstante(_: str) -> float:
    raise ValueError("NaN und Infinity sind kein JSON")


def ordner_stand(ordner: Path, eigene: Mapping[str, object]) -> tuple[str, str | None]:
    """Stand des Skill-Ordners ``ordner`` gegen die Eintraege ``eigene`` (Schluessel der Auswahl -> Eintrag
    ``skill``): ``(FEHLT, None)``, ``(EIGEN, <schluessel>)`` fuer den ersten passenden Eintrag mit dem Namen des
    Ordners, ``(FREMD, None)`` oder ``(UNLESBAR, None)``, wenn sich der Ordner nicht lesen laesst. Wirft nie."""
    ordner = Path(ordner)
    try:
        if not ordner.exists() and not umweg(ordner):
            return FEHLT, None
        if umweg(ordner) or not ordner.is_dir():
            return FREMD, None
        namen = {eintrag.name for eintrag in ordner.iterdir()}
        if namen != set(PFLICHT_DATEIEN):
            return FREMD, None
        texte = {datei: _lesen(ordner / datei) for datei in PFLICHT_DATEIEN}
        herkunft = json.loads(texte["herkunft.json"], parse_constant=_keine_konstante)
    except _Fremd:
        return FREMD, None
    except (ValueError, RecursionError):
        return FREMD, None
    except OSError:
        return UNLESBAR, None
    summe = pruefsumme_berechnen({datei: texte[datei] for datei in GEPRUEFTE_DATEIEN})
    for schluessel, eintrag in eigene.items():
        if (eintrag_gueltig(eintrag) and isinstance(eintrag, dict) and eintrag["name"] == ordner.name
                and eintrag["pruefsumme"] == summe and eintrag["herkunft"] == herkunft):
            return EIGEN, schluessel
    return FREMD, None

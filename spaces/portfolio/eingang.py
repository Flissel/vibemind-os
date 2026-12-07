"""Angaben eines eingereichten Vorhabens, ihre Pruefung und die Mindestangaben. Ohne Ein- und Ausgabe.

Ein Entwurf darf unvollstaendig sein: `angaben_pruefen` prueft nur Typen und Grenzen und laesst
leere Texte zu (ausser beim Namen). Was zur Bewertung noch fehlt, sagt `fehlende_angaben`.
`angaben_stand` ist ein Fingerabdruck der Angaben und der gueltigen Belege; ein Pruefauftrag
gehoert zu genau einem solchen Stand.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import get_args

from spaces.portfolio.modell import (
    MONAT_FEHLER,
    NULLZEICHEN,
    SICHTEN,
    Art,
    Sicht,
    aufwand_gueltig,
    hat_nullzeichen,
    monat_gueltig,
)

_NAME_MAX = 120
_ZIEL_MAX = 200
_AUFTRAGGEBER_MAX = 200
_LANGTEXT_MAX = 2000
_BELEG_MAX = 300
_AUFWAENDE_MAX = 20
_ARTEN = get_args(Art)


@dataclass(frozen=True)
class AufwandsAngabe:
    """Geschaetzter Aufwand einer Abteilung in ganzen Personentagen, von `start_monat` bis `end_monat`."""

    abteilung_id: str
    aufwand_pt: int
    start_monat: str
    end_monat: str


@dataclass(frozen=True)
class Angaben:
    name: str
    art: Art
    auftraggeber: str
    ziel: str
    nutzen: str
    profiteure: str
    abbruchkriterien: str
    wunschtermin: date | None
    aufwaende: tuple[AufwandsAngabe, ...]
    folge_bei_verzug: str = ""
    risiken: str = ""
    ziel_id: str | None = None


@dataclass(frozen=True)
class Einreichung:
    """Die Angaben zu einem Vorhaben und wann sie zuletzt geaendert wurden."""

    projekt_id: str
    angaben: Angaben
    bestaetigt: bool
    geaendert_am: datetime


@dataclass(frozen=True)
class Beleg:
    """Ein Nachweis zu einer Sicht; `kurz` ist eine kurze Marke wie `B1`."""

    id: str
    projekt_id: str
    kurz: str
    zu: Sicht
    beschreibung: str
    verweis: str
    angelegt_am: datetime
    zurueckgezogen_am: datetime | None = None
    gesehen_von_id: str | None = None
    gesehen_am: datetime | None = None


# Reihenfolge = Reihenfolge der Ausgabe von `fehlende_angaben`.
FEHLT_SATZ: dict[str, str] = {
    "ziel": "Ziel in einem Satz",
    "auftraggeber": "Auftraggeber",
    "nutzen": "erwarteter Nutzen",
    "nutzen_beleg": "mindestens ein Beleg für den Nutzen",
    "aufwand": "geschätzter Aufwand je beteiligter Abteilung mit Start- und Endmonat",
    "wunschtermin": "Wunschtermin",
    "abbruchkriterien": "Abbruchkriterien",
    "profiteure": "wer davon profitiert",
}

# Freitexte ausser Name und Ziel: Feld, Bezeichnung im Grund, hoechste Laenge.
_TEXTE = (
    ("auftraggeber", "Auftraggeber", _AUFTRAGGEBER_MAX),
    ("nutzen", "Nutzen", _LANGTEXT_MAX),
    ("profiteure", "Profiteure", _LANGTEXT_MAX),
    ("abbruchkriterien", "Abbruchkriterien", _LANGTEXT_MAX),
    ("folge_bei_verzug", "Folge bei Verzug", _LANGTEXT_MAX),
    ("risiken", "Risiken", _LANGTEXT_MAX),
)


def _leer(wert: str) -> bool:
    return not wert.strip()


def _gueltige_belege(belege: Iterable[Beleg]) -> list[Beleg]:
    return [b for b in belege if b.zurueckgezogen_am is None]


def _aufwaende_pruefen(aufwaende: object) -> str | None:
    if not isinstance(aufwaende, tuple):
        return "Aufwandsangaben haben nicht die richtige Form"
    if len(aufwaende) > _AUFWAENDE_MAX:
        return f"Höchstens {_AUFWAENDE_MAX} Aufwandsangaben"
    gesehen: set[str] = set()
    for a in aufwaende:
        if not isinstance(a, AufwandsAngabe):
            return "Aufwandsangabe hat nicht die richtige Form"
        if not isinstance(a.abteilung_id, str) or _leer(a.abteilung_id):
            return "Aufwandsangabe braucht eine Abteilung"
        if a.abteilung_id in gesehen:
            return "Jede Abteilung darf nur einmal einen Aufwand angeben"
        gesehen.add(a.abteilung_id)
        if not aufwand_gueltig(a.aufwand_pt):
            return "Aufwand muss eine ganze Zahl von 1 bis 5000 Personentagen sein"
        if not (isinstance(a.start_monat, str) and isinstance(a.end_monat, str)
                and monat_gueltig(a.start_monat) and monat_gueltig(a.end_monat)):
            return MONAT_FEHLER
        if a.end_monat < a.start_monat:
            return "Ende liegt vor dem Start"
    return None


def angaben_pruefen(angaben: Angaben) -> str | None:
    """Ein deutscher Grund, warum die Angaben nicht gespeichert werden koennen, oder None."""
    aufwaende = angaben.aufwaende if isinstance(angaben.aufwaende, tuple) else ()
    if hat_nullzeichen(*(getattr(angaben, feld.name) for feld in dataclasses.fields(Angaben)),
                       *(getattr(a, feld, None) for a in aufwaende for feld in ("abteilung_id", "start_monat",
                                                                                "end_monat"))):
        return NULLZEICHEN
    name = angaben.name
    if not isinstance(name, str) or _leer(name) or len(name) > _NAME_MAX:
        return f"Name muss 1 bis {_NAME_MAX} Zeichen haben"
    if angaben.art not in _ARTEN:
        return f"Art muss {' oder '.join(_ARTEN)} sein"
    ziel = angaben.ziel
    if not isinstance(ziel, str):
        return "Ziel muss ein Text sein"
    if len(ziel) > _ZIEL_MAX:
        return f"Ziel darf höchstens {_ZIEL_MAX} Zeichen haben"
    if "\n" in ziel or "\r" in ziel:
        return "Ziel muss in einer Zeile stehen"
    for feld, bezeichnung, hoechstens in _TEXTE:
        wert = getattr(angaben, feld)
        if not isinstance(wert, str):
            return f"{bezeichnung} muss ein Text sein"
        if len(wert) > hoechstens:
            return f"{bezeichnung} darf höchstens {hoechstens} Zeichen haben"
    termin = angaben.wunschtermin
    # datetime ist eine Unterklasse von date, zaehlt hier aber nicht als Tag.
    if termin is not None and (not isinstance(termin, date) or isinstance(termin, datetime)):
        return "Wunschtermin muss ein Tag sein"
    if angaben.ziel_id is not None and not isinstance(angaben.ziel_id, str):
        return "Unternehmensziel ist ungültig"
    return _aufwaende_pruefen(angaben.aufwaende)


def beleg_pruefen(zu: object, beschreibung: object, verweis: object) -> str | None:
    """Ein deutscher Grund, warum der Beleg nicht gespeichert werden kann, oder None."""
    if zu not in SICHTEN:
        return f"Beleg gehört zu einer dieser Sichten: {', '.join(SICHTEN)}"
    if hat_nullzeichen(beschreibung, verweis):
        return NULLZEICHEN
    for wert, bezeichnung in ((beschreibung, "Beschreibung"), (verweis, "Verweis")):
        if not isinstance(wert, str) or _leer(wert) or len(wert) > _BELEG_MAX:
            return f"{bezeichnung} muss 1 bis {_BELEG_MAX} Zeichen haben"
    return None


def fehlende_angaben(angaben: Angaben, belege: Iterable[Beleg]) -> tuple[str, ...]:
    """Die Schluessel aus `FEHLT_SATZ`, die noch fehlen, in deren Reihenfolge."""
    fehlt = {
        "ziel": _leer(angaben.ziel),
        "auftraggeber": _leer(angaben.auftraggeber),
        "nutzen": _leer(angaben.nutzen),
        "nutzen_beleg": not any(b.zu == "nutzen" for b in _gueltige_belege(belege)),
        "aufwand": not angaben.aufwaende,
        "wunschtermin": angaben.wunschtermin is None,
        "abbruchkriterien": _leer(angaben.abbruchkriterien),
        "profiteure": _leer(angaben.profiteure),
    }
    return tuple(schluessel for schluessel in FEHLT_SATZ if fehlt[schluessel])


def angaben_stand(angaben: Angaben, belege: Iterable[Beleg]) -> str:
    """SHA-256 (64 Hex-Zeichen) ueber alle Angaben und die nicht zurueckgezogenen Belege.

    Der Haken "gesehen" geht nicht ein: ihn zu setzen aendert den Stand nicht.
    """
    felder = dataclasses.asdict(angaben)
    if angaben.wunschtermin is not None:
        felder["wunschtermin"] = angaben.wunschtermin.isoformat()
    gueltige = sorted((b.kurz, b.zu, b.beschreibung, b.verweis) for b in _gueltige_belege(belege))
    text = json.dumps({"angaben": felder, "belege": gueltige}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

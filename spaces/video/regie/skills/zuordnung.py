"""Welcher Skill fuer einen Auftrag gilt, wessen Stilblatt das Aussehen gibt und welche Skills gemeldet werden.

Reihenfolge der Zuordnung, erster Treffer gilt (``Zuordnung.stufe`` ist die Nummer):

1. ``auftrag.skill``; 2. ``auftrag.konzept_skill``; 3. ``auftrag.konzept_art``: nutzbare Skills des Mandanten mit
   dieser Art, sonst dasselbe unter ``allgemein`` (mehr als einer ist ein Fehler); 4. erstes Muster aus
   ``zuordnung.json``, das den Mandanten nennt und auf ``konzept_name`` passt; 5. Standard der Marke fuer das Format;
   6. keiner.

Ein genannter Skill (Stufen 1, 2 und 4), der fehlt, eine Pruefung nicht besteht, einem anderen Mandanten gehoert, ein
Entwurf ist oder ein anderes Format hat, ist ein ``ZuordnungFehler``, nie ein stilles Weiterfallen. Nur der
Standard-Skill der Marke (Stufe 5) gilt dann als "nicht vorgegeben". Ob ein Skill genutzt werden darf, entscheidet an
genau einer Stelle ``nicht_nutzbar``; jeder Weg (Stufen 1 bis 5, Foliensatz, Meldung) geht dort durch.

Mandanten werden ohne Gross- und Kleinschreibung und ohne Leerraum am Rand verglichen. Den Stand ``freigegeben`` setzt
nur der Betreiber von Hand; dieses Modul schreibt nichts.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path

from .ablage import ablage, skills_ordner, zuordnung_datei
from .auftrag import Auftrag
from .grenzen import ALLGEMEIN, FORMATE, GESPERRTE_NAMEN, MANDANT, NAME
from .skill import Skill, SkillFehler, _datei_lesen, _json_lesen, _zeigen, skill_laden, skills

MELDE_MAX = 100
FUEHRT_ZU_MAX = 200
MUSTER_MAX = 200
FREIGEGEBEN = "freigegeben"
_DATEI = zuordnung_datei(Path()).name


class ZuordnungFehler(ValueError):
    """Die Zuordnung ist nicht eindeutig oder ein genannter Skill ist nicht nutzbar; die Meldung ist ein Satz."""


@dataclass(frozen=True)
class Zuordnung:
    """Ergebnis von ``zuordnen``: der Skill (oder ``None``), die Stufe 1 bis 6 und der Grund als Satz."""

    skill: Skill | None
    stufe: int
    grund: str


def _mandant(wert: str) -> str:
    return wert.strip().casefold()


def _nennen(name: object) -> str:
    """Ein gueltiger Skill-Name wie er ist, alles andere gekuerzt als repr."""
    return name if isinstance(name, str) and NAME.fullmatch(name) else _zeigen(name)


def _wurzel(wurzel: Path | None) -> Path | None:
    if wurzel is None:
        return ablage()
    pfad = Path(wurzel)
    return pfad if pfad.is_dir() else None


def _mandant_pruefen(auftrag: Auftrag) -> str:
    if not isinstance(auftrag.mandant, str) or not auftrag.mandant.strip():
        raise ZuordnungFehler("Ohne Mandant gilt kein Skill.")
    return _mandant(auftrag.mandant)


# --- nutzbar ---------------------------------------------------------------------------------


def nicht_nutzbar(skill: Skill, *, mandant: str | None, zielformat: str | None, auch_entwurf: bool) -> str | None:
    """Warum ``skill`` nicht genutzt werden darf, als Satz; ``None`` heisst nutzbar. Die einzige Stelle dieser Regel.

    ``mandant`` ``None`` und ``zielformat`` ``None`` pruefen Mandant und Format nicht; das braucht nur die Meldung
    der freigegebenen Skills, jeder Weg fuer einen Auftrag gibt beides an. Den fremden Mandanten nennt der Satz nicht.
    """
    if mandant is not None and _mandant(skill.mandant) not in (_mandant(mandant), ALLGEMEIN):
        return f"Skill {skill.name} gehört einem anderen Mandanten."
    if zielformat is not None and skill.format != zielformat:
        gewollt = zielformat if zielformat in FORMATE else _zeigen(zielformat)
        return f"Skill {skill.name} ist für das Format {skill.format}, nicht für {gewollt}."
    if skill.stand != FREIGEGEBEN and not auch_entwurf:
        return f"Skill {skill.name} ist ein Entwurf, nicht freigegeben."
    return None


def _laden(name: object, wurzel: Path) -> tuple[Skill | None, str]:
    """Den Skill ``name`` aus der Ablage laden; sonst ``None`` und der Satz, warum nicht."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        return None, f"Skill-Name {_zeigen(name)} ist ungültig."
    if name in GESPERRTE_NAMEN:
        return None, f"{name} ist ein Wert des Hauses, kein Skill."
    ordner = skills_ordner(wurzel) / name
    if not ordner.is_dir():
        return None, f"Skill {name} fehlt in der Ablage."
    try:
        return skill_laden(ordner), ""
    except SkillFehler as fehler:
        return None, f"Skill {name} besteht die Prüfung nicht: {fehler.fehler[0] if fehler.fehler else fehler}"


def _nach_name(name: object, wurzel: Path, *, mandant: str, zielformat: str,
               auch_entwurf: bool) -> tuple[Skill | None, str]:
    """Den genannten Skill, wenn er nutzbar ist; sonst ``None`` und der Satz."""
    skill, satz = _laden(name, wurzel)
    if skill is None:
        return None, satz
    satz = nicht_nutzbar(skill, mandant=mandant, zielformat=zielformat, auch_entwurf=auch_entwurf)
    return (None, satz) if satz else (skill, "")


def _genannt(name: object, wer: str, wurzel: Path, *, mandant: str, zielformat: str, auch_entwurf: bool) -> Skill:
    """Ein genannter Skill muss nutzbar sein; sonst ``ZuordnungFehler``."""
    skill, satz = _nach_name(name, wurzel, mandant=mandant, zielformat=zielformat, auch_entwurf=auch_entwurf)
    if skill is None:
        raise ZuordnungFehler(f"{wer} nennt Skill {_nennen(name)}, er ist nicht nutzbar: {satz}")
    return skill


# --- zuordnung.json --------------------------------------------------------------------------


def _falsch(satz: str) -> ZuordnungFehler:
    return ZuordnungFehler(f"{_DATEI}: {satz}")


def _mandant_eintrag(wert: object, wo: str) -> str:
    if not isinstance(wert, str) or not MANDANT.fullmatch(_mandant(wert)):
        raise _falsch(f"{wo}: Mandant {_zeigen(wert)} erfüllt das Muster {MANDANT.pattern} nicht.")
    return _mandant(wert)


def _muster_eintrag(nummer: int, eintrag: object) -> dict:
    wo = f"muster[{nummer}]"
    if not isinstance(eintrag, dict):
        raise _falsch(f"{wo} ist kein Objekt.")
    fremd = sorted(str(k) for k in set(eintrag) - {"muster", "skill", "mandanten"})
    if fremd:
        raise _falsch(f"{wo}: unbekannter Schlüssel {_zeigen(fremd[0])}.")
    muster = eintrag.get("muster")
    if not isinstance(muster, str) or not 1 <= len(muster) <= MUSTER_MAX:
        raise _falsch(f"{wo}: muster muss ein Text mit 1 bis {MUSTER_MAX} Zeichen sein.")
    if not isinstance(eintrag.get("skill"), str):
        raise _falsch(f"{wo}: skill muss ein Skill-Name sein.")
    mandanten = eintrag.get("mandanten", [])
    if not isinstance(mandanten, list):
        raise _falsch(f"{wo}: mandanten muss eine Liste sein.")
    return {"muster": muster, "skill": eintrag["skill"],
            "mandanten": [_mandant_eintrag(m, wo) for m in mandanten]}


def _form(daten: object) -> dict:
    if not isinstance(daten, dict):
        raise _falsch("ist kein Objekt.")
    fremd = sorted(set(daten) - {"version", "muster", "standard"})
    if fremd:
        raise _falsch(f"unbekannter Schlüssel {_zeigen(fremd[0])}.")
    version = daten.get("version")
    if type(version) is not int or version != 1:
        raise _falsch("version muss 1 sein.")
    muster_liste = daten.get("muster", [])
    if not isinstance(muster_liste, list):
        raise _falsch("muster muss eine Liste sein.")
    muster = [_muster_eintrag(nummer, eintrag) for nummer, eintrag in enumerate(muster_liste)]
    standard_roh = daten.get("standard", {})
    if not isinstance(standard_roh, dict):
        raise _falsch("standard muss ein Objekt sein.")
    standard: dict[str, dict[str, str]] = {}
    for schluessel in sorted(standard_roh):
        mandant = _mandant_eintrag(schluessel, "standard")
        if mandant in standard:
            raise _falsch(f"standard nennt den Mandanten {mandant} mehrfach.")
        je_format = standard_roh[schluessel]
        if not isinstance(je_format, dict):
            raise _falsch(f"standard.{mandant} muss ein Objekt sein.")
        for format_name in sorted(je_format):
            if format_name not in FORMATE:
                raise _falsch(f"standard.{mandant}: unbekanntes Format {_zeigen(format_name)}.")
            if not isinstance(je_format[format_name], str):
                raise _falsch(f"standard.{mandant}.{format_name} muss ein Skill-Name sein.")
        standard[mandant] = dict(je_format)
    return {"version": 1, "muster": muster, "standard": standard}


def zuordnung_lesen(wurzel: Path) -> dict:
    """``zuordnung.json`` der Ablage, geprueft und mit Mandanten in der verglichenen Form (klein, ohne Rand).

    Fehlt die Datei, ist die Zuordnung leer (``{"version": 1, "muster": [], "standard": {}}``). Nicht lesbar oder
    falsche Form: ``ZuordnungFehler``. Gelesen wird wie in ``skill``: nur die echte Datei in genau dieser
    Schreibweise, hoechstens ``DATEI_MAX_BYTES``, ``utf-8-sig``, JSON ohne ``NaN``.
    """
    wurzel = Path(wurzel)
    try:
        vorhanden = {eintrag.name for eintrag in wurzel.iterdir()} & {_DATEI}
        echt = wurzel.resolve()
    except OSError as ausnahme:
        raise _falsch(f"die Ablage ist nicht lesbar ({type(ausnahme).__name__}).") from ausnahme
    if not vorhanden:
        return {"version": 1, "muster": [], "standard": {}}
    fehler, text = _datei_lesen(wurzel, echt, _DATEI, vorhanden)
    if text is None:
        raise ZuordnungFehler(fehler[0])
    fehler, daten = _json_lesen(text, _DATEI)
    if fehler:
        raise ZuordnungFehler(fehler[0])
    return _form(daten)


# --- zuordnen --------------------------------------------------------------------------------


def zuordnen(auftrag: Auftrag, *, wurzel: Path | None = None, auch_entwurf: bool = False) -> Zuordnung:
    """Den Skill fuer ``auftrag`` nach den sechs Stufen. ``wurzel`` ist sonst die Ablage; ohne Ablage
    ``Zuordnung(None, 6, "keine Ablage")``, auch wenn ein Skill genannt ist."""
    wurzel = _wurzel(wurzel)
    if wurzel is None:
        return Zuordnung(None, 6, "keine Ablage")
    mandant = _mandant_pruefen(auftrag)
    pruef = {"mandant": mandant, "zielformat": auftrag.format, "auch_entwurf": auch_entwurf}

    for stufe, wer, name in ((1, "Der Auftrag", auftrag.skill), (2, "Das Konzept", auftrag.konzept_skill)):
        if name not in (None, ""):
            return Zuordnung(_genannt(name, wer, wurzel, **pruef), stufe, f"{wer} nennt Skill {name}.")

    art = auftrag.konzept_art
    if art not in (None, ""):
        alle = [s for s in skills(wurzel) if s.art == art and nicht_nutzbar(s, **pruef) is None]
        for gruppe, passend in (("des Mandanten", [s for s in alle if _mandant(s.mandant) == mandant]),
                                (ALLGEMEIN, [s for s in alle if s.mandant == ALLGEMEIN])):
            namen = sorted(s.name for s in passend)
            if len(namen) > 1:
                raise ZuordnungFehler(f"Zur Art {_zeigen(art)} passen mehrere Skills {gruppe}: {', '.join(namen)}.")
            if namen:
                return Zuordnung(passend[0], 3, f"Das Konzept hat die Art {art}, dazu passt Skill {namen[0]}.")

    daten = zuordnung_lesen(wurzel)
    konzept_name = (auftrag.konzept_name or "").casefold()
    for eintrag in daten["muster"]:
        if mandant in eintrag["mandanten"] and fnmatch.fnmatchcase(konzept_name, eintrag["muster"].casefold()):
            wer = f"Das Muster {_zeigen(eintrag['muster'])}"
            return Zuordnung(_genannt(eintrag["skill"], wer, wurzel, **pruef), 4,
                             f"{wer} passt auf den Konzeptnamen, es nennt Skill {eintrag['skill']}.")

    name = daten["standard"].get(mandant, {}).get(auftrag.format)
    if name is not None:
        skill, satz = _nach_name(name, wurzel, **pruef)
        if skill is None:
            return Zuordnung(None, 6, f"Standard-Skill {_nennen(name)} nicht nutzbar: {satz}")
        return Zuordnung(skill, 5, f"Standard der Marke für {auftrag.format}: Skill {name}.")
    return Zuordnung(None, 6, "kein Skill")


# --- Aussehen --------------------------------------------------------------------------------


def aussehen_waehlen(auftrag: Auftrag, zuordnung: Zuordnung, *, foliensatz_marke: str | None = None,
                     wurzel: Path | None = None, auch_entwurf: bool = False) -> tuple[Skill | None, list[str]]:
    """Der Skill, dessen Stilblatt und Aussehen gilt, und Hinweise fuer den Bericht.

    Reihenfolge: ``auftrag.foliensatz``, ``foliensatz_marke``, ``zuordnung.skill``, sonst ``None`` (heutiges
    Aussehen). Ein Wert des Hauses (``GESPERRTE_NAMEN``) heisst "kein Stilblatt vorgegeben" und wird ohne Hinweis
    uebersprungen; ein nicht nutzbarer Name wird mit Hinweis uebersprungen. Der Bauplan kommt immer vom zugeordneten
    Skill; hier wird nur das Aussehen gewaehlt.
    """
    namen = [n for n in (auftrag.foliensatz, foliensatz_marke) if n not in (None, "") and n not in GESPERRTE_NAMEN]
    wurzel = _wurzel(wurzel)
    if wurzel is None and zuordnung.skill is None:
        return None, [f"Foliensatz {_nennen(n)} nicht vorgegeben: keine Ablage." for n in namen]
    pruef = {"mandant": _mandant_pruefen(auftrag), "zielformat": auftrag.format, "auch_entwurf": auch_entwurf}
    hinweise: list[str] = []
    for name in namen:
        skill, satz = (None, "keine Ablage.") if wurzel is None else _nach_name(name, wurzel, **pruef)
        if skill is not None:
            return skill, hinweise
        hinweise.append(f"Foliensatz {_nennen(name)} nicht vorgegeben: {satz}")
    if zuordnung.skill is not None:
        satz = nicht_nutzbar(zuordnung.skill, **pruef)
        if satz is None:
            return zuordnung.skill, hinweise
        hinweise.append(f"Foliensatz {zuordnung.skill.name} nicht vorgegeben: {satz}")
    return None, hinweise


# --- Meldung ---------------------------------------------------------------------------------


def freigegebene_skills(wurzel: Path | None = None) -> list[dict]:
    """Die freigegebenen Skills fuer die Markenseite: je Skill genau ``name``, ``format`` und ``fuehrt_zu`` (der Satz
    aus ``stil["fuehrt_zu"]["satz"]``), nach Name sortiert, nie Inhalte. Ohne Ablage ``[]``; mehr als ``MELDE_MAX``
    Eintraege: ``ZuordnungFehler``."""
    wurzel = _wurzel(wurzel)
    if wurzel is None:
        return []
    liste = [{"name": s.name, "format": s.format, "fuehrt_zu": str(s.stil["fuehrt_zu"]["satz"])[:FUEHRT_ZU_MAX]}
             for s in skills(wurzel) if nicht_nutzbar(s, mandant=None, zielformat=None, auch_entwurf=False) is None]
    if len(liste) > MELDE_MAX:
        raise ZuordnungFehler(f"Es gibt {len(liste)} freigegebene Skills, gemeldet werden höchstens {MELDE_MAX}.")
    return sorted(liste, key=lambda eintrag: eintrag["name"])

"""Skill-Ordner pruefen, laden und auflisten.

Ein Skill-Ordner ``<name>/`` haelt ``SKILL.md``, ``stil.json``, ``stilblatt.css`` und ``herkunft.json``; ``belege/``
und ``probe/`` sind nur in einem Entwurf erlaubt (hier nicht gelesen) und machen eine Freigabe ungueltig
(``freigabe.fremde_eintraege``). Ein Skill entsteht aus einem fremden Video und ist
deshalb fremde Eingabe: Geladen wird nur, was jede Pruefung besteht. Gelesen werden nur die vier festen Dateinamen in
genau dieser Schreibweise, nur als echte Dateien im Ordner selbst (der Ordner und keine Datei ist eine Verknuepfung)
und nur bis ``DATEI_MAX_BYTES``. Text wird mit ``utf-8-sig`` gelesen und ``\\r\\n`` zu ``\\n``; JSON ohne ``NaN`` und
``Infinity``. Der YAML-Kopf von ``SKILL.md`` ist dreifach begrenzt, bevor YAML ihn zusammensetzt: ``SKILL.md`` hat
hoechstens ``SKILL_MD_MAX`` Zeichen (vor jedem Lesen des Kopfs), keine Anker und Verweise und hoechstens
``KOPF_TIEFE_MAX`` verschachtelte Ebenen. Fremde Werte zeigt ein Satz nur gekuerzt (``_zeigen``).

Ob ein Skill freigegeben ist, entscheidet allein das Freigabe-Register der Ablage (``freigabe``), das nur der
Betreiber per Befehl im Terminal schreibt; ``stand`` in ``herkunft.json`` ist nur Auskunft und gibt nichts frei.
Nennt ``herkunft.json`` einen ``grund`` (ein mit Fehlern abgelegter Entwurf, ``annahme``), ist der Ordner nie ladbar.
Dieses Modul schreibt nichts.

``Skill.pruefsumme`` bindet das Ergebnis der Bildpruefung (``bildpruefung.bild_freigabe``) an genau den Inhalt, der
das Ergebnis bestimmt: ``GEPRUEFTE_DATEIEN`` (Anleitung an das Modell, Bauplan, Aussehen), so wie sie gelesen und
geprueft wurden. ``herkunft.json`` und ``probe/`` gehoeren nicht dazu.

Jeder Fehler ist ein Satz. Er beginnt mit ``Ordnername``, ``Ordner <name>:``, dem Dateinamen (``SKILL.md:``,
``stilblatt.css fehlt.``) oder kommt aus der Pruefung der Datei (``stil.json …``, ``Regel …``, ``herkunft.json …``).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from .ablage import ablage, skills_ordner
from .grenzen import ALLGEMEIN, GESPERRTE_NAMEN, KUERZEL, MANDANT, NAME
from .stil import stil_pruefen
from .stilblatt import kontrast_pruefen, stilblatt_pruefen

MUSTER_SKILL = Path(__file__).resolve().parent / "muster" / "muster-erklaer"
HERKUNFT_SCHEMA = Path(__file__).resolve().parent / "schema" / "herkunft.schema.json"
PFLICHT_DATEIEN = ("SKILL.md", "stil.json", "stilblatt.css", "herkunft.json")
GEPRUEFTE_DATEIEN = ("SKILL.md", "stil.json", "stilblatt.css")      # deckt die Pruefsumme, in dieser Reihenfolge
SKILL_MD_MAX = 20_000
BESCHREIBUNG_MAX = 1024
DATEI_MAX_BYTES = 256 * 1024
MELDUNG_MAX = 200
ENTWURF_MIT_GRUND = "Der Entwurf wurde mit Fehlern abgelegt und ist nicht nutzbar (herkunft.json nennt einen Grund)."
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ZEIGEN_MAX = 60
# Der Kopf braucht flache Schluessel (name, description); eine Ebene darunter erlaubt etwa metadata: {a: b} oder
# allowed-tools: [a, b] aus dem Format der Agent Skills. Tiefer ist nie noetig.
KOPF_TIEFE_MAX = 2
KOPF_ANKER = "SKILL.md: der Kopf darf keine Anker oder Verweise enthalten."


class SkillFehler(ValueError):
    """Ein Skill besteht eine Pruefung nicht; ``fehler`` haelt alle Saetze."""

    def __init__(self, fehler: list[str]) -> None:
        self.fehler = list(fehler)
        super().__init__("; ".join(self.fehler) or "Skill ungültig")


@dataclass(frozen=True)
class Skill:
    """Ein geprueft geladener Skill. ``anleitung`` ist ``SKILL.md`` ohne Kopf; ``pruefsumme`` (sha256 hex) deckt die
    ``GEPRUEFTE_DATEIEN`` so, wie ``skill_laden`` sie gelesen und geprueft hat (``pruefsumme_berechnen``). Ein von Hand
    gebauter Skill hat die leere Pruefsumme; die Bildpruefung gibt ihn dann nie frei."""

    name: str
    ordner: Path
    anleitung: str
    stil: dict
    stilblatt: str
    herkunft: dict
    pruefsumme: str = ""

    @property
    def stand(self) -> str:
        return self.herkunft["stand"]

    @property
    def herkunft_mandant(self) -> str:
        """Die Marke aus ``herkunft.json``: nur Auskunft, fuer welche Marke der Entwurf entstand. Sie ist nie die
        Marke eines Auftrags (``Auftrag.mandant``) und nie die einer Freigabe (``Freigabe.mandant``)."""
        return self.herkunft["mandant"]

    @property
    def format(self) -> str:
        return self.stil["format"]

    @property
    def art(self) -> str:
        return self.stil["fuehrt_zu"]["art"]


def _zeigen(wert: object) -> str:
    """Fremder Wert fuer einen Satz: ein Text als repr, vor dem repr auf ``_ZEIGEN_MAX`` Zeichen gekuerzt (so kostet
    auch ein riesiger Text nichts); jeder andere Wert nur als ``<Typname>``, nie sein repr (ein verschachtelter Wert
    aus fremdem YAML oder JSON koennte beim repr explodieren)."""
    if not isinstance(wert, str):
        return f"<{type(wert).__name__}>"
    text = repr(str(wert[:_ZEIGEN_MAX + 1]))
    return text if len(text) <= _ZEIGEN_MAX else text[:_ZEIGEN_MAX - 1] + "…"


def _text(text: str) -> str:
    return text.removeprefix("﻿").replace("\r\n", "\n")


def pruefsumme_berechnen(texte: Mapping[str, str]) -> str:
    """sha256 hex ueber, je Datei aus ``GEPRUEFTE_DATEIEN`` in dieser Reihenfolge, ``<dateiname>\\n<Text>\\n`` in UTF-8.
    Die Texte sind ohne BOM und mit ``\\n`` (wie ``skill_laden`` sie liest); eine fehlende Datei zaehlt als leerer
    Text. Ein Zeichen mehr in einer der drei Dateien ist eine andere Fassung."""
    summe = hashlib.sha256()
    for datei in GEPRUEFTE_DATEIEN:
        summe.update(f"{datei}\n{_text(texte.get(datei, ''))}\n".encode("utf-8"))
    return summe.hexdigest()


# --- SKILL.md -------------------------------------------------------------------------------


def _kopf_vorpruefen(kopf: str) -> str | None:
    """Liest den Kopf nur als Folge von YAML-Ereignissen (der Parser von PyYAML arbeitet ohne Rekursion) und bricht
    beim ersten Anker oder Verweis und bei mehr als ``KOPF_TIEFE_MAX`` verschachtelten Ebenen ab, bevor etwas
    zusammengesetzt wird. So kann kein Kopf ``yaml.safe_load`` (rekursiv) oder ``_zeigen`` mit einem riesigen Wert
    belasten. Gibt den Satz oder ``None`` zurueck; ungueltiges YAML meldet erst ``yaml.safe_load``."""
    tiefe = 0
    try:
        for ereignis in yaml.parse(kopf, Loader=yaml.SafeLoader):
            if isinstance(ereignis, yaml.AliasEvent) or getattr(ereignis, "anchor", None) is not None:
                return KOPF_ANKER
            if isinstance(ereignis, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                tiefe += 1
                if tiefe > KOPF_TIEFE_MAX:
                    return f"SKILL.md: der Kopf ist tiefer verschachtelt als {KOPF_TIEFE_MAX} Ebenen."
            elif isinstance(ereignis, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                tiefe -= 1
    except Exception:   # noqa: BLE001 - ungueltiges YAML meldet safe_load mit seinem Typ
        return None
    return None


def _skill_md(text: object, name: str) -> tuple[list[str], str]:
    """Fehlersaetze und Anleitung (Rumpf unter dem Kopf)."""
    if not isinstance(text, str):
        return ["SKILL.md: ist kein Text."], ""
    text = _text(text)
    if len(text) > SKILL_MD_MAX:
        return [f"SKILL.md: hat {len(text)} Zeichen, erlaubt sind höchstens {SKILL_MD_MAX}."], ""
    zeilen = text.split("\n")
    if zeilen[0].rstrip(" \t") != "---":
        return ["SKILL.md: beginnt nicht mit einer Zeile ---, der Kopf fehlt."], ""
    ende = next((i for i in range(1, len(zeilen)) if zeilen[i].rstrip(" \t") == "---"), None)
    if ende is None:
        return ["SKILL.md: der Kopf wird nicht mit einer Zeile --- geschlossen."], ""
    kopf_text = "\n".join(zeilen[1:ende])
    satz = _kopf_vorpruefen(kopf_text)
    if satz is not None:
        return [satz], ""
    try:
        kopf = yaml.safe_load(kopf_text)
    except Exception as ausnahme:   # noqa: BLE001 - die Pruefung meldet, statt zu werfen
        return [f"SKILL.md: der Kopf ist kein gültiges YAML ({type(ausnahme).__name__})."], ""
    if not isinstance(kopf, dict):
        return ["SKILL.md: der Kopf braucht die Schlüssel name und description."], ""
    fehler: list[str] = []
    kopf_name = kopf.get("name")
    if not (isinstance(kopf_name, str) and kopf_name == name):
        fehler.append(f"SKILL.md: name im Kopf ist {_zeigen(kopf_name)}, er muss gleich dem Ordnernamen "
                      f"{_zeigen(name)} sein.")
    beschreibung = kopf.get("description")
    if not isinstance(beschreibung, str) or not beschreibung.strip():
        fehler.append("SKILL.md: description im Kopf fehlt oder ist leer.")
    elif len(beschreibung) > BESCHREIBUNG_MAX:
        fehler.append(f"SKILL.md: description hat {len(beschreibung)} Zeichen, erlaubt sind 1 bis "
                      f"{BESCHREIBUNG_MAX}.")
    rumpf = "\n".join(zeilen[ende + 1:]).strip("\n")
    if not rumpf.strip():
        fehler.append("SKILL.md: unter dem Kopf steht keine Anleitung.")
    return fehler, rumpf


def skill_md_pruefen(text: str, name: str) -> list[str]:
    """Fehlersaetze zu ``SKILL.md`` eines Skills im Ordner ``name``; leer heisst gut. Wirft nie."""
    return _skill_md(text, name)[0]


# --- herkunft.json --------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _pruefer() -> Draft202012Validator:
    schema = json.loads(HERKUNFT_SCHEMA.read_text(encoding="utf-8-sig"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _meldung(fehler: ValidationError) -> str:
    """Meldung des Schemas; zu lange Texte werden nicht wiederholt, nur ihre Laenge und die Grenze genannt."""
    if fehler.validator == "maxLength" and isinstance(fehler.instance, str):
        return f"hat {len(fehler.instance)} Zeichen, erlaubt sind höchstens {fehler.validator_value}."
    if len(fehler.message) <= MELDUNG_MAX:
        return fehler.message
    return f"verletzt {fehler.validator} {json.dumps(fehler.validator_value, ensure_ascii=False)[:MELDUNG_MAX]}"


def _gemessene_stellen(stil: dict) -> list[str]:
    """Pfade aller Werte in ``stil``, die die Herkunft ``gemessen`` tragen (ohne Rekursion)."""
    stellen: list[str] = []
    offen: list[tuple[str, Any]] = [("", stil)]
    while offen:
        pfad, knoten = offen.pop()
        if isinstance(knoten, dict):
            if knoten.get("herkunft") == "gemessen":
                stellen.append(pfad or "$")
            offen += [(f"{pfad}.{k}" if pfad else str(k), v) for k, v in knoten.items()]
        elif isinstance(knoten, list):
            offen += [(f"{pfad}[{i}]", v) for i, v in enumerate(knoten)]
    return sorted(stellen)


def herkunft_pruefen(herkunft: object, stil: dict | None) -> list[str]:
    """Fehlersaetze zu ``herkunft.json``; ``stil`` (falls gelesen) fuer die Regel zu ``gemessen``. Wirft nie."""
    try:
        gefunden = sorted(_pruefer().iter_errors(herkunft),
                          key=lambda f: (tuple(str(t) for t in f.absolute_path), f.message))
        fehler = [f"herkunft.json {f.json_path}: {_meldung(f)}" for f in gefunden]
    except Exception as ausnahme:   # noqa: BLE001 - die Pruefung meldet, statt zu werfen
        return [f"herkunft.json: nicht prüfbar ({type(ausnahme).__name__})."]
    if fehler:
        return fehler
    if not isinstance(herkunft, dict):   # das Schema verlangt ein Objekt; nur zur Sicherheit
        return ["herkunft.json: ist kein Objekt."]
    if "grund" in herkunft:              # von annahme mit Fehlern abgelegt: nie nutzbar, der grund wird nicht gezeigt
        fehler.append(ENTWURF_MIT_GRUND)
    vorbild, datum, mandant = herkunft["vorbild"], herkunft["datum"], herkunft["mandant"]
    # Das Schema prueft pattern mit re.search; dort passt $ auch vor einem Zeilenumbruch am Ende.
    if vorbild is not None and not KUERZEL.fullmatch(vorbild):
        fehler.append(f"herkunft.json: vorbild {_zeigen(vorbild)} erfüllt das Muster {KUERZEL.pattern} nicht ganz.")
    if not _datum_gueltig(datum):
        fehler.append(f"herkunft.json: datum {_zeigen(datum)} ist kein gültiges Datum JJJJ-MM-TT.")
    if mandant != ALLGEMEIN and not MANDANT.fullmatch(mandant):
        fehler.append(f"herkunft.json: mandant {_zeigen(mandant)} erfüllt das Muster {MANDANT.pattern} nicht ganz.")
    if vorbild is None and isinstance(stil, dict):
        stellen = _gemessene_stellen(stil)
        if stellen:
            genannt = ", ".join(s[:_ZEIGEN_MAX] for s in stellen[:3]) + (", …" if len(stellen) > 3 else "")
            fehler.append(f"herkunft.json: ohne vorbild darf kein Wert in stil.json die Herkunft gemessen tragen "
                          f"({genannt}).")
    return fehler


def _datum_gueltig(datum: str) -> bool:
    if not _DATUM.fullmatch(datum):
        return False
    try:
        datetime.date.fromisoformat(datum)
    except ValueError:
        return False
    return True


# --- Ordner ---------------------------------------------------------------------------------


def _name_pruefen(name: str) -> list[str]:
    if not NAME.fullmatch(name):
        return [f"Ordnername {_zeigen(name)} erfüllt das Muster {NAME.pattern} nicht (klein, Ziffern, - und _, "
                "höchstens 40 Zeichen)."]
    if name in GESPERRTE_NAMEN:
        return [f"Ordnername {name} ist gesperrt, er ist ein Wert des Hauses für foliensatz."]
    return []


def _datei_lesen(ordner: Path, echt: Path, datei: str, vorhanden: set[str]) -> tuple[list[str], str | None]:
    """Eine Pflichtdatei als Text, nur als echte Datei im Ordner und nur bis ``DATEI_MAX_BYTES``."""
    if datei not in vorhanden:
        return [f"{datei} fehlt."], None
    pfad = ordner / datei
    try:
        if pfad.is_symlink() or pfad.resolve() != echt / datei:
            return [f"{datei}: ist eine Verknüpfung, gelesen werden nur echte Dateien im Skill-Ordner."], None
        if not pfad.is_file():
            return [f"{datei}: ist keine Datei."], None
        with pfad.open("rb") as datei_strom:
            daten = datei_strom.read(DATEI_MAX_BYTES + 1)
    except OSError as ausnahme:
        return [f"{datei}: nicht lesbar ({type(ausnahme).__name__})."], None
    if len(daten) > DATEI_MAX_BYTES:
        return [f"{datei}: ist größer als {DATEI_MAX_BYTES} Bytes."], None
    try:
        return [], _text(daten.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return [f"{datei}: ist kein gültiges UTF-8."], None


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def _json_lesen(text: str, datei: str) -> tuple[list[str], object]:
    try:
        return [], json.loads(text, parse_constant=_keine_konstante)
    except json.JSONDecodeError as ausnahme:
        return [f"{datei}: ist kein gültiges JSON (Zeile {ausnahme.lineno}, Spalte {ausnahme.colno})."], None
    except ValueError as ausnahme:
        return [f"{datei}: ist kein gültiges JSON ({ausnahme})."], None
    except RecursionError:
        return [f"{datei}: ist kein gültiges JSON (zu tief verschachtelt)."], None


def _ordner_lesen(ordner: Path) -> tuple[list[str], Skill | None]:
    ordner = Path(ordner)
    name = ordner.name
    fehler = _name_pruefen(name)
    try:
        if not ordner.is_dir():
            return fehler + [f"Ordner {_zeigen(name)}: fehlt oder ist kein Ordner."], None
        echt = ordner.resolve()
        if echt != ordner.parent.resolve() / name:
            return fehler + [f"Ordner {_zeigen(name)}: ist eine Verknüpfung, geladen wird nur ein echter Ordner."], None
        vorhanden = {eintrag.name for eintrag in ordner.iterdir()}
    except OSError as ausnahme:
        return fehler + [f"Ordner {_zeigen(name)}: nicht lesbar ({type(ausnahme).__name__})."], None

    texte: dict[str, str] = {}
    for datei in PFLICHT_DATEIEN:
        satz, text = _datei_lesen(ordner, echt, datei, vorhanden)
        fehler += satz
        if text is not None:
            texte[datei] = text

    anleitung = ""
    if "SKILL.md" in texte:
        satz, anleitung = _skill_md(texte["SKILL.md"], name)
        fehler += satz
    stil: object = None
    stil_gut = False
    if "stil.json" in texte:
        satz, stil = _json_lesen(texte["stil.json"], "stil.json")
        if not satz:
            satz = stil_pruefen(stil)
            stil_gut = not satz
        fehler += satz
    css = texte.get("stilblatt.css")
    if css is not None:
        fehler += stilblatt_pruefen(css)
        if stil_gut and isinstance(stil, dict):          # Kontrast nur, wenn stil.json bestanden hat
            fehler += kontrast_pruefen(css, stil["aussehen"])
    herkunft: object = None
    if "herkunft.json" in texte:
        satz, herkunft = _json_lesen(texte["herkunft.json"], "herkunft.json")
        fehler += satz or herkunft_pruefen(herkunft, stil if isinstance(stil, dict) else None)

    if fehler or not (isinstance(stil, dict) and isinstance(herkunft, dict) and css is not None):
        return fehler or [f"Ordner {_zeigen(name)}: nicht vollständig gelesen."], None
    return [], Skill(name=name, ordner=ordner, anleitung=anleitung, stil=stil, stilblatt=css, herkunft=herkunft,
                     pruefsumme=pruefsumme_berechnen(texte))


def skill_pruefen(ordner: Path) -> list[str]:
    """Alle Fehlersaetze zum Skill-Ordner; leer heisst gut. Wirft nie."""
    try:
        return _ordner_lesen(ordner)[0]
    except Exception as ausnahme:   # noqa: BLE001 - die Pruefung meldet, statt zu werfen
        return [f"Ordner {_zeigen(Path(ordner).name)}: nicht prüfbar ({type(ausnahme).__name__})."]


def skill_laden(ordner: Path) -> Skill:
    """Den Skill im Ordner laden; besteht er eine Pruefung nicht, ``SkillFehler`` mit allen Saetzen."""
    try:
        fehler, skill = _ordner_lesen(ordner)
    except Exception as ausnahme:   # noqa: BLE001 - jeder Fehler beim Lesen heisst: nicht ladbar
        satz = f"Ordner {_zeigen(Path(ordner).name)}: nicht prüfbar ({type(ausnahme).__name__})."
        raise SkillFehler([satz]) from ausnahme
    if skill is None:
        raise SkillFehler(fehler)
    return skill


def skills(wurzel: Path | None = None) -> list[Skill]:
    """Alle gueltigen Skills unter ``<wurzel>/skills/``, nach Name sortiert. ``wurzel`` ist sonst die Ablage; ohne
    Ablage ``[]``. Ungueltige Skills und lose Dateien fallen still weg. Wirft nie."""
    try:
        wurzel = ablage() if wurzel is None else Path(wurzel)
        if wurzel is None:
            return []
        ordner = skills_ordner(wurzel)
        if not ordner.is_dir():
            return []
        eintraege = sorted(ordner.iterdir())
    except Exception:   # noqa: BLE001 - die Liste ist dann leer
        return []
    gefunden: list[Skill] = []
    for eintrag in eintraege:
        try:
            if eintrag.is_dir():
                gefunden.append(skill_laden(eintrag))
        except Exception:   # noqa: BLE001 - ungueltige Skills fallen weg
            continue
    return sorted(gefunden, key=lambda s: s.name)

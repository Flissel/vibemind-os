"""Freigabe-Register der Video-Skills: die eine Sperre, die der Betreiber selbst haelt.

Freigegeben ist ein Skill nur durch einen Eintrag im Register der Ablage (``ablage.freigaben_datei``), den der
Betreiber mit dem Befehl aus ``freigabe_befehl`` schreibt. Ein Eintrag deckt genau eine Fassung und nennt eine Marke
(oder ``allgemein``). Er gilt nur, solange alles zutrifft (``freigabe_stand``): Der Ordner
``<Ablage>/skills/<name>/`` hat genau die Pruefsumme des Eintrags (``Skill.pruefsumme``, frisch von der Platte
gerechnet), haelt nur die vier Dateien eines Skills (``fremde_eintraege``) und die Bildpruefung erlaubt genau diese
Fassung (``bildpruefung.bild_freigabe`` ohne Marke: mindestens ein bestandenes, aktuelles Ergebnis irgendeiner
Marke). Die Freigabe ist nicht an die Marke einer Probe gebunden (Entscheidung der Projektleitung); fuer welche Marke
ein Auftrag einen Skill nutzen darf, entscheidet die Zuordnung je Auftrag mit dem Ergebnis dieser Marke.

``herkunft.json`` ist Auskunft, woher der Entwurf kam, und entscheidet nichts; ein ``stand: freigegeben`` dort gilt
nicht. Ein kopierter Ordner bringt keine Freigabe mit: Das Register liegt in der Wurzel der Ablage, nie im
Skill-Ordner, und ein Eintrag gilt nur fuer den Ordner unter ``skills/`` derselben Ablage.

Form des Registers, nichts sonst: ``{"version": 1, "freigaben": {"<skill>": {"mandant", "pruefsumme", "datum"}}}``.
Gelesen wird es wie die Dateien eines Skills: nur die echte Datei in genau dieser Schreibweise, hoechstens
``REGISTER_MAX_BYTES``, ``utf-8-sig``, JSON ohne ``NaN`` und ohne doppelte Schluessel. Was sich nicht lesen laesst,
ist ein ``FreigabeFehler`` mit dem Satz ``Die Freigaben sind nicht lesbar: <grund>``; solange gilt keine Freigabe,
und die Datei wird nicht ueberschrieben. Einzige Ausnahme: Ist nur ein Eintrag ungueltig, nimmt ``zuruecknehmen``
genau diesen auf Befehl des Betreibers heraus.

Geschrieben wird das Register nur hier (``freigeben``, ``zuruecknehmen``), ganz oder gar nicht: in eine Nachbardatei,
die dann mit ``os.replace`` an die Stelle tritt. Unmittelbar davor wird das Register noch einmal gelesen; sind seine
Bytes nicht mehr die gelesenen (geaendert, angelegt, verschwunden), wird nichts geschrieben. Ein Schloss gibt es nicht:
das kleine Fenster zwischen diesem Lesen und ``os.replace`` bleibt. ``freigeben`` laedt den Skill frisch von der
Platte; die Pruefsumme wird im Augenblick der Freigabe neu gerechnet und muss genau die sein, die der Betreiber in der
Vorschau gesehen hat (``vorschau_mit_summe``, ``erwartet``).

Alles, was ein Mensch zu sehen bekommt (``vorschau``, ``uebersicht``, die Ausgabe des Befehls), geht durch
``anzeige``: Steuer- und Formatzeichen werden als ``U+XXXX`` sichtbar, kein Wert bricht eine Zeile. Gespeichert und
verglichen wird ungefiltert.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .ablage import ABLAGE_VAR, ablage, freigaben_datei, skills_ordner
from .bildpruefung import (ERGEBNIS_DATEI, ERGEBNIS_MAX_BYTES, WOMIT_SCHLUESSEL, bild_freigabe, bild_stand,
                           ergebnis_ordner)
from .grenzen import ALLGEMEIN, MANDANT, NAME
from .skill import GEPRUEFTE_DATEIEN, Skill, SkillFehler, skill_laden

VERSION = 1
REGISTER_MAX_BYTES = 256 * 1024
GRUND_MAX = 200
KURZ = 12                                       # Zeichen einer Pruefsumme in der Vorschau
NICHT_LESBAR = "Die Freigaben sind nicht lesbar: "
ERLAUBTE_DATEIEN = (*GEPRUEFTE_DATEIEN, "herkunft.json")      # alles, was ein freigegebener Skill-Ordner haelt
_EINTRAG_SCHLUESSEL = {"mandant", "pruefsumme", "datum"}
_PRUEFSUMME = re.compile(r"[0-9a-f]{64}")
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_HEX_KURZ = re.compile(r"[0-9a-f]{1,%d}" % KURZ)
_SICHER = re.compile(r"[A-Za-z0-9._-]{1,60}")      # ein Name, der so wie er ist in einem Satz stehen darf
_ZEIGEN_MAX = 60
_STRICH = "–"
# Unicode-Kategorien, die nie roh angezeigt werden: dieselben wie katalog.messen._STEUERZEICHEN, dazu Co und Cn;
# eigene Liste, damit die Skills nicht vom Katalog abhaengen. Sichtbar als U+XXXX wie in den Saetzen des Stilblatts.
ANZEIGE_KATEGORIEN = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")


class FreigabeFehler(ValueError):
    """Eine Freigabe ist nicht moeglich oder das Register nicht lesbar; ``fehler`` haelt alle Saetze."""

    def __init__(self, fehler: list[str]) -> None:
        self.fehler = list(fehler)
        super().__init__("; ".join(self.fehler) or "Freigabe nicht möglich.")


@dataclass(frozen=True)
class Vorschau:
    """Was der Betreiber vor einer Freigabe sieht: die Zeilen (schon durch ``anzeige``) und die volle Pruefsumme
    (64 Zeichen) des Skills, den die Vorschau geladen hat. Gezeigt werden nur ``KURZ`` Zeichen davon; die volle
    Summe geht als ``erwartet`` an ``freigeben``."""

    zeilen: tuple[str, ...]
    pruefsumme: str


@dataclass(frozen=True)
class Freigabe:
    """Ein Eintrag im Register: der Skill, die Marke (oder ``allgemein``), die Pruefsumme der freigegebenen Fassung
    und das Datum der Freigabe (``JJJJ-MM-TT``)."""

    skill: str
    mandant: str
    pruefsumme: str
    datum: str


# --- Saetze -----------------------------------------------------------------------------------


def anzeige(text: str) -> str:
    """``text`` fuer die Anzeige: jedes Zeichen der ``ANZEIGE_KATEGORIEN`` (Steuerzeichen samt ``\\n`` und ``\\r``,
    Formatzeichen wie Richtungswechsel und Zero-Width, Surrogate, private und nicht vergebene Zeichen, Zeilen- und
    Absatztrenner) wird ``U+XXXX``. Damit bricht kein Wert eine Zeile und keiner steuert das Terminal. Alles andere
    bleibt; zweimal angewandt aendert nichts mehr. Nur fuer die Anzeige: gespeichert und verglichen wird ungefiltert."""
    return "".join(f"U+{ord(z):04X}" if unicodedata.category(z) in ANZEIGE_KATEGORIEN else z for z in str(text))


def _zeigen(wert: object) -> str:
    """Fremder Wert fuer einen Satz: als repr, gekuerzt."""
    text = repr(wert)
    return text if len(text) <= _ZEIGEN_MAX else text[:_ZEIGEN_MAX - 1] + "…"


def _kurz(text: str, grenze: int) -> str:
    """Leerraum zusammengezogen (keine Zeilenumbrueche), hoechstens ``grenze`` Zeichen."""
    text = " ".join(str(text).split())
    return text if len(text) <= grenze else text[:grenze - 1] + "…"


def _nennen(name: object) -> str:
    """Ein Name, wie er ist, wenn er nur harmlose Zeichen hat; sonst gekuerzt als repr."""
    return name if isinstance(name, str) and _SICHER.fullmatch(name) else _zeigen(name)


def _skill_name(skill: object) -> str:
    name = getattr(skill, "name", None)
    return name if isinstance(name, str) and NAME.fullmatch(name) else "?"


def _nicht_lesbar(grund: str) -> FreigabeFehler:
    return FreigabeFehler([NICHT_LESBAR + _kurz(grund, GRUND_MAX)])


def _keine_ablage(wurzel: Path | None) -> str:
    if wurzel is None:
        return f"Keine Ablage: {ABLAGE_VAR} fehlt oder zeigt auf keinen Ordner."
    return "Die übergebene Ablage ist kein Ordner."


# --- lesen ------------------------------------------------------------------------------------


def _ort(wurzel: Path | None) -> Path | None:
    return ablage() if wurzel is None else Path(wurzel)


def _roh(ort: Path) -> bytes | None:
    """Die Bytes des Registers oder ``None``, wenn es fehlt. Gelesen wird nur die echte Datei in genau dieser
    Schreibweise; alles andere ist ``FreigabeFehler``. Liegt in der Ablage eine Datei, deren Name sich nur in Gross-
    und Kleinschreibung unterscheidet (``Freigaben.json``), ist das Register nicht lesbar: Auf einer Platte ohne
    Unterschied der Schreibweise waere sie dieselbe Datei, und ueberschrieben wird sie nie. Verglichen wird mit dem
    Verzeichnis, nicht mit ``exists``."""
    datei = freigaben_datei(ort)
    try:
        if not ort.is_dir():
            return None
        namen = [eintrag.name for eintrag in ort.iterdir()]
        anders = sorted(n for n in namen if n != datei.name and n.casefold() == datei.name.casefold())
        if anders:
            raise _nicht_lesbar(f"{_nennen(anders[0])} hat nicht genau die Schreibweise {datei.name}.")
        if datei.name not in namen:
            return None
        if datei.is_symlink() or datei.resolve() != ort.resolve() / datei.name:
            raise _nicht_lesbar(f"{datei.name} ist eine Verknüpfung, gelesen wird nur eine echte Datei.")
        if not datei.is_file():
            raise _nicht_lesbar(f"{datei.name} ist keine Datei.")
        with datei.open("rb") as strom:
            roh = strom.read(REGISTER_MAX_BYTES + 1)
    except OSError as ausnahme:
        raise _nicht_lesbar(f"{datei.name} ({type(ausnahme).__name__}).") from ausnahme
    if len(roh) > REGISTER_MAX_BYTES:
        raise _nicht_lesbar(f"{datei.name} ist größer als {REGISTER_MAX_BYTES} Bytes.")
    return roh


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def _ohne_doppelte(paare: list[tuple[str, object]]) -> dict:
    daten: dict = {}
    for schluessel, wert in paare:
        if schluessel in daten:
            raise ValueError(f"der Schlüssel {_zeigen(schluessel)} steht doppelt")
        daten[schluessel] = wert
    return daten


def _json(roh: bytes) -> object:
    try:
        text = roh.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError as ausnahme:
        raise _nicht_lesbar("kein gültiges UTF-8.") from ausnahme
    try:
        return json.loads(text, parse_constant=_keine_konstante, object_pairs_hook=_ohne_doppelte)
    except json.JSONDecodeError as ausnahme:
        raise _nicht_lesbar(f"kein gültiges JSON (Zeile {ausnahme.lineno}, Spalte {ausnahme.colno}).") from ausnahme
    except ValueError as ausnahme:
        raise _nicht_lesbar(f"kein gültiges JSON ({ausnahme}).") from ausnahme
    except RecursionError as ausnahme:
        raise _nicht_lesbar("kein gültiges JSON (zu tief verschachtelt).") from ausnahme


def _marke_gueltig(marke: object) -> bool:
    """Eine Marke in der Form des Registers: ``allgemein`` oder ganz nach ``grenzen.MANDANT``, nur ASCII."""
    return isinstance(marke, str) and marke.isascii() and (marke == ALLGEMEIN or MANDANT.fullmatch(marke) is not None)


def _datum_gueltig(datum: object) -> bool:
    if not (isinstance(datum, str) and _DATUM.fullmatch(datum)):
        return False
    try:
        date.fromisoformat(datum)
    except ValueError:
        return False
    return True


def _eintrag(name: str, wert: object) -> Freigabe:
    if not NAME.fullmatch(name):
        raise _nicht_lesbar(f"Skill-Name {_zeigen(name)} erfüllt das Muster {NAME.pattern} nicht.")
    wo = f"Eintrag {name}"
    if not isinstance(wert, dict) or set(wert) != _EINTRAG_SCHLUESSEL:
        raise _nicht_lesbar(f"{wo}: erlaubt sind genau die Schlüssel mandant, pruefsumme und datum.")
    mandant, summe, datum = wert["mandant"], wert["pruefsumme"], wert["datum"]
    if not _marke_gueltig(mandant):
        raise _nicht_lesbar(f"{wo}: Marke {_zeigen(mandant)} ist ungültig.")
    if not (isinstance(summe, str) and _PRUEFSUMME.fullmatch(summe)):
        raise _nicht_lesbar(f"{wo}: pruefsumme muss aus 64 kleinen Hex-Zeichen bestehen.")
    if not _datum_gueltig(datum):
        raise _nicht_lesbar(f"{wo}: datum {_zeigen(datum)} ist kein gültiges Datum JJJJ-MM-TT.")
    return Freigabe(skill=name, mandant=mandant, pruefsumme=summe, datum=datum)


def _form(daten: object) -> dict[str, Freigabe]:
    freigaben = _rahmen(daten)
    return {name: _eintrag(name, freigaben[name]) for name in sorted(freigaben)}


def _rahmen(daten: object) -> dict:
    """Die Huelle des Registers (Objekt mit genau ``version`` 1 und dem Objekt ``freigaben``); gibt ``freigaben``
    ungeprueft zurueck, sonst ``FreigabeFehler``."""
    if not isinstance(daten, dict):
        raise _nicht_lesbar("ist kein Objekt.")
    if set(daten) != {"version", "freigaben"}:
        raise _nicht_lesbar("erlaubt sind genau die Schlüssel version und freigaben.")
    version = daten["version"]
    if type(version) is not int or version != VERSION:
        raise _nicht_lesbar(f"version muss {VERSION} sein.")
    freigaben = daten["freigaben"]
    if not isinstance(freigaben, dict):
        raise _nicht_lesbar("freigaben muss ein Objekt sein.")
    return freigaben


def freigaben_lesen(wurzel: Path | None = None) -> dict[str, Freigabe]:
    """Das Register der Ablage ``wurzel`` (ohne: die Ablage aus der Umgebung), nach Skill-Name sortiert. Fehlt die
    Datei (oder die Ablage), ``{}``. Nicht lesbar, Verknuepfung, groesser als ``REGISTER_MAX_BYTES`` oder falsche
    Form: ``FreigabeFehler`` mit genau einem Satz ``Die Freigaben sind nicht lesbar: <grund>`` (Grund hoechstens
    ``GRUND_MAX`` Zeichen)."""
    ort = _ort(wurzel)
    if ort is None:
        return {}
    return _lesen(ort)[1]


def _lesen(ort: Path) -> tuple[bytes | None, dict[str, Freigabe]]:
    """Die gelesenen Bytes (``None``: das Register fehlt) und die Eintraege; ``FreigabeFehler`` wie
    ``freigaben_lesen``. Die Bytes braucht ``_schreiben``, um vor dem Ersetzen zu sehen, ob jemand dazwischen kam."""
    roh = _roh(ort)
    return roh, ({} if roh is None else _form(_json(roh)))


# --- Stand eines Skills -----------------------------------------------------------------------


def fremde_eintraege(ordner: Path) -> list[str]:
    """Namen im Skill-Ordner ausser ``GEPRUEFTE_DATEIEN`` und ``herkunft.json``, sortiert. Auch ``probe`` und
    ``belege`` sind fremd: Ein freigegebener Skill-Ordner haelt genau die vier Dateien, die Bilder der Probe liegen
    in der Wurzel der Ablage. ``OSError``, wenn der Ordner nicht lesbar ist."""
    return sorted(eintrag.name for eintrag in Path(ordner).iterdir() if eintrag.name not in ERLAUBTE_DATEIEN)


def freigabe_stand(skill: Skill, wurzel: Path | None = None) -> tuple[Freigabe | None, str | None]:
    """``(Freigabe, None)``, wenn ``skill`` gueltig freigegeben ist, sonst ``(None, Satz)``. Wirft nie.

    Gueltig nur, wenn alles zutrifft: ein Eintrag unter ``skill.name`` im Register der Ablage ``wurzel`` (ohne: die
    Ablage aus der Umgebung); ``skill`` liegt genau in ``<wurzel>/skills/<name>/``; ``eintrag.pruefsumme`` gleicht
    ``skill.pruefsumme`` und der Pruefsumme des frisch geladenen Ordners; ``stil``, ``stilblatt`` und ``anleitung``
    von ``skill`` gleichen denen des frisch geladenen Skills; ``fremde_eintraege`` ist leer;
    ``bild_freigabe(skill, wurzel) is None``. Saetze: ``Skill <name> ist ein Entwurf, nicht freigegeben.`` (auch: ein
    Ordner an einem anderen Ort), ``Skill <name>: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert.``
    (auch: der Ordner laesst sich nicht mehr laden), ``Skill <name>: Die Freigabe gilt nicht mehr, im Ordner liegt
    <datei>.``, ``Skill <name>: Die Freigabe gilt nicht mehr: <Satz von bild_freigabe>`` oder ``Die Freigaben sind
    nicht lesbar: <grund>`` (dann gilt keine Freigabe)."""
    name = _skill_name(skill)
    entwurf = f"Skill {name} ist ein Entwurf, nicht freigegeben."
    geaendert = f"Skill {name}: Die Freigabe gilt nicht mehr, der Skill wurde danach geändert."
    try:
        ort = _ort(wurzel)
        try:
            eintraege = {} if ort is None else freigaben_lesen(ort)
        except FreigabeFehler as fehler:
            return None, fehler.fehler[0]
        eintrag = eintraege.get(name)
        if eintrag is None or ort is None:
            return None, entwurf
        ordner = skills_ordner(ort) / name
        if Path(skill.ordner).resolve() != ordner.resolve():
            return None, entwurf
        if eintrag.pruefsumme != skill.pruefsumme:
            return None, geaendert
        try:
            frisch = skill_laden(ordner)
        except SkillFehler:
            return None, geaendert
        if frisch.pruefsumme != eintrag.pruefsumme:
            return None, geaendert
        # ein Skill im Speicher, der nicht mehr der auf der Platte ist (dieselbe Pruefsumme, andere Werte)
        if skill.stil != frisch.stil or skill.stilblatt != frisch.stilblatt or skill.anleitung != frisch.anleitung:
            return None, geaendert
        fremd = fremde_eintraege(ordner)
        if fremd:
            return None, f"Skill {name}: Die Freigabe gilt nicht mehr, im Ordner liegt {_nennen(fremd[0])}."
        satz = bild_freigabe(frisch, ort)
        if satz is not None:
            return None, f"Skill {name}: Die Freigabe gilt nicht mehr: {satz}"
        return eintrag, None
    except Exception:   # noqa: BLE001 - der Stand meldet, statt zu werfen; was sich nicht pruefen laesst, gilt nicht
        return None, geaendert


# --- freigeben --------------------------------------------------------------------------------


def _marke(mandant: object) -> str | None:
    """Die Marke in der Form des Registers (ohne Rand, klein) oder ``None``. Nicht-ASCII wird vor dem Kleinschreiben
    abgelehnt, sonst faltete ``lower`` Doppelgaenger zusammen."""
    if not isinstance(mandant, str):
        return None
    rein = mandant.strip()
    if not rein or not rein.isascii():
        return None
    rein = rein.lower()
    return rein if _marke_gueltig(rein) else None


def _pruefen(name: object, mandant: object,
             wurzel: Path | None) -> tuple[Path, Skill, str, bytes | None, dict[str, Freigabe]]:
    """Alles, was vor einer Freigabe gelten muss; sonst ``FreigabeFehler`` mit allen Saetzen. Gibt Ablage, frisch
    geladenen Skill, Marke, die gelesenen Bytes des Registers und die heutigen Eintraege zurueck."""
    fehler: list[str] = []
    name_gut = isinstance(name, str) and NAME.fullmatch(name) is not None
    if not name_gut:
        fehler.append(f"Skill-Name {_zeigen(name)} erfüllt das Muster {NAME.pattern} nicht.")
    marke = _marke(mandant)
    if marke is None:
        fehler.append(f"Marke {_zeigen(mandant)} ist ungültig: erlaubt ist {ALLGEMEIN} oder eine Kennung nach dem "
                      f"Muster {MANDANT.pattern}, nur ASCII.")
    ort = _ort(wurzel)
    if ort is None or not ort.is_dir():
        raise FreigabeFehler([*fehler, _keine_ablage(ort)])
    roh: bytes | None = None
    eintraege: dict[str, Freigabe] = {}
    try:
        roh, eintraege = _lesen(ort)
    except FreigabeFehler as unlesbar:
        fehler += unlesbar.fehler
    if not name_gut:
        raise FreigabeFehler(fehler)
    ordner = skills_ordner(ort) / str(name)
    try:
        skill = skill_laden(ordner)
    except SkillFehler as ungueltig:
        raise FreigabeFehler([*fehler, *(f"Skill {name}: {satz}" for satz in ungueltig.fehler)]) from ungueltig
    try:
        fremd = fremde_eintraege(ordner)
    except OSError as ausnahme:
        fremd = []
        fehler.append(f"Skill {name}: der Ordner ist nicht lesbar ({type(ausnahme).__name__}).")
    fehler += [f"Skill {name}: im Ordner liegt {_nennen(datei)}; ein freigegebener Skill-Ordner hält nur "
               f"{', '.join(ERLAUBTE_DATEIEN)}." for datei in fremd]
    satz = bild_freigabe(skill, ort)
    if satz is not None:
        fehler.append(satz)
    if fehler or marke is None:
        raise FreigabeFehler(fehler)
    return ort, skill, marke, roh, eintraege


ANDERE_SEITE = ("Die Freigaben wurden inzwischen von anderer Seite geändert; nichts geschrieben, bitte noch einmal "
                "versuchen.")


def _noch_gelesen(ort: Path, vorher: bytes | None) -> bool:
    """Sind die Bytes des Registers noch genau ``vorher`` (``None``: es fehlte und fehlt noch)?"""
    try:
        return _roh(ort) == vorher
    except FreigabeFehler:
        return False


def _schreiben(ort: Path, eintraege: dict[str, Freigabe], vorher: bytes | None) -> None:
    """Das ganze Register in eine Nachbardatei schreiben und sie mit ``os.replace`` an die Stelle setzen: Schluessel
    sortiert, ``ensure_ascii=False``, Einzug 2, ``\\n`` am Ende. Unmittelbar vor ``os.replace`` wird das Register noch
    einmal gelesen; sind seine Bytes nicht mehr ``vorher`` (die beim Pruefen gelesenen, ``None``: es fehlte), wird
    nichts ersetzt (``FreigabeFehler`` mit ``ANDERE_SEITE``). Scheitert etwas, bleibt die alte Datei, wie sie war, und
    die Nachbardatei wird entfernt (``FreigabeFehler``)."""
    datei = freigaben_datei(ort)
    daten = {"version": VERSION, "freigaben": {
        name: {"mandant": f.mandant, "pruefsumme": f.pruefsumme, "datum": f.datum} for name, f in eintraege.items()}}
    text = json.dumps(daten, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    neu: str | None = None
    try:
        griff, neu = tempfile.mkstemp(dir=ort, prefix=f".{datei.name}.", suffix=".neu")
        with os.fdopen(griff, "w", encoding="utf-8", newline="\n") as strom:
            strom.write(text)
            strom.flush()
            os.fsync(strom.fileno())
        if not _noch_gelesen(ort, vorher):
            raise FreigabeFehler([ANDERE_SEITE])
        os.replace(neu, datei)
        neu = None
    except OSError as ausnahme:
        raise FreigabeFehler([f"Die Freigaben konnten nicht geschrieben werden ({type(ausnahme).__name__}); die "
                              "bisherige Datei bleibt unverändert."]) from ausnahme
    finally:
        if neu is not None:
            with contextlib.suppress(OSError):
                os.unlink(neu)


def freigeben(name: str, mandant: str, *, heute: date, erwartet: str, wurzel: Path | None = None) -> Freigabe:
    """Den Skill ``name`` fuer die Marke ``mandant`` (oder ``allgemein``) freigeben, genau in der Fassung, die der
    Betreiber gesehen hat: ``erwartet`` ist die volle Pruefsumme aus ``vorschau_mit_summe`` (Pflicht, ohne Vorgabe).
    Ist ``erwartet`` nicht genau 64 kleine Hex-Zeichen, oder ist die Pruefsumme des frisch geladenen Skills eine
    andere, ``FreigabeFehler`` und nichts wird geschrieben. Verlangt ausserdem: ``name`` ganz nach ``grenzen.NAME``;
    Marke nach ``strip`` und klein
    ``allgemein`` oder ganz nach ``grenzen.MANDANT``, nur ASCII; ``skill_laden`` ohne Fehler; keine
    ``fremde_eintraege``; ``bild_freigabe(skill, wurzel) is None`` (mindestens ein bestandenes, aktuelles Ergebnis
    irgendeiner Marke; die Freigabe wird nicht an die Marke einer Probe gebunden); ein lesbares Register. Sonst
    ``FreigabeFehler`` mit allen Saetzen, und nichts wird geschrieben. Ersetzt einen vorhandenen Eintrag desselben
    Namens und laesst alle anderen unveraendert. Ruft nur der Befehl des Betreibers."""
    if not isinstance(heute, date):
        raise FreigabeFehler(["Das Datum der Freigabe fehlt: heute muss ein Datum sein."])
    if not (isinstance(erwartet, str) and _PRUEFSUMME.fullmatch(erwartet)):
        raise FreigabeFehler(["Die erwartete Prüfsumme muss aus 64 kleinen Hex-Zeichen bestehen, nichts geschrieben."])
    ort, skill, marke, roh, eintraege = _pruefen(name, mandant, wurzel)
    if skill.pruefsumme != erwartet:
        raise FreigabeFehler([f"Skill {skill.name} wurde seit der Vorschau geändert, nichts geschrieben."])
    eintrag = Freigabe(skill=skill.name, mandant=marke, pruefsumme=skill.pruefsumme,
                       datum=date(heute.year, heute.month, heute.day).isoformat())
    _schreiben(ort, {**eintraege, skill.name: eintrag}, roh)
    return eintrag


def zuruecknehmen(name: str, *, wurzel: Path | None = None) -> bool:
    """Den Eintrag ``name`` aus dem Register entfernen; ``False``, wenn es keinen gibt. Geschrieben wird wie bei
    ``freigeben``. Der genannte Eintrag selbst darf ungueltig sein (etwa eine Marke, die das Muster nicht mehr
    erfuellt): so kommt der Betreiber aus einem Register heraus, das nur dieser eine Eintrag unlesbar macht. Alles
    andere muss lesbar sein wie bei ``freigaben_lesen`` (Datei, JSON, Huelle, jeder andere Eintrag); sonst bleibt das
    Register unberuehrt (``FreigabeFehler``). Ruft nur der Befehl des Betreibers."""
    ort = _ort(wurzel)
    if ort is None or not ort.is_dir():
        raise FreigabeFehler([_keine_ablage(ort)])
    roh = _roh(ort)
    if roh is None:
        return False
    freigaben = _rahmen(_json(roh))
    genannt = isinstance(name, str) and name in freigaben
    rest = {n: _eintrag(n, freigaben[n]) for n in sorted(freigaben) if not (genannt and n == name)}
    if not genannt:
        return False
    _schreiben(ort, rest, roh)
    return True


# --- fuer den Betreiber -----------------------------------------------------------------------


def _womit_kurz(ort: Path, name: str, mandant: str) -> dict[str, str]:
    """Kurzform (erste ``KURZ`` Zeichen) von ``womit`` aus dem Ergebnis der Marke; ein Strich, wo nichts Lesbares
    steht. Nur Anzeige: wirft nie."""
    kurz = {schluessel: _STRICH for schluessel in WOMIT_SCHLUESSEL}
    try:
        datei = ergebnis_ordner(ort, name, mandant) / ERGEBNIS_DATEI
        if datei.is_symlink() or not datei.is_file():
            return kurz
        with datei.open("rb") as strom:
            roh = strom.read(ERGEBNIS_MAX_BYTES + 1)
        if len(roh) > ERGEBNIS_MAX_BYTES:
            return kurz
        daten = json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante)
    except Exception:   # noqa: BLE001 - nur Anzeige: was nicht lesbar ist, zeigt einen Strich
        return kurz
    womit = daten.get("womit") if isinstance(daten, dict) else None
    if not isinstance(womit, dict):
        return kurz
    for schluessel in WOMIT_SCHLUESSEL:
        wert = womit.get(schluessel)
        if isinstance(wert, str) and _HEX_KURZ.fullmatch(wert[:KURZ]):
            kurz[schluessel] = wert[:KURZ]
    return kurz


def _zugeordnete_marken(ort: Path, name: str) -> tuple[set[str], str | None]:
    """Die Marken, denen die Zuordnung der Ablage den Skill ``name`` zuordnet (Muster und Standard), und ein Satz,
    falls sie nicht lesbar ist. Wirft nie."""
    # spaet importiert: zuordnung importiert dieses Modul
    from .zuordnung import ZuordnungFehler, zuordnung_lesen
    try:
        daten = zuordnung_lesen(ort)
    except ZuordnungFehler as fehler:
        return set(), f"Zuordnung nicht lesbar: {_kurz(str(fehler), GRUND_MAX)}"
    except Exception as ausnahme:   # noqa: BLE001 - nur Anzeige
        return set(), f"Zuordnung nicht lesbar ({type(ausnahme).__name__})."
    marken = {m for eintrag in daten["muster"] if eintrag["skill"] == name for m in eintrag["mandanten"]}
    marken |= {m for m, je_format in daten["standard"].items() if name in je_format.values()}
    return marken, None


def vorschau(name: str, mandant: str, wurzel: Path | None = None) -> list[str]:
    """Die Zeilen von ``vorschau_mit_summe`` als Liste."""
    return list(vorschau_mit_summe(name, mandant, wurzel).zeilen)


def vorschau_mit_summe(name: str, mandant: str, wurzel: Path | None = None) -> Vorschau:
    """Zeilen fuer den Betreiber vor einer Freigabe, jede durch ``anzeige``, dazu die volle Pruefsumme des Skills,
    den die Vorschau geladen hat (fuer ``freigeben(..., erwartet=...)``). Die Zeilen: Name, Format, ``fuehrt_zu``
    (Art und Satz), die Marke der Freigabe oder alle Marken, die Marke, fuer die der Entwurf entstand, Zahl der Plaetze
    und Ziel-Laenge, die ersten ``KURZ`` Zeichen der Pruefsumme, je Marke das Ergebnis der Bildpruefung
    (``bild_stand``: bestanden oder nicht, mit Satz), womit es gerendert wurde (Kurzform von ``skript``, ``inhalt``,
    ``werkbank``, ``marke``) und der Ordner der Probe-Bilder, dazu jede Marke, der die Zuordnung diesen Skill zuordnet
    und fuer die kein Ergebnis vorliegt, als "noch nicht geprüft". Prueft wie ``freigeben`` und wirft
    ``FreigabeFehler``, wenn nicht freigegeben werden kann; schreibt nichts."""
    ort, skill, marke, _, _ = _pruefen(name, mandant, wurzel)
    fuehrt_zu = skill.stil["fuehrt_zu"]
    bauplan = skill.stil["bauplan"]
    zeilen = [
        f"Skill: {skill.name}",
        f"Format: {skill.format}",
        f"Führt zu: {_kurz(anzeige(fuehrt_zu['art']), GRUND_MAX)} – {_kurz(anzeige(fuehrt_zu['satz']), GRUND_MAX)}",
        "Freigabe für: alle Marken (allgemein)" if marke == ALLGEMEIN else f"Freigabe für: Marke {marke}",
        f"Entwurf entstand für: {_nennen(skill.herkunft.get('mandant'))}",
        f"Plätze: {len(bauplan['szenen'])}, Ziel-Länge: {bauplan['ziel_s']} s",
        f"Prüfsumme: {skill.pruefsumme[:KURZ]}",
        "Bildprüfung je Marke:",
    ]
    stand = bild_stand(skill, ort)
    for m, satz in stand.items():
        zeilen.append(f"  {m}: bestanden" if satz is None
                      else f"  {m}: nicht bestanden: {_kurz(anzeige(satz), 2 * GRUND_MAX)}")
        womit = _womit_kurz(ort, skill.name, m)
        zeilen.append("    gerendert mit: " + ", ".join(f"{k} {womit[k]}" for k in WOMIT_SCHLUESSEL))
        zeilen.append(f"    Probe-Bilder: {ergebnis_ordner(ort, skill.name, m)}")
    zugeordnet, satz = _zugeordnete_marken(ort, skill.name)
    zeilen += [f"  {m}: noch nicht geprüft" for m in sorted(zugeordnet - set(stand))]
    if satz is not None:
        zeilen.append(f"  {satz}")
    zeilen.append("Ob die Werte einer Marke seit der Probe geändert wurden, weiß diese Vorschau nicht; das prüft die "
                  "Regie bei jeder Verwendung.")
    return Vorschau(zeilen=tuple(anzeige(zeile) for zeile in zeilen), pruefsumme=skill.pruefsumme)


def uebersicht(wurzel: Path | None = None) -> list[dict]:
    """Je Skill-Ordner der Ablage und je Eintrag ohne Ordner, nach Name: ``{"name", "stand", "mandant", "satz"}``.
    ``name`` und ``satz`` gehen durch ``anzeige`` (ein Ordnername kann alles enthalten).
    ``stand`` ist ``freigegeben`` (``mandant`` die Marke der Freigabe, ``satz`` ``None``), ``entwurf`` (kein Eintrag;
    ``mandant`` ``None``) oder ``ungueltig``: ein Eintrag, der nicht mehr gilt (``satz`` aus ``freigabe_stand``), ein
    Ordner, der die Pruefung nicht besteht, oder ein Eintrag ohne Ordner (``Skill <name>: freigegeben, aber der
    Ordner fehlt.``). Ohne Ablage oder mit nicht lesbarem Register ``FreigabeFehler``."""
    ort = _ort(wurzel)
    if ort is None or not ort.is_dir():
        raise FreigabeFehler([_keine_ablage(ort)])
    eintraege = freigaben_lesen(ort)
    ordner = skills_ordner(ort)
    try:
        namen = sorted(e.name for e in ordner.iterdir() if e.is_dir()) if ordner.is_dir() else []
    except OSError as ausnahme:
        raise FreigabeFehler([f"Der Ordner skills ist nicht lesbar ({type(ausnahme).__name__})."]) from ausnahme
    zeilen: dict[str, dict] = {}
    for name in namen:
        eintrag = eintraege.get(name)
        marke = eintrag.mandant if eintrag is not None else None
        try:
            skill = skill_laden(ordner / name)
        except SkillFehler as fehler:
            erster = fehler.fehler[0] if fehler.fehler else str(fehler)
            zeilen[name] = {"name": name, "stand": "ungueltig", "mandant": marke,
                            "satz": f"Skill {_nennen(name)} besteht die Prüfung nicht: {erster}"}
            continue
        freigabe, satz = freigabe_stand(skill, ort)
        if freigabe is not None:
            zeilen[name] = {"name": name, "stand": "freigegeben", "mandant": freigabe.mandant, "satz": None}
        else:
            zeilen[name] = {"name": name, "stand": "entwurf" if eintrag is None else "ungueltig", "mandant": marke,
                            "satz": satz}
    for name, eintrag in eintraege.items():
        if name not in zeilen:
            zeilen[name] = {"name": name, "stand": "ungueltig", "mandant": eintrag.mandant,
                            "satz": f"Skill {name}: freigegeben, aber der Ordner fehlt."}
    return [{**zeile, "name": anzeige(zeile["name"]), "satz": None if zeile["satz"] is None else anzeige(zeile["satz"])}
            for zeile in (zeilen[name] for name in sorted(zeilen))]

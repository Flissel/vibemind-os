"""Was fuer einen Lauf gilt, bevor das Modell zum ersten Mal schreibt: Skill, Aussehen, Bauplan, Marke und Material.

``vorbereiten`` rechnet alles aus dem Auftrag (``lauf.json``) und legt es im Ordner des Laufs ab:

- ``vorgaben.json``: siehe ``vorgaben``. Sie entsteht zuletzt und in einem Zug; fehlt sie, ist nichts vorbereitet.
- ``material.json``: die Dokumente und Hinweise fuer ``video_texte``, siehe ``material``. Nennt der Auftrag
  Fachquellen, sind es genau diese Dateien, vollstaendig und ohne Kopf, und nichts aus dem Markenwissen.
- ``stand.json``: das Konzept, wenn der Betreiber eins mitgibt (``konzept_pfad``).

Die Marke kommt nur aus dem Auftrag, nie aus dem Konzept oder einem Skill. Fehlt dem Skill, der gelten wird, oder dem
Foliensatz nur die Bildpruefung fuer diese Marke, laeuft sie vor der Zuordnung einmal; faellt sie durch, endet der
Lauf mit ihrem Satz, nie mit einem anderen Skill.

``vorbereiten`` darf noch einmal laufen und rechnet dann neu. Ist die Gliederung schon angenommen, bleibt das Material,
wie es ist (darauf berufen sich die Szenen, mit Fachquellen ihre Aussagenliste), und ``vorbereiten`` haelt, sobald
Skill, Aussehen, Bauplan, Konzept oder die Werte der Marke nicht mehr dieselben sind oder der Lauf erst jetzt zur Probe
wuerde. Umgekehrt bleibt Probe, was als Probe begann, von der ersten Vorbereitung an.

Fachquellen liest ``vorbereiten`` jedes Mal frisch und nur in einer eingetragenen Fassung. Bis zur Aussagenliste
(``stand["aussagen"]``) gilt die jeweils neue; danach haelt es, sobald eine andere als die der Liste eingetragen ist.

Ein Bildfilm liest den Bestand des Betreibers und legt ihn mit Pruefsummen ab. Von der ersten Vorbereitung an steht er
fest: Jedes geaenderte, neue oder fehlende Bild haelt den Lauf. Ebenso die feste Vorlage, wenn der Auftrag eine nennt;
verlangt der Skill eine bestimmte und kann der Lauf bestellen, muss es genau diese sein. Von einem Skill gelten dort
Anleitung und Stilvorlage (``bildstil``); Bauplan und Aussehen sind fuer Folien und wirken nicht. Seine Bildpruefung
muss bestanden sein, laeuft hier aber nie.

Alles, was nach aussen geht oder lange dauert, steckt in ``Bausteine``; Tests geben eigene hinein.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from spaces.marketing.claw import video_kontext, video_setup, video_slides
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers import bild_worker, video_stimme
from spaces.marketing.workers.video_rendern import _baum_beenden   # privat dort; beendet nur ueber die PID
from spaces.rowboat.deploy.headless.auftraege import konzept_lesen
from spaces.video.regie.skills.ablage import ablage, skills_ordner
from spaces.video.regie.skills.auftrag import Auftrag
from spaces.video.regie.skills.bauplan import BauplanFehler, bauplan_fuer

# _ergebnis_lesen ist privat dort; eine zweite Lesart des Ergebnisses koennte anders urteilen als die Sperre
from spaces.video.regie.skills.bildpruefung import PRUEF_VERSION, WOMIT_SCHLUESSEL, _ergebnis_lesen, womit_berechnen
from spaces.video.regie.skills.grenzen import ALLGEMEIN, FORMAT_STUFE_1, GESPERRTE_NAMEN, SZENEN_MAX, SZENEN_MIN
from spaces.video.regie.skills.skill import Skill, SkillFehler, skill_laden, skills
from spaces.video.regie.skills.stil import bildstil

# Die Namen mit _ sind privat in zuordnung.py; die Bildpruefung vorab muss genauso entscheiden wie ``zuordnen``.
from spaces.video.regie.skills.zuordnung import (Aussehen, Zuordnung, ZuordnungFehler, _muster_passt, _Nutzbar,
                                                 _nutzbar, _vergleichsform, aussehen_waehlen, ist_probe,
                                                 nicht_nutzbar, zuordnen, zuordnung_lesen)

from . import bestand, fachquellen, probe_prozess
from .fachquellen import Geprueft

# privat in lauf.py; die Dateien der Bildpruefung liegen im Ordner des Laufs und werden genauso gelesen und geschrieben
from .lauf import Lauf, LaufFehler, _json_lesen, _json_schreiben, kann_bestellen

LOG = logging.getLogger(__name__)

VORGABEN_DATEI = "vorgaben.json"
MATERIAL_DATEI = "material.json"
PROBE_ZEITLIMIT_S = 90 * 60.0       # bis 145 Renders, dazu zwei je auffaellige Folie
WURZEL = Path(__file__).resolve().parents[4]        # von hier findet ``python -m`` das Paket ``spaces``

NICHT_VORBEREITET = "Der Lauf ist noch nicht vorbereitet."
SETUP_NICHT_LESBAR = "Das Video-Setup der Marke ist nicht lesbar. Der Lauf beginnt erst, wenn es lesbar ist."
GEAENDERT = "Skill oder Marke haben sich seit Beginn des Laufs geändert. Bitte einen neuen Lauf anlegen."
KONZEPT_GEAENDERT = "Das Konzept hat sich seit Beginn des Laufs geändert. Bitte einen neuen Lauf anlegen."
VORLAGE_GEAENDERT = ("Die Vorlage hat sich seit Beginn des Laufs geändert. Bitte die alte Datei wiederherstellen oder "
                     "einen neuen Lauf anlegen.")
QUELLEN_GEAENDERT = "Eine Fachquelle hat sich seit der Aussagenliste geändert. Bitte einen neuen Lauf anlegen."
KONZEPT_NICHT_LESBAR = "Das Konzept ist nicht lesbar. Es muss als Datei im Ordner Konzepte von Rowboat liegen."
KEINE_ABLAGE = "Die Ablage der Video-Skills ist nicht erreichbar."
EIGENE_FIGUR = "Die eigene Figur der Marke zeigt dieser Weg noch nicht."
NUR_ANLEITUNG = "Bildfilm: Vom Skill gelten Anleitung und Stilvorlage, sein Bauplan für Folien nicht."
BILDPRUEFUNG_NACHHOLEN = ("Ein Bildfilm lässt sie nicht selbst laufen. Leg mit diesem Skill{entwurf} einen Folienfilm "
                          "dieser Marke an und starte ihn, am billigsten mit --trocken. Danach geht der Bildfilm.")
BILDPRUEFUNG_DURCHGEFALLEN = "Ändere den Skill oder nenn einen anderen."

# Hinweise der Marketing-API zum Setup (``video_setup.Werte.hinweise``)
_SETUP_HINWEISE = {
    "figur_nicht_mehr_erlaubt": "Die gewählte Figur ist nicht mehr freigegeben, das Video läuft ohne Figur.",
    "foliensatz_nicht_gemeldet": "Der gewählte Foliensatz der Marke wird vom Rechner nicht mehr gemeldet.",
    "skill_nicht_gemeldet": "Ein Standard-Skill der Marke wird vom Rechner nicht mehr gemeldet.",
    "stimme_nicht_gemeldet": "Die gewählte Stimme gibt es im Konto nicht mehr.",
}


# --- Bausteine -----------------------------------------------------------------------------------------------------


@dataclass
class Bausteine:
    """Was ``vorbereiten`` von aussen braucht.

    ``setup_holen(mandant)`` gibt das Video-Setup der Marke (``None``: keins, wie heute). ``marke(mandant)`` gibt genau
    die Werte, mit denen gerendert wird; fuer sie gilt auch die Bildpruefung. ``kontext(mandant, frage,
    konzept_pfad=...)`` gibt das Material. ``probe(skill, mandant, marke, ordner)`` laesst die Bildpruefung laufen:
    ``None`` heisst bestanden, sonst der Satz, warum nicht. ``fachquellen(mandant, namen)`` laedt die Fachquellen des
    Auftrags, alle oder ``LaufFehler``."""

    setup_holen: Callable[[str], dict | None]
    marke: Callable[[str], dict]
    kontext: Callable[..., Kontext]
    probe: Callable[[str, str, dict | None, Path], str | None]
    fachquellen: Callable[[str, tuple[str, ...]], list[Geprueft]] = fachquellen.laden

    @classmethod
    def echt(cls) -> Bausteine:
        return cls(setup_holen=_setup_holen, marke=_marke, kontext=_kontext, probe=_probe)


def _setup_holen(mandant: str) -> dict | None:
    bild_worker.umgebung_laden()
    return video_setup.holen(os.environ.get("MARKETING_BILD_URL", ""), os.environ.get("MARKETING_BILD_KEY", ""),
                             mandant)


def _marke(mandant: str) -> dict:
    """``marke_fuer`` traegt ``grund_art`` aus dem Stilprofil schon ein; mehr darf hier nicht dazukommen, sonst gilt
    die Bildpruefung fuer andere Werte als das Video."""
    return video_slides.marke_fuer(mandant)


def _kontext(mandant: str, frage: str, *, konzept_pfad: str | None = None) -> Kontext:
    return video_kontext.holen(mandant, frage, konzept_pfad=konzept_pfad)


def _probe_befehl(datei: Path) -> list[str]:
    return [sys.executable, "-m", probe_prozess.__name__, str(datei)]


def _probe(skill: str, mandant: str, marke: dict | None, ordner: Path) -> str | None:
    """Die Bildpruefung als Kindprozess ohne Fenster. Seine Ausgabe geht in eine Datei: An einer Pipe hinge der
    Lauf, solange ein Browser aus dem Render sie noch offen haelt. Bestanden ist nur Rueckgabe 0 mit passendem
    Ergebnis; alles Unklare ist ein Satz."""
    datei = ordner / f"bildpruefung-{skill}.json"
    ergebnis = probe_prozess.ergebnis_datei(datei)
    nicht_fertig = f"Die Bildprüfung von Skill {skill} lief nicht zu Ende."
    try:
        ergebnis.unlink(missing_ok=True)
        _json_schreiben(datei, {"skill": skill, "mandant": mandant, "marke": marke})
        code = _kind_laufen(_probe_befehl(datei), datei.with_suffix(".log"))
        if code is None:
            return f"Die Bildprüfung von Skill {skill} hat das Zeitlimit überschritten."
        daten = _json_lesen(ergebnis) or {}
    except (OSError, LaufFehler) as ausnahme:
        LOG.warning("Bildpruefung von %s nicht moeglich (%s)", skill, type(ausnahme).__name__)
        return nicht_fertig
    bestanden, satz = daten.get("bestanden"), daten.get("satz")
    if code == probe_prozess.BESTANDEN and bestanden is True:
        return None
    if code == probe_prozess.DURCHGEFALLEN and bestanden is False and isinstance(satz, str) and satz:
        return satz
    LOG.warning("Bildpruefung von %s ohne Ergebnis (Rueckgabe %s)", skill, code)
    return nicht_fertig


def _kind_laufen(befehl: list[str], ausgabe: Path) -> int | None:
    """Rueckgabe des Prozesses, ``None`` nach dem Zeitlimit. Endet das Warten vorzeitig, endet der ganze Baum."""
    if sys.platform == "win32":
        eigen: dict = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        eigen = {"start_new_session": True}
    with ausgabe.open("wb") as strom:
        kind = subprocess.Popen(befehl, cwd=WURZEL, env=os.environ | {"PYTHONUTF8": "1"}, stdin=subprocess.DEVNULL,
                                stdout=strom, stderr=subprocess.STDOUT, **eigen)
        try:
            return kind.wait(timeout=PROBE_ZEITLIMIT_S)
        except subprocess.TimeoutExpired:
            return None
        finally:
            if kind.poll() is None:         # Zeitlimit oder Abbruch des Laufs
                _baum_beenden(kind.pid)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    kind.wait(timeout=30)


# --- Konzept und Eingabe -------------------------------------------------------------------------------------------


def _konzept_rel(pfad: str) -> str:
    """Der Pfad, wie ``video_kontext`` ihn annimmt: relativ zur Ablage von Rowboat. Ein absoluter wird umgerechnet;
    ob er wirklich im Ordner der Konzepte liegt, prueft ``_konzept_lesen``."""
    if not os.path.isabs(pfad):
        return pfad
    try:
        # _konzepte_ordner ist privat in video_kontext; eine zweite Rechnung koennte einen anderen Ordner meinen
        rel = os.path.relpath(os.path.realpath(pfad), os.path.realpath(video_kontext._konzepte_ordner()))
    except (OSError, ValueError) as ausnahme:       # ValueError: anderes Laufwerk
        raise LaufFehler(KONZEPT_NICHT_LESBAR) from ausnahme
    return os.path.join(video_kontext.KONZEPTE_REL, rel)


def _konzept_datei(pfad: str) -> dict:
    """Das Videokonzept des Betreibers, geprueft wie bei Rowboat."""
    # privat in video_kontext; gelesen wird so nur dieselbe Datei, die ``holen`` spaeter ins Material nimmt
    _, block, ziel = video_kontext._konzept_lesen(pfad)
    if ziel is None:
        raise LaufFehler(KONZEPT_NICHT_LESBAR)
    video = block.get("video") if isinstance(block, dict) else None
    satz = konzept_lesen.video_pruefen_objekt(video)
    if satz is not None:
        raise LaufFehler(satz)
    return video


def eigenes_konzept(lauf: Lauf) -> bool:
    """Schreibt die Regie das Konzept selbst (der Betreiber gab keins mit)?"""
    return lauf.daten.konzept_pfad is None


def _eingabe(lauf: Lauf, konzept: dict | None) -> dict:
    daten = lauf.daten
    if eigenes_konzept(lauf):
        return {"thema": daten.thema, "beschreibung": daten.beschreibung, "zielgruppe": daten.zielgruppe,
                "minuten": daten.minuten, "konzept": konzept}
    if konzept is None:
        raise LaufFehler(NICHT_VORBEREITET)
    trim = konzept_lesen.js_trim                    # so baut auch Rowboat seinen Auftrag aus dem Konzept
    teile = (daten.beschreibung, trim(konzept["kernaussage"]), trim(konzept["abschluss"]))
    return {"thema": trim(konzept["thema"]), "beschreibung": "\n\n".join(teil for teil in teile if teil),
            "zielgruppe": trim(konzept["zielgruppe"]), "minuten": int(konzept["minuten"]), "konzept": konzept}


def eingabe(lauf: Lauf) -> dict:
    """``thema``, ``beschreibung``, ``zielgruppe``, ``minuten`` und ``konzept`` aus dem Stand, wie ``video_texte`` sie
    erwartet. ``konzept`` ist ``None``, solange die Regie es noch nicht geschrieben hat."""
    return _eingabe(lauf, lauf.stand()["konzept"])


# --- Abgelegtes lesen ----------------------------------------------------------------------------------------------


def _abgelegt(lauf: Lauf, name: str) -> dict:
    daten = lauf.lesen_json(name)
    if daten is None:
        raise LaufFehler(NICHT_VORBEREITET)
    return daten


def vorgaben(lauf: Lauf) -> dict:
    """``marke`` (Werte oder ``None``), ``skill`` (``name``, ``pruefsumme``, ``stufe``, ``grund``) und ``aussehen``
    (``name``, ``pruefsumme``), je ``None`` ohne Skill, ``probe`` (geht nie zur Veroeffentlichung), ``bauplan``,
    ``stimme``, ``figur``, ``bild_ordner`` und ``code_ordner`` (``None``: alle, leer: keine), ``firma``,
    ``hinweise``. Nur in einem Lauf mit Fachquellen auch ``fachquellen``: je Quelle ``name``, ``pruefsumme``, ``kopf``,
    ``geprueft_von`` und ``datum``. Nur im Bildfilm auch ``bestand``: je Bild ``name``, ``zeigt``, ``quelle`` (absoluter
    Pfad, nie fuer das Modell) und ``pruefsumme``, ohne Bestand leer; ``bauplan``, ``aussehen`` und ``figur`` sind dort
    immer ``None``. Gilt im Bildfilm ein Skill, steht unter ``bildstil`` seine Stilvorlage, wie ``stil.json`` sie nennt.
    Nennt der Auftrag eine feste Vorlage, stehen unter ``vorlage`` ihre ``quelle`` und ``pruefsumme``."""
    return _abgelegt(lauf, VORGABEN_DATEI)


def material(lauf: Lauf) -> Kontext:
    """Das Material des Laufs. ``herkunft`` bleibt leer; ``video_texte`` nutzt nur Name und Text. Mit Fachquellen ist es
    ihr Volltext: Ist die Aussagenliste angenommen, geht er nicht mehr an das Modell und belegt nichts mehr."""
    daten = _abgelegt(lauf, MATERIAL_DATEI)
    return Kontext([Dokument(d["name"], d["text"], "") for d in daten["dokumente"]], daten["hinweise"])


def erlaubte_ordner(namen: list[str] | None) -> frozenset[str] | None:
    """``bild_ordner`` oder ``code_ordner`` aus den Vorgaben als Menge: ``None`` sind alle, eine leere Menge keiner."""
    return None if namen is None else frozenset(namen)


def skill_des_laufs(lauf: Lauf) -> Skill | None:
    """Der zugeordnete Skill, frisch geladen; ``LaufFehler``, wenn er nicht mehr derselbe oder nicht mehr nutzbar
    ist."""
    return _frisch(lauf, "skill")


def aussehen_des_laufs(lauf: Lauf) -> Skill | None:
    """Der Skill, dessen Aussehen gilt; sonst wie ``skill_des_laufs``."""
    return _frisch(lauf, "aussehen")


def _frisch(lauf: Lauf, rolle: str) -> Skill | None:
    daten = vorgaben(lauf)
    if daten[rolle] is None:
        return None
    wurzel = ablage()
    if wurzel is None:
        raise LaufFehler(KEINE_ABLAGE)
    with _als_lauffehler():
        skill = skill_laden(skills_ordner(wurzel) / daten[rolle]["name"])
        if skill.pruefsumme != daten[rolle]["pruefsumme"]:
            raise LaufFehler(GEAENDERT)
        # Ein Entwurf gilt nur in einem Lauf, der als Probe begann: Eine zurueckgenommene Freigabe haelt ihn an.
        satz = nicht_nutzbar(skill, mandant=lauf.daten.mandant, zielformat=FORMAT_STUFE_1, marke=daten["marke"],
                             auch_entwurf=lauf.daten.auch_entwurf and daten["probe"])
    if satz is not None:
        raise LaufFehler(satz)
    return skill


@contextlib.contextmanager
def _als_lauffehler() -> Iterator[None]:
    """Fehler der Skill-Schicht beenden den Lauf mit ihrem (ersten) Satz."""
    try:
        yield
    except SkillFehler as ausnahme:
        raise LaufFehler(next(iter(ausnahme.fehler), str(ausnahme))) from ausnahme
    except (ZuordnungFehler, BauplanFehler) as ausnahme:
        raise LaufFehler(str(ausnahme)) from ausnahme


# --- Vorbereiten ---------------------------------------------------------------------------------------------------


def vorbereiten(lauf: Lauf, bausteine: Bausteine) -> None:
    """Rechnet Vorgaben und Material des Laufs und legt sie ab (siehe Modulkopf). ``LaufFehler`` mit einem Satz, wenn
    der Lauf so nicht geht; dann bleibt eine fruehere ``vorgaben.json``, wie sie war."""
    daten = lauf.daten
    stand = lauf.stand()
    alt = vorgaben(lauf) if stand["gliederung"] is not None else None     # nur in einem begonnenen Lauf
    frueher = lauf.lesen_json(VORGABEN_DATEI) or {}
    war_probe = frueher.get("probe") is True
    # Ab hier berufen sich Aussagenliste oder Szenen auf das Material, und es bleibt, wie es ist.
    material_steht = alt is not None or stand.get("aussagen") is not None

    konzept, konzept_pfad = stand["konzept"], None
    if daten.konzept_pfad is not None:
        konzept_pfad = _konzept_rel(daten.konzept_pfad)
        konzept = _konzept_datei(konzept_pfad)
        if alt is not None and konzept != stand["konzept"]:
            raise LaufFehler(KONZEPT_GEAENDERT)
    eingaben = _eingabe(lauf, konzept)

    # vor Setup und Bildpruefung: Ein untauglicher Auftrag rendert nichts
    bildfilm = daten.machart == "bild"
    bilder = [] if daten.bestand is None else [asdict(bild) for bild in bestand.lesen(daten.bestand)]
    vorlage = None if daten.vorlage is None else _vorlage_beschreiben(bestand.vorlage_lesen(daten.vorlage))
    if bildfilm and frueher:
        _bestand_vergleichen(frueher, bilder)
        if frueher.get("vorlage") != vorlage:
            raise LaufFehler(VORLAGE_GEAENDERT)
    quellen = bausteine.fachquellen(daten.mandant, daten.fachquellen) if daten.fachquellen else []
    if daten.fachquellen and material_steht:
        _quellen_vergleichen(frueher, quellen)

    ohne_marke = daten.mandant == ALLGEMEIN
    setup = None if ohne_marke else bausteine.setup_holen(daten.mandant)
    werte = video_setup.werte({"setup": setup})
    if video_setup.SETUP_NICHT_LESBAR in werte.hinweise:
        raise LaufFehler(SETUP_NICHT_LESBAR)
    marke = None if ohne_marke else bausteine.marke(daten.mandant)
    # Ein Bildfilm zeigt keine Figur: Ob die Marke eine hat oder noch haben darf, haelt ihn nicht und steht nirgends.
    eigene_figur = werte.figur_quelle == "ablage" and not bildfilm
    neu: dict = {"marke": marke, "stimme": _stimme(daten.stimme, setup),
                 "figur": None if eigene_figur or bildfilm else werte.figur}
    if alt is not None:     # schon hier: Ein Lauf, der ohnehin haelt, braucht keine Bildpruefung
        _markenwerte_vergleichen(alt, neu)

    auftrag = Auftrag(mandant=daten.mandant, format=FORMAT_STUFE_1, skill=daten.skill, foliensatz=daten.foliensatz,
                      konzept_name=daten.thema if konzept_pfad is None else Path(konzept_pfad).stem,
                      konzept_art=daten.art, minuten=eingaben["minuten"])
    foliensatz = werte.foliensatz or None
    standard = werte.skills.get(auftrag.format) or None
    with _als_lauffehler():
        if bildfilm:
            zuordnung = _zuordnen_bildfilm(auftrag, auch_entwurf=daten.auch_entwurf, marke=marke, standard=standard)
        else:
            _bilder_pruefen(lauf, bausteine, auftrag, marke, alt, foliensatz=foliensatz, standard=standard)
            zuordnung = zuordnen(auftrag, auch_entwurf=daten.auch_entwurf, marke=marke, standard=standard)
        aussehen = Aussehen(None, [], False) if bildfilm else aussehen_waehlen(
            auftrag, zuordnung, foliensatz_marke=foliensatz, auch_entwurf=daten.auch_entwurf, marke=marke)
        bauplan = None if bildfilm or zuordnung.skill is None else bauplan_fuer(auftrag, zuordnung.skill)
    if bildfilm and zuordnung.skill is not None and kann_bestellen(daten):
        _feste_vorlage_pruefen(zuordnung.skill, vorlage)
    if bauplan is not None and eigenes_konzept(lauf):
        _szenenzahl_pruefen(len(bauplan["szenen"]))
    probe = ist_probe(zuordnung, aussehen)
    if alt is not None:
        _auswahl_vergleichen(alt, zuordnung.skill, aussehen.skill, probe)
        if json.loads(json.dumps(bauplan)) != alt["bauplan"]:       # durch JSON, damit Tupel und Listen gleich sind
            raise LaufFehler(GEAENDERT)

    hinweise = _setup_hinweise([code for code in werte.hinweise
                                if not (bildfilm and code == video_setup.FIGUR_NICHT_MEHR_ERLAUBT)])
    if eigene_figur:
        hinweise.append(EIGENE_FIGUR)
    if zuordnung.skill is None:
        hinweise.append(f"Ohne Video-Skill: {zuordnung.grund.rstrip('.')}.")
    elif bildfilm:
        hinweise.append(NUR_ANLEITUNG)
    neu |= {
        "skill": None if zuordnung.skill is None else _kennzeichen(zuordnung.skill) | {
            "stufe": zuordnung.stufe, "grund": zuordnung.grund},
        "aussehen": None if aussehen.skill is None else _kennzeichen(aussehen.skill),
        # Was als Probe begann, bleibt Probe, auch wenn der Skill inzwischen freigegeben ist.
        "probe": probe or war_probe,
        "bauplan": bauplan,
        "bild_ordner": None if werte.bild_ordner is None else sorted(werte.bild_ordner),
        "code_ordner": None if werte.code_ordner is None else sorted(werte.code_ordner),
        "firma": daten.firma or ("" if ohne_marke else daten.mandant),
        "hinweise": list(dict.fromkeys(hinweise + aussehen.hinweise)),
    }
    if daten.fachquellen:
        neu["fachquellen"] = [_quelle_beschreiben(geprueft) for geprueft in quellen]
    if bildfilm:
        neu["bestand"] = bilder
        if vorlage is not None:
            neu["vorlage"] = vorlage
        if zuordnung.skill is not None:
            neu["bildstil"] = bildstil(zuordnung.skill.stil)

    unterlagen = lauf.lesen_json(MATERIAL_DATEI) if material_steht else None
    if unterlagen is None:
        unterlagen = (_material_aus_quellen(lauf, quellen) if daten.fachquellen
                      else _material_holen(lauf, bausteine, eingaben, konzept_pfad))
    if konzept_pfad is not None:
        lauf.aendern(lambda jetzt: jetzt.update(konzept=konzept))
    lauf.schreiben_json(VORGABEN_DATEI, neu)
    lauf.protokoll("vorbereitet", skill=neu["skill"], aussehen=neu["aussehen"], probe=neu["probe"],
                   dokumente=len(unterlagen["dokumente"]), hinweise=neu["hinweise"])


def _material_holen(lauf: Lauf, bausteine: Bausteine, eingaben: dict, konzept_pfad: str | None) -> dict:
    kontext = bausteine.kontext(lauf.daten.mandant, _frage(eingaben), konzept_pfad=konzept_pfad)
    unterlagen = {"dokumente": [{"name": d.name, "text": d.text} for d in kontext.dokumente],
                  "hinweise": list(kontext.hinweise)}
    lauf.schreiben_json(MATERIAL_DATEI, unterlagen)
    return unterlagen


def _material_aus_quellen(lauf: Lauf, quellen: list[Geprueft]) -> dict:
    """Die Texte der Fachquellen ohne ihren Kopf, sonst nichts."""
    unterlagen = {"dokumente": [{"name": g.quelle.name, "text": g.quelle.text} for g in quellen], "hinweise": []}
    lauf.schreiben_json(MATERIAL_DATEI, unterlagen)
    return unterlagen


def _quelle_beschreiben(geprueft: Geprueft) -> dict:
    quelle, eintrag = geprueft.quelle, geprueft.eintrag
    return {"name": quelle.name, "pruefsumme": quelle.pruefsumme, "kopf": quelle.kopf,
            "geprueft_von": eintrag.geprueft_von, "datum": eintrag.datum}


def _vorlage_beschreiben(bild: bestand.Bild) -> dict:
    return {"quelle": bild.quelle, "pruefsumme": bild.pruefsumme}


def material_erneuern(lauf: Lauf, bausteine: Bausteine) -> None:
    """Das Material zu einem Konzept der Regie, das der Betreiber beim Freigeben geaendert hat. Nur vor der Gliederung:
    Danach berufen sich die Szenen darauf. Bricht es ab, holt es das naechste ``vorbereiten``. Fachquellen haengen
    nicht am Konzept, ihr Material bleibt."""
    if lauf.daten.fachquellen:
        return
    unterlagen = _material_holen(lauf, bausteine, eingabe(lauf), None)
    lauf.protokoll("material_erneuert", dokumente=len(unterlagen["dokumente"]))


def _kennzeichen(skill: Skill) -> dict:
    return {"name": skill.name, "pruefsumme": skill.pruefsumme}


def _setup_hinweise(codes: Iterable[str]) -> list[str]:
    """Die Hinweise des Setups als Saetze; einen unbekannten Code haelt nur das Log fest."""
    for code in codes:
        if code not in _SETUP_HINWEISE:
            LOG.warning("Video-Setup: unbekannter Hinweis %.60r", code)
    return [_SETUP_HINWEISE[code] for code in codes if code in _SETUP_HINWEISE]


def _frage(eingaben: dict) -> str:
    """Wonach das Material ausgesucht wird: Thema, Beschreibung und je Szene des Konzepts ihr Kurztext."""
    konzept = eingaben["konzept"] or {"stufen": []}
    kurz = [szene["kurz"] for stufe in konzept["stufen"] for szene in stufe["szenen"]]
    return "\n".join(teil for teil in (eingaben["thema"], eingaben["beschreibung"], *kurz) if teil)


def stimme_der_marke(mandant: str, bausteine: Bausteine) -> str:
    """Der Name der Stimme, mit der ein Lauf dieser Marke jetzt spraeche; ``LaufFehler``, wenn sie hier fehlt."""
    setup = None if mandant == ALLGEMEIN else bausteine.setup_holen(mandant)
    if video_setup.SETUP_NICHT_LESBAR in video_setup.werte({"setup": setup}).hinweise:
        raise LaufFehler(SETUP_NICHT_LESBAR)
    return _stimme("setup", setup)


def _stimme(wahl: str, setup: dict | None) -> str:
    if wahl != "setup":
        return "stumm"
    bekannt = video_stimme.bekannte_stimmen()
    # leere Menge: Stimmen des Kontos spricht dieser Weg nicht, eine solche Wahl wartet also
    stimme, wartet = video_setup.stimme_fuer({"setup": setup}, {}, bekannt.namen, frozenset(),
                                             standard_ersatz=bekannt.standard_ersatz)
    if wartet:
        raise LaufFehler(f"Die Stimme {stimme} der Marke ist hier nicht eingerichtet. Bitte im Video-Setup eine "
                         "andere wählen oder den Lauf stumm anlegen.")
    return stimme


def _szenenzahl_pruefen(anzahl: int) -> None:
    if not SZENEN_MIN <= anzahl <= SZENEN_MAX:
        raise LaufFehler(f"Der Bauplan des Skills hat {anzahl} Szenen. Ein Konzept hat {SZENEN_MIN} bis {SZENEN_MAX}, "
                         "so kann die Regie keins dafür schreiben.")


def _feste_vorlage_pruefen(skill: Skill, vorlage: dict | None) -> None:
    """Nennt die Stilvorlage des Skills eine feste Vorlage, gilt nur genau diese Datei."""
    verlangt = (bildstil(skill.stil) or {}).get("vorlage_pruefsumme")
    if verlangt is None:
        return
    if vorlage is None:
        raise LaufFehler(f"Der Skill {skill.name} verlangt eine feste Vorlage. Bitte einen neuen Lauf mit --vorlage "
                         "anlegen.")
    if vorlage["pruefsumme"] != verlangt:
        raise LaufFehler(f"Die Vorlage ist nicht die, die der Skill {skill.name} verlangt. Bitte einen neuen Lauf mit "
                         "der richtigen Datei anlegen.")


def _ohne_stilvorlage(skill: Skill) -> str:
    return f"Der Skill {skill.name} hat keine Stilvorlage für den Bildfilm."


def _zuordnen_bildfilm(auftrag: Auftrag, *, auch_entwurf: bool, marke: dict | None,
                       standard: str | None) -> Zuordnung:
    """``zuordnen`` fuer einen Bildfilm: Der Skill braucht dazu eine Stilvorlage. Ohne sie faellt wie dort nur der
    Standard weg (Stufe 6), jeder andere beendet den Lauf. Haelt allein die Bildpruefung, sagt der Satz, wie es
    weitergeht, denn hier laeuft sie nicht."""
    try:
        zuordnung = zuordnen(auftrag, auch_entwurf=auch_entwurf, marke=marke, standard=standard)
    except ZuordnungFehler as ausnahme:
        weiter = _nach_der_sperre(str(ausnahme), auftrag, auch_entwurf=auch_entwurf, marke=marke)
        if weiter is None:
            raise
        raise LaufFehler(weiter) from ausnahme
    skill = zuordnung.skill
    if skill is None or bildstil(skill.stil) is not None:
        return zuordnung
    if zuordnung.stufe == 5:
        return Zuordnung(None, 6, f"Standard-Skill {skill.name} nicht nutzbar: {_ohne_stilvorlage(skill)}")
    raise LaufFehler(_ohne_stilvorlage(skill))


def _nach_der_sperre(satz: str, auftrag: Auftrag, *, auch_entwurf: bool, marke: dict | None) -> str | None:
    """Der Satz fuer den Betreiber, wenn ``zuordnen`` mit ``satz`` allein an der Bildpruefung eines Skills scheiterte
    (``satz`` endet dann mit dem ganzen Satz der Sperre, und der nennt den Skill); ``None`` bei jedem anderen
    Grund."""
    wurzel = ablage()
    for skill in [] if wurzel is None else skills(wurzel):
        n = _nutzbar(skill, mandant=auftrag.mandant, zielformat=auftrag.format, wurzel=wurzel, marke=marke,
                     auch_entwurf=auch_entwurf)
        if n.nur_bild and n.satz is not None and satz.endswith(n.satz):
            if bildstil(skill.stil) is None:    # zuerst: Ohne Vorlage waere die Bildpruefung umsonst
                return _ohne_stilvorlage(skill)
            if _durchgefallen(skill, auftrag.mandant, wurzel, marke):
                return f"{satz} {BILDPRUEFUNG_DURCHGEFALLEN}"
            entwurf = " und --auch-entwurf" if n.probelauf else ""
            return f"{satz} {BILDPRUEFUNG_NACHHOLEN.format(entwurf=entwurf)}"
    return None


def _durchgefallen(skill: Skill, mandant: str, wurzel: Path, marke: dict | None) -> bool:
    """Liegt ein Ergebnis vor, das heute noch gilt und nicht bestanden ist? Dann faende eine neue Bildpruefung
    dasselbe. Aktuell heisst dasselbe wie in der Sperre; ein fehlendes, unlesbares oder veraltetes zaehlt nicht."""
    try:
        daten = _ergebnis_lesen(wurzel, skill.name, mandant)
        return (isinstance(daten, dict) and daten["bestanden"] is False and daten["version"] == PRUEF_VERSION
                and daten["pruefsumme"] == skill.pruefsumme
                and {feld: daten["womit"][feld] for feld in WOMIT_SCHLUESSEL} == womit_berechnen(marke, skill))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def _bilder_pruefen(lauf: Lauf, bausteine: Bausteine, auftrag: Auftrag, marke: dict | None, alt: dict | None, *,
                    foliensatz: str | None, standard: str | None) -> None:
    """Die Bildpruefung fuer die Skills, die ``zuordnen`` und ``aussehen_waehlen`` gleich nehmen, wenn ihnen nur sie
    fehlt. Jede kostet bis 145 Renders, darum fuer keinen anderen und in einem begonnenen Lauf (``alt``) erst, wenn die
    Auswahl noch dieselbe ist. Danach entscheidet wieder die Ablage, nicht die Antwort des Bausteins."""
    wurzel = ablage()
    if wurzel is None:
        return

    def nutzbar(skill: Skill) -> _Nutzbar:
        return _nutzbar(skill, mandant=auftrag.mandant, zielformat=auftrag.format, wurzel=wurzel, marke=marke,
                        auch_entwurf=lauf.daten.auch_entwurf)

    # moeglich: nutzbar, oder es fehlt nur die Bildpruefung
    moeglich = {skill.name: (skill, n) for skill in skills(wurzel) if skill.name not in GESPERRTE_NAMEN
                for n in (nutzbar(skill),) if n.satz is None or n.nur_bild}
    datei = zuordnung_lesen(wurzel)
    try:
        zugeordnet, genannt = _zuordnung_vorab(auftrag, moeglich, datei, standard)
    except LaufFehler as ausnahme:
        if alt is not None:                         # zu Beginn war die Auswahl eindeutig
            raise LaufFehler(GEAENDERT) from ausnahme
        raise
    if genannt and zugeordnet not in moeglich:
        if alt is not None and (alt["skill"] is None or alt["skill"]["name"] != zugeordnet):
            raise LaufFehler(GEAENDERT)
        return                                      # ``zuordnen`` beendet den Lauf und nennt den Grund
    # wie ``aussehen_waehlen``: zuletzt gibt der zugeordnete Skill auch das Aussehen
    aussehen = next((name for name in (auftrag.foliensatz, foliensatz, zugeordnet) if name in moeglich), None)
    gewaehlt = [moeglich.get(name) if name is not None else None for name in (zugeordnet, aussehen)]
    if alt is not None:
        _auswahl_vergleichen(alt, *(paar and paar[0] for paar in gewaehlt),
                             probe=any(paar is not None and paar[1].probelauf for paar in gewaehlt))
    faellig = {paar[0].name: paar[0] for paar in gewaehlt if paar is not None and paar[1].nur_bild}
    for skill in faellig.values():
        satz = bausteine.probe(skill.name, auftrag.mandant, marke, lauf.ordner)
        if satz is None:
            satz = nutzbar(skill).satz
        lauf.protokoll("bildpruefung", skill=skill.name, bestanden=satz is None, satz=satz)
        if satz is not None:
            raise LaufFehler(satz)


def _zuordnung_vorab(auftrag: Auftrag, moeglich: dict[str, tuple[Skill, _Nutzbar]], datei: dict,
                     standard: str | None) -> tuple[str | None, bool]:
    """Welchen Skill ``zuordnen`` nimmt, wenn die Bildpruefung besteht (dieselben Stufen), und ob er genannt ist:
    Ein genannter, der nicht nutzbar ist, beendet den Lauf, ein Standard faellt nur weg.

    Mehrere Skills derselben Art beenden den Lauf hier frueher als in ``zuordnen``: Auch einer, dem nur die
    Bildpruefung fehlt, zaehlt mit, und geprueft wird dann keiner."""
    if auftrag.skill is not None:
        return auftrag.skill, True
    if auftrag.konzept_art is not None:
        passend = {name: n.marke for name, (skill, n) in moeglich.items() if skill.art == auftrag.konzept_art}
        namen = [name for name, marke in passend.items() if _vergleichsform(marke) != ALLGEMEIN] or list(passend)
        if len(namen) > 1:
            raise LaufFehler(f"Zur Art {auftrag.konzept_art} passen mehrere Skills: {', '.join(namen)}. Bitte im "
                             "Auftrag einen Skill nennen.")
        if namen:
            return namen[0], False
    for eintrag in datei["muster"]:
        if _muster_passt(eintrag, auftrag.mandant, auftrag.konzept_name):
            return eintrag["skill"], True
    if standard is None:
        standard = datei["standard"].get(auftrag.mandant, {}).get(auftrag.format)
    return standard, False


# --- Vergleich mit dem Beginn des Laufs ----------------------------------------------------------------------------


def _quellen_vergleichen(frueher: dict, quellen: list[Geprueft]) -> None:
    """Sind es die Fassungen, aus denen die Aussagenliste entstand? Fehlen die frueheren Vorgaben, haelt der Lauf."""
    damals = [(q["name"], q["pruefsumme"]) for q in frueher.get("fachquellen", [])]
    if damals != [(g.quelle.name, g.quelle.pruefsumme) for g in quellen]:
        raise LaufFehler(QUELLEN_GEAENDERT)


def _bestand_vergleichen(frueher: dict, bilder: list[dict]) -> None:
    """Sind es dieselben Bilder mit derselben Beschreibung wie bei der ersten Vorbereitung? Die Reihenfolge zaehlt
    nicht."""
    damals, jetzt = ({bild["name"]: bild for bild in stand} for stand in (frueher.get("bestand", []), bilder))
    anders = [name for name in damals | jetzt if damals.get(name) != jetzt.get(name)]
    if anders:
        raise LaufFehler(f"Der Bestand hat sich seit Beginn des Laufs geändert, betroffen: {', '.join(anders)}. Bitte "
                         "den alten Bestand wiederherstellen oder einen neuen Lauf anlegen.")


def _markenwerte_vergleichen(alt: dict, neu: dict) -> None:
    """Marke, Stimme und Figur wie zu Beginn, und die Skills von damals liegen unveraendert in der Ablage?"""
    if any(alt[feld] != neu[feld] for feld in ("marke", "stimme", "figur")):
        raise LaufFehler(GEAENDERT)
    jetzt = {skill.name: skill.pruefsumme for skill in skills()}
    if any(alt[rolle] is not None and jetzt.get(alt[rolle]["name"]) != alt[rolle]["pruefsumme"]
           for rolle in ("skill", "aussehen")):
        raise LaufFehler(GEAENDERT)


def _auswahl_vergleichen(alt: dict, skill: Skill | None, aussehen: Skill | None, probe: bool) -> None:
    """Gelten derselbe Skill und dasselbe Aussehen wie zu Beginn, und wird der Lauf nicht unterwegs zur Probe? Stufe
    und Grund duerfen sich aendern."""
    if probe and not alt["probe"]:
        raise LaufFehler(GEAENDERT)
    for damals, jetzt in ((alt["skill"], skill), (alt["aussehen"], aussehen)):
        kennung = None if damals is None else (damals["name"], damals["pruefsumme"])
        if kennung != (None if jetzt is None else (jetzt.name, jetzt.pruefsumme)):
            raise LaufFehler(GEAENDERT)

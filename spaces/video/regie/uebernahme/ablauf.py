"""Ablauf der Vorbild-Uebernahme, Stufe 1 und 2 (Entwurf, Schritte 1 bis 7; Nachtrag, Teil B).

Ein ``durchgang`` bearbeitet hoechstens eine Auswahl, die aelteste offene zuerst:

1. Auswahl lesen und pruefen (``auswahl``).
2. Laden mit dem Holer in einen Katalog-Eintrag ``reel-NNN`` bzw. ``erklaer-NNN`` (``eintrag.aus_adresse`` mit dem
   Format der Auswahl); zaehlt als Versuch.
3. Vermessen mit Laura fuer genau diesen Lauf (``laura_lauf``, ``messen.messen``).
4. Die Kopie des Videos loeschen, auch wenn das Messen scheitert.
5. Kontaktboegen bauen (hochkant fuer Reels, quer fuer Erklaervideos), das Modell ueber die eigene Tuer fragen
   (``kontaktbogen``, ``modell`` bzw. ``skill_anfrage``).
6a. Reel: Antwort pruefen (hoechstens zwei Runden), Bauanleitung schreiben (``anleitung``).
6b. Erklaervideo: keine Bauanleitung. Vor dem Laden und vor der ersten Anfrage Name, Ablage, Freigabe-Register und
   Eigentum am Ordner pruefen (``eigentum``); Antwort in drei Abschnitte zerlegen (``antwort``) und mit
   ``annahme.entwurf_pruefen`` pruefen (hoechstens zwei Runden); vor dem Schreiben Name, Pruefsumme und erwartete
   ``herkunft.json`` in den Zustand (Feld ``skill``), dann ``annahme.entwurf_annehmen`` mit Mandant ``allgemein``.
   Lehnt die Annahme dann noch ab, wartet die Auswahl, ohne einen Versuch zu verbrauchen.
7. ``stand: uebernommen``, Stand-Notiz, Meldung (Marke, Nummer, fertig oder gescheitert).

Vor dem Laden muessen Lade-Programm, Laura, Tuer, Messung der CLI (``cli_messung``), Tagesgrenze und freier Speicher
stimmen, sonst wartet die Auswahl, ohne dass es als Versuch zaehlt. Ist gemessen, wird nie neu geladen: Wartet danach
die Tuer oder die Messung der CLI, geht es beim naechsten Durchgang mit dem Ansehen weiter. Nach jedem Schritt wird geprueft, ob
die Auswahl noch gilt; ist sie zurueckgenommen, endet die Uebernahme, die Kopie ist weg, nichts wird geschrieben.

Schalter ``VORBILD_UEBERNAHME``: nur bei ``an`` wird gelesen, geladen oder ins Wissen geschrieben. Das Aufraeumen nach
einem Neustart (``nach_neustart``) laeuft bei jedem Start, auch bei ``aus``, und nur, wenn es einen eigenen Zustand
gibt (Pruefung, Fund 2).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

from spaces.video.regie.katalog.eintrag import ENDUNGEN, KatalogFehler, aus_adresse, eintrag_lesen
from spaces.video.regie.katalog.holer import (
    SATZ_ANMELDUNG,
    SATZ_WEG,
    SATZ_ZU_GROSS,
    SATZ_ZU_LANG,
    HolenAbgebrochen,
    HolenAbgelehnt,
    HolenEndgueltig,
    LadeHoler,
    LadeProgrammFehlt,
    befehl_aus_umgebung,
)
from spaces.video.regie.katalog.messen import MESSUNG, TRANSKRIPT, MessFehler, gemessen_lesen
from spaces.video.regie.katalog.messen import messen as katalog_messen
from spaces.video.regie.skills.ablage import ablage as ablage_aus_umgebung
from spaces.video.regie.skills.ablage import katalog_ordner, skills_ordner
from spaces.video.regie.skills.annahme import Entwurf, entwurf_annehmen, entwurf_pruefen
from spaces.video.regie.skills.freigabe import freigaben_lesen
from spaces.video.regie.skills.grenzen import ALLGEMEIN, KUERZEL

from . import cli_messung, eigentum, modell, skill_anfrage
from .anleitung import SATZ_LIEGT_SCHON, AnleitungLiegtSchon, bauen, dateiname, pruefen, schreiben
from .antwort import zerlegen
from .auswahl import FEHLT, GUT, OFFEN, UEBERNOMMEN, Auswahl, Liegen, auswahlen, eine_lesen, stand_setzen
from .grenzen import (
    ABWEISUNGEN_MAX,
    ANFRAGEN_JE_VERSUCH,
    ANFRAGEN_MAX,
    ANSEHEN_MAX,
    AUFBEWAHRUNG_TAGE,
    ERKLAERVIDEO,
    KURZNAME,
    REEL,
    RECHTE,
    SPEICHER_MIN_GB,
    TAG_MAX,
    VERSUCHE_MAX,
)
from .kontaktbogen import KACHEL_HOCH, KACHEL_QUER, KontaktbogenFehler, boegen_bauen
from .laura_lauf import PYTHON_VARIABLE, LauraLauf, LauraStartFehler, verwaist_beenden
from .notiz import NOTIZ, Zeile, notiz_schreiben
from .wissen import WissenUnsicher, im_wissen, umweg
from .zustand import Sperre, SperreBelegt, Zustand, fassung_anlegen, uebernahme_ordner

LOG = logging.getLogger("regie.uebernahme.ablauf")

SCHALTER = "VORBILD_UEBERNAHME"
WISSEN_VARIABLE = "VORBILD_WISSEN"
WISSEN_VORGABE = Path.home() / ".rowboat" / "knowledge"
RUNDEN = ANFRAGEN_JE_VERSUCH
WIEDERLESEN_S = 2.0                   # Fund 4: fehlt die Datei mitten im Schritt, nach dieser Pause noch einmal lesen
FEHLT_DURCHGAENGE = 2                 # Fund 4: fehlt sie zwischen den Durchgaengen so oft in Folge: zurueckgenommen
HOLEN_VORSATZ = ".holen-vorbild-"     # eigene Wegwerf-Ordner im Katalog; nur die raeumt der Neustart

# Zustaende in zustand.json und in der Stand-Notiz
WARTET, LAEUFT, FERTIG, GESCHEITERT, ZURUECK = "wartet", "läuft", "fertig", "gescheitert", "zurückgenommen"
# Anfaenge der Saetze aus messen, nach denen ein zweiter Versuch nichts aendert (Stufe 1)
_OHNE_SPRACHE, _OHNE_SZENEN = "Laura hat kein Transkript geliefert", "Laura hat keine Schnitte gefunden"

SATZ_IN_DER_REIHE = "In der Reihe."
SATZ_TAG = f"Heute sind schon {TAG_MAX} Vorbilder geladen worden; es geht morgen weiter."
SATZ_SPEICHER = f"Zu wenig freier Speicher (mindestens {SPEICHER_MIN_GB:g} GB); die Übernahme wartet."
SATZ_ABLAGE = ("Ein Ordner der Übernahme in der Ablage ist eine Verknüpfung oder Junction; dort wird nichts "
               "geschrieben oder gelöscht.")
SATZ_AUFRAEUMEN_FEHLER = "Ein Eintrag ließ sich nicht aufräumen; das nächste Aufräumen versucht es wieder."
SATZ_ZWEITER = "Ein zweiter Versuch folgt beim nächsten Durchgang."
SATZ_ZWEIMAL = "Die Antwort hat die Prüfung zweimal nicht bestanden; die Antworten liegen in den Fassungen."
SATZ_NEUSTART = "Der Arbeiter wurde neu gestartet; der Schritt wird wiederholt."
SATZ_VERSUCHE = "Beide Versuche sind gescheitert."

# Pruefung, Fund 5: In Zustand, Stand-Notiz und Meldung stehen nur diese eigenen Saetze; der Text der Ausnahme
# (der fremden Text von Laura, vom Lade-Programm oder von der Tuer tragen kann) geht nur ins Protokoll und, wo es
# eine gibt, in die Fassung am PC.
HOLEN_SAETZE = {"weg": SATZ_WEG, "anmeldung": SATZ_ANMELDUNG, "zu_lang": SATZ_ZU_LANG, "zu_gross": SATZ_ZU_GROSS,
                "form": "Das Video gibt es nicht in der erlaubten Form; geladen wird nichts."}
SATZ_LADEPROGRAMM = "Das Lade-Programm fehlt oder lässt sich nicht starten; die Übernahme wartet."
SATZ_LADEN = "Das Laden ist abgebrochen oder hat zu lange gedauert."
SATZ_LADEN_ABGELEHNT = "Das Laden wurde abgelehnt; geladen wird nichts."
SATZ_KATALOG = "Das geladene Video ließ sich nicht in den Katalog übernehmen."
SATZ_LAURA_START = "Laura ist nicht gestartet oder nicht rechtzeitig bereit geworden."
SATZ_OHNE_SPRACHE = "Laura hat kein Transkript geliefert; ohne Text wird nicht weiter gemessen."
SATZ_OHNE_SZENEN = "Laura hat keine Schnitte gefunden; ohne Szenen wird nicht weiter gemessen."
SATZ_MESSEN = "Das Vermessen mit Laura ist nicht gelungen; der Grund steht im Protokoll."
SATZ_MESSUNG_LESEN = "Die Messung im Katalog ist nicht lesbar."
SATZ_BOGEN = "Aus den Standbildern ließ sich kein Kontaktbogen bauen."
SATZ_MODELL_WARTET = "Die Modell-Tür antwortet gerade nicht brauchbar; die Übernahme wartet."
SATZ_MODELL = "Die Modell-Tür hat keine brauchbare Antwort geliefert."
SATZ_UNERWARTET = "Ein unerwarteter Fehler ist aufgetreten; der Grund steht im Protokoll."
SATZ_ALT = f"Nach {AUFBEWAHRUNG_TAGE} Tagen ohne Abschluss aufgeräumt."
SATZ_UNKLAR = "Die Auswahl-Datei ist gerade nicht lesbar; die Übernahme wartet."
SATZ_ZURUECK = "Die Auswahl ist nicht mehr da; die Übernahme ist beendet."
SATZ_FEHLT_GERADE = "Die Auswahl-Datei fehlt gerade; die Übernahme wartet."
ZURUECK_ZEIGEN_TAGE = 7                  # so lange zeigt die Stand-Notiz eine zurueckgenommene Auswahl
SATZ_ANFRAGEN = f"Die Grenze von {ANFRAGEN_MAX} Modell-Anfragen für diese Auswahl ist erreicht."
SATZ_ABWEISUNGEN = f"Die Tür hat {ABWEISUNGEN_MAX}-mal wegen der Tagesgrenze abgewiesen."
# Stufe 2: Skill-Entwurf eines Erklaervideos (Schritt 6b)
SATZ_NAME_LANG = ("Der Name des Skill-Entwurfs wäre länger, als die Regie erlaubt (die Nummer hat zu viele Stellen); "
                  "geladen wird nichts.")
SATZ_FREIGEGEBEN = "Ein Skill dieses Namens ist freigegeben; die Übernahme ändert ihn nicht."
SATZ_ORDNER_FREMD = ("Unter dem Namen des Skill-Entwurfs liegt ein Ordner, der nicht der eigene unveränderte Entwurf "
                     "ist; nichts angefasst.")
SATZ_REGIE_UNLESBAR = ("Die Ablage der Regie, ihr Ordner der Skills oder ihr Freigabe-Register ist gerade nicht "
                       "lesbar; die Übernahme wartet.")
SATZ_KATALOG_WARTET = "Der Eintrag des Vorbilds im Katalog ist gerade nicht lesbar; die Übernahme wartet."
SATZ_ZWEIMAL_SKILL = ("Der Skill-Entwurf hat die Prüfung zweimal nicht bestanden; im Ordner der Skills liegt nichts, "
                      "die Antworten liegen in den Fassungen.")
SATZ_SCHREIBEN = ("Der geprüfte Skill-Entwurf ließ sich gerade nicht ablegen; der nächste Durchgang legt dieselbe "
                  "Antwort ab.")


def _satz(fehler: BaseException) -> str:
    """Feste Zuordnung Fehlerart -> eigener Satz; nie der Text der Ausnahme selbst (ausser den festen Saetzen der
    Modell-Tuer aus ``modell.EIGENE_SAETZE``)."""
    if isinstance(fehler, HolenEndgueltig):
        return HOLEN_SAETZE.get(fehler.art, HOLEN_SAETZE["form"])
    if isinstance(fehler, LadeProgrammFehlt):
        return SATZ_LADEPROGRAMM
    if isinstance(fehler, HolenAbgebrochen):
        return SATZ_LADEN
    if isinstance(fehler, HolenAbgelehnt):
        return SATZ_LADEN_ABGELEHNT
    if isinstance(fehler, MessFehler):
        text = str(fehler)
        if text.startswith(_OHNE_SPRACHE):
            return SATZ_OHNE_SPRACHE
        if text.startswith(_OHNE_SZENEN):
            return SATZ_OHNE_SZENEN
        return SATZ_MESSEN
    if isinstance(fehler, KatalogFehler):
        return SATZ_KATALOG
    if isinstance(fehler, LauraStartFehler):
        return SATZ_LAURA_START
    if isinstance(fehler, (modell.ModellWartet, modell.ModellGescheitert)):
        if str(fehler) in modell.EIGENE_SAETZE:
            return str(fehler)
        return SATZ_MODELL_WARTET if isinstance(fehler, modell.ModellWartet) else SATZ_MODELL
    if isinstance(fehler, KontaktbogenFehler):
        return SATZ_BOGEN
    if isinstance(fehler, AnleitungLiegtSchon):
        return SATZ_LIEGT_SCHON
    return SATZ_UNERWARTET


def _grund(fehler: BaseException) -> str:
    """Der Text der Ausnahme, einzeilig und gekuerzt, nur fuer Protokoll und Fassung."""
    text = " ".join(f"{type(fehler).__name__}: {fehler}".split())
    return text[:400]


def schalter_an(umgebung: Mapping[str, str] | None = None) -> bool:
    return (os.environ if umgebung is None else umgebung).get(SCHALTER, "").strip() == "an"


@dataclass(frozen=True)
class Einstellungen:
    wissen: Path                      # Wissensordner am PC (knowledge)
    ablage: Path                      # Ablage der Regie (VIDEO_SKILL_ABLAGE)
    tuer: str                         # Modell-Tuer, http://127.0.0.1:<port>
    laura_python: Path | None         # Python der Laura-Umgebung


def einstellungen_aus_umgebung() -> Einstellungen | None:
    """Aus ``VIDEO_SKILL_ABLAGE``, ``VORBILD_WISSEN``, ``VORBILD_UEBERNAHME_TUER`` und ``VORBILD_LAURA_PYTHON``;
    ohne Ablage ``None``."""
    ablage = ablage_aus_umgebung()
    if ablage is None:
        return None
    wissen = os.environ.get(WISSEN_VARIABLE, "").strip()
    python = os.environ.get(PYTHON_VARIABLE, "").strip()
    return Einstellungen(wissen=Path(wissen) if wissen else WISSEN_VORGABE, ablage=ablage,
                         tuer=modell.tuer_aus_umgebung(), laura_python=Path(python) if python else None)


def voraussetzungen_pruefen(einstellungen: Einstellungen) -> str | None:
    """Was vor dem Laden eingerichtet sein muss; ``None``, wenn alles da ist, sonst ein Satz."""
    try:
        befehl_aus_umgebung()
    except HolenAbgelehnt as fehler:
        return str(fehler)
    python = einstellungen.laura_python
    try:
        python_da = python is not None and python.is_file()
    except OSError:
        python_da = False
    if not python_da:
        return f"Laura ist nicht eingerichtet ({PYTHON_VARIABLE} zeigt auf keine Datei)."
    if not modell.tuer_gueltig(einstellungen.tuer):
        return "Die Modell-Tür ist nicht eingerichtet (nur http://127.0.0.1:<port>)."
    return None


def _speicher_frei_gb() -> float:
    stand = psutil.virtual_memory()
    return stand.available / 1024 ** 3


@dataclass
class Werkzeuge:
    """Alles, was nach aussen greift; die Tests geben Attrappen."""

    holer: Callable[..., Any]            # holer(erlaubt=...) baut den Holer
    laura: Callable[..., AbstractContextManager[Any]]     # laura(python, ordner, gestartet=...)
    messen: Callable[[Path, Any], Any]
    fragen: Callable[[str, dict], str]
    cli_messen: Callable[[], str | None]        # cli_messung.im_arbeiter_pruefen mit dem Befehl der Tuer
    speicher_frei_gb: Callable[[], float]
    melden: Callable[[str], None]
    jetzt: Callable[[], datetime]
    voraussetzungen: Callable[[Einstellungen], str | None]
    schlafen: Callable[[float], None] = time.sleep
    tuer_pruefen: Callable[[str], str | None] = modell.tuer_erreichbar   # Nachpruefung A


def werkzeuge_aus_umgebung(melden: Callable[[str], None], *,
                           tuer_befehl: cli_messung.TuerBefehlBauen | None = None) -> Werkzeuge:
    """Die echten Werkzeuge. ``tuer_befehl`` baut den Befehl der Tuer fuer die Messung der CLI; der Arbeiter reicht
    ihn hinein, denn dieser Code importiert nichts aus ``spaces/marketing``. Ohne ihn wartet jede Messung."""
    return Werkzeuge(holer=LadeHoler, laura=LauraLauf, messen=katalog_messen, fragen=modell.fragen,
                     cli_messen=lambda: cli_messung.im_arbeiter_pruefen(tuer_befehl),
                     speicher_frei_gb=_speicher_frei_gb, melden=melden,
                     jetzt=lambda: datetime.now().astimezone(), voraussetzungen=voraussetzungen_pruefen)


# --- kleine Bausteine ------------------------------------------------------------------------


def _auswahl_ordner(einstellungen: Einstellungen) -> Path:
    """``Vorbilder/Auswahl`` im Wissen, geprueft (``wissen.im_wissen``); sonst ``WissenUnsicher``."""
    return im_wissen(einstellungen.wissen, "Vorbilder", "Auswahl")


def _wissen_pruefen(einstellungen: Einstellungen) -> None:
    """Alle Orte, die die Uebernahme im Wissen liest oder schreibt; ``WissenUnsicher``, wenn einer nicht sicher ist."""
    im_wissen(einstellungen.wissen, "Vorbilder", "Auswahl")
    im_wissen(einstellungen.wissen, "Vorbilder", NOTIZ)
    im_wissen(einstellungen.wissen, "Bauanleitungen")


def _videos_weg(eintrag: Path) -> None:
    """Jede Videodatei direkt im Eintrag loeschen (die Kopie und jede halbe Datei)."""
    try:
        kandidaten = list(eintrag.iterdir())
    except OSError:
        return
    for kandidat in kandidaten:
        if kandidat.suffix.lower() in ENDUNGEN or kandidat.name == "video.teil":
            try:
                if not kandidat.is_dir():
                    kandidat.unlink()
            except OSError:
                LOG.warning("Videokopie in %s laesst sich nicht loeschen", eintrag.name)


def _eintrag_ordner(einstellungen: Einstellungen, kuerzel: object) -> Path | None:
    if not isinstance(kuerzel, str) or not KUERZEL.fullmatch(kuerzel):
        return None
    return katalog_ordner(einstellungen.ablage) / kuerzel


MARKE = "uebernahme.json"
_MARKE_MAX = 1024


def _marke_schreiben(ordner: Path, auswahl: Auswahl) -> None:
    """Nachpruefung C: die eigene Marke, als Erstes im neuen Eintrag (vor der ersten Byte des Videos)."""
    roh = json.dumps({"marke": auswahl.marke, "nummer": auswahl.nummer, "gewaehlt_am": auswahl.gewaehlt_am},
                     ensure_ascii=False).encode("utf-8")
    with open(ordner / MARKE, "xb") as strom:
        strom.write(roh)
        strom.flush()
        os.fsync(strom.fileno())


def _marke(ordner: Path) -> str | None:
    """Der Schluessel aus der eigenen Marke im Katalog-Eintrag, sonst ``None``. Nur eine gepruefte kleine Datei in
    einem echten Ordner zaehlt; kein Raten am Inhalt (Nachpruefung C)."""
    datei = ordner / MARKE
    try:
        if umweg(ordner) or not ordner.is_dir() or umweg(datei) or not datei.is_file():
            return None
        if datei.stat().st_size > _MARKE_MAX:
            return None
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(daten, dict) or set(daten) != {"marke", "nummer", "gewaehlt_am"}:
        return None
    marke, nummer, gewaehlt_am = daten["marke"], daten["nummer"], daten["gewaehlt_am"]
    if (not isinstance(marke, str) or not KURZNAME.fullmatch(marke) or not isinstance(nummer, int)
            or isinstance(nummer, bool) or nummer < 1 or not isinstance(gewaehlt_am, str)
            or not 0 < len(gewaehlt_am) <= 40 or "@" in gewaehlt_am):
        return None
    return f"{marke}-{nummer}@{gewaehlt_am}"


def _eigene_im_katalog(einstellungen: Einstellungen) -> dict[str, str]:
    """Alle Katalog-Eintraege mit eigener Marke: Kuerzel -> Schluessel. Findet eigene Reste auch ohne Zustand."""
    katalog = katalog_ordner(einstellungen.ablage)
    try:
        namen = [p.name for p in katalog.iterdir() if KUERZEL.fullmatch(p.name)] if katalog.is_dir() else []
    except OSError:
        return {}
    gefunden: dict[str, str] = {}
    for name in sorted(namen):
        schluessel = _marke(katalog / name)
        if schluessel is not None:
            gefunden[name] = schluessel
    return gefunden


def _eigene_eintraege(eintrag: Mapping[str, object]) -> list[str]:
    """Alle Katalog-Kuerzel, die die Uebernahme fuer diese Auswahl angelegt hat (Fund 1)."""
    namen = [n for n in (eintrag.get("eintraege") or []) if isinstance(n, str)] if isinstance(
        eintrag.get("eintraege"), list) else []
    if isinstance(eintrag.get("eintrag"), str) and eintrag["eintrag"] not in namen:
        namen.append(eintrag["eintrag"])
    return [n for n in namen if KUERZEL.fullmatch(n)]


def _fassungen_ort(einstellungen: Einstellungen, schluessel: str) -> Path:
    """``<Ablage>/uebernahme/<kurzname>-<nr>``, geprueft wie ein Weg im Wissen (Nachpruefung B): ist er eine
    Verknuepfung oder Junction, ``WissenUnsicher``, und dort wird nichts geschrieben oder geloescht."""
    try:
        return im_wissen(uebernahme_ordner(einstellungen.ablage), _fassungs_name(schluessel))
    except WissenUnsicher:
        raise WissenUnsicher(SATZ_ABLAGE) from None


def _material_weg(einstellungen: Einstellungen, schluessel: str, eintrag: Mapping[str, object], *,
                  fassungen_ganz: bool) -> None:
    """Fremdes Material einer Auswahl loeschen (Pruefung, Fund 3): in jedem eigenen Katalog-Eintrag Transkript,
    Standbilder und Videodateien (ein nicht fertig gemessener Eintrag verschwindet ganz); Messung und
    ``quelle.json`` bleiben. Die Fassungen ganz (Zuruecknahme) oder bis auf ``messwerte.json`` (nach der Frist).
    Ist der Ort der Fassungen nicht sicher, bleiben sie, und am Ende kommt ``WissenUnsicher``."""
    try:
        basis: Path | None = _fassungen_ort(einstellungen, schluessel)
    except WissenUnsicher:
        basis = None
    namen = set(_eigene_eintraege(eintrag)) | {k for k, s in _eigene_im_katalog(einstellungen).items()
                                                if s == schluessel}
    for kuerzel in sorted(namen):
        katalog = _eintrag_ordner(einstellungen, kuerzel)
        if katalog is None or _marke(katalog) != schluessel:      # Nachpruefung C: nur mit passender Marke
            continue
        if not _gemessen(katalog):
            shutil.rmtree(katalog, ignore_errors=True)
            continue
        (katalog / TRANSKRIPT).unlink(missing_ok=True)
        bilder = katalog / "bilder"
        if bilder.is_dir() and not umweg(bilder):
            for bild in bilder.iterdir():
                if bild.is_file() and not umweg(bild):
                    bild.unlink(missing_ok=True)
        _videos_weg(katalog)
    if basis is None:
        LOG.warning(SATZ_ABLAGE)
        raise WissenUnsicher(SATZ_ABLAGE)
    namen = eintrag.get("fassungen")
    for name in namen if isinstance(namen, list) else []:
        if not isinstance(name, str) or "/" in name or "\\" in name or name.startswith(".") or not name:
            continue
        fassung = basis / name
        if not fassung.is_dir() or umweg(fassung):
            continue
        if fassungen_ganz:
            shutil.rmtree(fassung, ignore_errors=True)
            continue
        for datei in fassung.iterdir():
            if datei.name != "messwerte.json" and datei.is_file() and not umweg(datei):
                datei.unlink(missing_ok=True)


def _zuruecknehmen(einstellungen: Einstellungen, zustand: Zustand, schluessel: str, jetzt: datetime) -> None:
    """Ausgang „zurückgenommen“ mit Zeitpunkt; Transkript, Standbilder und Fassungen sofort weg (Fund 3). Keine
    Meldung: der Betreiber hat selbst zurueckgenommen (Entscheidung im Plan, Fund 12d)."""
    zustand.setzen(schluessel, stand=ZURUECK, satz="", abgeschlossen=jetzt.isoformat())
    zustand.entfernen(schluessel, "fehlt", "bestanden")
    try:
        _material_weg(einstellungen, schluessel, zustand.eintrag(schluessel), fassungen_ganz=True)
        zustand.setzen(schluessel, aufgeraeumt=True)
    except (OSError, WissenUnsicher) as fehler:
        LOG.warning("Material nach der Zuruecknahme nicht ganz geloescht (%s); die Frist raeumt es",
                    type(fehler).__name__)


def _gemessen(ordner: Path | None) -> bool:
    if ordner is None:
        return False
    try:
        return eintrag_lesen(ordner).get("auswertung") == "gemessen"
    except KatalogFehler:
        return False


GILT, WEG, FEHLT_GERADE, UNLESBAR = "gilt", "weg", "fehlt", "unlesbar"


def _gilt_noch(einstellungen: Einstellungen, auswahl: Auswahl) -> str:
    """``GILT``; ``WEG`` (an ihrer Stelle liegt eine neue Auswahl mit anderem ``gewaehlt_am``); ``FEHLT_GERADE``
    (die Datei fehlt: mitten im Schritt nur „wartet“, Nachpruefung F); ``UNLESBAR`` (da, aber nicht lesbar oder
    halb: kein Zuruecknehmen, Pruefung Fund 4)."""
    art, gelesen = eine_lesen(_auswahl_ordner(einstellungen), _fassungs_name(auswahl.schluessel))
    if art == FEHLT:
        return FEHLT_GERADE
    if art != GUT or gelesen is None:
        return UNLESBAR
    return GILT if gelesen.schluessel == auswahl.schluessel else WEG


def _zahl(wert: object) -> int:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert > 0 else 0


def _json_schreiben(datei: Path, daten: object) -> None:
    datei.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")


def _fassungs_name(schluessel: str) -> str:
    return schluessel.split("@", 1)[0]


class _Lauf:
    """Eine Uebernahme einer Auswahl in einem Durchgang."""

    def __init__(self, einstellungen: Einstellungen, werkzeuge: Werkzeuge, zustand: Zustand, auswahl: Auswahl,
                 notiz: Callable[[], None]) -> None:
        self.e, self.w, self.zustand, self.a = einstellungen, werkzeuge, zustand, auswahl
        self.s = auswahl.schluessel
        self._notiz = notiz
        self.fassung: Path | None = None
        self._ordner: Path | None = None                 # Katalog-Eintrag, sobald angesehen wird
        if not isinstance(zustand.eintrag(self.s).get("begonnen"), str):   # Nachpruefung B: einmal, nie erneuert
            zustand.setzen(self.s, begonnen=werkzeuge.jetzt().isoformat())
        if "format" not in zustand.eintrag(self.s):     # Nacharbeit 4: woran ein Formatwechsel erkannt wird
            zustand.setzen(self.s, format=auswahl.format)

    # Zustand fortschreiben ----------------------------------------------------------------------

    def _speichern(self) -> None:
        self.zustand.speichern()

    def _wartet(self, satz: str, *, melden: bool = False) -> str:
        vorher = self.zustand.eintrag(self.s)
        self.zustand.setzen(self.s, stand=WARTET, satz=satz)
        if melden and vorher.get("gemeldet") != satz:
            self.w.melden(f"Vorbild-Übernahme wartet: {satz}")
            self.zustand.setzen(self.s, gemeldet=satz)
        LOG.info("%s wartet", self.a.anzeige)
        return WARTET

    def _satz(self, fehler: BaseException) -> str:
        """Eigener Satz zum Fehler; der Grund geht ins Protokoll."""
        LOG.warning("%s: %s", self.a.anzeige, _grund(fehler))
        return _satz(fehler)

    def _ergebnis(self, ergebnis: str, satz: str = "", grund: str = "") -> None:
        if self.fassung is not None:
            daten = {"ergebnis": ergebnis, "satz": satz, **({"grund": grund} if grund else {})}
            _json_schreiben(self.fassung / "ergebnis.json", daten)

    def _gescheitert(self, satz: str, *, ergebnis: bool = True) -> str:
        self.zustand.setzen(self.s, stand=GESCHEITERT, satz=satz, abgeschlossen=self.w.jetzt().isoformat())
        if ergebnis:
            self._ergebnis(GESCHEITERT, satz)
        self.w.melden(f"Vorbild {self.a.marke} Nummer {self.a.nummer}: gescheitert.")
        LOG.info("%s gescheitert", self.a.anzeige)
        return GESCHEITERT

    def _versuch_gescheitert(self, satz: str) -> str:
        if self.zustand.versuche(self.s) >= VERSUCHE_MAX:
            return self._gescheitert(f"{satz} {SATZ_VERSUCHE}")
        return self._wartet(f"{satz} {SATZ_ZWEITER}")

    def _zurueck(self) -> str:
        _zuruecknehmen(self.e, self.zustand, self.s, self.w.jetzt())
        self.fassung = None                              # die Fassung ist geloescht
        self._speichern()
        LOG.info("%s zurueckgenommen", self.a.anzeige)
        return ZURUECK

    def _noch_gueltig(self) -> str:
        """Gilt die Auswahl noch? Fehlt die Datei, nach ``WIEDERLESEN_S`` noch einmal lesen (Fund 4)."""
        stand = _gilt_noch(self.e, self.a)
        if stand == FEHLT_GERADE:
            self.w.schlafen(WIEDERLESEN_S)
            stand = _gilt_noch(self.e, self.a)
        return stand

    def _fehlt_gerade(self) -> str:
        """Nachpruefung F: mitten im Schritt fehlt die Datei. Nichts wird geloescht; dieser Durchgang zaehlt als
        erster, in dem sie fehlt. Fehlt sie auch zu Beginn des naechsten, ist sie zurueckgenommen
        (``_verschwundene_zaehlen``, dieselbe Regel wie zwischen den Durchgaengen)."""
        self.zustand.setzen(self.s, fehlt=max(1, _zahl(self.zustand.eintrag(self.s).get("fehlt"))))
        return self._wartet(SATZ_FEHLT_GERADE)

    def _bereit(self) -> str | None:
        """Messung der CLI vor dem Laden und vor dem Ansehen (``cli_messung``): besteht sie nicht, wartet die
        Auswahl und es geht eine Meldung (nur beim Wechsel in diesen Satz)."""
        satz = self.w.cli_messen()
        return self._wartet(satz, melden=True) if satz else None

    # Stufe 2: Skill-Entwurf ---------------------------------------------------------------------

    @property
    def _skill(self) -> bool:
        return self.a.format == ERKLAERVIDEO

    def _eigene_skills(self) -> dict[str, object]:
        """Alle Eintraege ``skill`` im Zustand, die Eigentum begruenden (Schluessel der Auswahl -> Eintrag); Eigentum
        steht nur hier. Nachpruefung B: ein noch nicht angenommener Eintrag zaehlt nur, solange er schreibt."""
        return {schluessel: eintrag["skill"] for schluessel, eintrag in self.zustand.eintraege().items()
                if _traegt_eigentum(eintrag)}

    def _eintrag_ohne_eigentum_weg(self) -> None:
        """Ein Eintrag ``skill`` dieser Auswahl, der nicht angenommen ist, geht (samt ``SCHREIBT``)."""
        skill = self.zustand.eintrag(self.s).get("skill")
        if not (isinstance(skill, dict) and skill.get("angenommen") is True):
            self.zustand.entfernen(self.s, "skill", SCHREIBT)

    def _skill_vorpruefen(self) -> str | None:
        """Schritt 1 der Stufe 2, was nicht am Modell liegt (ohne den Katalog-Eintrag): Name, Ablage, Ordner der
        Skills, Freigabe-Register, Ordner des Namens. ``None``, wenn es weitergeht; sonst ``wartet`` (nicht lesbar,
        kein Versuch) oder ``gescheitert`` (Name zu lang, freigegeben, Ordner nicht der eigene unveraenderte
        Entwurf). In keinem Fall geht eine Anfrage hinaus oder wird etwas angefasst."""
        return self._skill_rahmen() or self._skill_ordner()

    def _skill_ordner(self) -> str | None:
        """Der Ordner des Namens fehlt oder ist ein eigener unveraenderter Entwurf (``eigentum.ordner_stand`` gegen
        alle Eintraege ``skill`` im Zustand); sonst ``wartet`` bzw. ``gescheitert``."""
        name = eigentum.skill_name(self.a.marke, self.a.nummer)
        assert name is not None                          # geprueft in _skill_rahmen
        stand, _ = eigentum.ordner_stand(skills_ordner(self.e.ablage) / name, self._eigene_skills())
        if stand == eigentum.UNLESBAR:
            return self._wartet(SATZ_REGIE_UNLESBAR)
        if stand == eigentum.FREMD:
            self._eintrag_ohne_eigentum_weg()            # Nachpruefung B: kein veralteter Eintrag bleibt stehen
            return self._gescheitert(SATZ_ORDNER_FREMD)
        return None

    def _skill_rahmen(self) -> str | None:
        """Name, Ablage, Ordner der Skills und Freigabe-Register (alles ausser dem Ordner des Namens)."""
        name = eigentum.skill_name(self.a.marke, self.a.nummer)
        if name is None:
            return self._gescheitert(SATZ_NAME_LANG)
        skills = skills_ordner(self.e.ablage)
        try:
            if umweg(self.e.ablage) or not self.e.ablage.is_dir():
                return self._wartet(SATZ_REGIE_UNLESBAR)
            if os.path.lexists(skills) and (umweg(skills) or not skills.is_dir()):
                return self._wartet(SATZ_REGIE_UNLESBAR)
            register = freigaben_lesen(self.e.ablage)
        except Exception as fehler:                      # FreigabeFehler, OSError: nicht lesbar heisst warten
            LOG.warning("%s: %s", self.a.anzeige, _grund(fehler))
            return self._wartet(SATZ_REGIE_UNLESBAR)
        if name in register:
            return self._gescheitert(SATZ_FREIGEGEBEN)
        return None

    def _skill_frueh(self) -> str | None:
        """Frueh-Ausstieg der Stufe 2: Der Zustand dieser Auswahl kennt den Entwurf, und der Ordner liegt unveraendert
        da (angenommen, oder der Arbeiter starb waehrend des Schreibens, ``SCHREIBT``): nur noch Schritt 7. Ein
        Eintrag ohne beides begruendet kein Eigentum (Nachpruefung B). Sonst die Vorpruefung."""
        name = eigentum.skill_name(self.a.marke, self.a.nummer)
        eigen = self.zustand.eintrag(self.s).get("skill")
        if (name is not None and eigentum.eintrag_gueltig(eigen) and isinstance(eigen, dict) and eigen["name"] == name
                and _traegt_eigentum(self.zustand.eintrag(self.s))):
            stand, _ = eigentum.ordner_stand(skills_ordner(self.e.ablage) / name, {self.s: eigen})
            if stand == eigentum.EIGEN:
                versuche = _zahl(self.zustand.eintrag(self.s).get("ansehen"))
                if versuche >= ANSEHEN_MAX:
                    return self._gescheitert(SATZ_VERSUCHE)
                self.zustand.setzen(self.s, ansehen=versuche + 1, skill={**eigen, "angenommen": True})
                self.zustand.entfernen(self.s, SCHREIBT)
                self._speichern()
                try:
                    return self._abschliessen()
                except Exception as fehler:
                    return self._ansehen_gescheitert(self._satz(fehler))
        return self._skill_vorpruefen()

    def _ansehen_zuruecknehmen(self) -> None:
        """Der Versuch des Ansehens zaehlt nicht (es lag nicht an der Antwort)."""
        self.zustand.setzen(self.s, ansehen=max(0, _zahl(self.zustand.eintrag(self.s).get("ansehen")) - 1))

    def _antwort_pruefen(self, antwort: str, transkript: str, messung: dict) -> list[str]:
        """Saetze der Pruefung (leer heisst bestanden); schreibt nichts. Die Saetze koennen Text des Modells tragen:
        sie gehen nur an das Modell und in die Fassung."""
        if not self._skill:
            return pruefen(antwort, transkript)
        entwurf, saetze = zerlegen(antwort)
        if entwurf is None:
            return saetze
        name = eigentum.skill_name(self.a.marke, self.a.nummer) or ""
        return entwurf_pruefen(entwurf, name=name, transkript=transkript, messung=messung)

    def _anfrage(self, messung: dict, transkript: str, boegen: list[Path], saetze: list[str] | None) -> dict:
        if not self._skill:
            return modell.anfrage_bauen(messung=messung, transkript=transkript, wunsch=self.a.wunsch, boegen=boegen,
                                        saetze=saetze)
        return skill_anfrage.anfrage_bauen(name=eigentum.skill_name(self.a.marke, self.a.nummer) or "",
                                           messung=messung, transkript=transkript, wunsch=self.a.wunsch,
                                           boegen=boegen, saetze=saetze)

    def _skill_schreiben(self, antwort: str) -> str:
        """Schritte 3 und 4 der Stufe 2: erneut Name, Ablage und Register; dann Name, Pruefsumme und erwartete
        ``herkunft.json`` in den Zustand und speichern; als Letztes der Blick auf den Ordner des Namens; dann sofort
        ``entwurf_annehmen`` (nie ``letzter_versuch``). Ist der Ordner beim letzten Blick nicht der eigene
        unveraenderte Entwurf (oder nicht lesbar), verschwindet der eben eingetragene Eintrag wieder, damit kein
        spaeterer Durchgang einen fremden Ordner als eigenen ansieht. Lehnt die Annahme ab, liegt das nicht an der
        Antwort: „wartet“, kein Versuch verbraucht; die Saetze stehen nur in der Fassung."""
        if (ende := self._skill_rahmen()) is not None:
            if ende == WARTET:
                self._ansehen_zuruecknehmen()
            return ende
        entwurf, _ = zerlegen(antwort)
        name = eigentum.skill_name(self.a.marke, self.a.nummer)
        assert entwurf is not None and name is not None and self._ordner is not None   # geprueft in Schritt 2
        heute = self.w.jetzt().date()
        self.zustand.setzen(self.s, skill=eigentum.eintrag_bauen(name, entwurf, self._ordner.name, heute))
        self._speichern()                                # steht im Zustand, bevor geschrieben wird
        if (ende := self._skill_ordner()) is not None:   # Nacharbeit 3: als Letztes vor dem Schreiben
            self.zustand.entfernen(self.s, "skill", SCHREIBT)
            if ende == WARTET:
                self._ansehen_zuruecknehmen()
            self._speichern()
            return ende
        # Nachpruefung B: Erst ab hier begruendet der noch nicht angenommene Eintrag Eigentum (Absturz waehrend des
        # Schreibens); stirbt der Arbeiter davor, gilt ein spaeter vorgefundener Ordner nicht als eigener.
        self.zustand.setzen(self.s, **{SCHREIBT: True})
        self._speichern()
        annahme = entwurf_annehmen(entwurf, name=name, mandant=ALLGEMEIN, vorbild=self._ordner.name, heute=heute,
                                   wurzel=self.e.ablage)
        if not annahme.angenommen:
            LOG.warning("%s: Skill-Entwurf nicht abgelegt (Saetze in der Fassung)", self.a.anzeige)
            self.zustand.entfernen(self.s, "skill", SCHREIBT)   # die gemerkte Antwort baut ihn neu
            self._ergebnis(WARTET, SATZ_SCHREIBEN, " ".join("; ".join(annahme.fehler).split())[:2000])
            self._ansehen_zuruecknehmen()
            self._speichern()
            return self._wartet(SATZ_SCHREIBEN)
        self.zustand.setzen(self.s, skill={**self.zustand.eintrag(self.s)["skill"], "angenommen": True})
        self.zustand.entfernen(self.s, SCHREIBT)
        self._speichern()
        return self._abschliessen()

    # Schritte -------------------------------------------------------------------------------------

    def ausfuehren(self) -> str:
        ordner = _eintrag_ordner(self.e, self.zustand.eintrag(self.s).get("eintrag"))
        if self._skill:
            if (ende := self._skill_frueh()) is not None:
                return ende
            if not _gemessen(ordner):
                ordner_oder_ende = self._laden_und_messen()
                if isinstance(ordner_oder_ende, str):
                    return ordner_oder_ende
                ordner = ordner_oder_ende
            assert ordner is not None
            return self._ansehen(ordner)
        name = dateiname(self.a.marke, self.a.nummer)
        if im_wissen(self.e.wissen, "Bauanleitungen", name).exists():
            if self.zustand.eintrag(self.s).get("bauanleitung") != name.removesuffix(".md"):
                return self._gescheitert(SATZ_LIEGT_SCHON)
            versuche = _zahl(self.zustand.eintrag(self.s).get("ansehen"))
            if versuche >= ANSEHEN_MAX:
                return self._gescheitert(SATZ_VERSUCHE)
            self.zustand.setzen(self.s, ansehen=versuche + 1)    # auch dieser Schritt zaehlt (Fund 8)
            self._speichern()
            try:                                         # die eigene, schon geschriebene: nur noch Schritt 7
                return self._abschliessen()
            except Exception as fehler:
                return self._ansehen_gescheitert(self._satz(fehler))
        if not _gemessen(ordner):
            ordner_oder_ende = self._laden_und_messen()
            if isinstance(ordner_oder_ende, str):
                return ordner_oder_ende
            ordner = ordner_oder_ende
        assert ordner is not None
        return self._ansehen(ordner)

    def _laden_und_messen(self) -> Path | str:
        if self.zustand.versuche(self.s) >= VERSUCHE_MAX:
            return self._gescheitert(SATZ_VERSUCHE)
        heute: date = self.w.jetzt().date()
        if self.zustand.heute_begonnen(heute) >= TAG_MAX:
            return self._wartet(SATZ_TAG)
        satz = self.w.voraussetzungen(self.e)
        if satz:
            return self._wartet(satz)
        if (warten := self._bereit()) is not None:
            return warten
        if self.w.speicher_frei_gb() < SPEICHER_MIN_GB:
            return self._wartet(SATZ_SPEICHER)

        self.zustand.versuch_beginnen(self.s, heute)
        self.zustand.setzen(self.s, stand=LAEUFT, satz="", schritt="laden")
        self._speichern()
        self._notiz()
        def angelegt(neu: Path) -> None:                # Fund 1: der Name steht im Zustand vor dem Kopieren
            _marke_schreiben(neu, self.a)                # Nachpruefung C: als Erstes die eigene Marke
            bisher = _eigene_eintraege(self.zustand.eintrag(self.s))
            self.zustand.setzen(self.s, eintrag=neu.name, eintraege=[*bisher, neu.name])
            self._speichern()

        try:
            ordner = aus_adresse(self.a.adresse, rechte=RECHTE, format=self.a.format,
                                 holer=self.w.holer(erlaubt=self.a.laden_erlaubt),
                                 wurzel=self.e.ablage, angelegt=angelegt, vorsatz=HOLEN_VORSATZ)
        except HolenEndgueltig as fehler:
            return self._gescheitert(self._satz(fehler))
        except LadeProgrammFehlt as fehler:              # Fund 12b: nichts geladen, kein Versuch, kein Tag
            self.zustand.versuch_zuruecknehmen(self.s, heute)
            return self._wartet(self._satz(fehler))
        except KatalogFehler as fehler:
            return self._versuch_gescheitert(self._satz(fehler))
        except Exception as fehler:                      # Fund 8: zaehlt als Versuch, bleibt nie auf „läuft“
            return self._versuch_gescheitert(self._satz(fehler))
        try:                                             # Nachpruefung C: die Kopie geht, was auch fliegt
            self.zustand.setzen(self.s, schritt="messen")
            self._speichern()
            if self._noch_gueltig() == WEG:              # fehlt oder unlesbar: weiter messen, danach erneut geprueft
                return self._zurueck()

            arbeitsordner = uebernahme_ordner(self.e.ablage) / f".laura-{self.w.jetzt().strftime('%Y%m%dT%H%M%S')}"
            def gestartet(pid: int, start: float) -> None:   # Fund 2: sofort nach dem Start, vor der Bereitschaft
                self.zustand.setzen(self.s, laura={"pid": pid, "start": start})
                self._speichern()

            try:
                with self.w.laura(self.e.laura_python or Path(), arbeitsordner, gestartet=gestartet) as lauf:
                    self.w.messen(ordner, lauf.client)
            except LauraStartFehler as fehler:
                self.zustand.entfernen(self.s, "laura")
                return self._versuch_gescheitert(self._satz(fehler))
            except MessFehler as fehler:
                self.zustand.entfernen(self.s, "laura")
                satz = self._satz(fehler)
                if satz in (SATZ_OHNE_SPRACHE, SATZ_OHNE_SZENEN):
                    return self._gescheitert(satz)
                return self._versuch_gescheitert(satz)
            except WissenUnsicher:
                raise
            except Exception as fehler:
                self.zustand.entfernen(self.s, "laura")
                return self._versuch_gescheitert(self._satz(fehler))
        except WissenUnsicher:                           # der Durchgang wartet, kein Versuch
            raise
        except Exception as fehler:                      # Fund 8: zaehlt als Versuch, bleibt nie auf „läuft“
            self.zustand.entfernen(self.s, "laura")
            return self._versuch_gescheitert(self._satz(fehler))
        finally:
            _videos_weg(ordner)              # Schritt 4: die Kopie ist weg, sobald gemessen ist (oder nicht)
        self.zustand.entfernen(self.s, "laura")
        self.zustand.setzen(self.s, schritt="gemessen")
        self._speichern()
        stand = self._noch_gueltig()
        if stand == WEG:
            return self._zurueck()
        if stand == FEHLT_GERADE:                        # gemessen bleibt: der naechste Durchgang sieht nur noch an
            return self._fehlt_gerade()
        if stand == UNLESBAR:
            return self._wartet(SATZ_UNKLAR)
        return ordner

    def _ansehen(self, ordner: Path) -> str:
        """Schritte 5 bis 7. Pruefung, Fund 8: Jeder Versuch und jede Anfrage steht im Zustand, bevor sie beginnt;
        hoechstens ``ANSEHEN_MAX`` Versuche, ``ANFRAGEN_JE_VERSUCH`` Anfragen je Versuch und ``ANFRAGEN_MAX`` je
        Auswahl. Jede unerwartete Ausnahme zaehlt als Versuch."""
        self._ordner = ordner
        try:
            transkript, messung = gemessen_lesen(ordner)
        except KatalogFehler as fehler:
            LOG.warning("%s: %s", self.a.anzeige, _grund(fehler))
            if self._skill:                              # Stufe 2: nicht lesbar heisst warten, ohne Anfrage
                return self._wartet(SATZ_KATALOG_WARTET)
            return self._gescheitert(SATZ_MESSUNG_LESEN)
        if self._skill and (ende := self._skill_vorpruefen()) is not None:
            return ende                                  # Stufe 2, Schritt 1: vor der ersten Anfrage
        eintrag = self.zustand.eintrag(self.s)
        if _zahl(eintrag.get("ansehen")) >= ANSEHEN_MAX:
            return self._gescheitert(SATZ_VERSUCHE)
        # Nacharbeit 1: Eine gemerkte, bestandene Antwort braucht kein Modell. Fuer das reine Nachschreiben gelten
        # weder die Grenze der Anfragen noch warten_bis, die Messung der CLI oder die Pruefung der Tuer.
        gemerkt = self._gemerkte_antwort(transkript, messung)
        if gemerkt is None:
            if _zahl(eintrag.get("anfragen")) >= ANFRAGEN_MAX:
                return self._gescheitert(SATZ_ANFRAGEN)
            bis = eintrag.get("warten_bis")
            if isinstance(bis, str) and self.w.jetzt().date().isoformat() < bis:
                return self._wartet(modell.SATZ_BUDGET)
            if (warten := self._bereit()) is not None:
                return warten
            if (satz := self.w.tuer_pruefen(self.e.tuer)) is not None:   # Nachpruefung A: ohne Tuer entsteht nichts
                return self._wartet(satz)
        try:
            _fassungen_ort(self.e, self.s)
        except WissenUnsicher:
            return self._wartet(SATZ_ABLAGE)
        self.zustand.setzen(self.s, stand=LAEUFT, satz="", schritt="ansehen",
                            ansehen=_zahl(eintrag.get("ansehen")) + 1)
        if gemerkt is None:
            self.zustand.entfernen(self.s, "warten_bis")
        self._speichern()
        self._notiz()
        self._offen_behalten = False
        try:
            return self._ansehen_versuch(ordner, transkript, messung, gemerkt)
        except Exception as fehler:
            satz = self._satz(fehler)
            self._ergebnis(WARTET, satz, _grund(fehler))
            return self._ansehen_gescheitert(satz)
        finally:
            if not self._offen_behalten:                 # nur nach „nicht gesendet“ wird die Fassung weiter genutzt
                self.zustand.entfernen(self.s, "offen_fassung")

    def _ansehen_gescheitert(self, satz: str) -> str:
        if _zahl(self.zustand.eintrag(self.s).get("ansehen")) >= ANSEHEN_MAX:
            return self._gescheitert(f"{satz} {SATZ_VERSUCHE}")
        return self._wartet(f"{satz} {SATZ_ZWEITER}")

    def _anfrage_zaehlen(self, delta: int) -> int:
        anzahl = max(0, _zahl(self.zustand.eintrag(self.s).get("anfragen")) + delta)
        self.zustand.setzen(self.s, anfragen=anzahl)
        self._speichern()
        return anzahl

    def _nicht_gelaufen(self, fehler: modell.ModellWartet, runde: int) -> str:
        """Die Anfrage hat das Modell nicht erreicht (nicht gesendet oder Tagesgrenze): sie zaehlt nicht, und war es
        die erste Runde, zaehlt auch der Versuch nicht."""
        self._anfrage_zaehlen(-1)
        if runde == 1 and self.fassung is not None:      # Nachpruefung A: der naechste Durchgang nimmt dieselbe
            self.zustand.setzen(self.s, offen_fassung=self.fassung.name)
            self._offen_behalten = True
        if runde == 1:
            self.zustand.setzen(self.s, ansehen=max(0, _zahl(self.zustand.eintrag(self.s).get("ansehen")) - 1))
        satz = self._satz(fehler)
        self._ergebnis(WARTET, satz, _grund(fehler))
        if isinstance(fehler, modell.ModellBudget):
            abweisungen = _zahl(self.zustand.eintrag(self.s).get("abweisungen")) + 1
            self.zustand.setzen(self.s, abweisungen=abweisungen,
                                warten_bis=(self.w.jetzt().date() + timedelta(days=1)).isoformat())
            if abweisungen >= ABWEISUNGEN_MAX:
                return self._gescheitert(f"{satz} {SATZ_ABWEISUNGEN}", ergebnis=False)
        return self._wartet(satz)

    def _gemerkte_antwort(self, transkript: str, messung: dict) -> tuple[Path, str] | None:
        """Eine schon bestandene Antwort (Fund 4: vor dem Schreiben war die Auswahl-Datei unlesbar); sie wird erneut
        geprueft und ohne neue Anfrage verwendet."""
        gemerkt = self.zustand.eintrag(self.s).get("bestanden")
        if not isinstance(gemerkt, dict):
            return None
        name, runde = gemerkt.get("fassung"), gemerkt.get("runde")
        if (not isinstance(name, str) or name not in (self.zustand.eintrag(self.s).get("fassungen") or [])
                or name.startswith(".") or "/" in name or "\\" in name
                or not isinstance(runde, int) or not 1 <= runde <= RUNDEN):
            return None
        try:
            fassung = _fassungen_ort(self.e, self.s) / name
        except WissenUnsicher:
            return None
        datei = fassung / f"antwort-{runde}.md"
        try:
            if umweg(fassung) or umweg(datei) or not datei.is_file() or datei.stat().st_size > 4 * modell.ANTWORT_MAX:
                return None
            antwort = datei.read_bytes().decode("utf-8")              # ohne Textmodus: zeichengleich
        except (OSError, UnicodeDecodeError):
            return None
        return (fassung, antwort) if not self._antwort_pruefen(antwort, transkript, messung) else None

    def _offene_fassung(self) -> Path | None:
        """Die Fassung, deren erste Anfrage nicht gesendet wurde (Ort im Zustand), wenn sie noch sicher da ist."""
        eintrag = self.zustand.eintrag(self.s)
        name = eintrag.get("offen_fassung")
        if (not isinstance(name, str) or not name or name.startswith(".") or "/" in name or "\\" in name
                or name not in (eintrag.get("fassungen") or [])):
            return None
        try:
            fassung = _fassungen_ort(self.e, self.s) / name
        except WissenUnsicher:
            return None
        return fassung if fassung.is_dir() and not umweg(fassung) else None

    def _ansehen_versuch(self, ordner: Path, transkript: str, messung: dict,
                         gemerkt: tuple[Path, str] | None = None) -> str:
        if gemerkt is not None:
            self.fassung, antwort = gemerkt
            return self._schreiben(antwort, messung)
        _fassungen_ort(self.e, self.s)                   # Nachpruefung B; wirft WissenUnsicher
        offen = self._offene_fassung()
        boegen: list[Path] = []
        if offen is not None:                            # Nachpruefung A: angelegt, aber nie gesendet
            self.fassung = offen
            boegen = sorted(offen.glob("bogen-*.jpg"), key=lambda p: int(p.stem.split("-")[1]))
        else:
            self.fassung = fassung_anlegen(uebernahme_ordner(self.e.ablage), _fassungs_name(self.s), self.w.jetzt())
            fassungen = self.zustand.eintrag(self.s).get("fassungen") or []
            self.zustand.setzen(self.s, fassungen=[*fassungen, self.fassung.name])
            self._speichern()
            _json_schreiben(self.fassung / "messwerte.json", {k: v for k, v in messung.items() if k != "bilder"})
        if not boegen:
            try:
                kachel = KACHEL_QUER if self._skill else KACHEL_HOCH
                boegen = [b.datei for b in boegen_bauen(ordner, messung.get("bilder", []), self.fassung,
                                                        kachel=kachel)]
            except KontaktbogenFehler as fehler:
                return self._gescheitert(self._satz(fehler))

        saetze: list[str] | None = None
        antwort = ""
        for runde in range(1, RUNDEN + 1):
            if _zahl(self.zustand.eintrag(self.s).get("anfragen")) >= ANFRAGEN_MAX:
                return self._gescheitert(SATZ_ANFRAGEN)
            anfrage = self._anfrage(messung, transkript, boegen, saetze)
            _json_schreiben(self.fassung / f"anfrage-{runde}.json", modell.ohne_bilder(anfrage))
            self._anfrage_zaehlen(+1)                    # steht im Zustand, bevor die Anfrage hinausgeht
            try:
                antwort = self.w.fragen(self.e.tuer, anfrage)
            except (modell.ModellNichtGesendet, modell.ModellBudget) as fehler:
                return self._nicht_gelaufen(fehler, runde)
            except modell.ModellWartet as fehler:
                satz = self._satz(fehler)
                self._ergebnis(WARTET, satz, _grund(fehler))
                return self._ansehen_gescheitert(satz)
            except modell.ModellGescheitert as fehler:
                satz = self._satz(fehler)
                self._ergebnis(GESCHEITERT, satz, _grund(fehler))
                return self._gescheitert(satz, ergebnis=False)
            # Nacharbeit 5: ein einzelnes Surrogat der Tuer darf das Ablegen nicht sprengen; eine solche Antwort
            # besteht nie und wird darum nie als gemerkte Antwort wieder gelesen.
            # Nachpruefung A: newline="" beim Schreiben und Lesen, damit die gemerkte Antwort zeichengleich bleibt.
            (self.fassung / f"antwort-{runde}.md").write_text(antwort, encoding="utf-8", errors="backslashreplace",
                                                              newline="")
            saetze = self._antwort_pruefen(antwort, transkript, messung)
            _json_schreiben(self.fassung / f"pruefung-{runde}.json", saetze)
            if not saetze:
                self.zustand.setzen(self.s, bestanden={"fassung": self.fassung.name, "runde": runde})
                self._speichern()
                break
        else:
            return self._gescheitert(SATZ_ZWEIMAL_SKILL if self._skill else SATZ_ZWEIMAL)
        return self._schreiben(antwort, messung)

    def _schreiben(self, antwort: str, messung: dict) -> str:
        stand = self._noch_gueltig()
        if stand == WEG:
            return self._zurueck()
        if stand == FEHLT_GERADE:                        # die bestandene Antwort bleibt gemerkt; kein Versuch
            self._ansehen_zuruecknehmen()
            return self._fehlt_gerade()
        if stand == UNLESBAR:                            # die bestandene Antwort bleibt gemerkt
            return self._ansehen_gescheitert(SATZ_UNKLAR)
        if self._skill:                                  # Stufe 2: Schritt 6b statt 6a, keine Bauanleitung
            return self._skill_schreiben(antwort)
        name = dateiname(self.a.marke, self.a.nummer)
        text = bauen(antwort, marke=self.a.marke, nummer=self.a.nummer, messung=messung, heute=self.w.jetzt().date())
        try:
            im_wissen(self.e.wissen, "Bauanleitungen", name)
            schreiben(im_wissen(self.e.wissen, "Bauanleitungen"), name, text)
        except AnleitungLiegtSchon as fehler:
            return self._gescheitert(self._satz(fehler))
        self.zustand.setzen(self.s, bauanleitung=name.removesuffix(".md"))
        self._speichern()
        return self._abschliessen()

    def _abschliessen(self) -> str:
        """Schritt 7 nach geschriebener Bauanleitung (auch beim naechsten Durchgang, ohne neue Anfrage)."""
        stand_setzen(self.a, UEBERNOMMEN)
        self.zustand.setzen(self.s, stand=FERTIG, satz="", abgeschlossen=self.w.jetzt().isoformat())
        self._ergebnis(FERTIG)
        self.w.melden(f"Vorbild {self.a.marke} Nummer {self.a.nummer}: fertig.")
        LOG.info("%s fertig", self.a.anzeige)
        return FERTIG


# --- Durchgang -------------------------------------------------------------------------------


def _zeilen(gut: list[Auswahl], liegen: list[Liegen], zustand: Zustand, jetzt: datetime) -> list[Zeile]:
    zeilen: list[Zeile] = []
    for auswahl in gut:
        eintrag = zustand.eintrag(auswahl.schluessel)
        stand = eintrag.get("stand")
        bauanleitung = eintrag.get("bauanleitung") if isinstance(eintrag.get("bauanleitung"), str) else ""
        satz = eintrag.get("satz") if isinstance(eintrag.get("satz"), str) else ""
        skill = eintrag.get("skill")
        if (stand == FERTIG or auswahl.stand == UEBERNOMMEN) and eigentum.eintrag_gueltig(skill) and isinstance(
                skill, dict) and skill["angenommen"]:
            zeilen.append(Zeile(auswahl.anzeige, FERTIG, skill=skill["name"]))      # Stufe 2: Skill-Entwurf
        elif stand == FERTIG or auswahl.stand == UEBERNOMMEN:
            zeilen.append(Zeile(auswahl.anzeige, FERTIG, bauanleitung=bauanleitung))
        elif stand == GESCHEITERT:
            zeilen.append(Zeile(auswahl.anzeige, GESCHEITERT, satz))
        elif stand == ZURUECK:                           # Fund 4: nie „wartet. In der Reihe.“ fuer etwas Beendetes
            zeilen.append(Zeile(auswahl.anzeige, ZURUECK, SATZ_ZURUECK))
        elif stand == LAEUFT:
            zeilen.append(Zeile(auswahl.anzeige, LAEUFT))
        else:
            zeilen.append(Zeile(auswahl.anzeige, WARTET, satz or SATZ_IN_DER_REIHE))
    zeilen += _zurueckgenommene(gut, zustand, jetzt)
    zeilen += [Zeile(l.name, "liegt", l.satz) for l in liegen]
    return zeilen


def _zurueckgenommene(gut: list[Auswahl], zustand: Zustand, jetzt: datetime) -> list[Zeile]:
    """Nachpruefung F: zurueckgenommene Auswahlen ``ZURUECK_ZEIGEN_TAGE`` lang aus dem Zustand, auch ohne Datei;
    nicht, wenn an derselben Stelle eine Auswahl liegt (die hat ihre eigene Zeile)."""
    da = {a.schluessel for a in gut} | {a.anzeige for a in gut}
    zeilen: list[Zeile] = []
    for schluessel, eintrag in sorted(zustand.eintraege().items()):
        if eintrag.get("stand") != ZURUECK or schluessel in da:
            continue
        ende = _zeitpunkt(eintrag.get("abgeschlossen"))
        if ende is None or jetzt - ende > timedelta(days=ZURUECK_ZEIGEN_TAGE):
            continue
        marke, _, nummer = _fassungs_name(schluessel).rpartition("-")
        anzeige = f"{marke} Nummer {nummer}"
        if KURZNAME.fullmatch(marke) and nummer.isdigit() and anzeige not in da:
            zeilen.append(Zeile(anzeige, ZURUECK, SATZ_ZURUECK))
    return zeilen


def _verschwundene_zaehlen(einstellungen: Einstellungen, zustand: Zustand, gut: list[Auswahl],
                           jetzt: datetime) -> None:
    """Pruefung, Fund 4: Eine angefangene Auswahl, deren Datei fehlt, gilt erst als zurueckgenommen, wenn sie in
    ``FEHLT_DURCHGAENGE`` Durchgaengen in Folge fehlt; liegt an ihrer Stelle eine neue Auswahl (anderes
    ``gewaehlt_am``), sofort. Eine unlesbare Datei aendert nichts."""
    da = {a.schluessel for a in gut}
    for schluessel, eintrag in zustand.eintraege().items():
        if eintrag.get("stand") in (FERTIG, GESCHEITERT, ZURUECK):
            continue
        if schluessel in da:
            if eintrag.get("fehlt"):
                zustand.entfernen(schluessel, "fehlt")
            continue
        art, gelesen = eine_lesen(_auswahl_ordner(einstellungen), _fassungs_name(schluessel))
        if art == GUT and gelesen is not None and gelesen.schluessel != schluessel:
            _zuruecknehmen(einstellungen, zustand, schluessel, jetzt)
        elif art == FEHLT:
            fehlt = _zahl(eintrag.get("fehlt")) + 1
            if fehlt >= FEHLT_DURCHGAENGE:
                _zuruecknehmen(einstellungen, zustand, schluessel, jetzt)
            else:
                zustand.setzen(schluessel, fehlt=fehlt)


SCHREIBT = "skill_schreibt"                      # Feld der Auswahl: entwurf_annehmen laeuft (Nachpruefung B)


def _traegt_eigentum(eintrag: Mapping[str, object]) -> bool:
    """Begruendet der Eintrag ``skill`` dieser Auswahl Eigentum? Nur, wenn er angenommen ist oder das Schreiben schon
    begonnen hatte (``SCHREIBT``); ein Eintrag von davor (abgelehnt, Absturz vor dem letzten Blick) nie."""
    skill = eintrag.get("skill")
    return isinstance(skill, dict) and (skill.get("angenommen") is True or eintrag.get(SCHREIBT) is True)


def _formatwechsel(einstellungen: Einstellungen, zustand: Zustand, auswahl: Auswahl) -> bool:
    """Nacharbeit 4: Traegt eine offene Auswahl bei gleichem ``gewaehlt_am`` ein anderes Format als ihr Eintrag im
    Zustand (ohne Angabe: ``reel``, Stufe 1 kannte nur das), gilt sie als geaenderte Auswahl: das alte Material geht
    wie bei einer Zuruecknahme (``_material_weg``), und der Eintrag beginnt neu mit dem neuen Format. Nur der Eintrag
    ``skill`` bleibt, denn Eigentum steht allein dort. Laesst sich das alte Material nicht sicher aufraeumen, wartet
    die Auswahl und laeuft in diesem Durchgang nicht; Rueckgabe ``False``."""
    eintrag = zustand.eintrag(auswahl.schluessel)
    if not eintrag or eintrag.get("format", REEL) == auswahl.format:
        return True
    try:
        _material_weg(einstellungen, auswahl.schluessel, eintrag, fassungen_ganz=True)
    except (OSError, WissenUnsicher) as fehler:
        LOG.warning("%s: altes Material nach dem Formatwechsel nicht aufgeraeumt (%s)", auswahl.anzeige,
                    type(fehler).__name__)
        zustand.setzen(auswahl.schluessel, stand=WARTET, satz=SATZ_AUFRAEUMEN_FEHLER)
        return False
    zustand.entfernen(auswahl.schluessel, *[feld for feld in eintrag if feld not in ("skill", SCHREIBT)])
    zustand.setzen(auswahl.schluessel, format=auswahl.format)
    LOG.info("%s: Format geaendert, die Uebernahme beginnt neu", auswahl.anzeige)
    return True


def durchgang(einstellungen: Einstellungen, werkzeuge: Werkzeuge) -> str:
    """Ein Durchgang; Rueckgabe ein kurzer Satz fuer das Log (ohne fremden Text)."""
    if not schalter_an():
        return "aus"
    try:
        _wissen_pruefen(einstellungen)
    except WissenUnsicher as fehler:
        LOG.warning("Wissensordner nicht sicher: %s", fehler)
        return f"wartet: {fehler}"
    ordner = uebernahme_ordner(einstellungen.ablage)
    try:
        with Sperre(ordner):
            return _durchgang(einstellungen, werkzeuge, ordner)
    except SperreBelegt as fehler:
        return str(fehler)
    except WissenUnsicher as fehler:                 # waehrend des Durchgangs entstanden
        LOG.warning("Wissensordner nicht sicher: %s", fehler)
        return f"wartet: {fehler}"


def _durchgang(einstellungen: Einstellungen, werkzeuge: Werkzeuge, ordner: Path) -> str:
    zustand = Zustand.laden(ordner)
    gut, liegen = auswahlen(_auswahl_ordner(einstellungen))

    def notiz() -> None:
        aktuell, liegend = auswahlen(_auswahl_ordner(einstellungen))
        try:
            im_wissen(einstellungen.wissen, "Vorbilder", NOTIZ)
            notiz_schreiben(im_wissen(einstellungen.wissen, "Vorbilder"), _zeilen(aktuell, liegend, zustand, werkzeuge.jetzt()),
                            werkzeuge.jetzt())
        except (OSError, ValueError, WissenUnsicher) as fehler:
            LOG.warning("Stand-Notiz nicht geschrieben (%s)", type(fehler).__name__)

    _verschwundene_zaehlen(einstellungen, zustand, gut, werkzeuge.jetzt())
    gehalten = {a.schluessel for a in gut if a.stand == OFFEN and not _formatwechsel(einstellungen, zustand, a)}
    for auswahl in gut:                  # Schritt 7 nachziehen, falls die Zentrale die Datei zurueckgesetzt hat
        if auswahl.stand == OFFEN and zustand.eintrag(auswahl.schluessel).get("stand") == FERTIG:
            stand_setzen(auswahl, UEBERNOMMEN)
    offen = [a for a in gut if a.stand == OFFEN and a.schluessel not in gehalten
             and zustand.eintrag(a.schluessel).get("stand") not in (FERTIG, GESCHEITERT, ZURUECK)]
    ergebnis = "nichts zu tun"
    try:
        if offen:
            ergebnis = f"{offen[0].anzeige}: {_Lauf(einstellungen, werkzeuge, zustand, offen[0], notiz).ausfuehren()}"
    finally:
        zustand.speichern()
        notiz()
    return ergebnis


# --- Neustart und Aufraeumen -----------------------------------------------------------------


def _reste_weg(ordner: Path, vorsatz: str) -> None:
    try:
        reste = [p for p in ordner.iterdir() if p.name.startswith(vorsatz) and p.is_dir() and not p.is_symlink()]
    except OSError:
        return
    for rest in reste:
        shutil.rmtree(rest, ignore_errors=True)


def nach_neustart(einstellungen: Einstellungen, werkzeuge: Werkzeuge) -> None:
    """Beim Start des Arbeiters: verwaiste Laura beenden, liegende Videokopien und Wegwerf-Ordner loeschen, eine
    laufende Uebernahme auf ``wartet`` setzen (der Schritt wird wiederholt).

    Pruefung, Fund 1, und Nachpruefung C: Jeder Katalog-Eintrag mit eigener Marke (``MARKE``, als Erstes im neuen
    Eintrag angelegt), der nicht fertig gemessen ist, verschwindet ganz, samt ``video.teil``; gefunden wird er auch
    bei kaputtem ``zustand.json``. Ein Eintrag ohne passende Marke wird nie angefasst, auch wenn sein Name im Zustand
    steht; Wegwerf-Ordner nur mit eigenem Vorsatz.

    Pruefung, Fund 2: laeuft unabhaengig vom Schalter, aber nur, wenn ``<Ablage>/uebernahme/zustand.json`` da ist;
    dann wird nichts im Wissen gelesen und nichts geladen."""
    ordner = uebernahme_ordner(einstellungen.ablage)
    if not (ordner / "zustand.json").is_file():
        return
    try:
        with Sperre(ordner):
            zustand = Zustand.laden(ordner)
            for schluessel, eintrag in zustand.eintraege().items():
                laura = eintrag.get("laura")
                if isinstance(laura, dict) and isinstance(laura.get("pid"), int) and isinstance(
                        laura.get("start"), (int, float)):
                    verwaist_beenden(laura["pid"], float(laura["start"]))
                zustand.entfernen(schluessel, "laura")
                bleiben = [k for k in _eigene_eintraege(eintrag)
                           if (ort := _eintrag_ordner(einstellungen, k)) is not None and _marke(ort) == schluessel]
                zustand.setzen(schluessel, eintraege=bleiben)
                if eintrag.get("eintrag") not in bleiben:
                    zustand.entfernen(schluessel, "eintrag")
                if eintrag.get("stand") == LAEUFT:
                    zustand.setzen(schluessel, stand=WARTET, satz=SATZ_NEUSTART)
            for kuerzel in _eigene_im_katalog(einstellungen):
                kopie = katalog_ordner(einstellungen.ablage) / kuerzel
                if _gemessen(kopie):
                    _videos_weg(kopie)
                    continue
                shutil.rmtree(kopie, ignore_errors=True)
                if kopie.exists():
                    _videos_weg(kopie)
                    continue
                for schluessel, eintrag in zustand.eintraege().items():
                    namen = _eigene_eintraege(eintrag)
                    if kuerzel in namen:
                        zustand.setzen(schluessel, eintraege=[n for n in namen if n != kuerzel])
                        if eintrag.get("eintrag") == kuerzel:
                            zustand.entfernen(schluessel, "eintrag")
            _reste_weg(ordner, ".laura-")
            _reste_weg(katalog_ordner(einstellungen.ablage), HOLEN_VORSATZ)
            zustand.speichern()
    except SperreBelegt:
        LOG.warning("Nach dem Neustart haelt noch ein anderer Prozess die Sperre")


def _zeitpunkt(wert: object) -> datetime | None:
    if not isinstance(wert, str):
        return None
    try:
        zeit = datetime.fromisoformat(wert)
    except ValueError:
        return None
    return zeit if zeit.tzinfo is not None else None


def aufraeumen(einstellungen: Einstellungen, jetzt: datetime) -> int:
    """28 Tage nach dem Ausgang: Transkript und Standbilder im Katalog und alles in den Fassungen ausser
    ``messwerte.json`` loeschen. Messung, ``quelle.json`` und die Bauanleitung bleiben. Rueckgabe: Zahl der
    aufgeraeumten Uebernahmen.

    Pruefung, Fund 3: Jeder Ausgang zaehlt ab ``abgeschlossen``; ein alter Stand ohne Zeitpunkt ab ``aktualisiert``.
    Nachpruefung B: Eine nicht abgeschlossene Auswahl zaehlt ab ``begonnen`` (einmal gesetzt, nie erneuert).
    Eine Auswahl, die seit 28 Tagen nicht weiterkam, wird mit festem Satz beendet und ebenso aufgeraeumt. Laeuft wie
    ``nach_neustart`` unabhaengig vom Schalter, nur mit eigenem ``zustand.json``."""
    ordner = uebernahme_ordner(einstellungen.ablage)
    if not (ordner / "zustand.json").is_file():
        return 0
    frist = timedelta(days=AUFBEWAHRUNG_TAGE)
    try:
        with Sperre(ordner):
            zustand = Zustand.laden(ordner)
            anzahl = 0
            for schluessel, eintrag in zustand.eintraege().items():
                if eintrag.get("aufgeraeumt"):
                    continue
                stand = eintrag.get("stand")
                if stand in (FERTIG, GESCHEITERT, ZURUECK):
                    ende = _zeitpunkt(eintrag.get("abgeschlossen")) or _zeitpunkt(eintrag.get("aktualisiert"))
                else:
                    ende = _zeitpunkt(eintrag.get("begonnen")) or _zeitpunkt(eintrag.get("aktualisiert"))
                if ende is None or jetzt - ende < frist:
                    continue
                if stand not in (FERTIG, GESCHEITERT, ZURUECK):
                    zustand.setzen(schluessel, stand=GESCHEITERT, satz=SATZ_ALT, abgeschlossen=jetzt.isoformat())
                elif not isinstance(eintrag.get("abgeschlossen"), str):
                    zustand.setzen(schluessel, abgeschlossen=ende.isoformat())
                try:                                 # Nachpruefung K: ein Fehler gilt nur fuer diesen Eintrag
                    _material_weg(einstellungen, schluessel, zustand.eintrag(schluessel), fassungen_ganz=False)
                except (OSError, WissenUnsicher):
                    LOG.warning(SATZ_AUFRAEUMEN_FEHLER)
                    continue
                zustand.setzen(schluessel, aufgeraeumt=True)
                anzahl += 1
            zustand.speichern()
            return anzahl
    except SperreBelegt:
        return 0


EIGENE_SAETZE = frozenset({*HOLEN_SAETZE.values(), SATZ_LADEPROGRAMM, SATZ_LADEN, SATZ_LADEN_ABGELEHNT, SATZ_KATALOG,
                           SATZ_LAURA_START, SATZ_OHNE_SPRACHE, SATZ_OHNE_SZENEN, SATZ_MESSEN, SATZ_MESSUNG_LESEN,
                           SATZ_BOGEN, SATZ_MODELL_WARTET, SATZ_MODELL, SATZ_UNERWARTET, SATZ_LIEGT_SCHON,
                           SATZ_ZWEIMAL, SATZ_VERSUCHE, SATZ_TAG, SATZ_SPEICHER, SATZ_NEUSTART, SATZ_ANFRAGEN,
                           SATZ_UNKLAR, SATZ_ALT, SATZ_ABLAGE, SATZ_FEHLT_GERADE,
                           SATZ_NAME_LANG, SATZ_FREIGEGEBEN, SATZ_ORDNER_FREMD, SATZ_REGIE_UNLESBAR,
                           SATZ_KATALOG_WARTET, SATZ_ZWEIMAL_SKILL, SATZ_SCHREIBEN,
                           *modell.EIGENE_SAETZE})

__all__ = ["Einstellungen", "Werkzeuge", "aufraeumen", "durchgang", "einstellungen_aus_umgebung", "nach_neustart",
           "schalter_an", "voraussetzungen_pruefen", "werkzeuge_aus_umgebung", "MESSUNG"]

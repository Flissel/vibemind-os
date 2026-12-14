"""Ablauf eines Custom Space: einen geprueften Auftrag befoerdern und einen Space wieder entfernen.

Befoerdern heisst: Code nach Gitea legen, Abbild bauen, Container auf der VM starten, pruefen, ob er
antwortet, und den Eintrag in der Zusatzdatei auf ``laeuft`` setzen. Die einzelnen Schritte stehen in
``custom_gitea`` und ``custom_laufzeit``; dieses Modul ist nur die Reihenfolge, die Vorbedingungen, die
Fehlerbehandlung und der Zustand. Die Schritte sind ueber ``Schritte`` austauschbar (Tests).

Die Vorbedingungen werden geprueft, **bevor** Gitea oder die VM angefasst werden; waehrend eines Zugs des
Vibe-Coders wird nicht befoerdert. Pruefen und Platz belegen laufen unter einer Modul-Sperre, damit zwei
gleichzeitige Aufrufe nicht denselben Platz nehmen. Der Ablauf nimmt zuerst einen Schnappschuss des
Zielordners (unter der Sperre des Vibe-Coders; ist sie belegt, scheitert er mit ``GRUND_VIBE``) und prueft danach noch einmal, ob der Auftrag geprueft ist; Hochladen und Bauen sehen nur
diesen Schnappschuss, so gehoert "geprueft" zum befoerderten Code.
Im Hintergrund laeuft der Ablauf in einem Daemon-Faden ``custom-<kennung>``.

Scheitert nach ``laeuft`` die Anbindung an OpenFang oder die Aufnahme ins Gehirn an etwas Voruebergehendem,
steht im Eintrag ``nachholen``: was fehlt (``teil``), fuer welche Fassung (``marke``, ``fingerabdruck`` der
bestaetigten Agenten-Datei), die Agenten-Beschreibung aus dem Schnappschuss, Zahl der Versuche, der naechste
Zeitpunkt und ein Satz fuer die Seite. ``nachholen_wache`` versucht es beim Start des Dienstes und danach im Takt
erneut, mit wachsendem Abstand und hoechstens ``NACHHOLEN_MAX`` Versuchen; angebunden wird nur genau diese
Beschreibung und nur, solange dieselbe Fassung laeuft.

Marke: ein Space gehoert der Marke (Organisation), die ihn uebernommen hat (Feld ``org``; ohne Feld
``custom_ablage.ORG_VORGABE``). Befoerdern, Entfernen und ``liste`` handeln nur fuer die Marke der Anfrage: einen
Space einer anderen Marke gibt es fuer sie nicht (Entfernen: ``CustomUnbekannt``), eine neue Fassung aus einer
anderen Marke lehnt Befoerdern mit ``GRUND_ANDERE_MARKE`` ab. Sobald der Space laeuft, traegt der Ablauf seine
App-Kennung beim Zugangsdienst in die Bereiche seiner Marke ein (``zugang_bereiche``); scheitert das, steht im
Eintrag ``bereich_offen``. Vor dem Loeschen des Eintrags traegt Entfernen sie wieder aus; scheitert das, bleibt eine
offene Austragung in der Zusatzdatei. ``nachholen_wache`` holt beides beim Start und danach alle
``BEREICHE_TAKT_S`` nach (``bereiche_nachholen``). Die Grenze von drei laufenden Spaces gilt fuer alle Marken.

Nur Standardbibliothek.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

from spaces.coding import (custom_ablage, custom_gitea, custom_laufzeit, gehirn_anbindung, openfang_anbindung, pipeline,
                           space_form, zugang_bereiche)

_log = logging.getLogger(__name__)

GRUND_AUS = "Eigene Spaces sind noch nicht eingeschaltet."
GRUND_AGENT_GEAENDERT = ("Die Beschreibung des Agenten hat sich geändert. "
                         "Bitte die Seite neu laden und noch einmal bestätigen.")
GRUND_ADRESSE = "Die Adresse der VM für eigene Spaces ist nicht eingestellt."
GRUND_LESEN = "Die Liste der eigenen Spaces ist gerade nicht lesbar."
GRUND_ZIEL = "Der Auftrag hat keinen Zielordner."
GRUND_VOLL = "Es laufen schon 3 eigene Spaces. Entferne zuerst einen."
GRUND_VIBE = "Gerade bessert der Vibe-Coder nach. Bitte danach noch einmal versuchen."
GRUND_ANDERE_MARKE = "Dieser Space gehört einer anderen Marke."
GRUND_ORG = "Die Marke dieser Anfrage ist ungültig."
SATZ_BEREICH_OFFEN = ("Der Space ist entfernt, aber die Marke hat ihn noch in ihren Bereichen. "
                      "Bitte „Space entfernen“ noch einmal versuchen.")

SATZ_GITEA = "Code wird in Gitea abgelegt."
SATZ_BAUEN = "Das Abbild wird gebaut."
SATZ_STARTEN = "Der Space wird gestartet."
SATZ_ANTWORT = "Der Space antwortet."
SATZ_KEIN_AGENT = "Keine gültige Agenten-Datei"
SATZ_AGENT_ZU_GROSS = "Agent zu groß für die Liste"
SATZ_VERTRAG_ZU_GROSS = "Vertrag zu groß für die Liste; ohne Agent"
SATZ_VERWAIST_BEFOERDERN = "Der Dienst wurde während der Beförderung neu gestartet."
SATZ_VERWAIST_ENTFERNEN = "Der Dienst wurde während des Entfernens neu gestartet."
SATZ_VERWAIST_NEU_GESTARTET = "Der Dienst wurde beim Start der neuen Fassung neu gestartet. Bitte neu befördern."
IN_ARBEIT = ("wird_befoerdert", "wird_entfernt")
# Feld ``neue_fassung`` eines laufenden Eintrags: vor ``starten`` noch unberuehrt, ab ``starten`` angefasst.
NEUE_FASSUNG_IN_ARBEIT = ("wird_befoerdert", "wird_gestartet")

_sperre = threading.Lock()
_faeden: Dict[str, threading.Thread] = {}
# Kennung -> Marke des Laufs, der gerade in diesem Prozess arbeitet (Faden oder synchron). Ein Lauf nimmt
# die Marke nur weg, wenn sie noch seine eigene ist.
_aktiv: Dict[str, object] = {}
GRUND_FADEN = "Der Ablauf ließ sich nicht starten. Bitte noch einmal versuchen."
GRUND_NACHHOLEN = "Die Anbindung wird gerade nachgeholt. Bitte gleich noch einmal versuchen."

# Nachholen: Abstand nach dem n-ten gescheiterten Versuch (der letzte Wert gilt fuer alle weiteren), hoechstens
# ``NACHHOLEN_MAX`` Versuche samt dem ersten beim Befoerdern; die Wache schaut alle ``NACHHOLEN_TAKT_S`` nach.
NACHHOLEN_ABSTAENDE_S = (60, 300, 900, 1800, 3600)
NACHHOLEN_MAX = 8
NACHHOLEN_TAKT_S = 30.0
NACHHOLEN_TEILE = ("openfang", "gehirn")
# Bereiche beim Zugangsdienst (``bereich_offen``, offene Austragungen): beim Start, danach in diesem Abstand.
BEREICHE_TAKT_S = 300.0
# Kennungen, fuer die dieser Prozess gerade nachholt; Befoerdern und Entfernen warten so lange (Satz, kein Warten).
_nachholt: set = set()


class CustomFehler(Exception):
    """Ein Satz fuer den Menschen: warum der Space nicht befoerdert oder entfernt werden kann."""


class CustomUnbekannt(CustomFehler):
    """Den Space gibt es fuer diese Anfrage nicht (gar nicht oder nur in einer anderen Marke)."""


class Schritte:
    """Die austauschbaren Schritte des Ablaufs; die Vorgabe sind die echten aus Task 2 und 3."""

    def __init__(self) -> None:
        self.repo_sichern: Callable[[str, str], Any] = custom_gitea.repo_sichern
        self.naechste_marke: Callable[[str], str] = custom_gitea.naechste_marke
        self.hochladen: Callable[[Path, str, str, str], Any] = custom_gitea.hochladen
        self.bauen: Callable[[Path, str, str], Any] = custom_laufzeit.bauen
        self.starten: Callable[[str, str, str, int], Any] = custom_laufzeit.starten
        self.antwortet: Callable[[str, int], Optional[str]] = custom_laufzeit.antwortet
        self.entfernen: Callable[[str], Any] = custom_laufzeit.entfernen
        # OpenFang und Gehirn: ein Fehler hier stoppt weder den laufenden Space noch dessen Entfernen.
        self.anbinden: Callable[[str, str, str, Dict[str, Any]], Dict[str, Any]] = openfang_anbindung.anbinden
        self.abbinden: Callable[[str], Any] = openfang_anbindung.abbinden
        self.gehirn_aufnehmen: Callable[[str], Dict[str, Any]] = gehirn_anbindung.aufnehmen
        self.gehirn_entfernen: Callable[[str], Optional[str]] = gehirn_anbindung.entfernen
        # Zugangsdienst (Marke, App-Kennung): ``False`` heisst nachholen, nie ein Grund zu scheitern.
        self.bereich_aufnehmen: Callable[[str, str], bool] = zugang_bereiche.aufnehmen
        self.bereich_entfernen: Callable[[str, str], bool] = zugang_bereiche.entfernen


# --- Vorbedingungen --------------------------------------------------------------------------

def befoerderbar(sicht: Dict[str, Any]) -> Optional[str]:
    """None, wenn der Auftrag befoerdert werden darf, sonst der Grund als Satz."""
    if not isinstance(sicht, dict):
        return "Der Auftrag ist nicht lesbar."
    if sicht.get("form") != space_form.FORM:
        return "Nur ein Auftrag in der Space-Form lässt sich befördern."
    kennung = sicht.get("space_kennung")
    if not space_form.kennung_fuer_abbild(kennung):   # dieselbe Regel wie die Laufzeit, vor dem Belegen eines Platzes
        return "Der Auftrag hat keine gültige Kennung für den Space."
    abnahme = sicht.get("abnahme")
    if not isinstance(abnahme, dict) or abnahme.get("zustand") != "fertig":
        return "Die Abnahme des Auftrags ist nicht bestanden."
    pruefung = sicht.get("pruefung")   # Pflicht: ohne bestandenen App-Test keine Befoerderung
    zustand = pruefung.get("zustand") if isinstance(pruefung, dict) else None
    if zustand in ("wartet_auf_sandbox", "in_pruefung", "in_reparatur"):
        return "Der App-Test läuft noch."
    if zustand != "fertig_zum_testen":
        return "Der App-Test ist nicht bestanden oder steht noch aus."
    if sicht.get("zustand") != "fertig":
        return "Der Auftrag ist noch nicht fertig."
    return None


def _adresse() -> Optional[str]:
    roh = os.environ.get("CODING_CUSTOM_ADRESSE", "").strip()
    try:
        return str(ipaddress.IPv4Address(roh))
    except ValueError:
        return None


def liste(org: str) -> List[Dict[str, Any]]:
    """Die Eintraege der Zusatzdatei, die der Marke ``org`` gehoeren (``custom_ablage.org_von``)."""
    return [e for e in custom_ablage.lesen() if custom_ablage.org_von(e) == org]


def faden(kennung: str) -> Optional[threading.Thread]:
    """Der Faden des letzten Hintergrund-Ablaufs dieser Kennung (zum Abwarten in Tests)."""
    return _faeden.get(kennung)


@contextmanager
def als_laufend(kennung: str) -> Iterator[None]:
    """Markiert eine Kennung als in Arbeit in diesem Prozess (fuer Tests, die einen Eintrag ohne Faden anlegen)."""
    marke = object()
    with _sperre:
        _aktiv[kennung] = marke
    try:
        yield
    finally:
        _freigeben(kennung, marke)


def _freigeben(kennung: str, marke: object) -> None:
    """Nimmt die Marke ``_aktiv`` dieser Kennung weg, aber nur, wenn sie noch ``marke`` ist."""
    with _sperre:
        if _aktiv.get(kennung) is marke:
            del _aktiv[kennung]


# --- Haengende Zustaende ---------------------------------------------------------------------

def _schliessen(eintraege: List[Dict[str, Any]], nur: Optional[str] = None) -> List[str]:
    """Schliesst verwaiste Eintraege (ohne lebenden Ablauf). Der Aufrufer haelt die Sperre."""
    betroffen: List[str] = []
    for e in eintraege:
        kennung = str(e.get("kennung", ""))
        if (nur is not None and kennung != nur) or kennung in _aktiv:
            continue
        zustand = e.get("zustand")
        try:
            # Ein Container kann noch stehen: aufraeumen_offen haelt den Platz, bis "Space entfernen" es klaert.
            if zustand == "wird_befoerdert":
                custom_ablage.setzen(kennung, zustand="gescheitert", url="", neue_fassung=None,
                                     aufraeumen_offen=True, satz=SATZ_VERWAIST_BEFOERDERN)
            elif zustand == "wird_entfernt":
                custom_ablage.setzen(kennung, zustand="gescheitert", url="", aufraeumen_offen=True,
                                     satz=SATZ_VERWAIST_ENTFERNEN)
            elif zustand == "laeuft" and e.get("neue_fassung") == "wird_befoerdert":
                custom_ablage.setzen(kennung, neue_fassung=None, satz=SATZ_VERWAIST_BEFOERDERN)
            elif zustand == "laeuft" and e.get("neue_fassung") == "wird_gestartet":
                # Der alte Container war schon angefasst: ob einer laeuft und welcher, ist nicht bekannt.
                custom_ablage.setzen(kennung, zustand="gescheitert", url="", neue_fassung=None,
                                     aufraeumen_offen=True, satz=SATZ_VERWAIST_NEU_GESTARTET)
            else:
                continue
        except (OSError, ValueError) as fehler:
            _log.warning("Verwaister Eintrag %s ließ sich nicht schließen: %s", kennung, type(fehler).__name__)
            continue
        betroffen.append(kennung)
    return betroffen


def verwaiste_schliessen() -> List[str]:
    """Schliesst jeden Eintrag, der in Arbeit steht, ohne dass in diesem Prozess ein Ablauf dafuer laeuft
    (Neustart des Dienstes mitten im Ablauf). Gibt die betroffenen Kennungen zurueck."""
    with _sperre:
        try:
            eintraege = custom_ablage.lesen_streng()
        except (OSError, ValueError) as fehler:
            _log.warning("Die Liste der eigenen Spaces ist nicht lesbar: %s", type(fehler).__name__)
            return []
        return _schliessen(eintraege)


def _lesen_geschlossen(kennung: str) -> List[Dict[str, Any]]:
    """Unter der Sperre: streng lesen, den verwaisten Eintrag dieser Kennung schliessen, Liste liefern."""
    try:
        eintraege = custom_ablage.lesen_streng()
        if _schliessen(eintraege, kennung):
            eintraege = custom_ablage.lesen_streng()
    except (OSError, ValueError):
        raise CustomFehler(GRUND_LESEN) from None
    return eintraege


# --- Befoerdern ------------------------------------------------------------------------------

def _grund(fehler: BaseException, art: str) -> str:
    if isinstance(fehler, (custom_gitea.GiteaFehler, custom_laufzeit.LaufzeitFehler, CustomFehler,
                           openfang_anbindung.AnbindungFehler)):
        return str(fehler)
    return f"Die {art} brach ab ({type(fehler).__name__})."


def _schnappschuss(ziel: Path) -> Path:
    """Kopiert ``custom_gitea.dateien(ziel)`` einmal in einen frischen Temp-Ordner (relative Pfade bleiben).

    Hochladen und Bauen sehen nur diesen Stand; eine spaetere Aenderung im Zielordner erreicht sie nicht."""
    from spaces.coding import vibe   # erst hier: vibe zieht Sandbox und Vorschau nach
    if not vibe._sperre.acquire(blocking=False):   # ein Zug des Vibe-Coders aendert den Ordner gerade
        raise CustomFehler(GRUND_VIBE)
    try:
        quellen = custom_gitea.dateien(ziel)
        ordner = Path(tempfile.mkdtemp(prefix="custom-stand-"))
        try:
            for quelle in quellen:
                stelle = ordner / quelle.relative_to(ziel)
                stelle.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(quelle, stelle)
        except BaseException:
            shutil.rmtree(ordner, ignore_errors=True)
            raise
        return ordner
    finally:
        vibe._sperre.release()


def _noch_befoerderbar(auftrag_id: str, org: Optional[str] = None) -> None:
    """Nach dem Schnappschuss: gilt der Auftrag (der Marke ``org``) noch als geprueft? Sonst ``CustomFehler`` mit dem
    Grund."""
    try:
        grund = befoerderbar(pipeline.stand(auftrag_id, org))
    except pipeline.PipelineFehler as fehler:
        grund = str(fehler)
    if grund:
        raise CustomFehler(grund)


def _melden(kennung: str, **felder: Any) -> None:
    try:
        custom_ablage.setzen(kennung, **felder)
    except (OSError, ValueError) as fehler:
        _log.warning("Eintrag %s ließ sich nicht schreiben: %s", kennung, type(fehler).__name__)


def _bereich_eintragen(kennung: str, org: str, schritte: Schritte) -> bool:
    """Der Space laeuft: seine App-Kennung in die Bereiche der Marke ``org`` beim Zugangsdienst. Gelingt es nicht,
    steht ``bereich_offen`` im Eintrag (nachgeholt wird spaeter). Wirft nie; ``True`` bei Erfolg."""
    try:
        erfolg = bool(schritte.bereich_aufnehmen(org, custom_ablage.app_id(kennung)))
    except Exception as fehler:  # noqa: BLE001 - der Space laeuft weiter
        _log.warning("Bereich für %s ließ sich nicht eintragen: %s", kennung, type(fehler).__name__)
        erfolg = False
    _melden(kennung, bereich_offen=not erfolg)
    if erfolg:
        try:   # eine alte offene Austragung derselben Marke gilt nicht mehr: der Space ist wieder da
            custom_ablage.austragen_erledigt(org, kennung)
        except (OSError, ValueError) as fehler:
            _log.warning("Offene Austragung von %s ließ sich nicht aufheben: %s", kennung, type(fehler).__name__)
    return erfolg


def _bereich_austragen(kennung: str, org: str, schritte: Schritte) -> bool:
    """Vor dem Loeschen des Eintrags: die App-Kennung aus den Bereichen der Marke ``org``. Gelingt es nicht, bleibt
    eine offene Austragung stehen. ``True``, wenn der Eintrag geloescht werden darf (ausgetragen oder vorgemerkt);
    ``False``, wenn auch das Vormerken scheiterte: dann bliebe die Austragung sonst verloren. Wirft nie."""
    try:
        erfolg = bool(schritte.bereich_entfernen(org, custom_ablage.app_id(kennung)))
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Bereich für %s ließ sich nicht austragen: %s", kennung, type(fehler).__name__)
        erfolg = False
    if erfolg:
        return True
    try:
        custom_ablage.austragen_vormerken(org, kennung)
        return True
    except (OSError, ValueError) as fehler:
        _log.warning("Offene Austragung von %s ließ sich nicht vormerken: %s", kennung, type(fehler).__name__)
        return False


def _aufraeumen(kennung: str, schritte: Schritte) -> bool:
    """Entfernt den Container; True, wenn das gelang (dann steht sicher keiner mehr)."""
    try:
        schritte.entfernen(kennung)
        return True
    except Exception as weg:  # noqa: BLE001 - Aufraeumen darf den Grund nicht verdecken
        _log.warning("Aufräumen von %s gescheitert: %s", kennung, type(weg).__name__)
        return False


def _vertrag_fuer_gehirn(stand: Path, kennung: str) -> Optional[List[Dict[str, Any]]]:
    """Die geprueften Capabilities aus dem Vertrag im Schnappschuss, oder ``None``, wenn der Vertrag fehlt oder
    nicht gilt (dann steht der Space nicht in der Liste des Gehirns; die Befoerderung laeuft trotzdem)."""
    try:
        daten, gruende = space_form.vertrag_lesen(stand)
        if daten is not None:
            gruende = space_form.vertrag_pruefen(daten, kennung)
        if not gruende and daten is not None:
            return space_form.faehigkeiten_normalisiert(daten)
    except Exception as fehler:  # noqa: BLE001 - die Beförderung darf daran nicht scheitern
        gruende = [type(fehler).__name__]
    _log.warning("Der Vertrag von %s gilt nicht fuer das Gehirn (%d Gruende, erster: %s)", kennung, len(gruende),
                 str(gruende[0])[:200] if gruende else "?")
    return None


def _vertrag_roh(stand: Path, kennung: str) -> Optional[Dict[str, Any]]:
    """Der rohe, geprüfte Vertrag im Schnappschuss, oder ``None``."""
    try:
        daten, _gruende = space_form.vertrag_lesen(stand)
        if daten is not None and not space_form.vertrag_pruefen(daten, kennung):
            return daten
    except Exception:  # noqa: BLE001
        pass
    return None


def _agent_fuer_gehirn(stand: Path, kennung: str, vertrag_roh: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Der geprüfte Agent-Teil aus ``space.agent.json`` im Schnappschuss (ohne ``agent_name``, ``agent_id`` und
    ``voller_name``, die erst nach dem Anbinden feststehen), oder ``None``, wenn die Datei oder der Vertrag fehlt
    oder nicht gilt (dann ohne Agent; die Befoerderung laeuft trotzdem)."""
    try:
        if vertrag_roh is None:
            raise ValueError("kein gültiger Vertrag")
        daten, gruende = space_form.agent_lesen(stand)
        if daten is not None:
            gruende = space_form.agent_pruefen(daten, vertrag_roh)
        if not gruende and daten is not None:
            return {
                "name": daten["name"], "auftrag": daten["auftrag"],
                "werkzeuge": [{"name": w["name"], "schreibt": w["schreibt"], "beschreibung": w["beschreibung"],
                               "parameter": w["parameter"]} for w in space_form.werkzeuge(vertrag_roh)],
                "beispielsaetze": {k: list(v) for k, v in daten["beispielsaetze"].items()},
                "gegenbeispiele": list(daten["gegenbeispiele"]),
                "prueffaelle": [{"satz": f["satz"], "werkzeug": f["werkzeug"]} for f in daten["prueffaelle"]]}
    except Exception as fehler:  # noqa: BLE001 - die Beförderung darf daran nicht scheitern
        gruende = [type(fehler).__name__]
    _log.warning("Die Agenten-Datei von %s gilt nicht (%d Gruende, erster: %s)", kennung, len(gruende),
                 str(gruende[0])[:200] if gruende else "?")
    return None


OPENFANG_HAELT = ("angebunden", "abbinden_offen")   # ``anbindung.openfang``: OpenFang kann noch etwas haben


def _haelt_openfang(eintrag: Optional[Dict[str, Any]]) -> bool:
    """Kann OpenFang (oder das Gehirn) zu diesem Eintrag noch etwas haben? Ja bei ``angebunden`` oder
    ``abbinden_offen`` und bei einem Eintrag mit ``agent``; ohne ``anbindung`` oder mit ``nicht_angebunden``
    (und ohne ``agent``) nie."""
    if not isinstance(eintrag, dict):
        return False
    anbindung = eintrag.get("anbindung")
    return "agent" in eintrag or (isinstance(anbindung, dict) and anbindung.get("openfang") in OPENFANG_HAELT)


def _war_angebunden(kennung: str) -> bool:
    try:
        anbindung = (custom_ablage.eintrag(kennung) or {}).get("anbindung")
        return isinstance(anbindung, dict) and anbindung.get("openfang") in OPENFANG_HAELT
    except Exception:  # noqa: BLE001
        return False


def _abbinden_im_fehlerfall(kennung: str, schritte: Schritte) -> Optional[str]:
    """Der Ablauf scheitert und gibt den Platz vielleicht frei: zeigt OpenFang noch auf ihn, wird zuerst
    abgebunden (Gehirn, dann Agent und Integration). ``None``, wenn nichts offen bleibt, sonst der Grund des
    gescheiterten Abbindens (dann bleibt ``abbinden_offen`` und der Platz belegt)."""
    if not _war_angebunden(kennung):
        return None
    try:
        grund = schritte.gehirn_entfernen(kennung)
        if grund:
            _log.warning("Gehirn-Entfernen von %s: %s", kennung, str(grund)[:200])
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Gehirn-Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
    try:
        schritte.abbinden(kennung)
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Abbinden von %s gescheitert: %s", kennung, type(fehler).__name__)
        return _grund(fehler, "Abbindung")
    _melden(kennung, agent=None, gehirn_stand=None, anbindung={"openfang": "nicht_angebunden", "satz": ""})
    return None


def _scheitern(kennung: str, schritte: Schritte, satz: str) -> None:
    """Endet als ``gescheitert``: erst abbinden (falls OpenFang noch auf den Platz zeigt), dann den Container
    entfernen. Der Platz bleibt belegt, solange der Container stehen kann oder das Abbinden offen ist."""
    offen = _abbinden_im_fehlerfall(kennung, schritte)
    weg = _aufraeumen(kennung, schritte)
    felder: Dict[str, Any] = dict(zustand="gescheitert", url="", neue_fassung=None,
                                  aufraeumen_offen=(not weg) or offen is not None, satz=satz)
    if offen is not None:
        felder["anbindung"] = {"openfang": "abbinden_offen", "satz": offen}
    _melden(kennung, **felder)


def _loesen(kennung: str, schritte: Schritte) -> None:
    """Es steht kein Agent mehr im Eintrag, OpenFang oder das Gehirn kennen ihn aber vielleicht noch: beides
    abraeumen (Fehler nur loggen) und den Stand des Gehirns vergessen."""
    try:
        grund = schritte.gehirn_entfernen(kennung)
        if grund:
            _log.warning("Gehirn-Entfernen von %s: %s", kennung, str(grund)[:200])
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Gehirn-Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
    try:
        schritte.abbinden(kennung)
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Abbinden von %s gescheitert: %s", kennung, type(fehler).__name__)
    _melden(kennung, gehirn_stand=None)


def _agent_passt(kennung: str, agent: Dict[str, Any]) -> bool:
    """Schaetzung vor dem Anbinden: passt der Agent (mit Namen, die erst OpenFang festlegt, in ueblicher Laenge)
    noch in die Liste? Bei Zweifel ja; nach dem Anbinden prueft ``setzen`` es ohnehin genau."""
    try:
        probe = dict(agent, agent_name=openfang_anbindung.agent_name(kennung), agent_id="0" * 36,
                     werkzeuge=[dict(w, voller_name=openfang_anbindung.voller_name(kennung, w["name"]))
                                for w in agent["werkzeuge"]])
        return custom_ablage.passt(kennung, agent=probe, anbindung={"openfang": "angebunden", "satz": ""})
    except Exception:  # noqa: BLE001 - die Schaetzung darf nichts verhindern
        return True


def _nachholen_feld(teil: str, marke: str, fingerabdruck: Optional[str], titel: str, versuche: int, grund: str,
                    agent: Optional[Dict[str, Any]] = None, jetzt: Optional[float] = None) -> Dict[str, Any]:
    """Das Feld ``nachholen`` nach ``versuche`` gescheiterten Versuchen (mit dem ersten beim Befoerdern)."""
    jetzt = time.time() if jetzt is None else jetzt
    was = "Die Anbindung an OpenFang" if teil == "openfang" else "Die Aufnahme ins Gehirn"
    feld: Dict[str, Any] = {"teil": teil, "marke": marke, "fingerabdruck": fingerabdruck, "titel": titel,
                            "versuche": versuche, "grund": str(grund)[:custom_ablage.SATZ_MAX]}
    if versuche >= NACHHOLEN_MAX:
        feld.update(aufgegeben=True, naechster=None,
                    satz=f"{was} ist nach {versuche} Versuchen aufgegeben. "
                         "„Neue Fassung übernehmen“ versucht es noch einmal.")
    else:
        naechster = jetzt + NACHHOLEN_ABSTAENDE_S[min(versuche, len(NACHHOLEN_ABSTAENDE_S)) - 1]
        feld.update(aufgegeben=False, naechster=naechster,
                    satz=f"{was} wird nachgeholt: Versuch {versuche + 1} von {NACHHOLEN_MAX} "
                         f"um {time.strftime('%H:%M', time.localtime(naechster))}.")
    if agent is not None:
        feld["agent"] = agent
    return feld


def _melden_mit_nachholen(kennung: str, nachholen: Optional[Dict[str, Any]], **felder: Any) -> None:
    """Wie ``_melden`` mit dem Feld ``nachholen``; passt es nicht mehr in die Liste, gilt der Rest trotzdem
    (dann ohne Nachholen, im Log steht es)."""
    try:
        custom_ablage.setzen(kennung, nachholen=nachholen, **felder)
        return
    except (OSError, ValueError) as fehler:
        if nachholen is None:
            _log.warning("Eintrag %s ließ sich nicht schreiben: %s", kennung, type(fehler).__name__)
            return
        _log.warning("Nachholen für %s ließ sich nicht eintragen: %s", kennung, type(fehler).__name__)
    _melden(kennung, nachholen=None, **felder)


def _gehirn_gescheitert(stand: Any) -> bool:
    """Kam die Aufnahme gar nicht durch (``gehirn_anbindung.aufnehmen`` liefert dann nur ``frei`` und ``satz``)?
    Ein Ergebnis mit Zahlen ist eine Auswertung, auch wenn sie ``frei: False`` sagt; das wird nicht nachgeholt."""
    return not (isinstance(stand, dict) and isinstance(stand.get("treffer"), int))


def _aufnehmen(kennung: str, titel: str, schritte: Schritte, marke: Optional[str], fingerabdruck: Optional[str],
               versuche: int) -> None:
    """Das Gehirn nimmt den (schon eingetragenen) Agenten auf; kommt die Aufnahme nicht durch, wird sie mit
    ``marke`` nachgeholt. ``versuche``: so viele Versuche gab es vorher schon."""
    try:
        stand = schritte.gehirn_aufnehmen(kennung)
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Die Aufnahme von %s ins Gehirn ist gescheitert: %s", kennung, type(fehler).__name__)
        stand = {"frei": False, "satz": "Gehirn nicht erreicht: unerwarteter Fehler."}
    nachholen = None
    if _gehirn_gescheitert(stand) and marke:
        grund = stand.get("satz") if isinstance(stand, dict) and isinstance(stand.get("satz"), str) else "?"
        nachholen = _nachholen_feld("gehirn", marke, fingerabdruck, titel, versuche + 1, grund)
    _melden_mit_nachholen(kennung, nachholen, gehirn_stand=stand)


def _anbinden_und_aufnehmen(kennung: str, titel: str, adresse: str, port: int, agent: Optional[Dict[str, Any]],
                            schritte: Schritte, war_angebunden: bool = False,
                            ohne_satz: str = SATZ_KEIN_AGENT, marke: Optional[str] = None,
                            fingerabdruck: Optional[str] = None, versuche: int = 0) -> None:
    """Nach ``laeuft``: den Space an OpenFang binden und dem Gehirn melden. Nichts davon darf den laufenden Space
    scheitern lassen; jedes Ergebnis steht nur in ``anbindung`` (und ``gehirn_stand``). Steht am Ende kein Agent
    im Eintrag, obwohl es einen alten gab oder OpenFang einen halten kann, wird abgeraeumt.

    Mit ``marke`` (der laufenden Fassung) wird ein voruebergehender Fehler beim Anbinden oder Aufnehmen im Feld
    ``nachholen`` vermerkt; ``versuche`` zaehlt die Versuche davor (0 beim Befoerdern)."""
    if agent is not None and not _agent_passt(kennung, agent):
        _log.warning("Die Liste wäre mit dem Agenten von %s zu groß: ohne Anbindung", kennung)
        agent, ohne_satz = None, SATZ_AGENT_ZU_GROSS
    if agent is None:
        _melden(kennung, agent=None, nachholen=None, anbindung={"openfang": "nicht_angebunden", "satz": ohne_satz})
        if war_angebunden:
            _loesen(kennung, schritte)
        return
    try:
        vorschau = {"name": agent["name"], "auftrag": agent["auftrag"],
                    "werkzeuge": [{"name": w["name"], "schreibt": w["schreibt"]} for w in agent["werkzeuge"]]}
        ergebnis = schritte.anbinden(kennung, titel, f"http://{adresse}:{port}/mcp", vorschau)
        voll = dict(agent)
        voll["agent_name"] = str(ergebnis["agent"])
        voll["agent_id"] = str(ergebnis["agent_id"])
        voll["werkzeuge"] = [dict(w, voller_name=openfang_anbindung.voller_name(kennung, w["name"]))
                             for w in agent["werkzeuge"]]
    except Exception as fehler:  # noqa: BLE001 - der Space laeuft weiter
        _log.warning("Anbinden von %s an OpenFang gescheitert: %s", kennung, type(fehler).__name__)
        grund = _grund(fehler, "Anbindung")
        nachholen = (_nachholen_feld("openfang", marke, fingerabdruck, titel, versuche + 1, grund, agent=agent)
                     if marke else None)
        _melden_mit_nachholen(kennung, nachholen, agent=None,
                              anbindung={"openfang": "nicht_angebunden", "satz": grund})
        if war_angebunden:   # der alte Agent und die Aufnahme ins Gehirn gelten nicht mehr
            _loesen(kennung, schritte)
        return
    try:
        custom_ablage.setzen(kennung, agent=voll, nachholen=None, anbindung={"openfang": "angebunden", "satz": ""})
    except (OSError, ValueError) as fehler:
        if isinstance(fehler, ValueError) and "zu groß" in str(fehler):
            _log.warning("Die Liste ist mit dem Agenten von %s zu groß: ohne Agent und ohne Gehirn", kennung)
            satz = SATZ_AGENT_ZU_GROSS
        else:
            _log.warning("Der Agent von %s ließ sich nicht eintragen: %s", kennung, type(fehler).__name__)
            satz = "Der Agent ließ sich nicht eintragen."
        _melden(kennung, agent=None, nachholen=None, anbindung={"openfang": "nicht_angebunden", "satz": satz})
        _loesen(kennung, schritte)   # OpenFang hat den Agenten, der Eintrag nicht: wieder abbinden
        return
    # das Gehirn liest die Zusatzdatei: der Agent steht deshalb schon drin
    _aufnehmen(kennung, titel, schritte, marke, fingerabdruck, 0)


def _ablauf(kennung: str, titel: str, auftrag_id: str, ziel: Path, adresse: str, port: int, schritte: Schritte,
            alte_marke: Optional[str] = None, neue_fassung: bool = False,
            agent_fingerabdruck: Optional[str] = None, org: str = custom_ablage.ORG_VORGABE) -> None:
    """Die Schritte nach den Pruefungen; endet mit ``laeuft`` oder ``gescheitert``. Eine neue Fassung eines
    laufenden Space laesst die bisherige stehen, solange deren Container noch nicht angefasst ist. Sobald der Space
    laeuft, kommt er in die Bereiche der Marke ``org`` (vor OpenFang und Gehirn)."""
    angefasst = False   # ab ``starten`` ist der alte Container weg
    stand: Optional[Path] = None
    try:
        stand = _schnappschuss(ziel)
        if space_form.agent_fingerabdruck(stand) != agent_fingerabdruck:   # die Datei hat sich seit der Bestaetigung geaendert
            raise CustomFehler(GRUND_AGENT_GEAENDERT)
        vertrag = _vertrag_fuer_gehirn(stand, kennung)
        agent = _agent_fuer_gehirn(stand, kennung, _vertrag_roh(stand, kennung))   # aus dem Schnappschuss
        _noch_befoerderbar(auftrag_id, org)
        custom_ablage.setzen(kennung, satz=SATZ_GITEA)
        schritte.repo_sichern(kennung, titel)
        marke = schritte.naechste_marke(kennung)
        schritte.hochladen(stand, kennung, marke, auftrag_id)
        custom_ablage.setzen(kennung, satz=SATZ_BAUEN)
        schritte.bauen(stand, kennung, marke)
        if neue_fassung:   # ab hier ist der alte Container nicht mehr sicher unberuehrt
            custom_ablage.setzen(kennung, satz=SATZ_STARTEN, neue_fassung="wird_gestartet")
        else:
            custom_ablage.setzen(kennung, satz=SATZ_STARTEN)
        angefasst = True
        schritte.starten(kennung, marke, adresse, port)
        custom_ablage.setzen(kennung, satz=SATZ_ANTWORT)
        problem = schritte.antwortet(adresse, port)
        if problem:
            raise custom_laufzeit.LaufzeitFehler(problem)
        war_angebunden = _war_angebunden(kennung)   # vor dem Ueberschreiben des Eintrags
        felder = dict(zustand="laeuft", url=f"http://{adresse}:{port}/", marke=marke, zeit=time.time(),
                      auftrag=auftrag_id, titel=titel, neue_fassung=None, aufraeumen_offen=False, satz="",
                      nachholen=None, org=org, bereich_offen=True)   # offen, bis der Zugangsdienst ihn hat
        try:
            custom_ablage.setzen(kennung, vertrag=vertrag, **felder)
        except ValueError as zu_gross:
            if vertrag is None or "zu groß" not in str(zu_gross):
                raise
            # Der Space laeuft; nur seine Liste fuers Gehirn ist zu gross. Ohne Vertrag melden, nicht scheitern.
            _log.warning("Die Liste ist mit dem Vertrag von %s zu groß: der Space läuft ohne Eintrag für das Gehirn",
                         kennung)
            vertrag = None
            custom_ablage.setzen(kennung, vertrag=None, **felder)
        _bereich_eintragen(kennung, org, schritte)
        if agent is not None and vertrag is None:   # die Liste war mit dem Vertrag zu gross: kein Agent
            _anbinden_und_aufnehmen(kennung, titel, adresse, port, None, schritte, war_angebunden,
                                    SATZ_VERTRAG_ZU_GROSS)
        else:
            _anbinden_und_aufnehmen(kennung, titel, adresse, port, agent, schritte, war_angebunden,
                                    marke=marke, fingerabdruck=agent_fingerabdruck)
    except Exception as fehler:  # noqa: BLE001 - jede Ausnahme beendet den Ablauf
        grund = _grund(fehler, "Beförderung")
        _log.warning("Beförderung von %s gescheitert: %s", kennung, type(fehler).__name__)
        if neue_fassung:   # vor ``starten`` laeuft die bisherige Fassung unberuehrt weiter, mit oder ohne Marke
            weiter = f"Die neue Fassung ließ sich nicht befördern: {grund} Die bisherige Fassung läuft weiter."
            if angefasst:
                try:
                    if not alte_marke:   # ohne Marke gibt es kein Abbild, das sich wieder starten liesse
                        raise custom_laufzeit.LaufzeitFehler("Die bisherige Fassung hat keine Marke.")
                    schritte.starten(kennung, alte_marke, adresse, port)
                    problem = schritte.antwortet(adresse, port)
                    if problem:
                        raise custom_laufzeit.LaufzeitFehler(problem)
                except Exception as zurueck:  # noqa: BLE001
                    _log.warning("Die bisherige Fassung von %s ließ sich nicht wieder starten: %s", kennung,
                                 type(zurueck).__name__)
                    _scheitern(kennung, schritte, f"{grund} Die bisherige Fassung ließ sich nicht wieder starten.")
                    return
            _melden(kennung, neue_fassung=None, satz=weiter)
            return
        _scheitern(kennung, schritte, grund)
    finally:
        if stand is not None:
            shutil.rmtree(stand, ignore_errors=True)


def _lauf(kennung: str, marke: object, arbeit: Callable[[], None]) -> None:
    """Fuehrt den Ablauf aus und nimmt danach seine Marke ``_aktiv`` weg (unter der Sperre gesetzt), aber nur,
    wenn sie noch seine eigene ist."""
    try:
        arbeit()
    finally:
        _freigeben(kennung, marke)


def _faden_starten(kennung: str, marke: object, ziel: Callable[[], None], schliessen: Callable[[], None]) -> None:
    """Startet den Ablauf im Hintergrund. Laesst sich der Faden nicht starten, verschwindet die Marke, der
    Eintrag wird mit ``schliessen`` als gescheitert geschlossen und der Aufrufer bekommt einen Satz."""
    faden_ = threading.Thread(target=_lauf, args=(kennung, marke, ziel), name=f"custom-{kennung}", daemon=True)
    try:
        faden_.start()
    except Exception as fehler:  # noqa: BLE001 - z. B. RuntimeError: kein Faden mehr frei
        _log.warning("Ablauf für %s ließ sich nicht starten: %s", kennung, type(fehler).__name__)
        _freigeben(kennung, marke)
        schliessen()
        raise CustomFehler(GRUND_FADEN) from None
    _faeden[kennung] = faden_


def befoerdern(auftrag_id: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None,
               agent_fingerabdruck: Optional[str] = None, org: str = custom_ablage.ORG_VORGABE) -> Dict[str, Any]:
    """Prueft alles, belegt den Platz (``wird_befoerdert``), startet den Ablauf und liefert den Eintrag.

    Laeuft die Kennung schon, ist es eine neue Fassung: der Eintrag bleibt ``laeuft`` (mit der alten Marke und
    Adresse), nur das Feld ``neue_fassung`` zeigt die Arbeit.

    ``org`` ist die Marke der Anfrage; ihr gehoert ein neuer Space. Einen Auftrag einer anderen Marke gibt es fuer
    sie nicht (``CustomUnbekannt``, derselbe Satz wie fuer einen fehlenden Auftrag). Gehoert die Kennung einer anderen
    Marke (ein vorhandener Eintrag oder ``custom_ablage.vergeben``: die erste Marke behaelt sie fuer immer), gibt es
    ``CustomFehler`` mit ``GRUND_ANDERE_MARKE`` und nichts aendert sich.

    Gibt es eine Agenten-Datei, gilt nur die Fassung, die der Mensch gesehen hat: ``agent_fingerabdruck`` muss
    zu ihr passen (sonst ``CustomFehler``, bevor etwas beginnt)."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    if not isinstance(org, str) or not custom_ablage.ORG.fullmatch(org):
        raise CustomFehler(GRUND_ORG)
    try:
        pfad = pipeline._pfad(auftrag_id)
        with pipeline._SPERRE:   # wie ``_laden``, aber roh: ohne Zielordner liesse sich der Auftrag nicht auffrischen
            roh = json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None
    except (pipeline.PipelineFehler, OSError, ValueError) as fehler:
        raise CustomFehler(str(fehler) if isinstance(fehler, pipeline.PipelineFehler)
                           else f"Auftrag {auftrag_id} ist nicht lesbar") from None
    if not isinstance(roh, dict) or pipeline.org_von(roh) != org:
        # Ein Auftrag einer anderen Marke ist fuer diese Anfrage nicht da: derselbe Satz wie fuer einen fehlenden.
        raise CustomUnbekannt(str(pipeline._fehlt(auftrag_id)))
    if roh.get("form") == space_form.FORM:
        ziel_roh = roh.get("zielordner")
        if not isinstance(ziel_roh, str) or not ziel_roh.strip():
            raise CustomFehler(GRUND_ZIEL)   # vor ``stand``: ohne Zielordner liesse sich der Auftrag nicht auswerten
    try:
        sicht = pipeline.stand(auftrag_id, org)
        grund = befoerderbar(sicht)
        if grund:
            raise CustomFehler(grund)
    except pipeline.PipelineFehler as fehler:
        raise CustomFehler(str(fehler)) from None
    from spaces.coding import vibe   # erst hier: vibe zieht Sandbox und Vorschau nach
    if vibe._sperre.locked():
        raise CustomFehler(GRUND_VIBE)
    ziel_roh = roh["zielordner"]
    ziel = Path(ziel_roh)
    adresse = _adresse()
    if adresse is None:
        raise CustomFehler(GRUND_ADRESSE)
    aktuell = space_form.agent_fingerabdruck(ziel)
    if aktuell is not None and agent_fingerabdruck != aktuell:
        raise CustomFehler(GRUND_AGENT_GEAENDERT)
    kennung = str(sicht["space_kennung"])
    titel = str(sicht.get("titel") or kennung)
    with _sperre:
        if kennung in _nachholt:
            raise CustomFehler(GRUND_NACHHOLEN)
        eintraege = _lesen_geschlossen(kennung)
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
        if vorhanden is not None and custom_ablage.org_von(vorhanden) != org:
            raise CustomFehler(GRUND_ANDERE_MARKE)   # nie den Eintrag einer anderen Marke uebernehmen
        try:
            besitzer = custom_ablage.vergeben().get(kennung)
        except (OSError, ValueError):
            raise CustomFehler(GRUND_LESEN) from None
        if besitzer is not None and besitzer != org:
            raise CustomFehler(GRUND_ANDERE_MARKE)   # die Kennung gehoert fuer immer ihrer ersten Marke
        if vorhanden is not None and (vorhanden.get("zustand") in IN_ARBEIT
                                      or vorhanden.get("neue_fassung") in NEUE_FASSUNG_IN_ARBEIT):
            return dict(vorhanden)
        alte_marke: Optional[str] = None
        neue_fassung = False
        try:
            if (vorhanden is not None and vorhanden.get("zustand") == "laeuft"
                    and vorhanden.get("port") in custom_ablage.PORTS):
                port = int(vorhanden["port"])   # neue Fassung: gleicher Platz, die laufende bleibt stehen
                neue_fassung = True
                alte_marke = str(vorhanden["marke"]) if vorhanden.get("marke") else None
                eintrag = custom_ablage.setzen(kennung, neue_fassung="wird_befoerdert", org=org,
                                               satz="Die Beförderung beginnt.")
            else:
                if (vorhanden is not None and vorhanden.get("aufraeumen_offen")
                        and vorhanden.get("port") in custom_ablage.PORTS):
                    # Der alte Container dieser Kennung haelt den Platz noch; ``starten`` ersetzt ihn (gleicher Name).
                    frei: Optional[int] = int(vorhanden["port"])
                else:
                    frei = custom_ablage.freier_port(eintraege)
                if frei is None:
                    raise CustomFehler(GRUND_VOLL)
                port = frei
                eintrag = custom_ablage.setzen(kennung, titel=titel, port=port, zustand="wird_befoerdert",
                                               auftrag=auftrag_id, url="", neue_fassung=None, org=org,
                                               satz="Die Beförderung beginnt.")
        except OSError:
            raise CustomFehler("Die Zusatzdatei der eigenen Spaces ließ sich nicht schreiben.") from None
        except ValueError as fehler:   # z. B. die Liste waere zu gross
            raise CustomFehler(str(fehler)) from None
        marke = object()
        _aktiv[kennung] = marke

    def ablauf() -> None:
        _ablauf(kennung, titel, auftrag_id, ziel, adresse, port, schritte, alte_marke, neue_fassung, aktuell, org)

    def schliessen() -> None:   # nichts ist angefasst: die bisherige Fassung laeuft, sonst ist nichts entstanden
        if neue_fassung:
            _melden(kennung, neue_fassung=None,
                    satz=f"Die neue Fassung ließ sich nicht befördern: {GRUND_FADEN} Die bisherige Fassung läuft weiter.")
        else:
            _melden(kennung, zustand="gescheitert", url="", neue_fassung=None, satz=GRUND_FADEN)

    if im_hintergrund:
        _faden_starten(kennung, marke, ablauf, schliessen)
        return eintrag
    _lauf(kennung, marke, ablauf)
    return custom_ablage.eintrag(kennung) or eintrag


# --- Nachholen -------------------------------------------------------------------------------

def _agent_gueltig(agent: Any) -> bool:
    """Reicht die gespeicherte Beschreibung fuer ``anbinden``? (dieselben Felder wie beim Befoerdern)"""
    if not isinstance(agent, dict) or not all(isinstance(agent.get(k), str) for k in ("name", "auftrag")):
        return False
    werkzeuge = agent.get("werkzeuge")
    return (isinstance(werkzeuge, list) and bool(werkzeuge)
            and all(isinstance(w, dict) and isinstance(w.get("name"), str) and isinstance(w.get("schreibt"), bool)
                    for w in werkzeuge))


def _nachholbar(e: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Das Feld ``nachholen``, wenn es fuer genau die laufende Fassung gilt und noch offen ist, sonst ``None``."""
    if not isinstance(e, dict) or e.get("zustand") != "laeuft" or e.get("neue_fassung") in NEUE_FASSUNG_IN_ARBEIT:
        return None
    feld = e.get("nachholen")
    if (not isinstance(feld, dict) or feld.get("aufgegeben") is not False or feld.get("teil") not in NACHHOLEN_TEILE
            or not isinstance(feld.get("versuche"), int) or isinstance(feld.get("versuche"), bool)
            or not isinstance(e.get("marke"), str) or feld.get("marke") != e.get("marke")
            or e.get("port") not in custom_ablage.PORTS):
        return None
    return feld


def _nachholen_einer(kennung: str, schritte: Schritte) -> bool:
    """Ein Versuch fuer diese Kennung; ``True``, wenn er lief. Ein Feld, das nicht (mehr) zur laufenden Fassung
    passt, wird verworfen; waehrend eines Befoerderns oder Entfernens geschieht nichts."""
    with _sperre:
        if kennung in _aktiv or kennung in _nachholt:
            return False
        try:
            e = custom_ablage.eintrag(kennung)
        except (OSError, ValueError):
            return False
        feld = _nachholbar(e)
        if feld is None:
            if isinstance(e, dict) and e.get("zustand") == "laeuft" and isinstance(e.get("nachholen"), dict) \
                    and e.get("neue_fassung") not in NEUE_FASSUNG_IN_ARBEIT and not e["nachholen"].get("aufgegeben"):
                _melden(kennung, nachholen=None)   # gehoert zu einer anderen Fassung oder ist kaputt
            return False
        adresse = _adresse()
        if adresse is None:
            return False
        _nachholt.add(kennung)
    try:
        titel = str(feld.get("titel") or e.get("titel") or kennung)
        fingerabdruck = feld.get("fingerabdruck") if isinstance(feld.get("fingerabdruck"), str) else None
        if feld["teil"] == "openfang":
            agent = feld.get("agent")
            if not _agent_gueltig(agent):
                _melden(kennung, nachholen=None, anbindung={"openfang": "nicht_angebunden",
                                                            "satz": "Die gespeicherte Agenten-Beschreibung gilt nicht."})
                return True
            _log.info("Anbindung von %s an OpenFang wird nachgeholt (Versuch %d)", kennung, feld["versuche"] + 1)
            _anbinden_und_aufnehmen(kennung, titel, adresse, int(e["port"]), dict(agent), schritte,
                                    _war_angebunden(kennung), marke=feld["marke"], fingerabdruck=fingerabdruck,
                                    versuche=feld["versuche"])
        else:
            anbindung = e.get("anbindung")
            if "agent" not in e or not isinstance(anbindung, dict) or anbindung.get("openfang") != "angebunden":
                _melden(kennung, nachholen=None)   # ohne angebundenen Agenten gibt es nichts aufzunehmen
                return True
            _log.info("Aufnahme von %s ins Gehirn wird nachgeholt (Versuch %d)", kennung, feld["versuche"] + 1)
            _aufnehmen(kennung, titel, schritte, feld["marke"], fingerabdruck, feld["versuche"])
        return True
    finally:
        with _sperre:
            _nachholt.discard(kennung)


def nachholen_faellige(*, schritte: Optional[Schritte] = None, jetzt: Optional[float] = None,
                       sofort: bool = False) -> List[str]:
    """Ein Durchgang: jeder offene Eintrag, dessen Zeit gekommen ist (mit ``sofort`` jeder offene), bekommt
    einen Versuch. Gibt die Kennungen zurueck, fuer die einer lief."""
    if not custom_ablage.an():
        return []
    schritte = schritte or Schritte()
    jetzt = time.time() if jetzt is None else jetzt
    try:
        eintraege = custom_ablage.lesen_streng()
    except (OSError, ValueError) as fehler:
        _log.warning("Die Liste der eigenen Spaces ist nicht lesbar: %s", type(fehler).__name__)
        return []
    gelaufen: List[str] = []
    for e in eintraege:
        kennung, feld = e.get("kennung"), e.get("nachholen")
        if not isinstance(kennung, str) or not isinstance(feld, dict) or feld.get("aufgegeben") is not False:
            continue
        naechster = feld.get("naechster")
        if not sofort and isinstance(naechster, (int, float)) and naechster > jetzt:
            continue
        try:
            if _nachholen_einer(kennung, schritte):
                gelaufen.append(kennung)
        except Exception as fehler:  # noqa: BLE001 - ein Eintrag darf die anderen nicht aufhalten
            _log.warning("Nachholen für %s brach ab: %s", kennung, type(fehler).__name__)
    return gelaufen


def _bereich_nachholen_einer(kennung: str, schritte: Schritte, alle: bool = False) -> bool:
    """Ein Versuch, den laufenden Space ``kennung`` mit ``bereich_offen`` (mit ``alle`` jeden laufenden) einzutragen;
    ``True`` bei Erfolg. Waehrend eines Ablaufs dieser Kennung geschieht nichts; solange der Versuch laeuft, warten
    Befoerdern und Entfernen."""
    with _sperre:
        if kennung in _aktiv or kennung in _nachholt:
            return False
        e = custom_ablage.eintrag(kennung)
        org = custom_ablage.org_von(e) if isinstance(e, dict) else None
        if (org is None or e.get("zustand") != "laeuft" or (e.get("bereich_offen") is not True and not alle)
                or e.get("neue_fassung") in NEUE_FASSUNG_IN_ARBEIT):
            return False
        _nachholt.add(kennung)
    try:
        return _bereich_eintragen(kennung, org, schritte)
    finally:
        with _sperre:
            _nachholt.discard(kennung)


def _austragen_nachholen_einer(org: str, kennung: str, schritte: Schritte) -> bool:
    """Ein Versuch fuer eine offene Austragung; ``True`` bei Erfolg. Laeuft unter dieser Kennung inzwischen wieder
    ein Space derselben Marke, wird nicht ausgetragen, nur die offene Austragung verworfen (er steht zu Recht in den
    Bereichen). Jeder andere Eintrag dieser Marke (gescheitert, in Arbeit) laesst die Austragung stehen."""
    with _sperre:
        if kennung in _aktiv or kennung in _nachholt:
            return False
        e = custom_ablage.eintrag(kennung)
        if isinstance(e, dict) and custom_ablage.org_von(e) == org and e.get("zustand") == "laeuft":
            custom_ablage.austragen_erledigt(org, kennung)
            return False
        _nachholt.add(kennung)
    try:
        try:
            erfolg = bool(schritte.bereich_entfernen(org, custom_ablage.app_id(kennung)))
        except Exception as fehler:  # noqa: BLE001
            _log.warning("Bereich für %s ließ sich nicht austragen: %s", kennung, type(fehler).__name__)
            erfolg = False
        if erfolg:
            custom_ablage.austragen_erledigt(org, kennung)
        return erfolg
    finally:
        with _sperre:
            _nachholt.discard(kennung)


def bereiche_nachholen(*, schritte: Optional[Schritte] = None, alle: bool = False) -> List[str]:
    """Ein Durchgang beim Zugangsdienst: jeder laufende Eintrag mit ``bereich_offen`` (mit ``alle`` jeder laufende,
    auch Bestand von vor den Bereichen) wird eingetragen, jede offene Austragung ausgetragen. Das Eintragen ist
    wiederholbar: ein Space, den der Zugangsdienst schon hat, bleibt einmal drin. Gibt die Kennungen zurueck, fuer die
    es gelang."""
    return _bereiche_durchgang(schritte or Schritte(), alle) or []


def _bereiche_durchgang(schritte: Schritte, alle: bool) -> Optional[List[str]]:
    """Wie ``bereiche_nachholen``; ``None``, wenn die Liste nicht lesbar war (dann lief nichts)."""
    if not custom_ablage.an():
        return []
    try:
        eintraege = custom_ablage.lesen_streng()
        offen = custom_ablage.austragen_offen()
    except (OSError, ValueError) as fehler:
        _log.warning("Die Liste der eigenen Spaces ist nicht lesbar: %s", type(fehler).__name__)
        return None
    gelungen: List[str] = []
    for e in eintraege:
        kennung = e.get("kennung")
        if not isinstance(kennung, str) or (e.get("bereich_offen") is not True
                                            and not (alle and e.get("zustand") == "laeuft")):
            continue
        try:
            if _bereich_nachholen_einer(kennung, schritte, alle):
                gelungen.append(kennung)
        except Exception as fehler:  # noqa: BLE001 - ein Eintrag darf die anderen nicht aufhalten
            _log.warning("Bereich für %s: Nachholen brach ab: %s", kennung, type(fehler).__name__)
    for punkt in offen:
        try:
            if _austragen_nachholen_einer(punkt["org"], punkt["kennung"], schritte):
                gelungen.append(punkt["kennung"])
        except Exception as fehler:  # noqa: BLE001
            _log.warning("Austragen für %s: Nachholen brach ab: %s", punkt["kennung"], type(fehler).__name__)
    return gelungen


def nachholen_wache(halt: threading.Event, *, takt: float = NACHHOLEN_TAKT_S,
                    schritte: Optional[Schritte] = None, bereiche_takt: float = BEREICHE_TAKT_S) -> None:
    """Faden des Dienstes: beim Start sofort ein Durchgang fuer alles Offene, danach alle ``takt`` Sekunden die
    faelligen, bis ``halt`` gesetzt ist. Die Bereiche beim Zugangsdienst (``bereiche_nachholen``) beim Start fuer
    jeden laufenden Space (einmal: so kommt auch Bestand von vor den Bereichen hinein, sonst verschwaende er aus der
    App, sobald sie nach Bereichen filtert; war die Liste dabei nicht lesbar, beim naechsten Mal), danach alle
    ``bereiche_takt`` Sekunden die offenen."""
    sofort = True
    bestand = True   # der eine Durchgang fuer jeden laufenden Space steht noch aus
    bereiche_zuletzt = float("-inf")
    while True:
        try:
            nachholen_faellige(schritte=schritte, sofort=sofort)
        except Exception as fehler:  # noqa: BLE001 - die Wache laeuft weiter
            _log.warning("Nachholen brach ab: %s", type(fehler).__name__)
        if time.monotonic() - bereiche_zuletzt >= bereiche_takt:
            bereiche_zuletzt = time.monotonic()
            try:
                if _bereiche_durchgang(schritte or Schritte(), bestand) is not None:
                    bestand = False
            except Exception as fehler:  # noqa: BLE001
                _log.warning("Nachholen der Bereiche brach ab: %s", type(fehler).__name__)
        sofort = False
        if halt.wait(takt):
            return


# --- Entfernen -------------------------------------------------------------------------------

def _entfernen_ablauf(kennung: str, schritte: Schritte, fehler_ausgeben: bool, angebunden: bool = True,
                      org: str = custom_ablage.ORG_VORGABE) -> None:
    """Scheitert das Entfernen des Containers, bleibt ``aufraeumen_offen``; ist er sicher weg und nur der
    Eintrag nicht loeschbar, ist der Platz frei (``aufraeumen_offen`` False). Ohne ``angebunden`` (der Eintrag
    war nie an OpenFang gebunden) fragt das Entfernen weder Gehirn noch OpenFang. Vor dem Loeschen des Eintrags
    kommt die App-Kennung aus den Bereichen der Marke ``org`` (scheitert das, bleibt eine offene Austragung)."""
    container_weg = False
    notizen: List[str] = []   # Gehirn und OpenFang zuerst; ihre Fehler blockieren das Entfernen nicht
    abbinden_grund: Optional[str] = None
    if angebunden:
        try:
            grund = schritte.gehirn_entfernen(kennung)
            if grund:
                notizen.append(f"Das Gehirn: {grund}")
        except Exception as fehler:  # noqa: BLE001
            _log.warning("Gehirn-Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
            notizen.append("Das Gehirn ließ sich nicht erreichen.")
        try:
            schritte.abbinden(kennung)
        except Exception as fehler:  # noqa: BLE001
            _log.warning("Abbinden von %s gescheitert: %s", kennung, type(fehler).__name__)
            abbinden_grund = _grund(fehler, "Abbindung")
            notizen.append(abbinden_grund)
    if notizen:
        _log.warning("Entfernen von %s: %d Hinweis(e) zu Gehirn oder OpenFang", kennung, len(notizen))
    bereich_offen = False
    try:
        schritte.entfernen(kennung)
        container_weg = True
        if abbinden_grund is None:
            if _bereich_austragen(kennung, org, schritte):
                custom_ablage.loeschen(kennung)
            else:
                bereich_offen = True   # weder ausgetragen noch vorgemerkt: der Eintrag haelt die Austragung fest
    except Exception as fehler:  # noqa: BLE001
        satz = " ".join([_grund(fehler, "Entfernung")] + notizen)
        _log.warning("Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
        _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=not container_weg, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz) from None
        return
    if bereich_offen:
        satz = " ".join([SATZ_BEREICH_OFFEN] + notizen)
        _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=True, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz)
        return
    if abbinden_grund is not None:
        # Die Integration in OpenFang zeigt noch auf diese Adresse: der Platz bleibt belegt, bis ein neuer
        # Versuch (Space entfernen) das Abbinden schafft.
        satz = " ".join(["Der Space ist entfernt, aber die Anbindung an OpenFang ist noch offen."] + notizen)
        _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=True,
                anbindung={"openfang": "abbinden_offen", "satz": abbinden_grund}, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz)



def entfernen(kennung: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None,
              org: str = custom_ablage.ORG_VORGABE) -> Dict[str, Any]:
    """Container weg, Datenbank-Rolle gesperrt, Bereich ausgetragen, Eintrag geloescht; Volume und Abbild bleiben.

    Scheitert der Schritt, wird der Eintrag ``gescheitert`` mit ``aufraeumen_offen`` (nie wieder ``laeuft``
    mit toter Adresse); ein neuer Versuch auf diesem Eintrag loescht ihn nach einem weiteren Entfernen. Das
    ist auch der Weg, einen gescheiterten Eintrag mit ``aufraeumen_offen`` zu klaeren.

    ``org`` ist die Marke der Anfrage: einen Space einer anderen Marke gibt es fuer sie nicht (``CustomUnbekannt``,
    derselbe Satz wie fuer einen Space, den es gar nicht gibt)."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    with _sperre:
        if kennung in _nachholt:
            raise CustomFehler(GRUND_NACHHOLEN)
        eintraege = _lesen_geschlossen(kennung)
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
        if vorhanden is None or custom_ablage.org_von(vorhanden) != org:
            raise CustomUnbekannt(f"Den Space {kennung} gibt es nicht.")
        if vorhanden.get("zustand") == "wird_entfernt":
            return dict(vorhanden)
        if vorhanden.get("zustand") == "wird_befoerdert" or vorhanden.get("neue_fassung") in NEUE_FASSUNG_IN_ARBEIT:
            raise CustomFehler(f"Der Space {kennung} wird gerade befördert.")
        angebunden = _haelt_openfang(vorhanden)   # vorher: ``setzen`` nimmt einem nicht laufenden den ``agent``
        try:
            eintrag = custom_ablage.setzen(kennung, zustand="wird_entfernt", url="", satz="Der Space wird entfernt.")
        except OSError:
            raise CustomFehler("Die Zusatzdatei der eigenen Spaces ließ sich nicht schreiben.") from None
        except ValueError as fehler:
            raise CustomFehler(str(fehler)) from None
        marke = object()
        _aktiv[kennung] = marke
    if im_hintergrund:
        # Ohne Faden steht der Container noch: gescheitert mit offenem Aufraeumen, "Space entfernen" geht wieder.
        _faden_starten(kennung, marke, lambda: _entfernen_ablauf(kennung, schritte, False, angebunden, org),
                       lambda: _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=True, satz=GRUND_FADEN))
        return eintrag
    _lauf(kennung, marke, lambda: _entfernen_ablauf(kennung, schritte, True, angebunden, org))
    return eintrag

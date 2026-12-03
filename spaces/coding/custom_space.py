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
                           space_form)

_log = logging.getLogger(__name__)

GRUND_AUS = "Eigene Spaces sind noch nicht eingeschaltet."
GRUND_AGENT_GEAENDERT = ("Die Beschreibung des Agenten hat sich geändert. "
                         "Bitte die Seite neu laden und noch einmal bestätigen.")
GRUND_ADRESSE = "Die Adresse der VM für eigene Spaces ist nicht eingestellt."
GRUND_LESEN = "Die Liste der eigenen Spaces ist gerade nicht lesbar."
GRUND_ZIEL = "Der Auftrag hat keinen Zielordner."
GRUND_VOLL = "Es laufen schon 3 eigene Spaces. Entferne zuerst einen."
GRUND_VIBE = "Gerade bessert der Vibe-Coder nach. Bitte danach noch einmal versuchen."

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


class CustomFehler(Exception):
    """Ein Satz fuer den Menschen: warum der Space nicht befoerdert oder entfernt werden kann."""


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


def liste() -> List[Dict[str, Any]]:
    """Alle Eintraege der Zusatzdatei."""
    return custom_ablage.lesen()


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


def _noch_befoerderbar(auftrag_id: str) -> None:
    """Nach dem Schnappschuss: gilt der Auftrag noch als geprueft? Sonst ``CustomFehler`` mit dem Grund."""
    try:
        grund = befoerderbar(pipeline.stand(auftrag_id))
    except pipeline.PipelineFehler as fehler:
        grund = str(fehler)
    if grund:
        raise CustomFehler(grund)


def _melden(kennung: str, **felder: Any) -> None:
    try:
        custom_ablage.setzen(kennung, **felder)
    except (OSError, ValueError) as fehler:
        _log.warning("Eintrag %s ließ sich nicht schreiben: %s", kennung, type(fehler).__name__)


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


def _anbinden_und_aufnehmen(kennung: str, titel: str, adresse: str, port: int, agent: Optional[Dict[str, Any]],
                            schritte: Schritte, war_angebunden: bool = False,
                            ohne_satz: str = SATZ_KEIN_AGENT) -> None:
    """Nach ``laeuft``: den Space an OpenFang binden und dem Gehirn melden. Nichts davon darf den laufenden Space
    scheitern lassen; jedes Ergebnis steht nur in ``anbindung`` (und ``gehirn_stand``). Steht am Ende kein Agent
    im Eintrag, obwohl es einen alten gab oder OpenFang einen halten kann, wird abgeraeumt."""
    if agent is not None and not _agent_passt(kennung, agent):
        _log.warning("Die Liste wäre mit dem Agenten von %s zu groß: ohne Anbindung", kennung)
        agent, ohne_satz = None, SATZ_AGENT_ZU_GROSS
    if agent is None:
        _melden(kennung, agent=None, anbindung={"openfang": "nicht_angebunden", "satz": ohne_satz})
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
        _melden(kennung, agent=None,
                anbindung={"openfang": "nicht_angebunden", "satz": _grund(fehler, "Anbindung")})
        if war_angebunden:   # der alte Agent und die Aufnahme ins Gehirn gelten nicht mehr
            _loesen(kennung, schritte)
        return
    try:
        custom_ablage.setzen(kennung, agent=voll, anbindung={"openfang": "angebunden", "satz": ""})
    except (OSError, ValueError) as fehler:
        if isinstance(fehler, ValueError) and "zu groß" in str(fehler):
            _log.warning("Die Liste ist mit dem Agenten von %s zu groß: ohne Agent und ohne Gehirn", kennung)
            satz = SATZ_AGENT_ZU_GROSS
        else:
            _log.warning("Der Agent von %s ließ sich nicht eintragen: %s", kennung, type(fehler).__name__)
            satz = "Der Agent ließ sich nicht eintragen."
        _melden(kennung, agent=None, anbindung={"openfang": "nicht_angebunden", "satz": satz})
        _loesen(kennung, schritte)   # OpenFang hat den Agenten, der Eintrag nicht: wieder abbinden
        return
    try:   # das Gehirn liest die Zusatzdatei: der Agent steht deshalb schon drin
        _melden(kennung, gehirn_stand=schritte.gehirn_aufnehmen(kennung))
    except Exception as fehler:  # noqa: BLE001
        _log.warning("Die Aufnahme von %s ins Gehirn ist gescheitert: %s", kennung, type(fehler).__name__)


def _ablauf(kennung: str, titel: str, auftrag_id: str, ziel: Path, adresse: str, port: int, schritte: Schritte,
            alte_marke: Optional[str] = None, neue_fassung: bool = False,
            agent_fingerabdruck: Optional[str] = None) -> None:
    """Die Schritte nach den Pruefungen; endet mit ``laeuft`` oder ``gescheitert``. Eine neue Fassung eines
    laufenden Space laesst die bisherige stehen, solange deren Container noch nicht angefasst ist."""
    angefasst = False   # ab ``starten`` ist der alte Container weg
    stand: Optional[Path] = None
    try:
        stand = _schnappschuss(ziel)
        if space_form.agent_fingerabdruck(stand) != agent_fingerabdruck:   # die Datei hat sich seit der Bestaetigung geaendert
            raise CustomFehler(GRUND_AGENT_GEAENDERT)
        vertrag = _vertrag_fuer_gehirn(stand, kennung)
        agent = _agent_fuer_gehirn(stand, kennung, _vertrag_roh(stand, kennung))   # aus dem Schnappschuss
        _noch_befoerderbar(auftrag_id)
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
                      auftrag=auftrag_id, titel=titel, neue_fassung=None, aufraeumen_offen=False, satz="")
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
        if agent is not None and vertrag is None:   # die Liste war mit dem Vertrag zu gross: kein Agent
            _anbinden_und_aufnehmen(kennung, titel, adresse, port, None, schritte, war_angebunden,
                                    SATZ_VERTRAG_ZU_GROSS)
        else:
            _anbinden_und_aufnehmen(kennung, titel, adresse, port, agent, schritte, war_angebunden)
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
               agent_fingerabdruck: Optional[str] = None) -> Dict[str, Any]:
    """Prueft alles, belegt den Platz (``wird_befoerdert``), startet den Ablauf und liefert den Eintrag.

    Laeuft die Kennung schon, ist es eine neue Fassung: der Eintrag bleibt ``laeuft`` (mit der alten Marke und
    Adresse), nur das Feld ``neue_fassung`` zeigt die Arbeit.

    Gibt es eine Agenten-Datei, gilt nur die Fassung, die der Mensch gesehen hat: ``agent_fingerabdruck`` muss
    zu ihr passen (sonst ``CustomFehler``, bevor etwas beginnt)."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    try:
        pfad = pipeline._pfad(auftrag_id)
        with pipeline._SPERRE:   # wie ``_laden``, aber roh: ohne Zielordner liesse sich der Auftrag nicht auffrischen
            roh = json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None
    except (pipeline.PipelineFehler, OSError, ValueError) as fehler:
        raise CustomFehler(str(fehler) if isinstance(fehler, pipeline.PipelineFehler)
                           else f"Auftrag {auftrag_id} ist nicht lesbar") from None
    if isinstance(roh, dict) and roh.get("form") == space_form.FORM:
        ziel_roh = roh.get("zielordner")
        if not isinstance(ziel_roh, str) or not ziel_roh.strip():
            raise CustomFehler(GRUND_ZIEL)   # vor ``stand``: ohne Zielordner liesse sich der Auftrag nicht auswerten
    try:
        sicht = pipeline.stand(auftrag_id)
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
        eintraege = _lesen_geschlossen(kennung)
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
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
                eintrag = custom_ablage.setzen(kennung, neue_fassung="wird_befoerdert", satz="Die Beförderung beginnt.")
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
                                               auftrag=auftrag_id, url="", neue_fassung=None,
                                               satz="Die Beförderung beginnt.")
        except OSError:
            raise CustomFehler("Die Zusatzdatei der eigenen Spaces ließ sich nicht schreiben.") from None
        except ValueError as fehler:   # z. B. die Liste waere zu gross
            raise CustomFehler(str(fehler)) from None
        marke = object()
        _aktiv[kennung] = marke

    def ablauf() -> None:
        _ablauf(kennung, titel, auftrag_id, ziel, adresse, port, schritte, alte_marke, neue_fassung, aktuell)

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


# --- Entfernen -------------------------------------------------------------------------------

def _entfernen_ablauf(kennung: str, schritte: Schritte, fehler_ausgeben: bool, angebunden: bool = True) -> None:
    """Scheitert das Entfernen des Containers, bleibt ``aufraeumen_offen``; ist er sicher weg und nur der
    Eintrag nicht loeschbar, ist der Platz frei (``aufraeumen_offen`` False). Ohne ``angebunden`` (der Eintrag
    war nie an OpenFang gebunden) fragt das Entfernen weder Gehirn noch OpenFang."""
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
    try:
        schritte.entfernen(kennung)
        container_weg = True
        if abbinden_grund is None:
            custom_ablage.loeschen(kennung)
    except Exception as fehler:  # noqa: BLE001
        satz = " ".join([_grund(fehler, "Entfernung")] + notizen)
        _log.warning("Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
        _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=not container_weg, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz) from None
        return
    if abbinden_grund is not None:
        # Die Integration in OpenFang zeigt noch auf diese Adresse: der Platz bleibt belegt, bis ein neuer
        # Versuch (Space entfernen) das Abbinden schafft.
        satz = " ".join(["Der Space ist entfernt, aber die Anbindung an OpenFang ist noch offen."] + notizen)
        _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=True,
                anbindung={"openfang": "abbinden_offen", "satz": abbinden_grund}, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz)



def entfernen(kennung: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None) -> Dict[str, Any]:
    """Container weg, Datenbank-Rolle gesperrt, Eintrag geloescht; Volume und Abbild bleiben.

    Scheitert der Schritt, wird der Eintrag ``gescheitert`` mit ``aufraeumen_offen`` (nie wieder ``laeuft``
    mit toter Adresse); ein neuer Versuch auf diesem Eintrag loescht ihn nach einem weiteren Entfernen. Das
    ist auch der Weg, einen gescheiterten Eintrag mit ``aufraeumen_offen`` zu klaeren."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    with _sperre:
        eintraege = _lesen_geschlossen(kennung)
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
        if vorhanden is None:
            raise CustomFehler(f"Den Space {kennung} gibt es nicht.")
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
        _faden_starten(kennung, marke, lambda: _entfernen_ablauf(kennung, schritte, False, angebunden),
                       lambda: _melden(kennung, zustand="gescheitert", url="", aufraeumen_offen=True, satz=GRUND_FADEN))
        return eintrag
    _lauf(kennung, marke, lambda: _entfernen_ablauf(kennung, schritte, True, angebunden))
    return eintrag

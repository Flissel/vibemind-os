"""Ablauf eines Custom Space: einen geprueften Auftrag befoerdern und einen Space wieder entfernen.

Befoerdern heisst: Code nach Gitea legen, Abbild bauen, Container auf der VM starten, pruefen, ob er
antwortet, und den Eintrag in der Zusatzdatei auf ``laeuft`` setzen. Die einzelnen Schritte stehen in
``custom_gitea`` und ``custom_laufzeit``; dieses Modul ist nur die Reihenfolge, die Vorbedingungen, die
Fehlerbehandlung und der Zustand. Die Schritte sind ueber ``Schritte`` austauschbar (Tests).

Die Vorbedingungen werden geprueft, **bevor** Gitea oder die VM angefasst werden. Pruefen und Platz
belegen laufen unter einer Modul-Sperre, damit zwei gleichzeitige Aufrufe nicht denselben Platz nehmen.
Im Hintergrund laeuft der Ablauf in einem Daemon-Faden ``custom-<kennung>``.

Nur Standardbibliothek.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from spaces.coding import custom_ablage, custom_gitea, custom_laufzeit, pipeline, space_form

_log = logging.getLogger(__name__)

GRUND_AUS = "Eigene Spaces sind noch nicht eingeschaltet."
GRUND_ADRESSE = "Die Adresse der VM für eigene Spaces ist nicht eingestellt."
GRUND_VOLL = "Es laufen schon 3 eigene Spaces. Entferne zuerst einen."

SATZ_GITEA = "Code wird in Gitea abgelegt."
SATZ_BAUEN = "Das Abbild wird gebaut."
SATZ_STARTEN = "Der Space wird gestartet."
SATZ_ANTWORT = "Der Space antwortet."

_sperre = threading.Lock()
_faeden: Dict[str, threading.Thread] = {}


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


# --- Vorbedingungen --------------------------------------------------------------------------

def befoerderbar(sicht: Dict[str, Any]) -> Optional[str]:
    """None, wenn der Auftrag befoerdert werden darf, sonst der Grund als Satz."""
    if not isinstance(sicht, dict):
        return "Der Auftrag ist nicht lesbar."
    if sicht.get("form") != space_form.FORM:
        return "Nur ein Auftrag in der Space-Form lässt sich befördern."
    kennung = sicht.get("space_kennung")
    if not isinstance(kennung, str) or not custom_laufzeit.KENNUNG.fullmatch(kennung):
        return "Der Auftrag hat keine gültige Kennung für den Space."
    abnahme = sicht.get("abnahme")
    if not isinstance(abnahme, dict) or abnahme.get("zustand") != "fertig":
        return "Die Abnahme des Auftrags ist nicht bestanden."
    pruefung = sicht.get("pruefung")
    if pruefung is not None:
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


# --- Befoerdern ------------------------------------------------------------------------------

def _grund(fehler: BaseException, art: str) -> str:
    if isinstance(fehler, (custom_gitea.GiteaFehler, custom_laufzeit.LaufzeitFehler)):
        return str(fehler)
    return f"Die {art} brach ab ({type(fehler).__name__})."


def _melden(kennung: str, **felder: Any) -> None:
    try:
        custom_ablage.setzen(kennung, **felder)
    except (OSError, ValueError) as fehler:
        _log.warning("Eintrag %s ließ sich nicht schreiben: %s", kennung, type(fehler).__name__)


def _ablauf(kennung: str, titel: str, auftrag_id: str, ziel: Path, adresse: str, port: int, schritte: Schritte) -> None:
    """Die Schritte nach den Pruefungen; endet immer mit ``laeuft`` oder ``gescheitert``."""
    try:
        custom_ablage.setzen(kennung, satz=SATZ_GITEA)
        schritte.repo_sichern(kennung, titel)
        marke = schritte.naechste_marke(kennung)
        schritte.hochladen(ziel, kennung, marke, auftrag_id)
        custom_ablage.setzen(kennung, satz=SATZ_BAUEN)
        schritte.bauen(ziel, kennung, marke)
        custom_ablage.setzen(kennung, satz=SATZ_STARTEN)
        schritte.starten(kennung, marke, adresse, port)
        custom_ablage.setzen(kennung, satz=SATZ_ANTWORT)
        problem = schritte.antwortet(adresse, port)
        if problem:
            raise custom_laufzeit.LaufzeitFehler(problem)
        custom_ablage.setzen(kennung, zustand="laeuft", url=f"http://{adresse}:{port}/", marke=marke, zeit=time.time())
    except Exception as fehler:  # noqa: BLE001 - jede Ausnahme beendet den Ablauf als gescheitert
        satz = _grund(fehler, "Beförderung")
        _log.warning("Beförderung von %s gescheitert: %s", kennung, type(fehler).__name__)
        try:
            schritte.entfernen(kennung)
        except Exception as weg:  # noqa: BLE001 - Aufraeumen darf den Grund nicht verdecken
            _log.warning("Aufräumen von %s gescheitert: %s", kennung, type(weg).__name__)
        _melden(kennung, zustand="gescheitert", satz=satz)


def _faden_starten(kennung: str, ziel: Callable[[], None]) -> threading.Thread:
    faden_ = threading.Thread(target=ziel, name=f"custom-{kennung}", daemon=True)
    _faeden[kennung] = faden_
    faden_.start()
    return faden_


def befoerdern(auftrag_id: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None) -> Dict[str, Any]:
    """Prueft alles, belegt den Platz (``wird_befoerdert``), startet den Ablauf und liefert den Eintrag."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    try:
        sicht = pipeline.stand(auftrag_id)
        grund = befoerderbar(sicht)
        if grund:
            raise CustomFehler(grund)
        ziel = Path(str(pipeline._laden(auftrag_id)["zielordner"]))
    except pipeline.PipelineFehler as fehler:
        raise CustomFehler(str(fehler)) from None
    adresse = _adresse()
    if adresse is None:
        raise CustomFehler(GRUND_ADRESSE)
    kennung = str(sicht["space_kennung"])
    titel = str(sicht.get("titel") or kennung)
    with _sperre:
        try:
            eintraege = custom_ablage.lesen()
            vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
            if vorhanden is not None and vorhanden.get("zustand") in ("wird_befoerdert", "wird_entfernt"):
                return dict(vorhanden)
            if vorhanden is not None and vorhanden.get("zustand") != "gescheitert" and vorhanden.get("port") in custom_ablage.PORTS:
                port = int(vorhanden["port"])   # neue Fassung: gleicher Platz
            else:
                frei = custom_ablage.freier_port(eintraege)
                if frei is None:
                    raise CustomFehler(GRUND_VOLL)
                port = frei
            eintrag = custom_ablage.setzen(kennung, titel=titel, port=port, zustand="wird_befoerdert",
                                           auftrag=auftrag_id, satz="Die Beförderung beginnt.")
        except OSError:
            raise CustomFehler("Die Zusatzdatei der eigenen Spaces ließ sich nicht schreiben.") from None
    ablauf = lambda: _ablauf(kennung, titel, auftrag_id, ziel, adresse, port, schritte)  # noqa: E731
    if im_hintergrund:
        _faden_starten(kennung, ablauf)
        return eintrag
    ablauf()
    return custom_ablage.eintrag(kennung) or eintrag


# --- Entfernen -------------------------------------------------------------------------------

def _entfernen_ablauf(kennung: str, vorher: str, schritte: Schritte, fehler_ausgeben: bool) -> None:
    try:
        schritte.entfernen(kennung)
        custom_ablage.loeschen(kennung)
    except Exception as fehler:  # noqa: BLE001
        satz = _grund(fehler, "Entfernung")
        _log.warning("Entfernen von %s gescheitert: %s", kennung, type(fehler).__name__)
        _melden(kennung, zustand=vorher, satz=satz)
        if fehler_ausgeben:
            raise CustomFehler(satz) from None


def entfernen(kennung: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None) -> Dict[str, Any]:
    """Container weg, Datenbank-Rolle gesperrt, Eintrag geloescht; Volume und Abbild bleiben."""
    schritte = schritte or Schritte()
    if not custom_ablage.an():
        raise CustomFehler(GRUND_AUS)
    with _sperre:
        try:
            vorhanden = custom_ablage.eintrag(kennung)
            if vorhanden is None:
                raise CustomFehler(f"Den Space {kennung} gibt es nicht.")
            if vorhanden.get("zustand") == "wird_entfernt":
                return dict(vorhanden)
            if vorhanden.get("zustand") == "wird_befoerdert":
                raise CustomFehler(f"Der Space {kennung} wird gerade befördert.")
            vorher = str(vorhanden.get("zustand") or "gescheitert")
            eintrag = custom_ablage.setzen(kennung, zustand="wird_entfernt", satz="Der Space wird entfernt.")
        except OSError:
            raise CustomFehler("Die Zusatzdatei der eigenen Spaces ließ sich nicht schreiben.") from None
    if im_hintergrund:
        _faden_starten(kennung, lambda: _entfernen_ablauf(kennung, vorher, schritte, False))
        return eintrag
    _entfernen_ablauf(kennung, vorher, schritte, True)
    return eintrag

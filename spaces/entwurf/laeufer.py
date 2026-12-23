"""Laeufer: arbeitet die Auftraege nacheinander ab, immer nur einen Lauf zur Zeit.

Wer den Stand wechselt, entscheidet die Ablage. Der Laeufer rechnet deshalb jederzeit damit, dass ein
Abbruch schneller war. Gezaehlt wird erst unmittelbar vor dem Lauf: Ein Auftrag, der vorher endet, kostet
nichts vom Tag. Jede erlaubte Pruefung am Tageszaehler wird genau einmal gebucht; was offen blieb, holen
`beim_start` und `ein_schritt` nach.
"""
from __future__ import annotations

import logging
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from spaces.entwurf import auftragstext, zaehler
from spaces.entwurf.ablage import Ablage, Auftrag
from spaces.entwurf.einsammeln import Abgebrochen, KeineStartseite, einsammeln
from spaces.entwurf.werkzeug import Werkzeug, WerkzeugFehler

LOG = logging.getLogger(__name__)

_FASSUNG = 1

# Unter Windows haelt etwa ein Virenscanner neue Dateien kurz offen, dann scheitert das Umbenennen.
_UMBENENNEN_PAUSEN_S = (0.1, 0.2, 0.4, 0.6, 0.7)

_ANTWORTET_NICHT = "Das Entwurfswerkzeug antwortet nicht"
_ABGELEHNT = "Das Entwurfswerkzeug hat den Auftrag abgelehnt"
_ZU_LANGE = "Der Lauf hat zu lange gedauert"
_KEINE_STARTSEITE = "Es ist keine Startseite entstanden (index.html fehlt)"
_NEUSTART = "Der Entwurfsdienst wurde während des Laufs neu gestartet"
_UNERWARTET = "Unerwarteter Fehler im Entwurfsdienst"

# Endstand eines Laufs -> Fehlersatz, "" bei Erfolg
_ENDE = {
    "succeeded": "",
    "failed": "Das Entwurfswerkzeug konnte den Prototyp nicht bauen",
    "canceled": "Der Lauf wurde im Entwurfswerkzeug abgebrochen",
    "unbekannt": "Der Lauf wurde im Entwurfswerkzeug abgebrochen",  # es hat ihn vergessen, er endet also nicht mehr
}


class _Gescheitert(Exception):
    """Der Lauf ist gescheitert; der Text ist der Fehlersatz fuer den Auftrag."""


class Laeufer:
    def __init__(self, ablage: Ablage, werkzeug: Werkzeug, *, aussehen_holen: Callable[[str], dict[str, bytes]],
                 vorgabe_marke: str = "", pruefen: Callable[[], tuple[bool, str]] = zaehler.pruefen,
                 buchen: Callable[[str, float], None] = zaehler.buchen, pause_s: float = 3.0,
                 lauf_grenze_s: float = 1800.0, stumm_grenze_s: float = 60.0, auslauf_grenze_s: float = 1800.0,
                 uhr: Callable[[], float] = time.time, stopp: threading.Event | None = None) -> None:
        self._ablage = ablage
        self._werkzeug = werkzeug
        self._aussehen_holen = aussehen_holen
        self._vorgabe_marke = vorgabe_marke
        self._pruefen = pruefen
        self._buchen = buchen
        self._pause_s = pause_s
        self._lauf_grenze_s = lauf_grenze_s
        self._stumm_grenze_s = stumm_grenze_s
        self._auslauf_grenze_s = auslauf_grenze_s
        self._uhr = uhr
        self._stopp = threading.Event() if stopp is None else stopp
        self._neu_gestartet = False

    def beim_start(self) -> None:
        """Raeumt auf, was das letzte Ende des Dienstes liegen liess. Vor dem ersten `ein_schritt` rufen.

        Spricht nicht mit dem Entwurfswerkzeug: Haengt es, soll der Dienst trotzdem starten und enden koennen.
        """
        self._abschluesse_nachholen(_NEUSTART)
        self._neu_gestartet = True
        # Auch bei beendeten Auftraegen: Windows entfernt keinen Ordner, in dem noch eine Datei offen ist.
        for ordner in self._ablage.daten.glob("*/fassung-*"):
            if ordner.suffix == ".teil" or self._ohne_fassung(ordner.parent.name):
                _entfernen(ordner)

    def _ohne_fassung(self, kennung: str) -> bool:
        try:
            return self._ablage.hole(kennung).stand != "fertig"
        except KeyError:  # kein Ordner eines Auftrags
            return False

    def schleife(self) -> None:
        """Arbeitet bis `stopp`."""
        while not self._stopp.is_set():
            try:
                getan = self.ein_schritt()
            except Exception as fehler:  # noqa: BLE001 - die Schleife darf nie sterben
                LOG.error("Schritt des Laeufers gescheitert: %s", _stelle(fehler))
                getan = False
            if not getan:
                self._stopp.wait(self._pause_s)

    def ein_schritt(self) -> bool:
        """Bearbeitet hoechstens einen Auftrag bis zu seinem Ende. False heisst: gerade nichts zu tun."""
        # Es gibt nur diesen Laeufer. Was hier noch baut, liess sich vorhin nicht abschliessen.
        self._abschluesse_nachholen(_UNERWARTET)
        if self._neu_gestartet:
            # Erst bitten, dann nachsehen: War der Dienst lange aus, ist die Grenze fuers Auslaufen schon vorbei.
            for auftrag in self._ablage.offene_laeufe():
                self._werkzeug.lauf_abbrechen(auftrag.lauf_id)
            self._neu_gestartet = False
        if not self._alte_laeufe_zu_ende() or self._stopp.is_set():
            return False
        auftrag = self._ablage.naechster()
        if auftrag is None:
            return False
        if self._ablage.beginnen(auftrag.kennung):
            self._bearbeiten(auftrag)
        return True

    def _abschluesse_nachholen(self, satz: str) -> None:
        """Beendet, was noch baut, und bucht jeden beendeten Lauf, dessen Buchung fehlt, auch nach einem Abbruch."""
        for auftrag in self._ablage.unterbrochene():
            self._ablage.beenden(auftrag.kennung, "fehler", fehler=satz)
        for auftrag in self._ablage.ungebuchte():
            self._verbuchen(auftrag)

    def _verbuchen(self, auftrag: Auftrag) -> None:
        """Bucht einen beendeten Lauf und entfernt seinen Ordner, wenn keine Fassung daraus wurde."""
        fertig = auftrag.stand == "fertig"
        if not fertig:
            _entfernen(self._ablage.fassung_ordner(auftrag.kennung, _FASSUNG))
        # Beim Neustart enthaelt die Zeit bis `beendet` auch die, in der der Dienst aus war.
        dauer = min(max(0.0, auftrag.beendet - auftrag.gestartet), self._lauf_grenze_s)
        # Erst festhalten, dann buchen: Stirbt der Prozess genau dazwischen, fehlt diese eine Buchung.
        # Andersherum gaebe es sie nach dem Neustart zweimal.
        if self._ablage.buchung_festhalten(auftrag.kennung):
            self._buchen("ok" if fertig else "fehler", dauer)

    def _alte_laeufe_zu_ende(self) -> bool:
        """Ob alle Laeufe beendeter Auftraege ausgelaufen sind oder nicht laenger abgewartet werden."""
        alle = True
        for auftrag in self._ablage.offene_laeufe():
            try:
                stand = self._werkzeug.lauf_stand(auftrag.lauf_id)
            except WerkzeugFehler:
                stand = None
            if stand not in _ENDE:
                if self._seit(auftrag.beendet) < self._auslauf_grenze_s:
                    if stand is not None:
                        # Noch einmal bitten: War das Werkzeug verstummt, ging die erste Bitte verloren.
                        self._werkzeug.lauf_abbrechen(auftrag.lauf_id)
                    alle = False
                    continue
                LOG.warning("Alter Lauf von Auftrag %s endet nicht, der naechste beginnt trotzdem", auftrag.kennung)
            self._ablage.merken(auftrag.kennung, lauf_offen=False)
        return alle

    def _bearbeiten(self, auftrag: Auftrag) -> None:
        kennung = auftrag.kennung
        gezaehlt = False  # nicht aus der Ablage: Die Zaehlung gilt auch, wenn das Merken scheitert
        satz = _UNERWARTET
        try:
            projekt, text = self._vorbereiten(auftrag)
            if self._soll_enden(kennung):
                raise Abgebrochen
            erlaubt, grund = self._pruefen()
            if not erlaubt:
                raise _Gescheitert(zaehler.satz(grund))
            gezaehlt = True
            self._ablage.merken(kennung, gezaehlt=True)
            self._bauen(kennung, projekt, text)
            satz = ""
        except Abgebrochen:
            if self._ablage.hole(kennung).stand == "baut":
                return  # der Dienst haelt an; `beim_start` schliesst den Auftrag ab und bucht
        except _Gescheitert as fehler:
            satz = str(fehler)
        except WerkzeugFehler as fehler:
            LOG.warning("Auftrag %s gescheitert: %s", kennung, fehler)
            # "antwort" heisst: Es kam etwas, aber nichts Brauchbares. Fuer den Besteller ist das keine Antwort.
            satz = _ABGELEHNT if fehler.art == "abgelehnt" else _ANTWORTET_NICHT
        except Exception as fehler:  # noqa: BLE001 - jeder Auftrag braucht einen Endstand
            LOG.error("Auftrag %s gescheitert: %s", kennung, _stelle(fehler))

        # Nach einem Abbruch aendert `beenden` nichts, egal mit welchem Satz.
        if satz:
            self._ablage.beenden(kennung, "fehler", fehler=satz)
        else:
            self._ablage.beenden(kennung, "fertig", fassung=_FASSUNG)
        if not gezaehlt:
            return  # es gab keinen Lauf, also auch nichts zu buchen, aufzuraeumen oder anzuhalten
        beendet = self._ablage.hole(kennung)
        self._verbuchen(beendet)
        if beendet.lauf_offen:  # bleibt gesetzt, bis `_alte_laeufe_zu_ende` das Ende sieht
            self._werkzeug.lauf_abbrechen(beendet.lauf_id)

    def _vorbereiten(self, auftrag: Auftrag) -> tuple[str, str]:
        """Legt das Projekt an und laedt das Aussehen hoch. Gibt Projekt und Auftragstext zurueck."""
        kennung = auftrag.kennung
        dateien = self._aussehen_holen(auftrag.marke or self._vorgabe_marke)
        if not dateien:
            self._ablage.merken(kennung, ohne_marke=True)
        projekt = self._werkzeug.projekt_anlegen(kennung, auftrag.titel)
        self._ablage.merken(kennung, projekt_id=projekt)
        if dateien:
            self._werkzeug.hochladen(projekt, dateien)
        return projekt, auftragstext.bauen(auftrag.titel, auftrag.beschreibung, dateien)

    def _bauen(self, kennung: str, projekt: str, text: str) -> None:
        """Ein ganzer Lauf bis zur fertigen Fassung. Jede Ausnahme heisst: Es gibt keine."""
        if self._soll_enden(kennung):  # noch einmal: Das Zaehlmodul kann den Laeufer aufgehalten haben
            raise Abgebrochen
        lauf = self._werkzeug.lauf_starten(projekt, text)
        try:
            self._ablage.merken(kennung, lauf_id=lauf, lauf_offen=True)
        except Exception:
            self._werkzeug.lauf_abbrechen(lauf)  # nur hier ist die Kennung des Laufs noch bekannt
            raise
        ende = self._abwarten(kennung, lauf)
        self._ablage.merken(kennung, lauf_offen=False)
        if _ENDE[ende]:
            raise _Gescheitert(_ENDE[ende])
        self._fassung_ablegen(kennung, projekt)

    def _abwarten(self, kennung: str, lauf: str) -> str:
        """Endstand des Laufs. Einzelne Aussetzer zaehlen nicht, erst `stumm_grenze_s` ohne brauchbaren Stand."""
        beginn = letzter_stand = self._uhr()
        while True:
            try:
                stand = self._werkzeug.lauf_stand(lauf)
                letzter_stand = self._uhr()
            except WerkzeugFehler:
                if self._seit(letzter_stand) >= self._stumm_grenze_s:
                    raise
            else:
                if stand in _ENDE:
                    return stand
            if self._seit(beginn) >= self._lauf_grenze_s:
                raise _Gescheitert(_ZU_LANGE)
            self._stopp.wait(self._pause_s)
            if self._soll_enden(kennung):
                raise Abgebrochen

    def _fassung_ablegen(self, kennung: str, projekt: str) -> None:
        ziel = self._ablage.fassung_ordner(kennung, _FASSUNG)
        teil = ziel.with_name(ziel.name + ".teil")
        try:
            vermerke = einsammeln(self._werkzeug, projekt, teil, lambda: self._soll_enden(kennung),
                                  lambda: self._stopp.wait(self._pause_s))
            self._ablage.merken(kennung, vermerke=vermerke)
            self._umbenennen(teil, ziel)
        except KeineStartseite as fehler:
            self._ablage.merken(kennung, vermerke=fehler.vermerke)
            raise _Gescheitert(_KEINE_STARTSEITE) from None
        finally:
            _entfernen(teil)

    def _umbenennen(self, teil: Path, ziel: Path) -> None:
        for pause in _UMBENENNEN_PAUSEN_S:
            try:
                teil.rename(ziel)
                return
            except OSError:
                if self._stopp.wait(pause):
                    raise Abgebrochen from None
        teil.rename(ziel)

    def _soll_enden(self, kennung: str) -> bool:
        return self._stopp.is_set() or self._ablage.hole(kennung).stand != "baut"

    def _seit(self, zeitpunkt: float) -> float:
        return max(0.0, self._uhr() - zeitpunkt)  # die Uhr des Rechners kann zurueckspringen


def _entfernen(ordner: Path) -> None:
    """Wirft nie: Ein liegengebliebener Ordner darf den Abschluss eines Auftrags nicht verhindern."""
    shutil.rmtree(ordner, ignore_errors=True)
    if ordner.exists():
        LOG.warning("Ordner laesst sich nicht entfernen: %s/%s", ordner.parent.name, ordner.name)


def _stelle(fehler: Exception) -> str:
    """Klasse und Ort statt des Texts: Der koennte Token oder Auftrag nennen."""
    spur = fehler.__traceback__
    while spur is not None and spur.tb_next is not None:
        spur = spur.tb_next
    ort = "" if spur is None else f" in {Path(spur.tb_frame.f_code.co_filename).name}:{spur.tb_lineno}"
    return type(fehler).__name__ + ort

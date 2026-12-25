"""Der Weg vom Tastendruck bis zum Bericht.

Aufnehmen, erkennen, dann entscheiden, wer den Satz ausführt: der PC selbst oder das Gehirn. Es ist immer höchstens
EIN Satz unterwegs (``_Satz``), aber beliebig viele übergebene Aufträge werden verfolgt.

Was aus einem erkannten Satz wird, in dieser Reihenfolge:
1. Der Zuruf „Stopp“ hält an, was läuft. Unsinn und zu lange Sätze starten nichts, „Bericht“ fragt das Gehirn.
2. Liegt der Not-Aus, startet nichts.
3. Die schnelle Spur (``SchnelleSpur``) führt einen klaren Befehl sofort am PC aus, ohne Bedenkzeit und ohne Gehirn.
   Der Satz ist damit zu Ende, und der nächste kann kommen. Nennt der Befehl ein unbekanntes Programm, startet nichts.
   Ohne ``schnell`` entfällt dieser Schritt.
4. Alles andere geht nach der Bedenkzeit an die Leitstelle im Gehirn, wird verfolgt und berichtet. Antwortet das Gehirn
   nicht, startet nichts. Vorher macht die schnelle Spur das Aufgabenbuch frei, sonst lehnte es die neue Aufgabe ab.

Fäden:
- ``druck``, ``los``, ``abbruch`` und ``stopp`` kommen aus dem Tasten-Faden. Solange einer davon blockiert, wird Esc
  nicht gelesen. Darum öffnet dort nur ``druck`` das Mikrofon; alles andere läuft in eigenen Fäden.
- Der Arbeiter schließt das Mikrofon, erkennt, startet Befehle, löst die schnelle Spur ab und übergibt. Hängt der
  Treiber, hängt nur er.
- Je Befehl der schnellen Spur einer von ihren Fäden. Er bringt am Ende den Ausgang (``_ausgefuehrt``).
- Der Verfolger fragt den Stand aller offenen Aufträge ab.
- Ins Protokoll schreibt ein eigener Faden (``Schreiber``). Hängt das Laufwerk, hängt nur er.
- Je Stopp ein kurzer Faden. Er hält sofort an, ohne auf Mikrofon oder Erkenner zu warten; ist gerade eine Übergabe
  unterwegs, nach ihr noch einmal.

Ein neuer Druck, solange der vorige Satz noch unterwegs ist:
- Beim Erkennen, Ablösen und Übergeben wird er abgelehnt, mit Hinweis. Der Arbeiter ist belegt und könnte die neue
  Aufnahme nicht rechtzeitig beenden; sie liefe nach dem Loslassen weiter.
- In der Bedenkzeit ersetzt er den vorigen Satz. Wer dann spricht, verbessert sich oder ruft „Stopp“: Der alte Satz
  darf nicht losgehen, während er redet. Dass er nicht gestartet ist, sagt die Anzeige danach. Die Sprechtaste nur
  anzutippen verwirft also diesen einen Satz; was schon läuft, läuft weiter.

Anhalten geht vor: Ein Stopp verwirft den Satz, der gerade unterwegs ist, und hält in jeder Phase auch an, was schon
läuft. Per Taste geht er nur hinaus, wenn hier etwas offen oder ungewiss ist, als Zuruf und über HTTP immer. Ein
erkannter Zuruf „Stopp“ gilt auch undeutlich, wiederholt und nach Esc. Ist ungewiss, ob ein
Auftrag läuft, wirkt Esc weiter, bis ein Stopp etwas angehalten oder verworfen hat oder der Not-Aus gesetzt ist.
Die schnelle Spur hält jeder Stopp an, sofort und ohne auf das Gehirn zu warten. Läuft nur sie, fragt Esc das Gehirn
nicht. Ob ein Stopp noch den Satz trifft oder schon die Spur, entscheidet sich unter der Sperre; dazwischen ist nichts.
Reagiert ein fremder Ausführer nicht, hilft auch der Not-Aus nicht sicher gegen ihn: Dann wirkt Esc weiter, bis ein
Stopp bestätigt ist.

Fällt die Anzeige aus (``anzeige_ausgefallen``), startet nichts Gesprochenes mehr: Niemand sähe, was verstanden wurde.
Der Satz, der gerade unterwegs ist, wird in jeder Phase vor der Übergabe abgebrochen, und keine Aufnahme beginnt mehr.
Schon Übergebenes läuft weiter und lässt sich anhalten; auch ein „Stopp“, das gerade noch erkannt wird, gilt.

Was ein gelungener Stopp sagt, gilt nur bis zur nächsten Übergabe oder zum nächsten Befehl. Danach stünde „Angehalten“
da, während der neue Auftrag schon Maus und Tastatur bedient. Haben das Gehirn und die schnelle Spur beide etwas zum
Stopp zu sagen, steht es untereinander.

Berichte und Fehler gehen nicht verloren: Was noch keine ``LESEZEIT_S`` stand, kommt nach einer Unterbrechung wieder.
Der Ausgang eines Befehls ersetzt nur dessen eigenes „Läuft“. Steht schon etwas Neueres da, kommt er danach.
Überholt ist er, sobald ein neuerer Befehl fertig ist, außer der meldet nur „belegt“. Ein Hinweis entfällt dann ganz,
ein Fehler oder „Nichts gestartet“ (``_Fehlstart``) nur, wenn er schon einmal dastand.

Die Sperre schützt den Zustand und die Reihenfolge der Meldungen. Unter ihr wird nie auf Mikrofon, Erkenner,
Gehirn, Aufgabenbuch, Not-Aus oder das Protokoll gewartet. Im Log steht nie ein Satz, nur der Name der Ausnahme.

Je Satz kommt eine Zeile ins Protokoll, sobald sein Ausgang feststeht; ``uebergeben`` heißt, das Gehirn hat den Auftrag
angenommen. Was es daraus macht, steht dort nicht. Bei der schnellen Spur schreibt sie der Faden des Befehls an dessen
Ende. Wer die Taste nur antippt, hat keinen Satz gesprochen.
"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
import traceback
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Callable

from spaces.desktop.app_start import PROGRAMME

from .anzeige import HOECHSTENS_ZEICHEN as ANZEIGE_ZEICHEN
from .anzeige import HOECHSTENS_ZEILEN as ANZEIGE_ZEILEN
from .anzeige import Meldung
from .aufnahme import ABTASTRATE, AufnahmeFehler, Mikrofon
from .befehle import Befehl, Unbekannt, verstehe
from .erkenner import Erkannt, Erkenner, ErkennerFehler, unsinn
from .protokoll import Protokoll, Schreiber
from .schnell import NICHT_ABGESCHLOSSEN, Ausgang, SchnelleSpur
from .schnell import NOT_AUS as NOT_AUS_LIEGT
from .taste import MINDESTDAUER_S
from .uebergabe import Klient, LeitstelleSagtNein, LeitstelleWeg

if TYPE_CHECKING:
    import numpy

LOG = logging.getLogger("desktop.sprache.ablauf")

HOECHSTENS_ZEICHEN = 500        # wie in der Leitstelle
GEHIRN_WEG_S = 30.0
LESEZEIT_S = 6.0                # so lange verdrängt die Verfolgung keinen Bericht, Hinweis oder Fehler
VERWERFEN_S = 0.5               # so lange wartet ein Druck darauf, dass das Mikrofon nach einem Antippen schließt
BEFEHL_S = 30.0                 # so lange stört nichts das „Läuft“ eines Befehls; Office braucht kalt bis zu 25 s
UEBERGABE_S = 10.0              # so lange wartet ein Stopp auf eine Übergabe; sie selbst gibt nach 5 s auf
STOPP_ENDE_S = 35.0             # beim Schließen: zwei Stopps zu 12 s und dazwischen UEBERGABE_S
SCHLIESSEN_S = 10.0             # danach für Arbeiter, Verfolger, schnelle Spur und Protokoll zusammen
PROTOKOLL_ENDE_S = 2.0          # davon höchstens für das Protokoll

_STOPP = ("stopp", "stop", "halt", "anhalten", "abbrechen", "cancel")
_BERICHT = ("was ist fertig", "was ist erledigt", "bericht", "what is done", "status report")

_ABGEBROCHEN = "Abgebrochen, nichts gestartet."
_BESETZT = "Der vorige Satz ist noch in Arbeit. Bitte gleich noch einmal sprechen."
_ERSETZT = "Der vorige Satz wurde nicht gestartet."
_ANDERE_TASTE = "Aufnahme verworfen: Es kam eine andere Taste dazu."
_AUFNAHME_ZU_LANG = "Die Aufnahme war zu lang: höchstens 60 Sekunden. Nichts gestartet."
_SATZ_ZU_LANG = f"Der Satz ist zu lang: höchstens {HOECHSTENS_ZEICHEN} Zeichen. Nichts gestartet."
_WEG = "Das Gehirn ist nicht erreichbar."
_WEG_NICHTS = f"{_WEG} Nichts gestartet."
_NAMEN = [eintrag["name"] for eintrag in PROGRAMME.values()]
_UNBEKANNT = f"Das Programm kenne ich nicht: {{}}. Ich kann {', '.join(_NAMEN[:-1])} und {_NAMEN[-1]} öffnen."
_KEIN_FADEN = "Der Befehl ließ sich nicht ausführen. Nichts gestartet."
_UNGEWISS = ("Das Gehirn hat nicht geantwortet. Ob die Aufgabe gestartet ist, weiß ich nicht. "
             "Anhalten: zweimal Esc.")
_VERGESSEN = "Das Gehirn kennt den Auftrag nicht mehr (neu gestartet?). Ich verfolge ihn nicht weiter."
_STUMM = "Das Gehirn antwortet nicht. Ob die Aufgabe noch läuft, weiß ich nicht."
_NOT_AUS = ("Not-Aus gesetzt: Es wird kein Schritt mehr ausgeführt. Zum Weitermachen die Datei STOP im "
            "Aufgaben-Ordner löschen.")
NOT_AUS_FREMD = "Not-Aus gesetzt, aber das fremde Programm reagiert nicht. Bitte selbst eingreifen."
_SELBST_EINGREIFEN = "Anhalten hat nicht geklappt. Bitte selbst eingreifen."
_NICHT_NEU = "Der neue Satz wurde nicht gestartet, weil das Anhalten nicht bestätigt ist."

_UNSINN = {
    "nichts_verstanden": "Ich habe nichts verstanden. Nichts gestartet.",
    "kein_ton": "Ich habe keine Sprache gehört. Nichts gestartet.",
    "unsicher": "Das war zu undeutlich. Bitte noch einmal sprechen. Nichts gestartet.",
    "floskel": "Das klang nach Hintergrundgeräusch und nicht nach einem Auftrag. Nichts gestartet.",
}
ABGELEHNT = {
    "herkunft": "Das Gehirn lässt gesprochene Aufträge gerade nicht zu.",
    "nicht_belegt": "Das Gehirn hat das Zeichen des Sprachdienstes nicht angenommen. Vermutlich ist der Schlüssel "
                    "nicht auf beiden Seiten derselbe, oder die Uhren gehen mehr als eine Minute auseinander.",
    "kein_schluessel": "Dem Sprachdienst fehlt der Schlüssel. Bitte VIBEMIND_SPRACHE_SCHLUESSEL setzen und den Dienst "
                       "neu starten.",
    "voll": "Es warten schon zu viele Aufträge. Bitte später noch einmal sprechen.",
    "zu_lang": "Der Satz ist dem Gehirn zu lang.",
    "kein_ausfuehrer": "Das Gehirn kann gerade keine Desktop-Aufgaben ausführen.",
    "mehrere_prozesse": "Das Gehirn läuft mit mehreren Prozessen und nimmt so keine Desktop-Aufträge an.",
    "geschlossen": "Das Gehirn fährt gerade herunter und nimmt keine Aufträge mehr an.",
    "nur_lokal": "Das Gehirn nimmt Desktop-Aufträge nur von diesem Rechner an.",
    "leer": "Beim Gehirn kam ein leerer Satz an.",
    "ausfuehrer_unbekannt": "Das Gehirn kennt den gewünschten Ausführer nicht.",
}

_NACHRICHTEN = ("bericht", "hinweis", "fehler")     # was der Betreiber in Ruhe lesen können soll
_ERGEBNISSE = (_ERSETZT, _VERGESSEN, _STUMM, _NICHT_NEU)    # Hinweise, die sagen, was aus einem Auftrag wurde

# Wo ein Satz gerade ist
_OEFFNET, _NIMMT_AUF, _VERWIRFT = "oeffnet", "nimmt_auf", "verwirft"
_ERKENNT, _BEDENKZEIT, _LOEST_AB, _UEBERGABE = "erkennt", "bedenkzeit", "loest_ab", "uebergabe"


def reagiert_nicht(antwort: Any) -> bool:
    """Sagt die Leitstelle auf einen Stopp, dass ein fremder Ausführer nicht reagiert?"""
    return isinstance(antwort, dict) and antwort.get("grund") == "reagiert_nicht"


def befehl(text: str) -> str | None:
    """``stopp`` oder ``bericht``, wenn der ganze Satz so ein Zuruf ist. Anhalten darf man auch mehrmals rufen."""
    worte = re.findall(r"\w+", text.casefold())
    if worte and all(wort in _STOPP for wort in worte):
        return "stopp"
    return "bericht" if " ".join(worte) in _BERICHT else None


class _Satz:
    """Ein Satz vom Tastendruck bis zur Übergabe oder bis sein Befehl läuft."""

    def __init__(self, phase: str) -> None:
        self.phase = phase
        self.abbruch = threading.Event()    # nur unter der Sperre setzen
        self.vorbei = threading.Event()
        self.aufnahme_seit = 0.0
        # Für das Protokoll. Alle Zeiten nach der Uhr des Ablaufs, None: So weit kam er nicht.
        self.ausgang: str | None = None         # None am Ende: abgebrochen
        self.spur = "keine"
        self.programm: str | None = None        # nur bei der schnellen Spur
        self.befehl_laeuft = False              # bleibt dann True: Die Zeile schreibt ``_ausgefuehrt``
        self.angetippt = False                  # so kurz, dass niemand gesprochen hat
        self.ton_s: float | None = None
        self.erkannt: Erkannt | None = None     # nur die Messwerte, ohne den Text
        self.losgelassen: float | None = None
        self.start: float | None = None         # Beginn der Übergabe oder Start des Programms
        self.ende: float | None = None


@dataclass(frozen=True)
class _Angehalten(Meldung):
    """Was ein gelungener Stopp sagt."""

    halt_bei: int       # Stand von ``_uebergaben`` bei diesem Stopp


@dataclass(frozen=True)
class _SpurAngehalten(_Angehalten):
    """„Angehalten.“ der schnellen Spur. Steht neben der Antwort des Gehirns auf denselben Stopp, nie statt ihrer."""


@dataclass(frozen=True)
class _SpurHinweis(Meldung):
    """Ein Ausgang der schnellen Spur, der kein Fehler ist."""

    nummer: int         # wie im ``_Lauf``


@dataclass(frozen=True)
class _Fehlstart(Meldung):
    """Ein Fehler der schnellen Spur, oder warum schon vor der Übergabe nichts gestartet ist."""

    nummer: int = field(compare=False)      # Stand von ``_uebergaben``: Befehle danach sind neuer
    gezeigt: bool = field(default=False, compare=False)


@dataclass(frozen=True, eq=False)
class _Lauf:
    """Ein Befehl der schnellen Spur, bis sein Ausgang gemeldet ist."""

    satz: _Satz
    steht: Meldung      # was die Anzeige zeigt, solange er läuft
    nummer: int         # Stand von ``_uebergaben`` mit ihm
    beginn: float


class _Auftrag:
    """Ein übergebener Auftrag. Nach dem Anlegen fasst ihn nur der Verfolger an."""

    def __init__(self, kennung: str, text: str, platz: Any) -> None:
        self.id = kennung
        self.text = text
        self.laeuft = False
        self.platz = platz
        self.weg_seit: float | None = None      # seit wann keine brauchbare Antwort kommt


class Ablauf:
    """``zeige`` darf aus jedem Faden kommen und nicht blockieren."""

    def __init__(self, *, erkenner: Erkenner, mikrofon: Mikrofon, klient: Klient, zeige: Callable[[Meldung], None],
                 bedenkzeit_s: float, not_aus: Callable[[], bool], abfrage_s: float = 1.0,
                 warten: Callable[[threading.Event, float], bool] | None = None,
                 uhr: Callable[[], float] = time.monotonic, protokoll: Protokoll | None = None,
                 schnell: SchnelleSpur | None = None, not_aus_liegt: Callable[[], bool] = lambda: False) -> None:
        self._erkenner, self._mikrofon, self._klient = erkenner, mikrofon, klient
        self._zeige, self._not_aus = zeige, not_aus
        self._schnell, self._not_aus_liegt = schnell, not_aus_liegt
        self._bedenkzeit_s, self._abfrage_s = bedenkzeit_s, abfrage_s
        self._warten = warten or threading.Event.wait
        self._uhr = uhr
        self._schreiber = Schreiber(protokoll) if protokoll is not None else None
        self.letzte = Meldung("bereit", "")
        self._teile: list[Meldung] = []             # die Meldungen, aus denen ``letzte`` besteht
        self._gezeigt_um = 0.0

        self._sperre = threading.RLock()
        self._zu = False
        self.blind = False                          # nach anzeige_ausgefallen; bleibt so bis zum Neustart
        self._satz: _Satz | None = None
        self._offen: list[_Auftrag] = []
        self._befehle: list[_Lauf] = []             # der neueste zuletzt
        self._nachrichten: list[Meldung] = []       # zeigt der Verfolger, sobald sie niemanden stören
        self._ungewiss: object | None = None        # gesetzt, solange etwas laufen kann, das niemand verfolgt
        self._fehlschlag: object | None = None      # gesetzt, solange weder Stopp noch Not-Aus sicher wirkt
        self._uebergaben = 0                        # zählt auch die Befehle der schnellen Spur
        self._spur_halt_bei = 0                     # Stand von _uebergaben beim letzten Stopp der schnellen Spur
        self._fertig_bis = 0                        # Nummer des neuesten fertigen Befehls, der nicht „belegt“ war
        self._halt_bei: int | None = None           # Stand von _uebergaben, als der laufende Stopp begann
        self._stopps: list[threading.Thread] = []

        self._arbeit: queue.SimpleQueue[_Satz | None] = queue.SimpleQueue()     # None: Ende
        self._weiter = threading.Event()            # weckt den Verfolger
        self._arbeiter = threading.Thread(target=self._arbeiten, name="sprache-arbeiter", daemon=True)
        self._verfolger = threading.Thread(target=self._verfolgen, name="sprache-verfolger", daemon=True)
        self._arbeiter.start()
        self._verfolger.start()

    # --- Tasten ----------------------------------------------------------------------------

    def druck(self) -> None:
        with self._sperre:
            alter = self._satz if self._satz is not None and self._satz.phase == _VERWIRFT else None
        if alter is not None:
            alter.vorbei.wait(VERWERFEN_S)
        with self._sperre:
            alter = self._satz
            if self._zu or self.blind or (alter is not None and alter.phase in (_OEFFNET, _NIMMT_AUF)):
                return
            if alter is not None and alter.phase != _BEDENKZEIT:
                self._melde(Meldung("hinweis", _BESETZT))
                return
            if alter is not None and not alter.abbruch.is_set():
                alter.abbruch.set()
                self._nachrichten.append(Meldung("hinweis", _ERSETZT))
            satz = self._satz = _Satz(_OEFFNET)
        try:
            self._mikrofon.beginnen()
        except Exception as fehler:
            self._gescheitert(satz, fehler)
            self._beende(satz)
            self._protokolliere(satz)
            return
        with self._sperre:
            if not self._zu:
                if satz.abbruch.is_set():           # Stopp, während das Mikrofon noch öffnete
                    self._verwirf(satz)
                else:
                    satz.phase, satz.aufnahme_seit = _NIMMT_AUF, self._uhr()
                    self._melde(Meldung("hoert", ""))
                return
        self._fuehre(satz, self._mikrofon.beenden)  # geschlossen: Der Arbeiter ist schon weg

    def los(self) -> None:
        with self._sperre:
            satz = self._satz
            if satz is None or satz.phase != _NIMMT_AUF:
                return
            satz.phase, satz.losgelassen = _ERKENNT, self._uhr()
            self._melde(Meldung("erkennt", ""))
            self._arbeit.put(satz)

    def abbruch(self, grund: str) -> None:
        with self._sperre:
            satz = self._satz
            if satz is None or satz.phase != _NIMMT_AUF:
                return
            self._verwirf(satz)
            # „zu_kurz“ hat der Tastenwächter schon gemessen. Hier ist es etwas später, an der Grenze käme mehr heraus.
            satz.angetippt = kurz = grund == "zu_kurz" or self._uhr() - satz.aufnahme_seit < MINDESTDAUER_S
            if grund == "zu_lang":
                satz.ausgang = "zu_lang"
                self._melde(Meldung("hinweis", _AUFNAHME_ZU_LANG))
            elif grund == "kombination" and (self._etwas_offen() or not kurz):
                self._melde(Meldung("hinweis", _ANDERE_TASTE))      # da kann schon jemand gesprochen haben
            else:       # nach Antippen oder Strg+C hat niemand gesprochen; da stört ein Hinweis nur
                self._melde(Meldung("bereit", ""))

    def stopp(self, *, zuruf: bool = False) -> None:
        """Kehrt sofort zurück. Verwirft den Satz und hält an: per Taste nur, was offen ist, mit ``zuruf`` immer."""
        with self._sperre:
            if self._zu:
                return
            self._halte_spur_an()
            uebergabe = self._satz if self._satz is not None and self._satz.phase == _UEBERGABE else None
            self._brich_ab()
            if zuruf or uebergabe is not None or self._etwas_offen():
                self._halte_an(uebergabe)

    def _etwas_offen(self) -> bool:
        """Nur unter der Sperre. Läuft oder wartet beim Gehirn etwas, oder könnte es das?"""
        return bool(self._offen) or self._ungewiss is not None or self._fehlschlag is not None

    def _halte_spur_an(self) -> None:
        """Nur unter der Sperre. Kehrt sofort zurück; was daraus wurde, sagt der Ausgang."""
        if self._schnell is not None:
            self._schnell.halte_an()
            self._spur_halt_bei = self._uebergaben

    def anzeige_ausgefallen(self) -> None:
        """Ab jetzt startet nichts Gesprochenes mehr. Was schon übergeben ist, bleibt unberührt."""
        with self._sperre:
            self.blind = True
            self._brich_ab()

    def _brich_ab(self) -> None:
        """Nur unter der Sperre. Bricht den Satz ab, falls er noch nicht übergeben wird."""
        satz = self._satz
        if satz is None or satz.phase not in (_OEFFNET, _NIMMT_AUF, _ERKENNT, _BEDENKZEIT, _LOEST_AB):
            return
        satz.abbruch.set()
        if satz.phase == _NIMMT_AUF:
            self._verwirf(satz)
        self._melde(Meldung("hinweis", _ABGEBROCHEN))

    # --- Auskunft und Ende -----------------------------------------------------------------

    def offen(self) -> bool:
        """Ist noch etwas unterwegs, bis hin zum Bericht, der noch nicht gezeigt ist?"""
        with self._sperre:
            return bool(self._satz is not None or self._offen or self._befehle or self._nachrichten
                        or self._halt_bei is not None)

    def schliessen(self) -> None:
        """Verwirft Aufnahme und Bedenkzeit, hält die schnelle Spur an und beendet alle Fäden in begrenzter Zeit.

        Ans Gehirn übergebene Aufträge laufen weiter; anhalten ist Sache von ``stopp``. Einer, der schon unterwegs ist,
        hat seine eigene Zeit: Ein hängender Treiber darf ihn nicht vor dem Not-Aus abschneiden.
        """
        with self._sperre:
            if not self._zu:
                self._zu = True
                satz = self._satz
                if satz is not None and satz.phase != _UEBERGABE:
                    satz.abbruch.set()
                    if satz.phase == _NIMMT_AUF:
                        self._verwirf(satz)
                self._halte_spur_an()       # gleich, damit sie fertig ist, bis unten jemand auf sie wartet
                self._arbeit.put(None)
                self._weiter.set()
            stopps = list(self._stopps)
        for faeden, sekunden in ((stopps, STOPP_ENDE_S), ([self._arbeiter, self._verfolger], SCHLIESSEN_S)):
            ende = time.monotonic() + sekunden
            for faden in faeden:
                faden.join(max(0.0, ende - time.monotonic()))
        if self._schnell is not None:       # nach dem Arbeiter: Der ruft sie nicht mehr
            self._schnell.schliessen(max(0.0, ende - time.monotonic()))
        if self._schreiber is not None:     # zuletzt: Bis eben konnte noch eine Zeile kommen
            self._schreiber.warte(min(PROTOKOLL_ENDE_S, max(0.0, ende - time.monotonic())))

    # --- Satz ------------------------------------------------------------------------------

    def verarbeite(self, ton: numpy.ndarray) -> None:
        """Wie nach dem Loslassen, aber im Faden des Aufrufers und mit seinem Ton."""
        with self._sperre:
            if self._zu or self.blind:
                return
            if self._satz is not None:
                self._melde(Meldung("hinweis", _BESETZT))
                return
            satz = self._satz = _Satz(_ERKENNT)
            satz.losgelassen = self._uhr()
            self._melde(Meldung("erkennt", ""))
        kiste = [ton]
        del ton                     # sonst hielte dieser Aufruf den Ton noch in der Bedenkzeit fest
        self._fuehre(satz, kiste.pop)

    def _arbeiten(self) -> None:
        while (satz := self._arbeit.get()) is not None:
            self._fuehre(satz, self._mikrofon.beenden)

    def _fuehre(self, satz: _Satz, ton_holen: Callable[[], numpy.ndarray]) -> None:
        try:
            if satz.phase == _VERWIRFT or self._zu:
                self._mikrofon.verwerfen()
            else:
                # Auch nach einem Abbruch: Der Satz kann „Stopp“ heißen.
                # Der Ton bekommt hier keinen Namen: Nach der Erkennung hält ihn niemand mehr.
                self._verstehe(satz, self._erkenner.erkenne(self._gemessen(satz, ton_holen())))
        except Exception as fehler:
            traceback.clear_frames(fehler.__traceback__)    # auch die Ausnahme soll den Ton nicht festhalten
            self._gescheitert(satz, fehler)
        finally:
            self._beende(satz)
        if not satz.befehl_laeuft:
            self._protokolliere(satz)

    @staticmethod
    def _gemessen(satz: _Satz, ton: numpy.ndarray) -> numpy.ndarray:
        satz.ton_s = len(ton) / ABTASTRATE
        return ton

    def _verstehe(self, satz: _Satz, erkannt: Erkannt) -> None:
        satz.erkannt = replace(erkannt, text="")
        text = " ".join(erkannt.text.split())
        was = befehl(text)
        if was == "stopp":          # vor dem Filter und trotz Abbruch: Ein Stopp geht nie verloren
            with self._sperre:
                if not self._zu:
                    satz.ausgang = "stopp"
                    self._beende(satz)
                    self._halte_spur_an()
                    self._halte_an(None)
            return
        grund = unsinn(erkannt)
        if grund is not None:
            self._schliesse_ab(satz, grund, Meldung("hinweis", _UNSINN[grund]))
        elif len(text) > HOECHSTENS_ZEICHEN:
            self._schliesse_ab(satz, "zu_lang", Meldung("hinweis", _SATZ_ZU_LANG))
        elif was == "bericht":
            self._schliesse_ab(satz, "bericht", Meldung("bericht", self._klient.bericht()["text"]))
        elif not satz.abbruch.is_set():     # sonst startet ohnehin nichts, und niemand muss Buch und Gehirn fragen
            self._starte(satz, text)

    def _starte(self, satz: _Satz, text: str) -> None:
        """Entscheidet, wer den Satz ausführt. Ein Stopp kann bis zuletzt dazwischenkommen."""
        if self._liegt_not_aus():
            self._schliesse_ab(satz, "not_aus", _Fehlstart("fehler", NOT_AUS_LIEGT, self._uebergaben))
            return
        if self._schnell is not None:
            verstanden = verstehe(text)
            if isinstance(verstanden, Befehl):
                self._fuehre_aus(self._schnell, satz, verstanden, text)
                return
            if isinstance(verstanden, Unbekannt):
                self._schliesse_ab(satz, "unbekanntes_programm", Meldung("hinweis", _UNBEKANNT.format(verstanden.wort)))
                return
        if not self._klient.erreichbar():
            self._schliesse_ab(satz, "gehirn_weg", _Fehlstart("fehler", _WEG_NICHTS, self._uebergaben), spur="gehirn")
        elif self._bedenkzeit(satz, text):
            self._uebergib(satz, text)

    def _liegt_not_aus(self) -> bool:
        try:
            return self._not_aus_liegt()
        except Exception as fehler:     # Aufgabenbuch und Werkzeug-Dienst prüfen selbst noch einmal
            LOG.warning("Not-Aus nicht lesbar (%s)", type(fehler).__name__)
            return False

    def _schliesse_ab(self, satz: _Satz, ausgang: str, meldung: Meldung, *, spur: str = "keine") -> None:
        """Sagt, was aus dem Satz wurde. Nach einem Abbruch nichts mehr: Dann gilt, was der gesagt hat."""
        with self._sperre:
            if not satz.abbruch.is_set():
                satz.ausgang, satz.spur = ausgang, spur
                self._melde(meldung)

    def _bedenkzeit(self, satz: _Satz, text: str) -> bool:
        """Zeigt den Satz, wartet und macht den Weg frei. ``False``: Er wird nicht übergeben, das ist schon gesagt."""
        with self._sperre:
            if satz.abbruch.is_set():
                return False
            satz.phase = _BEDENKZEIT
            self._melde(Meldung("verstanden", text))
        self._warten(satz.abbruch, self._bedenkzeit_s)
        frei = self._loese_spur_ab(satz)
        with self._sperre:          # hier entscheidet sich, ob ein Stopp vor oder nach der Übergabe kam
            if satz.abbruch.is_set():
                return False
            if not frei:
                self._schliesse_ab(satz, "belegt", Meldung("hinweis", NICHT_ABGESCHLOSSEN), spur="gehirn")
                return False
            satz.phase, satz.spur, satz.start = _UEBERGABE, "gehirn", self._uhr()
            self._uebergaben += 1
            return True

    def _loese_spur_ab(self, satz: _Satz) -> bool:
        """Macht das Aufgabenbuch frei. Kann dauern, darum ohne Sperre und mit eigener Phase: Ein Stopp gilt noch dem
        Satz, ein neuer Druck wird abgelehnt."""
        if self._schnell is None:
            return True
        with self._sperre:
            if satz.abbruch.is_set():
                return False
            satz.phase = _LOEST_AB
        return self._schnell.loese_ab()

    def _uebergib(self, satz: _Satz, text: str) -> None:
        try:
            antwort = self._klient.auftrag(text)
            auftrag = _Auftrag(antwort["id"], text, antwort.get("platz"))
        except LeitstelleSagtNein as nein:
            self._gescheitert(satz, nein)
        except Exception as fehler:
            LOG.warning("Übergabe gescheitert (%s)", type(fehler).__name__)
            with self._sperre:
                if isinstance(fehler, LeitstelleWeg) and not fehler.ungewiss:
                    satz.ausgang = "gehirn_weg"
                    self._melde(_Fehlstart("fehler", _WEG_NICHTS, self._uebergaben))
                else:
                    satz.ausgang = "ungewiss"
                    self._ungewiss = object()
                    self._melde(Meldung("fehler", _UNGEWISS))
        else:
            with self._sperre:
                self._offen.append(auftrag)
                satz.ausgang = "uebergeben"
                self._beende(satz)      # im selben Zug: Wer den Auftrag schon sieht, kann den nächsten sprechen

    def _fuehre_aus(self, spur: SchnelleSpur, satz: _Satz, befehl: Befehl, text: str) -> None:
        with self._sperre:          # hier entscheidet sich, ob ein Stopp den Satz trifft oder die Spur
            if satz.abbruch.is_set():
                return
            satz.programm = befehl.programm
            lauf = _Lauf(satz, Meldung("laeuft", text), self._uebergaben + 1, self._uhr())
            try:
                spur.beginne(befehl, lambda ausgang: self._ausgefuehrt(lauf, ausgang))
            except RuntimeError as fehler:      # kein Platz für einen Faden
                LOG.warning("Schnelle Spur nicht begonnen (%s)", type(fehler).__name__)
                self._schliesse_ab(satz, "gescheitert", _Fehlstart("fehler", _KEIN_FADEN, self._uebergaben),
                                   spur="schnell")
                return
            satz.spur, satz.befehl_laeuft = "schnell", True
            self._uebergaben = lauf.nummer
            self._befehle.append(lauf)
            self._melde(lauf.steht)
            self._beende(satz)      # im selben Zug: Ab hier gilt ein Stopp der Spur, und der nächste Satz kann kommen

    def _ausgefuehrt(self, lauf: _Lauf, ausgang: Ausgang) -> None:
        """Kommt genau einmal je Befehl, aus dessen Faden."""
        satz = lauf.satz
        try:
            with self._sperre:
                satz.ausgang, satz.ende = ausgang.code, self._uhr()
                if ausgang.wartezeit_ms is not None:
                    satz.start = lauf.beginn + ausgang.wartezeit_ms / 1000
                if ausgang.code != "belegt":    # der hat nichts gestartet, also gilt der vorige noch
                    self._fertig_bis = max(self._fertig_bis, lauf.nummer)
                if ausgang.text:
                    self._zeige_ausgang(lauf, ausgang)
                elif self._steht_da(lauf):      # der Verfolger hatte sein „Läuft“ wieder hingestellt
                    self._melde(Meldung("bereit", ""))
            self._protokolliere(satz)
        finally:
            with self._sperre:
                self._befehle.remove(lauf)
                self._weiter.set()

    def _zeige_ausgang(self, lauf: _Lauf, ausgang: Ausgang) -> None:
        """Nur unter der Sperre."""
        art = _SpurAngehalten if ausgang.code == "abgebrochen" else (
            _SpurHinweis if ausgang.art == "hinweis" else _Fehlstart)
        meldung = art(ausgang.art, ausgang.text, lauf.nummer)
        if self._satz is None and self._steht_da(lauf):
            self._melde(meldung)
        elif (isinstance(meldung, _SpurAngehalten) and self._satz is None and self._gilt_noch(meldung)
              and any(_antwort_auf_stopp(m) for m in self._teile)):
            self._melde(*self._teile, meldung)
        else:
            self._nachrichten.append(meldung)

    def _steht_da(self, lauf: _Lauf) -> bool:
        """Nur unter der Sperre. Zeigt die Anzeige noch das „Läuft“ dieses Befehls?"""
        return any(m is lauf.steht for m in self._teile)

    def _verwirf(self, satz: _Satz) -> None:
        """Nur unter der Sperre. Schließen darf hängen, also macht es der Arbeiter."""
        satz.abbruch.set()
        satz.phase = _VERWIRFT
        self._arbeit.put(satz)

    def _beende(self, satz: _Satz) -> None:
        with self._sperre:
            if self._satz is satz:      # in der Bedenkzeit kann ihn schon ein neuer ersetzt haben
                self._satz = None
            if satz.ende is None:
                satz.ende = self._uhr()
            satz.vorbei.set()
            self._weiter.set()

    def _gescheitert(self, satz: _Satz, fehler: Exception) -> None:
        LOG.warning("Satz gescheitert (%s)", type(fehler).__name__)
        meldung = Meldung("fehler", _fehlertext(fehler))
        with self._sperre:
            satz.ausgang = _fehlerausgang(fehler)       # auch nach einem Abbruch, denn gezeigt wird er trotzdem
            if satz.abbruch.is_set():
                self._nachrichten.append(meldung)       # was der Stopp gerade zeigt, geht vor
            else:
                self._melde(meldung)

    def _protokolliere(self, satz: _Satz) -> None:
        """Erst wenn Ausgang und Ende feststehen: Danach ändert niemand mehr den Satz."""
        if self._schreiber is None or (satz.angetippt and satz.ausgang is None):
            return

        def seit_loslassen(zeit: float | None) -> int | None:
            return None if zeit is None or satz.losgelassen is None else round((zeit - satz.losgelassen) * 1000)

        e = satz.erkannt
        messwerte: dict[str, object] = {} if e is None else {
            "erkennung_s": e.dauer_s, "durchgaenge": e.durchgaenge, "geraten": e.geraten, "anteil": e.anteil,
            "sprache": e.sprache, "sicherheit": e.sicherheit, "kein_ton": e.kein_ton,
            "ort": e.ort or None}       # leer heißt unbekannt; so fällt die Zeile nicht am festen Code weg
        self._schreiber.reihe_ein(ton_s=satz.ton_s, **messwerte, spur=satz.spur, ausgang=satz.ausgang or "abgebrochen",
                                  programm=satz.programm,
                                  bis_start_ms=seit_loslassen(satz.start), seit_loslassen_ms=seit_loslassen(satz.ende))

    # --- Anhalten --------------------------------------------------------------------------

    def _halte_an(self, uebergabe: _Satz | None) -> None:
        """Nur unter der Sperre. Mehrmals Esc ist derselbe Stopp, solange nichts Neues übergeben wurde."""
        if self._halt_bei == self._uebergaben:
            return
        faden = threading.Thread(target=self._anhalten, args=(uebergabe, self._uebergaben), name="sprache-stopp",
                                 daemon=True)
        faden.start()       # zuerst: Scheitert das, muss das nächste Esc es neu versuchen können
        self._stopps = [f for f in self._stopps if f.is_alive()] + [faden]
        self._halt_bei = self._uebergaben

    def _anhalten(self, uebergabe: _Satz | None, halt_bei: int) -> None:
        meldung, wirkte = self._ein_stopp(halt_bei)
        if uebergabe is not None:
            # Was schon lief, ist jetzt angehalten. Der Auftrag unterwegs kann erst danach ankommen.
            if meldung.art == "fehler":
                self._melde(meldung)
            if uebergabe.vorbei.wait(UEBERGABE_S):
                danach, _ = self._ein_stopp(halt_bei)
            else:       # sie kann immer noch ankommen, also ist nichts bestätigt
                danach, _ = self._not_aus_statt_stopp()
            if danach.art == "fehler" or not wirkte:
                meldung = danach
        with self._sperre:
            if self._halt_bei == halt_bei:
                self._halt_bei = None
            self._zeige_stopp(meldung)
            self._weiter.set()

    def _zeige_stopp(self, meldung: Meldung) -> None:
        """Nur unter der Sperre. Inzwischen kann ein neuer Satz unterwegs sein, den dieser Stopp nicht meinte."""
        neuer = self._satz if self._satz is not None and not self._satz.abbruch.is_set() else None
        if isinstance(meldung, _Angehalten):
            if neuer is not None:
                self._nachrichten.append(meldung)
            elif self._gilt_noch(meldung):
                self._melde(meldung, *self._nimm_halt_der_spur())
            return
        halt = self._nimm_halt_der_spur()
        self._nachrichten = [m for m in self._nachrichten if not isinstance(m, _Angehalten)]    # widerlegt
        if neuer is not None and neuer.phase in (_ERKENNT, _BEDENKZEIT, _LOEST_AB):
            neuer.abbruch.set()         # hat das Anhalten nicht geklappt, fängt nichts Neues an
            self._melde(meldung, Meldung("hinweis", _NICHT_NEU), *halt)
        else:
            self._melde(meldung, *halt)

    def _nimm_halt_der_spur(self) -> list[Meldung]:
        """Nur unter der Sperre. Das „Angehalten.“ der schnellen Spur, wenn es noch zu lesen ist oder erst käme."""
        gezeigt = self._teile if self._wird_gelesen() else []
        halt = [m for m in (*gezeigt, *self._nachrichten) if isinstance(m, _SpurAngehalten) and self._gilt_noch(m)]
        self._nachrichten = [m for m in self._nachrichten if not isinstance(m, _SpurAngehalten)]
        return halt[:1]

    def _ein_stopp(self, halt_bei: int) -> tuple[Meldung, bool]:
        """Was zu zeigen ist, und ob dieser Stopp etwas bewirkt hat. Ohne Bestätigung folgt der Not-Aus."""
        ungewiss, fehlschlag = self._ungewiss, self._fehlschlag
        antwort: Any = None
        try:
            antwort = self._klient.stopp()
            bestaetigt = antwort["ok"] is True
        except Exception as fehler:
            LOG.warning("Stopp gescheitert (%s)", type(fehler).__name__)
            bestaetigt = False
        if not bestaetigt:
            return self._not_aus_statt_stopp(reagiert_nicht(antwort))
        text = antwort.get("text")
        wirkte = bool(antwort.get("angehalten") or antwort.get("verworfen"))
        with self._sperre:              # nur, was dieser Stopp schon vorfand; inzwischen kann Neues dazugekommen sein
            if self._fehlschlag is fehlschlag:
                self._fehlschlag = None
            if wirkte and self._ungewiss is ungewiss:       # ohne Wirkung kann der ungewisse Auftrag noch kommen
                self._ungewiss = None
        return _Angehalten("hinweis", text if isinstance(text, str) and text else "Angehalten.", halt_bei), wirkte

    def _not_aus_statt_stopp(self, fremder_haengt: bool = False) -> tuple[Meldung, bool]:
        ungewiss, fehlschlag = self._ungewiss, self._fehlschlag
        gesetzt = self._not_aus_gesetzt()
        with self._sperre:
            if not gesetzt:     # auch nach einem Zuruf, der nichts Offenes kannte: Esc soll weiter wirken
                self._ungewiss = self._fehlschlag = object()
                return Meldung("fehler", _SELBST_EINGREIFEN), False
            if self._fehlschlag is fehlschlag:
                self._fehlschlag = None
            if self._ungewiss is ungewiss:
                self._ungewiss = None
            if fremder_haengt:      # er klickt am Not-Aus vorbei: Esc soll weiter wirken
                self._fehlschlag = object()
                return Meldung("fehler", NOT_AUS_FREMD), True
            return Meldung("fehler", _NOT_AUS), True

    def _not_aus_gesetzt(self) -> bool:
        try:
            return self._not_aus() is True
        except Exception as fehler:
            LOG.warning("Not-Aus gescheitert (%s)", type(fehler).__name__)
            return False

    # --- Verfolgen -------------------------------------------------------------------------

    def _verfolgen(self) -> None:
        while True:
            self._weiter.clear()        # zuerst: Was ab jetzt geschieht, weckt die nächste Runde
            with self._sperre:
                offen = list(self._offen)
            for auftrag in offen:
                if self._zu:
                    break
                self._frage_nach(auftrag)
            with self._sperre:
                if self._zu:
                    return
                self._zeige_stand()
                ruhe = not self._offen and not self._nachrichten and not self._befehle
            if ruhe:
                self._weiter.wait()
            else:
                self._warten(self._weiter, self._abfrage_s)

    def _frage_nach(self, auftrag: _Auftrag) -> None:
        beginn = self._uhr()
        try:
            stand = self._klient.stand(auftrag.id)
            fertig = stand is not None and stand.get("fertig") is True
            if stand is not None and not fertig:
                if stand["zustand"] not in ("wartet", "laeuft"):
                    raise ValueError("unbekannter Zustand")
                auftrag.laeuft, auftrag.platz = stand["zustand"] == "laeuft", stand.get("platz")
        except Exception as fehler:     # nur dieser Auftrag; die anderen fragt dieselbe Runde weiter ab
            if auftrag.weg_seit is None:
                auftrag.weg_seit = beginn
                LOG.warning("Stand eines Auftrags nicht lesbar (%s)", type(fehler).__name__)
            if self._uhr() - auftrag.weg_seit >= GEHIRN_WEG_S:
                self._verfolgt(auftrag, Meldung("hinweis", _STUMM), ungewiss=True)
            return
        auftrag.weg_seit = None
        if stand is None:
            self._verfolgt(auftrag, Meldung("hinweis", _VERGESSEN))
        elif fertig:
            bericht = stand.get("bericht")
            self._verfolgt(auftrag, Meldung("bericht", bericht if isinstance(bericht, str) and bericht
                                            else "Die Aufgabe ist beendet. Ein Bericht dazu fehlt."))

    def _verfolgt(self, auftrag: _Auftrag, meldung: Meldung, *, ungewiss: bool = False) -> None:
        with self._sperre:
            self._offen.remove(auftrag)
            self._nachrichten.append(meldung)
            if ungewiss:
                self._ungewiss = object()

    def _zeige_stand(self) -> None:
        """Nur unter der Sperre. Nachrichten gehen vor, danach steht wieder da, was gerade läuft und wartet: erst das
        beim Gehirn, sonst der letzte Befehl, der noch läuft."""
        self._nachrichten = [m for m in self._nachrichten if self._gilt_noch(m)]
        if self._satz is not None or self._wird_gelesen() or self._befehl_steht_da():
            return
        if self._nachrichten:
            self._melde(*self._naechste_nachrichten())
            return
        laufend = [a.text for a in self._offen if a.laeuft]
        wartend = [f"Wartet auf Platz {a.platz}: {a.text}" for a in self._offen if not a.laeuft]
        if wartend:         # was läuft, steht darüber: Die Art ``wartet`` zeigt den Text, wie er ist
            meldung = Meldung("wartet", "\n".join([f"Läuft: {text}" for text in laufend] + wartend))
        elif laufend:
            meldung = Meldung("laeuft", "\n".join(laufend))
        else:
            # Einen angehaltenen nicht: Was zum Stopp dasteht, soll stehen bleiben.
            laeufe = [b for b in self._befehle if b.satz.ausgang is None and b.nummer > self._spur_halt_bei]
            if laeufe and not self._steht_da(laeufe[-1]):
                self._melde(laeufe[-1].steht)
            return
        if meldung != self.letzte:
            self._melde(meldung)

    def _befehl_steht_da(self) -> bool:
        """Nur unter der Sperre. Sein „Läuft“ bleibt bis zum Ausgang stehen; hängt er, aber nicht für immer."""
        return (bool(self._befehle) and self._steht_da(self._befehle[-1])
                and self._uhr() - self._befehle[-1].beginn < BEFEHL_S)

    def _naechste_nachrichten(self) -> list[Meldung]:
        """So viele auf einmal, wie ganz in die Anzeige passen; mindestens eine. Der Rest bleibt in der Reihe."""
        teile = [self._nachrichten.pop(0)]
        while self._nachrichten:
            naechste = self._nachrichten[0]
            if naechste.art == "bericht" or naechste not in teile:      # gleiche Berichte sind zwei Aufträge
                text = "\n".join(m.text for m in [*teile, naechste])
                if len(text) > ANZEIGE_ZEICHEN or text.count("\n") >= ANZEIGE_ZEILEN:
                    break
                teile.append(naechste)
            del self._nachrichten[0]
        return teile

    # --- Anzeige ---------------------------------------------------------------------------

    def _wird_gelesen(self) -> bool:
        return self.letzte.art in _NACHRICHTEN and self._uhr() - self._gezeigt_um < LESEZEIT_S

    def _gilt_noch(self, meldung: Meldung) -> bool:
        if isinstance(meldung, _Angehalten):
            return meldung.halt_bei == self._uebergaben
        if isinstance(meldung, _SpurHinweis):
            return meldung.nummer >= self._fertig_bis
        if isinstance(meldung, _Fehlstart):
            return not meldung.gezeigt or meldung.nummer >= self._fertig_bis
        if meldung.text in (_SELBST_EINGREIFEN, NOT_AUS_FREMD):
            return self._fehlschlag is not None
        return meldung.text != _UNGEWISS or self._ungewiss is not None

    def _melde(self, *teile: Meldung) -> None:
        """Mehrere Teile stehen untereinander."""
        arten = {m.art for m in teile}
        art = arten.pop() if len(arten) == 1 else "fehler" if "fehler" in arten else "hinweis"
        meldung = Meldung(art, "\n".join(m.text for m in teile))
        with self._sperre:
            if self._wird_gelesen():        # noch nicht zu Ende gelesen: später noch einmal, vor allem anderen
                self._nachrichten[:0] = [replace(m, gezeigt=True) if isinstance(m, _Fehlstart) else m
                                         for m in self._teile if (m.art != "hinweis" or m.text in _ERGEBNISSE)
                                         and not any(m is teil for teil in teile)]
            # Derselbe Fehler steht damit schon da; Berichte gehören dagegen je zu einem Auftrag.
            self._nachrichten = [m for m in self._nachrichten if m.art != "fehler" or m not in teile]
            self.letzte, self._teile, self._gezeigt_um = meldung, list(teile), self._uhr()
            try:
                self._zeige(meldung)
            except Exception as fehler:
                LOG.warning("Anzeige gescheitert (%s)", type(fehler).__name__)


def _antwort_auf_stopp(meldung: Meldung) -> bool:
    return isinstance(meldung, _Angehalten) or meldung.text in (_NOT_AUS, NOT_AUS_FREMD, _SELBST_EINGREIFEN)


def _fehlertext(fehler: Exception) -> str:
    if isinstance(fehler, (AufnahmeFehler, ErkennerFehler)):
        return str(fehler)
    if isinstance(fehler, LeitstelleSagtNein):
        return ABGELEHNT.get(fehler.grund, f"Die Leitstelle hat abgelehnt ({fehler.grund}).")
    if isinstance(fehler, LeitstelleWeg):
        return _WEG
    return f"Unerwarteter Fehler im Sprachdienst ({type(fehler).__name__})."


def _fehlerausgang(fehler: Exception) -> str:
    if isinstance(fehler, LeitstelleSagtNein):
        return "abgelehnt"
    return "gehirn_weg" if isinstance(fehler, LeitstelleWeg) else "fehler"

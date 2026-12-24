"""Die Leitstelle: ein Eingang für Desktop-Aufträge, immer nur einer an Maus und Tastatur.

Sie reiht Aufträge ein, startet den nächsten erst, wenn keine Desktop-Aufgabe mehr läuft (auch
keine getippte an der Leitstelle vorbei), hält an und berichtet. Wie gestartet und angehalten
wird, weiß sie nicht; das kommt als Funktion herein:

- ``starten(auftrag)`` -> ``{"ok": True, "task_id"}`` oder ``{"ok": False, "grund"}``, auch dann mit
  ``task_id``, wenn sie bekannt ist: Ein Start kann scheitern, nachdem die Aufgabe schon begann,
- ``anhalten(task_id)`` -> nur ``True`` heißt angehalten,
- ``laufende()`` -> Kennung der Aufgabe, die gerade läuft, sonst ``None``,
- ``haelt_maus()`` -> Kennung der Aufgabe, deren fremder Ausführer die Maus noch hat, auch wenn die Aufgabe
  schon beendet ist (``desktop_ausfuehrer``). Solange er nicht steht, ist kein Stopp ``ok``,
- ``reagiert_nicht()`` -> hat dieser Ausführer trotz Halt nicht aufgehört? Dann trägt ein Stopp, der nicht ``ok``
  ist, den ``grund`` "reagiert_nicht": Der Not-Aus gilt nur für die eigenen Werkzeuge, ein Mensch muss eingreifen.

Unten steht die Bindung im Betrieb: ``leitstelle()`` gibt die eine Leitstelle des Prozesses, die über
den Plan-Ausführer startet, über das Aufgabenbuch anhält und ihre Enden von ``ende_melden`` bekommt.

Alles liegt im Arbeitsspeicher: Ein Neustart verwirft Wartendes, statt alte Aufträge später
auszuführen. Die Akte bleibt das Aufgabenbuch.

Nur für ein Gehirn mit EINEM Prozess: Reihe, laufende Schleife (``desktop_schleife._LAUFEND``) und
verbrauchte Zeichen (``desktop_sprache``) kennt nur der Prozess, in dem sie liegen. Mit mehreren
(``BRAIN_HTTP_WORKERS`` über 1) beantwortet irgendeiner den Stopp und sieht die Aufgabe eines anderen
nicht. Dann nimmt der Eingang keinen Auftrag an, und ein Stopp ist nur ``ok``, wenn dieser Prozess
selbst eine offene Aufgabe geschlossen hat; sonst muss der Aufrufer den Not-Aus setzen.

Fäden: ``annehmen``, ``stopp``, ``stand``, ``bericht`` und ``melde_ende`` kommen aus beliebigen
Fäden, ``schritt`` nur aus einem (dem Arbeiter). Die Sperre schützt nur den eigenen Zustand und
wird während der Funktionen oben nie gehalten: ``melde_ende`` kann eintreffen, während
``starten`` noch läuft. Ins Log gehen Kennung (gekürzt), Zustand und Grund, nie ein Satz.

Hingenommene Lücke: Eine getippte Aufgabe, die gerade erst startet, nennt ``laufende`` noch nicht;
ein Stopp sieht sie nicht.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from . import desktop_ausfuehrer
from .desktop_antwort import _mehrzahl
from .desktop_bericht import ENDZUSTAENDE, einzelbericht, eintrag_aus_abschluss, sammelbericht
from .desktop_freigabe import desktop_herkunft
from .desktop_schleife import FreigabeAusstehend, WerkzeugFehler, fester_aufruf, laufende_aufgabe, laufzeit_kontext
from .plan_schema import HopSpec, Plan

logger = logging.getLogger(__name__)

MAX_WARTEND = 5
MAX_BEENDET = 50
MAX_ZEICHEN = 500
# Diese Gründe gehen vorbei: Der Auftrag bleibt vorn. Jeder Versuch ist ein ganzer Plan, darum der Abstand.
WIEDERHOLBAR = ("beschaeftigt", "schon_eine_aufgabe")
WIEDERHOLEN_NACH_S = 2.0
WIEDERHOLEN_BIS_S = 60.0
OHNE_ABSCHLUSS_NACH_S = 10.0
# So lange wartet ein Stopp auf einen Start, der gerade unterwegs ist: Mit dem Vorlauf des
# Plan-Ausführers dauert einer mehrere Sekunden. Der Aufrufer gibt dem Stopp 12 s, der Rest bleibt
# für das Anhalten selbst.
STOPP_WARTET_S = 8.0
PROZESSE = "BRAIN_HTTP_WORKERS"      # gelesen wie in start_server.py
# Mit diesen Gründen endet ein Auftrag, ohne dass belegt ist, wer ihn fuhr. Auch ein fremder Ausführer, dessen
# Fahrt mit einer Ausnahme abbricht, endet als "schleife_abgebrochen" und ohne Namen.
FAHRER_UNBEKANNT = ("ausfuehrer_unbekannt", "schleife_abgebrochen", "ohne_abschluss", "start_fehler")


def mehrere_prozesse() -> bool:
    """Läuft das Gehirn mit mehr als einem Prozess? Bei jedem Aufruf frisch aus der Umgebung."""
    try:
        return int(os.environ.get(PROZESSE, "1")) > 1
    except ValueError:
        return False


def _gefahren_von(eintrag: Mapping[str, Any]) -> Optional[str]:
    """Wer eine beendete Aufgabe fuhr. ``None``: niemand, oder es ist nicht belegt.

    Der zweite Ausführer nennt sich in jedem Abschluss selbst, nur die Schleife nicht.
    """
    if eintrag.get("ausfuehrer"):
        return eintrag["ausfuehrer"]
    if eintrag["task_id"] is None or eintrag["zustand"] == "abgelehnt" or eintrag["grund"] in FAHRER_UNBEKANNT:
        return None
    return desktop_ausfuehrer.SCHLEIFE


def _kurz(auftrag_id: str) -> str:
    """Für das Log: Mit der ganzen Kennung ließe sich der Text des Auftrags abrufen."""
    return auftrag_id[:11]


@dataclass
class Auftrag:
    id: str
    text: str
    herkunft: Optional[str]      # wie belegt, nicht abgebildet: Der Plan-Ausführer bildet selbst ab
    antwortweg: str
    ausfuehrer: Optional[str]
    eingang: float
    zustand: str = "wartet"      # wartet, laeuft oder ein Endzustand
    task_id: Optional[str] = None
    eintrag: Optional[dict[str, Any]] = None


@dataclass
class _Start:
    """Ein Start, der gerade unterwegs ist. Sein Auftrag steht bis zur Rückkehr vorn in der Reihe."""

    auftrag: Auftrag
    faden: int
    halt: bool = False           # ein Stopp kam dazwischen
    verworfen: int = 0
    ausgang: tuple[bool, Optional[str]] = (False, None)     # Ergebnis des Anhaltens danach
    fertig: threading.Event = field(default_factory=threading.Event)


class Leitstelle:
    def __init__(self, *, starten: Callable[[Auftrag], dict], anhalten: Callable[[str], bool],
                 laufende: Callable[[], Optional[str]], haelt_maus: Callable[[], Optional[str]] = lambda: None,
                 reagiert_nicht: Callable[[], bool] = lambda: False,
                 rest_anhalten: Callable[[], Optional[bool]] = lambda: None,
                 uhr: Callable[[], float] = time.time, pause: float = 0.2, mit_faden: bool = True) -> None:
        self._starten, self._anhalten, self._laufende = starten, anhalten, laufende
        self._haelt_maus, self._reagiert_nicht, self._rest_anhalten = haelt_maus, reagiert_nicht, rest_anhalten
        self._uhr, self._pause, self._mit_faden = uhr, pause, mit_faden
        self._sperre = threading.Lock()
        self._faden: Optional[threading.Thread] = None
        self._wartend: list[Auftrag] = []
        self._aktiv: Optional[Auftrag] = None
        self._start: Optional[_Start] = None
        # Beendete, älteste zuerst; der Auftrag ist None bei einer Aufgabe an der Leitstelle vorbei.
        self._beendet: deque[tuple[Optional[Auftrag], dict[str, Any]]] = deque(maxlen=MAX_BEENDET)
        # Enden, die während eines Starts kamen: Erst seine Rückkehr sagt, zu wem sie gehören.
        self._fruehe_enden: list[Mapping[str, Any]] = []
        # Auftrag, erster Versuch (None: die 60 s beginnen mit dem nächsten neu), nächster Versuch
        self._versuch: Optional[tuple[Auftrag, Optional[float], float]] = None
        self._ohne_seit: Optional[float] = None     # seit wann der eigene Auftrag nirgends mehr läuft
        self._schluss = threading.Event()
        self._letzter_fehler: Optional[str] = None

    # --- Eingang ---------------------------------------------------------------------------

    def annehmen(self, text: Any, *, herkunft: Optional[str], antwortweg: str = "api",
                 ausfuehrer: Optional[str] = None) -> dict[str, Any]:
        satz = " ".join(text.split()) if isinstance(text, str) else ""
        if not satz:
            return {"ok": False, "grund": "leer"}
        if len(satz) > MAX_ZEICHEN:
            return {"ok": False, "grund": "zu_lang"}
        if ausfuehrer is not None and ausfuehrer not in desktop_ausfuehrer.AUSFUEHRER:
            return {"ok": False, "grund": "ausfuehrer_unbekannt"}
        if desktop_herkunft(herkunft, kanal={"art": antwortweg}) is None:
            return {"ok": False, "grund": "herkunft"}
        auftrag = Auftrag(id=f"da-{uuid.uuid4().hex}", text=satz, herkunft=herkunft, antwortweg=antwortweg,
                          ausfuehrer=ausfuehrer, eingang=self._uhr())
        with self._sperre:
            if self._schluss.is_set():
                return {"ok": False, "grund": "geschlossen"}
            if len(self._wartend) >= MAX_WARTEND:
                return {"ok": False, "grund": "voll"}
            self._faden_sichern()
            self._wartend.append(auftrag)
            platz = len(self._wartend)
        logger.info("[desktop] Auftrag %s wartet auf Platz %d", _kurz(auftrag.id), platz)
        return {"ok": True, "id": auftrag.id, "zustand": "wartet", "platz": platz}

    def melde_ende(self, abschluss: Mapping[str, Any]) -> None:
        """Das Ende einer Desktop-Aufgabe, aus dem Faden der Schleife, auch von getippten Aufgaben."""
        with self._sperre:
            if self._aktiv is not None and self._aktiv.task_id == abschluss.get("task_id"):
                self._beenden(self._aktiv, abschluss)
            elif self._start is not None:
                self._fruehe_enden.append(abschluss)
            else:
                self._fremd_beenden(abschluss)

    # --- Auskunft --------------------------------------------------------------------------

    def stand(self, auftrag_id: str) -> Optional[dict[str, Any]]:
        with self._sperre:
            alle = [*self._wartend, self._aktiv, *(a for a, _ in self._beendet)]
            auftrag = next((a for a in alle if a is not None and a.id == auftrag_id), None)
            if auftrag is None:
                return None
            ende = auftrag.eintrag or {}
            return {
                "id": auftrag.id, "zustand": auftrag.zustand,
                "platz": self._wartend.index(auftrag) + 1 if auftrag.zustand == "wartet" else None,
                "text": auftrag.text, "task_id": auftrag.task_id, "fertig": auftrag.zustand in ENDZUSTAENDE,
                "bericht": einzelbericht(auftrag.eintrag) if auftrag.eintrag is not None else None,
                "trocken": ende.get("trocken"), "grund": ende.get("grund"),
                # vor dem Ende, wer gewünscht ist, danach, wer fuhr
                "ausfuehrer": _gefahren_von(ende) if ende else auftrag.ausfuehrer,
            }

    def bericht(self) -> dict[str, Any]:
        try:
            laufend = self._laufende()
        except Exception:  # noqa: BLE001 - der Bericht über die eigenen Aufträge gilt trotzdem
            laufend = None
        with self._sperre:
            beendet = [e for _, e in self._beendet]
            offen = [{"titel": a.text, "zustand": a.zustand} for a in (self._aktiv, *self._wartend) if a is not None]
            # Eine Aufgabe an der Leitstelle vorbei hat hier keinen Text. Während eines Starts kann
            # die laufende die eigene sein, deren Kennung noch unterwegs ist.
            if (laufend is not None and self._aktiv is None and self._start is None
                    and not self._schon_beendet(laufend)):
                offen.insert(0, {"titel": "Andere Desktop-Aufgabe", "zustand": "laeuft"})
        return {"text": sammelbericht([*beendet, *offen]), "offen": len(offen), "beendet": len(beendet)}

    # --- Stopp -----------------------------------------------------------------------------

    def stopp(self) -> dict[str, Any]:
        """Verwirft Wartendes und hält an, was läuft. ``ok`` nur, wenn das Anhalten bestätigt ist.

        Ist gerade ein Start unterwegs, kann seine Aufgabe schon laufen: Die Schleife beginnt, bevor
        ``starten`` zurückkehrt. Darum wird sofort angehalten, was ``laufende`` nennt, und nach der
        Rückkehr hält der Arbeiter noch einmal an, denn die Aufgabe kann auch erst danach beginnen.
        Sein Ausgang zählt. Der Aufrufer muss ihn erfahren, also wartet der Stopp darauf, aber
        nicht endlos: Ein offener Ausgang ist kein Erfolg. Scheitert schon das sofortige Anhalten,
        wartet er nicht: Der Aufrufer soll gleich zum Not-Aus greifen können.

        Zuletzt der Starter des zweiten Ausführers: Dort kann noch ein Lauf klicken, den dieses Gehirn nach einem
        Neustart nicht mehr kennt. Bestätigt er das Anhalten nicht, ist es kein Erfolg.
        """
        with self._sperre:
            start, aktiv = self._start, self._aktiv
            verwerfen = [a for a in self._wartend if start is None or a is not start.auftrag]
            for auftrag in verwerfen:
                self._beenden(auftrag, {"zustand": "abgebrochen", "grund": "gestoppt"})
            erster_stopp = start is not None and not start.halt
            if start is not None:
                start.halt = True
        verworfen = len(verwerfen)
        ok, angehalten = self._alles_anhalten(aktiv.task_id if aktiv is not None else None)
        offen = False
        if start is not None and ok:
            # Ruft ``starten`` selbst den Stopp, wartete er hier auf sich selbst.
            offen = start.faden == threading.get_ident() or not start.fertig.wait(STOPP_WARTET_S)
            if offen:
                ok = False
            else:
                ok, zuletzt = start.ausgang
                angehalten = (zuletzt or angehalten) if ok else None
                verworfen += start.verworfen if erster_stopp else 0
        rest = self._rest_anhalten() if ok else None
        if rest is False:
            ok, angehalten = False, None
        blind = ok and angehalten is None and mehrere_prozesse()
        if ok and rest and not blind:
            angehalten = angehalten or desktop_ausfuehrer.ZWEITER
        if rest is False:
            text = "Beim Starter des zweiten Ausführers läuft vielleicht noch ein Auftrag; das Anhalten ist nicht bestätigt."
        elif blind:
            ok = False
            text = ("Hier lief keine Desktop-Aufgabe. Das Gehirn hat aber mehrere Prozesse, und ob in einem anderen "
                    "eine läuft, ist nicht bekannt.")
        elif offen:
            text = "Gerade startet eine Aufgabe. Ob sie angehalten wurde, ist noch nicht bekannt."
        elif not ok:
            text = "Das Anhalten hat nicht geklappt."
        else:
            text = "Angehalten, es folgt kein weiterer Schritt." if angehalten else "Es lief keine Desktop-Aufgabe."
        if verworfen:
            text += f" {_mehrzahl(verworfen, 'wartender Auftrag', 'wartende Aufträge')} verworfen."
        logger.info("[desktop] Stopp: ok=%s angehalten=%s verworfen=%d", ok, angehalten, verworfen)
        grund = {} if ok or not self._reagiert_nicht() else {"grund": "reagiert_nicht"}
        return {"ok": ok, "angehalten": angehalten, "verworfen": verworfen, "text": text, **grund}

    def _alles_anhalten(self, eigene: Optional[str]) -> tuple[bool, Optional[str]]:
        """Hält die eigene Aufgabe an und jede andere, die gerade läuft oder die Maus noch hat. Ohne die Sperre rufen."""
        kennungen = [eigene] if eigene else []
        ok = True
        try:
            for laufend in (self._laufende(), self._haelt_maus()):
                if laufend and laufend not in kennungen:
                    kennungen.append(laufend)
        except Exception as fehler:  # noqa: BLE001 - nicht lesbar heißt: nicht als angehalten melden
            logger.warning("[desktop] laufende Aufgabe nicht lesbar: %s", type(fehler).__name__)
            ok = False
        for kennung in kennungen:
            try:
                gelungen = self._anhalten(kennung) is True
            except Exception as fehler:  # noqa: BLE001
                logger.warning("[desktop] Anhalten von %s: %s", kennung, type(fehler).__name__)
                gelungen = False
            ok = ok and gelungen
        return ok, (kennungen[0] if ok and kennungen else None)

    # --- Arbeiter --------------------------------------------------------------------------

    def _faden_sichern(self) -> None:
        if self._mit_faden and self._faden is None:
            faden = threading.Thread(target=self._arbeiten, name="desktop-leitstelle", daemon=True)
            faden.start()
            self._faden = faden

    def schliessen(self) -> None:
        """Beendet den Arbeiter. Danach nimmt diese Leitstelle nichts mehr an und startet nichts mehr."""
        with self._sperre:
            self._schluss.set()
            faden = self._faden
        if faden is not None:
            faden.join(5)

    def _arbeiten(self) -> None:
        while not self._schluss.is_set():
            self._runde()
            self._schluss.wait(self._pause)

    def _runde(self) -> None:
        """``schritt``, aber keine Ausnahme beendet den Faden. Dieselbe steht nur einmal im Log."""
        fehler: Optional[str] = None
        try:
            self.schritt()
        except Exception as ausnahme:  # noqa: BLE001
            fehler = type(ausnahme).__name__
        if fehler is not None and fehler != self._letzter_fehler:
            logger.warning("[desktop] Leitstelle: %s", fehler)
        self._letzter_fehler = fehler

    def schritt(self) -> None:
        """Eine Runde: verwaisten Auftrag schließen, dann höchstens einen Auftrag starten."""
        laufend = self._laufende()
        with self._sperre:
            jetzt = self._uhr()
            if self._aktiv is not None and not self._verwaist(laufend, jetzt):
                return
            if self._aktiv is not None:
                self._beenden(self._aktiv, {"zustand": "fehlgeschlagen", "grund": "ohne_abschluss",
                                            "task_id": self._aktiv.task_id})
            if laufend is not None:
                if self._versuch is not None:
                    # Eine fremde Aufgabe hat den Platz: Warten auf sie zählt nicht gegen die 60 s.
                    self._versuch = (self._versuch[0], None, self._versuch[2])
                return
            if not self._wartend:
                return
            auftrag = self._wartend[0]
            erster, naechster = None, jetzt
            if self._versuch is not None and self._versuch[0] is auftrag:
                _, erster, naechster = self._versuch
            if jetzt < naechster:
                return
            start = self._start = _Start(auftrag, threading.get_ident())
        self._nach_start(start, jetzt if erster is None else erster, *self._versuche_start(auftrag))

    def _verwaist(self, laufend: Optional[str], jetzt: float) -> bool:
        if laufend is not None:
            self._ohne_seit = None
            return False
        if self._ohne_seit is None:
            self._ohne_seit = jetzt
        return jetzt - self._ohne_seit >= OHNE_ABSCHLUSS_NACH_S

    def _versuche_start(self, auftrag: Auftrag) -> tuple[Optional[str], bool, str, str]:
        """Kennung (soweit bekannt), ob die Aufgabe läuft, sonst Endzustand und Grund. Wirft nie."""
        task_id: Optional[str] = None
        try:
            antwort = self._starten(auftrag)
            task_id = str(antwort["task_id"]) if antwort.get("task_id") else None
            if antwort.get("ok") is not True:
                # Gescheitert, aber vielleicht erst nach dem Beginn. Ohne Kennung bleibt offen, wem
                # eine laufende Aufgabe gehört; geraten wird nicht.
                laeuft = task_id is not None and self._laufende() == task_id
                return task_id, laeuft, "abgelehnt", str(antwort.get("grund") or "start_fehler")
            if task_id is not None:
                return task_id, True, "", ""
        except Exception as fehler:  # noqa: BLE001 - beendet den Auftrag, nie den Faden
            logger.warning("[desktop] Start von %s: %s", _kurz(auftrag.id), type(fehler).__name__)
        return task_id, False, "fehlgeschlagen", "start_fehler"

    def _nach_start(self, start: _Start, erster: float, task_id: Optional[str], laeuft: bool, zustand: str,
                    grund: str) -> None:
        auftrag = start.auftrag
        with self._sperre:
            halt = start.halt
            eigenes = next((e for e in self._fruehe_enden if task_id and e.get("task_id") == task_id), None)
            if laeuft or eigenes is not None:
                self._wartend.remove(auftrag)
                auftrag.zustand, auftrag.task_id = "laeuft", task_id
                self._aktiv, self._ohne_seit = auftrag, None
                logger.info("[desktop] Auftrag %s laeuft als %s", _kurz(auftrag.id), task_id)
                if eigenes is not None:
                    self._fruehe_enden.remove(eigenes)
                    self._beenden(auftrag, eigenes)
                    laeuft = False               # schon zu Ende, nichts mehr anzuhalten
            elif grund in WIEDERHOLBAR and halt:
                self._beenden(auftrag, {"zustand": "abgebrochen", "grund": "gestoppt"})
                start.verworfen = 1
            elif grund in WIEDERHOLBAR and self._uhr() - erster < WIEDERHOLEN_BIS_S:
                self._versuch = (auftrag, erster, self._uhr() + WIEDERHOLEN_NACH_S)
            else:
                auftrag.task_id = task_id
                self._beenden(auftrag, {"zustand": zustand, "grund": grund, "task_id": task_id})
            if not halt:
                self._start_abschliessen()
        if halt:
            # Auch ohne eigene Kennung kann etwas laufen: die Aufgabe, die den Platz hatte, oder
            # eine eigene, deren Start erst nach dem Beginn scheiterte.
            start.ausgang = self._alles_anhalten(task_id if laeuft else None)
            with self._sperre:
                self._start_abschliessen()
            start.fertig.set()

    def _start_abschliessen(self) -> None:
        self._start = None
        for abschluss in self._fruehe_enden:
            self._fremd_beenden(abschluss)
        self._fruehe_enden.clear()

    # --- Enden (nur unter der Sperre) ------------------------------------------------------

    def _beenden(self, auftrag: Auftrag, abschluss: Mapping[str, Any]) -> None:
        eintrag = {**eintrag_aus_abschluss(abschluss), "titel": auftrag.text}
        auftrag.zustand, auftrag.eintrag = eintrag["zustand"], eintrag
        if self._aktiv is auftrag:
            self._aktiv = None
        else:
            self._wartend.remove(auftrag)
        self._ablegen(auftrag, eintrag, _kurz(auftrag.id))

    def _fremd_beenden(self, abschluss: Mapping[str, Any]) -> None:
        eintrag = eintrag_aus_abschluss(abschluss)
        if not self._schon_beendet(eintrag["task_id"]):
            self._ablegen(None, eintrag, eintrag["task_id"])

    def _schon_beendet(self, task_id: Optional[str]) -> bool:
        return task_id is not None and any(e["task_id"] == task_id for _, e in self._beendet)

    def _ablegen(self, auftrag: Optional[Auftrag], eintrag: dict[str, Any], kennung: Any) -> None:
        self._beendet.append((auftrag, eintrag))
        logger.info("[desktop] Auftrag %s endete: zustand=%s grund=%s", kennung, eintrag["zustand"], eintrag["grund"])


# --- Bindung an Plan-Ausführer und Aufgabenbuch --------------------------------------------

_KENNUNG_SPERRE = threading.Lock()
_LETZTE_MS = 0
# Ein Code des Werkzeug-Dienstes im Fehlertext, auch hinter dem Namen einer Ausnahme: "RuntimeError: not_aus".
_CODE = re.compile(r"(?:^|: )([a-z]+(?:_[a-z]+)+)(?=:|$)")


def _plan_kennung(vorsatz: str) -> str:
    """``<vorsatz>_<Millisekunden>``, in diesem Prozess nie zweimal dieselbe."""
    global _LETZTE_MS
    with _KENNUNG_SPERRE:
        _LETZTE_MS = max(int(time.time() * 1000), _LETZTE_MS + 1)
        return f"{vorsatz}_{_LETZTE_MS}"


def _fehlercode(text: Any) -> Optional[str]:
    """Nur der Code: Der übrige Text kann einen Auftragssatz enthalten."""
    if text == "desktop.task: nur aus getippter Eingabe":
        return "herkunft"            # So lehnt der Plan-Ausführer vor dem Start ab, ohne Code.
    treffer = _CODE.search(str(text or ""))
    return treffer.group(1) if treffer else None


def _start_plan(text: str) -> Plan:
    """Ein fester Schritt, wie die Abkürzung für "Desktop-Aufgabe: ..." (web/routers/introspection.py)."""
    return Plan(
        plan_id=_plan_kennung("shortcut"), intent=f"Desktop-Aufgabe: {text}", rationale="Desktop-Leitstelle",
        trace_id=f"tr_{uuid.uuid4().hex[:12]}",     # sonst gäbe es keine Spur je Aktion
        hops=[HopSpec(step_id="s1", description="desktop_task_start der Leitstelle",
                      capability="desktop_task_start", arg_kwarg="task", arg_template=text)])


def _start_ergebnis(antwort: Mapping[str, Any]) -> dict[str, Any]:
    """Die Antwort des Plan-Ausführers in der Form, die ``Leitstelle`` von ``starten`` erwartet."""
    if antwort.get("busy") is True:
        return {"ok": False, "grund": "beschaeftigt"}
    schritt = (antwort.get("executed") or {}).get("s1") or {}
    ergebnis = schritt.get("result")
    ergebnis = ergebnis if isinstance(ergebnis, Mapping) else {}
    kennung = {"task_id": ergebnis["task_id"]} if ergebnis.get("task_id") else {}
    if schritt.get("ok") is True and kennung:
        return {"ok": True, **kennung}
    if schritt.get("pending") is True:
        grund = "freigabe_ausstehend"
    else:
        fehler = schritt.get("error")
        grund = ergebnis.get("grund") or _fehlercode(fehler) or "start_fehler"
        if grund == "start_fehler" and not kennung and str(fehler or "").startswith("OpenFangUnavailable"):
            # Keine Antwort auf den Start selbst: Die Schleife beginnt erst nach ihm, getan ist also nichts.
            grund = "start_zu_spaet"
    # Der Werkzeug-Dienst nennt denselben Fall anders als die Schleife.
    return {"ok": False, "grund": "schon_eine_aufgabe" if grund == "aufgabe_laeuft" else grund, **kennung}


def starten_ueber(plan_executor: Any) -> Callable[[Auftrag], dict]:
    """``starten`` über den Plan-Ausführer. Wirft nie; nennt die Kennung auch bei einem Fehlschlag."""
    def starten(auftrag: Auftrag) -> dict[str, Any]:
        wunsch = {} if auftrag.ausfuehrer is None else {"desktop_ausfuehrer": auftrag.ausfuehrer}
        try:
            return _start_ergebnis(plan_executor.execute(
                _start_plan(auftrag.text), antwortkanal={"art": "api"}, eingabe_herkunft=auftrag.herkunft, **wunsch))
        except Exception as fehler:  # noqa: BLE001
            logger.warning("[desktop] Start von %s: %s", _kurz(auftrag.id), type(fehler).__name__)
            return {"ok": False, "grund": "start_fehler"}
    return starten


def anhalten(task_id: str) -> bool:
    """Schließt die Aufgabe im Aufgabenbuch; die Schleife sieht es vor ihrem nächsten Schritt.

    Ein fremder Ausführer wird davor und danach selbst angehalten: davor, damit er sofort steht, danach, weil er
    dazwischen begonnen haben kann. Angehalten heißt bei ihm, dass er nicht mehr arbeitet (``steht``).

    Eine schon beendete Aufgabe zählt als angehalten, außer bei mehreren Prozessen: Dann kann in einem
    anderen längst die nächste laufen.
    """
    fremd = desktop_ausfuehrer.halt_setzen(task_id)
    geschlossen = _im_buch_schliessen(task_id, beendet_zaehlt=fremd or not mehrere_prozesse())
    if not desktop_ausfuehrer.steht(task_id):
        logger.warning("[desktop] Anhalten von %s: reagiert_nicht", task_id)
        return False
    return geschlossen


def _im_buch_schliessen(task_id: str, *, beendet_zaehlt: bool) -> bool:
    plan_id = _plan_kennung("stopp")
    laufzeit = {"plan_id": plan_id, "plan_revision": 1, "correlation_id": plan_id, "step_id": "s1",
                "task_id": task_id}
    for versuch in ("stopp", "stopp-2"):
        try:
            fester_aufruf("desktop_task_finish",
                          {"task_id": task_id, "state": "abgebrochen", "result": "Vom Betreiber angehalten."},
                          laufzeit_kontext("desktop_task_finish", laufzeit, versuch))
        except FreigabeAusstehend:
            code: Optional[str] = "freigabe_ausstehend"
        except WerkzeugFehler as fehler:
            code = _fehlercode(fehler)
            if code == "aufgabe_beendet" and beendet_zaehlt:
                return True
        else:
            return True
        if code != "aufgabenbuch_unlesbar":
            break
        # Der angehaltene Ausführer schließt im selben Augenblick dieselbe Datei; Windows lässt nur einen.
        time.sleep(0.2)
    logger.warning("[desktop] Anhalten von %s: %s", task_id, code or "werkzeug_fehler")
    return False


_EINZIGE_SPERRE = threading.Lock()
_EINZIGE: Optional[Leitstelle] = None
_AUSFUEHRER: Any = None


def _starten_im_betrieb(auftrag: Auftrag) -> dict[str, Any]:
    # Erst beim Start nachsehen: Ein Ende kann die Leitstelle anlegen, bevor es den Ausführer gibt.
    return starten_ueber(_AUSFUEHRER)(auftrag)


def leitstelle(plan_executor: Any = None) -> Leitstelle:
    """Die eine Leitstelle dieses Prozesses. Ein genannter Plan-Ausführer gilt ab dem nächsten Start."""
    global _EINZIGE, _AUSFUEHRER
    with _EINZIGE_SPERRE:
        if plan_executor is not None:
            _AUSFUEHRER = plan_executor
        if _EINZIGE is None:
            _EINZIGE = Leitstelle(starten=_starten_im_betrieb, anhalten=anhalten, laufende=laufende_aufgabe,
                                  haelt_maus=desktop_ausfuehrer.haelt_maus,
                                  reagiert_nicht=desktop_ausfuehrer.reagiert_nicht,
                                  rest_anhalten=desktop_ausfuehrer.rest_anhalten)
        return _EINZIGE


def ende_melden(abschluss: Mapping[str, Any]) -> None:
    """Vom Plan-Ausführer am Ende jeder Desktop-Aufgabe, auch einer getippten vor dem ersten Auftrag. Wirft nie."""
    try:
        leitstelle().melde_ende(abschluss)
    except Exception as fehler:  # noqa: BLE001
        logger.warning("[desktop] Ende nicht gemeldet: %s", type(fehler).__name__)

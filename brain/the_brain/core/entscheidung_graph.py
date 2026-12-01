"""Jeder Satz als Entscheidung im Neo4j-Graphen (Routing-Papier 24.11.2026, Schritt 1).

Bisher kamen nur Saetze in den Graphen, die einen Plan ausfuehrten (Plan/Hop am Ende von
``PlanExecutor.execute``). Feste Wege, Rueckfragen, Absagen und Hoeflichkeit hinterliessen
nichts. Hier bekommt jeder Satz von ``/api/multihop/execute``:

    (:Satz {id=trace_id, ts, reiter, laenge, text})       -- text: Satzanfang, hoechstens 300 Zeichen
      -[:ENTSCHIEDEN_DURCH]->
    (:Entscheidung {id, weg, stufe, faehigkeit, schritte, ok, dauer_ms, bereich_quelle, ts})
      -[:WAEHLT]-> (:Bereich {id})
      -[:FUEHRT_ZU]-> (:Plan {id})                         -- nur wenn ein Plan lief
    (:Satz)-[:IM_REITER]->(:Bereich)                       -- nur wenn die App einen Reiter schickt

``weg`` ist der Wert der Spur (scripts/brain_lage.py), ``stufe`` trennt darin die festen
Muster vom echten Planer (Vorsilbe der plan_id: shortcut_, ideen_, lesen_ ...).

Der Satztext steht wie Plan.intent im Graphen (gleiche Kuerzung): Die Datenbank liegt lokal
beim Betreiber, und die Ansicht soll ihm zeigen, wie SEIN Satz entschieden wurde. Die Antwort
steht nie darin. Satztexte verlassen den Rechner nicht (Repos, Tests, Notizen, Meldungen).

Schreiben darf den Satz nie aufhalten: ``melden`` legt den Eintrag nur in eine begrenzte
Warteschlange; ein eigener Faden schreibt mit Zeitgrenze. Volle Warteschlange, Fehler und
Zeitueberschreitungen werden gezaehlt und geschluckt.

Schalter: ``ENTSCHEIDUNG_GRAPH=0`` schaltet alles ab. Zeitgrenze je Schreiben:
``ENTSCHEIDUNG_GRAPH_ZEIT_S`` (Vorgabe 2 s).
"""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from typing import Any, Dict, Mapping, Optional, Tuple

logger = logging.getLogger("brain.entscheidung_graph")

WARTESCHLANGE_MAX = 200


def an() -> bool:
    return os.environ.get("ENTSCHEIDUNG_GRAPH", "1") not in ("0", "false", "False")


def zeitgrenze_s() -> float:
    try:
        return max(0.1, float(os.environ.get("ENTSCHEIDUNG_GRAPH_ZEIT_S", "2")))
    except ValueError:
        return 2.0


# Vorsilbe der plan_id -> Stufe, die gegriffen hat (web/routers/introspection.py,
# core/recherche_bubble.py, core/desktop_*.py, core/plan_schema.Plan.make_id).
_STUFE_NACH_VORSILBE = (
    ("shortcut_", "abkuerzung-regex"),
    ("ideen_", "ideen-fest"),
    ("lesen_", "lesesatz-fest"),
    ("sales_", "sales-fest"),
    ("recherche_", "recherche-fest"),
    ("fenster-", "desktop-fest"),
    ("augen-", "desktop-fest"),
    ("plan_", "planer"),
)


def stufe_aus_plan(plan_id: Any) -> Optional[str]:
    """Die Stufe zu einer plan_id, ``"plan"`` fuer unbekannte Vorsilben, ``None`` ohne Plan."""
    if not isinstance(plan_id, str) or not plan_id:
        return None
    for vorsilbe, stufe in _STUFE_NACH_VORSILBE:
        if plan_id.startswith(vorsilbe):
            return stufe
    return "plan"


# ── Etagen-Ansicht (Plan 28.11.2026, Baustufe A) ──────────────────────────────────────────
# Die Ansicht ordnet jeden Satz der Etage zu, die ENTSCHIEDEN hat. Die Zuordnung steht hier
# und nicht im Skript der Seite, damit sie neben den Wegen gepflegt und geprueft wird.
#   gespraech   Gespraechszustand: Hoeflichkeit, Bestaetigung, Rueckfrage, Vorschlag
#   muster      fester Weg per Regex, ohne Modell
#   einordnung  Klassifikator/Schwelle, wenn dort Schluss war
#   planung     Planer, SoM oder Chat - mit Modell
#   unbekannt   Weg, den diese Tabelle nicht kennt (die Ansicht zeigt ihn eigens)
ETAGEN = ("eingang", "gespraech", "muster", "einordnung", "planung", "ausfuehrung", "pruefung",
          "ergebnis")
_ETAGE_MUSTER = frozenset({"abkuerzung-regex", "ideen-fest", "lesesatz-fest", "sales-fest",
                           "recherche-fest", "desktop-fest", "ideen-lokal", "lesen-fehlt",
                           "noch-nicht"})
_ETAGE_PLANUNG = frozenset({"planer", "plan-executor", "som-planner", "som-team", "easy-chat",
                            "chat", "mehrdeutig"})
_ETAGE_EINORDNUNG = frozenset({"meta-reject", "no-plan", "nicht-verstanden", "kein-weg"})
_ETAGE_GESPRAECH = frozenset({"hoeflichkeit", "abgelehnt", "rueckfrage", "hinweis", "angenommen",
                              "ideen", "sales", "coding", "ideen-vorschlag"})
_GESPRAECH_ENDEN = ("-rueckfrage", "-gestartet", "-fehler")

_AUSGANG_RUECKFRAGE = frozenset({"rueckfrage", "ideen", "sales", "coding", "ideen-vorschlag"})
_AUSGANG_ABSAGE = frozenset({"meta-reject", "no-plan", "nicht-verstanden", "kein-weg", "abgelehnt",
                             "lesen-fehlt", "noch-nicht", "mehrdeutig"})
_AUSGANG_ANTWORT = frozenset({"hoeflichkeit", "hinweis", "easy-chat", "chat"})


def etage_aus(stufe: Any, weg: Any) -> str:
    """Die Etage, die entschieden hat. Zuerst die Stufe (aus der plan_id), dann der Weg."""
    for wert in (stufe, weg):
        name = str(wert or "")
        if name in _ETAGE_MUSTER:
            return "muster"
        if name in _ETAGE_PLANUNG:
            return "planung"
        if name in _ETAGE_EINORDNUNG:
            return "einordnung"
        if name in _ETAGE_GESPRAECH or (name and name.endswith(_GESPRAECH_ENDEN)):
            return "gespraech"
    return "unbekannt"


def ausgang_aus(weg: Any, ok: Any) -> str:
    """Wie der Satz ausging: rueckfrage, absage, fehler, angenommen, antwort oder erledigt."""
    name = str(weg or "")
    if name in _AUSGANG_RUECKFRAGE or name.endswith("-rueckfrage"):
        return "rueckfrage"
    if name in _AUSGANG_ABSAGE:
        return "absage"
    if ok is False or name == "fehler" or name.endswith("-fehler"):
        return "fehler"
    if name == "angenommen" or name.endswith("-gestartet"):
        return "angenommen"
    if name in _AUSGANG_ANTWORT:
        return "antwort"
    return "erledigt" if ok is True else "antwort"


def _kennung(space: Any) -> Optional[str]:
    """Bereichskennung der App zu einem Namen aus Registry, Antwort oder Reiter."""
    try:
        from core.antwort_ziel import app_bereich
        from core.verstehen import _ALIASE

        kennung = app_bereich(space)
        if kennung is None:
            return None
        return _ALIASE.get(kennung, kennung)
    except Exception:  # noqa: BLE001
        return None


def _bereich_aller_schritte(executed: Any) -> Optional[str]:
    """Der eine Bereich aller ausgefuehrten Schritte (auch misslungener), sonst ``None``."""
    if not isinstance(executed, Mapping) or not executed:
        return None
    try:
        from core.antwort_ziel import _space_des_schritts
    except Exception:  # noqa: BLE001
        return None
    bereiche = set()
    for schritt in executed.values():
        if not isinstance(schritt, Mapping):
            continue
        kennung = _kennung(_space_des_schritts(schritt))
        if kennung is None:
            try:
                from core.verstehen import faehigkeit_space

                kennung = faehigkeit_space(schritt.get("capability"))
            except Exception:  # noqa: BLE001
                kennung = None
        if kennung is None:
            return None
        bereiche.add(kennung)
    return bereiche.pop() if len(bereiche) == 1 else None


def bereich_bestimmen(daten: Mapping[str, Any], reiter: Optional[str]) -> Tuple[Optional[str], str]:
    """(Bereich, Quelle). Reihenfolge: ziel der Antwort, space der Antwort, Schritte, Reiter.

    Ereignis "Chat" (core/chat_ereignis.py): der Bereich ist der Reiter, aus dem der Satz kam.
    """
    if daten.get("weg") == "chat":
        kennung = reiter or _kennung(daten.get("space"))
        return (kennung, "reiter") if kennung else (None, "keiner")
    ziel = daten.get("ziel")
    if isinstance(ziel, Mapping):
        kennung = _kennung(ziel.get("space"))
        if kennung:
            return kennung, "ziel"
    kennung = _kennung(daten.get("space"))
    if kennung:
        return kennung, "antwort"
    kennung = _bereich_aller_schritte(daten.get("executed"))
    if kennung:
        return kennung, "schritte"
    if reiter:
        return reiter, "reiter"
    return None, "keiner"


def _weg_der_antwort(daten: Mapping[str, Any], status_code: int, routed_via: Any) -> str:
    """Derselbe Weg wie in der Spur (introspection._spur_je_satz)."""
    weg = daten.get("weg")
    if isinstance(weg, str) and weg:
        return weg[:60]
    if isinstance(routed_via, str) and routed_via:
        return routed_via[:60]
    return ("rueckfrage" if daten.get("rueckfrage") else "hinweis" if daten.get("hinweis")
            else "angenommen" if daten.get("pending") else "fehler" if status_code >= 400
            else "ohne-weg")


TEXT_MAX = 300  # wie Plan.intent im Graphen (DecisionGraph.upsert_plan)

# Entscheidung des Betreibers 01.12.2026: Was das Gehirn dem Nutzer zurueckgemeldet hat, wird an der
# Entscheidung festgehalten, fuer alle Bereiche. Bis dahin galt "Satzanfang ja, Antwort nie".
# Hinaus geht der Wortlaut nur in die lokale Ansicht (introspection._ansicht_darf_text), sonst nur
# die Laenge. Ergebnisse der einzelnen Schritte gehoeren weiterhin nicht dazu.
RUECKMELDUNG_MAX = 600
_RUECKMELDUNG_FELDER = ("final_text", "rueckfrage", "hinweis", "error")


def rueckmeldung_aus(daten: Any) -> Optional[str]:
    """Der Wortlaut, den der Nutzer zurueckbekommt: das erste Feld der Antwort, das ein nicht
    leerer Text ist (``final_text``, ``rueckfrage``, ``hinweis``, ``error``). Ungekuerzt.
    ``None``, wenn es keinen gibt. Wirft nie."""
    try:
        if not isinstance(daten, Mapping):
            return None
        for feld in _RUECKMELDUNG_FELDER:
            wert = daten.get(feld)
            if isinstance(wert, str) and wert.strip():
                return wert.strip()
        return None
    except Exception:  # noqa: BLE001
        return None


def _schritte(executed: Any) -> Tuple[Optional[str], int]:
    """(erste Faehigkeit, Anzahl Schritte) der ausgefuehrten Schritte."""
    if not isinstance(executed, Mapping):
        return None, 0
    erste = None
    for schritt in executed.values():
        if isinstance(schritt, Mapping) and isinstance(schritt.get("capability"), str) and schritt["capability"]:
            erste = schritt["capability"][:60]
            break
    return erste, len(executed)


def beschriftung(stufe: Any, faehigkeit: Any, schritte: Any) -> str:
    """Kurzname einer Entscheidung fuer die Ansicht: "abkuerzung-regex: bubble_list",
    "planer: 3 Schritte" oder nur die Stufe."""
    stufe = str(stufe or "?")
    if isinstance(schritte, int) and schritte > 1:
        return f"{stufe}: {schritte} Schritte"
    if isinstance(faehigkeit, str) and faehigkeit:
        return f"{stufe}: {faehigkeit}"
    return stufe


def wusste_aus(ereignis: Any) -> Dict[str, Any]:
    """Was das Gehirn ueber den Satz wusste (core/satz_ereignis.SatzEreignis), fuer die Ansicht:

        wusste            welche Teile des Ereignisses gefuellt waren, z. B. ["satz", "reiter"]
        eingabe_art       getippt | gesprochen | knopf | agent | unbekannt
        kontext_hinweise  Felder, die beim Lesen weggelassen wurden

    Nur feste Woerter und Feldnamen, nie Inhalt. Ohne Ereignis: ``wusste`` ist ``None`` ("nicht
    erfasst"), nicht die leere Liste ("wusste nichts"). Wirft nie.
    """
    leer: Dict[str, Any] = {"wusste": None, "eingabe_art": None, "kontext_hinweise": None}
    try:
        if ereignis is None:
            return leer
        fest = re.compile(r"^[a-z][a-z0-9_.]{0,39}$")
        return {
            "wusste": [t for t in ereignis.gefuellt() if isinstance(t, str) and fest.match(t)][:32],
            "eingabe_art": str(ereignis.eingabe.art),
            "kontext_hinweise": [h for h in ereignis.hinweise if isinstance(h, str) and fest.match(h)][:32],
        }
    except Exception:  # noqa: BLE001
        return leer


def eintrag_bauen(daten: Any, *, satz: Any = None, reiter: Any = None, laenge: Any = None,
                  dauer_ms: Any = None, routed_via: Any = None,
                  status_code: int = 200, stufen: Any = None,
                  ereignis: Any = None) -> Optional[Dict[str, Any]]:
    """Der Eintrag fuer einen Satz, oder ``None`` (keine trace_id). Satzanfang und, seit
    01.12.2026, die Rueckmeldung an den Nutzer (hoechstens ``RUECKMELDUNG_MAX`` Zeichen, dazu
    ihre echte Laenge). Ergebnisse der Schritte nie.

    ``stufen``: das Protokoll des Satzes aus core/stufen_protokoll.abholen(). Daraus entstehen
    die drei Listen stufen_etage/stufen_station/stufen_ms (leer ohne Protokoll)."""
    try:
        if not isinstance(daten, Mapping):
            return None
        trace_id = daten.get("trace_id")
        if not isinstance(trace_id, str) or not trace_id:
            return None
        reiter_kennung = _kennung(reiter) if isinstance(reiter, str) else None
        weg = _weg_der_antwort(daten, int(status_code or 200), routed_via)
        plan_id = daten.get("plan_id") if isinstance(daten.get("plan_id"), str) and daten.get("plan_id") else None
        bereich, quelle = bereich_bestimmen(daten, reiter_kennung)
        ok = daten.get("ok")
        faehigkeit, schritte = _schritte(daten.get("executed"))
        stufe = stufe_aus_plan(plan_id) or weg
        rueckmeldung = rueckmeldung_aus(daten)
        # Das Protokoll darf die Entscheidung nie kosten: geht es schief, bleiben die Listen leer.
        try:
            from core import stufen_protokoll as _sp

            stufen_listen = _sp.listen(
                stufen, entschied=etage_aus(stufe, weg), stufe=stufe, reiter=reiter_kennung,
                bereich=bereich, ausgang=ausgang_aus(weg, ok if isinstance(ok, bool) else None),
                faehigkeit=faehigkeit, schritte=schritte, executed=daten.get("executed"))
        except Exception:  # noqa: BLE001
            stufen_listen = {"stufen_etage": [], "stufen_station": [], "stufen_ms": []}
        return {
            **stufen_listen,
            **wusste_aus(ereignis),
            "trace_id": trace_id,
            "ts": time.time(),
            # Schritt 2c: die Sitzung der App, damit der Verlauf je Sitzung lesbar ist.
            "sitzung": getattr(ereignis, "sitzung", None) if ereignis is not None else None,
            "reiter": reiter_kennung,
            "laenge": int(laenge) if isinstance(laenge, int) and laenge >= 0 else None,
            "weg": weg,
            "stufe": stufe,
            "ok": ok if isinstance(ok, bool) else None,
            "dauer_ms": int(dauer_ms) if isinstance(dauer_ms, (int, float)) and dauer_ms >= 0 else None,
            "bereich": bereich,
            "bereich_quelle": quelle,
            "plan_id": plan_id,
            "text": satz[:TEXT_MAX] if isinstance(satz, str) and satz.strip() else None,
            "faehigkeit": faehigkeit,
            "schritte": schritte,
            "rueckmeldung": rueckmeldung[:RUECKMELDUNG_MAX] if rueckmeldung else None,
            "rueckmeldung_laenge": len(rueckmeldung) if rueckmeldung else None,
        }
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[entscheidung] Eintrag nicht gebaut: {type(e).__name__}: {e}")
        return None


class Schreiber:
    """Ein Faden, eine begrenzte Warteschlange. ``melden`` blockiert nie."""

    def __init__(self, graph: Any, maxsize: int = WARTESCHLANGE_MAX) -> None:
        self._graph = graph
        self._schlange: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=maxsize)
        # geschrieben = von Neo4j bestaetigt; nur_spiegel = Neo4j nicht verbunden, der Eintrag
        # steht nur im Speicher-Spiegel des Gehirns (geht beim Neustart verloren).
        self.zaehler = {"gemeldet": 0, "geschrieben": 0, "nur_spiegel": 0, "verworfen": 0,
                        "fehler": 0}
        self._faden: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _starten(self) -> None:
        with self._lock:
            if self._faden is None or not self._faden.is_alive():
                self._faden = threading.Thread(target=self._schleife, name="EntscheidungGraph", daemon=True)
                self._faden.start()

    def melden(self, eintrag: Dict[str, Any]) -> bool:
        """True = angenommen. Volle Schlange: verworfen und gezaehlt."""
        try:
            self._schlange.put_nowait(eintrag)
        except queue.Full:
            self.zaehler["verworfen"] += 1
            return False
        self.zaehler["gemeldet"] += 1
        self._starten()
        return True

    def einen_schreiben(self, eintrag: Dict[str, Any]) -> bool:
        try:
            bestaetigt = self._graph.upsert_entscheidung(eintrag, timeout_s=zeitgrenze_s())
            if bestaetigt is True:
                self.zaehler["geschrieben"] += 1
                return True
            self.zaehler["nur_spiegel"] += 1
            return False
        except Exception as e:  # noqa: BLE001
            self.zaehler["fehler"] += 1
            logger.debug(f"[entscheidung] Schreiben fehlgeschlagen: {type(e).__name__}: {e}")
            return False

    def _schleife(self) -> None:
        while True:
            eintrag = self._schlange.get()
            try:
                self.einen_schreiben(eintrag)
            finally:
                self._schlange.task_done()

    def warten(self, zeit_s: float = 2.0) -> bool:
        """Nur fuer Tests: wartet, bis die Schlange leer ist."""
        ende = time.time() + zeit_s
        while time.time() < ende:
            if self._schlange.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return False


_SCHREIBER: Dict[int, Schreiber] = {}
_SCHREIBER_LOCK = threading.Lock()


def schreiber_fuer(graph: Any) -> Schreiber:
    with _SCHREIBER_LOCK:
        schreiber = _SCHREIBER.get(id(graph))
        if schreiber is None or schreiber._graph is not graph:
            schreiber = Schreiber(graph)
            _SCHREIBER[id(graph)] = schreiber
        return schreiber


def melden(graph: Any, eintrag: Optional[Dict[str, Any]]) -> bool:
    """Meldet einen Satz an den Graphen. Wirft nie, blockiert nie."""
    try:
        if not an() or graph is None or eintrag is None or not hasattr(graph, "upsert_entscheidung"):
            return False
        return schreiber_fuer(graph).melden(eintrag)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[entscheidung] melden uebersprungen: {type(e).__name__}: {e}")
        return False


def zaehler(graph: Any) -> Dict[str, Any]:
    """Zaehler des Schreibers und Zustand der Datenbank (fuer /api/decision_graph/stats).

    ``zustand``: "verbunden" (Neo4j bestaetigt jeden Eintrag) oder "nicht_verbunden" (nur der
    Speicher-Spiegel; ``grund`` nennt den Verbindungsfehler)."""
    try:
        with _SCHREIBER_LOCK:
            schreiber = _SCHREIBER.get(id(graph))
        out: Dict[str, Any] = dict(schreiber.zaehler) if schreiber is not None else {}
        verbunden = bool(getattr(graph, "_connected", False))
        out["zustand"] = "verbunden" if verbunden else "nicht_verbunden"
        if not verbunden:
            out["grund"] = getattr(graph, "_connect_error", None) or "nicht eingeschaltet"
        return out
    except Exception:  # noqa: BLE001
        return {}

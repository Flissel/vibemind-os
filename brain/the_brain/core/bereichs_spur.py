"""Die Bereichs-Spur: was der Agent des angesprochenen Bereichs aus einem Satz gemacht hat.

Entwurf 01.12.2026, Abschnitt 5.5. Bis dahin stand im Entscheidungsgraphen nur, dass ein Bereich
einen Auftrag angenommen hat; was danach geschah, stand nirgends (gezaehlt: kein einziger
Werkzeugaufruf eines Agenten, 118 von 626 Saetzen endeten bei "angenommen"). Jeder Bereich hat
dafuer sein eigenes Format oder gar keines. Dieses Modul ist das eine gemeinsame:

    spur     auftrag_id, bereich, agent, stand, quelle, begonnen, beendet, ergebnis,
             ergebnis_laenge, schritte, schritte_gesamt
    schritt  nr, zeit, art, ok, dauer_ms, meldung

``schritte`` ist ``None``, wenn der Bereich keine gemeldet hat ("nicht gemeldet"), und eine
leere Liste, wenn es keine gab. Das ist nicht dasselbe, und die Ansicht sagt es verschieden.

Nie in die Spur gehoeren: Eingaben und Ergebnisse einzelner Werkzeugaufrufe, was am Desktop
getippt oder angeklickt wurde, der Inhalt geaenderter Ideen, Dateinamen und Befehle aus Coding.
Die Bauer unten lesen diese Felder gar nicht erst.

Die Bauer sind rein: kein Netz, kein Graph. ``melden`` und ``uebergabe_melden`` reichen eine
fertige Spur an den Entscheidungsgraphen weiter, ohne den Aufrufer aufzuhalten. Nichts hier wirft.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

STAENDE = ("offen", "laeuft", "fertig", "gescheitert")
QUELLEN = ("auftragstabelle", "desktop_aufgabenbuch", "coding_dienst", "ideen_aenderungen")
MAX_SCHRITTE = 60
MAX_MELDUNG = 200
MAX_ERGEBNIS = 600
MAX_KENNUNG = 80

# Status der Tabelle brain_agent_auftraege -> Stand der Spur.
_STAND_AUS_STATUS = {"offen": "offen", "laeuft": "laeuft", "fertig": "fertig",
                     "fehler": "gescheitert", "abgelehnt": "gescheitert", "abgelaufen": "gescheitert"}


def _kennung(wert: Any) -> str:
    return wert.strip()[:MAX_KENNUNG] if isinstance(wert, str) else ""


def _text(wert: Any) -> Optional[str]:
    return wert.strip() if isinstance(wert, str) and wert.strip() else None


def _zahl(wert: Any) -> Optional[float]:
    return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else None


def sekunden(wert: Any) -> Optional[float]:
    """Zeitstempel als Sekunden seit 1970, aus einer Zahl oder einem ISO-Text. Sonst ``None``."""
    zahl = _zahl(wert)
    if zahl is not None:
        return zahl
    if not isinstance(wert, str) or not wert.strip():
        return None
    try:
        return datetime.fromisoformat(wert.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def stand_aus_auftrag(status: Any) -> str:
    return _STAND_AUS_STATUS.get(status if isinstance(status, str) else "", "offen")


def schritt(nr: Any, art: Any, *, zeit: Any = None, ok: Any = None, dauer_ms: Any = None,
            meldung: Any = None) -> Dict[str, Any]:
    """Ein Schritt des Agenten, immer mit denselben Schluesseln."""
    dauer = _zahl(dauer_ms)
    wort = _text(meldung)
    return {
        "nr": int(nr) if isinstance(nr, int) and not isinstance(nr, bool) else None,
        "zeit": sekunden(zeit),
        "art": _kennung(art),
        "ok": ok if isinstance(ok, bool) else None,
        "dauer_ms": int(round(dauer)) if dauer is not None and dauer >= 0 else None,
        "meldung": wort[:MAX_MELDUNG] if wort else None,
    }


def _schritte(roh: Any) -> Optional[List[Dict[str, Any]]]:
    """Nur brauchbare Schritte (mit Nummer und Art), neu gebaut - fremde Felder fallen weg."""
    if not isinstance(roh, list):
        return None
    out = []
    for s in roh:
        if not isinstance(s, dict):
            continue
        neu = schritt(s.get("nr"), s.get("art"), zeit=s.get("zeit"), ok=s.get("ok"),
                      dauer_ms=s.get("dauer_ms"), meldung=s.get("meldung"))
        if neu["nr"] is not None and neu["art"]:
            out.append(neu)
    return out


def spur(*, auftrag_id: Any, bereich: Any, agent: Any, stand: Any, quelle: Any, begonnen: Any = None,
         beendet: Any = None, ergebnis: Any = None, schritte: Any = None) -> Dict[str, Any]:
    """Eine Bereichs-Spur, immer mit denselben Schluesseln und innerhalb der Grenzen."""
    alle = _schritte(schritte)
    wort = _text(ergebnis)
    return {
        "auftrag_id": _kennung(auftrag_id),
        "bereich": _kennung(bereich),
        "agent": _kennung(agent),
        "stand": stand if stand in STAENDE else "offen",
        "quelle": quelle if quelle in QUELLEN else "auftragstabelle",
        "begonnen": sekunden(begonnen),
        "beendet": sekunden(beendet),
        "ergebnis": wort[:MAX_ERGEBNIS] if wort else None,
        "ergebnis_laenge": len(wort) if wort else None,
        "schritte": alle[:MAX_SCHRITTE] if alle is not None else None,
        "schritte_gesamt": len(alle) if alle is not None else None,
    }


# ── An den Graphen melden ─────────────────────────────────────────────────────────────────

MELDE_ZEIT_S = 1.0


def melden(graph: Any, trace_id: Any, eine_spur: Any) -> None:
    """Haengt eine Spur unter die Entscheidung des Satzes (DecisionGraph.upsert_bereichs_spur).
    Wartet hoechstens ``MELDE_ZEIT_S``; geschrieben wird immer, notfalls spaeter im Hintergrund.
    Ohne Graph, Satz-Kennung oder Auftragskennung passiert nichts. Wirft nie."""
    try:
        if graph is None or not hasattr(graph, "upsert_bereichs_spur"):
            return
        if not isinstance(trace_id, str) or not trace_id:
            return
        if not isinstance(eine_spur, dict) or not eine_spur.get("auftrag_id"):
            return
        from core import frist

        frist.mit_frist(lambda: graph.upsert_bereichs_spur(trace_id, eine_spur), MELDE_ZEIT_S,
                        name="bereichs_spur", immer=True)
    except Exception:  # noqa: BLE001
        pass


def uebergabe_melden(graph: Any, trace_id: Any, *, auftrag_id: Any, bereich: Any, agent: Any,
                     stand: str = "offen") -> None:
    """Die Uebergabe an einen Bereich festhalten: eine Spur ohne Schritte und ohne Ergebnis.
    Bis hierher stand von einem angenommenen Auftrag gar nichts im Graph."""
    melden(graph, trace_id, spur(auftrag_id=auftrag_id, bereich=bereich, agent=agent, stand=stand,
                                 quelle="auftragstabelle", begonnen=time.time()))

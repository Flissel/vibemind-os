"""Das Gehirn ergaenzt das Ereignis eines Satzes, BEVOR es den Weg waehlt (Gehirn-Plan, Schritt 2c).

Fuenf Teile von ``core/satz_ereignis.SatzEreignis``, alle ohne Text - nur Kennungen und Zahlen:

    verlauf            die letzten Saetze dieser Sitzung: Weg, Bereich, Ausgang (Entscheidungs-Graph)
    offen              wartet eine Rueckfrage, laufende Auftraege je Bereich (Auftragstabelle)
    zuletzt_geaendert  die letzten Aenderungen in der offenen Bubble (Aenderungsprotokoll der Ideen)
    kandidaten         die besten Ziele der Weiche, dazu der im Satz genannte Bereich
    erinnerung         aehnliche fruehere Entscheidungen mit Ausgang

Am Zuordnen aendert das nichts: das Ereignis wird nur vollstaendiger. Genutzt wird es ab
Schritt 4 (Schnellspur mit Kontext) und 5 (Denkspur).

Zeitgrenze: Alle Quellen laufen nebeneinander und haben zusammen ``SATZ_ERGAENZEN_ZEIT_S``
(Vorgabe 0,3 s; am 29.11.2026 vom Betreiber so gewaehlt, damit die Kandidaten der Weiche meist da sind). Was dann nicht da ist, bleibt leer und steht als Hinweis im Ereignis:

    <teil>.zeit     nicht rechtzeitig fertig
    <teil>.fehler   Quelle nicht lesbar
    <teil>.belegt   der vorige Aufruf dieser Quelle laeuft noch; kein zweiter daneben

Ein Faden laesst sich nicht abbrechen: eine zu langsame Quelle rechnet zu Ende, ihr Ergebnis
wird verworfen. Deshalb ``belegt`` - so stauen sich bei einer haengenden Quelle keine Faeden.

Gemessen am 29.11.2026 im laufenden Gehirn (nur Zeiten): Verlauf 1 ms, Auftraege 3 bis 5 ms,
Aenderungen 3 bis 16 ms, Weiche im Mittel 133 ms (jeder zehnte Satz ueber 276 ms). Die
Erinnerung ist nicht gemessen.

Schalter: ``SATZ_ERGAENZEN=0`` schaltet alles ab. Wirft nie; der Satz laeuft immer weiter.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

logger = logging.getLogger("brain.satz_ergaenzen")

VERLAUF_MAX = 3
AENDERUNGEN_MAX = 5
KANDIDATEN_MAX = 12
MUSTER_MAX = 6
WEICHE_MAX = 5
ERINNERUNG_MAX = 3
AUFTRAEGE_MAX = 50
TEILE = ("verlauf", "offen", "zuletzt_geaendert", "kandidaten", "erinnerung")
# Schritt 4a: die Muster-Treffer sind eine eigene, schnelle Quelle. Ihr Ergebnis steht mit den
# Kandidaten der Weiche im selben Feld ``kandidaten``, vorn. So gehen sie nicht verloren, wenn die
# Weiche zu spaet kommt.
MUSTER = "muster"
QUELLEN = TEILE + (MUSTER,)

_VORGANG = {"INSERT": "neu", "UPDATE": "geaendert", "DELETE": "geloescht"}

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="satz-ergaenzen")
_BELEGT: set = set()
_SPERRE = threading.Lock()
# je Teil: wie oft er da war, zu spaet kam, scheiterte oder belegt war, und die letzte Dauer
zaehler: Dict[str, Dict[str, int]] = {t: {"da": 0, "zeit": 0, "fehler": 0, "belegt": 0, "letzte_ms": -1}
                                      for t in QUELLEN}
# Schritt 4a: bei wie vielen Saetzen mehr als ein Muster passte
zaehler[MUSTER]["mehrfach"] = 0


def an() -> bool:
    return os.environ.get("SATZ_ERGAENZEN", "1") not in ("0", "false", "False")


def zeitgrenze_s() -> float:
    try:
        return min(2.0, max(0.01, float(os.environ.get("SATZ_ERGAENZEN_ZEIT_S", "0.3"))))
    except ValueError:
        return 0.3


# ── Die Quellen ───────────────────────────────────────────────────────────

def verlauf_lesen(graph: Any, sitzung: str, jetzt: Optional[float] = None) -> List[Dict[str, Any]]:
    """Die letzten Saetze der Sitzung aus dem Entscheidungs-Graphen, ohne Text."""
    from core.entscheidung_graph import ausgang_aus

    jetzt = time.time() if jetzt is None else jetzt
    zeilen = graph.verlauf_der_sitzung(sitzung, limit=VERLAUF_MAX, timeout_s=zeitgrenze_s())
    out = []
    for z in zeilen or []:
        if not isinstance(z, Mapping):
            continue
        ts = z.get("ts")
        ok = z.get("ok")
        out.append({
            "spur": z.get("spur"), "weg": z.get("weg"), "bereich": z.get("bereich"),
            "vor_s": round(max(0.0, jetzt - ts), 1) if isinstance(ts, (int, float)) else None,
            "ausgang": ausgang_aus(z.get("weg"), ok if isinstance(ok, bool) else None),
        })
    return out[:VERLAUF_MAX]


def offen_lesen(tabelle: Any = None) -> Dict[str, Any]:
    """Wartet eine Rueckfrage, und wie viele Auftraege laufen je Bereich.

    Der Gespraechszustand liegt einmal je Prozess, nicht je Sitzung: ``rueckfrage`` sagt nur,
    DASS etwas wartet. Ohne Auftragstabelle (Schalter aus, kein Schluessel) bleibt die Zaehlung leer.
    """
    from core import hoeflichkeit
    from core.verstehen import faehigkeit_space

    out: Dict[str, Any] = {"rueckfrage": "offen" if hoeflichkeit.etwas_offen() else None, "auftraege": {}}
    if tabelle is None:
        from core import agent_auftraege as aa

        if not aa.AGENT_AUFTRAEGE_ENABLED:
            return out
        tabelle = aa.tabelle_aus_umgebung()
    for zeile in tabelle.offene_faehigkeiten(limit=AUFTRAEGE_MAX) or []:
        faehigkeit = zeile.get("capability") if isinstance(zeile, Mapping) else None
        bereich = faehigkeit_space(faehigkeit) or "unbekannt"
        out["auftraege"][bereich] = out["auftraege"].get(bereich, 0) + 1
    return out


def _protokoll_zugang() -> Optional[Tuple[str, str]]:
    """(Adresse, Schluessel) des Aenderungsprotokolls, oder ``None``, wenn es nicht eingerichtet
    ist. Dann wird gar nicht erst nachgeschlagen (kein Hinweis)."""
    try:
        from urllib.parse import urlsplit

        from core.config import get_secret

        basis = os.environ.get("SUPABASE_URL", "")
        teile = urlsplit(basis)
        schluessel = (get_secret("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if teile.scheme not in {"http", "https"} or not teile.hostname or teile.username or teile.query:
            return None
        return (basis, schluessel) if schluessel else None
    except Exception:  # noqa: BLE001
        return None


def aenderungen_lesen(bubble_id: str, http: Any = None, jetzt: Optional[float] = None) -> List[Dict[str, Any]]:
    """Die letzten Aenderungen an Karten der Bubble: Karte, Art, Alter. Nie ein Titel oder Text -
    die Abfrage holt ``vorher`` und ``nachher`` gar nicht erst."""
    from core.zurueck_vorsicht import _zeitpunkt

    zugang = _protokoll_zugang()
    if zugang is None:
        raise RuntimeError("Aenderungsprotokoll nicht eingerichtet")
    basis, schluessel = zugang
    if http is None:
        import requests as http
    wert = '"' + str(bubble_id).replace('"', "") + '"'
    antwort = http.get(
        f"{basis.rstrip('/')}/rest/v1/ideen_aenderungen",
        params={"select": "erstellt_am,vorgang,zeilen_id",
                "or": f"(nachher->>linked_idea_id.eq.{wert},vorher->>linked_idea_id.eq.{wert})",
                "zurueckgenommen_am": "is.null", "order": "id.desc", "limit": str(AENDERUNGEN_MAX)},
        headers={"apikey": schluessel, "Authorization": f"Bearer {schluessel}"},
        timeout=2, allow_redirects=False)
    if antwort.status_code >= 300:
        raise RuntimeError(f"Aenderungsprotokoll: Status {antwort.status_code}")
    jetzt = time.time() if jetzt is None else jetzt
    out = []
    for z in antwort.json() or []:
        if not isinstance(z, Mapping):
            continue
        ts = _zeitpunkt(z.get("erstellt_am"))
        out.append({"karte_id": z.get("zeilen_id"), "art": _VORGANG.get(str(z.get("vorgang")), None),
                    "vor_s": round(max(0.0, jetzt - ts), 1) if ts is not None else None})
    return out[:AENDERUNGEN_MAX]


def muster_lesen(satz: str, kontext: Any = None, router: Any = None) -> List[Dict[str, Any]]:
    """Alle festen Wege, die auf den Satz passen (core/muster_mitlauf.py), in der Reihenfolge der
    Kette: der erste ist der, den die Kette heute nimmt. Nur befragt, nichts ausgefuehrt."""
    from core import muster_mitlauf

    out = []
    for rang, t in enumerate(muster_mitlauf.treffer(satz, kontext, router)[:MUSTER_MAX], start=1):
        out.append({"quelle": "muster", "bereich": t.get("bereich"), "faehigkeit": t.get("faehigkeit"),
                    "rang": rang})
    return out


def kandidaten_lesen(satz: str, reiter: Optional[str], weiche: Any = None) -> List[Dict[str, Any]]:
    """Moegliche Ziele: der im Satz genannte Bereich, dann die besten der Weiche mit Punkten.
    Die Weiche rechnet hier dasselbe wie im Schatten, nur vor der Wahl."""
    from core.verstehen import genannter_space

    out: List[Dict[str, Any]] = []
    genannt = genannter_space(satz)
    if genannt:
        out.append({"quelle": "name", "bereich": genannt})
    if weiche is None:
        from core import weiche as weiche_modul

        if not weiche_modul.an():
            return out
        weiche = weiche_modul.schatten().weiche
    vorschlag = weiche.bewerten(satz, reiter)
    for rang, k in enumerate((vorschlag.get("kandidaten") or [])[:WEICHE_MAX], start=1):
        if isinstance(k, Mapping):
            out.append({"quelle": "weiche", "bereich": k.get("bereich"), "faehigkeit": k.get("faehigkeit"),
                        "punkte": k.get("punkte"), "rang": rang})
    return out


def erinnerung_lesen(satz: str, kg: Any) -> List[Dict[str, Any]]:
    """Aehnliche fruehere Entscheidungen: erste Faehigkeit, ihr Bereich, Ausgang, Naehe. Der Satz
    von damals bleibt im Gedaechtnis und geht nicht ins Ereignis."""
    from core import decision_recall
    from core.verstehen import faehigkeit_space

    out = []
    for r in decision_recall.recall(satz, kg, k=ERINNERUNG_MAX) or []:
        kette = r.get("capability_chain") if isinstance(r, Mapping) else None
        erste = kette[0] if isinstance(kette, list) and kette and isinstance(kette[0], str) else None
        naehe = r.get("score")
        out.append({"faehigkeit": erste, "bereich": faehigkeit_space(erste) if erste else None,
                    "ausgang": r.get("outcome"),
                    "naehe": round(float(naehe), 4) if isinstance(naehe, (int, float)) else None})
    return out[:ERINNERUNG_MAX]


def quellen_bauen(ereignis: Any, *, graph: Any = None, kg: Any = None, kontext: Any = None,
                  router: Any = None) -> Dict[str, Callable[[], Any]]:
    """Welche Teile fuer diesen Satz nachgeschlagen werden. Was keinen Sinn hat, fehlt ganz
    (kein Hinweis): Verlauf ohne Sitzung, Aenderungen ohne offene Bubble, Kandidaten ohne Satz."""
    quellen: Dict[str, Callable[[], Any]] = {}
    try:
        sitzung, satz = ereignis.sitzung, ereignis.satz
        reiter = ereignis.ort.reiter
        bubble_id = ereignis.ort.bubble.id if ereignis.ort.bubble else None
        if sitzung and graph is not None and hasattr(graph, "verlauf_der_sitzung"):
            quellen["verlauf"] = lambda: verlauf_lesen(graph, sitzung)
        quellen["offen"] = offen_lesen
        if bubble_id and _protokoll_zugang() is not None:
            quellen["zuletzt_geaendert"] = lambda: aenderungen_lesen(bubble_id)
        if satz:
            # eine Kopie: die Kette veraendert den Kontext der App unterwegs
            import copy

            eigener = copy.deepcopy(kontext) if isinstance(kontext, dict) else None
            quellen[MUSTER] = lambda: muster_lesen(satz, eigener, router)
            quellen["kandidaten"] = lambda: kandidaten_lesen(satz, reiter)
            if kg is not None and getattr(kg, "client", None):
                quellen["erinnerung"] = lambda: erinnerung_lesen(satz, kg)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[ergaenzen] Quellen nicht gebaut: {type(e).__name__}")
    return quellen


# ── Ergaenzen mit Zeitgrenze ──────────────────────────────────────────────

def _pruefen(teil: str, wert: Any) -> Any:
    """Der Wert einer Quelle als geprueftes Stueck des Ereignisses. Was kein Feld des Vertrags
    ist, faellt weg (die Modelle kennen keinen Text)."""
    from core import satz_ereignis as se

    if teil == "offen":
        roh = wert if isinstance(wert, Mapping) else {}
        auftraege = {}
        for bereich, zahl in (roh.get("auftraege") or {}).items():
            if se._kennung(bereich) and isinstance(zahl, int) and not isinstance(zahl, bool) and zahl > 0:
                auftraege[se._kennung(bereich)] = zahl
        return se.Offen.model_validate({"rueckfrage": roh.get("rueckfrage"), "auftraege": auftraege})
    modell, grenze = {"verlauf": (se.VerlaufEintrag, VERLAUF_MAX),
                      MUSTER: (se.Kandidat, MUSTER_MAX),
                      "zuletzt_geaendert": (se.Aenderung, AENDERUNGEN_MAX),
                      "kandidaten": (se.Kandidat, KANDIDATEN_MAX),
                      "erinnerung": (se.Erinnerung, ERINNERUNG_MAX)}[teil]
    return [modell.model_validate(x) for x in (wert or []) if isinstance(x, Mapping)][:grenze]


def _laufen(teil: str, quelle: Callable[[], Any]) -> Tuple[Any, int]:
    beginn = time.monotonic()
    try:
        return quelle(), int((time.monotonic() - beginn) * 1000)
    finally:
        zaehler[teil]["letzte_ms"] = int((time.monotonic() - beginn) * 1000)
        with _SPERRE:
            _BELEGT.discard(teil)


def ergaenzen(ereignis: Any, quellen: Mapping[str, Callable[[], Any]],
              zeit_s: Optional[float] = None) -> Any:
    """Das Ereignis mit allem, was die Quellen in der Zeitgrenze liefern. Der Rest steht als
    Hinweis darin. Gibt bei jedem Fehler das Ereignis unveraendert zurueck."""
    try:
        if ereignis is None or not quellen:
            return ereignis
        zeit_s = zeitgrenze_s() if zeit_s is None else zeit_s
        hinweise: List[str] = []
        laeufe = {}
        for teil, quelle in quellen.items():
            if teil not in QUELLEN:
                continue
            with _SPERRE:
                belegt = teil in _BELEGT
                if not belegt:
                    _BELEGT.add(teil)
            if belegt:
                zaehler[teil]["belegt"] += 1
                hinweise.append(f"{teil}.belegt")
                continue
            try:
                laeufe[teil] = _POOL.submit(_laufen, teil, quelle)
            except Exception:  # noqa: BLE001 - z. B. beim Herunterfahren
                with _SPERRE:
                    _BELEGT.discard(teil)
                zaehler[teil]["fehler"] += 1
                hinweise.append(f"{teil}.fehler")
        wait(list(laeufe.values()), timeout=zeit_s)
        neu: Dict[str, Any] = {}
        for teil, lauf in laeufe.items():
            if not lauf.done():
                zaehler[teil]["zeit"] += 1
                hinweise.append(f"{teil}.zeit")
                continue
            try:
                wert, _ms = lauf.result()
                neu[teil] = _pruefen(teil, wert)
                zaehler[teil]["da"] += 1
            except Exception as e:  # noqa: BLE001
                zaehler[teil]["fehler"] += 1
                hinweise.append(f"{teil}.fehler")
                logger.debug(f"[ergaenzen] {teil}: {type(e).__name__}")
        # Muster zuerst, dann der genannte Bereich und die Weiche; alles im Feld kandidaten.
        muster = neu.pop(MUSTER, None)
        if muster is not None:
            if len(muster) > 1:
                zaehler[MUSTER]["mehrfach"] += 1
            if muster or "kandidaten" in neu:
                neu["kandidaten"] = (list(muster) + list(neu.get("kandidaten") or []))[:KANDIDATEN_MAX]
        if hinweise:
            neu["hinweise"] = sorted(set(list(ereignis.hinweise) + hinweise))
        return ereignis.model_copy(update=neu) if neu else ereignis
    except Exception as e:  # noqa: BLE001 - der Satz laeuft immer weiter
        logger.debug(f"[ergaenzen] uebersprungen: {type(e).__name__}")
        return ereignis

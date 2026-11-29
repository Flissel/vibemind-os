"""Messlatte (Gehirn-Plan 29.11.2026, Schritt 1): Urteil des Betreibers je Satz und die Zahlen dazu.

1a  Der Betreiber markiert in der Etagen-Ansicht einen Satz als "richtig" oder "falsch"; bei
    "falsch" nennt er den Bereich, in den der Satz gehoert haette. Das Urteil steht
      * in ``data/urteile.jsonl`` (die Quelle: ueberlebt Neustart und das Aufraeumen des Graphen),
      * am Entscheidungsknoten (nur zur Anzeige: urteil, soll_bereich).
1b  ``zahlen`` rechnet daraus die Trefferquote und aus den Entscheidungen die Zeiten je Etage.

Die Datei liegt lokal im Datenordner des Gehirns (``data/*.jsonl`` ist in Git ausgenommen). Eine
Zeile traegt den Satzanfang, damit daraus spaeter der Katalog wird (Schritt 1c); der Text verlaesst
den Rechner nicht und geht in keine Antwort dieses Moduls. Die Datei hat eine feste Groessengrenze:
wird sie ueberschritten, bleiben die neuesten Zeilen.

Je Satz zaehlt das letzte Urteil. Ein leeres Urteil nimmt es zurueck.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

logger = logging.getLogger("brain.urteil")

URTEILE = ("richtig", "falsch")
MAX_BYTES_VORGABE = 5 * 1024 * 1024
_SPUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{2,79}$")
_KENNUNG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,47}$")
_LOCK = threading.Lock()


def pfad() -> Path:
    eigener = os.environ.get("URTEILE_PFAD", "").strip()
    return Path(eigener) if eigener else Path(__file__).resolve().parent.parent / "data" / "urteile.jsonl"


def max_bytes() -> int:
    try:
        return max(10_000, int(os.environ.get("URTEILE_MAX_BYTES", MAX_BYTES_VORGABE)))
    except ValueError:
        return MAX_BYTES_VORGABE


class Ungueltig(ValueError):
    """Eingabe passt nicht (falsche Kennung, unbekanntes Urteil)."""


def pruefen(trace_id: Any, urteil: Any, soll_bereich: Any = None, soll_faehigkeit: Any = None,
            bereiche: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Geprueftes Urteil oder ``Ungueltig``. ``bereiche``: erlaubte Kennungen, wenn bekannt."""
    if not isinstance(trace_id, str) or not _SPUR.match(trace_id):
        raise Ungueltig("trace_id")
    urteil = "" if urteil is None else urteil
    if urteil not in URTEILE + ("",):
        raise Ungueltig("urteil")
    soll_b = soll_bereich if isinstance(soll_bereich, str) and soll_bereich else None
    soll_f = soll_faehigkeit if isinstance(soll_faehigkeit, str) and soll_faehigkeit else None
    if urteil != "falsch":
        soll_b = soll_f = None          # ein Soll gibt es nur zu "falsch"
    if soll_b is not None:
        erlaubt = set(bereiche) if bereiche is not None else None
        if not _KENNUNG.match(soll_b) or (erlaubt is not None and soll_b not in erlaubt):
            raise Ungueltig("soll_bereich")
    if soll_f is not None and not _KENNUNG.match(soll_f):
        raise Ungueltig("soll_faehigkeit")
    return {"trace_id": trace_id, "urteil": urteil, "soll_bereich": soll_b, "soll_faehigkeit": soll_f}


_SCHNAPPSCHUSS = ("weg", "stufe", "ok", "dauer_ms", "bereich", "reiter", "faehigkeit", "schritte",
                  "bereich_quelle", "text")


def speichern(urteil: Mapping[str, Any], entscheidung: Optional[Mapping[str, Any]] = None,
              datei: Optional[Path] = None) -> Dict[str, Any]:
    """Haengt das Urteil an die Datei. ``entscheidung``: was das Gehirn zu dem Satz entschieden
    hatte (Schnappschuss fuer den Katalog), darf fehlen. Gibt die geschriebene Zeile zurueck."""
    zeile: Dict[str, Any] = {"trace_id": urteil["trace_id"], "ts": time.time(),
                             "urteil": urteil.get("urteil") or "",
                             "soll_bereich": urteil.get("soll_bereich"),
                             "soll_faehigkeit": urteil.get("soll_faehigkeit")}
    if isinstance(entscheidung, Mapping):
        zeile["entscheidung"] = {k: entscheidung.get(k) for k in _SCHNAPPSCHUSS if entscheidung.get(k) is not None}
        if entscheidung.get("ts") is not None:
            zeile["entscheidung"]["ts"] = entscheidung.get("ts")
    ziel = Path(datei or pfad())
    with _LOCK:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        with ziel.open("a", encoding="utf-8") as f:
            f.write(json.dumps(zeile, ensure_ascii=False, default=str) + "\n")
        _kuerzen(ziel)
    return zeile


def _kuerzen(ziel: Path) -> None:
    """Ueber der Groessengrenze: die neuere Haelfte der Zeilen behalten."""
    try:
        if ziel.stat().st_size <= max_bytes():
            return
        zeilen = ziel.read_text(encoding="utf-8").splitlines()
        behalten = zeilen[len(zeilen) // 2:]
        neu = ziel.with_suffix(ziel.suffix + ".neu")
        neu.write_text("\n".join(behalten) + "\n", encoding="utf-8")
        os.replace(neu, ziel)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[urteil] Kuerzen uebersprungen: {type(e).__name__}")


def lesen(datei: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Das geltende Urteil je Satz (das letzte gewinnt; zurueckgenommene fehlen)."""
    ziel = Path(datei or pfad())
    aktuell: Dict[str, Dict[str, Any]] = {}
    try:
        if not ziel.exists():
            return aktuell
        with _LOCK, ziel.open("r", encoding="utf-8") as f:
            for roh in f:
                try:
                    z = json.loads(roh)
                except Exception:  # noqa: BLE001
                    continue
                spur = z.get("trace_id") if isinstance(z, dict) else None
                if not isinstance(spur, str):
                    continue
                if z.get("urteil") in URTEILE:
                    aktuell[spur] = z
                else:
                    aktuell.pop(spur, None)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[urteil] Lesen fehlgeschlagen: {type(e).__name__}")
    return aktuell


def _mittel(werte: List[float]) -> Optional[int]:
    return int(round(sum(werte) / len(werte))) if werte else None


def zahlen(urteile: Mapping[str, Mapping[str, Any]], entscheidungen: Iterable[Mapping[str, Any]],
           seit_ts: Optional[float] = None) -> Dict[str, Any]:
    """Die Tafel der Messlatte. Nur Zaehlungen und Kennungen, nie Text.

    ``urteile``: aus ``lesen``. ``entscheidungen``: Zeilen mit weg, stufe, ok, dauer_ms, bereich,
    stufen_etage, stufen_ms (DecisionGraph.entscheidungen_messlatte), ohne Satztext.
    """
    from core.entscheidung_graph import ausgang_aus, etage_aus

    # ── Trefferquote aus den Urteilen ────────────────────────────────────
    richtig = falsch = 0
    je_bereich: Dict[str, Counter] = defaultdict(Counter)
    je_art: Dict[str, Counter] = defaultdict(Counter)
    verwechslung: Counter = Counter()
    for u in urteile.values():
        if seit_ts is not None and float(u.get("ts") or 0) < seit_ts:
            continue
        ent = u.get("entscheidung") if isinstance(u.get("entscheidung"), Mapping) else {}
        ist = str(ent.get("bereich") or "ohne")
        art = etage_aus(ent.get("stufe"), ent.get("weg"))
        if u.get("urteil") == "richtig":
            richtig += 1
        else:
            falsch += 1
            if u.get("soll_bereich"):
                verwechslung[(ist, str(u["soll_bereich"]))] += 1
        je_bereich[ist][u["urteil"]] += 1
        je_art[art][u["urteil"]] += 1
    beurteilt = richtig + falsch

    # ── Ausgaenge und Zeiten aus den Entscheidungen ──────────────────────
    saetze = 0
    ausgaenge: Counter = Counter()
    arten: Counter = Counter()
    dauer_je_art: Dict[str, List[float]] = defaultdict(list)
    dauer_je_etage: Dict[str, List[float]] = defaultdict(list)
    mit_protokoll = 0
    for e in entscheidungen:
        if not isinstance(e, Mapping):
            continue
        saetze += 1
        art = etage_aus(e.get("stufe"), e.get("weg"))
        arten[art] += 1
        ausgaenge[ausgang_aus(e.get("weg"), e.get("ok") if isinstance(e.get("ok"), bool) else None)] += 1
        dauer = e.get("dauer_ms")
        if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) and dauer >= 0:
            dauer_je_art[art].append(float(dauer))
        etagen, ms = e.get("stufen_etage"), e.get("stufen_ms")
        if isinstance(etagen, list) and isinstance(ms, list) and etagen and len(etagen) == len(ms):
            mit_protokoll += 1
            for name, wert in zip(etagen, ms):
                if isinstance(name, str) and isinstance(wert, (int, float)) and not isinstance(wert, bool) and wert >= 0:
                    dauer_je_etage[name].append(float(wert))

    return {
        "saetze": saetze,
        "beurteilt": beurteilt, "richtig": richtig, "falsch": falsch,
        "quote": round(richtig / beurteilt, 3) if beurteilt else None,
        "je_bereich": {b: {"richtig": c["richtig"], "falsch": c["falsch"]} for b, c in sorted(je_bereich.items())},
        "je_art": {a: {"richtig": c["richtig"], "falsch": c["falsch"]} for a, c in sorted(je_art.items())},
        "verwechslungen": [{"ist": ist, "soll": soll, "anzahl": n}
                           for (ist, soll), n in verwechslung.most_common(20)],
        "ausgaenge": dict(sorted(ausgaenge.items())),
        "arten": dict(sorted(arten.items())),
        "zeit_je_art_ms": {a: {"mittel": _mittel(w), "anzahl": len(w)} for a, w in sorted(dauer_je_art.items())},
        "zeit_je_etage_ms": {n: {"mittel": _mittel(w), "anzahl": len(w)} for n, w in sorted(dauer_je_etage.items())},
        "mit_stufen_protokoll": mit_protokoll,
    }

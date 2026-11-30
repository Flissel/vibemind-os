"""Risikoklasse je Faehigkeit (Gehirn-Plan, Schritt 3b).

Jede Faehigkeit in ``data/capabilities.yaml`` traegt das Feld ``risiko``:

    lesen       liest nur; aendert nichts
    umkehrbar   aendert etwas, das sich zuruecknehmen laesst (z. B. eine Karte, mit "Zurueck")
    heikel      versendet, loescht, kostet, handelt am Rechner oder laesst einen Agenten frei arbeiten

Ein Fragezeichen dahinter (``"lesen?"``) heisst: Vorschlag, vom Betreiber noch nicht
durchgesehen. So ein Vorschlag GILT NICHT - die Faehigkeit zaehlt als heikel, bis das
Fragezeichen weg ist. Dasselbe gilt fuer eine fehlende oder unbekannte Angabe.

Gebraucht wird die Klasse fuer "Umkehrbares ohne Rueckfrage" in der Denkspur (Schritt 5). Bis
dahin liest sie nichts im Satz-Weg: Dieses Modul aendert kein Verhalten.

Die Vorschlaege stammen aus einer Regel ueber Namen und Zielart, mit acht Korrekturen von Hand.
Im Zweifel die hoehere Klasse.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

KLASSEN = ("lesen", "umkehrbar", "heikel")
HEIKEL = "heikel"
PFAD = Path(__file__).resolve().parent.parent / "data" / "capabilities.yaml"

_LOCK = threading.Lock()
_STAND: Dict[str, Any] = {"pfad": None, "mtime": None, "angaben": {}}


def lesen_angabe(wert: Any) -> Tuple[Optional[str], bool]:
    """Die Angabe aus der Datei als (Klasse, durchgesehen). Unbekanntes: (None, False)."""
    if not isinstance(wert, str):
        return None, False
    text = wert.strip().lower()
    offen = text.endswith("?")
    klasse = text.rstrip("?").strip()
    if klasse not in KLASSEN:
        return None, False
    return klasse, not offen


def _angaben(pfad: Optional[Path] = None) -> Dict[str, Any]:
    """Faehigkeit -> rohe Angabe, neu gelesen, wenn sich die Datei geaendert hat. Wirft nie."""
    pfad = Path(pfad or PFAD)
    try:
        stand = pfad.stat()
        mtime = (stand.st_mtime_ns, stand.st_size)
    except OSError:
        return {}
    with _LOCK:
        if _STAND["pfad"] == str(pfad) and _STAND["mtime"] == mtime:
            return _STAND["angaben"]
        try:
            import yaml

            daten = yaml.safe_load(pfad.read_text(encoding="utf-8")) or []
            angaben = {str(e["capability"]): e.get("risiko") for e in daten
                       if isinstance(e, dict) and isinstance(e.get("capability"), str)}
        except Exception:  # noqa: BLE001
            angaben = {}
        _STAND.update({"pfad": str(pfad), "mtime": mtime, "angaben": angaben})
        return angaben


def vorschlag(capability: Any, pfad: Optional[Path] = None) -> Tuple[Optional[str], bool]:
    """Was in der Datei steht: (Klasse, durchgesehen). Unbekannte Faehigkeit: (None, False)."""
    return lesen_angabe(_angaben(pfad).get(capability if isinstance(capability, str) else ""))


def klasse(capability: Any, pfad: Optional[Path] = None) -> str:
    """Die Klasse, die GILT: die Angabe, wenn sie durchgesehen ist, sonst immer heikel."""
    angabe, durchgesehen = vorschlag(capability, pfad)
    return angabe if angabe is not None and durchgesehen else HEIKEL


def uebersicht(pfad: Optional[Path] = None) -> Dict[str, Any]:
    """Zaehlung fuer die Durchsicht: je Klasse vorgeschlagen und durchgesehen, dazu ohne Angabe."""
    out: Dict[str, Any] = {"faehigkeiten": 0, "ohne_angabe": 0,
                           "vorgeschlagen": {k: 0 for k in KLASSEN}, "durchgesehen": {k: 0 for k in KLASSEN}}
    for roh in _angaben(pfad).values():
        out["faehigkeiten"] += 1
        angabe, durchgesehen = lesen_angabe(roh)
        if angabe is None:
            out["ohne_angabe"] += 1
        else:
            out["durchgesehen" if durchgesehen else "vorgeschlagen"][angabe] += 1
    return out

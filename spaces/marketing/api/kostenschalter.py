"""Kosten-Schalter fuer Bestellungen im Marketing-Space (Reels, Podcast-Folgen, Teilen, Werkbank-Abnahme).

Bestellungen kosten (Rendern, Stimme, Rechenzeit am PC). Nur MARKETING_BESTELLEN=an schaltet sie ein, alles
andere laesst sie aus (Vorgabe aus). Gefragt wird er von der Oberflaeche (oberflaeche/bestellen.py) und von
den Agent-Routen, ueber die der Telegram-Agent Reels und Folgen bestellt (video.agent_anlegen,
ton.auftrag_anlegen). Pult-, Listen- und Arbeiter-Routen haengen nicht daran.

Eigenes Modul ohne FastAPI und ohne Oberflaeche, damit video.py und ton.py es ohne Importkreis nutzen."""
from __future__ import annotations

import os

SCHALTER_ENV = "MARKETING_BESTELLEN"
GESPERRT = ("Bestellen ist ausgeschaltet (Kosten-Schalter MARKETING_BESTELLEN). "
            "Einschalten kann es nur der Betreiber.")


def an() -> bool:
    """Kosten-Schalter: nur der ausdrueckliche Wert 'an' schaltet Bestellen ein."""
    return os.environ.get(SCHALTER_ENV, "").strip().lower() == "an"

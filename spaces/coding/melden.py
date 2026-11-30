"""Der Meldeweg der Pruef- und Reparaturschleife: eine Meldung am Ende, nie ein Stopp.

Ist ``CODING_MELDE_URL`` gesetzt (nur ``http``/``https``), geht das Ereignis als JSON per ``POST`` dorthin
(Zeitgrenze 10 s). Sonst kommt nur eine Zeile ins Log. Das Ereignis (siehe ``pruefschleife.ereignis``) traegt
keine Schluessel und keine Pfade; die Adresse selbst kommt nie ins Log, nur der Name des Fehlers.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from spaces.coding import pipeline, pruefschleife

logger = logging.getLogger(__name__)

URL_VARIABLE = "CODING_MELDE_URL"
ZEITGRENZE_S = 10.0


def _ziel() -> Optional[str]:
    """Die Adresse aus der Umgebung, wenn sie ``http``/``https`` mit Rechnernamen ist; sonst None (einmal ins Log)."""
    roh = (os.environ.get(URL_VARIABLE) or "").strip()
    if not roh:
        return None
    try:
        teile = urllib.parse.urlsplit(roh)
        gueltig = teile.scheme in ("http", "https") and bool(teile.hostname)
    except ValueError:
        gueltig = False
    if not gueltig:
        logger.warning("%s ist keine http(s)-Adresse; gemeldet wird nur ins Log", URL_VARIABLE)
        return None
    return roh


def melder() -> pipeline.Melder:
    """Ein Melder, der nie wirft. Die Adresse wird einmal beim Anlegen gelesen."""
    ziel = _ziel()

    def melden(ereignis: Dict[str, Any]) -> None:
        try:
            pruefschleife.melden_ins_log(ereignis)
            if ziel is None:
                return
            anfrage = urllib.request.Request(  # noqa: S310 - Schema oben auf http/https geprueft
                ziel, data=json.dumps(ereignis, ensure_ascii=False).encode("utf-8"), method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(anfrage, timeout=ZEITGRENZE_S):  # noqa: S310
                pass
        except Exception as fehler:  # noqa: BLE001 - eine Meldung darf nie etwas stoppen
            logger.warning("Meldung des Auftrags %s nicht abgesetzt (%s)", ereignis.get("auftrag") if isinstance(
                ereignis, dict) else "?", type(fehler).__name__)

    return melden

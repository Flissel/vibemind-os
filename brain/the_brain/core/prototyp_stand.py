"""Stand einer Prototyp-Karte beim Oeffnen der Idee holen: ein fester Aufruf, kein Modell, kein Satz.

Das Werkzeug ``idea_prototyp_stand`` fragt den Entwurfsdienst und schreibt die Karte; es bestellt nie.
Es steht mit Absicht nicht in ``McpExecutor._IDEEN_WERKZEUGE_MIT_KENNUNG``: "Zurueck" soll die letzte
Aenderung des Betreibers treffen, nicht das Nachsehen im Hintergrund.
"""
from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from .ideen_fest_contract import _mcp_inhalt, fehler_aus_ergebnis

logger = logging.getLogger(__name__)

AGENT, SERVER, WERKZEUG = "brain-ideas", "spaces-ideas", "idea_prototyp_stand"

_laufend: set[str] = set()
_schloss = threading.Lock()


def holen(karte: str) -> dict[str, Any]:
    """``{ok, stand, geschrieben}`` oder ``{ok: False, grund}``. Wirft nie; je Karte laeuft ein Abruf zur Zeit."""
    with _schloss:
        if karte in _laufend:
            return {"ok": False, "grund": "laeuft"}
        _laufend.add(karte)
    try:
        return _rufen(karte)
    except Exception as exc:  # noqa: BLE001 - ein Abruf im Hintergrund darf nichts stoeren
        logger.warning("[prototyp-stand] nicht geholt: %s", type(exc).__name__)
        return {"ok": False, "grund": "werkzeug_fehler"}
    finally:
        with _schloss:
            _laufend.discard(karte)


def _rufen(karte: str) -> dict[str, Any]:
    from .capability_targets import McpExecutor, find_registered_mcp_authority
    from .openfang_runtime_authority import RuntimeInvocationContext, runtime_invocation_id

    autoritaet = find_registered_mcp_authority(AGENT, SERVER, WERKZEUG)
    if autoritaet is None:
        raise RuntimeError("nicht_gebunden")
    plan_id = f"stand_{uuid.uuid4().hex}"
    kontext = RuntimeInvocationContext(
        correlation_id=plan_id, plan_id=plan_id, plan_revision=1, step_id="s1", space_id=autoritaet.space_id,
        agent_name=autoritaet.agent, invocation_id=runtime_invocation_id(plan_id, 1, "s1"))
    antwort = McpExecutor(f"mcp:{AGENT}:{SERVER}:{WERKZEUG}").call_with_arg(
        {"id": karte}, extra_params={"_runtime_authority": kontext})
    if antwort.get("pending") is True:
        return {"ok": False, "grund": "freigabe_ausstehend"}
    ergebnis = antwort.get("result")
    fehler = fehler_aus_ergebnis(ergebnis) if antwort.get("ok") else "Aufruf gescheitert"
    inhalt = None if fehler else _mcp_inhalt(ergebnis)[0]
    if (not isinstance(inhalt, dict) or not isinstance(inhalt.get("stand"), str)
            or not isinstance(inhalt.get("geschrieben"), bool)):
        logger.warning("[prototyp-stand] nicht geholt: %s", fehler or "unbrauchbare Quittung")
        return {"ok": False, "grund": "werkzeug_fehler"}
    return {"ok": True, "stand": inhalt["stand"], "geschrieben": inhalt["geschrieben"]}

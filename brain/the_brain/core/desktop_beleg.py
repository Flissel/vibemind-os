"""Beleg des Gehirns fuer die handelnden Werkzeuge des Desktop-Space.

Mit ``VIBEMIND_DESKTOP_NUR_GETIPPT=1`` duerfen nur getippte Saetze den Rechner bedienen. Das Gehirn
prueft die Herkunft des Satzes; wer ein Werkzeug an ihm vorbei ruft (ein anderer Agent ueber
OpenFang), kaeme sonst durch. Darum zeichnet das Gehirn jeden Aufruf von ``desktop_app``,
``desktop_hand_klick``, ``desktop_task_start`` und ``desktop_task_step``, und der Werkzeug-Dienst
(``spaces/desktop/mcp_server.py``) prueft das Zeichen, bevor er etwas bucht oder ausfuehrt.

* Schluessel: je Werkzeug ein eigener, abgeleitet aus ``VIBEMIND_EINGABE_SCHLUESSEL``
  (HMAC(Schluessel, Zweck-Text)). Ein Beleg fuer das eine Werkzeug gilt nie fuer ein anderes, und
  ein Zeichen der App fuer einen getippten Satz ist nie ein Beleg.
* Gezeichnet wird, worauf es ankommt (``beleg_text``): Programm und Modus; der Punkt; die Pruefsumme
  des Auftragstexts; beim Schritt Aufgaben-Kennung, Art und die Pruefsumme aller uebrigen Angaben.
* Zeit: Das Zeichen entsteht unmittelbar vor dem Aufruf und gilt im Werkzeug-Dienst 60 s, einmal.

Die lesenden Werkzeuge tragen keinen Beleg. Beide Seiten rechnen getrennt und muessen gleich
rechnen; ``tests/test_desktop_beleg.py`` prueft das gegen den echten Werkzeug-Dienst.
Der Beleg gehoert in kein Protokoll.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Mapping, Optional

ZWECKE = {
    "desktop_app": "desktop-app-beleg-v1",
    "desktop_hand_klick": "desktop-hand-klick-beleg-v1",
    "desktop_task_start": "desktop-task-start-beleg-v1",
    "desktop_task_step": "desktop-task-step-beleg-v1",
}
FELD = "beleg"


def _summe(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def beleg_text(werkzeug: str, argumente: Mapping[str, Any]) -> str:
    """Der gezeichnete Text. Wortgleich mit ``beleg_text`` in ``spaces/desktop/mcp_server.py``."""
    a = argumente
    if werkzeug == "desktop_app":
        return f"desktop-app {a.get('programm')} {a.get('modus')}"
    if werkzeug == "desktop_hand_klick":
        return f"hand-klick {a.get('x')} {a.get('y')}"
    if werkzeug == "desktop_task_start":
        return "task-start " + _summe(str(a.get("task")))
    if werkzeug == "desktop_task_step":
        rest = {k: v for k, v in a.items()
                if isinstance(k, str) and k not in ("task_id", FELD) and not k.startswith("_")}
        kanon = json.dumps(rest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return f"task-step {a.get('task_id')} {a.get('action')} " + _summe(kanon)
    raise ValueError(f"kein Beleg fuer {werkzeug}")


def beleg_fuer(werkzeug: str, argumente: Mapping[str, Any], *, umgebung: Optional[Mapping[str, str]] = None,
               jetzt_ts: Optional[float] = None) -> Optional[str]:
    """Zeichen "<zeit>.<hmac>" fuer genau diesen Aufruf; ``None`` ohne Schalter oder ohne Schluessel.

    Ohne Schalter verlangt der Werkzeug-Dienst keinen Beleg. Fehlt mit Schalter der Schluessel,
    lehnt der Werkzeug-Dienst ab. Wirft nie.
    """
    try:
        from .desktop_freigabe import nur_getippt_an
        from .desktop_tagesrest import SCHLUESSEL_MINDESTLAENGE, SCHLUESSEL_NAME
        from .geheimnis import geheimnis

        zweck = ZWECKE.get(werkzeug)
        if zweck is None or not nur_getippt_an(umgebung):
            return None
        schluessel = geheimnis(SCHLUESSEL_NAME, umgebung)
        if len(schluessel) < SCHLUESSEL_MINDESTLAENGE:
            return None
        zeit = int(time.time() if jetzt_ts is None else jetzt_ts)
        unter = hmac.new(schluessel.encode("utf-8"), zweck.encode("utf-8"), hashlib.sha256).digest()
        stoff = f"{zeit}\n{beleg_text(werkzeug, argumente)}".encode("utf-8")
        return f"{zeit}." + hmac.new(unter, stoff, hashlib.sha256).hexdigest()
    except Exception:  # noqa: BLE001 - ohne Beleg lehnt der Werkzeug-Dienst ab; das ist die sichere Seite
        return None


def mit_beleg(werkzeug: str, argumente: Mapping[str, Any], *, umgebung: Optional[Mapping[str, str]] = None,
              jetzt_ts: Optional[float] = None) -> dict:
    """Die Argumente, bei einem handelnden Werkzeug mit frischem Beleg. Ein vorhandener bleibt nicht stehen."""
    daten = {k: v for k, v in dict(argumente).items() if k != FELD}
    if werkzeug in ZWECKE:
        zeichen = beleg_fuer(werkzeug, daten, umgebung=umgebung, jetzt_ts=jetzt_ts)
        if zeichen:
            daten[FELD] = zeichen
    return daten

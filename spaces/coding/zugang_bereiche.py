"""Einen Custom Space in die Bereiche seiner Marke beim Zugangsdienst ein- und austragen.

Wege des Zugangsdienstes: ``POST`` und ``DELETE /v1/verwaltung/{org}/bereiche/{kennung}``. Beide antworten mit 200
und ``{"bereiche": [...] | null}`` und duerfen wiederholt werden. Der Aufruf meldet sich mit
``Authorization: Bearer <schluessel>``; die Kennung dieses Schluessels muss beim Zugangsdienst in
``ZUGANG_CUSTOM_SCHLUESSEL`` stehen.

- Adresse: ``VIBEMIND_ZUGANG_URL``, nach derselben Regel wie im Einlass: https, oder http nur zum eigenen Rechner
  (``127.0.0.1``, ``localhost``, ``::1``). Jede andere Adresse gilt als leer, dann gibt es keinen Aufruf.
- Schluessel: die Datei, die ``CODING_ZUGANG_SCHLUESSEL_FILE`` nennt (ein Wert, Leerraum am Rand zaehlt nicht).
  Fehlt sie oder ist sie leer, gibt es keinen Aufruf, nur eine Zeile im Log.
- Kein Zwischenrechner aus der Umgebung, keine Weiterleitung, eine Zeitgrenze. Der Schluessel steht nie im Log, in
  einem Fehlertext oder in einem Rueckgabewert.

``aufnehmen`` gilt nur, wenn die Antwort 200 ist und die Kennung in der zurueckgegebenen Liste steht; ``entfernen``
nur bei 200, wenn sie dort nicht mehr steht. Alles andere ist ``False``; die Aufrufer holen es spaeter nach.

Nur Standardbibliothek.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

from spaces.coding.custom_ablage import APP_ID, APP_ID_MAX, ORG
from spaces.zugang import einlass as einlass_modul
from spaces.zugang import vertrauen

_log = logging.getLogger(__name__)

EINSTELLUNG_SCHLUESSEL = "CODING_ZUGANG_SCHLUESSEL_FILE"
ZEIT_S = 5.0
KOERPER_MAX = 65536
SCHLUESSEL_MAX = 8192
# Kurzname der Marke (ORG) und App-Kennung (APP_ID, hoechstens APP_ID_MAX Zeichen): dieselben Regeln wie die Liste
# der eigenen Spaces (custom_ablage), eine Spur strenger als der Zugangsdienst.
_WERT = re.compile(r"[\x21-\x7e]+")                  # ein Schluessel: druckbar, ohne Leerraum


class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: der Schluessel geht nur an die eingestellte Adresse."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


_oeffner_stueck: Optional[urllib.request.OpenerDirector] = None


def _oeffner() -> urllib.request.OpenerDirector:
    """Ohne System-Proxy, ohne Weiterleitungen; https unter Windows nur gegen die Wurzeln des Rechners."""
    global _oeffner_stueck
    if _oeffner_stueck is None:
        teile: list = [urllib.request.ProxyHandler({}), _OhneWeiterleitung()]
        kontext = vertrauen.system_kontext()
        if kontext is not None:
            teile.append(urllib.request.HTTPSHandler(context=kontext))
        _oeffner_stueck = urllib.request.build_opener(*teile)
    return _oeffner_stueck


def adresse() -> str:
    """Die Adresse des Zugangsdienstes aus ``VIBEMIND_ZUGANG_URL``; ``""``, wenn sie fehlt oder nicht gilt."""
    return einlass_modul.einstellungen_lesen(os.environ, "coding").adresse


def _schluessel() -> Optional[str]:
    """Der Schluessel aus der Datei, oder ``None`` (fehlt, leer, nicht lesbar, ungueltig)."""
    pfad = (os.environ.get(EINSTELLUNG_SCHLUESSEL) or "").strip()
    if not pfad:
        return None
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not wert or len(wert) > SCHLUESSEL_MAX or not _WERT.fullmatch(wert):
        return None
    return wert


def _bereiche(roh: bytes) -> Any:
    """Das Feld ``bereiche`` der Antwort: eine Liste, ``None`` oder ``False`` (keine gueltige Antwort)."""
    try:
        daten = json.loads(roh.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(daten, dict) or "bereiche" not in daten:
        return False
    bereiche = daten["bereiche"]
    if bereiche is None or (isinstance(bereiche, list) and all(isinstance(b, str) for b in bereiche)):
        return bereiche
    return False


def _rufen(methode: str, org: str, app_id: str) -> bool:
    was = "eintragen" if methode == "POST" else "austragen"
    if (not isinstance(org, str) or not ORG.fullmatch(org) or not isinstance(app_id, str)
            or len(app_id) > APP_ID_MAX or not APP_ID.fullmatch(app_id)):
        _log.warning("Bereich %s: ungueltige Marke oder Kennung, kein Aufruf", was)
        return False
    basis = adresse()
    if not basis:
        _log.warning("Bereich %s fuer %s: VIBEMIND_ZUGANG_URL fehlt oder gilt nicht, kein Aufruf", was, app_id)
        return False
    schluessel = _schluessel()
    if schluessel is None:
        _log.warning("Bereich %s fuer %s: %s fehlt oder die Datei hat keinen Schluessel, kein Aufruf", was, app_id,
                     EINSTELLUNG_SCHLUESSEL)
        return False
    anfrage = urllib.request.Request(f"{basis}/v1/verwaltung/{org}/bereiche/{app_id}", method=methode,
                                     headers={"Authorization": "Bearer " + schluessel, "Accept": "application/json"})
    try:
        with _oeffner().open(anfrage, timeout=ZEIT_S) as antwort:  # noqa: S310 - Adresse nach der Regel des Einlasses
            status, roh = int(antwort.status), antwort.read(KOERPER_MAX)
    except urllib.error.HTTPError as fehler:
        status, roh = int(fehler.code), b""
        fehler.close()
    except Exception as fehler:  # noqa: BLE001 - keine Verbindung, Zeitgrenze
        _log.warning("Bereich %s fuer %s in %s: Zugangsdienst nicht erreicht (%s)", was, app_id, org,
                     type(fehler).__name__)
        return False
    bereiche = _bereiche(roh) if status == 200 else False
    if methode == "POST":
        erfolg = isinstance(bereiche, list) and app_id in bereiche
    else:
        erfolg = bereiche is None or (isinstance(bereiche, list) and app_id not in bereiche)
    if erfolg:
        _log.info("Bereich %s fuer %s in %s", "eingetragen" if methode == "POST" else "ausgetragen", app_id, org)
    else:
        _log.warning("Bereich %s fuer %s in %s gescheitert (Status %s)", was, app_id, org, status)
    return erfolg


def aufnehmen(org: str, app_id: str) -> bool:
    """Traegt ``app_id`` (``custom-...``) in die Bereiche der Marke ``org`` ein. ``True``: der Zugangsdienst hat mit
    200 geantwortet und die Kennung steht in seiner Liste."""
    return _rufen("POST", org, app_id)


def entfernen(org: str, app_id: str) -> bool:
    """Traegt ``app_id`` aus den Bereichen der Marke ``org`` aus. ``True``: der Zugangsdienst hat mit 200 geantwortet
    und die Kennung steht nicht mehr in seiner Liste."""
    return _rufen("DELETE", org, app_id)

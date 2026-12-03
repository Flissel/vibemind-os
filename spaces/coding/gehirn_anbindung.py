"""Anstoss des Gehirns fuer einen befoerderten Custom Space.

Das Gehirn (derselbe Rechner, ``CODING_GEHIRN_URL``, nur ``http://127.0.0.1[:Port]`` oder
``http://localhost[:Port]`` ohne Pfad) liest den Eintrag aus ``custom-spaces.json`` (Abschnitt ``gehirn``),
nimmt den Space zur Laufzeit auf, trainiert die Beispielsaetze und wertet die Prueffaelle aus. Dieses Modul
stoesst das nur an: ``aufnehmen`` (wirft nie, liefert bei jedem Fehler ``frei: False`` mit einem Grund) und
``entfernen`` (liefert einen Grund oder ``None``). Gründe nennen nur Variablennamen, nie Werte.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

_log = logging.getLogger(__name__)

ZEITLIMIT_S = 20
MAX_ANTWORT = 64 * 1024
SATZ_MAX = 300
ERLAUBTE_HOSTS = ("127.0.0.1", "localhost")
PFAD_AUFNEHMEN = "/api/cortex/custom/aufnehmen"
PFAD_ENTFERNEN = "/api/cortex/custom/entfernen"

Senden = Callable[[str, str, Optional[Dict[str, Any]]], Tuple[Optional[int], str]]


class _Fehler(Exception):
    pass


def _adresse(umgebung: Mapping[str, str]) -> str:
    roh = umgebung.get("CODING_GEHIRN_URL", "").strip()
    if not roh:
        raise _Fehler("CODING_GEHIRN_URL fehlt.")
    adresse = roh.rstrip("/")
    try:
        teile = urllib.parse.urlsplit(adresse)
        host = teile.hostname
        _ = teile.port
    except ValueError:
        raise _Fehler("CODING_GEHIRN_URL ist keine gültige Adresse.") from None
    if (teile.scheme != "http" or host not in ERLAUBTE_HOSTS or teile.username is not None
            or teile.password is not None or teile.path or teile.query or teile.fragment):
        raise _Fehler("CODING_GEHIRN_URL: nur http://127.0.0.1[:Port] oder localhost[:Port] ohne Pfad ist erlaubt.")
    return adresse


class _KeinRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def _standard_senden() -> Senden:
    basis = _adresse(os.environ)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeinRedirect())

    def senden(methode: str, pfad: str, koerper: Optional[Dict[str, Any]] = None) -> Tuple[Optional[int], str]:
        kopf = {"Accept": "application/json"}
        daten = None
        if koerper is not None:
            daten = json.dumps(koerper).encode("utf-8")
            kopf["Content-Type"] = "application/json"
        anfrage = urllib.request.Request(f"{basis}{pfad}", data=daten, headers=kopf, method=methode)
        try:
            with opener.open(anfrage, timeout=ZEITLIMIT_S) as antwort:
                return antwort.status, antwort.read(MAX_ANTWORT).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as fehler:
            try:
                return fehler.code, fehler.read(MAX_ANTWORT).decode("utf-8", errors="replace")
            finally:
                fehler.close()
        except (OSError, ValueError, http.client.HTTPException):
            return None, ""

    return senden


def _anfrage(pfad: str, kennung: str, senden: Optional[Senden]) -> Tuple[Optional[int], str]:
    """Ein POST; wirft ``_Fehler`` mit einem Grund ohne Werte."""
    if senden is None:
        senden = _standard_senden()
    try:
        status, text = senden("POST", pfad, {"kennung": kennung})
    except _Fehler:
        raise
    except Exception:   # ein eingespieltes ``senden`` darf nie durchschlagen; Text der Ausnahme enthielte Werte
        _log.warning("Gehirn: Aufruf fehlgeschlagen")
        raise _Fehler("Gehirn nicht erreicht.") from None
    if status is None:
        raise _Fehler("Gehirn nicht erreicht.")
    if status != 200:
        raise _Fehler(f"Gehirn antwortet mit Status {status}.")
    return status, text


def _ganz(wert: Any) -> bool:
    return isinstance(wert, int) and not isinstance(wert, bool)


def _pruefen(text: str) -> Dict[str, Any]:
    try:
        antwort = json.loads(text)
    except ValueError:
        antwort = None
    if (not isinstance(antwort, dict) or not isinstance(antwort.get("frei"), bool)
            or not all(_ganz(antwort.get(k)) for k in ("treffer", "faelle", "gegen_treffer"))
            or not isinstance(antwort.get("satz"), str) or len(antwort["satz"]) > SATZ_MAX):
        raise _Fehler("Gehirn antwortet in unerwarteter Form.")
    return {k: antwort[k] for k in ("frei", "treffer", "faelle", "gegen_treffer", "satz")}


def aufnehmen(kennung: str, senden: Optional[Senden] = None) -> Dict[str, Any]:
    """Das Gehirn nimmt den Space auf, trainiert und wertet aus. Wirft nie; bei jedem Fehler ``frei: False``."""
    try:
        _status, text = _anfrage(PFAD_AUFNEHMEN, kennung, senden)
        return _pruefen(text)
    except _Fehler as fehler:
        grund = str(fehler)
    except Exception:
        _log.warning("Gehirn: Aufnahme fehlgeschlagen")
        grund = "unerwarteter Fehler."
    if not grund.startswith("Gehirn nicht erreicht"):
        grund = "Gehirn nicht erreicht: " + grund
    elif grund == "Gehirn nicht erreicht.":
        grund = "Gehirn nicht erreicht: keine Antwort."
    return {"frei": False, "satz": grund[:SATZ_MAX]}


def entfernen(kennung: str, senden: Optional[Senden] = None) -> Optional[str]:
    """Das Gehirn nimmt den Space wieder heraus. ``None`` bei Erfolg, sonst der Grund."""
    try:
        _anfrage(PFAD_ENTFERNEN, kennung, senden)
    except _Fehler as fehler:
        return str(fehler)
    except Exception:
        _log.warning("Gehirn: Entfernen fehlgeschlagen")
        return "Gehirn nicht erreicht: unerwarteter Fehler."
    return None

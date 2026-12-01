"""Der Ausfuehrer fuer Custom Spaces: genau ein HTTP-Aufruf an ``basis + pfad`` (Stufe 5).

Zielart ``custom:<kennung>:<name>``. Das Ziel traegt keine Adresse; Basis, Methode und Pfad
kommen aus dem geprueften Eintrag (core/custom_spaces.py). Kein Agent, kein Modell.

Was ein Custom Space antwortet, ist Ausgabe erzeugten Codes. Deshalb:
- nur JSON, hoechstens ``ANTWORT_MAX`` Bytes, hoechstens ``ZEIT_S`` Sekunden, keine
  Weiterleitungen, kein Proxy aus der Umgebung, keine Cookies, kein Schluessel;
- das Ergebnis des Schritts traegt KEINE Daten des Space, nur Status, Groesse und Form. Die Daten
  liegen kurz in einem Zwischenlager im Prozess und werden vom festen Weg am Eingang genau einmal
  abgeholt. So erreichen sie weder das Plan-Protokoll noch das Tagebuch noch eine Lern-Schleife
  noch ein Modell;
- bei einem Fehlerstatus geht der Text der Antwort nirgends hin.
"""
from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from . import custom_spaces

logger = logging.getLogger(__name__)

ZEIT_S = 10.0
VERBINDEN_S = 3.0
ANTWORT_MAX = 64 * 1024
LAGER_MAX = 16
LAGER_S = 120.0

NICHT_ERREICHBAR = "nicht erreichbar"
ZEITGRENZE = "Zeitgrenze"
WEITERLEITUNG = "Weiterleitung nicht verfolgt"
ZU_GROSS = "Antwort zu groß"
KEIN_JSON = "Antwort ist kein JSON"


class _Gescheitert(Exception):
    def __init__(self, grund: str, status: Optional[int] = None) -> None:
        super().__init__(grund)
        self.grund, self.status = grund, status


# ── Zwischenlager: die Daten eines Aufrufs, bis der Eingang sie abholt ────────────────────

_LAGER: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
_LAGER_SPERRE = threading.Lock()


def _jetzt() -> float:
    return time.monotonic()


def _ablegen(plan_id: Any, daten: Any) -> None:
    if not isinstance(plan_id, str) or not plan_id:
        return
    with _LAGER_SPERRE:
        _LAGER.pop(plan_id, None)
        _LAGER[plan_id] = (_jetzt(), daten)
        while len(_LAGER) > LAGER_MAX:
            _LAGER.popitem(last=False)


def daten_abholen(plan_id: Any) -> Any:
    """Die Antwort des Custom Space zu diesem Plan, genau einmal; danach und nach ``LAGER_S`` ``None``."""
    if not isinstance(plan_id, str) or not plan_id:
        return None
    with _LAGER_SPERRE:
        eintrag = _LAGER.pop(plan_id, None)
        grenze = _jetzt() - LAGER_S
        for alt in [k for k, (wann, _d) in _LAGER.items() if wann < grenze]:
            del _LAGER[alt]
    if eintrag is None or _jetzt() - eintrag[0] > LAGER_S:
        return None
    return eintrag[1]


# ── Der Aufruf ────────────────────────────────────────────────────────────────────────────

def _holen(aufruf: "custom_spaces.Aufruf", halter: Dict[str, Any]) -> Tuple[int, bytes]:
    """Status und Koerper (hoechstens ANTWORT_MAX Bytes). Wirft _Gescheitert mit einem festen Grund."""
    import requests

    sitzung = requests.Session()
    sitzung.trust_env = False                      # kein Proxy, keine .netrc aus der Umgebung
    halter["sitzung"] = sitzung
    koepfe = {"Accept": "application/json"}
    try:
        antwort = sitzung.request(
            aufruf.methode, aufruf.adresse, params=aufruf.abfrage or None,
            json=aufruf.koerper if aufruf.koerper is not None else None,
            headers=koepfe, allow_redirects=False, stream=True, timeout=(VERBINDEN_S, ZEIT_S))
    except requests.exceptions.ReadTimeout:
        raise _Gescheitert(ZEITGRENZE) from None
    except requests.exceptions.RequestException:
        raise _Gescheitert(NICHT_ERREICHBAR) from None
    halter["antwort"] = antwort
    try:
        status = int(antwort.status_code)
        if 300 <= status < 400:
            raise _Gescheitert(WEITERLEITUNG, status)
        if status >= 400 or status < 200:
            raise _Gescheitert(f"Status {status}", status)
        if not str(antwort.headers.get("content-type", "")).lower().startswith("application/json"):
            raise _Gescheitert(KEIN_JSON, status)
        try:
            if int(antwort.headers.get("content-length") or 0) > ANTWORT_MAX:
                raise _Gescheitert(ZU_GROSS, status)
        except ValueError:
            pass
        teile, gelesen = [], 0
        try:
            for stueck in antwort.iter_content(chunk_size=8192):
                gelesen += len(stueck)
                if gelesen > ANTWORT_MAX:
                    raise _Gescheitert(ZU_GROSS, status)
                teile.append(stueck)
        except requests.exceptions.RequestException:
            raise _Gescheitert(ZEITGRENZE if halter.get("abgebrochen") else NICHT_ERREICHBAR, status) from None
        return status, b"".join(teile)
    finally:
        try:
            antwort.close()
            sitzung.close()
        except Exception:  # noqa: BLE001
            pass


def _verbindung_kappen(halter: Dict[str, Any]) -> None:
    """Beendet das haengende Lesen im anderen Faden, indem die Verbindung abgeschaltet wird.

    NICHT ``antwort.close()``: das wartet auf die Sperre des Lesepuffers, die das haengende Lesen
    haelt, und blockierte den Aufrufer so lange wie die Antwort troepfelt. Findet sich die
    Verbindung nicht, endet der Faden von selbst, sobald der Space die Antwort beendet."""
    try:
        roh = getattr(halter.get("antwort"), "raw", None)
        verbindung = getattr(roh, "connection", None) or getattr(roh, "_connection", None)
        sock = getattr(verbindung, "sock", None)
        if sock is not None:
            sock.shutdown(socket.SHUT_RDWR)
    except Exception:  # noqa: BLE001
        pass


def _mit_zeitgrenze(aufruf: "custom_spaces.Aufruf") -> Tuple[int, bytes]:
    """``_holen`` in einem eigenen Faden, hoechstens ``ZEIT_S`` Sekunden insgesamt. Eine Antwort, die
    nur troepfelt, haelt den Aufrufer nicht laenger auf: die Zeitgrenze je Lesen greift dann nie."""
    halter: Dict[str, Any] = {}

    def lauf() -> None:
        try:
            halter["wert"] = _holen(aufruf, halter)
        except _Gescheitert as e:
            halter["fehler"] = e
        except Exception as e:  # noqa: BLE001
            logger.debug("[custom-space] Aufruf abgebrochen: %s", type(e).__name__)
            halter["fehler"] = _Gescheitert(NICHT_ERREICHBAR)

    faden = threading.Thread(target=lauf, name="custom-space-aufruf", daemon=True)
    faden.start()
    faden.join(ZEIT_S)
    if faden.is_alive():
        halter["abgebrochen"] = True
        _verbindung_kappen(halter)
        raise _Gescheitert(ZEITGRENZE)
    if "fehler" in halter:
        raise halter["fehler"]
    return halter["wert"]


class CustomSpaceZiel:
    """Ausfuehrer fuer ``custom:<kennung>:<name>``; Aussenform wie die Ausfuehrer in capability_targets."""

    def __init__(self, target: str) -> None:
        faehigkeit = custom_spaces.aus_ziel(target)
        if faehigkeit is None:
            raise ValueError("unbekanntes Custom-Space-Ziel")
        self.target = target
        self.faehigkeit = faehigkeit
        self._stats: Dict[str, Any] = {"calls": 0, "errors": 0, "last_error": None, "total_elapsed_s": 0.0}

    def is_resolvable(self) -> bool:
        return True

    def stats_dict(self) -> Dict[str, Any]:
        rufe = self._stats["calls"]
        return {"target": self.target, "calls": rufe, "errors": self._stats["errors"],
                "last_error": self._stats["last_error"],
                "avg_call_ms": round(self._stats["total_elapsed_s"] / rufe * 1000, 1) if rufe else 0.0}

    def call(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return self.call_with_arg(args[0] if args else (kwargs or {}))

    def call_with_arg(self, arg: Any, arg_kwarg: Optional[str] = None,
                      extra_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Ruft die Schnittstelle des Custom Space genau einmal. ``arg``: das Objekt der Angaben oder
        sein JSON-Text. Aus ``extra_params`` wird nur ``_plan_id`` gelesen; nichts davon geht hinaus."""
        beginn = time.time()
        f = self.faehigkeit
        self._stats["calls"] += 1
        plan_id = extra_params.get("_plan_id") if isinstance(extra_params, dict) else None
        status: Optional[int] = None
        try:
            angaben = arg
            if isinstance(angaben, str):
                try:
                    angaben = json.loads(angaben) if angaben.strip() else {}
                except ValueError:
                    angaben = None
            elif angaben is None:
                angaben = {}
            basis = custom_spaces.basis_von(f)
            if basis is None:
                raise _Gescheitert(NICHT_ERREICHBAR)
            aufruf = custom_spaces.aufruf(f, basis, angaben)
            status, roh = _mit_zeitgrenze(aufruf)
            try:
                daten = json.loads(roh.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise _Gescheitert(KEIN_JSON, status) from None
            _ablegen(plan_id, daten)
            form = "liste" if isinstance(daten, list) else "objekt" if isinstance(daten, dict) else "wert"
            ergebnis = {"status": status, "bytes": len(roh), "form": form,
                        "anzahl": len(daten) if isinstance(daten, list) else None, "writes": f.writes}
            return self._antwort(True, ergebnis, beginn)
        except custom_spaces.AngabeFehler as e:
            return self._antwort(False, {"status": None, "writes": f.writes}, beginn, e.grund)
        except _Gescheitert as e:
            return self._antwort(False, {"status": e.status, "writes": f.writes}, beginn, e.grund)
        except Exception as e:  # noqa: BLE001 - nie den Fehlertext hinausgeben, er kann Inhalt tragen
            logger.warning("[custom-space] %s: %s", self.target, type(e).__name__)
            return self._antwort(False, {"status": status, "writes": f.writes}, beginn, NICHT_ERREICHBAR)

    def _antwort(self, ok: bool, ergebnis: Dict[str, Any], beginn: float,
                 grund: Optional[str] = None) -> Dict[str, Any]:
        dauer = time.time() - beginn
        self._stats["total_elapsed_s"] += dauer
        out: Dict[str, Any] = {"ok": ok, "result": ergebnis, "elapsed_s": dauer, "target": self.target,
                               "retryable": False}
        if not ok:
            self._stats["errors"] += 1
            self._stats["last_error"] = grund
            out["error"] = grund
        return out

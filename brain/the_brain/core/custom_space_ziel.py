"""Der Ausfuehrer fuer Custom Spaces: genau ein HTTP-Aufruf an ``basis + pfad`` (Stufe 5).

Zielart ``custom:<kennung>:<name>``. Das Ziel traegt keine Adresse; Basis, Methode und Pfad
kommen aus dem geprueften Eintrag (core/custom_spaces.py). Kein Agent, kein Modell.

DER AUSFUEHRER IST DAS TOR. Er ruft nur, wenn er einen Beleg einloesen kann, den der Eingang
fuer genau diesen Satz ausgestellt hat (``custom_spaces.plan_ausstellen``). Faehigkeit, Angaben
und Herkunft kommen aus dem Beleg, nie vom Aufrufer. Wer den Ausfuehrer sonst baut (das Register
der Faehigkeiten, eine Hintergrundschleife, ein mitgebrachter Plan), bekommt eine Ablehnung und
loest keinen Aufruf aus. Auch Lesen braucht eine getippte Eingabe des Betreibers.

Was ein Custom Space antwortet, ist Ausgabe erzeugten Codes. Deshalb:
- eine eigene, schlanke HTTP-Verbindung statt einer Bibliothek: ein Faden, eine harte Zeitgrenze
  fuer alles zusammen (auch gegen troepfelnde Koepfe und Koerper), kein Proxy, keine Cookies,
  keine Weiterleitungen, keine Komprimierung, feste Koepfe;
- nur JSON, hoechstens ``ANTWORT_MAX`` Bytes Koerper und ``KOPF_MAX`` Bytes Koepfe, und nur
  Werte, die sich unveraendert weitergeben lassen (kein NaN, kein Infinity, keine halben
  Ersatzzeichen, keine uebertiefe Schachtelung);
- das Ergebnis des Schritts traegt KEINE Daten des Space, nur Status, Groesse und Form. Die Daten
  liegen kurz in einem Zwischenlager im Prozess und werden vom festen Weg am Eingang genau einmal
  abgeholt. So erreichen sie weder das Plan-Protokoll noch das Tagebuch noch eine Lern-Schleife
  noch ein Modell;
- bei einem Fehlerstatus geht der Text der Antwort nirgends hin.
"""
from __future__ import annotations

import http.client
import io
import json
import logging
import re
import socket
import threading
import time
import urllib.parse
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from . import custom_spaces

logger = logging.getLogger(__name__)

ZEIT_S = 10.0                  # alles zusammen: verbinden, senden, Koepfe, Koerper
VERBINDEN_S = 3.0
ANTWORT_MAX = 64 * 1024        # Koerper
KOPF_MAX = 16 * 1024           # Statuszeile und Koepfe
ROH_MAX_GESTUECKELT = 4 * ANTWORT_MAX   # gestueckelt (chunked): Inhalt plus Rahmen, auch bei winzigen Stuecken
TIEFE_MAX = 32                 # Schachtelung der Antwort
LAGER_MAX = 16
LAGER_S = 120.0

NICHT_ERREICHBAR = "nicht erreichbar"
ZEITGRENZE = "Zeitgrenze"
WEITERLEITUNG = "Weiterleitung nicht verfolgt"
ZU_GROSS = "Antwort zu groß"
KEIN_JSON = "Antwort ist kein JSON"

_LAENGE = re.compile(rb"\r\ncontent-length:[ \t]*([0-9]{1,12})[ \t]*\r\n", re.IGNORECASE)
_GESTUECKELT = re.compile(rb"\r\ntransfer-encoding:[^\r\n]*chunked", re.IGNORECASE)


class _Gescheitert(Exception):
    """``gesendet``: Die Anfrage ist (ganz oder teilweise) hinausgegangen; bei einem Schreiben ist
    der Ausgang dann unbekannt."""

    def __init__(self, grund: str, status: Optional[int] = None, gesendet: bool = False) -> None:
        super().__init__(grund)
        self.grund, self.status, self.gesendet = grund, status, gesendet


# ── Zwischenlager: die Daten eines Aufrufs, bis der Eingang sie abholt ────────────────────

_LAGER: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
_LAGER_SPERRE = threading.Lock()


def _jetzt() -> float:
    return time.monotonic()


def _ablegen(beleg: Any, daten: Any) -> None:
    if not isinstance(beleg, str) or not beleg:
        return
    with _LAGER_SPERRE:
        _LAGER.pop(beleg, None)
        _LAGER[beleg] = (_jetzt(), daten)
        while len(_LAGER) > LAGER_MAX:
            _LAGER.popitem(last=False)


def daten_abholen(beleg: Any) -> Any:
    """Die Antwort des Custom Space zu diesem Beleg, genau einmal; danach und nach ``LAGER_S`` ``None``.
    Der Beleg ist geheim und je Satz neu: zwei Aufrufe teilen nie einen Platz."""
    if not isinstance(beleg, str) or not beleg:
        return None
    with _LAGER_SPERRE:
        eintrag = _LAGER.pop(beleg, None)
        grenze = _jetzt() - LAGER_S
        for alt in [k for k, (wann, _d) in _LAGER.items() if wann < grenze]:
            del _LAGER[alt]
    if eintrag is None or _jetzt() - eintrag[0] > LAGER_S:
        return None
    return eintrag[1]


# ── Der Aufruf ────────────────────────────────────────────────────────────────────────────

class _Stuecke:
    """Liest die Rahmen einer gestueckelten Antwort mit, waehrend sie eintrifft. So steht das Ende
    fest, sobald das Null-Stueck und die leere Zeile da sind, und nicht, wenn die Bytes zufaellig
    so enden. ``inhalt`` zaehlt die Bytes des Inhalts ohne Rahmen."""

    _GROESSE = re.compile(rb"[0-9a-fA-F]{1,8}")

    def __init__(self, anfang: int) -> None:
        self.pos, self.inhalt = anfang, 0
        self.fertig = self.kaputt = self._am_ende = False

    def weiter(self, roh: bytearray) -> None:
        while not self.fertig and not self.kaputt:
            zeilenende = roh.find(b"\r\n", self.pos)
            if zeilenende < 0:
                if len(roh) - self.pos > 256:           # keine Groessenzeile ist so lang
                    self.kaputt = True
                return
            if self._am_ende:                           # Nachzeilen bis zur leeren Zeile
                if zeilenende == self.pos:
                    self.fertig = True
                    return
                self.pos = zeilenende + 2
                continue
            zeile = bytes(roh[self.pos:zeilenende]).split(b";", 1)[0].strip()
            if not self._GROESSE.fullmatch(zeile):
                self.kaputt = True
                return
            groesse = int(zeile, 16)
            if groesse == 0:
                self.pos, self._am_ende = zeilenende + 2, True
                continue
            if self.inhalt + groesse > ANTWORT_MAX:
                raise _Gescheitert(ZU_GROSS, gesendet=True)
            if len(roh) < zeilenende + 2 + groesse + 2:
                return                                  # das Stueck ist noch nicht ganz da
            self.inhalt += groesse
            self.pos = zeilenende + 2 + groesse + 2


class _Gelesen:
    """Reicht fertig gelesene Bytes an http.client.HTTPResponse, das daraus Status, Koepfe und
    (auch gestueckelten) Koerper liest."""

    def __init__(self, roh: bytes) -> None:
        self._roh = roh

    def makefile(self, *_a: Any, **_k: Any) -> io.BytesIO:
        return io.BytesIO(self._roh)


def _anfrage(aufruf: "custom_spaces.Aufruf") -> Tuple[str, int, bytes]:
    """Host, Port und die Bytes der Anfrage. Nur feste Koepfe; kein Wert kann eine Zeile aufbrechen."""
    teile = urllib.parse.urlsplit(aufruf.adresse)
    host, port = teile.hostname or "", int(teile.port or 0)
    pfad = teile.path
    if aufruf.abfrage:
        pfad += "?" + urllib.parse.urlencode(aufruf.abfrage)
    if not host or not port or any(z in pfad for z in ("\r", "\n", " ")):
        raise _Gescheitert(NICHT_ERREICHBAR)
    koerper = b""
    zeilen = [f"{aufruf.methode} {pfad} HTTP/1.1", f"Host: {host}:{port}", "Accept: application/json",
              "Accept-Encoding: identity", "Connection: close"]
    if aufruf.koerper is not None:
        koerper = json.dumps(aufruf.koerper, ensure_ascii=True, allow_nan=False).encode("ascii")
        zeilen += ["Content-Type: application/json", f"Content-Length: {len(koerper)}"]
    return host, port, ("\r\n".join(zeilen) + "\r\n\r\n").encode("ascii") + koerper


def _roh_lesen(sock: socket.socket, ende: float) -> bytes:
    """Liest die Antwort bis zu ihrem Ende, hoechstens bis ``ende`` und bis zu den Grenzen."""
    roh = bytearray()
    kopf_ende, soll = -1, None
    stuecke: Optional[_Stuecke] = None
    while True:
        rest = ende - _jetzt()
        if rest <= 0:
            raise _Gescheitert(ZEITGRENZE, gesendet=True)
        sock.settimeout(rest)
        try:
            stueck = sock.recv(16384)
        except socket.timeout:
            raise _Gescheitert(ZEITGRENZE, gesendet=True) from None
        except OSError:
            raise _Gescheitert(NICHT_ERREICHBAR, gesendet=True) from None
        if not stueck:
            break
        roh += stueck
        if kopf_ende < 0:
            kopf_ende = roh.find(b"\r\n\r\n")
            if kopf_ende < 0:
                if len(roh) > KOPF_MAX:
                    raise _Gescheitert(ZU_GROSS, gesendet=True)
                continue
            if kopf_ende > KOPF_MAX:
                raise _Gescheitert(ZU_GROSS, gesendet=True)
            kopf = bytes(roh[: kopf_ende + 2])
            laenge = _LAENGE.search(kopf)
            if _GESTUECKELT.search(kopf):
                stuecke = _Stuecke(kopf_ende + 4)
            elif laenge:
                if int(laenge.group(1)) > ANTWORT_MAX:
                    raise _Gescheitert(ZU_GROSS, gesendet=True)
                soll = kopf_ende + 4 + int(laenge.group(1))
        gelesen = len(roh) - (kopf_ende + 4)
        if gelesen > (ROH_MAX_GESTUECKELT if stuecke is not None else ANTWORT_MAX):
            raise _Gescheitert(ZU_GROSS, gesendet=True)
        if soll is not None and len(roh) >= soll:
            break
        if stuecke is not None:
            stuecke.weiter(roh)
            if stuecke.fertig or stuecke.kaputt:
                break
    if kopf_ende < 0:
        raise _Gescheitert(NICHT_ERREICHBAR, gesendet=True)
    if soll is not None and len(roh) < soll:
        # Weniger Bytes als angekuendigt, dann Verbindung zu: abgeschnitten, nicht vollstaendig.
        raise _Gescheitert(KEIN_JSON, gesendet=True)
    return bytes(roh)


def _holen(aufruf: "custom_spaces.Aufruf") -> Tuple[int, bytes]:
    """Status und Koerper der Antwort. Ein Faden, eine Verbindung, ``ZEIT_S`` fuer alles zusammen.
    Wirft _Gescheitert mit einem festen Grund; der Text einer Fehlerantwort geht nirgends hin."""
    host, port, anfrage = _anfrage(aufruf)
    ende = _jetzt() + ZEIT_S
    try:
        sock = socket.create_connection((host, port), timeout=min(VERBINDEN_S, ZEIT_S))
    except OSError:                                  # auch socket.timeout
        raise _Gescheitert(NICHT_ERREICHBAR) from None
    try:
        try:
            sock.settimeout(max(0.05, ende - _jetzt()))
            sock.sendall(anfrage)
        except socket.timeout:
            raise _Gescheitert(ZEITGRENZE, gesendet=True) from None
        except OSError:
            raise _Gescheitert(NICHT_ERREICHBAR, gesendet=True) from None
        roh = _roh_lesen(sock, ende)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    try:
        antwort = http.client.HTTPResponse(_Gelesen(roh), method=aufruf.methode)  # type: ignore[arg-type]
        antwort.begin()
        status = int(antwort.status)
    except Exception:  # noqa: BLE001 - keine gueltige HTTP-Antwort
        raise _Gescheitert(KEIN_JSON, gesendet=True) from None
    if 300 <= status < 400:
        raise _Gescheitert(WEITERLEITUNG, status, gesendet=True)
    if status >= 400 or status < 200:
        raise _Gescheitert(f"Status {status}", status, gesendet=True)
    if (antwort.getheader("Content-Encoding") or "identity").strip().lower() != "identity":
        raise _Gescheitert(KEIN_JSON, status, gesendet=True)
    if not str(antwort.getheader("Content-Type") or "").strip().lower().startswith("application/json"):
        raise _Gescheitert(KEIN_JSON, status, gesendet=True)
    try:
        koerper = antwort.read(ANTWORT_MAX + 1)
    except Exception:  # noqa: BLE001 - abgeschnitten, kaputt gestueckelt
        raise _Gescheitert(KEIN_JSON, status, gesendet=True) from None
    if len(koerper) > ANTWORT_MAX:
        raise _Gescheitert(ZU_GROSS, status, gesendet=True)
    return status, koerper


def _endliche_zahl(text: str) -> float:
    wert = float(text)
    if wert != wert or wert in (float("inf"), float("-inf")):
        raise ValueError("keine endliche Zahl")
    return wert


def _nie(text: str) -> Any:
    raise ValueError("NaN und Infinity sind kein JSON")


def _flach_genug(daten: Any) -> bool:
    """Hoechstens ``TIEFE_MAX`` Ebenen, ohne Rekursion gezaehlt. Die Rekursionsgrenze taugt als
    Grenze nicht: sie haengt davon ab, wie tief der Aufrufer selbst schon steckt, und die Route
    steckt tiefer als der Ausfuehrer."""
    stapel = [(daten, 1)]
    while stapel:
        wert, tiefe = stapel.pop()
        if isinstance(wert, (list, dict)):
            if tiefe > TIEFE_MAX:
                return False
            kinder = wert.values() if isinstance(wert, dict) else wert
            stapel.extend((k, tiefe + 1) for k in kinder if isinstance(k, (list, dict)))
    return True


def _lesbar(roh: bytes) -> Any:
    """Die Antwort als Daten, die sich unveraendert als JSON weitergeben lassen. Sonst ValueError."""
    try:
        daten = json.loads(roh.decode("utf-8"), parse_constant=_nie, parse_float=_endliche_zahl)
        if not _flach_genug(daten):
            raise ValueError("zu tief geschachtelt")
        json.dumps(daten, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except Exception as e:  # noqa: BLE001 - auch RecursionError und halbe Ersatzzeichen
        raise ValueError(type(e).__name__) from None
    return daten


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
        return self.call_with_arg(None, extra_params=kwargs or None)

    def call_with_arg(self, arg: Any, arg_kwarg: Optional[str] = None,
                      extra_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Ruft die Schnittstelle des Custom Space genau einmal, wenn ``extra_params`` einen
        gueltigen Beleg traegt. ``arg`` wird NICHT benutzt: die Angaben stehen im Beleg."""
        beginn = time.time()
        f = self.faehigkeit
        self._stats["calls"] += 1
        beleg = extra_params.get(custom_spaces.BELEG_FELD) if isinstance(extra_params, dict) else None
        eintrag = custom_spaces.einloesen(beleg, f.name)
        if eintrag is None:
            return self._antwort(False, {"status": None, "writes": f.writes, "gesendet": False}, beginn,
                                 custom_spaces.NUR_FESTER_WEG)
        if eintrag.getippt is not True:
            from .herkunft import ABLEHNUNG
            return self._antwort(False, {"status": None, "writes": f.writes, "gesendet": False}, beginn, ABLEHNUNG)
        status: Optional[int] = None
        gesendet = False
        try:
            basis = custom_spaces.basis_von(f)
            if basis is None:
                raise _Gescheitert(NICHT_ERREICHBAR)
            aufruf = custom_spaces.aufruf(f, basis, eintrag.angaben)
            status, roh = _holen(aufruf)
            gesendet = True
            try:
                daten = _lesbar(roh)
            except ValueError:
                raise _Gescheitert(KEIN_JSON, status, gesendet=True) from None
            _ablegen(beleg, daten)
            form = "liste" if isinstance(daten, list) else "objekt" if isinstance(daten, dict) else "wert"
            ergebnis = {"status": status, "bytes": len(roh), "form": form,
                        "anzahl": len(daten) if isinstance(daten, list) else None, "writes": f.writes}
            return self._antwort(True, ergebnis, beginn)
        except custom_spaces.AngabeFehler as e:
            return self._antwort(False, {"status": None, "writes": f.writes, "gesendet": False}, beginn, e.grund)
        except _Gescheitert as e:
            return self._antwort(False, {"status": e.status, "writes": f.writes, "gesendet": e.gesendet},
                                 beginn, e.grund)
        except Exception as e:  # noqa: BLE001 - nie den Fehlertext hinausgeben, er kann Inhalt tragen
            logger.warning("[custom-space] %s: %s", self.target, type(e).__name__)
            return self._antwort(False, {"status": status, "writes": f.writes, "gesendet": gesendet},
                                 beginn, NICHT_ERREICHBAR)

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

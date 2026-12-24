"""Übergabe an die Leitstelle im Gehirn: Zeichen, HTTP-Klient und der Not-Aus ohne Gehirn.

Die Formel der Zeichen steht ein zweites Mal in ``brain/the_brain/core/desktop_sprache.py``, denn das Gehirn
lässt sich hier nicht importieren. Derselbe feste Wert in den Tests beider Seiten hält sie gleich.

Kein Versuch wird von selbst wiederholt: Nach einer Zeitüberschreitung kann der Auftrag längst angenommen sein.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections import deque
from typing import Any, Callable
from urllib.parse import quote

from spaces.desktop import aufgaben

LOG = logging.getLogger("desktop.sprache.uebergabe")

KOPF_SPRACHE = "X-Vibemind-Sprache"
ZEIT_S = 5.0
ERREICHBAR_ZEIT_S = 1.5
STOPP_ZEIT_S = 12.0         # das Gehirn wartet bis zu 8 s auf einen Start, der gerade unterwegs ist
HOECHSTENS_BYTES = 64 * 1024

_GRUND = re.compile(r"[a-z0-9_]{1,60}")     # nur mit fullmatch; der Grund wird angezeigt

Senden = Callable[[str, str, "bytes | None", "dict[str, str]", float], "tuple[int, bytes]"]


class LeitstelleWeg(Exception):
    """Keine brauchbare Antwort. ``ungewiss``: Die Anfrage kann trotzdem angekommen und angenommen sein."""

    def __init__(self, text: str, *, ungewiss: bool = True) -> None:
        super().__init__(text)
        self.ungewiss = ungewiss


class LeitstelleSagtNein(Exception):
    """Die Leitstelle hat abgelehnt; ``grund`` ist ihr Code."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


def _zeichen(schluessel: str, vorsatz: str, zeit: float, text: str) -> str:
    stoff = f"{vorsatz}\n{int(zeit)}\n{text}".encode("utf-8")
    return f"{int(zeit)}." + hmac.new(schluessel.encode("utf-8"), stoff, hashlib.sha256).hexdigest()


def sprach_zeichen(schluessel: str, satz: str, zeit: float) -> str:
    """Belegt genau diesen Satz; das Gehirn nimmt es einmal und nur 60 s lang."""
    return _zeichen(schluessel, "sprache-v1", zeit, satz)


def lese_zeichen(schluessel: str, zeit: float) -> str:
    """Zum Lesen des Sammelberichts; gilt nie als Auftrag."""
    return _zeichen(schluessel, "sprache-lesen-v1", zeit, "bericht")


class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Satz und Zeichen gehen nur an die eingestellte Adresse; eine Weiterleitung kommt als Status zurück."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


# Ein leerer ProxyHandler: Sonst gälte der Proxy aus der Umgebung oder aus Windows.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OhneWeiterleitung())


def _senden(methode: str, url: str, koerper: bytes | None, koepfe: dict[str, str], zeit_s: float) -> tuple[int, bytes]:
    anfrage = urllib.request.Request(url, data=koerper, headers=koepfe, method=methode)
    try:
        with _OEFFNER.open(anfrage, timeout=zeit_s) as antwort:
            return antwort.status, antwort.read(HOECHSTENS_BYTES + 1)
    except urllib.error.HTTPError as fehler:        # auch eine Ablehnung ist eine Antwort
        with fehler:
            return fehler.code, fehler.read(HOECHSTENS_BYTES + 1)


class Klient:
    """Alle Wege der Leitstelle. Was nicht klappt, wird ``LeitstelleWeg`` oder ``LeitstelleSagtNein``."""

    def __init__(self, brain_url: str, schluessel: str, *, senden: Senden | None = None,
                 uhr: Callable[[], float] = time.time) -> None:
        self._url = brain_url
        self._schluessel = schluessel
        self._senden = senden or _senden
        self._uhr = uhr
        self._benutzt: deque[str] = deque(maxlen=50)

    def erreichbar(self) -> bool:
        """Antwortet dort jemand mit JSON? Auch eine Ablehnung zählt. Über den Schlüssel sagt es nichts. Wirft nie."""
        try:
            return self._rufe("GET", "auftrag/ping", zeit_s=ERREICHBAR_ZEIT_S)[1] is not None
        except Exception:
            return False

    def auftrag(self, text: str, ausfuehrer: str | None = None) -> dict[str, Any]:
        satz = " ".join(text.split())       # so liest ihn auch das Gehirn
        koerper = {"text": satz, "antwortweg": "sprache"}
        if ausfuehrer is not None:
            koerper["ausfuehrer"] = ausfuehrer
        antwort = _gut(*self._rufe("POST", "auftrag", koerper=koerper, zeichen=self._frisches_zeichen(satz)))
        kennung = antwort.get("id")
        if antwort.get("ok") is not True or not isinstance(kennung, str) or not kennung:
            raise LeitstelleWeg("Antwort ohne Kennung")
        return antwort

    def stand(self, auftrag_id: str) -> dict[str, Any] | None:
        status, daten = self._rufe("GET", f"auftrag/{quote(auftrag_id, safe='')}")
        return None if status == 404 else _gut(status, daten)

    def stopp(self) -> dict[str, Any]:
        return _gut(*self._rufe("POST", "stopp", zeit_s=STOPP_ZEIT_S))

    def bericht(self) -> dict[str, Any]:
        self._schluessel_da()
        return _gut(*self._rufe("GET", "bericht", zeichen=lese_zeichen(self._schluessel, self._uhr())))

    def _schluessel_da(self) -> None:
        if not self._schluessel:
            raise LeitstelleSagtNein("kein_schluessel")

    def _frisches_zeichen(self, satz: str) -> str:
        """Jeder Versuch braucht ein eigenes. Derselbe Satz in derselben Sekunde bekommt die nächste."""
        self._schluessel_da()
        zeit = int(self._uhr())
        while (zeichen := sprach_zeichen(self._schluessel, satz, zeit)) in self._benutzt:
            zeit += 1
        self._benutzt.append(zeichen)
        return zeichen

    def _rufe(self, methode: str, weg: str, *, koerper: dict[str, str] | None = None, zeichen: str | None = None,
              zeit_s: float = ZEIT_S) -> tuple[int, Any]:
        """Status und gelesenes JSON; ``None``, wenn es keins ist."""
        koepfe = {"Accept": "application/json"}
        roh = None
        if koerper is not None:
            koepfe["Content-Type"] = "application/json"
            roh = json.dumps(koerper, ensure_ascii=False).encode("utf-8")
        if zeichen is not None:
            koepfe[KOPF_SPRACHE] = zeichen
        try:
            status, antwort = self._senden(methode, f"{self._url}/api/desktop/{weg}", roh, koepfe, zeit_s)
        except (OSError, http.client.HTTPException) as fehler:
            # Nur eine abgewiesene Verbindung belegt, dass nichts ankam.
            abgewiesen = isinstance(getattr(fehler, "reason", fehler), ConnectionRefusedError)
            raise LeitstelleWeg(type(fehler).__name__, ungewiss=not abgewiesen) from fehler
        if len(antwort) > HOECHSTENS_BYTES:
            raise LeitstelleWeg("Antwort zu groß")
        try:
            return status, json.loads(antwort)
        except (ValueError, RecursionError):
            return status, None


def _gut(status: int, daten: Any) -> dict[str, Any]:
    if 200 <= status < 300:
        if not isinstance(daten, dict):
            raise LeitstelleWeg("Antwort unlesbar")
        return daten
    grund = daten.get("grund") if isinstance(daten, dict) else None
    if isinstance(grund, str) and _GRUND.fullmatch(grund):
        raise LeitstelleSagtNein(grund)
    if status >= 500:       # ein Absturz mitten in der Arbeit: Der Auftrag kann schon in der Reihe stehen
        raise LeitstelleWeg(f"Status {status}")
    raise LeitstelleSagtNein(f"http_{status}")


def not_aus_setzen() -> bool:
    """Legt die Datei ``STOP`` ins Aufgabenbuch: Jeder weitere Schritt wird abgelehnt, auch ohne das Gehirn."""
    try:
        ordner = aufgaben.ordner()
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "STOP").touch()
        return aufgaben.not_aus()
    except (OSError, aufgaben.AufgabenFehler) as fehler:
        LOG.warning("Not-Aus nicht gesetzt (%s)", type(fehler).__name__)
        return False

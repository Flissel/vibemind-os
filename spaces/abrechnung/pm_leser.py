"""Leser fuer pm-claw: ruft je Werkzeug ein `tools/call` an pm-mcp, als JSON-RPC ueber HTTP.

pm-mcp laeuft zustandslos und beantwortet einen einzelnen `tools/call` ohne `initialize` (wie
pm-claws Test `pm-mcp/tests/test_anzeige.py::_rpc`). Ein MCP-Paket braucht es dafuer nicht, httpx
genuegt. Die Antwort kommt als `text/event-stream` (es gilt die erste `data:`-Zeile mit passender
`id`) oder als `application/json`.

`PmLeser` ist der einzige, der `PmNichtErreichbar` wirft: bei Netzfehler, Zeitueberschreitung, jedem
Status ausser 200 (auch 401 und Weiterleitungen, denen er nicht folgt) und bei einer Antwort, die
auf Protokollebene nicht taugt (JSON-RPC-`error`, `result.isError`, fehlender Inhalt, kein
JSON-Objekt, mehr als `ANTWORT_MAX` Bytes). Eine Antwort `{"fehler": ...}` des Werkzeugs selbst
kommt dagegen als Dict zurueck. Ins Log geht nur der Klassenname der Ursache, nie Adresse oder Token.

Zeit: httpx misst `zeitlimit` je Phase (Verbinden, jedes einzelne Lesen). Ein Server, der tropfenweise
Daten schickt, hielte jede Lesefrist ein und den Leser beliebig lange fest. Deshalb gilt zusaetzlich
eine Gesamtfrist von `zeitlimit` ab dem Senden, geprueft beim Eintreffen der Kopfzeilen und nach jedem
Stueck des Rumpfs. Schlimmster Fall bleibt damit etwa 2 x `zeitlimit`: Verbinden kurz vor Ablauf,
dann eine Lesefrist, bis das naechste Stueck kommt oder httpx abbricht.
"""
from __future__ import annotations

import itertools
import json
import logging
import re
import time
from typing import Mapping

import httpx

from spaces.abrechnung.quellen import PmNichtErreichbar

PM_ZEITLIMIT = 5.0
ANTWORT_MAX = 1_048_576

_log = logging.getLogger("abrechnung.pm_leser")


class _Unbrauchbar(Exception):
    """Die Antwort taugt auf Protokollebene nicht. Unterklassen nennen den Grund ueber ihren Namen."""


class _StatusNicht200(_Unbrauchbar):
    pass


class _ZuGross(_Unbrauchbar):
    pass


class _FremdeArt(_Unbrauchbar):
    pass


class _OhneErgebnis(_Unbrauchbar):
    pass


class _FehlerDesProtokolls(_Unbrauchbar):
    pass


class _GesamtfristUeberschritten(_Unbrauchbar):
    pass


# SSE kennt als Zeilenende nur CRLF, CR und LF. str.splitlines() teilt auch an U+2028, U+2029, U+0085
# und anderen, die pm-mcp roh im JSON eines Werts schickt.
_SSE_ZEILENENDE = re.compile(r"\r\n|\r|\n")


class PmLeser:
    def __init__(self, url: str, token: str, transport: httpx.BaseTransport | None = None,
                 zeitlimit: float = PM_ZEITLIMIT) -> None:
        self._url = url
        self._kopf = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",     # ANTWORT_MAX gilt so fuer die Bytes auf der Leitung
        }
        self._zeitlimit = zeitlimit
        self._ids = itertools.count(1)
        # trust_env=False: keine Proxy-Variablen und kein .netrc; das Token geht nur an diese Adresse.
        self._client = httpx.Client(timeout=zeitlimit, follow_redirects=False, transport=transport,
                                    trust_env=False)

    def __repr__(self) -> str:
        return f"PmLeser(zeitlimit={self._zeitlimit})"

    def schliessen(self) -> None:
        self._client.close()

    def werkzeug(self, name: str, argumente: Mapping[str, object]) -> dict[str, object]:
        anfrage_id = next(self._ids)
        rumpf = {"jsonrpc": "2.0", "id": anfrage_id, "method": "tools/call",
                 "params": {"name": name, "arguments": dict(argumente)}}
        try:
            art, roh = self._senden(rumpf)
            return _auspacken(art, roh, anfrage_id)
        except (httpx.HTTPError, httpx.InvalidURL, _Unbrauchbar, ValueError, RecursionError) as ursache:
            _log.warning("pm-claw: keine brauchbare Antwort (%s)", type(ursache).__name__)
            # from None: die Ursache kann Adresse oder Antworttext tragen, sie bleibt hier.
            raise PmNichtErreichbar() from None

    def _senden(self, rumpf: dict[str, object]) -> tuple[str, bytes]:
        frist = time.monotonic() + self._zeitlimit
        with self._client.stream("POST", self._url, headers=self._kopf, content=json.dumps(rumpf)) as antwort:
            if antwort.status_code != 200:
                raise _StatusNicht200()
            if time.monotonic() > frist:
                raise _GesamtfristUeberschritten()
            laenge = antwort.headers.get("Content-Length", "")
            if laenge.isdigit() and int(laenge) > ANTWORT_MAX:
                raise _ZuGross()
            roh = bytearray()
            for stueck in antwort.iter_bytes():
                roh += stueck
                if len(roh) > ANTWORT_MAX:
                    raise _ZuGross()
                if time.monotonic() > frist:
                    raise _GesamtfristUeberschritten()
            art = antwort.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        return art, bytes(roh)


def _auspacken(art: str, roh: bytes, anfrage_id: int) -> dict[str, object]:
    text = roh.decode("utf-8")                 # UnicodeDecodeError ist ein ValueError
    if art == "text/event-stream":
        nachricht = _aus_sse(text, anfrage_id)
    elif art == "application/json":
        nachricht = json.loads(text)
        if not _ist_antwort_auf(nachricht, anfrage_id):
            raise _OhneErgebnis()
    else:
        raise _FremdeArt()
    if "error" in nachricht:
        raise _FehlerDesProtokolls()
    ergebnis = nachricht.get("result")
    if not isinstance(ergebnis, dict) or ergebnis.get("isError"):
        raise _FehlerDesProtokolls()
    inhalt = ergebnis.get("content")
    if not isinstance(inhalt, list) or not inhalt or not isinstance(inhalt[0], dict):
        raise _OhneErgebnis()
    text_des_werkzeugs = inhalt[0].get("text")
    if not isinstance(text_des_werkzeugs, str):
        raise _OhneErgebnis()
    wert = json.loads(text_des_werkzeugs)
    if not isinstance(wert, dict):
        raise _OhneErgebnis()
    return wert


def _ist_antwort_auf(nachricht: object, anfrage_id: int) -> bool:
    """Eine JSON-RPC-Nachricht mit genau dieser `id` (eine ganze Zahl; `true` gilt nicht als 1)."""
    if not isinstance(nachricht, dict):
        return False
    kennung = nachricht.get("id")
    return type(kennung) is int and kennung == anfrage_id


def _aus_sse(text: str, anfrage_id: int) -> dict[str, object]:
    """Die erste `data:`-Zeile, deren JSON-RPC-Nachricht die eigene `id` traegt. Andere Nachrichten
    (etwa Benachrichtigungen ohne `id`) werden uebersprungen."""
    for zeile in _SSE_ZEILENENDE.split(text):
        if not zeile.startswith("data:"):
            continue
        try:
            nachricht = json.loads(zeile[len("data:"):])
        except ValueError:
            continue
        if _ist_antwort_auf(nachricht, anfrage_id):
            return nachricht
    raise _OhneErgebnis()

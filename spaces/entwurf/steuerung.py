"""Steuerung des Entwurfsdienstes: bestellen, zeigen, abbrechen. Nur fuer Programme mit Dienstschluessel.

Browser schicken bei fremden Anfragen einen Origin mit; ein Programm tut das nicht. Darum wird jede
Anfrage mit Origin abgelehnt, auch mit richtigem Schluessel.
"""
from __future__ import annotations

import hmac
import json
import re
import time
from collections.abc import Callable
from functools import partial

from spaces.entwurf.ablage import Ablage, Auftrag
from spaces.entwurf.aussehen import MARKE
from spaces.entwurf.netz import HOST, Anfrage, Server

_KOERPER_MAX = 4 * 1024 * 1024
_TITEL_MAX = 200
_BESCHREIBUNG_MAX = 300_000
_HERKUNFT_MAX = 300
_HERKUENFTE = ("ideen", "rowboat")

_LAENGE = re.compile(r"[0-9]+")
_SURROGAT = re.compile(r"[\ud800-\udfff]")  # einzeln nicht als UTF-8 darstellbar, SQLite wirft dann
_NICHT_EINZEILIG = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")


class _Abgelehnt(Exception):
    """Die Anfrage wird mit `status` und einem festen Satz beantwortet."""

    def __init__(self, status: int, satz: str) -> None:
        super().__init__(satz)
        self.status = status
        self.satz = satz


def bauen(ablage: Ablage, schluessel: str, port: int) -> Server:
    """Gebundener, noch nicht gestarteter Server. OSError, wenn der Port belegt ist."""
    if not schluessel:
        raise ValueError("Der Dienstschluessel fehlt")  # ein leerer Kopf kaeme sonst durch
    griff = type("Griff", (_Griff,), {"ablage": ablage, "schluessel": schluessel.encode()})
    return Server((HOST, port), griff)


class _Griff(Anfrage):
    ablage: Ablage
    schluessel: bytes

    def bearbeiten(self) -> None:
        try:
            self._einlass()
            methode, aktion = self._weg()
            if self.command != methode:
                self.fehler(405, "Diese Methode gibt es hier nicht", {"Allow": methode})
                return
            status, antwort = aktion()
        except _Abgelehnt as ablehnung:
            self.fehler(ablehnung.status, ablehnung.satz)
            return
        self.antworten(status, json.dumps(antwort).encode(), "application/json")

    def _einlass(self) -> None:
        if not self.host_ok():
            raise _Abgelehnt(403, "Der Host ist nicht erlaubt")
        if "Origin" in self.headers:
            raise _Abgelehnt(403, "Anfragen aus dem Browser sind nicht erlaubt")
        # http.server liest Koepfe als latin-1; so entstehen wieder genau die gesendeten Bytes.
        if not hmac.compare_digest((self.kopf("X-Entwurf-Key") or "").encode("latin-1"), self.schluessel):
            raise _Abgelehnt(401, "Der Dienstschlüssel fehlt oder ist falsch")

    def _weg(self) -> tuple[str, Callable[[], tuple[int, dict]]]:
        match self.path.split("/"):
            case ["", "health"]:
                return "GET", lambda: (200, {"status": "ok"})
            case ["", "auftraege"]:
                return "POST", self._bestellen
            case ["", "auftraege", kennung]:
                return "GET", partial(self._zeigen, kennung)
            case ["", "auftraege", kennung, "abbrechen"]:
                return "POST", partial(self._abbrechen, kennung)
        raise _Abgelehnt(404, "Diesen Weg gibt es nicht")

    def _bestellen(self) -> tuple[int, dict]:
        auftrag, neu = self.ablage.anlegen(*_bestellung(self._json_lesen()))
        return (201 if neu else 200), {"auftrag": auftrag.kennung, "stand": auftrag.stand, "schon_bestellt": not neu}

    def _zeigen(self, kennung: str) -> tuple[int, dict]:
        auftrag = self._holen(kennung)
        return 200, {"auftrag": auftrag.kennung, "titel": auftrag.titel, "stand": auftrag.stand,
                     "fassung": auftrag.fassung, "dauer_s": _dauer(auftrag), "fehler": auftrag.fehler,
                     "ohne_markenaussehen": auftrag.ohne_marke, "vermerke": list(auftrag.vermerke)}

    def _abbrechen(self, kennung: str) -> tuple[int, dict]:
        self._holen(kennung)
        if not self.ablage.abbrechen(kennung):
            raise _Abgelehnt(409, "Der Auftrag ist schon beendet")
        return 200, {"auftrag": kennung, "stand": "abgebrochen"}

    def _holen(self, kennung: str) -> Auftrag:
        try:
            return self.ablage.hole(kennung)
        except KeyError:
            raise _Abgelehnt(404, "Diesen Auftrag gibt es nicht") from None

    def _json_lesen(self) -> object:
        if (self.kopf("Content-Type") or "").partition(";")[0].strip().lower() != "application/json":
            raise _Abgelehnt(415, "Der Inhalt muss application/json sein")
        laenge = self._laenge()
        try:
            roh = self.rfile.read(laenge)
        except TimeoutError:
            raise _Abgelehnt(408, "Der Inhalt kam nicht rechtzeitig an") from None
        if len(roh) < laenge:
            raise _Abgelehnt(400, "Der Inhalt ist unvollständig")
        try:
            return json.loads(roh.decode())
        except (ValueError, RecursionError):
            raise _Abgelehnt(400, "Der Inhalt ist kein lesbares JSON") from None

    def _laenge(self) -> int:
        if "Content-Length" not in self.headers:
            raise _Abgelehnt(411, "Die Angabe Content-Length fehlt")
        angabe = self.kopf("Content-Length") or ""
        if "Transfer-Encoding" in self.headers or not _LAENGE.fullmatch(angabe):
            raise _Abgelehnt(400, "Die Länge des Inhalts ist nicht eindeutig angegeben")
        # Zuerst die Stellen zaehlen: int() wirft bei sehr langen Zahlen.
        if len(angabe) > 10 or int(angabe) > _KOERPER_MAX:
            raise _Abgelehnt(413, "Der Inhalt ist zu groß")
        return int(angabe)


def _bestellung(inhalt: object) -> tuple[str, str, str, str, str]:
    """Titel, Beschreibung, Marke, Art und Kennung der Herkunft, wie `Ablage.anlegen` sie nimmt."""
    if not isinstance(inhalt, dict):
        raise _Abgelehnt(400, "Der Inhalt muss ein JSON-Objekt sein")
    if inhalt.keys() - {"titel", "beschreibung", "marke", "herkunft"}:
        raise _Abgelehnt(400, "Die Bestellung enthält ein unbekanntes Feld")
    titel, beschreibung = inhalt.get("titel"), inhalt.get("beschreibung")
    if not _einzeiliger_text(titel, _TITEL_MAX):
        raise _Abgelehnt(400, f"titel muss eine Zeile Text mit höchstens {_TITEL_MAX} Zeichen sein")
    if not _text(beschreibung, _BESCHREIBUNG_MAX) or _SURROGAT.search(beschreibung):
        raise _Abgelehnt(400, f"beschreibung muss Text mit höchstens {_BESCHREIBUNG_MAX} Zeichen sein")
    marke = "" if inhalt.get("marke") is None else inhalt["marke"]
    if not isinstance(marke, str) or marke and not MARKE.fullmatch(marke):
        raise _Abgelehnt(400, "marke ist keine gültige Kennung einer Marke")
    herkunft = inhalt.get("herkunft")
    if not isinstance(herkunft, dict) or herkunft.keys() != {"art", "kennung"}:
        raise _Abgelehnt(400, "herkunft muss genau art und kennung enthalten")
    if herkunft["art"] not in _HERKUENFTE:
        raise _Abgelehnt(400, f"herkunft.art muss {' oder '.join(_HERKUENFTE)} sein")
    if not _einzeiliger_text(herkunft["kennung"], _HERKUNFT_MAX):
        raise _Abgelehnt(400, f"herkunft.kennung muss eine Zeile Text mit höchstens {_HERKUNFT_MAX} Zeichen sein")
    return titel, beschreibung, marke, herkunft["art"], herkunft["kennung"]


def _text(wert: object, hoechstens: int) -> bool:
    return isinstance(wert, str) and len(wert) <= hoechstens and bool(wert.strip())


def _einzeiliger_text(wert: object, hoechstens: int) -> bool:
    return _text(wert, hoechstens) and not _NICHT_EINZEILIG.search(wert)


def _dauer(auftrag: Auftrag) -> int | None:
    if auftrag.gestartet is None:
        return None
    ende = time.time() if auftrag.beendet is None else auftrag.beendet
    return max(0, int(ende - auftrag.gestartet))

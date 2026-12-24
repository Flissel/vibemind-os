"""Schmale Schicht zum Entwurfswerkzeug: Projekt, Hochladen, Lauf, Dateien. Nur HTTP auf 127.0.0.1.

Am echten Werkzeug (0.27.4) ausprobiert ist jeder Aufruf ausser dem Abbrechen (unten "ungeprueft"), der ganze Weg nur
mit einer Attrappe statt der CLI und nur bis `succeeded`. Alles, was zurueckkommt, gilt als fremde Eingabe.
"""
from __future__ import annotations

import http.client
import json
import re
import secrets
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote

_JSON_MAX = 5 * 1024 * 1024
_BASIS = re.compile(r"http://127\.0\.0\.1:([0-9]{1,5})")
_TOKEN = re.compile(r"[\x21-\x7e]+")
_KENNUNG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_LAUFSTAENDE = ("queued", "running", "succeeded", "failed", "canceled")


class WerkzeugFehler(Exception):
    """`art` ist "nicht_erreichbar", "abgelehnt" oder "antwort". Der Text nennt nie Token oder Antwortinhalt."""

    def __init__(self, art: str, text: str, status: int | None = None) -> None:
        super().__init__(text)
        self.art = art
        self.status = status


@dataclass(frozen=True)
class Datei:
    pfad: str
    groesse: int | None


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    # Nicht erst `redirect_request`: Davor zerlegt urllib die fremde Location und kann daran scheitern.
    def http_error_302(self, *_: object) -> None:
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


class _FristSocket(socket.socket):
    """Gibt jedem Lesen und Senden nur den Rest einer gemeinsamen Frist."""

    ende: float

    def _rest_setzen(self) -> None:
        rest = self.ende - time.monotonic()
        if rest <= 0:
            raise TimeoutError("Frist abgelaufen")
        self.settimeout(rest)

    def recv_into(self, *args: object) -> int:
        self._rest_setzen()
        return super().recv_into(*args)

    def sendall(self, *args: object) -> None:
        self._rest_setzen()
        super().sendall(*args)


class _Antwort(http.client.HTTPResponse):
    def _safe_read(self, amt: int) -> bytes:
        # Eine Blockgroesse von -1 hiesse sonst: alles bis zum Ende lesen, an jeder Grenze vorbei.
        # Andere negative Groessen lehnt schon das Lesen selbst mit ValueError ab.
        if amt < 0:
            raise ValueError("negative Blockgroesse")
        return super()._safe_read(amt)


class _FristVerbindung(http.client.HTTPConnection):
    """`timeout` gilt fuer die ganze Anfrage. Sonst haelt eine tropfende Antwort den Aufrufer beliebig lange."""

    response_class = _Antwort

    def connect(self) -> None:
        beginn = time.monotonic()
        super().connect()
        frist = self.sock.gettimeout()
        if frist is not None:
            self.sock = _FristSocket(fileno=self.sock.detach())
            self.sock.ende = beginn + frist


class _FristHandler(urllib.request.HTTPHandler):
    def http_open(self, anfrage: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_FristVerbindung, anfrage)


def oeffner() -> urllib.request.OpenerDirector:
    """Oeffner ohne Proxy und ohne Umleitungen: Beides truege den Schluessel an fremde Stellen.

    `timeout` beim Oeffnen begrenzt die ganze Anfrage bis zum letzten gelesenen Byte, aber nur bei http://.
    """
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineUmleitung, _FristHandler)


class Werkzeug:
    def __init__(self, basis_url: str, token: str, *, frist_s: float = 30.0) -> None:
        treffer = _BASIS.fullmatch(basis_url)
        if treffer is None or not 0 < int(treffer[1]) < 65536:
            raise ValueError("Adresse des Entwurfswerkzeugs muss http://127.0.0.1:<port> sein")
        if not _TOKEN.fullmatch(token):  # http.client schriebe den Token sonst in seinen Fehlertext
            raise ValueError("Token des Entwurfswerkzeugs fehlt oder enthaelt unerlaubte Zeichen")
        self._basis = basis_url
        self._token = token
        self._frist_s = frist_s
        self._oeffner = oeffner()

    def projekt_anlegen(self, kennung: str, titel: str) -> str:
        eigene = f"entwurf-{kennung}"
        # Ohne den Schalter darf der Agent zuerst einen Fragebogen schicken, und den beantwortet hier niemand.
        angaben = {"id": eigene, "name": titel, "skipDiscoveryBrief": True}
        antwort = self._json("POST", "/api/projects", angaben)
        projekt = antwort.get("project")
        return _kennung((projekt if isinstance(projekt, dict) else antwort).get("id", eigene))

    def hochladen(self, projekt: str, dateien: Mapping[str, bytes]) -> None:
        if not dateien:
            return
        koerper, typ = _formular(dateien)
        self._json("POST", f"/api/projects/{quote(projekt, safe='')}/upload", koerper, typ)

    def lauf_starten(self, projekt: str, text: str) -> str:
        angaben = {"projectId": projekt, "agentId": "claude", "message": text}
        return _kennung(self._json("POST", "/api/runs", angaben).get("runId"))

    def lauf_stand(self, lauf: str) -> str:
        """Stand laut Werkzeug; "unbekannt", wenn es den Lauf nicht kennt."""
        try:
            stand = self._json("GET", f"/api/runs/{quote(lauf, safe='')}").get("status")
        except WerkzeugFehler as fehler:
            if fehler.status == 404:
                return "unbekannt"
            raise
        if stand not in _LAUFSTAENDE:
            raise WerkzeugFehler("antwort", "Entwurfswerkzeug meldet keinen bekannten Laufstand")
        return stand

    def lauf_abbrechen(self, lauf: str) -> None:
        """Bestmoeglich, wirft nie. Ob der Lauf wirklich endet, zeigt nur `lauf_stand`."""
        try:
            # Ungeprueft: am Quelltext gelesen, nie ausgeloest.
            self._anfrage("POST", f"/api/runs/{quote(lauf, safe='')}/cancel", _JSON_MAX, b"{}")
        except WerkzeugFehler:
            pass

    def dateien(self, projekt: str) -> list[Datei]:
        """Dateiliste des Projekts. Die Pfade sind ungeprueft und gehen vor Gebrauch durch `pfade.teile`."""
        eintraege = self._json("GET", f"/api/projects/{quote(projekt, safe='')}/files").get("files")
        if not isinstance(eintraege, list):
            raise WerkzeugFehler("antwort", "Entwurfswerkzeug liefert keine Dateiliste")
        return [_datei(eintrag) for eintrag in eintraege]

    def datei_holen(self, projekt: str, pfad: str, grenze: int) -> bytes | None:
        """Inhalt der Datei; None, wenn sie groesser als `grenze` ist."""
        # `files/` statt `raw/`: `raw` schickt HTML durch die Aufbereitung der Vorschau.
        return self._anfrage("GET", f"/api/projects/{quote(projekt, safe='')}/files/{quote(pfad, safe='/')}", grenze)

    def _json(self, methode: str, weg: str, koerper: dict | bytes | None = None,
              typ: str = "application/json") -> dict:
        if isinstance(koerper, dict):
            koerper = json.dumps(koerper).encode()
        roh = self._anfrage(methode, weg, _JSON_MAX, koerper, typ)
        if roh is None:
            raise WerkzeugFehler("antwort", "Antwort des Entwurfswerkzeugs ist zu gross")
        try:
            antwort = json.loads(roh)
        except (ValueError, RecursionError):
            antwort = None
        if not isinstance(antwort, dict):
            raise WerkzeugFehler("antwort", "Antwort des Entwurfswerkzeugs ist kein JSON-Objekt")
        return antwort

    def _anfrage(self, methode: str, weg: str, grenze: int, koerper: bytes | None = None,
                 typ: str = "application/json") -> bytes | None:
        """Koerper der Antwort; None, wenn er groesser als `grenze` ist."""
        kopf = {"Authorization": f"Bearer {self._token}"}
        if koerper is not None:
            kopf["Content-Type"] = typ
        anfrage = urllib.request.Request(self._basis + weg, data=koerper, headers=kopf, method=methode)
        try:
            with self._oeffner.open(anfrage, timeout=self._frist_s) as antwort:
                inhalt = antwort.read(grenze + 1)
                # read(n) meldet einen abgerissenen Koerper nicht, `length` zaehlt den fehlenden Rest.
                abgerissen = len(inhalt) <= grenze and bool(antwort.length)
        except urllib.error.HTTPError as fehler:
            fehler.close()
            raise WerkzeugFehler("abgelehnt", f"Entwurfswerkzeug antwortet mit {fehler.code}", fehler.code) from None
        except (OSError, http.client.IncompleteRead):
            raise WerkzeugFehler("nicht_erreichbar", "Entwurfswerkzeug ist nicht erreichbar") from None
        except (http.client.HTTPException, ValueError):  # ValueError: negative Blockgroesse, siehe _Antwort
            raise WerkzeugFehler("antwort", "Entwurfswerkzeug antwortet nicht mit lesbarem HTTP") from None
        if abgerissen:
            raise WerkzeugFehler("nicht_erreichbar", "Verbindung zum Entwurfswerkzeug ist abgerissen")
        return inhalt if len(inhalt) <= grenze else None


def _kennung(wert: object) -> str:
    if not isinstance(wert, str) or not _KENNUNG.fullmatch(wert):
        raise WerkzeugFehler("antwort", "Entwurfswerkzeug liefert keine gueltige Kennung")
    return wert


def _datei(eintrag: object) -> Datei:
    pfad = eintrag.get("path") if isinstance(eintrag, dict) else None
    if not isinstance(pfad, str):
        raise WerkzeugFehler("antwort", "Dateiliste des Entwurfswerkzeugs ist unlesbar")
    groesse = eintrag.get("size")
    return Datei(pfad, groesse if type(groesse) is int and groesse >= 0 else None)  # type: True ist auch ein int


def _formular(dateien: Mapping[str, bytes]) -> tuple[bytes, str]:
    """multipart/form-data mit einem Feld je Datei."""
    trenner = f"entwurf-{secrets.token_hex(16)}"
    stuecke = []
    for name, inhalt in dateien.items():
        name = name.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")  # wie Browser es tun
        stuecke += [f'--{trenner}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n".encode(), inhalt, b"\r\n"]
    return b"".join([*stuecke, f"--{trenner}--\r\n".encode()]), f"multipart/form-data; boundary={trenner}"

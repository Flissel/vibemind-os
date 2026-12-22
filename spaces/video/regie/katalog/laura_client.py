"""Kleiner HTTP-Client fuer Laura, den Video-Auswertedienst auf demselben Rechner.

Grenzen, die hier gelten:

- Gesprochen wird nur mit ``http://127.0.0.1``. Jede andere Adresse (auch der Name ``localhost``, IPv6, Angaben mit
  Nutzerteil, Abfrage oder Anker, ein Punkt hinter dem Host) wird abgelehnt, bevor eine Anfrage entsteht.
  ``senden_urllib`` prueft die Adresse noch einmal, folgt keiner Weiterleitung und nutzt keinen Proxy aus der Umgebung.
- Laura holt nie etwas aus einer Adresse: der Import kennt hier nur einen Dateipfad auf diesem Rechner.
- Das Token steht in keinem Satz, keinem ``repr`` und keiner Ausnahmekette. Saetze entstehen ausserhalb von
  ``except``-Bloecken, damit keine fremde Ausnahme mit ihrem Text daran haengt.
- Lauras Antworten sind fremde Eingabe: falsches JSON, falsche Form, zu grosse Rumpfe werden zu ``LauraFehler``.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

VORGABE_URL = "http://127.0.0.1:8765"
ERLAUBTER_HOST = "127.0.0.1"
ANTWORT_MAX_BYTES = 16 * 1024 * 1024
RUMPF_IM_SATZ = 200
PROJEKTE_GRENZE = 200
JPEG_ANFANG = b"\xff\xd8"
METHODEN = ("GET", "POST")
# Lauras Vorgabe "base" verhoert sich bei deutschen Fachwoertern zu oft; "small" rechnet auch auf dem Prozessor.
# Ihre Vorgabe "adaptive" uebersieht weiche Folienwechsel, Kapiteltafeln und Einblendungen; "histogram" findet sie.
STUFEN = {"scene": True, "asr": True, "diarize": False, "align": False, "model": "small", "detector": "histogram"}

_FREMDE_ADRESSE = "Laura wird nur unter http://127.0.0.1 angesprochen; die eingestellte Adresse ist eine andere."

Sender = Callable[[str, str, bytes | None, dict[str, str], float], tuple[int, bytes]]


class LauraFehler(RuntimeError):
    """Laura ist nicht erreichbar, antwortet unerwartet, oder die Adresse ist nicht erlaubt. Der Satz traegt nie ein
    Token."""


def _adresse_pruefen(url: object, *, nur_basis: bool) -> str:
    """Gibt ``url`` ohne Schraegstrich am Ende zurueck, wenn sie auf ``http://127.0.0.1[:port]`` zeigt.

    Sonst ``LauraFehler`` mit einem festen Satz: die Adresse selbst kommt nie in den Satz, sie kann Zugangsdaten tragen.
    """
    if (not isinstance(url, str) or not url or not url.isascii() or "\\" in url or "#" in url
            or any(z.isspace() or not z.isprintable() for z in url)):
        raise LauraFehler(_FREMDE_ADRESSE)
    erlaubt = False
    try:
        teile = urllib.parse.urlsplit(url)
        port = teile.port
    except ValueError:
        pass  # der Satz entsteht unten, ohne die Ausnahme mit der Adresse im Text
    else:
        netz = {ERLAUBTER_HOST} if port is None else {f"{ERLAUBTER_HOST}:{port}"}
        erlaubt = (teile.scheme == "http" and teile.hostname == ERLAUBTER_HOST and teile.netloc in netz
                   and (port is None or 0 < port < 65536) and teile.username is None and teile.password is None)
        if nur_basis:
            erlaubt = erlaubt and teile.path in ("", "/") and not teile.query and "?" not in url
        else:
            erlaubt = erlaubt and teile.path.startswith("/")
    if not erlaubt:
        raise LauraFehler(_FREMDE_ADRESSE)
    return url.rstrip("/") if nur_basis else url


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: die 3xx-Antwort kommt als ``(code, rumpf)`` zurueck und ist fuer den Client ein
    Fehler. So kann keine Antwort eine Anfrage an einen anderen Rechner lenken."""

    def redirect_request(self, req: urllib.request.Request, fp: IO[bytes] | None, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _oeffner() -> urllib.request.OpenerDirector:
    """Oeffner ohne Proxy (ein leerer ``ProxyHandler`` ersetzt den aus der Umgebung) und ohne Weiterleitung."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineWeiterleitung())


def _lesen(antwort: Any, *, deckeln: bool) -> bytes:
    grenze = ANTWORT_MAX_BYTES
    daten = antwort.read(grenze + 1)
    if len(daten) > grenze:
        if not deckeln:
            return bytes(daten[:grenze])
        raise LauraFehler(f"Lauras Antwort ist groesser als {grenze} Bytes; gelesen wird hoechstens so viel.")
    return bytes(daten)


def senden_urllib(methode: str, url: str, daten: bytes | None, kopf: dict[str, str],
                  zeitlimit_s: float) -> tuple[int, bytes]:
    """Eine echte Anfrage an Laura. HTTP-Fehler und 3xx kommen als ``(code, rumpf)``, Verbindungsfehler werfen."""
    _adresse_pruefen(url, nur_basis=False)
    if methode not in METHODEN:
        raise LauraFehler("Laura wird hier nur mit GET oder POST angesprochen.")
    anfrage = urllib.request.Request(url, data=daten, headers=kopf, method=methode)
    try:
        with _oeffner().open(anfrage, timeout=zeitlimit_s) as antwort:
            return int(antwort.status), _lesen(antwort, deckeln=True)
    except urllib.error.HTTPError as fehler:
        try:
            rumpf = _lesen(fehler, deckeln=False) if fehler.fp is not None else b""
        finally:
            with contextlib.suppress(Exception):  # Schliessen darf die Antwort nicht verdecken
                fehler.close()
        return int(fehler.code), rumpf


def _kennung(wert: object) -> str:
    """Eine Kennung, die sicher in einen Pfad darf: maskiert, nicht leer, kein ``.`` oder ``..``, nur druckbare
    Zeichen. Sonst ``LauraFehler``; der Satz nennt die Kennung nicht."""
    maskiert = None
    if isinstance(wert, str) and wert not in ("", ".", "..") and wert.isprintable():
        try:
            maskiert = urllib.parse.quote(wert, safe="")
        except ValueError:  # z. B. ein einzelnes Surrogat; der Satz entsteht unten
            maskiert = None
    if maskiert is None:
        raise LauraFehler("Eine Kennung fuer Laura fehlt oder ist unbrauchbar.")
    return maskiert


def _token_formen(token: str) -> list[str]:
    """Das Token roh, URL-kodiert und JSON-maskiert, laengste zuerst; leer ergibt keine Form."""
    if not token:
        return []
    return sorted({token, urllib.parse.quote(token, safe=""), json.dumps(token)[1:-1]}, key=len, reverse=True)


def _ohne_token(text: str, token: str) -> str:
    for form in _token_formen(token):
        text = text.replace(form, "<token>")
    return text


def _kurz(rumpf: bytes, token: str) -> str:
    text = _ohne_token(rumpf.decode("utf-8", "replace"), token)
    return " ".join(text.split())[:RUMPF_IM_SATZ]


@dataclass
class LauraClient:
    """Spricht mit Laura unter ``basis``. ``senden`` ist der einzige Netzgriff; Tests geben eine Attrappe."""

    basis: str = VORGABE_URL
    token: str = field(default="", repr=False)
    zeitlimit_s: float = 30.0
    senden: Sender = senden_urllib

    def __post_init__(self) -> None:
        self.basis = _adresse_pruefen(self.basis, nur_basis=True)
        if not isinstance(self.token, str) or any(not 0x21 <= ord(z) <= 0x7E for z in self.token):
            raise LauraFehler("Das Laura-Token enthaelt unzulaessige Zeichen.")
        zeit = self.zeitlimit_s
        gueltig = False
        if not isinstance(zeit, bool) and isinstance(zeit, (int, float)):
            with contextlib.suppress(OverflowError):  # eine riesige ganze Zahl passt in keine Gleitkommazahl
                gueltig = math.isfinite(float(zeit)) and zeit > 0
        if not gueltig:
            raise LauraFehler("Das Zeitlimit fuer Laura muss eine positive Zahl sein.")

    # --- Bausteine ------------------------------------------------------------------------------------------------

    def _ohne_token(self, satz: str) -> str:
        return _ohne_token(satz, self.token)

    def _fehler(self, satz: str) -> LauraFehler:
        return LauraFehler(self._ohne_token(satz))

    def _anfrage(self, methode: str, pfad: str, muster: str,
                 nutzlast: dict[str, Any] | None = None) -> tuple[int, bytes]:
        kopf: dict[str, str] = {}
        daten = None
        if nutzlast is not None:
            daten = json.dumps(nutzlast).encode("utf-8")
            kopf["Content-Type"] = "application/json"
        if self.token:
            kopf["X-Laura-Token"] = self.token
        satz = None
        antwort: object = None
        try:
            antwort = self.senden(methode, self.basis + pfad, daten, kopf, self.zeitlimit_s)
        except LauraFehler as fehler:
            satz = str(fehler)
        except (OSError, http.client.HTTPException, ValueError) as fehler:
            satz = f"Laura ist nicht erreichbar ({type(fehler).__name__})."
        if satz is not None:
            raise self._fehler(satz)  # ausserhalb von except: keine fremde Ausnahme haengt daran
        if (not isinstance(antwort, tuple) or len(antwort) != 2 or isinstance(antwort[0], bool)
                or not isinstance(antwort[0], int) or not isinstance(antwort[1], (bytes, bytearray))):
            raise self._fehler(f"Laura liefert auf {methode} {muster} keine lesbare Antwort.")
        return antwort[0], bytes(antwort[1])

    def _pruefen(self, code: int, rumpf: bytes, erwartet: int, methode: str, muster: str) -> None:
        if code != erwartet:
            kurz = _kurz(rumpf, self.token)
            satz = f"Laura antwortet {code} auf {methode} {muster}"
            raise self._fehler(f"{satz}: {kurz}" if kurz else f"{satz}.")

    def _json(self, code: int, rumpf: bytes, erwartet: int, methode: str, muster: str) -> object:
        self._pruefen(code, rumpf, erwartet, methode, muster)
        gelesen = True
        wert: object = None
        try:
            wert = json.loads(rumpf)
        except (ValueError, RecursionError):
            gelesen = False
        if not gelesen:
            raise self._fehler(f"Laura antwortet auf {methode} {muster} nicht mit gueltigem JSON.")
        return wert

    def _form(self, methode: str, muster: str) -> LauraFehler:
        return self._fehler(f"Laura antwortet auf {methode} {muster} in unerwarteter Form.")

    def _objekt(self, methode: str, pfad: str, muster: str, erwartet: int,
                nutzlast: dict[str, Any] | None = None) -> dict[str, Any]:
        code, rumpf = self._anfrage(methode, pfad, muster, nutzlast)
        wert = self._json(code, rumpf, erwartet, methode, muster)
        if not isinstance(wert, dict):
            raise self._form(methode, muster)
        return wert

    def _liste(self, methode: str, pfad: str, muster: str) -> list[dict[str, Any]]:
        code, rumpf = self._anfrage(methode, pfad, muster)
        wert = self._json(code, rumpf, 200, methode, muster)
        if not isinstance(wert, list) or not all(isinstance(eintrag, dict) for eintrag in wert):
            raise self._form(methode, muster)
        return wert

    def _text(self, objekt: dict[str, Any], schluessel: str, methode: str, muster: str) -> str:
        wert = objekt.get(schluessel)
        if not isinstance(wert, str) or not wert:
            raise self._form(methode, muster)
        return wert

    # --- Methoden -------------------------------------------------------------------------------------------------

    def erreichbar(self) -> None:
        """``GET /healthz`` muss 200 mit ``status == "ok"`` liefern."""
        if self._objekt("GET", "/healthz", "/healthz", 200).get("status") != "ok":
            raise self._fehler('Laura meldet auf GET /healthz nicht "ok".')

    def projekt_sichern(self, name: str) -> str:
        """Kennung des Projekts ``name``; gibt es keins unter den ersten 200, wird es angelegt."""
        for projekt in self._liste("GET", f"/projects?limit={PROJEKTE_GRENZE}", "/projects"):
            if projekt.get("name") == name:
                return self._text(projekt, "id", "GET", "/projects")
        angelegt = self._objekt("POST", "/projects", "/projects", 201, {"name": name})
        return self._text(angelegt, "id", "POST", "/projects")

    def importieren(self, projekt_id: str, datei: Path, anzeige: str) -> str:
        """Laura liest die Datei von diesem Rechner ein; Rueckgabe ist die Kennung des neuen Assets.

        ``datei`` muss ein ``Path`` auf eine vorhandene gewoehnliche Datei sein, sonst ``LauraFehler`` ohne Pfad im
        Satz und ohne Anfrage."""
        muster = "/projects/{id}/assets/import"
        pfad = None
        if isinstance(datei, Path):
            with contextlib.suppress(OSError, ValueError):  # der Satz entsteht unten, ohne den Pfad
                pfad = str(datei.resolve()) if datei.is_file() else None
        if pfad is None:
            raise LauraFehler("Die Videodatei fuer Laura fehlt oder ist keine gewoehnliche Datei.")
        nutzlast = {"source_path": pfad, "display_name": anzeige}
        antwort = self._objekt("POST", f"/projects/{_kennung(projekt_id)}/assets/import", muster, 202, nutzlast)
        return self._text(antwort, "asset_id", "POST", muster)

    def import_stand(self, asset_id: str) -> dict[str, Any]:
        """``{"phase", "error"}``; ``phase`` ist Text, ``error`` Text oder ``None``."""
        muster = "/assets/{id}/import-status"
        antwort = self._objekt("GET", f"/assets/{_kennung(asset_id)}/import-status", muster, 200)
        phase, fehler = antwort.get("phase"), antwort.get("error")
        if not isinstance(phase, str) or not phase or not (fehler is None or isinstance(fehler, str)):
            raise self._form("GET", muster)
        return {"phase": phase, "error": fehler}

    def asset(self, asset_id: str) -> dict[str, Any]:
        """``{"rate_num", "rate_den", "duration_frames"}``, jeweils ganze Zahl oder ``None`` (vor der Probe)."""
        muster = "/assets/{id}"
        antwort = self._objekt("GET", f"/assets/{_kennung(asset_id)}", muster, 200)
        werte = {schluessel: antwort.get(schluessel) for schluessel in ("rate_num", "rate_den", "duration_frames")}
        for wert in werte.values():
            if wert is not None and (isinstance(wert, bool) or not isinstance(wert, int)):
                raise self._form("GET", muster)
        return werte

    def auswertung_starten(self, asset_id: str) -> str:
        """Startet Szenen- und Spracherkennung; Rueckgabe ist die Kennung des Laufs."""
        muster = "/assets/{id}/analysis"
        antwort = self._objekt("POST", f"/assets/{_kennung(asset_id)}/analysis", muster, 202, dict(STUFEN))
        return self._text(antwort, "analysis_run_id", "POST", muster)

    def auswertung(self, asset_id: str) -> dict[str, Any] | None:
        """``{"id", "status", "diagnostics"}`` des letzten Laufs, ``None`` wenn es keinen gibt (404).

        ``id`` ist die Kennung des Laufs (dieselbe, die ``auswertung_starten`` liefert), wenn sie als Kennung taugt
        (nicht leerer, druckbarer Text, nicht ``.`` oder ``..``); sonst ``None``. Eine fehlende oder unbrauchbare
        ``id`` ist kein Fehler: der Aufrufer entscheidet."""
        muster = "/assets/{id}/analysis/latest"
        code, rumpf = self._anfrage("GET", f"/assets/{_kennung(asset_id)}/analysis/latest", muster)
        if code == 404:
            return None
        antwort = self._json(code, rumpf, 200, "GET", muster)
        if not isinstance(antwort, dict):
            raise self._form("GET", muster)
        status = self._text(antwort, "status", "GET", muster)
        diagnose = antwort.get("diagnostics", {})
        if not isinstance(diagnose, dict):
            raise self._form("GET", muster)
        kennung = antwort.get("id")
        if not (isinstance(kennung, str) and kennung not in ("", ".", "..") and kennung.isprintable()):
            kennung = None
        return {"id": kennung, "status": status, "diagnostics": diagnose}

    def schnitte(self, asset_id: str) -> list[dict[str, Any]]:
        """Lauras Schnitte (shots) mit ``src_in_frame``, ``src_out_frame_exclusive``, ``method``; ungeprueft."""
        return self._liste("GET", f"/assets/{_kennung(asset_id)}/shots", "/assets/{id}/shots")

    def transkript(self, asset_id: str) -> list[dict[str, Any]]:
        """Lauras Transkript-Segmente mit ``start_frame``, ``end_frame``, ``text``; ungeprueft."""
        return self._liste("GET", f"/assets/{_kennung(asset_id)}/transcript", "/assets/{id}/transcript")

    def bild(self, asset_id: str, frame: int) -> bytes:
        """Ein Einzelbild als JPEG."""
        if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
            raise LauraFehler("Die Bildnummer fuer Laura muss eine ganze Zahl ab 0 sein.")
        muster = "/assets/{id}/frame/{frame}"
        code, rumpf = self._anfrage("GET", f"/assets/{_kennung(asset_id)}/frame/{frame}", muster)
        self._pruefen(code, rumpf, 200, "GET", muster)
        if not rumpf.startswith(JPEG_ANFANG):
            raise self._fehler(f"Laura liefert fuer Bild {frame} kein JPEG.")
        return rumpf


def client_aus_umgebung() -> LauraClient:
    """Client aus ``LAURA_API_URL`` (sonst ``VORGABE_URL``) und ``LAURA_TOKEN``; fremde Adressen scheitern sofort."""
    basis = os.environ.get("LAURA_API_URL", "").strip() or VORGABE_URL
    return LauraClient(basis=basis, token=os.environ.get("LAURA_TOKEN", "").strip())

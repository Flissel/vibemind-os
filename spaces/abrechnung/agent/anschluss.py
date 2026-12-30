"""Anschluss des Abrechnungs-Agenten an die Abrechnung: HTTP mit fester Liste erlaubter Wege.

Umgebung (nur Namen werden je genannt, nie Werte):
- `ABRECHNUNG_AGENT_URL`: Ursprung der Abrechnung, `https://<host>[:port]` oder
  `http://127.0.0.1|localhost|[::1][:port]` (http nur zum eigenen Rechner). Kein Pfad, keine Abfrage,
  keine Zugangsdaten in der Adresse.
- `ABRECHNUNG_AGENT_SCHLUESSEL_DATEI`: Pfad einer Datei mit dem Programm-Schluessel. Sie wird bei jeder
  Anfrage neu gelesen; Leerraum und Zeilenenden fallen weg, die Form prueft
  `spaces.zugang.schluessel.form_gueltig`.
- `ABRECHNUNG_AGENT_CA_DATEI` (optional): PEM-Datei. Ist sie gesetzt, prueft der Anschluss TLS nur gegen
  diese Datei (Hostname-Pruefung an), nicht gegen den Zertifikatsspeicher des Systems. Ohne sie zaehlen unter
  Windows nur die Wurzeln des Rechners, nicht die dort abgelegten Zwischenzertifikate
  (`spaces.zugang.vertrauen`); auf anderen Systemen gilt der Standard von Python.

Was nicht in `WEGE` steht, verlaesst den Rechner nicht (`ValueError` vor dem Senden). Das ist die
zweite Sperre neben den Rechten des Dienstes. Kein Proxy, keine Weiterleitung, Zeitlimit je Anfrage,
Antwort hoechstens `ANTWORT_MAX` Bytes. Dieses Modul schreibt nichts auf stdout oder stderr.

Nur Standardbibliothek, `spaces.zugang.schluessel` und `spaces.zugang.vertrauen` (laeuft unter dem Python
des PC).
"""
from __future__ import annotations

import http.client
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any, NamedTuple

from spaces.zugang import vertrauen
from spaces.zugang.schluessel import form_gueltig

ZEITLIMIT_S = 30
ANTWORT_MAX = 1_048_576
_SCHLUESSEL_DATEI_MAX = 4096

URL_VAR = "ABRECHNUNG_AGENT_URL"
SCHLUESSEL_DATEI_VAR = "ABRECHNUNG_AGENT_SCHLUESSEL_DATEI"
CA_DATEI_VAR = "ABRECHNUNG_AGENT_CA_DATEI"

NICHT_EINGERICHTET = "Der Abrechnungs-Agent ist nicht eingerichtet: {name} fehlt oder gilt nicht."
NICHT_ERREICHBAR = "Die Abrechnung ist nicht erreichbar."
SCHLUESSEL_ABGELEHNT = "Die Abrechnung lehnt den Schlüssel ab."
NICHT_ERLAUBT = "Das darf der Agent nicht."

ANGEBOT_MUSTER = r"[0-9a-f]{32}"
PROJEKT_MUSTER = r"[a-z0-9][a-z0-9-]{0,79}"   # = speicher.PROJEKT_MUSTER
KONTAKT_MUSTER = r"[A-Za-z0-9._-]{1,100}"

WEGE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"/v1/ich")),
    ("GET", re.compile(r"/v1/preisliste")),
    ("GET", re.compile(r"/v1/angebote")),
    ("GET", re.compile(rf"/v1/angebote/{ANGEBOT_MUSTER}")),
    ("GET", re.compile(r"/v1/quellen/projekte")),
    ("GET", re.compile(rf"/v1/quellen/projekte/{PROJEKT_MUSTER}")),
    ("GET", re.compile(rf"/v1/quellen/kontakte/{KONTAKT_MUSTER}")),
    ("GET", re.compile(rf"/v1/quellen/kontakte/{KONTAKT_MUSTER}/mails")),
    ("POST", re.compile(r"/v1/angebote")),
    ("PUT", re.compile(rf"/v1/angebote/{ANGEBOT_MUSTER}")),
)

_LOKAL = frozenset({"127.0.0.1", "localhost", "::1"})

# (Methode, Pfad samt Abfrage, Rumpf) -> (Status, Koerper)
Senden = Callable[[str, str, bytes | None], tuple[int, bytes]]


class NichtEingerichtet(Exception):
    """Eine Variable fehlt oder gilt nicht. Traegt nur ihren Namen, nie den Wert."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.name = name
        self.text = NICHT_EINGERICHTET.format(name=name)


class Abgelehnt(Exception):
    """Die Abrechnung hat abgelehnt oder ist nicht erreichbar; `text` ist ein fester deutscher Satz
    oder der eigene Text des Dienstes aus `{"fehler": ...}`."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


class Einstellung(NamedTuple):
    url: str
    schluessel_datei: str
    ca_datei: str | None


def _url_gueltig(wert: str) -> str | None:
    """Liefert den Ursprung ohne Schraegstrich am Ende oder None."""
    if not wert or wert != wert.strip() or any(z.isspace() or ord(z) < 32 for z in wert):
        return None
    try:
        teile = urllib.parse.urlsplit(wert)
        teile.port  # wirft bei ungueltigem Port
    except ValueError:
        return None
    host = teile.hostname
    if not host or teile.username is not None or teile.password is not None:
        return None
    if teile.path not in ("", "/") or teile.query or teile.fragment or "?" in wert or "#" in wert:
        return None
    if teile.scheme == "https":
        pass
    elif teile.scheme == "http":
        if host not in _LOKAL:
            return None
    else:
        return None
    return f"{teile.scheme}://{teile.netloc}"


def _ca_kontext(ca_datei: str) -> ssl.SSLContext:
    """TLS-Kontext, der nur die Zertifikate der Datei kennt (Pruefung und Hostname an).

    Bewusst weder `ssl.create_default_context()` noch `load_default_certs()`: Beide holten den
    Zertifikatsspeicher des Systems zurueck. Wie `_ca_kontext` in spaces/auftragsbuch/bruecke.py.
    """
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    kontext.verify_mode = ssl.CERT_REQUIRED
    kontext.check_hostname = True
    try:
        kontext.load_verify_locations(cafile=ca_datei)
    except (OSError, ssl.SSLError, ValueError):
        raise NichtEingerichtet(CA_DATEI_VAR) from None
    if kontext.cert_store_stats()["x509"] == 0:  # manche OpenSSL-Staende melden eine leere Datei nicht
        raise NichtEingerichtet(CA_DATEI_VAR)
    return kontext


def einstellung(umgebung: Mapping[str, str]) -> Einstellung:
    """Liest die Einstellung; wirft `NichtEingerichtet` mit dem Namen der ersten fehlenden oder
    ungueltigen Variablen. Eine leere CA-Variable gilt als nicht gesetzt."""
    url = _url_gueltig(umgebung.get(URL_VAR) or "")
    if url is None:
        raise NichtEingerichtet(URL_VAR)
    datei = (umgebung.get(SCHLUESSEL_DATEI_VAR) or "").strip()
    if not datei:
        raise NichtEingerichtet(SCHLUESSEL_DATEI_VAR)
    ca = (umgebung.get(CA_DATEI_VAR) or "").strip() or None
    if ca is not None:
        _ca_kontext(ca)
    return Einstellung(url, datei, ca)


def _schluessel_lesen(datei: str) -> str:
    try:
        with open(datei, "rb") as f:
            roh = f.read(_SCHLUESSEL_DATEI_MAX + 1)
        wert = roh.decode("utf-8-sig").strip()
    except (OSError, UnicodeDecodeError, ValueError):
        raise NichtEingerichtet(SCHLUESSEL_DATEI_VAR) from None
    if len(roh) > _SCHLUESSEL_DATEI_MAX or not form_gueltig(wert):
        raise NichtEingerichtet(SCHLUESSEL_DATEI_VAR)
    return wert


class _KeinRedirect(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: Der Schluessel darf nur an die eingestellte Adresse gehen."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _opener(ca_datei: str | None) -> urllib.request.OpenerDirector:
    """Eigener Opener ohne Proxy (Umgebung, Registry) und ohne Weiterleitung.

    Mit `ca_datei` zaehlt nur die Datei. Ohne sie zaehlen unter Windows nur die Wurzeln des Rechners
    (spaces/zugang/vertrauen.py), sonst gilt der Standard von Python.
    """
    handler: list[Any] = [urllib.request.ProxyHandler({}), _KeinRedirect()]
    kontext = _ca_kontext(ca_datei) if ca_datei else vertrauen.system_kontext()
    if kontext is not None:
        handler.append(urllib.request.HTTPSHandler(context=kontext))
    return urllib.request.build_opener(*handler)


def http_senden(e: Einstellung, zeitlimit_s: float = ZEITLIMIT_S) -> Senden:
    """Baut die Sendefunktion. HTTP-Fehlerstatus (auch 3xx) kommen als Ergebnis zurueck; nicht
    erreichbar und Zeitlimit sind `OSError` bzw. `http.client.HTTPException`. Gelesen werden
    hoechstens `ANTWORT_MAX + 1` Bytes. Der Schluessel wird bei jedem Aufruf neu aus der Datei gelesen
    (`NichtEingerichtet` bei fehlender oder ungueltiger Datei); eine nicht ladbare CA-Datei wirft
    schon hier."""
    opener = _opener(e.ca_datei)

    def senden(methode: str, pfad: str, rumpf: bytes | None) -> tuple[int, bytes]:
        kopf = {"Authorization": f"Bearer {_schluessel_lesen(e.schluessel_datei)}",
                "Accept": "application/json"}
        if rumpf is not None:
            kopf["Content-Type"] = "application/json"
        anfrage = urllib.request.Request(e.url + pfad, data=rumpf, headers=kopf, method=methode)
        try:
            with opener.open(anfrage, timeout=zeitlimit_s) as antwort:
                return antwort.status, antwort.read(ANTWORT_MAX + 1)
        except urllib.error.HTTPError as fehler:
            try:
                return fehler.code, fehler.read(ANTWORT_MAX + 1)
            finally:
                fehler.close()

    return senden


def _weg_erlaubt(methode: str, pfad: str) -> bool:
    teile = pfad.split("/")
    if any(t in (".", "..") for t in teile):  # kein Weg, den ein Normalisierer umbiegen koennte
        return False
    return any(m == methode and muster.fullmatch(pfad) for m, muster in WEGE)


def _fehler_text(koerper: bytes) -> str | None:
    try:
        daten = json.loads(koerper.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    text = daten.get("fehler") if isinstance(daten, dict) else None
    return text.strip() if isinstance(text, str) and text.strip() else None


class Abrechnung:
    """Spricht mit der Abrechnung, nur ueber die Wege in `WEGE`."""

    def __init__(self, senden: Senden) -> None:
        self._senden = senden

    def anfragen(self, methode: str, pfad: str, rumpf: dict[str, Any] | None = None) -> object:
        """Liefert das JSON einer 2xx-Antwort. Ein Weg ausserhalb von `WEGE` (oder ein GET mit Rumpf,
        ein POST/PUT ohne) wirft `ValueError`, bevor etwas gesendet wird. Sonst `Abgelehnt`:
        401 -> SCHLUESSEL_ABGELEHNT; 400-499 -> Text aus `{"fehler": ...}`, bei 403 ohne Text
        NICHT_ERLAUBT; alles andere (3xx, 5xx, Netz, Zeitlimit, zu grosse oder kaputte Antwort)
        -> NICHT_ERREICHBAR. `NichtEingerichtet` aus dem Sender geht unveraendert durch."""
        if not _weg_erlaubt(methode, pfad):
            raise ValueError("Weg nicht erlaubt")
        if (methode == "GET") != (rumpf is None) or (rumpf is not None and not isinstance(rumpf, dict)):
            raise ValueError("Rumpf passt nicht zur Methode")
        daten = None if rumpf is None else json.dumps(rumpf, ensure_ascii=False).encode("utf-8")
        try:
            status, koerper = self._senden(methode, pfad, daten)
        except (OSError, http.client.HTTPException):
            raise Abgelehnt(NICHT_ERREICHBAR) from None
        if len(koerper) > ANTWORT_MAX:
            raise Abgelehnt(NICHT_ERREICHBAR)
        if 200 <= status < 300:
            if not koerper.strip():
                return None
            try:
                return json.loads(koerper.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise Abgelehnt(NICHT_ERREICHBAR) from None
        if status == 401:
            raise Abgelehnt(SCHLUESSEL_ABGELEHNT)
        if 400 <= status < 500:
            text = _fehler_text(koerper)
            if text is not None:
                raise Abgelehnt(text)
            raise Abgelehnt(NICHT_ERLAUBT if status == 403 else NICHT_ERREICHBAR)
        raise Abgelehnt(NICHT_ERREICHBAR)

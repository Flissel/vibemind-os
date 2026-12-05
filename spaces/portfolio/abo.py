"""Anschluss an die eigene Shim-Instanz des Abos: eine Frage, ein JSON-Objekt zurueck.

Der Shim ist ein OpenAI-faehiger HTTP-Dienst auf 127.0.0.1, der je Anfrage `claude -p` ohne
Werkzeuge und ohne Gedaechtnis laufen laesst und `Authorization: Bearer <schluessel>` verlangt.
Er haelt sich nicht an `response_format`; der Inhalt kann in einem ```json-Zaun stehen oder von
Text umgeben sein. Zurueck kommt genau ein JSON-Objekt, sonst `AboFehler`.

Fehler tragen nur ein Grundwort ("nicht_erreichbar", "budget", "antwort_unbrauchbar"), nie den
Schluessel, die Adresse oder den Antworttext. Es wird nichts protokolliert.
"""
from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

Grund = Literal["nicht_erreichbar", "budget", "antwort_unbrauchbar"]

ERLAUBTER_ANFANG = "http://127.0.0.1:"
KOERPER_MAX = 4 * 1024 * 1024  # mehr liest der Anschluss von einer Antwort nicht
_ZAUN = re.compile(r"```(?:json)?[ \t]*\r?\n?(.*?)```", re.DOTALL | re.IGNORECASE)
_KLAMMER_AUF = re.compile(r"[{\[]")


class AboFehler(Exception):
    """Die Frage an das Abo ist gescheitert; `grund` sagt nur, woran."""

    def __init__(self, grund: Grund) -> None:
        super().__init__(grund)
        self.grund: Grund = grund


def url_erlaubt(url: str) -> bool:
    """Nur `http://127.0.0.1:<port>...`, ohne Anmeldeteil und ohne anderen Rechner."""
    if not url.startswith(ERLAUBTER_ANFANG):
        return False
    try:
        teile = urlsplit(url)
        port = teile.port
    except ValueError:
        return False
    return (teile.scheme == "http" and teile.hostname == "127.0.0.1" and port is not None
            and teile.username is None and teile.password is None)


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    # Eine Umleitung truege den Schluessel an eine andere Adresse; sie endet als HTTP-Fehler.
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


# Ohne Proxy (auch keinen aus Umgebung oder Registry) und ohne Umleitungen.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineUmleitung())


@dataclass(frozen=True)
class AboAnschluss:
    """Wohin gefragt wird, mit welchem Schluessel und welchem Modell."""

    url: str  # z. B. "http://127.0.0.1:8165/v1"
    schluessel: str = field(repr=False)
    modell: str = "claude-code-sonnet"
    zeitgrenze_s: int = 280

    def __post_init__(self) -> None:
        if not url_erlaubt(self.url):
            raise ValueError("Der Abo-Anschluss spricht nur mit http://127.0.0.1:<port>")

    def json_fragen(self, system: str, nachrichten: Sequence[tuple[str, str]]) -> dict:
        """Fragt einmal und gibt das eine JSON-Objekt der Antwort zurueck.

        `nachrichten` sind Paare (Rolle, Text) nach der Systemnachricht, z. B. ("user", ...).
        """
        koerper = json.dumps({
            "model": self.modell,
            "messages": [{"role": "system", "content": system},
                         *({"role": rolle, "content": text} for rolle, text in nachrichten)],
            "response_format": {"type": "json_object"},
        }).encode("utf-8")
        anfrage = urllib.request.Request(
            self.url.rstrip("/") + "/chat/completions", data=koerper, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.schluessel}"},
        )
        inhalt = _inhalt(_senden(anfrage, self.zeitgrenze_s))
        if inhalt.lstrip().startswith("budget:"):
            raise AboFehler("budget")
        return json_objekt(inhalt)


def _senden(anfrage: urllib.request.Request, zeitgrenze_s: float) -> bytes:
    try:
        with _OEFFNER.open(anfrage, timeout=zeitgrenze_s) as antwort:
            return antwort.read(KOERPER_MAX)
    except urllib.error.HTTPError as fehler:
        grund = _grund_fuer_http(fehler)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        grund = "nicht_erreichbar"  # Verbindung, Zeitgrenze, abgebrochene Antwort
    raise AboFehler(grund) from None


def _grund_fuer_http(fehler: urllib.error.HTTPError) -> Grund:
    try:
        if fehler.code in (401, 403):
            return "nicht_erreichbar"
        try:
            text = fehler.read(KOERPER_MAX).decode("utf-8", errors="replace")
        except (OSError, http.client.HTTPException, ValueError):
            text = ""
        return "budget" if "budget:" in text else "nicht_erreichbar"
    finally:
        fehler.close()


def _inhalt(roh: bytes) -> str:
    """`choices[0].message.content` als Text, sonst `antwort_unbrauchbar`."""
    try:
        daten = json.loads(roh.decode("utf-8"))
        inhalt = daten["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise AboFehler("antwort_unbrauchbar") from None
    if not isinstance(inhalt, str):
        raise AboFehler("antwort_unbrauchbar")
    return inhalt


def json_objekt(inhalt: str) -> dict:
    """Das eine JSON-Objekt auf oberster Ebene im Inhalt, sonst `AboFehler("antwort_unbrauchbar")`.

    Steht genau ein ```json-Zaun im Inhalt, zaehlt nur, was darin steht. Gesucht wird von jedem
    `{` und `[` aus; was sich dort als JSON lesen laesst, wird uebersprungen, Objekte darin sind
    also nicht auf oberster Ebene. Listen, Zahlen und Text zaehlen nicht als Objekt.
    """
    zaeune = _ZAUN.findall(inhalt)
    text = zaeune[0] if len(zaeune) == 1 else inhalt
    leser = json.JSONDecoder()
    objekte: list[dict] = []
    stelle = 0
    while True:
        treffer = _KLAMMER_AUF.search(text, stelle)
        if treffer is None:
            break
        try:
            wert, ende = leser.raw_decode(text, treffer.start())
        except ValueError:
            stelle = treffer.start() + 1
            continue
        if isinstance(wert, dict):
            objekte.append(wert)
        stelle = ende
    if len(objekte) != 1:
        raise AboFehler("antwort_unbrauchbar")
    return objekte[0]


def anschluss_aus_umgebung(umgebung: Mapping[str, str]) -> AboAnschluss | None:
    """Der Anschluss aus `PORTFOLIO_ABO_URL` und `PORTFOLIO_ABO_SCHLUESSEL`, sonst None.

    Beide sind noetig; `PORTFOLIO_ABO_MODELL` ist freiwillig. Werte werden beschnitten (eine
    Umgebung mit CRLF soll keinen Wagenruecklauf in den Schluessel tragen). Eine Adresse, die
    nicht `http://127.0.0.1:<port>` ist, ergibt None.
    """
    url = (umgebung.get("PORTFOLIO_ABO_URL") or "").strip().rstrip("/")
    schluessel = (umgebung.get("PORTFOLIO_ABO_SCHLUESSEL") or "").strip()
    modell = (umgebung.get("PORTFOLIO_ABO_MODELL") or "").strip()
    if not url or not schluessel or not url_erlaubt(url):
        return None
    if modell:
        return AboAnschluss(url=url, schluessel=schluessel, modell=modell)
    return AboAnschluss(url=url, schluessel=schluessel)

"""Einstellungen des Portfolio-Dienstes aus der Umgebung. Fehlt etwas oder ist es falsch, startet der Dienst
nicht. Muster: spaces/abrechnung/einstellungen.py.

    VIBEMIND_ZUGANG_STUFE_PORTFOLIO  muss `scharf` sein; einen alten Weg und einen Dienst-Schluessel gibt es nicht
    PORTFOLIO_DSN_FILE               Datei mit der Verbindung zur Datenbank (Pflicht)
    VIBEMIND_ZUGANG_ORGANISATION     Kurzname der eingestellten Organisation (Pflicht): die Heim-Marke, in der jede
                                     Anfrage ohne Kopf X-VibeMind-Organisation arbeitet (zutritt.py)
    PORTFOLIO_HOST                   Vorgabe 127.0.0.1
    PORTFOLIO_PORT                   Pflicht, 1 bis 65535, ohne Vorgabe (der Wert kommt aus der Registry)
    PORTFOLIO_ABO_URL                freiwillig, nur http://127.0.0.1:<port>; ohne sie keine Laeufe des Agenten
    PORTFOLIO_ABO_SCHLUESSEL_FILE    Datei mit dem Schluessel des Abos; Pflicht, wenn PORTFOLIO_ABO_URL gesetzt ist
    PORTFOLIO_ABO_MODELL             freiwillig, das Modell des Abos

Geheimnisse kommen nur aus Dateien (`*_FILE`), ihr Inhalt wird mit strip() gelesen, damit ein Zeilenende (auch
CRLF) nicht Teil des Werts wird. Den Schluessel des Abos reichen die Einstellungen an
`abo.anschluss_aus_umgebung` weiter; abo.py liest selbst keine Datei. Eine Meldung nennt den Namen der
Einstellung, nie Wert, Inhalt oder Pfad; `repr` zeigt weder die Verbindung noch den Schluessel.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from psycopg.conninfo import conninfo_to_dict

from spaces.portfolio.abo import AboAnschluss, anschluss_aus_umgebung
from spaces.portfolio.zutritt import DIENST
from spaces.zugang.einlass import einstellungen_lesen

HOST_VORGABE = "127.0.0.1"
NUR_SCHARF = "Der Portfolio-Space läuft nur auf der Stufe scharf."
_SICHTBAR = re.compile(r"[\x21-\x7e]+")  # sichtbares ASCII; ein Leerzeichen passt in keinen Bearer-Wert


def _pflicht(env: Mapping[str, str], name: str) -> str:
    wert = (env.get(name) or "").strip()
    if not wert:
        raise ValueError(f"{name} fehlt")
    return wert


def _aus_datei(env: Mapping[str, str], name: str) -> str:
    pfad = _pflicht(env, name)
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):  # ValueError: kein UTF-8, oder ein NUL im Pfad ("embedded null byte")
        raise ValueError(f"{name}: Datei nicht lesbar") from None
    if not wert:
        raise ValueError(f"{name}: Datei ist leer")
    return wert


def _stufe(env: Mapping[str, str]) -> None:
    """Nur ausdruecklich `scharf` startet. Der Einlass liest Leeres als `aus` und Unbekanntes als `scharf`; beides
    reicht hier nicht."""
    if (env.get("VIBEMIND_ZUGANG_STUFE_" + DIENST.upper()) or "").strip().lower() != "scharf":
        raise ValueError(NUR_SCHARF)


def dsn_lesen(env: Mapping[str, str]) -> str:
    """Die Verbindung aus `PORTFOLIO_DSN_FILE`; auch fuer verwalten.py."""
    name = "PORTFOLIO_DSN_FILE"
    dsn = _aus_datei(env, name)
    try:
        conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001 - die Meldung von psycopg kann Teile des Werts enthalten
        raise ValueError(f"{name}: keine gültige Verbindungsangabe") from None
    return dsn


def organisation_lesen(env: Mapping[str, str]) -> str:
    """Der Kurzname aus `VIBEMIND_ZUGANG_ORGANISATION`, so wie der Einlass ihn liest; auch fuer verwalten.py."""
    name = "VIBEMIND_ZUGANG_ORGANISATION"
    _pflicht(env, name)
    gelesen = einstellungen_lesen(env, DIENST).organisation
    if not gelesen:  # der Einlass laesst nur einen gueltigen Kurznamen stehen
        raise ValueError(f"{name} ist kein Kurzname")
    return gelesen


def _port(env: Mapping[str, str]) -> int:
    name = "PORTFOLIO_PORT"
    roh = _pflicht(env, name)
    if not roh.isascii() or not roh.isdigit() or len(roh) > 5:
        raise ValueError(f"{name} ist keine Zahl von 1 bis 65535")
    port = int(roh)
    if not 1 <= port <= 65535:
        raise ValueError(f"{name} ausserhalb 1 bis 65535")
    return port


def _abo(env: Mapping[str, str]) -> AboAnschluss | None:
    """Der Anschluss an das Abo, oder None ohne `PORTFOLIO_ABO_URL`. Ist die Adresse gesetzt, aber unbrauchbar,
    startet der Dienst nicht: still ohne Agent zu laufen, waere ein Fehler, den niemand sieht."""
    url = (env.get("PORTFOLIO_ABO_URL") or "").strip()
    if not url:
        return None
    name = "PORTFOLIO_ABO_SCHLUESSEL_FILE"
    schluessel = _aus_datei(env, name)
    if not _SICHTBAR.fullmatch(schluessel):
        raise ValueError(f"{name}: nur sichtbares ASCII")
    umgebung = {"PORTFOLIO_ABO_URL": url, "PORTFOLIO_ABO_SCHLUESSEL": schluessel}
    modell = (env.get("PORTFOLIO_ABO_MODELL") or "").strip()
    if modell:
        umgebung["PORTFOLIO_ABO_MODELL"] = modell
    anschluss = anschluss_aus_umgebung(umgebung)
    if anschluss is None:
        raise ValueError("PORTFOLIO_ABO_URL: nur http://127.0.0.1:<port> ist erlaubt")
    return anschluss


@dataclass(frozen=True)
class Einstellungen:
    dsn: str = field(repr=False)
    organisation: str
    host: str
    port: int
    abo: AboAnschluss | None  # zeigt in `repr` nie den Schluessel

    @classmethod
    def aus_umgebung(cls, env: Mapping[str, str]) -> Einstellungen:
        _stufe(env)
        return cls(
            dsn=dsn_lesen(env),
            organisation=organisation_lesen(env),
            host=(env.get("PORTFOLIO_HOST") or HOST_VORGABE).strip() or HOST_VORGABE,
            port=_port(env),
            abo=_abo(env),
        )

"""Einstellungen der Abrechnung aus der Umgebung. Fehlt etwas oder ist es falsch, startet der
Dienst nicht.

    ABRECHNUNG_DSN_FILE             Datei mit der Verbindung zur Datenbank (Pflicht)
    ABRECHNUNG_AUSSTELLER_FILE      Datei mit einem JSON-Objekt: name, anschrift, mail, hinweis (Pflicht); gilt fuer
                                    die eingestellte Organisation, solange sie keine Firmendaten hat (aussteller.py)
    ABRECHNUNG_SCHLUESSEL_FILE      Datei mit dem eigenen Schluessel des Dienstes; Pflicht auf den Stufen
                                    `aus` und `melden`, mindestens 32 Zeichen, nur sichtbares ASCII
    VIBEMIND_ZUGANG_ORGANISATION    Kurzname der Organisation, in der jeder Angemeldete arbeitet (Pflicht)
    ABRECHNUNG_HOST                 Vorgabe 127.0.0.1
    ABRECHNUNG_PORT                 Vorgabe 8176
    ABRECHNUNG_PM_URL               Adresse von pm-mcp (pm-claw); leer heisst pm aus. Sonst https, oder
                                    http nur zum eigenen Rechner, ohne Benutzer und Passwort
    ABRECHNUNG_PM_TOKEN_FILE        Datei mit dem Token der pm-Rolle `abrechnung`; nur gelesen, wenn
                                    ABRECHNUNG_PM_URL gesetzt ist, dann Pflicht, mindestens 32 Zeichen,
                                    nur sichtbares ASCII
    ABRECHNUNG_SALES_SCHEMA         Schema von Sales mit den Lesefunktionen, Vorgabe `sales`
    ABRECHNUNG_SALES_KENNUNG        Kennung des Programm-Schluessels von Sales beim Zugangsdienst, ohne
                                    `key:`; 1 bis 100 Zeichen aus Buchstaben, Ziffern, _ und -. Leer
                                    heisst: kein Schluessel ist Sales (zutritt.py)

Die Stufe liest der Einlass (`VIBEMIND_ZUGANG_STUFE_ABRECHNUNG`); hier wird sie nur gebraucht, um
zu wissen, ob der eigene Schluessel Pflicht ist. Geheimnisse kommen nur aus Dateien (`*_FILE`), ihr
Inhalt wird mit strip() gelesen, damit ein Zeilenende (auch CRLF) nicht Teil des Werts wird. Eine
Meldung nennt den Namen der Einstellung, nie Wert, Inhalt oder Pfad; `repr` zeigt weder die
Verbindung noch den Schluessel.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from psycopg.conninfo import conninfo_to_dict

from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.zutritt import DIENST
from spaces.zugang.einlass import einstellungen_lesen

HOST_VORGABE = "127.0.0.1"
PORT_VORGABE = 8176
SCHLUESSEL_MIN = 32
_SCHLUESSEL = re.compile(r"[\x21-\x7e]+")      # sichtbares ASCII; ein Leerzeichen passt in keinen Bearer-Wert
_AUSSTELLER_FELDER = ("name", "anschrift", "mail", "hinweis")
_EIGENER_RECHNER = {"127.0.0.1", "localhost", "::1"}   # wie der Einlass (spaces/zugang/einlass.py)
SALES_SCHEMA_VORGABE = "sales"
_SALES_SCHEMA = re.compile(r"sales(_[a-z][a-z0-9_]{0,30})?")   # wie sales-claw selbst
_SALES_KENNUNG = re.compile(r"[A-Za-z0-9_-]{1,100}")


def _pflicht(env: Mapping[str, str], name: str) -> str:
    wert = (env.get(name) or "").strip()
    if not wert:
        raise ValueError(f"{name} fehlt")
    return wert


def _aus_datei(env: Mapping[str, str], name: str) -> str:
    pfad = _pflicht(env, name)
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):    # ValueError: kein UTF-8, oder ein NUL im Pfad ("embedded null byte")
        raise ValueError(f"{name}: Datei nicht lesbar") from None
    if not wert:
        raise ValueError(f"{name}: Datei ist leer")
    return wert


def _dsn(env: Mapping[str, str]) -> str:
    name = "ABRECHNUNG_DSN_FILE"
    dsn = _aus_datei(env, name)
    try:
        conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001 - die Meldung von psycopg kann Teile des Werts enthalten
        raise ValueError(f"{name}: keine gültige Verbindungsangabe") from None
    return dsn


def _aussteller(env: Mapping[str, str]) -> Aussteller:
    name = "ABRECHNUNG_AUSSTELLER_FILE"
    inhalt = _aus_datei(env, name)
    try:
        daten = json.loads(inhalt)
    except ValueError:      # die Meldung von json nennt Teile des Inhalts
        raise ValueError(f"{name}: kein gültiges JSON") from None
    if not isinstance(daten, dict):
        raise ValueError(f"{name}: kein JSON-Objekt")
    werte: dict[str, str] = {}
    for feld in _AUSSTELLER_FELDER:
        wert = daten.get(feld)
        if not isinstance(wert, str):
            raise ValueError(f"{name}: Feld {feld} fehlt oder ist kein Text")
        werte[feld] = wert.strip()
    if not werte["name"]:
        raise ValueError(f"{name}: Feld name ist leer")
    return Aussteller(**werte)


def _schluessel(env: Mapping[str, str], stufe: str) -> str | None:
    name = "ABRECHNUNG_SCHLUESSEL_FILE"
    if not (env.get(name) or "").strip():
        if stufe in ("aus", "melden"):
            raise ValueError(f"{name} fehlt (Pflicht auf der Stufe {stufe})")
        return None
    wert = _aus_datei(env, name)
    if len(wert) < SCHLUESSEL_MIN or not _SCHLUESSEL.fullmatch(wert):
        raise ValueError(f"{name}: mindestens {SCHLUESSEL_MIN} Zeichen, nur sichtbares ASCII")
    return wert


def _pm_url(env: Mapping[str, str]) -> str | None:
    """Regel wie beim Einlass (`_adresse`): https, oder http nur zum eigenen Rechner; ohne Benutzer,
    Passwort, Anfrage und Anker. Leer heisst pm aus. Anders als dort wird Falsches nicht leer,
    sondern haelt den Start an."""
    name = "ABRECHNUNG_PM_URL"
    text = (env.get(name) or "").strip()
    if not text:
        return None
    falsch = ValueError(f"{name}: nur https, oder http zum eigenen Rechner; ohne Benutzer, Passwort, "
                        "Anfrage und Anker")
    try:
        teile = urllib.parse.urlsplit(text)
        host = teile.hostname or ""
        teile.port  # wirft bei einem Port, der keine Zahl ist
    except ValueError:
        raise falsch from None
    if not host or teile.username is not None or teile.password is not None or teile.query or teile.fragment:
        raise falsch
    if "?" in text or "#" in text:
        raise falsch
    if teile.scheme != "https" and not (teile.scheme == "http" and host in _EIGENER_RECHNER):
        raise falsch
    return urllib.parse.urlunsplit((teile.scheme, teile.netloc, teile.path.rstrip("/"), "", ""))


def _pm_token(env: Mapping[str, str], pm_url: str | None) -> str | None:
    name = "ABRECHNUNG_PM_TOKEN_FILE"
    if pm_url is None:          # pm aus: die Datei wird gar nicht gelesen
        return None
    wert = _aus_datei(env, name)
    if len(wert) < SCHLUESSEL_MIN or not _SCHLUESSEL.fullmatch(wert):
        raise ValueError(f"{name}: mindestens {SCHLUESSEL_MIN} Zeichen, nur sichtbares ASCII")
    return wert


def _sales_schema(env: Mapping[str, str]) -> str:
    name = "ABRECHNUNG_SALES_SCHEMA"
    schema = (env.get(name) or "").strip() or SALES_SCHEMA_VORGABE
    if not _SALES_SCHEMA.fullmatch(schema):
        raise ValueError(f"{name}: nur sales oder sales_ mit Kleinbuchstaben, Ziffern und _")
    return schema


def _sales_kennung(env: Mapping[str, str]) -> str | None:
    name = "ABRECHNUNG_SALES_KENNUNG"
    kennung = (env.get(name) or "").strip()
    if not kennung:
        return None
    if not _SALES_KENNUNG.fullmatch(kennung):
        raise ValueError(f"{name}: 1 bis 100 Zeichen aus Buchstaben, Ziffern, _ und -, ohne key:")
    return kennung


def _organisation(env: Mapping[str, str], gelesen: str) -> str:
    name = "VIBEMIND_ZUGANG_ORGANISATION"
    _pflicht(env, name)
    if not gelesen:       # der Einlass laesst nur einen gueltigen Kurznamen stehen
        raise ValueError(f"{name} ist kein Kurzname")
    return gelesen


def _port(env: Mapping[str, str]) -> int:
    name = "ABRECHNUNG_PORT"
    roh = (env.get(name) or str(PORT_VORGABE)).strip()
    if not roh.isascii() or not roh.isdigit():
        raise ValueError(f"{name} ist keine Zahl")
    port = int(roh)
    if not 1 <= port <= 65535:
        raise ValueError(f"{name} ausserhalb 1 bis 65535")
    return port


@dataclass(frozen=True)
class Einstellungen:
    dsn: str = field(repr=False)
    aussteller: Aussteller
    schluessel: str | None = field(repr=False)
    organisation: str
    host: str
    port: int
    pm_url: str | None                    # None heisst pm aus
    pm_token: str | None = field(repr=False)
    sales_schema: str
    sales_kennung: str | None             # None heisst: kein Schluessel ist Sales

    @classmethod
    def aus_umgebung(cls, env: Mapping[str, str]) -> Einstellungen:
        zugang = einstellungen_lesen(env, DIENST)
        pm_url = _pm_url(env)
        return cls(
            dsn=_dsn(env),
            aussteller=_aussteller(env),
            schluessel=_schluessel(env, zugang.stufe),
            organisation=_organisation(env, zugang.organisation),
            host=(env.get("ABRECHNUNG_HOST") or HOST_VORGABE).strip() or HOST_VORGABE,
            port=_port(env),
            pm_url=pm_url,
            pm_token=_pm_token(env, pm_url),
            sales_schema=_sales_schema(env),
            sales_kennung=_sales_kennung(env),
        )

"""Kopf mit dem Zugangsschluessel der Organisation.

Das Gehirn schickt ``Authorization: Bearer vmk_...`` nur an Urspruenge aus
``VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE`` (mit Komma getrennt). Der Schluessel kommt ueber
``geheimnis("VIBEMIND_ZUGANG_SCHLUESSEL")``, also auch aus ``..._FILE``. Ein BOM und Leerraum am Rand
werden entfernt. Hat der Schluessel nicht die erwartete Form, gibt es keinen Kopf und je Prozess
genau eine Warnung, nie mit dem Wert. Ein Ursprung zaehlt nur mit http oder https und ohne
Zugangsdaten in der Adresse. Weiterleitungen sind Sache der Aufrufer: sie folgen keiner mit Kopf.
Eine Anfrage mit Kopf geht nie ueber einen Proxy aus der Umgebung (``HTTP_PROXY`` usw.), sonst laege
der Schluessel bei ihm, bei http sogar im Klartext: ``oeffner_ohne_proxy()`` fuer urllib,
``ohne_proxy()`` als ``proxies=`` fuer requests.
"""
from __future__ import annotations

import logging
import os
import re
import urllib.request
from typing import Dict, Mapping, Optional
from urllib.parse import urlsplit

from .geheimnis import geheimnis

logger = logging.getLogger("brain.zugang_kopf")

SCHLUESSEL_FORM = re.compile(r"vmk_[A-Za-z0-9_-]{43}")

_NAME = "VIBEMIND_ZUGANG_SCHLUESSEL"
_ZIELE = "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE"
_STANDARDPORT = {"http": 80, "https": 443}

_gewarnt: set = set()


def _warnung_zuruecksetzen() -> None:
    """Nur fuer Tests: die einmaligen Warnungen wieder scharf machen."""
    _gewarnt.clear()


def _einmal_warnen(zeile: str) -> None:
    """Je Prozess jede Zeile hoechstens einmal; nie mit einem Wert."""
    if zeile not in _gewarnt:
        _gewarnt.add(zeile)
        logger.warning(zeile)


def oeffner_ohne_proxy() -> urllib.request.OpenerDirector:
    """urllib-Oeffner ohne Proxy; Weiterleitung und ``add_unredirected_header`` wirken wie bei ``urlopen``."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ohne_proxy() -> Dict[str, None]:
    """``proxies=`` fuer requests: kein Proxy aus der Umgebung, auch nicht ``ALL_PROXY``.

    Jedes Mal neu, denn requests ergaenzt das Woerterbuch beim Zusammenfuehren mit der Umgebung."""
    return {"http": None, "https": None, "all": None}


def ursprung(url: str) -> str:
    """``"schema://host:port"`` klein, Standardport ergaenzt; ``""`` bei Unsinn.

    Nur http und https; Adressen mit Zugangsdaten (``user:pw@``) gelten als Unsinn.
    """
    try:
        teile = urlsplit((url or "").strip())
        schema = teile.scheme.lower()
        if schema not in _STANDARDPORT:
            return ""
        if "@" in teile.netloc:
            return ""
        host = (teile.hostname or "").lower()
        if not host or any(z.isspace() for z in host):
            return ""
        port = teile.port
    except ValueError:
        return ""
    if port is None:
        port = _STANDARDPORT[schema]
    if ":" in host:
        host = f"[{host}]"
    return f"{schema}://{host}:{port}"


def _ziele(u: Mapping[str, str]) -> set:
    roh = u.get(_ZIELE) or ""
    return {o for o in (ursprung(e) for e in roh.split(",")) if o}


def kopf_fuer(url: str, umgebung: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """``{"Authorization": "Bearer vmk_..."}`` fuer gelistete Urspruenge, sonst ``{}``."""
    u = os.environ if umgebung is None else umgebung
    ziel = ursprung(url)
    if not ziel or ziel not in _ziele(u):
        return {}
    try:
        roh = geheimnis(_NAME, u)
    except ValueError:  # Datei nicht in UTF-8 (UnicodeDecodeError)
        _einmal_warnen("zugang-kopf: Schluesseldatei nicht lesbar")
        return {}
    schluessel = roh.lstrip("\ufeff").strip()
    if not schluessel:
        return {}
    if not SCHLUESSEL_FORM.fullmatch(schluessel):
        _einmal_warnen("zugang-kopf: Schluessel hat nicht die erwartete Form")
        return {}
    return {"Authorization": f"Bearer {schluessel}"}

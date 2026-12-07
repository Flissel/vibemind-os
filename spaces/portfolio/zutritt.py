"""Zutritt: wer anfragt, entscheidet der Einlass des Zugangsdienstes (spaces/zugang/einlass.py).

Muster: spaces/abrechnung/zutritt.py, ohne Dienst-Schluessel und ohne alten Weg: Jeder Wert geht an die
Auskunft nach dem Bereich `portfolio` (`alt_erlaubt=False`). Der Wert kommt nur aus `Authorization: Bearer`,
nie aus einem Cookie oder der Adresse. Die Entscheidung wird so uebersetzt:

    member:<id>              Angemeldet, mit dem Mitglied zu dieser Kennung (None: noch nicht eingeordnet)
    key:<id>                 403, Programm-Schluessel kommen erst mit Stufe 4
    ohne Wert, unbekannt     401
    Bereich fehlt, fremde
    Organisation, gesperrt   403
    Zugangsdienst stumm      503

Jeder Angemeldete arbeitet in der Organisation des Dienstes. Der Einlass merkt sich nur die Anmeldung, keine
Stufe: Abteilung und Stufe liest der Dienst bei jeder Anfrage frisch aus dem Speicher. Was der Einlass
durchlaesst, aber zu keiner Kennung passt, bleibt zu (503), nie offen.
"""
from __future__ import annotations

import logging
from typing import Callable

from starlette.requests import Request

from spaces.portfolio.dienst import Abgelehnt, Angemeldet
from spaces.portfolio.modell import ZUGANG_KENNUNG_MAX, hat_nullzeichen
from spaces.portfolio.speicher import Speicher
from spaces.zugang.einlass import Einlass, Entscheidung, bearer_aus

BEREICH = "portfolio"
DIENST = "portfolio"
SCHLUESSEL_OHNE_ZUGANG = "Programm-Schlüssel haben im Portfolio noch keinen Zugang."

_log = logging.getLogger("portfolio.zutritt")


def _art(subjekt: str) -> str | None:
    """`member` oder `key`, wenn das Subjekt eine Kennung ist, die der Speicher annaehme; sonst None."""
    vorsatz, doppelpunkt, kennung = subjekt.partition(":")
    if (not doppelpunkt or not kennung or vorsatz not in ("member", "key") or len(subjekt) > ZUGANG_KENNUNG_MAX
            or any(zeichen.isspace() for zeichen in subjekt) or hat_nullzeichen(subjekt)):
        return None
    return vorsatz


def _angemeldet(entscheidung: Entscheidung, organisation: str, speicher: Speicher) -> Angemeldet:
    if not entscheidung.durch:
        raise Abgelehnt(entscheidung.status)
    if entscheidung.ueber == "zugang" and entscheidung.auskunft is not None:
        subjekt = entscheidung.auskunft.subjekt
        art = _art(subjekt)
        if art == "key":
            raise Abgelehnt(403, SCHLUESSEL_OHNE_ZUGANG)
        if art == "member":
            return Angemeldet(organisation, speicher.mitglied_zu_kennung(organisation, subjekt), subjekt)
    _log.warning("Zutritt: Die Auskunft passt zu keiner Kennung; abgelehnt mit 503.")
    raise Abgelehnt(503)


def wer_bauen(einlass: Einlass, organisation: str, speicher: Speicher) -> Callable[[Request], Angemeldet]:
    """`wer` fuer `dienst.app_bauen`."""

    def wer(request: Request) -> Angemeldet:
        wert = bearer_aus(request.headers.get("authorization"))
        entscheidung = einlass.entscheiden(wert, BEREICH, alt_erlaubt=False)
        return _angemeldet(entscheidung, organisation, speicher)

    return wer

"""Zutritt: wer anfragt, entscheidet der Einlass des Zugangsdienstes (spaces/zugang/einlass.py).

Der Wert kommt nur aus `Authorization: Bearer`, nie aus einem Cookie oder der Adresse. Wie die
Entscheidung je Stufe ausfaellt, steht im Einlass; hier wird sie nur in `Angemeldet` oder
`Abgelehnt` uebersetzt, wie im Probedienst des Zugangsdienstes:

    eigener Schluessel des Dienstes  geht nie an die Auskunft; gilt auf `aus` und `melden` als
                                     Betreiber (ein Mensch), auf `scharf` nicht (401)
    jeder andere Wert                fragt die Auskunft nach dem Bereich `abrechnung`

Ein Mitglied handelt als Mensch ("Konto <8 Zeichen>"), ein Programm-Schluessel als Agent
("Schluessel <8 Zeichen>"); die volle Kennung (`member:<id>`, `key:<id>`) steht in
`Urheber.kennung`. Was der Einlass durchlaesst, aber zu keinem Urheber passt, bleibt zu (503), nie offen.

Marke: Ein Angemeldeter arbeitet in der Organisation der Anfrage, die `organisation_der_anfrage` aus der
Entscheidung des Einlass und dem Kopf `X-VibeMind-Organisation` nennt. Ohne Kopf ist das die eingestellte
Organisation des Dienstes, wie bisher. Eine andere Marke gilt nur, wenn die Auskunft genau sie erlaubt hat;
sonst ist die Antwort 403, nie still die eingestellte. Der eigene Schluessel hat keine Auskunft und gilt darum
nur fuer die eingestellte Organisation. Die Organisation kommt nie aus Adresse, Cookie oder Rumpf.

Sales ruft die Abrechnung mit einem eigenen Programm-Schluessel. Ist `sales_kennung` gesetzt
(ABRECHNUNG_SALES_KENNUNG, ohne `key:`), wird genau das Subjekt `key:<sales_kennung>` zu
`Angemeldet(org, Urheber("Sales", "agent", "key:<kennung>"), sales=True)`. `dienst.pruefen` sperrt
Sales auf allen anderen Wegen und Seiten; die Art `agent` ist nur die sichere Vorgabe, falls ein
Fehler diese Sperre umgeht. Ein Mitglied (`member:`) und der eigene Schluessel sind nie Sales.

`Angemeldet.anmeldung` ist der Wert der Anfrage, damit der Dienst mit ihm die Firmendaten der Organisation lesen
kann (aussteller.py). Sie steht nur bei einem Mitglied oder Schluessel, den die Auskunft eingelassen hat, nie beim
eigenen Schluessel und nie bei Sales.
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timezone
from typing import Callable

from starlette.requests import Request

from spaces.abrechnung.dienst import Abgelehnt, Angemeldet
from spaces.abrechnung.modell import HandelndeArt, Urheber
from spaces.abrechnung.speicher import aufruf_pruefen
from spaces.zugang.einlass import (KOPF_ORGANISATION, Einlass, Entscheidung, bearer_aus, organisation_aus,
                                   organisation_der_anfrage)

BEREICH = "abrechnung"
DIENST = "abrechnung"
BETREIBER = Urheber("Betreiber", "mensch", "schluessel")
SALES_NAME = "Sales"
_ARTEN: dict[str, tuple[str, HandelndeArt]] = {"member": ("Konto", "mensch"), "key": ("Schlüssel", "agent")}

_log = logging.getLogger("abrechnung.zutritt")


def _urheber(organisation: str, subjekt: str) -> Urheber | None:
    """Der Urheber zu `member:<id>` oder `key:<id>`; None, wenn das Subjekt nicht passt oder der
    Speicher die Kennung abweisen wuerde."""
    vorsatz, doppelpunkt, kennung = subjekt.partition(":")
    if not doppelpunkt or not kennung or vorsatz not in _ARTEN:
        return None
    wort, art = _ARTEN[vorsatz]
    urheber = Urheber(f"{wort} {kennung[:8]}", art, subjekt)
    try:
        # Dieselbe Pruefung, die der Speicher vor jedem Schreiben macht: was er abweist, kommt nicht hinein.
        aufruf_pruefen(organisation, urheber, datetime.now(timezone.utc))
    except ValueError:
        return None
    return urheber


def _angemeldet(entscheidung: Entscheidung, eigener: bool, organisation: str,
                sales_subjekt: str | None, wert: str | None) -> Angemeldet:
    """`organisation` ist die Organisation der Anfrage, nicht die eingestellte; `wert` ihr Bearer-Wert."""
    if not entscheidung.durch:
        raise Abgelehnt(entscheidung.status)
    if eigener and entscheidung.ueber == "alt":
        return Angemeldet(organisation, BETREIBER)
    if not eigener and entscheidung.ueber == "zugang" and entscheidung.auskunft is not None:
        subjekt = entscheidung.auskunft.subjekt
        urheber = _urheber(organisation, subjekt)
        if urheber is not None:
            if sales_subjekt is not None and subjekt == sales_subjekt:
                return Angemeldet(organisation, Urheber(SALES_NAME, "agent", subjekt), sales=True)
            return Angemeldet(organisation, urheber, anmeldung=wert)
    _log.warning("Zutritt: Die Auskunft passt zu keinem Urheber; abgelehnt mit 503.")
    raise Abgelehnt(503)


def wer_bauen(einlass: Einlass, organisation: str, schluessel: str | None,
              sales_kennung: str | None = None) -> Callable[[Request], Angemeldet]:
    """`wer` fuer `dienst.app_bauen`. `organisation` ist die eingestellte Organisation des Dienstes, die
    Heim-Marke ohne Kopf. `schluessel` ist der eigene Schluessel des Dienstes (None: keiner), `sales_kennung`
    die Kennung des Programm-Schluessels von Sales ohne `key:` (None oder leer: keiner)."""
    # Nur ein Programm-Schluessel (`key:`) kann Sales sein; ein Mitglied mit derselben Kennung nie.
    sales_subjekt = f"key:{sales_kennung}" if sales_kennung else None

    def wer(request: Request) -> Angemeldet:
        wert = bearer_aus(request.headers.get("authorization"))
        kopf = request.headers.get(KOPF_ORGANISATION)
        marke = organisation_aus(kopf)
        eigener = (schluessel is not None and wert is not None
                   and hmac.compare_digest(wert.encode(), schluessel.encode()))
        if eigener:     # der eigene Schluessel geht nie an den Zugangsdienst
            entscheidung = einlass.entscheiden(None, BEREICH, alt_erlaubt=True, wert_ist_alt=True,
                                               organisation=marke)
        else:
            entscheidung = einlass.entscheiden(wert, BEREICH, alt_erlaubt=False, organisation=marke)
        if not entscheidung.durch:
            raise Abgelehnt(entscheidung.status)
        # Auch fuer den eigenen Schluessel: ohne Auskunft gilt nur die eingestellte Organisation.
        org = organisation_der_anfrage(entscheidung, kopf, organisation)
        if org is None:
            raise Abgelehnt(403)
        return _angemeldet(entscheidung, eigener, org, sales_subjekt, wert)

    return wer

"""Wer auf einem Entwurf als Aussteller steht: die Firmendaten der Organisation aus dem Zugangsdienst.

Die Regel (`aussteller_fuer`) gilt fuer jedes Angebot ohne Nummer, beim Drucken und beim Senden:

    die Organisation hat Firmendaten      die Firmendaten
    sie hat keine, die eigene Marke       der eingestellte Aussteller (ABRECHNUNG_AUSSTELLER_FILE)
    sie hat keine, eine andere Marke      keiner: `AusstellerFehlt` (409)
    der Zugangsdienst antwortet nicht
    oder unverstaendlich                  keiner: `AusstellerNichtDa` (503), nie die Einstellung

Gefragt wird mit der Anmeldung des Fragenden. Wer keine hat (der eigene Schluessel des Dienstes), fragt nicht; fuer
ihn gilt die Zeile ohne Firmendaten. Ein gesendetes Angebot traegt seinen Aussteller selbst und fragt nie.

Gemerkt wird nichts: Eine Aenderung in der Verwaltung gilt fuer den naechsten Entwurf sofort. Anmeldung, Adresse
und Firmendaten stehen in keiner Meldung, keinem Fehler und an keiner Ausnahme, die an einem Fehler haengt.
"""
from __future__ import annotations

import json
import logging
from typing import Callable, Protocol

from spaces.abrechnung.modell import Aussteller
from spaces.zugang import einlass

FIRMENDATEN_WEG = "/v1/firmendaten"
FIRMENDATEN_FEHLEN = "Für diese Organisation fehlen die Firmendaten. Ein Admin trägt sie in der Verwaltung ein."
FIRMENDATEN_NICHT_DA = "Die Firmendaten sind gerade nicht erreichbar. Bitte später noch einmal versuchen."
_FELDER = ("firma", "anschrift", "mail", "hinweis")      # in der Reihenfolge der Felder von `Aussteller`

Holen = Callable[[str, str, str, str], "tuple[int, bytes]"]     # Adresse, Organisation, Anmeldung, Weg

_log = logging.getLogger("abrechnung.aussteller")


class AusstellerFehlt(Exception):
    """Die Organisation hat keine Firmendaten, und die Einstellung gilt nicht fuer sie (409)."""

    def __init__(self) -> None:
        super().__init__(FIRMENDATEN_FEHLEN)


class AusstellerNichtDa(Exception):
    """Ob die Organisation Firmendaten hat, laesst sich gerade nicht sagen (503)."""

    def __init__(self) -> None:
        super().__init__(FIRMENDATEN_NICHT_DA)


class FirmendatenQuelle(Protocol):
    def firmendaten(self, organisation: str, anmeldung: str) -> Aussteller | None:
        """Die Firmendaten von `organisation`, gelesen mit der `anmeldung` des Fragenden; None nur, wenn sie
        sicher keine hat. Jede Stoerung ist `AusstellerNichtDa`, eine Ablehnung `Abgelehnt`."""
        ...


def aussteller_fuer(organisation: str, ist_heim: bool, anmeldung: str | None, quelle: FirmendatenQuelle | None,
                    alt: Aussteller) -> Aussteller:
    """Der Aussteller eines Entwurfs von `organisation`. `alt` ist der eingestellte; er gilt nur fuer die eigene
    Marke (`ist_heim`) und nur, wenn sie sicher keine Firmendaten hat oder ohne Anmeldung niemand fragen kann."""
    if anmeldung is not None:
        if quelle is None:
            _log.warning("Firmendaten nicht gelesen: keine Quelle eingerichtet")
            raise AusstellerNichtDa()
        daten = quelle.firmendaten(organisation, anmeldung)
        if daten is not None:
            return daten
    if ist_heim:
        return alt
    raise AusstellerFehlt()


class ZugangFirmendaten:
    """Liest die Firmendaten vom Zugangsdienst (`GET /v1/firmendaten`), jedes Mal neu."""

    def __init__(self, adresse: str, *, holen: Holen = einlass.http_holen) -> None:
        self._adresse = adresse
        self._holen = holen

    def firmendaten(self, organisation: str, anmeldung: str) -> Aussteller | None:
        # Erst hier, denn dienst.py laedt dieses Modul.
        from spaces.abrechnung.dienst import Abgelehnt

        status, koerper, grund = self._fragen(organisation, anmeldung)
        if status in (401, 403):
            raise Abgelehnt(status)
        if not grund and status != 200:
            grund = f"Status {status}"
        if not grund:
            verstanden, daten = _lesen(koerper, organisation)
            if verstanden:
                return daten
            grund = "Antwort nicht verstanden"
        _log.warning("Firmendaten nicht gelesen: %s", grund)
        raise AusstellerNichtDa()

    def _fragen(self, organisation: str, anmeldung: str) -> tuple[int, bytes, str]:
        """Status, Koerper und "" oder, wenn keine Antwort kam, der Grund als Klassenname. Die Ausnahme selbst
        bleibt hier: Sie koennte Adresse oder Anmeldung nennen."""
        try:
            status, koerper = self._holen(self._adresse, organisation, anmeldung, FIRMENDATEN_WEG)
        except Exception as fehler:                 # noqa: BLE001  (jeder Ausfall ist dieselbe Stoerung)
            return 0, b"", type(fehler).__name__
        return status, koerper, ""


def _lesen(koerper: bytes, organisation: str) -> tuple[bool, Aussteller | None]:
    """Ob die Antwort zu verstehen ist, und die Firmendaten darin (None: die Organisation hat keine). Sie muss
    die gefragte Organisation nennen. Laengen und Zeichen prueft der Speicher beim Senden."""
    try:
        antwort = json.loads(koerper)
    except (ValueError, RecursionError):
        return False, None
    if not isinstance(antwort, dict) or antwort.get("organization") != organisation or "firmendaten" not in antwort:
        return False, None
    daten = antwort["firmendaten"]
    if daten is None:
        return True, None
    if not isinstance(daten, dict):
        return False, None
    werte = [daten.get(feld) for feld in _FELDER]
    if not all(isinstance(wert, str) for wert in werte) or not werte[0].strip():
        return False, None
    return True, Aussteller(*werte)

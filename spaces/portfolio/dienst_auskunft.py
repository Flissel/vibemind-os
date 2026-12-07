"""Die Auskunft im Chat im Portfolio-Dienst: `POST /v1/auskunft` (Entscheidung 8 des Plans).

`auskunft_wege` haengt den Weg an die App aus dienst.py (`app_bauen`). Die Seite "Fragen" schickt eine
Frage und hoechstens 6 vorige Nachrichten; die Antwort ist `{"antwort": Text}` oder `{"fehler": Satz}`.
Der Dienst speichert nichts davon und schreibt weder Frage noch Antwort ins Protokoll.

Die Unterlage (`auskunft_unterlage`) entsteht aus genau dem, was die Person auf den Seiten saehe: je
Projekt, das fuer sie nicht verborgen ist, dieselbe Projektsicht wie `GET /v1/projekte/{id}`
(`dienst.projekt_sicht`, ueber `felder.zeigen`), nur ohne die Klasse `vertraulich`, auch fuer
Geschaeftsfuehrung und Projektleitung. So kann keine Antwort einen vertraulichen Wert nennen, und das Bauen
der Unterlage schreibt keinen Zugriff ins Protokoll. Abteilungen und Kapazitaet stehen darin wie auf der
Seite Rangfolge (`offen`). Was die Person fragt, aendert an der Unterlage nichts.

Gefragt wird in der Anfrage selbst, mit der Zeitgrenze des Anschlusses (abo.py). Vorher bucht der Dienst
den Lauf `fuehren` (ausser in der Vorfuehrung); ist er fuer heute voll, 429. Scheitert die Auskunft, 503
mit einem festen Satz je Grundwort, nie mit Text des Modells. Ins Protokoll kommt nur das Grundwort.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Literal

from fastapi import Depends, FastAPI, Request
from pydantic import Field, field_validator

from spaces.portfolio.abo import AboFehler
from spaces.portfolio.auskunft import (
    FRAGE_MAX,
    PROJEKTE_MAX,
    VERLAUF_MAX,
    VERLAUF_TEXT_MAX,
    VORFUEHRUNG,
    Auskunft,
    AuskunftsUnterlage,
    antwort_text,
)
from spaces.portfolio.dienst import (
    UNBEKANNT,
    Eingeordnet,
    _Fehler,
    _Rumpf,
    abteilungen_von,
    klassen_fuer,
    mitglieder_von,
    projekt_sicht,
    verborgen,
)
from spaces.portfolio.dienst_gespraech import NICHT_ERREICHBAR, UNBRAUCHBAR
from spaces.portfolio.dienst_rang import MONATE, _auslastung, rang_rechnen
from spaces.portfolio.felder import Klasse
from spaces.portfolio.kapazitaet import monat_plus
from spaces.portfolio.lauf import LaufErschoepft
from spaces.portfolio.speicher import Speicher

log = logging.getLogger("portfolio")

NICHT_EINGERICHTET = "Die Auskunft ist hier nicht eingerichtet."
AUSGESCHOEPFT = "Für heute ist die Auskunft ausgeschöpft."
_UNBRAUCHBAR = "antwort_unbrauchbar"
# Grundwort (wie in abo.py) -> fester Satz (503). Die Saetze des Gespraechs (dienst_gespraech.py), nur das
# Budget sagt, wie bei der Tagesgrenze, "Auskunft".
SATZ_JE_GRUND: dict[str, str] = {"nicht_erreichbar": NICHT_ERREICHBAR, "budget": AUSGESCHOEPFT,
                                 _UNBRAUCHBAR: UNBRAUCHBAR}
_NIE_VERTRAULICH: frozenset[Klasse] = frozenset({"vertraulich"})


# --- Ruempfe ----------------------------------------------------------------------------------
class VerlaufEintrag(_Rumpf):
    rolle: Literal["person", "agent"]
    text: str = Field(max_length=VERLAUF_TEXT_MAX)


class AuskunftRumpf(_Rumpf):
    """Die Frage (1 bis 1000 Zeichen ohne Rand) und hoechstens 6 vorige Nachrichten der Seite."""

    frage: str
    verlauf: list[VerlaufEintrag] = Field(default_factory=list, max_length=VERLAUF_MAX)

    @field_validator("frage")
    @classmethod
    def _frage(cls, wert: str) -> str:
        wert = wert.strip()
        if not 1 <= len(wert) <= FRAGE_MAX:
            raise ValueError(f"Eine Frage hat 1 bis {FRAGE_MAX} Zeichen")
        return wert


# --- Die Unterlage ----------------------------------------------------------------------------
def auskunft_unterlage(speicher: Speicher, ich: Eingeordnet, frage: str, verlauf: tuple[tuple[str, str], ...],
                       jetzt: datetime) -> AuskunftsUnterlage:
    """Die Unterlage fuer `ich`: Projektsichten ohne `vertraulich`, Abteilungen und Kapazitaet. Schreibt nichts."""
    reihe = rang_rechnen(speicher, ich.org, jetzt.date())
    abteilungen, mitglieder = abteilungen_von(speicher, ich), mitglieder_von(speicher, ich)
    sichtbar = [p for p in speicher.projekte(ich.org) if not verborgen(ich.mitglied, p)]
    # Nach Rang (ausserhalb der Rangfolge danach), dann nach Name; erst dann gekappt.
    sichtbar.sort(key=lambda p: (reihe.plaetze.get(p.id) is None, reihe.plaetze.get(p.id, 0), p.name, p.id))
    projekte = []
    for p in sichtbar[:PROJEKTE_MAX]:
        klassen = klassen_fuer(speicher, ich, p) - _NIE_VERTRAULICH
        sicht, gemeldet = projekt_sicht(speicher, ich, p, klassen, reihe, abteilungen, mitglieder)
        if gemeldet:  # ohne `vertraulich` geht nie ein vertrauliches Feld durch
            raise RuntimeError("Die Unterlage der Auskunft traegt ein vertrauliches Feld")
        projekte.append(sicht)
    monate = [monat_plus(reihe.ab_monat, i) for i in range(MONATE)]
    eigene = abteilungen.get(ich.mitglied.abteilung_id)
    return AuskunftsUnterlage(
        person={"name": ich.mitglied.name, "stufe": ich.mitglied.stufe,
                "abteilung": eigene.name if eigene is not None else UNBEKANNT},
        projekte=tuple(projekte),
        abteilungen=tuple({"id": a.id, "name": a.name} for a in speicher.abteilungen(ich.org)),
        kapazitaet=tuple(_auslastung(speicher, ich, reihe, monate, abteilungen)),
        frage=frage, verlauf=verlauf)


def _fragen(auskunft: Auskunft, unterlage: AuskunftsUnterlage) -> tuple[str | None, str]:
    """`(Text der Antwort, "")` oder `(None, Grundwort)`, woran es scheiterte (ein Schluessel aus SATZ_JE_GRUND).

    Jede Ausnahme der Auskunft ausser `AboFehler` (auch RecursionError) ist `antwort_unbrauchbar`, ebenso eine
    Antwort, die kein Text von 1 bis 2000 Zeichen ist; ihr Text wird nirgends weitergegeben.
    """
    try:
        text = antwort_text(auskunft.antworten(unterlage))
    except AboFehler as fehler:
        return None, fehler.grund if fehler.grund in SATZ_JE_GRUND else _UNBRAUCHBAR
    except Exception:
        return None, _UNBRAUCHBAR
    return (text, "") if text is not None else (None, _UNBRAUCHBAR)


# --- Der Weg ----------------------------------------------------------------------------------
def auskunft_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Eingeordnet],
                  uhr: Callable[[], datetime], auskunft: Auskunft | None) -> None:
    """Haengt `POST /v1/auskunft` an `app`, auch ohne `auskunft` (dann 404). Fehler kommen von dienst.app_bauen."""

    @app.post("/v1/auskunft")
    def auskunft_fragen(rumpf: AuskunftRumpf, ich: Eingeordnet = Depends(angemeldet)):
        if auskunft is None:
            raise _Fehler(404, NICHT_EINGERICHTET)
        jetzt = uhr()
        unterlage = auskunft_unterlage(speicher, ich, rumpf.frage,
                                       tuple((v.rolle, v.text) for v in rumpf.verlauf), jetzt)
        if auskunft.kennung != VORFUEHRUNG:
            # Gebucht wird vor dem Fragen: auch eine Frage, die danach scheitert, hat das Modell gefragt.
            try:
                speicher.lauf_buchen(ich.org, "fuehren", jetzt)
            except LaufErschoepft:
                raise _Fehler(429, AUSGESCHOEPFT) from None
        text, grund = _fragen(auskunft, unterlage)
        if text is None:
            # Auch `budget` ist 503, nicht 429: Die Tagesgrenze (429) zaehlt der Dienst selbst; `budget` meldet der
            # Shim, der Anschluss also, der gerade nicht liefert. Der Satz ist fuer die Person derselbe.
            log.warning("Auskunft gescheitert (%s).", grund)  # nur das Grundwort
            raise _Fehler(503, SATZ_JE_GRUND[grund])
        return {"antwort": text}

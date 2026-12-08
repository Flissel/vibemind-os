"""Vom Urteil der Pruefung zur gespeicherten Bewertung: Form, Beleg-Regel, Punkte, Sperren. Ohne Ein- und Ausgabe.

Die Pruefung liefert je Sicht und Kriterium Punkte von 0 bis 5. `form_pruefen` weist jedes
Urteil zurueck, das nicht genau dem Raster folgt. `urteil_bereinigen` setzt danach die festen
Regeln durch: ein Beleg-Kriterium ohne Beleg seiner eigenen Sicht zaehlt 0, ein Urteil in einer
Sicht mit Beleg-Kriterien, zu der kein Beleg vorliegt, zaehlt hoechstens `URTEIL_DECKEL`, und
gerechnete Kriterien kommen vom Dienst.
Damit bleibt ein Vorhaben ganz ohne Belege unter der Schwelle, und mit nur dem einen Pflicht-Beleg
zum Nutzen auch dann, wenn die Pruefung sich ueberreden laesst. `sperrgrund` verhindert, dass
dasselbe Vorhaben so lange neu bewertet wird, bis das Ergebnis passt.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Literal

from spaces.portfolio.modell import SICHTEN, Anlass, ProjektStand, Sicht, ohne_nullzeichen
from spaces.portfolio.raster import RASTER

SCHWELLE_VORGABE = 70
OHNE_BELEG = "Ohne Beleg zählt diese Angabe 0."
URTEIL_DECKEL = 3
DECKEL_TEXT = "Ohne Beleg dieser Sicht zählt ein Urteil höchstens 3."
GERECHNET_TEXT = "Vom Dienst gerechnet."

Empfehlung = Literal["annehmen", "nicht_annehmen"]

_PUNKTE_MAX = 5
_BEGRUENDUNG_MAX = 300
_URTEIL_MAX = 600
_TODOS_MAX = 5
_TODO_MAX = 300
# Nur in diesen Sichten kann ein Beleg fehlen; die Machbarkeit hat kein Beleg-Kriterium.
_SICHTEN_MIT_BELEG: frozenset[Sicht] = frozenset(
    sicht for sicht, kriterien in RASTER.items() if any(k.art == "beleg" for k in kriterien))


@dataclass(frozen=True)
class KriteriumUrteil:
    """Punkte zu einem Kriterium; `belege` sind Kurzzeichen wie `B1`."""

    schluessel: str
    punkte: int
    begruendung: str
    belege: tuple[str, ...] = ()


@dataclass(frozen=True)
class SichtUrteil:
    sicht: Sicht
    kriterien: tuple[KriteriumUrteil, ...]
    urteil: str
    todos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Bewertung:
    """Eine gespeicherte Bewertung zu einem Stand der Angaben.

    `prozent` ist die gerechnete Bewertung, kein Fortschritt. `verlangt_von_id` ist None,
    wenn kein Mitglied die Bewertung verlangt hat.
    """

    id: str
    projekt_id: str
    zeit: datetime
    angaben_stand: str
    raster_version: int
    sichten: tuple[SichtUrteil, ...]
    prozent: int
    empfehlung: Empfehlung
    anlass: Anlass
    verlangt_von_id: str | None


class UrteilUngueltig(ValueError):
    """Das Urteil der Pruefung folgt nicht dem Raster oder verletzt eine Grenze."""


def _leer(wert: str) -> bool:
    return not wert.strip()


def _kriterium_pruefen(k: object, belege_aktiv: Collection[str]) -> str:
    if not isinstance(k, KriteriumUrteil):
        raise UrteilUngueltig("Kriterium hat nicht die richtige Form")
    if not isinstance(k.schluessel, str):
        raise UrteilUngueltig("Schlüssel eines Kriteriums muss ein Text sein")
    # bool ist eine Unterklasse von int, zaehlt hier aber nicht als Punktzahl.
    if not isinstance(k.punkte, int) or isinstance(k.punkte, bool) or not 0 <= k.punkte <= _PUNKTE_MAX:
        raise UrteilUngueltig(f"Punkte bei {k.schluessel} müssen eine ganze Zahl von 0 bis {_PUNKTE_MAX} sein")
    if not isinstance(k.begruendung, str) or len(k.begruendung) > _BEGRUENDUNG_MAX:
        raise UrteilUngueltig(f"Begründung bei {k.schluessel} darf höchstens {_BEGRUENDUNG_MAX} Zeichen haben")
    if not isinstance(k.belege, tuple):
        raise UrteilUngueltig(f"Belege bei {k.schluessel} haben nicht die richtige Form")
    for kurz in k.belege:
        if not isinstance(kurz, str) or kurz not in belege_aktiv:
            raise UrteilUngueltig(f"Unbekannter Beleg bei {k.schluessel}: {kurz}")
    return k.schluessel


def _sicht_pruefen(s: object, belege_aktiv: Collection[str]) -> Sicht:
    if not isinstance(s, SichtUrteil):
        raise UrteilUngueltig("Sicht hat nicht die richtige Form")
    if s.sicht not in RASTER:
        raise UrteilUngueltig(f"Unbekannte Sicht: {s.sicht}")
    if not isinstance(s.kriterien, tuple):
        raise UrteilUngueltig(f"Kriterien der Sicht {s.sicht} haben nicht die richtige Form")
    schluessel = [_kriterium_pruefen(k, belege_aktiv) for k in s.kriterien]
    erwartet = {k.schluessel for k in RASTER[s.sicht]}
    if len(schluessel) != len(erwartet) or set(schluessel) != erwartet:
        raise UrteilUngueltig(f"Sicht {s.sicht} braucht genau ihre {len(erwartet)} Kriterien")
    if not isinstance(s.urteil, str) or _leer(s.urteil) or len(s.urteil) > _URTEIL_MAX:
        raise UrteilUngueltig(f"Urteil der Sicht {s.sicht} muss 1 bis {_URTEIL_MAX} Zeichen haben")
    if not isinstance(s.todos, tuple) or len(s.todos) > _TODOS_MAX:
        raise UrteilUngueltig(f"Höchstens {_TODOS_MAX} To-dos je Sicht")
    for todo in s.todos:
        if not isinstance(todo, str) or _leer(todo) or len(todo) > _TODO_MAX:
            raise UrteilUngueltig(f"Ein To-do muss 1 bis {_TODO_MAX} Zeichen haben")
    return s.sicht


def form_pruefen(sichten: Sequence[SichtUrteil], belege_aktiv: Collection[str]) -> None:
    """Wirft `UrteilUngueltig`, wenn das Urteil nicht genau dem Raster folgt."""
    gesehen = [_sicht_pruefen(s, belege_aktiv) for s in sichten]
    if len(gesehen) != len(SICHTEN) or set(gesehen) != set(SICHTEN):
        raise UrteilUngueltig(f"Das Urteil braucht genau die Sichten {', '.join(SICHTEN)}")


def urteil_ohne_nullzeichen(sichten: Sequence[SichtUrteil]) -> tuple[SichtUrteil, ...]:
    """Das Urteil ohne Nullzeichen in Urteilen, To-dos und Begruendungen. Was das Modell schreibt, verliert sie
    still, denn Postgres speichert keins. Nur nach `form_pruefen` (dann sind alle diese Felder Texte)."""
    return tuple(replace(s, urteil=ohne_nullzeichen(s.urteil), todos=tuple(ohne_nullzeichen(t) for t in s.todos),
                         kriterien=tuple(replace(k, begruendung=ohne_nullzeichen(k.begruendung))
                                         for k in s.kriterien)) for s in sichten)


def urteil_bereinigen(sichten: Sequence[SichtUrteil], belege_aktiv: Mapping[str, Sicht],
                      gerechnet: Mapping[str, int]) -> tuple[SichtUrteil, ...]:
    """Das gepruefte Urteil in Raster-Reihenfolge, mit Beleg-Regel, Deckel und gerechneten Punkten.

    `belege_aktiv` ordnet jedem gueltigen Kurzzeichen die Sicht seines Belegs zu. Ein Beleg-Kriterium
    nennt danach nur noch Belege seiner eigenen Sicht; bleibt keiner, zaehlt es 0. So schaltet der
    eine Pflicht-Beleg zum Nutzen keine Kriterien anderer Sichten frei.
    Deckel: Hat eine Sicht Beleg-Kriterien, aber keinen aktiven Beleg, zaehlt jedes ihrer Urteile
    hoechstens `URTEIL_DECKEL`; der Begruendung wird `DECKEL_TEXT` vorangestellt. Ein zweiter
    Durchlauf aendert nichts mehr.
    Fehlt ein gerechneter Schluessel in `gerechnet`, ist das ein Programmfehler (`KeyError`).
    """
    form_pruefen(sichten, belege_aktiv)
    nach_sicht = {s.sicht: s for s in sichten}
    mit_beleg = set(belege_aktiv.values())
    ergebnis = []
    for sicht, kriterien in RASTER.items():
        urteil = nach_sicht[sicht]
        nach_schluessel = {k.schluessel: k for k in urteil.kriterien}
        gedeckelt = sicht in _SICHTEN_MIT_BELEG and sicht not in mit_beleg
        bereinigt = []
        for kriterium in kriterien:
            k = nach_schluessel[kriterium.schluessel]
            if kriterium.art == "beleg":
                eigene = tuple(kurz for kurz in k.belege if belege_aktiv[kurz] == sicht)
                if k.punkte > 0 and not eigene:
                    k = replace(k, punkte=0, begruendung=OHNE_BELEG, belege=())
                else:
                    k = replace(k, belege=eigene)
            elif kriterium.art == "urteil" and gedeckelt and k.punkte > URTEIL_DECKEL:
                begruendung = f"{DECKEL_TEXT} {k.begruendung}".rstrip()[:_BEGRUENDUNG_MAX]
                k = replace(k, punkte=URTEIL_DECKEL, begruendung=begruendung)
            elif kriterium.art == "gerechnet":
                k = replace(k, punkte=gerechnet[kriterium.schluessel], begruendung=GERECHNET_TEXT, belege=())
            bereinigt.append(k)
        ergebnis.append(replace(urteil, kriterien=tuple(bereinigt)))
    return tuple(ergebnis)


def punkte_gesamt(sichten: Iterable[SichtUrteil]) -> int:
    return sum(k.punkte for s in sichten for k in s.kriterien)


def prozent(punkte: int) -> int:
    """Punkte (0 bis 125) als ganze Prozent, halbe Prozent aufgerundet: 100 * punkte / 125."""
    return (punkte * 200 + 125) // 250


def empfehlung(prozent: int, schwelle: int) -> Empfehlung:
    return "annehmen" if prozent >= schwelle else "nicht_annehmen"


def sperrgrund(stand: ProjektStand, anlass: Anlass, stand_jetzt: str, letzte: Bewertung | None,
               heute: date, auftrag_offen: bool) -> str | None:
    """Warum jetzt keine neue Bewertung angelegt wird, oder None.

    `laeuft_schon`: ein Pruefauftrag ist noch offen. `falscher_stand`: der Anlass passt nicht
    zum Stand des Projekts. `unveraendert`: am Eingang hat sich seit der letzten Bewertung
    nichts an den Angaben geaendert. `heute_schon`: heute gab es schon eine Bewertung.
    """
    if auftrag_offen:
        return "laeuft_schon"
    erlaubt = ("in_pruefung",) if anlass == "eingang" else ("angenommen", "laeuft")
    if stand not in erlaubt:
        return "falscher_stand"
    if letzte is None:
        return None
    if anlass == "eingang" and letzte.angaben_stand == stand_jetzt:
        return "unveraendert"
    if letzte.zeit.date() == heute:
        return "heute_schon"
    return None

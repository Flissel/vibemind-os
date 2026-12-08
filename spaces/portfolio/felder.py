"""Jedes Feld jeder Antwort hat eine Klasse; `zeigen` laesst nur durch, was jemand sehen darf. Ohne Ein- und Ausgabe.

Die Klassen (Entwurf 8.6): `offen` sieht jedes Mitglied der Organisation, `intern` wer beteiligt
ist, `vertraulich` nur Projektleitung, beteiligte Leitung und Geschaeftsfuehrung. Welche Klassen
eine Person bei einem Projekt sieht, rechnet `klassen` (die Tabelle aus 8.6 und zwei Regeln dazu).

`FELDKLASSE` ordnet je Objektart jedem Schluessel, den ein Leseweg liefert, eine Klasse zu. Ein
Unterfeld steht mit Punkt (`fortschritt.gesamt_pt`): Hat ein Feld Unterfelder in der Tabelle,
filtert `zeigen` auch darin. Ein Objekt einer anderen Art in einer Antwort (etwa die Pakete eines
Anteils) geht vorher selbst durch `zeigen`.

Jeder Leseweg im Dienst gibt Projektdaten nur ueber `zeigen` heraus; ein Test liest alle
`dienst*.py` und schlaegt an, wenn eine Route daran vorbeigeht. Ein Schluessel ohne Klasse wirft
`KeyError`: Ein neues Feld faellt so im Test auf, statt ungefiltert durchzurutschen.

Das einzige vertrauliche Feld ist heute `projekt.vertrag_verweis` (Entscheidung 1 des Plans: keine
Geldwerte im Portfolio). `zeigen_gemeldet` sagt zusaetzlich, welche vertraulichen Felder mit Wert
durchgingen; damit schreibt der Dienst das Protokoll der Zugriffe.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, get_args

from spaces.portfolio import rechte
from spaces.portfolio.modell import Mitglied, Projekt, ProjektStand

Klasse = Literal["offen", "intern", "vertraulich"]

ALLE: frozenset[Klasse] = frozenset(get_args(Klasse))
_OFFEN: frozenset[Klasse] = frozenset({"offen"})
_OFFEN_INTERN: frozenset[Klasse] = frozenset({"offen", "intern"})

# Ein Vorhaben im Eingang: nur wer `rechte.darf_vorhaben_sehen` hat, sieht es ueberhaupt (dienst.verborgen).
VORHABEN_STAENDE: frozenset[ProjektStand] = frozenset({"vorhaben", "in_pruefung", "zurueckgestellt", "abgelehnt"})

_O: Klasse = "offen"
_I: Klasse = "intern"
_V: Klasse = "vertraulich"

# Entscheidung 2 des Plans: Arbeitspakete, Aufwand, Auftraggeber, Angaben des Vorhabens, Belege,
# Begruendung der Bewertung, To-dos, Verlauf, Plan-Vorschlaege und Vertragsstand sind `intern`.
# Stand, Fortschritt gesamt und je Anteil, Monate der Anteile, Termin, Prozentwert, Empfehlung, Rang,
# Vorziehen und Ueberstimmen mit Begruendung, Projektleitung und wer eingereicht hat sind `offen`;
# ebenso, was die Person selbst darf (`darf_...`, `eigen`).
FELDKLASSE: dict[str, dict[str, Klasse]] = {
    "projekt": {
        "id": _O, "name": _O, "stand": _O, "art": _O, "termin": _O,
        "fortschritt": _O, "fortschritt.prozent": _O, "fortschritt.ungeplant": _O,
        "fortschritt.erledigt_pt": _I, "fortschritt.gesamt_pt": _I,
        "anteile": _O, "projektleitung": _O, "darf_fuehren": _O, "darf_beteiligen": _O, "darf_vertrag": _O,
        "darf_pflegen": _O, "darf_projektleitung": _O,
        "auftraggeber": _I, "vertragsstand": _I, "verlauf": _I,
        "vertrag_verweis": _V,
    },
    "anteil": {
        "id": _O, "abteilung": _O, "prozent": _O, "geplant": _O, "eigen": _O, "start_monat": _O,
        "end_monat": _O, "zuletzt": _O, "darf_planen": _O, "darf_stand_setzen": _O,
        "erledigt_pt": _I, "gesamt_pt": _I, "arbeitspakete": _I,
    },
    "paket": {
        "id": _I, "titel": _I, "aufwand_pt": _I, "stand": _I, "erledigt_von": _I, "erledigt_am": _I,
    },
    "vorhaben": {
        "id": _O, "name": _O, "stand": _O, "eingereicht_von": _O, "eingereicht_am": _O, "prozent": _O,
        "empfehlung": _O, "bewertung_aktuell": _O, "eigen": _O, "ziele": _O, "bewertungen": _O,
        "pruefung": _O, "darf": _O, "verdraengung": _O,
        "entscheidungen": _O,  # wer wann wie entschieden hat, mit Begruendung, wie Ueberstimmen (8.6)
        "fehlt": _I, "angaben": _I, "belege": _I, "verlauf": _I,
    },
    "bewertung": {
        "zeit": _O, "prozent": _O, "empfehlung": _O, "aktuell": _O, "raster_version": _O,
        "sichten": _I,  # Punkte je Kriterium mit Begruendung, Urteil und To-dos
    },
    "plan": {
        "id": _O, "stand": _O, "grund_satz": _O, "darf_ganz": _O, "darf_verwerfen": _O, "darf_verlangen": _O,
        "begruendung": _I, "anteile": _I, "ganz": _I, "verworfen_grund": _I,
    },
    "verlauf": {"zeit": _I, "urheber": _I, "art": _I, "alt": _I, "neu": _I},
    "beleg": {
        "id": _I, "kurz": _I, "zu": _I, "beschreibung": _I, "verweis": _I, "gesehen_von": _I, "gesehen_am": _I,
        "zurueckgezogen": _I,
    },
    "rang": {
        "rang": _O, "id": _O, "name": _O, "stand": _O, "prozent": _O, "prozent_bewertung": _O,
        "eingereicht_von": _O, "vorgezogen": _O, "ueberstimmt": _O, "darf_vorziehen": _O,
        "profiteure": _I,
    },
    "herkunft": {"eingereicht_von": _O, "bewertung": _O, "profiteure": _I},
    # Ein Eintrag der Hinweise: welches Projekt, was gescheitert ist (ein fester Satz), wann.
    "hinweis": {"projekt": _O, "was": _O, "grund_satz": _O, "am": _O},
    # Ein Mitglied in `GET /v1/mitglieder` und den Wegen der Einordnung. Kein Projekt: `intern` sieht hier
    # nur, wer einordnen darf (`klassen_mitglieder`).
    "mitglied": {"id": _O, "name": _O, "stufe": _O, "abteilung": _O, "zugang_kennung": _I},
}

# Je Objektart die Felder, die Unterfelder in der Tabelle haben (`fortschritt` fuer `fortschritt.prozent`).
_MIT_UNTERFELDERN: dict[str, frozenset[str]] = {
    art: frozenset(k.rsplit(".", 1)[0] for k in tabelle if "." in k) for art, tabelle in FELDKLASSE.items()
}


def klassen(wer: Mitglied, projekt: Projekt, beteiligt: bool) -> frozenset[Klasse]:
    """Die Klassen, die `wer` bei `projekt` sieht. `beteiligt` kommt aus `rechte.beteiligt`.

    Die Tabelle aus 8.6: Geschaeftsfuehrung alles; Leitung beteiligt alles, nicht beteiligt nur
    `offen`; Mitarbeit beteiligt `offen` und `intern`, nicht beteiligt nur `offen`. Dazu:
    - Die Projektleitung sieht alles, in jeder Stufe.
    - Bei einem Vorhaben im Eingang sehen wer eingereicht hat und jede Leitung mindestens `offen`
      und `intern`. Wer sonst zugreift, sieht es nach `dienst.verborgen` ohnehin nicht.
    """
    if wer.stufe == "geschaeftsfuehrung":
        return ALLE
    if projekt.projektleitung_id is not None and wer.id == projekt.projektleitung_id:
        return ALLE
    if wer.stufe == "leitung" and beteiligt:
        return ALLE
    sicht = _OFFEN_INTERN if beteiligt and wer.stufe == "mitarbeit" else _OFFEN
    if projekt.stand in VORHABEN_STAENDE and (wer.id == projekt.eingereicht_von_id or wer.stufe == "leitung"):
        return sicht | _OFFEN_INTERN
    return sicht


def klassen_mitglieder(wer: Mitglied) -> frozenset[Klasse]:
    """Die Klassen, die `wer` an den Mitgliedern der Organisation sieht: `intern` (die Zugangskennung) nur die
    Geschaeftsfuehrung, alle anderen Name, Abteilung und Stufe."""
    return _OFFEN_INTERN if rechte.darf_einordnen(wer) else _OFFEN


def zeigen(art: str, daten: Mapping[str, object], erlaubt: frozenset[Klasse]) -> dict:
    """`daten` ohne die Schluessel, deren Klasse nicht in `erlaubt` ist; auch in Unterfeldern.

    Ein Schluessel, der fuer `art` nicht in `FELDKLASSE` steht, wirft `KeyError`, gleich ob die
    Person ihn saehe. Die einzige Stelle, an der ein Feld eine Antwort erreicht oder nicht.
    """
    return zeigen_gemeldet(art, daten, erlaubt)[0]


def zeigen_gemeldet(art: str, daten: Mapping[str, object],
                    erlaubt: frozenset[Klasse]) -> tuple[dict, tuple[str, ...]]:
    """Wie `zeigen`, dazu die Felder der Klasse `vertraulich`, die mit einem Wert durchgingen (ihr Pfad).

    Ein leeres Feld (None, leerer Text, leere Liste) zaehlt nicht. Wer eine Antwort mit einem
    gemeldeten Feld ausliefert, haelt den Zugriff im Protokoll fest (`dienst.zugriffe_festhalten`).
    """
    gemeldet: list[str] = []
    return _filtern(art, "", daten, erlaubt, gemeldet), tuple(gemeldet)


def _hat_wert(wert: object) -> bool:
    if wert is None:
        return False
    if isinstance(wert, (str, Mapping, list, tuple, set, frozenset)):
        return len(wert) > 0
    return True


def _filtern(art: str, vorn: str, daten: Mapping[str, object], erlaubt: frozenset[Klasse],
             gemeldet: list[str]) -> dict:
    tabelle = FELDKLASSE[art]
    ergebnis: dict = {}
    for schluessel, wert in daten.items():
        pfad = vorn + schluessel
        if pfad not in tabelle:
            raise KeyError(f"{art}.{pfad} hat keine Klasse in felder.FELDKLASSE")
        if tabelle[pfad] not in erlaubt:
            continue
        if pfad in _MIT_UNTERFELDERN[art] and isinstance(wert, Mapping):
            wert = _filtern(art, pfad + ".", wert, erlaubt, gemeldet)
        if tabelle[pfad] == _V and _hat_wert(wert):
            gemeldet.append(pfad)
        ergebnis[schluessel] = wert
    return ergebnis

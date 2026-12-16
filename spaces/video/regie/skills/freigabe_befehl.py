"""Befehl des Betreibers: einen Skill freigeben, eine Freigabe zuruecknehmen, die Freigaben zeigen.

    python -m spaces.video.regie.skills.freigabe_befehl freigeben <skill> --mandant <marke|allgemein>
    python -m spaces.video.regie.skills.freigabe_befehl zuruecknehmen <skill>
    python -m spaces.video.regie.skills.freigabe_befehl liste

Die Ablage kommt aus ``VIDEO_SKILL_ABLAGE``. ``freigeben`` und ``zuruecknehmen`` laufen nur an einem Terminal
(Eingabe und Ausgabe sind ein Terminal), zeigen, was gilt (``freigabe.vorschau_mit_summe`` oder den heutigen
Eintrag), und schreiben erst nach der getippten Zeile ``ja``; alles andere schreibt nichts. Freigegeben wird genau die
Fassung, die die Vorschau gezeigt hat, nicht die, die beim Schreiben in der Ablage liegt. Es gibt keinen Schalter,
kein Argument und keine Umgebungsvariable, die die Rueckfrage ueberspringt; ein Agent oder ein Dienst ruft diesen
Befehl nie.
``liste`` zeigt ``freigabe.uebersicht`` und braucht kein Terminal.

``freigeben`` gibt ``freigabe.freigeben`` die volle Pruefsumme der Vorschau, die es gezeigt hat (``erwartet``); liegt
inzwischen eine andere Fassung in der Ablage, wird nichts geschrieben. Jede Zeile, die der Befehl ausgibt, geht durch
``_ausgeben`` und damit durch ``freigabe.anzeige``, auch die Fehlermeldung zu falschen Argumenten: Steuerzeichen
erscheinen als ``U+XXXX``, kein Wert bricht eine Zeile.

Rueckgabe: 0 erledigt, 1 nichts geschrieben (abgelehnt, nicht moeglich, nichts zu tun), 2 kein Terminal oder falsche
Argumente. Das Modul hat keinen Zustand und wird von keinem anderen Modul importiert.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from typing import NoReturn

from .ablage import ABLAGE_VAR, ablage
from .freigabe import (FreigabeFehler, anzeige, freigaben_lesen, freigeben, uebersicht, vorschau_mit_summe,
                       zuruecknehmen)
from .grenzen import NAME

NUR_TERMINAL = "Diesen Befehl führt der Betreiber selbst im Terminal aus."
FRAGE = "Zum Bestätigen ja tippen (alles andere bricht ab): "
NICHTS = "Nichts geschrieben."


class _Parser(argparse.ArgumentParser):
    """``argparse`` mit der Fehlermeldung ueber ``_ausgeben``: ein falsches Argument kommt von aussen und kann
    Steuerzeichen tragen. Auch die Unterbefehle nutzen diese Klasse (``add_subparsers`` erbt sie)."""

    def error(self, message: str) -> NoReturn:
        _ausgeben([*self.format_usage().splitlines(), f"{self.prog}: Fehler: {message}"], fehler=True)
        raise SystemExit(2)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m spaces.video.regie.skills.freigabe_befehl", allow_abbrev=False,
                     description="Freigabe von Video-Skills durch den Betreiber.")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    frei = befehle.add_parser("freigeben", allow_abbrev=False,
                              help="einen Skill in genau der Fassung freigeben, die die Vorschau gezeigt hat")
    frei.add_argument("skill")
    frei.add_argument("--mandant", required=True, help="Kennung der Marke oder allgemein")
    zurueck = befehle.add_parser("zuruecknehmen", allow_abbrev=False, help="eine Freigabe zuruecknehmen")
    zurueck.add_argument("skill")
    befehle.add_parser("liste", allow_abbrev=False, help="alle Skills und Freigaben der Ablage zeigen")
    return parser


def _am_terminal() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, OSError, ValueError):
        return False


def _ausgeben(zeilen: list[str], *, fehler: bool = False) -> None:
    """Die einzige Ausgabe des Befehls: jede Zeile durch ``anzeige``, auf stdout oder (``fehler``) stderr."""
    for zeile in zeilen:
        print(anzeige(zeile), file=sys.stderr if fehler else sys.stdout)


def _melden(saetze: list[str]) -> None:
    _ausgeben(saetze, fehler=True)


def _bestaetigt() -> bool:
    """Nur die getippte Zeile ``ja`` (Leerraum am Rand zaehlt nicht) bestaetigt."""
    try:
        return input(FRAGE).strip() == "ja"
    except (EOFError, KeyboardInterrupt):
        _ausgeben([""])
        return False


def _name(skill: str) -> str:
    return skill if NAME.fullmatch(skill) else repr(skill)[:60]


def _freigeben(skill: str, mandant: str) -> int:
    try:
        gezeigt = vorschau_mit_summe(skill, mandant)
    except FreigabeFehler as fehler:
        _melden([f"Skill {_name(skill)} kann nicht freigegeben werden:", *fehler.fehler])
        return 1
    _ausgeben(list(gezeigt.zeilen))
    if not _bestaetigt():
        _ausgeben([NICHTS])
        return 1
    try:
        # erst schreiben, wenn noch genau das gilt, was gezeigt wurde: die Zeilen (auch die Bildpruefung der anderen
        # Marken) und, bis zuletzt, die Pruefsumme der gezeigten Fassung
        if vorschau_mit_summe(skill, mandant) != gezeigt:
            _melden(["Der Skill oder seine Bildprüfung hat sich seit der Vorschau geändert.", NICHTS])
            return 1
        eintrag = freigeben(skill, mandant, heute=date.today(), erwartet=gezeigt.pruefsumme)
    except FreigabeFehler as fehler:
        _melden([*fehler.fehler, NICHTS])
        return 1
    _ausgeben([f"Freigegeben: Skill {eintrag.skill} für {eintrag.mandant}, Prüfsumme {eintrag.pruefsumme[:12]}, "
               f"{eintrag.datum}."])
    return 0


def _zuruecknehmen(skill: str) -> int:
    if ablage() is None:
        _melden([f"Keine Ablage: {ABLAGE_VAR} fehlt oder zeigt auf keinen Ordner."])
        return 1
    try:
        eintrag = freigaben_lesen().get(skill)
        stand = next((z for z in uebersicht() if z["name"] == skill), None)
    except FreigabeFehler as fehler:
        _melden(fehler.fehler)
        return 1
    if eintrag is None:
        _melden([f"Skill {_name(skill)} hat keinen Eintrag im Freigabe-Register, nichts zu tun."])
        return 1
    zeilen = [f"Skill: {eintrag.skill}",
              f"Freigegeben für: {eintrag.mandant}, am {eintrag.datum}, Prüfsumme {eintrag.pruefsumme[:12]}"]
    if stand is not None:
        zeilen.append(f"Stand heute: {stand['stand']}" + (f" ({stand['satz']})" if stand["satz"] else ""))
    _ausgeben([*zeilen, "Nach dem Zurücknehmen ist der Skill ein Entwurf."])
    if not _bestaetigt():
        _ausgeben([NICHTS])
        return 1
    try:
        entfernt = zuruecknehmen(skill)
    except FreigabeFehler as fehler:
        _melden([*fehler.fehler, NICHTS])
        return 1
    if not entfernt:
        _melden([f"Skill {_name(skill)} hat keinen Eintrag mehr, nichts zu tun."])
        return 1
    _ausgeben([f"Zurückgenommen: Skill {eintrag.skill}."])
    return 0


def _liste() -> int:
    try:
        zeilen = uebersicht()
    except FreigabeFehler as fehler:
        _melden(fehler.fehler)
        return 1
    if not zeilen:
        _ausgeben(["Keine Skills und keine Freigaben in der Ablage."])
    for zeile in zeilen:
        teile = [str(zeile["name"]), str(zeile["stand"])]
        if zeile["mandant"]:
            teile.append(f"Marke {zeile['mandant']}")
        _ausgeben([" | ".join(teile) + (f" | {zeile['satz']}" if zeile["satz"] else "")])
    return 0


def main(argv: list[str] | None = None) -> int:
    """Den Befehl ausfuehren; Rueckgabe 0, 1 oder 2 (siehe Modul)."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as ende:          # falsche Argumente (argparse meldet selbst) oder --help
        return ende.code if isinstance(ende.code, int) else 2
    if args.befehl == "liste":
        return _liste()
    if not _am_terminal():
        _melden([NUR_TERMINAL])
        return 2
    if args.befehl == "freigeben":
        return _freigeben(args.skill, args.mandant)
    return _zuruecknehmen(args.skill)


if __name__ == "__main__":
    raise SystemExit(main())

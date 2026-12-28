"""Befehl des Betreibers: eine gepruefte Fachquelle eintragen, einen Eintrag zuruecknehmen, die Eintraege zeigen.

    python -m spaces.video.regie.skills.quellen_befehl pruefen --mandant <marke> --datei Fachquellen/<datei>
                                                               --geprueft-von <name>
    python -m spaces.video.regie.skills.quellen_befehl zuruecknehmen --mandant <marke> --datei Fachquellen/<datei>
    python -m spaces.video.regie.skills.quellen_befehl liste [--mandant <marke>]

Folgt ``freigabe_befehl``: ``pruefen`` und ``zuruecknehmen`` laufen nur an einem Terminal (Eingabe und Ausgabe), zeigen
erst, worum es geht, und schreiben nur nach der getippten Zeile ``ja``. Eingetragen wird genau die Fassung, deren
Pruefsumme gezeigt wurde. Nichts ueberspringt die Rueckfrage; ein Agent oder ein Dienst ruft diesen Befehl nie.
``liste`` braucht kein Terminal.

Namen und Kopffelder kommen aus Dateien, die auch Agenten schreiben. Jede Zeile geht darum durch ``_ausgeben`` und
damit durch ``freigabe.anzeige``: Steuerzeichen erscheinen als ``U+XXXX``, kein Wert bricht eine Zeile. In einem
Kopfwert der Vorschau ist Leerraum zu je einem Leerzeichen zusammengezogen, und was nur leer aussieht, steht als
``U+XXXX`` da (``fachquelle.sichtbar``): Viele hintereinander schoeben den Rest am Terminal an den Anfang der naechsten
Zeile.

Rueckgabe: 0 getan, 1 abgelehnt (auch: kein Terminal, nichts zu tun), 2 falsche Angaben auf der Befehlszeile. Das
Modul hat keinen Zustand und wird von keinem anderen Modul importiert.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from typing import NoReturn

from .fachquelle import FELDER, FachquelleFehler, lesen, sichtbar
from .freigabe import anzeige
from .quellenregister import (RegisterFehler, angaben_pruefen, eintrag_fuer, eintragen, register_lesen,
                              zuruecknehmen)

NUR_TERMINAL = "Diesen Befehl führt der Betreiber selbst im Terminal aus."
FRAGE = "Zum Bestätigen ja tippen (alles andere bricht ab): "
NICHTS = "Nichts geschrieben."


class _Parser(argparse.ArgumentParser):
    """``argparse`` mit der Fehlermeldung ueber ``_ausgeben``: ein falsches Argument kann Steuerzeichen tragen."""

    def error(self, message: str) -> NoReturn:
        _ausgeben([*self.format_usage().splitlines(), f"{self.prog}: Fehler: {message}"], fehler=True)
        raise SystemExit(2)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m spaces.video.regie.skills.quellen_befehl", allow_abbrev=False,
                     description="Quellenregister des Betreibers.")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    pruefen = befehle.add_parser("pruefen", allow_abbrev=False,
                                 help="eine gepruefte Datei in genau der gezeigten Fassung eintragen")
    zurueck = befehle.add_parser("zuruecknehmen", allow_abbrev=False,
                                 help="einen Eintrag zuruecknehmen, die Datei bleibt")
    for befehl in (pruefen, zurueck):
        befehl.add_argument("--mandant", required=True, help="Kennung der Marke")
        befehl.add_argument("--datei", required=True, help="Fachquellen/<datei>.md oder .txt")
    pruefen.add_argument("--geprueft-von", required=True, help="Name der Person, die den Inhalt geprueft hat")
    liste = befehle.add_parser("liste", allow_abbrev=False, help="alle Eintraege zeigen und ob sie noch gelten")
    liste.add_argument("--mandant", help="nur diese Marke")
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


def _auf_einer_zeile(wert: str) -> str:
    return re.sub(r"\s+", " ", sichtbar(wert))       # erst danach, sonst fielen Umbrueche wie U+2028 nicht mehr auf


def _vorschau(mandant: str, datei: str, geprueft_von: str) -> tuple[list[str], str]:
    """Die Zeilen vor einem Eintrag und die Pruefsumme der gezeigten Fassung; ``RegisterFehler`` oder
    ``FachquelleFehler``, wenn nicht eingetragen werden kann."""
    pruefer = angaben_pruefen(mandant, geprueft_von)
    frueher = register_lesen().get(mandant, {}).get(datei)
    quelle = lesen(mandant, datei)
    zeilen = [f"Marke: {mandant}", f"Datei: {quelle.name}",
              *(f"  {feld}: {_auf_einer_zeile(quelle.kopf[feld])}" for feld in FELDER),
              f"Zeichen samt Kopf: {quelle.zeichen}", f"Prüfsumme: {quelle.pruefsumme}", f"Geprüft von: {pruefer}"]
    if frueher is not None:
        fassung = "dieselbe Fassung" if frueher.pruefsumme == quelle.pruefsumme else "eine andere Fassung"
        zeilen.append(f"Bisher eingetragen: {fassung}, geprüft von {frueher.geprueft_von} am {frueher.datum}")
    return [*zeilen, "Der Eintrag gilt nur für genau diese Fassung."], quelle.pruefsumme


def _pruefen(mandant: str, datei: str, geprueft_von: str) -> int:
    try:
        gezeigt = _vorschau(mandant, datei, geprueft_von)
    except (RegisterFehler, FachquelleFehler) as fehler:
        _melden([str(fehler), NICHTS])
        return 1
    _ausgeben(gezeigt[0])
    if not _bestaetigt():
        _ausgeben([NICHTS])
        return 1
    try:
        if _vorschau(mandant, datei, geprueft_von) != gezeigt:
            _melden(["Die Datei oder ihr Eintrag hat sich seit der Vorschau geändert.", NICHTS])
            return 1
        eintrag = eintragen(mandant, datei, geprueft_von, heute=date.today(), erwartet=gezeigt[1])
    except (RegisterFehler, FachquelleFehler) as fehler:
        _melden([str(fehler), NICHTS])
        return 1
    _ausgeben([f"Eingetragen: {datei} für {mandant}, geprüft von {eintrag.geprueft_von}, {eintrag.datum}."])
    return 0


def _zuruecknehmen(mandant: str, datei: str) -> int:
    kein_eintrag = f"{datei} hat für {mandant} keinen Eintrag im Quellenregister, nichts zu tun."
    try:
        eintrag = register_lesen().get(mandant, {}).get(datei)
        if eintrag is None:
            _melden([kein_eintrag])
            return 1
        _ausgeben([f"Marke: {mandant}", f"Datei: {datei}",
                   f"Geprüft von: {eintrag.geprueft_von} am {eintrag.datum}, Prüfsumme {eintrag.pruefsumme}",
                   "Nach dem Zurücknehmen gilt die Datei nicht mehr als Fachquelle; sie selbst bleibt liegen."])
        if not _bestaetigt():
            _ausgeben([NICHTS])
            return 1
        if not zuruecknehmen(mandant, datei):
            _melden([kein_eintrag])
            return 1
    except RegisterFehler as fehler:
        _melden([str(fehler), NICHTS])
        return 1
    _ausgeben([f"Zurückgenommen: {datei} für {mandant}."])
    return 0


def _stand(mandant: str, name: str) -> str | None:
    """Warum der Eintrag heute nicht gilt, oder ``None``."""
    try:
        return eintrag_fuer(mandant, lesen(mandant, name))[1]
    except FachquelleFehler as fehler:
        return str(fehler)


def _liste(mandant: str | None) -> int:
    try:
        zeilen = []
        for marke, eintraege in register_lesen().items():
            for name, eintrag in eintraege.items() if mandant in (None, marke) else ():
                grund = _stand(marke, name)
                zeilen.append(f"{marke} | {name} | {'gültig' if grund is None else 'ungültig'} | geprüft von "
                              f"{eintrag.geprueft_von} am {eintrag.datum}" + (f" | {grund}" if grund else ""))
    except RegisterFehler as fehler:
        _melden([str(fehler)])
        return 1
    _ausgeben(zeilen or ["Keine Einträge im Quellenregister" + (f" für {mandant}." if mandant else ".")])
    return 0


def main(argv: list[str] | None = None) -> int:
    """Den Befehl ausfuehren; Rueckgabe 0, 1 oder 2 (siehe Modul)."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as ende:          # falsche Argumente (argparse meldet selbst) oder --help
        return ende.code if isinstance(ende.code, int) else 2
    if args.befehl == "liste":
        return _liste(args.mandant)
    if not _am_terminal():
        _melden([NUR_TERMINAL])
        return 1
    if args.befehl == "pruefen":
        return _pruefen(args.mandant, args.datei, args.geprueft_von)
    return _zuruecknehmen(args.mandant, args.datei)


if __name__ == "__main__":
    raise SystemExit(main())

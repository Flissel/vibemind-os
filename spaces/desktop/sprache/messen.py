"""Messen von Hand: Wie gut erkennen der PC und der eingestellte Dienst dieselben Aufnahmen?

``python -m spaces.desktop.sprache.messen ORDNER [--nur-lokal]``

Nimmt jede ``*.wav`` im Ordner (16 Bit PCM, nach Namen sortiert) und, wenn vorhanden, den erwarteten Satz aus
``<name>.txt`` daneben (UTF-8). Jede Aufnahme erkennt der PC mit Modell, Sprache und Gerät aus den Einstellungen.

ACHTUNG: Sind ``VIBEMIND_SPRACHE_DIENST_URL`` und ``VIBEMIND_SPRACHE_DIENST_MODELL`` eingestellt, verlässt jede Aufnahme
den PC und geht an diesen Dienst, unabhängig von ``VIBEMIND_SPRACHE_ERKENNUNG``. Das kann beim Dienst Kosten verursachen.
Mit ``--nur-lokal`` wird nichts gesendet.

Für den Dienst gibt es hier keinen Rückfall: Scheitert er, steht ``fehler: <grund>`` in seiner Zeile.

Je Satz und Art eine Zeile: Name, Art (``lokal``/``dienst``), Treffer (gleiche Wörter ohne Groß und Klein), Befehl gleich
(derselbe Zuruf und derselbe Befehl der schnellen Spur wie beim erwarteten Satz), Grund von ``unsinn`` und die Dauer des
Aufrufs. Beim ersten lokalen Satz zählt das Laden des Modells mit. ``–``: ohne erwarteten Satz nicht zu sagen. Am Ende je
Art Treffer und mittlere Dauer. Der erkannte Text steht nie in der Ausgabe, Schlüssel und Adresse auch nicht.

Rückgabe: 0 gemessen (auch mit Fehlerzeilen), 2 falscher Aufruf, falsche Einstellung oder keine Aufnahme.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .ablauf import befehl
from .befehle import verstehe
from .einstellungen import EinstellungsFehler, laden
from .erkenner import Erkenner, ErkennerFehler, WhisperErkenner, unsinn
from .erkenner_dienst import DienstErkenner, DienstNicht
from .konsole import druckbar
from .probe import ProbenFehler, wav_lesen

LOKAL, DIENST = "lokal", "dienst"
OHNE = "–"


@dataclass
class _Ergebnis:
    art: str
    treffer: bool | None = None      # None: kein erwarteter Satz
    dauer_s: float = 0.0
    fehler: bool = False


def main(argv: Sequence[str] | None = None, *, umgebung: Mapping[str, str] | None = None,
         lokal: Erkenner | None = None, dienst: Erkenner | None = None) -> int:
    """``lokal`` und ``dienst``: fertige Erkenner, die die aus den Einstellungen gebauten ersetzen (für Tests)."""
    zerlegen = argparse.ArgumentParser(prog="python -m spaces.desktop.sprache.messen",
                                       description="Vergleicht die Erkennung auf dem PC mit der über den Dienst.")
    zerlegen.add_argument("ordner", metavar="ORDNER", help="Ordner mit *.wav und dem erwarteten Satz in <name>.txt")
    zerlegen.add_argument("--nur-lokal", action="store_true", help="nur auf dem PC erkennen, nichts senden")
    angaben = zerlegen.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")    # umgeleitet kennt Windows nicht jede Schrift
    try:
        einstellungen = laden(umgebung)
    except EinstellungsFehler as fehler:
        return _fehler(str(fehler))
    ordner = Path(angaben.ordner)
    # Den Pfad nicht nennen: Er kann den Namen des Benutzers enthalten.
    if not ordner.is_dir():
        return _fehler("Den Ordner gibt es nicht. Bitte den Pfad prüfen.")
    aufnahmen = sorted(p for p in ordner.glob("*.wav") if p.is_file())
    if not aufnahmen:
        return _fehler("Im Ordner liegt keine WAV-Datei.")

    erkenner: dict[str, Erkenner] = {
        LOKAL: lokal if lokal is not None else WhisperErkenner(
            einstellungen.modell, sprache=einstellungen.sprache, geraet=einstellungen.geraet)}
    if not angaben.nur_lokal:
        if dienst is not None:
            erkenner[DIENST] = dienst
        elif einstellungen.dienst_url and einstellungen.dienst_modell:
            # Ohne Rückfall: Gemessen wird der Dienst, nicht der PC an seiner Stelle.
            erkenner[DIENST] = DienstErkenner(einstellungen.dienst_url, einstellungen.dienst_modell,
                                              einstellungen.dienst_schluessel_datei, einstellungen.dienst_frist_s)
        else:
            print("Dienst nicht eingestellt, gemessen wird nur auf dem PC.")
    if DIENST in erkenner:
        print("Jede Aufnahme verlässt den PC und geht an den eingestellten Dienst; das kann dort Kosten verursachen.",
              file=sys.stderr)

    ergebnisse: list[_Ergebnis] = []
    try:
        for pfad in aufnahmen:
            ergebnisse += _messe(pfad, erkenner)
    except KeyboardInterrupt:
        print("Abgebrochen.", file=sys.stderr)
    for art in erkenner:
        print(_summe(art, [e for e in ergebnisse if e.art == art]))
    return 0


def _fehler(text: str) -> int:
    print(text, file=sys.stderr)
    return 2


def _messe(pfad: Path, erkenner: Mapping[str, Erkenner]) -> list[_Ergebnis]:
    name = druckbar(pfad.name).replace("\n", " ")
    try:
        ton = wav_lesen(str(pfad))
    except ProbenFehler as fehler:
        print(f"{name:<20} {'datei':<6} fehler: {fehler}")
        return []
    erwartet = _erwartet(pfad.with_suffix(".txt"))
    ergebnisse = []
    for art, wer in erkenner.items():
        beginn = time.perf_counter()
        try:
            erkannt = wer.erkenne(ton)
        except DienstNicht as fehler:
            grund = fehler.grund
        except ErkennerFehler as fehler:     # dessen Text darf angezeigt werden
            grund = str(fehler)
        except Exception as fehler:          # nur die Art: Der Text einer fremden Ausnahme kann den Satz enthalten
            grund = f"unerwarteter Fehler ({type(fehler).__name__})"
        else:
            dauer = time.perf_counter() - beginn
            text = " ".join(erkannt.text.split())
            treffer = None if erwartet is None else _woerter(text) == _woerter(erwartet)
            gleich = None if erwartet is None else _befehl(text) == _befehl(erwartet)
            print(f"{name:<20} {art:<6} treffer {_ja(treffer):<4} befehl {_ja(gleich):<4} "
                  f"unsinn {unsinn(erkannt) or OHNE:<17} {dauer:6.2f} s")
            ergebnisse.append(_Ergebnis(art, treffer, dauer))
            continue
        dauer = time.perf_counter() - beginn
        print(f"{name:<20} {art:<6} fehler: {grund} {dauer:6.2f} s")
        ergebnisse.append(_Ergebnis(art, None if erwartet is None else False, dauer, fehler=True))
    return ergebnisse


def _erwartet(pfad: Path) -> str | None:
    try:
        text = pfad.read_text(encoding="utf-8")
    except (OSError, ValueError):        # fehlt oder ist kein UTF-8: dann ohne Vergleich
        return None
    return " ".join(text.lstrip("\ufeff").split()) or None


def _woerter(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _befehl(text: str) -> tuple[object, object]:
    """Was der Dienst aus dem Satz machte: einen Zuruf (anhalten, Bericht) und einen Befehl der schnellen Spur."""
    return befehl(text), verstehe(text)


def _ja(wert: bool | None) -> str:
    return OHNE if wert is None else "ja" if wert else "nein"


def _summe(art: str, ergebnisse: list[_Ergebnis]) -> str:
    verglichen = [e for e in ergebnisse if e.treffer is not None]
    treffer = f"{sum(e.treffer is True for e in verglichen)}/{len(verglichen)}" if verglichen else OHNE
    dauern = [e.dauer_s for e in ergebnisse if not e.fehler]
    mittel = f"{sum(dauern) / len(dauern):.2f} s" if dauern else OHNE
    fehler = sum(e.fehler for e in ergebnisse)
    return f"{art}: Treffer {treffer}, mittlere Dauer {mittel} ({len(ergebnisse)} Sätze, {fehler} Fehler)"


if __name__ == "__main__":
    raise SystemExit(main())

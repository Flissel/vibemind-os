"""Stimmen der Strich-Reels (31.12.2026): je Figur eine Stimme, und kein Satz wird zweimal bezahlt.

Welche Stimme eine Figurenart (tim, uwe, lisa, arzt, kind, erster) hat, steht nur in der Umgebung dieses Rechners:

- ``WERKBANK_STRICH_EIGENE_STIMME``: die eigene Stimme des Betreibers, als Name aus TON_ELEVENLABS_STIMMEN oder als
  ``konto:<kennung>``. Sie spricht tim und erster, wenn nichts anderes eingetragen ist.
- ``WERKBANK_STRICH_STIMMEN``: JSON, Figurenart -> ``konto:<kennung>`` oder ``eigene``.

Jede Stimme ausser der eigenen muss in der Liste des Anbieters eine fertige Stimme sein (premade), die fuer Deutsch
ausgewiesen ist (``konto_stimmen.deutsche_fertige``). Geklonte Stimmen anderer Menschen kommen so nie durch. Fehlt eine
Zuordnung oder ist die Liste nicht lesbar, wird nicht gesprochen; nie springt still eine andere Stimme ein.

Der Ton liegt je Auftrag in einem Ordner, darin je Rolle ein Ordner mit den Aufnahmen und ``saetze.json``. VOR dem
Senden entsteht dort ``gesendet.txt``. Liegt der Vermerk ohne Aufnahmen da, ist offen, ob schon bezahlt wurde: dann
sendet dieses Modul fuer den ganzen Auftrag nichts mehr. Ausweg ist ein neuer Auftrag oder das Entfernen des Ordners von
Hand (Runbook). Logs und Saetze nennen nie eine Kennung."""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import strich_lesen, strichfilm, video_stimme
from spaces.marketing.workers.konto_stimmen import KENNUNG_MUSTER

STIMMEN_ENV = "WERKBANK_STRICH_STIMMEN"
EIGENE_ENV = "WERKBANK_STRICH_EIGENE_STIMME"
EIGENE = "eigene"
KONTO = "konto:"
EIGENE_ARTEN = ("tim", "erster")
VERMERK = "gesendet.txt"


class StrichStimmenFehler(Exception):
    """Es wird nicht gesprochen. `grund` ist ein deutscher Satz ohne Kennung und ohne Pfad."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


def _kennung(stimme: str) -> str | None:
    rest = stimme[len(KONTO):] if stimme.startswith(KONTO) else ""
    return rest if KENNUNG_MUSTER.fullmatch(rest) else None


def _eigene(namen: Callable[[], frozenset | None]) -> str:
    """Die eigene Stimme. Ein Name muss eingetragen sein, sonst spraeche der Dienst still mit der Standardstimme."""
    roh = os.environ.get(EIGENE_ENV, "").strip()
    if _kennung(roh) or (roh and roh in (namen() or ())):
        return roh
    raise StrichStimmenFehler("Für Strich-Reels ist am Sprech-Rechner keine eigene Stimme eingetragen.")


def stimmen_fuer(auftrag: dict, deutsche_fertige: Callable[[], frozenset] | None,
                 namen: Callable[[], frozenset | None] | None = None) -> dict[str, str]:
    """Rolle -> Stimme fuer jede Rolle, die in diesem Auftrag spricht. Wirft StrichStimmenFehler, sobald eine Stimme
    fehlt oder nicht erlaubt ist; ohne lesbare Liste gilt keine fremde Stimme als erlaubt."""
    namen = namen or (lambda: video_stimme.bekannte_stimmen().namen)
    try:
        tabelle = json.loads(os.environ.get(STIMMEN_ENV, "").strip() or "{}")
    except ValueError:
        tabelle = None
    if not isinstance(tabelle, dict):
        raise StrichStimmenFehler("Die Zuordnung der Stimmen für Strich-Reels ist nicht lesbar.")
    aus, fertige = {}, None
    for wer in strich_lesen.sprecher_texte(auftrag):
        art = auftrag["rollen"][wer]["art"]
        wahl = tabelle.get(art, EIGENE if art in EIGENE_ARTEN else None)
        if wahl == EIGENE:
            aus[wer] = _eigene(namen)
            continue
        kennung = _kennung(wahl) if isinstance(wahl, str) else None
        if kennung is None:
            raise StrichStimmenFehler(f"Für die Figur „{art}“ ist keine Stimme eingetragen.")
        if fertige is None:
            try:
                if deutsche_fertige is None:
                    raise LookupError
                fertige = frozenset(deutsche_fertige())
            except Exception:  # noqa: BLE001 - jeder Grund heisst: nicht feststellbar, also nicht sprechen
                raise StrichStimmenFehler("Die Liste der fertigen Stimmen ist gerade nicht lesbar.") from None
        if kennung not in fertige:
            raise StrichStimmenFehler(f"Die Stimme der Figur „{art}“ ist keine fertige deutsche Stimme des Anbieters.")
        aus[wer] = wahl
    return aus


def _passt(aufnahmen, text: str) -> bool:
    return aufnahmen is not None and "".join(t for t, _ in aufnahmen).split() == "".join(saetze(text)).split()


def offene_rollen(auftrag: dict, ordner: Path) -> list[str]:
    """Rollen, die noch zu sprechen sind. Wirft, wenn fuer eine Rolle offen ist, ob schon bezahlt wurde."""
    offen = []
    for wer, text in strich_lesen.sprecher_texte(auftrag).items():
        if _passt(strichfilm.aufnahmen_lesen(Path(ordner) / wer), text):
            continue
        if (Path(ordner) / wer / VERMERK).exists() or (Path(ordner) / wer / strichfilm.SAETZE_DATEI).exists():
            raise StrichStimmenFehler("Ein Teil dieses Reels ging schon zum Sprechen, die Aufnahme fehlt aber. Es wird "
                                      "nichts noch einmal bezahlt. Gib das Konzept neu in Auftrag.")
        offen.append(wer)
    return offen


def begonnen(auftrag: dict, ordner: Path) -> bool:
    """Wurde fuer diesen Auftrag schon etwas gesendet?"""
    return any((Path(ordner) / wer / VERMERK).exists() for wer in strich_lesen.sprecher_texte(auftrag))


def _vermerken(ordner: Path, zeichen: int) -> None:
    """Der Vermerk vor dem Senden: neu angelegt (nie ueberschrieben) und auf der Platte, bevor etwas hinausgeht."""
    ordner.mkdir(parents=True, exist_ok=True)
    with open(ordner / VERMERK, "x", encoding="utf-8") as f:
        f.write(f"{zeichen} Zeichen\n")
        f.flush()
        os.fsync(f.fileno())


def sprechen(auftrag: dict, ordner: Path, stimmen: dict[str, str], sprecher, vorher: Callable[[int], None],
             aussprache: dict | None = None) -> strichfilm.Aufnahmen:
    """Alle Aufnahmen des Auftrags; gesprochen wird nur, was noch fehlt, je Rolle ein Aufruf. `sprecher` hat die Form von
    ``video_stimme.szene_sprechen``. `vorher(nummer)` laeuft vor jedem Aufruf (Zaehler); wirft es, geht nichts hinaus."""
    ordner = Path(ordner)
    offen = offene_rollen(auftrag, ordner)
    texte = strich_lesen.sprecher_texte(auftrag)
    for wer in offen:                    # vor dem ersten Senden: jede Zeile endet auch fuer den Satztrenner der Werkbank
        zeilen = [t for w, t in strich_lesen.zeilen(auftrag) if w == wer]
        if saetze(texte[wer]) != [s for z in zeilen for s in saetze(z)]:
            raise StrichStimmenFehler(f"Die Sätze der Rolle {wer} lassen sich nicht einzeln sprechen.")
    for nummer, wer in enumerate(offen, start=1):
        vorher(nummer)
        _vermerken(ordner / wer, len(texte[wer]))
        gesprochen = sprecher(texte[wer], stimmen[wer], ordner / wer, aussprache=aussprache or {}, takt=True,
                              erkenner=lambda wav, sprache: None)
        strichfilm.aufnahmen_schreiben(ordner / wer, [(s.text, s.aufnahme) for s in gesprochen.saetze])
    aus = {wer: strichfilm.aufnahmen_lesen(ordner / wer) for wer in texte}
    if not all(_passt(aus[wer], texte[wer]) for wer in texte):
        raise StrichStimmenFehler("Die Aufnahmen passen nicht zum Text des Reels.")
    return aus

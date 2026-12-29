"""Das Ablaufprogramm der Video-Regie, der eine Befehl des Betreibers.

    python -m spaces.video.regie.werkzeuge.ablauf neu --mandant firma-a --thema ... --zielgruppe ... --minuten 4
    python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --trocken
    python -m spaces.video.regie.werkzeuge.ablauf fortsetzen <kennung> --zugang-regie ... --zugang-pruefer ... --budget ...
    python -m spaces.video.regie.werkzeuge.ablauf vertonen <kennung>
    python -m spaces.video.regie.werkzeuge.ablauf stand <kennung>
    python -m spaces.video.regie.werkzeuge.ablauf urteil <kennung> "..."

``fahren`` fragt den Lauf nach seinem naechsten Schritt und tut ihn, bis das Video fertig ist oder der Lauf haelt. Was
geschafft ist, steht im Stand; nach einem Abbruch geht es dort weiter. ``neu`` legt nur an, nichts beginnt von selbst.

Rueckgabe des Programms: 0, wenn der Befehl getan ist (auch beim gewollten Halt nach dem Konzept), 1 bei Halt oder
Fehler, 2 bei falscher Bedienung.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import logging
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from spaces.marketing.workers import video_stimme
from spaces.marketing.workers.video_stimme import ZaehlerFehler
from spaces.video.regie.katalog.messen import _sauber
from spaces.video.regie.probe.hermes_heim import zugang_pruefen
from spaces.video.regie.probe.lauf import Abrufen, Starten, _budget_laden
from spaces.video.regie.skills.ablage import ABLAGE_VAR, ablage
from spaces.video.regie.skills.freigabe import anzeige

from . import bericht, medien, quellenblatt, sichtpruefung, trocken, vertonen, werkbuch
from .bauen import (SATZ_BELEGT, SPEICHER_MIN, WARTEN_S, WARTEN_TAKT_S, Angehalten, alle_bauen, bestand_holen,
                    bilder_holen, medien_holen, ton_vorab, video_zusammenfuegen, warten, werkbank_frei)
from .bauteile import Bauteile
from .bildfilm import grenzen
from .lauf import (ARBEIT_VAR, AUSSAGEN, BAUEN, BILDWEGE, CREDITS_MAX, DECKEL_AUSSAGEN, FERTIG, GLIEDERUNG,
                   HALT_KONZEPT, MACHARTEN, PRUEFUNG, STIMMEN, ZUSAMMENFUEGEN, Auftragsdaten, Lauf, LaufFehler,
                   arbeit_wurzel, deckel, kann_bestellen, sperre)
from .sitzung import SATZ_LAEUFT_NOCH, HermesSitzung, Sitzung, laufende, verbrauch
from .texte import KONZEPT_SEITE, _seite_lesen, gliederung_ableiten, konzept_freigeben
from .vorgaben import Bausteine, material_erneuern, vorbereiten, vorgaben

HALT = "halt"                       # Rueckgabe von ``fahren``: Der Lauf haelt, der Satz steht im Stand
SITZUNGEN_MAX = 6                   # je Start
PLUS_MAX = 50                       # so viele Aufrufe mehr gibt ``--deckel-plus`` hoechstens

SATZ_DECKEL = ("Der Deckel {wofuer} ist erreicht. Mehr Aufrufe gibt es nur mit: fortsetzen {kennung} --deckel-plus "
               f"<1 bis {PLUS_MAX}>")
SATZ_OHNE_FORTSCHRITT = "Die Sitzung endete ohne Fortschritt."
SATZ_NUR_BAUEN = "Für diesen Schritt müsste ein Modell antworten, mit --nur-bauen gibt es keins."
SATZ_SITZUNGEN = f"Nach {SITZUNGEN_MAX} Sitzungen ist Schluss für diesen Start. Der Lauf lässt sich fortsetzen."

SATZ_KEINE_BILDER = ("Die Bilderzeugung am PC läuft nicht, und bezahlen kann der Lauf nichts. Statt der "
                     "fehlenden Bilder stünden nur Folien im Video. Starte die Bilderzeugung am PC und dann noch "
                     "einmal: {befehl}. Oder leg den Lauf neu an, mit --credits N für bezahlte Bilder oder mit "
                     "--nur-folien ohne Bilder.")
SATZ_VERTONUNG_LUECKE = ("Der Vertonung fehlt mindestens ein Bild oder Clip, und neue gibt es gerade nicht: {grund} "
                         "Die Vertonung läuft trotzdem weiter, dort bleibt die Folie.")

# Ohne diese Angaben laeuft ein Video anders, als der Betreiber es kennt: ohne Video-Skill, ohne die Bilder, Codes und
# Wissensquellen der Marke, ohne Musik oder mit einer anderen Stimme. Der Arbeiter der Werkbank bekommt sie von seinem
# Startskript, dieses Programm nicht
_ORDNER, _WURZELN = (ABLAGE_VAR, "MARKETING_STIL_ABLAGE"), ("WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN")
_UMGEBUNG = _ORDNER + _WURZELN + ("WERKBANK_ROWBOAT_QUELLEN",)
_UMGEBUNG_STIMME = ("WERKBANK_STIMME", "TON_ELEVENLABS_STIMMEN", "MARKETING_VIDEO_MUSIK_ORDNER")
_UMGEBUNG_DIENST = ("TON_STIMMEN_ORDNER",)      # nur, wenn der Sprech-Dienst spricht
_UMGEBUNG_MISCHUNG = ("FASTEMBED_CACHE_PATH",)  # ohne das Messmodell wird kein Bild beschafft

SitzungStarten = Callable[[Lauf, str, int], Sitzung]
Melden = Callable[[str], None]


# --- Fahren --------------------------------------------------------------------------------------------------------


def fahren(lauf: Lauf, sitzung: SitzungStarten, bausteine: Bausteine, bauteile: Bauteile, *, konzept_frei: bool = False,
           trockenlauf: bool = False, mit_kosten: bool = False, melden: Melden = lambda _: None) -> str:
    """Bereitet den Lauf vor und tut Schritt um Schritt, bis er ``FERTIG`` ist, haelt (``HALT``) oder auf den
    Betreiber wartet (``HALT_KONZEPT``). ``konzept_frei`` gibt ein wartendes Konzept frei; nur ``mit_kosten`` darf
    Bilder und Clips bezahlen. ``LaufFehler``, wenn sich der Lauf nicht vorbereiten laesst. Der Aufrufer haelt die
    Sperre des Laufs."""
    if lauf.stand()["halt"] is not None:
        return HALT
    if lauf.schritt() != FERTIG:
        probe = _probe_im_bauplatz(lauf, bausteine.probe, bauteile)
        try:
            vorbereiten(lauf, dataclasses.replace(bausteine, probe=probe))
        except Angehalten:                              # beim Warten auf die Bildpruefung; der Halt steht im Stand
            return HALT
        if konzept_frei and lauf.schritt() == HALT_KONZEPT and konzept_freigeben(lauf):
            material_erneuern(lauf, bausteine)
        if vorgaben(lauf)["skill"] is None:         # den Grund hat ``vorbereiten`` als Hinweis abgelegt
            grund = next((h for h in vorgaben(lauf)["hinweise"] if h.startswith("Ohne Video-Skill")), "")
            melden(f"Dieser Lauf läuft ohne Video-Skill. {grund}".rstrip())
    sitzungen = 0
    while lauf.stand()["halt"] is None:
        schritt = lauf.schritt()
        if schritt == HALT_KONZEPT:
            return HALT_KONZEPT
        if schritt == FERTIG:
            # Aus Mustertexten wird keine Lehre, und der Befund einer vertonten Fassung steht schon beim stummen Lauf
            if not (lauf.stand().get("trocken") or lauf.stand().get(vertonen.VERTONT_VON)):
                werkbuch.eintragen(lauf)
            bericht.schreiben(lauf)
            quellenblatt.schreiben(lauf)
            return FERTIG
        if schritt == GLIEDERUNG and gliederung_ableiten(lauf):
            continue
        beginn = time.monotonic()
        if schritt == BAUEN:
            quellenblatt.schreiben(lauf)        # lesbar, bevor etwas bestellt oder gerendert ist
            with contextlib.suppress(Angehalten):
                if lauf.daten.machart == "bild":        # erst der Ton: Nach ihm richtet sich, wie lang ein Bild steht
                    ton_vorab(lauf, bauteile)
                    bestand_holen(lauf, bauteile)
                    bilder_holen(lauf, bauteile, mit_kosten=mit_kosten and not trockenlauf)
                else:
                    medien_holen(lauf, bauteile, mit_kosten=mit_kosten and not trockenlauf)
                alle_bauen(lauf, bauteile)
        elif schritt == ZUSAMMENFUEGEN:
            with contextlib.suppress(Angehalten):       # der Halt steht im Stand
                video_zusammenfuegen(lauf, bauteile)
        elif sitzungen == SITZUNGEN_MAX:
            lauf.halten("sitzungen", SATZ_SITZUNGEN)
            break
        else:
            sitzungen += 1
            _sitzung(lauf, "pruefer" if schritt == PRUEFUNG else "regie", sitzung, trockenlauf)
        lauf.protokoll("schritt", schritt=schritt, dauer_s=round(time.monotonic() - beginn, 1))
    _blatt_beim_halt(lauf, melden)
    return HALT


def _blatt_beim_halt(lauf: Lauf, melden: Melden) -> None:
    """Das Quellenblatt zum Stand, an dem der Lauf haelt. Geht das nicht, bleibt es bei einem Satz und dem Typ der
    Ausnahme im Protokoll: Gemeldet wird danach der Grund des Halts, und den darf kein Fehler hier verdecken."""
    try:
        quellenblatt.schreiben(lauf)
    except Exception as fehler:  # noqa: BLE001
        melden(quellenblatt.NICHT_GESCHRIEBEN)
        with contextlib.suppress(Exception):
            lauf.protokoll("quellenblattfehler", ausnahme=type(fehler.__cause__ or fehler).__name__)


def _probe_im_bauplatz(lauf: Lauf, probe: Callable[..., str | None], t: Bauteile) -> Callable[..., str | None]:
    """Die Bildpruefung rendert viel, also gilt fuer sie dasselbe wie fuer einen Bau: Werkbank frei, genug Speicher,
    kein anderer Bau. Die Bausperre haelt sie nur, waehrend sie rendert, nie beim Warten; dafuer prueft sie den
    Rechner noch einmal, sobald sie die Sperre hat."""
    def pruefen(*angaben: Any) -> str | None:
        for _ in range(math.ceil(WARTEN_S / WARTEN_TAKT_S) + 1):
            if not warten(lauf, t):
                break
            with contextlib.ExitStack() as offen:
                try:
                    offen.enter_context(sperre(arbeit_wurzel() / "bau.sperre", SATZ_BELEGT))
                except LaufFehler as fehler:
                    if str(fehler) != SATZ_BELEGT:      # nicht belegt, sondern gar nicht zu setzen
                        raise
                else:
                    if werkbank_frei(t.werkbank(), t.jetzt()) and t.speicher_frei() >= SPEICHER_MIN:
                        return probe(*angaben)
            t.schlafen(WARTEN_TAKT_S)
        else:
            lauf.halten("werkbank", SATZ_BELEGT)
        raise Angehalten(lauf.stand()["halt"]["satz"])

    return pruefen


def _szenenzahl(lauf: Lauf, stand: dict[str, Any]) -> int:
    bauplan = vorgaben(lauf)["bauplan"]
    hoechstens = grenzen(lauf.daten.machart).szenen[1]
    return len(stand["szenen"]) or (hoechstens if bauplan is None else len(bauplan["szenen"]))


def _konto(lauf: Lauf, rolle: str) -> str:
    """Worauf eine Sitzung bucht, die jetzt beginnt: Die Aussagenliste hat ein eigenes Konto, sonst ist es die Rolle."""
    return AUSSAGEN if lauf.schritt() == AUSSAGEN else rolle


def _verbraucht(stand: dict[str, Any], konto: str) -> int:
    return stand["aufrufe"].get(konto, 0)       # das Konto der Aussagenliste entsteht mit der ersten Buchung


def _grenze(lauf: Lauf, stand: dict[str, Any], konto: str) -> int:
    """Der Deckel des Kontos in diesem Lauf, mit dem, was der Betreiber dazugegeben hat."""
    fest = DECKEL_AUSSAGEN if konto == AUSSAGEN else deckel(konto, _szenenzahl(lauf, stand))
    return max(fest, stand.get("deckel_bis", {}).get(konto, 0))


def _buchen(lauf: Lauf, stand: dict[str, Any], konto: str, aufrufe: int, geschaetzt: bool) -> int:
    """Zaehlt eine Sitzung und loescht ihren Vermerk im selben Zug. Eine Schaetzung fuellt hoechstens bis zum Deckel."""
    if geschaetzt:
        aufrufe = min(aufrufe, max(0, _grenze(lauf, stand, konto) - _verbraucht(stand, konto)))
    stand["aufrufe"][konto] = _verbraucht(stand, konto) + aufrufe
    stand.pop("sitzung_offen", None)
    return aufrufe


def _fortschritt(stand: dict[str, Any]) -> dict[str, Any]:
    """Der Stand ohne das, was sich auch in einer vergeblichen Sitzung aendert."""
    return {feld: wert for feld, wert in stand.items() if feld not in ("aufrufe", "bilder_pruefer", "szenen")} | {
        "szenen": [{feld: wert for feld, wert in szene.items() if feld != "bilder_gezeigt"}
                   for szene in stand["szenen"]]}


def _sitzung(lauf: Lauf, rolle: str, sitzung: SitzungStarten, trockenlauf: bool) -> None:
    """Eine Sitzung der Rolle: Deckel, Zaehlung, und ein Halt, wenn sie abbrach oder nichts bewegt hat. Ihr Konto steht
    vor dem Start fest; nach der Annahme der Aussagenliste waere der Schritt schon ein anderer."""
    stand, konto = lauf.stand(), _konto(lauf, rolle)
    rest = _grenze(lauf, stand, konto) - _verbraucht(stand, konto)
    if rest <= 0:
        wofuer = "für die Aussagenliste" if konto == AUSSAGEN else "dieses Laufs"
        lauf.halten("deckel", SATZ_DECKEL.format(wofuer=wofuer, kennung=lauf.kennung))
        return

    def beginnen(stand: dict[str, Any]) -> None:
        stand["trocken"] = trockenlauf
        if lauf.daten.fachquellen:
            stand["sitzung_konto"] = konto
        if rolle == "pruefer":                  # ein neues Gespraech hat noch kein Bild gesehen
            stand["bilder_pruefer"] = []
            for szene in stand["szenen"]:
                szene["bilder_gezeigt"] = 0

    lauf.aendern(beginnen)
    vorher = _fortschritt(lauf.stand())
    ergebnis = sitzung(lauf, rolle, rest)

    if not ergebnis.offen:
        lauf.aendern(lambda stand: _buchen(lauf, stand, konto, ergebnis.aufrufe, ergebnis.geschaetzt))
    if ergebnis.abbruch is not None:
        lauf.halten("sitzung", ergebnis.abbruch)
    elif _fortschritt(lauf.stand()) == vorher:
        lauf.halten("ohne_fortschritt", SATZ_OHNE_FORTSCHRITT)


def _nachzaehlen(lauf: Lauf, sitzung: HermesSitzung) -> None:
    """Eine Sitzung, deren Programm starb, ist noch nicht gezaehlt. Dass sie nicht mehr laeuft, ist vorher geprueft."""
    stand = lauf.stand()
    offen = stand.get("sitzung_offen")
    if offen is not None:
        gezaehlt, konto = verbrauch(sitzung.tagesstand, offen), stand.get("sitzung_konto", offen["rolle"])
        aufrufe = lauf.aendern(lambda stand: _buchen(lauf, stand, konto, *gezaehlt))
        lauf.protokoll("sitzung_nachgezaehlt", rolle=konto, aufrufe=aufrufe, geschaetzt=gezaehlt[1])


def _weiter(lauf: Lauf, plus: int | None = None) -> None:
    """Hebt den Halt auf. Waren Versuche verbraucht, bekommt genau diese Stelle neue. Der Deckel der Aufrufe bleibt,
    ausser mit ``plus``: So viele Aufrufe bekommt das Konto, das ihn erreicht hat, noch dazu."""
    schritt = lauf.schritt()
    konto = _konto(lauf, "pruefer" if schritt == PRUEFUNG else "regie")

    def aufheben(stand: dict[str, Any]) -> None:
        grund = stand["halt"]["grund"] if stand["halt"] is not None else None
        if grund == "befund":
            stand["befund_versuche"] = 0
        elif grund == "versuche" and schritt == AUSSAGEN:
            stand["aussagen_versuche"] = 0
        elif grund == "versuche" and stand["konzept"] is None:
            stand["konzept_versuche"] = 0
        elif grund == "versuche" and stand["gliederung"] is None:
            stand["gliederung_versuche"] = 0
        elif grund == "versuche":
            for szene in stand["szenen"]:
                if szene["text"] is None:
                    szene["versuche"] = 0
        if plus is not None:
            bis = max(_grenze(lauf, stand, konto), _verbraucht(stand, konto)) + plus
            stand["deckel_bis"] = stand.get("deckel_bis", {}) | {konto: bis}
        stand["halt"] = None

    lauf.aendern(aufheben)
    if plus is not None:
        lauf.protokoll("deckel_plus", rolle=konto, plus=plus)


# --- Befehle -------------------------------------------------------------------------------------------------------


def _steuerung_lesen(angabe: str) -> tuple[str, str]:
    feld, gleich, wert = angabe.partition("=")
    if not gleich:
        raise LaufFehler("--steuerung braucht die Form feld=wert.")
    return feld.strip(), wert.strip()


def _neu(args: argparse.Namespace, melden: Melden) -> int:
    felder = {feld.name: getattr(args, feld.name) for feld in dataclasses.fields(Auftragsdaten)}
    if felder["konzept_pfad"]:
        if felder["halt_nach_konzept"]:
            raise LaufFehler("--halt-nach-konzept geht nicht mit --konzept-pfad, dieses Konzept steht schon fest.")
        felder["konzept_pfad"] = os.path.abspath(felder["konzept_pfad"])
        if not os.path.isfile(felder["konzept_pfad"]):
            raise LaufFehler("Die Konzeptdatei gibt es nicht.")
    if felder["machart"] == "bild":
        felder["mischung"] = False          # die Vorgabe des Schalters gilt dem Folienfilm
        if felder["bestand"] is not None:
            if not os.path.isdir(felder["bestand"]):
                raise LaufFehler("Den Ordner des Bestands gibt es nicht.")
            felder["bestand"] = os.path.abspath(felder["bestand"])
        if felder["vorlage"] is not None:
            if not os.path.isfile(felder["vorlage"]):
                raise LaufFehler("Die Datei der Vorlage gibt es nicht.")
            felder["vorlage"] = os.path.abspath(felder["vorlage"])
    felder["steuerung"] = tuple(_steuerung_lesen(angabe) for angabe in felder["steuerung"])
    lauf = Lauf.anlegen(Auftragsdaten(**felder))
    szenen_min, szenen_max = grenzen(lauf.daten.machart).szenen
    melden(f"Angelegt: {lauf.kennung}")
    melden(f"Ordner: {lauf.ordner}")
    melden(f"Kosten: höchstens {deckel('regie', szenen_max)} Aufrufe der Regie und {deckel('pruefer', szenen_max)} des "
           "Prüfers.")
    if lauf.daten.fachquellen:
        melden(f"Dazu höchstens {DECKEL_AUSSAGEN} Aufrufe für die Aussagenliste.")
    if lauf.daten.mischung or kann_bestellen(lauf.daten):       # die Mischung nennt auch die Obergrenze 0
        melden(f"Bilder und Clips: Obergrenze {lauf.daten.credits} Credits für dieses Video. "
               + ("Der Lauf geht dann nur mit --mit-kosten." if lauf.daten.credits
                  else "Es wird nichts Bezahltes bestellt."))
    if lauf.daten.stimme == "setup":
        nochmal = "nur mit neuem Text noch einmal" if lauf.daten.machart == "bild" else "noch einmal"
        melden(f"Mit Stimme: {szenen_min} bis {szenen_max} Szenen werden gesprochen, nachgebesserte {nochmal}. Über "
               f"ElevenLabs kostet das. Die Tagesgrenze liegt bei {video_stimme.tagesgrenze()} Szenen.")
    schalter = " --mit-kosten" if lauf.daten.credits or lauf.daten.stimme == "setup" else ""
    melden(f"Es läuft noch nichts. Weiter mit: starten {lauf.kennung}{schalter}")
    return 0


def _vertonen(args: argparse.Namespace, melden: Melden, bausteine: Bausteine | None) -> int:
    schilder: dict[int, str] = {}
    for nr, name in args.schild:
        if not (nr.isascii() and nr.isdigit()):
            raise LaufFehler("--schild braucht die Nummer einer Szene und den neuen Namen.")
        if schilder.setdefault(int(nr), name) != name:
            raise LaufFehler(f"Für Szene {nr} stehen zwei verschiedene Schilder da.")
    quelle = _laden(args)
    lauf, namen = vertonen.anlegen(quelle, bausteine or Bausteine.echt(), schilder)
    melden(f"Angelegt: {lauf.kennung}, vertonte Fassung von {quelle.kennung}")
    melden(f"Ordner: {lauf.ordner}")
    for alt, neu in namen.items():
        melden(f"Schild geändert: „{alt}“ heißt jetzt „{neu}“")
    texte = [szene["text"]["sprechtext"] for szene in lauf.stand()["szenen"]]
    melden(f"Zu sprechen: {len(texte)} Szenen, {sum(map(len, texte))} Zeichen. Mit der bezahlten Stimme kostet das.")
    melden(f"Es läuft noch nichts. Weiter mit: starten {lauf.kennung} --nur-bauen --mit-kosten")
    return 0


def _keine_sitzung(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
    return Sitzung(0, "", SATZ_NUR_BAUEN)


def _stimme_nennen(t: Bauteile, melden: Melden) -> None:
    weg = "direkt über ElevenLabs" if video_stimme.direkt_elevenlabs() else "über den Sprech-Dienst"
    try:
        heute = f"heute schon {t.zaehler.stand()[0]}"
    except ZaehlerFehler:
        heute = "der Zähler von heute ist nicht lesbar"
    melden(f"Gesprochen wird {weg}. Tagesgrenze: {video_stimme.tagesgrenze()} Szenen, {heute}.")
    if not os.environ.get("WERKBANK_ELEVENLABS_TAG", "").strip():
        melden("WERKBANK_ELEVENLABS_TAG ist nicht gesetzt, es gilt die Vorgabe aus dem Code.")


def _credits_nennen(lauf: Lauf, mit_kosten: bool, melden: Melden) -> None:
    """``LaufFehler``, wenn dieser Start etwas bestellen koennte und der Schalter fehlt, oder wenn er bezahlen soll,
    noch Geld uebrig hat und nicht darf: Der Lauf wuerde sonst ohne die bezahlten Bilder fertig. Ein Bildfilm, dem noch
    Bilder fehlen, haelt daran auch ohne den Schalter, denn ihn verlangt bei einer Sperre niemand."""
    sperre = medien.sperrsatz(lauf)
    if sperre:
        if lauf.daten.machart == "bild" and not _bilder_fertig(lauf):
            raise LaufFehler(sperre)
        if mit_kosten and medien.ausgegeben(lauf) < lauf.daten.credits and medien.zu_beschaffen(lauf):
            raise LaufFehler(sperre)
        melden(sperre)
    elif medien.kann_kosten(lauf):
        grenze = (f"Bilder und Clips dürfen in diesem Film mit allen seinen Vertonungen bis zu {lauf.daten.credits} "
                  "Credits kosten")
        if not mit_kosten:
            raise LaufFehler(f"{grenze}. Weiter geht es nur mit --mit-kosten.")
        melden(f"{grenze}, ausgegeben sind {medien.film_ausgegeben(lauf):g}.")


def _bilder_moeglich(lauf: Lauf, befehl: str, t: Bauteile, melden: Melden) -> None:
    """``LaufFehler``, wenn aus einem Lauf mit Mischung schon absehbar ein reiner Folienfilm wuerde. Steht die erste
    Szene, haelt das den Lauf nicht mehr auf: Dann bleibt es bei der Folie und einem Satz im Bericht. Eine Vertonung
    haelt es nie auf, ihr Film ist bekannt."""
    bezahlt = medien.kann_kosten(lauf)          # ohne den Schalter kam der Start nicht bis hierher
    fehlt, neues_bild = medien.vor_dem_bau(lauf, bezahlt=bezahlt)
    satz = sichtpruefung.bereit(t.quellen.augen) if fehlt else None
    ohne_quelle = neues_bild and not bezahlt and not _pc_erzeugt_bilder(t)
    if lauf.stand().get(vertonen.VERTONT_VON) is not None:
        if satz is not None or ohne_quelle:
            melden(SATZ_VERTONUNG_LUECKE.format(grund=satz or medien.SATZ_PC_AUS))
        return
    noch_einmal = _befehl(lauf, befehl)
    if satz is not None:
        raise LaufFehler(f"{satz} {sichtpruefung.ABHILFE.get(satz, '')} Ohne diese Prüfung kommt kein Bild ins Video. "
                         f"Danach noch einmal: {noch_einmal}. Oder leg den Lauf mit --nur-folien neu an.")
    if ohne_quelle:
        raise LaufFehler(SATZ_KEINE_BILDER.format(befehl=noch_einmal))


def _bilder_fertig(lauf: Lauf) -> bool:
    """Bildfilm: Stehen die Texte, und laesst sich fuer keine offene Szene mehr ein Bild beschaffen?"""
    return lauf.schritt() in (BAUEN, PRUEFUNG, ZUSAMMENFUEGEN, FERTIG) and not medien.bilder_offen(lauf)


def _bestellen_moeglich(lauf: Lauf, t: Bauteile) -> None:
    """``LaufFehler``, wenn sich die Bilder eines Bildfilms hier nicht pruefen oder nicht mit Vorlagenbild bestellen
    lassen: Sonst kosteten seine Texte Aufrufe fuer einen Film, den es nicht geben kann. Sind die Texte fertig und ist
    kein Bild mehr offen, ist beides gleich."""
    if _bilder_fertig(lauf):
        return
    satz = sichtpruefung.bereit(t.quellen.augen)
    if satz is not None:
        raise LaufFehler(f"{satz} {sichtpruefung.ABHILFE.get(satz, '')}".rstrip())
    satz = medien.schalter_satz(t.quellen.vorlagen_moeglich())
    if satz:
        raise LaufFehler(satz)


def _pc_erzeugt_bilder(t: Bauteile) -> bool:
    try:
        return bool(t.quellen.lokal_laeuft())
    except Exception:  # noqa: BLE001 - wer nicht antwortet, erzeugt auch nichts
        return False


def _umgebung_nennen(lauf: Lauf, melden: Melden) -> None:
    """Nennt nur Namen, nie Werte."""
    namen = _UMGEBUNG
    if lauf.daten.stimme == "setup":
        namen += _UMGEBUNG_STIMME + (() if video_stimme.direkt_elevenlabs() else _UMGEBUNG_DIENST)
    if lauf.daten.mischung or lauf.daten.machart == "bild" and kann_bestellen(lauf.daten):
        namen += _UMGEBUNG_MISCHUNG
    fehlt = [name for name in namen if not os.environ.get(name, "").strip()]
    if fehlt:
        melden(f"In dieser Umgebung nicht gesetzt: {', '.join(fehlt)}")


def _hermes_sitzung(args: argparse.Namespace, starten: Starten, abrufen: Abrufen | None) -> HermesSitzung:
    """Prueft, was sich ohne Kosten pruefen laesst, bevor am Lauf etwas geschieht."""
    try:
        tagesstand = _budget_laden(args.budget)
    except Exception as fehler:  # noqa: BLE001 - ein fremdes Skript
        raise LaufFehler("Das Budget-Skript lässt sich nicht laden.") from fehler
    hermes = shutil.which(args.hermes or "hermes")
    sitzung = HermesSitzung({"regie": args.zugang_regie, "pruefer": args.zugang_pruefer},
                            None if hermes is None else os.path.abspath(hermes), args.python_hermes, args.paket_ordner,
                            tagesstand, starten, abrufen)
    satz = sitzung.hindernis()
    if satz is not None:
        raise LaufFehler(satz)
    return sitzung


def _pfade_absolut(args: argparse.Namespace) -> None:
    """Hermes laeuft in seinem Heimordner und der Werkzeug-Server wieder woanders; dort zeigte ein relativer Pfad ins
    Leere. Ein blosser Programmname bleibt, den findet das System."""
    for name in (ARBEIT_VAR, *_ORDNER):
        wert = os.environ.get(name, "").strip()
        if wert:
            os.environ[name] = os.path.abspath(wert)
    for name in _WURZELN:
        paare = [teil.partition("=") for teil in os.environ.get(name, "").split(";")]
        if any(pfad.strip() for _, _, pfad in paare):
            os.environ[name] = ";".join(f"{kurz.strip()}={os.path.abspath(pfad.strip())}" for kurz, _, pfad in paare
                                        if pfad.strip())
    if os.path.dirname(args.python_hermes):
        args.python_hermes = os.path.abspath(args.python_hermes)
    if args.paket_ordner is not None:
        args.paket_ordner = args.paket_ordner.absolute()


def _nichts_laeuft_mehr(lauf: Lauf) -> None:
    """``LaufFehler``, solange Hermes aus einem frueheren Start noch arbeitet; beendet wird es von hier nie."""
    offen = lauf.stand().get("sitzung_offen")
    pid = None if offen is None else laufende(offen)
    if pid is not None:
        raise LaufFehler(SATZ_LAEUFT_NOCH.format(pid=pid))


def _darf_laufen(lauf: Lauf, args: argparse.Namespace) -> None:
    """``LaufFehler``, wenn dieser Befehl nicht zu diesem Lauf passt; geaendert ist dann noch nichts."""
    stand = lauf.stand()
    if args.nur_bauen and stand.get(vertonen.VERTONT_VON) is None:
        raise LaufFehler("--nur-bauen geht nur mit einem Lauf, der mit vertonen entstand.")
    if args.trocken:
        trocken.pruefen(lauf)
    if stand.get("trocken") is True and not args.trocken:
        raise LaufFehler("Das ist ein Trockenlauf mit Mustertexten. Er geht nur mit --trocken weiter.")
    if stand.get("trocken") is False and args.trocken:
        raise LaufFehler("In diesem Lauf stecken schon echte Sitzungen. Er geht nicht als Trockenlauf weiter.")
    if lauf.daten.bildweg == "mcp" and not args.trocken:
        raise LaufFehler("Ob Bilder beim Modell ankommen, ist noch nicht belegt. Mit --bildweg mcp geht darum nur ein "
                         "Trockenlauf; für einen echten Lauf bitte einen neuen ohne diese Angabe anlegen.")
    if lauf.daten.skill is not None and ablage() is None:
        raise LaufFehler(f"Der Auftrag nennt den Skill {lauf.daten.skill}, aber {ABLAGE_VAR} fehlt oder zeigt auf "
                         "keinen Ordner. Ohne die Ablage beginnt dieser Lauf nicht.")
    if args.befehl == "starten" and stand["halt"] is not None:
        raise LaufFehler(" ".join(["Der Lauf ist angehalten:", *_halt_saetze(lauf, stand["halt"])]))
    if args.befehl == "fortsetzen" and args.deckel_plus is not None and (stand["halt"] or {}).get("grund") != "deckel":
        raise LaufFehler("--deckel-plus geht nur, wenn der Lauf an seinem Deckel angehalten ist.")
    if args.befehl == "starten" and lauf.schritt() == HALT_KONZEPT:
        raise LaufFehler(f"Das Konzept wartet auf die Freigabe. Weiter mit: {_fortsetzen(lauf)}")


def _braucht_schalter(lauf: Lauf) -> bool:
    """Geht dieser Lauf nur mit ``--mit-kosten`` weiter? Ein kaputtes Bestellbuch meldet sich erst beim Weiterfahren."""
    if lauf.stand().get("trocken"):
        return False
    try:
        return lauf.daten.stimme == "setup" or medien.kann_kosten(lauf)
    except LaufFehler:
        return False


def _befehl(lauf: Lauf, name: str) -> str:
    """Zum Abtippen, mit den Schaltern, ohne die es nicht weitergeht."""
    vertont = lauf.stand().get(vertonen.VERTONT_VON) is not None
    return (f"{name} {lauf.kennung}" + (" --nur-bauen" if vertont else "")
            + (" --mit-kosten" if _braucht_schalter(lauf) else ""))


def _fortsetzen(lauf: Lauf) -> str:
    return _befehl(lauf, "fortsetzen")


def _halt_saetze(lauf: Lauf, halt: dict[str, Any]) -> list[str]:
    """Der Satz des Halts und wie es weitergeht; am Deckel steht das bis auf ``--mit-kosten`` schon in seinem Satz, und
    wo nur ein neuer Lauf hilft, auch."""
    if halt["satz"].endswith(medien.AUSWEGE):
        return [halt["satz"]]
    if halt["grund"] != "deckel":
        return [halt["satz"], f"Weiter mit: {_fortsetzen(lauf)}"]
    return [halt["satz"]] + (["Dazu gehört auch --mit-kosten."] if _braucht_schalter(lauf) else [])


def _konzept_abweichungen(lauf: Lauf, melden: Melden) -> None:
    """Minuten und Zielgruppe gehoeren zum Auftrag; wer sie in der Seite aendert, soll wissen, dass das nicht zaehlt."""
    seite, konzept = _seite_lesen(lauf), lauf.stand()["konzept"]
    for feld, name in (("minuten", "Minuten"), ("zielgruppe", "Zielgruppe")):
        if seite.get(feld) != konzept.get(feld):
            melden(f"{name} in {KONZEPT_SEITE} geändert: Das zählt nicht, es bleibt beim Auftrag.")


def _laufen(args: argparse.Namespace, melden: Melden, bausteine: Bausteine | None, bauteile: Bauteile | None,
            starten: Starten, abrufen: Abrufen | None) -> int:
    """``starten`` und ``fortsetzen``."""
    _pfade_absolut(args)
    lauf = _laden(args)
    with sperre(lauf.pfad("lauf.sperre")):
        _nichts_laeuft_mehr(lauf)
        _darf_laufen(lauf, args)
        t = bauteile or Bauteile.echt()
        _umgebung_nennen(lauf, melden)
        if lauf.daten.stimme == "setup":
            _stimme_nennen(t, melden)
            if not args.mit_kosten:
                raise LaufFehler("Dieser Lauf spricht mit Stimme, das kann kosten. Weiter geht es nur mit "
                                 "--mit-kosten.")
        if not args.trocken and kann_bestellen(lauf.daten):
            _credits_nennen(lauf, args.mit_kosten, melden)
            if lauf.daten.machart == "bild":
                _bestellen_moeglich(lauf, t)
        if not args.trocken and lauf.daten.mischung:
            _bilder_moeglich(lauf, args.befehl, t, melden)
        if args.trocken:
            melden("Trockenlauf: Es antwortet kein Modell, die Texte sind Muster.")
        sitzung: SitzungStarten = _keine_sitzung if args.nur_bauen else trocken.sitzung
        if not (args.trocken or args.nur_bauen):
            sitzung = _hermes_sitzung(args, starten, abrufen)
            _nachzaehlen(lauf, sitzung)
        stand = lauf.stand()
        # Nur wer vom fertigen Konzept gelesen hat, gibt es mit fortsetzen frei; nach einem anderen Halt galt der Befehl dem
        konzept_frei = (args.befehl == "fortsetzen" and lauf.schritt() == HALT_KONZEPT and stand["halt"] is None
                        and stand.get("konzept_gemeldet") is True)
        if args.befehl == "fortsetzen":
            _weiter(lauf, args.deckel_plus)
        if konzept_frei:
            _konzept_abweichungen(lauf, melden)
        ende = fahren(lauf, sitzung, bausteine or Bausteine.echt(), t, konzept_frei=konzept_frei, trockenlauf=args.trocken,
                      mit_kosten=args.mit_kosten, melden=melden)
        if ende == HALT:
            satz, *weiter = _halt_saetze(lauf, lauf.stand()["halt"])
            melden(f"Angehalten: {satz}")
            for zeile in weiter:
                melden(zeile)
            return 1
        if ende == HALT_KONZEPT:
            melden(f"Das Konzept ist fertig: {lauf.pfad(KONZEPT_SEITE)}")
            melden(f"Es lässt sich dort ändern. Freigeben und weiter mit: {_fortsetzen(lauf)}")
            lauf.aendern(lambda stand: stand.update(konzept_gemeldet=True))
            return 0
        melden(f"Fertig: {lauf.pfad(lauf.stand()['video']['datei'])}")
        melden(f"Bericht: {lauf.pfad(bericht.BERICHT_TEXT)}")
        return 0


def _stand(args: argparse.Namespace, melden: Melden) -> int:
    lauf = _laden(args)
    stand = lauf.stand()
    melden(f"Lauf {lauf.kennung}, nächster Schritt: {lauf.schritt()}")
    if stand.get("trocken"):
        melden("Trockenlauf")
    if stand["halt"] is not None:
        melden(f"Angehalten: {stand['halt']['satz']}")
        if stand["halt"]["grund"] == "quellen":         # die abgegebene Liste hat nur Luecken
            for luecke in stand["aussagen_nur_luecken"]["aussagen"]:
                melden(f"Lücke: {anzeige(luecke['aussage'])}")
    if stand["gliederung"] is not None:
        melden(f"Titel: {_sauber(stand['gliederung']['titel'])}")
    for szene in stand["szenen"]:
        melden(f"Szene {szene['nr']}: Text {_ja(szene['text'])}, gebaut {_ja(szene['clip'])}")
    melden(bericht.aufrufe_satz(stand["aufrufe"]))
    return 0


def _ja(wert: object) -> str:
    return "nein" if wert is None else "ja"


def _urteil(args: argparse.Namespace, melden: Melden) -> int:
    lauf = _laden(args)
    if lauf.stand().get("trocken"):
        raise LaufFehler("Ein Trockenlauf kommt nicht ins Werkbuch.")
    werkbuch.urteil(lauf, args.text)
    melden("Das Urteil steht im Werkbuch.")
    return 0


def _laden(args: argparse.Namespace) -> Lauf:
    return Lauf.laden(arbeit_wurzel() / args.kennung)


# --- Programm ------------------------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ablauf", description="Ein Video der Regie anlegen, fahren und ansehen.")
    befehle = parser.add_subparsers(dest="befehl", required=True)

    neu = befehle.add_parser("neu", help="einen Lauf anlegen; es beginnt noch nichts")
    neu.add_argument("--mandant", required=True, help="Kennung der Marke")
    for name in ("thema", "beschreibung", "zielgruppe", "firma"):
        neu.add_argument(f"--{name}", default="")
    neu.add_argument("--minuten", type=int)
    neu.add_argument("--konzept-pfad", help="fertiges Konzept, statt Thema, Zielgruppe und Minuten")
    neu.add_argument("--fachquelle", action="append", dest="fachquellen", default=[],
                     metavar="Fachquellen/<datei>.md", help="geprüfte Datei der Marke, mehrfach erlaubt; das Video "
                     "entsteht dann nur aus diesen Quellen")
    for name in ("skill", "art", "foliensatz"):
        neu.add_argument(f"--{name}")
    neu.add_argument("--auch-entwurf", action="store_true", help="auch nicht freigegebene Skills; ergibt eine Probe")
    neu.add_argument("--machart", choices=MACHARTEN, default="folien",
                     help="folien oder bild, ein Film aus Bildern mit Einblendungen")
    neu.add_argument("--bestand", metavar="ORDNER", help="Ordner mit den Bildern eines Bildfilms, mit --credits "
                     "freiwillig")
    neu.add_argument("--vorlage", metavar="DATEI", help="Bild, dem die bestellten Bilder eines Bildfilms folgen, nur "
                     "mit --credits")
    neu.add_argument("--steuerung", action="append", default=[], metavar="FELD=WERT",
                     help="Ton oder Aufbau eines Bildfilms anders als bei der Marke, mehrfach erlaubt")
    neu.add_argument("--stimme", choices=STIMMEN, default="stumm")
    neu.add_argument("--bildweg", choices=BILDWEGE, default="kein")
    neu.add_argument("--halt-nach-konzept", action="store_true")
    neu.add_argument("--nur-folien", dest="mischung", action="store_false", help="ohne Bilder, Clips und große Figur")
    neu.add_argument("--credits", type=int, default=0, metavar=f"0..{CREDITS_MAX}",
                     help="Obergrenze für bezahlte Bilder und Clips; 0 bestellt nichts")

    for name, hilfe in (("starten", "einen neuen Lauf fahren"), ("fortsetzen", "nach einem Halt weiterfahren")):
        fahrt = befehle.add_parser(name, help=hilfe)
        fahrt.add_argument("kennung")
        weise = fahrt.add_mutually_exclusive_group()
        weise.add_argument("--trocken", action="store_true", help="mit Mustertexten, ohne Modell, stumm")
        weise.add_argument("--nur-bauen", action="store_true", help="eine vertonte Fassung bauen, ohne Modell")
        fahrt.add_argument("--zugang-regie", help="Adresse des Zugangs der Regie auf 127.0.0.1")
        fahrt.add_argument("--zugang-pruefer", help="Adresse des Zugangs des Prüfers auf 127.0.0.1")
        fahrt.add_argument("--budget", type=Path, help="Budget-Skript mit der Funktion tagesstand")
        fahrt.add_argument("--hermes", help="Programm hermes, sonst das aus PATH")
        fahrt.add_argument("--python-hermes", default=sys.executable, help="Python für den Werkzeug-Server")
        fahrt.add_argument("--paket-ordner", type=Path, help="Ordner mit dem Paket mcp, falls es Hermes fehlt")
        fahrt.add_argument("--mit-kosten", action="store_true",
                           help="nötig für einen Lauf mit Stimme oder mit Credits für Bilder und Clips")
        if name == "fortsetzen":
            fahrt.add_argument("--deckel-plus", type=int, choices=range(1, PLUS_MAX + 1), metavar=f"1..{PLUS_MAX}",
                               help="so viele Aufrufe mehr für die Rolle oder die Aussagenliste, je nachdem, "
                                    "wessen Deckel erreicht ist")

    ton = befehle.add_parser("vertonen", help="einen fertigen stummen Lauf als neuen Lauf mit Stimme anlegen")
    ton.add_argument("kennung")
    ton.add_argument("--schild", nargs=2, action="append", default=[], metavar=("SZENE", "NAME"),
                     help="kürzerer Name für den Abschnitt dieser Szene")
    befehle.add_parser("stand", help="zeigen, wo ein Lauf steht").add_argument("kennung")
    urteil = befehle.add_parser("urteil", help="das Wort des Betreibers ins Werkbuch schreiben")
    urteil.add_argument("kennung")
    urteil.add_argument("text")
    return parser


def _argumente(argv: list[str] | None) -> argparse.Namespace:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.befehl in ("starten", "fortsetzen") and not (args.trocken or args.nur_bauen):
        if not (args.zugang_regie and args.zugang_pruefer and args.budget):
            parser.error("Entweder --trocken, --nur-bauen (vertonte Fassung) oder --zugang-regie, --zugang-pruefer und "
                         "--budget angeben.")
        for zugang in (args.zugang_regie, args.zugang_pruefer):
            try:
                zugang_pruefen(zugang)
            except ValueError:
                parser.error("Ein Zugang muss mit http auf 127.0.0.1 liegen.")
    return args


def main(argv: list[str] | None = None, *, bausteine: Bausteine | None = None, bauteile: Bauteile | None = None,
         starten: Starten = subprocess.Popen, abrufen: Abrufen | None = None) -> int:
    """Fuehrt einen Befehl aus. Die uebrigen Parameter tauschen Tests aus."""
    def melden(satz: str) -> None:
        print(satz, flush=True)

    try:
        args = _argumente(argv)
    except SystemExit as ende:      # argparse: 2 bei falscher Bedienung, 0 nach --help
        return int(ende.code or 0)
    try:
        if args.befehl == "neu":
            return _neu(args, melden)
        if args.befehl == "vertonen":
            return _vertonen(args, melden, bausteine)
        if args.befehl == "stand":
            return _stand(args, melden)
        if args.befehl == "urteil":
            return _urteil(args, melden)
        return _laufen(args, melden, bausteine, bauteile, starten, abrufen)
    except LaufFehler as fehler:
        melden(str(fehler))
    except KeyboardInterrupt:       # in einer Sitzung haelt schon ``HermesSitzung`` den Lauf an
        melden("Mit Strg+C abgebrochen, was fertig ist, bleibt erhalten.")
    except Exception as fehler:  # noqa: BLE001 - der Text einer fremden Ausnahme kann Pfade enthalten
        melden(f"Unerwarteter Fehler ({type(fehler).__name__}). Was fertig ist, bleibt erhalten.")
    return 1


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(errors="replace")     # type: ignore[union-attr]
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())

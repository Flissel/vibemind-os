"""Aus angenommenen Szenentexten werden Clips, aus den Clips wird das Video. Das macht das Programm, nie der Agent.

Je Szene ein Ordner ``szenen/s<nr>-r<runde>/``: ``ton.wav`` und ``gesprochen.json`` (der Ton und seine Satzzeiten),
``clip.mp4`` und spaeter die Standbilder; im Bildfilm sagt ``bild.json`` bei einem bestellten Motiv, mit welchem Bild
der Clip gebaut ist. Der Ton entsteht zuerst und bleibt: Scheitert danach etwas, wird er beim
Fortsetzen wiederverwendet, solange Sprechtext, Stimme und Sprechweg gleich sind, also nichts zweimal gesprochen und
gezaehlt. ``bau/`` liegt nur nach einem gescheiterten Bau noch da; beim Bildfilm ist es auch dann weggeraeumt.

Die Seite entsteht wie in ``video_rendern.szene_rendern`` (gleiche Dateien, ohne Skill Byte fuer Byte gleich), nur
kommt das HTML aus ``huelle.szene_html``. Clip-Folien kann dieser Weg nicht.

In einem Lauf mit Mischung liegen Bilder, Clips und die grosse Figur ueber den Folien (``mischung.mischen``).
``medien_holen`` beschafft sie vor dem Bauen; was beim Bauen fehlt, faellt weg, und die Folie laeuft weiter. Der
gebaute Plan steht als ``bild`` beim Clip im Stand.

Ein Bildfilm hat keine Seite: Seine Szene ist ein Bild (``medien.szenenbild``) mit durchsichtigen Ebenen (``bildbau``).
Bei einem Bildpaar wird daraus ein Clip gerechnet, der mit dem Bild der Bezugsszene beginnt (``bildpaar``); geht das mit
diesen beiden Bildern nicht, zeigt die Szene ihr eigenes mit Zoom, und ``bildpaare.json`` sagt je Szene, warum. Erst
spricht ``ton_vorab`` alle offenen Szenen, dann legt ``bestand_holen`` ihre Bilder in den Lauf und ``bilder_holen``
beschafft die bestellten, dann wird gebaut. Was sich ohne Ton pruefen laesst, prueft ``ton_vorab`` vorher. Fehlt ein
Bild oder ist es ein anderes, haelt der Lauf. Gibt der Pruefer eine Szene zurueck und ihr Sprechtext bleibt gleich,
wird sie nicht noch einmal gesprochen.

Ist die Figur der Marke eine Person (``person``), bewegt sie in der gesprochenen Szene die Lippen, wo sie gross ist.
Antwortet die Laufzeit nicht, haelt der Lauf vor dem Sprechen; ist der Ton schon da oder scheitert ein Lauf, steht dort
ihr Standbild, und ``lippen`` beim Clip im Stand sagt es. Von ihr bleibt nach dem Bauen nur der fertige Clip.

Ein Film aus Fachquellen bekommt am Ende den Aufdruck und die Quellenkarte, in beiden Macharten. Ohne Aufdruck heisst
er nur ``zusammen.mp4`` und liegt nur so lange da, bis der letzte Durchgang fertig oder gescheitert ist; nach einem
harten Absturz bleibt er liegen, bis der Lauf fortgesetzt wird.

Dieser Weg wartet auf die Werkbank: Gebaut wird nur, wenn sie nichts tut und genug Speicher frei ist, und immer nur
eine Szene zur Zeit ueber alle Laeufe (``bau.sperre``). Geht es nicht weiter, haelt der Lauf an, und der Aufrufer
bekommt ``Angehalten``; der Satz dazu steht im Stand.
"""

from __future__ import annotations

import contextlib
import copy
import filecmp
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import unicodedata
import uuid
import wave
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from spaces.marketing.claw import video_bild, video_code, video_mund, video_slides, video_texte
from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import video_rendern, video_stimme, video_zusammen
from spaces.marketing.workers.video_rendern import DAUER_TOLERANZ_S, RenderFehler
from spaces.marketing.workers.video_stimme import Gesprochen, Satz, StimmeFehler, ZaehlerFehler
from spaces.marketing.workers.video_zusammen import ZusammenFehler
from spaces.marketing.workers.werkbank_arbeiter import (SATZ_LIPPEN_AUSGEFALLEN, SATZ_LIPPEN_GEKAPPT,
                                                        an_wortgrenze)
from spaces.video.regie.skills.huelle import marke_mit_skill, szene_html
from spaces.video.regie.skills.skill import Skill, SkillFehler
from spaces.video.regie.werkzeuge import bestand, bildfilm, bildpaar
from spaces.video.regie.werkzeuge.bauteile import Bauteile, stille_sprechen
from spaces.video.regie.werkzeuge.bildbau import AUFDRUCK, KARTE_S, ebenen, karten_umbruch
from spaces.video.regie.werkzeuge.lauf import (_STEUERZEICHEN, ZUSAMMENFUEGEN, Lauf, LaufFehler, arbeit_wurzel,
                                               kann_bestellen, sperre)
from spaces.video.regie.werkzeuge.medien import (BILD_VERMERK, MEDIEN_ORDNER, Szenenbild, beschaffen, bestand_datei,
                                                 bestand_eintragen, bilder_beschaffen, fertige, gebaute_bilder,
                                                 noch_bestellbar, startbild, steht_aus, szenenbild, wieder_offen)
from spaces.video.regie.werkzeuge.mischung import mischen
from spaces.video.regie.werkzeuge.person import (RAHMEN_FELDER, SATZ_LIPPEN, lippen_bereit, pause_merken,
                                                 person_des_laufs)
from spaces.video.regie.werkzeuge.vorgaben import aussehen_des_laufs, erlaubte_ordner, vorgaben

# Der Arbeiter meldet einen Durchlauf erst an dessen Ende und ruht dann 30 s. Eine aeltere Meldung heisst, dass er wohl
# schon wieder arbeitet; bis 45 s bleibt ein kleines Fenster, in dem er unbemerkt angefangen hat.
WERKBANK_ALTER_S = 45
WERKBANK_OHNE_ARBEIT = ("leer", "wartet", "deckel", "tagesgrenze", "stimme_fehlt", "budget")
SPEICHER_MIN = 3 * 1024 ** 3
WARTEN_TAKT_S = 15
WARTEN_S = 1800
SPERRE_WARTEN_S = 1800.0

STANDBILDER_MAX = 3
ENGINE_NAMEN = {"elevenlabs": "ElevenLabs", "chatterbox": "Chatterbox"}
LIPPEN_SAETZE = {"ausfaelle": SATZ_LIPPEN_AUSGEFALLEN, "gekappt": SATZ_LIPPEN_GEKAPPT}     # Zaehler von lippen.Lippen
ZWISCHEN, KARTE = "zusammen.mp4", "quellenkarte.mp4"      # der Film noch ohne Aufdruck, die Quellenkarte als Clip
PAARE_DATEI = "bildpaare.json"      # je Bildpaar der letzte Stand, nur fuer den Bericht
KARTE_EINTRAEGE_MAX, KARTE_EINTRAG_ZEILEN = 6, 2
# Nach diesen Wortenden und nach kurzen Woertern beendet ein Punkt im Herausgeber keinen Satz, ausser es ist eine
# Rechtsform. Was fehlt, kuerzt den Namen falsch; was zu viel ist, laesst ihn nur laenger
KARTE_ABKUERZUNGEN = ("akad", "bibl", "dipl", "ehem", "europ", "evtl", "gem", "gesellsch", "hrsg", "inkl", "inst",
                      "prof", "techn", "univ", "verb", "verw", "wiss")
KARTE_RECHTSFORMEN = frozenset({"ag", "eg", "gbr", "kg", "mbh", "ohg", "se", "ug"})
VOR_ENDE_S = 0.25           # so weit vor dem Ende eines Bildschritts: alles steht da, die Blende (0,2 s) kommt erst

# An jeder Grenze eines Schritts, der das ganze Bild fuellt: wie die Blende am Rand einer Szene, nur auf und wieder zu.
# Folie auf Folie wechselt ohne, dort bewegt sich der Inhalt herein
BLENDE_EIN = '<div class="blende ein"></div>'            # so setzt sie auch video_slides an den Rand einer Szene
WECHSEL_CSS = "@keyframes blende-wechsel { 0% { opacity: 0; } 50% { opacity: 1; } 100% { opacity: 0; } }\n"

SATZ_WERKBANK = "Die Werkbank arbeitet noch. Der Lauf wartet und lässt sich später fortsetzen."
SATZ_SPEICHER = "Es sind weniger als 3 GB Arbeitsspeicher frei. Der Lauf wartet und lässt sich später fortsetzen."
SATZ_BELEGT = "Ein anderer Lauf baut gerade. Dieser Lauf wartet und lässt sich später fortsetzen."
SATZ_STIMME = "Die Stimme ist gerade nicht bereit. Der Lauf lässt sich später fortsetzen."
SATZ_ZAEHLER = ("Der Zähler für gesprochene Szenen lässt sich nicht lesen oder schreiben. Ohne ihn wird nichts "
                "gesprochen.")
SATZ_TAGESGRENZE = ("Heute sind schon {n} Szenen gesprochen, mehr erlaubt die Tagesgrenze nicht. Der Lauf lässt sich "
                    "morgen fortsetzen.")


SATZ_MEDIEN = ("Die Bilder und Clips ließen sich nicht beschaffen. Versuch es noch einmal, bestellt wird dabei nichts "
               "doppelt. Bleibt es dabei, leg den Lauf mit --nur-folien neu an.")
SATZ_BESTAND = "Die Bilder des Bestands ließen sich nicht in den Lauf legen. Der Lauf lässt sich später fortsetzen."
SATZ_BILD_FEHLT = "Bild {name} liegt nicht unversehrt im Lauf. Beim Fortsetzen kommt es neu aus dem Bestand."
SATZ_SZENENBILD_FEHLT = "Für Szene {nr} gibt es kein Bild."
SATZ_PAAR_ERSATZ = "Szene {nr} hat nur ein Ersatzbild."
SATZ_PAAR_WEG = "Das Bild von Szene {nr} ist nicht mehr da."
SATZ_PAAR_GLEICH = "Beide Szenen zeigen dasselbe Bild."
SATZ_TON_KURZ = ("Der abgelegte Ton ist kürzer als der gesprochene. Noch einmal gesprochen wird erst, wenn "
                 "{ordner}/ton.wav im Ordner des Laufs gelöscht ist.")


class Angehalten(LaufFehler):
    """Der Lauf ist angehalten; der Text ist der Satz aus dem Stand."""


class _MediumFehlt(Exception):
    """``datei`` aus ``medien/`` liess sich nicht neben die Seite legen; ``typ`` ist der Name des Fehlers."""

    def __init__(self, datei: str, typ: str) -> None:
        super().__init__(datei)
        self.datei, self.typ = datei, typ


# --- Warten --------------------------------------------------------------------------------------------------------


def werkbank_frei(antwort: dict | None, jetzt: datetime) -> bool:
    """Frei ist die Werkbank ohne Arbeiter (``None``) oder wenn er sich eben gemeldet und nichts zu tun hatte. Alles
    andere heisst belegt, auch eine Antwort, die nicht zu lesen ist."""
    if antwort is None:
        return True
    try:
        gemeldet = datetime.strptime(antwort["letzter_lauf"], "%Y-%m-%d %H:%M:%S")
        ergebnis = antwort["letztes_ergebnis"]
    except (KeyError, TypeError, ValueError):
        return False
    return 0 <= (jetzt - gemeldet).total_seconds() <= WERKBANK_ALTER_S and ergebnis in WERKBANK_OHNE_ARBEIT


def warten(lauf: Lauf, t: Bauteile, hoechstens_s: float = WARTEN_S) -> bool:
    """Wartet, bis die Werkbank frei und genug Speicher da ist. Ist die Zeit um, haelt der Lauf an: ``False``."""
    for rest in range(math.ceil(hoechstens_s / WARTEN_TAKT_S), -1, -1):
        frei = werkbank_frei(t.werkbank(), t.jetzt())
        if frei and t.speicher_frei() >= SPEICHER_MIN:
            return True
        if rest:
            t.schlafen(WARTEN_TAKT_S)
    lauf.halten(*(("speicher", SATZ_SPEICHER) if frei else ("werkbank", SATZ_WERKBANK)))
    return False


def _angehalten(lauf: Lauf) -> Angehalten:
    return Angehalten(lauf.stand()["halt"]["satz"])


def _nicht_angehalten(lauf: Lauf) -> dict:
    """Der frische Stand; ist der Lauf angehalten, ``Angehalten``."""
    stand = lauf.stand()
    if stand["halt"] is not None:
        raise _angehalten(lauf)
    return stand


def _halten(lauf: Lauf, grund: str, satz: str) -> Angehalten:
    lauf.halten(grund, satz)
    return _angehalten(lauf)


@contextlib.contextmanager
def _bauhalt(lauf: Lauf, nr: int) -> Iterator[None]:
    """Jeder Fehler darin haelt den Lauf mit einem Satz zu Szene ``nr`` an."""
    try:
        yield
    except Angehalten:
        raise
    except Exception as fehler:  # noqa: BLE001
        raise _halten(lauf, "bau", _bausatz(lauf, nr, fehler)) from None


@contextlib.contextmanager
def _medienhalt(lauf: Lauf, satz: str) -> Iterator[None]:
    """Jeder Fehler darin haelt den Lauf an, ein ``LaufFehler`` mit seinem Text, ein fremder mit ``satz``."""
    try:
        yield
    except LaufFehler as fehler:
        raise _halten(lauf, "medien", str(fehler)) from None
    except Exception as fehler:  # noqa: BLE001
        lauf.protokoll("medienfehler", ausnahme=type(fehler).__name__)
        raise _halten(lauf, "medien", satz) from None


@contextlib.contextmanager
def _bauplatz(lauf: Lauf, t: Bauteile) -> Iterator[None]:
    """Nur ein Lauf baut, und nur, wenn der Rechner frei ist; sonst haelt der Lauf an."""
    with contextlib.ExitStack() as offen:
        try:
            offen.enter_context(sperre(arbeit_wurzel() / "bau.sperre", SATZ_BELEGT, warten_s=SPERRE_WARTEN_S))
        except LaufFehler as fehler:
            raise _halten(lauf, "werkbank", str(fehler)) from None
        if not warten(lauf, t):
            raise _angehalten(lauf)
        yield


# --- Ton -----------------------------------------------------------------------------------------------------------


def _szenenordner(zeile: dict) -> str:
    return f"szenen/s{zeile['nr']}-r{zeile['runde']}"


def _ton_lesen(lauf: Lauf, zeile: dict, schluessel: str | None = None) -> Gesprochen | None:
    """Der abgelegte Ton; ``None``, wenn er fehlt oder zu einem anderen ``schluessel`` gehoert. Kaputte Angaben gelten
    als kein Ton und stehen im Protokoll. Laesst das System die Datei nicht lesen, ist der Ton vermutlich da: dann
    ``LaufFehler``, statt ihn still noch einmal zu bezahlen."""
    ordner = _szenenordner(zeile)
    wav = lauf.pfad(ordner, "ton.wav")
    try:
        daten = lauf.lesen_json(f"{ordner}/gesprochen.json")
        if daten is None or not wav.is_file() or schluessel not in (None, daten["schluessel"]):
            return None
        satzzeiten = [Satz(**satz) for satz in daten["saetze"]]
        zahlen = [daten["dauer_s"], *(zahl for satz in satzzeiten for zahl in (satz.start_s, satz.dauer_s))]
        if not satzzeiten or not all(isinstance(zahl, (int, float)) for zahl in zahlen):
            raise TypeError
        return Gesprochen(satzzeiten, daten["engine"], False, wav, daten["dauer_s"])
    except (LaufFehler, OSError, KeyError, TypeError) as fehler:
        if isinstance(fehler, OSError) or isinstance(fehler.__cause__, OSError):
            raise LaufFehler(f"Der fertige Ton von Szene {zeile['nr']} ist gerade nicht lesbar. Damit nichts doppelt "
                             "gesprochen wird, geht es erst weiter, wenn er es wieder ist.") from None
        lauf.protokoll("ton_unlesbar", nr=zeile["nr"])
        return None


def _ton_ablegen(lauf: Lauf, ordner: str, schluessel: str, gesprochen: Gesprochen) -> Gesprochen:
    """Erst die WAV, dann die Angaben: Ohne ``gesprochen.json`` gilt kein Ton. Der alte Ton bleibt bis hierher liegen,
    also auch, wenn das Sprechen nicht erlaubt war oder scheiterte."""
    wav = lauf.pfad(ordner, "ton.wav")
    lauf.pfad(ordner, "gesprochen.json").unlink(missing_ok=True)
    os.replace(gesprochen.wav, wav)
    lauf.schreiben_json(f"{ordner}/gesprochen.json", {
        "schluessel": schluessel, "engine": gesprochen.engine, "dauer_s": gesprochen.dauer_s,
        "saetze": [asdict(satz) for satz in gesprochen.saetze]})
    return Gesprochen(gesprochen.saetze, gesprochen.engine, False, wav, gesprochen.dauer_s)


def _sprechweg(lauf: Lauf, text: str, stimme: str) -> tuple[str, str]:
    """Der Weg, auf dem dieser Lauf jetzt spricht, und der Schluessel, unter dem der Ton dazu liegt."""
    if lauf.daten.stimme == "stumm":
        weg = "stumm"
    else:
        weg = "direkt" if video_stimme.direkt_elevenlabs() else "dienst"
    return weg, hashlib.sha256(json.dumps([text, stimme, weg]).encode("ascii")).hexdigest()


def _ton(lauf: Lauf, zeile: dict, stimme: str, t: Bauteile, *, mit_lippen: bool = False) -> Gesprochen:
    """Der Ton der Szene, der abgelegte oder ein neuer. Stumme Laeufe beruehren weder Zaehler noch Dienst.
    ``mit_lippen``: neu gesprochen wird nur, wenn die Lippen-Laufzeit bereit ist."""
    text = zeile["text"]["sprechtext"]
    weg, schluessel = _sprechweg(lauf, text, stimme)
    ordner = _szenenordner(zeile)
    vorhanden = _ton_lesen(lauf, zeile, schluessel)
    if vorhanden is not None:
        return vorhanden
    ziel = lauf.pfad(ordner)
    ziel.mkdir(parents=True, exist_ok=True)
    if weg == "stumm":
        return _ton_ablegen(lauf, ordner, schluessel, stille_sprechen(text, ziel))
    if mit_lippen and not lippen_bereit(lauf, t.personen, t.jetzt()):
        raise _halten(lauf, "lippen", SATZ_LIPPEN)
    _sprechen_erlaubt(lauf, weg, t)
    return _sprechen_gezaehlt(lauf, zeile["nr"], text, stimme, weg, t, ordner, schluessel)


def _sprechen_erlaubt(lauf: Lauf, weg: str, t: Bauteile) -> None:
    """Wie ``werkbank_arbeiter._tagesgrenze_frei``: Ueber den Dienst gilt die Grenze erst, wenn er heute ueber
    ElevenLabs gesprochen hat. Schreibbar muss der Zaehler hier immer sein: Wer spricht, zeigt erst die Antwort."""
    if not t.stimme_bereit():
        raise _halten(lauf, "stimme", SATZ_STIMME)
    try:
        gezaehlt, dienst = t.zaehler.stand()
        t.zaehler.schreibbar()
    except ZaehlerFehler:
        raise _halten(lauf, "zaehler", SATZ_ZAEHLER) from None
    grenze = video_stimme.tagesgrenze()
    if (weg == "direkt" or dienst) and gezaehlt >= grenze:
        raise _halten(lauf, "tagesgrenze", SATZ_TAGESGRENZE.format(n=gezaehlt))


def _sprechen_gezaehlt(lauf: Lauf, nr: int, text: str, stimme: str, weg: str, t: Bauteile, ordner: str,
                       schluessel: str) -> Gesprochen:
    """Wie ``werkbank_arbeiter._sprechen_gezaehlt``: direkt steht die gezaehlte Zeile vor dem Sprechen, ueber den
    Dienst danach und nur, wenn ElevenLabs sprach. Ohne Buchung geht es nicht weiter, aber was gesprochen ist, bleibt."""
    kennung8 = lauf.kennung.replace("-", "")[-8:]

    def buchen(art: str, ergebnis: str) -> bool:
        try:
            t.zaehler.buchen(art, kennung8, nr, weg, ergebnis)
        except ZaehlerFehler as fehler:
            lauf.protokoll("zaehlerfehler", nr=nr, ausnahme=str(fehler))      # nur der Typname
            return False
        return True

    if weg == "direkt" and not buchen("sprechen", "begonnen"):
        raise _halten(lauf, "zaehler", SATZ_ZAEHLER)
    try:
        # {}: nur die gemeinsame Liste; die der Marke kommt erst mit der Antwort von /arbeit (Stufe 4)
        gesprochen = t.sprechen(text, stimme, lauf.pfad(ordner), aussprache={})
    except Exception as fehler:
        if weg == "direkt":
            buchen("ergebnis", "fehler")
        elif getattr(fehler, "elevenlabs", False) is True:
            buchen("sprechen", "fehler")
        raise
    gezaehlt = True
    try:
        gesprochen = _ton_ablegen(lauf, ordner, schluessel, gesprochen)
    finally:
        if weg == "direkt":
            buchen("ergebnis", "ok")            # gezaehlt ist schon die Zeile davor
        elif gesprochen.engine == "elevenlabs":
            gezaehlt = buchen("sprechen", "ok")
    if not gezaehlt:
        raise _halten(lauf, "zaehler", SATZ_ZAEHLER)
    return gesprochen


# --- Medien --------------------------------------------------------------------------------------------------------


def medien_holen(lauf: Lauf, t: Bauteile, *, mit_kosten: bool) -> None:
    """Beschafft vor dem Bauen alle Bilder und Clips, die offene Szenen brauchen. Ein Medium, das es nicht gibt, haelt
    den Lauf nicht an; geht gar nichts, kommt ``Angehalten`` wie bei ``szene_bauen``."""
    if not lauf.daten.mischung:
        return
    with _bauplatz(lauf, t):
        _nicht_angehalten(lauf)
        with _medienhalt(lauf, SATZ_MEDIEN):
            beschaffen(lauf, t.quellen, mit_kosten=mit_kosten)


def _medium_ablegen(schritt: video_slides.Schritt, i: int, quelle: Path, ordner: Path, t: Bauteile) -> None:
    """Legt Bild oder Clip eines Einschubs neben die Seite; ``_MediumFehlt``, wenn das nicht geht."""
    ist_bild = schritt.vorlage == "bildszene"
    feld, name = ("bild_name", f"bild{i}.jpg") if ist_bild else ("clip_name", f"clip-{i}.mp4")
    try:
        if ist_bild:
            shutil.copyfile(quelle, ordner / name)
        else:
            t.clip_zuschneiden(quelle, ordner / name, schritt.dauer_s)
    except (OSError, RenderFehler) as fehler:
        raise _MediumFehlt(schritt.felder["datei"], type(fehler).__name__) from None
    schritt.felder = {**schritt.felder, feld: name}


def _wechsel_blenden(html: str, plan: list[video_slides.Schritt], szene: dict, dauer_s: float) -> str:
    """Setzt die Blenden an die Grenzen der Vollbild-Schritte und dorthin, wo einer die Szene beginnt oder beendet;
    ohne solche Schritte bleibt die Seite, wie sie ist."""
    voll = [schritt.vorlage in video_slides.VOLLBILD_VORLAGEN for schritt in plan]
    if not any(voll):
        return html
    halb = video_slides.BLENDE_S
    blenden = "".join(f'<div class="blende" style="animation:blende-wechsel {2 * halb:.3f}s linear '
                      f'{nach.start_s - halb:.3f}s both"></div>\n'
                      for i, nach in enumerate(plan[1:], 1) if voll[i - 1] or voll[i])
    if szene["nr"] == 1 and voll[0]:                    # das erste Bild des Videos steht sofort
        html = html.replace(BLENDE_EIN, "")
    if szene.get("uebergang") != "blende":              # sonst hat die Seite beide Blenden schon
        blenden += f"{BLENDE_EIN}\n" if voll[0] and szene["nr"] != 1 else ""
        blenden += (f'<div class="blende aus" style="animation-delay:{max(0.0, dauer_s - halb):.3f}s"></div>\n'
                    if voll[-1] else "")
    for marke, davor in (("</style>", WECHSEL_CSS), ('<audio id="ton"', blenden)):
        if html.count(marke) != 1:
            raise RenderFehler("Die Seite der Szene hat nicht den erwarteten Aufbau.")
        html = html.replace(marke, davor + marke)
    return html


# --- Clip ----------------------------------------------------------------------------------------------------------


def _html(szene: dict, plan: list[video_slides.Schritt], marke: dict, dauer_s: float, aussehen: Skill | None,
          erklaer: dict | None, mund_css: str) -> str:
    try:
        return szene_html(szene, plan, marke, "ton.wav", dauer_s, aussehen, erklaer=erklaer, mund_css=mund_css)
    except SkillFehler:
        raise
    except ValueError as fehler:        # nur hier ist der Text eines ValueError ein Satz aus dem eigenen Haus
        raise RenderFehler(str(fehler)) from None


def _clip(szene: dict, gesprochen: Gesprochen, marke: dict, ordner: Path, ziel: Path, t: Bauteile, *,
          aussehen: Skill | None = None, erklaer: dict | None = None,
          bild_ordner: frozenset[str] | None = None, medien: dict[str, Path] | None = None,
          lippen: Callable[[Path, float, float], Path | None] | None = None) -> float:
    """Eine gesprochene Szene als Clip ``ziel``; die Schritte von ``video_rendern.szene_rendern``. ``medien`` nennt je
    ``datei`` eines Einschubs, wo sie liegt; alle anderen Bilder kommen aus ``bild_ordner``. ``lippen(wav,
    ab_s, dauer_s)`` gibt je Strecke mit grosser Figur einen Clip oder ``None``. ``ordner`` wird vorher geleert. Gibt
    die gemessene Dauer zurueck."""
    ziel.unlink(missing_ok=True)
    if ordner.exists():
        shutil.rmtree(ordner)
    (ordner / "schriften").mkdir(parents=True)
    if (erklaer or {}).get("figur_art") == "person":        # nach einem Absturz raeumt die Werkbank den Spiegel weg
        (ordner / video_rendern.PERSON_MARKE).touch()
    plan = video_slides.zeitplan(szene["bild"], gesprochen.saetze, gesprochen.dauer_s)
    shutil.copyfile(gesprochen.wav, ordner / "ton.wav")
    gesamt = marke_mit_skill(marke, aussehen)
    for name in video_slides.schrift_dateien(gesamt):
        shutil.copyfile(video_slides.SCHRIFTEN / name, ordner / "schriften" / name)
    logo = video_slides.logo_name(gesamt)
    if logo:
        shutil.copyfile(gesamt["logo"], ordner / logo)
    figur = video_slides.figur_von(erklaer)
    for name, quelle in figur.items():
        shutil.copyfile(quelle, ordner / name)
    mund_css = video_mund.keyframes(video_mund.wechsel(gesprochen.wav), gesprochen.dauer_s) if figur else ""
    for i, schritt in enumerate(plan, 1):
        medium = (medien or {}).get(schritt.felder.get("datei") or "")
        if medium is not None and schritt.vorlage in ("bildszene", "clipszene"):
            _medium_ablegen(schritt, i, medium, ordner, t)
        elif schritt.vorlage in video_bild.VORLAGEN_MIT_BILD:
            bild = video_bild.finden(schritt.felder.get("datei"), bild_ordner)
            if bild is None:
                raise RenderFehler(f"Das Bild in Schritt {i} gibt es nicht.")
            name = f"bild{i}{bild.suffix.lower()}"
            shutil.copyfile(bild, ordner / name)
            schritt.felder = {**schritt.felder, "bild_name": name}
    if plan[0].vorlage in video_slides.VOLLBILD_VORLAGEN:       # bei der Bildart clip wuerde daraus ein Titel
        szene = szene | {"bildart": "slide"}
    if lippen is not None:              # zuletzt: ein Lauf dauert Minuten, davor ist alles andere da
        erklaer = video_rendern._lippen_einsetzen(lippen, szene, plan, erklaer, gesprochen, ordner)
    html = _html(szene, plan, marke, gesprochen.dauer_s, aussehen, erklaer, mund_css)
    html = _wechsel_blenden(html, plan, szene, gesprochen.dauer_s)
    (ordner / "index.html").write_text(html, encoding="utf-8")

    # HyperFrames nimmt nur Seiten im Projektordner der Werkbank an, der Lauf liegt immer anderswo
    spiegel = video_rendern.WERKBANK / video_rendern.SPIEGEL_NAME.format(uuid.uuid4().hex)
    try:
        video_rendern._spiegeln(ordner, spiegel)
        t.rendern(spiegel / "index.html", spiegel / "roh.mp4")
        t.normalisieren(spiegel / "roh.mp4", ziel, spiegel / "ton.wav")
    finally:
        video_rendern._spiegel_entfernen(spiegel)
    if not ziel.is_file():
        raise RenderFehler("Der Clip ließ sich nicht normalisieren.")
    return _clip_messen(ziel, gesprochen, t)


def _clip_messen(ziel: Path, gesprochen: Gesprochen, t: Bauteile) -> float:
    """Die gemessene Dauer des Clips; passt sie nicht zum Ton, bleibt er nicht liegen."""
    dauer_s = t.pruefen(ziel)["dauer_s"]
    if abs(dauer_s - gesprochen.dauer_s) > DAUER_TOLERANZ_S:
        ziel.unlink()
        raise RenderFehler("Der Clip ist nicht so lang wie die gesprochene Szene.")
    return dauer_s


def _rahmen(stand: dict, zeile: dict, daten: dict, person: dict) -> dict:
    """Der Rahmen wie ``werkbank_arbeiter.erklaer_rahmen``, aber ohne Beschriftung der Figur (Wunsch des Betreibers).
    Gross ist sie in der ersten und letzten Szene und bei der Bildart ``avatar_gross``. ``person`` ersetzt die Figur
    der Vorgaben."""
    gliederung = stand["gliederung"]
    stufen = [stufe["name"] for stufe in gliederung["stufen"]]
    nummern = [szene["nr"] for szene in stand["szenen"]]
    return {"firma": an_wortgrenze(daten["firma"]), "titel": an_wortgrenze(gliederung["titel"]),
            "stufe": an_wortgrenze(zeile["stufe"]),
            "stufe_nr": stufen.index(zeile["stufe"]) + 1 if zeile["stufe"] in stufen else None, "stufen": len(stufen),
            "figur": daten["figur"], "figur_name": "",
            "figur_gross": zeile["nr"] in (min(nummern), max(nummern)) or zeile["bildart"] == "avatar_gross",
            **{name: person[name] for name in RAHMEN_FELDER if name in person}}


# --- Bildfilm ------------------------------------------------------------------------------------------------------


def _bildplan_pruefen(lauf: Lauf, zeile: dict, daten: dict) -> None:
    fehler = bildfilm.bildplan_fehler(zeile["text"] | {"nr": zeile["nr"]}, [bild["name"] for bild in daten["bestand"]],
                                      bestellen=kann_bestellen(lauf.daten))
    if fehler:
        raise RenderFehler(fehler[0])


def _offene_bildszenen(lauf: Lauf, daten: dict) -> list[dict]:
    """Die Zeilen mit Text und ohne Clip; gilt ein Bildplan nicht, haelt der Lauf an."""
    offen = [zeile for zeile in _nicht_angehalten(lauf)["szenen"]
             if zeile["text"] is not None and _clip_datei(lauf, zeile) is None]
    for zeile in offen:
        with _bauhalt(lauf, zeile["nr"]):
            _bildplan_pruefen(lauf, zeile, daten)
    return offen


def _einzutragen(lauf: Lauf, offen: list[dict], daten: dict) -> list[dict]:
    """Die Bilder des Bestands, je einmal, die noch nicht unversehrt im Lauf liegen: die dieser Szenen und die der
    Szenen, auf die sie sich beziehen, auch wenn jene schon gebaut sind. Ohne sie liesse sich die Aenderung an so einem
    Bild nicht bestellen."""
    bilder = {bild["name"]: bild for bild in daten["bestand"]}
    plaene = {zeile["nr"]: zeile["text"]["bildplan"] for zeile in lauf.stand()["szenen"] if zeile["text"] is not None}
    namen: dict[str, None] = {}
    for zeile in offen:
        nr = zeile["nr"]
        while nr in plaene:                 # ein Bezug zeigt immer auf eine fruehere Szene
            if (name := plaene[nr]["motiv"].get("bestand")) is not None:
                namen[name] = None
            nr = plaene[nr].get("bezug_auf_szene")
    return [bilder[name] for name in namen if bestand_datei(lauf, name) is None]


def _ton_uebernehmen(lauf: Lauf, zeile: dict, stimme: str) -> None:
    """Gab der Pruefer die Szene zurueck und ihr Sprechtext blieb, gilt der Ton der Runde davor weiter. Ist der
    abgeschnitten, haelt der Lauf wie bei jedem anderen, statt ihn zu uebernehmen oder neu zu bezahlen."""
    if zeile["runde"] == 0:
        return
    _, schluessel = _sprechweg(lauf, zeile["text"]["sprechtext"], stimme)
    if _ton_lesen(lauf, zeile, schluessel) is not None:
        return
    erste = zeile | {"runde": zeile["runde"] - 1}
    davor = _ton_lesen(lauf, erste, schluessel)
    if davor is None:
        return
    _ton_messen(davor, erste)
    ordner = _szenenordner(zeile)
    kopie = lauf.pfad(ordner, "stimme.wav")
    kopie.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(davor.wav, kopie)
    _ton_ablegen(lauf, ordner, schluessel, Gesprochen(davor.saetze, davor.engine, False, kopie, davor.dauer_s))


def _ganzer_ton(lauf: Lauf, zeile: dict, stimme: str, t: Bauteile) -> Gesprochen:
    """Wie ``_ton``, auch mit dem Ton der Runde davor, und gemessen."""
    _ton_uebernehmen(lauf, zeile, stimme)
    gesprochen = _ton(lauf, zeile, stimme, t)
    _ton_messen(gesprochen, zeile)
    return gesprochen


def _ton_messen(gesprochen: Gesprochen, zeile: dict) -> None:
    """``RenderFehler``, wenn die Datei kuerzer ist als der Ton: ``bildszene`` fuellt sie mit Stille auf, dem Clip saehe
    man es nicht an."""
    try:
        with wave.open(str(gesprochen.wav), "rb") as ton:       # gelesen, denn der Kopf nennt auch, was fehlt
            dauer_s = (len(ton.readframes(ton.getnframes()))
                       / (ton.getnchannels() * ton.getsampwidth() * ton.getframerate()))
    except (wave.Error, EOFError):
        dauer_s = 0.0
    if gesprochen.dauer_s - dauer_s > DAUER_TOLERANZ_S:
        raise RenderFehler(SATZ_TON_KURZ.format(ordner=_szenenordner(zeile)))


def ton_vorab(lauf: Lauf, t: Bauteile) -> None:
    """Spricht im Bildfilm jede Szene mit Text und ohne Clip, bevor ein Bild geholt oder gebaut wird; abgelegter Ton
    bleibt. Bildplaene und Bilder prueft es vor dem ersten Satz: Was daran fehlt, soll keinen Ton kosten. Geht es
    nicht, wie ``szene_bauen``."""
    if lauf.daten.machart != "bild":
        return
    with _bauplatz(lauf, t):
        daten = vorgaben(lauf)
        offen = _offene_bildszenen(lauf, daten)
        with _medienhalt(lauf, SATZ_BESTAND):
            for bild in _einzutragen(lauf, offen, daten):
                bestand.roh(bild)
        for zeile in offen:
            with _bauhalt(lauf, zeile["nr"]):
                _ganzer_ton(lauf, _zeile(_nicht_angehalten(lauf), zeile["nr"]), daten["stimme"], t)


def bestand_holen(lauf: Lauf, t: Bauteile) -> None:
    """Legt im Bildfilm die Bilder der offenen Szenen in den Lauf, die dort noch nicht unversehrt liegen. Fehlt eines
    oder ist es nicht mehr das vom Anfang, haelt der Lauf an, und der Satz nennt es."""
    if lauf.daten.machart != "bild":
        return
    with _bauplatz(lauf, t):
        daten = vorgaben(lauf)
        offen = _offene_bildszenen(lauf, daten)
        with _medienhalt(lauf, SATZ_BESTAND):
            for bild in _einzutragen(lauf, offen, daten):
                _eintragen(lauf, bild)


def bilder_holen(lauf: Lauf, t: Bauteile, *, mit_kosten: bool) -> None:
    """Beschafft im Bildfilm die Bilder zu den Motiven als Text. Vorher wird jede gebaute Szene wieder geoeffnet, die
    sich auf eine offene bezieht, auch ein Bildpaar aus dem Bestand: Ihr Clip zeigt noch das alte Bild der anderen.
    Ohne Vorlage haelt der Lauf, und auch, solange ein bestelltes Bild noch kommen oder eines noch bestellt werden
    kann, selbst wenn dieser Durchgang es nicht darf: Mit Ersatz gebaut, erschiene es nie. Das gilt auch fuer das
    verlorene Bild einer gebauten Szene, das ein offenes Bildpaar braucht; sie selbst bleibt gebaut. Fehlt ein Bild
    endgueltig, zeigt seine Szene einen Ersatz (``medien.szenenbild``)."""
    if lauf.daten.machart != "bild":
        return
    with _bauplatz(lauf, t):
        stand = _nicht_angehalten(lauf)
        gebaut = {zeile["nr"] for zeile in stand["szenen"] if zeile["clip"] is not None}
        for nr in gebaut.intersection(wieder_offen(stand)):
            _clip_setzen(lauf, nr, None)
        with _medienhalt(lauf, SATZ_MEDIEN):
            bilder_beschaffen(lauf, t.quellen, mit_kosten=mit_kosten)
            if satz := steht_aus(lauf) or noch_bestellbar(lauf):
                raise LaufFehler(satz)


def _eintragen(lauf: Lauf, bild: dict) -> None:
    name, inhalt = bild["name"], bestand.roh(bild)
    try:
        bestand_eintragen(lauf, name, inhalt)
    except LaufFehler as fehler:
        raise LaufFehler(f"Bild {name}: {fehler}") from fehler
    if bestand_datei(lauf, name) is None:
        raise LaufFehler(SATZ_BILD_FEHLT.format(name=name))


def _bild_der_szene(lauf: Lauf, nr: int) -> Szenenbild:
    """Ihr eigenes Bild, auch ein Ersatz; ohne Datei haelt der Lauf an."""
    return _mit_datei(lauf, nr, szenenbild(lauf, nr))


def _bild_der_bezugsszene(lauf: Lauf, nr: int) -> Szenenbild:
    """Wie ``_bild_der_szene``, nur haelt ein bestelltes Bild ohne Datei den Lauf nicht an: Nachgeladen hat es schon
    ``bilder_holen``, Fortsetzen aenderte also nichts mehr, und die Szene kann ihr eigenes zeigen."""
    bild = szenenbild(lauf, nr)
    return bild if bild.art == "ersatz" else _mit_datei(lauf, nr, bild)


def _mit_datei(lauf: Lauf, nr: int, bild: Szenenbild) -> Szenenbild:
    if bild.datei is not None:
        return bild
    if bild.art == "bestand":
        name = _zeile(lauf.stand(), nr)["text"]["bildplan"]["motiv"]["bestand"]
        raise _halten(lauf, "medien", SATZ_BILD_FEHLT.format(name=name))
    raise _halten(lauf, "medien", SATZ_SZENENBILD_FEHLT.format(nr=nr))


def _paar_planen(lauf: Lauf, bilder: Mapping[int, Szenenbild], paar: dict,
                 gesprochen: Gesprochen) -> tuple[bildpaar.Paarplan | None, dict]:
    """Der Plan des Bildpaars und sein Eintrag fuer ``PAARE_DATEI``; ohne Plan nennt der, warum. ``bilder`` sind erst
    das der Bezugsszene, dann das eigene, je unter ihrer Nummer."""
    eintrag = {"form": paar["form"], "gerechnet": False, "rueckfall": "", "deckung": None}
    for nr, bild in bilder.items():
        if bild.art == "ersatz":
            gebaut = gebaute_bilder(lauf).get(nr)           # nur die Bezugsszene: Die eigene ist noch offen
            if gebaut is not None and gebaut.art == "bestellt":
                return None, eintrag | {"rueckfall": SATZ_PAAR_WEG.format(nr=nr)}
            anfang = (SATZ_SZENENBILD_FEHLT if bild.datei is None else SATZ_PAAR_ERSATZ).format(nr=nr)
            return None, eintrag | {"rueckfall": f"{anfang} {bild.grund}".strip()}
    a, b = (lauf.pfad(bild.datei) for bild in bilder.values())
    if a == b or filecmp.cmp(a, b, shallow=False):
        return None, eintrag | {"rueckfall": SATZ_PAAR_GLEICH}
    felder = bildpaar.laden(a), bildpaar.laden(b)
    masse = bildpaar.deckung(*felder)
    eintrag["deckung"] = {"inhalt_anteil": round(masse.inhalt_anteil, 4), "aussen": round(masse.aussen, 2)}
    plan = bildpaar.planen(*felder, paar, bildfilm.paar_zeiten(paar, gesprochen.saetze, gesprochen.dauer_s),
                           masse)
    if isinstance(plan, str):
        return None, eintrag | {"rueckfall": plan}
    return plan, eintrag | {"gerechnet": True}


def _paar_merken(lauf: Lauf, nr: int, eintrag: dict | None) -> None:
    """Der Eintrag der Szene in ``PAARE_DATEI``; ``None`` nimmt einen frueheren weg. Die Datei ist nur fuer den Bericht
    da: Ist sie nicht zu lesen, faengt sie neu an, und ein Fehler haelt den Bau nicht auf."""
    try:
        try:
            alle = lauf.lesen_json(PAARE_DATEI) or {}
        except LaufFehler:
            lauf.protokoll("bildpaare_unlesbar", nr=nr)
            alle = {}
        if eintrag is None and str(nr) not in alle:
            return
        andere = {name: wert for name, wert in alle.items() if name != str(nr) and isinstance(wert, dict)}
        lauf.schreiben_json(PAARE_DATEI, andere if eintrag is None else andere | {str(nr): eintrag})
    except LaufFehler:
        lauf.protokoll("bildpaare_nicht_geschrieben", nr=nr)


def _bild_merken(lauf: Lauf, nr: int, vermerk: str, bild: Szenenbild) -> None:
    """Haelt fest, womit die Szene gebaut ist; ein Bild des Bestands nennt schon ihr Plan. Ein Fehler haelt den Bau
    nicht auf, dann gilt das Bestellbuch."""
    if bild.art == "bestand":
        return
    try:
        lauf.schreiben_json(vermerk, asdict(bild))
    except LaufFehler:
        lauf.protokoll("bild_nicht_vermerkt", nr=nr)


def _bild_bauen(lauf: Lauf, zeile: dict, t: Bauteile) -> dict:
    """Wie ``_bauen`` fuer eine Szene des Bildfilms: ihr Bild oder ihr Bildpaar, die Ebenen ihrer Einblendung und der
    Ton."""
    daten = vorgaben(lauf)
    _bildplan_pruefen(lauf, zeile, daten)
    nr, plan = zeile["nr"], zeile["text"]["bildplan"]
    bilder, bezug = {nr: _bild_der_szene(lauf, nr)}, plan["bezug_auf_szene"] if plan["bewegung"] == "bildpaar" else None
    if bezug is not None:
        bilder = {bezug: _bild_der_bezugsszene(lauf, bezug)} | bilder
    bild, gesprochen = lauf.pfad(bilder[nr].datei), _ganzer_ton(lauf, zeile, daten["stimme"], t)
    ordner = _szenenordner(zeile)
    bau, ziel, vermerk = lauf.pfad(ordner, "bau"), lauf.pfad(ordner, "clip.mp4"), f"{ordner}/{BILD_VERMERK}"
    ziel.unlink(missing_ok=True)
    lauf.pfad(vermerk).unlink(missing_ok=True)      # er gilt nur fuer den Clip, der eben ging
    shutil.rmtree(bau, ignore_errors=True)
    try:
        paarplan, eintrag = (None, None) if bezug is None else _paar_planen(lauf, bilder, plan["paar"], gesprochen)
        auftritte = bildfilm.auftritte(plan, gesprochen.saetze, gesprochen.dauer_s)
        darueber = ebenen(plan, bild, auftritte, bau)
        if paarplan is None:
            t.bildszene(bild, darueber, gesprochen.wav, gesprochen.dauer_s, ziel)
        else:
            if not warten(lauf, t):             # ffmpeg braucht dafuer rund 1 GB; seit dem Bauplatz verging Zeit
                raise _angehalten(lauf)
            _nicht_angehalten(lauf)
            bau.mkdir(parents=True, exist_ok=True)
            clip = bau / "paar.mp4"
            t.paarclip(lauf.pfad(bilder[bezug].datei), bild, paarplan, gesprochen.dauer_s, clip)
            t.paarszene(clip, darueber, gesprochen.wav, gesprochen.dauer_s, ziel)
        dauer_s = _clip_messen(ziel, gesprochen, t)
    except BaseException:                       # ffmpeg laesst eine halbe Datei liegen
        ziel.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(bau, ignore_errors=True)
    _paar_merken(lauf, nr, eintrag)
    _bild_merken(lauf, nr, vermerk, bilder[nr])
    return {"datei": f"{ordner}/clip.mp4", "dauer_s": dauer_s, "engine": gesprochen.engine, "stimme": daten["stimme"]}


# --- Szenen --------------------------------------------------------------------------------------------------------


def _zeile(stand: dict, nr: int) -> dict:
    zeile = next((szene for szene in stand["szenen"] if szene["nr"] == nr), None)
    if zeile is None:
        raise LaufFehler(f"Szene {nr} gibt es in diesem Lauf nicht.")
    if zeile["text"] is None:
        raise LaufFehler(f"Szene {nr} hat noch keinen Text.")
    return zeile


def _clip_setzen(lauf: Lauf, nr: int, clip: dict | None) -> None:
    lauf.aendern(lambda stand: _zeile(stand, nr).update(clip=clip))


def _clip_datei(lauf: Lauf, zeile: dict) -> Path | None:
    """Der Clip der Szene. Steht er im Stand, aber die Datei fehlt, gilt die Szene wieder als nicht gebaut."""
    if zeile["clip"] is None:
        return None
    datei = lauf.pfad(zeile["clip"]["datei"])
    if datei.is_file():
        return datei
    _clip_setzen(lauf, zeile["nr"], None)
    return None


def _szene_pruefen(szene: dict, daten: dict) -> None:
    """Alles, was sich ohne Ton pruefen laesst, bevor er etwas kostet. Liest Code-Folien frisch aus ihrer Datei."""
    schritte = szene["bild"]["schritte"]
    if any(schritt["vorlage"] in video_bild.VORLAGEN_MIT_CLIP for schritt in schritte):
        raise RenderFehler("Clip-Folien kann dieser Weg nicht bauen.")
    if video_code.aufloesen(szene, erlaubte_ordner(daten["code_ordner"])):
        raise RenderFehler("Der Code einer Folie ist nicht lesbar oder nicht erlaubt.")
    if video_bild.aufloesen(szene, erlaubte_ordner(daten["bild_ordner"])):
        raise RenderFehler("Ein Bild einer Folie fehlt oder ist nicht erlaubt.")
    fehler = video_slides.bild_pruefen(szene["bild"], len(saetze(szene["sprechtext"])))
    if fehler:
        raise RenderFehler(f"Der Bildplan der Szene ist ungültig: {fehler[0]}")


def _person(lauf: Lauf, t: Bauteile) -> dict:
    """Die Person der Marke. Ein Bildfilm zeigt keine Figur und fragt nicht nach ihr: Ihre fehlende Freigabe haelt nur
    einen Film an, in dem sie vorkommt."""
    if lauf.daten.machart == "bild":
        return {}
    try:
        return person_des_laufs(lauf, t.personen)
    except LaufFehler as fehler:
        raise _halten(lauf, "figur", str(fehler)) from None


def _bauen(lauf: Lauf, stand: dict, zeile: dict, t: Bauteile) -> dict:
    """Ton und Clip einer Szene; gibt den Eintrag ``clip`` fuer den Stand zurueck."""
    if lauf.daten.machart == "bild":
        return _bild_bauen(lauf, zeile, t)
    daten, aussehen = vorgaben(lauf), aussehen_des_laufs(lauf)
    szene = copy.deepcopy(zeile["text"]) | {"nr": zeile["nr"], "variante": 0}
    _szene_pruefen(szene, daten)
    person = _person(lauf, t)
    mit_lippen = bool(person) and lauf.daten.stimme != "stumm"
    gesprochen = _ton(lauf, zeile, daten["stimme"], t, mit_lippen=mit_lippen)
    lippen = t.personen.laeufe(person) if mit_lippen else None
    ordner = _szenenordner(zeile)
    bau = lauf.pfad(ordner, "bau")
    einschuebe = zeile["text"].get("mischung") or [] if lauf.daten.mischung else []
    medien = fertige(lauf) if einschuebe else {}
    try:
        while True:
            bild = mischen(szene["bild"], einschuebe, medien)
            if einschuebe and video_slides.bild_pruefen(bild, len(saetze(szene["sprechtext"]))):
                lauf.protokoll("mischung_ungueltig", nr=zeile["nr"])    # lieber nur die Folien als ein Halt
                einschuebe = []
                continue
            try:
                dauer_s = _clip(szene | {"bild": bild}, gesprochen, daten["marke"] or {}, bau,
                                lauf.pfad(ordner, "clip.mp4"), t, aussehen=aussehen,
                                erklaer=_rahmen(stand, zeile, daten, person),
                                bild_ordner=erlaubte_ordner(daten["bild_ordner"]),
                                medien={datei: lauf.pfad(datei) for _, datei in medien.values()},
                                lippen=None if lippen is None else lippen.clip)
                break
            except _MediumFehlt as fehlt:       # noch einmal mit dem Startbild statt des Clips, sonst mit der Folie
                medien = _ohne(lauf, medien, fehlt.datei)
                lauf.protokoll("medium_fehlt", nr=zeile["nr"], datei=fehlt.datei, ausnahme=fehlt.typ)
    finally:
        if person:                              # ihre Bilder bleiben auch nach einem Fehler nicht liegen
            shutil.rmtree(bau, ignore_errors=True)
        if lippen is not None and lippen.eingestellt:
            pause_merken(lauf, t.jetzt())
    shutil.rmtree(bau, ignore_errors=True)
    clip = {"datei": f"{ordner}/clip.mp4", "dauer_s": dauer_s, "engine": gesprochen.engine, "stimme": daten["stimme"]}
    if lauf.daten.mischung:
        clip["bild"] = mischen(zeile["text"]["bild"], einschuebe, medien)       # ohne die Zeilen der Code-Folien
    if lippen is not None and (lippen.ausfaelle or lippen.gekappt):
        clip["lippen"] = [name for name in LIPPEN_SAETZE if getattr(lippen, name)]
        lauf.protokoll("lippen", nr=zeile["nr"], ausfaelle=lippen.ausfaelle, gekappt=lippen.gekappt)
    return clip


def _ohne(lauf: Lauf, medien: dict[str, tuple[str, str]], datei: str) -> dict[str, tuple[str, str]]:
    """``medien`` ohne diese Datei; an die Stelle eines Clips tritt sein Startbild, wenn es noch da ist."""
    neu = {}
    for motiv, (vorlage, wo) in medien.items():
        ersatz = startbild(lauf, motiv) if wo == datei and vorlage == "clipszene" else None
        if wo != datei:
            neu[motiv] = (vorlage, wo)
        elif ersatz is not None:
            neu[motiv] = ("bildszene", ersatz)
    return neu


def _bausatz(lauf: Lauf, nr: int, fehler: Exception) -> str:
    """Der Satz zu einem Fehler beim Bauen. Der Text fremder Ausnahmen kommt nirgends hin, nur ihr Typ ins Protokoll."""
    if isinstance(fehler, LaufFehler):
        return str(fehler)
    if isinstance(fehler, SkillFehler) and fehler.fehler:
        return f"Szene {nr}: {fehler.fehler[0]}"
    if isinstance(fehler, (RenderFehler, StimmeFehler)) and " " in fehler.grund:      # sonst nur ein Typname
        return f"Szene {nr}: {fehler.grund}"
    lauf.protokoll("baufehler", nr=nr, ausnahme=type(fehler).__name__)
    return f"Szene {nr} ließ sich nicht bauen."


def _gebaut(nr: int, clip: dict) -> dict:
    return {"nr": nr, "dauer_s": clip["dauer_s"], "engine": clip["engine"]}


def szene_bauen(lauf: Lauf, nr: int, t: Bauteile) -> dict:
    """Baut die Szene, wenn sie noch keinen Clip hat: ``{"nr", "dauer_s", "engine"}``. Geht es nicht, haelt der Lauf
    an, und es kommt ``Angehalten``, ebenso, wenn er es schon ist."""
    zeile = _zeile(_nicht_angehalten(lauf), nr)
    if _clip_datei(lauf, zeile) is not None:
        return _gebaut(nr, zeile["clip"])
    with _bauplatz(lauf, t):
        stand = _nicht_angehalten(lauf)         # das Warten kann dauern, inzwischen kann sich beides geaendert haben
        zeile = _zeile(stand, nr)
        if _clip_datei(lauf, zeile) is not None:
            return _gebaut(nr, zeile["clip"])
        with _bauhalt(lauf, nr):
            clip = _bauen(lauf, stand, zeile, t)
        _clip_setzen(lauf, nr, clip)
        lauf.protokoll("szene_gebaut", nr=nr, runde=zeile["runde"], dauer_s=clip["dauer_s"], engine=clip["engine"])
    return _gebaut(nr, clip)


def alle_bauen(lauf: Lauf, t: Bauteile) -> None:
    """Baut der Reihe nach alle Szenen mit Text und ohne Clip; haelt der Lauf an, ist Schluss."""
    for szene in lauf.stand()["szenen"]:
        if szene["text"] is None:
            continue
        try:
            szene_bauen(lauf, szene["nr"], t)
        except Angehalten:
            return


def gebauter_plan(zeile: dict) -> dict:
    """Der Bildplan, nach dem der Clip der Szene gebaut ist; ohne Mischung der ihrer Folien."""
    return zeile["clip"].get("bild") or zeile["text"]["bild"]


def gezeigt(zeile: dict, einschub: dict) -> str | None:
    """Die Vorlage, mit der das Video diesen Einschub zeigt; ``None``, wenn dort die Folie laeuft."""
    for schritt in gebauter_plan(zeile)["schritte"]:
        ist_einschub = (schritt["vorlage"] == "avatar" if einschub["art"] == "figur"
                        else str(schritt.get("datei")).startswith(f"{MEDIEN_ORDNER}/"))
        if schritt["ab_satz"] == einschub["ab_satz"] and ist_einschub:
            return schritt["vorlage"]
    return None


def standbilder(lauf: Lauf, nr: int, t: Bauteile) -> list[Path]:
    """Je Bildschritt ein Bild kurz vor seinem Ende, wenn alles da steht; bei mehr als drei Schritten der erste, der
    mittlere und der letzte."""
    zeile = _zeile(lauf.stand(), nr)
    clip = _clip_datei(lauf, zeile)
    ordner = _szenenordner(zeile)
    gesprochen = None if clip is None else _ton_lesen(lauf, zeile)
    if clip is None or gesprochen is None:
        raise LaufFehler(f"Szene {nr} ist noch nicht gebaut.")
    plan = video_slides.zeitplan(gebauter_plan(zeile), gesprochen.saetze, gesprochen.dauer_s)
    if len(plan) > STANDBILDER_MAX:
        plan = [plan[0], plan[len(plan) // 2], plan[-1]]
    bilder = []
    for i, schritt in enumerate(plan, 1):
        ende = min(schritt.start_s + schritt.dauer_s, zeile["clip"]["dauer_s"])
        bild = lauf.pfad(ordner, f"standbild{i}.png")
        try:
            t.standbild(clip, max(schritt.start_s, ende - VOR_ENDE_S), bild)
        except RenderFehler as fehler:
            raise LaufFehler(f"Szene {nr}: {fehler.grund}") from None
        bilder.append(bild)
    return bilder


# --- Zusammenfuegen ------------------------------------------------------------------------------------------------


def _verbinden(lauf: Lauf, clips: list[Path], ziel: Path, soll_s: float, t: Bauteile) -> float:
    """Verbindet die Clips und gibt die gemessene Dauer zurueck. Scheitert etwas, bleibt kein Video liegen."""
    stumm = lauf.daten.stimme == "stumm"
    try:
        t.zusammenfuegen(clips, ziel, None if stumm else video_zusammen.musik_datei(lauf.daten.mandant), stumm)
        dauer_s = t.pruefen(ziel)["dauer_s"]
        if abs(dauer_s - soll_s) > DAUER_TOLERANZ_S * len(clips):
            raise RenderFehler("Es ist nicht so lang wie seine Szenen zusammen.")
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise
    return dauer_s


def _karten_text(text: str) -> str:
    """Einzeilig. Formatzeichen wie das weiche Trennzeichen stehen mitten im Wort und fallen weg, andere Steuerzeichen
    und Umbrueche werden ein Leerzeichen."""
    arten = ((z, unicodedata.category(z)) for z in text)
    return " ".join("".join(" " if art in _STEUERZEICHEN else z for z, art in arten if art != "Cf").split())


def _erster_satz(text: str) -> str:
    """``text`` bis zum ersten Punkt, nach dem ein Leerzeichen und ein Grossbuchstabe stehen, ohne ihn; gibt es keinen,
    ganz. Eine Abkuerzung und eine Ordnungszahl beenden keinen Satz; bei „e. V.“ gehoert der Punkt zum Namen."""
    for ende in re.finditer(r"\. ", text):
        davor = text[:ende.start()]
        if not text[ende.end()].isupper():
            continue
        if re.search(r"\be\. ?V$", davor):
            return f"{davor}."
        wort = davor.rpartition(" ")[2].lstrip("(„\"").lower()
        if wort in KARTE_RECHTSFORMEN or (len(wort) > 3 and "." not in wort
                                          and not wort.endswith(KARTE_ABKUERZUNGEN)):
            return davor
    return text


def _kuerzen(text: str, passt: Callable[[str], bool]) -> str:
    """So viele ganze Woerter, wie passen, und ein Auslassungszeichen. Nur wenn schon das erste allein zu lang ist, geht
    der Schnitt mitten hinein: Sonst bliebe nichts uebrig."""
    if passt(text):
        return text
    woerter = text.split()
    am_wort = [" ".join(woerter[:n]).rstrip(" ,;:.&(/–-") + "…" for n in range(1, len(woerter))]
    im_wort = [woerter[0][:n] + "…" for n in range(1, len(woerter[0]))]
    for fassungen in (am_wort, im_wort):            # jede laenger als die davor: Was nicht passt, steht hinten
        passend = bisect_left(fassungen, True, key=lambda fassung: not passt(fassung))
        if passend:
            return fassungen[passend - 1]
    return "…"


def _karten_eintrag(quelle: Mapping[str, Any]) -> str:
    """Herausgeber, Jahr und Titel in hoechstens zwei Zeilen. Reicht das nicht, bekommt der Herausgeber mit dem Jahr nur
    die erste, damit er den Titel nicht verdraengt."""
    herausgeber, titel = _erster_satz(_karten_text(quelle["herausgeber"])), _karten_text(quelle["titel"])

    def kopf(name: str) -> str:
        return f"{name} ({quelle['jahr']}):"

    def passt(name: str, dahinter: str) -> bool:
        return len(karten_umbruch(f"{kopf(name)} {dahinter}")) <= KARTE_EINTRAG_ZEILEN

    if not passt(herausgeber, titel):
        herausgeber = _kuerzen(herausgeber, lambda name: len(karten_umbruch(kopf(name))) == 1)
        titel = _kuerzen(titel, lambda gekuerzt: passt(herausgeber, gekuerzt))
    return "\n".join(karten_umbruch(f"{kopf(herausgeber)} {titel}"))


def karten_zeilen(quellen: Sequence[Mapping[str, Any]]) -> list[str]:
    """Die Eintraege der Quellenkarte, je Quelle einer mit hoechstens einem Umbruch. ``quellen`` sind die Koepfe der
    Fachquellen (``titel``, ``herausgeber``, ``jahr``); sind es zu viele, nennt der letzte Eintrag, wie viele fehlen."""
    if len(quellen) <= KARTE_EINTRAEGE_MAX:
        return [_karten_eintrag(quelle) for quelle in quellen]
    einzeln = KARTE_EINTRAEGE_MAX - 1
    return [*map(_karten_eintrag, quellen[:einzeln]), f"und {len(quellen) - einzeln} weitere, siehe Quellenblatt"]


def _mit_aufdruck(lauf: Lauf, clips: list[Path], ziel: Path, soll_s: float, quellen: Sequence[Mapping[str, Any]],
                  t: Bauteile) -> float:
    """Wie ``_verbinden``, dazu Quellenkarte und Aufdruck. Unter ``ziel`` liegt nie ein Film ohne Aufdruck, auch keiner
    von einem frueheren Start, und nach einem Fehler gar keiner."""
    zwischen, karte = lauf.pfad(ZWISCHEN), lauf.pfad(KARTE)
    try:
        with contextlib.ExitStack() as danach:          # raeumt jede der beiden weg, auch wenn es bei einer scheitert
            danach.callback(zwischen.unlink, missing_ok=True)
            danach.callback(karte.unlink, missing_ok=True)
            ziel.unlink(missing_ok=True)
            film_s = _verbinden(lauf, clips, zwischen, soll_s, t)
            t.karte(karten_zeilen(quellen), karte)
            t.abschliessen(zwischen, karte, ziel)
            dauer_s = t.pruefen(ziel)["dauer_s"]
            # Gemessen am verbundenen Film: Der Spielraum aller Szenen zusammen waere laenger als die Karte
            if abs(dauer_s - film_s - KARTE_S) > DAUER_TOLERANZ_S:
                raise RenderFehler("Mit der Quellenkarte stimmt seine Länge nicht.")
    except BaseException:                               # ffmpeg laesst eine halbe Datei liegen
        ziel.unlink(missing_ok=True)
        raise
    return dauer_s


def _stimmen_hinweise(szenen: list[dict]) -> list[str]:
    """Ein Satz, wenn nicht alle Clips dieselbe Engine haben: Das hoert man im fertigen Video."""
    je_engine = Counter(szene["clip"]["engine"] for szene in szenen).most_common()
    if len(je_engine) < 2:
        return []
    teile = [f"{zahl} {'Szene' if zahl == 1 else 'Szenen'} mit {ENGINE_NAMEN.get(engine, engine)}"
             for engine, zahl in je_engine]
    return [f"Nicht alle Szenen haben dieselbe Stimme: {', '.join(teile)}."]


def _lippen_hinweise(szenen: list[dict]) -> list[str]:
    """Je Grund ein Satz, wenn die Person in einer Szene stillsteht, wo sie sprechen sollte."""
    gruende = {grund for szene in szenen for grund in szene["clip"].get("lippen", [])}
    return [satz for grund, satz in LIPPEN_SAETZE.items() if grund in gruende]


def video_zusammenfuegen(lauf: Lauf, t: Bauteile) -> dict:
    """Verbindet die Clips aller Szenen zum Video, wenn das der naechste Schritt ist, und legt ``video.json`` ab
    (Datei, Dauer, ``probe``, der Kopf fuer die Veroeffentlichung und ``hinweise``). Aus Fachquellen kommen Aufdruck und
    Quellenkarte dazu, ``dauer_s`` zaehlt die Karte mit, und ``karte_s`` und ``aufdruck`` nennen beides. Geht es nicht,
    wie ``szene_bauen``."""
    _nicht_angehalten(lauf)
    if lauf.schritt() != ZUSAMMENFUEGEN:
        raise LaufFehler("Das Video ist entweder schon fertig, oder es fehlen noch Szenen oder ihre Prüfung.")
    with _bauplatz(lauf, t):
        stand, daten = _nicht_angehalten(lauf), vorgaben(lauf)
        clips = [(szene, _clip_datei(lauf, szene)) for szene in stand["szenen"]]
        fehlt = [szene["nr"] for szene, clip in clips if clip is None]
        if fehlt:
            raise _halten(lauf, "bau", f"Der Clip von Szene {fehlt[0]} fehlt. Beim Fortsetzen wird er neu gebaut.")
        _person(lauf, t)                        # sie kann ihre Freigabe seit der letzten Szene verloren haben
        dauern = [{"dauer_s": szene["clip"]["dauer_s"]} for szene in stand["szenen"]]
        name = "probe-video.mp4" if daten["probe"] else "video.mp4"
        dateien, soll_s = [clip for _, clip in clips if clip is not None], sum(szene["dauer_s"] for szene in dauern)
        try:
            if lauf.daten.fachquellen:
                dauer_s = _mit_aufdruck(lauf, dateien, lauf.pfad(name), soll_s,
                                        [quelle["kopf"] for quelle in daten["fachquellen"]], t)
            else:
                dauer_s = _verbinden(lauf, dateien, lauf.pfad(name), soll_s, t)
        except (ZusammenFehler, RenderFehler) as fehler:
            raise _halten(lauf, "bau", f"{video_zusammen.SATZ_VIDEO} {fehler.grund}") from None
        except Exception as fehler:  # noqa: BLE001
            lauf.protokoll("baufehler", ausnahme=type(fehler).__name__)
            raise _halten(lauf, "bau", video_zusammen.SATZ_VIDEO) from None
        video = {"datei": name, "dauer_s": dauer_s, "probe": daten["probe"]}
        if lauf.daten.fachquellen:
            video |= {"karte_s": KARTE_S, "aufdruck": AUFDRUCK}
        ergebnis = video | video_texte.kopf(stand["gliederung"], dauern) | {
            "hinweise": _stimmen_hinweise(stand["szenen"]) + _lippen_hinweise(stand["szenen"])}
        lauf.schreiben_json("video.json", ergebnis)
        lauf.aendern(lambda stand: stand.update(video=video))
        lauf.protokoll("video_fertig", **video)
    return ergebnis

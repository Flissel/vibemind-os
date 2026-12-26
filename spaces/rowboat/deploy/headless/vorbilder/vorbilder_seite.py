"""Seite der Vorbilder-Suche: aus Funden und Stand der Suche wird der Text von ``<marke>.md``.

Reine Funktionen, keine Ein-/Ausgabe und keine Uhr. Fristen und Hoechstzahl sind Sache der Ablage; hier fehlt nur, was
weder vorgeschlagen noch ausgewaehlt noch uebernommen ist.

Titel, Kanalnamen, Suchsaetze und Begruendungen sind fremder Text. Er laeuft immer durch ``titel_sicher`` und steht nie
am Anfang einer Zeile: Wer die Seite im Editor aendert, speichert sie ohne die Entwertung, und ein Codezaun am
Zeilenanfang (etwa als Kanalname) waere dann ein Auftrag an einen Agenten.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from vorbilder_ablage import AUSGEWAEHLT, ERKLAERVIDEO, REEL, UEBERNOMMEN, VORGESCHLAGEN, VORSATZ_ERKLAER, Fund
from vorbilder_themen import SAETZE_MAX, SATZ_MAX
from vorbilder_youtube import Video

BERLIN = ZoneInfo("Europe/Berlin")
SATZ_SCHADEN = "Achtung: Die Datenablage ist beschädigt. Die Suche steht, bis jemand sie wiederherstellt."
FENSTER = timedelta(minutes=20)
FENSTER_ENDEN = (time(6, 20, tzinfo=UTC), time(16, 20, tzinfo=UTC))
KLASSEN = {REEL: "Kurzvideo", ERKLAERVIDEO: "Erklärvideo"}

_VERBINDER = "\u200c\u200d"          # halten Schriftzeichen und Bildzeichen zusammen, anders als die uebrigen aus Cf
_WEG = ("Cc", "Cf", "Cs", "Co")      # nicht Cn: Darunter fallen Bildzeichen, die neuer sind als dieses Python
_ENTWERTEN = re.compile(r"[\\`*_~#|>&()\[\]{}]")
_ZEILENANFANG = re.compile(r"^(\d+(?=\.)|(?=[-+=]))")
_DOPPELKLAMMER = re.compile(r"\\\[(?=\\\[)")
_AUSLOESER = re.compile(r"@(rowboat)", re.IGNORECASE)        # Rowboat-Agenten reagieren auf @rowboat
_UEBERSCHRIFT = re.compile(rb"^(?:\xef\xbb\xbf)?# Vorbilder[ \t]*(?=\r?$)", re.M)
_SCHADEN = re.compile(rb"^" + re.escape(SATZ_SCHADEN.encode()) + rb"\r?$", re.M)


@dataclass(frozen=True)
class Stand:
    letzte_suche: datetime | None
    neue: int
    saetze: list[tuple[str, int]]    # Suchsatz und Zahl seiner passenden Treffer beim letzten Lauf; die zweite Klasse
                                     # mit VORSATZ_ERKLAER vor dem Satz
    ausgelassen: list[str]
    grund: str | None                # fester Satz des Dienstes zur letzten Suche, kein fremder Text
    offen: int                       # noch nicht beurteilte Funde
    warnung_seit: datetime | None    # gesetzt, wenn zu lange keine Suche zu Ende ging
    verschwunden: list[tuple[int, datetime]] = field(default_factory=list)      # Auswahlen ohne Video, Nummer und wann


def seite_bauen(funde: list[Fund], stand: Stand, jetzt: datetime) -> str:
    """Ausgewaehlte beider Klassen zusammen; vorgeschlagene Erklaervideos unter eigener Ueberschrift, nur wenn es welche
    gibt. Die Nummern bleiben eine Folge je Marke."""
    ausgewaehlte = _neueste_zuerst(funde, AUSGEWAEHLT, UEBERNOMMEN)
    vorschlaege = _neueste_zuerst(funde, VORGESCHLAGEN)
    kurz = [f for f in vorschlaege if f.format != ERKLAERVIDEO]
    erklaer = [f for f in vorschlaege if f.format == ERKLAERVIDEO]
    absaetze = ["# Vorbilder", *_hinweise(stand, mit_grund=bool(vorschlaege)), _kopf(stand, jetzt),
                *_verschwundene(stand)]
    if ausgewaehlte:
        absaetze += ["## Ausgewählt", *(_eintrag(f) for f in ausgewaehlte)]
    leer = "Zurzeit keine Kurzvideos." if erklaer else _leer(stand)
    absaetze += ["## Vorschläge", *([_eintrag(f) for f in kurz] or [leer])]
    if erklaer:
        absaetze += ["## Vorschläge: Erklärvideos", *(_eintrag(f) for f in erklaer)]
    return "\n\n".join([*absaetze, *_suchsaetze(stand)]) + "\n"


def mit_schaden(seite: bytes) -> bytes:
    """Vorhandene Seite mit ``SATZ_SCHADEN`` unter der Ueberschrift, sonst unveraendert; steht er schon da, bleibt sie.

    Es zaehlt nur eine ganze Zeile: Ein fremder Titel mit demselben Wortlaut haelt den Hinweis nicht auf.
    """
    if _SCHADEN.search(seite):
        return seite
    kopf = _UEBERSCHRIFT.search(seite)
    if kopf:
        vorn, rest = seite[:kopf.end()], seite[kopf.end():]
    else:
        vorn, rest = b"# Vorbilder", b"\n\n" + seite if seite else b"\n"
    return vorn + b"\n\n" + SATZ_SCHADEN.encode() + rest


def einzeilig(text: str) -> str:
    """Fremder Text als eine Zeile, ohne Steuer- und Richtungszeichen, halbe Zeichen und solche ohne Bedeutung."""
    text = "".join(" " if z.isspace() else z for z in text
                   if z.isspace() or z in _VERBINDER or unicodedata.category(z) not in _WEG)
    return " ".join(text.split())


def titel_sicher(titel: str) -> str:
    r"""Fremder Text als eine Zeile, die im Editor genau so zu lesen ist und nichts ausloest.

    Was ``einzeilig`` streicht, faellt weg; an halben Zeichen (einzelnen Surrogaten) scheiterte das Schreiben der
    Datei. Markdown-Zeichen bekommen ein ``\``.
    ``<`` wird ``&lt;``, weil der Editor HTML ausfuehrt. Zwischen zwei ``[`` kommt ein leerer Kommentar: Notizverweise
    ersetzt der Editor erst nach dem Aufloesen der ``\``, sonst wuerde aus ``[[Name]]`` trotzdem einer. ``@rowboat``
    bekommt ein Leerzeichen, wie in den Notizen aus ``geschaeftsdaten``.
    """
    text = _ENTWERTEN.sub(r"\\\g<0>", _AUSLOESER.sub(r"@ \1", einzeilig(titel))).replace("<", "&lt;")
    return _DOPPELKLAMMER.sub(r"\\[<!---->", _ZEILENANFANG.sub(r"\1\\", text))


def adresse(kennung: str) -> str:
    return f"https://www.youtube.com/watch?v={quote(kennung, safe='', errors='replace')}"


def warnung(seit: datetime) -> str:
    return f"Achtung: seit {tag_und_zeit(seit)} keine Suche abgeschlossen."


def warum_leer(stand: Stand) -> str:
    """Ein Satz fuer die leere Liste im Chat, wenn ``stand.grund`` keinen nennt; die Seite sagt es in Kopf und Liste."""
    if stand.letzte_suche is None:
        return "Noch keine Suche gelaufen."
    return _wartende(stand) if stand.offen else _leer(stand)


def tag_und_zeit(zeit: datetime) -> str:
    return f"{_berlin(zeit):%d.%m., %H:%M}"


def ab_uhrzeit(zeit: datetime) -> str:
    """Uhrzeit, auf die volle Minute aufgerundet: Was "ab" dann gilt, gilt auch wirklich schon."""
    return f"{_berlin(zeit + timedelta(minutes=1, microseconds=-1)):%H:%M}"


def menge(zahl: int, eins: str, viele: str) -> str:
    return f"{zahl:,}".replace(",", ".") + f" {eins if zahl == 1 else viele}"


# --- Abschnitte -----------------------------------------------------------------------------------------------

def _hinweise(stand: Stand, mit_grund: bool) -> list[str]:
    """Hoechstens ein Absatz ueber dem Kopf; ohne Vorschlaege steht der Grund stattdessen an deren Stelle."""
    zeilen = []
    if stand.warnung_seit:
        zeilen.append(warnung(stand.warnung_seit))
    if stand.grund and mit_grund:
        zeilen.append(titel_sicher(stand.grund))
    return ["\n".join(zeilen)] if zeilen else []


def _kopf(stand: Stand, jetzt: datetime) -> str:
    naechste = f"nächste bis {tag_und_zeit(_naechstes_ende(stand.letzte_suche, jetzt))}"
    if stand.letzte_suche is None:
        suche = ["Noch keine Suche gelaufen", naechste]
    else:
        zweite = sum(satz.startswith(VORSATZ_ERKLAER) for satz, _ in stand.saetze)
        durchsucht = f"{menge(len(stand.saetze) - zweite, 'Thema', 'Themen')} durchsucht"
        if zweite:                                   # die zweite Klasse sucht nur Saetze, die es auch kurz gibt
            durchsucht += f", {zweite} davon auch nach Erklärvideos"
        suche = [f"Letzte Suche: {_berlin(stand.letzte_suche):%d.%m.%Y, %H:%M}",
                 menge(stand.neue, "neuer Fund", "neue Funde"), durchsucht, naechste]
    zeilen = ["Wird automatisch geschrieben, eigene Notizen hier gehen verloren.", " · ".join(suche)]
    if stand.offen:
        zeilen.append(_wartende(stand))
    return "\n".join([*zeilen, "Auswählen: im Chat „Nimm Nummer 12 als Vorbild“."])


def _verschwundene(stand: Stand) -> list[str]:
    zeilen = [f"Nummer {nummer} gibt es bei YouTube nicht mehr. Die Auswahl ist deshalb entfernt ({_tag(wann)})."
              for nummer, wann in stand.verschwunden]
    return ["\n".join(zeilen)] if zeilen else []


def _eintrag(fund: Fund) -> str:
    v = fund.video
    absaetze = [f"## Nr. {fund.nummer} · {titel_sicher(v.titel) or 'ohne Titel'}"]
    auswahl = [f"{was} am {_tag(_zeit(wann))}" for was, wann in
               (("ausgewählt", fund.ausgewaehlt_am), ("übernommen", fund.uebernommen_am)) if wann]
    if auswahl:
        absaetze.append(" · ".join(auswahl))
    zahlen = " · ".join([_zahl(v.aufrufe, "Aufruf", "Aufrufe"), _zahl(v.likes, "Like", "Likes"),
                         _zahl(v.kommentare, "Kommentar", "Kommentare"),
                         _zahl(v.abos, "Abonnent", "Abonnenten", davor="Kanal ")])
    absaetze += [_ansehen(v), "\n".join([
        f"Kanal: {titel_sicher(v.kanal) or 'unbekannt'} · {menge(v.sekunden, 'Sekunde', 'Sekunden')}"
        f" · veröffentlicht am {_tag(_zeit(v.veroeffentlicht))}",
        f"Von YouTube, Stand {tag_und_zeit(_zeit(fund.abgerufen_am))}: {zahlen}",
        "Einschätzung von VibeMind (nach Titel und Beschreibung, Video nicht gesehen): " + titel_sicher(fund.grund),
        f"Thema: {titel_sicher(fund.thema)}",
        f"Klasse: {KLASSEN[fund.format]} · Länge {v.sekunden // 60}:{v.sekunden % 60:02d}"])]
    return "\n\n".join(absaetze)


def _ansehen(v: Video) -> str:
    """Einbettungsblock nach ``EmbedBlockSchema`` (packages/shared/src/blocks.ts), sonst ein Verweis."""
    if not v.einbettbar:
        return f"[Video bei YouTube ansehen]({adresse(v.id)})"
    return f"```embed\n{json.dumps({'provider': 'youtube', 'url': adresse(v.id)})}\n```"


def _wartende(stand: Stand) -> str:
    return f"{menge(stand.offen, 'Fund wartet', 'Funde warten')} noch auf Beurteilung."


def _leer(stand: Stand) -> str:
    if stand.grund:
        return titel_sicher(stand.grund)
    if stand.letzte_suche is None or stand.neue or stand.offen:
        return "Zurzeit keine Vorschläge."
    return "Nichts gefunden, das die Grenzen erfüllt."


def _suchsaetze(stand: Stand) -> list[str]:
    absaetze = []
    if stand.saetze:
        absaetze.append("\n".join(["| Suchsatz | Passende Treffer beim letzten Lauf |", "| --- | --- |",
                                   *(f"| {_satz_der_tabelle(satz)} | {zahl} |" for satz, zahl in stand.saetze)]))
    if stand.ausgelassen:
        absaetze += [f"Ausgelassen (höchstens {SAETZE_MAX} Suchsätze mit je {SATZ_MAX} Zeichen):",
                     "\n".join(f"- {titel_sicher(satz)}" for satz in stand.ausgelassen)]
    return ["## Suchsätze", *absaetze] if absaetze else []


# --- Hilfen ---------------------------------------------------------------------------------------------------

def _satz_der_tabelle(satz: str) -> str:
    if satz.startswith(VORSATZ_ERKLAER):
        return f"{titel_sicher(satz.removeprefix(VORSATZ_ERKLAER))} (Erklärvideo)"
    return titel_sicher(satz)


def _neueste_zuerst(funde: list[Fund], *staende: str) -> list[Fund]:
    return sorted((f for f in funde if f.stand in staende), key=lambda f: f.nummer, reverse=True)


def _naechstes_ende(letzte: datetime | None, jetzt: datetime) -> datetime:
    """Ende des naechsten Zeitfensters nach ``jetzt``; ein laufendes, in dem schon gesucht wurde, zaehlt nicht mehr."""
    heute = jetzt.astimezone(UTC).date()
    enden = (datetime.combine(heute + timedelta(days=tage), ende) for tage in (0, 1) for ende in FENSTER_ENDEN)
    return next(e for e in enden if e > jetzt and (letzte is None or letzte < e - FENSTER))


def _zahl(zahl: int | None, eins: str, viele: str, davor: str = "") -> str:
    return f"{viele} verborgen" if zahl is None else davor + menge(zahl, eins, viele)


def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _berlin(zeit: datetime) -> datetime:
    return zeit.astimezone(BERLIN)


def _tag(zeit: datetime) -> str:
    return f"{_berlin(zeit):%d.%m.}"

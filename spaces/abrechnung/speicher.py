"""Speicher der Abrechnung: Protokoll `Speicher`, Fehlerklassen und `SpeicherImGedaechtnis`.

Hier stehen alle Regeln zum Speichern, Senden, Entscheiden und Verwerfen eines Angebots; die
Schnittstelle bildet sie nur auf HTTP ab. Jeder Aufruf traegt die Organisation als ersten
Parameter, eine Kennung aus einer anderen Organisation verhaelt sich wie eine unbekannte.
Geprueft wird vor jeder Aenderung: ein Aufruf, der scheitert, laesst Speicher und Verlauf so,
wie sie waren. Eine Fassung und ein festgeschriebenes Angebot werden nie veraendert, der
Verlauf wird nur angehaengt, und es gibt keinen Aufruf, der etwas loescht. Welcher Tag gilt
(geltende Fassung, Jahr der Nummer, Gueltigkeit), rechnet `geschaeftstag` in deutscher Zeit.
"""
from __future__ import annotations

import dataclasses
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal, Protocol, Sequence, get_args

from spaces.abrechnung.geld import euro, summe
from spaces.abrechnung.modell import (
    Angebot,
    Einheit,
    Fassung,
    Kunde,
    Paket,
    PaketZeile,
    Position,
    Urheber,
    VerlaufsEintrag,
    Zeile,
    menge_gueltig,
    preis_gueltig,
    schluessel_gueltig,
)
from spaces.abrechnung.regeln import geschaeftstag, gueltige_fassung, nummer

MAX_POSITIONEN = 50
MAX_ZEILEN = 50
NAME_MAX = 200
TEXT_MAX = 500
MAIL_MAX = 200
KONTAKT_REF_MAX = 100
GUELTIG_TAGE_MIN = 1
GUELTIG_TAGE_MAX = 90
VORLAUF_TAGE_MAX = 366          # so weit darf eine neue Fassung hoechstens in der Zukunft beginnen
WIEDERHOLT_MAX = 40             # so viele Zeichen einer Eingabe wiederholt ein Fehlertext hoechstens
VERLAUF_MAX = 500               # so viele Eintraege liefert `verlauf` hoechstens auf einmal
_EINHEITEN = frozenset(get_args(Einheit))
_ENTSCHEIDUNGEN = ("angenommen", "abgelehnt")
_PREISLISTE_GEAENDERT = "Die Preisliste hat sich geändert. Bitte den Entwurf neu speichern."
_ENTWURF_GEAENDERT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden und prüfen."
_ENTWURF_GESPEICHERT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden."
_KUNDE_GEAENDERT = "Der Kunde wurde inzwischen geändert. Bitte neu laden."
MENSCHEN_ENTWURF = "Diesen Entwurf hat ein Mensch bearbeitet. Ein Agent darf ihn nicht ändern."


class NichtGefunden(LookupError):
    """Die Kennung ist in dieser Organisation unbekannt."""


class Ungueltig(ValueError):
    """Die Eingabe verletzt eine Regel."""


class Gesperrt(ValueError):
    """Der Stand laesst die Handlung nicht mehr zu."""


class Verboten(PermissionError):
    """Wer handelt, darf diesen Stand nicht aendern."""


@dataclass(frozen=True)
class ZeilenEingabe:
    """Eine Zeile, wie sie zum Speichern kommt; `einzelpreis_cent=None` heisst Listenpreis."""

    schluessel: str
    menge_hundertstel: int
    einzelpreis_cent: int | None = None
    grund: str = ""


class Speicher(Protocol):
    """Hat ein Mensch einen Entwurf gespeichert, weist `angebot_speichern` jeden anderen Urheber mit
    `Verboten` ab, geprueft im selben Schritt (Schloss oder Transaktion) wie das Schreiben.

    Ein Speichern, das nichts aendert, zaehlt keine Version hoch und schreibt keinen Eintrag, mit
    einer Ausnahme: Speichert ein Mensch einen Entwurf, den bisher nur der Agent gespeichert hat,
    zum ersten Mal unveraendert, steht genau ein Eintrag `angebot_uebernommen` im Verlauf.

    Versionen: Jeder Kunde beginnt mit `version` 1, jedes `kunde_aendern`, das etwas aendert, zaehlt
    hoch. `angebot_speichern` bekommt `version=None` genau beim Anlegen, sonst die Version, die der
    Aufrufer gesehen hat; weicht sie ab, `Gesperrt`. `angebot_senden` prueft `version` gegen den
    Entwurf und `kunde_version` gegen den Kunden; weicht eine ab, `Gesperrt`. Ein schon gesendetes
    Angebot kommt unveraendert zurueck, gleich welche Versionen. Versionen sind ganze Zahlen (kein
    `bool`), sonst `Ungueltig`.

    `angelegt_von` am Angebot ist `Urheber(name, art)` ohne Kennung, auch wenn der Anlegende eine
    traegt; die Kennung steht nur im Verlauf. `verlauf` liefert hoechstens `hoechstens` Eintraege
    (1 bis `VERLAUF_MAX`, sonst `Ungueltig`), die neuesten zuerst."""

    def fassungen(self, org: str) -> list[Fassung]: ...                 # nach gueltig_ab aufsteigend
    def pakete(self, org: str) -> list[Paket]: ...                      # nach Name
    def kunden(self, org: str) -> list[Kunde]: ...                      # nach Rechnungsname
    def kunde(self, org: str, kunde_id: str) -> Kunde | None: ...
    def angebote(self, org: str) -> list[Angebot]: ...                  # neuestes zuerst
    def angebot(self, org: str, angebot_id: str) -> Angebot | None: ...
    def verlauf(self, org: str, hoechstens: int) -> list[VerlaufsEintrag]: ...   # neuester zuerst
    def fassung_anlegen(self, org: str, gueltig_ab: date, positionen: Sequence[Position], urheber: Urheber,
                        jetzt: datetime) -> Fassung: ...
    def paket_anlegen(self, org: str, name: str, zeilen: Sequence[PaketZeile], urheber: Urheber,
                      jetzt: datetime) -> Paket: ...
    def kunde_anlegen(self, org: str, rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str,
                      urheber: Urheber, jetzt: datetime) -> Kunde: ...
    def kunde_aendern(self, org: str, kunde_id: str, rechnungsname: str, anschrift: str, mail: str,
                      urheber: Urheber, jetzt: datetime) -> Kunde: ...
    def angebot_speichern(self, org: str, angebot_id: str | None, version: int | None, kunde_id: str,
                          zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime) -> Angebot: ...
    def angebot_senden(self, org: str, angebot_id: str, version: int, kunde_version: int, urheber: Urheber,
                       jetzt: datetime) -> Angebot: ...
    def angebot_entscheiden(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt"], grund: str,
                            urheber: Urheber, jetzt: datetime) -> Angebot: ...
    def angebot_verwerfen(self, org: str, angebot_id: str, urheber: Urheber, jetzt: datetime) -> Angebot: ...


# --- Pruefungen, ohne Zustand --------------------------------------------------------------

def _ganze_zahl(wert: object, feld: str) -> int:
    """Eine ganze Zahl (kein `bool`), sonst `Ungueltig`."""
    if not isinstance(wert, int) or isinstance(wert, bool):
        raise Ungueltig(f"{feld} muss eine ganze Zahl sein.")
    return wert


def _text(wert: object, feld: str, minimum: int, maximum: int) -> str:
    """Getrimmter Text mit `minimum` bis `maximum` Zeichen, sonst `Ungueltig`."""
    if not isinstance(wert, str):
        raise Ungueltig(f"{feld} muss ein Text sein.")
    getrimmt = wert.strip()
    if not minimum <= len(getrimmt) <= maximum:
        raise Ungueltig(f"{feld}: {minimum} bis {maximum} Zeichen.")
    return getrimmt


def _name(wert: object, feld: str = "Name") -> str:
    return _text(wert, feld, 1, NAME_MAX)


def _kurz(wert: object) -> str:
    """Eine Eingabe fuer einen Fehlertext, hoechstens WIEDERHOLT_MAX Zeichen lang."""
    text = repr(wert)
    return text if len(text) <= WIEDERHOLT_MAX else text[: WIEDERHOLT_MAX - 1] + "…"


def _mail(wert: object) -> str:
    """Getrimmt leer oder ohne Leerraum mit genau einem @ und Text davor und dahinter."""
    getrimmt = _text(wert, "Mail", 0, MAIL_MAX)
    if getrimmt == "":
        return getrimmt
    vor, at, nach = getrimmt.partition("@")
    if any(c.isspace() for c in getrimmt) or not at or not vor or not nach or "@" in nach:
        raise Ungueltig("Mail ist keine gültige Adresse.")
    return getrimmt


def _position(p: object) -> Position:
    if not isinstance(p, Position):
        raise Ungueltig("Eine Position fehlt oder ist falsch gebaut.")
    if not schluessel_gueltig(p.schluessel):
        raise Ungueltig(f"Schlüssel ungültig: {_kurz(p.schluessel)}.")
    if p.einheit not in _EINHEITEN:
        raise Ungueltig(f"Einheit ungültig: {_kurz(p.einheit)}.")
    if not preis_gueltig(p.preis_cent):
        raise Ungueltig(f"Preis ungültig bei {p.schluessel}.")
    text = _text(p.text, "Text", 0, TEXT_MAX)
    return dataclasses.replace(p, name=_name(p.name), text=text)


def _zeile(eingabe: object, liste: dict[str, Position]) -> Zeile:
    """Baut eine Angebotszeile aus der Eingabe und der geltenden Fassung."""
    if not isinstance(eingabe, ZeilenEingabe):
        raise Ungueltig("Eine Zeile fehlt oder ist falsch gebaut.")
    pos = liste.get(eingabe.schluessel) if isinstance(eingabe.schluessel, str) else None
    if pos is None:
        raise Ungueltig(f"Unbekannte Position: {_kurz(eingabe.schluessel)}.")
    if not menge_gueltig(eingabe.menge_hundertstel):
        raise Ungueltig(f"Menge ungültig bei {pos.schluessel}.")
    preis = pos.preis_cent if eingabe.einzelpreis_cent is None else eingabe.einzelpreis_cent
    if not preis_gueltig(preis):
        raise Ungueltig(f"Preis ungültig bei {pos.schluessel}.")
    grund = "" if preis == pos.preis_cent else _text(eingabe.grund, "Grund", 1, TEXT_MAX)
    return Zeile(
        schluessel=pos.schluessel,
        name=pos.name,
        einheit=pos.einheit,
        text=pos.text,
        menge_hundertstel=eingabe.menge_hundertstel,
        einzelpreis_cent=preis,
        listenpreis_cent=pos.preis_cent,
        grund=grund,
    )


def _anzahl(folge: object, feld: str, maximum: int) -> tuple[object, ...]:
    if isinstance(folge, (str, bytes)) or not isinstance(folge, Sequence):
        raise Ungueltig(f"{feld} muss eine Liste sein.")
    if not 1 <= len(folge) <= maximum:
        raise Ungueltig(f"{feld}: 1 bis {maximum}.")
    return tuple(folge)


def _liste_am(fassungen: Sequence[Fassung], tag: date) -> dict[str, Position] | None:
    f = gueltige_fassung(fassungen, tag)
    return None if f is None else {p.schluessel: p for p in f.positionen}


# --- Ablage --------------------------------------------------------------------------------

@dataclass
class _Daten:
    """Alles einer Organisation. Dicts behalten die Reihenfolge des Anlegens."""

    fassungen: list[Fassung] = field(default_factory=list)
    pakete: list[Paket] = field(default_factory=list)
    kunden: dict[str, Kunde] = field(default_factory=dict)
    angebote: dict[str, Angebot] = field(default_factory=dict)
    eintraege: list[VerlaufsEintrag] = field(default_factory=list)
    zaehler: dict[int, int] = field(default_factory=dict)      # Jahr -> letzte laufende Nummer


class SpeicherImGedaechtnis:
    """Speicher im Arbeitsspeicher. Ein Schloss um jeden Aufruf; Listen sind frische Kopien."""

    def __init__(self) -> None:
        self._schloss = threading.Lock()
        self._orgs: dict[str, _Daten] = {}

    # -- lesen --

    def _lesen(self, org: str) -> _Daten:
        return self._orgs.get(org) or _Daten()

    def fassungen(self, org: str) -> list[Fassung]:
        with self._schloss:
            return sorted(self._lesen(org).fassungen, key=lambda f: f.gueltig_ab)

    def pakete(self, org: str) -> list[Paket]:
        with self._schloss:
            return sorted(self._lesen(org).pakete, key=lambda p: p.name.casefold())

    def kunden(self, org: str) -> list[Kunde]:
        with self._schloss:
            return sorted(self._lesen(org).kunden.values(), key=lambda k: k.rechnungsname.casefold())

    def kunde(self, org: str, kunde_id: str) -> Kunde | None:
        with self._schloss:
            return self._lesen(org).kunden.get(kunde_id)

    def angebote(self, org: str) -> list[Angebot]:
        """Neuestes zuerst; bei gleicher Zeit das zuletzt angelegte zuerst."""
        with self._schloss:
            juengste_zuerst = list(reversed(self._lesen(org).angebote.values()))
            return sorted(juengste_zuerst, key=lambda a: a.angelegt_am, reverse=True)

    def angebot(self, org: str, angebot_id: str) -> Angebot | None:
        with self._schloss:
            return self._lesen(org).angebote.get(angebot_id)

    def verlauf(self, org: str, hoechstens: int) -> list[VerlaufsEintrag]:
        """Zuletzt angehaengt zuerst, unabhaengig von der Zeit; hoechstens `hoechstens` Eintraege."""
        if not 1 <= _ganze_zahl(hoechstens, "hoechstens") <= VERLAUF_MAX:
            raise Ungueltig(f"Verlauf: 1 bis {VERLAUF_MAX} Einträge.")
        with self._schloss:
            eintraege = self._lesen(org).eintraege
            return list(reversed(eintraege[-hoechstens:]))

    # -- schreiben --

    def _daten(self, org: str) -> _Daten:
        return self._orgs.setdefault(org, _Daten())

    @staticmethod
    def _eintragen(d: _Daten, jetzt: datetime, urheber: Urheber, art: str, bezug: str, alt: str, neu: str) -> None:
        d.eintraege.append(VerlaufsEintrag(uuid.uuid4().hex, jetzt, urheber, art, bezug, alt, neu))

    @staticmethod
    def _angebot_von(d: _Daten, angebot_id: str) -> Angebot:
        a = d.angebote.get(angebot_id)
        if a is None:
            raise NichtGefunden("Angebot nicht gefunden.")
        return a

    def fassung_anlegen(self, org: str, gueltig_ab: date, positionen: Sequence[Position], urheber: Urheber,
                        jetzt: datetime) -> Fassung:
        with self._schloss:
            d = self._daten(org)
            if type(gueltig_ab) is not date:        # ein datetime ist auch ein date, gilt hier aber nicht
                raise Ungueltig("gueltig_ab muss ein Datum sein.")
            if gueltig_ab > geschaeftstag(jetzt) + timedelta(days=VORLAUF_TAGE_MAX):
                raise Ungueltig("Gültig ab: höchstens ein Jahr im Voraus.")
            if any(f.gueltig_ab >= gueltig_ab for f in d.fassungen):
                raise Ungueltig("Eine neue Fassung muss nach allen vorhandenen gelten.")
            geprueft = tuple(_position(p) for p in _anzahl(positionen, "Positionen", MAX_POSITIONEN))
            schluessel = [p.schluessel for p in geprueft]
            if len(set(schluessel)) != len(schluessel):
                raise Ungueltig("Jeder Schlüssel darf nur einmal vorkommen.")
            f = Fassung(uuid.uuid4().hex, gueltig_ab, geprueft, jetzt)
            d.fassungen.append(f)
            self._eintragen(d, jetzt, urheber, "fassung_angelegt", f.id, "", gueltig_ab.isoformat())
            return f

    def paket_anlegen(self, org: str, name: str, zeilen: Sequence[PaketZeile], urheber: Urheber,
                      jetzt: datetime) -> Paket:
        with self._schloss:
            d = self._daten(org)
            name = _name(name)
            liste = _liste_am(d.fassungen, geschaeftstag(jetzt))
            if liste is None:
                raise Ungueltig("Heute gilt keine Preisliste.")
            geprueft: list[PaketZeile] = []
            for z in _anzahl(zeilen, "Zeilen", MAX_ZEILEN):
                if not isinstance(z, PaketZeile) or z.schluessel not in liste:
                    raise Ungueltig("Jede Zeile braucht eine Position der geltenden Preisliste.")
                if not menge_gueltig(z.menge_hundertstel):
                    raise Ungueltig(f"Menge ungültig bei {z.schluessel}.")
                geprueft.append(z)
            p = Paket(uuid.uuid4().hex, name, tuple(geprueft))
            d.pakete.append(p)
            self._eintragen(d, jetzt, urheber, "paket_angelegt", p.id, "", name)
            return p

    def kunde_anlegen(self, org: str, rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str,
                      urheber: Urheber, jetzt: datetime) -> Kunde:
        with self._schloss:
            d = self._daten(org)
            k = Kunde(
                id=uuid.uuid4().hex,
                rechnungsname=_name(rechnungsname, "Rechnungsname"),
                anschrift=_text(anschrift, "Anschrift", 0, TEXT_MAX),
                mail=_mail(mail),
                kontakt_ref=_text(kontakt_ref, "Kontakt", 0, KONTAKT_REF_MAX),
            )
            d.kunden[k.id] = k
            self._eintragen(d, jetzt, urheber, "kunde_angelegt", k.id, "", k.rechnungsname)
            return k

    def kunde_aendern(self, org: str, kunde_id: str, rechnungsname: str, anschrift: str, mail: str,
                      urheber: Urheber, jetzt: datetime) -> Kunde:
        with self._schloss:
            d = self._daten(org)
            alt = d.kunden.get(kunde_id)
            if alt is None:
                raise NichtGefunden("Kunde nicht gefunden.")
            neu = dataclasses.replace(
                alt,
                rechnungsname=_name(rechnungsname, "Rechnungsname"),
                anschrift=_text(anschrift, "Anschrift", 0, TEXT_MAX),
                mail=_mail(mail),
            )
            if neu == alt:
                return alt
            neu = dataclasses.replace(neu, version=alt.version + 1)
            d.kunden[kunde_id] = neu
            self._eintragen(d, jetzt, urheber, "kunde_geaendert", kunde_id, alt.rechnungsname, neu.rechnungsname)
            return neu

    def angebot_speichern(self, org: str, angebot_id: str | None, version: int | None, kunde_id: str,
                          zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime) -> Angebot:
        """Legt mit `angebot_id=None` und `version=None` einen Entwurf an; sonst aendert es den
        Entwurf in der `version`, die der Aufrufer gesehen hat."""
        with self._schloss:
            d = self._daten(org)
            if angebot_id is None and version is not None:
                raise Ungueltig("Ein neuer Entwurf hat noch keine Version.")
            alt = None if angebot_id is None else self._angebot_von(d, angebot_id)
            if kunde_id not in d.kunden:
                raise NichtGefunden("Kunde nicht gefunden.")
            if alt is not None and alt.stand != "entwurf":
                raise Gesperrt("Nur ein Entwurf lässt sich ändern.")
            if alt is not None and alt.von_mensch_bearbeitet and urheber.art != "mensch":
                raise Verboten(MENSCHEN_ENTWURF)
            if alt is not None and _ganze_zahl(version, "Version") != alt.version:
                raise Gesperrt(_ENTWURF_GESPEICHERT)
            liste = _liste_am(d.fassungen, geschaeftstag(jetzt))
            if liste is None:
                raise Ungueltig("Heute gilt keine Preisliste.")
            neue_zeilen = tuple(_zeile(e, liste) for e in _anzahl(zeilen, "Zeilen", MAX_ZEILEN))
            if (not isinstance(gueltig_tage, int) or isinstance(gueltig_tage, bool)
                    or not GUELTIG_TAGE_MIN <= gueltig_tage <= GUELTIG_TAGE_MAX):
                raise Ungueltig(f"Gültigkeit: {GUELTIG_TAGE_MIN} bis {GUELTIG_TAGE_MAX} Tage.")
            mensch = urheber.art == "mensch"
            if alt is None:
                a = Angebot(uuid.uuid4().hex, kunde_id, "entwurf", neue_zeilen, gueltig_tage, jetzt,
                            von_mensch_bearbeitet=mensch, angelegt_von=Urheber(urheber.name, urheber.art))
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, "angebot_angelegt", a.id, "", euro(summe(a.zeilen)))
                return a
            gemerkt = alt.von_mensch_bearbeitet or mensch
            inhalt = dataclasses.replace(alt, kunde_id=kunde_id, zeilen=neue_zeilen, gueltig_tage=gueltig_tage)
            if inhalt == alt:
                # Nichts geaendert: keine neue Version. Dass ein Mensch gespeichert hat, merkt sich
                # der Entwurf trotzdem; uebernimmt er damit zum ersten Mal einen Entwurf, den bisher
                # nur der Agent gespeichert hat, steht das als einziger Eintrag im Verlauf.
                d.angebote[alt.id] = dataclasses.replace(alt, von_mensch_bearbeitet=gemerkt)
                if mensch and not alt.von_mensch_bearbeitet:
                    self._eintragen(d, jetzt, urheber, "angebot_uebernommen", alt.id, "", euro(summe(alt.zeilen)))
                return d.angebote[alt.id]
            a = dataclasses.replace(inhalt, version=alt.version + 1, von_mensch_bearbeitet=gemerkt)
            d.angebote[a.id] = a
            self._eintragen(d, jetzt, urheber, "angebot_geaendert", a.id,
                            euro(summe(alt.zeilen)), euro(summe(a.zeilen)))
            return a

    def angebot_senden(self, org: str, angebot_id: str, version: int, kunde_version: int, urheber: Urheber,
                       jetzt: datetime) -> Angebot:
        """Schreibt den Entwurf in der `version` fest, die der Aufrufer gesehen hat, an den Kunden in
        der `kunde_version`, die er gesehen hat. Ein schon gesendetes Angebot kommt unveraendert
        zurueck, gleich welche Versionen."""
        with self._schloss:
            d = self._daten(org)
            a = self._angebot_von(d, angebot_id)
            if a.stand in ("gesendet", "angenommen", "abgelehnt"):
                return a
            if a.stand != "entwurf":
                raise Gesperrt("Ein verworfenes Angebot lässt sich nicht senden.")
            _ganze_zahl(version, "Version")
            _ganze_zahl(kunde_version, "Kundenversion")
            if version != a.version:
                raise Gesperrt(_ENTWURF_GEAENDERT)
            kunde = d.kunden[a.kunde_id]
            if kunde_version != kunde.version:
                raise Gesperrt(_KUNDE_GEAENDERT)
            tag = geschaeftstag(jetzt)
            liste = _liste_am(d.fassungen, tag) or {}
            for z in a.zeilen:
                pos = liste.get(z.schluessel)
                if pos is None or pos.preis_cent != z.listenpreis_cent:
                    raise Ungueltig(_PREISLISTE_GEAENDERT)
            laufend = d.zaehler.get(tag.year, 0) + 1
            g = dataclasses.replace(
                a,
                stand="gesendet",
                nummer=nummer(tag.year, laufend),
                gesendet_am=jetzt,
                gueltig_bis=tag + timedelta(days=a.gueltig_tage),
                empfaenger_name=kunde.rechnungsname,
                empfaenger_anschrift=kunde.anschrift,
            )
            d.zaehler[tag.year] = laufend
            d.angebote[g.id] = g
            self._eintragen(d, jetzt, urheber, "angebot_gesendet", g.id, "entwurf", g.nummer or "")
            return g

    def angebot_entscheiden(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt"], grund: str,
                            urheber: Urheber, jetzt: datetime) -> Angebot:
        with self._schloss:
            d = self._daten(org)
            a = self._angebot_von(d, angebot_id)
            if stand in _ENTSCHEIDUNGEN and a.stand == stand:
                return a
            if a.stand != "gesendet":
                raise Gesperrt("Entscheiden lässt sich nur ein gesendetes Angebot.")
            if stand not in _ENTSCHEIDUNGEN:
                raise Ungueltig("Entscheidung ist angenommen oder abgelehnt.")
            absage = _text(grund, "Grund", 1, TEXT_MAX) if stand == "abgelehnt" else ""
            e = dataclasses.replace(a, stand=stand, entschieden_am=jetzt, absage_grund=absage)
            d.angebote[e.id] = e
            neu = f"abgelehnt: {absage}" if stand == "abgelehnt" else "angenommen"
            self._eintragen(d, jetzt, urheber, "angebot_entschieden", e.id, "gesendet", neu)
            return e

    def angebot_verwerfen(self, org: str, angebot_id: str, urheber: Urheber, jetzt: datetime) -> Angebot:
        with self._schloss:
            d = self._daten(org)
            a = self._angebot_von(d, angebot_id)
            if a.stand == "verworfen":
                return a
            if a.stand != "entwurf":
                raise Gesperrt("Verwerfen lässt sich nur ein Entwurf.")
            v = dataclasses.replace(a, stand="verworfen")
            d.angebote[v.id] = v
            self._eintragen(d, jetzt, urheber, "angebot_verworfen", v.id, "entwurf", "verworfen")
            return v

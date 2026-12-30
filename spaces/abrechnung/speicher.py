"""Speicher der Abrechnung: Protokoll `Speicher`, Fehlerklassen und `SpeicherImGedaechtnis`.

Hier stehen alle Regeln zum Speichern, Senden, Entscheiden, Verwerfen, Zurueckziehen und
Berichtigen eines Angebots; die Schnittstelle bildet sie nur auf HTTP ab. Jeder Aufruf traegt die
Organisation als ersten Parameter, eine Kennung aus einer anderen Organisation verhaelt sich wie
eine unbekannte. Geprueft wird vor jeder Aenderung: ein Aufruf, der scheitert, laesst Speicher und
Verlauf so, wie sie waren. Eine Fassung wird nie veraendert; eine, die noch nicht gilt, laesst sich
durch eine neue ersetzen und bleibt dann als verworfen stehen. Ein Paket wird nie veraendert, nur
ausgeblendet. An einem festgeschriebenen Angebot aendern sich nur noch Stand, Entscheidung und
Gruende, nie Inhalt, Nummer, Empfaenger oder Aussteller. Der Verlauf wird nur angehaengt, und es gibt keinen
Aufruf, der etwas loescht. Welcher Tag gilt
(geltende Fassung, Jahr der Nummer, Gueltigkeit, Ablauf), rechnet `geschaeftstag` in deutscher
Zeit; Zeitpunkte selbst halten und liefern beide Speicher in UTC.

Ein Angebot geht an genau einen Kunden oder an genau ein Projekt (Slug von pm-claw, noch ohne
Kunden); ein Entwurf darf zwischen beiden wechseln, ab dem Senden steht der Empfaenger fest. Zu
einem angenommenen Angebot traegt ein Mensch „Vertrag unterschrieben“ ein; erst dann steht der
Kunde in der Abrechnung, und das Angebot ist endgueltig. Am Vertrag zu einem Projekt steht danach
einmal der Ausgang seiner Weitergabe an Auftraege.

Die Pruefungen und ihre Reihenfolge stehen in den Schritten ohne Zustand (`neue_fassung` bis
`berichtigtes_angebot`, dazu `ausgeblendetes_paket`, `neuer_vertrag`, `weitergegebener_vertrag` und
`abgelehnter_vertrag`). Beide Speicher,
`SpeicherImGedaechtnis` hier und `PgSpeicher` in pg_speicher.py, laden den Stand, rufen den
Schritt und halten fest, was er zurueckgibt.
"""
from __future__ import annotations

import dataclasses
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Literal, Protocol, Sequence, get_args

from spaces.abrechnung.geld import euro, summe
from spaces.abrechnung.modell import (
    Angebot,
    Aussteller,
    Einheit,
    Fassung,
    HandelndeArt,
    Kunde,
    Paket,
    PaketZeile,
    Position,
    Urheber,
    VerlaufsEintrag,
    Vertrag,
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
STEUERNUMMER_MAX = 50
# Je Feld des Ausstellers die Zeichen, die am Angebot Platz haben; 004_aussteller_abbild.sql prueft dasselbe.
AUSSTELLER_MAX = {"name": 300, "anschrift": 1000, "mail": 300, "hinweis": 2000}
PROJEKT_MUSTER = "^[a-z0-9][a-z0-9-]{0,79}$"   # Slug von pm-claw; 002_projekt_und_vertrag.sql prueft dasselbe
_PROJEKT = re.compile(PROJEKT_MUSTER)
_STEUERZEICHEN = re.compile(r"[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f]")    # alle ausser den Zeilenumbruechen \n und \r
GUELTIG_TAGE_MIN = 1
GUELTIG_TAGE_MAX = 90
VORLAUF_TAGE_MAX = 366          # so weit darf eine neue Fassung hoechstens in der Zukunft beginnen
WIEDERHOLT_MAX = 40             # so viele Zeichen einer Eingabe wiederholt ein Fehlertext hoechstens
VERLAUF_MAX = 500               # so viele Eintraege liefert `verlauf` hoechstens auf einmal
_EINHEITEN = frozenset(get_args(Einheit))
_ENTSCHEIDUNGEN = ("angenommen", "abgelehnt")
_BERICHTIGUNGEN = ("angenommen", "abgelehnt", "gesendet")      # wohin sich eine Entscheidung berichtigen laesst
FESTGESCHRIEBEN = ("gesendet", "angenommen", "abgelehnt", "zurueckgezogen")    # mit Nummer und Empfaenger
ANGEBOT_FEHLT = "Angebot nicht gefunden."
GESTOERT = "Die Abrechnung ist gerade gestört. Bitte später noch einmal versuchen."
KUNDE_FEHLT = "Kunde nicht gefunden."
FASSUNG_ZU_FRUEH = "Eine neue Fassung muss nach allen vorhandenen gelten."
FASSUNG_FEHLT = "Fassung nicht gefunden."
FASSUNG_GILT_SCHON = "Diese Fassung gilt schon und lässt sich nicht mehr ersetzen."
FASSUNG_VERWORFEN = "Diese Fassung ist schon verworfen."
PAKET_FEHLT = "Paket nicht gefunden."
SCHLUESSEL_DOPPELT = "Jeder Schlüssel darf nur einmal vorkommen."
_PREISLISTE_GEAENDERT = "Die Preisliste hat sich geändert. Bitte den Entwurf neu speichern."
_ENTWURF_GEAENDERT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden und prüfen."
_ENTWURF_GESPEICHERT = "Der Entwurf wurde inzwischen geändert. Bitte neu laden."
_KUNDE_GEAENDERT = "Der Kunde wurde inzwischen geändert. Bitte neu laden."
MENSCHEN_ENTWURF = "Diesen Entwurf hat ein Mensch bearbeitet. Ein Agent darf ihn nicht ändern."
NUR_GESENDETES_ZURUECKZIEHEN = "Zurückziehen lässt sich nur ein gesendetes Angebot."
NUR_ENTSCHEIDUNG_BERICHTIGEN = "Berichtigen lässt sich nur ein angenommenes oder abgelehntes Angebot."
EMPFAENGER_GENAU_EINS = "Ein Angebot gehört zu genau einem Kunden oder einem Projekt."
KONTAKT_NUR_PROJEKT = "Einen Sales-Kontakt trägt nur ein Angebot an ein Projekt."
PROJEKT_UNGUELTIG = "Projekt: Kleinbuchstaben, Ziffern und Bindestriche, höchstens 80 Zeichen."
EMPFAENGER_FEHLT = "Für ein Angebot an ein Projekt fehlt der Empfänger."
EMPFAENGER_AUS_KUNDE = "Ein Angebot an einen Kunden nimmt den Empfänger aus dem Kunden."
AUSSTELLER_FEHLT = "Zum Senden fehlt der Aussteller."        # ein Fehler des Dienstes, nicht des Menschen
FIRMENDATEN_ZU_LANG = "Die Firmendaten sind zu lang."
FIRMENDATEN_ZEICHEN = "Die Firmendaten enthalten ein unzulässiges Zeichen."
FIRMENDATEN_OHNE_NAMEN = "In den Firmendaten fehlt der Name."
_KEINE_KUNDENVERSION = "Ein Angebot an ein Projekt hat keine Kundenversion."
BELEGT = "Gerade ändert jemand anderes denselben Stand. Bitte noch einmal versuchen."
KONTAKT_BELEGT = "Diesen Sales-Kontakt trägt schon ein Kunde."
NUR_ANGENOMMENES = "Einen Vertrag gibt es nur zu einem angenommenen Angebot."
KUNDE_STEHT_FEST = "Zu diesem Angebot gibt es den Kunden schon. Rechnungsdaten bitte in der Pflege ändern."
RECHNUNGSNAME_FEHLT = "Für den Vertrag fehlt der Rechnungsname."
VERTRAG_SPERRT = "Zu diesem Angebot gibt es einen Vertrag. Es lässt sich nicht mehr ändern."
NUR_MENSCH_VERTRAG = "Einen Vertrag trägt nur ein Mensch ein."
VERTRAG_FEHLT = "Vertrag nicht gefunden."
WEITERGABE_NICHT_NOETIG = "Dieser Vertrag gehört zu keinem Projekt. An Aufträge gibt es nichts weiterzugeben."
WEITERGABE_ABGELEHNT = ("Aufträge hat die Weitergabe abgelehnt. Sie wird nicht erneut versucht, bitte von Hand "
                        "klären.")
WEITERGABE_GRUND_MAX = 300      # so viele Zeichen des Grundes einer Ablehnung bleiben; 003 prueft dasselbe


class NichtGefunden(LookupError):
    """Die Kennung ist in dieser Organisation unbekannt."""


class Ungueltig(ValueError):
    """Die Eingabe verletzt eine Regel."""


class Gesperrt(ValueError):
    """Der Stand laesst die Handlung nicht mehr zu."""


class Verboten(PermissionError):
    """Wer handelt, darf diesen Stand nicht aendern."""


class Gestoert(RuntimeError):
    """Die Ablage ist gestoert (Datenbank, Verbindung, Pool). Traegt immer den festen Text
    `GESTOERT` und keine Ursache; was die Datenbank meldete, geht nicht hinaus."""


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
    hoch. `kunde_aendern` bekommt die Version, die der Aufrufer gesehen hat, und prueft die Kennung
    (`NichtGefunden`), dann dass die Version eine ganze Zahl ist (`Ungueltig`) und passt (`Gesperrt`,
    auch wenn sich nichts aendern wuerde), erst danach den Inhalt (`Ungueltig`). `angebot_speichern` bekommt `version=None` genau beim Anlegen, sonst die Version, die der
    Aufrufer gesehen hat; weicht sie ab, `Gesperrt`. `angebot_senden` prueft `version` gegen den
    Entwurf und `kunde_version` gegen den Kunden; weicht eine ab, `Gesperrt`. Ein schon gesendetes
    Angebot kommt unveraendert zurueck, gleich welche Versionen. Versionen sind ganze Zahlen (kein
    `bool`), sonst `Ungueltig`.

    Empfaenger: Ein Angebot geht an genau einen Kunden (`kunde_id`, `projekt_ref` leer) oder an genau
    ein Projekt (`kunde_id=None`, `projekt_ref` nach `PROJEKT_MUSTER`, nicht getrimmt); sonst
    `Ungueltig` (`EMPFAENGER_GENAU_EINS`, `PROJEKT_UNGUELTIG`). Einen Sales-Kontakt (`kontakt_ref`,
    getrimmt 0 bis `KONTAKT_REF_MAX` Zeichen) traegt nur ein Angebot an ein Projekt
    (`KONTAKT_NUR_PROJEKT`). Ein Entwurf darf zwischen Kunde und Projekt wechseln; jeder Wechsel ist
    eine Aenderung mit neuer Version. Ab dem Senden stehen Kunde, Projekt und Sales-Kontakt fest. Ein
    Angebot an einen Kunden sendet mit `kunde_version` und ohne Empfaenger-Felder (beide None, sonst
    `EMPFAENGER_AUS_KUNDE`); Name und Anschrift kommen aus dem Kunden. Ein Angebot an ein Projekt
    sendet ohne `kunde_version` (None, sonst `Ungueltig`) und mit `empfaenger_name` (getrimmt 1 bis
    `NAME_MAX`; None oder leer ist `EMPFAENGER_FEHLT`) und `empfaenger_anschrift` (getrimmt 0 bis
    `TEXT_MAX`, None gilt als leer). Ein Kunde traegt eine `steuernummer` (getrimmt 0 bis
    `STEUERNUMMER_MAX`). `kunde_aendern` laesst sie mit `steuernummer=None` (der Vorgabe) wie sie ist,
    loescht sie mit "" und setzt sonst den neuen Wert; eine Aenderung nur der Steuernummer zaehlt die
    Version hoch. Einen nicht leeren Sales-Kontakt (`kontakt_ref`) traegt in einer Organisation
    hoechstens ein Kunde: `kunde_anlegen` prueft erst den Inhalt (`Ungueltig`), dann den Kontakt
    (`Gesperrt` mit `KONTAKT_BELEGT`); legen zwei ihn zugleich an, bekommt der zweite `Gesperrt` mit
    `BELEGT`.

    Aussteller: `angebot_senden` haelt am Angebot fest, wer es macht, unveraendert so, wie der Dienst ihn
    uebergibt. Danach aendert ihn kein Aufruf mehr, auch kein Entscheiden, Zurueckziehen oder Berichtigen.
    Ein Entwurf und ein verworfenes Angebot haben keinen (None), ebenso eines, das vor 004 gesendet
    wurde; nachgetragen wird er nie. Fehlt er beim Senden eines Entwurfs, ist das ein Fehler des Dienstes
    (`ValueError` mit `AUSSTELLER_FEHLT`). Ein Zeichen, das Postgres nicht haelt, oder ein Steuerzeichen
    ausser dem Zeilenumbruch (`FIRMENDATEN_ZEICHEN`), ein leerer Name (`FIRMENDATEN_OHNE_NAMEN`) und ein
    Feld ueber `AUSSTELLER_MAX` (`FIRMENDATEN_ZU_LANG`) sind `Ungueltig`. Ein schon gesendetes Angebot
    kommt unveraendert zurueck, gleich mit welchem Aussteller, auch ohne.

    Vertrag: `vertrag_unterschreiben` legt zu einem angenommenen Angebot einen `Vertrag` an, der auf
    Angebot und Kunde zeigt, und gibt beide zurueck; das Angebot aendert sich nicht. Den Kunden gibt
    es schon bei einem Angebot an einen Kunden (dieser) und bei einem Angebot an ein Projekt, wenn ein
    Kunde der Organisation denselben nicht leeren Sales-Kontakt traegt; dann duerfen keine
    Rechnungsdaten mitkommen (alle vier None, sonst `Ungueltig` mit `KUNDE_STEHT_FEST`). Sonst
    entsteht ein neuer Kunde mit dem Sales-Kontakt und den Rechnungsdaten des Angebots; was fehlt,
    ergaenzt der Mensch im selben Schritt: `rechnungsname=None` nimmt den festgeschriebenen
    `empfaenger_name`, `anschrift=None` die `empfaenger_anschrift`; Mail und Steuernummer sind bei None
    leer. Angegebene Werte gelten und folgen den Regeln von `kunde_anlegen`; ein angegebener
    Rechnungsname, der leer ist oder nur aus Leerraum besteht, ist `RECHNUNGSNAME_FEHLT`. Der Verlauf
    haelt dann `kunde_angelegt` fest, danach
    in jedem Fall `vertrag_unterschrieben` (Bezug der Vertrag, alt die Angebotsnummer, neu der
    Rechnungsname des Kunden). Gibt es zum Angebot schon einen Vertrag, kommen er und sein Kunde
    unveraendert zurueck, gleich mit welchen Daten, ohne Eintrag. Reihenfolge: der Aufruf
    (`ValueError`), ein Agent (`Verboten`, einen Vertrag traegt nur ein Mensch ein), die Kennung des
    Angebots (`NichtGefunden`), ein vorhandener Vertrag (zurueck), der Stand (`Gesperrt` mit
    `NUR_ANGENOMMENES`), zuletzt Kunde und Rechnungsdaten (`Ungueltig`). Zwei, die zugleich einen
    neuen Kunden mit demselben Sales-Kontakt anlegen wuerden: einer gewinnt, der andere bekommt
    `Gesperrt` (`BELEGT`) und findet beim naechsten Versuch den Kunden. Ein Angebot mit Vertrag laesst
    sich nicht mehr berichtigen: `angebot_berichtigen` prueft das gleich nach der Kennung (`Gesperrt`
    mit `VERTRAG_SPERRT`). `vertraege` liefert die Vertraege der Organisation, neuester zuerst (nach
    `unterschrieben_am`, bei gleichem Zeitpunkt der zuletzt eingetragene zuerst), mit dem Ausgang ihrer
    Weitergabe.

    Weitergabe: Ein Vertrag zu einem Angebot an ein Projekt wird an Auftraege (pm-claw) weitergegeben;
    das tut der Dienst, der Speicher haelt nur den Ausgang fest, genau einen und genau einmal.
    `vertrag_weitergegeben` traegt `weitergegeben_am` ein, `vertrag_weitergabe_abgelehnt` den Endstand
    `abgelehnt` mit `weitergabe_abgelehnt_am` und dem Grund (dem Text von Auftraege, getrimmt und auf
    `WEITERGABE_GRUND_MAX` Zeichen gekuerzt). Der Verlauf haelt `vertrag_weitergegeben` bzw.
    `vertrag_weitergabe_abgelehnt` fest (Bezug der Vertrag, alt die Angebotsnummer, neu das Projekt; der
    Grund steht nur am Vertrag). Jeder Urheber darf das, auch ein Agent; die Handlung prueft der Dienst.
    Ein Zeitpunkt vor der Unterschrift wird zur Unterschrift. Reihenfolge: der Aufruf (`ValueError`), die
    Kennung des Vertrags (`NichtGefunden` mit `VERTRAG_FEHLT`, auch fuer eine fremde Organisation), ein
    schon eingetragener Ausgang (unveraendert zurueck, ohne Eintrag: `vertrag_weitergegeben` gibt einen
    weitergegebenen zurueck, `vertrag_weitergabe_abgelehnt` jeden mit Ausgang, denn der erste gilt), dann
    das Projekt (ohne `projekt_ref` `Gesperrt` mit `WEITERGABE_NICHT_NOETIG`), dann nur beim Weitergeben
    ein abgelehnter (`Gesperrt` mit `WEITERGABE_ABGELEHNT`), beim Ablehnen zuletzt der Grund (leer, kein
    Text oder nicht haltbar: `ValueError`, ein Fehler des Aufrufers). Zwei zugleich am selben Vertrag:
    einer traegt ein, der andere bekommt dessen Stand wie beim zweiten Aufruf.

    Reihenfolge der Fehler: `angebot_speichern` prueft, dass ein neuer Entwurf keine Version
    mitbringt (`Ungueltig`), dann die Kennung des Angebots (`NichtGefunden`), dann den Empfaenger:
    genau einer (`EMPFAENGER_GENAU_EINS`), am Kunden kein Sales-Kontakt (`KONTAKT_NUR_PROJEKT`), das
    Projekt und der Sales-Kontakt (je `Ungueltig`) und zuletzt, ob es den Kunden gibt
    (`NichtGefunden`); dann ob es noch ein Entwurf ist (`Gesperrt`), ob ein Agent einen
    Menschen-Entwurf aendern will (`Verboten`), ob die Version eine ganze Zahl ist (`Ungueltig`) und
    ob sie passt (`Gesperrt`); erst danach den Inhalt (`Ungueltig`: keine Preisliste fuer heute,
    Zeilen, Gueltigkeit). `angebot_senden` prueft die Kennung (`NichtGefunden`), gibt ein schon
    gesendetes unveraendert zurueck, weist ein verworfenes ab (`Gesperrt`), prueft dann, dass
    `version` und, bei einem Angebot an einen Kunden, `kunde_version` ganze Zahlen sind
    (`Ungueltig`), danach die Version des Entwurfs (`Gesperrt`), dann an der Stelle des Kunden den
    Empfaenger: bei einem Kunden keine Empfaenger-Felder (`Ungueltig`), den Kunden (`NichtGefunden`)
    und seine Version (`Gesperrt`); bei einem Projekt keine Kundenversion, den Namen und die
    Anschrift (je `Ungueltig`); dann die Preise gegen die geltende Fassung (`Ungueltig`) und zuletzt
    den Aussteller (`ValueError` oder `Ungueltig`). Erst wenn alles passt, zaehlt die Nummer hoch.

    `angebot_entscheiden` prueft die Kennung (`NichtGefunden`), gibt ein schon genau so
    entschiedenes Angebot unveraendert zurueck, weist jeden anderen Stand als `gesendet` ab
    (`Gesperrt`), prueft dann die Entscheidung, `ablauf_bestaetigt` (wahr oder falsch) und den
    Absagegrund (je `Ungueltig`) und zuletzt den Ablauf: Liegt der deutsche Geschaeftstag nach
    `gueltig_bis`, geht Annehmen nur mit `ablauf_bestaetigt=True`, sonst `Gesperrt` mit dem Tag, seit
    dem es abgelaufen ist; der Verlauf haelt das Annehmen nach Ablauf fest. Ablehnen braucht keine
    Bestaetigung. `angebot_zurueckziehen` prueft die Kennung, gibt ein schon zurueckgezogenes
    unveraendert zurueck (gleich mit welchem Grund), weist jeden anderen Stand als `gesendet` ab
    (`Gesperrt`) und prueft zuletzt den Grund (`Ungueltig`); danach laesst sich das Angebot weder
    entscheiden noch berichtigen, und die Nummer bleibt vergeben. `angebot_berichtigen` prueft die
    Kennung, weist jeden Stand ausser `angenommen` und `abgelehnt` ab (`Gesperrt`), dann ein Ziel
    ausser `angenommen`, `abgelehnt` und `gesendet` und ein Ziel gleich dem Stand (`Ungueltig`),
    `ablauf_bestaetigt` (wahr oder falsch, `Ungueltig`), dann den Grund (`Ungueltig`) und zuletzt den
    Ablauf: Berichtigen nach `angenommen` verlangt nach Ablauf dieselbe Bestaetigung wie das
    Entscheiden (sonst `Gesperrt` mit demselben Text), der Verlauf haelt es fest; nach `abgelehnt`
    und `gesendet` braucht es keine. Der Grund steht als `berichtigung_grund` am Angebot und ist bei
    `abgelehnt` zugleich der Absagegrund; `gesendet` hebt die Entscheidung auf, danach wird wieder
    nach den Regeln oben entschieden. Gruende sind getrimmt 1 bis `TEXT_MAX` Zeichen.

    Preisliste: `fassung_anlegen` legt eine neue Fassung an, die nach allen nicht verworfenen gilt
    (sonst `Ungueltig`). Mit `ersetzt` loest sie eine Fassung ab, die noch nicht gilt: zuerst die
    Kennung (`NichtGefunden`, auch fuer eine fremde), dann ob sie schon verworfen ist und ob ihr
    `gueltig_ab` nach dem deutschen Geschaeftstag liegt (je `Gesperrt`), danach die neue Fassung wie
    sonst, wobei die ersetzte nicht mitzaehlt. Die ersetzte bleibt mit `verworfen_am` stehen und gilt
    nie; die neue darf an jedem Tag beginnen, der nach allen anderen nicht verworfenen liegt, und laesst
    sich selbst wieder ersetzen, solange sie nicht gilt. Statt `fassung_angelegt` steht dann ein Eintrag
    `fassung_ersetzt` im Verlauf (Bezug die neue Fassung, alt und neu je `gueltig_ab`). Zwei, die
    dieselbe Fassung zugleich ersetzen: einer gewinnt, der andere bekommt `Gesperrt`. `fassungen`
    liefert auch die verworfenen, nach `gueltig_ab` und bei gleichem Tag in der Reihenfolge des
    Anlegens. `paket_ausblenden` prueft die Kennung (`NichtGefunden`) und blendet das Paket einmal aus
    (`paket_ausgeblendet`); ein schon ausgeblendetes kommt unveraendert zurueck. `pakete` liefert auch
    die ausgeblendeten.

    Texte mit einem NUL-Zeichen oder einem halben Ersatzzeichen (Surrogat) sind `Ungueltig`:
    Postgres kann sie nicht halten, und beide Speicher sollen dasselbe annehmen.

    Organisation, Urheber und `jetzt` setzt der Dienst, nicht ein Mensch. Ist einer davon falsch
    (Organisation oder Name und Kennung des Urhebers kein haltbarer Text, unbekannte Art, `jetzt`
    ohne Zeitzone), scheitert der Aufruf mit `ValueError`, zuerst und bevor etwas geschrieben
    wird. Jeder Zeitpunkt wird am Eingang auf UTC gebracht; was ein Schreiben zurueckgibt, was
    spaeter gelesen wird und der Verlauf tragen ihn in UTC. Faellt die Ablage selbst aus, kommt
    `Gestoert` mit festem Text.

    `angelegt_von` am Angebot ist `Urheber(name, art)` ohne Kennung, auch wenn der Anlegende eine
    traegt; die Kennung steht nur im Verlauf. `verlauf` liefert hoechstens `hoechstens` Eintraege
    (1 bis `VERLAUF_MAX`, sonst `Ungueltig`), die neuesten zuerst."""

    def fassungen(self, org: str) -> list[Fassung]: ...                 # nach gueltig_ab, auch verworfene
    def pakete(self, org: str) -> list[Paket]: ...                      # nach Name, auch ausgeblendete
    def kunden(self, org: str) -> list[Kunde]: ...                      # nach Rechnungsname
    def kunde(self, org: str, kunde_id: str) -> Kunde | None: ...
    def angebote(self, org: str) -> list[Angebot]: ...                  # neuestes zuerst
    def angebot(self, org: str, angebot_id: str) -> Angebot | None: ...
    def verlauf(self, org: str, hoechstens: int) -> list[VerlaufsEintrag]: ...   # neuester zuerst
    def vertraege(self, org: str) -> list[Vertrag]: ...                 # neuester zuerst
    def organisationen(self) -> list[str]: ...                          # mit Angebot oder Vertrag, sortiert
    def fassung_anlegen(self, org: str, gueltig_ab: date, positionen: Sequence[Position], urheber: Urheber,
                        jetzt: datetime, ersetzt: str | None = None) -> Fassung: ...
    def paket_anlegen(self, org: str, name: str, zeilen: Sequence[PaketZeile], urheber: Urheber,
                      jetzt: datetime) -> Paket: ...
    def paket_ausblenden(self, org: str, paket_id: str, urheber: Urheber, jetzt: datetime) -> Paket: ...
    def kunde_anlegen(self, org: str, rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str = "") -> Kunde: ...
    def kunde_aendern(self, org: str, kunde_id: str, version: int, rechnungsname: str, anschrift: str, mail: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str | None = None) -> Kunde: ...
    def angebot_speichern(self, org: str, angebot_id: str | None, version: int | None, kunde_id: str | None,
                          zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime, projekt_ref: str = "", kontakt_ref: str = "") -> Angebot: ...
    def angebot_senden(self, org: str, angebot_id: str, version: int, kunde_version: int | None, urheber: Urheber,
                       jetzt: datetime, empfaenger_name: str | None = None,
                       empfaenger_anschrift: str | None = None, aussteller: Aussteller | None = None) -> Angebot: ...
    def angebot_entscheiden(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt"], grund: str,
                            urheber: Urheber, jetzt: datetime, ablauf_bestaetigt: bool = False) -> Angebot: ...
    def angebot_verwerfen(self, org: str, angebot_id: str, urheber: Urheber, jetzt: datetime) -> Angebot: ...
    def angebot_zurueckziehen(self, org: str, angebot_id: str, grund: str, urheber: Urheber,
                              jetzt: datetime) -> Angebot: ...
    def angebot_berichtigen(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt", "gesendet"],
                            grund: str, urheber: Urheber, jetzt: datetime,
                            ablauf_bestaetigt: bool = False) -> Angebot: ...
    def vertrag_unterschreiben(self, org: str, angebot_id: str, rechnungsname: str | None, anschrift: str | None,
                               mail: str | None, steuernummer: str | None, urheber: Urheber,
                               jetzt: datetime) -> tuple[Vertrag, Kunde]: ...
    def vertrag_weitergegeben(self, org: str, vertrag_id: str, urheber: Urheber, jetzt: datetime) -> Vertrag: ...
    def vertrag_weitergabe_abgelehnt(self, org: str, vertrag_id: str, grund: str, urheber: Urheber,
                                     jetzt: datetime) -> Vertrag: ...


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
    if not _haltbar(wert):
        raise Ungueltig(f"{feld} enthält ein unzulässiges Zeichen.")
    getrimmt = wert.strip()
    if not minimum <= len(getrimmt) <= maximum:
        raise Ungueltig(f"{feld}: {minimum} bis {maximum} Zeichen.")
    return getrimmt


def _haltbar(text: str) -> bool:
    """Ohne NUL-Zeichen und als UTF-8 schreibbar (kein halbes Ersatzzeichen): so haelt Postgres ihn."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in text


def organisation_pruefen(org: object) -> str:
    """Die Organisation, ein haltbarer Text; sonst `ValueError` (ein Fehler des Aufrufers)."""
    if not isinstance(org, str) or not _haltbar(org):
        raise ValueError("Die Organisation muss ein Text ohne unzulässige Zeichen sein.")
    return org


def aufruf_pruefen(org: object, urheber: object, jetzt: object) -> datetime:
    """Prueft, was der Dienst jedem Schreiben mitgibt, und gibt `jetzt` in UTC zurueck. Jeder
    Fehler darin ist einer des Aufrufers: `ValueError`, nicht `Ungueltig`."""
    organisation_pruefen(org)
    if (not isinstance(urheber, Urheber) or not isinstance(urheber.name, str) or not _haltbar(urheber.name)
            or not isinstance(urheber.kennung, str) or not _haltbar(urheber.kennung)
            or urheber.art not in get_args(HandelndeArt)):
        raise ValueError("Der Urheber braucht Name und Kennung ohne unzulässige Zeichen und eine bekannte Art.")
    if not isinstance(jetzt, datetime) or jetzt.tzinfo is None or jetzt.utcoffset() is None:
        raise ValueError("Der Zeitpunkt braucht eine Zeitzone.")
    return jetzt.astimezone(timezone.utc)


def _name(wert: object, feld: str = "Name") -> str:
    return _text(wert, feld, 1, NAME_MAX)


def _datum(tag: date) -> str:
    """Ein Tag, wie er in Meldungen und im Verlauf steht: TT.MM.JJJJ."""
    return tag.strftime("%d.%m.%Y")


def _bestaetigung(ablauf_bestaetigt: object) -> bool:
    """Die Bestaetigung des Ablaufs, ein echter Wahrheitswert; sonst `Ungueltig`."""
    if not isinstance(ablauf_bestaetigt, bool):
        raise Ungueltig("Die Bestätigung des Ablaufs ist wahr oder falsch.")
    return ablauf_bestaetigt


def _annehmen_nach_ablauf(a: Angebot, jetzt: datetime, ablauf_bestaetigt: bool) -> date | None:
    """Vor jedem Annehmen, durch Entscheiden wie durch Berichtigen: Liegt der deutsche Geschaeftstag
    nach `gueltig_bis`, nur mit Bestaetigung, sonst `Gesperrt`. Gibt `gueltig_bis` zurueck, wenn
    nach Ablauf angenommen wird, sonst None."""
    bis = a.gueltig_bis
    if bis is None or geschaeftstag(jetzt) <= bis:
        return None
    if not ablauf_bestaetigt:
        raise Gesperrt(f"Das Angebot ist seit dem {_datum(bis + timedelta(days=1))} abgelaufen. "
                       "Annehmen nur nach Bestätigung.")
    return bis


def _angenommen_text(bis: date | None) -> str:
    """Wie das Annehmen im Verlauf steht, nach Ablauf mit dem letzten gueltigen Tag."""
    return "angenommen" if bis is None else f"angenommen nach Ablauf (gültig bis {_datum(bis)})"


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


def _empfaenger_des_entwurfs(kunde_id: object, projekt_ref: object, kontakt_ref: object) -> tuple[str, str]:
    """Genau ein Kunde (`kunde_id` nicht None) oder ein Projekt (`projekt_ref` nicht leer), den
    Sales-Kontakt nur am Projekt; sonst `Ungueltig`. Gibt Projekt und Sales-Kontakt zurueck, wie sie
    gespeichert werden (am Kunden beide leer). Ob es den Kunden gibt, prueft der Schritt danach."""
    an_kunde, an_projekt = kunde_id is not None, projekt_ref != ""
    if an_kunde == an_projekt:
        raise Ungueltig(EMPFAENGER_GENAU_EINS)
    if an_kunde:
        if kontakt_ref != "":
            raise Ungueltig(KONTAKT_NUR_PROJEKT)
        return "", ""
    if not isinstance(projekt_ref, str) or _PROJEKT.fullmatch(projekt_ref) is None:
        raise Ungueltig(PROJEKT_UNGUELTIG)
    return projekt_ref, _text(kontakt_ref, "Kontakt", 0, KONTAKT_REF_MAX)


def _empfaenger_des_projekts(kunde_version: object, name: object, anschrift: object) -> tuple[str, str]:
    """Beim Senden an ein Projekt: keine Kundenversion, ein Name und eine Anschrift (None gilt als
    leer); sonst `Ungueltig`. Gibt beide getrimmt zurueck."""
    if kunde_version is not None:
        raise Ungueltig(_KEINE_KUNDENVERSION)
    if name is None or (isinstance(name, str) and not name.strip()):
        raise Ungueltig(EMPFAENGER_FEHLT)
    return _name(name, "Empfänger"), _text("" if anschrift is None else anschrift, "Anschrift", 0, TEXT_MAX)


def _aussteller(wert: object) -> Aussteller:
    """Der Aussteller, den das Angebot beim Senden festhaelt, unveraendert. Fehlt er oder ein Feld, ist das
    ein Fehler des Aufrufers (`ValueError`); was am Angebot keinen Platz hat, ist `Ungueltig`. Kein Text
    nennt einen Wert."""
    if not isinstance(wert, Aussteller):
        raise ValueError(AUSSTELLER_FEHLT)
    felder = {feld: getattr(wert, feld) for feld in AUSSTELLER_MAX}
    if not all(isinstance(text, str) for text in felder.values()):
        raise ValueError(AUSSTELLER_FEHLT)
    if any(not _haltbar(text) or _STEUERZEICHEN.search(text) for text in felder.values()):
        raise Ungueltig(FIRMENDATEN_ZEICHEN)
    if not wert.name.strip():
        raise Ungueltig(FIRMENDATEN_OHNE_NAMEN)
    if any(len(text) > AUSSTELLER_MAX[feld] for feld, text in felder.items()):
        raise Ungueltig(FIRMENDATEN_ZU_LANG)
    return wert


def _liste_am(fassungen: Sequence[Fassung], tag: date) -> dict[str, Position] | None:
    f = gueltige_fassung(fassungen, tag)
    return None if f is None else {p.schluessel: p for p in f.positionen}


# --- Schritte, ohne Zustand ----------------------------------------------------------------
# Jeder schreibende Aufruf laedt den Stand, ruft seinen Schritt und haelt fest, was der Schritt
# zurueckgibt: das neue oder unveraenderte Objekt und den Verlaufseintrag. Ohne Eintrag aendert
# sich nichts. Neue Kennungen sind uuid4 als 32 Hex-Zeichen.

@dataclass(frozen=True)
class Eintrag:
    """Ein Verlaufseintrag ohne Kennung, Zeit und Urheber; die setzt der Speicher."""

    art: str
    bezug: str
    alt: str
    neu: str


def verlauf_grenze(hoechstens: object) -> int:
    """Wie viele Eintraege `verlauf` liefert: 1 bis VERLAUF_MAX, sonst `Ungueltig`."""
    zahl = _ganze_zahl(hoechstens, "hoechstens")
    if not 1 <= zahl <= VERLAUF_MAX:
        raise Ungueltig(f"Verlauf: 1 bis {VERLAUF_MAX} Einträge.")
    return zahl


def neue_fassung(vorhandene: Sequence[Fassung], gueltig_ab: date, positionen: Sequence[Position],
                 jetzt: datetime, ersetzt: object = None) -> tuple[Fassung, Eintrag, Fassung | None]:
    """`vorhandene` sind alle Fassungen der Organisation, auch verworfene. Gibt die neue Fassung, den
    Eintrag und, mit `ersetzt`, die ersetzte Fassung als verworfen zurueck (sonst None)."""
    alt = None
    if ersetzt is not None:
        alt = next((f for f in vorhandene if isinstance(ersetzt, str) and f.id == ersetzt), None)
        if alt is None:
            raise NichtGefunden(FASSUNG_FEHLT)
        if alt.verworfen_am is not None:
            raise Gesperrt(FASSUNG_VERWORFEN)
        if alt.gueltig_ab <= geschaeftstag(jetzt):
            raise Gesperrt(FASSUNG_GILT_SCHON)
    if type(gueltig_ab) is not date:        # ein datetime ist auch ein date, gilt hier aber nicht
        raise Ungueltig("gueltig_ab muss ein Datum sein.")
    if gueltig_ab > geschaeftstag(jetzt) + timedelta(days=VORLAUF_TAGE_MAX):
        raise Ungueltig("Gültig ab: höchstens ein Jahr im Voraus.")
    if any(f.gueltig_ab >= gueltig_ab for f in vorhandene if f.verworfen_am is None and f is not alt):
        raise Ungueltig(FASSUNG_ZU_FRUEH)
    geprueft = tuple(_position(p) for p in _anzahl(positionen, "Positionen", MAX_POSITIONEN))
    schluessel = [p.schluessel for p in geprueft]
    if len(set(schluessel)) != len(schluessel):
        raise Ungueltig(SCHLUESSEL_DOPPELT)
    f = Fassung(uuid.uuid4().hex, gueltig_ab, geprueft, jetzt)
    if alt is None:
        return f, Eintrag("fassung_angelegt", f.id, "", gueltig_ab.isoformat()), None
    return (f, Eintrag("fassung_ersetzt", f.id, alt.gueltig_ab.isoformat(), gueltig_ab.isoformat()),
            dataclasses.replace(alt, verworfen_am=jetzt))


def neues_paket(fassungen: Sequence[Fassung], name: str, zeilen: Sequence[PaketZeile],
                jetzt: datetime) -> tuple[Paket, Eintrag]:
    name = _name(name)
    liste = _liste_am(fassungen, geschaeftstag(jetzt))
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
    return p, Eintrag("paket_angelegt", p.id, "", name)


def ausgeblendetes_paket(p: Paket | None, jetzt: datetime) -> tuple[Paket, Eintrag | None]:
    """`p` ist das Paket zur Kennung, None wenn es keins gibt. Einmal ausgeblendet, bleibt es so."""
    if p is None:
        raise NichtGefunden(PAKET_FEHLT)
    if p.ausgeblendet_am is not None:
        return p, None
    a = dataclasses.replace(p, ausgeblendet_am=jetzt)
    return a, Eintrag("paket_ausgeblendet", a.id, "", a.name)


def neuer_kunde(rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str, steuernummer: str,
                belegt: Callable[[str], bool]) -> tuple[Kunde, Eintrag]:
    """`belegt(kontakt_ref)` sagt, ob ein Kunde der Organisation den Sales-Kontakt schon traegt.
    Gefragt wird erst, wenn der Inhalt stimmt, und nur bei einem nicht leeren Kontakt."""
    k = Kunde(
        id=uuid.uuid4().hex,
        rechnungsname=_name(rechnungsname, "Rechnungsname"),
        anschrift=_text(anschrift, "Anschrift", 0, TEXT_MAX),
        mail=_mail(mail),
        kontakt_ref=_text(kontakt_ref, "Kontakt", 0, KONTAKT_REF_MAX),
        steuernummer=_text(steuernummer, "Steuernummer", 0, STEUERNUMMER_MAX),
    )
    if k.kontakt_ref and belegt(k.kontakt_ref):
        raise Gesperrt(KONTAKT_BELEGT)
    return k, Eintrag("kunde_angelegt", k.id, "", k.rechnungsname)


def geaenderter_kunde(alt: Kunde | None, version: int, rechnungsname: str, anschrift: str,
                      mail: str, steuernummer: str | None = None) -> tuple[Kunde, Eintrag | None]:
    """`alt` ist der Kunde zur Kennung, None wenn es ihn nicht gibt; `version` die Version, die der
    Aufrufer gesehen hat. `steuernummer=None` behaelt die vorhandene, "" loescht sie."""
    if alt is None:
        raise NichtGefunden(KUNDE_FEHLT)
    if _ganze_zahl(version, "Version") != alt.version:
        raise Gesperrt(_KUNDE_GEAENDERT)
    neu = dataclasses.replace(
        alt,
        rechnungsname=_name(rechnungsname, "Rechnungsname"),
        anschrift=_text(anschrift, "Anschrift", 0, TEXT_MAX),
        mail=_mail(mail),
        steuernummer=(alt.steuernummer if steuernummer is None
                      else _text(steuernummer, "Steuernummer", 0, STEUERNUMMER_MAX)),
    )
    if neu == alt:
        return alt, None
    neu = dataclasses.replace(neu, version=alt.version + 1)
    return neu, Eintrag("kunde_geaendert", alt.id, alt.rechnungsname, neu.rechnungsname)


def gespeicherter_entwurf(angebot_id: str | None, alt: Angebot | None, version: int | None, kunde_bekannt: bool,
                          kunde_id: str | None, zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime, fassungen: Sequence[Fassung], projekt_ref: str = "",
                          kontakt_ref: str = "") -> tuple[Angebot, Eintrag | None]:
    """`alt` ist das Angebot zu `angebot_id`, None wenn es keins gibt; `kunde_bekannt` sagt, ob es
    den Kunden in dieser Organisation gibt (bei einem Angebot an ein Projekt ohne Bedeutung)."""
    if angebot_id is None and version is not None:
        raise Ungueltig("Ein neuer Entwurf hat noch keine Version.")
    if angebot_id is not None and alt is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    projekt, kontakt = _empfaenger_des_entwurfs(kunde_id, projekt_ref, kontakt_ref)
    if kunde_id is not None and not kunde_bekannt:
        raise NichtGefunden(KUNDE_FEHLT)
    if alt is not None and alt.stand != "entwurf":
        raise Gesperrt("Nur ein Entwurf lässt sich ändern.")
    if alt is not None and alt.von_mensch_bearbeitet and urheber.art != "mensch":
        raise Verboten(MENSCHEN_ENTWURF)
    if alt is not None and _ganze_zahl(version, "Version") != alt.version:
        raise Gesperrt(_ENTWURF_GESPEICHERT)
    liste = _liste_am(fassungen, geschaeftstag(jetzt))
    if liste is None:
        raise Ungueltig("Heute gilt keine Preisliste.")
    neue_zeilen = tuple(_zeile(e, liste) for e in _anzahl(zeilen, "Zeilen", MAX_ZEILEN))
    if (not isinstance(gueltig_tage, int) or isinstance(gueltig_tage, bool)
            or not GUELTIG_TAGE_MIN <= gueltig_tage <= GUELTIG_TAGE_MAX):
        raise Ungueltig(f"Gültigkeit: {GUELTIG_TAGE_MIN} bis {GUELTIG_TAGE_MAX} Tage.")
    mensch = urheber.art == "mensch"
    if alt is None:
        a = Angebot(uuid.uuid4().hex, kunde_id, "entwurf", neue_zeilen, gueltig_tage, jetzt,
                    von_mensch_bearbeitet=mensch, angelegt_von=Urheber(urheber.name, urheber.art),
                    projekt_ref=projekt, kontakt_ref=kontakt)
        return a, Eintrag("angebot_angelegt", a.id, "", euro(summe(a.zeilen)))
    inhalt = dataclasses.replace(alt, kunde_id=kunde_id, projekt_ref=projekt, kontakt_ref=kontakt,
                                 zeilen=neue_zeilen, gueltig_tage=gueltig_tage)
    if inhalt == alt:
        # Nichts geaendert: keine neue Version. Uebernimmt ein Mensch damit zum ersten Mal einen
        # Entwurf, den bisher nur der Agent gespeichert hat, merkt sich der Entwurf das, und es
        # steht als einziger Eintrag im Verlauf.
        if mensch and not alt.von_mensch_bearbeitet:
            return (dataclasses.replace(alt, von_mensch_bearbeitet=True),
                    Eintrag("angebot_uebernommen", alt.id, "", euro(summe(alt.zeilen))))
        return alt, None
    a = dataclasses.replace(inhalt, version=alt.version + 1, von_mensch_bearbeitet=alt.von_mensch_bearbeitet or mensch)
    return a, Eintrag("angebot_geaendert", a.id, euro(summe(alt.zeilen)), euro(summe(a.zeilen)))


def gesendetes_angebot(a: Angebot | None, version: int, kunde_version: int | None,
                       kunde_von: Callable[[str], Kunde | None], fassungen: Sequence[Fassung],
                       zaehlen: Callable[[int], int], jetzt: datetime, empfaenger_name: str | None = None,
                       empfaenger_anschrift: str | None = None,
                       aussteller: Aussteller | None = None) -> tuple[Angebot, Eintrag | None]:
    """Schreibt den Entwurf fest. `kunde_von(kunde_id)` liest den Kunden erst, wenn er gebraucht
    wird (nie bei einem Angebot an ein Projekt); `zaehlen(jahr)` zaehlt die Nummer des Jahres hoch
    und gibt sie, erst wenn alles passt. Den `aussteller` braucht nur ein Entwurf."""
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if a.stand in FESTGESCHRIEBEN:
        return a, None
    if a.stand != "entwurf":
        raise Gesperrt("Ein verworfenes Angebot lässt sich nicht senden.")
    _ganze_zahl(version, "Version")
    if a.kunde_id is not None:
        _ganze_zahl(kunde_version, "Kundenversion")
    if version != a.version:
        raise Gesperrt(_ENTWURF_GEAENDERT)
    if a.kunde_id is None:
        name, anschrift = _empfaenger_des_projekts(kunde_version, empfaenger_name, empfaenger_anschrift)
    else:
        if empfaenger_name is not None or empfaenger_anschrift is not None:
            raise Ungueltig(EMPFAENGER_AUS_KUNDE)
        kunde = kunde_von(a.kunde_id)
        if kunde is None:
            raise NichtGefunden(KUNDE_FEHLT)
        if kunde_version != kunde.version:
            raise Gesperrt(_KUNDE_GEAENDERT)
        name, anschrift = kunde.rechnungsname, kunde.anschrift
    tag = geschaeftstag(jetzt)
    liste = _liste_am(fassungen, tag) or {}
    for z in a.zeilen:
        pos = liste.get(z.schluessel)
        if pos is None or pos.preis_cent != z.listenpreis_cent:
            raise Ungueltig(_PREISLISTE_GEAENDERT)
    abbild = _aussteller(aussteller)
    g = dataclasses.replace(
        a,
        stand="gesendet",
        nummer=nummer(tag.year, zaehlen(tag.year)),
        gesendet_am=jetzt,
        gueltig_bis=tag + timedelta(days=a.gueltig_tage),
        empfaenger_name=name,
        empfaenger_anschrift=anschrift,
        aussteller=abbild,
    )
    return g, Eintrag("angebot_gesendet", g.id, "entwurf", g.nummer or "")


def entschiedenes_angebot(a: Angebot | None, stand: Literal["angenommen", "abgelehnt"], grund: str,
                          jetzt: datetime, ablauf_bestaetigt: bool = False) -> tuple[Angebot, Eintrag | None]:
    """Annehmen nach Ablauf (deutscher Geschaeftstag nach `gueltig_bis`) nur mit `ablauf_bestaetigt`."""
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if stand in _ENTSCHEIDUNGEN and a.stand == stand:
        return a, None
    if a.stand != "gesendet":
        raise Gesperrt("Entscheiden lässt sich nur ein gesendetes Angebot.")
    if stand not in _ENTSCHEIDUNGEN:
        raise Ungueltig("Entscheidung ist angenommen oder abgelehnt.")
    bestaetigt = _bestaetigung(ablauf_bestaetigt)
    if stand == "abgelehnt":
        absage = _text(grund, "Grund", 1, TEXT_MAX)
        neu = f"abgelehnt: {absage}"
    else:
        absage = ""
        neu = _angenommen_text(_annehmen_nach_ablauf(a, jetzt, bestaetigt))
    e = dataclasses.replace(a, stand=stand, entschieden_am=jetzt, absage_grund=absage)
    return e, Eintrag("angebot_entschieden", e.id, "gesendet", neu)


def verworfenes_angebot(a: Angebot | None) -> tuple[Angebot, Eintrag | None]:
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if a.stand == "verworfen":
        return a, None
    if a.stand != "entwurf":
        raise Gesperrt("Verwerfen lässt sich nur ein Entwurf.")
    v = dataclasses.replace(a, stand="verworfen")
    return v, Eintrag("angebot_verworfen", v.id, "entwurf", "verworfen")


def zurueckgezogenes_angebot(a: Angebot | None, grund: str, jetzt: datetime) -> tuple[Angebot, Eintrag | None]:
    """Zieht ein gesendetes Angebot zurueck, auch wenn es als abgelaufen angezeigt wird. Danach ist
    es endgueltig; die Nummer bleibt vergeben."""
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if a.stand == "zurueckgezogen":
        return a, None
    if a.stand != "gesendet":
        raise Gesperrt(NUR_GESENDETES_ZURUECKZIEHEN)
    getrimmt = _text(grund, "Grund", 1, TEXT_MAX)
    z = dataclasses.replace(a, stand="zurueckgezogen", zurueckgezogen_am=jetzt, rueckzug_grund=getrimmt)
    return z, Eintrag("angebot_zurueckgezogen", z.id, "gesendet", f"zurückgezogen: {getrimmt}")


def berichtigtes_angebot(a: Angebot | None, stand: Literal["angenommen", "abgelehnt", "gesendet"], grund: str,
                         jetzt: datetime, ablauf_bestaetigt: bool = False, *,
                         hat_vertrag: bool = False) -> tuple[Angebot, Eintrag | None]:
    """Berichtigt eine Entscheidung: zur anderen Entscheidung oder zurueck nach `gesendet` (aufheben).
    Nach `angenommen` gilt nach Ablauf dieselbe Bestaetigung wie beim Entscheiden. `hat_vertrag` sagt,
    ob es zum Angebot einen Vertrag gibt; dann ist es endgueltig."""
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if hat_vertrag:
        raise Gesperrt(VERTRAG_SPERRT)
    if a.stand not in _ENTSCHEIDUNGEN:
        raise Gesperrt(NUR_ENTSCHEIDUNG_BERICHTIGEN)
    if stand not in _BERICHTIGUNGEN:
        raise Ungueltig("Berichtigen geht nach angenommen, abgelehnt oder gesendet.")
    if stand == a.stand:
        raise Ungueltig(f"Das Angebot ist schon {a.stand}.")
    bestaetigt = _bestaetigung(ablauf_bestaetigt)
    getrimmt = _text(grund, "Grund", 1, TEXT_MAX)
    neu = _angenommen_text(_annehmen_nach_ablauf(a, jetzt, bestaetigt)) if stand == "angenommen" else stand
    b = dataclasses.replace(
        a,
        stand=stand,
        entschieden_am=None if stand == "gesendet" else jetzt,
        absage_grund=getrimmt if stand == "abgelehnt" else "",
        berichtigung_grund=getrimmt,
    )
    return b, Eintrag("angebot_berichtigt", b.id, a.stand, f"{neu}: {getrimmt}")


def _oder_leer(wert: str | None) -> str:
    return "" if wert is None else wert


def neuer_vertrag(a: Angebot | None, vorhanden: tuple[Vertrag, Kunde] | None,
                  fester_kunde: Callable[[Angebot], Kunde | None], rechnungsname: str | None,
                  anschrift: str | None, mail: str | None, steuernummer: str | None, urheber: Urheber,
                  jetzt: datetime) -> tuple[Vertrag, Kunde, Eintrag | None, Eintrag | None]:
    """„Vertrag unterschrieben“. `vorhanden` ist der Vertrag zum Angebot mit seinem Kunden, None wenn es
    keinen gibt; `fester_kunde(a)` liest den Kunden, der zum Angebot schon feststeht (der Kunde des
    Angebots oder einer mit demselben nicht leeren Sales-Kontakt), erst wenn er gebraucht wird.

    Gibt Vertrag und Kunde zurueck, dazu den Eintrag fuer einen neuen Kunden (None, wenn er schon
    feststand: dann wird kein Kunde geschrieben) und den Eintrag des Vertrags (None, wenn es den Vertrag
    schon gab: dann aendert sich nichts)."""
    if urheber.art != "mensch":
        raise Verboten(NUR_MENSCH_VERTRAG)
    if a is None:
        raise NichtGefunden(ANGEBOT_FEHLT)
    if vorhanden is not None:
        return vorhanden[0], vorhanden[1], None, None
    if a.stand != "angenommen":
        raise Gesperrt(NUR_ANGENOMMENES)
    kunde, kunde_eintrag = fester_kunde(a), None
    if kunde is not None:
        if (rechnungsname, anschrift, mail, steuernummer) != (None, None, None, None):
            raise Ungueltig(KUNDE_STEHT_FEST)
    elif a.kunde_id is not None:            # kommt nicht vor: der Kunde eines Angebots bleibt bestehen
        raise NichtGefunden(KUNDE_FEHLT)
    else:
        # Was der Mensch nicht angibt (None), kommt aus dem festgeschriebenen Empfaenger des Angebots;
        # Angegebenes gilt, auch ein leerer Name (dann RECHNUNGSNAME_FEHLT).
        if rechnungsname is None:
            rechnungsname = a.empfaenger_name
        if anschrift is None:
            anschrift = a.empfaenger_anschrift
        if rechnungsname is None or (isinstance(rechnungsname, str) and not rechnungsname.strip()):
            raise Ungueltig(RECHNUNGSNAME_FEHLT)
        # Belegt ist der Sales-Kontakt hier nicht: `fester_kunde` hat ihn eben gesucht. Legt ein anderer
        # ihn zugleich an, haelt die Datenbank ihn eindeutig (Gesperrt mit BELEGT).
        kunde, kunde_eintrag = neuer_kunde(rechnungsname, _oder_leer(anschrift), _oder_leer(mail), a.kontakt_ref,
                                           _oder_leer(steuernummer), lambda _kontakt: False)
    v = Vertrag(uuid.uuid4().hex, a.id, kunde.id, jetzt, Urheber(urheber.name, urheber.art))
    return v, kunde, kunde_eintrag, Eintrag("vertrag_unterschrieben", v.id, a.nummer or "", kunde.rechnungsname)


def _zum_projekt(v: Vertrag | None, a: Angebot | None) -> tuple[Vertrag, Angebot]:
    """Kennung und Projekt eines Vertrags, den es weiterzugeben gilt, in dieser Reihenfolge geprueft."""
    if v is None:
        raise NichtGefunden(VERTRAG_FEHLT)
    if a is None or not a.projekt_ref:      # ohne Angebot kommt nicht vor: der Fremdschluessel haelt es
        raise Gesperrt(WEITERGABE_NICHT_NOETIG)
    return v, a


def _ausgang_am(v: Vertrag, jetzt: datetime) -> datetime:
    """Der Zeitpunkt eines Ausgangs: `jetzt`, aber nie vor der Unterschrift (eine nachgehende Uhr)."""
    return max(jetzt, v.unterschrieben_am)


def weitergegebener_vertrag(v: Vertrag | None, a: Angebot | None,
                            jetzt: datetime) -> tuple[Vertrag, Eintrag | None]:
    """Die Weitergabe an Auftraege ist gelungen. `a` ist das Angebot des Vertrags. Gibt den Vertrag mit
    `weitergegeben_am` zurueck und den Eintrag; ist er schon weitergegeben, ihn unveraendert ohne Eintrag."""
    if v is not None and v.weitergegeben_am is not None:
        return v, None
    v, a = _zum_projekt(v, a)
    if v.weitergabe_abgelehnt_am is not None:
        raise Gesperrt(WEITERGABE_ABGELEHNT)
    w = dataclasses.replace(v, weitergegeben_am=_ausgang_am(v, jetzt))
    return w, Eintrag("vertrag_weitergegeben", v.id, a.nummer or "", a.projekt_ref)


def _grund(grund: object) -> str:
    """Der Grund einer Ablehnung, wie ihn der Dienst von Auftraege weitergibt: getrimmt, auf
    `WEITERGABE_GRUND_MAX` Zeichen gekuerzt. Leer, kein Text oder nicht haltbar ist ein Fehler des
    Aufrufers (`ValueError`), keine Eingabe eines Menschen."""
    if not isinstance(grund, str) or not _haltbar(grund) or not grund.strip():
        raise ValueError("Der Grund der Ablehnung muss ein nicht leerer Text ohne unzulässige Zeichen sein.")
    return grund.strip()[:WEITERGABE_GRUND_MAX].rstrip()


def abgelehnter_vertrag(v: Vertrag | None, a: Angebot | None, grund: str,
                        jetzt: datetime) -> tuple[Vertrag, Eintrag | None]:
    """Auftraege hat die Weitergabe endgueltig abgelehnt. Gibt den Vertrag mit Zeitpunkt und Grund der
    Ablehnung zurueck und den Eintrag; hat er schon einen Ausgang (abgelehnt oder weitergegeben), ihn
    unveraendert ohne Eintrag: Der erste Ausgang gilt."""
    if v is not None and (v.weitergegeben_am is not None or v.weitergabe_abgelehnt_am is not None):
        return v, None
    v, a = _zum_projekt(v, a)
    x = dataclasses.replace(v, weitergabe_abgelehnt_am=_ausgang_am(v, jetzt), weitergabe_abgelehnt_grund=_grund(grund))
    return x, Eintrag("vertrag_weitergabe_abgelehnt", v.id, a.nummer or "", a.projekt_ref)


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
    vertraege: dict[str, Vertrag] = field(default_factory=dict)    # Kennung des Angebots -> Vertrag

    def kunde_mit_kontakt(self, kontakt_ref: str) -> Kunde | None:
        return next((k for k in self.kunden.values() if kontakt_ref and k.kontakt_ref == kontakt_ref), None)


class SpeicherImGedaechtnis:
    """Speicher im Arbeitsspeicher. Ein Schloss um jeden Aufruf; Listen sind frische Kopien."""

    def __init__(self) -> None:
        self._schloss = threading.Lock()
        self._orgs: dict[str, _Daten] = {}

    # -- lesen --

    def _lesen(self, org: str) -> _Daten:
        return self._orgs.get(org) or _Daten()

    def fassungen(self, org: str) -> list[Fassung]:
        organisation_pruefen(org)
        with self._schloss:
            return sorted(self._lesen(org).fassungen, key=lambda f: f.gueltig_ab)

    def pakete(self, org: str) -> list[Paket]:
        organisation_pruefen(org)
        with self._schloss:
            return sorted(self._lesen(org).pakete, key=lambda p: p.name.casefold())

    def kunden(self, org: str) -> list[Kunde]:
        organisation_pruefen(org)
        with self._schloss:
            return sorted(self._lesen(org).kunden.values(), key=lambda k: k.rechnungsname.casefold())

    def kunde(self, org: str, kunde_id: str) -> Kunde | None:
        organisation_pruefen(org)
        with self._schloss:
            return self._lesen(org).kunden.get(kunde_id)

    def angebote(self, org: str) -> list[Angebot]:
        """Neuestes zuerst; bei gleicher Zeit das zuletzt angelegte zuerst."""
        organisation_pruefen(org)
        with self._schloss:
            juengste_zuerst = list(reversed(self._lesen(org).angebote.values()))
            return sorted(juengste_zuerst, key=lambda a: a.angelegt_am, reverse=True)

    def angebot(self, org: str, angebot_id: str) -> Angebot | None:
        organisation_pruefen(org)
        with self._schloss:
            return self._lesen(org).angebote.get(angebot_id)

    def verlauf(self, org: str, hoechstens: int) -> list[VerlaufsEintrag]:
        """Zuletzt angehaengt zuerst, unabhaengig von der Zeit; hoechstens `hoechstens` Eintraege."""
        organisation_pruefen(org)
        anzahl = verlauf_grenze(hoechstens)
        with self._schloss:
            eintraege = self._lesen(org).eintraege
            return list(reversed(eintraege[-anzahl:]))

    def vertraege(self, org: str) -> list[Vertrag]:
        """Neuester zuerst; bei gleicher Zeit der zuletzt eingetragene zuerst."""
        organisation_pruefen(org)
        with self._schloss:
            juengste_zuerst = list(reversed(self._lesen(org).vertraege.values()))
            return sorted(juengste_zuerst, key=lambda v: v.unterschrieben_am, reverse=True)

    def organisationen(self) -> list[str]:
        """Jede Organisation mit mindestens einem Angebot oder Vertrag, sortiert. Fuer den Nachholer, der jede
        fuer sich bearbeitet; Preisliste und Kunden allein zaehlen nicht."""
        with self._schloss:
            return sorted(org for org, d in self._orgs.items() if d.angebote or d.vertraege)

    # -- schreiben --

    def _daten(self, org: str) -> _Daten:
        return self._orgs.setdefault(org, _Daten())

    @staticmethod
    def _eintragen(d: _Daten, jetzt: datetime, urheber: Urheber, e: Eintrag) -> None:
        d.eintraege.append(VerlaufsEintrag(uuid.uuid4().hex, jetzt, urheber, e.art, e.bezug, e.alt, e.neu))

    def fassung_anlegen(self, org: str, gueltig_ab: date, positionen: Sequence[Position], urheber: Urheber,
                        jetzt: datetime, ersetzt: str | None = None) -> Fassung:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            f, e, verworfen = neue_fassung(d.fassungen, gueltig_ab, positionen, jetzt, ersetzt)
            if verworfen is not None:
                d.fassungen = [verworfen if x.id == verworfen.id else x for x in d.fassungen]
            d.fassungen.append(f)
            self._eintragen(d, jetzt, urheber, e)
            return f

    def paket_anlegen(self, org: str, name: str, zeilen: Sequence[PaketZeile], urheber: Urheber,
                      jetzt: datetime) -> Paket:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            p, e = neues_paket(d.fassungen, name, zeilen, jetzt)
            d.pakete.append(p)
            self._eintragen(d, jetzt, urheber, e)
            return p

    def paket_ausblenden(self, org: str, paket_id: str, urheber: Urheber, jetzt: datetime) -> Paket:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            p, e = ausgeblendetes_paket(next((x for x in d.pakete if x.id == paket_id), None), jetzt)
            if e is not None:
                d.pakete = [p if x.id == p.id else x for x in d.pakete]
                self._eintragen(d, jetzt, urheber, e)
            return p

    def kunde_anlegen(self, org: str, rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str = "") -> Kunde:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            k, e = neuer_kunde(rechnungsname, anschrift, mail, kontakt_ref, steuernummer,
                               lambda kontakt: d.kunde_mit_kontakt(kontakt) is not None)
            d.kunden[k.id] = k
            self._eintragen(d, jetzt, urheber, e)
            return k

    def kunde_aendern(self, org: str, kunde_id: str, version: int, rechnungsname: str, anschrift: str, mail: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str | None = None) -> Kunde:
        """Aendert den Kunden in der `version`, die der Aufrufer gesehen hat."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            k, e = geaenderter_kunde(d.kunden.get(kunde_id), version, rechnungsname, anschrift, mail, steuernummer)
            if e is not None:
                d.kunden[k.id] = k
                self._eintragen(d, jetzt, urheber, e)
            return k

    def angebot_speichern(self, org: str, angebot_id: str | None, version: int | None, kunde_id: str | None,
                          zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime, projekt_ref: str = "", kontakt_ref: str = "") -> Angebot:
        """Legt mit `angebot_id=None` und `version=None` einen Entwurf an; sonst aendert es den
        Entwurf in der `version`, die der Aufrufer gesehen hat."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            alt = None if angebot_id is None else d.angebote.get(angebot_id)
            a, e = gespeicherter_entwurf(angebot_id, alt, version, kunde_id in d.kunden, kunde_id, zeilen,
                                         gueltig_tage, urheber, jetzt, d.fassungen, projekt_ref, kontakt_ref)
            if e is not None:
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, e)
            return a

    def angebot_senden(self, org: str, angebot_id: str, version: int, kunde_version: int | None, urheber: Urheber,
                       jetzt: datetime, empfaenger_name: str | None = None,
                       empfaenger_anschrift: str | None = None, aussteller: Aussteller | None = None) -> Angebot:
        """Schreibt den Entwurf in der `version` fest, die der Aufrufer gesehen hat, an den Kunden in
        der `kunde_version`, die er gesehen hat, oder an den genannten Empfaenger eines Projekts, und haelt
        den `aussteller` fest. Ein schon gesendetes Angebot kommt unveraendert zurueck, gleich welche
        Versionen und Angaben."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)

            def zaehlen(jahr: int) -> int:
                d.zaehler[jahr] = d.zaehler.get(jahr, 0) + 1
                return d.zaehler[jahr]

            g, e = gesendetes_angebot(d.angebote.get(angebot_id), version, kunde_version, d.kunden.get,
                                      d.fassungen, zaehlen, jetzt, empfaenger_name, empfaenger_anschrift, aussteller)
            if e is not None:
                d.angebote[g.id] = g
                self._eintragen(d, jetzt, urheber, e)
            return g

    def angebot_entscheiden(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt"], grund: str,
                            urheber: Urheber, jetzt: datetime, ablauf_bestaetigt: bool = False) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            a, e = entschiedenes_angebot(d.angebote.get(angebot_id), stand, grund, jetzt, ablauf_bestaetigt)
            if e is not None:
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, e)
            return a

    def angebot_verwerfen(self, org: str, angebot_id: str, urheber: Urheber, jetzt: datetime) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            a, e = verworfenes_angebot(d.angebote.get(angebot_id))
            if e is not None:
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, e)
            return a

    def angebot_zurueckziehen(self, org: str, angebot_id: str, grund: str, urheber: Urheber,
                              jetzt: datetime) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            a, e = zurueckgezogenes_angebot(d.angebote.get(angebot_id), grund, jetzt)
            if e is not None:
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, e)
            return a

    def angebot_berichtigen(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt", "gesendet"],
                            grund: str, urheber: Urheber, jetzt: datetime,
                            ablauf_bestaetigt: bool = False) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            alt = d.angebote.get(angebot_id)
            a, e = berichtigtes_angebot(alt, stand, grund, jetzt, ablauf_bestaetigt,
                                        hat_vertrag=alt is not None and alt.id in d.vertraege)
            if e is not None:
                d.angebote[a.id] = a
                self._eintragen(d, jetzt, urheber, e)
            return a

    def vertrag_unterschreiben(self, org: str, angebot_id: str, rechnungsname: str | None, anschrift: str | None,
                               mail: str | None, steuernummer: str | None, urheber: Urheber,
                               jetzt: datetime) -> tuple[Vertrag, Kunde]:
        """„Vertrag unterschrieben“ zum angenommenen Angebot; legt den Kunden an, wenn keiner feststeht.
        Gibt es den Vertrag schon, kommen er und sein Kunde unveraendert zurueck."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            a = d.angebote.get(angebot_id)
            schon = None if a is None else d.vertraege.get(a.id)

            def fester_kunde(x: Angebot) -> Kunde | None:
                return d.kunden.get(x.kunde_id) if x.kunde_id is not None else d.kunde_mit_kontakt(x.kontakt_ref)

            v, k, kunde_eintrag, vertrag_eintrag = neuer_vertrag(
                a, None if schon is None else (schon, d.kunden[schon.kunde_id]), fester_kunde, rechnungsname,
                anschrift, mail, steuernummer, urheber, jetzt)
            if kunde_eintrag is not None:
                d.kunden[k.id] = k
                self._eintragen(d, jetzt, urheber, kunde_eintrag)
            if vertrag_eintrag is not None:
                d.vertraege[v.angebot_id] = v
                self._eintragen(d, jetzt, urheber, vertrag_eintrag)
            return v, k

    @staticmethod
    def _vertrag_und_angebot(d: _Daten, vertrag_id: str) -> tuple[Vertrag | None, Angebot | None]:
        v = next((x for x in d.vertraege.values() if x.id == vertrag_id), None)
        return v, None if v is None else d.angebote.get(v.angebot_id)

    def vertrag_weitergegeben(self, org: str, vertrag_id: str, urheber: Urheber, jetzt: datetime) -> Vertrag:
        """Traegt die gelungene Weitergabe ein; ein schon weitergegebener Vertrag kommt unveraendert zurueck."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            w, e = weitergegebener_vertrag(*self._vertrag_und_angebot(d, vertrag_id), jetzt)
            if e is not None:
                d.vertraege[w.angebot_id] = w
                self._eintragen(d, jetzt, urheber, e)
            return w

    def vertrag_weitergabe_abgelehnt(self, org: str, vertrag_id: str, grund: str, urheber: Urheber,
                                     jetzt: datetime) -> Vertrag:
        """Traegt den Endstand `abgelehnt` ein; ein Vertrag mit Ausgang kommt unveraendert zurueck."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._schloss:
            d = self._daten(org)
            x, e = abgelehnter_vertrag(*self._vertrag_und_angebot(d, vertrag_id), grund, jetzt)
            if e is not None:
                d.vertraege[x.angebot_id] = x
                self._eintragen(d, jetzt, urheber, e)
            return x

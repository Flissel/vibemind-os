"""Ablage des Portfolios: Protokoll `Speicher` und `SpeicherImGedaechtnis`.

Jeder Aufruf traegt die Organisation als ersten Parameter. Eine Kennung aus einer anderen
Organisation verhaelt sich genau wie eine unbekannte: Lesen liefert `None` oder eine leere
Liste, Schreiben wirft `NichtGefunden` und aendert nichts.

Der Speicher prueft Daten, aber keine Rechte (das tut der Dienst mit rechte.py). Fortschritt
wird nirgends abgelegt, er wird aus den Arbeitspaketen gerechnet (fortschritt.py). Prozent und
Empfehlung einer Bewertung rechnet der Speicher selbst aus den Punkten (bewertung.py); kein
Aufruf nimmt sie von aussen an.

Der Verlauf wird nur angehaengt: Jeder schreibende Aufruf ausser `kapazitaet_setzen`,
`pruefauftrag_anlegen`, `lauf_buchen`, `zugriff_festhalten` und denen zum Gespraech haengt selbst genau
einen Eintrag an, kein Aufruf aendert oder loescht einen. Ein Gespraech gehoert zu keinem Projekt, bis die Person es
uebernimmt; `gespraech_uebernehmen` haengt dann an das neue Vorhaben dieselben Eintraege wie
`vorhaben_anlegen` und `beleg_anlegen` und zuletzt `aus_gespraech`. Auch `plan_anlegen` haengt nichts
an; `plan_fuellen` und `plan_scheitern` schreiben der Agent, ihr Eintrag hat keinen Urheber. Die letzte
Bestaetigung eines Plans haengt nach ihrem eigenen Eintrag dieselben Eintraege wie `anteil_anlegen` und
`paket_anlegen` an und zuletzt `plan_gilt`, alle mit der bestaetigenden Person. Projekte, Anteile, Arbeitspakete, Belege und Entscheidungen lassen sich in dieser Stufe
nicht loeschen. Ein Aufruf, der nichts aendert (derselbe Stand, derselbe Aufwand, dieselben
Angaben oder ein zweiter Haken noch einmal), haengt nichts an und laesst den ersten Eintrag stehen.
Die Aufrufe nur zum Befuellen (Beispielfirma, bestehende Projekte) haengen nichts an, ausser
`beleg_einspielen`; keiner davon ist ueber einen Weg des Dienstes erreichbar.

Der Vertrag eines Projekts (`vertrag_setzen`) ist ein Stand mit einem Verweis, der vertraulich ist: Sein
Verlaufseintrag nennt nur die Staende und bei einem neuen Verweis "Verweis geändert", nie den Wert.
Einen Vertrag hat nur ein externes Projekt, und es kommt nur mit unterschriebenem Vertrag auf `laeuft`.
Das Protokoll der Zugriffe auf vertrauliche Felder (`zugriff_festhalten`) wird wie der Verlauf nur angehaengt.

Nach der Annahme haengt `angaben_pflegen` je geaendertem Feld (Name, Termin, Auftraggeber) einen Eintrag an,
`projektleitung_benennen` einen mit Begruendung und dazu je offenem Plan, dessen Ganzes die alte
Projektleitung schon bestaetigt hatte, einen `plan_ganz_aufgehoben`: Das Ganze bestaetigt dann die neue.

Abteilungen und Ziele pflegt `abteilung_anlegen`, `abteilung_umbenennen`, `ziel_anlegen` und `ziel_beenden`;
jeder haengt genau einen Eintrag an den Verlauf der Organisation (`org_verlauf`), der wie der Verlauf eines
Projekts nur angehaengt wird und keine Projektdaten nennt. Ein beendetes Ziel nimmt kein neues Vorhaben an
(`Ungueltig`); wer schon darauf einzahlt, behaelt es. Die Beispielfirma fuellt Abteilungen und Ziele mit
`abteilung_einspielen` und `ziel_einspielen`, ohne Pruefung und ohne Verlauf der Organisation.

Wer neu kommt, hat nur eine Kennung des Zugangsdienstes (`member:<id>`). Er meldet sich mit seinem Namen
(`anwaerter_melden`) und wartet als Anwaerter, bis die Geschaeftsfuehrung ihn einordnet (`einordnen`, dann ein
Mitglied mit `zugang_kennung`) oder ablehnt (`anwaerter_ablehnen`; neu melden erst nach `ABGELEHNT_SPERRE`).
`einordnung_aendern` laesst die Organisation nie ohne Geschaeftsfuehrung, geprueft unter demselben Schloss wie das
Schreiben. `erste_geschaeftsfuehrung` richtet eine Organisation ohne Mitglieder ein (nur ueber die Kommandozeile).
Jeder dieser Aufrufe haengt einen Eintrag an den Verlauf der Organisation; der einer Meldung hat keinen Urheber.
Geloescht wird niemand: Wer gehen soll, verliert den Bereich beim Zugangsdienst.

Die Regeln, die auch bei gleichzeitigen Aufrufen halten muessen (ein Pruefauftrag zur Zeit,
eine Entscheidung je Vorhaben, fortlaufende Kurzzeichen, die Tagesgrenze je Lauf, ein Gespraech
wird nur einmal und nur ganz uebernommen, ein Plan wirkt nur einmal und nur ganz), stehen hier unter
dem Schloss.
"""
from __future__ import annotations

import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import date, datetime, timedelta
from typing import Literal, Protocol, get_args

from spaces.portfolio.bewertung import (
    SCHWELLE_VORGABE,
    Bewertung,
    SichtUrteil,
    UrteilUngueltig,
    empfehlung,
    form_pruefen,
    prozent,
    punkte_gesamt,
    sperrgrund,
    urteil_ohne_nullzeichen,
)
from spaces.portfolio.eingang import (
    Angaben,
    Beleg,
    Einreichung,
    angaben_pruefen,
    angaben_stand,
    beleg_pruefen,
    fehlende_angaben,
)
from spaces.portfolio.gespraech import Entwurf, Gespraech, Nachricht, angaben_aus, entwurf_fehlt
from spaces.portfolio.lauf import GRENZE, LAEUFE, Lauf, LaufErschoepft, tag_utc
from spaces.portfolio.modell import (
    Abteilung,
    Anlass,
    Anteil,
    Anwaerter,
    Arbeitspaket,
    Art,
    EntscheidungsArt,
    Entscheidung,
    MONAT_FEHLER,
    PLAN_BEGRUENDUNG_MAX,
    ABTEILUNG_NAME_MAX,
    MITGLIED_NAME_MAX,
    NULLZEICHEN,
    STUFEN,
    ZIEL_TEXT_MAX,
    ZUGANG_KENNUNG_MAX,
    Kapazitaet,
    Mitglied,
    OrgEintrag,
    PaketStand,
    PlanAnteil,
    PlanPaket,
    PlanVorschlag,
    Projekt,
    ProjektStand,
    Pruefauftrag,
    Sicht,
    Stufe,
    Vertragsstand,
    VerlaufsEintrag,
    Vorziehen,
    Ziel,
    Zugriff,
    aufwand_gueltig,
    hat_nullzeichen,
    monat_gueltig,
    ohne_nullzeichen,
    plan_anteile_fehler,
    plan_begruendung,
    vertrag_fehler,
)
from spaces.portfolio.raster import RASTER_VERSION
from spaces.portfolio.rechte import darf_entscheiden, darf_plan_bestaetigen_anteil, darf_ueberstimmen

GRUENDE = ("laeuft_schon", "falscher_stand", "unveraendert", "heute_schon", "entschieden",
           "keine_bewertung", "bewertung_veraltet", "unter_schwelle")
GESPRAECH_GRUENDE = ("antwortet_noch", "uebernommen")  # Gruende fuer `Gesperrt` beim Gespraech
# Gruende fuer `Gesperrt` beim Plan-Vorschlag: das Projekt ist nicht (mehr) angenommen, ein Vorschlag
# ist schon unterwegs, der Vorschlag steht nicht auf `offen` (dann sein Stand), oder bei der letzten
# Bestaetigung hat eine Abteilung des Plans am Projekt schon einen Anteil (so kann er nie gelten), oder
# ein Anteil von Hand fuer ein Projekt, das noch angenommen ist (vor dem Start nur ueber den Plan), oder
# bei der letzten Bestaetigung fehlt einem externen Projekt der unterschriebene Vertrag.
PLAN_GRUENDE = ("nicht_angenommen", "plan_offen", "entsteht", "verworfen", "gilt", "gescheitert",
                "anteil_vorhanden", "plan_vor_beteiligen", "vertrag_fehlt")
# Gruende fuer `Gesperrt` beim Vertrag: das Projekt ist noch ein Vorhaben, oder es ist intern (Entwurf 8.2:
# ein internes Projekt hat einen Auftraggeber im Haus und keinen Vertragsstand), oder wer setzt, ist (inzwischen)
# nicht die Projektleitung.
VERTRAG_GRUENDE = ("nicht_angenommen", "intern_ohne_vertrag", "nicht_projektleitung")
# Gruende fuer `Gesperrt` beim Pflegen der Angaben und beim Benennen einer neuen Projektleitung: das Projekt
# ist noch ein Vorhaben (dessen Angaben aendert, wer eingereicht hat, im Eingang), oder wer pflegt, ist
# (inzwischen) nicht die Projektleitung.
PFLEGE_GRUENDE = ("nicht_angenommen", "nicht_projektleitung")
PRUEF_FRIST = timedelta(minutes=30)
PLAN_FRIST = timedelta(minutes=30)  # so lange sperrt ein Vorschlag, der noch entsteht, einen neuen
ANTWORT_FRIST = timedelta(minutes=5)  # so lange sperrt ein wartendes Gespraech die naechste Nachricht

_TITEL_MAX = 200
_TEXT_MAX = 1000  # Begruendung einer Entscheidung, Grund fuers Vorziehen und fuer ein Scheitern
_BELEGE_MAX = 30  # nicht zurueckgezogene Belege je Vorhaben
_TAGE_MAX = 2000
_NACHRICHT_MAX = 2000  # Zeichen je Nachricht im Gespraech
_NACHRICHTEN_MAX = 40  # Nachrichten der Person je Gespraech
_PAKET_STAENDE = get_args(PaketStand)
_ANLAESSE = get_args(Anlass)
_ENTSCHEIDUNGS_ARTEN = get_args(EntscheidungsArt)
_EINGANG_OFFEN = ("vorhaben", "in_pruefung", "zurueckgestellt")  # Angaben und Belege sind noch aenderbar
_VORZIEHBAR = ("angenommen", "laeuft")
_NUR_UEBER_DEN_PLAN = ("angenommen",)  # vor dem Start: Anteile entstehen nur ueber den Plan-Vorschlag
_VOR_DER_ANNAHME = ("vorhaben", "in_pruefung", "zurueckgestellt", "abgelehnt")  # noch kein Vertrag
_ZUGRIFFE_MAX = 200  # so viele Eintraege liefert `zugriffe` hoechstens, wenn nichts anderes verlangt ist
_ORG_VERLAUF_MAX = 200  # so viele Eintraege liefert `org_verlauf` hoechstens, wenn nichts anderes verlangt ist
# Gruende fuer `Gesperrt` bei der Pflege der Organisation: das Ziel ist schon beendet.
ORG_GRUENDE = ("schon_beendet",)
# Gruende fuer `Gesperrt` beim Melden und Einordnen: eine abgelehnte Kennung meldet sich zu frueh neu, die letzte
# Geschaeftsfuehrung wuerde herabgestuft, oder die Organisation hat schon Mitglieder (erste Geschaeftsfuehrung).
EINORDNEN_GRUENDE = ("abgelehnt", "letzte_geschaeftsfuehrung", "schon_eingerichtet")
# Gruende fuer `Gesperrt`, wenn ein Recht beim Pruefen im Dienst galt, unter dem Schloss aber nicht mehr: wer handelt,
# ist (inzwischen) nicht die Projektleitung, (inzwischen) nicht in der Geschaeftsfuehrung, (inzwischen) nicht die
# Leitung der Abteilung eines Plan-Anteils (oder die Abteilung hat inzwischen eine), oder darf (inzwischen) nicht
# entscheiden. Der Dienst antwortet darauf 403 wie auf ein fehlendes Recht.
RECHT_GRUENDE = ("nicht_projektleitung", "nicht_geschaeftsfuehrung", "nicht_leitung_der_abteilung",
                 "nicht_entscheidungsberechtigt")
ABGELEHNT_SPERRE = timedelta(hours=24)  # so lange nimmt eine abgelehnte Kennung keine neue Meldung an
ZIEL_BEENDET = "Dieses Unternehmensziel ist beendet und steht nicht mehr zur Auswahl"


def von_hand_beteiligen(stand: str) -> bool:
    """Ob in diesem Stand ein Anteil von Hand (`anteil_anlegen`) entstehen darf. Vor dem Start nicht."""
    return stand not in _NUR_UEBER_DEN_PLAN


def vertrag_setzbar(projekt: Projekt) -> bool:
    """Ob an diesem Projekt ein Vertrag gesetzt werden kann: nur extern, und erst ab `angenommen`."""
    return projekt.art == "extern" and projekt.stand not in _VOR_DER_ANNAHME


def nur_die_projektleitung(projekt: Projekt, urheber_id: str) -> None:
    """Unter dem Schloss noch einmal: Vertrag, Angaben, Anteile von Hand und die Bestaetigung des ganzen Plans setzt
    nur, wer jetzt die Projektleitung ist. Der Dienst prueft das Recht vorher; benennt die Geschaeftsfuehrung
    inzwischen eine neue Projektleitung, landet der Aufruf der alten so nie hinter dem Wechsel. Sonst
    `Gesperrt("nicht_projektleitung")`."""
    if projekt.projektleitung_id is None or urheber_id != projekt.projektleitung_id:
        raise Gesperrt("nicht_projektleitung")


def _in_der_geschaeftsfuehrung(b: _Bestand, urheber_id: str) -> bool:
    mitglied = b.mitglieder.get(urheber_id)
    return mitglied is not None and mitglied.stufe == "geschaeftsfuehrung"


def _nur_die_geschaeftsfuehrung(b: _Bestand, urheber_id: str) -> None:
    """Unter dem Schloss noch einmal, wie `rechte.darf_organisation_pflegen`, `darf_einordnen` und
    `darf_projektleitung_benennen`: nur wer jetzt in der Geschaeftsfuehrung ist. Wird jemand zwischen der Pruefung im
    Dienst und dem Speicher herabgestuft, wirkt sein Aufruf nicht. Sonst `Gesperrt("nicht_geschaeftsfuehrung")`.
    Laeuft nach dem Suchen des Mitglieds (`NichtGefunden` bleibt `NichtGefunden`)."""
    if not _in_der_geschaeftsfuehrung(b, urheber_id):
        raise Gesperrt("nicht_geschaeftsfuehrung")


# Die Regeln unten sind dieselben Funktionen wie in der Route (rechte.py), beim Import gebunden: Ein Test, der die
# Pruefung im Dienst ersetzt (`monkeypatch.setattr(rechte, ...)`), laesst die unter dem Schloss stehen.
def _nur_wer_den_anteil_bestaetigen_darf(b: _Bestand, abteilung_id: str, urheber_id: str) -> None:
    """Unter dem Schloss noch einmal, genau wie `rechte.darf_plan_bestaetigen_anteil` in der Route: die Leitung dieser
    Abteilung; hat sie jetzt keine Leitung, die Geschaeftsfuehrung. Wer zwischen Route und Speicher herabgestuft oder
    versetzt wird, oder wenn die Abteilung inzwischen eine Leitung bekam, wirkt die Bestaetigung nicht (auch nicht als
    letzte, die den Plan gelten liesse). Sonst `Gesperrt("nicht_leitung_der_abteilung")`. Laeuft nach dem Suchen des
    Mitglieds (`NichtGefunden` bleibt `NichtGefunden`)."""
    leitungen = [m for m in b.mitglieder.values() if m.abteilung_id == abteilung_id and m.stufe == "leitung"]
    if not darf_plan_bestaetigen_anteil(b.mitglieder[urheber_id], abteilung_id, leitungen):
        raise Gesperrt("nicht_leitung_der_abteilung")


def _nur_wer_entscheiden_darf(b: _Bestand, projekt: Projekt, ueberstimmen: bool, urheber_id: str) -> None:
    """Unter dem Schloss noch einmal, genau wie die Route: `rechte.darf_entscheiden` (Leitung oder
    Geschaeftsfuehrung, nie wer eingereicht hat), sonst `Gesperrt("nicht_entscheidungsberechtigt")`; mit
    `ueberstimmen` dazu `rechte.darf_ueberstimmen` (nur die Geschaeftsfuehrung), sonst
    `Gesperrt("nicht_geschaeftsfuehrung")`. Wie in der Route zaehlt, ob `ueberstimmen` verlangt ist, nicht, ob die
    Annahme es braucht. Laeuft nach dem Suchen des Mitglieds."""
    wer = b.mitglieder[urheber_id]
    if not darf_entscheiden(wer, projekt):
        raise Gesperrt("nicht_entscheidungsberechtigt")
    if ueberstimmen and not darf_ueberstimmen(wer, projekt):
        raise Gesperrt("nicht_geschaeftsfuehrung")


def pflegbar(projekt: Projekt) -> bool:
    """Ob an diesem Projekt Angaben gepflegt und die Projektleitung neu benannt werden kann: ab `angenommen`."""
    return projekt.stand not in _VOR_DER_ANNAHME


def _tag_text(tag: date | None) -> str:
    return tag.isoformat() if tag is not None else ""


def _pflege_fehler(art: Art, name: object, termin: object, auftraggeber: object) -> str | None:
    """Die Grenzen wie beim Einreichen (`eingang.angaben_pruefen`), nur fuer die Felder, die nicht None sind.

    Texte kommen schon ohne Rand. Anders als im Entwurf darf der Auftraggeber nicht leer werden: ohne ihn
    waere ein Vorhaben nie zur Bewertung gekommen. `termin` ist ein Tag oder "leer" (dann ohne Termin).
    """
    # Die Probe traegt nur, was geprueft werden soll; "-" steht fuer einen Namen, der bleibt, wie er ist.
    probe = Angaben(name="-" if name is None else name, art=art,
                    auftraggeber="" if auftraggeber is None else auftraggeber,
                    ziel="", nutzen="", profiteure="", abbruchkriterien="",
                    wunschtermin=None if termin is None or termin == "leer" else termin,
                    aufwaende=())
    grund = angaben_pruefen(probe)
    if grund is None and auftraggeber == "":
        grund = "Auftraggeber darf nicht leer sein"
    return grund


class NichtGefunden(LookupError):
    """Eine Kennung ist in dieser Organisation unbekannt."""


class Doppelt(ValueError):
    """Das gibt es schon: ein Anteil der Abteilung, ein Vorziehen, eine Einreichung."""


class Ungueltig(ValueError):
    """Ein Wert besteht die Pruefung nicht (Monat, Titel, Aufwand, Stand, Angaben, Urteil, Text)."""


class Gesperrt(Exception):
    """Der Aufruf ist im jetzigen Stand nicht erlaubt. `grund` aus `GRUENDE`, `GESPRAECH_GRUENDE`, `PLAN_GRUENDE`,
    `VERTRAG_GRUENDE`, `PFLEGE_GRUENDE`, `ORG_GRUENDE`, `EINORDNEN_GRUENDE` oder `RECHT_GRUENDE`."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


class Unvollstaendig(Exception):
    """Zum Bestaetigen fehlen Angaben. `fehlt` sind Schluessel aus `FEHLT_SATZ`."""

    def __init__(self, fehlt: tuple[str, ...]) -> None:
        super().__init__(", ".join(fehlt))
        self.fehlt = tuple(fehlt)


class Veraltet(Exception):
    """Die Angaben haben sich seit dem Pruefauftrag geaendert; die Bewertung wird verworfen."""


class Speicher(Protocol):
    def abteilungen(self, org: str) -> list[Abteilung]: ...
    def mitglieder(self, org: str) -> list[Mitglied]: ...
    def mitglied(self, org: str, mitglied_id: str) -> Mitglied | None: ...
    def projekt(self, org: str, projekt_id: str) -> Projekt | None: ...
    def projekte(self, org: str) -> list[Projekt]: ...
    def projekte_der_abteilung(self, org: str, abteilung_id: str) -> list[Projekt]: ...
    def anteile(self, org: str, projekt_id: str) -> list[Anteil]: ...
    def anteil(self, org: str, anteil_id: str) -> Anteil | None: ...
    def pakete(self, org: str, projekt_id: str) -> list[Arbeitspaket]: ...
    def paket(self, org: str, paket_id: str) -> Arbeitspaket | None: ...
    def verlauf(self, org: str, projekt_id: str) -> list[VerlaufsEintrag]: ...
    def einreichung(self, org: str, projekt_id: str) -> Einreichung | None: ...
    def belege(self, org: str, projekt_id: str) -> list[Beleg]: ...
    def beleg(self, org: str, beleg_id: str) -> Beleg | None: ...
    def bewertungen(self, org: str, projekt_id: str) -> list[Bewertung]: ...
    def pruefauftrag(self, org: str, projekt_id: str) -> Pruefauftrag | None: ...
    def entscheidungen(self, org: str, projekt_id: str) -> list[Entscheidung]: ...
    def vorgezogen(self, org: str) -> list[Vorziehen]: ...
    def kapazitaeten(self, org: str) -> list[Kapazitaet]: ...
    def ziele(self, org: str) -> list[Ziel]: ...
    def schwelle(self, org: str) -> int: ...
    def anteil_anlegen(self, org: str, projekt_id: str, abteilung_id: str, start_monat: str, end_monat: str,
                       urheber_id: str, jetzt: datetime) -> Anteil: ...
    def paket_anlegen(self, org: str, anteil_id: str, titel: str, aufwand_pt: int,
                      urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...
    def paket_stand_setzen(self, org: str, paket_id: str, stand: PaketStand,
                           urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...
    def paket_aufwand_setzen(self, org: str, paket_id: str, aufwand_pt: int,
                             urheber_id: str, jetzt: datetime) -> Arbeitspaket: ...
    def vorhaben_anlegen(self, org: str, angaben: Angaben, urheber_id: str, jetzt: datetime) -> Projekt: ...
    def einreichung_setzen(self, org: str, projekt_id: str, angaben: Angaben,
                           urheber_id: str, jetzt: datetime) -> Einreichung: ...
    def beleg_anlegen(self, org: str, projekt_id: str, zu: Sicht, beschreibung: str, verweis: str,
                      urheber_id: str, jetzt: datetime) -> Beleg: ...
    def beleg_zurueckziehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg: ...
    def beleg_gesehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg: ...
    def einreichung_bestaetigen(self, org: str, projekt_id: str, urheber_id: str, jetzt: datetime) -> Projekt: ...
    def pruefauftrag_anlegen(self, org: str, projekt_id: str, anlass: Anlass, verlangt_von_id: str | None,
                             jetzt: datetime) -> Pruefauftrag: ...
    def bewertung_speichern(self, org: str, auftrag_id: str, sichten: Sequence[SichtUrteil],
                            jetzt: datetime) -> Bewertung: ...
    def pruefauftrag_scheitern(self, org: str, auftrag_id: str, grund: str, jetzt: datetime) -> None: ...
    def entscheiden(self, org: str, projekt_id: str, art: EntscheidungsArt, begruendung: str,
                    projektleitung_id: str | None, ueberstimmen: bool,
                    urheber_id: str, jetzt: datetime) -> Entscheidung: ...
    def vorziehen_setzen(self, org: str, projekt_id: str, grund: str,
                         urheber_id: str, jetzt: datetime) -> Vorziehen: ...
    def vorziehen_entfernen(self, org: str, projekt_id: str, grund: str,
                            urheber_id: str, jetzt: datetime) -> Vorziehen: ...
    def kapazitaet_setzen(self, org: str, abteilung_id: str, monat: str, tage: int,
                          urheber_id: str, jetzt: datetime) -> Kapazitaet: ...
    def lauf_buchen(self, org: str, lauf: Lauf, jetzt: datetime) -> None: ...
    def lauf_stand(self, org: str, lauf: Lauf, jetzt: datetime) -> int: ...
    def gespraech_beginnen(self, org: str, mitglied_id: str, jetzt: datetime) -> Gespraech:
        """Ein neues Gespraech im Stand `offen`, ohne Nachricht.

        Hat dieselbe Person in derselben Organisation schon ein Gespraech im Stand `offen` ohne jede
        Nachricht, kommt dieses unveraendert zurueck (auch `begonnen_am`); so ergeben zwei schnelle
        Klicks ein Gespraech. Suchen und Anlegen geschehen unter einem Schloss (in Postgres in einer
        Transaktion, die gleichzeitige Aufrufe derselben Person nacheinander ordnet).
        """
        ...

    def gespraech(self, org: str, gespraech_id: str) -> Gespraech | None: ...
    def gespraeche_von(self, org: str, mitglied_id: str) -> list[Gespraech]: ...
    def nachricht_annehmen(self, org: str, gespraech_id: str, mitglied_id: str, text: str,
                           jetzt: datetime) -> Gespraech: ...
    def antwort_speichern(self, org: str, gespraech_id: str, text: str, entwurf: Entwurf,
                          jetzt: datetime, seit: datetime) -> Gespraech: ...
    def antwort_gescheitert(self, org: str, gespraech_id: str, satz: str, jetzt: datetime,
                            seit: datetime) -> Gespraech: ...
    def gespraech_uebernehmen(self, org: str, gespraech_id: str, mitglied_id: str, jetzt: datetime) -> Projekt: ...
    def plan(self, org: str, plan_id: str) -> PlanVorschlag | None: ...
    def plaene(self, org: str, projekt_id: str) -> list[PlanVorschlag]: ...
    def plan_anlegen(self, org: str, projekt_id: str, jetzt: datetime) -> PlanVorschlag: ...
    def plan_fuellen(self, org: str, plan_id: str, anteile: tuple[PlanAnteil, ...], begruendung: str,
                     jetzt: datetime) -> PlanVorschlag: ...
    def plan_scheitern(self, org: str, plan_id: str, grund: str, jetzt: datetime) -> PlanVorschlag: ...
    def plan_anteil_bestaetigen(self, org: str, plan_id: str, abteilung_id: str, urheber_id: str,
                                jetzt: datetime) -> PlanVorschlag: ...
    def plan_ganz_bestaetigen(self, org: str, plan_id: str, urheber_id: str, jetzt: datetime) -> PlanVorschlag: ...
    def plan_verwerfen(self, org: str, plan_id: str, grund: str, urheber_id: str,
                       jetzt: datetime) -> PlanVorschlag:
        """Eine Person verwirft einen Vorschlag im Stand `offen` mit Grund (Verlauf `plan_verworfen`).

        Auch ein Vorschlag, der seit `PLAN_FRIST` oder laenger `entsteht` (liegen geblieben), ist
        verwerfbar: Er wird erst wie in `plan_anlegen` gescheitert gesetzt (Grund `nicht_erreichbar`,
        Verlauf `plan_gescheitert` ohne Urheber), dann verworfen (Verlauf `plan_verworfen`, alt
        `gescheitert`). Beides oder nichts: erst werden Person und Grund geprueft. Ein juengerer
        entstehender Vorschlag bleibt `Gesperrt("entsteht")`, jeder andere Stand `Gesperrt(<stand>)`.
        """
        ...

    def vertrag_setzen(self, org: str, projekt_id: str, stand: Vertragsstand, verweis: str,
                       urheber_id: str, jetzt: datetime) -> Projekt: ...
    def zugriff_festhalten(self, org: str, mitglied_id: str, projekt_id: str, feld: str, weg: str,
                           jetzt: datetime) -> None: ...
    def zugriffe(self, org: str, hoechstens: int = _ZUGRIFFE_MAX) -> list[Zugriff]: ...
    def angaben_pflegen(self, org: str, projekt_id: str, name: str | None, termin: date | None | Literal["leer"],
                        auftraggeber: str | None, urheber_id: str, jetzt: datetime) -> Projekt: ...
    def projektleitung_benennen(self, org: str, projekt_id: str, mitglied_id: str, begruendung: str,
                                urheber_id: str, jetzt: datetime) -> Projekt: ...
    def abteilung_anlegen(self, org: str, name: str, urheber_id: str, jetzt: datetime) -> Abteilung: ...
    def abteilung_umbenennen(self, org: str, abteilung_id: str, name: str, urheber_id: str,
                             jetzt: datetime) -> Abteilung: ...
    def ziel_anlegen(self, org: str, text: str, urheber_id: str, jetzt: datetime) -> Ziel: ...
    def ziel_beenden(self, org: str, ziel_id: str, grund: str, urheber_id: str, jetzt: datetime) -> Ziel: ...
    def org_verlauf(self, org: str, hoechstens: int = _ORG_VERLAUF_MAX) -> list[OrgEintrag]: ...
    def mitglied_zu_kennung(self, org: str, kennung: str) -> Mitglied | None: ...
    def eingerichtet(self, org: str) -> bool: ...
    def anwaerter_melden(self, org: str, kennung: str, name: str, jetzt: datetime) -> Anwaerter: ...
    def anwaerter(self, org: str) -> list[Anwaerter]: ...
    def einordnen(self, org: str, anwaerter_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                  jetzt: datetime) -> Mitglied: ...
    def anwaerter_ablehnen(self, org: str, anwaerter_id: str, grund: str, urheber_id: str, jetzt: datetime) -> None: ...
    def einordnung_aendern(self, org: str, mitglied_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                           jetzt: datetime) -> Mitglied: ...
    def erste_geschaeftsfuehrung(self, org: str, kennung: str, name: str, abteilung_name: str,
                                 jetzt: datetime) -> Mitglied: ...


@dataclass
class _Bestand:
    """Alles einer Organisation. Dicts und Listen behalten die Reihenfolge des Anlegens."""

    abteilungen: dict[str, Abteilung] = field(default_factory=dict)
    mitglieder: dict[str, Mitglied] = field(default_factory=dict)
    projekte: dict[str, Projekt] = field(default_factory=dict)
    anteile: dict[str, Anteil] = field(default_factory=dict)
    pakete: dict[str, Arbeitspaket] = field(default_factory=dict)
    verlauf: list[VerlaufsEintrag] = field(default_factory=list)  # aeltester zuerst
    einreichungen: dict[str, Einreichung] = field(default_factory=dict)  # je Projekt-Kennung
    belege: dict[str, Beleg] = field(default_factory=dict)
    pruefauftraege: dict[str, Pruefauftrag] = field(default_factory=dict)
    bewertungen: list[Bewertung] = field(default_factory=list)  # aelteste zuerst
    entscheidungen: list[Entscheidung] = field(default_factory=list)  # aelteste zuerst
    vorziehen: dict[str, Vorziehen] = field(default_factory=dict)  # auch entfernte
    kapazitaeten: dict[tuple[str, str], Kapazitaet] = field(default_factory=dict)  # (Abteilung, Monat)
    ziele: dict[str, Ziel] = field(default_factory=dict)
    schwelle: int = SCHWELLE_VORGABE
    gespraeche: dict[str, Gespraech] = field(default_factory=dict)
    plaene: dict[str, PlanVorschlag] = field(default_factory=dict)
    zugriffe: list[Zugriff] = field(default_factory=list)  # aeltester zuerst, nur angehaengt
    org_verlauf: list[OrgEintrag] = field(default_factory=list)  # aeltester zuerst, nur angehaengt
    anwaerter: dict[str, Anwaerter] = field(default_factory=dict)  # nur die wartenden, in der Reihenfolge der Meldung
    abgelehnt: dict[str, datetime] = field(default_factory=dict)  # je Zugangskennung die letzte Ablehnung


def _kennung() -> str:
    return uuid.uuid4().hex


def _gefunden(werte: dict, kennung: str):
    try:
        return werte[kennung]
    except (KeyError, TypeError):
        raise NichtGefunden(kennung) from None


def _text(wert: object) -> str | None:
    """Der Text ohne Rand, wenn er 1 bis 1000 Zeichen hat, sonst None. Mit Nullzeichen: `Ungueltig`."""
    if not isinstance(wert, str):
        return None
    if hat_nullzeichen(wert):
        raise Ungueltig(NULLZEICHEN)
    text = wert.strip()
    return text if 1 <= len(text) <= _TEXT_MAX else None


def _zeile(wert: object, bezeichnung: str, hoechstens: int) -> str:
    """Der Text ohne Rand, wenn er 1 bis `hoechstens` Zeichen in einer Zeile hat, sonst `Ungueltig`."""
    text = wert.strip() if isinstance(wert, str) else ""
    if not 1 <= len(text) <= hoechstens:
        raise Ungueltig(f"{bezeichnung} muss 1 bis {hoechstens} Zeichen haben")
    if "\n" in text or "\r" in text:
        raise Ungueltig(f"{bezeichnung} muss in einer Zeile stehen")
    if hat_nullzeichen(text):
        raise Ungueltig(NULLZEICHEN)
    return text


def _zugang(kennung: object) -> str:
    """Eine Kennung des Zugangsdienstes: 1 bis 200 Zeichen ohne Leerraum, sonst `Ungueltig`.

    Sie wird nicht bereinigt, denn sie muss genau der Kennung der Anmeldung entsprechen.
    """
    if (not isinstance(kennung, str) or not 1 <= len(kennung) <= ZUGANG_KENNUNG_MAX
            or any(zeichen.isspace() for zeichen in kennung) or hat_nullzeichen(kennung)):
        raise Ungueltig(f"Kennung muss 1 bis {ZUGANG_KENNUNG_MAX} Zeichen ohne Leerraum haben")
    return kennung


def hoechstens_pruefen(hoechstens: object) -> int:
    """Wie viele Eintraege `zugriffe` und `org_verlauf` hoechstens liefern: eine ganze Zahl ab 1, sonst `Ungueltig`."""
    if not isinstance(hoechstens, int) or isinstance(hoechstens, bool) or hoechstens < 1:
        raise Ungueltig("Höchstens muss eine ganze Zahl ab 1 sein")
    return hoechstens


def _stufe(stufe: object) -> None:
    if not isinstance(stufe, str) or stufe not in STUFEN:
        raise Ungueltig(f"Stufe muss eine von {', '.join(STUFEN)} sein")


def _mitglied_mit_kennung(b: _Bestand, kennung: object) -> Mitglied | None:
    if not isinstance(kennung, str) or not kennung:
        return None
    return next((m for m in b.mitglieder.values() if m.zugang_kennung == kennung), None)


def _einordnung_text(mitglied: Mitglied, abteilung: Abteilung | None) -> str:
    """Wie der Verlauf der Organisation eine Einordnung nennt: "<Name>: <Abteilung>, <Stufe>"."""
    return f"{mitglied.name}: {abteilung.name if abteilung else '?'}, {mitglied.stufe}"


def _angaben_gueltig(b: _Bestand, angaben: object, bisheriges_ziel: str | None = None) -> None:
    """Wirft `Ungueltig` fuer falsche Angaben und `NichtGefunden` fuer ein fremdes Ziel oder eine fremde Abteilung.

    Ein beendetes Ziel ist `Ungueltig`, ausser es ist `bisheriges_ziel`: Ein Vorhaben, das es schon nennt,
    behaelt es auch beim Aendern.
    """
    if not isinstance(angaben, Angaben):
        raise Ungueltig("Angaben haben nicht die richtige Form")
    grund = angaben_pruefen(angaben)
    if grund is not None:
        raise Ungueltig(grund)
    if angaben.ziel_id is not None:
        ziel = _gefunden(b.ziele, angaben.ziel_id)
        if ziel.beendet_am is not None and ziel.id != bisheriges_ziel:
            raise Ungueltig(ZIEL_BEENDET)
    for aufwand in angaben.aufwaende:
        _gefunden(b.abteilungen, aufwand.abteilung_id)


def _belege_von(b: _Bestand, projekt_id: str) -> list[Beleg]:
    """Alle Belege des Vorhabens, auch zurueckgezogene, in der Reihenfolge des Anlegens."""
    return [x for x in b.belege.values() if x.projekt_id == projekt_id]


def _stand_jetzt(b: _Bestand, projekt_id: str) -> str:
    return angaben_stand(b.einreichungen[projekt_id].angaben, _belege_von(b, projekt_id))


def _juengste_bewertung(b: _Bestand, projekt_id: str) -> Bewertung | None:
    return next((x for x in reversed(b.bewertungen) if x.projekt_id == projekt_id), None)


def _juengster_auftrag(b: _Bestand, projekt_id: str) -> Pruefauftrag | None:
    return next((x for x in reversed(b.pruefauftraege.values()) if x.projekt_id == projekt_id), None)


def _offener_auftrag(b: _Bestand, auftrag_id: str) -> Pruefauftrag:
    """Der offene Pruefauftrag; `Veraltet`, wenn er verworfen ist (Angaben geaendert oder entschieden)."""
    auftrag = _gefunden(b.pruefauftraege, auftrag_id)
    if auftrag.stand == "veraltet":
        raise Veraltet(auftrag_id)
    if auftrag.stand != "offen":
        raise NichtGefunden(auftrag_id)
    return auftrag


def _aktives_vorziehen(b: _Bestand, projekt_id: str) -> Vorziehen | None:
    return next((x for x in b.vorziehen.values() if x.projekt_id == projekt_id and x.entfernt_am is None), None)


def _lauf_schluessel(org: str, lauf: object, jetzt: datetime) -> tuple[str, str, date]:
    if not isinstance(lauf, str) or lauf not in LAEUFE:
        raise Ungueltig(f"Lauf muss einer von {', '.join(LAEUFE)} sein")
    return (org, lauf, tag_utc(jetzt))


def _eigenes_gespraech(b: _Bestand, gespraech_id: str, mitglied_id: str) -> Gespraech:
    """Das Gespraech der Person; fuer jede andere `NichtGefunden`, genau wie eine unbekannte Kennung."""
    gespraech = _gefunden(b.gespraeche, gespraech_id)
    if gespraech.mitglied_id != mitglied_id:
        raise NichtGefunden(gespraech_id)
    return gespraech


def wartet_noch(gespraech: Gespraech, jetzt: datetime) -> bool:
    """Der Agent arbeitet noch an einer Antwort. Ein Warten ab ANTWORT_FRIST gilt als liegen geblieben
    und sperrt weder die naechste Nachricht noch das Uebernehmen (auch der Dienst rechnet so)."""
    return (gespraech.stand == "wartet" and gespraech.wartet_seit is not None
            and jetzt - gespraech.wartet_seit < ANTWORT_FRIST)


def _laufender_schritt(b: _Bestand, gespraech_id: str, seit: object) -> Gespraech:
    """Das Gespraech, wenn es auf genau den Schritt wartet, der bei `seit` begann.

    Unbekannt: `NichtGefunden`; uebernommen: `Gesperrt("uebernommen")`; nicht wartend oder ein
    anderer Schritt: `Veraltet`. So zaehlt je Schritt hoechstens eine Antwort, und eine spaete
    Antwort eines abgeloesten Schritts oeffnet das Gespraech nicht neben dem laufenden.
    """
    gespraech = _gefunden(b.gespraeche, gespraech_id)
    if gespraech.stand == "uebernommen":
        raise Gesperrt("uebernommen")
    if gespraech.stand != "wartet" or gespraech.wartet_seit is None or gespraech.wartet_seit != seit:
        raise Veraltet(gespraech_id)
    return gespraech


def _anteil_der_abteilung(b: _Bestand, projekt_id: str, abteilung_id: str) -> Anteil | None:
    return next((a for a in b.anteile.values() if a.projekt_id == projekt_id and a.abteilung_id == abteilung_id),
                None)


def _entstehender_plan(b: _Bestand, plan_id: str) -> PlanVorschlag:
    """Der Vorschlag, solange der Planer an ihm ist; sonst `Veraltet` (abgeloest, gescheitert oder schon gefuellt)."""
    plan = _gefunden(b.plaene, plan_id)
    if plan.stand != "entsteht":
        raise Veraltet(plan_id)
    return plan


def _offener_plan(b: _Bestand, plan_id: str) -> PlanVorschlag:
    """Der Vorschlag, wenn er auf Bestaetigung wartet; sonst `Gesperrt` mit seinem Stand als Grund."""
    plan = _gefunden(b.plaene, plan_id)
    if plan.stand != "offen":
        raise Gesperrt(plan.stand)
    return plan


def _nachricht_text(wert: object, bezeichnung: str) -> str:
    """Der Text ohne Rand, wenn er 1 bis 2000 Zeichen hat, sonst `Ungueltig`. Mit Nullzeichen: `Ungueltig`
    (Text des Agenten verliert sie vorher still, siehe `_vom_modell`)."""
    if hat_nullzeichen(wert):
        raise Ungueltig(NULLZEICHEN)
    text = wert.strip() if isinstance(wert, str) else ""
    if not 1 <= len(text) <= _NACHRICHT_MAX:
        raise Ungueltig(f"{bezeichnung} muss 1 bis {_NACHRICHT_MAX} Zeichen haben")
    return text


def _vom_modell(wert: object) -> object:
    """Text, den ein Modell geschrieben hat, ohne Nullzeichen und einzelne Surrogate (`ohne_nullzeichen`); sonst wie es
    ist, fuer die Pruefung danach. Was Menschen eingeben, wird dagegen mit `NULLZEICHEN` abgewiesen."""
    return ohne_nullzeichen(wert) if isinstance(wert, str) else wert


def _plan_vom_modell(anteile: tuple[PlanAnteil, ...]) -> tuple[PlanAnteil, ...]:
    """Die vorgeschlagenen Anteile mit Pakettiteln ohne Nullzeichen, soweit sie die Form eines Plans haben;
    was nicht passt, bleibt, wie es ist, fuer `plan_anteile_fehler`."""
    if not isinstance(anteile, tuple):
        return anteile
    return tuple(replace(a, pakete=tuple(replace(p, titel=ohne_nullzeichen(p.titel))
                                         if isinstance(p, PlanPaket) and isinstance(p.titel, str) else p
                                         for p in a.pakete))
                 if isinstance(a, PlanAnteil) and isinstance(a.pakete, tuple) else a for a in anteile)


def _irgendwo_nullzeichen(wert: object) -> bool:
    """Ob ein Text in `wert` ein Nullzeichen oder einzelnes Surrogat hat, auch in Tupeln und Datenklassen darin."""
    if isinstance(wert, str):
        return hat_nullzeichen(wert)
    if isinstance(wert, (tuple, list)):
        return any(_irgendwo_nullzeichen(w) for w in wert)
    if is_dataclass(wert) and not isinstance(wert, type):
        return any(_irgendwo_nullzeichen(getattr(wert, f.name)) for f in fields(wert))
    return False


class SpeicherImGedaechtnis:
    """`Speicher` im Arbeitsspeicher. Ein Schloss haelt jeden Aufruf fuer sich."""

    def __init__(self) -> None:
        self._orgs: dict[str, _Bestand] = {}
        # Gebuchte Laeufe je (Organisation, Lauf, Tag in UTC); nur die Zahl. Liegt neben den
        # Bestaenden, damit Buchen keine Organisation anlegt und keine Buchung verloren geht.
        self._laeufe: dict[tuple[str, str, date], int] = {}
        self._schloss = threading.Lock()

    def _bestand(self, org: str) -> _Bestand:
        # Lesen legt keine Organisation an; ein leerer Bestand findet einfach nichts. Schreibende
        # Aufrufe scheitern darum an einer Kennung, bevor sie etwas in diesen Wegwerf-Bestand legen.
        return self._orgs.get(org) or _Bestand()

    def _anhaengen(self, b: _Bestand, projekt_id: str, urheber_id: str, jetzt: datetime,
                   art: str, alt: str, neu: str) -> None:
        b.verlauf.append(VerlaufsEintrag(id=_kennung(), projekt_id=projekt_id, zeit=jetzt,
                                         urheber_id=urheber_id, art=art, alt=alt, neu=neu))

    def _zurueck_zum_vorhaben(self, b: _Bestand, projekt: Projekt, einreichung: Einreichung,
                              jetzt: datetime, angaben: Angaben | None = None) -> None:
        """Nach jeder Aenderung an Angaben oder Belegen: unbestaetigt, Stand `vorhaben`."""
        if angaben is None:
            angaben = einreichung.angaben
        b.einreichungen[projekt.id] = replace(einreichung, angaben=angaben, bestaetigt=False, geaendert_am=jetzt)
        b.projekte[projekt.id] = replace(projekt, stand="vorhaben", name=angaben.name, art=angaben.art,
                                         auftraggeber=angaben.auftraggeber, termin=angaben.wunschtermin)

    # --- Lesen ----------------------------------------------------------------------------
    def abteilungen(self, org: str) -> list[Abteilung]:
        with self._schloss:
            return sorted(self._bestand(org).abteilungen.values(), key=lambda a: a.name)

    def mitglieder(self, org: str) -> list[Mitglied]:
        with self._schloss:
            return sorted(self._bestand(org).mitglieder.values(), key=lambda m: m.name)

    def mitglied(self, org: str, mitglied_id: str) -> Mitglied | None:
        with self._schloss:
            return self._bestand(org).mitglieder.get(mitglied_id)

    def projekt(self, org: str, projekt_id: str) -> Projekt | None:
        with self._schloss:
            return self._bestand(org).projekte.get(projekt_id)

    def projekte(self, org: str) -> list[Projekt]:
        with self._schloss:
            return sorted(self._bestand(org).projekte.values(), key=lambda p: p.name)

    def projekte_der_abteilung(self, org: str, abteilung_id: str) -> list[Projekt]:
        with self._schloss:
            b = self._bestand(org)
            ids = {a.projekt_id for a in b.anteile.values() if a.abteilung_id == abteilung_id}
            return sorted((b.projekte[i] for i in ids), key=lambda p: p.name)

    def anteile(self, org: str, projekt_id: str) -> list[Anteil]:
        with self._schloss:
            return [a for a in self._bestand(org).anteile.values() if a.projekt_id == projekt_id]

    def anteil(self, org: str, anteil_id: str) -> Anteil | None:
        with self._schloss:
            return self._bestand(org).anteile.get(anteil_id)

    def pakete(self, org: str, projekt_id: str) -> list[Arbeitspaket]:
        with self._schloss:
            b = self._bestand(org)
            return [p for p in b.pakete.values() if b.anteile[p.anteil_id].projekt_id == projekt_id]

    def paket(self, org: str, paket_id: str) -> Arbeitspaket | None:
        with self._schloss:
            return self._bestand(org).pakete.get(paket_id)

    def verlauf(self, org: str, projekt_id: str) -> list[VerlaufsEintrag]:
        with self._schloss:
            return [e for e in reversed(self._bestand(org).verlauf) if e.projekt_id == projekt_id]

    def einreichung(self, org: str, projekt_id: str) -> Einreichung | None:
        with self._schloss:
            return self._bestand(org).einreichungen.get(projekt_id)

    def belege(self, org: str, projekt_id: str) -> list[Beleg]:
        with self._schloss:
            # Nach der Zahl im Kurzzeichen, damit B10 nach B9 kommt.
            return sorted(_belege_von(self._bestand(org), projekt_id), key=lambda x: int(x.kurz[1:]))

    def beleg(self, org: str, beleg_id: str) -> Beleg | None:
        with self._schloss:
            return self._bestand(org).belege.get(beleg_id)

    def bewertungen(self, org: str, projekt_id: str) -> list[Bewertung]:
        with self._schloss:
            return [x for x in reversed(self._bestand(org).bewertungen) if x.projekt_id == projekt_id]

    def pruefauftrag(self, org: str, projekt_id: str) -> Pruefauftrag | None:
        with self._schloss:
            return _juengster_auftrag(self._bestand(org), projekt_id)

    def entscheidungen(self, org: str, projekt_id: str) -> list[Entscheidung]:
        with self._schloss:
            return [x for x in reversed(self._bestand(org).entscheidungen) if x.projekt_id == projekt_id]

    def vorgezogen(self, org: str) -> list[Vorziehen]:
        with self._schloss:
            return [x for x in self._bestand(org).vorziehen.values() if x.entfernt_am is None]

    def kapazitaeten(self, org: str) -> list[Kapazitaet]:
        with self._schloss:
            werte = self._bestand(org).kapazitaeten
            return [werte[schluessel] for schluessel in sorted(werte)]  # nach Abteilung, dann Monat

    def ziele(self, org: str) -> list[Ziel]:
        with self._schloss:
            return list(self._bestand(org).ziele.values())

    def schwelle(self, org: str) -> int:
        with self._schloss:
            return self._bestand(org).schwelle

    # --- Schreiben, mit Verlauf -----------------------------------------------------------
    # Die Teile `_..._ohne_schloss` laufen nur unter dem schon gehaltenen Schloss. So legt die letzte
    # Bestaetigung eines Plans alle Anteile und Pakete in einem Zug an; das Schloss ist nicht reentrant.
    def _anteil_anlegen_ohne_schloss(self, b: _Bestand, projekt_id: str, abteilung_id: str, start_monat: str,
                                     end_monat: str, urheber_id: str, jetzt: datetime) -> Anteil:
        _gefunden(b.projekte, projekt_id)
        abteilung = _gefunden(b.abteilungen, abteilung_id)
        _gefunden(b.mitglieder, urheber_id)
        if not (isinstance(start_monat, str) and isinstance(end_monat, str)
                and monat_gueltig(start_monat) and monat_gueltig(end_monat)):
            raise Ungueltig(MONAT_FEHLER)
        if end_monat < start_monat:
            raise Ungueltig("Ende liegt vor dem Start")
        if _anteil_der_abteilung(b, projekt_id, abteilung_id) is not None:
            raise Doppelt(abteilung_id)
        anteil = Anteil(id=_kennung(), projekt_id=projekt_id, abteilung_id=abteilung_id,
                        start_monat=start_monat, end_monat=end_monat)
        b.anteile[anteil.id] = anteil
        self._anhaengen(b, projekt_id, urheber_id, jetzt, "anteil_angelegt", "", abteilung.name)
        return anteil

    def _paket_anlegen_ohne_schloss(self, b: _Bestand, anteil_id: str, titel: str, aufwand_pt: int,
                                    urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        anteil = _gefunden(b.anteile, anteil_id)
        _gefunden(b.mitglieder, urheber_id)
        titel = titel.strip() if isinstance(titel, str) else ""
        if not 1 <= len(titel) <= _TITEL_MAX:
            raise Ungueltig(f"Titel muss 1 bis {_TITEL_MAX} Zeichen haben")
        if hat_nullzeichen(titel):
            raise Ungueltig(NULLZEICHEN)
        if not aufwand_gueltig(aufwand_pt):
            raise Ungueltig("Aufwand muss eine ganze Zahl von 1 bis 5000 Personentagen sein")
        paket = Arbeitspaket(id=_kennung(), anteil_id=anteil_id, titel=titel, aufwand_pt=aufwand_pt)
        b.pakete[paket.id] = paket
        self._anhaengen(b, anteil.projekt_id, urheber_id, jetzt, "paket_angelegt", "",
                        f"{titel} ({aufwand_pt} PT)")
        return paket

    def anteil_anlegen(self, org: str, projekt_id: str, abteilung_id: str, start_monat: str, end_monat: str,
                       urheber_id: str, jetzt: datetime) -> Anteil:
        """Ein Anteil von Hand. Fuer ein angenommenes Projekt nicht: vor dem Start entstehen die Anteile
        nur ueber den Plan-Vorschlag (`Gesperrt("plan_vor_beteiligen")`); sonst liefe ein Plan mit
        derselben Abteilung bei der letzten Bestaetigung immer wieder in `anteil_vorhanden`. Nur die Projektleitung,
        geprueft unter dem Schloss vor dem Stand, wie im Dienst (`nur_die_projektleitung`)."""
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)  # erst suchen (`NichtGefunden`), dann das Recht
            nur_die_projektleitung(projekt, urheber_id)
            if not von_hand_beteiligen(projekt.stand):
                raise Gesperrt("plan_vor_beteiligen")
            return self._anteil_anlegen_ohne_schloss(b, projekt_id, abteilung_id, start_monat,
                                                     end_monat, urheber_id, jetzt)

    def paket_anlegen(self, org: str, anteil_id: str, titel: str, aufwand_pt: int,
                      urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            return self._paket_anlegen_ohne_schloss(self._bestand(org), anteil_id, titel, aufwand_pt,
                                                    urheber_id, jetzt)

    def paket_stand_setzen(self, org: str, paket_id: str, stand: PaketStand,
                           urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.pakete, paket_id)
            _gefunden(b.mitglieder, urheber_id)
            if stand not in _PAKET_STAENDE:
                raise Ungueltig(f"Stand muss einer von {', '.join(_PAKET_STAENDE)} sein")
            if stand == alt.stand:
                return alt  # doppelt geklickt: nichts aendern, wer zuerst kam, bleibt stehen
            if stand == "erledigt":
                neu = replace(alt, stand=stand, erledigt_von_id=urheber_id, erledigt_am=jetzt)
            else:
                neu = replace(alt, stand=stand, erledigt_von_id=None, erledigt_am=None)
            b.pakete[paket_id] = neu
            self._anhaengen(b, b.anteile[alt.anteil_id].projekt_id, urheber_id, jetzt, "paket_stand",
                            alt.stand, f"{alt.titel}: {stand}")
            return neu

    def paket_aufwand_setzen(self, org: str, paket_id: str, aufwand_pt: int,
                             urheber_id: str, jetzt: datetime) -> Arbeitspaket:
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.pakete, paket_id)
            _gefunden(b.mitglieder, urheber_id)
            if not aufwand_gueltig(aufwand_pt):
                raise Ungueltig("Aufwand muss eine ganze Zahl von 1 bis 5000 Personentagen sein")
            if aufwand_pt == alt.aufwand_pt:
                return alt
            neu = replace(alt, aufwand_pt=aufwand_pt)
            b.pakete[paket_id] = neu
            self._anhaengen(b, b.anteile[alt.anteil_id].projekt_id, urheber_id, jetzt, "paket_aufwand",
                            str(alt.aufwand_pt), f"{alt.titel}: {aufwand_pt} PT")
            return neu

    # --- Eingang: Vorhaben, Angaben, Belege -----------------------------------------------
    # Die Teile `_..._ohne_schloss` laufen nur unter dem schon gehaltenen Schloss. So kann
    # `gespraech_uebernehmen` Vorhaben und Belege in einem Zug anlegen; das Schloss ist nicht reentrant.
    def _vorhaben_anlegen_ohne_schloss(self, b: _Bestand, angaben: Angaben, urheber_id: str,
                                       jetzt: datetime) -> Projekt:
        _gefunden(b.mitglieder, urheber_id)
        _angaben_gueltig(b, angaben)
        projekt = Projekt(id=_kennung(), name=angaben.name, stand="vorhaben", art=angaben.art,
                          auftraggeber=angaben.auftraggeber, projektleitung_id=None,
                          eingereicht_von_id=urheber_id, eingereicht_am=jetzt, termin=angaben.wunschtermin)
        b.projekte[projekt.id] = projekt
        b.einreichungen[projekt.id] = Einreichung(projekt_id=projekt.id, angaben=angaben, bestaetigt=False,
                                                  geaendert_am=jetzt)
        self._anhaengen(b, projekt.id, urheber_id, jetzt, "vorhaben_angelegt", "", angaben.name)
        return projekt

    def _beleg_anlegen_ohne_schloss(self, b: _Bestand, projekt_id: str, zu: Sicht, beschreibung: str,
                                    verweis: str, urheber_id: str, jetzt: datetime) -> Beleg:
        projekt = _gefunden(b.projekte, projekt_id)
        _gefunden(b.mitglieder, urheber_id)
        einreichung = _gefunden(b.einreichungen, projekt_id)
        if projekt.stand not in _EINGANG_OFFEN:
            raise Gesperrt("entschieden")
        grund = beleg_pruefen(zu, beschreibung, verweis)
        if grund is not None:
            raise Ungueltig(grund)
        bisher = _belege_von(b, projekt_id)
        if sum(x.zurueckgezogen_am is None for x in bisher) >= _BELEGE_MAX:
            raise Ungueltig(f"Höchstens {_BELEGE_MAX} Belege je Vorhaben")
        # Belege werden nie geloescht: die Anzahl aller bisherigen ergibt das naechste Kurzzeichen.
        beleg = Beleg(id=_kennung(), projekt_id=projekt_id, kurz=f"B{len(bisher) + 1}", zu=zu,
                      beschreibung=beschreibung.strip(), verweis=verweis.strip(), angelegt_am=jetzt)
        b.belege[beleg.id] = beleg
        self._zurueck_zum_vorhaben(b, projekt, einreichung, jetzt)
        self._anhaengen(b, projekt_id, urheber_id, jetzt, "beleg_angelegt", "", f"{beleg.kurz} ({zu})")
        return beleg

    def vorhaben_anlegen(self, org: str, angaben: Angaben, urheber_id: str, jetzt: datetime) -> Projekt:
        with self._schloss:
            return self._vorhaben_anlegen_ohne_schloss(self._bestand(org), angaben, urheber_id, jetzt)

    def einreichung_setzen(self, org: str, projekt_id: str, angaben: Angaben,
                           urheber_id: str, jetzt: datetime) -> Einreichung:
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            einreichung = _gefunden(b.einreichungen, projekt_id)
            if projekt.stand not in _EINGANG_OFFEN:
                raise Gesperrt("entschieden")
            _angaben_gueltig(b, angaben, einreichung.angaben.ziel_id)
            if angaben == einreichung.angaben:
                return einreichung  # dieselben Angaben noch einmal: nichts aendern, auch nicht den Stand
            self._zurueck_zum_vorhaben(b, projekt, einreichung, jetzt, angaben)
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "angaben_geaendert", projekt.stand, "vorhaben")
            return b.einreichungen[projekt_id]

    def beleg_anlegen(self, org: str, projekt_id: str, zu: Sicht, beschreibung: str, verweis: str,
                      urheber_id: str, jetzt: datetime) -> Beleg:
        with self._schloss:
            return self._beleg_anlegen_ohne_schloss(self._bestand(org), projekt_id, zu, beschreibung, verweis,
                                                    urheber_id, jetzt)

    def beleg_zurueckziehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg:
        with self._schloss:
            b = self._bestand(org)
            beleg = _gefunden(b.belege, beleg_id)
            _gefunden(b.mitglieder, urheber_id)
            projekt = b.projekte[beleg.projekt_id]
            if projekt.stand not in _EINGANG_OFFEN:
                raise Gesperrt("entschieden")
            if beleg.zurueckgezogen_am is not None:
                return beleg  # schon zurueckgezogen: nichts aendern
            neu = replace(beleg, zurueckgezogen_am=jetzt)
            b.belege[beleg_id] = neu
            self._zurueck_zum_vorhaben(b, projekt, b.einreichungen[projekt.id], jetzt)
            self._anhaengen(b, projekt.id, urheber_id, jetzt, "beleg_zurueckgezogen", beleg.kurz, "")
            return neu

    def beleg_gesehen(self, org: str, beleg_id: str, urheber_id: str, jetzt: datetime) -> Beleg:
        with self._schloss:
            b = self._bestand(org)
            beleg = _gefunden(b.belege, beleg_id)
            _gefunden(b.mitglieder, urheber_id)
            if beleg.zurueckgezogen_am is not None:
                raise Ungueltig("Der Beleg ist zurückgezogen")
            if beleg.gesehen_von_id is not None:
                return beleg  # der erste Haken bleibt stehen
            neu = replace(beleg, gesehen_von_id=urheber_id, gesehen_am=jetzt)
            b.belege[beleg_id] = neu
            self._anhaengen(b, beleg.projekt_id, urheber_id, jetzt, "beleg_gesehen", "", beleg.kurz)
            return neu

    def einreichung_bestaetigen(self, org: str, projekt_id: str, urheber_id: str, jetzt: datetime) -> Projekt:
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            einreichung = _gefunden(b.einreichungen, projekt_id)
            if projekt.stand == "in_pruefung":
                return projekt  # schon bestaetigt
            if projekt.stand != "vorhaben":
                raise Gesperrt("entschieden")
            fehlt = fehlende_angaben(einreichung.angaben, _belege_von(b, projekt_id))
            if fehlt:
                raise Unvollstaendig(fehlt)
            b.einreichungen[projekt_id] = replace(einreichung, bestaetigt=True)
            neu = replace(projekt, stand="in_pruefung")
            b.projekte[projekt_id] = neu
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "einreichung_bestaetigt", projekt.stand, neu.stand)
            return neu

    # --- Pruefung und Bewertung -----------------------------------------------------------
    def pruefauftrag_anlegen(self, org: str, projekt_id: str, anlass: Anlass, verlangt_von_id: str | None,
                             jetzt: datetime) -> Pruefauftrag:
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.einreichungen, projekt_id)  # ohne Einreichung gibt es nichts zu bewerten
            if verlangt_von_id is not None:
                _gefunden(b.mitglieder, verlangt_von_id)
            if anlass not in _ANLAESSE:
                raise Ungueltig(f"Anlass muss einer von {', '.join(_ANLAESSE)} sein")
            juengster = _juengster_auftrag(b, projekt_id)
            offen = juengster is not None and juengster.stand == "offen"
            if offen and jetzt - juengster.angelegt_am >= PRUEF_FRIST:
                # Abgelaufen ist abgelaufen, auch wenn der neue Auftrag gleich gesperrt wird.
                b.pruefauftraege[juengster.id] = replace(juengster, stand="gescheitert", grund="abgelaufen",
                                                         beendet_am=jetzt)
                offen = False
            stand_jetzt = _stand_jetzt(b, projekt_id)
            grund = sperrgrund(projekt.stand, anlass, stand_jetzt, _juengste_bewertung(b, projekt_id),
                               jetzt.date(), offen)
            if grund is not None:
                raise Gesperrt(grund)
            auftrag = Pruefauftrag(id=_kennung(), projekt_id=projekt_id, anlass=anlass,
                                   verlangt_von_id=verlangt_von_id, angaben_stand=stand_jetzt, angelegt_am=jetzt)
            b.pruefauftraege[auftrag.id] = auftrag
            return auftrag

    def bewertung_speichern(self, org: str, auftrag_id: str, sichten: Sequence[SichtUrteil],
                            jetzt: datetime) -> Bewertung:
        with self._schloss:
            b = self._bestand(org)
            auftrag = _offener_auftrag(b, auftrag_id)
            if _stand_jetzt(b, auftrag.projekt_id) != auftrag.angaben_stand:
                b.pruefauftraege[auftrag_id] = replace(auftrag, stand="veraltet", beendet_am=jetzt)
                raise Veraltet(auftrag_id)
            aktiv = {x.kurz: x.zu for x in _belege_von(b, auftrag.projekt_id) if x.zurueckgezogen_am is None}
            try:
                sichten = tuple(sichten)
                form_pruefen(sichten, aktiv)
                sichten = urteil_ohne_nullzeichen(sichten)
                form_pruefen(sichten, aktiv)  # ein Urteil nur aus Nullzeichen ist danach leer
            except (UrteilUngueltig, TypeError) as fehler:
                raise Ungueltig(str(fehler)) from None
            wert = prozent(punkte_gesamt(sichten))
            bewertung = Bewertung(id=_kennung(), projekt_id=auftrag.projekt_id, zeit=jetzt,
                                  angaben_stand=auftrag.angaben_stand, raster_version=RASTER_VERSION,
                                  sichten=sichten, prozent=wert, empfehlung=empfehlung(wert, b.schwelle),
                                  anlass=auftrag.anlass, verlangt_von_id=auftrag.verlangt_von_id)
            b.bewertungen.append(bewertung)
            b.pruefauftraege[auftrag_id] = replace(auftrag, stand="fertig", beendet_am=jetzt)
            # Ohne verlangendes Mitglied bleibt der Urheber leer; der Dienst zeigt ihn als unbekannt.
            self._anhaengen(b, auftrag.projekt_id, auftrag.verlangt_von_id or "", jetzt, "bewertung", "",
                            f"{wert} %")
            return bewertung

    def pruefauftrag_scheitern(self, org: str, auftrag_id: str, grund: str, jetzt: datetime) -> None:
        with self._schloss:
            b = self._bestand(org)
            auftrag = _offener_auftrag(b, auftrag_id)
            text = _text(ohne_nullzeichen(grund) if isinstance(grund, str) else grund)  # der Grund kommt vom Lauf
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            b.pruefauftraege[auftrag_id] = replace(auftrag, stand="gescheitert", grund=text, beendet_am=jetzt)
            self._anhaengen(b, auftrag.projekt_id, auftrag.verlangt_von_id or "", jetzt, "bewertung_gescheitert",
                            "", text)

    # --- Entscheidung und Vorziehen -------------------------------------------------------
    def entscheiden(self, org: str, projekt_id: str, art: EntscheidungsArt, begruendung: str,
                    projektleitung_id: str | None, ueberstimmen: bool,
                    urheber_id: str, jetzt: datetime) -> Entscheidung:
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            if art not in _ENTSCHEIDUNGS_ARTEN:
                raise Ungueltig(f"Entscheidung muss eine von {', '.join(_ENTSCHEIDUNGS_ARTEN)} sein")
            if not isinstance(ueberstimmen, bool) or not isinstance(begruendung, str):
                raise Ungueltig("Entscheidung hat nicht die richtige Form")
            _nur_wer_entscheiden_darf(b, projekt, ueberstimmen, urheber_id)  # wie die Route: 403 vor Inhalt und Stand
            if hat_nullzeichen(begruendung):
                raise Ungueltig(NULLZEICHEN)
            if projekt.stand == "vorhaben":
                raise Gesperrt("falscher_stand")
            if projekt.stand not in ("in_pruefung", "zurueckgestellt"):
                raise Gesperrt("entschieden")
            if projekt.stand == "zurueckgestellt" and art == "zurueckgestellt":
                raise Gesperrt("falscher_stand")
            text = begruendung.strip()
            if len(text) > _TEXT_MAX:
                raise Ungueltig(f"Begründung darf höchstens {_TEXT_MAX} Zeichen haben")
            letzte = _juengste_bewertung(b, projekt_id)
            ueberstimmt = False
            if art == "angenommen":
                if projektleitung_id is None:
                    raise Ungueltig("Eine Annahme braucht eine Projektleitung")
                _gefunden(b.mitglieder, projektleitung_id)
                if letzte is None:
                    sperre = "keine_bewertung"
                elif letzte.angaben_stand != _stand_jetzt(b, projekt_id):
                    sperre = "bewertung_veraltet"
                elif letzte.prozent < b.schwelle:
                    sperre = "unter_schwelle"
                else:
                    sperre = None  # gedeckt: eine Annahme ohne Ueberstimmen, auch wenn es verlangt war
                if sperre is not None and not ueberstimmen:
                    raise Gesperrt(sperre)
                ueberstimmt = sperre is not None
            if (art != "angenommen" or ueberstimmt) and not text:
                raise Ungueltig("Dafür braucht es eine Begründung")
            entscheidung = Entscheidung(id=_kennung(), projekt_id=projekt_id, zeit=jetzt, art=art, von_id=urheber_id,
                                        begruendung=text, ueberstimmt=ueberstimmt,
                                        prozent=letzte.prozent if letzte is not None else None, schwelle=b.schwelle)
            b.entscheidungen.append(entscheidung)
            leitung = projektleitung_id if art == "angenommen" else projekt.projektleitung_id
            b.projekte[projekt_id] = replace(projekt, stand=art, projektleitung_id=leitung)
            # Nach der Entscheidung steht der Wert fest: ein Lauf, der noch offen ist, wird verworfen
            # (`Veraltet` beim Speichern). Neu bewertet wird nur, wenn eine Leitung es verlangt.
            for auftrag in list(b.pruefauftraege.values()):
                if auftrag.projekt_id == projekt_id and auftrag.stand == "offen":
                    b.pruefauftraege[auftrag.id] = replace(auftrag, stand="veraltet", beendet_am=jetzt)
            neu = f"angenommen (überstimmt): {text}" if ueberstimmt else art
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "entscheidung", projekt.stand, neu)
            return entscheidung

    def vorziehen_setzen(self, org: str, projekt_id: str, grund: str,
                         urheber_id: str, jetzt: datetime) -> Vorziehen:
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            if projekt.stand not in _VORZIEHBAR:
                raise Gesperrt("falscher_stand")
            if _aktives_vorziehen(b, projekt_id) is not None:
                raise Doppelt(projekt_id)
            text = _text(grund)
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            vorziehen = Vorziehen(id=_kennung(), projekt_id=projekt_id, gesetzt_von_id=urheber_id,
                                  gesetzt_am=jetzt, grund=text)
            b.vorziehen[vorziehen.id] = vorziehen
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "vorgezogen", "", text)
            return vorziehen

    def vorziehen_entfernen(self, org: str, projekt_id: str, grund: str,
                            urheber_id: str, jetzt: datetime) -> Vorziehen:
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            alt = _aktives_vorziehen(b, projekt_id)
            if alt is None:
                raise NichtGefunden(projekt_id)
            text = _text(grund)
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            # Der Datensatz bleibt; er haelt fest, wer es wann und warum entfernt hat.
            neu = replace(alt, entfernt_von_id=urheber_id, entfernt_am=jetzt, entfernt_grund=text)
            b.vorziehen[alt.id] = neu
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "vorziehen_entfernt", alt.grund, text)
            return neu

    # --- Kapazitaet, ohne Verlauf (gehoert zu keinem Projekt) -----------------------------
    def kapazitaet_setzen(self, org: str, abteilung_id: str, monat: str, tage: int,
                          urheber_id: str, jetzt: datetime) -> Kapazitaet:
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)
            if not (isinstance(monat, str) and monat_gueltig(monat)):
                raise Ungueltig(MONAT_FEHLER)
            # bool ist eine Unterklasse von int, zaehlt hier aber nicht als Zahl.
            if not isinstance(tage, int) or isinstance(tage, bool) or not 0 <= tage <= _TAGE_MAX:
                raise Ungueltig(f"Kapazität muss eine ganze Zahl von 0 bis {_TAGE_MAX} Personentagen sein")
            kapazitaet = Kapazitaet(abteilung_id=abteilung_id, monat=monat, tage=tage,
                                    gesetzt_von_id=urheber_id, gesetzt_am=jetzt)
            b.kapazitaeten[(abteilung_id, monat)] = kapazitaet
            return kapazitaet

    # --- Tagesgrenzen je Lauf, ohne Verlauf (lauf.py) -------------------------------------
    def lauf_buchen(self, org: str, lauf: Lauf, jetzt: datetime) -> None:
        """Zaehlt einen Aufruf; `LaufErschoepft`, wenn der Tag (UTC) schon voll ist, dann zaehlt er nicht."""
        with self._schloss:
            schluessel = _lauf_schluessel(org, lauf, jetzt)
            stand = self._laeufe.get(schluessel, 0)
            if stand >= GRENZE[lauf]:
                raise LaufErschoepft(lauf)
            self._laeufe[schluessel] = stand + 1

    def lauf_stand(self, org: str, lauf: Lauf, jetzt: datetime) -> int:
        with self._schloss:
            return self._laeufe.get(_lauf_schluessel(org, lauf, jetzt), 0)

    # --- Gespraech zum Einreichen (gespraech.py), ohne Verlauf bis zum Uebernehmen --------------
    def gespraech_beginnen(self, org: str, mitglied_id: str, jetzt: datetime) -> Gespraech:
        """Siehe `Speicher.gespraech_beginnen`: ein leeres offenes Gespraech der Person wird wiederverwendet."""
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, mitglied_id)
            leer = next((g for g in b.gespraeche.values()
                         if g.mitglied_id == mitglied_id and g.stand == "offen" and not g.nachrichten), None)
            if leer is not None:
                return leer
            gespraech = Gespraech(id=_kennung(), mitglied_id=mitglied_id, begonnen_am=jetzt, stand="offen",
                                  nachrichten=(), entwurf=Entwurf(), vorhaben_id=None, wartet_seit=None)
            b.gespraeche[gespraech.id] = gespraech
            return gespraech

    def gespraech(self, org: str, gespraech_id: str) -> Gespraech | None:
        """Das Gespraech, gleich wessen; ob jemand es sehen darf, prueft der Dienst ueber `mitglied_id`."""
        with self._schloss:
            return self._bestand(org).gespraeche.get(gespraech_id)

    def gespraeche_von(self, org: str, mitglied_id: str) -> list[Gespraech]:
        """Die Gespraeche der Person, das neueste zuerst."""
        with self._schloss:
            eigene = [g for g in reversed(self._bestand(org).gespraeche.values()) if g.mitglied_id == mitglied_id]
            return sorted(eigene, key=lambda g: g.begonnen_am, reverse=True)  # stabil: bei Gleichstand das spaetere

    def nachricht_annehmen(self, org: str, gespraech_id: str, mitglied_id: str, text: str,
                           jetzt: datetime) -> Gespraech:
        with self._schloss:
            b = self._bestand(org)
            alt = _eigenes_gespraech(b, gespraech_id, mitglied_id)
            if alt.stand == "uebernommen":
                raise Gesperrt("uebernommen")
            if wartet_noch(alt, jetzt):
                raise Gesperrt("antwortet_noch")
            inhalt = _nachricht_text(text, "Nachricht")
            if sum(n.rolle == "person" for n in alt.nachrichten) >= _NACHRICHTEN_MAX:
                raise Ungueltig(f"Höchstens {_NACHRICHTEN_MAX} Nachrichten je Gespräch")
            neu = replace(alt, nachrichten=(*alt.nachrichten, Nachricht("person", inhalt, jetzt)), stand="wartet",
                          wartet_seit=jetzt)
            b.gespraeche[gespraech_id] = neu
            return neu

    def antwort_speichern(self, org: str, gespraech_id: str, text: str, entwurf: Entwurf,
                          jetzt: datetime, seit: datetime) -> Gespraech:
        """Die Antwort des Agenten und der ergaenzte Entwurf (aus `entwurf_ergaenzen`); danach `offen`.

        `seit` ist `wartet_seit` des Gespraechs, mit dem der Schritt begann. Gehoert die Antwort nicht
        zum laufenden Schritt (schon beantwortet, oder ein neuerer Schritt laeuft), wirft der Aufruf
        `Veraltet` und aendert nichts.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _laufender_schritt(b, gespraech_id, seit)
            inhalt = _nachricht_text(_vom_modell(text), "Antwort")
            if not isinstance(entwurf, Entwurf):
                raise Ungueltig("Entwurf hat nicht die richtige Form")
            if _irgendwo_nullzeichen(entwurf):  # `entwurf_ergaenzen` laesst keins durch; der Speicher haelt es auch
                raise Ungueltig(NULLZEICHEN)
            neu = replace(alt, nachrichten=(*alt.nachrichten, Nachricht("agent", inhalt, jetzt)), entwurf=entwurf,
                          stand="offen", wartet_seit=None)
            b.gespraeche[gespraech_id] = neu
            return neu

    def antwort_gescheitert(self, org: str, gespraech_id: str, satz: str, jetzt: datetime,
                            seit: datetime) -> Gespraech:
        """Der Agent hat keine brauchbare Antwort: ein fester `satz` des Dienstes, nie Text des Modells.

        `seit` wie bei `antwort_speichern`; nur der laufende Schritt kann scheitern, sonst `Veraltet`.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _laufender_schritt(b, gespraech_id, seit)
            inhalt = _nachricht_text(_vom_modell(satz), "Satz")
            neu = replace(alt, nachrichten=(*alt.nachrichten, Nachricht("agent", inhalt, jetzt)), stand="offen",
                          wartet_seit=None)
            b.gespraeche[gespraech_id] = neu
            return neu

    def gespraech_uebernehmen(self, org: str, gespraech_id: str, mitglied_id: str, jetzt: datetime) -> Projekt:
        """Legt aus dem Entwurf das Vorhaben der Person mit allen Belegen an, alles unter einem Schloss.

        Erst wird alles geprueft, dann wird geschrieben: scheitert eine Pruefung, bleibt nichts zurueck.
        Das Vorhaben steht danach wie eines aus dem Formular im Stand `vorhaben`, unbestaetigt. Nennt der
        Entwurf ein Ziel, das inzwischen beendet ist, faellt es weg: Das Gespraech zeigt nur Ziele, die
        noch zur Auswahl stehen, also wird uebernommen, was die Person dort sieht.
        """
        with self._schloss:
            b = self._bestand(org)
            gespraech = _eigenes_gespraech(b, gespraech_id, mitglied_id)
            _gefunden(b.mitglieder, mitglied_id)
            if gespraech.stand == "uebernommen":
                raise Gesperrt("uebernommen")
            if wartet_noch(gespraech, jetzt):  # ein liegen gebliebenes Warten zaehlt wie `offen`
                raise Gesperrt("antwortet_noch")
            entwurf = gespraech.entwurf
            fehlt = entwurf_fehlt(entwurf)
            if fehlt:
                raise Unvollstaendig(fehlt)
            angaben = angaben_aus(entwurf)
            ziel = b.ziele.get(angaben.ziel_id) if angaben.ziel_id is not None else None
            if ziel is not None and ziel.beendet_am is not None:
                angaben = replace(angaben, ziel_id=None)
            _angaben_gueltig(b, angaben)
            for beleg in entwurf.belege:
                grund = beleg_pruefen(beleg.zu, beleg.beschreibung, beleg.verweis)
                if grund is not None:
                    raise Ungueltig(grund)
            if len(entwurf.belege) > _BELEGE_MAX:
                raise Ungueltig(f"Höchstens {_BELEGE_MAX} Belege je Vorhaben")

            projekt = self._vorhaben_anlegen_ohne_schloss(b, angaben, mitglied_id, jetzt)
            for beleg in entwurf.belege:
                self._beleg_anlegen_ohne_schloss(b, projekt.id, beleg.zu, beleg.beschreibung, beleg.verweis,
                                                 mitglied_id, jetzt)
            b.gespraeche[gespraech_id] = replace(gespraech, stand="uebernommen", vorhaben_id=projekt.id, wartet_seit=None)
            self._anhaengen(b, projekt.id, mitglied_id, jetzt, "aus_gespraech", "", "Aus dem Gespräch übernommen")
            return b.projekte[projekt.id]  # nach den Belegen, wie es jetzt steht

    # --- Plan-Vorschlag des Agenten (plan.py) -------------------------------------------------
    def plan(self, org: str, plan_id: str) -> PlanVorschlag | None:
        with self._schloss:
            return self._bestand(org).plaene.get(plan_id)

    def plaene(self, org: str, projekt_id: str) -> list[PlanVorschlag]:
        """Die Vorschlaege zum Projekt, der neueste zuerst."""
        with self._schloss:
            eigene = [p for p in reversed(self._bestand(org).plaene.values()) if p.projekt_id == projekt_id]
            return sorted(eigene, key=lambda p: p.angelegt_am, reverse=True)  # stabil: bei Gleichstand das spaetere

    def plan_anlegen(self, org: str, projekt_id: str, jetzt: datetime) -> PlanVorschlag:
        """Ein neuer Vorschlag im Stand `entsteht`, ohne Verlaufseintrag; der Planer fuellt ihn danach.

        Nur fuer ein angenommenes Projekt (sonst `Gesperrt("nicht_angenommen")`) und nur, wenn kein
        anderer Vorschlag `entsteht` oder `offen` ist (sonst `Gesperrt("plan_offen")`). Ein Vorschlag,
        der seit `PLAN_FRIST` oder laenger `entsteht`, gilt als liegen geblieben: er wird mit Grund
        `nicht_erreichbar` gescheitert gesetzt, mit demselben Verlaufseintrag wie `plan_scheitern`
        (Agent, ohne Urheber), und sperrt nicht mehr.
        """
        with self._schloss:
            b = self._bestand(org)
            projekt = _gefunden(b.projekte, projekt_id)
            for alt in list(b.plaene.values()):
                if alt.projekt_id == projekt_id and alt.stand == "entsteht" and jetzt - alt.angelegt_am >= PLAN_FRIST:
                    # Abgelaufen ist abgelaufen, auch wenn der neue Vorschlag gleich gesperrt wird.
                    b.plaene[alt.id] = replace(alt, stand="gescheitert", verworfen_grund="nicht_erreichbar")
                    self._anhaengen(b, projekt_id, "", jetzt, "plan_gescheitert", "", "nicht_erreichbar")
            if projekt.stand != "angenommen":
                raise Gesperrt("nicht_angenommen")
            if any(p.projekt_id == projekt_id and p.stand in ("entsteht", "offen") for p in b.plaene.values()):
                raise Gesperrt("plan_offen")
            plan = PlanVorschlag(id=_kennung(), projekt_id=projekt_id, stand="entsteht", anteile=(), begruendung="",
                                 ganz_bestaetigt_von_id=None, ganz_bestaetigt_am=None, verworfen_grund="",
                                 angelegt_am=jetzt)
            b.plaene[plan.id] = plan
            return plan

    def plan_fuellen(self, org: str, plan_id: str, anteile: tuple[PlanAnteil, ...], begruendung: str,
                     jetzt: datetime) -> PlanVorschlag:
        """Der Vorschlag des Planers (aus `plan_pruefen`); danach `offen`, noch von niemandem bestaetigt.

        Nur solange er `entsteht`, sonst `Veraltet` und nichts aendert sich. Der Verlaufseintrag hat
        keinen Urheber: geschrieben hat der Agent, keine Person.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _entstehender_plan(b, plan_id)
            anteile = _plan_vom_modell(anteile)  # Titel und Begruendung schrieb der Planer
            fehler = plan_anteile_fehler(anteile)
            if fehler is not None:
                raise Ungueltig(fehler)
            for anteil in anteile:
                _gefunden(b.abteilungen, anteil.abteilung_id)
            text = plan_begruendung(_vom_modell(begruendung))
            if text is None:
                raise Ungueltig(f"Begründung muss 1 bis {PLAN_BEGRUENDUNG_MAX} Zeichen haben")
            # Bestaetigt wird nur hier im Speicher, nie mit dem Vorschlag.
            sauber = tuple(replace(a, pakete=tuple(replace(p, titel=p.titel.strip()) for p in a.pakete),
                                   bestaetigt_von_id=None, bestaetigt_am=None) for a in anteile)
            neu = replace(alt, stand="offen", anteile=sauber, begruendung=text)
            b.plaene[plan_id] = neu
            namen = ", ".join(b.abteilungen[a.abteilung_id].name for a in sauber)
            self._anhaengen(b, alt.projekt_id, "", jetzt, "plan_vorgeschlagen", "", namen)
            return neu

    def plan_scheitern(self, org: str, plan_id: str, grund: str, jetzt: datetime) -> PlanVorschlag:
        """Der Lauf brachte keinen Plan; `grund` ist ein Grundwort des Dienstes. Nur solange er `entsteht`."""
        with self._schloss:
            b = self._bestand(org)
            alt = _entstehender_plan(b, plan_id)
            text = _text(_vom_modell(grund))  # ein Grundwort des Dienstes, wie beim Pruefauftrag ohne Nullzeichen
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            neu = replace(alt, stand="gescheitert", verworfen_grund=text)
            b.plaene[plan_id] = neu
            self._anhaengen(b, alt.projekt_id, "", jetzt, "plan_gescheitert", "", text)
            return neu

    def plan_anteil_bestaetigen(self, org: str, plan_id: str, abteilung_id: str, urheber_id: str,
                                jetzt: datetime) -> PlanVorschlag:
        """Die Leitung der Abteilung bestaetigt ihren Anteil (hat die Abteilung keine Leitung, die
        Geschaeftsfuehrung). Rechte prueft der Dienst; unter dem Schloss auch der Speicher
        (`_nur_wer_den_anteil_bestaetigen_darf`), nach dem Wechsel einer Einordnung also mit dem Stand von jetzt.

        Eine Abteilung ohne Anteil im Plan: `NichtGefunden`; schon bestaetigt: `Doppelt`. Ist es die
        letzte fehlende Bestaetigung, wirkt der Plan (siehe `_bestaetigung_eintragen`).
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _offener_plan(b, plan_id)
            _gefunden(b.mitglieder, urheber_id)
            stelle = next((i for i, a in enumerate(alt.anteile) if a.abteilung_id == abteilung_id), None)
            if stelle is None:
                raise NichtGefunden(abteilung_id)
            _nur_wer_den_anteil_bestaetigen_darf(b, abteilung_id, urheber_id)  # wie die Route: 404, dann 403, dann 409
            if alt.anteile[stelle].bestaetigt_von_id is not None:
                raise Doppelt(abteilung_id)
            anteile = list(alt.anteile)
            anteile[stelle] = replace(anteile[stelle], bestaetigt_von_id=urheber_id, bestaetigt_am=jetzt)
            return self._bestaetigung_eintragen(b, replace(alt, anteile=tuple(anteile)), urheber_id, jetzt,
                                                "plan_anteil_bestaetigt", b.abteilungen[abteilung_id].name)

    def plan_ganz_bestaetigen(self, org: str, plan_id: str, urheber_id: str, jetzt: datetime) -> PlanVorschlag:
        """Die Projektleitung bestaetigt den ganzen Plan; zweimal: `Doppelt`. Rechte prueft der Dienst; ob `urheber_id`
        jetzt die Projektleitung ist, auch der Speicher unter dem Schloss (`nur_die_projektleitung`): Hat die
        Geschaeftsfuehrung inzwischen eine neue benannt, wirkt die Bestaetigung der alten nicht."""
        with self._schloss:
            b = self._bestand(org)
            alt = _offener_plan(b, plan_id)
            _gefunden(b.mitglieder, urheber_id)
            nur_die_projektleitung(_gefunden(b.projekte, alt.projekt_id), urheber_id)
            if alt.ganz_bestaetigt_von_id is not None:
                raise Doppelt(plan_id)
            neu = replace(alt, ganz_bestaetigt_von_id=urheber_id, ganz_bestaetigt_am=jetzt)
            return self._bestaetigung_eintragen(b, neu, urheber_id, jetzt, "plan_bestaetigt", "")

    def plan_verwerfen(self, org: str, plan_id: str, grund: str, urheber_id: str, jetzt: datetime) -> PlanVorschlag:
        """Eine Person verwirft einen offenen Vorschlag mit Grund; danach ist ein neuer moeglich.

        Ein liegen gebliebener (seit `PLAN_FRIST` entstehender) Vorschlag wird erst gescheitert gesetzt
        wie in `plan_anlegen`, dann verworfen; siehe `Speicher.plan_verwerfen`. Verwerfen darf, wer jetzt die
        Projektleitung ist oder in der Geschaeftsfuehrung (wie `rechte.darf_plan_verwerfen`), geprueft auch unter dem
        Schloss; sonst `Gesperrt("nicht_projektleitung")`.
        """
        with self._schloss:
            b = self._bestand(org)
            plan = _gefunden(b.plaene, plan_id)
            liegt = plan.stand == "entsteht" and jetzt - plan.angelegt_am >= PLAN_FRIST
            alt = plan if liegt else _offener_plan(b, plan_id)
            _gefunden(b.mitglieder, urheber_id)
            if not _in_der_geschaeftsfuehrung(b, urheber_id):
                nur_die_projektleitung(_gefunden(b.projekte, alt.projekt_id), urheber_id)
            text = _text(grund)
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            if liegt:  # erst hier wird geschrieben: alles oben ist geprueft
                alt = replace(alt, stand="gescheitert", verworfen_grund="nicht_erreichbar")
                b.plaene[plan_id] = alt
                self._anhaengen(b, alt.projekt_id, "", jetzt, "plan_gescheitert", "", "nicht_erreichbar")
            neu = replace(alt, stand="verworfen", verworfen_grund=text)
            b.plaene[plan_id] = neu
            self._anhaengen(b, alt.projekt_id, urheber_id, jetzt, "plan_verworfen", alt.stand, text)
            return neu

    def _bestaetigung_eintragen(self, b: _Bestand, neu: PlanVorschlag, urheber_id: str, jetzt: datetime,
                                art: str, wert: str) -> PlanVorschlag:
        """Haelt eine Bestaetigung fest; ist es die letzte, wirkt der Plan im selben Zug (Schloss gehalten).

        Wirken heisst: alle Anteile und Pakete anlegen, das Projekt auf `laeuft`, den Plan auf `gilt`,
        jeder Verlaufseintrag mit der bestaetigenden Person als Urheber. Vorher wird alles geprueft:
        ist das Projekt nicht mehr angenommen (`Gesperrt("nicht_angenommen")`) oder hat eine Abteilung
        schon einen Anteil (`Gesperrt("anteil_vorhanden")`; nicht `Doppelt`, das hiesse "schon
        bestaetigt") oder fehlt einem externen Projekt der unterschriebene Vertrag
        (`Gesperrt("vertrag_fehlt")`), bleibt alles, wie es war, auch die Bestaetigung selbst.
        """
        fertig = neu.ganz_bestaetigt_von_id is not None and all(a.bestaetigt_von_id is not None for a in neu.anteile)
        if fertig:
            projekt = _gefunden(b.projekte, neu.projekt_id)
            if projekt.stand != "angenommen":
                raise Gesperrt("nicht_angenommen")
            if projekt.art == "extern" and projekt.vertragsstand != "unterschrieben":
                raise Gesperrt("vertrag_fehlt")  # der Plan bleibt offen, bis der Vertrag eingetragen ist
            fehler = plan_anteile_fehler(neu.anteile)
            if fehler is not None:
                raise Ungueltig(fehler)
            for anteil in neu.anteile:
                _gefunden(b.abteilungen, anteil.abteilung_id)
                if _anteil_der_abteilung(b, projekt.id, anteil.abteilung_id) is not None:
                    raise Gesperrt("anteil_vorhanden")
        # Ab hier wird geschrieben; die Teile unten koennen nach der Pruefung oben nicht mehr scheitern.
        b.plaene[neu.id] = neu
        self._anhaengen(b, neu.projekt_id, urheber_id, jetzt, art, "", wert)
        if not fertig:
            return neu
        for vorschlag in neu.anteile:
            anteil = self._anteil_anlegen_ohne_schloss(b, neu.projekt_id, vorschlag.abteilung_id,
                                                       vorschlag.start_monat, vorschlag.end_monat, urheber_id, jetzt)
            for paket in vorschlag.pakete:
                self._paket_anlegen_ohne_schloss(b, anteil.id, paket.titel, paket.aufwand_pt, urheber_id, jetzt)
        projekt = b.projekte[neu.projekt_id]
        b.projekte[projekt.id] = replace(projekt, stand="laeuft")
        self._anhaengen(b, projekt.id, urheber_id, jetzt, "plan_gilt", projekt.stand, "laeuft")
        gilt = replace(neu, stand="gilt")
        b.plaene[neu.id] = gilt
        return gilt

    # --- Vertrag und Protokoll der Zugriffe --------------------------------------------------
    def vertrag_setzen(self, org: str, projekt_id: str, stand: Vertragsstand, verweis: str,
                       urheber_id: str, jetzt: datetime) -> Projekt:
        """Setzt Vertragsstand und Verweis zusammen. Rechte prueft der Dienst; ob `urheber_id` die
        Projektleitung ist, prueft auch der Speicher unter dem Schloss (`nur_die_projektleitung`).

        Ein internes Projekt hat keinen Vertrag: `Gesperrt("intern_ohne_vertrag")`, auch fuer `kein`.
        Vor `angenommen`: `Gesperrt("nicht_angenommen")`. Stand und Verweis prueft `modell.vertrag_fehler`
        (`Ungueltig`); der Verweis wird ohne Rand gespeichert. Derselbe Stand mit demselben Verweis aendert
        nichts. Sonst ein Eintrag `vertrag` mit altem und neuem Stand; ist der Verweis neu, steht hinter
        dem neuen Stand nur "(Verweis geändert)", nie sein Wert.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            if alt.art != "extern":
                raise Gesperrt("intern_ohne_vertrag")
            if not vertrag_setzbar(alt):
                raise Gesperrt("nicht_angenommen")
            nur_die_projektleitung(alt, urheber_id)
            text = verweis.strip() if isinstance(verweis, str) else verweis
            fehler = vertrag_fehler(stand, text)
            if fehler is not None:
                raise Ungueltig(fehler)
            if (stand, text) == (alt.vertragsstand, alt.vertrag_verweis):
                return alt
            neu = replace(alt, vertragsstand=stand, vertrag_verweis=text)
            b.projekte[projekt_id] = neu
            wert = stand if text == alt.vertrag_verweis else f"{stand} (Verweis geändert)"
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "vertrag", alt.vertragsstand, wert)
            return neu

    def zugriff_festhalten(self, org: str, mitglied_id: str, projekt_id: str, feld: str, weg: str,
                           jetzt: datetime) -> None:
        """Haelt fest, dass `mitglied_id` ueber `weg` das vertrauliche Feld `feld` des Projekts bekam."""
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, mitglied_id)
            _gefunden(b.projekte, projekt_id)
            if not (isinstance(feld, str) and feld and isinstance(weg, str) and weg):
                raise Ungueltig("Feld und Weg eines Zugriffs dürfen nicht leer sein")
            if hat_nullzeichen(feld, weg):
                raise Ungueltig(NULLZEICHEN)
            b.zugriffe.append(Zugriff(id=_kennung(), zeit=jetzt, mitglied_id=mitglied_id, projekt_id=projekt_id,
                                      feld=feld, weg=weg))

    def zugriffe(self, org: str, hoechstens: int = _ZUGRIFFE_MAX) -> list[Zugriff]:
        """Die juengsten `hoechstens` Zugriffe, der neueste zuerst."""
        hoechstens_pruefen(hoechstens)
        with self._schloss:
            return list(reversed(self._bestand(org).zugriffe))[:hoechstens]

    # --- Nach der Annahme: Angaben pflegen, Projektleitung neu benennen ----------------------
    def angaben_pflegen(self, org: str, projekt_id: str, name: str | None, termin: date | None | Literal["leer"],
                        auftraggeber: str | None, urheber_id: str, jetzt: datetime) -> Projekt:
        """Name, Termin und Auftraggeber eines angenommenen Projekts. Rechte prueft der Dienst; ob `urheber_id`
        die Projektleitung ist, prueft auch der Speicher unter dem Schloss (`nur_die_projektleitung`).

        None laesst ein Feld, wie es ist; `termin="leer"` nimmt den Termin weg. Vor `angenommen`:
        `Gesperrt("nicht_angenommen")`. Die Grenzen sind die beim Einreichen (`_pflege_fehler`), Texte
        werden ohne Rand gespeichert. Aendert sich dabei nichts: `Ungueltig`. Je geaendertem Feld ein
        Eintrag (`name`, `termin`, `auftraggeber`) mit altem und neuem Wert. Die Einreichung bleibt, wie
        sie war: Sie ist, was bewertet wurde.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.projekte, projekt_id)
            _gefunden(b.mitglieder, urheber_id)
            if not pflegbar(alt):
                raise Gesperrt("nicht_angenommen")
            nur_die_projektleitung(alt, urheber_id)
            name = name.strip() if isinstance(name, str) else name
            auftraggeber = auftraggeber.strip() if isinstance(auftraggeber, str) else auftraggeber
            fehler = _pflege_fehler(alt.art, name, termin, auftraggeber)
            if fehler is not None:
                raise Ungueltig(fehler)
            neu = replace(alt, name=alt.name if name is None else name,
                          termin=alt.termin if termin is None else (None if termin == "leer" else termin),
                          auftraggeber=alt.auftraggeber if auftraggeber is None else auftraggeber)
            if neu == alt:
                raise Ungueltig("An den Angaben ändert sich nichts")
            b.projekte[projekt_id] = neu
            if neu.name != alt.name:
                self._anhaengen(b, projekt_id, urheber_id, jetzt, "name", alt.name, neu.name)
            if neu.termin != alt.termin:
                self._anhaengen(b, projekt_id, urheber_id, jetzt, "termin", _tag_text(alt.termin),
                                _tag_text(neu.termin))
            if neu.auftraggeber != alt.auftraggeber:
                self._anhaengen(b, projekt_id, urheber_id, jetzt, "auftraggeber", alt.auftraggeber,
                                neu.auftraggeber)
            return neu

    def projektleitung_benennen(self, org: str, projekt_id: str, mitglied_id: str, begruendung: str,
                                urheber_id: str, jetzt: datetime) -> Projekt:
        """Eine neue Projektleitung, mit Begruendung. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Unbekanntes oder fremdes Mitglied: `NichtGefunden`. Vor `angenommen`: `Gesperrt("nicht_angenommen")`.
        Begruendung 1 bis 1000 Zeichen, dieselbe Person noch einmal: `Ungueltig`. Ein Eintrag
        `projektleitung` mit dem alten Namen und "<neuer Name>: <Begruendung>". Ein offener Plan-Vorschlag
        wartet danach auf die Bestaetigung der neuen Projektleitung: Hatte die alte das Ganze schon
        bestaetigt, faellt das weg, mit einem Eintrag `plan_ganz_aufgehoben` (neu: wer bestaetigt hatte).
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.projekte, projekt_id)
            neue_leitung = _gefunden(b.mitglieder, mitglied_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            if not pflegbar(alt):
                raise Gesperrt("nicht_angenommen")
            text = _text(begruendung)
            if text is None:
                raise Ungueltig(f"Begründung muss 1 bis {_TEXT_MAX} Zeichen haben")
            if neue_leitung.id == alt.projektleitung_id:
                raise Ungueltig("Diese Person ist schon die Projektleitung")
            neu = replace(alt, projektleitung_id=neue_leitung.id)
            b.projekte[projekt_id] = neu
            bisher = b.mitglieder.get(alt.projektleitung_id) if alt.projektleitung_id is not None else None
            self._anhaengen(b, projekt_id, urheber_id, jetzt, "projektleitung", bisher.name if bisher else "",
                            f"{neue_leitung.name}: {text}")
            for plan in list(b.plaene.values()):
                if plan.projekt_id == projekt_id and plan.stand == "offen" and plan.ganz_bestaetigt_von_id:
                    bestaetigt = b.mitglieder.get(plan.ganz_bestaetigt_von_id)
                    b.plaene[plan.id] = replace(plan, ganz_bestaetigt_von_id=None, ganz_bestaetigt_am=None)
                    self._anhaengen(b, projekt_id, urheber_id, jetzt, "plan_ganz_aufgehoben", "",
                                    bestaetigt.name if bestaetigt else "")
            return neu

    # --- Die Organisation pflegen: Abteilungen und Ziele, mit dem Verlauf der Organisation ------
    def _org_anhaengen(self, b: _Bestand, urheber_id: str, jetzt: datetime, art: str, alt: str, neu: str) -> None:
        b.org_verlauf.append(OrgEintrag(id=_kennung(), zeit=jetzt, urheber_id=urheber_id, art=art, alt=alt, neu=neu))

    @staticmethod
    def _abteilung_frei(b: _Bestand, name: str, ausser: str | None = None) -> None:
        """`Doppelt`, wenn eine andere Abteilung so heisst, ohne Ruecksicht auf Gross- und Kleinschreibung."""
        gesucht = name.casefold()
        if any(a.name.strip().casefold() == gesucht for a in b.abteilungen.values() if a.id != ausser):
            raise Doppelt(name)

    def abteilung_anlegen(self, org: str, name: str, urheber_id: str, jetzt: datetime) -> Abteilung:
        """Eine neue Abteilung. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Name ohne Rand, 1 bis 80 Zeichen in einer Zeile (`Ungueltig`); heisst eine Abteilung schon so, ohne
        Ruecksicht auf Gross- und Kleinschreibung: `Doppelt`. Ein Eintrag `abteilung_angelegt` (neu: der Name).
        """
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, urheber_id)  # legt auch keine Organisation an, die es nicht gibt
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            text = _zeile(name, "Name einer Abteilung", ABTEILUNG_NAME_MAX)
            self._abteilung_frei(b, text)
            abteilung = Abteilung(id=_kennung(), name=text)
            b.abteilungen[abteilung.id] = abteilung
            self._org_anhaengen(b, urheber_id, jetzt, "abteilung_angelegt", "", text)
            return abteilung

    def abteilung_umbenennen(self, org: str, abteilung_id: str, name: str, urheber_id: str,
                             jetzt: datetime) -> Abteilung:
        """Ein neuer Name fuer eine Abteilung. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Grenzen und `Doppelt` wie beim Anlegen; die Abteilung selbst zaehlt nicht als Doppel (nur Gross und
        Klein aendern geht). Derselbe Name noch einmal: `Ungueltig`. Ein Eintrag `abteilung_umbenannt`.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            text = _zeile(name, "Name einer Abteilung", ABTEILUNG_NAME_MAX)
            if text == alt.name:
                raise Ungueltig("Die Abteilung heißt schon so")
            self._abteilung_frei(b, text, ausser=alt.id)
            neu = replace(alt, name=text)
            b.abteilungen[alt.id] = neu
            self._org_anhaengen(b, urheber_id, jetzt, "abteilung_umbenannt", alt.name, text)
            return neu

    def ziel_anlegen(self, org: str, text: str, urheber_id: str, jetzt: datetime) -> Ziel:
        """Ein neues Unternehmensziel. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Text ohne Rand, 1 bis 300 Zeichen in einer Zeile (`Ungueltig`). Ein Eintrag `ziel_angelegt`.
        """
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            wert = _zeile(text, "Text eines Ziels", ZIEL_TEXT_MAX)
            ziel = Ziel(id=_kennung(), text=wert)
            b.ziele[ziel.id] = ziel
            self._org_anhaengen(b, urheber_id, jetzt, "ziel_angelegt", "", wert)
            return ziel

    def ziel_beenden(self, org: str, ziel_id: str, grund: str, urheber_id: str, jetzt: datetime) -> Ziel:
        """Beendet ein Ziel, mit Grund. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Grund 1 bis 1000 Zeichen (`Ungueltig`); schon beendet: `Gesperrt("schon_beendet")`. Ein Eintrag
        `ziel_beendet` mit dem Text des Ziels und dem Grund. Vorhaben, die das Ziel nennen, behalten es.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.ziele, ziel_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            if alt.beendet_am is not None:
                raise Gesperrt("schon_beendet")
            text = _text(grund)
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            neu = replace(alt, beendet_am=jetzt)
            b.ziele[alt.id] = neu
            self._org_anhaengen(b, urheber_id, jetzt, "ziel_beendet", alt.text, text)
            return neu

    def org_verlauf(self, org: str, hoechstens: int = _ORG_VERLAUF_MAX) -> list[OrgEintrag]:
        """Die juengsten `hoechstens` Eintraege im Verlauf der Organisation, der neueste zuerst."""
        hoechstens_pruefen(hoechstens)
        with self._schloss:
            return list(reversed(self._bestand(org).org_verlauf))[:hoechstens]

    # --- Anwaerter und Einordnung: wer neu kommt, meldet sich; die Geschaeftsfuehrung ordnet ein ---
    def eingerichtet(self, org: str) -> bool:
        """Ob es die Organisation gibt. Sie entsteht nur mit der ersten Geschaeftsfuehrung (verwalten.py) oder beim
        Befuellen; vorher nimmt `anwaerter_melden` niemanden an (`NichtGefunden`)."""
        with self._schloss:
            return org in self._orgs

    def mitglied_zu_kennung(self, org: str, kennung: str) -> Mitglied | None:
        """Das Mitglied mit dieser Zugangskennung, oder None (Anwaerter, unbekannt oder andere Organisation)."""
        with self._schloss:
            return _mitglied_mit_kennung(self._bestand(org), kennung)

    def anwaerter(self, org: str) -> list[Anwaerter]:
        """Die wartenden Anwaerter, in der Reihenfolge ihrer Meldung."""
        with self._schloss:
            return list(self._bestand(org).anwaerter.values())

    def anwaerter_melden(self, org: str, kennung: str, name: str, jetzt: datetime) -> Anwaerter:
        """Eine Kennung des Zugangsdienstes meldet sich mit ihrem Namen und wartet dann auf die Einordnung.

        Die Organisation muss es geben (`NichtGefunden`). Kennung und Name pruefen `_zugang` und `_zeile`
        (`Ungueltig`; der Name ohne Rand, 1 bis 80 Zeichen in einer Zeile). Ist die Kennung schon Mitglied oder
        Anwaerter: `Doppelt`. Wurde sie vor weniger als `ABGELEHNT_SPERRE` abgelehnt: `Gesperrt("abgelehnt")`.
        Ein Eintrag `anwaerter_gemeldet` (neu: der Name) ohne Urheber, denn ein Anwaerter ist kein Mitglied.
        """
        with self._schloss:
            b = self._orgs.get(org)
            if b is None:
                raise NichtGefunden(org)
            kennung = _zugang(kennung)
            text = _zeile(name, "Name", MITGLIED_NAME_MAX)
            if _mitglied_mit_kennung(b, kennung) is not None or any(a.kennung == kennung
                                                                     for a in b.anwaerter.values()):
                raise Doppelt(kennung)
            abgelehnt_am = b.abgelehnt.get(kennung)
            if abgelehnt_am is not None and jetzt - abgelehnt_am < ABGELEHNT_SPERRE:
                raise Gesperrt("abgelehnt")
            anwaerter = Anwaerter(id=_kennung(), kennung=kennung, name=text, gemeldet_am=jetzt)
            b.anwaerter[anwaerter.id] = anwaerter
            self._org_anhaengen(b, "", jetzt, "anwaerter_gemeldet", "", text)
            return anwaerter

    def einordnen(self, org: str, anwaerter_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                  jetzt: datetime) -> Mitglied:
        """Macht aus einem Anwaerter ein Mitglied mit Abteilung und Stufe. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Unbekannter Anwaerter, unbekannte Abteilung: `NichtGefunden`; eine Stufe, die es nicht gibt: `Ungueltig`;
        ist seine Kennung inzwischen schon ein Mitglied: `Doppelt` (eine Kennung gehoert hoechstens einem Mitglied).
        Das Mitglied behaelt Name und Zugangskennung des Anwaerters, der Anwaerter ist danach weg. Ein Eintrag
        `eingeordnet` mit "<Name>: <Abteilung>, <Stufe>".
        """
        with self._schloss:
            b = self._bestand(org)
            anwaerter = _gefunden(b.anwaerter, anwaerter_id)
            abteilung = _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            _stufe(stufe)
            if _mitglied_mit_kennung(b, anwaerter.kennung) is not None:
                raise Doppelt(anwaerter.kennung)
            mitglied = Mitglied(id=_kennung(), name=anwaerter.name, abteilung_id=abteilung.id, stufe=stufe,
                                zugang_kennung=anwaerter.kennung)
            del b.anwaerter[anwaerter.id]
            b.mitglieder[mitglied.id] = mitglied
            self._org_anhaengen(b, urheber_id, jetzt, "eingeordnet", "", _einordnung_text(mitglied, abteilung))
            return mitglied

    def anwaerter_ablehnen(self, org: str, anwaerter_id: str, grund: str, urheber_id: str, jetzt: datetime) -> None:
        """Lehnt einen Anwaerter ab, mit Grund (1 bis 1000 Zeichen, `Ungueltig`). Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Der Anwaerter ist danach weg; seine Kennung meldet sich erst nach `ABGELEHNT_SPERRE` neu. Ein Eintrag
        `anwaerter_abgelehnt` mit dem Namen und dem Grund.
        """
        with self._schloss:
            b = self._bestand(org)
            anwaerter = _gefunden(b.anwaerter, anwaerter_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            text = _text(grund)
            if text is None:
                raise Ungueltig(f"Grund muss 1 bis {_TEXT_MAX} Zeichen haben")
            del b.anwaerter[anwaerter.id]
            b.abgelehnt[anwaerter.kennung] = jetzt
            self._org_anhaengen(b, urheber_id, jetzt, "anwaerter_abgelehnt", anwaerter.name, text)

    def einordnung_aendern(self, org: str, mitglied_id: str, abteilung_id: str, stufe: Stufe, urheber_id: str,
                           jetzt: datetime) -> Mitglied:
        """Neue Abteilung oder Stufe fuer ein Mitglied. Rechte prueft der Dienst,
        die Geschaeftsfuehrung auch der Speicher unter dem Schloss (`_nur_die_geschaeftsfuehrung`).

        Unbekanntes Mitglied oder unbekannte Abteilung: `NichtGefunden`; falsche Stufe oder nichts geaendert:
        `Ungueltig`. Wuerde die Organisation dadurch ohne Geschaeftsfuehrung sein:
        `Gesperrt("letzte_geschaeftsfuehrung")`, geprueft unter demselben Schloss wie das Schreiben. Ein Eintrag
        `einordnung_geaendert` mit alter und neuer Einordnung.
        """
        with self._schloss:
            b = self._bestand(org)
            alt = _gefunden(b.mitglieder, mitglied_id)
            abteilung = _gefunden(b.abteilungen, abteilung_id)
            _gefunden(b.mitglieder, urheber_id)
            _nur_die_geschaeftsfuehrung(b, urheber_id)
            _stufe(stufe)
            if (alt.abteilung_id, alt.stufe) == (abteilung.id, stufe):
                raise Ungueltig("An der Einordnung ändert sich nichts")
            if alt.stufe == "geschaeftsfuehrung" and stufe != "geschaeftsfuehrung" and not any(
                    m.stufe == "geschaeftsfuehrung" for m in b.mitglieder.values() if m.id != alt.id):
                raise Gesperrt("letzte_geschaeftsfuehrung")
            neu = replace(alt, abteilung_id=abteilung.id, stufe=stufe)
            b.mitglieder[alt.id] = neu
            bisher = b.abteilungen.get(alt.abteilung_id)
            self._org_anhaengen(b, urheber_id, jetzt, "einordnung_geaendert", _einordnung_text(alt, bisher),
                                _einordnung_text(neu, abteilung))
            return neu

    def erste_geschaeftsfuehrung(self, org: str, kennung: str, name: str, abteilung_name: str,
                                 jetzt: datetime) -> Mitglied:
        """Die erste Geschaeftsfuehrung einer Organisation; nur der Befehl auf der Kommandozeile ruft das.

        Nur solange die Organisation kein Mitglied hat, sonst `Gesperrt("schon_eingerichtet")`; die Organisation
        selbst entsteht dabei, wenn es sie noch nicht gibt. Kennung, Name und Name der Abteilung pruefen `_zugang`
        und `_zeile` (`Ungueltig`). Die Abteilung wird gesucht wie beim Anlegen (ohne Ruecksicht auf Gross- und
        Kleinschreibung) und nur angelegt, wenn es sie nicht gibt (dann ein Eintrag `abteilung_angelegt`). Wartet
        die Kennung schon als Anwaerter, ist sie danach keiner mehr. Ein Eintrag `erste_geschaeftsfuehrung` mit
        "<Name>: <Abteilung>"; Urheber beider Eintraege ist die neue Geschaeftsfuehrung.
        """
        with self._schloss:
            kennung = _zugang(kennung)
            text = _zeile(name, "Name", MITGLIED_NAME_MAX)
            abteilung_text = _zeile(abteilung_name, "Name einer Abteilung", ABTEILUNG_NAME_MAX)
            b = self._orgs.get(org) or _Bestand()
            if b.mitglieder:
                raise Gesperrt("schon_eingerichtet")
            abteilung = next((a for a in b.abteilungen.values()
                              if a.name.strip().casefold() == abteilung_text.casefold()), None)
            neue_abteilung = abteilung is None
            if abteilung is None:
                abteilung = Abteilung(id=_kennung(), name=abteilung_text)
            mitglied = Mitglied(id=_kennung(), name=text, abteilung_id=abteilung.id, stufe="geschaeftsfuehrung",
                                zugang_kennung=kennung)
            # Ab hier wird geschrieben; nichts davon kann noch scheitern.
            self._orgs[org] = b
            b.abteilungen[abteilung.id] = abteilung
            b.mitglieder[mitglied.id] = mitglied
            for a in [a for a in b.anwaerter.values() if a.kennung == kennung]:
                del b.anwaerter[a.id]
            if neue_abteilung:
                self._org_anhaengen(b, mitglied.id, jetzt, "abteilung_angelegt", "", abteilung.name)
            self._org_anhaengen(b, mitglied.id, jetzt, "erste_geschaeftsfuehrung", "",
                                f"{mitglied.name}: {abteilung.name}")
            return mitglied

    # --- Nur zum Befuellen, ohne Verlauf --------------------------------------------------
    def abteilung_einspielen(self, org: str, name: str) -> Abteilung:
        """Eine Abteilung ohne Pruefung und ohne Verlauf der Organisation (Beispielfirma, Tests)."""
        with self._schloss:
            abteilung = Abteilung(id=_kennung(), name=name)
            self._orgs.setdefault(org, _Bestand()).abteilungen[abteilung.id] = abteilung
            return abteilung

    def mitglied_anlegen(self, org: str, name: str, abteilung_id: str, stufe: Stufe,
                         zugang_kennung: str | None = None) -> Mitglied:
        """Ein Mitglied ohne Verlauf der Organisation (Beispielfirma, Tests). Eine Zugangskennung gibt es nur einmal
        (`Doppelt`)."""
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.abteilungen, abteilung_id)
            if zugang_kennung is not None and _mitglied_mit_kennung(b, zugang_kennung) is not None:
                raise Doppelt(zugang_kennung)
            mitglied = Mitglied(id=_kennung(), name=name, abteilung_id=abteilung_id, stufe=stufe,
                                zugang_kennung=zugang_kennung)
            b.mitglieder[mitglied.id] = mitglied
            return mitglied

    def projekt_anlegen(self, org: str, name: str, art: Art, auftraggeber: str, projektleitung_id: str,
                        eingereicht_von_id: str, jetzt: datetime, stand: ProjektStand = "laeuft",
                        vertragsstand: Vertragsstand = "kein", termin: date | None = None,
                        vertrag_verweis: str = "") -> Projekt:
        """Ein Projekt ohne Verlauf (Beispielfirma, Tests). Ein Verweis wird wie bei `vertrag_setzen` geprueft
        (`modell.vertrag_fehler`, `Ungueltig`) und ohne Rand gespeichert; ohne Verweis bleibt es wie bisher."""
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.mitglieder, projektleitung_id)
            _gefunden(b.mitglieder, eingereicht_von_id)
            verweis = vertrag_verweis.strip()
            if verweis:
                fehler = vertrag_fehler(vertragsstand, verweis)
                if fehler is not None:
                    raise Ungueltig(fehler)
            projekt = Projekt(id=_kennung(), name=name, stand=stand, art=art, auftraggeber=auftraggeber,
                              projektleitung_id=projektleitung_id, eingereicht_von_id=eingereicht_von_id,
                              eingereicht_am=jetzt, vertragsstand=vertragsstand, termin=termin,
                              vertrag_verweis=verweis)
            b.projekte[projekt.id] = projekt
            return projekt

    def ziel_einspielen(self, org: str, text: str, beendet_am: datetime | None = None) -> Ziel:
        """Ein Ziel ohne Pruefung und ohne Verlauf der Organisation (Beispielfirma, Tests), mit `beendet_am`
        schon beendet (ohne Grund: den haelt nur der Verlauf fest)."""
        with self._schloss:
            ziel = Ziel(id=_kennung(), text=text, beendet_am=beendet_am)
            self._orgs.setdefault(org, _Bestand()).ziele[ziel.id] = ziel
            return ziel

    def anwaerter_einspielen(self, org: str, kennung: str, name: str, gemeldet_am: datetime) -> Anwaerter:
        """Ein wartender Anwaerter ohne Verlauf der Organisation (Beispielfirma, Tests).

        Kennung und Name prueft es wie `anwaerter_melden` (`Ungueltig`); ist die Kennung schon Mitglied oder
        Anwaerter: `Doppelt`. Die Organisation muss es geben (`NichtGefunden`).
        """
        with self._schloss:
            b = self._orgs.get(org)
            if b is None:
                raise NichtGefunden(org)
            kennung = _zugang(kennung)
            text = _zeile(name, "Name", MITGLIED_NAME_MAX)
            if _mitglied_mit_kennung(b, kennung) is not None or any(a.kennung == kennung
                                                                     for a in b.anwaerter.values()):
                raise Doppelt(kennung)
            anwaerter = Anwaerter(id=_kennung(), kennung=kennung, name=text, gemeldet_am=gemeldet_am)
            b.anwaerter[anwaerter.id] = anwaerter
            return anwaerter

    def schwelle_setzen(self, org: str, prozent: int) -> None:
        with self._schloss:
            if not isinstance(prozent, int) or isinstance(prozent, bool) or not 0 <= prozent <= 100:
                raise Ungueltig("Schwelle muss eine ganze Zahl von 0 bis 100 sein")
            self._orgs.setdefault(org, _Bestand()).schwelle = prozent

    def einreichung_einspielen(self, org: str, projekt_id: str, angaben: Angaben, jetzt: datetime) -> Einreichung:
        """Eine bestaetigte Einreichung fuer ein Projekt aus `projekt_anlegen`; das Projekt bleibt, wie es ist."""
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.projekte, projekt_id)
            if projekt_id in b.einreichungen:
                raise Doppelt(projekt_id)
            _angaben_gueltig(b, angaben)
            einreichung = Einreichung(projekt_id=projekt_id, angaben=angaben, bestaetigt=True, geaendert_am=jetzt)
            b.einreichungen[projekt_id] = einreichung
            return einreichung

    def beleg_einspielen(self, org: str, projekt_id: str, zu: Sicht, beschreibung: str, verweis: str,
                         gesehen_von_id: str, jetzt: datetime) -> Beleg:
        """Ein Beleg fuer ein Projekt mit Einreichung, in jedem Stand, schon gesehen von `gesehen_von_id`.

        Fuer Projekte aus `projekt_anlegen`, die laufen und darum keinen Beleg mehr annehmen. Stand
        des Projekts und Bestaetigung der Einreichung bleiben. Wie `beleg_anlegen` haengt der Aufruf
        einen Eintrag `beleg_angelegt` an, mit `gesehen_von_id` als Urheber.
        """
        with self._schloss:
            b = self._bestand(org)
            _gefunden(b.projekte, projekt_id)
            _gefunden(b.einreichungen, projekt_id)
            _gefunden(b.mitglieder, gesehen_von_id)
            grund = beleg_pruefen(zu, beschreibung, verweis)
            if grund is not None:
                raise Ungueltig(grund)
            bisher = _belege_von(b, projekt_id)
            if sum(x.zurueckgezogen_am is None for x in bisher) >= _BELEGE_MAX:
                raise Ungueltig(f"Höchstens {_BELEGE_MAX} Belege je Vorhaben")
            beleg = Beleg(id=_kennung(), projekt_id=projekt_id, kurz=f"B{len(bisher) + 1}", zu=zu,
                          beschreibung=beschreibung.strip(), verweis=verweis.strip(), angelegt_am=jetzt,
                          gesehen_von_id=gesehen_von_id, gesehen_am=jetzt)
            b.belege[beleg.id] = beleg
            self._anhaengen(b, projekt_id, gesehen_von_id, jetzt, "beleg_angelegt", "", f"{beleg.kurz} ({zu})")
            return beleg

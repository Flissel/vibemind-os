"""Der Speicher in Postgres: `PgSpeicher` ueber das Schema `abrechnung` (db/001_abrechnung.sql,
db/002_projekt_und_vertrag.sql, db/003_vertrag_weitergabe.sql und db/004_aussteller_abbild.sql).

Jeder Aufruf ist genau eine Transaktion auf einer Verbindung aus dem Pool, den der Dienst von
aussen baut. Die Pruefungen und ihre Reihenfolge kommen aus den Schritten in speicher.py; hier
wird nur geladen und festgehalten, was der Schritt zurueckgibt, Verlaufseintrag in derselben
Transaktion. Wer liest und danach schreibt, sperrt zuerst: das Angebot mit FOR UPDATE, bevor
seine Zeilen angefasst werden; den Kunden beim Aendern (FOR NO KEY UPDATE, so wartet ein neues
Angebot fuer ihn nicht) und beim Senden geteilt (FOR SHARE, damit seine Version bis zum Ende
gilt). Neue Fassungen einer Organisation entstehen nacheinander (eine Sperre je Organisation),
damit jede nach allen vorhandenen gilt und eine Fassung nur einmal ersetzt wird; dieselbe Sperre
nimmt die Pruefung der Datenbank beim Festschreiben. Ein Paket blendet aus, wer die Zeile in
`paket_ausgeblendet` zuerst einfuegt; wer danach kommt, bekommt das Paket unveraendert. Was nur
liest und dafuer mehrere Anweisungen braucht, liest in REPEATABLE READ, damit Angebot und Zeilen
zusammenpassen. Schreibende Transaktionen sind fuer READ COMMITTED gebaut, die Vorgabe von Postgres:
Dort haelt die Sperre ein Angebot mit seinen Zeilen zusammen, und die Preisliste wird erst als
Fassungen, dann als deren Positionen gelesen. Das Anlegen einer Fassung stellt READ COMMITTED selbst
ein, weil die Pruefung der Datenbank beim Festschreiben nur dort arbeitet, ebenso Vertrag und
Berichtigen, die nach der Sperre des Angebots den Stand danach sehen muessen; die uebrigen uebernehmen
die Vorgabe von Rolle und Datenbank (unter einer strengeren scheitert ein gleichzeitiges Schreiben
oefter mit `Gesperrt`; die Probe des Speichers meldet eine solche Vorgabe). Eine Fassung entsteht mit
ihren Positionen in einer Transaktion und aendert sich nie, darum hat jede gelesene Fassung alle
ihre Positionen. Ein UPDATE, das nichts aendert, wird nie geschickt.

Ein Vertrag sperrt zuerst sein Angebot (FOR UPDATE) wie das Berichtigen; beide laufen nacheinander,
und das Berichtigen liest den Vertrag erst nach der Sperre. Den Kunden, der zum Angebot feststeht,
liest der Vertrag geteilt (FOR SHARE).

Den Ausgang der Weitergabe traegt ein, wer den Vertrag zuerst sperrt (FOR UPDATE, in READ COMMITTED wie
der Vertrag); wer danach kommt, sieht den Ausgang und bekommt ihn ohne Eintrag zurueck. Das UPDATE
traegt nur dort ein, wo noch kein Ausgang steht: Der Trigger aus 003 lehnt jedes wertgleiche und jedes
zweite Eintragen ab, ein veralteter Stand trifft so keine Zeile, statt zu scheitern.

Kennungen haelt die Datenbank als uuid; nach aussen sind es 32 Hex-Zeichen ohne Striche. Eine
Kennung in anderer Form ist unbekannt, wie im Speicher im Gedaechtnis. Zeitpunkte kommen in UTC
zurueck, auf die Mikrosekunde. Organisation, Urheber und `jetzt` prueft `aufruf_pruefen` aus
speicher.py vor der ersten Anweisung. Eine Verklemmung, ein Serialisierungsfehler oder eine
abgelaufene Wartezeit auf eine Sperre wird zu `Gesperrt` (BELEGT), eine verletzte Eindeutigkeit
oder Reihe, die der Kern schon kennt, zu seinem Fehler mit seinem Text. Jeder andere Fehler der Datenbank oder
des Pools wird zu `Gestoert` mit festem Text. Kein Text der Datenbank geht dabei nach aussen.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any, Literal, LiteralString

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from spaces.abrechnung.modell import (
    Angebot,
    Aussteller,
    Fassung,
    Kunde,
    Paket,
    PaketZeile,
    Position,
    Urheber,
    VerlaufsEintrag,
    Vertrag,
    Zeile,
)
from spaces.abrechnung.speicher import (
    BELEGT,
    FASSUNG_VERWORFEN,
    FASSUNG_ZU_FRUEH,
    GESTOERT,
    SCHLUESSEL_DOPPELT,
    Eintrag,
    Gesperrt,
    Gestoert,
    Ungueltig,
    ZeilenEingabe,
    abgelehnter_vertrag,
    aufruf_pruefen,
    ausgeblendetes_paket,
    berichtigtes_angebot,
    entschiedenes_angebot,
    geaenderter_kunde,
    gesendetes_angebot,
    gespeicherter_entwurf,
    neue_fassung,
    neuer_kunde,
    neuer_vertrag,
    neues_paket,
    organisation_pruefen,
    verlauf_grenze,
    verworfenes_angebot,
    weitergegebener_vertrag,
    zurueckgezogenes_angebot,
)

# Spalten je Tabelle, in der Reihenfolge der SQL-Dateien: erst wie in 001 angelegt, dahinter, was 002 bis 004
# mit ADD COLUMN anfuegen. tests/test_schema.py haelt beide gleich.
SPALTEN: dict[str, tuple[str, ...]] = {
    "fassung": ("id", "org", "gueltig_ab", "angelegt_am", "folge"),
    "position": ("fassung_id", "platz", "schluessel", "name", "einheit", "preis_cent", "text"),
    "fassung_verworfen": ("fassung_id", "org", "ersetzt_durch", "verworfen_am"),
    "paket": ("id", "org", "name", "angelegt_am", "folge"),
    "paket_zeile": ("paket_id", "platz", "schluessel", "menge_hundertstel"),
    "paket_ausgeblendet": ("paket_id", "org", "ausgeblendet_am"),
    "kunde": ("id", "org", "rechnungsname", "anschrift", "mail", "kontakt_ref", "version", "folge", "steuernummer"),
    "angebot": ("id", "org", "kunde_id", "stand", "gueltig_tage", "angelegt_am", "angelegt_von_name",
                "angelegt_von_art", "nummer", "jahr", "laufend", "gesendet_am", "gueltig_bis", "empfaenger_name",
                "empfaenger_anschrift", "entschieden_am", "absage_grund", "zurueckgezogen_am", "rueckzug_grund",
                "berichtigung_grund", "version", "von_mensch_bearbeitet", "folge", "projekt_ref", "kontakt_ref",
                "aussteller_name", "aussteller_anschrift", "aussteller_mail", "aussteller_hinweis"),
    "angebot_zeile": ("angebot_id", "platz", "schluessel", "name", "einheit", "text", "menge_hundertstel",
                      "einzelpreis_cent", "listenpreis_cent", "grund"),
    "zaehler": ("org", "jahr", "laufend"),
    "verlauf": ("folge", "id", "org", "zeit", "urheber_name", "urheber_art", "urheber_kennung", "art", "bezug",
                "alt", "neu"),
    "vertrag": ("id", "org", "angebot_id", "kunde_id", "unterschrieben_am", "unterschrieben_von_name",
                "unterschrieben_von_art", "folge", "weitergegeben_am", "weitergabe_abgelehnt_am",
                "weitergabe_abgelehnt_grund"),
}
# Eindeutigkeit und Reihe, die schon der Kern prueft; faengt sie erst die Datenbank, kommt derselbe
# Fehler. `fassung_reihe` meldet die Pruefung beim Festschreiben (exclusion_violation). Einen Sales-Kontakt
# legen zwei zugleich an, wenn beide noch keinen Kunden damit gesehen haben: Der zweite bekommt BELEGT.
_EINDEUTIG: dict[str, tuple[type[Ungueltig] | type[Gesperrt], str]] = {
    "fassung_reihe": (Ungueltig, FASSUNG_ZU_FRUEH),
    "position_fassung_id_schluessel_key": (Ungueltig, SCHLUESSEL_DOPPELT),
    "fassung_verworfen_pkey": (Gesperrt, FASSUNG_VERWORFEN),
    "kunde_org_kontakt": (Gesperrt, BELEGT),
}
_KENNUNG = re.compile(r"[0-9a-f]{32}")
Reihe = dict[str, Any]


def _kennung(wert: object) -> uuid.UUID | None:
    """Die uuid zu genau 32 kleinen Hex-Zeichen; jede andere Form ist keine Kennung."""
    if isinstance(wert, str) and _KENNUNG.fullmatch(wert):
        return uuid.UUID(hex=wert)
    return None


def _utc(zeit: datetime) -> datetime:
    return zeit.astimezone(timezone.utc)


def _utc_oder_nichts(zeit: datetime | None) -> datetime | None:
    return None if zeit is None else _utc(zeit)


def _alle(conn: psycopg.Connection, satz: LiteralString, werte: Sequence[object]) -> list[Reihe]:
    return conn.cursor(row_factory=dict_row).execute(satz, werte).fetchall()


def _eine(conn: psycopg.Connection, satz: LiteralString, werte: Sequence[object]) -> Reihe | None:
    return conn.cursor(row_factory=dict_row).execute(satz, werte).fetchone()


def _nur_lesen(conn: psycopg.Connection) -> None:
    """Alle folgenden Anweisungen der Transaktion sehen denselben Stand."""
    conn.execute("set transaction isolation level repeatable read")


def _zeile(r: Reihe) -> Zeile:
    return Zeile(r["schluessel"], r["name"], r["einheit"], r["text"], r["menge_hundertstel"],
                 r["einzelpreis_cent"], r["listenpreis_cent"], r["grund"])


def _aussteller(r: Reihe) -> Aussteller | None:
    """Das Abbild am Angebot. Die Datenbank haelt alle vier Spalten oder keine; keine heisst None."""
    if r["aussteller_name"] is None:
        return None
    return Aussteller(r["aussteller_name"], r["aussteller_anschrift"], r["aussteller_mail"], r["aussteller_hinweis"])


def _angebot(r: Reihe, zeilen: Sequence[Zeile]) -> Angebot:
    return Angebot(
        id=r["id"].hex,
        kunde_id=None if r["kunde_id"] is None else r["kunde_id"].hex,
        stand=r["stand"],
        zeilen=tuple(zeilen),
        gueltig_tage=r["gueltig_tage"],
        angelegt_am=_utc(r["angelegt_am"]),
        nummer=r["nummer"],
        gesendet_am=_utc_oder_nichts(r["gesendet_am"]),
        gueltig_bis=r["gueltig_bis"],
        empfaenger_name=r["empfaenger_name"],
        empfaenger_anschrift=r["empfaenger_anschrift"],
        entschieden_am=_utc_oder_nichts(r["entschieden_am"]),
        absage_grund=r["absage_grund"],
        version=r["version"],
        von_mensch_bearbeitet=r["von_mensch_bearbeitet"],
        angelegt_von=Urheber(r["angelegt_von_name"], r["angelegt_von_art"]),
        zurueckgezogen_am=_utc_oder_nichts(r["zurueckgezogen_am"]),
        rueckzug_grund=r["rueckzug_grund"],
        berichtigung_grund=r["berichtigung_grund"],
        projekt_ref=r["projekt_ref"],
        kontakt_ref=r["kontakt_ref"],
        aussteller=_aussteller(r),
    )


def _kunde(r: Reihe) -> Kunde:
    return Kunde(r["id"].hex, r["rechnungsname"], r["anschrift"], r["mail"], r["kontakt_ref"], r["version"],
                 r["steuernummer"])


def _vertrag(r: Reihe) -> Vertrag:
    return Vertrag(r["id"].hex, r["angebot_id"].hex, r["kunde_id"].hex, _utc(r["unterschrieben_am"]),
                   Urheber(r["unterschrieben_von_name"], r["unterschrieben_von_art"]),
                   _utc_oder_nichts(r["weitergegeben_am"]), _utc_oder_nichts(r["weitergabe_abgelehnt_am"]),
                   r["weitergabe_abgelehnt_grund"])


class PgSpeicher:
    """`Speicher` ueber einen `psycopg_pool.ConnectionPool`. Jede Methode ist eine Transaktion."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    @contextmanager
    def _verbindung(self) -> Iterator[psycopg.Connection]:
        """Eine Verbindung aus dem Pool fuer genau eine Transaktion: Commit am Ende, Rollback bei
        jedem Fehler. Fehler der Datenbank, die der Kern kennt, kommen als seine Fehler heraus,
        jeder andere Fehler der Datenbank oder des Pools als `Gestoert`; immer ohne Ursache."""
        try:
            with self._pool.connection() as conn:
                yield conn
        except (errors.UniqueViolation, errors.ExclusionViolation) as fehler:
            bekannt = _EINDEUTIG.get(fehler.diag.constraint_name or "")
            if bekannt is None:
                raise Gestoert(GESTOERT) from None
            art, text = bekannt
            raise art(text) from None
        except (errors.DeadlockDetected, errors.SerializationFailure, errors.LockNotAvailable):
            raise Gesperrt(BELEGT) from None
        except psycopg.Error:           # auch PoolTimeout und PoolClosed, beide psycopg.OperationalError
            raise Gestoert(GESTOERT) from None

    # --- lesen, innerhalb einer offenen Transaktion -----------------------------------------

    @staticmethod
    def _fassungen(conn: psycopg.Connection, org: str) -> list[Fassung]:
        """Erst die Fassungen, dann ihre Positionen. Auch in READ COMMITTED passt das zusammen: Eine
        Fassung, die zwischen beiden Anfragen festgeschrieben wird, fehlt in der ersten und bleibt
        draussen; jede aus der ersten hat in der zweiten alle Positionen. Ob eine verworfen ist, kommt
        in derselben Anfrage wie die Fassung selbst; bei gleichem Tag ordnet `folge`."""
        fassungen = _alle(conn, "select fassung.id, fassung.gueltig_ab, fassung.angelegt_am,"
                                " fassung_verworfen.verworfen_am from abrechnung.fassung"
                                " left join abrechnung.fassung_verworfen on fassung_verworfen.fassung_id = fassung.id"
                                " where fassung.org = %s order by fassung.gueltig_ab, fassung.folge", (org,))
        positionen: dict[uuid.UUID, list[Position]] = {}
        for r in _alle(conn, "select fassung_id, schluessel, name, einheit, preis_cent, text from abrechnung.position"
                             " where fassung_id in (select id from abrechnung.fassung where org = %s)"
                             " order by fassung_id, platz", (org,)):
            positionen.setdefault(r["fassung_id"], []).append(
                Position(r["schluessel"], r["name"], r["einheit"], r["preis_cent"], r["text"]))
        return [Fassung(r["id"].hex, r["gueltig_ab"], tuple(positionen.get(r["id"], ())), _utc(r["angelegt_am"]),
                        _utc_oder_nichts(r["verworfen_am"])) for r in fassungen]

    @staticmethod
    def _paket_lesen(conn: psycopg.Connection, org: str, kennung: uuid.UUID) -> Paket | None:
        r = _eine(conn, "select id, name from abrechnung.paket where org = %s and id = %s", (org, kennung))
        if r is None:
            return None
        zeilen = _alle(conn, "select schluessel, menge_hundertstel from abrechnung.paket_zeile where paket_id = %s"
                             " order by platz", (kennung,))
        aus = _eine(conn, "select ausgeblendet_am from abrechnung.paket_ausgeblendet where org = %s and paket_id = %s",
                    (org, kennung))
        return Paket(r["id"].hex, r["name"], tuple(PaketZeile(z["schluessel"], z["menge_hundertstel"]) for z in zeilen),
                     None if aus is None else _utc(aus["ausgeblendet_am"]))

    @staticmethod
    def _angebot_lesen(conn: psycopg.Connection, org: str, kennung: uuid.UUID, sperren: bool) -> Angebot | None:
        """Mit `sperren` haelt FOR UPDATE das Angebot bis zum Ende der Transaktion fest."""
        if sperren:
            r = _eine(conn, "select id, kunde_id, projekt_ref, kontakt_ref, stand, gueltig_tage, angelegt_am,"
                            " angelegt_von_name, angelegt_von_art,"
                            " nummer, gesendet_am, gueltig_bis, empfaenger_name, empfaenger_anschrift, entschieden_am,"
                            " absage_grund, zurueckgezogen_am, rueckzug_grund, berichtigung_grund, version,"
                            " von_mensch_bearbeitet, aussteller_name, aussteller_anschrift, aussteller_mail,"
                            " aussteller_hinweis from abrechnung.angebot"
                            " where org = %s and id = %s for update", (org, kennung))
        else:
            r = _eine(conn, "select id, kunde_id, projekt_ref, kontakt_ref, stand, gueltig_tage, angelegt_am,"
                            " angelegt_von_name, angelegt_von_art,"
                            " nummer, gesendet_am, gueltig_bis, empfaenger_name, empfaenger_anschrift, entschieden_am,"
                            " absage_grund, zurueckgezogen_am, rueckzug_grund, berichtigung_grund, version,"
                            " von_mensch_bearbeitet, aussteller_name, aussteller_anschrift, aussteller_mail,"
                            " aussteller_hinweis from abrechnung.angebot"
                            " where org = %s and id = %s", (org, kennung))
        if r is None:
            return None
        zeilen = _alle(conn, "select schluessel, name, einheit, text, menge_hundertstel, einzelpreis_cent,"
                             " listenpreis_cent, grund from abrechnung.angebot_zeile where angebot_id = %s"
                             " order by platz", (kennung,))
        return _angebot(r, [_zeile(z) for z in zeilen])

    @staticmethod
    def _kunde_lesen(conn: psycopg.Connection, org: str, kennung: uuid.UUID,
                     sperre: Literal["", "aendern", "teilen"] = "") -> Kunde | None:
        if sperre == "aendern":
            r = _eine(conn, "select id, rechnungsname, anschrift, mail, kontakt_ref, version, steuernummer"
                            " from abrechnung.kunde where org = %s and id = %s for no key update", (org, kennung))
        elif sperre == "teilen":
            r = _eine(conn, "select id, rechnungsname, anschrift, mail, kontakt_ref, version, steuernummer"
                            " from abrechnung.kunde where org = %s and id = %s for share", (org, kennung))
        else:
            r = _eine(conn, "select id, rechnungsname, anschrift, mail, kontakt_ref, version, steuernummer"
                            " from abrechnung.kunde where org = %s and id = %s", (org, kennung))
        return None if r is None else _kunde(r)

    @staticmethod
    def _kunde_mit_kontakt(conn: psycopg.Connection, org: str, kontakt_ref: str) -> Kunde | None:
        """Der Kunde mit dem nicht leeren Sales-Kontakt, geteilt gesperrt wie beim Senden."""
        r = _eine(conn, "select id, rechnungsname, anschrift, mail, kontakt_ref, version, steuernummer"
                        " from abrechnung.kunde where org = %s and kontakt_ref = %s for share", (org, kontakt_ref))
        return None if r is None else _kunde(r)

    @staticmethod
    def _vertrag_lesen(conn: psycopg.Connection, org: str, angebot_id: uuid.UUID) -> Vertrag | None:
        r = _eine(conn, "select id, angebot_id, kunde_id, unterschrieben_am, unterschrieben_von_name,"
                        " unterschrieben_von_art, weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                        " from abrechnung.vertrag where org = %s and angebot_id = %s", (org, angebot_id))
        return None if r is None else _vertrag(r)

    @staticmethod
    def _vertrag_sperren(conn: psycopg.Connection, org: str, kennung: uuid.UUID) -> Vertrag | None:
        """Der Vertrag mit dieser Kennung, bis zum Ende der Transaktion gesperrt (FOR UPDATE)."""
        r = _eine(conn, "select id, angebot_id, kunde_id, unterschrieben_am, unterschrieben_von_name,"
                        " unterschrieben_von_art, weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                        " from abrechnung.vertrag where org = %s and id = %s for update", (org, kennung))
        return None if r is None else _vertrag(r)

    @staticmethod
    def _vertrag_nachlesen(conn: psycopg.Connection, org: str, kennung: uuid.UUID) -> Vertrag | None:
        """Der Vertrag mit dieser Kennung, wie er jetzt steht (READ COMMITTED: ein neues Bild)."""
        r = _eine(conn, "select id, angebot_id, kunde_id, unterschrieben_am, unterschrieben_von_name,"
                        " unterschrieben_von_art, weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                        " from abrechnung.vertrag where org = %s and id = %s", (org, kennung))
        return None if r is None else _vertrag(r)

    # --- schreiben, innerhalb einer offenen Transaktion -------------------------------------

    def _eintragen(self, conn: psycopg.Connection, org: str, jetzt: datetime, urheber: Urheber, e: Eintrag) -> None:
        conn.execute("insert into abrechnung.verlauf (org, zeit, urheber_name, urheber_art, urheber_kennung, art,"
                     " bezug, alt, neu) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (org, jetzt, urheber.name, urheber.art, urheber.kennung, e.art, e.bezug, e.alt, e.neu))

    @staticmethod
    def _kunde_schreiben(conn: psycopg.Connection, org: str, k: Kunde) -> None:
        conn.execute("insert into abrechnung.kunde (id, org, rechnungsname, anschrift, mail, kontakt_ref, version,"
                     " steuernummer) values (%s, %s, %s, %s, %s, %s, %s, %s)",
                     (uuid.UUID(hex=k.id), org, k.rechnungsname, k.anschrift, k.mail, k.kontakt_ref, k.version,
                      k.steuernummer))

    @staticmethod
    def _zeilen_schreiben(conn: psycopg.Connection, angebot_id: uuid.UUID, zeilen: Sequence[Zeile]) -> None:
        with conn.cursor() as cur:
            cur.executemany(
                "insert into abrechnung.angebot_zeile (angebot_id, platz, schluessel, name, einheit, text,"
                " menge_hundertstel, einzelpreis_cent, listenpreis_cent, grund)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [(angebot_id, platz, z.schluessel, z.name, z.einheit, z.text, z.menge_hundertstel, z.einzelpreis_cent,
                  z.listenpreis_cent, z.grund) for platz, z in enumerate(zeilen, start=1)])

    # --- lesen ------------------------------------------------------------------------------

    def fassungen(self, org: str) -> list[Fassung]:
        organisation_pruefen(org)
        with self._verbindung() as conn:
            _nur_lesen(conn)
            return self._fassungen(conn, org)

    def pakete(self, org: str) -> list[Paket]:
        organisation_pruefen(org)
        with self._verbindung() as conn:
            _nur_lesen(conn)
            zeilen: dict[uuid.UUID, list[PaketZeile]] = {}
            for r in _alle(conn, "select paket_id, schluessel, menge_hundertstel from abrechnung.paket_zeile"
                                 " where paket_id in (select id from abrechnung.paket where org = %s)"
                                 " order by paket_id, platz", (org,)):
                zeilen.setdefault(r["paket_id"], []).append(PaketZeile(r["schluessel"], r["menge_hundertstel"]))
            aus = {r["paket_id"]: _utc(r["ausgeblendet_am"]) for r in _alle(
                conn, "select paket_id, ausgeblendet_am from abrechnung.paket_ausgeblendet where org = %s", (org,))}
            pakete = [Paket(r["id"].hex, r["name"], tuple(zeilen.get(r["id"], ())), aus.get(r["id"]))
                      for r in _alle(conn, "select id, name from abrechnung.paket where org = %s order by folge", (org,))]
        return sorted(pakete, key=lambda p: p.name.casefold())

    def kunden(self, org: str) -> list[Kunde]:
        organisation_pruefen(org)
        with self._verbindung() as conn:
            kunden = [_kunde(r) for r in _alle(
                conn, "select id, rechnungsname, anschrift, mail, kontakt_ref, version, steuernummer"
                      " from abrechnung.kunde where org = %s order by folge", (org,))]
        return sorted(kunden, key=lambda k: k.rechnungsname.casefold())

    def kunde(self, org: str, kunde_id: str) -> Kunde | None:
        organisation_pruefen(org)
        kennung = _kennung(kunde_id)
        if kennung is None:
            return None
        with self._verbindung() as conn:
            return self._kunde_lesen(conn, org, kennung)

    def angebote(self, org: str) -> list[Angebot]:
        """Neuestes zuerst; bei gleicher Zeit das zuletzt angelegte zuerst."""
        organisation_pruefen(org)
        with self._verbindung() as conn:
            _nur_lesen(conn)
            zeilen: dict[uuid.UUID, list[Zeile]] = {}
            for r in _alle(conn, "select angebot_id, schluessel, name, einheit, text, menge_hundertstel,"
                                 " einzelpreis_cent, listenpreis_cent, grund from abrechnung.angebot_zeile"
                                 " where angebot_id in (select id from abrechnung.angebot where org = %s)"
                                 " order by angebot_id, platz", (org,)):
                zeilen.setdefault(r["angebot_id"], []).append(_zeile(r))
            return [_angebot(r, zeilen.get(r["id"], [])) for r in _alle(
                conn, "select id, kunde_id, projekt_ref, kontakt_ref, stand, gueltig_tage, angelegt_am,"
                      " angelegt_von_name, angelegt_von_art,"
                      " nummer, gesendet_am, gueltig_bis, empfaenger_name, empfaenger_anschrift, entschieden_am,"
                      " absage_grund, zurueckgezogen_am, rueckzug_grund, berichtigung_grund, version,"
                      " von_mensch_bearbeitet, aussteller_name, aussteller_anschrift, aussteller_mail,"
                      " aussteller_hinweis from abrechnung.angebot"
                      " where org = %s order by angelegt_am desc, folge desc", (org,))]

    def angebot(self, org: str, angebot_id: str) -> Angebot | None:
        organisation_pruefen(org)
        kennung = _kennung(angebot_id)
        if kennung is None:
            return None
        with self._verbindung() as conn:
            _nur_lesen(conn)
            return self._angebot_lesen(conn, org, kennung, sperren=False)

    def verlauf(self, org: str, hoechstens: int) -> list[VerlaufsEintrag]:
        """Zuletzt angehaengt zuerst (nach `folge`), unabhaengig von der Zeit."""
        organisation_pruefen(org)
        anzahl = verlauf_grenze(hoechstens)
        with self._verbindung() as conn:
            reihen = _alle(conn, "select id, zeit, urheber_name, urheber_art, urheber_kennung, art, bezug, alt, neu"
                                 " from abrechnung.verlauf where org = %s order by folge desc limit %s", (org, anzahl))
        return [VerlaufsEintrag(r["id"].hex, _utc(r["zeit"]), Urheber(r["urheber_name"], r["urheber_art"],
                                                                      r["urheber_kennung"]),
                                r["art"], r["bezug"], r["alt"], r["neu"]) for r in reihen]

    def vertraege(self, org: str) -> list[Vertrag]:
        """Neuester zuerst; bei gleicher Zeit der zuletzt eingetragene zuerst."""
        organisation_pruefen(org)
        with self._verbindung() as conn:
            return [_vertrag(r) for r in _alle(
                conn, "select id, angebot_id, kunde_id, unterschrieben_am, unterschrieben_von_name,"
                      " unterschrieben_von_art, weitergegeben_am, weitergabe_abgelehnt_am, weitergabe_abgelehnt_grund"
                      " from abrechnung.vertrag where org = %s order by unterschrieben_am desc, folge desc", (org,))]

    def organisationen(self) -> list[str]:
        """Jede Organisation mit mindestens einem Angebot oder Vertrag, sortiert wie im Speicher im Gedaechtnis
        (in Python, nicht nach der Sortierfolge der Datenbank). Fuer den Nachholer."""
        with self._verbindung() as conn:
            reihen = _alle(conn, "select org from abrechnung.angebot"
                                 " union select org from abrechnung.vertrag", ())
        return sorted(r["org"] for r in reihen)

    # --- schreiben --------------------------------------------------------------------------

    def fassung_anlegen(self, org: str, gueltig_ab: date, positionen: Sequence[Position], urheber: Urheber,
                        jetzt: datetime, ersetzt: str | None = None) -> Fassung:
        """Mit `ersetzt` verwirft es diese Fassung in derselben Transaktion, nach der neuen (die
        Datenbank nimmt das Verwerfen nur in der Transaktion an, die die ersetzende Fassung anlegt)."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._verbindung() as conn:
            # Die Pruefung beim Festschreiben arbeitet nur in READ COMMITTED; als erste Anweisung gilt
            # das, auch wenn Rolle oder Datenbank eine strengere Isolation vorgeben.
            conn.execute("set transaction isolation level read committed")
            # Neue Fassungen einer Organisation nacheinander: Sonst saehen zwei zugleich einander nicht,
            # und zwei koennten dieselbe Fassung ersetzen.
            conn.execute("select pg_advisory_xact_lock(hashtext('abrechnung.fassung'), hashtext(%s))", (org,))
            f, e, verworfen = neue_fassung(self._fassungen(conn, org), gueltig_ab, positionen, jetzt, ersetzt)
            kennung = uuid.UUID(hex=f.id)
            conn.execute("insert into abrechnung.fassung (id, org, gueltig_ab, angelegt_am) values (%s, %s, %s, %s)",
                         (kennung, org, f.gueltig_ab, f.angelegt_am))
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into abrechnung.position (fassung_id, platz, schluessel, name, einheit, preis_cent, text)"
                    " values (%s, %s, %s, %s, %s, %s, %s)",
                    [(kennung, platz, p.schluessel, p.name, p.einheit, p.preis_cent, p.text)
                     for platz, p in enumerate(f.positionen, start=1)])
            if verworfen is not None:
                conn.execute("insert into abrechnung.fassung_verworfen (fassung_id, org, ersetzt_durch, verworfen_am)"
                             " values (%s, %s, %s, %s)", (uuid.UUID(hex=verworfen.id), org, kennung, jetzt))
            self._eintragen(conn, org, jetzt, urheber, e)
            return f

    def paket_anlegen(self, org: str, name: str, zeilen: Sequence[PaketZeile], urheber: Urheber,
                      jetzt: datetime) -> Paket:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._verbindung() as conn:
            p, e = neues_paket(self._fassungen(conn, org), name, zeilen, jetzt)
            kennung = uuid.UUID(hex=p.id)
            conn.execute("insert into abrechnung.paket (id, org, name, angelegt_am) values (%s, %s, %s, %s)",
                         (kennung, org, p.name, jetzt))
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into abrechnung.paket_zeile (paket_id, platz, schluessel, menge_hundertstel)"
                    " values (%s, %s, %s, %s)",
                    [(kennung, platz, z.schluessel, z.menge_hundertstel) for platz, z in enumerate(p.zeilen, start=1)])
            self._eintragen(conn, org, jetzt, urheber, e)
            return p

    def paket_ausblenden(self, org: str, paket_id: str, urheber: Urheber, jetzt: datetime) -> Paket:
        """Wer zuerst einfuegt, blendet aus und schreibt den Eintrag. Kommt ein anderer zugleich, wartet
        das Einfuegen auf ihn und fuegt nichts ein; dann kommt das Paket so zurueck, wie er es
        ausgeblendet hat, ohne Eintrag."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(paket_id)
        with self._verbindung() as conn:
            p, e = ausgeblendetes_paket(None if kennung is None else self._paket_lesen(conn, org, kennung), jetzt)
            if e is None:
                return p
            gefunden = uuid.UUID(hex=p.id)
            if _eine(conn, "insert into abrechnung.paket_ausgeblendet (paket_id, org, ausgeblendet_am)"
                           " values (%s, %s, %s) on conflict (paket_id) do nothing returning paket_id",
                     (gefunden, org, jetzt)) is None:
                schon = self._paket_lesen(conn, org, gefunden)
                if schon is None:           # kommt nicht vor: ein Paket wird nie geloescht
                    raise Gestoert(GESTOERT)
                return schon
            self._eintragen(conn, org, jetzt, urheber, e)
            return p

    def kunde_anlegen(self, org: str, rechnungsname: str, anschrift: str, mail: str, kontakt_ref: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str = "") -> Kunde:
        """Traegt schon ein Kunde den Sales-Kontakt, kommt `Gesperrt` (KONTAKT_BELEGT) aus dem Kern. Legen
        zwei zugleich einen Kunden mit demselben Sales-Kontakt an, haelt der Index `kunde_org_kontakt` ihn
        eindeutig: Der zweite bekommt `Gesperrt` (BELEGT) und sieht beim naechsten Versuch den Kunden."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        with self._verbindung() as conn:
            k, e = neuer_kunde(rechnungsname, anschrift, mail, kontakt_ref, steuernummer,
                               lambda kontakt: self._kunde_mit_kontakt(conn, org, kontakt) is not None)
            self._kunde_schreiben(conn, org, k)
            self._eintragen(conn, org, jetzt, urheber, e)
            return k

    def kunde_aendern(self, org: str, kunde_id: str, version: int, rechnungsname: str, anschrift: str, mail: str,
                      urheber: Urheber, jetzt: datetime, steuernummer: str | None = None) -> Kunde:
        """Aendert den Kunden in der `version`, die der Aufrufer gesehen hat; die Sperre der Zeile haelt
        die Version bis zum Schreiben fest."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(kunde_id)
        with self._verbindung() as conn:
            alt = None if kennung is None else self._kunde_lesen(conn, org, kennung, "aendern")
            k, e = geaenderter_kunde(alt, version, rechnungsname, anschrift, mail, steuernummer)
            if e is None:
                return k
            conn.execute("update abrechnung.kunde set rechnungsname = %s, anschrift = %s, mail = %s, steuernummer = %s,"
                         " version = %s where org = %s and id = %s",
                         (k.rechnungsname, k.anschrift, k.mail, k.steuernummer, k.version, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return k

    def angebot_speichern(self, org: str, angebot_id: str | None, version: int | None, kunde_id: str | None,
                          zeilen: Sequence[ZeilenEingabe], gueltig_tage: int, urheber: Urheber,
                          jetzt: datetime, projekt_ref: str = "", kontakt_ref: str = "") -> Angebot:
        """Legt mit `angebot_id=None` und `version=None` einen Entwurf an; sonst aendert es den
        Entwurf in der `version`, die der Aufrufer gesehen hat."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = None if angebot_id is None else _kennung(angebot_id)
        kunde = _kennung(kunde_id)
        with self._verbindung() as conn:
            alt = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            bekannt = kunde is not None and self._kunde_lesen(conn, org, kunde) is not None
            a, e = gespeicherter_entwurf(angebot_id, alt, version, bekannt, kunde_id, zeilen, gueltig_tage, urheber,
                                         jetzt, self._fassungen(conn, org), projekt_ref, kontakt_ref)
            if e is None:
                return a
            neu = uuid.UUID(hex=a.id)
            if alt is None:
                conn.execute("insert into abrechnung.angebot (id, org, kunde_id, projekt_ref, kontakt_ref, stand,"
                             " gueltig_tage, angelegt_am, angelegt_von_name, angelegt_von_art, version,"
                             " von_mensch_bearbeitet) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                             (neu, org, kunde, a.projekt_ref, a.kontakt_ref, a.stand, a.gueltig_tage, a.angelegt_am,
                              urheber.name, urheber.art, a.version, a.von_mensch_bearbeitet))
                self._zeilen_schreiben(conn, neu, a.zeilen)
            else:
                conn.execute("update abrechnung.angebot set kunde_id = %s, projekt_ref = %s, kontakt_ref = %s,"
                             " gueltig_tage = %s, version = %s, von_mensch_bearbeitet = %s where org = %s and id = %s",
                             (kunde, a.projekt_ref, a.kontakt_ref, a.gueltig_tage, a.version,
                              a.von_mensch_bearbeitet, org, neu))
                if a.zeilen != alt.zeilen:
                    conn.execute("delete from abrechnung.angebot_zeile where angebot_id = %s", (neu,))
                    self._zeilen_schreiben(conn, neu, a.zeilen)
            self._eintragen(conn, org, jetzt, urheber, e)
            return a

    def angebot_senden(self, org: str, angebot_id: str, version: int, kunde_version: int | None, urheber: Urheber,
                       jetzt: datetime, empfaenger_name: str | None = None,
                       empfaenger_anschrift: str | None = None, aussteller: Aussteller | None = None) -> Angebot:
        """Schreibt den Entwurf in der `version` fest, die der Aufrufer gesehen hat, an den Kunden in
        der `kunde_version`, die er gesehen hat, oder an den genannten Empfaenger eines Projekts, und haelt
        den `aussteller` fest. Ein schon gesendetes Angebot kommt unveraendert zurueck, gleich welche
        Versionen und Angaben. Die Nummer zaehlt `zaehler` in derselben Transaktion; die Zeile des
        Zaehlers bleibt bis zum Ende gesperrt, darum senden zwei nacheinander."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        gezaehlt: list[tuple[int, int]] = []
        with self._verbindung() as conn:

            def kunde_von(kunde_id: str) -> Kunde | None:
                return self._kunde_lesen(conn, org, uuid.UUID(hex=kunde_id), "teilen")

            def zaehlen(jahr: int) -> int:
                [r] = _alle(conn, "insert into abrechnung.zaehler (org, jahr, laufend) values (%s, %s, 1)"
                                  " on conflict (org, jahr) do update set laufend = abrechnung.zaehler.laufend + 1"
                                  " returning laufend", (org, jahr))
                gezaehlt.append((jahr, r["laufend"]))
                return int(r["laufend"])

            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            g, e = gesendetes_angebot(a, version, kunde_version, kunde_von, self._fassungen(conn, org), zaehlen, jetzt,
                                      empfaenger_name, empfaenger_anschrift, aussteller)
            if e is None:
                return g
            [(jahr, laufend)] = gezaehlt
            au = g.aussteller
            assert au is not None           # ohne Aussteller schreibt der Schritt keinen Entwurf fest
            conn.execute("update abrechnung.angebot set stand = %s, nummer = %s, jahr = %s, laufend = %s,"
                         " gesendet_am = %s, gueltig_bis = %s, empfaenger_name = %s, empfaenger_anschrift = %s,"
                         " aussteller_name = %s, aussteller_anschrift = %s, aussteller_mail = %s,"
                         " aussteller_hinweis = %s where org = %s and id = %s",
                         (g.stand, g.nummer, jahr, laufend, g.gesendet_am, g.gueltig_bis, g.empfaenger_name,
                          g.empfaenger_anschrift, au.name, au.anschrift, au.mail, au.hinweis, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return g

    def angebot_entscheiden(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt"], grund: str,
                            urheber: Urheber, jetzt: datetime, ablauf_bestaetigt: bool = False) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        with self._verbindung() as conn:
            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            d, e = entschiedenes_angebot(a, stand, grund, jetzt, ablauf_bestaetigt)
            if e is None:
                return d
            conn.execute("update abrechnung.angebot set stand = %s, entschieden_am = %s, absage_grund = %s"
                         " where org = %s and id = %s", (d.stand, d.entschieden_am, d.absage_grund, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return d

    def angebot_verwerfen(self, org: str, angebot_id: str, urheber: Urheber, jetzt: datetime) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        with self._verbindung() as conn:
            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            v, e = verworfenes_angebot(a)
            if e is None:
                return v
            conn.execute("update abrechnung.angebot set stand = %s where org = %s and id = %s",
                         (v.stand, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return v

    def angebot_zurueckziehen(self, org: str, angebot_id: str, grund: str, urheber: Urheber,
                              jetzt: datetime) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        with self._verbindung() as conn:
            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            z, e = zurueckgezogenes_angebot(a, grund, jetzt)
            if e is None:
                return z
            conn.execute("update abrechnung.angebot set stand = %s, zurueckgezogen_am = %s, rueckzug_grund = %s"
                         " where org = %s and id = %s", (z.stand, z.zurueckgezogen_am, z.rueckzug_grund, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return z

    def angebot_berichtigen(self, org: str, angebot_id: str, stand: Literal["angenommen", "abgelehnt", "gesendet"],
                            grund: str, urheber: Urheber, jetzt: datetime,
                            ablauf_bestaetigt: bool = False) -> Angebot:
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        with self._verbindung() as conn:
            # Den Vertrag nach der Sperre liest es nur in READ COMMITTED; als erste Anweisung gilt das,
            # auch wenn Rolle oder Datenbank eine strengere Isolation vorgeben.
            conn.execute("set transaction isolation level read committed")
            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            # Erst nach der Sperre des Angebots gelesen: Hielt ein Vertrag das Angebot, sieht diese Anfrage
            # ihn (READ COMMITTED, jede Anweisung mit neuem Bild).
            vertrag = None if kennung is None or a is None else self._vertrag_lesen(conn, org, kennung)
            b, e = berichtigtes_angebot(a, stand, grund, jetzt, ablauf_bestaetigt, hat_vertrag=vertrag is not None)
            if e is None:
                return b
            conn.execute("update abrechnung.angebot set stand = %s, entschieden_am = %s, absage_grund = %s,"
                         " berichtigung_grund = %s where org = %s and id = %s",
                         (b.stand, b.entschieden_am, b.absage_grund, b.berichtigung_grund, org, kennung))
            self._eintragen(conn, org, jetzt, urheber, e)
            return b

    def vertrag_unterschreiben(self, org: str, angebot_id: str, rechnungsname: str | None, anschrift: str | None,
                               mail: str | None, steuernummer: str | None, urheber: Urheber,
                               jetzt: datetime) -> tuple[Vertrag, Kunde]:
        """Sperrt zuerst das Angebot (FOR UPDATE): Zwei am selben Angebot und ein gleichzeitiges Berichtigen
        laufen nacheinander, und wer danach kommt, sieht den Vertrag oder den neuen Stand. Dann der
        vorhandene Vertrag, dann der Kunde, der feststeht (der des Angebots oder der mit demselben
        Sales-Kontakt, beide geteilt gesperrt). Kunde, Vertrag und Verlauf in derselben Transaktion; legt
        ein anderer zugleich einen Kunden mit demselben Sales-Kontakt an, kommt `Gesperrt` (BELEGT)."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(angebot_id)
        with self._verbindung() as conn:
            # Vertrag und Kunde nach der Sperre liest es nur in READ COMMITTED; als erste Anweisung gilt
            # das, auch wenn Rolle oder Datenbank eine strengere Isolation vorgeben.
            conn.execute("set transaction isolation level read committed")
            a = None if kennung is None else self._angebot_lesen(conn, org, kennung, sperren=True)
            schon = None if kennung is None or a is None else self._vertrag_lesen(conn, org, kennung)
            vorhanden = None
            if schon is not None:
                sein_kunde = self._kunde_lesen(conn, org, uuid.UUID(hex=schon.kunde_id))
                if sein_kunde is None:      # kommt nicht vor: der Fremdschluessel haelt den Kunden
                    raise Gestoert(GESTOERT)
                vorhanden = (schon, sein_kunde)

            def fester_kunde(x: Angebot) -> Kunde | None:
                if x.kunde_id is not None:
                    return self._kunde_lesen(conn, org, uuid.UUID(hex=x.kunde_id), "teilen")
                return self._kunde_mit_kontakt(conn, org, x.kontakt_ref) if x.kontakt_ref else None

            v, k, kunde_eintrag, vertrag_eintrag = neuer_vertrag(a, vorhanden, fester_kunde, rechnungsname, anschrift,
                                                                 mail, steuernummer, urheber, jetzt)
            if vertrag_eintrag is None:
                return v, k
            if kunde_eintrag is not None:
                self._kunde_schreiben(conn, org, k)
                self._eintragen(conn, org, jetzt, urheber, kunde_eintrag)
            conn.execute("insert into abrechnung.vertrag (id, org, angebot_id, kunde_id, unterschrieben_am,"
                         " unterschrieben_von_name, unterschrieben_von_art) values (%s, %s, %s, %s, %s, %s, %s)",
                         (uuid.UUID(hex=v.id), org, kennung, uuid.UUID(hex=k.id), v.unterschrieben_am,
                          v.unterschrieben_von.name, v.unterschrieben_von.art))
            self._eintragen(conn, org, jetzt, urheber, vertrag_eintrag)
            return v, k

    # --- Weitergabe an Auftraege ------------------------------------------------------------

    def _vertrag_mit_angebot(self, conn: psycopg.Connection, org: str,
                             kennung: uuid.UUID | None) -> tuple[Vertrag | None, Angebot | None]:
        """Der Vertrag, gesperrt, und sein Angebot. Das Angebot braucht keine Sperre: Mit Vertrag aendert
        es sich nicht mehr (die Sperre des Angebots in 002)."""
        v = None if kennung is None else self._vertrag_sperren(conn, org, kennung)
        a = None if v is None else self._angebot_lesen(conn, org, uuid.UUID(hex=v.angebot_id), sperren=False)
        return v, a

    def _schon_eingetragen(self, conn: psycopg.Connection, org: str, kennung: uuid.UUID,
                           schritt: Callable[[Vertrag | None], tuple[Vertrag, Eintrag | None]]) -> Vertrag:
        """Das UPDATE hat keine Zeile getroffen: Ein Ausgang stand schon da. Der Schritt auf dem Stand von
        jetzt gibt ihn zurueck (oder wirft wie beim zweiten Aufruf); wollte er noch etwas eintragen, ist der
        Stand nicht zu fassen."""
        v, e = schritt(self._vertrag_nachlesen(conn, org, kennung))
        if e is not None:               # kommt nicht vor: ohne Ausgang haette das UPDATE getroffen
            raise Gesperrt(BELEGT)
        return v

    def vertrag_weitergegeben(self, org: str, vertrag_id: str, urheber: Urheber, jetzt: datetime) -> Vertrag:
        """Sperrt den Vertrag (FOR UPDATE) und liest sein Angebot; dann der Schritt. Eingetragen wird nur, wo
        noch kein Ausgang steht (der Trigger lehnt jedes wertgleiche und jedes zweite Eintragen ab), und der
        Eintrag im Verlauf nur, wenn genau diese eine Zeile getroffen ist."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(vertrag_id)
        with self._verbindung() as conn:
            # Nach der Sperre den Stand danach sehen: nur in READ COMMITTED; als erste Anweisung gilt das,
            # auch wenn Rolle oder Datenbank eine strengere Isolation vorgeben.
            conn.execute("set transaction isolation level read committed")
            v, a = self._vertrag_mit_angebot(conn, org, kennung)
            w, e = weitergegebener_vertrag(v, a, jetzt)
            if e is None or kennung is None:
                return w
            getroffen = conn.execute("update abrechnung.vertrag set weitergegeben_am = %s where org = %s and id = %s"
                                     " and weitergegeben_am is null and weitergabe_abgelehnt_am is null",
                                     (w.weitergegeben_am, org, kennung)).rowcount
            if getroffen != 1:
                return self._schon_eingetragen(conn, org, kennung, lambda n: weitergegebener_vertrag(n, a, jetzt))
            self._eintragen(conn, org, jetzt, urheber, e)
            return w

    def vertrag_weitergabe_abgelehnt(self, org: str, vertrag_id: str, grund: str, urheber: Urheber,
                                     jetzt: datetime) -> Vertrag:
        """Wie `vertrag_weitergegeben`, mit Zeitpunkt und Grund der Ablehnung."""
        jetzt = aufruf_pruefen(org, urheber, jetzt)
        kennung = _kennung(vertrag_id)
        with self._verbindung() as conn:
            conn.execute("set transaction isolation level read committed")
            v, a = self._vertrag_mit_angebot(conn, org, kennung)
            x, e = abgelehnter_vertrag(v, a, grund, jetzt)
            if e is None or kennung is None:
                return x
            getroffen = conn.execute("update abrechnung.vertrag set weitergabe_abgelehnt_am = %s,"
                                     " weitergabe_abgelehnt_grund = %s where org = %s and id = %s"
                                     " and weitergegeben_am is null and weitergabe_abgelehnt_am is null",
                                     (x.weitergabe_abgelehnt_am, x.weitergabe_abgelehnt_grund, org, kennung)).rowcount
            if getroffen != 1:
                return self._schon_eingetragen(conn, org, kennung, lambda n: abgelehnter_vertrag(n, a, grund, jetzt))
            self._eintragen(conn, org, jetzt, urheber, e)
            return x

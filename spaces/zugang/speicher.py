"""Zugriff auf das Schema `zugang`: Protokoll `Speicher` und `PgSpeicher` (psycopg).

Jede Abfrage traegt die Organisation als Parameter (Ausnahmen: Nachschlagen eines Schluessels
oder einer Einladung ueber ihren Hash, die Liste der Organisationen eines Kontos und das Merkmal
"Passwort gesetzt", das am Konto haengt). SQL nur mit
Abfrage-Parametern. Die Tests nutzen `SpeicherImGedaechtnis` aus tests/hilfen.py; ob das SQL auf
der echten Datenbank laeuft, zeigt deploy/speicher_probe.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence

from spaces.zugang.kanaele import KANAELE, NUMMER, TELEGRAM_KENNUNG
from spaces.zugang.regeln import Ebene, Regel

# Spalten je Tabelle; ein Test haelt diese Liste und db/001_zugang.sql samt db/002_ueber_marke.sql
# samt db/003_teams.sql samt db/004_firmendaten.sql im Gleichstand.
SPALTEN = {
    "organisation": ("id", "kurzname", "name", "angelegt_am", "art", "ueber_mitarbeit"),
    "mitglied": ("org_id", "konto_kennung", "mail", "admin", "angelegt_am", "aktiviert_am"),
    "schluessel": ("id", "org_id", "sha256", "name", "konto_kennung", "angelegt_am", "widerrufen_am",
                   "team_auskunft"),
    "regel": ("org_id", "ebene", "betrifft", "gesperrt", "bereiche", "meldung"),
    "einladung": ("id", "org_id", "konto_kennung", "sha256", "gueltig_bis", "verbraucht_am"),
    "team": ("org_id", "kurzname", "name", "angelegt_am"),
    "team_mitglied": ("org_id", "team", "konto_kennung"),
    "mitglied_kanal": ("org_id", "konto_kennung", "kanal", "kennung", "bestaetigt_am"),
    "kanal_code": ("id", "org_id", "konto_kennung", "sha256", "gueltig_bis", "verbraucht_am"),
    "firmendaten": ("org_id", "firma", "anschrift", "mail", "hinweis", "steuernummer", "geaendert_am",
                    "geaendert_von"),
}
_EBENE_DB = {"organization": "org", "member": "member", "key": "key"}

# Kurzname einer Marke (art 'marke'): wie die Pruefung organisation_marke_kurzname in db/002_ueber_marke.sql.
# Fuer die uebergeordnete Organisation (art 'ueber') gilt weiter die Regel aus db/001_zugang.sql.
MARKE_KURZNAME = re.compile(r"[a-z][a-z0-9]{1,30}")
UEBER_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,62}")
ARTEN = ("ueber", "marke")
# Kurzname eines Teams: wie die Pruefung an zugang.team.kurzname in db/003_teams.sql.
TEAM_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,30}")


class KurznameUngueltig(ValueError):
    """Der Kurzname passt nicht zur Art der Organisation (Pruefungen in db/001 und db/002)."""


def art_pruefen(art: str) -> None:
    """Wirft ValueError, wenn `art` weder 'ueber' noch 'marke' ist (wie die Pruefung in db/002)."""
    if art not in ARTEN:
        raise ValueError("Art der Organisation muss 'ueber' oder 'marke' sein")


def kurzname_pruefen(kurzname: str, art: str) -> None:
    """Wirft KurznameUngueltig, wo die Datenbank den Kurznamen fuer diese Art ablehnen wuerde."""
    regel = MARKE_KURZNAME if art == "marke" else UEBER_KURZNAME
    if not regel.fullmatch(kurzname or ""):
        raise KurznameUngueltig("Ungueltiger Kurzname")


def team_kurzname_pruefen(kurzname: str) -> None:
    """Wirft KurznameUngueltig, wo die Datenbank den Kurznamen eines Teams ablehnen wuerde."""
    if not TEAM_KURZNAME.fullmatch(kurzname or ""):
        raise KurznameUngueltig("Ungueltiger Kurzname")


def kanal_pruefen(kanal: str, kennung: str) -> None:
    """Wirft ValueError, wo die Pruefung mitglied_kanal_form der Datenbank ablehnen wuerde.

    Vorher in Python, damit die Datenbank die Zeile nie ablehnt: Ihre Meldung nennt die ganze Zeile,
    also die Nummer. Diese Meldung nennt weder Kanal noch Kennung.
    """
    muster = dict(zip(KANAELE, (NUMMER, TELEGRAM_KENNUNG))).get(kanal)
    if muster is None or not isinstance(kennung, str) or not muster.fullmatch(kennung):
        raise ValueError("Ungueltige Kennung")


class GibtEsSchon(Exception):
    """Kurzname, Mitglied oder Hash ist schon vergeben."""


class KontoIstAdmin(Exception):
    """Ein Link ohne Recht auf Admin-Vergabe sollte entstehen, aber das Konto ist (inzwischen) Admin."""


@dataclass(frozen=True)
class Org:
    id: str
    kurzname: str
    name: str
    art: str = "marke"              # 'ueber' (hoechstens eine) oder 'marke'
    ueber_mitarbeit: bool = True    # nur bei einer Marke: Mitglieder der uebergeordneten arbeiten mit


@dataclass(frozen=True)
class Mitglied:
    org_id: str
    konto_kennung: str
    mail: str
    admin: bool
    aktiviert: bool     # hat sein Passwort selbst gesetzt oder kam mit einem vorhandenen Konto


@dataclass(frozen=True)
class Schluessel:
    id: str
    org_id: str
    name: str
    konto_kennung: str | None
    team_auskunft: str | None = None    # Team-Schluessel: Kurzname genau eines Teams, sonst None


@dataclass(frozen=True)
class Team:
    org_id: str
    kurzname: str
    name: str


@dataclass(frozen=True)
class Kanal:
    org_id: str
    konto_kennung: str
    kanal: str              # 'whatsapp' oder 'telegram'
    kennung: str            # Nummer +49... oder Telegram-Kennung: persoenliche Daten, nie ins Log
    bestaetigt_am: float    # Sekunden seit 1970


@dataclass(frozen=True)
class KanalCode:
    id: str
    org_id: str
    konto_kennung: str
    gueltig_bis: float      # Sekunden seit 1970
    verbraucht: bool


@dataclass(frozen=True)
class Einladung:
    id: str
    org_id: str
    konto_kennung: str
    gueltig_bis: float      # Sekunden seit 1970
    verbraucht: bool


@dataclass(frozen=True)
class Firmendaten:
    """Firmendaten einer Organisation. Ihr Inhalt steht nie in Log, Fehlertext oder repr."""

    org_id: str
    firma: str = field(repr=False)
    anschrift: str = field(repr=False)      # mehrzeilig, Zeilen mit \n getrennt
    mail: str = field(repr=False)
    hinweis: str = field(repr=False)        # Satz zur Umsatzsteuer, mehrzeilig erlaubt
    steuernummer: str = field(repr=False)
    geaendert_am: float     # Sekunden seit 1970


class Speicher(Protocol):
    def organisation(self, kurzname: str) -> Org | None: ...
    def organisationen(self) -> list[Org]: ...
    def organisationen_von(self, konto_kennung: str) -> list[tuple[Org, bool]]: ...
    def organisation_anlegen(self, kurzname: str, name: str, art: str = "marke") -> Org: ...
    def organisation_loeschen(self, org_id: str) -> None: ...
    def ueber_organisation(self) -> Org | None: ...
    def ueber_mitarbeit_setzen(self, org_id: str, an: bool) -> None: ...
    def mitglied(self, org_id: str, konto_kennung: str) -> Mitglied | None: ...
    def mitglieder(self, org_id: str) -> list[Mitglied]: ...
    def mitglied_anlegen(self, org_id: str, konto_kennung: str, mail: str, admin: bool,
                         aktiviert: bool) -> Mitglied: ...
    def mitglied_aktivieren(self, konto_kennung: str) -> None: ...
    def mitglied_admin_setzen(self, org_id: str, konto_kennung: str, admin: bool) -> None: ...
    def mitglied_loeschen(self, org_id: str, konto_kennung: str) -> None: ...
    def schluessel_nach_hash(self, sha256: str) -> Schluessel | None: ...
    def schluessel_nach_id(self, org_id: str, schluessel_id: str) -> Schluessel | None: ...
    def schluessel_liste(self, org_id: str) -> list[Schluessel]: ...
    def schluessel_anlegen(self, org_id: str, name: str, sha256: str, konto_kennung: str | None,
                           team_auskunft: str | None = None) -> Schluessel: ...
    def schluessel_widerrufen(self, org_id: str, schluessel_id: str) -> None: ...
    def regel(self, org_id: str, ebene: Ebene, betrifft: str) -> Regel: ...
    def regel_setzen(self, org_id: str, ebene: Ebene, betrifft: str, gesperrt: bool | None,
                     bereiche: Sequence[str] | None, meldung: str) -> None: ...
    def org_bereich_aufnehmen(self, org_id: str, kennung: str) -> list[str]: ...
    def org_bereich_entfernen(self, org_id: str, kennung: str) -> list[str] | None: ...
    def einladung_nach_hash(self, sha256: str) -> Einladung | None: ...
    def einladung_anlegen(self, org_id: str, konto_kennung: str, sha256: str, gueltig_bis: float,
                          jetzt: float, nur_ohne_admin: bool = False) -> None: ...
    def einladung_verbrauchen(self, einladung_id: str, jetzt: float) -> bool: ...
    def einladung_freigeben(self, einladung_id: str, admin_vorher: bool) -> bool: ...
    def team(self, org_id: str, kurzname: str) -> Team | None: ...
    def teams(self, org_id: str) -> list[Team]: ...
    def team_anlegen(self, org_id: str, kurzname: str, name: str) -> Team: ...
    def team_umbenennen(self, org_id: str, kurzname: str, name: str) -> None: ...
    def team_loeschen(self, org_id: str, kurzname: str) -> None: ...
    def team_mitglieder(self, org_id: str, kurzname: str) -> list[str]: ...
    def team_mitglied_setzen(self, org_id: str, kurzname: str, konto_kennung: str) -> None: ...
    def team_mitglied_entfernen(self, org_id: str, kurzname: str, konto_kennung: str) -> None: ...
    def kanaele(self, org_id: str) -> list[Kanal]: ...
    def kanal_setzen(self, org_id: str, konto_kennung: str, kanal: str, kennung: str, jetzt: float) -> None: ...
    def kanal_entfernen(self, org_id: str, konto_kennung: str, kanal: str) -> None: ...
    def kanal_code_anlegen(self, org_id: str, konto_kennung: str, sha256: str, gueltig_bis: float,
                           jetzt: float) -> None: ...
    def kanal_code_nach_hash(self, org_id: str, sha256: str) -> KanalCode | None: ...
    def telegram_verknuepfen(self, org_id: str, code_id: str, konto_kennung: str, kennung: str,
                             jetzt: float) -> bool: ...
    def firmendaten(self, org_id: str) -> Firmendaten | None: ...
    def firmendaten_setzen(self, org_id: str, firma: str, anschrift: str, mail: str, hinweis: str,
                           steuernummer: str, konto_kennung: str, jetzt: float) -> None: ...


def kette_von(speicher: Speicher, org_id: str, konto_kennung: str | None,
              schluessel_id: str | None) -> list[Regel]:
    """Die Regelkette in der Reihenfolge Organisation, Mitglied, Schluessel."""
    kette = [speicher.regel(org_id, "organization", org_id)]
    if konto_kennung is not None:
        kette.append(speicher.regel(org_id, "member", konto_kennung))
    if schluessel_id is not None:
        kette.append(speicher.regel(org_id, "key", schluessel_id))
    return kette


class PgSpeicher:
    """`Speicher` ueber einen `psycopg_pool.ConnectionPool`. Jede Methode ist eine Transaktion."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    def _eine(self, sql: str, werte: tuple) -> tuple | None:
        with self._pool.connection() as conn:
            return conn.execute(sql, werte).fetchone()

    def _alle(self, sql: str, werte: tuple) -> list[tuple]:
        with self._pool.connection() as conn:
            return conn.execute(sql, werte).fetchall()

    def _tun(self, sql: str, werte: tuple) -> None:
        with self._pool.connection() as conn:
            conn.execute(sql, werte)

    @staticmethod
    def _einmalig(tun):
        import psycopg.errors
        try:
            return tun()
        except psycopg.errors.UniqueViolation:
            raise GibtEsSchon() from None

    # --- Organisation ---------------------------------------------------------------------
    @staticmethod
    def _org(z: tuple) -> Org:
        """Zeile (id, kurzname, name, art, ueber_mitarbeit) als Org."""
        return Org(str(z[0]), z[1], z[2], z[3], bool(z[4]))

    def organisation(self, kurzname: str) -> Org | None:
        z = self._eine("select id, kurzname, name, art, ueber_mitarbeit from zugang.organisation"
                       " where kurzname = %s", (kurzname,))
        return self._org(z) if z else None

    def organisationen(self) -> list[Org]:
        zeilen = self._alle("select id, kurzname, name, art, ueber_mitarbeit from zugang.organisation"
                            " order by kurzname", ())
        return [self._org(z) for z in zeilen]

    def organisationen_von(self, konto_kennung: str) -> list[tuple[Org, bool]]:
        zeilen = self._alle(
            "select o.id, o.kurzname, o.name, o.art, o.ueber_mitarbeit, m.admin from zugang.mitglied m"
            " join zugang.organisation o on o.id = m.org_id"
            " where m.konto_kennung = %s::uuid order by o.kurzname", (konto_kennung,))
        return [(self._org(z), bool(z[5])) for z in zeilen]

    def organisation_anlegen(self, kurzname: str, name: str, art: str = "marke") -> Org:
        # Eine zweite 'ueber' scheitert am Teilindex organisation_eine_ueber: auch das ist GibtEsSchon.
        # Den Kurznamen prueft schon die Python-Seite; schluepft doch einer durch, wird die
        # CheckViolation der Datenbank ebenfalls zu KurznameUngueltig.
        import psycopg.errors

        art_pruefen(art)
        kurzname_pruefen(kurzname, art)
        try:
            z = self._einmalig(lambda: self._eine(
                "insert into zugang.organisation (kurzname, name, art) values (%s, %s, %s)"
                " returning id, kurzname, name, art, ueber_mitarbeit",
                (kurzname, name, art)))
        except psycopg.errors.CheckViolation as fehler:
            if fehler.diag.constraint_name in ("organisation_marke_kurzname", "organisation_kurzname_check"):
                raise KurznameUngueltig("Ungueltiger Kurzname") from None
            raise
        return self._org(z)

    def organisation_loeschen(self, org_id: str) -> None:
        self._tun("delete from zugang.organisation where id = %s::uuid", (org_id,))

    def ueber_organisation(self) -> Org | None:
        z = self._eine("select id, kurzname, name, art, ueber_mitarbeit from zugang.organisation"
                       " where art = 'ueber'", ())
        return self._org(z) if z else None

    def ueber_mitarbeit_setzen(self, org_id: str, an: bool) -> None:
        self._tun("update zugang.organisation set ueber_mitarbeit = %s where id = %s::uuid", (an, org_id))

    # --- Mitglied -------------------------------------------------------------------------
    def mitglied(self, org_id: str, konto_kennung: str) -> Mitglied | None:
        z = self._eine(
            "select org_id, konto_kennung, mail, admin, aktiviert_am is not null from zugang.mitglied"
            " where org_id = %s::uuid and konto_kennung = %s::uuid", (org_id, konto_kennung))
        return Mitglied(str(z[0]), str(z[1]), z[2], bool(z[3]), bool(z[4])) if z else None

    def mitglieder(self, org_id: str) -> list[Mitglied]:
        zeilen = self._alle(
            "select org_id, konto_kennung, mail, admin, aktiviert_am is not null from zugang.mitglied"
            " where org_id = %s::uuid order by mail", (org_id,))
        return [Mitglied(str(z[0]), str(z[1]), z[2], bool(z[3]), bool(z[4])) for z in zeilen]

    @staticmethod
    def _einladungen_entwerten(conn: Any, konto_kennung: str) -> None:
        """Wird ein Konto irgendwo Admin, verfaellt jede offene Einladung dieses Kontos.

        Mit Absicht ohne Organisation: Ein Link setzt das Passwort des Kontos, gilt also in jeder
        Organisation. Sonst uebernaehme, wer einen alten Link fuer ein gewoehnliches Mitglied hat, nach
        der Ernennung ein Admin-Konto. Laeuft in der Transaktion der Ernennung.
        """
        conn.execute("update zugang.einladung set verbraucht_am = now()"
                     " where konto_kennung = %s::uuid and verbraucht_am is null", (konto_kennung,))

    @staticmethod
    def _konto_sperren(conn: Any, konto_kennung: str) -> bool:
        """Sperrt die Mitglieds-Zeilen des Kontos bis zum Ende der Transaktion; liefert: irgendwo Admin?

        Ernennung, Ausstellen eines Links ohne Recht auf Admin und Wieder-Oeffnen eines Links nehmen diese
        Sperre, damit sie nacheinander laufen (keine Migration noetig). Die feste Reihenfolge nach
        Organisation haelt mehrere Sperren frei von Verklemmungen. `for no key update` statt `for update`:
        Das Anlegen von Schluesseln und Einladungen nimmt ueber den Fremdschluessel ein `key share` auf
        dieselbe Zeile; damit kollidiert nur `for update` und kann sich verklemmen.
        """
        zeilen = conn.execute("select admin from zugang.mitglied where konto_kennung = %s::uuid"
                              " order by org_id for no key update", (konto_kennung,)).fetchall()
        return any(z[0] for z in zeilen)

    def mitglied_anlegen(self, org_id: str, konto_kennung: str, mail: str, admin: bool,
                         aktiviert: bool) -> Mitglied:
        def tun() -> None:
            with self._pool.connection() as conn:
                if admin:
                    self._konto_sperren(conn, konto_kennung)
                conn.execute(
                    "insert into zugang.mitglied (org_id, konto_kennung, mail, admin, aktiviert_am)"
                    " values (%s::uuid, %s::uuid, %s, %s, case when %s then now() end)",
                    (org_id, konto_kennung, mail, admin, aktiviert))
                if admin:
                    self._einladungen_entwerten(conn, konto_kennung)
        self._einmalig(tun)
        return Mitglied(org_id, konto_kennung, mail, admin, aktiviert)

    def mitglied_aktivieren(self, konto_kennung: str) -> None:
        # Mit Absicht ohne Organisation: Das Passwort gehoert zum Konto, also gilt das Merkmal in
        # jeder Organisation, in der das Konto Mitglied ist.
        self._tun("update zugang.mitglied set aktiviert_am = now()"
                  " where konto_kennung = %s::uuid and aktiviert_am is null", (konto_kennung,))

    def mitglied_admin_setzen(self, org_id: str, konto_kennung: str, admin: bool) -> None:
        # Nur ein echter Wechsel auf Admin entwertet die Einladungen; ein unveraendertes Speichern nicht.
        with self._pool.connection() as conn:
            if admin:
                self._konto_sperren(conn, konto_kennung)
            gewechselt = conn.execute(
                "update zugang.mitglied set admin = %s where org_id = %s::uuid and konto_kennung = %s::uuid"
                " and admin <> %s returning konto_kennung", (admin, org_id, konto_kennung, admin)).fetchone()
            if gewechselt and admin:
                self._einladungen_entwerten(conn, konto_kennung)

    def mitglied_loeschen(self, org_id: str, konto_kennung: str) -> None:
        # Schluessel, Einladungen, Team-Zuordnungen, Kanaele und Codes des Mitglieds fallen ueber den
        # Fremdschluessel mit weg.
        with self._pool.connection() as conn:
            conn.execute(
                "delete from zugang.regel where org_id = %s::uuid and ebene = 'key' and betrifft in"
                " (select id::text from zugang.schluessel where org_id = %s::uuid and konto_kennung = %s::uuid)",
                (org_id, org_id, konto_kennung))
            conn.execute(
                "delete from zugang.regel where org_id = %s::uuid and ebene = 'member' and betrifft = %s",
                (org_id, konto_kennung))
            conn.execute(
                "delete from zugang.mitglied where org_id = %s::uuid and konto_kennung = %s::uuid",
                (org_id, konto_kennung))

    # --- Schluessel -----------------------------------------------------------------------
    @staticmethod
    def _schluessel(z: tuple | None) -> Schluessel | None:
        """Zeile (id, org_id, name, konto_kennung, team_auskunft) als Schluessel."""
        if not z:
            return None
        return Schluessel(str(z[0]), str(z[1]), z[2], str(z[3]) if z[3] is not None else None, z[4])

    def schluessel_nach_hash(self, sha256: str) -> Schluessel | None:
        return self._schluessel(self._eine(
            "select id, org_id, name, konto_kennung, team_auskunft from zugang.schluessel"
            " where sha256 = %s and widerrufen_am is null", (sha256,)))

    def schluessel_nach_id(self, org_id: str, schluessel_id: str) -> Schluessel | None:
        return self._schluessel(self._eine(
            "select id, org_id, name, konto_kennung, team_auskunft from zugang.schluessel"
            " where org_id = %s::uuid and id = %s::uuid and widerrufen_am is null", (org_id, schluessel_id)))

    def schluessel_liste(self, org_id: str) -> list[Schluessel]:
        zeilen = self._alle(
            "select id, org_id, name, konto_kennung, team_auskunft from zugang.schluessel"
            " where org_id = %s::uuid and widerrufen_am is null order by angelegt_am", (org_id,))
        return [self._schluessel(z) for z in zeilen]  # type: ignore[misc]

    def schluessel_anlegen(self, org_id: str, name: str, sha256: str, konto_kennung: str | None,
                           team_auskunft: str | None = None) -> Schluessel:
        z = self._einmalig(lambda: self._eine(
            "insert into zugang.schluessel (org_id, name, sha256, konto_kennung, team_auskunft)"
            " values (%s::uuid, %s, %s, %s::uuid, %s) returning id, org_id, name, konto_kennung, team_auskunft",
            (org_id, name, sha256, konto_kennung, team_auskunft)))
        return self._schluessel(z)  # type: ignore[return-value]

    def schluessel_widerrufen(self, org_id: str, schluessel_id: str) -> None:
        self._tun("update zugang.schluessel set widerrufen_am = now()"
                  " where org_id = %s::uuid and id = %s::uuid and widerrufen_am is null", (org_id, schluessel_id))

    # --- Regel ----------------------------------------------------------------------------
    def regel(self, org_id: str, ebene: Ebene, betrifft: str) -> Regel:
        z = self._eine(
            "select gesperrt, bereiche, meldung from zugang.regel"
            " where org_id = %s::uuid and ebene = %s and betrifft = %s", (org_id, _EBENE_DB[ebene], betrifft))
        if not z:
            return Regel(ebene)
        return Regel(ebene, z[0], frozenset(z[1]) if z[1] is not None else None, z[2] or "")

    def regel_setzen(self, org_id: str, ebene: Ebene, betrifft: str, gesperrt: bool | None,
                     bereiche: Sequence[str] | None, meldung: str) -> None:
        self._tun(
            "insert into zugang.regel (org_id, ebene, betrifft, gesperrt, bereiche, meldung)"
            " values (%s::uuid, %s, %s, %s, %s, %s)"
            " on conflict (org_id, ebene, betrifft) do update set gesperrt = excluded.gesperrt,"
            " bereiche = excluded.bereiche, meldung = excluded.meldung",
            (org_id, _EBENE_DB[ebene], betrifft, gesperrt,
             sorted(bereiche) if bereiche is not None else None, meldung))

    # Bereiche der Organisation um genau eine Kennung aendern: je eine Anweisung, damit zwei gleichzeitige
    # Aufrufe einander nichts ueberschreiben (kein Lesen und Zurueckschreiben). Null heisst bei der
    # Organisation: keine Bereiche (regeln.wirksam). Aufnehmen in null oder in eine fehlende Regel ergibt
    # also genau [kennung]; eine fehlende Regel entsteht wie beim Anlegen einer Marke (gesperrt null,
    # Meldung leer). Entfernen aus null oder aus einer fehlenden Regel aendert nichts und liefert None.
    def org_bereich_aufnehmen(self, org_id: str, kennung: str) -> list[str]:
        z = self._eine(
            "insert into zugang.regel (org_id, ebene, betrifft, gesperrt, bereiche, meldung)"
            " values (%s::uuid, 'org', %s::uuid::text, null, array[%s::text], '')"
            " on conflict (org_id, ebene, betrifft) do update set bereiche = case"
            " when %s::text = any(regel.bereiche) then regel.bereiche"
            " else array_append(coalesce(regel.bereiche, '{}'), %s::text) end returning bereiche",
            (org_id, org_id, kennung, kennung, kennung))
        return list(z[0])  # type: ignore[index]

    def org_bereich_entfernen(self, org_id: str, kennung: str) -> list[str] | None:
        z = self._eine(
            "update zugang.regel set bereiche = array_remove(bereiche, %s::text)"
            " where org_id = %s::uuid and ebene = 'org' and betrifft = org_id::text returning bereiche",
            (kennung, org_id))
        return list(z[0]) if z and z[0] is not None else None

    # --- Einladung ------------------------------------------------------------------------
    def einladung_nach_hash(self, sha256: str) -> Einladung | None:
        z = self._eine(
            "select id, org_id, konto_kennung, extract(epoch from gueltig_bis), verbraucht_am is not null"
            " from zugang.einladung where sha256 = %s", (sha256,))
        return Einladung(str(z[0]), str(z[1]), str(z[2]), float(z[3]), bool(z[4])) if z else None

    def einladung_anlegen(self, org_id: str, konto_kennung: str, sha256: str, gueltig_bis: float,
                          jetzt: float, nur_ohne_admin: bool = False) -> None:
        # Eine neue Einladung macht jede offene desselben Mitglieds ungueltig.
        # nur_ohne_admin: Wer ausstellt, darf keine Admin-Rolle vergeben. Dann unter der Sperre des Kontos
        # nachsehen; ist es inzwischen Admin, entsteht kein Link (KontoIstAdmin).
        with self._pool.connection() as conn:
            if nur_ohne_admin and self._konto_sperren(conn, konto_kennung):
                raise KontoIstAdmin()
            conn.execute(
                "update zugang.einladung set verbraucht_am = to_timestamp(%s)"
                " where org_id = %s::uuid and konto_kennung = %s::uuid and verbraucht_am is null",
                (jetzt, org_id, konto_kennung))
            conn.execute(
                "insert into zugang.einladung (org_id, konto_kennung, sha256, gueltig_bis)"
                " values (%s::uuid, %s::uuid, %s, to_timestamp(%s))", (org_id, konto_kennung, sha256, gueltig_bis))

    def einladung_verbrauchen(self, einladung_id: str, jetzt: float) -> bool:
        z = self._eine(
            "update zugang.einladung set verbraucht_am = to_timestamp(%s)"
            " where id = %s::uuid and verbraucht_am is null and gueltig_bis > to_timestamp(%s) returning id",
            (jetzt, einladung_id, jetzt))
        return z is not None

    def einladung_freigeben(self, einladung_id: str, admin_vorher: bool) -> bool:
        """Oeffnet einen verbrauchten Link wieder (das Setzen des Passworts scheiterte). Liefert, ob er offen ist.

        `admin_vorher`: War das Konto beim Beginn des Einloesens irgendwo Admin? Ist es das jetzt, vorher aber
        nicht, wurde es dazwischen ernannt: Dann bleibt der Link verbraucht, es braucht einen neuen.
        """
        with self._pool.connection() as conn:
            z = conn.execute("select konto_kennung from zugang.einladung where id = %s::uuid",
                             (einladung_id,)).fetchone()
            if z is None or (self._konto_sperren(conn, str(z[0])) and not admin_vorher):
                return False
            conn.execute("update zugang.einladung set verbraucht_am = null where id = %s::uuid", (einladung_id,))
            return True

    # --- Team -----------------------------------------------------------------------------
    def team(self, org_id: str, kurzname: str) -> Team | None:
        z = self._eine("select org_id, kurzname, name from zugang.team where org_id = %s::uuid and kurzname = %s",
                       (org_id, kurzname))
        return Team(str(z[0]), z[1], z[2]) if z else None

    def teams(self, org_id: str) -> list[Team]:
        zeilen = self._alle("select org_id, kurzname, name from zugang.team where org_id = %s::uuid"
                            " order by kurzname", (org_id,))
        return [Team(str(z[0]), z[1], z[2]) for z in zeilen]

    def team_anlegen(self, org_id: str, kurzname: str, name: str) -> Team:
        team_kurzname_pruefen(kurzname)
        self._einmalig(lambda: self._tun(
            "insert into zugang.team (org_id, kurzname, name) values (%s::uuid, %s, %s)", (org_id, kurzname, name)))
        return Team(org_id, kurzname, name)

    def team_umbenennen(self, org_id: str, kurzname: str, name: str) -> None:
        self._tun("update zugang.team set name = %s where org_id = %s::uuid and kurzname = %s",
                  (name, org_id, kurzname))

    def team_loeschen(self, org_id: str, kurzname: str) -> None:
        # Zuerst die Regeln der Team-Schluessel, dann das Team; Zuordnungen und Team-Schluessel per Kaskade.
        with self._pool.connection() as conn:
            conn.execute(
                "delete from zugang.regel where org_id = %s::uuid and ebene = 'key' and betrifft in"
                " (select id::text from zugang.schluessel where org_id = %s::uuid and team_auskunft = %s)",
                (org_id, org_id, kurzname))
            conn.execute("delete from zugang.team where org_id = %s::uuid and kurzname = %s", (org_id, kurzname))

    def team_mitglieder(self, org_id: str, kurzname: str) -> list[str]:
        zeilen = self._alle("select konto_kennung from zugang.team_mitglied where org_id = %s::uuid and team = %s"
                            " order by konto_kennung", (org_id, kurzname))
        return [str(z[0]) for z in zeilen]

    def team_mitglied_setzen(self, org_id: str, kurzname: str, konto_kennung: str) -> None:
        self._tun("insert into zugang.team_mitglied (org_id, team, konto_kennung) values (%s::uuid, %s, %s::uuid)"
                  " on conflict do nothing", (org_id, kurzname, konto_kennung))

    def team_mitglied_entfernen(self, org_id: str, kurzname: str, konto_kennung: str) -> None:
        self._tun("delete from zugang.team_mitglied where org_id = %s::uuid and team = %s"
                  " and konto_kennung = %s::uuid", (org_id, kurzname, konto_kennung))

    # --- Kanal ----------------------------------------------------------------------------
    def kanaele(self, org_id: str) -> list[Kanal]:
        zeilen = self._alle(
            "select org_id, konto_kennung, kanal, kennung, extract(epoch from bestaetigt_am)"
            " from zugang.mitglied_kanal where org_id = %s::uuid order by konto_kennung, kanal", (org_id,))
        return [Kanal(str(z[0]), str(z[1]), z[2], z[3], float(z[4])) for z in zeilen]

    def kanal_setzen(self, org_id: str, konto_kennung: str, kanal: str, kennung: str, jetzt: float) -> None:
        # Ersetzt je Mitglied und Kanal. Gehoert die Kennung schon einem anderen Konto (auch in einer anderen
        # Organisation): GibtEsSchon. Ohne Datenbank-Fehler, denn dessen ERROR-Zeile im Server-Log nennte die
        # Kennung: erst die eigene Zeile weg, dann einfuegen ohne Konflikt; kommt keine Zeile zurueck, rollt
        # das Verlassen des Blocks mit der Ausnahme auch das Entfernen zurueck.
        kanal_pruefen(kanal, kennung)
        with self._pool.connection() as conn:
            conn.execute("delete from zugang.mitglied_kanal where org_id = %s::uuid and konto_kennung = %s::uuid"
                         " and kanal = %s", (org_id, konto_kennung, kanal))
            if conn.execute(
                    "insert into zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)"
                    " values (%s::uuid, %s::uuid, %s, %s, to_timestamp(%s)) on conflict do nothing returning kanal",
                    (org_id, konto_kennung, kanal, kennung, jetzt)).fetchone() is None:
                raise GibtEsSchon()

    def kanal_entfernen(self, org_id: str, konto_kennung: str, kanal: str) -> None:
        self._tun("delete from zugang.mitglied_kanal where org_id = %s::uuid and konto_kennung = %s::uuid"
                  " and kanal = %s", (org_id, konto_kennung, kanal))

    # --- Verknuepfungs-Code ---------------------------------------------------------------
    def kanal_code_anlegen(self, org_id: str, konto_kennung: str, sha256: str, gueltig_bis: float,
                           jetzt: float) -> None:
        # Ein neuer Code macht jeden offenen desselben Mitglieds ungueltig.
        with self._pool.connection() as conn:
            conn.execute(
                "update zugang.kanal_code set verbraucht_am = to_timestamp(%s)"
                " where org_id = %s::uuid and konto_kennung = %s::uuid and verbraucht_am is null",
                (jetzt, org_id, konto_kennung))
            conn.execute(
                "insert into zugang.kanal_code (org_id, konto_kennung, sha256, gueltig_bis)"
                " values (%s::uuid, %s::uuid, %s, to_timestamp(%s))", (org_id, konto_kennung, sha256, gueltig_bis))

    def kanal_code_nach_hash(self, org_id: str, sha256: str) -> KanalCode | None:
        z = self._eine(
            "select id, org_id, konto_kennung, extract(epoch from gueltig_bis), verbraucht_am is not null"
            " from zugang.kanal_code where org_id = %s::uuid and sha256 = %s", (org_id, sha256))
        return KanalCode(str(z[0]), str(z[1]), str(z[2]), float(z[3]), bool(z[4])) if z else None

    def telegram_verknuepfen(self, org_id: str, code_id: str, konto_kennung: str, kennung: str,
                             jetzt: float) -> bool:
        # Alle Saetze in einer Verbindung und damit einer Transaktion. Ist die Kennung schon vergeben, kommt
        # aus dem insert keine Zeile (kein Datenbank-Fehler, der sie ins Server-Log schriebe): GibtEsSchon,
        # und das Verlassen des Blocks rollt update und delete zurueck, der Code bleibt offen.
        kanal_pruefen("telegram", kennung)
        with self._pool.connection() as conn:
            verbraucht = conn.execute(
                "update zugang.kanal_code set verbraucht_am = to_timestamp(%s) where org_id = %s::uuid"
                " and id = %s::uuid and konto_kennung = %s::uuid and verbraucht_am is null"
                " and gueltig_bis > to_timestamp(%s) returning id",
                (jetzt, org_id, code_id, konto_kennung, jetzt))
            if verbraucht.fetchone() is None:
                return False
            conn.execute("delete from zugang.mitglied_kanal where org_id = %s::uuid and konto_kennung = %s::uuid"
                         " and kanal = 'telegram'", (org_id, konto_kennung))
            gesetzt = conn.execute(
                "insert into zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)"
                " values (%s::uuid, %s::uuid, 'telegram', %s, to_timestamp(%s)) on conflict do nothing returning kanal",
                (org_id, konto_kennung, kennung, jetzt))
            if gesetzt.fetchone() is None:
                raise GibtEsSchon()
            return True

    # --- Firmendaten ----------------------------------------------------------------------
    def firmendaten(self, org_id: str) -> Firmendaten | None:
        z = self._eine(
            "select org_id, firma, anschrift, mail, hinweis, steuernummer, extract(epoch from geaendert_am)"
            " from zugang.firmendaten where org_id = %s::uuid", (org_id,))
        return Firmendaten(str(z[0]), z[1], z[2], z[3], z[4], z[5], float(z[6])) if z else None

    def firmendaten_setzen(self, org_id: str, firma: str, anschrift: str, mail: str, hinweis: str,
                           steuernummer: str, konto_kennung: str, jetzt: float) -> None:
        # Ersetzt die ganze Zeile. Die Grenzen der Spalten prueft vorher der Dienst (FirmendatenEin): Lehnte die
        # Datenbank die Zeile ab, nennte ihre Meldung den Inhalt.
        self._tun(
            "insert into zugang.firmendaten (org_id, firma, anschrift, mail, hinweis, steuernummer, geaendert_am,"
            " geaendert_von) values (%s::uuid, %s, %s, %s, %s, %s, to_timestamp(%s), %s::uuid)"
            " on conflict (org_id) do update set firma = excluded.firma, anschrift = excluded.anschrift,"
            " mail = excluded.mail, hinweis = excluded.hinweis, steuernummer = excluded.steuernummer,"
            " geaendert_am = excluded.geaendert_am, geaendert_von = excluded.geaendert_von",
            (org_id, firma, anschrift, mail, hinweis, steuernummer, jetzt, konto_kennung))

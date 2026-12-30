"""Statische Tests des Schemas: Die SQL-Datei wird nur als Text gelesen (keine Datenbank).

Ob das SQL auf der echten Datenbank laeuft, zeigt erst das Einspielen und deploy/speicher_probe.py.
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap
from pathlib import Path

from spaces.zugang import kanaele, speicher
from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis

DIENST = Path(__file__).resolve().parents[1]
SQL = (DIENST / "db" / "001_zugang.sql").read_text(encoding="utf-8")
ZURUECK = (DIENST / "db" / "rueckweg" / "001_zugang_zurueck.sql").read_text(encoding="utf-8")
SQL_002 = (DIENST / "db" / "002_ueber_marke.sql").read_text(encoding="utf-8")
ZURUECK_002 = (DIENST / "db" / "rueckweg" / "002_ueber_marke_zurueck.sql").read_text(encoding="utf-8")
SQL_003 = (DIENST / "db" / "003_teams.sql").read_text(encoding="utf-8")
ZURUECK_003 = (DIENST / "db" / "rueckweg" / "003_teams_zurueck.sql").read_text(encoding="utf-8")
SQL_004 = (DIENST / "db" / "004_firmendaten.sql").read_text(encoding="utf-8")
ZURUECK_004 = (DIENST / "db" / "rueckweg" / "004_firmendaten_zurueck.sql").read_text(encoding="utf-8")
VERIFY_004 = (DIENST / "db" / "verify_004.sql").read_text(encoding="utf-8")


def _ohne_kommentar(text: str) -> str:
    return "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("--"))


OHNE_KOMMENTAR = _ohne_kommentar(SQL)
_KEIN_SPALTENNAME = {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}


def tabellen() -> dict[str, tuple[str, ...]]:
    """Spalten nach 001 und den Ergaenzungen aus 002, 003 und 004 (ADD COLUMN haengt hinten an)."""
    gefunden: dict[str, tuple[str, ...]] = {}
    for text in (SQL, SQL_002, SQL_003, SQL_004):
        rein = _ohne_kommentar(text)
        for name, rumpf in re.findall(r"CREATE TABLE zugang\.(\w+) \((.*?)\n\);", rein, flags=re.S):
            spalten = [z.split()[0] for z in rumpf.splitlines() if z.strip()]
            gefunden[name] = tuple(s for s in spalten if s not in _KEIN_SPALTENNAME)
        for name, spalte in re.findall(r"ALTER TABLE zugang\.(\w+)\s+ADD COLUMN (\w+)", rein):
            gefunden[name] += (spalte,)
    return gefunden


def test_spalten_im_gleichstand_mit_dem_code():
    assert tabellen() == speicher.SPALTEN
    assert speicher.SPALTEN["organisation"] == ("id", "kurzname", "name", "angelegt_am", "art", "ueber_mitarbeit")
    assert speicher.SPALTEN["schluessel"][-1] == "team_auskunft"
    assert set(speicher.SPALTEN) >= {"team", "team_mitglied", "mitglied_kanal", "kanal_code"}
    assert speicher.SPALTEN["firmendaten"] == ("org_id", "firma", "anschrift", "mail", "hinweis", "steuernummer",
                                               "geaendert_am", "geaendert_von")


def test_jede_tabelle_traegt_die_organisation():
    for name, spalten in tabellen().items():
        if name != "organisation":
            assert "org_id" in spalten, name


_SQL_WORTE = {
    "select", "from", "where", "and", "order", "by", "insert", "into", "values", "returning", "update",
    "set", "delete", "join", "on", "is", "not", "null", "in", "conflict", "do", "excluded", "now",
    "to_timestamp", "extract", "epoch", "text", "uuid", "zugang", "s", "o", "m",
    "case", "when", "then", "end", "for", "no", "key", "else", "any", "array_append", "array_remove",
    "array", "coalesce", "nothing",
}


def sql_saetze() -> list[str]:
    """Alle SQL-Saetze von PgSpeicher; nebeneinander stehende Zeichenketten sind schon zusammengefuegt."""
    baum = ast.parse(textwrap.dedent(inspect.getsource(speicher.PgSpeicher)))
    return [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)
            and re.match(r"(select|insert|update|delete) ", k.value)]


def test_code_nennt_nur_vorhandene_tabellen_und_spalten():
    saetze = sql_saetze()
    assert len(saetze) >= 20
    bekannt = _SQL_WORTE | set(speicher.SPALTEN) | {s for spalten in speicher.SPALTEN.values() for s in spalten}
    for satz in saetze:
        assert set(re.findall(r"zugang\.(\w+)", satz)) <= set(speicher.SPALTEN), satz
        ohne_werte = re.sub(r"'[^']*'", "", satz)
        for wort in re.findall(r"[a-z_][a-z_0-9]*", ohne_werte):
            assert wort in bekannt, (wort, satz)


def test_jeder_satz_ausser_den_drei_nachschlage_wegen_traegt_die_organisation():
    ohne = [s for s in sql_saetze() if "org_id" not in s and "zugang.organisation" not in s]
    # Erlaubt ohne Organisation: Nachschlagen ueber den Hash, Aendern einer Einladung ueber ihre Kennung
    # und das Merkmal "Passwort gesetzt", das am Konto haengt und nur gesetzt, nie geloescht wird.
    aktivieren = "update zugang.mitglied set aktiviert_am = now() where konto_kennung = %s::uuid and aktiviert_am is null"
    # Ebenso am Konto: Wird es Admin, verfallen seine offenen Einladungen in jeder Organisation (ein Link
    # setzt das Passwort des Kontos). Nur entwerten, nie freigeben.
    entwerten = "update zugang.einladung set verbraucht_am = now() where konto_kennung = %s::uuid and verbraucht_am is null"
    for satz in ohne:
        assert ("sha256 = %s" in satz or ("zugang.einladung" in satz and "id = %s::uuid" in satz)
                or satz in (aktivieren, entwerten)), satz
    assert aktivieren in ohne and entwerten in ohne


def test_nur_abfrage_parameter():
    quelle = inspect.getsource(speicher.PgSpeicher)
    assert 'f"' not in quelle and ".format(" not in quelle and '" %' not in quelle


def test_keine_rechte_fuer_die_daten_schnittstelle():
    for zeile in OHNE_KOMMENTAR.splitlines():
        if re.search(r"\b(anon|authenticated|PUBLIC)\b", zeile):
            assert zeile.lstrip().startswith("REVOKE"), zeile
    assert "REVOKE ALL ON SCHEMA zugang FROM PUBLIC, anon, authenticated;" in SQL
    assert "REVOKE ALL ON ALL TABLES IN SCHEMA zugang FROM PUBLIC, anon, authenticated;" in SQL


def test_kein_kennwort_und_keine_anmeldung_im_sql():
    assert not re.search(r"password", OHNE_KOMMENTAR, flags=re.I)
    assert "CREATE ROLE zugang_dienst NOLOGIN;" in SQL


def test_eine_transaktion():
    for text in (SQL, SQL_002, ZURUECK_002, SQL_003, ZURUECK_003, SQL_004, ZURUECK_004):
        rein = _ohne_kommentar(text).strip()
        assert rein.startswith("BEGIN;") and rein.endswith("COMMIT;")


def test_rueckweg_fasst_nur_das_eigene_schema_an():
    befehle = [z.strip() for z in ZURUECK.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == ["BEGIN;", "DROP SCHEMA zugang CASCADE;", "DROP ROLE IF EXISTS zugang_dienst;", "COMMIT;"]


def test_002_fasst_nur_die_organisation_an_und_vergibt_keine_rechte():
    rein = _ohne_kommentar(SQL_002)
    assert set(re.findall(r"zugang\.(\w+)", rein)) == {"organisation"}
    assert not re.search(r"\b(GRANT|REVOKE|DROP|CREATE ROLE|anon|authenticated|PUBLIC)\b", rein)


def test_rueckweg_002_entfernt_genau_die_ergaenzung():
    befehle = [z.strip() for z in ZURUECK_002.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == [
        "BEGIN;",
        "DROP INDEX zugang.organisation_eine_ueber;",
        "ALTER TABLE zugang.organisation DROP CONSTRAINT organisation_marke_kurzname;",
        "ALTER TABLE zugang.organisation DROP COLUMN ueber_mitarbeit;",
        "ALTER TABLE zugang.organisation DROP COLUMN art;",
        "COMMIT;",
    ]


def test_003_vergibt_rechte_nur_dem_dienst():
    rein = _ohne_kommentar(SQL_003)
    for zeile in rein.splitlines():
        if re.search(r"\b(anon|authenticated|PUBLIC)\b", zeile):
            assert zeile.lstrip().startswith("REVOKE"), zeile
    tabellen_003 = "zugang.team, zugang.team_mitglied, zugang.mitglied_kanal, zugang.kanal_code"
    assert f"REVOKE ALL ON {tabellen_003} FROM PUBLIC, anon, authenticated;" in rein
    assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabellen_003} TO zugang_dienst;" in rein


def test_003_legt_nur_an():
    rein = _ohne_kommentar(SQL_003)
    assert not re.search(r"(?m)^\s*(DROP|DELETE|UPDATE|TRUNCATE)\b", rein)      # "ON DELETE CASCADE" bleibt erlaubt
    assert not re.search(r"CREATE ROLE|password", rein, flags=re.I)
    assert set(re.findall(r"ALTER TABLE zugang\.(\w+)", rein)) == {"schluessel"}


def test_003_eine_kennung_gehoert_nur_einem_konto():
    assert "UNIQUE (kanal, kennung)," in SQL_003 and "CHECK (kanal IN ('whatsapp', 'telegram'))" in SQL_003


def test_formen_im_gleichstand_mit_python():
    muster = re.findall(r"kennung ~ '([^']*)'", SQL_003)
    assert muster == ["^" + kanaele.NUMMER.pattern + "$", "^" + kanaele.TELEGRAM_KENNUNG.pattern + "$"]
    assert "kurzname ~ '^" + speicher.TEAM_KURZNAME.pattern + "$'" in SQL_003


def test_rueckweg_003_entfernt_genau_die_ergaenzung():
    befehle = [z.strip() for z in ZURUECK_003.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == [
        "BEGIN;",
        "UPDATE zugang.schluessel SET widerrufen_am = now() WHERE team_auskunft IS NOT NULL AND widerrufen_am IS NULL;",
        "ALTER TABLE zugang.schluessel DROP COLUMN team_auskunft;",
        "DROP TABLE zugang.kanal_code;", "DROP TABLE zugang.mitglied_kanal;",
        "DROP TABLE zugang.team_mitglied;", "DROP TABLE zugang.team;", "COMMIT;"]


def test_004_rechte_nur_dem_dienst():
    rechte = [z.strip() for z in _ohne_kommentar(SQL_004).splitlines() if re.match(r"\s*(GRANT|REVOKE)\b", z)]
    assert rechte == ["REVOKE ALL ON zugang.firmendaten FROM PUBLIC, anon, authenticated;",
                      "GRANT SELECT, INSERT, UPDATE ON zugang.firmendaten TO zugang_dienst;"]


def test_004_legt_nur_an():
    rein = _ohne_kommentar(SQL_004)
    assert not re.search(r"(?m)^\s*(DROP|DELETE|UPDATE|TRUNCATE|ALTER TABLE)\b", rein)   # "ON DELETE CASCADE" bleibt erlaubt
    assert not re.search(r"CREATE ROLE|password", rein, flags=re.I)
    assert re.findall(r"CREATE TABLE zugang\.(\w+)", rein) == ["firmendaten"]


def test_004_und_rueckweg_warten_nicht_lange_auf_sperren():
    # Der Fremdschluessel und das DROP sperren auch zugang.organisation: lieber abbrechen als den Dienst aufhalten.
    for text in (SQL_004, ZURUECK_004):
        zeilen = [z for z in _ohne_kommentar(text).splitlines() if z.strip()]
        assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]


def test_rueckweg_004_verweigert_mit_daten():
    rein = _ohne_kommentar(ZURUECK_004)
    block = re.search(r"DO \$\$.*?\n\$\$;", rein, flags=re.S)
    assert block is not None
    assert "RAISE EXCEPTION 'zugang 004 zurueck: verweigert, es gibt Firmendaten.';" in block.group()
    assert "IF EXISTS (SELECT 1 FROM zugang.firmendaten) THEN" in block.group()
    # Nach der Pruefung faellt genau die eine Tabelle, sonst nichts.
    danach = [z.strip() for z in rein[block.end():].splitlines() if z.strip()]
    assert danach == ["DROP TABLE zugang.firmendaten;", "COMMIT;"]


def test_verify_004_laesst_nichts_zurueck():
    rein = _ohne_kommentar(VERIFY_004).strip()
    assert rein.startswith("BEGIN;\n") and rein.endswith("\nROLLBACK;")
    assert "COMMIT" not in rein
    zeilen = rein.splitlines()
    assert zeilen.index("SAVEPOINT probe;") < zeilen.index("ROLLBACK TO SAVEPOINT probe;")
    # Das ok steht vor dem Zuruecknehmen: Danach ginge die Transaktion auch nach einer gescheiterten Probe weiter.
    assert [z for z in zeilen if z][-4:] == [
        "SELECT 'verify_004 ok';", "ROLLBACK TO SAVEPOINT probe;", "RESET ROLE;", "ROLLBACK;"]


def test_speicher_im_gedaechtnis_hat_dieselben_methoden():
    def methoden(klasse) -> dict[str, list[str]]:
        return {n: list(inspect.signature(f).parameters)
                for n, f in inspect.getmembers(klasse, inspect.isfunction) if not n.startswith("_")}

    protokoll = methoden(speicher.Speicher)
    assert methoden(speicher.PgSpeicher) == protokoll
    assert methoden(SpeicherImGedaechtnis) == protokoll


def _saetze_von(methode: str) -> list[str]:
    baum = ast.parse(textwrap.dedent(inspect.getsource(getattr(speicher.PgSpeicher, methode))))
    return [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)
            and re.match(r"(select|insert|update|delete) ", k.value)]


def test_org_bereich_aendern_je_ein_satz_ohne_lesen_und_zurueckschreiben():
    # Nur die Regel der Organisation selbst. Aufnehmen: null oder keine Regel heisst keine Bereiche, also
    # entsteht genau [kennung] (fehlende Regel wie beim Anlegen einer Marke). Entfernen: null bleibt null.
    aufnehmen = ("insert into zugang.regel (org_id, ebene, betrifft, gesperrt, bereiche, meldung)"
                 " values (%s::uuid, 'org', %s::uuid::text, null, array[%s::text], '')"
                 " on conflict (org_id, ebene, betrifft) do update set bereiche = case"
                 " when %s::text = any(regel.bereiche) then regel.bereiche"
                 " else array_append(coalesce(regel.bereiche, '{}'), %s::text) end returning bereiche")
    entfernen = ("update zugang.regel set bereiche = array_remove(bereiche, %s::text)"
                 " where org_id = %s::uuid and ebene = 'org' and betrifft = org_id::text returning bereiche")
    assert _saetze_von("org_bereich_aufnehmen") == [aufnehmen]
    assert _saetze_von("org_bereich_entfernen") == [entfernen]


def test_ernennung_und_einladung_laufen_unter_derselben_kontosperre():
    # Ohne Migration: Die Mitglieds-Zeilen des Kontos werden gesperrt (feste Reihenfolge), in der
    # Ernennung, beim Ausstellen ohne Recht auf Admin und beim Wieder-Oeffnen eines Links.
    sperre = "select admin from zugang.mitglied where konto_kennung = %s::uuid order by org_id for no key update"
    assert sperre in sql_saetze()
    quelle = inspect.getsource(speicher.PgSpeicher)
    for methode in ("mitglied_anlegen", "mitglied_admin_setzen", "einladung_anlegen", "einladung_freigeben"):
        rumpf = inspect.getsource(getattr(speicher.PgSpeicher, methode))
        assert "self._konto_sperren(conn, " in rumpf, methode
    assert quelle.count("self._konto_sperren(conn, ") == 4


# Eine schon vergebene Kennung darf keinen Datenbank-Fehler ausloesen: Postgres schriebe die ERROR-Zeile samt
# DETAIL "Key (kanal, kennung)=(...)" und damit die Nummer ins eigene Server-Log. Darum zuerst die eigene Zeile
# entfernen, dann `on conflict do nothing returning`; kommt keine Zeile zurueck, ist die Kennung vergeben und
# die Transaktion rollt beim Verlassen des Blocks zurueck (GibtEsSchon).
_KANAL_WEG = ("delete from zugang.mitglied_kanal where org_id = %s::uuid and konto_kennung = %s::uuid"
              " and kanal = %s")


def test_kanal_setzen_ohne_datenbank_fehler():
    setzen = ("insert into zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)"
              " values (%s::uuid, %s::uuid, %s, %s, to_timestamp(%s)) on conflict do nothing returning kanal")
    assert _saetze_von("kanal_setzen") == [_KANAL_WEG, setzen]
    quelle = inspect.getsource(speicher.PgSpeicher.kanal_setzen)
    assert "raise GibtEsSchon()" in quelle and "self._einmalig(" not in quelle


def test_telegram_verknuepfen_in_einer_transaktion_ohne_datenbank_fehler():
    # Code verbrauchen und Kanal setzen in einer Verbindung; ist die Kennung vergeben, rollt alles zurueck.
    verbrauchen = ("update zugang.kanal_code set verbraucht_am = to_timestamp(%s) where org_id = %s::uuid and id = %s::uuid"
                   " and konto_kennung = %s::uuid and verbraucht_am is null and gueltig_bis > to_timestamp(%s) returning id")
    weg = ("delete from zugang.mitglied_kanal where org_id = %s::uuid and konto_kennung = %s::uuid"
           " and kanal = 'telegram'")
    setzen = ("insert into zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)"
              " values (%s::uuid, %s::uuid, 'telegram', %s, to_timestamp(%s)) on conflict do nothing returning kanal")
    assert _saetze_von("telegram_verknuepfen") == [verbrauchen, weg, setzen]
    quelle = inspect.getsource(speicher.PgSpeicher.telegram_verknuepfen)
    assert "raise GibtEsSchon()" in quelle and "self._einmalig(" not in quelle
    assert quelle.count("self._pool.connection()") == 1


def test_kein_insert_auf_mitglied_kanal_ohne_on_conflict_do_nothing():
    einfuegen = [s for s in sql_saetze() if s.startswith("insert into zugang.mitglied_kanal")]
    assert len(einfuegen) == 2
    assert all(s.endswith(" on conflict do nothing returning kanal") for s in einfuegen)
    # Und kein update, das die Kennung umschreibt und dabei an UNIQUE (kanal, kennung) scheitern koennte.
    assert not [s for s in sql_saetze() if s.startswith("update zugang.mitglied_kanal")]


def test_kanal_fehler_nennen_die_kennung_nie():
    assert "raise GibtEsSchon() from None" in inspect.getsource(speicher.PgSpeicher._einmalig)


def test_team_loeschen_raeumt_die_regeln_der_schluessel():
    assert _saetze_von("team_loeschen") == [
        "delete from zugang.regel where org_id = %s::uuid and ebene = 'key' and betrifft in"
        " (select id::text from zugang.schluessel where org_id = %s::uuid and team_auskunft = %s)",
        "delete from zugang.team where org_id = %s::uuid and kurzname = %s"]


def test_jede_abfrage_der_schluessel_liest_die_team_auskunft():
    lesen = [s for s in sql_saetze() if re.match(r"select .* from zugang\.schluessel", s) or
             s.startswith("insert into zugang.schluessel")]
    assert len(lesen) == 4
    for satz in lesen:
        assert re.search(r"(select|returning) id, org_id, name, konto_kennung, team_auskunft\b", satz), satz

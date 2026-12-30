"""Statische Tests des Schemas: Die SQL-Dateien werden nur als Text gelesen (keine Datenbank).

Ob das SQL auf einem echten Postgres laeuft und sperrt, zeigt test_sperren_pg.py. Wo das Schema
eine Grenze des Kerns wiederholt, steht hier der Wert aus dem Modul gegen den Text der Datei.
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap
from pathlib import Path
from typing import get_args

import pytest

from spaces.abrechnung import modell, pg_speicher, speicher
from spaces.abrechnung.modell import AngebotStand, Einheit, HandelndeArt
from spaces.abrechnung.tests import pg

DIENST = Path(__file__).resolve().parents[1]
SQL = (DIENST / "db" / "001_abrechnung.sql").read_text(encoding="utf-8")
ZURUECK = (DIENST / "db" / "rueckweg" / "001_abrechnung_zurueck.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR = "\n".join(z for z in SQL.splitlines() if not z.lstrip().startswith("--"))
SQL_002 = (DIENST / "db" / "002_projekt_und_vertrag.sql").read_text(encoding="utf-8")
ZURUECK_002 = (DIENST / "db" / "rueckweg" / "002_projekt_und_vertrag_zurueck.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR_002 = "\n".join(z for z in SQL_002.splitlines() if not z.lstrip().startswith("--"))
ZURUECK_002_OHNE_KOMMENTAR = "\n".join(z for z in ZURUECK_002.splitlines() if not z.lstrip().startswith("--"))
SQL_003 = (DIENST / "db" / "003_vertrag_weitergabe.sql").read_text(encoding="utf-8")
ZURUECK_003 = (DIENST / "db" / "rueckweg" / "003_vertrag_weitergabe_zurueck.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR_003 = "\n".join(z for z in SQL_003.splitlines() if not z.lstrip().startswith("--"))
ZURUECK_003_OHNE_KOMMENTAR = "\n".join(z for z in ZURUECK_003.splitlines() if not z.lstrip().startswith("--"))
SQL_004 = (DIENST / "db" / "004_aussteller_abbild.sql").read_text(encoding="utf-8")
ZURUECK_004 = (DIENST / "db" / "rueckweg" / "004_aussteller_abbild_zurueck.sql").read_text(encoding="utf-8")
VERIFY_004 = (DIENST / "db" / "verify_004.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR_004 = "\n".join(z for z in SQL_004.splitlines() if not z.lstrip().startswith("--"))
ZURUECK_004_OHNE_KOMMENTAR = "\n".join(z for z in ZURUECK_004.splitlines() if not z.lstrip().startswith("--"))
VERIFY_004_OHNE_KOMMENTAR = "\n".join(z for z in VERIFY_004.splitlines() if not z.lstrip().startswith("--"))
# Das Muster eines Projekt-Verweises (Slug von pm-claw) und die Grenze der Steuernummer, wie im Kern.
PROJEKT_MUSTER = speicher.PROJEKT_MUSTER
STEUERNUMMER_MAX = speicher.STEUERNUMMER_MAX
KIND_TABELLEN = {"position", "paket_zeile", "angebot_zeile"}
_KEIN_SPALTENNAME = {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}

# Die Spalten, auf die sich der Speicher in Postgres stuetzt, in dieser Reihenfolge.
SPALTEN = pg_speicher.SPALTEN
# Wo die Reihenfolge des Einfuegens eine Liste ordnet (bei gleichem Tag, Zeitpunkt oder Namen).
MIT_FOLGE = ("fassung", "paket", "kunde", "angebot", "verlauf")
# Die beiden Tabellen, an die nur angehaengt wird und die einen Stand ihres Elterneintrags festhalten.
ANHAENG_TABELLEN = ("fassung_verworfen", "paket_ausgeblendet")
# Jede Tabelle, die sich nach dem Einfuegen nie mehr aendert (aendern, loeschen und leeren gesperrt).
UNVERAENDERLICH = ("verlauf", "fassung", "position", "paket", "paket_zeile", *ANHAENG_TABELLEN)


def rumpfe(text: str = OHNE_KOMMENTAR) -> dict[str, list[str]]:
    """Je Tabelle die Zeilen ihres CREATE TABLE, ohne Leerraum am Rand."""
    gefunden: dict[str, list[str]] = {}
    for name, rumpf in re.findall(r"CREATE TABLE abrechnung\.(\w+) \((.*?)\n\);", text, flags=re.S):
        gefunden[name] = [z.strip() for z in rumpf.splitlines() if z.strip()]
    return gefunden


def alle_rumpfe() -> dict[str, list[str]]:
    """Die Tabellen aus 001, dahinter die, die 002 neu anlegt (`vertrag`)."""
    return {**rumpfe(), **rumpfe(OHNE_KOMMENTAR_002)}


def tabellen() -> dict[str, tuple[str, ...]]:
    """Je Tabelle aus 001 ihre Spalten, dahinter die, die 002 mit ADD COLUMN anfuegt, und die neue
    Tabelle `vertrag` aus 002 (im Einzelnen in test_002_vertrag_wie_vereinbart), dahinter, was 003 an
    den Vertrag und 004 an das Angebot anfuegt."""
    spalten = {name: [z.split()[0] for z in zeilen if z.split()[0] not in _KEIN_SPALTENNAME]
               for name, zeilen in alle_rumpfe().items()}
    for text in (OHNE_KOMMENTAR_002, OHNE_KOMMENTAR_003, OHNE_KOMMENTAR_004):
        for name, aenderung in re.findall(r"ALTER TABLE abrechnung\.(\w+)\s+(ADD COLUMN [^;]*);", text):
            spalten[name] += re.findall(r"ADD COLUMN (\w+)", aenderung)
    return {name: tuple(s) for name, s in spalten.items()}


def spalte(tabelle: str, name: str) -> str:
    """Die Zeile, die die Spalte anlegt (in CREATE TABLE von 001 oder 002)."""
    treffer = [z for z in alle_rumpfe()[tabelle] if z.split()[0] == name]
    assert len(treffer) == 1, (tabelle, name)
    return treffer[0]


def test_eine_transaktion():
    assert OHNE_KOMMENTAR.strip().startswith("BEGIN;") and OHNE_KOMMENTAR.strip().endswith("COMMIT;")


def test_tabellen_und_spalten_wie_vereinbart():
    assert tabellen() == SPALTEN
    for name in MIT_FOLGE:
        assert spalte(name, "folge").startswith("folge bigint GENERATED ALWAYS AS IDENTITY"), name
    # Den Tag einer Fassung haelt die Pruefung beim Festschreiben eindeutig, nur unter den nicht verworfenen.
    assert not any("gueltig_ab)" in z for z in rumpfe()["fassung"] if z.startswith("UNIQUE"))
    for name in ("fassung", "paket"):
        assert any(z.rstrip(",") == "UNIQUE (org, id)" for z in rumpfe()[name]), name
    assert rumpfe()["fassung_verworfen"] == [
        "fassung_id uuid PRIMARY KEY,", "org text NOT NULL,", "ersetzt_durch uuid NOT NULL,",
        "verworfen_am timestamptz NOT NULL,", "UNIQUE (ersetzt_durch),", "CHECK (ersetzt_durch <> fassung_id),",
        "FOREIGN KEY (org, fassung_id) REFERENCES abrechnung.fassung (org, id),",
        "FOREIGN KEY (org, ersetzt_durch) REFERENCES abrechnung.fassung (org, id)"]
    assert rumpfe()["paket_ausgeblendet"] == [
        "paket_id uuid PRIMARY KEY,", "org text NOT NULL,", "ausgeblendet_am timestamptz NOT NULL,",
        "FOREIGN KEY (org, paket_id) REFERENCES abrechnung.paket (org, id)"]
    assert any(z.rstrip(",") == "UNIQUE (org, jahr, laufend)" for z in rumpfe()["angebot"])
    assert any(z.rstrip(",") == "PRIMARY KEY (org, jahr)" for z in rumpfe()["zaehler"])


def test_jede_tabelle_ausser_den_kindern_traegt_die_organisation():
    for name in SPALTEN:
        if name in KIND_TABELLEN:
            assert "org" not in tabellen()[name], name
        else:
            assert spalte(name, "org").rstrip(",") == "org text NOT NULL", name


def test_keine_kommazahl():
    assert not re.search(r"\b(numeric|decimal|real|double|float\w*|money)\b", OHNE_KOMMENTAR, flags=re.I)


def test_kennungen_und_zeitpunkte():
    for name, spalten in SPALTEN.items():
        if "id" in spalten:
            assert spalte(name, "id").startswith("id uuid "), name
            assert "DEFAULT gen_random_uuid()" in spalte(name, "id"), name
    for name, feld in [("fassung", "angelegt_am"), ("fassung_verworfen", "verworfen_am"), ("paket", "angelegt_am"),
                       ("paket_ausgeblendet", "ausgeblendet_am"), ("angebot", "angelegt_am"),
                       ("angebot", "gesendet_am"), ("angebot", "entschieden_am"),
                       ("angebot", "zurueckgezogen_am"), ("verlauf", "zeit"), ("vertrag", "unterschrieben_am")]:
        assert spalte(name, feld).startswith(f"{feld} timestamptz "), (name, feld)
    for name, feld in [("fassung", "gueltig_ab"), ("angebot", "gueltig_bis")]:
        assert spalte(name, feld).startswith(f"{feld} date "), (name, feld)


def _liste(werte: tuple[str, ...]) -> str:
    return ", ".join(f"'{w}'" for w in werte)


def test_grenzen_wie_im_kern():
    """Jede Grenze im Schema steht hier mit dem Wert aus dem Code; keine Grenze fehlt oder ist zu viel."""
    zwischen = {
        ("position", "platz"): (1, speicher.MAX_POSITIONEN),
        ("position", "preis_cent"): (0, modell.PREIS_MAX_CENT),
        ("paket_zeile", "platz"): (1, speicher.MAX_ZEILEN),
        ("paket_zeile", "menge_hundertstel"): (modell.MENGE_MIN, modell.MENGE_MAX),
        ("angebot", "gueltig_tage"): (speicher.GUELTIG_TAGE_MIN, speicher.GUELTIG_TAGE_MAX),
        ("angebot_zeile", "platz"): (1, speicher.MAX_ZEILEN),
        ("angebot_zeile", "menge_hundertstel"): (modell.MENGE_MIN, modell.MENGE_MAX),
        ("angebot_zeile", "einzelpreis_cent"): (0, modell.PREIS_MAX_CENT),
        ("angebot_zeile", "listenpreis_cent"): (0, modell.PREIS_MAX_CENT),
    }
    laenge = {
        ("position", "name"): (1, speicher.NAME_MAX),
        ("position", "text"): (0, speicher.TEXT_MAX),
        ("paket", "name"): (1, speicher.NAME_MAX),
        ("kunde", "rechnungsname"): (1, speicher.NAME_MAX),
        ("kunde", "anschrift"): (0, speicher.TEXT_MAX),
        ("kunde", "mail"): (0, speicher.MAIL_MAX),
        ("kunde", "kontakt_ref"): (0, speicher.KONTAKT_REF_MAX),
        ("angebot", "empfaenger_name"): (0, speicher.NAME_MAX),
        ("angebot", "empfaenger_anschrift"): (0, speicher.TEXT_MAX),
        ("angebot", "absage_grund"): (0, speicher.TEXT_MAX),
        ("angebot", "rueckzug_grund"): (0, speicher.TEXT_MAX),
        ("angebot", "berichtigung_grund"): (0, speicher.TEXT_MAX),
        ("angebot_zeile", "name"): (1, speicher.NAME_MAX),
        ("angebot_zeile", "text"): (0, speicher.TEXT_MAX),
        ("angebot_zeile", "grund"): (0, speicher.TEXT_MAX),
    }
    for (tabelle, feld), (unten, oben) in zwischen.items():
        assert spalte(tabelle, feld).startswith(f"{feld} integer NOT NULL CHECK ({feld} BETWEEN {unten} AND {oben})"), (
            tabelle, feld)
    for (tabelle, feld), (unten, oben) in laenge.items():
        assert f"CHECK (char_length({feld}) BETWEEN {unten} AND {oben})" in spalte(tabelle, feld), (tabelle, feld)
    assert len(re.findall(r"\bBETWEEN\b", OHNE_KOMMENTAR)) == len(zwischen) + len(laenge)


def test_listen_und_schluessel_wie_im_kern():
    schluessel = f"CHECK (schluessel ~ '^{modell._SCHLUESSEL.pattern}$')"
    for tabelle in ("position", "paket_zeile", "angebot_zeile"):
        assert schluessel in spalte(tabelle, "schluessel"), tabelle
    for tabelle in ("position", "angebot_zeile"):
        assert f"CHECK (einheit IN ({_liste(get_args(Einheit))}))" in spalte(tabelle, "einheit"), tabelle
    assert f"CHECK (stand IN ({_liste(get_args(AngebotStand))}))" in spalte("angebot", "stand")
    arten = _liste(get_args(HandelndeArt))
    assert f"CHECK (angelegt_von_art IN ({arten}))" in spalte("angebot", "angelegt_von_art")
    assert f"CHECK (urheber_art IN ({arten}))" in spalte("verlauf", "urheber_art")


@pytest.mark.parametrize("text", [OHNE_KOMMENTAR, OHNE_KOMMENTAR_002], ids=["001", "002"])
def test_keine_rechte_fuer_die_daten_schnittstelle(text: str):
    """`anon`, `authenticated` und `PUBLIC` stehen nur in REVOKE; die Supabase-Rollen nur in einem
    Block, der sie erst nennt, wenn es sie gibt (ein reines Postgres kennt sie nicht)."""
    geschuetzt: str | None = None
    for zeile in (z.strip() for z in text.splitlines()):
        pruefung = re.fullmatch(r"IF EXISTS \(SELECT 1 FROM pg_roles WHERE rolname = '(anon|authenticated)'\) THEN",
                                zeile)
        if pruefung:
            geschuetzt = pruefung.group(1)
            continue
        if zeile == "END IF;":
            geschuetzt = None
        for rolle in re.findall(r"\b(anon|authenticated)\b", zeile):
            assert zeile.startswith("REVOKE ") and rolle == geschuetzt, zeile
        if re.search(r"\bPUBLIC\b", zeile):
            assert zeile.startswith("REVOKE "), zeile
    for rolle in ("PUBLIC", "anon", "authenticated"):
        for was in ("SCHEMA abrechnung", "ALL TABLES IN SCHEMA abrechnung", "ALL SEQUENCES IN SCHEMA abrechnung",
                    "ALL FUNCTIONS IN SCHEMA abrechnung"):
            assert f"REVOKE ALL ON {was} FROM {rolle};" in text, (rolle, was)


def test_kein_passwort_und_rolle_ohne_anmeldung():
    assert not re.search(r"password", SQL, flags=re.I)
    assert "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'abrechnung_dienst') THEN" in OHNE_KOMMENTAR
    assert "CREATE ROLE abrechnung_dienst NOLOGIN;" in OHNE_KOMMENTAR


def test_rechte_der_rolle_genau_so():
    rechte = [z.strip() for z in OHNE_KOMMENTAR.splitlines() if z.strip().startswith("GRANT")]
    assert rechte == [
        "GRANT USAGE ON SCHEMA abrechnung TO abrechnung_dienst;",
        "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA abrechnung TO abrechnung_dienst;",
        "GRANT UPDATE ON abrechnung.kunde, abrechnung.angebot, abrechnung.zaehler TO abrechnung_dienst;",
        "GRANT DELETE ON abrechnung.angebot_zeile TO abrechnung_dienst;",
    ]
    assert "DEFAULT PRIVILEGES" not in OHNE_KOMMENTAR


def test_rueckweg_genau():
    befehle = [z.strip() for z in ZURUECK.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == ["BEGIN;", "DROP SCHEMA abrechnung CASCADE;", "DROP ROLE IF EXISTS abrechnung_dienst;",
                       "COMMIT;"]


def test_zeilenenden_fest_auf_lf():
    regeln = (DIENST / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "*.sql text eol=lf" in [" ".join(z.split()) for z in regeln]
    assert "*.sh text eol=lf" in [" ".join(z.split()) for z in regeln]
    for datei in (DIENST / "db").rglob("*.sql"):
        assert b"\r" not in datei.read_bytes(), datei


# --- Die SQL-Texte von PgSpeicher ----------------------------------------------------------

PG_QUELLE = Path(pg_speicher.__file__).read_text(encoding="utf-8")
_SQL_WORTE = {
    "select", "from", "where", "and", "order", "by", "desc", "limit", "insert", "into", "values", "returning",
    "update",
    "set", "delete", "in", "on", "conflict", "do", "for", "share", "no", "key", "transaction", "isolation",
    "level", "repeatable", "read", "committed", "pg_advisory_xact_lock", "hashtext", "abrechnung", "s", "left", "join",
    "nothing", "is", "null", "union",
}
# Die Sperre beim Anlegen einer Fassung; ihr Parameter ist die Organisation.
SPERRE_FASSUNG = "select pg_advisory_xact_lock(hashtext('abrechnung.fassung'), hashtext(%s))"
_ELTERN = {"position": "fassung_id", "paket_zeile": "paket_id", "angebot_zeile": "angebot_id"}


def sql_saetze() -> list[str]:
    """Alle SQL-Texte in pg_speicher.py; nebeneinander stehende Zeichenketten sind schon eins."""
    return [k.value for k in ast.walk(ast.parse(PG_QUELLE)) if isinstance(k, ast.Constant)
            and isinstance(k.value, str) and re.match(r"(select|insert|update|delete|set) ", k.value)]


def test_preisliste_erst_fassungen_dann_positionen():
    """In einer schreibenden Transaktion (READ COMMITTED) kann zwischen zwei Anfragen eine neue
    Fassung festgeschrieben werden. Kommen die Fassungen zuerst, fehlt sie ganz; kaemen die
    Positionen zuerst, stuende sie ohne Positionen da."""
    quelle = textwrap.dedent(inspect.getsource(pg_speicher.PgSpeicher._fassungen))
    saetze = sorted((k for k in ast.walk(ast.parse(quelle)) if isinstance(k, ast.Constant)
                     and isinstance(k.value, str) and k.value.startswith("select ")),
                    key=lambda k: (k.lineno, k.col_offset))
    tabellen = [re.findall(r"from abrechnung\.(\w+)", k.value)[0] for k in saetze]
    assert tabellen == ["fassung", "position"]


def _ordnung(methode: object, tabelle: str) -> list[str]:
    """Je Anfrage der Methode an `tabelle`, die nach der Organisation filtert: was nach `order by` steht."""
    quelle = textwrap.dedent(inspect.getsource(methode))  # type: ignore[arg-type]
    saetze = [k.value for k in ast.walk(ast.parse(quelle)) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    return [re.search(r" order by (.+)$", s).group(1) for s in saetze  # type: ignore[union-attr]
            if re.search(rf" from abrechnung\.{tabelle} where org = %s order by ", s)]


def test_listen_nach_zeit_und_folge_geordnet():
    """Angebote: neuestes zuerst, bei gleicher Zeit das zuletzt angelegte (folge). Kunden und Pakete:
    in der Reihenfolge des Anlegens; nach dem Namen sortiert danach Python, stabil, sodass bei
    gleichem Namen `folge` entscheidet."""
    assert _ordnung(pg_speicher.PgSpeicher.angebote, "angebot") == ["angelegt_am desc, folge desc"]
    assert _ordnung(pg_speicher.PgSpeicher.kunden, "kunde") == ["folge"]
    assert _ordnung(pg_speicher.PgSpeicher.pakete, "paket") == ["folge"]


def test_sql_nennt_nur_bekannte_tabellen_und_spalten():
    saetze = sql_saetze()
    assert len(saetze) >= 30
    bekannt = _SQL_WORTE | set(SPALTEN) | {s for spalten in SPALTEN.values() for s in spalten}
    for satz in saetze:
        assert set(re.findall(r"abrechnung\.(\w+)", re.sub(r"'[^']*'", "", satz))) <= set(SPALTEN), satz
        for wort in re.findall(r"[a-z_][a-z_0-9]*", re.sub(r"'[^']*'", "", satz)):
            assert wort in bekannt, (wort, satz)


def test_jede_anweisung_nennt_die_organisation():
    """Ausnahmen: die drei Kind-Tabellen, ueber die Kennung ihres Elterneintrags, und die Wahl der
    Isolation. Die Sperre beim Anlegen einer Fassung nennt die Organisation als Parameter."""
    ohne = [s for s in sql_saetze() if not re.search(r"\borg\b", s)]
    assert SPERRE_FASSUNG in ohne
    for satz in ohne:
        if satz == SPERRE_FASSUNG or satz.startswith("set transaction "):
            continue
        tabellen = set(re.findall(r"abrechnung\.(\w+)", satz))
        assert len(tabellen) == 1 and tabellen <= set(_ELTERN), satz
        eltern = _ELTERN[tabellen.pop()]
        assert satz.startswith("insert into ") or f"where {eltern} = %s" in satz, satz


def test_kein_f_string_und_kein_zusammengesetzter_text():
    baum = ast.parse(PG_QUELLE)
    for knoten in ast.walk(baum):
        assert not isinstance(knoten, ast.JoinedStr), ast.unparse(knoten)
        if isinstance(knoten, ast.BinOp) and isinstance(knoten.op, (ast.Add, ast.Mod)):
            seiten = (knoten.left, knoten.right)
            assert not any(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in seiten), ast.unparse(knoten)
        if isinstance(knoten, ast.Attribute):
            assert knoten.attr not in ("format", "join"), ast.unparse(knoten)


def test_beide_speicher_haben_die_methoden_des_protokolls():
    def methoden(klasse: type) -> dict[str, list[str]]:
        return {n: list(inspect.signature(f).parameters)
                for n, f in inspect.getmembers(klasse, inspect.isfunction) if not n.startswith("_")}

    protokoll = methoden(speicher.Speicher)
    assert len(protokoll) == 23
    assert methoden(speicher.SpeicherImGedaechtnis) == protokoll
    assert methoden(pg_speicher.PgSpeicher) == protokoll


def test_sperre_haelt_merkmal_und_version_des_entwurfs():
    """Im Entwurf darf das Merkmal des Menschen nicht verloren gehen und die Version nicht sinken."""
    assert "(OLD.von_mensch_bearbeitet AND NOT NEW.von_mensch_bearbeitet) OR NEW.version < OLD.version" in OHNE_KOMMENTAR


def _ausdruck(name: str, text: str = OHNE_KOMMENTAR) -> str:
    """Der Ausdruck einer benannten Pruefung in einer Zeile, ohne Leerraum am Rand der Zeilen."""
    treffer = re.search(rf"ADD CONSTRAINT {name} CHECK \((.*?)\n\);", text, flags=re.S)
    assert treffer is not None, name
    return " ".join(z.strip() for z in treffer.group(1).splitlines() if z.strip())


def test_pruefungen_des_zurueckziehens_und_berichtigens():
    """Ein zurueckgezogenes Angebot hat Zeitpunkt und Grund des Zurueckziehens, jedes andere keins
    von beiden; Entwurf und verworfenes Angebot haben keinen Grund einer Berichtigung. Was davon kein
    Weg erreicht, zeigt nur der Text des CHECK: Die Tests schalten keine Trigger ab."""
    entschieden = _ausdruck("angebot_entschieden")
    assert "(zurueckgezogen_am IS NOT NULL) = (stand = 'zurueckgezogen')" in entschieden
    assert "(rueckzug_grund <> '') = (stand = 'zurueckgezogen')" in entschieden
    assert "(entschieden_am IS NOT NULL) = (stand IN ('angenommen', 'abgelehnt'))" in entschieden
    festgeschrieben = _ausdruck("angebot_festgeschrieben")
    assert "CASE WHEN stand IN ('entwurf', 'verworfen')" in festgeschrieben
    assert "AND berichtigung_grund = ''" in festgeschrieben


def test_sperre_kennt_die_neuen_wege():
    """Zurueckziehen und Berichtigen aendern je genau ihre Spalten."""
    flach = " ".join(OHNE_KOMMENTAR.split())
    assert ("WHEN OLD.stand = 'gesendet' AND NEW.stand = 'zurueckgezogen'"
            " THEN ARRAY['stand', 'zurueckgezogen_am', 'rueckzug_grund']") in flach
    assert "THEN ARRAY['stand', 'entschieden_am', 'absage_grund', 'berichtigung_grund']" in flach


def _flach() -> str:
    return " ".join(OHNE_KOMMENTAR.split())


def test_unveraenderliche_tabellen_nur_anhaengen():
    """Fuer jede Rolle gesperrt: aendern, loeschen und leeren (Trigger); siehe test_sperren_pg.py. Das
    Paket gehoert dazu, ausgeblendet wird es in seiner eigenen Tabelle."""
    flach = _flach()
    assert len(re.findall(r"CREATE TRIGGER nur_anhaengen ", flach)) == len(UNVERAENDERLICH)
    for name in UNVERAENDERLICH:
        assert (f"CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.{name}"
                " FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();") in flach, name
        assert (f"CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.{name}"
                " FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();") in flach, name


def test_pruefung_beim_festschreiben():
    """Aufgeschoben bis zum Festschreiben; nimmt dieselbe Sperre je Organisation wie der Speicher und
    meldet sich mit dem Namen, den der Speicher in seinen Fehler uebersetzt."""
    flach = _flach()
    assert ("CREATE CONSTRAINT TRIGGER fassung_reihe AFTER INSERT ON abrechnung.fassung"
            " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION abrechnung.fassung_reihe();") in flach
    assert "PERFORM pg_advisory_xact_lock(hashtext('abrechnung.fassung'), hashtext(NEW.org));" in flach
    assert "ERRCODE = 'exclusion_violation', CONSTRAINT = 'fassung_reihe'" in flach
    assert pg_speicher._EINDEUTIG["fassung_reihe"] == (speicher.Ungueltig, speicher.FASSUNG_ZU_FRUEH)
    assert pg_speicher._EINDEUTIG["fassung_verworfen_pkey"] == (speicher.Gesperrt, speicher.FASSUNG_VERWORFEN)
    assert "fassung_org_gueltig_ab_key" not in pg_speicher._EINDEUTIG


def test_verwerfen_nur_kommend_und_mit_der_ersetzenden():
    flach = _flach()
    assert "f.id = NEW.ersetzt_durch AND f.xmin = pg_current_xact_id()::xid" in flach
    assert "f.id = NEW.fassung_id AND f.gueltig_ab > (now() AT TIME ZONE 'Europe/Berlin')::date" in flach
    assert ("CREATE TRIGGER nur_beim_ersetzen BEFORE INSERT ON abrechnung.fassung_verworfen"
            " FOR EACH ROW EXECUTE FUNCTION abrechnung.fassung_verworfen_sperre();") in flach


def test_neue_fassung_stellt_read_committed_selbst_ein():
    """Die Pruefung beim Festschreiben arbeitet nur in READ COMMITTED; das Anlegen einer Fassung stellt
    es als erste Anweisung seiner Transaktion ein, vor der Sperre der Organisation, gleich was Rolle
    oder Datenbank vorgeben."""
    quelle = textwrap.dedent(inspect.getsource(pg_speicher.PgSpeicher.fassung_anlegen))
    saetze = sorted((k for k in ast.walk(ast.parse(quelle)) if isinstance(k, ast.Constant)
                     and isinstance(k.value, str) and re.match(r"(select|insert|set) ", k.value)),
                    key=lambda k: (k.lineno, k.col_offset))
    assert [k.value for k in saetze[:2]] == ["set transaction isolation level read committed", SPERRE_FASSUNG]


def test_gruende_stehen_getrimmt():
    """Der Kern trimmt jeden Grund; leer ist er nur, wo der Stand keinen hat."""
    assert _ausdruck("angebot_gruende_getrimmt") == (
        "absage_grund = btrim(absage_grund) AND rueckzug_grund = btrim(rueckzug_grund)"
        " AND berichtigung_grund = btrim(berichtigung_grund)")


def test_fassungen_nach_tag_und_folge():
    """Bei gleichem Tag (eine verworfene und ihre Ersetzende) entscheidet die Reihenfolge des Anlegens,
    wie im Speicher im Gedaechtnis."""
    quelle = textwrap.dedent(inspect.getsource(pg_speicher.PgSpeicher._fassungen))
    assert " order by fassung.gueltig_ab, fassung.folge\"" in quelle


# --- 002: Angebot an ein Projekt und Vertrag ------------------------------------------------

def _flach_002() -> str:
    return " ".join(OHNE_KOMMENTAR_002.split())


def _funktion(text: str, name: str) -> str:
    """Der ganze Text einer Funktion, von CREATE bis zum schliessenden `$$;`."""
    treffer = re.findall(rf"CREATE (?:OR REPLACE )?FUNCTION abrechnung\.{name}\(\).*?\n\$\$;", text, flags=re.S)
    assert len(treffer) == 1, name
    return treffer[0]


def _erster_do_block(text: str) -> str:
    """Der Rumpf des DO-Blocks, der gleich nach BEGIN steht (ab 004 nach der Grenze fuer das Warten)."""
    treffer = re.match(r"BEGIN;\s*(?:SET LOCAL lock_timeout = '5s';\s*)?DO \$\$\n(.*?)\n\$\$;", text.strip(), flags=re.S)
    assert treffer is not None
    return treffer.group(1)


def test_002_eine_transaktion_und_zuerst_die_pruefung():
    """Zuerst bricht ein DO-Block ab, wenn 002 schon eingespielt ist oder ein Sales-Kontakt bei zwei
    Kunden einer Organisation steht; erst danach aendert 002 etwas."""
    befehle = OHNE_KOMMENTAR_002.strip()
    assert befehle.startswith("BEGIN;") and befehle.endswith("COMMIT;")
    pruefung = _erster_do_block(befehle)
    assert "RAISE EXCEPTION 'abrechnung 002: schon eingespielt.';" in pruefung
    assert "RAISE EXCEPTION 'abrechnung 002: doppelte Sales-Kontakte bei Kunden, bitte zuerst bereinigen.';" in pruefung
    assert pruefung.index("schon eingespielt") < pruefung.index("doppelte Sales-Kontakte")


def test_002_grenzen_wie_im_kern():
    flach = _flach_002()
    assert (f"ADD COLUMN projekt_ref text NOT NULL DEFAULT '' CHECK (projekt_ref = '' OR projekt_ref ~ "
            f"'{PROJEKT_MUSTER}')") in flach
    assert (f"ADD COLUMN kontakt_ref text NOT NULL DEFAULT '' CHECK (char_length(kontakt_ref) BETWEEN 0 AND "
            f"{speicher.KONTAKT_REF_MAX})") in flach
    assert (f"ADD COLUMN steuernummer text NOT NULL DEFAULT '' CHECK (char_length(steuernummer) BETWEEN 0 AND "
            f"{STEUERNUMMER_MAX})") in flach
    assert len(re.findall(r"\bBETWEEN\b", OHNE_KOMMENTAR_002)) == 2
    assert len(re.findall(r"\bADD COLUMN\b", OHNE_KOMMENTAR_002)) == 3


def test_002_empfaenger_genau_eins():
    """Ein Angebot gehoert zu genau einem Kunden oder einem Projekt; einen Sales-Kontakt traegt nur
    ein Angebot an ein Projekt."""
    assert _ausdruck("angebot_empfaenger", OHNE_KOMMENTAR_002) == (
        "(kunde_id IS NULL) <> (projekt_ref = '') AND (kontakt_ref = '' OR kunde_id IS NULL)")
    flach = _flach_002()
    assert "ALTER TABLE abrechnung.angebot ALTER COLUMN kunde_id DROP NOT NULL;" in flach
    assert "ALTER TABLE abrechnung.angebot ADD CONSTRAINT angebot_org_id UNIQUE (org, id);" in flach
    assert ("CREATE UNIQUE INDEX kunde_org_kontakt ON abrechnung.kunde (org, kontakt_ref)"
            " WHERE kontakt_ref <> '';") in flach


def test_002_vertrag_wie_vereinbart():
    assert set(rumpfe(OHNE_KOMMENTAR_002)) == {"vertrag"}
    assert rumpfe(OHNE_KOMMENTAR_002)["vertrag"] == [
        "id uuid PRIMARY KEY DEFAULT gen_random_uuid(),", "org text NOT NULL,", "angebot_id uuid NOT NULL UNIQUE,",
        "kunde_id uuid NOT NULL,", "unterschrieben_am timestamptz NOT NULL,", "unterschrieben_von_name text NOT NULL,",
        "unterschrieben_von_art text NOT NULL CHECK (unterschrieben_von_art = 'mensch'),",
        "folge bigint GENERATED ALWAYS AS IDENTITY,",
        "FOREIGN KEY (org, angebot_id) REFERENCES abrechnung.angebot (org, id),",
        "FOREIGN KEY (org, kunde_id) REFERENCES abrechnung.kunde (org, id)"]
    assert not re.search(r"\b(numeric|decimal|real|double|float\w*|money)\b", OHNE_KOMMENTAR_002, flags=re.I)


def test_002_vertrag_nur_anhaengen_und_nur_zu_angenommenem():
    flach = _flach_002()
    assert ("CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON abrechnung.vertrag"
            " FOR EACH ROW EXECUTE FUNCTION abrechnung.unveraenderlich();") in flach
    assert ("CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON abrechnung.vertrag"
            " FOR EACH STATEMENT EXECUTE FUNCTION abrechnung.unveraenderlich();") in flach
    assert ("CREATE TRIGGER nur_zu_angenommenem BEFORE INSERT ON abrechnung.vertrag"
            " FOR EACH ROW EXECUTE FUNCTION abrechnung.vertrag_neu_sperre();") in flach
    sperre = " ".join(_funktion(OHNE_KOMMENTAR_002, "vertrag_neu_sperre").split())
    assert "LANGUAGE plpgsql SET search_path = pg_catalog AS" in sperre
    assert ("SELECT a.stand, a.kunde_id, a.kontakt_ref INTO stand_jetzt, angebot_kunde, angebot_kontakt"
            " FROM abrechnung.angebot a WHERE a.id = NEW.angebot_id AND a.org = NEW.org FOR SHARE;") in sperre
    assert "IF stand_jetzt IS DISTINCT FROM 'angenommen' THEN" in sperre
    assert "IF NEW.kunde_id IS DISTINCT FROM angebot_kunde THEN" in sperre
    assert "WHERE k.id = NEW.kunde_id AND k.org = NEW.org;" in sperre
    assert "IF kunde_kontakt IS DISTINCT FROM angebot_kontakt THEN" in sperre
    assert sperre.count("RAISE EXCEPTION 'abrechnung.vertrag: der Kunde passt nicht zum Angebot.';") == 2


def test_002_sperre_des_angebots_nur_mit_den_zwei_aenderungen():
    """`angebot_sperre` aus 002 ist die aus 001 mit genau zwei Aenderungen: Ein Angebot mit Vertrag
    aendert sich nicht mehr, und ein Entwurf darf auch Projekt und Sales-Kontakt wechseln."""
    alt = _funktion(SQL, "angebot_sperre")
    erwartet = alt.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    erwartet = erwartet.replace(
        "            THEN ARRAY['kunde_id', 'gueltig_tage', 'version', 'von_mensch_bearbeitet']\n",
        "            THEN ARRAY['kunde_id', 'projekt_ref', 'kontakt_ref', 'gueltig_tage', 'version',\n"
        "                       'von_mensch_bearbeitet']\n", 1)
    erwartet = erwartet.replace(
        "        RETURN OLD;\n    END IF;\n",
        "        RETURN OLD;\n    END IF;\n"
        "    IF EXISTS (SELECT 1 FROM abrechnung.vertrag v WHERE v.angebot_id = OLD.id) THEN\n"
        "        RAISE EXCEPTION 'abrechnung.angebot: zu diesem Angebot gibt es einen Vertrag.';\n"
        "    END IF;\n", 1)
    assert erwartet.count("abrechnung.vertrag") == 1 and "projekt_ref" in erwartet
    assert _funktion(SQL_002, "angebot_sperre") == erwartet


def test_002_rechte_genau_so():
    rechte = [z.strip() for z in OHNE_KOMMENTAR_002.splitlines() if z.strip().startswith("GRANT")]
    assert rechte == ["GRANT SELECT, INSERT ON abrechnung.vertrag TO abrechnung_dienst;"]
    assert "DEFAULT PRIVILEGES" not in OHNE_KOMMENTAR_002
    assert not re.search(r"password|CREATE ROLE|DROP ROLE", SQL_002, flags=re.I)


def test_rueckweg_002_prueft_zuerst_und_stellt_die_sperre_wie_in_001_her():
    befehle = ZURUECK_002_OHNE_KOMMENTAR.strip()
    assert befehle.startswith("BEGIN;") and befehle.endswith("COMMIT;")
    pruefung = _erster_do_block(befehle)
    for meldung in ("es gibt Vertraege.", "es gibt Angebote an ein Projekt.", "es gibt Kunden mit Steuernummer."):
        assert f"RAISE EXCEPTION 'abrechnung 002 zurueck: verweigert, {meldung}';" in pruefung, meldung
    wie_in_001 = _funktion(SQL, "angebot_sperre").replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    assert _funktion(ZURUECK_002, "angebot_sperre") == wie_in_001
    assert not re.search(r"\b(CASCADE|DROP SCHEMA|ROLE)\b", ZURUECK_002_OHNE_KOMMENTAR)


# --- 003: Weitergabe des Vertrags --------------------------------------------------------------

def test_003_grund_hoechstens_wie_im_kern():
    """Der Grund einer abgelehnten Weitergabe hat 1 bis `WEITERGABE_GRUND_MAX` Zeichen, wie der Kern ihn
    kuerzt; der Rueckweg nimmt die Pruefung mit den Spalten wieder weg."""
    flach = " ".join(OHNE_KOMMENTAR_003.split())
    assert ("ADD CONSTRAINT vertrag_abgelehnt_grund_laenge CHECK (weitergabe_abgelehnt_grund IS NULL"
            f" OR char_length(weitergabe_abgelehnt_grund) BETWEEN 1 AND {speicher.WEITERGABE_GRUND_MAX})") in flach
    assert len(re.findall(r"\bBETWEEN\b", OHNE_KOMMENTAR_003)) == 1
    assert "DROP CONSTRAINT vertrag_abgelehnt_grund_laenge," in " ".join(ZURUECK_003_OHNE_KOMMENTAR.split())


def test_003_spalten_der_weitergabe():
    assert tabellen()["vertrag"][-3:] == ("weitergegeben_am", "weitergabe_abgelehnt_am", "weitergabe_abgelehnt_grund")
    assert len(re.findall(r"\bADD COLUMN\b", OHNE_KOMMENTAR_003)) == 3


# --- 004: Aussteller am gesendeten Angebot -------------------------------------------------------

AUSSTELLER_SPALTEN = ("aussteller_name", "aussteller_anschrift", "aussteller_mail", "aussteller_hinweis")


def test_004_spalten_und_ganz_oder_gar_nicht():
    """Vier Spalten, die leer sein duerfen und keine Vorgabe haben; entweder alle oder keine, bei Entwurf und
    verworfenem Angebot keine, und der Name ist nicht leer."""
    assert tabellen()["angebot"][-4:] == AUSSTELLER_SPALTEN
    flach = " ".join(OHNE_KOMMENTAR_004.split())
    for name in AUSSTELLER_SPALTEN:
        assert f"ADD COLUMN {name} text NULL CHECK (" in flach, name
    assert len(re.findall(r"\bADD COLUMN\b", OHNE_KOMMENTAR_004)) == 4
    assert not re.search(r"\bDEFAULT\b", OHNE_KOMMENTAR_004)
    assert _ausdruck("angebot_aussteller", OHNE_KOMMENTAR_004) == (
        "CASE WHEN stand IN ('entwurf', 'verworfen')"
        " THEN num_nonnulls(aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis) = 0"
        " ELSE num_nonnulls(aussteller_name, aussteller_anschrift, aussteller_mail, aussteller_hinweis) IN (0, 4)"
        " AND aussteller_name IS DISTINCT FROM ''"
        " END")


def test_004_grenzen_wie_im_kern():
    flach = " ".join(OHNE_KOMMENTAR_004.split())
    grenzen = speicher.AUSSTELLER_MAX
    assert [f"aussteller_{feld}" for feld in grenzen] == list(AUSSTELLER_SPALTEN)
    for feld, oben in grenzen.items():
        assert (f"ADD COLUMN aussteller_{feld} text NULL"
                f" CHECK (char_length(aussteller_{feld}) BETWEEN 0 AND {oben})") in flach, feld
    assert len(re.findall(r"\bBETWEEN\b", OHNE_KOMMENTAR_004)) == len(grenzen)


def test_004_und_rueckweg_warten_nicht_lange_auf_sperren():
    for text in (OHNE_KOMMENTAR_004, ZURUECK_004_OHNE_KOMMENTAR):
        zeilen = [z for z in text.splitlines() if z.strip()]
        assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"] and zeilen[-1] == "COMMIT;"


def test_004_prueft_zuerst():
    pruefung = _erster_do_block(OHNE_KOMMENTAR_004)
    folge = ["RAISE EXCEPTION 'abrechnung 004: zuerst 003 einspielen.';",
             "RAISE EXCEPTION 'abrechnung 004: schon eingespielt.';",
             "LOCK TABLE abrechnung.angebot IN ACCESS EXCLUSIVE MODE;"]
    orte = [pruefung.index(stelle) for stelle in folge]
    assert orte == sorted(orte)


def _ersetzt(text: str, alt: str, neu: str) -> str:
    assert text.count(alt) == 1, alt
    return text.replace(alt, neu)


def test_004_sperre_nur_mit_dem_abbild():
    """`angebot_sperre` aus 004 ist die aus 002 mit genau einer Ersetzung: Beim Senden, und nur dort, duerfen
    sich auch die vier Spalten des Ausstellers aendern. `angebot_neu_sperre` ist die aus 001 mit genau einer
    Ersetzung: Beim Einfuegen sind die vier leer."""
    erwartet = _ersetzt(
        _funktion(SQL_002, "angebot_sperre"),
        "            THEN ARRAY['stand', 'nummer', 'jahr', 'laufend', 'gesendet_am', 'gueltig_bis',\n"
        "                       'empfaenger_name', 'empfaenger_anschrift']\n",
        "            THEN ARRAY['stand', 'nummer', 'jahr', 'laufend', 'gesendet_am', 'gueltig_bis',\n"
        "                       'empfaenger_name', 'empfaenger_anschrift', 'aussteller_name',\n"
        "                       'aussteller_anschrift', 'aussteller_mail', 'aussteller_hinweis']\n")
    assert _funktion(SQL_004, "angebot_sperre") == erwartet
    erwartet_neu = _ersetzt(
        _funktion(SQL, "angebot_neu_sperre").replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1),
        "                        NEW.zurueckgezogen_am) <> 0\n",
        "                        NEW.zurueckgezogen_am, NEW.aussteller_name, NEW.aussteller_anschrift,\n"
        "                        NEW.aussteller_mail, NEW.aussteller_hinweis) <> 0\n")
    assert _funktion(SQL_004, "angebot_neu_sperre") == erwartet_neu


def test_004_aendert_keine_rechte():
    """Der Dienst darf das Angebot schon seit 001 als ganze Tabelle lesen, anlegen und aendern; CREATE OR
    REPLACE laesst die Rechte an den Funktionen, wie sie sind."""
    for text in (OHNE_KOMMENTAR_004, ZURUECK_004_OHNE_KOMMENTAR):
        assert not re.search(r"\b(GRANT|REVOKE|ROLE|OWNER|PRIVILEGES|SECURITY)\b", text, flags=re.I)
        assert not re.search(r"\b(CREATE|DROP) (TRIGGER|TABLE|SCHEMA)\b|\bCASCADE\b", text, flags=re.I)
    assert "GRANT UPDATE ON abrechnung.kunde, abrechnung.angebot, abrechnung.zaehler TO abrechnung_dienst;" in SQL


def test_rueckweg_004_prueft_zuerst():
    pruefung = _erster_do_block(ZURUECK_004_OHNE_KOMMENTAR)
    sperre = pruefung.index("LOCK TABLE abrechnung.angebot IN ACCESS EXCLUSIVE MODE;")
    assert sperre < pruefung.index(
        "RAISE EXCEPTION 'abrechnung 004 zurueck: verweigert, es gibt Angebote mit Aussteller.';")
    assert _funktion(ZURUECK_004, "angebot_sperre") == _funktion(SQL_002, "angebot_sperre")
    assert _funktion(ZURUECK_004, "angebot_neu_sperre") == _funktion(SQL, "angebot_neu_sperre").replace(
        "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    assert re.findall(r"DROP (\w+) (\w+)", ZURUECK_004_OHNE_KOMMENTAR) == [
        ("CONSTRAINT", "angebot_aussteller"), *(("COLUMN", name) for name in reversed(AUSSTELLER_SPALTEN))]


def test_rueckweg_002_weigert_sich_mit_004():
    """Der juengste Rueckweg kommt zuerst: 002 nennt 004 vor 003, und beides, ehe er etwas sperrt oder aendert."""
    pruefung = _erster_do_block(ZURUECK_002_OHNE_KOMMENTAR)
    flach = " ".join(pruefung.split())
    assert ("WHERE attrelid = 'abrechnung.angebot'::regclass AND attname = 'aussteller_name' AND NOT attisdropped) THEN"
            " RAISE EXCEPTION 'abrechnung 002 zurueck: zuerst den Rueckweg 004 einspielen.';") in flach
    folge = ["zuerst den Rueckweg 004 einspielen", "zuerst den Rueckweg 003 einspielen", "LOCK TABLE"]
    orte = [pruefung.index(stelle) for stelle in folge]
    assert orte == sorted(orte)


def test_verify_004_laesst_nichts_zurueck():
    rein = VERIFY_004_OHNE_KOMMENTAR.strip()
    assert rein.startswith("BEGIN;\n") and rein.endswith("\nROLLBACK;")
    assert "COMMIT" not in rein
    zeilen = rein.splitlines()
    assert zeilen.index("SAVEPOINT probe;") < zeilen.index("SET ROLE abrechnung_dienst;")
    # Das ok steht vor dem Zuruecknehmen: Danach ginge die Transaktion auch nach einer gescheiterten Probe weiter.
    assert [z for z in zeilen if z][-4:] == [
        "SELECT 'verify_004 ok';", "ROLLBACK TO SAVEPOINT probe;", "RESET ROLE;", "ROLLBACK;"]
    # Der Zaehler der Angebotsnummern bleibt unberuehrt.
    assert "zaehler" not in rein


def test_anweisungen_achten_auf_bloecke():
    """Der Helfer, mit dem die Pruefungen Anweisung fuer Anweisung laufen: Er trennt nur zwischen Anweisungen."""
    assert pg.anweisungen("-- a; b\nBEGIN;\nDO $$\n-- c'\nBEGIN x := 'y;'; END\n$$;\nSELECT 'it''s; $$';\n") == [
        "BEGIN;", "DO $$\n-- c'\nBEGIN x := 'y;'; END\n$$;", "SELECT 'it''s; $$';"]
    einzeln = pg.anweisungen(VERIFY_004)
    assert [a.split()[0] for a in einzeln] == [
        "BEGIN;", "DO", "DO", "SAVEPOINT", "SET", "DO", "SELECT", "ROLLBACK", "RESET", "ROLLBACK;"]


def test_004_dateien_lassen_sich_zusammenfuegen():
    """Vor dem Einspielen laufen Migration, Pruefung und Rueckweg zusammen in einer Transaktion, ohne ihre
    eigenen Zeilen BEGIN, COMMIT und ROLLBACK: Jede steht darum allein auf ihrer Zeile, und jede Datei endet
    mit einem Zeilenende."""
    for text, ende in ((SQL_004, "COMMIT;"), (VERIFY_004, "ROLLBACK;"), (ZURUECK_004, "COMMIT;")):
        assert text.endswith(f"\n{ende}\n")
        zeilen = text.splitlines()
        assert zeilen.count("BEGIN;") == 1 and zeilen.count(ende) == 1
        uebrig = "\n".join(z for z in zeilen if z not in ("BEGIN;", ende))
        assert not re.search(r"^\s*(COMMIT|ABORT|ROLLBACK(?! TO SAVEPOINT probe;$))", uebrig, flags=re.I | re.M)

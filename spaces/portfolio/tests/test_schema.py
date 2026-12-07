"""Statische Tests des Schemas: Die SQL-Dateien werden nur als Text gelesen (keine Datenbank).

Muster: spaces/abrechnung/tests/test_schema.py. Ob das SQL auf einem echten Postgres laeuft und
sperrt, zeigt test_db_sperren.py. Wo das Schema eine Grenze des Kerns wiederholt, steht hier der Wert
aus dem Modul gegen den Text der Datei; die Spalten heissen wie die Felder der Datenklassen.
"""
from __future__ import annotations

import ast
import dataclasses
import inspect
import re
import textwrap
from pathlib import Path
from typing import get_args

from spaces.portfolio import bewertung, eingang, lauf, modell, pg_speicher, speicher
from spaces.portfolio.bewertung import Bewertung, Empfehlung
from spaces.portfolio.eingang import Angaben, Beleg, Einreichung
from spaces.portfolio.gespraech import Gespraech, Nachricht, Rolle
from spaces.portfolio.lauf import Lauf
from spaces.portfolio.modell import (
    Abteilung,
    Anlass,
    Anteil,
    Anwaerter,
    Arbeitspaket,
    Art,
    AuftragsStand,
    Entscheidung,
    EntscheidungsArt,
    GespraechsStand,
    Kapazitaet,
    Mitglied,
    OrgEintrag,
    PaketStand,
    PlanAnteil,
    PlanStand,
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
)

DIENST = Path(__file__).resolve().parents[1]
SQL = (DIENST / "db" / "001_portfolio.sql").read_text(encoding="utf-8")
ZURUECK = (DIENST / "db" / "rueckweg" / "001_portfolio_zurueck.sql").read_text(encoding="utf-8")
OHNE_KOMMENTAR = "\n".join(z for z in SQL.splitlines() if not z.lstrip().startswith("--"))
_KEIN_SPALTENNAME = {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}

# Je Tabelle die Datenklasse, deren Felder ihre Spalten sind, und die Felder, die anders stehen: die
# Angaben einer Einreichung Feld fuer Feld daneben, Nachrichten und Anteile eines Plans in Kind-Tabellen.
KLASSE: dict[str, tuple[type, tuple[str, ...]]] = {
    "abteilung": (Abteilung, ()),
    "mitglied": (Mitglied, ()),
    "anwaerter": (Anwaerter, ()),
    "ziel": (Ziel, ()),
    "projekt": (Projekt, ()),
    "anteil": (Anteil, ()),
    "arbeitspaket": (Arbeitspaket, ()),
    "verlauf": (VerlaufsEintrag, ()),
    "org_verlauf": (OrgEintrag, ()),
    "zugriff": (Zugriff, ()),
    "einreichung": (Einreichung, ("angaben",)),
    "beleg": (Beleg, ()),
    "pruefauftrag": (Pruefauftrag, ()),
    "bewertung": (Bewertung, ()),
    "entscheidung": (Entscheidung, ()),
    "vorziehen": (Vorziehen, ()),
    "kapazitaet": (Kapazitaet, ()),
    "gespraech": (Gespraech, ("nachrichten",)),
    "gespraech_nachricht": (Nachricht, ()),
    "plan": (PlanVorschlag, ("anteile",)),
    "plan_anteil": (PlanAnteil, ()),
}
# Spalten, die kein Feld einer Datenklasse sind. Ein Anwaerter wird nie geloescht: Einordnen und Ablehnen
# setzen `stand` und `entschieden_am` (im Gedaechtnis verschwindet er aus der Liste der Wartenden).
ZUSAETZLICH: dict[str, tuple[str, ...]] = {
    "organisation": ("org", "schwelle"),
    "anwaerter": ("stand", "entschieden_am"),
    "einreichung": tuple(f.name for f in dataclasses.fields(Angaben)),
    "gespraech_nachricht": ("gespraech_id", "platz"),
    "plan_anteil": ("plan_id", "platz"),
    "lauf": ("org", "lauf", "tag", "zahl"),
}
# Kind-Tabelle ohne Organisation: Sie geht nur ueber die Kennung ihres Elterneintrags und verweist auf nichts
# sonst. Die Plan-Anteile nennen Abteilung und Mitglied und tragen darum die Organisation (Verweise ueber org).
KIND_TABELLEN = ("gespraech_nachricht",)
# Tabellen mit `platz`: je Elterneintrag ab 1 gezaehlt.
MIT_PLATZ = ("gespraech_nachricht", "plan_anteil")
# Wo die Reihenfolge des Einfuegens eine Liste ordnet (im Gedaechtnis: Reihenfolge des Anlegens).
MIT_FOLGE = ("abteilung", "mitglied", "anwaerter", "ziel", "projekt", "anteil", "arbeitspaket", "verlauf",
             "org_verlauf", "zugriff", "beleg", "pruefauftrag", "bewertung", "entscheidung", "vorziehen",
             "gespraech", "plan")
TABELLEN = tuple(dict.fromkeys(("organisation", *KLASSE, "lauf")))
# Nur anhaengen, fuer jede Rolle: aendern, loeschen und leeren gesperrt.
NUR_ANHAENGEN = ("verlauf", "org_verlauf", "zugriff", "entscheidung", "bewertung", "gespraech_nachricht")
# Alle anderen: loeschen und leeren gesperrt.
NIE_LOESCHEN = tuple(t for t in TABELLEN if t not in NUR_ANHAENGEN)
# Was die Rolle des Dienstes aendern darf: alles, was nicht nur angehaengt wird, ausser den Anteilen
# (ein Anteil aendert sich nach dem Anlegen nie).
AENDERBAR = tuple(t for t in NIE_LOESCHEN if t != "anteil")
VERBOTENE_WORTE = ("iban", "konto", "bic", "summe", "kosten", "preis", "tagessatz")
HEX_ID = "CHECK (id ~ '^[0-9a-f]{32}$')"


def rumpfe() -> dict[str, list[str]]:
    """Je Tabelle die Zeilen ihres CREATE TABLE, ohne Leerraum am Rand."""
    gefunden: dict[str, list[str]] = {}
    for name, rumpf in re.findall(r"CREATE TABLE portfolio\.(\w+) \((.*?)\n\);", OHNE_KOMMENTAR, flags=re.S):
        gefunden[name] = [z.strip() for z in rumpf.splitlines() if z.strip()]
    return gefunden


def tabellen() -> dict[str, tuple[str, ...]]:
    return {name: tuple(z.split()[0] for z in zeilen if z.split()[0] not in _KEIN_SPALTENNAME)
            for name, zeilen in rumpfe().items()}


def spalte(tabelle: str, name: str) -> str:
    """Die Zeile, die die Spalte anlegt."""
    treffer = [z for z in rumpfe()[tabelle] if z.split()[0] == name]
    assert len(treffer) == 1, (tabelle, name)
    return treffer[0]


def _flach() -> str:
    return " ".join(OHNE_KOMMENTAR.split())


def _ausdruck(name: str) -> str:
    """Der Ausdruck einer benannten Pruefung in einer Zeile, ohne Leerraum am Rand der Zeilen."""
    treffer = re.search(rf"ADD CONSTRAINT {name} CHECK \((.*?)\n\);", OHNE_KOMMENTAR, flags=re.S)
    assert treffer is not None, name
    return " ".join(z.strip() for z in treffer.group(1).splitlines() if z.strip())


def _liste(werte: tuple[str, ...]) -> str:
    return ", ".join(f"'{w}'" for w in werte)


def test_eine_transaktion():
    assert OHNE_KOMMENTAR.strip().startswith("BEGIN;") and OHNE_KOMMENTAR.strip().endswith("COMMIT;")
    assert "CREATE SCHEMA portfolio;" in OHNE_KOMMENTAR


def test_eine_tabelle_je_objektart_spalten_wie_die_felder():
    """Jede Objektart des Speichers hat ihre Tabelle; die Spalten heissen wie die Felder der Datenklasse."""
    gefunden = tabellen()
    assert set(gefunden) == set(TABELLEN)
    for name in TABELLEN:
        erwartet: set[str] = set(ZUSAETZLICH.get(name, ()))
        if name in KLASSE:
            klasse, anders = KLASSE[name]
            erwartet |= {f.name for f in dataclasses.fields(klasse)} - set(anders)
            if name not in KIND_TABELLEN:
                erwartet.add("org")
        if name in MIT_FOLGE:
            erwartet.add("folge")
        assert len(gefunden[name]) == len(set(gefunden[name])), name
        assert set(gefunden[name]) == erwartet, (name, set(gefunden[name]) ^ erwartet)


def test_kein_verbotenes_wort_in_tabellen_und_spalten():
    """Abnahme Stufe 3, Punkt 3, Teil B: kein Name nennt Geld oder Bankdaten."""
    for name, spalten in tabellen().items():
        for wort in (name, *spalten):
            assert not any(verboten in wort.lower() for verboten in VERBOTENE_WORTE), (name, wort)


def test_jede_tabelle_ausser_den_kindern_traegt_die_organisation():
    for name in TABELLEN:
        if name in KIND_TABELLEN:
            assert "org" not in tabellen()[name], name
        else:
            assert spalte(name, "org").startswith("org text NOT NULL"), name


def test_kinder_haengen_an_ihrem_elterneintrag():
    assert spalte("gespraech_nachricht", "gespraech_id") == (
        "gespraech_id text NOT NULL REFERENCES portfolio.gespraech (id),")
    assert not [z for z in rumpfe()["gespraech_nachricht"] if "REFERENCES" in z and not z.startswith("gespraech_id ")]
    assert spalte("plan_anteil", "plan_id") == "plan_id text NOT NULL,"
    for name in MIT_PLATZ:
        assert "PRIMARY KEY (" + name.split("_")[0] + "_id, platz)" in [z.rstrip(",") for z in rumpfe()[name]], name


def test_jeder_verweis_bleibt_in_der_organisation():
    """Ausser dem Verweis der Nachricht auf ihr Gespraech geht jeder Verweis ueber (org, Kennung) oder nur auf die
    Organisation; die Plan-Anteile verweisen so auf Plan, Abteilung und wer bestaetigt hat."""
    for name, zeilen in rumpfe().items():
        for zeile in zeilen:
            if "REFERENCES" not in zeile or zeile.startswith("gespraech_id ") and name == "gespraech_nachricht":
                continue
            assert (zeile.startswith("FOREIGN KEY (org, ") and zeile.rstrip(",").endswith(" (org, id)")
                    or zeile.startswith("org text NOT NULL REFERENCES portfolio.organisation (org)")), (name, zeile)
    for satz in ("FOREIGN KEY (org, plan_id) REFERENCES portfolio.plan (org, id)",
                 "FOREIGN KEY (org, abteilung_id) REFERENCES portfolio.abteilung (org, id)",
                 "FOREIGN KEY (org, bestaetigt_von_id) REFERENCES portfolio.mitglied (org, id)"):
        assert satz in [z.rstrip(",") for z in rumpfe()["plan_anteil"]], satz


def test_keine_kommazahl():
    assert not re.search(r"\b(numeric|decimal|real|double|float\w*|money)\b", OHNE_KOMMENTAR, flags=re.I)


def test_kennungen_32_zeichen_hex():
    for name, spalten in tabellen().items():
        if "id" in spalten:
            zeile = spalte(name, "id")
            assert zeile.startswith("id text "), name
            assert HEX_ID in zeile, name
            assert "DEFAULT replace(gen_random_uuid()::text, '-', '')" in zeile, name
    for name in ("verlauf", "org_verlauf"):
        assert "CHECK (urheber_id = '' OR urheber_id ~ '^[0-9a-f]{32}$')" in spalte(name, "urheber_id"), name
    for name in ("pruefauftrag", "bewertung"):
        assert "CHECK (angaben_stand ~ '^[0-9a-f]{64}$')" in spalte(name, "angaben_stand"), name


def test_zeitpunkte_und_tage():
    for name, spalten in tabellen().items():
        for feld in spalten:
            if feld.endswith("_am") or feld in ("zeit", "wartet_seit"):
                assert spalte(name, feld).startswith(f"{feld} timestamptz "), (name, feld)
    for name, feld in [("projekt", "termin"), ("einreichung", "wunschtermin"), ("lauf", "tag")]:
        assert spalte(name, feld).startswith(f"{feld} date "), (name, feld)


def test_vertrag_verweis_wie_vereinbart():
    assert modell.VERTRAG_VERWEIS_MAX == 300
    assert spalte("projekt", "vertrag_verweis") == (
        "vertrag_verweis text NOT NULL DEFAULT '' CHECK (length(vertrag_verweis) <= 300),")
    assert _ausdruck("projekt_ohne_vertrag_ohne_verweis") == "vertragsstand <> 'kein' OR vertrag_verweis = ''"
    # Nichts, das wie eine Kontonummer aussieht: dasselbe Muster wie im Kern, nach NFKC und ohne Leerraum.
    assert _ausdruck("projekt_verweis_ohne_bankdaten") == (
        "regexp_replace(normalize(vertrag_verweis, NFKC), '\\s', '', 'g') !~* "
        f"'{modell._WIE_BANKVERBINDUNG.pattern}'")


def test_grenzen_wie_im_kern():
    """Jede Grenze im Schema steht hier mit dem Wert aus dem Code; keine Grenze fehlt oder ist zu viel."""
    zwischen = {
        ("organisation", "schwelle"): (0, 100),
        ("arbeitspaket", "aufwand_pt"): (modell._AUFWAND_MIN, modell._AUFWAND_MAX),
        ("bewertung", "prozent"): (0, 100),
        ("entscheidung", "prozent"): (0, 100),
        ("entscheidung", "schwelle"): (0, 100),
        ("kapazitaet", "tage"): (0, speicher._TAGE_MAX),
        ("plan_anteil", "platz"): (1, modell.PLAN_ANTEILE_MAX),
    }
    laenge = {
        ("abteilung", "name"): (1, modell.ABTEILUNG_NAME_MAX),
        ("mitglied", "name"): (1, modell.MITGLIED_NAME_MAX),
        ("mitglied", "zugang_kennung"): (1, modell.ZUGANG_KENNUNG_MAX),
        ("anwaerter", "kennung"): (1, modell.ZUGANG_KENNUNG_MAX),
        ("anwaerter", "name"): (1, modell.MITGLIED_NAME_MAX),
        ("ziel", "text"): (1, modell.ZIEL_TEXT_MAX),
        ("projekt", "name"): (1, eingang._NAME_MAX),
        ("projekt", "auftraggeber"): (0, eingang._AUFTRAGGEBER_MAX),
        ("arbeitspaket", "titel"): (1, speicher._TITEL_MAX),
        ("einreichung", "name"): (1, eingang._NAME_MAX),
        ("einreichung", "auftraggeber"): (0, eingang._AUFTRAGGEBER_MAX),
        ("einreichung", "ziel"): (0, eingang._ZIEL_MAX),
        **{("einreichung", feld): (0, hoechstens) for feld, _, hoechstens in eingang._TEXTE if feld != "auftraggeber"},
        ("beleg", "beschreibung"): (1, eingang._BELEG_MAX),
        ("beleg", "verweis"): (1, eingang._BELEG_MAX),
        ("pruefauftrag", "grund"): (0, speicher._TEXT_MAX),
        ("entscheidung", "begruendung"): (0, speicher._TEXT_MAX),
        ("vorziehen", "grund"): (1, speicher._TEXT_MAX),
        ("vorziehen", "entfernt_grund"): (1, speicher._TEXT_MAX),
        ("gespraech_nachricht", "text"): (1, speicher._NACHRICHT_MAX),
        ("plan", "begruendung"): (0, modell.PLAN_BEGRUENDUNG_MAX),
        ("plan", "verworfen_grund"): (0, speicher._TEXT_MAX),
    }
    listen = {
        ("einreichung", "aufwaende"): (0, eingang._AUFWAENDE_MAX),
        ("plan_anteil", "pakete"): (1, modell.PLAN_PAKETE_MAX),
    }
    for (tabelle, feld), (unten, oben) in zwischen.items():
        zeile = spalte(tabelle, feld)
        assert zeile.startswith(f"{feld} integer ") and f"CHECK ({feld} BETWEEN {unten} AND {oben})" in zeile, (
            tabelle, feld)
    for (tabelle, feld), (unten, oben) in laenge.items():
        assert f"CHECK (char_length({feld}) BETWEEN {unten} AND {oben})" in spalte(tabelle, feld), (tabelle, feld)
    for (tabelle, feld), (unten, oben) in listen.items():
        assert (f"CHECK (CASE WHEN jsonb_typeof({feld}) = 'array' THEN jsonb_array_length({feld}) BETWEEN {unten}"
                f" AND {oben} ELSE false END)") in spalte(tabelle, feld), (tabelle, feld)
    assert len(re.findall(r"\bBETWEEN\b", OHNE_KOMMENTAR)) == len(zwischen) + len(laenge) + len(listen)
    assert spalte("organisation", "schwelle").startswith(f"schwelle integer NOT NULL DEFAULT {bewertung.SCHWELLE_VORGABE} ")


def test_tagesgrenze_je_lauf_wie_im_kern():
    faelle = " ".join(f"WHEN '{name}' THEN {grenze}" for name, grenze in lauf.GRENZE.items())
    assert f"CHECK (zahl >= 1 AND zahl <= CASE lauf {faelle} END)," in rumpfe()["lauf"]
    assert spalte("lauf", "zahl") == "zahl integer NOT NULL,"
    assert tuple(lauf.GRENZE) == get_args(Lauf)


def test_monate_wie_im_kern():
    muster = modell._MONAT.pattern
    for tabelle, feld in [("anteil", "start_monat"), ("anteil", "end_monat"), ("plan_anteil", "start_monat"),
                          ("plan_anteil", "end_monat"), ("kapazitaet", "monat")]:
        assert f"CHECK ({feld} ~ '{muster}')" in spalte(tabelle, feld), (tabelle, feld)
    for tabelle in ("anteil", "plan_anteil"):
        assert 'CHECK (end_monat COLLATE "C" >= start_monat COLLATE "C"),' in rumpfe()[tabelle], tabelle


def test_listen_wie_im_kern():
    listen = {
        ("mitglied", "stufe"): get_args(Stufe),
        ("anwaerter", "stand"): ("wartet", "eingeordnet", "abgelehnt"),
        ("projekt", "stand"): get_args(ProjektStand),
        ("projekt", "art"): get_args(Art),
        ("projekt", "vertragsstand"): get_args(Vertragsstand),
        ("arbeitspaket", "stand"): get_args(PaketStand),
        ("einreichung", "art"): get_args(Art),
        ("beleg", "zu"): get_args(Sicht),
        ("pruefauftrag", "anlass"): get_args(Anlass),
        ("pruefauftrag", "stand"): get_args(AuftragsStand),
        ("bewertung", "anlass"): get_args(Anlass),
        ("bewertung", "empfehlung"): get_args(Empfehlung),
        ("entscheidung", "art"): get_args(EntscheidungsArt),
        ("gespraech", "stand"): get_args(GespraechsStand),
        ("gespraech_nachricht", "rolle"): get_args(Rolle),
        ("plan", "stand"): get_args(PlanStand),
        ("lauf", "lauf"): get_args(Lauf),
    }
    for (tabelle, feld), werte in listen.items():
        assert f"CHECK ({feld} IN ({_liste(werte)}))" in spalte(tabelle, feld), (tabelle, feld)


def test_hoechstens_ein_offenes_je_projekt():
    """Was der Kern unter dem Schloss haelt, haelt die Datenbank zusaetzlich mit einem Index."""
    flach = _flach()
    for satz in (
        "CREATE UNIQUE INDEX anwaerter_wartet_einmal ON portfolio.anwaerter (org, kennung) WHERE stand = 'wartet';",
        "CREATE UNIQUE INDEX pruefauftrag_offen_einmal ON portfolio.pruefauftrag (org, projekt_id) WHERE stand = 'offen';",
        "CREATE UNIQUE INDEX vorziehen_aktiv_einmal ON portfolio.vorziehen (org, projekt_id) WHERE entfernt_am IS NULL;",
        "CREATE UNIQUE INDEX plan_offen_einmal ON portfolio.plan (org, projekt_id) WHERE stand IN ('entsteht', 'offen');",
    ):
        assert satz in flach, satz


def test_keine_rechte_fuer_die_daten_schnittstelle():
    """`anon`, `authenticated` und `PUBLIC` stehen nur in REVOKE; die Supabase-Rollen nur in einem
    Block, der sie erst nennt, wenn es sie gibt (ein reines Postgres kennt sie nicht)."""
    geschuetzt: str | None = None
    for zeile in (z.strip() for z in OHNE_KOMMENTAR.splitlines()):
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
        for was in ("SCHEMA portfolio", "ALL TABLES IN SCHEMA portfolio", "ALL SEQUENCES IN SCHEMA portfolio",
                    "ALL FUNCTIONS IN SCHEMA portfolio"):
            assert f"REVOKE ALL ON {was} FROM {rolle};" in OHNE_KOMMENTAR, (rolle, was)
    assert "PGRST" not in SQL


def test_kein_passwort_und_rolle_ohne_anmeldung():
    assert not re.search(r"password", SQL, flags=re.I)
    assert "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'portfolio_dienst') THEN" in OHNE_KOMMENTAR
    assert "CREATE ROLE portfolio_dienst NOLOGIN;" in OHNE_KOMMENTAR


def test_rechte_der_rolle_genau_so():
    """Lesen und Anhaengen ueberall, Aendern nur, wo der Kern aendert, Loeschen nirgends."""
    rechte = [z.strip() for z in OHNE_KOMMENTAR.splitlines() if z.strip().startswith("GRANT")]
    assert rechte[:2] == [
        "GRANT USAGE ON SCHEMA portfolio TO portfolio_dienst;",
        "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA portfolio TO portfolio_dienst;",
    ]
    assert rechte[2:] == [f"GRANT UPDATE ON portfolio.{t} TO portfolio_dienst;" for t in AENDERBAR]
    assert "DEFAULT PRIVILEGES" not in OHNE_KOMMENTAR
    assert not re.search(r"GRANT (ALL\b|[^;]*\b(DELETE|TRUNCATE)\b)", OHNE_KOMMENTAR)


def test_rueckweg_genau():
    befehle = [z.strip() for z in ZURUECK.splitlines() if z.strip() and not z.lstrip().startswith("--")]
    assert befehle == ["BEGIN;", "DROP SCHEMA portfolio CASCADE;", "DROP ROLE IF EXISTS portfolio_dienst;",
                       "COMMIT;"]


def test_zeilenenden_fest_auf_lf():
    regeln = (DIENST / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "*.sql text eol=lf" in [" ".join(z.split()) for z in regeln]
    for datei in (DIENST / "db").rglob("*.sql"):
        assert b"\r" not in datei.read_bytes(), datei


def test_nur_anhaengen_und_nie_loeschen():
    """Fuer jede Rolle gesperrt (Trigger): Verlauf, Verlauf der Organisation, Zugriffe, Entscheidungen,
    Bewertungen und Nachrichten der Gespraeche werden nur angehaengt; alle anderen Tabellen verlieren
    nie eine Zeile. Leeren ist ueberall gesperrt. Siehe test_db_sperren.py."""
    flach = _flach()
    assert len(re.findall(r"CREATE TRIGGER nur_anhaengen ", flach)) == len(NUR_ANHAENGEN)
    assert len(re.findall(r"CREATE TRIGGER nie_loeschen ", flach)) == len(NIE_LOESCHEN)
    assert len(re.findall(r"CREATE TRIGGER nie_leeren ", flach)) == len(TABELLEN)
    for name in NUR_ANHAENGEN:
        assert (f"CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio.{name}"
                " FOR EACH ROW EXECUTE FUNCTION portfolio.unveraenderlich();") in flach, name
        assert (f"CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.{name}"
                " FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unveraenderlich();") in flach, name
    for name in NIE_LOESCHEN:
        assert (f"CREATE TRIGGER nie_loeschen BEFORE DELETE ON portfolio.{name}"
                " FOR EACH ROW EXECUTE FUNCTION portfolio.unloeschbar();") in flach, name
        assert (f"CREATE TRIGGER nie_leeren BEFORE TRUNCATE ON portfolio.{name}"
                " FOR EACH STATEMENT EXECUTE FUNCTION portfolio.unloeschbar();") in flach, name


def test_anwaerter_nur_wartend_aenderbar():
    """Im Gedaechtnis verschwindet ein Anwaerter beim Einordnen und Ablehnen; hier bleibt er mit Stand."""
    flach = _flach()
    assert ("CREATE TRIGGER nur_wartend_aendern BEFORE INSERT OR UPDATE ON portfolio.anwaerter"
            " FOR EACH ROW EXECUTE FUNCTION portfolio.anwaerter_sperre();") in flach
    assert "CHECK ((entschieden_am IS NULL) = (stand = 'wartet'))" in [z.rstrip(",") for z in rumpfe()["anwaerter"]]


# --- Die SQL-Texte von PgSpeicher ----------------------------------------------------------

PG_QUELLE = Path(pg_speicher.__file__).read_text(encoding="utf-8")
_SQL_WORTE = {
    "select", "from", "where", "and", "order", "by", "desc", "limit", "insert", "into", "values", "update", "set",
    "in", "on", "conflict", "do", "nothing", "for", "transaction", "isolation", "level", "read", "committed",
    "portfolio", "s", "is", "null", "max", "as", "group", "join", "excluded", "share",
}
# Wer schreibt, waehlt zuerst READ COMMITTED und sperrt dann die Zeile der Organisation.
ISOLATION = "set transaction isolation level read committed"
SPERRE_ORGANISATION = "select schwelle from portfolio.organisation where org = %s for update"


def sql_saetze() -> list[str]:
    """Alle SQL-Texte in pg_speicher.py; nebeneinander stehende Zeichenketten sind schon eins."""
    return [k.value for k in ast.walk(ast.parse(PG_QUELLE)) if isinstance(k, ast.Constant)
            and isinstance(k.value, str) and re.match(r"(select|insert|update|delete|set) ", k.value)]


def test_spalten_von_pg_speicher_wie_in_der_sql_datei():
    assert tabellen() == pg_speicher.SPALTEN


def test_sql_nennt_nur_bekannte_tabellen_und_spalten():
    saetze = sql_saetze()
    assert len(saetze) >= 60
    spalten = pg_speicher.SPALTEN
    bekannt = _SQL_WORTE | set(spalten) | {s for namen in spalten.values() for s in namen}
    for satz in saetze:
        ohne_text = re.sub(r"'[^']*'", "", satz)
        assert set(re.findall(r"portfolio\.(\w+)", ohne_text)) <= set(spalten), satz
        for wort in re.findall(r"[a-z_][a-z_0-9]*", ohne_text):
            assert wort in bekannt, (wort, satz)
        assert not re.match(r"delete ", satz), satz      # geloescht wird nie


def test_jede_anweisung_nennt_die_organisation():
    """Ausnahme ist nur die Wahl der Isolation: Jede Anweisung, auch auf die Plan-Anteile, nennt `org`."""
    ohne = [s for s in sql_saetze() if not re.search(r"\borg\b", s)]
    assert ohne == [ISOLATION]


def test_schreiben_sperrt_zuerst_die_organisation():
    """Was der Speicher im Gedaechtnis unter seinem Schloss tut, ist hier eine Transaktion: erst READ
    COMMITTED, dann die Sperre der Organisation (FOR UPDATE), erst danach wird gelesen und geschrieben."""
    quelle = textwrap.dedent(inspect.getsource(pg_speicher.PgSpeicher._schreiben))
    saetze = [k.value for k in sorted((k for k in ast.walk(ast.parse(quelle)) if isinstance(k, ast.Constant)
                                       and isinstance(k.value, str) and re.match(r"(select|insert|set) ", k.value)),
                                      key=lambda k: (k.lineno, k.col_offset))]
    assert saetze[0] == ISOLATION and saetze[-1] == SPERRE_ORGANISATION
    assert saetze[1:-1] == ["insert into portfolio.organisation (org, schwelle) values (%s, %s)"
                            " on conflict (org) do nothing"]


def test_kein_f_string_und_kein_zusammengesetzter_text():
    baum = ast.parse(PG_QUELLE)
    for knoten in ast.walk(baum):
        assert not isinstance(knoten, ast.JoinedStr), ast.unparse(knoten)
        if isinstance(knoten, ast.BinOp) and isinstance(knoten.op, (ast.Add, ast.Mod)):
            seiten = (knoten.left, knoten.right)
            assert not any(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in seiten), ast.unparse(knoten)
        if isinstance(knoten, ast.Attribute):
            assert knoten.attr not in ("format", "join"), ast.unparse(knoten)


def test_beide_speicher_haben_dieselben_methoden():
    """Dieselben oeffentlichen Methoden mit denselben Parametern: das Protokoll und die zum Befuellen."""
    def methoden(klasse: type) -> dict[str, list[str]]:
        return {n: list(inspect.signature(f).parameters)
                for n, f in inspect.getmembers(klasse, inspect.isfunction) if not n.startswith("_")}

    im_gedaechtnis = methoden(speicher.SpeicherImGedaechtnis)
    protokoll = methoden(speicher.Speicher)
    assert {n: im_gedaechtnis[n] for n in protokoll} == protokoll
    assert methoden(pg_speicher.PgSpeicher) == im_gedaechtnis

"""Ausroll-Liste Welle 1b (docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md) und der Abgleich der Marken
(spaces/marketing/db/pruefen_marken_abgleich.sql).

Statisch: laeuft immer, ohne Datenbank. Die Liste nennt 114, verify_114, den Rueckweg, den Abgleich und
VIBEMIND_ZUGANG_UEBER; das SQL liest nur.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann laeuft der Abgleich gegen einen
Wegwerf-Postgres (zugang 001 + 002, Unterbau von Marketing aus test_migration_110). Nie gegen eine echte Datenbank.
Nur erfundene Marken (acme, markeb).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

WURZEL = Path(__file__).resolve().parents[3]
LISTE = WURZEL / "docs" / "operations" / "2026-12-15-orga-marken-welle-1b-ausrollen.md"
DB = WURZEL / "spaces" / "marketing" / "db"
ABGLEICH = DB / "pruefen_marken_abgleich.sql"
ZUGANG_DB = WURZEL / "spaces" / "zugang" / "db"
UNTERBAU = WURZEL / "spaces" / "marketing" / "tests" / "hilfen" / "unterbau_110.sql"


def _liste() -> str:
    return LISTE.read_text(encoding="utf-8")


def _sql() -> str:
    return ABGLEICH.read_text(encoding="utf-8")


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


# --- Ausroll-Liste ----------------------------------------------------------------------------------------------------

def test_liste_nennt_migration_verify_rueckweg_abgleich_und_ueber():
    t = _liste()
    for teil in ("114_marke_kennung.sql", "verify_114", "rueckweg/114_marke_kennung_zurueck.sql",
                 "pruefen_marken_abgleich.sql", "VIBEMIND_ZUGANG_UEBER"):
        assert teil in t, teil


def test_liste_setzt_welle_0_und_1a_voraus():
    t = _liste()
    assert "2026-12-14-orga-marken-welle-0-ausrollen.md" in t
    assert "2026-12-14-orga-marken-welle-1a-ausrollen.md" in t


def test_liste_probt_114_mit_rollback_vor_dem_einspielen():
    t = _liste()
    probe = t.index("## Schritt 1")
    einspielen = t.index("## Schritt 2")
    abschnitt = t[probe:einspielen]
    assert "verify_114" in abschnitt and "ROLLBACK" in abschnitt and "114_marke_kennung.sql" in abschnitt


def test_liste_nennt_rote_alte_verifies():
    t = _liste()
    assert "verify_086" in t and "verify_091" in t
    # die erste Meldung, mit der verify_086 nach 114 abbricht
    assert "muellersoehnegmbh" in t


def test_liste_jeder_schritt_braucht_ein_ja():
    t = _liste()
    schritte = re.split(r"^## Schritt \d+", t, flags=re.MULTILINE)[1:]
    assert len(schritte) == 6
    for nr, s in enumerate(schritte, start=1):
        rumpf = s.split("\n## ", 1)[0]
        assert "eigene" in rumpf and "Ja" in rumpf, f"Schritt {nr} ohne Ja des Betreibers"
        assert "Rückweg" in rumpf, f"Schritt {nr} ohne Rückweg"


def test_liste_bekannte_grenzen():
    t = _liste()
    grenzen = t[t.index("## Bekannte Grenzen"):]
    for teil in ("`mandant`", "Telegram", "Arbeiter", "WERKBANK_ERKLAER_MARKEN", "Laura", "video_werke",
                 "Cookie", "`scharf`", "geteilt", "ABGESCHALTET", "EINRICHTUNG_FEHLT", "letzte", "15 Minuten"):
        assert teil in grenzen, teil


def test_liste_ohne_echte_adressen():
    t = _liste()
    for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", t):
        assert ip == "127.0.0.1", ip
    assert not re.search(r"\b[\w.-]+\.(?:ts\.net|de|com|io)\b", t), "echte Adresse in der Liste"


# --- Abgleich ---------------------------------------------------------------------------------------------------------

def test_abgleich_liest_nur():
    code = _ohne_kommentare(_sql())
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|ALTER|DROP|CREATE)\b", code, flags=re.IGNORECASE)
    assert not re.search(r"\b(COMMIT|TRUNCATE|GRANT|REVOKE|COPY)\b", code, flags=re.IGNORECASE)
    assert re.search(r"^BEGIN TRANSACTION READ ONLY;$", code, flags=re.MULTILINE)
    assert re.search(r"^ROLLBACK;$", code, flags=re.MULTILINE)


def test_abgleich_nennt_beide_seiten_und_die_regel():
    code = _ohne_kommentare(_sql())
    for teil in ("marketing.mandanten", "zugang.organisation", "art = 'marke'", "'^[a-z][a-z0-9]{1,30}$'",
                 "'ohne_organisation'", "'ohne_marketing'", "'kennung_ungueltig'"):
        assert teil in code, teil


# --- Wegwerf-Postgres -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg1b") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        p.ausfuehren("CREATE ROLE anon NOLOGIN;\nCREATE ROLE authenticated NOLOGIN;\n")
        for datei in (ZUGANG_DB / "001_zugang.sql", ZUGANG_DB / "002_ueber_marke.sql", UNTERBAU):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


def _zeilen(ausgabe: str) -> list[tuple[str, ...]]:
    """Datenzeilen der Tabellenausgabe von psql (ohne Kopf und Trennlinie)."""
    zeilen = [z for z in ausgabe.splitlines() if "|" in z]
    return [tuple(f.strip() for f in z.split("|")) for z in zeilen[1:]]


def test_abgleich_findet_jede_abweichung(pg):
    daten = (
        "BEGIN;\n"
        "INSERT INTO zugang.organisation (kurzname, name, art) VALUES "
        "('plattform', 'Plattform', 'ueber'), ('vibemind', 'VibeMind', 'marke'), ('acme', 'Acme', 'marke');\n"
        "INSERT INTO marketing.mandanten (id, name, aktiv, einrichtung) VALUES "
        "('vibemind', 'VibeMind', true, NULL), ('markeb', 'Marke B', true, NULL), "
        "('marke_c', 'Marke C', false, 'abgebrochen');\n"
        "COMMIT;\n"
    )
    pg.ausfuehren(daten)
    try:
        aus = pg.ausfuehren(_sql())
        # die uebergeordnete Organisation ohne Zeile in Marketing ist keine Abweichung
        assert _zeilen(aus) == [
            ("kennung_ungueltig", "marke_c", "Marke C", "f", "abgebrochen"),
            ("ohne_marketing", "acme", "Acme", "", ""),
            ("ohne_organisation", "markeb", "Marke B", "t", ""),
        ]
    finally:
        pg.ausfuehren("BEGIN;\nDELETE FROM marketing.mandanten;\nDELETE FROM zugang.organisation;\nCOMMIT;\n")


def test_abgleich_uebergeordnete_ist_keine_marke(pg):
    """Traegt eine Zeile in Marketing den Kurznamen der uebergeordneten Organisation, fehlt ihr die Organisation."""
    pg.ausfuehren("BEGIN;\nINSERT INTO zugang.organisation (kurzname, name, art) VALUES ('plattform', 'Plattform', "
                  "'ueber');\nINSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('plattform', 'Plattform', "
                  "true);\nCOMMIT;\n")
    try:
        assert _zeilen(pg.ausfuehren(_sql())) == [("ohne_organisation", "plattform", "Plattform", "t", "")]
    finally:
        pg.ausfuehren("BEGIN;\nDELETE FROM marketing.mandanten;\nDELETE FROM zugang.organisation;\nCOMMIT;\n")


def test_abgleich_ohne_abweichung_keine_zeile(pg):
    pg.ausfuehren("BEGIN;\nINSERT INTO zugang.organisation (kurzname, name, art) VALUES ('vibemind', 'VibeMind', "
                  "'marke');\nINSERT INTO marketing.mandanten (id, name, aktiv) VALUES ('vibemind', 'VibeMind', "
                  "true);\nCOMMIT;\n")
    try:
        aus = pg.ausfuehren(_sql())
        assert _zeilen(aus) == []
        assert "(0 rows)" in aus or "(0 Zeilen)" in aus
    finally:
        pg.ausfuehren("BEGIN;\nDELETE FROM marketing.mandanten;\nDELETE FROM zugang.organisation;\nCOMMIT;\n")


def test_abgleich_schreibt_nie(pg):
    """READ ONLY: ein Schreibversuch in derselben Transaktion scheitert (Beleg, dass die Klammer wirkt)."""
    rumpf = _sql().replace("ROLLBACK;", "INSERT INTO marketing.mandanten (id, name) VALUES ('probe1b', 'P');\n"
                                        "ROLLBACK;")
    with pytest.raises(RuntimeError, match="read-only transaction"):
        pg.ausfuehren(rumpf)


# --- Korrekturrunde 1 -------------------------------------------------------------------------------------------------

def _schritt(t: str, nr: int) -> str:
    start = t.index(f"## Schritt {nr}")
    ende = t.find("\n## ", start + 1)
    return t[start:ende if ende != -1 else len(t)]


def test_neustart_am_pc_nie_ueber_den_port():
    """Get-NetTCPConnection -State Listen liefert auf dem PC nichts (marketing-dienste-starten.ps1, Test-Port)."""
    s4 = _schritt(_liste(), 4)
    assert "Stop-Process -Id (Get-NetTCPConnection" not in s4
    assert "Win32_Process" in s4 and "spaces\\.marketing\\.api\\.server" in s4
    assert "Start-ScheduledTask -TaskName 'VibeMind Marketing (Waechter)'" in s4


def test_schritt_4_prueft_was_nur_der_neue_stand_besteht():
    s4 = _schritt(_liste(), 4)
    assert s4.count("`markeb 403`") >= 2          # PC und VM
    assert "Kurznamen der Marken beim Start nicht prüfbar" in s4
    assert "marketing_api.err.log" in s4


def test_voice_und_pins_erst_in_schritt_6():
    t = _liste()
    assert "voice (`<voice-commit>`)" in _schritt(t, 6)
    s2 = _schritt(t, 2)
    assert "nur vibemind-os `master` pushen" in s2
    assert "erst voice" not in s2


def test_unausgelieferte_arbeit_heisst_anhalten():
    assert "anhalten und den Betreiber fragen" in _schritt(_liste(), 4)


def test_ablage_auf_dem_mini_pc_wird_aufgeraeumt():
    t = _liste()
    assert "rm -r ~/marketing-1b" in _schritt(t, 2)
    assert "hinterlässt nichts" not in _schritt(t, 1).split("**Rückweg:**", 1)[1].split("\n\n", 1)[0]


# --- Abschlussprüfung --------------------------------------------------------------------------------------------------

def _flach(s: str) -> str:
    """Ohne Zeilenumbrueche und doppelte Leerzeichen: Saetze bleiben findbar, wie immer die Liste umbricht."""
    return " ".join(s.split())


def test_neustart_am_pc_beendet_starter_und_kind():
    """.venv\\Scripts\\python.exe ist ein Starter: die Kommandozeile steht zweimal (Starter und Python als Kind)."""
    s4 = _flach(_schritt(_liste(), 4))
    assert "Erwartung: genau eine Zeile" not in s4
    assert "Stop-Process -Id <ProcessId>" not in s4
    assert "$_.ParentProcessId -notin $p.ProcessId" in s4
    assert "Erwartung: genau zwei Zeilen und genau eine `Wurzel`" in s4
    beenden = s4.index("`taskkill /T /F /PID <ProcessId der Wurzel>`")
    leer = s4.index("Danach dieselbe Abfrage: keine Zeile mehr", beenden)
    assert leer < s4.index("Start-ScheduledTask -TaskName 'VibeMind Marketing (Waechter)'")
    assert "zwei Zeilen, eine `Wurzel` und ihr Kind, beide mit neuer `ProcessId`" in s4


def test_rueckweg_nennt_was_schritt_1_auf_dem_mini_pc_laesst():
    t = _flach(_liste())
    kopf = t[:t.index("## Schritt 1")]
    assert "Schritt 1, 3 und 5 hinterlassen nichts" not in kopf
    assert "Schritt 3 und 5 hinterlassen nichts" in kopf
    assert "`~/marketing-1b`" in kopf and "`vor-114.sql`" in kopf


def test_fehlende_einlass_funktion_import_oder_je_anfrage():
    s4 = _flach(_schritt(_liste(), 4))
    assert "Fehlt eines, startet die `marketing-api` nicht" not in s4
    assert "Fehlt `marke_kurzname_ok`, startet die `marketing-api` nicht (Fehler beim Import" in s4
    assert "Fehlt `organisation_der_anfrage`, startet sie zwar" in s4


def test_grenzen_nennen_kennung_ueber_den_pult_schluessel():
    t = _liste()
    grenzen = _flach(t[t.index("## Bekannte Grenzen"):])
    assert '`POST /api/pult/marke/chat` beachtet jetzt `kontext["kennung"]`' in grenzen
    assert "Pult-Schlüssel" in grenzen

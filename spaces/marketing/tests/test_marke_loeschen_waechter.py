"""Waechter: Marke loeschen (marketing.pult_mandant_loeschen) raeumt jede Tabelle mit Firmenbezug.

Die Funktion loescht im replica-Modus; dort greift kein Fremdschluessel und keine Kaskade. Jede Tabelle, die an
einer Marke haengt, muss sie darum selbst loeschen. Zweimal kamen neue Tabellen dazu, ohne dass die Funktion
nachzog (095 Kampagnen, 099/102 Video-Werkbank). Dieser Test liest nur die Migrationen (db/<Nummer>_*.sql, keine
verify_*.sql), keine Datenbank. Er wird nicht gelockert: eine neue Ausnahme braucht einen belegten Grund in AUSNAHMEN.

Firmenbezug hat eine Tabelle des Schemas marketing, die
  * direkt an der Marke haengt: eine Spalte mit REFERENCES marketing.mandanten (CREATE TABLE, ALTER TABLE ... ADD
    COLUMN, ADD CONSTRAINT ... FOREIGN KEY) oder eine Spalte namens mandant ohne Fremdschluessel (so steht es in
    099 bei video_werke), oder
  * mittelbar: eine Spalte mit REFERENCES marketing.<tabelle>, wobei <tabelle> Firmenbezug hat (Huelle).
Tabellen, die eine spaetere Migration mit DROP TABLE entfernt, zaehlen nicht.
Nicht sehen kann der Leser: ALTER TABLE ... RENAME TO, Verweise, die in DO-Bloecken oder per dynamischem SQL
entstehen, Kind-Tabellen, die ohne Fremdschluessel an einer Tabelle mit Firmenbezug haengen, und Firmen-Spalten,
die nicht mandant heissen.
"""
import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"

# {tabelle: grund}. Nur fuer Tabellen, die nachweislich bleiben sollen oder anders geraeumt werden; der Grund
# belegt das aus dem Kommentar der Migration. mandanten selbst braucht keinen Eintrag (wird am Ende geloescht).
AUSNAHMEN: dict[str, str] = {
    # 120, Kopf "Marke loeschen": kein Eintrag in pult_mandant_loeschen, damit 120 keine vorhandene Funktion ersetzt.
    # Live belegt in test_migration_120.py (test_marke_loeschen_nimmt_motive_mit und der Gegentest ohne Trigger).
    "video_motive": "Ein eigener Trigger an video_werke (video_werke_motive_mit, ENABLE ALWAYS) loescht die "
                    "Bildauftraege mit dem Werk, auch im replica-Modus von pult_mandant_loeschen.",
}

# Zeichenketten, Dollar-Rumpf (Funktionen, DO-Bloecke) und Kommentare; leftmost-first, darum zuerst die Zeichenkette.
_UNSICHTBAR = re.compile(r"'(?:[^']|'')*'|\$(\w*)\$.*?\$\1\$|--[^\n]*|/\*.*?\*/", re.DOTALL)
_KOPF_CREATE = re.compile(r"\s*CREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?marketing\.(\w+)", re.I)
_KOPF_ALTER = re.compile(r"\s*ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?marketing\.(\w+)", re.I)
_KOPF_DROP = re.compile(r"\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(.*)", re.I | re.DOTALL)
_VERWEIS = re.compile(r"REFERENCES\s+marketing\.(\w+)", re.I)
_MANDANT_CREATE = re.compile(r"[(,]\s*mandant\s+\w", re.I)
_MANDANT_ALTER = re.compile(r"ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?mandant\s+\w", re.I)
_FUNKTION_KOPF = re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+marketing\.pult_mandant_loeschen\s*\(", re.I)


def _migrationen() -> list[Path]:
    dateien = [p for p in DB.glob("*.sql") if re.match(r"\d+_", p.name)]
    return sorted(dateien, key=lambda p: (int(p.name.split("_", 1)[0]), p.name))


def _ausblenden(text: str) -> str:
    """Zeichenketten, Dollar-Rumpfe und Kommentare durch Leerzeichen ersetzen; Zeilen und Stellen bleiben gleich."""
    return _UNSICHTBAR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def lesen(dateien: list[tuple[str, str]]) -> dict[str, dict]:
    """[(name, sql)] in Reihenfolge -> {tabelle: {ziele, direkt, stelle}} fuer alle noch lebenden Tabellen."""
    tabellen: dict[str, dict] = {}
    for name, sql in dateien:
        sauber = _ausblenden(sql)
        for m in re.finditer(r"[^;]+", sauber):
            anweisung = m.group(0)
            zeile = sauber.count("\n", 0, m.start() + len(anweisung) - len(anweisung.lstrip())) + 1
            drop = _KOPF_DROP.match(anweisung)
            if drop:
                for weg in re.findall(r"marketing\.(\w+)", drop.group(1)):
                    tabellen.pop(weg, None)
                continue
            kopf = _KOPF_CREATE.match(anweisung)
            mandant = _MANDANT_CREATE
            if not kopf:
                kopf, mandant = _KOPF_ALTER.match(anweisung), _MANDANT_ALTER
            if not kopf:
                continue
            t = tabellen.setdefault(kopf.group(1), {"ziele": set(), "direkt": False, "stelle": f"{name}:{zeile}"})
            ziele = set(_VERWEIS.findall(anweisung))
            t["ziele"] |= ziele
            if "mandanten" in ziele or mandant.search(anweisung):
                if not t["direkt"]:
                    t["stelle"] = f"{name}:{zeile}"
                t["direkt"] = True
    return tabellen


def firmenbezug(tabellen: dict[str, dict]) -> dict[str, str]:
    """Huelle: {tabelle: stelle} aller Tabellen mit direktem oder mittelbarem Firmenbezug (ohne mandanten)."""
    treffer = {n for n, t in tabellen.items() if t["direkt"]}
    while True:
        neu = {n for n, t in tabellen.items() if n not in treffer and t["ziele"] & (treffer | {"mandanten"})}
        if not neu:
            break
        treffer |= neu
    treffer.discard("mandanten")
    return {n: tabellen[n]["stelle"] for n in sorted(treffer)}


def tabellen_mit_firmenbezug() -> dict[str, str]:
    return firmenbezug(lesen([(p.name, p.read_text(encoding="utf-8")) for p in _migrationen()]))


def loesch_rumpf(text: str) -> str | None:
    """Rumpf der letzten Definition von pult_mandant_loeschen in einer Datei (bis zum schliessenden $tag$), sonst None.
    Gesucht wird im Text ohne Kommentare und Zeichenketten; eine blosse Erwaehnung im Kommentar zaehlt nicht."""
    koepfe = list(_FUNKTION_KOPF.finditer(_ausblenden(text)))
    if not koepfe:
        return None
    for m in _UNSICHTBAR.finditer(text, koepfe[-1].end()):
        if m.group(0).startswith("$"):
            tag = "$" + (m.group(1) or "") + "$"
            return m.group(0)[len(tag):-len(tag)]
    return None


def hoechste_loesch_migration(dateien: list[tuple[str, str]] | None = None) -> tuple[str, str]:
    """(Dateiname, Rumpf) der hoechsten Migration, die pult_mandant_loeschen (neu) definiert."""
    if dateien is None:
        dateien = [(p.name, p.read_text(encoding="utf-8")) for p in _migrationen()]
    treffer = [(name, rumpf) for name, text in dateien if (rumpf := loesch_rumpf(text)) is not None]
    assert treffer, "keine Migration definiert pult_mandant_loeschen"
    return treffer[-1]


def _geloescht(rumpf: str) -> set[str]:
    return set(re.findall(r"DELETE\s+FROM\s+marketing\.(\w+)", _ausblenden(rumpf), flags=re.I))


# --- Leser ---------------------------------------------------------------------------------------------------------

def test_hoechste_loesch_migration_wird_gefunden_und_gelesen():
    datei, rumpf = hoechste_loesch_migration()
    nummern = [int(p.name.split("_", 1)[0]) for p in _migrationen()
               if loesch_rumpf(p.read_text(encoding="utf-8")) is not None]
    assert nummern[:2] == [94, 95]
    assert int(datei.split("_", 1)[0]) == max(nummern) >= 104
    assert "DELETE FROM marketing.mandanten WHERE id = p_mandant" in rumpf
    assert rumpf.rstrip().endswith("END")      # bis zum schliessenden $$, nicht weiter
    assert "COMMIT" not in rumpf


def test_hoechste_loesch_migration_zaehlt_keine_kommentare_und_kennt_jede_schreibweise():
    echt = "CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(p text) RETURNS jsonb AS $$ alt $$;"
    nur_kommentar = "-- spaeter: CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(p text) $$ x $$\nSELECT 1;"
    klein = "create function  marketing.pult_mandant_loeschen (p text) returns jsonb\nas $f$ neu $f$;"
    assert hoechste_loesch_migration([("901_a.sql", echt), ("902_b.sql", nur_kommentar)]) == ("901_a.sql", " alt ")
    assert hoechste_loesch_migration([("901_a.sql", echt), ("903_c.sql", klein)]) == ("903_c.sql", " neu ")


def test_leser_sieht_add_ohne_column():
    sql = "ALTER TABLE marketing.gamma ADD mandant text;\nCREATE TABLE marketing.gamma_teil (g uuid REFERENCES marketing.gamma(id));"
    assert set(firmenbezug(lesen([("904_d.sql", sql)]))) == {"gamma", "gamma_teil"}


def test_leser_findet_direkt_mittelbar_und_alter_table():
    sql = """
    CREATE TABLE IF NOT EXISTS marketing.mandanten (id text PRIMARY KEY);
    -- CREATE TABLE marketing.kommentar (m text REFERENCES marketing.mandanten(id));
    CREATE TABLE IF NOT EXISTS marketing.alpha (
        id uuid PRIMARY KEY, mandant text NOT NULL REFERENCES marketing.mandanten(id),
        notiz text DEFAULT 'a; REFERENCES marketing.mandanten'
    );
    CREATE TABLE marketing.alpha_teil (id uuid, alpha uuid REFERENCES marketing.alpha(id));
    CREATE TABLE marketing.fremd (id uuid PRIMARY KEY, notiz text);
    CREATE OR REPLACE FUNCTION marketing.f() RETURNS void LANGUAGE plpgsql AS $$
    BEGIN CREATE TABLE marketing.im_rumpf (x text REFERENCES marketing.mandanten(id)); END $$;
    ALTER TABLE marketing.beta ADD COLUMN IF NOT EXISTS mandant text REFERENCES marketing.mandanten(id);
    """
    f = firmenbezug(lesen([("900_probe.sql", sql)]))
    assert set(f) == {"alpha", "alpha_teil", "beta"}
    assert f["alpha"] == "900_probe.sql:4"
    assert f["beta"] == "900_probe.sql:12"


def test_leser_constraint_mandant_ohne_fk_und_drop_table():
    eins = """
    CREATE TABLE marketing.werk (auftrag uuid PRIMARY KEY, mandant text NOT NULL);
    CREATE TABLE marketing.szene (id uuid PRIMARY KEY, werk uuid NOT NULL);
    CREATE TABLE marketing.weg (id uuid, mandant text REFERENCES marketing.mandanten(id));
    CREATE TABLE marketing.zettel (id uuid, mandant_name text);
    """
    zwei = """
    ALTER TABLE marketing.szene ADD CONSTRAINT szene_werk_fkey
      FOREIGN KEY (werk) REFERENCES marketing.werk(auftrag);
    DROP TABLE IF EXISTS marketing.weg;
    """
    f = firmenbezug(lesen([("901_a.sql", eins), ("902_b.sql", zwei)]))
    assert set(f) == {"werk", "szene"}


def test_leser_findet_werkbank_und_kampagnen_im_bestand():
    f = tabellen_mit_firmenbezug()
    for tabelle in ("video_werke", "video_szenen", "video_vorschlaege", "video_hf_clips", "kampagnen"):
        assert tabelle in f, tabelle


# --- Bestand -------------------------------------------------------------------------------------------------------

def test_jede_tabelle_mit_firmenbezug_wird_geloescht():
    datei, rumpf = hoechste_loesch_migration()
    geloescht = _geloescht(rumpf)
    fehlend = {t: s for t, s in tabellen_mit_firmenbezug().items() if t not in geloescht and t not in AUSNAHMEN}
    assert not fehlend, (
        f"pult_mandant_loeschen ({datei}) loescht diese Tabellen mit Firmenbezug nicht: "
        + ", ".join(f"{t} ({s})" for t, s in fehlend.items())
        + ". Loesche sie in einer neuen Migration mit erweiterter pult_mandant_loeschen (Kinder vor Eltern) "
        "oder nimm sie mit belegtem Grund in AUSNAHMEN auf.")


def test_ausnahmen_sind_begruendet_und_noetig():
    _, rumpf = hoechste_loesch_migration()
    geloescht = _geloescht(rumpf)
    bezug = tabellen_mit_firmenbezug()
    for tabelle, grund in AUSNAHMEN.items():
        assert isinstance(grund, str) and len(grund.strip().split()) >= 3 and grund.strip()[-1] in ".!", tabelle
        assert tabelle in bezug, f"{tabelle}: keine Tabelle mit Firmenbezug, Ausnahme veraltet"
        assert tabelle not in geloescht, f"{tabelle}: wird geloescht, Ausnahme veraltet"

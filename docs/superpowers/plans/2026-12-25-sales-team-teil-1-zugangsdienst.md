# Sales für Teams, Teil 1: Teams und Kanäle im Zugangsdienst – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Zugangsdienst kennt Teams einer Organisation, ihre Mitglieder und deren WhatsApp-Nummer und Telegram-Konto, lässt Admins das pflegen und gibt einem Dienst-Schlüssel mit dem Recht `team_auskunft` die Liste genau seines Teams.

**Architecture:** Alles in `spaces/zugang` (vibemind-os). Migration `003` legt vier Tabellen an (`team`, `team_mitglied`, `mitglied_kanal`, `kanal_code`) und eine Spalte `schluessel.team_auskunft`. Das Recht `team_auskunft` ist diese Spalte: ein Schlüssel ohne Mitglied, gebunden an genau ein Team, ohne Bereiche. Das ist die kleinste Änderung, weil ein Bereich mit den Bereichen der Organisation geschnitten und von `einlass.py` als Zutritt zu einem Space gelesen würde. Neue Wege unter `/v1/verwaltung/{org}/…` für Admins und `/v1/team/{org}/{team}` für den Team-Schlüssel; Prüfung der Nummern und Codes in einem eigenen Modul `kanaele.py`.

**Tech Stack:** Python 3.12, FastAPI, pydantic 2, psycopg 3 mit psycopg-pool, pytest mit `fastapi.testclient`; Seiten in reinem JavaScript ohne Fremd-Quellen. Keine neuen Abhängigkeiten.

**Spec:** `docs/superpowers/specs/2026-12-25-sales-team-anmeldung-design.md`, Abschnitt „Teil 1: Teams und Kanäle im Zugangsdienst“, dazu „Festlegungen der Koordination“ (persönliche Daten, Hinweis beim Eintragen der Nummer) und „Was vor dem Ausrollen das Wort des Betreibers braucht“.

## Global Constraints

- vibemind-os ist öffentlich: keine Namen von Personen, Kunden oder Marken („Betreiber“), keine echten Nummern, Kennungen, Adressen, Schlüssel. Testwerte nur erkennbar erfunden: Nummern `+490000000001`, `+490000000002`; Telegram-Kennungen `1000000001`, `1000000002`; Mail-Adressen aus `example.invalid`; Teams `laden1`, `laden2`.
- Nummern, Telegram-Kennungen und Codes stehen nie in einem Log und nie in einer Fehlermeldung (`detail`). Log-Zeilen nennen nur `org`, `konto`, `team`, `kanal`, `durch`.
- Migration `003` wird in diesem Plan **nicht** auf eine echte Datenbank angewendet, auch nicht als Probe mit `ROLLBACK`. Kein Schritt dieses Plans berührt Mini-PC, Supabase oder einen laufenden Dienst; kein Team-Schlüssel wird erzeugt.
- SQL nur mit Abfrage-Parametern; jeder neue Satz trägt `org_id` (die bestehende Prüfung in `test_schema.py` bleibt ohne neue Ausnahme).
- Fehlerantworten wie bisher über `_fehler(status, text)`, Körper `{"detail": text}`, Texte in ASCII wie die Nachbarn. Jeder Fehlschlag am Team-Weg ist `403` mit `KEIN_ZUGANG`, damit niemand erfährt, welche Organisationen oder Teams es gibt.
- Team-Kurzname: `^[a-z][a-z0-9-]{1,30}$`. WhatsApp-Kennung: `^\+[1-9][0-9]{6,14}$`. Telegram-Kennung: `^[1-9][0-9]{0,15}$`. `kanal` ist `whatsapp` oder `telegram`.
- Telegram-Code: 10 Zeichen aus `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, angezeigt als `XXXXX-XXXXX`, gilt 15 Minuten (`900` s), einmal; gespeichert nur `hash_von(<10 Zeichen>)`.
- Neue Admin-bezogene Rechte folgen der bestehenden Regel: Alles an einem Admin und alles, was Admin-Daten nach außen gibt, nur über `darf_admin_vergeben` (direkter Admin oder Betreiber, nicht der Admin der übergeordneten Organisation).
- Tests von der Repo-Wurzel: `python -m pytest spaces/zugang/tests -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-zugang`.
- Gebaut wird in einem eigenen Worktree von vibemind-os auf einem `cc/`-Zweig vom aktuellen `master`; vorher Claim im `WORKBOARD.md` des äußeren Repos. Conventional Commits.

## Review Focus

1. **Die Datenbank lehnt eine Nummer ab und nennt sie dabei.** `UniqueViolation` und `CheckViolation` tragen die Zeile im `DETAIL`; landet so ein Fehler als 500 im Log, steht die Nummer dort. Erwartet: Python prüft vorher mit denselben Mustern wie die Datenbank, und Eindeutigkeits-Fehler werden ohne Kette zu `GibtEsSchon`. → Task 2 (Gleichstand der Muster), Task 3 (`_einmalig`), Task 5 und 7 (`caplog`).
2. **Dieselbe Nummer in zwei Schreibweisen für zwei Personen** (`0049 000 0000001` und `+49 (0) 000 000-0001`). Erwartet: beide werden zu `+490000000001`, die zweite bekommt 409. → Task 1 und 5.
3. **Der Team-Schlüssel öffnet über `/v1/zugang` die Spaces der Organisation.** Erwartet: `spaces == []`, Bereiche lassen sich ihm nicht geben. → Task 6.
4. **Jemand rät Telegram-Codes über den Bot oder löst einen Code zweimal oder zu spät ein.** Erwartet: 429 nach fünf Versuchen je Telegram-Kennung, 410 für verbraucht oder abgelaufen, ein Code für eine Person außerhalb des Teams bleibt offen (404). → Task 7.
5. **Mitglied oder Team wird gelöscht.** Erwartet: Kanäle, Codes und Team-Zuordnung fallen mit; ein gelöschtes Team nimmt seine Schlüssel samt deren Regeln mit, der Schlüssel bekommt danach 401. → Task 3 und 6.

---

## File Structure

| Datei | Aufgabe |
|---|---|
| `spaces/zugang/kanaele.py` (neu) | Nummer normalisieren, Telegram-Kennung prüfen, Telegram-Code erzeugen und normalisieren |
| `spaces/zugang/db/003_teams.sql`, `db/rueckweg/003_teams_zurueck.sql` (neu) | Migration und Rückweg |
| `spaces/zugang/speicher.py` | `SPALTEN`, `TEAM_KURZNAME`, Datensätze `Team`, `Kanal`, `KanalCode`, neue Methoden in `Speicher` und `PgSpeicher` |
| `spaces/zugang/tests/hilfen.py` | dieselben Methoden in `SpeicherImGedaechtnis` |
| `spaces/zugang/deploy/speicher_probe.py` | Prüf-Datei: spielt die neuen Methoden auf der echten Datenbank durch (Lauf nur mit Ja des Betreibers, nicht in diesem Plan) |
| `spaces/zugang/dienst.py` | Wege der Verwaltung, Team-Schlüssel, Team-Auskunft, Einlösen |
| `spaces/zugang/web/verwaltung.html`, `web/verwaltung.js` | Reiter „Teams“ |
| `spaces/zugang/deploy/ausrollen.md` | Abschnitt „Ergänzung 003“, jeder Schritt mit eigenem Ja |
| `spaces/zugang/tests/test_kanaele.py`, `test_team_speicher.py`, `test_teams.py`, `test_kanaele_verwaltung.py`, `test_team_auskunft.py`, `test_telegram_einloesen.py` (neu); `test_schema.py`, `test_proben.py`, `test_seiten.py` | Tests |

---

### Task 1: Nummern, Telegram-Kennungen und Codes prüfen

**Files:**
- Create: `spaces/zugang/kanaele.py`
- Test: `spaces/zugang/tests/test_kanaele.py`

**Interfaces:**
- Consumes: `schluessel.hash_von(wert: str) -> str`.
- Produces:
  - `KANAELE = ("whatsapp", "telegram")`
  - `NUMMER = re.compile(r"\+[1-9][0-9]{6,14}")`, `TELEGRAM_KENNUNG = re.compile(r"[1-9][0-9]{0,15}")`
  - `class NummerUngueltig(ValueError)` – Meldung fest `"Keine Telefonnummer in internationaler Schreibweise"`, nie die Eingabe
  - `nummer_normalisieren(roh: str) -> str`
  - `telegram_kennung_gueltig(wert: object) -> bool` (nur `str`)
  - `CODE_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"`, `CODE_LAENGE = 10`, `CODE_GILT_SEKUNDEN = 900`
  - `code_erzeugen() -> tuple[str, str]` – (Anzeige `XXXXX-XXXXX`, `hash_von` der 10 Zeichen ohne Strich); Zufall über `secrets.choice`
  - `code_normalisieren(roh: object) -> str | None` – Leerzeichen und `-` weg, groß; `None`, wenn danach nicht genau 10 Zeichen aus `CODE_ZEICHEN`

- [ ] **Step 1: Tests schreiben**

```python
@pytest.mark.parametrize("roh", ["+490000000001", "+49 000 0000001", "0049 000 0000001",
                                 "+49 (0) 000 000-0001", "+49/000.000.0001"])
def test_nummer_wird_international(roh):
    assert nummer_normalisieren(roh) == "+490000000001"

@pytest.mark.parametrize("roh", ["000 0000001", "+0490000000001", "+49123", "+49" + "0" * 13 + "1",
                                 "+49 000 000000l", "++490000000001", "49+0000000001", "", "+49\n0000000001",
                                 "+49\t0000000001"])
def test_nummer_ungueltig(roh):
    with pytest.raises(NummerUngueltig) as fehler:
        nummer_normalisieren(roh)
    assert not re.search(r"[0-9]", str(fehler.value))

@pytest.mark.parametrize("wert,ok", [("1000000001", True), ("0", False), ("01", False), ("-1", False),
                                     ("1" * 17, False), (1000000001, False), ("1e9", False)])
def test_telegram_kennung(wert, ok):
    assert telegram_kennung_gueltig(wert) is ok

def test_code_form_und_hash():
    anzeige, hash_wert = code_erzeugen()
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}", anzeige)
    assert hash_wert == hash_von(anzeige.replace("-", ""))
    assert len({code_erzeugen()[0] for _ in range(50)}) == 50

@pytest.mark.parametrize("roh,erwartet", [(" abcde-fghjk ", "ABCDEFGHJK"), ("ABCDE FGHJK", "ABCDEFGHJK"),
                                          ("ABCDEFGHJ", None), ("ABCDEFGHJ0", None), ("ABCDEFGHJI", None),
                                          (None, None), (123, None)])
def test_code_normalisieren(roh, erwartet):
    assert code_normalisieren(roh) == erwartet
```

- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_kanaele.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-zugang` – Expected: FAIL (`ModuleNotFoundError: spaces.zugang.kanaele`).
- [ ] **Step 3: `kanaele.py` bauen.** Nummer in dieser Reihenfolge:

```
1. Jedes Zeichen muss in "0123456789+-/(). " liegen (nur das Leerzeichen, kein Tab, kein Zeilenumbruch), sonst NummerUngueltig.
2. Jedes "(0)" entfernen, danach alle " ", "-", "/", "(", ")", "." entfernen.
3. Beginnt der Rest mit "00": "+" + Rest[2:].
4. NUMMER.fullmatch(Rest), sonst NummerUngueltig. Ergebnis ist Rest.
```

- [ ] **Step 4: Grün.** Gleicher Befehl – Expected: PASS.
- [ ] **Step 5: Commit** `feat(zugang): Nummern, Telegram-Kennungen und Verknuepfungs-Codes pruefen`.

### Task 2: Migration 003 mit Rückweg

**Files:**
- Create: `spaces/zugang/db/003_teams.sql`, `spaces/zugang/db/rueckweg/003_teams_zurueck.sql`
- Modify: `spaces/zugang/speicher.py` (`SPALTEN`, neu `TEAM_KURZNAME`), `spaces/zugang/tests/test_schema.py`, `spaces/zugang/deploy/ausrollen.md`

**Interfaces:**
- Consumes: `kanaele.NUMMER`, `kanaele.TELEGRAM_KENNUNG` (Task 1).
- Produces: Tabellen und Spalte wie unten; `speicher.TEAM_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,30}")`; `SPALTEN` ergänzt um
  `"team": ("org_id", "kurzname", "name", "angelegt_am")`, `"team_mitglied": ("org_id", "team", "konto_kennung")`,
  `"mitglied_kanal": ("org_id", "konto_kennung", "kanal", "kennung", "bestaetigt_am")`,
  `"kanal_code": ("id", "org_id", "konto_kennung", "sha256", "gueltig_bis", "verbraucht_am")`, und `"team_auskunft"` hinten an `"schluessel"`.

`db/003_teams.sql` (Kopf-Kommentar im Stil von 002: was, warum, rein zusätzlich, Rechte, Rückweg-Datei; „erst 003 einspielen, dann den neuen Stand des Dienstes starten“). Jede Spalte und jede Einschränkung auf **einer** Zeile, sonst liest `tabellen()` in `test_schema.py` sie falsch:

```sql
BEGIN;

CREATE TABLE zugang.team (
    org_id uuid NOT NULL REFERENCES zugang.organisation (id) ON DELETE CASCADE,
    kurzname text NOT NULL CHECK (kurzname ~ '^[a-z][a-z0-9-]{1,30}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    angelegt_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, kurzname)
);

CREATE TABLE zugang.team_mitglied (
    org_id uuid NOT NULL,
    team text NOT NULL,
    konto_kennung uuid NOT NULL,
    PRIMARY KEY (org_id, team, konto_kennung),
    FOREIGN KEY (org_id, team) REFERENCES zugang.team (org_id, kurzname) ON DELETE CASCADE,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

-- Eindeutig je (kanal, kennung) ueber alle Organisationen: eine Nummer gehoert nie zwei Personen.
CREATE TABLE zugang.mitglied_kanal (
    org_id uuid NOT NULL,
    konto_kennung uuid NOT NULL,
    kanal text NOT NULL CHECK (kanal IN ('whatsapp', 'telegram')),
    kennung text NOT NULL,
    bestaetigt_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, konto_kennung, kanal),
    UNIQUE (kanal, kennung),
    CONSTRAINT mitglied_kanal_form CHECK ((kanal = 'whatsapp' AND kennung ~ '^\+[1-9][0-9]{6,14}$') OR (kanal = 'telegram' AND kennung ~ '^[1-9][0-9]{0,15}$')),
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE TABLE zugang.kanal_code (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL,
    konto_kennung uuid NOT NULL,
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    gueltig_bis timestamptz NOT NULL,
    verbraucht_am timestamptz NULL,
    FOREIGN KEY (org_id, konto_kennung) REFERENCES zugang.mitglied (org_id, konto_kennung) ON DELETE CASCADE
);

CREATE INDEX kanal_code_mitglied ON zugang.kanal_code (org_id, konto_kennung);

ALTER TABLE zugang.schluessel ADD COLUMN team_auskunft text NULL;
ALTER TABLE zugang.schluessel ADD CONSTRAINT schluessel_team_auskunft FOREIGN KEY (org_id, team_auskunft) REFERENCES zugang.team (org_id, kurzname) ON DELETE CASCADE;

-- Neue Tabellen erben die Rechte aus 001 nicht: hier ausdruecklich.
REVOKE ALL ON zugang.team, zugang.team_mitglied, zugang.mitglied_kanal, zugang.kanal_code FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON zugang.team, zugang.team_mitglied, zugang.mitglied_kanal, zugang.kanal_code TO zugang_dienst;

COMMIT;
```

`db/rueckweg/003_teams_zurueck.sql` (Kommentar: löscht alle Teams, Zuordnungen, Kanäle, Codes; widerruft vorher die Team-Schlüssel, damit sie nicht als gewöhnliche Schlüssel weiterleben; vorher den Dienst auf einen Stand vor 003 zurücksetzen):

```sql
BEGIN;
UPDATE zugang.schluessel SET widerrufen_am = now() WHERE team_auskunft IS NOT NULL AND widerrufen_am IS NULL;
ALTER TABLE zugang.schluessel DROP COLUMN team_auskunft;
DROP TABLE zugang.kanal_code;
DROP TABLE zugang.mitglied_kanal;
DROP TABLE zugang.team_mitglied;
DROP TABLE zugang.team;
COMMIT;
```

- [ ] **Step 1: Tests in `test_schema.py`.** `SQL_003`, `ZURUECK_003` lesen; `tabellen()` liest zusätzlich `CREATE TABLE` und `ADD COLUMN` aus `SQL_003`.

```python
def test_spalten_im_gleichstand_mit_dem_code():          # erweitert
    assert tabellen() == speicher.SPALTEN
    assert speicher.SPALTEN["schluessel"][-1] == "team_auskunft"
    assert set(speicher.SPALTEN) >= {"team", "team_mitglied", "mitglied_kanal", "kanal_code"}

def test_eine_transaktion():                              # Tupel um SQL_003, ZURUECK_003 erweitert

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
```

- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_schema.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL (Datei `003_teams.sql` fehlt).
- [ ] **Step 3: Beide SQL-Dateien wie oben anlegen; `SPALTEN` und `TEAM_KURZNAME` in `speicher.py` ergänzen** (Kommentar über `SPALTEN`: „samt db/003_teams.sql“).
- [ ] **Step 4: `deploy/ausrollen.md` um „## Ergänzung 003: Teams und Kanäle“ ergänzen**, vor „## Rückweg“, im Stil der Stufen dort: (1) **Eigenes Ja des Betreibers:** Probe-Lauf in einer Transaktion mit `ROLLBACK` (Befehl wie Stufe 2 Schritt 1 mit `db/003_teams.sql`); (2) **Eigenes Ja des Betreibers:** `<psql> < db/003_teams.sql`, **bevor** der neue Stand des Dienstes startet; (3) Rechte prüfen wie Stufe 2 Schritt 3, jetzt auch für die vier neuen Tabellen („Dieser Schritt liest nur und ändert nichts.“); (4) **Eigenes Ja des Betreibers:** neuer Stand bauen und starten wie Stufe 1 Schritt 8 und Stufe 3 Schritt 1; (5) **Eigenes Ja des Betreibers:** Speicher-Probe wie Stufe 2 Schritt 5. Im Rückweg ein Punkt: **Eigenes Ja des Betreibers:** erst Dienst auf den Stand vor 003, dann `<psql> < db/rueckweg/003_teams_zurueck.sql` (löscht alle Teams und Kanäle, widerruft Team-Schlüssel). Unter „Nicht geprüft“: „003 ist nie auf der echten Datenbank gelaufen.“
- [ ] **Step 5: Grün.** Run: `python -m pytest spaces/zugang/tests -q -p no:cacheprovider --basetemp=…` – Expected: PASS (ganze Suite: `SPALTEN` wird überall gelesen).
- [ ] **Step 6: Commit** `feat(zugang): Migration 003 fuer Teams und Kanaele mit Rueckweg`.

### Task 3: Speicher für Teams, Kanäle und Codes

**Files:**
- Modify: `spaces/zugang/speicher.py`, `spaces/zugang/tests/hilfen.py`, `spaces/zugang/deploy/speicher_probe.py`, `spaces/zugang/tests/test_schema.py`, `spaces/zugang/tests/test_proben.py`
- Create: `spaces/zugang/tests/test_team_speicher.py`

**Interfaces:**
- Consumes: `SPALTEN`, `TEAM_KURZNAME` (Task 2).
- Produces (in `speicher.py`, eingefroren):
  - `Team(org_id: str, kurzname: str, name: str)`
  - `Kanal(org_id: str, konto_kennung: str, kanal: str, kennung: str, bestaetigt_am: float)`
  - `KanalCode(id: str, org_id: str, konto_kennung: str, gueltig_bis: float, verbraucht: bool)`
  - `Schluessel` bekommt hinten `team_auskunft: str | None = None`; `PgSpeicher._schluessel` liest die fünfte Spalte; alle `select … from zugang.schluessel` nennen `team_auskunft`.
  - Neu in `Speicher`, `PgSpeicher`, `SpeicherImGedaechtnis` (gleiche Parameternamen, sonst scheitert `test_speicher_im_gedaechtnis_hat_dieselben_methoden`):
    - `schluessel_anlegen(self, org_id, name, sha256, konto_kennung, team_auskunft: str | None = None) -> Schluessel`
    - `team(org_id: str, kurzname: str) -> Team | None`; `teams(org_id: str) -> list[Team]` (nach Kurzname)
    - `team_anlegen(org_id: str, kurzname: str, name: str) -> Team` (doppelt: `GibtEsSchon`)
    - `team_umbenennen(org_id: str, kurzname: str, name: str) -> None`
    - `team_loeschen(org_id: str, kurzname: str) -> None` (Zuordnungen und Team-Schlüssel fallen mit, samt Regeln der Schlüssel)
    - `team_mitglieder(org_id: str, kurzname: str) -> list[str]` (Konto-Kennungen, sortiert); `team_mitglied_setzen(org_id, kurzname, konto_kennung) -> None` (doppelt: still); `team_mitglied_entfernen(org_id, kurzname, konto_kennung) -> None`
    - `kanaele(org_id: str) -> list[Kanal]` (nach Konto, dann Kanal)
    - `kanal_setzen(org_id: str, konto_kennung: str, kanal: str, kennung: str, jetzt: float) -> None` (ersetzt je Mitglied und Kanal; Kennung schon bei einem anderen Mitglied, auch in einer anderen Organisation: `GibtEsSchon`)
    - `kanal_entfernen(org_id: str, konto_kennung: str, kanal: str) -> None`
    - `kanal_code_anlegen(org_id: str, konto_kennung: str, sha256: str, gueltig_bis: float, jetzt: float) -> None` (entwertet offene Codes desselben Mitglieds)
    - `kanal_code_nach_hash(org_id: str, sha256: str) -> KanalCode | None`
    - `telegram_verknuepfen(org_id: str, code_id: str, konto_kennung: str, kennung: str, jetzt: float) -> bool` – verbraucht den Code und setzt den Kanal in **einer** Transaktion; `False`, wenn der Code verbraucht, abgelaufen oder nicht von diesem Konto ist; Kennung vergeben: `GibtEsSchon`, der Code bleibt offen.
  - `mitglied_loeschen` und `organisation_loeschen` im Gedächtnis räumen die neuen Sammlungen mit ab (in Postgres über die Fremdschlüssel).

SQL von `PgSpeicher`, wo es nicht aus dem Muster der Nachbarn folgt:

```python
# team_loeschen: zuerst die Regeln der Team-Schluessel, dann das Team (Zuordnungen und Schluessel per Kaskade)
"delete from zugang.regel where org_id = %s::uuid and ebene = 'key' and betrifft in"
" (select id::text from zugang.schluessel where org_id = %s::uuid and team_auskunft = %s)"
"delete from zugang.team where org_id = %s::uuid and kurzname = %s"

# telegram_verknuepfen: beide Saetze in einer Verbindung, das Ganze in self._einmalig(...);
# eine UniqueViolation im insert rollt auch das update zurueck.
"update zugang.kanal_code set verbraucht_am = to_timestamp(%s) where org_id = %s::uuid and id = %s::uuid"
" and konto_kennung = %s::uuid and verbraucht_am is null and gueltig_bis > to_timestamp(%s) returning id"
"insert into zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)"
" values (%s::uuid, %s::uuid, 'telegram', %s, to_timestamp(%s))"
" on conflict (org_id, konto_kennung, kanal) do update set kennung = excluded.kennung,"
" bestaetigt_am = excluded.bestaetigt_am"
```

`kanal_setzen` ist derselbe `insert … on conflict` mit `%s` statt `'telegram'`, ebenfalls in `self._einmalig`. `team_mitglied_setzen` nutzt `on conflict do nothing`. `kanal_code_anlegen` folgt `einladung_anlegen` (ohne Kontosperre).

- [ ] **Step 1: Tests in `test_team_speicher.py`** (alle mit `SpeicherImGedaechtnis`, Organisationen und Mitglieder aus `Welt`):
  - `test_team_anlegen_lesen_liste`: `team(acme, "laden1") == Team(acme.id, "laden1", "Laden 1")`; `[t.kurzname for t in teams(acme)] == ["laden1", "laden2"]`; zweites `laden1` in acme → `GibtEsSchon`; `laden1` in andere geht.
  - `test_team_umbenennen`: danach `team(...).name == "Neu"`.
  - `test_team_mitglied_zweimal_setzen_ist_still`: `team_mitglieder(acme, "laden1") == [ben]`; nach entfernen `[]`.
  - `test_kanal_ersetzt_je_mitglied_und_kanal`: zweimal whatsapp für ben → `kanaele(acme) == [Kanal(acme.id, ben, "whatsapp", "+490000000002", jetzt)]`.
  - `test_kennung_nur_einmal_ueber_alle_organisationen`: ben hat `+490000000001` in acme; cas in andere mit derselben → `GibtEsSchon`; ada als Mitglied in andere mit derselben → `GibtEsSchon`; ben in acme mit derselben noch einmal → still.
  - `test_neuer_code_entwertet_den_alten`, `test_telegram_verknuepfen_einmal` (`True`, dann `False`; abgelaufen `False`; mit fremdem Konto `False`, Code danach noch offen).
  - `test_vergebene_telegram_kennung_laesst_den_code_offen`: `GibtEsSchon`, `kanal_code_nach_hash(...).verbraucht is False`.
  - `test_code_nur_in_seiner_organisation`: `kanal_code_nach_hash(andere.id, h) is None`.
  - `test_mitglied_loeschen_nimmt_team_kanaele_und_codes_mit`.
  - `test_team_loeschen_nimmt_zuordnung_und_team_schluessel_mit`: Team-Schlüssel nicht mehr über `schluessel_nach_hash`, `regel(acme, "key", sid) == Regel("key")`; ein gewöhnlicher Schlüssel bleibt.
  - `test_schluessel_traegt_team_auskunft`: `schluessel_anlegen(..., None, "laden1").team_auskunft == "laden1"`, ohne Angabe `None`.
- [ ] **Step 2: Statische Tests in `test_schema.py`.** `_SQL_WORTE` um `"nothing"` ergänzen. Neu:
  - `test_telegram_verknuepfen_in_einer_transaktion`: `_saetze_von("telegram_verknuepfen") == [update, insert]` genau wie oben; Quelle enthält `self._einmalig(`.
  - `test_kanal_fehler_nennen_die_kennung_nie`: Quelle von `kanal_setzen` enthält `self._einmalig(`; `_einmalig` enthält `raise GibtEsSchon() from None`.
  - `test_team_loeschen_raeumt_die_regeln_der_schluessel`: `_saetze_von("team_loeschen")` genau die zwei Sätze oben.
  - `test_jeder_satz_ausser_den_drei_nachschlage_wegen_traegt_die_organisation` bleibt unverändert grün.
- [ ] **Step 3: Prüf-Datei `deploy/speicher_probe.py` erweitern** (zwischen „regel ohne eigene bereiche“ und den Schlüssel-Schritten, Kennungen frisch erfunden je Lauf: Nummer `"+490000" + 6 Zufallsziffern`, Telegram `"9" + 15 Zufallsziffern`, Code-Hashes wie `hashes`). Schritte: `team anlegen und lesen`, `team in der liste`, `team nur einmal`, `team umbenennen`, `team-mitglied setzen und doppelt`, `team-mitglied entfernen`, `kanal setzen und lesen`, `kanal ersetzen`, `kennung nur einmal` (k2 mit k1s Nummer), `kanal entfernen`, `code anlegen und lesen`, `neuer code entwertet den alten`, `telegram verknuepfen nur einmal`, `vergebene kennung laesst code offen`, `team-schluessel anlegen`, `team loeschen nimmt team-schluessel mit`; der vorhandene Schritt `mitglied loeschen nimmt alles mit` prüft zusätzlich `kanaele(org.id)` ohne k1 und `team_mitglieder` ohne k1. Ausgabe weiter nur `ok <schritt>`/`FEHLER <schritt>`.
- [ ] **Step 4: `test_proben.py`:** `test_speicher_probe_gruen_und_ohne_reste` prüft zusätzlich, dass die neuen Sammlungen von `SpeicherImGedaechtnis` leer sind; `test_speicher_probe_ruft_jede_methode_des_speichers` bleibt und erzwingt die neuen Schritte.
- [ ] **Step 5: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_team_speicher.py spaces/zugang/tests/test_schema.py spaces/zugang/tests/test_proben.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL (`ImportError: Team`).
- [ ] **Step 6: Bauen** (`speicher.py`, `hilfen.py`, `speicher_probe.py`).
- [ ] **Step 7: Grün.** Ganze Suite – Expected: PASS.
- [ ] **Step 8: Commit** `feat(zugang): Speicher fuer Teams, Kanaele und Verknuepfungs-Codes`.

### Task 4: Verwaltung der Teams

**Files:**
- Modify: `spaces/zugang/dienst.py`
- Create: `spaces/zugang/tests/test_teams.py`

**Interfaces:**
- Consumes: `Team`, `TEAM_KURZNAME`, `team*`-Methoden (Task 3); `verwalter`, `darf_admin_vergeben`, `mitglied_oder_404`, `name_von` (bestehend).
- Produces:
  - Modelle: `TeamNeu(_Streng)`: `kurzname: str = Field(max_length=31)`, `name: str = Field(min_length=1, max_length=200)`; `TeamAendern(_Streng)`: `name: str = Field(min_length=1, max_length=200)`.
  - `team_oder_404(o: Org, kurzname: str) -> Team` (Form falsch oder unbekannt: 404 `"Dieses Team gibt es nicht"`); `team_bild(o: Org, t: Team) -> dict` = `{"kurzname", "name", "mitglieder": [konto, …]}` (nur zugeordnete; Admins stehen ohnehin in jedem Team).
  - `GET /v1/verwaltung/{org}/teams` → `{"teams": [team_bild, …]}` (`verwalter`)
  - `POST /v1/verwaltung/{org}/teams` `TeamNeu` → 201 `{"team": …}`; Form: 422 `"Ungueltiger Kurzname"`; doppelt: 409 `"Dieses Team gibt es schon"` (`verwalter`)
  - `PATCH /v1/verwaltung/{org}/teams/{team}` `TeamAendern` → 200 `{"team": …}` (`verwalter`)
  - `DELETE /v1/verwaltung/{org}/teams/{team}` → 204 (`verwalter` und `darf_admin_vergeben`: das Löschen nimmt Team-Schlüssel mit, und die gehören zur Organisation selbst)
  - `PUT|DELETE /v1/verwaltung/{org}/teams/{team}/mitglieder/{konto}` → 204 (`verwalter`; ist das Mitglied Admin, zusätzlich `darf_admin_vergeben`)
  - Log: `"Team angelegt|umbenannt|geloescht: org=%s team=%s durch=%s"`, `"Team-Mitglied gesetzt|entfernt: org=%s team=%s konto=%s durch=%s"`.

- [ ] **Step 1: Tests** (`Welt`, Konstante `T = "/v1/verwaltung/acme/teams"`):
  - `test_nur_verwalter` (parametrisiert über `get T`, `post T {"kurzname": "laden1", "name": "Laden 1"}`, `patch T/laden1`, `put T/laden1/mitglieder/<ben>`; vorher `laden1` über den Speicher angelegt, für `post` ein frischer Kurzname je Aufruf): ohne Kopf 401, ben 403, cas 403, ada 2xx, opa 2xx; ein Schlüssel der Organisation als Bearer 401.
  - `test_team_anlegen_und_liste`: 201, `{"team": {"kurzname": "laden1", "name": "Laden 1", "mitglieder": []}}`; `GET` zeigt es.
  - `test_kurzname_in_falscher_form` parametrisiert `["Laden1", "l", "laden_1", "-laden", "laden 1", "a" * 32]` → 422, nichts angelegt.
  - `test_team_doppelt` → 409.
  - `test_umbenennen`: 200 mit neuem Namen; leerer Name `"  "` → 422; unbekanntes Team → 404; Name mit Steuerzeichen → 422.
  - `test_mitglied_zuordnen_und_entfernen`: `PUT` zweimal → 204, `GET` zeigt `[ben]`; `DELETE` → 204, `[]`; unbekanntes Mitglied, Konto in falscher Form, unbekanntes Team → je 404.
  - `test_loeschen`: ada → 204, danach `GET` ohne das Team.
  - `test_admin_der_ueber_loescht_kein_team_und_ordnet_keinen_admin_zu` (`UeberWelt`): ben legt in `markeb` ein Team an (201), `DELETE` → 403; ein direkter Admin von `markeb` per `PUT` → 403; ein gewöhnliches Mitglied → 204; opa `DELETE` → 204.
- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_teams.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL (404 auf `/teams`).
- [ ] **Step 3: Bauen** in `dienst.py`, neuer Block `# --- Verwaltung: Teams ---` nach den Schlüsseln.
- [ ] **Step 4: Grün.** Ganze Suite – Expected: PASS.
- [ ] **Step 5: Commit** `feat(zugang): Teams in der Verwaltung anlegen, umbenennen, loeschen und besetzen`.

### Task 5: Kanäle in der Verwaltung

**Files:**
- Modify: `spaces/zugang/dienst.py`
- Create: `spaces/zugang/tests/test_kanaele_verwaltung.py`

**Interfaces:**
- Consumes: `kanaele.*` (Task 1); `kanal_setzen`, `kanal_entfernen`, `kanaele`, `kanal_code_anlegen` (Task 3); `GET …/teams` (Task 4).
- Produces:
  - Modell `WhatsappEin(_Streng)`: `nummer: str = Field(min_length=1, max_length=40)`.
  - `kanal_bild(k: Kanal, mit_kennung: bool) -> dict` = `{"kanal", "kennung", "bestaetigt_am": int}`; `kennung` ist in der Verwaltung bei Telegram `None` (der Admin braucht die Kennung nicht), in der Team-Auskunft (Task 6) immer gesetzt.
  - `GET /v1/verwaltung/{org}/teams` bekommt `"kanaele": [{"konto", **kanal_bild(k, k.kanal == "whatsapp")}, …]`.
  - `PUT /v1/verwaltung/{org}/mitglieder/{konto}/kanaele/whatsapp` `WhatsappEin` → 200 `{"kanal": kanal_bild}`; `NummerUngueltig` → 422 `"Das ist keine Telefonnummer in internationaler Schreibweise (+49...)"`; `GibtEsSchon` → 409 `"Diese Nummer ist schon einem anderen Konto zugeordnet"`.
  - `DELETE /v1/verwaltung/{org}/mitglieder/{konto}/kanaele/{kanal}` → 204; `kanal` nicht in `KANAELE` → 404 `"Diesen Kanal gibt es nicht"`.
  - `POST /v1/verwaltung/{org}/mitglieder/{konto}/kanaele/telegram/code` → 201 `{"code": "XXXXX-XXXXX", "gueltig_bis": int(jetzt + 900)}`.
  - Für alle drei: `verwalter`, `mitglied_oder_404`; ist das Mitglied Admin, zusätzlich `darf_admin_vergeben`. Es gibt keinen Weg, eine Telegram-Kennung zu setzen.
  - Log: `"Kanal eingetragen|entfernt: org=%s konto=%s kanal=%s durch=%s"`, `"Telegram-Code ausgestellt: org=%s konto=%s durch=%s"`.

- [ ] **Step 1: Tests** (`Welt`, `K = f"/v1/verwaltung/acme/mitglieder/{w.ben}/kanaele"`):
  - `test_nummer_wird_international_gespeichert`: `PUT K/whatsapp {"nummer": "0049 000 0000001"}` → 200, `kanal.kennung == "+490000000001"`, `bestaetigt_am == int(w.zeit[0])`; `GET teams` → `kanaele == [{"konto": ben, "kanal": "whatsapp", "kennung": "+490000000001", "bestaetigt_am": …}]`.
  - `test_falsche_nummer_422_ohne_echo`: `{"nummer": "000 0000001"}` → 422, `"0000001" not in antwort.text`, nichts gespeichert.
  - `test_nummer_eines_anderen_409`: ben `+49 000 0000001`, dann ada `+49 (0) 000 000-0001` → 409, `"0000001" not in antwort.text`, ada ohne Kanal.
  - `test_telegram_nie_von_hand`: `PUT K/telegram {"nummer": "1000000001"}` → Status in `(404, 405)`; `PUT K/whatsapp {"kennung": "1000000001"}` → 422; `w.speicher.kanaele(w.acme.id) == []`.
  - `test_verwaltung_zeigt_keine_telegram_kennung`: nach `kanal_setzen(..., "telegram", "1000000001", …)` steht in `GET teams` `kennung is None` und `"1000000001" not in antwort.text`.
  - `test_code_genau_einmal`: `POST K/telegram/code` → 201, Form `XXXXX-XXXXX`, `gueltig_bis == int(w.zeit[0] + 900)`; der Code steht weder in `GET teams` noch in `repr(vars(w.speicher))`.
  - `test_kanal_entfernen`: 204, danach ohne Kanal; `DELETE K/fax` → 404.
  - `test_nur_verwalter`: ben auf `PUT K/whatsapp` und `POST K/telegram/code` → 403; unbekanntes Mitglied → 404.
  - `test_kanal_eines_admins_nur_die_organisation_selbst` (`UeberWelt`): ben (Admin der übergeordneten) auf einen direkten Admin von `markeb` → 403 auf allen drei Wegen; auf ein gewöhnliches Mitglied → 2xx.
  - `test_keine_nummer_keine_kennung_kein_code_im_log` (`caplog` auf DEBUG): Eintragen, 409, 422, Code ausstellen, Entfernen; `"0000001"` und der Code (mit und ohne Strich) nicht in `caplog.text`; `"Kanal eingetragen"` darin.
- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_kanaele_verwaltung.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL.
- [ ] **Step 3: Bauen** (Block `# --- Verwaltung: Kanaele ---`). `NummerUngueltig` mit `from None` abfangen.
- [ ] **Step 4: Grün.** Ganze Suite – Expected: PASS.
- [ ] **Step 5: Commit** `feat(zugang): WhatsApp-Nummer und Telegram-Code in der Verwaltung`.

### Task 6: Team-Schlüssel und Team-Auskunft

**Files:**
- Modify: `spaces/zugang/dienst.py`, `spaces/zugang/deploy/ausrollen.md`
- Create: `spaces/zugang/tests/test_team_auskunft.py`

**Interfaces:**
- Consumes: `Schluessel.team_auskunft`, `schluessel_anlegen(…, team_auskunft)`, `team`, `team_mitglieder`, `kanaele` (Task 3); `kanal_bild` (Task 5).
- Produces:
  - `SchluesselNeu` bekommt `team_auskunft: str | None = None`. Ist es gesetzt: Team muss in der Organisation bestehen (sonst 422 `"Dieses Team gibt es nicht"`), `konto` muss fehlen (422 `"Ein Team-Schluessel gehoert keinem Mitglied"`), `bereiche` muss fehlen (422 `"Ein Team-Schluessel hat keine Bereiche"`), Aufrufer braucht `darf_admin_vergeben` (die Liste nennt Nummern der Admins). Danach `regel_setzen(org, "key", id, None, [], "")`: der Schlüssel öffnet keinen Space.
  - `schluessel_aendern`: `bereiche` gesetzt bei einem Team-Schlüssel → 422 (gleicher Text); Sperren, Widerrufen eines Team-Schlüssels ebenfalls nur mit `darf_admin_vergeben`.
  - `schluessel_bild` bekommt `"team_auskunft": s.team_auskunft`.
  - `team_personen(o: Org, t: Team) -> list[Mitglied]`: die Personen der Team-Liste (Regel unten); Task 7 nutzt sie.
  - `team_schluessel(request: Request, org: str, team: str) -> tuple[Schluessel, Org, Team]`: 403 `KEIN_ZUGANG`, wenn Mensch statt Schlüssel, Schlüssel einer anderen Organisation, Organisation oder Team unbekannt oder in falscher Form, `s.team_auskunft != team`, oder die **eigene** Regel des Schlüssels gesperrt ist. Ein unbekannter oder widerrufener Schlüssel bleibt 401 (wie `wer_fragt`). Eine gesperrte Organisation ergibt kein 403: Sie zeigt sich als Sperre jedes Mitglieds.
  - `GET /v1/team/{org}/{team}` → 200:

```json
{"organization": {"id": "<org-id>", "slug": "acme"},
 "team": {"kurzname": "laden1", "name": "Laden 1"},
 "mitglieder": [{"konto": "<konto>", "name": "<hinterlegte Mail>", "admin": true,
                 "kanaele": [{"kanal": "whatsapp", "kennung": "+490000000001", "bestaetigt_am": 0}],
                 "blocked": null}]}
```

  Mitglieder = jedes direkte Mitglied der Organisation mit `admin` oder in `team_mitglieder`, in der Reihenfolge von `speicher.mitglieder` (nach Mail). `name` ist die hinterlegte Mail: einen Anzeigenamen kennt der Zugangsdienst nicht. `blocked` hat die Form von `/v1/zugang` (`{"reason": "blocked", "level", "message"}`) aus `wirksam(kette_von(speicher, org.id, konto, None))`. Dazu kommen, hinter den direkten Mitgliedern, die Admins der übergeordneten Organisation, wenn die Organisation eine Marke ist und die Mitarbeit der übergeordneten eingeschaltet ist (dieselbe Bedingung, unter der `/v1/zugang` sie in der Marke arbeiten lässt): mit `admin: true`, ihren Kanälen aus der übergeordneten Organisation und der Sperre, die für sie in der Marke wirksam ist. Ohne eingeschaltete Mitarbeit stehen sie nicht darin. (Entscheidung des Betreibers 25.12.: „Der Admin sieht alles".) Wer anlegen, ändern und löschen darf, bleibt unverändert bei `darf_admin_vergeben`.

- [ ] **Step 1: Tests** (Fixture: `Welt`, Teams `laden1` mit ben und `laden2` leer über den Speicher; Team-Schlüssel über `POST /v1/verwaltung/acme/schluessel {"name": "laden1", "team_auskunft": "laden1"}` als ada; Hilfe `frage(w, kopf, team="laden1", org="acme")`):
  - `test_liste_mit_admins_und_kanaelen`: ben hat `+490000000001`; Körper genau wie oben mit ada (Admin, ohne Kanal) und ben (kein Admin, mit Kanal), `bestaetigt_am == int(w.zeit[0])`.
  - `test_admins_stehen_in_jedem_team`: Schlüssel für `laden2` → nur ada.
  - `test_admins_der_uebergeordneten_stehen_in_der_team_liste_der_marke` (`UeberWelt`): Team in `markeb`, Mitarbeit eingeschaltet → der Admin der übergeordneten steht mit `admin == True` hinter den direkten Mitgliedern, mit seinem Kanal aus der übergeordneten Organisation; ein gewöhnliches Mitglied der übergeordneten steht nicht darin.
  - `test_ohne_mitarbeit_stehen_admins_der_uebergeordneten_nicht_darin` (`UeberWelt`): Mitarbeit aus → nur direkte Mitglieder.
  - `test_gesperrter_admin_der_uebergeordneten_steht_mit_sperre`: seine Regel gesperrt → `blocked` gesetzt.
  - `test_telegram_kennung_steht_in_der_auskunft`: nach `kanal_setzen(…, "telegram", "1000000001", …)` steht ben mit `{"kanal": "telegram", "kennung": "1000000001", …}`.
  - `test_gesperrtes_mitglied_steht_mit_sperre`: Regel ben gesperrt, Meldung `"x"` → `blocked == {"reason": "blocked", "level": "member", "message": "x"}`.
  - `test_gesperrte_organisation_sperrt_jeden_und_bleibt_200`: alle `blocked.level == "organization"`.
  - `test_schluessel_fuer_team_a_bekommt_b_nicht`: `laden1`-Schlüssel auf `laden2`, auf `gibtsnicht`, auf Org `andere`, auf `Laden1` → je 403 mit gleichem Körper.
  - `test_menschen_bekommen_403`: ada, ben, opa → 403.
  - `test_andere_schluessel_bekommen_403`: Schlüssel der Organisation ohne Team, Schlüssel eines Mitglieds → 403.
  - `test_gesperrter_team_schluessel_403_widerrufener_401`.
  - `test_team_schluessel_oeffnet_keinen_space`: `GET /v1/zugang?organization=acme` mit dem Team-Schlüssel → `access.spaces == []`; `PATCH` mit `bereiche` → 422.
  - `test_team_schluessel_anlegen_falsch`: unbekanntes Team, mit `konto`, mit `bereiche` → je 422; ben → 403; in `UeberWelt` der Admin der übergeordneten auf `markeb` → 403; Klartext genau einmal in der Antwort, Liste zeigt `team_auskunft == "laden1"`, gewöhnliche Schlüssel `None`.
  - `test_team_loeschen_macht_den_schluessel_ungueltig`: `DELETE /v1/verwaltung/acme/teams/laden1` als ada → danach `frage` → 401.
  - `test_mitglied_entfernt_fehlt_sofort`: ben aus `laden1` entfernen → nächste Auskunft ohne ben.
- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_team_auskunft.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL.
- [ ] **Step 3: Bauen** (Block `# --- Auskunft fuer Team-Dienste ---` nach `/v1/organisationen`).
- [ ] **Step 4: `deploy/ausrollen.md`, Abschnitt „Ergänzung 003“ um einen Schritt ergänzen:** **Diesen Schritt führt der Betreiber selbst aus:** je Team in der Verwaltung einen Schlüssel mit „Team-Auskunft“ anlegen; der Klartext erscheint einmal und geht direkt in die Geheimnis-Datei des Ladens, nie in Chat, Log oder Repo.
- [ ] **Step 5: Grün.** Ganze Suite – Expected: PASS.
- [ ] **Step 6: Commit** `feat(zugang): Team-Schluessel und Auskunft GET /v1/team/{org}/{team}`.

### Task 7: Telegram-Code einlösen

**Files:**
- Modify: `spaces/zugang/dienst.py`
- Create: `spaces/zugang/tests/test_telegram_einloesen.py`

**Interfaces:**
- Consumes: `team_schluessel` (Task 6); `code_normalisieren`, `telegram_kennung_gueltig` (Task 1); `kanal_code_nach_hash`, `telegram_verknuepfen` (Task 3).
- Produces:
  - Modell `TelegramEinloesen(_Streng)`: `kennung: str = Field(min_length=1, max_length=16)`, `code: str = Field(min_length=1, max_length=40)`.
  - Konstanten: `TEAM_SCHLUESSEL_VERSUCHE_MAX = 30`, `TEAM_SCHLUESSEL_FENSTER = 3600`; dazu eine zweite `Bremse(uhr, 30, 3600)`; je Telegram-Kennung gilt die vorhandene `bremse` (5 in 300 s).
  - `POST /v1/team/{org}/{team}/telegram` → 200 `{"konto": <konto>, "name": <hinterlegte Mail>}`. Reihenfolge:

```
1. team_schluessel(...)                                  -> 403 wie in Task 6
2. telegram_kennung_gueltig(kennung)                     -> sonst 422 "Ungueltige Telegram-Kennung"
3. Bremse "telegram:<kennung>" und Bremse "team-schluessel:<id>"  -> 429 "Zu viele Versuche. Bitte in einigen Minuten erneut."
4. code_normalisieren(code), dann kanal_code_nach_hash(org.id, hash_von(...))  -> None: 404 "Diesen Code gibt es nicht"
5. verbraucht oder gueltig_bis <= jetzt                  -> 410 "Dieser Code gilt nicht mehr"
6. Konto nicht unter team_personen(org, team) (Task 6)   -> 404 wie in 4, Code bleibt offen
7. telegram_verknuepfen(...): False -> 410; GibtEsSchon -> 409 "Dieses Telegram-Konto ist schon einem anderen Konto zugeordnet"
8. Erfolg: bremse.vergessen("telegram:<kennung>"); Log "Telegram verknuepft: org=%s team=%s konto=%s durch=schluessel:%s"
```

- [ ] **Step 1: Tests** (Fixture aus Task 6 wiederverwenden; Code über `POST …/mitglieder/{ben}/kanaele/telegram/code` als ada):
  - `test_code_verknuepft_das_konto`: Code klein und mit Leerzeichen statt Strich, `kennung "1000000001"` → 200 `{"konto": ben, "name": "ben@example.invalid"}`; Team-Auskunft zeigt bens Telegram-Kanal.
  - `test_zweites_einloesen_410` und `test_abgelaufen_410` (`w.zeit[0] += 901`).
  - `test_unbekannt_oder_falsche_form_404` parametrisiert `["ABCDE-FGHJ", "OOOOO-OOOOO", <frisch erzeugter, nie ausgestellter Code>]`.
  - `test_person_ausserhalb_des_teams_404_code_bleibt_offen`: neues Mitglied von acme ohne Team; Einlösen über `laden1` → 404; nach Zuordnung zu `laden1` → 200 mit demselben Code.
  - `test_admin_code_gilt_in_jedem_team`: ada über den `laden2`-Schlüssel → 200.
  - `test_kennung_eines_anderen_409_code_bleibt`: ben hat `1000000001`; adas Code mit `1000000001` → 409 und `"1000000001" not in antwort.text`; derselbe Code mit `1000000002` → 200.
  - `test_neu_verknuepfen_ersetzt`: zweiter Code für ben mit `1000000002` → genau ein Telegram-Kanal mit `1000000002`.
  - `test_kennung_in_falscher_form_422` parametrisiert `["0", "01", "abc", "1" * 17]`.
  - `test_nur_mit_dem_schluessel_des_teams`: ada als Mensch → 403; bens Code über den `laden2`-Schlüssel (ben ist dort nicht) → 404, Code bleibt offen; Schlüssel ohne Team → 403.
  - `test_bremse_je_telegram_kennung`: fünf falsche Codes mit `1000000001` → der sechste Versuch, auch mit richtigem Code, 429; `1000000002` mit dem richtigen Code → 200.
  - `test_bremse_je_schluessel`: 30 Versuche mit wechselnden Kennungen, der 31. → 429.
  - `test_kein_code_und_keine_kennung_im_log` (`caplog`, DEBUG): Erfolg, 404, 409, 410; weder Code noch `1000000001` in `caplog.text`; `"Telegram verknuepft"` darin.
- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_telegram_einloesen.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL.
- [ ] **Step 3: Bauen.**
- [ ] **Step 4: Grün.** Ganze Suite – Expected: PASS.
- [ ] **Step 5: Commit** `feat(zugang): Telegram-Code ueber den Team-Schluessel einloesen`.

### Task 8: Reiter „Teams“ in der Verwaltung

**Files:**
- Modify: `spaces/zugang/web/verwaltung.html`, `spaces/zugang/web/verwaltung.js`, `spaces/zugang/web/stil.css` (nur wenn nötig)
- Test: `spaces/zugang/tests/test_seiten.py`

**Interfaces:**
- Consumes: Wege aus Task 4 bis 6; vorhandene Bausteine `el`, `knopf`, `klappZeile`, `pille`, `haken`, `einmalZeigen`, `melden`, `formular`, `unterreiter`, `laden`.
- Produces (Seite):
  - In `nav.reiter` ein dritter Knopf `id="reiter-teams"` („Teams“ mit `<span id="zahl-teams" class="zahl">`); Abschnitt `<section id="teil-teams" class="teil" hidden>` mit Leiste (`id="team-neu-zeigen"`, „+ Team anlegen“), Formular `<form id="team-neu" class="reihe neu-zeile" hidden>` mit `id="team-kurzname"` (`pattern="[a-z][a-z0-9-]{1,30}"`, `maxlength="31"`), `id="team-name"` (`maxlength="200"`), `id="team-neu-abbrechen"`; Tabelle `<tbody id="teams"></tbody>`; `<p id="teams-leer" class="leer klein" hidden>Noch keine Teams.</p>`.
  - Skript: `unterreiter` läuft über `["mitglieder", "schluessel", "teams"]`; `formulareZu()` schließt auch `formular("team", false)`; `laden()` merkt sich die Mitglieder (`mitgliederDaten`) und ruft am Ende `await teamsLaden()`; `async function teamsLaden()` mit eigener Wache `const fuer = org;` … `if (fuer !== org) return;` nach seinem `await ruf(`.
  - `function teamZeile(t, basis, kanaeleVon)` über `klappZeile("t:" + t.kurzname, …)`. Kopf: Name, Kurzname, Pille mit der Zahl der Personen (Zugeordnete plus Admins). Aufgeklappt: Feld für den Namen mit `knopf("Name speichern", …)` (`PATCH`); je Mitglied der Organisation eine Zeile mit Haken „im Team“ (`PUT`/`DELETE …/teams/<t>/mitglieder/<konto>`; bei Admins angehakt und gesperrt, Titel „Admins sind in jedem Team“), WhatsApp-Feld mit `knopf("Nummer speichern", …)` (`PUT …/kanaele/whatsapp`) und `knopf("Nummer entfernen", "gefahr", …)`, Telegram-Stand („verknüpft seit …“ oder „nicht verknüpft“) mit `knopf("Telegram-Code", …)` (zeigt den Code über `einmalZeigen("Telegram-Code für " + mail, code, "Gilt einmal und 15 Minuten. Das Mitglied schickt ihn an den Bot seines Teams.")`) und `knopf("Telegram trennen", "gefahr", …)`; im Fuß `knopf("Team löschen", "gefahr", …)` mit Rückfrage „Team „…“ löschen? Seine Team-Schlüssel verfallen.“.
  - Fester Hinweis neben dem WhatsApp-Feld: `const NUMMER_HINWEIS = "Vor dem Eintragen dem Mitglied sagen: Was es an die Team-Nummer schreibt, liegt auch auf dem Handy der Person, der diese Nummer gehört.";`
  - Kein Eingabefeld und kein `PUT` für eine Telegram-Kennung.

- [ ] **Step 1: Tests in `test_seiten.py`:**
  - `test_organisationen_stehen_links`: Liste der Kennungen um `reiter-teams`, `teil-teams` ergänzen.
  - `test_teams_reiter_auf_der_seite`: `'<tbody id="teams"></tbody>'`, `id="teams-leer"`, `id="team-neu-zeigen"` in der Seite; `re.search(r'<form id="team-neu"[^>]*\shidden[\s>]', seite)`; `pattern="[a-z][a-z0-9-]{1,30}"` am Feld `team-kurzname`.
  - `test_unterreiter_kennt_teams`: `'for (const name of ["mitglieder", "schluessel", "teams"])'` in `_funktion(skript, "function unterreiter(")`.
  - `test_entfernen_fragt_zurueck`: Liste um `"Team löschen"`, `"Nummer entfernen"`, `"Telegram trennen"` erweitern (gleiche Prüfung: `"gefahr"`, `confirm(` vor `"DELETE"`).
  - `test_nummer_hinweis_beim_eintragen`: `NUMMER_HINWEIS`-Zeile wie oben im Skript und `NUMMER_HINWEIS` in `_funktion(skript, "function teamZeile(")`.
  - `test_telegram_kennung_nie_von_hand`: `not re.search(r'ruf\("PUT", [^;]*telegram', skript)`.
  - `test_spaete_antwort_der_teams_wird_verworfen`: in `_funktion(skript, "async function teamsLaden(")` steht `const fuer = org;` und nach dem einzigen `await ruf(` ein `if (fuer !== org) return;`.
  - `test_abmelden_schliesst_die_formulare`: zusätzlich `'formular("team", false)'` in `_funktion(skript, "function formulareZu(")` (einzeilige Funktion: dort mit `skript.index` bis zum Zeilenende prüfen).
  - `_LAUF`: Muster auf `(mitglieder|schluessel|teams)` erweitern und für `teams` `{ teams: [], kanaele: [] }` liefern; `test_app_waehlt_die_organisation_vor` bleibt grün.
  - Unverändert grün bleiben müssen `test_mitglied_zeile_klappt_auf` (genau ein `el("tr"`), `test_jede_kennung_im_skript_gibt_es_auf_der_seite`, `test_jeder_weg_im_skript_ist_ein_weg_des_dienstes`, `test_keine_fremd_quellen_und_kein_dauerhafter_speicher`, `test_spaete_antwort_einer_anderen_organisation_wird_verworfen` (zwei `await ruf(` in `laden`).
- [ ] **Step 2: Scheitern lassen.** Run: `python -m pytest spaces/zugang/tests/test_seiten.py -q -p no:cacheprovider --basetemp=…` – Expected: FAIL.
- [ ] **Step 3: Bauen.** Aussehen wie die Zeilen der Mitglieder und Schlüssel (gleiche Klassen); keine neuen Farben.
- [ ] **Step 4: Grün.** Ganze Suite – Expected: PASS (die `node`-Tests laufen nur, wo `node` da ist; ihr Ergebnis im Bericht nennen).
- [ ] **Step 5: Seite ansehen.** `Welt` aus `tests/vorschau.py` oder `tests/probedienst.py` starten (wie dort beschrieben, nur `127.0.0.1`), als Admin anmelden, Team anlegen, Mitglied zuordnen, Nummer `+490000000001` eintragen, Code erzeugen, Team löschen; Bildschirmfoto in den Bericht, nicht ins Repo.
- [ ] **Step 6: Commit** `feat(zugang): Reiter Teams in der Verwaltung`.

---

## Nicht Teil dieses Plans

- **Migration `003` auf der echten Datenbank** (Probe mit `ROLLBACK`, Einspielen, Rechte prüfen, Speicher-Probe) und jedes Ausrollen des neuen Stands: nur auf das eigene Wort des Betreibers, nach `deploy/ausrollen.md`, Abschnitt „Ergänzung 003“.
- **Team-Schlüssel anlegen** (Geheimnis): führt der Betreiber selbst aus.
- Teile 2 bis 5 des Entwurfs und der Versuch zum Absender.

## Entschieden vom Betreiber (25.12.)

- Admins der übergeordneten Organisation, die in einer Marke mitarbeiten, stehen als Admins in den
  Team-Listen dieser Marke (Task 6). Für das Einlösen eines Telegram-Codes (Task 7) gilt dieselbe
  Liste: `team_personen` entscheidet, wer zum Team gehört. Ihre Kanäle pflegt die übergeordnete
  Organisation.

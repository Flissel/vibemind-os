# Werkbank-Video im Marketing-Chat ändern: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (gewählt; bauende Subagenten
> mit `model: "opus"`) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Betreiber sagt im Chat neben dem Video, was anders werden soll; der Chat trägt es ein, und ein Klick des
Betreibers auf eine Karte löst es aus.

**Architecture:** Neue Datenbank-Funktionen (Migration 118) tragen Wünsche und „Nur Ton neu“ für mehrere Szenen ein und
wenden sie gegen einen Stempel in einer Transaktion an. Der Chat erreicht nur das Eintragen (Agenten-Schlüssel), das
Anwenden nur die Oberfläche (Anmeldung und `X-CSRF`). Ein Trigger bewahrt jede Fassung des Sprechtexts auf.

**Tech Stack:** Postgres/plpgsql, Python 3.11, FastAPI, MCP über stdio, JavaScript ohne Bibliothek, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-22-werkbank-aendern-im-chat-design.md`

## Für den Betreiber: was du bekommst

Du schaust ein Video auf der Prüfseite an und schreibst in den Chat daneben, zum Beispiel „hier kürzer“. Der Chat trägt
den Wunsch bei der laufenden Szene ein, nennt die Szene und zeigt, was jetzt insgesamt in ihrem Feld steht. Über dem
Chat erscheint dann diese Karte:

```
Vorgemerkt
Szene 3 · Der Einstieg     „kürzer, direkter anfangen“
Szene 5 · Das Beispiel     Nur Ton neu
2 Szenen werden neu gesprochen, das kann Geld kosten.
[ Ja, anwenden ]
```

Erst dein Klick löst etwas aus. Ein getipptes „ja“ im Chat tut nichts.

**Drei Dinge, die du wissen solltest:**

1. **Die Datenbank ändert sich.** Dazu hast du am Telefon „Ja, zu beiden“ gesagt. Dein Ja zu diesem Plan erlaubt den Bau
   und am Ende eine Probe auf der echten Datenbank, die sich selbst zurücknimmt. Dabei können Zugriffe auf die Videos
   kurz warten. Richtig eingespielt wird erst, wenn du an diesem Schritt noch einmal Ja sagst.
2. **Aufbewahrt wird ab dem Einspielen.** Den heutigen Text jeder Szene nehmen wir als Anfang mit. Was früher schon
   überschrieben wurde, ist weg, außer bei „Ganz neu“. Auswerten und Zurückholen baut dieser Plan nicht.
3. **Mit „Reels“ könntest du auch die eigene Reels-Seite meinen.** Dieser Plan deckt nur Videos in der Werkbank ab.
   Für die Reels-Seite bräuchte es einen eigenen Auftrag.

**So habe ich dich am Telefon verstanden** (Spracherkennung, bitte berichtigen, falls etwas falsch ist):

- Kosten: „ja, mei, das kostet halt die Generierung, die Videogenerierung da. So ist das halt.“ Die Karte zeigt deshalb
  nur den Hinweis oben, ohne Zählerstand.
- „Nur Ton neu“ im Chat: „Ja, wäre gar nicht so schlecht.“
- Fassungen: „… dass es gut wäre, wenn wir die Fortschritte beziehungsweise die verschiedenen Transkripte speichern,
  versionieren … Das sind dann später Analysedaten für den Hermes Agent. Damit er seinen Skill anpassen kann.“

**Festgelegt, ohne dich zu fragen; du kannst alles umwerfen:**

- „Hier“ ist die Szene, die gerade läuft oder angehalten ist. Ist das unklar, fragt der Chat.
- Ein zweiter Wunsch zur selben Szene kommt dazu. Ersetzt wird nur, wenn du es sagst. Mehr als 2000 Zeichen lehnt er ab.
- Er trägt deine Worte ein und formuliert nichts aus.
- Einen Wunsch für das ganze Video verteilt er nicht von selbst, sondern fragt, welche Szenen du meinst.
- Die Karte hat kein „Verwerfen“; zurückgenommen wird auf Zuruf. Text, den du auf der Seite getippt hast, löscht der
  Chat nie stillschweigend.
- Das gilt für jedes Video in der Werkbank. „Ganz neu“, „An Sales“ und das Urteil über Clips bleiben auf der Seite.

**Ein Vorschlag der Koordination, den du noch nicht kennst:** Zu jeder aufbewahrten Fassung merken wir uns auch, ob du
das Video abgenommen hast. Sonst sieht man später nur, was sich geändert hat, aber nicht, was besser war. Als Abnahme
zählt dein Klick auf „Fertig, an Sales“. Für dich ändert sich dabei nichts. Meine Empfehlung: so machen.

## Global Constraints

- Nur Zweig `cc/werkbank-chat`. Kein Zusammenführen, kein Push, kein Ausrollen, kein Neustart, kein `bauen.ps1`, keine
  Migration auf der echten Datenbank ohne ausdrückliches Ja des Betreibers. Die einzige Berührung der echten Datenbank
  ist die Probe mit ROLLBACK in Task 8; sie macht die leitende Sitzung selbst, kein Subagent.
- Tests nur mit falscher Datenbank oder Wegwerf-Postgres (`MARKETING_TEST_PG_BIN`). Keine Modellläufe, keine bezahlten
  Aufrufe, keine echten Dienste, kein `--env-file`.
- Das Repo ist öffentlich: „Betreiber“ schreiben; keine Namen, Marken, Rechnernamen, Adressen; keinen Stimm-, Bild- oder
  Videodienst beim Namen nennen, auch nicht in Commit-Nachrichten.
- `.env` im Repo-Root weder lesen noch ändern; keine Schlüssel ausgeben; `MARKETING_UI_KEY` nie in Anfragen setzen.
- Wunsch höchstens 2000 Zeichen (`WUNSCH_MAX`), nie kürzen. Ablehnen heißt: nichts geschrieben.
- Nicht anfassen: `workers/werkbank_arbeiter.py`, `workers/video_stimme.py`, `claw/video_*.py`, `video_werkbank/`,
  `spaces/coding/seite/vm-chat.js`, vorhandene Migrationen (nur ihre Tests, wo unten genannt).
- Texte für Menschen auf Deutsch mit Umlauten, in der Oberfläche dazu Englisch; Kommentare im Stil der Datei.
- Conventional Commits, letzte Zeile `Co-Authored-By: Claude Code <noreply@anthropic.com>`; nur eigene Dateien adden.
- Testaufruf (`$PY` = Python der `.venv` im Hauptordner, das pyenv-Python hat nicht alle Pakete), Pfade unten ab
  `spaces/marketing/`: `& $PY -m pytest <Pfad> -q -p no:cacheprovider --basetemp <Ordner auf C:>`. Länger als zwei
  Minuten: im Hintergrund.
- Vor jedem Testlauf `$env:DOCKER_HOST = 'tcp://127.0.0.1:1'`. Zwölf vorhandene Tests in `tools/tests/` lesen sonst bei
  laufendem Docker über den Container die Sperrliste der echten Datenbank.
- Ausgangsstand vor dem Bau (22.12., ohne Docker): 9688 grün, 6 übersprungen, 16 rot. Die 16 sind älter als dieser Plan
  und werden hier nicht repariert: die zwölf von oben, drei brauchen `SALES_CLAW_DIR`, und `test_cockpit_contract.py`
  zählt Migrationen und Tests nach einem alten Stand.
- Ein Gesamtlauf legt `claw/schaufenster/<Datum>--ziel/` an; nach dem Lauf entfernen, nie committen.

## Review Focus

1. Der Betreiber tippt gerade in ein Wunschfeld, während der Chat dieselbe Szene füllt: Sein Text bleibt stehen, ein
   Hinweis nennt den gespeicherten Wunsch, das Ja ist gesperrt. (Aufgabe 6)
2. „Ja“ zweimal geklickt oder in zwei Fenstern: Es wird einmal angewendet, der zweite Klick bekommt den neuen Stand.
   (Aufgaben 1 und 6)
3. Eine zum Neu-Sprechen vorgemerkte Szene entsteht vorher aus anderem Grund neu: Der Vermerk ist weg, sie wird nicht
   doppelt gesprochen. (Aufgabe 1)
4. Das Modell schickt Szenen doppelt, als Text (`"3"`), leer oder mit einer Nummer, die es nicht gibt: Doppelte zählen
   einmal, alles andere lehnt der Weg mit einem Satz ab, ohne eine einzige Szene zu schreiben. (Aufgabe 2)
5. Wünsche mit `<b>`, Anführungszeichen, Umlauten oder Windows-Zeilenenden: Karte und Feld zeigen sie wörtlich, und
   `bisher` passt trotz anderer Zeilenenden. (Aufgaben 1 und 6)

## File Structure

| Datei (unter `spaces/marketing/`) | Aufgabe der Datei |
|---|---|
| neu `db/118_video_chat_und_fassungen.sql`, `db/verify_118.sql`, `db/rueckweg/118_video_chat_und_fassungen_zurueck.sql` | Fassungen, Ton-Vermerk, Eintragen, Anwenden |
| `api/werkbank.py` | Funktionen zum Eintragen, Lesen, Anwenden; Pult-Wege für die Karte |
| neu `api/chat_werkbank.py`, `api/server.py` (Router einbinden) | die zwei schreibenden Wege des Chats |
| `api/chat_lesen.py` | mehr Felder je Szene |
| `chat/werkzeuge.py`, `chat/bereiche.py`, `claw/chat_werkzeuge.py`, `claw/shim/marketing_shim.py` | Werkzeuge, Bindung an das Video, Freigabe |
| `workers/bereich_arbeiter.py` | Regeln für das Modell |
| neu `api/oberflaeche/werkbank_karte.py`, `werkbank_karte.js` | Karte: Daten, Ja, Anzeige |
| `api/oberflaeche/{daten,huelle,assistent,werkbank_pruefen,__init__}.py`, `chat_leiste.js`, `werkbank_pruefen.js` | Karte einhängen, laufende Szene, Felder füllen |
| neu `docs/operations/2026-12-22-werkbank-chat-ausrollen.md` (Repo-Root) | Ausroll-Liste |

---

### Task 1: Migration 118 (nur Datei und Proben im Wegwerf-Postgres)

**Files:** die drei neuen SQL-Dateien; Create `tests/test_migration_118.py`, `tests/test_migration_118_rueckweg.py`;
Modify `tests/test_migration_117.py` (`test_loesch_funktion_ist_die_letzte_und_110_die_vorige`: die letzten beiden sind
jetzt `["117", "118"]`, davor `110`; Name anpassen).

**Interfaces, Produces** (alle in `marketing`, REVOKE ALL FROM PUBLIC, kein GRANT; Tabelle zusätzlich FROM anon,
authenticated, sales_app wie 102):

```sql
TABLE video_szenen_fassungen (id uuid PK DEFAULT gen_random_uuid(),
  auftrag uuid NOT NULL               -- ohne FK: der Trigger würde sonst das Werk sperren und verklemmen
  szene uuid NOT NULL,              -- ohne FK: „Ganz neu“ löscht Szenen, die Fassungen bleiben
  nr int NOT NULL, gliederung_fassung int, fassung int NOT NULL, variante int NOT NULL,
  sprechtext text, bildart text, bild jsonb, wunsch text,
  herkunft text NOT NULL CHECK (herkunft IN ('bestand', 'agent', 'selbst', 'bild')),
  zeit timestamptz NOT NULL DEFAULT now(), abgenommen_am timestamptz,   -- NULL: nicht abgenommen
  UNIQUE (szene, fassung, variante))
COLUMN video_szenen.ton_vorgemerkt boolean NOT NULL DEFAULT false
video_wuensche_eintragen(p_auftrag uuid, p_nrs int[], p_wunsch text, p_ersetzen boolean, p_bisher text) RETURNS jsonb
  -- {ok:true, szenen:[{nr, wunsch, vorher}]} | {ok:false, grund:'zu'|'szene'|'leer'|'bisher'|'zu_lang', szenen:[{nr, wunsch}]}
video_ton_vormerken(p_auftrag uuid, p_nrs int[], p_an boolean) RETURNS jsonb
  -- {ok:true, szenen:[{nr}]} | {ok:false, grund:'zu'|'szene'|'nicht_fertig', szenen:[{nr}]}
video_vorgemerkt(p_auftrag uuid) RETURNS jsonb      -- NULL ohne Werk
  -- {marke, gesendet, szenen:[{nr, kurz, wunsch, ton}], alle:[{nr, wunsch}]}; szenen nur mit Wunsch oder Vermerk, nach nr
video_vorgemerkt_anwenden(p_auftrag uuid, p_marke text) RETURNS jsonb
  -- {ok:true, szenen:n} | {ok:false, grund:'zu'|'leer'|'geaendert'|'belegt'}; belegt: nach rund 5 s noch gesperrt
video_verbessern_gesehen(p_auftrag uuid, p_erwartet jsonb) RETURNS jsonb     -- „Verbessern“ der Prüfseite
  -- nur, wenn genau die Wünsche aus p_erwartet ({"3": "Text"}) gespeichert sind; {ok:true, szenen:n}
  -- | {ok:false, grund:'geaendert'|'zu'|'belegt', szenen:[{nr, wunsch}]}
_video_ganz_sperren(p_auftrag uuid) RETURNS text    -- NULL: gesperrt; sonst 'belegt'|'zu'
  -- sperrt für beide Anwenden-Wege zuerst das ganze Video, erst danach wird verglichen
video_fassungen(p_auftrag uuid) RETURNS jsonb       -- Liste nach nr, zeit; mit abgenommen_am
video_abnahme_merken(p_auftrag uuid) RETURNS int    -- Zahl der Szenen, deren jüngste Fassung jetzt abgenommen ist
```

**Festlegungen:**

- Kopf `-- RUNBOOK: nach 117. …`, dann `-- 094, 095, 104, 107, 108, 110 und 117 nie erneut einspielen ohne danach 118.`
  Eine Transaktion, `SET LOCAL lock_timeout = '5s'`, zweimal einspielbar.
- Trigger `video_szenen_fassung` (AFTER UPDATE): schreibt eine Zeile, wenn sich `fassung`, `sprechtext`, `bildart` oder
  `bild` ändert, mit `ON CONFLICT DO NOTHING`, damit er den Arbeiter nie aufhält. `herkunft` = `selbst`, wenn die
  Fassung neu ist und `text_selbst_fassung` ihr gleicht; `agent`, wenn sie nur neu ist; sonst `bild`. `wunsch` =
  `OLD.wunsch`, bei `selbst` NULL.
- Trigger `video_szenen_ton_weg` (BEFORE UPDATE): `ton_vorgemerkt := false`, sobald `NEW.stand <> 'fertig'`.
- Abnahme: `video_abnahme_merken` setzt `abgenommen_am = now()` an der jüngsten Fassung jeder heutigen Szene (nach
  `fassung`, dann `variante`), nur wo es noch NULL ist. Nichts setzt es zurück. `video_an_sales` bleibt unverändert.
- Anfangsbestand: je Szene mit nicht leerem Sprechtext, für die es noch keine Zeile gibt, eine mit `bestand`.
- Texte vor dem Vergleich und Speichern: CRLF und CR zu LF, Rand getrimmt wie in `video_szene_wunsch_entwurf`.
- Eintragen: doppelte Nummern einmal; alle Szenen in `nr`-Reihenfolge sperren, alles prüfen, dann über
  `video_szene_wunsch_entwurf` schreiben. Anhängen als neue Zeile; steht der Wunsch schon wörtlich am Ende, bleibt der
  Text. `p_ersetzen`: jede genannte Szene muss genau `p_bisher` tragen, sonst `bisher`; ein leerer `p_wunsch` leert dann.
  Ohne `p_ersetzen` ist ein leerer Wunsch `leer`.
- Vormerken nur bei `stand = 'fertig'`, `fehler IS NULL` und Auftrag in `werkbank`, `erzeugt`, `wartet_freigabe`;
  zurücknehmen geht immer.
- `marke` = md5 über Auftrag, `gliederung_fassung` und je Eintrag id, nr, fassung, variante, Wunsch, Vermerk.
- Anwenden sperrt lebende Vorschläge, Werk, Szenen nach nr, Auftrag; vergleicht dann die Marke. Mit Wünschen
  `video_verbessern`, danach `video_szene_ton_neu` für Szenen nur mit Vermerk. Schlägt ein Teil fehl: RAISE, alles zurück.
- `pult_mandant_loeschen` = Rumpf aus 117 plus genau ein DELETE der Fassungen direkt vor dem DELETE von `video_szenen`;
  die Antwort behält ihre Schlüssel.
- Rückweg: Trigger, Funktionen, Spalte und Tabelle weg, `pult_mandant_loeschen` wörtlich aus 117. Der Kopf sagt: erst
  API und Chat-Arbeiter zurück, und die gesammelten Fassungen sind danach verloren.

- [ ] **Step 1: Tests schreiben** nach dem Muster von `test_migration_117.py` (statisch) und mit `wegwerf_postgres` (live):

```python
def test_kopf_regel_und_eine_transaktion(): ...          # Regelzeile wörtlich, erste und letzte Codezeile
def test_118_loeschfunktion_ist_117_plus_genau_der_zusatz(): ...
def test_keine_vorhandene_videofunktion_ersetzt(): ...   # nur die sechs neuen, die Trigger-Funktionen, die Lösch-Funktion
def test_zweimal_einspielen_und_verify(pg): ...          # kein zweiter Bestand, auch nicht nach „Nur Ton neu“
def test_jede_textfassung_bleibt(pg): ...                # agent, selbst, bild -> 3 Zeilen mit Wunsch, Text, Herkunft
def test_ton_neu_ergibt_keine_fassung(pg): ...
def test_fassungen_ueberstehen_ganz_neu(pg): ...
def test_abnahme_trifft_nur_die_juengste_fassung(pg): ...   # auch nach „Nur Ton neu“; ein zweiter Aufruf ergibt 0
def test_abnahme_bleibt_nach_spaeterer_aenderung(pg): ...   # die neue Fassung ist NULL, die alte behält den Zeitpunkt
def test_anhaengen_ersetzen_leeren(pg): ...              # "a" + "b" -> "a\nb"; falsches bisher schreibt nichts
def test_bisher_mit_windows_zeilenenden_passt(pg): ...
def test_zu_lang_schreibt_keine_szene(pg): ...           # Szene 1 frei, Szene 2 mit 1999 Zeichen: beide unverändert
def test_unbekannte_szene_schreibt_keine(pg): ...
def test_ton_nur_bei_fertiger_szene(pg): ...
def test_vermerk_faellt_weg_wenn_die_szene_neu_entsteht(pg): ...
def test_anwenden_wunsch_und_ton(pg): ...                # szenen == 2; Szene mit beidem genau einmal, stand geplant
def test_anwenden_mit_alter_marke_aendert_nichts(pg): ...
def test_zweites_ja_ist_leer_oder_geaendert(pg): ...
def test_gesendet_lehnt_alles_ab(pg): ...                # grund 'zu' bei Eintragen, Vormerken, Anwenden
def test_marke_loeschen_nimmt_fassungen_mit(pg): ...
def test_rueckweg_stellt_117_wieder_her(pg): ...         # in test_migration_118_rueckweg.py
```

- [ ] **Step 2: Lauf, erwartet rot** (Dateien fehlen): `tests/test_migration_118.py tests/test_migration_118_rueckweg.py`
- [ ] **Step 3: SQL schreiben**; `verify_118.sql` klammert sich in BEGIN/ROLLBACK und prüft Tabelle, Spalte, Trigger,
  Funktionen und Rechte.
- [ ] **Step 4: Grün**, dazu grün: `test_migration_112.py`, `_115.py`, `_117.py`, `_117_rueckweg.py`,
  `test_marke_loeschen_waechter.py` (Wächter unverändert, keine neue Ausnahme). Kein Test wegen fehlendem Postgres
  übersprungen.
- [ ] **Step 5: Commit** `feat(marketing): Migration 118 mit Fassungen, Ton-Vermerk und Anwenden gegen Stempel`

### Task 2: API: eintragen, lesen, anwenden

**Files:** Modify `api/werkbank.py`, `api/chat_lesen.py`, `api/server.py`; Create `api/chat_werkbank.py`,
`tests/test_chat_werkbank.py`; Test auch `tests/test_werkbank_api.py`, `tests/test_chat_lesen.py`.

**Interfaces**
- Consumes: Funktionen aus Task 1.
- Produces in `api/werkbank.py`:
  - `wuensche_eintragen(aid: str, mandant: str, szenen: object, wunsch: object, ersetzen: object, bisher: object) -> dict`
  - `ton_vormerken(aid: str, mandant: str, szenen: object, an: bool) -> dict`
  - `GET /{aid}/vorgemerkt` = `pult_vorgemerkt(aid, mandant, x_pult_key)`, gibt das JSON der Datenbank zurück
  - `POST /{aid}/vorgemerkt/anwenden` = `pult_vorgemerkt_anwenden(aid, payload, x_pult_key)`, Body
    `{mandant, von, marke}`; `{ok: true, szenen}` oder `{ok: false, grund: "geaendert" | "leer" | "belegt"}`; `zu` ist 409
  - `pult_an_sales` ruft nach dem Erfolg `video_abnahme_merken` in einer eigenen Anweisung. Scheitert sie (auch weil
    118 fehlt), steht nur der Typ des Fehlers im Log; „An Sales“ bleibt gelungen.
- Produces in `api/chat_werkbank.py` (Prefix `/api/agent/chat/werkbank`, `X-Agent-Key`, Query `firma`; Schlüssel, Firma
  und Kennung mit den Helfern aus `chat_lesen`): `POST /{aid}/wuensche` `{szenen, wunsch, ersetzen, bisher}` und
  `POST /{aid}/ton` `{szenen, zuruecknehmen}`.
- `GET /api/agent/chat/werkbank/{aid}`: je Szene zusätzlich `wunsch_entwurf` (nie gekürzt), `ton_vorgemerkt`, `fassung`;
  am Werk `gesendet`, `video_fassung`, `in_arbeit` (true, wenn eine Szene weder `fertig` noch `clip_wartet` ist).

**Antworten der zwei Chat-Wege:** Erfolg `{ok: true, szenen: […]}`. `bisher` und `zu_lang` kommen als 200 mit
`{ok: false, grund: <Satz>, szenen: [{nr, wunsch}]}`, weil der Chat den ganzen Inhalt braucht. Alles andere ist 422 oder
409 mit einem Satz:

```python
BEENDET_SATZ = "Dieses Video ist beendet und lässt sich nicht mehr ändern."        # 409; gesendet: GESENDET_SATZ
BISHER_SATZ = "Nicht eingetragen: Gespeichert ist ein anderer Text als angegeben. Zeig ihn ganz und frag, was weg soll."
ZU_LANG_SATZ = "Nicht eingetragen: Mit dem gespeicherten Wunsch zusammen wären es mehr als 2000 Zeichen."
LEER_SATZ = "Der Wunsch ist leer."                                                 # 422
SZENE_SATZ = "Diese Szene gibt es in dem Video nicht: {nrn}."                      # 422
TON_SATZ = "Nur Ton neu geht nur bei einer fertigen Szene ohne Fehler. Gerade nicht bei: {nrn}."   # 422
SZENEN_FORM_SATZ = "szenen muss eine Liste von Szenennummern sein."                # 422
```

- [ ] **Step 1: Tests schreiben** (falsche Datenbank wie in den vorhandenen Dateien):

```python
def test_ohne_oder_mit_falschem_schluessel_nichts_geschrieben(): ...
def test_fremde_firma_404_ohne_schreiben(): ...
def test_wuensche_ruft_die_eine_datenbankfunktion(): ...   # genau eine Anweisung mit video_wuensche_eintragen
def test_szenen_doppelt_zaehlen_einmal(): ...              # [3, 3, 1] -> {1,3}
@pytest.mark.parametrize("szenen", [None, [], "3", ["3"], [0], [-1], [True], [1.5]])
def test_szenen_form_abgelehnt(szenen): ...                # 422, SZENEN_FORM_SATZ, kein SQL
def test_ueber_2000_zeichen_abgelehnt_nicht_gekuerzt(): ...
def test_bisher_und_zu_lang_liefern_den_ganzen_inhalt(): ...
def test_gesendet_409_mit_dem_satz_der_seite(): ...
def test_anwenden_gibt_geaendert_weiter(): ...
def test_agenten_schluessel_oeffnet_vorgemerkt_nicht(): ...
def test_an_sales_merkt_die_abnahme(): ...                 # erst nach ok; bei Ablehnung kein Aufruf
def test_an_sales_gelingt_auch_ohne_118(): ...
def test_video_lesen_kuerzt_den_entwurf_nie(): ...         # 2000 Zeichen kommen ganz an
def test_ohne_118_fehlt_nur_das_neue(): ...                # Szene ohne ton_vorgemerkt -> false, kein Fehler
```

- [ ] **Step 2: rot.** **Step 3: bauen.** **Step 4: grün** (die drei Testdateien).
- [ ] **Step 5: Commit** `feat(marketing): Chat-Wege fuer Wuensche und Nur Ton neu, Anwenden gegen Stempel`

### Task 3: Werkzeuge, Bindung an das offene Video, Sperre

**Files:** Modify `chat/werkzeuge.py`, `chat/bereiche.py`, `claw/chat_werkzeuge.py`, `claw/shim/marketing_shim.py`; Tests
`tests/test_chat_bereiche.py`, `claw/tests/test_chat_werkzeuge.py`, `claw/shim/tests/test_marketing_shim.py`; Create
`tests/test_chat_sperre_werkbank.py`.

**Interfaces, Produces**
- `video_wunsch_eintragen(firma: str, werk: str, szenen: list[int], wunsch: str, ersetzen: bool = False, bisher: str = "") -> dict`
  und `video_ton_vormerken(firma: str, werk: str, szenen: list[int], zuruecknehmen: bool = False) -> dict`.
  Bei Erfolg dazu `angelegt = {"bereich": "werkbank", "bezug": {"bereich": "werkbank", "werk": werk}, "titel": "Szene 3"}`
  (mehrere: `"Szenen 1, 3"`, höchstens `TITEL_MAX`). Bei Ablehnung mit Inhalt: `{"ok": False, "fehler": grund, "szenen": …}`.
- `bereiche.BRAUCHT_WERK = frozenset({"video_wunsch_eintragen", "video_ton_vormerken"})`;
  `bereiche.satz(bereich, bezug=None)` lässt sie weg, wenn im Bezug kein gültiges `werk` steht. Ohne Bezug also immer.
- `chat_werkzeuge.namen(bereich, quelle="leiste", bezug=None)` und `werkzeuge(firma, bereich, bitte, quelle, api, bezug=None)`;
  in einer Übergabe-Runde fehlen beide Werkzeuge. `main()` liest `MK_CHAT_BEZUG` und prüft ihn mit `bezug_pruefen`
  (unlesbar: ohne Werkzeuge für das Video weiter). Die Tür gibt `chat["bezug"]` an `namen` weiter.
- `gebunden(fn, firma, melden=None, vor_schreiben=None, werk=None)`: `werk` verschwindet wie `firma` aus Schema und
  Aufruf; ein Aufruf mit eigenem `werk` wird abgewiesen.
- `SCHREIBEND` enthält beide; `_PRUEF_STATUS = ("400", "409", "422")`.
- `bezug_pruefen` lässt `szene` (int 1 bis 999, kein bool) stehen, nur zusammen mit gültigem `werk`; sie zählt nicht als
  Stück. `adresse` führt mit `werk` auf `/oberflaeche/werkbank/<werk>`.

- [ ] **Step 1: Tests schreiben:**

```python
def test_werkzeuge_nur_auf_der_pruefseite(): ...      # mit werk da; ohne werk, in "plan" und in der Uebergabe nicht
def test_tuer_und_server_geben_dieselben_namen(): ... # mit werk im Bezug
def test_werk_und_firma_in_keinem_schema(): ...
def test_eigenes_werk_im_aufruf_abgewiesen(): ...     # kein Netzgriff
def test_nach_stopp_nichts_eingetragen(): ...         # api.schreibt wirft -> GESTOPPT, kein POST
def test_409_satz_kommt_beim_modell_an(): ...
def test_ablehnung_behaelt_den_ganzen_inhalt(): ...   # 2000 Zeichen ungekürzt
def test_szene_im_bezug(): ...                        # 3 bleibt; "3", 0, True, 1000 und ohne werk fallen weg
def test_adresse_fuehrt_auf_das_video(): ...
```

  In `test_chat_sperre_werkbank.py`: Jedes Werkzeug jedes Bereichs mit `werk` im Bezug aufrufen, dabei `_roh_anfrage`
  durch eine Attrappe ersetzen und alle Pfade sammeln. Kein Pfad enthält `ganz-neu`, `an-sales`, `hf`, `verbessern`,
  `vorgemerkt`, `ton-neu` oder beginnt mit `/api/pult`; schreibende Pfade sind genau die bekannten. Zusätzlich:
  Der Agenten-Schlüssel an den echten Pult-Wegen dieser Handlungen ergibt 401 oder 403, nichts wird geschrieben.
- [ ] **Step 2: rot.** **Step 3: bauen.** **Step 4: grün** (die vier Testdateien; vorhandene Erwartungen an
  `namen("plan")` bleiben unverändert).
- [ ] **Step 5: Commit** `feat(marketing): Chat traegt Wuensche fuer das offene Video ein`

### Task 4: Regeln für das Modell

**Files:** Modify `chat/bereiche.py` (Feld `regeln: str = ""` an `Bereich`, gefüllt für `werkbank`),
`workers/bereich_arbeiter.py`; Test `workers/tests/test_bereich_arbeiter.py`.

**Interfaces**
- Consumes: `bezug["szene"]`, Werkzeugnamen aus Task 3.
- Produces: `auftrag_bauen` hängt `regeln` direkt nach dem Seitenbezug an, nur mit `werk` im Bezug und nicht in einer
  Übergabe. `_ort_zeile` ergänzt `, laufende Szene: 3`. In der Liste der Übergabe-Ziele steht weiter nur `hinweis`.

**Feste Texte.** Regel 3 in `REGELN` (zweiter Satz) neu:

> Ändern kannst du nur: Termine im Kampagnenplan (als Vorschlag), Vorschläge für den Merkzettel und, wenn die Prüfseite
> eines Videos offen ist, Wünsche und „Nur Ton neu“ je Szene dieses Videos.

`regeln` des Bereichs `werkbank`:

> Offen ist die Prüfseite eines Videos. Mit `video_wunsch_eintragen` und `video_ton_vormerken` merkst du Änderungen vor.
> Es ändert sich erst etwas, wenn der Betreiber auf der Karte über dem Chat „Ja, anwenden“ drückt; sag das dazu. Ein
> getipptes Ja löst nichts aus.
> „Hier“ ist die laufende Szene aus dem Seitenbezug. Steht dort keine, frag nach der Nummer. Nenn immer die Szene, die
> du genommen hast.
> Trag die Worte des Betreibers ein. Lös nur Bezüge wie „hier“ auf, formulier nichts aus und füg nichts hinzu.
> Ein weiterer Wunsch ergänzt den gespeicherten. Ersetz oder leer ihn nur, wenn der Betreiber es sagt; bei einem
> Widerspruch frag vorher. Lies dafür zuerst `video_lesen` und gib den gespeicherten Text wörtlich als `bisher` mit. Ist
> unklar, was der Betreiber selbst getippt hat, zeig ihm den ganzen Text und frag, was weg soll.
> Nenn danach, was jetzt insgesamt im Feld der Szene steht.
> Einen Wunsch für das ganze Video verteilst du nicht von dir aus. Frag, welche Szenen gemeint sind, und nenn „Ganz neu
> ab Gliederung“ auf der Seite als anderen Weg. Sagt der Betreiber „alle Szenen“, trag ihn überall ein und nenn die Zahl.
> „Nur Ton neu“ spricht denselben Text noch einmal und kann Geld kosten. „Ganz neu“, „An Sales“, das Urteil über Clips,
> eigener Sprechtext, Stimme und Aussprache gehen nur auf der Seite.

Ohne `werk` im Bereich `werkbank` sagt der `hinweis` zusätzlich: „Wünsche zu einem Video gehen nur, wenn seine Prüfseite
offen ist.“

- [ ] **Step 1: Tests:** `test_regeln_nur_mit_offenem_video`, `test_regeln_nicht_in_der_uebergabe`,
  `test_laufende_szene_in_der_ortszeile` (mit und ohne `szene`), `test_regeln_nicht_in_den_uebergabe_zielen`,
  `test_regel_3_nennt_die_neuen_aenderungen`.
- [ ] **Step 2: rot.** **Step 3: bauen.** **Step 4: grün**, dazu `tests/test_chat_bereiche.py`.
- [ ] **Step 5: Commit** `feat(marketing): Regeln des Chats fuer Wuensche an einem Video`

### Task 5: Karte auf dem Server

**Files:** Create `api/oberflaeche/werkbank_karte.py`, `tests/test_oberflaeche_werkbank_karte.py`; Modify
`api/oberflaeche/daten.py`, `huelle.py`, `assistent.py`, `werkbank_pruefen.py`, `__init__.py`; für „Verbessern“ dazu
`werkbank_abgabe.py`, `api/werkbank.py` und ihre Tests.

**Interfaces**
- Consumes: `werkbank.pult_vorgemerkt`, `pult_vorgemerkt_anwenden`; `werkbank_pruefen.text_marke`, `tagesgrenze_heute`;
  `assistent._csrf_kopf_ok`, `_koerper`, `_firma`, `_json`.
- Produces: `daten.werk_vorgemerkt(mandant, aid) -> dict`, `daten.werk_vorgemerkt_anwenden(mandant, aid, marke) -> dict`;
  `Kontext.chat_karte: str = ""`, das `leiste_fuer` direkt vor `<vm-chat` setzt; `werkbank_karte.karte_html(k, aid) -> str`
  (Abschnitt `.chat-karte[data-karte]` mit `hidden`, Adressen, CSRF und Sätzen als `data-`Angaben), gesetzt nur solange
  das Video offen ist.
- `GET /oberflaeche/werkbank/{aid}/karte.json` →
  `{"marke", "zeilen": [{"nr", "titel", "text", "ton"}], "kosten", "grenze", "entwuerfe": [{"nr", "wunsch", "marke"}]}`.
  `entwuerfe` nennt jede Szene, auch ohne Wunsch; `marke` darin ist `text_marke(wunsch)`. Gesendet: `zeilen` leer.
  Hat eine Szene Wunsch und Vermerk, zeigt die Zeile den Wunsch (`ton: false`).
- `POST /oberflaeche/werkbank/{aid}/karte/ja` (JSON `{"marke"}`, `X-CSRF`) → 200 `{"ziel":
  "/oberflaeche/werkbank/<aid>?m=verbessern&n=<Zahl>"}`; 409 `{"grund"}` bei geändert, leer, belegt oder gesendet; 403, 422, 503.

**„Verbessern“ wendet nur Gesehenes an.** Heute nimmt der Knopf der Seite jeden gespeicherten Wunsch mit, auch einen, den
der Chat eingetragen hat, nachdem die Seite geladen war. Neu:
- Hat eine Szene einen gespeicherten Wunsch, den die Seite nicht zeigte (`ws-{nr}` passt nicht zu `text_marke` des
  gespeicherten), und ersetzt das Formular ihn nicht durch einen eigenen, wird nichts gerufen. Die Antwortseite (409)
  nennt die Szene und zeigt den neuen Wunsch; Getipptes steht dort zum Kopieren wie bisher.
- `daten.werk_verbessern(mandant, aid, erwartet: dict[int, str] | None = None)` und `pult_verbessern` (Body `erwartet`,
  darf fehlen) geben die Wünsche mit, die nach dem Speichern dastehen müssen. Dieselbe Anweisung vergleicht sie mit den
  gespeicherten und ruft `video_verbessern` nur bei Gleichheit (`video_verbessern_gesehen`, 118); sonst 409
  mit demselben Satz.
- Satz: „In Szene {nr} ist inzwischen ein anderer Wunsch gespeichert. Sieh ihn dir an und drück dann noch einmal
  „Verbessern“.“ / “Scene {nr} now has a different saved wish. Have a look and then press “Improve” again.”

**Feste Texte (de / en):** Titel „Vorgemerkt“ / “Noted”; „Nur Ton neu“ / “Voice only, again”, wie der Knopf
der Seite; Knopf „Ja, anwenden“ / “Yes, apply”; „1 Szene wird neu gesprochen, das kann Geld kosten.“, „{n} Szenen werden
neu gesprochen, das kann Geld kosten.“ / “1 scene will be spoken again, this can cost money.”, “{n} scenes will be
spoken again, this can cost money.”;
„Die Tagesgrenze fürs Sprechen ist heute erreicht; die Szenen warten bis morgen.“ / “Today's speaking limit is reached;
the scenes wait until tomorrow.”; „Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an.“ /
“Something has changed in the meantime. Please check the card again.”; belegt: „Gerade wird an diesem Video gearbeitet.
Bitte versuch es gleich noch einmal.“ / “This video is being worked on right now. Please try again in a moment.”

- [ ] **Step 1: Tests:** `test_karte_nur_auf_der_pruefseite_eines_offenen_videos`, `test_karte_json_zeilen_kosten_marken`,
  `test_einzahl_und_tagesgrenze`, `test_wunsch_und_vermerk_eine_zeile`, `test_ja_ohne_anmeldung_oder_csrf_ruft_nichts`,
  `test_ja_reicht_die_marke_durch_und_nennt_das_ziel`, `test_geaendert_409_mit_satz`, `test_fremde_firma_404`,
  `test_ohne_118_ist_die_karte_503_und_die_seite_200`,
  `test_verbessern_nimmt_keinen_ungesehenen_wunsch_mit`, `test_verbessern_ersetzt_ungesehenen_durch_getippten`,
  `test_verbessern_vergleicht_beim_anwenden_noch_einmal`, `test_verbessern_wie_bisher_wenn_alles_gezeigt_war`, `test_texte_de_und_en_vollstaendig`.
- [ ] **Step 2: rot.** **Step 3: bauen**, auch der Stil in `huelle.py`: Karte höchstens `40vh` hoch mit eigenem Rollen,
  eingeklappt weg; die feste Höhe von `.vm-chat` zieht die sichtbare Karte ab. **Step 4: grün**, dazu
  `test_oberflaeche_chat_leiste.py`, `test_werkbank_api.py`, die Tests von `werkbank_abgabe`, `test_oberflaeche_werkbank.py`, `test_oberflaeche_werkbank_pruefen.py`.
- [ ] **Step 5: Commit** `feat(marketing): Karte Vorgemerkt mit Ja auf der Pruefseite`

### Task 6: Browser: laufende Szene, Karte, Felder füllen

**Files:** Create `api/oberflaeche/werkbank_karte.js`, `tests/test_werkbank_chat_browser.py`; Modify
`api/oberflaeche/chat_leiste.js`, `werkbank_pruefen.js`, `werkbank_pruefen.py` (Hinweisplatz je Wunschfeld, Marke „Wunsch
gespeichert“ immer im HTML, leer mit `hidden`), `tests/werkbank_probelauf.py`.

**Interfaces (zwischen den drei Skripten):**
- Route `GET /oberflaeche/werkbank/karte.js` (vor `{aid}`, in `werkbank_karte.py`) und das `<script>` auf der Prüfseite.
- `werkbank_pruefen.js` setzt an `.werkbank.pruefen`: `data-szene` = laufende Nummer, erst nach Abspielen, Spulen oder
  Klick auf eine Szene; `data-ungespeichert` = `""`, `"w"` (Wunsch) oder `"t"` (eigener Text, geht vor), bei Änderung
  Ereignis `wb-ungespeichert` an `document`. Es hört auf `wb-entwuerfe` (`detail` = `entwuerfe` aus `karte.json`).
- `chat_leiste.js`: `koerper` legt `szene` (Zahl) in den Bezug, wenn dieser `werk` hat und `data-szene` gesetzt ist; nach
  jedem gezeichneten neuen Stand Ereignis `mk-chat-stand` an `document`.
- `werkbank_karte.js` liest `karte.json` beim Laden, bei `mk-chat-stand` und wenn die Seite wieder sichtbar wird; kein
  eigener Takt. Text nur über `textContent`. Nach dem Ja `location.assign(ziel)`; bei 409 Satz zeigen und neu lesen.

**Feld füllen:** Marke gleich `ws-{nr}`: nichts tun. Feld unberührt (`textGleich(value, defaultValue)`): `value`,
`defaultValue` und `ws-{nr}` neu setzen. Sonst Feld und `ws-{nr}` stehen lassen und daneben zeigen: „Neu gespeichert
ist: „…“. Speicherst du deinen Text, ersetzt er das.“ / “Now saved: “…”. Saving your text replaces it.”

**Ja gesperrt:** bei `w` „Auf der Seite steht noch ein Wunsch, der nicht gespeichert ist. Drück erst „Wünsche
speichern“.“; bei `t` „Auf der Seite steht noch ein eigener Text. Drück dort „Verbessern“ oder nimm ihn zurück.“
Englisch: “There is an unsaved wish on the page. Press “Save wishes” first.”, “There is a text of your own on the page.
Press “Improve” there or undo it.”

- [ ] **Step 1: Probelauf erweitern:** `Probe` bekommt `wuensche_eintragen`, `ton_vormerken`, `vorgemerkt`, `anwenden` nach
  den Regeln aus Task 1; `DURCHLASS` lässt `/oberflaeche/chat` und `/api/agent/chat/werkbank` durch; der Chat-Stand kommt
  aus dem Speicher; der Agenten-Schlüssel entsteht je Lauf zufällig. Kein Weg an eine echte Adresse.
- [ ] **Step 2: Browsertests schreiben** (Muster `test_werkbank_pruefen_browser.py`):

```python
def test_probelauf_wunsch_ueber_das_werkzeug_fuellt_das_feld(): ...  # echtes Werkzeug -> echter Weg -> Feld ohne Neuladen
def test_szene_im_bezug_erst_nach_abspielen_oder_klick(): ...
def test_getippter_text_bleibt_hinweis_und_ja_gesperrt(): ...
def test_eigener_text_sperrt_das_ja(): ...
def test_nach_dem_speichern_ist_das_ja_frei(): ...
def test_ja_wendet_an_und_seite_meldet_die_zahl(): ...
def test_doppelklick_wendet_einmal_an(): ...
def test_zweites_fenster_bekommt_den_neuen_stand(): ...
def test_wunsch_mit_html_und_anfuehrungszeichen_woertlich(): ...     # "<b>„Ä“ & 'x'</b>"
def test_zurueckgenommener_wunsch_leert_das_feld_und_die_karte(): ...
def test_getipptes_ja_im_chat_loest_nichts_aus(): ...
```

- [ ] **Step 3: rot.** **Step 4: bauen.** **Step 5: grün**, dazu `test_werkbank_pruefen_browser.py` und
  `test_oberflaeche_chat_browser.py`; kein Browsertest übersprungen. Bilder der Karte (breit und schmal) ansehen.
- [ ] **Step 6: Commit** `feat(marketing): Karte, laufende Szene und Felder im Browser`

### Task 7: Gesamtlauf und Ausroll-Liste

**Files:** Create `docs/operations/2026-12-22-werkbank-chat-ausrollen.md`.

- [ ] **Step 1: Ganze Suite** im Hintergrund, `MARKETING_TEST_PG_BIN` gesetzt: `spaces/marketing`. Erwartet: genau
  dieselben 16 roten Tests wie im Ausgangsstand, namentlich verglichen, alles andere grün; jede übersprungene Prüfung mit
  Grund.
- [ ] **Step 2: Suche in der eigenen Änderung** (`git diff origin/master`) nach Namen, Marken, Rechnern, Adressen,
  Diensten und Schlüsseln. Erwartet: kein Treffer.
- [ ] **Step 3: Ausroll-Liste schreiben**, jeder Schritt mit eigenem Ja des Betreibers und mit Rückweg:
  1. Probe wie in Task 8, unmittelbar vor dem Einspielen noch einmal.
  2. Sichern (Rumpf von `pult_mandant_loeschen`), 118 einspielen, `verify_118` laufen lassen. Vor dem Push nach
     `master`: Ohne 118 lehnt auch „Verbessern“ auf der Prüfseite ab; Ansehen, „Wünsche speichern“ und „Nur Ton neu“
     gehen weiter.
  3. API, dann Modell-Tür, dann Chat-Arbeiter neu starten; Gesundheit über `/api/health`, `/healthz`, `/`.
  4. Probe im Chat an einem Video, das der Betreiber nennt; das Ja drückt er selbst (kann Geld kosten).
  Rückweg: erst die drei Dienste auf den alten Stand, dann `rueckweg/118_…`; die Fassungen sind danach weg. Dazu die Regel
  „094, 095, 104, 107, 108, 110 und 117 nie ohne danach 118“.
- [ ] **Step 4: Commit** `docs(marketing): Ausroll-Liste Werkbank-Chat`

### Task 8: Probe auf der echten Datenbank mit ROLLBACK (leitende Sitzung, nach Task 1 bis 7)

Voraussetzung: Der Betreiber hat diesen Plan gesehen und Ja gesagt, alles davor ist grün. Kein Subagent.

- [ ] **Step 1:** `118_…sql` und `verify_118.sql` prüfen: jedes BEGIN, COMMIT und ROLLBACK steht allein auf seiner Zeile.
  `zusammensetzen` nimmt nur solche Zeilen heraus; ein übersehenes COMMIT würde echt einspielen. Den zusammengesetzten
  Text ansehen: genau ein BEGIN am Anfang, ein ROLLBACK am Ende, kein COMMIT.
- [ ] **Step 2:** `& $PY -m spaces.marketing.scripts.migration_probe` mit beiden Dateien. Die `.env` wird dafür nicht
  gelesen oder ausgegeben; kommt das Skript ohne sie nicht an die Datenbank, halt und die Koordination fragen.
  Erwartet: `PROBE OK (zurueckgerollt)`. Bei einem Sperrfehler nach 5 Sekunden höchstens einmal wiederholen.
- [ ] **Step 3:** Lesend nachsehen: `to_regclass('marketing.video_szenen_fassungen')` ist NULL, und
  `pult_mandant_loeschen` ist unverändert.
- [ ] **Step 4: Bericht:** was gebaut ist, was die Tests und die Probe zeigen, was nicht geprüft ist (echtes Modell,
  echter Betrieb). Eingespielt ist nichts.

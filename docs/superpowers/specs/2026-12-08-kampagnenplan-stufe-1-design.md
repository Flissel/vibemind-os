# Kampagnenplan Stufe 1: ausgeschriebene Kampagne, ein Ja, Sales-Schritte, Zielgruppe aus der Pipeline

Stand: 08.12.2026. Bereich: `spaces/marketing` (Marketing-Oberfläche `/oberflaeche/plan`, Marketing-API,
Agent-Werkzeuge). Zweig `cc/mk-kampagnenplan`, Migration 103.

## Wozu

Der Betreiber will, dass ein Nutzer (Ladeninhaber, kein Techniker) mit einer Kampagne kaum Arbeit hat.
Gearbeitet wird über den Agenten: Er legt Kampagnen an, schreibt sie aus und plant die Beiträge. Der Mensch
schaut drauf und sagt einmal Ja.

Heute ist es umgekehrt:

- Eine Kampagne hat nur Name, ein freies Ziel-Feld, eine von drei Zielgruppen, Zeitraum und Status.
- Der Agent kann keine Kampagne anlegen, nur Beiträge zu einer vorhandenen vorschlagen.
- Jeder Vorschlag wird einzeln bestätigt.
- Die Zielgruppe „Sales-Kontakte“ ist ein Etikett ohne Auswahl. Die Kampagne ist nicht mit Sales im Gleichlauf.
- Sales kommt in einer Kampagne nicht vor.

## Ziele

1. **Ausgeschriebene Kampagne.** Eine Kampagne trägt Kernbotschaft, Anlass und Kanäle. Jeder Beitrag sagt,
   was er sagen soll (das Feld `notiz`, auf der Seite als „sagt“ gezeigt).
2. **Der Agent legt an und schreibt aus.** Neue Werkzeuge: Kampagne vorschlagen, ausschreiben, lesen,
   Zielgruppe zählen.
3. **Ein Ja je Kampagne.** Eine Kampagne wartet als Ganzes auf den Menschen. Er bestätigt, lehnt ab oder lässt
   neu planen. Einzelne Beiträge kann er vorher streichen.
4. **Schritte für Sales.** Neue Art `sales` für Planeinträge. Sie steht im Plan und erscheint von selbst im
   Morgen-Bericht von Sales (der liest `marketing.plan_anstehend`, das jede Art liefert).
5. **Zielgruppe aus der Pipeline.** Bei Zielgruppe `sales` merkt sich die Kampagne Stufen und Art. Die Seite und
   der Agent sehen dazu nur Zahlen: wie viele Kontakte, wie viele davon mit Newsletter-Einwilligung.
6. **Eigene Seite je Kampagne** und ein Bereich „Wartet auf dich“ oben im Plan.
7. **Schnittstelle zum gemeinsamen Marketing-Chat** ist benannt (Werkzeuge und Seitenbezug).

## Nicht-Ziele (spätere Stufen)

- Kein eigener Chat und kein neuer Platz im Chat-Dienst. Der gemeinsame Marketing-Chat ist ein eigenes Stück
  Arbeit (Vorgabe der Koordination vom 08.12., vom Betreiber bestätigt).
- Stufe 2: Übergabe eines Beitrags an seinen Bereich (Newsletter-Entwurf als Vorschlag, vorbelegte Bestellung
  für Reel, Podcast, Video) und Anzeige des Stands.
- Stufe 3: Monatskalender als Raster, Anlass aus Events oder Preisliste, Ergebnis einer Kampagne.
- Keine Änderung in `spaces/sales-claw`. Was Sales später braucht, steht unten als Übergabe.
- Der Agent schlägt nicht von selbst Kampagnen vor (ohne Auftrag). Das setzt auf Stufe 1 auf.

## Was nicht passieren darf

- Ein Plan, eine Kampagne oder ein Ja zur Kampagne versendet nichts und bestellt nichts. Geld ausgeben (Reel,
  Podcast, Video) und Hinausgehen (Freigabe in Sales) bleiben eigene Schritte eines Menschen.
- Aus Sales kommen nur Zahlen. Keine Namen, Adressen oder Texte, weder auf der Seite noch beim Agenten.
  Als privat markierte Kontakte zählen nirgends mit (bestehende Regel aus `api/fakten.py`).
- Vom Agenten kommt nie etwas fest in den Plan. Seine Kampagne ist ein Vorschlag, seine Beiträge sind
  Vorschläge.
- Die Pipeline bleibt in Sales. Marketing liest sie nur.

## Wege, die zur Wahl standen

**A. Bestehende Tabellen erweitern (gewählt).** `marketing.kampagnen` bekommt drei Spalten und einen Stand
`vorschlag`, `kampagnen_plan.art` bekommt `sales`, die Zielgruppe nutzt die vorhandene, bisher leere Spalte
`filter`. Geschrieben wird weiter nur über DB-Funktionen. Vorteil: klein, die alte Sales-Seite
`/marketing/plan` und der Morgen-Bericht lesen dieselben Tabellen weiter (die Sales-Seite zeigt unbekannte
Arten als „Sonstiges“ und unbekannte Stände als Rohwert, geprüft am 08.12.). Nachteil: Der Stand `vorschlag`
heißt in der alten Sales-Seite nur „vorschlag“.

**B. Eigene Tabelle für den ausgeschriebenen Teil (Kampagnen-Briefing mit Fassungen).** Vorteil: Verlauf
der Fassungen, der Agent könnte mehrere Entwürfe nebeneinander anbieten. Nachteil: zweite Wahrheit neben
`kampagnen`, mehr Bau, und niemand hat nach Fassungen gefragt.

**C. Ausgeschriebenes als freier Text im Feld `ziel`.** Kein DB-Schritt. Nachteil: Der Agent und die Seite
können Kernbotschaft, Kanäle und Zielgruppe nicht getrennt lesen, und die Zielgruppe bleibt ein Etikett.
Damit wäre das Ziel verfehlt.

Gewählt ist A. Der Betreiber hat das Wie nicht vorgegeben; die Wahl ist die der bauenden Sitzung.

## Datenbank: Migration 103

Datei `spaces/marketing/db/103_kampagne_ausgeschrieben.sql`, dazu `verify_103.sql` (in ROLLBACK, wie 095).
Idempotent, eine Transaktion, RUNBOOK-Kopfzeile wie die Vorgänger.

### Tabellen

- `marketing.kampagnen`
  - neu `kernbotschaft text NOT NULL DEFAULT ''`, höchstens 500 Zeichen
  - neu `anlass text NOT NULL DEFAULT ''`, höchstens 300 Zeichen
  - neu `kanaele text[] NOT NULL DEFAULT '{}'`, jedes Element aus der Liste der Arten (siehe unten),
    höchstens 7 Einträge, keine doppelten
  - neu `wunsch text NOT NULL DEFAULT ''`, höchstens 1000 Zeichen: was der Mensch in eigenen Worten will
    (beim Anlegen über den Agenten und bei „Neu planen lassen“). Der planende Agent liest es.
  - `status` erlaubt zusätzlich `vorschlag`. Der Check wird unter festem Namen neu angelegt
    (`kampagnen_status_chk`); der alte, von Postgres benannte Check wird per `DROP CONSTRAINT IF EXISTS`
    entfernt (Name vorher in der Wegwerf-Datenbank nachsehen).
  - `filter` (jsonb, vorhanden): bei `zielgruppe = 'sales'` gilt die Form
    `{"stufen": ["contacted", ...], "art": "alle" | "firma" | "person"}`. Leeres Objekt heißt: keine Auswahl.
    Andere Schlüssel bleiben erlaubt (Altbestand), die neuen Funktionen prüfen nur `stufen` und `art`.
- `marketing.kampagnen_plan`
  - `art` erlaubt zusätzlich `sales`. Check neu unter festem Namen `kampagnen_plan_art_chk`.

Arten danach: `newsletter, post, podcast, video, aktion, sales, sonstiges`.
Stufen (aus `api/fakten.py`, dort schon als feste Liste): `new, researched, qualified, contacted, replied,
meeting, won, lost`.

### Bedeutung der Stände einer Kampagne

| Stand | Bedeutung |
|---|---|
| `in_planung` | Der Agent ist dran (ausschreiben, Beiträge vorschlagen). |
| `vorschlag` | Fertig geplant, wartet auf das Ja eines Menschen. Neu. |
| `geplant` | Ein Mensch hat Ja gesagt. |
| `laeuft`, `abgeschlossen`, `abgesagt` | wie bisher |

In der Marketing-Oberfläche und für den Agenten wird der Stand `geplant` nur über das Ja erreicht
(`kampagne_entscheiden('bestaetigen')`). `kampagne_status` (Pult-Route, alte Sales-Seite) kann einen Stand
weiter direkt setzen; das bleibt so.

Erlaubte Übergänge und wo sie durchgesetzt werden (alles in den DB-Funktionen, nicht nur auf der Seite):

| Von | Nach | Wer | Funktion |
|---|---|---|---|
| (neu) | `in_planung` | Mensch (Formular) oder Agent | `kampagne_anlegen`, `kampagne_vorschlagen` |
| `in_planung` | `vorschlag` | planender Agent | `kampagne_planung_fertig` |
| `in_planung`, `vorschlag`, `geplant`, `laeuft` | `geplant` (aus `laeuft` bleibt `laeuft`) | Mensch | `kampagne_entscheiden('bestaetigen')` |
| jeder außer `abgeschlossen`, `abgesagt` | `abgesagt` | Mensch | `kampagne_entscheiden('ablehnen')` |
| jeder außer `abgeschlossen`, `abgesagt` | `in_planung` | Mensch | `kampagne_entscheiden('neu_planen')` |
| `geplant` | `laeuft` | Mensch | `kampagne_status` (vorhanden) |
| `laeuft` | `abgeschlossen` | Mensch | `kampagne_status` (vorhanden) |

`kampagne_status` bleibt, wie es ist (setzt jeden Stand), weil die alte Sales-Seite es nutzt; sie setzt darüber
nur `in_planung`, `laeuft`, `abgeschlossen`, `abgesagt`. Die Marketing-Oberfläche nutzt es nur noch für
`laeuft` und `abgeschlossen`.

**Ein Planer.** Geplant wird eine Kampagne im Stand `in_planung` nur vom Kampagnen-Arbeiter
(`workers/telegram_bot.py`, alle 600 s, alle Firmen). Der Agent im Chat legt nur an und gibt mit, was der
Mensch will (`wunsch`, dazu `ziel`, `kernbotschaft`, `anlass`, soweit er sie schon kennt). So plant niemand
doppelt. Das steht im Docstring von `kampagne_vorschlagen`; erzwungen wird es nicht.

### Funktionen

Alle `LANGUAGE plpgsql`, `REVOKE ALL ... FROM PUBLIC` wie in 071.

- `marketing.kampagne_vorschlagen(p_mandant, p_name, p_ziel, p_zielgruppe, p_filter jsonb, p_von, p_bis,
  p_kernbotschaft, p_anlass, p_kanaele text[], p_wer) RETURNS uuid`
  Zusätzlich `p_wunsch text`. Legt eine Kampagne im Stand `in_planung` an, mit den ausgeschriebenen Feldern
  (leere sind erlaubt, der Arbeiter füllt sie). Prüfungen wie `kampagne_anlegen`, dazu Längen, Kanäle und
  Filterform.
- `marketing.kampagne_planung_fertig(p_id) RETURNS text`
  Nur aus `in_planung`, setzt `vorschlag`. In jedem anderen Stand Ausnahme („Kampagne ist nicht in Planung“).
  So kann der Agent keine bestätigte, laufende oder abgesagte Kampagne zurück auf „wartet“ ziehen.
- `marketing.kampagne_aendern(p_id, p_name, p_ziel, p_kernbotschaft, p_anlass, p_kanaele text[],
  p_zielgruppe, p_filter jsonb, p_von, p_bis, p_nur_offen boolean) RETURNS text`
  NULL lässt ein Feld stehen. Mit `p_nur_offen = true` (Weg des Agenten) nur im Stand `in_planung`, sonst
  Ausnahme: Was ein Mensch im Stand `vorschlag` oder später geändert hat, überschreibt der Agent nicht. Ein
  neuer Zeitraum wird abgelehnt, wenn ein nicht abgesagter Beitrag der Kampagne außerhalb läge. In den Ständen
  `abgeschlossen` und `abgesagt` wird nichts geändert. Gibt den Stand zurück.
- `marketing.kampagne_entscheiden(p_id, p_wahl text, p_wunsch text) RETURNS jsonb`
  - `bestaetigen`: aus `in_planung`, `vorschlag`, `geplant`, `laeuft`. Alle Beiträge der Kampagne im Stand
    `vorschlag` werden `geplant`. Die Kampagne wird `geplant`; war sie `laeuft`, bleibt sie `laeuft`. (Aus
    `geplant` und `laeuft` ist das der Weg für später nachgereichte Vorschläge; aus `in_planung` der Weg,
    wenn der Mensch nicht auf den Agenten warten will.)
  - `ablehnen`: aus jedem Stand außer `abgeschlossen` und `abgesagt`. Kampagne `abgesagt`, ihre Beiträge im
    Stand `vorschlag` werden `abgesagt` (geändert, siehe Nachtrag 09.12.).
  - `neu_planen`: aus jedem Stand außer `abgeschlossen` und `abgesagt`. Kampagne `in_planung`, ihre Beiträge
    im Stand `vorschlag` werden `abgesagt` (der Agent plant frisch; bestätigte Beiträge bleiben). Ein nicht
    leeres `p_wunsch` ersetzt `wunsch`.
  - In einem nicht erlaubten Stand: Ausnahme mit einem Satz.
  - Rückgabe `{"status": ..., "bestaetigt": n, "abgesagt": n}`. Unbekannte Wahl oder Kampagne: Ausnahme.
  - Zeile der Kampagne `FOR UPDATE`, damit ein zweiter Klick nichts doppelt tut (er findet keine Vorschläge
    mehr und ist wirkungslos).
- `marketing.kampagne_beitrag` (vorhanden, `CREATE OR REPLACE`): nimmt durch den erweiterten Check auch `sales`
  an. Neu: zu einer Kampagne im Stand `abgeschlossen` oder `abgesagt` gibt es keinen Beitrag mehr (Ausnahme).
  In `geplant` und `laeuft` bleibt Nachreichen erlaubt; solche Vorschläge zeigt „Wartet auf dich“.
- `marketing.kampagne_status` (vorhanden, `CREATE OR REPLACE`): nimmt zusätzlich `vorschlag` an, sonst gleich.
- `REVOKE ALL ... FROM PUBLIC` für die vier neuen Funktionen. (095 hat für seine Funktionen keines gesetzt;
  das bleibt, wie es ist.)
- `marketing.plan_anlegen`, `plan_aendern`, `plan_anstehend`, `pult_mandant_loeschen`: unverändert.

`verify_103` prüft: Spalten und Checks, `kampagne_vorschlagen` (Stand, Felder, falsche Stufe, falscher
Kanal, zu lange Kernbotschaft), `kampagne_aendern` (NULL lässt stehen, `p_nur_offen` sperrt `vorschlag` und
`geplant`, Zeitraum gegen Beiträge), `kampagne_planung_fertig` (nur aus `in_planung`),
`kampagne_entscheiden` (alle drei Wahlen mit Zählung, verbotene Stände, zweiter Aufruf wirkungslos,
`laeuft` bleibt `laeuft`), Beitrag der Art `sales`, kein Beitrag zu einer abgesagten Kampagne,
`plan_anstehend` liefert den Sales-Schritt. Probe-Mandant mit erfundenem Namen. `verify_103` ruft
`pult_mandant_loeschen` nicht auf (die Probe läuft in ROLLBACK), damit es auch auf einer kleinen
Wegwerf-Datenbank läuft.

### Wo die Migration geprobt wird

`scripts/migration_probe.py` läuft gegen die echte Datenbank (in ROLLBACK). Das ist in diesem Bau nicht
erlaubt. Stattdessen: ein Wegwerf-Postgres am eigenen Rechner (PostgreSQL 16 ist installiert:
`C:\Program Files\PostgreSQL\16\bin`, eigener Datenordner auf C: über `initdb`, nur 127.0.0.1, freier Port zur Laufzeit
gesucht, nach dem Lauf gestoppt und gelöscht). Gestoppt wird nur mit `pg_ctl -D <eigener Ordner> stop`, nie
über Prozessnamen oder Muster: Der Dienst `postgresql-x64-16` auf Port 5432 und die Wegwerf-Datenbanken der
Geschwister-Sitzungen gehören nicht zu diesem Bau. Eingespielt wird ein kleiner Unterbau (`tests/hilfen/unterbau_103.sql`: Schema `marketing`,
`mandanten` und `inhalte` mit den Spalten, die 071 und 095 brauchen), dann 071, 095, 103, dann `verify_103`.
Ein Test `tests/test_migration_103.py` macht das, wenn `MARKETING_TEST_PG_BIN` auf den bin-Ordner zeigt, und
überspringt sich sonst mit Grund. Die Probe gegen die echte Datenbank gehört zum Ausrollen.

## Marketing-API

### `api/plan.py`

- `ARTEN` um `sales` ergänzen (vor `sonstiges` einfügen ist eine Umsortierung einer geteilten Liste; hier
  anhängen ist nicht möglich, weil `sonstiges` in den Reitern zuletzt stehen soll. Diese eine Zeile wird
  geändert, sonst nichts in der Datei umgestellt).
- `_SPALTEN` um `kampagne` ergänzen, damit der Kalender die Kampagne eines Eintrags kennt.
- `pult_anlegen`: optionales Feld `kampagne`. Ist es gesetzt, läuft das Anlegen über
  `marketing.kampagne_beitrag(..., 'betreiber')`; der Mandant der Kampagne muss der angegebene sein (sonst 404).

### `api/kampagnen.py`

- `ZIELGRUPPEN`, `STATUS` (um `vorschlag`), `_SPALTEN` (um `kernbotschaft, anlass, kanaele`) ergänzen.
- Neue Hilfen: `_kanaele(wert)`, `_filter(wert, zielgruppe)`, `_kurztext(wert, feld, hoechstens)`.
- Pult (X-Pult-Key):
  - `GET /api/pult/kampagnen/{kid}?mandant=` eine Kampagne mit Beiträgen; 404, wenn sie nicht zum Mandanten
    gehört.
  - `POST /api/pult/kampagnen/{kid}` ändern (alle Felder, `p_nur_offen = false`).
  - `POST /api/pult/kampagnen/{kid}/entscheiden` mit `{"wahl": ..., "wunsch": ...}` (Wunsch nur bei
    `neu_planen`, höchstens 1000 Zeichen). Eine Ausnahme der DB wegen des Stands wird 409 mit dem Satz.
  - `GET /api/pult/kampagnen/zielgruppe?mandant=&stufen=a,b&art=` Zahlen (siehe unten).
    Die Route steht vor `/{kid}`, damit „zielgruppe“ nicht als Kennung gelesen wird.
- Agent (X-Agent-Key):
  - `POST /api/plan/kampagnen` Kampagne vorschlagen (Stand `in_planung`, angelegt_von `agent`, mit `wunsch`).
  - `GET /api/plan/kampagnen/{kid}` eine Kampagne mit Beiträgen.
  - `POST /api/plan/kampagnen/{kid}/ausschreiben` Kernbotschaft, Anlass, Kanäle, Ziel, Filter
    (`p_nur_offen = true`; Name, Zeitraum und Zielgruppe ändert der Agent nachträglich nicht).
  - `GET /api/plan/kampagnen/zielgruppe?firma=&stufen=&art=` Zahlen.
  - `POST /api/plan/kampagnen/{kid}/geplant` (vorhanden): ruft künftig `kampagne_planung_fertig` (nur aus
    `in_planung`, Ergebnis `vorschlag`), in jedem anderen Stand 409. Der Name der Route bleibt, damit laufende
    Agenten nicht brechen; die Antwort nennt den neuen Stand. Der vorhandene Test
    (`tests/test_kampagnen_api.py`, erwartet `geplant`) wird angepasst.
  - `GET /api/plan/kampagnen?status=` nimmt `vorschlag` an.
  - **Firma an jeder Agent-Route (Nachtrag der Koordination, 08.12., für den gemeinsamen Chat):** Alle
    Agent-Routen zu Kampagnen nehmen freiwillig `firma` an (bei GET als Abfrage-Parameter, bei POST als Feld).
    Ist sie gesetzt, muss die Kampagne zu dieser Firma gehören, sonst 404; die Liste
    `GET /api/plan/kampagnen` zeigt dann nur Kampagnen dieser Firma. Ohne Angabe bleibt alles wie heute
    (der Kampagnen-Arbeiter liest über alle Firmen).

### Zahlen zur Zielgruppe (`api/fakten.py`, angefügt)

Neue Funktion `zielgruppe_zahlen(schema, stufen, art) -> dict`, gleiche Bauart wie `_sql`:

```
{"kontakte": n, "newsletter_hoechstens": n, "ohne_einwilligung": n}
```

- Grundmenge: `{schema}.leads`, ohne `_privat`, ohne `archiviert`.
- `stufen`: `l.status IN (...)`, nur Werte aus `STUFEN`; leer heißt alle Stufen.
- `art`: `alle` oder `enrichment->>'art'` gleich `firma` bzw. `person`.
- `newsletter_hoechstens`: `consent_status = 'opt_in'` und E-Mail vorhanden (Regel wie in `_sql`).
- `ohne_einwilligung`: `kontakte - newsletter_hoechstens`.
- Unterschied zu `geschaeftsfakten`: dort zählt `kontakte` archivierte mit, hier nicht (eine Kampagne spricht
  niemanden im Archiv an). Das steht im Docstring von `zielgruppe_zaehlen`, damit der Agent zwei
  verschiedene Summen nicht für einen Fehler hält.
- Schema über `zuordnung(MARKETING_FAKTEN_SCHEMAS)`. Hat die Firma keinen Laden, antworten die Routen 404
  und die Seite zeigt statt Zahlen einen Satz („Für diese Firma liegen keine Zahlen aus Sales vor.“).

Die Stufen sind `leads.status`. Sales führt für Firmen seit dem 28.10. zusätzlich Phasen in
`enrichment.pipeline`. Die bildet Stufe 1 nicht ab (Entscheid der bauenden Sitzung; steht in der Übergabe an
Sales).

## Agent-Werkzeuge (`claw/werkzeuge.py`)

Angemeldet an zwei Stellen, die ein Test gleich hält (`claw/tests/test_shim_freigabeliste.py`): im Tupel
`WERKZEUGE` in `claw/server.py` und in `allowedTools` in `claw/shim/marketing-mcp.json`. Die vier neuen
Werkzeuge stehen in beiden Listen direkt hinter `kampagne_geplant`, nicht am Listenende (Auflage der
Koordination: am Ende hängen andere Sitzungen an).

| Werkzeug | Tut |
|---|---|
| `kampagne_vorschlagen(name, wunsch, von, bis, zielgruppe, ziel, kernbotschaft, anlass, kanaele, stufen, art, firma)` | Legt eine Kampagne an (`in_planung`). Geplant wird sie vom Kampagnen-Arbeiter, nicht vom Aufrufer. Texte gehen durch `stil.hausstil`. |
| `kampagne_ausschreiben(kampagne, kernbotschaft, anlass, kanaele, ziel, stufen, art, firma)` | Schreibt eine Kampagne aus, nur solange sie `in_planung` ist. |
| `kampagne_lesen(kampagne, firma)` | Eine Kampagne mit Beiträgen. |
| `zielgruppe_zaehlen(firma, stufen, art)` | Zahlen aus Sales zu einer Auswahl. Nur Zahlen. |
| `kampagne_beitrag_vorschlagen` (vorhanden) | Neuer freiwilliger Parameter `firma`. Docstring nennt die Art `sales` und sagt, wann sie passt (Kontakte ohne Einwilligung persönlich ansprechen, nachfassen). |
| `kampagne_geplant` (vorhanden) | Neuer freiwilliger Parameter `firma`. Docstring: die Kampagne wartet danach auf das Ja des Menschen. |
| `kampagnen_offen` (vorhanden) | Neuer freiwilliger Parameter `firma` (ohne Angabe alle Firmen, wie heute). Docstring nennt die neuen Felder und `wunsch`. |

**`firma` an jedem Werkzeug des Satzes „plan“** (Nachtrag der Koordination vom 08.12. aus dem Entwurf der
Chat-Sitzung): Die vier neuen Werkzeuge haben `firma` von Anfang an, die drei vorhandenen bekommen ihn als
freiwilligen Parameter. Ohne Angabe verhalten sie sich wie heute, damit der Kampagnen-Arbeiter nicht bricht.
Mit Angabe prüft die API, dass die Kampagne zu dieser Firma gehört. Den Seitenbezug `k.chat` auf `/plan` und
`/plan/kampagne/{id}` setzt eine spätere Arbeit, wenn das Grundgerüst des Chats steht; Stufe 1 setzt ihn nicht.

`workers/telegram_bot.py` (`KAMPAGNEN_AUFTRAG`, um Zeile 300) und `claw/telegram_prompt.md` (Zeilen 12-13,
dieselbe Abfolge): Der Auftragstext des Kampagnen-Arbeiters wird ergänzt: `wunsch` beachten, dann
`zielgruppe_zaehlen` (bei Zielgruppe `sales`), `kampagne_ausschreiben` (nur leere Felder füllen, außer der
Wunsch verlangt anderes), Beiträge vorschlagen (auch `sales`-Schritte, etwa für Kontakte ohne Einwilligung),
dann `kampagne_geplant`. Der Text sagt auch: Lehnt `kampagne_geplant` ab, weil die Kampagne nicht mehr in
Planung ist, wird nicht wiederholt. In Tests wird kein Modell gerufen; geprüft wird nur, dass der Text die
Werkzeuge nennt. Ein echter Lauf des Arbeiters braucht ein eigenes Ja des Betreibers.

**Bremse für das Abo (`kampagnen_runde`), vom Betreiber am 08.12. entschieden: mit Bremse.** Heute fragt der Arbeiter das
Modell alle 600 s, solange irgendeine Kampagne `in_planung` ist. Bleibt eine hängen (Lauf bricht ab,
`kampagne_geplant` wird nicht erreicht), kostet das alle zehn Minuten einen Aufruf. Neu kommen über „Neu planen
lassen“ und das Anlegen durch den Agenten mehr Kampagnen dorthin. Die Bremse: Der Arbeiter merkt sich einen
Abdruck der offenen Kampagnen (je Kampagne Kennung, `wunsch` und Zahl der Beiträge) und wann er dafür zuletzt
das Modell gefragt hat. Ist der Abdruck unverändert, fragt er frühestens nach
`MARKETING_KAMPAGNEN_PAUSE_S` (Vorgabe 3600) erneut. Ändert sich etwas (neue Kampagne, neuer Wunsch, neue
Beiträge), gilt wieder der normale Takt. Der Abdruck lebt im Prozess; nach einem Neustart wird einmal gefragt.

**Der Arbeiter sieht nur `in_planung`.** `kampagnen_offen` fragt `?status=in_planung`, und die Vorgabe der
Agent-Route bleibt `in_planung`. Wartende Kampagnen im Stand `vorschlag` lösen keine neue Runde aus. Ein Test
hält beides fest.

## Schnittstelle zum gemeinsamen Marketing-Chat

Der Kampagnenplan baut keinen Chat. Er bietet dem gemeinsamen Chat an:

- **Seitenbezug**
  - `/oberflaeche/plan` → `{"bereich": "plan", "monat": "JJJJ-MM"}`
  - `/oberflaeche/plan/kampagne/{id}` → `{"bereich": "plan", "kampagne": "<id>"}`
- **Werkzeugsatz „plan“** (lädt der Chat auf diesen Seiten): `plan_lesen`, `plan_vorschlagen`,
  `kampagnen_offen`, `kampagne_lesen`, `kampagne_vorschlagen`, `kampagne_ausschreiben`,
  `kampagne_beitrag_vorschlagen`, `kampagne_geplant`, `zielgruppe_zaehlen`, `geschaeftsfakten`.
- **Kleiner fester Satz für andere Seiten:** `plan_lesen`, `kampagne_lesen` (nur lesen).
- **Kein Werkzeug** bestätigt, lehnt ab oder streicht. Das Ja bleibt ein Knopf auf der Seite.
- **Übergaben** (Stufe 2): Beitrag → Newsletter-Entwurf als Vorschlag, Beitrag → vorbelegte Bestellung.

Das steht zusätzlich als Notiz im gemeinsamen Notizordner der Sitzungen. Ein Format im Code (zum Beispiel
eine Konstante je Seite) legt die Chat-Sitzung fest; Stufe 1 baut keines auf Verdacht.

## Oberfläche

### Neues Modul `api/oberflaeche/kampagne.py`

Eigenes Wörterbuch `TEXTE` (Deutsch und Englisch), in `__init__.MODULE_MIT_TEXTEN` angehängt.

**Seite `GET /oberflaeche/plan/kampagne/{kid}`** (Menüpunkt „Kampagnenplan“ bleibt aktiv):

```
‹ Zurück zum Plan

Winteraktion                            [wartet auf dein Ja]
01.12.2026 bis 24.12.2026

Kernbotschaft   Jetzt vorbestellen, an den Feiertagen entspannt abholen.
Anlass          Feiertage
Ziel            Mehr Vorbestellungen
Zielgruppe      Kontakte aus Sales: kontaktiert, geantwortet (alle Arten)
                84 Kontakte, davon 51 mit Newsletter-Einwilligung, 33 ohne
Kanäle          Newsletter · Video · Sales

[Kampagne bestätigen]  [Ablehnen]  [Neu planen lassen]
Bestätigen versendet nichts und bestellt nichts.

Beiträge (3)
Do 03.12.  Newsletter  Adventsbrief                Vorschlag
           sagt: Gutschein fürs Frühstück                        [Streichen]  ▸ Bearbeiten
Do 10.12.  Sales       Persönlich ansprechen       Vorschlag
           sagt: die 33 ohne Einwilligung anrufen                [Streichen]  ▸ Bearbeiten
Mi 16.12.  Video       Kurzfilm aus der Backstube  Vorschlag
           sagt: 30 Sekunden, hochkant                           [Streichen]  ▸ Bearbeiten

▸ Beitrag hinzufügen
▸ Kampagne bearbeiten
```

- Die drei Entscheidungsknöpfe stehen im Stand `vorschlag`.
- In `in_planung` steht „Der Agent plant gerade.“, darunter klein „Nicht warten: so bestätigen“ und
  „Ablehnen“.
- In `geplant` und `laeuft` stehen „Läuft“ bzw. „Abschließen“, „Neu planen lassen“ und „Absagen“. Gibt es
  dort offene Vorschläge (nachgereicht), steht zusätzlich „Offene Vorschläge bestätigen (n)“.
- „Neu planen lassen“ klappt ein Feld auf: „Was soll anders werden?“ (freiwillig, geht in `wunsch`).
- Steht ein `wunsch` an der Kampagne, zeigt der Steckbrief ihn als Zeile „Dein Wunsch“.
- Leere ausgeschriebene Felder werden als „steht noch nicht fest“ gezeigt, nicht ausgelassen.
- „Streichen“ setzt den Beitrag auf `abgesagt` (vorhandener Weg `plan_aendern`). Abgesagte Beiträge stehen
  ausgegraut am Ende.
- „Bearbeiten“ je Beitrag: Datum, Titel, „sagt“ (Notiz), wie im Kalender.
- „Beitrag hinzufügen“: Datum (im Zeitraum), Art (alle sieben), Titel, „sagt“. Legt als Betreiber an
  (`geplant`).
- „Kampagne bearbeiten“: Name, Ziel, Kernbotschaft, Anlass, Kanäle (Ankreuzfelder), Zielgruppe, bei `sales`
  Stufen (Ankreuzfelder) und Art, Von, Bis.
- Zahlen zur Zielgruppe nur bei `zielgruppe = sales`. Sind sie nicht lesbar, steht ein Satz statt der Zahlen,
  die Seite bleibt.
- Jeder Schritt prüft Zugang, CSRF und dass die Kampagne zur gewählten Firma gehört (wie `plan.py`).

**Schreibende Wege**

- `POST /oberflaeche/plan/kampagne/{kid}/entscheiden` (Feld `wahl`)
- `POST /oberflaeche/plan/kampagne/{kid}/aendern`
- `POST /oberflaeche/plan/kampagne/{kid}/beitrag`
- Streichen und Bearbeiten eines Beitrags nutzen den vorhandenen Weg `/oberflaeche/plan/aendern` mit einem
  neuen versteckten Feld `zurueck_kampagne`, das nach dem Speichern auf die Kampagnenseite zurückführt (nur
  eine gültige UUID wird angenommen).

### Änderungen an `api/oberflaeche/plan.py`

- Oben ein Bereich **„Wartet auf dich“**: Kampagnen im Stand `vorschlag` (Name als Verweis, Zeitraum, Zahl der
  Beiträge, Knopf „Ansehen“) und darunter die Zahl einzelner Vorschläge ohne Kampagne im gezeigten Monat.
  Wartet nichts, steht der bisherige Satz.
- „Wartet auf dich“ nennt außerdem Kampagnen in `geplant` oder `laeuft`, die offene Vorschläge haben („n neue
  Vorschläge“).
- Kampagnen-Karten: Name ist ein Verweis auf die Kampagnenseite; unter dem Zeitraum steht die Kernbotschaft
  (gekürzt), wenn vorhanden. Stand `vorschlag` als Chip „wartet auf dein Ja“. Die Statuswahl auf der Karte
  entfällt; entschieden wird auf der Kampagnenseite. Der Weg `POST /oberflaeche/plan/kampagne/status` bleibt
  bestehen, nimmt aber nur noch `laeuft` und `abgeschlossen` an (`K_STATUS` bleibt gleich der API-Liste, der
  vorhandene Test dazu bleibt gültig; die Auswahl ist eine eigene, kleinere Liste).
- Ein Eintrag im Kalender, der zu einer Kampagne gehört, behält „Bestätigen“ und „Absagen“. Einzeln
  bestätigen ist erlaubt; die Kampagne wartet trotzdem weiter auf ihr Ja.
- Kalender: neuer Reiter „Sales“; ein Eintrag mit Kampagne zeigt deren Namen als Verweis.
- `ARTEN`, `K_STATUS`, Texte entsprechend ergänzt. Die zwei Formulare bleiben (Notweg, bis der gemeinsame
  Chat steht). Das Formular „Neuer Eintrag“ kennt die Art „Sales“.

### `daten.py`, `__init__.py`, `huelle.py` (geteilte Dateien, nur anfügen)

- `daten.py`: `kampagne`, `kampagne_aendern`, `kampagne_entscheiden`, `kampagne_beitrag`,
  `zielgruppe_zahlen` am Ende des Plan-Abschnitts (hinter `kampagne_status`), nicht am Dateiende.
- `__init__.py`: Import von `kampagne`, vier Routen direkt hinter den vorhandenen Plan-Routen (heute Zeilen 63
  bis 66), Eintrag in `MODULE_MIT_TEXTEN`. Nicht am Dateiende: dort haben `cc/mk-loeschen` und
  `cc/mk-lange-videos` schon angefügt.
- `huelle.py`: ein benannter CSS-Block `/* mk-kampagnenplan */` am Ende von `STIL` (Steckbrief als zweispaltige
  Liste, Zeile eines Beitrags, Bereich „Wartet auf dich“). Zwei Geschwister-Zweige haben dort ebenfalls
  angefügt; den Konflikt löst die Koordination beim Zusammenführen.

## Tests (alle mit erfundenen Daten, kein Modell, keine echte Datenbank)

- `tests/test_kampagnen_api.py` erweitern: neue Pult- und Agent-Routen gegen `FalscheDB`, Formprüfungen
  (Kanäle, Stufen, Längen), `geplant` setzt `vorschlag`, Zielgruppen-Route vor `/{kid}`.
- `tests/test_plan_api.py`: Art `sales`, Feld `kampagne` beim Anlegen.
- `tests/test_fakten_api.py` (oder die vorhandene Datei zu den Fakten): `zielgruppe_zahlen` baut das SQL nur
  aus festen Listen; unbekannte Stufe wird abgelehnt; kein Name im Ergebnis.
- Neu `tests/test_oberflaeche_kampagne.py`: Seite in allen Ständen, Entscheiden (drei Wahlen), Ändern,
  Beitrag hinzufügen, Streichen mit Rückweg, fremde Firma, CSRF, Zahlen nicht lesbar, Englisch.
- `tests/test_oberflaeche_plan_marke.py`: „Wartet auf dich“, Verweise, Reiter „Sales“.
- Werkzeuge: Test neben den vorhandenen Werkzeug-Tests (Aufruf der richtigen Route, Hausstil, leerer Name).
- `verify_103.sql` über `scripts/migration_probe.py` gegen ein Wegwerf-Postgres.
- Gesamtlauf: `python -m pytest spaces/marketing -q` grün.

## Zum Ausrollen nötig (macht die Koordination mit dem Ja des Betreibers)

1. Erst die Probe gegen die echte Datenbank in ROLLBACK (`migration_probe` mit 103 und `verify_103`), dann
   Migration 103.
2. Neustart der Marketing-API (Seite und Routen), von marketing-claw und des Telegram-Arbeiters (neue
   Werkzeuge, neuer Auftragstext), **alle drei zusammen**. Läuft der alte Auftragstext gegen die neue API,
   meldet er „geplant“, obwohl die Kampagne auf das Ja wartet.
3. Kein Schritt in Sales nötig.

Reihenfolge: erst die Migration, dann die Dienste. Die neue API liest die neuen Spalten; vor der Migration
gestartet, schlägt das Lesen der Kampagnen fehl.

## Übergabe an die Sales-Sitzung (nicht Teil dieses Baus)

- Die alte Seite `/marketing/plan` zeigt die Art `sales` als „Sonstiges“ und den Stand `vorschlag` als Rohwert.
  Zwei Zeilen in `ui_plan.py` (`ARTEN`, `KAMPAGNEN_STATUS`) würden das beheben.
- Der Morgen-Bericht nennt Sales-Schritte schon, auch unbestätigte: `plan_anstehend` liefert Vorschläge mit
  ihrem Stand, und der Bericht zählt sie als „Vorschläge“. Das ist das bestehende Verhalten für alle Arten und
  bleibt in Stufe 1 so. Ein eigener Satz („Schritte für dich aus Kampagnen“, nur bestätigte) wäre Sache von
  Sales.
- Die Aussagen über `ui_plan.py` und den Morgen-Bericht sind am 08.12. im Betriebs-Checkout nachgelesen
  (`spaces/sales-claw/sales-mcp/ui_plan.py:21-23, 133, 203-204` und `server.py` um Zeile 6216). Im Worktree ist
  das Submodul leer.
- Später: Ein bestätigter Sales-Schritt legt Wiedervorlagen an; Sales wählt beim Versand nach Stufe aus;
  Abgleich der Stufen mit den Phasen aus `enrichment.pipeline`.

## Entscheide der bauenden Sitzung (nicht vom Betreiber vorgegeben)

- Weg A (Tabellen erweitern).
- Stand `vorschlag` für Kampagnen; `geplant` gibt es nur über das Ja.
- Ein Planer: Der Agent im Chat legt nur an, geplant wird vom Kampagnen-Arbeiter.
- Neue Spalte `wunsch` (Worte des Menschen beim Anlegen und bei „Neu planen lassen“).
- Der Agent schreibt nur aus, solange die Kampagne `in_planung` ist.
- „Neu planen lassen“ sagt offene Vorschläge ab.
- Nachgereichte Vorschläge in `geplant` und `laeuft` sind erlaubt und stehen unter „Wartet auf dich“.
- Einzelnes Bestätigen im Kalender bleibt möglich.
- Unbestätigte Sales-Schritte erscheinen im Morgen-Bericht als Vorschlag (bestehendes Verhalten).
- Die Migration wird an einem Wegwerf-Postgres geprobt, nicht an der echten Datenbank.
- Zahlen zur Zielgruppe zählen Archivierte nicht mit.

## Abstimmung mit der Koordination (08.12.2026)

Die Koordination hat den Entwurf gelesen und zugestimmt, mit Auflagen, die oben eingearbeitet sind: Platz der
Werkzeuge und Routen in den geteilten Dateien, Bedingungen für das Wegwerf-Postgres, gemeinsamer Neustart der
drei Dienste, Test für „der Arbeiter sieht nur `in_planung`“. Die Bremse in `kampagnen_runde` ist ihre
Empfehlung; der Betreiber hat am 08.12. entschieden, dass Stufe 1 mit der Bremse gebaut wird.
- Streichen je Beitrag statt einer Abwahlliste beim Bestätigen.
- Stufen sind `leads.status`; Art ist `firma`, `person` oder alle.
- Die zwei Formulare bleiben als Notweg.
- Kein Chat-Format im Code, nur die benannte Schnittstelle.

## Nachtrag 09.12.: Absagen sagt auch bestätigte Beiträge ab

Entscheidung des Betreibers am 09.12., wörtlich: „Ja, mit absagen“ (auf die Frage: „Soll das Absagen einer
Kampagne auch ihre schon bestätigten Beiträge absagen?“).

Wer eine Kampagne ablehnt oder absagt, sagt damit alle ihre Beiträge in `vorschlag`, `geplant` und `verschoben`
ab; das gilt für `kampagne_entscheiden('ablehnen')` und für `kampagne_status(…, 'abgesagt')`. Erledigte Beiträge
bleiben stehen, und die Antwort nennt in `abgesagt` die Zahl aller dabei abgesagten Beiträge. Hat die Kampagne
bestätigte Beiträge, fragt die Seite vorher nach und nennt deren Zahl („Ja, Kampagne absagen“).

Umgesetzt in Migration 109 (`db/109_kampagne_absagen_alles.sql`, Probe `db/verify_109.sql`); 103 bleibt
unverändert. Unverändert bleiben `neu_planen` (sagt nur Vorschläge ab, bestätigte Beiträge bleiben) und
`erledigt`. Der Hinweis „Bestätigte Beiträge stehen noch im Kalender“ bleibt für Kampagnen, die vor dieser Regel
abgesagt wurden.

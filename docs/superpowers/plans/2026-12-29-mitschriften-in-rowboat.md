# Mitschriften in Rowboat (Schritt 1) – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Jede fertig ausgewertete, nicht gesperrte Mitschrift aus Sales liegt als Notiz unter `knowledge/Mitschriften/<Art>/`, mit Knöpfen zu Bericht, Handbuch und einer eigenen Anmerkung.

**Aufbau:** Der Taktgeber in Sales schreibt freigegebene Mitschriften (ohne Wortlaut) in eine kleine Tabelle. Ein Lauf am Mini-PC liest sie mit der vorhandenen Lese-Rolle und schreibt Notizen. Die App zeigt Bericht und Handbuch als Blatt aus Sales über Rowboats Fläche; Rowboat kennt nur Kennungen.

**Technik:** Python 3 (Sales mit psycopg, Lauf mit psql über Docker), PostgreSQL 16, Electron (CommonJS, `node --test`), React/TypeScript (vitest).

**Entwurf:** `docs/superpowers/specs/2026-12-29-mitschriften-und-meetings-design.md` (vom Betreiber freigegeben). Schritt 2 (Termine) bekommt einen eigenen Plan.

## Gilt für alle Aufgaben

- Öffentliche Repos: keine Namen von Personen, Kunden, Läden oder Marken, keine Rechnernamen, Adressen oder Schlüssel in Code, Tests, Doku, Commit-Texten. „Betreiber“ schreiben, Testdaten erfinden.
- Conventional Commits, letzte Zeile `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Dateien einzeln stagen. Kein Push, kein Merge, kein Stash, kein Zweigwechsel, keine Hooks umgehen.
- Nichts installieren. Nie `.env`-, Schlüssel- oder Anmeldedateien öffnen. Keine echte Datenbank, kein ssh, kein Modell-Aufruf.
- Protokoll nennt nur Zahlen, gekürzte Kennungen und Fehlertypen, nie Titel, Namen, Arten oder Pfade.
- Kein Wortlaut in Rowboat: keine Segmente, Zitate, Bilder, Painpoints, keine Stimmung.
- Schalter `ROWBOAT_MITSCHRIFTEN` (Notizen) und `ROWBOAT_MEETINGS` (Blatt und Knöpfe), beide an nur mit dem Wert `an`. Ohne sie verhält sich alles wie vorher.
- Oberflächentexte deutsch, kurz, mit echten Umlauten. Kommentare nur, wo der Grund nicht im Code steht.
- `erzeugt_von` dieser Notizen ist genau `rowboat-mitschriften`; `schluessel` ist `termin_mitschriften.id` (UUID, klein geschrieben).

## Worauf besonders zu achten ist

1. Dieselbe Rubrik, derselbe Tag, derselbe Titel zweimal: zwei Notizen, die ältere behält ihren Namen, auch wenn später eine dritte dazukommt (Aufgabe 3).
2. Titel mit `/`, `:`, Emoji, `[[…]]`, `@rowboat`, E-Mail-Adresse oder 300 Zeichen: gültiger Dateiname auf Windows, kein Link, kein Agentenbefehl (Aufgabe 3).
3. Eine Rubrik, die „Anmerkungen“ heißt: sie darf nie in den Ordner der eigenen Anmerkungen schreiben (Aufgabe 3).
4. Zwischen Anzeigen und Klick wurde die Mitschrift gelöscht: das Blatt zeigt den Satz von Sales, nicht „nicht erreichbar“ (Aufgaben 2, 4).
5. „Anmerkung schreiben“ nach Titel- oder Artwechsel: es öffnet sich die alte Anmerkung, keine zweite (Aufgabe 5).

---

### Aufgabe 1: Ausnahmen vor der ersten Notiz

**Dateien:**
- vibemind-os: `spaces/marketing/claw/wissen_lauf.py:25` und Kopftext, Test `spaces/marketing/claw/tests/test_wissen_lauf.py`
- Fork `apps/x`: `packages/core/src/knowledge/knowledge_index.ts`, neuer Test `packages/core/src/knowledge/knowledge_index.test.ts`

**Liefert:** beide Läufe übergehen jeden Ordner `Mitschriften` (ohne Groß-/Kleinschreibung) in jeder Tiefe, auch `_konflikte/Mitschriften/…` und `Mitschriften/Anmerkungen/…`.

- [ ] Test Python: eine `.md` unter `Mitschriften/Kurse/`, `Mitschriften/Anmerkungen/` und `_konflikte/Mitschriften/Kurse/`, die den Firmennamen nennt, ist kein Kandidat; dieselbe Datei unter `Notizen/` bleibt einer. Erst rot sehen.
- [ ] `SPERRORDNER` um `"mitschriften"` ergänzen.
- [ ] Test TypeScript: `buildKnowledgeIndex()` enthält keine Datei aus diesen drei Ordnern, aber weiter `Themen/x.md` unter `other`. WorkDir wie in `version_history.test.ts` umbiegen. Erst rot sehen.
- [ ] In `scanDirectoryRecursive` (neben der Quarantäne) Ordner dieses Namens auslassen; Kommentar nennt den Grund (Titel und Pfad gingen sonst an ein Modell).
- [ ] Prüfen und im Bericht nennen: welche weiteren Hintergrundläufe in `packages/core/src/knowledge` lesen das ganze Wissen und geben Inhalt an ein Modell? Findet sich einer, der Notizen mit Frontmatter `erzeugt_von` oder `mitschrift` liest: gleich ausnehmen, mit Test.
- [ ] Tests und `tsc` grün, je Repo ein Commit.

### Aufgabe 2: Sales stellt bereit

**Dateien (Sales):**
- Neu: `db/rowboat-mitschriften.sql`, `sales-mcp/rowboat_mitschriften.py`, `sales-mcp/tests/test_rowboat_mitschriften.py`
- Ändern: `sales-mcp/termin_takt.py` (`SCHRITTE`), `sales-mcp/ui_mitschriften.py`, `sales-mcp/ui_kurs.py`, `sales-mcp/ui.py` (nur Hilfsfunktion), `docker-compose.yml` (`sales-termine`), `.env.example`, `.github/workflows/tests.yml`, `docs/06_DSGVO.md`, `docs/03_RUNBOOK.md`, Test `tests/test_ui_mitschriften.py`

**Liefert:**
- Tabelle `<schema>.rowboat_mitschriften`: `mitschrift_id uuid primary key references termin_mitschriften(id) on delete cascade`, `titel text not null`, `beginn timestamptz not null`, `art text not null`, `inhalt jsonb not null`, `handbuch boolean not null default false`, `stand text not null`, `aktualisiert_am timestamptz not null default now()`. Eigenes Skript nach dem Muster `db/angebot-versand.sql` (`-v schema=…`, eine Transaktion, wiederholbar, Rechte für `sales_app`: select, insert, update, delete; in `sales_test` dazu truncate). Es bricht ab, wenn `schema` weder `sales` noch `sales_test` ist.
- `inhalt` hat genau diese Schlüssel: `kurzfassung: str`, `entscheidungen: [str]`, `zusagen_eigene: [{text, datum}]`, `zusagen_andere: [{text, datum}]`, `naechste_schritte: [{text, datum}]`, `offene_fragen: [str]`, `themen: [{thema, inhalt}]`, `ideen: [str]`, `beteiligte: [str]`. `datum` ist `JJJJ-MM-TT` oder null.
- `rowboat_mitschriften.abgleichen(jetzt: datetime) -> int` (Zahl der angelegten, geänderten und entfernten Zeilen), `inhalt_aus(auswertung: dict) -> dict`, letzter Schritt `("rowboat", …)` in `SCHRITTE`.
- `GET /mitschriften/blatt?kennung=<uuid>&seite=bericht|handbuch`: liefert dieselbe Datei wie `/mitschriften/bericht` bzw. `/mitschriften/handbuch` zum Lernenden dieser Mitschrift. Unbekannte Kennung, falsche Seite oder fehlende Datei: Fehlerseite 404.

**Regeln von `abgleichen`:**
- Nur mit `ROWBOAT_MITSCHRIFTEN=an` und nur im Schema `sales` oder `sales_test`, höchstens alle zwei Minuten; sonst 0, ohne die Datenbank zu fragen.
- Freigegeben ist: Status `fertig`, `auswertung_json` vorhanden, Rubrik gesetzt. `Unsortiert` zählt erst, wenn es von Hand gesetzt ist oder die Einordnung keine Versuche mehr hat (dieselbe Bedingung wie `_ablage_einordnen`).
- Gesperrt (Zeile entfernen, keine anlegen): `termin_akte.hat_gesperrte(uid)` oder, bei gesetztem `kurs_lead_id`, `kurs_mitschrift.lernender_gesperrt(...)`. Geprüft wird auch jede schon vorhandene Zeile, gleich in welchem Stand ihre Auswertung ist.
- Wirft die Prüfung: keine neue Zeile, die vorhandene bleibt unverändert, die anderen Mitschriften laufen weiter.
- Status `offen` oder `fehler`: vorhandene Zeile bleibt. Status `leer`: Zeile weg.
- Titel wie im Bericht (`titel`, sonst `thema`, sonst „Termin“). `handbuch` nur bei Kursen mit nicht gesperrtem Lernenden und ausgegebener Handbuch-Datei (`kurs_handbuch.pfad`).
- `stand` ist ein Hash über alle ausgelieferten Felder; geschrieben wird nur bei Änderung.

**Kennzeichen:** Bericht, Kursmitschrift und Handbuch werden als gespeicherte Dateien ausgeliefert. Kommt die Anfrage mit dem User-Agent-Zusatz `AGENT_OHNE_RAHMEN` und ist es kein Download, wird beim Ausliefern das erste `<body>` zu `<body class="ohne-rahmen">` und `_seiten_koepfe()` kommt dazu. Die Datei auf der Platte und jede andere Auslieferung bleiben Byte für Byte gleich.

- [ ] Tests zuerst, gegen die Wegwerf-Datenbank: Skript zweimal einspielbar und weist fremdes Schema ab; `inhalt_aus` lässt `painpoints`, `stimmung`, `segment`, `von`, `bis`, `felder`, `einwaende`, `ziele`, `fakten` weg und übersteht fehlende oder kaputte Felder; jede Regel oben ein Test (Schalter aus, Unsortiert, Sperre vor und nach dem Anlegen, Lernender gesperrt, Prüfung wirft bei einer von zweien, Neu-Auswertung über `neu_auswertung` lässt die Zeile stehen, `leer` entfernt sie, Löschen der Mitschrift entfernt sie, zweiter Lauf ändert nichts); Blatt-Route mit und ohne User-Agent, Datei unverändert, 404 auf eigener Seite mit Kennzeichen.
- [ ] Umsetzen, bis alles grün ist.
- [ ] CI spielt das Skript zweimal ein; Compose reicht `ROWBOAT_MITSCHRIFTEN` an `sales-termine`, `.env.example` erklärt den Schalter (leer = aus, nur Basis-Laden).
- [ ] `docs/06_DSGVO.md`: Kopie der Auswertung in Rowboat, wer sie löscht, und als eigener Handgriff beim Löschen auf Kundenwunsch: eigene Anmerkungen unter `Mitschriften/Anmerkungen/` von Hand durchsehen. Runbook: einspielen, einschalten, prüfen, ausschalten.
- [ ] Commits: Tabelle und Abgleich; Blatt-Route und Kennzeichen; Doku.

### Aufgabe 3: Der Lauf, der die Notizen schreibt

**Dateien (vibemind-os, `spaces/rowboat/`):**
- Neu: `geschaeftsdaten/mitschriften.py` (Notiztext, Plan, Ausführen, `main`), `geschaeftsdaten/deploy/rowboat-mitschriften.service` und `.timer`, `tests/test_geschaeftsdaten_mitschriften.py`
- Ändern: `geschaeftsdaten/quelle.py`, `geschaeftsdaten/lauf.py` (`GI_ZEILEN`), `geschaeftsdaten/db/rowboat_leser.sql`, `geschaeftsdaten/db/verify_rowboat_leser.sql`, `geschaeftsdaten/README.md`, die zugehörigen Tests

**Nutzt:** Tabelle und `inhalt` aus Aufgabe 2.

**Liefert:**
- `quelle.Mitschrift(id: str, titel: str, beginn: datetime, art: str, inhalt: dict, handbuch: bool)` und `PsqlQuelle.mitschriften() -> list[Mitschrift]` (liest `sales.rowboat_mitschriften`, wirft `DbFehler`, auch wenn die Tabelle fehlt).
- `mitschriften.abgleich(zeilen: list[Mitschrift], wissen: Path, *, trocken: bool = False, umzuege: int = 5) -> dict[str, int]` mit den Zählern `geschrieben`, `verschoben`, `entfernt`, `unveraendert`, `zurueckgestellt`, `abweichung`.
- Notiz `Mitschriften/<Art>/<JJJJ-MM-TT> <Titel>.md` (Tag in Europe/Berlin). Kopf in dieser Reihenfolge: `erzeugt_von`, `quelle: sales-claw`, `schluessel`, `art`, `titel`, `datum`, `uhrzeit`, bei Handbuch `handbuch: ja`. Werte aus Fremdtext stehen in Anführungszeichen und sind gültiges YAML.
- Text: `# <Titel>`, eine Zeile `Kurse · 28.12.2026, 14:00`, dann nur gefüllte Abschnitte: Kurzfassung, Entscheidungen, Meine Zusagen, Zusagen der Gegenseite, Nächste Schritte, Offene Fragen, Themen (je Thema `### `), Ideen, Beteiligte. Ein Datum steht als `(bis 05.01.2027)` am Ende des Punktes.

**Regeln:**
- Reihenfolge: lesen; dann eigene Dateien entfernen, deren Schlüssel fehlt (ohne Obergrenze, auch eigene Doppel und Konfliktkopien unter `Mitschriften/` und eigene Dateien unter `_konflikte/`); dann `gitignore_pflegen`; dann höchstens fünf Umzüge; dann schreiben. Liefert die Pflege `fremd` oder wirft sie, werden keine Notizen geschrieben oder verschoben (Exit 1).
- `GI_ZEILEN` bekommt `"Mitschriften/"` (ohne führenden Schrägstrich, gilt also in jeder Tiefe).
- Eigene Dateien sind nur solche mit `erzeugt_von: rowboat-mitschriften`; alles andere wird nie überschrieben, verschoben oder entfernt, `Mitschriften/Anmerkungen/` nicht einmal gelesen. Symlinks nie verfolgen. Atomar schreiben. Hilfen aus `ablage.py`, `namen.py`, `termine.py` mitnutzen statt nachbauen.
- Die Art „Anmerkungen“ wird zum Ordner `Anmerkungen (Art)`.
- Fremdtext geht durch `termine._einzeilig`; E-Mail-Adressen werden wie in `termine._name` ersetzt.
- Leere Ordner bleiben liegen.
- `main`: Schalter `ROWBOAT_MITSCHRIFTEN` aus derselben Env-Datei und auf demselben Weg wie `post.stichtag_lesen` (nur dieser Schlüssel); nicht `an` → nichts lesen, nichts ändern, Exit 0. Dieselbe Sperrdatei, `warten_s=60`, ohne Sperre Exit 0. `DbFehler` → nichts ändern, Exit 2. `--trocken` wie die anderen Läufe.
- Timer `OnCalendar=*:02/10`, Dienst sonst wie `rowboat-post-termine.service`.
- Leserecht: `rowboat_leser.sql` gibt `rowboat_leser` select nur auf die Spalten `mitschrift_id, titel, beginn, art, inhalt, handbuch` von `sales.rowboat_mitschriften`, falls es die Tabelle gibt. `verify_rowboat_leser.sql` erlaubt genau diese Spalten nur im Schema `sales`, liest sie als Rolle und stellt fest, dass `sales.termin_mitschriften` nicht lesbar ist.

- [ ] Tests zuerst: Notiz byte-genau gegen einen erwarteten Text; leere Abschnitte fehlen; alle fünf Punkte aus „Worauf besonders zu achten ist“, soweit hier zuständig; Umzug bei neuer Art samt Obergrenze über zwei Läufe; Handänderung wird zurückgesetzt; fremde Datei am Zielpfad bleibt und zählt als `abweichung`; Anmerkung überlebt Artwechsel und Löschen; `.gitignore` fremd → keine Notiz, Löschen läuft trotzdem; zweiter Lauf ohne Änderung schreibt nichts; Schalter aus; `DbFehler`.
- [ ] SQL gegen die Wegwerf-Datenbank: `rowboat_leser.sql` zweimal, dann verify grün; mit einem zusätzlichen `grant select on sales.termin_mitschriften` wird verify rot.
- [ ] Umsetzen, Tests des ganzen Ordners `spaces/rowboat/tests` grün, Commits: Leserecht; Lauf; Dienst und README.

### Aufgabe 4: Das Blatt in der App

**Dateien (App, `electron-app/`):**
- Neu: `meetings-blatt.js`, `meetings-blatt.test.js`
- Ändern: `rowboat-manager.js`, `rowboat-embed-view.js`, `rowboat-direkt-preload.js`, `rowboat-direkt-router.js`, `main.js`, `package.json` (Testliste, Packliste falls vorhanden), betroffene Tests, Beispiel-Einstellungen und Doku dort, wo `ROWBOAT_FREIGABEN` steht

**Liefert:**
- `MEETINGS_ARG = '--vibemind-meetings'`, `MEETINGS_SCHALTER = 'ROWBOAT_MEETINGS'`, `meetingsAn(env, lage)`, `MEETINGS_REGELN`, `meetingsAnsicht(teile)`, `blattZiel(seite, kennung) -> string | null`.
- `featureFlags.vibemindMeetings === true` nur mit dem Argument, sonst fehlt das Feld.
- Kanäle von Rowboat: `meetings:lage` mit `{ seite: 'bericht' | 'handbuch', kennung: <uuid>, lage, flaeche? }` → `{ ok }`; `meetings:aktion` mit `{ aktion: 'in-sales' | 'erneut' }` → `{ ok }`; Push `meetings:stand` mit `{ stand }` aus `KALENDER_STAENDE`.

**Regeln:** Muster ist das Freigabe-Blatt. Hauptrahmen nur `/mitschriften/blatt` mit genau einer gültigen `kennung` und einer erlaubten `seite`, sonst nichts. Bestandteile nur `data:`. Keine Unterrahmen, nichts nach außen. Zustand zu einer Antwort wie bei den Freigaben (4xx und 5xx auf eigener Seite bleiben lesbar). User-Agent-Zusatz wie dort; den Zusatz an einer Stelle halten. Der Rowboat-Kern sieht diese Kanäle nie. Wechselt die Marke oder fehlt der Zugang, schließt das Blatt und meldet das Wort dafür. „In Sales öffnen“ holt den Reiter mit `/mitschriften`, sonst den Reiter selbst. Drei Blätter dürfen nicht dreimal denselben Code bringen: was `freigabenLage` und `meetingsLage` gemeinsam haben, liegt einmal vor.

- [ ] Tests zuerst: erlaubte und abgelehnte Adressen (Kennung keine UUID, doppelte Parameter, fremder Ursprung, `download=1`, `/mitschriften`, kodierter Pfad); Schalter an und aus; ungültige Lage-Meldungen; andere Kennung öffnet neu, spätes „weg“ der vorigen nimmt der neuen nichts weg; Marke gewechselt; Kanäle erreichen den Kern in beiden Modi nie.
- [ ] Umsetzen; ganze Testliste in vier Teilen grün; Commit.

### Aufgabe 5: Rowboat zeigt die Mitschriften

**Dateien (Fork, `apps/x`):**
- Neu: `apps/renderer/src/lib/mitschriften.ts`, `apps/renderer/src/components/mitschrift-kopf.tsx`, `apps/renderer/src/components/mitschrift-blatt.tsx`, je mit Test
- Ändern: `packages/shared/src/ipc.ts`, `packages/shared/src/flags.ts`, `apps/preload/src/preload.ts`, `apps/main/src/ipc.ts`, `kanal-manifest.json` (mit dem vorhandenen Skript erzeugen), `apps/renderer/src/lib/feature-flags.ts` und Typen, `apps/renderer/src/lib/erzeugte-seite.ts`, `hooks/use-seiten-sperre.ts`, `components/erzeugte-seite-hinweis.tsx`, `components/meetings-view.tsx`, `App.tsx`, betroffene Tests

**Nutzt:** Kanäle und Schalter aus Aufgabe 4 (gleiche Namen und Formen), Kopfzeilen aus Aufgabe 3.

**Liefert:**
- `MEETINGS_ENABLED`; `mitschriftAus(frontmatter: string | null): { kennung: string; titel: string; handbuch: boolean } | null` (nur bei `erzeugt_von: rowboat-mitschriften` und gültiger Kennung).
- `anmerkungOeffnen({ kennung, titel, datum }): Promise<string>`: sucht in `knowledge/Mitschriften/Anmerkungen/` die Datei, deren Name auf ` (<erste 8 Zeichen der Kennung>).md` endet; gibt es keine, legt es `<JJJJ-MM-TT> <Titel> (<id8>).md` an mit `---\nmitschrift: <kennung>\n---\n\n# Anmerkungen: <Titel>\n\n` und liefert den Pfad. Der Dateiname ist auf Windows gültig. Eine vorhandene Datei wird nie überschrieben.
- Mitschriften sind immer nur zum Lesen: `rowboat-mitschriften` kommt in `SPERR_ERZEUGER`, ohne den Weg „Trotzdem bearbeiten“; auch die Kopfdaten lassen sich nicht ändern.
- Zeile über der Notiz: Satz „Mitschrift aus Sales, hier nur zum Lesen.“; mit `MEETINGS_ENABLED` dazu die Knöpfe „Bericht öffnen“, „Anmerkung schreiben“ und bei `handbuch` „Handbuch öffnen“.
- `MitschriftBlatt` mit `SalesBlatt`: nimmt den Platz der Notiz ein, links „‹ Mitschrift“, `abgelehnt`: „Diese Seite ist hier nicht mehr abrufbar.“ Wechselt man die Notiz oder den Bereich, ist es zu.
- Liste „Notizen“ in Meetings: liest zusätzlich `knowledge/Mitschriften` ohne `Anmerkungen/`, neue Spalte „Art“ (Ordnername; bei Rowboats eigenen Notizen leer), sortiert nach Tag des Termins, neueste oben, bei gleichem Tag nach Änderungszeit. Der Tag kommt aus dem Dateinamen bzw. dem Datumsordner. Der Anzeigename ist der Titel ohne Datum. Änderungen unter `knowledge/Mitschriften` laden neu; ein fehlender Ordner ist kein Fehler.

- [ ] Tests zuerst: Lesen des Kopfs (fremder Erzeuger, kaputte Kennung, Anführungszeichen im Titel); Anmerkung neu, vorhanden, nach Titelwechsel, Titel mit verbotenen Zeichen; keine Freigabe möglich; Knöpfe mit und ohne Schalter; Blatt meldet Seite und Kennung und beim Schließen „weg“; Liste mit beiden Ordnern, nur einem, keinem; Reihenfolge; Anmerkungen fehlen.
- [ ] Umsetzen; `tsc -b`, `eslint` für geänderte Dateien, vitest für shared, main, server, renderer grün; Commits: Kanäle und Schalter; Notiz und Blatt; Liste.

### Aufgabe 6: Gemeinsam prüfen

- [ ] Eine Kette mit erfundenen Daten: Sales-Tabelle in der Wegwerf-Datenbank füllen, Lauf mit einer Test-Quelle darüber in einen Probeordner schreiben lassen, Zahl der Notizen gleich Zahl der Zeilen; Neu-Auswertung, Artwechsel, Sperre, Löschen nacheinander, je mit Lauf danach.
- [ ] Rowboats Oberfläche und die App gegen einen Probe-Dienst: Notiz öffnen, Bericht, Handbuch, Anmerkung, Liste; Bilder ansehen.
- [ ] Ganze Testsuiten aller vier Repos gegen den Ausgangsstand vergleichen.
- [ ] Gesamtdurchsicht der vier Zweige durch einen frischen Prüfer, dann Diffs und Commit-Texte auf Namen, Adressen, Schlüssel durchsehen.

## Entscheidungen beim Planen

- **Eigene SQL-Datei statt `provision.sql`:** in der echten Datenbank läuft so nur diese eine Tabelle, und andere Läden bekommen sie nie.
- **Endgültig gescheiterte Neu-Auswertung:** die letzte Fassung bleibt in Rowboat stehen („eine Störung löscht nichts“), obwohl Sales den alten Bericht wegräumt. Kommt heraus, dass nichts gesprochen wurde (`leer`), verschwindet die Notiz.
- **Kursmitschrift:** bekommt das Kennzeichen, aber keinen Knopf; der Entwurf nennt nur Bericht und Handbuch.
- **Ein Schalter für beide Seiten:** Sales und der Lauf lesen `ROWBOAT_MITSCHRIFTEN` aus derselben Datei. Ausschalten hält alles an und löscht nichts.

# Termine mit Meeting-Bot in Rowboat (Schritt 2) – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Rowboats „Meetings“ zeigt oben die kommenden Termine aus Sales mit dem Stand des Bots; ein Klick öffnet Akte oder Steuerseite als Blatt aus Sales.

**Aufbau:** Sales liefert eine Liste als JSON. Die App holt sie mit der Anmeldung des Sales-Reiters, merkt sich die Wege und gibt Rowboat nur Kennung, Titel, Zeiten und Stand. Das Blatt ist das vorhandene Meetings-Blatt mit erweiterten Regeln.

**Technik:** Python 3 (Starlette, psycopg), Electron (CommonJS, `node --test`), React/TypeScript (vitest).

**Entwurf:** `docs/superpowers/specs/2026-12-29-mitschriften-und-meetings-design.md`, „Schritt 2: Termine“ (vom Betreiber freigegeben).

## Gilt für alle Aufgaben

- Öffentliche Repos: keine Namen von Personen, Kunden, Läden oder Marken, keine Rechnernamen, Adressen oder Schlüssel in Code, Tests, Doku, Commit-Texten. „Betreiber“ schreiben, Testdaten erfinden.
- Conventional Commits, letzte Zeile `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Dateien einzeln stagen. Kein Push, kein Merge, kein Stash, keine Hooks umgehen.
- Nichts installieren. Nie `.env`-, Schlüssel- oder Anmeldedateien öffnen. Keine echte Datenbank, kein ssh, kein Modell-Aufruf, kein echter Bot.
- Protokoll nennt nur Zahlen, gekürzte Kennungen und Fehlertypen, nie Titel, Namen oder Adressen. Termine werden nirgends gespeichert.
- Rowboat steuert den Bot nie und bekommt nie einen Weg oder Link, nur Kennungen. Gehandelt wird mit den Knöpfen von Sales.
- Schalter ist der vorhandene `ROWBOAT_MEETINGS`. Ohne ihn ist die Seite „Meetings“ wie vorher, samt Google-Liste.
- Oberflächentexte deutsch, kurz, mit echten Umlauten.

**Stand eines Termins** (überall dieselben Wörter):

| Wort | Text in Rowboat |
|---|---|
| `laeuft` | Aufnahme läuft (mit rotem Punkt) |
| `pausiert` | Aufnahme pausiert |
| `wartet` | Bot wartet auf Einlass |
| `kommt` | Bot kommt |
| `ohne-bot` | ohne Bot |
| `kein-link` | kein Meeting-Link |
| `ohne-aufnahme` | ohne Aufnahme |
| `beendet` | Aufnahme beendet |
| `pruefen` | bitte nachsehen (hervorgehoben) |

## Worauf besonders zu achten ist

1. Ein Termin dauert länger als geplant oder läuft über Mitternacht: solange der Bot aufnimmt, bleibt er in der Liste, auch wenn er abgesagt wurde (Aufgaben 1, 3).
2. Pause geklickt, dann bricht die Verbindung ab: das Blatt sagt, dass unklar ist, ob es ankam; „Erneut versuchen“ lädt die Seite und schickt nichts noch einmal ab (Aufgaben 2, 3).
3. „Beitreten“ öffnet das Meeting im Browser, das Blatt bleibt stehen (Aufgaben 1, 2).
4. Der Termin hat begonnen, der Bot ist nicht da: dort steht „bitte nachsehen“, nicht „Bot kommt“ (Aufgabe 1).
5. Der Termin verschwindet zwischen Anzeigen und Klick: ein Satz erklärt es, die Seite bleibt bedienbar (Aufgaben 2, 3).

---

### Aufgabe 1: Sales liefert die Liste

**Dateien (Sales):**
- Neu: `sales-mcp/ui_termin_liste.py`, `sales-mcp/tests/test_ui_termin_liste.py`
- Ändern: `sales-mcp/ui.py` (Route **vor** `ui_termin_live` und `ui_termin`), `sales-mcp/ui_termin.py` (`_kopf`), `tests/test_ui_termin.py`, `docs/03_RUNBOOK.md`

**Liefert:** `GET /termine/kommende.json` hinter `ui._gesichert_seite`, `Cache-Control: no-store`:
`{"eintraege": [{"kennung", "titel", "beginn", "ende", "stand", "ziel"}], "gesamt": int, "unvollstaendig": bool}`
- `kennung`: `uuid5` über die uid mit einem festen, im Modul stehenden Namensraum, klein geschrieben. Nie die uid selbst.
- `titel`: `titel`, sonst `thema`, sonst „Kundentermin“; einzeilig, höchstens 120 Zeichen (Regel wie `ui_freigabe_offen._titel`, einmal vorhanden).
- `beginn`, `ende`: ISO in UTC. `ziel`: `/termine/<uid kodiert>`, bei Status `wartet_auf_einlass` oder `laeuft` mit `/live`.
- Sortiert nach Beginn, höchstens 50 Einträge, `gesamt` zählt alle, `unvollstaendig` ist wahr, wenn etwas fehlt.

**Welche Termine:** Zeilen aus `termin_akten`, die entweder in Aufnahme sind (`wartet_auf_einlass`, `laeuft`, ohne weitere Bedingung) oder nicht abgesagt, noch nicht zu Ende und vor Mitternacht in vier Tagen beginnen (Zeitzone wie `kalender_sicht._zone`).

**`stand_aus(zeile: dict, jetzt: datetime, gesperrt: bool) -> str`, erste Übereinstimmung gilt:**
- In Aufnahme: `ui_termin_live.zustand` entscheidet. `pausiert` → `pausiert`; `notbremse` → `beendet`; jedes „nicht bestätigt“ → `pruefen`; alles andere → `laeuft` bzw. bei `wartet_auf_einlass` `wartet`. Eine noch nicht bestätigte Pause heißt also weiter „Aufnahme läuft“.
- `fertig` → `beendet`; `fehlgeschlagen` → `pruefen`; `ohne_aufnahme` → `ohne-aufnahme`; `kein_link` → `kein-link`.
- `geplant`: `kein_bot` oder `gesperrt` → `ohne-bot`; seit mehr als zwei Minuten begonnen → `pruefen`; sonst `kommt`. `gesperrt` ist `termin_akte.hat_gesperrte(uid)` und wird nur für `geplant` gefragt. Wirft die Prüfung, ist der Stand `pruefen`, und die übrigen Termine kommen trotzdem.

**„Beitreten“:** bekommt in der Akte `target="_blank"`, wie „Meeting öffnen“ auf der Steuerseite.

- [ ] Tests zuerst, gegen die Wegwerf-Datenbank: jede Zeile der Stand-Regeln; Auswahl (gestern begonnen und noch in Aufnahme, abgesagt in Aufnahme, abgesagt geplant, schon zu Ende, letzter und erster Tag außerhalb, Zeitumstellung); 51 Termine; Kennung stabil und ohne uid; uid mit `@`; die Route antwortet JSON, obwohl `/termine/{kennung:path}` alles nimmt; ohne Anmeldung und mit Rolle `kalender` keine Daten; Datenbankfehler ergibt 5xx, nie eine leere Liste.
- [ ] Umsetzen. Runbook: Abschnitt „Termine in Rowboat“ (Schalter liegt in der App, was die Wörter bedeuten, dass die App nichts speichert).
- [ ] Ganze Sales-Testreihe in parallelen Teilen grün. Commits: Liste; „Beitreten“; Doku.

### Aufgabe 2: Die App holt die Liste und öffnet das Blatt

**Dateien (App, `electron-app/`):**
- Neu: `sales-liste.js`, `sales-liste.test.js`, `meetings-termine.js`, `meetings-termine.test.js`
- Ändern: `freigaben.js`, `meetings-blatt.js`, `ansicht-bereich.js`, `rowboat-manager.js`, `rowboat-embed-view.js`, `rowboat-direkt-router.js`, `main.js`, `package.json`, `tests-electron/meetings-beweis.js`, `../.env.example`, betroffene Tests

**Nutzt:** Antwort aus Aufgabe 1.

**Liefert:**
- Kanal `meetings:termine` ohne Eingabe → `{ stand, eintraege: [{ kennung, titel, beginn, ende, stand }], gesamt, unvollstaendig }`; das äußere `stand` aus `KALENDER_STAENDE`, das innere aus der Tabelle oben. Ohne Schalter: `kein-zugang`, leer.
- `meetings:lage` nimmt zusätzlich `seite: 'termin'` mit einer Kennung aus der zuletzt geholten Liste; unbekannt → `{ ok: false }`.
- `meetings:stand` mit `laedt` heißt wie bei den Freigaben auch: Marke oder Zugang haben sich geändert, Liste neu holen.

**Regeln:**
- `sales-liste.js` bekommt aus `freigaben.js`, was beide Listen brauchen (Holen, Runden, gemerkte Wege, Prüfen von Rahmen und Texten, Stand zur Antwort). `FreigabenListe` verhält sich unverändert, ihre Tests bleiben, wie sie sind.
- Ein Eintrag mit unbekanntem Stand, kaputter Zeit, falscher Kennung oder nicht erlaubtem Weg fällt weg, und die Liste ist `unvollstaendig`.
- Hauptrahmen des Meetings-Blatts zusätzlich: `/termine/<ein Abschnitt>` und `/termine/<ein Abschnitt>/live`, mit keinem oder nur den Suchteilen `reiter` und `m`; nicht `kommende.json`, nichts auf `.json`, `.js` oder `.jpg`, keine kodierten Trenner (`KODIERTER_PFAD`).
- Bestandteile zusätzlich, nur GET: `/termine/live.js`, `/static/termin_bilder/bilder.js`, `/termine/<ein Abschnitt>/live.json`, `/bilder.json`, `/bild/<uuid>.jpg`. Weiter keine Unterrahmen, keine Downloads.
- `nachAussen` wie bei den Freigaben (nur https, nie Sales selbst). Links auf andere Seiten von Sales gehen in den Reiter, auch mit kodierten Zeichen im Pfad (`reiterFuerKalender`, wie beim Kalender).
- „In Sales öffnen“ zeigt bei einem Termin dessen Seite im Reiter, bei Bericht und Handbuch weiter `/mitschriften`; klappt das nicht, den Reiter selbst. Dafür bekommt `reiter` den Weg der offenen Wahl.
- „Erneut versuchen“ lädt immer den gemerkten Weg mit GET. Es bleibt bei einem Bereich für alle Seiten des Meetings-Blatts.
- Bei Marken- oder Zugangswechsel gilt für die Terminliste dasselbe wie in `freigabenNeuPruefen`. Der Rowboat-Kern sieht den neuen Kanal in beiden Modi nie.

- [ ] Tests zuerst: erlaubte und abgelehnte Adressen (Haupt- und Bestandteile, POST auf Bestandteile, doppelte Suchteile, zwei Abschnitte, `%2f`, `kommende.json`); Eintragsprüfung; alte Freigaben-Tests unverändert grün; unbekannte und verschwundene Kennung; Wechsel von Termin zu Bericht und zurück mit spätem „weg“; Marke gewechselt; „In Sales öffnen“ je Seite; Kanal erreicht den Kern nie.
- [ ] Umsetzen. `.env.example`: für „In Sales öffnen“ zusätzlich `/termine`, für Kontakte `/kontakte`.
- [ ] Nachweis in echtem Electron (`test:meetings-beweis`) gegen das Ersatz-Sales um Termine erweitern: Liste, Akte, „Kein Bot“ kommt genau einmal an, Steuerseite aktualisiert sich, Pause kommt genau einmal an, Abbruch beim Abschicken und „Erneut versuchen“ schicken nichts zweimal, „Beitreten“ geht nach außen und das Blatt bleibt.
- [ ] Ganze Testliste in parallelen Teilen grün. Commits: gemeinsame Liste; Termine und Blatt; Nachweis.

### Aufgabe 3: Rowboat zeigt die Termine

**Dateien (Fork, `apps/x`):**
- Neu: `apps/renderer/src/hooks/use-sales-liste.ts`, `apps/renderer/src/lib/termine.ts`, `apps/renderer/src/components/termine-abschnitt.tsx`, `termin-blatt.tsx`, `meetings-seite.tsx`, je mit Test
- Ändern: `packages/shared/src/ipc.ts`, `packages/shared/src/flags.ts`, `apps/main/src/ipc.ts`, `kanal-manifest.json` (mit dem vorhandenen Skript), `apps/renderer/src/hooks/use-freigaben.ts`, `components/meetings-view.tsx`, `App.tsx`, betroffene Tests

**Nutzt:** Kanäle aus Aufgabe 2 (gleiche Namen und Formen), `SalesBlatt`, `KeepAliveSection`.

**Liefert:**
- `useSalesListe`: das Verhalten von `useFreigaben` (beim Öffnen, bei Rückkehr, jede Minute, nie zwei Anfragen zugleich, verwerfen bei `laedt`) für beide Listen; `useFreigaben` bleibt mit denselben Tests bestehen.
- `TermineAbschnitt({ onOeffnen, onOpenKalender })` ersetzt mit `MEETINGS_ENABLED` `UpcomingEvents` in `MeetingsView`. `UpcomingEvents` läuft dann gar nicht, liest also auch `calendar_sync` nicht.
- `TerminBlatt({ kennung, onZurueck })`: `SalesBlatt`, links „‹ Meetings“.
- `MeetingsSeite`: Liste oder Blatt nach dem Muster von `TodoSeite`; ein Klick auf „Meetings“ in der Seitenleiste führt vom Blatt zurück. Ohne Schalter nur `MeetingsView`.

**Texte und Darstellung:**
- Überschrift „Kommende Termine“, darunter je Tag „Heute“, „Morgen“, sonst „Do 31.12.“. Zeile: Uhrzeit, Titel, Stand, Pfeil. Ein früher begonnener Termin, der noch läuft, steht unter „Heute“ ganz oben.
- Leer: „Keine Termine mit Kunden oder Lernenden bis <Wochentag, Datum>.“, mit `KALENDER_ENABLED` dazu „Kalender öffnen“.
- Unvollständig: „Die Liste ist gerade nicht vollständig.“
- Der Abschnitt verschwindet nie. Statt der Liste steht je Hindernis (`laedt`, `andere-marke`, `kein-zugang`, `anmelden`, `nicht-erreichbar`, `veraltet`, in dieser Reihenfolge): „Termine werden geladen …“, „Termine gibt es nur bei der Marke, zu der Sales gehört“, „Kein Zugang zu Sales“, „Bitte in Sales anmelden“, „Sales ist nicht erreichbar“, „Dieses Sales kann Termine hier noch nicht zeigen“. Bei den letzten beiden dazu „Erneut versuchen“.
- Blatt bei `nicht-erreichbar`: „Sales ist nicht erreichbar. Hast du gerade Pause, Weiter oder Notbremse gedrückt? Dann ist unklar, ob es ankam. Sieh mit „Erneut versuchen“ nach oder nimm den Bot im Meeting selbst heraus.“
- Blatt abgelehnt: „Dieser Termin steht nicht mehr in der Liste. Unter „Meetings“ siehst du den aktuellen Stand.“
- Der Abschnitt trägt `ph-no-capture`, weil Titel Namen enthalten können.

- [ ] Tests zuerst: jeder Stand mit Text; Tage und Reihenfolge, auch über Mitternacht und am Jahreswechsel; leer, unvollständig, jedes Hindernis; mit Schalter kein Zugriff auf `calendar_sync`, ohne Schalter die alten Tests unverändert; Blatt öffnen, zurück, Klick in der Seitenleiste, Bereich verlassen; Notizenliste und Knopf für die eigene Aufnahme bleiben; Kanalformen in shared.
- [ ] Umsetzen; `tsc -b`, `eslint` für geänderte Dateien, vitest für shared, main, server, renderer grün. Commits: Kanäle; gemeinsamer Abruf; Seite und Blatt.

### Aufgabe 4: Eigene Meeting-Notizen gehen nicht an den Marketing-Lauf

Rowboats eigene Aufnahmen liegen unter `knowledge/Meetings`. Der Wissenslauf im Marketing gäbe sie an ein Modell, sobald darin eine Marke vorkommt. Für Mitschriften ist das ausgeschlossen, hier gilt dasselbe.

**Dateien (vibemind-os):** `spaces/marketing/claw/wissen_lauf.py` (`SPERRORDNER`, Kopftext), `spaces/marketing/claw/tests/test_wissen_lauf.py`

- [ ] Test zuerst: eine Notiz unter `Meetings/2026-01-02/`, die den Firmennamen nennt, ist kein Kandidat; dieselbe unter `Notizen/` bleibt einer.
- [ ] `SPERRORDNER` um `"meetings"` ergänzen, Tests des Ordners grün, Commit.

---

## Danach

Gesamtprüfung über alle vier Repos, dann je Repo neu mit `origin` abgleichen. Im Fork arbeitet zeitgleich eine Sitzung an Speicherfehlern in `App.tsx`; ihre Änderungen gehen beim Zusammenführen vor.

**Eigens zu bestätigen:** Hochladen und Ausrollen. Keine Änderung an der Datenbank, keine neue Einstellung. `ROWBOAT_MEETINGS` ist am PC schon an, die Termine erscheinen also mit dem Ausrollen.

**Reihenfolge:** Sales, dann App und Rowboat-Oberfläche zusammen, dann die Marketing-Datei. Vorher prüfen, ob der Rowboat-Kern der Zentrale wegen der Kanalliste mit muss.

**Am echten Stand zu prüfen:** Am 29.12.2026 stand in Sales kein kommender Termin mit Akte. Liste, „Kein Bot“, Pause und „Beitreten“ lassen sich erst mit einem Termin prüfen, den der Betreiber selbst anlegt.

**Fertig, wenn** Pause und „Kein Bot“ aus Rowboat heraus dasselbe bewirken wie in Sales und ein ausgefallenes Sales nie wie „keine Termine“ aussieht.

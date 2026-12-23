# Ideen verknüpfen, Stufe V1: Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Betreiber kann eine Idee von Hand einordnen, und jedes Ergebnis außerhalb des Ideen-Bereichs erscheint als Karte mit Stand und Knopf „Öffnen“.

**Architecture:** Der Ideen-Dienst (`spaces/ideas/mcp_server.py`) bekommt zwei Werkzeuge und kennt zwei neue Kartenarten; er bleibt die einzige Stelle, die Karten schreibt. Die App zeichnet den Stand aus `metadata` und schickt beim Öffnen nur Dienst und Kennung an den Hauptprozess; nur dieser bildet daraus ein Ziel. Text aus der Datenbank kommt überall als Text auf die Leinwand, nie als HTML.

**Tech Stack:** Python 3.11 (nur Standardbibliothek, unittest/pytest), PostgREST; Electron (CommonJS, `node --test`), kein neues Paket.

**Spec:** `docs/superpowers/specs/2026-12-23-ideen-verknuepfen-design.md` (bindend, samt Abschnitt 9 „Ergebnis V0“, 10 und 11)

## Global Constraints

- Zwei Repos, zwei Arbeitsbäume, gleicher Zweigname `cc/ideen-verknuepfen`:
  - **vos**: Ideen-Dienst, Wurzel dieses Plans. Aufgaben 1 bis 3.
  - **voice**: Arbeitsbaum `../wt-ideen-verknuepfen-voice`, ab `958de73` (Pin von vos master, inhaltsgleich mit dem laufenden Stand). Aufgaben 4 bis 7.
- Kein Push, kein Merge, kein Ausrollen, kein Dienst-Start, kein Zugriff auf eine echte Datenbank, keine Erweiterung der Datenbank. Der Pin von `voice` in vos bleibt unverändert.
- Beide Repos sind öffentlich: „Betreiber“ statt Namen; keine Rechner-, Konto- oder Markennamen, keine Adressen außer `127.0.0.1`. Testdaten erfunden (Stadtfest).
- Sales, das Bestell-Werkzeug und `spaces/marketing` bleiben unberührt.
- Karten schreibt nur der Ideen-Dienst. Die Art `prototyp` schreibt nur `idea_prototyp`; ihr Feld `metadata.auftrag` bleibt.
- Wörter für den Stand der Karte, genau: `laeuft`, `wartet`, `fertig`, `abgebrochen`, `fehler`, `unbekannt`.
- Kein Volltext und keine Adresse in einer Verweis-Karte. Alles, was sich ändert, steht nur in `metadata`.
- Oberflächentexte Deutsch mit echten Umlauten; Kommentare im Stil der Datei.
- Einzeln stagen (`git add <pfad>`), Conventional Commits, letzte Zeile `Co-Authored-By: Claude Code <noreply@anthropic.com>`. Hooks nie umgehen.
- Tests vos: `/c/Users/User/.pyenv/pyenv-win/versions/3.11.0/python -m pytest spaces/ideas/tests -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/verkn-bt`. Tests voice: im Ordner `electron-app` `node --test <datei>`.

## Festlegungen des Plans

1. Das Werkzeug für die Einordnung heißt `bubble_einordnung`. Es setzt `classified_at` mit (V0, Punkt 5) und leert `classification_confidence`. `channels` und `color` bleiben: Der Verteiler liest Kanäle nur bei `auto_classified`.
2. `idea_verweis` nimmt nur die sechs Karten-Wörter. Die Übersetzung aus den Wörtern eines Dienstes gehört dem, der den Stand holt. V1 hat davon nur den Entwurfsdienst; seine Tabelle (`baut` → `laeuft`) steht in der Anzeige, weil `idea_prototyp` weiter dessen Wörter speichert. „Stand holen“ für `konzept` und `video` kommt mit V3, wenn es Lieferanten gibt.
3. `konzept` gehört fest zu `rowboat`, `video` fest zu `werkbank`. Andere Paare werden abgelehnt.
4. `kennung` bei `rowboat` ist der volle Pfad samt `knowledge/`, bei `werkbank` acht Zeichen `[0-9a-f]`.
5. Der Titel zählt nur beim Anlegen. Eine geänderte Fassung zählt wie ein Standwechsel.
6. `unbekannt` ändert `stand_am` nicht: Es zeigt, wie alt das letzte Wissen ist.
7. Dokument-Karten mit unbekannter Art heißen „Dokument“. Ohne Art bleiben sie „White Paper“ wie bisher.
8. „Öffnen“ für `werkbank` führt zum Reiter Sales. Der Sprung auf den einzelnen Auftrag kommt mit V3 (V0, Punkt 6).
9. „Nicht angeboten“ heißt: Die App zeigt Bewerten und Befördern bei `marketing` nicht an. Der Ideen-Dienst lehnt sie nicht ab; ein ausdrücklicher Auftrag geht weiter.

## Review Focus

1. Eine Karte wird zwischen Lesen und Schreiben von jemand anderem geändert: Fremde Felder in `metadata` überleben (Aufgabe 2).
2. Kartendaten aus der Datenbank haben die falsche Form (`metadata` null, `stand` eine Zahl, `stand_am` kein Datum): Die Karte erscheint, ohne Knopf oder Datum, das Raster bricht nicht (Aufgabe 6).
3. Eine Kennung versucht auszubrechen (`..`, `\`, `%2e`, `http://…`, Steuerzeichen): kein Schreiben, kein Öffnen (Aufgaben 2 und 5).
4. Titel oder Text enthält `<img src=x onerror=…>` oder schließt ein Textfeld: Er erscheint wörtlich (Aufgabe 4).
5. Der Betreiber wechselt von einer Marketing-Idee zu einer anderen: Bewerten ist sofort wieder da, und eine späte Antwort der alten Idee ändert nichts (Aufgabe 7).

---

### Task 1: Einordnung von Hand (vos)

**Files:**
- Modify: `spaces/ideas/mcp_server.py` (Werkzeugliste nach `bubble_update`, `CHANGE_WRITE_TOOLS`, `_call_tool`)
- Modify: `spaces/ideas/KARTEN.md` (kurzer Abschnitt „Einordnung“)
- Modify: `spaces/ideas/tests/test_mcp_server.py` (Werkzeugliste Z. 74, Schreibliste Z. 1392)
- Test: `spaces/ideas/tests/test_einordnung.py`

**Interfaces:**
- Produces: Werkzeug `bubble_einordnung(bubble_id: str, einordnung: str)`; `_bubble_einordnung(arguments) -> dict` mit `{"bubble_id", "einordnung"}` (`einordnung` ist `""`, wenn leer gesetzt). Konstante `BUBBLE_CATEGORIES = ("marketing", "crowdfunding", "code_project", "research", "general")`.

- [ ] **Step 1: Tests schreiben.** `_request` wird durch eine Attrappe ersetzt, die Aufrufe mitschreibt. Fälle:
  - `einordnung="marketing"` ergibt genau ein `PATCH` auf `ideas` mit `params == {"id": "eq.b0b1e001", "parent_id": "is.null"}` und dem Körper `category="marketing"`, `auto_classified is False`, `classification_confidence is None`, `classified_at` als ISO-Zeit mit Zeitzone, nicht älter als eine Minute. Der Körper hat genau diese vier Schlüssel.
  - `einordnung=""` schreibt `category=None` und sonst dasselbe.
  - `"Marketing"`, `"werbung"`, `None`, `3`, fehlend: `ToolError` mit `invalid_arguments`, kein Aufruf.
  - zusätzliches Argument: `invalid_arguments`, kein Aufruf.
  - leere Antwort der Datenbank: `ToolError("bubble_not_found")`.
  - `aenderung_id` ist im Schema und in `CHANGE_WRITE_TOOLS`.
- [ ] **Step 2: Fehlschlag sehen.** `… -m pytest spaces/ideas/tests/test_einordnung.py -q` → FAIL.
- [ ] **Step 3: Umsetzen.** Schema mit `enum: ["", *BUBBLE_CATEGORIES]`, `additionalProperties: False`. Beschreibung nennt: setzt die Einordnung von Hand, leer nimmt sie weg, der Klassifizierer lässt sie danach in Ruhe, es entstehen keine Versand-Entwürfe. Prüfung mit `_only_arguments` und `_durable_id`.
- [ ] **Step 4: Ganze Ideen-Suite grün**, `KARTEN.md` ergänzen.
- [ ] **Step 5: Commit** `feat(ideen): Einordnung einer Idee von Hand setzen`.

### Task 2: Verweis-Karten `konzept` und `video` (vos)

**Files:**
- Modify: `spaces/ideas/mcp_server.py` (`FORMAT_NAMES`, `_card_format`, `_card_short`/`_card_read`, `_document_write`, `_prototyp_beschreibung`, Werkzeugliste, `CHANGE_WRITE_TOOLS`, `_call_tool`, `SERVER_VERSION` → `1.4.0`)
- Modify: `spaces/ideas/KARTEN.md` (Abschnitt „Verweise“)
- Modify: `spaces/ideas/tests/test_mcp_server.py`, `spaces/ideas/tests/test_prototyp_karte.py` (unbekannte Art: neue Erwartung)
- Test: `spaces/ideas/tests/test_idea_verweis.py`

**Interfaces:**
- Consumes: `_prototyp_metadata`, `_karte_lesen`, `_first_row`, `_eine_zeile`, `_ADRESSE_IM_TEXT`, `_only_arguments`, `_durable_id`.
- Produces: Werkzeug `idea_verweis(bubble_id, art, dienst, kennung, stand, titel, fassung?)` → `{"bubble_id", "karte", "art", "stand", "angelegt": bool, "geschrieben": bool}`. Konstanten `REFERENCE_KINDS = {"konzept": "rowboat", "video": "werkbank"}`, `REFERENCE_STATES = ("laeuft", "wartet", "fertig", "abgebrochen", "fehler", "unbekannt")`. `_card_format` liefert zusätzlich `"konzept"`, `"video"`, `"dokument"`.
- `metadata` einer Verweis-Karte: `{"width": 320.0, "height": 220.0, "art", "dienst", "kennung", "stand", "stand_am", "fassung"?}`; `stand_am` ist ISO-Zeit in UTC oder `None`.

**Regeln:**
- Kennung der Karte: `uuid.uuid5(uuid.NAMESPACE_URL, f"vibemind:verweis:{bubble_id}:{art}:{kennung}").hex`.
- `kennung` für `rowboat`: beginnt mit `knowledge/`, endet auf `.html`, höchstens 400 Zeichen; kein leerer Teil, kein Teil, der mit einem Punkt beginnt, keines der Zeichen `\ : * ? " < > | %`, keine Steuer- oder Richtungszeichen, keine einzelnen Surrogate. Für `werkbank`: `[0-9a-f]{8}`.
- `titel`: Pflicht, einzeilig gemacht, Adressen darin durch `…` ersetzt, höchstens 200 Zeichen. `fassung`: ganze Zahl 1 bis 9999, kein `bool`.
- Fester Text: `konzept` → „HTML-Konzept in Rowboat zu dieser Idee.“, `video` → „Video-Auftrag der Werkbank zu dieser Idee.“
- Anlegen: Idee muss es geben (`bubble_not_found`); Lage `x` 720 (`konzept`) und 1080 (`video`), `y` −300. `stand_am` = jetzt, bei `unbekannt` `None`.
- Auffrischen: nur wenn `stand` oder eine mitgegebene `fassung` abweicht, sonst `geschrieben: False` und kein `PATCH`. Der Körper enthält **nur** `metadata`: gelesene Felder, darüber die neuen. Bei `unbekannt` bleibt das alte `stand_am`.
- Gegen gleichzeitiges Schreiben: `PATCH` mit `id=eq.…` **und** `updated_at=eq.<gelesen>`. Kommt keine Zeile zurück: einmal neu lesen und wiederholen, danach `ToolError` mit `idea_verweis_conflict`. `_karte_lesen` liefert dafür auch `updated_at`.
- Liegt unter der Kennung eine Karte mit anderer Art, anderer Idee oder ohne `node_type` `dokument`: `idea_verweis_conflict`, nichts geschrieben.
- Scheitert das Anlegen, weil es die Karte inzwischen gibt, wird sie gelesen und aufgefrischt.
- `idea_document` überschreibt Verweis-Karten nicht (`idea_document_conflict`). `_prototyp_beschreibung` lässt sie aus und zählt sie nicht als ausgelassen.
- Anzeige: `FORMAT_NAMES` bekommt „Konzept“, „Video“, „Dokument“. `umfang` einer Prototyp- oder Verweis-Karte ist der Stand für Menschen: `läuft`, `wartet`, `fertig`, `abgebrochen`, `Fehler`, `unbekannt`, mit Fassung `fertig · Fassung 2`; `baut` zählt als `läuft`, alles andere und Fehlendes als `unbekannt`.

- [ ] **Step 1: Tests schreiben**, mit einer kleinen Datenbank-Attrappe wie in `test_idea_prototyp.py` (`class Datenbank`). Je Regel oben mindestens ein Fall, ausdrücklich:
  - anlegen; zweiter Aufruf gleich → `geschrieben False`, genau ein Schreibvorgang insgesamt; Standwechsel → `PATCH`-Körper hat nur den Schlüssel `metadata`, `title` und `content` der Karte unverändert, `kartenstand` vor und nach dem Wechsel gleich;
  - fremdes Feld `bewertung` in `metadata` überlebt; ändert sich die Karte zwischen Lesen und Schreiben, überlebt auch das neue Feld; ändert sie sich jedes Mal, kommt `idea_verweis_conflict`;
  - `unbekannt` nach `fertig` → altes `stand_am`; `unbekannt` beim Anlegen → `None`;
  - abgelehnt ohne jeden Aufruf: `prototyp`, `folien`, `konzept` mit `werkbank`, Stand `baut`, Kennungen `knowledge/../x.html`, `knowledge/a%2e.html`, `http://127.0.0.1/x.html`, `knowledge/x.md`, `knowledge//x.html`, `knowledge/.x/a.html`, `ABCDEF12`, `fassung` `True` und `0`;
  - keine Adresse: Titel `Siehe http://127.0.0.1:8181/abc` → in Titel, Text und `metadata` kommt weder `://` noch `127.0.0.1` vor;
  - Befördern-Tor: Eine `konzept`-Karte zählt nicht als White Paper.
- [ ] **Step 2: Fehlschlag sehen.**
- [ ] **Step 3: Umsetzen.**
- [ ] **Step 4: Ganze Ideen-Suite und `spaces/_contract/tests` grün**, `KARTEN.md` ergänzen (Felder, Regeln, Festlegungen 2 bis 7).
- [ ] **Step 5: Commit** `feat(ideen): Verweis-Karten fuer Konzept und Video`.

### Task 3: Zeitpunkt und Fassung an der Prototyp-Karte (vos)

**Files:**
- Modify: `spaces/ideas/mcp_server.py` (`_auftrag_zeigen`, `_prototyp_inhalt`, `_prototyp_auffrischen`, `_prototyp_bestellen`)
- Modify: `spaces/ideas/KARTEN.md` (Felder der Prototyp-Karte)
- Test: `spaces/ideas/tests/test_idea_prototyp.py`

**Interfaces:**
- Produces: `metadata` der Prototyp-Karte trägt zusätzlich `stand_am` (ISO-Zeit UTC) und `fassung` (ganze Zahl, 0 = noch keine). `auftrag`, `stand` und die Wörter des Dienstes bleiben.

**Regeln:** `stand_am` wird nur neu gesetzt, wenn sich `auftrag`, `stand` oder `fassung` ändert. Ein Nachsehen ohne Änderung schreibt weiterhin nichts. Eine Karte aus der Zeit davor (ohne die Felder) bekommt sie beim nächsten Nachsehen. Antwortet der Dienst ohne brauchbare `fassung` (keine ganze Zahl ab 0, `bool`), gilt die Antwort als `entwurfsdienst_invalid_response`. `bewertung_veraltet` ändert sich dadurch nie.

- [ ] **Step 1: Tests** für jede Regel; zweimal nachsehen bei gleichem Stand → kein `PATCH`, auch wenn dazwischen Zeit vergeht.
- [ ] **Step 2: Fehlschlag sehen.** **Step 3: Umsetzen.** **Step 4: Ideen-Suite und `spaces/entwurf/tests` grün.**
- [ ] **Step 5: Commit** `feat(ideen): Prototyp-Karte zeigt Zeitpunkt und Fassung`.

### Task 4: Text auf der Leinwand geschützt einsetzen (voice)

**Files:**
- Modify: `electron-app/renderer/universe_canvas.js` (`renderNode`, `getNodeContent`)
- Modify: `electron-app/renderer/rich_content_renderer.js` (vier Stellen mit `innerHTML`: Empfehlung, Hinweise, Position, Actions)
- Modify: `electron-app/renderer/format-renderer.js` (`_renderInto`, `openFormatPanel`: Formatname, Fehlertext, rohes JSON)
- Modify: `electron-app/renderer/mermaid-layout.js` (`securityLevel: 'strict'`)
- Test: `electron-app/leinwand-text.test.js`; in `package.json` an `test:unit` anhängen

**Interfaces:**
- Produces: `fillNodeContent(contentEl, data, doc)` in `UniverseCanvas` ersetzt `getNodeContent`; es baut Elemente und setzt `value`, `textContent`, `href`, `src`. Klassen und Aufbau bleiben gleich (`textarea`, `.link-input`, `.link-preview`, `img`, `.image-placeholder`, `.whitepaper-preview`, `.feature-content`, `.node-text`).

**Regeln:** Eine Link-Vorschau bekommt `href` nur für `http:` und `https:`, sonst steht die Adresse als Text ohne `href`. Ein Bild wird nur mit `http:`, `https:` oder `data:image/` gezeigt (nicht `data:image/svg+xml`), sonst der Platzhalter.

- [ ] **Step 1: Tests.** Eine kleine DOM-Attrappe, bei der das Setzen von `innerHTML` mit Text aus den Kartendaten den Test scheitern lässt. Für `note`, `link`, `image`, `whitepaper`, `feature` und eine unbekannte Art mit `</textarea><img src=x onerror=alert(1)>` und `"><script>alert(1)</script>`: Der Text kommt wörtlich in `value`/`textContent` an, es entsteht kein `img`- oder `script`-Element daraus. Link `javascript:alert(1)` hat kein `href`. Dasselbe für die vier Stellen des `RichContentRenderer` und die drei des Formatfelds. Eine Prüfung am Quelltext: in den drei Dateien steht kein `innerHTML` mehr mit `${`, außer dem SVG von Mermaid.
- [ ] **Step 2: Fehlschlag sehen.** **Step 3: Umsetzen.**
- [ ] **Step 4:** `node --test leinwand-text.test.js card-view.test.js mermaid-graph.test.js format-kanban.test.js canvas-positions.test.js` grün.
- [ ] **Step 5: Commit** `fix(leinwand): Text der Karten nie als HTML einsetzen`.

### Task 5: Ergebnis öffnen, Seite des Hauptprozesses (voice)

**Files:**
- Create: `electron-app/ergebnis-oeffnen.js`
- Modify: `electron-app/main.js` (IPC neben `app:open-external`), `electron-app/preload.js`, `electron-app/rowboat-manager.js`
- Test: `electron-app/ergebnis-oeffnen.test.js`; in `package.json` an `test:unit` anhängen

**Interfaces:**
- Produces:
  - `zielVon(dienst, kennung, env = process.env)` → `{ art: 'adresse', url }`, `{ art: 'wissen', pfad }`, `{ art: 'space', space: 'sales' }` oder `null`.
  - `wissenPfadPruefen(pfad)` → der Pfad oder `null` (Regeln wie `kennung` für `rowboat` in Aufgabe 2).
  - `ergebnisOeffnen({ dienst, kennung }, wege)` → `Promise<{ success: boolean, error?: string }>`; `wege = { adresse(url), wissen(pfad), space(id) }`. Wirft nie.
  - `RowboatManager.wissenOeffnen(pfad)` → `Promise<boolean>`.
  - Preload: `window.vibemind.ergebnisOeffnen(dienst, kennung)`; IPC-Kanal `app:ergebnis-oeffnen`.

**Regeln:**
- `entwurf`: Kennung `[a-z0-9]{16}` → `http://127.0.0.1:<port>/<kennung>/`; Port aus `ENTWURF_AUSLIEFERUNG_PORT` (1 bis 65535), sonst 8181. Öffnet der System-Browser über `external-link.js`.
- `rowboat`: `bringRowboatToFront()`, dann `rowboatManager.wissenOeffnen(pfad)`. Das prüft den Pfad noch einmal, wartet höchstens 15 s auf die fertig geladene Ansicht, fragt `workspace:stat` (`kind === 'file'`, kein `isSymlink`) und schickt `rowboat:open-note` wie `_notizOeffnen`. Ein neuer Aufruf löst einen wartenden ab. Gemeinsames mit `_notizOeffnen` wird geteilt, dessen Verhalten bleibt.
- `werkbank`: Kennung `[0-9a-f]{8}` → Reiter `sales` über `handleSpaceNavigation({ target_space: 'sales' })`; gibt es ihn nicht, `success: false`.
- Fehlersätze Deutsch, ohne Pfad und Adresse: „Dieses Ergebnis lässt sich nicht öffnen.“, „Die Datei gibt es in Rowboat nicht mehr.“, „Der Reiter ist nicht eingerichtet.“

- [ ] **Step 1: Tests:** jede Regel; abgewiesen werden `entwurf` mit `../../x`, `ABCDEFGH12345678`, 15 Zeichen; `rowboat` mit `knowledge/../a.html`, `/etc/a.html`, `knowledge/a.md`, `knowledge/a%2e.html`; unbekannter Dienst; `__proto__`; keine Zeichenkette. `wissenOeffnen`: geladen, erst später geladen, nie geladen, Datei fehlt, Verknüpfung, Ansicht inzwischen neu, zweiter Aufruf gewinnt.
- [ ] **Step 2: Fehlschlag sehen.** **Step 3: Umsetzen.**
- [ ] **Step 4:** `node --test ergebnis-oeffnen.test.js konzept-notiz.test.js rowboat-manager-direkt.test.js rowboat-embed-view.test.js preload-sandbox.test.js external-spaces.test.js` grün.
- [ ] **Step 5: Commit** `feat(ideen): Ergebnis einer Karte beim zustaendigen Dienst oeffnen`.

### Task 6: Karte mit Stand und „Öffnen“ (voice)

**Files:**
- Modify: `electron-app/renderer/card-view.js`, `electron-app/renderer/styles/card-view.css`
- Test: `electron-app/card-view.test.js`

**Interfaces:**
- Consumes: `window.vibemind.ergebnisOeffnen(dienst, kennung)` aus Aufgabe 5; `metadata` aus Aufgaben 2 und 3.
- Produces: `verweisOf(row)` → `null` oder `{ dienst, kennung, stand, standText, fassung, am }`; `cardShort` und `cardRead` tragen es als `verweis` (nur wenn nicht `null`). `board(doc, { onOeffnen })` nimmt den Weg für Tests entgegen.

**Regeln:**
- Arten `prototyp`, `konzept`, `video` sind Verweise. Bei `prototyp` ist `metadata.auftrag` die Kennung des Dienstes `entwurf`.
- `FORMAT_NAMES`: „Prototyp“, „Konzept“, „Video“, „Dokument“. Unbekannte Art einer Dokument-Karte: „Dokument“; ohne Art: „White Paper“.
- `standText`: `läuft`, `wartet`, `fertig`, `abgebrochen`, `Fehler`, `unbekannt`; `baut` → `läuft`; alles andere → `unbekannt`.
- Karte: Stand oben rechts (`kv-stand kv-stand-<stand>`), darunter Zeile „Fassung 2 · 23.12. 16:05“ (Teile nur, wenn vorhanden; Fassung ab 1; Ortszeit), Knopf „Öffnen“. Bei `unbekannt` und bekanntem Zeitpunkt: „zuletzt 23.12. 16:05“. Leseansicht: dasselbe im Kopf.
- Der Knopf öffnet das Ergebnis und nicht die Leseansicht, auch mit Enter und Leertaste. Ohne brauchbare Kennung gibt es keinen Knopf. Bei `prototyp` ist er nur mit Fassung ab 1 oder Stand `fertig` an, sonst aus mit dem Grund „Noch keine Fassung“. Schlägt das Öffnen fehl, steht der Satz aus der Antwort auf der Karte (`role="status"`), kein Dialog.
- `kv-leer` bekommt eine Verweis-Karte nie.

- [ ] **Step 1: Tests** für jede Regel, dazu die Formen aus „Review Focus“ 2: `metadata` `null`, `stand` `7`, `stand_am` `"gestern"`, `fassung` `"2"`, `kennung` ein Objekt.
- [ ] **Step 2: Fehlschlag sehen.** **Step 3: Umsetzen.**
- [ ] **Step 4:** `node --test card-view.test.js bubble-bar.test.js bewertung-panel.test.js` grün.
- [ ] **Step 5: Commit** `feat(ideen): Karten zeigen Stand und Knopf zum Oeffnen`.

### Task 7: Marketing-Ideen ohne Bewerten und Befördern (voice)

**Files:**
- Modify: `electron-app/renderer/universe_canvas.js` (`_loadBubbleRow`, `setBubble`, `leaveBubble`), `electron-app/renderer/bubble-bar.js`, `electron-app/renderer/index.html` (Bewertungsfeld und Reiter `#eval-toggle`)
- Test: `electron-app/bubble-bar.test.js`, `electron-app/card-view.test.js` (Leinwand), `electron-app/bewertung-panel.test.js`

**Interfaces:**
- Produces: `UniverseCanvas.category` (`string | null`); `_loadBubbleRow` fragt `select=id,category,metadata`; das Ereignis `vibemind:bubble-row` trägt die Zeile wie bisher. `plan(env)` in `bubble-bar.js` liest `env.category`.

**Regeln:**
- `category === 'marketing'`: Knopf „Bewerten“ aus mit dem Grund „Marketing-Ideen werden nicht bewertet und nicht befördert“ (Regel der Leiste: abgeschaltet mit Grund, nie entfernt). Reiter `#eval-toggle` verborgen, ein offenes Bewertungsfeld schließt, `toggleEvalPanel` öffnet nicht, gezeichnete To-dos verschwinden.
- Jede andere Einordnung, auch leer oder noch nicht geladen: genau wie heute.
- Beim Wechsel der Idee ist `category` sofort `null`. Eine späte Antwort der alten Idee ändert nichts.
- Ändert sich die Einordnung bei offener Idee, folgt die Leiste mit der nächsten Abfrage (alle 5 s), in beide Richtungen.
- Zusammenfassung und White Paper bleiben.

- [ ] **Step 1: Tests** für jede Regel; die Entscheidung im Bewertungsfeld liegt als reine Funktion in `bewertung-panel.js` (`angeboten(category) -> boolean`) und wird dort geprüft.
- [ ] **Step 2: Fehlschlag sehen.** **Step 3: Umsetzen.**
- [ ] **Step 4:** `node --test bubble-bar.test.js card-view.test.js bewertung-panel.test.js bewertung-panel-mirofish.test.js` und danach `npm run test:unit` grün (Dateien, denen ohne `node_modules` nur ein Modul fehlt, mit dem Stand `958de73` vergleichen).
- [ ] **Step 5: Commit** `feat(ideen): Marketing-Ideen ohne Bewerten und Befoerdern`.

## Zum Ausrollen gehört (nicht Teil dieses Plans)

Beide Zweige zusammenführen, den Pin von `voice` anheben, den Ideen-Dienst dort neu laden, wo er läuft, die App neu starten. Jeder Schritt braucht ein eigenes Ja des Betreibers.

# Entwurf: Custom Space mit eigenem MCP-Server und Agenten (Stufe 6)

Stand 2026-12-03. Entwurf zur Entscheidung, nichts davon ist gebaut.
Baut auf dem Custom-Space-Entwurf vom 2026-12-01 auf (Stufen 1-5; Zweig `cc/space-coding`,
`spaces/coding/CUSTOM_SPACE_ENTWURF.md`). Probe-Space: „Belege und Kosten“ (`belege_und_kosten`, läuft als v2).

## Warum

Betreiber will einen gebauten Space per Chat (und später Sprache) benutzen. Heute (Stufe 5) ruft das Gehirn die
Schnittstelle des Space **direkt** auf, nur mit genauen Ereignisnamen, ohne Agent und ohne Modell. Das will Betreiber
nicht: Ein Space soll wie die übrigen Spaces **über OpenFang** laufen, mit **MCP-Werkzeugen** und einem **eigenen
Agenten**. Und das soll nicht von Hand nachgerüstet werden, sondern **Teil der Pipeline** sein, die aus einem
Auftrag einen Space macht.

Betreiber, 2026-12-03 (sinngemäß): Die MCP-Werkzeuge und der Agent werden als letzte Aufgabe in der Coding Engine
mitgebaut, wenn ein Auftrag zum Space wird. Danach wird das Gehirn mit den neuen Fähigkeiten trainiert und
evaluiert, dass die Anfragen dort ankommen. Dazu gehören das Ausrollen und dass die App den Space richtig anzeigt.

## Ziel: die ganze Pipeline

1. **Bauen** (Engine, Form `space`): App, Seite, Vertrag wie heute, **plus als letzte Aufgabe** ein eigener
   MCP-Server des Space und eine Agenten-Beschreibung samt Beispielsätzen und Prüffällen.
2. **Prüfen**: Abnahme und App-Test wie heute, **plus** Prüfung des MCP-Servers gegen den Vertrag.
3. **Befördern** (Knopf, Betreiber-Ja): Gitea, Abbild, Container wie heute, **plus** MCP-Server läuft mit,
   Agent entsteht in OpenFang, das Gehirn kennt den Space als Ziel seines Agenten.
4. **Trainieren**: Das Gehirn lernt aus den Beispielsätzen, Anfragen an diesen Space zu erkennen.
5. **Evaluieren**: Die Prüffälle müssen beim Agenten des Space ankommen; das Ergebnis steht auf der Seite.
6. **Anzeigen**: Die App zeigt den Space lesbar und ohne Überdeckung.

Fertig heißt: Betreiber tippt im App-Chat „Erfasse einen Beleg …“, die Anfrage geht über das Gehirn an den Agenten
von „Belege und Kosten“ in OpenFang, von dort über dessen MCP-Werkzeug an die App, der Beleg liegt in der
Datenbank des Space, und die Antwort kommt im Chat an. Das Gehirn spricht die App dabei nie selbst an.

## Nicht-Ziele

- Keine Änderung an `config/space_agent_registry.yml` und an den Agenten bestehender Spaces.
- Kein Agent, der seine Werkzeuge selbst aufruft (der Agent-Starter bleibt mit `--safe-mode`, siehe unten).
- Kein Sprachweg in dieser Stufe (der Chat reicht; Sprache folgt demselben Weg später).
- Stufe 5 wird nicht ausgebaut; ihr Direktweg wird abgelöst (siehe „Stufe 5“).

## Anti-Ziele (wäre ein Fehlschlag, auch wenn es technisch läuft)

- Das Gehirn oder ein Agent kann über einen Space mehr tun, als dessen Vertrag erlaubt.
- Erzeugter Text (Beschreibung, Antworten des Space) gelangt ungeprüft als Anweisung in einen Prompt.
- Jeder neue Space verlangt einen Neustart von OpenFang oder Handarbeit in Config-Dateien.
- Eine schreibende Anfrage (Beleg erfassen) läuft ohne getippten Satz von Betreiber.

## Rahmen

- OpenFang läuft am PC (127.0.0.1:4200), Custom Spaces auf der VM (Tailnet-Adresse, Plätze 6201-6203).
- Neustarts von Gehirn, OpenFang und App macht nur die Koordination mit Betreiber-Ja.
- Öffentliches Repo: keine echten Namen, Adressen, Schlüssel.
- Abo-Aufrufe nur mit Betreiber-Zahl; Tests laufen ohne Netz und ohne Abo.
- Höchstens 3 Custom Spaces gleichzeitig (wie heute).

## Was es heute gibt

- **Werkzeugaufrufe bestehender Spaces („Weg 2“):** Agenten in OpenFang rufen ihre MCP-Werkzeuge nicht selbst
  auf; der Agent-Starter läuft mit `--safe-mode`, das MCP abschaltet (`spaces/desktop/UEBERARBEITUNG.md`,
  Registry-Notiz). Stattdessen schickt das Gehirn feste Aufrufe `tools/call` an OpenFang `POST /mcp` mit dem Kopf
  `X-OpenFang-Agent-Id` (`brain/the_brain/core/capability_targets.py`, `McpExecutor`); OpenFang prüft die
  Werkzeugliste des Agenten und leitet an den MCP-Server weiter.
- **MCP-Server in OpenFang:** von Hand in `openfang/openfang.vibemind.toml` eingetragen, meist stdio über
  `scripts/mcp_mit_env.py`; Werkzeugnamen `mcp_<server>_<werkzeug>`. OpenFang kennt auch `sse`/`http` mit `url`.
- **Agenten:** `scripts/sync_openfang_agents.py` erzeugt sie aus der Registry; die Werkzeugliste kommt aus
  `mcp_tools`. Es gibt keine Zusatzdatei für Agenten.
- **Stufe 5:** `brain/the_brain/core/custom_spaces.py` liest die Liste `gehirn` aus `custom-spaces.json`,
  erkennt nur genaue Sätze `custom.<id>.<verb> {json}` und ruft über `custom_space_ziel.py` direkt die
  Schnittstelle. `ziel()` ist als Haken für Stufe 6 markiert.
- **Training und Prüfung:** `POST /api/cortex/route/train`, `/api/cortex/classify/train`, Beispielsätze in der
  Registry und `core/beispielsaetze.py`; Prüfläufe mit `intent_validation/run_intent_tests.py` (Fälle `cat*.json`).
- **Engine, Form `space`:** Aufgaben Server/API, Seite, VERTRAG (`space.vertrag.json`), TEST, DEPS, VERIFY.
- **Befördern** (`custom_space._ablauf`): Gitea, Abbild auf der VM, Container, `/health`, dann
  `custom-spaces.json` mit den Listen `spaces`, `app`, `gehirn`.
- **App:** Electron (`electron-app/external-spaces.js`, Zweig `cc/custom-spaces` der Hülle) bettet die Seite
  ein. Beobachtet 2026-12-03: Die 3D-Kugel liegt über dem Formular, Überschriften sind dunkel auf dunkel
  (die Seite hat keinen eigenen Hintergrund).

## Wege, die erwogen wurden

**Wie entstehen die MCP-Werkzeuge?**
- A: Die Engine liefert nur eine Beschreibung der Werkzeuge; ein fester, gemeinsamer MCP-Server macht daraus
  Aufrufe der Schnittstelle. Einheitlich und sicher, aber jedes Werkzeug ist genau ein Aufruf der Schnittstelle.
- **B (gewählt von Betreiber, 2026-12-03): Jeder Space bringt seinen eigenen MCP-Server mit**, den die Engine als
  letzte Aufgabe baut. Damit kann ein komplexer Space Werkzeuge haben, die mehr sind als ein einzelner Aufruf
  (mehrere Schritte, eigene Logik). Preis: erzeugter Code zwischen OpenFang und App; darum strengere Prüfung
  und Grenzen (unten).

**Wer ruft die Werkzeuge auf?**
- Der Agent selbst (Agent-Starter ohne `--safe-mode`): verworfen; der Weg ist nicht im Betrieb, und ein Modell
  mit freier Werkzeugwahl im Kontext erzeugter Texte ist das größere Risiko.
- **Gewählt (meine Wahl, folgt der bestehenden Entscheidung „Weg 2“): Das Gehirn fragt den Agenten, welcher
  Aufruf nötig ist, und schickt diesen Aufruf als festen `tools/call` über OpenFang im Namen des Agenten.**
  OpenFang prüft die Werkzeugliste des Agenten; nur so erreicht ein Aufruf den MCP-Server des Space.

**Wie kommt OpenFang an die MCP-Server auf der VM?** (nach Prüfung des OpenFang-Quellcodes)
- Ein Eintrag je Space in der OpenFang-Config: verworfen, OpenFang liest Config-Server nur beim Start
  (`config_reload.rs:229`, `kernel.rs:4370-4377`); jeder neue Space bräuchte einen Neustart.
- Eine feste Brücke als Config-Eintrag: verworfen aus demselben Grund; OpenFang liest die Werkzeugliste eines
  verbundenen Servers nur einmal (`kernel.rs:6167-6169`), neue Spaces kämen erst nach einem Neustart an.
- **Gewählt (meine Wahl): je Space eine OpenFang-Integration.** Integrationen lassen sich zur Laufzeit
  verbinden und trennen (`/api/integrations/reload`, `kernel.rs:6341-6460`), unterstützen `http`/`sse` mit
  Kopfzeilen aus OpenFangs eigenem Schlüsselspeicher (`config.rs:1529-1535`). Der Agent entsteht ebenfalls
  zur Laufzeit (`POST /api/agents` mit `manifest_toml`, `routes.rs:87`) und bleibt über Neustarts erhalten.
  Damit braucht ein neuer Space weder einen Neustart von OpenFang noch Handarbeit in Config-Dateien.

## Der Entwurf

### 1. Bauen: letzte Aufgabe der Engine „WERKZEUGE“

Für Aufträge der Form `space` kommt nach VERTRAG und vor TEST eine Aufgabe dazu. Sie erzeugt im Projekt:

- `src/mcp.js` - der MCP-Server des Space. Er läuft im selben Prozess wie die App, `src/server.js` leitet
  `POST /mcp` an ihn (MCP als JSON-RPC über HTTP, von Hand, ohne Bibliothek). Jedes Werkzeug ruft die App nur
  über deren eigene Schnittstelle auf `127.0.0.1` auf. Kein Zugriff auf Datenbank-Zugangsdaten außer über die
  App, kein Netz nach außen.
- `space.agent.json` - die Agenten-Beschreibung:
  - `name` (Anzeigename), `auftrag` (zwei, drei Sätze, was der Agent für Betreiber tut),
  - `werkzeuge`: Liste der Werkzeugnamen, die der Agent nutzen darf (nur eigene),
  - `beispielsaetze`: je Werkzeug mindestens 5 deutsche Sätze, wie Betreiber es sagen würde,
  - `gegenbeispiele`: mindestens 5 Sätze, die **nicht** zu diesem Space gehören,
  - `prueffaelle`: Satz → erwartetes Werkzeug (für die Evaluierung; mindestens 2 je Werkzeug).
- Werkzeuge: Jede Fähigkeit des Vertrags ist mindestens ein Werkzeug mit gleichem Namen und gleichen Parametern.
  Zusätzliche, zusammengesetzte Werkzeuge sind erlaubt, müssen aber im Vertrag als Fähigkeit stehen
  (mit `writes`), damit Gehirn, Prüfung und Freigabe sie kennen.

### 2. Prüfen

Der feste Prüfer der Form `space` (`space_form`) wird erweitert:
- `space.agent.json` ist gültig, nennt nur Werkzeuge des eigenen Vertrags, hat die Mindestzahlen an Sätzen.
- In der Sandbox startet der MCP-Server; `tools/list` liefert genau die Werkzeuge des Vertrags (Namen,
  Parameter, `writes` als Hinweis); jedes lesende Werkzeug wird einmal aufgerufen und antwortet; schreibende
  Werkzeuge werden gegen die Test-Datenbank der Sandbox einmal aufgerufen.
- Grenzen werden geprüft: Antwortgröße höchstens 64 KB, Zeitgrenze je Aufruf 20 s.
- Der App-Test bleibt wie heute (Seite).
Erst wenn das grün ist, ist der Auftrag beförderbar.

### 3. Befördern

`custom_space._ablauf` bekommt nach „Container läuft, `/health` grün“ diese Schritte:
1. MCP-Server im Container antwortet (`tools/list` stimmt mit dem Vertrag überein). Er hört auf der
   Tailnet-Adresse unter dem Weg `POST /mcp` derselben App, also auf dem Port ihres Platzes (6201-6203);
   kein zweiter Port, keine neue Firewall-Regel, keine Änderung am Container (Nachtrag bei der Planung, meine
   Wahl). `http` im verschlüsselten Tailnet.
   **Ohne Schlüssel in dieser Stufe** (Nachtrag bei der Planung, meine Wahl): OpenFang nimmt Schlüssel für
   Integrationen (`INTEGRATION_*`) nur über seine Schlüsselseite von Hand an, nicht über die API
   (`routes.rs:14105`). Der MCP-Weg ist damit so geschützt wie die App heute (nur im Tailnet erreichbar).
   Ein Schlüssel je Space ist ein eigener Folgeschritt.
2. `custom-spaces.json` bekommt je Space: `mcp` (Adresse und Port) und `agent` (die bestätigte Beschreibung).
3. OpenFang-Integration `custom-<id>` anlegen: Vorlage `custom-<id>.toml` (`admission = "admitted"`,
   Transport `http`) in einen eigenen Vorlagen-Ordner außerhalb des Repos schreiben, dann
   `POST /api/integrations/add` (OpenFang liest die Vorlagen-Ordner dabei neu und verbindet sofort,
   `kernel.rs:6353-6359`). Der Ordner kommt einmal in `[extensions] template_dirs` (Koordination, ein Neustart).
4. Agent `space-<id>` per `POST /api/agents` anlegen (Modell ohne Ausweich-Modell,
   `mcp_servers = ["custom-<id>"]`). Die Werkzeugliste nennt **jeden vollen Namen**
   (`mcp_custom_<id>_<werkzeug>`; OpenFang vergleicht genau, `kernel.rs:7408`). Eine neue Fassung mit anderen
   Werkzeugen schreibt den Agenten neu (gehört dazu). `X-OpenFang-Agent-Id` ist die Kennnummer des Agenten,
   nicht sein Name; das Gehirn schlägt sie nach wie `McpExecutor` heute.
5. Das Gehirn nimmt den Space als Ziel seines Agenten auf, **zur Laufzeit** (siehe 5. Training).
6. Training und Evaluierung (unten).
Vor dem Befördern zeigt die Seite Betreiber die Agenten-Beschreibung (Name, Auftrag, Werkzeuge mit „schreibt“),
er bestätigt sie mit dem Befördern. Erzeugter Text kommt nur so in einen Prompt.

„Space entfernen“ nimmt alles in umgekehrter Reihenfolge zurück (Gehirn-Ziel, Agent, OpenFang-Integration,
Container). Die Daten bleiben wie heute.

### 4. Gehirn: Ziel, Ablauf eines Chat-Satzes

- Erkennen: Das Gehirn ordnet einen Satz einem Custom Space zu (gelernt aus den Beispielsätzen).
- Fragen: Es fragt den Agenten `space-<id>` über OpenFang, welcher Aufruf nötig ist (Antwort als JSON:
  Werkzeug und Parameter, oder „nachfragen“ mit einer Rückfrage an Betreiber). Weil der Agent mit `--safe-mode`
  die Werkzeugschemata nicht selbst sieht, gibt das Gehirn ihm die Werkzeugliste mit (Name, Zweck, Parameter,
  „schreibt“) - genau die, die Betreiber beim Befördern bestätigt hat, sonst keinen erzeugten Text.
- Prüfen: Das Gehirn prüft die Antwort gegen den Vertrag (Werkzeug erlaubt, Parameter vollständig und vom
  richtigen Typ). Schreibende Werkzeuge nur, wenn der Satz getippt war (wie heute).
- Aufrufen: fester `tools/call` an OpenFang `/mcp` mit `X-OpenFang-Agent-Id: space-<id>`.
- Antworten: Das Ergebnis geht als Daten (nicht als Anweisung) an den Agenten zurück, der daraus den
  Antwortsatz für Betreiber formt; höchstens ein Werkzeugaufruf je Satz in dieser Stufe.
- Kosten: zwei Agent-Aufrufe je Chat-Satz (Aufruf wählen, Antwort formen).

### 5. Training

Heute legt `SpaceRoutingHead` seine Liste der Spaces beim Start fest (`space_routing_head.py:124`), und
Training für einen unbekannten Space läuft still ins Leere (`:216`; ebenso `event_routing_head.py:492`).
Darum (meine Wahl): Die Routing-Köpfe des Gehirns bekommen einen Weg, einen Custom Space **zur Laufzeit**
aufzunehmen und wieder zu entfernen (samt gespeichertem Zustand); das baut die Gehirn-Sitzung. Bis das steht,
braucht jede Beförderung einen Gehirn-Neustart durch die Koordination.

Nach dem Befördern trainiert der Dienst das Gehirn mit `beispielsaetze` (Ziel: der Space). `gegenbeispiele`
werden nicht trainiert (der Trainings-Endpunkt kennt nur positive Ziele), sie dienen nur der Evaluierung
(meine Wahl). Beim Entfernen wird der Space samt seinem Mittelpunkt aus den Routing-Köpfen gelöscht; ein
„Zurücktrainieren“ gibt es nicht.

### 6. Evaluierung

Direkt nach dem Training laufen die `prueffaelle` nur bis zur Zuordnung (welcher Space, welches Werkzeug),
ohne Werkzeugaufruf und ohne Abo, im Format von `intent_validation`. Schwelle: alle Fälle eines lesenden
Werkzeugs und mindestens 90 % insgesamt treffen; kein Gegenbeispiel landet beim Space. Ergebnis steht auf der
Seite des Space. Liegt es unter der Schwelle, bleibt der Space erreichbar über die Seite, aber das Gehirn leitet
Chat-Sätze noch nicht an ihn weiter (Zustand „Gehirn: nicht frei“). Ein Durchlauf mit echtem Werkzeugaufruf
(Ende-zu-Ende) läuft nur mit Betreiber-Ja.

### 7. Anzeige in der App

- Seite: Die Engine-Aufgabe „Seite“ setzt einen eigenen, deckenden Hintergrund und lesbare Kontraste (dunkles
  VibeMind-Thema); der Prüfer prüft das (Hintergrund nicht durchsichtig, Kontrast der Überschriften).
- App: Solange ein Custom Space angezeigt wird, zeichnet die Hülle keine 3D-Kugel über dessen Seite. Das baut
  die Sitzung der Hülle.

### 8. Stufe 5

Der Direktweg (`custom_space_ziel.py`, genaue Sätze) wird für Custom Spaces mit Agent abgeschaltet. Er bleibt nur
für die Seite des Space selbst, falls sie über das Gehirn handelt; sonst wird er entfernt. (Entscheidung beim Bau.)

## Wer macht was

- Coding-Space (diese Sitzung): Engine-Aufgabe, Prüfer, Befördern (inkl. Integration und Agent in OpenFang),
  Training und Evaluierung anstoßen.
- Gehirn-Sitzung: Ziel „Custom-Space-Agent“, Ablauf eines Chat-Satzes, Zusatzdatei, Aufnahme zur Laufzeit,
  Training/Evaluierung.
- Hülle-Sitzung: Anzeige ohne Kugel.
- Koordination: Merge, Neustarts.

## Dem Bauer überlassen

- Sprache und Bibliothek des MCP-Servers im Container (muss offline testbar sein).
- Genaue Form der Zusatzdatei des Gehirns und des Agenten-Manifests.

## Entschieden von Betreiber

- 2026-12-03: Jeder Space bringt seinen eigenen MCP-Server mit (Weg B).
- 2026-12-03 („Ja, automatisch“): Das Befördern legt Integration und Agent in OpenFang automatisch an (über die
  OpenFang-API, ohne Neustart). Das Ja zum Befördern deckt diesen Schritt; „Space entfernen“ nimmt beides
  automatisch zurück. Andere Änderungen an OpenFang brauchen weiter ein eigenes Ja.

## Von mir festgelegt (bitte beim Lesen prüfen)

- Werkzeuge ruft das Gehirn über OpenFang im Namen des Agenten auf („Weg 2“), der Agent nicht selbst.
- Je Space eine OpenFang-Integration statt einer Brücke oder eines Config-Eintrags.
- MCP über `http` im Tailnet, in dieser Stufe ohne Schlüssel (OpenFang nimmt Integrations-Schlüssel nur von Hand).
- Die Routing-Köpfe des Gehirns lernen neue Spaces zur Laufzeit; bis dahin Gehirn-Neustart je Beförderung.
- Gegenbeispiele nur für die Evaluierung; Entfernen löscht den Space aus dem Gehirn.
- Schwelle der Evaluierung: alle Fälle lesender Werkzeuge, mindestens 90 % insgesamt, kein Gegenbeispiel.
- Ende-zu-Ende-Lauf mit echtem Werkzeugaufruf nur mit Betreiber-Ja.

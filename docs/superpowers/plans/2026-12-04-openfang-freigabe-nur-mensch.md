# Plan: Interne Freigaben in OpenFang entscheidet nur ein Mensch

- **Stand:** 04.12.2026. Nur Plan. Kein Code, kein Neustart, nichts im Betrieb geändert.
- **Anlass:** Entscheidung des Betreibers vom 04.12.2026. Alles, was nach außen geht oder Geld kostet, wird in
  Sales › Freigaben freigegeben. Interne Schritte in Agentenläufen (Werkzeug ausführen, Dateien schreiben, Plan
  zulassen) sollen über die eingebaute Freigabe von OpenFang laufen. Voraussetzung: Kein Agent und kein Dienst
  darf sich selbst freigeben können.
- **Quellen:** OpenFang-Fork, Commit `c9014ae` (Kopf von `origin/main` am 04.12.). Alle Zeilenangaben ohne
  Pfadpräfix beziehen sich auf `openfang/crates/`. Sales: Zweig `feat/stufe-1-fundament`, Kopf `67e00ea`.
- **Ergebnis in einem Satz:** Sales prüft den Menschen und unterschreibt seine Entscheidung. OpenFang nimmt eine
  Zustimmung nur noch mit gültiger Unterschrift an. Ein Abholer am PC trägt die wartenden Freigaben nach Sales und
  die unterschriebenen Entscheidungen zurück, kann aber selbst nichts zustimmen.

---

## 1. Befund: Welche Freigabe-Wege es heute gibt

OpenFang hat zwei getrennte Freigabe-Systeme und dazu Chatbefehle in den Kanälen.

### 1a. Werkzeug-Freigabe (alt, `approval_manager`)

| | Was | Beleg |
|---|---|---|
| **Wer löst aus** | Die Agentenschleife, wenn ein Werkzeug auf der Liste `require_approval` steht (Vorgabe: nur `shell_exec`) oder ein schreibendes Integrations-Werkzeug ist. | `openfang-runtime/src/tool_runner.rs:177-209`, `openfang-kernel/src/kernel.rs:8765-8767` |
| | Jeder Dienst mit API-Schlüssel über `POST /api/approvals`. Das tun heute Marketing (Versand- und Antwortvorschläge) und die Rowboat-Schreibfreigabe für Plugins. | `openfang-api/src/routes.rs:11892-11944`, `spaces/marketing/api/server.py`, `spaces/rowboat/.../openfang.plugin-write-release.policy.ts` |
| **Ohne Frage durch** | Hands-Agenten (Tag `hand:`) bekommen Nicht-Integrations-Werkzeuge sofort. | `openfang-kernel/src/kernel.rs:8869-8880` |
| | `shell_exec`, wenn `exec_policy` auf `full` steht oder `*` erlaubt. | `openfang-runtime/src/tool_runner.rs:151-167` |
| | Alles, wenn `[approval] auto_approve = true` gesetzt ist. | `openfang-types/src/approval.rs:180-182` |
| **Wer entscheidet** | `POST /api/approvals/{id}/approve` und `/reject`. Die Route selbst prüft nichts. Die Middleware lässt jeden mit dem allgemeinen API-Schlüssel durch, mit Dashboard-Sitzung oder mit `?token=`. Als Entscheider steht immer fest `"api"` im Protokoll. | `routes.rs:11946-12004`, `openfang-api/src/middleware.rs:277-333` |
| | Chatbefehl `/approve <id-präfix>` oder `/reject` in jedem Kanal. Als Entscheider steht `"channel"` im Protokoll (siehe 1c). | `openfang-api/src/channel_bridge.rs:649-685` |
| | Die Dashboard-Seite „Approvals" nutzt dieselbe Route. | `openfang-api/static/js/pages/approvals.js:49-63` |
| **Wer liest** | `GET /api/approvals` und `GET /api/approvals/*` sind **öffentlich, ohne Schlüssel**. Die Antwort enthält `action_summary`, also bis zu 200 Zeichen der Werkzeug-Eingabe. | `middleware.rs:229-230`, `openfang-runtime/src/tool_runner.rs:181-185` |
| **Frist** | Höchstens 300 Sekunden, danach gilt die Anfrage als abgelehnt. Die Anfrage lebt nur im Speicher und ist nach einem Neustart weg. | `openfang-types/src/approval.rs:26-29` |

### 1b. Plan-Freigabe (neu, `runtime_admission`)

| | Was | Beleg |
|---|---|---|
| **Wer löst aus** | Das Gehirn über `POST /api/runtime/approvals/admit` mit Plan, Revision, Space, Agent, Kostenobergrenze und Laufzeit. | `routes.rs:7143-7171` |
| **Wirkung** | Jeder Werkzeugaufruf über `/mcp` verlangt den Kopf `x-openfang-approval-ref`. Ohne zugelassenen Plan läuft kein `mcp:`-Schritt des Gehirns. | `routes.rs:7052`, `routes.rs:7375` |
| **Wer entscheidet** | `POST /api/runtime/approvals/resolve`. Die Route prüft **nur** `config.api_key`. Eine Dashboard-Sitzung genügt hier nicht. | `routes.rs:7084-7110`, `routes.rs:7173-7204` |
| | In der Vorlage steht `auto_approve_plans = true`. Pläne warten heute also gar nicht. | `openfang/openfang.vibemind.toml:41-43` |
| **Wer liest** | `GET /api/runtime/approvals`, ebenfalls nur mit `config.api_key`. | `routes.rs:7206-7222` |
| **Protokoll** | Gespeichert werden nur Status und Zeitpunkt, nicht wer entschieden hat. Die Freigabe liegt dauerhaft in SQLite und hat ein Ablaufdatum. | `openfang-memory/src/runtime_authority.rs:89-116` |

### 1c. Kanäle

- `/approvals`, `/approve`, `/reject` kann jeder Absender senden, den der Kanal-Adapter durchlässt
  (`openfang-channels/src/bridge.rs:2162-2176`, Aufruf `bridge.rs:886-899`). Es gibt keine eigene Prüfung für den
  Befehl.
- Telegram lässt nur Kennungen aus `allowed_users` durch. **Eine leere Liste heißt: alle**
  (`openfang-channels/src/telegram.rs:963-965`). Discord und Signal verhalten sich genauso.
- Kanäle erreichen nur die Werkzeug-Freigabe (1a), nicht die Plan-Freigabe (1b).
- Der Befehl nimmt ein Präfix der Kennung. Es reicht, wenn genau eine wartende Freigabe damit beginnt. Die
  Nachricht prüft nicht, ob der Absender den Inhalt gesehen hat.
- Der Telegram-Kanal ist zugleich der Eingang des Gehirns (`default_agent = "brain-gateway"`).

### 1d. Wer kann heute zustimmen

- **Jeder Halter des allgemeinen Schlüssels `OPENFANG_API_KEY`.** Den haben Gehirn, Coding, Marketing, Research,
  Learning, Rowboat und Auftragsbuch. Der Dienst, der eine Freigabe anfragt, kann sie also mit demselben
  Schlüssel auch selbst erteilen.
- Jeder Absender, den ein Kanal durchlässt.
- Jeder Prozess am PC, der die Konfiguration lesen kann (der Schlüssel steht in Dateien des Benutzers).
- Gegen Agenten selbst gilt heute:
  - `shell_exec` startet ohne Umgebung (`openfang-runtime/src/subprocess_sandbox.rs:46-75`).
  - Abo-Agenten (Treiber `claude_code`) bekommen die Umgebung ohne Variablen auf `_KEY` und ähnliche
    (`openfang-runtime/src/drivers/claude_code.rs:270-292`).
  - Abo-Agenten haben aber Dateizugriff als derselbe Windows-Benutzer. Ob einer die Schlüsseldatei lesen kann,
    hängt an seinen Werkzeugen, nicht an OpenFang.
- **Nebenbefund 1:** Die Marketing-Brücke (`spaces/marketing/workers/openfang_approval_bridge.py`) übernimmt
  eine Zustimmung in OpenFang als Freigabe eines Versand- oder Antwortvorschlags. Heute kann also ein
  Schlüsselhalter einen Versand freigeben. Das widerspricht der Aufteilung vom 04.12. (nach außen = Sales).
- **Nebenbefund 2:** `POST /api/shutdown` braucht von Loopback keinen Schlüssel (`middleware.rs:183-185`). Jeder
  lokale Prozess kann OpenFang beenden. Der Wächter startet es dann mit der Konfiguration neu, die gerade auf der
  Platte liegt.
- **Nebenbefund 3:** Die Vorlage `openfang.vibemind.toml` hat `[runtime_admission] enabled = true`, die
  Benutzer-Konfiguration im Profilordner hat diesen Abschnitt nicht. Welche Datei der laufende Dienst lädt, ist
  vor jedem Ausrollen zu prüfen.

---

## 2. Regeln, die nach dem Umbau gelten sollen

| Nr. | Regel |
|---|---|
| R1 | **Zustimmen** geht nur mit einem Nachweis, dass ein angemeldeter Mensch geklickt hat. Der API-Schlüssel allein reicht nie. |
| R2 | **Ablehnen** darf weiter jeder mit Schlüssel. Das ist die sichere Richtung, so kann ein Dienst seine eigene Bitte zurückziehen. |
| R3 | **Fragen** bleibt wie heute (Schlüssel). |
| R4 | Das Geheimnis, mit dem eine Zustimmung entsteht, liegt nie auf dem Rechner, auf dem Agenten laufen. Es liegt auch nie in einem Prozess, der Agenten-Werkzeuge hat. |
| R5 | Eine Zustimmung gilt für genau eine Freigabe und genau den Inhalt, der angezeigt wurde. Sie gilt kurz und nur einmal. |
| R6 | Im Protokoll steht, wer entschieden hat, als Kennung ohne Klarnamen. |
| R7 | Ohne Schalter verhält sich der Fork wie heute. So bleibt er mit Upstream verträglich. |
| R8 | Fail-closed: Ist Sales nicht erreichbar, wird nichts zugestimmt. Die Frist läuft ab, und das zählt als Ablehnung. |
| R9 | Der Betreiber hat einen Eingang: Sales › Freigaben. |

---

## 3. Varianten für den Menschen-Nachweis

| | A: eigener Freigabe-Schlüssel nur für die Oberfläche des Betreibers | B: Entscheiden nur über die Sales-Freigaben-Seite | C: Kanal-Entscheiden nur von einer festen Absenderkennung |
|---|---|---|---|
| **Was beweist den Menschen** | Nichts. Der Schlüssel beweist nur, dass jemand ihn hat. | Anmeldung, Sitzung, CSRF-Marke, gleiche Herkunft und Rolle, alles schon gebaut und getestet. | Das Telegram-Konto des Betreibers. Telegram legt die Absenderkennung fest, sie lässt sich nicht fälschen. |
| **Kann ein Agent am PC es stehlen** | Ja. Der Schlüssel läge auf demselben Rechner (Electron-App, Datei, Umgebung) wie die Agenten. Wer Dateizugriff hat, liest ihn. Es ist dasselbe Problem eine Ebene tiefer. | In der empfohlenen Form nein (siehe unten): Das Geheimnis liegt auf einem anderen Rechner im Sales-Oberflächen-Dienst. | Nein, solange niemand das Telefon oder die Telegram-Sitzung hat. |
| **Deckt beide Freigabe-Systeme** | Ja | Ja | Nein. Pläne (1b) erreicht kein Kanal. |
| **Zeigt den Inhalt vor der Entscheidung** | Je nach Oberfläche | Ja, Karte mit Agent, Werkzeug und Text | Nur, wenn vorher `/approvals` gesendet wurde. Das Präfix lässt sich auch blind schicken. |
| **Ein Eingang für den Betreiber** | Nein, ein zweiter Ort | Ja | Nein, ein zweiter Ort |
| **Fehlkonfiguration** | Ein neuer Schlüssel landet schnell in einer `.env` neben dem alten. | Der Signaturschlüssel darf nur in den Sales-Oberflächen-Dienst. | `allowed_users` leer heißt alle. Derselbe Bot ist auch der Eingang des Gehirns. |
| **Aufwand** | Klein im Fork, aber ohne Sicherheitsgewinn | Mittel: Fork, Sales, Abholer | Klein, schon fast vorhanden |

### Empfehlung: B mit Unterschrift, C abschalten, A nicht bauen

**B wie gefragt** („Sales ruft OpenFang auf") hat einen Haken. Sales läuft auf einem anderen Rechner als
OpenFang. Damit Sales entscheiden kann, bräuchte es einen Entscheidungsschlüssel für OpenFang. Der läge dann
entweder beim Boten am PC, also wieder lesbar für Agenten, oder Sales bräuchte einen eigenen Weg in den PC. Den gibt
es heute bewusst nicht: Abholer am PC holen ab, Sales ruft nie den PC auf.

**Darum B mit Unterschrift.**
- Sales prüft den Menschen wie bei jeder Freigabe heute.
- Danach unterschreibt Sales die Entscheidung mit einem privaten Ed25519-Schlüssel. Der liegt nur im
  Sales-Oberflächen-Dienst.
- OpenFang kennt nur den öffentlichen Teil. Eine Zustimmung nimmt es nur an, wenn die Unterschrift gültig ist und
  zur wartenden Freigabe passt.
- Den Transport übernimmt der bestehende Auftragsweg von Sales (`freigabe_auftraege`). Ein Abholer am PC holt den
  Auftrag und reicht ihn unverändert an OpenFang weiter.
- Der Abholer muss nicht vertrauenswürdig sein. Mit seinen Schlüsseln kann er eintragen, lesen und ablehnen, aber
  keine Zustimmung fälschen.
- Beide Seiten haben die Bausteine schon: Der Fork nutzt `ed25519-dalek` (Workspace-`Cargo.toml`), Sales hat
  `cryptography>=42` (`sales-mcp/requirements.txt`).

**C abschalten.** Ist der neue Schalter an, antwortet `/approve` im Kanal mit „Zustimmen geht nur in
Sales › Freigaben". `/reject` bleibt. Ein Hinweis per Telegram mit Link auf die Karte in Sales ist sinnvoll
(Frage F4), aber nur als Hinweis, nicht als Entscheidungsweg.

**A nicht bauen.** A schützt nicht gegen den Fall, um den es geht: einen Agenten mit Dateizugriff auf demselben
Rechner.

**Auch verworfen: die Dashboard-Anmeldung von OpenFang** (`session_auth`).
- Passwort-Hash und Sitzungsgeheimnis liegen in der Konfiguration auf dem PC.
- Die Plan-Freigabe akzeptiert keine Sitzung.
- Es wäre ein zweiter Eingang.

---

## 4. Entwurf

### 4.1 Ablauf einer Werkzeug-Freigabe

1. Ein Agent ruft ein Werkzeug auf, das eine Freigabe braucht. OpenFang legt die Anfrage an, der Agent wartet.
2. Der Abholer am PC sieht sie spätestens nach 5 s über `GET /api/approvals`. Er trägt sie in Sales ein:
   `POST /api/freigaben/eintrag`, Herkunft `openfang`, Art `openfang_werkzeug`, `quelle_ref = werkzeug:<uuid>`.
   Dazu kommen die Details: Agent, Werkzeug, Text, Risiko, Ablauf und `sha256` des Texts.
3. Sales zeigt unter Freigaben › Agenten eine Karte mit Restzeit und den Knöpfen „Zustimmen" und „Ablehnen".
4. Der Betreiber klickt. Sales prüft Sitzung, CSRF, gleiche Herkunft und Rolle. Dann prüft es, ob der Eintrag noch
   offen und nicht abgelaufen ist. Erst danach unterschreibt es die Entscheidung und legt einen Auftrag der Art
   `openfang_entscheidung` für den Abholer `openfang` an.
5. Der Abholer holt den Auftrag spätestens nach 5 s. Er schickt den Rumpf unverändert an
   `POST /api/approvals/decide` und meldet das Ergebnis an Sales zurück.
6. OpenFang prüft die Unterschrift und die Bindung. Dann löst es die Anfrage auf, mit Entscheider
   `mensch:<schlüssel-id>:<kennung>`. Der Agent läuft weiter.
7. Ist die Anfrage in OpenFang inzwischen abgelaufen oder entschieden, schließt der Abholer den Sales-Eintrag mit
   einem Vermerk.

Die Plan-Freigabe läuft genauso, mit Art `openfang_plan`, `quelle_ref = plan:<approval_ref>` und
`GET /api/runtime/approvals`.

### 4.2 OpenFang-Fork

**Neuer Abschnitt `[human_approval]`.**
- `required = false` (Vorgabe), `trusted_keys = [{ id, public_key }]`, `max_age_secs = 600`,
  `clock_skew_secs = 120`.
- Er wird nur beim Start gelesen. `config_reload` ändert ihn nicht und schreibt eine Warnung ins Protokoll.

**Neue Route `POST /api/approvals/decide`.**
- Die Middleware verlangt wie bei jedem POST den Schlüssel. Er ist hier nur ein Schutz gegen Fremde aus dem Netz,
  kein Nachweis.
- Rumpf: `{ "entscheidung": {…}, "schluessel_id": "…", "signatur": "<base64>" }`.
- Die Entscheidung ist kanonisches JSON: Schlüssel sortiert, ohne Leerraum, UTF-8. Sie enthält:
  - `v`: 1
  - `weg`: `werkzeug` oder `plan`
  - `ref`: die Kennung der Freigabe
  - `ergebnis`: `zustimmen` oder `ablehnen`
  - `bindung`:
    - bei `werkzeug`: `agent_id`, `tool_name`, `sha256` von `action_summary`
    - bei `plan`: `plan_id`, `plan_revision`, `agent_id`, `space_id`, `max_plan_cost_microusd`
  - `ausgestellt`, `gueltig_bis`
  - `nonce`: 128 Bit zufällig
  - `entscheider`: opake Kennung aus Sales, kein Name
  - `sales_kennung`: `fg-…`
- Prüfreihenfolge, jede Abweichung gibt 403 oder 409 zurück und ändert nichts:
  1. Schlüssel-ID bekannt.
  2. Unterschrift gültig über genau diese Bytes.
  3. Zeit im Fenster: `gueltig_bis` liegt höchstens `max_age_secs` voraus, Uhrabweichung höchstens `clock_skew_secs`.
  4. Nonce neu. Dafür gibt es eine Tabelle `human_approval_nonces` in SQLite, aufbewahrt bis zum Ablauf.
  5. Die Freigabe wartet noch.
  6. Die Bindung stimmt mit der wartenden Freigabe überein.

**Wenn `required = true`:**
- `POST /api/approvals/{id}/approve` antwortet 403 `menschen_freigabe_noetig`. `/reject` bleibt.
- `POST /api/runtime/approvals/resolve` mit `approved` antwortet 403, mit `denied` funktioniert es weiter.
- `/approve` im Kanal antwortet mit dem Hinweis auf Sales. `/reject` bleibt.
- `auto_approve_plans = true` zusammen mit `required = true` gilt als Konfigurationsfehler, OpenFang startet dann
  nicht. Sonst sähe es so aus, als wären Pläne geschützt, obwohl sie durchlaufen.
- Die Ausnahmen aus 1a (Hands, `exec_policy` `full`, `auto_approve`) bleiben, wie der Betreiber in F6 entscheidet.
  Beim Start schreibt OpenFang eine Liste der Agenten ins Protokoll, die so an der Freigabe vorbeikommen.

**Weitere Punkte im Fork:**
- `runtime_approvals` bekommt die Spalten `resolved_by` und `proof_key_id` (Migration in `openfang-memory`).
- **Eigener kleiner Schritt:** `GET /api/approvals` und `GET /api/approvals/*` kommen aus der öffentlichen Liste
  (`middleware.rs:229-230`). Vorher sind die Leser zu prüfen:
  - Dashboard (hat den Schlüssel)
  - Marketing-Brücke (schickt den Schlüssel)
  - Rowboat-Schreibfreigabe (Schlüssel ist dort optional)
  - Rowboat-Integrationsstatus in `openfang-integrations.ts`
- Die Dashboard-Seite „Approvals" zeigt bei `required` statt „Approve" einen Hinweis mit Link auf Sales.

### 4.3 Sales

- **Datenbank** (zuerst `sales_test`), in `db/freigabe-eingang.sql`, im Stil der bestehenden CHECK-Ersetzungen:
  - `freigabe_eintraege.herkunft` und `freigabe_schluessel.herkunft` bekommen `openfang`.
  - `freigabe_eintraege.art` bekommt `openfang_werkzeug` und `openfang_plan`.
  - `freigabe_auftraege.art` bekommt `openfang_entscheidung`, `abholer` bekommt `openfang`.
- **`freigabe_eingang.py`:**
  - `ART_JE_HERKUNFT` erlaubt heute genau eine Art je Herkunft. Für `openfang` braucht es zwei, die Zuordnung wird
    zu einer Menge.
  - `_AUFTRAG_ABHOLER["openfang_entscheidung"] = "openfang"`.
  - `_nutzlast_pruefen` prüft die Form der unterschriebenen Entscheidung.
- **Neues Modul `openfang_freigabe.py`, nur in der Oberfläche importiert:**
  - Es baut die kanonischen Bytes und unterschreibt sie.
  - Der private Schlüssel kommt aus einer Datei, die **nur in den Sales-Oberflächen-Dienst** eingehängt ist (nur
    lesbar, nicht in `.env`). Kein anderer Dienst bekommt sie, auch nicht der Agent oder die Post- und Auto-Dienste.
  - Der Schlüssel erscheint nie in Antwort, Protokoll oder Auftrag. Im Auftrag stehen nur Entscheidung und
    Unterschrift.
- **Oberfläche:**
  - Neuer Reiter „Agenten" auf /freigaben, Muster `ui_freigabe_eingang.py` mit `REITER`.
  - Karte mit Agent, Werkzeug oder Plan, Text, Risiko und Restzeit. Knöpfe nur mit CSRF-Marke.
  - Rolle: siehe F5.
  - Abgelaufene Karten sind grau und haben keinen Knopf.
- Der Rowboat-Spiegel (`freigabe_bote.py`) lässt Einträge der Herkunft `openfang` aus (F8). Sie laufen nach
  Minuten ab und wären in Rowboat nur Rauschen.

### 4.4 Abholer am PC

- **Name und Ort:** `openfang-freigabe-abholer`, ein einzelner Python-Prozess in vibemind-os, ohne
  Agenten-Werkzeuge. Der Wächter startet ihn. Muster sind die bestehenden Abholer (Selbstbild, Werkstatt).
- **Er hat zwei Schlüssel:**
  - `OPENFANG_API_KEY` zum Lesen und Weiterreichen.
  - einen Sales-Schlüssel der Herkunft `openfang`.
  - Mit beiden kann er eintragen, lesen und ablehnen, aber nicht zustimmen.
- **Takt:** 5 s, damit innerhalb der 300-s-Frist genug Zeit bleibt.
- Er bildet `sha256` über `action_summary` genau so, wie OpenFang es prüft.
- Erkennbare Geheimnisse im Text ersetzt er vor dem Eintrag durch `[ausgeblendet]`. Das betrifft lange
  Zeichenfolgen nach `key`, `token`, `secret`, `password` und `Bearer `. Die Bindung bleibt am Original.
- Die Entscheidung baut er nie selbst, er reicht sie nur weiter.
- Er schreibt einen Herzschlag wie `freigabe_bote` (`einstellungen.*`), damit /freigaben einen Ausfall anzeigt.

### 4.5 Marketing-Brücke und Rowboat-Schreibfreigabe

- **Marketing-Brücke:** Versand und Antworten gehören laut Aufteilung nach Sales. Die Brücke über OpenFang ist eine
  eigene Aufräumaufgabe im Werkbank-Plan und nicht Teil dieses Plans. Mit `required = true` kann die Brücke ohnehin
  nur noch übernehmen, was in Sales zugestimmt wurde. Bis dahin ist sie also nicht schlechter geschützt als vorher.
- **Rowboat-Schreibfreigabe für Plugins:** Das ist ein interner Schritt. Sie erscheint automatisch als Karte in
  Sales, weil sie über `POST /api/approvals` läuft. Die Rowboat-Policy wartet ohnehin aktiv mit eigener Frist.

---

## 5. Tests (TDD, erst rot, dann grün)

### OpenFang-Fork (`cargo test -p openfang-api -p openfang-kernel -p openfang-memory -p openfang-channels`)

| Nr. | Test |
|---|---|
| T1 | `required = true`: `POST /api/approvals/{id}/approve` mit gültigem API-Schlüssel gibt 403, und die Anfrage wartet weiter. `/reject` gibt 200. |
| T2 | `required = true`: `runtime/approvals/resolve` mit `approved` gibt 403, mit `denied` gibt 200. |
| T3 | Gültige Unterschrift mit vertrautem Schlüssel löst auf, `decided_by` beginnt mit `mensch:`. Gilt für Werkzeug und Plan. |
| T4 | Je eine Abweichung gibt 403 oder 409 und löst nichts auf: unbekannte Schlüssel-ID, falscher Schlüssel, ein geändertes Feld, abgelaufen, zu weit in der Zukunft, falsche `ref`, falscher `sha256`, falsche `plan_revision`, zweite Verwendung derselben Nonce, bereits entschieden. |
| T5 | Kanal mit `required = true`: `/approve` gibt den Hinweis und löst nichts auf, `/reject` löst auf. |
| T6 | `GET /api/approvals` ohne Schlüssel gibt 401 (eigener Schritt, siehe 4.2). |
| T7 | `config_reload` mit geänderten `trusted_keys` oder `required = false` ändert nichts und schreibt eine Warnung. |
| T8 | `required = false` (Vorgabe): Alle bestehenden Freigabe-Tests bleiben unverändert grün (R7). |
| T9 | `required = true` mit `auto_approve_plans = true`: Der Start bricht mit klarer Meldung ab. |
| T10 | Hands und `exec_policy` `full`: Das Verhalten nach F6 ist festgeschrieben, und die Startmeldung nennt die betroffenen Agenten. |
| T11 | **Kreuztest-Vektor:** fester Testschlüssel, feste Entscheidung, erwartete kanonische Bytes und Unterschrift als Datei. Dieselbe Datei liegt im Sales-Repo. Beide Seiten prüfen dagegen. |

### Sales (Container-Suite gegen `sales_test`, Vergleich gegen die Basis wie gewohnt)

| Nr. | Test |
|---|---|
| S1 | Herkunft `openfang` darf `openfang_werkzeug` und `openfang_plan` eintragen. Andere Herkünfte dürfen diese Arten nicht, `openfang` darf keine anderen. |
| S2 | Knopf ohne Sitzung leitet zur Anmeldung um. Ohne CSRF-Marke, mit fremder Herkunft oder mit nur lesender Rolle legt er keinen Auftrag an. |
| S3 | Knopf an einem abgelaufenen oder geschlossenen Eintrag legt keinen Auftrag an. |
| S4 | Die Unterschrift lässt sich mit dem öffentlichen Schlüssel prüfen (Kreuztest-Vektor T11). Im Auftrag, in der Antwort und im Protokoll steht kein privater Schlüssel. |
| S5 | Unter `/api/freigaben/*` gibt es keine Route, mit der ein Schlüssel einen Auftrag anlegen kann. Der Test zählt die Routen und wird bei jeder neuen Route rot. |
| S6 | Der Rowboat-Spiegel übergeht Einträge der Herkunft `openfang`. |

### Abholer

| Nr. | Test |
|---|---|
| H1 | Wartende Freigaben werden eingetragen, verschwundene geschlossen. Das passiert nur einmal je Freigabe, auch über einen Neustart des Abholers hinweg. |
| H2 | Ein Auftrag wird Byte für Byte weitergereicht. Antwortet OpenFang mit 403, landet ein Fehler in Sales. |
| H3 | Geheimnis-Muster werden ausgeblendet, `sha256` bleibt am Original. |

### Ende-zu-Ende

- Nur gegen eine **eigene Test-Instanz** von OpenFang mit eigenem Port, eigener Datenbank und `required = true`.
  Der laufende Dienst wird nicht angefasst und nicht neu gestartet.
- Sales läuft dabei mit `sales_test`.
- Durchgespielt werden Zustimmen, Ablehnen, Ablauf und Replay.

---

## 6. Reihenfolge

Jede Stufe endet mit Commit und Tests auf einem eigenen Zweig. Ausgerollt wird nur nach Ja des Betreibers.
OpenFang wird nie von einer Sitzung selbst neu gestartet.

| Stufe | Inhalt | Abhängig von |
|---|---|---|
| 0 | Fragen F1–F9 klären. Prüfen, welche Konfigurationsdatei der laufende Dienst lädt (Nebenbefund 3). | – |
| 1 | Fork: `GET /api/approvals` nicht mehr öffentlich, Leser vorher angepasst (T6). | 0 |
| 2 | Fork: `[human_approval]`, Route `decide`, Sperren hinter dem Schalter, Spalten, Kanal-Hinweis (T1–T5, T7–T11). Schalter bleibt aus. | 0 |
| 3 | Sales: Migration auf `sales_test`, Unterschrift, Reiter „Agenten", Auftragsart (S1–S6). | 2 (Kreuztest-Vektor) |
| 4 | Abholer am PC (H1–H3). | 2, 3 |
| 5 | Ende-zu-Ende gegen eine Test-Instanz. | 2–4 |
| 6 | Ausrollen mit dem Betreiber, in dieser Reihenfolge: Sales-Migration auf Produktion, Schlüsselpaar erzeugen (privat nur in den Oberflächen-Dienst), Abholer starten, Fork-Programm einspielen (Neustart durch Betreiber oder Wächter), dann `required = true` und `auto_approve_plans` nach F1. | 5 |
| 7 | Rauchprobe: Eine Probe-Freigabe einer Test-Agentin erscheint in Sales, wird abgelehnt, und eine Zustimmung nur mit API-Schlüssel gibt 403. Die Probe kommt in den regelmäßigen Smoke. | 6 |

Stufe 1 und 2 sind unabhängig voneinander und können getrennt laufen. Stufe 3 braucht nur den Kreuztest-Vektor aus
Stufe 2.

---

## 7. Risiken

| Risiko | Wirkung | Gegenmittel |
|---|---|---|
| **Agenten laufen als derselbe Windows-Benutzer.** Wer Dateizugriff hat, kann die OpenFang-Konfiguration ändern (`required = false`, eigener öffentlicher Schlüssel) und über `/api/shutdown` einen Neustart erzwingen. | Der Schutz hält gegen Missbrauch der API, aber nicht gegen einen Agenten mit freiem Schreibzugriff auf das Profil. | Schalter und Schlüssel nur beim Start lesen (T7). Den Wächter beim Start eine Prüfsumme der Konfiguration melden lassen und Abweichungen per Bot melden. Später als eigener Plan (F7): Agenten unter einem eigenen Benutzer, oder Schalter und öffentlichen Schlüssel beim Bauen fest einsetzen. |
| **Sitzungsdiebstahl in Sales.** Ein Prozess am PC könnte Browser-Cookies lesen und mit gestohlener Sitzung klicken. | Eine Zustimmung ohne echten Klick | Kurze Sitzungen für diese Rolle. Optional eine zweite Bestätigung nur für Agenten-Freigaben (F9). |
| **300-s-Frist.** Der Weg über den Abholer kostet bis etwa 15 s, der Betreiber ist oft nicht am Platz. | Viele Ablehnungen durch Ablauf, Agentenläufe brechen ab | Takt 5 s, Telegram-Hinweis (F4). Längere Fristen sind ein eigener Umbau (F2): Die Werkzeug-Freigabe hält heute den Agentenlauf im Speicher an. |
| **Ausnahmen ohne Frage** (Hands, `exec_policy` `full`, `auto_approve`) | Schritte laufen trotz `required` ohne Menschen. | Startmeldung mit Liste (T10), Entscheidung F6 |
| **Sales oder der Abholer fällt aus** | Nichts wird zugestimmt (R8), Agenten warten bis zum Ablauf. | Herzschlag auf /freigaben, Rauchprobe in Stufe 7 |
| **Uhr von PC und Sales-Rechner weichen ab** | Gültige Entscheidungen werden abgewiesen. | `clock_skew_secs = 120`, Abweichung im Herzschlag anzeigen |
| **Text der Freigabe enthält Geheimnisse oder Kundendaten** | Sie landen in der Sales-Datenbank. | Ausblenden im Abholer (H3). Sales-Datenbank ist intern. |
| **Leser von `GET /api/approvals` ohne Schlüssel brechen in Stufe 1** | Rowboat-Status oder Schreibfreigabe melden „nicht verfügbar". | Leser vor Stufe 1 anpassen und einzeln prüfen |
| **Upstream-Merges in `routes.rs` und `middleware.rs`** | Konflikte | Alles hinter einem eigenen Modul und Schalter, im Kernpfad nur kleine Aufrufe |
| **Schlüsselverlust in Sales** | Neue Unterschriften sind nicht mehr möglich. | Neues Paar erzeugen. OpenFang nimmt mehrere `trusted_keys` an, der alte wird nach dem Wechsel entfernt. |

---

## 8. Offene Fragen an den Betreiber

| Nr. | Frage | Vorschlag |
|---|---|---|
| F1 | Welche Schritte sollen auf einen Menschen warten? Heute fragt nur `shell_exec`, Pläne laufen durch (`auto_approve_plans = true`). | Pläne nur ab einer Kostengrenze oder nur für bestimmte Spaces. `file_write` außerhalb des Arbeitsordners auf die Liste. |
| F2 | Reichen 5 Minuten zum Entscheiden, oder sollen Agentenläufe länger warten können? Länger warten ist ein eigener Umbau. | Erst 5 Minuten mit Telegram-Hinweis, dann messen. |
| F3 | Zustimmen per Telegram ganz abschalten? | Ja. Ablehnen per Telegram bleibt. |
| F4 | Soll ein Telegram-Hinweis mit Link auf die Karte kommen, wenn ein Agent wartet? | Ja |
| F5 | Wer darf in Sales Agenten-Freigaben entscheiden? | Nur der Besitzer bzw. die Admin-Rolle, nicht jede schreibende Rolle. |
| F6 | Dürfen Hands-Agenten und `shell_exec` mit `exec_policy` `full` weiter ohne Frage laufen? | Hands ja, aber in der Startmeldung auflisten. `full` nur dort, wo es heute bewusst gesetzt ist. |
| F7 | Das Restrisiko „Agent mit Schreibzugriff auf das Profil": mit Überwachung hinnehmen, oder Agenten unter eigenem Benutzer laufen lassen (eigener Plan)? | Erst Überwachung, eigener Benutzer als nächster Plan. |
| F8 | OpenFang-Einträge nach Rowboat spiegeln? | Nein, sie laufen nach Minuten ab. |
| F9 | Zweite Bestätigung in Sales nur für Agenten-Freigaben, zum Beispiel erneute Passworteingabe? | Erst nicht, nach F7 neu bewerten. |

### Entscheidungen 04.12.

Der Betreiber hat den Plan am 04.12.2026 mit „Ja, und bauen" angenommen. Die Vorschläge zu F1–F9 gelten so, wie
sie oben stehen. Umgesetzt werden sie so:

| Nr. | Entscheidung | Umsetzung |
|---|---|---|
| F1 | Pläne warten nur ab einer Kostengrenze. `file_write` außerhalb des Arbeitsordners kommt auf die Liste. | `[human_approval] plan_cost_threshold_microusd`: Pläne bis zur Grenze laufen durch, teurere warten auf Sales. Den Wert setzt der Betreiber beim Ausrollen. `[human_approval] file_write_outside_workspace = true`: `file_write` ohne Arbeitsordner fragt. Mit Arbeitsordner lehnt OpenFang Pfade außerhalb schon heute ab (`workspace_sandbox.rs`). `auto_approve_plans = true` zusammen mit `required = true` bleibt ein Startfehler. |
| F2 | 5 Minuten mit Telegram-Hinweis | Frist bleibt bei höchstens 300 s. |
| F3 | Zustimmen per Telegram aus, Ablehnen bleibt | Mit `required = true` antwortet `/approve` mit dem Hinweis auf Sales. |
| F4 | Hinweis mit Link: ja | Der Abholer meldet jede neue Karte einmal über den VibeMind-Bot, mit Link auf `/freigaben#<kennung>`. |
| F5 | Entscheiden nur Besitzer bzw. Admin | Der Reiter „Agenten" und seine Knöpfe gibt es nur für diese Rolle. Die Route weist alle anderen ab. |
| F6 | Hands laufen weiter, werden aber beim Start gelistet. `full` bleibt nur, wo es bewusst gesetzt ist. | Beim Start schreibt OpenFang die Agenten ins Protokoll, die an der Freigabe vorbeikommen. |
| F7 | Erst Überwachung | Der Abholer bildet eine Prüfsumme der OpenFang-Konfiguration und meldet jede Änderung über den Bot. |
| F8 | Nicht nach Rowboat spiegeln | `freigabe_bote` übergeht Einträge der Herkunft `openfang`. |
| F9 | Keine zweite Bestätigung | – |

**Rahmen für den Bau:**
- Je Repo ein eigener Zweig: OpenFang-Fork, sales-claw, vibemind-os.
- Nichts wird gepusht oder gemergt.
- Kein Neustart, kein Ausrollen, keine Datenbank-Migration im Betrieb, keine Schlüssel in `.env` oder Konfiguration.

### Umsetzung 04.12. – Abweichungen vom Entwurf

Gebaut ist der Plan bis Stufe 5. Wo der Bau vom Entwurf in Abschnitt 4 abweicht, gilt das hier:

| Stelle | Entwurf | Gebaut | Grund |
|---|---|---|---|
| Format der Entscheidung | kanonisches JSON-Objekt, Unterschrift base64 | Die Entscheidung reist als **Zeichenkette**, die Unterschrift deckt genau deren UTF-8-Bytes. Schlüssel und Unterschrift als Hex. | Niemand muss JSON gleich kanonisieren. jsonb und der Abholer lassen Zeichenketten unverändert. Ein gemeinsamer Prüfvektor liegt in beiden Repos. |
| Nonce-Speicher | Tabelle `human_approval_nonces` in SQLite | im Speicher, bis zum Ablauf der Entscheidung | Keine Migration. Nach einem Neustart sind die alten Anfragen ohnehin weg, eine wiederholte Entscheidung findet nichts Wartendes. |
| Wer entschieden hat | Spalten `resolved_by`, `proof_key_id` in `runtime_approvals` | Werkzeug: `decided_by = mensch:<schlüssel-id>:<entscheider>`. Beide Wege: Eintrag im Audit-Log, auch jede Abweisung. | Keine Migration. |
| Arten in Sales | `openfang_werkzeug` und `openfang_plan` | eine Art `agent_schritt`, der Weg steht in den Details | `ART_JE_HERKUNFT` bleibt eine Art je Herkunft. |
| Ort in Sales | neuer Reiter „Agenten" | Unter-Reiter **Technik › Agenten-Schritte** | `ui.py` bleibt unberührt (dort baute eine andere Sitzung). Umziehen ist eine Zeile in `FREIGABE_REITER`. |
| Rolle (F5) | Besitzer oder Admin | Besitzer des Containers oder Rolle `freigeben` im Sales-Schema, wie die bestehenden Admin-Seiten | – |
| `config_reload` | Änderung wird übergangen, Warnung | Änderung an `[human_approval]` heißt „Neustart nötig". Bei `required` gilt das auch für `[approval]`, das sonst heiß nachgeladen würde. | So kann eine Dateiänderung die Liste der fragenden Werkzeuge nicht im Lauf lockern. |
| Herzschlag des Abholers | in Sales (`einstellungen`) | Datei mit `--gesund` wie beim Rowboat-Abholer | Sales hat keinen Endpunkt dafür. Ein Herzschlag auf /freigaben ist offen. |
| Hinweis auf der Dashboard-Seite „Approvals" | Hinweis statt Knopf | nicht gebaut | Zustimmen dort gibt 403 mit Hinweis. Offen. |
| T5, T7, S5 | Kanal-Test, Reload-Warnung, Routen-Zähltest | Kanal-Hinweis gebaut, aber ohne eigenen Test. Reload ist mit drei Tests abgedeckt. S5 fehlt. | offen |

**Für das Ausrollen (Stufe 6, nur mit dem Betreiber):**
- `[approval] timeout_secs = 300` (F2). Die Vorgabe ist 60.
- `GET /api/approvals` braucht jetzt den Schlüssel. Leser ohne Schlüssel bekommen 401: die Rowboat-Schreibfreigabe ohne Schlüssel und der Status in `openfang-integrations.ts`.
- Sales: `db/freigabe-eingang.sql` auf `sales_test`, dann auf `sales`. Schlüssel der Herkunft `openfang` anlegen. Schlüsseldatei nur in den Oberflächen-Dienst einhängen, dazu `OPENFANG_FREIGABE_SCHLUESSEL_DATEI` und `OPENFANG_FREIGABE_SCHLUESSEL_ID`.
- Abholer: `scripts/openfang_freigabe_abholer.py`. Seine Umgebung ist im Kopf der Datei beschrieben. Der Wächter muss ihn starten.

---

## 9. Nicht in diesem Plan

- Freigaben nach außen (Versand, Posten, Kunden, teure Aufträge). Die liegen in Sales und bleiben dort.
- Die Marketing-Brücke über OpenFang abbauen. Das ist eine eigene Aufgabe zur Aufteilung vom 04.12.
- Agenten unter einem eigenen Windows-Benutzer (F7).
- Längere Fristen mit geparkten Agentenläufen (F2).

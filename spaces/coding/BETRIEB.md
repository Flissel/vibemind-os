# Dienst spaces/coding betreiben

Der Dienst ist ein Prozess mit Standardbibliothek. Er zeigt die Seite des Project Space, liefert den Stand je Stufe und startet den Erzeuger der Coding-Engine, höchstens einen zugleich. Er bindet nur an `127.0.0.1`.

## Start

Arbeitsordner ist die Wurzel von vibemind-os, also der Ordner, in dem `spaces/` liegt. Gestartet wird mit dem Python der Projektumgebung:

```
<python der Projektumgebung> -m spaces.coding.dienst --port 8163
```

- Der Port kommt aus `--port`, sonst aus `CODING_DIENST_PORT`, sonst 8163.
- Bereit ist der Dienst, wenn er auf stderr diese Zeile schreibt: `coding-dienst bereit auf http://127.0.0.1:8163`.
- Beim Start markiert er Aufträge als unterbrochen, die ein früherer Dienst nicht zu Ende gebracht hat.
- Angehalten wird er, indem man den Prozess beendet. Ein laufender Erzeuger ist ein Kindprozess. Wer den Dienst hart beendet, beendet den Erzeuger mit `taskkill /T` (Prozessbaum) mit.
- Die Engine muss erreichbar sein. Das ist `coding-engine` neben `spaces/` (Submodul), sonst der Ordner aus `CODING_ENGINE_PATH`. Ihr Zweig muss die App-Prüfung enthalten (verify_run, install_deps, Reparatur).

## Adresse für die Hülle

- Basis: `http://127.0.0.1:8163/`
- Seite: `GET /`
- Gesundheit: `GET /health` → 200, mit diesem Inhalt:
  `{"status":"ok","service":"coding-dienst","stufen":["annahme","plan","bau","pruefung","abschluss"],"schreiben":<bool>}`
  - Der Weg liest keine Datei.
  - `schreiben` sagt, ob die POST-Wege an sind.
- Lesen:
  - `GET /api/liste`
  - `GET /api/stand?auftrag=<id>`
  - `GET /api/ergebnis?auftrag=<id>`
  - Der Stand enthält je Stufe `wartet`, `laeuft`, `fertig`, `fehlgeschlagen` oder `abgebrochen`.
- Schreiben:
  - `POST /api/auftrag` mit `{"entwurf": {...}}` oder `{"aufgabe": "..."}`; dazu optional `arbeitspaket` und `ohne_npm` (Vorgabe true).
  - `POST /api/abbrechen` mit `{"auftrag": "<id>"}`.
  - `POST /api/pruefung/nachholen` mit `{"auftrag": "<id>"}` (Antwort 202): holt den App-Test samt
    Reparaturschleife für einen fertigen Auftrag nach, dessen Prüfung `nicht_geprueft` ist (z. B. Sandbox ohne
    Speicher). Kein neuer Bau, keine neue Abnahme; es gilt das gespeicherte Urteil. Nur mit `CODING_AUTOTEST_AN`,
    nur wenn sonst nichts läuft, nicht nach geändertem Code. Kosten: ein App-Test, bei Rot bis zu drei
    Reparaturrunden; zählt gegen die Testgrenze pro Tag. Sonst 400 mit dem Grund.
  - Jede POST-Anfrage braucht den Kopf `X-Coding-Schluessel`, `Content-Type: application/json` und keinen `Origin`-Kopf.
- Der `Host`-Kopf muss `127.0.0.1:<port>` oder `localhost:<port>` sein, oder ein Name aus `CODING_DIENST_HOSTS` mit Port (Vorgabe `host.docker.internal`). Andere Hosts bekommen 403.

## Umgebung (nur Namen)

| Name | Pflicht | Wofür |
|---|---|---|
| `OPENFANG_API_KEY` | ja, für Läufe | Zugang zu OpenFang; geht an den Erzeuger weiter |
| `OPENFANG_URL` | nein | Vorgabe `http://127.0.0.1:4200` |
| `VIBEMIND_CODING_AGENT` | nein | Vorgabe `brain-coder` |
| `CODING_DIENST_SCHLUESSEL` | nein | Ohne diesen Wert sind die POST-Wege aus (nur Lesen) |
| `CODING_DIENST_PORT` | nein | Vorgabe 8163 |
| `CODING_DIENST_HOSTS` | nein | Weitere erlaubte Host-Namen, durch Komma getrennt |
| `CODING_DIENST_MAX_AUFRUFE` | nein | Obergrenze der Modellaufrufe je Lauf, Vorgabe 40 (wird `OPENFANG_MAX_CALLS`) |
| `CODING_DIENST_ZEITGRENZE_S` | nein | Höchste Laufzeit eines Erzeugers, Vorgabe 1800 |
| `CODING_DIENST_MIN_FREI_GB` | nein | Freier Speicher, ohne den `npm install` verweigert wird, Vorgabe 8 |
| `CODING_ENGINE_PATH` | nein | Ordner der Engine, Vorgabe `coding-engine` neben `spaces/` |
| `CODING_PIPELINE_DIR` | nein | Ablage der Aufträge, Vorgabe unter `%LOCALAPPDATA%` |
| `CODING_WORKSPACE_ROOT` | nein | Arbeitswurzel der erzeugten Projekte |
| `CODING_PIPELINE_TIMEOUT_S` | nein | Zeitgrenze einer Modellanfrage der Pipeline |

Der Erzeuger bekommt eine saubere Umgebung: die Systemvariablen von Windows, OpenFang und die Grenzen des Auftrags, sonst nichts. Andere Schlüssel aus der Umgebung des Dienstes gehen nicht an ihn weiter.

## Anmeldung

Der Dienst prüft die VibeMind-Anmeldung über den Einlass (`spaces/zugang/einlass.py`). Die Anmeldung kommt im Kopf `Authorization: Bearer <wert>`. Verlangt wird der Bereich `projects`.

| Name | Wofür |
|---|---|
| `VIBEMIND_ZUGANG_STUFE_CODING` | `aus`, `melden` oder `scharf`. Fehlt sie oder ist sie leer, gilt `aus`; ein unbekannter Wert gilt als `scharf` |
| `VIBEMIND_ZUGANG_URL` | Adresse des Zugangsdienstes (https, oder http nur zum eigenen Rechner) |
| `VIBEMIND_ZUGANG_ORGANISATION` | Kurzname der Organisation |
| `VIBEMIND_ZUGANG_UEBER` | Kurzname der übergeordneten Organisation (seit Welle 1a). Nur mit ihm nimmt der Dienst Anfragen für eine andere Marke an (Kopf `X-VibeMind-Organisation`, siehe „Marke eines Space“); leer bekommt jede andere Marke 403 |

Der Dienst liest sie einmal beim ersten Aufruf. Eine Änderung wirkt erst nach einem Neustart.

- `aus`: Alles bleibt wie bisher, und der Einlass fragt nie das Netz.
- `melden`: Alles bleibt offen. Was `scharf` ablehnen würde, steht gebündelt als Meldezeile im Log.
- `scharf`: Nur was die Auskunft erlaubt, kommt hinein. Ohne Anmeldung gibt es 401, ohne den Bereich 403. Antwortet der Zugangsdienst nicht, gibt es nach höchstens etwa 3 Sekunden 503. Fehlt eine der Einstellungen oder ist sie falsch, ist der Dienst zu (503), nie offen.
- `GET /health` geht nie durch den Einlass, auf keiner Stufe. Sonst würde der Wächter den Dienst immer wieder neu starten.
- Wege unter `/api/` und jeder POST antworten bei einer Ablehnung mit JSON: `anmeldung_fehlt` (401), `kein_zugang` (403) oder `zugang_nicht_pruefbar` (503). Die Seite (`/`, `/seite.js`, `/seite.css`) antwortet mit einem Satz als HTML.
- Auf `scharf` braucht ein POST auf `/api/…` beides: zuerst die Anmeldung, danach wie bisher `X-Coding-Schluessel`. Die Seitenwege unter `/seite/…` brauchen die Anmeldung zusätzlich zu ihren bisherigen Prüfungen.
- Meldezeilen stehen in `logs\project-space\dienst.err.log`. Sie nennen nur Dienst, Stufe, Art und Anzahl, nie einen Wert der Anmeldung oder eine Adresse.

## Speicher (gemessen am 2026-11-23)

| Teil | Bedarf |
|---|---|
| Dienst im Leerlauf, nach 200 Abfragen | 17 MB privat, Spitze 27 MB Arbeitssatz |
| Erzeuger während eines Laufs (run_generation, Beispiel-Entwurf mit express, 277 s) | Spitze 46 MB privat, alle 2 s gemessen. Kurze node-Prozesse für Tests und Start dauern unter 2 s und fallen durch dieses Raster |
| Ganzer Lauf, Systemsicht | vorher 8,5 GB frei, danach 9,2 GB frei: kein dauerhafter Verbrauch |
| `npm install` | nur mit `ohne_npm=false`. Die Engine verweigert ihn, solange weniger als `CODING_DIENST_MIN_FREI_GB` frei ist (CommitLimit minus CommittedBytes) |

## Was eine geplante Aufgabe prüfen sollte

1. Nach dem Start bis zu 10 s auf `GET /health` = 200 warten. Die erste Antwort kam in der Messung nach 61 ms.
2. Danach genügt `GET /health` als Lebenszeichen. Die Seite fragt alle 2 s `/api/liste` und `/api/stand`.
3. Vor dem Start nichts auf 8163 laufen lassen. Der Dienst startet nicht, wenn der Port belegt ist.

## Auftragsform Space

Ein Auftrag kann die Form `space` tragen. Er baut dann eine ganze App, die als Space taugt. Die Form gibt es nur für eine ganze App, nicht zusammen mit `arbeitspaket`, `bestehend` oder `pruefer`.

Anlegen, mit erfundenem Titel:

```
POST /api/auftrag
{"aufgabe": "Eine Seite für eine Leseliste", "titel": "Leseliste Beispiel", "form": "space"}
```

Im Stand (`/api/stand`) und in der Liste (`/api/liste`) zeigt der Auftrag dann `form` und `space_kennung`. Die Kennung kommt aus dem Titel des Entwurfs; eine spätere Änderung des Titels ändert sie nicht.

Was die Engine zusätzlich baut:
- die Datei `space.vertrag.json` neben `package.json`: Kennung, Beschreibung und je Weg der Schnittstelle eine Capability, mit der Angabe, ob sie schreibt
- die Seite `public/index.html` mit einem `<title>`, ohne fremde Adressen
- alle Wege der Schnittstelle unter `/api/`
- Lauschen auf `process.env.HOST`

Was der Prüfer `space-form` prüft, nach den allgemeinen Regeln der Abnahme:
1. Die Vertragsdatei ist lesbar.
2. Vertrag und Seite sind gültig.
3. Die gestartete App antwortet auf `GET /` mit 200 und `text/html`, und jede lesende Capability ohne Platzhalter im Weg mit 200 und `application/json`.

Zuletzt zählt der Zustand des Auftrags selbst: nur ein Auftrag, der nach allen Regeln und diesen drei Punkten auf `fertig` steht, lässt sich als eigener Space befördern (siehe „Was vorher stimmen muss“).

Die Seitenprüfung ist eine Heuristik, keine Sicherheitsgrenze. Sie sucht `http://`, `https://` und `//` in `src`, `href`, `action`, `fetch` und `url()`. Ein gewöhnlicher Link nach außen zählt als fremde Adresse; Adressen, die erst zur Laufzeit gebaut werden, findet sie nicht.

Was „fertig“ für einen Space-Auftrag heißt: Die Form ist geprüft (Vertrag, Seite, Start, lesende Wege). Ob die App tut, was verlangt war, prüft der App-Test, nicht dieser Prüfer. Bei der Abnahme wird jede App mit `HOST=127.0.0.1` gestartet. App, Testdateien und `npm test` bekommen dabei die Umgebung des Dienstes ohne seine Geheimnisse: Namen, die mit `CODING_`, `OPENFANG_`, `ANTHROPIC_` oder `CLAUDE_` beginnen oder `TOKEN`, `SECRET`, `PASSWORD`, `PASSWORT`, `SCHLUESSEL` oder `API_KEY` enthalten, fehlen (das gilt für jeden Auftrag, auch ohne `CODING_CUSTOM_AN`). Nur das eigene Prüfskript der Aufgabe behält die volle Umgebung.

Was Stufe 1 nicht tut: Der Auftrag befördert nichts. Es gibt keinen Eintrag in der Registry oder in der App und keinen Coder-Container. Der Entwurf dazu steht in `spaces/coding/CUSTOM_SPACE_ENTWURF.md` (auf dem Zweig `cc/space-coding`).

## Eigene Spaces befördern

Ein fertiger Auftrag in der Form `space` lässt sich als eigener Space auf der VM laufen lassen. Das ist ausgeschaltet, solange `CODING_CUSTOM_AN` nicht auf `1`, `true`, `ja` oder `an` steht. Ohne den Schalter gibt es keinen Knopf, `GET /api/custom` meldet `an: false`, und die beiden POST-Wege antworten 409 mit dem Satz „Eigene Spaces sind noch nicht eingeschaltet.“

Umgebung (nur Namen):

| Name | Wofür |
|---|---|
| `CODING_CUSTOM_AN` | Schalter |
| `CODING_CUSTOM_ADRESSE` | IPv4-Adresse der VM; an sie wird der Port gebunden, sie steht in der Adresse des Space (Pflicht) |
| `CODING_CUSTOM_DATEI` | Zusatzdatei mit der Liste der Spaces, Vorgabe `%LOCALAPPDATA%\VibeMind\custom-spaces.json` |
| `CODING_GITEA_URL`, `CODING_GITEA_ORG`, `CODING_GITEA_TOKEN` | Gitea für den Code |
| `CODING_VORSCHAU_VM` | ssh-Ziel der VM (dasselbe wie bei der Vorschau) |

Wege: `/seite/custom/befoerdern` mit `{"auftrag": "<id>"}` und `/seite/custom/entfernen` mit `{"kennung": "<kennung>"}`. Das sind Seitenwege wie die des Vibe-Coders, keine Wege mit Schlüssel: sie gelten nur für die eigene Seite (gleicher Ursprung, Loopback, Kopf `X-Vibemind-Seite` mit dem Zufall dieses Dienststarts); ohne das antworten sie 403. Beide antworten 202 und arbeiten im Hintergrund; ein Space, den es für die Marke der Anfrage nicht gibt, ergibt 404 mit einem Satz, ein anderer Grund dagegen 409 mit einem Satz, ein unerwarteter Fehler 500 mit „Das hat nicht geklappt. Bitte noch einmal versuchen.“ Lesen: `GET /api/custom`.

### Was vorher stimmen muss

Die Prüfungen laufen in dieser Reihenfolge und vor jedem Zugriff auf Gitea oder die VM; die erste, die nicht stimmt, ergibt 409 mit einem Satz:
1. Der Schalter ist an, und der Auftrag lässt sich lesen und hat einen Zielordner.
2. Die Form ist `space`, die Kennung ist gültig, die Abnahme steht auf `fertig`.
3. Der App-Test ist bestanden (`pruefung` steht auf `fertig_zum_testen`). Läuft er noch, steht er aus oder fehlt das Feld ganz, wird nicht befördert. Ohne den Autotest (`CODING_AUTOTEST_AN`) gibt es also keinen bestandenen App-Test, und nichts lässt sich befördern. Wer den Code von Hand nachbessert (Vibe-Coder, auch ein Zug, der nach einer Änderung scheitert, oder „Rückgängig“), macht den Auftrag wieder „ungeprüft“; erst ein neuer Test erlaubt das Befördern.
4. Der Auftrag selbst steht auf `fertig`.
5. Gerade läuft kein Zug des Vibe-Coders („Gerade bessert der Vibe-Coder nach. Bitte danach noch einmal versuchen.“).
6. `CODING_CUSTOM_ADRESSE` ist eine IPv4-Adresse, und ein Platz ist frei.

Befördert wird der Zielordner des Auftrags; `node_modules`, `.git`, `__pycache__`, `.venv` und im obersten Ordner `coverage` und `data` bleiben draußen. Der Ablauf kopiert diese Dateien zuerst in einen Schnappschuss (Temp-Ordner auf dem Rechner) und prüft danach noch einmal, ob der Auftrag geprüft ist; Gitea und das Abbild bekommen genau diesen Schnappschuss. Eine Änderung im Zielordner während des Ablaufs erreicht sie nicht.

Läuft der Space schon, heißt der Knopf „Neue Fassung übernehmen“ und fragt vorher: „„<Titel>“ läuft schon als eigener Space (Fassung <Marke>). Durch die neue Fassung ersetzen? Seine Daten bleiben erhalten.“ Stammt der laufende Space aus einem anderen Auftrag, beginnt die Frage mit „Achtung: Der laufende Space stammt aus einem anderen Auftrag.“ Die erste Beförderung fragt nicht.

### Ablauf

Der Eintrag in der Zusatzdatei wechselt auf `wird_befoerdert`, dann zeigt er nacheinander diese Sätze:
1. „Code wird in Gitea abgelegt.“ Ein privates Repository mit dem Namen der Kennung, ein Commit, dazu eine Marke `v1`, `v2` und so weiter je Beförderung (die höchste vorhandene Marke plus eins).
2. „Das Abbild wird gebaut.“ Auf der VM, mit einem festen Dockerfile (`node:20-slim`, Benutzer `node`, `DATA_DIR=/data`).
3. „Der Space wird gestartet.“ Die Datenbank-Rolle wird angelegt, ein alter Container gleichen Namens entfernt, der neue angelegt, ans interne Datenbank-Netz seines Platzes (`custom-db-<port>`) gehängt und gestartet.
4. „Der Space antwortet.“ Bis zu 40 Sekunden wartet der Dienst auf `GET /health` = 200.

Danach steht der Eintrag auf `laeuft`, mit Adresse `http://<adresse>:<port>/` und Marke; die Seite zeigt „Fassung <Marke>“. Scheitert ein Schritt, steht er auf `gescheitert` mit dem Grund, und der halbe Container wird entfernt. Den Platz gibt ein gescheiterter Eintrag nur frei, wenn sein Container sicher weg ist: gelingt das Aufräumen nicht, trägt der Eintrag `aufraeumen_offen` und hält seinen Platz. „Space entfernen“ (die Seite zeigt den Knopf auch bei gescheiterten Einträgen) räumt dann auf und gibt den Platz frei.

Befördert man einen laufenden Space erneut, ist das eine neue Fassung auf demselben Platz: der Eintrag bleibt `laeuft` und zeigt nur das Feld `neue_fassung` (`wird_befoerdert`, ab dem Start des neuen Containers `wird_gestartet`). Scheitert die neue Fassung, läuft die bisherige weiter, und die Seite zeigt den Grund unter „Dein Space läuft…“ (war ihr Container schon ersetzt, wird er mit der alten Marke neu gestartet; gelingt auch das nicht oder hat sie keine Marke, steht der Eintrag auf `gescheitert`).

Startet der Dienst neu, während etwas in Arbeit war, schließt er diese Einträge beim Start mit einem Satz („Der Dienst wurde während der Beförderung neu gestartet.“ oder „…des Entfernens…“): sie stehen dann auf `gescheitert` mit `aufraeumen_offen`. Eine laufende Fassung, deren neue Fassung noch nicht gestartet wurde, verliert nur ihr Feld `neue_fassung`; stand sie schon auf `wird_gestartet`, wird sie `gescheitert` mit `aufraeumen_offen` und dem Satz „Der Dienst wurde beim Start der neuen Fassung neu gestartet. Bitte neu befördern.“

### Was auf der VM entsteht

- Der Container `custom-<kennung>` aus dem Abbild `custom-space/<kennung>:<marke>`, mit `--restart unless-stopped`, 256 MB ohne Swap, halber CPU, höchstens 200 Prozessen, begrenztem Log (10 MB, 3 Dateien), ohne Zusatzrechte und mit schreibgeschütztem Dateisystem. Der Port (6201 bis 6203) ist nur an `CODING_CUSTOM_ADRESSE` gebunden.
- Jeder Platz hat sein eigenes Netz `custom-platz-<port>` (legt der Betreiber mit einer Firewall-Regel an); der Container kommt dort hinein, nie ins Standardnetz von Docker, und zusätzlich ins interne Datenbank-Netz seines Platzes `custom-db-<port>`. In diesem Netz sitzen nur der eine Space und die Datenbank; ein gemeinsames Netz gibt es nicht, damit die Spaces einander nicht erreichen.
- Das Volume `custom-<kennung>-daten`, unter `/data` eingehängt. Die App findet den Ordner in `DATA_DIR`.
- Ein Schema und eine Rolle in der eigenen Datenbank der Custom Spaces; das Hilfsskript `space-db` legt sie an und schreibt eine Umgebungsdatei auf der VM, die der Container einliest. Daraus kommt `DATABASE_URL`. Das Passwort verlässt die VM nie.

### Entfernen

„Space entfernen“ löscht den Container, sperrt die Datenbank-Rolle (`NOLOGIN`) und löscht den Eintrag. Es bleiben das Volume mit den Daten, das Abbild, das Repository mit seinen Marken und das Schema. Scheitert das Entfernen, steht der Eintrag auf `gescheitert` mit `aufraeumen_offen` (nie auf `laeuft` mit toter Adresse) und hält seinen Platz; ein weiteres Entfernen räumt ihn dann weg. Das ist auch der Weg für jeden anderen gescheiterten Eintrag mit `aufraeumen_offen`. Während einer Beförderung lässt sich der Space nicht entfernen.

### Marke eines Space (seit Welle 1a)

Jeder eigene Space gehört der Marke, die ihn übernommen hat. Die Marke kommt nur aus dem Einlass: Die App schickt sie im Kopf `X-VibeMind-Organisation`, und der Dienst nimmt sie nur an, wenn die Auskunft genau diese Marke erlaubt (`organisation_der_anfrage`, siehe `spaces/zugang/deploy/einlass.md`). Ohne Kopf gilt die eingestellte Organisation (`VIBEMIND_ZUGANG_ORGANISATION`); ist sie leer, gilt `vibemind`. Eine andere Marke ohne Erlaubnis ergibt 403, auf jeder Stufe, also auch auf `aus`. Vor dem ersten Kopf mit einer anderen Marke muss der Dienst darum auf `melden` oder `scharf` stehen.

- Der Eintrag in der Zusatzdatei trägt `org`, den Kurznamen der Marke. Ein Eintrag ohne `org` (Bestand) gehört `vibemind`. Das alte Feld `marke` bleibt die Fassung (`v1`, `v2`, …). Die Listen für App und Gehirn (`app`, `gehirn`) nennen `org` ebenfalls; ein Eintrag mit ungültigem `org` fehlt dort.
- `GET /api/custom` zeigt nur die Spaces der Marke der Anfrage.
- „Space entfernen“ auf einem Space einer anderen Marke ergibt 404 mit „Den Space <kennung> gibt es nicht.“, genau wie für einen Space, den es gar nicht gibt.
- Eine Kennung gehört für immer der ersten Marke, die einen Space mit ihr hatte. Das steht in einer eigenen Datei neben der Zusatzdatei: `custom-spaces-vergeben.jsonl` (gleicher Ordner, Vorgabe `%LOCALAPPDATA%\VibeMind\`). Je Zeile steht ein Objekt `{"kennung": …, "org": …}`. Die Datei wird nur angehängt (eine Zeile, dann flush und fsync) und nie neu geschrieben. Gibt es eine Kennung zweimal, gilt die erste Zeile. Nichts löscht eine Zeile, auch „Space entfernen“ nicht. Die Datei nicht von Hand kürzen oder umschreiben.
- Gelesen wird streng. Ist die Datei nicht lesbar oder eine Zeile ungültig (auch eine halbe letzte Zeile), lehnt Befördern mit „Die Liste der eigenen Spaces ist gerade nicht lesbar.“ ab. Dann wird nichts geschrieben und keine Kennung vergeben, bis jemand die Datei repariert.
- Beim ersten Gebrauch legt der Dienst die Datei einmal an. Er füllt sie aus der Zusatzdatei: aus dem alten Schlüssel `vergeben` (Stand Fix-Runde 1, danach fällt er dort weg), aus den Einträgen und aus `austragen`. Kennungen, die schon vor dieser Änderung entfernt wurden und nirgends mehr stehen, kennt die Datei nicht; eine andere Marke könnte sie übernehmen. Der Betreiber trägt sie einmal als `vibemind` nach, bevor eine andere Marke einen Space bauen kann: `docs/operations/2026-12-14-orga-marken-welle-1a-ausrollen.md`, Schritt 4.
- Ist die Zusatzdatei kein JSON, schreibt der Dienst nichts in sie, weil sonst `austragen` verloren ginge. Ist sie JSON, aber ohne gültige Liste `spaces`, sichert er sie als `.kaputt` und beginnt ohne Einträge. `austragen` und unbekannte Schlüssel behält er dabei.
- Befördern einer Kennung, die einer anderen Marke gehört (laufend, in Arbeit, gescheitert oder schon entfernt), ergibt 409 mit „Dieser Space gehört einer anderen Marke.“ Am Eintrag ändert sich nichts.
- Die Grenze von 3 Plätzen gilt für alle Marken zusammen.

Aufträge gehören ebenfalls einer Marke. Ein neuer Auftrag (`POST /api/auftrag`) trägt `org`, die Marke der Anfrage. Ein Auftrag ohne `org` (Bestand) gehört `vibemind`. Ein Auftrag mit ungültigem `org` gehört keiner Marke und ist für niemanden zu sehen.

- Jeder Weg, der einen Auftrag liest oder ändert, sieht nur Aufträge der Marke der Anfrage. Das gilt für `/api/liste`, `/api/stand`, `/api/ergebnis`, `/api/protokoll`, `/api/aufgaben`, `/api/pruefung` (auch `/bild`), `/api/vibe/verlauf`, `/api/abbrechen`, `/api/pruefung/nachholen` und die Seitenwege `/seite/vibe/zug`, `/seite/vibe/rueckgaengig`, `/seite/vorschau` und `/seite/custom/befoerdern`.
- Ein Auftrag einer anderen Marke antwortet genau wie ein fehlender: 404 mit demselben Text. Befördern eines solchen Auftrags ergibt 404 mit „Auftrag <kennung> gibt es nicht“.
- Ohne Kennung nimmt ein Weg den neuesten Auftrag der eigenen Marke.
- Die Sandbox der Vorschau ist für alle Marken dieselbe. `/api/oberflaechen` nennt den Auftrag darin nur der Marke, der er gehört; eine andere Marke sieht dieselbe Karte wie für eine fremde App.
- `tests/test_auftrag_marke.py` hält jeden Weg unter `/api` und `/seite` in einer Tabelle. Ein neuer Weg ohne Tabelle lässt den Test scheitern.

Bereiche beim Zugangsdienst: Sobald ein Space läuft, trägt der Dienst seine App-Kennung (`custom-<kennung>`, `_` wird `-`) in die Bereiche seiner Marke ein (`POST /v1/verwaltung/<marke>/bereiche/<kennung>`). Beim Entfernen trägt er sie vor dem Löschen des Eintrags wieder aus (`DELETE` auf denselben Weg). Beides steht in `zugang_bereiche.py`.

| Name | Wofür |
|---|---|
| `CODING_ZUGANG_SCHLUESSEL_FILE` | Pfad zu einer Datei mit einem Schlüssel des Zugangsdienstes (`vmk_…`, nur dieser Wert, Leerraum am Rand zählt nicht). Die Kennung dieses Schlüssels muss beim Zugangsdienst in `ZUGANG_CUSTOM_SCHLUESSEL` stehen, sonst antwortet er 403 |
| `VIBEMIND_ZUGANG_URL` | dieselbe Adresse wie beim Einlass, dieselbe Regel: https, oder http nur zum eigenen Rechner |

- Fehlt die Einstellung, die Datei oder ihr Schlüssel, oder gilt die Adresse nicht, gibt es keinen Aufruf, nur eine Zeile im Log. Der Space läuft trotzdem.
- Der Aufruf geht ohne Zwischenrechner aus der Umgebung, folgt keiner Weiterleitung und wartet höchstens 5 Sekunden. Der Schlüssel steht nie im Log.
- Eingetragen gilt nur, wenn der Zugangsdienst mit 200 antwortet und die Kennung in seiner Liste steht. Der Eintrag bekommt `bereich_offen: true` im selben Schreiben wie `laeuft`; erst ein gelungenes Eintragen nimmt das Feld weg. Stirbt der Dienst dazwischen, bleibt es also offen. Der Dienst versucht es alle 5 Minuten erneut.
- Beim Start trägt der Dienst einmal jeden laufenden Space ein, auch Bestand von vor den Bereichen. Das Eintragen ist wiederholbar; ein Space, der schon drin ist, bleibt einmal drin. Ohne diesen Durchgang verschwänden die bisherigen Spaces von `vibemind` aus der App, sobald sie nach Bereichen filtert. Ist die Zusatzdatei dabei nicht lesbar, holt der nächste Durchgang ihn nach.
- Scheitert das Austragen, wird der Space trotzdem entfernt. Die Austragung steht dann offen in der Zusatzdatei (`austragen`) und wird ebenso nachgeholt. Läuft unter derselben Kennung wieder ein Space derselben Marke, entfällt sie.
- Lässt sich auch die offene Austragung nicht festhalten (Zusatzdatei nicht schreibbar), bleibt der Eintrag stehen: `gescheitert` mit `aufraeumen_offen` und dem Satz „Der Space ist entfernt, aber die Marke hat ihn noch in ihren Bereichen. Bitte „Space entfernen“ noch einmal versuchen.“ Der Platz bleibt belegt, bis ein neuer Versuch das Austragen schafft.
- Ein Eintrag in den Bereichen einer Marke allein reicht nie: Jeder Admin einer Marke kann eine `custom-…`-Kennung in ihre Bereiche schreiben. Der Dienst prüft deshalb bei jedem Weg zusätzlich das `org` des Eintrags.
- Grenze: Die Seite eines Space läuft direkt auf seinem Port der VM; der Dienst leitet sie nicht weiter und kann sie darum nicht nach Marke sperren (siehe „Grenzen“).

### Nach einem Neustart der VM

Ein Space kommt mit dem Wellen-Start der VM wieder (`--restart unless-stopped`). Antwortet er danach nicht, startet man ihn neu, indem man den Auftrag noch einmal befördert (eine neue Fassung auf demselben Platz), oder man fragt den Betreiber. Die Netze `custom-platz-<port>` müssen dafür auf der VM vorhanden sein.

### Grenzen

- Genau 3 Plätze. Ist keiner frei, kommt „Es laufen schon 3 eigene Spaces. Entferne zuerst einen.“
- 256 MB Arbeitsspeicher je Space.
- Erreichbar nur über die Tailnet-Adresse der VM (zum Beispiel `100.64.0.1`); der Port ist nicht öffentlich.
- Die Seite eines Space hat keine Anmeldung. Wer die Adresse im Tailnet erreicht, sieht sie, gleich welcher Marke der Space gehört. Die Trennung nach Marke gilt nur in diesem Dienst, in der App und im Gehirn.
- Die App zeigt einen neuen Space erst nach einem Neustart der App.
- Die gebaute App hat noch keinen Datenbank-Treiber. `DATABASE_URL` liegt bereit, die Daten liegen aber als JSON-Dateien unter `DATA_DIR`. Bei der Abnahme bekommt die App dafür einen temporären Ordner, der danach verschwindet.
- Ein beförderter Space ist über das Gehirn noch nicht erreichbar.

## Stufe 6: Agent und MCP

Ein beförderter Space bekommt einen eigenen Agenten (`space-<kennung>`) in OpenFang und wird dem Gehirn bekannt gemacht. Der Entwurf steht in `docs/superpowers/specs/2026-12-03-custom-space-agent-design.md`. Alles hier gilt nur mit `CODING_CUSTOM_AN`.

### Neue Teile

- `space_mcp.py`: die MCP-Prüfung in der Abnahme. Sie ruft `initialize`, schickt die Benachrichtigung `notifications/initialized` (erwartet 202 oder 204, auch 200 mit `application/json`), dann `tools/list` und `tools/call` für lesende Werkzeuge. Je Aufruf 20 s, insgesamt 20 s mal höchstens 3 Aufrufe, höchstens 30 Aufrufe, je Antwort höchstens 64 KB.
- `openfang_anbindung.py`: legt die Vorlage `custom-<kennung>.toml` an (Unterstriche der Kennung werden zu `-`), Ordner aus `CODING_OPENFANG_VORLAGEN`, Kategorie `devtools`, `[catalog] admission = "admitted"`, Transport http auf `http://<adresse>:<port>/mcp`. Reihenfolge: reload, add, bei 409 reconnect, dann den alten Agenten `space-<kennung>` löschen und mit `POST /api/agents` neu anlegen. Meldet add `connected: false` oder reconnect eine andere Werkzeugzahl als der Vertrag, gilt der MCP-Weg als nicht erreicht: kein Agent, Integration und Vorlage werden wieder abgeräumt. Ein Titel mit Steuerzeichen oder über 80 Zeichen wird in der Vorlage durch die Kennung ersetzt. Abbinden entfernt Agent, Integration und Vorlage.
- `gehirn_anbindung.py`: `POST /api/cortex/custom/aufnehmen` und `/api/cortex/custom/entfernen` auf `CODING_GEHIRN_URL`, nur lokal. Das Gehirn muss genau diese Wege anbieten; das ist Sache seiner eigenen Sitzung.

### Umgebung (nur Namen)

| Name | Wofür |
|---|---|
| `OPENFANG_URL` | Adresse von OpenFang (nur lokal) |
| `OPENFANG_API_KEY` | Zugang zu OpenFang; nur aus der Umgebung gelesen, nie geloggt |
| `CODING_OPENFANG_VORLAGEN` | Ordner für die Vorlagen der Spaces |
| `CODING_SPACE_AGENT_MODELL` | Pfad zu einer TOML-Datei mit nur einer Tabelle `[model]`, ohne Schlüsselzeilen |
| `CODING_GEHIRN_URL` | Adresse des Gehirns (nur lokal) |

### Einmalig bei der Koordination (je mit Betreiber-Ja)

1. Den Vorlagen-Ordner in `[extensions] template_dirs` von OpenFang eintragen, dann OpenFang ein Mal neu starten.
2. Die `[model]`-Datei anlegen.
3. 8163 mit den oben genannten Namen neu starten.

### Befördern und Entfernen

- Die Abnahme verlangt jetzt `space.agent.json`, einen funktionierenden Weg `/mcp` und einen nicht durchsichtigen Seitenhintergrund.
- Beim Befördern bestätigt die Seite die Beschreibung des Agenten (Name, Auftrag, je Werkzeug „(schreibt)“ und die kurze Beschreibung aus dem Vertrag) und schickt den Fingerabdruck mit. Er umfasst `space.agent.json` und `space.vertrag.json`. Hat sich eine der beiden Dateien seitdem geändert, antwortet der Dienst 409 „Die Beschreibung des Agenten hat sich geändert…“; man bestätigt dann neu.
- Danach wird der Agent angebunden und das Gehirn gefragt. Im Eintrag steht unter `anbindung.openfang`:
  - `angebunden`: Agent, Integration und Vorlage stehen.
  - `nicht_angebunden`, mit einem Satz: der Space läuft, aber ohne Agent. Ursachen: keine gültige Agenten-Datei; der Agent (oder der Vertrag) ist zu groß für die Liste; der Eintrag ließ sich nicht schreiben; OpenFang ist nicht erreichbar oder ein einmaliger Schritt oben fehlt; OpenFang erreicht den MCP-Weg des Space nicht. Nach Behebung erneut befördern. Scheitert das Anbinden einer neuen Fassung, wird die alte Anbindung gelöst (Gehirn, Agent, Integration).
  - `abbinden_offen`: der Agent ließ sich nicht abbinden – beim Entfernen oder weil eine Beförderung scheiterte, während OpenFang noch auf den Platz zeigte. Der Eintrag bleibt `gescheitert` mit `aufraeumen_offen`, der Platz bleibt gesperrt, „Space entfernen“ (oder eine neue Beförderung) versucht es noch einmal.
- `gehirn_stand`: `frei` heißt, das Gehirn hat den Space aufgenommen. „Gehirn: nicht frei“ heißt, es hat ihn nicht freigegeben; die Meldung nennt `treffer` und `faelle`. Der Space läuft trotzdem, ist aber im Chat nicht erreichbar, bis das Gehirn ihn freigibt.
- Entfernen in dieser Reihenfolge: Gehirn (abmelden), dann Agent, Integration und Vorlage in OpenFang, dann wie bisher Container und Eintrag. Ein Space, der nie angebunden war (kein Feld `anbindung` oder `nicht_angebunden`, und kein `agent`), wird ohne Gehirn und ohne OpenFang entfernt; dafür braucht es weder `OPENFANG_URL` noch ein laufendes OpenFang.
- Scheitert eine Beförderung und war der Space angebunden (`angebunden` oder `abbinden_offen`), wird vor dem Aufräumen des Containers in derselben Reihenfolge abgebunden.

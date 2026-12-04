# Entwurf: Ein gebautes Projekt als eigenen Custom Space befördern

Stand 2026-12-01. Entwurf zur Entscheidung, nichts davon ist gebaut.

## Ziel

Wer im Project Space ein Projekt gebaut hat, bekommt am Ende eine Option:
„Als eigenen Space übernehmen“. Danach erscheint das Projekt in VibeMind als
eigener Space, mit eigener Seite, eigenen Events und eigenem Agenten.

Festgelegt vom Nutzer:
- Es entstehen nur **neue** Spaces. Bestehende Spaces werden auf diesem Weg nicht erweitert.
- Die Beförderung ist eine **Option**, kein Automatismus. Ein Projekt bleibt ein Projekt, bis jemand sie wählt.
- Custom Spaces laufen dauerhaft **auf der VM**, nicht am PC.
- Die Daten der Custom Spaces liegen in einer **zweiten, eigenen Datenbank** auf der VM, darin ein Schema je Space. Die Haupt-Datenbank bleibt für Custom Spaces gesperrt.
- Der Code liegt in **Gitea** (auf der VM vorhanden), nicht in losen Ordnern.
- Gleichzeitig laufen **höchstens 3** Custom Spaces. Die Grenze ist einstellbar; beim vierten lehnt das Befördern mit einem klaren Satz ab.

## Ziel (Nutzer, 2026-12-01: „bau erst einmal alles zu Ende; letzter Schritt ist die Abnahme mit mir, live“)

**Ziel:** Der Nutzer bestellt im Project Space einen Space, sieht ihm beim Bauen und Testen zu, wählt
„Als eigenen Space übernehmen“ und hat ihn danach als eigenen Space in VibeMind: mit eigener
Seite, eigenem Code in Gitea, eigenen Daten in der zweiten Datenbank und über das Gehirn
erreichbar. Der Probe-Space ist „Belege und Kosten“ (siehe `docs/superpowers/specs/2026-12-01-finance-plan.md`).

**Fertig heißt:**
1. Stufe 1 ist im Betrieb (erledigt: master 11023193, Dienst 8163 seit 2026-12-01 17:27).
2. Stufe 3: Gitea ist begrenzt und angebunden, die zweite Datenbank läuft, ein Custom Space läuft als eigener Container auf der VM.
3. Stufe 4: Der Knopf „Als eigenen Space übernehmen“ befördert einen geprüften Stand; der Space erscheint in der App. „Space entfernen“ nimmt ihn heraus.
4. Stufe 2: Der Vibe-Coder arbeitet in einem eigenen Container neben der Sandbox.
5. Stufe 5: Events des Custom Space laufen über das Gehirn.
6. **Letzter Schritt: Abnahme mit dem Nutzer, live.** Erst dort läuft der echte Auftrag „Belege und Kosten“ mit dem Abo. Vorher gibt es keinen echten Lauf.

**Reihenfolge:** 3, dann 4, dann 2, dann 5. Stufe 3 und 4 ergeben zusammen den sichtbaren Weg
(bauen, prüfen, übernehmen, sehen); Stufe 2 und 5 hängen nicht davon ab.

**Wer was macht:** Coding-Space und VM-Aufbau diese Sitzung (VM-Eingriffe mit Claim und Bescheid).
Anzeige in der App: die Sitzung der Hülle. Registry und Routing: die Sitzung des Gehirns.
Merge, Push und Neustarts: die Koordination.

## Was es schon gibt und was wir wiederverwenden

| Baustein | Wo | Rolle im Entwurf |
|---|---|---|
| Space-Vertrag und Glossar | `spaces/_contract/` | Die Form, die ein Custom Space erfüllen muss. |
| Intake | `space_cli intake --contract <datei>` | Prüft einen Vertrag und meldet Lücken. Wird der Prüfer der Beförderung. |
| Registry | `config/space_agent_registry.yml` | Entscheidet, welcher Agent ein Event bekommt. Bleibt unangetastet; Custom Spaces kommen über eine eigene Zusatzdatei. |
| Engine, Abnahme, App-Tester | `spaces/coding/` | Bauen, prüfen und bedienen das Projekt wie heute. |
| Sandbox und Vorschau | VM, `project-space-vorschau` | Bleibt die Wegwerf-Umgebung zum Bauen und Testen. |

## Ablauf

1. **Bauen als Space.** Der Auftrag trägt die Art „Space“. Die Engine startet aus einem
   Gerüst, das die Form schon mitbringt: Sidecar mit Status-Probe, eine Seite, ein
   Vertrag mit Prefix, Tools und Events, eigene Tests.
2. **Abnahme mit festem Prüfer.** Für die Art „Space“ gibt es einen festen Prüfer:
   Intake ohne Lücken, Status-Probe antwortet, Seite lädt im Rahmen, Tests grün.
   Damit endet die Abnahme nicht mehr mit „ungeprüft“.
3. **App-Test.** Der App-Tester bedient die Seite so, wie VibeMind sie einbettet.
4. **Angebot.** Sind Abnahme und App-Test grün, zeigt der Auftrag den Knopf
   „Als eigenen Space übernehmen“. Vorher gibt es ihn nicht.
5. **Befördern.** Ein eigener Schritt mit ausdrücklichem Ja:
   - Der geprüfte Stand wird aus dem Auftragsordner in die Ablage der Custom Spaces kopiert.
   - Der Sidecar des Space wird dauerhaft gestartet (nicht in der Sandbox).
   - Der Space wird in der Zusatzdatei der Registry eingetragen; der Agent wird erzeugt.
   - Die VibeMind-App zeigt den Space in ihrer Liste.
6. **Zurücknehmen.** „Space entfernen“ stoppt den Sidecar und trägt ihn aus. Die Daten
   bleiben liegen, bis sie ausdrücklich gelöscht werden.

## Form eines Custom Space (Mindestumfang)

- **Vertrag** `<id>.contract.yaml`: id, Beschreibung, genau ein Prefix, Capabilities mit `writes`.
- **Sidecar**: ein Prozess mit eigener Adresse, Status-Probe, Tools als MCP-Server.
- **Seite**: eine eingebettete Oberfläche, die ohne fremde Adressen auskommt.
- **Tests**: laufen ohne Netz und ohne Abo.
- **Keine Geheimnisse** im Code. Was der Space braucht, fordert er über den vorhandenen Weg an (`plugin-setup`).

## Wo ein Custom Space lebt

Custom Spaces sind persönlich. Sie gehören deshalb **nicht** ins öffentliche Repo.

- **Code und Vertrag:** ein Repository je Space im Gitea der VM, außerhalb des öffentlichen Repos.
- **Registry:** eigene Zusatzdatei neben der Haupt-Registry. Die Haupt-Registry bleibt, wie sie ist.
- **Prefix:** jeder Custom Space bekommt einen Prefix unter einem festen Namensraum (`custom.<id>.`),
  damit er nie mit einem eingebauten Space kollidiert.
- **Laufzeit:** auf der VM, ein eigener Container je Space mit Speichergrenze. Er erreicht nur sein
  Schema in der eigenen Datenbank der Custom Spaces, nicht die Haupt-Datenbank, nicht das Gehirn
  und keine anderen Spaces.
  Der Container hängt an einem eigenen Netz, nicht am Standardnetz, und startet nach einem
  Neustart der VM über den Wellen-Weg mit. Der PC erreicht Seite und Tools über einen Tunnel,
  wie heute die Vorschau.

## Code: ein Repository je Projekt in Gitea

Auf der VM läuft bereits ein Gitea mit eigener Datenbank und einem Runner. Im Code des
Coding-Space wird es bisher nicht benutzt.

- Jedes Projekt der Art „Space“ bekommt ein eigenes Repository. Die Engine legt den ersten
  Stand dort ab, der Vibe-Coder committet jeden Zug dorthin. „Rückgängig“ wird ein Revert.
- Der Coder-Container und die Sandbox holen den Code aus dem Repository. Das Kopieren vom
  PC auf die VM entfällt.
- Der Runner lässt bei jedem Stand die Tests des Space laufen. Die Abnahme liest das Ergebnis,
  statt die Tests selbst zu starten.
- **Befördern** heißt: der geprüfte Stand bekommt eine Marke (Tag). Der dauerhafte Container
  wird genau aus dieser Marke gebaut. Ein späterer Stand ersetzt ihn erst nach neuer Abnahme,
  neuem App-Test und neuem Ja.
- Jedes Projekt hat einen eigenen Zugang, der nur sein Repository schreiben darf. Der Zugang
  liegt im Coder-Container, nie in der Sandbox.
- Vorab zu klären: Gitea ist heute auf allen Schnittstellen der VM erreichbar (Web und SSH).
  Das gehört vor der Nutzung auf Loopback, Tunnel oder Tailnet begrenzt.

## Daten: eigene Datenbank, darin ein Schema je Space

Für Custom Spaces läuft auf der VM ein eigener Postgres-Container, getrennt von der
Haupt-Datenbank: eigenes Volume, Speichergrenze, eigenes Netz, kein veröffentlichter Port,
eigene tägliche Sicherung. Erzeugter Code erreicht die Haupt-Datenbank damit nie.
Braucht ein Custom Space später Daten aus VibeMind, läuft das über ein Tool des
zuständigen Space, nicht über die Datenbank.

- Beim Befördern entsteht ein Schema `custom_<id>` und eine eigene Datenbank-Rolle, die
  **nur** in diesem Schema lesen und schreiben darf. Kein Zugriff auf andere Schemas,
  keine Rechte, Rollen oder Erweiterungen anzulegen.
- Die Zugangsdaten der Rolle stehen nie im Code und nie im Vertrag. Der Betrieb legt sie
  beim Befördern in die Umgebung des Containers.
- Der Container des Space hängt am Netz der eigenen Datenbank und erreicht dort nur deren Port.
  An der Sperre der Haupt-Datenbank ändert sich nichts, es gibt keine Ausnahme.
- Die Tabellen legt der Space über Migrationsdateien an, die zum geprüften Stand gehören.
  Die Abnahme lässt sie gegen ein leeres Wegwerf-Schema laufen.
- Grenzen je Space: Verbindungen, Laufzeit einer Abfrage, Größe des Schemas.
- „Space entfernen“ sperrt die Rolle sofort. Das Schema bleibt, bis es ausdrücklich
  gelöscht wird; vor dem Löschen gibt es eine Sicherung.
- Schreibende Capabilities prüft der Truth-Validator gegen dieses Schema, mit einer
  eigenen, nur lesenden Rolle.

## Sicherheitsgrenzen

- Befördert wird nur ein Stand, den Abnahme und App-Test geprüft haben. Wurde danach
  repariert und nicht neu geprüft, gibt es kein Angebot.
- Schreibende Capabilities brauchen laut Vertrag einen Truth-Validator. Fehlt er, meldet
  der Intake eine Lücke, und der Space wird nicht befördert.
- Der Agent eines Custom Space sieht nur die Tools seines eigenen Space.
- Der Code eines Custom Space ist erzeugter Code. Er läuft isoliert und bekommt keine
  Abo-Anmeldung und keine Schlüssel anderer Dienste.
- Jede Beförderung und jedes Entfernen ist eine eigene Entscheidung des Betreibers.

## Stufe 2: Coder näher am Code (Entwurf vom 2026-12-01, zur Entscheidung)

**Heute:** Der Vibe-Coder ist die Abo-CLI am PC. Der Dienst ruft sie über die Startdatei des Agenten
`coding-vibe`; dahinter liegen am PC die Prüfung der Programmdatei, die Werkzeugliste, das Budget und
`--restricted` auf den Auftragsordner. Nach jedem Zug werden die geänderten Dateien auf die VM kopiert,
Befehle laufen per `docker exec` in der Sandbox.

**Was Stufe 2 bringen soll:** Der Coder arbeitet dort, wo die App läuft (gleiche Umgebung, kein Kopieren
vor einem Befehl), und der PC wird entlastet: die CLI braucht dort Arbeitsspeicher, der knapp ist.

**Was sich in jedem Fall dreht:** Geändert wird dann auf der VM. Abnahme, Historie („Rückgängig“) und das
Hochladen nach Gitea lesen aber den Auftragsordner am PC. Nach jedem Zug müssen die Änderungen also von der
VM zurück zum PC, statt wie heute vom PC zur VM. Das Kopieren entfällt nicht, es wechselt die Richtung.

### Drei Wege

| | A: eigener Coder-Container mit der CLI | B: zweiter Agent in `coding-claw` | C: so lassen |
|---|---|---|---|
| Was es ist | Neues Abbild mit der Abo-CLI auf der VM, hängt das App-Volume ein | In `coding-claw` (läuft schon für den App-Tester) kommt ein Agent `vibe-coder` dazu, dessen Arbeitsordner das App-Volume ist | CLI bleibt am PC |
| Abo-Anmeldung | Neue Anmeldung auf der VM nötig | Die vorhandene von `coding-claw` | Die vorhandene am PC |
| Schutz um den Abo-Aufruf | Prüfung der Programmdatei, Werkzeugliste und Budget liegen am PC und würden umgangen; müssten auf der VM neu gebaut werden | Wie beim App-Tester: feste Werkzeugliste in der Config, eigene Tagesgrenze im Dienst, Herzschlag aus | Unverändert |
| Neues auf der VM | Abbild, Container, Anmelde-Volume | Ein Volume-Mount und ein Agent in der vorhandenen Config | Nichts |
| Befehle (Tests, Bau) | Könnte der Coder selbst ausführen | Bleiben beim Dienst und laufen in der Sandbox wie heute; der Agent bekommt nur Datei-Werkzeuge | Wie heute |
| Entlastung des PCs | Ja | Ja | Nein |
| Aufwand | Groß | Mittel | Keiner |

### Empfehlung: Weg B, mit einer Vorprobe

Weg B erweitert, was es schon gibt, braucht keine zweite Abo-Anmeldung und keinen zweiten Schutzbau. Der
Agent bekommt bewusst **nur Datei-Werkzeuge im Arbeitsordner und keine Befehlsausführung**: im Container von
`coding-claw` liegt die Abo-Anmeldung, und ein Agent mit freier Befehlsausführung könnte sie lesen.

Vor dem Bau steht eine Vorprobe, weil eines nicht belegt ist: ob sich die Datei-Werkzeuge eines
OpenClaw-Agenten verlässlich auf seinen Arbeitsordner begrenzen lassen. Die Probe läuft mit einem
Wegwerf-Agenten und einem leeren Wegwerf-Volume, ohne echten Auftrag; sie kostet wenige Abo-Aufrufe.
Hält die Begrenzung nicht, bleibt Weg C.

**Bausteine von Weg B:**
1. `coding-claw`: App-Volume eingehängt, Agent `vibe-coder` mit eigenem Modell ohne Ausweich-Modell,
   Werkzeugliste nur Datei-Werkzeuge, Herzschlag aus. Eingriff an der VM, mit dem Ja des Nutzers und Claim.
2. Coding-Dienst: ein zweiter Aufrufer für `vibe.zug`, der den Agenten über das Gateway ruft (derselbe Tunnel
   wie beim App-Tester), nur wenn die Sandbox gerade diesen Auftrag trägt. Schalter, eigene Tagesgrenze.
3. Rückweg der Änderungen: nach dem Aufruf holt der Dienst die geänderten Dateien aus dem Volume in den
   Auftragsordner (nur reguläre Dateien, keine Pfade nach außen, Mengen- und Größengrenze) und committet sie
   wie heute. Erst danach gilt der Zug als gemacht.
4. Die Markierung „von Hand nachgebessert, ungeprüft“ gilt unverändert.

**Was offen bleibt, auch mit Weg B:** Der Text der getesteten App kann den Agenten beeinflussen (das gilt
heute schon). Neu ist, dass der Agent im Container mit der Abo-Anmeldung läuft; deshalb keine
Befehlsausführung und die Vorprobe.

## Anzeige in der App (Auskunft der Hüllen-Sitzung, 2026-12-01, nur gelesen)

- **Heute:** Die Liste der externen Spaces steht fest im Code der App (`external-spaces.js`),
  nur die Adressen kommen aus der Umgebung. Es gibt keine Datei und keine Registry dafür.
- **Kleinste Stelle:** `resolveSpaces()` in `external-spaces.js` hängt die Einträge einer
  Zusatzdatei an die Liste an. Alles Weitere (Reiter, Tor in der 3D-Szene, Wechsel, IPC)
  arbeitet schon auf dieser Liste und braucht keinen eigenen Handler.
- **Zusatzdatei:** liegt außerhalb des Repos und enthält je Space nur `id`, `label`, `icon`,
  `color`, `url`.
  - `id` wird gegen ein Muster geprüft und darf keine vorhandene id überschreiben.
  - `url` nur http/https.
  - Die Plätze in der 3D-Szene stehen fest im Code (drei Plätze, passend zur Obergrenze),
    nicht in der Datei: die Tests verlangen einen Mindestabstand zwischen Spaces.
  - Nicht aus der Datei zulassen: Schlüssel, Zugangsarten, Preload, lokale Seiten, Aussehen.
    Über diese Felder kämen Schlüssel, Cookies oder eine Brücke in die Seite.
- **Laufender Betrieb:** Im ersten Schritt braucht ein neuer Custom Space einen Neustart der
  App; die Liste wird nur beim Start gelesen. Ohne Neustart bräuchte es eine Methode zum
  Hinzufügen im Manager und eine Nachricht an den Renderer. Entfernen im Betrieb gibt es
  heute gar nicht.
- **Vorgaben für die Seite eines Custom Space:**
  - Sie läuft als eigene Ansicht (BrowserView), nicht im iframe, mit eigener Partition:
    eigene Cookies, kein Node, kein Preload.
  - Sie braucht einen erkennbaren `<title>` und muss schnell 200 liefern; sonst zeigt die
    App eine Statuskarte.
  - Neue Fenster öffnen sich im Browser.
  - Die App gibt der Seite nichts mit. Braucht ein Custom Space eine Anmeldung, löst er sie
    selbst; eine eigene Zugangsart in der Hülle käme später und nie aus der Zusatzdatei.

## Events über das Gehirn (Auskunft der Gehirn-Sitzung, 2026-12-01, nur gelesen)

- **Heute:** Gehirn und Sprachteil lesen genau eine Registry-Datei. Einen Weg für eine
  zweite Quelle gibt es nicht. Die Umgebungsvariable für den Pfad ersetzt die Datei, sie
  fügt nichts hinzu.
- **Kleinste Stelle:** eine Funktion in `core/space_contract.py`, die die Hauptdatei liest
  und die Spaces einer Zusatzdatei dazunimmt. Regeln: nur Kennungen und Prefixe unter
  `custom.`, die Hauptdatei gewinnt, ein doppeltes Event ist ein Fehler. Im Sprachteil
  dieselbe Mischung im Loader der Registry.
- **Was mitziehen muss (das ist der große Teil):**
  - Vier Stellen im Gehirn lesen die Datei selbst und müssten auf die neue Funktion umgestellt werden.
  - Vier Skripte haben den Pfad fest, darunter das Skript, das die Agenten erzeugt. Ohne
    Zusatzdatei entsteht für einen Custom Space kein Agent.
  - **Routing-Kopf:** Er baut seine Liste der Spaces beim Start und verwirft seinen gelernten
    Stand, sobald die Liste abweicht. Custom Spaces dürfen deshalb **nicht** in diese Liste.
    Sie sind über Event und Prefix erreichbar, nicht über den gelernten Kopf.
  - Der Navigator hat die Liste der Spaces fest im Code; die Zustandsprüfung der Registry
    meldet einen Space, der dort fehlt.
  - Die Abschrift des Verzeichnisses im Repo darf keine Custom Spaces enthalten.
  - Verträge werden per Ordner gelesen; für Verträge außerhalb des Repos braucht es einen zweiten Ordner.
  - Die Zusatzdatei muss in beide Gehirn-Container eingehängt werden. Das ist eine Änderung
    am Stack und läuft über die Koordination.
- **Laufender Betrieb:** Ein Teil des Gehirns liest die Registry bei jedem Aufruf, ein anderer
  nur beim Start. Ein neuer Custom Space ist deshalb erst nach einem Neustart des Gehirns
  einheitlich sichtbar.

**Folge für die Stufen:** Die Anzeige in der App ist klein (eine Stelle). Die Anbindung an das
Gehirn ist groß und berührt viele Stellen. Deshalb wird Stufe 4 geteilt: erst der Space als
Seite in der App (bedienbar von Hand), danach als eigene Stufe die Events über das Gehirn.

## Festlegungen für Stufe 3 und 4 (nach Erkundung der VM, 2026-12-01, nur gelesen)

- **Gitea:** Das vorhandene Gitea der VM ist der Spiegel der eigenen Repositories und wird
  laufend benutzt. Custom Spaces bekommen dort eine eigene, private Organisation
  `custom-spaces` und einen eigenen Zugang, der nur in dieser Organisation schreiben darf.
  An den Ports und an der Einrichtung des Spiegels ändert dieser Entwurf nichts; ob Gitea
  enger begrenzt wird, entscheidet, wer den Spiegel betreibt.
- **Erreichbarkeit vom PC:** Die Seite eines Custom Space muss dauerhaft erreichbar sein, auch
  wenn keine Vorschau läuft. Der Tunnel der Vorschau endet mit der Sandbox und taugt dafür
  nicht. Jeder Custom Space bindet deshalb einen festen Port (drei Plätze) nur an die
  Tailnet-Adresse der VM. Die Adresse steht nur in der Zusatzdatei außerhalb des Repos.
- **Daten im ersten Schritt:** Die Engine baut heute Apps ohne npm-Pakete; eine solche App hat
  keinen Datenbank-Treiber. Die zweite Datenbank und ein Schema je Space werden in Stufe 3
  angelegt und dem Container als Umgebungsvariable übergeben. Bis die Engine Spaces mit einem
  Treiber baut, speichert ein Space in Dateien unter `DATA_DIR`, einem eigenen Volume. Der
  Auftragstext an die Engine nennt `DATA_DIR`, damit Daten einen Neustart überstehen.
- **Wellen-Weg:** Die letzte Welle des Skripts startet alles, was vorher lief. Custom Spaces
  brauchen dort keinen eigenen Eintrag.
- **Speicher:** je Space 256 MB Grenze, die Datenbank 512 MB. Die VM hatte beim Erkunden rund
  6 GB frei.

## Stufen

| Stufe | Inhalt | Für sich nutzbar |
|---|---|---|
| 1 | Auftragsart „Space“: Gerüst und fester Prüfer (Intake, Status-Probe, Seite, Tests) | Ja: Projekte entstehen in Space-Form und werden echt abgenommen. |
| 2 | Coder-Container neben der Sandbox | Ja: schnelleres Arbeiten am laufenden Projekt. |
| 3 | Gitea-Anbindung, eigene Datenbank, Zusatz-Registry und Laufzeit für Custom Spaces | Voraussetzung für Stufe 4. |
| 4 | Knopf „Als eigenen Space übernehmen“ und „Space entfernen“; der Space erscheint als Seite in der App (nach Neustart der App) | Ja: der Space ist da und von Hand bedienbar. |
| 5 | Events über das Gehirn: Custom Spaces neben der Registry, eigene Zielart direkt zur Schnittstelle, kein Agent, kein Modell; ausgelöst nur über genaue Ereignisnamen, etwa von der Seite des Space (nach Neustart des Gehirns) | Ja: die Seite des Space kann über das Gehirn handeln. |
| 6 | Space Agent (Nutzer, 2026-12-01: „Später sollen wir noch den Space Agent mit anhängen, wie der zu bauen ist.“): jeder Custom Space bekommt einen eigenen Agenten; die Beschreibung, wie er zu bauen ist, hängt am Space | Ja: der Space ist per Sprache und Chat erreichbar. |

## Stufe 6: Space Agent (später, noch zu entwerfen)

Der Nutzer will, dass an einem Custom Space auch sein Space Agent hängt, mit der Angabe, wie er zu bauen ist.
Das kommt nach Stufe 5 und braucht einen eigenen Entwurf. Was schon feststeht:

- In Stufe 5 gibt es bewusst keinen Agenten: Ereignisse gehen direkt an die Schnittstelle des Space, nichts
  aus dem erzeugten Vertrag gelangt in einen Modell-Prompt.
- Ein Space Agent dreht genau das um: Damit der Nutzer den Space per Sprache oder Chat benutzen kann, muss ein Modell
  wissen, was der Space kann. Der Entwurf muss deshalb klären, **welcher Text** dafür in einen Prompt darf und
  **wer ihn geprüft hat**. Naheliegend: nicht die freie Beschreibung aus erzeugtem Code, sondern eine
  Agenten-Beschreibung, die beim Befördern mit angezeigt und vom Nutzer bestätigt wird.
- Zu entwerfen: Form der Agenten-Beschreibung (Name, Auftrag, erlaubte Tools aus dem Vertrag), wo sie liegt
  (im Repository des Space in Gitea), wie daraus der Agent entsteht (heute erzeugt ein Skript die Agenten aus
  der Registry), wie Antworten des Space als Daten und nicht als Anweisungen beim Agenten ankommen, und was
  ein Agent je Space auf dem Abo kostet.

## Offene Fragen

1. ~~Wo laufen Custom Spaces dauerhaft?~~ Entschieden am 2026-12-01: auf der VM.
2. ~~Daten~~ Entschieden am 2026-12-01: eigene zweite Datenbank auf der VM, darin ein Schema je Space.
3. ~~Zusatz-Registry~~ Beantwortet am 2026-12-01, siehe „Events über das Gehirn“: heute nur eine Datei; eine Zusatzdatei braucht Änderungen an Gehirn, Sprachteil und Skripten.
4. ~~Anzeige~~ Beantwortet am 2026-12-01, siehe „Anzeige in der App“: Zusatzdatei an einer Stelle, erster Schritt mit Neustart der App.
5. ~~Obergrenze~~ Entschieden am 2026-12-01: höchstens 3 gleichzeitig, einstellbar.

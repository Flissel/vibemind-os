# Umweg am Werkzeug-Dienst der Zentrale vorbei: Befund und Vorschlag (22.12.2026)

Stand: nur gelesen (Code, Konfiguration, an der Zentrale nur Lese-Befehle). Nichts geändert, kein Aufruf über den
Umweg gemacht. Vom Betreiber freigegeben war genau das: nachprüfen und einen Vorschlag vorlegen.

## Kurz

Der Umweg besteht, und er ist breiter als gemeldet. Das eingebaute Werkzeug `fetch-url` läuft ohne Erlaubnis und darf
in jedem Lauf, der kein Kanal-Lauf ist, jede Adresse ansprechen außer Rowboats eigenem Server. Damit erreicht ein
solcher Lauf nicht nur den Werkzeug-Dienst, sondern jeden Dienst, der auf der lokalen Adresse oder im privaten Netz
der Zentrale lauscht. Ob dort etwas passiert, hängt allein davon ab, ob der einzelne Dienst selbst einen Schlüssel
verlangt. Der Werkzeug-Dienst verlangt keinen.

Nicht belegt, weil dafür ein echter Aufruf nötig wäre: dass der Werkzeug-Dienst eine so gebaute Anfrage wirklich
annimmt. Der Code spricht dafür (unten). Der Aufruf, der es zeigen würde, steht am Ende.

## Beleg

**1. `fetch-url` braucht keine Erlaubnis und kann POST mit eigenen Kopfzeilen.**
`apps/x/packages/core/src/runtime/tools/domains/web.ts`, ab Zeile 147: `permission: "none"`, Parameter `method`
(`GET`/`POST`), `headers`, `body`.

**2. Gesperrt ist außerhalb von Kanal-Läufen nur Rowboats eigener Server.**
Dieselbe Datei, Zeile 157 bis 173: Im Kanal-Lauf geht der Abruf über `channelFetch` (keine Kopfzeilen, keine internen
Adressen). In jedem anderen Lauf geht er über `guardedFetch`. Dessen Prüfung (`runtime/tools/own-server-guard.ts`,
Zeile 34 bis 38, und `security/own-server-target.ts`) lehnt nur ab, was Rowboats eigenen Server trifft: dessen Port
samt neun Ausweich-Ports und den Port der Rowboat-Apps. Die lokale Adresse und private Netze sind sonst erlaubt. Die
Liste privater Adressen gibt es, sie gilt aber nur für Kanäle (`runtime/tools/channel-fetch.ts`, Zeile 48 bis 56).

**3. Welche Läufe haben `fetch-url`.**
- Chat: ja, es steht in den Grundwerkzeugen (`runtime/assembly/copilot/base-tools.ts`, Zeile 35).
- Hintergrund-Aufgaben und Live-Notizen: ja. Sie bekommen alle eingebauten Werkzeuge bis auf eine kurze
  Ausnahmeliste, `fetch-url` steht nicht darauf (`background-tasks/agent.ts`, Zeile 93 bis 104; ebenso
  `knowledge/live-note/agent.ts`).
- Zeitgesteuerte Läufe und die übrigen Läufe ohne Menschen (Notizen verschlagworten, Wissensgraph, vorgefertigte
  Agenten): je nach Werkzeugliste des Agenten; keine Stelle sperrt `fetch-url` für sie allgemein.
- Kanäle (Telegram): nein. Dort keine Kopfzeilen und keine internen Adressen.

**4. Der Werkzeug-Dienst nimmt jede Anfrage von der lokalen Adresse.**
`deploy/headless/werkzeuge/server.py`: bindet an die lokale Adresse (Zeile 35), baut den MCP-Server ohne jede
Anmeldung und im Modus ohne Sitzung (`stateless_http=True, json_response=True`). Ein einzelner POST mit einem
`tools/call` genügt dann laut MCP-Bibliothek; ein Handschlag davor ist nicht nötig. Der Rowboat-Server und der
Werkzeug-Dienst teilen das Netz des Rechners (`deploy/headless/compose.yml`, `network_mode: host` bei beiden), die
lokale Adresse des einen ist also die des anderen. In Rowboats `mcp.json` steht für diesen Dienst nur die Adresse,
keine Kopfzeile (Vorlage `deploy/headless/mcp-eintrag.json`; an der Zentrale nachgesehen, nur Namen, keine Werte).

**5. Zum Vergleich: Der Auftrags-Dienst verlangt einen Schlüssel.** (Berichtigt, siehe Nachtrag unten: Rowboat gibt
den Schlüssel über `listMcpServers` selbst heraus.)
`deploy/headless/auftraege/server.py` verlangt für alles außer `/health` einen Dienstschlüssel (`Authorization:
Bearer …`). Der Schlüssel steht in Rowboats `config/mcp.json`. Der Ordner `config` gehört zu den geschützten Pfaden
(`runtime/tools/protected-paths.ts`, `PROTECTED_WORKSPACE_ENTRIES`): Ein Agent darf ihn ohne einen Menschen weder
lesen noch schreiben. Ohne den Schlüssel bekommt `fetch-url` dort 401.

**6. Die Rechteprüfung, die umgangen wird.**
Ein regulärer MCP-Aufruf geht durch Rowboats Rechteprüfung (`turns/bridges/real-permission-checker.ts`). Der Abruf per
`fetch-url` geht an ihr vorbei, weil `fetch-url` selbst keine Erlaubnis braucht. Die Kanal-Sperre für MCP-Werkzeuge
(`readOnlyMcpTools`) greift nicht, weil sie nur für Kanäle gilt.

## Was heute am Werkzeug-Dienst hängt

Zwölf Werkzeuge, alle lesend (`server.WERKZEUGE`): sieben für GitHub, vier für Gitea, eines für die Suche am PC.

- Nichts davon schreibt, nichts wirkt nach außen. Die Zugänge sind beim Start geprüft: Ein Schlüssel, der schreiben
  könnte, sperrt das Werkzeug.
- Aber: Die Inhalte sind nicht öffentlich. Private Repos und Issues, und über `pc_suchen` Dateinamen und Textauszüge
  von Desktop und Dokumenten des Betreibers. Ein Hintergrund-Lauf kann sie heute ohne Rückfrage lesen. Gefährlich
  wird das zusammen mit einem Weg nach draußen, und den hat derselbe Lauf: `fetch-url` an eine fremde Adresse.
  Auslöser wäre ein untergeschobener Text in etwas, das der Lauf liest (eine Seite, eine Mail, eine Notiz).

## Was außer dem Werkzeug-Dienst erreichbar ist

An der Zentrale lauschen auf der lokalen Adresse und im privaten Netz mehrere Dutzend Ports, darunter der
Wissens-Dienst, der Dienst, der die Abo-Anmeldung für das Sprachmodell hält, der Auftrags-Dienst, Datenbank- und
Automations-Oberflächen und die Dienste anderer Spaces. Für jeden gilt dasselbe: `fetch-url` kommt hin, und nur die
eigene Anmeldung des Dienstes entscheidet. Welche davon ohne Anmeldung antworten, habe ich nicht geprüft; das wäre
für jeden Dienst ein echter Aufruf.

## Was sich mit der Browser-Brücke ändert

Mit ihr hängt am Werkzeug-Dienst zum ersten Mal ein Werkzeug, das nicht nur liest: `pc_browser` öffnet Seiten im
angemeldeten Chrome des Betreibers. Über den Umweg könnte jeder Hintergrund-Lauf es rufen. Deshalb sitzt die Sperre
der Brücke nicht in Rowboat, sondern am PC: Ohne Klick im Fenster am PC läuft kein Befehl. Der Umweg führt bei der
Brücke also nur bis zu diesem Fenster. Offen bleibt, dass ein Lauf das Fenster auslösen kann (lästig, und ein Klick
aus Gewohnheit wäre ein Risiko) und dass die zwölf lesenden Werkzeuge ungeschützt bleiben.

## Drei Wege

**Weg 1: Dem Werkzeug-Dienst einen Dienstschlüssel geben, wie dem Auftrags-Dienst.**
Der Dienst verlangt `Authorization: Bearer …`, der Schlüssel steht in Rowboats `config/mcp.json` (geschützter Pfad).
- Schließt: den Umweg zu diesem einen Dienst, also zu den zwölf Werkzeugen und zu `pc_browser`.
- Schließt nicht: die übrigen Dienste; und Läufe, in denen Rowboats automatische Prüfung einen regulären MCP-Aufruf
  erlaubt.
- Aufwand: klein. Eine Prüfung im Dienst, ein Schlüssel, ein Eintrag in `mcp.json`, Neustart des Werkzeug-Containers
  und einmal des Rowboat-Servers (damit er den Eintrag liest). Das Muster und das Skript gibt es schon.

**Weg 2: `fetch-url` in Läufen ohne Menschen wie im Kanal behandeln.**
Im Rowboat-Fork: Läuft kein Mensch mit, gelten für `fetch-url` die Kanal-Regeln (keine eigenen Kopfzeilen, keine
internen Adressen). Im Chat bleibt es wie heute, oder interne Adressen brauchen dort eine Rückfrage.
- Schließt: den Umweg zu allen internen Diensten für alle Läufe ohne Menschen, auch für Dienste, die noch kommen.
- Schließt nicht: den Chat selbst (dort sitzt ein Mensch, aber die Vorgabe entscheidet automatisch).
- Aufwand: mittel. Änderung im Fork mit Tests, danach Server der Zentrale neu bauen. Passt zur Sperre des
  eingebauten Browsers (derselbe Begriff „Lauf ohne Menschen“) und könnte mit ihr zusammen ausgerollt werden.
- Preis: Ein Hintergrund-Agent, der absichtlich einen internen Dienst abfragt, kann das dann nicht mehr per
  `fetch-url`. Heute gibt es an der Zentrale eine Hintergrund-Aufgabe; ob sie das tut, wäre vorher zu prüfen.

**Weg 3: Den Werkzeug-Dienst aus dem gemeinsamen Netz nehmen.**
Eigenes Container-Netz oder ein Unix-Socket statt der lokalen Adresse.
- Schließt: den Umweg zu diesem Dienst auf Netzebene.
- Aufwand: groß. Alle Rowboat-Dienste teilen das Netz des Rechners mit Absicht (sie sprechen miteinander und mit
  anderen Diensten über die lokale Adresse); Rowboats MCP-Anbindung müsste einen Socket können.

## Empfehlung

Weg 1 jetzt und Weg 2 als Nächstes.

- Weg 1 zusammen mit dem Ausrollen der Brücke: Der Werkzeug-Container wird dafür ohnehin neu gebaut, und er sollte
  nicht mit einem handelnden Werkzeug in Betrieb gehen, solange jeder Lauf ihn direkt erreicht.
- Weg 2 als eigene Aufgabe im Fork, zusammen mit der Sperre des eingebauten Browsers: Er schließt die ganze Klasse,
  nicht nur einen Dienst.
- Weg 3 nicht.

## Nachtrag 22.12. spät: Rowboat zeigt den Schlüssel selbst her

Beim Bau von Weg 1 nachgelesen, nicht durch einen Aufruf belegt.

**Punkt 5 oben stimmt nur halb.** Der geschützte Ordner `config` hält den Schlüssel von den Datei-Werkzeugen fern.
Es gibt aber ein Werkzeug, das ihn ausgibt:

- `runtime/tools/domains/mcp.ts`, Zeile 71 bis 90: `listMcpServers` braucht keine Erlaubnis (`permission: "none"`)
  und gibt zurück, was `listServers()` liefert.
- `mcp/mcp.ts`, Zeile 184 bis 198: `listServers()` legt je Server den ganzen Eintrag hinein, ungekürzt, also mit
  `headers` (und bei lokal gestarteten Servern mit `env`).
- Das Werkzeug kommt mit der Fähigkeit `mcp-integration` (`runtime/assembly/skills/index.ts`), die ein Lauf selbst
  laden kann. Nur Kanal-Läufe bekommen es nicht; `runtime/turns/channel-run-guard.ts`, Zeile 66, nennt den Grund
  selbst: Es gibt die Kopfzeilen aus.

Folge: Ein Lauf ohne Menschen kann den Schlüssel eines Dienstes erst auflisten und dann mit `fetch-url` verwenden.
Das gilt heute schon für den Auftrags-Dienst und ebenso für den neuen Schlüssel des Werkzeug-Dienstes.

**Was Weg 1 damit leistet.** Er schließt den Umweg für jeden Aufrufer, der den Schlüssel nicht hat: andere Prozesse
am Rechner und einen Abruf ohne Vorbereitung. Gegen einen Lauf, der gezielt erst auflistet und dann abruft, hilft er
erst zusammen mit Weg 1b.

**Weg 1b: `listMcpServers` gibt die Werte von `headers` und `env` nie heraus.**
Im Rowboat-Fork: Die Antwort nennt je Server weiter Art, Adresse oder Befehl, Zustand und die Namen der Kopfzeilen
und Umgebungswerte, aber keinen Wert. Kein Agent braucht die Werte; die Verbindung baut Rowboat selbst auf.
- Schließt: das Auslesen der Dienstschlüssel durch jeden Lauf, auch im Chat. Schließt damit auch die heutige Lücke
  beim Auftrags-Dienst.
- Aufwand: klein. Eine Stelle im Fork mit Tests, danach Server der Zentrale neu bauen (derselbe Neubau wie für die
  Sperre des eingebauten Browsers).

**Empfehlung, ergänzt:** Weg 1 (gebaut, siehe README der Zentrale) nur zusammen mit Weg 1b ausrollen. Weg 2 danach,
wie oben.

## Der Aufruf, der den Rest belegen würde (nicht gemacht)

Ein Lauf im Chat der Zentrale mit dem Auftrag, per `fetch-url` einen POST an den MCP-Pfad des Werkzeug-Dienstes auf
der lokalen Adresse zu senden: Kopfzeilen `Content-Type: application/json` und `Accept: application/json,
text/event-stream`, Rumpf ein `tools/list`. Kommt die Liste der Werkzeuge zurück, ohne dass Rowboat fragt, ist der
Umweg bewiesen. Der Aufruf liest nur; er wäre ein Lauf über das Abo.

## Hinweis zum Ort dieser Notiz

Das Repo ist öffentlich, der Zweig ist nicht gepusht. Diese Notiz und der Entwurf der Brücke beschreiben eine offene
Lücke. Vor einem Push entscheidet der Betreiber, ob beides so hinausgeht oder erst, nachdem Weg 1 ausgerollt ist.

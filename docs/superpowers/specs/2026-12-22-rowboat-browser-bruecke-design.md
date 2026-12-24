# Browser-Brücke: die Rowboat-Zentrale erreicht den Chrome des Betreibers am PC (Entwurf, 22.12.2026)

Stand: vom Betreiber am 22.12.2026 freigegeben. Schritt 1 (alles ohne das Fremdprogramm) läuft seit dem
23.12.2026. Schritt 2 (der Anschluss an das Fremdprogramm) ist seit dem 24.12.2026 im Zweig gebaut und nicht
ausgerollt; das Programm selbst ist am PC geladen und nie gestartet worden. Die zwei Nachträge direkt unten nennen,
was beim Bau anders wurde. Schritt 3 (die Brücke startet Chrome selbst und schließt ihn nach Ruhe) ist im Zweig
gebaut und nicht ausgerollt; sein Nachtrag folgt auf die beiden anderen.

## Nachtrag nach dem Bau von Schritt 1 (22.12.2026)

Der Entwurf unten ist die Fassung, die der Betreiber freigegeben hat. Beim Bau ist einiges strenger geworden, und
drei Zahlen haben sich geändert. Wo der Text unten davon abweicht, gilt dieser Nachtrag. Der Betreiber kann jeden
Punkt umwerfen.

**Fristen.** Rowboat bricht einen MCP-Aufruf nach 60 Sekunden ab (`apps/x/packages/core/src/mcp/mcp.ts` ruft
`client.callTool` ohne eigene Frist, die Vorgabe des SDK sind 60 000 ms). Der Punkt „Dem Erbauer überlassen: Ob die
Zeitgrenze von Rowboat über 170 s liegt“ ist damit beantwortet: nein. Deshalb:

| Frist | Entwurf | gebaut |
|---|---|---|
| Bestätigung am PC | 60 s | 30 s |
| ganzer Aufruf am PC | 90 s Ausführung | 50 s insgesamt, je Befehl höchstens 20 s |
| Weiterleitung der Zentrale | 170 s | 55 s |

Länger als 30 Sekunden zum Bestätigen ginge nur mit einer Änderung im Rowboat-Kern (eigene Frist für dieses
Werkzeug). Das ist nicht gebaut und wäre eine eigene Entscheidung.

**Ziele.** Die Brücke öffnet nur öffentliche Adressen. Abgelehnt werden `localhost`, einteilige Namen, Namen auf
bekannte interne Endungen und nicht öffentliche IP-Adressen. Der Rechnername wird vor der Bestätigung und noch einmal
direkt vor dem Öffnen aufgelöst und geprüft. Das verkleinert das Zeitfenster für einen Namenswechsel, schließt es
aber nicht: Der Browser löst den Namen selbst auf. Ganz schließen würde es nur ein filternder Proxy.

**15 Minuten erlauben.** Die Freigabe gilt je Rechnername mit eigener Frist, nicht für alles. Ein Aufruf zu einem
anderen Rechner fragt wieder. Die Brücke merkt sich, auf welchem Rechner der Arbeits-Tab steht; ein reiner
Lese-Aufruf läuft nur ohne Frage, wenn dieser Rechner freigegeben ist. Ist der Ort des Tabs unklar (Fehler, Neustart
des Hilfsprogramms), wird gefragt. Mehr als acht Ziele in einem Aufruf lassen sich nur ablehnen.

**Reichweite der Freigabe.** Die Freigabe hängt an der Brücke, nicht am Chat, der sie ausgelöst hat. In den
15 Minuten kann jeder Aufrufer des Werkzeug-Dienstes die freigegebenen Seiten lesen. Der Werkzeug-Dienst der Zentrale
hat heute keine eigene Anmeldung. Bedingung fürs Ausrollen ist deshalb ein Dienstschlüssel am Werkzeug-Dienst; er ist
nicht gebaut und braucht die Entscheidung des Betreibers.

**Arbeits-Tab.** Der Tab hängt an einer Instanz des Hilfsprogramms. Startet es neu, öffnet der nächste Aufruf zuerst
einen neuen Tab; kein Befehl läuft in einem Tab, den die Brücke nicht selbst geöffnet hat.

**Lese-Befehle.** Bis die Befehlssprache am echten Programm geprüft ist, darf ein Lese-Befehl nach dem ersten Wort
keine Wörter der Klassen „handeln“ oder „gesperrt“ enthalten und keine Schalter (Wörter, die mit `-` beginnen).

**Seitentext.** Was die Brücke zurückgibt, ist als fremder Inhalt gekennzeichnet: ein Hinweis davor, der Text zwischen
zwei Marken, die je Aufruf anders sind. Anweisungen im Seitentext befolgt der Agent nicht.

**Bekannte Grenzen von Schritt 1.** Weiterleitungen der Seite selbst sieht die Brücke nicht; die echte Adresse des
Tabs wird erst mit dem geprüften Programm in Schritt 2 gelesen. Vor Schritt 2 zu klären: die Befehlssprache des
Programms (Unterbefehle, Schalter), Adresse und Identität des Tabs vor jedem Lesen, die Antwort auf `tab new`, das
Aufräumen von Enkelprozessen, der Dienstschlüssel. Dazu der Start des Hilfsprogramms: Er hat eine eigene Frist von
15 Sekunden, die noch nicht in den 50 Sekunden des Aufrufs steckt; in Schritt 1 ist kein Hilfsprogramm
angeschlossen, in Schritt 2 muss die Frist hinein.

**Berichtigung zu Weg B.** Oben steht, der Schlüssel stünde „in einer Datei, die der Agent lesen kann“. Das stimmt
nur zum Teil: Der Ordner mit der Einstellung ist für Läufe ohne Menschen geschützt; im Chat kann der Agent die
Einträge über das Werkzeug zum Auflisten der Server sehen. Die übrigen Gründe gegen Weg B bleiben.

## Nachtrag nach dem Bau von Schritt 2 (24.12.2026)

Gebaut gegen den Quelltext des Programms in der festgelegten Version (`@browsermcp/mcp` 2.5.0), getestet gegen einen
Platzhalter, der so antwortet, wie der Quelltext es beschreibt. Das Programm selbst lief dabei nie. Alles, was vom
Programm abhängt, steht in `spaces/rowboat/pc_browser/pcb_werkzeug.py`. Die Punkte, die der erste Nachtrag für
Schritt 2 offen ließ:

**Befehlssprache.** Das Programm hat ein Werkzeug `browser` mit dem Argument `commands` (nicht `command`), eine
Befehlszeile je Zeile. Jeder Befehl der Tabelle der Brücke existiert im Programm. Die Tabelle ist nicht gewachsen:
Befehle des Programms, die sie nicht kennt (`back`, `forward`, `reload`, `hover`, `drag`, `scroll`, `select`,
`check`, `uncheck`, `wait`, `request`, `cdp`, `help`), bleiben abgelehnt, und die Regel „keine Schalter an
Lese-Befehlen“ bleibt, obwohl das Programm an `snapshot`, `find` und `get` harmlose Schalter kennt. Was davon
dazukommt, entscheidet der Betreiber.

**Antwort auf `tab new`.** `✓ tab new — tab <nummer>`. Die Brücke merkt sich die Nummer. Sieht die Antwort anders
aus, läuft kein Befehl.

**Adresse und Identität des Tabs.** Das Programm kann in einem Aufruf die Tab-Liste (mit einem Stern vor dem
aktuellen Tab) und die Adresse dieses Tabs ausgeben. Die Brücke fragt das ab: vor der Bestätigung, wenn ihr Tab
schon offen ist; nach der Bestätigung vor dem ersten Befehl; und nach jedem Befehl. Ist der aktuelle Tab nicht der
eigene, geht kein Befehl hinaus, auch kein `goto`. Ein Ergebnis geht nur zurück, wenn der Tab danach auf einem
Rechner steht, den der Aufruf dem Betreiber gezeigt hat. Damit sieht die Brücke jetzt Weiterleitungen: ein anderer
Rechner beendet den Aufruf, sein Name geht an den Agenten und an die Erlaubnis-Stelle, und ein neuer Aufruf ohne
`goto` zeigt ihn dem Betreiber. Das gilt streng je Rechnername, auch von `example.org` nach `www.example.org`.
Eine Adresse im eigenen Netz wird nie gelesen. „Ort unbekannt“ nach jedem Klick entfällt; der Ort wird stattdessen
abgefragt.

Die Abfrage vor der Bestätigung ist die eine Abweichung vom Satz „vor der Bestätigung geht nichts ans
Hilfsprogramm“: Sie liest nur, die Brücke startet dafür nie ihr Hilfsprogramm, und ihre Antwort (darin Titel und
Adressen aller offenen Tabs) verlässt die Brücke nicht und steht in keinem Log der Brücke. Was das Programm dabei
selbst tut, liegt nicht in ihrer Hand: Es startet seinen Hintergrundprozess neu, wenn er fehlt, und hängt sich an
den Tab, den es abfragt.

**Grenze: eingebettete Rahmen.** `snapshot` und `find` lesen Rahmen mit, die eine Seite einbettet, auch von anderen
Rechnern (Werbung, eingebettete Anmeldung; denkbar auch eine Adresse im eigenen Netz). Die Brücke prüft nur die
Adresse des Tabs. Die Zusage „nur von einem gezeigten Rechner“ gilt also für die Seite, nicht für alles, was sie
einbettet. Schließen ließe sich das nur im Programm oder mit einem Lese-Befehl, der Rahmen auslässt; das ist nicht
gebaut.

Grenze: Zwischen zwei Abfragen kann der Betreiber dem Programm einen seiner Tabs übergeben. Der nächste Befehl
desselben Aufrufs liefe dann dort; sein Ergebnis bliebe zurück. Ganz schließen ließe sich das nur im Programm.

**Dialoge.** Öffnet eine Seite ein Dialogfenster, scheitert im Programm jeder Lese-Befehl, auch die Abfrage. Die
Brücke meldet das in einem festen Satz, gibt den Tab auf und öffnet beim nächsten Aufruf einen neuen. Der Befehl
`dialog` aus der Tabelle hilft dabei nicht (er ist ohnehin „handeln“ und abgeschaltet).

**Alte Tabs.** Die Brücke schließt keinen Tab. Gibt sie einen auf (Dialog, fremder aktueller Tab, unklare Antwort),
bleibt er im Chrome offen, bis der Betreiber ihn schließt.

**Zustand der Erweiterung.** Fehlt der Browser, wartet die Erweiterung auf die Freigabe oder ist sie pausiert,
antwortet das Programm mit einem festen Satz. Die Brücke erkennt nur diese ganzen Antworten, nie Text mitten in
einem Ergebnis, und gibt eigene deutsche Sätze zurück (bei der Freigabe mit dem sechsstelligen Code). Ein Fenster
zur Bestätigung erscheint dafür nicht.

**Startfrist.** Sie steckt jetzt in der Frist des Befehls, der den Start auslöst, und damit in den 50 Sekunden.

**Enkelprozesse.** Das Programm startet beim ersten Werkzeugaufruf einen abgelösten Hintergrundprozess (einer je
Benutzer, lauscht nur auf dem PC selbst, hält die Verbindung zur Erweiterung). Die Brücke beendet ihr Kind samt
dessen Kindern; ob das den Hintergrundprozess immer trifft, ist erst am laufenden Programm zu sehen. Er endet sonst
von selbst nach zehn Minuten ohne verbundenes Programm. Nutzt ein anderes Programm des Betreibers dieselbe
Erweiterung, teilen sich beide diesen Prozess. Der Hintergrundprozess formt die Antworten; hat ihn ein anderes
Programm in einer neueren Fassung gestartet, benutzt das Programm der Brücke ihn mit. Die Brücke liest deshalb nach
jedem `tab new` die Version, die der Hintergrundprozess in seine eigene Datei schreibt, und arbeitet nur mit der
festgelegten. Lässt sich die Version nicht lesen, sendet sie ebenfalls keinen Befehl und meldet das in einem
eigenen Satz (im Zweifel nicht arbeiten); im Log steht der Grund. Der Hintergrundprozess
führt ein eigenes Log im Benutzerprofil, in dem Fehlertexte gescheiterter Schritte stehen können.

**Feste Version.** `package.json` und `package-lock.json` (mit Prüfsummen) liegen unter
`spaces/rowboat/pc_browser/werkzeug/`. Wo `node` und das Programm am PC liegen, steht in der Einstellungsdatei der
Brücke am PC, nicht im Repo. Die Brücke startet das Programm nur, wenn dort genau die festgelegte Version liegt.

**Priorität.** Das Aufgaben-Skript setzt normale Priorität; sie gilt ab dem nächsten Anlegen der Aufgabe.

## Nachtrag „Schritt 3: Chrome starten und schließen“ (24.12.2026)

Gebaut im Zweig, nicht ausgerollt. Alles, was Chrome als Programm betrifft, steht in
`spaces/rowboat/pc_browser/pcb_chrome.py`; die Tests setzen dort Attrappen ein, kein Test startet oder schließt etwas.

**Die vier Regeln, die der Betreiber freigegeben hat.**

1. Starten erst nach dem Klick am PC. Läuft Chrome nicht, zeigt das Bestätigungsfenster zusätzlich eine
   hervorgehobene Zeile mit festem Text der Brücke: „Chrome läuft nicht. Mit „Erlauben“ startet die Brücke ihn für
   diesen Aufruf und schließt ihn nach 5 Minuten Ruhe wieder.“ (ohne den zweiten Halbsatz, wenn das Schließen
   abgestellt ist). Erst nach „Erlauben“ startet die Brücke ihn. Eine gemerkte Freigabe („15 Minuten erlauben“)
   gilt für einen solchen Aufruf nicht: Chrome startet nie ohne ein Fenster, das es sagt.
2. Geschlossen wird nur, was die Brücke selbst gestartet hat. Lief Chrome schon, bleibt er offen.
3. Geschlossen wird nur, wenn nichts vom Betreiber darin liegt. Hat er in dem Chrome eigene Tabs geöffnet, bleibt
   er offen und gilt ab dann als seiner. Die Brücke schickt den Fenstern dieses Prozesses die Bitte zum Schließen
   (wie das Kreuz) und beendet nie den Prozess.
4. „Fertig“ heißt: fünf Minuten kein Aufruf. Minuten, Starten und Schließen stehen in der Einstellungsdatei am PC
   (`chrome_ruhe_minuten`, `chrome_starten`, `chrome_schliessen`; dazu `chrome_programm` und `chrome_profil`).

**Ablauf.** Vor der Bestätigung fragt die Brücke, ob sie Chrome starten müsste: Starten ist eingeschaltet, ein
Programm ist gefunden, und die Prozessliste zeigt sicher keinen Chrome (lässt sie sich nicht lesen, startet sie
nicht). Nach „Erlauben“ prüft sie das noch einmal und startet genau das Programm, mit Profil nur
`--profile-directory`, sonst ohne Schalter (nie ein Debug-Port, nie ein anderer Datenordner), abgelöst von sich
selbst. Danach versucht sie, ihren Tab zu öffnen; meldet das Programm „kein Browser“ oder läuft die Frist ab,
versucht sie es jede Sekunde erneut, höchstens 25 Sekunden ab dem Start und nur, solange vom Aufruf mindestens
8 Sekunden bleiben. Reicht es nicht, endet der Aufruf mit `chrome_startet` („Chrome startet gerade am PC. Den Aufruf
gleich noch einmal senden.“), ohne dass ein Befehl lief. Trifft ein späterer Aufruf in den ersten 60 Sekunden nach
dem Start auf „kein Browser“, gilt dieselbe Meldung. Schlägt der Start fehl, bleibt es bei der bisherigen Meldung
„Chrome am PC ist nicht verbunden“.

Nach jedem Aufruf, an dessen Ende ein selbst gestarteter Chrome läuft, stellt die Brücke einen Wecker auf die
Ruhezeit (ein früherer verfällt). Läuft er ab, während ein Aufruf läuft, stellt sie ihn neu. Sonst fragt sie das
Programm nach der Tab-Liste (ohne es dafür zu starten) und zählt die Tabs, die nicht ihrer sind und nicht leer
(`about:blank`, neue Tab-Seite). Null: Chrome wird geschlossen, der Arbeits-Tab gilt als zu. Mehr als null, eine
Liste, die sich nicht sicher lesen lässt, ein Fehler oder ein Programm, das nicht läuft: Chrome bleibt offen und
gehört ab dann dem Betreiber. Beim Stoppen der Brücke wird Chrome nicht geschlossen.

**Messwerte.** Ein Lauf am PC: Chrome gestartet, nach rund 4 Sekunden war die Erweiterung verbunden. Das Programm
wartet nach dem Start seines Hintergrundprozesses oder nach dem Trennen einer Erweiterung selbst bis zu 10 Sekunden
auf sie, sonst meldet es sofort „kein Browser“; deshalb das Wiederholen im Abstand von einer Sekunde.

**Grenzen.**

- Die Brücke sieht nur die Tabs, nicht, ob der Betreiber in ihrem eigenen Tab etwas eingegeben hat. Ein Formular,
  das er dort ausfüllt, schützt Regel 3 nicht.
- Ein Dialog „Seite verlassen?“ kann das Schließen aufhalten; dann bleibt Chrome offen, und die Brücke hat ihn
  schon vergessen.
- Ein Chrome im Hintergrundbetrieb ohne Fenster gilt als laufend: die Brücke startet dann keinen, und ein solcher
  bekommt auch die Bitte zum Schließen nicht.
- Prozesse anderer Benutzer am PC zählen beim Blick auf „läuft Chrome?“ mit (dann startet die Brücke nicht).
- Die Tab-Liste markiert mit einem Stern den aktuellen Tab des Programms. Die Brücke zählt nur diesen Tab, und nur
  mit der Nummer ihres Arbeits-Tabs, als ihren eigenen. Ältere Tabs der Brücke (aus einer früheren Instanz des
  Hilfsprogramms) zählen deshalb als fremd, und Chrome bleibt offen. Das ist die sichere Seite.
- Ob ein von der Aufgabe gestarteter Chrome das Stoppen der Aufgabe überlebt, ist am PC noch nicht gesehen: Lässt
  die Aufgabenplanung das Ausbrechen aus ihrem Auftrag nicht zu, startet die Brücke Chrome darin, und das Stoppen der
  Aufgabe könnte ihn dann mit beenden.

## Oben zuerst: was der Betreiber umwerfen kann

**Der Bauweg ist Weg A („wie die PC-Suche“).** Das ist eine Festlegung der Koordination im Auftrag des Betreibers, nicht
sein Wortlaut. Ein kleiner eigener Dienst am PC startet das Programm „Browser MCP“ und nimmt Befehle nur von der
Zentrale an. Ein neues Werkzeug im bestehenden Werkzeug-Container der Zentrale reicht sie weiter.

- Weg B wäre ein fertiges Zwischenprogramm am PC und ein fünfter Eintrag in der Einstellung der Zentrale. Verworfen:
  zweites Fremdprogramm am PC, der Schlüssel stünde in einer Datei, die der Agent lesen kann, die Firewall der Zentrale
  müsste geöffnet werden, und es gäbe keinen Platz für eine spätere Berechtigungsstufe.
- Weg C liefe über die bestehende Verbindung der Rowboat-App, so wie der eingebaute Browser. Verworfen: größter Umbau in
  Kern und App, und er ginge nur, solange die App am PC läuft.

Vier Punkte brauchen sein Ja (Abschnitt „Offene Punkte“). Der wichtigste ist O1: **Jeder Aufruf wird am PC in einem
kleinen Fenster bestätigt.** Der Grund steht unter „Was heute schon da ist“: Rowboat allein kann die Vorgabe „nur der
Chat, und ein Mensch erlaubt“ nicht durchsetzen.

## Absicht

Der Betreiber will mehr Orte, an denen er gleichzeitig posten kann. Gepostet wird weiter nur über den Sales-Dienst, mit
Entwurf und Freigabe. Die Brücke hilft bei dem, was davor und danach liegt, und zwar dort, wo eine Anmeldung nötig ist:

1. nachsehen, ob ein Beitrag wirklich erschienen ist,
2. nachsehen, was ein Konto kann (Einstellungen, Entwicklerbereich),
3. später: Zugänge bei den Anbietern vorbereiten (klicken und tippen), mit seinem Ja je Ort.

Dafür braucht der Agent den Chrome des Betreibers mit dessen Anmeldungen. Browser MCP (browsermcp.io) läuft nur neben
diesem Chrome am PC; die Zentrale läuft auf einem anderen Rechner und hat weder Chrome noch Node.

## Festlegungen, auf denen der Entwurf steht

Von der Koordination im Auftrag des Betreibers (22.12.), nicht sein Wortlaut:

1. Es gibt zwei Browser. Sein angemeldeter Chrome über die Brücke. Der „eigene, leere“ Browser ist der eingebaute
   Browser von Rowboat, kein drittes Werkzeug.
2. Der eingebaute Browser wird zuerst ausprobiert. Browser MCP kommt über die Brücke dazu.
3. Ohne Anmeldung nimmt der Agent den eigenen, leeren Browser. Den Chrome des Betreibers nur für Aufgaben, die eine
   Anmeldung brauchen.
4. Zunächst darf nur der Chat die Brücke nutzen. Hintergrund-Agenten und Telegram nicht.
5. Ein Aufruf darf mehrere Befehle enthalten; die Rückfrage zeigt alle Schritte auf einmal.
6. Die Brücke wird so angelegt, dass später eine Berechtigungsstufe davorgesetzt werden kann. Gebaut wird die Stufe
   nicht. Richtschnur des Betreibers dafür: eine stärkere Anmeldung für Bank und Bezahlen, Passwörter, Löschen,
   öffentliches Posten, das Versenden von Mails und Systemeinstellungen.

Bei ihm bleiben: die Erweiterung in seinem Chrome hinzufügen und freigeben, das Laden von Browser MCP, jeder Schritt am
Server der Zentrale und am PC-Dienst im Betrieb, ein Probelauf im Chat, Konten und Schlüssel, Zusammenführen und
Ausrollen.

## Ziele, Nicht-Ziele, was nicht passieren darf

Ziele:

- Ein Aufruf aus dem Chat der Zentrale öffnet eine Seite im Chrome am PC und liest sie. Der Betreiber sieht den Tab.
- Nichts läuft in seinem Chrome, was er nicht am PC bestätigt hat, gleich auf welchem Weg der Aufruf entstand.
- Erreichbar nur über das Tailnet, nur von der Zentrale, nur mit Schlüssel. Der Schlüssel ist für Rowboat unsichtbar.
- Ist der PC aus oder Chrome nicht verbunden, kommt nach wenigen Sekunden eine klare Meldung; kein Lauf hängt.
- Jeder Befehl läuft durch genau eine Stelle, die erlaubt oder ablehnt. Dort setzt die spätere Berechtigungsstufe an.

Nicht-Ziele:

- Posten über die Brücke. Sales bleibt der einzige Versandweg.
- Konten, Entwickler-Apps, Schlüssel oder Anträge anlegen.
- Die Berechtigungsstufe mit stärkerer Anmeldung, eine Sperrliste für Seiten, Bildschirmfotos, Datei-Up- und -Download.
- Eine Änderung am Rowboat-Kern.

Was nicht passieren darf, auch wenn es technisch funktioniert:

- Der Agent liest Tabs, die der Betreiber selbst offen hat (Postfach, Bank).
- Ein Schlüssel, der auf einer Seite angezeigt wird, landet im Gespräch des Agenten.
- Ein Lauf ohne Menschen benutzt die Anmeldungen des Betreibers.
- Das Fremdprogramm aktualisiert sich selbst oder wird ohne sein Ja geladen.

## Was heute schon da ist (nur gelesen, Stand `f213391e`)

**Muster PC-Suche.** `spaces/rowboat/pc_suche/pc_suche.py` ist ein Dienst nur aus der Standardbibliothek. Er bindet nur
an die Tailnet-Adresse des PC, nimmt nur die Zentrale als Absender, verlangt einen Schlüssel in einer Kopfzeile
(`hmac.compare_digest`), holt den Schlüssel aus dem Tresor am PC und wiederholt die Bindung, bis das Tailnet da ist.
`pc_suche_aufgabe.ps1` legt die Windows-Aufgabe an; sie läuft in der Sitzung des angemeldeten Benutzers. In der
Zentrale leitet `deploy/headless/werkzeuge/pc_suche_relay.py` weiter: 3 s für den Verbindungsaufbau („PC ist aus“),
danach ein Lese-Zeitlimit („PC antwortet nicht“). Der Schlüssel steht in `werkzeuge.env` des Werkzeug-Containers; der
Rowboat-Server sieht ihn nicht.

**Rowboat kann die Vorgabe 4 nicht allein durchsetzen.** Gelesen im Fork (`spaces/rowboat/rowboat/apps/x`):

- In der neuen Laufzeit braucht ein MCP-Aufruf eine Erlaubnis (`turns/bridges/real-permission-checker.ts`). Der Chat
  läuft in der Vorgabe aber im Modus „auto“ (`apps/renderer/src/App.tsx`): Dann entscheidet zuerst eine automatische
  Prüfung, ein Sprachmodell. Den Menschen fragt Rowboat nur, wenn sie ablehnt oder sich nicht entscheidet.
- Läufe ohne Menschen (`assembly/headless.ts`) benutzen dieselbe automatische Prüfung. Erlaubt sie, läuft der Aufruf.
- Die alte Laufzeit fragt bei angehängten MCP-Werkzeugen gar nicht: `getToolPermissionMetadata` gibt für alles, was
  kein eingebautes Werkzeug ist, nichts zurück (`assembly/permission-metadata.ts`, `legacy/engine.ts`).
- Der MCP-Dienst `vibemind-werkzeuge` verlangt selbst keinen Schlüssel und hört auf der lokalen Adresse der Zentrale.
  Das eingebaute Werkzeug `fetch-url` läuft ohne Erlaubnis, kann POST mit Kopfzeilen senden und sperrt nur Rowboats
  eigene Ports (`tools/domains/web.ts`, `security/own-server-target.ts`). Der Rowboat-Server teilt das Netz des
  Rechners (`network_mode: host`). Jeder Lauf, der kein Kanal-Lauf ist, kann den Werkzeug-Dienst also direkt rufen, an
  der Rechteprüfung vorbei.
- Kanäle (Telegram) sind dicht: Sie dürfen nur MCP-Werkzeuge aus `readOnlyMcpTools`, und `fetch-url` erreicht dort
  keine internen Adressen.
- Der Fork liegt hier als festgeschriebene Kopie (`spaces/rowboat/rowboat/UPSTREAM.md`). Änderungen am Kern entstehen
  im Fork-Repo und kommen über `scripts/sync_desktop.py` herein; der laufende Server müsste danach neu gebaut werden.

Folge: Eine Kennzeichnung in Rowboat reicht nicht. Die Bestätigung muss dort sitzen, wo jeder Weg endet: am PC.

**Eingebauter Browser** (`runtime/tools/domains/browser.ts`, Werkzeug `browser-control`):

- Er steckt im laufenden Stand: Der Server der Zentrale reicht den Aufruf an die verbundene Rowboat-App am PC weiter
  (`apps/server/src/standalone.ts`, `apps/main/src/server-host.ts`), die ihn in ihrer Browser-Fläche ausführt.
  Ausprobiert wurde das nicht.
- Eigenes, dauerhaftes Profil, getrennt vom Chrome des Betreibers.
- `permission: "none"`: Er läuft ohne jede Erlaubnis.
- Kanäle bekommen ihn nicht (`channel-run-guard.ts`).
- **Hintergrund-Agenten bekommen ihn.** `background-tasks/agent.ts` und `knowledge/live-note/agent.ts` hängen alle
  eingebauten Werkzeuge an und nehmen nur wenige aus; `browser-control` ist nicht darunter. Unter-Agenten bekommen ihn
  in der Vorgabe nicht, mit ausdrücklicher Werkzeugliste aber doch (`inline-agent-resolver.ts`), und Hintergrund-Agenten
  dürfen Unter-Agenten starten. In der Zentrale gibt es zurzeit eine Hintergrund-Aufgabe. Benutzen kann ein Lauf den
  Browser nur, solange die App am PC läuft.

## Der Entwurf

### Überblick

```
Chat in der Zentrale
  └─ Werkzeug pc_browser (MCP-Server vibemind-werkzeuge, Werkzeug-Container, schon eingetragen)
       └─ Weiterleitung pc_browser_relay.py ──Tailnet, Schlüssel in Kopfzeile──▶ Dienst pc_browser.py am PC
                                                                                  ├─ Fenster am PC: erlauben oder ablehnen
                                                                                  └─ Kindprozess Browser MCP (stdio)
                                                                                       └─ Erweiterung im Chrome des Betreibers
```

`mcp.json`, die Firewall der Zentrale und der Rowboat-Kern bleiben unverändert.

### Dienst am PC: `spaces/rowboat/pc_browser/pc_browser.py`

Aufbau wie `pc_suche.py`, nur Standardbibliothek:

- Bindet nur an die Tailnet-Adresse des PC, eigener Port `8159` (frei in der Portliste und am PC; der Eintrag
  `pc_browser` in `vibemind.config.json` gehört zum Bau). Nimmt nur die Zentrale als Absender. Eigene Kopfzeile
  `X-PC-Browser-Key`, eigener Schlüssel `ROWBOAT_PC_BROWSER_KEY` im Tresor. Ein eigener Schlüssel, damit er getrennt
  von der PC-Suche getauscht werden kann.
- `GET /health` (mit Schlüssel): Dienst lebt, Browser MCP eingerichtet ja oder nein.
- `POST /befehle` mit `{"befehle": ["…", "…"], "zweck": "…"}`: prüft, fragt am PC, führt die Befehle der Reihe nach aus
  und hört beim ersten Fehler auf. Höchstens 10 Befehle je Aufruf, je Befehl höchstens 2000 Zeichen, `zweck` höchstens
  200 Zeichen. Immer nur ein Aufruf zugleich; ein zweiter bekommt sofort „Browser ist beschäftigt“.
- Hält Browser MCP als Kindprozess und spricht mit ihm MCP über stdio (JSON-RPC, zeilenweise: `initialize`,
  `tools/list`, `tools/call`). Start beim ersten bestätigten Aufruf, ein Neustart bei Absturz. Der Kindprozess erbt
  keine fremden Handles und wird beim Stopp des Dienstes mit beendet (beides ist an diesem PC schon schiefgegangen).
- Log: Start, Stopp, Fehlertyp; je Aufruf Zeit, Zahl und Klasse der Befehle, der Rechnername des Ziels und ob erlaubt,
  abgelehnt oder nicht beantwortet wurde. Keine Seiteninhalte, keine vollständigen Adressen.

**Die eine Stelle, die erlaubt.** Jeder Aufruf geht vor der Ausführung durch `erlaubnis(befehle, zweck) -> erlaubt |
Grund`. Sie tut zwei Dinge: Sie prüft die Klasse jedes Befehls, und sie holt die Bestätigung am PC. Die spätere
Berechtigungsstufe ersetzt genau diese Funktion; im Test wird sie durch einen Platzhalter ersetzt.

| Klasse | Befehle (laut Doku von Browser MCP) | Stufe 1 |
|---|---|---|
| lesen | `snapshot`, `find`, `get` | erlaubt |
| öffnen | `goto <adresse>` | erlaubt, nur `http` und `https` |
| handeln | `click`, `fill`, `type`, `press`, `dialog` | gebaut, aber aus (O2) |
| gesperrt | `eval`, `upload`, `download`, `pdf`, `screenshot`, `console`, `requests`, `tab …`, `browser …` | abgelehnt |
| unbekannt | alles andere | abgelehnt |

„Handeln“ schaltet eine Einstellung am PC frei, die außerhalb der Reichweite des Agenten liegt (eine Datei im
Benutzerordner des PC, nicht im Repo und nicht in den Suchwurzeln der PC-Suche). Der Betreiber setzt sie selbst.

**Bestätigung am PC.** Vor der Ausführung zeigt der Dienst am PC ein kleines Fenster im Vordergrund: den Zweck, alle
Befehle des Aufrufs und die Ziel-Adressen. Knöpfe: „Erlauben“, „15 Minuten erlauben“ (nur für lesen und öffnen, siehe
O1) und „Ablehnen“.

- Vorgabe ist „Ablehnen“. Die Knöpfe sind erst nach einer Sekunde bedienbar, damit ein Tastendruck, der gerade einem
  anderen Fenster galt, nichts erlaubt.
- Antwortet in 60 s niemand, gilt der Aufruf als abgelehnt, mit eigener Meldung.
- Ein Aufruf mit einem Befehl der Klasse „handeln“ fragt immer, auch innerhalb der 15 Minuten.
- Ein Aufruf mit einem gesperrten oder unbekannten Befehl wird abgelehnt, ohne zu fragen.
- Das Fenster ist die ganze Sperre gegen Läufe ohne Menschen: Wer nicht am PC sitzt, kann nicht bestätigen.

**Arbeits-Tab.** Der Agent wählt keine Tabs. Der Dienst öffnet beim ersten Aufruf einen eigenen Tab und arbeitet nur
in diesem. Damit sieht der Agent nur Seiten, die er selbst geöffnet hat, mit den Anmeldungen des Betreibers, aber nie
dessen offene Tabs. Der Betreiber sieht den Tab in seinem Chrome.

**Ergebnis.** Nur Text. Je Befehl höchstens 20 000 Zeichen, je Aufruf 60 000, mit Vermerk `abgeschnitten`. Werte, die
wie ein Schlüssel aussehen, werden durch `[ausgeblendet]` ersetzt; die Beschriftung daneben bleibt lesbar. Das ist
enger als `auszug_schwaerzen` in `pc_suche.py`, das ganze Zeilen ausblendet: Auf Einstellungsseiten soll der Agent
lesen können, dass es ein Feld „API-Schlüssel“ gibt, nur nicht dessen Wert. Schlüssel überträgt der Betreiber weiter
selbst.

**Browser MCP selbst.** Der Dienst lädt nie etwas aus dem Netz. Das Programm wird einmal, auf das Ja des Betreibers, in
einer festen Version in einen Ordner außerhalb des Repos eingerichtet (`package.json` und `package-lock.json` mit
Prüfsummen liegen im Repo, `npm ci`). Kein `@latest`, kein `npx` zur Laufzeit. Eine neue Version ist eine neue
Änderung im Repo. Browser MCP öffnet für die Erweiterung einen eigenen Port nur auf `127.0.0.1` (laut Doku 9010).

### Zentrale: Werkzeug `pc_browser`

- `deploy/headless/werkzeuge/pc_browser_relay.py` nach dem Vorbild von `pc_suche_relay.py`: 3 s Verbindungsaufbau,
  170 s Lese-Zeitlimit (60 s Bestätigung, 90 s Ausführung, Rest Luft), Schlüssel nur in der Kopfzeile, Fehler nennen
  nur den Typ.
- `deploy/headless/werkzeuge/server.py`: neues Werkzeug `pc_browser(befehle: list[str], zweck: str)`. Der Dienst hatte
  bisher „genau zwölf Werkzeuge, alle nur lesend“; dieser Satz und der Test dazu ändern sich.
- `tests/test_zentrale_skill.py` verlangt heute, dass jedes Werkzeug des Dienstes in der Kanal-Freigabe des Forks steht
  (`DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS`). `pc_browser` darf dort gerade nicht stehen: Der Test bekommt eine Ausnahme
  für Werkzeuge, die nur der Chat nutzt, und eine Gegenprobe, dass `pc_browser` in keiner Kanal-Freigabe steht.
- `compose.yml`: `PC_BROWSER_URL`. `werkzeuge-zugang-eintragen.sh`: Gruppe `pc_browser` für `PC_BROWSER_KEY`.
  `scripts/rowboat_zugang.py` im äußeren Repo: Unterbefehl, der den Schlüssel erzeugt und abgleicht.
- `deploy/headless/skills/zentrale-werkzeuge/SKILL.md`: wann der Agent die Brücke nimmt (nur bei Aufgaben mit
  Anmeldung, sonst den eingebauten Browser oder die Netzsuche), dass er Befehle bündelt und den Zweck nennt, dass der
  Betreiber am PC bestätigt, dass er nie Passwörter oder Schlüssel eingibt, und was die Meldungen bedeuten.
- `pc_browser` kommt weder auf `readOnlyMcpTools` noch auf die Liste der vertrauten Werkzeuge.

### Meldungen, wenn etwas fehlt

| Lage | Meldung an den Agenten | nach |
|---|---|---|
| PC aus oder Tailnet weg | „PC ist aus – im Chrome am PC kann ich gerade nichts öffnen.“ | 3 s |
| Dienst antwortet nicht | „PC antwortet nicht – der Browser-Dienst hängt oder die Seite lädt zu lange.“ | 170 s |
| Schlüssel fehlt in der Zentrale | „Die Browser-Brücke ist nicht eingerichtet.“ | sofort |
| Schlüssel oder Absender falsch | „Die Browser-Brücke lehnt ab.“ | sofort |
| Am PC abgelehnt | „Am PC abgelehnt.“ | sofort |
| Am PC hat niemand geantwortet | „Am PC hat niemand bestätigt. Die Brücke geht nur, wenn jemand am PC sitzt.“ | 60 s |
| Befehl nicht erlaubt | „Dieser Befehl ist über die Brücke nicht erlaubt: <Wort>.“ | sofort |
| Browser MCP nicht eingerichtet | „Browser MCP ist am PC nicht eingerichtet.“ | sofort |
| Chrome zu oder Erweiterung nicht verbunden | „Chrome am PC ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden.“ | 30 s |
| zweiter Aufruf zugleich | „Der Browser ist beschäftigt – gleich noch einmal versuchen.“ | sofort |

## Reihenfolge beim Bau

1. Alles, was ohne das Fremdprogramm geht: Dienst mit Erlaubnis-Stelle und Fenster, Weiterleitung, Werkzeug, mit Tests
   gegen einen Platzhalter, der MCP über stdio spricht.
2. Nach dem Ja zum Laden: Browser MCP in fester Version einrichten, seine echte Werkzeugliste über stdio lesen und als
   Testvorlage festhalten. Erst dann die Befehlstabelle endgültig machen.
3. Ausrollen und Probe, jeder Schritt mit eigenem Ja (nächster Abschnitt).

## Was der Betreiber selbst tut oder einzeln freigibt

1. Browser MCP laden (Ja), Erweiterung in seinem Chrome hinzufügen und mit dem Code freigeben (er selbst).
2. Schlüssel erzeugen und in Tresor und Zentrale ablegen (Ja; der Wert erscheint nirgends).
3. Am PC: Betriebs-Checkout aktualisieren, Aufgabe „VibeMind PC-Browser“ anlegen, falls nötig eine Firewall-Regel für
   den Port nur von der Zentrale (je ein Ja).
4. In der Zentrale: Werkzeug-Container neu bauen, Skill-Text ablegen (je ein Ja). Der Rowboat-Server bleibt unberührt.
5. Probelauf im Chat (Ja, ein Agentenlauf).
6. Zusammenführen auf den Hauptzweig (Ja).

## Fertig, wenn

- die Tests grün sind (unten),
- ein Aufruf aus dem Chat der Zentrale am PC das Fenster zeigt, nach „Erlauben“ den Titel einer harmlosen Seite im
  Chrome am PC liest und der Betreiber den Tab dabei sieht,
- derselbe Aufruf ohne Antwort am PC nach 60 s „Am PC hat niemand bestätigt“ meldet und in Chrome nichts geschehen ist,
- derselbe Aufruf bei ausgeschaltetem Dienst nach 3 s „PC ist aus“ meldet.

## Tests

- `tests/test_pc_browser.py`: falscher Absender, falscher oder fehlender Schlüssel; Klassen-Tabelle (jede gesperrte und
  jede unbekannte Befehlsform wird abgelehnt, ohne zu fragen; „handeln“ nur mit Einstellung); ohne Bestätigung erreicht
  kein Befehl den Kindprozess (abgelehnt, keine Antwort, Fenster nicht darstellbar); 15 Minuten gelten nur für lesen
  und öffnen und laufen ab; Grenzen für Zahl und Länge; zweiter Aufruf zugleich; Abbruch beim ersten Fehler;
  Arbeits-Tab; Werte ausgeblendet, Beschriftungen lesbar; Kürzen; Neustart des Kindprozesses; Log ohne Inhalte. Der
  Kindprozess und das Fenster sind im Test Platzhalter.
- `tests/test_werkzeuge_browser_relay.py`: jede Zeile der Meldungstabelle; der Schlüssel steht nie im Ergebnis.
- `tests/test_werkzeuge_server.py`, `tests/test_werkzeuge_zugang_skript.py`, `tests/test_zentrale_skill.py`: erweitert
  um Werkzeug, Gruppe und die Gegenprobe zur Kanal-Freigabe.

## Offene Punkte für den Betreiber, jeder mit Empfehlung

- **O1: Bestätigung am PC.** Empfehlung: ja, wie oben, mit dem Knopf „15 Minuten erlauben“ für lesen und öffnen. Ohne
  das Fenster kann ein Hintergrund-Lauf seinen Chrome benutzen, weil Rowboat die Regel nicht allein durchsetzt. Preis:
  ein Klick am PC je Aufruf oder je Viertelstunde, und die Brücke geht nur, wenn er am PC sitzt.
- **O2: Erst lesen, Klicken später.** Empfehlung: Stufe 1 öffnet und liest nur. Klicken und Tippen ist gebaut, bleibt
  aber aus, bis er es am PC selbst einschaltet. Das deckt „Beitrag erschienen?“ und „Was kann das Konto?“. Für das
  Vorbereiten von Zugängen schaltet er es ein; dann fragt jeder solche Aufruf einzeln.
- **O3: Eingebauter Browser und Hintergrund-Agenten.** Empfehlung: als eigene, kleine Aufgabe im Fork-Repo sperren,
  und zwar für jeden Lauf ohne Menschen, nicht nur über zwei Ausnahmelisten (sonst bleibt der Weg über Unter-Agenten
  offen). Nicht Teil dieses Baus, weil der Kern hier nur als Kopie liegt und der Server dafür neu gebaut werden muss.
  Bis dahin gilt: in dem leeren Profil nirgends anmelden.
- **O4: Eingebauten Browser einmal ausprobieren.** Empfehlung: ja, ein Agentenlauf im Chat („öffne eine harmlose Seite
  und nenn den Titel“), vor dem Bau der Brücke. Zeigt, ob der Weg über die App am PC wirklich trägt.

## Dem Erbauer überlassen

- Die genaue Form der Befehle und Antworten von Browser MCP. Die Angaben oben stammen aus dessen Doku und sind nicht am
  Programm geprüft; Schritt 2 der Reihenfolge klärt sie. Ändert sich dadurch, was erlaubt oder gesperrt ist, geht das
  zurück an den Betreiber.
- Wie der Dienst seinen Arbeits-Tab öffnet und wiederfindet. Geht das mit Browser MCP nicht verlässlich, ist das ein
  Halt: dann zurück an den Betreiber, nicht die Tab-Befehle freigeben.
- Womit das Fenster gebaut wird (nur Standardbibliothek) und wie es sicher in den Vordergrund kommt. Lässt es sich
  nicht darstellen, gilt der Aufruf als abgelehnt.
- Wie „Chrome nicht verbunden“ erkannt wird.
- Ob die Zeitgrenze von Rowboat für MCP-Aufrufe über 170 s liegt; sonst die Fristen für Bestätigung und Ausführung
  so kürzen, dass die Weiterleitung vorher antwortet.
- Die genauen Muster, nach denen ein Wert als Schlüssel gilt.
- Name und Ort der Einstellung für „handeln“ und des Ordners für Browser MCP am PC.
- Ob Browser MCP Telemetrie sendet. Wenn ja und abschaltbar: abschalten; wenn nicht abschaltbar: zurück an den Betreiber.

## Nebenbefunde, nicht Teil dieses Entwurfs

- Der Umweg über `fetch-url` gilt auch für die zwölf vorhandenen Werkzeuge des Werkzeug-Dienstes (`pc_suchen`, GitHub,
  Gitea): Jeder Lauf, der kein Kanal-Lauf ist, kann sie ohne Rechteprüfung rufen. Sie lesen nur.
- Am PC hören zwei Programme auf Port 8149: die PC-Suche auf der Tailnet-Adresse und ein zweites nur auf `127.0.0.1`.
  Die Portliste nennt nur die PC-Suche.

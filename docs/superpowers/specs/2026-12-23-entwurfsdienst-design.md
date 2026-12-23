# Entwurfsdienst: klickbare Prototypen aus Ideen und Konzepten

Stand: 2026-12-23. Entwurf, vom Betreiber am 23.12. abgenommen. Nichts gebaut, nichts installiert.

## 1. Worum es geht

An einer Idee hängen heute nur Texte: Karten und das White Paper. Der Betreiber will eine
Idee ansehen können, bevor er sie zum Projekt befördert. Dafür soll das offene Werkzeug
Open Design (Apache-2.0, `nexu-io/open-design`) dazukommen. Es baut aus einer Beschreibung
einen klickbaren HTML-Prototyp und lässt die Arbeit von einer Agenten-CLI machen.

Entscheidung des Betreibers vom 23.12.: Open Design wird als **eigener Dienst am PC**
angebunden, **zuerst für den Ideen-Bereich, danach als Auftrag aus Rowboat**. Es wird nur
einmal gebaut; beide Bereiche bestellen beim selben Dienst.

## 2. Ziele, Nicht-Ziele, Fehlschläge

**Ziele**

- Aus einer Idee mit White Paper entsteht auf Bitte des Betreibers ein klickbarer Prototyp.
- Der Prototyp hängt als Karte an der Idee, vor dem Befördern, und lässt sich mit einem
  Klick öffnen.
- Er trägt das Aussehen der Marke, die in der App gerade aktiv ist.
- Der Betreiber ändert ihn im Chat ("mach die Startseite ruhiger"); jede Fassung bleibt.
- Jeder Lauf zählt gegen eine Tagesgrenze, wie bei allen anderen Abo-Agenten.

**Nicht-Ziele (diese Fassung)**

- Keine Bilder, Videos oder Musik über Open Design. Dessen Medienwege gehen an bezahlte
  Dienste und bleiben abgeschaltet.
- Kein Veröffentlichen ins Netz, kein Hosting. Der Link gilt nur am PC.
- Kein Lauf ohne Menschen. Hintergrund-Agenten und Zeitpläne bestellen nichts.
- Kein Umbau der Bewertung oder des Beförderns im Ideen-Bereich.
- Nichts an der Zentrale am Mini-PC außer einem Bestell-Werkzeug in Stufe 3.

**Fehlschlag, auch wenn es technisch läuft**

- Der Agent des Werkzeugs kann Dateien des Betreibers lesen oder ändern, die nichts mit dem
  Prototyp zu tun haben.
- Läufe gehen am Tageszähler vorbei.
- Das Werkzeug sendet Eingaben oder Ergebnisse an seinen Hersteller.
- Eine Karte öffnet eine Adresse, die aus der Datenbank kommt statt vom Dienst.

## 3. Was wir über die Bausteine wissen

### 3.1 Open Design (aus dessen Doku, Fassung 0.27.4, nicht ausprobiert)

- Ein Hintergrunddienst (Express, SQLite) mit Web-Oberfläche. Derselbe Dienst lässt sich
  ohne Oberfläche ansteuern: `POST /api/projects` legt ein Projekt an, `POST /api/runs`
  startet einen Lauf und antwortet sofort mit `202` und einer `runId`, `GET /api/runs/{id}`
  liefert `status` (`queued`, `running`, `succeeded`, `failed`, `canceled`) und
  `deliverableEntryFile`. Zugang über `Authorization: Bearer` (`OD_API_TOKEN`).
- Claude Code wird so gestartet: `claude -p --input-format stream-json --output-format
  stream-json --verbose … --permission-mode bypassPermissions`, im Ordner des Projekts.
  Die Doku sagt ausdrücklich: Der Projektordner ist Startpunkt, keine Abschottung.
- Die Anmeldung ist die der CLI. Open Design selbst hat keinen Schlüssel für das Modell.
- Ein Markenaussehen ist ein Paket aus drei Dateien: `manifest.json`, `DESIGN.md`,
  `tokens.css`.
- Die fertige App sendet standardmäßig Nutzungsdaten (abschaltbar), ein Kanal für
  Absturzmeldungen bleibt in offiziellen Fassungen an. Ein Bau aus dem Quelltext sendet
  laut Doku nichts.
- Standard-Port des Dienstes im Container: 7456.

### 3.2 Bei uns (am Code gelesen, Stand `origin/master` 49c86c2d)

- **Karten:** Zeilen in `canvas_nodes`. Dokument-Karten haben `node_type="dokument"` und
  die Art in `metadata.art`; erlaubt sind `zusammenfassung` und `white_paper`
  (`spaces/ideas/mcp_server.py`, `DOCUMENT_KINDS`). Geschrieben wird über das Werkzeug
  `idea_document`. Ein Feld für eine Adresse gibt es nicht, und `idea_update` kann
  `metadata` nicht ändern.
- **Kartenregeln:** `spaces/_contract/kartenregeln.py`. Eine Karte mit
  `node_type="dokument"` ist von der Leer- und Lose-Prüfung ausgenommen und zählt nur mit
  `art="white_paper"` als White Paper.
- **Anzeige:** Die Ideen-Fläche der App kennt `dokument` nicht eigens und zeigt unbekannte
  Kartenarten als Text. Die Kartenart `link` liest eine Adresse, die aus der Datenbank nie
  gefüllt wird. Einen Weg, eine Adresse im Systembrowser zu öffnen, gibt es in der App
  nicht. (Von einem Helfer gelesen, nicht selbst nachgeprüft: der Renderer liegt im
  Submodul `voice`.)
- **Markenaussehen:** `GET /api/pult/marke/aussehen?mandant=<id>` der Marketing-API, Kopf
  `X-Aussehen-Key`. Antwort: Name, vier Farben, zwei Schriftnamen, Logo hell und dunkel als
  Daten-URL. Die Marke muss genannt werden; eine Auskunft "welche Marke ist gerade aktiv"
  gibt es als Dienst nicht. Die App wählt die Marke je Anfrage über den Kopf
  `X-VibeMind-Organisation`.
- **Bestellen und später nachsehen:** Der Musik-Dienst macht es vor
  (`spaces/musik/studio/djset/dienst/`): Werkzeuge `…_bestellen`, `auftrag_zeigen`,
  `auftrag_abbrechen`, dazu Dateien über signierte, ablaufende Links.
- **Tageszähler:** im äußeren Repo, nicht in diesem: `scripts/claude_budget.py`, Grenzen in
  `config/agent_budget.yaml`, Port-Liste in `vibemind.config.json`. Gezählt wird nur, wo ein Aufrufer `pruefen` und `buchen`
  selbst aufruft. Ein Programm, das `claude` selbst startet, wird nicht gezählt. Unbekannte
  Agenten werden abgelehnt.
- **Bestell-Werkzeug in Rowboat:** `spaces/rowboat/deploy/headless/auftraege/server.py`,
  ein Container am Mini-PC mit heute einem Werkzeug. Es antwortet innerhalb von 20 Sekunden
  mit einem Link und kennt keine Statusabfrage.
- **Abgeschotteter Läufer:** Für Code von Lernenden gibt es am PC eine eigene WSL2-Distro
  ohne Windows-Laufwerke (`spaces/learning/docs/CODE_LAEUFER.md`). Aus jeder WSL-Distro ist
  `127.0.0.1` des PCs erreichbar.

## 4. Wege, die zur Wahl standen

| Weg | Was es heißt | Urteil |
| --- | --- | --- |
| A. Als Werkzeug direkt in die Zentrale | Rowboat ruft Open Design als MCP-Server | Verworfen: Werkzeug-Aufrufe brechen nach 60 s ab, ein Entwurf braucht Minuten; der Agent liefe am Mini-PC neben den Geschäftsdaten |
| B. In den Ideen-Bereich einbauen | Der Ideen-Server startet Open Design selbst | Verworfen: Rowboat bräuchte später einen zweiten Einbau |
| **C. Eigener Dienst am PC** | Ein kleiner Dienst nimmt Aufträge an, steuert Open Design und gibt einen Link zurück | **Gewählt** vom Betreiber am 23.12. Ein Einbau, zwei Besteller, ein Ort für Zähler und Abschottung |

## 5. Aufbau

```text
Ideen-Bereich (Werkzeug idea_prototyp)      Rowboat (Stufe 3: Bestell-Werkzeug)
            │  Auftrag: Titel, Beschreibung, Marke               │
            ▼                                                    ▼
      Entwurfsdienst am PC  (spaces/entwurf, nur 127.0.0.1)
        Port 8180: Steuerung, nur mit Dienstschlüssel
        Port 8181: fertige Prototypen, nur Dateien, eigene Herkunft
        │ prüft und bucht den Tageszähler
        │ holt das Aussehen der Marke
        │ spricht mit Open Design nur über dessen HTTP-Schnittstelle
        ▼
      Open Design ohne Oberfläche  (abgeschottet, Port 7456, nur 127.0.0.1)
        │ startet die Agenten-CLI über das Abo, im Ordner des Projekts
        ▼
      Ergebnis: Dateien des Projekts → der Entwurfsdienst holt sie über die
      Schnittstelle, legt eine eigene Kopie ab und liefert nur diese aus
```

### 5.1 Der Entwurfsdienst (neu, unser Code)

Ein Python-Dienst nach dem Muster des Musik-Dienstes. Er ist der einzige, der mit Open
Design spricht, und er tut das **nur über HTTP**. Er greift nie auf das Dateisystem der
Distro zu.

**Steuerung (Port 8180).** Jede Anfrage braucht den Dienstschlüssel im Kopf. Anfragen mit
einem `Origin`-Kopf werden abgelehnt; so kann keine Webseite und kein Prototyp bestellen.

- `prototyp_bestellen(titel, beschreibung, marke, herkunft)` legt einen Auftrag an und
  antwortet sofort mit `{auftrag, stand: "wartet"}`. `beschreibung` ist fertiger Text,
  höchstens 300.000 Zeichen. `herkunft` ist `ideen` oder `rowboat` plus die Kennung dort.
- `auftrag_zeigen(auftrag)` → Stand (`wartet`, `baut`, `fertig`, `fehler`, `abgebrochen`),
  Fassung, Dauer, Fehlertext in einfachen Worten, Hinweis "ohne Markenaussehen".
- `auftrag_abbrechen(auftrag)`.
- Ab Stufe 2: `prototyp_aendern(auftrag, wunsch)` startet einen weiteren Lauf im selben
  Projekt von Open Design.

**Ablauf eines Laufs.** Projekt anlegen (`POST /api/projects`), die Dateien des
Markenaussehens in das Projekt laden (`POST /api/projects/{id}/upload`), Lauf starten
(`POST /api/runs`), Stand abfragen, bis er endet. Bei Erfolg holt der Dienst die Dateien
des Projekts über die Schnittstelle (`GET /api/projects/{id}/files` und der Abruf je
Datei, siehe Abschnitt 9) und legt sie als **eigene Kopie** unter `%LOCALAPPDATA%\VibeMind\entwurf\<auftrag>\
fassung-<n>\` ab. Erlaubt sind nur diese Endungen: html, css, js, json, svg, png, jpg,
webp, woff2. Je Datei höchstens 5 MB, je Fassung höchstens 50 MB und 500 Dateien. Alles
andere wird übergangen und im Auftrag vermerkt. Fehlt danach `index.html`, ist der Lauf
ein Fehler.

**Auslieferung (Port 8181).** Nur lesend, nur die eigenen Kopien, keine Steuerung.

- `http://127.0.0.1:8181/<auftrag>/` zeigt die neueste Fassung, `…/<auftrag>/fassung/<n>/`
  eine ältere. Solange gebaut wird, steht dort eine schlichte Warteseite.
- `<auftrag>` muss `^[a-z0-9]{16}$` entsprechen, `<n>` eine Zahl sein. Der Pfad wird
  aufgelöst und muss im Ordner der Fassung bleiben; Verknüpfungen werden nicht verfolgt.
- Jede Antwort trägt eine Inhaltsrichtlinie: Skripte, Stile, Bilder und Schriften nur von
  dieser Herkunft und aus der Seite selbst, `connect-src 'none'`, `form-action 'none'`,
  `frame-ancestors 'none'`. Ein Prototyp kann damit klicken und umschalten, aber keine
  Anfragen an andere lokale Dienste schicken und nichts aus dem Netz nachladen.
- Der eigene Port sorgt für eine eigene Herkunft: Ein Prototyp teilt weder mit der
  Steuerung noch mit anderen lokalen Diensten Speicher oder Cookies.

**Sonst.** Ein Lauf zur Zeit, weitere warten in der Reihe. Eine kleine SQLite-Datei für
die Aufträge, keine neue Tabelle in der gemeinsamen Datenbank. Die Fassungen bleiben
liegen, bis der Betreiber aufräumen lässt.

### 5.2 Marke

Der Besteller nennt die Kennung der Marke. Der Ideen-Bereich bekommt sie von der App, die
die aktive Marke kennt. Fehlt sie, gilt die Vorgabe aus der Umgebung des Dienstes, so wie
beim Laden in Sales (`spaces/sales-claw/sales-mcp/laden_marke.py`).

Der Dienst holt das Aussehen über `/api/pult/marke/aussehen`. Den Schlüssel dafür
(`MARKETING_AUSSEHEN_KEY`) bekommt er aus seiner Startumgebung, wie der Laden. Aus der
Antwort baut er zwei Dateien, `tokens.css` (Farben, Schriftnamen) und `DESIGN.md` (ein
kurzer Text zum Aussehen), dazu das Logo als Bilddatei, und lädt sie in das Projekt. Der
Auftrag an Open Design verweist auf diese Dateien.

Antwortet die Marketing-API nicht, kennt sie die Marke nicht oder sind alle Felder leer,
baut der Dienst trotzdem, mit neutralem Aussehen, und vermerkt "ohne Markenaussehen" im
Auftrag und auf der Karte.

### 5.3 Ideen-Bereich

- Neue Dokument-Art `prototyp`. Sie wird **nur** vom neuen Werkzeug geschrieben.
  `idea_document` lehnt sie weiter ab, damit kein Agent eine Prototyp-Karte ohne Auftrag
  anlegen kann.
- Zwei Stellen in `spaces/ideas/mcp_server.py` müssen die Art kennen:
  `_card_format` fällt heute bei unbekannter Art auf `white_paper` zurück und muss
  `prototyp` als eigene Art ausgeben. Die Übergabe bleibt unverändert: `_art()` meldet
  die Karte wie bisher als `dokument`.
- Die Kartenregeln brauchen keine Änderung: Eine Dokument-Karte mit Art `prototyp` zählt
  weder als White Paper noch als lose oder leere Notiz.
- Neues Werkzeug `idea_prototyp(bubble_id)`:
  1. Es verlangt ein White Paper an der Idee, sonst sagt es das und bestellt nichts.
     Bewertung und Reife sind **nicht** verlangt; der Prototyp soll vor dem Befördern
     entstehen können.
  2. Es baut die Beschreibung mit einer eigenen kleinen Funktion: Titel der Idee, Text des
     White Papers, danach Titel und Text der übrigen Karten. Die Funktion, die beim
     Befördern die Übergabe baut, wird dafür nicht benutzt, weil sie die Reifeprüfung
     voraussetzt.
  3. Hat die Idee noch keine Prototyp-Karte, bestellt es und legt die Karte an:
     `node_type="dokument"`, `metadata.art="prototyp"`, `metadata.auftrag=<Kennung>`,
     `metadata.stand`, dazu ein kurzer Text mit Titel und einem festen Satz, ohne Stand.
     Hat sie schon eine, fragt es den Stand beim Dienst ab und frischt `metadata.stand`
     auf. Der Text ändert sich durch einen Standwechsel nicht, damit eine Bewertung der
     Idee nur einmal veraltet, beim Anlegen der Karte. (Festlegung der Koordination im Auftrag des Betreibers, 23.12.)
- Ab Stufe 2 nimmt das Werkzeug zusätzlich `wunsch` und ruft dann `prototyp_aendern`.
- Die Karte speichert **keine Adresse**, nur die Kennung des Auftrags.
- Beim Befördern reist die Karte in der Übergabe mit wie jede andere Dokument-Karte, mit
  ihrem Text. Das Format der Übergabe bleibt Fassung 1.
- Eine Idee hat höchstens einen Prototyp; Änderungen sind Fassungen, keine neuen Karten.

### 5.4 Anzeige in der App

Die Ideen-Fläche zeigt eine Karte mit `art="prototyp"` als eigene Karte mit Titel, Stand
und dem Knopf "Prototyp öffnen". Der Knopf schickt nur die Kennung des Auftrags an den
Hauptprozess der App. Der prüft sie gegen `^[a-z0-9]{16}$`, baut die Adresse selbst
(`http://127.0.0.1:8181/<Kennung>/`) und öffnet sie im Systembrowser. So kann keine Karte
eine fremde Adresse öffnen. Titel und Stand werden als Text gesetzt, nicht als HTML.

### 5.5 Abschottung von Open Design

Open Design startet die CLI ohne Rückfragen. Deshalb läuft es nicht im Benutzerkonto des
Betreibers, sondern in einer **eigenen WSL2-Distro am PC**, nach dem Vorbild des
Code-Läufers: ohne eingehängte Windows-Laufwerke, ohne Start von Windows-Programmen, mit
eigenem Benutzer. Darin liegen der Bau von Open Design aus dem Quelltext (fester
Versionsstand, sendet laut Doku nichts), die CLI und deren eigene Abo-Anmeldung. Der
Zugang zu Open Design ist mit `OD_API_TOKEN` geschützt; den kennt nur der Entwurfsdienst.

Was das schützt: die Dateien des Betreibers. Der Entwurfsdienst liest und schreibt nichts
in der Distro, er spricht nur HTTP.

Was es **nicht** schützt: Das Netz bleibt offen, weil die CLI das Modell erreichen muss,
und aus der Distro ist `127.0.0.1` des PCs erreichbar. Ein lokaler Dienst, der ohne
Schlüssel antwortet, wäre für den Agenten ansprechbar. Schon ein White Paper kann Text
aus dem Netz enthalten, der den Agenten zu lenken versucht. Deshalb gehört zu Stufe 1,
vor dem ersten Lauf: eine gemessene Liste der lokalen Dienste, die ohne Schlüssel
antworten, und die Entscheidung des Betreibers, ob das so bleiben darf. Der Auftrag an
Open Design übergibt die Beschreibung als Material, nicht als Anweisung.

**Festlegung beim Einrichten (23.12.2026).** Zwei Annahmen oben haben sich als zu günstig erwiesen: Open Design prüft
`OD_API_TOKEN` nicht bei Anfragen über Loopback, und WSL teilt sein Loopback hier mit dem PC. Der Schlüssel hätte also
nicht geschützt. Open Design läuft deshalb in der Distro zusätzlich in einem eigenen Netz-Abteil: Der PC kommt von außen
an und braucht den Schlüssel, und der Agent erreicht weder `127.0.0.1` des PCs noch private Netze, nur HTTPS ins
Internet. Einzelheiten und Messungen: `spaces/entwurf/umgebung/README.md`.

### 5.6 Tageszähler

Open Design ruft das Modell an unserem Zähler vorbei auf. Deshalb zählt der Entwurfsdienst
selbst, nach dem Muster in `spaces/marketing/claw/shim/marketing_shim.py`
(`budget_pruefen`, `budget_buchen`): Er lädt das Zählmodul aus der Datei, die
`VIBEMIND_BUDGET_MODUL` nennt, mit `VIBEMIND_AGENT=entwurf`. Modul, Grenzen und Port-Liste
liegen im äußeren Repo: `scripts/claude_budget.py`, `config/agent_budget.yaml`,
`vibemind.config.json`.

- Vor jedem Lauf wird geprüft. Eine erlaubte Prüfung **ist** die Zählung; der Lauf zählt
  also auch, wenn er scheitert oder abgebrochen wird. Danach wird das Ergebnis gebucht
  (ok oder Fehler, mit Dauer).
- Jeder Lauf zählt einmal: die erste Bestellung und jede Änderung.
- Gezählt wird der Lauf, nicht der einzelne Modellaufruf darin. Das ist gröber als bei
  den anderen Agenten und steht so als Kommentar in der Budget-Datei.
- Neue Zeile `entwurf` in `config/agent_budget.yaml` mit `klasse: auftrag`; ohne sie
  lehnt der Zähler ab. Liegt die Stopp-Datei, bestellt der Dienst nichts.
- Lehnt der Zähler ab, bleibt der Auftrag im Stand `fehler` mit dem Satz "Tagesgrenze
  erreicht".
- Die Mitschriften der CLI liegen in der Distro, nicht unter dem Benutzerordner des
  Betreibers. Sie halten die Hintergrund-Agenten deshalb nicht an; `pause_ausnahmen`
  braucht keinen Eintrag.

### 5.7 Rowboat (Stufe 3)

Das Bestell-Werkzeug am Mini-PC bekommt zwei Werkzeuge: `entwurf_aus_konzept(pfad)` liest
das Konzept, schickt Titel und Text über eine Brücke an den Entwurfsdienst am PC und
antwortet sofort mit der Kennung; `entwurf_zeigen(auftrag)` meldet den Stand. Die Brücke
folgt dem Muster der PC-Suche: Sie erreicht den PC nur, solange er läuft, und trägt einen
eigenen Schlüssel. Anders als beim Video gibt es keine Bestätigungsseite, weil kein Geld
fließt; die Tagesgrenze reicht. Ansehen lässt sich der Prototyp nur am PC.

## 6. Stufen

| Stufe | Inhalt | Braucht vom Betreiber |
| --- | --- | --- |
| 0 | Probe von Hand: Open Design an einer echten Idee ausprobieren. Gemessen wird Dauer, Güte, wohin es schreibt und was es sendet | eigenes Installieren, eigenes Urteil |
| 1 | Distro, Open Design ohne Oberfläche, Entwurfsdienst mit Bestellen, Nachsehen, Abbrechen und Auslieferung, Markenaussehen, Werkzeug `idea_prototyp`, Karte mit Knopf, Liste der offenen lokalen Dienste | Ja zum Laden der Quellen, Anmeldung der CLI in der Distro, Tagesgrenze, Schlüssel für das Markenaussehen |
| 2 | `prototyp_aendern`, Fassungen, Wunsch am Werkzeug | — |
| 3 | Bestellen aus Rowboat über die Brücke | Ja zum Ausrollen an der Zentrale |

Jede Stufe wird für sich gebaut, geprüft und gezeigt.

## 7. Festlegungen der Koordination im Auftrag des Betreibers

Er kann jede umwerfen.

- Angestoßen wird ein Prototyp nur vom Betreiber, im Chat oder per Sprache, über das
  Werkzeug `idea_prototyp`. Ein Knopf an der White-Paper-Karte kann später dazukommen.
- Eine Idee hat höchstens einen Prototyp, Änderungen sind Fassungen.
- Die Karte speichert nur die Kennung, die App baut die Adresse.
- Ohne White Paper wird nichts bestellt; eine Bewertung ist nicht nötig.
- Ein Lauf zur Zeit, weitere warten.
- Gezählt wird je Lauf, auch der gescheiterte.
- Fertige Prototypen laufen auf einem eigenen Port mit strenger Inhaltsrichtlinie.
- Ohne Markenaussehen wird neutral gebaut und das vermerkt.
- Rowboat-Bestellungen brauchen keine Bestätigungsseite.
- Der Dienst heißt Entwurfsdienst und liegt unter `spaces/entwurf`. Ports: 8180
  Steuerung, 8181 Auslieferung, 7456 Open Design; alle drei kommen in die Port-Liste.

## 8. Entscheidungen des Betreibers (23.12.)

Der Betreiber hat den Entwurf am 23.12. abgenommen ("Ja, so abnehmen"), mit diesen drei
Antworten:

1. **Wo läuft Open Design?** In der eigenen, abgeschotteten Distro (5.5).
2. **Wann hängt der Prototyp?** Vor dem Befördern, als Karte an der Idee.
3. **Tagesgrenze.** 10 Läufe am Tag.

Die Abnahme gilt dem Entwurf. Je ein eigenes Ja brauchen weiter: das Laden der Quellen von
Open Design, das Einrichten der Distro, die Anmeldung der CLI darin, das Zusammenführen und
das Ausrollen.

## 9. Nicht geprüft

- Open Design ist nicht ausprobiert: Dauer eines Laufs, Güte des Ergebnisses, ob es mit
  der Abo-Anmeldung in einer WSL-Distro läuft, ob der Bau aus dem Quelltext wirklich
  nichts sendet.
- Die Datei-Schnittstelle von Open Design ist am Quelltext der Fassung 0.27.4 gelesen
  (`apps/daemon/src/routes/project/index.ts`), aber nicht ausprobiert:
  `POST /api/projects/{id}/upload` nimmt Dateien als Formular-Upload und antwortet mit
  `{files: [{name, path, size, mtime, originalName}]}`; `GET /api/projects/{id}/files`
  antwortet mit `{files: […]}`; einzelne Dateien liefert
  `GET /api/projects/{id}/raw/<pfad>`. Offen: Der Abruf über `raw` schickt HTML durch
  eine Vorschau-Aufbereitung. Der Bauende prüft, ob der Inhalt dabei verändert wird, und
  nimmt sonst `GET /api/projects/{id}/files/<pfad>`. Trägt die Schnittstelle nicht, ist
  der Entwurf an dieser Stelle neu zu entscheiden; ein Lesen aus dem Dateisystem der
  Distro ist kein stiller Ersatz.
- Ob Open Design hochgeladene Aussehens-Dateien so beachtet wie ein eingebautes
  Aussehens-Paket.
- Ob sich der Pfad der CLI in Open Design so einstellen lässt, dass ein eigener Wrapper
  jeden Modellaufruf zählt. Wenn ja, ersetzt das die grobe Zählung je Lauf.
- Die Angaben zur Anzeige in der App stammen von einem Helfer; der Renderer liegt im
  Submodul `voice`.
- Ob der Bewerter-Agent im Ideen-Bereich eine Prototyp-Karte sinnvoll in seine Bewertung
  einbezieht; er sieht nur deren Text.
- Ob ein Prototyp mit der strengen Inhaltsrichtlinie noch so aussieht wie gedacht;
  Schriften aus dem Netz lädt er dann nicht.

## 10. Dem Bauenden überlassen

Aufbau der Dateien unter `spaces/entwurf`, Form der Warteseite, Wortlaut der Fehlertexte,
Tabellen der SQLite-Datei, Wortlaut des Auftrags an Open Design, Einrichtungs-Skript der
Distro, Erzeugung der Auftragskennung.

## 11. Nachtrag aus dem Bau von Stufe 1 (23.12.)

Abschnitt 5.1 verspricht, dass ein Prototyp keine Anfragen an andere lokale Dienste
schicken kann. Die dort genannte Inhaltsrichtlinie allein hält das nicht: Eine Seite
konnte sich in Chrome und Edge selbst auf eine andere Adresse umleiten und so eine
Anfrage auslösen. Gebaut ist deshalb zusätzlich:

- **Rahmenseite.** Öffnet der Browser eine Seite oder SVG-Datei eines Prototyps als
  eigenes Dokument, bekommt er eine eigene Seite ohne Skript, die den Prototyp in einem
  abgeschotteten Rahmen (`iframe` mit `sandbox`) zeigt. Die Rahmenseite trägt
  `frame-src 'self'` und `frame-ancestors 'none'`, der Inhalt `frame-ancestors 'self'`.
- **`sandbox` in der Richtlinie.** Cookies gelten je Rechnername, nicht je Port. Der
  eigene Port allein trennt sie also nicht, die Abschottung schon.

Gemessen in Chrome und Edge: Umleitung per Skript, Meta-Umleitung, Links, neue Fenster,
Formulare, `fetch` und Bilder erreichen einen anderen lokalen Dienst nicht mehr.

Per Richtlinie nicht zu sperren sind drei Wege: WebRTC (senden und empfangen mit einer
mitwirkenden Gegenstelle), `<link rel="prerender">` (der Browser schickt eine einzelne
Anfrage, der Prototyp sieht keine Antwort) und ein bewusster Strg- oder Mittelklick auf
einen fremden Link.

Weitere Festlegungen aus der Schlussprüfung:

- **Zeitpunkt der Zählung (zu 5.6).** Geprüft und damit gezählt wird erst unmittelbar vor
  dem Start des Laufs, nach dem Anlegen des Projekts und dem Hochladen. Antwortet das
  Entwurfswerkzeug nicht, kostet das keinen Tageslauf. Lehnt der Zähler ab, bleibt ein
  leeres Projekt im Werkzeug zurück.
- **Bewertung (zu 5.3).** Der Stand steht nur in den Kartendaten (`metadata.stand`), der
  Grund eines Fehlschlags in `metadata.fehler`. Eine vorhandene Bewertung der Idee
  veraltet nur, wenn die Karte angelegt wird, die Idee umbenannt oder der Text der Karte
  von Hand geändert wurde. Das Werkzeug meldet das in seiner Antwort.
  (Festlegung der Koordination im Auftrag des Betreibers, 23.12.)
- **Versteckte Dateien.** Pfade mit einem Teil, der mit einem Punkt beginnt, holt der
  Dienst nie ab und liefert sie nie aus.

# Organisationen und Marken, Welle 1c: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Ausrollen, Neustarts und Zusammenführen fragt nur die Koordination beim Betreiber an. Schritte, die nur lesen, sagen
das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht der Betreiber selbst; diese Schritte sagen das ebenfalls.
Jeder Schritt, der einen laufenden Dienst umstellt, trägt die Zeile „Wartet auf das Absegnen des Betreibers.“ und
hat einen eigenen Rückweg.

## Vorbedingung vor allem anderen: Welle 0, 1a und 1b sind ausgerollt

Welle 1c setzt auf den drei vorigen Wellen auf. Sie sind ausgerollt, und zwar in dieser Reihenfolge: Welle 0
(`docs/operations/2026-12-14-orga-marken-welle-0-ausrollen.md`), dann Welle 1a
(`docs/operations/2026-12-14-orga-marken-welle-1a-ausrollen.md`), dann Welle 1b
(`docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`). Solange das nicht so ist, beginnt diese Liste
nicht, und auf der Marketing-Seite läuft kein Aktualisieren: kein `deploy/marketing-aktualisieren.sh`, kein
`deploy/update.sh` von Sales ohne die Sperre aus Schritt 1, kein Wechsel des Stands in `~/marketing-os` oder im
`<marketing-checkout-pc>`.

Woran man das erkennt (liest nur und ändert nichts):

1. **Welle 0 und 1a:** die Prüfung aus Welle 1b, Schritt 1 a). Erwartung wie dort: genau eine Organisation mit Art
   `ueber`, `vibemind` mit Art `marke`, und die Abrechnung hat ihre Einstellung aus 1a.
2. **Welle 1b, Migration 114:** die Abfrage aus Welle 1b, Schritt 2 („Prüfen“), auf dem `<mini-pc>`:

   ```
   printf '%s\n' "SELECT to_regprocedure('marketing.pult_mandant_einrichten(text, text, text)') IS NULL AS ohne_drei, marketing._mandant_id_aus_name('Marke B') AS regel;" | <psql>
   ```

   Erwartung: `ohne_drei` ist `f`, `regel` ist `markeb`. Zeigt sie `t` und `marke_b`, ist 114 nicht eingespielt.
3. **Welle 1b, letzter Schritt (Schritt 6, die App):** In Betriebs-voice nennt `MARKENFAEHIG` auch `marketing`:

   ```
   Select-String -LiteralPath <betriebs-voice>\electron-app\marken.js -Pattern '^const MARKENFAEHIG' | Select-String -SimpleMatch "'marketing'"
   ```

   findet eine Zeile. In der App zeigt der Marketing-Reiter keinen Umschalter der Firmen mehr und folgt dem Umschalter
   der Marke (wie in Welle 1b, Schritt 6, „Prüfen“ 1 bis 3).

Stimmt einer der drei Punkte nicht: **anhalten.**

Welle 1c sorgt dafür, dass ein Video aus einem Rowboat-Konzept bei der Marke landet, die in der App gerade aktiv ist
(Plan `docs/superpowers/plans/2026-12-16-orga-marken-welle-1c.md`). Beteiligt sind vier Repos: Sales (Annahme und
Auftrag-Bote), vibemind-os (Dienst Rowboat-Aufträge, Marketing-API, Werkbank-Arbeiter, Startskript), der Rowboat-Fork
(Kern und Server) und voice (die App).

**Diese Welle ändert die Datenbank nicht:** keine Migration, kein Eingriff in Tabellen oder Funktionen. Alle Abfragen
dieser Liste lesen nur. Neue Zeilen entstehen nur auf dem gewohnten Weg, wenn Sales einen Auftrag anlegt (etwa in
Schritt 7).

**Ohne aktive Marke verhält sich alles wie vor Welle 1c.** Das gilt für die alte App, den Einbettungs-Modus von
Rowboat, Hintergrund-Läufe und Aufrufe ohne Lauf: Ein Auftrag entsteht nur für die Marke des Ladens; nennt das Konzept
eine andere Firma, lehnt Sales ab. Die Freigabeliste `MARKETING_MANDANTEN_ERLAUBT` wirkt nur für die Marke, die
Rowboat-Aufträge aus der aktiven Marke der App setzt (Feld `konzept.marke`), nie für eine `firma` aus dem Konzept.
Das Konzept schreibt das Sprachmodell; es kann darum keine Marke der Liste wählen. Im Direkt-Modus mit angemeldetem
Betreiber gibt es diesen Fall nach Schritt 6 praktisch nicht mehr, weil auch die Hauptmarke als aktive Marke geschickt
wird (darum Voraussetzung f).

**Jeder Zwischenzustand zwischen Schritt 1 und Schritt 6 verhält sich wie vor Welle 1c, mit einer Ausnahme:
Zwischen Schritt 2 und 4 kann das Modell die Marke des Ladens erzwingen, nie eine fremde.** Ein Konzept, das eine
fremde Firma nennt, wird dann für die Marke des Ladens angelegt statt abgelehnt (Schritt 2, Absatz nach „Was“). Erst
mit Schritt 6 schickt die App die aktive Marke mit. Sichtbar ändert sich vorher sonst nur: Ab Schritt 3 nennt die
Kopfzeile eines neuen Videos den Namen der Marke aus Marketing statt ihres Kurznamens (außer bei Werken mit
Behelf-Eintrag, siehe Schritt 8). Ab Schritt 5 gilt zusätzlich die Grenze „Zugriff über die Shell“.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Platzhalter stehen in
`<…>`. Schlüssel und Passwörter stehen nie auf einer Kommandozeile, nie in einer Ausgabe und in keinem Log. Die
Platzhalter `<mini-pc>`, `<psql>`, `<db-container>`, `<db-name>`, `<vm>`, `<python>`, `<vorher>`, `<marke-b>` und
`<marketing-checkout-pc>` bedeuten dasselbe wie in der Ausroll-Liste von Welle 1b
(`docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`), denn 1b ist die direkte Vorbedingung und beide
Listen werden nacheinander gelesen: `<mini-pc>` steht für den Rechner der Datenbank, auf dem `<psql>` läuft; `<vm>`
steht für den Rechner von Sales (`~/sales-claw`), Rowboat-Server samt Rowboat-Aufträgen (`~/rowboat-headless`) und
der zweiten `marketing-api` (`~/marketing-os`).

## Gebauter Stand

Die Tabelle zeigt den Stand am Ende des Baus. Vor dem Ausrollen prüft die Koordination die Köpfe der Zweige dagegen;
weicht ein Kopf ab, wird die Tabelle erst nachgezogen. Dies ist die einzige Stelle mit Commits. Die Schritte nennen
nur die Kürzel aus der ersten Spalte.

| Kürzel | Repo | Zweig | Commit | Aufgabe | Inhalt |
|---|---|---|---|---|---|
| `<S1>` | sales-claw | `cc/orga-1c` | `49a3baa` | 1 | Annahme und Nachholen nehmen die Marke aus dem Auftrag; Liste `MARKETING_MANDANTEN_ERLAUBT` |
| `<S1b>` | sales-claw | `cc/orga-1c` | `b66f6bd` | Prüfung | Liste gilt nur für das Feld `konzept.marke`; ohne es die Regel von vor Welle 1c; Widerspruch zu `firma` wird abgelehnt |
| `<S1c>` | sales-claw | `cc/orga-1c` | `8e07a61` | Prüfung | Doppelschutz hängt nicht am Weg der Marke: Schlüssel aus Konzept und Marke des Auftrags, alte Übergaben werden erkannt |
| `<S1d>` | sales-claw | `cc/orga-1c` | `43cd83b` | Prüfung | Doppelschutz erkennt alte Übergaben vollständiger: jede laufende zählt, auch alte mit leerer `firma` oder mit `MARKETING_MANDANT` |
| `<S1e>` | sales-claw | `cc/orga-1c` | `4b7afae` | Gesamtprüfung | nur Tests: neutrale Marken- und Laden-Werte |
| `<R2a>` | vibemind-os | `cc/orga-1c` | `761ba18f` | 2 | Rowboat-Aufträge: Argument `marke`, Antwort nennt die Marke |
| `<R2b>` | vibemind-os | `cc/orga-1c` | `e9b2c54a` | 2 | README des Dienstes Rowboat-Aufträge |
| `<R2c>` | vibemind-os | `cc/orga-1c` | `b4cc8b57` | Prüfung | Rowboat-Aufträge: aktive Marke zusätzlich als eigenes Feld `konzept.marke` im Rumpf |
| `<K5>` | vibemind-os | `cc/orga-1c` | `36bb732d` | 5 | Kopfzeile: Marketing-API (`mandant_name`) und Werkbank-Arbeiter |
| `<B5>` | vibemind-os | `cc/orga-1c` | `ecdfc146` | 5 | Startskript ohne den Behelf `WERKBANK_ERKLAER_MARKEN` |
| `<F3a>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `9a4289cc2` | 3 | Kern: Marke am Lauf, Kern setzt das Argument |
| `<F3b>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `3ad5402ca` | 3 | Kern: die Markenregel sitzt zentral am aufgelösten MCP-Eintrag |
| `<F4>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `2eaf976dc` | 4 | Server liest den Kopf `x-vibemind-organisation` |
| `<F4b>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `fd0335c7d` | Prüfung | Kern: Nachricht steuert nur einen Lauf derselben Marke |
| `<F4c>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `14d844762` | Prüfung | nur Test: Freigabe-Antwort bleibt beim Lauf und seiner Marke |
| `<F4d>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `0e4681b14` | Gesamtprüfung | Kern: Kind-Lauf (Unteragent) erbt die Marke des Eltern-Laufs |
| `<F4e>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `cd66271e6` | Gesamtprüfung | Kern: wartende Nachricht läuft auch nach einem gescheiterten Lauf |
| `<F4f>` | Rowboat-Fork, nur lokal | `cc/orga-1c` | `ab527aef3` | Gesamtprüfung | Testadresse und Kommentar neutral gefasst |
| `<V6a>` | voice | `cc/orga-1c` | `39628dc` | 6 | App schickt die aktive Marke als Kopf |
| `<V6b>` | voice | `cc/orga-1c` | `958de73` | 6 | Test: Direkt-Aufbau reicht die Marke durch |

Ausgangsstände der Zweige: sales-claw `192f1af`, vibemind-os `6314d0e9`, Rowboat-Fork `d4d2eeb37` (das Bündel, das
seit dem 15.12. am Rowboat-Server läuft, mit Pfadgrenze), voice `94551b8`.

Zusätzliche Platzhalter:

- `<arbeitsbaum-os>`: ein Checkout von vibemind-os, der alle Commits der Tabelle für vibemind-os enthält (Kopf
  mindestens `<R2c>`). Aus ihm entstehen die Patches.
- `<rowboat-checkout-pc>`: der Betriebs-Checkout von vibemind-os am PC, aus dem `bauen.ps1` läuft und die Einbettung
  von Rowboat gebaut ist. Nicht derselbe wie `<marketing-checkout-pc>`.
- `<fork-arbeitsbaum>`: ein Arbeitsbaum des Rowboat-Forks auf `<F4f>` (Kopf des Zweigs), mit installierten Paketen.
- `<eigener-arbeitsbaum-os>`: ein eigener Arbeitsbaum der Koordination von vibemind-os, kein Betriebs-Checkout
  (Schritt 3 b).
- `<betriebs-voice>`: der Checkout von voice, aus dem die App am PC läuft. Ein eigenes Repo, nicht derselbe Git-Ordner
  wie die Arbeitsbäume.
- `<koord-arbeitsbaum-voice>`: ein eigener Arbeitsbaum der Koordination von voice (Schritt 6).
- `<Startskript>`: `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1` im `<marketing-checkout-pc>`, mit
  vollem Pfad `<marketing-checkout-pc>\spaces\marketing\claw\scripts\marketing-dienste-starten.ps1`.
- `<laden-schema>`: das Schema des Ladens in der Datenbank, in dem `video_uebergabe` liegt (je Laden eines).
- `<laden-marke>`: der eingetragene Wert von `MARKETING_MANDANT` dieses Ladens, also die Marke des Ladens.
- `<kurzname-hauptmarke>`: der Kurzname der Hauptmarke, wie die App ihn führt (`zugang.organisation.kurzname`). Nach
  Voraussetzung f) ist er genau gleich `<laden-marke>` des Ladens, auf den Rowboat-Aufträge zeigt.
- `<app-umgebung>`: die Datei mit Zeilen `NAME=WERT`, aus der die App ihre Umgebung liest.
- `<aeussere-umgebung>`: die `.env` des äußeren Repos, aus der der Werkbank-Arbeiter `MARKETING_BILD_URL` liest.
- `<firmenordner>`: die Ablage der Firmenordner (`<firmenordner>\<Firma>\Marke.md`).
- `<scratchpad>`: ein Ordner außerhalb jedes Repos für Patches.
- `<temp-ordner>`: ein Ordner auf dem Systemlaufwerk für `pytest --basetemp`.
- `<datum>`: das Datum des Ausrollens als `JJJJMMTT`.
- `$C`: `docker compose -f docker-compose.yml -f docker-compose.fenster.yml`, wie im Sales-Runbook (Basis-Laden).
- `<praefix>`: `LADEN_PRAEFIX` des Ladens, im Basis-Laden `sales`. Containernamen sind `<praefix>-<Dienst ohne
  „sales-“>`, also `<praefix>-mcp`, `<praefix>-ui`, `<praefix>-auftrag-bote`.

Vorab: Claim in `002_Koordination_Live.md` (`<vm>`: Sales, Rowboat-Server, Rowboat-Aufträge, `marketing-api`; PC:
`marketing-api`, Werkbank-Arbeiter, Betriebs-voice, `<rowboat-checkout-pc>`) und im `WORKBOARD.md` setzen und sofort
committen. Bei fremdem aktivem Claim nichts anfassen und nachfragen. Nicht gleichzeitig mit anderen Ausrollungen am
Rowboat-Server.

**Reihenfolge in einem Satz:** erst Sales mit leerer Liste, dann Rowboat-Aufträge, dann die Kopfzeile in Marketing,
dann der Rowboat-Server mit dem neuen Kern, erst danach die Liste in Sales, dann die App, dann die Probe, zuletzt der
Behelf aus.

**Sicherheits-Reihenfolge: die Liste erst nach dem neuen Kern.** Die Freigabeliste wirkt nur für das Feld
`konzept.marke`. Dieses Feld setzt Rowboat-Aufträge (ab Schritt 2) aus seinem Argument `marke`, und das Argument
soll allein aus der aktiven Marke der App stammen. Dafür sorgt der neue Kern aus Schritt 4: Er verwirft ein `marke`,
das das Sprachmodell einträgt, und setzt die aktive Marke selbst, oder gar keine. Die Liste wird darum erst in
Schritt 5 gesetzt, wenn der neue Kern läuft und geprüft ist. Das ist eine zweite Sicherung: Solange die Liste leer
ist, lehnt Sales jede andere Marke als die des Ladens ab, gleich woher `marke` kommt. Aus demselben Grund gilt beim
Zurückgehen: erst die Liste leeren (Schritt 5 rückwärts), dann einen Server ohne den neuen Kern einsetzen.

**Gepusht wird in Teilen**, nur auf `origin`, nie mit Force: Sales und vibemind-os vor Schritt 1, voice und die Pins
`voice` und `vibemind-os` erst in Schritt 6, wie in Welle 1b. Der Rowboat-Fork bleibt lokal; den Server baut Schritt 4
am PC. Ob und wann der Fork-Zweig gepusht wird, entscheidet der Betreiber.

**Zurück geht es in umgekehrter Reihenfolge:** 8, 6, 5, 4, 3, 2, 1. Schritt 7 hat keinen Rückweg. **Der schnellste
Rückweg für alles** ist Schritt 5 rückwärts: Liste leeren und die Sales-Dienste neu starten. Danach lehnt Sales jede
andere Marke als die des Ladens ab, egal was die übrigen Teile tun.

## Voraussetzungen

Dieser Abschnitt liest nur und ändert nichts. Stimmt ein Punkt nicht: **anhalten.**

**a) Die Vorbedingung oben ist erfüllt:** Welle 0, 1a und 1b sind ausgerollt, mit den drei Prüfungen von dort.
Zu den Platzhaltern: `<mini-pc>` und `<vm>` führen heute über denselben Zugang.

**b) Jede Marke, für die Videos entstehen sollen, ist in Marketing eingerichtet.** Auf dem `<mini-pc>`:

```
printf '%s\n' "SELECT id, aktiv, einrichtung FROM marketing.mandanten ORDER BY id;" | <psql>
```

Eingerichtet ist eine Marke, wenn ihre Zeile `aktiv` gleich `t` und `einrichtung` leer hat (`laeuft` oder
`abgebrochen` heißt: nicht eingerichtet). Nur solche Marken kommen in Schritt 5 in die Liste.

**c) Im Firmenordner jeder dieser Marken liegen `Marke.md` und das Logo für dunklen Grund.** Am PC, je Marke:

```
Select-String -LiteralPath <firmenordner>\<Firma>\Marke.md -Pattern '^logo_dunkel:'
```

findet eine Zeile, und die Datei, die sie nennt, liegt im selben Ordner. Ob es das richtige Logo ist, sieht der
Betreiber selbst im Bild an.

**d) Die App öffnet Rowboat im Direkt-Modus.** Nur dann kommt die Marke beim Rowboat-Server an. Am PC:

```
Select-String -LiteralPath <app-umgebung> -Pattern '^VIBEMIND_ROWBOAT_MODUS='
```

zeigt `direkt` (ohne Groß- und Kleinschreibung). Jeder andere Wert oder keine Zeile heißt Embed-Modus. Dann wirkt Welle
1c in der App nicht, und Schritt 6 und 7 sind sinnlos.

**e) Die Köpfe der Zweige passen zur Tabelle.**

- sales-claw, Rowboat-Fork und voice: `git -C <checkout> rev-parse --short cc/orga-1c` zeigt die letzte Zeile des
  Repos in der Tabelle (`<S1e>`, `<F4f>`, `<V6b>`). Im Fork zusätzlich, dass der Kopf die übrigen Commits enthält:
  `git -C <fork-arbeitsbaum> merge-base --is-ancestor <F3a> <F4f> && echo ok` und dasselbe für `<F3b>`, `<F4>`,
  `<F4b>`, `<F4c>`, `<F4d>` und `<F4e>`. In Sales ebenso für `<S1>`, `<S1b>`, `<S1c>` und `<S1d>` gegen `<S1e>`.
- vibemind-os: Auf `cc/orga-1c` liegen über dem Code auch die Doku-Commits dieser Liste. Darum hier
  `git -C <arbeitsbaum-os> merge-base --is-ancestor <R2c> cc/orga-1c && echo ok` (der letzte Code-Commit der Tabelle;
  ebenso für `<R2a>`, `<R2b>`, `<K5>` und `<B5>`), dann
  `git -C <arbeitsbaum-os> log --oneline <R2c>..cc/orga-1c` und
  `git -C <arbeitsbaum-os> diff --stat <R2c> cc/orga-1c`. Der `diff --stat` nennt höchstens die Datei
  `docs/operations/2026-12-16-orga-marken-welle-1c-ausrollen.md`. Nennt er eine andere Datei, ist nach dem Bau Code
  dazugekommen: anhalten, die Tabelle wird erst nachgezogen.

**f) Die Marke des Ladens ist genau der Kurzname der Hauptmarke.** Nach Schritt 6 schickt die App den Kurznamen jeder
aktiven Marke mit, auch den der Hauptmarke. Im Direkt-Modus trägt dann praktisch jede Übergabe ein `marke`. Sales
nimmt es nur an, wenn es gleich `MARKETING_MANDANT` ist oder in der Liste steht. Weichen `MARKETING_MANDANT` und der
Kurzname der Hauptmarke ab, bekommt nach Schritt 6 jede Übergabe der Hauptmarke „nicht freigegeben“. Darum gilt hier
die strenge Regel: genau gleich, auch in der Großschreibung (Sales selbst vergleicht ohne Großschreibung; das reicht
für diese Liste nicht).

Woher der Kurzname kommt: Die App übernimmt den Kurznamen jeder Marke unverändert vom Zugangsdienst (Feld `slug`), und
der liest ihn aus `zugang.organisation`, Spalte `kurzname`. Die Kurznamen zeigt die Abfrage der Vorbedingung, Punkt 1
(wie Welle 1b, Schritt 1 a)). Welcher davon die Hauptmarke ist, nennt der Betreiber; er wird hier
`<kurzname-hauptmarke>`. Die Prüfungen zählen nur und geben den Wert von `MARKETING_MANDANT` nie aus. Auf dem `<mini-pc>`:

```
printf '%s\n' "BEGIN READ ONLY;" "SELECT count(*) FROM zugang.organisation WHERE art = 'marke' AND kurzname = '<kurzname-hauptmarke>';" "ROLLBACK;" | <psql>
```

Erwartung `1`.

**f) gilt nur für den Laden, auf den der Dienst Rowboat-Aufträge zeigt.** Nur dort kommen Übergaben aus Rowboat an
(siehe Schritt 5, „Weitere Läden“). Für andere Läden wird nichts verglichen und nichts geändert: Ein Laden mit eigener
Marke hat zu Recht ein anderes `MARKETING_MANDANT` (siehe Grenze „`MARKETING_MANDANT` wird geändert“). Auf der
`<vm>`, für die drei Sales-Dienste dieses Ladens, die die Marke lesen, und für seine `.env` (im Basis-Laden
`~/sales-claw/.env`):

```
for c in <praefix>-mcp <praefix>-ui <praefix>-auftrag-bote; do
  printf '%s ' "$c"; docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | grep -cxF 'MARKETING_MANDANT=<kurzname-hauptmarke>'
done
grep -cxF 'MARKETING_MANDANT=<kurzname-hauptmarke>' ~/sales-claw/.env
```

Erwartung: jede Zeile `1`. Eine `0` heißt anhalten und nachsehen: Der Dienst fehlt, er läuft nicht mit diesem Wert,
oder der Wert weicht ab. `docker inspect` liest auch einen gestoppten Container; für einen fehlenden gibt die Schleife
`<name> 0` aus. Eine Zeile der `.env` mit Wagenrücklauf am Ende zählt als ungleich. **Bei Abweichung anhalten.** Der
Betreiber entscheidet, welcher Wert gilt. Kein Schritt dieser Liste und kein Code gleicht die Schreibweise an.

## Vor Schritt 1: Zusammenführen und Pushen

Je Repo ein eigenes Ja. Vorher laufen die Testreihen des Repos wie im Plan beschrieben; kein neuer Fehlschlag.

1. **sales-claw:** `cc/orga-1c` nach `feat/stufe-1-fundament`, dann nur diesen Zweig auf `origin` pushen. Die VM holt
   Sales von GitHub.
2. **vibemind-os:** `cc/orga-1c` nach `master`, den Pin `spaces/sales-claw` auf den Stand aus Punkt 1, dann nur
   `master` auf `origin` pushen. Den Pin `voice` noch nicht ändern. Die VM holt Marketing von GitHub (Schritt 3 b).
3. **voice und das äußere Repo:** erst in Schritt 6.
4. **Rowboat-Fork:** bleibt lokal (siehe oben).

Danach liegen `<K5>` und `<B5>` auf `master`. **Bis Schritt 3 kein `deploy/update.sh` auf der VM**, das die
Marketing-Seite mitnimmt (siehe Schritt 1).

**Rückweg:** Reverts auf den Zweigen, nie Force-Push. Solange nichts ausgerollt ist, ändert das Zusammenführen allein
am Betrieb nichts.

Nur mit eigenem Ja des Betreibers.

## Schritt 1: Sales, Code (Liste noch leer)

**Stand vorher** (liest nur, auf der VM): `git -C ~/sales-claw rev-parse HEAD` als `<vorher-sales>` notieren.
`docker ps --format '{{.Names}}'` notieren: welche Sales-Container laufen.

**Was:** Sales kennt das Feld `konzept.marke`. Nur für dieses Feld liest es die Freigabeliste; es muss genau ein
Kurzname sein, und eine `firma` daneben muss genau gleich sein, sonst lehnt Sales mit dem bisherigen Satz zur Firma
ab. Ohne das Feld gilt für `firma` genau die Regel von vor Welle 1c (keine `firma` oder die des Ladens: Marke des
Ladens; jede andere `firma`: Ablehnung). Bis Schritt 2 schickt niemand das Feld, also bleibt alles wie vorher. Neu
ist nur: Die Antwort `angelegt` trägt `marke` (die Marke des Ladens), und der Doppelschutz rechnet seinen Schlüssel
aus dem Konzept und der Marke des Auftrags, nicht mehr aus dem Feld, über das die Marke kam (`<S1c>`, `<S1d>`).
Übergaben von vor dem Ausrollen erkennt er weiter (Ausnahme unter „Bekannte Grenzen“). Den Satz „Dieser Laden ist für
die Marke …
nicht freigegeben.“ bekommt erst ein Auftrag mit Feld `marke`, das ein Kurzname ist, aber nicht in der Liste steht.
Das Nachholen im Auftrag-Boten bestimmt die Marke bei jeder Übergabe neu. Den Auftrag gibt nur ein Aufrufer, der
sich mit dem Schlüssel der Herkunft `rowboat` ausweist, wie bisher.

**Befehl,** auf der VM in `~/sales-claw`, je mit eigenem Ja (Handgriffe wie beim Selbstlauf,
`docs/operations/2026-12-10-werkbank-selbstlauf-ausrollen.md`, 3d und 3e):

1. Lesen: `git -C ~/sales-claw fetch origin`, dann `git -C ~/sales-claw log --oneline HEAD..origin/feat/stufe-1-fundament`
   und `git -C ~/sales-claw merge-base --is-ancestor <S1e> origin/feat/stufe-1-fundament && echo ok` (`<S1e>`
   enthält `<S1d>` bis `<S1>`). Steht dort mehr als `<S1>`, `<S1b>`, `<S1c>`, `<S1d>`, `<S1e>` und ihr Merge:
   **anhalten und den Betreiber fragen.**
2. `git -C ~/sales-claw merge --ff-only origin/feat/stufe-1-fundament` (auf dem Zweig bleiben, nie losgelöst). Die
   laufenden Container ändern sich dadurch nicht.
3. Altes Abbild für den Rückweg markieren: `docker tag sales-claw-sales-mcp:local sales-claw-sales-mcp:vor-orga-1c`.
4. Neues Abbild gedeckelt bauen: `bash deploy/bau-gedeckelt.sh`. Nie `$C build`.
5. Nur die Dienste neu erstellen, die vorher liefen und das Abbild nutzen, nie `sales-auto`, nie ein nacktes
   `$C up -d`: `$C up -d --no-deps --no-build <die laufenden Dienste>`. Die Liste der Dienste und der Weg für
   `sales-post-mcp` (`--profile besitzer`) stehen im Selbstlauf, 3e. `auftrag-bote` gehört dazu, wenn er lief.
   `sales-ui` nur über `bash deploy/sales-ui-neu.sh`.
6. Gateway neu starten, weil ein Neustart von `sales-mcp` die MCP-Verbindung still trennt: `docker restart sales-claw`,
   etwa 30 Sekunden warten. Lief `sales-besitzer-claw`: eigenes Ja, `docker restart sales-besitzer-claw`, 30 Sekunden,
   dann `sudo -n /usr/local/sbin/sperren-pruefen`.

**Nicht `deploy/update.sh`.** `<S1>` ändert `docker-compose.yml`. `update.sh` baut darum auch `openwa` neu, wartet
bis zu 4 Minuten auf die WhatsApp-Sitzung, baut ohne `bau-gedeckelt.sh` und zieht am Ende die Marketing-Seite mit
(`marketing-aktualisieren.sh`). Wer es trotzdem nimmt, überspringt die Marketing-Seite mit einem Ordner, den es nicht
gibt: `MARKETING_OS=<Ordner, den es nicht gibt> bash deploy/update.sh`, etwa
`MARKETING_OS=$HOME/marketing-os-uebersprungen`. **Ein leerer Wert schützt nicht:** `marketing-aktualisieren.sh` setzt
mit `${MARKETING_OS:-…}` dann den Vorgabe-Ordner `~/marketing-os` und aktualisiert die Marketing-Seite. Prüfung: Die
Ausgabe von `update.sh` enthält die Zeile, die das Skript beim Überspringen schreibt,
`Marketing-Seite: nicht eingerichtet (<Ordner, den es nicht gibt> fehlt) - uebersprungen.` Fehlt diese Zeile oder steht
dort `Marketing-Seite: … neu gestartet.` oder `Marketing-Seite: aktuell (…)`, wurde die Marketing-Seite angefasst:
anhalten und den Betreiber fragen. **Das Update nie über den Systemdienst starten:** Er gibt keine Umgebung mit, also
auch kein `MARKETING_OS`.

**Prüfen** (liest nur):

- `bash deploy/smoke.sh` grün, Herzschlag des Auftrag-Boten grün, `sudo -n /usr/local/sbin/sperren-pruefen` grün.
- Die neue Compose-Datei wirkt, die Liste ist leer:
  `docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' <praefix>-mcp | grep '^MARKETING_MANDANTEN_ERLAUBT='`
  zeigt `MARKETING_MANDANTEN_ERLAUBT=` ohne Wert. Dasselbe für `<praefix>-ui` und `<praefix>-auftrag-bote`.
- Der neue Stand ist da: `git -C ~/sales-claw merge-base --is-ancestor <S1e> HEAD && echo ok` (`<S1e>` ändert nur
  Tests; der Code ist der von `<S1d>`), und in
  `~/sales-claw/sales-mcp/video_uebergabe.py` zeigen `grep -c '"marke" not in konzept'` (Stand `<S1b>`),
  `grep -cF 'def schluessel('` (Stand `<S1c>`) und `grep -cF '{**inhalt, "firma": ""}'` (ab Stand `<S1d>`, bei `<S1c>`
  `0`) je mindestens `1`.
- Die nächste echte Übergabe entsteht wie bisher, und die Antwort von Sales nennt in `marke` die Marke des Ladens. Im
  Agenten sichtbar wird `marke` erst ab Schritt 2; der alte Dienst Rowboat-Aufträge reicht das Feld nicht durch. Eine
  eigens ausgelöste Probe legt einen echten Auftrag an und braucht ein eigenes Ja.

**Weitere Läden** (`deploy/laeden/*.env`): wie im Selbstlauf, 3f, je Laden ein eigenes Ja, mit
`docker compose -f docker-compose.yml --env-file deploy/laeden/<laden>.env` statt `$C`.

**Rückweg:** `docker tag sales-claw-sales-mcp:vor-orga-1c sales-claw-sales-mcp:local`,
`git -C ~/sales-claw reset --hard <vorher-sales>` (wie `rueckbau` in `deploy/update.sh`, auf dem Zweig bleiben),
dieselben Dienste mit `$C up -d --no-deps --no-build …` und `sales-ui-neu.sh` neu erstellen, Gateway wie in 6,
`deploy/smoke.sh`. Aufträge, die inzwischen angelegt sind, bleiben echt. Der Rückweg kommt in der Reihenfolge nach
Schritt 2 rückwärts. Läuft trotzdem schon das neue Rowboat-Aufträge gegen das alte Sales, fällt das unbekannte Feld
`konzept.marke` dort still weg: Es gilt die Regel von vor Welle 1c (Probe am Stand `192f1af` im Bericht der Prüfung).

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 2: Rowboat-Aufträge, neues Abbild

**Stand vorher** (liest nur): auf der VM `docker image inspect -f '{{.Id}}' rowboat-auftraege:local` notieren. Am PC
`git -C <rowboat-checkout-pc> rev-parse --short HEAD` als `<vorher>` notieren.

**Was:** Das Werkzeug heißt jetzt `video_auftrag_aus_konzept(pfad, marke=None)`. Mit `marke` steht sie als
`konzept.firma` und als eigenes Feld `konzept.marke` im Auftrag. Eine ungültige Marke lehnt der Dienst ab, bevor er
die Datei liest. Bei `angelegt` reicht er `marke` von Sales durch und ergänzt `hinweis`, wenn das Konzept eine andere
Marke nennt. Ohne `marke` ist der Rumpf an Sales Byte für Byte wie vor Welle 1c; ein Schlüssel `marke` in der
Konzeptdatei geht nie an Sales. Die Protokollzeile endet auf `marke=<kurzname>` oder `marke=-`.

Ab hier kann das Werkzeug `marke` annehmen, und bis Schritt 4 setzt es der Kern nicht. Das Modell kann `marke` also
selbst füllen. Das ist hinnehmbar, weil die Liste in Sales leer ist: Ein Auftrag mit einer anderen Marke als der des
Ladens wird abgelehnt (siehe Sicherheits-Reihenfolge). Füllt das Modell die Marke des Ladens ein, setzt
Rowboat-Aufträge auch `firma` auf sie; ein Konzept, das eine fremde Firma nennt, wird dann für die Marke des Ladens
angelegt statt abgelehnt. Eine fremde Marke kann das Modell so nicht erzwingen. Ab Schritt 4 setzt der Kern die Marke
selbst.

**Befehl,** je mit eigenem Ja:

1. Am PC, im `<rowboat-checkout-pc>`, erst lesen: `git status`. Vorbestehende Arbeit dort gehört nicht dieser Liste
   und wird nicht verworfen. `git diff --cached --quiet` endet mit 0 (nichts vorgemerkt).
2. Patch, nur die Dateien von `<R2a>`, `<R2b>` und `<R2c>`, als Betriebs-Commit (Muster der Tux-Liste,
   `docs/operations/2026-12-15-tux-bewegt-ausrollen.md`, Schritt 1). Der Bereich `<R2a>^` bis `<R2c>` ist auf
   `spaces/rowboat` beschränkt; die Commits dazwischen ändern dort nichts. Vorher lesen:
   `git -C <arbeitsbaum-os> diff --stat <R2a>^ <R2c> -- spaces/rowboat` nennt genau die drei Dateien unten.

   ```
   git -C <arbeitsbaum-os> diff --binary <R2a>^ <R2c> -- spaces/rowboat > <scratchpad>\orga1c-auftraege.patch
   git -C <rowboat-checkout-pc> apply --check --3way <scratchpad>\orga1c-auftraege.patch
   git -C <rowboat-checkout-pc> apply --3way <scratchpad>\orga1c-auftraege.patch
   git -C <rowboat-checkout-pc> add -- spaces/rowboat/deploy/headless/auftraege/server.py spaces/rowboat/deploy/headless/README.md spaces/rowboat/tests/test_auftraege_server.py
   git -C <rowboat-checkout-pc> commit -m "chore(betrieb): spaces/rowboat Rowboat-Auftraege mit Marke (Welle 1c)"
   ```

   Meldet `--check` einen Konflikt: anhalten. Prüfen: `git -C <rowboat-checkout-pc> show --stat --format= HEAD` nennt
   genau diese drei Dateien.
3. Lesen: `bauen.ps1 -NurAuftraege` überträgt auch `compose.yml`, `.dockerignore` und `mcp-eintrag.json` nach
   `~/rowboat-headless/` und überschreibt sie dort. Darum vorher alle drei vergleichen:
   `ssh <vm> "cd ~/rowboat-headless && sha256sum compose.yml .dockerignore mcp-eintrag.json"` gegen
   `Get-FileHash -Algorithm SHA256` derselben drei Dateien unter
   `<rowboat-checkout-pc>\spaces\rowboat\deploy\headless\`. Weicht eine ab oder fehlt sie auf der VM: anhalten, die
   Koordination klärt, woher die Abweichung kommt.
4. Am PC aus diesem Checkout übertragen (wie im Selbstlauf, 3c):
   `pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurAuftraege`. Das baut nichts mit npm.
5. Auf der VM: `free -m` lesen; nicht parallel zu einem anderen Bau. Dann

   ```
   cd ~/rowboat-headless
   docker tag rowboat-auftraege:local rowboat-auftraege:vor-orga-1c
   docker compose --profile auftraege up -d --build rowboat-auftraege
   ```

**Prüfen** (liest nur, auf der VM in `~/rowboat-headless`):

- `curl -s http://127.0.0.1:8156/health` zeigt `{"status":"ok"}`.
- `curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8156/mcp` zeigt `401`.
- `docker compose --profile auftraege exec -T rowboat-auftraege grep -c BESCHREIBUNG_MARKE /opt/auftraege/server.py`
  (Stand `<R2a>`) und
  `docker compose --profile auftraege exec -T rowboat-auftraege grep -cF 'konzept["marke"] = marke' /opt/auftraege/server.py`
  (Stand `<R2c>`) zeigen je mindestens `1`.
- Ohne `marke` wie bisher: Das belegen die Tests (`test_ohne_marke_wie_bisher`). Im Betrieb endet die nächste Zeile in
  `~/rowboat-headless/auftraege-log/auftraege.log` auf `marke=-`, solange niemand `marke` füllt.

**Rückweg:** schnell `docker tag rowboat-auftraege:vor-orga-1c rowboat-auftraege:local` und
`docker compose --profile auftraege up -d --no-build rowboat-auftraege`, dann `/health`. Dauerhaft:
`git -C <rowboat-checkout-pc> revert --no-edit <Betriebs-Commit aus 2>`, `bauen.ps1 -NurAuftraege`, dann
`docker compose --profile auftraege up -d --build rowboat-auftraege` (wie im Selbstlauf, 3c).

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 3: Marketing-API und Werkbank-Arbeiter, nur die Kopfzeile (`<K5>`)

**Stand vorher** (liest nur): `git -C <marketing-checkout-pc> rev-parse --short HEAD` und auf der VM
`git -C ~/marketing-os rev-parse --short HEAD` als `<vorher>` notieren.

**Was:** Die Arbeiter-Route `GET /api/werkbank/arbeiter/arbeit` der Marketing-API gibt jedem Werk zusätzlich
`mandant_name` mit, den Namen der Marke aus `marketing.mandanten`. Der Arbeiter setzt die Kopfzeile des Videos aus
`eingabe.firma`, sonst aus diesem Namen, sonst aus dem Kurznamen. Ein passender Behelf-Eintrag gewinnt weiter. Die
Pult-Route ist unverändert. Keine Migration.

**Nur `<K5>`, nicht `<B5>`.** Der Behelf im Startskript bleibt bis Schritt 8 an, damit zwischen Schritt 3 und 6 kein
Video der Behelf-Reihe im falschen Aussehen entsteht.

**Reihenfolge:** API vor Arbeiter oder umgekehrt ist beides verträglich. Ohne das Feld zeigt der Arbeiter wie bisher
den Kurznamen; die alte API kennt das Feld nicht, der neue Arbeiter fällt dann auf den Kurznamen zurück.

**Welche API der Arbeiter fragt** (liest nur): `Select-String -LiteralPath <aeussere-umgebung> -Pattern '^MARKETING_BILD_URL='`.
Für die Kopfzeile braucht nur diese `marketing-api` den neuen Stand. Die andere darf mitziehen oder später folgen: Das
Feld ist nur zusätzlich.

**a) PC.** API und Arbeiter laufen beide aus `<marketing-checkout-pc>`. Je mit eigenem Ja:

1. Lesen, wie in der Tux-Liste, Schritt 0: `git -C <marketing-checkout-pc> status --short -- <vier Pfade>` ist leer,
   `git -C <marketing-checkout-pc> diff --cached --quiet` endet mit 0, und es läuft kein Werk: `/healthz` auf Port 8155
   meldet „wartet“, keine Szene steht in `wird_erzeugt`, kein offener Video-Auftrag liegt in der Werkbank. Sonst warten.
   Die vier Pfade sind `spaces/marketing/api/werkbank.py`, `spaces/marketing/workers/werkbank_arbeiter.py`,
   `spaces/marketing/tests/test_werkbank_api.py`, `spaces/marketing/workers/tests/test_werkbank_arbeiter.py`.
2. Patch als Betriebs-Commit:

   ```
   git -C <arbeitsbaum-os> diff --binary <K5>^ <K5> -- spaces/marketing > <scratchpad>\orga1c-kopfzeile.patch
   git -C <marketing-checkout-pc> apply --check --3way <scratchpad>\orga1c-kopfzeile.patch
   git -C <marketing-checkout-pc> apply --3way <scratchpad>\orga1c-kopfzeile.patch
   git -C <marketing-checkout-pc> add -- <vier Pfade>
   git -C <marketing-checkout-pc> commit -m "chore(betrieb): spaces/marketing Kopfzeile nennt die Marke (Welle 1c)"
   ```

   Prüfen: `show --stat --format= HEAD` nennt genau die vier Dateien. Im Betriebs-Checkout lesend testen, ohne Dienste
   und ohne Modell:
   `<python> -m pytest spaces/marketing/tests/test_werkbank_api.py spaces/marketing/workers/tests/test_werkbank_arbeiter.py -q -p no:cacheprovider --basetemp <temp-ordner>`
   ist grün. Wirkung bis zum Neustart: keine.
3. Die `marketing-api` am PC neu starten wie in Welle 1b, Schritt 4 a), Punkt 4 (Wurzel und Kind beenden, dann der
   Marketing-Wächter). Die Prozesse an diesem PC mit Python psutil suchen, nicht mit `Get-CimInstance`: Das scheitert
   hier (Nachtrag der Tux-Liste, Abschnitt 7).
4. Den Arbeiter neu starten wie in der Tux-Liste, Schritt 2 mit Nachtrag: den Arbeiter per PID über psutil beenden,
   nur Python-Prozesse mit `spaces.marketing.workers.werkbank_arbeiter` in der Kommandozeile, dann
   `marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter`.

**Prüfen** (liest nur): `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:5510/api/health` zeigt `200`. Genau
ein Prozess-Paar des Arbeiters, `/healthz` auf 8155 meldet „wartet“, `logs\marketing\marketing_werkbank_arbeiter.err.log`
ohne neuen Fehler. `WERKBANK_ERKLAER_MARKEN` ist am Arbeiter weiter gesetzt (nur prüfen, ob gesetzt).

**Rückweg:** `git -C <marketing-checkout-pc> revert --no-edit <Betriebs-Commit aus 2>`, API und Arbeiter wie in 3 und
4 neu starten.

**b) VM.** Erst nach dem Push vor Schritt 1. **Während dieses Schritts läuft auf der VM kein Sales-Update** (Regel
`MARKETING_OS` wie in Schritt 1). Der Weg hängt davon ab, wie `~/marketing-os` am Tag des Ausrollens steht (liest
nur: `git -C ~/marketing-os status | head -1`, und `git -C ~/marketing-os rev-parse HEAD` als `<vorher>` notieren).

- **Folgt der Checkout wieder `master`** (der erwartete Fall): Die Vorbedingung dieser Liste ist das Ausrollen von
  1b, und mit der Freigabe von 114 und 1b fällt die Sperre „kein Wechsel auf master“. Dann wie Welle 1b, Schritt 4 b),
  Punkt 3 (`marketing-aktualisieren.sh`). Vorher lesen:
  `git -C ~/marketing-os fetch --no-recurse-submodules origin master` und
  `git -C ~/marketing-os log --oneline HEAD..origin/master -- spaces/marketing`. Steht dort Arbeit, die noch nicht
  ausgerollt sein soll: **anhalten und den Betreiber fragen.**
- **Steht er am Tag trotzdem losgelöst:** Das baut die Koordination, nicht der Betreiber. Basis ist genau `<vorher>`,
  nichts anderes. Am PC in einem eigenen Arbeitsbaum von vibemind-os:

  ```
  git -C <eigener-arbeitsbaum-os> switch -c cc/betrieb-vm-orga-1c-kopfzeile <vorher>
  git -C <arbeitsbaum-os> diff --binary <K5>^ <K5> -- spaces/marketing > <scratchpad>\orga1c-kopfzeile.patch
  git -C <eigener-arbeitsbaum-os> apply --check --3way <scratchpad>\orga1c-kopfzeile.patch
  git -C <eigener-arbeitsbaum-os> apply --3way <scratchpad>\orga1c-kopfzeile.patch
  git -C <eigener-arbeitsbaum-os> add -- <vier Pfade aus 3 a)>
  git -C <eigener-arbeitsbaum-os> commit -m "chore(betrieb): Kopfzeile nennt die Marke, VM (Welle 1c)"
  ```

  Meldet `--check` einen Konflikt: **anhalten**, nichts von Hand auflösen. Prüfen: `show --stat --format= HEAD`
  nennt genau die vier Dateien, und die zwei Testdateien aus 3 a) sind grün. Dann nur diesen Zweig nach `origin`
  pushen, nie `master` (eigenes Ja). Auf der VM:

  ```
  git -C ~/marketing-os fetch --no-recurse-submodules origin cc/betrieb-vm-orga-1c-kopfzeile
  git -C ~/marketing-os checkout --detach FETCH_HEAD
  sudo -n systemctl restart marketing-api
  git -C ~/marketing-os rev-parse HEAD > ~/marketing-os/.git/marketing-api-gestartet
  ```

  `<eigener-arbeitsbaum-os>` ist ein Arbeitsbaum der Koordination, kein Betriebs-Checkout.

**Prüfen** (liest nur): `git -C ~/marketing-os rev-parse --short HEAD` zeigt den erwarteten Stand;
`grep -c mandant_name ~/marketing-os/spaces/marketing/api/werkbank.py` zeigt mindestens `1`;
`systemctl is-active marketing-api` zeigt `active`;
`curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5510/api/health` zeigt `200`;
`journalctl -u marketing-api -n 200` ohne Fehler beim Import.

**Rückweg,** je nach Fall:

- **Der Checkout folgte `master`:** Dauerhaft zurück führt nur ein Revert von `<K5>` auf `master`, mit eigenem Ja
  des Betreibers (Push nur auf `origin`), danach `git -C ~/marketing-os checkout master` und
  `marketing-aktualisieren.sh` wie oben. Danach folgt der Checkout wieder `master`.

  **Schneller Zwischenschritt ohne `master`,** bis der Revert steht:

  ```
  git -C ~/marketing-os checkout --detach <vorher>
  sudo -n systemctl restart marketing-api
  git -C ~/marketing-os rev-parse HEAD > ~/marketing-os/.git/marketing-api-gestartet
  ```

  Er hält nur bis zum nächsten Nachziehen: `marketing-aktualisieren.sh` spult auch einen losgelösten Checkout wieder
  auf `origin/master` vor. **Darum läuft bis zum Revert auf der VM kein Sales-Update und kein
  `marketing-aktualisieren.sh`.** Auch dieser Zwischenschritt wartet auf das Wort des Betreibers.
- **Der Checkout stand losgelöst:** `git -C ~/marketing-os checkout --detach <vorher>`,
  `sudo -n systemctl restart marketing-api`,
  `git -C ~/marketing-os rev-parse HEAD > ~/marketing-os/.git/marketing-api-gestartet`. Er steht danach losgelöst wie
  vorher.

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 4: Rowboat-Server, schmal (`<F3a>` bis `<F4f>`)

**Stand vorher:** Am Rowboat-Server läuft seit dem 15.12. das Bündel aus Fork `d4d2eeb37`, mit Pfadgrenze (Rückweg-Liste,
0a). Liest nur, auf der VM in `~/rowboat-headless`: `sha256sum app/rowboat-server.cjs` als `<vorher-sha>` notieren;
`docker compose exec -T rowboat-server node rowboat-server.cjs scoped-key list` notieren (zeigt Namen, Kanäle und
Pfade, nie einen Schlüssel).

**Was:** Geändert ist der Kern (Pakete `shared` und `core`), nicht nur der Server. Der Kern trägt die Marke am Lauf.
Beim Werkzeug `video_auftrag_aus_konzept` verwirft er ein `marke` des Modells und setzt die Marke des Laufs, oder
entfernt `marke`, wenn keine aktiv ist. Eine neue Nachricht steuert einen laufenden Lauf nur, wenn sie dieselbe
Marke trägt; sonst wartet sie (siehe Bekannte Grenzen, „Nachrichten während eines laufenden Laufs“). Scheitert der
laufende Lauf, läuft eine wartende Nachricht danach als eigener Lauf (`<F4e>`). Ein Unteragent, den ein Lauf mit
Marke startet, trägt die Marke dieses Laufs (`<F4d>`).

Der Server wertet den Kopf `x-vibemind-organisation` nur beim vollen Besitzer-Schlüssel aus, und dort bei jeder
Anfrage, nicht nur bei `/rpc/`. Fehlt der Kopf, läuft alles wie bisher. Ist er ungültig, leer oder doppelt da,
antwortet der Server mit 400 und `invalid_organisation`, und kein Handler läuft. Bei eingeschränkten Schlüsseln und
beim herabgestuften Besitzer wird der Kopf nicht gelesen, auch nicht auf Gültigkeit. `/health` und der
WebSocket-Aufbau sehen ihn nicht. Gültig ist ein Kurzname (Kleinbuchstabe vorn, dann Kleinbuchstaben und Ziffern, 2
bis 31 Zeichen).

**Schmal** heißt: Kern und Server an Ort übersetzen und am Rowboat-Server nur `rowboat-server.cjs` tauschen. Nicht
`bauen.ps1` ohne Schalter: Das baut aus der gepinnten Kopie im `<rowboat-checkout-pc>`, die Welle 1c nicht enthält,
und kopiert dazu Shim, Werkzeuge, Aufträge und Skills mit. So wurde der Server zuletzt am 15.12. getauscht.

**a) Bau am PC, im `<fork-arbeitsbaum>`.** Nicht im `<rowboat-checkout-pc>`: Dort läuft die Einbettung. Lesen:
`git -C <fork-arbeitsbaum> rev-parse --short HEAD` zeigt `<F4f>`, `git -C <fork-arbeitsbaum> status --short` zeigt
nichts Fremdes (eine `.snap`-Datei mit nur anderen Zeilenenden darf bleiben; nicht committen). Dann übersetzen, der
Kern zuerst. Direkt mit `tsc`, nicht mit dem Paket-Build, der vorher `dist` löscht:

```
cd <fork-arbeitsbaum>\apps\x\packages\shared ; npx tsc -p tsconfig.build.json
cd <fork-arbeitsbaum>\apps\x\packages\core   ; npx tsc -p tsconfig.build.json
cd <fork-arbeitsbaum>\apps\x\packages\client ; npx tsc -p tsconfig.build.json
cd <fork-arbeitsbaum>\apps\x\apps\server     ; npx tsc -p tsconfig.build.json
cd <fork-arbeitsbaum>\apps\x\apps\server     ; node scripts/build-headless.mjs
```

Erfolg: kein neuer Fehler von `tsc` (beim Kern höchstens die bekannten alten). `dist-headless\rowboat-server.cjs`
existiert. Darin stehen `invalid_organisation` (Server), `into the arguments yourself` (Kern, Fähigkeit `konzept`),
`closeStranded` (Kern, erst ab `<F4e>`; ein Bündel aus `<F4c>` hat es nicht) und weiter `limits the file channels`
(Pfadgrenze), je mindestens einmal; prüfen mit `Select-String -SimpleMatch`.
`dist-headless\package.json` hat nur `node-pty` als Abhängigkeit. Prüfsumme notieren:
`Get-FileHash -Algorithm SHA256 dist-headless\rowboat-server.cjs` als `<neu-sha>`.

**b) Vorprüfung** (liest nur). Zuerst, unmittelbar vor dem Tausch in d) und e): **Kein Lauf arbeitet, und keine
Nachricht wartet.** Die Warteschlange liegt nur im Speicher des Servers; ein Neustart verwirft wartende Nachrichten
ohne Meldung. Ein Lauf, der gerade arbeitet, wird unterbrochen. Woran man das sieht:

- In der App: Über dem Eingabefeld steht keine Nachricht als „Queued“. Das zeigt nur der gerade geöffnete Chat, nicht
  alle.
- Über den Server, für alle Sitzungen. **Diese Abfrage führt der Betreiber selbst aus,** weil sie den
  Besitzer-Schlüssel braucht; der Schlüssel steht nur in der Pipe:

  ```
  curl -s -X POST 'http://127.0.0.1:3220/rpc/sessions:list' \
    -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' \
    -H @<(printf 'Authorization: Bearer %s\n' "$(cat ~/rowboat-data/server-key)") \
    --data '{}' | grep -oE '"(sessionId|latestTurnStatus)":"[^"]*"'
  ```

  Die Ausgabe nennt je Sitzung ihre Kennung und darunter den Stand ihres letzten Laufs. `latestTurnStatus` hat die
  Werte `completed`, `failed`, `cancelled` (beendet), `suspended` (wartet auf eine Antwort, etwa eine Freigabefrage),
  `idle` (nicht beendet und nichts Äußeres offen) und `none` (noch kein Lauf). Einen eigenen Wert „arbeitet“ gibt es
  im Kern nicht; ob ein `idle`-Lauf gerade wirklich vorangeht, steht nur im flüchtigen Zustand des Servers. Für jede
  Sitzung mit `idle` oder `suspended` dann `sessions:listQueued` mit `{"sessionId":"<id>"}` auf dieselbe Art. Die
  Regel:
  - `suspended` mit `{"queue":[]}` ist frei: Der Zustand eines angehaltenen Laufs ist gespeichert und übersteht den
    Neustart; verloren ginge nur die Warteschlange.
  - `suspended` mit wartenden Nachrichten ist nicht frei.
  - `idle` ist nicht frei, auch mit leerer Warteschlange: Der Lauf könnte gerade arbeiten.
  Ist alles frei: weiter. Sonst warten, bis der Lauf fertig ist, oder ihn in der App abbrechen. Bei unklarem Zustand,
  etwa einer Sitzung, die dauerhaft `idle` bleibt, ohne dass jemand an ihr arbeitet, meldet die Koordination das dem
  Betreiber; er entscheidet, ob der Tausch trotzdem läuft.
- Ergänzend wie bisher: `find ~/rowboat-data/storage/turns -name '*.jsonl' -mmin -3` ist leer (in den letzten drei
  Minuten hat kein Lauf geschrieben).
- `docker compose ps rowboat-server` zeigt `healthy`.
- `app/package.json` am Server und `dist-headless\package.json` sind als JSON gleich. Am Rechner gibt es kein `jq`:
  die Datei per `ssh <vm> cat ~/rowboat-headless/app/package.json` holen und am PC in Python vergleichen. Weichen sie
  ab: anhalten, sonst baut Schritt e) die npm-Schicht neu.
- `free -m`: `available` mindestens 2048 MB. Sonst anhalten und melden.

**c) Sicherung:** `cp -a ~/rowboat-headless/app ~/rowboat-headless/app.vor-orga-1c-<datum>`. Erfolg:
`sha256sum ~/rowboat-headless/app.vor-orga-1c-<datum>/rowboat-server.cjs` zeigt `<vorher-sha>`.

**d) Tausch:** nur `rowboat-server.cjs` per `scp` nach `~/rowboat-headless/app/`. Erfolg:
`sha256sum ~/rowboat-headless/app/rowboat-server.cjs` zeigt `<neu-sha>`.

**e) Nur diesen Dienst neu bauen und starten:**

```
cd ~/rowboat-headless
docker compose build rowboat-server
docker compose up -d --no-deps rowboat-server
```

**Prüfen** (liest nur, in `~/rowboat-headless`):

- `docker compose ps rowboat-server` zeigt `healthy`;
  `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3220/health` zeigt `200`;
  `docker compose logs --since 2m rowboat-server | grep -ciE 'error|exception'` zeigt `0` (die bekannten Hinweise zu
  OAuth und Sync zählen nicht). Die anderen Dienste laufen unverändert weiter.
- Der laufende Prozess ist jünger als das Bündel:

  ```
  start=$(date -d "$(docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q rowboat-server))" +%s)
  buendel=$(docker compose exec -T rowboat-server stat -c %Y rowboat-server.cjs)
  [ "$start" -gt "$buendel" ] && echo "ok: Prozess nach dem Buendel gestartet" || echo "ANHALTEN: Prozess aelter als Buendel"
  ```

- `docker compose exec -T rowboat-server grep -cF 'invalid_organisation' rowboat-server.cjs`,
  `docker compose exec -T rowboat-server grep -cF 'closeStranded' rowboat-server.cjs` (Stand `<F4f>`) und
  `docker compose exec -T rowboat-server grep -cF 'limits the file channels' rowboat-server.cjs` zeigen je mindestens
  `1`. `scoped-key list` zeigt dasselbe wie vorher, Einträge mit `paths=` weiter mit `paths=`.
- **Kopf-Probe. Diese Probe führt der Betreiber selbst aus,** weil sie den Besitzer-Schlüssel braucht. Der Schlüssel
  steht nur in einer Pipe, nie in der Befehlszeile. Gelesen wird eine vorhandene Datei unter `knowledge/`; es wird
  nichts geschrieben und kein Lauf gestartet. Ohne Kopf und mit Kopf `vibemind`, je einmal:

  ```
  curl -s -o /dev/null -w '%{http_code}\n' -X POST 'http://127.0.0.1:3220/rpc/workspace:readFile' \
    -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' \
    -H @<(printf 'Authorization: Bearer %s\n' "$(cat ~/rowboat-data/server-key)") \
    --data '{"path":"<vorhandene Datei unter knowledge/>"}'
  ```

  und dasselbe mit zusätzlich `-H 'x-vibemind-organisation: vibemind'`. Erwartung: beide Male `200`. Dann der kaputte
  Kopf:

  ```
  curl -s -w ' %{http_code}\n' -X POST 'http://127.0.0.1:3220/rpc/workspace:readFile' \
    -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' -H 'x-vibemind-organisation: Marke B' \
    -H @<(printf 'Authorization: Bearer %s\n' "$(cat ~/rowboat-data/server-key)") \
    --data '{"path":"<vorhandene Datei unter knowledge/>"}' | grep -c 'invalid_organisation.* 400$'
  ```

  Erwartung: `1`. So verhält sich der gebaute Stand `<F4>`: Der Server prüft den Kopf bei jeder Anfrage des vollen
  Besitzers, nicht nur bei `/rpc/`, ein ungültiger Kopf ergibt also auch dort 400, wo die Anfrage sonst nichts mit
  einer Marke zu tun hat. Ohne Kopf bleibt jede Anfrage wie bisher.
- In der App: Die Rowboat-Fläche zeigt wieder Chats. Im Direkt-Modus prüft die App die Gesundheit des Servers alle
  30 Sekunden und verbindet sich neu. Die App ist hier noch alt und schickt keinen Kopf.

**Rückweg:** **Erst Schritt 5 rückwärts, falls die Liste schon gesetzt ist.** Ohne den neuen Kern könnte das Modell
`marke` wieder selbst füllen. Dann lesen: `grep -cF 'limits the file channels' ~/rowboat-headless/app.vor-orga-1c-<datum>/rowboat-server.cjs`
zeigt mindestens `1`, die Sicherung hat also die Pfadgrenze. Zeigt es `0`, gilt vorher die Pflicht aus der
Rückweg-Liste („PFLICHT vor jedem Zurückgehen auf ein Rowboat-Bündel OHNE Pfadgrenze“). Vor dem Neustart dieselbe
Prüfung wie in b): Kein Lauf arbeitet, keine Nachricht wartet. Dann:
`cp -a ~/rowboat-headless/app.vor-orga-1c-<datum>/rowboat-server.cjs ~/rowboat-headless/app/`, Prüfsumme gleich
`<vorher-sha>`, `docker compose build rowboat-server`, `docker compose up -d --no-deps rowboat-server`, `/health`
zeigt `200`. Eine neue App (Schritt 6) mit dem alten Server: Der alte Server kennt den Kopf nicht, die Marke kommt
nicht an, und alles verhält sich wie vor Welle 1c.

**Aufräumen** (eigenes Ja): `~/rowboat-headless/app.vor-orga-1c-<datum>` bleibt, bis der Betreiber Welle 1c als
bleibend erklärt.

**Sperre ab diesem Schritt: kein volles `bauen.ps1`, bis der Abgleich der gepinnten Rowboat-Kopie steht.** Ein
volles `bauen.ps1` baut den Server aus der gepinnten Kopie in vibemind-os, und die kennt Welle 1c nicht; es ersetzte
den neuen Kern durch den alten. Die Koordination trägt die Sperre beim Ausrollen dieses Schritts ins `WORKBOARD.md`
ein. Der Abgleich selbst ist nicht Teil von 1c (siehe „Von der Koordination festgelegt“). Lesende Prüfung vor jedem
vollen Bau, im Checkout, aus dem gebaut würde (`<rowboat-checkout-pc>`):

```
Select-String -LiteralPath <rowboat-checkout-pc>\spaces\rowboat\rowboat\apps\x\apps\server\src\server.ts -SimpleMatch 'x-vibemind-organisation'
Select-String -LiteralPath <rowboat-checkout-pc>\spaces\rowboat\rowboat\apps\x\packages\core\src\mcp\mcp.ts -SimpleMatch 'argumenteMitMarke'
Select-String -LiteralPath <rowboat-checkout-pc>\spaces\rowboat\rowboat\apps\x\packages\core\src\runtime\sessions\sessions.ts -SimpleMatch 'closeStranded'
```

Die erste Suche prüft den Server, die zweite den Kern (`argumenteMitMarke` kam mit der Welle dazu und stand vorher
nicht in `mcp.ts`), die dritte den Kopf des Forks (`closeStranded` gibt es erst ab `<F4e>`). Ein halber Abgleich, der
nur den Server bringt oder auf einem älteren Stand des Forks endet, fällt so auf. Kein Treffer in einer der drei
Suchen heißt: Die gepinnte Kopie kennt 1c nicht oder nur zum Teil, **nicht bauen**. Erst je mindestens ein Treffer in
allen drei erlaubt den vollen Bau, und auch dann nur mit eigenem Ja. Muss trotzdem gebaut werden: vorher Schritt 5
rückwärts.

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 5: Sales, Liste setzen

**Vorher prüfen** (liest nur): Schritt 4 ist durch und geprüft, auch die Kopf-Probe und „Prozess jünger als Bündel“.
Sonst nicht weiter. In die Liste kommen nur Marken aus Voraussetzung b) und c), und nur solche, für die die Grenze
„Zugriff über die Shell“ (unten, Bekannte Grenzen) hinnehmbar ist. Die Marke des Ladens selbst muss nicht in die
Liste, wenn Voraussetzung f) stimmt (`MARKETING_MANDANT` des Ladens, auf den Rowboat-Aufträge zeigt, ist genau der
Kurzname der Hauptmarke). **Stand vorher:**
`grep -c '^MARKETING_MANDANTEN_ERLAUBT=' ~/sales-claw/.env` notieren.

**Was:** Ab hier ist neu möglich: ein Auftrag für eine Marke der Liste, wenn Rowboat-Aufträge sie als Feld
`konzept.marke` schickt. Das tut es nur, wenn der Kern die aktive Marke der App als Argument setzt, also erst, wenn die
App sie mitschickt (Schritt 6). Bis dahin ändert sich durch die Liste nichts, mit einer Ausnahme: der Grenze „Zugriff
über die Shell“ (unten, Bekannte Grenzen). Sie gilt ab diesem Schritt, also schon vor Schritt 6. Nicht möglich bleibt
dagegen: Ein Konzept allein
kann keine Marke der Liste wählen. Eine `firma` aus der Konzeptdatei ohne Feld `marke` wird wie vor Welle 1c behandelt
(nur die Marke des Ladens, sonst Ablehnung), und eine `firma`, die dem Feld `marke` widerspricht, wird abgelehnt.

Die Variable lesen drei Dienste: `sales-mcp`, `sales-ui` (Annahme) und `auftrag-bote` (Nachholen). **Sie muss in
jedem davon ankommen, der läuft, auch im Auftrag-Boten.** Fehlt sie dort, verwirft das Nachholen still jede offene
Übergabe für eine Marke der Liste.

**Befehl,** auf der VM in `~/sales-claw`, mit eigenem Ja. Die Kurznamen durch Komma getrennt, ohne Leerzeichen:

```
( sed -i '/^MARKETING_MANDANTEN_ERLAUBT=/d' .env; [ -z "$(tail -c1 .env)" ] || echo >> .env; printf 'MARKETING_MANDANTEN_ERLAUBT=%s\n' '<marke-b>' >> .env )
grep -cE '^MARKETING_MANDANTEN_ERLAUBT=[a-z][a-z0-9]{1,30}(,[a-z][a-z0-9]{1,30})*$' .env
```

Die zweite Zeile zeigt `1`. Sonst steht ein Eintrag da, der kein Kurzname ist; Sales ließe ihn still weg. Dann nur
die Dienste neu erstellen, die laufen; ein gestoppter Dienst bleibt gestoppt. Vorher lesen:
`docker ps --format '{{.Names}}' | grep -xE '<praefix>-(mcp|ui|auftrag-bote)'` nennt die laufenden. Dann:

- `<praefix>-mcp` und `<praefix>-auftrag-bote`, soweit genannt: `$C up -d --no-deps --no-build <genannte Dienste>`,
  also `sales-mcp`, `auftrag-bote` oder beide.
- `<praefix>-ui`, nur wenn genannt: `bash deploy/sales-ui-neu.sh`.

Danach das Gateway wie in Schritt 1, Punkt 6.

**Prüfen** (liest nur), Pflicht für jeden Container, der vorher lief:

```
for c in <die genannten Container>; do
  printf '%s ' "$c"; docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | grep '^MARKETING_MANDANTEN_ERLAUBT='
done
```

Jede Zeile zeigt dieselbe Liste wie die `.env`. Fehlt sie bei einem, besonders bei `<praefix>-auftrag-bote`:
anhalten und den Rückweg gehen. `docker ps` nennt danach dieselben Container wie vorher. Danach
`bash deploy/smoke.sh`, Herzschlag des Auftrag-Boten grün, `sudo -n /usr/local/sbin/sperren-pruefen` grün.

**Weitere Läden:** Die Liste gehört nur in den Laden, auf den der Dienst Rowboat-Aufträge zeigt; nur dort kommen
Übergaben aus Rowboat an. Für einen anderen Laden: dieselbe Zeile in `deploy/laeden/<laden>.env`, neu erstellen mit
`--env-file` wie im Selbstlauf, 3f, je Laden ein eigenes Ja.

**Rückweg, zugleich der schnellste für alles:** `sed -i '/^MARKETING_MANDANTEN_ERLAUBT=/d' .env`, dieselben
Dienste wie oben neu erstellen (nur die laufenden), Gateway wie oben, dieselbe Prüfung zeigt bei jedem
`MARKETING_MANDANTEN_ERLAUBT=` ohne Wert. Danach lehnt Sales jede andere Marke als die des Ladens ab. Offene Übergaben
anderer Marken verwirft das Nachholen; das ist gewollt. Schon angelegte Aufträge bleiben.

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 6: App (`<V6a>`, `<V6b>`)

**Vorher prüfen** (liest nur): Schritt 1 bis 5 sind durch. Voraussetzung d) stimmt (Direkt-Modus). Die Liste ist
gesetzt oder bewusst leer; mit leerer Liste bekommt jede andere Marke in Rowboat den Satz „nicht freigegeben“.
Voraussetzung f) noch einmal, mit den Containern aus Schritt 1 und 5, nur für den Laden, auf den Rowboat-Aufträge
zeigt (andere Läden werden nicht verglichen): Ab diesem Schritt hängt jede Übergabe der Hauptmarke daran. Bei
Abweichung anhalten.
**Stand vorher:** `git -C <betriebs-voice> rev-parse --short HEAD` als `<vorher>` notieren.

**Alte Übergaben nachsehen** (liest nur, auf dem `<mini-pc>`), bevor die Koordination überträgt. Ab diesem Schritt
kommen Konzepte mit aktiver Marke; das öffnet die Lücke aus „Bekannte Grenzen“ für Übergaben aus der Zeit vor dem
Ausrollen. Die Abfrage aus dem Runbook von Sales, je Laden:

```
printf '%s\n' "BEGIN READ ONLY;" "SELECT u.id, u.status, u.erstellt_am, u.auftrag_id FROM <laden-schema>.video_uebergabe u WHERE u.konzept ? 'firma' AND NOT u.konzept ? 'marke' AND u.konzept->>'firma' NOT IN ('<laden-marke>', '') AND (u.status IN ('offen','wird_uebergeben') OR (u.status = 'abgelaufen' AND u.erstellt_am > now() - interval '14 days') OR (u.status = 'bestaetigt' AND EXISTS (SELECT 1 FROM auftrag.auftraege a WHERE a.id = u.auftrag_id AND a.stand IN ('offen','in_arbeit','werkbank','erzeugt','wartet_freigabe'))));" "ROLLBACK;" | <psql>
```

Leeres Ergebnis: keine Lücke offen. Jede Zeile kann ein solcher Fall sein. Dann mit der Übertragung warten, bis das
Ergebnis leer ist, oder die Zeilen dem Betreiber nennen; er entscheidet. Die Abfrage listet auch Übergaben mit einer
ganz anderen `firma`. Die hat Sales nie angenommen, sie gehören nicht zur Lücke.

**Was:** Die App schickt die aktive Marke bei jeder RPC-Anfrage an den Rowboat-Server im Kopf
`x-vibemind-organisation` mit. Nicht bei `/health`, nicht beim WebSocket-Aufbau, nicht über den Zugang
`app://workspace`. Ein Wechsel der Marke wirkt ab der nächsten Anfrage, ohne Neuaufbau. Der Embed-Modus bleibt
unverändert. **Ab hier gilt die aktive Marke:** Ein Video aus einem Konzept geht an die Marke, die in der App aktiv
ist.

**Befehl,** je mit eigenem Ja:

1. voice: `cc/orga-1c` nach `main`. Dann pushen, nur auf `origin`, in dieser Reihenfolge: voice, dann vibemind-os mit
   dem Pin `voice` auf diesen Stand, zuletzt das äußere Repo mit dem Pin `vibemind-os` (wie Welle 1b, Schritt 6).
   Dieser Punkt ändert den Betrieb nicht und ist von Punkt 2 getrennt. Jeder Push nach `master` von vibemind-os gibt
   die Meldung „Bypassed rule violations … protected ref“ aus; die Koordination sagt das dem Betreiber vor seinem Ja.
2. **Die Koordination überträgt den geprüften Commit, der Betreiber startet die App neu.** Der Betriebs-Checkout der
   App ist ein eigenes Repo, nicht derselbe Git-Ordner wie die Arbeitsbäume. **Er wird nicht auf den Hauptzweig
   gesetzt.** Die Koordination, in ihrem eigenen Arbeitsbaum der App (`<koord-arbeitsbaum-voice>`):

   ```
   git -C <betriebs-voice> rev-parse HEAD
   git -C <koord-arbeitsbaum-voice> fetch <Pfad von betriebs-voice> HEAD
   git -C <koord-arbeitsbaum-voice> rev-parse FETCH_HEAD
   git -C <koord-arbeitsbaum-voice> switch -c cc/koord-orga-1c-app <vorher>
   git -C <koord-arbeitsbaum-voice> cherry-pick -x <V6a> <V6b>
   ```

   `<vorher>` ist genau der Stand, den die erste Zeile zeigt. Der `fetch` holt ihn in das Repo des Arbeitsbaums, damit
   es ihn dort gibt; die dritte Zeile zeigt denselben Stand, sonst anhalten. Kein Merge von `main`, kein Merge von
   `cc/orga-1c`.
   Meldet `cherry-pick` einen Konflikt: **anhalten.** Prüfen, alles im `<koord-arbeitsbaum-voice>`:

   - **Herkunftsvermerk:** `git log --format=%B <vorher>..HEAD` enthält genau zwei Zeilen
     „cherry picked from commit“, mit den vollen Kennungen von `<V6a>` und `<V6b>`.
   - **Dateien:** `git diff --stat <vorher> HEAD` nennt genau die sieben Dateien von `<V6a>` und `<V6b>`, alle unter
     `electron-app/`: `main.js`, `rowboat-direkt-client.js`, `rowboat-direkt-client.test.js`,
     `rowboat-direkt-verbindung.js`, `rowboat-direkt-verbindung.test.js`, `rowboat-modus.js`,
     `rowboat-modus.test.js`.
   - **Inhalt:** Ein Vermerk allein beweist nicht, was im Commit steckt. Darum die Änderung selbst vergleichen:
     `git diff <vorher> HEAD | git patch-id --stable` und `git diff <V6a>^ <V6b> | git patch-id --stable` zeigen
     dieselbe erste Spalte. Weicht sie ab, weil der Betriebsstand in diesen Dateien schon eigene Zeilen hat:
     `git diff <V6b> HEAD -- <die sieben Dateien>` zeigen. Jeder Abschnitt dort muss auch in
     `git diff <V6a>^ <vorher> -- <die sieben Dateien>` stehen, also eine Abweichung des Betriebsstands sein, die es
     vorher schon gab. Steht dort etwas anderes: **anhalten.**
   - **Tests:** in `electron-app`
     `node --test rowboat-direkt-verbindung.test.js rowboat-direkt-client.test.js rowboat-modus.test.js` ist grün.
     Sie brauchen `node_modules` im Arbeitsbaum. Die kommen nur über eine Verknüpfung auf die des
     Betriebs-Checkouts, nie über `npm install` oder `npm ci`:
     `New-Item -ItemType Junction -Path <koord-arbeitsbaum-voice>\electron-app\node_modules -Target <betriebs-voice>\electron-app\node_modules`.
     Vor dem Entfernen des Arbeitsbaums wird die Verknüpfung gelöst, sonst folgt das Entfernen ihr in den
     Betriebs-Checkout: `cmd /c rmdir <koord-arbeitsbaum-voice>\electron-app\node_modules` (löst nur die
     Verknüpfung), danach zeigt `Test-Path <betriebs-voice>\electron-app\node_modules` weiter `True`.

   Dann im Betriebs-Checkout:

   ```
   git -C <betriebs-voice> status --short
   git -C <betriebs-voice> fetch <Pfad von koord-arbeitsbaum-voice> cc/koord-orga-1c-app
   git -C <betriebs-voice> checkout --detach FETCH_HEAD
   ```

   `status --short` ist vorher leer, sonst anhalten. Der Zweig `cc/koord-orga-1c-app` bleibt lokal und wird nicht
   gepusht. Danach startet der Betreiber die App einmal neu, zu dem Moment, den er wählt. Der Neustart unterbricht
   laufende Sitzungen.

**Prüfen** (liest nur):

- `git -C <betriebs-voice> log --format=%B <vorher>..HEAD | Select-String -SimpleMatch 'cherry picked from commit'`
  zeigt genau zwei Zeilen, mit den vollen Kennungen von `<V6a>` und `<V6b>`. (Ein Vorfahr-Test mit `<V6b>` greift
  hier nicht, weil `cherry-pick` neue Commits anlegt.) `git -C <betriebs-voice> rev-parse HEAD` ist gleich dem Kopf
  von `cc/koord-orga-1c-app`, also dem Stand, dessen Inhalt oben verglichen wurde. Dazu
  `Select-String -LiteralPath <betriebs-voice>\electron-app\rowboat-direkt-verbindung.js -SimpleMatch 'x-vibemind-organisation'`
  findet mindestens eine Zeile.
- In `vibemind`: Die Rowboat-Fläche zeigt Chats und öffnet einen. Wechsel auf `<marke-b>` ohne Neustart: Die Fläche
  zeigt weiter Chats und keinen Fehler. Ein Fehler hier kann ein abgelehnter Kopf sein (400). Wechsel zurück auf
  `vibemind`: wie vorher.
- Ob die Marke am Lauf ankommt, zeigt erst Schritt 7; dafür braucht es einen Rowboat-Lauf.

**Rückweg:** Die Koordination setzt Betriebs-voice zurück (`git -C <betriebs-voice> checkout --detach <vorher>`),
der Betreiber startet die App neu. Die gepushten Stände bleiben; ein Revert ist eine eigene Entscheidung (nie
Force-Push). Server und Sales dürfen bleiben: Ohne Kopf verhält sich alles wie vor Welle 1c.

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Schritt 7: Proben mit der Hauptmarke und mit einer zweiten Marke

**Jede der beiden Proben braucht ein eigenes Ja,** weil dabei ein Rowboat-Lauf, das Sprachmodell (Abo) und
ElevenLabs laufen und ein echter Auftrag entsteht. Jede Probe verbraucht einen Platz der Tagesgrenze für Videos in
Sales und Plätze der Tagesgrenze für gesprochene Szenen. Die Tagesgrenze gilt für alle Marken zusammen.

### Probe A: der Hauptweg

Die nächste Übergabe unter der Hauptmarke. Nach Schritt 6 trägt sie ein `marke`, und Sales nimmt es nur über
`MARKETING_MANDANT` des Ladens an, auf den Rowboat-Aufträge zeigt (Voraussetzung f). Andere Läden berührt die Probe
nicht. Probe A läuft vor Probe B.

**Ablauf:** In der App die Hauptmarke aktiv setzen, in Rowboat einen neuen Chat öffnen und ein Konzept als Video
übergeben lassen.

**Erwartung:**

1. Rowboat sagt „Auftrag angelegt“ und nennt `<kurzname-hauptmarke>`. Kein Satz „nicht freigegeben“.
2. Auf der `<vm>`: `tail -n 1 ~/rowboat-headless/auftraege-log/auftraege.log` endet auf
   `marke=<kurzname-hauptmarke>`.
3. Im Auftragsbuch auf dem `<mini-pc>` dieselbe Abfrage wie unten in Probe B, Punkt 4: dieselben 8 Zeichen wie die
   Antwort, und der Mandant ist die Marke dieses Ladens (`<laden-marke>`, nach Voraussetzung f) gleich
   `<kurzname-hauptmarke>`).

Bei „nicht freigegeben“ oder einer anderen Abweichung: anhalten, Schritt 6 rückwärts (die App schickt dann keine Marke
mehr, und alles verhält sich wie vor Welle 1c), dann den Befund der Koordination geben.

### Probe B: eine zweite Marke

**Vorher prüfen** (liest nur): `<marke-b>` steht in der Liste (Schritt 5) und ist eingerichtet (Voraussetzung b und
c). Für `<marke-b>` gibt es keinen Behelf-Eintrag; sonst zeigt das Video bis Schritt 8 das Aussehen des Behelfs. Aus
dem gewählten Konzept läuft für `<marke-b>` noch kein Auftrag.

**Ablauf:** In der App `<marke-b>` aktiv setzen, in Rowboat einen neuen Chat öffnen und darum bitten, das Konzept
`<Konzept>` als Video zu übergeben. Die Fähigkeit `konzept` kündigt das bezahlte Video an; danach ruft der Agent das
Werkzeug auf.

**Erwartung:**

1. Rowboat sagt „Auftrag angelegt“ und nennt `<marke-b>`. Nennt das Konzept eine andere Marke, folgt der Hinweis
   „Das Konzept nennt die Marke … Das Video geht an die aktive Marke <marke-b>.“
2. Auf der `<vm>`: `tail -n 1 ~/rowboat-headless/auftraege-log/auftraege.log` endet auf `marke=<marke-b>`.
3. Auf der `<vm>`, nur Dateinamen:
   `find ~/rowboat-data/storage/turns -name '*.jsonl' -mmin -30 -exec grep -l '"organisation":"<marke-b>"' {} +`
   nennt mindestens eine Datei.
4. Im Auftragsbuch auf dem `<mini-pc>`, liest nur:

   ```
   printf '%s\n' "BEGIN READ ONLY;" "SELECT left(id::text, 8), mandant::text, stand FROM auftrag.auftraege WHERE art = 'video' ORDER BY angelegt DESC LIMIT 1;" "ROLLBACK;" | <psql>
   ```

   zeigt dieselben 8 Zeichen wie die Antwort und den Mandanten `<marke-b>`.
5. In der App mit `<marke-b>` aktiv: Marketing, „Lange Videos“ zeigt das Werk. Nach dem Lauf des Arbeiters hat das
   Video das Aussehen von `<marke-b>` (Farben aus `Marke.md`, Logo für dunklen Grund), und die Kopfzeile nennt den
   Namen der Marke aus Marketing. Mit `vibemind` aktiv erscheint das Werk dort nicht.
6. `logs\marketing\marketing_werkbank_arbeiter.err.log` ohne neuen Fehler.

Bei Abweichung: anhalten, Schritt 5 rückwärts (Liste leeren), dann den Befund der Bau-Sitzung geben.

**Rückweg:** keiner. Der Auftrag ist echt, die Kosten sind entstanden. Das Werk lässt sich in Marketing verwerfen, die
Entwürfe in Sales.

Nur mit eigenem Ja des Betreibers.

## Schritt 8: Behelf abschalten (`<B5>`)

**Stand vorher** (liest nur): Am laufenden Arbeiter ist `WERKBANK_ERKLAER_MARKEN` gesetzt (nur ob gesetzt).

**Was:** Das Startskript setzt den Behelf `WERKBANK_ERKLAER_MARKEN` nicht mehr. Der Code des Behelfs im Arbeiter
bleibt. Neue Videos der bisherigen Behelf-Reihe zeigen ab dem Neustart Aussehen und Namen ihrer eigenen Marke. Das ist
gewollt, aber eine sichtbare Änderung am laufenden Video-Betrieb. Videos, die über den Behelf entstanden sind, bleiben
bei der Marke, unter der sie angelegt wurden.

**Befehl,** am PC, je mit eigenem Ja:

1. Lesen wie in Schritt 3 a), Punkt 1: nichts vorgemerkt, die zwei Pfade unverändert, kein Werk läuft. Die zwei Pfade
   sind `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1` und
   `spaces/marketing/claw/tests/test_dienst_waechter.py`.
2. Patch als Betriebs-Commit:

   ```
   git -C <arbeitsbaum-os> diff --binary <B5>^ <B5> -- spaces/marketing > <scratchpad>\orga1c-behelf-aus.patch
   git -C <marketing-checkout-pc> apply --check --3way <scratchpad>\orga1c-behelf-aus.patch
   git -C <marketing-checkout-pc> apply --3way <scratchpad>\orga1c-behelf-aus.patch
   git -C <marketing-checkout-pc> add -- <zwei Pfade>
   git -C <marketing-checkout-pc> commit -m "chore(betrieb): Behelf fuer fremdes Aussehen im Startskript aus (Welle 1c)"
   ```

   Das Startskript im Betrieb hat eigene Abweichungen (Start-Sperre, Tagesgrenze, der Behelf-Eintrag selbst). Meldet
   `--check` einen Konflikt, darf die Koordination (nicht der Betreiber) den Eintrag von Hand entfernen, unter vier
   Bedingungen, sonst **anhalten**:
   - (a) nur im Startskript, nur die Zeile oder Zeilen, die `WERKBANK_ERKLAER_MARKEN` setzen, und ihre unmittelbar
     zugehörigen Kommentarzeilen;
   - (b) Der Diff der einen Datei zeigt nur gelöschte Zeilen und höchstens eine hinzugefügte Zeile. Die hinzugefügte
     Zeile besteht ausschließlich aus Leerraum und der einen schließenden Klammer `}`, die vorher am Ende der letzten
     gelöschten Zeile stand. Keine hinzugefügte Zeile enthält einen Variablennamen, eine Zeichenkette oder einen
     Kommentar. Unter den gelöschten Zeilen kommt kein anderer Variablenname als der des Behelf-Eintrags vor.

     Prüfbar, ohne dass ein Wert ausgegeben wird (vor dem Commit, im `<marketing-checkout-pc>`, PowerShell):

     ```
     $d = git -C <marketing-checkout-pc> diff -U0 -- spaces/marketing/claw/scripts/marketing-dienste-starten.ps1
     $plus = @($d | Where-Object { $_ -match '^\+' -and $_ -notmatch '^\+\+\+ ' })
     $minus = @($d | Where-Object { $_ -match '^-' -and $_ -notmatch '^--- ' })
     "hinzugefuegt: $($plus.Count), davon nicht nur Klammer: $(@($plus | Where-Object { $_.Substring(1) -notmatch '^\s*\}\s*$' }).Count), geloescht: $($minus.Count)"
     $minus | ForEach-Object { if ($_ -match '^-\s*(\$env:\w+|[A-Z][A-Z0-9_]{2,})\s*=') { $Matches[1] } } | Sort-Object -Unique
     git -C <marketing-checkout-pc> diff --name-only
     ```

     Erwartung: Die Zahl der hinzugefügten Zeilen ist 0 oder 1, und die hinzugefügte Zeile passt auf
     `^\s*\}\s*$` (also „davon nicht nur Klammer: 0“). Die Liste der Variablennamen nennt nur
     `WERKBANK_ERKLAER_MARKEN` (im Startskript ein Schlüssel der Umgebung des Arbeiters, `NAME = …`). Das Muster
     greift nur am Anfang einer gelöschten Zeile, so gibt es nie ein großgeschriebenes Wort aus dem Wert aus (an der
     Änderung von `<B5>` geprüft: sieben gelöschte Zeilen, ein Name). Die letzte
     Zeile nennt nur das Startskript. Die Ausgabe enthält nur Zahlen und Variablennamen, keinen Wert. Geht die
     Klammer stattdessen an das Ende der vorhergehenden, unveränderten Zeile, ist das eine geänderte Zeile mit anderem
     Inhalt und nicht erlaubt; dann **anhalten.**
   - (c) die Testdatei kommt weiter per Patch (nur ihr Teil aus `<B5>`); passt auch der nicht: anhalten;
   - (d) der PowerShell-Parser meldet 0 Fehler, mit dem vollen Pfad des Startskripts:
     `$f=$null; [System.Management.Automation.Language.Parser]::ParseFile('<marketing-checkout-pc>\spaces\marketing\claw\scripts\marketing-dienste-starten.ps1', [ref]$null, [ref]$f) | Out-Null; $f.Count`
     zeigt `0`. Und `test_dienst_waechter` ist grün.

   Der Wert des Eintrags wird dabei nie ausgegeben, auch nicht in einem Diff, der in einen Chat geht: Er enthält
   Markennamen. Nach außen gehen nur die Zahlen der gelöschten und hinzugefügten Zeilen und die Variablennamen.
   Prüfen: `show --stat --format= HEAD` nennt genau die zwei Dateien;
   `<python> -m pytest spaces/marketing/claw/tests/test_dienst_waechter.py -q -p no:cacheprovider --basetemp <temp-ordner>`
   ist grün.
3. Den Arbeiter neu starten wie in Schritt 3 a), Punkt 4. Nur über das Startskript übernimmt er dessen Umgebung.

**Prüfen** (liest nur): genau ein Prozess-Paar, `/healthz` auf 8155 meldet „wartet“, das Fehler-Log ohne neuen
Fehler. Am Prozess nur die Namen ansehen, nie Werte:

```
<python> -c "import psutil; print([sorted(k for k in p.environ() if k.startswith('WERKBANK_')) for p in psutil.process_iter(['name','cmdline']) if (p.info['name'] or '').lower()=='python.exe' and 'spaces.marketing.workers.werkbank_arbeiter' in ' '.join(p.info['cmdline'] or [])])"
```

`WERKBANK_ERKLAER_MARKEN` fehlt; die übrigen Namen, die vorher da waren (etwa `WERKBANK_FIGUR` und
`WERKBANK_STIMME`), sind weiter da.

**Rückweg:** `git -C <marketing-checkout-pc> revert --no-edit <Betriebs-Commit aus 2>`, den Arbeiter neu starten. Neue
Videos der Reihe bekommen wieder das Aussehen des Behelfs.

Wartet auf das Absegnen des Betreibers. Der Rückweg steht oben in diesem Schritt.

## Bekannte Grenzen

- **Einrichtung nicht geprüft:** Ob eine freigegebene Marke in Marketing eingerichtet ist, prüft niemand. Ein Video
  für eine nicht eingerichtete Marke entsteht im Vorgabe-Aussehen und ist erst nach der Einrichtung sichtbar. Die
  Prüfung gehört ins Auftragsbuch (Welle 1d).
- **Gleiches Material für alle Marken:** Bild- und Code-Ordner, Figur, Rahmen und Stimme sind für alle Marken gleich
  (eigener Plan „Video-Setup je Marke“).
- **Wo keine aktive Marke ankommt:** bei der alten App, im Embed-Modus von Rowboat, bei Hintergrund-Läufen und bei
  Aufrufen ohne Lauf. Dort verhält sich alles wie vor Welle 1c: Ein Auftrag entsteht nur für die Marke des Ladens;
  nennt das Konzept eine andere Firma, lehnt Sales ab. Die Freigabeliste wirkt dort nicht. Hintergrund-Läufe von
  Rowboat rufen das Werkzeug weiter ohne Rückfrage auf, wie vor Welle 1c, und bleiben ohne Marke. Ein Unteragent, den
  ein Lauf mit aktiver Marke startet, trägt dagegen die Marke dieses Laufs (`<F4d>`); was das Modell ihm als Marke
  mitgibt, wirkt nicht. Ein Unteragent startet keine weiteren Unteragenten (Tiefe 1); die Marke gilt deshalb genau für
  Lauf und Kind.
- **Doppelschutz je Marke:** Dasselbe Konzept wird für dieselbe Marke nur einmal angelegt, solange seine Übergabe
  offen ist oder sein Auftrag läuft, gleich ob es mit oder ohne aktive Marke eingereicht wird. Dasselbe Konzept für
  zwei verschiedene Marken sind zwei Aufträge.
- **Alte Übergaben, was erkannt wird:** Übergaben aus der Zeit vor dem Ausrollen erkennt Sales, wenn ihre `firma`
  fehlte, leer war (`""`) oder genau die Marke des Ladens in der eingetragenen Schreibweise von `MARKETING_MANDANT`
  war. Jede solche Übergabe zählt, deren Auftrag noch läuft, nicht nur die jüngste.
- **Lücke bei alten Übergaben:** Nicht erkannt wird eine alte Übergabe, deren `firma` die Marke des Ladens mit
  Leerzeichen oder BOM am Rand war oder nur aus Leerzeichen bestand, und das nur, wenn dasselbe Konzept jetzt **mit
  aktiver Marke** kommt. Dann entsteht ein zweiter Auftrag. Ohne aktive Marke trägt dieselbe Konzeptdatei dieselbe
  `firma`, und der Doppelschutz greift. Die Lücke besteht, bis keine solche Übergabe mehr offen ist (höchstens
  24 Stunden; abgelaufene holt das Einmal-Skript des Nachholens bis 14 Tage zurück) und ihr Auftrag nicht mehr läuft
  (Stand `offen`, `in_arbeit`, `werkbank`, `erzeugt` oder `wartet_freigabe`). Schritt 6 sieht vorher nach.
- **`MARKETING_MANDANT` wird geändert:** Der Schlüssel der Marke des Ladens enthält keinen Markennamen. Ein offenes
  oder laufendes Konzept der bisherigen Marke des Ladens blockiert danach dasselbe Konzept für die neue. Steht die
  bisherige Marke danach in `MARKETING_MANDANTEN_ERLAUBT`, erkennt Sales ihre alten Übergaben nicht mehr, denn ihr
  Schlüssel enthält jetzt den Namen. Darum `MARKETING_MANDANT` nur ändern, wenn keine Übergabe offen ist und kein
  Auftrag aus ihr läuft (die Abfrage aus Schritt 6 ohne die Bedingungen zu `firma` und `marke`).
- **Wissen nicht getrennt:** Das Wissen in Rowboat ist nicht nach Marken getrennt (Stufe 2).
- **Tagesgrenzen für alle Marken zusammen:** Die Tagesgrenzen gelten für alle Marken zusammen, denn gezählt wird je
  Absender und Laden, nicht je Marke.
- **Lauf-Protokoll von Rowboat:** Es zeigt die Eingabe des Modells, nicht die vom Kern gesetzte Marke; maßgeblich ist
  das Protokoll des Auftragsdienstes (`marke=…`).
- **Zugriff über die Shell:** Ein Agent mit Shell-Zugriff kann den Dienst Rowboat-Aufträge direkt ansprechen, am Kern
  vorbei. Dann begrenzt nur die Liste in Sales, zwischen welchen Marken gewählt werden
  kann. In die Liste gehören deshalb nur Marken, für die das hinnehmbar ist.
- **Eintrag des Auftragsdienstes:** Betriebsregel: Der Eintrag des Dienstes Rowboat-Aufträge wird ausschließlich mit
  lokaler Adresse geführt, wie in `mcp-eintrag.json`. Nur so erkennt der Kern den Dienst und setzt die Marke.

### Bekannte Grenzen: Nachrichten während eines laufenden Laufs

Ein Lauf behält die Marke, mit der er begonnen hat. Eine neue Nachricht wird nur dann in einen laufenden Lauf
eingespeist, wenn sie dieselbe Marke trägt. Mit einer anderen Marke, auch ohne Marke gegen mit Marke, wartet sie und
läuft danach als eigener Lauf mit ihrer eigenen Marke.

1. **Warten nach einem Markenwechsel:** Nach einem Wechsel der Marke wartet eine neue Nachricht, bis der laufende Lauf
   fertig, gescheitert oder abgebrochen ist. Solange steht sie als „Queued“ über dem Eingabefeld, ohne Angabe, worauf
   sie wartet.
2. **Kein Zeitlimit:** Es gibt kein Zeitlimit für einen Lauf oder eine offene Freigabefrage. Hängt der laufende Lauf an
   einer Freigabefrage, wartet die Nachricht, bis die Frage beantwortet oder der Lauf abgebrochen ist. Die Antwort auf
   eine Freigabefrage geht immer direkt an den Lauf, der gefragt hat, gleich welche Marke gerade gewählt ist. Es
   entsteht keine Sackgasse.
3. **Abbruch:** Wird der Lauf abgebrochen, kommen die wartenden Nachrichten in das Eingabefeld zurück.
4. **Gescheiterter Lauf:** Scheitert der laufende Lauf, auch an einem Fehler der Infrastruktur, wird die wartende
   Nachricht danach befördert und läuft als eigener Lauf mit ihrer eigenen Marke (`<F4e>`). Scheitert dabei auch
   das Schließen des gescheiterten Laufs, bleibt sie sichtbar wartend; es gibt genau einen Versuch. Der Betreiber
   nimmt sie dann heraus oder schickt sie neu.
5. **Neustart des Servers:** Die Warteschlange liegt nur im Speicher. Ein Neustart des Rowboat-Servers verwirft
   wartende Nachrichten ohne Meldung. Das galt schon vor dieser Welle. Darum prüft Schritt 4 b) vor dem Tausch, dass
   kein Lauf arbeitet und nichts wartet; dasselbe gilt für seinen Rückweg.

Die Anzeige, worauf eine wartende Nachricht wartet und welche Marke sie trägt, ist ein späterer Punkt und gehört nicht
zu dieser Welle.

## Von der Koordination festgelegt (16.12.)

1. **`marketing-api` auf der VM** (Schritt 3 b): Erwartet ist, dass der Checkout wieder `master` folgt. Steht er am Tag
   losgelöst, baut die Koordination den Zweig `cc/betrieb-vm-orga-1c-kopfzeile` aus genau dem Stand `<vorher>` mit dem
   Patch aus 3 a) und rollt ihn losgelöst aus; bei einem Konflikt wird angehalten, nichts von Hand aufgelöst. Während
   des Schritts läuft kein Sales-Update. Folgte der Checkout `master`, führt der Rückweg dauerhaft nur über einen
   Revert auf `master` (eigenes Ja); bis dahin gibt es den schnellen Zwischenschritt aus 3 b), ebenfalls nur auf das
   Wort des Betreibers.
2. **Betriebs-voice** (Schritt 6): Die Koordination baut `cc/koord-orga-1c-app` aus dem Stand von Betriebs-voice am Tag
   mit `cherry-pick -x` von `<V6a>` und `<V6b>`, holt ihn per `fetch` in den Betriebs-Checkout und setzt ihn
   losgelöst; der Zweig bleibt lokal. Geprüft wird am Herkunftsvermerk und zusätzlich am Inhalt der Änderung. Bei
   einem Konflikt oder einer unerklärten Abweichung wird angehalten. Den Neustart der App macht der Betreiber.
3. **Behelf-Eintrag im Betriebs-Startskript** (Schritt 8): Passt der Patch nicht, entfernt die Koordination den
   Eintrag von Hand unter den vier Bedingungen dort; sonst wird angehalten. Der Wert wird nie ausgegeben.
4. **Gepinnte Rowboat-Kopie in vibemind-os:** `spaces/rowboat/rowboat` und `UPSTREAM.md` kennen `<F3a>` bis `<F4f>`
   nicht. Der Abgleich (mit `spaces/rowboat/scripts/sync_desktop.py`) ist nicht Teil von 1c. Er wird eine eigene
   Aufgabe der Koordination nach Schritt 7, in einem eigenen Arbeitsbaum auf dem Betriebsstand, mit eigenem Ja des
   Betreibers für `master`. Bis er steht, gilt die Sperre aus Schritt 4 („kein volles `bauen.ps1`“), die die
   Koordination ins `WORKBOARD.md` einträgt, mit der lesenden Prüfung dort. Ein voller Bau ohne Abgleich setzte den
   alten Kern ein; dann könnte das Sprachmodell das Argument `marke` wieder selbst füllen, und nur die Liste in Sales
   begrenzte die Wahl. Vorher Schritt 5 rückwärts.

## Nicht in dieser Liste

- Video-Setup je Marke: Rahmen, Figur, Folien, Stimme und Bildordner als Daten der Marke, Avatare zum Auswählen.
- Die Werkbank als Agentensystem (Entwurf „Video-Skills und Hermes-Regie“, eigene Sitzung).
- Event-Management und Auftragsbuch (Welle 1d).

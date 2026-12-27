# Sales über die VibeMind-Anmeldung: Ausroll-Liste

Diese Liste ist nur Dokumentation. Beim Bau ist nichts davon gelaufen: nichts ist zusammengeführt, eingespielt oder neu
gestartet. **Jeder Schritt braucht ein eigenes Ja des Betreibers**, auch jeder Rückweg. Ein Ja gilt nur für diesen einen
Schritt.

Danach öffnet der Reiter Sales in der VibeMind-App ohne zweite Anmeldung. Wer Admin ist und wer gesperrt ist, sagt bei
jeder Anfrage der Zugangsdienst. Die eigene Anmeldung von Sales (Name und Passwort) bleibt, zum Beispiel fürs Handy.

- Plan: `docs/superpowers/plans/2026-12-27-sales-anmeldung-ueber-vibemind.md`
- **Handbuch** heißt unten immer: Sales-Repo, `docs/03_RUNBOOK.md`, Abschnitt „Anmeldung über VibeMind“. Dort stehen
  alle Befehle, die Rollen, die Meldungen und das Sperren.
- Zweig in allen drei Repos (vibemind-os, Sales, App): `cc/sales-vibemind-anmeldung`. Am Zugangsdienst ändert sich
  nichts, vibemind-os bringt nur Tests und Doku.

Das Repo ist öffentlich: Hier stehen keine Namen, Marken oder Adressen. Platzhalter: `<zugang-url>` (Adresse des
Zugangsdienstes), `<kurzname>` (Marke, für die dieser Laden läuft), `<zweig>` (Zweig von Sales, den der Betrieb
verfolgt), `<laden-schema>` und `<db-container>` wie im Handbuch.

## Die zwei Schalter

| Wo | Einstellung | Vorgabe |
|---|---|---|
| Sales, nur `sales-ui` | `VIBEMIND_ZUGANG_STUFE_SALES` = `aus`, `melden` oder `scharf`, dazu `VIBEMIND_ZUGANG_URL` und `VIBEMIND_ZUGANG_ORGANISATION` | `aus` |
| App am PC | `SALES_ANMELDUNG=an` | nicht gesetzt: die App sendet nichts an Sales |

Was eine Person sieht:

| Stufe in Sales | App ohne Schalter | App mit `SALES_ANMELDUNG=an` |
|---|---|---|
| `aus` | Anmeldeseite von Sales, wie heute | dasselbe |
| `melden` | wie heute | Mit gültiger eigener Sitzung: wie heute. Ohne sie: direkt in Sales. Lehnt der Zugangsdienst ab: Anmeldeseite von Sales. |
| `scharf` | wie heute | Direkt in Sales, mit der Rolle vom Zugangsdienst. Sonst ein Hinweis mit Grund und „Erneut versuchen“. |

Im Browser und am Handy gilt in jeder Stufe nur die eigene Anmeldung.

## Vorsicht beim Ausrollen von Sales

**`deploy/update.sh` und der Dienst `sales-update` nie nebenbei starten.** Der Lauf reicht weiter als dieser Zweig. Das
alles gehört ins Ja des Betreibers:

- **Fremde Arbeit geht mit.** Er spielt alles ein, was auf dem Zweig des Betriebs liegt. Vorher ansehen:
  `git log --oneline HEAD..origin/<zweig>` im laufenden Ordner, nach `git fetch origin`.
- **Alle Läden.** Dieser Zweig ändert `sales-mcp/` und `docker-compose.yml`. Darum baut und startet der Lauf in jedem
  Laden jeden Dienst neu, der gerade läuft.
- **WhatsApp und Agent.** Auch der WhatsApp-Dienst (`openwa`) wird neu gebaut, danach wartet der Lauf bis zu 4 Minuten
  auf seine Sitzung. Der Agent-Gateway (`sales-claw`) startet neu.
- **Rückbau von selbst.** Ist die Abnahme danach rot, setzt das Skript den Ordner mit `git reset --hard` auf den alten
  Stand und baut die Sales-Dienste noch einmal. Die Abnahme prüft nur den Basis-Laden und entfällt, wenn dort nicht alle
  Kerndienste liefen.
- **Marketing.** Am Ende zieht er den Marketing-Stand nach und startet bei Änderungen die Marketing-API neu. Soll nur
  Sales hinaus: `update.sh` von Hand mit `MARKETING_OS=<Ordner, den es nicht gibt>` aufrufen. Beim Start über
  `sales-update` geht das nicht.

Was herauskam, steht in `~/sales-betrieb/update-status.json` unter `ergebnis`:

| `ergebnis` | Bedeutung |
|---|---|
| `eingespielt` | neuer Stand läuft; bei `hinweis` nachsehen, ob die Abnahme übersprungen wurde |
| `rollback` | Abnahme war rot, der alte Stand läuft wieder. Nicht weitermachen. |
| `notfall` | auch der Rückbau ist rot, ein Mensch muss ran |
| `aktuell` | nichts gebaut, der Ordner stand schon auf dem neuen Stand |
| `fehler` | abgebrochen, Grund in `hinweis`; die Sales-Dienste können da schon neu gebaut sein |

Ist der `zeitpunkt` älter als der Lauf, brach das Skript mittendrin ab, etwa beim Bauen. Der Ordner steht dann womöglich
schon auf dem neuen Stand, und ein zweiter Lauf meldet nur „Bereits aktuell“. Dann anhalten und nachfragen.

**Nie `git pull` im laufenden Ordner**, aus demselben Grund: `update.sh` baut danach nichts mehr.

Vor Schritt 2 im `WORKBOARD.md` und in der maschinenweiten Koordination claimen (Datenbank, Sales, App am PC).

## Vorher zu entscheiden, bevor außer dem Betreiber jemand hineinkommt

- **Wer darf hinein?** Es zählen **zwei** Mitgliederlisten: die der Marke und die der übergeordneten Organisation. Deren
  Mitglieder kommen mit hinein, solange die Mitarbeit in der Marke an ist, und das ist die Vorgabe. Wer keine eigene
  Auswahl an Bereichen hat, bekommt Sales von selbst.
- **Was sehen sie?** Fast den ganzen Laden. Schon die Rolle `lesen` zeigt alle Kontakte, Entwürfe und Chats, nur keine
  fremden Postfächer.
- **Wer darf freigeben?** Alle Admins aus **beiden** Listen, also auch Nachrichten nach außen. Alle anderen dürfen nur
  lesen, oder Kalender pflegen, wenn ihre Zeile in Sales `kalender` sagt.
- Steht jemand in beiden Listen, zählt nur die der Marke.

Umgesetzt wird das in Schritt 6 a.

## Schritte

Die Reihenfolge ist Pflicht. Befehle auf der VM laufen im Ordner `~/sales-claw`. Sie gelten für den Basis-Laden, die
Namen für weitere Läden stehen im Handbuch unter „Einschalten“.

**Abweichung vom Plan:** Dort steht das Verknüpfen vor dem Ausrollen. Das geht nicht, denn `benutzer_verbinden.py`
liegt erst mit dem neuen Stand im Container. Darum wird erst mit Stufe `aus` ausgerollt, dann verknüpft, dann `melden`
eingeschaltet. In `aus` liest Sales die neue Spalte nicht, es kann also keine automatische Zeile entstehen.

### Schritt 1: Voraussetzungen prüfen (liest nur)

- Die Adresse des Sales-Reiters (`SALES_UI_URL` der App) beginnt mit `https://`. Sonst gibt die App die Anmeldung nicht
  heraus; `http` geht nur zum eigenen Rechner. Ist sie nicht https: **anhalten**, das ist eine eigene Aufgabe.
- `<zugang-url>` ist ebenfalls https. `curl.exe -s -o NUL -w "%{http_code}" <zugang-url>/v1/organisationen` gibt `401`.
- `<kurzname>` besteht nur aus Kleinbuchstaben und Ziffern, **ohne Bindestrich**. Sonst lehnt Sales jede Anfrage aus
  der App ab.
- Sales fragt heute im Browser nach Name und Passwort. Tut es das nicht, ist `UI_SESSION_SECRET` leer. Dann steht Sales
  auch in `melden` jedem offen, und die Probe in Schritt 7 beweist nichts. Erst mit dem Betreiber klären.
- In der Verwaltung nachsehen und notieren: Haben die Marke und die übergeordnete Organisation den Bereich `sales`? Ist
  die Mitarbeit in der Marke an? Aus **beiden** Mitgliederlisten auch notieren, wer eine eigene Auswahl an Bereichen hat
  und welche. Die Notiz enthält Mail-Adressen: nicht in ein Repo oder in einen Chat. Geändert wird hier nichts, das
  kommt in Schritt 6 a.
- Der Betreiber ist Mitglied der Marke, oder der übergeordneten Organisation, wenn diese in der Marke mitarbeiten darf.
  Ihm selbst ist der Bereich `sales` nicht entzogen. Betreiber zu sein genügt allein nicht: Ohne Mitgliedschaft
  antwortet der Zugangsdienst mit 403.
- **Rückweg:** keiner nötig.

### Schritt 2: Probe an einer Kopie des echten Schemas

Eigenes Ja des Betreibers, vor jeder Änderung an der echten Datenbank. Der Bau hat die echte Sales-Datenbank nie
gesehen.

1. Nur die Struktur von `<laden-schema>` ausleiten: `pg_dump --schema-only --schema=<laden-schema>`, ohne Daten.
2. Eine Wegwerf-Datenbank mit derselben Hauptversion von Postgres anlegen. Nie ein Schema der echten Datenbank nehmen.
3. Dort **zuerst** die Rollen und Erweiterungen anlegen. Sie stehen nicht im Auszug. Welche Rollen fehlen, sagt er
   selbst: die Namen hinter `OWNER TO` und hinter `GRANT … TO`. `create role <name> nologin` genügt, ohne Passwort.
   Drei Erweiterungen, jede in ihrem Schema, sonst scheitert der Auszug:

   ```sql
   create schema if not exists extensions;
   create extension if not exists vector with schema public;
   create extension if not exists pg_trgm with schema extensions;
   create extension if not exists pgcrypto with schema extensions;
   ```

4. Den Auszug mit `ON_ERROR_STOP=1` einspielen.
5. `db/zugang-konto.sql` zweimal, dann `db/zugang-konto-zurueck.sql`, dann noch einmal `db/zugang-konto.sql`.

- **Prüfen:** Alle vier Läufe enden ohne Fehler. `benutzer` hat die Spalte `zugang_konto` und den Index
  `benutzer_zugang_konto`. Die Rolle, mit der Sales arbeitet, hat `select`, `insert` und `update` auf `benutzer`.
- **Rückweg:** Wegwerf-Datenbank löschen.

### Schritt 3: Zusammenführen, sichern, Spalte anlegen

Drei Dinge, **jedes mit eigenem Ja**. Das Handbuch hat Sicherung und Spalte in einem Befehl; hier sind sie getrennt.

**a) Zusammenführen.** Die Zweige mit `--no-ff` zusammenführen und pushen: in Sales auf `<zweig>`, dazu vibemind-os und
die App. Ab jetzt nimmt jedes Sales-Update den neuen Stand mit. Mit Stufe `aus` ist das unschädlich.

**b) Sichern.** Die Datei enthält Kundendaten und Passwort-Hashes. Nie in ein Repo legen.

```bash
mkdir -p ~/sicherung
SICHERUNG=~/sicherung/<laden-schema>-vor-zugang-konto-$(date +%F-%H%M%S).sql
( umask 077; docker exec <db-container> pg_dump -U supabase_admin -d postgres --schema=<laden-schema> \
  > "$SICHERUNG" ) && echo gesichert
grep -c -e '^COPY <laden-schema>\.benutzer ' -e 'PostgreSQL database dump complete' "$SICHERUNG"
```

Erwartung: `gesichert`, dann `2`. Sonst **anhalten**. Durch die Uhrzeit im Namen überschreibt ein zweiter Lauf die erste
Sicherung nicht. Alle Zeilen in derselben Shell ausführen, sonst ist `SICHERUNG` leer.

**c) Spalte anlegen.** Die SQL-Datei liegt vor Schritt 4 noch nicht im laufenden Ordner. Sie kommt darum direkt aus dem
geholten Stand, der Ordner bleibt, wie er ist:

```bash
git fetch origin
git show origin/<zweig>:db/zugang-konto.sql | docker exec -i <db-container> \
  psql -U supabase_admin -d postgres -v ON_ERROR_STOP=1 -v schema=<laden-schema>
docker exec <db-container> psql -U supabase_admin -d postgres -c '\d <laden-schema>.benutzer'
```

- **Prüfen:** Das Einspielen endet mit `COMMIT`. Steht dort `fatal:`, stimmt der Zweigname nicht, und es wurde nichts
  geändert. Danach zeigt die Tabelle `zugang_konto` und `benutzer_zugang_konto`. Die eigene Anmeldung von Sales geht
  weiter.
- **Rückweg c), immer vor a):** meist keiner. Die Spalte darf stehen bleiben, der alte Stand beachtet sie nicht. Soll
  sie weg, zuerst die Stufe auf `aus`. Die Datei kommt aus dem Merge-Commit von Sales, nicht vom Zweig: Nach dem
  Rückweg a) gibt es sie dort nicht mehr. `<merge-commit>` gleich bei a) notieren.

  ```bash
  git show <merge-commit>:db/zugang-konto-zurueck.sql | docker exec -i <db-container> \
    psql -U supabase_admin -d postgres -v ON_ERROR_STOP=1 -v schema=<laden-schema>
  ```

  Erwartung: Die Ausgabe endet mit `COMMIT`. Steht dort `fatal:` oder fehlt `COMMIT`, wurde nichts geändert. Die
  Verknüpfungen sind danach verloren.
- **Rückweg a):** Merge mit `git revert -m 1` zurücknehmen und pushen, nie Force-Push. **Achtung:** Danach bringt ein
  neuer Merge desselben Zweigs nichts mehr. Für den nächsten Anlauf zuerst den Revert selbst zurücknehmen.

### Schritt 4: Sales mit Stufe `aus` ausrollen

Das Ja gilt für alles, was oben unter „Vorsicht beim Ausrollen von Sales“ steht, nicht nur für diese Anmeldung.

- In der `.env` des Ladens eintragen: `VIBEMIND_ZUGANG_URL=<zugang-url>`, `VIBEMIND_ZUGANG_ORGANISATION=<kurzname>`,
  `VIBEMIND_ZUGANG_STUFE_SALES=aus`. Ein Tippfehler in der Stufe gilt als `scharf`.
- Dann ausrollen, **einer** der beiden Befehle:

  ```bash
  bash deploy/update.sh                                            # Sales und Marketing
  MARKETING_OS=<Ordner, den es nicht gibt> bash deploy/update.sh   # nur Sales
  ```

- **Prüfen:**
  1. `~/sales-betrieb/update-status.json` nennt `eingespielt` und die Zeit dieses Laufs. Nennt sie `aktuell`, stand der
     Ordner schon auf dem neuen Stand, etwa durch ein Update nach Schritt 3. Gebaut wurde jetzt nichts, und die neuen
     Werte sind noch nicht im Container. Erst nachsehen, ob der neue Stand damals wirklich gebaut wurde:

     ```bash
     docker exec sales-mcp ls benutzer_verbinden.py
     docker exec sales-ui ls vibemind_anmeldung.py
     ```

     Fehlt eine der beiden Dateien, **anhalten** und nachfragen. Sind beide da: `bash deploy/sales-ui-neu.sh`, danach
     weiter mit Punkt 2.
  2. `sudo -n /usr/local/sbin/sperren-pruefen` meldet GRUEN.
  3. Alle drei Werte sind im Container angekommen:

     ```bash
     docker exec sales-ui sh -c 'env | grep ^VIBEMIND_ZUGANG_'
     ```

  4. Der Container erreicht den Zugangsdienst. Der Befehl nimmt die Werte aus dem Container und fragt mit einer
     erfundenen Anmeldung:

     ```bash
     docker exec sales-ui python -c "import os; from spaces.zugang.einlass import einstellungen_lesen, http_holen; e = einstellungen_lesen(os.environ, 'sales'); print(e.stufe, e.vollstaendig, http_holen(e.adresse, e.organisation, 'probe')[0])"
     ```

     Erwartung: `aus True 401`. `unknown url type` heißt: Die Adresse fehlt oder ist ungültig. Jeder andere Fehler
     heißt: Name, Weg oder Zertifikat passen aus dem Container heraus nicht. Dann **anhalten**, in `scharf` käme
     niemand über die App hinein.
  5. Anmelden, `/freigaben` ansehen und Abmelden gehen wie vorher.
- **Rückweg:** Merge zurücknehmen (Schritt 3, Rückweg a) und noch einmal ausrollen. **Das reicht genauso weit wie das
  Ausrollen:** alle Läden, WhatsApp, Gateway, Marketing. Es braucht dasselbe Ja. Meist genügt es, die Stufe auf `aus` zu
  lassen. Soll auch die Spalte weg, **vorher** Schritt 3, Rückweg c; auch er endet mit `COMMIT`.

### Schritt 5: Die Zeile des Betreibers verknüpfen

- Im Handbuch „Verknüpfen und lösen“. Die Konto-Kennung steht in der Mitgliederliste der Marke. Ist der Betreiber nur
  Mitglied der übergeordneten Organisation, fehlt er dort; dann steht sie in **deren** Liste. Die Kennung nicht in
  Chat, Log oder Repo schreiben.
- **Prüfen:** Das Skript meldet `OK: …` und nennt die Zeile nicht abgeschaltet.
- Vergessen? Dann legt Sales beim ersten Öffnen über die App eine leere Zeile an, ohne Post und privaten Kalender.
  Späteres Verknüpfen repariert das.
- **Rückweg:** `benutzer_verbinden.py --loesen <name>`, aber nur in Stufe `aus`.

### Schritt 6: Bereich `sales` freigeben, dann Stufe `melden`

Zwei Dinge, je ein eigenes Ja.

**a) Bereich `sales`.** In der Verwaltung des Zugangsdienstes. Die Bereiche einer Organisation ändert nur der Betreiber.
Ist die Mitarbeit in der Marke aus, entfallen die Punkte 1 und 2.

**Im Ja nennen, denn es wirkt über diesen Laden hinaus:** Hat die übergeordnete Organisation den Bereich `sales`,

- erben ihn alle Marken, die danach in der App neu angelegt werden,
- verlieren ihn ihre Mitglieder, deren eigene Auswahl `sales` nicht enthält, in jeder anderen Marke, die ihn schon hat
  und in die sie nur über die übergeordnete Organisation kommen. Wer ihn dort behalten soll, bekommt `sales` in seiner
  Auswahl dazu. Er hat ihn dann in allen Marken mit Mitarbeit, die den Bereich haben, auch in dieser.

1. **Zuerst die übergeordnete Organisation:** Sie bekommt den Bereich `sales`. Hat ihn nur die Marke, kommt jedes Mitglied
   der übergeordneten in Sales hinein, und einzeln ausnehmen lässt sich dort niemand.
2. **Ihre Mitgliederliste durchgehen.** Wer Sales nicht sehen soll, bekommt eine Auswahl ohne `sales`. Sie gilt für alle
   Marken, in die die Person nur über die übergeordnete Organisation kommt.
3. **Dann die Mitgliederliste der Marke**, genauso. Wer in der Marke direkt Mitglied ist, für den zählt nur die Auswahl
   dort.
4. **Erst danach die Marke selbst:** Sie bekommt den Bereich `sales`, wenn sie ihn noch nicht hat. Wer dort schon eine
   eigene Auswahl hatte und Sales benutzen soll, bekommt `sales` jetzt dazu; vorher lehnt der Dienst das ab.
5. In beiden Listen ansehen, wer Admin ist. Diese Personen dürfen freigeben.

- **Prüfen:** Wer in beiden Listen übrig bleibt, ist genau der Kreis, den der Betreiber entschieden hat. Er selbst ist
  dabei.
- **Rückweg:** Den in Schritt 1 notierten Stand wieder einstellen, auch die eigene Auswahl der Mitglieder. Hatte die
  Marke den Bereich vorher nicht, ihn **zuerst dort** wegnehmen, dann bei der übergeordneten Organisation.

**b) Stufe `melden`.**

- In der `.env` auf `melden` stellen und `sales-ui` neu erzeugen (Handbuch, „Einschalten“; ein `restart` genügt nicht).
- **Prüfen:** `sperren-pruefen` meldet GRUEN. Der Befehl mit `env` aus Schritt 4 zeigt `melden`. Die eigene Anmeldung
  geht wie vorher. Mehr ist noch nicht zu sehen, weil die App noch nichts sendet.
- **Rückweg:** Stufe `aus`, `sales-ui` neu erzeugen, `sperren-pruefen`.

**Ab jetzt bis zum Ende von Schritt 9:** Jedes Neuerzeugen von `sales-ui` löscht sein Log, auch ein Sales-Update. Das
Log ist der Nachweis des Probebetriebs. Darum vorher sichern (es enthält Benutzernamen):

```bash
( umask 077; docker logs sales-ui > ~/sicherung/sales-ui-log-$(date +%F-%H%M).txt 2>&1 )
```

### Schritt 7: App umstellen und gemeinsam ansehen

Zwei Dinge, je ein eigenes Ja.

**a) App-Stand.** Die App muss den Zweig der App enthalten. Ein älterer Stand kennt den Schalter nicht und sendet nichts.
Mit ihm kommt alles andere, was seit dem laufenden Stand dazugekommen ist. Vorher ansehen und im Ja nennen:
`git log --oneline <laufender-stand>..<neuer-stand>`. Den laufenden Stand notieren. **Rückweg:** App auf den notierten
Stand, neu starten.

**b) Schalter.** `SALES_ANMELDUNG=an` dort eintragen, wo auch `SALES_UI_URL` steht. Die App neu starten, anmelden und die
Marke `<kurzname>` wählen. Die Anmeldung der App selbst muss eingeschaltet sein (`VIBEMIND_ANMELDUNG=an`).
**Rückweg:** Schalter entfernen, App neu starten. Das wirkt allein, auch wenn Sales auf `melden` oder `scharf` steht.

**Prüfen, in dieser Reihenfolge:**

1. Im Reiter Sales „Abmelden“ drücken. Sonst gewinnt in `melden` die eigene Sitzung, und man prüft nur den alten Weg.
2. Jetzt steht dort die Anmeldeseite, auch wenn alles stimmt. Den Reiter zu wechseln lädt sie nicht neu. In der Leiste
   darüber **„⌂ Start“** drücken. Fehlt die Leiste, die App neu starten. Fehlt der Reiter Sales ganz, hat die Person in
   dieser Marke den Bereich `sales` nicht (Schritt 6 a).
3. **Gelungen:** Sales öffnet ohne Anmeldeseite, im Menü fehlt „Abmelden“, und der Betreiber sieht unter „Mails“
   sein eigenes Postfach. Fehlt das Postfach, ist seine Zeile nicht verknüpft (Schritt 5). Hat er in diesem Laden gar
   kein Postfach, sagt das nichts. Dann das Verknüpfen aus Schritt 5 wiederholen: `OK` heißt verknüpft.
4. Erst danach das Log lesen (Handbuch, „Einschalten“, mit der Bedeutung jeder Art).

**Anmeldeseite kommt wieder und das Log ist leer:** Dann sendet die App diesem Laden nichts. Mögliche Gründe:

- `SALES_ANMELDUNG` steht nicht auf `an`, oder der App-Stand ist zu alt (Punkt a).
- Die Anmeldung der App ist aus: `VIBEMIND_ANMELDUNG` steht nicht auf `an`.
- `SALES_UI_URL` ist eine `http`-Adresse zu einem anderen Rechner. Dann steht im Log der **App** „Anmeldung geht nur
  verschluesselt oder an diesen Rechner“.
- `SALES_UI_URL` zeigt auf einen anderen Laden. Dann steht die Meldung in dessen Log, oder nirgends, wenn dort `aus` gilt.

**Ein leeres Log beweist nichts.** Eine gelungene Anmeldung über die App steht nie darin. Es zählt nur, was in Punkt 3 zu
sehen ist.

**Auch mit eigener Sitzung entsteht eine automatische Zeile.** Bevor die App den Reiter lädt, schickt sie eine
Prüfanfrage ohne Cookie. Sales legt dabei für jede nicht verknüpfte Person eine leere Zeile an. Das Verknüpfen löst sie
später ab.

### Schritt 8: Alle anderen mit einem Sales-Benutzer

Pflicht vor `scharf`, wenn außer dem Betreiber jemand die App mit `SALES_ANMELDUNG=an` benutzt. `melden` zeigt diese
Probleme **nicht**, denn dort gewinnt die eigene Sitzung. In `scharf` zählt sie im Reiter nicht mehr. Dann gilt:

- **Nicht verknüpft:** Die Person bekommt eine neue, leere Zeile ohne ihre Mails und ihren privaten Kalender, oder den
  Hinweis „Benutzer nicht zugeordnet“.
- **`freigeben` in der Tabelle, aber in VibeMind kein Admin:** Sie darf nur noch lesen.

So geht es:

1. Die Benutzer auflisten (liest nur) und mit dem Betreiber durchgehen, wer die App benutzt:

   ```sql
   select name, rolle, zugang_konto is not null as verknuepft, passwort_hash = 'kein-passwort' as automatisch
   from <laden-schema>.benutzer where aktiv order by name;
   ```

2. Für jede dieser Personen prüfen: Mitglied der Marke oder der übergeordneten Organisation? Bereich `sales`? Soll sie
   freigeben, muss sie Admin sein: in der Marke, wenn sie dort Mitglied ist, sonst in der übergeordneten Organisation. Dort
   ist sie es dann für alle Marken mit Mitarbeit. Das entscheidet der Betreiber.
3. Ihre Zeile verknüpfen, wie in Schritt 5. Jede Verknüpfung mit Ja des Betreibers.
4. Die Prüfung aus Schritt 7 mit jeder Person an ihrer App wiederholen, auch „Abmelden“ und „⌂ Start“.

- **Rückweg:** wie in Schritt 5. In `melden` ist nach dem Lösen wieder eine leere Zeile möglich.

### Schritt 9: Stufe `scharf`

- Erst nach einigen Tagen ohne Auffälligkeit. Die Prüfung aus Schritt 7 ist am selben Tag noch einmal gelungen, Schritt 8
  ist fertig, und jede Zeile `vibemind-anmeldung` im Log ist erklärt.
- Log sichern (Schritt 6), auf `scharf` stellen, `sales-ui` neu erzeugen.
- **Prüfen:**
  1. `sperren-pruefen` meldet GRUEN, der Befehl mit `env` zeigt `scharf`.
  2. Mit „⌂ Start“ öffnet Sales wie in Schritt 7, auch bei den Personen aus Schritt 8.
  3. Mit einer anderen Marke kommt „Kein Sales für diese Marke“, **oder** der Reiter Sales fehlt ganz, wenn die Person in
     jener Marke den Bereich `sales` nicht hat. Beides ist richtig.
  4. Am Handy geht die eigene Anmeldung weiter.
- **Sperre prüfen**, nur wenn der Betreiber ein Test-Mitglied nennt. Es muss vorher an einer App mit
  `SALES_ANMELDUNG=an` angemeldet sein und Sales offen haben.
  1. In der Verwaltung sperren, in der Organisation, in deren Mitgliederliste die Person steht.
  2. Nach etwa 10 Sekunden in Sales eine andere Seite öffnen. Erwartung: die Seite **„Zugang gesperrt“**. Zügig
     ansehen, denn binnen etwa einer Minute bemerkt auch die App die Sperre und startet neu.
  3. Entsperren.

  Ändern taugt hier nicht als Probe: Ein Mitglied darf ohnehin nichts ändern und bekommt schon vorher „Nur Lesen“.
- **Rückweg:** Log sichern, Stufe `melden` oder `aus`, `sales-ui` neu erzeugen, `sperren-pruefen`.

### Ganzer Rückweg

App-Schalter weg **oder** Stufe `aus`: Jedes von beiden genügt allein, nach dem Neustart der App oder dem Neuerzeugen von
`sales-ui`. Spalte und Verknüpfungen dürfen stehen bleiben. Soll die Spalte weg: erst Stufe `aus`, dann der Befehl aus
Schritt 3, Rückweg c. Er endet mit `COMMIT`, die Verknüpfungen sind danach verloren. Den Code zurückzunehmen ist dafür
nicht nötig und reicht so weit wie Schritt 4. Wenn doch, dann erst nach der Spalte.

## Bekannte Grenzen

- **Sperre und übergeordnete Organisation:** Eine Sperre dort wirkt nur in Marken, in die die Person allein über sie
  kommt. Ist sie in der Marke auch direkt Mitglied, muss sie dort ebenfalls gesperrt werden.
- **Sperre und Handy:** Eine Sitzung über die eigene Anmeldung bemerkt eine Sperre in VibeMind nicht. Betroffen ist nur,
  wer ein Sales-Passwort hat. Sofort sperren: Handbuch, „Jemanden sofort sperren“. Neue Personen aus der App haben kein
  Passwort und damit keinen Weg am Handy.
- **Ansehen nach einer Sperre:** bis zu 5 Sekunden plus die Dauer einer Frage an den Zugangsdienst.
- **Zugangsdienst hängt oder ist aus:** Eine Änderung wartet bis etwa 6 Sekunden und wird dann abgelehnt, Ansehen geht
  mit der letzten Antwort weiter. In `melden` kann auch eine Anfrage mit eigener Sitzung so lange warten, wenn sie aus
  der App kommt.
- **Log:** Je Art höchstens eine Zeile in der Minute. Ein Datenbankfehler wie die fehlende Spalte (`42703`) kann bis zu
  60 Sekunden hinter einem anderen verborgen bleiben. Die eigene Anmeldung schreibt weiter den Benutzernamen ins Log.
  Bekommt eine automatisch angelegte Zeile ein Passwort, ist das eine Mail-Adresse.
- **Neue Fenster:** Dokumente und Bilder öffnen im Reiter selbst. Andere Seiten von Sales, die ein neues Fenster öffnen,
  gehen in den Browser und verlangen dort die eigene Anmeldung.
- **Google-Kalender verbinden:** Google öffnet sich im Browser statt im Reiter. Die Rückkehr verlangt dort die eigene
  Sales-Anmeldung.
- **Zweiter Laden:** braucht eine eigene Adresse, der Reiter zeigt nur den einen eingestellten.
  `deploy/laden-anlegen.sh` schreibt die drei Einstellungen nicht in neue Läden, dort gilt `aus`.

## Was geprüft ist und was nicht

- **Voller Testlauf von Sales** (27.12.2026, Windows, Wegwerf-Datenbank): Stand `2ae41e3` 9567 bestanden, 148
  fehlgeschlagen, 10 abgebrochen. Der Stand davor (`01de32b`) hat dieselben Fehlschläge und einen Abbruch mehr. Neu ist
  keiner. Rund 100 davon kommen von der fehlenden Erweiterung `vector`. Spätere Änderungen an Sales betreffen nur
  Einstellungen, Handbuch und Tests, die einzeln liefen.
- **Geprüft:** Welche Felder Sales vom Zugangsdienst liest, hält `spaces/zugang/tests/test_vertrag_sales.py` fest,
  auch mit dem Leser, den Sales wirklich benutzt (`einlass.py`). Der Weg über echtes HTTP mit Öffnen, Ändern und Sperren
  steht im Sales-Repo in `sales-mcp/tests/test_vibemind_durchstich.py`, gegen einen nachgestellten Zugangsdienst.
- **Datenbank-Tests** liefen auf einem Wegwerf-PostgreSQL 16 ohne Docker und ohne die Erweiterung `vector`. Der Test im
  Durchstich, der einen echten Entwurf freigibt und danach sperrt, ist dort gelaufen und bestanden.
- **Nicht geprüft:** der echte Stand der Sales-Datenbank (darum Schritt 2), das echte Fenster der App mit dem Reiter
  Sales (darum Schritt 7 und 8), der Weg vom Container zum echten Zugangsdienst (darum Schritt 4) und ob die Adresse des
  Reiters https ist (darum Schritt 1).

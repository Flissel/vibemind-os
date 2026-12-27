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
Zugangsdienstes), `<kurzname>` (Marke, für die dieser Laden läuft), `<laden-schema>`.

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

**`deploy/update.sh` und der Dienst `sales-update` nie nebenbei starten.** Beide spielen alles ein, was auf dem Zweig
des Betriebs liegt, und ziehen am Ende auch **Marketing** nach, samt Neustart der Marketing-API. Vorher ansehen, was
seit dem laufenden Stand dazugekommen ist, in Sales und in Marketing, und beides im Ja des Betreibers nennen. Soll nur
Sales hinaus: `update.sh` von Hand mit `MARKETING_OS=<Ordner, den es nicht gibt>` aufrufen, dann überspringt es
Marketing. Beim Start über `sales-update` geht das nicht.

Vor Schritt 2 im `WORKBOARD.md` und in der maschinenweiten Koordination claimen (Datenbank, Sales, App am PC).

## Vorher zu entscheiden, bevor außer dem Betreiber jemand hineinkommt

- **Jedes zugelassene Mitglied sieht den ganzen Laden.** Die Rolle `lesen` zeigt alle Kontakte, Entwürfe und Chats,
  nur keine fremden Postfächer. Ist das für alle recht, die in der Marke den Bereich `sales` haben? Wenn nicht, ihnen
  den Bereich vorher nehmen.
- **Wer ist Admin der Marke?** Jeder Admin darf in Sales freigeben, also auch Nachrichten nach außen.

## Schritte

Die Reihenfolge ist Pflicht.

**Abweichung vom Plan:** Dort steht das Verknüpfen vor dem Ausrollen. Das geht nicht, denn `benutzer_verbinden.py`
liegt erst mit dem neuen Stand im Container. Darum wird erst mit Stufe `aus` ausgerollt, dann verknüpft, dann `melden`
eingeschaltet. In `aus` liest Sales die neue Spalte nicht, es kann also keine automatische Zeile entstehen.

### Schritt 1: Voraussetzungen prüfen (liest nur)

- Die Adresse des Sales-Reiters (`SALES_UI_URL` der App) beginnt mit `https://`. Sonst gibt die App die Anmeldung nicht
  heraus; `http` geht nur zum eigenen Rechner. Ist sie nicht https: **anhalten**, das ist eine eigene Aufgabe.
- `<zugang-url>` ist ebenfalls https. `curl.exe -s -o NUL -w "%{http_code}" <zugang-url>/v1/organisationen` gibt `401`.
- `<kurzname>` besteht nur aus Kleinbuchstaben und Ziffern, **ohne Bindestrich**. Sonst lehnt Sales jede Anfrage aus
  der App ab.
- Die Marke hat in der Verwaltung den Bereich `sales`. Fehlt er der Organisation, kann ihn nur der Betreiber ergänzen,
  mit eigenem Ja und vor dem Einschalten.
- Der Betreiber ist Mitglied der Marke, oder der übergeordneten Organisation, wenn diese in der Marke mitarbeiten darf.
  Ihm selbst ist der Bereich `sales` nicht entzogen.
  Betreiber zu sein genügt allein nicht: Ohne Mitgliedschaft antwortet der Zugangsdienst mit 403.
- **Rückweg:** keiner nötig.

### Schritt 2: Probe an einer Kopie des echten Schemas

Eigenes Ja des Betreibers, vor jeder Änderung an der echten Datenbank. Der Bau hat die echte Sales-Datenbank nie
gesehen.

- Nur die Struktur von `<laden-schema>` ausleiten (`pg_dump --schema-only`, ohne Daten) und in eine Wegwerf-Datenbank
  einspielen, mit derselben Hauptversion von Postgres und denselben Erweiterungen. Nie in ein Schema der echten
  Datenbank.
- Dort `db/zugang-konto.sql` zweimal, dann `db/zugang-konto-zurueck.sql`, dann noch einmal `db/zugang-konto.sql`.
- **Prüfen:** Alle vier Läufe enden ohne Fehler. `benutzer` hat die Spalte `zugang_konto` und den Index
  `benutzer_zugang_konto`. Die Rolle, mit der Sales arbeitet, hat `select`, `insert` und `update` auf `benutzer`.
- **Rückweg:** Wegwerf-Datenbank löschen.

### Schritt 3: Zusammenführen, sichern, Spalte anlegen

Drei Dinge, je ein eigenes Ja.

1. Die Zweige zusammenführen (`--no-ff`) und pushen: in Sales auf den Zweig, den der Betrieb verfolgt, dazu
   vibemind-os und die App. Ab jetzt nimmt jedes Sales-Update den neuen Stand mit. Mit Stufe `aus` ist das unschädlich.
2. Die Tabelle `benutzer` sichern, wie im Handbuch unter „Einschalten“ genannt. Die Datei enthält Passwort-Hashes: nur
   für den eigenen Benutzer lesbar ablegen, nie in ein Repo.
3. `db/zugang-konto.sql` auf `<laden-schema>` einspielen.

- **Prüfen:** Die Sicherung ist nicht leer und enthält `benutzer`. Spalte und Index sind da, die Zahl der Zeilen ist
  gleich. Die eigene Anmeldung von Sales geht weiter.
- **Rückweg:** Merge mit `git revert -m 1` zurücknehmen, nie Force-Push. Die Spalte darf stehen bleiben, der alte Stand
  beachtet sie nicht. `db/zugang-konto-zurueck.sql` nur bei Bedarf.

### Schritt 4: Sales mit Stufe `aus` ausrollen

- „Vorsicht beim Ausrollen von Sales“ oben lesen. In der `.env` des Ladens `VIBEMIND_ZUGANG_URL=<zugang-url>`,
  `VIBEMIND_ZUGANG_ORGANISATION=<kurzname>` und `VIBEMIND_ZUGANG_STUFE_SALES=aus` eintragen, dann ausrollen. Ein
  Tippfehler in der Stufe gilt als `scharf`.
- **Prüfen:** `docker exec sales-ui printenv VIBEMIND_ZUGANG_STUFE_SALES` zeigt `aus`. Anmelden, `/freigaben` ansehen
  und Abmelden gehen wie vorher.
- **Prüfen, ob der Container den Zugangsdienst erreicht** (fragt mit einem erfundenen Wert):

  ```bash
  docker exec sales-ui python -c "from spaces.zugang.einlass import http_holen; print(http_holen('<zugang-url>', '<kurzname>', 'probe')[0])"
  ```

  Erwartung: `401`. Ein Fehler heißt, dass Name, Weg oder Zertifikat aus dem Container heraus nicht passen. Dann
  **anhalten**: In `scharf` käme niemand über die App hinein.
- **Rückweg:** den Merge zurücknehmen (Schritt 3) und Sales noch einmal ausrollen, mit derselben Vorsicht.

### Schritt 5: Die Zeile des Betreibers verknüpfen

- Im Handbuch „Verknüpfen und lösen“. Die Konto-Kennung steht in der Mitgliederliste der Marke. Ist der Betreiber nur
  Mitglied der übergeordneten Organisation, fehlt er dort; dann steht sie in **deren** Liste. Die Kennung nicht in
  Chat, Log oder Repo schreiben.
- **Prüfen:** Das Skript meldet `OK: …` und nennt die Zeile nicht abgeschaltet.
- Vergessen? Dann legt Sales beim ersten Öffnen über die App eine leere Zeile an, ohne Post und privaten Kalender.
  Späteres Verknüpfen repariert das.
- **Rückweg:** `benutzer_verbinden.py --loesen <name>`, aber nur in Stufe `aus`.

### Schritt 6: Stufe `melden`

- In der `.env` auf `melden` stellen und `sales-ui` neu erzeugen (Handbuch, „Einschalten“; ein `restart` genügt nicht).
- **Prüfen:** `printenv` wie in Schritt 4 zeigt `melden`. Die eigene Anmeldung geht wie vorher. Mehr ist noch nicht zu
  sehen, weil die App noch nichts sendet.
- **Rückweg:** Stufe `aus`, `sales-ui` neu erzeugen.

### Schritt 7: App mit `SALES_ANMELDUNG=an`, gemeinsam ansehen

- Die App muss auf einem Stand laufen, der den Zweig der App enthält. Ein älterer kennt den Schalter nicht und sendet
  nichts. Die Anmeldung der App selbst muss eingeschaltet sein.
- `SALES_ANMELDUNG=an` dort eintragen, wo auch `SALES_UI_URL` steht, die App neu starten und die Marke `<kurzname>`
  wählen.
- **Prüfen, in dieser Reihenfolge:**
  1. Im Reiter Sales „Abmelden“ drücken. Sonst gewinnt in `melden` die eigene Sitzung, und man prüft nur den alten Weg.
  2. Den Reiter neu öffnen. **Erfolg:** Sales öffnet ohne Anmeldeseite und ohne den Knopf „Abmelden“, und der Betreiber
     sieht sein eigenes Postfach. Fehlt das Postfach, ist die falsche Zeile verknüpft (Schritt 5).
  3. Erst danach das Log lesen (Handbuch, „Einschalten“). Im Log der App steht „Sales: Anmeldung wird mitgegeben“.
- **Ein leeres Sales-Log beweist nichts.** Eine gelungene Anmeldung über die App wird nicht vermerkt, und in `melden`
  kommt eine eigene Sitzung vor der Datenbank dran. Es zählt nur, was in Punkt 2 zu sehen ist.
- **Rückweg:** Schalter entfernen, App neu starten. Das wirkt allein, auch wenn Sales auf `melden` oder `scharf` steht.

### Schritt 8: Stufe `scharf`

- Erst nach einigen Tagen ohne Auffälligkeit. Punkt 1 und 2 aus Schritt 7 am selben Tag noch einmal, und jede Zeile
  `vibemind-anmeldung` im Log ist erklärt. Die Entscheidungen oben sind getroffen.
- Auf `scharf` stellen und `sales-ui` neu erzeugen.
- **Prüfen:** Der Reiter öffnet wie in Schritt 7. Mit einer anderen Marke kommt „Kein Sales für diese Marke“. Am Handy
  geht die eigene Anmeldung weiter. Wenn der Betreiber ein Test-Mitglied nennt: in der Verwaltung sperren, eine Änderung
  wird sofort abgelehnt, das Ansehen nach wenigen Sekunden. Danach entsperren.
- **Rückweg:** Stufe `melden` oder `aus`, `sales-ui` neu erzeugen.

### Ganzer Rückweg

App-Schalter weg **oder** Stufe `aus`: Jedes von beiden genügt allein, nach dem Neustart der App oder dem Neuerzeugen von
`sales-ui`. Spalte und Verknüpfungen dürfen stehen bleiben. Soll die Spalte weg: erst Stufe `aus`, dann
`db/zugang-konto-zurueck.sql`. Die Verknüpfungen sind danach verloren.

## Bekannte Grenzen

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
- **Google-Kalender verbinden:** Google öffnet sich im Browser statt im Reiter. Die Rückkehr verlangt dort die eigene
  Sales-Anmeldung.
- **Zweiter Laden:** braucht eine eigene Adresse, der Reiter zeigt nur den einen eingestellten.
  `deploy/laden-anlegen.sh` schreibt die drei Einstellungen nicht in neue Läden, dort gilt `aus`.

## Was geprüft ist und was nicht

<!-- ZAHLEN: voller Lauf -->

- **Geprüft:** Welche Felder Sales vom Zugangsdienst liest, hält `spaces/zugang/tests/test_vertrag_sales.py` fest. Der
  Weg über echtes HTTP mit Öffnen, Ändern und Sperren steht im Sales-Repo in
  `sales-mcp/tests/test_vibemind_durchstich.py`, gegen einen nachgestellten Zugangsdienst.
- **Datenbank-Tests** liefen auf einem Wegwerf-PostgreSQL 16 ohne Docker und ohne die Erweiterung `vector`. Der Test im
  Durchstich, der einen echten Entwurf freigibt, war beim Schreiben dieser Liste noch nicht gelaufen.
- **Nicht geprüft:** der echte Stand der Sales-Datenbank (darum Schritt 2), das echte Fenster der App mit dem Reiter
  Sales (darum Schritt 7), der Weg vom Container zum echten Zugangsdienst (darum Schritt 4) und ob die Adresse des
  Reiters https ist (darum Schritt 1).

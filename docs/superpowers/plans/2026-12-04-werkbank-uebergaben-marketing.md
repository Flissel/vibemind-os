# Plan: Übergaben aus Rowboat im Marketing-Reiter sehen, in Sales freigeben

Stand 04.12.2026. Dies ist nur ein Plan, es gibt noch keinen Code. Gebaut wird erst nach dem Ja des Betreibers.

## Auftrag und Richtung

Der Betreiber fragte, warum das Marketing heute an anderer Stelle herauskommt und nicht im Marketing-Reiter. Er will, dass die Freigabe in Sales landet. Daraus folgen fünf Ziele:

1. Der Reiter „Lange Videos“ im Marketing-Reiter (`spaces/marketing/api/oberflaeche/werkbank.py`) zeigt die offenen Übergaben aus Rowboat.
2. Das „Ja, übergeben“ bleibt in Sales und steht zusätzlich bei den **Freigaben**. Dort ist der Betreiber angemeldet. Es gelten Anmeldung, CSRF und gleiche Herkunft wie heute.
3. Der Marketing-Reiter bekommt **nie** einen Knopf, der bestätigt oder verwirft.
4. Die Sales-Seitenleiste verlinkt die Stelle, an der die Übergaben warten.
5. Ob „neuen Video-Auftrag anlegen“ in den Marketing-Reiter gehört, wird entschieden und begründet (Abschnitt 7).

## 1. Bestand (gelesen in sales-claw `0d2e0f1` und vibemind-os `origin/master` `ccb822a4`)

**Tabelle.** `video_uebergabe` liegt im Schema jedes Ladens (`spaces/sales-claw/db/video-uebergabe.sql`).
- Spalten: `id`, `konzept` (jsonb), `konzept_sha`, `status`, `fehler`, `auftrag_id`, `erstellt_am`, `entschieden_am`, `entschieden_von`.
- Status: `offen`, `wird_uebergeben`, `bestaetigt`, `verworfen` oder `abgelaufen`. Nach 24 h verfällt eine Übergabe. Es sind höchstens 5 gleichzeitig offen.
- Rechte: Nur `sales_app` darf lesen, anlegen und ändern.

**Anlegen.** Rowboat ruft `POST /api/auftraege/video` auf. Das legt mit `video_uebergabe.anlegen` nur eine Zeile an. Einen Auftrag gibt es danach noch nicht.

**Entscheiden.** Das geschieht heute nur auf der Sales-Seite `/marketing/werkbank` im Abschnitt `#uebergaben` (`sales-mcp/ui_werkbank.py`).
- Die Karte zeigt Vorgang, Alter, Thema, Minuten, Stufen und Szenen, Zielgruppe, Hook, Kernaussage und Abschluss. Unsichtbare Zeichen erscheinen als Platzhalter, alles ist maskiert.
- Die Knöpfe sind „Ja, übergeben“ und „Nein“.
- `uebergabe_kopf` prüft der Reihe nach: echte Anmeldung (Sitzungsgeheimnis und Sitzung), gleiche Herkunft (`Sec-Fetch-Site`/`Origin`), CSRF-Marke, Schreibrecht und eigene Firma.
- Erst `video_uebergabe.bestaetigen` legt in einer einzigen Transaktion den Auftrag mit `auftrag.sales_anlegen` an.

**Seitenleiste Sales.** Die Gruppe „Marketing“ in `_GRUPPEN` (`sales-mcp/ui.py`) enthält Newsletter, Entwürfe, Vorlagen, Plan, Reels, Podcast und Marke.
- Die Werkbank fehlt dort. `_DETAIL_ZU_LISTE` sortiert `/marketing/werkbank` unter „Reels“ ein.
- `/marketing` steht in `_ADMIN_BASIS_PFADE`. Gruppe und Werkbank sieht und betritt also nur die Rolle `freigeben` in den Basis-Schemata.
- Weil `darf_entscheiden()` dieselbe Prüfung nutzt, kann in jedem anderen Laden niemand über eine Übergabe entscheiden. Das ist offene Frage F1.

**Marketing-Reiter.** `werkbank.py` zeigt die langen Videos der gewählten Firma aus dem Auftragsbuch. Im Docstring steht ausdrücklich, dass die Übergaben und der Handy-Sprung `/v/{kennung}` vorerst in Sales bleiben. Der Reiter weist sich nur mit dem App-Schlüssel `MARKETING_UI_KEY` aus. Das ist **kein Nachweis für einen Menschen**.

**Vorbild für den Weg zwischen den Spaces.** Das ist `spaces/marketing/db/043_marketing_versandauftraege.sql`: eine Tabelle in einem Schema, SECURITY-DEFINER-Funktionen für die Rolle des anderen Space und sonst kein Recht. Die Lead-Brücke F2/F3 läuft genauso.

## 2. Datenweg: Wie liest Marketing die Übergaben?

| Weg | Was es heißt | Urteil |
|---|---|---|
| A. Lesefunktion in Sales | Eine SECURITY-DEFINER-Funktion im Schema des Ladens liefert nur Anzeigefelder. Die Rolle `marketing` darf sie ausführen und hat sonst kein Recht. | **Empfohlen.** Nur eine Quelle der Wahrheit, keine Kopie, gleiches Muster wie 043. |
| B. Sales spiegelt in `marketing.*` | Sales schreibt beim Anlegen und Entscheiden eine Kurzzeile in eine Marketing-Tabelle. | Zwei Wahrheiten. Die Kopie wird bei Ablauf oder Absturz alt und braucht eigenes Aufräumen. |
| C. HTTP-Lese-API von Sales | Die Marketing-API ruft eine Sales-Adresse mit Maschinen-Schlüssel auf. | Neues Geheimnis, eine Adresse pro Laden und ein neues Netzziel von der VM. Zu viel für eine Anzeige. |
| D. Nur ein Link | Marketing zeigt ohne Daten „Übergaben warten in Sales“. | Erfüllt Ziel 1 nicht, bleibt aber Rückfall, wenn A nicht eingerichtet ist. |

**So soll Weg A aussehen.** Die bestehende Datei `db/video-uebergabe.sql` wird erweitert, keine neue Datei daneben angelegt. Sie läuft weiter pro Schema, idempotent und als `supabase_admin`.

```sql
create or replace function :"schema".video_uebergaben_fuer_marketing(p_firma text)
returns table (id uuid, erstellt_am timestamptz, alter_s int, thema text, minuten text,
               stufen int, szenen int, zielgruppe text, hook text, kernaussage text,
               abschluss text, fehler text, schon_uebergeben boolean)
language sql stable security definer
set search_path = pg_catalog, pg_temp
as $$ ... where status = 'offen' and erstellt_am > now() - interval '24 hours'
          and konzept->>'firma' = p_firma order by erstellt_am limit 5 $$;
revoke all on function ... from public;
grant execute on function ... to marketing;
```

**Regeln für die Funktion:**
- Sie liest nur (`stable`, kein `update`). Abgelaufenes filtert sie über die Zeit. Den Status `abgelaufen` setzt wie bisher nur `anlegen`.
- Sie gibt keine Felder heraus, die ein Mensch nicht sehen muss: kein `konzept_sha`, kein `pfad`, kein `entschieden_von` und kein vollständiges `konzept`. Die Felder sind auf je 300 Zeichen gekürzt, die volle Fassung gibt es in Sales.
- Kundendaten stehen in diesem Konzept nicht. Es ist Marketing-Inhalt aus Rowboat. Kontakte und Leads berührt die Funktion nicht.
- Der Filter läuft auf die Firma des Konzepts (`konzept->>'firma'`). Marketing sieht nur Übergaben der gewählten Firma.

**Welche Laden-Schemata fragt Marketing?** Das steht in der Umgebungsvariable `MARKETING_UEBERGABE_SCHEMATA` der Marketing-API. Vorgabe ist nur das Basis-Schema. Der Wert gehört in die `.env` auf der VM und nie ins Repo.
- Das Schema-Muster wird in Python geprüft (`^[a-z_][a-z0-9_]{0,40}$`). Im SQL steht der Name mit `psycopg.sql.Identifier`.
- Fehlt die Funktion in einem Schema, zeigt der Reiter eine sichtbare Zeile („Übergaben sind in diesem Laden noch nicht eingerichtet“) und schweigt nicht.

**Link nach Sales.** Er kommt aus `MARKETING_SALES_URL` (ebenfalls `.env`). Ziel ist `/freigaben#uebergaben` bzw. `#u-<8 Hex>`. Ohne gesetzte Adresse gibt es nur den Satz „Entscheiden in Sales unter Freigaben“ ohne Link.

## 3. Sicherheit

1. **Kein Bestätigen in Marketing.** Der Marketing-Router bekommt keinen POST-Weg, kein Formular und keinen Knopf für Übergaben. Ein Test geht alle Routen des Routers durch und schlägt bei einer neuen Route mit „uebergabe“ fehl. Ein zweiter Test prüft, dass die Seite kein `<form>` enthält, dessen `action` auf `uebergabe` zeigt. Begründung: Der App-Schlüssel beweist keinen Menschen, und ein Agent mit diesem Schlüssel darf nichts freigeben.
2. **Rechte in der Datenbank.** Die Rolle `marketing` bekommt nur `EXECUTE` auf die eine Funktion, kein `SELECT` auf die Tabelle und kein `UPDATE`. Ein Verify-Skript prüft beides sowie `security definer` und das feste `search_path`.
3. **Darstellung.** Alles wird maskiert. Unsichtbare und bidirektionale Steuerzeichen erscheinen als Platzhalter, wie in Sales mit `sichtbar_machen`. Ein Konzept kann sonst in Marketing anders aussehen als in Sales.
4. **Freigaben-Abschnitt in Sales.** Er nutzt dieselben Routen `/aktion/werkbank-uebergabe-{ja,nein}` und dieselbe Prüfkette `uebergabe_kopf`. Neu ist nur das Rücksprungziel: ein Feld `zurueck` mit erlaubten Werten (`werkbank` oder `freigaben`), sonst die Werkbank. Eine frei wählbare Adresse gibt es nicht.
5. **Logs.** Wie heute stehen dort nur die Kennung (8 Zeichen), Typnamen und Zahlen, nie Konzepttext.
6. **Öffentliches Repo.** Keine Adressen, Rechnernamen, Laden- oder Kundennamen. Werte stehen nur in der `.env`, in Tests nur erfundene Firmen.

## 4. Dateien

**sales-claw (eigener Zweig, danach Pin in vibemind-os):**
- `db/video-uebergabe.sql`: Funktion `video_uebergaben_fuer_marketing`, Rechte für `marketing`, `revoke` von `public`.
- `db/verify-video-uebergabe.sql` (neu, falls es keins gibt; sonst das vorhandene erweitern): Rechte und Eigenschaften der Funktion.
- `sales-mcp/ui.py`:
  - In `_GRUPPEN` kommt `("/marketing/werkbank", "Lange Videos")` in die Gruppe Marketing.
  - Der Eintrag `"/marketing/werkbank": "/marketing/reels"` in `_DETAIL_ZU_LISTE` entfällt.
  - `_freigaben_zusatz()` zählt die offenen Übergaben mit (nur wenn `darf_entscheiden`). Dann zeigen Seitenleiste, Freigaben und Heute dieselbe Zahl.
- `sales-mcp/ui_werkbank.py`:
  - `uebergaben_html` wird für eine zweite Stelle aufrufbar (Parameter `ziel`).
  - `uebergabe_karte` bekommt das versteckte Feld `zurueck`, `zurueck()` beachtet es.
- Die Datei der Freigaben-Seite (das Modul, das `/freigaben` baut, z. B. `ui_freigaben*.py`/`ui.py`) bekommt den Abschnitt „Video-Übergaben aus Rowboat“ mit Anker `#uebergaben`, ganz oben, wenn etwas offen ist.
- Tests: `tests/test_ui_werkbank*.py` und die Freigaben- und Menü-Tests werden erweitert, keine neuen Dateien daneben.

**vibemind-os:**
- `spaces/marketing/api/oberflaeche/daten.py`: neu ist `uebergaben(mandant) -> list[dict]`. Sie ruft die Funktion für jedes Schema aus `MARKETING_UEBERGABE_SCHEMATA` auf, fasst die Ergebnisse zusammen und meldet eine Ausnahme pro Schema als sichtbaren Zustand.
- `spaces/marketing/api/oberflaeche/werkbank.py`:
  - Oben in der Liste steht der Abschnitt „Warten in Sales auf dein Ja“ mit Zähler, Karten (nur lesend) und dem Link nach Sales.
  - Docstring und Texte auf Deutsch und Englisch werden angepasst.
- `spaces/marketing/api/oberflaeche/huelle.py`: optional ein Zähler am Menüpunkt „Lange Videos“, falls der Betreiber das will (F4).
- `spaces/marketing/tests/test_oberflaeche_werkbank.py`: Tests wie in Abschnitt 5.
- Pin von `spaces/sales-claw` auf den neuen Stand, wenn der sales-claw-Zweig gemergt ist.

## 5. Tests (jede Datei einzeln, nur bei mindestens 2,5 GB freiem RAM)

**Datenbank** (gegen `sales_test`; das Skript bricht ab, wenn eine Bedingung nicht stimmt):
- Die Funktion existiert, ist `security definer` und hat ein festes `search_path`.
- `marketing` hat `EXECUTE`, aber kein `SELECT` oder `UPDATE` auf `video_uebergabe`. `public` hat kein `EXECUTE`.
- Ergebnis: nur `offen` und jünger als 24 h, nur die abgefragte Firma, höchstens 5 Zeilen. Danach ist keine Zeile verändert (vorher und nachher vergleichen).

**Sales:**
- Die Seitenleiste hat „Lange Videos“ unter Marketing.
- `/marketing/werkbank` ist nicht mehr unter „Reels“ aktiv markiert.
- `/freigaben` zeigt den Abschnitt nur bei offenen Übergaben und Knöpfe nur bei `anmeldung_aktiv` und `darf_entscheiden`.
- Ein Ja von `/freigaben` springt nach `/freigaben#uebergaben` zurück. Ein fremder `zurueck`-Wert führt zur Werkbank.
- Die bestehenden Tests der Prüfkette (ohne Anmeldung, fremde Herkunft, falsche CSRF-Marke, ohne Recht) laufen unverändert.
- Fehlt die Tabelle, steht eine sichtbare Zeile auf `/freigaben`. Der Menü-Zähler fehlt dann, die Seite bleibt.

**Marketing:**
- Mit zwei erfundenen Übergaben zeigt die Liste Zähler, Thema, Minuten, Stufen und Szenen sowie den Link mit Anker.
- Kein `<form>` zeigt auf „uebergabe“. Der Router hat keine POST-Route mit „uebergabe“.
- Nur die gewählte Firma ist zu sehen: Bei einem Firmenwechsel wird mit der anderen Firma abgefragt.
- Ohne `MARKETING_SALES_URL` gibt es den Satz ohne Link. Mit fehlender Funktion gibt es die Zeile „nicht eingerichtet“, und die Seite antwortet 200.
- Steuerzeichen im Thema erscheinen als Platzhalter, HTML ist maskiert, die englischen Texte stimmen.
- Die CSP bleibt unverändert, es kommt kein neues Skript dazu.

## 6. Reihenfolge und Ausrollen

1. **sales-claw-Zweig:** SQL, Verify-Skript, Freigaben-Abschnitt, Seitenleiste, Tests. Ein PR, nicht selbst mergen.
2. **vibemind-os-Zweig:** `daten.uebergaben`, Werkbank-Abschnitt, Tests. Ein PR, gegen erfundene Daten testbar, ohne dass Schritt 1 ausgerollt ist.
3. **Datenbank:** Das erweiterte `video-uebergabe.sql` läuft je Schema, zuerst `sales_test`, dann die echten Schemata. Danach das Verify-Skript. Dafür nötig: das Ja des Betreibers und ein Claim in `00_Meta/002_Koordination_Live.md`, der sofort committet wird.
4. **Sales-UI:** Nach dem Merge den Pin in vibemind-os setzen und die Sales-Container mit dem vorhandenen Deploy-Skript neu bauen. Dafür nötig: das Ja des Betreibers und ein Claim. Der Neustart betrifft laufende Anmeldungen.
5. **Marketing-API:** `MARKETING_UEBERGABE_SCHEMATA` und `MARKETING_SALES_URL` in die `.env` auf der VM, nur Namen in Notizen. Danach `marketing-aktualisieren.sh`. Dafür nötig: das Ja des Betreibers und ein Claim.
6. **Durchgang mit dem Betreiber:** Eine Übergabe aus Rowboat anlegen. In Marketing sehen, ohne Knopf. In Sales unter Freigaben „Nein“ wählen, damit kein Auftrag und keine Kosten entstehen. Dann ist sie in Marketing weg.

Die Schritte 1 und 2 laufen parallel. 3 kommt vor 5, sonst zeigt Marketing „nicht eingerichtet“. Das ist harmlos, aber unnötig.

## 7. Gehört „neuen Video-Auftrag anlegen“ in den Marketing-Reiter?

**Empfehlung: nein, nicht als Auftrag.** Höchstens später als „Konzept zur Übergabe vorbereiten“.

- Ein langes Video ist der teuerste Auftrag (viele Szenen und Clips). Das „Ja, übergeben“ ist genau das Tor, an dem ein angemeldeter Mensch die Kosten freigibt. Ein Auftragsknopf in Marketing würde dieses Tor mit dem App-Schlüssel umgehen. Das ist dieselbe Lücke wie bei einem Bestätigen-Knopf.
- sales-claw ist der einzige **Versandweg** (043). Bestellen ist kein Versand: Reels und Folgen bestellt Marketing schon heute hinter dem Kosten-Schalter `MARKETING_BESTELLEN`. Für ein langes Video wäre der Schalter aber das falsche Tor, denn er beweist ebenfalls keinen Menschen.
- **Vertretbare spätere Stufe:** Marketing legt nur eine Zeile in `video_uebergabe` an, so wie Rowboat. Das ginge über eine zweite SECURITY-DEFINER-Funktion mit denselben Grenzen wie `anlegen` (Doppelprüfung, höchstens 5 offen, Verfall nach 24 h). Der Auftrag entstünde weiter erst durch das Ja in Sales. Das wäre ein eigener Plan, falls der Betreiber es will (F5).

## 8. Risiken

- **Rolle und Basis-Laden (F1):** Solange `/marketing` in `_ADMIN_BASIS_PFADE` steht, kann in anderen Läden niemand entscheiden. Der Freigaben-Abschnitt würde dort Karten ohne Knöpfe zeigen. Entweder bewusst so lassen, mit einem Hinweissatz, oder für `/marketing/werkbank` eine eigene Regel schaffen.
- **Firma im Konzept fehlt:** Konzepte ohne `firma` sieht Marketing nicht, Sales schon. Marketing zeigt deshalb zusätzlich „N weitere ohne Firmenangabe warten in Sales“. Das ist eine Zählung ohne Inhalt und kommt aus einem zweiten Rückgabewert der Funktion.
- **Mehrere Läden mit derselben Firma:** Dieselbe Übergabe erscheint nie doppelt, weil jede Zeile in genau einem Schema liegt. Die Karte nennt aber nicht, in welchem Laden entschieden wird. Bei mehr als einem Schema braucht es einen Link pro Laden (F3).
- **Link aus der App:** Ob ein Link aus dem Marketing-Reiter (Electron, Marketing-API über VM-Adresse) Sales im Browser öffnet oder im App-Fenster hängen bleibt, ist ungeprüft. Im Durchgang (Schritt 6) testen; sonst `target="_blank"` mit `rel="noopener noreferrer"`.
- **Zahlen in Seitenleiste und Heute:** Die Übergaben in `_freigaben_zusatz` aufzunehmen ändert die Heute-Summe. Das ist gewollt (R10-Regel prüfen), muss aber in den Menü-Tests nachgezogen werden.
- **Zwei Stellen in Sales:** Werkbank und Freigaben zeigen dieselben Karten. Beide nutzen eine einzige Funktion (`uebergaben_html`), also gibt es keine zweite Kopie des Markups.

## 9. Offene Fragen an den Betreiber

- **F1:** Sollen auch andere Läden (nicht nur der Basis-Laden) über Übergaben entscheiden dürfen, oder bleibt das bei dir im Basis-Laden?
- **F2:** Sollen die Übergaben in Sales zusätzlich zur Werkbank unter **Freigaben** stehen (Empfehlung), oder nur in der Werkbank mit einem neuen Menüpunkt „Lange Videos“?
- **F3:** Aus welchen Läden soll Marketing lesen: nur aus deinem oder aus allen? Davon hängt `MARKETING_UEBERGABE_SCHEMATA` ab.
- **F4:** Soll „Lange Videos“ im Marketing-Reiter eine Zahl am Menüpunkt tragen, wenn Übergaben warten?
- **F5:** Willst du später „Konzept zur Übergabe vorbereiten“ im Marketing-Reiter (nur vorbereiten, das Ja bleibt in Sales), oder bleibt Rowboat der einzige Eingang?
- **F6:** Soll der Sprung in der Rowboat-Nachricht künftig auf `/freigaben#uebergaben` in Sales zeigen statt auf die Werkbank-Seite?

## Entscheidungen 04.12.

Der Betreiber hat am 04.12.2026 mit „Alle Empfehlungen“ geantwortet. Die Antwort kam über die Koordinations-Session.

- **F1:** Entschieden wird nur im Basis-Laden. `/marketing` bleibt in `_ADMIN_BASIS_PFADE`. In anderen Läden zeigt der Abschnitt einen Hinweissatz statt der Knöpfe. Dafür ist in Sales ein Test nötig: anderer Laden, Karte ohne Formular, mit Hinweissatz.
- **F2:** Die Übergaben stehen in Sales zusätzlich unter **Freigaben** (`/freigaben#uebergaben`), neben der Werkbank.
- **F3:** Marketing liest nur aus dem Basis-Laden. `MARKETING_UEBERGABE_SCHEMATA` ist das Basis-Schema, auf der VM in der `.env` und nie im Repo. Die Liste bleibt trotzdem eine Liste, damit später ohne Code-Änderung erweitert werden kann.
- **F4:** Der Menüpunkt „Lange Videos“ im Marketing-Reiter trägt die Zahl der wartenden Übergaben der gewählten Firma. Dafür wird `huelle.py` erweitert. Die Zahl kommt aus derselben Abfrage wie der Abschnitt. Scheitert die Abfrage, fehlt nur die Zahl.
- **F5:** Im Marketing-Reiter wird vorerst nichts angelegt, auch kein „Konzept zur Übergabe vorbereiten“.
- **F6:** Der Link in der Rowboat-Nachricht zeigt auf `/freigaben#uebergaben` in Sales. Wer die Nachricht baut (Rowboat-Seite oder Sales-Antwort auf `POST /api/auftraege/video`), wird vor dem Bau geprüft. Die Datei kommt dann in Abschnitt 4.

**Noch nicht freigegeben:** Der Betreiber klärt gerade die Grundsatzfrage, ob jeder Bereich eine eigene Freigabe bekommt oder alles in Sales landet. Bis dahin wird nichts gebaut. Unabhängig davon braucht jeder der folgenden Schritte ein eigenes Ja des Betreibers und einen Claim: die DB-Funktion, der Sales-Neubau und die `.env` auf der VM.

## 10. Vor dem Bauen zu prüfen (Code, nicht der Betreiber)

- Mit welcher Datenbank-Rolle verbindet sich die Marketing-API? Die Grants in `spaces/marketing/db` gehen an `marketing`. Liegen Marketing- und Laden-Schemata in derselben Datenbank? Die Grants in 043 an `sales_app` sprechen dafür.
- Welches Modul baut `/freigaben`, und wo hängt dort der Abschnitt der eingereichten Newsletter (`ui_freigabe_newsletter`)? Der Übergaben-Abschnitt soll genauso eingehängt werden.
- Gibt es in sales-claw schon ein Verify-Skript für `video-uebergabe.sql`? Wenn ja, erweitern statt neu anlegen.

## Befunde beim Bau (04.12., Schritte 1 und 2)

- **Sales-Zweig:** Basis ist `feat/stufe-1-fundament`, nicht `main` (main traegt dort nur Doku). Der Pin im
  Hauptrepo steht weiterhin auf dem alten Stand; erst nach dem Merge in Sales nachziehen.
- **Seitenleiste in Sales:** Die Marketing-Gruppe ist seit Stufe D (01.12.) aus dem Sales-Menue entfernt. Sie wird
  nicht zurueckgeholt. Der Weg ist der Menuepunkt "Freigaben": seine Zahl zaehlt die offenen Uebergaben mit, der
  Unterreiter "Video-Übergaben" erscheint unter Freigaben, sobald eine offen ist (F2).
- **Rowboat-Link (F6):** Die Nachricht baut Rowboat aus dem Feld `link` der Sales-Antwort (`ui_auftraege_api.py`).
  Der Link zeigt jetzt auf `/freigaben?tab=marketing&art=uebergaben#uebergaben`.
- **Datenbankrolle der Marketing-API:** Sie liest per `docker exec psql` als Administrator, nicht als Rolle
  `marketing`. Das Recht auf die Funktion ist deshalb nur die zweite Linie. Die eigentliche Grenze steht im Code
  (`pult_uebergaben` ruft nur `<schema>.video_uebergaben_fuer_marketing(text)`, nie die Tabelle) und in Tests,
  die das SQL pruefen.
- **Schemata:** `MARKETING_UEBERGABE_SCHEMATA` (Komma-Liste, Vorgabe das Basis-Schema). Ungueltige Namen fallen
  weg. Fehlt die Funktion in einem Schema, zeigt die Werkbank "noch nicht eingerichtet" statt eines Fehlers.
- **Verweis nach Sales:** `MARKETING_SALES_URL` (nur http/https). Ohne sie steht ein Satz statt des Links.
- **Menuezahl (F4):** Jede Seite liest die Uebergaben einmal (Menue und Abschnitt teilen die Antwort). Ein Fehler
  kostet nur die Zahl. In den Tests ersetzt eine Attrappe in `conftest.py` diesen Lesezugriff.
- **Tests in Sales:** Die DB-Tests laufen nur in CI (pgvector). Die Funktion wurde in einem Wegwerf-Container
  geprueft: wiederholbar, filtert richtig, `security definer` mit festem `search_path`, nur `marketing` darf sie
  ausfuehren, die Tabelle bleibt fuer `marketing` gesperrt, Zeilen unveraendert.
- **Offen (Schritte 3 bis 5, je mit eigenem Ja und Claim):** SQL auf der Datenbank einspielen, Sales neu bauen,
  `MARKETING_SALES_URL` und gegebenenfalls `MARKETING_UEBERGABE_SCHEMATA` auf der VM setzen.

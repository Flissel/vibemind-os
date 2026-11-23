# Sales-Space: Prüfplan für die Abnahme

- **Stand:** 23.11.2026, Sitzung „Sales". **Nur Plan, nichts davon ist ausgeführt.**
- **Testkontakt:** genau einer, der Betreiber selbst. Name, Kennung, Adresse und Nummer stehen nicht in diesem
  Repo; die Kennung liegt in der Betriebsumgebung von sales-claw (`AUFTRAG_TEST_KONTAKT_ID`).
- **Kein Versand:** Kein Schritt löst eine Freigabe aus. Ein Schritt, der einen Entwurf anlegt, endet bei
  „Entwurf wartet". Danach verwirft der Betreiber den Entwurf in der Sales-Oberfläche.
- Bezug: `ABSICHTEN.md` und `ANZEIGE.md` in diesem Ordner, Lieferungen unter `spaces/auftragsbuch/lieferung/`.

## A. Was vor einer Freischaltung im Betrieb stehen muss

Jeder Punkt ist eine Bedingung. Fehlt einer, bleibt `auftrag.brain_arten` für Sales leer. Die Punkte stehen in
der Reihenfolge, in der sie erfüllt werden. Die Nummern (A1 …) bleiben, weil andere Stellen sich darauf beziehen.

**Was Felix braucht (eine Minute):** vier Entscheidungen, sonst nichts.

1. Den Testkontakt benennen (Schritt 9).
2. Ja zur vollen Testreihe auf dem Mini-PC, für genau einen Lauf (Schritt 10).
3. Ja zu Push, Migration, Abbild und Dienst (Schritt 12).
4. Je Zählart ein eigenes Ja zur Freischaltung (Schritt 15).

| Schritt | Nr. | Erfüllt, wenn … | Wer |
|---|---|---|---|
| 1 | A5 | … `test_gleichstand.py` gegen das eingebaute Verzeichnis grün ist und jedes Sales-Ereignis `brain-sales` als Rechteträger hat (Block 1). | Auftragsvertrag |
| 2 | A1 | … nur `brain-sales` den Server `auftragsbuch` sieht; ein anderer Agent hat in `/mcp` kein Auftragsbuch-Werkzeug (Block 3). | Auftragsvertrag |
| 3 | A2 | … derselbe Satz über einen fremden Aufrufer mit „Nur aus einer Eingabe des Betreibers" abgelehnt wird (Block 2). | Auftragsvertrag |
| 4 | A6 | … die Tests von Block 4 und Block 6 grün sind. | Auftragsvertrag |
| 5 | A3 | … Standzeile und Protokoll für Auftragsbuch-Ziele nur Nummer, Art, Stand und Zahlen zeigen, auch die Zahlenfelder der Zählarten und den festen Fehlergrund (Block 5, gemeldet). | Auftragsvertrag |
| 6 | A4 | … das Gehirn die Sätze aus `SAETZE.md` erkennt (alle Testsätze dort) und die Antwortsätze aus `antwortsaetze-faelle.json` wörtlich trifft; kein Satz enthält einen Wert aus `titel`. | Koordination (Routing) |
| 7 | A8 | … der Abholer mit Schema `sales` und demselben Laden wie das Gehirn startet (`LADEN_PRAEFIX` = `AUFTRAGSBUCH_LADEN`) und seine Startzeile die Prüfsummen des Vertrags nennt. | Sales (Code), Koordination (Start) |
| 8 | A14 | … die Startzeile des Abholers denselben `POST_BESITZER` nennt wie sales-ui. | Koordination |
| 9 | A10 | … `AUFTRAG_TEST_KONTAKT_ID` auf den Kontakt zeigt, den Felix benannt hat, und `AUFTRAG_ARTEN_FREI` nur die freizuschaltenden Arten enthält. | Felix (benennt), Koordination (setzt) |
| 10 | A11 | … die volle Testreihe von sales-claw nach den Schritten unten grün ist. | Felix (Ja), Koordination (Lauf) |
| 11 | A13 | … `test_auftrag_zaehlen_wie_seite.py` in diesem Lauf bestanden hat und nicht übersprungen wurde. | Sales (prüft die Ausgabe) |
| 12 | A12 | … Felix im Chat Ja zu Push, Migration, Abbild und Dienst gesagt hat. | Felix |
| 13 | A7 | … `101_auftragsbuch_empfang.sql` nach einem Probelauf mit `ROLLBACK` eingespielt ist und nur `sales_app` die drei Hüllen ausführen darf. | Koordination |
| 14 | A9 | … `auftrag-bote` läuft und ein liegengebliebener Probe-Auftrag `abgelaufen` wird. | Koordination |
| 15 | – | … Felix je Zählart Ja gesagt hat und genau diese Art eine Zeile in `auftrag.brain_arten` hat. | Felix (Ja), Koordination (Zeile) |

### Schritte für die volle Testreihe auf dem Mini-PC (A11, nur nach Felix' ausdrücklichem Ja)

Die Reihe hat schon einmal echte Dienste getroffen: Mit der Betriebs-Env-Datei schrieb sie Testtermine in den
echten Kalender. Deshalb nie mit der Env-Datei des Betriebs.

1. Ja von Felix für genau diesen einen Lauf, mit Stand (Commit) und Ort.
2. Eigener Ordner auf dem Mini-PC mit dem zu prüfenden Stand; der laufende Checkout bleibt unberührt.
3. Eine eigene Env-Datei nur für den Lauf: Zugang zur Datenbank, `SALES_DB_SCHEMA=sales_test`, sonst nichts.
   Keine Zugangsdaten für Kalender, Mail, Messenger, Gateway oder Modelle. Vor dem Lauf nur die
   Variablen-NAMEN dieser Datei ansehen und mit dieser Liste vergleichen.
4. Abbild aus dem Prüfstand bauen, unter eigenem Namen (nicht das Abbild des Betriebs).
5. Lauf: `docker run --rm --env-file <Prüf-Env> -e SALES_DB_SCHEMA=sales_test <Prüf-Abbild> python -m pytest -q`.
   Der Schema-Wächter bricht bei anderem Schema ab.
6. Ergebnis festhalten: Zahl bestanden, fehlgeschlagen, übersprungen; die neuen Dateien
   (`test_auftrag_*`) einzeln nennen. Übersprungene Vergleichstests zählen als nicht geprüft.
7. Danach: Prüf-Env-Datei löschen, Prüfabbild entfernen. Im echten Kalender und in den echten Postfächern darf
   kein neuer Eintrag sein; Felix sieht dort nach.

## B. Prüfplan, lesend

Reihenfolge einhalten. Jeder Schritt nennt Satz, erwarteten Stand im Auftragsbuch, Antwortsatz und Anzeige.

| Nr. | Getippter Satz | Erwartet im Auftragsbuch | Erwarteter Antwortsatz | App |
|---|---|---|---|---|
| B1 | „Prüf das Auftragsbuch." | `sales.auftrag_probe`, kein Auftrag an Sales | Stand der Probe | keine Seite |
| B2 | „Zeig den Kontakt `<Nachname des Testkontakts>`." | `kontakt_finden` → `fertig`, `anzahl` ≥ 1, Ergebnis ohne Adresse und Nummer | „1 Kontakt gefunden." | Seite des Kontakts |
| B3 | „Zeig den Kontakt Zzqx." | `fertig`, `anzahl` 0 | „Kein Kontakt gefunden." | Kontaktliste |
| B4 | „Was liegt in den Freigaben?" (erst nach Aufnahme der Art) | `freigaben_zaehlen` → `fertig` | „In den Freigaben warten N Entwürfe …" | Freigaben |
| B5 | „Welche Termine habe ich heute?" (erst nach Aufnahme) | `termine_heute` → `fertig` | „Heute stehen N Termine an …" | Kalender |
| B6 | „Wie viele ungelesene Nachrichten?" (erst nach Aufnahme) | `post_offen` → `fertig` | „N Chats sind unbeantwortet, M Mails sind offen." | Posteingang |

Bei jedem Schritt zusätzlich: Standzeile und Protokoll des Gehirns enthalten keinen Namen (A3). In der
Sales-Oberfläche hat sich nichts verändert (Freigaben-Zähler vorher und nachher gleich).

## C. Gegenproben, je einmal

| Nr. | Was | Erwartet |
|---|---|---|
| C1 | Abholer gestoppt, B2 tippen | Auftrag bleibt `offen`, nach 5 Minuten `abgelaufen`; App zeigt „fehlgeschlagen" |
| C2 | Art in `AUFTRAG_ARTEN_FREI` entfernt | `fehler` mit Grund „gesperrt", kein Lesen in `leads` |
| C3 | Satz über einen fremden Aufrufer statt getippt | Gehirn lehnt ab, es entsteht kein Auftrag (A2) |
| C4 | Anderer Agent ruft `sales_kontakt_finden` | Werkzeug unsichtbar (A1) |
| C5 | Eingabe mit einem Zeichen („Zeig den Kontakt X.") | `fehler` „Eingabe", oder das Gehirn legt gar nicht an |

## D. Verändernd, erst nach eigenem Ja

Erst wenn eine schreibende Art im Vertrag steht, gebaut und freigeschaltet ist:

| Nr. | Was | Erwartet |
|---|---|---|
| D1 | `AUFTRAG_TEST_KONTAKT_ID` leer, Entwurf an den Testkontakt verlangen | `fehler`, kein Entwurf |
| D2 | Kennung gesetzt, Entwurf an einen anderen Kontakt verlangen | `fehler`, kein Entwurf |
| D3 | Entwurf an den Testkontakt | `fertig`, genau ein Entwurf im Stand `pending`; Felix verwirft ihn in der Oberfläche |
| D4 | Nach D3 eine Minute warten | Entwurf weiter `pending`, kein Versand, keine Zeile `sent` |

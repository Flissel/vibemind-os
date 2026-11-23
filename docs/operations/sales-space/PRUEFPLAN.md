# Sales-Space: Prüfplan für die Abnahme

- **Stand:** 23.11.2026, Sitzung „Sales". **Nur Plan, nichts davon ist ausgeführt.**
- **Testkontakt:** genau einer, der Betreiber selbst. Name, Kennung, Adresse und Nummer stehen nicht in diesem
  Repo; die Kennung liegt in der Betriebsumgebung von sales-claw (`AUFTRAG_TEST_KONTAKT_ID`).
- **Kein Versand:** Kein Schritt löst eine Freigabe aus. Ein Schritt, der einen Entwurf anlegt, endet bei
  „Entwurf wartet". Danach verwirft der Betreiber den Entwurf in der Sales-Oberfläche.
- Bezug: `ABSICHTEN.md` und `ANZEIGE.md` in diesem Ordner, Lieferungen unter `spaces/auftragsbuch/lieferung/`.

## A. Was vor einer Freischaltung im Betrieb stehen muss

Jeder Punkt ist eine Bedingung. Fehlt einer, bleibt `auftrag.brain_arten` für Sales leer.

| Nr. | Bedingung | Woher | Nachweis |
|---|---|---|---|
| A1 | Harte Sperre: nur `brain-sales` sieht den Server `auftragsbuch` (`allowed_agents`) | Block 3 | `/mcp` eines anderen Agenten ohne Auftragsbuch-Werkzeuge |
| A2 | Herkunft: Ereignisse mit `required_origin: betreiber` laufen nur aus getippter Eingabe oder einem Betreiber-Eingang | Block 2 | derselbe Satz über einen fremden Aufrufer wird mit „Nur aus einer Eingabe des Betreibers" abgelehnt |
| A3 | Ergebnistext: Standzeile und Protokoll zeigen für Auftragsbuch-Ziele nur Nummer, Art, Stand, Zahlen | Block 5 | Protokollzeile eines fertigen `kontakt_finden` ohne Titel |
| A4 | Antwortsätze je Art nur aus Zahlenfeldern | `ABSICHTEN.md` | Satz enthält keinen Wert aus `titel` |
| A5 | Rechteträger je Ereignis, Gleichstand-Prüfung grün | Block 1 | `test_gleichstand.py` gegen das eingebaute Verzeichnis |
| A6 | Eingabe- und Fehlermeldungsregeln | Block 4, Block 6 | deren Tests |
| A7 | Migration `101_auftragsbuch_empfang.sql` eingespielt, nach Probelauf mit `ROLLBACK` | Auftragsvertrag | die drei Hüllen existieren, nur `sales_app` darf sie ausführen |
| A8 | Abholer läuft mit Schema `sales`, Laden `sales`; Startzeile nennt die Prüfsummen | sales-claw `docs/12_AUFTRAG_EMPFANG.md` | Prüfsummen gleich dem Vertrag |
| A9 | `auftrag-bote` läuft (sonst laufen Aufträge nicht ab) | ebenda, „Betrieb" | ein abgelaufener Probe-Auftrag wird `abgelaufen` |
| A10 | `AUFTRAG_TEST_KONTAKT_ID` gesetzt, `AUFTRAG_ARTEN_FREI` nur mit den freizuschaltenden Arten | ebenda | Startzeile |
| A11 | Volle Testreihe von sales-claw auf dem Mini-PC grün | Felix, 23.11. | Testausgabe |
| A12 | Felix' Ja zu Push, Migration, Abbild und Dienst | Felix | sein Wort im Chat |
| A13 | Die Zählarten sagen dieselbe Zahl wie die Seiten | sales-claw `tests/test_auftrag_zaehlen_wie_seite.py` | grün in der vollen Reihe (A11) |
| A14 | Der Abholer hat `POST_BESITZER` wie sales-ui | sales-claw `docs/12_AUFTRAG_EMPFANG.md` | Startzeile, sonst enden Kalender und Mails mit `fehler` |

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

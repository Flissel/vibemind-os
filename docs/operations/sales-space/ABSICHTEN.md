# Sales-Space: Absichten für das Verzeichnis des Gehirns

- **Stand:** 23.11.2026, Sitzung „Sales". Lieferung an die Koordination nach Abschnitt 8a des Auftrags.
  Eingetragen wird nichts von dieser Sitzung; `config/space_agent_registry.yml` gehört der Koordination.
- **Space:** `sales`
- **Agent im Verzeichnis:** `brain-sales` (Rechteträger, bekommt nie einen Satz)
- **Ausführender Agent:** der Sales-Agent in sales-claw, unter einer eigenen Kennung für Aufträge
  (Entwurf 8.4). Diese Kennung gibt es noch nicht.
- **Werkzeug-Server:** `auftragsbuch`. Je Auftragsart ein Werkzeug `sales_<art>`, erzeugt aus
  `spaces/_contract/sales.contract.yaml`.

Bei allen Absichten gilt: Das Anlegen des Auftrags ist ein fester Aufruf ohne Modell. Ein Modell braucht
nur der Empfänger (der Sales-Agent) und, wo unten vermerkt, der Planer zum Füllen der Eingabe.

## Schon im Verzeichnis

| Absicht | Werkzeug | Pflichtangaben | Modell |
|---|---|---|---|
| `sales.auftrag_probe` | `auftrag_probe` | keine | nein |
| `sales.auftrag_lesen` | `auftrag_lesen` | `id` | nein |

## Im Vertrag, aber im Betrieb gesperrt

### `sales.post_pruefen`

- Sätze: „Check mal meine Mails, muss ich heute was machen?" / „Was ist in der Geschäftspost fällig?" /
  „Geh meine Post durch und leg Antworten zur Freigabe bereit."
- Werkzeug: `sales_post_pruefen`
- Pflichtangaben: `eingabe.zeitraum` (nur `heute`), `eingabe.entwuerfe_anlegen` (ja/nein)
- Modell: nein, wenn `entwuerfe_anlegen` eine feste Vorgabe bekommt (Vorschlag: nein, außer der Satz
  nennt Antworten oder Entwürfe). Sonst entscheidet der Planer.
- Verändert: ja. Nachprüfung: `beleg`. Frist: 15 Minuten.

## Vorschlag, noch nicht im Vertrag (Anhang A des Entwurfs, Felder sind [Wahl])

### `sales.kontakt_finden`

- Sätze: „Zeig mir den Kontakt Müller." / „Wen haben wir bei der Firma X?" / „Such den Kontakt mit der
  Bäckerei."
- Werkzeug: `sales_kontakt_finden`
- Pflichtangaben: `eingabe.suche` (Text, höchstens 100 Zeichen)
- Ergebnis: `treffer` (Liste aus `kontakt_id`, `titel`, `link`), `anzahl`
- Modell: ja, der Planer zieht den Suchbegriff aus dem Satz.
- Verändert: nein. Nachprüfung: `form`. Vorschlag Frist: 5 Minuten.
- Diese Art zuerst: Sie verändert nichts und braucht keinen Testkontakt.

### `sales.mail_entwerfen`

- Sätze: „Antworte auf die Mail von Müller, Termin passt." / „Leg mir eine Antwort auf die Anfrage von
  gestern bereit." / „Schreib dem Kunden zurück, dass wir Freitag liefern."
- Werkzeug: `sales_mail_entwerfen`
- Pflichtangaben: `eingabe.punkt_id` (aus einem früheren `post_pruefen`), `eingabe.hinweis` (kurzer Text,
  was die Antwort sagen soll)
- Ergebnis: `entwurf_id`, `titel`, `link`, `kontakte_neu`
- Modell: ja (Planer wählt den Punkt und den Hinweis).
- Verändert: ja, legt einen wartenden Entwurf an. Nachprüfung: `beleg` (Entwurf wartet).

### `sales.termin_vorschlagen`

- Sätze: „Lade Müller für Donnerstag 14 Uhr ein." / „Schlag der Bäckerei einen Termin nächste Woche vor."
  / „Mach einen Termin mit dem Kontakt von eben."
- Werkzeug: `sales_termin_vorschlagen`
- Pflichtangaben: `eingabe.kontakt_id`, `eingabe.beginn` (Datum und Uhrzeit), `eingabe.dauer_min`
- Ergebnis: `entwurf_id`, `titel`, `link`
- Modell: ja.
- Verändert: ja, legt eine wartende Einladung an. Nachprüfung: `beleg`.

### `sales.post_aufraeumen`

- Sätze: „Räum meinen Posteingang auf." / „Sortier die Werbung aus der Geschäftspost." / „Was kann aus
  dem Postfach weg?"
- Werkzeug: `sales_post_aufraeumen`
- Pflichtangaben: `eingabe.zeitraum` (nur `heute`)
- Ergebnis: `vorschlaege` (Anzahl), `link`
- Modell: nein.
- Verändert: ja, aber nur als Vorschlag in der sales-ui. Nachprüfung: `beleg`.

## Feste Bedingung für die Testzeit: genau ein Empfänger

**[Felix, 23.11.]** Testkontakt ist der Betreiber selbst, mit einem von ihm benannten Kontakt.

- Solange getestet wird, darf eine verändernde Auftragsart (`mail_entwerfen`, `termin_vorschlagen`,
  `post_pruefen` mit `entwuerfe_anlegen = ja`) nur diesen einen Kontakt als Empfänger haben.
- Das wird technisch erzwungen, nicht nur angewiesen: Der Empfänger in sales-claw führt eine Erlaubt-Liste
  mit genau einer Kontakt-Kennung. Ein Auftrag, dessen Entwurf an einen anderen Kontakt ginge, endet mit
  `fehler`, und es entsteht kein Entwurf.
- Der Kontakt wird über seine Kennung (`kontakt_id`) bestimmt, nie über den Namen. Namen sind in
  sales-claw nicht eindeutig.
- Die Kennung, der Name, die Adresse und die Nummer stehen nicht in diesem Repo. Die Kennung liegt in der
  Betriebsumgebung von sales-claw.
- Lesende Arten (`kontakt_finden`, `post_pruefen` mit `entwuerfe_anlegen = nein`) sind davon nicht
  berührt.
- Die Bedingung endet nur mit einem ausdrücklichen Ja des Betreibers.
- Auch für den Testkontakt gilt: Es entsteht ein wartender Entwurf. Freigegeben wird in der sales-ui.

## Werkzeuge der Kennung für Aufträge

Die Kennung für Aufträge aus VibeMind bekommt in sales-claw eine feste Liste erlaubter Werkzeuge
(Entwurf 8.4, 11). Welche das sind, steht nicht in diesem Repo.

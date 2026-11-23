# Sales-Space: Was die App zeigen soll

- **Stand:** 23.11.2026, Sitzung „Sales", mit der Hülle abgestimmt. Alles hier ist **[Wahl]**, soweit nicht
  anders markiert.
- **Warum die Datei hier liegt:** `spaces/sales/` ist in vibemind-os ein Submodul-Verweis auf ein anderes
  Repo und nicht geladen. Eine Datei dort lässt sich im äußeren Repo nicht einchecken.
- **Bindend:** `docs/superpowers/specs/2026-11-22-auftragsvertrag-gehirn-spaces-design.md` (äußeres Repo).
  Das Gehirn gibt Aufträge fester Art ins Auftragsbuch, der Sales-Agent in sales-claw arbeitet sie ab.
  `brain-sales` ist nur Rechteträger und bekommt nie selbst einen Satz.
- **Nicht hier:** Seiten und innere Einzelheiten der Sales-Oberfläche. Sie stehen außerhalb dieses Repos.

## 1. Grundsatz

Die Oberfläche von Sales ist die vorhandene Sales-Oberfläche. Sie wird eingebettet, nicht nachgebaut. Den
Stand eines Auftrags zeigt die **Standzeile der App**: ein Knopf in der Titelzeile und ein Punkt am Reiter
Sales. Eine eigene Karte über der Sales-Oberfläche gibt es nicht. Freigeben, Ablehnen und Bearbeiten gibt
es ausschließlich in der Sales-Oberfläche, mit einem Klick des Betreibers. Die Standzeile hat dafür keinen
Knopf.

## 2. Zustände

| Zustand | Was die App zeigt | Quelle |
|---|---|---|
| Ruhe | die Sales-Oberfläche mit ihrer Startseite | Sales-Oberfläche |
| Nicht angemeldet | die Anmeldeseite der Sales-Oberfläche | Sales-Oberfläche |
| Sales-Oberfläche nicht erreichbar | Statuskarte der Hülle mit dem Grund | Hülle (gibt es schon) |
| Auftrag angenommen | Sprung nach Sales; Standzeile „läuft", Art und gekürzte Auftragsnummer in der Schritt-Beschreibung | erster Schritt des Plans |
| Auftrag läuft | Standzeile „läuft" | Plan-Strom |
| Auftrag fertig | Standzeile „fertig" mit Dauer und Ergebnistext (Abschnitt 3); die Sales-Oberfläche springt auf die passende Seite | Plan-Strom, Ergebnis-Verweis |
| Fehler | Standzeile „fehlgeschlagen" mit dem Grund, ohne Rohtext | Plan-Strom |
| Frist abgelaufen | Standzeile „fehlgeschlagen" mit dem Grund „Frist abgelaufen" | Plan-Strom |
| Ergebnis ungeprüft | Ergebnistext mit dem Zusatz „laut Sales, nicht nachgeprüft" | Nachprüfung des Gehirns (Entwurf 8.6) |

Die erste sichtbare Reaktion ist der Sprung nach Sales mit der Standzeile „läuft". Sie kommt mit dem ersten
Schritt des Plans und hängt nur am Anlegen des Auftrags (Probe gemessen am 22.11.: 0,9 s), nicht an der
Arbeit des Agenten. Die Arbeit selbst dauert länger und läuft im Hintergrund.

## 3. Ergebnis je Auftragsart

| Auftragsart | Ergebnistext der Standzeile | Sprung in der Sales-Oberfläche |
|---|---|---|
| `post_pruefen` | „N Punkte fällig, M Entwürfe warten" oder „In der Geschäftspost ist nichts fällig" | zu den wartenden Entwürfen, sonst zum Posteingang |
| `kontakt_finden` | „N Treffer" | zum Kontakt bei genau einem Treffer, sonst zur Kontaktliste |
| `mail_entwerfen` | „Entwurf wartet auf Freigabe" | zum wartenden Entwurf |
| `termin_vorschlagen` | „Einladung wartet auf Freigabe" | zur wartenden Einladung |
| `post_aufraeumen` | „N Vorschläge zum Aufräumen" | zu den Vorschlägen |

Heute im Vertrag steht nur `post_pruefen`. Die anderen vier sind die Wunschliste aus Anhang A des Entwurfs.

Titel, Fristen und Namen stehen nicht in der Standzeile. Wer sie sehen will, sieht sie nach dem Sprung in
der Sales-Oberfläche.

## 4. Was nie in der Standzeile steht

- Kein Mail-Text, keine Adresse, keine Nummer, kein Name, kein Betreff.
- Die App filtert nicht. Sie zeigt den Ergebnistext eines Schritts, wie er kommt (bis 240 Zeichen). Der
  Ergebnistext eines Sales-Schritts enthält deshalb nur Anzahlen, Stand und Kennungen, nie das rohe
  Ergebnis des Auftrags.
- Kein Knopf, der freigibt oder versendet.
- Kein „erledigt", solange nur der Agent es behauptet.

## 5. Anmeldung

Der Betreiber meldet sich im Fenster der App selbst an. Keine Sitzung und kein Agent gibt ein Passwort ein
**[Felix, 23.11.]**.

- Die Anmeldung bleibt über einen Neustart der App erhalten.
- Sie läuft nach einer festen Zeit ab. Dann erscheint die Anmeldeseite.
- Eine Aktion nach Ablauf wird abgelehnt, und nichts geschieht.
- Aufträge des Gehirns hängen nicht an dieser Anmeldung. Sie laufen über das Auftragsbuch. Die Anmeldung
  braucht nur, wer das Ergebnis ansehen oder freigeben will.

## 6. Was die Hülle dafür hat und braucht

1. Space-Kennung und Reiter `sales`: vorhanden.
2. Sprung auf ein Ziel in der Sales-Oberfläche, in derselben Anmeldung: gebaut, noch nicht ausgeliefert und
   nicht in der laufenden App gemessen. Auslöser ist ein fertiger Schritt im Space `sales` mit einem
   Ergebnis-Verweis. Ist Sales gerade nicht offen, geht die Seite beim nächsten Öffnen dorthin.
3. Vom Ereignisweg der Koordination: Space, Schritt-Beschreibung, Stand, Ergebnistext und Ergebnis-Verweis.
   Kein eigener Weg.

## 7. Offen

- Den Ergebnis-Verweis sendet das Gehirn noch nicht.
- Art und Auftragsnummer haben keine eigenen Felder. Sie stehen in der Schritt-Beschreibung oder kommen
  später als Felder.
- Einen eigenen Stand „abgelaufen" kennt die App nicht.
- Läuft die Anmeldung ab, merkt sich die App den ausstehenden Sprung und lädt ihn einmal neu, sobald die
  Anmeldeseite verlassen ist. Gebaut, nicht gemessen.
- Die App nimmt nur Sprungziele an, die in ihrer Startumgebung gelistet sind. Die Liste setzt die
  Koordination; sie steht nicht in einem Repo.

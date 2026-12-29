# Mitschriften und Meeting-Bot in Rowboat

**Stand:** 29.12.2026, Entwurf. Der Betreiber hat den Weg im Gespräch gewählt; dieser Text wartet auf seine Freigabe.

## Absicht

Rowboats Bereich „Meetings“ wird der Ort für Videotermine: vorher sieht der Betreiber, was der Meeting-Bot vorhat, nachher findet er dort die Mitschrift. Die Mitschriften liegen als Notizen im Wissen, nach Art sortiert („Kurse“, „Kundentermine“ …). Die Seite in Sales braucht er dafür nicht mehr.

## Was er sieht

```
Meetings
  Kommende Termine
    Heute 14:00   Kurs, zweite Stunde      ● Aufnahme läuft      ›
    Heute 16:00   Kundentermin             Bot kommt             ›
    Morgen 09:00  Kundentermin             ohne Bot              ›

  Notizen
    Kurs, erste Stunde        Kurse               28.12.2026
    Kundentermin              Kundentermine       22.12.2026

Knowledge › Mitschriften › Kurse › 2026-12-28 Kurs, erste Stunde
```

**Schritt 1: Mitschriften.** Eine fertig ausgewertete Mitschrift erscheint ohne Zutun als Notiz, rund zehn Minuten nachdem Sales sie ausgewertet und einer Art zugeordnet hat. Oben stehen die Knöpfe „Bericht öffnen“ und „Anmerkung schreiben“, bei Kursen dazu „Handbuch öffnen“, wenn es eins gibt. Darunter: Kurzfassung, Entscheidungen, Zusagen, nächste Schritte, offene Fragen, Themen mit ihrer Zusammenfassung, Ideen, Beteiligte. Leere Teile fehlen.

„Anmerkung schreiben“ öffnet eine eigene Notiz zu dieser Mitschrift, beim nächsten Mal dieselbe. Die Mitschrift selbst ist in Rowboat nur zum Lesen.

**Schritt 2: Termine.** Ein Klick auf einen Termin ersetzt die Seite durch das Blatt aus Sales, wie beim Kalender und bei den Freigaben: läuft die Aufnahme, die Steuerseite mit Pause, Weiter und Notbremse, sonst die Akte mit „Kein Bot“. Das Meeting selbst geht im Browser auf. Oben steht „‹ Meetings“.

Gezeigt werden die Termine, zu denen Sales eine Akte führt, also Termine mit Kunden oder Lernenden. Rein private und interne Termine stehen weiter nur im Kalender. Ist der Schalter an, ersetzt diese Liste Rowboats Liste aus Google oder Outlook.

**Schritt 3, später und nur auf sein Wort:** „Mitschriften“ verschwindet aus dem Menü von Sales. Vorher braucht das Ändern der Art einen Platz in Rowboat oder im Blatt.

## Ziele

- Sales bleibt die Quelle. Kurs-Handbuch, Vorbereitung auf den nächsten Termin, Auskunft und Löschen laufen unverändert.
- Eigene Anmerkungen fasst der Lauf nie an. Sie bleiben auch, wenn die Mitschrift gelöscht wird; das Löschen auf Kundenwunsch nennt sie als eigenen Handgriff (`docs/06_DSGVO.md` in Sales).
- Wird eine Mitschrift in Sales gelöscht oder jemand daraus gesperrt, verschwindet die Notiz beim nächsten Lauf. Das gilt auch für den zugeordneten Lernenden eines Kurses.
- Eine laufende Neu-Auswertung oder eine Störung löscht nichts: die letzte Fassung bleibt stehen.
- „Nichts zu sehen“ heißt nie „nicht nachgesehen“: Ist Sales nicht erreichbar, steht das bei den Terminen da.

## Nicht-Ziele und Grenzen

- **Kein Wortlaut in Rowboat.** Weder das Transkript noch wörtliche Zitate oder Bildschirmbilder werden kopiert, auch keine Einschätzung der Stimmung. Sie stehen nur im Bericht.
- **Kein zusätzlicher Aufruf eines Sprachmodells.** Zwei vorhandene Läufe würden die Notizen sonst von selbst an ein Modell geben und nehmen den Ordner deshalb aus: der Wissenslauf im Marketing (er sucht im ganzen Wissen nach Nennungen einer Marke) und Rowboats Wissensgraph (er bekäme Titel und Pfad). Beide Ausnahmen laufen, bevor die erste Notiz entsteht. Die Bedeutungssuche rechnet wie bisher auf dem eigenen Rechner.
- Fragt er den Chat danach, liest der Agent die Notiz, und ihr Inhalt geht an dessen Modell. Das hat er gehört, bevor er den Weg gewählt hat.
- Rowboat steuert den Bot nie selbst und bekommt keine Adresse von Sales, nur Kennungen. Gehandelt wird mit den Knöpfen von Sales.
- Rowboats eigene Aufnahme („Take meeting notes“) und Rowboats Abgleich mit Google bleiben, wie sie sind.
- Nur der Laden des Betreibers. Mitschriften anderer Läden kommen nie nach Rowboat.
- Leere oder gescheiterte Auswertungen erscheinen nicht als Notiz.

## Wege

1. **Technik bleibt in Sales, Rowboat zeigt Notizen (gewählt).** Durchsuchbar und an einem Ort, ohne das Vorhandene umzubauen. Preis: eine Kopie der Auswertung.
2. Nur eine Liste mit Sprung nach Sales: keine Kopie, aber nicht durchsuchbar und für den Chat unsichtbar.
3. Alles nach Rowboat umziehen: Handbuch, Vorbereitung und Löschen müssten neu gebaut werden, und Rowboats Versionsgeschichte hielte Gelöschtes fest.

## Wie es gebaut wird

**Sales stellt bereit.** Der Taktgeber der Termine führt eine kleine Tabelle `rowboat_mitschriften`: je freigegebener Mitschrift Kennung, Titel, Beginn, Art, die genannten Felder und ein Stand. Eine Zeile entsteht erst, wenn Auswertung und Art feststehen. Ob jemand gesperrt ist, entscheiden dort die vorhandenen Prüfungen (`termin_akte.hat_gesperrte`, `kurs_mitschrift.lernender_gesperrt`), damit es die Regel nur einmal gibt. Scheitert die Prüfung, entsteht keine neue Zeile und eine vorhandene bleibt, wie sie ist; nur eine festgestellte Sperre entfernt sie. Die Zeile hängt an der Mitschrift und wird mit ihr gelöscht.

**Rowboat holt ab.** Ein eigener kleiner Lauf neben den vorhandenen Geschäftsdaten-Läufen, alle zehn Minuten, mit derselben Sperrdatei. Die vorhandene Lese-Rolle bekommt Leserecht auf diese eine Tabelle, sonst nichts; ihr Prüfskript wird darauf angepasst.
- Pfad: `Mitschriften/<Art>/<JJJJ-MM-TT> <Titel>.md`. Bei gleichem Namen kommt ein kurzer Zusatz dazu.
- Er fasst nur Dateien an, die er selbst erzeugt hat, und stellt ihren Inhalt wieder her, wenn er abweicht. Anmerkungen liegen in eigenen Notizen (`Mitschriften/Anmerkungen/`), die er nie anfasst. So kann kein Speichern im Editor mit dem Lauf zusammenstoßen.
- Fremdtext wird einzeilig gemacht und entschärft wie bei den Terminnotizen, damit er weder Links noch Befehle an den Agenten auslöst.
- Gelöschtes entfernt er sofort. Umzüge wegen einer neuen Art macht er höchstens fünf je Lauf, weil der Wissens-Spiegel bei vielen Löschungen auf einmal stoppt. Kann er die Tabelle nicht lesen, ändert er nichts.
- `Mitschriften/` kommt in die Ausnahmen der Versionsgeschichte (gemeinsame Liste aller Läufe, in jeder Tiefe), bevor die erste Notiz entsteht. Gelingt das nicht, schreibt er keine.
- Bekannter Rest: Wurde die Kopie am PC von Hand geändert, bevor die Mitschrift gelöscht wird, legt der Spiegel diese Fassung unter `_konflikte` ab. Der Lauf räumt dort eigene Dateien gelöschter Mitschriften mit weg.

**Die App verbindet.** Sie holt die Termine mit der Anmeldung des Sales-Reiters aus einer neuen Leseseite von Sales (Kennung, Titel, Beginn, Ende, Stand des Bots; heute und die nächsten drei Tage) und beantwortet damit Rowboats Anfrage, ohne etwas zu speichern. Das Blatt ist der Baustein von Kalender und Freigaben mit eigenen Regeln: nur Akte, Steuerseite, Bericht, Kursmitschrift und Handbuch. Bericht, Kursmitschrift und Handbuch sind fertige Dateien ohne das Kennzeichen, an dem die App Seiten von Sales erkennt; Sales liefert es für sie künftig mit. Der Weg vom Blatt ins Meeting (heute „Beitreten“) wird nach außen erlaubt.

**Rowboat zeigt.** Der Editor öffnet Mitschriften nur zum Lesen. Die Liste „Notizen“ liest zusätzlich `knowledge/Mitschriften` ohne die Anmerkungen, zeigt die Art und sortiert nach dem Tag des Termins, neueste oben. Der Stand der Termine wird beim Öffnen, bei Rückkehr und jede Minute geholt.

## Ohne Schalter

Zwei Einstellungen, beide zunächst aus: `ROWBOAT_MITSCHRIFTEN` für die Notizen, `ROWBOAT_MEETINGS` für Termine, Blatt und Knöpfe. Ohne sie verhält sich alles wie vorher; ohne die zweite fehlen in den Notizen nur die Knöpfe.

## Reihenfolge und was sein Wort braucht

Schritt 1 wird zuerst gebaut und ausgerollt, dann Schritt 2. Das Blatt mit „Bericht öffnen“ gehört schon zu Schritt 1.

Beim Ausrollen eigens zu bestätigen: die neue Tabelle und das Leserecht in der echten Datenbank, das Hochladen und das Ausrollen selbst. Die vorhandenen fertigen Mitschriften kommen beim ersten Lauf mit.

## Fertig, wenn

- jede fertige, nicht gesperrte Mitschrift genau eine Notiz hat und die Zahl mit Sales übereinstimmt;
- eine Anmerkung eine neue Auswertung, einen Wechsel der Art und das Löschen der Mitschrift überlebt;
- eine Neu-Auswertung die Notiz nie verschwinden lässt;
- weder Wissenslauf noch Wissensgraph die Notizen oder Anmerkungen an ein Modell geben;
- eine gelöschte Mitschrift nach einem Lauf in Rowboat fehlt und in dessen Versionsgeschichte nie auftaucht;
- Pause und „Kein Bot“ aus Rowboat heraus dasselbe bewirken wie in Sales.

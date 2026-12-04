# Abnahme der Spaces: bereinigte Zusammenfassung (23.–25.11.2026)

Die Prüferin hat die App wie ein Nutzer bedient und dabei gemessen. Diese Datei fasst das Ergebnis öffentlich
zusammen. Die Roh-Belege (Bildschirmfotos, Mitschriften, Satztexte, Namen aus dem echten Bestand) bleiben privat und
liegen nicht im Repo. Wo ein Beispiel nötig ist, ist es erfunden.

## Vorgehen

- Wiederholbarer Durchlauf je Space:
  1. Ist-Aufnahme, nur lesend und ohne Budget.
  2. Einzelne Sätze, nur nach Freigabe und nie in einer Schleife.
  3. Prüfung gegen den Auftrag.
- Gemessen werden:
  - Zeit bis zur ersten Reaktion und bis zur Antwort.
  - Sprung in den richtigen Space.
  - Anzeige in der Standzeile.
  - Welcher Agent geantwortet hat. `brain-fallback` gilt als Fehlschlag.
  - Zustand nach dem Satz.
- Eingriffe am Bestand nur in eigens angelegten Prüfkarten. Karten des Nutzers bleiben unangetastet.

## Space-Wechsel

- Ein Wechsel dauert etwa 1,5 s.
- Erster Stand: Ein Wechsel, der während eines laufenden Wechsels ankam, wurde stillschweigend verworfen. Bei schneller
  Folge stand die App am Ende nicht im zuletzt verlangten Space.
- Nach Nachbesserung gilt: Der letzte Wunsch gewinnt. Dazwischen läuft die Ansicht kurz nach, der Endzustand stimmt.
- Eine veraltete Fehlerzeile blieb anfangs über den Space-Wechsel stehen. Behoben: Sie wird beim neuen Satz geleert.

## Ideen-Space

**Richtige Bubble öffnet sich?** Alle Bubbles des Bestands wurden gegen die Datenbank geprüft. Verglichen wurden
Kopfzeile, Canvas-Kennung, Kontext und Karten.

- Über den Enter-Knopf öffnete sich in etwa einem Viertel der Fälle die Bubble unter der Maus statt der gewählten.
  Ursache in beiden Fehlwegen dieselbe.
- Öffnete sich die gemeinte Bubble, passten alle vier Angaben zusammen, auch über mehrere Refresh-Takte.
- Leere Bubbles blieben leer. Fremde oder verwaiste Karten tauchten nicht auf.

**Arbeitslauf in einer großen Bubble**, drei Läufe mit Nachmessungen. Die wichtigsten Befunde nach dem dritten Lauf:

1. Das White Paper startete bei sehr vielen Karten ohne die erwartete Vorwarnung über die Zahl der Läufe. Sofort
   abgebrochen.
2. Ein Vorschlag zu einer geänderten Karte erreichte den Nutzer nicht. Er stand im Auftrag, die App zeigte nichts.
3. „Zurück“ nach einem abgelehnten Schritt nahm die letzte echte Änderung zurück statt nichts.
4. Bei Einschätzung und White-Paper-Abbruch fehlte die Rückmeldung. Die Standzeile blieb auf „arbeitet …“.
5. Hinweise und Rückfragen erschienen als rote Fehlermeldung.
6. „fertig in 2 s“ meinte die Annahme des Auftrags, nicht den Lauf. Der Lauf dauerte ein bis drei Minuten.
7. Eine Kanban-Karte zeigte ihre Ergänzungen nicht, obwohl die Lesefrage den Text kannte.
8. Die Wurzel war an der Karte nicht sichtbar, und Verweise in der Zusammenfassung waren nur Text.

Funktioniert haben: Notiz, Tabelle und Kanban anlegen, Ergänzungen, Verbindungen, Bewertungen, Begründungen,
Zusammenfassung über die Bubble und das Entfernen einer gesetzten Wurzel. Die erste Reaktion kam überall in unter
0,1 s.

## Rundgang durch alle Spaces

Je Space ein bis zwei lesende Sätze, dann eine Nachmessung auf einem neuen Gehirn-Stand. Was danach noch hakte:

1. **Späte Antworten landeten beim nächsten Satz.** Dessen eigene Antwort verschwand, weil die App Antworten nach
   Reihenfolge statt nach Auftrag zuordnet. Das ist in der Hülle zu lösen.
2. **Gut die Hälfte der Sätze ging an den Planer**, weil die App den Space nicht mitschickte. Nur Sätze, die den Space
   beim Namen nannten, wurden sauber zugeordnet.
3. Ein sinnloser Satz ergab englischen Rohtext statt „nicht verstanden“.
4. Mehrmals kam ein Häkchen ohne verwertbare Antwort, mit falscher Dauerangabe.
5. Eine Journal-Frage ging an die Notizsuche des Ideen-Space statt an den zuständigen Space.
6. Außerhalb des Ideen-Space hing die Standzeile fast immer auf „arbeitet …“. Einmal stand dort kurz ein roher
   Verbindungsfehler.
7. Ein Zusatz wie „in der Bubble X“ landete im Titel der neuen Karte.

Gut: Spaces beim Namen, White Paper mit Rückfrage, „Zurück“ nach Ablehnung, Vorschlag zeigen und verwerfen. Rohtext aus
dem Planer kam nach der Nachmessung nicht mehr vor.

## Desktop-Space (Stand 23.11., noch ohne echte Klicks)

- Feste Lesesätze (Status, Aufgabenstand, Bildschirmfoto) antworteten in 1,4 bis 5 s auf Deutsch und sprangen in den
  Desktop-Space. Kurz vor dem Ergebnis erschien die Antwort noch roh in der Standzeile.
- Der Bildschirm-Lese-Satz lieferte unlesbaren Texterkennungs-Brei. Er las die App selbst, dazu Bruchstücke fremder
  Fenster. Daraus folgten die Lese-Sperrliste und die Regel, bei Leseläufen nur harmlose Fenster zu zeigen.
- Handelnde Desktop-Aufgaben wurden ohne Beleg für eine getippte Eingabe abgewiesen. Das Aufgabenbuch blieb dabei
  unverändert.

Die späteren Läufe mit echten Klicks (Anfang Dezember) brachten weitere Fixes: Tippen nur in ein geprüftes Textfeld mit
Rücklesen, Sperrprüfung vor jedem Schritt, Sperre für Fenster mit Zugangsdaten-Dateien, Not-Aus vor dem Modellaufruf.
Die Messungen dazu liegen ebenfalls nur privat vor.

## Weitere Spaces

- **SWE Design:** Der Dienst lief zum Messzeitpunkt nicht. Die App zeigte eine saubere Statuskarte statt eines Absturzes.
- **Project Space:** Lesesätze landeten anfangs beim Planer und bekamen eine Rückfrage.
- **Sales:** Nur bis zur Anmeldeseite geprüft. Kein Satz und keine Anmeldung durch die Prüferin.

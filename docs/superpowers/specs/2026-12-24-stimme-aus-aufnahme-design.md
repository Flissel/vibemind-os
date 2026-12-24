# Stimme der Marke aus einer Aufnahme, auch per Sprache bestellt: Entwurf

Stand 24.12.2026. Noch nicht abgenommen. Gebaut ist nichts. Der Entwurf folgt auf den Wunsch des Betreibers vom
24.12.2026, eigene Stimmen innerhalb der Marketing-Abteilung aufzunehmen und das auch per Sprache anzustoßen
(sinngemäß: „schreib ab, was ich gerade gesprochen habe, und mach daraus eine Stimme für die Marke“).

## Wozu

Geklonte Stimmen entstehen heute außerhalb des Hauses, im Konto beim Stimm-Anbieter. Im Haus weiß niemand, wem eine
solche Stimme gehört und ob die Person eingewilligt hat. Der Betreiber will Aufnahmen dort machen, wo auch Unterlagen
und Figuren der Marke liegen, und er will es dem Marketing-Agenten sagen können. Es geht dabei auch um Stimmen
anderer Menschen.

## Ziele

- Eine Aufnahme gehört einer Marke, wie Unterlagen und Figuren.
- Ohne dokumentierte Einwilligung der sprechenden Person entsteht keine Stimme.
- Zu jeder Aufnahme gibt es eine Abschrift, damit man sieht, was gesprochen wurde.
- Der Marketing-Agent bekommt genau eine neue Fähigkeit: eine Stimme der aktiven Marke aus ihren Aufnahmen
  vorbereiten. Er bekommt keine der bezahlten Funktionen des Stimm-Anbieters.
- Das Anlegen beim Stimm-Anbieter geschieht nur nach einer Bestätigung durch einen Menschen.
- Eine so entstandene Stimme kann nur ihre Marke wählen.

## Nicht-Ziele

- Der ganze Werkzeug-Anschluss des Stimm-Anbieters im Agenten.
- Stimmen bearbeiten, mischen oder beim Anbieter verwalten.
- Aufnahmen aus dem Netz oder aus fremden Konten holen. Aufnahmen gibt der Betreiber her.

## Was auf keinen Fall passieren darf

- Der Agent löst einen bezahlten Aufruf oder das Belegen eines Platzes im Konto aus, ohne dass ein Mensch es
  bestätigt hat.
- Eine Stimme entsteht aus einer Aufnahme ohne Einwilligung.
- Eine Marke spricht mit der Stimme einer Person, die einer anderen Marke gehört.
- Ein gescheitertes Anlegen wird von selbst wiederholt und belegt einen zweiten Platz.
- Der Sprachdienst schreibt Mikrofon-Ton auf die Platte, den niemand als Aufnahme bestellt hat.

## Ausgangslage im Code

- Stimmen des Kontos liest der Arbeiter als Liste (`workers/konto_stimmen.py`, nur Lesen) und meldet sie an den
  Server (`marketing.video_gemeldet`, Art `stimme`). Jede Marke kann jede gemeldete Stimme wählen
  (`konto:<kennung>` im Video-Setup). Einen Besitzer oder eine Einwilligung kennt das Haus für Stimmen nicht.
- Welche Arten gemeldet werden, steuert ein Schalter am Arbeiter. Ein Zweig, der auch geklonte Stimmen meldet, liegt
  bereit und ist nicht ausgerollt. Er würde jede geklonte Stimme für jede Marke wählbar machen.
- Der Schlüssel des Stimm-Anbieters liegt am Rechner des Arbeiters, nicht am Server.
- Der Chat der Marketing-Abteilung gibt dem Agenten je Bereich einen Werkzeugsatz (`chat/bereiche.py`), dazu einen
  festen Satz. Der Werkzeug-Server je Runde (`claw/chat_werkzeuge.py`) bindet die Marke fest; das Modell kann sie
  nicht setzen. Schreibende Werkzeuge melden sich vor dem Schreiben an. Eine Sperrliste hält bezahlte Bestellungen
  vom Agenten fern. Zur Marke übergibt der Agent heute nichts.
- Das Muster „der Agent schlägt vor, ein Mensch entscheidet auf der Seite“ gibt es schon (Plan, Merkzettel,
  Figur-Vorschläge in Migration 117).
- Hochladen auf der Markenseite gibt es (Unterlagen, Figuren). Eine Mikrofon-Aufnahme in der Oberfläche gibt es
  nicht.
- Spracherkennung läuft am Rechner des Arbeiters aus dem lokalen Speicher (`workers/video_worte.py`), ohne
  bezahlten Aufruf. Der Server hat keine.
- Der Sprachdienst reicht den Mikrofon-Ton stückweise an die Sprach-Schnittstelle weiter und behält nichts
  (`voice/python/voice/audio_manager.py`). „Was ich gerade gesprochen habe“ ist danach nicht mehr da.

## Wege

**A. Ein schmales Werkzeug und ein Abschnitt auf der Markenseite (gewählt).** Aufnahmen liegen bei der Marke. Der
Agent kann sie lesen und eine Stimme vorbereiten. Bestätigt wird auf der Markenseite, angelegt wird vom Arbeiter.
Vorteil: Der Agent kann genau das eine, und der bezahlte Schritt hängt an einem Klick. Nachteil: Der letzte Schritt
ist ein Klick und kein gesprochenes Wort.

**B. Der ganze Werkzeug-Anschluss des Stimm-Anbieters im Agenten.** Vorteil: sofort alles per Sprache. Nachteil: Der
Agent hätte alle bezahlten Funktionen (sprechen lassen, Stimmen anlegen und löschen), an der Sperrliste vorbei, ohne
Marke, ohne Einwilligung, und der Schlüssel läge in der Zentrale. Verworfen.

**C. Nur die Markenseite, kein Werkzeug.** Vorteil: am kleinsten. Nachteil: nicht per Sprache. Verworfen, weil der
Betreiber es ausdrücklich sagen können will.

Warum die Bestätigung ein Klick ist und kein gesprochenes „ja“: Ein „ja“ im Chat läuft durch das Modell. Es kann ein
„ja“ annehmen, das nicht gefallen ist. Ein Knopf auf der Seite läuft am Modell vorbei. Eine Bestätigungs-Karte
direkt im Chat wäre der bequemere Ort und ist ein späterer Schritt.

## Entwurf

### Aufnahme

- Eine Aufnahme ist eine Tondatei der Marke mit: Name der sprechenden Person, Art der Einwilligung (`eigene`: wer
  hochlädt, spricht selbst; `schriftlich`: die schriftliche Einwilligung der Person liegt vor), wer bestätigt hat,
  wann, Dauer, Herkunft (`datei`, `mikrofon`, `sprachdienst`), Abschrift und Stand der Abschrift.
- Die Datei liegt im Ordner der Marke, getrennt von den Unterlagen, und geht in keine Suche und kein Wissen ein.
- Der Name der Person steht nur auf der Markenseite der Marke, in keiner Logzeile und in keiner Antwort an das
  Modell.
- Löschen ist der Widerruf: Datei, Abschrift und jede daraus entstandene Stimme gehen (siehe „Stimme“).

### Abschrift

- Der Arbeiter holt neue Aufnahmen über einen Arbeiter-Weg ab, schreibt sie mit der lokalen Spracherkennung ab und
  gibt den Text zurück. Kein bezahlter Aufruf.
- Die Abschrift dient dem Menschen: Er erkennt die Aufnahme wieder und sieht, ob das Richtige gesprochen wurde. Sie
  ist keine Voraussetzung für das Anlegen; scheitert sie, steht ein Hinweis da.
- Die Spracherkennung und das lokale Bildmodell laufen nicht zugleich (Speicher am Rechner des Arbeiters).

### Stimme

- Eine Stimme der Marke entsteht aus einer oder mehreren Aufnahmen derselben Person und derselben Marke.
- Ablauf in Ständen: `vorbereitet` (vom Agenten oder auf der Seite) → `bestaetigt` (Klick eines Menschen auf der
  Markenseite, mit dem Hinweis, was es beim Anbieter kostet oder belegt) → `laeuft` → `fertig` oder `gescheitert`.
- Der Arbeiter nimmt nur `bestaetigt`, ruft den Stimm-Anbieter genau einmal und schreibt die Kennung der neuen
  Stimme zurück. `gescheitert` wird nie von selbst wiederholt; ein neuer Versuch braucht eine neue Bestätigung.
- Die fertige Stimme trägt die Marke als Besitzer. Wählbar ist sie nur für diese Marke; das Speichern des
  Video-Setups prüft das am Server, der Arbeiter prüft es vor dem Sprechen noch einmal.
- Geklonte Stimmen ohne Besitzer (auch die, die heute schon im Konto liegen) sind für keine Marke wählbar, bis der
  Betreiber sie einer Marke zuordnet und die Einwilligung bestätigt. Der bereitliegende Zweig, der geklonte Stimmen
  für alle meldet, passt dazu nicht und würde durch diese Regel ersetzt.
- Widerruf: Die Stimme wird beim Anbieter gelöscht, die Marke fällt auf ihre Standard-Stimme zurück und sieht einen
  Hinweis. Fertige Videos bleiben; die Seite sagt das.

### Werkzeug des Agenten

- Zwei Funktionen im festen Satz, die Marke fest gebunden wie bei allen Werkzeugen:
  - `stimm_aufnahmen_lesen()`: die Aufnahmen der aktiven Marke mit Dauer, Stand der Einwilligung und dem Anfang der
    Abschrift. Ohne Namen der Person.
  - `stimme_vorbereiten(name, aufnahmen)`: legt eine Stimme im Stand `vorbereitet` an und antwortet mit dem Satz,
    wo der Mensch bestätigt. Schreibend, meldet sich wie die anderen schreibenden Werkzeuge an.
- Kein Werkzeug bestätigt, legt beim Anbieter an oder löscht.
- Aufnahmen ohne Einwilligung lehnt `stimme_vorbereiten` ab und sagt, dass sie auf der Markenseite fehlt.

### Woher die Aufnahme kommt

1. **Hochgeladene Datei auf der Markenseite (zuerst).** Der vorhandene Hochlade-Weg, mit Pflichtfeldern zur
   Einwilligung. Deckt auch Aufnahmen anderer Menschen, die der Betreiber bekommt.
2. **Mikrofon auf der Markenseite (danach).** Aufnahme im Browser, danach derselbe Hochlade-Weg. Der Browser gibt
   das Mikrofon nur über eine gesicherte Adresse frei; ob die Adresse der Oberfläche das erfüllt, ist ungeprüft.
3. **Der eben gesprochene Satz aus dem Sprachdienst (zuletzt).** Der Sprachdienst müsste die letzten Sekunden des
   Mikrofons im Arbeitsspeicher halten (nie auf der Platte) und sie auf ein Wort hin als Aufnahme der aktiven Marke
   abgeben. Arbeiter und Sprachdienst laufen am selben Rechner; die Übergabe ginge über eine Adresse, die nur dieser
   Rechner erreicht. Das ändert ein zweites Repository und einen Dienst, der eigens gepflegt wird, und braucht einen
   eigenen Entwurf mit dessen Sitzung. Hier gilt nur die Einwilligung `eigene`: Am Mikrofon sitzt, wer spricht.

Mit Schritt 1 geht per Sprache schon: „Mach aus der Aufnahme von heute eine Stimme für die Marke.“ Der Agent
bereitet vor, der Betreiber bestätigt mit einem Klick. „Was ich gerade gesprochen habe“ geht erst mit Schritt 3.

## Festlegungen ohne sein Wort

- Die Bestätigung ist ein Klick auf der Markenseite, kein gesprochenes „ja“.
- Geklonte Stimmen ohne Besitzer sind für keine Marke wählbar.
- Reihenfolge der Herkunft: Datei, Mikrofon in der Oberfläche, Sprachdienst.
- Die Abschrift macht der Arbeiter lokal, nicht der Anbieter.

## Ungeprüft

- Was der Stimm-Anbieter zum Anlegen verlangt: Mindestlänge und Format der Aufnahme, ob es Geld kostet oder einen
  Platz im Konto belegt, wie viele Plätze frei sind. Vor dem Bau in seiner Dokumentation nachlesen. Ein einzelner
  Satz reicht vermutlich nicht; dann sammelt die Marke mehrere Aufnahmen einer Person.
- Ob die lokale Spracherkennung lange Aufnahmen in vertretbarer Zeit und mit dem vorhandenen Speicher schafft.
- Ob die Adresse der Marketing-Oberfläche dem Browser als gesichert gilt (Mikrofon).
- Ob der Chat eine Bestätigungs-Karte tragen könnte, die am Modell vorbeiläuft.

## Reihenfolge des Baus

1. Aufnahmen der Marke mit Einwilligung (hochladen, löschen), Abschrift durch den Arbeiter.
2. Stimme der Marke: vorbereiten, bestätigen, anlegen durch den Arbeiter, Besitzer-Regel beim Wählen und Sprechen.
3. Die zwei Funktionen des Agenten.
4. Mikrofon in der Oberfläche.
5. Sprachdienst (eigener Entwurf).

Jeder Schritt mit einer eigenen Migration nach dem Stand, der dann gilt. Vor Schritt 2 steht die Frage an den
Betreiber, was das Anlegen kostet.

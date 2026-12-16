# Video-Setup je Marke — Entwurf (16.12.2026)

Stand: Entwurf, vom Betreiber nicht gelesen. Er hat am 16.12. um 14:08 über die Koordination gesagt, es solle „so weit
wie es geht“ gebaut und geprüft werden (Abschnitt 16a, der dem Text davor vorgeht). Gebaut wird im eigenen Zweig; kein
Merge und kein Ausrollen ohne ihn. Der Betreiber war beim Schreiben abwesend. Der Entwurf trennt deshalb drei Dinge:

- **Entscheidungen des Betreibers** (Abschnitt 2): sein Wort, mit Datum.
- **Annahme der Koordination** (Abschnitt 3): von der Koordination festgelegt, vom Betreiber nicht bestätigt. Er kann
  sie umwerfen.
- **Festlegungen des Entwurfs** (Abschnitt 4): mein Vorschlag, beim Lesen zu bestätigen oder zu streichen.

Gelesen auf vibemind-os `origin/master` 01b0ae5c, dazu der bestätigte Plan Welle 1c (Zweig `cc/orga-1c`) und der Entwurf
„Video-Skills und Hermes-Regie“ (Zweig `cc/video-skills`).

## 1. Warum

Jede Marke ist eine Organisation, und die App hat einen Umschalter für die aktive Marke. Mit Welle 1c kommt ein Video
aus einem Rowboat-Konzept bei der aktiven Marke an. Farben, Schriften, Logo, Ton und Fakten kommen dann schon aus den
Unterlagen der Marke.

Fünf Dinge stehen aber als Umgebung im Startskript des Werkbank-Arbeiters und gelten für alle Marken: Figur,
Erklär-Rahmen, Stimme, Bildordner und Code-Ordner. Ein Behelf in derselben Umgebung (`WERKBANK_ERKLAER_MARKEN`) gab
einzelnen Videoreihen das Aussehen einer anderen Marke; Welle 1c schaltet ihn ab. Der Betreiber will, dass jede Marke
ihr eigenes Setup hat und dass eine Figur, die einmal für eine Marke entstanden ist, für andere Marken wählbar sein
kann.

Dazu kommt eine zweite Anforderung aus dem Entwurf „Video-Skills und Hermes-Regie“: Dort gewinnt bei Farbe, Schrift,
Logo und Stimme die Marke, der Skill gibt die Form. Der neue Hermes-Weg braucht also eine Stelle, an der er die Werte
einer Marke abholt. Diese Stelle soll dieselbe sein, die auch die Werkbank fragt.

## 2. Entscheidungen des Betreibers

Aus der Sitzung zu Welle 1c, 16.12., per Sprache, sinngemäß:

1. Rahmen, Figur und Folien sind Daten der Marke. Jede Marke bekommt ein komplett eigenes Setup.
2. Die heutige Figur gehört zur ersten Marke. Die anderen Marken bekommen etwas anderes.
3. Eine Figur, die einmal in VibeMind entstanden ist, soll als wiederverwendbar auswählbar sein.
4. Bis eine Marke eine eigene Figur hat, nutzt sie die heutige.

Aus der Sitzung zu diesem Entwurf, 16.12., per Sprache, sinngemäß:

5. Ein Avatar mit seinem eigenen Gesicht ist gewünscht, aber zurückgestellt: „Das stellen wir noch hinten an, vermerke
   aber, dass wir das später wollen. Wir machen auch einfach Tux so lange.“
6. Sein Grund: Die Avatar-Erzeugung hängt an einem fremden Dienst oder an einem Open-Source-Projekt, für das die
   Grafikkarte am eigenen Rechner nicht reicht. Gemeint ist der Avatar mit echter Bewegung.

Offen geblieben ist seine Antwort auf die Frage, ob damit nur der Avatar wartet oder das ganze Setup je Marke. Die
Koordination hat danach entschieden, dass der Entwurf geschrieben wird (Abschnitt 3).

## 3. Annahme der Koordination (offen, vom Betreiber nicht bestätigt)

Festgelegt von der Koordination am 16.12. als Entscheidung E12, weil der Betreiber abwesend war:

- A1. Eine Figur besteht aus drei Mundbildern (zu, halb, offen), wie die heutige.
- A2. Der Betreiber lädt die Bilder hoch oder lässt sie einmal zeichnen. Das Zeichnen fragt ihn vorher, weil es
  kosten kann.
- A3. Die Sammlung speichert Figuren. Eine Figur ist für eine andere Marke wählbar, wenn er sie dafür freigibt.
- A4. Bewegte Clips sind eine spätere Stufe.
- A5. Bis eine Marke eine eigene Figur hat, nutzt sie die heutige (deckt sich mit Entscheidung 4).

A1 bis A3 betreffen nur Stufe 2 dieses Entwurfs. Stufe 1 hängt nicht daran. Was sich an der Sammlung ändert, wenn der
Betreiber stattdessen Figuren aus Clips oder einen sprechenden Avatar will, steht in Abschnitt 11.

## 4. Festlegungen des Entwurfs (Vorschlag)

- F1. Das Setup liegt in der Marketing-Datenbank und wird auf der Markenseite eingestellt. Der Arbeiter bekommt es mit
  dem Werk geliefert, so wie heute Stimme und Aussprache-Liste.
- F2. Pfade bleiben Sache des Rechners. Die Marke bekommt nur Namen von Ordnern zugeteilt, nie einen Pfad.
- F3. Für Ordner gilt: ohne Zuteilung kein Ordner. Ein Video einer Marke liest nur aus Ordnern, die ihr zugeteilt sind.
- F4. Die heutige Figur ist beim Start für alle Marken wählbar. Sie bekommt beim Ausrollen die Marke als Besitzer, die
  der Betreiber nennt (seine Entscheidung 2). Danach kann er die Freigabe auf deren Seite zurücknehmen.
- F5. Freigabe einer Figur heißt: für alle eingerichteten Marken wählbar. Eine Freigabe für einzelne Marken gibt es
  nicht.
- F6. Die Stimme im Setup ist eine ausdrückliche Wahl. Ist sie am Sprech-Rechner nicht eingetragen, wartet die Szene
  mit einem Hinweis, wie heute bei der Stimmwahl am Video. Sie spricht nie still mit einer anderen Stimme.
- F7. „Folien je Marke“ entsteht nicht hier. Das Aussehen der Folien kommt weiter aus Markenprofil und Stilprofil, die
  Form aus dem Skill. Das Setup nennt nur den Standard-Skill der Marke (Abschnitt 8).
- F8. Ein Auftrag kann Figur und Rahmen weiter selbst nennen (`eingabe.figur`, `eingabe.stil`). Die Figur aus dem
  Auftrag gilt aber nur, wenn die Marke sie nutzen darf.
- F9. Das Kästchen „Avatar“ an den Unterlagen der Marke bleibt, wie es ist. Es wird in diesem Entwurf nicht verdrahtet.
  Figuren kommen nur aus der Sammlung.
- F10. Hochgeladene Bilder werden neu gespeichert (640 × 640, PNG). Dabei fallen Aufnahmedaten wie Ort und Gerät weg.
- F11. Ordner haben keinen Besitzer. Wer die Markenseite bedient, teilt einer Marke jeden gemeldeten Ordner zu. Das
  reicht, solange alle Marken demselben Betreiber gehören (Abschnitt 15). Bei der Figur ist es anders, weil sie ein
  Gesicht sein kann.
- F12. Kein Markenname steht in einer Migration. Welche Marke die heutige Figur besitzt und welche Marken die heutigen
  Ordner bekommen, trägt ein Schritt der Ausroll-Liste ein.
- F13. Wird eine Marke gelöscht, gehen ihr Setup und ihre hochgeladenen Figuren mit. Andere Marken verlieren diese
  Figuren wie beim Löschen einer Figur. Eine Figur aus dem Repository bleibt und hat dann keinen Besitzer.
- F14. Der Standard-Skill steht je Format (Erklärvideo, Reel, Podcast), nicht einmal je Marke.
- F15. Der Arbeiter meldet ab Stufe 1 je Clip, mit welcher Figur er gebaut wurde. So kann Stufe 2 die Nennung am
  fertigen Video zeigen, ohne eine weitere Migration.

## 5. Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**

- Z1. Figur, Erklär-Rahmen, Stimme, Bildordner und Code-Ordner gelten je Marke und werden an der Marke eingestellt.
- Z2. Eine Sammlung von Figuren. Jede Figur gehört einer Marke und kann für andere freigegeben werden.
- Z3. Eine einzige Stelle liefert die Werte einer Marke für ein Video. Werkbank und Hermes-Weg fragen beide dort.
- Z4. Ohne jede Einstellung sieht ein Video der ersten Marke aus wie heute.

**Nicht-Ziele**

- Eigene Folienarten oder ein eigenes Stilblatt je Marke. Das gehört zum Entwurf „Video-Skills und Hermes-Regie“.
- Figuren mit echter Bewegung, sprechende Avatare, Zeichnen von Mundbildern durch ein Bildmodell (Abschnitt 11).
- Stimmen einer Marke zuordnen und für andere sperren. Jede Marke kann weiter jede eingetragene Stimme wählen.
- Tagesgrenzen je Marke. Sie gelten weiter für alle Marken zusammen (Plan Welle 1c, Festlegung 6).
- Reels und Podcast. Sie nutzen weiter das Feld „Stimme“ der Marke und kennen keine Figur.
- Das Wissen in Rowboat je Marke trennen (Stufe 2 der Arbeit „Organisationen und Marken“).

**Anti-Ziele** (ein Fehlschlag, auch wenn es läuft)

- Ein Video der Marke A zeigt eine Figur der Marke B, ohne dass B sie freigegeben hat.
- Ein Video der Marke A zeigt ein Bild oder Code aus einem Ordner, der A nicht zugeteilt ist.
- Ein echtes Gesicht oder der Name einer Marke landet im öffentlichen Repository.
- Ein Pfad aus einer Eingabe im Browser wird am Rechner gelesen.
- Eine Marke ohne Einstellung bekommt still die Ordner einer anderen Marke.
- Das Einstellen löst einen bezahlten Aufruf aus (Sprachmodell, ElevenLabs, Higgsfield).

## 6. Stand heute

| Was | Wo es heute liegt | Je Marke? |
| --- | --- | --- |
| Farben, Schriften, Logo | `companys/<Firma>/Marke.md` am PC, gelesen von `video_slides.marke_fuer` | ja |
| Heller oder dunkler Grund, Ton, Einstiege, Fakten | Stilprofil am PC (`MARKETING_STIL_ABLAGE/<mandant>`), `claw/stil_werkbank.py` | ja |
| Aussprache-Liste | Datei je Marke in der Firmen-Ablage der API, mit dem Werk geliefert (`/arbeit`, Feld `aussprache`) | ja |
| Stimme | Feld `stimme` im Markenprofil (`marken_spiegel.profil`), mit dem Werk geliefert; Wahl je Video und Szene (116) | ja, aber nur Namen aus zwei Listen in der Umgebung |
| Welche Stimmen es gibt | `TON_ELEVENLABS_STIMMEN` am PC (nur `standard`), `MARKETING_STIMMEN` an der API | nein |
| Erklär-Rahmen | `WERKBANK_ERKLAER=1` im Startskript, oder `eingabe.stil = "erklaer"` am Auftrag | nein |
| Figur | `WERKBANK_FIGUR` im Startskript, oder `eingabe.figur`; Dateien im Repository unter `video_werkbank/figuren/<name>/` (`zu.png`, `halb.png`, `offen.png`); nur `tux` | nein |
| Schild unter der Figur | fest „· KI-Figur“ in `video_slides._erklaer_rahmen` | nein |
| Bildordner für Bildschirm-Folien | `WERKBANK_BILD_WURZELN` (`name=pfad;…`), `claw/video_bild.py` | nein |
| Code-Ordner für Code-Folien | `WERKBANK_CODE_WURZELN`, `claw/video_code.py` | nein |
| Aussehen einer anderen Marke für einzelne Reihen | Behelf `WERKBANK_ERKLAER_MARKEN` (`erklaer_marke`, `stil_mandant`, `fakten_mandant` im Arbeiter) | ja, aber als Umgebung; Welle 1c schaltet ihn im Startskript ab, der Code bleibt |

Was daraus folgt:

- Bild- und Code-Ordner werden an vier Stellen gelesen, ohne dass die Marke bekannt ist. Beim Schreiben der Szenen
  (`video_texte`): die Namen der Code-Ordner und die Liste aller Bilder, aus der das Modell wählt. Beim Prüfen der
  Szene (`werkbank_arbeiter`, über `video_code.aufloesen` und `video_bild.aufloesen`): Code und Bild. Beim Bauen
  (`video_rendern`): nur das Bild. Der Code reist nach dem Prüfen als Text in der Szene mit.
- Ein Bild mit dem Kästchen „Avatar“ wird je Marke gespeichert (Stilprofil, Feld `avatar`), die Werkbank zeigt es
  nicht.
- Die Tux-Bilder verlangen eine Nennung in jeder Videobeschreibung (`figuren/tux/QUELLE.md`). Das steht nur in der
  Dokumentation, kein Programm erinnert daran.
- Der Arbeiter liest die Umgebung an vielen Stellen selbst (`erklaer_an`, `erklaer_rahmen`, `video_bild.wurzeln`,
  `video_code.wurzeln`). Eine Stelle, die alle Werte einer Marke zusammen liefert, gibt es nicht.

## 7. Wege (erwogen)

Die Frage ist, wo das Setup einer Marke liegt.

- **A. Marketing-Datenbank, geliefert mit dem Werk (gewählt).** Eine Tabelle für das Setup, eine für die Figuren.
  Eingestellt wird auf der Markenseite. Die API löst das Setup auf und legt es an jedes Werk, das der Arbeiter abholt.
  Dafür spricht: Die Markenseite läuft bei der API, der Arbeiter braucht keinen Zugang zur Datenbank, und Besitz und
  Freigabe einer Figur sind Beziehungen zwischen Marken, die die Datenbank prüfen kann. Dagegen spricht: eine
  Migration (117), die ein eigenes Ja des Betreibers braucht.
- **B. Datei je Marke in der Firmen-Ablage der API**, wie die Aussprache-Liste. Keine Migration. Verworfen, weil Besitz
  und Freigabe dann in losen Dateien stünden und jede Prüfung („darf Marke B diese Figur nutzen?“) von Hand gebaut
  werden müsste. Die Aussprache-Liste ist eine Liste je Marke ohne Bezug zu anderen Marken, deshalb passte dort die
  Datei.
- **C. Datei je Marke am PC neben dem Stilprofil.** Der Arbeiter läse sie direkt. Verworfen, weil die Markenseite am
  PC nichts schreiben kann. Jede Änderung bräuchte einen Auftrag an einen Arbeiter am PC, wie beim Stilprofil, und
  dort gehört dazu ein Modellaufruf, den das Einstellen nicht haben soll.

Diesen Weg hat nicht der Betreiber gewählt. Er ist mein Vorschlag (F1).

## 8. Das Setup

### Felder

| Feld | Werte | Ohne Angabe |
| --- | --- | --- |
| `rahmen` | `erklaer` oder `ohne` | Vorgabe des Rechners (`WERKBANK_ERKLAER`) |
| `figur` | Kennung einer Figur aus der Sammlung, oder ausdrücklich `keine` | Vorgabe des Rechners (`WERKBANK_FIGUR`, sonst `tux`), wenn die Marke sie nutzen darf; sonst keine Figur |
| `stimme` | Name einer Stimme, die der Sprech-Rechner gemeldet hat | Feld „Stimme“ der Marke, sonst `standard` (wie heute) |
| `bild_ordner` | Liste von Ordner-Namen | keine Bildschirm-Folien |
| `code_ordner` | Liste von Ordner-Namen | keine Code-Folien |
| `skills` | je Format (`erklaervideo`, `reel`, `podcast`) der Name des Standard-Skills der Marke | keiner |

`skills` ist für den Entwurf „Video-Skills und Hermes-Regie“ vorgesehen. Dort steht die Zuordnung in einer Datei, „bis
Marken in der Datenbank liegen“, und die letzte Stufe der Zuordnung heißt „Standard-Skill der Marke für das Format“.
Das Feld ist der Platz dafür. Stufe 1 legt es an, bietet eine Funktion zum Setzen und liefert es aus. Sie liest es
nicht und zeigt es nicht im Formular, weil die API die vorhandenen Skills nicht kennt (die Skill-Ablage liegt am PC).
Wer es setzt und wann der Hermes-Weg von seiner Datei auf dieses Feld wechselt, entscheidet jene Arbeit.

### Reihenfolge

Für Rahmen und Figur gilt: Auftrag vor Marke vor Vorgabe des Rechners. Ein Auftrag kann den Rahmen wie heute nur
einschalten. Eine Figur aus dem Auftrag gilt nur, wenn die Marke des Auftrags sie nutzen darf (F8); sonst gilt die
Figur der Marke.

Für die Stimme bleibt die Reihenfolge von heute, mit einer Stufe mehr: Wahl an der Szene, Wahl am Video, Stimme im
Setup, Stimme im Markenprofil, `standard`.

### Ordner

Die Zuordnung Name zu Pfad bleibt im Startskript (`WERKBANK_BILD_WURZELN`, `WERKBANK_CODE_WURZELN`). Das ist eine
Tatsache des Rechners und keine der Marke. Die Marke bekommt Namen aus dieser Liste zugeteilt.

- Der Arbeiter meldet der API die Namen, die er kennt, so wie heute die Stimmen. Nie die Pfade.
- Heute ist jeder nicht leere Name erlaubt. Neu gilt für Namen, die gemeldet und zugeteilt werden, das Muster der
  Figuren (Kleinbuchstaben, Ziffern, Unterstrich, höchstens 30 Zeichen). Die beiden heutigen Namen passen. Einen
  Namen, der nicht passt, meldet der Arbeiter nicht und schreibt das einmal ins Protokoll.
- Die Markenseite bietet alle gemeldeten Namen an, nur die Namen, nie Inhalte (F11). Die API nimmt nur Namen nach dem
  Muster an.
- Der Arbeiter liest für ein Werk nur Ordner, deren Name im Setup der Marke steht **und** den er selbst kennt. Ein
  Name, den der Rechner nicht kennt, zählt nicht.
- Ein Ordner kann mehreren Marken zugeteilt sein.
- Die vier Lesestellen (Abschnitt 6) bekommen die erlaubten Namen übergeben. Die Liste, aus der das Modell wählt, und
  die Prüfung danach nutzen dieselben Namen.
- Wird einer Marke ein Bildordner entzogen, bauen ihre Szenen mit Bildern daraus nicht mehr und melden das. Code aus
  einem entzogenen Ordner bleibt in schon geprüften Szenen stehen, weil er dort als Text liegt.

### Wo es liegt

- Tabelle `marketing.video_setup`: eine Zeile je Marke, Bezug auf `marketing.mandanten`, Bezug der Figur auf die
  Sammlung. Geschrieben wird nur über Funktionen der Datenbank, wie überall im Marketing.
- Eine Marke ohne Zeile hat ein leeres Setup. Dann gelten die Vorgaben der Tabelle oben.
- Die Datenbank prüft beim Speichern, dass die Marke die gewählte Figur nutzen darf.
- Das Löschen einer Marke (`pult_mandant_loeschen`) löscht Tabelle für Tabelle. Die Migration fasst die Funktion
  deshalb neu, auf dem Stand der jeweils letzten Fassung, und löscht Setup und Figuren nach F13. Die Bestätigung vor
  dem Löschen nennt, wie viele andere Marken eine Figur dieser Marke gewählt haben.

## 9. Die Sammlung der Figuren

### Was eine Figur ist

| Feld | Inhalt |
| --- | --- |
| `kennung` | kurzer Name, Kleinbuchstaben, Ziffern, Unterstrich (wie heute der Ordnername) |
| `name` | Anzeigename unter der Figur im Video |
| `besitzer` | die Marke, für die sie entstanden ist; leer nur bei einer Figur aus dem Repository ohne Besitzer |
| `freigegeben` | ja oder nein: für andere Marken wählbar |
| `art` | `mundbilder` (heute die einzige Art, siehe Abschnitt 11) |
| `quelle` | `haus` (Dateien im Repository) oder `ablage` (hochgeladen) |
| `schild` | Text hinter dem Namen, Vorgabe „KI-Figur“; leer heißt kein Schild |
| `nennung` | freiwillig: Zeile, die in die Videobeschreibung gehört (bei Tux die Nennung des Urhebers) |
| `fassung` | Prüfsumme der Bilder; ändert sie sich, holt der Arbeiter die Bilder neu |

Eine Marke darf eine Figur nutzen, wenn sie ihr gehört, wenn die Figur freigegeben ist oder wenn die Figur keinen
Besitzer hat.

### Die heutige Figur

`tux` steht ab Stufe 1 als Figur in der Sammlung: Quelle `haus`, Schild „KI-Figur“, Nennung aus `QUELLE.md`. Die
Migration legt sie ohne Besitzer an, also für alle Marken wählbar. Ein Schritt der Ausroll-Liste trägt die Marke als
Besitzer ein, die der Betreiber nennt, und setzt die Freigabe (F4, F12). Die Bilder bleiben im Repository. So nutzen
alle Marken weiter Tux (Entscheidung 4), und der Betreiber kann die Freigabe auf der Seite dieser Marke zurücknehmen,
sobald die anderen Marken eigene Figuren haben (Entscheidung 2).

Der Unterschied zu den Ordnern ist gewollt: Die Figur ist eine gezeichnete Figur, die jede Marke zeigen darf. Die
Ordner enthalten Material einer Marke und sind deshalb ohne Zuteilung zu.

### Eigene Figuren (Stufe 2, hängt an der Annahme in Abschnitt 3)

- **Entstehen:** Der Betreiber lädt auf der Markenseite drei Bilder hoch (Mund zu, halb offen, offen). Ein einzelnes
  Bild geht auch; dann steht die Figur ohne Mundbewegung. Die Figur gehört der Marke, auf deren Seite sie entsteht.
- **Prüfung beim Hochladen:** nur PNG oder JPG, Größe und Pixelzahl begrenzt wie beim Logo, alle Bilder gleich groß
  und quadratisch. Gespeichert wird neu als 640 × 640 PNG (F10).
- **Ablage:** in der Firmen-Ablage der API in einem eigenen Ordner für Figuren, nie im Repository. Ein echtes Gesicht
  oder eine Figur einer Marke landet so nicht im öffentlichen Code.
- **Weg zum Arbeiter:** Das Setup am Werk nennt Kennung und Fassung. Fehlt dem Arbeiter diese Fassung, holt er die
  Bilder über eine Arbeiter-Route der API und legt sie in einen Zwischenspeicher am PC außerhalb des Repositorys.
  Figuren der Quelle `haus` liest er weiter aus dem Repository.
- **Freigeben:** ein Schalter „Für andere Marken wählbar“ auf der Seite der Marke, der die Figur gehört. Nur dort.
- **Zurücknehmen und Löschen:** Nimmt der Besitzer die Freigabe zurück oder löscht er die Figur, verlieren andere
  Marken sie. Ihr Setup zeigt dann auf nichts Erlaubtes mehr, das Video läuft ohne Figur weiter, und die Markenseite
  dieser Marken sagt das in einem Satz. Vor dem Zurücknehmen nennt die Seite, wie viele andere Marken die Figur
  gerade gewählt haben.
- **Zeichnen lassen:** nicht Teil dieses Entwurfs. Wenn der Betreiber es will, ist es ein eigener Schritt mit Preis
  und eigenem Ja je Figur.

### Wann die Figur feststeht

Die Figur wird wie heute beim Bauen jeder Szene bestimmt. Ändert der Betreiber die Figur einer Marke, während ein Video
entsteht, tragen die noch nicht gebauten Szenen die neue. Wird eine alte Szene neu gebaut, bekommt sie die Figur von
dann. Das ist das Verhalten von heute und bleibt so; eine Figur je Video festzuhalten wäre eine eigene Erweiterung.

## 10. Wo eingestellt wird, und wo die Werte abgeholt werden

### Markenseite

Ein neuer Abschnitt „Video“ im Reiter „Diese Marke“, unter „Unterlagen“. Er gilt für die aktive Marke.

```
Video
  Erklär-Rahmen      (•) an   ( ) aus   ( ) wie der Rechner es vorgibt
  Figur              [ Tux – freigegeben von <erste Marke>   v ]      keine | eigene | freigegebene
  Stimme             [ wie im Markenprofil                    v ]      nur Namen, die der Sprech-Rechner kennt
  Bilder aus         [x] bilder-a   [ ] bilder-b                       nur Namen, die der Rechner gemeldet hat
  Code aus           [ ] code-a
  [ Speichern ]

  Figuren dieser Marke                                                 (Stufe 2)
    Tux        KI-Figur     [x] Für andere Marken wählbar      von 2 anderen Marken gewählt
    [ Neue Figur hochladen ]
```

Hat der Rechner noch nichts gemeldet, sagt die Seite das und bietet keine Namen an. Gespeichert wird wie bei den
anderen Formularen der Markenseite: Die Marke kommt aus dem Einlass, das Formular trägt sie nur zur Gegenprobe.

### Eine Stelle zum Abholen

Zwei Teile, beide neu:

1. **API:** eine Funktion, die das Setup einer Marke auflöst (Vorgaben, Besitz und Freigabe der Figur schon geprüft).
   Sie legt das Ergebnis als Feld `setup` an jedes Werk in `/arbeit`. Dieselbe Funktion steht hinter einer
   Arbeiter-Route, die das Setup einer Marke ohne Werk liefert. Der Hermes-Weg hat in seinen ersten Stufen kein Werk
   in der Datenbank und fragt dort.
2. **PC:** ein Modul in `spaces/marketing/claw`, das aus Marke und geliefertem Setup alle Werte für ein Video macht:
   Aussehen (wie heute aus `marke_fuer` und dem Stilprofil), Rahmen, Dateien der Figur, Stimme, erlaubte Ordner,
   Standard-Skills. Rahmen, Figur, Stimme und Ordner nimmt der Arbeiter nur noch von dort. Für das Aussehen ruft das
   Modul die vorhandenen Funktionen, es schreibt sie nicht neu. Das Werkzeug `auftrag_lesen` des Hermes-Wegs kann
   dasselbe Modul rufen.

Der Behelf aus Abschnitt 6 bleibt in Stufe 1 unberührt im Arbeiter stehen. Er betrifft nur Aussehen, Stil und Fakten.
Das Setup ist immer das der Marke, unter der das Werk liegt, nie das der Marke, deren Aussehen der Behelf leiht. Den
Code des Behelfs zu entfernen ist ein eigener Aufräumschritt, sobald Welle 1c ausgerollt ist.

Damit gilt für beide Wege dieselbe Regel aus dem Skill-Entwurf: Farbe, Schrift, Logo und Stimme kommen von der Marke,
der Skill gibt die Form. Figur, Rahmen und Ordner kommen ebenfalls von der Marke.

Der Einlass für die Arbeiter-Route ist der vorhandene Schlüssel der Arbeiter. Die Marke kommt dort als Angabe des
Aufrufers. Das ist vertretbar, weil hinter dem Schlüssel nur eigene Programme am PC stehen und die Route nur liest.
Eine Marke aus dem Text eines Sprachmodells darf dort nie ankommen; im Hermes-Weg setzt das Werkzeug sie aus dem Lauf.

Nachtrag aus der Fix-Welle (16.12.), Verhalten am PC und Hinweise:

- Ein Setup, das sich nicht lesen lässt, schließt, es öffnet nicht. „Kein Setup, wie heute“ gilt nur, wenn 117 in der
  Datenbank fehlt (Status 200 mit `{"setup": null}`); auch ein 404 schließt (Nachtrag 16.12.: ein fremder Dienst, ein
  Proxy oder eine falsche Basisadresse antworten ebenso, die API mit der Route wird deshalb vor dem PC ausgerollt).
  Jeder andere Fehler ergibt das Zeichen `nicht_lesbar`; der PC nimmt dann keine
  Ordner, keine Figur und keine Stimme aus dem Setup und setzt den Hinweis `setup_nicht_lesbar`. Das Werk wartet.
- Die Vorgabe-Figur des Rechners und eine Figur aus dem Auftrag gelten nur, wenn die Marke sie nutzen darf. Dafür
  liefert das Setup das Feld `figuren_gesperrt`: die Figuren des Hauses, die diese Marke nicht nutzen darf, nach
  derselben Regel wie beim Speichern, nie eine hochgeladene Figur und nie ein Besitzer. Eine Figur, die die Datenbank
  nicht kennt, bleibt nutzbar wie heute. Darf die Marke ihre gewählte Figur nicht mehr nutzen, läuft das Video ohne
  Figur.
- Ist die gewählte Stimme eine Stimme des Kontos, die der PC nicht mehr meldet, trägt das Setup den Hinweis
  `stimme_nicht_gemeldet`; die Seite nennt ihn, das Video wartet, bis eine andere gewählt ist. Speichern nimmt die
  unveränderte Stimme weiter an, eine neue Wahl muss gemeldet sein.
- Stimmen des Kontos spricht nur der direkte Weg. Über den Sprech-Dienst gilt eine solche Wahl als unbekannt, und die
  Szene wartet.

## 11. Die offene Annahme zum Avatar, und was die Alternativen ändern

Stufe 2 baut auf der Annahme, dass eine Figur aus drei Mundbildern besteht. Der Betreiber hat das nicht bestätigt.
Gefragt hat er nach seinem eigenen Gesicht und dabei an einen Avatar mit echter Bewegung gedacht (Entscheidung 6).

| Art | Was gespeichert wird | Kosten | Was sich an der Sammlung ändert |
| --- | --- | --- | --- |
| **Mundbilder** (Annahme) | 1 oder 3 Bilder je Figur | keine | nichts, das ist Stufe 2 |
| **Bewegungsclips** | zum Standbild einige kurze Clips je Figur (zeigen, nicken, winken), einmal erzeugt | einmal je Figur, über Higgsfield, mit Ja des Betreibers | neue Art `clips`; Videodateien statt nur Bilder, also größere Ablage und größerer Zwischenspeicher; der Rahmen braucht ein Videoelement; der Mund steht während eines Clips still |
| **Sprechender Avatar** | ein Bild oder kurzer Film der Person, dazu Kennung beim Dienst und ein Vermerk über die Einwilligung der Person | je Szene, über einen fremden Dienst oder eine eigene Grafikkarte | neue Art `sprechend`; die Figur ist kein Bildsatz mehr, sondern ein Auftrag je Szene; dazu gehören Tagesgrenze, Preis vor dem Lauf, Warten auf den Dienst und ein Rückfall, wenn er ausfällt |

Das Feld `art` ist dafür da. Besitzer, Freigabe, Schild und Nennung gelten für jede Art gleich. Stufe 1 und das Setup
ändern sich bei keiner der Alternativen. Für den sprechenden Avatar ist Stufe 2 trotzdem nützlich: Solange er nicht
gebaut ist, kann dasselbe Gesicht als Mundbilder laufen.

Für später vorgemerkt (Entscheidung 5): Avatar mit dem Gesicht des Betreibers. Als Mundbilder bräuchte er drei Fotos
bei fester Kamera und gleichem Licht. Dafür muss das Schild je Figur einstellbar sein (Feld `schild`), und die Bilder
dürfen nie im Repository liegen (Ablage in Stufe 2).

## 12. Stufen

**Stufe 1: Setup als Daten.** Tabellen für Setup und Figuren (Migration 117), `tux` als Figur in der Sammlung,
Abschnitt „Video“ auf der Markenseite ohne den Teil „Figuren dieser Marke“, Meldung der Ordner-Namen, Feld `setup` am
Werk und Arbeiter-Route, Modul am PC, Arbeiter und die vier Lesestellen der Ordner stellen um, der Arbeiter meldet die
Figur je Clip (F15). Danach lassen sich Rahmen, Figur (aus den vorhandenen), Stimme und Ordner je Marke einstellen.

**Stufe 2: Eigene Figuren.** Hochladen, Ablage, Weg zum Arbeiter, Freigeben, Zurücknehmen, Löschen, Anzeige der
Nennung am fertigen Video. Baut auf der Annahme in Abschnitt 3 und wartet auf das Wort des Betreibers dazu.

**Später, nicht geplant:** Bewegungsclips, sprechender Avatar, Zeichnen von Mundbildern, Stimmen mit Besitzer.

## 13. Übergang

- Der Arbeiter erkennt am Feld `setup`, ob die API das Setup schon kennt. Fehlt das Feld, arbeitet er genau wie heute
  aus der Umgebung. API und Arbeiter können deshalb nacheinander ausgerollt werden.
- Liefert die API das Feld, gelten für Ordner nur noch die Namen aus dem Setup (F3). Damit laufende Videoreihen ihre
  Bildschirm- und Code-Folien behalten, bekommen die Marken, die der Betreiber nennt, beim Ausrollen die heutigen
  Ordner-Namen eingetragen, bevor die API das Setup ausliefert. Im selben Schritt bekommt die heutige Figur ihren
  Besitzer (F12). Das ist ein Schritt der Ausroll-Liste mit eigenem Ja. Seit Welle 1c entstehen Videos unter der
  aktiven Marke; welche Marken das für die laufenden Reihen sind, prüft dieser Schritt an den Werken der letzten
  Wochen, nicht aus dem Gedächtnis.
- `WERKBANK_ERKLAER` und `WERKBANK_FIGUR` bleiben als Vorgabe des Rechners. `WERKBANK_BILD_WURZELN` und
  `WERKBANK_CODE_WURZELN` bleiben als Zuordnung Name zu Pfad. Aus dem Startskript verschwindet nichts.
- Eine zweite Stimme trägt weiter nur der Betreiber am Sprech-Rechner ein. Die Stimme im Setup wird gegen die Namen
  geprüft, die der Sprech-Rechner gemeldet hat. Die Liste `MARKETING_STIMMEN` an der API bleibt: Gegen sie löst
  `/arbeit` weiter das Feld „Stimme“ im Markenprofil auf, und Reels und Podcast nutzen sie.

## 14. Abhängigkeiten

- **Welle 1c** (im Bau, Claim `cc-orga-1c-bau`) ändert `erklaer_rahmen` im Arbeiter, in `api/werkbank.py` die Abfrage
  hinter `_video_werk_json` (neues Feld `mandant_name`) und den Eintrag des Behelfs im Startskript. Stufe 1 ändert
  `erklaer_rahmen`, in derselben Datei der API die Route `arbeit()` und dasselbe Startskript. Sie wird deshalb erst auf
  dem Stand nach Welle 1c gebaut.
- **Welle 1b** (nicht ausgerollt): Ohne sie zeigt Marketing in der App keine zweite Marke. Die Markenseite kennt die
  aktive Marke dann nur über die Firmenwahl im Kopf. Der Abschnitt „Video“ funktioniert in beiden Fällen.
- **Video-Skills und Hermes-Regie** (im Bau, Claim `cc-video-skills`): Der Hermes-Weg ändert `spaces/marketing` nicht.
  Er ruft später das Modul am PC und die Arbeiter-Route. Das Feld `skill` und der Wechsel weg von der Zuordnungsdatei
  sind mit jener Arbeit abzustimmen.
- **Unterlagen als Stilvorlage** (`cc-unterlagen-stil`): Das Kästchen „Avatar“ bleibt unberührt (F9).

## 15. Grenzen und Risiken

- Freigegeben heißt: für alle eingerichteten Marken. Heute gehören alle Marken demselben Betreiber. Kommen Marken
  fremder Kunden dazu, muss die Freigabe auf die Marken desselben Dachs begrenzt werden.
- Ordner (berichtigt 16.12., F11 gilt nicht mehr): Die Markenseite teilt keine Ordner zu, sie zeigt nur die
  zugeteilten an. Zuteilen kann nur der Betreiber, siehe unten „Marken sehen einander nicht“.
- Die Datenbank kann nicht prüfen, ob ein Ordner-Name am Rechner existiert. Das prüft nur der Arbeiter.
- Stimmen haben keinen Besitzer. Eine geklonte Stimme einer Person kann jede Marke wählen.
- **Bekannte Grenze, nicht gelöst (Nachtrag 16.12.):** Jede Marke sieht in der Auswahl die Namen aller Stimmen des
  Kontos. So hat es der Betreiber verlangt („die ganzen Stimmen … auf der Markenseite auswählen“), und heute gehören
  alle Marken ihm. Die Namen vergibt das Konto aber frei. Heißt eine Stimme nach einer Marke oder nach der Person
  dahinter, erfährt eine andere Marke genau das, was „Marken sehen einander nicht“ ausschließt. Regel bis dahin:
  Stimmen im Konto nie nach Marke oder Person benennen. Bevor eine Marke dazukommt, die nicht dem Betreiber gehört,
  braucht die Auswahl ein Marken-Feld je Stimme mit derselben Sichtbarkeit wie bei den Skills.
- **Marken sehen einander nicht (Vorgabe der Koordination, 16.12.):** Eine Marke erfährt über eine fremde Figur nur,
  dass sie freigegeben ist (`eigen: false`), nie die Kennung der Besitzer-Marke. Skills sieht und setzt sie nur, wenn
  sie der Marke gehören oder allgemein sind. Ordner sieht sie nur, wenn sie ihr zugeteilt sind; zuteilen und
  abwählen kann nur der Betreiber an der Datenbank (`video_setup_ordner_zuteilen`), eine Seite dafür fehlt. Zwei
  bekannte Grenzen bleiben stehen: Kennungen von Figuren sind über alle Marken eindeutig, eine Marke, die `eule_2`
  bekommt, weiß also, dass es irgendwo `eule` gibt (ohne die Marke). Und wer eine Figur freigibt, sieht, von wie
  vielen Marken sie gewählt ist, nicht von welchen; das ist gewollt.
- **`allgemein` ist ein reservierter Name.** In der Meldung der Skills steht `allgemein` für „Skill für alle Marken“.
  Eine Marke darf deshalb nie diese Kennung tragen: 117 sperrt sie an der Tabelle der Marken, und `verify_117` prüft
  es.
- **Bekannte Grenze, Folgepunkt:** Richtet jemand nach 117 eine Marke mit der Kennung `allgemein` ein (oder mit einem
  Namen, aus dem diese Kennung entsteht), läuft die vorhandene Einrichtung in die Sperre. Der Betreiber sieht dann
  eine Ablehnung (422) mit der ersten Zeile des Datenbank-Fehlers statt eines deutschen Satzes; sichtbar ist das nur
  mit dem Schlüssel der Markenseite. Ein eigener Satz dafür gehört in `api/pult.py` und ist nicht Teil dieser Arbeit.
- **Bekannte Grenze, Folgepunkt (besteht schon vor dieser Arbeit):** Ein Logo wird so abgelegt, wie es hochgeladen
  wurde. Aufnahmedaten eines Fotos, auch ein Ort, bleiben in der Datei. Figuren schreibt diese Arbeit dagegen neu,
  ohne Aufnahmedaten. Bis das für Logos nachgezogen ist: als Logo nur Grafiken hochladen, keine Fotos.
- Zwischen dem Ausliefern des Setups und dem Eintragen der Ordner hätte eine Marke keine Bildschirm- und Code-Folien.
  Der Übergang legt die Reihenfolge deshalb fest (Abschnitt 13).
- Die Namen der Ordner und Stimmen hält die API nur im Speicher, wie heute die Stimmen. Nach einem Neustart der API
  ist die Auswahl leer, bis der Arbeiter wieder meldet. Gespeicherte Einstellungen bleiben.
- Ein Video kann mitten im Entstehen die Figur wechseln (Abschnitt 9).
- Die Nennung für Tux bleibt bis Stufe 2 eine Sache der Dokumentation.

## 16. Fragen an den Betreiber

1. Gilt die Annahme „Figur aus drei Mundbildern, hochgeladen“ für Stufe 2, oder soll Stufe 2 warten, bis der Avatar
   mit Bewegung möglich ist?
2. Soll Stufe 1 jetzt geplant werden, oder wartet das ganze Setup je Marke?
3. Bleibt Tux für die anderen Marken freigegeben, bis sie eigene Figuren haben (F4)?
4. Reicht „für alle Marken freigegeben“, oder willst du je Marke freigeben (F5)?
5. Soll das Kästchen „Avatar“ an den Unterlagen bleiben, obwohl Figuren nur aus der Sammlung kommen (F9)?
6. Welche Marke besitzt die heutige Figur, und welche Marken bekommen beim Ausrollen die heutigen Bild- und
   Code-Ordner (F12)? Die Antwort steht nur in der Ausroll-Liste, nicht im Repository.

## 16a. Nachtrag 16.12., 14:08: Worte des Betreibers und was sie ändern

Der Betreiber hat über die Koordination geantwortet und ist danach wieder weg. Wo dieser Nachtrag dem Text oben
widerspricht, gilt der Nachtrag.

### Seine Worte

- N1. „Für die Testvideos, ich will die ganzen Stimmen von ElevenLabs, die zur Verfügung stehen, auf der Markenseite
  auswählen können. Ich möchte den Foliensatz auswählen können, der verwendet wird. Ich möchte die Stimme auswählen
  können, die verwendet wird. Und ich möchte eine kleine Hörprobe, damit ich weiß, wie sie klingt.“ (sinngemäß
  geglättet: er sagte „11 Labs“ und „Examen“)
- N2. „Avatar je Marke erstellbar. Auch an der Marke drin. Und über den Agent natürlich. Und am Anfang nehmen wir jetzt
  aber für alle mal Tux.“
- N3. „Ich bin jetzt weg und kann dann erst später wieder entscheiden. Das heißt, so weit wie es geht, aufbauen,
  durchprüfen und mich mit den Ergebnissen dann überraschen.“

Damit sind die Fragen 2 und 3 aus Abschnitt 16 beantwortet: Es wird gebaut, und Tux gilt am Anfang für alle. Frage 1
ist halb beantwortet: Eigene Figuren je Marke sind gewollt und werden gebaut. Dass eine Figur aus drei Mundbildern
besteht, bleibt die Annahme der Koordination.

### Stimme: alle Stimmen des Kontos, mit Hörprobe

- Die Liste holt der Dienst, der den Schlüssel schon hat: der Arbeiter am PC. Er fragt die Stimmenliste des Kontos ab
  (`GET /v2/voices`, seitenweise, höchstens 500 Stimmen) und meldet der API je Stimme: Kennung, Name, Art, Sprache und
  die Adresse der fertigen Vorschau. Der Schlüssel verlässt den PC nicht.
- **Hörprobe:** Die Stimmenliste von ElevenLabs liefert je Stimme eine fertige Vorschau (`preview_url`, geprüft in der
  Dokumentation am 16.12.). Die wird gespielt, das kostet nichts. Eine eigens erzeugte Hörprobe wäre ein bezahlter
  Aufruf; sie wird nicht gebaut.
- Die Markenseite lädt nichts von fremden Adressen (ihre Regel `media-src 'self'` bleibt). Die API holt die Vorschau
  und reicht sie durch. Sie nimmt die Adresse nur aus der gemeldeten Liste, nie aus der Anfrage, nur `https` und nur
  von erlaubten Rechnern (Vorgabe: der Speicher, auf dem ElevenLabs die Vorschauen ablegt; einstellbar). Hat eine
  Stimme keine Vorschau oder liegt sie woanders, steht an der Stimme „keine Hörprobe“.
- Im Setup steht die Stimme als Kennung des Kontos. Namen aus dem Startskript (`standard` und eingetragene) gelten
  weiter wie heute. F6 bleibt: Kennt der Sprech-Rechner die gewählte Stimme nicht mehr, wartet die Szene.
- F16 (mein Vorschlag). Heute gehen nur Namen an die API, nie Stimmen-Kennungen. Für Stimmen des Kontos gehen die
  Kennungen an die API und in die eigene Datenbank, weil die Seite sie sonst nicht anbieten kann. Sie sind kein
  Geheimnis (sie stehen in der öffentlichen Vorschau-Adresse), aber sie kommen nie ins Repository.
- F17 (mein Vorschlag). Gemeldete Stimmen, Ordner-Namen und Foliensätze liegen in der Datenbank, nicht mehr nur im
  Speicher der API. So bleibt die Auswahl nach einem Neustart da, und die Datenbank kann eine Wahl prüfen.

### Foliensatz

- Das Feld `rahmen` aus Abschnitt 8 wird zu `foliensatz`. Zur Wahl stehen die beiden Foliensätze des Hauses,
  `standard` (schlicht) und `erklaer` (Erklär-Rahmen mit Figur), und jeder freigegebene Skill, den der PC meldet (Name,
  Format, wozu er führt). Ohne Wahl gilt die Vorgabe des Rechners.
- Die Werkbank kann heute nur die beiden Foliensätze des Hauses. Ist ein Skill gewählt, baut sie mit der Vorgabe des
  Rechners weiter; die Markenseite sagt das an der Auswahl.
- Für den Hermes-Weg gilt die Reihenfolge aus dem Skill-Entwurf (Auftrag, Foliensatz der Marke, Stilblatt des
  zugeordneten Skills, heutiges Aussehen). Ein Foliensatz des Hauses heißt dort: Die Marke gibt kein Stilblatt vor.
  `standard` und `erklaer` sind als Skill-Namen gesperrt.
- F7 gilt weiter: Farbe, Schrift und Logo der Marke gewinnen auch gegen einen gewählten Foliensatz.

### Avatar

- Eigene Figuren je Marke (Stufe 2) werden jetzt mitgebaut: Hochladen auf der Markenseite, Ablage außerhalb des
  Repositorys, Freigeben, Zurücknehmen, Löschen, Weg der Bilder zum Arbeiter.
- **Über den Agenten:** Die Regie des Hermes-Wegs bekommt laut Skill-Entwurf ein Werkzeug `figur_vorschlagen`. Es legt
  einen Vorschlag ab (Beschreibung, wozu, geschätzter Preis) und bestellt nichts. Diese Arbeit liefert dafür die Route
  und die Anzeige: Vorschläge stehen auf der Markenseite unter „Figuren dieser Marke“. Der Betreiber lädt dazu Bilder
  hoch oder verwirft den Vorschlag. Das Zeichnen durch ein Bildmodell bleibt ungebaut (Kosten, eigenes Ja).
- Am Anfang gilt Tux für alle Marken (N2). Das deckt sich mit F4.

### Zuschnitt des Baus

Welle 1c ändert gerade `api/werkbank.py`, `workers/werkbank_arbeiter.py`, das Startskript und deren Tests. Diese
Dateien fasst der Bau nicht an. Er liefert alles, was daneben steht:

- **Paket A:** Migration 117 mit Tests gegen eine Wegwerf-Datenbank.
- **Paket B:** Routen der API in einer neuen Datei (Pult, Arbeiter, Durchreichen der Hörprobe).
- **Paket C:** Abschnitt „Video“ der Markenseite.
- **Paket D:** Module am PC (Werte einer Marke, Figuren-Zwischenspeicher, Stimmenliste des Kontos gegen ein
  nachgebautes ElevenLabs) und die Übergabe der erlaubten Ordner in den Lesestellen.
- **Anschluss, später:** wenige Zeilen in den drei Dateien von Welle 1c (Feld `setup` in `arbeit()`, Aufrufe des
  Moduls im Arbeiter, nichts am Startskript außer einem Kommentar). Erst wenn Welle 1c auf master liegt. Bis dahin
  ändert sich an keinem laufenden Video etwas, auch nicht nach einem Ausrollen der Pakete A bis D.

Gesperrt bleibt: Ausrollen, Neustart, Migration an der echten Datenbank, Merge, jeder Aufruf von ElevenLabs oder
Higgsfield.

### Wo die Routen hängen (Nachtrag aus dem Bau, 16.12.)

Die Routen des Video-Setups hängen nicht in `api/server.py`, sondern am Ende von `api/marke.py` an den zwei Routern,
die `server.py` schon einbindet. Das ist Absicht und kein Versehen:

- `api/server.py` und `api/video.py` gehören während dieses Baus einer anderen laufenden Arbeit (Claim
  `cc-messbarkeit` in der Arbeitsliste). Ein vorhandener Wächter,
  `tests/test_migration_112.py::test_kein_video_py_server_py`, hält das fest. Dieser Bau ändert beide Dateien nicht.
- Folge für die Pfade: Die Routen der Markenseite liegen unter `/api/pult/video-setup/…`. Die Routen der Arbeiter
  liegen unter `/api/marke/arbeiter/video-setup/…` (`konto-stimmen`, `ordner`, `foliensaetze`, `figur-vorschlag`,
  `figuren/{kennung}/{bild}`, `marke/{mandant}`, `marke/{mandant}/skill`) und nicht, wie zuerst geplant, unter
  `/api/werkbank/arbeiter/…`.
- Das Präfix `/api/marke/arbeiter/` ist in `server.py` vom allgemeinen Schlüssel der API ausgenommen. Der Schlüssel
  der Arbeiter, den jede Route selbst prüft, ist dort der einzige Schutz. Deshalb gibt es je Route einen Test (ohne
  Schlüssel, falscher Schlüssel) und einen Test über alle Routen unter dem Präfix, der scheitert, wenn eine neue
  Route ohne diese Prüfung dazukommt.
- Wer die Routen später nach `server.py` umziehen will: erst wenn der fremde Claim zu ist, und dann mit dem Wächter
  in `test_migration_112` zusammen. Aufrufer am PC rufen die Funktionen aus `claw/video_setup.py`, nicht die Pfade;
  ein Umzug ändert deshalb nur dieses eine Modul.

### Noch offen für den Betreiber

- Fragen 4, 5 und 6 aus Abschnitt 16.
- Ist ein Feld „Foliensatz“ richtig, das den Erklär-Rahmen einschließt, oder will er Rahmen und Foliensatz getrennt
  wählen?
- Dürfen Stimmen-Kennungen des Kontos in der eigenen Datenbank liegen (F16)?

## 17. Was dem Bauenden bleibt

- Namen der Datenbank-Funktionen, der Routen und des Moduls am PC.
- Die genauen Grenzen beim Hochladen (Bytes, Pixel), angelehnt an das Logo.
- Ort und Aufräumen des Zwischenspeichers für Figuren am PC.
- Wie die Meldung der Ordner-Namen mit der Meldung der Stimmen zusammengeht (eine Route oder zwei).
- Die Sätze der Markenseite, deutsch und englisch.

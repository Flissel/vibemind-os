# Geschäftsdaten → Rowboat

Nächtlicher Lauf (`lauf.py`), der sales-claw und Marketing nur lesend abfragt und je Firma Steckbriefe,
Newsletter-Archiv und Wochenbild unter `knowledge/companys/<Firma>/` ablegt.
Plan: `docs/superpowers/plans/2026-10-26-rowboat-zentrale-teil-b-geschaeftsdaten.md`.

Auf `offload-vm` läuft er über `rowboat-geschaeftsdaten.timer` (02:30 Berlin) als
`rowboat-geschaeftsdaten.service` (`deploy/`). Status steht in `~/rowboat-geschaeftsdaten/stand.json`
und im Journal (`journalctl -u rowboat-geschaeftsdaten -n 50`).

## Verbindungen im Rowboat-Graph

Rowboat zieht Kanten nur aus `[[Wiki-Links]]` (Text oder Frontmatter), nicht aus Ordnern. Damit kein
Steckbrief lose im Graph hängt, legt der Lauf je Firma unter `Bereiche/` eine Übersicht pro Ordner von
`Kontakte/` an (`bAV.md`, …, `Ohne Bereich.md`, `Archiv.md`) plus `Bereiche/_overview.md`:

- Steckbrief: `parent: "[[companys/<Firma>/Bereiche/<Hauptbereich>]]"`, weitere Bereiche als
  `weitere_bereiche: "[[…]], [[…]]"`.
- Bereichs-Übersicht → `parent` auf `Bereiche/_overview`; diese → `parent` auf `companys/<Firma>/Marke`,
  falls die Notiz existiert.
- Übersichten enthalten nur Bereichsnamen und Zahlen (keine Personendaten, kein Datum), Schlüssel
  `uebersicht:<Ordner>`. Wird ein Bereich leer, entfernt der Lauf seine Übersicht – zuletzt, nach
  Datenschutz-Löschungen und Umzügen, und ohne den Massen-Wächter zu zählen.
- Vom Lauf archivierte Steckbriefe verweisen auf `Bereiche/Archiv`; die Übersicht dazu entsteht aus dem
  Bestand, nach einer frischen Archivierung also spätestens in der nächsten Nacht.

## Runbook: Lauf von Hand, auch mit Freigabe des Massen-Wächters

`systemctl start rowboat-geschaeftsdaten` reicht keine Optionen durch. Für einen Handlauf startest du
dasselbe Programm mit derselben Umgebung wie die Einheit: Benutzer `debian`, Arbeitsordner `/home/debian`,
keine Umgebungsvariablen (es gelten die Vorgaben in `lauf.py`). Vorher prüfen, dass der Dienst nicht
gerade läuft (`systemctl is-active rowboat-geschaeftsdaten` ergibt `inactive`).

```sh
# 1. Erst trocken: zeigt die Zählungen, schreibt nichts (auch kein stand.json)
sudo -u debian -H sh -c 'cd /home/debian && /usr/bin/python3 /home/debian/marketing-os/spaces/rowboat/geschaeftsdaten/lauf.py --trocken --massen-ok VibeMind'

# 2. Dann echt, nur für diesen einen Lauf freigegeben
sudo -u debian -H sh -c 'cd /home/debian && /usr/bin/python3 /home/debian/marketing-os/spaces/rowboat/geschaeftsdaten/lauf.py --massen-ok VibeMind'
```

- `--massen-ok <Firma>` (Ordnername unter `companys/`, Groß-/Kleinschreibung egal, mehrfach möglich)
  lässt die Archivierungen dieser Firma trotz Massen-Wächter (mehr als 20 % und mehr als 5 Steckbriefe auf
  einmal) **nur in diesem Lauf** durch. Der nächste Timer-Lauf schützt wieder.
- Die Obergrenze von 15 Löschungen je Lauf gilt weiter. Größere Mengen verteilen sich deshalb über
  mehrere Läufe. Die Freigabe muss dann bei jedem Handlauf erneut gegeben werden, bis
  `stand.json` für die Firma `zurueckgestellt: 0` zeigt.
- Vorher klären, warum so viele Kontakte fehlen (Laden ohne Sichten? leere Quelle?). Der Wächter
  stoppt genau solche Fehler.

## Stündlich: Post und Termine

`stuendlich.py` läuft jede Stunde zur Minute 5 (`rowboat-post-termine.timer`) und hält zwei Dinge frisch,
damit sie nicht bis zur Nacht warten müssen:

- die Termin-Notizen unter `companys/<Firma>/Termine/` samt `_overview` (wie der Nachtlauf, aus denselben
  Ereignissen und Steckbrief-Pfaden),
- die Post-Notizen `Post/_overview.md` und `Post/Zu beantworten.md` (offene Mails der sales-ui; ohne
  Stichtag `POST_AUFRAEUMEN_AB` in `~/sales-claw/.env` gilt nichts als offen und es wird keine Post gelesen).

**Was der Lauf nicht tut:** Er löscht, archiviert und verschiebt nie. Eine abgesagte oder verschwundene
Termin-Notiz, die Notiz eines gesperrten Kontakts und die alte Datei eines Termins mit neuem Pfad bleiben
bis zur nächsten Nacht liegen; das erledigt allein der Nachtlauf (mit Obergrenze und Massen-Wächter). Er
schreibt nur bei inhaltlicher Änderung, legt keine `stand.json` an (die gehört dem Nachtlauf) und
protokolliert nur Zählungen. Steckbrief-Links in der Post-Notiz gibt es nur für Absender, die im Laden
`sales` ein Steckbrief-Kontakt sind.

**Gemeinsame Sperre:** Beide Läufe nehmen `flock` auf `/home/debian/rowboat-geschaeftsdaten/lauf.lock`
(überschreibbar mit `GESCHAEFTSDATEN_SPERRE`). Ist sie belegt, setzt die Stunde aus
(„Geschaeftsdaten-Lauf aktiv, Stunde ausgesetzt“, Exit 0); der Nachtlauf wartet bis zu 10 Minuten, danach
Exit 1 und `stand.json` mit `fehler: "Sperre"`. Die Sperre fällt mit dem Prozess weg.

**Befehle:**

```sh
# Trocken: zeigt die Zählungen, schreibt nichts
sudo -u debian -H sh -c 'cd /home/debian && /usr/bin/python3 /home/debian/marketing-os/spaces/rowboat/geschaeftsdaten/stuendlich.py --trocken'
# Sofort eine Stunde laufen lassen
sudo systemctl start rowboat-post-termine
# Protokoll
journalctl -u rowboat-post-termine -n 50 --no-pager
systemctl list-timers rowboat-post-termine.timer
```

Exit-Codes: 0 ok oder ausgesetzt; 1 Teilerfolg oder Konfig-Fehler; 2 DB-Fehler vor jedem Schreiben.

**Einrichten:** Die Einheiten aus `deploy/` nach `/etc/systemd/system/` kopieren, dann
`sudo systemctl daemon-reload && sudo systemctl enable --now rowboat-post-termine.timer`. Der Timer hat
`Persistent=false`: verpasste Stunden werden nicht nachgeholt.

**Rückweg:** `sudo systemctl disable --now rowboat-post-termine.timer`. Die Notizen bleiben stehen; den
Termin-Teil pflegt weiter der Nachtlauf. `Post/_overview.md` und `Post/Zu beantworten.md` kann man dann von
Hand löschen (eigene Notizen erkennt man an `erzeugt_von: rowboat-geschaeftsdaten`).

## Alle zehn Minuten: Mitschriften

`mitschriften.py` (`rowboat-mitschriften.timer`, ab Minute 2 alle zehn Minuten) liest die freigegebenen
Mitschriften aus `sales.rowboat_mitschriften` und schreibt sie als Notizen nach
`Mitschriften/<Art>/<JJJJ-MM-TT> <Titel>.md`. Was freigegeben ist, entscheidet allein sales-claw. Haben zwei
denselben Namen, bekommt die spätere ihre Kennung dazu: `… (1a2b3c4d).md`.

**Schalter:** `ROWBOAT_MITSCHRIFTEN=an` in `~/sales-claw/.env`. Ohne ihn liest und ändert der Lauf nichts, auch
nicht mit `--trocken`. Ein Kommentar dahinter (`an # seit heute`) stört nicht. Die Probe zählt sonst wie der
echte Lauf und meldet auch eine fremde `.gitignore`.

**Was der Lauf anfasst:** nur Dateien mit `erzeugt_von: rowboat-mitschriften` im Kopf. Änderungen von Hand setzt
er zurück. Steht am Ziel eine andere Datei, bleibt sie, die Mitschrift fehlt dort und der Lauf endet mit Exit 1.
`Mitschriften/Anmerkungen/` gehört dem Betreiber und wird nie gelesen; eine Art dieses Namens landet in
`Anmerkungen (Art)/`.

**Herausgezogene Notizen:** Verschiebt jemand eine Mitschrift aus `Mitschriften/` in einen anderen Ordner, lässt der
Lauf sie dort in Ruhe und legt die Notiz am alten Ort neu an. Ist die Mitschrift nicht mehr freigegeben:

- In Ordnern, die der Zentrale gehören, entfernt er auch diese Kopie, samt allem, was jemand darin ergänzt hat.
  Eigenes gehört deshalb in „Anmerkung schreiben“. Steht `erzeugt_von` nicht gleich in der ersten Zeile des Kopfes,
  könnte es eine eigene Notiz mit einem Zitat sein: Dann meldet er sie nur (Exit 1).
- In Ordnern, die dem PC gehören (etwa `Projects/`), meldet er sie nur (Exit 1). Löschen muss man sie am PC, sonst
  spielt der Wissens-Spiegel sie zurück.
- In `Mitschriften/Anmerkungen/` bleibt sie unbemerkt liegen. Auf Löschwunsch dort von Hand nachsehen.

Außerhalb von `Mitschriften/` hält Rowboats Versionsgeschichte die Notiz fest, auch nach dem Löschen.

**Reihenfolge:**

1. Entfernen, ohne Obergrenze: Notizen, deren Mitschrift nicht mehr freigegeben ist, dazu eigene Doppel und die
   Kopien des Wissens-Spiegels (`… (Konflikt …).md` und unter `_konflikte/`), dazu herausgezogene Notizen.
2. `Mitschriften/` in `knowledge/.gitignore` eintragen, in jeder Tiefe, und `Mitschriften/.gitignore` mit der
   einen Zeile `*` anlegen. Gelingt eins davon nicht, schreibt der Lauf nichts und endet mit Exit 1; entfernt hat er
   trotzdem. Die zweite Datei hält auch, wenn älterer Code die erste neu schreibt, und kommt mit dem Spiegel an den PC.
3. Höchstens fünf Umzüge (neue Art, neuer Titel); der Rest folgt im nächsten Lauf.
4. Schreiben, nur bei Änderung.

**`.gitignore` ist fremd:** Enthält `Mitschriften/.gitignore` etwas anderes als `*`, diese Datei löschen; der nächste
Lauf legt sie neu an. In `knowledge/.gitignore` ändert er nur einen eigenen Block. Gehört sie jemand anderem, diese
zwei Zeilen ans Ende setzen; der nächste Lauf füllt den Block:

```
# rowboat-geschaeftsdaten: Anfang
# rowboat-geschaeftsdaten: Ende
```

**Der Wissens-Spiegel hält an** (`Abbruch vor jeder Aenderung: … Loeschungen` in `logs/rowboat/wissens_spiegel.log`):
Er stoppt ganz, wenn auf einmal mehr als 20 Dateien oder mehr als ein Zehntel aller Dateien verschwinden, etwa nach
dem Löschen vieler Mitschriften in Sales. Die Grenze schützt alle Notizen und bleibt. Handgriff:

1. Prüfen, dass der Lauf auf der Zentrale fertig ist (`entfernt=…` im Protokoll).
2. Am PC im Explorer, nicht in Rowboat, in `~/.rowboat/knowledge/Mitschriften/` alles löschen **außer
   `Anmerkungen/` und `.gitignore`**. Rowboat legt Gelöschtes nur in `~/.rowboat/.trash/` ab. Danach diesen Ordner
   und den Papierkorb von Windows leeren; in beiden kann auch anderes liegen, vorher durchsehen.
3. Der nächste Spiegellauf hat nichts mehr zu löschen und holt die noch freigegebenen Notizen von der Zentrale zurück.

**Einrichten:** Die Reihenfolge für alle Teile steht allein im Runbook von sales-claw (`docs/03_RUNBOOK.md`, Abschnitt
„Mitschriften in Rowboat“). Ihr folgen, nicht der Reihenfolge hier. **Vor der ersten Notiz** müssen Rowboat-Kern
(Zentrale und PC), Marketing-Arbeiter und Wissensprüfung auf dem neuen Stand sein, sonst lesen deren Läufe die
Mitschriften mit.

Die Befehle für diesen Teil:

- **Leserecht:** `db/rowboat_leser.sql` erneut einspielen, danach `db/verify_rowboat_leser.sql`; der Befehl steht
  jeweils oben in der Datei. Die Tabelle aus sales-claw muss es da schon geben.
- **Trockener Lauf** (zählt nur, braucht den Schalter):
  ```sh
  sudo -u debian -H sh -c 'cd /home/debian && /usr/bin/python3 /home/debian/marketing-os/spaces/rowboat/geschaeftsdaten/mitschriften.py --trocken'
  ```
- **Zeitgeber:** `deploy/rowboat-mitschriften.service` und `.timer` nach `/etc/systemd/system/` kopieren, dann
  `sudo systemctl daemon-reload && sudo systemctl enable --now rowboat-mitschriften.timer`.
- **Protokoll:** `journalctl -u rowboat-mitschriften -n 50 --no-pager`

Exit-Codes: 0 ok, ausgeschaltet oder Sperre nach 60 Sekunden noch belegt; 1 Abweichung oder Konfig-Fehler;
2 DB-Fehler (auch: Tabelle fehlt oder eine Zeile ist unlesbar), nichts geändert.

**Rückweg:** `sudo systemctl disable --now rowboat-mitschriften.timer`. Die Notizen bleiben stehen und werden dann
auch nicht mehr entfernt, wenn eine Mitschrift gelöscht oder jemand gesperrt wird. Beim Abschalten auf Dauer deshalb
die Notizen unter `Mitschriften/` von Hand löschen, ohne `Mitschriften/Anmerkungen/` und `Mitschriften/.gitignore`, und
zwar auf der Zentrale und am PC, sonst hält der Spiegel an.

**Den Code zurücknehmen:** vorher den Zeitgeber abschalten (oben) und in `~/rowboat-data/knowledge/.gitignore` eine
eigene Zeile `Mitschriften/` über den Block setzen. Der ältere stündliche Lauf schreibt den Block ohne sie neu. Notizen
und Anmerkungen schützt dann schon `Mitschriften/.gitignore` (nie löschen, solange dort etwas liegt), die Zeile auch
Kopien unter `_konflikte/`.

**Geht auch der Rowboat-Kern oder das Marketing auf einen alten Stand zurück,** lesen deren Läufe die Notizen wieder und
geben sie an ein Modell. Deshalb vorher im Runbook von sales-claw „Länger ausschalten“ ganz ausführen und auch
`Mitschriften/Anmerkungen/` aus dem Wissensordner nehmen, auf der Zentrale und am PC: an einen Ort außerhalb
verschieben, nicht löschen.

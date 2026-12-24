# Sprachdienst des Desktop-Space

Taste halten, sprechen, loslassen. Der Dienst erkennt den Satz auf diesem Rechner, zeigt ihn an, wartet eine kurze
Bedenkzeit und übergibt ihn an die Leitstelle im Gehirn. Dort läuft er als Desktop-Aufgabe, eine nach der anderen. Den
Bericht zeigt das kleine Fenster unten rechts.

**Stand:** gegen Attrappen getestet, am echten Rechner erst kurz benutzt. Was dort noch niemand geprüft hat, steht
unter [Ungetestet](#ungetestet).

| Bedienung | Wirkung |
|---|---|
| F9 halten, sprechen, loslassen | Auftrag, höchstens 60 Sekunden Ton und 500 Zeichen Text |
| F9 kurz antippen, solange „Verstanden“ dasteht | nur diesen Satz verwerfen; was schon läuft, läuft weiter |
| Zweimal Esc innerhalb von 0,6 Sekunden | den Satz verwerfen und alles anhalten, was dieser Dienst offen hat |
| „Stopp“ sprechen | anhalten, was gerade läuft, auch eine getippte Aufgabe |
| „Bericht“ oder „Was ist fertig?“ sprechen | Übersicht über alle Aufträge |

## Voraussetzungen

1. **Windows** und ein Python mit `faster-whisper`, `sounddevice` und `numpy`. Gebaut mit Python 3.11.0,
   faster-whisper 1.2.1, sounddevice 0.5.5 und numpy 2.4.4. Der Dienst installiert nichts nach.
2. **Das Modell liegt schon auf dem Rechner.** Es wird nichts heruntergeladen. `HF_HOME` muss auf den Ordner zeigen, in
   dem `hub` mit den Modellen liegt. Fehlt das Modell, sagt es die Anzeige beim ersten Satz.
3. **Das Gehirn läuft mit einem Prozess:** `BRAIN_HTTP_WORKERS=1`. Mit mehreren lehnt es jeden Desktop-Auftrag ab, weil
   ein Stopp den falschen Prozess treffen könnte.
4. **Derselbe Schlüssel im Gehirn und im Sprachdienst** (nächster Abschnitt).
5. **Nur getippte Aufträge erlaubt?** Steht `VIBEMIND_DESKTOP_NUR_GETIPPT=1`, brauchen Gehirn und Werkzeug-Dienst
   (`mcp_server.py`) zusätzlich denselben `VIBEMIND_EINGABE_SCHLUESSEL`. Gesprochene Aufträge gelten dann trotzdem, weil
   der Sprachdienst sie mit seinem Schlüssel belegt.
6. **Sprachdienst und Werkzeug-Dienst nutzen denselben Aufgaben-Ordner,** sonst wirkt der Not-Aus nicht. Das ist
   `VIBEMIND_DESKTOP_AUFGABEN_DIR`; ohne die Angabe nimmt der Sprachdienst `%LOCALAPPDATA%\VibeMind\desktop-aufgaben`.

## Schlüssel anlegen

Der Schlüssel braucht mindestens 32 Zeichen. Ein kürzerer gilt nicht. Dieser Block schreibt einen zufälligen mit 64
Zeichen in eine Datei, ohne ihn anzuzeigen, und überschreibt keinen vorhandenen:

```powershell
$ordner = "$env:LOCALAPPDATA\VibeMind"
$datei = "$ordner\sprache-schluessel.txt"
New-Item -ItemType Directory -Force $ordner | Out-Null
if (Test-Path $datei) { "Es gibt schon einen Schlüssel." } else {
  $zufall = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($zufall)
  [IO.File]::WriteAllText($datei, [BitConverter]::ToString($zufall).Replace("-", ""))
}
```

Die Länge prüfen, ohne den Wert zu zeigen. Es muss 64 herauskommen:

```powershell
(Get-Content "$env:LOCALAPPDATA\VibeMind\sprache-schluessel.txt" -Raw).Length
```

Beide Seiten lesen ihn aus `VIBEMIND_SPRACHE_SCHLUESSEL_FILE` (Pfad zur Datei) oder `VIBEMIND_SPRACHE_SCHLUESSEL` (der
Wert selbst). Die Datei geht vor. Sie muss UTF-8 ohne BOM sein, wie der Block oben sie schreibt; mit BOM passen die
beiden Seiten nicht zusammen. Den Schlüssel nie in ein Repository oder einen Chat schreiben.

## Einstellungen

Alle kommen aus der Umgebung. Ein falscher Wert beendet den Start mit einem Satz und Rückgabe 2.

| Name | Vorgabe | Erlaubt |
|---|---|---|
| `VIBEMIND_SPRACHE_PORT` | `8182` | 1024 bis 65535, nicht 8765 und 8766 |
| `VIBEMIND_SPRACHE_BRAIN_URL` | `http://127.0.0.1:5000` | nur `http` zu `127.0.0.1`, `localhost` oder `[::1]`, ohne Pfad und ohne Schrägstrich am Ende |
| `VIBEMIND_SPRACHE_MODELL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo` oder ein vorhandener Ordner |
| `VIBEMIND_SPRACHE_SPRACHE` | `de` | bevorzugte Sprache: `de`, `en`, `fr`, `es`, `it`, `pt`, `nl`, `pl`, `tr`, `ru`, `uk`, `ar` oder `raten` ([was sie bewirkt](#mehrere-sprachen)) |
| `VIBEMIND_SPRACHE_MIKROFON` | aus | nur `1` schaltet ein |
| `VIBEMIND_SPRACHE_TASTE` | `f9` | `f9`, `f8`, `pause`, `strg_rechts` ([welche passt](#welche-sprechtaste)) |
| `VIBEMIND_SPRACHE_BEDENKZEIT` | `1.5` | 0 bis 10 Sekunden, mit Punkt |
| `VIBEMIND_SPRACHE_SCHLUESSEL` oder `VIBEMIND_SPRACHE_SCHLUESSEL_FILE` | leer | mindestens 32 Zeichen |

Dazu `HF_HOME` für das Modell und `VIBEMIND_DESKTOP_AUFGABEN_DIR` für den Aufgaben-Ordner.

### Mehrere Sprachen

Der Dienst versteht jede Sprache, die das Modell kennt. Es errät sie an jedem Satz neu, und bei kurzen Sätzen rät es
manchmal falsch: Aus „Öffne Word“ wurde Französisch oder Englisch. Darum gilt eine andere als die bevorzugte Sprache nur,
wenn das Modell sich mindestens zu 80 % sicher ist. Sonst erkennt es den Satz noch einmal in der bevorzugten Sprache, das
dauert etwa eine Sekunde länger. Klar gesprochenes Englisch bleibt Englisch. Mit `raten` gilt immer die Vermutung.

Die Grenze ist an wenigen Sätzen einer Windows-Stimme gemessen, nicht an echten Aufnahmen. Der Dienst schreibt deshalb zu
jedem Satz eine Zeile mit Messwerten in sein PowerShell-Fenster (Länge, geratene Sprache, Sicherheit), nie den Satz.

### Welche Sprechtaste

- **`f9` (Vorgabe) und `f8`:** Das Programm im Vordergrund bekommt die Taste auch. Löst sie dort etwas aus, das stört, eine
  andere wählen.
- **`pause`:** Manche Tastaturen melden bei dieser Taste kein Halten. Dann endet jede Aufnahme sofort.
- **`strg_rechts`:** **Vorsicht, solange eine Aufgabe läuft.** Klickt oder tippt der Ausführer, während die Taste gehalten
  wird, macht Windows aus seinem Klick Strg+Klick und aus seinem Enter Strg+Enter. Nur bei dieser Taste verwirft jede andere
  Taste oder Maustaste die Aufnahme, damit Tastenkombinationen weiter gehen, also auch ein Klick des Ausführers. Die Anzeige
  sagt es dann.

## Ausprobieren

Bitte in dieser Reihenfolge. Erst wenn ein Schritt klappt, den nächsten. Alles in einem PowerShell-Fenster, denn die
Einstellungen gelten nur dort.

### 1. Vorbereiten

Beide Pfade anpassen:

```powershell
$python = "C:\Pfad\zur\Umgebung\Scripts\python.exe"
Set-Location "C:\Pfad\zu\vibemind-os"
```

Nachsehen, ob `HF_HOME` stimmt. Es muss `True` herauskommen (bei einem anderen Modell heißt der Ordner anders):

```powershell
Test-Path "$env:HF_HOME\hub\models--Systran--faster-whisper-small"
```

Den Schlüssel nennen:

```powershell
$env:VIBEMIND_SPRACHE_SCHLUESSEL_FILE = "$env:LOCALAPPDATA\VibeMind\sprache-schluessel.txt"
```

### 2. Probe mit einer WAV-Datei

Braucht kein Mikrofon, kein Gehirn und keinen laufenden Dienst. Die Probe nimmt WAV mit 16 Bit PCM, 4 bis 384 kHz,
mono oder stereo. Windows kann eine solche Datei selbst sprechen (gut nur mit einer deutschen Stimme):

```powershell
Add-Type -AssemblyName System.Speech
$stimme = New-Object System.Speech.Synthesis.SpeechSynthesizer
$stimme.SetOutputToWaveFile("$env:TEMP\probe.wav")
$stimme.Speak("Öffne den Editor")
$stimme.Dispose()
```

```powershell
& $python -m spaces.desktop.sprache.probe --wav "$env:TEMP\probe.wav"
```

Zu sehen sind Dauer, Sprache, Sicherheit, Text und das Urteil des Filters. Rückgabe (`$LASTEXITCODE`): 0 erledigt, 1 nicht
verstanden, abgelehnt oder nicht fertig geworden, 2 falscher Aufruf oder unbrauchbare Datei.

### 3. Probe mit Text im Trockenlauf

**Zuerst sicherstellen, dass nichts geklickt wird:** In der Umgebung des Werkzeug-Dienstes (Eintrag `spaces-desktop` in
OpenFang) darf `VIBEMIND_DESKTOP_AUSFUEHREN` nicht auf `1` stehen. Dieser Schalter gilt dort und nicht im Fenster hier.
**Lief der Desktop-Space hier schon vorher, kann er längst auf `1` stehen.** Dann gibt es keinen Trockenlauf: Die Probe mit
`--uebergeben` und jeder gesprochene Auftrag aus Schritt 5 klicken und tippen sofort echt. Wer trocken proben will, schaltet
ihn vorher aus und startet den Werkzeug-Dienst neu.

Ohne `--uebergeben` geht nichts hinaus:

```powershell
& $python -m spaces.desktop.sprache.probe --text "Öffne den Editor"
```

Mit `--uebergeben` geht der Satz sofort und ohne Bedenkzeit an das Gehirn. „Öffne den Editor“ kommt ohne den
Desktop-Agenten aus, andere Aufträge lösen Läufe des Agenten aus:

```powershell
& $python -m spaces.desktop.sprache.probe --text "Öffne den Editor" --uebergeben
```

Der Bericht muss mit „Trockenlauf, nichts ausgeführt“ beginnen. Aufträge, die danach im Editor tippen sollen, enden im
Trockenlauf mit „Nicht geschafft“, wenn er nicht schon vorn liegt: Geöffnet wird ja nichts. Strg+C lässt die Leitstelle
anhalten; bestätigt sie das nicht, setzt die Probe den Not-Aus.

### 4. Dienst ohne Mikrofon

```powershell
& $python -m spaces.desktop.sprache
```

In einem zweiten Fenster:

```powershell
Invoke-RestMethod http://127.0.0.1:8182/healthz
```

Erwartet: `ok` und `schluessel` sind `True`, `mikrofon` ist `False`, `erkenner` ist `nicht geladen` (das Modell lädt erst
beim ersten Satz). Beenden mit Strg+C im ersten Fenster. Das kann bis zu 45 Sekunden dauern, wenn gerade noch angehalten
wird; bitte nicht vorher abschießen. Ein schon übergebener Auftrag läuft nach dem Beenden weiter.

### 5. Dienst mit Mikrofon im Trockenlauf

Noch einmal prüfen, dass `VIBEMIND_DESKTOP_AUSFUEHREN` beim Werkzeug-Dienst nicht an ist ([warum](#3-probe-mit-text-im-trockenlauf)). Dann:

```powershell
$env:VIBEMIND_SPRACHE_MIKROFON = "1"
& $python -m spaces.desktop.sprache
```

F9 halten, „Öffne den Editor“ sagen, loslassen. Der erste Satz dauert länger, weil das Modell lädt. Danach
die Liste unter [Von Hand prüfen](#von-hand-prüfen) durchgehen.

Fällt das kleine Fenster aus, sagt der Dienst es im PowerShell-Fenster. Ab dann nimmt er nichts mehr auf, und ein Satz, der
noch nicht übergeben war, startet nicht. `/healthz` meldet `mikrofon` als `False`. Schon übergebene Aufträge laufen weiter,
zweimal Esc hält sie an. Danach den Dienst neu starten.

### 6. Echte Klicks

Erst wenn Schritt 5 samt Stopp und Not-Aus geklappt hat. Der Schalter `VIBEMIND_DESKTOP_AUSFUEHREN=1` gehört in die
Umgebung des Werkzeug-Dienstes. Ab dann bedient jeder angenommene Auftrag Maus und Tastatur, auch ein getippter.

## Anhalten

- **Zweimal Esc** ist der sicherste Weg: Er braucht keine Erkennung. Ein Satz in der Bedenkzeit startet nicht mehr, und
  was dieser Dienst schon übergeben hat, hält an. Hat er nichts offen, bleibt Esc ohne Folgen.
- **„Stopp“ sprechen** hält alles an, was die Leitstelle kennt. Dafür muss das Wort aber erst erkannt werden.
- **Nur den neuen Satz verwerfen:** In der Bedenkzeit die Sprechtaste kurz antippen. Was schon läuft, läuft weiter.
- **Von außen**, wirkt wie der Zuruf. `ok` heißt nur, dass der Dienst den Stopp angenommen hat:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8182/stopp
```

- **Ob er geklappt hat,** steht in der Anzeige. Von außen ist nur zu sehen, ob noch etwas offen ist (`offen`) und welche Art
  Meldung zuletzt kam (`art`, etwa `laeuft`, `bericht` oder `fehler`):

```powershell
Invoke-RestMethod http://127.0.0.1:8182/stand
```

Der Schritt, der gerade läuft, endet noch. Danach kommt keiner mehr.

### Not-Aus

Bestätigt das Gehirn einen Stopp nicht, legt der Sprachdienst die Datei `STOP` in den Aufgaben-Ordner. Solange sie dort
liegt, führt der Werkzeug-Dienst keinen Schritt aus, auch keinen getippten.

Ein [zweiter Ausführer](#zweiter-ausführer) klickt selbst, am Werkzeug-Dienst vorbei. Reagiert er auf den Stopp nicht, steht
im Fenster: „Not-Aus gesetzt, aber das fremde Programm reagiert nicht. Bitte selbst eingreifen.“ Dann seinen
[Starter neu starten](../starter/README.md#wenn-der-desktop-belegt-bleibt): Das Programm endet mit ihm. Das Gehirn
versucht das Anhalten auch von selbst weiter, und zweimal Esc wirkt, bis es bestätigt ist. Neue Aufträge laufen erst wieder,
wenn auch die Datei `STOP` weg ist.

Den Ordner bestimmen:

```powershell
$aufgaben = if ($env:VIBEMIND_DESKTOP_AUFGABEN_DIR) { $env:VIBEMIND_DESKTOP_AUFGABEN_DIR } else { "$env:LOCALAPPDATA\VibeMind\desktop-aufgaben" }
```

Den Not-Aus selbst setzen:

```powershell
New-Item -ItemType File -Force "$aufgaben\STOP" | Out-Null
```

Ihn wieder lösen, sobald nichts mehr läuft:

```powershell
Remove-Item "$aufgaben\STOP"
```

## Zweiter Ausführer

Das Gehirn kann eine Desktop-Aufgabe statt mit seiner eigenen Schleife auch von einem fremden Programm erledigen lassen.
Beide Einstellungen gehören in die Umgebung des **Gehirns**, nicht in die des Sprachdienstes:

| Name | Vorgabe | Bedeutung |
|---|---|---|
| `VIBEMIND_DESKTOP_AUSFUEHRER` | `schleife` | `schleife` oder `zweiter`. Ein einzelner Auftrag an die Leitstelle kann es anders wünschen, der Sprachdienst tut das nicht |
| `VIBEMIND_DESKTOP_ZWEITER_URL` | leer | Adresse seines Starters auf diesem Rechner, vorgesehen ist `http://127.0.0.1:8183`. Läuft das Gehirn im Container, heißt derselbe Rechner von dort aus `http://host.docker.internal:8183` |

Das fremde Programm startet und beendet der [Starter](../starter/README.md), ein eigener kleiner Dienst. Dort stehen
Einrichten, Ausprobieren und Grenzen. Ausgerollt ist er nicht, und mit dem echten Programm lief noch nichts.

Kann der zweite Ausführer nicht, endet die Aufgabe mit einem Grund, und die Schleife springt nicht ein. Zum Beispiel:

- Keine Adresse eingetragen: „Der zweite Ausführer ist nicht eingerichtet.“ Sind dazu echte Klicks aus: „Der zweite
  Ausführer kann keinen Trockenlauf; echte Klicks sind aus.“
- Die Adresse zeigt nicht auf diesen Rechner: „Die Adresse des zweiten Ausführers ist nicht zulässig.“
- Dort antwortet niemand: „Der zweite Ausführer läuft nicht.“

**Vorsicht:** Die Prüfung jedes einzelnen Schritts gilt für das fremde Programm nicht. Es klickt, was es will. Die Sperrliste
(Kennwortmanager, Bank, private Fenster) prüft der Starter nur vor dem Start und nur für die Fenster der einen App, die es
bedienen soll.

Ob es besser wäre als die Schleife, misst der Rahmen für [Probeaufgaben](../probeaufgaben/README.md).

## Gut zu wissen

- **Programme öffnen:** „Öffne Word“, „Kannst du bitte Excel starten?“ oder „Open the editor“ öffnet Editor, Chrome,
  Explorer, Word, Excel oder PowerPoint, sonst nichts. Das Programm startet ohne Datei und ohne Angaben aus dem Satz. Ist es
  schon offen, kommt es nach vorn. Dabei wird kein Modell gefragt, und es geht auch, wenn vorn ein gesperrtes Fenster
  liegt, denn dort geschieht nichts. Was danach im Satz steht, läuft im neuen Fenster mit allen Prüfungen. Das alles gilt
  für die Schleife. Der zweite Ausführer kennt nur Word, Excel und den Editor und fragt auch zum Öffnen das Modell.
- **Word, Excel und PowerPoint im Text:** „Schreibe Hallo in Word“ und „Schreibe, die Zahlen stehen in der Excel-Tabelle“
  sind gleich gebaut. Darum holen solche Sätze kein Office-Programm nach vorn: Ist es nicht schon vorn, wird nichts getippt.
  Sicher geht „Öffne Word und schreibe Hallo“. Für ein anderes Ziel zuerst den Ort nennen: „Schreibe im Chat, die Zahlen
  stehen in der Excel-Tabelle“.
- **„Im aktiven Fenster (…) steht etwas, das nach Zugangsdaten aussieht“:** Die Sperrliste hält die Aufgabe an. Sie achtet
  auch auf Namen von Reitern und Listeneinträgen wie „Schlüssel“ oder „Token“. Darum kann sie ein harmloses Fenster
  treffen, zum Beispiel einen Chat, in dem diese Wörter vorkommen. Ein anderes Fenster anklicken und es noch einmal sagen.
- **Ein Stopp sieht eine getippte Aufgabe nicht, die gerade erst startet.** Nach ein paar Sekunden noch einmal anhalten.
- **Startet das Gehirn mitten in einer Aufgabe neu,** lehnt es neue Aufträge bis zu 10 Minuten lang ab. So lange gilt die
  alte Aufgabe im Aufgabenbuch noch als offen. Wartende Aufträge sind nach einem Neustart weg.
- **Bedenkzeit nicht unter eine halbe Sekunde stellen.** Bis der Dienst merkt, dass sich das Fenster nicht zeichnen lässt,
  vergehen bis zu etwa 0,3 Sekunden. Ist die Bedenkzeit kürzer, kann ein Satz ungesehen starten.
- **Höchstens 5 Aufträge warten.** Den nächsten lehnt das Gehirn ab.
- **„Untertitel der Folie …“ am Satzanfang** hält der Filter für Hintergrundgeräusch, weil Erkenner bei Stille solche Zeilen
  erfinden. Anders sagen, etwa „Ändere auf der Folie den Untertitel“.
- **„Danke“, „Vielen Dank“ und „Thank you“ sind kein Auftrag.** Auch solche Sätze erfindet der Erkenner bei Stille. Er
  verwirft sie nur, wenn sonst nichts gesagt wurde.
- **Ein neuer Satz in der Bedenkzeit ersetzt den vorigen.** Die Anzeige sagt das.
- **Andere Tasten und Klicks stören die Aufnahme nicht,** außer bei `strg_rechts` ([warum](#welche-sprechtaste)).

## Was wo bleibt

- **Im Arbeitsspeicher:** der Ton bis zur Erkennung; danach der Satz und die letzte Meldung, bis eine neue kommt oder
  der Dienst endet.
- **Auf der Platte:** Der Sprachdienst schreibt keinen Ton, keinen Satz und keinen Schlüssel, auch nicht ins Log. Dort stehen
  nur Fehlerarten und Messwerte der Erkennung. Seine einzige Datei ist `STOP` beim Not-Aus.
- **Auf dem Bildschirm:** Verstandener Satz, laufende Aufträge und Berichte stehen im Fenster. Wer vor dem Bildschirm sitzt,
  liest sie mit. In Bildschirmaufnahmen fehlt das Fenster, denn der Desktop-Agent liest den ganzen Bildschirm. Darum ist
  es auch bei geteiltem Bildschirm und in Aufzeichnungen unsichtbar.
- **Auf der Konsole, nur wenn Windows das ablehnt:** Der Dienst sagt es einmal. Ab dann steht im Fenster nur, was gerade
  geschieht, und Sätze und Berichte stehen im PowerShell-Fenster des Dienstes. Das ist in Aufnahmen zu lesen, auch für den
  Desktop-Agenten; also verdecken oder auf einen anderen Bildschirm legen, der nicht aufgenommen wird. Die Ausgabe nicht in
  eine Datei umleiten: Dann gibt es keinen Ort für die Texte, und die Anzeige gilt als ausgefallen.
- **Über HTTP:** kein Text. `/stand` kann jedes Programm auf diesem Rechner rufen, darum nennt es nur die Art der letzten
  Meldung und ob etwas offen ist. Den Satz und den Bericht zeigt nur die Anzeige.
- **Im Gehirn:** Ab der Übergabe wird der Satz behandelt wie ein getippter. Er steht im Plan-Verlauf und im Aufgabenbuch
  und geht an den Desktop-Agenten, dessen Sprachmodell nicht auf diesem Rechner läuft. Die Aufnahme geht nie dorthin.
- **Im Zugriffsprotokoll des Gehirns** steht die volle Kennung jedes Auftrags. Wer sie kennt und das Gehirn erreicht, kann
  damit den Text abrufen. Das Protokoll also nicht weitergeben.

## Von Hand prüfen

1. **Fenster beim Start:** Einen Editor öffnen und den Dienst mit Verzögerung starten. In den fünf Sekunden in den Editor
   klicken und durchgehend tippen. Alle Zeichen müssen dort ankommen, vor und nach dem Start.

   ```powershell
   Start-Sleep 5; & $python -m spaces.desktop.sprache
   ```

2. **Fenster bei der ersten Meldung:** In den Editor klicken, einen Satz sprechen, dann weitertippen, während das Fenster
   erscheint. Der Editor muss vorn bleiben. Ein Klick auf die Stelle des Fensters muss das Programm darunter treffen.
3. **Bildschirmaufnahme:** Während das Fenster etwas zeigt, den ganzen Bildschirm aufnehmen (Druck-Taste oder
   Win+Umschalt+S). Das Fenster darf in der Aufnahme nicht zu sehen sein.
4. **Sprechtaste:** Während ein Auftrag läuft und klickt, mit F9 einen zweiten Satz sprechen. Die Aufnahme muss halten, und im
   vorderen Programm darf F9 nichts Störendes auslösen. In der Bedenkzeit antippen: Nur dieser Satz ist weg. Noch einmal
   sprechen und in der Bedenkzeit zweimal Esc: Auch der laufende Auftrag hält an.
5. **Mikrofon während der Aufnahme abziehen.** Es muss eine verständliche Meldung kommen. Danach: Mikrofon anstecken, einen
   Auftrag starten, und zweimal Esc muss weiter anhalten.
6. **Letztes Wort:** Mehrere Sätze sprechen und sofort loslassen. Ist das letzte Wort jedes Mal vollständig?
7. **Lücken:** Unter Last sprechen, etwa während ein großes Programm startet. Kommt oft „Die Aufnahme hat Lücken“, meldet das
   Gerät zu viele Überläufe.
8. **Versionen** mit denen unter [Voraussetzungen](#voraussetzungen) vergleichen:

   ```powershell
   & $python -c "from importlib.metadata import version; print({n: version(n) for n in ('sounddevice', 'faster-whisper', 'numpy')})"
   ```

9. **Not-Aus:** Im Trockenlauf `STOP` setzen, einen Auftrag geben. Er muss abgelehnt werden. Dann lösen.

## Ungetestet

Getestet ist der Weg vom Tastendruck bis zum Bericht mit Attrappen für Mikrofon, Erkenner, Agent und Klicks. Am 23.12.2026
liefen am echten Rechner zum ersten Mal Mikrofon, Erkennung, Übergabe und Bericht; ausgeführt wurde dabei kein Auftrag. Nicht
geprüft sind:

- das echte Mikrofon im Einzelnen: Abziehen, Überläufe, letzter Tonblock
- die echte Taste, zweimal Esc und das Zusammenspiel mit anderen Programmen, die dieselbe Taste nutzen
- das echte Fenster: Fokus, Durchklicken, ob es in Bildschirmaufnahmen wirklich fehlt, mehrere Bildschirme, Skalierung
- der Dienst mit eingeschaltetem Mikrofon als Ganzes, auch Strg+C dabei
- das echte Modell: Güte der Erkennung mit der eigenen Stimme und dem eigenen Mikrofon
- der Not-Aus zusammen mit dem laufenden Werkzeug-Dienst
- echte Klicks aus einem gesprochenen Auftrag
- der echte Start von Word, Excel und PowerPoint, und ob Windows das Fenster nach vorn lässt
- der Dauerbetrieb: Speicher, Ruhezustand, Bildschirmsperre

## Was zum Ausrollen gehört und nicht getan ist

- den Schlüssel im Gehirn und beim Sprachdienst hinterlegen, `BRAIN_HTTP_WORKERS=1` sicherstellen
- den Dienst mit dem Space starten lassen. Es gibt keine geplante Aufgabe und keinen Autostart
- für den zweiten Ausführer die [Liste beim Starter](../starter/README.md#was-zum-ausrollen-gehört-und-nicht-getan-ist)

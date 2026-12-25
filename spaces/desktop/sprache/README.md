# Sprachdienst des Desktop-Space

Taste halten, sprechen, loslassen. Der Dienst erkennt den Satz auf diesem Rechner, zeigt ihn an, wartet eine kurze
Bedenkzeit und übergibt ihn an die Leitstelle im Gehirn. Dort läuft er als Desktop-Aufgabe, eine nach der anderen. Den
Bericht zeigt das kleine Fenster unten rechts.

Klare Befehle wie „Öffne Word“ kann der Dienst auch selbst ausführen, ohne Gehirn und ohne Bedenkzeit. Diese
[schnelle Spur](#schnelle-spur) ist ohne Angabe aus.

**Stand:** gegen Attrappen getestet, am echten Rechner erst kurz benutzt. Was dort noch niemand geprüft hat, steht
unter [Ungetestet](#ungetestet).

| Bedienung | Wirkung |
|---|---|
| F9 halten, sprechen, loslassen | Auftrag, höchstens 60 Sekunden Ton und 500 Zeichen Text |
| „Öffne Word“ und ähnliche Befehle, wenn die schnelle Spur an ist | das Programm öffnet sich sofort |
| F9 kurz antippen, solange „Verstanden“ dasteht | nur diesen Satz verwerfen; was schon läuft, läuft weiter |
| Zweimal Esc innerhalb von 0,6 Sekunden | den Satz verwerfen und alles anhalten, was dieser Dienst offen hat |
| „Stopp“ sprechen | anhalten, was gerade läuft, auch eine getippte Aufgabe; dafür fragt der Dienst immer das Gehirn |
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
6. **Sprachdienst und Werkzeug-Dienst nutzen denselben Aufgaben-Ordner,** sonst wirkt der Not-Aus nicht, und die schnelle
   Spur sieht nicht, dass dort schon eine Aufgabe läuft. Das ist `VIBEMIND_DESKTOP_AUFGABEN_DIR`; ohne die Angabe nimmt der
   Sprachdienst `%LOCALAPPDATA%\VibeMind\desktop-aufgaben`.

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
beiden Seiten nicht zusammen. Den Schlüssel nie in ein Repository oder einen Chat schreiben. Steht er als Wert in der
Umgebung, nimmt der Sprachdienst ihn nach dem Lesen dort heraus: Programme der schnellen Spur erben ihn nicht.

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
| `VIBEMIND_SPRACHE_SCHNELL` | `aus` | `aus`, `trocken` oder `an` ([schnelle Spur](#schnelle-spur)) |
| `VIBEMIND_SPRACHE_GERAET` | `prozessor` | `prozessor`, `grafikkarte` oder `automatisch` ([Grafikkarte](#grafikkarte)) |
| `VIBEMIND_SPRACHE_PROTOKOLL` | `%LOCALAPPDATA%\VibeMind\desktop-sprache\protokoll.jsonl` | `aus` oder ein voller Pfad zu einer Datei ([Protokoll](#protokoll)) |
| `VIBEMIND_SPRACHE_ERKENNUNG` | `lokal` | `lokal` oder `dienst` ([über einen Dienst](#erkennen-über-einen-dienst)) |
| `VIBEMIND_SPRACHE_DIENST_URL` | leer | `https://` mit Rechnername und Pfad, ohne Zugangsdaten, `?` und `#`; `http://` nur zu `127.0.0.1`, `localhost` oder `[::1]`. Pflicht bei `dienst` |
| `VIBEMIND_SPRACHE_DIENST_MODELL` | leer | bis zu 64 Buchstaben, Ziffern, `.`, `_` und `-`. Pflicht bei `dienst` |
| `VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE` | leer | voller Pfad zur Datei mit dem Schlüssel des Dienstes; fehlt sie, erkennt der PC selbst |
| `VIBEMIND_SPRACHE_DIENST_FRIST` | `3` | 0.5 bis 10 Sekunden, mit Punkt: so lange wartet ein Satz auf den Dienst |

Dazu `HF_HOME` für das Modell und `VIBEMIND_DESKTOP_AUFGABEN_DIR` für den Aufgaben-Ordner.

### Mehrere Sprachen

Der Dienst versteht jede Sprache, die das Modell kennt. Es errät sie an jedem Satz neu, und bei kurzen Sätzen rät es
manchmal falsch: Aus „Öffne Word“ wurde Französisch oder Englisch. Darum gilt eine andere als die bevorzugte Sprache nur,
wenn das Modell sich mindestens zu 80 % sicher ist. Sonst erkennt es den Satz noch einmal in der bevorzugten Sprache, das
kostet auf dem Prozessor bis zu einer Sekunde mehr. Klar gesprochenes Englisch bleibt Englisch. Mit `raten` gilt immer die Vermutung.

Die Grenze ist an wenigen Sätzen einer Windows-Stimme gemessen, nicht an echten Aufnahmen. Der Dienst schreibt deshalb zu
jedem Satz eine Zeile mit Messwerten in sein PowerShell-Fenster (Länge, geratene Sprache, Sicherheit), nie den Satz.

### Grafikkarte

Auf dem Prozessor dauert die Erkennung eines Befehls rund 1,7 Sekunden, auf der Karte rund 0,3. Andere Programme haben auf der
Karte Vorrang, vor allem die Bilderzeugung:

- Das Modell liegt nur während eines Satzes auf der Karte und dazwischen im Arbeitsspeicher. Vor jedem Satz sieht der Dienst
  nach, ob mindestens 2 GB frei sind (bei größeren Modellen als `small` und bei einem eigenen Modell-Ordner 6 GB, nicht gemessen).
- Ist weniger frei, gibt es keine Karte oder tritt dort ein Fehler auf, erkennt der Prozessor denselben Satz. Nach einem
  Fehler versucht der Dienst es fünf Minuten lang nicht wieder. Der Grund steht einmal im PowerShell-Fenster (ein Fehler
  bei jedem neuen Versuch), und jede Zeile
  mit Messwerten nennt mit `ort=`, wer gerechnet hat.
- `grafikkarte` und `automatisch` rechnen gleich. Fehlt die Karte ganz, ist das nur bei `grafikkarte` eine Warnung.
- Hängt die Karte, statt einen Fehler zu melden, wartet der Dienst mit. Eine Zeitgrenze gibt es nicht.
- Der erste Satz auf dem Prozessor lädt das Modell dort erst und dauert länger.

Gemessen am 24.12.2026 mit `small` auf einer Karte mit 12 GB, mit 42 Befehlen aus Windows-Stimmen und Zusammenbau wie im
Dienst: Prozessor 1,66 s im Median, Karte 0,31 s, beide 37 richtig und kein falsches Programm. Während eines Satzes belegt das
Modell rund 460 MiB, dazwischen bleiben 110 bis 124 MiB belegt, bis der Dienst endet. Er braucht dafür rund 1 GB
Arbeitsspeicher, und mehr, sobald auch der Prozessor sein Modell geladen hat. Die Bilderzeugung spielte dabei ein Programm, das
Speicher belegt und rechnet; mit der echten ist es nicht geprüft.

Nötig sind ein Treiber von NVIDIA und die Bibliotheken von CUDA 12. Hier kommen sie mit dem Paket `torch`, das `ctranslate2`
beim Start selbst lädt. Fehlen sie, erkennt der Prozessor.

Auf dem Prozessor rechnet die Erkennung mit höchstens 8 Fäden, egal was `OMP_NUM_THREADS` sagt.

### Erkennen über einen Dienst

Ohne Angabe erkennt der PC selbst (`lokal`), und keine Aufnahme verlässt ihn. Mit `VIBEMIND_SPRACHE_ERKENNUNG=dienst`
schickt der Sprachdienst jeden Satz an die Adresse aus `VIBEMIND_SPRACHE_DIENST_URL`. Beim Start sagt er das in einem
Satz. Den PC verlassen dann je Satz:

- die Aufnahme des Satzes als 16-Bit-PCM (16 kHz, mono)
- der Name des Modells aus `VIBEMIND_SPRACHE_DIENST_MODELL`
- der Schlüssel aus der Datei, nur im Kopf der Anfrage

Der Schlüssel wird je Satz aus seiner Datei gelesen; ein neuer wirkt also ohne Neustart. Er steht nie im Log, in
`/healthz` oder in einer Meldung. `/healthz` nennt `erkennung` und mit `dienst_schluessel`, ob die Datei einen brauchbaren
Schlüssel hat (`null` bei `lokal`), aber weder Adresse noch Modell.

Der PC erkennt den Satz selbst, wenn der Schlüssel fehlt, der Dienst nicht erreichbar ist, die Frist abläuft, er mit
einem Fehler antwortet, umleitet oder Unlesbares schickt. Dann steht je Satz eine Warnung mit dem Grund im
PowerShell-Fenster, nie der Satz. Der Filter für Hintergrundgeräusch gilt für beide Arten gleich. Wer gerechnet hat, nennt
`ort=` in der Zeile mit Messwerten und im [Protokoll](#protokoll): `prozessor`, `karte` oder `dienst`.

Zurück: `VIBEMIND_SPRACHE_ERKENNUNG=lokal` setzen oder die Angabe entfernen und den Dienst neu starten. Einschalten,
Schlüsseldatei und Messen stehen in `docs/operations/2026-12-25-sprache-erkennen-ueber-dienst.md`.

### Welche Sprechtaste

- **`f9` (Vorgabe) und `f8`:** Das Programm im Vordergrund bekommt die Taste auch. Löst sie dort etwas aus, das stört, eine
  andere wählen.
- **`pause`:** Manche Tastaturen melden bei dieser Taste kein Halten. Dann endet jede Aufnahme sofort.
- **`strg_rechts`:** **Vorsicht, solange eine Aufgabe läuft.** Klickt oder tippt der Ausführer, während die Taste gehalten
  wird, macht Windows aus seinem Klick Strg+Klick und aus seinem Enter Strg+Enter. Nur bei dieser Taste verwirft jede andere
  Taste oder Maustaste die Aufnahme, damit Tastenkombinationen weiter gehen, also auch ein Klick des Ausführers. Die Anzeige
  sagt es dann.

## Schnelle Spur

Der Dienst öffnet sechs Programme selbst oder holt ihr Fenster nach vorn. Er fragt dafür weder das Gehirn noch ein
Sprachmodell und wartet keine Bedenkzeit ab. Der Satz lässt sich also nicht mehr vorher verwerfen, nur noch
[anhalten](#anhalten).

| `VIBEMIND_SPRACHE_SCHNELL` | Wirkung |
|---|---|
| `aus` (Vorgabe) | Der Dienst führt nichts selbst aus. Jeder Auftrag geht ans Gehirn |
| `trocken` | Er bucht den Befehl und sagt „Trockenlauf: Word öffnen. Nichts ausgeführt.“ |
| `an` | Er führt ihn aus |

**Das ist ein eigener Schalter.** `VIBEMIND_DESKTOP_AUSFUEHREN` gehört zum Werkzeug-Dienst und gilt nur für das, was über
das Gehirn oder den Chat kommt:

- Wer nur `VIBEMIND_DESKTOP_AUSFUEHREN` ausschaltet, schaltet die schnelle Spur nicht aus. Sie öffnet weiter echt.
- Wer nur `VIBEMIND_SPRACHE_SCHNELL` ausschaltet oder auf `trocken` stellt, schaltet die echten Klicks nicht aus. Alle
  anderen Sätze gehen weiter ans Gehirn und werden dort ausgeführt.
- Der [Not-Aus](#not-aus) gilt für beide.

### Was sie versteht

| Programm | Öffnen | Nach vorn holen |
|---|---|---|
| Editor | „Öffne den Editor“, „Open the editor“ | „Hol den Editor nach vorn“, „Switch to the editor“ |
| Chrome | „Starte Chrome“, „Launch Chrome“ | „Wechsle zu Chrome“, „Switch to Chrome“ |
| Explorer | „Mach den Explorer auf“, „Open the explorer“ | „Bring den Explorer in den Vordergrund“, „Switch to the explorer“ |
| Word | „Öffne bitte Word“, „Please open Word“ | „Geh zu Word“, „Switch to Word“ |
| Excel | „Kannst du Excel öffnen?“, „Can you open Excel?“ | „Hol Excel nach vorn“, „Switch to Excel“ |
| PowerPoint | „PowerPoint starten“, „Start PowerPoint“ | „Zu PowerPoint wechseln“, „Switch to PowerPoint“ |

Die Sätze gelten für jedes der sechs. Ist ein Programm beim Öffnen schon offen, kommt es nach vorn. Ist es beim
Nach-vorn-Holen nicht offen, startet es nicht, und die Anzeige sagt es. Schließen kann die schnelle Spur nichts, und sie
öffnet keine Datei und keinen Ordner.

- **Mehr als ein Auftrag** geht ganz ans Gehirn, auch der Teil, den die schnelle Spur könnte: „Öffne Word und schreibe
  Hallo“, „Öffne Word und Excel“ oder „Schreib einen Brief. Öffne Word.“ Ein Gruß davor stört nicht.
- **Ein Programm, das sie nicht kennt:** Auf „Öffne Outlook“ sagt der Dienst „Das Programm kenne ich nicht: Outlook. Ich
  kann Editor, Chrome, Explorer, Word, Excel und PowerPoint öffnen.“ Es startet nichts, und der Satz geht nicht ans Gehirn.
  Das gilt für einen einzelnen Namen ohne Artikel, also auch für „Öffne Rechnungen“. „Öffne den Ordner Rechnungen“ geht
  weiter ans Gehirn.
- **Ähnlich klingende Wörter können eines der sechs Programme öffnen,** denn der Erkenner verhört sich bei Namen. „Öffne
  Wort“ und „Öffne den Wert“ öffnen Word, „Öffne Krone“ öffnet Chrome. Nach „die“ und bei „Geh zu …“ ist die
  schnelle Spur strenger.
- **Alles andere** geht nach der Bedenkzeit ans Gehirn, wie ohne schnelle Spur.

Ist die schnelle Spur nicht `aus`, nennt der Dienst dem Erkenner bei jedem Satz die sechs Namen, damit er sie eher versteht. Ob
er sie dann auch hört, wo niemand sie gesagt hat, ist noch [zu messen](#namenshinweis-messen).

### Mit und ohne Gehirn

| Ohne Gehirn geht | Ohne Gehirn geht nicht |
|---|---|
| die sechs Programme öffnen und nach vorn holen | jeder andere Auftrag: „Das Gehirn ist nicht erreichbar. Nichts gestartet.“ |
| die Auskunft, dass ein Programm unbekannt ist | „Bericht“ |
| zweimal Esc für einen schnellen Befehl | „Stopp“: Es hält den Befehl an, setzt aber auch den [Not-Aus](#not-aus) |

Jeder Befehl steht als eigene Aufgabe im Aufgabenbuch, im selben wie beim Werkzeug-Dienst. Darum läuft nie beides zugleich:

- Läuft dort schon etwas, startet der Befehl nicht: „Es läuft gerade eine andere Desktop-Aufgabe. Nichts gestartet.
  Anhalten: „Stopp“ sagen.“ **Das hilft nur bei Aufgaben, die das Gehirn mit seiner eigenen Schleife ausführt.** Hat sie
  ein anderer begonnen oder blieb sie nach einem Absturz liegen, wirkt „Stopp“ nicht auf sie, und der Rechner bleibt bis zu
  zehn Minuten belegt.
- Wartet ein Befehl noch auf sein Fenster (höchstens 8 Sekunden, bei Word, Excel und PowerPoint 25), nimmt der
  Werkzeug-Dienst keine Aufgabe aus dem Chat an. Ein neuer gesprochener Befehl oder Auftrag löst den wartenden ab. Dessen
  Programm geht trotzdem auf.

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

Die Probe kennt die schnelle Spur nicht: Sie öffnet nie selbst etwas, übergibt mit `--uebergeben` auch „Öffne Word“ ans Gehirn
und erkennt eine WAV-Datei ohne die Namen der Programme.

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
beim ersten Satz). `schnell` ist `aus`, also der Wert von `VIBEMIND_SPRACHE_SCHNELL`, und `not_aus` ist `False`. `True`
heißt dort: Der [Not-Aus](#not-aus) liegt, es startet nichts. Leer heißt: Der Aufgaben-Ordner ist nicht eingestellt oder
nicht lesbar. Beenden mit Strg+C im ersten Fenster. Das kann bis zu 45 Sekunden dauern, wenn gerade noch angehalten wird;
bitte nicht vorher abschießen. Ein schon übergebener Auftrag läuft nach dem Beenden weiter.

### 5. Dienst mit Mikrofon im Trockenlauf

Noch einmal prüfen, dass `VIBEMIND_DESKTOP_AUSFUEHREN` beim Werkzeug-Dienst nicht an ist
([warum](#3-probe-mit-text-im-trockenlauf)) und `VIBEMIND_SPRACHE_SCHNELL` hier nicht auf `an` steht. Dann:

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

### 7. Schnelle Spur

Sie hat ihren eigenen Schalter und braucht Schritt 6 nicht. Wie sie eingeschaltet und geprüft wird, steht unter
[Abnahme der schnellen Spur](#abnahme-der-schnellen-spur).

## Anhalten

- **Zweimal Esc** ist der sicherste Weg: Er braucht keine Erkennung. Ein Satz in der Bedenkzeit startet nicht mehr, und was
  dieser Dienst schon übergeben hat, hält an. Hat er nichts offen, bleibt Esc ohne Folgen. Läuft nur eine Aufgabe aus dem
  Chat, hält Esc sie also nicht an. Läuft nur ein Befehl der schnellen Spur, hält Esc ihn an, ohne das Gehirn zu fragen.
- **„Stopp“ sprechen** hält den schnellen Befehl an und dazu alles, was die Leitstelle kennt. Dafür muss das Wort aber erst
  erkannt werden. Der Dienst fragt dabei immer das Gehirn. **Antwortet es nicht, setzt er den [Not-Aus](#not-aus), auch wenn
  nur ein schneller Befehl lief oder gar nichts.** Läuft das Gehirn gerade nicht, ist zweimal Esc der bessere Weg.
- **Nur den neuen Satz verwerfen:** In der Bedenkzeit die Sprechtaste kurz antippen. Was schon läuft, läuft weiter.
- **Von außen**, wirkt wie der Zuruf, auch mit der Frage ans Gehirn und dem Not-Aus. `ok` heißt nur, dass der Dienst den
  Stopp angenommen hat:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8182/stopp
```

- **Ob er geklappt hat,** steht in der Anzeige. Von außen ist nur zu sehen, ob noch etwas offen ist (`offen`) und welche Art
  Meldung zuletzt kam (`art`, etwa `laeuft`, `bericht` oder `fehler`):

```powershell
Invoke-RestMethod http://127.0.0.1:8182/stand
```

Der Schritt, der gerade läuft, endet noch. Danach kommt keiner mehr. Auch ein Programm, das die schnelle Spur schon gestartet
hat, geht nach dem Anhalten noch auf. Der Dienst wartet dann nur nicht mehr auf das Fenster und holt es nicht nach vorn.

### Not-Aus

Bestätigt das Gehirn einen Stopp nicht, legt der Sprachdienst die Datei `STOP` in den Aufgaben-Ordner. Solange sie dort
liegt, führt der Werkzeug-Dienst keinen Schritt aus, auch keinen getippten, und die schnelle Spur öffnet nichts. Der
Sprachdienst sieht vor jedem Auftrag selbst nach und sagt: „Der Not-Aus ist gesetzt. Nichts gestartet.“ „Stopp“ und „Bericht“
gehen weiter. Ob er liegt, nennt auch `not_aus` in `/healthz`.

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

- **Programme öffnen über das Gehirn,** also ohne schnelle Spur oder mit einem Auftrag dahinter: „Öffne Word“, „Kannst du
  bitte Excel starten?“ oder „Open the editor“ öffnet Editor, Chrome, Explorer, Word, Excel oder PowerPoint, sonst nichts.
  Das Programm startet ohne Datei und ohne Angaben aus dem Satz. Ist es schon offen, kommt es nach vorn. Dabei wird kein
  Modell gefragt, und es geht auch, wenn vorn ein gesperrtes Fenster liegt, denn dort geschieht nichts. Was danach im Satz
  steht, läuft im neuen Fenster mit allen Prüfungen. Das alles gilt für die Schleife. Der zweite Ausführer kennt nur Word,
  Excel und den Editor und fragt auch zum Öffnen das Modell.
- **Word, Excel und PowerPoint im Text:** „Schreibe Hallo in Word“ und „Schreibe, die Zahlen stehen in der Excel-Tabelle“
  sind gleich gebaut. Darum holen solche Sätze kein Office-Programm nach vorn: Ist es nicht schon vorn, wird nichts getippt.
  Sicher geht „Öffne Word und schreibe Hallo“. Für ein anderes Ziel zuerst den Ort nennen: „Schreibe im Chat, die Zahlen
  stehen in der Excel-Tabelle“.
- **„Im aktiven Fenster (…) steht etwas, das nach Zugangsdaten aussieht“:** Die Sperrliste hält die Aufgabe an. Sie achtet
  auch auf Namen von Reitern und Listeneinträgen wie „Schlüssel“ oder „Token“. Darum kann sie ein harmloses Fenster
  treffen, zum Beispiel einen Chat, in dem diese Wörter vorkommen. Ein anderes Fenster anklicken und es noch einmal sagen.
- **Ein Stopp sieht eine getippte Aufgabe nicht, die gerade erst startet.** Nach ein paar Sekunden noch einmal anhalten.
- **Startet das Gehirn mitten in einer Aufgabe neu,** lehnt es neue Aufträge bis zu 10 Minuten lang ab. So lange gilt die
  alte Aufgabe im Aufgabenbuch noch als offen. Wartende Aufträge sind nach einem Neustart weg. Auch wer den
  Sprachdienst mitten in einem schnellen Befehl abschießt, muss bis zu 10 Minuten warten. Mit Strg+C schließt er die Aufgabe
  noch.
- **Bedenkzeit nicht unter eine halbe Sekunde stellen.** Bis der Dienst merkt, dass sich das Fenster nicht zeichnen lässt,
  vergehen bis zu etwa 0,3 Sekunden. Ist die Bedenkzeit kürzer, kann ein Satz ungesehen starten. Ein Befehl der schnellen Spur
  hat keine Bedenkzeit: Fällt das Fenster gerade dabei aus, kann ein Programm ungesehen aufgehen.
- **Höchstens 5 Aufträge warten.** Den nächsten lehnt das Gehirn ab.
- **„Untertitel der Folie …“ am Satzanfang** hält der Filter für Hintergrundgeräusch, weil Erkenner bei Stille solche Zeilen
  erfinden. Anders sagen, etwa „Ändere auf der Folie den Untertitel“.
- **„Danke“, „Vielen Dank“ und „Thank you“ sind kein Auftrag.** Auch solche Sätze erfindet der Erkenner bei Stille. Er
  verwirft sie nur, wenn sonst nichts gesagt wurde.
- **Ein neuer Satz in der Bedenkzeit ersetzt den vorigen.** Die Anzeige sagt das.
- **Andere Tasten und Klicks stören die Aufnahme nicht,** außer bei `strg_rechts` ([warum](#welche-sprechtaste)).

## Protokoll

Der Dienst schreibt je Satz eine Zeile JSON mit Zeiten und Ausgang, **nie den Satz** und nie den Namen eines unbekannten
Programms. Damit lässt sich nachsehen, wie lange etwas dauert und woran es scheitert.

- **Es ist ohne Angabe an,** auch wenn die schnelle Spur aus ist, und liegt unter
  `%LOCALAPPDATA%\VibeMind\desktop-sprache\protokoll.jsonl`. `VIBEMIND_SPRACHE_PROTOKOLL` nennt eine andere Datei, `aus`
  schaltet es ab. Fehlen `VIBEMIND_SPRACHE_PROTOKOLL` und `LOCALAPPDATA`, gibt es keines.
- **Größe:** Vor der Zeile, mit der die Datei über 1.000.000 Bytes käme, wird sie in `protokoll.jsonl.1` umbenannt und ersetzt
  die ältere. Es bleiben also höchstens zwei Dateien. Hält gerade jemand die Datei offen, lehnt Windows das Umbenennen ab, und
  sie wächst so lange weiter.
- **Keine Zeile gibt es** für das bloße Antippen der Sprechtaste und für einen Druck, den der Dienst ablehnt, weil der
  vorige Satz noch in Arbeit ist. Hängt das Laufwerk, können Zeilen fehlen: Der Dienst wartet auf das Protokoll nur beim
  Beenden, höchstens 2 Sekunden.

| Feld | Bedeutung |
|---|---|
| `zeit` | wann der Ausgang feststand |
| `ton_s` | Länge der Aufnahme in Sekunden |
| `erkennung_s`, `durchgaenge` | Dauer der Erkennung ohne das Laden des Modells; 2 Durchgänge heißt: noch einmal in der bevorzugten Sprache |
| `geraten`, `anteil` | welche Sprache das Modell zuerst vermutet hat und wie sicher, 0 bis 1 |
| `ort` | wer erkannt hat: `prozessor`, `karte` oder `dienst` ([über einen Dienst](#erkennen-über-einen-dienst)) |
| `sprache`, `sicherheit`, `kein_ton` | geltende Sprache; 0 ist sicher, je kleiner, desto unsicherer; 0 bis 1, 1 heißt: Da spricht niemand |
| `spur` | `schnell`, `gehirn` oder `keine` |
| `ausgang` | siehe unten |
| `programm` | nur bei der schnellen Spur: `editor`, `chrome`, `explorer`, `word`, `excel`, `powerpoint` |
| `bis_start_ms` | vom Loslassen der Taste bis zum Start des Programms oder zum Beginn der Übergabe |
| `seit_loslassen_ms` | vom Loslassen bis zum Ausgang; bei der schnellen Spur also samt Warten auf das Fenster |

Was nicht zutrifft oder nicht gemessen wurde, ist `null`. `bis_start_ms` ist auch im Trockenlauf und bei `gescheitert` leer.

| Ausgang | Bedeutung |
|---|---|
| `uebergeben` | Das Gehirn hat den Auftrag angenommen. Was es daraus macht, steht nicht im Protokoll |
| `abgelehnt`, `gehirn_weg`, `ungewiss` | Das Gehirn hat abgelehnt; war nicht erreichbar; hat bei der Übergabe nicht geantwortet, der Auftrag kann laufen |
| `stopp`, `bericht` | Zuruf erkannt. Ob das Anhalten geklappt hat, steht nur in der Anzeige |
| `nichts_verstanden`, `kein_ton`, `unsicher`, `floskel` | vom Filter verworfen |
| `zu_lang` | Aufnahme über 60 Sekunden oder Satz über 500 Zeichen |
| `abgebrochen` | verworfen oder angehalten. Steht dabei `bis_start_ms`, war das Programm schon gestartet |
| `not_aus` | Der Not-Aus lag, nichts gestartet |
| `fehler` | Mikrofon, Erkenner oder ein unerwarteter Fehler |
| `geoeffnet`, `vorgeholt` | Programm gestartet und Fenster gesehen; offenes Fenster nach vorn geholt |
| `gestartet_ohne_fenster` | gestartet, aber in der Wartezeit war kein Fenster zu sehen |
| `trocken` | Trockenlauf der schnellen Spur |
| `unbekanntes_programm` | Name, den die schnelle Spur nicht kennt |
| `belegt` | Es lief noch eine andere Aufgabe, oder der vorige Befehl war nicht abgeschlossen |
| `abgeloest` | Ein neuer Befehl oder Auftrag kam dazwischen |
| `gescheitert` | nicht installiert, nicht offen, kam nicht nach vorn, Windows oder Aufgabenbuch haben abgelehnt |

## Was wo bleibt

- **Im Arbeitsspeicher:** der Ton bis zur Erkennung; danach der Satz und die letzte Meldung, bis eine neue kommt oder
  der Dienst endet.
- **Bei einem Dienst:** Nur mit `VIBEMIND_SPRACHE_ERKENNUNG=dienst` verlässt jede Aufnahme den PC, samt Modellname und
  Schlüssel ([was genau](#erkennen-über-einen-dienst)).
- **Auf der Platte:** Der Sprachdienst schreibt keinen Ton, keinen Satz und keinen Schlüssel, auch nicht ins Log. Dort stehen
  nur Fehlerarten und Messwerte der Erkennung. Diese Dateien legt er an:
  - `protokoll.jsonl` und `protokoll.jsonl.1`, das [Protokoll](#protokoll)
  - im Aufgaben-Ordner `STOP` beim Not-Aus
  - im Aufgaben-Ordner je schnellem Befehl eine Aufgabe (`dt-….json`), auch im Trockenlauf. Darin stehen „Sprache: Word
    öffnen“, die Zeiten, der Ausgang und welches Programm das Fenster verdeckt hat, nicht der gesprochene Satz. Der Dienst
    löscht sie nicht
  - im Aufgaben-Ordner `beginnen.sperre`, leer. Über sie einigen sich Sprachdienst und Werkzeug-Dienst, wer beginnt. Sie
    bleibt liegen, das ist richtig so
- **Auf dem Bildschirm:** Verstandener Satz, laufende Aufträge und Berichte stehen im Fenster. Wer vor dem Bildschirm sitzt,
  liest sie mit. In Bildschirmaufnahmen fehlt das Fenster, denn der Desktop-Agent liest den ganzen Bildschirm. Darum ist
  es auch bei geteiltem Bildschirm und in Aufzeichnungen unsichtbar.
- **Auf der Konsole, nur wenn Windows das ablehnt:** Der Dienst sagt es einmal. Ab dann steht im Fenster nur, was gerade
  geschieht, und Sätze und Berichte stehen im PowerShell-Fenster des Dienstes. Das ist in Aufnahmen zu lesen, auch für den
  Desktop-Agenten; also verdecken oder auf einen anderen Bildschirm legen, der nicht aufgenommen wird. Die Ausgabe nicht in
  eine Datei umleiten: Dann gibt es keinen Ort für die Texte, und die Anzeige gilt als ausgefallen.
- **Über HTTP:** kein Text. `/stand` kann jedes Programm auf diesem Rechner rufen, darum nennt es nur die Art der letzten
  Meldung und ob etwas offen ist. Den Satz und den Bericht zeigt nur die Anzeige.
- **Im Gehirn:** Ein Befehl der schnellen Spur geht nicht dorthin. Sonst gilt: Ab der Übergabe wird der Satz behandelt wie
  ein getippter. Er steht im Plan-Verlauf und im Aufgabenbuch und geht an den Desktop-Agenten, dessen Sprachmodell nicht auf
  diesem Rechner läuft. Die Aufnahme geht nie dorthin.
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

## Abnahme der schnellen Spur

Erst wenn beide Dienste auf dem neuen Stand laufen ([Ausrollen](#schnelle-spur-ausrollen)) und der Namenshinweis gemessen ist.
Es darf keine andere Desktop-Aufgabe laufen.

### Trocken mit zehn Sätzen

```powershell
$env:VIBEMIND_SPRACHE_MIKROFON = "1"
$env:VIBEMIND_SPRACHE_SCHNELL = "trocken"
& $python -m spaces.desktop.sprache
```

Das Gehirn läuft dabei. Alle sechs Programme öffnen, zwei nach vorn holen, einmal „Öffne Xylofon“ und einmal „Öffne Word und
schreibe Hallo“ sagen. **Vorsicht beim letzten und bei jedem Satz, den er anders versteht:** Er geht ans Gehirn, und steht
beim Werkzeug-Dienst `VIBEMIND_DESKTOP_AUSFUEHREN` auf `1`, wird er echt ausgeführt. In der Bedenkzeit F9 antippen verwirft ihn.

Bei den ersten acht muss „Trockenlauf: …“ mit dem richtigen Programm dastehen, beim neunten „Das Programm kenne ich nicht“,
beim zehnten „Verstanden“. Es darf nichts aufgehen.

### Zwanzig Befehle

Den Dienst beenden und mit `an` neu starten:

```powershell
$env:VIBEMIND_SPRACHE_SCHNELL = "an"
& $python -m spaces.desktop.sprache
```

Zehn Befehle mit laufendem Gehirn, zehn ohne. Dafür muss das Gehirn nicht aus: Den Dienst mit einer Adresse starten, unter der
niemand antwortet. In diesem Teil nur mit zweimal Esc anhalten, denn „Stopp“ setzt ohne Gehirn den Not-Aus.

```powershell
$env:VIBEMIND_SPRACHE_BRAIN_URL = "http://127.0.0.1:5999"
& $python -m spaces.desktop.sprache
```

**Vor jedem der zwei Teile einen Satz zum Aufwärmen sprechen, der nicht zählt.** Der erste Satz nach jedem Start lädt das
Modell. „Danke“ genügt: Der Dienst verwirft es, und es steht nicht in der Tabelle unten.

**Bestanden:** Mindestens 18 von 20 öffnen das richtige Programm oder holen es nach vorn, und das mit `bis_start_ms`
[höchstens 2000](#die-dauer-ablesen). Keiner öffnet ein falsches.
Danach die Adresse wieder wegnehmen (`Remove-Item Env:VIBEMIND_SPRACHE_BRAIN_URL`) oder auf den alten Wert stellen und den
Dienst neu starten. Nicht bestanden: `VIBEMIND_SPRACHE_SCHNELL` wieder auf `aus`.

### Die Dauer ablesen

```powershell
$protokoll = "$env:LOCALAPPDATA\VibeMind\desktop-sprache\protokoll.jsonl"
Get-Content $protokoll -Tail 22 | ConvertFrom-Json | Where-Object spur -eq "schnell" |
  Format-Table zeit, programm, ausgang, bis_start_ms, seit_loslassen_ms
```

Die letzten 22 Zeilen sind die zwanzig Befehle und die zwei Sätze zum Aufwärmen. Fehlt ein Befehl in der Tabelle, hat der
Dienst ihn nicht als solchen verstanden; er zählt als nicht bestanden. `bis_start_ms` ist die Zeit vom Loslassen der Taste
bis zum Start des Programms. Ist sie zu groß, zeigt `erkennung_s`, wie viel davon die Erkennung war. Im Trockenlauf bleibt
`bis_start_ms` leer; dort hilft `seit_loslassen_ms`.

### Namenshinweis messen

Hört der Erkenner die Programmnamen auch bei Stille, darf die schnelle Spur nicht an: Einen eigenen Schalter für den Hinweis
gibt es nicht. Die Messung vergleicht dieselben Aufnahmen mit und ohne Hinweis. Sie nutzt fest das Modell `small` und die
Sprache `de`, egal was eingestellt ist: Für ein anderes Modell sagt sie nichts aus. Sie lädt das Modell, also vorher den
Sprachdienst beenden. Gebraucht wird zusätzlich `pytest`.

Aufnahmen mit einer Windows-Stimme erzeugen (gut nur mit einer deutschen). Der Dateiname beginnt mit dem Programm, das
herauskommen soll, oder mit `stille`:

```powershell
$proben = "$env:TEMP\sprachproben"
Add-Type -AssemblyName System.Speech
New-Item -ItemType Directory -Force $proben | Out-Null
$form = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "Sixteen", "Mono")
$stimme = New-Object System.Speech.Synthesis.SpeechSynthesizer
$saetze = @{
  "editor-1" = "Öffne den Editor"; "chrome-1" = "Starte Chrome"; "explorer-1" = "Hol den Explorer nach vorn"
  "word-1" = "Öffne Word"; "excel-1" = "Kannst du bitte Excel öffnen?"; "powerpoint-1" = "Mach PowerPoint auf"
}
foreach ($name in $saetze.Keys) {
  $stimme.SetOutputToWaveFile("$proben\$name.wav", $form)
  $stimme.Speak($saetze[$name])
}
$pause = New-Object System.Speech.Synthesis.PromptBuilder
$pause.AppendBreak([TimeSpan]::FromSeconds(3))
$stimme.SetOutputToWaveFile("$proben\stille-1.wav", $form)
$stimme.Speak($pause)
$stimme.Dispose()
```

Diese Stille ist völlig still. Aussagekräftiger sind einige Sekunden aus dem eigenen Raum, ohne dass jemand spricht, als
`stille-2.wav` (16 kHz, mono, 16 Bit). Dann messen:

```powershell
$env:VIBEMIND_SPRACHE_PROBEN = $proben
& $python -m pytest spaces/desktop/tests/test_sprache_erkennung_echt.py -s -o "addopts="
Remove-Item Env:VIBEMIND_SPRACHE_PROBEN
```

Zu sehen sind für beide Seiten die richtigen und die falschen Programme, Namen und Sätze bei Stille und die Dauer. Scheitert
der Vergleich, schadet der Hinweis: Die schnelle Spur bleibt aus.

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
- die schnelle Spur an echtem Windows: In den Tests startet eine Attrappe die Programme
- der Namenshinweis an echten Aufnahmen: ob er hilft und ob der Erkenner damit bei Stille Namen erfindet
- das Erkennen über einen echten Dienst: Die Tests sprechen nur mit einer Attrappe auf diesem Rechner
- die Sperre im Aufgaben-Ordner außerhalb von Windows: Dafür gibt es einen eigenen Zweig, und unter Windows läuft er auch in
  den Tests nicht

## Was zum Ausrollen gehört und nicht getan ist

- den Schlüssel im Gehirn und beim Sprachdienst hinterlegen, `BRAIN_HTTP_WORKERS=1` sicherstellen
- den Dienst mit dem Space starten lassen. Es gibt keine geplante Aufgabe und keinen Autostart
- die schnelle Spur, siehe unten
- für den zweiten Ausführer die [Liste beim Starter](../starter/README.md#was-zum-ausrollen-gehört-und-nicht-getan-ist)

### Schnelle Spur ausrollen

Betroffen sind die Dateien unter `spaces/desktop/sprache/`, `spaces/desktop/aufgaben.py` und `spaces/desktop/app_start.py`.
`app_start.py` ist nötig, wenn dort noch die Fassung liegt, die `blick` nur flach lädt (`import blick` ohne Bedingung): Mit ihr
startet der Sprachdienst nicht. Das Gehirn bleibt, wie es ist.

1. Warten, bis keine Desktop-Aufgabe läuft, und den Sprachdienst mit Strg+C beenden.
2. Die Dateien in den Ordner bringen, aus dem beide Dienste laufen.
3. **Den Werkzeug-Dienst neu laden** (Eintrag `spaces-desktop` in OpenFang). Er benutzt `aufgaben.py` auch, und nur mit dem
   neuen Stand nimmt er dieselbe Sperre. Läuft er mit dem alten weiter, können er und die schnelle Spur zugleich beginnen.
4. Den Sprachdienst neu starten, zuerst ohne `VIBEMIND_SPRACHE_SCHNELL`. `/healthz` muss `schnell` als `aus` nennen.
5. [Namenshinweis messen](#namenshinweis-messen), dann die [Abnahme](#abnahme-der-schnellen-spur): erst `trocken`, dann `an`.

Schon ohne den Schalter ist neu: das [Protokoll](#protokoll), die Auskunft in `/healthz`, und vor einem Auftrag sieht der
Sprachdienst nach dem Not-Aus und fragt, ob das Gehirn da ist.

**Zurückgehen:**

- Meist genügt `VIBEMIND_SPRACHE_SCHNELL` auf `aus` und ein Neustart des Sprachdienstes. Danach geht jeder Befehl wieder ans
  Gehirn, und der Erkenner bekommt keinen Hinweis mehr.
- Ganz zurück: die vorigen Dateien wieder hinlegen und beide Dienste neu starten, nicht nur einen. `beginnen.sperre`, die
  Aufgaben und das Protokoll stören den alten Stand nicht und können liegen bleiben.

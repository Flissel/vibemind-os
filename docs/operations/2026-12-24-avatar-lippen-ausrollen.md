# Personen als Figur mit Lippen-Bewegung: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Schritte, die nur lesen, sagen das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht der Betreiber selbst.

Der Bau (Plan `docs/superpowers/plans/2026-12-24-avatar-lippen.md`, Entwurf
`docs/superpowers/specs/2026-12-24-avatar-lippen-design.md`, Zweig `cc/avatar-lippen`) bringt:

- Migration 121 (`spaces/marketing/db/121_video_person.sql`, Prüfung `verify_121.sql`): Figuren der Art `person` mit
  Einwilligung, Name der Person und Ausschnitt.
- In beiden `marketing-api`, am PC und auf der VM (`api/video_setup.py`, `api/oberflaeche/marke_video.py`): Person
  anlegen auf der Markenseite, der Clip und die Liste der Personen für den Arbeiter.
- Am Rechner des Arbeiters: den Zwischenspeicher für Personen (`claw/video_figuren.py`), den Lippen-Baustein
  (`workers/lippen.py`), Figur mit Clip und Kennzeichen (`claw/video_slides.py`, `video_werkbank/vorlagen/`), den
  Renderer (`workers/video_rendern.py`) und den Arbeiter (`workers/werkbank_arbeiter.py`).
- Den Schalter im Startskript (`claw/scripts/marketing-dienste-starten.ps1`), auskommentiert.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Die Platzhalter `<psql>`,
`<mini-pc>`, `<marketing-checkout-pc>`, `<python>` und `<vorher>` bedeuten dasselbe wie in
`docs/operations/2026-12-16-video-setup-je-marke-ausrollen.md`. Zusätzlich:

- `<commit>`: der gemergte Stand von vibemind-os mit diesem Zweig auf master.
- `<vm>`: wie in der Liste vom 16.12.2026 (dort aus Welle 1b): ssh-Ziel der VM, auf der die zweite `marketing-api`
  läuft. Nicht die Docker-VM am PC, in der die Lippen-Laufzeit läuft.
- `<port>`: der Port, unter dem die Lippen-Laufzeit am Rechner des Arbeiters antwortet.
- `<lippen-container>`: der Container der Lippen-Laufzeit oder ein anderer Container derselben Docker-VM, der `free`
  kennt.
- `<messordner>`: ein leerer Ordner außerhalb des Repositorys für den Messlauf.
- `<clip>`: ein Clip der Person, die zuerst als Figur kommen soll (Anforderungen in Abschnitt 5).
- `<sprach-wav>`: eine schon gesprochene WAV von mindestens 30 Sekunden, etwa aus einem behaltenen Ton. Keine neue
  bezahlte Aufnahme.

Vorab: Claim in `002_Koordination_Live.md` (Datenbank, Schema `marketing`; `marketing-api`; Docker-VM für den Messlauf)
und im `WORKBOARD.md` setzen und sofort committen. Bei fremdem aktivem Claim nichts anfassen und nachfragen.

**Hinweis zum Zusammenführen:** Ein anderer lokaler Zweig fügt direkt hinter der Zeile mit `WERKBANK_STIMME` im
Startskript eine weitere Einstellung der Stimme ein; beide Einfügungen gehören an diese Stelle, nacheinander.

**Reihenfolge in einem Satz:** erst lesen, was im Setup der Marken steht (Abschnitt 1), dann 121 mit Probe, dann beide
APIs, dann der Arbeiter ohne Schalter (Abschnitt 3), dann der Messlauf (Abschnitt 2), erst danach der Schalter
(Abschnitt 4) und die erste Person (Abschnitt 5).

## 1. Was sich ändert, sobald der Arbeiter neu startet

Das gilt auch, solange keine Marke eine Person hat und der Schalter aus ist.

Der Arbeiter liest ab dem Neustart die Figur aus dem Video-Setup der Marke. Das gilt für jedes Werk, das ein Setup
trägt und bei dem der Erklär-Rahmen an ist (`WERKBANK_ERKLAER = '1'` im Startskript: für alle Werke). Ein Werk ohne
Setup bleibt wie heute.

- Eine gewählte Figur gilt. Hochgeladene Bildfiguren erscheinen damit erstmals im Video.
- „Keine Figur“ wirkt erstmals: Die Videos der Marke laufen ohne Figur.
- Ohne Wahl gilt die Vorgabe des Rechners (`WERKBANK_FIGUR`, heute `tux`), aber nur, wenn sie für die Marke nicht
  gesperrt ist. Sonst läuft das Video ohne Figur.
- Eine Figur aus dem Auftrag gilt nur, wenn sie die gewählte ist oder `tux` ist und `tux` für die Marke frei ist.
- Darf die Marke die gewählte Figur nicht mehr nutzen (Hinweis `figur_nicht_mehr_erlaubt`), läuft das Video ohne
  Figur.
- Lassen sich die Bilder einer hochgeladenen Bildfigur nicht holen, entsteht die Szene ohne Figur. Einen Hinweis
  gibt es dafür nicht.
- Halb fertige Videos bekommen für ihre offenen Szenen schon die neue Figur. Ein Video kann so mitten im Entstehen
  die Figur wechseln.

**Vorher lesen,** liest nur und ändert nichts. Auf dem Mini-PC:

```
printf '%s\n' "SELECT s.mandant, s.ohne_figur, s.figur, f.quelle, f.besitzer = s.mandant AS eigene, s.figur_verloren IS NOT NULL AS verloren FROM marketing.video_setup s LEFT JOIN marketing.video_figuren f ON f.kennung = s.figur ORDER BY s.mandant;" | <psql>
```

Je Zeile: `ohne_figur` `t` heißt künftig ohne Figur; eine Kennung in `figur` gilt künftig, wenn die Marke sie nutzen
darf; `verloren` `t` heißt ohne Figur. Marken ohne Zeile bekommen die Vorgabe des Rechners, wenn sie für sie frei ist.
Die Liste geht an den Betreiber. Was nicht so bleiben soll, stellt er vor dem Neustart auf der Markenseite um.

## 2. Messlauf

Er kommt vor dem Einschalten des Bausteins. Er braucht das Zeichen der Koordination und ein freies Zeitfenster, denn
die Lippen-Laufzeit teilt die Docker-VM mit anderen Diensten. Ein Lauf am 23.12.2026 brauchte rund 7 GB, mit einem
Clip von 70 Sekunden. Der Messlauf misst dasselbe mit einem vorbereiteten Clip von 10 Sekunden.

Die Lippen-Laufzeit startet der Betreiber oder die Koordination, nie diese Liste und nie der Arbeiter. Die Zeile
`WERKBANK_LIPPEN_URL` im Startskript bleibt während des Messlaufs aus: Der Ausschnitt unten nimmt die Sperrdatei der
Lippen-Läufe nicht.

**a) Clip vorbereiten.** Braucht die Laufzeit nicht. Am PC im `<marketing-checkout-pc>` auf `<commit>`, mit
`| <python> -` übergeben (in PowerShell 7 zwischen `@'` und `'@`, das schließende `'@` ganz am Anfang seiner Zeile):

```
from pathlib import Path
from spaces.marketing.workers import lippen
mess = Path(r'<messordner>')
mess.mkdir(parents=True, exist_ok=True)
print('vorbereitet:', lippen.vorbereiten(Path(r'<clip>'), mess, 'mitte'))
```

Erwartung: `vorbereitet: True`, und in `<messordner>` liegen `bereit.mp4`, `zu.png`, `halb.png`, `offen.png`. Bei
`False` anhalten: Der Clip ist kürzer als 3 Sekunden, kein MP4 oder MOV, oder ffmpeg oder ffprobe fehlt.

**b) Speicher lesen,** liest nur. In einer zweiten Shell am PC, alle 5 Sekunden, während beider Läufe:

```
while ($true) { $z = docker exec <lippen-container> free -m; "$(Get-Date -Format HH:mm:ss) $(($z -match '^(Mem|Swap):') -join ' | ')"; Start-Sleep -Seconds 5 }
```

Frei heißt die Spalte `available`, die letzte Zahl der Zeile `Mem`. Swap heißt die Spalte `free`, die letzte Zahl der
Zeile `Swap`. Notiert wird je Lauf der tiefste Stand von beiden.

**c) Zwei Läufe,** je mit eigenem Ja, nacheinander. Erst 8 Sekunden Ton, dann 30 Sekunden. Der zweite beginnt erst,
wenn der Speicher wieder auf dem Stand vor dem ersten ist. Übergabe wie in a):

```
import time
from pathlib import Path
from spaces.marketing.workers import lippen
SEK = 8                                     # zweiter Lauf: 30
mess = Path(r'<messordner>')
url = lippen.adresse({'WERKBANK_LIPPEN_URL': 'http://127.0.0.1:<port>'})
print('Laufzeit antwortet:', url is not None and lippen.erreichbar(url))
ton = mess / f'ton-{SEK}.wav'
print('Ton geschnitten:', lippen.ton_stueck(Path(r'<sprach-wav>'), 0, SEK, ton))
start = time.monotonic()
print('Ergebnis:', lippen.bewegen(url, mess / 'bereit.mp4', ton, mess / f'lippen-{SEK}.mp4'))
print('Dauer:', round(time.monotonic() - start), 's')
```

`Ergebnis: True` heißt: Die Antwort ist ein Video mit Bildspur, höchstens 200 MiB groß, und ihre Dauer weicht
höchstens 0,5 Sekunden vom Ton ab. `False` heißt abgelehnt oder kein passendes Video. `ZEITLIMIT` heißt: Nach 900
Sekunden kam keine vollständige Antwort. Bei 30 Sekunden Ton ist der vorbereitete Clip (10 Sekunden) kürzer als der
Ton. `lippen-30.mp4` darum ansehen: Springt das Bild?

**Abbruch,** sobald eine dieser Bedingungen eintritt; eine genügt: frei fällt unter 300 MiB, Swap fällt unter
1024 MiB (`free -m` zählt in MiB), oder 20 Minuten sind um. Dann den Ausschnitt mit Strg+C beenden und die Laufzeit
so anhalten, wie sie gestartet wurde (Betreiber oder Koordination). Das Ende des Ausschnitts allein beendet die
Rechnung in der Laufzeit nicht.

**d) Eintragen:**

| Lauf | Ton | Dauer | tiefster Stand frei | tiefster Stand Swap | Ergebnis | Abbruch |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8 s | | | | | |
| 2 | 30 s | | | | | |

Dazu: frei und Swap vor dem ersten Lauf, und welche Dienste in dieser Zeit in der Docker-VM liefen.

**e) Entscheidung danach** (Betreiber, mit der Koordination):

- Passt ein Lauf neben die anderen Dienste: Die Laufzeit läuft dauerhaft, der Schalter kommt an (Abschnitt 4).
- Passt er nur, wenn andere Dienste ruhen: Zeitfenster. Die Laufzeit wird von Hand gestartet. Der Schalter kann
  trotzdem an sein; außerhalb des Fensters warten Videos mit Personen und entstehen von selbst, sobald die Laufzeit
  antwortet.
- Passt er gar nicht: Umbau der Laufzeit (Modell geladen halten, Figur einmal vorbereiten) oder die Laufzeit außerhalb
  der Docker-VM. Das ist ein eigener Bau.

**f) Aufräumen** (eigenes Ja): `<messordner>` ganz löschen. Clip, Standbilder und Ergebnisse zeigen die Person.

## 3. Reihenfolge

### a) Datenbank: 121

**Regel ab jetzt** (Kopf von 118 und 121): **117 nie erneut einspielen ohne danach 118 und 121.** 117 schreibt
`pult_mandant_loeschen` neu; ohne 118 danach blieben die Fassungen einer gelöschten Marke als Waisen stehen. 117
ersetzt auch `video_setup_lesen`, `video_figuren_fuer` und `video_figur_freigabe_setzen`; ohne 121 danach fehlen im
Setup Art und Ausschnitt der Figur, und eine Person gilt dem Arbeiter als Bildfigur.

**Stand lesen,** liest nur. Auf dem Mini-PC:

```
printf '%s\n' "SELECT to_regclass('marketing.video_szenen_fassungen') IS NOT NULL AS mit_118, to_regclass('marketing.video_motive') IS NOT NULL AS mit_120, to_regprocedure('marketing.video_figuren_personen()') IS NULL AS ohne_121;" | <psql>
```

Erwartung: dreimal `t`. 121 kommt nach 120. Fehlt 118 oder 120: erst deren Listen.

**Dateien auf den Mini-PC** (eigenes Ja). Am PC in einem Checkout von vibemind-os auf `<commit>`:

```
git archive --format=tar <commit> spaces/marketing/db/121_video_person.sql spaces/marketing/db/verify_121.sql | ssh <mini-pc> 'mkdir -p ~/marketing-121 && tar -x -C ~/marketing-121'
```

Die Befehle auf dem Mini-PC unten laufen in `~/marketing-121`.

**Probe mit `ROLLBACK`** (nur die Koordination, eigenes Ja). 121 und `verify_121` laufen in **einer** Transaktion auf
der echten Datenbank, die immer zurückgerollt wird (dasselbe wie `spaces/marketing/scripts/migration_probe.py`):

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/121_video_person.sql; \
  grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_121.sql; \
  printf 'ROLLBACK;\n' ) | <psql>
```

Prüfen: kein Fehler, die Zeile `NOTICE:  verify_121 ok`, letzte Zeile `ROLLBACK`. Danach die Abfrage „Stand lesen“
noch einmal: dasselbe wie vorher.

**Sperren** (Kopf von 121): `ACCESS EXCLUSIVE` auf `marketing.video_figuren` bis zum Ende der Transaktion, auch Lesen
wartet; `ACCESS SHARE` auf `video_setup` und `video_figur_vorschlaege`. `lock_timeout` 5 s: Läuft die Frist ab, bleibt
nichts halb, und 121 lässt sich wiederholen. Bei der Probe gelten die Sperren bis `ROLLBACK`.

**Einspielen** (eigenes Ja). Auf dem Mini-PC:

```
<psql> < spaces/marketing/db/121_video_person.sql
<psql> < spaces/marketing/db/verify_121.sql
```

Erfolg: letzte Zeile von 121 `COMMIT`; `verify_121` endet mit `NOTICE:  verify_121 ok` und `ROLLBACK`. „Stand lesen“
zeigt `ohne_121` `f`. Dazu, liest nur: `printf '%s\n' "SELECT marketing.video_figuren_personen();" | <psql>` gibt
`[]`.

121 hat keine eigene Rückweg-Datei. Es ist additiv und bleibt stehen (Abschnitt 6).

### b) `marketing-api` am PC und auf der VM

Beide `marketing-api` bekommen `<commit>` und werden neu gestartet, je Rechner mit eigenem Ja, genau wie in der Liste
vom 16.12.2026, Schritt 3: **a) PC** im `<marketing-checkout-pc>`; **b) VM** (`<vm>`) erst, nachdem `<commit>` auf
`origin` liegt (Push mit eigenem Ja). Beide Rechner, denn die App kann auf jede der beiden zeigen. Erst nach a).

Laufen API oder Arbeiter mit dem neuen Stand, bevor 121 eingespielt ist: Die Liste der Personen antwortet mit 503;
das Hochladen einer Person scheitert mit 503 und entfernt den Ordner, den es eben angelegt hat; der Arbeiter schreibt
„Liste der Personen nicht lesbar“ ins Log, löscht nichts und versucht es nach 600 Sekunden
(`PERSONEN_FEHLER_ABSTAND_S`) erneut.

Erfolg (liest nur), auf beiden Rechnern: `/api/health` antwortet 200. Die Markenseite zeigt im Abschnitt „Video“ das
Formular „Neue Person als Figur“.

### c) Werkbank-Arbeiter

Eigenes Ja. Erst nach b) auf der API, von der der Arbeiter holt (seine `MARKETING_BILD_URL`). Vorher fehlen dort die
Liste der Personen und der Clip: Das Aufräumen liest dann alle zehn Minuten vergeblich und löscht nichts, und eine
Marke mit einer Person wartet.

Am PC den `<marketing-checkout-pc>` auf `<commit>` bringen (vorher `git status`, `<vorher>` notieren). Die Zeile
`WERKBANK_LIPPEN_URL` bleibt auskommentiert. Den Arbeiter neu starten. Ab hier gilt Abschnitt 1.

Erfolg, liest nur: `http://127.0.0.1:8155/` zeigt ein `letzter_lauf` nach dem Neustart, und `letztes_ergebnis` hat
nicht die Form `fehler: <Art>` (dann scheiterte der ganze Durchlauf). Im Log des Arbeiters steht keine Zeile „Liste
der Personen nicht lesbar“.

## 4. Einschalten

Erst nach der Entscheidung aus dem Messlauf (Abschnitt 2 e). Die Lippen-Laufzeit startet der Betreiber oder die
Koordination, nie der Arbeiter. Der Arbeiter fragt nur `/healthz` und schickt Läufe an `/lipsync`.

Eigenes Ja. Im Startskript vor `WERKBANK_LIPPEN_URL` das `#` entfernen und den Port der Laufzeit eintragen. Erlaubt
ist nur `http://127.0.0.1:<port>`. Jede andere Adresse gilt als nicht gesetzt; im Log steht dann „Lippen: Adresse der
Laufzeit nicht erlaubt“, und Videos mit Personen warten. Danach den Arbeiter neu starten.

Wahlweise `WERKBANK_LIPPEN_MAX_S`: Sekunden Lippen-Bewegung je Szene, Vorgabe 40 (`lippen.max_s`). Ein Wert über 600
gilt als 600. Keine Zahl, keine endliche Zahl, 0 oder weniger gibt 40.

**Was das Werk zeigt.** Jeder Hinweis kommt einmal je Werk und Tag. Die Sätze stehen in
`workers/werkbank_arbeiter.py`:

- Vor dem Sprechen wartet ein Video einer Marke mit einer Person, wenn die Zeile aus ist oder die Laufzeit auf
  `/healthz` nicht in 5 Sekunden antwortet: „Die Lippen-Bewegung für die Figur der Marke läuft gerade nicht. Das
  Video wartet.“ Gesprochen und gezählt wird dann nichts. Sobald die Laufzeit antwortet, geht es von selbst weiter.
- Ebenso, wenn sich der Clip der Person nicht holen oder nicht vorbereiten lässt: „Der Clip der Figur lässt sich
  gerade nicht holen oder nicht vorbereiten. Das Video wartet.“
- Ist der Ton schon gesprochen und scheitert ein Lauf, zeigt dieses Fenster das Standbild: „Eine Szene zeigt die
  Figur ohne Lippen-Bewegung, weil der Lauf scheiterte.“ Nichts wird neu gesprochen. Nach einem Zeitlimit oder einem
  aufgegebenen Warten auf die Sperre bekommt der Rest der Szene das Standbild ohne weiteren Lauf.
- Passt ein Fenster nicht mehr in die Sekunden je Szene: „Eine Szene zeigt die Figur teils ohne Lippen-Bewegung,
  weil die Obergrenze je Szene erreicht war.“
- Wird eine Szene aus dem behaltenen Ton neu gebaut („Bild neu“ im Reel mit Motiven), wartet sie nur, wenn das Setup
  nicht lesbar ist oder der Clip nicht bereit ist. Läuft nur die Laufzeit nicht, entsteht sie: Lippen-Clips kommen aus
  dem Speicher, fehlt einer, gibt es das Standbild mit Hinweis. Ist die Zeile aus, bekommt jedes Fenster das
  Standbild, auch wenn ein Clip im Speicher liegt.
- Wartet eine solche Szene, gelten ihr behaltener Ton und der Ordner des Auftrags als benutzt. Die Frist des täglichen
  Aufräumens (14 Tage) zählt ab dem Warten; nichts Bezahltes verfällt durch das Warten.

Erfolg: Ein Video einer Marke mit Person wartet nicht mehr mit dem ersten Satz oben, und eine Szene mit der großen
Figur zeigt bewegte Lippen (Abschnitt 5 c).

## 5. Vor der ersten Person

### a) Voraussetzungen

- Die Einwilligung liegt vor. Ist die Person nicht der Betreiber, schriftlich. Das Schriftstück liegt in Stufe 1 nicht
  im Haus; die Markenseite hält nur fest, wer wann bestätigt hat.
- Der Clip zeigt das Gesicht von vorn, ruhig, 10 bis 20 Sekunden, höchstens 48 MiB (50 331 648 Bytes; die Meldung
  der Seite sagt „48 MB“), MP4 oder MOV. Genommen werden die ersten 10 Sekunden, als Quadrat aus der Mitte, dem
  Anfang oder dem Ende der längeren Kante. Unter 3 Sekunden lässt er sich nicht vorbereiten.
- Hochgeladen wird nur über die `marketing-api`, von der der Arbeiter holt (Prüfung wie in der Liste vom 16.12.2026,
  Schritt 5 Punkt 2). Der Clip liegt nur in der Ablage dieser API.

### b) Anlegen und wählen

Eigenes Ja, weil es die Datenbank und die Ablage ändert. Markenseite, Abschnitt „Video“, „Neue Person als Figur“:
Name der Figur, Name der Person, Clip, Ausschnitt, Art der Einwilligung, das Kästchen. Danach in der Auswahl der Figur
die Person („(eigene Person)“) wählen und speichern.

### c) Erstes Video prüfen

Eine Szene mit der großen Figur (erste oder letzte Szene, oder ein Schritt der Vorlage `avatar`) zeigt bewegte
Lippen; der kleine Kreis zeigt das Standbild. Jede Szene zeigt „KI-generiert“: quer unten rechts, hochkant oben rechts
in der sicheren Zone. Bei Abweichung anhalten und den Befund der Bau-Sitzung geben.

### d) Widerruf: wo Kopien liegen und wann sie gehen

Widerrufen heißt: an der Person „Einwilligung widerrufen und löschen“, über dieselbe `marketing-api`, über die
hochgeladen wurde; nur dort liegt der Clip. Zeile und Clip an der API gehen sofort. Kein neues Werk nutzt die Person
danach, denn das Setup nennt sie nicht mehr. Die Marke hat dann keine Figur gewählt; ihre Videos nehmen die Vorgabe
des Rechners (heute `tux`), wenn sie für die Marke frei ist, sonst laufen sie ohne Figur.

Am Rechner des Arbeiters liegen Kopien an vier Stellen:

- **Zwischenspeicher** (`WERKBANK_FIGUREN_ABLAGE`, sonst `<MARKETING_STIL_ABLAGE>\_figuren`, sonst
  `vibemind_werkbank_figuren` im Temp-Verzeichnis): Clip, vorbereiteter
  Clip, Standbilder, Lippen-Clips. Der Arbeiter liest beim Start und danach höchstens stündlich
  (`PERSONEN_ABSTAND_S`, 3600 s) die Liste der Personen und entfernt jede Person, die nicht mehr darin steht. Lässt
  sich die Liste nicht lesen, wird nichts gelöscht; der nächste Versuch kommt nach `PERSONEN_FEHLER_ABSTAND_S` (600 s).
- **Ordner der Szene** (`%LOCALAPPDATA%\VibeMind\werkbank\<auftrag>\s<nr>`): Vor dem Sprechen legt der Arbeiter dort
  die Marke `person.marke`. Auf jedem Weg aus Sprechen und Rendern einer Szene mit Person leert er den Ordner bis auf
  den Ton der Szene, auch wenn sie scheitert; nach einer fertigen Szene geht der Ordner ganz. Etwas bleibt nur nach
  einem Absturz liegen oder wenn sich eine Datei nicht löschen lässt; dann bleibt auch die Marke. Das stündliche
  Aufräumen leert markierte Ordner, deren Marke und Dateien älter als `LIPPEN_RESTE_S` (3600 s) sind, und entfernt alte
  Lippen-Clips.
- **Spiegel des Renderers** (`video_werkbank\renders\szene-<8 Zeichen>` im Checkout): Der Renderer legt die Marke
  zuerst an und entfernt sie zuletzt. Nach einem Absturz entfernt das stündliche Aufräumen markierte Spiegel, die
  älter als `LIPPEN_RESTE_S` sind.
- **Ordner zum Zusammenfügen** (`%LOCALAPPDATA%\VibeMind\werkbank\<auftrag>\video`): Sind alle Szenen fertig, holt
  der Arbeiter jeden Szenen-Clip hierher und fügt daraus das Video. Die Clips zeigen die Person. Im Normalfall
  entfernt er danach jede Datei, die er dort angelegt hat, auch wenn das Zusammenfügen scheitert. Nach einem Absturz
  mitten im Zusammenfügen bleiben sie liegen, ohne Marke. Kein Aufräumen deckt diesen Ordner ab, weder das stündliche
  noch das tägliche. Ein späterer Versuch, dasselbe Video zusammenzufügen, entfernt nur Dateien mit denselben Namen.
  Was dann noch liegt, bleibt, bis der Ordner von Hand geleert wird (eigenes Ja).

**Schlimmster Fall** für die ersten drei Stellen, solange die Liste lesbar ist und ein Arbeiter läuft. Für den Ordner
zum Zusammenfügen gibt es keine Frist (siehe oben). Aufgeräumt wird am Anfang eines Durchlaufs; zwischen zwei
Durchläufen liegen 30 Sekunden (`TAKT_S`).

- Zwischenspeicher: spätestens `PERSONEN_ABSTAND_S` (eine Stunde) plus die Dauer des gerade laufenden Durchlaufs plus
  30 Sekunden nach dem Widerruf.
- Reste nach einem Absturz: spätestens `LIPPEN_RESTE_S` + `PERSONEN_ABSTAND_S` (zwei Stunden) plus die Dauer eines
  Durchlaufs plus 30 Sekunden nach der letzten Datei im Ordner.
- Für diese drei Stellen zusammen also rund zwei Stunden. Eine Szene, die beim Widerruf schon gebaut wird, baut mit
  der Person zu Ende.

Es bleiben: fertige Szenen und Videos mit der Person an der API, mit ihrem Kennzeichen. Die Markenseite sagt das beim
Widerrufen („Fertige Videos mit dieser Person bleiben bestehen.“).

## 6. Zurück

Je Schritt mit eigenem Ja.

- **Baustein aus:** die Zeile `WERKBANK_LIPPEN_URL` wieder auskommentieren und den Arbeiter neu starten. Videos mit
  Personen warten dann vor dem Sprechen. Szenen aus dem behaltenen Ton entstehen weiter, mit dem Standbild und dem
  Hinweis (Abschnitt 4).
- **Andere Figur:** im Setup der Marke eine andere Figur wählen und speichern. Das wirkt ohne Neustart für die nächsten
  Szenen.
- **Person entfernen:** widerrufen (Abschnitt 5 d).
- **Ganz zurück:** den vorigen Stand auschecken und beide `marketing-api` (am PC und auf der VM) und den Arbeiter neu
  starten, wie in der Liste vom 16.12.2026. Der
  alte Arbeiter liest die Figur nicht aus dem Setup und räumt den Zwischenspeicher der Personen nicht auf. Darum vorher
  jede Person widerrufen und das Aufräumen abwarten (Abschnitt 5 d), oder den Zwischenspeicher danach von Hand leeren
  (eigenes Ja).
- **Datenbank:** 121 bleibt stehen; es ist additiv. **Nie 117 ohne danach 118 und 121** (Abschnitt 3 a).

## 7. Ungeprüft am echten Rechner

- Speicher und Dauer eines Lippen-Laufs mit vorbereitetem Clip. Das ist der Messlauf (Abschnitt 2).
- Ob die Lippen-Laufzeit einen Auftrag zur Zeit bearbeitet. Der Arbeiter schickt nie zwei zugleich (Sperrdatei). Nach
  einem Zeitlimit bleibt die Sperrdatei liegen, bis sie verfällt (960 Sekunden ohne Auffrischen); ob die Laufzeit dann
  noch am alten Auftrag rechnet, ist offen.
- Hochladen von 48 MiB über den Weg zur API. Zwischenstationen können kleinere Grenzen haben.
- Wie die Lippen bei einem Clip aus dem Alltag aussehen. Die Probe hatte ein ruhiges Gesicht von vorn.
- Die Lage des Kennzeichens in einem echten Video: quer unten rechts, hochkant oben rechts in der sicheren Zone.
- Ein Widerruf von Anfang bis Ende, bis der Zwischenspeicher am Rechner des Arbeiters leer ist. Danach von Hand in
  `%LOCALAPPDATA%\VibeMind\werkbank\*\video` nachsehen: Dort räumt kein Durchlauf auf (Abschnitt 5 d).
- Der Lippen-Clip in der Figur ist mit einem echten Render nur quer und in der Figur des Rahmens belegt
  (`workers/tests/test_video_rendern.py::test_echter_render_zeigt_clip`), hochkant und im Schritt `avatar` nicht.

## 8. Bekannte Reste

- Lippen nur in der großen Figur. Der kleine Kreis zeigt ein Standbild.
- Kein Deckel über das ganze Video, nur je Szene (`WERKBANK_LIPPEN_MAX_S`).
- Der Zuschnitt findet das Gesicht nicht selbst. Er nimmt die Mitte, den Anfang oder das Ende der längeren Kante.
- Den Ausschnitt einer Person ändert keine Seite. Ändert er sich in der Datenbank, bereitet der Arbeiter aus dem Clip
  im Zwischenspeicher neu vor, und die Lippen-Clips dieser Fassung gehen.
- Fertige Videos bleiben nach einem Widerruf.
- Die Video-Regie ist nicht angeschlossen. Ihre Schnittstelle steht im Entwurf.
- In Stufe 1 zeigt eine Marke zur Zeit eine Person: die im Setup gewählte. Eine Person je Video wählen ist ein
  Folgebau, ebenso das Ablegen des Schriftstücks der Einwilligung.
- Ein hochgeladener Clip wird an Größe und Kennung (`ftyp`) geprüft und daran, ob die Vorbereitung ihn lesen kann.
  Eine strengere Prüfung seines Aufbaus gibt es nicht.
- Ein zweiter Prozess am selben Checkout (ein Probe-Skript, ein Testlauf), der den Durchlauf des Arbeiters ruft, räumt
  ebenfalls stündlich auf, auch markierte Ordner und Spiegel. Die Regel „älter als 3600 Sekunden“ (`LIPPEN_RESTE_S`)
  schützt eine laufende Szene, solange zwischen zwei Schreibvorgängen in ihrem Ordner weniger Zeit liegt. Am längsten
  ist ein Lippen-Aufruf: Er wartet höchstens `WARTEN_MAX_S` (1920 s) auf die Sperre und tauscht höchstens `ZEIT_S`
  (900 s) mit der Laufzeit aus, zusammen 2820 s; danach frischt der Arbeiter die Marke auf. Das gilt nur, solange diese
  beiden Werte in `workers/lippen.py` so bleiben.
- Nach einem Absturz mitten im Zusammenfügen eines Videos bleiben die geholten Szenen-Clips im Ordner zum
  Zusammenfügen (`<auftrag>\video`) liegen. Sie zeigen die Person, tragen keine Marke, und kein Aufräumen deckt den
  Ordner ab; sicher leer wird er nur von Hand (Abschnitt 5 d).

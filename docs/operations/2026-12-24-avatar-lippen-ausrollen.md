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
- `<figuren-ablage>`: der Zwischenspeicher der Figuren, den der Arbeiter nutzt (`WERKBANK_FIGUREN_ABLAGE`, sonst
  `<MARKETING_STIL_ABLAGE>\_figuren`, sonst `vibemind_werkbank_figuren` im Temp-Verzeichnis; `video_figuren.ablage`).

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
- Lassen sich die Bilder einer hochgeladenen Bildfigur nicht holen, entsteht die Szene ohne Figur, ohne Warten. Das
  Werk bekommt dazu einmal je Tag den Hinweis „Die Figur der Marke ließ sich gerade nicht holen. Dieses Video entsteht
  ohne sie.“ (`SATZ_FIGUR_NICHT_BEREIT`). Das betrifft auch Marken ohne Person: Die Stimme ist dann schon bezahlt.
  Die Prüfseite zeigt ihn am selben Tag (Abschnitt 4, „Was das Werk zeigt“).
- Halb fertige Videos bekommen für ihre offenen Szenen schon die neue Figur. Ein Video kann so mitten im Entstehen
  die Figur wechseln.

Dazu kommt Betrieb, der mit dem Neustart beginnt, auch ohne Person und mit Schalter aus:

- Je Durchlauf und Werk mit Setup wird die Figur bestimmt. Für eine hochgeladene Bildfigur heißt das ein Holversuch
  bei der API, solange ihre Bilder nicht vollständig im Zwischenspeicher liegen. Eine Person wird je Durchlauf einmal
  bestimmt, nicht je Werk; ließ sich ihr Clip nicht holen oder vorbereiten, wird es 600 Sekunden lang
  (`PERSON_NICHT_BEREIT_S`) nicht neu versucht.
- Beim Start und danach höchstens stündlich (nach einer nicht lesbaren Liste alle 600 Sekunden) liest der Arbeiter
  die Liste der Personen bei der API und räumt auf: den Zwischenspeicher der Personen, markierte Ordner von Szenen,
  markierte Spiegel des Renderers und alte Ordner zum Zusammenfügen (Abschnitt 5 d). Die drei Ordner-Aufräumer laufen
  auch, wenn die Liste nicht lesbar ist.

**Vorher lesen,** liest nur und ändert nichts. Auf dem Mini-PC:

```
printf '%s\n' "SELECT s.mandant, s.ohne_figur, s.figur, f.quelle, f.besitzer = s.mandant AS eigene, s.figur_verloren IS NOT NULL AS verloren FROM marketing.video_setup s LEFT JOIN marketing.video_figuren f ON f.kennung = s.figur ORDER BY s.mandant;" | <psql>
```

Je Zeile: `ohne_figur` `t` heißt künftig ohne Figur; eine Kennung in `figur` gilt künftig, wenn die Marke sie nutzen
darf; `verloren` `t` heißt ohne Figur. `verloren` steht nur bei Marken, die die Figur einer ANDEREN Marke gewählt
hatten, als diese sie löschte (`db/117_video_setup.sql`, `video_figur_loeschen`). Löscht oder widerruft eine Marke
ihre eigene Figur, ist ihr `figur` danach leer und `verloren` `f`: Sie bekommt die Vorgabe des Rechners wie eine Marke
ohne Wahl. Marken ohne Zeile oder mit leerem `figur` bekommen die Vorgabe des Rechners, wenn sie für sie frei ist.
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

Laufen API oder Arbeiter mit dem neuen Stand, bevor 121 eingespielt ist: Die Markenseite zeigt das Formular für
Personen nicht (sie prüft, ob es die Funktion aus 121 gibt; ohne Antwort gilt nein). Die Liste der Personen antwortet
mit 503; ein Hochladen direkt an die API vorbei an der Seite scheitert mit 503 und entfernt den Ordner, den es eben
angelegt hat; der Arbeiter schreibt
„Liste der Personen nicht lesbar“ ins Log, löscht nichts und versucht es nach 600 Sekunden
(`PERSONEN_FEHLER_ABSTAND_S`) erneut.

Erfolg (liest nur), auf beiden Rechnern: `/api/health` antwortet 200. Die Markenseite zeigt im Abschnitt „Video“ das
Formular „Neue Person als Figur“, erst wenn 121 eingespielt ist.

### c) Werkbank-Arbeiter

Eigenes Ja. Erst nach b) auf der API, von der der Arbeiter holt (seine `MARKETING_BILD_URL`). Vorher fehlen dort die
Liste der Personen und der Clip: Das Aufräumen liest dann alle zehn Minuten vergeblich und löscht nichts, und eine
Marke mit einer Person wartet.

Am PC den `<marketing-checkout-pc>` auf `<commit>` bringen (vorher `git status`, `<vorher>` notieren). Die Zeile
`WERKBANK_LIPPEN_URL` bleibt auskommentiert. Den Arbeiter neu starten, und zwar nur, wenn gerade keine Szene entsteht
(Abschnitt 4). Ab hier gilt Abschnitt 1.

Erfolg, liest nur: `http://127.0.0.1:8155/` zeigt ein `letzter_lauf` nach dem Neustart, und `letztes_ergebnis` hat
nicht die Form `fehler: <Art>` (dann scheiterte der ganze Durchlauf). Im Log des Arbeiters steht keine Zeile „Liste
der Personen nicht lesbar“.

## 4. Einschalten

Erst nach der Entscheidung aus dem Messlauf (Abschnitt 2 e). Die Lippen-Laufzeit startet der Betreiber oder die
Koordination, nie der Arbeiter. Der Arbeiter fragt nur `/healthz` und schickt Läufe an `/lipsync`.

**Vorher prüfen, wo der Zwischenspeicher liegt,** liest nur: `<figuren-ablage>` muss auf einem lokalen Laufwerk
liegen, das weder synchronisiert (kein Cloud-Ordner) noch gesichert wird. Dort liegen Clip, Standbilder und
Lippen-Clips der Person, und die Sperrdatei der Läufe verlässt sich auf exklusives Anlegen und Zeitstempel dieses
Laufwerks. Liegt er anders: zuerst `WERKBANK_FIGUREN_ABLAGE` auf einen solchen Ordner setzen (eigenes Ja).

**Sperre einmal üben** (eigenes Ja, legt nur die Sperrdatei an und entfernt sie wieder). Der Messlauf nimmt die
Sperre nicht; sie ist an diesem Ort also noch nie gelaufen. Bei auskommentierter Zeile, also ohne Lippen-Lauf, am PC
im `<marketing-checkout-pc>` auf `<commit>`, Übergabe wie in Abschnitt 2 a):

```
from pathlib import Path
from spaces.marketing.claw import video_figuren
from spaces.marketing.workers import lippen
s = lippen.Sperre(Path(r'<figuren-ablage>') / video_figuren.SPERRE)
s.nehmen()
print('genommen:', s.besitzt())
s.freigeben()
print('wieder frei:', not s.pfad.exists())
```

Erwartung: zweimal `True`, nach wenigen Sekunden. Wartet es länger als eine Minute oder endet es mit
`SperreAufgegeben`: mit Strg+C beenden und anhalten; an diesem Ort nicht einschalten.

**Neustart des Arbeiters nur, wenn gerade keine Szene entsteht.** Ein Neustart während der Lippen-Bewegung einer Szene
lässt diese Szene beim nächsten Durchlauf noch einmal sprechen (bezahlt). Ruhig ist er direkt nachdem
`http://127.0.0.1:8155/` ein neues `letzter_lauf` zeigt (danach ruht er 30 Sekunden, `TAKT_S`) und wenn in
`%LOCALAPPDATA%\VibeMind\werkbank\*\s*` keine Datei `person.marke` liegt, die jünger als eine Stunde ist (ältere sind
Reste für das stündliche Aufräumen). Das gilt für jeden Neustart in dieser Liste.

Eigenes Ja. Im Startskript vor `WERKBANK_LIPPEN_URL` das `#` entfernen und den Port der Laufzeit eintragen. Erlaubt
ist nur `http://127.0.0.1:<port>`. Jede andere Adresse gilt als nicht gesetzt; im Log steht dann „Lippen: Adresse der
Laufzeit nicht erlaubt“, und Videos mit Personen warten. Danach den Arbeiter neu starten (wie eben beschrieben).

Wahlweise `WERKBANK_LIPPEN_MAX_S`: Sekunden Lippen-Bewegung je Szene, Vorgabe 40 (`lippen.max_s`). Ein Wert über 600
gilt als 600. Keine Zahl, keine endliche Zahl, 0 oder weniger gibt 40.

**Was das Werk zeigt.** Jeder Hinweis kommt einmal je Werk und Tag, die am fertigen Video (Abschnitt 5 d) einmal je
Fassung des Videos. Die Sätze stehen in
`workers/werkbank_arbeiter.py`. Der Arbeiter legt sie am Werk ab (Feld `hinweise` der Werkbank-Daten des Werks), die
Prüfseite des Videos zeigt den gespeicherten Satz (`api/oberflaeche/werkbank_pruefen.py`, `gespeicherte_hinweise`),
jeden Satz einmal:

- `lippen_wartet_*` und `person_nicht_bereit_*` (das Video wartet): nur am Tag des Hinweises und nur, solange eine
  Szene des Werks auf ihren Clip wartet.
- `lippen_ausgefallen_*`, `lippen_gekappt_*` und `figur_nicht_bereit_*` (eine Szene entstand ohne Lippen-Bewegung oder
  ohne Figur): nur am Tag des Hinweises, auch wenn das Video schon fertig ist. Am nächsten Tag ist der Satz von der
  Seite weg; welche Szene es war, steht nicht dabei.
- `person_widerrufen_f<n>` und `person_ungeprueft_f<n>` (Abschnitt 5 d): solange das Video des Werks die Fassung `n`
  ist.

- Vor dem Sprechen wartet ein Video einer Marke mit einer Person, wenn die Zeile aus ist oder die Laufzeit auf
  `/healthz` nicht in 5 Sekunden antwortet: „Die Lippen-Bewegung für die Figur der Marke läuft gerade nicht. Das
  Video wartet.“ Gesprochen und gezählt wird dann nichts. Sobald die Laufzeit antwortet, geht es von selbst weiter.
- Ebenso, wenn sich der Clip der Person nicht holen oder nicht vorbereiten lässt: „Der Clip der Figur lässt sich
  gerade nicht holen oder nicht vorbereiten. Das Video wartet.“ Der nächste Versuch für diese Person kommt nach 600
  Sekunden (`PERSON_NICHT_BEREIT_S`), mit einer neuen Fassung oder einem neuen Ausschnitt sofort.
- Lässt sich eine hochgeladene Bildfigur nicht holen, wartet nichts: „Die Figur der Marke ließ sich gerade nicht
  holen. Dieses Video entsteht ohne sie.“ (Abschnitt 1).
- Ist der Ton schon gesprochen und scheitert ein Lauf, zeigt dieses Fenster das Standbild: „Eine Szene zeigt die
  Figur ohne Lippen-Bewegung, weil der Lauf scheiterte.“ Nichts wird neu gesprochen. Nach einem Zeitlimit oder einem
  aufgegebenen Warten auf die Sperre bekommt der Rest der Szene das Standbild ohne weiteren Lauf.
- Danach gilt die Laufzeit 960 Sekunden lang (`lippen.SPERRE_S`) als nicht bereit, ohne gefragt zu werden: Videos mit
  Personen warten in dieser Zeit vor dem Sprechen mit dem ersten Satz oben, auch das nächste Werk im selben
  Durchlauf. Eine Laufzeit, die auf `/healthz` antwortet, aber am Auftrag hängt, lässt so nicht jede weitere Szene
  sprechen und ins Zeitlimit laufen. Das Log sagt „Lippen-Laufzeit eingestellt (Zeitlimit)“. Szenen aus dem
  behaltenen Ton entstehen weiter wie unten.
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
danach, denn das Setup nennt sie nicht mehr. Die Marke hat dann keine Figur gewählt: Ihr `figur` ist leer, und
`figur_verloren` wird bei ihr nicht gesetzt (das geschieht nur bei anderen Marken, die die Figur gewählt hatten, und
eine Person wählt nie eine andere Marke). Ihre Videos nehmen darum die Vorgabe des Rechners (heute `tux`), wenn sie für
die Marke frei ist, sonst laufen sie ohne Figur; wie in Abschnitt 1 für eine leere Wahl.

Widerruft jemand über die andere `marketing-api`, liegt der Clip dort nicht. Dann sagt die Markenseite statt
„gelöscht“: „Die Einwilligung ist widerrufen und der Eintrag ist gelöscht. Der hochgeladene Clip liegt aber nicht an
diesem Zugang und muss am anderen Zugang gelöscht werden. Bitte gib dem Betreiber Bescheid.“ Ebenso, wenn die Ablage
dort nicht eingerichtet ist. Im Log dieser API steht eine Warnung ohne Kennung und Namen. Den Ordner des Clips
entfernt dann der Betreiber an der API, über die hochgeladen wurde (eigenes Ja).

Liegt der Ordner an diesem Zugang, lässt sich aber nicht entfernen (gesperrte Datei, fehlendes Recht, eine
Verknüpfung an seiner Stelle), sagt die Markenseite: „Die Einwilligung ist widerrufen und der Eintrag ist gelöscht.
Der hochgeladene Clip liegt aber noch an diesem Zugang: Er ließ sich nicht entfernen. Der Betreiber muss ihn von Hand
entfernen.“ Im Log steht ein Fehler ohne Kennung, Marke und Pfad. Die Art der Störung (Klasse der Ausnahme) steht
nur dabei, wenn das Entfernen mit einer Ausnahme scheiterte. Bei einer Verknüpfung an der Stelle des Ordners und bei
einem Ordner, der ohne Ausnahme liegen blieb, steht ein fester Satz ohne Klasse. Ein zweiter Widerruf findet den
Eintrag nicht mehr; den Ordner `<Ablage>\_figuren\<kennung>` entfernt dann der Betreiber an dieser API von Hand
(eigenes Ja).

Am Rechner des Arbeiters liegen Kopien an vier Stellen:

- **Zwischenspeicher** (`WERKBANK_FIGUREN_ABLAGE`, sonst `<MARKETING_STIL_ABLAGE>\_figuren`, sonst
  `vibemind_werkbank_figuren` im Temp-Verzeichnis): Clip, vorbereiteter
  Clip, Standbilder, Lippen-Clips. Der Arbeiter liest beim Start und danach höchstens stündlich
  (`PERSONEN_ABSTAND_S`, 3600 s) die Liste der Personen und entfernt jede Person, die nicht mehr darin steht. Lässt
  sich die Liste nicht lesen, wird nichts gelöscht; der nächste Versuch kommt nach `PERSONEN_FEHLER_ABSTAND_S` (600 s).
- **Ordner der Szene** (`%LOCALAPPDATA%\VibeMind\werkbank\<auftrag>\s<nr>`): Vor dem Sprechen legt der Arbeiter dort
  die Marke `person.marke`. Auf jedem Weg aus Sprechen und Rendern einer Szene mit Person leert er den Ordner bis auf
  den Ton der Szene, auch wenn sie scheitert; nach einer fertigen Szene geht der Ordner ganz. Etwas bleibt nur nach
  einem Absturz liegen oder wenn sich eine Datei nicht löschen lässt; dann bleiben auch die Marke und der Ordner. Das
  stündliche
  Aufräumen leert markierte Ordner, deren Marke und Dateien älter als `LIPPEN_RESTE_S` (3600 s) sind, und entfernt alte
  Lippen-Clips.
- **Spiegel des Renderers** (`video_werkbank\renders\szene-<8 Zeichen>` im Checkout): Der Renderer legt die Marke
  zuerst an und entfernt sie zuletzt. Nach einem Absturz entfernt das stündliche Aufräumen markierte Spiegel, die
  älter als `LIPPEN_RESTE_S` sind.
- **Ordner zum Zusammenfügen** (`%LOCALAPPDATA%\VibeMind\werkbank\<auftrag>\video`): Sind alle Szenen fertig, holt
  der Arbeiter jeden Szenen-Clip hierher und fügt daraus das Video. Die Clips zeigen die Person. Im Normalfall
  entfernt er danach jede Datei, die er dort angelegt hat, auch wenn das Zusammenfügen scheitert. Nach einem Absturz
  mitten im Zusammenfügen bleiben sie liegen, ohne Marke. Das stündliche Aufräumen leert einen solchen Ordner, wenn
  seine neueste Datei älter als `ZUSAMMEN_RESTE_S` (24 Stunden) ist, und entfernt ihn dann, wenn er leer ist. Eine
  Datei mit Zeitstempel in der Zukunft hält ihn; Unterordner und Verknüpfungen darin fasst es nicht an. Das läuft
  auch, wenn die Liste der Personen nicht lesbar ist.

**Schlimmster Fall,** solange ein Arbeiter läuft; für den Zwischenspeicher muss die Liste lesbar sein. Aufgeräumt
wird am Anfang eines Durchlaufs; zwischen zwei Durchläufen liegen 30 Sekunden (`TAKT_S`).

- Zwischenspeicher: spätestens `PERSONEN_ABSTAND_S` (eine Stunde) plus die Dauer des gerade laufenden Durchlaufs plus
  30 Sekunden nach dem Widerruf.
- Reste nach einem Absturz: spätestens `LIPPEN_RESTE_S` + `PERSONEN_ABSTAND_S` (zwei Stunden) plus die Dauer eines
  Durchlaufs plus 30 Sekunden nach der letzten Datei im Ordner.
- Für diese drei Stellen zusammen also rund zwei Stunden.
- Ordner zum Zusammenfügen nach einem Absturz: spätestens `ZUSAMMEN_RESTE_S` + `PERSONEN_ABSTAND_S` (25 Stunden) plus
  die Dauer eines Durchlaufs plus 30 Sekunden nach der neuesten Datei darin.

Es bleiben: fertige Szenen und Videos mit der Person an der API, mit ihrem Kennzeichen. Videos, die beim Widerruf in
Arbeit sind, behalten die schon gebauten Szenen mit der Person und werden damit fertig; nur noch nicht gebaute Szenen
entstehen ohne sie. Eine Szene, die beim Widerruf schon gebaut wird, baut mit der Person zu Ende. Die Markenseite
sagt das beim Widerrufen: „Fertige Videos mit dieser Person bleiben bestehen. Videos, die gerade in Arbeit sind,
behalten die schon gebauten Szenen mit der Person und werden damit fertig. Wer das nicht will, verwirft solche Videos
vorher.“ Ein Werk, das ohne die Person weiterlaufen soll, also vor dem Widerruf verwerfen. Videos in Arbeit beim
Widerruf anzuhalten ist ein Folgebau (Abschnitt 8).

**Hinweis am fertigen Video.** Bevor der Arbeiter den Clip einer Szene mit einer Person meldet, vermerkt er deren
Kennung und Fassung im Ordner des Auftrags (`%LOCALAPPDATA%\VibeMind\werkbank\<aid8>\personen.json`, kein Name). Geht
die Antwort auf die Meldung verloren, steht die Person also trotzdem im Vermerk. Direkt bevor er das Video
zusammenfügt, vergleicht er den Vermerk mit der Liste der gültigen Personen, mit derselben Abfrage und derselben Regel
wie das stündliche Aufräumen. Ist eine vermerkte Person nicht mehr gültig (auch: eine andere Fassung), bekommt das Werk
„Dieses Video zeigt eine Person, deren Einwilligung inzwischen widerrufen ist. Prüfe es vor der Freigabe oder verwirf
es.“ Sonst kommt „Ob die Person in diesem Video noch eingewilligt hat, ließ sich gerade nicht prüfen. Prüfe es vor der
Freigabe.“, wenn

- die Liste der Personen nicht lesbar ist,
- der Vermerk da ist, sich aber nicht lesen lässt (kaputt, zu groß, ein Ordner oder eine Verknüpfung an seiner
  Stelle); dann nie „widerrufen“, denn niemand weiß, wer darin stand. Ein solcher Vermerk wird nicht ersetzt,
- oder das Vermerken einer Szene scheiterte. Die Szene wird dann trotzdem gemeldet (ihr Ton ist bezahlt); der
  Arbeiter merkt sich den Auftrag nur im Speicher.

Die Prüfseite zeigt den Satz, solange das Video diese Fassung ist. Kommt der Hinweis nicht beim Server an (Netz,
Zeitlimit, Serverfehler), schickt der Arbeiter ihn in jedem weiteren Durchlauf neu, bis der Server ihn nimmt
(dieselbe Liste wie für andere nachzuholende Meldungen); lehnt der Server ihn ab (4xx), steht das nur im Log. Es
bleibt ein Hinweis: Das Video wird trotzdem zusammengefügt und gemeldet, und der Selbstlauf übergibt ohnehin nie an
Sales. Den Vermerk frischt jeder Durchlauf für jeden Auftrag auf, den er bearbeitet; das tägliche Aufräumen löscht ihn
erst, wenn 14 Tage lang kein Durchlauf den Auftrag hatte.

Was weiterhin keinen Hinweis gibt:

- Ein Widerruf, nachdem das Video zusammengefügt ist. Vor dem Übergeben an Sales also bei einem älteren Video selbst
  prüfen.
- Ein gescheitertes Vermerken, wenn der Arbeiter vor dem Zusammenfügen neu startet: Die Merkliste liegt nur im
  Speicher und geht mit dem Neustart verloren. Ebenso gehen noch nicht nachgeholte Hinweise mit einem Neustart
  verloren.
- Ein Auftrag, den 14 Tage lang kein Durchlauf hatte und der danach zusammengefügt wird: Sein Vermerk ist weg.

Und zu viel: Der Vermerk sammelt jede Person, die je eine Szene des Auftrags hatte, auch eine, deren Meldung danach
scheiterte. Wurde eine Szene später ohne sie neu gebaut, kann der Hinweis kommen, obwohl das Video sie nicht mehr zeigt.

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
  noch am alten Auftrag rechnet, ist offen. So lange warten Videos mit Personen vor dem Sprechen (Abschnitt 4).
- Die Sperrdatei am echten Ort des Zwischenspeichers. Der Messlauf nimmt sie nicht; geübt wird sie einmal vor dem
  Einschalten (Abschnitt 4). Der Ort muss lokal sein, nicht synchronisiert und nicht gesichert.
- Ein Neustart des Arbeiters mitten in einer Szene mit Person: Die Szene wird beim nächsten Durchlauf noch einmal
  gesprochen (bezahlt). Darum nur neu starten, wenn keine Szene entsteht (Abschnitt 4).
- Hochladen von 48 MiB über den Weg zur API. Zwischenstationen können kleinere Grenzen haben.
- Wie die Lippen bei einem Clip aus dem Alltag aussehen. Die Probe hatte ein ruhiges Gesicht von vorn.
- Die Lage des Kennzeichens in einem echten Video: quer unten rechts, hochkant oben rechts in der sicheren Zone.
- Ein Widerruf von Anfang bis Ende, bis der Zwischenspeicher am Rechner des Arbeiters leer ist, und ein Widerruf über
  die andere `marketing-api` (der Satz der Markenseite und die Warnung im Log).
- Das Aufräumen von `%LOCALAPPDATA%\VibeMind\werkbank\*\video` nach 24 Stunden ist nur in Tests belegt.
- Der Lippen-Clip in der Figur ist mit einem echten Render nur quer und in der Figur des Rahmens belegt
  (`workers/tests/test_video_rendern.py::test_echter_render_zeigt_clip`), hochkant und im Schritt `avatar` nicht.

## 8. Bekannte Reste

- Lippen nur in der großen Figur. Der kleine Kreis zeigt ein Standbild.
- Kein Deckel über das ganze Video, nur je Szene (`WERKBANK_LIPPEN_MAX_S`).
- Der Zuschnitt findet das Gesicht nicht selbst. Er nimmt die Mitte, den Anfang oder das Ende der längeren Kante.
- Den Ausschnitt einer Person ändert keine Seite. Ändert er sich in der Datenbank, bereitet der Arbeiter aus dem Clip
  im Zwischenspeicher neu vor, und die Lippen-Clips dieser Fassung gehen.
- Fertige Videos bleiben nach einem Widerruf. Videos in Arbeit behalten die schon gebauten Szenen mit der Person und
  werden damit fertig. Folgebau: Videos in Arbeit beim Widerruf anhalten.
- Der Hinweis am fertigen Video prüft nur beim Zusammenfügen und kann nach einer neu gebauten Szene zu viel melden.
  Kein Hinweis nach einem Widerruf, der erst nach dem Zusammenfügen kommt, und keiner, wenn das Vermerken scheiterte
  und der Arbeiter vor dem Zusammenfügen neu startete (Abschnitt 5 d).
- Offen, klein: Ist der Arbeitsordner `%LOCALAPPDATA%\VibeMind\werkbank` selbst eine Verknüpfung, bekommt jedes Video
  den Hinweis „ließ sich gerade nicht prüfen“, auch eines ohne Person, und der Hinweis „widerrufen“ kommt dort nie
  (`werkbank_ablage.vermerk_lesen` prüft die Verknüpfung, bevor es nachsieht, ob es den Vermerk gibt). Behebung:
  zuerst nachsehen, ob der Vermerk da ist. Am Rechner des Arbeiters ist der Ordner heute keine Verknüpfung.
- Offen, klein: Ein Hinweis, der auf das Nachholen wartet, hält den ganzen Durchlauf im Speicher fest, bis der Server
  ihn nimmt (`werkbank_arbeiter._hinweis_nachholbar`). Es genügt, nur den Zugang zur API festzuhalten. Am Verhalten
  ändert das nichts.
- Ein Clip, der beim Widerruf an diesem Zugang liegen blieb, bleibt, bis der Betreiber ihn von Hand entfernt; die
  Markenseite bietet keinen zweiten Versuch an, denn der Eintrag ist schon gelöscht (Abschnitt 5 d).
- Die Hinweise zu Szenen ohne Lippen-Bewegung oder ohne Figur stehen nur am Tag des Hinweises auf der Prüfseite und
  nennen die Szene nicht (Abschnitt 4).
- Die Ablage der beiden `marketing-api` wird nicht gegen die Datenbank abgeglichen: Ein Clip, der nach einem Widerruf
  über die andere API liegen blieb, bleibt dort, bis der Betreiber ihn entfernt. Folgebau: Ablage gegen Datenbank
  abgleichen.
- Die Video-Regie ist nicht angeschlossen. Ihre Schnittstelle steht im Entwurf.
- In Stufe 1 zeigt eine Marke zur Zeit eine Person: die im Setup gewählte. Eine Person je Video wählen ist ein
  Folgebau, ebenso das Ablegen des Schriftstücks der Einwilligung.
- Ein hochgeladener Clip wird an Größe und Kennung (`ftyp`) geprüft und daran, ob die Vorbereitung ihn lesen kann.
  Eine strengere Prüfung seines Aufbaus gibt es nicht.
- Ein zweiter Prozess am selben Checkout (ein Probe-Skript, ein Testlauf), der den Durchlauf des Arbeiters ruft, räumt
  ebenfalls stündlich auf, auch markierte Ordner und Spiegel. Die Regel „älter als 3600 Sekunden“ (`LIPPEN_RESTE_S`)
  schützt eine laufende Szene, solange zwischen zwei Schreibvorgängen in ihrem Ordner weniger Zeit liegt. Am längsten
  ist ein Lippen-Aufruf: Er wartet höchstens `WARTEN_MAX_S` (1920 s) auf die Sperre und tauscht höchstens `ZEIT_S`
  (900 s) mit der Laufzeit aus, zusammen 2820 s; danach frischt der Arbeiter die Marke auf. Ebenso bleibt der
  temporäre Ordner eines Lippen-Laufs (`.lippen-*`) im Zwischenspeicher einer gültigen Person 3600 Sekunden
  (`video_figuren.LIPPEN_REST_SEKUNDEN_MAX`). Ein Test schlägt fehl, sobald `WARTEN_MAX_S` + `ZEIT_S` in
  `workers/lippen.py` nicht mehr klar unter diesen Fristen liegen.
- Nach einem Absturz mitten im Zusammenfügen eines Videos bleiben die geholten Szenen-Clips im Ordner zum
  Zusammenfügen (`<auftrag>\video`) bis zu einem Tag liegen. Sie zeigen die Person und tragen keine Marke; das
  stündliche Aufräumen leert den Ordner erst, wenn seine neueste Datei älter als 24 Stunden ist (Abschnitt 5 d).

# Video-Setup je Marke: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen außer der Probe von 117 durch die Koordination
(Schritt 1). Jeder Schritt, der etwas ändert, startet oder stoppt, braucht sein eigenes Ja des Betreibers, auch
jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Schritte, die nur lesen, sagen das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht der Betreiber selbst; diese
Schritte sagen das ebenfalls ausdrücklich.

Der Bau „Video-Setup je Marke“ (Plan `docs/superpowers/plans/2026-12-16-video-setup-je-marke.md`, Entwurf
`docs/superpowers/specs/2026-12-16-video-setup-je-marke-design.md`, Abschnitt 16a geht vor) legt die Einstellungen
der Video-Werkbank je Marke als Daten an: Migration 117 im Schema `marketing` mit Rückweg und `verify_117`, die Routen
in `spaces/marketing/api/video_setup.py` (eingehängt am Ende von `api/marke.py`), den Abschnitt „Video“ der
Markenseite (`api/oberflaeche/marke_video.py`), die Module am PC (`claw/video_setup.py`, `claw/video_figuren.py`,
`claw/video_foliensatz.py`, die Lesestellen der Ordner in `claw/video_bild.py`, `claw/video_code.py`,
`claw/video_texte.py`, `workers/video_rendern.py`) und die Stimmenliste des ElevenLabs-Kontos
(`workers/konto_stimmen.py`, Stimme `konto:<kennung>` in `claw/ton_dienst.py`).

**Solange der Anschluss im laufenden Arbeiter (Aufgabe 9) fehlt, ändert sich an keinem Video etwas.** Niemand meldet
Stimmen, Ordner und Foliensätze, kein Werk trägt ein Setup, und hochgeladene Figuren erscheinen nicht im Video. Der
Anschluss ist in diesem Zweig bewusst nicht gebaut; er kommt erst nach Welle 1c (Abschnitt „Regeln für den Anschluss“).
**Überholt (siehe Nachtrag 25.12.2026):** Ordner melden, Ordner der Marke (hinter einem Schalter), Rahmen der Marke, Warten bei fehlender
Figur (hinter einem Schalter) und die Figur am Clip sind gebaut.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Platzhalter stehen in
`<…>`. Schlüssel und Passwörter stehen nie auf einer Kommandozeile, nie in einer Ausgabe und in keinem Log. Die
Platzhalter `<mini-pc>`, `<psql>`, `<db-container>`, `<db-name>`, `<marketing-checkout-pc>`, `<vm>`, `<python>` und
`<vorher>` bedeuten dasselbe wie in der Ausroll-Liste von Welle 1b
(`docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`). `<psql>` steht für
`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`, SQL kommt immer über stdin.

Zusätzliche Platzhalter:

- `<commit>`: der gemergte Stand von vibemind-os mit diesem Zweig (`cc/video-setup-marke`) auf master.
- `<marke>`: die Kennung einer Marke in `marketing.mandanten`.
- `<marke-figur>`: die Marke, der die heutige Figur `tux` gehören soll.
- `<bild-ordner>`, `<code-ordner>`: Namen von Bild- und Code-Ordnern, wie sie im Startskript des PCs stehen
  (`WERKBANK_BILD_WURZELN`, `WERKBANK_CODE_WURZELN`: nur der Name vor `=`, nie der Pfad).

Welche Marken und Ordner das sind, steht nicht im Repository. Es steht nur im Protokoll des Ausrollens.

Vorab: Claim in `002_Koordination_Live.md` (Mini-PC: Datenbank, Schema `marketing`; PC und VM: `marketing-api`) und im
`WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim nichts anfassen und nachfragen.

**Reihenfolge beim Zusammenführen** (Entscheidung der Koordination): erst Welle 1c, dann dieser Zweig, dann
Video-Skills. Erst danach gibt es `<commit>`.

**Reihenfolge in einem Satz:** erst Probe von 117 mit `ROLLBACK` (am 16.12.2026 für den heutigen Stand gelaufen, siehe
Schritt 1), dann 117 einspielen, dann die `marketing-api` auf PC und VM, dann der Besitzer der Figur, dann die Prüfung
im Bild; der erste Abruf der Stimmenliste ist ein eigener Prüfschritt (Schritt 6). Die Ordner der laufenden Reihen
werden erst beim Ausrollen des Anschlusses zugeteilt, zwischen seiner Meldung und dem ersten ausgelieferten Setup
(Schritt 4 c).

**Zurück geht es in umgekehrter Reihenfolge:** erst die Rückwege von Schritt 6, 5 und 4, dann 3, zuletzt 2. Schritt 1
und 5 hinterlassen in der Datenbank nichts, außer was in Schritt 5 ausdrücklich gespeichert oder hochgeladen wird.
Hochgeladene Figuren (Schritt 5) werden vor dem Rückweg von Schritt 3 gelöscht, und zwar über dieselbe `marketing-api`,
über die sie hochgeladen wurden; sonst bleiben ihre Bilder in der Ablage dieser API unter `_figuren/` liegen. Der
Rückweg von Schritt 2 nie, solange irgendwo der neue Stand der `marketing-api` läuft: Der Kopf des Rückwegs verlangt,
vorher alles anzuhalten oder zurückzusetzen, was die Funktionen aus 117 ruft (Marketing-API, Werkbank-Arbeiter), sonst
scheitern deren Aufrufe.

## Schritt 1: Voraussetzungen und Probe auf der echten Datenbank

**Stand der Proben.** Ein früherer Stand (4ea7f22d) wurde am 16.12. geprobt; die drei Dateien haben sich danach in
der Fix-Welle nach der Schlussprüfung geändert. **Der Stand unten ist geprobt am 16.12.2026 für genau diese drei
Blobs.** Eine Probe gilt nur für genau den geprobten Stand der drei Dateien; ändert sich einer der Blobs, wird neu
geprobt. Letzter Commit und Blob je Datei:

| Datei | letzter Commit | Blob |
| --- | --- | --- |
| `spaces/marketing/db/117_video_setup.sql` | `46383006` | `50080fc9` |
| `spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql` | `eb629c9d` (in der Fix-Welle unverändert) | `9db97828` |
| `spaces/marketing/db/verify_117.sql` | `46383006` | `38aff20d` |

**Geprobter Stand.** Die Koordination hat am 16.12.2026 um 17:57 auf der echten Datenbank geprobt, in einer
Transaktion, die am Ende zurückgerollt wurde (`ROLLBACK`). Geprobt wurden `117_video_setup.sql` (Blob `50080fc9`) und
`verify_117.sql` (Blob `38aff20d`), beide aus Commit `46383006`, und der Rückweg (Blob `9db97828`, Commit `eb629c9d`).

- Vorher gelesen: keine Marke mit der Kennung `allgemein`, keine fremde Sperre auf `marketing.video_szenen` und
  `marketing.mandanten`.
- Ablauf in der einen Transaktion: 117, `verify_117`, 117, `verify_117`, Rückweg, Rückweg, 117, `verify_117`,
  Rückweg. Damit liefen auch der zweite Lauf von 117 und der zweite Lauf des Rückwegs.
- Ergebnis: Alle drei `verify_117` bestanden, kein Fehler, kein `COMMIT`. Der Katalog des Schemas war nach dem
  Rückweg gleich dem vorher.
- Laufzeit: 117 beim ersten Lauf 46 ms, beim zweiten 23 ms, der Rückweg 13 ms, die ganze Probe-Transaktion 471 ms.
  Gemessen bei 3 Marken, 92 Szenen und 10 Werken.

**Die Probe fährt nur die Koordination,** mit eigenem Ja des Betreibers.

**a) Stand auf master.** Dieser Schritt liest nur und ändert nichts. Am PC in einem Checkout von vibemind-os:

```
git rev-parse <commit>:spaces/marketing/db/117_video_setup.sql <commit>:spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql <commit>:spaces/marketing/db/verify_117.sql
```

Erwartung: genau die drei Blobs aus der Tabelle oben (die ersten acht Zeichen). **Vor Schritt 2 die Blobs
vergleichen:** Stimmen alle drei mit dem geprobten Stand und ist die Datenbank dieselbe wie bei der Probe, gilt die
Probe vom 16.12.2026, und d) muss nicht noch einmal laufen. Weicht ein Blob ab oder ist es eine andere Datenbank,
wird neu geprobt (d), mit eigenem Ja); bei einem abweichenden Blob vorher anhalten und die Liste mit der Bau-Sitzung
abgleichen, denn dann liegt auf master ein anderer Stand als hier beschrieben.

**b) Heutigen Stand der Datenbank lesen.** Dieser Schritt liest nur und ändert nichts. Auf dem Mini-PC:

```
printf '%s\n' "SELECT to_regprocedure('marketing.video_werk_stimme_setzen(uuid, text)') IS NOT NULL AS mit_116, to_regclass('marketing.video_setup') IS NULL AS ohne_117, (SELECT count(*) FROM pg_constraint WHERE conname = 'mandanten_id_nicht_allgemein') AS sperre, EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'marketing' AND table_name = 'video_szenen' AND column_name = 'figur') AS spalte_figur, EXISTS (SELECT 1 FROM marketing.mandanten WHERE id = 'allgemein') AS marke_allgemein;" | <psql>
```

Erwartung: `mit_116` `t` (117 kommt nach 116), `ohne_117` `t`, `sperre` `0`, `spalte_figur` `f`, `marke_allgemein`
`f`. Sonst **anhalten**:

- `mit_116` `f`: 116 fehlt. Erst ihre eigene Liste, dann 117.
- `ohne_117` `f` oder `sperre` `1` oder `spalte_figur` `t`: Eine frühere Fassung von 117 lief schon festgeschrieben.
  Der Kopf von 117 verlangt dann zuerst den Rückweg (eigenes Ja, Schritt 2 „Rückweg“), sonst fehlen Spalten an
  `video_setup`.
- `marke_allgemein` `t`: Die Kennung `allgemein` ist ab 117 gesperrt (sie steht in der Meldung der Skills für „alle
  Marken“). 117 bricht dann ganz vorn mit dem festen Satz „Eine Marke trägt die Kennung allgemein. Dieser Name ist
  für Skills aller Marken reserviert. 117 wird nicht eingespielt.“ ab und lässt nichts stehen. Was mit dieser Marke
  geschieht, entscheidet der Betreiber; es ist nicht Teil dieser Liste.

**c) Dateien auf den Mini-PC.** Eigenes Ja des Betreibers. Am PC in einem Checkout auf `<commit>`:

```
git archive --format=tar <commit> spaces/marketing/db/117_video_setup.sql spaces/marketing/db/verify_117.sql spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql | ssh <mini-pc> 'mkdir -p ~/marketing-117 && tar -x -C ~/marketing-117'
```

Das legt nur diese drei Dateien unter `~/marketing-117` ab. Alle Befehle auf dem Mini-PC unten laufen dort.

**Sicherung der Lösch-Funktion,** liest nur und ändert nichts an der Datenbank:

```
printf '%s\n' "SELECT pg_get_functiondef('marketing.pult_mandant_loeschen(text, text, text)'::regprocedure);" | <psql> -At > ~/marketing-117/vor-117.sql
```

117 schreibt `marketing.pult_mandant_loeschen` neu (Rumpf aus 110 wörtlich, dazu Setup, Vorschläge und Figuren der
Marke). Der Rückweg stellt sie wörtlich wie in 110 her. Weicht die gesicherte Fassung inhaltlich von 110 ab (etwa
durch eine Änderung von Hand oder eine spätere Migration), **anhalten**: Der Rückweg würde diese Änderung verlieren.
Verglichen wird der Rumpf (der Text zwischen den beiden Dollar-Marken) in `vor-117.sql` mit dem Rumpf von
`pult_mandant_loeschen` im Rückweg, der unter `~/marketing-117` mitkommt und 110 wörtlich trägt (gegenprüfbar am PC an
`spaces/marketing/db/110_chat_merkzettel.sql`). Kopfzeile und Dollar-Marke schreibt `pg_get_functiondef` anders als
die Datei; das ist keine Abweichung.

**d) Probe mit `ROLLBACK`** (nur nötig, wenn nach a) ein Blob abweicht oder die Datenbank eine andere ist). Nur die
Koordination, eigenes Ja des Betreibers. 117, `verify_117` und der Rückweg laufen einmal auf der echten Datenbank, in
**einer** Transaktion, die immer zurückgerollt wird (dasselbe wie `spaces/marketing/scripts/migration_probe.py`, nur
über `<psql>`). So ist jede der drei Dateien im geprobten Stand einmal gegen die echte Datenbank gelaufen. Die Probe
vom 16.12.2026 lief dieselbe Kette länger (Ablauf oben, mit zweitem Lauf von 117 und Rückweg):

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/117_video_setup.sql; \
  grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_117.sql; \
  grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql; \
  printf '%s\n' "SELECT to_regclass('marketing.video_setup') IS NULL AS ohne_117, (SELECT count(*) FROM pg_constraint WHERE conname = 'mandanten_id_nicht_allgemein') AS sperre;"; \
  printf 'ROLLBACK;\n' ) | <psql>
```

**Sperren der Probe.** Die Probe läuft auf der echten Datenbank und nimmt alle Sperren von 117 (Schritt 2, „Sperren“),
hält sie aber nicht bis `COMMIT`, sondern bis `ROLLBACK`, also über `verify_117` und den Rückweg hinweg; der Rückweg
nimmt dazu seine eigenen (Schritt 2, „Sperren des Rückwegs“). Sie dauert darum länger als das Einspielen:

- `ACCESS EXCLUSIVE` (auch Lesen wartet): `marketing.video_szenen` ab `ADD COLUMN figur`, `marketing.mandanten` ab der
  Regel `mandanten_id_nicht_allgemein` am Ende von 117; beide bis `ROLLBACK`.
- `SHARE ROW EXCLUSIVE` (Schreiben wartet, Lesen nicht): `marketing.mandanten` durch die Fremdschlüssel der neuen
  Tabellen, schon vorher, ebenfalls bis `ROLLBACK`.
- Sperrfrist: `lock_timeout` 5 s (`SET LOCAL` in 117 und im Rückweg, gilt bis zum Ende der Transaktion). Läuft sie bei
  einem Befehl ab, bricht die ganze Probe ab, nichts bleibt, und sie kann wiederholt werden.
- Verklemmung wie im Kopf von 117 (Schritt 2): Die Datenbank bricht dann eine der beiden Transaktionen ab, nichts
  bleibt halb.
- Das Zeitfenster gilt auch für die Probe, für die ganze Kette bis `ROLLBACK`: Bis dahin warten Arbeiter, die
  `video_szenen` schreiben oder lesen, und ab dem Ende von 117 jedes Lesen der Marken.

**Prüfen:** kein Fehler; die Zeile `NOTICE:  verify_117 ok`; nach dem Rückweg `ohne_117` gleich `t` und `sperre` gleich
`0`; letzte Zeile `ROLLBACK`. Danach die Abfrage aus b) noch einmal: dasselbe wie vorher. `verify_117` legt die
Probe-Marken `p117a` und `p117b` an, ersetzt die gemeldeten Stimmen, Ordner und Foliensätze und schreibt den Besitzer
von `tux` kurz um, alles nur innerhalb der zurückgerollten Transaktion.

Gemessene Laufzeit bei der Probe vom 16.12.2026: die ganze Probe-Transaktion 471 ms; 117 allein 46 ms, gemessen bei
3 Marken, 92 Szenen, 10 Werken.

**Rückweg:** In der Datenbank hinterlässt der Lauf nichts. Auf dem Mini-PC bleibt `~/marketing-117` mit den drei
SQL-Dateien und der Sicherung `vor-117.sql`; er bleibt stehen, solange der Rückweg von Schritt 2 gebraucht werden kann,
und wird wie am Ende von Schritt 2 beschrieben aufgeräumt. Bei einem Fehler: anhalten, nichts einspielen, die echte
Datenbank nicht still „reparieren“, sondern den Befund der Bau-Sitzung geben.

Nur mit eigenem Ja des Betreibers.

## Schritt 2: 117 einspielen

**Wartet auf das Absegnen des Betreibers.**

**Was:** 117 legt vier Tabellen an (`marketing.video_figuren` mit dem Startwert `tux` ohne Besitzer und freigegeben,
`marketing.video_setup`, `marketing.video_gemeldet`, `marketing.video_figur_vorschlaege`), die Spalte `figur` an
`marketing.video_szenen`, die Funktionen des Video-Setups und die Regel `mandanten_id_nicht_allgemein` an
`marketing.mandanten`. Keine vorhandene Funktion wird ersetzt außer `marketing.pult_mandant_loeschen`: Sie räumt jetzt
Setup, Vorschläge und hochgeladene Figuren der gelöschten Marke mit auf, ihre Figuren des Hauses werden frei. Die
neue Spalte `video_szenen.figur` bleibt leer, bis der Anschluss sie setzt. Rechte: Die neuen Funktionen und Tabellen
sind für alle außer dem Besitzer zu (`REVOKE … FROM PUBLIC`, die Tabellen auch für `anon`, `authenticated` und
`sales_app`); die Marketing-API verbindet als Besitzer.

**Sperren** (wörtlich nach dem Kopf von 117; jede gilt vom Befehl bis `COMMIT`, also bis zum Ende von 117):

- `ACCESS EXCLUSIVE` (auch Lesen wartet): `marketing.video_szenen` ab `ADD COLUMN figur` (auch beim zweiten Lauf, wenn
  die Spalte schon da ist); `marketing.mandanten` erst ab der Regel `mandanten_id_nicht_allgemein`, den letzten
  Anweisungen vor `COMMIT`.
- `SHARE ROW EXCLUSIVE` (Schreiben wartet, Lesen nicht): `marketing.mandanten` durch die Fremdschlüssel von
  `video_figuren`, `video_setup` und `video_figur_vorschlaege`, nur beim ersten Lauf (danach legt
  `CREATE TABLE IF NOT EXISTS` nichts an). Die Prüfung auf eine Marke `allgemein` ganz vorn liest `mandanten` nur.
- Sperrfrist: `lock_timeout` 5 s. Läuft sie bei einem Befehl ab, bricht 117 als Ganzes ab und kann wiederholt werden.
- Verklemmung: 117 hält `video_szenen` exklusiv und verlangt zuletzt die exklusive Sperre an den Marken; hält eine
  andere Transaktion eine Marke und wartet auf `video_szenen`, bricht die Datenbank eine der beiden ab (Deadlock),
  nichts bleibt halb, und 117 lässt sich wiederholen.
- Das Zeitfenster zum Einspielen für die ganze Migration wählen: Bis `COMMIT` warten Arbeiter, die `video_szenen`
  schreiben oder lesen, am Ende auch jedes Lesen der Marken.
- Laufzeit aus der Probe: 117 allein 46 ms, gemessen bei 3 Marken, 92 Szenen, 10 Werken.

**Befehl,** auf dem Mini-PC in `~/marketing-117` (eine Transaktion, wiederholbar):

```
<psql> < spaces/marketing/db/117_video_setup.sql
<psql> < spaces/marketing/db/verify_117.sql
```

**Prüfen:** kein Fehler, letzte Zeile von 117 `COMMIT`; `verify_117` endet mit `NOTICE:  verify_117 ok` und `ROLLBACK`
(es klammert sich selbst und ändert nichts). Die Abfrage aus Schritt 1 b) zeigt jetzt `ohne_117` `f`, `sperre` `1`,
`spalte_figur` `t`, `marke_allgemein` `f`. Dazu, liest nur:

```
printf '%s\n' "SELECT kennung, quelle, besitzer IS NULL AS ohne_besitzer, freigegeben FROM marketing.video_figuren ORDER BY kennung;" | <psql>
```

Erwartung: genau eine Zeile `tux | haus | t | t`.

Am laufenden Betrieb ändert sich nichts Sichtbares. Die noch alte `marketing-api` kennt die neuen Tabellen nicht; die
Markenseite zeigt den Abschnitt „Video“ erst nach Schritt 3.

**Regel ab jetzt** (Kopf von 117): **094, 095, 104, 107, 108 und 110 nie erneut einspielen ohne danach 117.** Sie
schreiben `pult_mandant_loeschen` neu; ohne 117 danach blieben Setup, Figuren und Vorschläge einer gelöschten Marke als
Waisen stehen. Für 094, 095, 104, 107 und 108 gilt weiter auch „danach 110“ (Kopf von 110): dann erst 110, dann 117.

**Rückweg** (erst nach dem Rückweg von Schritt 3, siehe oben), eigenes Ja, auf dem Mini-PC in `~/marketing-117`:

```
<psql> < spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql
```

Er nimmt das Video-Setup ganz zurück. **Dabei gehen die Daten des Video-Setups verloren:** das Setup jeder Marke (ihre
Einstellungen zu Foliensatz, Figur, Stimme, Skills und die zugeteilten Ordner), alle Figuren (auch hochgeladene; ihre
Bilder bleiben in der Ablage der API unter `_figuren/` liegen), die Meldungen des PCs, die Vorschläge für Figuren und
die Figur je Clip. Er entfernt genau, was 117 anlegt: die vier Tabellen samt Indizes, Regeln, Rechten und Startwert
`tux`, die Spalte `figur` an `video_szenen`, die Sperre `mandanten_id_nicht_allgemein` und die neuen Funktionen;
`pult_mandant_loeschen` steht danach wörtlich wie in 110. Wiederholbar, auch ohne 117 davor.

Sperren des Rückwegs (wörtlich nach seinem Kopf; jede vom Befehl bis `COMMIT`): `ACCESS EXCLUSIVE` (auch Lesen wartet)
an `marketing.video_szenen` ab `DROP COLUMN figur` und an `marketing.mandanten` ab dem ersten `DROP TABLE` einer
Tabelle, die auf die Marken zeigt (Postgres nimmt dabei deren Fremdschlüssel-Trigger an `mandanten` weg); liegt 117
nicht vor, erst ab dem Wegnehmen der Regel `mandanten_id_nicht_allgemein`, der letzten Anweisung vor `COMMIT`. Läuft
die Sperrfrist (`lock_timeout` 5 s) ab, bricht alles ab und kann wiederholt werden; das Zeitfenster für den ganzen
Rückweg wählen.

Nur direkt nach 117: Liegt danach eine Migration, die `pult_mandant_loeschen` neu schreibt, zuerst deren Rückweg.
Danach zeigt die Abfrage aus Schritt 1 b) wieder den Stand von vorher, und 117 ist wieder einspielbar (mit
`verify_117` wie gewohnt).

**Aufräumen** (eigenes Ja, auf dem Mini-PC): `~/marketing-117` bleibt stehen, solange dieser Rückweg gebraucht werden
kann. Erst wenn der Betreiber das Video-Setup als bleibend erklärt oder dieser Rückweg gegangen ist:
`rm -r ~/marketing-117`.

Nur mit eigenem Ja des Betreibers.

## Schritt 3: `marketing-api` am PC und auf der VM auf den neuen Stand, Neustart

**Was:** Beide `marketing-api` bekommen den Stand `<commit>`. Erst dann zeigt die Markenseite im Reiter „Diese Marke“
unter „Unterlagen“ den Abschnitt „Video“, und die Routen unter `/api/pult/video-setup/…` und
`/api/marke/arbeiter/video-setup/…` sind da. Beide Rechner, denn die App kann auf jede der beiden zeigen. Ohne 117
zeigt der Abschnitt nur einen Satz („Das Video-Setup ist auf diesem Stand noch nicht eingerichtet.“); darum kommt
dieser Schritt nach Schritt 2.

Die Module am PC kommen mit demselben Stand in jeden Checkout, der `spaces/marketing` auf `<commit>` bringt. Ohne
Anschluss rufen die Arbeiter sie wie bisher; jede geänderte Funktion verhält sich ohne den neuen Parameter wie heute. Eine Änderung gibt es nur für
`konto:<kennung>` in `claw/ton_dienst.elevenlabs_stimme`: Eine ungültige Kennung ist jetzt ein Fehler statt still die
Standardstimme. Heute schickt niemand eine solche Stimme.

**Vor dem PC-Stand mit Anschluss** (Entscheidung der Koordination vom 16.12.2026, (d)): Dieser Schritt, die API mit
der Route, muss auf der API ausgerollt sein, die der Arbeiter nutzt, bevor ein PC-Stand angeht, der `holen` ruft.
`holen` schließt seit Commit `d219db7f` auch bei Status 404; ein Arbeiter vor einer API ohne die Route ließe jedes
Werk warten.

**a) PC,** je mit eigenem Ja, nach dem Vorgehen von Welle 1b, Schritt 4 a):

1. Im `<marketing-checkout-pc>` zuerst `git status`: Vorbestehende Arbeit dort gehört nicht dieser Liste und wird
   nicht verworfen. `<vorher>` notieren. Erst lesen: `git diff --stat <vorher> <commit> -- spaces/marketing`. Steht dort
   noch nicht ausgerollte Arbeit außer diesem Zweig (etwa Welle 1c, solange deren Liste nicht durch ist): **anhalten
   und den Betreiber fragen**; deren Ausroll-Liste geht vor. Sonst `spaces/marketing` auf `<commit>` bringen, wie
   bisher als Betriebs-Commit.
2. Die laufende `marketing-api` neu starten, wie in Welle 1b, Schritt 4 a) Punkt 4 (Prozesse über die Kommandozeile
   finden, Wurzel samt Kind beenden, Neustart über den Marketing-Wächter).

**b) VM,** je mit eigenem Ja, erst nachdem `<commit>` auf `origin` liegt (Push mit eigenem Ja): wie Welle 1b,
Schritt 4 b) Punkt 1 und 3 (`<vorher>` notieren, `marketing-aktualisieren.sh`, sonst `sudo systemctl restart
marketing-api`). In Punkt 1 muss die Liste des schlanken Checkouts hier `spaces/marketing` abdecken (oder einen Ordner
darüber), nicht `spaces/zugang`.

**Prüfen** (liest nur), auf beiden Rechnern: `/api/health` zeigt `200`; im Log der API kein Fehler beim Import. Auf
dem PC zeigt die Abfrage der Kommandozeile wieder das Paar aus Starter und Python mit neuer `ProcessId`; auf der VM
zeigt `git -C ~/marketing-os rev-parse --short HEAD` den Kurz-SHA von `<commit>`. In der App zeigt die Markenseite
einer aktiven Marke den Abschnitt „Video“ mit Foliensatz, Figur (darunter „Tux – freigegeben“), Stimme („wie im
Markenprofil“ und der Satz „Der Rechner hat noch keine Stimmen gemeldet.“) und Ordner („Dieser Marke ist noch kein
Ordner zugeteilt.“).

**Rückweg:** Vorher den Rückweg von Schritt 5 (hochgeladene Figuren über dieselbe API löschen, siehe oben); der alte
Stand kennt die Figuren nicht und kann ihre Bilder nicht mehr entfernen. PC: `spaces/marketing` im
`<marketing-checkout-pc>` auf `<vorher>`, die API neu starten wie in Punkt 2. VM: wie Welle 1b, Schritt 4 b) „Rückweg“
(`git -C ~/marketing-os checkout --detach <vorher>`, `sudo systemctl restart marketing-api`; solange der Rückweg gilt,
kein `marketing-aktualisieren.sh`, auch nicht über das Update von Sales: `deploy/update.sh` ruft es auf und holte
master wieder). Die Datenbank darf auf 117 bleiben: Der alte Stand ruft keine Funktion aus 117.

Nur mit eigenem Ja des Betreibers.

## Schritt 4: Besitzer der heutigen Figur, Ordner der laufenden Reihen

**Was:** Seit Welle 1c entstehen Videos unter der aktiven Marke. Die heutige Figur bekommt ihren Besitzer (b), sobald
Schritt 3 durch ist. Damit laufende Videoreihen nach dem Anschluss ihre Bildschirm- und Code-Folien behalten,
bekommen die Marken, die der Betreiber nennt, ihre Ordner-Namen zugeteilt (c); das geht erst beim Ausrollen des
Anschlusses, weil erst er die Ordner meldet. Welche Marken das sind, prüft dieser Schritt an den Werken der letzten
Wochen, nicht aus dem Gedächtnis.

Warum vor dem ersten ausgelieferten Setup: Liefert die API das Setup an den Arbeiter, gelten für Ordner nur noch die
zugeteilten Namen, und leer heißt keine (`claw/video_setup.werte`). Ohne Zuteilung hätte eine Marke dann keine
Bildschirm- und Code-Folien. Bis die API das Setup ausliefert, ändert eine Zuteilung an keinem Video etwas.

**a) Welche Marken.** Dieser Schritt liest nur und ändert nichts. Auf dem Mini-PC:

```
printf '%s\n' "SELECT mandant, count(*) AS werke, max(angelegt)::date AS zuletzt FROM marketing.video_werke WHERE angelegt > now() - interval '6 weeks' GROUP BY mandant ORDER BY mandant;" | <psql>
```

Die Liste geht an den Betreiber. Er nennt `<marke-figur>` und je Marke mit laufender Reihe die `<bild-ordner>` und
`<code-ordner>`. Die Antwort kommt ins Protokoll des Ausrollens, nicht ins Repository.

**b) Besitzer der Figur `tux`.** Eigenes Ja des Betreibers. Auf dem Mini-PC:

```
printf '%s\n' "SELECT marketing.video_figur_besitzer_setzen('tux', '<marke-figur>', true, 'Ausrollen');" | <psql>
```

Erwartung: `t`. Freigegeben bleibt `true`: Am Anfang nutzen alle Marken Tux. Auf der Markenseite von `<marke-figur>`
steht `tux` danach unter den eigenen Figuren, mit dem Schalter „Für andere Marken freigegeben“.

**Ohne Freigabe nimmt der Besitzer die Figur allen anderen.** Wer einer Figur des Hauses einen Besitzer gibt und sie
nicht für alle freigibt (dritter Wert `false`, oder später den Schalter aus), sperrt sie für jede andere Marke: Sie
steht dann in deren `figuren_gesperrt` (Feld von `video_setup_lesen`: die Figuren des Hauses, die die Marke nicht
nutzen darf). Nach dem Anschluss gelten für diese Marken weder `tux` aus dem Auftrag noch die Vorgabe des Rechners;
Marken ohne eigene Figurwahl laufen dann ohne Figur, eine eigene gewählte Figur bleibt. Wer die gesperrte Figur
gewählt hatte, sieht an seiner Wahl „Die gewählte Figur ist nicht mehr freigegeben. Videos laufen ohne Figur, bis eine
andere gewählt ist.“ Darum hier `true`.

**Prüfen** (liest nur): die Abfrage der Figuren aus Schritt 2 zeigt `tux | haus | f | t`.

**Rückweg** (eigenes Ja): `printf '%s\n' "SELECT marketing.video_figur_besitzer_setzen('tux', NULL, true, 'Ausrollen');" | <psql>`
stellt den Startwert aus 117 wieder her (ohne Besitzer, freigegeben).

**c) Ordner zuteilen.** Nur über `marketing.video_setup_ordner_zuteilen(p_mandant, p_bild_ordner, p_code_ordner,
p_von)` in der Datenbank. Eine Route oder Seite dafür gibt es nicht; die Markenseite zeigt die zugeteilten Ordner nur
an.

**Voraussetzung: Reihenfolge beim Ausrollen des Anschlusses** (Entscheidung der Koordination vom 16.12.2026, (a);
kein Ja des Betreibers): Erst meldet der Anschluss die Ordner, dann teilt der Betreiber zu, erst danach liefert die
Arbeit das Setup aus. Gemeldet wird nicht von Hand. Die Funktion nimmt nur Namen, die der Rechner für ihre Art
gemeldet hat (`marketing.video_gemeldet`, Art `bild_ordner` bzw. `code_ordner`), sonst bricht sie mit „Video-Setup:
Ungültiger Ordner-Name.“ ab. **Heute meldet sie niemand:** Melden ist Teil des Anschlusses (Aufgabe 9)
(**überholt, siehe Nachtrag 25.12.2026, Punkt 1:** der Werkbank-Arbeiter meldet sie). Ein Name, der
nicht auf `^[a-z0-9_]{1,30}$` passt, wird nie gemeldet (`video_bild.namen`, `video_code.namen`); ein Umbenennen im
Startskript ist eine eigene Entscheidung. Lesen, was gemeldet ist (liest nur):

```
printf '%s\n' "SELECT art, kennung, gemeldet_am FROM marketing.video_gemeldet WHERE art IN ('bild_ordner', 'code_ordner') ORDER BY art, kennung;" | <psql>
```

Ist die Liste leer, hat der Anschluss noch nicht gemeldet: nicht zuteilen, sondern warten, bis der Arbeiter mit dem
Anschluss gemeldet hat. Bis zur Zuteilung bleibt die Marke geschlossen, und das Werk soll mit Hinweis warten
(Entscheidung (a)). Das Warten mit Hinweis ist nicht gebaut und von keinem Test belegt; der Anschluss baut es. Heute
gibt `claw/video_setup.werte` bei leerer Zuteilung nur keine Ordner (das Video liefe ohne Bildschirm- und
Code-Folien). Darum liefert die Arbeit das Setup erst nach der Zuteilung aus.
**Überholt (siehe Nachtrag 25.12.2026, Punkt 2):** Das Warten mit Hinweis ist gebaut, hinter `WERKBANK_ORDNER_AUS_SETUP`; die Werkbank
unterscheidet jetzt „nie zugeteilt“ (wartet) von „zugeteilt, aber leer“ (bewusst keine Ordner).

**Zuteilen,** eigenes Ja, je Marke aus a), auf dem Mini-PC:

```
printf '%s\n' "SELECT marketing.video_setup_ordner_zuteilen('<marke>', ARRAY['<bild-ordner>']::text[], ARRAY['<code-ordner>']::text[], 'Ausrollen');" | <psql>
```

Die Funktion setzt beide Listen ganz (sie ergänzt nicht), höchstens 20 Namen je Art; eine Art ohne Ordner als
`'{}'::text[]`. Sie trägt dazu ein, wer und wann zugeteilt hat. Die Antwort ist das Setup der Marke; darin stehen
`bild_ordner` und `code_ordner` wie zugeteilt. Auf der Markenseite stehen sie danach unter „Ordner“.

**Rückweg** (eigenes Ja): dieselbe Funktion mit `'{}'::text[]` für beide Arten leert die Zuteilung der Marke.
**Achtung (siehe Nachtrag 25.12.2026, Punkt 5):** Leer zugeteilt heißt jetzt „bewusst keine Ordner“, nicht „nie zugeteilt“; mit
eingeschaltetem `WERKBANK_ORDNER_AUS_SETUP` laufen die Videos der Marke dann ohne Bildschirm- und Code-Folien.

Nur mit eigenem Ja des Betreibers.

## Schritt 5: Markenseite im Bild prüfen

Was gespeichert oder hochgeladen wird, ändert die Datenbank (und bei einer Figur die Ablage der API); darum braucht
dieser Schritt ein eigenes Ja, und er nennt seinen Rückweg. An keinem Video ändert sich dadurch etwas, solange der
Anschluss fehlt. In der App: Marketing, eine aktive Marke, Reiter „Diese Marke“, unter „Unterlagen“ der Abschnitt
„Video“.

1. **Foliensatz, Figur, Stimme wählen und speichern.** Zur Wahl stehen „wie der Rechner es vorgibt“, „Schlicht“,
   „Erklär-Rahmen mit Figur“ und (erst nach einer Meldung durch Video-Skills) die gemeldeten Skills der Marke; bei der
   Figur „Vorgabe des Rechners“, „keine Figur“ und „Tux – freigegeben“; bei der Stimme „wie im Markenprofil“ und die
   gemeldeten Stimmen des Kontos (erst nach Schritt 6). Nach dem Speichern: „Das Video-Setup ist gespeichert.“ und die
   Wahl steht beim Neuladen noch da.
   **Hinweis prüfen:** Ist eine Stimme `konto:<kennung>` gespeichert, die nicht mehr in der gemeldeten Liste steht
   (etwa nach dem Rückweg von Schritt 6), zeigt die Seite „Die gewählte Stimme gibt es im Konto nicht mehr. Videos
   warten, bis eine andere gewählt ist.“ (Hinweis `stimme_nicht_gemeldet`). Dieselbe gespeicherte Stimme erneut zu
   speichern geht; eine andere nicht gemeldete nicht.
2. **Vor dem Hochladen: dieselbe Instanz wie der Arbeiter** (Entscheidung der Koordination vom 16.12.2026, (b)).
   Figuren werden nur über die `marketing-api` hochgeladen, von der der Werkbank-Arbeiter holt (seine
   `MARKETING_BILD_URL`). Eine gemeinsame Ablage ist ein Folgepunkt, nicht Teil dieses Zweigs. Prüfen, liest nur und
   zeigt keinen Schlüssel: am PC im `<marketing-checkout-pc>`, in einer Shell mit derselben Umgebung wie der
   Werkbank-Arbeiter, Übergabe wie in Schritt 6:

   ```
   import os
   from urllib.parse import urlsplit
   from spaces.marketing.workers.bild_worker import umgebung_laden
   umgebung_laden()
   u = urlsplit(os.environ.get('MARKETING_BILD_URL', ''))
   print('Arbeiter holt von:', (u.hostname or 'nicht gesetzt'), u.port or '')
   ```

   Der Ausschnitt zeigt nur Rechner und Port, keinen Pfad und keinen Schlüssel (`umgebung_laden` liest wie die
   Arbeiter aus `Vibemind_V1/.env`, nur wenn nicht schon gesetzt). Steht dort „nicht gesetzt“ oder bricht der
   Ausschnitt ab (etwa bei einer Adresse ohne `http://` oder mit ungültigem Port): **nicht hochladen**. Die andere
   Seite liest der Ausschnitt nicht: die Instanz, über die die App die Markenseite gerade lädt (Schritt 3: die App
   kann auf PC oder VM zeigen); einen festen Leseweg dafür gibt es noch nicht. Stimmen Rechner und Port nicht überein
   oder ist eine der beiden Seiten nicht sicher abzulesen: **nicht hochladen** und die Koordination fragen.
3. **Eigene Figur hochladen.** Ein Bild oder drei (Mund zu, halb offen, offen), PNG oder JPG, quadratisch, bis 4 MB
   je Bild. Danach steht sie unter „Figuren dieser Marke“, noch nicht freigegeben, und ist in der Auswahl der Figur
   als „(eigene)“ wählbar. Hochladen geht nur, wenn an dieser `marketing-api` die Ablage eingerichtet ist
   (`MARKETING_FIRMEN_ABLAGE`), sonst kommt „Figuren: Die Ablage für Figuren ist nicht bereit.“. Die Bilder liegen
   dann nur in der Ablage der API, über die hochgeladen wurde.
4. **Hörprobe** (erst nach Schritt 6 mit Meldung): **Das Abspielen ist ein Abruf nach außen.** Beim Abspielen holt
   die `marketing-api` die Vorschau über `stimmprobe_holen` vom Speicher des Stimmen-Anbieters, ohne Schlüssel und
   ohne Kontingent, nur von den erlaubten Rechnern (`MARKETING_STIMMPROBE_HOSTS`, Vorgabe der Speicher, auf dem
   ElevenLabs die Vorschauen ablegt). Darum braucht das Abspielen ein eigenes Ja. Ob es als ElevenLabs-Aufruf im Sinne
   der Regel zählt, entscheidet der Betreiber (Abschnitt „Bleibt beim Betreiber“, (c)).
   Spielt sie in der echten App? Die Route nimmt eine signierte Adresse statt der Anmeldung, weil ein Audio-Element
   kein Anmelde-Token mitschickt; die Adresse gilt höchstens gut zwei Stunden, je Stimme. Deutung: „keine Hörprobe“
   steht bei einer Stimme ohne Vorschau, und bei allen Stimmen, wenn an dieser `marketing-api` der
   Signaturschlüssel (`MARKETING_UI_KEY`) fehlt. Liegt die Vorschau außerhalb der erlaubten Rechner, steht das
   Abspiel-Element da und bleibt stumm.
5. **Aussehen:** Die Klassen `stimmen` und `figur` haben im Stylesheet der Oberfläche keine Regeln; diese Teile
   erscheinen ungestaltet. Das ist ein Folgepunkt, kein Fehler.
   **Überholt (siehe Nachtrag 25.12.2026, Punkt 1):** `stimmen` hat Regeln, `figur` jetzt auch; am echten Bild ungeprüft.
6. Auf der englischen Seite dieselben Teile in Englisch.

Bei Abweichung: anhalten, den Befund der Bau-Sitzung geben; bei einem Fehler im Betrieb den Rückweg von Schritt 3.

**Rückweg:** Eine Wahl zurück auf die Vorgaben: „wie der Rechner es vorgibt“, „Vorgabe des Rechners“, „wie im
Markenprofil“ und speichern (die Zeile im Setup bleibt, mit lauter Vorgaben). Eine hochgeladene Figur über „Löschen“ an
der Figur (mit dem Kästchen bestätigen); sie verschwindet aus der Datenbank und ihr Ordner aus der Ablage. Löschen
über dieselbe `marketing-api`, über die hochgeladen wurde, und vor dem Rückweg von Schritt 3: Nur dort liegen die
Bilder; über die andere API verschwindet nur die Zeile in der Datenbank, die Bilder bleiben unter `_figuren/`.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas gespeichert, hochgeladen oder eine Hörprobe abgespielt wird.

## Schritt 6: Stimmenliste des Kontos, erster echter Abruf

**Der erste echte Abruf ist zugleich die Prüfung der Form.** `workers/konto_stimmen.py` ist nur gegen die
Dokumentation von `GET /v2/voices` gebaut und gegen einen nachgebauten Dienst getestet; die echte Antwort hat noch
niemand gesehen. **Der Abruf ist ein ElevenLabs-Aufruf und braucht ein eigenes Ja des Betreibers.** Er liest nur die
Liste (kein Sprechen, keine Hörprobe erzeugt) und bis zu 10 Seiten zu je 100 Stimmen. Mit Schlüssel, darum **führt
der Betreiber das selbst aus.** Am PC im `<marketing-checkout-pc>`; den Ausschnitt mit `| <python> -` übergeben (in
PowerShell 7 zwischen `@'` und `'@`, das schließende `'@` ganz am Anfang seiner Zeile):

```
from spaces.marketing.workers import konto_stimmen
s = konto_stimmen.liste()
print('Stimmen:', len(s))
for feld in ('name', 'art', 'sprache', 'probe'):
    print(feld, 'gesetzt bei', sum(1 for x in s if x[feld]))
```

Der Schlüssel kommt aus `ELEVENLABS_API_KEY` (notfalls aus `Vibemind_V1/.env`) und geht nur in den Kopf der Anfrage.
Der Ausschnitt zeigt nur Zahlen, keine Namen und keine Kennungen.

**Prüfen:** `Stimmen` ist die Zahl der Stimmen im Konto (höchstens 500); `name` bei fast allen gesetzt, `probe` bei den
Stimmen mit Vorschau (gezählt wird nur eine Vorschau mit einer Adresse `https://…`). Bricht der Abruf mit `KontoFehler`
ab, zeigt der Text nur die Art des Fehlers, nie den Schlüssel:

- „ElevenLabs lieferte keine Stimmenliste“ oder „ElevenLabs lieferte kein JSON“: Die Form passt nicht, **anhalten**
  und den Befund der Bau-Sitzung geben.
- „ElevenLabs-Antwort kaputt (<Art>)“: Die Antwort ließ sich schon auf dem Weg nicht lesen (abgebrochen oder
  unlesbar). **Anhalten** und den Befund der Bau-Sitzung geben; ein neuer Versuch ist ein neuer Abruf und braucht
  ein eigenes Ja.
- `ElevenLabs HTTP <Status>`: ein Befund zum Zugang, nicht zur Form.
- „ElevenLabs nicht erreichbar (<Art>)“: Netz oder Dienst, nicht die Form; später wiederholen (eigenes Ja).
- „Der ElevenLabs-Schluessel fehlt (ELEVENLABS_API_KEY).“ oder „Der ElevenLabs-Schluessel hat ungueltige Zeichen.“:
  Der Schlüssel am PC fehlt oder ist falsch eingetragen (etwa mit Zeilenende); es ging kein Abruf hinaus. Den Schlüssel
  prüft und richtet der Betreiber selbst.

Ist `name` oder `probe` überall `0`, obwohl das Konto Namen und Vorschauen zeigt, passt die Form ebenfalls nicht.

**Melden** (nur wenn die Markenseite die Stimmen schon vor dem Anschluss zeigen soll, etwa für die Hörprobe in
Schritt 5), eigenes Ja, Betreiber. **Nur wenn der Rechner direkt spricht** (`WERKBANK_STIMME=elevenlabs` beim
Werkbank-Arbeiter): Stimmen des Kontos spricht nur der direkte Weg. Über den Sprech-Dienst gilt eine gewählte Stimme
`konto:<kennung>` nach dem Anschluss als unbekannt, und die Szene wartet. Diese Zeilen an den Ausschnitt oben
anhängen, dann laufen Abruf und Meldung in einem Lauf (beide Ja vorher). `MARKETING_BILD_URL` und
`MARKETING_BILD_KEY` liest der Ausschnitt wie die Arbeiter aus `Vibemind_V1/.env` (`umgebung_laden`, nur wenn nicht
schon gesetzt), ohne sie zu zeigen:

```
import os
from spaces.marketing.claw import video_setup
from spaces.marketing.workers.bild_worker import umgebung_laden
umgebung_laden()
print('gemeldet:', video_setup.konto_stimmen_melden(os.environ['MARKETING_BILD_URL'], os.environ['MARKETING_BILD_KEY'], s))
```

Erwartung: `gemeldet: True`. Die Meldung ersetzt die ganze Liste; ein einziger ungültiger Eintrag lehnt die ganze
Meldung ab. Danach zeigt die Markenseite jeder Marke alle gemeldeten Stimmen. **Vorher die Regel zu den Namen
prüfen:** Keine Stimme im Konto darf nach einer Marke oder einer Person heißen.

**Rückweg:** Der Abruf hinterlässt nichts. Eine Meldung (eigenes Ja, Betreiber, wegen des Schlüssels der API) leert
dieser eigene Ausschnitt, Übergabe wie beim Abruf oben. Er **ruft ElevenLabs nicht** (kein `konto_stimmen`, keine
Liste):

```
import os
from spaces.marketing.claw import video_setup
from spaces.marketing.workers.bild_worker import umgebung_laden
umgebung_laden()
print('geleert:', video_setup.konto_stimmen_melden(os.environ['MARKETING_BILD_URL'], os.environ['MARKETING_BILD_KEY'], []))
```

Erwartung: `geleert: True`. **Folge:** Eine schon gespeicherte Wahl `konto:<kennung>` bleibt im Setup stehen, gilt aber
als nicht gemeldet. Die Markenseite zeigt an ihr den Hinweis `stimme_nicht_gemeldet` („Die gewählte Stimme gibt es im
Konto nicht mehr. Videos warten, bis eine andere gewählt ist.“), und nach dem Anschluss warten die Videos dieser Marke,
bis eine andere Stimme gewählt ist. Vor dem Leeren darum lesen, welche Marken eine Stimme des Kontos gewählt haben
(liest nur):

```
printf '%s\n' "SELECT mandant FROM marketing.video_setup WHERE stimme LIKE 'konto:%' ORDER BY mandant;" | <psql>
```

Nur mit eigenem Ja des Betreibers.

## Regeln für den Anschluss (Aufgabe 9, erst nach Welle 1c; in diesem Zweig nicht gebaut)

**Stand 25.12.2026 (siehe Nachtrag 25.12.2026):** Gebaut sind Ordner melden, Ordner der Marke mit Warten (Schalter), Rahmen der Marke,
Warten bei fehlender Figur (Schalter) und die Figur am Clip. Die Stellen unten, die „nicht gebaut“ sagen, sind dort
gekennzeichnet; der Text bleibt, wie er war.

Solange der Anschluss fehlt: Niemand meldet Stimmen, Ordner und Foliensätze, kein Video ändert sich, und
hochgeladene Figuren erscheinen nicht im Video. Für die Stimme ist das durch den Nachtrag vom 23.12.2026 überholt (der
Arbeiter meldet die Stimmen des Kontos, und die Stimme der Marke wirkt); für Figur, Rahmen, Foliensatz und Ordner gilt
es weiter.

**Auflage für den Anschluss** (Koordination, 16.12.2026; kein Ja des Betreibers): Der Anschluss geht erst in Betrieb,
wenn beide Fälle (Figurbild fehlt; Marke ohne zugeteilte Ordner) das Werk mit Hinweis warten lassen und je ein Test
das belegt. Bis dahin liefert die Arbeit kein Setup aus. Für die Stimme ist das durch den Nachtrag vom 23.12.2026
überholt: Die API liefert inzwischen das ganze Setup mit der Arbeit aus, der Arbeiter liest davon nur die Stimme; für
Figur, Rahmen und Ordner gilt die Auflage weiter. Beide Fälle stehen unten als Regel („Reihenfolge der
Ordner“, „Fehlt ein Bild der Figur“); in diesem Zweig sind Warten und Hinweis nicht gebaut.
**Überholt (siehe Nachtrag 25.12.2026, Punkt 2 und 4):** Beide Fälle warten mit Hinweis, je hinter einem Schalter, und Tests belegen es.

Für den Bau des Anschlusses gilt:

- **Setup am Werk:** Die Antwort für den Arbeiter trägt das Setup der Marke. Dafür muss `arbeit()` in
  `api/werkbank.py` für jedes Werk `video_setup.fuer_arbeit(mandant)` (in `api/video_setup.py`) rufen; heute ruft es
  niemand. `fuer_arbeit` wirft nie und gibt `None` nur, wenn 117 fehlt. Der Arbeiter erkennt am Feld `setup`, ob die
  API das Setup kennt; fehlt es oder ist es `None`, arbeitet er wie heute. Auf diesem Weg (Setup am Werk) lassen sich
  API und Arbeiter darum nacheinander ausrollen; für `holen` (Setup ohne Werk) gilt „API vor dem PC“ unten.
- **Ein nicht lesbares Setup schließt:** Jeder andere Fehler beim Lesen (Datenbank weg, kaputte Antwort, ungültige
  Kennung) gibt das Zeichen `{"nicht_lesbar": true}`, kein leeres Setup. Die Route ohne Werk
  (`/api/marke/arbeiter/video-setup/marke/<marke>`) antwortet dann 503, und `claw/video_setup.holen` gibt bei jedem
  Fehler, auch wenn die API nicht erreichbar ist, dasselbe Zeichen. `claw/video_setup.werte` gibt damit keine Ordner,
  keine Figur und keine Stimme aus dem Setup und den Hinweis `setup_nicht_lesbar`. Steht dieser Hinweis da, muss der
  Aufrufer das Werk warten lassen, nicht ohne Setup weiterbauen. Auch ein Status 404 schließt (seit Commit
  `d219db7f`, Entscheidung (d)): `holen` gibt `None` nur noch bei Status 200 mit `{"setup": null}` (117 fehlt); ein
  fremder Dienst, ein Proxy oder eine falsche Basisadresse antworten ebenfalls mit 404, und dann wartet das Werk.
- **API vor dem PC** (Entscheidung (d)): Die API mit der Route (Schritt 3) ist ausgerollt, bevor ein PC-Stand angeht,
  der `holen` ruft.
- **Wartende Werke sichtbar machen:** Wartet ein Werk wegen `setup_nicht_lesbar`, macht der Anschluss das auf der Seite
  sichtbar und holt das Setup nach einer Weile neu; sonst stehen Werke ohne erkennbaren Grund.
- **Basisadresse vor dem ersten Holen prüfen:** Der Anschluss prüft vor dem ersten `holen` die Basisadresse der API
  (Lebenszeichen der richtigen `marketing-api`, nicht nur irgendeine Antwort); sonst ließe ein fremder Dienst Werke
  ohne erkennbaren Grund warten.
- **Reihenfolge der Ordner** (Entscheidung (a)): Erst meldet der Anschluss die Ordner, dann teilt der Betreiber zu
  (Schritt 4 c), erst danach liefert die Arbeit das Setup aus. Kein Melden von Hand. Bis zur Zuteilung bleibt die
  Marke geschlossen, und das Werk wartet mit Hinweis; das baut der Anschluss (heute gibt `werte` bei leerer Zuteilung
  nur keine Ordner). **Gebaut (siehe Nachtrag 25.12.2026, Punkt 2).**
- **Figur am Clip:** `marketing.video_clip_figur_setzen` direkt nach `video_szene_clip_setzen` (zwei Schritte, keine
  Lücke), auch mit `NULL`, wenn ohne Figur gebaut wurde. Dafür gibt es noch keine API-Funktion und keine Route; der
  Anschluss baut sie. **Gebaut (siehe Nachtrag 25.12.2026, Punkt 1):** Route `/clip-figur`.
- **Ordner:** `bild_ordner` und `code_ordner` gehen an die Lesestellen (`video_bild.wurzeln`, `video_code.wurzeln`,
  geprüft in `video_bild.erlaubte_namen`) als Menge, Liste, Tupel oder `frozenset` ganzer Namen. `None` heißt alle
  Ordner, wie heute ohne Setup. Jede andere Form gibt keinen Ordner.
- **Figur nur, wenn erlaubt:** `tux` aus dem Auftrag und die Vorgabe des Rechners (`WERKBANK_FIGUR`) gelten nur, wenn
  sie nicht in `figuren_gesperrt` des Setups stehen. Mit dem Hinweis `figur_nicht_mehr_erlaubt` läuft das Video ohne
  Figur, außer der Auftrag nennt `tux` und `tux` steht nicht in `figuren_gesperrt` (`claw/video_setup.werte`).
- **Figuren aus der Ablage:** `video_setup.figur_ablage(w, holen)` (in `claw/video_setup.py`) gibt Ablage und Fassung
  zurück oder nichts. Der Aufrufer reicht Ablage UND Fassung an `video_slides.figur_dateien` nur weiter, wenn
  `figur_ablage` sie liefert: Die Figur des Setups kommt aus der Ablage, die Fassung genügt dem Muster, und der Satz
  wurde in diesem Lauf vollständig geholt und gegen die Fassung geprüft. Sonst wird `figur_dateien` ohne beides
  gerufen und liefert allein das Repository, nie eine andere Fassung derselben Kennung (eine Kennung kann nach dem
  Löschen einer anderen Marke gehören). `figur_ablage` je Werk **einmal** rufen, nicht je Szene: Sie liest und prüft
  den Satz bei jedem Aufruf neu. `holen` etwa `lambda k, b: video_setup.figur_bild_holen(api, schluessel, k, b)`.
- **Die vier Stellen,** die heute `figur_dateien` ohne Ablage und Fassung rufen und beim Anschluss beides
  durchreichen: in `claw/video_slides.py` die Funktion `_erklaer_rahmen` und die Funktion `komposition` zweimal (große
  Figur, Bewegung), in `workers/video_rendern.py` die Funktion `szene_rendern`.
- **Ablage und Arbeiter** (Entscheidung (b)): Die Bilder einer hochgeladenen Figur liegen nur in der Ablage der
  `marketing-api`, über die hochgeladen wurde; die Route `/api/marke/arbeiter/video-setup/figuren/{kennung}/{bild}`
  liefert sie aus genau dieser Ablage. Darum wird nur über die Instanz hochgeladen, von der der Arbeiter holt (seine
  `MARKETING_BILD_URL`, Prüfung in Schritt 5 Punkt 2). Eine gemeinsame Ablage ist ein Folgepunkt.
- **Fehlt ein Bild der Figur:** Gibt `figur_ablage` nichts zurück, obwohl die Figur des Setups aus der Ablage kommt,
  soll das Werk mit Hinweis warten und keine andere Figur nehmen. Am Code gilt heute nur die zweite Hälfte:
  `figur_dateien` wird dann ohne Ablage und Fassung gerufen und nimmt allein das Repository, nie eine andere Fassung;
  für eine hochgeladene Figur, die es dort nicht gibt, liefert es nichts, und das Video liefe ohne Figur weiter. Das
  Warten und der Hinweis sind nicht gebaut und von keinem Test belegt; der Anschluss baut beides.
  **Gebaut (siehe Nachtrag 25.12.2026, Punkt 2):** hinter `WERKBANK_FIGUR_FEHLT=warten`; Vorgabe bleibt „ohne Figur weiter“.
- **Stimme:** Der direkte Weg ruft `video_setup.stimme_fuer(..., standard_ersatz=True)`. Stimmen des Kontos
  (`konto:<kennung>`) spricht nur der direkte Weg. Auf dem Weg über den Sprech-Dienst übergibt der Aufrufer eine leere
  Menge für `konto`; dann gilt eine gewählte Stimme des Kontos als unbekannt, und die Szene wartet. Der Sprech-Dienst
  selbst bleibt unverändert und lehnt solche Stimmen in seiner Prüfung der Anfrage ab
  (`claw/ton_dienst.anfrage_pruefen`).
- **Melden:** `workers/konto_stimmen.py` liest die Liste, `claw/video_setup.konto_stimmen_melden` meldet sie, nur auf
  einem Rechner, der direkt spricht (`WERKBANK_STIMME=elevenlabs`);
  `ordner_melden` meldet die Ordner des Rechners (`video_bild.namen`, `video_code.namen`; der Werkbank-Arbeiter ruft
  es jetzt, siehe Nachtrag 25.12.2026); die Foliensätze meldet die
  Arbeit Video-Skills über `foliensaetze_melden`.
- **Foliensätze melden** (abgestimmt mit Video-Skills, 17.12.2026): In diesem Zweig ruft niemand
  `foliensaetze_melden`; die meldende Stelle baut Video-Skills in seiner Stufe 2. Für sie gilt:
  - Wirft `freigegebene_skills` `ZuordnungFehler`, wird nicht gemeldet, und der Satz des Fehlers wird gezeigt. Die alte
    Liste bleibt.
  - Ohne eingerichtete Ablage wird nicht gemeldet. Eine leere Liste meldet nur, wer die Ablage eingerichtet und das
    Register gelesen hat und wirklich nichts freigegeben findet.
  - Eine Meldung ersetzt die Foliensätze **aller** Marken auf einmal (117 löscht alle Einträge der Art und schreibt die
    neue Liste). Darum nie je Marke melden, sondern einmal mit der Liste über alle Marken. Ein Fehler bei einer Marke
    stoppt damit die Meldung für alle; alle behalten ihre alte Liste.
  - Jeder Skill-Name kommt in einer Meldung nur einmal vor und gehört zu genau einem `mandant` (eine Marke oder
    `allgemein`). Ein doppelter Name lehnt die ganze Meldung ab.
  - `False` von `foliensaetze_melden` wird ausgewertet: Die Meldung ist nicht angekommen oder abgelehnt, die alte
    Liste bleibt.

## Für den Betreiber: was auf sein Wort wartet oder er wissen soll

- **117 einspielen** wartet auf sein Absegnen (Schritt 2).
- **Fremde Figuren:** Eine freigegebene Figur einer anderen Marke zeigt nie, wem sie gehört. Vorgabe der Koordination:
  nicht anzeigen; öffnen nur auf sein Wort.
- **Ordner** neu zuteilen geht bis auf Weiteres nur beim Ausrollen oder über die Datenbank; eine Seite dafür fehlt.
- Das Kästchen „Avatar“ an den Unterlagen bleibt.
- Freigabe einer Figur ist ein Schalter „für alle Marken“, keine Liste je Marke.
- Avatar über den Agenten: nur als Vorschlag, der auf der Markenseite angenommen oder verworfen wird; er bestellt
  nichts.
- Avatar mit Bewegung (eigenes Gesicht) ist vermerkt und kommt später; am Anfang nutzen alle Marken Tux.
- Die Hörprobe läuft ohne Anmeldung über eine signierte Adresse, höchstens gut zwei Stunden gültig, je Stimme
  (Schritt 5).
- Wer bei der Einrichtung eine Marke `allgemein` anlegen will (oder einen Namen, aus dem diese Kennung entsteht),
  bekommt eine rohe Datenbank-Meldung statt eines deutschen Satzes (Folgepunkt, gehört in `api/pult.py`).
- **Stimmen:** Stimmen im ElevenLabs-Konto nie nach Marke oder Person benennen. Die Auswahl zeigt jeder Marke alle
  Stimmen des Kontos. Bevor eine Marke dazukommt, die nicht dem Betreiber gehört, braucht die Auswahl ein Marken-Feld
  je Stimme.
- Als Logo nur Grafiken hochladen, keine Fotos: Logos werden roh abgelegt, Aufnahmedaten bleiben erhalten. Figuren
  werden dagegen ohne Aufnahmedaten neu geschrieben.
- Der erste echte Abruf der Stimmenliste ist ein ElevenLabs-Aufruf und braucht ein eigenes Ja (Schritt 6). Das
  Abspielen einer Hörprobe holt die Vorschau vom Speicher des Anbieters und braucht ebenfalls ein eigenes Ja
  (Schritt 5).
- **Fällt die API oder ihre Datenbank kurz aus:** Nach dem Anschluss wartet ein Werk dann (Hinweis
  `setup_nicht_lesbar`, die Route des Setups antwortet 503), statt ohne die Einstellungen der Marke weiterzubauen.
  Wie es danach weiterläuft, baut der Anschluss. Vor dem Anschluss ändert sich nichts.
- **Figur des Hauses ohne Freigabe:** Wer einer Figur des Hauses einen Besitzer gibt und sie nicht für alle freigibt,
  nimmt sie allen anderen Marken; deren Videos laufen dann ohne Figur (Schritt 4 b).

## Entschieden (Koordination, 16.12.2026)

Entscheidungen der Koordination vom 16.12.2026. Keine davon ist ein Ja des Betreibers; jeder Schritt, der etwas
ändert, braucht weiter sein eigenes Ja.

- **(a) Ordner:** Reihenfolge statt Handgriff. Erst meldet der Anschluss die Ordner, dann teilt der Betreiber zu,
  erst danach liefert die Arbeit das Setup aus. Bis zur Zuteilung bleibt die Marke geschlossen, und das Werk wartet
  mit Hinweis (vom Anschluss zu bauen). Kein Melden von Hand (Schritt 4 c, Regel „Reihenfolge der Ordner“).
  **Gebaut (siehe Nachtrag 25.12.2026).**
- **(b) Figuren-Ablage:** Figuren werden nur über die Instanz hochgeladen, von der der Arbeiter holt (seine
  `MARKETING_BILD_URL`), mit lesender Prüfung vor dem Hochladen (Schritt 5 Punkt 2). Eine gemeinsame Ablage ist ein
  Folgepunkt, nicht Teil dieses Zweigs. Fehlt dem Arbeiter ein Bild, soll das Werk mit Hinweis warten; das ist nicht
  gebaut (Regel „Fehlt ein Bild der Figur“). **Gebaut hinter einem Schalter (siehe Nachtrag 25.12.2026, Punkt 2).**
- **(d) 404 schließt:** Am Code umgesetzt (Commit `d219db7f`): `holen` gibt `None` nur bei Status 200 mit
  `{"setup": null}` (117 fehlt); 404 gibt wie jeder Fehler das Zeichen `nicht_lesbar`, das Werk wartet. Preis: Die API
  mit der Route (Schritt 3) wird vor dem PC ausgerollt; ein PC-Stand, der `holen` ruft, geht erst danach an. Die Regel
  „Basisadresse vor dem ersten Holen prüfen“ bleibt.

## Bleibt beim Betreiber

Die Koordination legt ihm diese Punkte vor; sie entscheidet sie nicht.

- **(c) Hörprobe:** Zählt das Abspielen der Hörprobe (Abruf vom Speicher des Anbieters, ohne Schlüssel und ohne
  Kontingent) als ElevenLabs-Aufruf im Sinne seiner Regel? Bis dahin braucht das Abspielen in jedem Fall ein eigenes
  Ja (Schritt 5 Punkt 4).
- **Hörprobe ohne Anmeldung:** Sie läuft über eine signierte Adresse statt über die Anmeldung, samt dem zusätzlichen
  Eintrag `marke_video.stimmprobe` in `OHNE_PRUEFUNG` (`api/oberflaeche/__init__.py`): Der Einlass-Wächter fragt für
  diese Route den Zugangsdienst nicht, die Signatur ist die Berechtigung.
- **Erlaubter fremder Rechner** für die Vorschau-Datei: `MARKETING_STIMMPROBE_HOSTS`, Vorgabe der Speicher, auf dem
  ElevenLabs die Vorschauen ablegt.
- **Aussehen der Markenseite:** ungeprüft; die neuen Teile erscheinen ungestaltet (Schritt 5 Punkt 5). Regeln für
  `figur` gibt es jetzt (siehe Nachtrag 25.12.2026); das Bild bleibt ungeprüft.

## Bekannte Grenzen

- Freigegeben heißt: für alle eingerichteten Marken. Kommen Marken fremder Kunden dazu, muss die Freigabe auf die
  Marken desselben Dachs begrenzt werden.
- Kennungen von Figuren sind über alle Marken eindeutig: Eine Marke, die `eule_2` bekommt, weiß, dass es irgendwo
  `eule` gibt (ohne die Marke). Wer eine Figur freigibt, sieht, von wie vielen anderen Marken sie gewählt ist, nicht
  von welchen; das ist gewollt.
- Stimmen haben keinen Besitzer. Eine geklonte Stimme einer Person kann jede Marke wählen.
- Die Datenbank kann nicht prüfen, ob ein zugeteilter Ordner-Name am Rechner existiert. Das prüft nur der Arbeiter.
- Ein Video kann mitten im Entstehen die Figur wechseln.
- Trennung der Marken gilt je Antwort, nicht als Berechtigung: Wer den Schlüssel der Markenseite hat, darf jede Marke.

## Stand der Prüfung

Gesamtlauf am 16.12.2026 auf dem Zweig `cc/video-setup-marke`, Commit `ee23b2a4`, drei Läufe nacheinander, mit
gesetztem `MARKETING_TEST_PG_BIN` (die Tests gegen den Wegwerf-Postgres liefen), ohne echten Dienst, ohne echte
Datenbank, ohne Aufruf von ElevenLabs, Higgsfield oder einem Sprachmodell:

| Lauf | bestanden | rot | übersprungen |
| --- | --- | --- | --- |
| `spaces/marketing/tests` | 5614 | 1 (`test_cockpit_contract`, nicht mitgezählt) | 0 |
| `spaces/marketing/claw/tests` | 2553 | 3 (ohne `SALES_CLAW_DIR`, siehe unten) | 3 (`chmod` ist auf Windows ohne Wirkung) |
| `spaces/marketing/workers/tests` | 840 | 0 | 3 (HyperFrames nicht installiert) |

- test_cockpit_contract vorbestehend rot, nicht mitgezählt. Er erwartet fest die Migrationen 001 bis 062 und scheitert
  daran schon auf dem Stand vor diesem Zweig (`01b0ae5c` hat Migrationen bis 116). Der Test, `docs/COCKPIT_CONTRACT.md`
  und die übrigen Dateien, die er liest (außer den Testdateien, die er nur zählt), sind gegenüber `01b0ae5c`
  unverändert.
- Die drei roten Tests in `claw/tests` (`test_abschnitte::test_bauplaene_gleich_wie_sales_claw`,
  `test_formular_entwurf::Entwurf::test_der_katalog_im_prompt_ist_der_von_sales`,
  `test_gestaltung_pruefen::test_schriften_gleich_wie_sales_claw`) vergleichen mit einem Checkout von sales-claw und
  scheitern, wenn `SALES_CLAW_DIR` nicht gesetzt ist, bevor sie Code dieses Zweigs berühren; ihre Dateien sind
  gegenüber `01b0ae5c` unverändert. Mit gesetztem `SALES_CLAW_DIR` bestehen alle drei.

**Danach kam die Fix-Welle nach der Schlussprüfung** (Commits `46383006` und `84ca396d`; sie änderte Code, 117 und
`verify_117`). Ihr Schlusslauf je Testdatei (unter `spaces/marketing`), alle grün: `tests/test_migration_117.py` 52,
`tests/test_migration_117_rueckweg.py` 12, `tests/test_video_setup_live.py` 23, `tests/test_video_setup_api.py` 205,
`tests/test_oberflaeche_marke_video.py` 32, `tests/test_marke_api.py` 255, `claw/tests/test_video_setup.py` 74,
`claw/tests/test_video_figuren.py` 40, `workers/tests/test_konto_stimmen.py` 33, `claw/tests/test_ton_dienst.py` 112,
`claw/tests/test_video_ordner_erlaubt.py` 11; dazu die Nachbarn `claw/tests/test_video_bild.py`, `test_video_code.py`
und `test_video_texte.py` mit 169. Danach der neue Gesamtlauf über die drei Testordner auf dem Code-Stand `84ca396d`
(16.12.2026, drei Läufe nacheinander, Bedingungen wie oben; die Commits danach bis `8889dc2d` ändern nur diese
Liste):

| Lauf (Code-Stand `84ca396d`) | bestanden | rot | übersprungen |
| --- | --- | --- | --- |
| `spaces/marketing/tests` | 5641 | 1 (`test_cockpit_contract`, nicht mitgezählt) | 0 |
| `spaces/marketing/claw/tests` | 2573 | 3 (dieselben drei ohne `SALES_CLAW_DIR`) | 3 (`chmod` wie oben) |
| `spaces/marketing/workers/tests` | 853 | 0 | 3 (HyperFrames nicht installiert) |

**Danach kam der Nachtrag „404 schließt“** (Commit `d219db7f`, nur `claw/video_setup.holen`, sein Test und der
Entwurf). Seine Läufe, alle grün: `claw/tests/test_video_setup.py` 74, `claw/tests/test_video_figuren.py` 40,
`claw/tests/test_video_ordner_erlaubt.py` 11. Die Zahlen des Gesamtlaufs oben gelten für den Stand davor
(`84ca396d`).

**Nicht geprüft:** die echte App, eine Datenbank mit 117 im Betrieb, das Aussehen der Markenseite, die echte Antwort
des Stimmen-Anbieters. Die Ausschnitte in Schritt 5 Punkt 2 (Prüfung der Instanz) und Schritt 6 (Abruf, Meldung,
Leeren) sind nie gelaufen. Die Probe-Kette „117 + `verify_117` + Rückweg in einer Transaktion“ lief an der echten
Datenbank in der Probe vom 16.12.2026 (117, `verify_117`, 117, `verify_117`, Rückweg, Rückweg, 117, `verify_117`,
Rückweg; Schritt 1), in den Tests aber nicht in dieser Form. Die Hörprobe in der App ist ungeprüft. Dass ein Werk
wartet, wenn dem Arbeiter ein Bild der Figur fehlt oder einer Marke noch keine Ordner zugeteilt sind, ist nicht
gebaut und von keinem Test belegt (Folgepunkt für den Anschluss). **Überholt (siehe Nachtrag 25.12.2026):** gebaut hinter je einem Schalter,
mit Tests.

## Nachtrag 23.12.2026: Stimme je Marke angeschlossen

Dieser Nachtrag ist nur Dokumentation; nichts davon ist gelaufen. Jeder Schritt braucht sein eigenes Ja des
Betreibers, auch der Rückweg. Für die Stimme ersetzt er die älteren Stellen dieser Liste, nach denen die Arbeit kein
Setup ausliefert und niemand Stimmen meldet.

### 1. Was mit dem Neustart wirkt

Eine an der Marke gespeicherte Stimme gilt ab dem Neustart des Werkbank-Arbeiters für alle bezahlt vertonten Videos
der Marke, auch für die noch offenen Szenen halb fertiger Videos. Eine Wahl am Auftrag oder an der Szene geht weiter
vor. „Bild neu“ an einer Szene, die schon mit einer anderen Stimme gesprochen ist, spricht diese Szene neu (bezahlt);
das Video hat danach zwei Stimmen.

Eine Stimme aus dem Konto des Stimm-Anbieters spricht nur, wenn der Arbeiter weiß, dass das Konto sie noch hat; sonst
wartet das Video mit einem Hinweis. Lassen sich die Einstellungen der Marke nicht lesen, wartet das Video ebenfalls mit
einem Hinweis, statt still mit einer anderen Stimme zu sprechen; dann wird nichts gesprochen und nichts gezählt. Von
den übrigen Einstellungen der Marke (Foliensatz, Figur, Rahmen, Ordner) liest der Arbeiter weiter nichts.
**Überholt (siehe Nachtrag 25.12.2026):** Foliensatz und Rahmen wirken jetzt, Ordner hinter einem Schalter.

### 2. Vor dem Neustart: Voraussetzungen

Jede Voraussetzung, die den Stimm-Anbieter ruft, braucht das eigene Ja des Betreibers.

- **Schritt 0: Liste lesen und Namen prüfen.** Der Betreiber liest die Liste des Kontos selbst wie in Schritt 6 und
  prüft die Regel zu den Namen aus Schritt 6: Keine Stimme im Konto darf nach einer Person oder einer Marke heißen.
  Das muss vor dem Neustart sein, denn schon der erste Durchlauf des Arbeiters meldet jeden Namen an die Markenseite
  jeder Marke, und er wiederholt das jede Stunde. Eine Stimme, die später ins Konto kommt, erscheint darum ohne
  Prüfung auf allen Markenseiten.
- **Schritt 0b: zwei lesende Abfragen an der Datenbank** (eigenes Ja, Übergabe wie bei den Abfragen oben):

  ```
  printf '%s\n' "SELECT mandant, stimme FROM marketing.video_setup WHERE stimme IS NOT NULL;" | <psql>
  printf '%s\n' "SELECT DISTINCT x.w->>'mandant' FROM marketing.video_arbeit() x(w);" | <psql>
  ```

  Die erste zeigt, welche Marken schon eine Stimme gespeichert haben; für ihre Videos ändert sich die Stimme mit dem
  Neustart (Punkt 1). Die zweite zeigt die Kennungen der Marken aller Werke in Arbeit. Jede muss auf das Muster
  `^[a-z][a-z0-9_-]{0,40}$` passen. Passt eine nicht, warten die Videos dieser Marke auf Dauer mit dem Hinweis, dass
  sich die Einstellungen der Marke nicht lesen lassen.
- **Startumgebung des Arbeiters prüfen.** Die Liste wird nur gelesen und Stimmen des Kontos werden nur gesprochen, wenn
  der Arbeiter direkt beim Stimm-Anbieter spricht (`WERKBANK_STIMME` wie in Schritt 6) und der Schalter „nur lokal“
  (`WERKBANK_STIMME_NUR_LOKAL`) aus ist. Sonst wartet jedes Video einer Marke mit einer Stimme des Kontos, und der
  Hinweis nennt diese Ursache nicht.

### 3. Reihenfolge des Neustarts

Je Schritt mit eigenem Ja:

1. Die API am Rechner der Datenbank und am PC auf den neuen Stand bringen und neu starten, wie in Schritt 3.
2. Erst wenn die API antwortet, den Werkbank-Arbeiter am PC neu starten. Startet er vorher, scheitert die Meldung der
   Liste. Er meldet sie dann erst zehn Minuten später erneut, und bis dahin zeigt die Markenseite keine Stimmen.

### 4. Wie oft der Stimm-Anbieter gerufen wird

Bei jedem Start des Arbeiters liest er die Liste einmal, danach höchstens einmal je Stunde, auch wenn kein Video in
Arbeit ist. Nach einem Fehler beim Lesen (auch bei einer leeren Liste) kommt der nächste Versuch nach zehn Minuten.
Gelesen wird nur die Liste; es wird nichts gesprochen und keine Hörprobe erzeugt. Weil schon der erste Durchlauf den
Anbieter ruft, braucht auch der Neustart des Arbeiters das Ja des Betreibers. Ein Lesen kann einen Durchlauf aufhalten,
im schlimmsten Fall etwa 200 Sekunden.

Scheitert das Lesen, bleibt die zuletzt gelesene Liste stehen. Scheitert nur die Meldung an die API, meldet der
Arbeiter dieselbe Liste alle zehn Minuten erneut, ohne beim Anbieter neu zu lesen. Im Log steht nur die Art des
Fehlers, nie der Schlüssel.

### 5. Prüfen nach dem Neustart

Die Markenseite einer Marke zeigt im Abschnitt „Video“ bei „Stimme“ die Stimmen des Kontos in der Auswahlliste (liest
nur). In der Liste erscheinen nur die fertigen Stimmen (Punkt 8). Ein Video einer Marke mit einer Stimme des Kontos
spricht mit dieser Stimme.

### 6. Rückweg

Die Stimme an der Marke auf „wie im Markenprofil“ stellen und speichern; das wirkt sofort, ohne Neustart.

Ganz zurück: den vorigen Stand auschecken und dieselben Dienste neu starten (die API am Rechner der Datenbank und am
PC, danach den Werkbank-Arbeiter). Datenbank-Schritte gibt es keine. Die gespeicherten Stimmen und die gemeldete Liste
bleiben in der Datenbank stehen; die Videos sprechen danach wieder mit der Stimme des Markenprofils, ohne jeden Hinweis.

### 7. Nicht am echten Rechner geprüft

Nichts davon ist am echten Rechner gelaufen: weder das Lesen der Liste beim Stimm-Anbieter noch die Markenseite mit der
echten Liste noch eine echt gesprochene Szene. Ein Probelauf mit eingespritztem Sprecher hat keine Quelle für die
Liste; eine Marke mit einer Stimme des Kontos wartet dort darum.

### 8. Entschieden am 24.12.2026: nur fertige Stimmen

Die gemeldete Liste ist für alle Marken dieselbe. Damit eine geklonte Stimme einer echten Person nicht für jede Marke
wählbar und hörbar ist, lässt der Arbeiter als Vorgabe nur die fertigen Stimmen des Stimm-Anbieters durch (Art
`premade`). Nur sie stehen in der Liste der Markenseiten, und nur sie spricht der Arbeiter.

Andere Arten schaltet die Variable `WERKBANK_KONTO_STIMMEN_ARTEN` in der Startumgebung des Arbeiters ein: die Arten
durch Komma getrennt, `*` für alle. Das ist ein Schritt mit eigenem Ja des Betreibers, und die Prüfung der Namen aus
Schritt 0 gilt für jede Art, die eingeschaltet wird.

Hat eine Marke schon eine Stimme einer anderen Art gespeichert, warten ihre Videos mit dem Hinweis, dass die Stimme
nicht gemeldet ist. Sie sprechen nie mit einer anderen Stimme.

Nicht am echten Rechner geprüft: ob die Antwort des Stimm-Anbieters für jede Stimme die Art mitliefert. Liefert sie
sie nicht, erscheint nach dem Neustart keine Stimme des Kontos auf den Markenseiten; das ist das Zeichen, hier
nachzusehen.

Eine Zuteilung von Stimmen an einzelne Marken bleibt ein Nicht-Ziel des Entwurfs vom 16.12.

## Nachtrag 25.12.2026: Anschluss von Ordnern, Rahmen und Figur

Dieser Nachtrag ist nur Dokumentation; nichts davon ist gelaufen. Gebaut auf dem Zweig `cc/video-setup-anschluss`,
nur lokal, nicht zusammengeführt und nicht ausgerollt. Jeder Schritt, der etwas ändert, startet oder stoppt, braucht
sein eigenes Ja des Betreibers, auch jeder Rückweg. Für Ordner, Rahmen, Foliensatz und Figur ersetzt er die älteren
Stellen dieser Liste, nach denen der Anschluss fehlt; diese Stellen tragen einen Verweis hierher.

**Leitregel:** Nach dem Ausrollen ändert sich ohne eine bewusste Handlung an keinem Video etwas. Was Verhalten ändern
kann, hängt an einem Schalter in der Startumgebung des Werkbank-Arbeiters, dessen Vorgabe das heutige Verhalten ist,
oder an einer ausdrücklich gespeicherten Wahl der Marke.

### 1. Was gebaut ist

- **Ordner melden** (ohne Schalter): Der Werkbank-Arbeiter meldet die Namen seiner Bild- und Code-Ordner
  (`video_bild.namen`, `video_code.namen`, nie Pfade) über die vorhandene Route `/ordner` an
  `marketing.video_gemeldet`. Beim ersten Durchlauf, danach höchstens einmal je Stunde oder sobald sich die Namen
  ändern; nach einem Fehler nach zehn Minuten erneut. Das ändert an keinem Video etwas.
- **Ordner der Marke** (Schalter `WERKBANK_ORDNER_AUS_SETUP`, Punkt 2): Prüfen, Prompt, Rendern und Kurzform nehmen
  nur die zugeteilten Ordner. Die Arbeit liefert dafür am Setup das Feld `ordner_zugeteilt` (wahr, sobald für die
  Marke einmal `video_setup_ordner_zuteilen` lief, auch mit leeren Listen).
- **Rahmen der Marke** (ohne Schalter, nur mit gespeicherter Wahl): Ein gespeicherter Foliensatz „Erklär-Rahmen mit
  Figur“ (`erklaer`) schaltet den Erklär-Rahmen ein, „Schlicht“ (`standard`) schaltet ihn aus, auch gegen
  `WERKBANK_ERKLAER=1`. Reihenfolge: Auftrag vor Marke vor Rechner; ein Auftrag mit `stil = "erklaer"` schaltet ihn
  nur ein. Ohne gespeicherte Wahl („wie der Rechner es vorgibt“, ein Skill als Foliensatz, kein Setup, Setup nicht
  lesbar) wie bisher. Mit dem Rahmen folgen ihm wie bisher die Figur der Marke und der Stil einer Erklär-Marke
  (`WERKBANK_ERKLAER_MARKEN`); „Schlicht“ an der Marke schaltet beides für diese Marke aus.
- **Figurbild fehlt** (Schalter `WERKBANK_FIGUR_FEHLT`, Punkt 2).
- **Figur am Clip** (ohne Schalter): neue Arbeiter-Route `POST /api/marke/arbeiter/video-setup/clip-figur`
  (`{szene, variante, figur}`, ruft `marketing.video_clip_figur_setzen`). Der Arbeiter meldet direkt nach dem Clip,
  mit welcher Figur er gebaut wurde (die Figur des Rahmens, wenn der Clip sie zeigt, sonst `NULL`). Das schreibt nur
  die Spalte `video_szenen.figur`, die heute niemand liest. Scheitert die Meldung oder fehlt die Route (alte API),
  bleibt die Szene fertig; im Log steht einmal je Fehlerart „Figur am Clip nicht gemeldet“.
- **Prüfseite:** neue Hinweise `ordner_nicht_zugeteilt_<Tag>` und `figur_fehlt_<Tag>` (Punkt 6).
- **Markenseite:** Stilregeln für die Figuren dieser Marke (`li.figur`); am echten Bild ungeprüft.

### 2. Schalter und Vorgaben

| Schalter (Startumgebung des Werkbank-Arbeiters) | Vorgabe | Wirkung |
| --- | --- | --- |
| `WERKBANK_ORDNER_AUS_SETUP` | leer = aus: alle Ordner wie bisher | `1`: nur die zugeteilten Ordner der Marke; jeder andere Wert ist aus |
| `WERKBANK_FIGUR_FEHLT` | `ohne`: das Video entsteht ohne die Figur, Hinweis `figur_nicht_bereit` wie bisher | `warten`: das Werk wartet auf die Figur; jeder unbekannte Wert gilt als `ohne` |

**Mit `WERKBANK_ORDNER_AUS_SETUP=1`** und einem Setup am Werk (117 da):

- Zugeteilt (auch leer): genau diese Ordner; leer heißt bewusst keine (keine Bildschirm- und Code-Folien).
- Nie zugeteilt: Hat dieser Rechner Bild- oder Code-Ordner (dieselben Funktionen wie Prüfen und Rendern:
  `video_bild.wurzeln`, `video_code.wurzeln`) oder lassen sie sich nicht lesen, wartet das Werk vor Texten, Kurzform
  und Sprechen mit dem Hinweis `ordner_nicht_zugeteilt`. Hat er keine, gilt die leere Menge. Nie „alle Ordner“.
- Ohne Setup am Werk (117 fehlt): alle Ordner wie bisher.
- Vor dem Sprechen einer genommenen Szene werden Bild und Code der gespeicherten Szene gegen dieselbe Menge geprüft
  (auch beim Rendern aus dem behaltenen Ton). Passt sie nicht (etwa ein Text, der vor der Zuteilung oder vor dem
  Einschalten geschrieben wurde), scheitert die Szene vor dem Sprechen mit dem Satz „Die Szene nennt ein Bild oder Code
  aus einem Ordner, der der Marke nicht zugeteilt ist. …“; nichts wird gesprochen, gebucht oder gerendert. Auf der
  Prüfseite: Szene neu schreiben oder der Marke den Ordner zuteilen, dann „Nochmal versuchen“. Gerendert wird mit
  Schalter genau der geprüfte Inhalt: Code-Schritte frisch aus den Ordnern der Marke gelesen, nicht die gespeicherten
  Zeilen.

**Mit `WERKBANK_FIGUR_FEHLT=warten`:** Lässt sich die Bildfigur der Marke nicht holen, wartet das Werk vor dem Sprechen
(vor und nach dem Nehmen, auch aus dem behaltenen Ton) mit dem Hinweis `figur_fehlt`, und still vor Texten und
Kurzform (wie bei einer Person). Nie eine andere Figur; der nächste Durchlauf holt die Figur neu. Für eine Person gilt
weiter ihr eigenes Warten (`person_nicht_bereit`).

### 3. Ausrollen

Je Schritt mit eigenem Ja. Vorher die Voraussetzungen der Ausroll-Liste (117 drin, Schritt 3).

1. **Die API zuerst** (am Rechner der Datenbank und am PC, wie in Schritt 3): Sie liefert `ordner_zugeteilt` und die
   Route `/clip-figur`. Ein Arbeiter auf dem neuen Stand an einer alten API meldet die Figur am Clip vergeblich (404,
   eine Logzeile, keine Wirkung auf das Video); mit eingeschaltetem `WERKBANK_ORDNER_AUS_SETUP` würde an einer alten API
   jede Marke mit Setup als „nie zugeteilt“ gelten und warten. Darum den Schalter nie vor der neuen API einschalten.
2. **Danach den Werkbank-Arbeiter** neu starten, beide Schalter aus (Vorgabe). Er meldet die Ordner beim ersten
   Durchlauf. Prüfen, liest nur:

   ```
   printf '%s\n' "SELECT art, kennung, gemeldet_am FROM marketing.video_gemeldet WHERE art IN ('bild_ordner', 'code_ordner') ORDER BY art, kennung;" | <psql>
   ```

   Ab jetzt wirkt eine gespeicherte Wahl des Foliensatzes an der Marke (Punkt 1). Vorher lesen, welche Marken eine
   haben (liest nur):

   ```
   printf '%s\n' "SELECT mandant, foliensatz FROM marketing.video_setup WHERE foliensatz IN ('erklaer', 'standard');" | <psql>
   ```

### 4. Reihenfolge fürs Einschalten der Ordner

1. **Erst melden lassen** (Punkt 3, Schritt 2): Die Ordner stehen in `marketing.video_gemeldet`.
2. **Dann teilt der Betreiber zu**, je Marke, wie in Schritt 4 c (`video_setup_ordner_zuteilen`). Für eine Marke, die
   bewusst keine Ordner bekommen soll, beide Arten als `'{}'::text[]` zuteilen: Das gilt jetzt als Zuteilung (bewusst
   keine), nicht als „nie zugeteilt“. Prüfen, welche Marken mit Werken in Arbeit noch nie zugeteilt sind (liest nur):

   ```
   printf '%s\n' "SELECT DISTINCT x.w->>'mandant' AS marke FROM marketing.video_arbeit() x(w) WHERE NOT EXISTS (SELECT 1 FROM marketing.video_setup s WHERE s.mandant = x.w->>'mandant' AND s.ordner_am IS NOT NULL);" | <psql>
   ```

   Jede Marke in dieser Antwort wartet nach dem Einschalten, solange dieser Rechner Ordner hat.
3. **Erst dann `WERKBANK_ORDNER_AUS_SETUP=1`** in die Startumgebung des Werkbank-Arbeiters und den Arbeiter neu
   starten.

`WERKBANK_FIGUR_FEHLT=warten` hängt nicht an dieser Reihenfolge; es ist eine eigene Entscheidung des Betreibers.

### 5. Rückwege

- **Ordner:** `WERKBANK_ORDNER_AUS_SETUP` aus der Startumgebung nehmen und den Arbeiter neu starten: wieder alle
  Ordner. Die Zuteilungen bleiben in der Datenbank stehen und wirken dann nicht. Eine Zuteilung zurück auf „nie
  zugeteilt“ zu setzen, gibt es nicht als Funktion (`'{}'` heißt jetzt „bewusst keine“); wer das will, braucht einen
  eigenen Datenbank-Schritt mit eigenem Ja.
- **Figur fehlt:** `WERKBANK_FIGUR_FEHLT` aus der Startumgebung nehmen (oder `ohne`) und den Arbeiter neu starten.
- **Rahmen der Marke:** an der Marke „wie der Rechner es vorgibt“ wählen und speichern; das wirkt beim nächsten
  Durchlauf, ohne Neustart.
- **Ganz zurück:** den vorigen Stand auschecken und dieselben Dienste neu starten (erst den Arbeiter, dann die API,
  damit kein neuer Arbeiter an einer alten API läuft). Datenbank-Schritte gibt es keine. Die gemeldeten Ordner in
  `marketing.video_gemeldet` und die Figuren in `video_szenen.figur` bleiben stehen; niemand liest sie dann.

### 6. Hinweise auf der Prüfseite

- `ordner_nicht_zugeteilt_<Tag>`: nur am selben Tag und solange das Werk noch Texte oder Ton braucht (eine Szene in
  `geplant`, `text_ok` oder `wird_erzeugt`, oder noch keine Szene).
- `figur_fehlt_<Tag>`: wie `setup_nicht_lesbar`, am selben Tag und solange eine Szene zum Sprechen wartet. Vor den
  Texten und vor der Kurzform wartet das Werk still (wie bei einer Person); bei einem Reel ohne Szenen steht dann kein
  Hinweis da.

### 7. Nicht gebaut, nicht geprüft

- **Regie-Weg:** `spaces/video/regie/werkzeuge/vorgaben.py` nimmt die Ordner schon aus dem Setup, ohne Schalter: Eine
  Marke ohne Zuteilung bekommt dort die leere Menge, also Videos ohne Bildschirm- und Code-Folien, ohne Warten und ohne
  Hinweis. Das ist nicht Teil dieses Zweigs und unverändert. Die kleinste Behebung: dort nur bei
  `ordner_zugeteilt` gleich wahr die zugeteilten Ordner nehmen, sonst alle wie bisher (das Feld liefert die API jetzt).
- Nichts davon ist am echten Rechner gelaufen: weder das Melden der Ordner an der echten API noch eine echt
  gerenderte Szene mit Ordnern der Marke noch die Markenseite im Bild.

# Video-Setup je Marke: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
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

**Reihenfolge in einem Satz:** erst Probe von 117 mit `ROLLBACK`, dann 117 einspielen, dann die `marketing-api` auf PC
und VM, dann Besitzer der Figur und Ordner der laufenden Reihen, dann die Prüfung im Bild; der erste Abruf der
Stimmenliste ist ein eigener Prüfschritt (Schritt 6).

**Zurück geht es in umgekehrter Reihenfolge:** erst die Rückwege von Schritt 6 und 4, dann 3, zuletzt 2. Schritt 1 und
5 hinterlassen in der Datenbank nichts, außer was in Schritt 5 ausdrücklich gespeichert oder hochgeladen wird. Der
Rückweg von Schritt 2 nie, solange irgendwo der neue Stand der `marketing-api` läuft: Der Kopf des Rückwegs verlangt,
vorher alles anzuhalten oder zurückzusetzen, was die Funktionen aus 117 ruft (Marketing-API, Werkbank-Arbeiter), sonst
scheitern deren Aufrufe.

## Schritt 1: Voraussetzungen und Probe auf der echten Datenbank

**Stand der Proben.** Der Stand 4ea7f22d wurde am 16.12. geprobt (grün, Datenbank vorher und nachher gleich). Die drei
Dateien haben sich danach geändert (letzter Stand eb629c9d für 117 und Rückweg, a6a0d295 für `verify_117`); dieser
Stand wartet auf eine neue Probe. Eine Probe gilt nur für genau den geprobten Stand der drei Dateien. Die Blobs dieses
Stands:

| Datei | Blob |
| --- | --- |
| `spaces/marketing/db/117_video_setup.sql` | `11d8c3df` |
| `spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql` | `9db97828` |
| `spaces/marketing/db/verify_117.sql` | `15f46d64` |

**Die Probe fährt nur die Koordination.** Sie ist die Vorstufe direkt vor dem Einspielen (Schritt 2), nicht ein Lauf
Tage vorher.

**a) Stand auf master.** Dieser Schritt liest nur und ändert nichts. Am PC in einem Checkout von vibemind-os:

```
git rev-parse <commit>:spaces/marketing/db/117_video_setup.sql <commit>:spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql <commit>:spaces/marketing/db/verify_117.sql
```

Erwartung: die drei Blobs der zuletzt grün geprobten Fassung (oben, sofern danach keine neue Fassung geprobt wurde).
Weicht einer ab, gilt die Probe nicht: neue Probe nach d).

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

**d) Probe mit `ROLLBACK`.** Nur die Koordination, eigenes Ja des Betreibers. 117, `verify_117` und der Rückweg laufen
einmal auf der echten Datenbank, in **einer** Transaktion, die immer zurückgerollt wird (dasselbe wie
`spaces/marketing/scripts/migration_probe.py`, nur über `<psql>`). So ist jede der drei Dateien im geprobten Stand
einmal gegen die echte Datenbank gelaufen:

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/117_video_setup.sql; \
  grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_117.sql; \
  grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/rueckweg/117_video_setup_zurueck.sql; \
  printf '%s\n' "SELECT to_regclass('marketing.video_setup') IS NULL AS ohne_117, (SELECT count(*) FROM pg_constraint WHERE conname = 'mandanten_id_nicht_allgemein') AS sperre;"; \
  printf 'ROLLBACK;\n' ) | <psql>
```

**Prüfen:** kein Fehler; die Zeile `NOTICE:  verify_117 ok`; nach dem Rückweg `ohne_117` gleich `t` und `sperre` gleich
`0`; letzte Zeile `ROLLBACK`. Danach die Abfrage aus b) noch einmal: dasselbe wie vorher. `verify_117` legt die
Probe-Marken `p117a` und `p117b` an, ersetzt die gemeldeten Stimmen, Ordner und Foliensätze und schreibt den Besitzer
von `tux` kurz um, alles nur innerhalb der zurückgerollten Transaktion.

Gemessene Laufzeit der ganzen Transaktion bei der Probe: _(trägt die Koordination nach ihrer Probe ein)_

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
- Das Zeitfenster zum Einspielen für die ganze Migration wählen: Bis `COMMIT` warten Arbeiter, die `video_szenen`
  schreiben oder lesen, am Ende auch jedes Lesen der Marken.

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
marketing-api`).

**Prüfen** (liest nur), auf beiden Rechnern: `/api/health` zeigt `200`; im Log der API kein Fehler beim Import. Auf
dem PC zeigt die Abfrage der Kommandozeile wieder das Paar aus Starter und Python mit neuer `ProcessId`; auf der VM
zeigt `git -C ~/marketing-os rev-parse --short HEAD` den Kurz-SHA von `<commit>`. In der App zeigt die Markenseite
einer aktiven Marke den Abschnitt „Video“ mit Foliensatz, Figur (darunter „Tux – freigegeben“), Stimme („wie im
Markenprofil“ und der Satz „Der Rechner hat noch keine Stimmen gemeldet.“) und Ordner („Dieser Marke ist noch kein
Ordner zugeteilt.“).

**Rückweg:** PC: `spaces/marketing` im `<marketing-checkout-pc>` auf `<vorher>`, die API neu starten wie in Punkt 2.
VM: wie Welle 1b, Schritt 4 b) „Rückweg“ (`git -C ~/marketing-os checkout --detach <vorher>`,
`sudo systemctl restart marketing-api`; solange der Rückweg gilt, kein `marketing-aktualisieren.sh`). Die Datenbank
darf auf 117 bleiben: Der alte Stand ruft keine Funktion aus 117.

Nur mit eigenem Ja des Betreibers.

## Schritt 4: Besitzer der heutigen Figur, Ordner der laufenden Reihen

**Was:** Seit Welle 1c entstehen Videos unter der aktiven Marke. Damit laufende Videoreihen nach dem Anschluss ihre
Bildschirm- und Code-Folien behalten, bekommen die Marken, die der Betreiber nennt, die heutigen Ordner-Namen
zugeteilt; im selben Schritt bekommt die heutige Figur ihren Besitzer. Welche Marken das sind, prüft dieser Schritt an
den Werken der letzten Wochen, nicht aus dem Gedächtnis.

Warum vor dem Anschluss: Liefert die API das Setup an den Arbeiter, gelten für Ordner nur noch die zugeteilten Namen,
und leer heißt keine (`claw/video_setup.werte`). Ohne Zuteilung hätte eine Marke dann keine Bildschirm- und
Code-Folien. Bis zum Anschluss ändert eine Zuteilung an keinem Video etwas.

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
steht `tux` danach unter den eigenen Figuren, mit dem Schalter „Für andere Marken freigegeben“. Nimmt diese Marke die
Freigabe zurück, sehen die anderen Marken an ihrer Wahl den Hinweis, dass die Figur nicht mehr freigegeben ist.

**Prüfen** (liest nur): die Abfrage der Figuren aus Schritt 2 zeigt `tux | haus | f | t`.

**Rückweg** (eigenes Ja): `printf '%s\n' "SELECT marketing.video_figur_besitzer_setzen('tux', NULL, true, 'Ausrollen');" | <psql>`
stellt den Startwert aus 117 wieder her (ohne Besitzer, freigegeben).

**c) Ordner zuteilen.** Nur über `marketing.video_setup_ordner_zuteilen(p_mandant, p_bild_ordner, p_code_ordner,
p_von)` in der Datenbank. Eine Route oder Seite dafür gibt es nicht; die Markenseite zeigt die zugeteilten Ordner nur
an.

**Voraussetzung: Die Namen sind gemeldet.** Die Funktion nimmt nur Namen, die der Rechner für ihre Art gemeldet hat
(`marketing.video_gemeldet`, Art `bild_ordner` bzw. `code_ordner`), sonst bricht sie mit „Video-Setup: Ungültiger
Ordner-Name.“ ab. **Heute meldet sie niemand:** Melden ist Teil des Anschlusses (Aufgabe 9). Lesen, was gemeldet ist
(liest nur):

```
printf '%s\n' "SELECT art, kennung, gemeldet_am FROM marketing.video_gemeldet WHERE art IN ('bild_ordner', 'code_ordner') ORDER BY art, kennung;" | <psql>
```

Ist die Liste leer, gibt es zwei Wege; welchen, entscheidet die Koordination mit dem Betreiber:

1. **Einmal von Hand melden.** Mit Schlüssel, darum **führt der Betreiber das selbst aus**, eigenes Ja. Am PC im
   `<marketing-checkout-pc>`, in einer Shell, in der `WERKBANK_BILD_WURZELN` und `WERKBANK_CODE_WURZELN` so gesetzt
   sind wie beim Werkbank-Arbeiter (Startskript); `MARKETING_BILD_URL` und `MARKETING_BILD_KEY` liest der Ausschnitt
   wie die Arbeiter aus `Vibemind_V1/.env`, ohne sie zu zeigen. Den Ausschnitt mit `| <python> -` übergeben (in
   PowerShell 7 zwischen `@'` und `'@`, das schließende `'@` ganz am Anfang seiner Zeile):

   ```
   import os, sys
   from spaces.marketing.claw import video_bild, video_code, video_setup
   from spaces.marketing.workers.bild_worker import umgebung_laden
   umgebung_laden()
   bild, code = video_bild.namen(), video_code.namen()
   print('Bildordner:', bild, 'von', len(video_bild.wurzeln()))
   print('Code-Ordner:', code, 'von', len(video_code.wurzeln()))
   if not bild and not code:
       sys.exit('keine Ordner gefunden, nichts gemeldet')
   print('gemeldet:', video_setup.ordner_melden(os.environ['MARKETING_BILD_URL'], os.environ['MARKETING_BILD_KEY'], bild, code))
   ```

   Er zeigt nur Namen, nie Pfade. Ist die Zahl der Namen kleiner als die Zahl hinter „von“, passt ein Name nicht auf
   `^[a-z0-9_]{1,30}$` und wird nie gemeldet (`video_bild.namen`, `video_code.namen`); ein Umbenennen im Startskript
   ist eine eigene Entscheidung. Erwartung: `gemeldet: True`. Die Meldung ersetzt beide Listen.
   **Rückweg** (eigenes Ja): derselbe Ausschnitt mit `[]` statt `bild` und `code` im letzten Aufruf leert beide Listen.
   Schon zugeteilte Ordner bleiben zugeteilt (die Funktion prüft die Namen nur beim Zuteilen).
2. **Warten, bis der Arbeiter nach dem Anschluss meldet.** Dann muss der Anschluss so ausgerollt werden, dass der
   Arbeiter meldet und die Ordner zugeteilt sind, bevor `arbeit()` das Setup ausliefert (Abschnitt „Regeln für den
   Anschluss“).

**Zuteilen,** eigenes Ja, je Marke aus a), auf dem Mini-PC:

```
printf '%s\n' "SELECT marketing.video_setup_ordner_zuteilen('<marke>', ARRAY['<bild-ordner>']::text[], ARRAY['<code-ordner>']::text[], 'Ausrollen');" | <psql>
```

Die Funktion setzt beide Listen ganz (sie ergänzt nicht), höchstens 20 Namen je Art; eine Art ohne Ordner als
`'{}'::text[]`. Sie trägt dazu ein, wer und wann zugeteilt hat. Die Antwort ist das Setup der Marke; darin stehen
`bild_ordner` und `code_ordner` wie zugeteilt. Auf der Markenseite stehen sie danach unter „Ordner“.

**Rückweg** (eigenes Ja): dieselbe Funktion mit `'{}'::text[]` für beide Arten leert die Zuteilung der Marke.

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
2. **Eigene Figur hochladen.** Ein Bild oder drei (Mund zu, halb offen, offen), PNG oder JPG, quadratisch, bis 4 MB
   je Bild. Danach steht sie unter „Figuren dieser Marke“, noch nicht freigegeben, und ist in der Auswahl der Figur
   als „(eigene)“ wählbar. Hochladen geht nur, wenn an dieser `marketing-api` die Ablage eingerichtet ist
   (`MARKETING_FIRMEN_ABLAGE`), sonst kommt „Figuren: Die Ablage für Figuren ist nicht bereit.“. Die Bilder liegen
   dann nur in der Ablage der API, über die hochgeladen wurde.
3. **Hörprobe** (erst nach Schritt 6 mit Meldung): Spielt sie in der echten App? Die Route nimmt eine signierte
   Adresse statt der Anmeldung, weil ein Audio-Element kein Anmelde-Token mitschickt; die Adresse gilt höchstens gut
   zwei Stunden, je Stimme. Eine Stimme ohne Vorschau oder mit einer Vorschau außerhalb der erlaubten Rechner
   (`MARKETING_STIMMPROBE_HOSTS`, Vorgabe der Speicher, auf dem ElevenLabs die Vorschauen ablegt) zeigt „keine
   Hörprobe“.
4. **Aussehen:** Die Klassen `stimmen` und `figur` haben im Stylesheet der Oberfläche keine Regeln; diese Teile
   erscheinen ungestaltet. Das ist ein Folgepunkt, kein Fehler.
5. Auf der englischen Seite dieselben Teile in Englisch.

Bei Abweichung: anhalten, den Befund der Bau-Sitzung geben; bei einem Fehler im Betrieb den Rückweg von Schritt 3.

**Rückweg:** Eine Wahl zurück auf die Vorgaben: „wie der Rechner es vorgibt“, „Vorgabe des Rechners“, „wie im
Markenprofil“ und speichern (die Zeile im Setup bleibt, mit lauter Vorgaben). Eine hochgeladene Figur über „Löschen“ an
der Figur (mit dem Kästchen bestätigen); sie verschwindet aus der Datenbank und ihr Ordner aus der Ablage.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas gespeichert oder hochgeladen wird.

## Schritt 6: Stimmenliste des Kontos, erster echter Abruf

**Der erste echte Abruf ist zugleich die Prüfung der Form.** `workers/konto_stimmen.py` ist nur gegen die
Dokumentation von `GET /v2/voices` gebaut und gegen einen nachgebauten Dienst getestet; die echte Antwort hat noch
niemand gesehen. **Der Abruf ist ein ElevenLabs-Aufruf und braucht ein eigenes Ja des Betreibers.** Er liest nur die
Liste (kein Sprechen, keine Hörprobe erzeugt) und bis zu 10 Seiten zu je 100 Stimmen. Mit Schlüssel, darum **führt
der Betreiber das selbst aus.** Am PC im `<marketing-checkout-pc>`, Übergabe wie in Schritt 4 c):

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
Stimmen mit Vorschau. Bricht der Abruf mit `KontoFehler` ab, zeigt der Text nur die Art des Fehlers: „ElevenLabs
lieferte keine Stimmenliste“ oder „ElevenLabs lieferte kein JSON“ heißt, die Form passt nicht: **anhalten** und den
Befund der Bau-Sitzung geben. Ist `name` oder `probe` überall `0`, obwohl das Konto Namen und Vorschauen zeigt, passt
die Form ebenfalls nicht. `ElevenLabs HTTP <Status>` ist ein Befund zum Zugang, nicht zur Form.

**Melden** (nur wenn die Markenseite die Stimmen schon vor dem Anschluss zeigen soll, etwa für die Hörprobe in
Schritt 5), eigenes Ja, Betreiber: diese Zeilen an den Ausschnitt oben anhängen, dann laufen Abruf und Meldung in
einem Lauf (beide Ja vorher):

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

**Rückweg:** Der Abruf hinterlässt nichts. Eine Meldung (eigenes Ja): derselbe Aufruf mit `[]` statt `s` leert die
Liste. Eine schon gespeicherte Wahl `konto:<kennung>` bleibt im Setup stehen (geprüft wird nur beim Speichern).

Nur mit eigenem Ja des Betreibers.

## Regeln für den Anschluss (Aufgabe 9, erst nach Welle 1c; in diesem Zweig nicht gebaut)

Solange der Anschluss fehlt: Niemand meldet Stimmen, Ordner und Foliensätze, kein Video ändert sich, und
hochgeladene Figuren erscheinen nicht im Video. Für den Bau des Anschlusses gilt:

- **Setup am Werk:** Die Antwort für den Arbeiter trägt das Setup der Marke. Dafür ruft `arbeit()` in
  `api/werkbank.py` für jedes Werk `video_setup.fuer_arbeit(mandant)` (in `api/video_setup.py`; wirft nie, `None` bei
  jedem Fehler und ohne 117). Der Arbeiter erkennt am Feld `setup`, ob die API das Setup kennt; fehlt es, arbeitet er
  wie heute. API und Arbeiter lassen sich darum nacheinander ausrollen.
- **Reihenfolge beim Ausrollen:** Erst meldet der Arbeiter die Ordner, dann sind die Ordner der laufenden Reihen
  zugeteilt (Schritt 4 c), erst danach liefert `arbeit()` das Setup aus.
- **Figur am Clip:** `video_clip_figur_setzen` direkt nach `video_szene_clip_setzen` (zwei Schritte, keine Lücke),
  auch mit `NULL`, wenn ohne Figur gebaut wurde.
- **Ordner:** `bild_ordner` und `code_ordner` gehen als Liste oder Menge an die Lesestellen, nie als Zeichenkette (eine
  Zeichenkette heißt dort: keine Ordner).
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
- **Ablage und Arbeiter:** Die Bilder einer hochgeladenen Figur liegen nur in der Ablage der `marketing-api`, über die
  hochgeladen wurde; die Route `/api/marke/arbeiter/video-setup/figuren/{kennung}/{bild}` liefert sie aus genau dieser
  Ablage. Holt der Arbeiter über eine andere API, findet er sie nicht und baut ohne diese Figur.
- **Stimme:** Der direkte Weg ruft `video_setup.stimme_fuer(..., standard_ersatz=True)`. Eine Stimme `konto:<kennung>`
  wirkt bisher nur auf dem direkten Weg; der Sprech-Dienst lehnt sie in seiner Prüfung der Anfrage ab
  (`claw/ton_dienst.anfrage_pruefen`) und muss sie beim Anschluss zulassen.
- **Melden:** `workers/konto_stimmen.py` liest die Liste, `claw/video_setup.konto_stimmen_melden` meldet sie;
  `ordner_melden` meldet die Ordner des Rechners (`video_bild.namen`, `video_code.namen`); die Foliensätze meldet die
  Arbeit Video-Skills über `foliensaetze_melden`.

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
- Der erste echte Abruf der Stimmenliste ist ein ElevenLabs-Aufruf und braucht ein eigenes Ja (Schritt 6).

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

**Nicht geprüft:** die echte App, eine Datenbank mit 117 im Betrieb, das Aussehen der Markenseite, die echte Antwort
des Stimmen-Anbieters.

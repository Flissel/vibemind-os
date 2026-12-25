# Kanäle beliefern, Stufe A: Ausroll-Liste

Diese Liste ist nur Dokumentation. Beim Bau ist nichts davon gelaufen (Entscheidung 6 der Koordination: Ausrollen,
Schalter und Einstellung der Marke übernimmt die Koordination nach dem Review). Jeder Schritt, der etwas ändert,
startet oder stoppt, braucht sein eigenes Wort des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt
nicht für einen anderen. Schritte, die nur lesen, sagen das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht
der Betreiber selbst.

Der Bau (Plan `docs/superpowers/plans/2026-12-25-kanaele-beliefern-stufe-a.md`, Entwurf
`docs/superpowers/specs/2026-12-25-kanaele-beliefern-design.md`, Zweig `cc/kanaele-beliefern`) bringt:

- `spaces/marketing/claw/kanaele.py`: eine Tabelle Art → Kanäle, Längen, Texte je Kanal, Einstellung je Marke.
- `spaces/marketing/api/verteiler.py`: Router `/api/verteiler/arbeiter/` (Kopf `X-Bild-Key`, vom globalen
  `X-API-Key` ausgenommen) mit `stuecke`, `abgeben`, `abgeschlossen`, `aufraeumen`, `kalender/faellig`,
  `kalender/{id}/bild`, `kalender/{id}/video`, `kalender/{id}/newsletter`, `kalender/{id}/vermerk`,
  `kalender/einreichen`. Dazu `pult.newsletter_anlegen` (aus `inhalt_aus_vorlage` herausgelöst, Verhalten gleich).
- `spaces/marketing/workers/auftrag_arbeiter.py`: neue Schritte je Takt nach dem Auftragsbuch: `verteiler`,
  `aufraeumen`, `kalender`, `einreichen`.
- Migration 122 (`spaces/marketing/db/122_bildbeitrag.sql`, Rückweg `db/rueckweg/122_bildbeitrag_zurueck.sql`,
  Nachweis `db/verify_122.sql`): nur Datei, auf keiner echten Datenbank gelaufen, nur gegen einen Wegwerf-Postgres
  geprüft.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Die Platzhalter
`<mini-pc>`, `<psql>`, `<db-container>`, `<db-name>`, `<marketing-checkout-pc>`, `<marketing-umgebung-pc>`,
`<marketing-umgebung-vm>`, `<vm>`, `<python>` und `<vorher>` bedeuten dasselbe wie in der Ausroll-Liste von Welle 1b
(`docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`). `<psql>` steht für
`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`, SQL kommt immer über stdin.
Zusätzlich:

- `<commit>`: der gemergte Stand von vibemind-os mit diesem Zweig auf master.
- `<api-arbeiter>`: die `marketing-api`, auf die der Auftrags-Arbeiter zeigt (`MARKETING_BILD_URL` in seiner Umgebung).
  Nur dort werden Schalter und Einstellungen gesetzt (Abschnitt 3). Ihre Umgebungsdatei heißt `<umgebung-arbeiter>`;
  das ist `<marketing-umgebung-vm>` oder `<marketing-umgebung-pc>`.
- `<marke>`: die Firmen-ID der eigenen Marke des Betreibers (Entscheidung 1: die sieben Kanäle gehören ihr), wie
  in `marketing.mandanten.id`.
- `<link>`: der Link der Marke, nur `https://…`.
- `<stichtag>`: Zeitpunkt des Einschaltens, ISO 8601 mit Zone, etwa `2026-12-28T09:00:00+01:00`.

Vorab: Claim in `002_Koordination_Live.md` (Mini-PC: Datenbank, Schema `marketing`; VM und PC: `marketing-api`; PC:
Auftrags-Arbeiter) und im `WORKBOARD.md` setzen und sofort committen. Bei fremdem aktivem Claim nichts anfassen und
nachfragen.

**Reihenfolge in einem Satz** (Entwurf, Abschnitt 9): erst beide APIs mit dem neuen Stand und alle Schalter aus,
dann der Arbeiter, dann die Marke eintragen und den Verteiler einschalten, einen Tag beobachten, dann der Kalender,
dann 122 mit Probe und `bild`, zuletzt Kalender-Videos nur mit dem Kosten-Schalter.

**Regel ab jetzt** (Kopf von 122): **080 nie erneut einspielen ohne danach 122.** 080 legt die Hülle
`pult_bild_einsetzen(uuid, jsonb, text)` neu an und überschreibt damit die Hülle aus 122; danach könnte der
Bild-Arbeiter das Bild eines Bildbeitrags nicht mehr einsetzen.

## 0. Was ohne Schalter geschieht

Mit dem neuen Stand und ohne Schalter (`MARKETING_VERTEILER`, `MARKETING_KALENDER` nicht genau `an`) und ohne
`MARKETING_VERTEILER_MARKEN` ändert sich am Ergebnis nichts. Der neue Arbeiter fragt in jedem Takt vier Routen
(`stuecke`, `aufraeumen`, `kalender/faellig`, `kalender/einreichen`). Alle antworten ohne Schreiben mit `aus` oder
einer leeren Liste. Alle vier lesen die Datenbank dabei nicht. Ein Zug von `sales-update` auf der VM,
der Marketing mitzieht, ist darum mit allen Schaltern aus harmlos.

## 1. `marketing-api` am PC und auf der VM

Je Rechner ein eigenes Wort. Beide Rechner, denn die App kann auf jede der beiden zeigen und der Arbeiter zeigt auf
eine davon. Keine neue Einstellung nötig, alle Schalter bleiben aus.

**a) PC.**

1. Im `<marketing-checkout-pc>` zuerst `git status`. Vorbestehende Arbeit dort gehört nicht dieser Liste und wird
   nicht verworfen. `<vorher>` notieren (`git rev-parse --short HEAD`). Erst lesen:
   `git diff --stat <vorher> <commit> -- spaces/marketing`. Steht dort auf master noch nicht ausgelieferte Arbeit
   außer diesem Zweig: **anhalten und den Betreiber fragen.** Sonst `spaces/marketing` auf `<commit>` bringen, wie
   bisher als Betriebs-Commit („spaces/marketing auf master …“).
2. Die API neu starten wie in Welle 1b, Schritt 4 a) Punkt 4. Die Prozesse findet man über ihre Kommandozeile
   (`spaces\.marketing\.api\.server`), nie über den Port. Dann die Wurzel samt Kind beenden
   (`taskkill /T /F /PID <Wurzel>`) und
   `Start-ScheduledTask -TaskName 'VibeMind Marketing (Waechter)'`.

**Prüfen** (liest nur):

```
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:5510/api/health
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:5510/api/verteiler/arbeiter/stuecke
```

Erwartung: `200`, dann `401` mit dem Text „Bild-Schluessel fehlt oder falsch“ (die Route gibt es, ohne `X-Bild-Key`
lehnt sie ab). Der alte Stand antwortet dort anders: `404` oder die Absage des globalen `X-API-Key`. Zusätzlich
`Select-String -LiteralPath <marketing-checkout-pc>\spaces\marketing\api\server.py -Pattern 'verteiler'`: mindestens
eine Zeile. Im Log `logs\marketing\marketing_api.err.log` kein Fehler beim Import.

**Rückweg:** `spaces/marketing` im `<marketing-checkout-pc>` auf `<vorher>`, die API wie in Punkt 2 neu starten.

**b) VM**, erst nachdem `<commit>` auf `origin` liegt (Push mit eigenem Wort).

1. Prüfen, liest nur: `ssh <vm> "git -C ~/marketing-os rev-parse --short HEAD"`, als `<vorher>` notieren.
2. Neuer Stand und Neustart: `ssh <vm> "bash ~/sales-claw/deploy/marketing-aktualisieren.sh"`. Das Skript zieht den
   schlanken Checkout nach und startet `marketing-api` (`marketing-api.service`) selbst neu, wenn sich unter
   `spaces/marketing` etwas geändert hat. Ohne das Skript: `git -C ~/marketing-os checkout --detach <commit>` und
   `sudo systemctl restart marketing-api`.

**Prüfen** (liest nur): `ssh <vm> "systemctl is-active marketing-api; git -C ~/marketing-os rev-parse --short HEAD"`
zeigt `active` und den Kurz-SHA von `<commit>`; `/api/health` und `/api/verteiler/arbeiter/stuecke` antworten über die Adresse der VM wie am PC (`200`, `401`).

**Rückweg:** `ssh <vm> "git -C ~/marketing-os checkout --detach <vorher> && sudo systemctl restart marketing-api"`.
Solange der Rückweg gilt, kein `marketing-aktualisieren.sh` und kein `sales-update` auf der VM: Beide zögen den neuen
Stand wieder nach.

## 2. Auftrags-Arbeiter am PC

Eigenes Wort. Erst nach Abschnitt 1 auf `<api-arbeiter>`. Ein neuer Arbeiter vor der neuen API bekommt auf jede neue
Route `404`, das Log zeigt dann je Takt „API-Fehler 404“, und das Auftragsbuch läuft trotzdem weiter.

1. Der Arbeiter läuft aus dem `<marketing-checkout-pc>` (Startskript: Dienst `marketing_auftrag_arbeiter`, Port 8147).
   Mit Abschnitt 1 a) ist der Code schon auf `<commit>`; der laufende Prozess hat ihn aber noch nicht geladen.
2. Prozesse finden, liest nur:
   `$p = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'spaces\.marketing\.workers\.auftrag_arbeiter' }); $p | Select-Object ProcessId, ParentProcessId; $p | Where-Object { $_.ParentProcessId -notin $p.ProcessId } | ForEach-Object { "Wurzel: $($_.ProcessId)" }`.
   Erwartung wie bei der API: zwei Zeilen, eine Wurzel (Starter und Kind). Sonst anhalten.
3. Nur neu starten, wenn gerade kein Reel entsteht. Ruhig ist er direkt nachdem `http://127.0.0.1:8147/` ein neues
   `letzter_lauf` zeigt (danach ruht er bis zum nächsten Takt). Dann `taskkill /T /F /PID <Wurzel>` und
   `Start-ScheduledTask -TaskName 'VibeMind Marketing (Waechter)'`.

**Prüfen** (liest nur): Zuerst den Befehl aus Punkt 2 noch einmal. Erwartung: wieder genau **eine** Wurzel (zwei
Zeilen, Starter und Kind), mit neuer `ProcessId`. Zwei Wurzeln heißen: zwei Arbeiter laufen nebeneinander und geben
doppelt ab. Dann die neuere Wurzel samt Kind beenden (`taskkill /T /F /PID <Wurzel>`) und den Betreiber
informieren. Der neue Stand bindet den Port 8147 unter Windows exklusiv. Ein zweiter Arbeiter bricht dann beim
Start ab, statt still mitzulaufen. Die alte Wurzel tat das nicht. Danach zeigt `curl.exe -s http://127.0.0.1:8147/`
ein `letzter_lauf` nach dem Neustart. Mit allen
Schaltern aus ist `letztes_ergebnis` dasselbe Ergebnis des Auftragsbuchs wie vorher, nicht `fehler: …`. Im Log des
Arbeiters (`logs\marketing\marketing_auftrag_arbeiter.log` und `.err.log`) keine Zeile „API-Fehler 404“ und keine
„API-Fehler 401“. Eine `401` heißt: `MARKETING_BILD_KEY` des Arbeiters passt nicht zur API. Das betrifft auch das
Auftragsbuch und ist ein eigener Befund für den Betreiber.

**Rückweg:** Mit dem Rückweg von Abschnitt 1 a) läuft der alte Arbeiter nach demselben Neustart wieder.

## 3. Marke eintragen und den Verteiler einschalten

Eigenes Wort, und dazu das Wort des Betreibers zu Marke, Kanälen, Link und Stichtag (Entwurf, Abschnitt 10). Nur an
`<api-arbeiter>`. An der anderen API bleiben die Schalter aus, denn nur der Arbeiter ruft diese Routen.

**a) Was der Verteiler dann verteilt** (Entscheidung 2): fertige Reels ohne Auftrag, eigene Reel-Aufträge von
Marketing an Marketing und den Anriss freigegebener Newsletter (immer ohne Bild, nur Text mit Link; Festlegung
der Koordination). Es geht nur, was nach `<stichtag>` fertig oder
freigegeben wurde, höchstens `MARKETING_VERTEILER_TAG_JE_MARKE` (Vorgabe 3) Stücke je Marke und Tag. Je Kanal
entsteht ein Versandauftrag, also ein Entwurf auf der Freigabeseite von Sales. Ein Mensch gibt jeden einzeln frei.

**b) Vorher lesen** (liest nur, Mini-PC): welche Kanäle bei Sales verbunden sind und welche Stücke nach dem Stichtag
in Frage kommen.

```
printf '%s\n' "SELECT kanal, verbunden FROM sales.kanal_status ORDER BY kanal;" | <psql>
printf '%s\n' "SELECT 'reel' AS art, count(*) FROM marketing.video_auftraege WHERE mandant = '<marke>' AND status = 'fertig' AND NOT archiviert AND NOT (briefing ? 'auftrag') AND geaendert_am > '<stichtag>'::timestamptz UNION ALL SELECT 'newsletter', count(*) FROM marketing.inhalte WHERE mandant = '<marke>' AND art = 'newsletter' AND status = 'freigegeben' AND entschieden_am > '<stichtag>'::timestamptz;" | <psql>
```

Heißen die Spalten von `sales.kanal_status` anders, die Tabelle erst mit `\d sales.kanal_status` lesen. Zu Beginn ist
die zweite Abfrage meist `0` und `0`, denn der Stichtag liegt beim Einschalten.

**c) Einstellungen setzen.** Die Werte gehören in `<umgebung-arbeiter>`. Den JSON-Wert in **einfache** Anführungszeichen
setzen: systemd (`EnvironmentFile`) lässt den Inhalt dann wörtlich. Doppelte Anführungszeichen im Wert ohne Hülle
entfernt systemd.

**Am PC gelesen (Behebungsrunde), nicht am Rechner geprüft:** Die API am PC holt aus der Repo-`.env` nur die
Schlüssel in `_ENV_KEYS` (`spaces/marketing/api/server.py`, `_load_env_fallback`). Das sind `MARKETING_API_KEY`,
`MARKETING_PROPOSAL_API_KEY`, `MARKETING_N8N_API_KEY`, `MARKETING_UNSUB_SECRET`, `MARKETING_PULT_KEY` und
`MARKETING_AGENT_KEY`. `MARKETING_VERTEILER*`, `MARKETING_KALENDER` und `MARKETING_BESTELLEN` sind **nicht** dabei.
Das Startskript (`claw/scripts/marketing-dienste-starten.ps1`) setzt für `marketing_api` keine Werte (`Env = @{}`).
Am PC liest die API diese Schalter also nur aus der Umgebung ihres Prozesses, eine Zeile in der `.env` allein wirkt
dort nicht. Für die Schlüssel, die der Lader holt, schneidet er den Wert mit `.strip().strip('"').strip("'")` zu: Er
entfernt außen Leerzeichen, dann doppelte, dann einfache Anführungszeichen. Ein Wert in einfachen Anführungszeichen
käme dort also ohne Hülle an. Wo die Werte am PC hingehören, entscheidet die Anleitung des PC-Betriebs. Gibt es dort
keinen Weg, gilt am PC `MARKETING_VERTEILER=aus`. Das ist fail-closed, der Verteiler tut dann nichts.

```
MARKETING_VERTEILER_MARKEN='{"<marke>": {"kanaele": ["bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "devto_post", "linkedin_post", "youtube_post"], "link": "<link>", "schlagworte": [], "bild": "", "newsletter_vorlage": ""}}'
MARKETING_VERTEILER_AB=<stichtag>
MARKETING_VERTEILER_TAG_JE_MARKE=3
MARKETING_VERTEILER=an
```

Die Liste `kanaele` hält nur die Kanäle, die in b) verbunden sind. `bild` bleibt leer bis Abschnitt 5,
`newsletter_vorlage` leer bis Abschnitt 4. Auf der VM die Zeilen so setzen (mit `sudo`, wenn die Datei dem Dienst
gehört), je Name zuerst die alte Zeile löschen:

```
sed -i -e '/^MARKETING_VERTEILER_MARKEN=/d' -e '/^MARKETING_VERTEILER_AB=/d' -e '/^MARKETING_VERTEILER_TAG_JE_MARKE=/d' -e '/^MARKETING_VERTEILER=/d' <marketing-umgebung-vm>
```

Danach die vier Zeilen oben mit einem Editor anhängen. Am PC dasselbe nach der Anleitung des PC-Betriebs.

**d) Wert prüfen, bevor die API ihn liest** (liest nur). Am PC im `<marketing-checkout-pc>`; den Wert zwischen den
einfachen Anführungszeichen über stdin geben:

```
<python> -c "import sys; from spaces.marketing.claw import kanaele; m = kanaele.marken_lesen(sys.stdin.read()); print({k: (v.kanaele, v.link, v.bild, v.newsletter_vorlage) for k, v in m.items()})"
```

Erwartung: genau `<marke>`, mit allen gewünschten Kanälen und dem Link. Eine leere Ausgabe `{}` oder ein fehlender
Kanal heißt: unlesbares JSON, unbekannter Kanal oder ein Link ohne `https://`. Der Verteiler täte dann für diese
Marke nichts.

**Was der Dienst wirklich liest:** ungeprüft, beim Ausrollen am Verhalten prüfen. Es gibt keine Statusroute, die
nur zählt und keine Werte zeigt. `GET /stuecke` und `GET /kalender/faellig` geben Inhalte aus. Am Verhalten heißt:
Nach 3 e) zeigt das Log des Arbeiters beim ersten fertigen Stück eine Zeile „Abgegeben: …“ für die eingetragenen
Kanäle. Bleibt es trotz eines fertigen Stücks nach dem Stichtag bei leeren Runden, hat der Dienst den Wert nicht
(siehe den Absatz zum PC in 3 c).

**e) API neu starten**, wie in Abschnitt 1 (VM: `sudo systemctl restart marketing-api`; PC: wie 1 a) Punkt 2). Den
Arbeiter nicht neu starten: Er braucht keine neue Einstellung.

**Prüfen** (liest nur): Bis zum ersten fertigen Stück nach dem Stichtag geschieht nichts. Im Log des Arbeiters steht
je Kanal eine Zeile „Abgegeben: art=… kennung=… kanal=…“ (oder „Abgabe ohne Auftrag (…)“), nie ein Text. Auf dem
Mini-PC:

```
printf '%s\n' "SELECT kanal, status, left(quelle, 60) AS quelle, created_at FROM marketing.versandauftraege WHERE quelle LIKE 'verteiler:%' ORDER BY created_at DESC LIMIT 20;" | <psql>
```

**Einen Tag beobachten** (Entwurf, Abschnitt 9, Schritt 3): die Freigabeseite von Sales und die Absagen
(`GET /api/versandauftraege?status=abgelehnt`). Eigene Reel-Aufträge werden `fertig`, sobald Sales jeden ihrer
Versandaufträge angenommen oder abgelehnt hat (`POST aufraeumen` in jedem Takt).

**Rückweg:** `MARKETING_VERTEILER` löschen oder auf `aus` und die API neu starten. Schon angelegte Versandaufträge
bleiben als Entwürfe bei Sales; dort ablehnen, wer sie nicht will.

## 4. Kalender einschalten

Eigenes Wort. Erst nach dem beobachteten Tag aus Abschnitt 3. Nur an `<api-arbeiter>`.

**Was dann geschieht:** Fällig ist ein bestätigter Eintrag von heute oder den zwei Tagen davor, mit laufender oder
geplanter Kampagne einer eingetragenen Marke. Was mit ihm geschieht, hängt an seiner Art:

- `post` (Marke ohne `bild`): wird ein Textbeitrag. Den verteilt der Verteiler. Das braucht beide Schalter.
- `newsletter`: wird ein Entwurf aus `newsletter_vorlage` der Marke, mit einer Chat-Runde des Pult-Chats
  (Budget `marketing-chat`).
  - Ist die Runde fertig und hat niemand eingegriffen, prüft `kalender/einreichen` die Schönheit und reicht ein
    (Einreicher `kalender`, Entscheidung 5).
  - Ein harter Befund lässt ihn als Entwurf stehen, mit dem Vermerk „Schoenheitspruefung nicht bestanden, bitte von
    Hand einreichen.“ am Eintrag.
  - **Freigeben bleibt beim Menschen** im Pult. Erst danach macht der Verteiler den Anriss. Das Senden der Mail
    startet und bestätigt ein Mensch bei Sales.
  - Ohne `newsletter_vorlage` (oder wenn es die Vorlage nicht freigegeben gibt) steht am Eintrag „Keine
    Newsletter-Vorlage fuer die Marke eingerichtet.“, und er bleibt `geplant`.
- `video`: ohne `MARKETING_BESTELLEN=an` nur der Vermerk „Wartet auf den Kosten-Schalter (MARKETING_BESTELLEN).“
  (Abschnitt 6).
- `podcast`, `aktion`, `sales`, `sonstiges`: Vermerk „Wird nicht automatisch ausgefuehrt.“, der Eintrag bleibt
  `geplant`. Danach gilt er nicht mehr als fällig.

Je Takt höchstens ein Eintrag, jeder Eintrag höchstens einmal am Tag versucht. Es gibt eine Tagesgrenze je Marke:
heute erledigte Einträge, auch die von Menschen.

**a) Vorher lesen** (liest nur): welche Einträge der Marke ab dem Einschalten fällig würden.

```
printf '%s\n' "SELECT p.datum, p.art, p.status, p.inhalt IS NOT NULL AS mit_inhalt, k.status AS kampagne FROM marketing.kampagnen_plan p JOIN marketing.kampagnen k ON k.id = p.kampagne WHERE p.mandant = '<marke>' AND p.status IN ('geplant', 'verschoben') AND p.datum BETWEEN (now() AT TIME ZONE 'Europe/Berlin')::date - 2 AND (now() AT TIME ZONE 'Europe/Berlin')::date + 7 ORDER BY p.datum;" | <psql>
```

Die Liste geht an den Betreiber. Was nicht automatisch hergestellt werden soll, verschiebt er vorher oder setzt es
auf `vorschlag`.

**b) Setzen:** in `<umgebung-arbeiter>` `MARKETING_KALENDER=an` (alte Zeile vorher löschen wie in 3 c). Wahlweise
in `MARKETING_VERTEILER_MARKEN` bei der Marke `"newsletter_vorlage": "<name der vorlage>"`: eine freigegebene Vorlage
aus `marketing.newsletter_vorlagen`, die der Marke gehört oder für alle ist (dieselbe Prüfung wie „Aus Vorlage“ im
Pult). Dann den Wert wie in 3 d) prüfen und die API neu starten
wie in 3 e).

**Prüfen** (liest nur): Im Log des Arbeiters Zeilen „Kalender ausgefuehrt: …“ bzw. „Kalender vermerkt (…)“ mit Art
und Kennung, nie Titel oder Notiz. Auf dem Mini-PC:

```
printf '%s\n' "SELECT datum, art, status, inhalt IS NOT NULL AS mit_inhalt, right(notiz, 80) AS notiz_ende FROM marketing.kampagnen_plan WHERE mandant = '<marke>' AND geaendert_am > now() - interval '1 day' ORDER BY geaendert_am DESC;" | <psql>
```

**Rückweg:** `MARKETING_KALENDER` löschen oder auf `aus`, API neu starten. Erledigte Einträge, angelegte Entwürfe
und Vermerke bleiben. Ein schon eingereichter Newsletter bleibt eingereicht; ein Mensch kann ihn im Pult
zurückziehen. Danach reicht der Kalender ihn nie wieder ein.

## 5. Migration 122 und `bild` für die Marke

Je Schritt ein eigenes Wort. Erst danach darf `bild` der Marke `1:1` oder `4:5` sein.

**Voraussetzung zusätzlich zu 122:** Die Sales-Seite muss das Namensmuster der Bilder von Bildbeiträgen kennen
(`nl-<8 hex>-bild.jpg`, `nl-<8 hex>-bild-frei.png`) und die Datei in ihrem Ordner der erzeugten Medien sehen. Heute
ist das nicht der Fall: Sales sagt Bildbeiträge ab. Solange das so ist, `bild` der Marke leer lassen; 122 einspielen
schadet nicht, bringt aber nichts hinaus. Ohne 122 meldet
`kalender/{id}/bild` „nicht eingerichtet“, und ein Eintrag `post` einer Marke mit Bild bleibt mit dem Vermerk
„Bildbeitrag noch nicht eingerichtet (Migration 122).“ stehen.

**a) Stand lesen** (liest nur, Mini-PC):

```
printf '%s\n' "SELECT to_regprocedure('marketing.video_figuren_personen()') IS NOT NULL AS mit_121, to_regprocedure('marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)') IS NULL AS ohne_122, to_regprocedure('marketing._pult_bild_einsetzen_vor080(uuid, jsonb, text)') IS NOT NULL AS mit_080;" | <psql>
```

Erwartung: dreimal `t`. 122 kommt nach 121. Fehlt 121: erst dessen Liste (`2026-12-24-avatar-lippen-ausrollen.md`).
`mit_080` `f` heißt: 080 fehlt, dann anhalten. 122 setzt die Hülle aus 080 voraus.

**b) Dateien auf den Mini-PC.** Am PC in einem Checkout von vibemind-os auf `<commit>`:

```
git archive --format=tar <commit> spaces/marketing/db/122_bildbeitrag.sql spaces/marketing/db/verify_122.sql spaces/marketing/db/rueckweg/122_bildbeitrag_zurueck.sql | ssh <mini-pc> 'mkdir -p ~/marketing-122 && tar -x -C ~/marketing-122'
```

Die Befehle auf dem Mini-PC unten laufen in `~/marketing-122`.

**c) Probe mit `ROLLBACK`** (nur die Koordination). 122 und `verify_122` laufen in **einer** Transaktion auf der
echten Datenbank, die immer zurückgerollt wird (dasselbe wie `spaces/marketing/scripts/migration_probe.py`):

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/122_bildbeitrag.sql; \
  grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_122.sql; \
  printf 'ROLLBACK;\n' ) | <psql>
```

Prüfen: kein `ERROR`, keine Zeile `PROBE: …`, letzte Zeile `ROLLBACK`. Danach „Stand lesen“ noch einmal: dasselbe
wie vorher. `verify_122` legt in der Probe eine eigene Probe-Marke `probe_122` an. Mit dem `ROLLBACK` ist sie weg.

**d) Einspielen:**

```
<psql> < spaces/marketing/db/122_bildbeitrag.sql
<psql> < spaces/marketing/db/verify_122.sql
```

Erfolg: letzte Zeile von 122 `COMMIT`. `verify_122` endet ohne `ERROR` mit `ROLLBACK`. „Stand lesen“ zeigt
`ohne_122` `f`. 122 ist wiederholbar (benennt die Hülle aus 080 nur beim ersten Mal um).

**e) `bild` setzen:** in `MARKETING_VERTEILER_MARKEN` bei der Marke `"bild": "1:1"` oder `"4:5"`, Wert prüfen wie in
3 d), API neu starten wie in 3 e). Ab dann wird aus einem Eintrag `post` ein Bildbeitrag: ein Inhalt `art = 'post'`
und ein Bildauftrag für den Bild-Arbeiter. Danach verteilt der Verteiler Bild und Text. Das Bild geht nur mit, wenn
`marketing.medien_mandant` es der Marke zuordnet oder es gemeinsam ist.

**Rückweg** (eigenes Wort):

- erst `bild` wieder leer, API neu starten;
- dann `<psql> < spaces/marketing/db/rueckweg/122_bildbeitrag_zurueck.sql`. Die Hülle aus 122 und
  `verteiler_bildbeitrag_anlegen` fallen weg, die Hülle aus 080 heißt wieder `pult_bild_einsetzen`.
  - Noch wartende oder laufende Bildaufträge von Bildbeiträgen werden `verworfen`.
  - Angelegte Bildbeiträge bleiben. Sie zu löschen ist ein eigenes Wort.
- danach den Nachweis für 080 in einer Transaktion mit `ROLLBACK`; er läuft nur so (Kopf der Datei). Die Datei ist
  im Archiv aus b) nicht enthalten, also vorher mit `git archive` dazuholen:
  `( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_080.sql; printf 'ROLLBACK;\n' ) | <psql>`.
  Erwartung: die Zeile `verify_080 ok`, kein `ERROR`, letzte Zeile `ROLLBACK`.

## 6. Kalender-Videos (nur mit dem Kosten-Schalter)

Eigenes Wort des Betreibers für `MARKETING_BESTELLEN=an` (Entscheidung 3; besteht schon, wirkt auch auf andere
bezahlte Wege der Marketing-API, siehe `api/kostenschalter.py`). Einen Weg am Schalter vorbei gibt es nicht. Mit dem
Schalter legt `kalender/{id}/video` einen eigenen Reel-Auftrag im Auftragsbuch an (`marketing` an `marketing`,
`eingabe.plan` = Eintrag). Es gelten die Tagesgrenzen des Auftragsbuchs. Der Auftrags-Arbeiter macht das Reel,
danach verteilt der Verteiler es. Nie entsteht dabei ein Werkbank-Auftrag.

**Setzen:** in `<umgebung-arbeiter>` `MARKETING_BESTELLEN=an`, API neu starten.

**Prüfen** (liest nur):

```
printf '%s\n' "SELECT a.id, a.stand, a.art, a.mandant, a.geaendert FROM auftrag.auftraege a WHERE a.eingabe ? 'plan' ORDER BY a.geaendert DESC LIMIT 10;" | <psql>
```

**Rückweg:** `MARKETING_BESTELLEN` löschen oder auf `aus`, API neu starten. Schon angelegte Reel-Aufträge laufen
im Auftragsbuch zu Ende.

## 7. Ganz zurück

Je Schritt eigenes Wort: erst die Schalter aus (Abschnitte 3 bis 6, Rückwege), dann den Arbeiter und beide APIs auf
`<vorher>` (Abschnitte 1 und 2, Rückwege), zuletzt, wenn eingespielt, 122 zurück (Abschnitt 5). Versandaufträge,
Inhalte, Vermerke und erledigte Einträge bleiben stehen.

## 8. Ungeprüft am echten Rechner

- Keine Route lief gegen die echte Datenbank. Die SQL-Wege sind gegen einen Wegwerf-Postgres mit nachgebautem
  Unterbau geprüft (`tests/test_migration_122.py`, `tests/test_verteiler_live.py`), nicht gegen den Stand des Mini-PC.
- Wie Sales die Entwürfe je Kanal anzeigt und ob jeder Kanal die Längen aus `claw/kanaele.py` annimmt.
- Die Chat-Runde des Kalenders mit dem echten Chat-Arbeiter und Modell, und ob ihr Ergebnis die Schönheitsprüfung
  besteht.
- Der Wert `MARKETING_VERTEILER_MARKEN` in der echten Umgebungsdatei (Anführungszeichen, siehe 3 c), und ob der
  Dienst am PC ihn überhaupt bekommt (3 c, 3 d).
- **Offen (Behebungsrunde):** Zwei gleichzeitige Abgaben desselben Stücks auf denselben Kanal können zwei
  Versandaufträge anlegen. Die Sperre der Marke müsste als eigene Anweisung vor der Abgabe in derselben Transaktion
  stehen. Der DB-Helfer (`sync/_db.query_via_docker`) führt aber nur eine Anweisung im Autocommit aus. Belegt ist das
  durch `test_live_zwei_gleichzeitige_abgaben_ein_auftrag` (strikt erwarteter Fehlschlag). Heute schützen davor der
  eine Arbeiter mit exklusivem Port (Abschnitt 2) und der Takt, der ein Stück nach dem anderen abgibt.
- Die Spaltennamen von `sales.kanal_status` in 3 b).

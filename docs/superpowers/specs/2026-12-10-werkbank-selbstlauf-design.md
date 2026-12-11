# Video-Werkbank im Selbstlauf – Entwurf

Stand 10.12.2026. Entschieden mit Felix (Betreiber) in der Sitzung „Werkbank-Umbau“. Was hier als **Entscheid**
steht, hat Felix gewählt. Was als **Vorschlag** steht, ist die Entscheidung des Verfassers. Felix kann sie beim Lesen
ändern.

## 1. Worum es geht und warum

Felix will Videokonzepte aus Rowboat „einmal machen, dann iterativ verbessern“. Heute hält ein Konzept an vier
Stellen an, bevor überhaupt ein Video da ist:

1. Der Klick „Ja, übergeben“ in Sales.
2. „Passt“ für die Gliederung.
3. „Passt“ für jeden Szenentext.
4. „Passt“ für jeden Clip.

Dazu kommen zwei Hürden für fertige Videos: Der Kosten-Schalter `MARKETING_BESTELLEN` ist nirgends eingeschaltet,
und ein fertiges Video endet in Sales nur mit einem Download-Link.

Das Ziel:
- Aus einem Konzept entsteht ohne Klick ein Rohvideo.
- Felix verbessert es mit Wünschen in der Marketing-Werkbank.
- Er schließt es dort mit „Fertig, an Sales“ ab.
- In Sales bleibt nur der Versand: „Senden“ je Kanal-Entwurf. Sonst hat Sales mit der Werkbank nichts mehr zu tun.

**Erfolg heißt:** Ein Konzept aus Rowboat ergibt ohne einen einzigen Klick ein ansehbares Rohvideo in der
Marketing-Werkbank. Wünsche und „Verbessern“ ergeben eine neue Fassung, ebenfalls ohne Zwischenklick. Nach
„Fertig, an Sales“ liegen in Sales Kanal-Entwürfe, die nur noch auf „Senden“ warten.

## 2. Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**
- **Übergabe ohne Klick (Entscheid).** Die Sales-Annahme legt den Auftrag sofort an.
- **Selbstlauf bis zum Rohvideo (Entscheid B).** Gliederung, Szenentexte und Clips gelten automatisch als „passt“.
  Claude-Aufrufe laufen übers Abo, gerendert wird am PC.
- **Verbessern mit Wünschen (Entscheid A).**
  - Wünsche je Szene werden sofort gespeichert und überleben das Neuladen.
  - „Verbessern“ wendet alle gespeicherten Wünsche an, und die neue Fassung läuft wieder ohne Klick durch.
  - Die Wahl „Passt / Nochmal / Offen“ fällt weg.
- **„Ganz neu ab Gliederung“ (Entscheid A nach der Prüfrunde).** Für große Änderungen gibt es einen Knopf mit
  Wunschfeld. Aus dem Wunsch entsteht eine neue Gliederung, und alle Szenen werden neu geschrieben und gerendert.
  Das kostet eine ganze Runde Abo und Rendern.
- **„Fertig, an Sales“ in Marketing (Entscheid A).** Der Klick legt in Sales Kanal-Entwürfe an (Entscheid A,
  mitbauen). Der Schritt „Freigeben“ im Sales-Eingang „Videos“ fällt weg.
- **Higgsfield diese Runde gar nicht (Entscheid A nach der Prüfrunde).** Das ersetzt den zuerst gewählten eigenen
  Schalter: Es gibt keinen Higgsfield-Weg und keinen Schalter, Übergänge sind immer Schnitt oder Blende. Higgsfield
  kommt später mit einer Freigabe je Clip in Marketing.
- **Die Werkbank hängt nicht mehr an `MARKETING_BESTELLEN`.** Reels, Podcast und der Telegram-Agent bleiben daran.
  Die Werkbank kostet damit kein Geld mehr.
- **Offene Übergaben werden einmalig nachgeholt (Entscheid A),** zum Beispiel der Vorgang `826f7730`.
- **Rowboats Link zeigt auf die Marketing-Werkbank.** Die App öffnet ihn im Marketing-Reiter.

**Nicht-Ziele (diese Runde)**
- Higgsfield in jeder Form: Freigabe, Schalter, Bestellung. Der PC-Dienst `workers/werkbank_hf.py` bekommt nichts
  mehr zu tun, weil kein Clip mehr freigegeben werden kann.
- Rowboat postet keine Vorschläge mehr zur Abstimmung. Der Bote kann laufen, bekommt im Selbstlauf aber nichts
  Wartendes mehr.
- Kanalgerechte Texte je Kanal gehen über das hinaus, was der Reels-Teilen-Weg heute macht.

**Anti-Ziele (wäre ein Fehlschlag, selbst wenn es technisch läuft)**
- Die Werkbank kostet echtes Geld.
- Etwas wird ohne Felix' „Senden“ veröffentlicht.
- Ein Wunsch geht beim Neuladen verloren.
- Ein Rohvideo landet von selbst in Sales, bevor Felix „Fertig“ sagt.
- Ein hängender Arbeiter ruft Claude in Schleife. Die neue Obergrenze je Fassung (5.2) muss greifen.
- Ein Konzept wird doppelt gebaut, ohne dass Felix es merkt.

## 3. Rahmen

- Nur das Claude-Abo, kein API-Budget. Heute gibt es nur eine Zählung je Werk, die nichts begrenzt, und die
  Budget-Pause des Arbeiters, wenn die Shim :8154 ihr Tagesbudget meldet. Neu kommt eine Obergrenze je Fassung
  dazu (5.2).
- **Grenzen, die bleiben oder neu kommen.** Sie ersetzen das frühere Ja:
  - höchstens 2 Videos je Laden und Tag (Auftragsbuch)
  - höchstens 5 offene Übergaben
  - kein zweiter Auftrag aus demselben Konzept, solange der erste nicht beendet ist (neu, 5.1)
  - der Notschalter: den Rowboat-Schlüssel in Sales widerrufen
- **Was mit dem Ja wegfällt** (dem Betreiber offen gesagt und von ihm gewählt). Nach Spec
  `2026-11-13-konzept-flaeche-rowboat-design.md` §14 kann der Rowboat-Agent seinen Dienstschlüssel lesen und Sales
  direkt rufen. Ohne das Ja in Sales kann er also selbst Aufträge auslösen. Abgesichert ist das nur durch die Grenzen
  oben.
- **Repos:**
  - Marketing und Rowboat-Dienst liegen in vibemind-os (Zweig `cc/werkbank-selbstlauf` ab `origin/master`).
  - Sales liegt im Repo sales-claw (Zweig `cc/werkbank-selbstlauf` ab `origin/feat/stufe-1-fundament`). Der
    Betriebs-Checkout steht 147 Commits dahinter, also immer von origin ausgehen.
  - Die App liegt in VibeMind-VoiceDialog (`main`).
- **Nicht anfassen:** `spaces/marketing/api/video.py` und `api/server.py`. Dort arbeitet `cc-messbarkeit`. Die
  Nummer der Migration vor dem Anlegen mit dem WORKBOARD abgleichen (neueste heute 110).
- **Migrationen** nach dem Muster `NNN_name.sql` mit RUNBOOK-Kopf und `verify_NNN.sql`. Erst als Probe mit ROLLBACK
  auf der echten DB (`scripts.migration_probe`), einspielen nur auf eigenes Ja.
- **Tests** nur gegen Fake-DB oder Wegwerf-Postgres:
  - Marketing: `tests/hilfen/wegwerf_pg.py`, Env `MARKETING_TEST_PG_BIN`.
  - Sales: ein lokales Wegwerf-Postgres wie in der CI (`pgvector:pg16` oder initdb). Nie `SALES_DB_URL` des Betriebs.

## 4. Bauwege (erwogen und gewählt)

**Übergabe ohne Klick.** Gewählt ist Weg 1.

| Weg | Was | Abwägung |
|---|---|---|
| **1 (gewählt)** | Die Sales-Annahme ruft gleich nach `video_uebergabe.anlegen` dasselbe `bestaetigen` auf, mit `von="rowboat"`. | Dieselben Prüfungen, dieselbe Tagesgrenze, eine Stelle. Die Tabelle `video_uebergabe` bleibt als Protokoll. |
| 2 | Rowboat ruft die Marketing-API direkt. | Braucht einen neuen Schlüssel und Schreibrechte von Marketing auf das Auftragsbuch in Sales. Mehr Umbau ohne Gewinn. |

**Selbstlauf.** Gewählt ist Weg A.

| Weg | Was | Abwägung |
|---|---|---|
| **A (gewählt)** | Der Werkbank-Arbeiter entscheidet selbst. Nach jedem abgelegten Vorschlag ruft er eine neue Arbeiter-Route, die `video_entscheiden(kennung, 'passt', 'selbst')` ausführt. | Kleine Migration (Weg `selbst` erlauben). Ein Absturz dazwischen wird im nächsten Takt nachgeholt. |
| B | Die Datenbank sagt beim Anlegen eines Vorschlags selbst „passt“. | Greift in mehrere bestehende Funktionen und deren Sperrfolgen ein. Höheres Risiko. |

## 5. Der Entwurf im Einzelnen

### 5.1 Übergabe ohne Klick (sales-claw, Rowboat-Dienst)

**Sales-Annahme** (`ui_auftraege_api.py`, `video_uebergabe.py`):
- Nach `anlegen` folgt sofort `bestaetigen(kennung, "rowboat")`. `anlegen` muss dafür intern die volle id
  liefern, heute liefert es nur 8 Hex.
- **Antwort bei Erfolg:** 200 `{status: "angelegt", auftrag: <8 Hex>, link: <URL der Werkbank-Seite dieses
  Auftrags in Marketing>}`.
- **Ablehnung** durch das Auftragsbuch (Tagesgrenze, Firma, Prüfer): Die Übergabe wird `verworfen`, der Satz
  steht in `fehler`. Rowboat bekommt `{fehler: Satz}` mit 409 bzw. 429 bei der Tagesgrenze. Vorschlag: Eine
  abgelehnte Übergabe bleibt nicht offen, sonst hinge sie ohne Sales-Seite für immer. Ein neuer Versuch ist möglich.
- **Doppelschutz (Vorschlag).** Heute zählt er nur `offen` und `wird_uebergeben`. Mit sofortiger Bestätigung ist
  das wirkungslos. Neu gilt: Gibt es aus demselben Konzept-Hash (`konzept_sha`) schon einen Auftrag, der noch nicht
  beendet ist (nicht `fertig`, `abgebrochen`, `fehler` oder `abgelaufen`), wird kein neuer angelegt. Rowboat bekommt
  dann 409 mit dem Satz „Dieses Konzept läuft schon als Auftrag <8 Hex>“ und dem Link dorthin. Nach dem Ende eines
  Auftrags darf dasselbe Konzept wieder kommen.
- **Störung** (Rechte, Netz): Die Übergabe bleibt `offen`. Rowboat bekommt 503 mit dem bisherigen Satz. Die
  Nachholung (5.6) heilt das.
- **Link:** eine neue Env in Sales für die Anzeige-URL der Marketing-Werkbank. Den Namen wählt der Bauende.
  Ohne die Env kommt kein Link mit, nur der Satz.

**Rowboat-Dienst** (`spaces/rowboat/deploy/headless/auftraege/server.py`):
- `antwort_deuten` versteht `status: "angelegt"`. Übergangsweise nimmt es auch weiter `"vorbereitet"`, damit
  die Reihenfolge beim Ausrollen egal ist.
- Der Satz an den Agenten lautet sinngemäß: „Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und
  verbessern in Marketing.“
- Die Herkunftsprüfung des Links (heute gegen `SALES_UI_ANZEIGE_URL`) prüft künftig gegen die Anzeige-URL von
  Marketing.
- Die Anweisung der Rowboat-Fähigkeit („nie selbst bestätigen …“) passt der Bauende an. Es gibt nichts mehr zu
  bestätigen.

### 5.2 Selbstlauf bis zum Rohvideo (Marketing: Arbeiter, API, Migration)

**Migration** (neue Nummer):
- `video_entscheiden` nimmt `p_weg = 'selbst'` an. Der Vorschlag geht dann auf `angenommen`, gleich wie bei
  `rowboat`.
- Die übrige Logik bleibt unverändert.

**API:** eine neue Arbeiter-Route (X-Bild-Key) unter `/api/werkbank/arbeiter/`, die einen Vorschlag mit „passt“
und Weg `selbst` entscheidet. Sie prüft wie alle Routen `an='marketing'` und `art='video'`.

**Arbeiter** (`workers/werkbank_arbeiter.py`):
- Nach dem Ablegen von Gliederung, Szenentext und Clip entscheidet er den Vorschlag sofort selbst.
- Zu Beginn jedes Takts entscheidet er alle noch wartenden Vorschläge seiner Werke, als Nachholung nach einem
  Absturz.
- Die mechanische Prüfung jeder Szene gegen ihre Quellen (`_bewerten`) bleibt das Qualitätstor.

**Obergrenze je Fassung (Vorschlag):**
- Je Werk und Fassung macht der Arbeiter höchstens eine feste Zahl Claude-Aufrufe. Die Zahl liegt beim Bauenden,
  Richtwert: Szenenzahl geteilt durch die Blockgröße, mal drei, plus zwei.
- Ist die Grenze erreicht, hält das Werk an und meldet einen Hinweis an den Betreiber, wie bei der Budget-Pause.
  Weiter geht es erst nach „Verbessern“ oder „Ganz neu“.
- Der Bauende prüft außerdem, ob das Tagesbudget der Shim :8154 für ein ganzes Rohvideo reicht, und nennt die Zahl
  im Plan.

**Higgsfield fest aus:**
- Der Arbeiter macht aus jedem Übergang `higgsfield` eine `blende`, bevor er Gliederung oder Text ablegt.
- Er schlägt keine Higgsfield-Clips vor. Die Env `WERKBANK_HF_UEBERGAENGE` (`hf_stellen`) wird nicht mehr
  beachtet. So bleibt kein Rohvideo an `hf_blockiert` hängen.

**Werke, die beim Ausrollen schon laufen (Vorschlag):**
- Sie laufen ab dann ebenfalls selbst. Das ist Felix' Wunsch für alle Videos.
- Beim Ausrollen stellt ein einmaliger Schritt ihre `higgsfield`-Übergänge auf `blende` um. Clips im Stand
  `vorgeschlagen` werden verworfen. Er zeigt zuerst die Liste und läuft erst auf Ja.

### 5.3 Rohvideo bleibt in Marketing (Migration)

- Heute setzt `video_fertig_setzen` den Auftrag von `werkbank` auf `erzeugt`, und Sales übernimmt ihn sofort.
- Künftig bleibt der Auftrag nach dem Zusammenfügen auf `werkbank` und das Video gilt als Rohvideo der Fassung N.
- Eine neue Funktion, zum Beispiel `video_an_sales(p_auftrag, p_fassung)`, setzt `werkbank → erzeugt`. Das geht
  nur, wenn das Video aktuell ist, also nicht veraltet und die Fassung gleich der gesehenen.
- Wird danach in Marketing noch etwas verbessert, gilt der bestehende Weg: Die Szene wird geöffnet, der Auftrag
  geht zurück auf `werkbank`, und Sales räumt seine Entwürfe als „überholt“ ab (siehe 5.5).

### 5.4 Prüfseite in Marketing (`api/oberflaeche/werkbank_pruefen.py`, `werkbank_abgabe.py`, `werkbank.py`, `daten.py`)

Was wegfällt und was bleibt:
- Die Radios Passt/Nochmal/Offen fallen weg.
- Je Szene gibt es ein Wunschfeld. Dazu kommt das bestehende eigene Textfeld der Szene (Migration 106).

**Wünsche speichern:**
- Heute hängt ein Wunsch an einem wartenden Vorschlag. Im Selbstlauf gibt es keine wartenden Vorschläge.
- Deshalb braucht es einen gespeicherten Wunsch-Entwurf je Szene (Migration, neue Spalte). Er löst nichts aus.
- „Wünsche speichern“ schreibt ihn sofort, auch ohne Schalter. Nach dem Neuladen steht er wieder im Feld.

**Verbessern:**
- Ein Knopf wendet alle gespeicherten Wunsch-Entwürfe an. Danach schreibt Claude die Szene mit dem Wunsch neu und
  rendert sie, in jedem Stand der Szene, auch wenn sie schon fertig ist.
- Die bestehenden Wege greifen dafür nicht überall. `video_szene_wunsch` wirkt nur in `geplant`, und
  `video_szene_oeffnen` setzt keinen Wunsch. Die Migration bekommt deshalb eine Funktion, die eine Szene in jedem
  Stand mit Wunsch auf Neuschreiben setzt und den Wunsch in die Historie übernimmt. Ihre Sperrfolge folgt den
  Nachbarn.
- Danach leert der Knopf die Entwürfe. Der Selbstlauf baut die neue Fassung.

**Ganz neu ab Gliederung:**
- Ein eigener Knopf mit Wunschfeld und einer Rückfrage („Alle Szenen werden neu geschrieben und gerendert“).
- Die Migration bekommt eine Funktion, die die Gliederung mit dem Wunsch auf `geplant` zurücksetzt. Heute gibt es
  dafür keinen Weg: `video_gliederung_wunsch` wirkt nur in `geplant`.
- Die Funktion legt die bisherigen Szenen still: verwerfen, Clips nicht mehr verwenden. Das Video gilt dann als
  veraltet, und der Auftrag geht wie beim Öffnen einer Szene zurück auf `werkbank`.
- `video_entscheiden` legt nach der neuen Gliederung neue Szenen an, denn bisher nur, „wenn noch keine da sind“.
  Wie die alten Szenen stillgelegt werden (löschen oder als abgelöst markieren), entscheidet der Bauende. Die
  Wunsch-Historie bleibt erhalten.
- Die erste Gliederung „eins zu eins aus dem Konzept“ greift dann nicht mehr. Die neue Gliederung schreibt Claude
  mit dem Wunsch.

**Nach dem Senden (Vorschlag):** Sobald in Sales ein Entwurf dieses Auftrags gesendet ist, zeigt die Seite
„Schon gesendet“. Dann sind „Verbessern“, „Ganz neu“ und „Fertig“ gesperrt. Eine neue Fassung wäre ein neuer
Auftrag. Solange nichts gesendet ist, geht Verbessern weiter, und Sales verwirft seine ungesendeten Entwürfe als
überholt.

**Fertig, an Sales:**
- Der Knopf ist nur sichtbar, wenn ein aktuelles Rohvideo da ist. Er ruft `video_an_sales`.
- Danach zeigt die Seite „An Sales übergeben – wartet dort auf Senden“.

**Kosten-Schalter:** Die Werkbank-Seite fragt `MARKETING_BESTELLEN` nicht mehr. Das gilt für Verbessern, Nochmal
versuchen und Neu bauen.

**Übergaben-Abschnitt:**
- `uebergaben_abschnitt` und die Menüzahl der Übergaben fallen weg. Es gibt keine wartenden Übergaben mehr.
- Die SQL-Funktion `video_uebergaben_fuer_marketing` bleibt bestehen. Der Marketing-Chat liest sie weiterhin
  (`api/chat_lesen.py`, `_uebergaben`) und bekommt dann eben eine leere Liste. Den Chat fasst dieser Umbau nicht an.

### 5.5 Sales: vom fertigen Video zu Kanal-Entwürfen (sales-claw)

**Auftrag-Bote** (`auftrag_bote.py`):
- Ein Video-Auftrag in `erzeugt` wird wie ein Reel behandelt. Je Ziel-Kanal entsteht ein Entwurf über
  denselben Teilen-Weg (`reel_teilen.ziele(art="video")`, `drafts.auftrag`). Danach steht der Auftrag auf
  `wartet_freigabe`.
- In `wartet_freigabe` gilt dieselbe Regel wie heute bei Reels. Sind alle Entwürfe erledigt und mindestens einer
  gesendet, ist der Auftrag `fertig`. Sind alle verworfen, ist er `abgebrochen`.
- Ein Kanal, der das Video nicht nimmt (Länge, Größe), steht einmal in `kanal_fehler`.
- **Nimmt kein Kanal das Video (Vorschlag):** Der Reel-Weg setzt dann `fehler`. Das erlaubt Migration 098 für
  Videos nicht. Stattdessen geht der Auftrag zurück auf `werkbank`, mit einem Hinweis auf der Marketing-Seite:
  „Kein Kanal nimmt dieses Video: <Gründe je Kanal>“. Felix kann dann kürzen (Verbessern) oder es lassen. Kein
  neuer Versuch in jedem Takt.
- Geht der Auftrag zurück auf `werkbank`, werden ungesendete Entwürfe als überholt verworfen.
- Der Reel-Weg prüft die Datei heute mit `_eigenes_reel` und `medien.reeldatei`. Beides würde eine
  Werkbank-Datei ablehnen. Für Videos braucht es eine eigene Prüfung der Werkbank-Datei (Vorbild
  `medien.werkbankdatei`).

**Ziel-Kanäle (Vorschlag):** alle verbundenen Kanäle, die Videos nehmen, dazu LinkedIn, wenn eingerichtet.
Unpassende Entwürfe verwirft Felix in Sales. Den Text des Entwurfs bilden Titel und Beschreibung des Videos.

**Was in Sales wegfällt:**
- `ui_werkbank.py` komplett, mit allen `/marketing/werkbank`-Routen und `/aktion/werkbank-*`.
- Der Unterreiter „Video-Übergaben“.
- Die Freigabe-Eingang-Art `marketing_video` mit `video_freigeben`.
- Der Knopf „Lange Videos“ in `ui_reels.py`.
- Die Übergaben im Menüzähler.
- Die zugehörigen Tests.

Die genaue Liste steht im Anhang.

**Was bleibt:**
- Die Annahme `POST /api/auftraege/video`.
- `video_uebergabe.py` als Protokoll.
- Die Medien-Routen, die Entwürfe für die Videodatei brauchen.
- `auftrag_meldung.py`, soweit Meldungen noch Sinn ergeben, zum Beispiel „Rohvideo fertig“ mit Link nach
  Marketing.

### 5.6 Nachholung offener Übergaben

- `video_uebergabe.nachholen()` bestätigt alle `offen`-Zeilen mit demselben `bestaetigen`. Der Auftrag-Bote ruft
  sie in jedem Takt auf. So heilt eine Störung aus 5.1 von selbst.
- Für das Ausrollen gibt es einmalig ein Skript. Es zeigt zuerst die Liste, also nur lesen:
  - Zeilen in `offen`
  - Zeilen in `abgelaufen` der letzten 14 Tage, darunter `826f7730`
- Erst auf Felix' Ja macht das Skript diese Zeilen zu Aufträgen. Die 24-Stunden-Grenze gilt dafür einmalig
  nicht.

### 5.7 App: Link im Marketing-Reiter (VibeMind-VoiceDialog)

- Der Marketing-Eintrag in `electron-app/external-spaces.js` bekommt ein `pathsEnv` mit den Werkbank-Pfaden.
- In der Betriebs-`.env` kommt der passende Wert dazu.
- Das ist eine eigene kleine Änderung mit eigenem Ja.

## 6. Dem Bauenden überlassen

- Namen der neuen Env-Variablen, Route und SQL-Funktion.
- Wie der Arbeiter die Kennungen wartender Vorschläge erfährt, etwa aus dem Werk-JSON oder über eine eigene Route.
- Wie „Verbessern“ die bestehenden Funktionen der Reihe nach ruft und wie Teilfehler gezeigt werden. Vorbild ist
  `_ergebnis` in `werkbank_abgabe.py`.
- Wie die Videodatei aus Marketing an den Kanal-Entwurf kommt. Vorbild ist der Reels-Weg.
- Aufteilen in Aufgaben und die Reihenfolge der Zweige.

## 7. Ausrollen (jede Stufe mit eigenem Ja)

1. Zweige zusammenführen: vibemind-os, sales-claw, App.
2. Migration als Probe mit ROLLBACK, dann einspielen.
3. Marketing-API und Arbeiter am PC und auf dem Mini-PC neu starten, ebenso Sales und den Rowboat-Dienst.
4. Nachholung: erst die Liste zeigen, dann auf Ja ausführen.
5. Laufende Werke von Higgsfield auf Blende umstellen: erst die Liste zeigen, dann auf Ja.
6. `.env` der App setzen, die App neu laden.

## 8. Vom Verfasser entschieden (bitte beim Lesen prüfen)

- Doppelschutz: kein zweiter Auftrag aus demselben Konzept, solange der erste läuft (5.1).
- Eine abgelehnte Übergabe wird `verworfen`, nicht `offen` (5.1).
- Obergrenze an Claude-Aufrufen je Fassung (5.2).
- Laufende Werke laufen ab dem Ausrollen selbst. Ihre Higgsfield-Übergänge werden zu Blenden (5.2).
- Nach dem ersten gesendeten Entwurf ist das Video zu, eine neue Fassung wäre ein neuer Auftrag (5.4).
- Nimmt kein Kanal das Video, geht es mit Hinweis zurück in die Werkbank (5.5).
- Ziel-Kanäle sind alle verbundenen Video-Kanäle und LinkedIn. Unpassende Entwürfe verwirfst du in Sales (5.5).
- Nachholung auch für abgelaufene Übergaben der letzten 14 Tage, mit Liste vorab (5.6).

## Anhang: Fundstellen (aus dem Nachlesen am 10.12.)

**Sales** (origin/feat/stufe-1-fundament):

| Was | Wo |
|---|---|
| Annahme | `ui_auftraege_api.py:89-136` |
| `anlegen` / `bestaetigen` | `video_uebergabe.py:59` und `:160` |
| DDL der Übergaben | `db/video-uebergabe.sql` |
| Routen der Werkbank-Seite | `ui_werkbank.py:1305-1322` |
| Menüzähler | `ui.py:2327-2336` |
| Unterreiter | `ui.py:4121-4134` |
| Knopf „Lange Videos“ | `ui_reels.py:305` |
| Video im Auftrag-Boten | `auftrag_bote.py:330-390` |
| Freigabe-Eingang | `ui_freigabe_eingang.py:46,56,191-227,339-364,412` |
| Reels-Weg (Vorbild) | `auftrag_bote.py` `_erzeugt` / `_wartet` und `reel_teilen.ziele` |

**Marketing:**

| Was | Wo |
|---|---|
| `video_entscheiden` | `099:339-437` |
| `video_fertig_setzen` | `102:230-264` |
| `_video_hf_blockiert` | `102:98` |
| Arbeiter | `_gliederung :291`, `_texte :499`, `_erzeugen :670`, `_fertig :742` |
| Prüfseite | `werkbank_pruefen.py:193-644`, `werkbank_abgabe.py:134-345` |
| Kosten-Schalter | `werkbank_abgabe.py:310`, `werkbank.py:504`, `werkbank_pruefen.py:611` |

**Rowboat:** `auftraege/server.py:284` (Rumpf), `:400-423` (Antwort), `:171-177` (Prüfung des Links).

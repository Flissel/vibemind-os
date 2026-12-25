# Kanäle beliefern: Verteiler und Kalender-Ausführung – Entwurf

Stand 25.12.2026. Gilt für `spaces/marketing` in vibemind-os. Sales (eigenes Repo) wird hier nicht geändert; der
Entwurf nimmt von Sales nur an, was die Übergabe heute schon leistet (Abschnitt 5.1): offene Versandaufträge
abholen, je Auftrag einen Entwurf auf der Freigabeseite anlegen oder mit Grund ablehnen, nach dem Ja senden.

## 1. Zweck

Ein Stück aus dem Marketing-Space (Textbeitrag, Bild, Reel, Newsletter-Anriss) soll **ohne Handgriff** als fertiger
Entwurf je passendem Kanal auf der Freigabeseite von Sales ankommen. Nach dem Ja des Betreibers dort geht es ohne
weiteren Schritt hinaus. Dafür gibt es zwei Bausteine in bestehenden Modulen:

- **Verteiler:** nimmt ein fertiges, geprüftes Stück und legt je passendem Kanal genau einen Versandauftrag mit
  einem eigenen Text für diesen Kanal an.
- **Kalender-Ausführung:** stößt am Tag eines bestätigten Kampagnen-Eintrags die Herstellung des Stücks an.

## 2. Was der Betreiber gesagt hat (25.12.)

> „wir wollen diese ganzen Channels automatisch mit unseren Video-Content, Textnachricht, Bild-Content,
> Newsletter-Content oder was auch immer auf dieser Seite auch erlaubt sein soll, haben."

> „die Beiträge sollen schon mit meiner Zustimmung rausgehen. Also in der Sales-Seite gibt es die letzte
> Zustimmung dann."

> „Versucht die bestehende Infrastruktur zu erweitern und nichts Neues zu bauen. Abgesehen davon, wenn du halt
> musst."

## 3. Festlegungen der Koordination

1. **Ein menschliches Tor:** die Freigabeseite von Sales. Nichts in Marketing gibt frei oder versendet. Die
   bestehenden automatischen Prüfungen (Schönheitsprüfung, Bildprüfung) bleiben und halten ein Stück auf.
   Handgriffe zum Weiterreichen von Beiträgen für Kanäle werden durch eine automatische Übergabe ersetzt.
2. **Bestehendes erweitern:** kein neuer Dienst, kein neuer Container, kein neuer Port, kein fremder Planer. Die
   Logik lebt in bestehenden Arbeitern und Modulen von `spaces/marketing`. Möglichst keine Migration; Zustand
   zuerst in vorhandenen Spalten und Tabellen. Eine Migration nur als Datei mit Rückweg, deutlich markiert; sie
   einzuspielen ist das Wort des Betreibers.
3. **Zwei Bausteine:** Verteiler (je Stück ein Modellaufruf über einen bestehenden Agenten mit Budget, sonst
   deterministisches Kürzen, nie blockieren; je Kanal höchstens einmal) und Kalender-Ausführung (Takt in einem
   bestehenden Arbeiter; `video` → Auftrag im Auftragsbuch in dessen Tagesgrenzen, `post` → Textbeitrag, mit Bild
   wo gewünscht, `newsletter` → bestehende Newsletter-Erstellung, sonst überspringen mit Vermerk; je Eintrag
   einmal; Tagesgrenze neuer Stücke je Marke, Vorgabe 3).
4. **Kosten:** automatisch läuft nur, was heute ohne Ja je Auftrag laufen darf. Was hinter dem Kosten-Schalter
   (`MARKETING_BESTELLEN`) oder hinter Credits steht, bleibt dahinter; der Schalter wird nie umgangen. Jeder
   gemessene Verbrauch ist mit seinem Zähler benannt (7.8).
5. **Ein Schalter je Baustein** (`an`/`aus`, Vorgabe `aus`).
6. **Neue Kanäle** kommen auf der Marketing-Seite an **einer** Stelle dazu: der Tabelle Art → Kanäle (7.2).
   Plattformen, die Sales heute nicht zustellt, sind nicht Teil dieses Entwurfs.

## 4. Ziele, Nicht-Ziele, was nie passieren darf

**Ziele**

- Textbeitrag, Bildbeitrag, Newsletter-Anriss und Reel kommen ohne Handgriff als Entwurf je Kanal bei Sales an.
- Jeder Kanal bekommt einen Text in seiner Länge, mit Titel wo nötig, mit Schlagworten, Link und – wenn das Stück
  eine Personen-Figur zeigt – der Zeile „KI-generiert".
- Ein bestätigter Kampagnen-Eintrag wird an seinem Tag hergestellt, ohne dass jemand daran denken muss.
- Beide Bausteine lassen sich getrennt ein- und ausschalten.

**Nicht-Ziele**

- Kein neuer Versandweg, kein Senden aus Marketing, keine Freigabe in Marketing.
- Keine Änderung am Weg des Auftragsbuchs, auf dem Sales die Entwürfe selbst baut (Aufträge von Sales).
- Kein Podcast auf Kanälen: heute nimmt kein Kanal Ton an (Abschnitt 7.2). Dokumentiert, nicht gebaut.
- Keine neuen Plattformen (Festlegung 6), keine Mehrsprachigkeit: die Texte bleiben deutsch wie heute.
- Keine Werkbank-Aufträge aus dem Kalender (Abschnitt 7.5).

**Was nie passieren darf**

| Darf nie passieren | Wodurch es nicht passiert |
|---|---|
| Ein Beitrag geht ohne Freigabe hinaus | Marketing legt nur Versandaufträge an (`marketing.versandauftrag_anlegen`), eine Bitte. Entwurf, Freigabe und Senden liegen allein bei Sales. Kein neuer Code ruft einen Sendeweg. |
| Dasselbe Stück zweimal auf einem Kanal | Die Übergabe prüft vor dem Anlegen in **einer** Abfrage: gibt es schon einen Auftrag mit derselben `quelle` und demselben Kanal, oder – bei Stücken mit Datei – mit derselben `medien_datei` und demselben Kanal (auch aus dem Teilen von Hand)? Dazu die 24-Stunden-Erkennung der DB-Funktion. Ein Arbeiter, ein Durchlauf zur Zeit. |
| Ein Stück der Marke A auf einem Kanal der Marke B | Die Marke kommt immer aus der Zeile des Stücks, nie aus dem Rumpf. Die Kanäle kommen aus der Einstellung je Marke; eine Marke ohne Eintrag bekommt nichts. Ein Bild wird nur mitgegeben, wenn es für die Marke sichtbar ist (`medien_mandant`). Die Marke steht in `quelle`. |
| Bezahlte Herstellung ohne Schalter | Der Verteiler stellt nichts her. Die Kalender-Ausführung legt Reels nur bei `MARKETING_BESTELLEN=an` an und nie einen Werkbank-Auftrag, also keine Stimm-Szenen des bezahlten Stimm-Dienstes und keine Clips gegen Credits. |
| Die Freigabeseite wird überflutet | Stichtag (nur Stücke, die nach dem Einschalten fertig wurden), Tagesgrenze je Marke (Vorgabe 3) in jedem Baustein, ein Stück je Takt, Kalender-Einträge älter als zwei Tage werden nicht nachgeholt. |

## 5. Wie es heute ist

### 5.1 Übergabe an Sales

- `POST /api/versandauftraege` (`spaces/marketing/api/server.py:522-549`) ruft
  `marketing.versandauftrag_anlegen(kanal, empfaenger, nachricht, betreff, medien_datei, kampagne, quelle)`
  (`db/093_versandauftraege_youtube.sql:25-168`). Für Beitragskanäle gilt: kein Empfänger, `betreff` Pflicht (bei
  `devto_post` und `youtube_post` der Titel), `youtube_post` braucht `medien_datei`, `medien_datei` ist ein bloßer
  Dateiname. Derselbe Kanal mit demselben Text innerhalb von 24 Stunden gilt als derselbe Auftrag
  (`093:143-155`).
- Die Tabelle `marketing.versandauftraege` (`db/043_marketing_versandauftraege.sql:82-123`) hat **keine Spalte für
  die Marke**. Das Teilen von Hand trägt sie deshalb in `quelle` (`marketing-oberflaeche:<firma>:<art>:<id>`,
  `api/teilen.py:11-13`, `37-38`). Zeilen werden nicht aufgeräumt; `status` ist `offen`, `angenommen` (mit
  `draft_id`) oder `abgelehnt` (mit `grund`). Lesen: `GET /api/versandauftraege` (`server.py:640-661`).
- Teilen von Hand kennt nur `reel` und `folge` (`api/teilen.py:27-31`, `85-104`) und steht in der Oberfläche hinter
  dem Kosten-Schalter (`api/oberflaeche/teilen.py:7`), obwohl Teilen selbst nichts kostet.
- Das Werkzeug `versand_beauftragen` (`claw/werkzeuge.py:313-382`) wendet den Hausstil an (`claw/stil.py`) und ist
  der einzige Weg des Agenten nach draußen.

### 5.2 Herstellung

- **Auftragsbuch:** `auftrag.anlegen(von, an, laden, mandant, art, eingabe)` mit Tagesgrenzen 5 je Absender und
  Laden, 20 je Absender (`db/096_auftragsbuch.sql:42-90`), für `art = 'video'` zusätzlich 2 je Laden
  (`db/098_auftragsbuch_video.sql:18-56`). Der Auftrags-Arbeiter am PC (`workers/auftrag_arbeiter.py`, Takt 30 s,
  Tür :8117) bearbeitet **nur `art = 'reel'`** (`auftrag_arbeiter.py:102`): Drehbuch, KI-Reel, danach Titel,
  `text_lang` und `text_kurz` über `/erzeugt` (`api/auftrag.py:124-148`); KI-Reels aus dem Auftragsbuch brauchen
  keinen Bilder-Halt (`db/097_reel_auftrag_freigabe.sql`).
- **Sales sieht nur eigene Aufträge.** Alle Hüllen für Sales fassen nur `von = 'sales'` an
  (`db/096_auftragsbuch.sql:244-287`, `eigene` filtert `von` und `laden`, `220-226`). Ein Auftrag, den Marketing
  selbst anlegt (`von = 'marketing'`), bekommt bei Sales also **keine** Entwürfe.
- **Werkbank:** jedes lange Video gehört zu einem Auftrag – `marketing.video_werke.auftrag` ist Primärschlüssel und
  verweist auf `auftrag.auftraege` (`db/099_video_werkbank.sql:10-11`). Es gibt kein Werkbank-Video ohne Auftrag.
  An Sales geht es erst, wenn der Betreiber auf der Szenenseite „An Sales" drückt (`api/werkbank.py:2027-2047`).
- **Reels ohne Auftrag:** `marketing.video_auftraege` (`db/072_video_auftraege.sql:8-27`) mit `status`, `datei`
  (`vid-<8 hex>-<titel>.mp4`), `dauer_s`, `bytes`; über Pult oder Agent bestellt, beide hinter dem Kosten-Schalter
  (`api/video.py:299`, `api/kostenschalter.py:13-20`). Bei KI-Reels ohne Auftrag prüft der Betreiber die Bilder
  vorher selbst (`db/090_reel_bilder.sql`, Kopf).
- **Inhalte:** `marketing.inhalte` kennt schon `art IN ('newsletter','post','material')`
  (`db/050_marketing_pult.sql:21-24`), Status `entwurf`, `eingereicht`, `freigegeben`, `abgelehnt`
  (`db/063_freigabe.sql:52-53`). Editor, Bilder und Collagen sind aber durchweg **nur für Newsletter**: Bildaufträge
  lehnen alles andere ab (`db/056_newsletter_bilder.sql:51`, `063:362`, `080:173`), und jede Anlegefunktion legt
  `art = 'newsletter'` an (`053:186-200`, `058:228-243`, `077:229-244`). Der Bild-Arbeiter setzt fertige Bilder
  selbst ein und schreibt Befund und Messung der Bildprüfung mit (`api/bilder.py:404-436`).
- **Newsletter:** freigegeben wird auf der Entwurfsseite in Sales; Sales holt die Versandfassung über
  `GET /api/pult/inhalte/{id}/versand` (`api/pult.py:933-967`) mit `text` und `medien` (erste Bildnamen,
  `claw/bloecke_mjml.py:410-421`; bei Collagen `api/seite_mail_dienst.py:322-334`).
- **Textbeitrag heute:** `kampagne_entwerfen` legt einen Entwurf in `broadcast_proposals` ab und versendet nie
  (`claw/werkzeuge.py:726-813`), `post_ablegen` legt eine Datei nach `/media-erzeugt` (`werkzeuge.py:969-981`).
  Beides ist kein fertiges Stück im Sinn dieses Entwurfs.

### 5.3 Kalender und Kampagnen

- `marketing.kampagnen_plan` (`db/071_kampagnen_plan.sql:8-20`) mit `datum`, `art`, `titel`, `notiz`, `inhalt`
  (Verweis auf `marketing.inhalte`), `status` (`vorschlag`, `geplant`, `erledigt`, `verschoben`, `abgesagt`) und
  `kampagne` (`db/095_kampagnen.sql:29-31`). Ändern nur über `marketing.plan_aendern` (`071:42-59`).
- `marketing.kampagnen` (`095:12-27`) mit Status `in_planung`, `vorschlag`, `geplant`, `laeuft`, `abgeschlossen`,
  `abgesagt` (`db/103_kampagne_ausgeschrieben.sql:51-53`). `kanaele` (`103:19`) sind **Arten**
  (`newsletter`, `post`, `video`, …), nicht Plattformen. Ein Ja des Betreibers setzt die Beiträge von `vorschlag`
  auf `geplant` (`db/109_kampagne_absagen_alles.sql:14-22`).
- Der Telegram-Bot lässt das Modell alle 600 s offene Kampagnen planen (`workers/telegram_bot.py:296-358`, Aufruf
  `381`). Nichts führt einen Eintrag an seinem Tag aus.

### 5.4 Modell-Türen und Zähler

- Tür :8117 mit Budget `marketing-chat` (500 am Tag) für Chat-Arbeiter und Auftrags-Arbeiter
  (`claw/scripts/marketing-dienste-starten.ps1:82-94`, `197-204`; `auftrag_arbeiter.py:24`).
- Tür :8118 mit Budget `marketing-video` (150) für Bildideen der Reels und den Video-Claw
  (`claw/reel_ideen.py:3`, `19`; `marketing-dienste-starten.ps1:176-188`).
- Bildprompt und Bildprüfung laufen über das lokale Sprachmodell am PC, das Bild über das lokale Bildmodell
  (`claw/bild_prompt.py:1-16`); kein Abo-Zähler, kein Geld.
- Die Werkbank spricht über einen bezahlten Stimm-Dienst mit eigenem Tageszähler der Szenen (Vorgabe 40,
  `api/video_stimme.py:56-79`) und kann Clips gegen Credits bestellen (`api/werkbank.py:69`); ihre Tür :8154 hat
  das Budget `marketing-werkbank` (30) (`marketing-dienste-starten.ps1:234-243`).

### 5.5 Wo der Auftrag an die Koordination vom Code abweicht

1. „Werkbank-Video ohne Auftrag" gibt es nicht (5.2). Der Verteiler behandelt stattdessen **fertige Reels ohne
   Auftrag**; Werkbank-Videos bleiben auf dem Weg „An Sales".
2. Der Auftrags-Arbeiter macht nur Reels, keine Werkbank-Videos.
3. Ein Auftrag mit `von = 'marketing'` erzeugt bei Sales keine Entwürfe (5.2). Was die Kalender-Ausführung ins
   Auftragsbuch legt, verteilt deshalb der Verteiler selbst. „Stücke eines Auftrags verteilt der neue Code nicht"
   gilt nur für Aufträge von Sales.
4. `kampagnen.kanaele` sind Arten, keine Plattformen; es gibt kein Feld, in dem eine Kampagne „mit Bild" verlangt.
5. Ein Bild als eigenes Stück lässt sich ohne Migration nicht herstellen (5.2, Bildaufträge nur für Newsletter).
6. Die CI von vibemind-os (`.github/workflows/check-config.yml`) führt die Marketing-Tests nicht aus; sie laufen nur
   lokal (`python -m pytest spaces/marketing -q`).

## 6. Erwogene Wege

**A – Bestehende Marketing-Arbeiter erweitern, Übergabe über die vorhandenen Versandaufträge (gewählt).** Der
Verteiler und die Kalender-Ausführung laufen als zwei weitere Schritte im Takt des Auftrags-Arbeiters am PC
(30 s, Tür :8117). Sie lesen und schreiben über neue Routen der bestehenden Marketing-API mit dem vorhandenen
Arbeiter-Schlüssel, und die Routen rufen nur bestehende DB-Funktionen. Die Kanal-Regeln stehen in einer reinen
Tabelle, die API und Arbeiter teilen. Gründe: kein neuer Dienst, keine neue Tür, keine neue Abhängigkeit; die Tests
laufen ohne Netz wie die der Nachbarn; die Übergabe ist dieselbe, die Sales schon abholt.

**B – n8n-Abläufe planen lassen.** Es gibt n8n-Abläufe im Space (`spaces/marketing/n8n_workflows`). Abgelehnt: die
Zeitplanung läge dann in einem zweiten Werkzeug mit eigener Anmeldung und eigenem Zustand, getrennt von den
Prüfungen in Python; den alten Freigabeweg über n8n spiegelt das Pult nur noch (`api/pult.py:858-861`), und die Abläufe
lassen sich nicht wie der übrige Space ohne Netz prüfen.

**C – Ein fremdes Planungswerkzeug für soziale Kanäle.** Abgelehnt: neuer Dienst, eigene Zugänge zu den Kanälen
an Sales vorbei, damit ein zweites Tor neben der Freigabeseite, und laufende Kosten. Widerspricht Festlegung 1
und 2.

## 7. Entwurf

### 7.1 Überblick

```
Kalender-Ausführung (Takt im Auftrags-Arbeiter)
  fälliger Eintrag ── post ───────────► Textbeitrag ─┐
                   ├─ post + Bild ────► Bildbeitrag (Bild-Arbeiter) ─┐
                   ├─ video ──────────► Reel-Auftrag (Auftrags-Arbeiter) ─┐
                   └─ newsletter ─────► Newsletter-Entwurf (Chat-Arbeiter) │
                                          … Freigabe in Sales …           │
Verteiler (Takt im Auftrags-Arbeiter)                                     │
  fertige Stücke: Textbeitrag, Bildbeitrag, Reel ohne Auftrag,           ◄┘
                  Reel aus eigenem Auftrag, Newsletter-Anriss
  → ein Modellaufruf für alle Kanaltexte (sonst Kürzen)
  → je Kanal POST /api/verteiler/arbeiter/abgeben
      → marketing.versandauftrag_anlegen(..., quelle = verteiler:<marke>:<art>:<id>)
  → Sales: Entwurf je Kanal → Freigabeseite → Ja des Betreibers → Senden
```

### 7.2 Die Tabelle Art → Kanäle (eine Stelle)

Neues reines Modul `spaces/marketing/claw/kanaele.py`, ohne Ein- und Ausgabe. Es hält je Kanal die Grenzen und je
Art die Kanäle. API und Arbeiter lesen nur diese Tabelle. Ein neuer Kanal braucht auf der Marketing-Seite nur hier
eine Zeile; die Kanalliste in der DB-Funktion (`093:45-49`) bleibt das Tor dahinter und braucht für einen neuen
Kanal ohnehin eine Migration, weil Sales ihn dann zustellen muss.

| Kanal | Text | Text mit Medium | Titel | Bilder | Video |
|---|---|---|---|---|---|
| `bluesky_post` | 300 | 300 | – | bis 4, je ≤ 1 MB | nein |
| `mastodon_post` | 500 | 500 | – | bis 4 | 1, ≤ 40 MiB |
| `telegram_kanal_post` | 4096 | 1024 | – | genau 1 | genau 1, ≤ 50 MiB |
| `discord_post` | 2000 | 2000 | – | 1, ≤ 10 MiB | 1, ≤ 10 MiB |
| `devto_post` | 5000 (Markdown) | – | Pflicht, ≤ 128 | nein | nein |
| `youtube_post` | 5000 (Beschreibung) | 5000 | Pflicht, ≤ 100 | nein | Pflicht, hochkant MP4, ≤ 180 s |
| `linkedin_post` | 3000 | 3000 | – | bis 20 | 1 |

Dateien nur `.jpg .jpeg .png .webp .mp4`, als bloßer Name in den Medien von Sales. Wo die Tabelle keine Größe nennt,
prüft Sales beim Anlegen des Entwurfs und sagt mit Grund ab. `betreff` ist bei Kanälen ohne Titel das Thema, das die
DB-Funktion verlangt (`093:83-94`); der Verteiler setzt dort den Titel des Stücks.

| Art | Kanäle |
|---|---|
| `textbeitrag` | bluesky, mastodon, telegram_kanal, discord, linkedin, devto |
| `bildbeitrag` | bluesky, mastodon, telegram_kanal, discord, linkedin |
| `reel` (ohne Auftrag) und `auftrag` (Reel aus eigenem Auftrag) | mastodon, telegram_kanal, discord, youtube, linkedin |
| `teaser` (Newsletter-Anriss) | bluesky, mastodon, telegram_kanal, discord, linkedin |
| `podcast` | keiner (heute nimmt kein Kanal Ton) |

Ein Kanal kommt für ein Stück nur in Frage, wenn er **in der Tabelle für die Art steht und für die Marke
eingerichtet ist** (7.6) und das Medium passt. Passt das Medium nicht (zu groß, zu lang, nicht hochkant), fällt der
Kanal bei Bild und Video weg; beim Newsletter-Anriss geht er ohne Bild.

**Festlegung der Koordination (25.12.):** Der Newsletter-Anriss (`teaser`) geht **immer ohne Bild** hinaus, nur
Text mit Link. Grund: Die Sales-Seite hängt nur Dateien an, deren Name dem festen Muster erzeugter Stücke folgt;
das Bild eines Newsletters kann jeder Bildname sein (auch ein hochgeladenes, oft das Logo). Bildbeiträge behalten
ihr Bild (`nl-<8 hex>-bild.jpg` bzw. `nl-<8 hex>-bild-frei.png`). Damit sie bei Sales ankommen, muss die Sales-Seite
dieses Namensmuster kennen und die Datei in ihrem Ordner der erzeugten Medien sehen; heute ist das nicht so, dort
werden Bildbeiträge abgesagt (Ausroll-Liste, Abschnitt 5).

### 7.3 Die Stücke und wann sie fertig sind

| Art | Quelle | Fertig heißt | Medium | Texte, aus denen gekürzt wird |
|---|---|---|---|---|
| `textbeitrag` | fälliger Kalender-Eintrag der Art `post` (7.5) | der Eintrag ist fällig und seine Kampagne bestätigt | – | Titel; Notiz und Kernbotschaft der Kampagne |
| `bildbeitrag` | Inhalt `art = 'post'`, den die Kalender-Ausführung anlegt (Migration 122, 7.7) | sein Bildauftrag ist `fertig` (Bildprüfung durch, Bild eingesetzt) | das eingesetzte Bild | Titel und Text des Eintrags |
| `reel` | `marketing.video_auftraege` ohne Schlüssel `auftrag` im Briefing, nicht archiviert | `status = 'fertig'` | `datei` mit `bytes`, `dauer_s` | Titel, Thema, Sprechertext, Hook |
| `auftrag` | `auftrag.auftraege` mit `von = an = 'marketing'`, `art = 'reel'` | `stand = 'erzeugt'` | `ergebnis.datei` (Größe und Dauer aus dem Reel) | `ergebnis.titel`, `text_lang`, `text_kurz` |
| `teaser` | `marketing.inhalte` mit `art = 'newsletter'` | `status = 'freigegeben'` (die Schönheitsprüfung lief beim Einreichen) | keins (Festlegung der Koordination, 7.2) | Betreff, Vorschautext, Textfassung |

Nie ein Stück sind: Reels mit Auftrag von Sales, Werkbank-Videos (Weg „An Sales"), Entwürfe, abgelehnte oder
abgebrochene Stücke, Podcast-Folgen. Nur Stücke, die **nach dem Stichtag** fertig wurden (7.6), kommen in Frage:
`geaendert_am` beim Reel (`072:26`), `entschieden_am` beim Newsletter (`063:57`), `geaendert` beim Auftrag
(`096:36`), `geaendert_am` des fertigen Bildauftrags (`056:32`).

### 7.4 Der Verteiler

**Ablauf je Takt (30 s, im Auftrags-Arbeiter nach dessen eigenem Durchlauf):**

1. `GET /api/verteiler/arbeiter/stuecke?limit=1` liefert höchstens ein Stück mit allem, was der Arbeiter braucht:
   Art, Kennung, Marke, Titel, Ausgangstexte, Medium (Name, Art, Größe, Dauer, hochkant), `zeigt_person`, Link,
   Schlagworte der Marke und die Liste der **noch offenen** Kanäle. Die API rechnet die Liste aus Tabelle,
   Einstellung der Marke, schon vorhandenen Aufträgen und Medium. Ist der Schalter aus oder fehlt der Stichtag,
   kommt eine leere Liste. **Behebungsrunde:** Schon verteilte Stücke (jeder passende Kanal der Marke hat einen
   Auftrag mit der `quelle` des Stücks oder, bei Bild und Video, mit derselben Datei) fallen schon in der Abfrage
   weg, sonst belegten zehn verteilte Stücke die zehn Plätze je Art und das elfte käme nie. In SQL sicher prüfbar
   ist nur die Dauer (YouTube bis 180 s); die Größe liegt auf der Platte. Darum kommen Stücke ohne jeden eigenen
   Auftrag zuerst: ein Stück, das nur wegen einer Größengrenze in der Liste bleibt, verdrängt kein unberührtes.
   **Zweite Behebungsrunde:** Stücke, die erst der Leser in Python verwirft (Datei fehlt, keiner Marke zugeordnet,
   falscher Name, unlesbarer Anriss, Auftrag ohne Texte), gelten in SQL als unberührt. Darum blättert `/stuecke`
   in Seiten zu zehn weiter (höchstens 20 Seiten je Art), bis genug brauchbare Stücke da sind oder eine Seite kurz
   ist. Das Kalender-Einreichen blättert genauso in Seiten zu fünf.
2. Der Arbeiter fragt das Modell **einmal** über die Tür :8117 nach den Texten für alle offenen Kanäle (JSON je
   Kanal: `nachricht`, bei devto und YouTube `betreff`). Ist die Antwort unbrauchbar, fragt er einmal neu
   (wie `auftrag_arbeiter._antwort`). Fehlt danach ein Kanal, ist ein Text zu lang oder antwortet die Tür gar nicht
   (Budget erschöpft, Tür aus), nimmt er für diesen Kanal den **Ersatz**: deterministisch gekürzt aus den
   Ausgangstexten. Das blockiert nie.
3. Jeder Text wird abgeschlossen: Hausstil (`claw/stil.py`), Link der Marke, Schlagworte (nur wenn sie passen),
   Zeile `KI-generiert` als letzte Zeile, wenn `zeigt_person`. Gekürzt wird an Wortgrenzen mit „…"; Link und
   KI-Zeile werden vorher abgezogen und fallen nie dem Kürzen zum Opfer.
4. Je Kanal `POST /api/verteiler/arbeiter/abgeben` mit Art, Kennung, Kanal, Nachricht und Betreff. Die API liest
   das Stück neu aus der Datenbank (Marke und Datei nie aus dem Rumpf), prüft Kanal, Länge (Tabelle), Tagesgrenze
   und Doppelung und ruft in **einer** Abfrage
   `CASE WHEN <schon da> THEN … WHEN <Grenze> THEN … ELSE marketing.versandauftrag_anlegen(…) END`.
   `quelle = verteiler:<marke>:<art>:<kennung>`, `kampagne` = Name der Kampagne, wenn es eine gibt.
   **Behebungsrunde:** Die Tagesgrenze greift schon vor dem Modellaufruf. `GET /stuecke` bietet einer Marke, die
   heute ihre Grenze erreicht hat, nur noch angefangene Stücke an (dieselbe Zählung wie hier). Sagt `abgeben`
   trotzdem `tagesgrenze`, merkt sich der Arbeiter die Marke bis zum Tageswechsel (Europe/Berlin) und fragt für sie
   das Modell nicht mehr. Ein Treffer der 24-Stunden-Wiederholung legt keinen Auftrag mit der `quelle` an; der
   Arbeiter merkt sich diesen Kanal des Stücks bis zum Tageswechsel als erledigt (ohne neue Spalte geht es nicht
   anders, nach einem Neustart des Arbeiters fragt er einmal neu).
5. Bei `auftrag` setzt `POST /api/verteiler/arbeiter/abgeschlossen` danach `erzeugt → wartet_freigabe`
   (`auftrag.stand_setzen`, `096:182-204`). Sobald keiner seiner Versandaufträge mehr `offen` ist, setzt die API beim
   nächsten Lesen `wartet_freigabe → fertig`.

**Text-Ersatz je Kanal** (deterministisch, aus `text_lang`, `text_kurz`, `titel`): Bluesky aus `text_kurz`;
Mastodon aus `text_kurz`, sonst `text_lang`; Telegram aus `text_lang` (1024 mit Medium, sonst 4096); Discord und
LinkedIn aus `text_lang`; devto: Titel aus `titel`, Text aus `text_lang` als Markdown; YouTube: Titel aus `titel`,
Beschreibung aus `text_lang`. Ohne Ausgangstext für einen Kanal entsteht für ihn kein Auftrag.

**Ausgangstexte je Art:** beim Reel aus dem Auftragsbuch die schon erzeugten Beitragstexte; beim Reel ohne Auftrag
Titel als `titel`, Hook und Thema als `text_kurz`, Sprechertext als `text_lang`; beim Newsletter-Anriss Betreff,
Vorschautext und die ersten 1300 Zeichen der Textfassung; bei Text- und Bildbeitrag Titel, Notiz des Eintrags und
Kernbotschaft der Kampagne.

**Doppelt nie:** ein Kanal gilt für ein Stück als erledigt, sobald es einen Versandauftrag mit dessen `quelle` und
dem Kanal gibt, gleich welcher Stand (auch `abgelehnt` – eine Absage von Sales wird nicht wiederholt). Bei Bild und
Video zusätzlich, sobald es irgendeinen Auftrag mit derselben `medien_datei` auf dem Kanal gibt (auch aus dem Teilen
von Hand). Ein Stück ohne offene Kanäle taucht in `stuecke` nicht mehr auf.

**Marke:** die API kennt die Kanäle je Marke aus der Einstellung (7.6). Eine Marke ohne Eintrag bekommt nichts; ein
Kanal, der dort nicht steht, wird abgelehnt (`200` mit `ok: false` und Grund, wie `teilen`). Ein Bild geht nur mit,
wenn `medien_mandant` es der Marke zuordnet oder es gemeinsam ist.

**KI-Zeile:** `zeigt_person` ist wahr, wenn das Stück eine Figur der Art `person` zeigt (`db/121_video_person.sql`).
Heute haben nur Werkbank-Videos Personen-Figuren, und die laufen nicht über den Verteiler; für Reels und Bilder ist
der Wert heute falsch. Das Feld bleibt, damit ein späteres Stück mit Person die Zeile ohne neuen Code bekommt.

### 7.5 Die Kalender-Ausführung

**Fällig** ist ein Eintrag, wenn `status IN ('geplant','verschoben')`, `datum` heute oder höchstens zwei Tage
zurück liegt (Kalendertag Europe/Berlin), er zu einer Kampagne mit `status IN ('geplant','laeuft')` gehört und die
Marke eingerichtet ist (7.6). Einträge ohne Kampagne und Einträge im Stand `vorschlag` werden nie ausgeführt.
Ältere Einträge werden nicht nachgeholt.

**Je Takt** höchstens ein Eintrag, je Art:

| Art | Was geschieht | Einmal-Sicherung |
|---|---|---|
| `post` (Marke ohne Bild) | Der Arbeiter baut daraus einen `textbeitrag` und gibt ihn an den Verteiler (7.4). Danach `plan_aendern(status = 'erledigt')`. | `quelle` des Textbeitrags je Kanal; danach `erledigt` |
| `post` (Marke mit Bild `1:1` oder `4:5`) | `marketing.verteiler_bildbeitrag_anlegen` (Migration 122) legt einen Inhalt `art = 'post'` mit einem Bildplatz und einen Bildauftrag an und setzt `kampagnen_plan.inhalt`; danach `plan_aendern(status = 'erledigt')`. Der Bild-Arbeiter macht das Bild wie bei Newslettern; danach verteilt der Verteiler den `bildbeitrag`. | `kampagnen_plan.inhalt` gesetzt |
| `video` | Nur bei `MARKETING_BESTELLEN=an`: `auftrag.anlegen('marketing', 'marketing', <marke>, <marke>, 'reel', {"thema": …, "plan": <eintrag>})`, dann `erledigt`. Der Auftrags-Arbeiter macht das Reel, der Verteiler verteilt den `auftrag`. Ist der Schalter aus: Vermerk „wartet auf den Kosten-Schalter", Stand bleibt. | ein Auftrag mit `eingabe->>'plan'` = Eintrag; die Tagesgrenzen des Auftragsbuchs gelten |
| `newsletter` | Neuer Entwurf aus der Vorlage der Marke (`pult.newsletter_anlegen`, derselbe Weg wie `POST /api/pult/inhalte/aus_vorlage`), dann `plan_aendern(p_inhalt = …, status = 'erledigt')` unter der Bedingung `kampagnen_plan.inhalt IS NULL`, danach eine Chat-Runde „schreibe den Newsletter zu …" (`chat._chat_senden`, Kontext `{"von": "kalender", "plan": <eintrag>}`). Verknüpft wird vor der Runde, damit ein Neustart nie einen zweiten Entwurf anlegt. Nach der Runde reicht `POST /kalender/einreichen` ein (Abschnitt 11, Frage 5). Freigeben bleibt beim Menschen; danach macht der Verteiler den Anriss. Ohne Vorlage der Marke: Vermerk, Stand bleibt. | `kampagnen_plan.inhalt` gesetzt |
| `podcast`, `aktion`, `sales`, `sonstiges` | Vermerk „wird nicht automatisch ausgeführt", Stand bleibt `geplant` (es sind Aufgaben für Menschen oder kein Kanal nimmt sie). | Vermerk nur, wenn er noch nicht in der Notiz steht |

**Warum Reel und nicht Werkbank-Video:** ein Werkbank-Auftrag wartet zwischen seinen Toren auf den Betreiber
(`db/098`, Stand `werkbank`), spricht über den bezahlten Stimm-Dienst und hat nur 30 Modellaufrufe am Tag. Ein Reel
aus dem Auftragsbuch läuft ohne Halt durch (`097`) und kostet kein Geld.

**Vermerk:** ein fester Satz wird an `notiz` angehängt (`plan_aendern`), nur wenn er dort noch nicht steht und die
Notiz mit ihm höchstens 1000 Zeichen hat; sonst nur im Protokoll des Arbeiters. Beim Ausführen kommt
„Automatisch ausgeführt am JJJJ-MM-TT" dazu, unter derselben Bedingung.

**Tagesgrenze je Marke** (Vorgabe 3): gezählt werden die Einträge der Marke, die heute auf `erledigt` gesetzt wurden
(`geaendert_am`, Kalendertag Europe/Berlin). Hat der Betreiber heute selbst Einträge erledigt, zählen sie mit; das
macht die Ausführung nur zurückhaltender, nie gieriger. Der Verteiler hat seine eigene Grenze mit demselben Wert:
höchstens so viele verschiedene `quelle` der Marke am Tag.

### 7.6 Schalter und Einstellungen

Alle an der Marketing-API auf der VM (dort wird geschrieben; die Routen prüfen sie, fail-closed). Der Arbeiter am PC
braucht keine neue Einstellung.

| Name | Werte | Vorgabe | Wirkung |
|---|---|---|---|
| `MARKETING_VERTEILER` | `an` / sonst aus | aus | `stuecke` liefert nichts, `abgeben` lehnt ab |
| `MARKETING_KALENDER` | `an` / sonst aus | aus | `kalender/faellig` liefert nichts, die Ausführungs-Routen lehnen ab |
| `MARKETING_VERTEILER_AB` | Zeitpunkt ISO 8601 mit Zone | leer = nichts | Stichtag: nur Stücke, die danach fertig wurden |
| `MARKETING_VERTEILER_MARKEN` | JSON je Marke: `kanaele` (Liste), `link` (nur `https://`), `schlagworte` (Liste), `bild` (`""`, `"1:1"`, `"4:5"`), `newsletter_vorlage` (Name) | `{}` = keine Marke | welche Marke auf welche Kanäle darf und wie ihre Stücke aussehen |
| `MARKETING_VERTEILER_TAG_JE_MARKE` | ganze Zahl 0 bis 20 | 3 | Tagesgrenze je Marke in jedem Baustein |

Unbekannte Kanäle, ein Link ohne `https://` oder ein unlesbares JSON fallen weg (für die betroffene Marke gilt dann
„nichts"), statt eine Ausnahme zu werfen.

### 7.7 Zustand

| Zustand | Wo er steht | Migration |
|---|---|---|
| „Stück X ging an Kanal K" | `marketing.versandauftraege` (`quelle`, `kanal`, `medien_datei`) | nein |
| Tagesgrenze des Verteilers | Zählung über `versandauftraege.quelle` und `created_at` | nein |
| „Eintrag ausgeführt" | `kampagnen_plan.status = 'erledigt'`, `inhalt`, Vermerk in `notiz`; beim Video `auftrag.auftraege.eingabe->>'plan'` | nein |
| Stand eines eigenen Reel-Auftrags | `auftrag.auftraege.stand` (`erzeugt` → `wartet_freigabe` → `fertig`) | nein |
| Bildbeitrag herstellen | neue Funktion `marketing.verteiler_bildbeitrag_anlegen(p_mandant text, p_titel text, p_bloecke jsonb, p_plan uuid) RETURNS uuid`: Inhalt `art = 'post'`, Fassung 1 im Block-Format mit Überschrift, Text und genau einem leeren Bildplatz, dazu eine Zeile in `marketing.bild_auftraege` (Urheber `system`), im selben Zug `kampagnen_plan.inhalt` gesetzt. Dazu eine Hülle um `marketing.pult_bild_einsetzen(uuid, jsonb, text)` (Original heißt danach `_pult_bild_einsetzen_vor122`, Muster wie 080): bei `art = 'post'` setzt sie das Bild selbst in den einen Platz und schließt den Bildauftrag mit Befund ab, sonst ruft sie das Original. | **ja: `db/122_bildbeitrag.sql`**, Rückweg `db/rueckweg/122_bildbeitrag_zurueck.sql` (Hülle weg, Original zurückbenennen, neue Funktion weg; noch wartende Bildaufträge von Bildbeiträgen werden `verworfen`, weil sie ohne Hülle nur scheitern könnten; schon angelegte Inhalte bleiben, ihr Löschen ist ein eigenes Wort), Nachweis `db/verify_122.sql`. **Regel im Kopf: 080 nie ohne danach 122.** |

Die Migration 122 ist nötig, weil jede bestehende Anlege- und Bildfunktion nur Newsletter kennt (5.2): auch das
Einsetzen eines fertigen Bildes läuft über `pult_bloecke_speichern`, das alles außer Newslettern ablehnt
(`db/053_newsletter_bloecke.sql:125`, zuletzt ersetzt in `067:300`). Ein Bildbeitrag ist kein Newsletter: er darf weder in Newsletter-Listen noch
im Newsletter-Versand auftauchen. Die Hülle lässt den Newsletter-Weg unverändert, weil sie für jede andere Art
das Original ruft.
Bis sie eingespielt ist, meldet `kalender/{id}/bild` „nicht eingerichtet" (Prüfung mit `to_regprocedure` wie
`api/werkbank.py:1620-1625`), und ein Eintrag `post` einer Marke mit Bild bleibt mit Vermerk stehen. Text-,
Reel- und Anriss-Weg brauchen keine Migration.

### 7.8 Kosten: was welcher Weg verbraucht

| Weg | Gemessener Verbrauch je Stück | Zähler |
|---|---|---|
| Verteiler, Kanaltexte (alle Arten) | 1 Modellaufruf, höchstens 2 bei unbrauchbarer Antwort; Ersatz 0 | Tür :8117, `marketing-chat` (500 am Tag) |
| Kalender `post` | wie Verteiler (der Textbeitrag wird beim Verteilen geschrieben) | `marketing-chat` |
| Kalender `post` mit Bild | Bildprompt und Bildprüfung über das lokale Sprachmodell, Bild über das lokale Bildmodell am PC; danach Verteiler wie oben | kein Abo-Zähler, kein Geld; Rechenzeit und Grafikspeicher am PC |
| Kalender `video` (nur mit `MARKETING_BESTELLEN=an`) | Drehbuch 1–2 und Beitragstexte 1–2 Aufrufe; Bildideen 1 und Video-Claw 1 Aufruf; Bilder lokal; Stimme über den lokalen Sprech-Dienst; danach Verteiler 1–2 | `marketing-chat` (2–6), `marketing-video` (2); Auftragsbuch 5 je Absender und Laden, 20 je Absender am Tag |
| Kalender `newsletter` | eine Chat-Runde im Chat-Arbeiter (wie ein Satz im Editor); nach der Freigabe der Anriss über den Verteiler 1–2 | `marketing-chat` |
| Bezahlter Stimm-Dienst der Werkbank, Clips gegen Credits | **nichts** – der neue Code legt keine Werkbank-Aufträge an und bestellt keine Clips | – |

Obergrenze am Tag je Marke bei Vorgabe 3: höchstens 3 verteilte Stücke (≤ 6 Aufrufe) und höchstens 3 ausgeführte
Einträge (bei drei Videos ≤ 18 Aufrufe `marketing-chat` und 6 `marketing-video`).

### 7.9 Fehler

| Fall | Verhalten |
|---|---|
| Marketing-API nicht erreichbar | Takt endet mit „fehler", nächster Takt versucht neu; der Auftrags-Arbeiter läuft weiter (jeder Baustein in eigenem `try`) |
| Tür :8117 aus oder Budget erschöpft | Ersatz-Texte; nie blockieren |
| Modell liefert zu lange, leere oder fehlende Texte | Ersatz nur für die betroffenen Kanäle |
| `abgeben` lehnt aus Gründen der DB-Funktion ab (`ok: false`) | Grund ins Protokoll, im Prozess für diesen Tag gemerkt, kein neuer Versuch bis zum Neustart; der Kanal bleibt ohne Auftrag |
| Sales lehnt ab (Stand `abgelehnt` mit Grund) | kein neuer Versuch (Abschnitt 7.4); sichtbar über `GET /api/versandauftraege` |
| Arbeiter stirbt zwischen Modellaufruf und Übergabe | nächster Takt fragt neu (höchstens ein Stück je Takt; das Budget der Tür deckelt) |
| Reel-Auftrag scheitert (`fehler`, `abgelaufen`) | kein Stück, nichts geht hinaus; der Eintrag ist `erledigt` mit Vermerk, der Betreiber sieht den Auftrag in der Liste |
| Kalender-Eintrag würde doppelt ausgeführt (Stand nicht gesetzt) | Sicherung je Art (7.5) findet den ersten Lauf und setzt nur noch `erledigt` |
| Medium zu groß oder zu lang für einen Kanal | Kanal fällt weg (Bild, Video); der Anriss hat nie ein Bild |

## 8. Was manuell bleibt

- Das Ja auf der Freigabeseite von Sales – für jeden Kanal-Entwurf.
- Das Ja zur Kampagne (`kampagne_entscheiden`); Vorschläge des Agenten werden nie ausgeführt.
- Das Freigeben eines Newsletters im Pult und das Senden der E-Mail an die Kontakte (das startet und bestätigt ein
  Mensch bei Sales). Einreichen bleibt von Hand, außer bei einem Newsletter aus dem Kalender: den reicht
  `POST /kalender/einreichen` nach der Chat-Runde und bestandener Schönheitsprüfung selbst ein (Einreicher
  `kalender`, Entscheidung 5 in Abschnitt 11).
- „An Sales" für Werkbank-Videos und alles auf dem Weg des Auftragsbuchs von Sales.
- Teilen von Hand bleibt möglich; der Verteiler legt danach auf demselben Kanal nichts mehr an.
- Schalter, Stichtag, Kanäle je Marke, Kosten-Schalter.

## 9. Ausrollen in dieser Reihenfolge

1. Code auf `master` (beide Schalter aus, keine Marke eingerichtet): nichts ändert sich.
2. Marketing-API auf der VM und Auftrags-Arbeiter am PC nachziehen.
3. Kanäle einer Marke eintragen (`MARKETING_VERTEILER_MARKEN`), Stichtag setzen, `MARKETING_VERTEILER=an`. Erst
   fertige Reels ohne Auftrag und freigegebene Newsletter; einen Tag beobachten (Freigabeseite, Absagen in
   `GET /api/versandauftraege?status=abgelehnt`).
4. `MARKETING_KALENDER=an` für Einträge `post` ohne Bild und `newsletter`.
5. Migration 122 einspielen (Probe vorher mit `ROLLBACK`), dann `bild` für die Marke setzen.
6. Kalender-Videos erst, wenn der Betreiber `MARKETING_BESTELLEN=an` will.

## 10. Was das Wort des Betreibers braucht

- jedes Ausrollen (Schritte 2 bis 6), auch das Nachziehen von API und Arbeiter;
- welche Marke auf welche Kanäle darf und ihr Link (`MARKETING_VERTEILER_MARKEN`), dazu der Stichtag;
- jeden Schalter auf `an`;
- Migration 122 einspielen (und die Probe davor);
- `MARKETING_BESTELLEN=an` für Kalender-Videos;
- jede Tagesgrenze über 3.

**Entscheidung 6 der Koordination (25.12.):** Ausrollen, Schalter und die Einstellung der Marke übernimmt die
Koordination nach dem Review, mit dem Wort des Betreibers. Die Ausroll-Liste
(`docs/operations/2026-12-25-kanaele-beliefern-ausrollen.md`) ist eine Prüfliste mit Befehlen; beim Bau wurde
davon nichts ausgeführt.

## 11. Offene Fragen an den Betreiber

1. Gehören die sieben verbundenen Kanäle bei Sales einer einzigen Marke? Der Entwurf lässt nur Marken zu, die in
   `MARKETING_VERTEILER_MARKEN` stehen.
   **Entschieden (Koordination, 25.12.):** Ja, sie gehören einer Marke, der eigenen des Betreibers. Der Code bleibt
   so: Marken kommen nur aus `MARKETING_VERTEILER_MARKEN`, eine Vorgabe-Marke gibt es nicht. Die Marke ist die
   Firmen-ID (`marketing.mandanten.id`, darf Unterstriche enthalten).
2. Sollen fertige Reels ohne Auftrag (Pult, Agent) automatisch verteilt werden? Sie stehen an der Stelle des
   „Werkbank-Videos ohne Auftrag", das es nicht gibt.
   **Entschieden (Koordination, 25.12.):** Ja. Fertige, nicht archivierte Reels ohne Auftrag gehen automatisch an
   den Verteiler, sobald `MARKETING_VERTEILER=an` ist und sie nach dem Stichtag fertig wurden. Einen eigenen Schalter
   dafür gibt es nicht. Reels mit Auftrag laufen über ihren Auftrag (eigene) oder gar nicht (die von Sales).
   Umsetzung: Ein Bild oder Video geht nur mit, wenn `medien_mandant` es der Marke zuordnet oder es gemeinsam ist.
   Eine niemandem zugeordnete Datei bleibt zu Hause. Der Newsletter-Anriss nimmt nur die Absätze vor dem
   Pflicht-Fuß und lässt Absätze mit `{vorname}` oder `{abmeldelink}` weg. Er geht ohne Bild (Festlegung der
   Koordination, 7.2).
3. Kalender-Videos als Reel hinter dem Kosten-Schalter – oder soll der Kalender auch ohne `MARKETING_BESTELLEN=an`
   Reels über das Auftragsbuch anlegen dürfen?
   **Entschieden (Koordination, 25.12.):** Hinter dem Kosten-Schalter, wie geplant. `POST /kalender/{id}/video`
   schickt ohne `MARKETING_BESTELLEN=an` kein SQL und legt nichts an; einen Weg daran vorbei gibt es nicht. Der
   Arbeiter vermerkt dann „Wartet auf den Kosten-Schalter" und versucht es am nächsten Tag wieder.
4. Bild zum Post je Marke fest (`bild`) statt je Kampagne – reicht das, bis eine Kampagne ein eigenes Feld bekommt?
   **Entschieden (Koordination, 25.12.):** Ja, fest je Marke (`bild` in der Einstellung der Marke, `1:1` oder
   `4:5`). Der Bildplatz misst 552 × 552 bzw. 480 × 600, weil die Blockprüfung höchstens 600 hoch zulässt.
5. Soll ein Newsletter aus dem Kalender nach bestandener Schönheitsprüfung selbst eingereicht werden? Heute reicht
   ihn ein Mensch ein; der Entwurf lässt das so.
   **Entschieden (Koordination, 25.12.):** Einreichen ja, Freigeben nein.
   - **Einreichen:** `POST /kalender/einreichen` nimmt höchstens einen Newsletter, den der Kalender angelegt hat
     (Chat-Runde mit `kontext.von = "kalender"` und `kontext.plan` = Eintrag). Die Runde muss fertig sein, und ihre
     Fassung muss die neueste sein. Der Newsletter ist noch Entwurf und war nie eingereicht. Es gibt keine
     Rückmeldung und keine laufende Runde. Hat ein Mensch weitergeschrieben, zurückgezogen oder zurückgegeben,
     reicht der Kalender nie (wieder) ein.
   - **Prüfung:** Blöcke gehen durch `claw/schoenheit.bloecke_pruefen`, ohne harten Befund. Collagen gehen durch
     `seite_mail_dienst.einreichen_vorbereiten`, dieselbe Prüfung wie beim Einreichen von Hand.
   - **Warten auf Bilder (Behebungsrunde):** Solange für den Newsletter ein Bildauftrag `offen` oder `in_arbeit`
     ist oder ein Bildplatz der neuesten Fassung leer ist, wartet das Einreichen. Sonst würde `pult_einreichen`
     offene Bildaufträge verwerfen.
   - **Reihenfolge (Behebungsrunde):** `pult_einreichen(…, 'kalender')` und der Vermerk „Automatisch eingereicht am
     …" sind **eine** Anweisung. Der Vermerk hängt am Ergebnis des Einreichens. Lehnt die Datenbank ab, gibt es
     keinen Vermerk, und der nächste Takt versucht es wieder; derselbe Takt nimmt dann den nächsten bereiten
     Newsletter, damit ein abgelehnter die anderen nicht aufhält. Scheitert die Prüfung, steht „Schoenheitspruefung
     nicht bestanden, bitte von Hand einreichen." in der Notiz.
   - **Freigeben bleibt von Hand.** `pult_entscheiden` könnte zwar „kalender" als Entscheider eintragen, ohne sich
     als Mensch auszugeben. Die Freigabe im Pult ist aber die einzige Stelle, an der ein Mensch den Newsletter
     liest, bevor der Anriss auf die Freigabeseite geht. Abschnitt 4 sagt: keine Freigabe in Marketing. Eine Freigabe durch den
     Kalender würde diese Prüfung aushebeln; darum gibt es sie nicht.
   - Das Senden der Mail bleibt unberührt.

# Marketing-Projektleiter: ein Chat führt ganz Marketing (Entwurf)

**FREIGEGEBEN vom Betreiber am 09.12.2026 („Ja, freigeben“).** Das gilt für den Plan, nicht für den Bau: Jede
Stufe und jeder Zusatzteil braucht ein eigenes Ja zum Bauen, Zusammenführen und Ausrollen.

Stand 09.12.2026. Nur gelesen und mit dem
Betreiber besprochen. Nichts gebaut, kein Modell gerufen, nichts ausgerollt. Pfade ohne Vorsatz liegen unter
`vibemind-os/spaces/marketing/`. Gebaut wird erst nach dem ausdrücklichen Ja des Betreibers, Stufe für Stufe.

## 1. Worum es geht

Der Betreiber sagt (09.12., per Sprache, sinngemäß):

- „Der Chatbot ist nicht auf der ganzen Seite.“ Auf seinem Bildschirmfoto (Fenster etwa 1900 px breit) hört die
  Seite bei rund 1490 px auf. Rechts davon bleiben etwa 420 px schwarz. Der Chat ist nur etwa 350 px breit.
- „Der Chat ist mir noch nicht klug genug.“ Auf dem Bild fragt er auf der Prüfseite eines langen Videos: „Kannst du
  Szene 4, das Transkript überarbeiten?“ Der Chat antwortet: kein Werkzeug, Szene nicht sichtbar, bitte selbst einfügen.
- Der Chat soll alle Marketing-Bereiche selbst organisieren können. Das gilt für Marke, Kampagnenplan, Newsletter,
  Reels, Podcast und lange Videos. Postkarten kommen später.
- Dafür braucht es ein strukturiertes Vorgehen, denn „YouTube-Videos sind deutlich schwieriger als ein billiges
  Text-Reel“.

**Warum:** Der Betreiber will mit einer einzigen Stelle reden. Diese Stelle verteilt die Arbeit, statt dass er
selbst von Seite zu Seite geht. Zitat: „Das wäre wahrscheinlich gar nicht so schlecht, wenn einer auf alles Zugriff
hätte und dann quasi diese anderen Chats orchestriert.“

**Erfolg heißt:** Der erste durchgehende Fall klappt. Ein Roast-Konzept aus Rowboat wird zum langen Video. Der
Betreiber nimmt die Clips im Chat ab, gibt frei, und das Video landet auf YouTube. Dabei redet er nur mit dem Chat und
drückt die Knöpfe, die Geld kosten oder etwas nach draußen schicken.

## 2. Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**
1. Die Oberfläche nutzt die ganze Fensterbreite. Der Chat sitzt rechts am Rand.
2. Ein Agent, der „Projektleiter“, für ganz Marketing. Er hat einen Verlauf je Firma und arbeitet in jedem Bereich,
   egal welche Seite offen ist.
3. Er liest alles und gibt den vorhandenen Arbeitern Aufträge. Er liest ihren Stand, beantwortet ihre Rückfragen
   selbst oder reicht sie an den Betreiber weiter.
4. Je Bereich gibt es ein festes Vorgehen als `/`-Befehl, abgestuft nach Schwierigkeit und Kosten.
5. Ein Merkzettel je Firma, damit der Projektleiter sich Vorlieben merkt.
6. Professioneller Pflichtteil (Impressum) im Newsletter.
7. Die Roast-Kette läuft als erster durchgehender Fall: GitHub-Suche in Rowboat → Konzept → Werkbank → Abnahme im
   Chat → Freigabe in Sales → YouTube (lang).

**Nicht-Ziele (später, je eigenes Gespräch mit dem Betreiber)**
- Material zwischen Firmen teilen. Der Betreiber will das, aber die Regel ist noch offen. Heute sieht jede Firma nur
  eigenes und gemeinsames Material, nie fremdes (`medien_mandant.ist_fremd`).
- Postkarten als neuer Bereich. Heute gibt es dafür keine Seite, keine Vorlage und keinen Bestellweg.
- Das Brain gibt Marketing Aufträge.
- Konzepte legt der Projektleiter nicht selbst an. Entscheidung des Betreibers: „Das Konzept sollte schon in
  Rowboat erstellt worden sein, weil irgendwas müssen wir ja auch noch selbst machen.“
- Hermes als Unterbau (siehe 4.2).
- Aufräumen von Befehlen und Merkzettel nach dem Vorbild des Hermes-Kurators (Folgepunkt).

**Anti-Ziele (wäre ein Fehlschlag, auch wenn es technisch läuft)**
- Der Chat bestellt, versendet, nimmt kostenpflichtig ab oder lädt hoch, ohne dass der Betreiber selbst den Knopf
  drückt. Oder das passiert, während der Kostenschalter aus ist.
- Daten einer Firma erscheinen bei einer anderen. Das gilt für Werkzeuge, Merkzettel, Rückfragen und Aufträge.
- Der Projektleiter baut nach, was ein Arbeiter schon kann, zum Beispiel selbst Szenen texten statt die Werkbank zu
  beauftragen.
- Modelltext landet beim Marken-Assistenten als Wort des Betreibers, vor allem bei Rechtsangaben.
- Agenten reden frei und unbegrenzt miteinander und verbrauchen dabei das Abo.

## 3. Feste Regeln (gelten für jede Stufe)

- Nur das Claude-Abo, kein API-Budget. Jeder Modellaufruf im Bau und im Test braucht ein eigenes Ja des Betreibers.
- `MARKETING_BESTELLEN` nicht umlegen. Alles, was bestellt oder Arbeit auslöst, die kostet, hängt an diesem
  Schalter (`api/oberflaeche/bestellen.py:26`) **und** am Knopf des Betreibers.
- Sales ist der einzige Weg nach draußen (`api/teilen.py`, Versandauftrag → sales-claw → Entwurf → Freigabe in Sales).
- Öffentliches Repo: keine Namen von Personen, Kunden oder Marken in Code, Tests und Commits.
- Strenge CSP der Oberfläche: kein `style=`, keine Inline-Skripte, Texte auf Deutsch und Englisch.
- Firmentrennung wie in Stufe 1: Die Firma kommt aus der Bitte in der Datenbank. Der Werkzeug-Server bindet sie fest
  an jedes Werkzeug, das Modell sieht keinen Parameter `firma` (`claw/chat_werkzeuge.py::gebunden`, Tests in
  `claw/tests/test_chat_werkzeuge.py`).
- `spaces/coding/seite/vm-chat.js` gehört dem Coding-Space und wird nur ausgeliefert, nicht umgebaut.
- Koordination über `WORKBOARD.md` im äußeren Repo. Ausrollen, Migrationen auf der echten Datenbank und Neustarts nur
  mit eigenem Ja des Betreibers über die Koordination. Migrationen vorher auf der echten Datenbank mit ROLLBACK proben.
- Migrationsnummern vergibt die Koordination (höchste heute: 109). Reihenfolge-Regeln aus 104/107/108 gelten weiter.

## 4. Ansätze

### 4.1 Wie der eine Chat alles führt (vom Betreiber gewählt: A)

**A. Projektleiter, der Aufträge verteilt (gewählt).** Der Chat liest überall und handelt, indem er Arbeitern
Aufträge gibt oder Vorschläge anlegt. Die Arbeiter (Werkbank, Video-Claw, Podcast/Ton, Bilder, Marken-Assistent)
bleiben, wie sie sind, jeder mit eigenem Abo-Budget.
- Vorteil: Er baut auf dem Laufenden auf. Lange Arbeit, etwa ein 30-Minuten-Render, blockiert den Chat nicht.
- Nachteil: Bis ein Arbeiter fertig ist, heißt es „läuft, ich melde mich“.

**B. Ein großer Agent, der alles selbst baut.** Verworfen. Lange Arbeit passt nicht in eine Chat-Runde. Die CLI
bricht einen stillen Werkzeugaufruf nach etwa 300 s ab. Die Budgets würden sich mischen, und die Arbeiter würden
doppelt gebaut.

**C. Wie heute, mehr Werkzeuge je Seite.** Verworfen. Der Chat bliebe an die offene Seite gebunden, und genau das
stört den Betreiber.

### 4.2 Unterbau: heutiger Weg statt Hermes (vom Betreiber bestätigt: „Okay.“)

Der Betreiber fragte, ob Hermes besser wäre, auch bei sauberer Firmentrennung. Antwort: nein.
- Hermes spricht Claude über den OpenAI-artigen Shim :8114 an. Der liefert keine echten Werkzeugaufrufe. Der
  Umweg `SHIM_TOOL_CALLS=1` (heute nur bei Rowboat :8121) baut Werkzeugaufrufe als Text nach, mit höchstens einer
  Korrekturrunde.
- Der Projektleiter benutzt MCP-Werkzeuge direkt in der Claude-CLI: Modell-Tür :8117, je Runde ein eigener
  Werkzeug-Server (`claw/chat_werkzeuge.py`). Für einen Agenten, der viele Werkzeuge bedient, ist das der
  zuverlässigere Weg.
- Was Hermes besser kann, also Gedächtnis und eigene Befehle, kommt als Merkzettel je Firma und `/`-Befehle dazu.

### 4.3 Werkzeuge: alle auf einmal oder in Paketen (meine Entscheidung, Betreiber widersprach nicht)

Mit rund 60 Werkzeugen auf einmal würde es meist klappen. Aber jede Runde würde länger und teurer, und der Agent
verwechselt ähnliche Werkzeuge leichter. Deshalb gibt es **Pakete**: Lesen gibt es immer und überall. Die Pakete zum
Handeln holt der Projektleiter je Bereich dazu, auch für einen anderen Bereich als den der offenen Seite (Abschnitt 6.3).

## 5. Bestand, auf dem gebaut wird (gelesen am 09.12.)

| Teil | Wo | Stand |
|---|---|---|
| Leiste und Seite | `api/oberflaeche/huelle.py` (`main { max-width: 80rem }` Z. 664; `.mit-chat` Grid mit Chat 22rem Z. 829; Block ab Z. 1110), `api/oberflaeche/assistent.py` (`leiste`, `OHNE_LEISTE`), `api/oberflaeche/chat_leiste.js` | Chat sitzt in `main` und damit innerhalb der 80rem-Grenze. |
| Verlauf und Warteschlange | `db/107_chat_bitten.sql`, `api/chat_bitten.py`, `chat/verteiler.py`, `chat/arbeiter_api.py` | ausgerollt (Chat Stufe 1) |
| Bereiche und Werkzeugsätze | `chat/bereiche.py` (`BEREICHE`, `SPERRLISTE`, `satz`), `chat/werkzeuge.py` | Werkzeuge nur `plan_lesen`, `plan_vorschlagen`, `marke_lesen`, dazu `uebergeben`; Übergabe an Marke gesperrt (`MARKE_HINWEIS`) |
| Werkzeug-Server je Runde | `claw/chat_werkzeuge.py` (`gebunden`, `werkzeuge`, `namen`) | Firma fest gebunden |
| Arbeiter der Bereichs-Bitten | `workers/bereich_arbeiter.py`, Faden in `workers/chat_worker.py` (:8134) | ausgerollt |
| Werkzeuge des Telegram-Agenten | `claw/werkzeuge.py` (59 Funktionen), Liste `claw/server.py`, Freigabeliste `claw/shim/marketing-mcp.json` | `reel_beauftragen`, `podcast_beauftragen` kosten |
| Befehle (Skills) | `claw/skills.py`, `skills/<name>/SKILL.md`, `metadata.vibemind.chats` bindet an einen Chat | live: `/marke_neu`, `newsletter-bild` |
| Websuche | eingebaute WebSearch der CLI über die Tür (`marketing_websuche`), Marken-Chat | live seit 20.10. |
| Werkbank (lange Videos) | `workers/werkbank_arbeiter.py` (Tür :8154, Budget `marketing-werkbank`), `api/werkbank.py` Pult-Wege `wunsch`, `urteil`, `nochmal-versuchen`, `szene/{nr}/wunsch`, `gliederung/wunsch` | Konzept aus Rowboat → erste Gliederung ohne Modell (`video_texte.gliederung_aus_konzept`) |
| Reels | `workers/video_claw.py` (Tür :8118, Budget `marketing-video`) | live |
| Konzepte in Rowboat | Rowboat-Ablage `knowledge/Konzepte/`, Format „videokonzept“ (`spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py`, byte-gleich nach sales-claw kopiert), Übergabe über `rowboat-auftraege` :8156 | nur Videokonzept |
| Git in Rowboat | `spaces/rowboat/deploy/headless/werkzeuge/server.py` (:8150): `github_repos`, `github_datei`, `github_commits` und weitere, Gitea, alles nur lesend | **keine Suche** über GitHub |
| GitHub-Integration in OpenFang | `vibemind-os/integrations/github.toml` (Remote-MCP `api.githubcopilot.com/mcp/`, `read_only_tools` mit `search_repositories`) | nur in OpenFang (PC :4200), nicht in Rowboat |
| YouTube in Sales | `spaces/sales-claw/sales-mcp/kanaele.py` Kanal `youtube` (Z. 93 ff.), Adapter in `kanal_adapter.py`, Tests `tests/test_kanal_youtube.py` | **nur Shorts** (hochkant/quadratisch, höchstens 3 min) aus Reels |
| YouTube-Felder der Werkbank | `api/oberflaeche/werkbank.py` (Titel, Beschreibung, Zeitmarken zum Kopieren) | kein Hochladen |
| Pflichtteil im Newsletter | `claw/bloecke_mjml.py::pflicht_fuss` (Z. 317 ff.); Werte `pflichtteil.impressum`, `vermittlerangaben`, `abmelde_hinweis` als Freitext, nur wörtlich belegt (`claw/einrichtung.py`) | ein zentrierter 11-px-Block |
| Kostenschalter | `api/oberflaeche/bestellen.py` (`SCHALTER_ENV = "MARKETING_BESTELLEN"`) | gilt nur in der Oberfläche, nicht für die Agenten-Werkzeuge |

Offene Punkte aus der Übergabe von Chat Stufe 1 (`mk-chat-uebergabe.md` Abschnitt 7, „Vor Stufe 2 zu lösen“), die
hier zuerst erledigt werden: Der Seitentitel geht ungequotet in den Auftrag ans Modell. Es gibt keinen Stopp-Weg.
Ein `bezug` kann ein Stück einer fremden Firma nennen. Eine Wiederholung nach abgelaufener Vergabe kann einen
Vorschlag doppelt anlegen.

## 6. Bauweise

### 6.1 Darstellung (Teil von Stufe 2)

Vom Betreiber: „Ja, wir wollen halt ganz den ganzen Screen verwenden.“ Mein Vorschlag, dem er nicht widersprach:
- Die Leiste sitzt rechts am Fensterrand und nutzt die volle Höhe. Die Grenze `main { max-width: 80rem }` fällt für
  Seiten mit Leiste weg.
- Der Chat wird mit dem Fenster breiter: von heute 22rem bis höchstens etwa 36rem, zum Beispiel über
  `clamp(22rem, 25vw, 36rem)`. Der Inhalt nimmt den Rest.
- Inhalte, die eine Lesebreite brauchen (Texte, Formulare), behalten ihre eigene `max-width`. Nur der Rahmen wird breit.
- Unter 1100 px und unter 768 px bleibt es wie heute.
- **Szenentitel kleiner** auf der Prüfseite der Werkbank (`.pruefen`, heute fett und vier Zeilen auf dem Bild).
  Vom Betreiber bestätigt („2 ja“).

Aufriss bei breitem Fenster:

```
| Menü 15rem | Inhalt (wächst mit, Texte mit eigener Lesebreite) | Chat clamp(22rem, 25vw, 36rem) |
```

### 6.2 Der Projektleiter

- **Ein Agent, ein Verlauf je Firma**, auf der vorhandenen Tabelle aus 107. Der Bereich der offenen Seite bleibt
  der Bezug (wo bin ich, worauf bezieht sich „das“). Er begrenzt aber nicht mehr, was der Projektleiter darf.
- **Lese-Werkzeuge überall:** Plan, Kampagnen, Newsletter-Entwürfe, Reels und Aufträge, Podcast-Folgen und Aufträge,
  Werke der Werkbank mit Gliederung, Szenen, Transkript und Abnahme-Stand, Marke, Konzepte aus Rowboat (nur lesen),
  Merkzettel, dazu „was wartet auf den Betreiber“ über alle Bereiche.
- **Auftrag, Stand, Rückfrage.** Jede Nachricht an einen Arbeiter ist ein Werkzeugaufruf und wartet nie auf das
  Ergebnis:
  - `…_auftrag(...)` legt einen Auftrag in der Datenbank an und antwortet sofort mit „angenommen, Nr. N“.
  - `auftrag_stand(N)` liefert „wartet / läuft / fertig / gescheitert / Rückfrage: …“.
  - `rueckfrage_antworten(N, text)` gibt die Antwort zurück an den Arbeiter.
  - **Keine Runden von selbst** (meine Entscheidung nach der Prüfung, dem Betreiber gesagt). Eine Rückfrage eines
    Arbeiters erscheint sofort als Zeile im Chat, ohne Modelllauf. Der Betreiber antwortet selbst oder sagt
    „beantworte du das“. Dann sucht der Projektleiter die Antwort in Konzept, Marke oder Merkzettel. Das schont das
    Abo und verhindert, dass sich Agenten im Kreis unterhalten. Selbstständiges Beantworten kommt später.
  - Höchstens drei Rückfrage-Runden je Auftrag (mein Wert). Danach geht der Auftrag an den Betreiber.
  - Wenn ein Auftrag fertig wird oder eine Rückfrage kommt, erscheint im Verlauf eine Zeile mit Knopf zur Seite.
    Der Punkt an der eingeklappten Leiste gibt es schon (`chat-punkt`).
- **Der Chat darf nie mehr als die Seite** (meine Entscheidung nach der Prüfung, dem Betreiber gesagt). Was auf
  einer Seite hinter dem Kostenschalter liegt, liegt im Chat auch dahinter. Zum Beispiel sind Newsletter-Runden im
  Editor frei (eine Abo-Runde ohne Schalter), „Nochmal“ und „Passt“ auf der Prüfseite der Werkbank aber nicht. Der
  Bauer prüft das je Werkzeug gegen die Seite.
- **Freies selbst, Kostendes nur vorbereitet:**
  - Alles, was frei ist (nach der Regel oben) und rückgängig zu machen ist, legt er selbst als Entwurf oder
    Vorschlag an.
  - Alles, was bestellt, Arbeit mit Kosten auslöst oder nach draußen geht, bereitet er vor. Der Betreiber drückt
    den Knopf, und nur bei `MARKETING_BESTELLEN=an`.
  - Die Werkzeuge mit Kosten aus `claw/werkzeuge.py` kommen nur über diesen Schalter in den Werkzeug-Server, nie
    direkt. `chat/bereiche.py::SPERRLISTE` bleibt die zweite Schranke.
- **Eigene Budget-Zeile** für den Projektleiter. Die Arbeiter behalten ihre eigenen.

### 6.3 Pakete (Werkzeugsätze)

`chat/bereiche.py` wird von „Werkzeuge nur auf seinen Seiten“ auf „Paket, das der Projektleiter holen kann“
umgestellt:
- Immer dabei sind Lesen über alle Bereiche, Merkzettel lesen, `paket_holen(bereich)` und `auftrag_stand` /
  `rueckfrage_antworten`.
- Das Paket des Bereichs der offenen Seite ist vorgeladen.
- `paket_holen` gilt für den Rest dieser Runde. Wie das technisch geht, entscheidet der Bauer (Abschnitt 10).
- Höchstens drei Pakete je Runde (mein Wert).

### 6.4 Befehle als festes Vorgehen

Je Bereich gibt es einen Skill unter `skills/<name>/SKILL.md`, an den Projektleiter gebunden
(`metadata.vibemind.chats`). Ein Befehl ist eine Schrittliste mit Prüfpunkten. Ohne Befehl wird normal gesprochen.

| Befehl | Schritte (Kurzform) | Schwierigkeit / Kosten |
|---|---|---|
| `/kampagne` | Ziel und Zeitraum klären → Plan lesen → Termine vorschlagen → Beiträge je Kanal anlegen | leicht, kostenlos |
| `/newsletter` | Thema und Konzept → Entwurf anlegen (Editor-Runde) → Bilder vorschlagen → Pflichtteil prüfen → Vorlage zur Prüfung | mittel, ohne Geld bis zum Versand (Abo-Runden) |
| `/reel` | Idee → Sprechertext → Auftrag vorbereiten → **Knopf des Betreibers** | leicht, kostet beim Bestellen |
| `/podcast` | Thema → Skript → Auftrag vorbereiten → **Knopf** | mittel, kostet Sprechzeit |
| `/video` | an die Firma übergebenes Konzept wählen → Stand der Werkbank → Gliederung: Wünsche → Szenen prüfen → Urteile je Clip **vormerken** → **Abgeben (Knopf)** → YouTube-Felder → Freigabe in Sales | schwer, kostet |

Konzepte sieht der Projektleiter **nur, wenn sie über Sales an die Firma übergeben wurden** (wie heute auf der
Werkbank, `video_uebergaben_fuer_marketing`). Er liest nicht direkt unter `knowledge/Konzepte/` und umgeht die
Entscheidung in Sales nie (meine Entscheidung nach der Prüfung, dem Betreiber gesagt).
| `/marke` | Unterlagen, Wissen, Webseite und Websuche absuchen → Abschnitte füllen → Rechtsangaben nur wörtlich belegt → Vorschlag zur Übernahme | mittel, Abo-Runden |

Die Websuche bekommt nur `/marke` (Wunsch des Betreibers: „Websearch muss enabled sein“), auf dem vorhandenen Weg
`marketing_websuche`.

### 6.5 Merkzettel je Firma

Eine neue Tabelle mit Firmenbezug. Die Lösch-Funktion `pult_mandant_loeschen` muss sie kennen, der Wächter-Test aus
104 verlangt das. Einträge sind kurz (zum Beispiel höchstens 300 Zeichen und 50 je Firma, meine Werte):
- Der Projektleiter liest sie in jeder Runde.
- Er kann einen Eintrag nur **vorschlagen**. Der Betreiber nimmt ihn an oder verwirft ihn.
- Der Betreiber sieht und ändert die Liste, zum Beispiel unter der Marke oder in der Leiste. Wo genau, entscheidet
  der Bauer.

### 6.6 Pflichtteil (Impressum) im Newsletter

Der Betreiber wollte einen „professionellen Vorschlag“. Vorschlag, mit Bild vor dem Bau zur Freigabe:

```
──────────────────────────────────────────────
  Firmenname · Straße 1 · 12345 Ort
  info@… · +49 … · www.…
  Vertreten durch … · Registergericht … HRB … · USt-ID …
  [Vermittlerangaben, falls vorhanden, eine Zeile]
  Impressum · Datenschutz · Abmelden
```

- Die Angaben stehen einzeln in der Marke statt als ein Freitext: Firmenname, Anschrift, Kontakt, Vertretung,
  Register, USt-ID, Link zum vollen Impressum, Link zur Datenschutzerklärung.
- Sie bleiben nur wörtlich belegt (`claw/einrichtung.py`) und werden nie direkt gespeichert.
- Für Marken, die noch den alten Freitext haben, bleibt der Freitext als Rückfall, aber geordnet: Zeilen mit „·“
  verbunden, Links als Linkzeile.
- Der Abmelde-Hinweis und `{abmeldelink}` funktionieren wie heute.
- Ob die Angaben rechtlich genügen, prüft der Betreiber. Der Entwurf ordnet nur, was die Marke belegt.

### 6.7 Roast-Kette (erster durchgehender Fall)

1. **GitHub-Suche in Rowboat** (Rowboat, nicht Marketing): Die GitHub-Integration wird gezielt in Rowboat
   eingetragen, als Remote-MCP wie `integrations/github.toml`. Nur Lese-Werkzeuge, mit eigenem fein granulierten
   Token, das nur lesen darf. Neue Werkzeuge kommen in die Freigabeliste `readOnlyMcpTools` der Kanäle, sonst gar
   nicht. Rowboat nicht an den ganzen OpenFang-Hub hängen: Der läuft am PC, Rowboat soll auch bei ausgeschaltetem PC
   laufen, und viele Hub-Werkzeuge steuern den PC.
2. **Konzept in Rowboat:** Der Betreiber erstellt es mit Rowboat, im vorhandenen Format „videokonzept“. Eine Vorlage
   „Roast“ als Notiz in Rowboat ist erlaubt (Bauer).
3. **Konzept → Werkbank:** gibt es schon (`rowboat-auftraege` :8156 → Sales prüft → Werkbank).
4. **Abnahme im Chat:** Stufe 4.
5. **Freigabe → YouTube lang (Sales):** Zuerst werden die Kanäle je Firma eingerichtet (Z4), dann wird der Kanal
   `youtube` in sales-claw auf lange Videos im Querformat erweitert. Titel, Beschreibung und Zeitmarken kommen aus der Werkbank. Die Sichtbarkeit bleibt
   `YOUTUBE_SICHTBARKEIT` (Vorgabe privat). Ob der YouTube-Zugang (Refresh-Token) eingetragen ist, ist nicht geprüft;
   das Eintragen macht der Betreiber über `scripts\youtube-oauth.cmd`.

**Hinweis an den Betreiber (gegeben):** Roasts fremder Repos öffentlich zu zeigen, kann Ärger mit deren Besitzern
bringen. Mit eigenen Repos ist man sicher.

## 7. Stufen

Jede Stufe ist ein eigener Zweig mit eigenem Ja zum Zusammenführen und zum Ausrollen. Reihenfolge nach Risiko und
Kosten. Was eine Stufe braucht, steht dabei.

**Stufe 2: Ganzer Bildschirm, und er sieht alles** (ohne Kosten, ohne Schreiben)
- 6.1 Darstellung und kleinere Szenentitel.
- Die vier offenen Punkte aus Stufe 1 (Abschnitt 5) lösen.
- Ein Agent statt Bereichsbindung, Lese-Werkzeuge über alle Bereiche, „was wartet auf mich“.
- Merkzettel lesen und vorschlagen (6.5), eine Migration.
- Fertig, wenn: Auf einer Seite des Bereichs X beantwortet der Chat eine Frage zu Bereich Y richtig. Er zeigt das
  Transkript einer Szene. Er nennt, was auf den Betreiber wartet. Bei 1920 px reicht die Leiste bis an den Rand. Und
  kein Werkzeug liefert Daten einer fremden Firma (Test mit zwei Firmen).

**Stufe 3: Aufträge und Freies selbst**
- Muster Auftrag/Stand/Rückfrage (6.2) mit Tabelle oder Spalten für Rückfragen. Ob das vorhandene Auftragsbuch
  `auftrag.auftraege` (096) oder eigene Spalten genommen werden, entscheidet der Bauer.
- Pakete (6.3).
- Plan-Termine und Kampagnen, Newsletter-Entwürfe (Editor-Runde), Reel-Ideen und Sprechertexte, Podcast-Themen und
  Skripte. Alles als Entwurf oder Vorschlag.
- Befehle `/kampagne`, `/newsletter` (6.4).
- Die heutigen Hinweise der Werkbank (`api.hinweis`) kommen als Zeilen im Chat an. Echte Rückfragen eines Arbeiters
  lernt zuerst die Werkbank in Stufe 4 (meine Entscheidung nach der Prüfung: Heute stellt kein Arbeiter Rückfragen).
- Fertig, wenn: Aus einem Satz entstehen Plan-Termine und ein Newsletter-Entwurf, und ein Hinweis der Werkbank
  erscheint im Chat.

**Stufe 4: Lange Videos führen** (abgestimmt mit der Sitzung „Lange Videos“, eigene Migration)
- Werkbank-Paket: Szenentext lesen, Wunsch zu Szene und Gliederung (vorhandene Pult-Wege `szene/{nr}/wunsch`,
  `gliederung/wunsch`, `v/{kennung}/wunsch`).
- **Urteile vormerken** (Betreiber: „a“). Heute ist ein Urteil schon die kostende Abgabe:
  `POST /v/{kennung}/urteil` ruft sofort `video_entscheiden`, und laut `api/oberflaeche/werkbank_abgabe.py` löst
  „Passt“ bezahlte Clips aus, „Nochmal“ einen Agentenlauf. Neu ist ein Speicherort für vorgemerkte Urteile je Clip
  (passt / nochmal mit Wunsch / noch offen) und ein Pult-Weg zum Vormerken, der nichts auslöst. Die Prüfseite zeigt
  vorgemerkte Urteile schon ausgefüllt. Ausgelöst wird erst mit „Abgeben“ durch den Betreiber, mit Kostenschalter.
  Ändert der Betreiber auf der Seite ein Urteil, gilt seins.
- Echte Rückfragen der Werkbank an den Projektleiter (Weg aus Stufe 3).
- Befehl `/video`.
- Fertig, wenn: „Szene 1 passt, Szene 4 nochmal, kürzer“ steht danach vorgemerkt auf der Prüfseite, nichts ist
  ausgelöst, und erst „Abgeben“ des Betreibers löst genau diese Urteile aus.

**Stufe 5: Was Geld kostet**
- Reel, Podcast, Bilder und Versand werden vom Projektleiter fertig vorbereitet. Im Chat erscheint ein Knopf, der
  nur bei `MARKETING_BESTELLEN=an` aktiv ist. `vm-chat.js` kann einen Knopf je Antwort. Ob der Knopf in der Leiste
  oder als Sprung auf die Seite kommt, entscheidet der Bauer. Ohne eigenen Klick des Betreibers wird nie bestellt.
- Befehle `/reel`, `/podcast`.
- Fertig, wenn: Mit Schalter aus ist ein Bestellen auf keinem Weg möglich. Mit Schalter an bestellt nur der Klick.

**Stufe 6: Marke über den Chat**
- Vorbedingung: Der Marken-Arbeiter erkennt eine Kennzeichnung „Auftrag vom Projektleiter“. Dann übernimmt er
  Rechtsangaben aus solchen Aufträgen nie, sondern nur aus wörtlich belegten Unterlagen oder Worten des Betreibers.
  Erst danach wird `MARKE_HINWEIS` gelöst.
- Befehl `/marke` mit Websuche (6.4).

**Zusatzteile, unabhängig von den Stufen**
- **Z1 Pflichtteil im Newsletter** (6.6): erst ein Bild zur Freigabe, dann bauen. Braucht neue Felder in der Marke.
- **Z2 GitHub in Rowboat** (6.7 Schritt 1): Rowboat-Seite, VM, eigener Token durch den Betreiber.
- **Z4 Kanäle je Firma in Sales** (vor Z3): Heute gelten die Kanäle in `sales-claw/sales-mcp/kanaele.py` für
  alle Firmen gleich, es gibt zum Beispiel genau einen `YOUTUBE_CHANNEL_ID`. Neu wird jeder Kanal je Firma
  eingerichtet. Eine Firma ohne eigenen Kanal kann dort nicht veröffentlichen. Die Freigabe bleibt in Sales.
- **Z3 YouTube lang in Sales** (6.7 Schritt 5): sales-claw, erst nach Z4.
- **Roast-Kette Ende zu Ende** nach Stufe 4, Z2, Z4 und Z3, als Abnahme des Ganzen. Mit eigenem Ja zu jedem Abo-Lauf
  und zum ersten echten Upload, Sichtbarkeit privat.

## 8. Geteilte Dateien und Abstimmung

- `huelle.py` und `assistent.py` sind von vielen Sitzungen berührt. Der CSS-Block der Leiste steht am Ende von `STIL`.
- `chat/bereiche.py`, `claw/chat_werkzeuge.py`, `workers/bereich_arbeiter.py` gehören zum Chat.
- `api/werkbank.py`, `api/oberflaeche/werkbank_abgabe.py` und `workers/werkbank_arbeiter.py` gehören den langen
  Videos. Stufe 4 braucht dort einen neuen Weg zum Vormerken, eine Migration und Rückfragen im Arbeiter. Vor dem Bau
  wird das mit der Sitzung „Lange Videos“ abgestimmt.
- `marken_arbeiter.py` und `claw/einrichtung.py` gehören der Marke (Stufe 6, Z1).
- sales-claw (Z3) und Rowboat (Z2) haben eigene Besitzer und eigene Ausrollwege.

## 9. Entscheidungen nach der Prüfung (Builder-Check 09.12.)

Vom Betreiber:
1. Abnahme im Chat: Urteile vormerken, „Abgeben“ drückt er selbst („a“). Siehe Stufe 4.
2. „Titel kleiner“ meint den Szenentitel auf der Prüfseite („2 ja“).
3. Kanäle bleiben in Sales und werden je Firma eingerichtet. Kein Umzug nach OpenFang. Vom Betreiber gefragt („Können
   wir die alle nach OpenFang migrieren?“), mit Begründung abgeraten, er widersprach nicht:
   - OpenFang-Kanäle (rund 45 Anschlüsse in `openfang/crates/openfang-channels`) sind für Gespräche eines Agenten
     auf einer Plattform gedacht.
   - Die Kanäle in Sales sind zum Veröffentlichen mit Freigabe durch einen angemeldeten Menschen, Prüfung, Takt und
     Verlauf.
   - Kanäle bleiben in Sales, Entscheidungen vom 12.09. („Sales einziger Versandweg“) und vom 04.12. („nach außen in
     Sales, OpenFang nur intern“).
   - Die OpenFang-Anschlüsse dürfen als Vorlage dienen, wenn Sales eine neue Plattform bekommt (zum Beispiel LinkedIn
     oder Reddit), dann mit der Freigabe von Sales. Das ist ein eigener späterer Punkt.

Von mir (dem Betreiber gesagt, er widersprach nicht): Der Chat darf nie mehr als die Seite (6.2). Keine Runden von
selbst (6.2). Echte Rückfragen zuerst in der Werkbank (Stufe 3/4). Konzepte nur über die Übergabe von Sales (6.4).

## 10. Dem Bauer überlassen

- Technik von `paket_holen`. Zum Beispiel: Alle Pakete stehen im Werkzeug-Server, aber Werkzeuge außerhalb geholter
  Pakete lehnen ab. Oder der Werkzeug-Server meldet die geänderte Liste.
- Tabelle oder Spalten für Rückfragen; Nutzung des Auftragsbuchs 096.
- Genaue Breiten und Bruchpunkte der Leiste, solange 6.1 gilt.
- Ort der Merkzettel-Ansicht.
- Wortlaut der Befehle, solange die Schritte aus 6.4 gelten.
- Wie die Werkzeuge mit Kosten aus `claw/werkzeuge.py` in den Werkzeug-Server kommen, solange Schalter und Knopf
  gelten.

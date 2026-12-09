# Marketing: ein gemeinsamer Chat auf allen Seiten (Entwurf, 08.12.2026)

Bereich: Marketing-Oberfläche, `/oberflaeche/...` (`spaces/marketing/api/oberflaeche/`), Chat-Dienst
(`spaces/marketing/workers/chat_worker.py`), Agent-Werkzeuge (`spaces/marketing/claw/`). Zweig `cc/mk-chat`.
Mit dem Betreiber am 08.12.2026 Frage für Frage abgestimmt. Reservierte Migrationsnummer: 107.

## Warum

Heute gibt es in der Marketing-Oberfläche zwei getrennte Chats: den Marken-Assistenten als Leiste rechts auf der
Markenseite (Verlauf je Firma) und den Newsletter-Assistenten fest im Editor (Verlauf je Entwurf). Kampagnenplan,
Reels, Podcast und Lange Videos haben keinen Chat. Der allgemeine Marketing-Agent mit seinen 41 Werkzeugen ist in
der Oberfläche nicht angeschlossen. Der Betreiber will ein Chatfenster für alles, mit einem Verlauf je Firma, und
er denkt dabei an Sprache zuerst: Er spricht, der Chat tut das Passende zur offenen Seite.

Vorgabe der Koordination (vom Betreiber bestätigt): Dahinter steht kein Agent mit allen Werkzeugen, sondern je
Bereich ein eigener Werkzeugsatz, gewählt nach der offenen Seite, plus ein kleiner fester Satz (Plan lesen, Marke
lesen, an einen anderen Bereich übergeben). Bereichsübergreifende Wünsche laufen als Übergabe.

## Ziele (vom Betreiber entschieden)

1. **Platz:** Leiste rechts auf jeder Seite der Oberfläche, ein- und ausklappbar. Der Zustand bleibt beim
   Seitenwechsel erhalten.
2. **Verlauf:** ein durchgehender Verlauf je Firma. An jeder Bitte steht ein kleines Etikett, wo sie gestellt
   wurde (zum Beispiel „Plan“, „Marke“, „Newsletter · Titel des Entwurfs“).
3. **Seitenbezug:** Oben in der Leiste steht „Hier: Bereich · offenes Stück“. „Das hier“ in einer Bitte meint den
   offenen Entwurf, den Monat im Plan, die offene Kampagne oder das offene Video.
4. **Übergabe:** Gehört ein Wunsch in einen anderen Bereich, legt der Chat dort sofort einen Vorschlag oder
   Auftrag an, sagt das in einem Satz und zeigt einen Knopf dorthin. Gültig wird ein Vorschlag erst, wenn der
   Betreiber ihn auf der Seite annimmt. Der Chat wechselt die Seite nicht von selbst.
5. **Editor:** Auch im Newsletter-Editor steht nur noch die Leiste; das eingebaute Chatfeld des Editors fällt
   dort weg. Reihenfolge: zuletzt (Stufe 3).
6. **Dateien:** Büroklammer und Hereinziehen auf jeder Seite. Der Bereich entscheidet, was er mit einer Datei tut,
   und sagt es, wenn er mit ihr nichts anfangen kann.
7. **Kostenpflichtiges:** Der Chat bestellt nie selbst. Er bereitet vor und nennt, was er bestellen würde.
   Bestellt wird mit einem klaren „Ja, bestellen“ (gesprochen oder getippt) oder mit dem Knopf, und nur bei
   eingeschaltetem Kosten-Schalter (`MARKETING_BESTELLEN`).
8. **Sprache:** Ein gesprochener Satz kommt über die Sprache der App in denselben Verlauf wie Getipptes.
9. **Reihenfolge:** erst das Grundgerüst mit der Marke, dann die anderen Seiten samt Bestellen mit Ja, Dateien
   und Sprache, zuletzt der Editor.

Vorschläge dieser Sitzung, vom Betreiber nicht beanstandet:

- Im Editor bleibt alles, was das eingebaute Feld heute kann: mehrere Bitten gleichzeitig, Stoppen mit Behalten
  oder Verwerfen, Rückgängig, Dateien, der angeklickte Block als Bezug, der Zwischenstand im Bild.
- Stoppen und Rückgängig gibt es in der Leiste überall dort, wo ein Bereich sie anbietet.
- Man kann senden, während noch eine Antwort läuft; Bitten reihen sich je Bereich ein.
- Der bisherige Verlauf der Marke und der Entwürfe erscheint im gemeinsamen Verlauf.

## Nicht-Ziele

- Kein eigenes Mikrofon in der Leiste und keine Sprachausgabe. Das Zuleiten gesprochener Sätze aus der App und
  das Vorlesen gehören der Hülle; diese Arbeit liefert nur den Eingang am Chat.
- Der Editor in Sales behält sein eingebautes Chatfeld.
- Die ältere Sales-Oberfläche, der Telegram-Weg des Marketing-Agenten und der Video-Claw bleiben unberührt.
- Kein Umbau der Regeln der Bereiche (Markenvorschläge, Fassungen im Editor, Abnahmen in der Werkbank).
- Kein neuer Weg nach draußen. Hinaus geht weiterhin nur, was Sales freigibt.

## Was auf keinen Fall passieren darf

- Der Chat löst etwas Kostenpflichtiges aus, ohne dass fester Code das Ja geprüft hat, oder bei
  ausgeschaltetem Kosten-Schalter. Das Modell selbst hat kein bestellendes Werkzeug.
- Eine Bitte wirkt auf eine andere Firma als die gewählte. Die Firma legt der Server fest, nie das Modell.
- Rechtsangaben der Marke werden ohne wörtlichen Beleg übernommen oder direkt gespeichert.
- Der Chat erledigt die Arbeit eines anderen Bereichs selbst, statt zu übergeben.
- Ein Werkzeug eines Bereichs ist auf einer fremden Seite verfügbar (außer dem festen Lese-Satz).
- Der Rückgängig-Weg oder die parallelen Runden des Editors gehen beim Umzug verloren.
- Namen, Kunden, Marken, Adressen oder echte Texte landen in Code, Tests oder Commits (öffentliches Repo).

## Bestand, auf dem das aufsetzt

- `oberflaeche/assistent.py`: Leiste mit `<vm-chat>` für den Faden `marke` (`FAEDEN = ("marke",)`), Wege
  `/oberflaeche/chat/{faden}` (senden), `/oberflaeche/chat/{faden}.json` (Stand), Skripte `vm-chat.js` und
  `chat_leiste.js`. Skript erlaubt nur eine Seite mit Leiste (`Kontext.skript`).
- `spaces/coding/seite/vm-chat.js`: das gemeinsame Chatfenster, auch vom Coding- und Portfolio-Space benutzt.
- Marken-Runden: Tabelle `marketing.marken_auftraege` je Firma, ein laufender Auftrag je Firma, eigener Platz im
  Chat-Dienst (`workers/marken_arbeiter.py`). Das Modell antwortet mit JSON, der Arbeiter prüft und wendet an.
- Editor-Runden: Tabelle `marketing.chat_auftraege` je Entwurf, drei Plätze, bis zu drei Runden je Entwurf
  gleichzeitig, Rückgängig über `fassung_vorher`. Das Editor-Paket (`oberflaeche/editor_paket/editor.js`) kommt
  fertig gebaut aus sales-claw (`editor/`), `anpassen.py` biegt nur Adressen um.
- Modellaufruf: Arbeiter am PC → `MARKETING_CHAT_LLM_URL` → `claw/shim/marketing_shim.py` → `claude -p` über das
  Abo, heute immer mit `marketing_ohne_werkzeuge`.
- Agent-Werkzeuge: `claw/werkzeuge.py`, Tupel `WERKZEUGE` in `claw/server.py`, als MCP-Sidecar für den
  Telegram-Agenten. Sie nehmen die Firma als freien Parameter (Vorgabe im Code), `kampagnen_offen` kennt gar keine
  Firma, `reel_beauftragen` und `podcast_beauftragen` bestellen ohne Kosten-Schalter. Ein Werkzeug „Marke lesen“
  gibt es nicht.

Genauer Befund: Notiz `mk-chat-bestand.md` im Notizordner der Koordination.

## Wege, die geprüft wurden

1. **Verlaufsbuch über den bestehenden Assistenten, neuer Platz für die übrigen Bereiche (gewählt).** Marke und
   Editor behalten ihre Tabellen, Arbeiter und Regeln. Eine Lesesicht führt alle Runden einer Firma zu einem
   Verlauf zusammen. Bereiche ohne eigenen Assistenten bekommen einen gemeinsamen neuen Platz im Chat-Dienst, der
   je Bitte nur den Werkzeugsatz des Bereichs lädt. Wenig Eingriff in Dateien der vier Themen-Sitzungen, die
   bewährten Schranken bleiben, es lässt sich in Stufen ausrollen.
2. **Ein neuer Auftragstisch für alles.** Marke und Editor ziehen in eine gemeinsame Tabelle und einen
   gemeinsamen Arbeiter um. Sauberer im Endbild, reißt aber Sperren, Fassungen und Rechtsregeln auf, die heute
   in den Datenbankfunktionen sitzen, und kollidiert mit der Arbeit der Marken-Sitzung. Verworfen.
3. **Ein Agent mit allen Werkzeugen.** Vom Betreiber ausgeschlossen: zu viele Werkzeuge in einem Kopf, keine
   Trennung der Regeln je Bereich.
4. **Vorab-Verteiler mit eigenem Modellaufruf**, der vor jeder Bitte die Absicht bestimmt. Verworfen: ein
   zusätzlicher Aufruf je Bitte macht jede Antwort langsamer, was bei Sprache stört. Stattdessen wählt die Seite
   den Bereich, und der Bereich übergibt selbst, wenn der Wunsch nicht seiner ist.

## Aufbau

### 1. Bereiche melden sich an (`spaces/marketing/chat/bereiche.py`, neu)

Ein neues Paket `spaces/marketing/chat/` liegt neben `api/`, `claw/` und `workers/`, weil Oberfläche, Chat-Dienst
und Werkzeug-Server es alle brauchen. Dort steht die eine Liste der Bereiche:

```python
@dataclass(frozen=True)
class Bereich:
    name: str                          # "plan", "marke", "newsletter", "reels", "podcast", "werkbank", "allgemein"
    titel: dict[str, str]              # {"de": "Kampagnenplan", "en": "Campaign plan"}
    platz: str = "bereich"             # "bereich" (neuer Platz mit Werkzeugen) | "marke" | "newsletter"
    werkzeuge: tuple[Callable, ...] = ()   # nur auf Seiten dieses Bereichs
    fest: tuple[Callable, ...] = ()        # Lese-Werkzeuge, die jede Seite bekommt
    hinweis: str = ""                  # zwei, drei Sätze für den Auftrag an das Modell: wofür der Bereich da ist
    dateien: tuple[str, ...] = ()      # Dateiarten, die der Bereich annimmt ("bild", "dokument"); leer = keine
    seite: Callable[[dict], str] | None = None   # Adresse der Seite zu einem Bezug (für den Knopf „dort ansehen“)

BEREICHE: dict[str, Bereich]           # die Anmeldung; je Themen-Sitzung ein Eintrag
```

Regeln für ein Werkzeug im Chat:

- Es hat einen Parameter `firma: str` (Stelle egal, wie in `claw/werkzeuge.py` heute). Der Werkzeug-Server bindet
  ihn fest an die Firma der Bitte und nimmt ihn aus der Beschreibung, die das Modell sieht; das Modell setzt ihn
  nicht. Ein Werkzeug ohne diesen Parameter kommt nicht in einen Satz (ein Test hält das fest).
- Es liest, oder es legt einen Vorschlag oder einen Auftrag an, der auf ein Ja auf der Seite wartet. Es bestellt
  nicht, versendet nicht, nimmt nichts ab und löscht nicht.
- Es gibt ein `dict` mit `ok` zurück wie die Werkzeuge in `claw/werkzeuge.py`; legt es etwas an, nennt es
  `angelegt: {"bereich": ..., "bezug": {...}}`, daraus baut der Chat den Knopf „dort ansehen“.

Der feste Satz für jede Seite: alle `fest`-Werkzeuge aller Bereiche (mindestens `plan_lesen`, `marke_lesen`) und
`uebergeben(bereich, bitte)`.

### 2. Seitenbezug (`oberflaeche/huelle.py`, `Kontext`)

`Kontext` bekommt ein Feld `chat: dict | None`. Eine Seite setzt es in `bauen`:

```python
k.chat = {"bereich": "plan", "monat": "2027-05", "titel": "Mai 2027"}
k.chat = {"bereich": "newsletter", "inhalt": "<uuid>", "titel": "<Titel des Entwurfs>"}
```

Setzt sie nichts, gilt der Bereich des Menüpunkts ohne Stück. Erlaubte Schlüssel: `bereich` (Pflicht), `titel`
(Anzeige, höchstens 80 Zeichen) und höchstens ein Stück aus `monat`, `kampagne`, `inhalt`, `video`, `folge`,
`werk`. Der Server prüft Form und Länge; ob das Stück zur Firma gehört, prüfen die Werkzeuge beim Zugriff.
`huelle.seite` hängt die Leiste an jede Seite, die eine Firma hat, und gibt den Bezug als Daten-Attribut mit.

### 3. Die Leiste (`oberflaeche/assistent.py`, `chat_leiste.js`)

- Eine Leiste statt Fäden: Wege `/oberflaeche/chat` (senden), `/oberflaeche/chat.json` (Stand),
  `/oberflaeche/chat/stopp`, später `/oberflaeche/chat/anhang` und `/oberflaeche/chat/bestellen`. Die alten Wege
  `/oberflaeche/chat/marke...` bleiben als dünne Weiterleitung auf die neuen, bis die Marken-Sitzung ihre Seite
  umgestellt hat.
- Kopfzeile „Hier: …“ aus dem Bezug; Etikett je Bitte aus dem Verlauf; Knopf zum Ein- und Ausklappen, Zustand im
  `localStorage` der Seite. Eingeklappt bleibt ein schmaler Streifen mit dem Knopf und einem Punkt, wenn eine
  Antwort läuft oder neu ist.
- Senden sperrt das Feld nicht: Die Bitte erscheint sofort als „angenommen“, die Leiste liest den Stand alle
  3 Sekunden und zeichnet nur neu, wenn sich etwas geändert hat. Nach einem Seitenwechsel läuft das von selbst
  weiter, weil der Stand vom Server kommt.
- `vm-chat.js` wird nicht umgebaut (gemeinsame Datei dreier Spaces). `chat_leiste.js` ergänzt Etikett, weitere
  Knöpfe und die Anhang-Zeile im DOM der Leiste über die festen Klassen `vm-chat-*`. Wunsch an die Besitzerin der
  Datei über die Koordination: `etikett` und `knoepfe` als Felder eines Paars aufnehmen; kommt das, entfällt die
  Ergänzung.
- Skript von der eigenen Adresse ist damit auf allen Seiten der Oberfläche erlaubt (`script-src 'self'`,
  `connect-src 'self'`), nicht mehr nur auf der Markenseite. Inline-Skript bleibt verboten.
- In einer laufenden Einrichtung einer neuen Marke zeigt die Leiste wie heute nur den Faden dieser Einrichtung.

### 4. Der Verteiler (`spaces/marketing/chat/verteiler.py`, neu)

`annehmen(firma, bezug, nachricht, quelle, anhaenge) -> Kennung der Runde`:

1. Bezug prüfen, Bereich bestimmen (`BEREICHE[bezug["bereich"]]`, unbekannt → `allgemein`).
2. Steht für die Firma eine vorbereitete Bestellung als jüngste Antwort und ist die Nachricht ein klares Ja,
   läuft der Bestellweg (Abschnitt 7) und keine Runde. Jede andere Nachricht lässt die Vorbereitung verfallen.
3. Nach `platz` anlegen:
   - `marke`: wie heute `marke_chat` (Tabelle `marken_auftraege`). Arbeitet der Marken-Assistent für die Firma
     schon (die Datenbank lässt je Firma nur einen Auftrag zu, 066/086), wird die Bitte nicht abgelehnt: sie
     kommt als wartende Zeile mit `ziel = 'marke'` in `chat_bitten`, und der Platz „bereich“ reicht sie nach,
     sobald die Marke frei ist (Ergebnis: Kennung der Marken-Runde an der Zeile, die Zeile selbst gilt dann als
     weitergereicht und erscheint im Verlauf nicht doppelt). An den Regeln der Marke ändert sich nichts.
   - `newsletter` mit `inhalt` (ab Stufe 2): wie heute `chat_anlegen` (Tabelle `chat_auftraege`). Vorher prüft
     der Verteiler, dass der Entwurf zur gewählten Firma gehört; `pult_chat_senden` kennt keine Firma.
   - sonst: eine Zeile in `marketing.chat_bitten` (neu).
4. Kennung zurückgeben: `"<quelle der runde>:<id>"`, also `marke:…`, `newsletter:…` oder `bitte:…`.

Befehle mit `/` nimmt die Leiste weiter nicht an.

Die Grenze „eine laufende, fünf wartende“ gilt je Firma über alle Zeilen in `chat_bitten`. Die Grenzen der Marke
und des Editors bleiben daneben, wie sie sind.

**Entwurfsseiten bis Stufe 3.** `/oberflaeche/entwuerfe/{iid}` hat heute einen Assistenten ohne Skript
(`assistent.abschnitt`, Formular mit Stopp und Rückgängig). In Stufe 1 bleibt dieses Formular, und die Leiste hat
dort nur den festen Satz und die Übergabe; eine Bitte in der Leiste ändert den Entwurf noch nicht. In Stufe 2
übernimmt die Leiste (Runde zum offenen Entwurf, Stoppen und Rückgängig als Knöpfe an der Runde über die
vorhandenen Wege), und das Formular entfällt. Die eigentliche Editor-Seite baut ihr HTML selbst und bleibt bis
Stufe 3 ohne Leiste, mit ihrem eingebauten Feld; ihre Runden stehen trotzdem im gemeinsamen Verlauf.

### 5. Verlaufsbuch und neuer Platz (Migration 107, `api/chat_bitten.py`, `workers/bereich_arbeiter.py`)

**Tabelle `marketing.chat_bitten`**: `id`, `mandant` (→ `mandanten`), `bereich`, `bezug jsonb`, `quelle`
(`leiste` | `sprache` | `uebergabe`), `eltern text` (Kennung der Runde, die übergeben hat), `ziel` (leer oder
`marke`: wartet auf den Marken-Assistenten), `weitergereicht text` (Kennung der Marken-Runde), `fremdtext
boolean`, `nachricht` (≤ 2000),
`anhaenge jsonb`, `status` (`wartet` | `offen` | `in_arbeit` | `fertig` | `fehler`), `antwort`, `hinweise jsonb`,
`angelegt jsonb` (was die Runde in Bereichen angelegt hat, für die Knöpfe), `bestellung jsonb` (Abschnitt 7),
`stopp`, `versuche`, `vergeben_bis`, `erstellt_am`, `fertig_am`. Kein Titel und kein Text in Logzeilen.
**Löschen einer Firma.** Die Tabelle hat einen Firmenbezug, also muss `marketing.pult_mandant_loeschen` sie
kennen. Festlegung der Koordination vom 08.12.2026: 107 zieht die Funktion selbst nach.

- Die Funktion wird immer als ganzer Rumpf neu angelegt, und eingespielt wird nach Nummer: die höchste Nummer
  gewinnt. Die Reihenfolge beim Zusammenführen und Einspielen ist fest 104, dann 107, dann 108.
- 107 trägt deshalb die volle Funktion: den Rumpf aus 104 der Marken-Sitzung (Zweig `cc/mk-marke`; dort kommen
  `video_werke`, `video_szenen`, `video_vorschlaege` und `video_hf_clips` dazu) plus Löschen und Zählen von
  `chat_bitten`. Nicht auf 095 aufsetzen, sonst fallen die Video-Tabellen wieder heraus.
- Ohne das blieben nach dem Löschen einer Marke Zeilen in `chat_bitten` liegen, bis 108 kommt: die Funktion
  schaltet die Fremdschlüssel für den Lauf ab (`session_replication_role = replica`), ein `ON DELETE CASCADE`
  griffe also nicht.
- Eine Bitte im Stand `in_arbeit` sperrt das Löschen wie die anderen laufenden Aufträge, mit derselben Meldung
  („Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen“). Wartende und offene Bitten sperren nicht;
  sie werden mit der Firma gelöscht.
- 104 gibt es noch nicht (die Marken-Sitzung wartet auf das Ja des Betreibers). Bis dahin entsteht 107 ohne die
  Funktion, und der offene Teil steht als Vermerk in der Migration und in der Übergabe. Der Zweig ist erst
  zusammenführbar, wenn die Funktion in 107 steht.
- Die Marken-Sitzung baut mit 104 einen Wächter-Test: die höchste Migration, die die Funktion anlegt, muss jede
  Tabelle mit Firmenbezug nennen. 107 muss ihn bestehen; der Test wird nicht gelockert.
- Dreht sich die Reihenfolge, weil das Grundgerüst vor Stufe 1 der Marke fertig ist, geht eine Meldung an die
  Koordination; sie vergibt dann die Nummern neu, statt dass 104 nach 107 eingespielt wird.

**Funktionen** (Stil und Schranken wie 066/067, `REVOKE ALL ... FROM PUBLIC`):
`chat_bitte_anlegen` (je Firma höchstens eine laufende und fünf wartende Bitte), `chat_bitte_naechster`
(`FOR UPDATE SKIP LOCKED`), `chat_bitte_fertig`, `chat_bitte_stoppen`, `chat_verlauf(p_mandant, p_limit)`.
Nicht abgeholte Bitten (PC aus) und abgelaufene Vergaben räumt wie in 067 das Lesen ab (`chat_verlauf` und
`chat_bitte_anlegen` rufen das Aufräumen), nicht `naechster`: sonst griffe es bei ausgeschaltetem PC nie und bei
belegtem Platz zu früh. Eine wartende Bitte hinter einer laufenden gilt nicht als „nicht abgeholt“.

**`chat_verlauf`** liefert einen Verlauf aus drei Quellen, neueste zuletzt, je Zeile dieselben Felder
(`kennung`, `bereich`, `bezug`, `quelle`, `nachricht`, `antwort`, `hinweise`, `status`, `angelegt`, `eltern`,
`kann` (Liste aus `stoppen`, `rueckgaengig`), `erstellt_am`):

- `marken_auftraege` der Firma mit `art = 'chat'` → Bereich `marke`
- `chat_auftraege` mit `art = 'chat'` über `inhalte.mandant` → Bereich `newsletter`, Bezug mit `inhalt` und Titel
- `chat_bitten` der Firma

Damit ist der bisherige Verlauf ohne Umkopieren sichtbar, und Runden, die bis Stufe 3 noch im Editor selbst
gestellt werden, erscheinen ebenfalls.

**Platz „bereich“ im Chat-Dienst**: ein neuer Faden in `chat_worker.main()` (eine Zeile dort, die Logik in
`workers/bereich_arbeiter.py`), ein Platz, also eine Bitte zur Zeit über alle Firmen. Ablauf einer Runde:

1. Bitte holen, Auftrag an das Modell bauen: Regeln des Chats, `hinweis` des Bereichs, Seitenbezug, die letzten
   Runden der Firma aus `chat_verlauf` (gekürzt), die Bitte.
2. Modell über dieselbe Tür wie heute aufrufen (`MARKETING_CHAT_LLM_URL`, Budget `marketing-chat`, heute 500
   Aufrufe am Tag; eine Übergabe kostet zwei), aber mit dem neuen Feld `marketing_chat = {firma, bereich, bezug,
   bitte}` statt `marketing_ohne_werkzeuge`. Der Arbeiter hat dafür einen eigenen Aufruf; `frage_strom` im
   Chat-Dienst setzt `marketing_ohne_werkzeuge` fest und bleibt unverändert.
3. Antworttext, Hinweise und die Liste `angelegt` speichern.

**Werkzeug-Server je Runde** (`claw/chat_werkzeuge.py`, neu; kleine Ergänzung in `claw/shim/marketing_shim.py`):
Bei `marketing_chat` startet die Tür für genau diesen Aufruf einen eigenen Werkzeug-Server (stdio, wie es die
Tür für einen anderen Verbraucher schon tut) mit Firma, Bereich, Bezug und Bitte in der Umgebung. Der Server
meldet nur `BEREICHE[bereich].werkzeuge`, den festen Satz und `uebergeben` an, jeweils mit fest gebundener Firma.
Eingebaute Werkzeuge der Kommandozeile bleiben aus, erlaubt sind nur die Namen dieses Servers. Was ein Werkzeug
anlegt, schreibt der Server zur Bitte (`angelegt`), nicht das Modell.

Wichtig an der Tür: Ohne `marketing_ohne_werkzeuge` lädt sie heute die ganze Werkzeugliste des Telegram-Agenten
aus `SHIM_EXTRA_MCP_CONFIG` (samt `reel_beauftragen` und `versand_beauftragen`). Bei `marketing_chat` darf diese
Liste nicht geladen werden: der Aufruf bekommt genau einen Server (den je Runde) und sonst nichts. Ein Test an
der Tür prüft die Befehlszeile für diesen Fall. Fehlt eines der vier Felder oder ist der Bereich unbekannt, lehnt
die Tür ab, statt mit der großen Liste zu laufen.

Schlüssel: Der Server je Runde liest über die Agent-Wege der Marketing-API wie die Werkzeuge in
`claw/werkzeuge.py`. `angelegt` und Übergaben schreibt er über den Arbeiter-Teil von `api/chat_bitten.py`, mit
dem Arbeiter-Schlüssel und nur zur Bitte aus seiner Umgebung. Den Pult-Schlüssel bekommt er nicht.

`marke_lesen` bekommt einen eigenen schmalen Lese-Weg in der Marketing-API (Agent-Schlüssel, Firma Pflicht): nur
das geltende Profil (Farben, Schriften, Stimme, Abschnitte), ohne Verlauf, ohne offenen Vorschlag, ohne
Pflichtangaben, und ohne das Aufräumen, das `marke_stand` beim Lesen mitmacht.

**Fremder Text.** Eine Runde, die fremden Text gelesen hat (Datei an der Bitte, Webseite oder Unterlage im
Marken-Faden), trägt `fremdtext = true`, und eine Übergabe vererbt das an die Zielrunde. Eine solche Runde darf
lesen und Vorschläge anlegen (die warten ohnehin auf ein Ja auf der Seite), aber keine Bestellung vorbereiten:
`bestellung_vorbereiten` ist für sie nicht angemeldet. Mehr Schranke braucht es nicht, weil kein Werkzeug des
Chats bestellt, versendet, abnimmt oder löscht und die Firma fest gebunden ist.

### 6. Übergabe

`uebergeben(bereich, bitte)` legt eine neue Zeile in `chat_bitten` für den Zielbereich an (`quelle =
'uebergabe'`, `eltern` = laufende Runde, Bezug nur `{"bereich": ziel}`), höchstens eine je Runde und nie aus einer
Runde, die selbst eine Übergabe ist. Die Zielrunde läuft auf dem Platz „bereich“ mit dem Werkzeugsatz des Ziels,
legt dort den Vorschlag an und antwortet mit dem Knopf „Im Plan ansehen“. Die Leiste zeigt sie eingerückt unter
der Bitte, von der sie kommt.

Ziel `marke` oder `newsletter`: der Verteiler legt stattdessen eine Runde beim Marken- bzw. Newsletter-Assistenten
an (für `newsletter` nur mit einem genannten Entwurf; sonst sagt der Chat, dass er einen Entwurf braucht, und
verweist auf die Newsletter-Seite).

Die Assistenten für Marke und Newsletter haben keine Werkzeuge; sie bekommen ein zusätzliches Antwortfeld
`uebergabe: {"bereich": ..., "bitte": ...}`, das ihr Arbeiter an den Verteiler weiterreicht. Das ist eine kleine,
anfügende Änderung in `claw/marken_prompt.py` / `workers/marken_arbeiter.py` (Stufe 1, mit der Marken-Sitzung
abgestimmt) und in `claw/agent_prompt.py` / `workers/chat_worker.py` (Stufe 3).

### 7. Kostenpflichtiges: vorbereiten, dann Ja (Stufe 2)

- Werkzeug `bestellung_vorbereiten(art, felder)` in den Sätzen `reels` und `podcast` (später `werkbank` für
  Abnahmen und `teilen` für den Versandauftrag an Sales). Es prüft die Felder mit denselben Regeln wie das
  Formular in `oberflaeche/bestellen.py` und schreibt sie als `bestellung = {art, felder, stand: 'vorbereitet'}`
  zur Bitte. Es bestellt nicht.
- Die Antwort nennt, was bestellt würde. Die Leiste zeigt dazu den Knopf „Ja, bestellen“.
- Das Ja prüft fester Code im Verteiler, nicht das Modell: Es gilt nur als die nächste Nachricht derselben Firma
  nach dieser Antwort, nur als ganze Nachricht nach einer festen Liste (deutsch und englisch, zum Beispiel „ja,
  bestellen“, „ja bitte bestellen“, „yes, order“), nie als Teil eines längeren Satzes. Der Knopf schickt die
  Kennung der Bitte mit CSRF-Marke an `/oberflaeche/chat/bestellen`.
- Bestellt wird über dieselbe Funktion wie das Formular, also mit denselben Prüfungen und nur bei
  `MARKETING_BESTELLEN=an`. Ist der Schalter aus, sagt der Chat das und bestellt nicht.
- Eine Vorbereitung wird höchstens einmal eingelöst (`stand: 'bestellt'`) und verfällt mit jeder anderen
  Nachricht oder nach 15 Minuten (`stand: 'verfallen'`).
- Befund dazu: `MARKETING_BESTELLEN` gilt heute nur in der Oberfläche; die Agent-Werkzeuge `reel_beauftragen` und
  `podcast_beauftragen` bestellen ohne diesen Schalter. Im gemeinsamen Chat ist deshalb kein bestellendes
  Werkzeug erreichbar: `reel_beauftragen`, `podcast_beauftragen`, `newsletter_bild_beauftragen`,
  `versand_beauftragen` und `kampagne_pruefen` stehen auf einer Sperrliste in `chat/bereiche.py`, und ein Test
  schlägt fehl, sobald eines davon in einem Satz oder im festen Satz steht. Der einzige Weg zu einer Bestellung
  ist der hier beschriebene, hinter dem Schalter.

### 8. Sprache: Eingang am Chat (Stufe 2)

`POST /api/pult/chat/eingang` (Schlüssel `X-Pult-Key`): `{mandant, nachricht, bezug?}` → Kennung der Runde;
`GET /api/pult/chat/eingang/{kennung}` → Stand und Antwort. Derselbe Verteiler wie die Leiste, `quelle =
'sprache'`. Ohne Bezug gilt der Bereich `allgemein` (nur fester Satz und `uebergeben`). Wer zuleitet und vorliest,
entscheidet die Hülle; diese Arbeit dokumentiert nur den Eingang.

### 9. Dateien (Stufe 2)

`POST /oberflaeche/chat/anhang`: gleiche Grenzen wie im Editor heute (bis fünf Dateien, 15 MB, Bilder und
Dokumente). Abgelegt wird über genau die eine Funktion, mit der die Markenseite ihre Ablage „Unterlagen“ je Marke
füllt (Marken-Sitzung, Migration 108, Routen in `api/marke.py`). Einen zweiten Ablageort gibt es nicht; was man
in den Chat wirft, steht danach auch in den Unterlagen der Marke. Dieser Teil setzt deshalb auf der Ablage der
Marken-Sitzung auf und wird erst gebaut, wenn sie liegt. Die Leiste zeigt die Dateien als Marken über dem Feld.
Nimmt der Bereich die Art nicht an (`dateien`), sagt die Leiste das vor dem Senden. Was mit einer Datei
geschieht, entscheidet der Bereich: Die Marke liest Unterlagen und Logos wie heute über ihren Faden
(`kontext.anhaenge`), die übrigen Bereiche lesen den Inhalt als Unterlage (siehe Schranke in Abschnitt 5).

### 10. Editor (Stufe 3)

Das Editor-Paket bekommt in seiner Quelle in sales-claw einen Schalter in den Startdaten (`chat_aussen: true`):
Das eingebaute Chatfeld wird dann nicht gezeichnet, die Logik dahinter (Runden, Zwischenstand im Bild, Sperren,
Rückgängig, Anhänge, Auswahl-Marken) bleibt und ist über eine kleine Brücke am Fenster erreichbar (Ereignisse
für Senden, Stoppen, Rückgängig, Auswahl, Stand). `chat_leiste.js` benutzt auf der Editor-Seite diese Brücke
statt der allgemeinen Wege, damit alles, was das Feld heute kann, erhalten bleibt. Ohne den Schalter (Sales)
ändert sich nichts. Das Paket wird in sales-claw gebaut und mit `anpassen.py` übernommen; das braucht die
Sales-Sitzung und ein eigenes Ja. Für Stufe 3 gibt es vor dem Bau einen eigenen kurzen Entwurf.

## Stufen

**Stufe 1: Grundgerüst und Marke.** Paket `chat/` mit `bereiche.py` und `verteiler.py`; Migration 107 mit
`chat_bitten`, `chat_verlauf` und der nachgezogenen Lösch-Funktion (sobald 104 vorliegt, Abschnitt 5); Leiste auf allen Seiten mit „Hier“, Etikett, Einklappen, Senden ohne Sperre;
Platz „bereich“ mit Werkzeug-Server je Runde; fester Satz (`plan_lesen`, neues `marke_lesen`, `uebergeben`);
Bereich `marke` über den bestehenden Assistenten samt Antwortfeld `uebergabe` und Warteschlange davor; Bereich
`plan` mit den heute vorhandenen Werkzeugen, soweit sie firmenfest sind (`plan_lesen`, `plan_vorschlagen`, über
dünne Hüllen in `chat/`; `plan_lesen` kennt nur die nächsten Tage ab heute, „der Monat hier“ geht deshalb erst
mit den Werkzeugen der Kampagnenplan-Sitzung ganz); alle übrigen Seiten haben die Leiste mit festem Satz und
Übergabe. Die Newsletter-Runden aus dem Editor erscheinen im Verlauf.

**Stufe 2: die anderen Seiten.** Werkzeugsätze `plan` (voll, von der Kampagnenplan-Sitzung), `reels`, `podcast`,
`werkbank`, `newsletter` (lesen, Entwurf vorschlagen, Runde zu einem Entwurf anlegen); Bestellen mit Ja; Dateien;
Eingang für Sprache; Stoppen einer laufenden Bitte.

**Stufe 3: Editor.** Wie Abschnitt 10.

Jede Stufe endet mit grünen Marketing-Tests und Bildern. Zusammenführen und Ausrollen macht die Koordination
mit dem Ja des Betreibers.

## Was die Themen-Sitzungen liefern

| Sitzung | Liefert |
|---|---|
| Kampagnenplan | baut seine Werkzeuge selbst (Stufe 1 dort: `kampagne_vorschlagen`, `kampagne_ausschreiben`, `kampagne_lesen`, `zielgruppe_zaehlen` in `claw/werkzeuge.py`, `claw/server.py`, `claw/shim/marketing-mcp.json`); diese Sitzung baut keines davon. Danach: Eintrag `plan` in `BEREICHE` nach `mk-kampagnenplan-chat-schnittstelle.md`; jedes Werkzeug im Satz mit Parameter `firma` (heute fehlt er bei `kampagnen_offen`, `kampagne_beitrag_vorschlagen`, `kampagne_geplant`); `k.chat` auf `/plan` und `/plan/kampagne/{id}`. Kein Werkzeug bestätigt, lehnt ab oder streicht |
| Marke | Migration 104 als eigener früher Commit (Rumpf der Lösch-Funktion mit den Video-Tabellen, dazu der Wächter-Test), darauf setzt 107 auf; `k.chat` auf der Markenseite; Aufruf der Leiste über die Hülle statt `assistent.leiste(k, "marke")`; Zustimmung zum Antwortfeld `uebergabe`; die Ablage „Unterlagen“ (108) mit einer Ablege-Funktion, die der Chat für Dateien benutzt; `marke_lesen` baut diese Sitzung auf `api/marke.marke_stand` |
| Löschen (Reels, Podcast) | nichts Neues; `k.chat` auf `/reels` und `/podcast` setzt diese Sitzung. Löschen wird kein Werkzeug |
| Lange Videos | `k.chat` mit `werk` auf der Prüfseite; für Stufe 2 Lese-Werkzeuge der Werkbank (Stand eines Videos, Szenen) |
| Sales (Editor) | für Stufe 3 den Schalter `chat_aussen` und die Brücke im Editor-Paket |
| Hülle | Zuleiten gesprochener Sätze an den Eingang und Vorlesen der Antwort |

Bis ein Bereich seinen Eintrag liefert, hat seine Seite den festen Satz und die Übergabe.

## Gemeinsame Dateien, die diese Arbeit anfasst

Klein und anfügend, vor dem Bau über die Koordination angekündigt: `oberflaeche/huelle.py` (`Kontext.chat`,
Leiste in `seite`, eigener CSS-Block), `oberflaeche/__init__.py` (Routen), `oberflaeche/daten.py` (Funktionen am
Ende), `oberflaeche/marke.py` (zwei Zeilen: Leiste über die Hülle), `workers/chat_worker.py` (ein Faden in
`main`), `workers/marken_arbeiter.py` und `claw/marken_prompt.py` (Antwortfeld `uebergabe`),
`claw/shim/marketing_shim.py` (Feld `marketing_chat`), `api/server.py` (ein Router). Größer umgebaut werden nur
`oberflaeche/assistent.py` und `chat_leiste.js`, die dieser Sitzung zugeteilt sind.

Die Änderungen in `oberflaeche/marke.py`, `claw/marken_prompt.py` und `workers/marken_arbeiter.py` macht diese
Sitzung, aber erst nach der Zustimmung der Marken-Sitzung über die Koordination. Sie halten Stufe 1 nicht auf:
`assistent.leiste(k, "marke")` bleibt als Aufruf gültig und zeichnet die neue Leiste mit dem Bezug `marke`, und
ohne das Antwortfeld `uebergabe` kann der Marken-Assistent nur noch nicht selbst übergeben.

## Prüfen

- Tests ohne Modell und ohne echte Dienste: Verteiler (Bereichswahl, Ja-Prüfung, Verfall), Anmeldung der Bereiche
  (jedes Werkzeug hat `firma`, kein bestellendes Werkzeug in einem Satz, fester Satz überall), Werkzeug-Server
  (nur der Satz des Bereichs, Firma gebunden, mit Datei nur Lesen), Leiste (auf jeder Seite, Bezug, Sprachen,
  CSRF, Firma aus dem Cookie), Arbeiter mit einer Attrappe der Modell-Tür, Migration 107 statisch und in der
  zurückgerollten Probe gegen eine Wegwerf-Datenbank (`verify_107.sql`), Sprachtest für alle neuen Texte.
- `verify_107.sql` prüft auch das Löschen: nach dem Löschen einer Probe-Firma ist keine Bitte von ihr übrig, und
  eine Bitte im Stand `in_arbeit` sperrt das Löschen. Dazu der Wächter-Test der Marken-Sitzung (Abschnitt 5).
- Bilder der Leiste auf mindestens drei Seiten, eingeklappt und offen, mit erfundenen Daten.
- Ein echter Lauf mit Modell braucht ein eigenes Ja des Betreibers.
- Gebaut wird testgetrieben über Unteragenten; jeder Unteragent, der Code schreibt oder nachbessert, läuft mit
  Opus (Vorgabe des Betreibers vom 08.12.2026).

## Zum Ausrollen nötig (nicht Teil dieser Arbeit)

Migration 107 auf der echten Datenbank, in der festen Reihenfolge 104, dann 107, dann 108; Neustart der
Marketing-API, des Chat-Dienstes am PC und der Modell-Tür; nichts an der VM-Konfiguration. Rückweg: Zweig nicht
zusammenführen. Die Migration ändert keine bestehende Tabelle; sie legt Neues an und ersetzt eine bestehende
Funktion, `pult_mandant_loeschen`. Deren Stand davor steht in 104 und lässt sich von dort wieder einspielen.

## Offen für den Bau (Entscheidungen des Bauenden)

- Genaue Texte der Leiste in Deutsch und Englisch, Breite und Aussehen des eingeklappten Streifens.
- Wie viel Verlauf in den Auftrag an das Modell geht (Vorschlag: die letzten sechs Runden, je 400 Zeichen).
- Namen der Routen im Arbeiter-Teil von `api/chat_bitten.py` (Vorbild `api/marke.py`).

## Stand nach dem Bau von Stufe 1 (09.12.2026): was vom Entwurf abweicht

Der Text oben ist der abgestimmte Entwurf. Beim Bau kam Folgendes anders; diese Liste gilt, wo sie dem Text oben
widerspricht.

- **Reihenfolge der Migrationen:** 104, 105, dann 107, dann 108 (105 kam dazu). 107 trägt den Vermerk
  „nach 105“.
- **Lösch-Funktion in 107:** der Rumpf aus 104 plus genau drei Ergänzungen: eine Vorsperre der offenen Bitten
  der Firma direkt nach der Sperre auf die Aufträge, die Sperre bei einer Bitte in Arbeit, und das Löschen der
  Bitten der Firma (gezählt unter `chat_bitten`). Die Vorschau des Löschens in `api/marke.py` prüft dieselbe
  Sperre.
- **Keine Übergabe an die Marke.** Der Chat übergibt an jeden Bereich außer an die Marke. Das Antwortfeld
  `uebergabe` des Marken-Assistenten und die Kennzeichnung einer Übergabe im Marken-Auftrag sind nicht gebaut;
  ohne die Kennzeichnung würde der Marken-Assistent Text des Modells wie Worte des Betreibers behandeln. Der Chat
  sagt stattdessen, dass Wünsche zur Marke auf der Markenseite gesagt werden. Eine Bitte, die der Betreiber auf
  der Markenseite selbst schreibt, geht wie bisher an den Marken-Assistenten.
- **Einrichtung einer neuen Marke:** bleibt auf den alten Wegen `/oberflaeche/chat/marke(.json)?einrichtung=`;
  die Leiste nimmt beide Adressen aus ihren Attributen.
- **Arbeiter und Tür:** der Arbeiter schickt neben `marketing_chat` auch `marketing_ohne_werkzeuge`; in der Tür
  gewinnt `marketing_chat`. Eine Tür, die das Feld noch nicht kennt, gibt der Runde so keine Werkzeuge statt
  aller. Beim Ausrollen kommt die Tür vor dem Arbeiter.
- **Werkzeug-Server:** lädt die zwei Schlüssel der Marketing-API selbst (dieselben Namen wie `claw/server.py`)
  und reicht von Fehlern der API nur den Grund einer abgelehnten Eingabe ans Modell, sonst einen festen Satz.
- **Weiterreichen an den Marken-Assistenten:** scheitert es für eine einzelne Bitte, endet nur diese Bitte mit
  einem festen Satz; das Abholen der anderen läuft weiter.
- **Seitenbezug:** Plan und Kampagnenseite setzen ihn selbst (`monat` bzw. `kampagne`), die Markenseite setzt
  keinen; Reels und Podcast folgen später.

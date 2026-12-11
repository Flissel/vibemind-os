# Unterlagen einer Marke als Stilvorlage für Werkbank-Videos – Entwurf

Stand 10.12.2026. Mit Felix (Betreiber) besprochen in der Sitzung „Unterlagen als Stilvorlage“. Was als **Entscheid**
steht, hat Felix gewählt. Was als **Vorschlag** steht, hat der Verfasser entschieden. Felix kann es beim Lesen ändern.

## 1. Worum es geht und warum

Felix will einen Ort für Referenzmaterial je Firma, damit Marketing „im Stil von“ dieser Firma arbeitet. Gemeint sind
Docs, PDF und Folien. Am 10.12. hat er entschieden, dafür die vorhandenen Marken-Unterlagen zu nutzen
(„Diese Marke → Unterlagen“, live seit 09.12.).

**Heute (im Code geprüft, master ebef1a99):**
- Nur der Marken-Assistent liest die Unterlagen. Ein Auftrag mit dem festen Text `UNTERLAGEN_AUFTRAG` trägt 1 bis 5
  von Felix angehakte Dateien als Anhänge (`api/marke.py`, SQL `pult_unterlagen_geben`). Der Assistent liest daraus
  Text und Bilder (`claw/unterlagen.py`, `chat_worker.anhaenge_vorbereiten`; PDF-Seiten als Bild über
  `claw/pdf_bilder.py`, nur am PC). Aus Folien liest er Theme-Farben und Schriften. Daraus macht er einen
  Marken-Vorschlag mit Farben (akzent, zweitfarbe, grund, text), Schriften, Stimme und Logo. Erst „Übernehmen“
  schreibt ihn nach `Marke.md`.
- **Die Werkbank liest die Unterlagen nie.**
  - Text: `claw/video_kontext.holen` liest `Marke.md`, `Markenhandbuch.md`, `Newsletter/`, `Video-Material/`,
    Rowboat-Quellen und das Konzept.
  - Aussehen: `claw/video_slides.marke_fuer` nimmt nur Akzentfarbe, zwei Schriften und das Logo.
- **Die Folien sind fest dunkel.** Grund `#0D1117` sowie Text- und gedämpfte Farbe sind fest eingestellt, obwohl
  `Marke.md` eigene Werte für `grund` und `text` hat. Dazu kommen 9 feste Folienarten in `video_werkbank/vorlagen/`
  und 3 feste Layout-Varianten. Bilder aus Unterlagen gibt es auf keiner Folie.
- **Die Figur im Erklärvideo** ist ein Ordner mit drei Mundbildern (`video_werkbank/figuren/<figur>/zu|halb|offen.png`,
  Vorgabe „tux“). Die Stimme ist ein Name aus `MARKETING_STIMMEN`.
- **Wo was liegt.**
  - Die Dateien der Unterlagen liegen auf der VM (`MARKETING_FIRMEN_ABLAGE/<marke>/unterlagen/`). Der PC bekommt ihre
    Bytes nur in einem Auftrag, der sie als Anhang trägt.
  - `Marke.md` liegt am PC im Rowboat-Wissensordner (`markenwissen.wurzel()/companys/<Firma>/`). Dort liest die
    Werkbank.
  - Die Markenseite liefert die VM aus.
- **Grenzen.**
  - Der Claude-Weg (Shim) nimmt höchstens 6 Bilder je Aufruf (`chat_worker.MAX_BILDER`).
  - Ein PDF bringt bis zu 4 Seitenbilder (`pdf_bilder.MAX_SEITEN`).

**Ziel:** Ein Werkbank-Video einer Firma klingt und sieht aus wie diese Firma. Ob Felix eine Unterlage als Vorbild für
Folien, Ton, Inhalte, Bilder oder Figur nutzt, legt er **je Unterlage mit Kästchen** fest. Am Video steht, welche
Unterlagen benutzt wurden.

**Erfolg heißt:** Felix lädt für eine Firma eine Präsentation, einen Prospekt und ein Foto der Firmenfigur hoch und
lässt sie lesen. Der Assistent setzt die Kästchen vor: Präsentation → Folien-Set, Prospekt → Inhalt und Ton,
Foto → Avatar. Ist er unsicher, fragt er im Chat nach. Felix hakt bei Bedarf um. Das nächste Werkbank-Video dieser
Firma hat ohne weiteren Klick:
- den Foliengrund und den Folienaufbau der Präsentation
- die Farben der Marke
- Sätze und einen Einstieg im Ton des Prospekts
- Fakten aus dem Prospekt
- mindestens ein Originalbild
- das Foto als Figur

Am Video steht „Stil aus: Präsentation.pptx, Prospekt.pdf, Figur.png“.

## 2. Entscheide von Felix (10.12.)

1. **Was zählt: alles.** Tonfall und Wortwahl, Folienaufbau, Farben und Bilder, Beispiele und Inhalte.
2. **Zuerst die Werkbank (lange Videos).** Reels folgen als eigener, späterer Schritt.
3. **Standard an, abwählbar.**
4. **Sichtbar am Video:** In der Werkbank steht am Video, aus welchen Unterlagen der Stil kommt.
5. **Echte Bilder rein.** Fotos aus PDF, Folien und hochgeladenen Bildern dürfen auf Folien erscheinen.
6. **Weg A: ein Stilprofil je Marke, einmal erstellt.** Es ist sichtbar und lässt sich neu erstellen. Weg B („bei
   jedem Video frisch“) hat Felix nicht gewählt.
7. **Je Unterlage festlegen, wofür sie Vorbild ist.** Felix nannte Avatar, Folien-Set, Hook-Beispiele, Stimme, Look,
   Design, Layout, Inhalt, Ton „und so weiter“.
8. **Festlegen über beides:** Kästchen je Unterlage, die der Assistent vorausfüllt. Ist er unsicher, fragt er im Chat
   nach.
9. **Avatar = Bild, Stimme = Wahl aus der Liste.** Ein hochgeladenes Bild kann zur Figur werden. Die Stimme wird aus
   der vorhandenen Liste gewählt. Audio-Unterlagen gibt es nicht.
10. **Avatar erst als stehendes Bild, später echte Bewegung.** Diese Runde bewegt die Figur den Mund nicht, und es werden keine Mundbilder erzeugt. Felix' Nachsatz: „das sollte dann echte Motions werden“. Das Ziel ist also eine bewegte, sprechende Figur aus dem Bild. Das wird ein eigener späterer Schritt, weil er an einem kostenpflichtigen Bewegtbild-Dienst hängt. Higgsfield ist nach dem Selbstlauf-Entscheid diese Runde ganz aus. Der Bau dieser Runde darf diesen Schritt nicht verbauen: Das Avatar-Bild wird als eigene Datei mit Kennung abgelegt, nicht in die drei Mundbilder hineinkopiert.
11. **Bis zu 18 Bilder je Profil beschreiben lassen.** Das sind 3 zusätzliche Abo-Aufrufe je Erstellen, nicht je Video.

## 3. Die Kästchen

**Vorschlag:** Felix' Liste wird zu acht Kästchen zusammengelegt. Look, Design und Layout überschneiden sich.

| Kästchen | Was es bewirkt | Weg |
|---|---|---|
| Folien-Set | Folienaufbau: hell/dunkel, Lage von Titel und Logo, Dichte, Akzentform | Stilprofil → Werkbank |
| Design & Look | Farben und Bildstil | Marken-Vorschlag → „Übernehmen“ → `Marke.md` |
| Bilder | Originalbilder dieser Unterlage dürfen auf Folien | Stilprofil → Werkbank |
| Ton | Wortwahl und Satzbau des Sprechtexts | Stilprofil → Werkbank |
| Hooks | wörtliche Beispiele für starke Einstiege | Stilprofil → Werkbank |
| Inhalt | Fakten, Produkte und Beispiele, belegt mit Zitat | Stilprofil → Werkbank |
| Avatar | dieses Bild wird die Figur (nur bei Bild-Unterlagen) | Stilprofil → Werkbank |
| Stimme | die Unterlage beeinflusst die Wahl der Stimme aus der Liste | Marken-Vorschlag → „Übernehmen“ → `Marke.md` |

**Eine Farbquelle (Vorschlag).** Farben und Stimme bleiben in der Marke, wo Felix sie mit „Übernehmen“ bestätigt. Das
Stilprofil hat keine eigene Farbpalette. Neu ist nur, dass die Werkbank `grund` und `text` der Marke nutzt statt fester
dunkler Werte. Die übrigen Folienfarben (gedämpft, Fläche) leitet sie daraus ab.

## 4. Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**
- Kästchen je Unterlage, die der Assistent vorausfüllt und Felix umhaken kann.
- Ein Stilprofil je Marke, **aufgeteilt nach Unterlage**. Die Kästchen wählen, welche Teile gelten. Umhaken braucht
  keinen neuen Abo-Lauf.
- Die Werkbank nutzt das Profil in Gliederung, Szenentexten, Hook, Folienaufbau, Bildern und Figur.
- **Zwei Schalter (Vorschlag).** Die neue Werkbank hat kein Auftragsformular mehr, denn Aufträge kommen von selbst aus
  Rowboat (Spec `2026-12-10-werkbank-selbstlauf-design.md`). „Abwählbar“ wird deshalb so umgesetzt:
  - An der Marke: „Unterlagen als Stilvorlage für Videos“, Standard **an**.
  - Am einzelnen Video in der Werkbank: „ohne Unterlagen-Stil“. Das greift ab der nächsten neuen Fassung.
- Nachweis am Video: „Stil aus: <Anzeigenamen>“ oder „ohne Unterlagen-Stil“.

**Nicht-Ziele (diese Runde)**
- Reels, Podcasts, Chat und Seiten. Sie sehen weiter nur, was in der Marke steht.
- Die echte Präsentationsvorlage der Firma (pptx-Master) als Folienvorlage. Das ist Weg C, verworfen.
- Frei gestaltete Folien. Der Aufbau wird über eine **feste Auswahl** von Merkmalen nachgebildet.
- Neue Schriften. Es gilt nur `schriften.REGISTER`.
- Eine bewegte oder sprechende Figur aus dem Foto (erzeugte Mundbilder, echte Bewegung). Felix will sie als nächsten Schritt (Entscheid 10). Audio-Unterlagen sind ebenfalls nicht dabei.
- Bildrechte prüfen. Felix lädt die Unterlagen selbst hoch.

**Anti-Ziele (Fehlschlag, auch wenn es technisch läuft)**
- Unlesbare Folien, etwa heller Text auf hellem Grund.
- Erfundene Fakten oder Hooks, die sich als „aus den Unterlagen“ ausgeben.
- Ein Werkbank-Lauf schickt Unterlagen oder Profil-Bilder an Claude. Das wäre Weg B durch die Hintertür.
- Ein Video der Firma X zeigt Bilder, Figur oder Fakten der Firma Y.
- Ein kaputtes oder fehlendes Profil hält die Werkbank an. Ohne Profil läuft sie wie heute.
- Das Umhaken eines Kästchens löst einen Abo-Aufruf aus.
- Ein neues Profil überschreibt Felix' Schalter oder seine Kästchen.

## 5. Rahmen

- Nur das Claude-Abo, kein API-Budget. Ein Werkbank-Lauf braucht **keinen** zusätzlichen Aufruf.
- **Abo je Profil-Erstellung.**
  - Ein Aufruf je Paket von bis zu 5 Unterlagen. Das ist der heutige Lese-Lauf.
  - Dazu bis zu 3 Aufrufe für Bildbeschreibungen, je 6 Bilder (Entscheid 11).
  - Obergrenze: **6 Aufrufe je Erstellen** (Vorschlag).
- PDF-Seiten werden nur am PC als Bild dargestellt. Für pptx gibt es keine Darstellung als Bild. Den Folienaufbau
  einer pptx schätzt Claude aus Theme, Text und Folienstruktur (`ppt/slides/*.xml`, Lage der Platzhalter).
  Nachtrag Probelauf 11.12.: Decks aus Canva oder Google haben oft keine Platzhalter. `folien_aufbau` nennt darum
  unter jeder Folie auch frei gesetzte Formen mit Lage, eine Zeile je Form (höchstens 12 je Folie, Rest „+n
  weitere“): Textfeld mit größter Schrift, Bild (unter 15 % der Folienbreite „klein“), Balken, Linie oder Fläche
  mit Füllfarbe, dazu die Lage und x, y, Breite in Prozent. Den Textinhalt nennt die Zeile nicht. Die Lage gilt für
  Platzhalter und freie Formen gleich: oben/mitte/unten nach der Formmitte, links/mitte/rechts nach den Rändern
  (links = x, rechts = 100 − x − Breite; Unterschied unter 10 Punkten „mitte“, sonst die Seite mit dem kleineren
  Rand). So steht ein breites, linksbündiges Titelfeld links, auch wenn seine Mitte weiter rechts liegt.
- **Parallele Arbeit.** `cc-werkbank-selbstlauf` ändert `workers/werkbank_arbeiter.py`, `workers/werkbank_api.py`,
  `api/werkbank.py`, `api/oberflaeche/daten.py`, die Werkbank-Seite und Migration 112.
  - **Teil 1** (Kästchen, Profil, Anzeige, Marken-Schalter, Migration **113**) fasst diese Dateien nicht an.
  - **Teil 2** (Werkbank nutzt das Profil, Migration **114**) baut auf deren Stand auf, erst nach deren
    Zusammenführen.
- Tests nur gegen Wegwerf-Postgres. Migrationen werden vor dem Einspielen auf der echten DB mit ROLLBACK geprobt.
- Keine Kunden- oder Markennamen in Code, Tests oder Doku.

## 6. Wie es gebaut wird

### 6.1 Kästchen und Rückfragen (Teil 1)

- **Speicherung.** `marketing.marken_unterlagen` bekommt mit Migration 113 zwei Spalten:
  - `zwecke text[]`: die gesetzten Kästchen, Werte aus den acht oben.
  - `zwecke_von text`: `assistent` oder `betreiber`.
- **Vorausfüllen.** Im Lese-Lauf schlägt der Assistent je Unterlage Kästchen vor. Kästchen, die Felix schon gesetzt
  hat (`zwecke_von = betreiber`), überschreibt er nie. „Avatar“ ist nur bei Bild-Unterlagen erlaubt.
- **Rückfrage (Vorschlag beim Planen, 10.12.).** Ist der Assistent bei einer Unterlage unsicher, legt er eine kurze
  Frage an diese Unterlage, zum Beispiel „Ist ‚Präsentation.pptx‘ euer Folien-Vorbild?“. Die Frage steht direkt
  über den vorausgefüllten Kästchen und nicht im Chat-Verlauf. Beantwortet wird sie durch Umhaken und Speichern. Das braucht keinen neuen Chat-Mechanismus
  und keinen eigenen Aufruf, denn die Frage entsteht im selben Lese-Lauf. Felix' Antwort setzt die Kästchen ohne
  Abo. Die Spalte dafür heißt `marken_unterlagen.frage text`.
- **Umhaken.** Die Kästchen stehen an jeder Unterlage unter „Diese Marke → Unterlagen“. Ein Klick speichert ohne
  Abo-Aufruf.

### 6.2 Das Stilprofil

**Aufbau, je Unterlage** (`teile[<dateiname>]`):
- `folien`: eine feste Auswahl von Merkmalen. Werte außerhalb der Auswahl gelten als leer.
  - `grund_art`: hell oder dunkel
  - `titel_lage`: oben links, oben mittig oder Mitte
  - `logo_ecke`: oben rechts, unten rechts, unten links oder keins
  - `dichte`: luftig oder dicht
  - `akzent_form`: Balken, Linie, Fläche oder keine
- `ton`: eine Beschreibung in 2 bis 3 Sätzen und 3 bis 6 **wörtliche** Beispielsätze.
- `hooks`: bis zu 5 **wörtliche** Einstiegssätze.
- `fakten`: bis zu 20 Aussagen, je mit **wörtlichem Zitat** aus der Unterlage.
- `bilder`: Kennung, Datei, Herkunft (Seite oder Folie), Größe und Kurzbeschreibung.
- `avatar`: nur bei Bild-Unterlagen, die Bilddatei.

Dazu kommt `erstellt_am`. Die Schlüssel von `teile` sind die verarbeiteten Unterlagen; eine eigene Liste gibt es
nicht.

**Alle Teile werden immer herausgelöst (Vorschlag).** Das gilt unabhängig von den Kästchen, solange der Lauf ohnehin
liest. Die Kästchen entscheiden erst beim Verwenden, welche Teile gelten. Umhaken braucht dann keinen neuen Lauf.
Neu erstellt werden muss nur, wenn Unterlagen dazukommen.

**Herauslösen ohne Claude (am PC, neues `claw/stilprofil.py`):**
- Bilder aus pptx (`ppt/media/*`), aus docx (`word/media/*`) und aus PDF (eingebettete Bilder, pypdfium2).
  Einzeln hochgeladene PNG und JPG werden direkt übernommen.
- Bilder unter 300 px Kante fallen weg, doppelte Bilder (gleicher Inhaltshash) ebenso.
- Die größten 18 Bilder bekommen eine Beschreibung. Die übrigen fallen weg.

**Claude-Aufrufe:**
- Der Lese-Lauf, mit Paketen bis 5 Unterlagen, liefert `folien`, `ton`, `hooks`, `fakten` und die
  Kästchen-Vorschläge als JSON. Er ersetzt den heutigen Lese-Lauf oder läuft im selben Auftrag mit. Das entscheidet
  der Bauende.
- Bis zu 3 Bild-Aufrufe zu je 6 Bildern liefern die Kurzbeschreibungen.

**Strenge Prüfung im Code (gegen die Anti-Ziele):**
- Beispielsätze, Hooks und Zitate müssen wörtlich im Text der jeweiligen Unterlage stehen, nach Normalisierung von
  Leerraum und Anführungszeichen. Sonst fallen sie raus.
- Jede Zahl in einem Fakt muss in dessen Zitat vorkommen, sonst fällt der Fakt raus.
- Beispielsätze, Hooks und Zitate brauchen mindestens 20 Zeichen und 4 Wörter (Nachtrag Abschlussprüfung 10.12.).
- Die Aussage eines Fakts gibt nur wieder, was im Zitat steht: mindestens 60 % ihrer verschiedenen Inhaltswörter
  (ab 4 Buchstaben, groß/klein egal) stehen im Zitat, sonst fällt der Fakt raus. Ein Wort zählt als vorhanden, wenn
  ein Zitat-Wort mit denselben ersten 5 Buchstaben beginnt (kürzere Wörter: dasselbe Wort), so zählen
  „regionalen“/„Region“ und „abends“/„Abend“. Konstante `FAKT_WORTANTEIL`; der Satz im Prompt kommt aus ihr
  (Nachtrag Probelauf 11.12.: ein einziges gemeinsames Wort ließ eine erfundene Zusatzbehauptung durch).
- Folien-Merkmale müssen aus der Auswahl stammen.
- Ungültiges wird weggelassen und nicht geraten.

**Ablage (Vorschlag):**
- Am PC, **außerhalb** des Rowboat-Wissensordners, damit Rowboat die Bilder nicht als Wissen einliest: ein eigener
  Wurzelordner `MARKETING_STIL_ABLAGE/<mandant>/`, darin `stilprofil.json` und `bilder/<hash>.<endung>`. Die Vorgabe
  für den Ordner legt der Bauende fest.
- **Ergänzen statt ersetzen (Vorschlag beim Planen, 10.12.).** Ein Lauf erneuert nur die Teile der Unterlagen,
  die er gelesen hat. Teile anderer Unterlagen bleiben. Teile entfernter Unterlagen fallen beim nächsten Speichern
  weg. Der Grund: Ein Lauf trägt höchstens 5 Unterlagen, und das Lesen eines neuen Prospekts soll die Teile der
  Präsentation nicht löschen.
- Auf der VM liegt eine Kurzfassung für die Markenseite. `marketing.marken_spiegel` bekommt dafür mit Migration 113 die
  Spalte `stil jsonb`. Sie enthält:
  - `erstellt_am`; die Schlüssel von `teile` sind die verarbeiteten Unterlagen
  - je Unterlage die Folien-Merkmale in Worten, die Ton-Beschreibung und die Anzahl von Hooks, Fakten und Bildern
  - Hinweise

  Gemeldet wird über eine eigene Route und SQL-Funktion, die **nur** `stil` ohne den Schalter ersetzt.
- **Der Marken-Schalter** liegt nur auf der VM, in einer eigenen Spalte `marken_spiegel.stil_aktiv boolean NOT NULL
  DEFAULT true`. Das Profil überschreibt ihn nie.
- **Veraltet:** Ist eine Unterlage mit Kästchen kein Schlüssel von `teile`, zeigt die Seite „Stilprofil veraltet, neu
  erstellen“. Bis dahin nutzen Videos das alte Profil.

**Auslöser (beim Planen festgelegt, 10.12.):**
- „Unterlagen lesen“, wie heute, mit 1 bis 5 angehakten Unterlagen. Derselbe Marken-Auftrag erstellt erst die
  Profil-Teile und dann wie heute den Marken-Vorschlag. Es gibt keine neue Auftragsart: Eine neue Art müsste
  Bedingungen ändern, die mehrere ältere Migrationen neu setzen.
- Der Knopf „Stilprofil neu erstellen“ legt einen Marken-Auftrag mit dem festen Text `STILPROFIL_AUFTRAG` an,
  über dasselbe `pult_unterlagen_geben`. Er nimmt bis zu 5 Unterlagen: zuerst die mit Kästchen ohne Profil-Teil,
  dann die neuesten mit Kästchen. Dieser Auftrag erstellt nur die Profil-Teile und keinen Marken-Vorschlag.
- Je Auftrag höchstens 1 Lese-Aufruf und 3 Bild-Aufrufe. Bei 5 Unterlagen bleibt das unter der Obergrenze von
  6 Aufrufen.
- Eine neue Marke mit Unterlagen (Einrichtung) erstellt kein Profil von selbst. Der Knopf reicht dafür.

### 6.3 Anzeige an der Marke (Teil 1)

Unter „Diese Marke → Unterlagen“ (`api/oberflaeche/marke_unterlagen.py`):

```
Präsentation.pptx   [x] Folien-Set [ ] Design & Look [x] Bilder [ ] Ton [ ] Hooks [ ] Inhalt [ ] Stimme
                    Folien: heller Grund · Titel oben links · Logo unten rechts · Balken   · 6 Bilder
Prospekt.pdf        [ ] Folien-Set [x] Design & Look [x] Bilder [x] Ton [x] Hooks [x] Inhalt [ ] Stimme
                    Ton: sachlich, duzt, kurze Sätze · 4 Hooks · 18 Fakten · 9 Bilder
Figur.png           [x] Avatar
Stilprofil erstellt 10.12. · [x] Unterlagen als Stilvorlage für Videos     [Stilprofil neu erstellen]
```

Bilder werden auf der VM-Seite nicht als Vorschau gezeigt, nur als Anzahl (Vorschlag). Sie liegen am PC.

### 6.4 Die Werkbank nutzt das Profil (Teil 2, nach dem Zusammenführen von cc-werkbank-selbstlauf)

Gilt nur, wenn ein Profil da ist, der Marken-Schalter an ist und das Video nicht „ohne Unterlagen-Stil“ hat. Es zählen
nur Teile von Unterlagen, deren Kästchen gesetzt ist. Sonst läuft alles wie heute.

- **Kästchen zum Arbeiter.** Der Werkbank-Arbeiter bekommt die Kästchen und den Marken-Schalter von der VM über das
  Werk, mit Migration 114. Der Bauende wählt, ob beim Anlegen des Werks kopiert oder beim Lesen des Werks dazugeholt
  wird.
- **Ton und Hooks:** `video_texte._system` bekommt einen Abschnitt mit Ton-Beschreibung, Beispielsätzen und
  Hook-Beispielen. Das gilt für Gliederung und Szenentexte.
- **Inhalt:** Die Fakten gehen als Dokument „Unterlagen der Firma (Auszug)“ in den `Kontext`, mit Zitat je Fakt. Die
  Belegprüfung (`szene_pruefen`, `belege`) behandelt sie wie andere Quellen.
- **Folien:**
  - `marke_fuer` liefert zusätzlich `grund` und `text` aus `Marke.md` sowie die Folien-Merkmale.
  - `komposition` ersetzt die festen dunklen Werte und leitet gedämpft und Fläche ab.
  - Die Vorlagen bekommen CSS-Varianten je Merkmal.
  - Der Kontrast wird geprüft: Text zu Grund mindestens 4,5 : 1, sonst Weiß oder Fast-Schwarz.
  - Liefern mehrere Unterlagen Folien-Merkmale, gilt je Merkmal die zuletzt erstellte, die es hat (Vorschlag).
- **Bilder:**
  - Eine neue Folienart „bild“ zeigt ein Bild mit Titel und Bildunterschrift.
  - Gliederung und Szenen bekommen die Bildliste (Kennung und Beschreibung). Claude wählt je Szene höchstens ein Bild
    per Kennung.
  - Der Code nimmt nur Kennungen aus dem Profil dieser Firma an.
  - Fehlt ein Bild, wird die Folie ohne Bild gebaut.
- **Avatar:**
  - Wo heute eine Figur erscheint, erscheint das Avatar-Bild als stehendes Bild. Die Vorlage zeigt die Avatar-Datei
    direkt statt der drei Mundbilder. So kann ein späterer Schritt sie durch echte Bewegung ersetzen (Entscheid 10).
  - Ist mehr als eine Bild-Unterlage als Avatar angehakt, gilt die zuletzt hochgeladene (Vorschlag).
- **Nachweis und Schalter am Video:**
  - `video_werke.stil jsonb` (114) speichert `erstellt_am`, `aktiv` und die verarbeiteten Unterlagen (die Schlüssel
    von `teile` im Profil).
  - Die Werkbank-Seite zeigt „Stil aus: …“ oder „ohne Unterlagen-Stil“, dazu den Schalter. Er gilt ab der nächsten
    neuen Fassung.

## 7. Wege, die erwogen wurden

- **A: ein Stilprofil je Marke, einmal erstellt (gewählt).** Wenig Abo, gleicher Stil in jedem Video, vorher sichtbar.
  Das Profil kann veralten, das zeigt die Seite an.
- **B: bei jedem Video frisch.** Mehr Abo je Video, der Stil schwankt, und vorher ist nichts zu prüfen. Nicht gewählt.
- **C: die Präsentationsvorlage der Firma direkt nutzen.** Passt nicht zum HTML-Weg der Werkbank. Verworfen.
- **Festlegen nur per Rückfragen-Ablauf.** Ein Abo-Aufruf je Frage, und Felix müsste jedes Mal ran. Gewählt ist
  „beides“: Kästchen als Standard, Rückfrage nur bei Unsicherheit.

## 8. Dem Bauenden überlassen

- Ob Profil und Kästchen-Vorschläge im heutigen Lese-Aufruf mitlaufen oder als eigener Aufruf im selben Auftrag
  entstehen. Die Obergrenze von 6 Aufrufen je Erstellen gilt.
- Die Form der CSS-Varianten und der Folienart „bild“, im Rahmen der festen Merkmal-Auswahl.
- Das Herauslösen der PDF-Bilder mit pypdfium2 und das Lesen des Aufbaus aus `ppt/slides/*.xml`.
- Die Vorgabe für `MARKETING_STIL_ABLAGE`.
- Wie Kästchen und Schalter zum Werkbank-Arbeiter kommen (6.4).
- Die Grenzen 20 Fakten, 5 Hooks, 18 Bilder und 300 px. Sie dürfen begründet angepasst werden.
- Testaufbau. Es gilt TDD, und es braucht keinen echten Claude-Aufruf.

## 9. Reihenfolge und Freigaben

1. **Teil 1** auf `cc/unterlagen-stil`: Kästchen, Rückfrage, Profil, Ablage, Kurzfassung, Marken-Schalter, Anzeige und
   Migration 113.
2. **Teil 2** nach dem Zusammenführen von `cc/werkbank-selbstlauf`, auf deren Stand: die Werkbank nutzt das Profil,
   Migration 114.
3. Je ein eigenes Ja von Felix für:
   - einen Probelauf mit Claude
   - die Probe jeder Migration auf der echten DB
   - das Einspielen
   - das Zusammenführen
   - das Ausrollen

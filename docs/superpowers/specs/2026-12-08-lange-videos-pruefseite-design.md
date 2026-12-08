# Lange Videos: Vorschau in der Übersicht und eine Prüfseite (Entwurf, 08.12.2026)

Bereich: Marketing-Oberfläche, `/oberflaeche/werkbank` (`spaces/marketing/api/oberflaeche/werkbank.py`).
Zweig `cc/mk-lange-videos`. Mit dem Betreiber am 08.12.2026 Frage für Frage abgestimmt.

## Warum

Die Übersicht der langen Videos zeigt nur Textkarten. Geprüft wird auf einer eigenen Seite je Szene: bei zehn
Szenen mit zwei Abnahmen (erst Text, dann Clip) sind das rund zwanzig Seitenwechsel, und Video und Sprechtext
stehen nie beisammen. Der Betreiber will sehen und hören, was er freigibt, an einem Ort.

## Ziele

1. Übersicht: jede Karte zeigt ein Bild aus dem Video; es läuft stumm, wenn man darüberfährt oder sie antippt.
   Gibt es noch nichts zu sehen, steht ein Platzhalter, der sagt, worauf es wartet.
2. Eine Prüfseite je Video: links der Player, rechts der Sprechtext aller Szenen. Die laufende Szene ist
   markiert, ein Klick auf eine Szene springt dorthin.
3. Sammeln und einmal abgeben: je Szene „Passt“, „Nochmal“ oder „noch offen“ und ein Wunsch; erst „Abgeben“
   schickt alles los. Das Video läuft beim Markieren weiter.
4. Text ändern auf zwei Wegen: Wunsch an den Agenten (wie bisher) oder den Wortlaut selbst umschreiben. Der
   eigene Wortlaut gilt sofort als abgenommen, der Clip entsteht damit neu, die Szene trägt den Vermerk
   „selbst geändert, Aussagen nicht neu geprüft“.

## Nicht-Ziele

- Arbeiter am PC (`workers/werkbank_*`), Reels, Podcast, Bestellen neuer langer Videos, Handy-Sprung in Sales.
- Higgsfield-Übergänge: Freigabe bleibt in Sales. Die Prüfseite nennt nur, dass welche warten.
- Mitlaufen Wort für Wort (es gibt nur Szenenlängen, keine Wortzeiten).
- Kein eigener Vorschaufilm, kein Standbild als Datei (kein Umbau am Arbeiter).

## Was auf keinen Fall passieren darf

- Eine Abnahme, ein eigener Text oder ein „Nochmal“ ohne den Kosten-Schalter (`MARKETING_BESTELLEN`).
  Lesen und Wünsche speichern gehen immer.
- Ein Wunsch oder ein selbst geschriebener Text geht beim Abgeben verloren, weil eine Szene inzwischen
  anders steht.
- Die Seite ruft aus dem Skript selbst Adressen ab (Inhaltsrichtlinie: nur `script-src 'self'`, keine
  eigenen Abrufe; das Skript liest nur, was im HTML steht).
- Fremde Firma sieht oder ändert etwas: jede Prüfung bleibt in der Marketing-API.

## Wege, die erwogen wurden

| Weg | Was | Urteil |
| --- | --- | --- |
| A | Ein Player, ein Formular über alle Szenen, kleines eigenes Skript für Mitlaufen und Springen, Abgabe als eine Formular-Sendung; die Oberfläche ruft je Szene die vorhandenen Wege der API | **gewählt**: passt zur Bauart (serverseitiges HTML), braucht nur einen neuen schreibenden Weg (eigener Text) |
| B | Szenen untereinander, je Szene eigener Clip und eigenes Formular, ohne Skript | abgelehnt vom Betreiber: kein Video am Stück, weiter ein Klick je Urteil |
| C | Urteile in der Datenbank vormerken („Entwurf einer Abgabe“) und später auslösen | verworfen: neue Tabelle und Zustände ohne Gewinn; die Markierungen leben im Formular, bis abgegeben wird |

## Aufbau der Prüfseite (`GET /oberflaeche/werkbank/{aid}`)

- **Leiste** mit vier Schritten: Gliederung, Texte, Clips, fertiges Video. Je Schritt: fertig, wartet auf dich
  (mit Zahl) oder noch nicht dran. Darunter ein Satz, was als Nächstes wartet.
- **Player** (ein `<video>`):
  - Gibt es ein fertiges, nicht veraltetes Video: dieses. Die Startzeit jeder Szene rechnet die Seite aus den
    Szenenlängen in Reihenfolge, plus die Länge fertiger Übergänge vor der Szene (`hf_uebergaenge`).
  - Sonst: die vorhandenen Clips der Szenen nacheinander (Skript wechselt die Quelle am Ende eines Clips).
    Szenen ohne Clip werden übersprungen.
  - Gibt es noch keinen Clip: ein Platzhalter mit dem Grund („Clips entstehen nach deinem Ja zu den Texten“).
  - Unter dem Player eine Leiste mit einem Abschnitt je Szene (Breite nach Länge, gestrichelt ohne Clip).
  - Ohne Skript bleibt die Seite benutzbar: der Player zeigt die erste Quelle mit Bedienleiste, jede Szene
    hat einen Verweis auf ihren Clip.
- **Szenenliste** rechts (unter dem Player auf schmalen Schirmen): Nummer, Kurztitel, Stand, Sprechtext.
  Aufklappbar je Szene: Aussagen und Quellen, Bildidee, Belege, frühere Wünsche. Sprungziel `#szene-{nr}`.
- **Urteil je Szene** als Formularfelder im selben Formular:
  - wartend (Text oder Clip): Passt / Nochmal / noch offen, Wunschfeld.
  - fertig: „Nochmal“ öffnet die Szene wieder (mit Wunsch: Agent schreibt neu; ohne: neuer Clip, gleicher Text).
  - aufgegeben (geplant mit Grund): Wunschfeld und „Nochmal schreiben“.
  - Fehler beim Erzeugen: Knopf „Nochmal versuchen“ (eigenes kleines Formular über `form=`).
  - „Text selbst ändern“: aufklappbares Textfeld mit dem jetzigen Wortlaut. Erlaubt, solange die Szene einen
    Text hat und nicht gerade geschrieben oder erzeugt wird.
- **Gliederung** als erster Abschnitt derselben Liste (aufklappbar, offen solange sie wartet) mit eigenem
  Passt / Nochmal / Wunsch.
- **Fußzeile**: Zählung der Markierungen und zwei Knöpfe: „Abgeben“ (hinter dem Kosten-Schalter) und
  „Wünsche speichern“ (immer).
- **Fertiges Video**: Kopierfelder für Titel, Beschreibung, Zeitmarken wie bisher; „Video neu zusammenfügen“
  bei Fehler wie bisher.
- `GET /oberflaeche/werkbank/{aid}/szene/{nr}` leitet auf `/{aid}#szene-{nr}` um.

## Abgabe (`POST /oberflaeche/werkbank/{aid}/abgabe`)

Felder je Szene `nr`: `u-{nr}` (passt | nochmal | offen), `w-{nr}` (Wunsch), `t-{nr}` (eigener Text, nur wenn
aufgeklappt geändert), `f-{nr}` (Fassung, die die Seite zeigte); Gliederung: `u-g`, `w-g`. Die Kennungen der
lebenden Vorschläge liest der Server beim Abgeben frisch aus der API, nie aus dem Formular.

Reihenfolge je Szene (aufsteigend), jede Zeile ein eigener Aufruf der vorhandenen Datenwege:

1. Eigener Text vorhanden und anders als der gespeicherte: `werk_text_selbst` (neu). Hat Vorrang vor `u-`.
2. `passt` an wartender Szene: `werk_urteil(passt, wunsch)`.
3. `nochmal`: wartend → `werk_urteil(nochmal, wunsch)`; fertig → `werk_szene_oeffnen`; aufgegeben →
   `werk_neu_schreiben` (Wunsch Pflicht).
4. `offen` mit Wunsch an wartender Szene: `werk_wunsch` (nichts wird ausgelöst).

„Wünsche speichern“ (`POST .../wuensche`) führt nur Schritt 4 für alle wartenden Szenen mit Wunsch aus.

Ergebnis: Weiterleitung auf die Seite mit einer Meldung („7 abgegeben“). Wurde etwas abgelehnt (inzwischen
anders entschieden), kommt eine Seite, die je betroffener Szene Wunsch und eigenen Text zum Kopieren zeigt;
alles andere ist dann schon abgegeben. Formulargrenze dieses Wegs: 512 KiB (15 Szenen mit Text und Wunsch).

## Eigener Text: Datenbank (Migration 106) und API

- Neue Spalte `marketing.video_szenen.text_selbst_fassung int` (NULL = nie selbst geändert). Der Vermerk gilt,
  solange `text_selbst_fassung = fassung`; schreibt der Agent neu, steigt `fassung` und der Vermerk fällt weg,
  ohne dass eine bestehende Funktion ersetzt wird.
- Neue Funktion `marketing.video_szene_text_selbst(p_szene uuid, p_text text, p_fassung int) RETURNS boolean`:
  - nur bei Stand `text_wartet`, `text_ok` (ohne laufende Leihe), `clip_wartet`, `fertig`; Auftrag in
    `werkbank`, `erzeugt` oder `wartet_freigabe`; `p_fassung` muss der aktuellen entsprechen, Text 1 bis 4000
    Zeichen. Sonst `false`, nichts ändert sich.
  - setzt `sprechtext`, `fassung + 1`, `text_selbst_fassung = neue Fassung`, Stand `text_ok`,
    `variante + 1`, `clip_datei`/`dauer_s`/`fehler`/`aufgegeben`/`wunsch` leer, `rueckgabe_von` leer;
    Folien, Quellen und Belege bleiben.
  - lebende Vorschläge der Szene schließen (`offen` → `zurueckziehen`, `wartend` → `erledigt`), wie es
    `video_entscheiden` für den Weg `seite` tut.
  - war die Szene `fertig`: `video_veraltet = true`, Auftrag zurück auf `werkbank` (wie `video_szene_oeffnen`).
  - `_video_zaehlen` am Ende. Rechte wie die Nachbarfunktionen.
- `verify_106.sql`: Proben für jeden erlaubten und jeden abgelehnten Stand, Vermerk fällt nach neuem
  Agententext weg, Übergänge neben der Szene gelten danach als überholt.
- API (`spaces/marketing/api/werkbank.py`, nur anfügend):
  - `POST /api/pult/werkbank/{aid}/szene/{nr}/text` `{mandant, von, text, fassung}` → 409 bei `false`.
  - `GET /api/pult/werkbank/{aid}`: zusätzlicher Schlüssel `kennungen` (`{nr: kennung}` der lebenden
    Vorschläge je Szene).
  - `GET /api/pult/werkbank`: je Zeile zusätzlich `vorschau_clip` (erster vorhandener Clip nach Nummer) und
    `gliederung_stand`.

## Übersicht (`GET /oberflaeche/werkbank`)

Karte: Bildfläche 16:9, Titel, Stand, Datum, Fortschritt, „n warten auf dich“.

- Quelle der Vorschau: fertiges Video, sonst `vorschau_clip`. Als `<video muted playsinline preload="none">`
  ohne Bedienleiste; das Skript setzt die Quelle erst, wenn die Karte ins Bild kommt (Zeitpunkt 1 s als
  Standbild), spielt bei Maus, Fokus oder Antippen stumm und setzt beim Verlassen zurück.
- Ohne Quelle ein Platzhalter mit dem Grund aus dem Zählstand: Gliederung wartet auf dein Ja / n Texte warten
  auf dein Ja / Clips entstehen (m von n) / wird vorbereitet.
- Fortschritt aus `werkbank.je_stand`: „m von n Clips da“, bei fertigem Video die Länge.
- „Warten auf dich“ zählt aus `je_stand` (Texte und Clips) plus Gliederung, nicht mehr nur die in Rowboat
  eingestellten Vorschläge.

## Skript und Auslieferung

- Eine Datei `spaces/marketing/api/oberflaeche/werkbank_pruefen.js`, ausgeliefert hinter dem Schlüssel unter
  `/oberflaeche/werkbank/pruefen.js` (wie `assistent.skript`). Die beiden Seiten setzen `k.skript = True`.
- Das Skript liest nur `data-`-Angaben aus dem HTML (Quelle, Start, Länge je Szene), kein Abruf, kein
  Speichern außerhalb der Seite außer `sessionStorage` für noch nicht abgegebene Markierungen (damit ein
  versehentliches Neuladen sie nicht löscht).
- Eigenes CSS in einem benannten Block in `huelle.py` (`/* --- Lange Videos: Pruefseite (08.12.) --- */`).

## Geteilte Dateien

Nur klein und anfügend: `oberflaeche/__init__.py` (drei Routen), `huelle.py` (CSS-Block), `daten.py`
(`werk_text_selbst`), `api/werkbank.py` (ein Weg, zwei zusätzliche Schlüssel), `tests/test_oberflaeche_werkbank.py`,
`tests/test_werkbank_api.py`. `medien.py` bleibt unberührt, wenn `video_html` reicht; sonst eine neue Funktion
am Ende.

## Prüfen

- `python -m pytest spaces/marketing -q` (Attrappen, erfundene Daten).
- Skript: Test mit echtem headless Chromium (`browser`-Marke) gegen einen lokalen Lauf mit erfundenen Daten und
  kleinen, mit ffmpeg erzeugten Testclips: Klick springt, Markierung läuft mit, Clipfolge wechselt.
- Migration 106: `verify_106.sql` in einer Wegwerf-Datenbank; gegen die echte Datenbank nur mit eigenem Ja.
- Bilder und ein kurzer Mitschnitt aus dem lokalen Lauf.

## Zum Ausrollen nötig (nicht Teil dieses Zweigs)

1. Zusammenführen nach `master`.
2. Migration 106 einspielen (Mini-PC als Quelle der Wahrheit, danach PC), vorher `verify_106` als Probe.
3. Marketing-API neu starten (PC und VM). Kosten-Schalter bleibt, wie er ist.

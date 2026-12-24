# Avatar einer Person mit Lippen-Bewegung als Baustein der Werkbank: Entwurf

Stand 24.12.2026. Abgenommen vom Betreiber am 24.12.2026 mit „Ja, so planen“ auf die vorgelegten Wege und mit
„Ja, bauen“ auf den Bauplan. Am Nachmittag des 24.12. hat er über die Koordination weitere Antworten gegeben; sie
stehen unter „Antworten des Betreibers vom 24.12.“. Was unter „Festlegungen ohne sein Wort“ steht, ist meine Wahl und
steht zur Durchsicht.

## Wozu

Ein Probe-Reel mit dem Gesicht des Betreibers gefiel ihm. Den Lippen-Clip dafür hat eine Sitzung von Hand gebaut:
Ausgangsvideo zugeschnitten, Ton herausgeschnitten, Lippen-Laufzeit aufgerufen, Ergebnis eingesetzt, Kennzeichnung
nachgetragen. Er will, dass die Pipeline das selbst tut: Eine Marke hat eine Person als Figur, ein Konzept bestellt
eine Szene mit der großen Figur, und die Werkbank liefert die Szene mit bewegten Lippen. Dieselbe Naht soll die
Video-Regie nutzen können.

## Ziele

- Eine Marke kann Personen als Figuren anlegen, auch mehrere und auch andere Menschen als den Betreiber: je Person
  ein kurzer Clip, hochgeladen auf der Markenseite. Eine der Figuren ist die Figur der Marke.
- Ohne dokumentierte Einwilligung gibt es keine Personen-Figur. Ein Widerruf entfernt Clip und alles daraus Gebaute.
- Der Werkbank-Arbeiter nimmt die Figur der Marke aus dem Video-Setup (der offene Rest aus dem Plan vom 16.12.2026).
- Wo die Figur groß im Bild steht, bewegt die Person die Lippen zum gesprochenen Ton der Szene.
- Jedes Video mit einer Personen-Figur trägt sichtbar „KI-generiert“.
- Eine Funktion, die Arbeiter und Video-Regie gleich aufrufen.

## Nicht-Ziele (Stufe 1)

- Lippen-Bewegung im kleinen Kreis. Dort steht ein Standbild der Person.
- Freigabe einer Person für andere Marken, auch nicht durch den Betreiber.
- Das Gesicht im Clip von selbst finden. Der Zuschnitt ist die Mitte oder eine von drei Lagen, die man wählt.
- Abholen aus einer Foto-Mediathek. Der Clip wird hochgeladen.
- Umbau der Lippen-Laufzeit (sie liegt in einem privaten Repository). Stufe 1 ruft sie auf, wie sie ist.
- Je Video eine andere Person der Marke wählen. In Stufe 1 gilt die Figur, die im Video-Setup der Marke gewählt
  ist; ein Wechsel dort wirkt für das nächste Video. Siehe Abschnitt „Danach“.
- Stimm-Aufnahmen für geklonte Stimmen. Eigener Entwurf:
  `docs/superpowers/specs/2026-12-24-stimme-aus-aufnahme-design.md`.
- Der Anschluss der Video-Regie selbst. Hier steht nur ihre Schnittstelle.

## Was auf keinen Fall passieren darf

- Eine Person erscheint in einem Video einer Marke, der sie nicht gehört.
- Ein Video mit einer Person erscheint ohne die Kennzeichnung.
- Eine bezahlt gesprochene Szene wird ein zweites Mal gesprochen, weil die Lippen-Bewegung scheiterte.
- Der Arbeiter startet die Lippen-Laufzeit selbst oder nimmt dafür einen anderen Dienst herunter.
- Nach einem Widerruf liegt der Clip oder ein daraus gebauter Lippen-Clip weiter am Rechner des Arbeiters.

## Ausgangslage im Code

- Figuren je Marke gibt es seit Migration 117: Tabelle `marketing.video_figuren` (Besitzer, Freigabe, Schild, Quelle
  `haus` oder `ablage`, Fassung als Prüfsumme), Hochladen über die Markenseite, Zwischenspeicher am Rechner des
  Arbeiters (`claw/video_figuren.py`). Die einzige Art ist `mundbilder` (drei Bilder: Mund zu, halb, offen).
- Der Arbeiter liest die Figur noch nicht aus dem Setup: `werkbank_arbeiter.erklaer_rahmen` nimmt `eingabe.figur`,
  sonst die Vorgabe des Rechners. `claw/video_setup.werte` und `figur_ablage` stehen bereit und werden nicht gerufen.
- Die Figur steht groß in der ersten und letzten Szene und in Szenen der Bildart `avatar_gross`; im Kurzvideo im Takt
  in jedem Schritt der Vorlage `avatar`. Ein Konzept kann die große Figur also schon bestellen.
- Die Werkbank kann stumme Clips in eine Szene setzen (`<video class="vollclip">`, Vorlage `clipszene`).
- Die Lippen-Laufzeit nimmt an `POST /lipsync` ein Video und einen Ton (Felder `video`, `audio`, `fps_num`,
  `fps_den`) und gibt ein MP4 zurück; `GET /healthz` meldet, ob sie läuft. Sie startet je Aufruf das Modell neu und
  verarbeitet jedes Bild des Ausgangsvideos.
- Ist der Ton länger als das Ausgangsvideo, spielt das Modell die Bilder vorwärts und dann rückwärts, immer wieder;
  das Ergebnis ist so lang wie der Ton und springt nicht. Das ist aus dem Quelltext des Modells gelesen, nicht
  gemessen; der Messlauf mit 30 Sekunden Ton prüft es.
- Der Ton einer gesprochenen Szene liegt als WAV vor (`gesprochen.wav`), auch nach bezahltem Sprechen. Die Zeiten der
  Schritte stehen im Zeitplan der Szene (`start_s`, `dauer_s` je Schritt).
- Die Video-Regie baut Szenen mit denselben Bausteinen (`video_slides`, `video_mund`, Schritte wie
  `video_rendern.szene_rendern`) in ihrer eigenen Datei `spaces/video/regie/werkzeuge/bauen.py`.

## Messwerte, auf denen der Entwurf steht

Ein Lauf am 23.12.2026: Ausgangsvideo 70 Sekunden, 400 × 400 Bildpunkte, 1750 Bilder; Ton 8,4 Sekunden. Dauer 243
Sekunden, rund 7 GB der Docker-VM; ein Dienst, der die VM teilt, musste dafür herunter. Nicht gemessen ist, was ein
kurzer Ausgangsclip spart. Das klärt der Messlauf (Abschnitt „Speicher“), bevor die Grenzwerte endgültig sind.

## Wege

**Woher der Clip kommt**

1. *Neue Figur-Art `person` in der vorhandenen Sammlung, hochgeladen auf der Markenseite.* Besitz, Ablage,
   Zwischenspeicher und Löschen gibt es schon. Gewählt.
2. Ordner je Marke am Rechner des Arbeiters. Schnell gebaut, aber Besitz und Einwilligung stünden nirgends.
3. Abholen aus einer Foto-Mediathek. Verworfen: Zugriff fremder Programme auf eine private Mediathek ist nicht
   gesichert, und ein Download braucht je Fall das Ja des Betreibers.

**Wie ein Konzept die Lippen-Szene bestellt**

1. *Gar nicht eigens: Die Bildart `avatar_gross` und die Vorlage `avatar` bleiben, die Art der Figur entscheidet.*
   Kein neues Wort für Konzepte, Regie und Prüfungen. Gewählt.
2. Neue Bildart `avatar_lippen`. Verworfen: jedes Konzept, jede Prüfung und jeder Skill müsste sie lernen, und eine
   Marke ohne Person könnte sie bestellen.

**Was geschieht, wenn die Lippen-Laufzeit nicht läuft**

1. *Vor dem Sprechen warten, mit Hinweis.* Nichts wird bezahlt, das Video entsteht, sobald die Laufzeit läuft. Gewählt.
2. Mit dem Standbild weiterbauen. Verworfen als Regel: Das Video sähe anders aus als bestellt, ohne dass jemand es will.
   Nur für den Fall, dass der Ton schon gesprochen ist und ein einzelner Lauf scheitert, gilt das Standbild mit Hinweis,
   weil sonst bezahlter Ton verfiele.

## Entwurf

### Personen-Figur

- Neue Migration 121 (nach 120). Sie erweitert die Prüfregeln der Tabelle (Art `person`, `bilder = 0` nur bei Personen)
  und ersetzt drei Funktionen aus 117 (`video_setup_lesen`, `video_figuren_fuer`, `video_figur_freigabe_setzen`);
  danach gilt: 117 nie ohne danach 121. Wer eine Figur nutzen darf, bleibt bei `video_figur_nutzbar`: Eine Person hat
  immer einen Besitzer und ist nie freigegeben, also nutzt sie nur ihre Marke.
- Zeile in `marketing.video_figuren` mit `art = 'person'`, `quelle = 'ablage'`, einem Besitzer, `bilder = 0`,
  `freigegeben = false` (durch eine Prüfregel der Tabelle erzwungen), `schild = 'KI-generiert'`.
- `fassung` ist die SHA-256-Prüfsumme des gespeicherten Clips (64 Hex-Zeichen).
- Neue Spalten: `person` (Name der abgebildeten Person, 1 bis 80 Zeichen), `einwilligung_art` (`eigene`: wer hochlädt,
  ist die Person; `schriftlich`: die schriftliche Einwilligung der Person liegt vor), `einwilligung_von` (wer
  bestätigt hat), `einwilligung_am`, `ausschnitt` (`anfang`, `mitte`, `ende`; Vorgabe `mitte`).
- Hochladen: MP4 oder MOV (erkannt an der Kennung `ftyp` in den Bytes 4 bis 7), höchstens 48 MB. Der Server prüft
  nur das und speichert unverändert als `_figuren/<kennung>/clip.mp4`; er hat kein Videowerkzeug. Das Kästchen zur
  Einwilligung ist Pflicht; ohne es wird nichts gespeichert.
- Der Name der Person und der Name der Figur stehen nur auf der Markenseite der Besitzer-Marke.
- Zwei Wege für den Arbeiter, beide mit dem vorhandenen Arbeiter-Schlüssel der Figurbilder: der Clip einer Person
  (`GET .../video-setup/figuren/<kennung>/clip`) und die Liste aller Personen-Figuren
  (`GET .../video-setup/personen`). Die Liste trägt nur Kennung und Fassung, keinen Namen und keine Marke.
- Löschen ist der Widerruf: Zeile und Ordner am Server gehen sofort (vorhandene Funktion). Benutzt wird eine Figur
  nur, wenn das Setup des laufenden Abrufs sie nennt; nach dem Löschen nennt es sie nicht mehr. Der Arbeiter liest zum
  Start und danach stündlich die Liste und entfernt aus seinem Zwischenspeicher jede Person, die nicht mehr darin
  steht, samt vorbereitetem Clip und allen Lippen-Clips. Die Stunde betrifft also nur liegende Dateien, nie die
  Verwendung. Scheitert das Lesen, bleibt alles stehen.
- Fertige Videos entfernt der Widerruf nicht; die Markenseite sagt das beim Löschen. Auch Videos, die beim Widerruf in
  Arbeit sind, behalten die schon gebauten Szenen mit der Person und werden damit fertig; nur noch nicht gebaute
  Szenen entstehen ohne sie. Die Markenseite sagt auch das und rät, solche Videos vorher zu verwerfen. Anhalten ist
  ein Folgebau (siehe „Danach“).
- Die beiden `marketing-api` teilen die Datenbank, nicht die Ablage. Liegt der Clip beim Widerruf nicht in der Ablage
  der API, über die widerrufen wird, oder bleibt er dort liegen, sagt die Markenseite das (der Clip muss am anderen
  Zugang gelöscht werden), und das Log warnt ohne Kennung und Namen. Ein Abgleich der Ablage gegen die Datenbank ist
  ein Folgebau (siehe „Danach“).

### Vorbereitung am Rechner des Arbeiters

Aus dem geholten Clip (Prüfsumme gegen die Fassung geprüft) entstehen einmal je Fassung, im Ordner
`<ablage>/<kennung>/<fassung>/`:

- `bereit.mp4`: die ersten 10 Sekunden, quadratischer Ausschnitt der kürzeren Kante an der gewählten Lage, 480 × 480,
  25 Bilder je Sekunde, ohne Ton, ohne Aufnahmedaten.
- `zu.png`, `halb.png`, `offen.png`: dreimal dasselbe Standbild (640 × 640) aus dem ersten Bild von `bereit.mp4`. Damit
  arbeiten kleiner Kreis und alle vorhandenen Stellen ohne Änderung.
- Ein Clip unter 3 Sekunden oder ohne Bildspur gilt als nicht vorbereitbar; das Video wartet mit Hinweis.

### Figur der Marke im Arbeiter

- Trägt das Werk ein Setup, kommen Figur, Name, Schild, Quelle, Fassung, Art und Ausschnitt aus
  `video_setup.werte(werk)`. Ohne Setup bleibt alles wie heute, Byte für Byte.
- „Ohne Figur“ im Setup heißt: keine Figur. Eine Figur, die die Marke nicht mehr nutzen darf, heißt: keine Figur,
  dazu der vorhandene Hinweis.
- Hochgeladene Figuren der Art `mundbilder` kommen damit erstmals wirklich ins Video.

### Lippen-Baustein

Neues Modul `spaces/marketing/workers/lippen.py`:

- Adresse aus `WERKBANK_LIPPEN_URL`; nur `http://127.0.0.1:<port>`. Fehlt sie, ist der Baustein aus.
- „Läuft“ heißt: `GET /healthz` antwortet in 5 Sekunden mit 200.
- Ein Lauf: Tonstück der Szene (WAV, herausgeschnitten ohne Neukodierung) und `bereit.mp4` an `POST /lipsync`,
  Zeitlimit 900 Sekunden. Das Ergebnis zählt nur, wenn es eine Bildspur hat und seine Dauer höchstens 0,5 Sekunden
  vom Tonstück abweicht.
- Ergebnisse liegen unter `<ablage>/<kennung>/<fassung>/lippen/<prüfsumme des tonstücks>.mp4`. Derselbe Ton derselben
  Fassung löst keinen zweiten Lauf aus.
- Je Szene höchstens `WERKBANK_LIPPEN_MAX_S` Sekunden Lippen-Bewegung (Vorgabe 40). Was darüber liegt, zeigt das
  Standbild, und das Werk bekommt einen Hinweis.
- Immer ein Lauf zur Zeit, auch über Prozesse hinweg (Arbeiter und Regie): Vor jedem Lauf wird die Sperrdatei
  `<ablage>/lippen.sperre` exklusiv angelegt und danach entfernt. Ist sie da, wird alle 2 Sekunden neu versucht, bis
  zu 960 Sekunden; eine Sperrdatei, die älter als 960 Sekunden ist, gilt als liegen geblieben und wird übernommen.

### Einbau in die Szene

- Fenster der großen Figur: die ganze Szene, wenn die Figur des Rahmens groß gezeichnet wird; dazu, mit und ohne
  Takt, jeder Schritt der Vorlage `avatar`. Trifft beides in einer Szene zusammen, bekommt jedes Fenster seinen
  eigenen Lauf.
- Je Fenster liegt der Lippen-Clip als `lippen-<i>.mp4` neben der Seite und steht als stummes
  `<video class="figurclip">` in der Figur, über den drei Bildern, mit eigener Spur.
- Hat die Figur ein Kennzeichen (`erklaer["kennzeichen"]`, bei Personen immer „KI-generiert“), steht es in jeder Szene
  des Videos im Bild, quer und hochkant, auch wo die Beschriftung der Figur sonst fehlt.
- Ohne Personen-Figur entsteht dieselbe Seite wie heute, Byte für Byte.

### Warten und Scheitern

| Lage | Verhalten |
| --- | --- |
| Figur der Marke ist eine Person, Baustein aus oder Laufzeit antwortet nicht | Das Video wartet vor dem Sprechen, Hinweis einmal je Werk und Tag |
| Clip der Person lässt sich nicht holen oder nicht vorbereiten | Das Video wartet vor dem Sprechen, eigener Hinweis |
| Ton ist gesprochen, ein Lauf scheitert oder läuft ins Zeitlimit | Dieses Fenster zeigt das Standbild, Hinweis; nichts wird neu gesprochen |
| Szene wird aus behaltenem Ton neu gerendert | Lippen-Clips kommen aus dem Speicher; fehlt einer und läuft die Laufzeit nicht: Standbild mit Hinweis |

### Schnittstelle für die Video-Regie

Die Regie ruft dieselben Funktionen wie der Arbeiter:

- `lippen.figur_felder(werte, holen_bild, holen_clip) -> dict`: die Felder der Figur für `erklaer` (Kennung, Name,
  Schild, Ablage, Fassung, Art, Pfad von `bereit.mp4`, Kennzeichen) oder leer mit Grund.
- `lippen.Lippen(url, kennung, fassung, bereit, max_s)` mit `clip(wav, ab_s, dauer_s) -> Path | None` und den
  Zählern `ausfaelle` und `gekappt`. `clip` antwortet aus drei Gründen mit nichts: Obergrenze je Szene erreicht
  (`gekappt` steigt), Lauf gescheitert (`ausfaelle` steigt) oder eingestellt nach einem Zeitlimit oder einem
  aufgegebenen Warten auf die Sperre (`ausfaelle` steigt, und die nur lesbare Eigenschaft `eingestellt` ist True;
  danach läuft diese Instanz nicht mehr). Wer `Lippen` ruft, unterscheidet die Gründe an den Zählern und an
  `eingestellt`. Der Arbeiter hält die Laufzeit nach `eingestellt` `lippen.SPERRE_S` lang für nicht bereit.
- `video_slides.figur_von(erklaer)` statt `figur_dateien(erklaer["figur"])`, `video_slides.figur_fenster(plan,
  dauer_s, erklaer)` und das Feld `figur_clip` an Rahmen und Avatar-Schritt.

Die Werte einer Marke holt die Regie über das vorhandene `video_setup.holen` und `video_setup.werte`. Ihre eigene
Bau-Datei passt die Sitzung der Video-Regie an.

## Speicher

Der Lauf vom 23.12.2026 hielt alle 1750 Bilder des Ausgangsvideos im Speicher. Drei Hebel, in dieser Reihenfolge:

1. Kurzer vorbereiteter Clip (250 Bilder statt 1750). Kostet nichts an der Laufzeit und steckt in diesem Entwurf.
2. Die Laufzeit hält das Modell geladen und bereitet eine Figur einmal vor. Umbau im privaten Repository, eigener Bau.
3. Die Laufzeit außerhalb der Docker-VM. Nur, wenn 1 und 2 nicht reichen.

**Messlauf vor dem Ausrollen** (kein Code, braucht das Zeichen der Koordination und ein freies Zeitfenster): ein
vorbereiteter 10-Sekunden-Clip, einmal mit 8 und einmal mit 30 Sekunden Ton; gemessen werden Dauer und der tiefste
Stand des freien Speichers der VM. Passt der Lauf neben die anderen Dienste, darf die Laufzeit dauerhaft laufen. Wenn
nicht, bleibt es beim Zeitfenster: Die Laufzeit wird von Hand gestartet, wartende Videos entstehen dann von selbst.

## Antworten des Betreibers vom 24.12.

Über die Koordination, sinngemäß und ohne Namen wiedergegeben:

- **Die Figur gehört zur Marke**, wie Unterlagen und Stimmen. Das ist der gewählte Weg; er ist damit bestätigt.
- **Es geht um mehrere Personen und um andere Menschen.** Je Marke kann es mehrere Personen geben. Der Entwurf
  trägt das: Die Sammlung der Marke fasst beliebig viele Personen, das Video-Setup nennt eine davon.
- **Die Einwilligung je Person ist Pflicht.** Ohne sie gibt es keine Personen-Figur, und was es nicht gibt, kann
  keine Szene bestellen: Die Tabelle nimmt eine Person nur mit Art der Einwilligung, Bestätiger und Zeitpunkt an,
  und das Hochladen speichert ohne das Kästchen nichts. Festgehalten wird, wer wann bestätigt hat. Die Einwilligung
  selbst (das Schriftstück) liegt in Stufe 1 nicht im Haus; siehe „Danach“.
- **Clips gibt der Betreiber her.** Niemand lädt Videos aus dem Netz oder aus seinen Konten. Der Entwurf kennt
  nur das Hochladen auf der Markenseite.
- **Stimmen sollen per Sprache bestellbar sein.** Dafür gibt es einen eigenen Entwurf (siehe „Danach“).

## Festlegungen ohne sein Wort

- **Kleiner Kreis:** Standbild. Lippen dort würden die Rechenzeit vervielfachen.
- **Eine Figur je Marke zur Zeit:** Welche Person ein Video zeigt, bestimmt das Video-Setup der Marke, nicht das
  einzelne Video.
- **Zuschnitt:** Mitte, wählbar Anfang oder Ende der längeren Kante. Ein Paket zur Gesichtserkennung wäre neu im
  Arbeiter und ist nicht Teil dieses Baus.

## Was dem Bau überlassen bleibt

Lage und Größe des Kennzeichens im Bild; die CSS-Regeln der Figur mit Clip; die Sätze der Oberfläche im Ton der
Nachbarsätze; wie viele Lippen-Clips je Fassung im Speicher bleiben (Vorgabe: die 40 jüngsten).

## Ungeprüft

- Ob der Renderer ein `<video>` in der runden, wippenden Figur richtig zeichnet. Bekannt ist nur das Vollbild.
- Ob der Server am Mini-PC 48 MB in einem Stück annimmt (Zwischenstationen können kleinere Grenzen haben).
- Wie gut die Lippen bei einem Clip aus dem Alltag aussehen. Die Probe hatte ein ruhiges Gesicht von vorn.

## Danach

1. Anschluss der Video-Regie (ihre Sitzung).
2. Stimm-Aufnahmen und Stimmen der Marke, auch per Sprache bestellt: eigener Entwurf in
   `docs/superpowers/specs/2026-12-24-stimme-aus-aufnahme-design.md`. Der Agent bekommt ein schmales Werkzeug und
   nicht den ganzen Werkzeug-Anschluss des Stimm-Anbieters; sonst hätte er alle bezahlten Funktionen in der Hand.
3. Umbau der Laufzeit (Hebel 2), wenn der Messlauf es verlangt.
4. Je Video eine andere Person der Marke: Der Auftrag nennt eine Figur, der Server prüft, dass sie der Marke gehört,
   und gibt dem Arbeiter deren Angaben statt der gewählten. Das ändert die Funktion, die dem Arbeiter das Setup
   gibt, und ist deshalb ein eigener kleiner Bau nach Stufe 1.
5. Das Schriftstück der Einwilligung bei der Person ablegen (eine Datei im Ordner der Marke, nur auf ihrer
   Markenseite sichtbar, beim Widerruf mit gelöscht).
6. Videos in Arbeit beim Widerruf anhalten, statt sie mit den schon gebauten Szenen der Person fertig zu bauen.
7. Die Ablage beider `marketing-api` gegen die Datenbank abgleichen: Clips von Personen, die es nicht mehr gibt,
   entfernen (etwa nach einem Widerruf über die andere API).
8. Der Hinweis am fertigen Video prüft nur beim Zusammenfügen. Gebaut in der Schlusswelle: Der Arbeiter vermerkt je
   Auftrag Kennung und Fassung jeder Person einer Szene, bevor er deren Clip meldet, vergleicht den Vermerk direkt vor
   dem Zusammenfügen mit der Liste der gültigen Personen (dieselbe Abfrage und Regel wie das stündliche Aufräumen) und
   gibt `person_widerrufen_f<n>`, sonst `person_ungeprueft_f<n>` bei nicht lesbarer Liste, bei einem Vermerk, der da
   ist, sich aber nicht lesen lässt, oder wenn das Vermerken scheiterte (nur im Speicher gemerkt). Ein Hinweis, der
   nicht ankommt, wird über die Meldungen zum Nachholen neu geschickt; jeder Durchlauf frischt den Vermerk der
   Aufträge auf, die er bearbeitet. Die Prüfseite zeigt den Satz, solange das Video die Fassung `n` ist. Offen: ein
   Widerruf nach dem Zusammenfügen; ein gescheitertes Vermerken oder ein nicht nachgeholter Hinweis vor einem
   Neustart des Arbeiters; der Vermerk vergisst keine Person, deren Szene später ohne sie neu gebaut wurde.
9. Die Prüfseite zeigt die Hinweise zu Lippen, Person und Bildfigur (gebaut in der Schlusswelle); die Hinweise zu
   Szenen ohne Lippen-Bewegung oder ohne Figur stehen dort nur am Tag des Hinweises und nennen die Szene nicht.

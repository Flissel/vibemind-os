# Song-Reel

Ein Musikvideo im Hochformat zu einem eigenen Song: Figuren singen, der Mund klappt nur in gemessenen Wortzeiten,
Schnitte, Ball und Sprünge liegen auf den gemessenen Schlägen. Alles zeichnet das Programm selbst, ohne Modell, ohne
Netz und ohne Kosten. Das Song-Reel ist eine Form des Kurzvideos neben dem Strich-Reel.

| Datei (`spaces/marketing/workers/`) | Aufgabe |
| --- | --- |
| `song_lesen.py` | Auftragsdatei lesen und prüfen; nur Standardbibliothek und ASCII, damit Sales es byte-gleich übernehmen kann |
| `songfiguren.py` | Figuren mit Klappmund und Schauplätze aus dem Ordner am PC, sonst gezeichneter Ersatz |
| `songfilm.py` | Zeitplan, Mund, Bilder, Ton, Film; auch als Aufruf ohne Werkbank |
| `werkbank_song.py` | Schalter, Song-Daten vom Musik-Dienst, Gliederung und Szenen für die Werkbank |

## Einstellungen am PC

| Variable | Vorgabe | Wirkung |
| --- | --- | --- |
| `WERKBANK_SONG` | leer = aus | nur `1` baut; sonst wartet das Reel mit Hinweis |
| `MARKETING_SONG_FIGUREN_ORDNER` | leer | Ordner mit Figuren und Schauplätzen; leer heißt gezeichneter Ersatz |
| `MUSIK_STUDIO_URL` | `http://127.0.0.1:8148` | Musik-Dienst, wie im Video-Claw |

## Auftragsdatei

```json
{
  "titel": "AMPELLIED",
  "thema": "Warten an der Ampel",
  "song": "ampellied",
  "rollen": {"saenger": "igel", "partner": "ente", "gaeste": ["frosch", "maus"]},
  "schauplatz": "platz-nacht",
  "vorspiel": {"art": "party"},
  "szenen": [
    {"ab_zeile": 0, "art": "spiel"},
    {"ab_zeile": 2, "art": "nah", "wer": "partner", "zeichen": "herz"},
    {"ab_zeile": 3, "art": "tanz"}
  ],
  "zwischenspiel": {"art": "party"},
  "schluss": {"gross": "Immer noch rot?", "klein": ["Schreib es in die Kommentare."], "marke": "Muster"}
}
```

Pflicht sind `titel`, `song`, `rollen.saenger`, `szenen` und `schluss.gross`. `ab_zeile` zählt ab 0 in den `textzeilen`, die
der Musik-Space zum Song liefert (`spaces/musik/docs/SONG-FUER-VIDEO.md`); die erste Szene beginnt bei 0. Der Songtext
selbst steht nie in der Auftragsdatei. In der Konzeptseite liegt dieses Objekt im Datenblock unter `song`.

| Art | Bild | Parameter |
| --- | --- | --- |
| `spiel` | Ball über ein Netz, ein Ballwechsel je Schlag, wer spielt, springt auf dem Schlag | braucht Partner |
| `tanz` | beide spiegelgleich, ein Schritt je Schlag | braucht Partner |
| `nah` | eine Figur groß vor Strahlen | `wer` (`saenger`, `partner`), `zeichen` (`herz`, `frage`, `ausruf`) |
| `beide_nah` | Kopf an Kopf, ein Herz schlägt im Takt | braucht Partner |
| `allein` | eine Figur klein auf dem großen Platz | `wer` |
| `party` | alle zwei Schläge ein anderes Bild aus Spiel, Gästen und Tanz | braucht Partner |
| `wolke` | beide nebeneinander auf einer Wolke, Herzen steigen | braucht Partner |

`vorspiel` läuft bis zur ersten sicheren Zeile (ohne Angabe: die erste Szene). `zwischenspiel` läuft in Pausen ab 6 Sekunden
ohne gemessenes Wort (ohne Angabe: die laufende Szene bleibt stehen). Es singt immer nur der Sänger.

Unsichere Zeilen bekommen keinen Schnitt und keinen Text. Fehlen Songtext, Wortzeiten oder Schläge, entsteht kein Reel,
sondern ein Satz, der sagt, was fehlt.

## Figuren-Ordner

```
<Ordner>/figuren/igel.png       die ganze Figur von vorn vor einfarbigem Grün oder Blau, Mund geschlossen
<Ordner>/figuren/igel.json      die Angaben dazu
<Ordner>/orte/platz-nacht.png   Schauplatz im Hochformat, wird füllend zugeschnitten
```

```json
{"mund": [319, 537, 453, 555], "kopf": [110, 665], "freistellen": "gruen", "mass": 1.0, "haut": [270, 523]}
```

Alle Zahlen außer `mass` sind Pixel im Bild.

- `mund`: Kasten um den gemalten Mund, `[x0, y0, x1, y1]`. Seine Breite ist auch die Breite der Mundhöhle.
- `kopf`: linker und rechter Rand des Kopfes, `[x0, x1]`. Danach wird die Figur skaliert; die Mitte ist ihre Achse.
- `freistellen`: `gruen` oder `blau`. Grüne Figuren brauchen Blau.
- `mass` (freiwillig, 0,5 bis 2): Korrektur, wenn eine Figur neben den anderen zu groß oder zu klein wirkt.
- `haut` (freiwillig): eine Stelle mit der Farbe, die den gemalten Mund beim Singen überdeckt.

Namen bestehen aus Kleinbuchstaben, Ziffern, `-` und `_`. Bilder gehören nie in dieses Repo. Was fehlt oder kaputt ist, wird
durch eine gezeichnete Figur ersetzt; das steht als Hinweis am Video.

## Reel aus Dateien bauen

Im Wurzelordner von vibemind-os. `song.json` ist die Antwort von `GET /songs/<id>/video`.

```
python -m spaces.marketing.workers.songfilm auftrag.json song.json                                  # nur prüfen, Zeitplan zeigen
python -m spaces.marketing.workers.songfilm auftrag.json song.json reel.mp4 --figuren <Ordner>      # bauen
```

## In der Werkbank

Der Arbeiter teilt das Reel in 2 bis 6 Szenen von etwa einer Minute, jede ab einer sicheren Textzeile. Die Song-Daten legt er
beim Anlegen der Szenen unter `%LOCALAPPDATA%\VibeMind\werkbank\<Auftrag, 8 Zeichen>\song\song.json` ab, damit alle Teile
denselben Stand nehmen. Die Tondateien müssen auf demselben Rechner liegen wie der Arbeiter.

Beim Zusammenfügen bleibt das Bild der Szenen, wie es ist; der Ton kommt noch einmal aus dem ganzen Song (-15 LUFS). Die
Szenenclips haben eigenen Ton nur zum Ansehen. Die Hintergrundmusik der Marke wird bei dieser Form nicht untergelegt.

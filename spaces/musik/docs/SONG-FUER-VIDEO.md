# Song für ein Musikvideo

Was der Musik-Space dem Video-Planer zu einem Song liefert: Dauer, Tondateien,
Schläge, Textzeilen mit Zeiten und Wortzeiten.

| Weg | Aufruf |
| --- | --- |
| MCP | `song_fuer_video(song)` |
| JSON | `GET http://127.0.0.1:8148/songs/<id>/video` |

Volle Pfade in `song` und `stimme` gibt es nur über die lokale JSON-Route; das
MCP-Werkzeug nennt in jedem Kanal nur die Dateinamen.

Der Aufruf liest nur und misst nichts. `<id>` kommt aus `bestand_zeigen`.

## Antwort der JSON-Route

```json
{
  "ok": true,
  "version": 1,
  "id": "mein-lied",
  "titel": "Mein Lied",
  "herkunft": "suno-eigen",
  "sekunden": 184.32,
  "bpm": 92.3,
  "song": "D:\\daten\\songs\\mein-lied.wav",
  "stimme": "D:\\daten\\songs\\mein-lied.stimme.wav",
  "sprache": "de",
  "schlaege": [0.512, 1.161, 1.811],
  "textzeilen": [
    {"text": "Blaue Wagen rollen", "ab": 9.88, "bis": 12.4, "woerter": 3, "treffer": 3, "sicher": true},
    {"text": "Gruene Tueren stehen offen", "ab": null, "bis": null, "woerter": 4, "treffer": 1, "sicher": false}
  ],
  "wortzeiten": [{"ab": 9.88, "bis": 10.3, "wort": "Blaue"}],
  "wortzeiten_quelle": "stimme",
  "fehlt": []
}
```

Alle Zeiten sind Sekunden ab Songanfang.

| Feld | Bedeutung |
| --- | --- |
| `bpm` | Gesamttempo, `null` ohne Messung. Nur zur Orientierung; für Schnitte gilt `schlaege`. |
| `song`, `stimme` | Absolute Pfade auf dem Rechner des Dienstes, über MCP nur Dateinamen. `stimme` ist `null`, wenn der Song nicht getrennt ist. |
| `schlaege` | Gemessene Schlagzeiten, kein festes Raster. Welcher Schlag die Eins ist, steht hier nicht. |
| `textzeilen` | Alle Zeilen in Textfolge, ohne Abschnittsmarken. Zeilen über 44 Zeichen sind am Komma geteilt. |
| `ab`, `bis` | Anfang des ersten und Ende des letzten **gefundenen** Worts. Fehlt das erste oder letzte Wort (`treffer` < `woerter`), ist die Zeile in Wahrheit etwas länger. |
| `sicher` | `true`, wenn mindestens die Hälfte der Wörter gefunden wurde. Sonst sind `ab` und `bis` `null`: Es wird nichts geraten. |
| `wortzeiten` | Alles Gehörte, zeitlich sortiert, auch Wörter, die nicht im Songtext stehen. Die Schreibweise ist die des Erkenners; für die Anzeige gilt `textzeilen`. |
| `wortzeiten_quelle` | `stimme` (getrennte Spur) oder `song` (ganzer Mix, ungenauer). |
| `fehlt` | Teilmenge von `songtext`, `schlaege`, `wortzeiten`. Leer heißt: alles da. |

Nicht gemessene Felder sind `null`. Eine leere Liste ist ein Messergebnis, etwa
`"wortzeiten": []` bei einem Instrumental. Solange `wortzeiten` in `fehlt`
steht, ist jede Zeile unsicher.

Ein Fehler ist `{"ok": false, "fehler": "<Grund>"}`, zum Beispiel bei einem
unbekannten Song oder einer ungültigen Herkunft. Die JSON-Route antwortet auch
dann mit 200; 404 kommt nur bei einer ID, die keine sein kann.

## Was fehlt, nachholen

| `fehlt` | Abhilfe |
| --- | --- |
| `songtext` | `songtext_nachtragen(song, text?, sprache?)` oder `dj-set songtext --song <id> [--text-datei <datei>] [--sprache de]`. Ohne Text wird der Tag der Eingangsdatei gelesen, die noch im Eingang liegen muss. |
| `schlaege`, `wortzeiten` | `song_messen(song, sprache?)`, `POST /songs/<id>/messen` mit `{"sprache": "de"}` oder `dj-set song-messen --song <id> --sprache de`. |

Werkzeug und Route bestellen einen Auftrag; seinen Stand zeigt
`auftrag_zeigen` oder `GET /auftraege/<auftrag>`. Neue Songs bekommen ihren Text
beim Aufnehmen aus dem ersten Tag, dessen Name mit `lyrics` beginnt. Die Sprache
wird daraus nicht abgeleitet, denn das Kürzel im Tag-Namen sagt nicht sicher,
in welcher Sprache gesungen wird.

Ändert sich der Text, werden vorhandene Wortzeiten sofort neu zugeordnet.
Ändert sich die Sprache, fallen sie weg und müssen neu gemessen werden.

## Voraussetzung

Die Wortzeiten misst faster-whisper (Modell `small`, CPU). Es ist ein
optionales Extra der Studio-Umgebung:

    pip install -e ".[woerter]"
    python -c "import faster_whisper; faster_whisper.download_model('small')"

Fehlt Paket oder Modell, scheitert der Auftrag mit genau diesem Hinweis, und
die Schläge bleiben gespeichert.

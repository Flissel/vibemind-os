# Entwurfsdienst

Baut aus einer Idee oder einem Konzept einen klickbaren Prototyp und zeigt ihn im Browser des Betreibers.
Der Dienst nimmt Aufträge an, lässt ein eigenes Entwurfswerkzeug arbeiten, kopiert das Ergebnis und liefert
nur diese Kopie aus. Er läuft am PC, bindet nur `127.0.0.1` und braucht nur die Standardbibliothek von
Python 3.11.

Stand: Stufe 1, gebaut und eingerichtet (`umgebung/README.md`). Der erste echte Lauf am 24.12.2026 ergab keine Seite.
Die Ursache ist behoben, ein neuer echter Lauf steht aus, siehe [Was ungeprüft ist](#was-ungeprüft-ist). Entwurf und Gründe:
`docs/superpowers/specs/2026-12-23-entwurfsdienst-design.md`.

## Die Teile

```text
Besteller (ein Programm mit Dienstschlüssel)        Browser des Betreibers
        │                                                   │
        ▼                                                   ▼
  Steuerung, Port 8180 ──► Ablage (SQLite) ◄── Auslieferung, Port 8181
                              │      ▲                      │
                              ▼      │                      ▼
                             Läufer ─┴────────► Ordner der Fassungen
                              │  holt das Aussehen der Marke
                              │  fragt vor jedem Lauf den Tageszähler
                              ▼
                  Entwurfswerkzeug, Port 7456, nur über HTTP
```

| Datei | Aufgabe |
| --- | --- |
| `dienst.py`, `einstellungen.py` | Start, Ende, Einstellungen |
| `steuerung.py` | bestellen, zeigen, abbrechen |
| `auslieferung.py` | fertige Prototypen zeigen |
| `netz.py` | gemeinsame HTTP-Grundlage der beiden |
| `ablage.py` | Aufträge und Ordner der Fassungen |
| `laeufer.py` | ein Lauf zur Zeit, vom Auftrag bis zur Fassung |
| `werkzeug.py` | die einzige Stelle, die mit dem Entwurfswerkzeug spricht |
| `einsammeln.py`, `pfade.py` | Dateien holen und jeden Pfad prüfen |
| `aussehen.py`, `auftragstext.py` | Markenaussehen und Wortlaut des Auftrags |
| `zaehler.py` | Tageszähler |

## Steuerung

Jede Anfrage braucht den Dienstschlüssel im Kopf `X-Entwurf-Key`, auch `/health`. Anfragen mit einem
`Origin`-Kopf werden abgelehnt, damit keine Webseite bestellen kann.

| Weg | Wirkung |
| --- | --- |
| `POST /auftraege` | bestellt; `201` mit `{"auftrag", "stand", "schon_bestellt"}` |
| `GET /auftraege/<kennung>` | Stand, Fassung, Dauer, Fehlersatz, Vermerke |
| `POST /auftraege/<kennung>/abbrechen` | bricht ab; `409`, wenn der Auftrag schon beendet ist |
| `GET /health` | `{"status": "ok"}` |

Eine Bestellung (`Content-Type: application/json`):

```json
{
  "titel": "Stadtfest-App",
  "beschreibung": "Besucher sehen das Programm und einen Lageplan.",
  "marke": "stadtfest",
  "herkunft": {"art": "ideen", "kennung": "17"}
}
```

`marke` darf fehlen, `herkunft.art` ist `ideen` oder `rowboat`. Ist für dieselbe Herkunft noch ein Auftrag
offen, kommt dieser mit `200` und `"schon_bestellt": true` zurück. Die Stände sind `wartet`, `baut`, `fertig`,
`fehler` und `abgebrochen`.

## Ein Lauf

1. Der Läufer holt das Markenaussehen, legt im Entwurfswerkzeug ein Projekt an und lädt das Aussehen hoch.
2. **Erst jetzt, unmittelbar vor dem Lauf, zählt der Tageszähler.** Endet ein Auftrag vorher, weil das Werkzeug
   nicht antwortet oder ablehnt, weil er abgebrochen wird oder der Dienst endet, kostet er nichts vom Tag. Lehnt
   der Zähler ab, startet kein Lauf, und der Auftrag endet mit `fehler`; das angelegte Projekt bleibt im Werkzeug.
3. Ein gezählter Lauf wird höchstens einmal gebucht, als `ok` oder `fehler`. Er bleibt auch dann gezählt, wenn
   der Start scheitert oder jemand abbricht.
4. Ist der Lauf fertig, kopiert der Dienst die Dateien. Antwortet das Werkzeug bei der Dateiliste oder einer Datei
   nicht, versucht er es nach einer kurzen Pause genau einmal wieder. Lehnt es ab, gilt das sofort.

Was der Dienst nicht übernimmt, steht als Vermerk im Auftrag: falsche Endung, zu groß, mehr als 500 Dateien,
unsicherer Name. Dateien, bei denen ein Teil des Pfads mit einem Punkt beginnt (`.git/…`, `.claude/settings.json`,
`.env.json`), holt er nie; sie zählen nicht zu den 500, und die Auslieferung lehnt solche Pfade ebenfalls ab.

## Auslieferung

`http://127.0.0.1:8181/<kennung>/` zeigt die neueste Fassung, `…/<kennung>/fassung/<n>/` eine bestimmte. Solange
es keine gibt, steht dort der Stand; die Seite lädt sich beim Warten selbst neu.

Einen Prototyp hat ein Modell gebaut, vielleicht nach Text aus dem Netz. Er gilt deshalb als fremd:

- **Inhaltsrichtlinie mit `sandbox`** auf jeder Antwort: keine Cookies, kein Speicher, kein `fetch`, keine
  Formulare, keine Skripte, Stile, Bilder oder Schriften aus dem Netz.
- **Rahmenseite.** Keine Richtlinie hindert eine Seite daran, sich selbst zu einer anderen Adresse zu schicken,
  etwa zu einem anderen Dienst auf diesem Rechner. Das kann nur eine Seite darum herum. Wer einen Prototyp
  öffnet, bekommt deshalb eine eigene Seite ohne Skripte, die ihn in einem Rahmen zeigt und dort nur Adressen
  dieses Dienstes zulässt. Die Adresszeile zeigt dadurch keine Unterseiten an.
  Die Browser-Ansicht der Claude-App lädt in einem Rahmen mit `sandbox` keine weiteren Dateien von diesem Rechner,
  gemessen am 24.12.2026 auch an einer Testseite ohne diesen Dienst. Prototypen erscheinen dort ohne Gestaltung.
  Edge, Electron 33.3.1 (VibeMind-App) und Electron 39.2.7 (Rowboat) zeigen sie richtig. Die `sandbox` bleibt.

Gemessen in Chrome und Edge kamen nicht durch: Umleitung per Skript, Meta-Refresh, einfache Links, `_top`,
`_blank`, Formulare, `fetch`, Beacon, Bilder, `prefetch` und Speculation Rules.

**Bekannter Rest.** Drei Wege nach außen schließt keine Richtlinie:

1. WebRTC: Mit einer Gegenstelle, die mitspielt, kann ein Prototyp Daten senden und empfangen. Gewöhnliche
   HTTP-Dienste erreicht er so nicht.
2. `<link rel="prerender">`: Der Browser schickt von selbst ein `GET` an eine fremde Adresse. Die Antwort
   bekommt der Prototyp nicht zu sehen.
3. Klickt der Betreiber einen fremden Link bewusst mit Strg oder der mittleren Maustaste an, öffnet er sich in
   einem neuen Tab. Auch davon sieht der Prototyp keine Antwort.

## Einstellungen

Alle kommen aus der Umgebung. Ist eine unbrauchbar, startet der Dienst nicht und nennt ihren Namen, nie den Wert.

| Einstellung | Vorgabe | |
| --- | --- | --- |
| `ENTWURF_SCHLUESSEL` | Pflicht | Dienstschlüssel, mindestens 16 ASCII-Zeichen ohne Leerzeichen |
| `OD_API_TOKEN` | Pflicht | Zugang zum Entwurfswerkzeug |
| `ENTWURF_WERKZEUG_URL` | `http://127.0.0.1:7456` | nur `127.0.0.1`, ohne Schrägstrich am Ende |
| `ENTWURF_DATEN` | `%LOCALAPPDATA%\VibeMind\entwurf` | Aufträge und Fassungen |
| `ENTWURF_PORT` | `8180` | Steuerung |
| `ENTWURF_AUSLIEFERUNG_PORT` | `8181` | Auslieferung |
| `ENTWURF_MARKE` | `MARKETING_MANDANT` | Marke für Bestellungen ohne Marke; ausdrücklich leer heißt neutral |
| `MARKETING_API_URL` | `http://127.0.0.1:5510` | liefert das Markenaussehen |
| `MARKETING_AUSSEHEN_KEY` | leer | Schlüssel dafür; ohne ihn wird neutral gebaut |
| `VIBEMIND_BUDGET_MODUL` | leer | Datei des Tageszählers; ohne sie wird **nichts gebaut** |

`ENTWURF_SCHLUESSEL` und `OD_API_TOKEN` gehen auch als `<NAME>_FILE` mit dem Pfad einer UTF-8-Datei. Ist eine
Datei genannt, gilt nur sie. Leerraum am Anfang und Ende zählt nirgends.

Fehlt der Tageszähler, warnt der Dienst beim Start. Bestellungen enden dann vor dem Lauf mit "Der Tageszähler
antwortet nicht".

## Starten und beenden

Aus dem Wurzelordner des Repos:

```sh
python -m spaces.entwurf
```

Strg+C oder Strg+Pause beendet den Dienst nach wenigen Sekunden mit `0`, auch wenn das Entwurfswerkzeug
gerade hängt. Kann er nicht starten, steht ein Satz auf stderr, und der Rückgabewert ist `2`. Das Protokoll
geht nach stderr und enthält weder Schlüssel noch Auftragstexte.

Der Dienst bindet beide Ports, bevor er etwas anfasst. Eine zweite Instanz auf denselben Ports ändert also
nichts. Je Datenordner darf nur ein Dienst laufen, auch auf anderen Ports. Ein Lauf, den das Ende unterbricht,
steht nach dem nächsten Start auf `fehler`; das gilt auch, wenn der Prozess hart beendet wurde.

### Noch offen außerhalb dieses Repos

Diese Schritte liegen im äußeren Repo und sind nicht Teil dieses Ordners:

- eine Zeile `entwurf` mit `klasse: auftrag` in der Budget-Datei, sonst lehnt der Tageszähler jeden Lauf ab,
- die drei Ports 8180, 8181 und 7456 in der Port-Liste,
- ein Eintrag in der Startliste.

Das Modul des Tageszählers braucht PyYAML. Der Dienst lädt es in seinen eigenen Prozess, also muss PyYAML in
genau dem Python installiert sein, das den Dienst startet. Fehlt es, wird nichts gebaut.

## Testen

```sh
python -m pytest spaces/entwurf -q -W error -p no:cacheprovider --basetemp <Ordner auf C:>
```

Die Tests nehmen freie Ports, eigene Ordner und einen Platzhalter für das Entwurfswerkzeug. Sie rufen kein
Modell auf.

## Was ungeprüft ist

**Der erste echte Lauf (24.12.2026) ergab keine Seite.** Open Design arbeitet in der Vorgabe in zwei Läufen: Der erste
plant nur, danach startet von selbst ein zweiter und baut. Der Dienst nahm das Ende des ersten für das Ende des
Auftrags. Behoben ist das durch `OD_NEXT_STRATEGY_ROLLOUT=off` in `umgebung/abteil.sh`, damit baut ein einziger Lauf.
Nach einem vorübergehenden Fehler kann Open Design die CLI darin noch bis zu zweimal starten; der Tageszähler bucht
einen. `skipDiscoveryBrief` schaltet den Fragebogen ab, der Auftragstext verbietet jede Rückfrage.

Danach lief ein Auftrag durch das echte Werkzeug (0.27.4) bis zur fertigen Fassung, mit einer Attrappe an der Stelle
der Agenten-CLI. Belegt sind damit Anlegen, Hochladen, Start, Stand und Abholen. Der Platzhalter in
`tests/platzhalter.py` stellt nur nach, was wir annehmen.

Der zweite echte Lauf (24.12.2026) baute in 177 Sekunden mit einem einzigen Lauf drei brauchbare Seiten. Offen sind:

- ob das Modell die Anmeldung über den Vermittler annimmt (`umgebung/README.md`, Abschottung),
- wie viele Modellaufrufe ein Lauf braucht; davon hängt eine Grenze je Lauf ab (`umgebung/README.md`, Modellaufrufe zählen),
- ob `POST /api/runs/<id>/cancel` einen Lauf wirklich abbricht.

Fehlt der Weg zum Abbrechen, läuft ein abgebrochener Lauf im Werkzeug zu Ende, und der nächste wartet
höchstens 30 Minuten darauf.

Dateien holt der Dienst über `files/<pfad>`, weil `raw/<pfad>` HTML durch die Vorschau des Werkzeugs schickt.
Weicht die Größe trotzdem von der Dateiliste ab, steht das als Vermerk im Auftrag. Offen ist auch, ob das
Werkzeug die Dateien zum Markenaussehen beachtet.

## Was Stufe 1 nicht enthält

- Änderungen an einem fertigen Prototyp und damit mehr als eine Fassung (Stufe 2)
- Bestellen aus Rowboat (Stufe 3)
- Bilder, Videos und Musik, Veröffentlichen ins Netz, Läufe ohne Auftrag eines Menschen
- Aufräumen alter Fassungen; sie bleiben liegen
- Installation und Abschottung des Entwurfswerkzeugs

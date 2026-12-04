# Project Space (Coding): Anzeige, Stufen, Absichten

- **Stand:** 23.11.2026, Entwurf der Coding-Sitzung. Noch nicht vom Nutzer bestätigt.
- **Kennungen:** Verzeichnis `coding`, App `projects` („Project Space"), Agent `brain-coder`.
- **Entscheid des Nutzers am 23.11.:** Die Coding-Engine ist das Ziel, nicht der schlanke Weg als Ersatz. Die
  Abschnitte 2 bis 4 (Anzeige, Stufen, Eingabe) gelten weiter. Abschnitt 1 („Welche Dienste") und die Werkzeuge in
  Abschnitt 5 beschreiben den Stand davor; die Pipeline wird die Hülle um die Engine. Siehe `ENGINE_BESTAND.md`.
- **Gilt für:** Abnahmepunkt 7 („aufgeschrieben, was der Space anzeigen soll") und die Schnittstellen aus
  Abschnitt 8a des Auftrags.

## 1. Bestandsaufnahme (gemessen 23.11.2026, nur lesend)

### Was läuft

| Teil | Befund |
|---|---|
| Gehirn `127.0.0.1:5000` | antwortet (`/api/health` 200). Verzeichnis geladen, 16 Spaces, keine Fehler (`/api/health/space-registry`). |
| OpenFang `127.0.0.1:4200` | antwortet, Version 0.6.9. |
| Agenten | `brain-coder`, `brain-coder-anthropic`, `brain-coder-openai`, `openclaw-coder`: alle bereit, alle über das Claude-Abo (`claude-code`). Auch `brain-coder-openai` läuft heute über Claude, der Name stimmt nicht mehr. |
| Sprung der App | `coding` → `projects` ist in der App eingetragen; der Sprung funktioniert laut Hülle. |

### Was tot ist

| Teil | Befund |
|---|---|
| Coding-Engine | läuft nicht. Die Ports 8000 (API), 8140, 5173 (Oberfläche), 8090 (Router), 3002 (Gitea), 8444 (VS Code) antworten nicht; im Stack ist kein Coding-Dienst angelegt. |
| Alle acht `code.*`-Ereignisse im Verzeichnis | zeigen auf `coding-engine:…/api/v1/jobs` und scheitern deshalb heute alle. |
| Seite des Project Space in der App | zeigt die Oberfläche der Coding-Engine, also heute nur die Statuskarte „nicht verfügbar". |
| `code.preview.start`, `code.preview.stop` | abgeschaltet, die Engine hat keine solche Route. |
| `code_review`, `code_search` | stehen im Vertrag, haben kein Ausführungsziel. |
| `data/space_capabilities/coding.yml` | nennt 32 Werkzeuge in `spaces/coding/tools/…`; den Ordner gibt es nicht mehr. |
| `spaces/coding/clawcode` | fremder Unterbau (Submodul), im Arbeitsordner leer. Er ist ein Modell-Router für die Engine, kein Weg zu `brain-coder`. |

### Alter Befund vom 03.09.

Gilt nicht mehr. Das Gehirn ruft nicht mehr `/api/start`, sondern `/api/v1/jobs`; Verzeichnis und Fähigkeiten
stimmen mit der Engine überein. Das hilft nur nicht, solange die Engine aus ist.

### Der eigentliche Bruch

`brain-coder` steht im Verzeichnis als Agent des Space, aber **kein Ereignis und keine Fähigkeit führt zu ihm**:

- `code.*` geht an die Engine (aus).
- `coding_task` geht an `brain-coder-openai`, `coding_task_anthropic` an `brain-coder-anthropic`.
- Beide sind einzelne Aufrufe ohne Stufen und ohne Auftrag, den man später nach dem Stand fragen kann.

Dazu zwei kleine Unstimmigkeiten: Die Verteilstelle sucht die Engine auf Port 8000, `scripts/space_reachability.py`
prüft Port 8140.

### Welche Dienste der Weg braucht

- **Vorschlag dieser Sitzung (schlank):** Gehirn, OpenFang, `brain-coder`. Sonst nichts.
- **Alter Weg über die Engine:** zusätzlich neun Dienste (zwei Postgres, Redis, Gitea, VS Code, Egress, API,
  Worker, Router, Oberfläche). Passt nicht in den knappen Speicher und führt nicht über `brain-coder`.

## 2. Was der Project Space anzeigen soll

Eine Seite, drei Bereiche. Quelle ist immer der Auftrag der Pipeline (Abschnitt 3), nie der Text des Agenten.

1. **Auftragsliste (links).** Je Auftrag: Titel, Herkunft (Entwurf oder getippt), laufende Stufe, Zustand,
   Beginn. Neueste oben. Leerer Zustand: „Noch kein Auftrag. Tippe eine Aufgabe oder übergib einen Entwurf."
2. **Stufenleiste (oben).** Die fünf Stufen nebeneinander, jede mit Zustand und Dauer. Die laufende Stufe ist
   hervorgehoben. Fehlgeschlagene Stufe zeigt den Grund in einem Satz.
3. **Ergebnis (Mitte).** Nach Abschluss: Zielordner, Liste der geänderten Dateien, Ausgang der Prüfung
   (bestanden / nicht bestanden, mit Befehl), lokaler Commit, kurzer Bericht. Während des Laufs: letzter Bericht
   der laufenden Stufe.

Zustände der Seite: leer / läuft / fertig / fehlgeschlagen / abgebrochen. Wenn OpenFang oder der Agent nicht
erreichbar ist, steht das als eigene Zeile oben, nicht als leere Seite.

Nicht angezeigt wird: die Oberfläche der Coding-Engine, eine Vorschau der gebauten Anwendung, ein Editor.

**Für die Hülle:** Die Seite liefert der Space selbst aus (wie bei den anderen Spaces). Die Hülle braucht für
die Reiterleiste nur Space, Auftrag, Stufe, Zustand, Ergebnis-Verweis; siehe Abschnitt 3.

## 3. Stufen der Pipeline

| Nr. | Stufe | Was geschieht | Modell nötig |
|---|---|---|---|
| 1 | `annahme` | Entwurf oder getippte Aufgabe prüfen, Auftrag anlegen, Zielordner festlegen | nein |
| 2 | `plan` | `brain-coder` zerlegt in Arbeitsschritte und nennt die Dateien | ja |
| 3 | `bau` | `brain-coder` schreibt den Code im Zielordner | ja |
| 4 | `pruefung` | `brain-coder` führt Tests oder einen Probelauf aus; Dateien werden am Dateisystem nachgeprüft | ja |
| 5 | `abschluss` | Ergebnis festhalten: Dateien, Prüfausgang, lokaler Commit, Bericht | nein |

Zustände je Stufe und je Auftrag: `wartet`, `laeuft`, `fertig`, `fehlgeschlagen`, `abgebrochen`.

Ein Auftrag kostet drei Läufe von `brain-coder`. Bei 30 Läufen je Tag sind das höchstens zehn Aufträge, weniger,
wenn die Prüferin denselben Agenten nutzt.

Felder für den Ereignisweg der App (Abschnitt 8a): Space `coding`, Auftrag = Kennung des Auftrags, Stufe = einer
der fünf Namen, Zustand = einer der fünf Zustände, Ergebnis-Verweis = Kennung des Auftrags (die Seite holt das
Ergebnis selbst). Der Plan-Strom hat heute kein Stufenfeld; das braucht die Coding-Sitzung von der Koordination.

## 4. Eingabe

- **Getippte Aufgabe:** ein Satz oder Absatz. Pflicht: die Aufgabe. Freiwillig: Zielordner.
- **Entwurf aus Software-Design:** Format legt die Software-Design-Sitzung fest. Coding braucht daraus mindestens
  Titel, Aufgabe, Anforderungen als Liste, Annahmekriterien. Noch nicht abgestimmt, nichts fest verbaut.

## 5. Absichten (Vorschlag für das Verzeichnis)

Space `coding`, Agent `brain-coder`. Das Werkzeug ist die Pipeline dieses Space; sie ist **noch nicht gebaut**.
Die Zielangabe unten ist der geplante Ort.

| Absicht | Beispielsätze | Werkzeug | Pflichtangaben | Fester Aufruf oder Modell |
|---|---|---|---|---|
| `coding.auftrag_starten` | „Bau mir ein Skript, das CSV-Dateien zusammenführt." / „Setz den Entwurf Rechnungsexport um." / „Schreib eine Funktion, die Datumsangaben prüft, mit Tests." | `direct:spaces.coding.pipeline:auftrag_starten` | `aufgabe` oder `entwurf` | fester Aufruf zum Anlegen; die Stufen 2 bis 4 brauchen das Modell |
| `coding.stand` | „Wie weit ist der Coding-Auftrag?" / „In welcher Stufe steckt der Bau?" | `direct:spaces.coding.pipeline:stand` | keine (ohne Angabe der neueste Auftrag) | fester Aufruf |
| `coding.ergebnis` | „Zeig mir das Ergebnis vom letzten Coding-Auftrag." / „Welche Dateien hat der Coder geändert?" | `direct:spaces.coding.pipeline:ergebnis` | keine (ohne Angabe der neueste abgeschlossene) | fester Aufruf |
| `coding.liste` | „Welche Coding-Aufträge gibt es?" / „Liste die Projekte im Project Space." | `direct:spaces.coding.pipeline:liste` | keine | fester Aufruf |
| `coding.abbrechen` | „Brich den Coding-Auftrag ab." / „Stopp den Bau." | `direct:spaces.coding.pipeline:abbrechen` | keine (ohne Angabe der laufende Auftrag) | fester Aufruf |

Die acht alten `code.*`-Ereignisse zeigen auf die Engine. Vorschlag: abschalten, solange die Engine aus ist,
damit kein Satz dort hängen bleibt. Das entscheidet die Koordination.

## 5a. Was `coding.stand` und `coding.ergebnis` mit der Engine liefern (Stand 23.11., gebaut)

Ein Entwurf `vibemind.entwurf/1` wird ein Auftrag der Engine. Die Felder kommen bei jeder Abfrage aus den Dateien
der Engine, nicht aus Meldungen:

| Anzeige | Feld | Quelle |
|---|---|---|
| Auftragsliste | `titel`, `herkunft`, `stufe`, `zustand`, `angelegt` | Auftragsbuch der Pipeline, Zustand aus den Aufgabendateien |
| Stufenleiste | `stufen[]` mit `annahme`, `plan`, `bau`, `pruefung`, `abschluss` | `bau` und `pruefung` aus dem Status der Aufgaben, `abschluss` aus der Abschlussdatei der Engine |
| Laufendes Paket | `aktuelles_paket`, `pakete[]` mit `zustand`, `bau`, `pruefung`, `fehler` | je Arbeitspaket eine Aufgabendatei |
| Geschriebene Dateien | `pakete[].dateien` | `output_files` erledigter Aufgaben, nur wenn die Datei auf der Platte liegt |
| Prüfausgang | `pakete[].pruefungen[]` mit `befehl`, `bestanden` | Prüfaufgaben der Engine |
| Ergebnis | `zielordner`, `dateien`, `pruefung`, `dauer_s`, `bericht` | Ausgabeordner; fehlt eine gemeldete Datei, gibt es kein Ergebnis |

Fertig ist ein Auftrag erst, wenn die Engine ihren Abschluss geschrieben hat **und** alle Aufgaben erledigt sind.
`angestossen` sagt, ob der Erzeuger gestartet wurde; ohne Anstoß bleibt der Auftrag auf `wartet`.

## 6. Offen

- Ob der Nutzer den schlanken Weg (Pipeline über `brain-coder`) statt der Coding-Engine will.
- Stufenfeld im Plan-Ereignis des Gehirns.
- Entwurfsformat von Software-Design.
- Ob `brain-coder` im Agenten-Verzeichnis von Rowboat steht (nicht geprüft).
- Welche Werkzeuge `brain-coder` in OpenFang hat; die Einzelabfrage verlangt eine Anmeldung, die diese Sitzung
  nicht benutzt.

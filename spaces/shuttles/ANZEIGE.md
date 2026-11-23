# SWE Design: was der Space anzeigt

Stand 23.11.2026. Vorlage für Felix und Anzeige-Beschreibung für die Hülle. Noch nicht in der App gemessen.
Die Seite liest über den Lesedienst des Space, nicht direkt aus der Datenbank (Entscheid der Koordination).

## Worum es geht

Der Space macht aus einer Anforderung einen Entwurf. Das läuft in sechs Stufen. Der Nutzer soll jederzeit
sehen: welcher Lauf, welche Stufe läuft, was die fertigen Stufen ergeben haben, und am Ende den Entwurf.

## Die Stufen

| Nr. | Kennung | Anzeige | Wer arbeitet |
|---|---|---|---|
| 1 | `anforderung` | Anforderung aufgenommen | fester Aufruf |
| 2 | `klaerung` | Klärung: Kontext, Zielnutzer, Annahmen | Agent |
| 3 | `requirements` | Requirements mit Annahmekriterien | Agent |
| 4 | `architektur` | Architektur: Technik, Bausteine, Daten, Schnittstellen | Agent |
| 5 | `arbeitspakete` | Arbeitspakete mit Bezug zu den Requirements | Agent |
| 6 | `entwurf` | Entwurf geprüft und übergabebereit | fester Aufruf |

Zustand einer Stufe und eines Laufs: `wartet`, `laeuft`, `fertig`, `fehlgeschlagen`, `abgebrochen` (dieselben wie im Project Space).
`fehlgeschlagen` ist vorgesehen, tritt aber noch nicht auf: Eine abgelehnte Abgabe lässt die Stufe auf `laeuft`.
Es läuft immer genau eine Stufe. Eine Stufe wird erst `fertig`, wenn ihr Ergebnis die Prüfung besteht.

## Was die App zeigt (gebaut: `ansicht.html`)

Entschieden von der Koordination am 23.11.: Entwurf A „Fließband" ist die Hauptansicht, B „Dokument"
zum Lesen des fertigen Plans, C „Rückverfolgung" im Übergabeschritt. Alles auf einer Seite, in den
Farben der App (Violett-Schwarz, Orange), deutsch, ohne Kennungen oder englische Feldnamen.

**1. Kopf.** Titel des Laufs, die Anforderung als Zitat, „Begonnen … · aus einem Satz im Chat" oder
„aus einer beförderten Bubble". Bei mehreren Läufen eine Auswahl.

**2. „Gerade" und „Als Nächstes".** Wer arbeitet gerade (der Design-Agent, seit wie vielen Minuten;
oder „Wartet auf dich: die Klärung freigeben"), und was danach kommt.

**3. Das Band.** Die sechs Stufen nebeneinander: fertig, läuft, wartet auf dich, offen. Ein Klick
öffnet die Stufe darunter.

**4. Die Stufe.**
- Klären: Zusammenfassung, Zielnutzer, Annahmen, Nicht-Ziele, offene Fragen. Wartet der Lauf auf die
  Freigabe, steht unter jeder Frage ein Antwortfeld und der Knopf „Freigeben und weiter". Leere
  Antworten lassen die Frage offen; Antworten bleiben beim Nachladen erhalten.
- Anforderungen, Bauweise, Arbeitspakete: die Ergebnisse in Klartext, Pakete in Baureihenfolge.
- Bauplan, Reiter „Lesen" (Entwurf B): der fertige Plan als Dokument.
- Bauplan, Reiter „Übergabe prüfen" (Entwurf C): drei Prüfungen (Muss-Anforderungen gedeckt, nichts
  ohne Paket, offene Fragen), die Tabelle Anforderung × Paket und der Knopf „An den Project Space
  geben" mit Rückfrage („Ja, jetzt übergeben" / „Noch nicht"). Danach: übergeben am …, so viele
  Pakete. Ist der Coding-Schlüssel nicht gesetzt, sagt die Seite: „Die Übergabe ist auf diesem
  Rechner nicht eingerichtet."

**5. Leerer Zustand.** „Noch kein Entwurf. Sag im Chat: …" mit zwei Beispielsätzen und dem Hinweis,
dass auch eine beförderte Bubble ein Entwurf werden kann.

Bilder aller Zustände liegen bei der Koordination (Notizordner, `swe-design-bilder/`), mit
erfundenen Beispieldaten.

## Was die Hülle ändern muss

Der Reiter „SWE Design" lädt `http://127.0.0.1:8162/`.

`voice/electron-app/swe-design-manager.js` startet heute `start_dashboard.py` in
`spaces/shuttles/swe_desgine` auf Port 8086 und erkennt die Bereitschaft an „Running on" in der
Ausgabe. Für die neue Ansicht:

1. Starten: `python ansicht_server.py --port 8162`, Arbeitsordner `spaces/shuttles`, die Python-Umgebung
   des Hauptrepos (nur Standardbibliothek). Umgebung: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`;
   für die Übergabe `CODING_DIENST_SCHLUESSEL` (wie beim Coding-Dienst), wahlweise `CODING_DIENST_URL`.
2. Bereit, wenn `GET /health` mit `service: swedesign-ansicht` antwortet, statt die Ausgabe zu lesen.
   Antwortet schon ein Dienst gesund auf 8162, diesen nutzen und keinen zweiten starten. Kein
   Ausweichen auf einen anderen Port: ist 8162 von etwas anderem belegt, Fehler zeigen.
3. Verstecken und Beenden wie heute.
4. Die alten Oberflächen (RE-Dashboard 8086, Wizard, Shuttle-Wizard) bleiben liegen, bis Felix
   entscheidet; der Reiter verlinkt sie nicht mehr.

Die Seite schickt ihre POST-Aufrufe mit `Origin: http://127.0.0.1:8162` und dem Seiten-Schlüssel, den
der Dienst in die ausgelieferte Seite schreibt (bei jedem Start neu; die Hülle muss nichts damit tun). Lädt die Hülle sie unter
einer anderen Adresse (etwa über einen eigenen Proxy), lehnt der Dienst Freigeben und Übergeben ab.

## Woher die Daten kommen

| Was | Quelle | Feld |
|---|---|---|
| Lauf, Stufen, Zustand | Werkzeug `design_status` (Dienst `spaces-swedesign`) oder Tabelle `swe_design_runs`, Zeilen mit `manifest.format = vibemind.entwurfslauf/1` | `stufen[]` mit `name`, `bezeichnung`, `zustand`, `begonnen_am`, `beendet_am`; `aktuelle_stufe`; `stufe_nr`; `stufen_gesamt` |
| Ergebnis einer Stufe | `design_stufe_lesen` oder `swe_design_artifacts`, `rel_path = stufen/<kennung>.json` | `content_json` |
| Entwurf | `design_entwurf_lesen` oder `swe_design_artifacts`, `rel_path = entwurf.json` | `content_json`, Format siehe `ENTWURF_FORMAT.md` |
| Liste der Läufe | `design_liste` | wie `design_status` |

`swe_design_runs` und `swe_design_artifacts` stehen schon in der Realtime-Veröffentlichung
(`supabase/migrations/20260521_swe_design.sql`). Die App kann also ohne neuen Ereignisweg auf einen
Stufenwechsel reagieren: Jede Abgabe ändert `completed_stages` und `manifest` der Zeile.

Im Plan-Strom des Gehirns erscheint jede Abgabe als eigener Schritt mit dem Ziel
`mcp:<agent>:spaces-swedesign:design_stufe_abgeben`. Daraus leitet das Gehirn den Space ab. Die Stufe
steht im Aufruf (`stufe`) und im Ergebnis (`aktuelle_stufe`).

## Offen

- In der App noch nicht gemessen; die Hülle ist noch nicht umgestellt (siehe oben).
- Die Kurzform in Reiter und Titelzeile („SWE Design: Stufe 3 von 6, Anforderungen") zeichnet die
  Hülle aus `GET /api/lauf`.
- Eine fertige Stufe lässt sich noch nicht überarbeiten. Wer etwas ändern will, startet einen neuen Lauf.

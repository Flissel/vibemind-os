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

## Was die App zeigt

**1. Stufenleiste (oben, immer sichtbar, auch außerhalb des Space als Kurzform).**
Titel des Laufs, dann die sechs Stufen in Reihenfolge. Fertige Stufen abgehakt, die laufende hervorgehoben,
offene blass. Kurzform für Reiter und Titelzeile: „SWE Design: Stufe 3 von 6, Requirements".

**2. Ergebnis je Stufe (Mitte).** Ein Klick auf eine fertige Stufe zeigt ihr Ergebnis:

- Klärung: Zusammenfassung, Zielnutzer, Annahmen, Nicht-Ziele, offene Fragen.
- Requirements: Liste mit Kennung (`REQ-001`), Art, Priorität (muss, soll, kann), Annahmekriterien.
- Architektur: Technik-Entscheidungen mit Grund, Bausteine (`BST-01`), Datenmodell, Schnittstellen.
- Arbeitspakete: Liste in Baureihenfolge (`AP-01`), je Paket die gedeckten Requirements und Abhängigkeiten.

**3. Entwurf (nach Stufe 6).** Alles zusammen, dazu die Prüfung: Sind alle Muss-Anforderungen von einem
Paket gedeckt, welche Anforderungen und Bausteine haben kein Paket, wie viele Fragen sind offen. Darunter
der Hinweis „Bereit für den Project Space". Die Übergabe selbst löst der Nutzer aus, nicht der Space.

**4. Liste der Läufe (links oder als Auswahl).** Die letzten Läufe mit Titel, Stufe und Zustand.

**5. Leerer Zustand.** Ohne Lauf: ein Satz, wie man beginnt („Tippe: Entwirf mir …").

**6. Die heutige Seite wird als Hauptansicht ersetzt.** Der Reiter zeigt heute das „RE System Dashboard"
(`127.0.0.1:8086`) mit „No Project Loaded / No projects found". Das bleibt so, egal was der neue
Stufenlauf tut: Die Seite liest ihre Projekte aus dem Ordner `enterprise_output/` der alten Pipeline
(`/api/projects` meldet `source: filesystem`), und die alte Pipeline läuft nicht mehr. Die Hauptansicht
des Reiters wird deshalb die Stufenansicht aus den Punkten 1 bis 5, gespeist aus `swe_design_runs`.

Der Wizard derselben Seite (`/wizard`: Dokumente auslesen, Anforderungen prüfen und verbessern) kann
als zweite Ansicht bleiben, aber erst, wenn sein zweiter Dienst wieder läuft. Bis dahin wird er nicht
verlinkt. Er ist kein Teil des Stufenlaufs.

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

## Was heute stattdessen zu sehen ist

Der Reiter „SWE Design" lädt das „RE System Dashboard" und zeigt „No Project Loaded / No projects found"
(Befund der Prüferin, 23.11.). Eine Stufe aus der App heraus gibt es nicht. Das Gehirn kennt den Space nicht; Requirements-Sätze
führen nach Ideen.

## Offen

- Die Stufenansicht ist gebaut (`ansicht_server.py`, `ansicht.html`) und mit Beispieldaten im Browser
  geprüft, aber noch nicht im Betrieb und nicht in der App gemessen. Adresse `http://127.0.0.1:8162/`,
  Gesundheit `/health`. Die Kurzform in Reiter und Titelzeile zeichnet die Hülle.
- Ob offene Fragen aus der Klärung den Lauf anhalten sollen, bis der Nutzer sie beantwortet. Heute
  laufen sie mit und stehen im Entwurf.
- Eine fertige Stufe lässt sich noch nicht überarbeiten. Wer etwas ändern will, startet einen neuen Lauf.

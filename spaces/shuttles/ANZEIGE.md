# SWE Design: was der Space anzeigt

Stand 23.11.2026. Vorlage für Felix und Anzeige-Beschreibung für die Hülle. Noch nicht in der App gemessen.

## Worum es geht

Der Space macht aus einer Anforderung einen Entwurf. Das läuft in sechs Stufen. Der Nutzer soll jederzeit
sehen: welcher Lauf, welche Stufe läuft, was die fertigen Stufen ergeben haben, und am Ende den Entwurf.

## Die Stufen

| Nr. | Kennung | Anzeige | Wer arbeitet |
|---|---|---|---|
| 1 | `anforderung` | Anforderung aufgenommen | fester Aufruf |
| 2 | `klaerung` | Klärung: Kontext, Zielnutzer, Annahmen | Agent |
| 3 | `requirements` | Requirements mit Abnahmekriterien | Agent |
| 4 | `architektur` | Architektur: Technik, Bausteine, Daten, Schnittstellen | Agent |
| 5 | `arbeitspakete` | Arbeitspakete mit Bezug zu den Requirements | Agent |
| 6 | `entwurf` | Entwurf geprüft und übergabebereit | fester Aufruf |

Zustand einer Stufe: `offen`, `laeuft`, `fertig`. Zustand eines Laufs: `in_progress`, `completed`.
Es läuft immer genau eine Stufe. Eine Stufe wird erst `fertig`, wenn ihr Ergebnis die Prüfung besteht.

## Was die App zeigt

**1. Stufenleiste (oben, immer sichtbar, auch außerhalb des Space als Kurzform).**
Titel des Laufs, dann die sechs Stufen in Reihenfolge. Fertige Stufen abgehakt, die laufende hervorgehoben,
offene blass. Kurzform für Reiter und Titelzeile: „SWE Design: Stufe 3 von 6, Requirements".

**2. Ergebnis je Stufe (Mitte).** Ein Klick auf eine fertige Stufe zeigt ihr Ergebnis:

- Klärung: Zusammenfassung, Zielnutzer, Annahmen, Nicht-Ziele, offene Fragen.
- Requirements: Liste mit Kennung (`REQ-001`), Art, Priorität (muss, soll, kann), Abnahmekriterien.
- Architektur: Technik-Entscheidungen mit Grund, Bausteine (`BST-01`), Datenmodell, Schnittstellen.
- Arbeitspakete: Liste in Baureihenfolge (`AP-01`), je Paket die gedeckten Requirements und Abhängigkeiten.

**3. Entwurf (nach Stufe 6).** Alles zusammen, dazu die Prüfung: Sind alle Muss-Anforderungen von einem
Paket gedeckt, welche Anforderungen und Bausteine haben kein Paket, wie viele Fragen sind offen. Darunter
der Hinweis „Bereit für den Project Space". Die Übergabe selbst löst der Nutzer aus, nicht der Space.

**4. Liste der Läufe (links oder als Auswahl).** Die letzten Läufe mit Titel, Stufe und Zustand.

**5. Leerer Zustand.** Ohne Lauf: ein Satz, wie man beginnt („Tippe: Entwirf mir …").

**6. Der Wizard bleibt.** Die bestehende Seite des Requirements-Dienstes (Dokumente auslesen, Anforderungen
prüfen und verbessern) bleibt als zweite Ansicht im Space erreichbar. Sie ist kein Teil des Stufenlaufs.

## Woher die Daten kommen

| Was | Quelle | Feld |
|---|---|---|
| Lauf, Stufen, Zustand | Werkzeug `design_status` (Dienst `spaces-swe-design`) oder Tabelle `swe_design_runs`, Zeilen mit `manifest.format = vibemind.entwurfslauf/1` | `stufen[]` mit `name`, `bezeichnung`, `zustand`, `begonnen_am`, `beendet_am`; `aktuelle_stufe`; `stufe_nr`; `stufen_gesamt` |
| Ergebnis einer Stufe | `design_stufe_lesen` oder `swe_design_artifacts`, `rel_path = stufen/<kennung>.json` | `content_json` |
| Entwurf | `design_entwurf_lesen` oder `swe_design_artifacts`, `rel_path = entwurf.json` | `content_json`, Format siehe `ENTWURF_FORMAT.md` |
| Liste der Läufe | `design_liste` | wie `design_status` |

`swe_design_runs` und `swe_design_artifacts` stehen schon in der Realtime-Veröffentlichung
(`supabase/migrations/20260521_swe_design.sql`). Die App kann also ohne neuen Ereignisweg auf einen
Stufenwechsel reagieren: Jede Abgabe ändert `completed_stages` und `manifest` der Zeile.

Im Plan-Strom des Gehirns erscheint jede Abgabe als eigener Schritt mit dem Ziel
`mcp:<agent>:spaces-swe-design:design_stufe_abgeben`. Daraus leitet das Gehirn den Space ab. Die Stufe
steht im Aufruf (`stufe`) und im Ergebnis (`aktuelle_stufe`).

## Was heute stattdessen zu sehen ist

Der Reiter „SWE Design" lädt die Seite des Requirements-Dienstes (Wizard und alte Pipeline-Ansicht).
Eine Stufe aus der App heraus gibt es nicht. Das Gehirn kennt den Space nicht; Requirements-Sätze
führen nach Ideen.

## Offen

- Ob die App die Stufen selbst zeichnet (Hülle) oder der Space eine eigene Seite ausliefert. Vorschlag:
  Stufenleiste und Kurzform in der Hülle, Ergebnis-Ansicht als Seite des Space.
- Ob offene Fragen aus der Klärung den Lauf anhalten sollen, bis der Nutzer sie beantwortet. Heute
  laufen sie mit und stehen im Entwurf.
- Eine fertige Stufe lässt sich noch nicht überarbeiten. Wer etwas ändern will, startet einen neuen Lauf.

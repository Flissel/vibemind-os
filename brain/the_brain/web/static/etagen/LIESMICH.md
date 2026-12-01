# Etagen-Ansicht der Entscheidungen

Unteransicht „Etagen (3D)" im Reiter Decisions der Brain-Seite (`/brain`).

- `etagen-logik.js` – reine Logik: Befehle aus `/api/decision_graph/query`, Bündeln, Spuren, Bahnen.
  Tests: `tests/etagen_logik.test.js` (node), angestoßen von `tests/test_etagen.py`.
- `etagen-ansicht.js` – die Seite. Lädt three.js erst beim Öffnen, gibt alles beim Schließen frei,
  zeichnet nur bei Änderung.
- `three.min.js` (r128) und `OrbitControls.js` – unverändert aus three.js, MIT-Lizenz
  (Copyright 2010-2021 Three.js Authors). Dieselben Dateien wie in `voice/electron-app/renderer/lib`.

Die Etage, die entschieden hat, und der Ausgang kommen fertig vom Gehirn
(`core/entscheidung_graph.py`: `etage_aus`, `ausgang_aus`).

Seit Baustufe B liefert das Gehirn je Satz den ganzen Weg mit Dauer je Stufe als drei gleich
lange Listen (`stufen_etage`, `stufen_station`, `stufen_ms`; `core/stufen_protokoll.py`).
Die Ansicht nimmt diesen Weg, wenn er passt. Ältere Sätze ohne Protokoll zeigt sie wie zuvor.

## Drei Stufen (Entwurf 01.12.2026, Baustufe A)

1. **Etagen in 3D** – der Einstieg. Ein Klick auf einen Strang oder einen Weg in der Leiste öffnet
2. **den ganzen Weg flach** – alle Sätze, die ihn genommen haben, mit Dauer je Etage, Ausgang,
   Urteil und der Rückmeldung an den Nutzer. Ein Klick auf eine Zeile öffnet
3. **den einzelnen Satz flach** – die Kette von Eingang über Plan und Schritte bis zum Ergebnis.

- `etagen-flach.js` – die Stufen 2 und 3 als HTML-Text, ohne Seite. Tests: `tests/etagen_flach.test.js`.
- Daten: `GET /api/decision_graph/etagen?seit_s=&limit=` (je Satz eine Zeile, bis sieben Tage, mit
  `gesamt` und `geliefert`) und `GET /api/decision_graph/satz/<trace_id>` (Plan, Schritte, Werkzeuge).
  Die Ansicht lädt selbst; `/api/decision_graph/query` braucht sie nicht mehr.
- Auffrischen nur in Stufe 1 und nur bei sichtbarer Seite: alle 15 s bis sechs Stunden, sonst alle 60 s.
- Die Zeile in der Leiste sagt, wie viele Sätze gezeigt werden und wie viele fehlen
  (`EtagenLogik.zaehlText`). Scheitert die Abfrage, steht die Meldung anstelle der Ansicht; alte
  Daten bleiben nicht unter einer neuen Beschriftung stehen. Eine Antwort für ein inzwischen
  abgewähltes Zeitfenster wird verworfen.
- Satzanfang und Rückmeldung kommen nur in die lokale Ansicht (`_ansicht_darf_text`).

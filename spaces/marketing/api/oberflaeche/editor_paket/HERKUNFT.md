# Herkunft des Editor-Pakets

`editor.js` und `editor.css` sind das gebaute Editor-Paket aus sales-claw (`sales-mcp/static/editor/`,
Quelle `editor/`). Das ist ein Fork von `examples/vite-emailbuilder-mui` aus
[usewaypoint/email-builder-js](https://github.com/usewaypoint/email-builder-js), Commit `ce3e610`.
Lizenz: MIT, Originaltext in `LICENSE` (unverändert). Was der Fork gegenüber dem Original ändert, steht in
sales-claw unter `editor/HERKUNFT.md`.

## Übernahme in die Marketing-Oberfläche (M1, 29.11.2026)

Hier wird nicht gebaut. `anpassen.py` übernimmt das fertige Paket und ersetzt genau diese Textstellen
(dazu ersetzt es im Mustergruß einer Vorlage einen Vornamen durch den Platzhalter „Vorname“):

| Vorher (Sales) | Nachher (Marketing) |
|---|---|
| `/medien/datei/` (Bilder im Editor, zweimal, dazu die feste Länge `slice(14)`) | `/oberflaeche/editor/medien/` (`slice(27)`) |
| `/marketing/editor/` (Prüfung der Antwort „Neu aus Vorlage“) | `/oberflaeche/editor/` |
| `/marketing/schrift/schriften.css` | `/oberflaeche/editor/schriften.css` |

Jede Ersetzung muss genau so oft vorkommen wie erwartet, sonst schreibt das Skript nichts. Danach darf keine
Sales-Adresse mehr im Paket stehen. `MANIFEST.json` nennt die Prüfsummen der Quelle (`sales_claw_sha256`)
und der angepassten Dateien (`sha256`); `tests/test_oberflaeche_editor.py` prüft die angepassten.

Neues Paket aus sales-claw übernehmen:

    python spaces/marketing/api/oberflaeche/editor_paket/anpassen.py <sales-claw>/sales-mcp/static/editor

Alle übrigen Adressen bekommt das Paket aus den Startdaten der Seite (`editor.py`, `_start`).

# Sprache über einen Dienst erkennen: Einstellungen, Einschalten, Rückweg, Messen (Stand 25.12.2026)

Nur gegen eine Attrappe auf 127.0.0.1 geprüft. Ein echter Dienst wurde nie aufgerufen.

Vorgabe bleibt `lokal`: Ohne die Einstellungen unten erkennt der PC selbst, und keine Aufnahme verlässt ihn.

## Einstellungen

| Name | Werte | Vorgabe |
| --- | --- | --- |
| `VIBEMIND_SPRACHE_ERKENNUNG` | `lokal` oder `dienst` | `lokal` |
| `VIBEMIND_SPRACHE_DIENST_URL` | `https://` mit Rechnername, Pfad, ohne Zugangsdaten, ohne `?` und `#` (`http://` nur zu 127.0.0.1, localhost, [::1]) | leer, bei `dienst` Pflicht |
| `VIBEMIND_SPRACHE_DIENST_MODELL` | bis zu 64 Buchstaben, Ziffern, `.`, `_`, `-` | leer, bei `dienst` Pflicht |
| `VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE` | voller Pfad zur Schlüsseldatei | leer: dann erkennt der PC jeden Satz selbst |
| `VIBEMIND_SPRACHE_DIENST_FRIST` | 0.5 bis 10 Sekunden | 3 |

Mit einem falschen Wert startet der Dienst nicht (Ende 2). Die Meldung im Log nennt den Namen, nie den Wert.

## Schlüsseldatei

Legt der Betreiber selbst an, etwa `%LOCALAPPDATA%\VibeMind\sprache-dienst-schluessel.txt`: UTF-8 ohne BOM, nur der Schlüssel, nichts sonst. Gelesen wird sie bei jedem Satz neu. Ein neuer Schlüssel wirkt also ohne Neustart, und eine gelöschte Datei schaltet den Dienst still ab (der PC erkennt dann selbst).

## Einschalten (entscheidet nur der Betreiber)

1. In den Argumenten der Windows-Aufgabe „VibeMind Sprachdienst“ vor dem Start von python ergänzen (Adresse und Modellname trägt der Betreiber dort selbst ein, sie stehen nicht im Repo):

       set VIBEMIND_SPRACHE_ERKENNUNG=dienst&& set VIBEMIND_SPRACHE_DIENST_URL=<Adresse>&& set VIBEMIND_SPRACHE_DIENST_MODELL=<Modell>&& set VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE=<voller Pfad>&&

2. Den Prozess, der auf 8182 lauscht, per PID beenden. Die Aufgabe startet ihn nach höchstens rund 5 Minuten mit den neuen Werten neu.

       Get-NetTCPConnection -LocalPort 8182 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }

3. Prüfen: `Invoke-RestMethod http://127.0.0.1:8182/healthz` zeigt `erkennung: dienst` und `dienst_schluessel: true`. Beim Start steht im Log ein Satz, dass Aufnahmen den PC verlassen.

## Rückweg

`VIBEMIND_SPRACHE_ERKENNUNG=lokal` in der Aufgabe setzen oder die Zeile ganz entfernen, dann wie oben den Prozess auf 8182 beenden. `/healthz` zeigt danach `erkennung: lokal` und `dienst_schluessel: null`.

## Was den PC verlässt

- Jede Aufnahme eines Satzes, solange die Taste gehalten wird, als 16-Bit-PCM mit 16 kHz, mono.
- Der Modellname.
- Der Schlüssel, nur im Kopf der Anfrage.

Nichts sonst: kein erkannter Text, keine Befehle, kein Protokoll.

## Rückfall

Fehlt der Schlüssel, ist das Netz weg, läuft die Frist ab oder antwortet der Dienst mit einem Fehler, erkennt der PC den Satz selbst. Dazu steht ein Satz mit dem Grund im Log, nie der Text oder der Schlüssel. Nach einer abgelaufenen Frist dauert der Satz Frist plus lokale Erkennung. Beim ersten Rückfall nach dem Start kommt das Laden des lokalen Modells dazu.

Im Protokoll je Satz (`%LOCALAPPDATA%\VibeMind\desktop-sprache\protokoll.jsonl`) zeigt das Feld `ort`, wo erkannt wurde: `dienst`, `prozessor` oder `karte`.

## Messen

`python -m spaces.desktop.sprache.messen ORDNER [--nur-lokal]` im Ordner vibemind-os. Im ORDNER liegen Aufnahmen als `*.wav` (16 Bit PCM) und, wenn bekannt, der erwartete Satz in `<name>.txt` daneben. Je Satz und Art eine Zeile mit Treffer, gleichem Befehl, Grund zum Verwerfen und Dauer, am Ende Treffer und mittlere Dauer je Art. Der erkannte Text wird nie ausgegeben.

1. Zuerst mit `--nur-lokal`: Es wird nichts gesendet.
2. Dann ohne, mit `VIBEMIND_SPRACHE_DIENST_URL`, `_MODELL` und `_SCHLUESSEL_FILE` in der Umgebung des Fensters: Jede Aufnahme geht an den Dienst. Das kann dort Kosten verursachen. Für den Dienst gibt es beim Messen keinen Rückfall, ein Fehlschlag steht als `fehler: <grund>` in der Zeile.

## Ungeprüft

- Ein echter Dienst. Geprüft ist nur die Form gegen die Attrappe.
- Ob dessen Sicherheitswerte (Wort-Logprob) zu den Schwellen von `unsinn` passen. Sie könnten mehr Sätze als „unsicher“ verwerfen als der PC. Erst messen, dann einschalten.
- Die Latenz über das Netz.
- Ein Vermittler (Proxy): Ein Vermittler aus der Umgebung wird bewusst nicht benutzt. Braucht das Netz einen, kommt der Dienst nicht an, und der PC erkennt selbst.

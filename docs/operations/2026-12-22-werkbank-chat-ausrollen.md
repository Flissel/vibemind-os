# Werkbank-Video im Chat ändern: Liste fürs Ausrollen

Gebaut ist nur der Zweig `cc/werkbank-chat`. Nichts ist zusammengeführt, gepusht, eingespielt oder neu gestartet.

Entwurf: `docs/superpowers/specs/2026-12-22-werkbank-aendern-im-chat-design.md`.
Plan: `docs/superpowers/plans/2026-12-22-werkbank-aendern-im-chat.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen einen
Schritt.

## 1. Testergebnis

Ganze Suite `spaces/marketing` am Stand `47ba422c` (darin `origin/master` `182d1dec`), mit Wegwerf-Postgres 16 und
Browsertests: **10106 grün, 16 rot, 6 übersprungen.** Danach änderten sich nur ein Kommentar und Doku.

- **Die 16 Roten** sind namentlich dieselben wie im Ausgangslauf vor dem Bau (9688 grün, 16 rot, 6 übersprungen):
  12 in `tools/tests` lesen die Sperrliste über Docker aus der Datenbank, und dieser Weg war im Testlauf mit Absicht
  gesperrt; 3 brauchen den Sales-Checkout (`SALES_CLAW_DIR`); 1 ist `test_cockpit_contract.py` mit einer alten Zählung.
- **Die 6 Übersprungenen:** 3 prüfen Dateirechte, die es unter Windows nicht gibt, 3 brauchen den Folien-Renderer.
- **Gestrichen:** `test_migration_112.py::test_kein_video_py_server_py`, eigener Commit `6dd01156` mit Begründung.
- **Nicht geprüft:** das echte Modell und der echte Betrieb. Siehe Schritt 5.

## 2. Was man vorher wissen muss

- **Die neue Marketing-API braucht Migration 118.** Ohne 118 bleibt die Karte weg, und auch der Knopf „Verbessern“ auf
  der Prüfseite lehnt ab, mit einem englischen Satz der Datenbank. Ein eigener Sprechtext ist dann trotzdem schon
  übernommen, und die Szene wird neu gebaut (kann Geld kosten), denn er geht vor dem Verbessern hinaus. Ansehen,
  „Wünsche speichern“ und „Nur Ton neu“ gehen weiter.
- **Darum 118 vor dem Push nach `master`.** Das Sales-Update holt den Marketing-Stand von GitHub mit und startet die API
  neu. Liegt der Zweig ohne 118 auf `master`, genügt ein gewöhnliches Update, um „Verbessern“ lahmzulegen. Ist der Push
  doch früher nötig: bis 118 drin ist kein Sales-Update mit Marketing.
- **118 mit der alten API stört nicht.** Die alten Seiten laufen wie bisher.
- **Alle Marketing-API-Instanzen an derselben Datenbank umstellen,** bevor der Chat Wünsche eintragen darf. Eine alte API
  prüft bei „Verbessern“ nicht, ob ein Wunsch gezeigt war, und wendet auch einen ungesehenen Chat-Wunsch an.
- **094, 095, 104, 107, 108, 110 und 117 nie erneut einspielen ohne danach 118.** Sonst bleiben die Fassungen einer
  gelöschten Marke stehen.
- `video_hf_abschalten` (112) nicht laufen lassen, während im Chat eingetragen wird. Die beiden können sich gegenseitig
  blockieren; die Datenbank bricht dann eine Seite ab.
- „Ja, anwenden“ und „Verbessern“ warten bis zu 5 Sekunden auf eine Sperre. Eine Zeitgrenze der Datenbankrolle
  (`statement_timeout`) muss darüber liegen. Prüfen in Schritt 1.

## 3. Schritte

Die Reihenfolge ist Pflicht.

### Schritt 1: Probe auf der echten Datenbank

- `python -m spaces.marketing.scripts.migration_probe spaces/marketing/db/118_video_chat_und_fassungen.sql spaces/marketing/db/verify_118.sql`
  aus dem Arbeitsbaum des Zweigs, mit gesetztem Weg zur echten Datenbank. Am Ende muss `PROBE OK (zurueckgerollt)` stehen.
- Dazu nur lesend `SHOW statement_timeout` für die Rolle der API.
- Die Probe sperrt `video_szenen` bis zum Zurückrollen, auch fürs Lesen. Am besten, wenn gerade kein Video gebaut wird.
- Unmittelbar vor Schritt 2 noch einmal, auch wenn sie früher schon grün war.
- **Rückweg:** keiner nötig, es bleibt nichts stehen.

### Schritt 2: Migration 118 einspielen

- Vorher den heutigen Rumpf von `marketing.pult_mandant_loeschen` mit `pg_get_functiondef` sichern, nur lesend, in eine
  Datei außerhalb des Repos.
- 118 einspielen: eine Transaktion, `lock_timeout` 5 s, wiederholbar. Danach `verify_118` in einer Transaktion mit
  ROLLBACK.
- **Rückweg:** `spaces/marketing/db/rueckweg/118_video_chat_und_fassungen_zurueck.sql`, aber erst, wenn keine neue API mehr
  läuft (siehe unten). Die aufbewahrten Fassungen und Vermerke sind danach weg.

### Schritt 3: Zusammenführen und Push

- Vorher im WORKBOARD claimen und prüfen, dass 118 noch frei ist und `master` sich nicht bewegt hat.
- `cc/werkbank-chat` mit `git merge --no-ff` nach `master`, Tests noch einmal, dann Push nur auf `origin`. Ohne `--no-ff`
  spult `master` nur vor, und es gibt keinen Merge-Commit, den man zurücknehmen kann. Danach den Pin im äußeren Repo.
- **Rückweg:** `git revert -m 1` des Merge-Commits und den Revert pushen, nie Force-Push.

### Schritt 4: Dienste neu starten

- Je Rechner den Marketing-Stand nachziehen, dann in dieser Reihenfolge: Marketing-API (alle Instanzen), Modell-Tür,
  Chat-Arbeiter. Startet der Arbeiter vor der Tür, nennt er dem Modell Werkzeuge, die die Tür noch nicht freigibt.
- Der Werkbank-Arbeiter ist nicht geändert und braucht wegen dieses Zweigs keinen Neustart.
- Prüfen: Marketing-API `/api/health`, Modell-Tür `/healthz`, Chat-Arbeiter `/`. Die Prüfseite eines Videos öffnet sich
  ohne Fehler, und „Verbessern“ ohne Wunsch meldet wie bisher, dass es nichts zu tun gibt.
- **Rückweg:** Dienste auf den alten Stand, in umgekehrter Reihenfolge.

### Schritt 5: Probe im Chat

- An einem Video, das der Betreiber nennt: Prüfseite öffnen, eine Szene abspielen, im Chat „mach das hier kürzer“ sagen.
  Erwartet: Der Chat nennt die Szene, die Karte zeigt den Wunsch, das Feld auf der Seite ist gefüllt, gebaut wird nichts.
- Danach ein getipptes „Ja“ im Chat. Erwartet: Es passiert nichts, der Chat verweist auf die Karte.
- Das Ja auf der Karte drückt nur der Betreiber. Es kann Geld kosten, weil die Szene neu gesprochen wird.
- Hier zeigt sich zum ersten Mal, ob das echte Modell die Regeln einhält. Beim Bauen lief kein Modell.

### Ganzer Rückweg

1. Den Merge auf `master` zurücknehmen und pushen. Sonst holt das nächste Sales-Update die neue API wieder, dann ohne 118.
2. Alle API-Instanzen, Tür und Chat-Arbeiter auf den alten Stand.
3. Zuletzt der Rückweg von 118.

Nie umgekehrt: Eine neue API ohne 118 kann nicht mehr „Verbessern“.

## 4. Bekannte Grenzen

- Speichert der Chat genau zwischen dem letzten Lesen der Seite und dem Absenden, ersetzt der eigene Text des Betreibers
  diesen Wunsch, ohne dass er ihn sah. Angewendet wird dabei nur der eigene Text.
- Text in „Ganz neu“ und in den Aussprache-Feldern geht beim Seitenwechsel nach dem Ja verloren, wie heute bei „Verbessern“.
- Haben fast alle Szenen eines Videos fast volle Wünsche (2000 Zeichen), kann die Leseantwort für das Modell zu groß
  werden. Ein Ersetzen lehnt der Server dann ab, verloren geht nichts.

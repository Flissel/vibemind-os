# Marketing-Assistent, Faden "Allgemein" (CM1) ausrollen

Stufe CM1: Der Marketing-Assistent bekommt einen Faden, der an keinen Entwurf und
keine Marke gebunden ist. Er liest Kampagnenplan, Reels, Podcast-Folgen und
Werkbank (nur lesend), antwortet und schlaegt vor, aendert aber nichts. Handeln
kommt erst mit CM2. Keine Sales-Werkzeuge; Bedarf an Sales geht als Auftrag ins
Auftragsbuch.

## Was sich aendert

| Teil | Aenderung |
|---|---|
| DB | Migration `103_marke_allgemein.sql`: Art `allgemein` in `marken_auftraege`, `pult_marke_naechster` (aus 091) und `_marke_aufraeumen` (aus 066) kennen sie, neu `pult_marke_allgemein_anlegen`. |
| API (VM) | `GET/POST /api/pult/marke/allgemein`, Arbeiter-Route `GET /api/marke/arbeiter/{aid}/lesen/{plan,reels,folgen,werkbank}` (nur fuer Auftraege der Art `allgemein` in Arbeit). |
| Chat-Arbeiter (PC, :8134) | Neuer Faden `allgemein` neben `marke`, `wissen` und den Editor-Faeden. Hoechstens ein Lesen pro Auftrag, dann die Antwort; laeuft ueber den Shim (:8117, unveraendert). |
| Oberflaeche | `<vm-chat>`-Leiste "Marketing-Assistent" auf allen Marketing-Seiten (`/oberflaeche/chat/allgemein.json`); Entwurfsseiten behalten ihren Entwurfs-Assistenten, die Markenseite ihren Marken-Faden. |

Der Faden teilt sich den einen Platz je Firma mit dem Marken-Faden
(`marken_auftraege_ein_laufender`): Laeuft eine Runde des einen, sagt der andere
"Der Assistent arbeitet gerade".

## Schritte (nur mit Ja des Betreibers und Claim in WORKBOARD und Koordination)

1. Zweig `cc/marketing-cm1-allgemein` nach `master` mergen.
2. Trockenlauf gegen die VM-Datenbank (eine Transaktion, ROLLBACK):
   `python -m spaces.marketing.scripts.migration_probe spaces/marketing/db/103_marke_allgemein.sql spaces/marketing/db/verify_091.sql spaces/marketing/db/verify_103.sql`
3. Migration 103 echt einspielen (wie die vorigen Migrationen).
4. Marketing-Code auf der VM aktualisieren (`deploy/marketing-aktualisieren.sh`)
   und `marketing-api` neu starten.
5. Chat-Arbeiter auf dem PC neu starten (startet mit
   `marketing-dienste-starten.ps1`), damit der Faden `allgemein` laeuft.
   Der Shim braucht nichts.
6. Nur lesend pruefen: Marketing-Seiten antworten 200 und zeigen die Leiste,
   `/oberflaeche/chat/allgemein.json` antwortet 200, der Arbeiter-Status nennt
   den Faden `allgemein`.

Kosten: Der Faden laeuft ueber das Abo (Shim). Bezahlte Wege bleiben hinter
`MARKETING_BESTELLEN`.

## Zurueck

Alten Code wieder ausrollen und die Funktionen `pult_marke_naechster` aus 091
und `_marke_aufraeumen` aus 066 erneut einspielen. Die erweiterte Art-Pruefung
darf bleiben. Weil `_marke_aufraeumen` aus 066 die Art `allgemein` nicht kennt,
vorher pruefen, dass keine offene Runde der Art `allgemein` mehr da ist, und eine
haengende einmal per Hand auf `fehler` setzen.

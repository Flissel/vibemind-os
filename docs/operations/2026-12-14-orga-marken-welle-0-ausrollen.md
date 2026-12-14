# Organisationen und Marken, Welle 0: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Schritte, die nur lesen, sagen das ausdrücklich.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Platzhalter stehen in
`<…>`. Schlüssel und Passwörter stehen nie auf einer Kommandozeile. Die Platzhalter `<mini-pc>`, `<psql>`,
`<db-container>`, `<db-name>`, `<commit>`, `<Git-Kurz-SHA>` und `ZUGANG_TAG` sind in
`spaces/zugang/deploy/ausrollen.md` erklärt; `<psql>` steht dort für
`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`, SQL kommt immer über stdin.
Alle Befehle für den Mini-PC laufen in `~/zugang-build/spaces/zugang`.

Zusätzliche Platzhalter:

- `<kurzname-plattform>`: Kurzname der übergeordneten Organisation (Regel `^[a-z][a-z0-9-]{1,62}$`). Der Wert
  steht nur auf dem Rechner, nicht im Repo. Ihr Anzeigename ist „VibeMind (Plattform)“.
- `<marke-kennung>`, `<marke-name>`: Kurzname und Anzeigename einer Marke.
- `<betreiber-mail>`: Adresse des Betreibers, der Admin der übergeordneten Organisation wird.
- `<bereiche-vibemind>`: die Bereiche der Organisation `vibemind`, mit Komma getrennt, wie Schritt 4 a) sie liest.

Vorab: Claim in `002_Koordination_Live.md` (Mini-PC, Schema `zugang`, Port 8173, Betriebs-voice) und im `WORKBOARD.md`
setzen und sofort committen; bei fremdem aktivem Claim nichts anfassen und nachfragen. Voraussetzung: Der Zugangsdienst
läuft schon nach `deploy/ausrollen.md` (Stufen 1 bis 4).

**Code übertragen** (eigenes Ja des Betreibers; muss vor Schritt 1 geschehen, denn die Schritte 1 bis 2 lesen
`db/002_ueber_marke.sql` auf dem Mini-PC). Am PC im Zweig-Checkout:
`git archive --format=tar <commit> spaces/__init__.py spaces/zugang | ssh <mini-pc> 'mkdir -p ~/zugang-build && tar -x -C ~/zugang-build'`.
Das überschreibt nur Dateien in `~/zugang-build`, `laufzeit/` bleibt. Der laufende Dienst ändert sich dadurch nicht.

## Schritt 1: Probe auf der echten Datenbank

**Was:** Erst lesen, ob 002 überhaupt passt, dann 002 samt Prüfabfragen und danach den Rückweg von 002 in **einer**
Transaktion mit `ROLLBACK` durchspielen. 002 macht jede bestehende Organisation zur Marke und verlangt für Marken den
Kurznamen `^[a-z][a-z0-9]{1,30}$`. Jede Zeile, die das verletzt, lässt 002 scheitern und zurückrollen.

**a) Vorab-Prüfung der Kurznamen.** Dieser Schritt liest nur und ändert nichts:

```
printf '%s\n' "SELECT kurzname FROM zugang.organisation WHERE NOT (kurzname ~ '^[a-z][a-z0-9]{1,30}\$') ORDER BY kurzname;" | <psql>
```

Erwartung: keine Zeile. Gibt es einen Treffer: **anhalten**. Diese Zeile (zum Beispiel ein Kurzname mit `-`, `_` oder
über 31 Zeichen) ist mit dieser Liste nicht abgedeckt; der Betreiber entscheidet je Zeile, was damit geschieht,
bevor es weitergeht.

**b) Probelauf mit Rollback.** Eigenes Ja des Betreibers, auf dem Mini-PC:

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/002_ueber_marke.sql; \
  printf "SELECT column_name FROM information_schema.columns WHERE table_schema='zugang' AND table_name='organisation' AND column_name IN ('art','ueber_mitarbeit') ORDER BY 1;\n"; \
  printf "SELECT art, count(*) FROM zugang.organisation GROUP BY 1;\n"; \
  grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/rueckweg/002_ueber_marke_zurueck.sql; \
  printf "SELECT column_name FROM information_schema.columns WHERE table_schema='zugang' AND table_name='organisation' AND column_name IN ('art','ueber_mitarbeit');\n"; \
  printf "SELECT count(*) FROM zugang.organisation;\n"; \
  printf 'ROLLBACK;\n' ) | <psql>
```

**Prüfen:** kein Fehler, die beiden Spalten erscheinen, alle bestehenden Zeilen stehen unter `marke`. Nach dem Rückweg
liefert die zweite Abfrage der Spalten null Zeilen, und die Zahl der Organisationen ist dieselbe wie unter `marke`
davor (der Rückweg verliert keine Zeile). Letzte Zeile `ROLLBACK`. Nach dem Lauf fehlen die Spalten wieder (`printf '%s\n' "SELECT column_name FROM information_schema.columns WHERE table_schema='zugang' AND table_name='organisation' AND column_name IN ('art','ueber_mitarbeit');" | <psql>` liefert null Zeilen).

**Rückweg:** Es gibt nichts zurückzugehen, der Lauf hinterlässt nichts. Bei einem Fehler: nichts einspielen.

Nur mit eigenem Ja des Betreibers.

## Schritt 2: 002 einspielen

**Was:** Die Spalten `art` und `ueber_mitarbeit`, den Teilindex „höchstens eine übergeordnete“ und die Prüfung des
Marken-Kurznamens anlegen. Bestehende Organisationen werden zu Marken; Daten gehen nicht verloren.

**Befehl,** auf dem Mini-PC (die Datei liegt nach der Übertragung unter „Vorab“ dort):

```
<psql> < db/002_ueber_marke.sql
```

**Prüfen:** kein Fehler. Danach (liest nur):
`printf '%s\n' "SELECT art, count(*) FROM zugang.organisation GROUP BY 1;" | <psql>` zeigt nur `marke`, und die Rechte
nach `ausrollen.md` Stufe 2 Schritt 3 sind unverändert. Der laufende, noch alte Dienst arbeitet weiter, er kennt die
neuen Spalten nicht und braucht sie nicht.

**Rückweg:** `<psql> < db/rueckweg/002_ueber_marke_zurueck.sql` (eigenes Ja). Vorher den Dienst auf den alten Stand
stellen oder stoppen: Der neue Stand liest beide Spalten. Organisationen bleiben bestehen, nur Art und Schalter der
Mitarbeit gehen verloren.

Nur mit eigenem Ja des Betreibers.

## Schritt 3: Zugangsdienst auf das neue Abbild

**Was:** Neues Abbild bauen, Probe des Speichers, Dienst neu erzeugen. Wie `ausrollen.md` Stufe 1 Schritt 5 und 8 und
Stufe 3 Schritt 1 und 2, mit neuem `<commit>`.

**Befehle,** auf dem Mini-PC, je mit eigenem Ja:

1. Code liegt schon durch die Übertragung unter „Vorab“ (bei neuem `<commit>` dort wiederholen).
2. Abbild bauen: `ZUGANG_TAG=<Git-Kurz-SHA> docker compose build zugang`
3. Probe des Speichers (muss nach Schritt 2 und **vor** Schritt 4 laufen):
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps zugang python -m spaces.zugang.deploy.speicher_probe`
4. Dienst neu erzeugen: `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang`

**Zur Probe:** Sie spielt jetzt auch die neuen Methoden durch, die Entwertung der Einladung bei der Ernennung zum
Admin und die Sperre des Kontos (`select … for no key update`). Gibt es noch keine übergeordnete Organisation, legt sie
kurz eine Probe-Organisation mit Art `ueber` an und löscht sie gleich wieder; gibt es schon eine, prüft sie nur, dass
keine zweite entsteht. Darum läuft sie vor Schritt 4: Danach fasst sie die echte übergeordnete Organisation nicht an.
Erwartung: nur Zeilen mit `ok`. Bei `FEHLER` den Dienst nicht starten.

**Reste der Probe.** Meldet die Probe, dass sie nicht aufräumen konnte, bleiben Organisationen mit diesen Kurznamen
stehen: `probe` und 12 Hex-Zeichen (die Marke), `probe-ueber-` und 12 Hex-Zeichen, gegebenenfalls mit `-zwei` (die
übergeordnete der Probe). Erst lesen (ändert nichts):

```
printf '%s\n' "SELECT id, kurzname, art FROM zugang.organisation WHERE kurzname ~ '^probe([0-9a-f]{12}|-ueber-[0-9a-f]{12}(-zwei)?)\$';" | <psql>
```

Nur wenn genau die erwarteten Probe-Zeilen erscheinen, mit eigenem Ja löschen (die Kaskade nimmt Mitglieder,
Schlüssel, Regeln und Einladungen der Probe mit):

```
printf '%s\n' "DELETE FROM zugang.organisation WHERE kurzname ~ '^probe([0-9a-f]{12}|-ueber-[0-9a-f]{12}(-zwei)?)\$';" | <psql>
```

Die Zahl hinter `DELETE` muss die Zahl der Zeilen aus dem `SELECT` sein.

**Prüfen:** `ZUGANG_TAG=<Git-Kurz-SHA> docker compose ps zugang` zeigt `healthy`;
`docker exec -e ZUGANG_ADRESSE=http://127.0.0.1:8173 zugang python -m spaces.zugang.deploy.rauchprobe` zeigt nur `ok`
(liest nur).

**Rückweg:** Dienst mit dem alten Tag neu erzeugen: `ZUGANG_TAG=<alter-Tag> docker compose up -d --no-deps zugang`.
Soll auch 002 zurück, danach den Rückweg aus Schritt 2 gehen. Reihenfolge: erst Dienst, dann Datenbank.

Nur mit eigenem Ja des Betreibers.

## Schritt 4: Übergeordnete Organisation anlegen

**Was:** Die eine Organisation mit Art `ueber` anlegen, der Betreiber wird ihr Admin. Die bestehende Organisation
`vibemind` bleibt unverändert (sie bleibt eine Marke).

**a) Bereiche lesen.** Die übergeordnete Organisation bekommt dieselben Bereiche wie `vibemind`: Jede danach
angelegte Marke übernimmt sie, und nur über sie wirken Einschränkungen der übergeordneten in einer Marke. Ohne
Bereiche wäre jede neue Marke leer (`einrichten marke` bricht dann ab). Dieser Schritt liest nur und ändert nichts:

```
printf '%s\n' "SELECT array_to_string(r.bereiche, ',') FROM zugang.regel r JOIN zugang.organisation o ON o.id = r.org_id WHERE o.kurzname = 'vibemind' AND r.ebene = 'org' AND r.betrifft = o.id::text;" | <psql>
```

(Die Ebene der Organisation heißt in der Datenbank `org`, siehe `db/001_zugang.sql`; der Code nennt sie
`organization`.) Erwartung: genau eine Zeile mit einer nicht leeren Liste, zum Beispiel `ideas,sales`. Das ist
`<bereiche-vibemind>`. Ist sie leer, `NULL` oder fehlt die Zeile: **anhalten**, der Betreiber entscheidet die Bereiche.

**b) Anlegen,** auf dem Mini-PC. Diesen Schritt führt der Betreiber selbst aus, weil die Ausgabe einen Einladungs-Link
enthält, der nur hier erscheint (gilt einmal, 48 Stunden). `--admin-mail` ist Pflicht und bleibt. Hat der Betreiber schon ein Konto, kommt zusätzlich
`--admin-konto <konto-kennung>` dazu (neben `--admin-mail`):

```
docker exec -it zugang python -m spaces.zugang.einrichten organisation \
  --kurzname <kurzname-plattform> --name 'VibeMind (Plattform)' --art ueber \
  --bereiche '<bereiche-vibemind>' --admin-mail <betreiber-mail>
```

**Prüfen:** `printf '%s\n' "SELECT kurzname, art FROM zugang.organisation ORDER BY art, kurzname;" | <psql>` zeigt genau
eine Zeile `ueber` und `vibemind` unverändert als `marke` (liest nur). Die Abfrage aus a) mit
`<kurzname-plattform>` statt `vibemind` zeigt dieselbe Liste wie für `vibemind` (liest nur). Ein zweiter Aufruf mit
`--art ueber` muss mit einer Meldung scheitern.

**Achtung bis Schritt 6:** Zwischen Schritt 4 und Schritt 6 die laufende App **nicht neu starten**. Die alte App
kennt keine Marken: Sie würde die übergeordnete Organisation als Wahl anbieten und sich diese Wahl merken. Ist
die App doch neu gestartet worden, in der App die gemerkte Wahl vergessen („Organisation wechseln…“) und wieder
`vibemind` wählen.

**Rückweg:** Die Zeile löschen, bevor Marken- oder Mitglieder-Daten daran hängen:
`printf '%s\n' "DELETE FROM zugang.organisation WHERE art = 'ueber';" | <psql>` (eigenes Ja; die Kaskade löscht
Mitglieder, Schlüssel, Regeln und Einladungen der Organisation mit). Das Konto in der Anmeldung der Supabase bleibt und wird bei Bedarf einzeln dort entfernt.

Nur mit eigenem Ja des Betreibers.

## Schritt 5: Marken für die übrigen Mandanten

**Was:** Je weitere Zeile in `marketing.mandanten` eine Marke anlegen. Die Liste wird erst beim Ausrollen aus der
Datenbank gelesen und steht in keiner Datei des Repos. Marken neben `vibemind` sind neu; `vibemind` selbst ist schon da.

**Liste lesen,** auf dem Mini-PC (liest nur):

```
printf '%s\n' "SELECT id, name FROM marketing.mandanten ORDER BY id;" | <psql>
```

**Vor dem Anlegen je Zeile prüfen:** Die Kennung muss `^[a-z][a-z0-9]{1,30}$` erfüllen. Enthält sie einen `_` (die
Spalte `marketing.mandanten.id` erlaubt ihn) oder sonst ein unzulässiges Zeichen, **anhalten und entscheiden**: Der
Kurzname der Organisation muss laut Entwurf gleich der Mandanten-Kennung sein, ein Umbenennen ist also eine eigene
Entscheidung, nicht Teil dieser Liste.

**Befehl,** je Zeile, auf dem Mini-PC:

```
docker exec -it zugang python -m spaces.zugang.einrichten marke <marke-kennung> '<marke-name>'
```

**Prüfen:** `SELECT kurzname, art, ueber_mitarbeit FROM zugang.organisation ORDER BY kurzname;` zeigt jede Marke mit
Art `marke` und `ueber_mitarbeit` auf `true` (liest nur). Ein zweiter Aufruf mit derselben Kennung meldet „gibt es
schon“.

**Rückweg:** Eine Marke ohne Mitglieder lässt sich einzeln löschen (eigenes Ja je Marke):

```
printf '%s\n' "DELETE FROM zugang.organisation WHERE kurzname = '<marke-kennung>' AND art = 'marke' AND NOT EXISTS (SELECT 1 FROM zugang.mitglied m WHERE m.org_id = organisation.id);" | <psql>
```

Erwartung `DELETE 1`. `DELETE 0` heißt: Die Marke hat schon Mitglieder (oder ist keine Marke) und bleibt stehen;
dann anhalten, der Betreiber entscheidet.

Nur mit eigenem Ja des Betreibers.

## Schritt 6: Betriebs-voice und App auf den neuen Stand

**Was:** Der Betriebs-Checkout von voice zieht auf den Stand mit dem Organisations-Kopf `X-VibeMind-Organisation`
und dem Umschalter. Das geschieht **erst, wenn der Zugangsdienst die neue Version aus Schritt 3 fährt**: Eine neue
App gegen den alten Dienst findet die Auskunft über Marken nicht. Danach braucht die App **einmal** einen Neustart,
damit der neue Code läuft. Spätere Wechsel der Marke brauchen keinen Neustart mehr.

**Befehl:** Betriebs-voice nach seiner eigenen Anleitung auf den gemergten Stand `<voice-commit>` bringen (nicht im
Arbeitsbaum, im Betriebs-Checkout, nach Rückfrage über den Claim unter „Vorab“). Dann die App neu starten. Der
Neustart unterbricht laufende Sitzungen und braucht den Moment, den der Betreiber nennt.

**Prüfen:** Die App startet, meldet sich an, der Umschalter erscheint (Schritt 7).

**Rückweg:** Betriebs-voice auf den vorherigen Commit zurücksetzen und die App neu starten. Der Zugangsdienst darf
dabei auf dem neuen Stand bleiben, die alte App fragt die neuen Felder nicht ab.

Nur mit eigenem Ja des Betreibers.

## Schritt 7: Prüfen

Dieser Schritt liest nur und ändert nichts.

1. Der Umschalter zeigt alle Marken, die der Betreiber über die übergeordnete Organisation erreicht.
2. Ein Wechsel der Marke geschieht **ohne** Neustart; die Reiter folgen der neuen Marke.
3. Scheitert ein Wechsel (Auskunft antwortet nicht oder sagt 403), bleibt die alte Marke aktiv und der Umschalter sagt
   es.
4. Ein Mitglied nur einer Marke sieht nur diese.

Bei Abweichung: anhalten, den Rückweg des letzten Schritts gehen.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas umgestellt wird.

## Was Welle 0 nicht tut

`VIBEMIND_ZUGANG_UEBER` wird erst in Welle 1 an einzelnen Diensten gesetzt. Der Desktop Space hängt nicht an der
Marke, und die Liste der markenfähigen Bereiche ist in Welle 0 leer. Bis Welle 1 ändert sich für die einzelnen Dienste
nichts.

## Bekannte Grenzen

- Echte Trennung zwischen Marken gibt es nur mit Einlass-Stufe `scharf` (siehe `deploy/einlass.md`); darunter ist die
  Marke eine Auswahl, keine Sperre.
- Eine enge Rest-Wettlauf-Lücke bleibt: Wird ein Konto genau in dem Moment zum Admin ernannt, in dem sein
  Einladungs-Passwort gesetzt wird, kann die Entwertung der Einladung zu spät kommen. Das zu schließen braucht eine
  Zeitstempel-Spalte und ist für später vorgemerkt.
- Bei seltenen gleichzeitigen Admin-Aktionen kann die Datenbank einen Deadlock melden. Das endet in einer
  Fehlerantwort; nichts bleibt halb geändert, die Aktion lässt sich wiederholen.

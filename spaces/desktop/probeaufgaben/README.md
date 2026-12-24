# Probeaufgaben: Ist der zweite Ausführer besser?

Die Leitstelle im Gehirn kann eine Desktop-Aufgabe mit zwei Ausführern erledigen: mit `schleife` (dem heutigen) oder mit
`zweiter` (einem fremden Programm, das der [Starter](../starter/README.md) fährt). Dieser Messrahmen gibt beiden
dieselben Aufgaben, misst und sagt am Ende, ob der zweite besser ist. Bedient wird er von einem Menschen am Terminal.

**Stand:** gebaut und gegen Attrappen getestet. Die zehn echten Aufgaben fehlen noch, in der Liste stehen nur drei
Beispiele. Der zweite Ausführer ist angebunden, aber noch nicht eingerichtet
([was fehlt](../starter/README.md#was-zum-ausrollen-gehört-und-nicht-getan-ist)). Bis beides da ist, lautet das Urteil immer
„offen“.

## Was gemessen wird

Je Aufgabe und Ausführer:

| Wert | Woher |
|---|---|
| geschafft | deine Antwort auf „Geschafft? (j/n)“, gemessen an `geschafft_wenn`. Der Ausführer entscheidet das nicht selbst |
| Dauer | von da an, wo der Auftrag nicht mehr wartet, bis zur Meldung der Leitstelle, dass er zu Ende ist. War er nie wartend zu sehen, ab der Übergabe. Nachgesehen wird alle 0,5 Sekunden, genauer ist die Zahl nicht. Während des Starts zeigt der Stand noch „wartet“; sehr kurze Aufgaben können darum fast 0 Sekunden zeigen |
| Eingriffe | deine Antwort auf „Wie oft musstest du eingreifen?“ |

Wartezeit steht am Terminal, zählt aber nicht, etwa wenn vorher noch ein fremder Auftrag läuft.

Manche Läufe sagen nichts darüber, wie gut ein Ausführer ist. In der Tabelle steht dann „ohne Wert“ mit dem Grund. Sie gelten
ohne Fragen als nicht geschafft und machen das Urteil „offen“, gleich welcher der beiden dran war:

- **Trockenlauf.** So gilt jede Messung, bei der die Leitstelle nicht ausdrücklich sagt, dass echte Klicks an waren.
- **Es lag an der Umgebung:** abgelehnt oder nicht gestartet, von jemandem angehalten, Not-Aus, gesperrtes Fenster vorn,
  Tagesbudget aufgebraucht, Agent, Bildschirm oder Aufgabenbuch nicht erreichbar, Ausführer nicht eingerichtet.
- **Es ist nicht klar, woran es lag:** Ausgang ungewiss, ein einzelner Schritt abgelehnt oder gescheitert, unerwarteter
  Abbruch, unbekannter Grund.

Eine echte Niederlage ist es, wenn der Ausführer nicht zurechtkam: Zeit oder Runden aufgebraucht, aufgegeben, falsches
Fenster, Text nicht angekommen. Dann wirst du gefragt, und deine Antwort gilt. Die ganze Liste steht in `rahmen.py`
(`NIEDERLAGEN` und `OHNE_WERT`).

## Die Regel für das Urteil

- **besser:** Der zweite Ausführer hat mehr Aufgaben geschafft als die Schleife **und** war bei keiner Aufgabe, die beide
  geschafft haben, langsamer. Bis zu 1 Sekunde Unterschied gilt als gleich schnell, denn jede der beiden Dauern ist nur auf 0,5 Sekunden genau.
- **nicht besser:** Alles ist gemessen, aber eine der beiden Bedingungen fehlt.
- **offen:** Es gibt keine echte Aufgabe, eine Messung fehlt, oder eine Messung belegt nichts (siehe oben).

Eingriffe stehen in der Tabelle, entscheiden aber nicht; „-“ heißt, dass nicht gefragt wurde. Beispiele stehen dort als
„Beispiel, zählt nie“.

## Vorbereiten

Gebraucht wird dasselbe Python wie für den Sprachdienst, dazu PyYAML, und derselbe Schlüssel
([Anleitung](../sprache/README.md#schlüssel-anlegen)). Der Sprachdienst selbst muss nicht laufen. Alles in einem
PowerShell-Fenster, beide Pfade anpassen:

```powershell
$python = "C:\Pfad\zur\Umgebung\Scripts\python.exe"
Set-Location "C:\Pfad\zu\vibemind-os"
$env:VIBEMIND_SPRACHE_SCHLUESSEL_FILE = "$env:LOCALAPPDATA\VibeMind\sprache-schluessel.txt"
```

Läuft das Gehirn nicht unter `http://127.0.0.1:5000`, gehört seine Adresse in `VIBEMIND_SPRACHE_BRAIN_URL`. Nutzt der
Werkzeug-Dienst einen eigenen Aufgaben-Ordner, muss `VIBEMIND_DESKTOP_AUFGABEN_DIR` auch in diesem Fenster darauf zeigen,
sonst wirkt der Not-Aus nicht.

## Ansehen, ohne etwas zu senden

```powershell
& $python -m spaces.desktop.probeaufgaben
```

Das zeigt, was liefe, und braucht weder Gehirn noch Schlüssel. Nur eine Aufgabe:

```powershell
& $python -m spaces.desktop.probeaufgaben --nur beispiel-texteditor
```

## Messen

**Mit `--echt` können echte Klicks passieren.** Das entscheidet allein `VIBEMIND_DESKTOP_AUSFUEHREN=1` in der Umgebung des
Werkzeug-Dienstes. Der Messrahmen setzt den Schalter nie und kann ihn nicht sehen. Ist er aus, werden es Trockenläufe.
Das ist der richtige erste Versuch, ergibt aber kein Urteil. Vorher alles schließen, was nicht angefasst werden darf, und
während der Messung keine anderen Desktop-Aufträge geben.

**Reicht das Tagesbudget?** Die Schleife fragt je Runde einmal den Desktop-Agenten und braucht bis zu 8 Runden für eine
Aufgabe (`MAX_RUNDEN` in `brain/the_brain/core/desktop_schleife.py`). Wie oft er am Tag gefragt werden darf, steht in der
Datei, auf die `VIBEMIND_BUDGET_CONFIG` beim Gehirn zeigt, unter `agenten` → `brain-desktop` → `tagesgrenze`; denkt dort
Hermes (`VIBEMIND_DESKTOP_AGENT=hermes`), unter `hermes-desktop`. Auch der Trockenlauf verbraucht davon. Ist das Budget
leer, zählt die Messung nicht. Sind aber nur noch weniger als 8 Läufe übrig, bekommt die Schleife stillschweigend weniger
Runden, und das sieht wie eine echte Niederlage aus. Also vorher nachsehen: Für ein Urteil laufen alle Aufgaben in einem
Aufruf, und so weit muss das Budget reichen.

```powershell
& $python -m spaces.desktop.probeaufgaben --echt
```

Dasselbe, und das Ergebnis zusätzlich als JSON in eine neue Datei (eine vorhandene wird nicht überschrieben):

```powershell
& $python -m spaces.desktop.probeaufgaben --echt --ausgabe "$env:TEMP\probeaufgaben.json"
```

So läuft es ab:

1. Der Messrahmen warnt und fragt, ob er starten soll. Ohne „j“ wird nichts gesendet.
2. Jede Aufgabe läuft zweimal, erst mit `schleife`, dann mit `zweiter`. Vor jedem Mal stellst du den genannten
   Ausgangszustand her und bestätigst ihn.
3. Der Auftrag geht an die Leitstelle. Die nächste Aufgabe beginnt erst, wenn diese zu Ende ist.
4. Du beantwortest „Geschafft? (j/n)“ und „Wie oft musstest du eingreifen?“.
5. Am Ende stehen Tabelle, Urteil und Gründe da.

Jeder Aufruf misst neu. Mit `--nur` fehlen die übrigen Aufgaben, das Urteil bleibt dann „offen“, sobald es mehr als eine
echte gibt. Rückgabe (`$LASTEXITCODE`): 0 alles durchlaufen, 1 vorher beendet, 2 falscher Aufruf.

### Anhalten und Störungen

- **Strg+C** während einer Aufgabe lässt die Leitstelle anhalten. Bestätigt sie das nicht, wird der
  [Not-Aus](../sprache/README.md#not-aus) gesetzt. Was schon gemessen ist, wird noch gezeigt.
- **Kommt auf die Übergabe keine Antwort,** ist ungewiss, ob die Aufgabe läuft. Sie wird nie ein zweites Mal übergeben. Der
  Messrahmen bietet an, anzuhalten, und beendet die Reihe.
- **Antwortet das Gehirn mitten in einer Aufgabe 30 Sekunden lang nicht** oder kennt es den Auftrag nicht mehr, hält der
  Messrahmen von selbst an und beendet die Reihe.
- **Hält der zweite Ausführer nicht an,** endet die Reihe ebenfalls. Bis er steht, startet das Gehirn nichts Neues.

## Die zehn Aufgaben eintragen

Sie entstehen zusammen mit dem Betreiber und stehen dann in `aufgaben.yaml`, höchstens zehn. Bitte nichts erfinden: Es
sollen Aufgaben sein, die im Alltag wirklich vorkommen. Jeder Eintrag hat genau diese fünf Felder:

| Feld | Was hinein gehört |
|---|---|
| `id` | kurzer Name, 3 bis 40 Zeichen aus `a-z`, `0-9` und `-`, jeder nur einmal |
| `auftrag` | der Satz, der an die Leitstelle geht, höchstens 500 Zeichen, so wie man ihn sagen würde |
| `geschafft_wenn` | woran man am Bildschirm sieht, dass es geklappt hat; so genau, dass zwei Leute gleich urteilen |
| `vorher` | der Ausgangszustand, für beide Ausführer derselbe |
| `beispiel` | `false` bei einer echten Aufgabe; mit `true` zählt sie nie |

Ein Eintrag zum Abschauen:

```yaml
- id: beispiel-texteditor
  auftrag: "Öffne den Texteditor und schreibe den Satz: Heute ist ein guter Tag."
  geschafft_wenn: "Der Texteditor ist offen, und genau dieser Satz steht darin."
  vorher: "Kein Texteditor ist offen."
  beispiel: true
```

Die Datei liegt in einem öffentlichen Repository: keine Namen, keine Marken, keine privaten Daten. Und keine Aufgabe, die
etwas speichert, löscht, sendet oder kauft. Nach dem Eintragen den Aufruf ohne `--echt` machen: Er zeigt alle Aufgaben
oder nennt Eintrag und Feld, die nicht stimmen.

## Ungetestet

- ein Lauf gegen ein laufendes Gehirn, trocken wie echt
- Strg+C und Not-Aus dabei
- der zweite Ausführer mit dem echten Programm; bisher lief nur ein Stellvertreter
  ([mehr dazu](../starter/README.md#nicht-geprüft))
- ob die Reihenfolge etwas ausmacht: Der zweite Ausführer ist immer als zweiter dran und könnte davon haben, dass Programme
  schon einmal geöffnet waren

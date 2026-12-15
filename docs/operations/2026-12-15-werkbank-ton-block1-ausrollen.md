# Ausroll-Liste Werkbank Ton, Block 1 (15.12.2026)

Zweig `cc/stil-werkbank` im Repo vibemind-os. Diese Liste wird nur gelesen. **Nichts davon ist ausgeführt.**
Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Merge auf master braucht ebenfalls ein eigenes Ja.

## 1. Fester Stand

Der Stand liegt auf einem eigenen Zweig **`cc/werkbank-ton-block1`**. Dieser Zweig ist `33ea11eb` plus die
Nacharbeit „Wunsch notiert“ (brief8b), die noch nicht durchgesehen ist. Den Commit der Nacharbeit nennt die Meldung
zur Durchsicht; unten heißt er `<BLOCK1>`. Der Zweig enthält alles, was die Koordination durchgesehen hat, OHNE Stimmwahl:

| Teil | Commits |
|---|---|
| Mandantengrenze der Erklär-Marke, `+fakten` | dbb87783, 81525b74, 55ca2021 |
| Thema an der Wortgrenze | 2b7d18c1 |
| ElevenLabs-Tagesgrenze, keine Ersatzstimme | c3ce3794, 7db9d29f |
| „Nur Ton neu“ behält das Layout (Migration 115) | e7969a29, 6df6f28d, d5c2b922 |
| Aussprache je Firma (Datei, ohne Migration) | ce41e15c, 83ee220e, 5cb701bb |
| Werkbank-Seite: laufende Szene unter dem Video | 33ea11eb |
| Marke „Wunsch notiert“ in der Szenenliste | `<BLOCK1>` (Nacharbeit, Durchsicht offen) |

**Zwei Varianten, die Wahl trifft der Betreiber:**
- **Variante A, nur Block 1:** Der Stand heißt `<BLOCK1>`.
- **Variante T, Block 1 plus Tux:** Mit dem Ja des Betreibers wird `cc/tux-bewegt` (`49891ae4`) in
  `cc/werkbank-ton-block1` zusammengeführt. Der Merge-Commit heißt unten `<BLOCK1T>`.
  - Tux liegt auf `bb6b46c9` und berührt nur `claw/video_slides.py`, `video_werkbank/vorlagen/{erklaer,stil}.css` und deren Tests. Keine dieser Dateien ändert Block 1.
  - Die Koordination hat Tux durchgesehen und eine Probe-Zusammenführung ohne Konflikt gemacht.
  - Vorteil: Der Arbeiter am PC startet nur einmal neu. Für die API am Mini-PC ist Tux ohne Wirkung, weil nur der Arbeiter rendert.
- In beiden Varianten heißt der Stand unten `<STAND>`.
- **Variante T am PC:** Der Patch heißt weiter `bb6b46c9..<STAND>` mit `<STAND> = <BLOCK1T>`. Block 1 und Tux stammen beide von `bb6b46c9` ab, ein Patch trägt also beides.
- **Variante T am Mini-PC:** Der Weg bleibt derselbe, nur mit `<BLOCK1T>`. Die API importiert aus `claw/video_slides.py` nur `VORLAGEN` (`api/werkbank.py:29`). Tux lässt `VORLAGEN` unverändert und fügt nur `BILDER_VORLAGEN` hinzu. Die CSS-Vorlagen in `video_werkbank/vorlagen/` liest nur der Arbeiter. Am Mini-PC ändert Tux also nichts am Verhalten.

- Die Stimmwahl mit Migration 116 baut auf `cc/stil-werkbank` und gehört NICHT dazu. Sie kommt später.
- Alle Änderungen liegen unter `spaces/marketing/`. Neue Abhängigkeiten gibt es nicht.
- Basis ist `58147afa`, das ist der Stand von Welle 1a. Auf genau diesem Stand läuft heute die Marketing-API am Mini-PC.
- Welle 1b und Migration 114 sind NICHT im Zweig. Sie liegen nur auf master, von 4b98f0c3 bis 712e7aa9.

## 2. Weg auf den Mini-PC (ohne 1b und 114)

- **Heute:** `~/marketing-os` steht auf `58147afa`, Branch `master`, sauber.
- **Normaler Weg:** Der Sales-Laden ruft `deploy/marketing-aktualisieren.sh` auf, das `git merge --ff-only origin/master` ausführt. Dieser Weg würde 1b mitnehmen und darf deshalb NICHT benutzt werden.
- **Statt dessen:** Den Checkout direkt auf `<STAND>` stellen, losgelöst vom Branch. Das geht, weil `<STAND>` ein Nachfahre von `58147afa` ist. Für Tux gilt das ebenfalls, denn `bb6b46c9` stammt von `58147afa` ab.
- **Folge bis zum Merge:**
  - Der nächste Sales-Lauf von `update.sh` scheitert im Marketing-Teil mit „Not possible to fast-forward“. Das bricht Sales nicht ab, und Marketing bleibt auf `<STAND>`.
  - Bis zum Merge bei Sales-Läufen `MARKETING_OS=` (leer) setzen, damit der Marketing-Teil übersprungen wird.
- **Merge auf master (später, eigenes Ja):** `33ea11eb` lässt sich konfliktfrei in `origin/master` (`ac2a1752`) zusammenführen. Geprüft 15.12. in einem Wegwerf-Arbeitsbaum, automatisch zusammengeführt wurden `oberflaeche/__init__.py`, `daten.py`, `huelle.py` und das Startskript. Vor dem Merge für `<STAND>` erneut prüfen.
  - Danach läge auf master beides: 1b mit 114 und dieser Block.
  - `~/marketing-os` darf dann erst wieder auf master, wenn 114 eingespielt und 1b freigegeben ist.

## 3. Schritte (Reihenfolge Pflicht)

**Vor jedem Schritt:**
- Einen Claim im WORKBOARD eintragen und sofort committen.
- Weil Datenbank und Dienst am Mini-PC maschinenweit sind, auch einen Claim im Vault eintragen (`secondbrain\00_Meta\002_Koordination_Live.md`) und sofort committen.
- Die Koordination führt aus, Schritt für Schritt, nach dem jeweiligen Ja des Betreibers.

### Schritt A: Migration 115 auf der echten Datenbank

- **Stand:** Probe grün, 15.12. 17:54, von der Koordination mit `verify_115.sql` in einer Transaktion mit ROLLBACK.
- **Befehl** am Mini-PC, SQL über stdin, Muster wie bei den bisherigen Migrationen:
  ```
  git cat-file blob <STAND>:spaces/marketing/db/115_video_ton_neu.sql | tr -d '\r' | ssh offload-vm "docker exec -i debian-supabase-db-1 psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d postgres"
  ```
  Die Datei wird an den Commit gebunden, nicht aus dem Arbeitsbaum gelesen, und ohne Wagenrückläufe übergeben. Der Arbeitsbaum am PC kann CRLF haben und steht nicht auf `<STAND>`. Seit der Probe ist die Datei unverändert.
- **Was er ändert:**
  - Neue Spalte `marketing.video_szenen.layout_versatz`, Vorgabe 0.
  - Neue Funktion `marketing.video_szene_ton_neu(uuid)`.
  - Keine bestehende Funktion wird geändert.
  - `lock_timeout` 5 s: Ist die Tabelle belegt, bricht die Migration ab, statt den Betrieb aufzuhalten.
- **Erfolg:**
  - `COMMIT` ohne Fehler.
  - Danach `verify_115.sql` in einer Transaktion mit ROLLBACK, Ergebnis grün.
  - Nur lesend: Die Spalte existiert, alle Szenen haben `layout_versatz = 0`.
- **Zurück** (erst nachdem API und Arbeiter zurück sind):
  ```
  DROP FUNCTION marketing.video_szene_ton_neu(uuid);
  ALTER TABLE marketing.video_szenen DROP COLUMN layout_versatz;
  ```
  Folge: Szenen, die schon über „Nur Ton neu“ liefen, wechseln beim nächsten Rendern einmal das Layout. Fertige Clips bleiben, wie sie sind.

### Schritt B: Marketing-API am Mini-PC

- **Befehle** (`~/marketing-os`):
  ```
  git status --porcelain --untracked-files=no   # muss leer sein
  git rev-parse HEAD                             # muss 58147afa… sein
  git fetch --no-recurse-submodules origin cc/werkbank-ton-block1
  git merge-base --is-ancestor 58147afa <STAND> && git checkout --detach <STAND>
  sudo -n systemctl restart marketing-api
  curl -fsS --max-time 5 http://127.0.0.1:5510/api/health
  git rev-parse HEAD > .git/marketing-api-gestartet
  ```
- **Was er ändert:**
  - Prüfseite mit Kasten der laufenden Szene, Knopf „Nur Ton neu“, Aussprache-Zeile, Hinweise zur Tagesgrenze.
  - Neue Pult-Routen `ton-neu` und `aussprache`, `aussprache/entfernen`.
  - `/arbeit` liefert je Werk das Feld `aussprache`.
  - Aussprache-Dateien entstehen erst beim ersten „Merken“ in `<MARKETING_FIRMEN_ABLAGE>/_aussprache/`. Die Variable ist am laufenden API-Prozess gesetzt, geprüft 15.12.
- **Erfolg:**
  - `systemctl is-active marketing-api` meldet active, die Gesundheitsprobe antwortet mit 200.
  - Eine Prüfseite eines fertigen Videos öffnen: Kasten unter dem Video, die Szene wechselt beim Abspielen.
- **Sperre, solange der Mini-PC losgelöst auf dem Block steht:**
  - Niemand macht dort `git checkout master` mit Vorspulen, auch nicht für Welle 1b.
  - Grund: Das nähme den Block aus der API, während 115 in der Datenbank bleibt.
  - Erst nach dem Merge des Blocks auf master und der Freigabe von 1b und 114 geht es wieder über den normalen Weg.
- **Mischstand:** Die API kommt vor dem Arbeiter. Der alte Arbeiter übergeht das neue Feld `aussprache`, er spricht ohne Firmenliste wie heute. „Nur Ton neu“ wirkt dann schon, nur die Layout-Treue fehlt bis Schritt C.
- **Zurück:**
  ```
  git checkout master                           # lokal 58147afa
  sudo -n systemctl restart marketing-api
  git rev-parse HEAD > .git/marketing-api-gestartet
  ```
  Die Aussprache-Dateien dürfen liegen bleiben, sie stören nicht.

### Schritt C: Arbeiter und Startskript am PC (ein Neustart)

- **PC-Betrieb** (`C:\Users\User\Desktop\Vibemind_V1\vibemind-os`, losgelöster HEAD, kein Zweig) steht heute auf `72755b52`.
  - Unter spaces/marketing entspricht das `bb6b46c9` plus zwei Abweichungen des Betriebs: die Start-Sperre im Startskript (80227cf3, mit `test_starter_sperre.py`) und `MARKETING_STIL_ABLAGE`.
  - Die Abweichungen sind gewollt und kein Fehler. Der Patch passt trotzdem: `git apply --check` für `bb6b46c9..33ea11eb` (24 Dateien) lief bei der Koordination sauber durch, auch ohne `--3way`.
  - Fremde Änderungen im Checkout nicht anfassen.
- **Befehle**, wie bei 72755b52:
  ```
  git diff bb6b46c9 <STAND> -- spaces/marketing > <scratchpad>\block1.patch
  git apply --check --3way <scratchpad>\block1.patch
  git apply --3way <scratchpad>\block1.patch
  ```
  Im Startskript den Wert der Tagesgrenze eintragen: `WERKBANK_ELEVENLABS_TAG = '100'` (beim Werkbank-Arbeiter, Wert vom Betreiber), siehe Punkt 4.
  ```
  git add -- spaces/marketing
  git commit -m "chore(betrieb): spaces/marketing Werkbank Ton Block 1 (cc/werkbank-ton-block1 <STAND>)"
  ```
  Arbeiter neu starten:
  - Prozesse mit `spaces.marketing.workers.werkbank_arbeiter` beenden.
  - Dann `marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter`.
- **Vorher prüfen:** Läuft gerade kein Werk (keine Szene in `wird_erzeugt`, kein offener Video-Auftrag in der Werkbank)? Sonst warten.
- **Was er ändert:**
  - Mandantengrenze der Erklär-Marke. Startskript und Arbeiter gehen zusammen, weil die Kopplung in beide Richtungen gilt.
  - Tagesgrenze mit Zähler `%LOCALAPPDATA%\VibeMind\elevenlabs_tag\`.
  - Keine Ersatzstimme.
  - Layout-Versatz beim Rendern.
  - Aussprache je Firma beim Sprechen.
  - Thema und Stufe werden an der Wortgrenze gekürzt.
  - Nur in Variante T: die bewegte Figur und der Feinschliff der Folien (Tux).
- **Erfolg:**
  - Genau ein Prozess-Paar des Arbeiters läuft, geprüft mit Python psutil.
  - `/healthz` auf Port 8155 meldet „wartet“.
  - Am Prozess gesetzt: `WERKBANK_ERKLAER_MARKEN` (mit 4. Feld), `WERKBANK_ELEVENLABS_TAG`, `MARKETING_STIL_ABLAGE`, `WERKBANK_STIMME`.
- **Ton-Dienst** (:8138): Er läuft am PC heute nicht, geprüft 15.12. Er wird nicht gebraucht, weil der Direktmodus läuft. Startet ihn später jemand, muss er auf demselben Stand sein wie der Arbeiter, weil `/satz` das Feld `aussprache` kennen muss.
- **Zurück:**
  - Den Betriebs-Commit zurücknehmen (`git revert`), damit gilt wieder 72755b52.
  - Den Arbeiter neu starten.
  - Der Zähler-Ordner darf liegen bleiben.

## 4. Was der Betreiber vorher festlegt

- `WERKBANK_ELEVENLABS_TAG`: Höchstzahl der Szenen am Tag über ElevenLabs. **Festgelegt vom Betreiber am 15.12.: 100.**
  - Der Wert steht nur im Startskript des PC-Betriebs. Im Zweig bleibt die Vorgabe im Code bei 40, ohne Eintrag gilt 40.
  - Ein Video mit 8 bis 15 Szenen braucht beim ersten Durchlauf so viele Plätze, wie es Szenen hat, und jedes „Nur Ton neu“ einen weiteren.
- Ob für Schritt B bis zum Merge `MARKETING_OS=` (leer) bei Sales-Läufen gelten soll.

## 5. Prüfung danach

**Ohne bezahlten Aufruf (gleich nach C):**
- Arbeiter: `/healthz` grün, ein Prozess-Paar, die Variablen sind gesetzt (nur ob gesetzt, ohne Werte für Schlüssel).
- Zähler: Der Ordner `elevenlabs_tag` wird beim ersten Sprechen angelegt. Vorher fehlt er, das ist richtig so.
- Prüfseite eines fertigen Videos:
  - Der Kasten folgt beim Abspielen.
  - Ein Klick in der Liste springt.
  - Bei Pause bleibt der Kasten stehen.
  - Die Aussprache-Zeile ist sichtbar.
  - Der Knopf „Nur Ton neu“ zeigt den Kostensatz.
- Aussprache: „Merken“ und danach „Entfernen“ an einem Probe-Wort. Die Datei entsteht und ist danach wieder leer. Es wird nichts gesprochen.
- Mandantengrenze, nur lesend (ohne Auftrag): `stil_mandant` und `fakten_mandant` liefern für ein fremdes Konzept den eigenen Mandanten.

**Erst mit einem bezahlten Aufruf** (ein „Nur Ton neu“ an einer Szene, eigenes Ja, kostet einen ElevenLabs-Aufruf und einen Platz der Tagesgrenze):
- Die Szene spricht neu, Text und Layout bleiben gleich, das Video wird neu zusammengesetzt.
- Eine Zeile `sprechen` erscheint im Zähler, ohne Text.
- Ein eingetragenes Aussprache-Wort klingt wie eingetragen, die Untertitel zeigen das Original.
- Ein zweiter Klick während des Laufs zeigt „läuft schon“ und erzeugt keinen zweiten Auftrag.

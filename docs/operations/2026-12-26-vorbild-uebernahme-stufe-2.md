# Vorbild-Übernahme Stufe 2 ausrollen

Nachtrag: `docs/superpowers/specs/2026-12-26-vorbild-uebernahme-stufe-2-nachtrag.md`. Bauplan Teil A:
`docs/superpowers/plans/2026-12-26-vorbild-stufe-2-teil-a.md`. Stufe 1: `docs/operations/2026-12-25-vorbild-uebernahme-stufe-1.md`.

Reihenfolge laut Nachtrag: erst der PC (der Arbeiter versteht beide Formate), dann der Vorbilder-Dienst an der Zentrale,
zuletzt `VORBILDER_ERKLAER` für die erste Marke. Stufe 2 wird erst ausgerollt, wenn Stufe 1 ihren ersten echten Lauf
bestanden hat. Jeder Schritt mit **Wort** braucht das Wort des Betreibers, vorher geschieht er nicht.

**Stand 26.12.2026: ausgerollt, zweite Klasse aus.** Abweichend vom Satz oben ist Teil A am 26.12.2026 an der
Zentrale ausgerollt worden (Schritte 1 bis 5, Stand master `c39b212e`), bevor Stufe 1 ihren ersten echten Lauf
hatte, und die Zentrale kam vor dem PC. Festlegung der Koordination: `VORBILDER_ERKLAER` bleibt für alle Marken
leer, damit findet der Dienst kein Erklärvideo, und der Zweck der Reihenfolge (kein echter Lauf der Stufe 2 vor
dem ersten Lauf der Stufe 1) bleibt gewahrt. Sicherung an der Zentrale: `~/rowboat-headless/vor-stufe-2-20261226-023300`,
altes Abbild `rowboat-vorbilder:vor-stufe-2`. Die Ablage steht auf Fassung 2, `zustand.json.fassung-1` liegt daneben
und gleicht der Sicherung Byte für Byte. Schritte 6 und 7 sind nicht geschehen und brauchen weiter das Wort des
Betreibers. Der Rückweg unten ist nie ausgeführt worden.

## Stufe 2, Teil A ausrollen

Was ausgerollt wird: Der Dienst `rowboat-vorbilder` sucht für die Marken in `VORBILDER_ERKLAER` nach allen
Kurzvideo-Sätzen auch Erklärvideos (quer, 240 bis 900 Sekunden, Suchfenster 28 Tage, höchstens zwei Suchaufrufe je Lauf
und Marke, höchstens drei offene Erklärvideos von zehn offenen Kandidaten). Seine Ablage wechselt von Fassung 1 auf
Fassung 2; die alte Datei legt er dabei als `zustand.json.fassung-1` daneben. Dazu kommen ein neuer Skill-Text
`vorbilder` und eine neue Anweisung der Hintergrund-Aufgabe.

Nichts davon ist bisher gelaufen: Alle Tests laufen gegen eine unechte Gegenstelle von YouTube.

### 1. Voraussetzungen

- Teil A liegt auf dem Hauptzweig, und der Stand am PC ist genau der Hauptzweig (Vergleich in Schritt 3).
- Der PC ist auf Stufe 2 (Teil B), sonst bleibt eine Erklärvideo-Auswahl am PC liegen.
- Nicht in einem Suchfenster der Aufgabe ausrollen (06:00 bis 06:20 und 16:00 bis 16:20 UTC).
- Port 8161 bleibt derselbe; vor dem Bauen freien Speicher am Mini-PC ansehen wie im README.

### 2. Sichern (Wort)

Am Mini-PC. Der Dienst wird dafür angehalten, damit die Sicherung genau die Datei ist, die er später umstellt:

```sh
cd ~/rowboat-headless
docker compose --profile vorbilder stop rowboat-vorbilder
ls -A vorbilder-daten                     # nur zustand.json; liegt dort schon zustand.json.fassung-1: anhalten
s=vor-stufe-2-$(date -u +%Y%m%d-%H%M%S) && mkdir -m 0700 "$s" && echo "$s"
cp -p vorbilder-daten/zustand.json "$s"/
cp -p ~/rowboat-data/skills/vorbilder/SKILL.md ~/rowboat-data/bg-tasks/vorbilder-suche/task.yaml "$s"/
cp -rp vorbilder "$s"/vorbilder-kontext
docker tag rowboat-vorbilder:local rowboat-vorbilder:vor-stufe-2
ls -lA "$s"
```

Liegt `zustand.json.fassung-1` schon da (etwa von einem abgebrochenen Versuch), legt der neue Dienst keine neue
Sicherung an und behält die alte. Dann zuerst klären, woher sie stammt.

### 3. Vergleichen und bauen

Genau wie im README unter „Vorbilder“, Schritt 3 (`spaces/rowboat/deploy/headless/README.md`): am PC in Git Bash
`git rev-list --left-right --count origin/master...HEAD` muss `0  0` ergeben, dann `compose.yml`, `mcp-eintrag.json` und
`.dockerignore` am Mini-PC nach `vor-vorbilder-<Zeitpunkt>/` sichern und mit `diff --strip-trailing-cr` vergleichen.
Abweichen darf nur der Teil von `rowboat-vorbilder` (dieses Mal: eine Kommentarzeile zu `VORBILDER_ERKLAER`). Weicht etwas
anderes ab: anhalten.

```sh
pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurVorbilder            # am PC: Kontext, Skill, compose.yml
cd ~/rowboat-headless                                                        # Mini-PC
docker compose --profile vorbilder up -d --build rowboat-vorbilder
curl -s http://127.0.0.1:8161/health                                         # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8161/mcp   # 401 ohne Schlüssel
docker compose --profile vorbilder logs --tail 20 rowboat-vorbilder
```

`VORBILDER_ERKLAER` ist zu diesem Zeitpunkt noch nicht gesetzt: Der neue Dienst sucht wie bisher nur Kurzvideos.

### 4. Skill-Text und Aufgabe ersetzen

**Skill-Text:** `bauen.ps1 -NurVorbilder` hat `~/rowboat-data/skills/vorbilder/SKILL.md` schon überschrieben (der alte
liegt in der Sicherung aus Schritt 2). Prüfen, dass der neue angekommen ist, am PC:

```sh
ssh offload-vm 'cat ~/rowboat-data/skills/vorbilder/SKILL.md' | diff --strip-trailing-cr - spaces/rowboat/deploy/headless/skills/vorbilder/SKILL.md
```

Keine Ausgabe heißt gleich.

**Aufgabe:** `bauen.ps1` kopiert sie nicht. Ersetzt wird nur der Absatz `instructions:` der laufenden `task.yaml`;
`active` und die Felder, die Rowboat selbst führt (`lastRunAt` und Verwandte), bleiben. Am PC:

```sh
ssh offload-vm 'cat > ~/rowboat-headless/vorbilder/aufgabe.yaml' < spaces/rowboat/deploy/headless/vorbilder/aufgabe.yaml
```

Am Mini-PC. Das Stück zum Ersetzen kommt als Datei in den Ordner der Sicherung, denn der Rückweg braucht es noch einmal:

```sh
s=vor-stufe-2-<Zeitpunkt>                                  # der Ordner aus Schritt 2
cat > ~/rowboat-headless/"$s"/anweisung_ersetzen.py <<'PY'
"""Ersetzt in der Aufgabe (erstes Argument) nur den Absatz instructions durch den aus der Vorlage (zweites)."""
import os, sys
ziel, vorlage = sys.argv[1], sys.argv[2]
def absatz(zeilen):
    anfang = [n for n, z in enumerate(zeilen) if z.startswith("instructions:")]
    if len(anfang) != 1:
        sys.exit("instructions: nicht genau einmal gefunden, nichts geändert")
    ende = anfang[0] + 1
    while ende < len(zeilen) and zeilen[ende].startswith(" "):
        ende += 1
    return anfang[0], ende
alt = open(ziel, encoding="utf-8").read().splitlines(keepends=True)
neu = open(vorlage, encoding="utf-8").read().splitlines(keepends=True)
(a, b), (c, d) = absatz(alt), absatz(neu)
with open(ziel + ".neu", "x", encoding="utf-8") as f:
    f.write("".join(alt[:a] + neu[c:d] + alt[b:]))
os.replace(ziel + ".neu", ziel)
print("instructions ersetzt")
PY
cd ~/rowboat-data/bg-tasks/vorbilder-suche
python3 ~/rowboat-headless/"$s"/anweisung_ersetzen.py task.yaml ~/rowboat-headless/vorbilder/aufgabe.yaml
diff ~/rowboat-headless/"$s"/task.yaml task.yaml           # nur der Absatz instructions
grep -n '^active:' task.yaml                                # derselbe Wert wie vorher
```

Danach in der App nachsehen, dass die Aufgabe „Vorbilder-Suche“ noch in der Liste steht: Eine Aufgabe, die nicht zum
Schema passt, lässt Rowboat ohne Meldung weg. Fehlt sie, die Datei aus der Sicherung zurücklegen.

### 5. Umstellung der Ablage prüfen

Der Dienst stellt die Ablage beim ersten Aufruf eines Werkzeugs um, etwa „zeig mir die Vorbilder“ im Chat oder beim
nächsten Lauf. Danach am Mini-PC:

```sh
cd ~/rowboat-headless
ls -l vorbilder-daten                                       # zustand.json und zustand.json.fassung-1, beide 0600
python3 -c 'import json; print(json.load(open("vorbilder-daten/zustand.json"))["fassung"])'   # 2
```

Meldet der Dienst „Die Datenablage ist nicht lesbar.“, ließ sich die Sicherung oder die neue Datei nicht schreiben; die
alte `zustand.json` ist dann unverändert. Rechte des Ordners prüfen (0700, uid 1000), nicht die Datei anfassen.

### 6. `VORBILDER_ERKLAER` für die erste Marke (Wort)

In `~/rowboat-headless/vorbilder.env` eine Zeile mit Kurznamen aus `VORBILDER_MARKEN`, mit Komma getrennt. Ein Kurzname,
der dort nicht steht, hält den Dienst beim Start an.

```sh
cd ~/rowboat-headless
( umask 077; printf '%s\n' "VORBILDER_ERKLAER=radhaus" >> vorbilder.env )   # Beispiel; der echte Kurzname
docker compose --profile vorbilder up -d rowboat-vorbilder
docker compose --profile vorbilder logs --tail 20 rowboat-vorbilder          # kein "VORBILDER_ERKLAER: ..."
```

`restart` genügt nicht: Die Datei liest compose nur beim Anlegen des Containers.

**Tagesgrenze im Blick behalten.** Die 80 Suchaufrufe gelten je Tag nach Pazifik-Zeit, und in einen solchen Tag fallen
beide Läufe: der um 16 UTC und der folgende um 6 UTC. Auch ein Lauf von Hand und jeder zweite Versuch nach einer Störung
zählen mit. Ein Lauf kostet einen Aufruf je Kurzvideo-Satz aller Marken und dazu bis zu zwei je Marke in
`VORBILDER_ERKLAER`. Faustformel für einen Tag ohne Störung:

`2 × (Sätze aller Marken + 2 × eingeschaltete Marken) ≤ 80`, also `Sätze + 2 × eingeschaltete Marken ≤ 40`.

Bei sechs Sätzen je Marke und der zweiten Klasse für alle reicht das für fünf Marken (5 × 6 + 2 × 5 = 40); bei sechs
Marken (6 × 6 + 2 × 6 = 48) wird es im zweiten Lauf eng. Dann bricht dieser mit „Tagesmenge erreicht, …“ ab, und weil
die Erklärvideos nach den Kurzvideos drankommen, fallen sie zuerst aus.

### 7. Erster Lauf mit zweiter Klasse (Wort)

Wie im README unter „Erster Lauf von Hand“, dazu die Suchaufrufe vorher und nachher zählen:

```sh
python3 -c 'import json; print(json.load(open("vorbilder-daten/zustand.json"))["laeufe"]["suchaufrufe"])'
```

Erwartet: je Lauf so viele Aufrufe wie Kurzvideo-Sätze aller Marken, dazu für jede eingeschaltete Marke höchstens zwei.
Ein zweiter Versuch nach einer Störung zählt mit. Auf der Seite `knowledge/Vorbilder/<kurzname>.md` stehen Erklärvideos
unter „Vorschläge: Erklärvideos“, jeder Fund trägt eine Zeile „Klasse: … · Länge …“.

### 8. Aufräumen der Sicherungen

`zustand.json.fassung-1` und der Ordner `vor-stufe-2-<Zeitpunkt>` enthalten Angaben von YouTube, und der Dienst räumt sie
nicht auf. Ist kein Rückweg mehr gewollt, spätestens 28 Tage nach dem Ausrollen von Hand löschen. Das Löschen entscheidet
der Betreiber. Danach das alte Abbild: `docker image rm rowboat-vorbilder:vor-stufe-2`.

### Rückweg

Was nach dem Ausrollen geschah (neue Funde, Urteile, Auswahl), fehlt danach. Auch eine Auswahl, die nach dem Ausrollen
zurückgenommen wurde, steht danach wieder als ausgewählt in der Ablage. Ihre Auswahldatei fehlt, darum handelt der PC
nicht; der Betreiber nimmt sie im Chat erneut zurück („doch nicht Nummer …“). Am Mini-PC, außerhalb eines Suchfensters:

1. Dienst anhalten und den Stand der Fassung 2 zur Sicherung legen:

   ```sh
   cd ~/rowboat-headless
   s=vor-stufe-2-<Zeitpunkt>                                # der Ordner aus Schritt 2
   docker compose --profile vorbilder stop rowboat-vorbilder
   cp -p vorbilder-daten/zustand.json "$s"/zustand.json.fassung-2
   mv -f vorbilder-daten/zustand.json.fassung-1 vorbilder-daten/zustand.json
   ```

   `mv` statt `cp`: Bliebe `zustand.json.fassung-1` liegen, legte ein späteres Ausrollen keine frische Sicherung an.

2. Auswahldateien, deren Nummer der alte Stand nie vergeben hat, zur Sicherung legen. Der alte Dienst räumt sie nicht weg,
   der PC sähe sie weiter, und der alte Dienst vergäbe ihre Nummern neu:

   ```sh
   python3 - "$s" <<'PY'
   import json, pathlib, re, sys
   h = pathlib.Path.home()
   nummern = json.loads((h / "rowboat-headless/vorbilder-daten/zustand.json").read_text())["nummern"]
   ziel = h / "rowboat-headless" / sys.argv[1] / "auswahl-nach-stufe-2"
   for datei in sorted((h / "rowboat-data/knowledge/Vorbilder/Auswahl").glob("*.json")):
       teile = re.fullmatch(r"([a-z][a-z0-9]{1,30})-([1-9][0-9]{0,8})\.json", datei.name)   # wie im Dienst
       if teile and int(teile[2]) > nummern.get(teile[1], 0):
           ziel.mkdir(mode=0o700, exist_ok=True)
           datei.rename(ziel / datei.name)
           print("zur Sicherung:", datei.name)
   PY
   ```

3. Skill-Text, Anweisung der Aufgabe, Bau-Kontext und Umgebung zurück. Von der Aufgabe kommt wie auf dem Hinweg nur der
   Absatz `instructions:` zurück, mit der gesicherten Datei als Vorlage; `active` und die Felder, die die App selbst
   führt, bleiben auf dem heutigen Stand:

   ```sh
   cp -p "$s"/SKILL.md ~/rowboat-data/skills/vorbilder/SKILL.md
   python3 "$s"/anweisung_ersetzen.py ~/rowboat-data/bg-tasks/vorbilder-suche/task.yaml "$s"/task.yaml
   cp -rp "$s"/vorbilder-kontext/. vorbilder/
   sed -i '/^VORBILDER_ERKLAER=/d' vorbilder.env
   ```

   `compose.yml`, `mcp-eintrag.json` und `.dockerignore` kommen aus `vor-vorbilder-<Zeitpunkt>/` aus Schritt 3 zurück.

4. Den alten Dienst starten, ohne neu zu bauen:

   ```sh
   docker tag rowboat-vorbilder:vor-stufe-2 rowboat-vorbilder:local
   docker compose --profile vorbilder up -d rowboat-vorbilder
   curl -s http://127.0.0.1:8161/health                     # {"status":"ok"}
   docker compose --profile vorbilder logs --tail 20 rowboat-vorbilder
   ```

Die Seiten unter `knowledge/Vorbilder/` zeigen noch den Stand der Stufe 2; der alte Dienst schreibt sie spätestens beim
nächsten Lauf neu. Die Sicherungen im Ordner `vor-stufe-2-<Zeitpunkt>` unterliegen derselben Frist wie in
Schritt 8.

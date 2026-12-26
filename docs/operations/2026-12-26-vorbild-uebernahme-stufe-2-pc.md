# Vorbild-Übernahme Stufe 2, Teil B ausrollen (PC)

Nachtrag: `docs/superpowers/specs/2026-12-26-vorbild-uebernahme-stufe-2-nachtrag.md`, Teil B. Plan:
`docs/superpowers/plans/2026-12-26-vorbild-stufe-2-teil-b.md`. Stufe 1: `docs/operations/2026-12-25-vorbild-uebernahme-stufe-1.md`.

Was ausgerollt wird: Der Arbeiter am PC nimmt neben `reel` auch `erklaervideo` an. Ein Erklärvideo bekommt keine
Bauanleitung; es endet als Skill-Entwurf der Regie unter `<Ablage>/skills/vb-<kurzname>-<nummer>/` (vier Dateien,
`herkunft.json` mit `stand: entwurf` und `mandant: allgemein`) oder als „gescheitert“ mit einem eigenen Satz. Prüfen
lassen und freigeben bleibt Sache des Betreibers (`python -m spaces.video.regie.skills.freigabe_befehl`, siehe README
der Regie). Ein Reel läuft wie in Stufe 1.

Nichts davon ist bisher gelaufen: Alle Tests laufen gegen unechte Gegenstellen (Lade-Programm, Laura, Tür, Modell).
Ob das Modell der Tür in zwei Anläufen einen Entwurf schreibt, den die Annahme besteht, ist ungeprüft.

## Reihenfolge

Jeder Schritt mit **Wort** braucht das Wort des Betreibers. Der PC kommt **vor** dem Vorbilder-Dienst an der Zentrale
(Teil A): Ein PC auf Stufe 1 lässt jedes Erklärvideo mit „Erklärvideos übernimmt erst Stufe 2.“ liegen. Stufe 2 wird
erst ausgerollt, wenn Stufe 1 ihren ersten echten Lauf bestanden hat.

**Stand 26.12.2026: am PC nachgezogen.** Abweichend vom Satz oben sind die Schritte 1 bis 3 am 26.12.2026 geschehen
(Stand master `c39b212e`, nur `spaces/marketing/workers/vorbild_arbeiter.py` und `spaces/video/regie`), nach der
Zentrale statt vor ihr. Festlegung der Koordination: Die zweite Suchklasse bleibt für alle Marken aus, also kommt
kein Erklärvideo in die Auswahl. Beim Nachziehen lag keine Auswahl vor, der Arbeiter meldet nach dem Neustart
„nichts zu tun“. Ein echter Lauf mit einem Erklärvideo ist nicht geschehen.

### 1. Vorher prüfen

- Unter `knowledge/Vorbilder/Auswahl/` am PC nach Dateien mit `"format": "erklaervideo"` sehen. Mit `stand: offen`
  und `herunterladen_erlaubt: true` lädt der Arbeiter so eine Auswahl gleich im ersten Durchgang nach dem Neustart.
  Soll das nicht geschehen, zuerst im Chat zurücknehmen.
- In der Ablage der Regie (`VIDEO_SKILL_ABLAGE`) unter `skills/` nach Ordnern `vb-*` sehen. Die Übernahme ersetzt nur
  einen Ordner, den ihr eigener Zustand als unveränderten eigenen Entwurf kennt. Jeden anderen Ordner dieses Namens
  fasst sie nicht an; die Auswahl scheitert dann mit Satz.
- Die Tests im Arbeitsbaum, nie die ganze Suite:
  `python -m pytest spaces/video/tests/test_regie_uebernahme*.py spaces/video/tests/test_regie_katalog*.py spaces/video/tests/test_regie_skill*.py spaces/video/tests/test_regie_readme*.py spaces/marketing/workers/tests/test_vorbild_arbeiter.py -q -p no:cacheprovider`
  (ohne `VORBILD_UEBERNAHME_CLI_PROBE`).

### 2. Code am PC nachziehen (Wort)

- Im Betriebs-Checkout von vibemind-os am PC den Stand mit Teil B einspielen, wie bei jedem Ausrollen dort. Den Commit
  davor notieren (für den Rückweg).
- Danach aus einem fremden, leeren Ordner mit dem Python des Arbeiters prüfen, dass der Import geht:
  `python -c "import spaces.video.regie.uebernahme.ablauf, spaces.marketing.workers.vorbild_arbeiter"` mit
  dem Betriebs-Checkout als `PYTHONPATH`.
- Startskript, Tür, Budget-Zeile und Umgebung bleiben, wie sie sind. Neue Variablen gibt es nicht.

### 3. Nur den Arbeiter neu starten (Wort)

- Nur den Eintrag `marketing_vorbild_arbeiter` (Port 8166) neu starten, wie beim Einschalten in Stufe 1 (Schritt 8).
  Die Tür (8160) und die übrigen Marketing-Dienste laufen weiter.
- Der Marketing-Wächter zählt geplante Neustarts (drei in sechs Stunden, dann bleibt der Dienst aus). Die Runde darum
  mit anderen Arbeiten am PC bündeln.

### 4. Woran man sieht, dass es läuft

- `GET http://127.0.0.1:8166/health` antwortet mit JSON; nach dem ersten Durchgang zeigt `knowledge/Vorbilder/Uebernahme-Stand.md`
  einen neuen Zeitstempel. Zeilen für Reels sehen aus wie vorher.
- Eine Erklärvideo-Auswahl steht dort nicht mehr als „bleibt liegen“. Erwartet in dieser Reihenfolge: „wartet“ /
  „läuft“ / „fertig: Skill-Entwurf `vb-<kurzname>-<n>` liegt bereit, Bildprüfung und Freigabe stehen aus.“, dazu die
  Meldung aufs Handy „Vorbild <kurzname> Nummer <n>: fertig.“ (dieselbe Form wie in Stufe 1).
- Danach: In `<Ablage>/skills/vb-<kurzname>-<n>/` liegen genau `SKILL.md`, `stil.json`, `stilblatt.css` und
  `herkunft.json`; im Katalog-Eintrag `erklaer-NNN` keine Datei `video.*`; unter `<Ablage>/uebernahme/<kurzname>-<n>/`
  die Fassung mit Anfrage (ohne Bilder), Antworten, Prüfungen, queren Kontaktbögen, Messwerten und Ergebnis.
  Unter `knowledge/Bauanleitungen/` entsteht für ein Erklärvideo nichts.
- Ein erster echter Lauf mit einem Erklärvideo geschieht nur auf Wort (Abo-Anfragen, Laden). Vorher mindestens 6 GB
  freien Speicher messen; ein Erklärvideo bis 15 Minuten braucht in Laura länger als ein Reel (nicht gemessen).

## Grenzen im Betrieb

Wie in Stufe 1: 3 Ladevorgänge am Tag, 2 Versuche je Auswahl, 2 Anfragen je Versuch des Ansehens, 2 solche Versuche,
hart 4 Anfragen je Auswahl; dieselbe Tür, dasselbe Modell, keine eigene Budget-Zeile. Dazu für Erklärvideos:

- Nicht lesbar (Ablage der Regie, Ordner der Skills, Freigabe-Register, Katalog-Eintrag) heißt „wartet“, ohne Anfrage
  und ohne Versuch. Name zu lang, Name freigegeben oder Ordner nicht der eigene unveränderte Entwurf heißt
  „gescheitert“, ohne Anfrage und ohne Änderung.
- Lehnt die Annahme einen geprüften Entwurf beim Schreiben ab, wartet die Auswahl, ohne einen Versuch zu verbrauchen,
  und legt dieselbe Antwort im nächsten Durchgang ab. Die Sätze der Annahme stehen nur in `ergebnis.json` der Fassung.
- Die Übernahme löscht nie einen Skill-Ordner. Die 28-Tage-Frist für Transkript, Standbilder und Fassungen gilt wie in
  Stufe 1; der Skill-Entwurf bleibt.
- Ändert sich das Format einer Auswahl (Reel ↔ Erklärvideo), ohne dass sie neu gewählt wird, beginnt die Übernahme sie
  neu wie eine geänderte Auswahl: das alte Material geht, Zähler und Katalog-Eintrag beginnen von vorn. Bekannte
  Grenze: Das gilt auch für einen schon abgeschlossenen Eintrag. Die Stand-Notiz kann danach noch den Skill-Entwurf
  nennen, bis der neue Durchgang durch ist.

Ein dauerhaft wartendes Erklärvideo hält die Reihe auf. Jeder Durchgang bearbeitet nur die älteste offene Auswahl.
Wartet sie dauerhaft, kommt keine spätere Auswahl an die Reihe, bis sie nach 28 Tagen von selbst endet oder der
Betreiber sie zurücknimmt. Das geschieht etwa bei einem kaputten Katalog-Eintrag, einer dauerhaft nicht lesbaren
Ablage oder einem Schreibfehler, der nicht vergeht. Dabei wird kein Versuch verbraucht. Sie endet mit dem Satz
„Nach 28 Tagen ohne Abschluss aufgeräumt.“ In `Uebernahme-Stand.md` sieht man das so: Die älteste Zeile steht über
mehrere Durchgänge unverändert auf „wartet.“ mit einem dieser Sätze:

- „Der Eintrag des Vorbilds im Katalog ist gerade nicht lesbar; die Übernahme wartet.“
- „Der geprüfte Skill-Entwurf ließ sich gerade nicht ablegen; der nächste Durchgang legt dieselbe Antwort ab.“
- „Die Ablage der Regie, ihr Ordner der Skills oder ihr Freigabe-Register ist gerade nicht lesbar; die Übernahme
  wartet.“

Alle späteren Zeilen stehen auf „wartet. In der Reihe.“ Abhilfe: die Ursache beheben (Katalog-Eintrag oder Rechte der
Ablage) oder die Auswahl zurücknehmen.

## Rückweg

1. Im Betriebs-Checkout den notierten Commit von vor Schritt 2 wiederherstellen, dann nur den Arbeiter neu starten.
   Erklärvideo-Auswahlen bleiben danach wieder mit dem Satz der Stufe 1 liegen; Felder `skill` im Zustand stören
   den alten Stand nicht.
2. Wer nur anhalten will: `VORBILD_UEBERNAHME = 'aus'` im Eintrag des Arbeiters, dann nur diesen neu starten (wie in
   Stufe 1).
3. Abgelegte Skill-Entwürfe, Katalog-Einträge und Fassungen bleiben liegen. Löschen nur auf Wort des Betreibers.

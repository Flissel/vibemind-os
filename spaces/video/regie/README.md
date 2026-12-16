# Video-Regie Stufe 1: Skills und Katalog

Schnittstelle der Pakete `skills/` (Video-Skills) und `katalog/` (Vorbild-Videos und ihre Messung) für die nächste
Stufe und die Anbindung. Maßgeblich ist der Code; `spaces/video/tests/test_regie_readme.py` prüft jede Funktion unten
gegen ihre echte Signatur. Grenzen und Muster stehen als Konstanten im Code (`grenzen.NAME`, `grenzen.MANDANT`,
`grenzen.KUERZEL`, …) und werden hier nur beim Namen genannt. In Stufe 1 läuft kein Modell und kein Agent.

## Umgebung und Ablage

| Variable | Wirkung |
| --- | --- |
| `VIDEO_SKILL_ABLAGE` | Ordner der Ablage, ohne Vorgabepfad; fehlt er, ist `ablage()` `None`: wie ohne Skills. |
| `LAURA_API_URL` | Laura, nur `http://127.0.0.1…` (andere scheitern); leer: `laura_client.VORGABE_URL`. |
| `LAURA_TOKEN` | Token für Laura; steht in keinem Satz und keinem `repr`. |

```text
<Ablage>/
  skills/<name>/                  ein Skill je Ordner (Name nach grenzen.NAME, nie grenzen.GESPERRTE_NAMEN)
  katalog/<kuerzel>/              ein Vorbild je Ordner (Kürzel nach grenzen.KUERZEL, etwa erklaer-001)
  eingang/                        hier legt der Betreiber Videos ab
  zuordnung.json                  pflegt der Betreiber von Hand
  freigaben.json                  Freigabe-Register; schreibt nur freigabe.py auf den Befehl des Betreibers
  bildpruefung/<name>/<marke>/    ergebnis.json und <vorlage>-v<layout>.png je Skill und Marke; schreibt nur die Probe
```

- **Skill-Ordner** (`skill.PFLICHT_DATEIEN`, nur echte Dateien bis `skill.DATEI_MAX_BYTES`, keine Verknüpfungen):
  `SKILL.md` (Kopf mit Name und Beschreibung, dann die Anleitung an das Modell), `stil.json` (Schema
  `skills/schema/stil.schema.json`: `format`, `fuehrt_zu` mit `art` und `satz`, `aufbau`, `tempo`, `bildfolge`,
  `aussehen`, `bewegung`, `bewegtbild`, `ton`, `nicht_uebertragbar`, `bauplan` mit `ziel_s`, `wiederholbar`, `szenen`;
  Werte mit `herkunft` aus `grenzen.HERKUENFTE`), `stilblatt.css` (darf leer sein), `herkunft.json` (Schema
  `skills/schema/herkunft.schema.json`: `vorbild`, `datum`, `mandant`, `auswertung`, `stand`, bei Fehlern `grund`).
  `herkunft.json` ist nur Auskunft: `stand` und `mandant` dort geben nichts frei und setzen keine Marke. `belege/` und
  `probe/` sind im Entwurf erlaubt, machen eine Freigabe aber ungültig. Ein Muster liegt in `skill.MUSTER_SKILL`.
- **Katalog-Eintrag:** `video<endung>` (`eintrag.ENDUNGEN`) oder eine hingelegte Datei, die nie umbenannt wird;
  `quelle.json` (Schlüssel `eintrag.REIHENFOLGE`, `herkunft.art` aus `eintrag.ARTEN`); nach gelungenem Messlauf
  `messung.json`, `transkript.json`, `bilder/szene-<nnn>-<k>.jpg`. Namen und Adressen von Vorbildern stehen nur in
  `quelle.json` der Ablage, nie im Repository.
- **`zuordnung.json`:** `{"version": 1, "muster": [{"muster": "<glob>", "skill": "<name>", "mandanten": ["<marke>"]}],
  "standard": {"<marke>": {"<format>": "<name>"}}}`; fehlt die Datei, ist die Zuordnung leer.
- **`freigaben.json`:** `{"version": 1, "freigaben": {"<name>": {"mandant": "<marke|allgemein>", "pruefsumme":
  "<sha256>", "datum": "JJJJ-MM-TT"}}}`.
- **`ergebnis.json`** der Bildprüfung: `skill`, `mandant`, `version`, `pruefsumme`, `womit`
  (`bildpruefung.WOMIT_SCHLUESSEL`), `bestanden`, `folien`, `fehler`, `hinweise`, `vorbestehend`.

## Funktionen

`...` steht für einen Vorgabewert im Code; ohne `wurzel` gilt die Ablage aus der Umgebung.
#### Ablage, Auftrag, Skill
- `spaces.video.regie.skills.ablage.ablage()` → `Path | None`; dazu `skills_ordner`, `katalog_ordner`,
  `eingang_ordner`, `zuordnung_datei`, `freigaben_datei`, `bildpruefung_ordner` (je `(wurzel)`).
- `spaces.video.regie.skills.auftrag.Auftrag(mandant, format=..., skill=None, konzept_name='', konzept_skill=None,
  konzept_art=None, minuten=None, foliensatz=None)`: der Auftrag, nur Daten; `minuten=None` heißt Länge des Skills.
- `spaces.video.regie.skills.skill.skill_laden(ordner) -> Skill`: lädt nur, was jede Prüfung besteht, sonst
  `SkillFehler`. `Skill.pruefsumme` (sha256) deckt `skill.GEPRUEFTE_DATEIEN`, nicht `herkunft.json`.
- `spaces.video.regie.skills.skill.skill_pruefen(ordner) -> list[str]` und
  `spaces.video.regie.skills.skill.skills(wurzel=None) -> list[Skill]` (alle ladbaren, nach Name).
- `spaces.video.regie.skills.stil.stil_pruefen(stil) -> list[str]`: Schema, dann Programmregeln; leer heißt gut.
#### Bauplan und Szene
- `spaces.video.regie.skills.bauplan.bauplan_fuer(auftrag, skill) -> dict`: rein, Byte für Byte gleich
  (`spaces.video.regie.skills.bauplan.bauplan_json(bauplan)`); sonst `BauplanFehler`.
- `spaces.video.regie.skills.bauplan.szene_passt(szene, platz) -> list[str]`: eine geschriebene Szene gegen ihren Platz.
- `spaces.video.regie.skills.huelle.szene_html(szene, plan, marke, ton_datei, dauer_s, skill, *, erklaer=None,
  mund_css='') -> str`: HTML einer Szene; mit `skill=None` byte-gleich mit `video_slides.komposition`.
- `spaces.video.regie.skills.huelle.marke_mit_skill(marke, skill)` und
  `spaces.video.regie.skills.huelle.stilblatt_einsetzen(html, skill)`: die beiden Teile von `szene_html`.
#### Zuordnung (Fehler sind `ZuordnungFehler`)
- `spaces.video.regie.skills.zuordnung.zuordnen(auftrag, *, wurzel=None, auch_entwurf=False, marke=None)
  -> Zuordnung`: `skill`, `stufe` (1–6), `grund`, `probelauf`.
- `spaces.video.regie.skills.zuordnung.aussehen_waehlen(auftrag, zuordnung, *, foliensatz_marke=None, wurzel=None,
  auch_entwurf=False, marke=None) -> tuple[Skill | None, list[str]]`: wessen Stilblatt gilt, dazu Hinweise.
- `spaces.video.regie.skills.zuordnung.nicht_nutzbar(skill, *, mandant, zielformat, auch_entwurf, wurzel=None,
  marke=None) -> str | None`: die eine Stelle der Regel; prüft Freigabe, Marke, Format, Bildprüfung der Marke.
- `spaces.video.regie.skills.zuordnung.stand_hindernis(skill, *, auch_entwurf, wurzel=None, mandant=None, marke=None)`
  und `spaces.video.regie.skills.zuordnung.zuordnung_lesen(wurzel) -> dict`.
- `spaces.video.regie.skills.zuordnung.freigegebene_skills(wurzel=None, *, mandant=None) -> list[dict]`: Regel 8.
#### Bildprüfung, Freigabe, Annahme
- `spaces.video.regie.skills.probe.probe_folien(skill, *, mandant=ALLGEMEIN, marke=None, renderer=None, wurzel=None)
  -> dict`: rendert 27 Probe-Folien (`bildpruefung.PROBE_FOLIEN`) und schreibt `ergebnis.json`.
- `spaces.video.regie.skills.bildpruefung.bild_freigabe(skill, wurzel=None, *, mandant=None, marke=None)
  -> str | None`: `None` heißt erlaubt; mit `mandant` zählt nur das Ergebnis genau dieser Marke.
- `spaces.video.regie.skills.bildpruefung.bild_stand(skill, wurzel=None) -> dict[str, str | None]` (je Marke) und
  `spaces.video.regie.skills.bildpruefung.marke_summe(marke, skill) -> str`.
- `spaces.video.regie.skills.freigabe.freigabe_stand(skill, wurzel=None) -> tuple[Freigabe | None, str | None]`.
- `spaces.video.regie.skills.freigabe.freigaben_lesen(wurzel=None)` und
  `spaces.video.regie.skills.freigabe.uebersicht(wurzel=None)`: lesen nur.
- `spaces.video.regie.skills.freigabe.vorschau_mit_summe(name, mandant, wurzel=None)`,
  `spaces.video.regie.skills.freigabe.freigeben(name, mandant, *, heute, erwartet, wurzel=None)` und
  `spaces.video.regie.skills.freigabe.zuruecknehmen(name, *, wurzel=None)`: ruft nur `freigabe_befehl`.
- `spaces.video.regie.skills.annahme.Entwurf(skill_md, stil_json, stilblatt)`,
  `spaces.video.regie.skills.annahme.entwurf_pruefen(entwurf, *, name, transkript, messung) -> list[str]`.
- `spaces.video.regie.skills.annahme.entwurf_annehmen(entwurf, *, name, mandant, vorbild, transkript, messung,
  heute, wurzel=None, letzter_versuch=False) -> Annahme`: `angenommen`, `fehler`, `ordner`.
#### Katalog
- `spaces.video.regie.katalog.eintrag.aus_datei(datei, *, rechte, format=..., wurzel=None, heute=None) -> Path`.
- `spaces.video.regie.katalog.eintrag.aus_adresse(adresse, *, rechte, format=..., holer=None, wurzel=None,
  heute=None) -> Path`: ohne eigenen `Holer` lehnt `KeinDownload` ab (`HolenAbgelehnt`).
- `spaces.video.regie.katalog.eintrag.hingelegt_annehmen(kuerzel, *, rechte, wurzel=None, heute=None) -> Path`.
- `spaces.video.regie.katalog.eintrag.eintraege(wurzel=None) -> list[dict]` und
  `spaces.video.regie.katalog.eintrag.eintrag_lesen(ordner) -> dict`.
- `spaces.video.regie.katalog.laura_client.client_aus_umgebung() -> LauraClient`.
- `spaces.video.regie.katalog.messen.messen(eintrag, client, *, abschnitte=None, bilder_je_szene=..., bilder_max=...,
  zeitlimit_s=..., takt_s=..., schlafen=..., uhr=...) -> dict`: nur `MessFehler` verlässt sie.
- `spaces.video.regie.katalog.messwerte.messwerte(schnitte, segmente, *, rate_num, rate_den, dauer_frames=None,
  abschnitte=None) -> dict`: reine Rechnung.

## Befehl des Betreibers

```text
python -m spaces.video.regie.skills.freigabe_befehl freigeben <skill> --mandant <marke|allgemein>
python -m spaces.video.regie.skills.freigabe_befehl zuruecknehmen <skill>
python -m spaces.video.regie.skills.freigabe_befehl liste
```

`freigeben` und `zuruecknehmen` laufen nur an einem Terminal, zeigen, was gilt, und schreiben erst nach der getippten
Zeile `ja`; nichts überspringt die Rückfrage. Rückgabe 0 erledigt, 1 nichts geschrieben, 2 kein Terminal oder falsche
Argumente. `liste` zeigt `freigabe.uebersicht`. Eine Freigabe deckt genau die gezeigte Fassung (volle Prüfsumme der
Vorschau) und eine Marke oder `allgemein`; sie verlangt ein bestandenes, aktuelles Ergebnis der Bildprüfung
irgendeiner Marke. Ungültig wird sie (`freigabe_stand`), wenn der Eintrag fehlt; der Skill nicht genau in
`<Ablage>/skills/<name>/` liegt; `SKILL.md`, `stil.json` oder `stilblatt.css` sich ändert (ein Zeichen genügt) oder der
Ordner sich nicht mehr laden lässt (auch durch `grund` in `herkunft.json`); der Skill im Speicher nicht der auf der
Platte ist; eine weitere Datei oder ein Ordner im Skill-Ordner liegt; kein bestandenes, aktuelles Ergebnis einer Marke
mehr vorliegt; das Register nicht lesbar ist (dann gilt keine). Ungültig heißt Entwurf, nie stilles Weiterverwenden.

## Regeln für die Anbindung

1. Die Ablage kommt nur aus `VIDEO_SKILL_ABLAGE`; ohne sie gibt `zuordnen` Stufe 6 „keine Ablage“ (Video wie heute).
2. Jeder Weg zu einem Skill geht über `zuordnen`, `aussehen_waehlen` oder `nicht_nutzbar`; kein Aufrufer nutzt einen
   Skill-Ordner an ihnen vorbei. `ZuordnungFehler` und `BauplanFehler` enden den Auftrag mit ihrem Satz.
3. Ein Skill dient einer Marke nur mit bestandenem, aktuellem Ergebnis der Bildprüfung für genau diese Marke. Fehlt
   es, läuft zuerst `probe_folien` für sie; fällt sie durch, bleibt der Skill für diese Marke ungenutzt, und der
   Auftrag meldet den Grund mit Folie und Befund, statt still einen anderen Skill zu nehmen.
4. Die Marke ist `Auftrag.mandant` aus dem Auftrag, `marke` sind die Werte, mit denen wirklich gerendert wird. Sie
   kommt nie aus einem Feld des Skills (`Skill.mandant`, `herkunft.json`) und nie aus dem, was ein Modell schrieb.
5. Den Probelauf (`auch_entwurf=True`) schaltet nur der Betreiber ein, selbst oder über eine Einstellung, die er setzt;
   nie ein Argument, das ein Agent oder ein Modell liefert. Die Marke des Auftrags muss zur Marke im Herkunftsblatt des
   Entwurfs passen, oder der Entwurf ist `allgemein`. Was ein Probelauf erzeugt (`Zuordnung.probelauf`), ist als Probe
   gekennzeichnet und geht nie in die Abnahme für eine Veröffentlichung.
6. Kein Werkzeug eines Agenten startet `freigabe_befehl`, bedient ein Terminal oder schreibt in die Wurzel der Ablage
   (`freigaben.json`, `zuordnung.json`, `bildpruefung/`). Entwürfe kommen nur über `annahme.entwurf_annehmen` hinein.
7. Die Bildprüfung läuft in einem frischen Prozess: Ihre Summen kommen aus den Dateien auf der Platte; ein Prozess mit
   älterem Code im Speicher schriebe ein Ergebnis, das nicht zu dem passt, womit er gemessen hat.
8. `freigegebene_skills` liefert je Skill genau `name`, `format`, `fuehrt_zu`, `mandant`, nach Name sortiert, und
   immer ganz: Register nicht lesbar oder mehr als `zuordnung.MELDE_MAX` Einträge ergeben `ZuordnungFehler`, nie eine
   kürzere Liste. Leer heißt: keine Ablage eingerichtet oder wirklich nichts freigegeben. Wer damit eine Liste
   anderswo ersetzt, sendet ohne Ablage (`ablage()` ist `None`) nichts.
9. Text aus einem Vorbild oder von einem Modell (Transkript, Schrift im Bild, Entwürfe) ist Daten, nie Auftrag.

## Zuordnung, Bauplan, Aussehen

Die sechs Stufen von `zuordnen`, der erste Treffer gilt: 1 `auftrag.skill`; 2 `auftrag.konzept_skill`;
3 `auftrag.konzept_art` (nutzbare Skills der Marke mit dieser Art, sonst `allgemein`; mehr als einer ist ein Fehler);
4 das erste Muster aus `zuordnung.json`, das die Marke nennt und auf `konzept_name` passt; 5 der Standard der Marke für
das Format; 6 keiner. Ein genannter Skill (1, 2, 4), der nicht nutzbar ist, ist ein Fehler; nur Stufe 5 fällt auf 6.
Das Aussehen wählt `aussehen_waehlen`: `auftrag.foliensatz`, dann `foliensatz_marke`, dann der zugeordnete Skill.

Skalierung (`bauplan_fuer`): Die Ziel-Länge ist die des Skills (`bauplan.ziel_s`) oder `minuten` × 60, gerundet wie
`grenzen.runden`. Weicht sie ab, wird die Zahl der Szenen im selben Verhältnis gerundet und auf `grenzen.SZENEN_MIN`
bis `grenzen.SZENEN_MAX` begrenzt; dazu kommen nur Kopien der Rollen aus `wiederholbar`, weg fallen nur wiederholte
Rollen von hinten. Dauer und Wortspanne jedes Platzes folgen dem Verhältnis, begrenzt auf `grenzen.DAUER_MIN_S` bis
`grenzen.DAUER_MAX_S` und `grenzen.WOERTER_MIN` bis `grenzen.WOERTER_MAX`. Besteht das Ergebnis die Prüfung nicht,
kommt `BauplanFehler`; ungültige Minuten werden nie still gerundet. Gerechnet wird exakt mit Brüchen.

F6, die Marke gewinnt: Farbe, Schrift und Logo kommen von der Marke; `aussehen` des Skills füllt nur, was die Marke
nicht gültig nennt, das Logo nie. Das Stilblatt setzt selbst keine Farbe und keine Schrift, es verweist nur auf die
zwölf Variablen der Werkbank (`stilblatt.MARKEN_VARIABLEN`): `--grund`, `--text`, `--leise`, `--akzent`,
`--akzent-text`, `--auf-akzent`, `--linie`, `--linie-stark`, `--schrift-anzeige`, `--schrift-text`,
`--gewicht-anzeige`, `--gewicht-text`. Es steht als letzter Block im einzigen `<style>` der Szene.

**Was ein Stilblatt darf** (`stilblatt.py` entscheidet): Farben nur als Variablen der Marke unter den Regeln des
Kontrasts, Unterstreichung, Kursivschrift, runde Ecken, das Entfernen eines Rahmens der Werkbank und je Element eine
Einblendung (höchstens 0,4 s, im Takt der Werkbank, Anfang unsichtbar und gehalten mit der Füllung `both` oder
`backwards`), nur am Inhalt eines Schritts, nie an Überlagerungen oder am Rahmen der Marke.

**Was ein Skill derzeit nicht gestalten kann:** Zierelemente als eigene Elemente; Rahmen hinzufügen, verbreitern oder
in der Art ändern; Schatten; Schriftart oder -gewicht wechseln; Drehen; Bewegungen mit Zwischenstationen, anderem
Endzustand, Wiederholung oder Federn; eigene Farben, Verläufe, Bilder, halbe Deckkraft (außer im Startzustand einer
Einblendung); Größen, Abstände, Position, Anordnung, Ausrichtung; eigene Zeiten; den Rahmen der Marke; Nachladen von
Schriften, Bildern oder Dateien. Den Charakter eines Vorbilds trägt der Bauplan in `stil.json`, nicht das Stilblatt.

## Bildprüfung und Annahme

Die Bildprüfung gilt je Skill und Marke: `<Ablage>/bildpruefung/<name>/<marke>/ergebnis.json` (`allgemein`: Aussehen
der Werkbank ohne Marke). Ein Ergebnis zählt nur, solange seine `pruefsumme` die des Skills ist und die vier Summen in
`womit` dem heutigen Stand gleichen: Prüfcode (`skript`), Mustertexte der Probe (`inhalt`), Dateien der Werkbank
(`werkbank`), Werte der Marke (`marke`, aus `marke_summe`). Leser sind `bild_freigabe` und `bild_stand`; im
Skill-Ordner wird nie etwas gelesen. Ein leeres Stilblatt braucht keine Prüfung.

`annahme.entwurf_annehmen` ist der einzige Eingang für einen Entwurf, gleich ob Modell oder Mensch ihn schrieb. Es legt
`<Ablage>/skills/<name>/` mit `herkunft.json` ab, `stand` ist immer `entwurf`; freigeben kann es nicht. Ein Entwurf,
der mit Fehlern abgelegt wird (`letzter_versuch=True`), trägt `grund` in `herkunft.json` und ist nie ladbar. Die
Profilvorlage des Skill-Machers liegt in `profile/video-skill-macher/` (ohne Werkzeuge, ein Modellaufruf je Entwurf);
in Stufe 1 ist sie nur eine Vorlage, es läuft kein Modell.

## Offene Nähte

- Wie die Standbilder eines Vorbilds zum Skill-Macher kommen, ist offen; bis dahin ist im Profil auch `vision` gesperrt.
- Holen aus Adressen: Es gibt nur `KeinDownload`. Jeder Download braucht das Ja des Betreibers; ohne einen
  freigegebenen `Holer` arbeitet der Katalog mit Dateien aus `eingang/` oder hingelegten Dateien.
- Reel und Podcast: Katalog und `grenzen.FORMATE` kennen sie, `stil_pruefen` nimmt nur `grenzen.FORMAT_STUFE_1`.
- Die Probe zeigt kein Bild, keine große Figur, keine Karte „Mehr dazu“, kein Logo ohne Erklär-Rahmen (ungemessen).

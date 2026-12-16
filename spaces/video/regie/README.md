# Video-Regie Stufe 1: Skills und Katalog

Schnittstelle der Pakete `skills/` (Video-Skills) und `katalog/` (Vorbild-Videos und ihre Messung) für die nächste
Stufe und die Anbindung. Maßgeblich ist der Code; `spaces/video/tests/test_regie_readme.py` prüft jede Nennung eines
Moduls, einer Klasse, eines Felds oder einer Funktion (mit Parametern, Vorgaben und Rückgabetyp) gegen ihn. Grenzen
und Muster stehen als Konstanten im Code (`grenzen.NAME`, `grenzen.MANDANT`, `grenzen.KUERZEL`, …) und werden hier nur
beim Namen genannt. In Stufe 1 läuft kein Modell.

## Umgebung und Ablage

| Variable | Wirkung |
| --- | --- |
| `VIDEO_SKILL_ABLAGE` | Ablage, kein Vorgabepfad. Fehlt, leer, kein Ordner: `ablage.ablage()` gibt `None`. |
| `LAURA_API_URL` | Laura, nur `http://127.0.0.1…` (andere scheitern); leer: `laura_client.VORGABE_URL`. |
| `LAURA_TOKEN` | Token, fehlt er: leer; nie in Satz oder `repr`. Beide liest `laura_client.client_aus_umgebung`. |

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
  `SKILL.md` (Kopf mit `name`, gleich dem Ordnernamen, und `description`; dann die Anleitung an das Modell),
  `stil.json` (Schema `skills/schema/stil.schema.json`: `version` 1, `format`, `fuehrt_zu` mit `art` und `satz`,
  `aufbau`, `tempo`, `bildfolge`, `aussehen`, `bewegung`, `bewegtbild`, `ton`, `nicht_uebertragbar`, `bauplan` mit
  `ziel_s`, `wiederholbar`, `szenen`; Werte mit `herkunft` aus `grenzen.HERKUENFTE`), `stilblatt.css` (darf leer
  sein), `herkunft.json` (Schema `skills/schema/herkunft.schema.json`: `vorbild`, `datum`, `mandant`, `auswertung`,
  `stand`, bei Fehlern `grund`). `herkunft.json` ist nur Auskunft: `stand` und `mandant` dort geben nichts frei und
  setzen keine Marke. `belege/` und `probe/` sind nur im Entwurf erlaubt; sie machen eine Freigabe ungültig. Ein
  Muster liegt in `skill.MUSTER_SKILL`.
- **Katalog-Eintrag:** `video<endung>` (`eintrag.ENDUNGEN`) oder eine hingelegte Datei, die nie umbenannt wird;
  `quelle.json` (Schlüssel `eintrag.REIHENFOLGE`; `art` der `herkunft` aus `eintrag.ARTEN`); nach gelungenem
  Messlauf `messung.json`, `transkript.json`, `bilder/szene-<nnn>-<k>.jpg`. Namen und Adressen von Vorbildern stehen
  nur in `quelle.json` der Ablage, nie im Repository.
- **`zuordnung.json`:** `{"version": 1, "muster": [{"muster": "<glob>", "skill": "<name>", "mandanten": ["<marke>"]}],
  "standard": {"<marke>": {"<format>": "<name>"}}}`. Nur eine fehlende Datei heißt leere Zuordnung. Alles andere,
  das nicht genau diese Form hat (unbekannter Schlüssel, `version` nicht 1, kaputtes JSON, eine Marke gegen
  `grenzen.MANDANT`, ein falscher Wert), ist ein `ZuordnungFehler` und beendet den Auftrag, nie „wie leer“. `zuordnen`
  liest die Datei erst in Stufe 4, also nur, wenn Stufe 1 bis 3 nichts fanden; die Vorschau der Freigabe zeigt sie an.
- **`freigaben.json`:** `{"version": 1, "freigaben": {"<name>": {"mandant": "<marke|allgemein>", "pruefsumme":
  "<sha256>", "datum": "JJJJ-MM-TT"}}}`; gelesen als `Freigabe.skill`, `Freigabe.mandant`, `Freigabe.pruefsumme`,
  `Freigabe.datum`.
- **`ergebnis.json`** der Bildprüfung: `skill`, `mandant`, `version`, `pruefsumme`, `womit`
  (`bildpruefung.WOMIT_SCHLUESSEL`), `bestanden`, `folien`, `fehler`, `hinweise`, `vorbestehend`.

## Funktionen

`...` steht für einen Vorgabewert im Code. Die Anbindung übergibt nie `wurzel` (Regel 1); der Parameter ist für Tests.
#### Ablage, Auftrag, Skill
- `spaces.video.regie.skills.ablage.ablage() -> Path | None`; dazu `skills_ordner`, `katalog_ordner`,
  `eingang_ordner`, `zuordnung_datei`, `freigaben_datei`, `bildpruefung_ordner` (je `(wurzel)`).
- `spaces.video.regie.skills.auftrag.Auftrag(mandant, format='erklaervideo', skill=None, konzept_name='',
  konzept_skill=None, konzept_art=None, minuten=None, foliensatz=None)`: nur Daten; ohne `minuten` die Skill-Länge.
- `spaces.video.regie.skills.skill.skill_laden(ordner) -> Skill`: lädt nur, was jede Prüfung besteht, sonst
  `SkillFehler`. `Skill.pruefsumme` (sha256) deckt `skill.GEPRUEFTE_DATEIEN`, nicht `herkunft.json`;
  `Skill.herkunft_mandant` ist nur Auskunft aus `herkunft.json`.
- `spaces.video.regie.skills.skill.skill_pruefen(ordner) -> list[str]` und
  `spaces.video.regie.skills.skill.skills(wurzel=None) -> list[Skill]` (alle ladbaren, nach Name).
- `spaces.video.regie.skills.stil.stil_pruefen(stil) -> list[str]`: Schema, dann Programmregeln; leer heißt gut.
#### Bauplan und Szene
- `spaces.video.regie.skills.bauplan.bauplan_fuer(auftrag, skill) -> dict`: rein, Byte für Byte gleich
  (`spaces.video.regie.skills.bauplan.bauplan_json(bauplan) -> str`); sonst `BauplanFehler`.
- `spaces.video.regie.skills.bauplan.szene_passt(szene, platz) -> list[str]`: eine geschriebene Szene gegen ihren Platz.
- `spaces.video.regie.skills.huelle.szene_html(szene, plan, marke, ton_datei, dauer_s, skill, *, erklaer=None,
  mund_css='') -> str`: HTML einer Szene; mit `skill=None` byte-gleich mit `video_slides.komposition`. Prüft das
  Stilblatt erneut, auch auf Kontrast mit den Farben, die in der Szene wirklich gelten (`SkillFehler`); ein HTML ohne
  genau ein `</style>` oder ohne lesbare `:root`-Zeile ist ein `ValueError`.
- `spaces.video.regie.skills.huelle.marke_mit_skill(marke, skill) -> dict` und
  `spaces.video.regie.skills.huelle.stilblatt_einsetzen(html, skill) -> str`: die beiden Teile von `szene_html`.
#### Zuordnung
- `spaces.video.regie.skills.zuordnung.zuordnen(auftrag, *, wurzel=None, auch_entwurf=False, marke=None)
  -> Zuordnung`: Felder `Zuordnung.skill`, `Zuordnung.stufe` (1–6), `Zuordnung.grund`, `Zuordnung.probelauf`.
- `spaces.video.regie.skills.zuordnung.aussehen_waehlen(auftrag, zuordnung, *, foliensatz_marke=None, wurzel=None,
  auch_entwurf=False, marke=None) -> Aussehen`: Felder `Aussehen.skill`, `Aussehen.hinweise`, `Aussehen.probelauf`;
  nicht auspackbar.
- `spaces.video.regie.skills.zuordnung.ist_probe(zuordnung, aussehen) -> bool`: DAS Kennzeichen für Probe (Regel 5).
- `spaces.video.regie.skills.zuordnung.nicht_nutzbar(skill, *, mandant, zielformat, auch_entwurf, wurzel=None,
  marke=None) -> str | None`: die eine Stelle der Regel; prüft Freigabe, Marke, Format, Bildprüfung der Marke.
- `spaces.video.regie.skills.zuordnung.stand_hindernis(skill, *, auch_entwurf, wurzel=None, mandant=None, marke=None)
  -> str | None` und `spaces.video.regie.skills.zuordnung.zuordnung_lesen(wurzel) -> dict`.
- `spaces.video.regie.skills.zuordnung.freigegebene_skills(wurzel=None, *, mandant=None) -> list[dict]`: Regel 8.
#### Bildprüfung, Freigabe, Annahme
- `spaces.video.regie.skills.probe.probe_folien(skill, *, mandant='allgemein', marke=None, renderer=None,
  wurzel=None) -> dict`: Bildprüfung für eine Marke; siehe „Wer die Marke prüft“.
- `spaces.video.regie.skills.bildpruefung.bild_freigabe(skill, wurzel=None, *, mandant=None, marke=None)
  -> str | None`: die Sperre; `None` heißt erlaubt.
- `spaces.video.regie.skills.bildpruefung.bild_stand(skill, wurzel=None) -> dict[str, str | None]`: nur Anzeige.
- `spaces.video.regie.skills.bildpruefung.marke_summe(marke, skill) -> str`: Summe der Werte, mit denen gerendert wird.
- `spaces.video.regie.skills.freigabe.freigabe_stand(skill, wurzel=None) -> tuple[Freigabe | None, str | None]`.
- `spaces.video.regie.skills.freigabe.freigaben_lesen(wurzel=None) -> dict[str, Freigabe]` und
  `spaces.video.regie.skills.freigabe.uebersicht(wurzel=None) -> list[dict]`: lesen nur.
- `spaces.video.regie.skills.freigabe.vorschau_mit_summe(name, mandant, wurzel=None) -> Vorschau`,
  `spaces.video.regie.skills.freigabe.freigeben(name, mandant, *, heute, erwartet, wurzel=None) -> Freigabe` und
  `spaces.video.regie.skills.freigabe.zuruecknehmen(name, *, wurzel=None) -> bool`: ruft nur `freigabe_befehl`.
- `spaces.video.regie.skills.annahme.Entwurf(skill_md, stil_json, stilblatt)`,
  `spaces.video.regie.skills.annahme.entwurf_aus_ordner(ordner) -> Entwurf` (fehlende Datei: leerer Text) und
  `spaces.video.regie.skills.annahme.entwurf_pruefen(entwurf, *, name, transkript, messung) -> list[str]`.
- `spaces.video.regie.skills.annahme.entwurf_annehmen(entwurf, *, name, mandant, vorbild, transkript, messung,
  heute, wurzel=None, letzter_versuch=False) -> Annahme`: Felder `Annahme.angenommen`, `Annahme.fehler`,
  `Annahme.ordner`; siehe „Annahme“.
#### Katalog
- `spaces.video.regie.katalog.eintrag.aus_datei(datei, *, rechte, format='erklaervideo', wurzel=None, heute=None)
  -> Path`.
- `spaces.video.regie.katalog.eintrag.aus_adresse(adresse, *, rechte, format='erklaervideo', holer=None, wurzel=None,
  heute=None) -> Path`: ohne `holer` lehnt `KeinDownload` ab (`HolenAbgelehnt`); einen gegebenen nimmt sie an.
- `spaces.video.regie.katalog.eintrag.hingelegt_annehmen(kuerzel, *, rechte, wurzel=None, heute=None) -> Path`.
- `spaces.video.regie.katalog.eintrag.eintraege(wurzel=None) -> list[dict]` und
  `spaces.video.regie.katalog.eintrag.eintrag_lesen(ordner) -> dict`.
- `spaces.video.regie.katalog.laura_client.client_aus_umgebung() -> LauraClient`.
- `spaces.video.regie.katalog.messen.messen(eintrag, client, *, abschnitte=None, bilder_je_szene=..., bilder_max=...,
  zeitlimit_s=..., takt_s=..., schlafen=..., uhr=...) -> dict`.
- `spaces.video.regie.katalog.messwerte.messwerte(schnitte, segmente, *, rate_num, rate_den, dauer_frames=None,
  abschnitte=None) -> dict`: reine Rechnung.
#### Ausnahmen (jede Nachricht ist ein Satz)
`SkillFehler` und `FreigabeFehler` tragen alle Sätze in `.fehler` (Liste); `ZuordnungFehler`, `BauplanFehler`,
`KatalogFehler` (darunter `HolenAbgelehnt`), `MessFehler` und `LauraFehler` tragen ihren Satz als Nachricht. Nur
`MessFehler` verlässt `messen.messen`. `ValueError` aus `szene_html` heißt: das HTML der Werkbank hat nicht die Form.

## Befehl des Betreibers

```text
python -m spaces.video.regie.skills.freigabe_befehl freigeben <skill> --mandant <marke|allgemein>
python -m spaces.video.regie.skills.freigabe_befehl zuruecknehmen <skill>
python -m spaces.video.regie.skills.freigabe_befehl liste
```

`freigeben` und `zuruecknehmen` laufen nur, wenn Ein- und Ausgabe ein Terminal sind, zeigen, was gilt, und schreiben
erst nach der getippten Zeile `ja`; nichts überspringt die Rückfrage. Rückgabe 0 erledigt, 1 nichts geschrieben, 2 kein
Terminal oder falsche Argumente. `liste` zeigt `freigabe.uebersicht`. Eine Freigabe deckt genau die gezeigte Fassung
(volle Prüfsumme der Vorschau) und eine Marke oder `allgemein`. Ungültig wird sie (`freigabe.freigabe_stand`), wenn
der Eintrag fehlt; der Skill nicht genau in `<Ablage>/skills/<name>/` liegt; `SKILL.md`, `stil.json` oder
`stilblatt.css` sich ändert (ein Zeichen genügt) oder der Ordner sich nicht mehr laden lässt (auch durch `grund` in
`herkunft.json`); der Skill im Speicher nicht der auf der Platte ist; eine weitere Datei oder ein Ordner im
Skill-Ordner liegt; ein Skill mit Stilblatt kein bestandenes, aktuelles Ergebnis irgendeiner Marke mehr hat; das
Register nicht lesbar ist (dann gilt keine). Ungültig heißt Entwurf, nie stilles Weiterverwenden.

## Wer die Marke prüft

- Ein Ergebnis in `<Ablage>/bildpruefung/<name>/<marke>/ergebnis.json` (`allgemein`: Aussehen der Werkbank ohne
  Marke) zählt nur, wenn `pruefsumme` die des Skills ist und `skript` (Prüfcode), `inhalt` (Mustertexte der Probe) und
  `werkbank` (Dateien der Werkbank) in `womit` dem heutigen Stand gleichen. Die vierte Summe, `marke`, vergleicht nur
  `bild_freigabe` mit `mandant`. Einen Skill mit leerem Stilblatt lässt `bild_freigabe` immer durch, ohne Ergebnis.
- **Freigabe** (`freigabe.freigabe_stand`, `freigabe.freigeben`): verlangt für einen Skill mit Stilblatt ein
  bestandenes, aktuelles Ergebnis IRGENDEINER Marke (`bild_freigabe` ohne `mandant`) und vergleicht keine Werte einer
  Marke.
- **Verwendung in einem Auftrag**: nur über `zuordnen`, `aussehen_waehlen` und `nicht_nutzbar`; sie fragen
  `bild_freigabe` mit `mandant` (der Marke des Auftrags) und `marke`. Es gilt nur das Ergebnis genau dieser Marke,
  gerendert mit genau diesen Werten (`marke_summe`); ein Ergebnis einer anderen Marke zählt nie.
- **`marke`** in `probe_folien`, `bild_freigabe`, `zuordnen`, `aussehen_waehlen`, `nicht_nutzbar`: `None` nur für
  `allgemein`, für jede andere Marke das dict der Werte, mit denen wirklich gerendert wird. Ohne dieses dict besteht
  für eine Marke kein Skill mit Stilblatt.
- **`probe_folien`** lehnt ab, ohne zu rendern und ohne zu schreiben (ein altes `ergebnis.json` bleibt und gilt nur für
  seine Summen), wenn Name oder Marke die Namensregel verfehlen, `marke` nicht zur Marke passt, keine Ablage da ist,
  HyperFrames fehlt, der Prüfstand nicht lesbar ist oder ein Ordner unter `bildpruefung/` eine Verknüpfung ist; dann
  gibt sie ein Ergebnis mit `bestanden` `False` und dem Satz in `fehler` zurück. Trifft eine Regel des Stilblatts keine
  Probe-Folie, rendert sie nichts, schreibt aber ein nicht bestandenes `ergebnis.json`. Sonst 27 Folien
  (`bildpruefung.PROBE_FOLIEN`), je mit Stilblatt und, ist es nicht leer, zum Vergleich ohne.
- **`bild_stand`** ist nur Anzeige für den Betreiber (ohne Werte der Marke) und nie eine Sperre.

## Regeln für die Anbindung

1. Die Ablage kommt nur aus `VIDEO_SKILL_ABLAGE`; die Anbindung übergibt nie `wurzel`. Ohne Ablage gibt `zuordnen`
   Stufe 6 „keine Ablage“, und das Video entsteht wie heute. [Stufe 1 erzwingt teilweise: kein Vorgabepfad; `wurzel`
   nimmt jede Funktion an]
2. Ein Skill darf nur über `zuordnen`, `aussehen_waehlen` oder `nicht_nutzbar` in einen Auftrag; `skill_laden`,
   `skills` und `szene_html` prüfen keine Freigabe. `ZuordnungFehler`, `BauplanFehler`, `SkillFehler` und `ValueError`
   aus `szene_html` beenden den Auftrag mit ihrem Satz. [muss die Anbindung einhalten]
3. Ein Skill dient einer Marke nur mit bestandenem, aktuellem Ergebnis der Bildprüfung für genau diese Marke und ihre
   heutigen Werte. Fehlt es, läuft zuerst `probe_folien` für sie; fällt sie durch, bleibt der Skill für diese Marke
   ungenutzt, und der Auftrag meldet den Grund mit Folie und Befund, statt still einen anderen Skill zu nehmen.
   [Stufe 1 erzwingt teilweise: die Sperre in `nicht_nutzbar`; Probe zuerst und Meldung muss die Anbindung einhalten]
4. Die Marke ist `Auftrag.mandant` aus dem Auftrag des Betreibers, `marke` sind die Werte, mit denen wirklich
   gerendert wird. Sie kommt nie aus einem Feld des Skills (`Skill.herkunft_mandant`, `herkunft.json`) und nie aus dem,
   was ein Modell schrieb. [muss die Anbindung einhalten]
5. Den Probelauf (`auch_entwurf=True`) darf nur der Betreiber einschalten, selbst oder über eine Einstellung, die er
   setzt; nie ein Argument, das ein Agent oder Modell liefert. Die Marke des Auftrags muss zur Marke im Herkunftsblatt
   des Entwurfs passen, oder der Entwurf ist `allgemein`. Ob ein Ergebnis Probe ist, sagt allein
   `ist_probe(zuordnung, aussehen)`: weder `Zuordnung.probelauf` noch `Aussehen.probelauf` allein genügt (ein Entwurf
   kann das Aussehen zu einem freigegebenen Skill geben), und ein Hinweistext ist nie das Kennzeichen. Probe wird als
   Probe gekennzeichnet und geht nie in die Abnahme für eine Veröffentlichung. [Stufe 1 erzwingt teilweise: die
   Markengrenze und `ist_probe`; wer einschaltet, Kennzeichnung und Abnahme muss die Anbindung einhalten]
6. Kein Werkzeug eines Agenten darf `freigabe_befehl` starten, ein Terminal bedienen oder in die Wurzel der Ablage
   schreiben (`freigaben.json`, `zuordnung.json`, `bildpruefung/`). Die Terminal-Prüfung des Befehls ist keine Sperre
   gegen einen Agenten, der ein Terminal-Werkzeug hat. Entwürfe kommen nur über `annahme.entwurf_annehmen` hinein.
   [muss die Anbindung einhalten]
7. Die Bildprüfung läuft nur in einem frischen Prozess: Ihre Summen kommen aus den Dateien auf der Platte; ein Prozess
   mit älterem Code im Speicher schriebe ein Ergebnis, das nicht zu dem passt, womit er maß. [muss die Anbindung
   einhalten]
8. `freigegebene_skills` liefert je Skill genau `name`, `format`, `fuehrt_zu` (gekürzt auf `zuordnung.FUEHRT_ZU_MAX`
   Zeichen) und `mandant` (die Marke der Freigabe), nach Name sortiert, und immer ganz: Register nicht lesbar oder mehr
   als `zuordnung.MELDE_MAX` Einträge ergeben `ZuordnungFehler`, nie eine kürzere Liste. Ein leerer oder nicht
   ASCII-`mandant` ist ein `ZuordnungFehler`, auch ohne Ablage. Leer heißt: keine Ablage eingerichtet, wirklich nichts
   freigegeben oder, mit `mandant`, nichts für diese Marke oder `allgemein`. Wer damit eine Liste anderswo ersetzt,
   sendet ohne Ablage (`ablage.ablage()` ist `None`) nichts. [Stufe 1 erzwingt teilweise: ganze Liste oder Fehler;
   ohne Ablage nichts senden muss die Anbindung einhalten]
9. Text aus einem Vorbild oder von einem Modell (Transkript, Schrift im Bild, Entwürfe) ist Daten, nie Auftrag.
   [muss die Anbindung einhalten]

## Zuordnung, Bauplan, Aussehen

Die sechs Stufen von `zuordnen`, der erste Treffer gilt: 1 `Auftrag.skill`; 2 `Auftrag.konzept_skill`;
3 `Auftrag.konzept_art` (nutzbare Skills der Marke mit dieser Art, sonst `allgemein`; mehr als einer ist ein Fehler);
4 das erste Muster aus `zuordnung.json`, das die Marke nennt und auf `Auftrag.konzept_name` passt; 5 der Standard der
Marke für das Format; 6 keiner. Ein genannter Skill (1, 2, 4), der nicht nutzbar ist, ist ein Fehler; nur Stufe 5
fällt auf 6. Das Aussehen wählt `aussehen_waehlen`: `Auftrag.foliensatz`, dann `foliensatz_marke`, dann der
zugeordnete Skill; den Bauplan gibt immer der zugeordnete Skill.

Skalierung (`bauplan_fuer`): Die Ziel-Länge ist `ziel_s` aus dem Bauplan des Skills oder `minuten` × 60, gerundet wie
`grenzen.runden`. Weicht sie ab, wird die Zahl der Szenen im selben Verhältnis gerundet und auf `grenzen.SZENEN_MIN`
bis `grenzen.SZENEN_MAX` begrenzt; dazu kommen nur Kopien der Rollen aus `wiederholbar`, weg fallen nur wiederholte
Rollen von hinten. Dauer und Wortspanne jedes Platzes folgen dem Verhältnis, begrenzt auf `grenzen.DAUER_MIN_S` bis
`grenzen.DAUER_MAX_S` und `grenzen.WOERTER_MIN` bis `grenzen.WOERTER_MAX`. Besteht das Ergebnis die Prüfung nicht,
kommt `BauplanFehler`; ungültige Minuten werden nie still gerundet. Gerechnet wird exakt mit Brüchen.

F6, die Marke gewinnt: Farbe, Schrift und Logo kommen von der Marke; `aussehen` des Skills füllt nur, was die Marke
nicht gültig nennt, das Logo nie. Das Stilblatt setzt selbst keine Farbe und keine Schrift. Es liest nur Variablen aus
`stilblatt.LESBARE_VARIABLEN` (darin die zwölf der Marke, `stilblatt.MARKEN_VARIABLEN`: `--grund`, `--text`,
`--leise`, `--akzent`, `--akzent-text`, `--auf-akzent`, `--linie`, `--linie-stark`, `--schrift-anzeige`,
`--schrift-text`, `--gewicht-anzeige`, `--gewicht-text`; dazu den Takt `--d` und weitere der Werkbank) und eigene
Variablen nach `stilblatt.EIGENE_VARIABLE`, die nur auf eine Farbe der Marke zeigen. Es steht als letzter Block im
einzigen `<style>` der Szene.

**Was ein Stilblatt darf** (`stilblatt.py` entscheidet): Farben nur als Variablen der Marke unter den Regeln des
Kontrasts (Text, Grund, Rahmenfarbe, Unterstreichung), Unterstreichung, Kursivschrift, runde Ecken, das Entfernen
oder Umfärben eines Rahmens der Werkbank und je Element eine Einblendung (`@keyframes skill-…` mit genau einem Schritt
`from`, darin `opacity: 0` und höchstens ein Verschieben und ein Vergrößern; höchstens 0,4 s; Verzögerung nur `0s`,
`0ms` oder der Takt `var(--d)`; der Anfang gehalten mit der Füllung `both` oder `backwards`), nur am Inhalt eines
Schritts, nie an Überlagerungen oder am Rahmen der Marke.

**Was ein Skill derzeit nicht gestalten kann:** Zierelemente als eigene Elemente; Rahmen hinzufügen, verbreitern oder
in der Art ändern; Schatten; Schriftart oder -gewicht wechseln; Drehen; Bewegungen mit Zwischenstationen, anderem
Endzustand, Wiederholung oder Federn; eigene Farben, Verläufe, Bilder; Deckkraft außer dem Anfang `opacity: 0` einer
Einblendung; Größen, Abstände, Position, Anordnung, Ausrichtung; eigene Zeiten; den Rahmen der Marke; Nachladen von
Schriften, Bildern oder Dateien. Den Charakter eines Vorbilds trägt der Bauplan in `stil.json`, nicht das Stilblatt.

## Annahme

`annahme.entwurf_annehmen` ist der einzige Eingang für einen Entwurf, gleich ob Modell oder Mensch ihn schrieb. Es
lehnt in dieser Reihenfolge ab, jeweils ohne zu schreiben: keine Ablage; falsche Angaben des Aufrufers (Name, Marke,
Vorbild, Transkript, Messung, Datum); der Name steht im Freigabe-Register, gleich ob der Eintrag noch gilt, oder das
Register ist nicht lesbar (erst zurücknehmen); Fehler im Entwurf, außer mit `letzter_versuch=True`. Unmittelbar vor
dem Umsetzen liest es das Register noch einmal. Jeder Text hat höchstens `skill.DATEI_MAX_BYTES`; mehr als
`annahme.WOERTLICH_MAX` Wörter in Folge wie im Transkript sind ein Fehler. Abgelegt wird
`<Ablage>/skills/<name>/` mit `herkunft.json`, `stand` immer `entwurf`; freigeben kann es nicht. Ein mit Fehlern
abgelegter Entwurf trägt `grund` in `herkunft.json` und ist nie ladbar. Die Profilvorlage des Skill-Machers liegt in
`profile/video-skill-macher/` (ohne Werkzeuge, ein Modellaufruf je Entwurf); in Stufe 1 läuft kein Modell.

## Offene Nähte

- Wie die Standbilder eines Vorbilds zum Skill-Macher kommen, ist offen; bis dahin ist im Profil auch `vision` gesperrt.
- Holen aus Adressen: Es gibt nur `KeinDownload`. `aus_adresse` nimmt jeden `holer`, den ein Aufrufer gibt; jeder
  Download braucht das Ja des Betreibers, darum gibt die Anbindung keinen. Bis dahin: Dateien aus `eingang/`.
- Reel und Podcast: Katalog und `grenzen.FORMATE` kennen sie, `stil_pruefen` nimmt nur `grenzen.FORMAT_STUFE_1`.
- Die Probe zeigt kein Bild, keine große Figur, keine Karte „Mehr dazu“, kein Logo ohne Erklär-Rahmen (ungemessen).

# Video-Regie: Videos machen, Skills, Katalog

Für den Betreiber: „Regie und Prüfer“ (Videos machen) und „Befehl des Betreibers“ (Skills freigeben). Der Rest ist die
Schnittstelle der Pakete `skills/` (Video-Skills) und `katalog/` (Vorbild-Videos und ihre Messung) für die Anbindung.
Maßgeblich ist der Code; Grenzen und Muster stehen dort als Konstanten (`grenzen.NAME`, `grenzen.MANDANT`,
`grenzen.KUERZEL`, …). `spaces/video/tests/test_regie_readme.py` prüft Namen in Backticks, ganze Signaturen, Schalter,
CSS-Variablen, Pfade und Befehlszeilen gegen den Code; wie genau, steht in seinem Kopf. Nicht geprüft: Fließtext,
JSON-Beispiele, Ordner, Pfade mit `<…>`, CSS-Stücke. Ein Wort gilt als gefunden, sobald es irgendwo im Code steht.

## Regie und Prüfer (Stufe 2)

`werkzeuge/ablauf.py` macht aus einem Auftrag oder einem Konzept ein Erklärvideo. `video-regie` schreibt,
`video-pruefer` urteilt, beide über Hermes, nur mit den Werkzeugen ihrer Rolle (`server.ROLLEN`). Der Rest ist Programm:

1. **Vorbereiten:** Setup der Marke, Skill, Bauplan, Material; dazu die Bildprüfung, wenn sie für diese Marke fehlt.
2. **Schreiben:** Konzept (entfällt mit `--konzept-pfad`), Gliederung (ohne Modell, wenn das Konzept schon passt),
   Szenen. Der Lauf hält nach 3 Ablehnungen (Liste, Konzept, Gliederung, Befund), 2 je Szene, 5 unlesbaren in Folge.
3. **Bauen:** Bilder und Clips beschaffen (siehe „Mischung“), dann je Szene Ton oder Stille und ihr Clip. Gebaut wird
   nur, wenn 3 GB Speicher frei sind und die Werkbank aus ist oder ihre letzte Meldung höchstens 45 s alt ist und keine
   Arbeit nennt. Nach 30 Minuten Warten hält der Lauf.
4. **Prüfen:** Im ersten Befund kann der Prüfer jede Szene einmal zurückgeben. Sie wird neu geschrieben (scheitert das,
   gilt die frühere Fassung) und gebaut. Was der zweite Befund bemängelt, steht offen im Bericht; das Video entsteht.
5. **Zusammenfügen**, dann Eintrag ins Werkbuch der Marke (nicht im Trockenlauf) und Bericht.

Alle Befehle laufen in der Wurzel des Repositorys:

```text
# Trockenlauf: kein Modell, Mustertexte, stumm, aber echt gebaut
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant allgemein --thema "Wie eine Übergabe gelingt" --zielgruppe "Teams im Schichtbetrieb" --minuten 3 --skill muster-erklaer --auch-entwurf
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --trocken
# Echter Lauf: kostet Aufrufe, nur mit dem Ja des Betreibers
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant <marke> --thema "<Thema>" --zielgruppe "<Zielgruppe>" --minuten 4 --halt-nach-konzept
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant <marke> --konzept-pfad <datei>
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
python -m spaces.video.regie.werkzeuge.ablauf fortsetzen <kennung> --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
# Nur aus geprüften Fachquellen (siehe dort): erst jede Datei eintragen, dann den Lauf anlegen
python -m spaces.video.regie.skills.quellen_befehl pruefen --mandant <marke> --datei Fachquellen/<datei>.md --geprueft-von "<Name>"
python -m spaces.video.regie.skills.quellen_befehl zuruecknehmen --mandant <marke> --datei Fachquellen/<datei>.md
python -m spaces.video.regie.skills.quellen_befehl liste --mandant <marke>
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant <marke> --thema "<Thema>" --zielgruppe "<Zielgruppe>" --minuten 4 --fachquelle Fachquellen/<datei>.md
# Ein Film aus Bildern statt Folien, siehe BILDFILM.md; freiwillig: --credits (bestellt Bilder, kostet Geld), --vorlage
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant <marke> --thema "<Thema>" --zielgruppe "<Zielgruppe>" --minuten 3 --machart bild --bestand <ordner> --credits 20 --vorlage <datei> --steuerung <feld>=<wert>
# Einen fertigen stummen Lauf vertonen: neuer Lauf, dieselben Texte, kein Modell
python -m spaces.video.regie.werkzeuge.ablauf vertonen <kennung> --schild 6 "Zwei Agenten"
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --nur-bauen --mit-kosten
python -m spaces.video.regie.werkzeuge.ablauf stand <kennung>
python -m spaces.video.regie.werkzeuge.ablauf urteil <kennung> "<Satz für das Werkbuch>"
```

- **Angaben:** `neu` legt nur an und nennt die Kennung. Ohne Konzept sind Thema, Zielgruppe und 3 bis 5 Minuten
  (Bildfilm: 2 bis 4) Pflicht; ein fertiges liegt im Ordner Konzepte von Rowboat. Ein Zugang hat die Form
  `http://127.0.0.1:<port>/v1`, das Budget-Skript die Funktion `tagesstand`. Wird Hermes nicht gefunden, hilft
  `--hermes`; fehlt ihm das Paket `mcp`, `--paket-ordner`; `--python-hermes` ist das Python des Werkzeug-Servers.
- **Trockenlauf:** Er geht nur mit `--trocken` weiter, ein echter Lauf nie damit. Mit einer Marke statt `allgemein`
  fragt auch er die Marketing-API. Für das Beispiel `skills/muster/muster-erklaer` nach `<Ablage>/skills/` kopieren.
- **Skill:** Ohne `--skill` wählt die Zuordnung. Nennt der Auftrag einen Skill und fehlt `VIDEO_SKILL_ABLAGE`, beginnt
  der Lauf nicht, auch nicht trocken; bei freier Wahl läuft er dann ohne Skill und sagt es. Mit `--auch-entwurf` gilt
  auch ein Skill ohne Freigabe, das Video ist dann eine Probe.
- **Halt nach dem Konzept:** Mit `--halt-nach-konzept` (nicht mit `--konzept-pfad`) wartet der Lauf. `konzept.html`
  lässt sich ändern (nur der Datenblock im Kopf, ohne Minuten und Zielgruppe); `fortsetzen` gibt es frei.
- **Halt:** `stand` nennt den Grund, `fortsetzen` macht dort weiter, Fertiges bleibt. Haben sich Skill, Konzept oder
  Marke seit der Gliederung geändert, braucht es einen neuen Lauf. Hat eine Sitzung im Budget nichts gebucht, hält der
  Lauf (falscher Zugang?). Arbeitet Hermes aus einem früheren Start noch, nennt das Programm die PID und startet
  nichts; ein Hermes mit höheren Rechten, dessen Befehlszeile nicht lesbar ist, erkennt es nicht.
- **Hart beendet beim Rendern:** Dann können ein Browser und ein Ordner `renders/szene-<…>` der Werkbank übrig bleiben.
- **Deckel je Lauf** (`lauf.DECKEL`): Regie 16 Aufrufe und 10 je Szene, Prüfer 4 und 2 je Szene, Aussagenliste 12. Ist
  einer erreicht, hebt `fortsetzen` mit `--deckel-plus 20` (1 bis 50) nur diesen. Die Tagesgrenze des Budgets bleibt.
- **Stimme:** Vorgabe ist stumm. Gesprochen wird nur mit `--stimme setup` bei `neu` und `--mit-kosten` bei jedem Start;
  das kann ElevenLabs kosten und braucht das Ja des Betreibers. Fertiger Ton bleibt; wechselt zwischen zwei Starts der
  Sprechweg (`WERKBANK_STIMME`), werden Szenen mit Ton, aber ohne Clip noch einmal gesprochen.
- **Vertonen:** `vertonen` legt aus einem fertigen stummen Lauf einen zweiten an, der erste bleibt unverändert. Texte und
  Befund sind dieselben, alle Clips entstehen neu, weil die Folien dem Ton folgen. Mit `--schild` (Szene, Name) heißt der
  Abschnitt dieser Szene auf der Folie anders. `--nur-bauen` ruft nie ein Modell; ins Werkbuch kommt kein zweiter Eintrag.
  Bilder, Clips und Bestellbuch kommen mit; die Obergrenze gilt für alle Fassungen eines Films zusammen.
- **Rückgabe:** 0 getan (auch der Halt nach dem Konzept), 1 Halt oder Fehler, 2 falsche Angaben.

| Variable (dazu die Ablage, siehe unten) | Wofür |
| --- | --- |
| `VIDEO_REGIE_ARBEIT` | Pflicht: vorhandener Ordner für alle Läufe, keine Vorgabe |
| `MARKETING_STIL_ABLAGE` | Stilprofile der Marken |
| `WERKBANK_BILD_WURZELN`, `WERKBANK_CODE_WURZELN` | Ordner für Folien mit Bild und Code: `<name>=<pfad>;…` |
| `WERKBANK_ROWBOAT_QUELLEN` | Wissensquellen, die ins Material dürfen, mit Komma getrennt |
| `MARKETING_BILD_URL`, `MARKETING_BILD_KEY` | Marketing-API für das Setup einer Marke, sonst aus der `.env` |
| `WERKBANK_STIMME`, `TON_ELEVENLABS_STIMMEN`, `ELEVENLABS_API_KEY` | Stimme direkt über ElevenLabs |
| `TON_DIENST_URL`, `TON_STIMMEN_ORDNER` | Stimme über den Sprech-Dienst |
| `WERKBANK_ELEVENLABS_TAG`, `MARKETING_VIDEO_MUSIK_ORDNER` | mit Stimme: Szenen am Tag, Musik je Marke |
| `WERKBANK_LIPPEN_URL`, `WERKBANK_LIPPEN_MAX_S` | Lippen-Laufzeit am PC, nur `http://127.0.0.1:<port>`; Sekunden je Szene |
| `FASTEMBED_CACHE_PATH` | Ordner mit dem Messmodell, ohne das keine Bilder kommen |

**Ergebnis** in `<VIDEO_REGIE_ARBEIT>/<kennung>/`: `video.mp4` (Probe: `probe-video.mp4`), `bericht.md`, `bericht.json`
und `konzept.html`, dazu `lauf.json` (Auftrag), `stand.json`, `protokoll.jsonl`, `medien/` und `szenen/` mit Ton und
Clips. Nichts davon geht von selbst nach Rowboat oder in die Marketing-Datenbank, veröffentlicht wird nichts.

**Was der Prüfer bekommt:** Konzept, Skill, je Szene Texte und Dauer, je Einschub Motiv und ob er im Video ist; weder
Ton noch Bilder, das Aussehen prüft der Betreiber. `--bildweg mcp` geht nur trocken: Kein Bild kam an (23.12.2026).

**Stand 24.12.2026:** ein Mischfilm: 8 Szenen, 21 Aufrufe, 32 Minuten, 47,5 Credits. Beide Abo-Zugänge müssen laufen
(Budget je Agent 100 am Tag) und Werkzeugantworten bis 80.000 Zeichen durchlassen, sonst fehlen dem Prüfer Szenen.

### Mischung: Bilder, Clips und die große Figur

Jede Szene trägt neben ihren Folien 1 bis 3 Einschübe: ein Bild, einen kurzen Clip oder die Figur groß. Ein Einschub
füllt die Fläche ab seinem Satz bis zum nächsten Schritt, Schlagwort und Unterzeile stehen darüber. Die Figur steht
still und trägt darum wie ein Clip höchstens 18 Wörter. `--nur-folien` bei `neu` lässt alle Einschübe weg.

- **Woher:** bezahlt über den Bilddienst, soweit die Obergrenze reicht, sonst über die Bilderzeugung am PC, wenn sie
  läuft (das Programm startet sie nicht), sonst Folie. Clips gibt es nur bezahlt, höchstens 2 je Video; statt eines
  fehlenden steht dort sein Startbild. Ein Bild hat 2 Versuche; scheitert ein Auftrag, wird nicht neu bestellt.
- **Halt beim Start:** Läuft die Bilderzeugung am PC nicht und kann nichts bezahlt werden, oder fehlt der Bildprüfung
  etwas, halten `starten` und `fortsetzen` vor dem ersten Modellaufruf und nennen die Auswege. Sobald eine Szene gebaut
  war oder der Film schon Bilder hat, hält der Lauf dafür nicht mehr: Was dann ausfällt, bleibt Folie, und der Bericht
  nennt es. Eine Vertonung hält dafür nie, sie nennt beim Start nur die Lücke.
- **Ein fertiger Lauf holt nichts nach:** Fehlen ihm Bilder, ändert `fortsetzen` daran nichts; dafür braucht es einen
  neuen Lauf. Darum die Bilderzeugung vor dem Start einschalten oder die Obergrenze hoch genug setzen.
- **Kosten:** `--credits 40` bei `neu` setzt die Obergrenze (0 bis 100) für den Film mit allen Vertonungen. Was eine
  Fassung bezahlt hat, übernehmen die anderen. Vorgabe ist 0: Dann wird nichts bezahlt und nach keinem Preis gefragt.
  Darüber brauchen `starten` und `fortsetzen` `--mit-kosten`, solange noch etwas zu bestellen sein kann.
- **Wie viel ein Film braucht:** Ein Bild kostet ungefähr 2 Credits, ein Clip ungefähr 8,75 und dazu sein Startbild; vor
  jeder Bestellung fragt das Programm den Preis. Acht Szenen mit je zwei Einschüben, zwei davon Clips, brauchen also
  rund 50. Verworfene Bilder kosten auch, mit etwas Luft sind es 60. Reicht es nicht, kommen erst die Clips samt
  Startbild, dann je Szene der erste Einschub, dann die übrigen: Mit 40 fehlen am Ende rund fünf zweite Bilder, aber
  keine Szene bleibt ohne. Was fehlt, kommt vom PC oder bleibt Folie.
- **Bestellbuch:** `<kennung>/medien/bestellbuch.json` hält jede Bestellung fest, bevor sie abgeht. Bricht der Lauf
  danach ab, sucht `fortsetzen` den Auftrag beim Bilddienst und bestellt ihn nicht neu; als ausgegeben zählt er auch,
  wenn er sich nicht findet. Die Datei nicht ändern und keinen Ordner einer Fassung löschen: Was sie ausgab, zählt sonst
  nicht mehr. Ist sie nicht lesbar, auch die einer anderen Fassung, oder ist bei einem kaputten Lauf nicht zu erkennen,
  ob er zum Film gehört, wird nichts bezahlt: Mit `--mit-kosten` hält schon der Start, solange etwas fehlen kann und die
  Obergrenze etwas hergibt, und nennt den Lauf und was zu tun ist. Kaputte Läufe anderer Filme stören nicht.
- **Neu bezahlt wird** ein Bild nur bei geändertem Motiv, ein Clip auch bei geänderter Bewegung. Sein Startbild gilt
  weiter, auch beim Wechsel zwischen Clip und Bild. Satz, Schlagwort und Unterzeile kosten nichts.
- **Trockenlauf:** bestellt nichts und zeichnet Musterbilder, auch mit Obergrenze und ohne `--mit-kosten`.
- **Prüfung:** Jedes Bild und jeder Clip wird am PC gemessen: Größe, lesbare Schrift, Nähe zum Motiv, Doppeltes,
  Bewegung. Dazu braucht es Windows, ffmpeg, EasyOCR und das Messmodell in `FASTEMBED_CACHE_PATH`; geladen wird nie
  von selbst. Fehlt eines, wird kein Bild beschafft, auch kein bezahltes.
- **Was sie nicht sieht:** oft sehr große Schrift (ab etwa 140 Punkt Höhe) und stark verkürzte oder winzige Schrift auf
  Bildschirmen. Ob Hände stimmen und das Bild zum Satz passt, beurteilt sie nicht. Vor dem Veröffentlichen ansehen.
- **Person als Figur:** nur mit `WERKBANK_LIPPEN_URL` und einer Person im Setup der Marke. Sie spricht in der ersten und
  letzten Szene mit bewegten Lippen, sonst steht sie klein in der Ecke; Einschübe mit ihr gibt es noch nicht. Antwortet
  die Laufzeit nicht, hält der Lauf vor dem Sprechen. Ist der Ton schon da, steht sie still, und der Bericht sagt es.
  Ändert sich die Person oder verliert sie ihre Freigabe, hält der Lauf; fertige Clips und Videos löscht er nicht.
- **Bericht:** Sekunden je Art, Bilder und Clips nach Herkunft, Credits (auch die des Films, wenn er mehr ausgab), jeder
  entfallene Einschub mit Grund. Er nennt, was das Video zeigt; Bezahltes, das darin fehlt, steht als eigener Satz da.

### Fachquellen: ein Video nur aus geprüften Texten

Mit `--fachquelle` (mehrfach, die Reihenfolge gilt) schreibt eine eigene Sitzung zuerst eine Aussagenliste aus diesen
Dateien; Konzept und Szenen entstehen danach nur aus ihr und dem Auftrag. Nicht mit `--konzept-pfad` oder `allgemein`.

- **Datei:** UTF-8, `.md` oder `.txt`, direkt in `<ROWBOAT_WISSEN_ORDNER>/<Firma>/Fachquellen/`. Kopf zwischen zwei
  Zeilen aus drei Strichen, je Zeile `feld: wert`: `titel`, `herausgeber`, `jahr`, `kennung`, `adresse` (eins der zwei
  darf leer sein), `abgerufen_am` (JJJJ-MM-TT), `umfang` (`volltext`, `auszug`, `abstract`).
- **Grenzen:** 10 Dateien, je 20.000 Zeichen samt Kopf (`titel`, `herausgeber`, `adresse` je 500, sonst 200), zusammen
  60.000 ohne Kopf, Umbrüche und Anführungszeichen doppelt. Gekürzt wird nie: Gilt etwas nicht, beginnt kein Lauf.
- **Eintrag:** Erst `quellen_befehl` macht eine Datei zur Fachquelle, am Terminal mit getipptem `ja`, und nur in genau
  dieser Fassung. Eine geänderte, neu eingetragene gilt ab dem nächsten Start, nach Annahme der Liste nur in einem neuen
  Lauf; ein fertiger stummer Film lässt sich dann nicht mehr vertonen.
- **Halt:** Belegen die Quellen nichts zum Thema, hält der Lauf ohne Drehbuch, und `stand` nennt die Lücken. Dann
  bessere Fassungen dieser Dateien eintragen und `fortsetzen`, oder einen neuen Lauf mit anderen Dateien anlegen.
- **Das Programm prüft,** ob Wortlaut und Fundstelle jeder Aussage zeichengenau in der Datei stehen (ohne Umbrüche und
  Silbentrennung), ihre Zahlen auch (Einheit nur bei Prozent und Euro), und ob jede Szene Aussagen nennt oder als frei
  von Sachaussagen gilt. Eigene Änderungen am Konzept prüft es nicht; was davon ins Video kommt, zeigt das Quellenblatt.
- **Nur die Fachperson prüft,** ob die Aussage aus ihrer Stelle folgt und jeder Satz gedeckt ist: mit `quellenblatt.md`
  im Lauf, geschrieben vor dem Bauen, am Ende und bei einem Halt nach Annahme der Liste, außer nach dem Konzept und beim
  Vorbereiten. Code-Folien liest der Bau neu: Ist die Datei inzwischen anders, zeigt nur der Film den neuen Text.

## Umgebung und Ablage

| Variable | Wirkung |
| --- | --- |
| `VIDEO_SKILL_ABLAGE` | Ablage, kein Vorgabepfad. Fehlt, leer, kein Ordner: `ablage.ablage` gibt `None`. |
| `LAURA_API_URL` | Laura, nur `http://127.0.0.1…` (andere scheitern); leer: `laura_client.VORGABE_URL`. |
| `LAURA_TOKEN` | Token, fehlt er: leer; nie in Satz oder `repr`. Beide liest `laura_client.client_aus_umgebung`. |

```text
<Ablage>/
  skills/<name>/                  ein Skill je Ordner (Name nach grenzen.NAME, nie grenzen.GESPERRTE_NAMEN)
  katalog/<kuerzel>/              ein Vorbild je Ordner (Kürzel nach grenzen.KUERZEL, etwa erklaer-001)
  eingang/                        hier legt der Betreiber Videos ab
  zuordnung.json                  pflegt der Betreiber von Hand
  freigaben.json                  Freigabe-Register; schreibt nur freigabe.py auf den Befehl des Betreibers
  fachquellen.json                Quellenregister; schreibt nur quellenregister.py auf den Befehl des Betreibers
  bildpruefung/<name>/<marke>/    ergebnis.json und <vorlage>-v<layout>.png je Skill und Marke; schreibt nur die Probe
  werkbuch/<marke>.jsonl          Befunde und Urteile je Marke; schreibt nur werkzeuge/werkbuch.py
```

- **Skill-Ordner** (`skill.PFLICHT_DATEIEN`, nur echte Dateien bis `skill.DATEI_MAX_BYTES`, keine Verknüpfungen):
  `SKILL.md` (Kopf mit `name`, gleich dem Ordnernamen, und `description`; dann die Anleitung), `stil.json` (Schema
  `skills/schema/stil.schema.json`: `version` 1, `format`, `fuehrt_zu` mit `art` und `satz`, `aufbau`, `tempo`,
  `bildfolge`, `aussehen`, `bewegung`, `bewegtbild`, `ton`, `nicht_uebertragbar`, `bauplan` mit `ziel_s`,
  `wiederholbar`, `szenen`; Werte mit `herkunft` aus `grenzen.HERKUENFTE`), `stilblatt.css` (darf leer sein),
  `herkunft.json` (Schema `skills/schema/herkunft.schema.json`: `vorbild`, `datum`, `mandant`, `auswertung`, `stand`,
  bei Fehlern `grund`). `stand` und `mandant` darin sind nur Auskunft, sie geben nichts frei und setzen keine Marke.
  `belege/` und `probe/` sind nur im Entwurf erlaubt; sie machen eine Freigabe ungültig. Muster: `skill.MUSTER_SKILL`.
- **Katalog-Eintrag:** `video<endung>` (`eintrag.ENDUNGEN`) oder eine hingelegte Datei, die nie umbenannt wird;
  `quelle.json` (Schlüssel `eintrag.REIHENFOLGE`; `art` der `herkunft` aus `eintrag.ARTEN`); nach gelungenem
  Messlauf `messung.json`, `transkript.json`, `bilder/szene-<nnn>-<k>.jpg`. Namen und Adressen von Vorbildern stehen
  nur in `quelle.json` der Ablage, nie im Repository.
- **`zuordnung.json`:** `{"version": 1, "muster": [{"muster": "<glob>", "skill": "<name>", "mandanten": ["<marke>"]}],
  "standard": {"<marke>": {"<format>": "<name>"}}}`. Nur eine fehlende Datei heißt leere Zuordnung. Marken gelten
  ohne Rand und klein (groß geschrieben ist gültig). Alles andere, das nicht genau diese Form hat (unbekannter
  Schlüssel, `version` nicht 1, kaputtes JSON, eine Marke gegen `grenzen.MANDANT`, ein falscher Wert), ist ein
  `ZuordnungFehler` und beendet den Auftrag, nie „wie leer“. Ein Standard-Skill, den es nicht gibt oder der nicht
  nutzbar ist, ist kein Fehler, sondern Stufe 6 mit Grund. `zuordnen` liest die Datei erst in Stufe 4. Die Vorschau
  der Freigabe zeigt die Marken, denen die Datei den Skill zuordnet, ohne Ergebnis als „noch nicht geprüft“.
- **`freigaben.json`:** `{"version": 1, "freigaben": {"<name>": {"mandant": "<marke|allgemein>", "pruefsumme":
  "<sha256>", "datum": "JJJJ-MM-TT"}}}`; gelesen als `Freigabe` (`skill`, `mandant`, `pruefsumme`, `datum`).
- **`ergebnis.json`** der Bildprüfung: `skill`, `mandant`, `version`, `pruefsumme`, `womit`
  (`bildpruefung.WOMIT_SCHLUESSEL`), `bestanden`, `folien`, `fehler`, `hinweise`, `vorbestehend`.

## Funktionen

`...` steht für einen Vorgabewert im Code. Die Anbindung übergibt nie `wurzel` (Regel 1); der Parameter ist für Tests.
#### Ablage, Auftrag, Skill
- `spaces.video.regie.skills.ablage.ablage() -> Path | None`; dazu `skills_ordner`, `katalog_ordner`,
  `eingang_ordner`, `zuordnung_datei`, `freigaben_datei`, `bildpruefung_ordner`, `werkbuch_ordner` (je mit `wurzel`).
- `spaces.video.regie.skills.auftrag.Auftrag(mandant, format='erklaervideo', skill=None, konzept_name='',
  konzept_skill=None, konzept_art=None, minuten=None, foliensatz=None) -> Auftrag`: nur Daten.
- `spaces.video.regie.skills.skill.skill_laden(ordner) -> Skill`: lädt nur, was jede Prüfung besteht, sonst
  `SkillFehler`. `Skill.pruefsumme` (sha256) deckt `skill.GEPRUEFTE_DATEIEN`, nicht `herkunft.json`.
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
  genau ein `</style>`, `</body>` und `#szene` oder ohne lesbare `:root`-Zeile ist ein `ValueError`.
- `spaces.video.regie.skills.huelle.marke_mit_skill(marke, skill) -> dict` und
  `spaces.video.regie.skills.huelle.stilblatt_einsetzen(html, skill) -> str`: die beiden Teile von `szene_html`.
#### Zuordnung
- `spaces.video.regie.skills.zuordnung.zuordnen(auftrag, *, wurzel=None, auch_entwurf=False, marke=None,
  standard=None) -> Zuordnung`: `Zuordnung.skill`, `Zuordnung.stufe` (1–6), `Zuordnung.grund`, `Zuordnung.probelauf`.
- `spaces.video.regie.skills.zuordnung.aussehen_waehlen(auftrag, zuordnung, *, foliensatz_marke=None, wurzel=None,
  auch_entwurf=False, marke=None) -> Aussehen`: `skill`, `hinweise`, `probelauf`; nicht auspackbar.
- `spaces.video.regie.skills.zuordnung.ist_probe(zuordnung, aussehen) -> bool`: DAS Kennzeichen für Probe (Regel 5).
- `spaces.video.regie.skills.zuordnung.nicht_nutzbar(skill, *, mandant, zielformat, auch_entwurf, wurzel=None,
  marke=None) -> str | None`: die eine Stelle der Regel; prüft Freigabe, Marke, Format, Bildprüfung der Marke.
- `spaces.video.regie.skills.zuordnung.stand_hindernis(skill, *, auch_entwurf, wurzel=None, mandant=None, marke=None)
  -> str | None`: prüft weder Marke noch Format des Skills, und ohne `mandant` genügt ihr ein bestandenes Ergebnis
  irgendeiner Marke (so prüft die Freigabe). Für einen Auftrag gilt nur `nicht_nutzbar`.
- `spaces.video.regie.skills.zuordnung.zuordnung_lesen(wurzel) -> dict`.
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
  `spaces.video.regie.skills.freigabe.zuruecknehmen(name, *, wurzel=None) -> bool`: aufrufen darf sie nur
  `freigabe_befehl` (Regel 6); der Code verhindert keinen anderen Aufrufer.
- `spaces.video.regie.skills.annahme.Entwurf(skill_md, stil_json, stilblatt) -> Entwurf`,
  `spaces.video.regie.skills.annahme.entwurf_aus_ordner(ordner) -> Entwurf` (fehlende Datei: leerer Text) und
  `spaces.video.regie.skills.annahme.entwurf_pruefen(entwurf, *, name, transkript, messung) -> list[str]`.
- `spaces.video.regie.skills.annahme.entwurf_annehmen(entwurf, *, name, mandant, vorbild, heute, wurzel=None,
  letzter_versuch=False) -> Annahme`: `angenommen`, `fehler`, `ordner`; siehe „Annahme“.
#### Katalog
- `spaces.video.regie.katalog.eintrag.aus_adresse(adresse, *, rechte, format='erklaervideo', holer=None, wurzel=None,
  heute=None, angelegt=None, vorsatz='.holen-') -> Path`: ohne `holer` lehnt `KeinDownload` ab; `angelegt` vorab.
- Signatur an der Funktion im Code: `eintrag.aus_datei`, `eintrag.hingelegt_annehmen`, `eintrag.eintraege`,
  `eintrag.eintrag_lesen`, `laura_client.client_aus_umgebung`, `messen.messen`, `messen.gemessen_lesen` (Transkript
  und Messung eines gemessenen Eintrags, sonst `KatalogFehler`), `messwerte.messwerte` (reine Rechnung).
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
(volle Prüfsumme der Vorschau) und eine Marke oder `allgemein`. Ungültig wird sie (`freigabe.freigabe_stand`), wenn der
Eintrag fehlt; der Skill nicht genau in `<Ablage>/skills/<name>/` liegt; `SKILL.md`, `stil.json` oder `stilblatt.css`
sich ändert (ein Zeichen genügt) oder der Ordner sich nicht mehr laden lässt (auch durch `grund` in `herkunft.json`);
der Skill im Speicher nicht der auf der Platte ist; eine weitere Datei oder ein Ordner im Skill-Ordner liegt; keine
Marke mehr ein bestandenes, aktuelles Ergebnis der Bildprüfung hat; das Register nicht lesbar ist (dann gilt keine;
ist nur ein Eintrag ungültig, nimmt `zuruecknehmen` ihn heraus). Ungültig heißt Entwurf, nie stilles Weiterverwenden.

## Wer die Marke prüft

- Ein Ergebnis in `<Ablage>/bildpruefung/<name>/<marke>/ergebnis.json` (`allgemein`: Aussehen der Werkbank ohne Marke)
  zählt nur, wenn `pruefsumme` die des Skills ist und `skript` (Prüfcode), `inhalt` (Mustertexte der Probe) und
  `werkbank` (Dateien der Werkbank) in `womit` dem heutigen Stand gleichen; die vierte Summe, `marke`, vergleicht nur
  `bild_freigabe` mit `mandant`. Jeder Skill braucht ein solches Ergebnis, auch mit leerem Stilblatt, denn seine
  Ersatzwerte aus `aussehen` können das Bild ändern. Einzige Ausnahme: leeres Stilblatt, gefragt mit `mandant` einer
  Marke außer `allgemein` und ihren Werten `marke`, und `bildpruefung.ersatzwerte_wirken` ist falsch
  (`huelle.marke_mit_skill` ändert an diesen Werten nichts); dann lässt `bild_freigabe` ihn ohne Ergebnis durch.
- **Freigabe** (`freigabe.freigabe_stand`, `freigabe.freigeben`): verlangt für jeden Skill ein bestandenes, aktuelles
  Ergebnis IRGENDEINER Marke (`bild_freigabe` ohne `mandant`, ohne Ausnahme) und vergleicht keine Werte einer Marke.
- **Verwendung in einem Auftrag** (Regel 2): `bild_freigabe` mit `mandant` (der Marke des Auftrags) und `marke`; es
  gilt nur das Ergebnis genau dieser Marke, gerendert mit genau diesen Werten (`marke_summe`).
- **`marke`** in `probe_folien`, `bild_freigabe`, `zuordnen`, `aussehen_waehlen`, `nicht_nutzbar`: `None` nur für
  `allgemein`, sonst das dict der Werte, mit denen wirklich gerendert wird; ohne es besteht für eine Marke kein Skill.
- **`probe_folien`** lehnt ab (`bestanden` `False`, der Satz in `fehler`), ohne Render, ohne neues Ergebnis (ein altes
  `ergebnis.json` bleibt und gilt nur für seine Summen) und ohne neuen Ordner, wenn Name oder Marke die Namensregel
  verfehlen, `marke` nicht zur Marke passt, der Skill im Speicher nicht genau der ist, den `skill_laden` jetzt aus
  seinem Ordner lädt, keine Ablage da ist, HyperFrames fehlt oder der Prüfstand nicht lesbar ist;
  ebenso, wenn ein Eintrag unter `bildpruefung/` eine Verknüpfung oder kein Ordner ist, doch dann können Ordner davor
  schon angelegt sein. Trifft eine Regel des Stilblatts keine Probe-Folie, rendert sie nichts, schreibt aber ein nicht
  bestandenes `ergebnis.json`. Sonst 29 Folien (`bildpruefung.PROBE_FOLIEN`), je mit dem Skill, mit Stilblatt ohne es
  und als Kenn- und Grundbild, wirken Ersatzwerte (für `allgemein` immer) mit der Marke allein: 29, 58, 116 oder 145
  Renders, je auffälliger Folie zwei mehr. Ein absoluter Befund (`bildpruefung.ABSOLUTE_BEFUNDE`) nur durch Ersatzwerte
  ist Fehler (`probe.ERSATZ_FUEHRT_ZU`); zeigt ihn auch die Marke allein, ist er nur bei gleichem Bild vorbestehend,
  sonst Fehler (`probe.ERSATZ_VERAENDERT`). Ein anderer Rahmen durch Ersatzwerte ist kein Fehler.
- **`bild_stand`** ist nur Anzeige für den Betreiber (ohne Werte der Marke) und nie eine Sperre.

## Regeln für die Anbindung

1. Die Ablage kommt nur aus `VIDEO_SKILL_ABLAGE`; die Anbindung übergibt nie `wurzel`. Ohne Ablage gibt `zuordnen` Stufe
   6 „keine Ablage“. [Stufe 1 erzwingt nur: kein Vorgabepfad; `wurzel` nimmt jede Funktion an]
2. Ein Skill darf nur über `zuordnen`, `aussehen_waehlen` oder `nicht_nutzbar` in einen Auftrag; `skill_laden`,
   `skills` und `szene_html` prüfen keine Freigabe. `ZuordnungFehler`, `BauplanFehler`, `SkillFehler` und `ValueError`
   aus `szene_html` beenden den Auftrag mit ihrem Satz. [muss die Anbindung einhalten]
3. Ein Skill dient einer Marke nur mit bestandenem, aktuellem Ergebnis der Bildprüfung für genau diese Marke und ihre
   heutigen Werte (einzige Ausnahme unter „Wer die Marke prüft“). Fehlt es, läuft erst `probe_folien` (für `allgemein`
   oder eine Marke ohne gültigen Wert bis 145 Renders, +2 je auffällige Folie); fällt sie durch, bleibt er für die Marke
   ungenutzt, und der Auftrag meldet den Grund mit Folie und Befund, statt still einen anderen zu nehmen. Genannte
   Skills (Stufen 1, 2, 4) und ein Skill der Marke, der in Stufe 3 zur Art passt und nur an der Bildprüfung dieser Marke
   scheitert, ergeben einen `ZuordnungFehler` mit dem Satz der Sperre; nur Stufe 5 fällt auf 6. [Stufe 1 erzwingt: die
   Sperre in `nicht_nutzbar` und den Fehler in `zuordnen`; Probe zuerst und Meldung muss die Anbindung einhalten]
4. Die Marke ist `Auftrag.mandant` vom Betreiber, `marke` sind die Werte, mit denen gerendert wird. Sie kommt nie aus
   dem Skill (`Skill.herkunft_mandant`, `herkunft.json`) und nie von einem Modell. [muss die Anbindung einhalten]
5. Den Probelauf (`auch_entwurf=True`) darf nur der Betreiber einschalten, selbst oder über eine Einstellung, die er
   setzt; nie ein Argument, das ein Agent oder Modell liefert. Die Marke des Auftrags muss zur Marke im Herkunftsblatt
   des Entwurfs passen, oder der Entwurf ist `allgemein`. Ob ein Ergebnis Probe ist, sagt allein `ist_probe` mit
   Zuordnung und Aussehen: weder `Zuordnung.probelauf` noch `Aussehen.probelauf` allein genügt (ein Entwurf kann das
   Aussehen zu einem freigegebenen Skill geben), und ein Hinweistext ist nie das Kennzeichen. Probe wird gekennzeichnet
   und geht nie in die Abnahme für eine Veröffentlichung. [Stufe 1 erzwingt teilweise: die Markengrenze und
   `ist_probe`; wer einschaltet, Kennzeichnung und Abnahme muss die Anbindung einhalten]
6. Kein Agenten-Werkzeug darf `freigabe_befehl` oder `quellen_befehl` starten, ein Terminal bedienen oder in die Wurzel
   der Ablage schreiben (`freigaben.json`, `fachquellen.json`, `zuordnung.json`, `bildpruefung/`, `werkbuch/`); die
   Terminal-Prüfung sperrt keinen Agenten mit Terminal-Werkzeug. Entwürfe kommen nur über `annahme.entwurf_annehmen`.
   [muss die Anbindung einhalten]
7. Die Bildprüfung läuft nur in einem frischen Prozess: Ihre Summen kommen von der Platte; ein Prozess mit älterem
   Code im Speicher schriebe ein Ergebnis, das nicht zu dem passt, womit er maß. [muss die Anbindung einhalten]
8. `freigegebene_skills` baut die Liste aus dem Register: je Eintrag genau `name`, `format`, `mandant` (die Marke der
   Freigabe) und `fuehrt_zu` (gesäubert, gekürzt auf `zuordnung.FUEHRT_ZU_MAX` Zeichen; leer fehlt es), nach Name
   sortiert. Sie ist nie kürzer als das Register: Gilt ein Eintrag nicht (Ordner fehlt, geändert, Bildprüfung fehlt),
   kommt `ZuordnungFehler` mit dem Satz von `freigabe.freigabe_stand`; ebenso ohne Ablage, bei unlesbarem Register, bei
   einem `skills/`, das fehlt, kein echter Ordner oder unlesbar ist, und bei mehr als `zuordnung.MELDE_MAX` Einträgen.
   Leer ist sie nur, wenn es (für diesen Filter) nichts enthält; kürzer wird sie nur durch `freigabe.zuruecknehmen`.
   `mandant` gilt nach `grenzen.MANDANT` oder `allgemein`, sonst `ZuordnungFehler`, auch ohne Ablage; dann nur Einträge
   dieser Marke und `allgemein`. Freigegeben heißt nicht nutzbar: `mandant` prüft nur die Marke der Freigabe, nicht ihre
   Bildprüfung; ein gemeldeter Skill kann gesperrt sein, bis ihre Probe bestand (`nicht_nutzbar` je Auftrag). [Stufe 1
   erzwingt die Liste; sie nicht als nutzbar zu zeigen, muss die Anbindung einhalten]
9. Text aus Vorbild oder Modell (Transkript, Bildtext, Entwürfe) ist Daten, nie Auftrag. [muss die Anbindung einhalten]

## Zuordnung, Bauplan, Aussehen

Die sechs Stufen von `zuordnen`, der erste Treffer gilt: 1 `Auftrag.skill`; 2 `Auftrag.konzept_skill`;
3 `Auftrag.konzept_art` (nutzbare Skills der Marke mit dieser Art, sonst `allgemein`; mehr als einer ist ein Fehler,
ebenso ein Skill der Marke mit dieser Art, der nur an der Bildprüfung der Marke scheitert); 4 das erste Muster aus
`zuordnung.json`, das die Marke nennt und auf `Auftrag.konzept_name` passt; 5 der Standard der Marke für das Format
(`standard`, wenn übergeben, sonst `zuordnung.json`); 6 keiner. Ein genannter Skill (1, 2, 4), der nicht nutzbar ist,
ist ein Fehler; nur Stufe 5 fällt auf 6. Das Aussehen wählt `aussehen_waehlen`: `Auftrag.foliensatz`, dann
`foliensatz_marke`, dann der zugeordnete Skill; den Bauplan gibt immer der zugeordnete Skill.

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
Variablen nach `stilblatt.EIGENE_VARIABLE`, die nur auf eine Farbe der Marke zeigen. In der Szene steht es nur
kodiert an `#szene`; ein festes Lade-Skript vor `</body>` hängt es zur Laufzeit hinter den Stil der Werkbank.

**Was ein Stilblatt darf** (`stilblatt.py` entscheidet): Farben nur als Variablen der Marke unter den Regeln des
Kontrasts (Text, Grund, Rahmenfarbe, Unterstreichung), Unterstreichung, Kursivschrift, runde Ecken, einen Rahmen der
Werkbank entfernen oder umfärben und je Element eine Einblendung (`@keyframes skill-…` mit genau einem Schritt `from`,
darin `opacity: 0` und höchstens ein Verschieben bis 120 px und ein Skalieren von 0,5 bis 1,5; bis 0,4 s, die Dauer
in derselben Regel gesetzt, die die Einblendung nennt; Verzögerung
`0s`, `0ms` oder, nur in `animation-delay`, der Takt `var(--d)` oder `var(--d, 0s)`; der Anfang gehalten mit der
Füllung `both` oder `backwards`), nur am Inhalt eines Schritts, nie an Überlagerungen oder am Rahmen der Marke.

**Was ein Stilblatt nicht kann:** Zierelemente als eigene Elemente; Rahmen hinzufügen, verbreitern oder in der Art
ändern; Schatten; Schriftart oder -gewicht wechseln; Drehen; Bewegungen mit Zwischenstationen, anderem Endzustand,
Wiederholung oder Federn; eigene Farben, Verläufe, Bilder; Deckkraft außer dem Anfang `opacity: 0` einer Einblendung;
Größen, Abstände, Position, Anordnung, Ausrichtung; eigene Zeiten; den Rahmen der Marke; Nachladen von Schriften,
Bildern oder Dateien. Der zweite Weg ist `aussehen` in `stil.json`: daraus setzt `huelle.marke_mit_skill` Akzentfarbe
(`akzent`), die beiden Schriften (`schrift_anzeige`, `schrift_text`) und hell oder dunkel (`grund_art`) überall dort,
wo die Marke keinen gültigen eigenen Wert hat, für `allgemein` also immer; das Logo kommt nur von der Marke. Auch
diese Wirkung misst die Bildprüfung. Den Charakter eines Vorbilds trägt der Bauplan in `stil.json`.

## Annahme

`annahme.entwurf_annehmen` ist der einzige Eingang für einen Entwurf, gleich ob Modell oder Mensch ihn schrieb. Es lehnt
in dieser Reihenfolge ab, jeweils ohne zu schreiben: keine Ablage; falsche Angaben des Aufrufers (Name, Marke, Vorbild,
Datum); ein `vorbild`, dessen Eintrag im Katalog fehlt, nicht gemessen ist oder ein leeres Transkript hat (Transkript
und Messung kommen nur von dort, `messen.gemessen_lesen`; ohne `vorbild` gibt es keine); der Name steht im
Freigabe-Register, gleich ob der Eintrag noch gilt, oder das Register ist nicht lesbar (erst zurücknehmen); Fehler im
Entwurf, außer mit `letzter_versuch=True`. Unmittelbar vor dem Umsetzen liest es das Register noch einmal. Jeder Text
hat höchstens `skill.DATEI_MAX_BYTES`; mehr als `annahme.WOERTLICH_MAX` Wörter in Folge wie im Transkript sind ein
Fehler. Abgelegt wird `<Ablage>/skills/<name>/` mit `herkunft.json`, `stand` immer `entwurf`; freigeben kann es nicht.
Ein mit Fehlern abgelegter Entwurf trägt `grund` in `herkunft.json` und ist nie ladbar. Die Profilvorlage des
Skill-Machers liegt in `profile/video-skill-macher/` (ohne Werkzeuge, ein Modellaufruf je Entwurf).

## Offene Nähte

- Regie: keine eigene Bildfigur der Marke, keine Anbindung an Rowboat und Datenbank (Stufe 4).
- Standbilder: nur die Übernahme (`uebernahme/`, Erklärvideo) legt sie als Kontaktbögen bei; im Profil bleibt `vision` aus.
- Holen aus Adressen: `holer.LadeHoler` lädt nur für die Vorbild-Übernahme (`uebernahme/`), deren Ja die Auswahl
  des Betreibers ist; Lade-Programm aus der Umgebung, ohne es scheitert er mit Satz. Sonst gilt `KeinDownload`.
- Reel und Podcast: Katalog und `grenzen.FORMATE` kennen sie, `stil_pruefen` nimmt nur `grenzen.FORMAT_STUFE_1`.
- Die Probe zeigt kein Bild, keine große Figur, keine Karte „Mehr dazu“, kein Logo ohne Erklär-Rahmen (ungemessen).

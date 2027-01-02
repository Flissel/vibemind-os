---
name: kurzvideo-konzept
description: "Kurzvideo-Konzept als Seite – laden, wenn der Betreiber ein „Reel-Konzept“, ein „Kurzvideo-Konzept“ oder ein „Reel nach Bauanleitung“ will; plant ein Reel Abschnitt für Abschnitt nach einer Bauanleitung als Seite unter knowledge/Konzepte/, lange Videokonzepte bleiben bei der Fähigkeit konzept."
tools: [file-readText, file-writeText, file-editText, file-mkdir, file-list, file-grep, file-glob, executeMcpTool]
---

# Kurzvideo-Konzept (Reel) als Seite

Eine Seite im Wissen, die ein Reel Abschnitt für Abschnitt plant: was gesagt wird und was zu sehen ist.
Gebaut oder bestellt wird dabei nichts.

## Wann

- Der Betreiber will ein „Reel-Konzept“, ein „Kurzvideo-Konzept“, ein Reel „nach der Bauanleitung …“ oder
  ein kurzes Video von 20 bis 90 Sekunden planen.
- Nicht für lange Videokonzepte (Minuten, Stufen, Szenen): die bleiben bei der Fähigkeit `konzept`. Nicht
  für gewöhnliche Notizen.
- Ist unklar, ob kurz oder lang gemeint ist, frag nach der Länge.

## Ablauf

1. **Bauanleitung bestimmen.** Mit `file-list` die Notizen unter `knowledge/Bauanleitungen/` auflisten.
   Nennt der Betreiber eine, lies sie mit `file-readText`. Nennt er keine und gibt es mehrere, frag, welche.
   Gibt es keine, sag das und frag, ob ohne Bauanleitung gebaut werden soll; dann ist `bauanleitung` `null`.
2. **Inhalt holen.** Lies die Notizen, die der Betreiber nennt (`file-readText`, zum Finden `file-grep` oder
   `file-glob`). Nimm nur, was dort steht oder was der Betreiber sagt. Nichts erfinden: keine Zahlen,
   Zitate, Ergebnisse oder Versprechen, die das Wissen nicht deckt. Kläre danach die Steuerung (Abschnitt
   „Steuerung“).
3. **Abschnitte planen** nach `Aufbau` (Rollen und ihr Anteil an der Länge) und `Bildfolge` (welche Bildart
   zu welcher Rolle, Takt des Wechsels) der Bauanleitung. `Bewegtbild` sagt, wo ein Clip lohnt und wie viele
   höchstens; `Ton` bestimmt die Sprechweise in `sagt`; was unter `Nicht` steht, lässt du weg. Die Länge
   nennt der Betreiber, sonst die Bauanleitung, sonst 60 Sekunden.
4. **Seite schreiben** aus der Vorlage unten, mit `file-writeText`.
5. **Ein Satz an den Betreiber:** was entstanden ist (mit Pfad) und wie viele Clip-Stellen es hat
   (Clip-Stelle: ein Clip, der bestellt werden müsste; eigene Clips zählen nicht).

## Harte Regeln

1. **Ort:** `knowledge/Konzepte/<Name>.html` (Ordner bei Bedarf mit `file-mkdir` anlegen). Kurzer deutscher
   Name ohne Schrägstrich. **Nie** unter `knowledge/Kanal/`.
2. **Eine Datei**, höchstens 1 MB, ohne Beilagen.
3. **Nichts aus dem Netz:** keine fremden Skripte, Stile, Schriften oder Bilder, keine Links mit `href`,
   keine Formulare; nur Inline-`<script>` und Inline-`<style>`.
4. **Keine Namen, Kontaktdaten oder Kundendetails**, die der Betreiber nicht selbst genannt hat; sie
   landen sonst im Video.
5. **Die Datei nicht selbst öffnen**, kein `app-navigation`: die Ansicht lädt sie von allein.
6. **Kein HTML in den Chat.** Nach dem Schreiben genau ein Satz (Ablauf, Schritt 5).

## Datenblock

Der Datenblock steht direkt nach `<title>` und ist gültiges JSON in dieser Form:

```json
{
  "art": "konzept",
  "bezuege": ["[[Bauanleitungen/<Name>]]", "[[<Ordner>/<Notiz>]]"],
  "kurzvideo": {
    "version": 2,
    "thema": "…", "zielgruppe": "…",
    "bauanleitung": "Bauanleitungen/<Name>",
    "sekunden": 60,
    "hook": "…", "kernaussage": "…", "abschluss": "…",
    "auftrag": null,
    "abschnitte": [{ "sagt": "…", "bild": "avatar", "schlagwort": "…" }]
  }
}
```

- `"art"` ist immer `"konzept"`. `bezuege` ist eine Liste von Zeichenketten in doppelten eckigen Klammern,
  Pfad relativ zu `knowledge/` ohne `.md`: die Bauanleitung als `[[Bauanleitungen/<Name>]]` und jede Notiz,
  die du benutzt hast. Ohne Bauanleitung entfällt nur dieser Eintrag.
- Der ganze Block hat höchstens 20.000 Zeichen. Er steht in einem `<script>`: schreib `</script` im Text als
  `<\/script`.
- Alle Schlüssel von `kurzvideo` müssen da sein, nur `steuerung` ist freiwillig (Abschnitt „Steuerung“);
  unbekannte Schlüssel sind ein Fehler, in `kurzvideo`, in `steuerung`, in jedem Abschnitt, jedem weiteren Bild
  und in `felder`. Mindestlängen zählen ohne Leerraum an Anfang und Ende,
  Höchstlängen jedes Zeichen. Jeder Text in einem Abschnitt ist einzeilig (kein Zeilenumbruch, kein
  Steuerzeichen); kein Text enthält U+0000 oder ein einzelnes Surrogat.

Grenzen in `kurzvideo` (ein Programm prüft sie):

- `version`: die Zahl 2.
- `thema`: 3 bis 300 Zeichen. `zielgruppe`: Text mit höchstens 300 Zeichen (darf leer sein).
- `bauanleitung`: `null` oder `Bauanleitungen/<Name>` mit höchstens 200 Zeichen; `<Name>` ohne `/` und die
  Zeichen wie bei `datei`, darf nicht mit `.` beginnen, ohne `..`, ohne `.md` am Ende.
- `sekunden`: ganze Zahl von 20 bis 90.
- `hook`, `kernaussage`, `abschluss`: je mindestens 1 Zeichen, zusammen höchstens 2.000 Zeichen.
- `auftrag`: immer `null`. Nie eine Nummer erfinden.
- `abschnitte`: 6 bis 24 Einträge, und passend zur Länge: mindestens `sekunden / 12` (aufgerundet),
  höchstens `sekunden / 2,5` (abgerundet), denn ein Abschnitt dauert 2,5 bis 12 Sekunden. Also bei
  20 s 6 bis 8, 30 s 6 bis 12, 45 s 6 bis 18, 60 s 6 bis 24, 90 s 8 bis 24 Abschnitte.
- Wörter: alle `sagt` zusammen haben mindestens `sekunden × 1,8` und höchstens `sekunden × 3,2` Wörter
  (gerundet). Also bei 20 s 36 bis 64, 30 s 54 bis 96, 45 s 81 bis 144, 60 s 108 bis 192, 90 s 162 bis 288
  Wörter.
- Je Konzept höchstens 20 Motive (jedes `motiv`, auch in `weitere`) und höchstens 3 Clips mit `bewegung`
  (auch in `weitere`).

Jeder Abschnitt hat `sagt` und `bild`, einer von `avatar`, `bild`, `clip` oder `folie`.

`sagt` ist der Wortlaut: wörtlich das, was gesprochen wird; die Werkbank ändert kein Wort. 10 bis 200
Zeichen und 3 bis 30 Wörter (ein Wort reicht bis zum nächsten Leerzeichen); beginnt mit einem
Großbuchstaben, einer Ziffer, einem Anführungszeichen oder einer Klammer und endet auf `.`, `!` oder `?`
(dahinter darf noch ein schließendes Anführungszeichen oder eine Klammer stehen). `sagt` endet nie auf einer
Abkürzung oder Ordnungszahl mit Punkt („usw.“, „31.“), denn dort erkennt die Werkbank das Satzende nicht.

Dazu je Bildart nur diese Schlüssel:

| `bild` | Pflicht | freiwillig |
|---|---|---|
| `avatar` | – | `schlagwort`, `unterzeile`, `weitere` |
| `bild` | genau eines von `datei` und `motiv` | `schlagwort`, `unterzeile`, `weitere` |
| `clip` | entweder `datei` auf `.mp4` (dann weder `motiv` noch `bewegung`) oder ein Startbild (`datei` als Bild oder `motiv`) plus `bewegung` | `schlagwort`, `unterzeile`, `weitere` |
| `folie` | `folie` (einer von `titel`, `zahl`, `zitat`, `stichpunkte`) und `felder` | – |

- `schlagwort` höchstens 28 Zeichen, `unterzeile` höchstens 60 Zeichen.
  Ein Schlagwort ist ein bis drei Wörter lang, Leerzeichen zählen mit.
- `datei`: höchstens 120 Zeichen, Form `<ordner>/<pfad>`; `<ordner>` aus 1 bis 30 Zeichen `a-z`, `0-9`
  und `_`, nie `auftrag` (der Ordner gehört der Werkbank); jeder Teil danach ohne `\ : * ? " < > |` und
  Steuerzeichen, nicht leer, darf nicht mit `.` beginnen und nicht mit `.` oder Leerzeichen enden. Ein Bild
  endet auf `.png`, `.jpg`, `.jpeg` oder `.webp`, ein eigener Clip auf `.mp4`.
- `motiv` und `bewegung`: je 10 bis 300 Zeichen.
- `weitere`: eine Liste mit 1 bis 2 weiteren Bildern, die im selben Abschnitt auf das erste folgen. Jedes hat
  `bild` (`avatar`, `bild` oder `clip`) und dieselbe Quelle wie in der Tabelle, aber kein `schlagwort` und
  keine `unterzeile`.
- `bei` (freiwillig, je weiterem Bild): das Wort oder die Wörter aus `sagt`, mit denen dieses Bild beginnt,
  1 bis 60 Zeichen (Groß- und Kleinschreibung und Satzzeichen am Wortrand zählen nicht). Entweder tragen alle
  weiteren Bilder eines Abschnitts `bei` oder keines. Jedes `bei` steht in `sagt` hinter dem Wort, mit dem
  das Bild davor beginnt. Beispiel: Zu `"sagt": "Erst die Kiste, dann die Ablage."` zeigt
  `"weitere": [{ "bild": "bild", "motiv": "…", "bei": "dann" }]` das zweite Bild ab „dann“.

`felder` einer Folie hat genau die Texte ihrer Art, jeden mit 1 bis zur genannten Zahl an Zeichen; sie
stehen wörtlich auf der Folie:

| `folie` | `felder` |
|---|---|
| `titel` | `zeile` 60, `unterzeile` 60 |
| `zahl` | `zahl` 12, `einheit` 60, `erklaerung` 80 |
| `zitat` | `zitat` 80, `von` 60 |
| `stichpunkte` | `ueberschrift` 60, `punkte`: Liste mit 2 bis 5 Texten zu je 80 |

Schreib in eine `stichpunkte`-Folie höchstens 3 Punkte zu je höchstens 30 Zeichen: Steht die Figur groß im Bild, nimmt die Werkbank nicht mehr an, auch wenn die Tabelle mehr erlaubt.

## Steuerung

`steuerung` legt mit acht Werten fest, wie das Reel klingt und aufgebaut ist. Ohne sie gelten nur die
anderen Abschnitte, wie bisher.

1. **Marke.** Such mit `file-grep` nach `^video_` (`searchPath` `knowledge/companys`, `fileGlob` `*/Marke.md`).
   Ohne Treffer oder ohne den Ordner hat keine Marke Vorgaben. Sonst zählt nur die aktive Marke: die, für die
   das Reel ist. Ist sie nicht klar, frag; kannst du nicht fragen (Hintergrundaufgabe), bleibt `steuerung` weg.
2. **Standard.** Lies mit `file-readText` den Kopfteil ihrer `knowledge/companys/<Firma>/Marke.md` (zwischen den ersten
   beiden `---`, nur er zählt): `video_buendel` und `video_<schluessel>`, etwa `video_ton: locker`. Je Feld gilt der
   eigene Wert, sonst der des Bündels, sonst der Grundsatz; ein ungültiger Wert zählt nicht. Steht dort nichts oder
   nur `video_buendel: bisher`, hat sie keine Vorgaben.
3. **Abweichung.** Hat die Marke Vorgaben und legt die Zielgruppe etwas anderes nahe, schlag es vor dem Schreiben in
   einem Satz vor: „Marke steht auf Sie und nüchtern, für diese Zielgruppe schlage ich du und leichten Humor vor.“ Ohne
   Ja des Betreibers bleibt es beim Standard; eine Hintergrundaufgabe nimmt ihn ohne Frage. Hat die Marke
   keine Vorgaben, frag nichts und schlag nichts vor.
4. **Schreiben.** Nur wenn die Marke Vorgaben hat oder der Betreiber Werte nennt oder bestätigt („mach es locker“),
   kommt `steuerung` in `kurzvideo`, hinter `auftrag`, dann alle acht (was er offen lässt, kommt vom Standard oder
   Grundsatz). Sonst lass den Schlüssel weg, auch in einer Hintergrundaufgabe.

Dem Betreiber nennst du nie Schlüssel oder Werte, sondern die deutschen Namen aus `STEUERUNG` im Skript der Vorlage, bei
Bündeln die in Klammern unten. Form, hier mit den Werten des Grundsatzes:

```json
"steuerung": { "vorwissen": "laie", "ziel": "entscheiden", "ton": "freundlich_sachlich", "anrede": "sie",
  "humor": "leicht", "spannung": "mittel", "erzaehlform": "erklaerung", "belege": "unterlagen" }
```

Bündel, Werte in derselben Reihenfolge ohne `belege`; `belege` ist im Kurzvideo immer `unterlagen`, auch wenn bei der
Marke `quelle_nennen` steht:

- `bisher` („wie bisher“): keine Werte
- `fortbildung` („Fortbildung“): fachperson, lernen, freundlich_sachlich, sie, keiner, ruhig, erklaerung
- `entscheider` („Entscheider“): praktiker, entscheiden, nuechtern, sie, keiner, mittel, erklaerung
- `jung_locker` („Jung und locker“): laie, neugier, locker, du, deutlich, aufregend, fallgeschichte

**Was gilt.** Die Bausteine unten gelten für alles, was man hört oder liest, auch Schlagwörter, Folien und Titel. Bei
Widerspruch gehen sie vor `Ton` und `Aufbau` der Bauanleitung und vor den Ton der Marke. Einen nächsten Schritt am Ende
gibt es nur bei `handeln`, auch wenn die Bauanleitung einen nennt. Ein Wunsch des Betreibers geht den Bausteinen
vor. Immer gelten: nichts erfinden, Rollen, Anteile, `Bildfolge`, `Bewegtbild` und `Nicht` der Bauanleitung und alle Grenzen im
Datenblock.

**`vorwissen`**
- `laie`: Fachbegriffe und Abkürzungen in einem Halbsatz erklären oder weglassen, Neues an etwas Alltägliches hängen.
- `praktiker`: Übliche Fachbegriffe ohne Erklärung, seltene in wenigen Wörtern. Beispiele aus dem Arbeitstag.
- `fachperson`: Fachbegriffe frei und genau wie im Wissen. Keine Grundlagen, keine vereinfachenden Vergleiche.

**`ziel`** (Einstieg und Schluss)
- `neugier`: Der Hook lässt offen, wie oder warum; aufgelöst wird erst kurz vor dem Schluss. Nichts versprechen, was
  das Reel nicht auflöst.
- `entscheiden`: Früh das Ergebnis, dann Nutzen und Aufwand oder der wichtigste Einwand. Am Schluss, wann es sich
  lohnt und wann nicht, ohne zu drängen.
- `lernen`: Gleich nach dem ersten Satz, was man danach weiß oder kann. Ein bis drei kurze Merksätze, der Schluss
  wiederholt sie kurz.
- `handeln`: Alles führt zu genau einem machbaren nächsten Schritt aus dem Wissen oder vom Betreiber, ganz am Schluss,
  ohne künstliche Eile. Gibt es keinen, endet das Reel mit dem Hook.

**`ton`**
- `locker`: Wie in der Kaffeepause, kurze Alltagswörter, auch mal ein halber Satz. Keine Jugendsprache.
- `freundlich_sachlich`: Zugewandt und klar, in ganzen Sätzen. Keine Umgangssprache, kein Amtsdeutsch.
- `nuechtern`: Knapp und genau. Keine Füllsätze, keine Ausrufe, keine wertenden Wörter („toll“, „endlich“).

**`anrede`** (wörtliche Zitate bleiben, wie sie sind)
- `du`: Durchgehend du, dich, dir, dein für eine einzelne Person, nie ihr oder Sie.
- `sie`: Durchgehend Sie, Ihnen, Ihr, nie du oder euch, auch keine Aufforderung in der Du-Form.

**`humor`** (nur aus Situationen oder Pannen, die im Wissen stehen, nie auf Kosten von Personen; sonst ohne)
- `keiner`: Kein Augenzwinkern, keine Wortspiele. Pannen sachlich erzählen.
- `leicht`: Höchstens eine Stelle zum Schmunzeln.
- `deutlich`: Zwei bis drei Stellen, über das Reel verteilt, trocken erzählt.

**`spannung`** (erster Satz, Satzlänge, Bildwechsel im Takt der Bauanleitung)
- `ruhig`: Der Hook bleibt, nur ohne Paukenschlag: Der erste Satz sagt sachlich, was für den Zuschauer drin ist. Sätze
  bis etwa 18 Wörter, eher wenige Bildwechsel.
- `mittel`: Der erste Satz nennt das Ergebnis. Kurze und mittlere Sätze im Wechsel, etwa 5 bis 14 Wörter.
- `aufregend`: Der erste Satz ist eine überraschende, belegte Aussage, sonst das stärkste belegte Ergebnis. Sätze meist
  unter 10 Wörtern, zwei davon dürfen sich einen Abschnitt teilen, eher viele Bildwechsel.

**`erzaehlform`**
- `erklaerung`: Erst, was herauskommt, dann der Weg dorthin. Jeder Satz baut auf dem vorigen auf.
- `fallgeschichte`: Ein Fall aus dem Wissen trägt das Reel: Ausgangslage, Problem, Weg, Ergebnis. Fehlt einer, ist
  eine gedachte Situation erlaubt, wenn du sie so nennst („Angenommen, …“), ohne Zahlen und Namen.
- `frage_antwort`: Nach dem ersten Satz ein bis drei Fragen, wie man sie wirklich stellt, jede im nächsten Satz
  beantwortet. Nur Fragen, die das Wissen beantwortet.
- `schritt_fuer_schritt`: Die Handgriffe in ihrer Reihenfolge und woran man merkt, dass einer sitzt. Nur aus dem Wissen.

**`belege`**
- `unterlagen`: Jede Sachaussage steht im Wissen. Eine Quelle nennst du im Satz nur, wo sie dem Zuschauer hilft.

## Bildart wählen

- `avatar` (die Figur spricht ins Bild) für Einstieg, Übergang und Abschluss, mit kurzem `schlagwort`.
- `bild` mit `datei` nur, wenn der Betreiber die Datei im Gespräch nennt; dann genau seinen Pfad. Sonst
  `motiv`: in Worten, was zu sehen ist, ohne Text im Bild, ohne erkennbare Personen des öffentlichen Lebens,
  ohne Markenzeichen.
- `clip` sparsam: höchstens so viele mit `bewegung`, wie die Bauanleitung erlaubt, nie mehr als 3.
  `bewegung` sagt, was sich bewegt und was die Kamera tut. Jeder Clip wird erst nach dem Ja des Betreibers mit
  Preis bestellt; bis dahin steht das Startbild. Ein eigener Clip (`datei` auf `.mp4`) nur, wenn der Betreiber
  ihn nennt.
- `folie` für eine Zahl (`zahl`), ein Zitat (`zitat`), eine Aufzählung (`stichpunkte`) oder einen Titel
  (`titel`). Zahlen und Zitate nur aus dem Wissen.
- Takt: Wechselt das Bild im Satz, nenne mit `bei` das Wort, mit dem das neue Bild beginnt. Ohne `bei`
  verteilt die Werkbank die Bilder gleichmäßig über die Wörter. Ein Bild darf auf einem einzigen Wort stehen;
  spar dir das für Aufzählungen.

## Vorlage

Übernimm die Seite und ändere **nur** drei Stellen:

1. den Datenblock (das JSON zwischen den Tags von `rowboat-konzept`),
2. den Titel, zweimal und gleich: in `<title>` und in `<h1>` (ohne `<` und `&`),
3. den Absatz `<p id="zusammenfassung">`: ein bis zwei Sätze mit Thema und Kernaussage. Diesen Text findet
   die Suche der App.

Kopf, Tabelle und Fußzeile zeichnet das Skript aus dem Datenblock; schreib sie nicht ins HTML. Das Beispiel
ist gültig; ersetze seinen Inhalt vollständig (der Pfad bei `datei` zeigt nur die Form und wird nie
übernommen).

```html
<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Reel: Freier Schreibtisch in fünf Minuten</title>
<script type="application/json" id="rowboat-konzept">
{
  "art": "konzept",
  "bezuege": ["[[Bauanleitungen/Schnelles-Reel]]"],
  "kurzvideo": {
    "version": 2,
    "thema": "Den Schreibtisch mit fünf Minuten am Tag frei halten",
    "zielgruppe": "Menschen, die am Schreibtisch arbeiten und oft Unterlagen suchen",
    "bauanleitung": "Bauanleitungen/Schnelles-Reel",
    "sekunden": 30,
    "hook": "Fünf Minuten am Abend, und morgen suchst du nichts mehr.",
    "kernaussage": "Drei kurze Handgriffe jeden Abend halten den Schreibtisch dauerhaft frei.",
    "abschluss": "Stell dir heute einen Wecker auf fünf Minuten vor Feierabend und fang an.",
    "auftrag": null,
    "abschnitte": [
      { "sagt": "Fünf Minuten am Abend reichen für einen freien Schreibtisch.", "bild": "avatar", "schlagwort": "Fünf Minuten", "unterzeile": "jeden Abend vor Feierabend" },
      { "sagt": "Kennst du das: Du suchst einen Zettel und findest ihn nicht?", "bild": "clip", "motiv": "Eine Hand blättert durch einen Stapel loser Papiere auf einem Schreibtisch", "bewegung": "Papiere rutschen zur Seite, die Kamera fährt langsam heran", "schlagwort": "Wo war der Zettel?" },
      { "sagt": "Erstens: Fremdes in eine Kiste. Zweitens: Zettel in eine Ablage. Drittens: Fläche frei.", "bild": "bild", "motiv": "Eine leere Kiste aus Pappe neben einem vollen Schreibtisch", "schlagwort": "Drei Handgriffe",
        "weitere": [
          { "bild": "bild", "motiv": "Lose Zettel liegen ordentlich gestapelt in einer flachen Ablage", "bei": "Zweitens" },
          { "bild": "bild", "motiv": "Eine fast leere Schreibtischplatte mit nur einem Notizbuch darauf", "bei": "Drittens" }
        ] },
      { "sagt": "So findest du morgen jeden Zettel auf den ersten Griff.", "bild": "bild", "datei": "bilder/ablage.png",
        "weitere": [{ "bild": "bild", "motiv": "Eine Hand zieht einen einzelnen Zettel aus der Ablage", "bei": "auf den ersten Griff" }] },
      { "sagt": "Das alles dauert nicht länger als fünf Minuten.", "bild": "folie", "folie": "zahl", "felder": { "zahl": "5", "einheit": "Minuten am Tag", "erklaerung": "Mehr braucht ein freier Schreibtisch nicht." } },
      { "sagt": "Vor dir liegt dann nur noch, woran du gerade arbeitest.", "bild": "avatar", "schlagwort": "Freie Fläche",
        "weitere": [{ "bild": "bild", "motiv": "Ein aufgeräumter Schreibtisch mit Laptop und einer Tasse Tee" },
          { "bild": "bild", "motiv": "Eine Hand schiebt den Laptop in die Mitte der freien Fläche" }] },
      { "sagt": "Am Morgen setzt du dich hin und fängst sofort an.", "bild": "bild", "motiv": "Ein Stuhl wird am Morgen an einen freien Schreibtisch gezogen" },
      { "sagt": "Probier es heute Abend aus und sieh morgen den Unterschied.", "bild": "avatar", "schlagwort": "Heute Abend", "unterzeile": "fünf Minuten genügen",
        "weitere": [{ "bild": "bild", "motiv": "Ein freier Schreibtisch im ersten Morgenlicht", "bei": "sieh morgen" }] }
    ]
  }
}
</script>
<style>
:root {
  --akzent: #2f6f6a;
  --akzent-text: #ffffff;
  --flaeche: #f6f7f5;
  --karte: #ffffff;
  --text: #1d2321;
  --leise: #5b6663;
  --rand: #d9dedb;
  --warn: #8a5a00;
  --warn-flaeche: #fff4d6;
}
@media (prefers-color-scheme: dark) {
  :root {
    --akzent: #6fbab3;
    --akzent-text: #10201e;
    --flaeche: #151918;
    --karte: #1e2423;
    --text: #e8ecea;
    --leise: #a3aeaa;
    --rand: #323b39;
    --warn: #f0c36a;
    --warn-flaeche: #3a2f14;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--flaeche); color: var(--text); font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 56rem; margin: 0 auto; padding: 1.25rem 1rem 3rem; }
h1 { font-size: 1.6rem; line-height: 1.2; margin: 0 0 .5rem; overflow-wrap: anywhere; }
h2 { font-size: 1.05rem; margin: 1.5rem 0 .5rem; }
#zusammenfassung { color: var(--leise); margin: 0 0 1rem; }
.kopfzeile { display: flex; flex-wrap: wrap; gap: .5rem; margin: 0 0 .75rem; padding: 0; list-style: none; }
.kopfzeile li, .kern { background: var(--karte); border: 1px solid var(--rand); border-radius: .5rem; overflow-wrap: anywhere; }
.kopfzeile li { padding: .3rem .7rem; font-size: .9rem; }
.kern { border-left: 4px solid var(--akzent); padding: .6rem .9rem; }
button { font: inherit; cursor: pointer; background: var(--karte); color: var(--text); border: 1px solid var(--akzent); border-radius: .5rem; padding: .35rem .8rem; }
button:hover, button:focus-visible { background: var(--akzent); color: var(--akzent-text); }
table { width: 100%; border-collapse: collapse; background: var(--karte); border: 1px solid var(--rand); }
th, td { text-align: left; vertical-align: top; padding: .5rem .6rem; border-bottom: 1px solid var(--rand); overflow-wrap: anywhere; }
th { font-size: .85rem; color: var(--leise); white-space: nowrap; overflow-wrap: normal; }
.nr { width: 2.5rem; font-weight: 700; }
.art { white-space: nowrap; color: var(--akzent); font-weight: 600; }
.klein { display: block; color: var(--leise); font-size: .9rem; }
.zeile { display: block; }
#fuss { margin: 1rem 0 0; color: var(--leise); }
.warnung { background: var(--warn-flaeche); color: var(--warn); border: 1px solid var(--warn); border-radius: .5rem; padding: .6rem 1rem; }
@media (max-width: 600px) {
  table { background: none; border: 0; }
  thead { display: none; }
  tbody, tr, td { display: block; }
  tr { background: var(--karte); border: 1px solid var(--rand); border-radius: .5rem; margin: 0 0 .75rem; }
  td { border: 0; padding: .35rem .75rem; }
  td::before { content: attr(data-spalte); display: block; font-size: .8rem; font-weight: 400; color: var(--leise); }
  .nr { width: auto; }
  h1 { font-size: 1.35rem; }
}
</style>
</head>
<body>
<main>
<h1>Reel: Freier Schreibtisch in fünf Minuten</h1>
<p id="zusammenfassung">Kurzvideo-Konzept zum freien Schreibtisch: Drei kurze Handgriffe jeden Abend halten den Schreibtisch dauerhaft frei.</p>
<div id="kopf"></div>
<div id="tabelle"></div>
<p id="fuss"></p>
</main>
<script>
(function () {
  var BILDART = { avatar: 'Figur', bild: 'Bild', clip: 'Clip', folie: 'Folie' };
  var FOLIE = { titel: 'Titel', zahl: 'Zahl', zitat: 'Zitat', stichpunkte: 'Stichpunkte' };
  var STEUERUNG = {
    vorwissen: ['Vorwissen', { laie: 'Laie', praktiker: 'Praktiker', fachperson: 'Fachperson' }],
    ziel: ['Ziel', { neugier: 'Neugier', entscheiden: 'Entscheiden', lernen: 'Lernen', handeln: 'Handeln' }],
    ton: ['Ton', { locker: 'locker', freundlich_sachlich: 'freundlich-sachlich', nuechtern: 'nüchtern' }],
    anrede: ['Anrede', { du: 'du', sie: 'Sie' }],
    humor: ['Humor', { keiner: 'keiner', leicht: 'leicht', deutlich: 'deutlich' }],
    spannung: ['Spannung', { ruhig: 'ruhig', mittel: 'mittel', aufregend: 'aufregend' }],
    erzaehlform: ['Erzählform', { erklaerung: 'Erklärung', fallgeschichte: 'Fallgeschichte', frage_antwort: 'Frage und Antwort', schritt_fuer_schritt: 'Schritt für Schritt' }],
    belege: ['Belege', { unterlagen: 'aus den Unterlagen' }]
  };
  var SPALTEN = ['Nr', 'Was gesagt wird', 'Bildart', 'Was zu sehen ist'];
  var kopf = document.getElementById('kopf');
  var tabelle = document.getElementById('tabelle');
  var fuss = document.getElementById('fuss');

  function el(tag, klasse, text) {
    var n = document.createElement(tag);
    if (klasse) n.className = klasse;
    if (text != null) n.textContent = String(text);
    return n;
  }
  function hat(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function ist(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
  function wort(w) { return typeof w === 'string' && w.trim() !== ''; }
  function name(karte, wert) { return hat(karte, wert) ? karte[wert] : wert; }

  function warnung(satz) {
    kopf.textContent = '';
    tabelle.textContent = '';
    fuss.textContent = '';
    var w = el('div', 'warnung', satz);
    w.setAttribute('role', 'alert');
    kopf.appendChild(w);
  }
  function block(titel, text) {
    if (!wort(text)) return;
    kopf.appendChild(el('h2', null, titel));
    kopf.appendChild(el('div', 'kern', text));
  }
  function steuerung(s) {
    if (!ist(s)) return;
    var liste = el('ul', 'kopfzeile');
    Object.keys(STEUERUNG).forEach(function (k) {
      if (wort(s[k])) liste.appendChild(el('li', null, STEUERUNG[k][0] + ': ' + name(STEUERUNG[k][1], s[k])));
    });
    if (!liste.firstChild) return;
    kopf.appendChild(el('h2', null, 'Steuerung'));
    kopf.appendChild(liste);
  }
  function zelle(tr, spalte, klasse, text) {
    var td = el('td', klasse, text);
    td.setAttribute('data-spalte', SPALTEN[spalte]);
    tr.appendChild(td);
    return td;
  }
  function bilder(a) {
    return [a].concat(Array.isArray(a.weitere) ? a.weitere.filter(ist) : []);
  }
  function quelle(b) {
    var teile = [];
    if (hat(b, 'datei')) teile.push('Datei: ' + b.datei);
    if (hat(b, 'motiv')) teile.push('Motiv: ' + b.motiv);
    if (b.bild === 'clip' && hat(b, 'bewegung')) teile.push('Bewegung: ' + b.bewegung);
    return teile;
  }
  function folie(td, a) {
    td.appendChild(el('strong', null, name(FOLIE, a.folie)));
    if (!ist(a.felder)) return;
    Object.keys(a.felder).forEach(function (k) {
      var w = a.felder[k];
      if (Array.isArray(w)) w = w.filter(wort).join(' · ');
      if (wort(w)) td.appendChild(el('span', 'klein', w));
    });
  }
  function sichtbar(td, a) {
    if (a.bild === 'folie') return folie(td, a);
    if (a.schlagwort) td.appendChild(el('strong', null, a.schlagwort));
    if (a.unterzeile) td.appendChild(el('span', 'klein', a.unterzeile));
    quelle(a).forEach(function (t) { td.appendChild(el('span', 'klein', t)); });
    if (!td.firstChild) td.textContent = '–';
    bilder(a).slice(1).forEach(function (b) {
      var teile = (b.bild === 'avatar' ? ['Figur'] : []).concat(quelle(b));
      td.appendChild(el('span', 'klein', (wort(b.bei) ? 'ab »' + b.bei + '«: ' : 'dann: ') + teile.join('; ')));
    });
  }

  function zeichne(daten) {
    var v = ist(daten) ? daten.kurzvideo : null;
    if (!ist(v)) {
      warnung('Im Datenblock fehlt das Objekt „kurzvideo“.');
      return;
    }
    var zeilen = el('ul', 'kopfzeile');
    if (wort(v.thema)) zeilen.appendChild(el('li', null, 'Thema: ' + v.thema));
    if (typeof v.sekunden === 'number') zeilen.appendChild(el('li', null, 'Länge: ' + v.sekunden + ' Sekunden'));
    if (wort(v.zielgruppe)) zeilen.appendChild(el('li', null, 'Zielgruppe: ' + v.zielgruppe));
    if (zeilen.firstChild) kopf.appendChild(zeilen);
    if (wort(v.bauanleitung)) {
      var knopf = el('button', null, 'Bauanleitung öffnen');
      knopf.type = 'button';
      knopf.addEventListener('click', function () {
        parent.postMessage({ type: 'rowboat:notiz-oeffnen', pfad: 'knowledge/' + v.bauanleitung + '.md' }, '*');
      });
      kopf.appendChild(knopf);
    }
    block('Hook', v.hook);
    block('Kernaussage', v.kernaussage);
    block('Abschluss', v.abschluss);
    steuerung(v.steuerung);

    tabelle.appendChild(el('h2', null, 'Abschnitte'));
    if (!Array.isArray(v.abschnitte)) {
      tabelle.appendChild(el('p', null, 'Im Datenblock fehlt die Liste „abschnitte“.'));
      return;
    }
    var t = el('table');
    var kz = el('tr');
    SPALTEN.forEach(function (s) { kz.appendChild(el('th', null, s)); });
    t.appendChild(el('thead')).appendChild(kz);
    var rumpf = t.appendChild(el('tbody'));
    var clips = 0, eigene = 0;
    v.abschnitte.forEach(function (a, i) {
      if (!ist(a)) throw new Error('Abschnitt ' + (i + 1) + ' ist kein Objekt.');
      var tr = el('tr');
      zelle(tr, 0, 'nr', i + 1);
      zelle(tr, 1, null, a.sagt);
      var art = zelle(tr, 2, 'art', null);
      bilder(a).forEach(function (b) { art.appendChild(el('span', 'zeile', name(BILDART, b.bild))); });
      sichtbar(zelle(tr, 3, null, null), a);
      rumpf.appendChild(tr);
      bilder(a).forEach(function (b) {
        if (b.bild !== 'clip') return;
        if (hat(b, 'bewegung')) clips += 1;
        else if (/\.mp4$/i.test(b.datei)) eigene += 1;
      });
    });
    tabelle.appendChild(t);
    var dazu = eigene === 1 ? '1 eigener Clip.' : eigene + ' eigene Clips.';
    fuss.textContent = clips ? clips + (clips === 1 ? ' Clip-Stelle.' : ' Clip-Stellen.')
      + ' Jeder Clip wird erst nach deinem Ja mit Preis bestellt.' + (eigene ? ' Dazu ' + dazu : '')
      : eigene ? 'Keine Clip-Stellen zum Bestellen. ' + dazu : 'Keine Clip-Stellen.';
  }

  var daten;
  try {
    daten = JSON.parse(document.getElementById('rowboat-konzept').textContent);
  } catch (e) {
    warnung('Der Datenblock ist kein gültiges JSON.');
    return;
  }
  try {
    zeichne(daten);
  } catch (e) {
    warnung('Die Seite konnte nicht gezeichnet werden. Bitte den Datenblock prüfen.');
  }
})();
</script>
</body>
</html>
```

## Ändern

- Jede Änderung mit `file-editText`, gezielt und nur im Datenblock, nie die ganze Datei neu. Ändert sich
  das Thema, passe auch Titel (beide Stellen) und Zusammenfassung an.
- Ändert sich die Steuerung, passe die betroffenen Texte an. Ausnahme: Fehlt im
  Skript der Seite `STEUERUNG` (ältere Seite), schreib sie mit `file-writeText` am selben Ort neu aus der
  Vorlage; Titel, Zusammenfassung und der übrige Datenblock bleiben.
- Lies die Datei vorher mit `file-readText` neu, außer du hast sie eben selbst geschrieben.
- Steht im Block `"version": 1`, ist es die alte Form: schreib das Konzept nach dieser Anleitung neu, statt
  es zu ändern.
- Danach prüfen: der Block ist noch gültiges JSON und hält die Grenzen oben ein.

## Übergabe

Nur wenn der Betreiber ausdrücklich darum bittet, nie von selbst: Der Aufruf legt sofort einen Auftrag an.

`executeMcpTool({serverName: "rowboat-auftraege", toolName: "kurzvideo_auftrag_aus_konzept", arguments: {pfad: "knowledge/Konzepte/<Name>.html"}})`

- `marke` (Kurzname) nur dazu, wenn der Betreiber sie im Gespräch nennt.
- `angelegt`: „Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing.“ Dazu
  `marke` und `link`, falls da.
- `fehler`: Satz und `link` weitergeben. Bei „nicht eingeschaltet“ sag: Es ist nichts bestellt. Nie selbst noch
  einmal rufen; ist der Ausgang unklar, erst in Marketing → Lange Videos nachsehen.
- `video_auftrag_aus_konzept` ist für lange Videos, nie für ein Kurzvideo-Konzept. `auftrag` bleibt `null`.

## Vor dem Abschluss

- [ ] Ort `knowledge/Konzepte/<Name>.html`, eine Datei unter 1 MB.
- [ ] Reihenfolge wie in der Vorlage: `<title>` → Datenblock → `<style>` → Inhalt → `<script>`.
- [ ] Datenblock: gültiges JSON, `bezuege` vollständig, alle Grenzen oben eingehalten, `</script` maskiert.
- [ ] Jedes `schlagwort` nachgezählt: höchstens 28 Zeichen; längere kürzen, bevor die Datei entsteht.
- [ ] Wörter gezählt, je `sagt` und alle zusammen; beides passt zu den Grenzen oben.
- [ ] Jedes `sagt` beginnt mit Großbuchstabe, Ziffer oder Anführungszeichen und endet auf `.`, `!` oder `?`;
  jedes `bei` steht wörtlich in seinem `sagt` hinter dem Beginn des Bildes davor, und alle oder keine weiteren
  Bilder eines Abschnitts tragen `bei`; jede Folie hat genau die Felder ihrer Art.
- [ ] `steuerung` nur bei Vorgaben der Marke oder genannten Werten, dann alle acht und jeder Text danach
  geschrieben (Anrede überall gleich); sonst fehlt der Schlüssel.
- [ ] Titel zweimal gleich; Zusammenfassung nennt Thema und Kernaussage.
- [ ] Nichts Externes; Namen und `datei` nur auf Nennung des Betreibers.
- [ ] Ein Satz an den Betreiber mit Pfad und Clip-Stellen; kein HTML im Chat, Datei nicht selbst geöffnet.

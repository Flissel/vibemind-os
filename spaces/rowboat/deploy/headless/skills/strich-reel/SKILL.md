---
name: strich-reel
description: "Strich-Reel mit Strichmännchen – laden, wenn der Betreiber ein „Strich-Reel“, ein „Strichmännchen-Reel“ oder eine neue Folge der Satire-Reihe über soziale Medien will („Mach ein Strich-Reel über X“); schreibt die Sketche als Seite unter knowledge/Konzepte/Strich/ und bestellt das Video gleich."
tools: [file-readText, file-writeText, file-editText, file-mkdir, file-list, file-grep, file-glob, executeMcpTool]
---

# Strich-Reel (Strichmännchen) schreiben und bestellen

Ein kurzer Film mit Strichmännchen: fünf bis sieben Sketche, jeder zeigt, wie sinnlos soziale Medien sind. Du schreibst
Text und Regie als Seite, das Zeichenprogramm der Werkbank macht daraus den Film.

## Wann

- „Mach ein Strich-Reel über X“, „ein Strichmännchen-Reel“, „eine neue Folge“ der Strich-Reihe. **Diese Bitte ist die
  Bestellung:** schreiben und gleich bestellen, ohne Rückfrage nach dem Preis.
- Will der Betreiber nur Ideen, einen Entwurf oder ein Konzept, schreib die Seite und bestelle nicht.
- Nicht für ein gewöhnliches Reel mit Bildern oder Sprecher: das ist die Fähigkeit `kurzvideo-konzept`.

## Ablauf

1. **Frühere Folgen ansehen.** `file-list` auf `knowledge/Konzepte/Strich/` (fehlt der Ordner, mit `file-mkdir`
   anlegen). Lies die letzten zwei oder drei Folgen: Ihre Witze kommen nicht noch einmal, die Folgennummer zählt weiter.
2. **Sketche schreiben** nach den Regeln der Reihe.
3. **Seite schreiben** aus der Vorlage unten, mit `file-writeText`, als neue Datei. Nie eine frühere Folge überschreiben.
4. **Bestellen** (Abschnitt „Übergabe“).
5. **Ein Satz an den Betreiber:** was bestellt ist, mit Pfad.

## Regeln der Reihe

1. **Fünf bis sieben Sketche**, jeder mit drei bis fünf gesprochenen Zeilen.
2. **Jeder Satz hat höchstens sechs Wörter.** Kurz, trocken, so wie man spricht.
3. **Jeder Sketch zeigt, wie sinnlos soziale Medien sind:** Zahlen ohne Menschen, Fotos statt Essen, live statt Hilfe.
   Die Pointe steht in der letzten oder vorletzten Zeile.
4. **Ein Gag kehrt wieder:** Die Figur der Art `erster` springt ins Bild und ruft „Erster!“, in zwei bis vier Sketchen,
   am Schluss immer.
5. **Eigene Figuren und eigene Witze.** Nichts aus Reihen, Filmen oder Videos anderer: keine Figuren, keine Sprüche, keine
   nachgebauten Szenen.
6. **Keine echten Menschen, Marken oder Parteien** mit Namen, auch nicht verfremdet. Sag „die App“, „das Video“.
7. **Keine sexuelle Gewalt**, auch nicht angedeutet.
8. **Kinder sind nie Opfer.** Die Figur der Art `kind` darf fragen und klüger sein als die Großen; ihr passiert nichts.
9. Gelacht wird über das Verhalten, nie über Herkunft, Glauben, Körper oder Krankheit.

Verlangt der Betreiber etwas gegen die Regeln 5 bis 9, sag in einem Satz, was nicht geht, und schlag einen anderen
Sketch vor.

## Harte Regeln

1. **Ort:** `knowledge/Konzepte/Strich/<Name>.html`, kurzer deutscher Name ohne Schrägstrich. **Nie** unter
   `knowledge/Kanal/`.
2. **Eine Datei**, nichts aus dem Netz, nur Inline-`<script>` und Inline-`<style>`.
3. **Die Datei nicht selbst öffnen**, kein `app-navigation`. **Kein HTML in den Chat.**

## Datenblock

Der Datenblock steht direkt nach `<title>` und ist gültiges JSON:
`{"art": "konzept", "bezuege": [], "strich": {…}}`. `bezuege` nennt benutzte Notizen als `[[<Ordner>/<Notiz>]]`. Der Block
hat höchstens 20.000 Zeichen. Unbekannte Schlüssel sind ein Fehler. Das Objekt `strich`:

- `titel`: Kopfzeile im Film, 3 bis 40 Zeichen, etwa `SINNLOS  ·  FOLGE 4`. `thema`: worum es geht, 3 bis 300 Zeichen.
- `rollen`: 1 bis 6 Figuren. Der Name hat 2 bis 12 Großbuchstaben oder Ziffern. Je Figur `art`, `farbe` (`[r, g, b]`, dunkel und
  kräftig, der Hintergrund ist Papier), freiwillig `ton` (Halbtöne, -8 bis 12) und `tempo` (0,7 bis 1,3).
  - `art`: `tim` (die Hauptfigur, immer am Handy), `uwe` (Mütze, fragt trocken nach), `lisa` (Zopf), `arzt`
    (Stirnspiegel), `kind` (klein), `erster` (höchstens einmal, nur für „Erster!“).
- `sketche`: Liste. Je Sketch:
  - `szene` (freiwillig): `tisch` (Esstisch), `grab` (Grabstein), `meteor` (Himmel mit Meteor), `mine` (Fels rechts,
    Figuren links von 700), `arena` (Zaun mit Publikum). Ohne Angabe leeres Papier.
  - `figuren`: 1 bis 3 Figuren mit `x` (Platz, 120 links bis 960 rechts, mindestens 350 Abstand) und freiwillig `pose`.
    Die Figur `erster` steht nie hier, sie springt von selbst ins Bild.
  - `ablauf`: höchstens 12 Einträge. Jeder hat genau eines davon: `wer` mit `text` (gesprochen) · `tafel` mit `dauer`
    (Zwischentitel, bis 3 Zeilen zu 18 Zeichen) · `stille` in Sekunden (0,1 bis 3) · `knall` mit `dauer` (ein Wort bis 8
    Zeichen; danach spricht nur noch `erster`).
  - Dazu freiwillig in jedem Eintrag: `posen`, `x` und `blick` (-1 links, 1 rechts) je Figur, `pause` davor (0 bis 2),
    `sfx` und `sfx_ende` (`plopp`, `klick`, `bumm`). `halten` am Sketch: Sekunden am Ende (0 bis 2).
  - `pose`: `normal`, `jubel`, `zeigen`, `hoch`, `handy`, `selfie`, `foto`, `foto_runter`, `foto_hoch`, `schulter`, `tot`,
    `hacken`.
  - An Rolle oder Figur freiwillig `hut` (`helm`, `spitzhut`) und `waffe` (`schwert`, `stab`, `hacke`).
- **Sketch im Online-Spiel:** `"spiel": true` am Sketch gibt Kulisse, Namensschild mit Lebensbalken, Knopfleiste und Chat.
  Nur dort: `leben` (je Figur 0 bis 1, am Sketch oder im Eintrag), `chat` (am Sketch eine Liste mit höchstens 4 Zeilen, im
  Eintrag eine Zeile; je höchstens 48 Zeichen, etwa `[System] Tim ist gestorben.`), im Eintrag `schweb` (je Figur ein Wort bis
  10 Zeichen, etwa `-9999`). An der Rolle `schild`, bis 18 Zeichen (`Tim · Stufe 60`). **Es ist ein erfundenes Spiel:** kein
  Name, keine Figuren und keine Bilder eines echten Spiels, auch nicht in `chat` und `schild`.
- `schluss`: die Schlusstafel, Zeilen mit `\n` getrennt: `gross` (3 Zeilen zu 26 Zeichen, `{s}` wird zur Zahl der
  Sekunden), `danach` (2 zu 24), `frage` (3 zu 30), `klein` (3 zu 40). `marke` weglassen: Die Werkbank setzt sie ein.

**Text zum Sprechen:** je `text` höchstens 80 Zeichen, jeder Satz beginnt groß und endet auf `.`, `!`, `?` oder `…`. Keine
Klammern, keine Anführungszeichen, keine Abkürzungen, Zahlen vor einem Punkt ausschreiben. **Alle `text` zusammen
höchstens 600 Zeichen**; ziel auf 350 bis 450.

## Vorlage

Ersetze den Datenblock vollständig, den Titel an beiden Stellen (`<title>` und `<h1>`) und die Zusammenfassung. Der Rest
bleibt wörtlich. Das Beispiel ist gültig, seine Witze sind verbraucht.

```html
<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Strich-Reel: Alles fürs Video</title>
<script type="application/json" id="rowboat-konzept">
{
  "art": "konzept",
  "bezuege": [],
  "strich": {
    "titel": "SINNLOS  ·  MUSTER",
    "thema": "Alles wird gefilmt, niemand schaut zu",
    "rollen": {
      "TIM": { "art": "tim", "farbe": [24, 24, 28], "ton": 3 },
      "UWE": { "art": "uwe", "farbe": [30, 84, 176], "ton": -1 },
      "LISA": { "art": "lisa", "farbe": [196, 40, 124], "ton": 2 },
      "ARZT": { "art": "arzt", "farbe": [16, 132, 92], "tempo": 0.95 },
      "ERSTER": { "art": "erster", "farbe": [212, 30, 30], "ton": 9, "tempo": 1.08 }
    },
    "sketche": [
      { "figuren": { "TIM": { "x": 320, "pose": "handy" }, "UWE": { "x": 770 } },
        "ablauf": [
          { "wer": "TIM", "text": "Mein Video hat drei Aufrufe!", "posen": { "TIM": "jubel" } },
          { "wer": "UWE", "text": "Wer hat es gesehen?", "posen": { "TIM": "normal" } },
          { "wer": "TIM", "text": "Ich. Drei Mal.", "pause": 0.3 },
          { "wer": "ERSTER", "text": "Erster!", "sfx": "plopp" }
        ] },
      { "szene": "tisch",
        "figuren": { "TIM": { "x": 260 }, "LISA": { "x": 900 } },
        "ablauf": [
          { "wer": "LISA", "text": "Die Suppe wird kalt.", "posen": { "LISA": "zeigen" } },
          { "wer": "TIM", "text": "Erst das Foto.", "posen": { "TIM": "foto_runter", "LISA": "normal" }, "sfx_ende": "klick" },
          { "tafel": "Zwei Stunden\nspäter.", "dauer": 0.85 },
          { "wer": "LISA", "text": "Jetzt ist sie Eis." },
          { "wer": "TIM", "text": "Super. Eis läuft besser.", "posen": { "TIM": "jubel", "LISA": "schulter" } }
        ] },
      { "figuren": { "TIM": { "x": 320, "pose": "handy" }, "ARZT": { "x": 820 } },
        "ablauf": [
          { "wer": "ARZT", "text": "Was tut Ihnen weh?" },
          { "wer": "TIM", "text": "Der Daumen." },
          { "wer": "ARZT", "text": "Dann legen Sie das Handy weg.", "posen": { "ARZT": "zeigen" } },
          { "wer": "TIM", "text": "Und wer wischt dann?", "pause": 0.3 }
        ] },
      { "szene": "grab",
        "figuren": { "UWE": { "x": 240 }, "LISA": { "x": 860 } },
        "ablauf": [
          { "wer": "UWE", "text": "Er war immer online." },
          { "wer": "LISA", "text": "Und jetzt?" },
          { "wer": "UWE", "text": "Kein Netz.", "pause": 0.4, "posen": { "UWE": "schulter" } }
        ] },
      { "szene": "meteor",
        "figuren": { "LISA": { "x": 300 }, "UWE": { "x": 740 } },
        "ablauf": [
          { "wer": "LISA", "text": "Da kommt ein Meteor!", "posen": { "LISA": "hoch" } },
          { "wer": "UWE", "text": "Warte. Ich gehe live.", "posen": { "UWE": "foto_hoch" } },
          { "wer": "LISA", "text": "Und wer schaut zu?" },
          { "knall": "BUMM", "dauer": 0.7, "sfx": "bumm" },
          { "wer": "ERSTER", "text": "Erster!", "pause": 0.35, "sfx": "plopp" }
        ] }
    ],
    "schluss": {
      "gross": "Das waren {s} Sekunden\ndeines Lebens.",
      "danach": "Gern geschehen.",
      "frage": "Was wolltest du\neigentlich gerade tun?",
      "klein": "Schreib es in die Kommentare.\nLiest auch keiner."
    }
  }
}
</script>
<style>
:root { --akzent: #b4231f; --flaeche: #f8f5ee; --karte: #ffffff; --text: #1c1b1a; --leise: #625d57; --rand: #ddd6ca; }
@media (prefers-color-scheme: dark) {
  :root { --akzent: #f08a84; --flaeche: #181614; --karte: #22201d; --text: #ece8e1; --leise: #aaa39a; --rand: #3a3631; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--flaeche); color: var(--text); font: 16px/1.5 system-ui, "Segoe UI", sans-serif; }
main { max-width: 46rem; margin: 0 auto; padding: 1.25rem 1rem 3rem; }
h1 { font-size: 1.5rem; line-height: 1.2; margin: 0 0 .5rem; overflow-wrap: anywhere; }
h2 { font-size: 1rem; margin: 0 0 .4rem; color: var(--akzent); }
.leise { color: var(--leise); }
.karte { background: var(--karte); border: 1px solid var(--rand); border-radius: .5rem; padding: .75rem 1rem; margin: .75rem 0; }
.karte p { margin: .2rem 0; overflow-wrap: anywhere; }
.wer { font-weight: 700; }
</style>
</head>
<body>
<main>
<h1>Strich-Reel: Alles fürs Video</h1>
<p id="zusammenfassung">Strich-Reel in fünf Sketchen: Alles wird gefilmt, niemand schaut zu.</p>
<div id="inhalt"></div>
</main>
<script>
(function () {
  var ziel = document.getElementById('inhalt');
  function el(eltern, tag, klasse, text) {
    var n = document.createElement(tag);
    if (klasse) n.className = klasse;
    if (text != null) n.textContent = String(text);
    return eltern.appendChild(n);
  }
  function zeichne(s) {
    var zeichen = 0;
    var kopf = el(ziel, 'p', 'leise', '');
    s.sketche.forEach(function (sk, i) {
      var karte = el(ziel, 'section', 'karte');
      el(karte, 'h2', null, 'Sketch ' + (i + 1) + (sk.szene ? ' · ' + sk.szene : ''));
      sk.ablauf.forEach(function (e) {
        if (e.wer) {
          var p = el(karte, 'p');
          el(p, 'span', 'wer', e.wer + ': ');
          p.appendChild(document.createTextNode(e.text));
          zeichen += e.text.length;
        } else if (e.tafel || e.knall) {
          el(karte, 'p', 'leise', (e.tafel ? 'Tafel: ' : 'Knall: ') + (e.tafel || e.knall).replace(/\n/g, ' '));
        }
      });
    });
    var ende = el(ziel, 'section', 'karte');
    el(ende, 'h2', null, 'Schlusstafel');
    ['gross', 'danach', 'frage', 'klein'].forEach(function (k) {
      el(ende, 'p', null, s.schluss[k].replace(/\n/g, ' '));
    });
    kopf.textContent = s.titel + ' · ' + s.sketche.length + ' Sketche · ' + zeichen + ' Zeichen Text';
  }
  try {
    zeichne(JSON.parse(document.getElementById('rowboat-konzept').textContent).strich);
  } catch (e) {
    ziel.textContent = '';
    el(ziel, 'p', 'karte', 'Der Datenblock lässt sich nicht zeichnen. Bitte prüfen.');
  }
})();
</script>
</body>
</html>
```

## Übergabe

`executeMcpTool({serverName: "rowboat-auftraege", toolName: "strich_auftrag_aus_konzept", arguments: {pfad: "knowledge/Konzepte/Strich/<Name>.html"}})`

- `marke` (Kurzname) nur dazu, wenn der Betreiber sie im Gespräch nennt.
- `angelegt`: „Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing.“ Dazu `marke` und
  `link`, falls da. Ist das Video fertig, erscheint in der Seite von selbst der Knopf „Video ansehen“.
- `fehler` zur Form (nennt einen Sketch, eine Rolle, ein Feld oder die Zahl der Zeichen): Es ist nichts bestellt.
  Verbessere die Stelle mit `file-editText` und bestelle noch einmal, höchstens zweimal.
- Jeder andere `fehler` (Tageslimit, noch nicht eingeschaltet, läuft schon, unklar): Satz und `link` weitergeben, **nicht noch
  einmal rufen**. Ist der Ausgang unklar, erst in Marketing → Lange Videos nachsehen.
- Veröffentlicht wird damit nichts. Das gibt der Betreiber später selbst frei.

## Ändern

- Vor dem Bestellen: gezielt mit `file-editText`, nur im Datenblock.
- Nach dem Bestellen ändert die Seite am Video nichts mehr. Will der Betreiber andere Witze, schreib eine neue Seite und
  bestelle sie; Stimme und Tageslimit zählen dann neu. Sag das in einem Satz dazu.

## Vor dem Bestellen

- [ ] Fünf bis sieben Sketche, je drei bis fünf gesprochene Zeilen, kein Satz über sechs Wörter.
- [ ] Alle `text` zusammen gezählt: höchstens 600 Zeichen.
- [ ] „Erster!“ kehrt wieder und steht am Schluss.
- [ ] Kein echter Name, keine Marke, nichts Abgeschautes, kein Kind als Opfer, kein echtes Spiel.
- [ ] Jeder Name in `wer`, `figuren`, `posen`, `x` und `blick` steht in `rollen`; Datenblock ist gültiges JSON.
- [ ] Neue Datei unter `knowledge/Konzepte/Strich/`, Titel zweimal gleich.

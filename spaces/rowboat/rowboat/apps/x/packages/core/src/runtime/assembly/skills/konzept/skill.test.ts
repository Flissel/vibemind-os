import { describe, expect, it } from 'vitest';
import skill from './skill.js';

describe('Fähigkeit konzept: Übergabe an die Werkbank (Auftrag sofort, Link nach Marketing)', () => {
  const abschnitt = skill.slice(skill.indexOf('## Handing over to the Werkbank'));

  it('hat den Abschnitt (Überschrift mit dem deutschen Namen)', () => {
    expect(skill).toContain('## Handing over to the Werkbank (Übergabe an die Werkbank)');
  });

  it('übergibt nur auf ausdrücklichen Wunsch und sagt, dass der Auftrag sofort entsteht', () => {
    expect(abschnitt).toMatch(/only when the user explicitly asks/i);
    expect(abschnitt).toContain('The order is created right away; the Werkbank builds a first video on its own.');
    expect(abschnitt).not.toContain('PREPARED');
    expect(abschnitt).not.toMatch(/It does not create an order/);
  });

  it('nennt das Werkzeug mit genau einem Parameter pfad und die zwei Antwortformen', () => {
    expect(abschnitt).toContain('rowboat-auftraege:video_auftrag_aus_konzept');
    expect(abschnitt).toMatch(/ONE parameter: the concept path in \`pfad\`/);
    expect(abschnitt).toContain(
      '{ "status": "angelegt", "auftrag": "<8 hex>", "marke"?: "<short name>", "hinweis"?: "<sentence>", "link"?: "<URL>" }',
    );
    expect(abschnitt).toContain('{ "fehler": "<sentence>" }');
  });

  it('Schritt 5: die Marke setzt die App, der Agent nennt marke und hinweis aus dem Ergebnis', () => {
    const schritt5 = abschnitt.slice(abschnitt.indexOf('\n5. '), abschnitt.indexOf('\n6. '));
    expect(schritt5).toMatch(/Never put `marke` into the arguments yourself/);
    expect(schritt5).toMatch(/the app sets it/);
    expect(schritt5).toMatch(/name the brand from the result's `marke`/);
    expect(schritt5).toMatch(/`hinweis`[^.]*word for word/);
    // der Aufruf selbst bleibt bei genau einem Argument
    expect(abschnitt).toContain('"arguments": { "pfad": "knowledge/Konzepte/<Name>.html" }');
    expect(abschnitt).not.toMatch(/"arguments": \{[^}]*"marke"/);
  });

  it('nennt den Weg zum Werkzeug: MCP-Fähigkeit, Ausführungswerkzeug, Server, Werkzeug, Argument', () => {
    expect(abschnitt).toMatch(/NOT one of your attached tools/);
    expect(abschnitt).toContain('loadSkill');
    expect(abschnitt).toContain('mcp-integration');
    expect(abschnitt).toContain('executeMcpTool');
    expect(abschnitt).toContain('"serverName": "rowboat-auftraege"');
    expect(abschnitt).toContain('"toolName": "video_auftrag_aus_konzept"');
    expect(abschnitt).toContain('"arguments": { "pfad": "knowledge/Konzepte/<Name>.html" }');
    expect(abschnitt).toContain('listMcpTools');
    expect(abschnitt).toMatch(/not listed there, tell the user so[^.]*do not claim a handover/);
  });

  it('negativ: kein stand, keine Ja-Abfrage der App, kein Wiederholen', () => {
    expect(abschnitt).not.toMatch(/\bstand\b/);
    expect(abschnitt).not.toMatch(/asks the user for a yes/i);
    expect(abschnitt).not.toMatch(/the app (fills|asks)/i);
    expect(abschnitt).not.toMatch(/\b(retry it|try again|call it again|call again)\b/i);
    expect(abschnitt).toMatch(/never retry on your own/);
    expect(abschnitt).toMatch(/never try another way to reach the service/);
  });

  it('nach angelegt: Nutzer informieren mit dem deutschen Satz, Link nur wenn vorhanden, keine Bestätigung in Sales', () => {
    expect(abschnitt).toMatch(/On \`angelegt\`, tell the user in their language/);
    expect(abschnitt).toContain(
      '(German: "Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing.")',
    );
    expect(abschnitt).toMatch(/On \`angelegt\`[^\n]*give the link if there is one/);
    expect(abschnitt).not.toMatch(/confirm it on the Sales page/);
    expect(skill).not.toContain('PREPARED');
  });

  it('übergangsweise: die alte Antwort vorbereitet behauptet keinen Auftrag', () => {
    expect(abschnitt).toMatch(/older Sales may still answer[^\n]*"status": "vorbereitet"/);
    expect(abschnitt).toMatch(/older Sales[^\n]*do not say that an order exists/);
  });

  it('schreibt direkt nach dem Werkzeugaufruf nichts in video.auftrag', () => {
    expect(abschnitt).toMatch(/Do not write anything into \`video\.auftrag\` at this point/);
    // die einzige Schreibanweisung hängt an der Nummer, die der Nutzer nennt
    expect(abschnitt).toMatch(/Only if the user later tells you the order number \(exactly 8 lowercase hex characters\) and asks you to/);
    expect(abschnitt).toContain('file-editText');
    expect(abschnitt).not.toMatch(/After success/i);
    expect(abschnitt).not.toMatch(/first tell the user the order number/);
  });

  it('fehler, Zeitüberschreitung, fehlendes Werkzeug: nichts behaupten, Link beim Doppelschutz', () => {
    expect(abschnitt).toMatch(/On \`fehler\`, show the user the sentence, and give the link if there is one/);
    expect(abschnitt).toMatch(/not available, say so/);
    expect(abschnitt).toMatch(/times out[^.]*result is unknown/);
    expect(abschnitt).toMatch(/never claim a handover happened/);
  });

  it('unklare Antwort gilt als unbekannt: nichts behaupten, auf die Werkbank in Marketing verweisen', () => {
    expect(abschnitt).toMatch(/neither \`\{ "status": "angelegt"[^}]*\}\` nor \`\{ "fehler" \}\`/);
    expect(abschnitt).not.toMatch(/without a usable link/);
    expect(abschnitt).toMatch(/say the result is unclear/);
    expect(abschnitt).toMatch(/do not claim an order was created/);
    expect(abschnitt).toMatch(/look at the Werkbank in Marketing/);
  });

  it('ohne URL kein Link-Versprechen: Ort in Worten nennen (Werkbank in Marketing, nicht Sales)', () => {
    expect(abschnitt).toMatch(/do not promise a link/);
    expect(abschnitt).toContain('"die Werkbank in Marketing (Marketing → Lange Videos)"');
    expect(abschnitt).not.toContain('Werkbank-Seite in Sales');
  });

  it('keine Umwege: Sales oder Marketing nie selbst öffnen, nichts mehr zu bestätigen', () => {
    expect(abschnitt).toMatch(/Never open Sales or Marketing yourself/);
    expect(abschnitt).toMatch(/no browser tool, no other route/);
    expect(abschnitt).not.toMatch(/confirming is the user's act/);
  });

  it('Datenschutz-Absatz: bis zur Entscheidung das Werkzeug nicht aufrufen', () => {
    expect(abschnitt).toMatch(/do not call the tool until the user has decided/);
    expect(abschnitt).not.toMatch(/do not prepare a handover/);
    expect(abschnitt).not.toMatch(/do not hand over until/);
  });

  it('weist auf einen vorhandenen Auftrag hin, bevor erneut übergeben wird', () => {
    expect(abschnitt).toMatch(/already has an order[\s\S]*BEFORE handing it over again/);
  });

  it('verbietet Namen, Kontaktdaten und Kundendetails, die der Nutzer nicht genannt hat, und stilles Ändern', () => {
    expect(abschnitt).toMatch(/Never WRITE names, contact data or customer details[^.]*unless the user gave them/);
    expect(abschnitt).toMatch(/ask before changing anything/);
    expect(abschnitt).not.toMatch(/remove any you find/);
  });

  it('Übergabe Schritt 1: prüfen beim Lesen ohne Befehl, das Werkzeug prüft selbst', () => {
    const schritt1 = abschnitt.slice(abschnitt.indexOf('\n1. '), abschnitt.indexOf('\n2. '));
    expect(schritt1).toContain('file-readText');
    expect(schritt1).toMatch(/without any command/);
    expect(schritt1).toMatch(/reads and checks the file itself/);
    expect(schritt1).toMatch(/\`fehler\` sentence/);
    expect(schritt1).not.toMatch(/^1\. Make sure the concept is a valid video concept/m);
  });

  it('beschreibt das Format von auftrag in den Grenzen', () => {
    expect(skill).not.toMatch(/always \`null\`/);
    expect(skill).toMatch(/\`auftrag\` is \`null\` or exactly 8 lowercase hex characters/);
  });
});

describe('Fähigkeit konzept: Übergabe ohne Suche und ohne Hängen (offene Bitte um ein Video)', () => {
  const abschnitt = skill.slice(
    skill.indexOf('## Handing over to the Werkbank'),
    skill.indexOf('## Before you finish'),
  );
  const liste = skill.slice(skill.indexOf('## Before you finish'));

  it('Auslöser: jede Bitte um ein Video oder Erklärvideo aus einem Konzept zählt als ausdrücklicher Wunsch', () => {
    expect(abschnitt).toMatch(
      /Every request to turn a concept into a video or an explainer video \(Erklärvideo\), or to give it to the Werkbank, counts as such an explicit request/,
    );
    expect(abschnitt).toContain('"Lass eines der Konzepte als Erklärvideo erzeugen"');
    expect(abschnitt).toContain('"Mach aus dem Konzept X ein Video"');
    expect(abschnitt).toContain('"Gib das Konzept an die Werkbank"');
    // ohne solche Bitte bleibt es verboten
    expect(abschnitt).toMatch(/Without such a request, never offer it/);
    expect(abschnitt).toMatch(/never hand a concept over on your own initiative/);
    expect(abschnitt).not.toMatch(/\(for example "Gib das Konzept an die Werkbank"\)/);
  });

  it('Weg: nur executeMcpTool an rowboat-auftraege/video_auftrag_aus_konzept, nie im Dateisystem suchen', () => {
    expect(abschnitt).toMatch(
      /The only way is the call through \`executeMcpTool\` to \`rowboat-auftraege\` \/ \`video_auftrag_aus_konzept\`/,
    );
    expect(abschnitt).toMatch(
      /Never search the settings, the \`config\/\` folder, \`mcp\.json\` or anywhere else in the file system for "Werkbank" or for the tool/,
    );
    expect(abschnitt).toMatch(/no \`file-grep\`, \`file-list\`, \`file-glob\` or \`executeCommand\` for that/);
    expect(abschnitt).toMatch(/need the user's approval by hand and stop the run/);
  });

  it('Welches Konzept: eindeutig → Pfad; unklar → eine Frage, Auflisten erlaubt, nie selbst wählen', () => {
    expect(abschnitt).toMatch(/If the user names the concept unambiguously, use \`knowledge\/Konzepte\/<Name>\.html\`/);
    expect(abschnitt).toMatch(/If it is unclear \(for example "eines der Konzepte"\), ask ONE question for the name/);
    expect(abschnitt).toMatch(/you may list \`knowledge\/Konzepte\/\` with \`file-list\` and offer the names/);
    expect(abschnitt).toMatch(/Never pick one yourself/);
  });

  it('Hinweis vor dem Aufruf: ein Satz, wortgleich deutsch, dann direkt aufrufen ohne auf ein Ja zu warten', () => {
    expect(abschnitt).toContain(
      '(German: "Das Konzept geht ohne weiteren Bestätigungsschritt direkt an die Werkbank und löst sofort ein kostenpflichtiges Video aus.")',
    );
    // genau eine Zeile trägt Hinweis und "direkt aufrufen": ein späteres "erst auf Ja warten" ist eine Zeile
    const zeilen = abschnitt.split('\n').filter((z) => z.includes('Das Konzept geht ohne weiteren Bestätigungsschritt'));
    expect(zeilen).toHaveLength(1);
    expect(zeilen[0]).toMatch(/Before the call, tell the user in ONE sentence/);
    expect(zeilen[0]).toMatch(/Then make the call right away; do not wait for a yes\./);
    // der Hinweis steht vor dem Aufruf
    expect(abschnitt.indexOf('Das Konzept geht ohne weiteren')).toBeLessThan(abschnitt.indexOf('"toolName": "video_auftrag_aus_konzept"'));
  });

  it('video.auftrag bleibt unberührt nach dem Aufruf', () => {
    expect(abschnitt).toMatch(/Do not write anything into \`video\.auftrag\` at this point/);
  });

  it('Checkliste nennt Auslöser, Konzeptwahl, Hinweis-Satz und das Suchverbot', () => {
    expect(liste).toMatch(
      /- \[ \] Video request: any request for a video or Erklärvideo from a concept counts as explicit; unclear concept → one question for the name, never pick one yourself; one sentence that it goes straight to the Werkbank and starts a paid video, then call \`executeMcpTool\` right away; never search settings, \`config\/\` or \`mcp\.json\` for the Werkbank\./,
    );
  });
});

describe('Fähigkeit konzept: keine Shell-Befehle auf Konzepten (Freigabe hält den Lauf an)', () => {
  it('nennt die Regel ausdrücklich: nie executeCommand unter knowledge/Konzepte/, nur Datei-Werkzeuge', () => {
    expect(skill).toContain('Never use `executeCommand` on anything under `knowledge/Konzepte/`');
    expect(skill).toMatch(/not to read, not to check, not to clean up/);
    expect(skill).toMatch(/Use only \`file-readText\` and \`file-editText\`/);
    expect(skill).toMatch(/needs the user's approval every time and stops the run/);
  });

  it('verbietet Hilfsdateien wie tmp-Skripte für Konzepte', () => {
    expect(skill).toMatch(/Do not create helper files[^.]*\`tmp\/…\`/);
  });

  it('Prüfen nach einer Änderung: jede Zeile zu "valid JSON" verlangt file-readText, kein Skript', () => {
    const start = skill.indexOf('## Changing a concept');
    const ende = skill.indexOf('## Handing over to the Werkbank');
    expect(start).toBeGreaterThan(-1);
    expect(ende).toBeGreaterThan(start);
    const abschnitt = skill.slice(start, ende);
    const pruefZeilen = abschnitt.split('\n').filter((z) => /valid JSON/.test(z));
    expect(pruefZeilen.length).toBeGreaterThan(0);
    for (const zeile of pruefZeilen) {
      expect(zeile).toContain('file-readText');
      expect(zeile).toMatch(/no script|no command/i);
    }
    expect(skill).not.toContain('After an edit, check the data block is still valid JSON and the limits above still hold.');
  });

  it('Checkliste „Before you finish“ enthält: kein executeCommand auf Konzepte', () => {
    const liste = skill.slice(skill.indexOf('## Before you finish'));
    expect(liste).toMatch(/- \[ \] No \`executeCommand\` on concepts/);
  });

  it('Kasten und Bezug des fertigen Videos bleiben beim Ändern unangetastet', () => {
    const start = skill.indexOf('## Changing a concept');
    const ende = skill.indexOf('\n## ', start + 1);
    const aendern = skill.slice(start, ende);
    expect(aendern).toContain(
      '- Never remove or change the element `id="rowboat-video-rueckweg"` or a `bezuege` entry ending in ` – Video]]`; they are written by the Werkbank.',
    );
  });
});

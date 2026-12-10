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
    expect(abschnitt).toContain('{ "status": "angelegt", "auftrag": "<8 hex>", "link"?: "<URL>" }');
    expect(abschnitt).toContain('{ "fehler": "<sentence>" }');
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

  it('Datenschutz-Absatz: bis zur Entscheidung nicht vorbereiten', () => {
    expect(abschnitt).toMatch(/do not prepare a handover until the user has decided/);
    expect(abschnitt).not.toMatch(/do not hand over until/);
  });

  it('weist auf einen vorhandenen Auftrag hin, bevor erneut vorbereitet wird', () => {
    expect(abschnitt).toMatch(/already has an order[\s\S]*BEFORE handing it over again/);
  });

  it('verbietet Namen, Kontaktdaten und Kundendetails, die der Nutzer nicht genannt hat, und stilles Ändern', () => {
    expect(abschnitt).toMatch(/Never WRITE names, contact data or customer details[^.]*unless the user gave them/);
    expect(abschnitt).toMatch(/ask before changing anything/);
    expect(abschnitt).not.toMatch(/remove any you find/);
  });

  it('beschreibt das Format von auftrag in den Grenzen', () => {
    expect(skill).not.toMatch(/always \`null\`/);
    expect(skill).toMatch(/\`auftrag\` is \`null\` or exactly 8 lowercase hex characters/);
  });
});

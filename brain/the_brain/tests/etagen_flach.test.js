// Die zwei flachen Stufen der Etagen-Ansicht (web/static/etagen/etagen-flach.js) als HTML-Text.
// Lauf: node --test <diese Datei>. Alle Saetze und Namen sind erfunden.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const STATISCH = path.join(__dirname, '..', 'web', 'static', 'etagen');
const L = require(path.join(STATISCH, 'etagen-logik.js'));
const F = require(path.join(STATISCH, 'etagen-flach.js'));

const GEMESSEN = { trace_id: 'a0000001', ts: 100, reiter: 'ideas', text: 'erfundener Satz eins', weg: 'plan-executor',
  stufe: 'planer', etage: 'planung', ausgang: 'fehler', ok: false, dauer_ms: 2300, bereich: 'sales',
  bereich_quelle: 'schritte', faehigkeit: 'mail_entwurf', schritte: 2,
  stufen_etage: ['eingang', 'muster', 'einordnung', 'planung', 'ausfuehrung', 'pruefung', 'ergebnis'],
  stufen_station: ['ideas', 'kein-treffer', 'sales_kontakt', 'planer', 'mail_entwurf', 'validator-stopp', 'sales'],
  stufen_ms: [3, 1, 240, 900, 950, -1, -1], urteil: '', soll_bereich: '',
  wusste: null, eingabe_art: null, kontext_hinweise: null,
  rueckmeldung: 'erfundene Rückmeldung an den Nutzer', rueckmeldung_laenge: 35, plan_id: 'plan_abcdef12',
  hop_anzahl: 2, hop_ms: 1300 };
const OHNE_PROTOKOLL = Object.assign({}, GEMESSEN, { trace_id: 'a0000002', stufen_etage: [], stufen_station: [], stufen_ms: [] });
const zeile = (mehr) => Object.assign({}, GEMESSEN, mehr);
const gruppe = zeilen => L.buendeln(L.befehleAusZeilen({ zeilen }))[0];
const satzZeile = html => { const z = html.slice(html.indexOf('data-b="')); return z.slice(0, z.indexOf('</tr>')); };

test('Weg-Zeilen: immer acht Zellen in der Reihenfolge der Etagen', () => {
  const w = L.wegZeilen(gruppe([GEMESSEN]));
  assert.deepEqual(w.kopf.map(z => z.etage), L.ETAGEN.map(e => e.id));
  assert.deepEqual(w.zeilen[0].zellen.map(z => z.etage), L.ETAGEN.map(e => e.id));
  assert.equal(w.zeilen[0].zellen.find(z => z.etage === 'gespraech').da, false);
  assert.equal(w.zeilen[0].befehl.spur, 'a0000001');
});

test('Weg-Zeilen: Anteil an der laengsten gemessenen Stufe des ganzen Wegs', () => {
  const w = L.wegZeilen(gruppe([GEMESSEN, zeile({ trace_id: 'a0000003', stufen_ms: [3, 1, 240, 900, 1900, -1, -1] })]));
  const ausf = n => w.zeilen[n].zellen.find(z => z.etage === 'ausfuehrung');
  assert.deepEqual([ausf(0).anteil, ausf(1).anteil].sort(), [0.5, 1]);
  const muster = w.zeilen[0].zellen.find(z => z.etage === 'muster');
  assert.equal(muster.ohneTreffer, true); assert.equal(muster.da, true);
  assert.equal(w.zeilen[0].zellen.find(z => z.etage === 'pruefung').ms, null);
  assert.equal(w.kopf.find(z => z.etage === 'ausfuehrung').ms, 1425);
});

test('Stufe 2: Kopf nennt Anzahl, Fenster, mittlere Dauer, Reiter, Bereich und Ausgang', () => {
  const html = F.weg(gruppe([GEMESSEN, zeile({ trace_id: 'a0000003' })]), { jetztS: 200, fensterName: 'letzte 7 Tage' });
  assert.match(html, /2 Sätze/); assert.match(html, /letzte 7 Tage/); assert.match(html, /im Mittel 2,3 s/);
  assert.match(html, /von ideas nach sales/); assert.match(html, /Ausgang: <span[^>]*>Fehler<\/span>/);
  assert.match(html, /data-zurueck/); assert.equal((html.match(/data-b="/g) || []).length, 2);
  assert.match(html, /im Mittel/);
});

test('Stufe 2: der Weg steht als Kette, nicht getroffene Etagen gedaempft', () => {
  const html = F.weg(gruppe([GEMESSEN]), { jetztS: 200 });
  assert.match(html, /etg-gedaempft[^>]*>3 Muster \(kein Treffer\)/);
  assert.match(html, /1 Satz/);
});

test('Stufe 2: alle acht Etagen sind Spalten, dazu das Urteil', () => {
  const html = F.weg(gruppe([GEMESSEN]), { jetztS: 200 });
  L.ETAGEN.forEach(e => assert.ok(html.includes('<th>' + e.name + '</th>'), e.name));
  assert.ok(html.includes('<th>Urteil</th>'));
});

test('Stufe 2: Balken je gemessener Etage, Pruefung als Wort, Ergebnis als Ausgang', () => {
  const z = satzZeile(F.weg(gruppe([GEMESSEN]), { jetztS: 200 }));
  assert.equal((z.match(/etg-balken/g) || []).length, 5);
  assert.match(z, /validator-stopp/); assert.match(z, />Fehler</);
  assert.match(z, /width:100%/); assert.match(z, /width:2%/);
});

test('Stufe 2: unter dem Satz Alter, Dauer, Faehigkeit und die Rueckmeldung', () => {
  const z = satzZeile(F.weg(gruppe([GEMESSEN]), { jetztS: 200 }));
  assert.match(z, /„erfundener Satz eins“/); assert.match(z, /vor 1 min · 2,3 s · mail_entwurf/);
  assert.match(z, /↩ „erfundene Rückmeldung an den Nutzer“/);
});

test('Stufe 2: lange Rueckmeldung wird auf 140 Zeichen gekuerzt', () => {
  const html = F.weg(gruppe([zeile({ rueckmeldung: 'a'.repeat(300), rueckmeldung_laenge: 300 })]), { jetztS: 200 });
  assert.ok(html.includes('a'.repeat(140) + '…')); assert.ok(!html.includes('a'.repeat(141)));
});

test('Stufe 2: fehlende Rueckmeldung und fehlender Satztext stehen als Wort da', () => {
  const html = F.weg(gruppe([zeile({ text: null, rueckmeldung: null, rueckmeldung_laenge: null })]), { jetztS: 200 });
  assert.match(html, /Satztext ausgeblendet/); assert.match(html, /Rückmeldung nicht gespeichert/);
});

test('Stufe 2: ausgeblendete Rueckmeldung heisst ausgeblendet, nicht fehlend', () => {
  const html = F.weg(gruppe([zeile({ text: null, rueckmeldung: null, rueckmeldung_laenge: 35 })]), { jetztS: 200 });
  assert.match(html, /Rückmeldung ausgeblendet \(35 Zeichen\)/); assert.ok(!/nicht gespeichert/.test(html));
});

test('Stufe 2: Satz ohne Protokoll hat keine Balken und sagt es', () => {
  const html = F.weg(gruppe([OHNE_PROTOKOLL]), { jetztS: 200 });
  assert.match(html, /ohne Messung je Stufe/); assert.ok(!/etg-balken/.test(satzZeile(html)));
});

test('Stufe 2: Urteil des Betreibers steht in der Zeile', () => {
  const z = satzZeile(F.weg(gruppe([zeile({ urteil: 'falsch', soll_bereich: 'ideas' })]), { jetztS: 200 }));
  assert.match(z, /falsch → ideas/);
  assert.match(satzZeile(F.weg(gruppe([zeile({ urteil: 'richtig' })]), { jetztS: 200 })), /richtig/);
});

test('Stufe 2: HTML im Satz und in der Rueckmeldung wird nicht ausgefuehrt', () => {
  const html = F.weg(gruppe([zeile({ text: '<img src=x onerror=alert(1)>', rueckmeldung: '<script>x</script>',
                                     faehigkeit: '<b>f</b>' })]), { jetztS: 200 });
  assert.ok(!html.includes('<img')); assert.ok(!html.includes('<script>')); assert.ok(!html.includes('<b>f</b>'));
  assert.ok(html.includes('&lt;img'));
});

test('Stufe 2: HTML in Kennungen (Reiter, Bereich, Station) wird nicht ausgefuehrt', () => {
  const html = F.weg(gruppe([zeile({ reiter: '<i>r</i>', bereich: '<u>b</u>',
    stufen_station: ['<i>r</i>', 'kein-treffer', '<s>k</s>', 'planer', 'mail_entwurf', 'validator-stopp', 'sales'] })]), { jetztS: 200 });
  assert.ok(!html.includes('<i>r</i>')); assert.ok(!html.includes('<u>b</u>')); assert.ok(!html.includes('<s>k</s>'));
});

test('Stufe 2: mehr als 200 Saetze zeigen 200 und den Rest als Knopf', () => {
  const viele = new Array(230).fill(0).map((_, i) => zeile({ trace_id: 'a' + String(1000000 + i), ts: 100 - i / 1000 }));
  const html = F.weg(gruppe(viele), { jetztS: 200 });
  assert.equal((html.match(/data-b="/g) || []).length, 200); assert.match(html, /data-mehr[^>]*>weitere 30 zeigen/);
  assert.equal((F.weg(gruppe(viele), { jetztS: 200, sichtbar: 400 }).match(/data-b="/g) || []).length, 230);
  assert.ok(!/data-mehr/.test(F.weg(gruppe(viele), { jetztS: 200, sichtbar: 400 })));
});

test('Stufe 2: ohne Gruppe ein ehrlicher Hinweis', () => {
  assert.match(F.weg(null, { jetztS: 200 }), /Dieser Weg ist in der Auswahl nicht mehr enthalten/);
});

// ── Stufe 3: ein Satz als Kette ──────────────────────────────────────────────────────────
const befehl = z => L.befehleAusZeilen({ zeilen: [z] })[0];
const BAUM = { zeile: GEMESSEN, plan: { id: 'plan_abcdef12', ok: false, hop_count: 2 }, bereichs_spur: null, schritte: [
  { step_id: 's1', capability: 'kontakt_suchen', target: 'mcp:x', ok: true, elapsed_s: 0.4, werkzeuge: [] },
  { step_id: 's2', capability: 'mail_entwurf', target: 'mcp:x', ok: false, elapsed_s: 0.9,
    werkzeuge: [{ tool: 'entwurf_schreiben', kind: 'mcp', mcp_server: 'x', elapsed_ms: 700, incomplete: true,
                  approval_status: 'requested', risk_level: 'heikel' }] }] };
const EINORDNUNG_FEHLER = zeile({ trace_id: 'a0000004', etage: 'einordnung', stufe: 'no-plan', weg: 'no-plan',
  plan_id: null, hop_anzahl: 0, hop_ms: null, faehigkeit: '', schritte: 0,
  stufen_etage: ['eingang', 'muster', 'einordnung', 'ergebnis'],
  stufen_station: ['ideas', 'kein-treffer', 'no-plan', 'fehler'], stufen_ms: [3, 1, 240, -1] });

test('Kette: Schritte stehen an der Stelle der Ausfuehrung, der erste gescheiterte ist die Fehlerstelle', () => {
  const k = L.satzKette(befehl(GEMESSEN), BAUM);
  assert.deepEqual(k.kaesten.map(x => x.art), ['etage', 'etage', 'etage', 'etage', 'schritt', 'schritt', 'etage', 'ergebnis']);
  assert.equal(k.kaesten[k.fehlerStelle].titel, 'mail_entwurf'); assert.equal(k.hinweis, '');
  assert.equal(k.kaesten[4].ms, 400); assert.equal(k.kaesten[4].unter, 'mcp:x'); assert.equal(k.kaesten[4].ok, true);
});

test('Kette: Etagen tragen Namen, Station und Dauer aus dem Weg', () => {
  const k = L.satzKette(befehl(GEMESSEN), BAUM).kaesten;
  assert.deepEqual([k[2].titel, k[2].unter, k[2].ms], ['4 Einordnung', 'sales_kontakt', 240]);
  assert.equal(k[1].ohneTreffer, true); assert.equal(k[7].titel, '8 Ergebnis');
});

test('Kette: Werkzeuge zeigen nur Gespeichertes, kein Erfolgszeichen', () => {
  const w = L.satzKette(befehl(GEMESSEN), BAUM).kaesten[5].werkzeuge[0];
  assert.equal(w.name, 'entwurf_schreiben'); assert.equal(w.ms, 700);
  assert.equal(w.zusatz, 'unvollständig · Freigabe: requested · Risiko: heikel'); assert.ok(!('ok' in w));
  const ohne = JSON.parse(JSON.stringify(BAUM));
  ohne.schritte[1].werkzeuge[0] = { tool: 't', elapsed_ms: null, incomplete: false, approval_status: 'none', risk_level: 'none' };
  assert.equal(L.satzKette(befehl(GEMESSEN), ohne).kaesten[5].werkzeuge[0].zusatz, '');
});

test('Kette: ohne Schritte im Baum bleibt der Kasten der Etage Ausfuehrung', () => {
  const k = L.satzKette(befehl(GEMESSEN), Object.assign({}, BAUM, { schritte: [] }));
  assert.deepEqual(k.kaesten.map(x => x.art), ['etage', 'etage', 'etage', 'etage', 'etage', 'etage', 'ergebnis']);
  assert.equal(k.kaesten[4].titel, '6 Ausführung');
});

test('Kette: Fehler ohne Schritte zeigt auf die entscheidende Etage', () => {
  const k = L.satzKette(befehl(EINORDNUNG_FEHLER), { zeile: EINORDNUNG_FEHLER, plan: null, schritte: [], bereichs_spur: null });
  assert.equal(k.kaesten[k.fehlerStelle].titel, '4 Einordnung');
});

test('Kette: Fehler ohne erkennbare Stelle sagt es', () => {
  const alleOk = Object.assign({}, BAUM, { schritte: BAUM.schritte.map(s => Object.assign({}, s, { ok: true })) });
  const k = L.satzKette(befehl(GEMESSEN), alleOk);
  assert.equal(k.fehlerStelle, null); assert.equal(k.hinweis, 'Stelle des Fehlers nicht gespeichert');
});

test('Kette: kein Fehler, keine Fehlerstelle und kein Hinweis', () => {
  const k = L.satzKette(befehl(zeile({ ausgang: 'erledigt', ok: true })), Object.assign({}, BAUM, { schritte: [] }));
  assert.equal(k.fehlerStelle, null); assert.equal(k.hinweis, '');
});

test('Kette: ohne Baum nur die Etagen und der Hinweis, keine geratene Fehlerstelle', () => {
  const k = L.satzKette(befehl(EINORDNUNG_FEHLER), null);
  assert.equal(k.hinweis, 'Schritte nicht geladen'); assert.equal(k.fehlerStelle, null);
  assert.ok(k.kaesten.every(x => x.art !== 'schritt'));
});

test('Stufe 3: Kopf, rote Stelle, Rueckmeldung im Wortlaut, Platz fuer den Bereich', () => {
  const html = F.satz(befehl(GEMESSEN), BAUM, { jetztS: 200 });
  assert.match(html, /data-zurueck[^>]*>← Weg/); assert.match(html, /„erfundener Satz eins“/);
  assert.match(html, /von ideas nach sales/); assert.match(html, /Ausgang: <span[^>]*>Fehler<\/span>/);
  assert.equal((html.match(/etg-rot/g) || []).length, 1);
  assert.match(html, /Rückmeldung an den Nutzer/); assert.match(html, /„erfundene Rückmeldung an den Nutzer“/);
  assert.match(html, /Was der Bereich daraus gemacht hat/); assert.match(html, /Der Bereich hat nichts zurückgemeldet\./);
});

test('Stufe 3: Schritte mit Erfolg und Dauer, Werkzeuge ohne Erfolgszeichen', () => {
  const html = F.satz(befehl(GEMESSEN), BAUM, { jetztS: 200 });
  assert.match(html, /kontakt_suchen[\s\S]*?✓/); assert.match(html, /mail_entwurf[\s\S]*?✗/);
  assert.match(html, /entwurf_schreiben · 700 ms · unvollständig · Freigabe: requested · Risiko: heikel/);
});

test('Stufe 3: gekuerzte Rueckmeldung nennt die echte Laenge', () => {
  const html = F.satz(befehl(zeile({ rueckmeldung: 'a'.repeat(600), rueckmeldung_laenge: 1500 })), BAUM, { jetztS: 200 });
  assert.match(html, /gekürzt, 1500 Zeichen insgesamt/); assert.ok(html.includes('a'.repeat(600)));
});

test('Stufe 3: fehlende Rueckmeldung steht als Wort da', () => {
  assert.match(F.satz(befehl(zeile({ rueckmeldung: null, rueckmeldung_laenge: null })), BAUM, { jetztS: 200 }), /nicht gespeichert/);
});

test('Stufe 3: ein Satz ohne Bereich hat keinen Bereichs-Block', () => {
  const html = F.satz(befehl(zeile({ bereich: null })), BAUM, { jetztS: 200 });
  assert.ok(!/Was der Bereich daraus gemacht hat/.test(html));
});

test('Stufe 3: ohne Baum nur die Etagen und der Hinweis', () => {
  const html = F.satz(befehl(GEMESSEN), null, { jetztS: 200 });
  assert.match(html, /Schritte nicht geladen/); assert.ok(!/etg-rot/.test(html));
});

test('Stufe 3: Fehler ohne erkennbare Stelle steht als Satz da', () => {
  const alleOk = Object.assign({}, BAUM, { schritte: BAUM.schritte.map(s => Object.assign({}, s, { ok: true })) });
  assert.match(F.satz(befehl(GEMESSEN), alleOk, { jetztS: 200 }), /Stelle des Fehlers nicht gespeichert/);
});

test('Stufe 3: HTML in Faehigkeit, Ziel, Werkzeugname und Rueckmeldung wird nicht ausgefuehrt', () => {
  const boese = JSON.parse(JSON.stringify(BAUM));
  boese.schritte[0].capability = '<b>x</b>'; boese.schritte[0].target = '<u>z</u>'; boese.schritte[1].werkzeuge[0].tool = '<i>y</i>';
  const html = F.satz(befehl(zeile({ rueckmeldung: '<script>r</script>' })), boese, { jetztS: 200 });
  ['<b>x</b>', '<u>z</u>', '<i>y</i>', '<script>'].forEach(x => assert.ok(!html.includes(x), x));
});

// ── Baustufe B: was der Bereich aus dem Satz gemacht hat ────────────────────────────────
const SPUR = { auftrag_id: 'a-1', bereich: 'coding', agent: 'coding-agent', stand: 'gescheitert', quelle: 'coding_dienst',
  begonnen: 100, beendet: 580, ergebnis: 'erfundenes Ergebnis', ergebnis_laenge: 19, schritte_gesamt: 3, schritte: [
    { nr: 1, zeit: 101, art: 'plan', ok: true, dauer_ms: 41000, meldung: null },
    { nr: 2, zeit: 150, art: 'bauen', ok: true, dauer_ms: 192000, meldung: null },
    { nr: 3, zeit: 400, art: 'pruefen', ok: false, dauer_ms: 66000, meldung: 'erfundener Fehler' }] };
const spurMit = mehr => Object.assign({}, SPUR, mehr);

test('Stufe 2 nennt den Stand des Bereichs nur, wenn es etwas zu sagen gibt', () => {
  assert.match(F.weg(gruppe([zeile({ bereich_stand: 'gescheitert' })]), { jetztS: 200 }), /Bereich: <span[^>]*>gescheitert<\/span>/);
  assert.match(F.weg(gruppe([zeile({ bereich_stand: '', ausgang: 'angenommen', ok: null })]), { jetztS: 200 }), /Bereich: <span[^>]*>nicht gemeldet<\/span>/);
  assert.ok(!/Bereich:/.test(F.weg(gruppe([zeile({ bereich_stand: '' })]), { jetztS: 200 })));
});

test('Stufe 3 zeigt die Spur mit Schritten, roter Stelle und Ergebnis', () => {
  const html = F.spur([SPUR], '', {});
  assert.match(html, /Was der Bereich daraus gemacht hat/);
  assert.match(html, /Auftrag an coding-agent<\/b> · coding · Stand: <span[^>]*>gescheitert<\/span>/);
  assert.equal((html.match(/etg-rot/g) || []).length, 1);
  assert.match(html, /pruefen[\s\S]*✗[\s\S]*1,1 min[\s\S]*„erfundener Fehler“/);
  assert.match(html, /plan[\s\S]*✓[\s\S]*41,0 s/); assert.match(html, /Ergebnis: „erfundenes Ergebnis“/);
});

test('Stufe 3 sagt ehrlich, was fehlt', () => {
  assert.match(F.spur([spurMit({ schritte: null, schritte_gesamt: null })], '', {}), /Schritte vom Bereich nicht gemeldet/);
  assert.match(F.spur([spurMit({ schritte: [], schritte_gesamt: 0 })], '', {}), /keine Schritte/);
  assert.match(F.spur([spurMit({ schritte_gesamt: 100 })], '', {}), /die ersten 3 von 100 Schritten/);
  assert.match(F.spur(null, '', {}), /Der Bereich hat nichts zurückgemeldet\./);
  assert.match(F.spur([], '', {}), /Der Bereich hat nichts zurückgemeldet\./);
  assert.match(F.spur([SPUR], 'Stand nicht frisch abrufbar', {}), /Stand nicht frisch abrufbar/);
  assert.match(F.spur(null, 'Änderungen der Ideen nicht abrufbar', {}), /Änderungen der Ideen nicht abrufbar/);
  assert.ok(!/Ergebnis:/.test(F.spur([spurMit({ ergebnis: null, ergebnis_laenge: null })], '', {})));
});

test('Stufe 3 nennt die echte Laenge eines gekuerzten Ergebnisses', () => {
  assert.match(F.spur([spurMit({ ergebnis: 'e'.repeat(600), ergebnis_laenge: 2000 })], '', {}), /gekürzt, 2000 Zeichen insgesamt/);
});

test('Stufe 3 zeigt zwei Auftraege nacheinander und benennt die Quelle in Worten', () => {
  const html = F.spur([SPUR, spurMit({ auftrag_id: 'a-2', agent: 'zweiter-agent' })], '', {});
  assert.equal((html.match(/Auftrag an /g) || []).length, 2);
  assert.match(F.spur([spurMit({ quelle: 'ideen_aenderungen', agent: 'ideen-werkzeuge', bereich: 'ideas', stand: 'fertig' })], '', {}),
    /Änderungen an der Datenbank der Ideen/);
  assert.match(F.spur([spurMit({ quelle: 'desktop_aufgabenbuch', agent: 'desktop-schleife', bereich: 'desktop' })], '', {}), /Desktop-Schleife/);
});

test('Stufe 3: laufender Auftrag ohne Ende nennt den Beginn', () => {
  const html = F.spur([spurMit({ stand: 'laeuft', beendet: null })], '', {});
  assert.match(html, /Stand: <span[^>]*>läuft<\/span>/); assert.match(html, /seit \d\d:\d\d/);
});

test('HTML in Agent, Bereich, Art, Meldung, Ergebnis und Hinweis wird nicht ausgefuehrt', () => {
  const boese = spurMit({ agent: '<b>a</b>', bereich: '<em>b</em>', ergebnis: '<script>e</script>',
    schritte: [{ nr: 1, art: '<i>x</i>', ok: false, dauer_ms: 1, meldung: '<u>m</u>' }] });
  const html = F.spur([boese], '<s>h</s>', {});
  ['<b>a</b>', '<em>b</em>', '<script>', '<i>x</i>', '<u>m</u>', '<s>h</s>'].forEach(x => assert.ok(!html.includes(x), x));
});

test('Der Satz-Block benutzt die Spur aus dem Baum', () => {
  const html = F.satz(befehl(GEMESSEN), Object.assign({}, BAUM, { bereichs_spur: [SPUR], spur_hinweis: '' }), { jetztS: 200 });
  assert.match(html, /Auftrag an coding-agent/); assert.ok(!/nichts zurückgemeldet/.test(html));
  assert.equal((html.match(/Was der Bereich daraus gemacht hat/g) || []).length, 1);
});

test('Der Satz-Block zeigt eine Spur auch ohne Zielbereich des Satzes', () => {
  const html = F.satz(befehl(zeile({ bereich: null })), Object.assign({}, BAUM, { bereichs_spur: [SPUR] }), { jetztS: 200 });
  assert.match(html, /Auftrag an coding-agent/);
});

// ── Nachbesserung nach dem Gegenlesen ───────────────────────────────────────────────────
test('Stufe 3 behauptet nicht "nichts zurückgemeldet", solange sie es nicht weiß', () => {
  const laedt = F.satz(befehl(GEMESSEN), null, { jetztS: 200, baumStand: 'laedt' });
  assert.match(laedt, /Was der Bereich daraus gemacht hat[\s\S]*wird geladen/);
  assert.ok(!/nichts zurückgemeldet/.test(laedt));
  const fehler = F.satz(befehl(GEMESSEN), null, { jetztS: 200, baumStand: 'fehler' });
  assert.match(fehler, /Was der Bereich daraus gemacht hat[\s\S]*gerade nicht abrufbar/);
  assert.ok(!/nichts zurückgemeldet/.test(fehler));
  assert.ok(!/nichts zurückgemeldet/.test(F.satz(befehl(GEMESSEN), null, { jetztS: 200 })));
});

test('Stufe 3 sagt außerhalb der lokalen Ansicht, dass die Spur nur ausgeblendet ist', () => {
  const baum = Object.assign({}, BAUM, { bereichs_spur: null, spur_hinweis: '', text_ausgeblendet: true });
  const html = F.satz(befehl(zeile({ bereich_stand: 'fertig' })), baum, { jetztS: 200 });
  assert.match(html, /Was der Bereich daraus gemacht hat[\s\S]*Außerhalb der lokalen Ansicht/);
  assert.ok(!/nichts zurückgemeldet/.test(html));
});

test('Stufe 3 sagt "nichts zurückgemeldet" nur mit geladenem Baum in der lokalen Ansicht', () => {
  const baum = Object.assign({}, BAUM, { bereichs_spur: null, spur_hinweis: '', text_ausgeblendet: false });
  assert.match(F.satz(befehl(GEMESSEN), baum, { jetztS: 200 }), /Der Bereich hat nichts zurückgemeldet\./);
});

test('Ein kaputter Schritt in der Spur wirft nicht', () => {
  const html = F.spur([spurMit({ schritte: [null, 'kaputt', SPUR.schritte[0]] })], '');
  assert.match(html, /plan[\s\S]*✓/);
});

test('Spur zeigt ihre Herkunft', () => {
  const html = F.spur([{ auftrag_id: 'a-1', bereich: 'ideas', agent: 'mirofish', stand: 'laeuft',
    quelle: 'mirofish_dienst', herkunft: 'beobachtet', schritte: [{ nr: 1, art: 'rolle 1', ok: true }] }], '');
  assert.match(html, /vom Gehirn beobachtet/);
  assert.match(html, /MiroFish-Bewertung/);
});
test('Unbekannte oder feindliche Herkunft erzeugt kein Zeichen', () => {
  for (const h of ['x"><script>', '__proto__', 'constructor', '']) {
    const html = F.spur([{ auftrag_id: 'a-1', stand: 'fertig', herkunft: h, schritte: null }], '');
    assert.doesNotMatch(html, /etg-herkunft/);
    assert.doesNotMatch(html, /<script>/);
  }
});
test('Spur ohne Herkunftsfeld (alter Stand) zeigt kein Zeichen und wirft nicht', () => {
  assert.doesNotMatch(F.spur([{ auftrag_id: 'a-1', stand: 'fertig', schritte: null }], ''), /etg-herkunft/);
});

test('MiroFish: die Zahl der Abo-Aufrufe steht als Hinweis unter den Rollen, nicht als Schritt ohne Haken', () => {
  const html = F.spur([{ auftrag_id: 'a-1', bereich: 'ideas', agent: 'mirofish', stand: 'fertig',
    quelle: 'mirofish_dienst', herkunft: 'beobachtet', schritte: [
      { nr: 1, art: 'rolle 1', ok: true }, { nr: 2, art: 'rolle 2', ok: true },
      { nr: 3, art: 'aufrufe', ok: null, meldung: '5 Abo-Aufrufe' }] }], '');
  const tabelle = html.slice(html.indexOf('<table'), html.indexOf('</table>'));
  assert.equal((tabelle.match(/<tr/g) || []).length, 2);
  assert.doesNotMatch(tabelle, /aufrufe|Abo-Aufrufe/);
  assert.match(html, /<div class="etg-klein">5 Abo-Aufrufe<\/div>/);
});
test('MiroFish: nur der Hinweis ohne Rollen zeigt keine leere Tabelle', () => {
  const html = F.spur([{ auftrag_id: 'a-1', stand: 'laeuft', quelle: 'mirofish_dienst',
    schritte: [{ nr: 1, art: 'aufrufe', ok: null, meldung: '<b>0</b> Abo-Aufrufe' }] }], '');
  assert.doesNotMatch(html, /<table/);
  assert.match(html, /etg-klein">&lt;b&gt;0&lt;\/b&gt; Abo-Aufrufe</);
});
test('Ein Schritt "aufrufe" mit Ergebnis bleibt ein Schritt', () => {
  const html = F.spur([{ auftrag_id: 'a-1', stand: 'fertig', schritte: [{ nr: 1, art: 'aufrufe', ok: false, meldung: 'm' }] }], '');
  assert.match(html, /<table[\s\S]*aufrufe[\s\S]*✗/);
});
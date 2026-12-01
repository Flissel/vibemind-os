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

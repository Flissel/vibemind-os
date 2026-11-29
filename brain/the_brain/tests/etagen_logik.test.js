// Logik der Etagen-Ansicht (web/static/etagen/etagen-logik.js). Lauf: node --test <diese Datei>.
// Alle Saetze und Namen sind erfunden.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const L = require(path.join(__dirname, '..', 'web', 'static', 'etagen', 'etagen-logik.js'));

function antwort(eintraege) {
  const nodes = [], edges = [];
  const kante = (type, source, target) => edges.push({ data: { id: type + source + target, type, source, target } });
  eintraege.forEach((e, i) => {
    const eid = 'ent_' + i, sid = 'satz:' + i;
    nodes.push({ data: { id: sid, type: 'satz', intent: e.text || '', reiter: e.reiter || '', ts: e.ts || 100 } });
    nodes.push({ data: Object.assign({ id: eid, type: 'entscheidung', reiter: e.reiter || '', ts: e.ts || 100 }, e.ent) });
    kante('entschieden_durch', sid, eid);
    if (e.bereich) {
      const bid = 'bereich:' + e.bereich;
      if (!nodes.some(n => n.data.id === bid)) nodes.push({ data: { id: bid, type: 'bereich', label: e.bereich } });
      kante('waehlt', eid, bid);
    }
    if (e.hops) {
      const pid = 'plan_' + i;
      nodes.push({ data: { id: pid, type: 'plan' } });
      kante('fuehrt_zu', eid, pid);
      e.hops.forEach((h, k) => {
        const hid = pid + ':s' + k;
        nodes.push({ data: { id: hid, type: 'hop', elapsed_s: h.s } });
        kante('has_hop', pid, hid);
        if (h.freigabe) {
          nodes.push({ data: { id: hid + '::t', type: 'toolcall', approval_status: h.freigabe } });
          kante('used_tool', hid, hid + '::t');
        }
      });
    }
  });
  return { nodes, edges };
}

const MUSTER = { etage: 'muster', stufe: 'ideen-fest', weg: 'plan-executor', ausgang: 'erledigt', ok: true,
                 faehigkeit: 'notiz_anlegen', schritte: 1, dauer_ms: 800 };

test('ein Muster-Befehl geht durch Eingang, Muster, Ausfuehrung, Ergebnis', () => {
  const [b] = L.befehleAus(antwort([{ text: 'Leg eine Notiz zu Thema A an', reiter: 'ideas', bereich: 'ideas', ent: MUSTER }]));
  assert.equal(b.art, 'muster');
  assert.equal(b.text, 'Leg eine Notiz zu Thema A an');
  assert.deepEqual(b.weg.map(p => p.etage), ['eingang', 'muster', 'ausfuehrung', 'ergebnis']);
  assert.deepEqual(b.weg.map(p => p.station), ['ideas', 'ideen-fest', 'notiz_anlegen', 'ideas']);
  assert.equal(b.dauerMs, 800);
});

test('Hoeflichkeit beruehrt keine Ausfuehrung und endet ohne Bereich beim Ausgang', () => {
  const [b] = L.befehleAus(antwort([{ reiter: 'ideas', ent: { etage: 'gespraech', stufe: 'hoeflichkeit', weg: 'hoeflichkeit', ausgang: 'antwort' } }]));
  assert.deepEqual(b.weg.map(p => p.etage), ['eingang', 'gespraech', 'ergebnis']);
  assert.equal(b.weg[2].station, 'Antwort');
});

test('Plan mit Schritten: Dauer der Ausfuehrung aus den Hops, Freigabe auf der Etage Pruefung', () => {
  const [b] = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'sales', hops: [{ s: 1.5 }, { s: 0.5, freigabe: 'requested' }],
    ent: { etage: 'planung', stufe: 'planer', weg: 'plan-executor', ausgang: 'erledigt', ok: true, schritte: 2, faehigkeit: 'entwurf' } }]));
  assert.deepEqual(b.weg.map(p => p.etage), ['eingang', 'planung', 'ausfuehrung', 'pruefung', 'ergebnis']);
  assert.equal(b.weg[2].station, '2 Schritte');
  assert.equal(b.weg[2].ms, 2000);
  assert.equal(b.weg[3].station, 'freigabe: requested');
});

test('unbekannte Etage und fehlender Ausgang fallen ehrlich zurueck', () => {
  const [b] = L.befehleAus(antwort([{ ent: { etage: 'neu-und-fremd', stufe: 'irgendwas', ok: false } }]));
  assert.equal(b.art, 'unbekannt');
  assert.equal(b.ausgang, 'fehler');
  assert.equal(b.weg[0].station, 'ohne Reiter');
});

test('ohne Satztext (Antwort ausserhalb der Ansicht) bleibt der Text leer', () => {
  const a = antwort([{ reiter: 'ideas', ent: MUSTER }]);
  a.nodes.forEach(n => { delete n.data.intent; });
  assert.equal(L.befehleAus(a)[0].text, '');
});

test('buendeln legt gleiche Wege zusammen, auch bei verschiedener Faehigkeit', () => {
  const liste = L.befehleAus(antwort([
    { reiter: 'ideas', bereich: 'ideas', ent: MUSTER },
    { reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, MUSTER, { faehigkeit: 'liste_lesen', dauer_ms: 400 }) },
    { reiter: 'sales', bereich: 'ideas', ent: MUSTER },
    { reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, MUSTER, { ok: false, ausgang: 'fehler' }) },
  ]));
  const gruppen = L.buendeln(liste);
  assert.equal(gruppen.length, 3);
  assert.equal(gruppen[0].befehle.length, 2);
  assert.equal(gruppen[0].mittelMs, 600);
  assert.equal(gruppen[0].weg.find(p => p.etage === 'ausfuehrung').station, '2 verschiedene');
  // Der Weg des Buendels ist eine Kopie: die Befehle behalten ihre eigene Station.
  assert.equal(liste.find(b => b.faehigkeit === 'liste_lesen').weg[2].station, 'liste_lesen');
});

test('filtern nach Zeitfenster, Art und Ausgang', () => {
  const liste = L.befehleAus(antwort([
    { ts: 1000, ent: MUSTER },
    { ts: 400, ent: MUSTER },
    { ts: 990, ent: { etage: 'planung', stufe: 'planer', ausgang: 'fehler', ok: false } },
  ]));
  assert.equal(L.filtern(liste, { seitS: 100, jetztS: 1000 }).length, 2);
  assert.equal(L.filtern(liste, { seitS: 0 }).length, 3);
  assert.equal(L.filtern(liste, { arten: new Set(['planung']) }).length, 1);
  assert.equal(L.filtern(liste, { ausgang: 'fehler' }).length, 1);
});

test('spuren: Gespraech links, Muster in der Mitte, Reasoning rechts; bekannte Reihenfolge', () => {
  const liste = L.befehleAus(antwort([
    { ent: { etage: 'planung', stufe: 'planer' } },
    { ent: { etage: 'muster', stufe: 'ideen-fest' } },
    { ent: { etage: 'muster', stufe: 'lesesatz-fest' } },
    { ent: { etage: 'gespraech', stufe: 'hoeflichkeit' } },
  ]));
  const s = L.spuren(liste);
  assert.ok(s['gespraech|hoeflichkeit'] < s['muster|lesesatz-fest']);
  assert.ok(s['muster|lesesatz-fest'] < s['muster|ideen-fest']);
  assert.ok(s['muster|ideen-fest'] < s['planung|planer']);
  assert.equal(s['gespraech|hoeflichkeit'], -0.5);
  assert.equal(s['planung|planer'], 0.5);
});

test('bahnen: jeder Reiter und jeder Zielbereich hat eine Bahn', () => {
  const liste = L.befehleAus(antwort([
    { reiter: 'ideas', bereich: 'orders', ent: MUSTER },
    { reiter: 'ideas', bereich: 'ideas', ent: MUSTER },
    { ent: { etage: 'gespraech', stufe: 'hoeflichkeit' } },
  ]));
  const b = L.bahnen(liste);
  assert.deepEqual(Object.keys(b).sort(), ['ideas', 'orders', L.OHNE_BEREICH].sort());
  assert.equal(b.ideas, 0.5);                       // haeufigster Bereich vorn
  assert.equal(b[L.OHNE_BEREICH], -0.5);            // ohne Bereich immer hinten
});

test('eine einzige Spur oder Bahn liegt in der Mitte', () => {
  const liste = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: MUSTER }]));
  assert.equal(L.spuren(liste)['muster|ideen-fest'], 0);
  assert.equal(L.bahnen(liste).ideas, 0);
});

// ── Baustufe B: Weg aus dem Stufen-Protokoll des Gehirns ──────────────────
const PROTOKOLL = {
  etage: 'planung', stufe: 'planer', weg: 'plan-executor', ausgang: 'erledigt', ok: true, schritte: 3,
  faehigkeit: 'notiz_suchen', dauer_ms: 9400,
  stufen_etage: ['eingang', 'gespraech', 'muster', 'einordnung', 'planung', 'ausfuehrung', 'pruefung', 'ergebnis'],
  stufen_station: ['ideas', 'kein-treffer', 'kein-treffer', 'medium', 'planer', '3-schritte', 'validator-ok', 'ideas'],
  stufen_ms: [1, 2, 9, 140, 5200, 3100, -1, 900],
};

test('Protokoll: der Weg kommt mit Dauer je Stufe vom Gehirn', () => {
  const [b] = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: PROTOKOLL }]));
  assert.equal(b.gemessen, true);
  assert.deepEqual(b.weg.map(p => p.etage), PROTOKOLL.stufen_etage);
  assert.deepEqual(b.weg.map(p => p.ms), [1, 2, 9, 140, 5200, 3100, null, 900]);   // -1 = nicht gemessen
  assert.deepEqual(b.weg.map(p => !!p.ohneTreffer), [false, true, true, false, false, false, false, false]);
  assert.equal(b.weg[6].farbe, '#66bb6a');                          // Pruefung bestanden
  assert.equal(b.weg[7].farbe, L.AUSGAENGE.erledigt.farbe);
  assert.equal(b.art, 'planung');                                   // die Spur bleibt die der Entscheidung
});

test('Protokoll: Stopp des Validators ist rot', () => {
  const ent = Object.assign({}, PROTOKOLL, { stufen_station: PROTOKOLL.stufen_station.map(s => s === 'validator-ok' ? 'validator-stopp' : s) });
  assert.equal(L.befehleAus(antwort([{ ent }]))[0].weg[6].farbe, '#ef5350');
});

for (const [name, kaputt] of [
  ['ungleich lange Listen', { stufen_ms: [1, 2] }],
  ['unbekannte Etage', { stufen_etage: ['eingang', 'keller', 'ergebnis'], stufen_station: ['a', 'b', 'c'], stufen_ms: [1, 2, 3] }],
  ['falsche Reihenfolge', { stufen_etage: ['eingang', 'planung', 'muster', 'ergebnis'], stufen_station: ['a', 'b', 'c', 'd'], stufen_ms: [1, 2, 3, 4] }],
  ['ohne Ergebnis am Ende', { stufen_etage: ['eingang', 'muster'], stufen_station: ['a', 'b'], stufen_ms: [1, 2] }],
  ['leere Listen (alter Satz)', { stufen_etage: [], stufen_station: [], stufen_ms: [] }],
  ['keine Listen', { stufen_etage: 'eingang', stufen_station: null, stufen_ms: 5 }],
]) {
  test('Protokoll: ' + name + ' -> Weg wie in Baustufe A', () => {
    const [b] = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, PROTOKOLL, kaputt) }]));
    assert.equal(b.gemessen, false);
    assert.deepEqual(b.weg.map(p => p.etage), ['eingang', 'planung', 'ausfuehrung', 'ergebnis']);
  });
}

test('Protokoll: Buendel mit mittlerer Dauer je Stufe; verschiedene Klassen werden gezaehlt', () => {
  const zweiter = Object.assign({}, PROTOKOLL, {
    stufen_station: PROTOKOLL.stufen_station.map(s => s === 'medium' ? 'hard' : s),
    stufen_ms: [3, 4, 11, 160, 7200, 2900, -1, 1100], dauer_ms: 11400 });
  const liste = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: PROTOKOLL },
                                      { reiter: 'ideas', bereich: 'ideas', ent: zweiter }]));
  const [g] = L.buendeln(liste);
  assert.equal(g.befehle.length, 2);
  assert.deepEqual(g.weg.map(p => p.ms), [2, 3, 10, 150, 6200, 3000, null, 1000]);
  assert.equal(g.weg[3].station, '2 verschiedene');
  assert.equal(g.weg[4].station, 'planer');
  assert.equal(liste[0].weg[3].ms + liste[1].weg[3].ms, 300);       // die Befehle selbst bleiben unveraendert
});

test('Protokoll: gemessene und alte Saetze derselben Stufe sind verschiedene Wege', () => {
  const alt = Object.assign({}, PROTOKOLL, { stufen_etage: [], stufen_station: [], stufen_ms: [] });
  const liste = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: PROTOKOLL },
                                      { reiter: 'ideas', bereich: 'ideas', ent: alt }]));
  assert.equal(L.buendeln(liste).length, 2);
});

// ── Messlatte ─────────────────────────────────────────────────────────────
test('Messlatte: Kennung des Satzes und Urteil haengen am Befehl', () => {
  const a = antwort([{ reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, MUSTER, { urteil: 'falsch', soll_bereich: 'sales' }) },
                     { reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, MUSTER, { urteil: 'irgendwas' }) }]);
  a.nodes.find(n => n.data.id === 'satz:0').data.trace_id = 'tr_ab12cd';
  const liste = L.befehleAus(a);
  const erster = liste.find(b => b.id === 'ent_0'), zweiter = liste.find(b => b.id === 'ent_1');
  assert.deepEqual([erster.spur, erster.urteil, erster.sollBereich], ['tr_ab12cd', 'falsch', 'sales']);
  assert.deepEqual([zweiter.spur, zweiter.urteil, zweiter.sollBereich], ['1', '', '']);   // Kennung aus "ent_1"
});

test('Messlatte: die Quote in einem Satz', () => {
  assert.equal(L.quoteText({ beurteilt: 12, richtig: 10 }), '10 von 12 richtig');
  assert.equal(L.quoteText({ beurteilt: 0, richtig: 0 }), 'noch nichts beurteilt');
  assert.equal(L.quoteText(null), '');
});

// ── Was das Gehirn wusste (Schritt 2b-0) ──────────────────────────────────
test('Wissen: je Teil des Ereignisses, ob das Gehirn ihn hatte', () => {
  const [b] = L.befehleAus(antwort([{ reiter: 'ideas', bereich: 'ideas', ent: Object.assign({}, MUSTER, {
    wusste: ['satz', 'reiter', 'bubble', 'eingabe', 7], eingabe_art: 'gesprochen', kontext_hinweise: ['ort.ansicht'] }) }]));
  assert.equal(b.eingabeArt, 'gesprochen');
  assert.deepEqual(b.kontextHinweise, ['ort.ansicht']);
  const liste = L.wissenListe(b);
  assert.deepEqual(liste.filter(t => t.da).map(t => t.id), ['reiter', 'bubble', 'eingabe']);
  assert.ok(liste.some(t => t.id === 'abschrift' && !t.da) && liste.some(t => t.id === 'kandidaten' && !t.da));
});

test('Wissen: der Blick ist ein eigener Teil', () => {
  const [mit] = L.befehleAus(antwort([{ ent: Object.assign({}, MUSTER, { wusste: ['satz', 'blick'] }) }]));
  const [ohne] = L.befehleAus(antwort([{ ent: Object.assign({}, MUSTER, { wusste: ['satz'] }) }]));
  assert.equal(L.wissenListe(mit).find(t => t.id === 'blick').da, true);
  assert.deepEqual(L.wissenListe(ohne).find(t => t.id === 'blick'), { id: 'blick', name: 'Blick', da: false });
});

test('Wissen: das Element im Blick ist ein eigener Teil neben dem Blick', () => {
  const [mit] = L.befehleAus(antwort([{ ent: Object.assign({}, MUSTER, { wusste: ['satz', 'blick', 'blick_element'] }) }]));
  const [ohne] = L.befehleAus(antwort([{ ent: Object.assign({}, MUSTER, { wusste: ['satz', 'blick'] }) }]));
  assert.equal(L.wissenListe(mit).find(t => t.id === 'blick_element').da, true);
  assert.deepEqual(L.wissenListe(ohne).find(t => t.id === 'blick_element'),
    { id: 'blick_element', name: 'Element im Blick', da: false });
  assert.equal(L.wissenListe(ohne).find(t => t.id === 'blick').da, true);
});

test('Wissen: aelterer Satz ohne Angabe gilt als nicht erfasst', () => {
  const [b] = L.befehleAus(antwort([{ reiter: 'ideas', ent: MUSTER }]));
  assert.equal(b.wusste, null);
  assert.equal(L.wissenListe(b), null);
  // die leere Liste heisst dagegen: erfasst, aber das Gehirn wusste nichts
  const [leer] = L.befehleAus(antwort([{ ent: Object.assign({}, MUSTER, { wusste: [] }) }]));
  assert.equal(L.wissenListe(leer).filter(t => t.da).length, 0);
});

test('Texte fuer Dauer und Alter', () => {
  assert.equal(L.dauerText(850), '850 ms');
  assert.equal(L.dauerText(2500), '2,5 s');
  assert.equal(L.dauerText(null), '–');
  assert.equal(L.alterText(940, 1000), 'vor 1 min');
});

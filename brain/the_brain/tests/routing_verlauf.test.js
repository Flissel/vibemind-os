// Routing-Verlauf (web/templates/unified_brain_dashboard.html): ein Plan aus dem Verlauf
// nachspielen. Befund 04.12.2026: unter der Schrittkarte des nachgespielten Plans stand
// noch die "Final Synthesis" des vorigen Satzes aus dem Routing-Fenster.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const SEITE = fs.readFileSync(path.join(__dirname, '..', 'web', 'templates', 'unified_brain_dashboard.html'), 'utf8');

function funktion(name) {
  const start = SEITE.indexOf('async function ' + name + '(');
  assert.ok(start >= 0, name + ' nicht gefunden');
  const ende = SEITE.indexOf('\n}\n', start);
  return SEITE.slice(start, ende + 2);
}

function seiteMit(snap) {
  const el = {};
  const document = { getElementById: id => (el[id] = el[id] || { id, style: { display: '' }, textContent: '', innerHTML: '' }) };
  const karten = [];
  const umgebung = {
    document,
    fetch: async () => ({ json: async () => snap }),
    setRoutingTab: () => {},
    _mh_renderDag: () => {},
    _mh_setNodeStatus: () => {},
    _mh_upsertCard: h => karten.push(h),
    console,
  };
  const namen = Object.keys(umgebung);
  const nachspielen = new Function(...namen, funktion('_mh_replayPlan') + '\nreturn _mh_replayPlan;')(...namen.map(n => umgebung[n]));
  // Vorher: ein abgelehnter Satz aus dem Routing-Fenster hat die Box gefuellt.
  document.getElementById('finalSynthBox').style.display = 'block';
  document.getElementById('finalSynthText').textContent = 'erfundene alte Antwort';
  return { nachspielen, el, karten };
}

const PLAN = { plan_id: 'plan_0a1b2c3d', rationale: '', hops: [{ step_id: 's1', capability: 'bubble_create' }],
  executed: { s1: { ok: true, target: 'mcp:erfunden' } } };

test('Nachgespielter Plan zeigt seine eigene Synthese, nicht die des vorigen Satzes', async () => {
  const s = seiteMit({ ...PLAN, final_text: 'erfundene neue Antwort' });
  await s.nachspielen('plan_0a1b2c3d');
  assert.equal(s.karten.length, 1);
  assert.equal(s.el.finalSynthBox.style.display, 'block');
  assert.equal(s.el.finalSynthText.textContent, 'erfundene neue Antwort');
});

test('Nachgespielter Plan ohne Synthese blendet die alte aus', async () => {
  for (const final_text of [undefined, null, '']) {
    const s = seiteMit({ ...PLAN, final_text });
    await s.nachspielen('plan_0a1b2c3d');
    assert.equal(s.el.finalSynthBox.style.display, 'none', String(final_text));
    assert.notEqual(s.el.finalSynthText.textContent, 'erfundene alte Antwort');
  }
});

test('Unbekannter Plan laesst die Ansicht unberuehrt', async () => {
  const s = seiteMit({ detail: 'nicht gefunden' });
  await s.nachspielen('plan_unbekannt');
  assert.equal(s.el.finalSynthBox.style.display, 'block');
  assert.equal(s.karten.length, 0);
});

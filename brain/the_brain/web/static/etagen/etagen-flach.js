// Etagen-Ansicht, die zwei flachen Stufen (Entwurf 01.12.2026, Baustufe A): reiner HTML-Text, ohne Seite.
//   weg(gruppe, opt)          Stufe 2: alle Saetze, die denselben Weg genommen haben
//   satz(befehl, baum, opt)   Stufe 3: ein Satz als Kette bis zum Ergebnis
// Jeder Text aus Daten geht durch esc(); die Seite setzt das Ergebnis per innerHTML ein.
// Laeuft im Browser und unter node (Tests).
(function (wurzel, bauen) {
  if (typeof module === 'object' && module.exports) module.exports = bauen(require('./etagen-logik.js'));
  else wurzel.EtagenFlach = bauen(wurzel.EtagenLogik);
})(typeof self !== 'undefined' ? self : this, function (L) {
  'use strict';

  const RUECK_KURZ = 140;

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function satzText(b) {
    return b.text ? '„' + esc(b.text) + '“' : '<span class="etg-klein">(Satztext ausgeblendet)</span>';
  }
  function vonNach(x) {
    const ziel = x.bereich || '';
    if (!ziel) return x.reiter ? 'aus ' + esc(x.reiter) : 'ohne Bereich';
    return x.reiter && x.reiter !== ziel ? 'von ' + esc(x.reiter) + ' nach ' + esc(ziel) : 'in ' + esc(ziel);
  }
  const etageName = id => (L.ETAGEN.find(e => e.id === id) || { name: id }).name;
  const anzahlSaetze = n => (n === 1 ? '1 Satz' : n + ' Sätze');

  // Rueckmeldung an den Nutzer: Wortlaut, oder ehrlich, warum er fehlt.
  function rueckmeldung(b, kurz) {
    if (b.rueckmeldung) {
      const text = kurz && b.rueckmeldung.length > RUECK_KURZ ? b.rueckmeldung.slice(0, RUECK_KURZ) + '…' : b.rueckmeldung;
      return '„' + esc(text) + '“';
    }
    if (typeof b.rueckmeldungLaenge === 'number' && b.rueckmeldungLaenge > 0) {
      return 'Rückmeldung ausgeblendet (' + b.rueckmeldungLaenge + ' Zeichen)';
    }
    return 'Rückmeldung nicht gespeichert';
  }

  function balken(zelle, farbe) {
    return '<div class="etg-balken" style="background:' + (zelle.ohneTreffer ? '#5d7696' : farbe) + ';width:' +
      Math.max(2, Math.round(zelle.anteil * 100)) + '%"></div>';
  }

  // Eine Zelle der Tabelle. `gemessen` falsch: keine Balken (aelterer Satz ohne Stufen-Protokoll).
  function zelleHtml(zelle, farbe, ausgang, gemessen) {
    if (!zelle.da) return '<td></td>';
    if (zelle.etage === 'ergebnis') {
      const a = L.AUSGAENGE[ausgang] || { name: ausgang, farbe: '#b0bec5' };
      return '<td><span style="color:' + a.farbe + '">' + esc(a.name) + '</span></td>';
    }
    if (zelle.etage === 'pruefung') {
      return '<td><span' + (zelle.farbe ? ' style="color:' + esc(zelle.farbe) + '"' : '') + '>' + esc(zelle.station) + '</span></td>';
    }
    const dauer = typeof zelle.ms === 'number' ? '<div class="etg-klein">' + esc(L.dauerText(zelle.ms)) + '</div>' : '';
    const wort = zelle.ohneTreffer ? '<div class="etg-klein">kein Treffer</div>' : '';
    return '<td' + (zelle.ohneTreffer ? ' class="etg-gedaempft"' : '') + '>' +
      (gemessen && typeof zelle.ms === 'number' ? balken(zelle, farbe) : '') + dauer + wort + '</td>';
  }

  // Stufe 2: der ganze Weg flach. opt = { jetztS, fensterName, sichtbar = 200 }.
  function weg(gruppe, opt) {
    const o = opt || {};
    if (!gruppe) {
      return '<div class="etg-flach-kopf"><a data-zurueck>← Etagen</a>' +
        '<p class="etg-klein">Dieser Weg ist in der Auswahl nicht mehr enthalten.</p></div>';
    }
    const jetzt = o.jetztS || Date.now() / 1000, sichtbar = o.sichtbar || 200;
    const farbe = (L.ARTEN[gruppe.art] || L.ARTEN.unbekannt).farbe;
    const ausgang = L.AUSGAENGE[gruppe.ausgang] || { name: gruppe.ausgang, farbe: '#b0bec5' };
    const w = L.wegZeilen(gruppe);
    const kette = w.kopf.filter(z => z.da).map(z => z.ohneTreffer
      ? '<span class="etg-gedaempft">' + esc(etageName(z.etage)) + ' (kein Treffer)</span>'
      : '<span>' + esc(etageName(z.etage)) + (z.station ? ': ' + esc(z.station) : '') + '</span>').join(' → ');
    const kopf = '<div class="etg-flach-kopf"><a data-zurueck>← Etagen</a>' +
      '<h3>' + anzahlSaetze(gruppe.befehle.length) + (o.fensterName ? ' · ' + esc(o.fensterName) : '') +
      (typeof gruppe.mittelMs === 'number' ? ' · im Mittel ' + esc(L.dauerText(gruppe.mittelMs)) : '') + '</h3>' +
      '<div class="etg-klein">' + vonNach(gruppe) + ' · Ausgang: <span style="color:' + ausgang.farbe + '">' +
      esc(ausgang.name) + '</span></div><div class="etg-kette">' + kette + '</div></div>';

    const spalten = '<tr><th>Satz</th>' + L.ETAGEN.map(e => '<th>' + esc(e.name) + '</th>').join('') + '<th>Urteil</th></tr>';
    const gemessenImWeg = gruppe.befehle.some(b => b.gemessen);
    const mittel = '<tr class="etg-mittel"><td>im Mittel</td>' +
      w.kopf.map(z => zelleHtml(z, farbe, gruppe.ausgang, gemessenImWeg)).join('') + '<td></td></tr>';
    const zeilen = w.zeilen.slice(0, sichtbar).map(({ befehl: b, zellen }) => {
      const urteil = b.urteil === 'falsch' ? 'falsch' + (b.sollBereich ? ' → ' + esc(b.sollBereich) : '')
        : b.urteil === 'richtig' ? 'richtig' : '–';
      return '<tr data-b="' + esc(b.id) + '"><td class="etg-satz">' + satzText(b) +
        '<div class="etg-klein">' + esc(L.alterText(b.ts, jetzt)) + ' · ' + esc(L.dauerText(b.dauerMs)) +
        (b.faehigkeit ? ' · ' + esc(b.faehigkeit) : '') + (b.gemessen ? '' : ' · ohne Messung je Stufe') + '</div>' +
        '<div class="etg-rueck">↩ ' + rueckmeldung(b, true) + '</div></td>' +
        zellen.map(z => zelleHtml(z, farbe, b.ausgang, b.gemessen)).join('') +
        '<td>' + urteil + '</td></tr>';
    }).join('');
    const rest = w.zeilen.length - sichtbar;
    return kopf + '<table class="etg-flach-tabelle"><thead>' + spalten + '</thead><tbody>' + mittel + zeilen +
      '</tbody></table>' + (rest > 0 ? '<a class="etg-mehr" data-mehr>weitere ' + rest + ' zeigen</a>' : '');
  }

  function kastenHtml(k, rot, farbe) {
    const zeichen = k.ok === true ? ' ✓' : k.ok === false ? ' ✗' : '';
    const dauer = typeof k.ms === 'number' ? esc(L.dauerText(k.ms)) : '';
    const werkzeuge = (k.werkzeuge || []).map(w => '<div class="etg-werkzeug">└ ' + esc(w.name) +
      (typeof w.ms === 'number' ? ' · ' + esc(L.dauerText(w.ms)) : '') + (w.zusatz ? ' · ' + esc(w.zusatz) : '') + '</div>').join('');
    return '<div class="etg-kasten' + (rot ? ' etg-rot' : '') + (k.ohneTreffer ? ' etg-gedaempft' : '') + '"' +
      (rot ? '' : ' style="border-color:' + esc(k.farbe || farbe) + '"') + '><b>' + esc(k.titel) + '</b>' +
      (k.unter ? '<div class="etg-klein">' + esc(k.unter) + '</div>' : '') +
      (dauer || zeichen ? '<div class="etg-klein">' + dauer + zeichen + '</div>' : '') + werkzeuge + '</div>';
  }

  // Stufe 3: ein Satz flach. baum = Antwort von /api/decision_graph/satz/<spur> oder null. opt = { jetztS }.
  function satz(befehl, baum, opt) {
    const o = opt || {};
    if (!befehl) {
      return '<div class="etg-flach-kopf"><a data-zurueck>← Weg</a>' +
        '<p class="etg-klein">Dieser Satz ist in der Auswahl nicht mehr enthalten.</p></div>';
    }
    const jetzt = o.jetztS || Date.now() / 1000;
    const art = L.ARTEN[befehl.art] || L.ARTEN.unbekannt;
    const ausgang = L.AUSGAENGE[befehl.ausgang] || { name: befehl.ausgang, farbe: '#b0bec5' };
    const kette = L.satzKette(befehl, baum);
    const kopf = '<div class="etg-flach-kopf"><a data-zurueck>← Weg</a><h3>' + satzText(befehl) + '</h3>' +
      '<div class="etg-klein">' + esc(L.alterText(befehl.ts, jetzt)) + ' · ' + vonNach(befehl) + ' · gesamt ' +
      esc(L.dauerText(befehl.dauerMs)) + ' · <span style="color:' + art.farbe + '">' + esc(art.name) +
      '</span> · Ausgang: <span style="color:' + ausgang.farbe + '">' + esc(ausgang.name) + '</span></div></div>';
    const kaesten = '<div class="etg-kaesten">' + kette.kaesten.map((k, i) =>
      kastenHtml(k, i === kette.fehlerStelle, art.farbe)).join('<span class="etg-pfeil">→</span>') + '</div>' +
      (kette.hinweis ? '<p class="etg-klein">' + esc(kette.hinweis) + '</p>' : '');

    const gekuerzt = befehl.rueckmeldung && typeof befehl.rueckmeldungLaenge === 'number' &&
      befehl.rueckmeldungLaenge > befehl.rueckmeldung.length
      ? '<div class="etg-klein">gekürzt, ' + befehl.rueckmeldungLaenge + ' Zeichen insgesamt</div>' : '';
    const rueck = '<div class="etg-block"><h4>Rückmeldung an den Nutzer</h4><div class="etg-rueck">' +
      rueckmeldung(befehl, false) + '</div>' + gekuerzt + '</div>';
    // Baustufe B fuellt baum.bereichs_spur; bis dahin steht hier ehrlich, dass nichts gemeldet ist.
    const bereich = befehl.bereich ? '<div class="etg-block"><h4>Was der Bereich daraus gemacht hat</h4>' +
      '<div class="etg-klein">Der Bereich hat nichts zurückgemeldet.</div></div>' : '';
    const messung = '<p class="etg-klein">' + (befehl.gemessen
      ? 'Dauer je Stufe vom Gehirn gemessen. Die Prüfung läuft innerhalb der Ausführung und hat keine eigene Zeit.'
      : 'Älterer Satz ohne Stufen-Protokoll: nur die entscheidende Etage ist bekannt, ohne Dauer je Stufe.') + '</p>';
    return kopf + kaesten + rueck + bereich + messung;
  }

  return { esc, satzText, vonNach, rueckmeldung, weg, satz };
});

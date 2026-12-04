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

  // Stufe 2: der Stand des Bereichs unter dem Satz, nur wenn es etwas zu sagen gibt.
  function bereichZeile(b) {
    const text = L.bereichStandText(b);
    if (!text) return '';
    return '<div class="etg-klein">Bereich: <span style="color:' + (L.STAND_FARBE[b.bereichStand] || '#8894a6') + '">' +
      esc(text) + '</span></div>';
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
        '<div class="etg-rueck">↩ ' + rueckmeldung(b, true) + '</div>' + bereichZeile(b) + '</td>' +
        zellen.map(z => zelleHtml(z, farbe, b.ausgang, b.gemessen)).join('') +
        '<td>' + urteil + '</td></tr>';
    }).join('');
    const rest = w.zeilen.length - sichtbar;
    return kopf + '<table class="etg-flach-tabelle"><thead>' + spalten + '</thead><tbody>' + mittel + zeilen +
      '</tbody></table>' + (rest > 0 ? '<a class="etg-mehr" data-mehr>weitere ' + rest + ' zeigen</a>' : '');
  }

  const QUELLEN_KOPF = { ideen_aenderungen: 'Änderungen an der Datenbank der Ideen', desktop_aufgabenbuch: 'Desktop-Schleife',
    mirofish_dienst: 'MiroFish-Bewertung' };
  function uhrzeit(sekunden) {
    if (typeof sekunden !== 'number') return '';
    const d = new Date(sekunden * 1000), zwei = n => String(n).padStart(2, '0');
    return zwei(d.getHours()) + ':' + zwei(d.getMinutes());
  }

  // Eine Bereichs-Spur (core/bereichs_spur.py): Kopf, Schritte, Ergebnis.
  function eineSpur(s) {
    const stand = L.STAND_NAMEN[s.stand] ? s.stand : 'offen';
    const wer = QUELLEN_KOPF[s.quelle] || ('Auftrag an ' + esc(s.agent || 'den Bereich'));
    const zeit = typeof s.begonnen === 'number'
      ? (typeof s.beendet === 'number' ? uhrzeit(s.begonnen) + ' bis ' + uhrzeit(s.beendet) : 'seit ' + uhrzeit(s.begonnen)) : '';
    const herkunft = Object.prototype.hasOwnProperty.call(L.HERKUNFT_TEXT, s.herkunft)
      ? ' · <span class="etg-herkunft etg-herkunft-' + s.herkunft + '">' + esc(L.HERKUNFT_TEXT[s.herkunft]) + '</span>' : '';
    const kopf = '<div><b>' + wer + '</b>' + (s.bereich ? ' · ' + esc(s.bereich) : '') + ' · Stand: <span style="color:' +
      L.STAND_FARBE[stand] + '">' + esc(L.STAND_NAMEN[stand]) + '</span>' + herkunft +
      (zeit ? ' <span class="etg-klein">· ' + esc(zeit) + '</span>' : '') + '</div>';
    let schritte;
    if (!Array.isArray(s.schritte)) schritte = '<div class="etg-klein">Schritte vom Bereich nicht gemeldet</div>';
    else if (!s.schritte.length) schritte = '<div class="etg-klein">keine Schritte</div>';
    else {
      // "aufrufe" (core/bereichs_spur.mirofish_schritte) ist kein Schritt, sondern eine Zahl:
      // ohne Haken sah er wie eine unfertige Rolle aus. Er steht als Hinweis unter der Tabelle.
      const alle = s.schritte.filter(x => x && typeof x === 'object');
      const info = x => x.art === 'aufrufe' && x.ok == null;
      const liste = alle.filter(x => !info(x));
      const rot = liste.findIndex(x => x.ok === false);
      schritte = (liste.length ? '<table class="etg-spur-schritte">' + liste.map((x, i) => '<tr' + (i === rot ? ' class="etg-rot"' : '') + '><td class="r">' +
        esc(x.nr) + '</td><td>' + esc(x.art) + '</td><td>' + (x.ok === true ? '✓' : x.ok === false ? '✗' : '') + '</td><td class="r">' +
        (typeof x.dauer_ms === 'number' ? esc(L.dauerText(x.dauer_ms)) : '') + '</td><td>' +
        (x.meldung ? '„' + esc(x.meldung) + '“' : '') + '</td></tr>').join('') + '</table>' : '') +
        alle.filter(x => info(x) && x.meldung).map(x => '<div class="etg-klein">' + esc(x.meldung) + '</div>').join('') +
        (typeof s.schritte_gesamt === 'number' && s.schritte_gesamt > s.schritte.length
          ? '<div class="etg-klein">die ersten ' + s.schritte.length + ' von ' + s.schritte_gesamt + ' Schritten</div>' : '');
    }
    const ergebnis = s.ergebnis ? '<div class="etg-rueck">Ergebnis: „' + esc(s.ergebnis) + '“</div>' +
      (typeof s.ergebnis_laenge === 'number' && s.ergebnis_laenge > s.ergebnis.length
        ? '<div class="etg-klein">gekürzt, ' + s.ergebnis_laenge + ' Zeichen insgesamt</div>' : '') : '';
    return '<div class="etg-spur">' + kopf + schritte + ergebnis + '</div>';
  }

  // Stufe 3: der Block "Was der Bereich daraus gemacht hat". spuren = Liste oder null (nichts
  // zurueckgemeldet); hinweis = Wort der Abfrage, wenn ein Stand nicht frisch zu holen war.
  // opt.leer = der Satz fuer "keine Spur zu zeigen", wenn der Grund ein anderer ist als
  // "nichts zurueckgemeldet" (die Abfrage laeuft noch, ist gescheitert oder blendet aus).
  function spur(spuren, hinweis, opt) {
    const liste = Array.isArray(spuren) ? spuren.filter(s => s && typeof s === 'object') : [];
    const leer = opt && typeof opt.leer === 'string' && opt.leer ? opt.leer : 'Der Bereich hat nichts zurückgemeldet.';
    return '<div class="etg-block"><h4>Was der Bereich daraus gemacht hat</h4>' +
      (liste.length ? liste.map(eineSpur).join('') : '<div class="etg-klein">' + esc(leer) + '</div>') +
      (hinweis ? '<div class="etg-klein etg-stand">' + esc(hinweis) + '</div>' : '') + '</div>';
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

  // Stufe 3: ein Satz flach. baum = Antwort von /api/decision_graph/satz/<spur> oder null.
  // opt = { jetztS, baumStand }; baumStand 'laedt' oder 'fehler', solange es keinen Baum gibt.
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
    // Baustufe B: die Bereichs-Spur aus dem Baum. Ohne Spur steht der Block nur da, wenn der Satz
    // einen Zielbereich hat - dann sagt er ehrlich, warum nichts dasteht: nichts gemeldet ist
    // etwas anderes als noch nicht geladen, nicht abrufbar oder ausserhalb der Ansicht ausgeblendet.
    const spuren = baum && Array.isArray(baum.bereichs_spur) ? baum.bereichs_spur : null;
    const spurHinweis = baum && typeof baum.spur_hinweis === 'string' ? baum.spur_hinweis : '';
    const leer = !baum ? (o.baumStand === 'fehler' ? 'Was der Bereich getan hat, ist gerade nicht abrufbar.'
        : 'Was der Bereich getan hat, wird geladen …')
      : baum.text_ausgeblendet ? 'Außerhalb der lokalen Ansicht wird nicht gezeigt, was der Bereich getan hat.' : '';
    const bereich = (spuren && spuren.length) || befehl.bereich || befehl.bereichStand || spurHinweis
      ? spur(spuren, spurHinweis, { leer }) : '';
    const messung = '<p class="etg-klein">' + (befehl.gemessen
      ? 'Dauer je Stufe vom Gehirn gemessen. Die Prüfung läuft innerhalb der Ausführung und hat keine eigene Zeit.'
      : 'Älterer Satz ohne Stufen-Protokoll: nur die entscheidende Etage ist bekannt, ohne Dauer je Stufe.') + '</p>';
    return kopf + kaesten + rueck + bereich + messung;
  }

  return { esc, satzText, vonNach, rueckmeldung, weg, satz, spur };
});

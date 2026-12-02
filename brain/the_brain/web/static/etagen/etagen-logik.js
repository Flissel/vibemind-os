// Etagen-Ansicht der Entscheidungen (Plan 28.11.2026, Baustufe A): reine Logik, ohne Seite.
// Macht aus der Antwort von /api/decision_graph/query eine Liste von Befehlen mit ihrem Weg
// durch die Etagen und buendelt gleiche Wege. Laeuft im Browser und unter node (Tests).
(function (wurzel, bauen) {
  if (typeof module === 'object' && module.exports) module.exports = bauen();
  else wurzel.EtagenLogik = bauen();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const ETAGEN = [
    { id: 'eingang',     name: '1 Eingang',     hinweis: 'Satz kommt an, Reiter' },
    { id: 'gespraech',   name: '2 Gespräch',    hinweis: 'Höflichkeit, Bestätigung, Rückfrage' },
    { id: 'muster',      name: '3 Muster',      hinweis: 'fester Weg per Regex, ohne Modell' },
    { id: 'einordnung',  name: '4 Einordnung',  hinweis: 'Klassifikator und Schwelle' },
    { id: 'planung',     name: '5 Planung',     hinweis: 'Reasoning mit Modell' },
    { id: 'ausfuehrung', name: '6 Ausführung',  hinweis: 'Schritte und Werkzeuge' },
    { id: 'pruefung',    name: '7 Prüfung',     hinweis: 'Validator, Freigabe' },
    { id: 'ergebnis',    name: '8 Ergebnis',    hinweis: 'Zielbereich und Ausgang' },
  ];

  // Art = die Etage, die entschieden hat. Reihenfolge = Reihenfolge der Spuren von links nach rechts.
  const ARTEN = {
    gespraech:  { name: 'Gespräch',           farbe: '#90a4ae' },
    muster:     { name: 'Muster (Regex)',     farbe: '#26c6da' },
    einordnung: { name: 'Einordnung',         farbe: '#ffa726' },
    planung:    { name: 'Reasoning (Modell)', farbe: '#ba68c8' },
    unbekannt:  { name: 'unbekannter Weg',    farbe: '#78909c' },
  };

  const AUSGAENGE = {
    erledigt:   { name: 'erledigt',   farbe: '#66bb6a' },
    antwort:    { name: 'Antwort',    farbe: '#b0bec5' },
    angenommen: { name: 'angenommen', farbe: '#4fc3f7' },
    rueckfrage: { name: 'Rückfrage',  farbe: '#ffa726' },
    absage:     { name: 'Absage',     farbe: '#ff8a65' },
    fehler:     { name: 'Fehler',     farbe: '#ef5350' },
  };

  // Baustufe B: Stand des Bereichs (core/bereichs_spur.py) in Worten und Farben.
  const STAND_NAMEN = { offen: 'offen', laeuft: 'läuft', fertig: 'fertig', gescheitert: 'gescheitert' };
  const STAND_FARBE = { offen: '#ffd54f', laeuft: '#ffd54f', fertig: '#66bb6a', gescheitert: '#ef5350' };

  const FREIGABE_FARBE = { approved: '#66bb6a', approve: '#66bb6a', requested: '#ffd54f',
                           denied: '#ef5350', deny: '#ef5350' };
  const OHNE_BEREICH = '–';

  // Feste Reihenfolge bekannter Stationen je Art; unbekannte kommen alphabetisch dahinter.
  const STATIONEN = {
    gespraech: ['hoeflichkeit', 'abgelehnt', 'ideen-vorschlag', 'ideen-rueckfrage', 'ideen', 'sales-rueckfrage',
                'sales', 'coding-rueckfrage', 'coding', 'recherche-rueckfrage', 'rueckfrage', 'hinweis', 'angenommen'],
    muster: ['lesesatz-fest', 'lesen-fehlt', 'ideen-fest', 'ideen-lokal', 'abkuerzung-regex', 'sales-fest',
             'desktop-fest', 'recherche-fest'],
    einordnung: ['meta-reject', 'nicht-verstanden', 'kein-weg', 'no-plan'],
    planung: ['easy-chat', 'chat', 'planer', 'plan-executor', 'som-planner', 'som-team'],
    unbekannt: [],
  };

  function zahl(wert) { return typeof wert === 'number' && isFinite(wert) ? wert : null; }

  const KEIN_TREFFER = 'kein-treffer';
  const PRUEF_FARBE = { 'validator-ok': '#66bb6a', 'freigabe-ok': '#66bb6a', 'validator-offen': '#ffd54f',
                        'freigabe-offen': '#ffd54f', 'validator-stopp': '#ef5350', 'freigabe-nein': '#ef5350' };

  // Der Weg aus dem Stufen-Protokoll des Gehirns (drei gleich lange Listen), oder null, wenn es
  // fehlt oder nicht passt. Dauer -1 heisst "nicht gemessen" und wird zu null.
  function wegAusProtokoll(e, ausgang) {
    const et = e.stufen_etage, st = e.stufen_station, ms = e.stufen_ms;
    if (!Array.isArray(et) || !Array.isArray(st) || !Array.isArray(ms)) return null;
    if (et.length < 2 || et.length !== st.length || et.length !== ms.length) return null;
    const bekannt = ETAGEN.map(x => x.id);
    let letzte = -1;
    const weg = [];
    for (let i = 0; i < et.length; i++) {
      const stelle = bekannt.indexOf(et[i]);
      if (stelle <= letzte) return null;            // unbekannte Etage oder falsche Reihenfolge
      letzte = stelle;
      const punkt = { etage: et[i], station: String(st[i] || '?'), ms: zahl(ms[i]) !== null && ms[i] >= 0 ? ms[i] : null };
      if (punkt.station === KEIN_TREFFER) punkt.ohneTreffer = true;
      if (punkt.etage === 'pruefung') punkt.farbe = PRUEF_FARBE[punkt.station] || '#ffd54f';
      if (punkt.etage === 'ergebnis') punkt.farbe = AUSGAENGE[ausgang].farbe;
      weg.push(punkt);
    }
    if (weg[0].etage !== 'eingang' || weg[weg.length - 1].etage !== 'ergebnis') return null;
    return weg;
  }

  // Ein Befehl aus Entscheidung, Satz und Bereich. Kopf-Daten und `weg` = Liste {etage, station, ms?, farbe?}.
  // hopAnzahl/hopMs: Schritte des Plans (nur fuer aeltere Saetze ohne Stufen-Protokoll gebraucht).
  function befehlBauen(id, e, satz, bereich, hopAnzahl, hopMs, freigabe) {
    const reiter = String(e.reiter || satz.reiter || '');
    const etage = ARTEN[e.etage] ? e.etage : 'unbekannt';
    const station = String(e.stufe || e.weg || 'unbekannt');
    const ausgang = AUSGAENGE[e.ausgang] ? e.ausgang : (e.ok === false ? 'fehler' : e.ok === true ? 'erledigt' : 'antwort');
    const schritte = zahl(e.schritte) || 0;
    const faehigkeit = String(e.faehigkeit || '');

    // Baustufe B: das Gehirn liefert den Weg mit Dauer je Stufe. Aeltere Saetze haben ihn nicht;
    // fuer sie wird der Weg wie in Baustufe A aus Stufe, Faehigkeit und Schritten gebaut.
    let weg = wegAusProtokoll(e, ausgang), gemessen = !!weg;
    if (!weg) {
      weg = [{ etage: 'eingang', station: reiter || 'ohne Reiter' }];
      weg.push({ etage: etage === 'unbekannt' ? 'einordnung' : etage, station });
      if (faehigkeit || schritte > 0) {
        weg.push({ etage: 'ausfuehrung', station: schritte > 1 ? schritte + ' Schritte' : (faehigkeit || '1 Schritt'),
                   ms: hopAnzahl > 0 ? Math.round(hopMs || 0) : null });
      }
      if (freigabe) weg.push({ etage: 'pruefung', station: 'freigabe: ' + freigabe, farbe: FREIGABE_FARBE[freigabe] || '#ffd54f' });
      weg.push({ etage: 'ergebnis', station: bereich ? bereich : AUSGAENGE[ausgang].name, farbe: AUSGAENGE[ausgang].farbe });
    }

    // Messlatte: Kennung des Satzes (fuer das Urteil) und das Urteil des Betreibers.
    const spur = typeof satz.trace_id === 'string' && satz.trace_id ? satz.trace_id
      : (String(id).indexOf('ent_') === 0 ? String(id).slice(4) : '');
    return {
      spur, urteil: e.urteil === 'richtig' || e.urteil === 'falsch' ? e.urteil : '',
      sollBereich: String(e.soll_bereich || ''),
      // Schritt 2b-0: welche Teile des Ereignisses das Gehirn hatte; null = nicht erfasst.
      wusste: Array.isArray(e.wusste) ? e.wusste.filter(x => typeof x === 'string') : null,
      eingabeArt: typeof e.eingabe_art === 'string' ? e.eingabe_art : '',
      kontextHinweise: Array.isArray(e.kontext_hinweise) ? e.kontext_hinweise.filter(x => typeof x === 'string') : [],
      gemessen,
      id, ts: zahl(e.ts) || zahl(satz.ts) || 0, reiter, bereich, art: etage, station, ausgang,
      text: typeof satz.intent === 'string' ? satz.intent : '',
      // Rueckmeldung an den Nutzer (01.12.2026): Wortlaut nur in der lokalen Ansicht, sonst leer.
      rueckmeldung: typeof e.rueckmeldung === 'string' ? e.rueckmeldung : '',
      rueckmeldungLaenge: zahl(e.rueckmeldung_laenge),
      // Baustufe B: Stand des Bereichs aus der Bereichs-Spur ('' = keine Spur).
      bereichStand: STAND_NAMEN[e.bereich_stand] ? e.bereich_stand : '',
      faehigkeit, schritte, ok: typeof e.ok === 'boolean' ? e.ok : null,
      dauerMs: zahl(e.dauer_ms), nurReiter: e.bereich_quelle === 'reiter' || e.bereich_quelle === 'keiner',
      freigabe, weg,
    };
  }

  // Befehle aus der Graph-Antwort (/api/decision_graph/query, hoechstens die 50 neuesten von heute).
  function befehleAus(antwort) {
    const knoten = {};
    ((antwort && antwort.nodes) || []).forEach(n => { if (n && n.data) knoten[n.data.id] = n.data; });
    const satzZu = {}, bereichZu = {}, planZu = {}, hopsZu = {}, werkzeugeZu = {};
    ((antwort && antwort.edges) || []).forEach(k => {
      const d = (k && k.data) || {};
      if (d.type === 'entschieden_durch') satzZu[d.target] = d.source;
      else if (d.type === 'waehlt') bereichZu[d.source] = d.target;
      else if (d.type === 'fuehrt_zu') planZu[d.source] = d.target;
      else if (d.type === 'has_hop') (hopsZu[d.source] = hopsZu[d.source] || []).push(d.target);
      else if (d.type === 'used_tool') (werkzeugeZu[d.source] = werkzeugeZu[d.source] || []).push(d.target);
    });
    const liste = [];
    Object.keys(knoten).forEach(id => {
      const e = knoten[id];
      if (e.type !== 'entscheidung') return;
      const satz = knoten[satzZu[id]] || {};
      const bereichKnoten = knoten[bereichZu[id]];
      const bereich = bereichKnoten ? String(bereichKnoten.label || bereichKnoten.id || '') : '';
      // Schritte und Freigaben des Plans, soweit die Antwort sie mitbringt.
      const hops = (hopsZu[planZu[id]] || []).map(h => knoten[h]).filter(Boolean);
      const hopMs = hops.reduce((s, h) => s + (zahl(h.elapsed_s) || 0) * 1000, 0);
      let freigabe = '';
      hops.forEach(h => (werkzeugeZu[h.id] || []).forEach(w => {
        const status = knoten[w] && String(knoten[w].approval_status || '');
        if (status && status !== 'none' && (!freigabe || status === 'denied' || status === 'deny')) freigabe = status;
      }));
      liste.push(befehlBauen(id, e, satz, bereich, hops.length, hopMs, freigabe));
    });
    liste.sort((a, b) => b.ts - a.ts);
    return liste;
  }

  // Befehle aus den Zeilen von /api/decision_graph/etagen (bis sieben Tage, je Satz eine Zeile).
  // Dieselbe Form wie aus der Graph-Antwort. Freigabe-Staende gibt es hier nicht: im Graph steht
  // kein einziger Werkzeugaufruf (gezaehlt am 01.12.2026).
  function befehleAusZeilen(antwort) {
    const zeilen = antwort && Array.isArray(antwort.zeilen) ? antwort.zeilen : [];
    const liste = [];
    zeilen.forEach(z => {
      if (!z || typeof z !== 'object' || !z.trace_id) return;
      const satz = { trace_id: String(z.trace_id), intent: typeof z.text === 'string' ? z.text : '',
                     reiter: z.reiter || '', ts: z.ts };
      const hopAnzahl = zahl(z.hop_anzahl) || 0;
      liste.push(befehlBauen('ent_' + z.trace_id, z, satz, z.bereich ? String(z.bereich) : '',
                             hopAnzahl, hopAnzahl > 0 ? zahl(z.hop_ms) : null, ''));
    });
    liste.sort((a, b) => b.ts - a.ts);
    return liste;
  }

  // Zeitfenster der Ansicht in Sekunden. Laenger als sieben Tage lebt kein Knoten im Graphen.
  const FENSTER = [[3600, 'letzte Stunde'], [21600, 'letzte 6 Stunden'], [86400, 'letzte 24 Stunden'],
                   [604800, 'letzte 7 Tage']];

  // Name des Fensters, fuer das die Antwort gilt (nicht fuer das, was gerade ausgewaehlt ist).
  function fensterNameAus(sekunden) {
    if (zahl(sekunden) === null) return '';
    const f = FENSTER.find(x => x[0] === sekunden);
    return f ? f[1] : 'letzte ' + sekunden + ' s';
  }
  // Eine Antwort gilt nur fuer das Fenster, fuer das sie gefragt wurde. Kommt sie nach einem
  // Wechsel des Fensters an, ist sie veraltet und wird verworfen.
  function antwortPasst(antwort, seitS) { return !!antwort && antwort.fenster_s === seitS; }
  // Scheitert die Abfrage, steht diese Meldung anstelle der Ansicht (Entwurf 5.4).
  function ladeMeldung(fehler) {
    return fehler ? 'Abfrage gescheitert (' + fehler + '). „Neu laden“ versucht es erneut.' : '';
  }

  // Die Zeile ueber der Ansicht: was gezeigt wird und was fehlt. `befehle`/`gruppen` nach dem Filter.
  function zaehlText(antwort, befehle, gruppen, fensterName) {
    const a = antwort || {}, n = befehle.length, w = gruppen.length;
    const saetze = n === 1 ? '1 Satz' : n + ' Sätze';
    const wege = w === 1 ? '1 Weg' : w === 0 ? '0 Wege' : w + ' verschiedene Wege';
    const geliefert = zahl(a.geliefert) !== null ? a.geliefert : n;
    const gefiltert = n !== geliefert ? ' · gefiltert' : '';
    if (!a.connected) return 'Graph nicht verbunden: höchstens die letzten 200 Sätze aus dem Speicher · ' + wege + gefiltert;
    const begrenzt = zahl(a.gesamt) !== null && a.gesamt > geliefert;
    if (begrenzt && !gefiltert) return 'die neuesten ' + geliefert + ' von ' + a.gesamt + ' Sätzen · ' + fensterName + ' · ' + wege;
    return saetze + (begrenzt ? ' · aus den neuesten ' + geliefert + ' von ' + a.gesamt : '') + ' · ' + fensterName +
      ' · ' + wege + gefiltert;
  }

  // Was die Ansicht ueber den Bereich sagt: den Stand der Spur; "nicht gemeldet", wenn der Satz
  // an einen Bereich uebergeben wurde und keine Spur hat; sonst nichts (der Satz ist im Gehirn
  // selbst erledigt worden, da gibt es nichts zu melden).
  function bereichStandText(befehl) {
    if (!befehl) return '';
    if (befehl.bereichStand) return STAND_NAMEN[befehl.bereichStand];
    return befehl.ausgang === 'angenommen' ? 'nicht gemeldet' : '';
  }

  // Urteile des Betreibers ueber die Saetze eines Wegs.
  function urteilZahlen(gruppe) {
    const out = { richtig: 0, falsch: 0, offen: 0 };
    ((gruppe && gruppe.befehle) || []).forEach(b => { out[b.urteil === 'richtig' || b.urteil === 'falsch' ? b.urteil : 'offen']++; });
    return out;
  }

  // filter: { seitS: Sekunden oder 0 fuer alle, jetztS, arten: Set oder null, ausgang: Kennung oder '' }
  function filtern(befehle, filter) {
    const f = filter || {};
    const grenze = f.seitS ? (f.jetztS || Date.now() / 1000) - f.seitS : null;
    return befehle.filter(b =>
      (grenze === null || b.ts >= grenze) &&
      (!f.arten || f.arten.has(b.art)) &&
      (!f.ausgang || b.ausgang === f.ausgang));
  }

  // Gleiche Wege zusammenlegen. Die Faehigkeit gehoert nicht zum Schluessel: ein Muster mit zehn
  // Faehigkeiten bleibt ein Strang, die Faehigkeiten stehen in der Liste der Befehle.
  function schluessel(b) {
    // Die Folge der Etagen gehoert dazu: ein Buendel hat einen gemeinsamen Weg durch das Haus.
    const pruefung = b.weg.find(p => p.etage === 'pruefung');
    return [b.reiter, b.art, b.station, b.weg.map(p => p.etage).join('>'),
            pruefung ? pruefung.station : '', b.ausgang, b.bereich].join('|');
  }
  function buendeln(befehle) {
    const gruppen = new Map();
    befehle.forEach(b => {
      const key = schluessel(b);
      let g = gruppen.get(key);
      if (!g) {
        g = { key, art: b.art, station: b.station, reiter: b.reiter, bereich: b.bereich, ausgang: b.ausgang,
              weg: b.weg.map(p => Object.assign({}, p)), befehle: [] };
        gruppen.set(key, g);
      }
      g.befehle.push(b);
    });
    const out = Array.from(gruppen.values());
    out.forEach(g => {
      // Die Station der Ausfuehrung nennt im Buendel die Faehigkeit nur, wenn alle dieselbe haben.
      const stelle = g.weg.find(p => p.etage === 'ausfuehrung');
      if (stelle) {
        const namen = Array.from(new Set(g.befehle.map(b => (b.weg.find(p => p.etage === 'ausfuehrung') || {}).station)));
        stelle.station = namen.length === 1 ? namen[0] : namen.length + ' verschiedene';
        stelle.ms = null;
      }
      // Je Stufe: mittlere Dauer ueber die Befehle, die dort gemessen sind; Station nur, wenn alle
      // dieselbe haben (z. B. die Klasse der Einordnung kann je Satz anders sein).
      g.weg.forEach((p, i) => {
        if (p.etage === 'ausfuehrung') { const ms = g.befehle.map(b => b.weg[i] && b.weg[i].ms).filter(x => typeof x === 'number');
          p.ms = ms.length ? Math.round(ms.reduce((s, x) => s + x, 0) / ms.length) : null; return; }
        const namen = Array.from(new Set(g.befehle.map(b => b.weg[i] && b.weg[i].station)));
        if (namen.length > 1) p.station = namen.length + ' verschiedene';
        const ms = g.befehle.map(b => b.weg[i] && b.weg[i].ms).filter(x => typeof x === 'number');
        p.ms = ms.length ? Math.round(ms.reduce((s, x) => s + x, 0) / ms.length) : null;
      });
      const mit = g.befehle.filter(b => b.dauerMs !== null);
      g.mittelMs = mit.length ? Math.round(mit.reduce((s, b) => s + b.dauerMs, 0) / mit.length) : null;
    });
    out.sort((a, b) => b.befehle.length - a.befehle.length || (a.key < b.key ? -1 : 1));
    return out;
  }

  // Stufe 2 der Ansicht: ein Weg flach. Je Satz acht Zellen in der Reihenfolge der Etagen, dazu im
  // Kopf die Mittelwerte des Buendels. `anteil` = Dauer im Verhaeltnis zur laengsten gemessenen
  // Stufe des ganzen Wegs, damit die Balken der Saetze untereinander vergleichbar sind.
  function wegZeilen(gruppe) {
    const befehle = (gruppe && gruppe.befehle) || [];
    let max = 0;
    befehle.forEach(b => b.weg.forEach(p => { if (typeof p.ms === 'number' && p.ms > max) max = p.ms; }));
    const zellen = weg => ETAGEN.map(e => {
      const p = (weg || []).find(x => x.etage === e.id);
      if (!p) return { etage: e.id, da: false, station: '', ms: null, anteil: 0, ohneTreffer: false };
      const ms = typeof p.ms === 'number' ? p.ms : null;
      const zelle = { etage: e.id, da: true, station: String(p.station || ''), ms,
                      anteil: ms !== null && max > 0 ? ms / max : 0, ohneTreffer: !!p.ohneTreffer };
      if (p.farbe) zelle.farbe = p.farbe;
      return zelle;
    });
    return { kopf: zellen(gruppe && gruppe.weg), zeilen: befehle.map(b => ({ befehl: b, zellen: zellen(b.weg) })) };
  }

  // Stufe 3 der Ansicht: ein Satz als Kette von Kaesten. `baum` = Antwort von
  // /api/decision_graph/satz/<spur> oder null (noch nicht geladen, Abfrage gescheitert).
  //   Kasten 'etage'    Name der Etage, Station, Dauer
  //   Kasten 'schritt'  Faehigkeit, Ziel, Dauer, ok, darunter die Werkzeugaufrufe
  //   Kasten 'ergebnis' am Ende
  // Werkzeuge bekommen kein Zeichen fuer Erfolg: der Graph speichert ihn nicht.
  // fehlerStelle: Index des ersten gescheiterten Schritts; ohne Schritte die Etage, die entschied,
  // wenn der Ausgang Fehler ist. Sonst null - geraten wird nicht.
  function satzKette(befehl, baum) {
    const namen = id => (ETAGEN.find(e => e.id === id) || { name: id }).name;
    const schritte = baum && Array.isArray(baum.schritte) ? baum.schritte.filter(s => s && typeof s === 'object') : [];
    const schrittKaesten = schritte.map((s, i) => ({
      art: 'schritt', titel: String(s.capability || 'Schritt ' + (i + 1)), unter: String(s.target || ''),
      ms: zahl(s.elapsed_s) !== null ? Math.round(s.elapsed_s * 1000) : null,
      ok: typeof s.ok === 'boolean' ? s.ok : null,
      werkzeuge: (Array.isArray(s.werkzeuge) ? s.werkzeuge : []).filter(w => w && typeof w === 'object').map(w => {
        const zusatz = [];
        if (w.incomplete) zusatz.push('unvollständig');
        if (w.approval_status && w.approval_status !== 'none') zusatz.push('Freigabe: ' + w.approval_status);
        if (w.risk_level && w.risk_level !== 'none') zusatz.push('Risiko: ' + w.risk_level);
        return { name: String(w.tool || '?'), ms: zahl(w.elapsed_ms), zusatz: zusatz.join(' · ') };
      }),
    }));
    const kaesten = [];
    let gesetzt = !schrittKaesten.length;
    const setzen = () => { if (!gesetzt) { schrittKaesten.forEach(k => kaesten.push(k)); gesetzt = true; } };
    ((befehl && befehl.weg) || []).forEach(p => {
      if (p.etage === 'ausfuehrung' && schrittKaesten.length) { setzen(); return; }
      if (p.etage === 'pruefung' || p.etage === 'ergebnis') setzen();     // Weg ohne Etage Ausfuehrung
      const kasten = { art: p.etage === 'ergebnis' ? 'ergebnis' : 'etage', etage: p.etage, titel: namen(p.etage),
                       unter: p.ohneTreffer ? 'kein Treffer' : String(p.station || ''),
                       ms: typeof p.ms === 'number' ? p.ms : null, ok: null };
      if (p.ohneTreffer) kasten.ohneTreffer = true;
      if (p.farbe) kasten.farbe = p.farbe;
      kaesten.push(kasten);
    });
    setzen();
    if (!baum) return { kaesten, fehlerStelle: null, hinweis: 'Schritte nicht geladen' };
    let fehlerStelle = kaesten.findIndex(k => k.art === 'schritt' && k.ok === false);
    if (fehlerStelle < 0) fehlerStelle = null;
    const fehler = befehl && befehl.ausgang === 'fehler';
    if (fehlerStelle === null && fehler && !schrittKaesten.length) {
      const entschied = befehl.art === 'unbekannt' ? 'einordnung' : befehl.art;
      const stelle = kaesten.findIndex(k => k.art === 'etage' && k.etage === entschied);
      if (stelle >= 0) fehlerStelle = stelle;
    }
    return { kaesten, fehlerStelle, hinweis: fehler && fehlerStelle === null ? 'Stelle des Fehlers nicht gespeichert' : '' };
  }

  // Spuren (Breite): je entscheidender Station ein Platz zwischen -0.5 und 0.5, nach Art gruppiert.
  function spuren(befehle) {
    const jeArt = {};
    befehle.forEach(b => { (jeArt[b.art] = jeArt[b.art] || new Set()).add(b.station); });
    const reihe = [];
    Object.keys(ARTEN).forEach(art => {
      if (!jeArt[art]) return;
      const fest = STATIONEN[art] || [];
      const namen = Array.from(jeArt[art]).sort((a, b) => {
        const ia = fest.indexOf(a), ib = fest.indexOf(b);
        return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib) || (a < b ? -1 : a > b ? 1 : 0);
      });
      if (reihe.length) reihe.push(null);            // Luecke zwischen zwei Arten
      namen.forEach(n => reihe.push({ art, station: n }));
    });
    const out = {};
    const n = reihe.length;
    reihe.forEach((s, i) => { if (s) out[s.art + '|' + s.station] = n <= 1 ? 0 : i / (n - 1) - 0.5; });
    return out;
  }

  // Bahnen (Tiefe): je Bereich ein Platz zwischen -0.5 und 0.5; haeufige Bereiche vorn.
  function bahnen(befehle) {
    const anzahl = {};
    befehle.forEach(b => [b.reiter || OHNE_BEREICH, b.bereich || b.reiter || OHNE_BEREICH].forEach(k => {
      anzahl[k] = (anzahl[k] || 0) + 1; }));
    const namen = Object.keys(anzahl).sort((a, b) =>
      (a === OHNE_BEREICH) - (b === OHNE_BEREICH) || anzahl[b] - anzahl[a] || (a < b ? -1 : 1));
    const out = {};
    namen.forEach((k, i) => { out[k] = namen.length <= 1 ? 0 : 0.5 - i / (namen.length - 1); });
    return out;
  }

  // Die Teile eines Ereignisses in der Reihenfolge der Anzeige: was die App schickt, dann was das
  // Gehirn ergaenzt. Der Name links ist die Kennung aus dem Vertrag (core/satz_ereignis.py).
  const WISSEN = [
    ['reiter', 'Reiter'], ['ansicht', 'Ansicht'], ['vorheriger_reiter', 'vorheriger Reiter'],
    ['bubble', 'Bubble'], ['karten', 'Karten'], ['auswahl', 'Auswahl'], ['blick', 'Blick'],
    ['blick_element', 'Element im Blick'],
    ['eingabe', 'Eingabeart'], ['abschrift', 'Abschrift'], ['sitzung', 'Sitzung'],
    ['verlauf', 'Verlauf'], ['offen', 'Offenes'], ['zuletzt_geaendert', 'letzte Änderungen'],
    ['kandidaten', 'Kandidaten'], ['erinnerung', 'Erinnerung'],
  ];
  const EINGABE_NAMEN = { getippt: 'getippt', gesprochen: 'gesprochen', knopf: 'Knopf', agent: 'Agent',
                          unbekannt: 'unbekannt' };

  // Fuer einen Befehl: je Teil, ob das Gehirn ihn hatte. null, wenn der Satz aelter ist als 2b-0.
  function wissenListe(b) {
    if (!b || !Array.isArray(b.wusste)) return null;
    const hatte = new Set(b.wusste);
    return WISSEN.map(([id, name]) => ({ id, name, da: hatte.has(id) }));
  }

  // Messlatte in einem Satz, aus der Antwort von /api/messlatte.
  function quoteText(z) {
    if (!z || typeof z.beurteilt !== 'number') return '';
    if (!z.beurteilt) return 'noch nichts beurteilt';
    return z.richtig + ' von ' + z.beurteilt + ' richtig';
  }

  function dauerText(ms) {
    if (typeof ms !== 'number') return '–';
    if (ms < 1000) return Math.round(ms) + ' ms';
    // Ab einer Minute in Minuten: ein Schritt eines Agenten dauert oft laenger als ein Satz.
    return ms < 60000 ? (ms / 1000).toFixed(1).replace('.', ',') + ' s' : (ms / 60000).toFixed(1).replace('.', ',') + ' min';
  }
  function alterText(ts, jetztS) {
    if (!ts) return '';
    const s = Math.max(0, Math.round((jetztS || Date.now() / 1000) - ts));
    if (s < 60) return 'vor ' + s + ' s';
    if (s < 3600) return 'vor ' + Math.floor(s / 60) + ' min';
    if (s < 86400) return 'vor ' + Math.floor(s / 3600) + ' h';
    return 'vor ' + Math.floor(s / 86400) + ' T';
  }

  // Woher die Schritte einer Bereichs-Spur stammen (Feld herkunft der Spur).
  const HERKUNFT_TEXT = { beobachtet: 'vom Gehirn beobachtet', aufgezeichnet: 'vom Bereich aufgezeichnet', nicht_gemeldet: 'nicht gemeldet' };

  // Die Abdeckungs-Zeile der Leiste: je Bereich Auftraege mit Schritten / alle Auftraege.
  function abdeckungText(antwort) {
    if (!antwort || typeof antwort !== 'object' || !Array.isArray(antwort.bereiche)) return '';
    if (!antwort.bereiche.length) return 'Schritte: keine Aufträge im Zeitfenster';
    const zahl = n => (typeof n === 'number' ? n : 0);
    return 'Schritte: ' + antwort.bereiche.filter(b => b && typeof b === 'object')
      .map(b => b.bereich + ' ' + (zahl(b.beobachtet) + zahl(b.aufgezeichnet)) + '/' + zahl(b.auftraege)).join(' · ');
  }

  return { ETAGEN, ARTEN, HERKUNFT_TEXT, abdeckungText, AUSGAENGE, OHNE_BEREICH, FENSTER, befehleAus, befehleAusZeilen, zaehlText, urteilZahlen, wegZeilen, satzKette,
           fensterNameAus, antwortPasst, ladeMeldung, STAND_NAMEN, STAND_FARBE, bereichStandText,
           filtern, buendeln, spuren, bahnen,
           dauerText, alterText, quoteText, wissenListe, EINGABE_NAMEN };
});

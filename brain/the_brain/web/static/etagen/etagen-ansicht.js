// Etagen-Ansicht der Entscheidungen (Plan 28.11.2026, Baustufe A): die Seite.
//   Hoehe = Stufe (Etage), Breite = Art des Wegs (Spur), Tiefe = Bereich (Bahn).
// Seit dem Entwurf vom 01.12.2026 drei Stufen auf einer Buehne:
//   1 Etagen in 3D  ->  2 ein Weg flach (alle Saetze, die ihn nahmen)  ->  3 ein Satz flach.
// Die Ansicht laedt ihre Daten selbst (/api/decision_graph/etagen, bis sieben Tage) und sagt in
// der Leiste, wie viele Saetze sie zeigt und wie viele fehlen. Die flachen Stufen zeichnet
// etagen-flach.js als HTML-Text.
// three.js wird erst beim ersten Oeffnen geladen und beim Schliessen wieder freigegeben.
// Gezeichnet wird nur bei Aenderung (Drehen, neue Daten, Auswahl), nie dauernd.
// Ohne three.js oder ohne WebGL bleibt die Liste rechts benutzbar.
(function () {
  'use strict';
  const L = window.EtagenLogik;
  const BASIS = '/static/etagen/';
  const BREITE = 760, TIEFE = 330, ABSTAND = 74, MAX_STRAENGE = 150;
  const TAKT_KURZ_MS = 15000, TAKT_LANG_MS = 60000;   // Auffrischen: bis 6 Stunden / ab 24 Stunden
  const BLICKE = { schraeg: [620, 420, 1250], vorn: [0, 0, 1650], seite: [1650, 0, 0.1], oben: [0, 1650, 0.1] };

  let z = null;          // Zustand der offenen Ansicht
  let stilDa = false;

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function stil() {
    if (stilDa) return;
    stilDa = true;
    const el = document.createElement('style');
    el.textContent = `
      .etg { position:absolute; inset:0; display:grid; grid-template-columns:1fr 340px; font:12px/1.4 system-ui,"Segoe UI",sans-serif; color:#e3e8ef; }
      .etg-links { position:relative; min-width:0; overflow:hidden; }
      .etg-buehne, .etg-schilder { position:absolute; inset:0; }
      .etg-schilder { pointer-events:none; overflow:hidden; }
      .etg-schild { position:absolute; white-space:nowrap; transform:translate(-50%,-50%); font-size:10px; color:#9fb0c4; text-shadow:0 0 4px #0b0f17,0 0 4px #0b0f17,0 0 6px #0b0f17; }
      .etg-schild.etage { transform:translate(-100%,-50%); font-size:12px; font-weight:600; color:#e3e8ef; padding-right:12px; text-align:right; }
      .etg-schild.etage small { display:block; font-weight:400; font-size:10px; color:#7f8b9b; }
      .etg-schild.bahn { font-size:11px; color:#ffb199; font-weight:600; }
      .etg-schild.wahl { font-size:11px; color:#fff; background:rgba(11,15,23,.8); padding:1px 5px; border-radius:4px; transform:translate(10px,-50%); }
      .etg-leiste { position:absolute; left:10px; top:8px; right:10px; display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
      .etg button, .etg select { background:#17202e; color:#e3e8ef; border:1px solid #2b3a50; border-radius:6px; padding:3px 8px; font:inherit; cursor:pointer; }
      .etg button.an { border-color:currentColor; background:#1e2b3e; }
      .etg button.aus { opacity:.4; }
      .etg-punkt { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:5px; }
      .etg-seite { background:#111824; border-left:1px solid #223044; padding:12px 14px; overflow:auto; min-height:0; }
      .etg-seite h3 { margin:0 0 8px; font-size:13px; }
      .etg-klein { color:#8894a6; font-size:11px; }
      .etg-zeile { padding:6px 8px; border-radius:6px; cursor:pointer; border:1px solid transparent; }
      .etg-zeile:hover { background:#18222f; border-color:#2b3a50; }
      .etg-seite table { width:100%; border-collapse:collapse; margin-top:8px; }
      .etg-seite td { padding:4px; border-top:1px solid #1f2b3b; vertical-align:top; }
      .etg-seite td.r { text-align:right; white-space:nowrap; color:#b7c2d0; }
      .etg-seite a { color:#7fb7ff; cursor:pointer; }
      .etg-fuss { position:absolute; left:10px; bottom:6px; color:#6f7b8c; font-size:10px; }
      .etg-hinweis { position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); color:#8894a6; text-align:center; }
      .etg-stand { color:#ffb74d; }
      .etg-flach { position:absolute; inset:74px 0 0 0; overflow:auto; padding:6px 16px 20px; display:none; background:#0b0f17; }
      .etg-flach a { color:#7fb7ff; cursor:pointer; }
      .etg-flach h3 { margin:8px 0 4px; font-size:14px; }
      .etg-flach h4 { margin:0 0 4px; font-size:12px; color:#b7c2d0; }
      .etg-kette { margin:6px 0 10px; color:#b7c2d0; }
      .etg-gedaempft { opacity:.55; }
      .etg-flach-tabelle { width:100%; border-collapse:collapse; }
      .etg-flach-tabelle th { text-align:left; font-weight:600; font-size:11px; color:#9fb0c4; padding:4px 6px; border-bottom:1px solid #223044; position:sticky; top:0; background:#0b0f17; }
      .etg-flach-tabelle td { padding:6px; border-top:1px solid #1f2b3b; vertical-align:top; min-width:64px; }
      .etg-flach-tabelle td.etg-satz { min-width:260px; max-width:420px; }
      .etg-flach-tabelle tr[data-b] { cursor:pointer; }
      .etg-flach-tabelle tr[data-b]:hover { background:#141d2a; }
      .etg-mittel td { color:#9fb0c4; background:#0f1622; }
      .etg-balken { height:5px; border-radius:2px; margin-bottom:3px; }
      .etg-rueck { color:#c9d3df; margin-top:3px; }
      .etg-mehr { display:inline-block; margin-top:10px; }
      .etg-kaesten { display:flex; flex-wrap:wrap; align-items:flex-start; gap:6px; margin:12px 0; }
      .etg-kasten { border:1px solid #2b3a50; border-radius:6px; padding:6px 9px; background:#111824; max-width:240px; }
      .etg-kasten.etg-rot { border:2px solid #ef5350; background:#2a1516; }
      .etg-pfeil { color:#5d6b7d; padding-top:8px; }
      .etg-werkzeug { color:#9fb0c4; font-size:11px; margin-top:3px; }
      .etg-block { margin:12px 0; padding:8px 10px; border:1px solid #223044; border-radius:6px; max-width:760px; }
      .etg-herkunft { font-size:11px; }
      .etg-herkunft-beobachtet { color:#7fb7ff; }
      .etg-herkunft-aufgezeichnet { color:#b7c2d0; }
      .etg-herkunft-nicht_gemeldet { color:#ffb74d; }
      .etg-spur { margin-top:8px; padding-top:8px; border-top:1px solid #1f2b3b; }
      .etg-spur:first-of-type { border-top:0; padding-top:0; }
      .etg-spur-schritte { border-collapse:collapse; margin:6px 0; }
      .etg-spur-schritte td { padding:2px 8px 2px 0; vertical-align:top; }
      .etg-spur-schritte td.r { text-align:right; color:#b7c2d0; white-space:nowrap; }
      .etg-spur-schritte tr.etg-rot td { color:#ff8a80; }
    `;
    document.head.appendChild(el);
  }

  const geladen = {};
  function skript(name) {
    if (!geladen[name]) {
      geladen[name] = new Promise((ja, nein) => {
        const el = document.createElement('script');
        el.src = BASIS + name; el.onload = ja;
        el.onerror = () => { delete geladen[name]; nein(new Error(name + ' nicht geladen')); };
        document.head.appendChild(el);
      });
    }
    return geladen[name];
  }

  // ── Oeffnen und Schliessen ────────────────────────────────────────────
  async function oeffnen(behaelter) {
    if (z || !behaelter || !L) return;
    stil();
    const wurzel = document.createElement('div');
    wurzel.className = 'etg';
    wurzel.innerHTML =
      '<div class="etg-links"><div class="etg-buehne"></div><div class="etg-schilder"></div>' +
      '<div class="etg-hinweis"></div><div class="etg-flach"></div><div class="etg-leiste"></div>' +
      '<div class="etg-fuss">Höhe = Stufe · Breite = Art des Wegs · Tiefe = Bereich · Ziehen dreht, Rad zoomt, Klick wählt</div></div>' +
      '<div class="etg-seite"></div>';
    behaelter.appendChild(wurzel);
    z = {
      behaelter, wurzel, drei: null,
      buehne: wurzel.querySelector('.etg-buehne'), schilder: wurzel.querySelector('.etg-schilder'),
      hinweis: wurzel.querySelector('.etg-hinweis'), seite: wurzel.querySelector('.etg-seite'),
      flach: wurzel.querySelector('.etg-flach'), fuss: wurzel.querySelector('.etg-fuss'),
      gebuendelt: true, seitS: 86400, arten: new Set(Object.keys(L.ARTEN)), ausgang: '',
      gruppeKey: null, befehlId: null, signatur: null,
      stufe: 1, sichtbar: 200, baum: null, baumSpur: null,      // 1 Etagen, 2 Weg flach, 3 Satz flach
      antwort: null, abdeckung: null, ladeFehler: '', zeitgeber: null,
      mess: null, tafel: false, falschOffen: false,     // Messlatte: Zahlen, Tafel offen, Soll-Wahl offen
      alle: [], befehle: [], gruppen: [], straenge: [], feste: [], wahl: [], bildOffen: false,
    };
    leiste();
    messLaden();
    laden();
    takten();
    const meins = z;
    try {
      await skript('three.min.js');
      await skript('OrbitControls.js');
      if (z !== meins) return;                       // inzwischen geschlossen
      buehneBauen();
    } catch (e) {
      if (z === meins) z.hinweis.textContent = '3D nicht verfügbar (' + e.message + '). Die Liste rechts zeigt dieselben Daten.';
    }
    if (z === meins) neuZeichnen(true);
  }

  function schliessen() {
    if (!z) return;
    if (z.zeitgeber) clearInterval(z.zeitgeber);
    const d = z.drei;
    if (d) {
      d.beobachter.disconnect();
      d.steuer.dispose();
      [d.geruest, d.strangGruppe].forEach(leeren);
      d.renderer.dispose();
      if (d.renderer.forceContextLoss) d.renderer.forceContextLoss();
    }
    z.wurzel.remove();
    z = null;
  }

  function leeren(gruppe) {
    while (gruppe.children.length) {
      const c = gruppe.children.pop();
      if (c.geometry) c.geometry.dispose();
      if (c.material) c.material.dispose();
    }
  }

  function buehneBauen() {
    const T = window.THREE;
    let renderer;
    try { renderer = new T.WebGLRenderer({ antialias: true }); }
    catch (e) { z.hinweis.textContent = '3D nicht verfügbar (kein WebGL). Die Liste rechts zeigt dieselben Daten.'; return; }
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setClearColor(0x0b0f17);
    z.buehne.appendChild(renderer.domElement);
    const szene = new T.Scene();
    const kamera = new T.PerspectiveCamera(32, 1, 1, 8000);
    const steuer = new T.OrbitControls(kamera, renderer.domElement);
    steuer.addEventListener('change', anfordern);
    szene.add(new T.AmbientLight(0xffffff, 0.8));
    const licht = new T.DirectionalLight(0xffffff, 0.55); licht.position.set(300, 600, 400); szene.add(licht);
    const geruest = new T.Group(), strangGruppe = new T.Group();
    szene.add(geruest); szene.add(strangGruppe);
    const beobachter = new ResizeObserver(groesse);
    z.drei = { T, renderer, szene, kamera, steuer, geruest, strangGruppe, beobachter,
               strahl: new T.Raycaster(), maus: new T.Vector2(), v: new T.Vector3() };
    beobachter.observe(z.buehne);
    blick('schraeg');
    let unten = null;
    renderer.domElement.addEventListener('pointerdown', e => { unten = [e.clientX, e.clientY]; });
    renderer.domElement.addEventListener('pointerup', e => {
      if (!z || !unten || Math.hypot(e.clientX - unten[0], e.clientY - unten[1]) > 4) return;
      const d = z.drei, r = renderer.domElement.getBoundingClientRect();
      d.maus.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
      d.strahl.setFromCamera(d.maus, d.kamera);
      const treffer = d.strahl.intersectObjects(d.strangGruppe.children.filter(m => m.material.opacity > 0.1))[0];
      if (!treffer) { z.gruppeKey = null; z.befehlId = null; hervorheben(); seiteZeigen(); return; }
      const einzeln = treffer.object.userData.befehl;
      if (einzeln) satzOeffnen(einzeln.id, treffer.object.userData.gruppe.key);
      else wegOeffnen(treffer.object.userData.gruppe.key);
    });
    groesse();
  }

  // Die Leiste bricht bei schmalem Fenster um; die flache Ansicht beginnt immer darunter.
  function flachOben() {
    if (!z || !z.flach) return;
    const leiste = z.wurzel.querySelector('.etg-leiste');
    const h = leiste ? leiste.offsetHeight : 0;
    if (h) z.flach.style.top = Math.max(74, h + 16) + 'px';
  }

  function groesse() {
    flachOben();
    if (!z || !z.drei) return;
    const b = z.buehne.clientWidth, h = z.buehne.clientHeight;
    if (!b || !h) return;
    z.drei.renderer.setSize(b, h); z.drei.kamera.aspect = b / h; z.drei.kamera.updateProjectionMatrix();
    anfordern();
  }

  function blick(name) {
    if (!z || !z.drei) return;
    const p = BLICKE[name] || BLICKE.schraeg, d = z.drei;
    d.kamera.position.set(p[0] - 60, p[1], p[2]); d.steuer.target.set(-60, 0, 0); d.steuer.update();
    anfordern();
  }

  // ── Zeichnen nur bei Bedarf ───────────────────────────────────────────
  function anfordern() {
    if (!z || !z.drei || z.bildOffen) return;
    z.bildOffen = true;
    requestAnimationFrame(() => {
      if (!z || !z.drei) return;
      z.bildOffen = false;
      const d = z.drei, b = z.buehne.clientWidth, h = z.buehne.clientHeight;
      d.renderer.render(d.szene, d.kamera);
      z.feste.concat(z.wahl).forEach(s => {
        d.v.copy(s.ort).project(d.kamera);
        s.el.style.left = ((d.v.x + 1) / 2 * b) + 'px'; s.el.style.top = ((1 - d.v.y) / 2 * h) + 'px';
        s.el.style.display = d.v.z < 1 ? '' : 'none';
      });
    });
  }

  function schild(html, ort, klasse, liste) {
    const el = document.createElement('div');
    el.className = 'etg-schild ' + (klasse || ''); el.innerHTML = html; z.schilder.appendChild(el);
    liste.push({ el, ort });
  }

  const hoehe = id => ((L.ETAGEN.length - 1) / 2 - L.ETAGEN.findIndex(e => e.id === id)) * ABSTAND;

  // ── Daten ─────────────────────────────────────────────────────────────
  // Die Seite reichte frueher die Antwort von /api/decision_graph/query herein (hoechstens die 50
  // neuesten Saetze von heute). Die Ansicht laedt jetzt selbst; der Aufruf bleibt ohne Wirkung.
  function daten() {}

  // Der Name gilt fuer das Fenster der geladenen Antwort, nicht fuer das gerade ausgewaehlte.
  const fensterName = () => (z.antwort ? L.fensterNameAus(z.antwort.fenster_s) : L.fensterNameAus(z.seitS));

  // erzwungen: der Betreiber hat es ausgeloest (Fenster gewechselt, "Neu laden", "Zurueck").
  // Sonst ist es der Takt; dessen Antwort wird in Stufe 2 und 3 verworfen.
  const ABDECKUNG_MAX_MS = 4000;
  async function laden(erzwungen) {
    const meins = z;
    if (!meins) return;
    const seit = meins.seitS;
    // Die Abdeckung ist eine eigene, nachrangige Abfrage: sie startet zugleich mit der Hauptabfrage,
    // wartet nur hoechstens ABDECKUNG_MAX_MS und leert bei Fehler oder Abbruch nur ihre Zeile (nie
    // ladeFehler). Im Takt ausserhalb von Stufe 1 wird ihre Antwort ohnehin verworfen: gar nicht fragen.
    const abdeckungFrage = (z.stufe > 1 && !erzwungen) ? Promise.resolve(null) : (async () => {
      const abbruch = new AbortController();
      const frist = setTimeout(() => abbruch.abort(), ABDECKUNG_MAX_MS);
      try {
        const r2 = await fetch('/api/decision_graph/abdeckung?seit_s=' + seit, { signal: abbruch.signal });
        if (!r2.ok) return null;
        const a2 = await r2.json();
        return L.antwortPasst(a2, seit) ? a2 : null;
      } catch (e) { return null; } finally { clearTimeout(frist); }
    })();
    let antwort = null, fehler = '';
    try {
      const r = await fetch('/api/decision_graph/etagen?seit_s=' + seit + '&limit=2000');
      if (!r.ok) throw new Error(String(r.status));
      antwort = await r.json();
    } catch (e) {
      fehler = /^\d+$/.test(e.message) ? e.message : 'keine Verbindung';
    }
    const abdeckung = await abdeckungFrage;
    if (z !== meins) return;                                         // inzwischen geschlossen
    // Antwort oder Fehler einer Anfrage fuer ein inzwischen abgewaehltes Fenster: verwerfen.
    if (antwort ? !L.antwortPasst(antwort, meins.seitS) : seit !== meins.seitS) return;
    if (z.stufe > 1 && !erzwungen) return;                           // nicht unter den Haenden neu zeichnen
    z.abdeckung = abdeckung;
    if (antwort) {
      z.antwort = antwort; z.ladeFehler = '';
      z.alle = L.befehleAusZeilen(antwort);
      z.textAus = !!antwort.text_ausgeblendet;
    } else {
      // Die Meldung steht anstelle der Ansicht: keine alten Daten unter einer neuen Beschriftung.
      z.ladeFehler = fehler; z.antwort = null; z.alle = [];
    }
    const signatur = z.seitS + '|' + z.ladeFehler + '|' +
      (z.antwort ? z.antwort.gesamt + '/' + z.antwort.geliefert + '/' + z.antwort.connected : '') + '|' +
      z.alle.map(b => b.id + ':' + b.ok + ':' + b.dauerMs + ':' + b.bereich + ':' + b.urteil + ':' + b.sollBereich + ':' + b.bereichStand).join(',');
    if (signatur !== z.signatur) { z.signatur = signatur; neuZeichnen(false); } else zaehlen();
  }

  // Auffrischen nur in Stufe 1 und nur, wenn die Seite sichtbar ist. In Stufe 2 und 3 wird nicht
  // unter den Haenden neu sortiert; neue Saetze erscheinen nach "Zurueck".
  function takten() {
    if (!z) return;
    if (z.zeitgeber) clearInterval(z.zeitgeber);
    z.zeitgeber = setInterval(() => {
      if (z && z.stufe === 1 && document.visibilityState === 'visible') laden();
    }, z.seitS <= 21600 ? TAKT_KURZ_MS : TAKT_LANG_MS);
  }

  // Die Zeile in der Leiste: was gezeigt wird und was fehlt.
  function zaehlen() {
    if (!z) return;
    const zahl = z.wurzel.querySelector('.etg-zahl'), stand = z.wurzel.querySelector('.etg-stand');
    if (zahl) zahl.textContent = z.ladeFehler ? ''
      : (z.antwort ? L.zaehlText(z.antwort, z.befehle, z.gruppen, fensterName()) : 'lädt …');
    if (stand) stand.textContent = L.ladeMeldung(z.ladeFehler);
    const abd = z.wurzel.querySelector('.etg-abdeckung');
    if (abd) abd.textContent = z.ladeFehler ? '' : L.abdeckungText(z.abdeckung);
    flachOben();
  }

  function neuZeichnen(erzwingen) {
    if (!z) return;
    // Das Zeitfenster kommt aus der Abfrage; hier wird nur noch nach Art und Ausgang gefiltert.
    z.befehle = L.filtern(z.alle, { arten: z.arten, ausgang: z.ausgang });
    z.gruppen = L.buendeln(z.befehle);
    if (z.gruppeKey && !z.gruppen.some(g => g.key === z.gruppeKey)) z.gruppeKey = null;
    if (z.befehlId && !z.befehle.some(b => b.id === z.befehlId)) z.befehlId = null;
    zaehlen();
    z.hinweis.textContent = z.ladeFehler ? L.ladeMeldung(z.ladeFehler)
      : (z.drei && !z.befehle.length ? (z.antwort ? 'Keine Sätze in dieser Auswahl.' : 'lädt …') : (z.drei ? '' : z.hinweis.textContent));
    if (z.drei) szeneBauen();
    flachZeigen();
    seiteZeigen();
  }

  function szeneBauen() {
    const d = z.drei, T = d.T;
    leeren(d.geruest); leeren(d.strangGruppe);
    z.feste.splice(0).forEach(s => s.el.remove());
    z.straenge = [];
    const spur = L.spuren(z.befehle), bahn = L.bahnen(z.befehle);
    const X = k => (spur[k] || 0) * BREITE * 0.86, Z = k => (bahn[k] || 0) * TIEFE * 0.8;

    const linie = (a, b, farbe, deck) => d.geruest.add(new T.Line(new T.BufferGeometry().setFromPoints([a, b]),
      new T.LineBasicMaterial({ color: farbe, transparent: true, opacity: deck })));
    L.ETAGEN.forEach(e => {
      const y = hoehe(e.id);
      const platte = new T.Mesh(new T.PlaneGeometry(BREITE, TIEFE),
        new T.MeshBasicMaterial({ color: 0x4f6b8f, transparent: true, opacity: 0.06, side: T.DoubleSide, depthWrite: false }));
      platte.rotation.x = -Math.PI / 2; platte.position.y = y; d.geruest.add(platte);
      const rand = new T.LineSegments(new T.EdgesGeometry(new T.PlaneGeometry(BREITE, TIEFE)),
        new T.LineBasicMaterial({ color: 0x3a4d68 }));
      rand.rotation.x = -Math.PI / 2; rand.position.y = y; d.geruest.add(rand);
      schild(esc(e.name) + '<small>' + esc(e.hinweis) + '</small>', new T.Vector3(-BREITE / 2, y, TIEFE / 2), 'etage', z.feste);
    });
    // Spuren: Linie und Name auf der Etage, die entscheidet.
    // Nachbarn stehen abwechselnd hoeher und tiefer, damit sich die Namen nicht ueberdecken.
    Object.keys(spur).sort((a, b) => spur[a] - spur[b]).forEach((k, i) => {
      const teile = k.split('|'), art = teile[0], y = hoehe(art === 'unbekannt' ? 'einordnung' : art);
      linie(new T.Vector3(X(k), y, -TIEFE / 2), new T.Vector3(X(k), y, TIEFE / 2), 0x5d7696, 0.5);
      schild(esc(teile[1]), new T.Vector3(X(k), y - (i % 2 ? 22 : 9), TIEFE / 2 + 6), '', z.feste);
    });
    // Bahnen: Linie und Name auf Eingang und Ergebnis.
    Object.keys(bahn).forEach(k => ['eingang', 'ergebnis'].forEach(id => {
      linie(new T.Vector3(-BREITE / 2, hoehe(id), Z(k)), new T.Vector3(BREITE / 2, hoehe(id), Z(k)), 0xff8a65, 0.22);
      schild(esc(k), new T.Vector3(BREITE / 2 + 34, hoehe(id), Z(k)), 'bahn', z.feste);
    }));

    const punkte = (g, dx, dz) => {
      const x = X(g.art + '|' + g.station) + dx;
      const ziel = g.bereich || g.reiter || L.OHNE_BEREICH, start = g.reiter || L.OHNE_BEREICH;
      return g.weg.map((p, i) => ({ p, ort: new T.Vector3(x, hoehe(p.etage), Z(i === 0 ? start : ziel) + dz) }));
    };
    const kurve = pkt => {
      const liste = [];
      pkt.forEach((q, i) => {
        if (i > 0) { const vor = liste[liste.length - 1];
          liste.push(new T.Vector3(vor.x, vor.y - 14, vor.z)); liste.push(new T.Vector3(q.ort.x, q.ort.y + 14, q.ort.z)); }
        liste.push(q.ort);
      });
      return new T.CatmullRomCurve3(liste, false, 'catmullrom', 0.15);
    };
    const strang = (g, b, radius, dx, dz) => {
      const pkt = punkte(g, dx, dz);
      const rohr = new T.Mesh(new T.TubeGeometry(kurve(pkt), 60, radius, 8, false),
        new T.MeshLambertMaterial({ color: L.ARTEN[g.art].farbe, transparent: true, opacity: 0.9 }));
      rohr.userData = { gruppe: g, befehl: b, pkt, marken: [] };
      pkt.forEach(q => {
        // Etage nur durchlaufen (geprueft, kein Treffer): kleiner dunkler Punkt statt einer Marke.
        const klein = !!q.p.ohneTreffer;
        const m = new T.Mesh(new T.SphereGeometry(klein ? Math.max(1.4, radius * 0.8) : radius + (b ? 1.2 : 3), 12, 10),
          new T.MeshLambertMaterial({ color: klein ? '#5d7696' : (q.p.farbe || '#e6edf5'), transparent: true }));
        m.position.copy(q.ort); m.userData = rohr.userData; d.strangGruppe.add(m); rohr.userData.marken.push(m);
      });
      d.strangGruppe.add(rohr); z.straenge.push(rohr);
    };

    // Wege, die Spur und Zielbahn teilen, ruecken nebeneinander.
    const gezeigt = z.gruppen.slice(0, MAX_STRAENGE), fach = {};
    gezeigt.forEach(g => { const k = g.art + '|' + g.station + '|' + (g.bereich || g.reiter); (fach[k] = fach[k] || []).push(g); });
    Object.keys(fach).forEach(k => fach[k].forEach((g, i) => {
      const n = fach[k].length, schritt = Math.min(15, 70 / n), dx = (i - (n - 1) / 2) * schritt;
      if (z.gebuendelt) strang(g, null, 1.3 + 1.7 * Math.log2(1 + g.befehle.length), dx, 0);
      else g.befehle.forEach((b, j) => strang(g, b, 0.8, dx + Math.cos(j * 2.4) * (2 + j * 0.9), Math.sin(j * 2.4) * (2 + j * 0.9)));
    }));
    hervorheben();
  }

  function gewaehlteGruppe() { return z.gruppeKey ? z.gruppen.find(g => g.key === z.gruppeKey) || null : null; }
  function gewaehlterBefehl() { return z.befehlId ? z.befehle.find(b => b.id === z.befehlId) || null : null; }

  function hervorheben() {
    if (!z || !z.drei) return;
    z.wahl.splice(0).forEach(s => s.el.remove());
    const gruppe = gewaehlteGruppe(), befehl = gewaehlterBefehl();
    let erster = null;
    z.straenge.forEach(m => {
      let an = true;
      if (befehl) an = z.gebuendelt ? m.userData.gruppe.befehle.indexOf(befehl) >= 0 : m.userData.befehl === befehl;
      else if (gruppe) an = m.userData.gruppe === gruppe;
      m.material.opacity = an ? 0.95 : 0.06;
      m.userData.marken.forEach(k => { k.material.opacity = an ? 1 : 0.06; });
      if (an && (befehl || gruppe) && !erster) erster = m;
    });
    if (erster) {
      const weg = befehl ? befehl.weg : erster.userData.gruppe.weg;
      erster.userData.pkt.forEach((q, i) => {
        const p = weg[i] || q.p;
        if (p.ohneTreffer) return;                   // durchlaufene Etagen bleiben ohne Schild
        schild(esc(p.station) + (typeof p.ms === 'number' ? ' · ' + esc(L.dauerText(p.ms)) : ''), q.ort, 'wahl', z.wahl);
      });
    }
    anfordern();
  }

  // ── Leiste oben ───────────────────────────────────────────────────────
  function leiste() {
    const box = z.wurzel.querySelector('.etg-leiste');
    const modus = document.createElement('button');
    const modusText = () => { modus.textContent = z.gebuendelt ? 'gebündelt ✓' : 'jeder Befehl einzeln ✓'; };
    modus.title = 'Gleiche Wege zu einem Strang zusammenlegen oder jeden Befehl einzeln zeigen';
    modus.onclick = () => { z.gebuendelt = !z.gebuendelt; modusText(); neuZeichnen(true); };
    modusText(); box.appendChild(modus);

    const wahl = (eintraege, wert, beiWechsel, titel) => {
      const s = document.createElement('select');
      s.title = titel;
      s.innerHTML = eintraege.map(e => '<option value="' + esc(e[0]) + '">' + esc(e[1]) + '</option>').join('');
      s.value = String(wert); s.onchange = () => beiWechsel(s.value); box.appendChild(s);
    };
    wahl(L.FENSTER, z.seitS, v => { z.seitS = Number(v); takten(); laden(true); }, 'Zeitfenster');
    wahl([['schraeg', 'Blick: schräg'], ['vorn', 'Blick: von vorn (Stufen)'], ['seite', 'Blick: von der Seite (Bereiche)'],
          ['oben', 'Blick: von oben (Grundriss)']], 'schraeg', blick, 'Fester Blick');
    wahl([['', 'Ausgang: alle']].concat(Object.keys(L.AUSGAENGE).map(k => [k, 'Ausgang: ' + L.AUSGAENGE[k].name])), '',
         v => { z.ausgang = v; neuZeichnen(true); }, 'Nach Ausgang filtern');

    Object.keys(L.ARTEN).forEach(id => {
      const a = L.ARTEN[id], k = document.createElement('button');
      k.className = 'an'; k.style.color = a.farbe;
      k.innerHTML = '<span class="etg-punkt" style="background:' + a.farbe + '"></span>' + esc(a.name);
      k.onclick = () => { if (z.arten.has(id)) z.arten.delete(id); else z.arten.add(id);
        k.className = z.arten.has(id) ? 'an' : 'aus'; neuZeichnen(true); };
      box.appendChild(k);
    });
    const neu = document.createElement('button');
    neu.textContent = 'Neu laden'; neu.title = 'Die Sätze des Zeitfensters jetzt neu holen';
    neu.onclick = neuLaden; box.appendChild(neu);
    const zahl = document.createElement('span'); zahl.className = 'etg-zahl etg-klein'; box.appendChild(zahl);
    const abd = document.createElement('span'); abd.className = 'etg-abdeckung etg-klein';
    abd.title = 'Aufträge im Zeitfenster, bei denen der Bereich Schritte geliefert hat'; box.appendChild(abd);
    const stand = document.createElement('span'); stand.className = 'etg-stand etg-klein'; box.appendChild(stand);

    const mess = document.createElement('button');
    mess.className = 'etg-mess';
    mess.title = 'Messlatte: wie oft das Gehirn richtig lag und wie lange die Etagen brauchen';
    mess.textContent = 'Messlatte';
    mess.onclick = () => { z.tafel = !z.tafel; if (z.tafel) messLaden(); seiteZeigen(); };
    box.appendChild(mess);
  }

  // ── Messlatte: Zahlen laden, Urteil speichern ─────────────────────────
  async function messLaden() {
    const meins = z;
    try {
      const r = await fetch('/api/messlatte');
      if (!r.ok) throw new Error('Antwort ' + r.status);
      const daten = await r.json();
      if (z !== meins) return;
      z.mess = daten; z.messFehler = '';
    } catch (e) {
      if (z !== meins) return;
      z.messFehler = 'Messlatte nicht erreichbar.';
    }
    const knopf = z.wurzel.querySelector('.etg-mess');
    if (knopf) knopf.textContent = 'Messlatte' + (z.mess && L.quoteText(z.mess) ? ': ' + L.quoteText(z.mess) : '');
    if (z.tafel) seiteZeigen();
  }

  async function urteilSpeichern(befehl, urteil, sollBereich) {
    const meins = z;
    z.urteilMeldung = 'speichere …'; seiteZeigen();
    try {
      const r = await fetch('/api/entscheidung/' + encodeURIComponent(befehl.spur) + '/urteil', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ urteil, soll_bereich: sollBereich || null }),
      });
      const antwort = await r.json().catch(() => ({}));
      if (z !== meins) return;
      if (!r.ok || !antwort.ok) throw new Error(antwort.error || ('Antwort ' + r.status));
      befehl.urteil = urteil; befehl.sollBereich = urteil === 'falsch' ? (sollBereich || '') : '';
      z.falschOffen = false; z.urteilMeldung = '';
      z.signatur = null;                               // beim naechsten Laden neu zeichnen
      messLaden();
    } catch (e) {
      if (z !== meins) return;
      z.urteilMeldung = 'Nicht gespeichert: ' + e.message;
    }
    seiteZeigen();
  }

  // Der Block "Was das Gehirn wusste" im Detail eines Befehls: je Teil des Ereignisses, ob er da war.
  function wissenBlock(befehl) {
    const liste = L.wissenListe(befehl);
    const kopf = '<div class="etg-klein" style="margin-top:10px">Was das Gehirn wusste</div>';
    if (!liste) return kopf + '<div class="etg-klein">Bei diesem Satz noch nicht erfasst.</div>';
    const art = befehl.eingabeArt && befehl.eingabeArt !== 'unbekannt'
      ? ' <span class="etg-klein">Eingabe: ' + esc(L.EINGABE_NAMEN[befehl.eingabeArt] || befehl.eingabeArt) + '</span>' : '';
    return kopf + '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px">' +
      liste.map(t => '<span style="padding:1px 6px;border-radius:9px;font-size:11px;border:1px solid ' +
        (t.da ? '#2e7d4f;color:#a5d6a7' : '#2b3a50;color:#5d6b7d') + '">' + (t.da ? '✓ ' : '– ') + esc(t.name) + '</span>').join('') +
      '</div>' + (art ? '<div style="margin-top:4px">' + art + '</div>' : '') +
      (befehl.kontextHinweise.length ? '<div class="etg-klein" style="margin-top:4px">Weggelassen, weil unlesbar: ' +
        esc(befehl.kontextHinweise.join(', ')) + '</div>' : '');
  }

  // Der Block "War das richtig?" im Detail eines Befehls.
  function urteilBlock(befehl) {
    if (!befehl.spur) return '';
    const stand = befehl.urteil === 'richtig' ? 'Von dir als <b style="color:#66bb6a">richtig</b> markiert.'
      : befehl.urteil === 'falsch' ? 'Von dir als <b style="color:#ef5350">falsch</b> markiert' +
        (befehl.sollBereich ? ', gehört zu <b>' + esc(befehl.sollBereich) + '</b>.' : '.')
      : 'War das der richtige Weg?';
    const bereiche = (z.mess && Array.isArray(z.mess.bereiche)) ? z.mess.bereiche : [];
    const wahl = z.falschOffen
      ? '<div style="margin-top:6px">Wohin hätte es gehört? <select data-soll><option value="">weiß ich nicht</option>' +
        bereiche.map(b => '<option value="' + esc(b) + '"' + (b === befehl.sollBereich ? ' selected' : '') + '>' + esc(b) + '</option>').join('') +
        '</select> <button data-falsch-speichern>speichern</button></div>' : '';
    return '<div class="etg-urteil" style="margin:10px 0;padding:8px;border:1px solid #223044;border-radius:6px">' +
      '<div>' + stand + '</div><div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap">' +
      '<button data-urteil="richtig" style="color:#66bb6a">richtig</button>' +
      '<button data-urteil="falsch" style="color:#ef5350">falsch</button>' +
      (befehl.urteil ? '<button data-urteil="">zurücknehmen</button>' : '') + '</div>' + wahl +
      (z.urteilMeldung ? '<div class="etg-klein" style="margin-top:6px">' + esc(z.urteilMeldung) + '</div>' : '') + '</div>';
  }

  function urteilVerdrahten(befehl) {
    z.seite.querySelectorAll('[data-urteil]').forEach(el => { el.onclick = () => {
      const u = el.dataset.urteil;
      if (u === 'falsch') { z.falschOffen = true; z.urteilMeldung = ''; seiteZeigen(); return; }
      urteilSpeichern(befehl, u, '');
    }; });
    const speichern = z.seite.querySelector('[data-falsch-speichern]');
    if (speichern) speichern.onclick = () => urteilSpeichern(befehl, 'falsch', z.seite.querySelector('[data-soll]').value);
  }

  // Die Tafel der Messlatte in der Seitenleiste. Nur Zahlen und Kennungen.
  function tafelZeigen() {
    const m = z.mess;
    const kopf = '<a data-tafel-zu>← zurück zu den Wegen</a><h3 style="margin-top:10px">Messlatte</h3>';
    if (!m) { z.seite.innerHTML = kopf + '<div class="etg-klein">' + esc(z.messFehler || 'lädt …') + '</div>'; }
    else {
      const zeile = (a, b) => '<tr><td>' + a + '</td><td class="r">' + b + '</td></tr>';
      const paar = c => c.richtig + ' richtig · ' + c.falsch + ' falsch';
      const etagen = L.ETAGEN.filter(e => m.zeit_je_etage_ms && m.zeit_je_etage_ms[e.id]);
      z.seite.innerHTML = kopf +
        '<div class="etg-klein">Die letzten ' + esc(Math.round(m.tage)) + ' Tage · ' + esc(m.saetze) + ' Sätze · ' +
        esc(m.beurteilt) + ' davon beurteilt</div>' +
        '<p style="font-size:15px;margin:10px 0">' + esc(L.quoteText(m)) +
        (m.quote !== null && m.quote !== undefined ? ' (' + Math.round(m.quote * 100) + ' %)' : '') + '</p>' +
        (m.beurteilt < 20 ? '<p class="etg-klein">Unter 20 beurteilten Sätzen sagt die Quote wenig. Markiere Sätze im Detail eines Befehls.</p>' : '') +
        (Object.keys(m.je_bereich || {}).length ? '<div class="etg-klein" style="margin-top:8px">Je Bereich</div><table>' +
          Object.keys(m.je_bereich).map(b => zeile(esc(b), esc(paar(m.je_bereich[b])))).join('') + '</table>' : '') +
        (Object.keys(m.je_art || {}).length ? '<div class="etg-klein" style="margin-top:8px">Je Art des Wegs</div><table>' +
          Object.keys(m.je_art).map(a => zeile(esc((L.ARTEN[a] || {}).name || a), esc(paar(m.je_art[a])))).join('') + '</table>' : '') +
        ((m.verwechslungen || []).length ? '<div class="etg-klein" style="margin-top:8px">Verwechslungen</div><table>' +
          m.verwechslungen.map(v => zeile(esc(v.ist) + ' → ' + esc(v.soll), esc(v.anzahl) + '×')).join('') + '</table>' : '') +
        '<div class="etg-klein" style="margin-top:8px">Ausgang aller Sätze</div><table>' +
        Object.keys(m.ausgaenge || {}).map(a => zeile(esc((L.AUSGAENGE[a] || {}).name || a), esc(m.ausgaenge[a]))).join('') + '</table>' +
        '<div class="etg-klein" style="margin-top:8px">Mittlere Zeit je Art des Wegs</div><table>' +
        Object.keys(m.zeit_je_art_ms || {}).map(a => zeile(esc((L.ARTEN[a] || {}).name || a) + ' <span class="etg-klein">(' +
          esc(m.zeit_je_art_ms[a].anzahl) + ')</span>', esc(L.dauerText(m.zeit_je_art_ms[a].mittel)))).join('') + '</table>' +
        (etagen.length ? '<div class="etg-klein" style="margin-top:8px">Mittlere Zeit je Etage</div><table>' +
          etagen.map(e => zeile(esc(e.name) + ' <span class="etg-klein">(' + esc(m.zeit_je_etage_ms[e.id].anzahl) + ')</span>',
            esc(L.dauerText(m.zeit_je_etage_ms[e.id].mittel)))).join('') + '</table>'
          : '<p class="etg-klein">Noch keine Zeiten je Etage: Dafür braucht es Sätze mit Stufen-Protokoll.</p>') +
        '<p class="etg-klein">Quelle der Sätze: ' + esc(m.quelle === 'neo4j' ? 'Graph' : 'Zwischenspeicher') + '.</p>';
    }
    z.seite.querySelector('[data-tafel-zu]').onclick = () => { z.tafel = false; seiteZeigen(); };
  }

  // ── Drei Stufen ───────────────────────────────────────────────────────
  function wegOeffnen(key) {
    z.gruppeKey = key; z.befehlId = null; z.tafel = false; z.sichtbar = 200;
    stufeSetzen(2);
  }

  function satzOeffnen(befehlId, key) {
    const befehl = z.befehle.find(b => b.id === befehlId);
    if (key) z.gruppeKey = key;
    z.befehlId = befehlId; z.tafel = false;
    if (befehl && z.baumSpur !== befehl.spur) { z.baum = null; z.baumFehler = null; z.baumSpur = befehl.spur; baumLaden(befehl); }
    stufeSetzen(3);
  }

  function zurueck() {
    if (z.stufe === 3 && z.gruppeKey) { z.befehlId = null; stufeSetzen(2); return; }
    z.befehlId = null; z.gruppeKey = null;
    stufeSetzen(1);
    laden(true);                                       // neue Saetze erscheinen nach "Zurueck"
  }

  function stufeSetzen(stufe) {
    z.stufe = stufe;
    const flach = stufe > 1;
    z.flach.style.display = flach ? 'block' : 'none';
    flachOben();
    // Die 3D-Szene bleibt im Speicher und wird nur versteckt.
    [z.buehne, z.schilder, z.hinweis, z.fuss].forEach(el => { if (el) el.style.display = flach ? 'none' : ''; });
    if (!flach) groesse();
    hervorheben(); flachZeigen(); seiteZeigen();
  }

  async function baumLaden(befehl) {
    const meins = z;
    let baum = null;
    try {
      const r = await fetch('/api/decision_graph/satz/' + encodeURIComponent(befehl.spur));
      if (r.ok) baum = await r.json();
    } catch (e) { baum = null; }
    if (z !== meins || z.baumSpur !== befehl.spur) return;
    z.baum = baum;
    // Ein gescheitertes Laden wird nicht als Baum gemerkt: erneutes Oeffnen oder "Neu laden" versucht
    // es wieder. Gemerkt wird nur, DASS es scheiterte, damit Stufe 3 das sagt.
    if (!baum) { z.baumSpur = null; z.baumFehler = befehl.spur; }
    if (z.stufe === 3) flachZeigen();
  }

  // Der flache Teil der Buehne: Stufe 2 oder 3 als HTML-Text aus etagen-flach.js.
  function flachZeigen() {
    if (!z || z.stufe === 1) return;
    const jetztS = Date.now() / 1000;
    if (!window.EtagenFlach) { z.flach.innerHTML = '<p class="etg-klein">Die flache Ansicht ist nicht geladen (etagen-flach.js).</p>'; return; }
    if (z.stufe === 3) {
      const befehl = gewaehlterBefehl();
      const baum = befehl && z.baumSpur === befehl.spur ? z.baum : null;
      const baumStand = baum ? '' : (befehl && z.baumFehler === befehl.spur ? 'fehler' : 'laedt');
      z.flach.innerHTML = window.EtagenFlach.satz(befehl, baum, { jetztS, baumStand });
    } else {
      z.flach.innerHTML = window.EtagenFlach.weg(gewaehlteGruppe(), { jetztS, fensterName: fensterName(), sichtbar: z.sichtbar });
    }
    const zu = z.flach.querySelector('[data-zurueck]');
    if (zu) zu.onclick = zurueck;
    z.flach.querySelectorAll('[data-b]').forEach(el => { el.onclick = () => satzOeffnen(el.dataset.b, null); });
    const mehr = z.flach.querySelector('[data-mehr]');
    if (mehr) mehr.onclick = () => { z.sichtbar += 200; flachZeigen(); };
  }

  function neuLaden() {
    if (!z) return;
    z.signatur = null; laden(true); messLaden();
    const befehl = z.stufe === 3 ? gewaehlterBefehl() : null;
    if (befehl) { z.baum = null; z.baumFehler = null; z.baumSpur = befehl.spur; baumLaden(befehl); }
  }

  // ── Leiste rechts ─────────────────────────────────────────────────────
  function vonNach(x) {
    const ziel = x.bereich || '';
    if (!ziel) return x.reiter ? 'aus ' + esc(x.reiter) : 'ohne Bereich';
    return x.reiter && x.reiter !== ziel ? 'von ' + esc(x.reiter) + ' nach ' + esc(ziel) : 'in ' + esc(ziel);
  }

  // Tabelle eines Wegs: je Etage Station, Dauer und ein Balken im Verhaeltnis zur laengsten Stufe.
  function wegTabelle(weg, farbe) {
    const max = Math.max(1, ...weg.filter(p => typeof p.ms === 'number').map(p => p.ms));
    return '<table>' + weg.map(p => {
      const e = L.ETAGEN.find(x => x.id === p.etage);
      const balken = typeof p.ms === 'number'
        ? '<div style="height:4px;border-radius:2px;margin-top:3px;background:' + (p.ohneTreffer ? '#5d7696' : farbe) +
          ';width:' + Math.max(2, Math.round(p.ms / max * 100)) + '%"></div>' : '';
      return '<tr><td' + (p.ohneTreffer ? ' style="opacity:.6"' : '') + '>' + esc(e.name) + '<div class="etg-klein">' +
        esc(p.ohneTreffer ? 'geprüft, kein Treffer' : p.station) + '</div>' + balken + '</td><td class="r">' +
        (typeof p.ms === 'number' ? esc(L.dauerText(p.ms)) : '') + '</td></tr>';
    }).join('') + '</table>';
  }

  function seiteZeigen() {
    if (!z) return;
    const jetzt = Date.now() / 1000, befehl = gewaehlterBefehl(), gruppe = gewaehlteGruppe();
    if (z.letzterBefehl !== (befehl ? befehl.id : null)) {     // anderer Befehl: Soll-Wahl schliessen
      z.letzterBefehl = befehl ? befehl.id : null; z.falschOffen = false; z.urteilMeldung = '';
    }
    if (z.tafel) { tafelZeigen(); return; }
    // Stufe 3: das Urteil und was das Gehirn wusste; die Kette steht links auf der Buehne.
    if (z.stufe === 3 && befehl) {
      z.seite.innerHTML = '<h3>Zu diesem Satz</h3>' + urteilBlock(befehl) + wissenBlock(befehl) +
        (befehl.faehigkeit ? '<p class="etg-klein">Fähigkeit: ' + esc(befehl.faehigkeit) + '</p>' : '') +
        (befehl.nurReiter ? '<p class="etg-klein">Der Bereich ist nur der Reiter; die Antwort nannte kein Ziel.</p>' : '');
      urteilVerdrahten(befehl);
      return;
    }
    // Stufe 2: Zahlen dieses Wegs; die Saetze stehen links auf der Buehne.
    if (z.stufe === 2 && gruppe) {
      const zeiten = gruppe.befehle.map(b => b.ts).filter(Boolean);
      const u = L.urteilZahlen(gruppe);
      z.seite.innerHTML = '<h3>Dieser Weg</h3><div class="etg-zeile" style="cursor:default"><span class="etg-punkt" style="background:' +
        L.ARTEN[gruppe.art].farbe + '"></span><b>' + gruppe.befehle.length + '×</b> ' +
        gruppe.weg.slice(1).filter(p => !p.ohneTreffer).map(p => esc(p.station)).join(' → ') +
        '<div class="etg-klein">' + esc(L.ARTEN[gruppe.art].name) + ' · ' + vonNach(gruppe) + ' · ' +
        esc(L.AUSGAENGE[gruppe.ausgang].name) + ' · im Mittel ' + esc(L.dauerText(gruppe.mittelMs)) + '</div></div>' +
        (zeiten.length ? '<p class="etg-klein">Ältester Satz ' + esc(L.alterText(Math.min(...zeiten), jetzt)) +
          ', neuester ' + esc(L.alterText(Math.max(...zeiten), jetzt)) + '.</p>' : '') +
        '<p class="etg-klein">Deine Urteile: richtig ' + u.richtig + ' · falsch ' + u.falsch + ' · offen ' + u.offen + '</p>' +
        (gruppe.befehle.some(b => b.gemessen)
          ? '<div class="etg-klein" style="margin-top:8px">Mittlere Dauer je Stufe</div>' + wegTabelle(gruppe.weg, L.ARTEN[gruppe.art].farbe)
          : '<p class="etg-klein">Ältere Sätze ohne Stufen-Protokoll: keine Dauer je Stufe.</p>');
      return;
    }
    if (z.stufe > 1) { z.seite.innerHTML = '<p class="etg-klein">Nicht mehr in der Auswahl.</p>'; return; }
    // Stufe 1: die Wege, haeufigste zuerst. Ein Klick oeffnet den ganzen Weg flach.
    const mehr = z.gruppen.length > MAX_STRAENGE
      ? '<p class="etg-klein">Im Bild stehen die häufigsten ' + MAX_STRAENGE + ' Wege.</p>' : '';
    z.seite.innerHTML = '<h3>Wege, häufigste zuerst</h3><p class="etg-klein">Klick öffnet alle Sätze, die diesen Weg genommen haben.</p>' + mehr +
      (z.gruppen.length ? '' : '<div class="etg-klein">' + esc(z.ladeFehler ? L.ladeMeldung(z.ladeFehler)
        : (z.antwort ? 'Keine Sätze in dieser Auswahl.' : 'lädt …')) + '</div>') +
      z.gruppen.map((g, i) => '<div class="etg-zeile" data-g="' + i + '"><span class="etg-punkt" style="background:' +
        L.ARTEN[g.art].farbe + '"></span><b>' + g.befehle.length + '×</b> ' + g.weg.slice(1).filter(p => !p.ohneTreffer).map(p => esc(p.station)).join(' → ') +
        '<div class="etg-klein">' + esc(L.ARTEN[g.art].name) + ' · ' + vonNach(g) + ' · ' + esc(L.AUSGAENGE[g.ausgang].name) +
        ' · im Mittel ' + esc(L.dauerText(g.mittelMs)) + '</div></div>').join('');
    z.seite.querySelectorAll('[data-g]').forEach(el => { el.onclick = () => wegOeffnen(z.gruppen[Number(el.dataset.g)].key); });
  }

  window.EtagenAnsicht = { oeffnen, schliessen, daten, neuLaden, offen: () => !!z };
})();

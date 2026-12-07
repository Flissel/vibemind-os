"use strict";
// Gespraech mit dem Agenten auf der Seite Eingang. Das Chatfenster ist das gemeinsame <vm-chat> der
// App (/web/vm-chat.js), angeschlossen ueber connect({send}); daneben der Entwurf, darunter die eigenen
// Gespraeche. `send` schickt die Nachricht, fragt danach alle 2 Sekunden nach, bis der Agent nicht mehr
// antwortet (hoechstens 5 Minuten), und gibt {text, marke} zurueck. Es laeuft nie mehr als eine
// Abfrage zugleich. Ob ein Schritt gescheitert ist, sagt der Dienst mit `letzte_gescheitert`; seine
// festen Saetze stehen nur dort. Ein Vorhaben legt erst „Als Vorhaben übernehmen“ an, nie der Agent.
// Alle Daten kommen nur ueber textContent in die Seite. eingang.js ruft laden(ich) und leeren().
window.gespraech = (function () {
  const { $, el, zeit, datum, monat, fehlerMit, ruf, versuchen, knopf, SICHT } = window.gemeinsam;
  const ABSTAND_MS = 2000;
  const HOECHSTENS_MS = 5 * 60 * 1000;
  const ZU_LANGE = "Der Agent hat nicht rechtzeitig geantwortet. Bitte später noch einmal nachsehen.";
  const OHNE_BAUTEIL = "Das Gespräch ist hier gerade nicht möglich: Das Chatfenster wurde nicht geladen.";
  const FEHLT_NOCH = "fehlt noch";
  const ART = { intern: "intern", extern: "extern" };
  const GESPRAECH_STAND = { offen: "offen", wartet: "der Agent antwortet", uebernommen: "als Vorhaben übernommen" };
  const FELDER = [["name", "Name"], ["art", "Art"], ["auftraggeber", "Auftraggeber"], ["ziel", "Ziel"],
    ["ziel_text", "Unternehmensziel"], ["nutzen", "Nutzen"], ["profiteure", "Wer profitiert"],
    ["abbruchkriterien", "Abbruchkriterien"], ["wunschtermin", "Wunschtermin"], ["aufwaende", "Aufwand"],
    ["folge_bei_verzug", "Folge bei Verzug"], ["risiken", "Risiken"], ["belege", "Belege"]];
  const chat = $("chat");
  const bauteilDa = typeof chat.connect === "function" && typeof chat.verlauf === "function";
  let aktuell = null; // das geoeffnete Gespraech, wie der Dienst es zuletzt geliefert hat
  let ichId = null;
  let abfrage = null; // die eine laufende Abfrage: { id, abgebrochen, versprechen }

  function pfad(id, ende) {
    return "/v1/gespraeche/" + encodeURIComponent(id) + (ende || "");
  }

  function pause(ms) {
    return new Promise((weiter) => { window.setTimeout(weiter, ms); });
  }

  // --- Marke und Verlauf ------------------------------------------------------------------------
  function marke(g) {
    if (g.letzte_gescheitert) return "fehler";
    return g.fehlt.length ? "rueckfrage" : "fertig";
  }

  // Nachrichten als Paare fuer vm-chat: der Satz der Person, darunter die Antwort des Agenten.
  // Frueher beantwortete Paare tragen „Rückfrage“, ein gescheiterter Schritt (Feld `gescheitert` des
  // Dienstes) „fehler“; das juengste die Marke des jetzigen Stands.
  function paare(g) {
    const liste = [];
    for (const n of g.nachrichten) {
      const letztes = liste[liste.length - 1];
      const m = n.gescheitert ? "fehler" : "rueckfrage";
      if (n.rolle === "person") liste.push({ satz: n.text, text: "", marke: "angenommen", beantwortet: false });
      else if (letztes && !letztes.beantwortet) Object.assign(letztes, { text: n.text, marke: m, beantwortet: true });
      else liste.push({ satz: "", text: n.text, marke: m, beantwortet: true });
    }
    const juengstes = liste[liste.length - 1];
    if (juengstes && juengstes.beantwortet) juengstes.marke = marke(g);
    return liste.map(({ satz, text, marke: m }) => ({ satz, text, marke: m }));
  }

  // --- Entwurf: jedes Feld mit Wert oder „fehlt noch“ -------------------------------------------
  function wert(entwurf, feld) {
    const w = entwurf[feld];
    if (feld === "art") return w ? (ART[w] || w) : "";
    if (feld === "wunschtermin") return w ? datum(w) : "";
    if (feld === "aufwaende") {
      return (w || []).map((a) => (a.abteilung || "?") + ": " + a.aufwand_pt + " PT, " + monat(a.start_monat)
        + " bis " + monat(a.end_monat)).join("\n");
    }
    if (feld === "belege") {
      return (w || []).map((b) => (SICHT[b.zu] || b.zu) + ": " + b.beschreibung + (b.verweis ? " (" + b.verweis + ")" : ""))
        .join("\n");
    }
    return w || "";
  }

  function entwurfZeigen(g) {
    $("entwurf").replaceChildren(...FELDER.flatMap(([feld, name]) => {
      const text = wert(g.entwurf, feld);
      return [el("dt", { textContent: name }), el("dd", { className: text ? "" : "ungeplant", textContent: text || FEHLT_NOCH })];
    }));
    $("entwurf-fehlt").textContent = g.fehlt.length ? "Es fehlt noch: " + g.fehlt.join(", ") + "." : "";
    $("entwurf-fehlt").hidden = !g.fehlt.length;
    $("uebernehmen").hidden = !g.darf_uebernehmen;
  }

  // Zeigt ein Gespraech; mit `mitVerlauf` ersetzt es auch den Verlauf im Chatfenster.
  function zeigen(g, mitVerlauf) {
    if (!bauteilDa) throw fehlerMit(OHNE_BAUTEIL, 0);
    aktuell = g;
    if (mitVerlauf) chat.verlauf(paare(g));
    chat.gesperrt = !g.darf_senden; // der Dienst sagt, ob er jetzt eine Nachricht annimmt
    entwurfZeigen(g);
    $("gespraech").hidden = false;
  }

  // --- Nachfragen, bis der Agent geantwortet hat (hoechstens eine Abfrage zugleich) --------------
  // Der Agent arbeitet noch. Ein liegen gebliebener Schritt (darf_senden nach der Frist) gilt nicht mehr.
  function antwortetNoch(g) {
    return g.stand === "wartet" && !g.darf_senden;
  }

  function abbrechen() {
    if (abfrage) abfrage.abgebrochen = true;
    abfrage = null;
  }

  // Das Gespraech, sobald der Agent nicht mehr antwortet; null, wenn die Abfrage abgebrochen wurde. Ein
  // Fehler des Dienstes beendet die Abfrage mit seinem Satz, nach 5 Minuten mit ZU_LANGE.
  function warten(id) {
    if (abfrage && abfrage.id === id) return abfrage.versprechen;
    abbrechen();
    const meine = { id, abgebrochen: false, versprechen: null };
    meine.versprechen = (async () => {
      const ende = Date.now() + HOECHSTENS_MS;
      while (Date.now() < ende) {
        await pause(ABSTAND_MS);
        if (meine.abgebrochen) return null;
        const g = await ruf("GET", pfad(id));
        if (meine.abgebrochen) return null;
        if (!antwortetNoch(g)) return g;
      }
      throw fehlerMit(ZU_LANGE, 0);
    })();
    const fertig = () => { if (abfrage === meine) abfrage = null; };
    meine.versprechen.then(fertig, fertig);
    abfrage = meine;
    return meine.versprechen;
  }

  // --- Senden (fuer vm-chat) --------------------------------------------------------------------
  async function senden(text) {
    try {
      if (!aktuell) zeigen(await ruf("POST", "/v1/gespraeche", {}), true);
      const id = aktuell.id;
      const nochOffen = () => aktuell !== null && aktuell.id === id; // sonst inzwischen ein anderes geoeffnet
      const angenommen = await ruf("POST", pfad(id, "/nachrichten"), { text });
      if (!nochOffen()) return { text: "", marke: "angenommen" };
      zeigen(angenommen, false);
      const g = antwortetNoch(angenommen) ? await warten(id) : angenommen;
      if (!g || !nochOffen()) return { text: "", marke: "angenommen" };
      zeigen(g, false);
      versuchen(listeLaden);
      if (g.stand === "wartet") return { text: ZU_LANGE, marke: "fehler" }; // liegen geblieben, frei fuer die naechste
      const letzte = g.nachrichten[g.nachrichten.length - 1];
      return { text: letzte && letzte.rolle === "agent" ? letzte.text : "", marke: marke(g) };
    } catch (f) {
      return { text: f.message, marke: "fehler" };
    }
  }

  // --- Oeffnen, beginnen, uebernehmen -----------------------------------------------------------
  async function nachziehen(id) {
    chat.status("● Der Agent antwortet …");
    try {
      const g = await warten(id);
      if (g && aktuell && aktuell.id === id) zeigen(g, true);
    } finally {
      chat.status("");
    }
  }

  async function oeffnen(id) {
    if (abfrage && abfrage.id !== id) abbrechen(); // fuer dasselbe Gespraech laeuft die Abfrage weiter
    const g = await ruf("GET", pfad(id));
    zeigen(g, true);
    await listeLaden();
    if (antwortetNoch(g)) await nachziehen(g.id);
  }

  async function beginnen() {
    abbrechen();
    zeigen(await ruf("POST", "/v1/gespraeche", {}), true);
    await listeLaden();
  }

  // „Im Gespräch einreichen“: das juengste noch nicht uebernommene Gespraech, sonst ein neues.
  async function imGespraech() {
    const offen = (await ruf("GET", "/v1/gespraeche")).find((g) => g.stand !== "uebernommen");
    if (offen) await oeffnen(offen.id);
    else await beginnen();
  }

  async function uebernehmen() {
    if (!aktuell) return;
    const neu = await ruf("POST", pfad(aktuell.id, "/uebernehmen"), {});
    window.location.assign("/eingang?id=" + encodeURIComponent(neu.vorhaben_id));
  }

  // --- Die eigenen Gespraeche, neuestes zuerst (so liefert sie der Dienst) ------------------------
  function eintrag(g) {
    const zeile = el("li", null, "begonnen am " + zeit(g.begonnen_am) + ", " + (GESPRAECH_STAND[g.stand] || g.stand) + " ");
    if (aktuell && aktuell.id === g.id && !$("gespraech").hidden) {
      zeile.append(el("span", { className: "marke", textContent: "geöffnet" }));
    } else {
      zeile.append(knopf("Öffnen", "still", () => oeffnen(g.id)));
    }
    if (g.vorhaben_id) {
      zeile.append(" ", el("a", { href: "/eingang?id=" + encodeURIComponent(g.vorhaben_id), textContent: "zum Vorhaben" }));
    }
    return zeile;
  }

  async function listeLaden() {
    const liste = await ruf("GET", "/v1/gespraeche");
    $("gespraeche").replaceChildren(...(liste.length ? liste.map(eintrag)
      : [el("li", { className: "klein", textContent: "Noch keine Gespräche." })]));
  }

  // --- Fuer eingang.js --------------------------------------------------------------------------
  function schliessen() {
    abbrechen();
    aktuell = null;
    $("gespraech").hidden = true;
    if (bauteilDa) chat.verlauf([]);
  }

  async function zumStart(ich) {
    $("gespraech-teil").hidden = false;
    $("gespraech-oeffnen").hidden = !bauteilDa;
    $("gespraech-hinweis").textContent = bauteilDa ? "" : OHNE_BAUTEIL;
    $("gespraech-hinweis").hidden = bauteilDa;
    if (ichId !== ich.id) {
      schliessen(); // eine andere Person: deren Gespraeche, nicht die der vorigen
      ichId = ich.id;
    }
    await listeLaden();
  }

  function leeren() {
    schliessen();
    ichId = null;
    $("gespraeche").replaceChildren();
    $("gespraech-teil").hidden = true;
  }

  if (bauteilDa) chat.connect({ send: senden });
  $("gespraech-oeffnen").addEventListener("click", () => versuchen(imGespraech));
  $("gespraech-neu").addEventListener("click", () => versuchen(beginnen));
  $("uebernehmen").addEventListener("click", () => versuchen(uebernehmen));

  return { laden: zumStart, leeren };
})();

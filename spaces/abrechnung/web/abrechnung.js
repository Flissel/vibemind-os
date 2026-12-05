"use strict";
// Startseite der Abrechnung. Alles kommt ueber /v1 und nur per textContent in die Seite.
// Geld rechnet die Seite nur zur Anzeige, in ganzen Cent wie der Dienst.
(function () {
  const $ = (id) => document.getElementById(id);

  const STAND = { entwurf: "Entwurf", gesendet: "Gesendet", angenommen: "Angenommen", abgelehnt: "Abgelehnt",
    verworfen: "Verworfen", abgelaufen: "Abgelaufen" };
  const PREIS_STAND = { annahme: "Annahme", angeboten: "Angeboten", angenommen: "Angenommen", bezahlt: "Bezahlt" };
  const EINHEIT = { stunde: "je Stunde", einmalig: "einmalig", monat: "je Monat" };
  const ART = { mensch: "Mensch", agent: "Agent" };

  function el(tag, eigenschaften, ...kinder) {
    const knoten = document.createElement(tag);
    Object.assign(knoten, eigenschaften || {});
    for (const kind of kinder) if (kind !== null && kind !== undefined) knoten.append(kind);
    return knoten;
  }

  function marke(art, text) {
    return el("span", { className: "marke " + art, textContent: text });
  }

  function euro(cent) {
    const vorzeichen = cent < 0 ? "-" : "";
    const betrag = Math.abs(cent);
    const ganz = String(Math.floor(betrag / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    return vorzeichen + ganz + "," + String(betrag % 100).padStart(2, "0") + " €";
  }

  function mengeText(hundertstel) {
    const ganz = Math.floor(hundertstel / 100);
    const rest = hundertstel % 100;
    if (rest === 0) return String(ganz);
    return ganz + "," + String(rest).padStart(2, "0").replace(/0+$/, "");
  }

  function zeilenbetrag(mengeHundertstel, preisCent) {
    return Math.floor((mengeHundertstel * preisCent + 50) / 100);
  }

  function datum(iso) {
    if (!iso) return "–";
    const [jahr, monat, tag] = iso.slice(0, 10).split("-");
    return tag + "." + monat + "." + jahr;
  }

  function melden(text) {
    $("meldung").textContent = text;
    $("meldung").hidden = !text;
  }

  async function ruf(pfad) {
    let antwort;
    try {
      antwort = await fetch(pfad, { headers: { Accept: "application/json" } });
    } catch (fehler) {
      throw new Error("Der Dienst ist nicht erreichbar.");
    }
    let daten = null;
    try { daten = await antwort.json(); } catch (fehler) { daten = null; }
    if (!antwort.ok) {
      const text = daten && typeof daten.fehler === "string" ? daten.fehler : "Das hat nicht geklappt (" + antwort.status + ").";
      throw new Error(text);
    }
    return daten;
  }

  function leer(satz) {
    return el("p", { className: "leer", textContent: satz });
  }

  function tabelle(koepfe, zeilen) {
    const kopf = el("tr", {}, ...koepfe.map(([text, klasse]) => el("th", { textContent: text, className: klasse || "" })));
    return el("table", {}, el("thead", {}, kopf), el("tbody", {}, ...zeilen));
  }

  function angebotLink(a) {
    return el("a", { href: "/angebot?id=" + encodeURIComponent(a.id), textContent: a.nummer || "Entwurf" });
  }

  // --- Umschalter (nur in der Vorschau) ---------------------------------------------------------
  async function sichtZeigen() {
    let antwort;
    try { antwort = await fetch("/sicht", { headers: { Accept: "application/json" } }); } catch (fehler) { return; }
    if (antwort.status !== 200) return;
    const daten = await antwort.json();
    for (const art of ["mensch", "agent"]) {
      const link = $("sicht-" + art);
      const aktiv = daten.sicht === art;
      link.classList.toggle("aktiv", aktiv);
      if (aktiv) link.setAttribute("aria-current", "true");
    }
    $("sicht").hidden = false;
  }

  // --- Abschnitte -----------------------------------------------------------------------------
  function wartetZeigen(liste) {
    if (!liste.length) {
      $("wartet").replaceChildren(leer("Nichts offen. Alle Entwürfe sind gesendet, alle Angebote entschieden."));
      return;
    }
    const punkte = liste.map((w) => {
      const a = w.angebot;
      const was = w.art === "entwurf_senden"
        ? "Entwurf wartet aufs Senden"
        : "Abgelaufen am " + datum(a.gueltig_bis) + ", Entscheidung offen";
      return el("li", {},
        angebotLink(a),
        el("span", { textContent: a.kunde.rechnungsname }),
        el("span", { className: "zahl", textContent: euro(a.summe_cent) }),
        el("span", { className: "klein", textContent: was }));
    });
    $("wartet").replaceChildren(el("ul", { className: "liste" }, ...punkte));
  }

  function angeboteZeigen(liste) {
    if (!liste.length) {
      $("angebote").replaceChildren(leer("Noch keine Angebote."));
      return;
    }
    const zeilen = liste.map((a) => el("tr", {},
      el("td", {}, angebotLink(a)),
      el("td", { textContent: a.kunde.rechnungsname }),
      el("td", { className: "zahl", textContent: euro(a.summe_cent) }),
      el("td", {}, marke(a.anzeige_stand, STAND[a.anzeige_stand] || a.anzeige_stand), " ",
        a.abweichung ? marke("abweichung", "Preis abweichend") : null),
      el("td", { textContent: datum(a.gueltig_bis) })));
    $("angebote").replaceChildren(tabelle(
      [["Nummer"], ["Kunde"], ["Summe", "zahl"], ["Stand"], ["Gültig bis"]], zeilen));
  }

  function zaehlung(position) {
    if (!position.belege.length) return el("span", { className: "klein", textContent: "noch nie angeboten" });
    // Erst der Listenpreis, darunter abweichende Preise.
    const sortiert = position.belege.filter((b) => b.preis_cent === position.preis_cent)
      .concat(position.belege.filter((b) => b.preis_cent !== position.preis_cent));
    const zeilen = sortiert.map((b) => {
      const zumListenpreis = b.preis_cent === position.preis_cent;
      const text = (zumListenpreis ? "" : "zu " + euro(b.preis_cent) + ": ") + b.angeboten + " angeboten · "
        + b.angenommen + " angenommen · " + b.abgelehnt + " abgelehnt"
        + (b.gruende.length ? " (Gründe: " + b.gruende.join("; ") + ")" : "");
      return el("div", { className: zumListenpreis ? "" : "klein", textContent: text });
    });
    return el("div", {}, ...zeilen);
  }

  function preislisteZeigen(daten) {
    const f = daten.fassung;
    if (!f) {
      $("fassung").textContent = "";
      $("preisliste").replaceChildren(leer("Heute gilt keine Preisliste."));
    } else {
      $("fassung").textContent = "Fassung gültig ab " + datum(f.gueltig_ab);
      const zeilen = f.positionen.map((p) => el("tr", {},
        el("td", {}, el("div", { className: "name", textContent: p.name }),
          el("div", { className: "text", textContent: p.text })),
        el("td", { className: "zahl", textContent: euro(p.preis_cent) }),
        el("td", { className: "klein einheit", textContent: EINHEIT[p.einheit] || p.einheit }),
        el("td", {}, marke(p.stand, PREIS_STAND[p.stand] || p.stand)),
        el("td", {}, zaehlung(p))));
      $("preisliste").replaceChildren(tabelle(
        [["Leistung"], ["Preis", "zahl"], ["Einheit"], ["Stand"], ["Zählung"]], zeilen));
    }
    $("kommende").hidden = !daten.kommende.length;
    $("kommende").textContent = daten.kommende.map((k) => "Ab " + datum(k.gueltig_ab) + " gilt eine neue Fassung.").join(" ");

    if (!daten.pakete.length) {
      $("pakete").replaceChildren(leer("Keine Pakete."));
      return;
    }
    const preise = {};
    const namen = {};
    for (const p of (f ? f.positionen : [])) { preise[p.schluessel] = p.preis_cent; namen[p.schluessel] = p.name; }
    const punkte = daten.pakete.map((paket) => {
      const teile = paket.zeilen.map((z) => mengeText(z.menge_hundertstel) + " × " + (namen[z.schluessel] || z.schluessel));
      const bekannt = paket.zeilen.every((z) => z.schluessel in preise);
      const summe = paket.zeilen.reduce((s, z) => s + zeilenbetrag(z.menge_hundertstel, preise[z.schluessel] || 0), 0);
      return el("li", {},
        el("span", { className: "name", textContent: paket.name }),
        el("span", { textContent: teile.join(", ") }),
        bekannt ? el("span", { className: "klein", textContent: "zum Listenpreis " + euro(summe) }) : null);
    });
    $("pakete").replaceChildren(el("ul", { className: "liste" }, ...punkte));
  }

  function kundenZeigen(liste) {
    if (!liste.length) {
      $("kunden").replaceChildren(leer("Noch keine Kunden."));
      return;
    }
    const zeilen = liste.map((k) => el("tr", {},
      el("td", { className: "name", textContent: k.rechnungsname }),
      el("td", { className: "mehrzeilig", textContent: k.anschrift || "–" }),
      el("td", { textContent: k.mail || "–" })));
    $("kunden").replaceChildren(tabelle([["Rechnungsname"], ["Anschrift"], ["Mail"]], zeilen));
  }

  // --- Laden ----------------------------------------------------------------------------------
  async function laden() {
    sichtZeigen();
    try {
      const ich = await ruf("/v1/ich");
      $("wer").textContent = "Du arbeitest als " + ich.name + " (" + (ART[ich.art] || ich.art) + ").";
      if (ich.darf.includes("angebot_entwerfen")) {
        $("angebot-neu-platz").replaceChildren(el("a", { className: "knopf", href: "/angebot", textContent: "Neues Angebot" }));
      }
      const [wartet, angebote, preisliste, kunden] = await Promise.all(
        [ruf("/v1/wartet"), ruf("/v1/angebote"), ruf("/v1/preisliste"), ruf("/v1/kunden")]);
      wartetZeigen(wartet);
      angeboteZeigen(angebote);
      preislisteZeigen(preisliste);
      kundenZeigen(kunden);
      $("inhalt").hidden = false;
    } catch (fehler) {
      $("wer").textContent = "";
      melden(fehler.message);
    }
  }

  laden();
})();

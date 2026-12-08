"use strict";
// Startseite der Abrechnung. Alles kommt ueber /v1 und nur per textContent in die Seite.
// Geld rechnet die Seite nur zur Anzeige, in ganzen Cent wie der Dienst.
(function () {
  // --- gemeinsam: Anfang (in abrechnung.js, angebot.js und pflege.js wortgleich, ein Test haelt das fest) ---
  const $ = (id) => document.getElementById(id);

  const STAND = { entwurf: "Entwurf", gesendet: "Gesendet", angenommen: "Angenommen", abgelehnt: "Abgelehnt",
    verworfen: "Verworfen", abgelaufen: "Abgelaufen", zurueckgezogen: "Zurückgezogen" };
  const EINHEIT = { stunde: "Std.", einmalig: "einmalig", monat: "Monat(e)" };
  const JE = { stunde: "je Stunde", einmalig: "einmalig", monat: "je Monat" };
  const ART = { mensch: "Mensch", agent: "Agent" };

  function el(tag, eigenschaften, ...kinder) {
    const knoten = document.createElement(tag);
    Object.assign(knoten, eigenschaften || {});
    for (const kind of kinder) if (kind !== null && kind !== undefined) knoten.append(kind);
    return knoten;
  }

  function zweistellig(zahl) {
    return String(zahl).padStart(2, "0");
  }

  function euro(cent) {
    const vorzeichen = cent < 0 ? "-" : "";
    const betrag = Math.abs(cent);
    const ganz = String(Math.floor(betrag / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    return vorzeichen + ganz + "," + zweistellig(betrag % 100) + " €";
  }

  function mengeText(hundertstel) {
    const ganz = Math.floor(hundertstel / 100);
    const rest = hundertstel % 100;
    if (rest === 0) return String(ganz);
    return ganz + "," + zweistellig(rest).replace(/0+$/, "");
  }

  // Wie der Dienst: kaufmaennisch auf ganze Cent gerundet, nur mit ganzen Zahlen.
  function zeilenbetrag(mengeHundertstel, preisCent) {
    return Math.floor((mengeHundertstel * preisCent + 50) / 100);
  }

  // Ein reiner Tag ("2026-12-31", etwa gueltig_bis) ist schon ein deutscher Tag und laeuft durch
  // keine Zeitzone.
  function datum(iso) {
    if (!iso) return "–";
    const [jahr, monat, tag] = iso.slice(0, 10).split("-");
    return tag + "." + monat + "." + jahr;
  }

  // Ein Zeitpunkt ("2026-12-31T23:30:00+00:00") zeigt Tag und Uhrzeit in deutscher Zeit, wie der
  // Dienst den Geschaeftstag rechnet: das Beispiel heisst hier "01.01.2027 00:30".
  const DEUTSCHE_ZEIT = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", day: "2-digit",
    month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

  function zeitpunkt(iso) {
    if (!iso) return "–";
    // Mehr als drei Nachkommastellen der Sekunde liest nicht jeder Browser.
    const moment = new Date(iso.replace(/(\.\d{3})\d+/, "$1"));
    if (Number.isNaN(moment.getTime())) return "–";
    const teil = {};
    for (const { type, value } of DEUTSCHE_ZEIT.formatToParts(moment)) teil[type] = value;
    return teil.day + "." + teil.month + "." + teil.year + " " + teil.hour + ":" + teil.minute;
  }

  // Ruft den Dienst; ein Fehler traegt den Satz des Dienstes und den Status.
  async function ruf(methode, pfad, koerper) {
    const kopf = { Accept: "application/json" };
    if (koerper !== undefined) kopf["Content-Type"] = "application/json";
    let antwort;
    try {
      antwort = await fetch(pfad, { method: methode, headers: kopf,
        body: koerper === undefined ? undefined : JSON.stringify(koerper) });
    } catch (fehler) {
      throw new Error("Der Dienst ist nicht erreichbar.");
    }
    let daten = null;
    try { daten = await antwort.json(); } catch (fehler) { daten = null; }
    if (!antwort.ok) {
      const text = daten && typeof daten.fehler === "string" ? daten.fehler : "Das hat nicht geklappt (" + antwort.status + ").";
      const fehler = new Error(text);
      fehler.status = antwort.status;
      throw fehler;
    }
    return daten;
  }

  // Umschalter (nur in der Vorschau). Er fuehrt zurueck auf die Seite, auf der man gerade ist.
  async function sichtZeigen() {
    let antwort;
    try { antwort = await fetch("/sicht", { headers: { Accept: "application/json" } }); } catch (fehler) { return; }
    if (antwort.status !== 200) return;
    const daten = await antwort.json();
    for (const art of ["mensch", "agent"]) {
      const link = $("sicht-" + art);
      const aktiv = daten.sicht === art;
      // Erst beim Klick gelesen: nach dem ersten Speichern steht die Kennung in der Adresse.
      const ziel = () => "/sicht/" + art + "?weiter=" + encodeURIComponent(window.location.pathname + window.location.search);
      link.href = ziel();
      link.addEventListener("click", () => { link.href = ziel(); });
      link.classList.toggle("aktiv", aktiv);
      if (aktiv) link.setAttribute("aria-current", "true");
    }
    $("sicht").hidden = false;
  }
  // --- gemeinsam: Ende ---

  const PREIS_STAND = { annahme: "Annahme", angeboten: "Angeboten", angenommen: "Angenommen", bezahlt: "Bezahlt" };
  const VERLAUF_ZEIGEN = 20;
  const WEITERGABE_OFFEN = "Weitergabe an Aufträge offen";
  const WEITERGABE_ABGELEHNT = "Weitergabe abgelehnt – bitte von Hand klären";

  function marke(art, text) {
    return el("span", { className: "marke " + art, textContent: text });
  }

  function melden(text) {
    $("meldung").textContent = text;
    $("meldung").hidden = !text;
  }

  function leer(satz) {
    return el("p", { className: "leer", textContent: satz });
  }

  function tabelle(koepfe, zeilen) {
    const kopf = el("tr", {}, ...koepfe.map(([text, klasse]) => el("th", { textContent: text, className: klasse || "" })));
    return el("table", {}, el("thead", {}, kopf), el("tbody", {}, ...zeilen));
  }

  // Wem das Angebot gilt: dem Kunden; an ein Projekt dem Projekt, bis ein Vertrag den Kunden nennt
  // (das Angebot selbst behaelt dann `kunde: null`, der Kunde steht im Vertrag).
  function fuerWen(a, kundeNachId) {
    const vertragsKunde = a.vertrag ? kundeNachId[a.vertrag.kunde_id] : undefined;
    if (vertragsKunde) return vertragsKunde.rechnungsname;
    if (a.kunde) return a.kunde.rechnungsname;
    return "Projekt " + a.projekt_ref;
  }

  function fuerWenZelle(tag, a, kundeNachId) {
    const projekt = !a.kunde && a.vertrag && kundeNachId[a.vertrag.kunde_id];
    return el(tag, {}, fuerWen(a, kundeNachId),
      projekt ? el("div", { className: "klein", textContent: "Projekt " + a.projekt_ref }) : null);
  }

  // Der deutsche Tag eines Zeitpunkts ("05.12.2026"), etwa seit wann es einen Vertrag gibt.
  function tagVon(iso) {
    return zeitpunkt(iso).slice(0, 10);
  }

  function angebotLink(a) {
    return el("a", { href: "/angebot?id=" + encodeURIComponent(a.id), textContent: a.nummer || "Entwurf" });
  }

  // Der Weg, ueber den ein Mensch die Weitergabe eines Vertrags an Auftraege nachholt
  // (POST /v1/weitergabe/{vertrag_id}); der feste Teil ist der Weg der Weitergabe.
  function weitergabeWeg(vertragId) {
    return "/v1/weitergabe/" + encodeURIComponent(vertragId);
  }

  // Meldet den Vertrag an Auftraege. Gelingt es, laedt die Seite neu (der Eintrag ist dann weg); sonst steht
  // der Satz des Dienstes oben, und der Knopf geht wieder.
  async function weitergabeNachholen(knopf, vertragId) {
    knopf.disabled = true;
    try {
      await ruf("POST", weitergabeWeg(vertragId), {});
    } catch (fehler) {
      melden(fehler.message);
      knopf.disabled = false;
      return;
    }
    melden("");
    await inhaltLaden();
  }

  // Was ein Eintrag in „Wartet“ sagt; bei offener Weitergabe dazu der Knopf, wenn man nachholen darf.
  function wartetText(w, agent) {
    const a = w.angebot;
    if (w.art === "entwurf_senden") return agent ? "Entwurf wartet auf einen Menschen zum Senden" : "Entwurf wartet aufs Senden";
    if (w.art === "entscheidung_offen") return "Abgelaufen am " + datum(a.gueltig_bis) + ", Entscheidung offen";
    // `vertrag` erst lesen, wenn die Art einen hat: Eine kuenftige Art ohne ihn leert sonst die ganze Seite.
    const seit = () => "Vertrag seit " + tagVon(w.vertrag.unterschrieben_am);
    if (w.art === "weitergabe_offen") return seit() + ", " + WEITERGABE_OFFEN;
    if (w.art === "weitergabe_abgelehnt") return seit() + ": " + WEITERGABE_ABGELEHNT;
    return w.art;
  }

  // --- Abschnitte -----------------------------------------------------------------------------
  function wartetZeigen(liste, ich, kundeNachId) {
    const darf = (handlung) => ich.darf.includes(handlung);
    // Der Agent sendet nicht selbst: fuer ihn wartet ein Entwurf auf einen Menschen.
    const agent = !darf("angebot_senden");
    $("wartet-titel").textContent = agent ? "Wartet auf einen Menschen" : "Wartet auf dich";
    if (!liste.length) {
      $("wartet").replaceChildren(leer("Nichts offen. Alle Entwürfe sind gesendet, alle Angebote entschieden."));
      return;
    }
    const punkte = liste.map((w) => {
      const a = w.angebot;
      let knopf = null;
      if (w.art === "weitergabe_offen" && darf("weitergabe_nachholen")) {
        knopf = el("button", { type: "button", className: "still klein", textContent: "Weitergabe nachholen" });
        knopf.addEventListener("click", () => weitergabeNachholen(knopf, w.vertrag.id));
      }
      // Den Grund einer Ablehnung nennt pm-claw; er steht nur als Text da.
      const grund = w.art === "weitergabe_abgelehnt" && w.vertrag.weitergabe_abgelehnt_grund
        ? el("span", { className: "klein", textContent: "Grund: " + w.vertrag.weitergabe_abgelehnt_grund }) : null;
      return el("li", {},
        angebotLink(a),
        fuerWenZelle("span", a, kundeNachId),
        el("span", { className: "zahl", textContent: euro(a.summe_cent) }),
        el("span", { className: "klein", textContent: wartetText(w, agent) }),
        grund, knopf);
    });
    $("wartet").replaceChildren(el("ul", { className: "liste" }, ...punkte));
  }

  function angeboteZeigen(liste, kundeNachId) {
    if (!liste.length) {
      $("angebote").replaceChildren(leer("Noch keine Angebote."));
      return;
    }
    const zeilen = liste.map((a) => el("tr", {},
      el("td", {}, angebotLink(a)),
      fuerWenZelle("td", a, kundeNachId),
      el("td", { className: "zahl", textContent: euro(a.summe_cent) }),
      el("td", {}, marke(a.anzeige_stand, STAND[a.anzeige_stand] || a.anzeige_stand), " ",
        a.vertrag ? marke("angenommen", "Vertrag seit " + tagVon(a.vertrag.unterschrieben_am)) : null,
        a.vertrag ? " " : null, a.abweichung ? marke("abweichung", "Preis abweichend") : null),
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
        el("td", { className: "klein einheit", textContent: JE[p.einheit] || p.einheit }),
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
        paket.ausgeblendet ? marke("ausgeblendet", "ausgeblendet") : null,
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

  // Was ein Eintrag sagt, als Satz nach dem Namen; `nummern` kennt die Nummern der Angebote.
  function verlaufSatz(e, nummern) {
    const angebot = nummern[e.bezug] || "ein Angebot";
    switch (e.art) {
      case "fassung_angelegt": return "hat eine Fassung der Preisliste ab " + datum(e.neu) + " angelegt";
      case "paket_angelegt": return "hat das Paket „" + e.neu + "“ angelegt";
      case "kunde_angelegt": return "hat den Kunden „" + e.neu + "“ angelegt";
      case "kunde_geaendert": return "hat den Kunden „" + e.alt + "“ geändert"
        + (e.neu !== e.alt ? ", er heißt jetzt „" + e.neu + "“" : "");
      case "angebot_angelegt": return "hat ein Angebot angelegt (" + e.neu + ")";
      case "angebot_geaendert": return "hat einen Entwurf geändert (" + e.alt + " → " + e.neu + ")";
      case "angebot_uebernommen": return "hat einen Entwurf des Agenten übernommen (" + e.neu + ")";
      case "angebot_gesendet": return "hat " + e.neu + " festgeschrieben";
      case "angebot_entschieden": {
        // "angenommen", "angenommen nach Ablauf (gültig bis 25.11.2026)" oder "abgelehnt: <Grund>"
        if (e.neu === "angenommen") return "hat " + angebot + " als angenommen festgehalten";
        const nachAblauf = /^angenommen nach Ablauf \((.*)\)$/.exec(e.neu);
        if (nachAblauf) return "hat " + angebot + " nach Ablauf als angenommen festgehalten (" + nachAblauf[1] + ")";
        return "hat " + angebot + " als abgelehnt festgehalten (" + e.neu.replace(/^abgelehnt: /, "Grund: ") + ")";
      }
      case "angebot_verworfen": return "hat einen Entwurf verworfen";
      case "angebot_zurueckgezogen":
        return "hat " + angebot + " zurückgezogen (" + e.neu.replace(/^zurückgezogen: /, "Grund: ") + ")";
      case "angebot_berichtigt": {
        // `alt` ist der Stand davor, `neu` "<Stand>: <Grund>"; der Stand selbst enthaelt kein ": ".
        // Nach Ablauf angenommen heisst er "angenommen nach Ablauf (gültig bis TT.MM.JJJJ)". Beide
        // Staende stehen so da, wie die Seite sie sonst nennt (STAND).
        const teil = e.neu.indexOf(": ");
        const ziel = teil < 0 ? e.neu : e.neu.slice(0, teil);
        const grund = teil < 0 ? "" : " (Grund: " + e.neu.slice(teil + 2) + ")";
        const nachAblauf = /^angenommen( nach Ablauf \(.*\))$/.exec(ziel);
        const zielText = ziel === "gesendet" ? "Entscheidung aufgehoben"
          : nachAblauf ? STAND.angenommen + nachAblauf[1] : (STAND[ziel] || ziel);
        return "hat die Entscheidung zu " + angebot + " berichtigt: " + (STAND[e.alt] || e.alt) + " → " + zielText + grund;
      }
      case "fassung_ersetzt":
        return "hat die kommende Fassung ab " + datum(e.alt) + " durch eine ab " + datum(e.neu) + " ersetzt";
      case "paket_ausgeblendet": return "hat das Paket „" + e.neu + "“ ausgeblendet";
      // `bezug` ist der Vertrag, `alt` die Nummer des Angebots, `neu` der Rechnungsname des Kunden.
      case "vertrag_unterschrieben": return "hat den Vertrag zu " + e.alt + " festgehalten (Kunde „" + e.neu + "“)";
      // `bezug` ist der Vertrag, `alt` die Nummer des Angebots, `neu` das Projekt.
      case "vertrag_weitergegeben":
        return "hat den Vertrag zu " + e.alt + " an Aufträge gemeldet (Projekt „" + e.neu + "“)";
      case "vertrag_weitergabe_abgelehnt":
        return "Aufträge hat die Weitergabe des Vertrags zu " + e.alt + " abgelehnt (Projekt „" + e.neu + "“)";
      default: return e.art;
    }
  }

  function verlaufZeigen(eintraege, angebote) {
    if (!eintraege.length) {
      $("verlauf").replaceChildren(leer("Noch nichts geschehen."));
      return;
    }
    const nummern = {};
    for (const a of angebote) nummern[a.id] = a.nummer;
    const punkte = eintraege.slice(0, VERLAUF_ZEIGEN).map((e) => el("li", {},
      el("span", { className: "klein zahl", textContent: zeitpunkt(e.zeit) }),
      el("span", {}, el("span", { className: "name", textContent: e.urheber }),
        " (" + (ART[e.urheber_art] || e.urheber_art) + ") " + verlaufSatz(e, nummern)),
      e.art.startsWith("angebot_")
        ? el("a", { href: "/angebot?id=" + encodeURIComponent(e.bezug), textContent: nummern[e.bezug] || "Entwurf" })
        : null));
    $("verlauf").replaceChildren(el("ul", { className: "liste" }, ...punkte));
  }

  // --- Laden ----------------------------------------------------------------------------------
  // Alles, was von /v1 kommt; auch nach „Weitergabe nachholen“ noch einmal.
  async function inhaltLaden() {
    try {
      const ich = await ruf("GET", "/v1/ich");
      $("wer").textContent = "Du arbeitest als " + ich.name + " (" + (ART[ich.art] || ich.art) + ").";
      if (ich.darf.includes("angebot_entwerfen")) {
        $("angebot-neu-platz").replaceChildren(el("a", { className: "knopf", href: "/angebot", textContent: "Neues Angebot" }));
      }
      const [wartet, angebote, preisliste, kunden, verlauf] = await Promise.all([ruf("GET", "/v1/wartet"),
        ruf("GET", "/v1/angebote"), ruf("GET", "/v1/preisliste"), ruf("GET", "/v1/kunden"), ruf("GET", "/v1/verlauf")]);
      const kundeNachId = {};
      for (const k of kunden) kundeNachId[k.id] = k;
      wartetZeigen(wartet, ich, kundeNachId);
      angeboteZeigen(angebote, kundeNachId);
      preislisteZeigen(preisliste);
      kundenZeigen(kunden);
      verlaufZeigen(verlauf, angebote);
      $("inhalt").hidden = false;
    } catch (fehler) {
      $("wer").textContent = "";
      melden(fehler.message);
    }
  }

  sichtZeigen();
  inhaltLaden();
})();

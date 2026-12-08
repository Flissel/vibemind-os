"use strict";
// Angebotsseite: ein Angebot ansehen, als Entwurf bearbeiten, senden, entscheiden, zurueckziehen, berichtigen.
// Alles kommt ueber /v1 und nur per textContent in die Seite. Mengen und Preise, die ein Mensch
// tippt ("1,5", "100,00"), werden am Komma in ganze Zahlen zerlegt, nie ueber Kommazahlen.
// Die Summe rechnet die Seite nur zur Anzeige; nach jedem Speichern gilt die Antwort des Dienstes.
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

  let ich = null;             // { name, art, darf }
  let liste = {};             // Schluessel -> Position der heute gueltigen Fassung
  let positionen = [];
  let pakete = [];
  let kunden = [];
  let angebot = null;         // letzte Antwort des Dienstes, null bei einem neuen Angebot
  let zeilen = [];            // Zeilen im Formular: { schluessel, name, einheit, text, menge, preis, grund, betragZelle, ... }
  let geaendert = false;
  let preiseNachgezogen = false;  // die Seite hat heutige Listenpreise vorgefuellt (F3)

  const PREISE_NEU = "Die Preisliste hat sich geändert. Die Preise unten sind die neuen; bitte prüfen und speichern.";
  const NICHT_MEHR = "Diese Leistung steht nicht mehr in der Preisliste. Bitte die Zeile entfernen.";
  const KEINE_LISTE = "Heute gilt keine Preisliste. Speichern geht erst wieder, wenn eine gilt.";
  // Wortgleich mit dem Satz, mit dem der Dienst das Berichtigen sperrt, sobald es einen Vertrag gibt.
  const VERTRAG_SPERRT = "Zu diesem Angebot gibt es einen Vertrag. Es lässt sich nicht mehr ändern.";
  // Die Marke neben „Vertrag seit …“, je Stand der Weitergabe an Auftraege: Art der Marke und Text.
  const WEITERGABE_MARKE = { offen: ["gesendet", "Weitergabe offen"],
    abgelehnt: ["abgelehnt", "Weitergabe abgelehnt – bitte von Hand klären"] };
  const NEU_LADEN_GING_NICHT = "Der neue Stand ließ sich nicht laden; bitte die Seite neu laden.";
  // Berichtigen geht von einer Entscheidung zur anderen oder zurueck nach gesendet (aufheben).
  const BERICHTIGEN_NACH = { angenommen: ["abgelehnt", "gesendet"], abgelehnt: ["angenommen", "gesendet"] };
  const BERICHTIGEN_TEXT = { angenommen: "Angenommen", abgelehnt: "Abgelehnt", gesendet: "Gesendet (Entscheidung aufheben)" };
  // So sperrt der Dienst das Annehmen nach Ablauf ohne Bestaetigung (speicher.py); ein Test haelt das fest.
  const ABGELAUFEN_SEIT = /^Das Angebot ist seit dem (\d{2}\.\d{2}\.\d{4}) abgelaufen\./;

  // --- Hilfen ---------------------------------------------------------------------------------
  const darf = (handlung) => Boolean(ich) && ich.darf.includes(handlung);
  const preisFelder = () => darf("preis_abweichen");
  // Wer nicht abweichen darf (der Agent), aendert keinen Entwurf, den ein Mensch gespeichert hat.
  const nurFuerMenschen = () => angebot !== null && angebot.von_mensch_bearbeitet && !preisFelder();
  const bearbeitbar = () => darf("angebot_entwerfen") && (angebot === null || angebot.stand === "entwurf")
    && !nurFuerMenschen();

  function centEingabe(cent) {
    return Math.floor(cent / 100) + "," + zweistellig(cent % 100);
  }

  // "1,5" -> 150, "1,15" -> 115, "100" -> 10000; mit `tausender` auch "1.234,56". Sonst null.
  function hundertstelLesen(text, tausender) {
    let t = String(text).replace(/[\s ]/g, "").replace(/€$/, "");
    if (tausender && /^\d{1,3}(\.\d{3})+(,\d*)?$/.test(t)) t = t.replace(/\./g, "");
    const teile = /^(\d{1,9})(?:,(\d{0,2}))?$/.exec(t);
    if (!teile) return null;
    const ganz = parseInt(teile[1], 10);
    const rest = teile[2] ? parseInt(teile[2].padEnd(2, "0"), 10) : 0;
    return ganz * 100 + rest;
  }

  function melden(text, fehler) {
    $("meldung").textContent = text;
    $("meldung").classList.toggle("fehler", Boolean(fehler));
    $("meldung").hidden = !text;
    if (text) $("meldung").scrollIntoView({ block: "nearest" });
  }

  async function versuchen(tun) {
    melden("", false);
    try { await tun(); } catch (fehler) { melden(fehler.message, true); }
  }

  function angebotsweg(nachsatz) {
    return "/v1/angebote/" + encodeURIComponent(angebot.id) + (nachsatz || "");
  }

  // Wie die Druckansicht: einmalig mit Menge 1 heisst nur „einmalig“, mit anderer Menge „2 ×“.
  function mengeAnzeige(hundertstel, einheit) {
    if (einheit === "einmalig") return hundertstel === 100 ? "einmalig" : mengeText(hundertstel) + " ×";
    return mengeText(hundertstel) + " " + (EINHEIT[einheit] || einheit);
  }

  // Der Tag nach einem reinen Tag ("2026-11-25" -> "2026-11-26"), ohne Zeitzone: von da an ist ein
  // Angebot mit diesem `gueltig_bis` abgelaufen.
  function tagDanach(iso) {
    const [jahr, monat, tag] = iso.slice(0, 10).split("-").map((teil) => parseInt(teil, 10));
    return new Date(Date.UTC(jahr, monat - 1, tag + 1)).toISOString().slice(0, 10);
  }

  // Der deutsche Tag eines Zeitpunkts ("05.12.2026"), etwa seit wann es einen Vertrag gibt.
  function tagVon(iso) {
    return zeitpunkt(iso).slice(0, 10);
  }

  function ablaufFrage(seit) {
    return "Dieses Angebot ist seit dem " + seit + " abgelaufen. Trotzdem als angenommen eintragen?";
  }

  // --- Angaben oben -----------------------------------------------------------------------------
  function angabenZeigen() {
    const neu = angebot === null;
    const titel = neu ? "Neues Angebot" : angebot.nummer ? "Angebot " + angebot.nummer : "Angebot (Entwurf)";
    $("titel").textContent = titel;
    document.title = titel + " – Abrechnung";
    $("teil-angaben").hidden = neu;
    if (neu) return;

    const stand = angebot.anzeige_stand;
    $("stand").replaceChildren(el("span", { className: "marke " + stand, textContent: STAND[stand] || stand }));
    const vertrag = angebot.vertrag;
    $("vertrag-marke").replaceChildren(vertrag
      ? el("span", { className: "marke angenommen", textContent: "Vertrag seit " + tagVon(vertrag.unterschrieben_am) })
      : "");
    // Nur zu einem Projekt gibt es eine Weitergabe an Auftraege; erledigt braucht keine Marke.
    const weitergabe = vertrag ? WEITERGABE_MARKE[vertrag.weitergabe] : undefined;
    $("weitergabe-marke").replaceChildren(weitergabe ? el("span", { className: "marke " + weitergabe[0],
      textContent: weitergabe[1] }) : "");
    const paare = [["Nummer", angebot.nummer || "noch keine – die Nummer entsteht beim Senden"]];
    if (angebot.kunde) {
      paare.push(["Kunde", angebot.empfaenger_name || angebot.kunde.rechnungsname]);
    } else {
      // An ein Projekt: Der Kunde steht erst mit dem Vertrag fest, und zwar nur im Vertrag.
      paare.push(["Projekt", angebot.projekt_ref]);
      if (angebot.kontakt_ref) paare.push(["Sales-Kontakt", angebot.kontakt_ref]);
      if (angebot.empfaenger_name) paare.push(["Empfänger", angebot.empfaenger_name]);
      if (vertrag) {
        const kunde = kunden.find((k) => k.id === vertrag.kunde_id);
        paare.push(["Kunde", kunde ? kunde.rechnungsname : "nicht in der geladenen Liste – bitte neu laden"]);
      }
    }
    if (angebot.empfaenger_anschrift) paare.push(["Anschrift", angebot.empfaenger_anschrift]);
    paare.push(["Angelegt am", zeitpunkt(angebot.angelegt_am)]);
    const von = angebot.angelegt_von;
    if (von) paare.push(["Angelegt von", von.name + " (" + (ART[von.art] || von.art) + ")"]);
    if (angebot.gesendet_am) {
      paare.push(["Gesendet am", zeitpunkt(angebot.gesendet_am)]);
      paare.push(["Gültig bis", datum(angebot.gueltig_bis) + (stand === "abgelaufen" ? " (abgelaufen)" : "")]);
    } else {
      paare.push(["Gültigkeit", angebot.gueltig_tage + " Tage ab dem Senden"]);
    }
    if (angebot.absage_grund) paare.push(["Grund der Absage", angebot.absage_grund]);
    if (angebot.zurueckgezogen_am) {
      paare.push(["Zurückgezogen am", zeitpunkt(angebot.zurueckgezogen_am)]);
      paare.push(["Grund des Rückzugs", angebot.rueckzug_grund]);
    }
    if (angebot.berichtigung_grund) paare.push(["Grund der Berichtigung", angebot.berichtigung_grund]);
    $("angaben").replaceChildren(...paare.flatMap(([name, wert]) => [
      el("dt", { textContent: name }), el("dd", { className: "mehrzeilig", textContent: wert })]));
  }

  // --- Zeilen -----------------------------------------------------------------------------------
  function zeileAusPosition(p, mengeHundertstel) {
    return { schluessel: p.schluessel, name: p.name, einheit: p.einheit, text: p.text,
      menge: mengeText(mengeHundertstel), preis: centEingabe(p.preis_cent), grund: "" };
  }

  function listenpreis(zeile) {
    const p = liste[zeile.schluessel];
    return p ? p.preis_cent : null;
  }

  // Warum eine Zeile keinen Listenpreis hat: Die Leistung fehlt in der geltenden Fassung, oder
  // heute gilt gar keine (dann gibt es keine Positionen).
  function ohneListenpreis() {
    return positionen.length ? NICHT_MEHR : KEINE_LISTE;
  }

  function spalten() {
    if (!bearbeitbar()) return [["Leistung"], ["Menge", "zahl"], ["Einzelpreis", "zahl"], ["Betrag", "zahl"]];
    if (preisFelder()) {
      return [["Leistung"], ["Menge"], ["Einzelpreis"], ["Grund für abweichenden Preis"], ["Betrag", "zahl"], [""]];
    }
    return [["Leistung"], ["Menge"], ["Einzelpreis", "zahl"], ["Betrag", "zahl"], [""]];
  }

  function leistungZelle(zeile) {
    return el("td", {}, el("div", { className: "name", textContent: zeile.name }),
      zeile.text ? el("div", { className: "text", textContent: zeile.text }) : null);
  }

  function zeileLesen(z) {
    const abweichend = z.einzelpreis_cent !== z.listenpreis_cent;
    const preis = el("td", { className: "zahl" }, euro(z.einzelpreis_cent));
    if (abweichend) {
      preis.append(el("div", { className: "klein", textContent: "Liste " + euro(z.listenpreis_cent) }));
      if (z.grund) preis.append(el("div", { className: "klein", textContent: "Grund: " + z.grund }));
    }
    return el("tr", {}, leistungZelle(z),
      el("td", { className: "zahl", textContent: mengeAnzeige(z.menge_hundertstel, z.einheit) }),
      preis,
      el("td", { className: "zahl", textContent: euro(z.betrag_cent) }));
  }

  function zeileBearbeiten(zeile, nr) {
    const menge = el("input", { type: "text", className: "menge", value: zeile.menge, inputMode: "decimal",
      ariaLabel: "Menge in Zeile " + nr });
    menge.addEventListener("input", () => { zeile.menge = menge.value; nachEingabe(); });
    zeile.mengeFeld = menge;
    zeile.betragZelle = el("td", { className: "zahl" });
    const weg = el("button", { type: "button", className: "still klein", textContent: "Entfernen",
      ariaLabel: "Zeile " + nr + " entfernen" });
    weg.addEventListener("click", () => {
      zeilen = zeilen.filter((z) => z !== zeile);
      geaendert = true;
      zeilenZeigen();
    });
    const mengeZelle = el("td", { className: "einheit" }, menge, " ", el("span", { className: "klein", textContent: EINHEIT[zeile.einheit] || zeile.einheit }));

    if (!preisFelder()) {
      zeile.preisZelle = el("td", { className: "zahl" });
      return el("tr", {}, leistungZelle(zeile), mengeZelle, zeile.preisZelle, zeile.betragZelle, el("td", {}, weg));
    }

    const preis = el("input", { type: "text", className: "preis", value: zeile.preis, inputMode: "decimal",
      ariaLabel: "Einzelpreis in Zeile " + nr });
    const grund = el("input", { type: "text", className: "grund", value: zeile.grund, maxLength: 500,
      placeholder: "nötig, wenn der Preis abweicht", ariaLabel: "Grund in Zeile " + nr });
    preis.addEventListener("input", () => { zeile.preis = preis.value; nachEingabe(); });
    grund.addEventListener("input", () => { zeile.grund = grund.value; nachEingabe(); });
    zeile.preisFeld = preis;
    zeile.grundFeld = grund;
    zeile.listeText = el("div", { className: "klein" });
    return el("tr", {}, leistungZelle(zeile), mengeZelle,
      el("td", {}, preis, " €", zeile.listeText), el("td", {}, grund), zeile.betragZelle, el("td", {}, weg));
  }

  // Aktualisiert Betraege, Summe und Markierungen, ohne die Felder neu zu bauen.
  function nachEingabe() {
    geaendert = true;
    rechnen();
  }

  // Unveraendert zeigt jede Zeile den gespeicherten Betrag aus der Antwort des Dienstes.
  function rechnen() {
    let summe = 0;
    let vollstaendig = true;
    for (const zeile of zeilen) {
      const menge = hundertstelLesen(zeile.menge, false);
      const lp = listenpreis(zeile);
      const preis = preisFelder() ? hundertstelLesen(zeile.preis, true) : lp;
      const gespeichert = geaendert ? null : zeile.gespeichert;
      if (zeile.preisZelle) {
        const je = " " + (JE[zeile.einheit] || "");
        if (gespeichert && gespeichert.einzelpreis_cent !== lp) {
          zeile.preisZelle.replaceChildren(euro(gespeichert.einzelpreis_cent) + je, el("div", { className: "klein",
            textContent: lp === null ? ohneListenpreis() : "nach dem Speichern " + euro(lp) }));
        } else {
          zeile.preisZelle.replaceChildren(lp === null ? ohneListenpreis() : euro(lp) + je);
        }
      }
      zeile.mengeFeld.classList.toggle("falsch", menge === null);
      if (zeile.preisFeld) {
        zeile.preisFeld.classList.toggle("falsch", preis === null);
        const abweichend = preis !== null && preis !== lp;
        zeile.listeText.textContent = lp === null ? ohneListenpreis()
          : (abweichend ? "weicht ab, Liste " : "Listenpreis ") + euro(lp) + " " + (JE[zeile.einheit] || "");
        zeile.grundFeld.hidden = !abweichend;
      }
      if (gespeichert) {
        summe += gespeichert.betrag_cent;
        zeile.betragZelle.textContent = euro(gespeichert.betrag_cent);
      } else if (menge === null || preis === null) {
        vollstaendig = false;
        zeile.betragZelle.textContent = "–";
      } else {
        const betrag = zeilenbetrag(menge, preis);
        summe += betrag;
        zeile.betragZelle.textContent = euro(betrag);
      }
    }
    $("summe").textContent = vollstaendig ? euro(summe) : "–";
    $("ungespeichert").hidden = !geaendert;
  }

  function zeilenZeigen() {
    const koepfe = spalten();
    $("zeilen-kopf").replaceChildren(...koepfe.map(([text, klasse]) => el("th", { textContent: text, className: klasse || "" })));
    const offen = bearbeitbar();
    $("summe-text").colSpan = koepfe.length - (offen ? 2 : 1);
    $("summe-rest").hidden = !offen;

    if (!offen) {
      $("zeilen").replaceChildren(...angebot.zeilen.map(zeileLesen));
      $("summe").textContent = euro(angebot.summe_cent);
      $("ungespeichert").hidden = true;
      return;
    }
    if (!zeilen.length) {
      $("zeilen").replaceChildren(el("tr", {}, el("td", { colSpan: koepfe.length, className: "leer",
        textContent: "Noch keine Zeilen. Wähle unten eine Leistung oder ein Paket." })));
    } else {
      $("zeilen").replaceChildren(...zeilen.map((z, i) => zeileBearbeiten(z, i + 1)));
    }
    rechnen();
    if (!geaendert && angebot !== null) $("summe").textContent = euro(angebot.summe_cent);
  }

  // --- Formular: Kunde, Gueltigkeit, Hinzufuegen --------------------------------------------------
  function formularVorbereiten() {
    const offen = bearbeitbar();
    $("kopfwahl").hidden = !offen;
    $("hinzufuegen").hidden = !offen;
    if (!offen) return;

    const kundeWahl = angebot && angebot.kunde ? angebot.kunde.id : "";
    $("kunde").replaceChildren(
      el("option", { value: "", textContent: kunden.length ? "Bitte wählen …" : "Noch keine Kunden", disabled: true }),
      ...kunden.map((k) => el("option", { value: k.id, textContent: k.rechnungsname })));
    $("kunde").value = kundeWahl;
    $("fuer").value = angebot && !angebot.kunde ? "projekt" : "kunde";
    $("projekt").value = angebot ? angebot.projekt_ref : "";
    $("kontakt").value = angebot ? angebot.kontakt_ref : "";
    empfaengerFelderZeigen();
    $("tage").value = String(angebot ? angebot.gueltig_tage : 30);

    $("neu-position").replaceChildren(...(positionen.length
      ? positionen.map((p) => el("option", { value: p.schluessel,
        textContent: p.name + " – " + euro(p.preis_cent) + " " + (JE[p.einheit] || "") }))
      : [el("option", { value: "", textContent: "Heute gilt keine Preisliste" })]));
    $("position-dazu").disabled = !positionen.length;
    $("neu-paket").replaceChildren(...(pakete.length
      ? pakete.map((p) => el("option", { value: p.id, textContent: p.name }))
      : [el("option", { value: "", textContent: "Keine Pakete" })]));
    $("paket-dazu").disabled = !pakete.length;
  }

  // Ein Angebot geht an einen Kunden oder an ein Projekt (mit Sales-Kontakt); ein Entwurf darf wechseln.
  function empfaengerFelderZeigen() {
    const projekt = $("fuer").value === "projekt";
    $("kunde-feld").hidden = projekt;
    $("projekt-feld").hidden = !projekt;
    $("kontakt-feld").hidden = !projekt;
  }

  $("fuer").addEventListener("change", () => { empfaengerFelderZeigen(); geaendert = true; rechnen(); });
  $("kunde").addEventListener("change", () => { geaendert = true; rechnen(); });
  $("projekt").addEventListener("input", () => { geaendert = true; rechnen(); });
  $("kontakt").addEventListener("input", () => { geaendert = true; rechnen(); });
  $("tage").addEventListener("input", () => { geaendert = true; rechnen(); });

  $("position-dazu").addEventListener("click", () => {
    const p = liste[$("neu-position").value];
    if (!p) return;
    zeilen.push(zeileAusPosition(p, 100));
    geaendert = true;
    zeilenZeigen();
  });

  $("paket-dazu").addEventListener("click", () => {
    const paket = pakete.find((p) => p.id === $("neu-paket").value);
    if (!paket) return;
    for (const z of paket.zeilen) {
      const p = liste[z.schluessel];
      if (p) zeilen.push(zeileAusPosition(p, z.menge_hundertstel));
      else zeilen.push({ schluessel: z.schluessel, name: z.schluessel, einheit: "einmalig", text: "",
        menge: mengeText(z.menge_hundertstel), preis: "", grund: "" });
    }
    geaendert = true;
    zeilenZeigen();
  });

  // --- Aktionen ---------------------------------------------------------------------------------
  function knopf(text, klasse, tun) {
    const b = el("button", { type: "button", className: klasse, textContent: text });
    b.addEventListener("click", () => versuchen(tun));
    return b;
  }

  // Ein Leseweg: { daten } oder { fehler } mit dem Satz des Dienstes; wirft nie.
  async function quelleLesen(pfad) {
    try {
      return { daten: await ruf("GET", pfad), fehler: null };
    } catch (f) {
      return { daten: null, fehler: f.message };
    }
  }

  function textOderLeer(wert) {
    return typeof wert === "string" ? wert.trim() : "";
  }

  // Der Empfaenger eines Angebots an ein Projekt aus Sales (Kontakt) und Auftraegen (K3, die
  // Rechnungsadresse): Name ist die Firma, sonst der Name; die Anschrift ist der Name (nur neben einer
  // Firma) und K3, wenn es beantwortet oder bestaetigt ist. Gefuellt wird nur ein Feld, das noch leer
  // ist, wenn die Antworten ankommen, gekuerzt auf seine Laenge; danach bleibt alles bearbeitbar.
  // Scheitert ein Weg, bleibt sein Teil leer, und ein ruhiger Hinweis nennt den Satz des Dienstes.
  async function empfaengerVorausfuellen(nameFeld, anschriftFeld, hinweis, los) {
    const [kontakt, projekt] = await Promise.all([
      angebot.kontakt_ref ? quelleLesen("/v1/quellen/kontakte/" + encodeURIComponent(angebot.kontakt_ref))
        : { daten: null, fehler: null },
      quelleLesen("/v1/quellen/projekte/" + encodeURIComponent(angebot.projekt_ref))]);
    const k = kontakt.daten || {};
    const felder = projekt.daten && Array.isArray(projekt.daten.felder) ? projekt.daten.felder : [];
    const k3 = felder.find((f) => f && f.feld_id === "K3" && (f.status === "beantwortet" || f.status === "bestaetigt"));
    const firma = textOderLeer(k.firma);
    const person = textOderLeer(k.name);
    const empfaenger = firma || person;
    const anschrift = [firma ? person : "", k3 ? textOderLeer(k3.antwort) : ""].filter(Boolean).join("\n");

    let gefuellt = false;
    for (const [feld, wert] of [[nameFeld, empfaenger], [anschriftFeld, anschrift]]) {
      if (!wert || feld.value.trim()) continue;
      feld.value = wert.slice(0, feld.maxLength);
      gefuellt = true;
    }
    // Wie bei einer Eingabe: Der Knopf richtet sich nach dem Namen.
    nameFeld.dispatchEvent(new Event("input"));

    // Hat ein Weg gefuellt und der andere ist gescheitert, sagt der Hinweis beides: Die Felder sind
    // nicht leer, also darf er nicht nur „nicht moeglich“ sagen.
    const fehler = [kontakt.fehler, projekt.fehler].filter(Boolean);
    hinweis.textContent = fehler.length && gefuellt ? "Teilweise vorausgefüllt, bitte prüfen. Nicht möglich: " + fehler.join(" ")
      : fehler.length ? "Vorausfüllen nicht möglich: " + fehler.join(" ")
      : gefuellt ? "Vorausgefüllt aus Sales und Aufträge. Bitte prüfen." : "";
    hinweis.hidden = !hinweis.textContent;
  }

  function aktionenZeigen() {
    const teile = [];
    const offen = bearbeitbar();
    if (offen) teile.push(el("button", { type: "submit", textContent: "Speichern" }));
    if (angebot !== null) {
      // In derselben Ansicht: In der App ginge ein neues Fenster ohne Anmeldung in den System-Browser.
      teile.push(el("a", { className: "knopf still", href: angebotsweg("/druck"), textContent: "Druckansicht" }));
    }
    if (offen && angebot !== null && darf("angebot_senden") && angebot.kunde) {
      teile.push(el("span", { className: "aktion" }, knopf("Senden", "", () => senden(null))));
    } else if (offen && angebot !== null && darf("angebot_senden")) {
      // An ein Projekt: Den Empfaenger nennt der Mensch beim Senden; ohne Namen geht es nicht. Die Seite
      // fuellt ihn aus Sales und Auftraegen vor, der Mensch prueft und aendert.
      const name = el("input", { type: "text", className: "grund", maxLength: 200, ariaLabel: "Name des Empfängers" });
      // Drei Zeilen: Name, Strasse und Ort der vorausgefuellten Anschrift stehen ohne Blaettern da.
      const anschrift = el("textarea", { maxLength: 500, rows: 3, ariaLabel: "Anschrift des Empfängers" });
      const los = knopf("Senden", "", () => senden({ name: name.value.trim(), anschrift: anschrift.value }));
      const hinweis = el("p", { className: "erklaerung", hidden: true });
      los.disabled = true;
      name.addEventListener("input", () => { los.disabled = !name.value.trim(); });
      teile.push(el("span", { className: "aktion" },
        el("label", {}, "Name des Empfängers", name),
        el("label", {}, "Anschrift des Empfängers", anschrift), los), hinweis);
      empfaengerVorausfuellen(name, anschrift, hinweis, los);
    }
    if (offen && angebot !== null && darf("angebot_verwerfen")) {
      teile.push(knopf("Verwerfen", "warn", verwerfen));
    }
    if (offen && angebot !== null && darf("angebot_senden")) {
      teile.push(el("p", { className: "erklaerung",
        textContent: "Senden schreibt das Angebot fest, vergibt die Nummer und hält es als gesendet fest. "
          + "Verschickt wird in dieser Fassung nichts – die Druckansicht gibst du selbst weiter." }));
    }
    if (angebot !== null && angebot.stand === "gesendet" && darf("angebot_entscheiden")) {
      const grund = el("input", { type: "text", className: "grund", maxLength: 500, placeholder: "z. B. zu teuer",
        ariaLabel: "Grund der Absage" });
      teile.push(el("span", { className: "aktion" },
        knopf("Angenommen", "", () => entscheiden("angenommen", ""))));
      teile.push(el("span", { className: "aktion" },
        el("label", {}, "Grund der Absage", grund),
        knopf("Abgelehnt", "warn", () => entscheiden("abgelehnt", grund.value))));
    }
    // Zurueckziehen auch, wenn es als abgelaufen angezeigt wird: Der Stand ist dann noch gesendet.
    if (angebot !== null && angebot.stand === "gesendet" && darf("angebot_zurueckziehen")) {
      const grund = el("input", { type: "text", className: "grund", maxLength: 500,
        placeholder: "z. B. Kunde hat per Mail abgesagt", ariaLabel: "Grund des Rückzugs" });
      teile.push(el("span", { className: "aktion" },
        el("label", {}, "Grund des Rückzugs", grund),
        knopf("Zurückziehen", "warn", () => zurueckziehen(grund.value))));
    }
    const entschieden = angebot !== null && (angebot.stand === "angenommen" || angebot.stand === "abgelehnt");
    // Mit Vertrag ist das Angebot endgueltig: Der Dienst sperrt das Berichtigen (VERTRAG_SPERRT).
    const berichtigbar = entschieden && !angebot.vertrag && darf("angebot_berichtigen");
    if (berichtigbar) {
      const wahl = el("select", { ariaLabel: "Neuer Stand" }, ...BERICHTIGEN_NACH[angebot.stand].map((stand) =>
        el("option", { value: stand, textContent: BERICHTIGEN_TEXT[stand] })));
      const grund = el("input", { type: "text", className: "grund", maxLength: 500,
        placeholder: "z. B. Kunde hat doch zugesagt", ariaLabel: "Grund der Berichtigung" });
      teile.push(el("span", { className: "aktion" },
        el("label", {}, "Neuer Stand", wahl),
        el("label", {}, "Grund der Berichtigung", grund),
        knopf("Berichtigen", "still", () => berichtigen(wahl.value, grund.value))));
    }
    if (angebot !== null && !offen) {
      let satz = "Dieses Angebot ist festgeschrieben und lässt sich nicht mehr ändern.";
      if (angebot.stand === "verworfen") satz = "Dieser Entwurf ist verworfen und lässt sich nicht mehr ändern.";
      else if (angebot.stand === "zurueckgezogen") {
        satz = "Dieses Angebot ist zurückgezogen und gilt nicht mehr. Die Nummer bleibt vergeben.";
      } else if (angebot.vertrag) {
        satz = VERTRAG_SPERRT;
      } else if (berichtigbar) {
        satz = "Die Zeilen sind festgeschrieben. Die Entscheidung lässt sich mit Grund berichtigen.";
      } else if (angebot.stand === "entwurf") {
        satz = nurFuerMenschen() ? "Diesen Entwurf hat ein Mensch bearbeitet. Als Agent kannst du ihn nur ansehen."
          : "Du kannst diesen Entwurf nur ansehen.";
      }
      teile.push(el("p", { className: "erklaerung", textContent: satz }));
    }
    $("aktionen").replaceChildren(...teile);
  }

  function hinweisZeigen() {
    $("hinweis").textContent = preiseNachgezogen ? PREISE_NEU : "";
    $("hinweis").hidden = !preiseNachgezogen;
  }

  // Uebernimmt die Antwort des Dienstes und baut die Seite daraus neu. Eine Zeile, die zum
  // damaligen Listenpreis gespeichert wurde, bekommt den heutigen, wenn der ein anderer ist; eine
  // Zeile mit bewusster Abweichung bleibt, wie sie ist.
  function angebotUebernehmen(daten) {
    angebot = daten;
    const offen = bearbeitbar();
    preiseNachgezogen = false;
    zeilen = daten.zeilen.map((z) => {
      const heute = liste[z.schluessel];
      const nachziehen = offen && heute !== undefined && z.einzelpreis_cent === z.listenpreis_cent
        && heute.preis_cent !== z.listenpreis_cent;
      if (nachziehen) preiseNachgezogen = true;
      return { schluessel: z.schluessel, name: z.name, einheit: z.einheit, text: z.text,
        menge: mengeText(z.menge_hundertstel), preis: centEingabe(nachziehen ? heute.preis_cent : z.einzelpreis_cent),
        grund: z.grund,
        gespeichert: nachziehen ? null : { einzelpreis_cent: z.einzelpreis_cent, betrag_cent: z.betrag_cent } };
    });
    geaendert = preiseNachgezogen;
    if (window.location.search !== "?id=" + encodeURIComponent(daten.id)) {
      window.history.replaceState(null, "", "/angebot?id=" + encodeURIComponent(daten.id));
    }
    allesZeigen();
  }

  function allesZeigen() {
    angabenZeigen();
    hinweisZeigen();
    formularVorbereiten();
    zeilenZeigen();
    aktionenZeigen();
  }

  function rumpfBauen() {
    // Genau einer: ein Kunde, oder ein Projekt mit Sales-Kontakt. Ohne Projekt ist der Verweis "", nie null.
    let empfaenger;
    if ($("fuer").value === "projekt") {
      const projekt = $("projekt").value.trim();
      if (!projekt) throw new Error("Bitte das Projekt angeben.");
      empfaenger = { kunde_id: null, projekt_ref: projekt, kontakt_ref: $("kontakt").value.trim() };
    } else {
      const kundeId = $("kunde").value;
      if (!kundeId) throw new Error("Bitte einen Kunden wählen.");
      empfaenger = { kunde_id: kundeId, projekt_ref: "", kontakt_ref: "" };
    }
    const tage = /^\d{1,3}$/.test($("tage").value.trim()) ? parseInt($("tage").value.trim(), 10) : null;
    if (tage === null) throw new Error("Gültigkeit bitte als ganze Zahl von Tagen eingeben, zum Beispiel 30.");
    if (!zeilen.length) throw new Error("Bitte mindestens eine Zeile hinzufügen.");
    const rumpfZeilen = zeilen.map((zeile, i) => {
      const menge = hundertstelLesen(zeile.menge, false);
      if (menge === null) throw new Error("Zeile " + (i + 1) + ": Menge bitte als Zahl wie 1 oder 1,5 eingeben.");
      const eintrag = { schluessel: zeile.schluessel, menge_hundertstel: menge };
      if (preisFelder()) {
        const preis = hundertstelLesen(zeile.preis, true);
        if (preis === null) throw new Error("Zeile " + (i + 1) + ": Preis bitte als Betrag wie 100 oder 100,00 eingeben.");
        if (preis !== listenpreis(zeile)) {
          eintrag.einzelpreis_cent = preis;
          eintrag.grund = zeile.grund;
        }
      }
      return eintrag;
    });
    return { ...empfaenger, gueltig_tage: tage, zeilen: rumpfZeilen };
  }

  // Nach einer 409 (jemand hat den Entwurf oder den Kunden inzwischen geaendert): Angebot und
  // Kunden neu vom Dienst. Was hier ungespeichert stand, ist danach weg; der Satz des Dienstes bleibt,
  // auch wenn das Neuladen scheitert: Dann sagt nur `false` es dem Aufrufer, kein eigener Fehler.
  async function neuLaden() {
    try {
      const [daten, kundenListe] = await Promise.all([ruf("GET", angebotsweg()), ruf("GET", "/v1/kunden")]);
      kunden = kundenListe;
      angebotUebernehmen(daten);
    } catch (_) {
      return false;
    }
    return true;
  }

  // Der Kunde des Angebots, wie diese Seite ihn zuletzt vom Dienst bekommen hat.
  function geladenerKunde() {
    const kunde = kunden.find((k) => k.id === angebot.kunde.id);
    if (!kunde) throw new Error("Der Kunde fehlt in der geladenen Liste. Bitte die Seite neu laden.");
    return kunde;
  }

  async function speichern() {
    const rumpf = rumpfBauen();
    const neu = angebot === null;
    let daten;
    try {
      // Geaendert wird nur der Stand, den diese Seite zuletzt vom Dienst bekommen hat.
      daten = neu ? await ruf("POST", "/v1/angebote", rumpf)
        : await ruf("PUT", angebotsweg(), { ...rumpf, version: angebot.version });
    } catch (fehler) {
      if (fehler.status === 409 && !(await neuLaden())) fehler.message += " " + NEU_LADEN_GING_NICHT;
      throw fehler;
    }
    angebotUebernehmen(daten);
    melden("Gespeichert.", false);
  }

  // `empfaenger` ist null an einen Kunden; an ein Projekt { name, anschrift }, wie der Mensch sie eingab.
  async function senden(empfaenger) {
    if (geaendert) throw new Error("Bitte erst speichern. Gesendet wird der gespeicherte Stand.");
    const kunde = empfaenger === null ? geladenerKunde() : null;
    if (kunde === null && !empfaenger.name) throw new Error("Bitte den Namen des Empfängers angeben.");
    const abweichend = angebot.abweichung ? " Mindestens ein Preis weicht vom Listenpreis ab." : "";
    if (!window.confirm("Angebot an " + (kunde ? kunde.rechnungsname : empfaenger.name) + " über "
      + euro(angebot.summe_cent) + " festschreiben und als gesendet festhalten?" + abweichend
      + " Danach lässt es sich nicht mehr ändern. Verschickt wird nichts.")) return;
    let daten;
    try {
      // Festgeschrieben wird nur der Stand von Entwurf und Kunde, den diese Seite gezeigt hat; an ein
      // Projekt ohne `kunde_version`, mit dem genannten Empfaenger.
      daten = kunde === null
        ? await ruf("POST", angebotsweg("/senden"), { version: angebot.version, empfaenger_name: empfaenger.name,
          empfaenger_anschrift: empfaenger.anschrift })
        : await ruf("POST", angebotsweg("/senden"), { version: angebot.version,
          kunde_version: kunde.version });
    } catch (fehler) {
      if (fehler.status === 409 && !(await neuLaden())) fehler.message += " " + NEU_LADEN_GING_NICHT;
      throw fehler;
    }
    angebotUebernehmen(daten);
    melden("Festgeschrieben als " + angebot.nummer + ". Verschickt wurde nichts.", false);
  }

  async function verwerfen() {
    if (!window.confirm("Diesen Entwurf verwerfen? Er bleibt im Verlauf sichtbar, lässt sich aber nicht mehr senden.")) return;
    angebotUebernehmen(await ruf("POST", angebotsweg("/verwerfen"), {}));
    melden("Der Entwurf ist verworfen.", false);
  }

  // Schickt ein Annehmen (Entscheiden oder Berichtigen nach angenommen). Ist das Angebot abgelaufen
  // und hat die Seite das nicht schon vorher gefragt, sperrt der Dienst mit 409 und schreibt nichts;
  // sein Satz nennt den Tag. Dann fragt die Seite wie beim Annehmen und schickt erst nach Ja noch einmal,
  // mit `ablauf_bestaetigt: true`. Abbrechen gibt null zurueck und schickt nichts weiter.
  async function annehmenSchicken(weg, rumpf, bestaetigt) {
    try {
      return await ruf("POST", weg, { ...rumpf, ablauf_bestaetigt: bestaetigt });
    } catch (fehler) {
      const ablauf = fehler.status === 409 && !bestaetigt ? ABGELAUFEN_SEIT.exec(fehler.message) : null;
      if (!ablauf) throw fehler;
      if (!window.confirm(ablaufFrage(ablauf[1]))) return null;
      return await ruf("POST", weg, { ...rumpf, ablauf_bestaetigt: true });
    }
  }

  async function entscheiden(stand, grund) {
    if (stand === "abgelehnt" && !grund.trim()) throw new Error("Bitte den Grund der Absage angeben.");
    // Abgelaufen (das sagt der Dienst mit `anzeige_stand`): nur diese eine Rueckfrage, dann bestaetigt.
    const nachAblauf = stand === "angenommen" && angebot.anzeige_stand === "abgelaufen";
    const frage = nachAblauf ? ablaufFrage(datum(tagDanach(angebot.gueltig_bis)))
      : angebot.nummer + " über " + euro(angebot.summe_cent) + " als " + stand + " festhalten? "
        + "Ändern lässt sich das danach nur noch mit Grund über „Berichtigen“.";
    if (!window.confirm(frage)) return;
    const daten = stand === "angenommen"
      ? await annehmenSchicken(angebotsweg("/entscheidung"), { stand: stand, grund: grund }, nachAblauf)
      : await ruf("POST", angebotsweg("/entscheidung"), { stand: stand, grund: grund });
    if (daten === null) {
      melden("Nichts geändert.", false);
      return;
    }
    angebotUebernehmen(daten);
    melden(stand === "angenommen" ? "Als angenommen festgehalten." : "Als abgelehnt festgehalten.", false);
  }

  async function zurueckziehen(grund) {
    if (!grund.trim()) throw new Error("Bitte den Grund des Rückzugs angeben.");
    if (!window.confirm(angebot.nummer + " über " + euro(angebot.summe_cent) + " zurückziehen? Danach gilt es "
      + "nicht mehr und lässt sich weder entscheiden noch berichtigen. Die Nummer bleibt vergeben.")) return;
    angebotUebernehmen(await ruf("POST", angebotsweg("/zurueckziehen"), { grund: grund }));
    melden("Zurückgezogen. Das Angebot gilt nicht mehr.", false);
  }

  async function berichtigen(stand, grund) {
    if (!grund.trim()) throw new Error("Bitte den Grund der Berichtigung angeben.");
    if (!window.confirm("Die Entscheidung zu " + angebot.nummer + " von „" + STAND[angebot.stand] + "“ auf „"
      + BERICHTIGEN_TEXT[stand] + "“ berichtigen?")) return;
    const daten = stand === "angenommen"
      ? await annehmenSchicken(angebotsweg("/berichtigen"), { stand: stand, grund: grund }, false)
      : await ruf("POST", angebotsweg("/berichtigen"), { stand: stand, grund: grund });
    if (daten === null) {
      melden("Nichts geändert.", false);
      return;
    }
    angebotUebernehmen(daten);
    melden("Berichtigt.", false);
  }

  $("formular").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    if (bearbeitbar()) versuchen(speichern);
  });

  // --- Laden ------------------------------------------------------------------------------------
  async function laden() {
    sichtZeigen();
    try {
      ich = await ruf("GET", "/v1/ich");
      $("wer").textContent = "Du arbeitest als " + ich.name + " (" + (ART[ich.art] || ich.art) + ").";
      const id = new URLSearchParams(window.location.search).get("id");
      const [preisliste, kundenListe] = await Promise.all([ruf("GET", "/v1/preisliste"), ruf("GET", "/v1/kunden")]);
      positionen = preisliste.fassung ? preisliste.fassung.positionen : [];
      liste = {};
      for (const p of positionen) liste[p.schluessel] = p;
      // Ein ausgeblendetes Paket steht nicht zur Wahl: Die Seite schickt beim Anlegen die Zeilen, nicht
      // `paket_id`, darum griffe die Sperre des Dienstes hier nicht.
      pakete = preisliste.pakete.filter((p) => !p.ausgeblendet);
      kunden = kundenListe;
      if (id) {
        angebotUebernehmen(await ruf("GET", "/v1/angebote/" + encodeURIComponent(id)));
      } else if (!darf("angebot_entwerfen")) {
        throw new Error("Du darfst keine Angebote anlegen.");
      } else {
        allesZeigen();
      }
      $("inhalt").hidden = false;
    } catch (fehler) {
      melden(fehler.message, true);
    }
  }

  laden();
})();

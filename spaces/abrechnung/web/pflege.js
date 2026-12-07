"use strict";
// Pflegeseite der Abrechnung: Kunden, Pakete und Preisliste. Alles kommt ueber /v1 und nur per
// textContent in die Seite. Pflegen duerfen nur Menschen; ein Agent sieht alles nur lesend.
// Euro gehen als Text in ganze Cent ueber, nie ueber eine Kommazahl; Fehler stehen vor dem Senden
// am Feld.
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

  const BITTE_AUSFUELLEN = "Bitte ausfüllen.";
  const EURO_FALSCH = "Bitte einen Betrag in Euro angeben, etwa 1.234,50 (höchstens zwei Stellen nach dem Komma, "
    + "nicht negativ).";
  const MENGE_FALSCH = "Bitte eine Menge über 0 angeben, etwa 1 oder 1,5.";
  const SCHLUESSEL_FALSCH = "Nur Kleinbuchstaben, Ziffern und _, vorne ein Buchstabe, 2 bis 31 Zeichen.";
  const SCHLUESSEL_DOPPELT = "Dieser Schlüssel kommt schon vor.";
  const TAG_FEHLT = "Bitte den Tag angeben, ab dem die Fassung gilt.";
  const TAG_ZU_FRUEH = "Eine neue Fassung gilt frühestens ab heute.";
  // Wie modell.py; der Dienst prueft es ohnehin, die Seite sagt es nur frueher und am Feld.
  const SCHLUESSEL_MUSTER = /^[a-z][a-z0-9_]{1,30}$/;

  let ich = null;             // { name, art, darf }
  let kunden = [];
  let preisliste = null;      // { fassung, kommende, verworfene, pakete }
  let positionen = [];        // Positionen der heute geltenden Fassung

  const darf = (handlung) => Boolean(ich) && ich.darf.includes(handlung);

  // --- Hilfen ---------------------------------------------------------------------------------
  // Der heutige deutsche Geschaeftstag als "JJJJ-MM-TT" (Uhr des Browsers), wie ein Datumsfeld ihn
  // haelt: frueher beginnt auf der Seite keine neue Fassung. Der Dienst prueft das nicht; die Datei
  // des Betreibers darf zurueckdatieren.
  const DEUTSCHER_TAG = new Intl.DateTimeFormat("de-DE", { timeZone: "Europe/Berlin", day: "2-digit",
    month: "2-digit", year: "numeric" });

  function heuteIso() {
    const teil = {};
    for (const { type, value } of DEUTSCHER_TAG.formatToParts(new Date())) teil[type] = value;
    return teil.year + "-" + teil.month + "-" + teil.day;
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

  // Waehrend eine Anfrage laeuft, laesst sich derselbe Knopf nicht noch einmal druecken.
  async function senden(knopf, tun) {
    knopf.disabled = true;
    try { await versuchen(tun); } finally { knopf.disabled = false; }
  }

  function centEingabe(cent) {
    return Math.floor(cent / 100) + "," + zweistellig(cent % 100);
  }

  // "1,5" -> 150, "1,15" -> 115, "100" -> 10000; mit `tausender` auch "1.234,56". Sonst null.
  function hundertstelLesen(text, tausender) {
    let t = String(text).replace(/[\s ]/g, "").replace(/€$/, "");
    if (tausender && /^\d{1,3}(\.\d{3})+(,\d*)?$/.test(t)) t = t.replace(/\./g, "");
    const teile = /^(\d{1,9})(?:,(\d{0,2}))?$/.exec(t);
    if (!teile) return null;
    const ganz = parseInt(teile[1], 10);
    const rest = teile[2] ? parseInt(teile[2].padEnd(2, "0"), 10) : 0;
    return ganz * 100 + rest;
  }

  function leer(satz) {
    return el("p", { className: "leer", textContent: satz });
  }

  function marke(art, text) {
    return el("span", { className: "marke " + art, textContent: text });
  }

  function tabelle(koepfe, zeilen) {
    const kopf = el("tr", {}, ...koepfe.map(([text, klasse]) => el("th", { textContent: text, className: klasse || "" })));
    return el("table", {}, el("thead", {}, kopf), el("tbody", {}, ...zeilen));
  }

  function knopf(text, klasse, beiKlick, beschriftung) {
    const k = el("button", { type: "button", className: klasse, textContent: text });
    if (beschriftung) k.ariaLabel = beschriftung;
    k.addEventListener("click", () => beiKlick(k));
    return k;
  }

  function textfeld(wert, beschriftung, klasse) {
    return el("input", { type: "text", value: wert, ariaLabel: beschriftung, className: klasse || "" });
  }

  // Jedes Feld traegt seinen Fehlertext gleich daneben.
  function mitFehler(eingabe) {
    eingabe.fehlerText = el("span", { className: "feldfehler", hidden: true });
    return eingabe.fehlerText;
  }

  function feld(beschriftung, eingabe) {
    return el("label", {}, beschriftung, eingabe, mitFehler(eingabe));
  }

  // Setzt oder loescht den Fehler am Feld; wahr, wenn das Feld stimmt.
  function feldFehler(eingabe, text) {
    eingabe.classList.toggle("falsch", Boolean(text));
    if (text) eingabe.setAttribute("aria-invalid", "true");
    else eingabe.removeAttribute("aria-invalid");
    eingabe.fehlerText.textContent = text || "";
    eingabe.fehlerText.hidden = !text;
    return !text;
  }

  function pflicht(eingabe) {
    return feldFehler(eingabe, eingabe.value.trim() ? "" : BITTE_AUSFUELLEN);
  }

  function zumErstenFehler(formular) {
    const falsch = formular.querySelector(".falsch");
    if (falsch) falsch.focus();
  }

  function formularSchliessen(platz) {
    $(platz).replaceChildren();
  }

  // --- Kunden ---------------------------------------------------------------------------------
  function kundenZeigen() {
    const pflegen = darf("kunde_pflegen");
    if (!kunden.length) {
      $("kunden").replaceChildren(leer("Noch keine Kunden."));
      return;
    }
    const zeilen = kunden.map((k) => el("tr", {},
      el("td", { className: "name", textContent: k.rechnungsname }),
      el("td", { className: "mehrzeilig", textContent: k.anschrift || "–" }),
      el("td", { textContent: k.mail || "–" }),
      el("td", { className: "klein", textContent: k.kontakt_ref || "–" }),
      el("td", { textContent: k.steuernummer || "–" }),
      pflegen ? el("td", {}, knopf("Ändern", "still klein", () => kundeFormular(k))) : null));
    const koepfe = [["Rechnungsname"], ["Anschrift"], ["Mail"], ["Kontakt"], ["Steuernummer"]];
    if (pflegen) koepfe.push([""]);
    $("kunden").replaceChildren(tabelle(koepfe, zeilen));
  }

  // `kunde` null: ein neuer Kunde. Beim Aendern geht die gelesene `version` mit; hat ein anderer den
  // Kunden inzwischen geaendert, sagt der Dienst es (409), und das Formular bleibt, wie es ist.
  function kundeFormular(kunde) {
    const neu = kunde === null;
    const name = textfeld(neu ? "" : kunde.rechnungsname, "Rechnungsname");
    const anschrift = el("textarea", { value: neu ? "" : kunde.anschrift, ariaLabel: "Anschrift", rows: 3 });
    const mail = textfeld(neu ? "" : kunde.mail, "Mail");
    const kontakt = neu ? textfeld("", "Kontakt") : null;
    // Beim Aendern geht sie immer mit, so wie sie im Feld steht: leer loescht sie.
    const steuernummer = textfeld(neu ? "" : kunde.steuernummer, "Steuernummer");
    steuernummer.maxLength = 50;
    const formular = el("div", { id: "kunde-formular", className: "formular" });
    const speichern = knopf(neu ? "Kunde anlegen" : "Speichern", "", (k) => {
      if (!pflicht(name)) {
        zumErstenFehler(formular);
        return;
      }
      senden(k, async () => {
        if (neu) {
          await ruf("POST", "/v1/kunden", { rechnungsname: name.value, anschrift: anschrift.value, mail: mail.value,
            kontakt_ref: kontakt.value, steuernummer: steuernummer.value });
        } else {
          await ruf("PUT", "/v1/kunden/" + encodeURIComponent(kunde.id), { version: kunde.version,
            rechnungsname: name.value, anschrift: anschrift.value, mail: mail.value,
            steuernummer: steuernummer.value });
        }
        formularSchliessen("kunde-formular-platz");
        await datenLaden();
        melden(neu ? "Kunde angelegt." : "Kunde gespeichert.", false);
      });
    });
    formular.append(
      el("h3", { textContent: neu ? "Neuer Kunde" : "Kunde „" + kunde.rechnungsname + "“ ändern" }),
      el("div", { className: "reihe" }, feld("Rechnungsname", name), feld("Mail", mail),
        kontakt ? feld("Kontakt", kontakt) : null, feld("Steuernummer", steuernummer)),
      el("div", { className: "reihe" }, feld("Anschrift", anschrift)),
      el("div", { className: "reihe" }, speichern,
        knopf("Abbrechen", "still", () => formularSchliessen("kunde-formular-platz"))));
    $("kunde-formular-platz").replaceChildren(formular);
    name.focus();
  }

  // --- Pakete ---------------------------------------------------------------------------------
  function listenpreise() {
    const preise = {};
    for (const p of positionen) preise[p.schluessel] = p;
    return preise;
  }

  function paketeZeigen() {
    const pakete = preisliste.pakete;
    if (!pakete.length) {
      $("pakete").replaceChildren(leer("Noch keine Pakete."));
      return;
    }
    const liste = listenpreise();
    const punkte = pakete.map((paket) => {
      const teile = paket.zeilen.map((z) => mengeText(z.menge_hundertstel) + " × "
        + (liste[z.schluessel] ? liste[z.schluessel].name : z.schluessel));
      const bekannt = paket.zeilen.every((z) => z.schluessel in liste);
      const summe = paket.zeilen.reduce((s, z) => s + (bekannt ? zeilenbetrag(z.menge_hundertstel,
        liste[z.schluessel].preis_cent) : 0), 0);
      return el("li", {},
        el("span", { className: "name", textContent: paket.name }),
        paket.ausgeblendet ? marke("ausgeblendet", "ausgeblendet") : null,
        el("span", { textContent: teile.join(", ") }),
        el("span", { className: "klein", textContent: bekannt ? "zum Listenpreis " + euro(summe)
          : "nicht alle Leistungen stehen in der geltenden Preisliste" }),
        darf("preisliste_aendern") && !paket.ausgeblendet
          ? el("span", { className: "rechts" }, knopf("Ausblenden", "warn klein", (k) => ausblenden(paket, k)))
          : null);
    });
    $("pakete").replaceChildren(el("ul", { className: "liste" }, ...punkte));
  }

  function ausblenden(paket, k) {
    if (!window.confirm("Paket „" + paket.name + "“ ausblenden? Es steht dann für neue Angebote nicht mehr zur "
      + "Wahl und lässt sich nicht wieder einblenden.")) return;
    senden(k, async () => {
      await ruf("POST", "/v1/pakete/" + encodeURIComponent(paket.id) + "/ausblenden", {});
      await datenLaden();
      melden("Paket ausgeblendet.", false);
    });
  }

  // Ein neues Paket aus Positionen der heute geltenden Preisliste, je mit einer Menge.
  function paketFormular() {
    const name = textfeld("", "Name des Pakets");
    const koerper = el("tbody");
    const summe = el("p", { className: "klein" });
    const formular = el("div", { id: "paket-formular", className: "formular" });
    let zeilen = [];
    const liste = listenpreise();

    function zeileDazu() {
      zeilen.push({ schluessel: positionen[0].schluessel, menge: "1" });
    }

    function rechnen() {
      let gesamt = 0;
      for (const z of zeilen) {
        const menge = hundertstelLesen(z.menge, false);
        if (menge === null || menge <= 0) {
          summe.textContent = "Summe zum Listenpreis –";
          return;
        }
        gesamt += zeilenbetrag(menge, liste[z.schluessel].preis_cent);
      }
      summe.textContent = "Summe zum Listenpreis " + euro(gesamt);
    }

    function zeigen() {
      koerper.replaceChildren(...zeilen.map((z, i) => {
        const nr = i + 1;
        const wahl = el("select", { className: "leistung", ariaLabel: "Leistung in Zeile " + nr },
          ...positionen.map((p) => el("option", { value: p.schluessel, textContent: p.name })));
        wahl.value = z.schluessel;
        const einheit = el("span", { className: "klein", textContent: EINHEIT[liste[z.schluessel].einheit] || "" });
        wahl.addEventListener("change", () => {
          z.schluessel = wahl.value;
          einheit.textContent = EINHEIT[liste[z.schluessel].einheit] || "";
          rechnen();
        });
        const menge = el("input", { type: "text", className: "menge", value: z.menge, inputMode: "decimal",
          ariaLabel: "Menge in Zeile " + nr });
        menge.addEventListener("input", () => {
          z.menge = menge.value;
          feldFehler(menge, "");
          rechnen();
        });
        z.mengeFeld = menge;
        const weg = knopf("Entfernen", "still klein", () => {
          zeilen = zeilen.filter((andere) => andere !== z);
          zeigen();
        }, "Zeile " + nr + " entfernen");
        return el("tr", {}, el("td", {}, wahl),
          el("td", { className: "einheit" }, menge, " ", einheit, mitFehler(menge)), el("td", {}, weg));
      }));
      rechnen();
    }

    const anlegen = knopf("Paket anlegen", "", (k) => {
      let gut = pflicht(name);
      const daten = zeilen.map((z) => {
        const menge = hundertstelLesen(z.menge, false);
        if (!feldFehler(z.mengeFeld, menge === null || menge <= 0 ? MENGE_FALSCH : "")) gut = false;
        return { schluessel: z.schluessel, menge_hundertstel: menge };
      });
      if (!gut) {
        zumErstenFehler(formular);
        return;
      }
      if (!daten.length) {
        melden("Ein Paket braucht mindestens eine Zeile.", true);
        return;
      }
      senden(k, async () => {
        await ruf("POST", "/v1/pakete", { name: name.value, zeilen: daten });
        formularSchliessen("paket-formular-platz");
        await datenLaden();
        melden("Paket angelegt.", false);
      });
    });

    zeileDazu();
    formular.append(
      el("h3", { textContent: "Neues Paket" }),
      el("div", { className: "reihe" }, feld("Name des Pakets", name)),
      el("table", {}, el("thead", {}, el("tr", {}, el("th", { textContent: "Leistung" }),
        el("th", { textContent: "Menge" }), el("th"))), koerper),
      summe,
      el("div", { className: "reihe" },
        knopf("Zeile hinzufügen", "still", () => { zeileDazu(); zeigen(); }),
        anlegen,
        knopf("Abbrechen", "still", () => formularSchliessen("paket-formular-platz"))));
    zeigen();
    $("paket-formular-platz").replaceChildren(formular);
    name.focus();
  }

  // --- Preisliste -----------------------------------------------------------------------------
  function fassungTabelle(f) {
    const zeilen = f.positionen.map((p) => el("tr", {},
      el("td", { className: "klein", textContent: p.schluessel }),
      el("td", {}, el("div", { className: "name", textContent: p.name }),
        p.text ? el("div", { className: "text", textContent: p.text }) : null),
      el("td", { className: "klein einheit", textContent: JE[p.einheit] || p.einheit }),
      el("td", { className: "zahl", textContent: euro(p.preis_cent) })));
    return tabelle([["Schlüssel"], ["Leistung"], ["Einheit"], ["Preis", "zahl"]], zeilen);
  }

  function preislisteZeigen() {
    const aendern = darf("preisliste_aendern");
    const f = preisliste.fassung;
    $("fassung-geltend").replaceChildren(...(f
      ? [el("p", { className: "klein", textContent: "Gilt seit " + datum(f.gueltig_ab) + "." }), fassungTabelle(f)]
      : [leer("Heute gilt keine Preisliste.")]));

    $("fassung-kommende").replaceChildren(...(preisliste.kommende.length
      ? preisliste.kommende.map((k) => el("div", { className: "fassung" },
        el("div", { className: "titelreihe" }, el("strong", { textContent: "Ab " + datum(k.gueltig_ab) }),
          aendern ? knopf("Ersetzen", "still klein", () => fassungFormular(k, k)) : null),
        fassungTabelle(k)))
      : [leer("Keine kommende Fassung.")]));

    $("fassung-verworfene").replaceChildren(...(preisliste.verworfene.length
      ? preisliste.verworfene.map((v) => el("details", { className: "fassung" },
        el("summary", { textContent: "Sollte ab " + datum(v.gueltig_ab) + " gelten, verworfen am "
          + zeitpunkt(v.verworfen_am) }),
        fassungTabelle(v)))
      : [leer("Keine verworfene Fassung.")]));
  }

  // Eine neue Fassung, vorgefuellt mit `vorlage` (sonst eine leere Zeile). Mit `ersetzt` loest sie
  // diese kommende Fassung ab; vor dem Senden fragt die Seite nach.
  function fassungFormular(vorlage, ersetzt) {
    const ab = el("input", { type: "date", ariaLabel: "Gültig ab", min: heuteIso(),
      value: ersetzt ? ersetzt.gueltig_ab : "" });
    const koerper = el("tbody");
    const formular = el("div", { id: "fassung-formular", className: "formular" });
    const leereZeile = () => ({ schluessel: "", name: "", einheit: "stunde", preis: "", text: "" });
    let zeilen = (vorlage ? vorlage.positionen : []).map((p) => ({ schluessel: p.schluessel, name: p.name,
      einheit: p.einheit, preis: centEingabe(p.preis_cent), text: p.text }));
    if (!zeilen.length) zeilen.push(leereZeile());

    function eingabe(z, feldname, beschriftung, klasse) {
      const e = textfeld(z[feldname], beschriftung, klasse);
      e.addEventListener("input", () => {
        z[feldname] = e.value;
        if (e.fehlerText) feldFehler(e, "");      // der Text hat keinen Fehler am Feld
      });
      return e;
    }

    function zeigen() {
      koerper.replaceChildren(...zeilen.map((z, i) => {
        const nr = " in Zeile " + (i + 1);
        z.schluesselFeld = eingabe(z, "schluessel", "Schlüssel" + nr, "schluessel");
        z.nameFeld = eingabe(z, "name", "Name" + nr, "");
        z.preisFeld = eingabe(z, "preis", "Preis" + nr, "preis");
        z.preisFeld.inputMode = "decimal";
        const text = eingabe(z, "text", "Text" + nr, "grund");
        const einheit = el("select", { className: "einheit", ariaLabel: "Einheit" + nr },
          ...Object.keys(JE).map((wert) => el("option", { value: wert, textContent: JE[wert] })));
        einheit.value = z.einheit;
        einheit.addEventListener("change", () => { z.einheit = einheit.value; });
        const weg = knopf("Entfernen", "still klein", () => {
          zeilen = zeilen.filter((andere) => andere !== z);
          zeigen();
        }, "Zeile " + (i + 1) + " entfernen");
        return el("tr", {},
          el("td", {}, z.schluesselFeld, mitFehler(z.schluesselFeld)),
          el("td", {}, z.nameFeld, mitFehler(z.nameFeld)),
          el("td", {}, einheit),
          el("td", { className: "einheit" }, z.preisFeld, " €", mitFehler(z.preisFeld)),
          el("td", {}, text),
          el("td", {}, weg));
      }));
    }

    const anlegen = knopf(ersetzt ? "Fassung ersetzen" : "Fassung anlegen", "", (k) => {
      // Zwei Tage als "JJJJ-MM-TT" vergleichen sich als Text richtig.
      let gut = feldFehler(ab, !ab.value ? TAG_FEHLT : ab.value < ab.min ? TAG_ZU_FRUEH : "");
      const gesehen = new Set();
      const daten = zeilen.map((z) => {
        const schluessel = z.schluessel.trim();
        const falsch = !SCHLUESSEL_MUSTER.test(schluessel) ? SCHLUESSEL_FALSCH
          : gesehen.has(schluessel) ? SCHLUESSEL_DOPPELT : "";
        gesehen.add(schluessel);
        if (!feldFehler(z.schluesselFeld, falsch)) gut = false;
        if (!pflicht(z.nameFeld)) gut = false;
        const cent = hundertstelLesen(z.preis, true);
        if (!feldFehler(z.preisFeld, cent === null ? EURO_FALSCH : "")) gut = false;
        return { schluessel: schluessel, name: z.name, einheit: z.einheit, preis_cent: cent, text: z.text };
      });
      if (!gut) {
        zumErstenFehler(formular);
        return;
      }
      if (!daten.length) {
        melden("Eine Fassung braucht mindestens eine Zeile.", true);
        return;
      }
      if (ersetzt && !window.confirm("Die kommende Fassung ab " + datum(ersetzt.gueltig_ab)
        + " wird verworfen und durch diese ersetzt. Fortfahren?")) return;
      const rumpf = { gueltig_ab: ab.value, positionen: daten };
      if (ersetzt) rumpf.ersetzt = ersetzt.id;
      senden(k, async () => {
        await ruf("POST", "/v1/preisliste/fassungen", rumpf);
        formularSchliessen("fassung-formular-platz");
        await datenLaden();
        melden(ersetzt ? "Fassung ersetzt." : "Fassung angelegt.", false);
      });
    });

    zeigen();
    formular.append(
      el("h3", { textContent: ersetzt ? "Kommende Fassung ab " + datum(ersetzt.gueltig_ab) + " ersetzen"
        : "Neue Fassung" }),
      el("div", { className: "reihe" }, feld("Gültig ab", ab)),
      el("table", {}, el("thead", {}, el("tr", {}, ...["Schlüssel", "Name", "Einheit", "Preis", "Text", ""].map(
        (text) => el("th", { textContent: text })))), koerper),
      el("div", { className: "reihe" },
        knopf("Zeile hinzufügen", "still", () => { zeilen.push(leereZeile()); zeigen(); }),
        anlegen,
        knopf("Abbrechen", "still", () => formularSchliessen("fassung-formular-platz"))));
    $("fassung-formular-platz").replaceChildren(formular);
    ab.focus();
  }

  // --- Laden ----------------------------------------------------------------------------------
  async function datenLaden() {
    [kunden, preisliste] = await Promise.all([ruf("GET", "/v1/kunden"), ruf("GET", "/v1/preisliste")]);
    positionen = preisliste.fassung ? preisliste.fassung.positionen : [];
    kundenZeigen();
    paketeZeigen();
    preislisteZeigen();
    knoepfeZeigen();
  }

  // Die Knoepfe zum Anlegen nur fuer wen es darf; ein neues Paket nur mit einer geltenden Preisliste.
  function knoepfeZeigen() {
    $("kunde-neu-platz").replaceChildren(darf("kunde_pflegen")
      ? knopf("Neuer Kunde", "", () => kundeFormular(null)) : "");
    $("paket-neu-platz").replaceChildren(!darf("preisliste_aendern") ? ""
      : positionen.length ? knopf("Neues Paket", "", paketFormular)
        : el("span", { className: "klein", textContent: "Ein neues Paket braucht eine geltende Preisliste." }));
    $("fassung-neu-platz").replaceChildren(darf("preisliste_aendern")
      ? knopf("Neue Fassung", "", () => fassungFormular(preisliste.fassung, null)) : "");
  }

  async function laden() {
    sichtZeigen();
    try {
      ich = await ruf("GET", "/v1/ich");
      $("wer").textContent = "Du arbeitest als " + ich.name + " (" + (ART[ich.art] || ich.art) + ").";
      $("nur-lesen").hidden = darf("kunde_pflegen") || darf("preisliste_aendern");
      await datenLaden();
      $("inhalt").hidden = false;
    } catch (fehler) {
      $("wer").textContent = "";
      melden(fehler.message, true);
    }
  }

  laden();
})();

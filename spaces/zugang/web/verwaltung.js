"use strict";
// Verwaltungsseite des Zugangsdienstes. Zwei Eintritte:
// - im Browser: die Anmeldung liegt nur in einer Variable dieser Seite, neu laden heisst neu anmelden;
// - ueber die App: die App haengt ihre Anmeldung selbst an jede Anfrage dieser Seite, die Seite sieht
//   sie nie. Dann gibt es weder Formular noch Abmelden (das wuerde die ganze App abmelden).
//   Die App oeffnet die Seite mit dem Zeichen ?app=1 (kein Geheimnis): dann zeigt die Seite nie ihr
//   Formular, auch nicht, wenn die Anmeldung der App abgelaufen ist.
// Aufbau: links die Organisationen, rechts die gewaehlte mit Kopf (Name, Bereiche, Einstellungen) und
// den Unterreitern Mitglieder, Schluessel, Teams und Firmendaten.
// Alle Inhalte kommen ueber textContent in die Seite.
(function () {
  const $ = (id) => document.getElementById(id);
  const appZeichen = new URLSearchParams(location.search).get("app") === "1";
  // Mit ?app=1&org=<kurzname> waehlt die App ihre aktive Organisation vor. Gilt nur, wenn es sie in
  // der linken Liste gibt; ein unbekannter oder ungueltiger Wert bleibt ohne Wirkung.
  const vorwahl = (function () {
    const wert = appZeichen ? new URLSearchParams(location.search).get("org") : null;
    return wert && /^[a-z][a-z0-9-]{1,62}$/.test(wert) ? wert : null;
  })();
  const NICHT_ERREICHBAR = "Der Zugangsdienst ist gerade nicht erreichbar. Den Reiter später erneut öffnen.";
  let anmeldung = null;          // { access_token, refresh_token, expires_at }
  let ueberApp = appZeichen;     // true mit dem Zeichen der App, oder wenn der Dienst ohne eigene Anmeldung antwortet
  let betreiber = false;
  let org = null;                // Kurzname der gewaehlten Organisation
  let orgs = [];                 // die Organisationen der linken Liste
  let orgDaten = null;           // die gewaehlte Organisation, wie der Dienst sie mit den Mitgliedern liefert
  let orgBereiche = [];
  let mitgliederDaten = [];      // die Mitglieder der gewaehlten Organisation, fuer die Zeilen der Teams
  let neuAnsicht = false;        // rechts steht "Neue Organisation" statt der gewaehlten
  let kopfChips = null, neuChips = null;
  let bekannt = {};              // Kurzname -> { anzahl, gesperrt }, sobald die Organisation einmal geladen war
  // Die Verwaltung kommt nur ueber die Rolle (Betreiber, Admin), nie als Bereich: die Seite bietet sie
  // nirgends zum Ankreuzen oder Eintragen an.
  const ROLLEN_BEREICH = "verwaltung";
  const ohneRolle = (liste) => liste.filter((b) => b !== ROLLEN_BEREICH);

  // Name und Symbol je Bereich, wie in der Reiterleiste der App (voice electron-app: die eingebauten
  // Reiter in renderer/index.html, die externen in external-spaces.js). Reihenfolge wie dort.
  // Eine Kennung ohne Eintrag erscheint als Kennung.
  const BEREICHE = Object.freeze({
    ideas: { name: "Ideas Space", symbol: "\u{1F4AD}" },
    projects: { name: "Project Space", symbol: "\u{1F9EC}" },
    desktop: { name: "Desktop Space", symbol: "\u{1F5A5}\u{FE0F}" },
    swedesign: { name: "SWE Design", symbol: "\u{1F3ED}" },
    roarboot: { name: "Rowboat", symbol: "\u{1F6A3}" },
    clawport: { name: "Dashboard", symbol: "\u{1F4CA}" },
    video: { name: "Video Studio", symbol: "\u{1F3AC}" },
    agentfarm: { name: "Agent Farm", symbol: "\u{1F3E1}" },
    thebrain: { name: "The Brain", symbol: "\u{1F9E0}" },
    flowzen: { name: "Blue Rose", symbol: "\u{1F339}" },
    mirofish: { name: "MiroFish", symbol: "\u{1F41F}" },
    sales: { name: "Sales", symbol: "\u{1F91D}" },
    marketing: { name: "Marketing", symbol: "\u{1F4E3}" },
    learning: { name: "Lernen", symbol: "\u{1F393}" },
    events: { name: "Events", symbol: "\u{1F3AA}" },
    orders: { name: "Aufträge", symbol: "\u{1F4CB}" },
    abrechnung: { name: "Abrechnung", symbol: "\u{1F9FE}" },
    portfolio: { name: "Portfolio", symbol: "\u{1F4BC}" },
  });
  const bereichName = (kennung) => (BEREICHE[kennung] ? BEREICHE[kennung].name : kennung);

  // Das Formular steht verborgen in der Seite, damit es in der App nicht einmal aufblitzt; im Browser
  // wird es hier sofort sichtbar. In der App gibt es auch kein Abmelden und nie "Nicht angemeldet.".
  $("anmelden").hidden = appZeichen;
  if (appZeichen) {
    $("abmelden").hidden = true;
    $("wer").textContent = "Über die App.";
  }

  function el(tag, eigenschaften, ...kinder) {
    const knoten = document.createElement(tag);
    Object.assign(knoten, eigenschaften || {});
    for (const kind of kinder) knoten.append(kind);
    return knoten;
  }

  // Eine ruhige Leiste unten rechts. Erfolg verschwindet von selbst, ein Fehler bleibt bis zum Klick.
  let meldungUhr = null;
  function melden(text, fehler) {
    clearTimeout(meldungUhr);
    $("meldung").textContent = text;
    $("meldung").classList.toggle("fehler", Boolean(fehler));
    $("meldung").hidden = !text;
    if (text && !fehler) meldungUhr = setTimeout(() => { $("meldung").hidden = true; }, 5000);
  }
  $("meldung").addEventListener("click", () => { $("meldung").hidden = true; });

  // Scheitert der Eintritt ueber die App, bleibt #innen verborgen und es gibt kein Formular. Damit
  // nach dem Wegklicken der Meldung keine leere Seite bleibt, steht der Grund auf einer Karte.
  function stoerungZeigen(text) {
    $("stoerung-text").textContent = text;
    $("stoerung").hidden = false;
  }

  function einmalZeigen(titel, wert, hinweis) {
    const zu = el("button", { type: "button", className: "still klein-knopf", textContent: "Schließen" });
    zu.addEventListener("click", () => { $("einmal").hidden = true; });
    $("einmal").replaceChildren(el("div", { className: "einmal-kopf" }, el("strong", { textContent: titel }), zu),
      el("code", { textContent: wert }), el("span", { className: "klein", textContent: hinweis }));
    $("einmal").hidden = false;
  }

  // Fehler mit dem HTTP-Status (0: keine Antwort).
  function rufFehler(text, status) {
    const fehler = new Error(text);
    fehler.status = status;
    return fehler;
  }

  async function ruf(methode, pfad, koerper) {
    // Die Anmeldung, mit der diese Anfrage geht. Eine 401 betrifft nur sie, nicht eine inzwischen
    // neue Anmeldung ueber das Formular.
    const gesendet = anmeldung;
    const kopf = {};
    if (gesendet) kopf["Authorization"] = "Bearer " + gesendet.access_token;
    if (koerper !== undefined) kopf["Content-Type"] = "application/json";
    let antwort;
    try {
      antwort = await fetch(pfad, { method: methode, headers: kopf,
        body: koerper === undefined ? undefined : JSON.stringify(koerper) });
    } catch (fehler) {
      throw rufFehler("Der Dienst ist nicht erreichbar.", 0);
    }
    if (antwort.status === 204) return null;
    let daten = null;
    try { daten = await antwort.json(); } catch (fehler) { daten = null; }
    if (!antwort.ok) {
      if (antwort.status === 401 && ueberApp) {
        // Die App erneuert ihre Anmeldung selbst; die Seite meldet nur und bleibt stehen.
        const ablauf = "Die Anmeldung der App ist abgelaufen. Die App fragt gleich neu.";
        melden(ablauf, true);
        throw rufFehler(ablauf, 401);
      }
      if (antwort.status === 401 && gesendet && gesendet === anmeldung) abgemeldet("Die Anmeldung ist abgelaufen. Bitte neu anmelden.");
      const text = daten && typeof daten.detail === "string" ? daten.detail : "Das hat nicht geklappt (" + antwort.status + ").";
      throw rufFehler(text, antwort.status);
    }
    return daten;
  }

  async function versuchen(tun) {
    melden("", false);
    try { await tun(); } catch (fehler) { melden(fehler.message, true); }
  }

  function abgemeldet(text) {
    anmeldung = null; org = null; betreiber = false; orgs = []; orgDaten = null; neuAnsicht = false;
    bekannt = {}; kopfVon = null; kopfStand = null; orgBereiche = []; mitgliederDaten = [];
    offen.clear();
    formulareZu();
    $("innen").hidden = true;
    $("anmelden").hidden = false;
    $("einmal").hidden = true;
    $("wer").textContent = "Nicht angemeldet.";
    if (text) melden(text, true);
  }

  function knopf(text, klasse, tun) {
    const k = el("button", { type: "button", className: klasse, textContent: text });
    k.addEventListener("click", () => versuchen(tun));
    return k;
  }

  // --- Bereiche als Chips -------------------------------------------------------------------------
  // Baut Chips mit Symbol und Name. `kennungen`: was angeboten wird, `gewaehlt`: was an ist. Kennungen
  // aus `gewaehlt`, die nicht angeboten sind, kommen dazu (eine unbekannte Kennung bleibt erhalten).
  // Mit `aendern` sind es Knoepfe zum An- und Abwaehlen, sonst nur Anzeige der gewaehlten.
  // `beiAenderung` wird nach jedem Klick gerufen. `wert()` liefert die gewaehlten Kennungen.
  // Mit `fremd` (ein Text) tragen gewaehlte Kennungen, die nicht angeboten sind, diesen Text als Marke
  // und sind nur Anzeige: so sieht man einen Bereich, den die Organisation nicht mehr hat, und er
  // bleibt im Wert.
  function bereichChips(kennungen, gewaehlt, { aendern, beiAenderung, fremd } = {}) {
    const an = new Set(ohneRolle(gewaehlt || []));
    const angeboten = new Set(ohneRolle(kennungen));
    const alle = [...new Set([...angeboten, ...an])];
    const reihe = el("div", { className: "chips" });
    for (const kennung of alle) {
      if (!aendern && !an.has(kennung)) continue;
      const info = BEREICHE[kennung];
      const inhalt = [el("span", { className: "chip-symbol", textContent: info ? info.symbol : "\u{2022}" }),
        el("span", { textContent: info ? info.name : kennung })];
      const ausserhalb = Boolean(fremd) && !angeboten.has(kennung);
      if (ausserhalb) inhalt.push(el("span", { className: "chip-marke", textContent: fremd }));
      const schaltbar = aendern && !ausserhalb;
      const chip = el(schaltbar ? "button" : "span", { className: ausserhalb ? "chip fremd" : "chip",
        title: ausserhalb ? kennung + ": " + fremd : kennung }, ...inhalt);
      chip.classList.toggle("an", an.has(kennung));
      if (schaltbar) {
        chip.type = "button";
        chip.setAttribute("aria-pressed", String(an.has(kennung)));
        chip.addEventListener("click", () => {
          if (an.has(kennung)) an.delete(kennung); else an.add(kennung);
          chip.classList.toggle("an", an.has(kennung));
          chip.setAttribute("aria-pressed", String(an.has(kennung)));
          if (beiAenderung) beiAenderung();
        });
      }
      reihe.append(chip);
    }
    if (!reihe.childElementCount) reihe.append(el("span", { className: "klein", textContent: "keine" }));
    return { knoten: reihe, wert: () => alle.filter((k) => an.has(k)) };
  }

  const gleich = (a, b) => a.length === b.length && [...a].sort().join(",") === [...b].sort().join(",");

  // --- Linke Liste und Ansicht rechts ------------------------------------------------------------
  function listeZeigen() {
    $("org-liste").replaceChildren(...orgs.map((o) => {
      const info = bekannt[o.slug] || {};
      const gesperrt = o.gesperrt !== undefined ? o.gesperrt : info.gesperrt;
      const eintrag = el("button", { type: "button", className: "org-eintrag", title: o.slug },
        el("span", { className: "org-eintrag-name", textContent: o.name }));
      if (gesperrt) eintrag.append(el("span", { className: "pille warn", textContent: "gesperrt" }));
      if (info.anzahl !== undefined) eintrag.append(el("span", { className: "zahl", textContent: String(info.anzahl) }));
      const gewaehlt = !neuAnsicht && o.slug === org;
      eintrag.classList.toggle("gewaehlt", gewaehlt);
      if (gewaehlt) eintrag.setAttribute("aria-current", "true");
      eintrag.addEventListener("click", () => versuchen(async () => {
        if (o.slug !== org) { offen.clear(); formulareZu(); }
        org = o.slug;
        neuAnsicht = false;
        ansichtZeigen();
        await laden();
      }));
      return eintrag;
    }));
    if (!orgs.length) $("org-liste").append(el("p", { className: "klein", textContent: "Noch keine." }));
  }

  function ansichtZeigen() {
    if (firmaVon !== org) firmendatenLeeren();   // jeder Wechsel kommt hier vorbei, auch der ohne Klick
    $("org-neu-teil").hidden = !neuAnsicht;
    $("org-teil").hidden = neuAnsicht || !org || !orgDaten || orgDaten.slug !== org;
    $("org-neu-zeigen").classList.toggle("gewaehlt", neuAnsicht);
    const leer = !neuAnsicht && !org;
    $("leer").hidden = !leer;
    $("leer").textContent = betreiber ? "Noch keine Organisation. Links mit „+ Neue Organisation“ anlegen."
      : "Du bist in keiner Organisation Admin.";
    listeZeigen();
  }

  function unterreiter(welcher) {
    for (const name of ["mitglieder", "schluessel", "teams", "firmendaten"]) {
      const aktiv = name === welcher;
      $("reiter-" + name).classList.toggle("aktiv", aktiv);
      $("reiter-" + name).setAttribute("aria-selected", String(aktiv));
      $("teil-" + name).hidden = !aktiv;
    }
  }
  $("reiter-mitglieder").addEventListener("click", () => unterreiter("mitglieder"));
  $("reiter-schluessel").addEventListener("click", () => unterreiter("schluessel"));
  $("reiter-teams").addEventListener("click", () => unterreiter("teams"));
  $("reiter-firmendaten").addEventListener("click", () => unterreiter("firmendaten"));

  // --- Kopf der gewaehlten Organisation -----------------------------------------------------------
  let kopfVon = null;            // fuer welche Organisation der Kopf zuletzt stand
  let kopfStand = null;          // Organisation, gespeicherte Bereiche und Rolle, aus denen die Kopf-Chips sind
  // Die Chips werden nur neu gebaut, wenn sich Organisation, ihre gespeicherten Bereiche oder die Rolle
  // geaendert haben (oder mit `erzwingen`, beim Verwerfen). Sonst bleibt eine noch nicht gespeicherte
  // Wahl stehen, auch wenn das Speichern einer Zeile oder ein Einladen nachlaedt.
  function kopfZeigen(erzwingen) {
    const o = orgDaten;
    if (kopfVon !== o.slug) $("einstellungen").hidden = true;   // offene Einstellungen gehoeren zur vorigen
    kopfVon = o.slug;
    $("org-titel").textContent = o.name;
    const teile = [o.slug, o.gesperrt ? "gesperrt" : "aktiv"];
    if (o.meldung) teile.push("Meldung: " + o.meldung);
    $("org-unterzeile").textContent = teile.join(" · ");
    $("org-unterzeile").classList.toggle("warn-text", Boolean(o.gesperrt));
    $("einstellungen-zeigen").hidden = !betreiber;
    if (!betreiber) $("einstellungen").hidden = true;
    if ($("einstellungen").hidden) {           // ein offenes Formular behaelt, was gerade eingetippt wird
      $("einst-gesperrt").checked = Boolean(o.gesperrt);
      $("einst-meldung").value = o.meldung || "";
    }
    const vorher = orgBereiche;
    const stand = o.slug + "|" + [...vorher].sort().join(",") + "|" + betreiber;
    if (erzwingen || stand !== kopfStand) {
      kopfStand = stand;
      kopfChips = bereichChips(Object.keys(BEREICHE), vorher, { aendern: betreiber,
        beiAenderung: () => { $("bereiche-knoepfe").hidden = gleich(kopfChips.wert(), vorher); } });
      $("org-bereiche").replaceChildren(kopfChips.knoten);
      $("bereiche-knoepfe").hidden = true;
    }
  }

  $("bereiche-verwerfen").addEventListener("click", () => kopfZeigen(true));
  $("bereiche-speichern").addEventListener("click", () => versuchen(async () => {
    await ruf("PUT", "/v1/betrieb/organisationen/" + org, { bereiche: ohneRolle(kopfChips.wert()) });
    await organisationenLaden();
    await laden();
    melden("Bereiche gespeichert.", false);
  }));

  $("einstellungen-zeigen").addEventListener("click", () => { $("einstellungen").hidden = !$("einstellungen").hidden; });
  $("einstellungen-abbrechen").addEventListener("click", () => {
    $("einstellungen").hidden = true;
    $("einst-gesperrt").checked = Boolean(orgDaten && orgDaten.gesperrt);
    $("einst-meldung").value = (orgDaten && orgDaten.meldung) || "";
  });
  $("einstellungen").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      await ruf("PUT", "/v1/betrieb/organisationen/" + org,
        { gesperrt: $("einst-gesperrt").checked, meldung: $("einst-meldung").value });
      $("einstellungen").hidden = true;
      await organisationenLaden();
      await laden();
      melden("Einstellungen gespeichert.", false);
    });
  });

  // --- Anmelden und Organisationen laden ----------------------------------------------------------
  // Fuellt die linke Liste: fuer den Betreiber alle Organisationen, sonst die eigenen mit admin.
  // Die gewaehlte Organisation bleibt gewaehlt, solange es sie gibt. Gibt zurueck, ob sie wechselte.
  async function organisationenLaden(meine) {
    if (betreiber) {
      orgs = (await ruf("GET", "/v1/betrieb/organisationen")).organizations;
    } else {
      orgs = (meine || await ruf("GET", "/v1/organisationen")).organizations.filter((o) => o.admin);
    }
    const vorher = org;
    org = orgs.some((o) => o.slug === vorher) ? vorher : (orgs.length > 0 ? orgs[0].slug : null);
    ansichtZeigen();
    return org !== vorher;
  }

  // Gemeinsamer Teil beider Eintritte, ab der Antwort von /v1/organisationen.
  // Wer angemeldet ist, steht vor dem Laden fest: scheitert das Laden, stimmt die Statuszeile trotzdem.
  async function betreten(meine, wer) {
    betreiber = meine.betreiber;
    $("wer").textContent = wer + (betreiber ? " (Betreiber)" : "");
    $("anmelden").hidden = true;
    $("org-neu-zeigen").hidden = !betreiber;
    $("innen").hidden = false;
    if (vorwahl) org = vorwahl;         // organisationenLaden behaelt sie nur, wenn sie in der Liste steht
    await organisationenLaden(meine);   // ohne Organisation sagt es die leere Ansicht rechts
    if (org) await laden();
  }

  $("anmelden").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const mail = $("mail").value;
      anmeldung = await ruf("POST", "/v1/anmelden", { mail: mail, passwort: $("passwort").value });
      $("passwort").value = "";
      await betreten(await ruf("GET", "/v1/organisationen"), "Angemeldet als " + mail);
    });
  });

  $("abmelden").addEventListener("click", () => versuchen(async () => {
    try { await ruf("POST", "/v1/abmelden"); } finally { abgemeldet(""); }
  }));

  // --- Bausteine fuer Zeilen ----------------------------------------------------------------------
  function haken(an, titel) {
    const eingabe = el("input", { type: "checkbox", checked: Boolean(an) });
    return { eingabe: eingabe, knoten: titel ? el("label", { className: "haken" }, eingabe, titel) : eingabe };
  }

  function pille(text, art, titel) {
    return el("span", { className: art ? "pille " + art : "pille", textContent: text, title: titel || "" });
  }

  const FREMD = "nicht mehr in der Organisation";

  // Der Schalter "Eigene Auswahl". Aus heisst: es gilt, was darueber steht (null). An zeigt die Bereiche
  // der Organisation als Chips. Ein Bereich der eigenen Auswahl, den die Organisation nicht mehr hat,
  // steht markiert dabei. Der Dienst nimmt ihn nicht neu an (422), darum gilt: solange die Auswahl
  // unveraendert ist, schickt die Zeile ihre Bereiche gar nicht mit (`geaendert()` ist false) und der
  // gespeicherte Stand bleibt, wie er ist. Erst eine geaenderte Auswahl ersetzt ihn; das sagt ein Hinweis.
  function auswahlTeil(eigene, sonstText) {
    const imOrg = (liste) => ohneRolle(liste).filter((k) => orgBereiche.includes(k));
    const fremde = eigene === null ? [] : eigene.filter((k) => !orgBereiche.includes(k));
    const start = eigene === null ? null : imOrg(eigene);
    const schalter = el("input", { type: "checkbox", className: "schalter", checked: eigene !== null });
    schalter.setAttribute("role", "switch");
    const chips = bereichChips(orgBereiche, eigene === null ? orgBereiche : eigene,
      { aendern: true, fremd: FREMD, beiAenderung: () => stand() });
    const sonst = el("p", { className: "klein", textContent: sonstText });
    const hinweis = el("p", { className: "klein warn-text",
      textContent: "Mit der geänderten Auswahl fällt weg, was die Organisation nicht mehr hat: " + fremde.map(bereichName).join(", ") + "." });
    const geaendert = () => (start === null ? schalter.checked : !schalter.checked || !gleich(imOrg(chips.wert()), start));
    const stand = () => {
      chips.knoten.hidden = !schalter.checked;
      sonst.hidden = schalter.checked;
      chips.knoten.classList.toggle("faellt-weg", geaendert());
      hinweis.hidden = !(fremde.length > 0 && geaendert());
    };
    schalter.addEventListener("change", stand);
    stand();
    return {
      knoten: el("div", { className: "auswahl" }, el("label", { className: "haken" }, schalter, "Eigene Auswahl"),
        sonst, chips.knoten, hinweis),
      geaendert: geaendert,
      wert: () => (schalter.checked ? imOrg(chips.wert()) : null),
    };
  }

  // Eine Zeile, die beim Anklicken aufklappt. Genau eine tr: der Kopf (ein Knopf) und die Einzelheiten
  // stehen in derselben Zelle. Was offen war, bleibt beim Nachladen offen.
  const offen = new Set();       // "m:<konto>", "s:<id>" und "t:<kurzname>" der aufgeklappten Zeilen
  function klappZeile(schluessel, kopfTeile, mehrTeile) {
    const kopf = el("button", { type: "button", className: "zeile-kopf" }, ...kopfTeile);
    const pfeil = el("span", { className: "pfeil", textContent: "\u{203A}" });
    pfeil.setAttribute("aria-hidden", "true");
    kopf.append(pfeil);
    const mehr = el("div", { className: "zeile-mehr" }, ...mehrTeile);
    const zeile = el("tr", { className: "klapp" }, el("td", null, kopf, mehr));
    const stellen = (auf) => {
      kopf.setAttribute("aria-expanded", String(auf));
      mehr.hidden = !auf;
      zeile.classList.toggle("offen", auf);
      if (auf) offen.add(schluessel); else offen.delete(schluessel);
    };
    kopf.addEventListener("click", () => stellen(kopf.getAttribute("aria-expanded") !== "true"));
    stellen(offen.has(schluessel));
    return zeile;
  }

  const wirksamTitel = (liste) => "Wirksam: " + (ohneRolle(liste).map(bereichName).join(", ") || "nichts");
  const eigeneVon = (bereiche) => (bereiche === null || bereiche === undefined ? null : ohneRolle(bereiche));

  function auswahlPille(eigene, wirksam, sonstText) {
    if (eigene === null) return el("span", { className: "pille-text", textContent: sonstText, title: wirksamTitel(wirksam) });
    return pille("Eigene Auswahl: " + eigene.length, "rand", wirksamTitel(wirksam));
  }

  // --- Mitglieder und Schluessel ----------------------------------------------------------------
  function mitgliedZeile(m, basis) {
    const pfad = basis + "/mitglieder/" + m.konto;
    const eigene = eigeneVon(m.bereiche);
    const pillen = [];
    if (m.admin) pillen.push(pille("Admin", "akzent"));
    if (m.gesperrt) pillen.push(pille("Gesperrt", "warn"));
    if (m.aktiviert === false) pillen.push(pille("eingeladen", "leise", "Passwort noch nicht gesetzt"));
    pillen.push(auswahlPille(eigene, m.wirksam, "alle Bereiche der Organisation"));
    const auswahl = auswahlTeil(eigene, "Es gelten die Bereiche der Organisation.");
    const admin = haken(m.admin, "Admin"), gesperrt = haken(m.gesperrt, "Gesperrt");
    const neuerLink = knopf("Neuer Einladungslink", "still", async () => {
      const neu = await ruf("POST", pfad + "/einladung");
      einmalZeigen("Link für " + m.mail, neu.einladung.link, "Gilt einmal und 48 Stunden. Er wird nur jetzt angezeigt.");
    });
    neuerLink.hidden = m.aktiviert !== false;
    return klappZeile("m:" + m.konto,
      [el("span", { className: "zeile-name", textContent: m.mail, title: m.mail }), el("span", { className: "pillen" }, ...pillen)],
      [auswahl.knoten,
        el("div", { className: "reihe haken-reihe" }, admin.knoten, gesperrt.knoten),
        el("div", { className: "zeile-fuss" },
          el("div", { className: "reihe" },
            knopf("Speichern", "still", async () => {
              const koerper = { admin: admin.eingabe.checked, gesperrt: gesperrt.eingabe.checked };
              if (auswahl.geaendert()) koerper.bereiche = auswahl.wert();
              await ruf("PATCH", pfad, koerper);
              await laden();
              melden("Gespeichert.", false);
            }),
            neuerLink),
          knopf("Entfernen", "gefahr", async () => {
            if (!confirm(m.mail + " aus der Organisation entfernen? Die Schlüssel dieses Mitglieds verfallen.")) return;
            await ruf("DELETE", pfad);
            offen.delete("m:" + m.konto);
            await laden();
            melden(m.mail + " entfernt.", false);
          }))]);
  }

  function schluesselZeile(s, basis, mailVon) {
    const pfad = basis + "/schluessel/" + s.id;
    const eigene = eigeneVon(s.bereiche);
    const zu = s.konto ? (mailVon[s.konto] || s.konto) : "Organisation";
    const darueber = s.konto ? "Bereiche des Mitglieds" : "alle Bereiche der Organisation";
    const pillen = [];
    if (s.gesperrt) pillen.push(pille("Gesperrt", "warn"));
    if (s.team_auskunft) pillen.push(pille("Team-Auskunft: " + s.team_auskunft, "akzent", "Öffnet keinen Bereich"));
    else pillen.push(auswahlPille(eigene, s.wirksam, darueber));
    const auswahl = auswahlTeil(eigene, s.konto ? "Es gelten die Bereiche des Mitglieds." : "Es gelten die Bereiche der Organisation.");
    // Ein Team-Schluessel hat keine Bereiche (der Dienst lehnt sie ab): die Auswahl bleibt verborgen.
    if (s.team_auskunft) auswahl.knoten.hidden = true;
    const gesperrt = haken(s.gesperrt, "Gesperrt");
    return klappZeile("s:" + s.id,
      [el("span", { className: "zeile-name", textContent: s.name, title: s.name }),
        el("span", { className: "zeile-zu", textContent: "gehört zu " + zu, title: zu }),
        el("span", { className: "pillen" }, ...pillen)],
      [auswahl.knoten,
        el("div", { className: "reihe haken-reihe" }, gesperrt.knoten),
        el("div", { className: "zeile-fuss" },
          knopf("Speichern", "still", async () => {
            const koerper = { gesperrt: gesperrt.eingabe.checked };
            if (auswahl.geaendert()) koerper.bereiche = auswahl.wert();
            await ruf("PATCH", pfad, koerper);
            await laden();
            melden("Gespeichert.", false);
          }),
          knopf("Widerrufen", "gefahr", async () => {
            if (!confirm("Schlüssel „" + s.name + "“ widerrufen? Das lässt sich nicht zurücknehmen.")) return;
            await ruf("DELETE", pfad);
            offen.delete("s:" + s.id);
            await laden();
            melden("Schlüssel „" + s.name + "“ widerrufen.", false);
          }))]);
  }

  // --- Teams ---------------------------------------------------------------------------------------
  // Steht neben dem Feld der WhatsApp-Nummer: Die Team-Nummer gehoert einer Person (Festlegung der
  // Koordination). Eine Telegram-Kennung traegt hier niemand ein: Das Mitglied schickt einen Code an den Bot.
  const NUMMER_HINWEIS = "Vor dem Eintragen dem Mitglied sagen: Was es an die Team-Nummer schreibt, liegt auch auf dem Handy der Person, der diese Nummer gehört.";
  const datumVon = (sekunden) => new Date(sekunden * 1000).toLocaleDateString("de-DE");

  // Eine Zeile je Team. `kanaeleVon`: Konto -> { whatsapp, telegram } aus der Liste der Teams.
  function teamZeile(t, basis, kanaeleVon) {
    const tpfad = basis + "/teams/" + t.kurzname;
    const zugeordnet = new Set(t.mitglieder);
    // Die Zahl zaehlt der Dienst: samt den Admins der uebergeordneten, die in dieser Liste nicht stehen.
    const personen = t.personen;
    const name = el("input", { type: "text", maxLength: 200, value: t.name });
    const nachladen = async (text) => { await teamsLaden(); melden(text, false); };
    const zeilen = mitgliederDaten.map((m) => {
      const mpfad = basis + "/mitglieder/" + m.konto;
      const kanaele = kanaeleVon[m.konto] || {};
      const imTeam = haken(m.admin || zugeordnet.has(m.konto), "im Team");
      if (m.admin) {
        imTeam.eingabe.disabled = true;
        imTeam.knoten.title = "Admins sind in jedem Team";
      }
      imTeam.eingabe.addEventListener("change", () => versuchen(async () => {
        if (imTeam.eingabe.checked) await ruf("PUT", tpfad + "/mitglieder/" + m.konto);
        else await ruf("DELETE", tpfad + "/mitglieder/" + m.konto);
        await nachladen(imTeam.eingabe.checked ? m.mail + " ist im Team." : m.mail + " ist nicht mehr im Team.");
      }));
      const nummer = el("input", { type: "tel", maxLength: 40, value: kanaele.whatsapp ? kanaele.whatsapp.kennung : "",
        placeholder: "+49 …", title: NUMMER_HINWEIS });
      const telegram = kanaele.telegram ? "Telegram verknüpft seit " + datumVon(kanaele.telegram.bestaetigt_am)
        : "Telegram nicht verknüpft";
      return el("div", { className: "stapel team-person" },
        el("div", { className: "reihe haken-reihe" },
          el("span", { className: "zeile-name", textContent: m.mail, title: m.mail }), imTeam.knoten,
          m.admin ? pille("Admin", "akzent") : ""),
        el("div", { className: "reihe" },
          el("label", null, "WhatsApp-Nummer ", nummer),
          knopf("Nummer speichern", "still", async () => {
            await ruf("PUT", mpfad + "/kanaele/whatsapp", { nummer: nummer.value });
            await nachladen("Nummer gespeichert.");
          }),
          knopf("Nummer entfernen", "gefahr", async () => {
            if (!confirm("WhatsApp-Nummer von " + m.mail + " entfernen?")) return;
            await ruf("DELETE", mpfad + "/kanaele/whatsapp");
            await nachladen("Nummer entfernt.");
          })),
        el("div", { className: "reihe" },
          el("span", { className: "klein", textContent: telegram }),
          knopf("Telegram-Code", "still", async () => {
            const neu = await ruf("POST", mpfad + "/kanaele/telegram/code");
            einmalZeigen("Telegram-Code für " + m.mail, neu.code, "Gilt einmal und 15 Minuten. Das Mitglied schickt ihn an den Bot seines Teams.");
            $("einmal").scrollIntoView({ block: "nearest" });
          }),
          knopf("Telegram trennen", "gefahr", async () => {
            if (!confirm("Telegram-Konto von " + m.mail + " trennen?")) return;
            await ruf("DELETE", mpfad + "/kanaele/telegram");
            await nachladen("Telegram getrennt.");
          })));
    });
    return klappZeile("t:" + t.kurzname,
      [el("span", { className: "zeile-name", textContent: t.name, title: t.name }),
        el("span", { className: "zeile-zu", textContent: t.kurzname, title: t.kurzname }),
        el("span", { className: "pillen" }, pille(personen === 1 ? "1 Person" : personen + " Personen", "leise",
          "Zugeordnete und Admins, auch die der übergeordneten Organisation"))],
      [el("div", { className: "reihe" },
        el("label", null, "Name ", name),
        knopf("Name speichern", "still", async () => {
          await ruf("PATCH", tpfad, { name: name.value });
          await nachladen("Name gespeichert.");
        })),
      el("p", { className: "klein warn-text", textContent: NUMMER_HINWEIS }),
      ...zeilen,
      el("div", { className: "zeile-fuss" },
        knopf("Team-Schlüssel anlegen", "still", async () => {
          const neu = await ruf("POST", basis + "/schluessel", { name: t.kurzname, team_auskunft: t.kurzname });
          einmalZeigen("Team-Schlüssel „" + t.name + "“", neu.klartext, "Er wird nur jetzt angezeigt. Direkt in die Geheimnis-Datei des Teams, nie in Chat oder Log.");
          $("einmal").scrollIntoView({ block: "nearest" });
          await laden();
        }),
        knopf("Team löschen", "gefahr", async () => {
          if (!confirm("Team „" + t.name + "“ löschen? Seine Team-Schlüssel verfallen.")) return;
          await ruf("DELETE", tpfad);
          offen.delete("t:" + t.kurzname);
          await laden();
          melden("Team „" + t.name + "“ gelöscht.", false);
        }))]);
  }

  // Laedt die Teams der gewaehlten Organisation; eine spaete Antwort fuer eine andere wird verworfen.
  async function teamsLaden() {
    const fuer = org;
    const basis = "/v1/verwaltung/" + fuer;
    const daten = await ruf("GET", basis + "/teams");
    if (fuer !== org) return;
    const kanaeleVon = {};
    for (const k of daten.kanaele) {
      kanaeleVon[k.konto] = kanaeleVon[k.konto] || {};
      kanaeleVon[k.konto][k.kanal] = k;
    }
    $("teams").replaceChildren(...daten.teams.map((t) => teamZeile(t, basis, kanaeleVon)));
    $("zahl-teams").textContent = String(daten.teams.length);
    $("teams").closest(".tabelle-rahmen").hidden = daten.teams.length === 0;
    $("teams-leer").hidden = daten.teams.length > 0;
  }

  // --- Firmendaten ---------------------------------------------------------------------------------
  // Das Speichern ersetzt alle fuenf Felder. Darum bleibt es aus, bis die Daten der gewaehlten Organisation
  // da sind: Ein leeres Formular ueberschriebe sonst die echten.
  const FIRMA_FELDER = Object.freeze({ firma: "firma-name", anschrift: "firma-anschrift", mail: "firma-mail",
    hinweis: "firma-hinweis", steuernummer: "firma-steuernummer" });
  let firmaVon = null;           // die Organisation, zu der das Formular gehoert
  let firmaDa = false;           // ihre Daten stehen im Formular
  let firmaLeer = false;         // der Dienst hat noch keine Firmendaten
  let firmaGespeichert = null;   // die Daten als Text; weicht das Formular davon ab, ist eine Eingabe offen
  let firmaAendern = false;      // erst wahr, wenn die Daten da sind und das Konto sie aendern darf
  let firmaRunde = 0;            // steigt mit jedem Leeren: Antworten von vorher gelten nicht mehr
  let firmaAbfrage = 0;          // zaehlt die Abfragen, nur die Antwort der letzten gilt
  const firmaLaeuft = new Map(); // Kurzname -> laufendes Speichern (ein Promise), je Organisation hoechstens eines
  // Zu einer 422 nennt der Dienst die Gruende als Liste. Dieser Satz deckt ab, was sich im Formular eingeben laesst
  // (FirmendatenEin in dienst.py): Die Laengen begrenzt es selbst, und einzeilige Felder haben keine Zeilenumbrueche.
  const FIRMA_ABGELEHNT = "Firma und Anschrift brauchen sichtbaren Text. Tabulatoren, andere Steuerzeichen und besondere Zeilentrenner sind in keinem Feld erlaubt.";
  const firmaWerte = () => Object.fromEntries(Object.entries(FIRMA_FELDER).map(([name, kennung]) => [name, $(kennung).value]));

  function firmendatenStand() {
    const leer = (kennung) => $(kennung).value.trim() === "";
    const unberuehrt = firmaLeer && Object.values(FIRMA_FELDER).every(leer);
    for (const kennung of Object.values(FIRMA_FELDER)) $(kennung).disabled = !firmaAendern;
    $("firmendaten-speichern").disabled = !firmaAendern || firmaLaeuft.has(firmaVon);
    $("firmendaten-nur-lesen").hidden = !firmaDa || firmaAendern;
    $("firmendaten-leer").hidden = !firmaDa || !firmaLeer;
    $("firmendaten-ohne-hinweis").hidden = !firmaDa || unberuehrt || !leer("firma-hinweis");
  }

  function firmendatenLeeren() {
    firmaRunde += 1;
    firmaVon = org; firmaDa = false; firmaLeer = false; firmaGespeichert = null; firmaAendern = false;
    $("firmendaten-form").reset();
    firmendatenStand();
  }

  // Zeigt eine Antwort fuer die gewaehlte Organisation. Eine offene Eingabe bleibt stehen, denn laden()
  // laeuft nach jeder Aktion der Seite. `gesendet`: was gerade gespeichert wurde, das ist nicht mehr offen.
  function firmendatenZeigen(daten, gesendet) {
    const jetzt = JSON.stringify(firmaWerte());
    const offeneEingabe = firmaDa && daten.aendern && jetzt !== firmaGespeichert && jetzt !== gesendet;
    firmaDa = true;
    firmaLeer = !daten.firmendaten;
    firmaAendern = Boolean(daten.aendern);
    if (offeneEingabe) {
      if (gesendet) firmaGespeichert = gesendet;
    } else {
      for (const [name, kennung] of Object.entries(FIRMA_FELDER)) $(kennung).value = daten.firmendaten ? daten.firmendaten[name] : "";
      firmaGespeichert = JSON.stringify(firmaWerte());
    }
    firmendatenStand();
  }

  // Laeuft fuer diese Organisation noch ein Speichern (auch eines von vor einem Wechsel), wartet die Abfrage
  // darauf: Sonst kaeme der alte Stand ins Formular, und das naechste Speichern schriebe ihn ueber den neuen.
  async function firmendatenLaden() {
    const fuer = org, runde = firmaRunde, abfrage = ++firmaAbfrage;
    const ueberholt = () => fuer !== org || runde !== firmaRunde || abfrage !== firmaAbfrage;
    await firmaLaeuft.get(fuer);
    if (ueberholt()) return;
    try {
      const daten = await ruf("GET", "/v1/verwaltung/" + fuer + "/firmendaten");
      if (ueberholt()) return;
      firmendatenZeigen(daten);
    } catch (fehler) {
      if (!ueberholt()) throw fehler;
    }
  }

  for (const kennung of Object.values(FIRMA_FELDER)) $(kennung).addEventListener("input", firmendatenStand);
  $("firmendaten-form").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const fuer = org, runde = firmaRunde;
      const ueberholt = () => fuer !== org || runde !== firmaRunde;
      if (firmaVon !== fuer || !firmaAendern || firmaLaeuft.has(fuer)) return;
      const werte = firmaWerte(), name = orgDaten.name;
      let fertig;
      firmaLaeuft.set(fuer, new Promise((erfuellen) => { fertig = erfuellen; }));
      firmendatenStand();
      try {
        const daten = await ruf("PUT", "/v1/verwaltung/" + fuer + "/firmendaten", werte);
        if (ueberholt()) return;
        firmaAbfrage += 1;       // eine Abfrage von vorher kennt den neuen Stand vielleicht nicht
        firmendatenZeigen(daten, JSON.stringify(werte));
        melden("Firmendaten gespeichert.", false);
      } catch (fehler) {
        const grund = fehler.status === 422 ? FIRMA_ABGELEHNT : fehler.message;
        throw rufFehler(ueberholt() ? "Firmendaten von „" + name + "“ nicht gespeichert: " + grund : grund, fehler.status);
      } finally {
        firmaLaeuft.delete(fuer);
        fertig();                // auch nach einem Fehler: Eine wartende Abfrage geht dann los
        firmendatenStand();
      }
    });
  });

  // Laedt die gewaehlte Organisation. Wurde inzwischen eine andere gewaehlt (oder abgemeldet), wird die
  // spaete Antwort verworfen, statt die neue Ansicht zu ueberschreiben.
  async function laden() {
    const fuer = org;
    const basis = "/v1/verwaltung/" + fuer;
    const daten = await ruf("GET", basis + "/mitglieder");
    if (fuer !== org) return;
    orgDaten = daten.organization;
    orgBereiche = ohneRolle(daten.organization.bereiche);
    bekannt[orgDaten.slug] = { anzahl: daten.mitglieder.length, gesperrt: orgDaten.gesperrt };
    mitgliederDaten = daten.mitglieder;
    $("mitglieder").replaceChildren(...daten.mitglieder.map((m) => mitgliedZeile(m, basis)));
    $("mitglieder").closest(".tabelle-rahmen").hidden = daten.mitglieder.length === 0;
    $("mitglieder-leer").hidden = daten.mitglieder.length > 0;
    $("zahl-mitglieder").textContent = String(daten.mitglieder.length);
    $("schluessel-konto").replaceChildren(el("option", { value: "", textContent: "der Organisation" }),
      ...daten.mitglieder.map((m) => el("option", { value: m.konto, textContent: m.mail })));
    const mailVon = Object.fromEntries(daten.mitglieder.map((m) => [m.konto, m.mail]));
    const liste = await ruf("GET", basis + "/schluessel");
    if (fuer !== org) return;
    $("schluessel").replaceChildren(...liste.schluessel.map((s) => schluesselZeile(s, basis, mailVon)));
    $("zahl-schluessel").textContent = String(liste.schluessel.length);
    $("schluessel").closest(".tabelle-rahmen").hidden = liste.schluessel.length === 0;
    $("schluessel-leer").hidden = liste.schluessel.length > 0;
    kopfZeigen();
    ansichtZeigen();
    await teamsLaden();
    if (fuer !== org) return;
    await firmendatenLaden();
  }

  // "Mitglied einladen", "Schluessel anlegen" und "Team anlegen": ein Knopf oeffnet ein kleines Formular.
  function formular(name, auf) {
    $(name + "-neu").hidden = !auf;
    $(name + "-neu-zeigen").hidden = auf;
    if (!auf) $(name + "-neu").reset();
  }
  function formulareZu() { formular("mitglied", false); formular("schluessel", false); formular("team", false); firmendatenLeeren(); }
  $("mitglied-neu-zeigen").addEventListener("click", () => { formular("mitglied", true); $("neu-mail").focus(); });
  $("mitglied-neu-abbrechen").addEventListener("click", () => formular("mitglied", false));
  $("schluessel-neu-zeigen").addEventListener("click", () => { formular("schluessel", true); $("schluessel-name").focus(); });
  $("schluessel-neu-abbrechen").addEventListener("click", () => formular("schluessel", false));
  $("team-neu-zeigen").addEventListener("click", () => { formular("team", true); $("team-kurzname").focus(); });
  $("team-neu-abbrechen").addEventListener("click", () => formular("team", false));

  $("mitglied-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const mail = $("neu-mail").value;
      const neu = await ruf("POST", "/v1/verwaltung/" + org + "/mitglieder", { mail: mail, admin: $("neu-admin").checked });
      formular("mitglied", false);
      einmalZeigen("Einladung für " + mail, neu.einladung.link, "Gilt einmal und 48 Stunden. Der Link wird nur jetzt angezeigt.");
      $("einmal").scrollIntoView({ block: "nearest" });
      await laden();
    });
  });

  $("schluessel-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const neu = await ruf("POST", "/v1/verwaltung/" + org + "/schluessel",
        { name: $("schluessel-name").value, konto: $("schluessel-konto").value || null });
      formular("schluessel", false);
      einmalZeigen("Schlüssel „" + neu.schluessel.name + "“", neu.klartext, "Er wird nur jetzt angezeigt. Gespeichert ist nur sein Fingerabdruck.");
      $("einmal").scrollIntoView({ block: "nearest" });
      await laden();
    });
  });

  $("team-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      await ruf("POST", "/v1/verwaltung/" + org + "/teams",
        { kurzname: $("team-kurzname").value, name: $("team-name").value });
      formular("team", false);
      await teamsLaden();
      melden("Team angelegt.", false);
    });
  });

  // --- Betreiber: neue Organisation ---------------------------------------------------------------
  function neuFormularZeigen() {
    $("org-neu").reset();
    neuChips = bereichChips(Object.keys(BEREICHE), [], { aendern: true });
    $("org-neu-bereiche").replaceChildren(neuChips.knoten);
    neuAnsicht = true;
    ansichtZeigen();
    $("org-kurzname").focus();
  }
  $("org-neu-zeigen").addEventListener("click", neuFormularZeigen);
  $("org-neu-abbrechen").addEventListener("click", () => { neuAnsicht = false; ansichtZeigen(); });

  $("org-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const neu = await ruf("POST", "/v1/betrieb/organisationen",
        { kurzname: $("org-kurzname").value, name: $("org-name").value, bereiche: ohneRolle(neuChips.wert()) });
      $("org-neu").reset();
      neuAnsicht = false;
      // Angelegt ist angelegt: ein Fehler beim Nachladen kommt dazu, statt den Erfolg zu verdecken
      // (sonst trifft ein zweiter Versuch blind auf "gibt es schon").
      melden("Organisation angelegt.", false);
      try {
        org = neu.organization.slug;      // die neue gleich zeigen
        await organisationenLaden();
        if (org) await laden();
      } catch (fehler) {
        melden("Organisation angelegt. " + fehler.message, true);
      }
    });
  });

  // --- Eintritt ueber die App ---------------------------------------------------------------------
  // Einmal beim Laden ohne eigene Anmeldung fragen. Antwortet der Dienst, haengt die App ihre
  // Anmeldung an. Im Browser kommt 401: dann still beim Formular bleiben, keine Meldung.
  // Mit dem Zeichen der App gibt es kein Formular: dann sagt eine Meldung, was los ist.
  (async () => {
    let meine;
    try {
      meine = await ruf("GET", "/v1/organisationen");
    } catch (fehler) {
      // Mit Zeichen steht der Grund auf einer Karte, die bleibt (bei 401 der Ablauf-Text aus ruf); die
      // gleiche Meldung oben waere doppelt. Im Browser: still beim Formular.
      if (appZeichen) {
        stoerungZeigen(fehler.status === 0 ? NICHT_ERREICHBAR : fehler.message);
        melden("", false);
      }
      return;
    }
    if (anmeldung) return;   // inzwischen ueber das Formular angemeldet
    ueberApp = true;
    $("anmelden").hidden = true;
    $("abmelden").hidden = true;
    await versuchen(() => betreten(meine, "Angemeldet über die App"));
  })();
})();

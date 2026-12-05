"use strict";
// Verwaltungsseite des Zugangsdienstes. Zwei Eintritte:
// - im Browser: die Anmeldung liegt nur in einer Variable dieser Seite, neu laden heisst neu anmelden;
// - ueber die App: die App haengt ihre Anmeldung selbst an jede Anfrage dieser Seite, die Seite sieht
//   sie nie. Dann gibt es weder Formular noch Abmelden (das wuerde die ganze App abmelden).
//   Die App oeffnet die Seite mit dem Zeichen ?app=1 (kein Geheimnis): dann zeigt die Seite nie ihr
//   Formular, auch nicht, wenn die Anmeldung der App abgelaufen ist.
// Aufbau: links die Organisationen, rechts die gewaehlte mit Kopf (Name, Bereiche, Einstellungen) und
// den Unterreitern Mitglieder und Schluessel.
// Alle Inhalte kommen ueber textContent in die Seite.
(function () {
  const $ = (id) => document.getElementById(id);
  const appZeichen = new URLSearchParams(location.search).get("app") === "1";
  const NICHT_ERREICHBAR = "Der Zugangsdienst ist gerade nicht erreichbar. Den Reiter später erneut öffnen.";
  let anmeldung = null;          // { access_token, refresh_token, expires_at }
  let ueberApp = appZeichen;     // true mit dem Zeichen der App, oder wenn der Dienst ohne eigene Anmeldung antwortet
  let betreiber = false;
  let org = null;                // Kurzname der gewaehlten Organisation
  let orgs = [];                 // die Organisationen der linken Liste
  let orgDaten = null;           // die gewaehlte Organisation, wie der Dienst sie mit den Mitgliedern liefert
  let orgBereiche = [];
  let neuAnsicht = false;        // rechts steht "Neue Organisation" statt der gewaehlten
  let kopfChips = null, neuChips = null;
  const bekannt = {};            // Kurzname -> { anzahl, gesperrt }, sobald die Organisation einmal geladen war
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

  // Eine ruhige Leiste oben rechts. Erfolg verschwindet von selbst, ein Fehler bleibt bis zum Klick.
  let meldungUhr = null;
  function melden(text, fehler) {
    clearTimeout(meldungUhr);
    $("meldung").textContent = text;
    $("meldung").classList.toggle("fehler", Boolean(fehler));
    $("meldung").hidden = !text;
    if (text && !fehler) meldungUhr = setTimeout(() => { $("meldung").hidden = true; }, 5000);
  }
  $("meldung").addEventListener("click", () => { $("meldung").hidden = true; });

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
  function bereichChips(kennungen, gewaehlt, { aendern, beiAenderung } = {}) {
    const an = new Set(ohneRolle(gewaehlt || []));
    const alle = [...new Set([...ohneRolle(kennungen), ...an])];
    const reihe = el("div", { className: "chips" });
    for (const kennung of alle) {
      if (!aendern && !an.has(kennung)) continue;
      const info = BEREICHE[kennung];
      const inhalt = [el("span", { className: "chip-symbol", textContent: info ? info.symbol : "\u{2022}" }),
        el("span", { textContent: info ? info.name : kennung })];
      const chip = el(aendern ? "button" : "span", { className: "chip", title: kennung }, ...inhalt);
      chip.classList.toggle("an", an.has(kennung));
      if (aendern) {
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
    for (const name of ["mitglieder", "schluessel"]) {
      const aktiv = name === welcher;
      $("reiter-" + name).classList.toggle("aktiv", aktiv);
      $("reiter-" + name).setAttribute("aria-selected", String(aktiv));
      $("teil-" + name).hidden = !aktiv;
    }
  }
  $("reiter-mitglieder").addEventListener("click", () => unterreiter("mitglieder"));
  $("reiter-schluessel").addEventListener("click", () => unterreiter("schluessel"));

  // --- Kopf der gewaehlten Organisation -----------------------------------------------------------
  let kopfVon = null;            // fuer welche Organisation der Kopf zuletzt stand
  function kopfZeigen() {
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
    $("einst-gesperrt").checked = Boolean(o.gesperrt);
    $("einst-meldung").value = o.meldung || "";
    const vorher = orgBereiche;
    kopfChips = bereichChips(Object.keys(BEREICHE), vorher, { aendern: betreiber,
      beiAenderung: () => { $("bereiche-knoepfe").hidden = gleich(kopfChips.wert(), vorher); } });
    $("org-bereiche").replaceChildren(kopfChips.knoten);
    $("bereiche-knoepfe").hidden = true;
  }

  $("bereiche-verwerfen").addEventListener("click", () => kopfZeigen());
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
    await organisationenLaden(meine);
    if (!org && !betreiber) melden("Du bist in keiner Organisation Admin.", true);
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

  function bereichsWahl(gesetzt) {
    const eigene = haken(gesetzt !== null, "eigene Auswahl");
    const felder = orgBereiche.map((b) => ({ name: b, h: haken(gesetzt !== null && gesetzt.includes(b), bereichName(b)) }));
    const zelle = el("td", { className: "bereiche" }, eigene.knoten, el("br"), ...felder.map((f) => f.h.knoten));
    const stand = () => { for (const f of felder) f.h.eingabe.disabled = !eigene.eingabe.checked; };
    eigene.eingabe.addEventListener("change", stand);
    stand();
    return { zelle: zelle, wert: () => eigene.eingabe.checked ? felder.filter((f) => f.h.eingabe.checked).map((f) => f.name) : null };
  }

  const wirksamText = (liste) => ohneRolle(liste).map(bereichName).join(", ") || "nichts";

  // --- Mitglieder und Schluessel ----------------------------------------------------------------
  async function laden() {
    const basis = "/v1/verwaltung/" + org;
    const daten = await ruf("GET", basis + "/mitglieder");
    orgDaten = daten.organization;
    orgBereiche = ohneRolle(daten.organization.bereiche);
    bekannt[orgDaten.slug] = { anzahl: daten.mitglieder.length, gesperrt: orgDaten.gesperrt };
    $("mitglieder").replaceChildren(...daten.mitglieder.map((m) => {
      const admin = haken(m.admin), gesperrt = haken(m.gesperrt), wahl = bereichsWahl(m.bereiche);
      const pfad = basis + "/mitglieder/" + m.konto;
      const mail = el("td", { className: "mail", textContent: m.mail });
      if (!m.aktiviert) mail.append(el("br"), el("span", { className: "klein", textContent: "Passwort noch nicht gesetzt" }));
      const neuerLink = knopf("Neuer Link", "still", async () => {
        const neu = await ruf("POST", pfad + "/einladung");
        einmalZeigen("Link für " + m.mail, neu.einladung.link, "Gilt einmal und 48 Stunden. Er wird nur jetzt angezeigt.");
      });
      neuerLink.hidden = m.aktiviert;
      return el("tr", null, mail, el("td", null, admin.knoten), el("td", null, gesperrt.knoten),
        wahl.zelle, el("td", { className: "klein", textContent: wirksamText(m.wirksam) }),
        el("td", { className: "aktionen" },
          knopf("Speichern", "", async () => {
            await ruf("PATCH", pfad, { admin: admin.eingabe.checked, gesperrt: gesperrt.eingabe.checked, bereiche: wahl.wert() });
            await laden();
          }),
          neuerLink,
          knopf("Entfernen", "warn", async () => {
            if (!confirm(m.mail + " aus der Organisation entfernen? Die Schlüssel dieses Mitglieds verfallen.")) return;
            await ruf("DELETE", pfad);
            await laden();
          })));
    }));
    $("zahl-mitglieder").textContent = String(daten.mitglieder.length);
    $("schluessel-konto").replaceChildren(el("option", { value: "", textContent: "der Organisation" }),
      ...daten.mitglieder.map((m) => el("option", { value: m.konto, textContent: m.mail })));
    const mailVon = Object.fromEntries(daten.mitglieder.map((m) => [m.konto, m.mail]));
    const liste = await ruf("GET", basis + "/schluessel");
    $("schluessel").replaceChildren(...liste.schluessel.map((s) => {
      const gesperrt = haken(s.gesperrt), wahl = bereichsWahl(s.bereiche);
      const pfad = basis + "/schluessel/" + s.id;
      return el("tr", null, el("td", { textContent: s.name }),
        el("td", { textContent: s.konto ? (mailVon[s.konto] || s.konto) : "Organisation" }), el("td", null, gesperrt.knoten),
        wahl.zelle, el("td", { className: "klein", textContent: wirksamText(s.wirksam) }),
        el("td", { className: "aktionen" },
          knopf("Speichern", "", async () => {
            await ruf("PATCH", pfad, { gesperrt: gesperrt.eingabe.checked, bereiche: wahl.wert() });
            await laden();
          }),
          knopf("Widerrufen", "warn", async () => {
            if (!confirm("Schlüssel „" + s.name + "“ widerrufen? Das lässt sich nicht zurücknehmen.")) return;
            await ruf("DELETE", pfad);
            await laden();
          })));
    }));
    $("zahl-schluessel").textContent = String(liste.schluessel.length);
    $("schluessel").closest(".tabelle-rahmen").hidden = liste.schluessel.length === 0;
    $("schluessel-leer").hidden = liste.schluessel.length > 0;
    kopfZeigen();
    ansichtZeigen();
  }

  $("mitglied-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const mail = $("neu-mail").value;
      const neu = await ruf("POST", "/v1/verwaltung/" + org + "/mitglieder", { mail: mail, admin: $("neu-admin").checked });
      $("mitglied-neu").reset();
      einmalZeigen("Einladung für " + mail, neu.einladung.link, "Gilt einmal und 48 Stunden. Der Link wird nur jetzt angezeigt.");
      await laden();
    });
  });

  $("schluessel-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const neu = await ruf("POST", "/v1/verwaltung/" + org + "/schluessel",
        { name: $("schluessel-name").value, konto: $("schluessel-konto").value || null });
      $("schluessel-neu").reset();
      einmalZeigen("Schlüssel „" + neu.schluessel.name + "“", neu.klartext, "Er wird nur jetzt angezeigt. Gespeichert ist nur sein Fingerabdruck.");
      await laden();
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
      if (appZeichen && fehler.status !== 401) melden(fehler.status === 0 ? NICHT_ERREICHBAR : fehler.message, true);
      return;                // 401 mit Zeichen: ruf hat den Ablauf schon gemeldet
    }
    if (anmeldung) return;   // inzwischen ueber das Formular angemeldet
    ueberApp = true;
    $("anmelden").hidden = true;
    $("abmelden").hidden = true;
    await versuchen(() => betreten(meine, "Angemeldet über die App"));
  })();
})();

"use strict";
// Verwaltungsseite des Zugangsdienstes. Zwei Eintritte:
// - im Browser: die Anmeldung liegt nur in einer Variable dieser Seite, neu laden heisst neu anmelden;
// - ueber die App: die App haengt ihre Anmeldung selbst an jede Anfrage dieser Seite, die Seite sieht
//   sie nie. Dann gibt es weder Formular noch Abmelden (das wuerde die ganze App abmelden).
//   Die App oeffnet die Seite mit dem Zeichen ?app=1 (kein Geheimnis): dann zeigt die Seite nie ihr
//   Formular, auch nicht, wenn die Anmeldung der App abgelaufen ist.
// Alle Inhalte kommen ueber textContent in die Seite.
(function () {
  const $ = (id) => document.getElementById(id);
  const appZeichen = new URLSearchParams(location.search).get("app") === "1";
  const NICHT_ERREICHBAR = "Der Zugangsdienst ist gerade nicht erreichbar. Den Reiter später erneut öffnen.";
  let anmeldung = null;          // { access_token, refresh_token, expires_at }
  let ueberApp = appZeichen;     // true mit dem Zeichen der App, oder wenn der Dienst ohne eigene Anmeldung antwortet
  let betreiber = false;
  let org = null;                // Kurzname der gewaehlten Organisation
  let orgBereiche = [];
  // Die Verwaltung kommt nur ueber die Rolle (Betreiber, Admin), nie als Bereich: die Seite bietet sie
  // nirgends zum Ankreuzen oder Eintragen an.
  const ROLLEN_BEREICH = "verwaltung";
  const ohneRolle = (liste) => liste.filter((b) => b !== ROLLEN_BEREICH);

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

  function melden(text, fehler) {
    $("meldung").textContent = text;
    $("meldung").classList.toggle("fehler", Boolean(fehler));
    $("meldung").hidden = !text;
  }

  function einmalZeigen(titel, wert, hinweis) {
    $("einmal").replaceChildren(el("strong", { textContent: titel }), el("code", { textContent: wert }),
      el("span", { className: "klein", textContent: hinweis }));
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
    anmeldung = null; org = null; betreiber = false;
    $("innen").hidden = true;
    $("anmelden").hidden = false;
    $("einmal").hidden = true;
    $("wer").textContent = "Nicht angemeldet.";
    if (text) melden(text, true);
  }

  // --- Anmelden und Organisation waehlen --------------------------------------------------------
  // Baut die Auswahl #org neu: fuer den Betreiber alle Organisationen, sonst die eigenen mit admin.
  // Die gewaehlte Organisation bleibt gewaehlt, solange es sie gibt. Gibt zurueck, ob sie wechselte.
  async function auswahlLaden(meine) {
    let wahl;
    if (betreiber) {
      wahl = (await ruf("GET", "/v1/betrieb/organisationen")).organizations;
    } else {
      wahl = (meine || await ruf("GET", "/v1/organisationen")).organizations.filter((o) => o.admin);
    }
    $("org").replaceChildren(...wahl.map((o) => el("option", { value: o.slug, textContent: o.name + " (" + o.slug + ")" })));
    const vorher = org;
    org = wahl.some((o) => o.slug === vorher) ? vorher : (wahl.length > 0 ? wahl[0].slug : null);
    if (org) $("org").value = org;
    $("teil-mitglieder").hidden = !org;
    $("teil-schluessel").hidden = !org;
    return org !== vorher;
  }

  // Gemeinsamer Teil beider Eintritte, ab der Antwort von /v1/organisationen.
  // Wer angemeldet ist, steht vor dem Laden fest: scheitert das Laden, stimmt die Statuszeile trotzdem.
  async function betreten(meine, wer) {
    betreiber = meine.betreiber;
    $("wer").textContent = wer + (betreiber ? " (Betreiber)" : "");
    $("anmelden").hidden = true;
    $("teil-mitglieder").hidden = true;   // erst mit einer gewaehlten Organisation (auswahlLaden)
    $("teil-schluessel").hidden = true;
    $("teil-betrieb").hidden = !betreiber;
    $("innen").hidden = false;
    await auswahlLaden(meine);
    if (!org && !betreiber) melden("Du bist in keiner Organisation Admin.", true);
    if (org) await laden();
    if (betreiber) await organisationenLaden();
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

  $("org").addEventListener("change", () => versuchen(async () => { org = $("org").value; await laden(); }));

  // --- Bausteine fuer Zeilen ----------------------------------------------------------------------
  function haken(an, titel) {
    const eingabe = el("input", { type: "checkbox", checked: Boolean(an) });
    return { eingabe: eingabe, knoten: titel ? el("label", { className: "haken" }, eingabe, titel) : eingabe };
  }

  function bereichsWahl(gesetzt) {
    const eigene = haken(gesetzt !== null, "eigene Auswahl");
    const felder = orgBereiche.map((b) => ({ name: b, h: haken(gesetzt !== null && gesetzt.includes(b), b) }));
    const zelle = el("td", { className: "bereiche" }, eigene.knoten, el("br"), ...felder.map((f) => f.h.knoten));
    const stand = () => { for (const f of felder) f.h.eingabe.disabled = !eigene.eingabe.checked; };
    eigene.eingabe.addEventListener("change", stand);
    stand();
    return { zelle: zelle, wert: () => eigene.eingabe.checked ? felder.filter((f) => f.h.eingabe.checked).map((f) => f.name) : null };
  }

  function knopf(text, klasse, tun) {
    const k = el("button", { type: "button", className: klasse, textContent: text });
    k.addEventListener("click", () => versuchen(tun));
    return k;
  }

  // --- Mitglieder und Schluessel ----------------------------------------------------------------
  async function laden() {
    const basis = "/v1/verwaltung/" + org;
    const daten = await ruf("GET", basis + "/mitglieder");
    orgBereiche = ohneRolle(daten.organization.bereiche);
    $("mitglieder").replaceChildren(...daten.mitglieder.map((m) => {
      const admin = haken(m.admin), gesperrt = haken(m.gesperrt), wahl = bereichsWahl(m.bereiche);
      const pfad = basis + "/mitglieder/" + m.konto;
      const mail = el("td", { textContent: m.mail });
      if (!m.aktiviert) mail.append(el("br"), el("span", { className: "klein", textContent: "Passwort noch nicht gesetzt" }));
      const neuerLink = knopf("Neuer Link", "still", async () => {
        const neu = await ruf("POST", pfad + "/einladung");
        einmalZeigen("Link für " + m.mail, neu.einladung.link, "Gilt einmal und 48 Stunden. Er wird nur jetzt angezeigt.");
      });
      neuerLink.hidden = m.aktiviert;
      return el("tr", null, mail, el("td", null, admin.knoten), el("td", null, gesperrt.knoten),
        wahl.zelle, el("td", { className: "klein", textContent: ohneRolle(m.wirksam).join(", ") || "nichts" }),
        el("td", null,
          knopf("Speichern", "", async () => {
            await ruf("PATCH", pfad, { admin: admin.eingabe.checked, gesperrt: gesperrt.eingabe.checked, bereiche: wahl.wert() });
            await laden();
          }), " ",
          neuerLink, " ",
          knopf("Entfernen", "warn", async () => {
            if (!confirm(m.mail + " aus der Organisation entfernen? Die Schlüssel dieses Mitglieds verfallen.")) return;
            await ruf("DELETE", pfad);
            await laden();
          })));
    }));
    $("schluessel-konto").replaceChildren(el("option", { value: "", textContent: "der Organisation" }),
      ...daten.mitglieder.map((m) => el("option", { value: m.konto, textContent: m.mail })));
    const mailVon = Object.fromEntries(daten.mitglieder.map((m) => [m.konto, m.mail]));
    const liste = await ruf("GET", basis + "/schluessel");
    $("schluessel").replaceChildren(...liste.schluessel.map((s) => {
      const gesperrt = haken(s.gesperrt), wahl = bereichsWahl(s.bereiche);
      const pfad = basis + "/schluessel/" + s.id;
      return el("tr", null, el("td", { textContent: s.name }),
        el("td", { textContent: s.konto ? (mailVon[s.konto] || s.konto) : "Organisation" }), el("td", null, gesperrt.knoten),
        wahl.zelle, el("td", { className: "klein", textContent: ohneRolle(s.wirksam).join(", ") || "nichts" }),
        el("td", null,
          knopf("Speichern", "", async () => {
            await ruf("PATCH", pfad, { gesperrt: gesperrt.eingabe.checked, bereiche: wahl.wert() });
            await laden();
          }), " ",
          knopf("Widerrufen", "warn", async () => {
            if (!confirm("Schlüssel „" + s.name + "“ widerrufen? Das lässt sich nicht zurücknehmen.")) return;
            await ruf("DELETE", pfad);
            await laden();
          })));
    }));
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

  // --- Betreiber: Organisationen ----------------------------------------------------------------
  const alsListe = (text) => ohneRolle(text.split(",").map((t) => t.trim()).filter(Boolean));

  async function organisationenLaden() {
    const daten = await ruf("GET", "/v1/betrieb/organisationen");
    $("organisationen").replaceChildren(...daten.organizations.map((o) => {
      const bereiche = el("input", { type: "text", value: ohneRolle(o.bereiche).join(", ") });
      const gesperrt = haken(o.gesperrt);
      const text = el("input", { type: "text", value: o.meldung, maxLength: 500 });
      return el("tr", null, el("td", { textContent: o.slug }), el("td", { textContent: o.name }), el("td", null, bereiche),
        el("td", null, gesperrt.knoten), el("td", null, text),
        el("td", null, knopf("Speichern", "", async () => {
          await ruf("PUT", "/v1/betrieb/organisationen/" + o.slug,
            { bereiche: alsListe(bereiche.value), gesperrt: gesperrt.eingabe.checked, meldung: text.value });
          await organisationenLaden();
          if (org === o.slug) await laden();
        })));
    }));
  }

  $("org-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      await ruf("POST", "/v1/betrieb/organisationen",
        { kurzname: $("org-kurzname").value, name: $("org-name").value, bereiche: alsListe($("org-bereiche").value) });
      $("org-neu").reset();
      // Angelegt ist angelegt: ein Fehler beim Nachladen kommt dazu, statt den Erfolg zu verdecken
      // (sonst trifft ein zweiter Versuch blind auf "gibt es schon").
      melden("Organisation angelegt.", false);
      try {
        await organisationenLaden();
        if (await auswahlLaden() && org) await laden();   // erste Organisation des Betreibers: gleich zeigen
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

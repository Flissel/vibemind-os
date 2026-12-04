"use strict";
// Verwaltungsseite des Zugangsdienstes. Die Anmeldung liegt nur in einer Variable dieser Seite:
// neu laden heisst neu anmelden. Alle Inhalte kommen ueber textContent in die Seite.
(function () {
  const $ = (id) => document.getElementById(id);
  let anmeldung = null;          // { access_token, refresh_token, expires_at }
  let betreiber = false;
  let org = null;                // Kurzname der gewaehlten Organisation
  let orgBereiche = [];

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

  async function ruf(methode, pfad, koerper) {
    const kopf = {};
    if (anmeldung) kopf["Authorization"] = "Bearer " + anmeldung.access_token;
    if (koerper !== undefined) kopf["Content-Type"] = "application/json";
    let antwort;
    try {
      antwort = await fetch(pfad, { method: methode, headers: kopf,
        body: koerper === undefined ? undefined : JSON.stringify(koerper) });
    } catch (fehler) {
      throw new Error("Der Dienst ist nicht erreichbar.");
    }
    if (antwort.status === 204) return null;
    let daten = null;
    try { daten = await antwort.json(); } catch (fehler) { daten = null; }
    if (!antwort.ok) {
      if (antwort.status === 401 && anmeldung) abgemeldet("Die Anmeldung ist abgelaufen. Bitte neu anmelden.");
      const text = daten && typeof daten.detail === "string" ? daten.detail : "Das hat nicht geklappt (" + antwort.status + ").";
      throw new Error(text);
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
  $("anmelden").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const mail = $("mail").value;
      anmeldung = await ruf("POST", "/v1/anmelden", { mail: mail, passwort: $("passwort").value });
      $("passwort").value = "";
      const meine = await ruf("GET", "/v1/organisationen");
      betreiber = meine.betreiber;
      let wahl = meine.organizations.filter((o) => o.admin).map((o) => ({ slug: o.slug, name: o.name }));
      if (betreiber) {
        const alle = await ruf("GET", "/v1/betrieb/organisationen");
        wahl = alle.organizations.map((o) => ({ slug: o.slug, name: o.name }));
      }
      $("wer").textContent = "Angemeldet als " + mail + (betreiber ? " (Betreiber)" : "");
      $("anmelden").hidden = true;
      $("innen").hidden = false;
      $("teil-betrieb").hidden = !betreiber;
      $("org").replaceChildren(...wahl.map((o) => el("option", { value: o.slug, textContent: o.name + " (" + o.slug + ")" })));
      const hatOrg = wahl.length > 0;
      $("teil-mitglieder").hidden = !hatOrg;
      $("teil-schluessel").hidden = !hatOrg;
      if (!hatOrg && !betreiber) melden("Du bist in keiner Organisation Admin.", true);
      if (hatOrg) { org = wahl[0].slug; await laden(); }
      if (betreiber) await organisationenLaden();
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
    orgBereiche = daten.organization.bereiche;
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
        wahl.zelle, el("td", { className: "klein", textContent: m.wirksam.join(", ") || "nichts" }),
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
        wahl.zelle, el("td", { className: "klein", textContent: s.wirksam.join(", ") || "nichts" }),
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
  const alsListe = (text) => text.split(",").map((t) => t.trim()).filter(Boolean);

  async function organisationenLaden() {
    const daten = await ruf("GET", "/v1/betrieb/organisationen");
    $("organisationen").replaceChildren(...daten.organizations.map((o) => {
      const bereiche = el("input", { type: "text", value: o.bereiche.join(", ") });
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
      await organisationenLaden();
      melden("Organisation angelegt. Zum Verwalten bitte neu anmelden, dann steht sie in der Auswahl.", false);
    });
  });
})();

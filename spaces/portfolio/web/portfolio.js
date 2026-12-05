"use strict";
// Seite Portfolio: die Projekte, an denen eine Abteilung einen Anteil hat, je Projekt eine Karte.
// Alle Daten kommen nur ueber textContent und value in die Seite, nie als HTML. Der Fortschritt
// wird nur angezeigt; er ergibt sich im Dienst aus den erledigten Arbeitspaketen.
(function () {
  const $ = (id) => document.getElementById(id);
  const STUFE = { mitarbeit: "Mitarbeit", leitung: "Leitung", geschaeftsfuehrung: "Geschäftsführung" };
  const STAND = { vorhaben: "Vorhaben", in_pruefung: "in Prüfung", angenommen: "angenommen", laeuft: "läuft",
    abgeschlossen: "abgeschlossen", abgelehnt: "abgelehnt", zurueckgestellt: "zurückgestellt", ruht: "ruht",
    abgebrochen: "abgebrochen" };
  const OHNE_SICHT = "Nicht angemeldet. Bitte oben unter „Sicht als“ eine Person wählen.";
  const zeitFormat = new Intl.DateTimeFormat("de-DE",
    { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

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

  function zeit(iso) {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : zeitFormat.format(d);
  }

  function datum(tag) {
    const teile = String(tag).split("-");
    return teile.length === 3 ? teile[2] + "." + teile[1] + "." + teile[0] : String(tag);
  }

  function fehlerMit(text, status) {
    const f = new Error(text);
    f.status = status;
    return f;
  }

  async function ruf(methode, pfad, koerper) {
    const kopf = {};
    if (koerper !== undefined) kopf["Content-Type"] = "application/json";
    let antwort;
    try {
      antwort = await fetch(pfad, { method: methode, headers: kopf,
        body: koerper === undefined ? undefined : JSON.stringify(koerper) });
    } catch (f) {
      throw fehlerMit("Der Dienst ist nicht erreichbar.", 0);
    }
    let daten = null;
    try { daten = await antwort.json(); } catch (f) { daten = null; }
    if (!antwort.ok) {
      const text = daten && typeof daten.fehler === "string" ? daten.fehler : "Das hat nicht geklappt (" + antwort.status + ").";
      throw fehlerMit(text, antwort.status);
    }
    return daten;
  }

  function ohneSicht() {
    $("sicht-als").value = "";
    $("wer").textContent = "";
    $("portfolio").replaceChildren();
    $("projekte").replaceChildren();
  }

  async function versuchen(tun) {
    melden("", false);
    try {
      await tun();
    } catch (f) {
      if (f.status === 401) {
        ohneSicht();
        melden($("sicht-als-feld").hidden ? f.message : OHNE_SICHT, true);
      } else {
        melden(f.message, true);
      }
    }
  }

  // --- Sicht als: nur in der Vorschau; ohne den Weg bleibt der Umschalter verborgen --------------
  async function personenLaden() {
    let personen;
    try {
      personen = await ruf("GET", "/vorschau/personen");
    } catch (f) {
      $("sicht-als-feld").hidden = true;
      return;
    }
    $("sicht-als").replaceChildren(el("option", { value: "", textContent: "bitte wählen", disabled: true }),
      ...personen.map((p) => el("option", { value: p.id,
        textContent: p.name + " – " + p.abteilung + ", " + (STUFE[p.stufe] || p.stufe) })));
  }

  $("sicht-als").addEventListener("change", () => versuchen(async () => {
    await ruf("POST", "/vorschau/sicht-als", { mitglied_id: $("sicht-als").value });
    await laden();
  }));

  $("portfolio").addEventListener("change", () => versuchen(portfolioLaden));

  // --- Laden ------------------------------------------------------------------------------------
  async function laden() {
    const ich = (await ruf("GET", "/v1/ich")).mitglied;
    $("sicht-als").value = ich.id;
    $("wer").textContent = "Du siehst die Seite als " + ich.name + " (" + ich.abteilung.name + ", "
      + (STUFE[ich.stufe] || ich.stufe) + ").";
    const abteilungen = await ruf("GET", "/v1/abteilungen");
    $("portfolio").replaceChildren(...abteilungen.map((a) => el("option", { value: a.id, textContent: a.name })));
    $("portfolio").value = ich.abteilung.id;
    await portfolioLaden();
  }

  async function portfolioLaden() {
    const abteilung = $("portfolio").value;
    if (!abteilung) {
      $("projekte").replaceChildren();
      return;
    }
    const daten = await ruf("GET", "/v1/portfolios/" + encodeURIComponent(abteilung));
    if (!daten.projekte.length) {
      $("projekte").replaceChildren(el("p", { className: "klein",
        textContent: daten.abteilung.name + " hat an keinem Projekt einen Anteil." }));
      return;
    }
    $("projekte").replaceChildren(...daten.projekte.map(karte));
  }

  // --- Eine Karte je Projekt --------------------------------------------------------------------
  function karte(p) {
    const gesamt = p.fortschritt;
    const kopf = el("div", { className: "kopfzeile" },
      el("a", { href: "/projekt?id=" + encodeURIComponent(p.id), textContent: p.name }),
      el("span", { className: "klein", textContent: STAND[p.stand] || p.stand }));
    if (p.termin) kopf.append(el("span", { className: "klein", textContent: "Termin " + datum(p.termin) }));
    kopf.append(el("span", { className: "gesamt", textContent: "gesamt " + gesamt.prozent + " %" }));
    if (gesamt.ungeplant.length) {
      kopf.append(el("span", { className: "ungeplant", textContent: "ohne " + gesamt.ungeplant.join(", ") }));
    }
    const balken = el("progress", { max: 100, value: gesamt.prozent, title: "gesamt " + gesamt.prozent + " %" });
    return el("article", { className: "karte" }, kopf, balken,
      el("table", null, el("tbody", null, ...p.anteile.map(anteilZeile))));
  }

  function anteilZeile(a) {
    const wert = a.geplant
      ? el("td", { className: "zahl", textContent: a.prozent + " %" })
      : el("td", { className: "zahl ungeplant", textContent: "nicht geplant" });
    return el("tr", { className: a.eigen ? "eigen" : "" },
      el("td", { textContent: a.abteilung.name }),
      wert,
      el("td", { className: "zahl klein", textContent: a.geplant ? a.erledigt_pt + " von " + a.gesamt_pt + " PT" : "" }),
      el("td", { className: "klein", textContent: a.zuletzt ? "zuletzt: " + zeit(a.zuletzt) : "" }),
      el("td", null, a.eigen ? el("span", { className: "marke", textContent: "unser Anteil" }) : ""));
  }

  versuchen(async () => {
    await personenLaden();
    await laden();
  });
})();

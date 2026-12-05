"use strict";
// Seite Projekt: Angaben, je Anteil die Arbeitspakete, Verlauf. Knoepfe und Formulare gibt es nur,
// wo der Dienst es mit darf_planen, darf_stand_setzen oder darf_fuehren erlaubt. Nach jeder
// Aenderung laedt die Seite neu. Alle Daten kommen nur ueber textContent und value in die Seite.
// Es gibt kein Feld fuer eine Prozentzahl: der Fortschritt wird nur angezeigt.
(function () {
  const $ = (id) => document.getElementById(id);
  const STUFE = { mitarbeit: "Mitarbeit", leitung: "Leitung", geschaeftsfuehrung: "Geschäftsführung" };
  const STAND = { vorhaben: "Vorhaben", in_pruefung: "in Prüfung", angenommen: "angenommen", laeuft: "läuft",
    abgeschlossen: "abgeschlossen", abgelehnt: "abgelehnt", zurueckgestellt: "zurückgestellt", ruht: "ruht",
    abgebrochen: "abgebrochen" };
  const PAKET = { offen: "offen", in_arbeit: "in Arbeit", erledigt: "erledigt" };
  const ART = { intern: "intern", extern: "extern" };
  const VERTRAG = { kein: "kein Vertrag", angebot: "Angebot", beauftragt: "beauftragt", unterschrieben: "unterschrieben" };
  const AENDERUNG = { anteil_angelegt: "Anteil angelegt", paket_angelegt: "Arbeitspaket angelegt",
    paket_stand: "Stand geändert", paket_aufwand: "Aufwand geändert" };
  const OHNE_SICHT = "Nicht angemeldet. Bitte im Portfolio unter „Sicht als“ eine Person wählen.";
  const zeitFormat = new Intl.DateTimeFormat("de-DE",
    { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const monatFormat = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" });
  const projektId = new URLSearchParams(window.location.search).get("id");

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
    if (text) $("meldung").scrollIntoView({ block: "nearest" });
  }

  function zeit(iso) {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : zeitFormat.format(d);
  }

  function datum(tag) {
    const teile = String(tag).split("-");
    return teile.length === 3 ? teile[2] + "." + teile[1] + "." + teile[0] : String(tag);
  }

  function monat(text) {
    const teile = String(text).split("-");
    const d = new Date(Number(teile[0]), Number(teile[1]) - 1, 1);
    return teile.length === 2 && !Number.isNaN(d.getTime()) ? monatFormat.format(d) : String(text);
  }

  function fehlerMit(text, status) {
    const f = new Error(text);
    f.status = status;
    return f;
  }

  function ganzeZahl(text) {
    const zahl = Number(String(text).trim());
    if (String(text).trim() === "" || !Number.isInteger(zahl)) {
      throw fehlerMit("Personentage bitte als ganze Zahl angeben.", 0);
    }
    return zahl;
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

  function leeren() {
    $("angaben").hidden = true;
    $("anteile").replaceChildren();
    $("beteiligen-teil").hidden = true;
    $("verlauf-teil").hidden = true;
  }

  async function versuchen(tun) {
    melden("", false);
    try {
      await tun();
    } catch (f) {
      if (f.status === 401) {
        $("wer").textContent = "";
        leeren();
        melden(OHNE_SICHT, true);
      } else {
        melden(f.message, true);
      }
    }
  }

  function knopf(text, klasse, tun) {
    const k = el("button", { type: "button", className: klasse, textContent: text });
    k.addEventListener("click", () => versuchen(tun));
    return k;
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function laden() {
    if (!projektId) {
      leeren();
      throw fehlerMit("Kein Projekt gewählt. Bitte im Portfolio ein Projekt öffnen.", 0);
    }
    const ich = (await ruf("GET", "/v1/ich")).mitglied;
    $("wer").textContent = "Sicht als " + ich.name + " (" + ich.abteilung.name + ", " + (STUFE[ich.stufe] || ich.stufe) + ").";
    const p = await ruf("GET", "/v1/projekte/" + encodeURIComponent(projektId));
    document.title = p.name + " – Projekt";
    $("name").textContent = p.name;
    angabenZeigen(p);
    $("anteile").replaceChildren(...p.anteile.map(anteilTeil));
    if (p.darf_fuehren) beteiligenVorbereiten(await ruf("GET", "/v1/abteilungen"), p.anteile);
    $("beteiligen-teil").hidden = !p.darf_fuehren;
    verlaufZeigen(p.verlauf);
  }

  function angabenZeigen(p) {
    const gesamt = p.fortschritt;
    let gesamtText = gesamt.prozent + " % (" + gesamt.erledigt_pt + " von " + gesamt.gesamt_pt + " PT erledigt)";
    if (gesamt.ungeplant.length) gesamtText += ", ohne " + gesamt.ungeplant.join(", ");
    const zeilen = [["Stand", STAND[p.stand] || p.stand], ["Art", ART[p.art] || p.art], ["Auftraggeber", p.auftraggeber]];
    if (p.art === "extern") zeilen.push(["Vertragsstand", VERTRAG[p.vertragsstand] || p.vertragsstand]);
    zeilen.push(["Projektleitung", p.projektleitung.name]);
    if (p.termin) zeilen.push(["Termin", datum(p.termin)]);
    zeilen.push(["Gesamt", gesamtText]);
    $("angaben").replaceChildren(...zeilen.flatMap(([begriff, wert]) =>
      [el("dt", { textContent: begriff }), el("dd", { textContent: wert })]));
    $("angaben").hidden = false;
  }

  // --- Ein Anteil mit seinen Arbeitspaketen -----------------------------------------------------
  function anteilTeil(a) {
    const titel = el("h2", { textContent: a.abteilung.name + " " });
    if (a.eigen) titel.append(el("span", { className: "marke", textContent: "unser Anteil" }));
    const stand = a.geplant ? a.prozent + " % · " + a.erledigt_pt + " von " + a.gesamt_pt + " PT erledigt" : "nicht geplant";
    let zeile = stand + " · " + monat(a.start_monat) + " bis " + monat(a.end_monat);
    if (a.zuletzt) zeile += " · zuletzt: " + zeit(a.zuletzt);
    const aendern = a.darf_stand_setzen || a.darf_planen;
    const kopf = el("tr", null, el("th", { textContent: "Arbeitspaket" }), el("th", { className: "zahl", textContent: "PT" }),
      el("th", { textContent: "Stand" }), el("th", { textContent: "erledigt von" }));
    if (aendern) kopf.append(el("th", { textContent: "Ändern" }));
    const zeilen = a.arbeitspakete.length
      ? a.arbeitspakete.map((paket) => paketZeile(a, paket))
      : [el("tr", null, el("td", { colSpan: aendern ? 5 : 4, className: "klein", textContent: "Noch keine Arbeitspakete." }))];
    const teil = el("section", { className: "anteil" }, titel,
      el("p", { className: a.geplant ? "klein" : "klein ungeplant", textContent: zeile }),
      el("table", null, el("thead", null, kopf), el("tbody", null, ...zeilen)));
    if (a.darf_planen) teil.append(paketFormular(a));
    return teil;
  }

  function paketZeile(a, paket) {
    const erledigt = paket.erledigt_von ? paket.erledigt_von + (paket.erledigt_am ? ", " + zeit(paket.erledigt_am) : "") : "";
    const zeile = el("tr", null, el("td", { textContent: paket.titel }),
      el("td", { className: "zahl", textContent: paket.aufwand_pt + " PT" }),
      el("td", { textContent: PAKET[paket.stand] || paket.stand }),
      el("td", { className: "klein", textContent: erledigt }));
    if (!(a.darf_stand_setzen || a.darf_planen)) return zeile;
    const zelle = el("td", { className: "knoepfe" });
    if (a.darf_stand_setzen) {
      for (const [wert, text] of Object.entries(PAKET)) {
        const k = knopf(text, "still", async () => {
          await ruf("PUT", "/v1/arbeitspakete/" + encodeURIComponent(paket.id) + "/stand", { stand: wert });
          await laden();
        });
        k.disabled = paket.stand === wert;
        zelle.append(k);
      }
    }
    if (a.darf_planen) {
      if (a.darf_stand_setzen) zelle.append(el("br"));
      const aufwand = el("input", { type: "number", min: 1, max: 5000, step: 1, value: String(paket.aufwand_pt),
        title: "Personentage" });
      zelle.append(aufwand, knopf("Aufwand ändern", "", async () => {
        await ruf("PUT", "/v1/arbeitspakete/" + encodeURIComponent(paket.id) + "/aufwand",
          { aufwand_pt: ganzeZahl(aufwand.value) });
        await laden();
      }));
    }
    zeile.append(zelle);
    return zeile;
  }

  function paketFormular(a) {
    const titel = el("input", { type: "text", maxLength: 200, required: true });
    const aufwand = el("input", { type: "number", min: 1, max: 5000, step: 1, required: true });
    const formular = el("form", { className: "reihe" },
      el("label", null, "Titel", titel), el("label", null, "Personentage", aufwand),
      el("button", { type: "submit", textContent: "Arbeitspaket anlegen" }));
    formular.addEventListener("submit", (ereignis) => {
      ereignis.preventDefault();
      versuchen(async () => {
        await ruf("POST", "/v1/anteile/" + encodeURIComponent(a.id) + "/arbeitspakete",
          { titel: titel.value, aufwand_pt: ganzeZahl(aufwand.value) });
        await laden();
      });
    });
    return formular;
  }

  // --- Abteilung beteiligen (nur die Projektleitung) --------------------------------------------
  function beteiligenVorbereiten(abteilungen, anteile) {
    const dabei = new Set(anteile.map((a) => a.abteilung.id));
    const frei = abteilungen.filter((ab) => !dabei.has(ab.id));
    const vorher = $("beteiligen-abteilung").value;
    $("beteiligen-abteilung").replaceChildren(...(frei.length
      ? frei.map((ab) => el("option", { value: ab.id, textContent: ab.name }))
      : [el("option", { value: "", textContent: "Alle Abteilungen sind schon beteiligt." })]));
    if (frei.some((ab) => ab.id === vorher)) $("beteiligen-abteilung").value = vorher;
    $("beteiligen-knopf").disabled = !frei.length;
  }

  $("beteiligen").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      await ruf("POST", "/v1/projekte/" + encodeURIComponent(projektId) + "/anteile",
        { abteilung_id: $("beteiligen-abteilung").value, start_monat: $("beteiligen-start").value,
          end_monat: $("beteiligen-ende").value });
      $("beteiligen").reset();
      await laden();
    });
  });

  // --- Verlauf, neuester oben (so liefert ihn der Dienst) ----------------------------------------
  function aenderung(e) {
    const art = AENDERUNG[e.art] || e.art;
    const trenner = e.neu.lastIndexOf(": ");
    if (e.art === "paket_stand" && trenner >= 0) {
      const neu = e.neu.slice(trenner + 2);
      return art + ": " + e.neu.slice(0, trenner) + ": " + (PAKET[e.alt] || e.alt) + " → " + (PAKET[neu] || neu);
    }
    if (e.art === "paket_aufwand" && trenner >= 0) {
      return art + ": " + e.neu.slice(0, trenner) + ": " + e.alt + " PT → " + e.neu.slice(trenner + 2);
    }
    return art + ": " + (e.alt ? e.alt + " → " : "") + e.neu;
  }

  function verlaufZeigen(verlauf) {
    $("verlauf").replaceChildren(...(verlauf.length
      ? verlauf.map((e) => el("tr", null, el("td", { className: "klein", textContent: zeit(e.zeit) }),
        el("td", { textContent: e.urheber }), el("td", { textContent: aenderung(e) })))
      : [el("tr", null, el("td", { colSpan: 3, className: "klein", textContent: "Noch keine Änderungen." }))]));
    $("verlauf-teil").hidden = false;
  }

  versuchen(laden);
})();

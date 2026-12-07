"use strict";
// Seite Projekt: Angaben, Bewertung mit Herkunft und Marken, der juengste Plan-Vorschlag des Agenten,
// je Anteil die Arbeitspakete, Verlauf. Knoepfe und Formulare gibt es nur, wo der Dienst es mit
// darf_planen, darf_stand_setzen, darf_beteiligen oder den darf_... des Vorschlags erlaubt. Nach jeder
// Aenderung laedt die Seite neu. Alle Daten kommen nur ueber textContent und value in die Seite. Es
// gibt kein Feld fuer eine Prozentzahl oder einen Rang: Fortschritt, Bewertung und Rang werden nur angezeigt.
(function () {
  const { $, el, zeit, datum, monat, fehlerMit, ganzeZahl, ruf, versuchen, knopf, laden, ichLaden,
    prozentText, empfehlungText, sichtDetails, planTeil, STAND } = window.gemeinsam;
  const PAKET = { offen: "offen", in_arbeit: "in Arbeit", erledigt: "erledigt" };
  const ART = { intern: "intern", extern: "extern" };
  const VERTRAG = { kein: "kein Vertrag", angebot: "Angebot", beauftragt: "beauftragt", unterschrieben: "unterschrieben" };
  const AENDERUNG = { anteil_angelegt: "Anteil angelegt", paket_angelegt: "Arbeitspaket angelegt",
    paket_stand: "Stand geändert", paket_aufwand: "Aufwand geändert", vorhaben_angelegt: "Vorhaben angelegt",
    angaben_geaendert: "Angaben geändert", beleg_angelegt: "Beleg angelegt", beleg_zurueckgezogen: "Beleg zurückgezogen",
    beleg_gesehen: "Beleg gesehen", einreichung_bestaetigt: "Einreichung bestätigt", bewertung: "Bewertung",
    bewertung_gescheitert: "Bewertung gescheitert", entscheidung: "Entscheidung", vorgezogen: "Vorgezogen",
    vorziehen_entfernt: "Marke „vorgezogen“ entfernt", aus_gespraech: "Aus dem Gespräch übernommen",
    plan_vorgeschlagen: "Plan vorgeschlagen", plan_gescheitert: "Plan-Vorschlag gescheitert",
    plan_anteil_bestaetigt: "Anteil am Plan bestätigt", plan_bestaetigt: "Plan bestätigt (Projektleitung)",
    plan_verworfen: "Plan verworfen", plan_gilt: "Plan gilt", vertrag: "Vertrag geändert", name: "Name geändert",
    termin: "Termin geändert", auftraggeber: "Auftraggeber geändert", projektleitung: "Neue Projektleitung",
    plan_ganz_aufgehoben: "Bestätigung des Plans aufgehoben, die neue Projektleitung bestätigt" };
  const MIT_STAND = new Set(["angaben_geaendert", "einreichung_bestaetigt", "entscheidung", "plan_gilt"]);
  // Nur das Wort: der Wert ist leer, wiederholt das Wort oder ist ein Grundwort des Dienstes.
  const NUR_WORT = new Set(["aus_gespraech", "plan_gescheitert", "plan_bestaetigt"]);
  const projektId = new URLSearchParams(window.location.search).get("id");

  function leeren() {
    $("angaben").hidden = true;
    $("bewertung-teil").hidden = true;
    $("plan-teil").hidden = true;
    $("plan").replaceChildren();
    $("anteile").replaceChildren();
    $("beteiligen-teil").hidden = true;
    $("verlauf-teil").hidden = true;
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    if (!projektId) {
      leeren();
      throw fehlerMit("Kein Projekt gewählt. Bitte im Portfolio ein Projekt öffnen.", 0);
    }
    const ich = await ichLaden();
    const p = await ruf("GET", "/v1/projekte/" + encodeURIComponent(projektId));
    document.title = p.name + " – Projekt";
    $("name").textContent = p.name;
    angabenZeigen(p);
    bewertungZeigen(p, ich);
    planZeigen(await ruf("GET", "/v1/projekte/" + encodeURIComponent(projektId) + "/plaene"));
    $("anteile").replaceChildren(...p.anteile.map(anteilTeil));
    // darf_beteiligen: Projektleitung und nicht vor dem Start (dann entstehen Anteile ueber den Plan).
    if (p.darf_beteiligen) beteiligenVorbereiten(await ruf("GET", "/v1/abteilungen"), p.anteile);
    $("beteiligen-teil").hidden = !p.darf_beteiligen;
    verlaufZeigen(p.verlauf);
  }

  function angabenZeigen(p) {
    const gesamt = p.fortschritt;
    let gesamtText = gesamt.prozent + " % (" + gesamt.erledigt_pt + " von " + gesamt.gesamt_pt + " PT erledigt)";
    if (gesamt.ungeplant.length) gesamtText += ", ohne " + gesamt.ungeplant.join(", ");
    const zeilen = [["Stand", STAND[p.stand] || p.stand], ["Art", ART[p.art] || p.art], ["Auftraggeber", p.auftraggeber]];
    if (p.art === "extern") zeilen.push(["Vertragsstand", VERTRAG[p.vertragsstand] || p.vertragsstand]);
    zeilen.push(["Projektleitung", p.projektleitung.name || "noch keine Projektleitung"]);
    if (p.termin) zeilen.push(["Termin", datum(p.termin)]);
    zeilen.push(["Gesamt", gesamtText]);
    $("angaben").replaceChildren(...zeilen.flatMap(([begriff, wert]) =>
      [el("dt", { textContent: begriff }), el("dd", { textContent: wert })]));
    $("angaben").hidden = false;
  }

  // --- Bewertung, Herkunft und Marken -----------------------------------------------------------
  function bewertungZeigen(p, ich) {
    const b = p.bewertung;
    const teile = [];
    if (b) {
      const kopf = [prozentText(b.prozent), empfehlungText(b.empfehlung), "bewertet am " + zeit(b.zeit)];
      if (p.rang !== null && p.rang !== undefined) kopf.push("Rang " + p.rang);
      teile.push(el("p", { className: "bewertung-kopf", textContent: kopf.join(" · ") }));
      if (!b.aktuell) {
        teile.push(el("p", { className: "ungeplant", textContent: "Die Angaben wurden seit dieser Bewertung geändert." }));
      }
      teile.push(...b.sichten.map((s) => sichtDetails(s, false)));
    } else {
      const kopf = ["Noch keine Bewertung."];
      if (p.rang !== null && p.rang !== undefined) kopf.push("Rang " + p.rang);
      teile.push(el("p", { className: "klein", textContent: kopf.join(" · ") }));
    }
    const von = p.eingereicht_von;
    const zeilen = [["Eingereicht von", von.name + " (" + von.abteilung + ")"], ["Profitiert", p.profiteure || "–"]];
    const herkunft = el("dl", { className: "angaben" }, ...zeilen.flatMap(([begriff, wert]) =>
      [el("dt", { textContent: begriff }), el("dd", { textContent: wert })]));
    if (p.vorgezogen) {
      herkunft.append(el("dt", { textContent: "Marke" }), el("dd", null,
        el("span", { className: "marke", textContent: "vorgezogen" }),
        " von " + p.vorgezogen.von + " am " + zeit(p.vorgezogen.am) + ". Grund: " + p.vorgezogen.grund));
    }
    if (p.ueberstimmt) {
      herkunft.append(el("dt", { textContent: "Marke" }), el("dd", null,
        el("span", { className: "marke warn", textContent: "unter der Schwelle angenommen" }),
        " von " + p.ueberstimmt.von + " am " + zeit(p.ueberstimmt.am) + ". Begründung: " + p.ueberstimmt.grund));
    }
    teile.push(herkunft);
    // Angaben und Belege stehen im Eingang; sehen darf sie, wer eingereicht hat, Leitung und Geschaeftsfuehrung.
    if (b && (ich.stufe !== "mitarbeit" || von.name === ich.name)) {
      teile.push(el("p", { className: "klein" }, el("a", { href: "/eingang?id=" + encodeURIComponent(p.id),
        textContent: "Angaben, Belege und alle Kriterien im Eingang" })));
    }
    $("bewertung").replaceChildren(...teile);
    $("bewertung-teil").hidden = false;
  }

  // --- Plan: der juengste Vorschlag (der Dienst liefert ihn zuerst) -----------------------------
  function planZeigen(plaene) {
    const juengster = plaene[0];
    if (!juengster) {
      $("plan").replaceChildren();
      $("plan-teil").hidden = true;
      return;
    }
    const teile = [planTeil(juengster, seiteLaden)];
    if (juengster.darf_verlangen) {
      teile.push(el("div", { className: "reihe" }, knopf("Neuen Vorschlag verlangen", "", async () => {
        await ruf("POST", "/v1/projekte/" + encodeURIComponent(projektId) + "/plaene", {});
        await seiteLaden();
      })));
    }
    $("plan").replaceChildren(...teile);
    $("plan-teil").hidden = false;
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
          await seiteLaden();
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
        await seiteLaden();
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
        await seiteLaden();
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
      await seiteLaden();
    });
  });

  // --- Verlauf, neuester oben (so liefert ihn der Dienst) ----------------------------------------
  function aenderung(e) {
    const art = AENDERUNG[e.art] || e.art;
    if (NUR_WORT.has(e.art)) return art;
    if (e.art === "plan_verworfen") return art + ". Grund: " + e.neu;
    const trenner = e.neu.lastIndexOf(": ");
    if (e.art === "paket_stand" && trenner >= 0) {
      const neu = e.neu.slice(trenner + 2);
      return art + ": " + e.neu.slice(0, trenner) + ": " + (PAKET[e.alt] || e.alt) + " → " + (PAKET[neu] || neu);
    }
    if (e.art === "paket_aufwand" && trenner >= 0) {
      return art + ": " + e.neu.slice(0, trenner) + ": " + e.alt + " PT → " + e.neu.slice(trenner + 2);
    }
    if (MIT_STAND.has(e.art)) {
      return art + ": " + (e.alt ? (STAND[e.alt] || e.alt) + " → " : "") + (STAND[e.neu] || e.neu);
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

  laden({ laden: seiteLaden, leeren });
})();

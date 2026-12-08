"use strict";
// Seite Projekt: Angaben, Vertrag, Bewertung mit Herkunft und Marken, der juengste Plan-Vorschlag des
// Agenten, je Anteil die Arbeitspakete, Angaben pflegen, Projektleitung benennen, Verlauf. Knoepfe und
// Formulare gibt es nur, wo der Dienst es mit darf_planen, darf_stand_setzen, darf_beteiligen, darf_vertrag,
// darf_pflegen, darf_projektleitung oder den darf_... des Vorschlags erlaubt. Nach jeder Aenderung laedt
// die Seite neu. Alle Daten kommen nur ueber textContent und value in die Seite. Es gibt kein Feld fuer
// eine Prozentzahl oder einen Rang: Fortschritt, Bewertung und Rang werden nur angezeigt.
//
// Der Dienst liefert nur die Felder, die die Person bei diesem Projekt sehen darf (felder.py). Was fehlt,
// zeigt die Seite nicht, auch nicht als leere Zeile oder als Hinweis, dass es etwas gaebe. Den Verweis auf
// den Vertrag (vertraulich) nennt nur diese Seite.
(function () {
  const { $, el, zeit, datum, monat, melden, fehlerMit, ganzeZahl, ruf, versuchen, knopf, laden, ichLaden,
    prozentText, empfehlungText, sichtDetails, planTeil, STAND, STUFE } = window.gemeinsam;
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
  const VERWEIS_GEAENDERT = " (Verweis geändert)"; // so haengt der Dienst es an den neuen Stand, nie den Wert
  const OHNE_VERWEIS = "Bitte einen Verweis angeben: die Nummer in der Abrechnung oder den Ort des Dokuments.";
  const NICHTS_GEAENDERT = "An den Angaben ändert sich nichts.";
  const OHNE_LEITUNG = "Bitte eine Person für die Projektleitung wählen.";
  const OHNE_BEGRUENDUNG = "Bitte eine Begründung angeben.";
  const projektId = new URLSearchParams(window.location.search).get("id");
  let aktuell = null; // das Projekt, wie der Dienst es zuletzt geliefert hat (fuer die Formulare)

  function leeren() {
    aktuell = null;
    $("angaben").hidden = true;
    $("angaben").replaceChildren();
    $("vertrag-teil").hidden = true;
    $("vertrag").replaceChildren();
    $("vertrag-verweis").value = "";
    $("bewertung-teil").hidden = true;
    $("bewertung").replaceChildren();
    $("plan-teil").hidden = true;
    $("plan").replaceChildren();
    $("anteile").replaceChildren();
    $("beteiligen-teil").hidden = true;
    $("pflege-teil").hidden = true;
    $("leitung-teil").hidden = true;
    $("verlauf-teil").hidden = true;
    $("verlauf").replaceChildren();
  }

  function pfad(ende) {
    return "/v1/projekte/" + encodeURIComponent(projektId) + (ende || "");
  }

  function hat(objekt, feld) {
    return Object.prototype.hasOwnProperty.call(objekt, feld);
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    if (!projektId) {
      leeren();
      throw fehlerMit("Kein Projekt gewählt. Bitte im Portfolio ein Projekt öffnen.", 0);
    }
    const ich = await ichLaden();
    const p = await ruf("GET", pfad());
    aktuell = p;
    document.title = p.name + " – Projekt";
    $("name").textContent = p.name;
    angabenZeigen(p);
    vertragZeigen(p);
    bewertungZeigen(p, ich);
    planZeigen(await ruf("GET", pfad("/plaene")));
    $("anteile").replaceChildren(...p.anteile.map(anteilTeil));
    // darf_beteiligen: Projektleitung und nicht vor dem Start (dann entstehen Anteile ueber den Plan).
    if (p.darf_beteiligen) beteiligenVorbereiten(await ruf("GET", "/v1/abteilungen"), p.anteile);
    $("beteiligen-teil").hidden = !p.darf_beteiligen;
    pflegeVorbereiten(p);
    if (p.darf_projektleitung) leitungVorbereiten(await ruf("GET", "/v1/mitglieder"), p);
    $("leitung-teil").hidden = !p.darf_projektleitung;
    verlaufZeigen(p);
  }

  function zeilenListe(zeilen) {
    return zeilen.flatMap(([begriff, wert]) => [el("dt", { textContent: begriff }), el("dd", { textContent: wert })]);
  }

  function angabenZeigen(p) {
    const gesamt = p.fortschritt;
    let gesamtText = gesamt.prozent + " %";
    if (hat(gesamt, "erledigt_pt") && hat(gesamt, "gesamt_pt")) {
      gesamtText += " (" + gesamt.erledigt_pt + " von " + gesamt.gesamt_pt + " PT erledigt)";
    }
    if (gesamt.ungeplant.length) gesamtText += ", ohne " + gesamt.ungeplant.join(", ");
    const zeilen = [["Stand", STAND[p.stand] || p.stand], ["Art", ART[p.art] || p.art]];
    if (hat(p, "auftraggeber")) zeilen.push(["Auftraggeber", p.auftraggeber]);
    zeilen.push(["Projektleitung", p.projektleitung.name || "noch keine Projektleitung"]);
    if (p.termin) zeilen.push(["Termin", datum(p.termin)]);
    zeilen.push(["Gesamt", gesamtText]);
    $("angaben").replaceChildren(...zeilenListe(zeilen));
    $("angaben").hidden = false;
  }

  // --- Vertrag: Stand und Verweis, sofern geliefert; setzen nur mit darf_vertrag -----------------
  // Einen Vertrag hat nur ein externes Projekt. Wer den Stand nicht sieht und ihn nicht setzen darf,
  // sieht den Block gar nicht.
  function vertragZeigen(p) {
    const zeilen = [];
    if (hat(p, "vertragsstand")) zeilen.push(["Stand", VERTRAG[p.vertragsstand] || p.vertragsstand]);
    if (hat(p, "vertrag_verweis") && p.vertrag_verweis) zeilen.push(["Verweis", p.vertrag_verweis]);
    $("vertrag").replaceChildren(...zeilenListe(zeilen));
    $("vertrag").hidden = !zeilen.length;
    $("vertrag-formular").hidden = !p.darf_vertrag;
    if (p.darf_vertrag) {
      $("vertrag-stand").value = hat(p, "vertragsstand") ? p.vertragsstand : "kein";
      $("vertrag-verweis").value = hat(p, "vertrag_verweis") && p.vertrag_verweis ? p.vertrag_verweis : "";
      verweisFreigeben();
    }
    $("vertrag-teil").hidden = p.art !== "extern" || !(zeilen.length || p.darf_vertrag);
  }

  // Ohne Vertrag gibt es keinen Verweis: das Feld ist dann leer und gesperrt.
  function verweisFreigeben() {
    const ohne = $("vertrag-stand").value === "kein";
    if (ohne) $("vertrag-verweis").value = "";
    $("vertrag-verweis").disabled = ohne;
    $("vertrag-verweis").required = !ohne;
  }

  $("vertrag-stand").addEventListener("change", verweisFreigeben);

  $("vertrag-formular").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const stand = $("vertrag-stand").value;
      const verweis = stand === "kein" ? "" : $("vertrag-verweis").value.trim();
      if (stand !== "kein" && !verweis) throw fehlerMit(OHNE_VERWEIS, 0);
      await ruf("POST", pfad("/vertrag"), { stand, verweis });
      await seiteLaden();
      melden("Vertrag gespeichert.", false);
    });
  });

  // --- Angaben pflegen (Projektleitung, ab der Annahme): nur was sich aendert, geht hinaus --------
  function pflegeVorbereiten(p) {
    $("pflege-teil").hidden = !p.darf_pflegen;
    if (!p.darf_pflegen) return;
    $("pflege-name").value = p.name;
    $("pflege-termin").value = p.termin || "";
    $("pflege-auftraggeber-feld").hidden = !hat(p, "auftraggeber");
    $("pflege-auftraggeber").value = hat(p, "auftraggeber") ? p.auftraggeber || "" : "";
  }

  $("pflege").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const p = aktuell;
      if (!p) return;
      const aenderung = {};
      const name = $("pflege-name").value.trim();
      if (name !== p.name) aenderung.name = name;
      const termin = $("pflege-termin").value;
      if (termin !== (p.termin || "")) aenderung.termin = termin ? termin : "leer";
      if (hat(p, "auftraggeber")) {
        const auftraggeber = $("pflege-auftraggeber").value.trim();
        if (auftraggeber !== (p.auftraggeber || "")) aenderung.auftraggeber = auftraggeber;
      }
      if (!Object.keys(aenderung).length) throw fehlerMit(NICHTS_GEAENDERT, 0);
      await ruf("POST", pfad("/angaben"), aenderung);
      await seiteLaden();
      melden("Angaben gespeichert.", false);
    });
  });

  // --- Projektleitung benennen (Geschaeftsfuehrung, ab der Annahme), immer mit Begruendung -------
  function leitungVorbereiten(mitglieder, p) {
    const vorher = $("leitung-mitglied").value;
    const andere = mitglieder.filter((m) => m.id !== p.projektleitung.id);
    $("leitung-mitglied").replaceChildren(el("option", { value: "", textContent: "bitte wählen" }),
      ...andere.map((m) => el("option", { value: m.id,
        textContent: m.name + " – " + m.abteilung.name + ", " + (STUFE[m.stufe] || m.stufe) })));
    if (andere.some((m) => m.id === vorher)) $("leitung-mitglied").value = vorher;
  }

  $("leitung").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const mitglied = $("leitung-mitglied").value;
      const begruendung = $("leitung-begruendung").value.trim();
      if (!mitglied) throw fehlerMit(OHNE_LEITUNG, 0);
      if (!begruendung) throw fehlerMit(OHNE_BEGRUENDUNG, 0);
      await ruf("POST", pfad("/projektleitung"), { mitglied_id: mitglied, begruendung });
      $("leitung").reset();
      await seiteLaden();
      melden("Die neue Projektleitung ist benannt.", false);
    });
  });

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
      if (b.sichten) teile.push(...b.sichten.map((s) => sichtDetails(s, false)));
    } else {
      const kopf = ["Noch keine Bewertung."];
      if (p.rang !== null && p.rang !== undefined) kopf.push("Rang " + p.rang);
      teile.push(el("p", { className: "klein", textContent: kopf.join(" · ") }));
    }
    const von = p.eingereicht_von;
    const zeilen = [["Eingereicht von", von.name + " (" + von.abteilung + ")"]];
    if (hat(p, "profiteure")) zeilen.push(["Profitiert", p.profiteure || "–"]);
    const herkunft = el("dl", { className: "angaben" }, ...zeilenListe(zeilen));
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
        await ruf("POST", pfad("/plaene"), {});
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
    let stand = a.geplant ? a.prozent + " %" : "nicht geplant";
    if (a.geplant && hat(a, "erledigt_pt") && hat(a, "gesamt_pt")) {
      stand += " · " + a.erledigt_pt + " von " + a.gesamt_pt + " PT erledigt";
    }
    let zeile = stand + " · " + monat(a.start_monat) + " bis " + monat(a.end_monat);
    if (a.zuletzt) zeile += " · zuletzt: " + zeit(a.zuletzt);
    const absatz = el("p", { className: a.geplant ? "klein" : "klein ungeplant", textContent: zeile });
    // Die Arbeitspakete sieht nur, wer beteiligt ist; sonst bleibt es bei Stand und Monaten.
    if (!hat(a, "arbeitspakete")) return el("section", { className: "anteil" }, titel, absatz);
    const aendern = a.darf_stand_setzen || a.darf_planen;
    const kopf = el("tr", null, el("th", { textContent: "Arbeitspaket" }), el("th", { className: "zahl", textContent: "PT" }),
      el("th", { textContent: "Stand" }), el("th", { textContent: "erledigt von" }));
    if (aendern) kopf.append(el("th", { textContent: "Ändern" }));
    const zeilen = a.arbeitspakete.length
      ? a.arbeitspakete.map((paket) => paketZeile(a, paket))
      : [el("tr", null, el("td", { colSpan: aendern ? 5 : 4, className: "klein", textContent: "Noch keine Arbeitspakete." }))];
    const teil = el("section", { className: "anteil" }, titel, absatz,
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
      await ruf("POST", pfad("/anteile"),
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
    // Ein weggenommener (oder erster) Termin ist ein leerer Text.
    if (e.art === "termin") return art + ": " + terminText(e.alt) + " → " + terminText(e.neu);
    if (e.art === "vertrag") return art + ": " + vertragText(e.alt) + " → " + vertragText(e.neu);
    if (e.art === "projektleitung") {
      const teilung = e.neu.indexOf(": ");
      const neu = teilung >= 0 ? e.neu.slice(0, teilung) : e.neu;
      let text = art + ": " + neu + (e.alt ? " (bisher " + e.alt + ")" : "");
      if (teilung >= 0) text += ". Begründung: " + e.neu.slice(teilung + 2);
      return text;
    }
    return art + ": " + (e.alt ? e.alt + " → " : "") + e.neu;
  }

  function terminText(wert) {
    return wert ? datum(wert) : "kein Termin";
  }

  // Der Stand als Wort; "(Verweis geändert)" bleibt stehen, einen Wert des Verweises gibt es im Verlauf nie.
  function vertragText(wert) {
    const text = String(wert || "kein");
    const mitVerweis = text.endsWith(VERWEIS_GEAENDERT);
    const stand = mitVerweis ? text.slice(0, -VERWEIS_GEAENDERT.length) : text;
    return (VERTRAG[stand] || stand) + (mitVerweis ? VERWEIS_GEAENDERT : "");
  }

  // Den Verlauf sieht nur, wer beteiligt ist; ohne ihn fehlt der ganze Abschnitt.
  function verlaufZeigen(p) {
    if (!hat(p, "verlauf")) {
      $("verlauf").replaceChildren();
      $("verlauf-teil").hidden = true;
      return;
    }
    const verlauf = p.verlauf;
    $("verlauf").replaceChildren(...(verlauf.length
      ? verlauf.map((e) => el("tr", null, el("td", { className: "klein", textContent: zeit(e.zeit) }),
        el("td", { textContent: e.urheber }), el("td", { textContent: aenderung(e) })))
      : [el("tr", null, el("td", { colSpan: 3, className: "klein", textContent: "Noch keine Änderungen." }))]));
    $("verlauf-teil").hidden = false;
  }

  laden({ laden: seiteLaden, leeren });
})();

"use strict";
// Seite Rangfolge: die angenommenen und laufenden Projekte in der Reihenfolge, die der Dienst rechnet,
// mit Herkunft und Marken; darunter die Auslastung je Abteilung und Monat. Vorziehen und Marke
// entfernen nur mit `darf_vorziehen` und immer mit Grund; Kapazitaet pflegen nur mit `darf_pflegen`.
// Rang und Bewertung werden nur angezeigt: es gibt kein Feld dafuer. Eine Zelle sagt in Worten, ob
// sie überbucht oder nicht gepflegt ist, nicht nur mit Farbe. Alle Daten kommen nur als Text in die Seite.
(function () {
  const { $, el, zeit, monat, melden, fehlerMit, ganzeZahl, ruf, versuchen, knopf, laden, ichLaden,
    prozentText, STAND } = window.gemeinsam;
  const monatKurz = new Intl.DateTimeFormat("de-DE", { month: "short", year: "2-digit" });

  function leeren() {
    $("rangfolge-teil").hidden = true;
    $("auslastung-teil").hidden = true;
    $("rangfolge").replaceChildren();
    $("auslastung").replaceChildren();
  }

  function kurzerMonat(text) {
    const teile = String(text).split("-");
    const d = new Date(Number(teile[0]), Number(teile[1]) - 1, 1);
    return teile.length === 2 && !Number.isNaN(d.getTime()) ? monatKurz.format(d) : String(text);
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    await ichLaden();
    const daten = await ruf("GET", "/v1/rangfolge");
    rangfolgeZeigen(daten.projekte);
    auslastungZeigen(daten.monate, daten.auslastung);
  }

  // --- Rangfolge --------------------------------------------------------------------------------
  function rangfolgeZeigen(projekte) {
    const aendern = projekte.some((z) => z.darf_vorziehen);
    const kopf = el("tr", null, el("th", { className: "zahl", textContent: "Rang" }), el("th", { textContent: "Projekt" }),
      el("th", { textContent: "Stand" }), el("th", { className: "zahl", textContent: "Bewertung" }),
      el("th", { textContent: "Herkunft" }), el("th", { textContent: "Marken" }));
    if (aendern) kopf.append(el("th", { textContent: "Vorziehen" }));
    $("rangfolge-kopf").replaceChildren(kopf);
    $("rangfolge").replaceChildren(...(projekte.length ? projekte.map((z) => rangZeile(z, aendern))
      : [el("tr", null, el("td", { colSpan: 6, className: "klein", textContent: "Noch kein Projekt in der Rangfolge." }))]));
    $("rangfolge-teil").hidden = false;
  }

  function rangZeile(z, aendern) {
    const herkunft = el("td", null, el("div", { textContent: "eingereicht von " + z.eingereicht_von.name
      + " (" + z.eingereicht_von.abteilung + ")" }));
    if (z.profiteure) herkunft.append(el("div", { className: "klein", textContent: "profitiert: " + z.profiteure }));
    const marken = el("td");
    if (z.vorgezogen) {
      marken.append(el("div", null, el("span", { className: "marke", textContent: "vorgezogen" }),
        " von " + z.vorgezogen.von + " am " + zeit(z.vorgezogen.am) + ". Grund: " + z.vorgezogen.grund));
    }
    if (z.ueberstimmt) {
      marken.append(el("div", null, el("span", { className: "marke warn", textContent: "unter der Schwelle angenommen" }),
        " von " + z.ueberstimmt.von + ". Begründung: " + z.ueberstimmt.grund));
    }
    const zeile = el("tr", null, el("td", { className: "zahl", textContent: String(z.rang) }),
      el("td", null, el("a", { href: "/projekt?id=" + encodeURIComponent(z.id), textContent: z.name })),
      el("td", { textContent: STAND[z.stand] || z.stand }),
      el("td", { className: "zahl", textContent: prozentText(z.prozent) }),
      herkunft, marken);
    if (aendern) zeile.append(el("td", null, z.darf_vorziehen ? vorziehenFormular(z) : ""));
    return zeile;
  }

  // Vorziehen oder die Marke entfernen, beides nur mit Grund.
  function vorziehenFormular(z) {
    const entfernen = Boolean(z.vorgezogen);
    const grund = el("input", { type: "text", maxLength: 1000, required: true });
    const formular = el("form", { className: "reihe" }, el("label", null, "Grund (Pflicht)", grund),
      el("button", { type: "submit", className: entfernen ? "still" : "", textContent: entfernen ? "Marke entfernen" : "Vorziehen" }));
    formular.addEventListener("submit", (ereignis) => {
      ereignis.preventDefault();
      versuchen(async () => {
        if (!grund.value.trim()) throw fehlerMit("Bitte einen Grund angeben.", 0);
        await ruf("POST", "/v1/projekte/" + encodeURIComponent(z.id) + (entfernen ? "/vorziehen/entfernen" : "/vorziehen"),
          { grund: grund.value });
        await seiteLaden();
      });
    });
    return formular;
  }

  // --- Auslastung -------------------------------------------------------------------------------
  function auslastungZeigen(monate, auslastung) {
    $("auslastung-kopf").replaceChildren(el("tr", null, el("th", { textContent: "Abteilung" }),
      ...monate.map((m) => el("th", { className: "zahl", textContent: kurzerMonat(m), title: monat(m) }))));
    $("auslastung").replaceChildren(...auslastung.map((a) => el("tr", null, el("th", { textContent: a.abteilung.name }),
      ...a.monate.map((z) => zelle(a.abteilung, z, a.darf_pflegen)))));
    $("auslastung-teil").hidden = false;
  }

  // Eine Zelle: „Last / Kapazitaet“. Ohne Kapazitaet und ohne Last bleibt sie leer und ist nicht markiert.
  function zelle(abteilung, z, pflegen) {
    let klasse = "zelle";
    if (z.ueberbucht) klasse += " ueberbucht";
    if (z.ungepflegt) klasse += " ungepflegt";
    const td = el("td", { className: klasse, title: abteilung.name + ", " + monat(z.monat) });
    if (z.kapazitaet !== null) td.append(el("div", { textContent: z.last + " / " + z.kapazitaet }));
    else if (z.last) td.append(el("div", { textContent: z.last + " / –" }));
    if (z.ueberbucht) td.append(el("div", { className: "wort", textContent: "überbucht" }));
    if (z.ungepflegt) td.append(el("div", { className: "wort", textContent: "nicht gepflegt" }));
    if (pflegen) {
      const tage = el("input", { type: "number", min: 0, max: 2000, step: 1,
        value: z.kapazitaet === null ? "" : String(z.kapazitaet), title: "Kapazität in Personentagen" });
      td.append(el("div", { className: "pflegen" }, tage, knopf("Speichern", "still", async () => {
        await ruf("PUT", "/v1/kapazitaet", { abteilung_id: abteilung.id, monat: z.monat, tage: ganzeZahl(tage.value) });
        await seiteLaden();
        melden("Kapazität für " + abteilung.name + ", " + monat(z.monat) + " gespeichert.", false);
      })));
    }
    return td;
  }

  laden({ laden: seiteLaden, leeren });
})();

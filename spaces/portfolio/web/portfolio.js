"use strict";
// Seite Portfolio: die Projekte, an denen eine Abteilung einen Anteil hat, je Projekt eine Karte mit
// Rang, Bewertung und Marken. Alle Daten kommen nur ueber textContent und value in die Seite, nie als
// HTML. Fortschritt, Rang und Bewertung werden nur angezeigt; der Dienst rechnet sie.
(function () {
  const { $, el, zeit, datum, ruf, versuchen, laden, ichLaden, STAND } = window.gemeinsam;

  function leeren() {
    $("portfolio").replaceChildren();
    $("projekte").replaceChildren();
  }

  $("portfolio").addEventListener("change", () => versuchen(portfolioLaden));

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    const ich = await ichLaden();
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
  function rangUndBewertung(p) {
    const teile = [];
    if (p.rang !== null && p.rang !== undefined) teile.push("Rang " + p.rang);
    if (p.prozent_bewertung !== null && p.prozent_bewertung !== undefined) {
      teile.push("Bewertung " + p.prozent_bewertung + " %");
    }
    return teile.join(" · ");
  }

  function karte(p) {
    const gesamt = p.fortschritt;
    const kopf = el("div", { className: "kopfzeile" },
      el("a", { href: "/projekt?id=" + encodeURIComponent(p.id), textContent: p.name }),
      el("span", { className: "klein stand", textContent: STAND[p.stand] || p.stand }));
    if (p.termin) kopf.append(el("span", { className: "klein", textContent: "Termin " + datum(p.termin) }));
    const rang = rangUndBewertung(p);
    if (rang) kopf.append(el("span", { className: "rang", textContent: rang }));
    if (p.vorgezogen) {
      kopf.append(el("span", { className: "marke", textContent: "vorgezogen",
        title: "von " + p.vorgezogen.von + " am " + zeit(p.vorgezogen.am) + ": " + p.vorgezogen.grund }));
    }
    if (p.ueberstimmt) {
      kopf.append(el("span", { className: "marke warn", textContent: "unter der Schwelle angenommen",
        title: "von " + p.ueberstimmt.von + ": " + p.ueberstimmt.grund }));
    }
    kopf.append(el("span", { className: "gesamt", textContent: "gesamt " + gesamt.prozent + " %" }));
    if (gesamt.ungeplant.length) {
      kopf.append(el("span", { className: "ungeplant", textContent: "ohne " + gesamt.ungeplant.join(", ") }));
    }
    const balken = el("progress", { max: 100, value: gesamt.prozent, title: "gesamt " + gesamt.prozent + " %" });
    return el("article", { className: "karte" }, kopf, balken,
      el("table", null, el("tbody", null, ...p.anteile.map(anteilZeile))));
  }

  // Personentage je Anteil sieht nur, wer beteiligt ist; ohne sie bleibt die Zelle leer wie bei „nicht geplant“.
  function anteilZeile(a) {
    const wert = a.geplant
      ? el("td", { className: "zahl", textContent: a.prozent + " %" })
      : el("td", { className: "zahl ungeplant", textContent: "nicht geplant" });
    const tage = a.geplant && "erledigt_pt" in a && "gesamt_pt" in a ? a.erledigt_pt + " von " + a.gesamt_pt + " PT" : "";
    return el("tr", { className: a.eigen ? "eigen" : "" },
      el("td", { textContent: a.abteilung.name }),
      wert,
      el("td", { className: "zahl klein", textContent: tage }),
      el("td", { className: "klein", textContent: a.zuletzt ? "zuletzt: " + zeit(a.zuletzt) : "" }),
      el("td", null, a.eigen ? el("span", { className: "marke", textContent: "unser Anteil" }) : ""));
  }

  laden({ laden: seiteLaden, leeren });
})();

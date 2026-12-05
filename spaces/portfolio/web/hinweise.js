"use strict";
// Seite Hinweise: was auf mich wartet (offene Plan-Vorschlaege, bei denen ich jetzt bestaetigen kann)
// und was gescheitert ist (Bewertung oder Plan, als fester Satz des Dienstes). Welche Knoepfe es gibt,
// sagt der Dienst mit darf_...; den Vorschlag zeigt planTeil aus gemeinsam.js. Alle Daten kommen nur
// ueber textContent in die Seite.
(function () {
  const { $, el, zeit, ruf, laden, ichLaden, planTeil } = window.gemeinsam;

  function leeren() {
    $("plaene-teil").hidden = true;
    $("gescheitert-teil").hidden = true;
    $("plaene").replaceChildren();
    $("gescheitert").replaceChildren();
  }

  function zumProjekt(projekt) {
    return el("a", { href: "/projekt?id=" + encodeURIComponent(projekt.id), textContent: projekt.name });
  }

  async function seiteLaden() {
    await ichLaden();
    const h = await ruf("GET", "/v1/hinweise");
    $("plaene").replaceChildren(...(h.plaene.length
      ? h.plaene.map((p) => el("article", { className: "karte" },
        el("div", { className: "kopfzeile" }, zumProjekt(p.projekt)), planTeil(p, seiteLaden)))
      : [el("p", { className: "klein", textContent: "Gerade wartet nichts auf dich." })]));
    $("plaene-teil").hidden = false;
    $("gescheitert").replaceChildren(...(h.gescheitert.length
      ? h.gescheitert.map((g) => el("li", null, zumProjekt(g.projekt),
        ": " + g.was + ", gescheitert am " + zeit(g.am) + ". " + g.grund_satz))
      : [el("li", { className: "klein", textContent: "Nichts ist gescheitert." })]));
    $("gescheitert-teil").hidden = false;
  }

  laden({ laden: seiteLaden, leeren });
})();

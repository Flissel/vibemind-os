"use strict";
// Seite Verwaltung, nur fuer die Geschaeftsfuehrung: Anwaerter einordnen oder ablehnen, die Einordnung
// der Mitglieder aendern, Abteilungen anlegen und umbenennen, Ziele anlegen und beenden; dazu das
// Protokoll der Zugriffe auf vertrauliche Felder und der Verlauf der Organisation. Ablehnen und Beenden
// nur mit Grund. Nach jeder Aenderung laedt die Seite neu. Alle Daten kommen nur ueber textContent und
// value in die Seite. Ob jemand darf, entscheidet der Dienst; die Seite fragt erst gar nicht, wenn
// /v1/ich keine Geschaeftsfuehrung meldet.
(function () {
  const { $, el, zeit, melden, fehlerMit, ruf, versuchen, knopf, laden, ichLaden, STUFE } = window.gemeinsam;
  const NUR_GESCHAEFTSFUEHRUNG = "Die Verwaltung ist Sache der Geschäftsführung.";
  const OHNE_GRUND = "Bitte einen Grund angeben.";
  const OHNE_NAME = "Bitte einen Namen angeben.";
  const OHNE_TEXT = "Bitte den Text des Ziels angeben.";
  const ORG_AENDERUNG = { abteilung_angelegt: "Abteilung angelegt", abteilung_umbenannt: "Abteilung umbenannt",
    ziel_angelegt: "Ziel angelegt", ziel_beendet: "Ziel beendet", anwaerter_gemeldet: "Neue Person gemeldet",
    eingeordnet: "Eingeordnet", anwaerter_abgelehnt: "Anwärter abgelehnt", einordnung_geaendert: "Einordnung geändert",
    erste_geschaeftsfuehrung: "Erste Geschäftsführung angelegt" };
  // alt ist der Gegenstand, neu der Grund
  const MIT_GRUND = new Set(["ziel_beendet", "anwaerter_abgelehnt"]);
  // "<Name>: <Abteilung>, <Stufe>": die Stufe wird ein Wort
  const MIT_EINORDNUNG = new Set(["eingeordnet", "einordnung_geaendert"]);
  const TEILE = ["anwaerter-teil", "mitglieder-teil", "abteilungen-teil", "ziele-teil", "zugriffe-teil",
    "org-verlauf-teil"];
  const LISTEN = ["anwaerter", "mitglieder", "abteilungen", "ziele", "zugriffe", "org-verlauf"];

  function leeren() {
    for (const kennung of TEILE) $(kennung).hidden = true;
    for (const kennung of LISTEN) $(kennung).replaceChildren();
  }

  function pfad(anfang, kennung, ende) {
    return anfang + encodeURIComponent(kennung) + ende;
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    const ich = await ichLaden();
    if (ich.stufe !== "geschaeftsfuehrung") {
      leeren();
      throw fehlerMit(NUR_GESCHAEFTSFUEHRUNG, 0);
    }
    const [anwaerter, mitglieder, abteilungen, ziele, zugriffe, verlauf] = await Promise.all([
      ruf("GET", "/v1/anwaerter"), ruf("GET", "/v1/mitglieder"), ruf("GET", "/v1/abteilungen"),
      ruf("GET", "/v1/ziele"), ruf("GET", "/v1/zugriffe"), ruf("GET", "/v1/verwaltung/verlauf")]);
    anwaerterZeigen(anwaerter, abteilungen);
    mitgliederZeigen(mitglieder, abteilungen, ich);
    abteilungenZeigen(abteilungen);
    zieleZeigen(ziele);
    zugriffeZeigen(zugriffe);
    verlaufZeigen(verlauf);
    for (const kennung of TEILE) $(kennung).hidden = false;
  }

  // Laedt neu und sagt danach, was geschehen ist.
  async function danach(satz) {
    await seiteLaden();
    melden(satz, false);
  }

  function leereZeile(spalten, text) {
    return el("tr", null, el("td", { colSpan: spalten, className: "klein", textContent: text }));
  }

  function abteilungWahl(abteilungen, gewaehlt) {
    const wahl = el("select", { title: "Abteilung" },
      ...abteilungen.map((a) => el("option", { value: a.id, textContent: a.name })));
    if (gewaehlt) wahl.value = gewaehlt;
    return wahl;
  }

  function stufeWahl(gewaehlt) {
    const wahl = el("select", { title: "Stufe" },
      ...Object.entries(STUFE).map(([wert, text]) => el("option", { value: wert, textContent: text })));
    wahl.value = gewaehlt;
    return wahl;
  }

  // --- Anwaerter: einordnen (Abteilung, Stufe) oder ablehnen (mit Grund) -------------------------
  function anwaerterZeigen(anwaerter, abteilungen) {
    if (!anwaerter.length) {
      $("anwaerter").replaceChildren(el("p", { className: "klein", textContent: "Gerade wartet niemand." }));
      return;
    }
    $("anwaerter").replaceChildren(...anwaerter.map((a) => {
      const abteilung = abteilungWahl(abteilungen, null);
      const stufe = stufeWahl("mitarbeit");
      const grund = el("input", { type: "text", maxLength: 1000 });
      return el("article", { className: "karte" },
        el("div", { className: "kopfzeile" }, el("strong", { textContent: a.name }),
          el("span", { className: "klein", textContent: "gemeldet am " + zeit(a.gemeldet_am) }),
          el("span", { className: "klein", textContent: "Anmeldung " + a.zugang_kennung })),
        el("div", { className: "reihe" }, el("label", null, "Abteilung", abteilung), el("label", null, "Stufe", stufe),
          knopf("Einordnen", "", async () => {
            await ruf("POST", pfad("/v1/anwaerter/", a.id, "/einordnen"),
              { abteilung_id: abteilung.value, stufe: stufe.value });
            await danach(a.name + " ist eingeordnet.");
          })),
        el("div", { className: "reihe" }, el("label", { className: "breit" }, "Grund (Pflicht beim Ablehnen)", grund),
          knopf("Ablehnen", "warn", async () => {
            if (!grund.value.trim()) throw fehlerMit(OHNE_GRUND, 0);
            await ruf("POST", pfad("/v1/anwaerter/", a.id, "/ablehnen"), { grund: grund.value.trim() });
            await danach(a.name + " ist abgelehnt.");
          })));
    }));
  }

  // --- Mitglieder: Einordnung aendern ------------------------------------------------------------
  function mitgliederZeigen(mitglieder, abteilungen, ich) {
    $("mitglieder").replaceChildren(...(mitglieder.length ? mitglieder.map((m) => {
      const abteilung = abteilungWahl(abteilungen, m.abteilung.id);
      const stufe = stufeWahl(m.stufe);
      return el("tr", null, el("td", { textContent: m.name + (m.id === ich.id ? " (du)" : "") }),
        el("td", { textContent: m.abteilung.name }), el("td", { textContent: STUFE[m.stufe] || m.stufe }),
        el("td", { className: "knoepfe" }, abteilung, stufe, knopf("Ändern", "still", async () => {
          if (abteilung.value === m.abteilung.id && stufe.value === m.stufe) {
            throw fehlerMit("Abteilung und Stufe sind unverändert.", 0);
          }
          await ruf("POST", pfad("/v1/mitglieder/", m.id, "/einordnung"),
            { abteilung_id: abteilung.value, stufe: stufe.value });
          await danach("Die Einordnung von " + m.name + " ist geändert.");
        })));
    }) : [leereZeile(4, "Noch keine Mitglieder.")]));
  }

  // --- Abteilungen: anlegen, umbenennen ----------------------------------------------------------
  function abteilungenZeigen(abteilungen) {
    $("abteilungen").replaceChildren(...(abteilungen.length ? abteilungen.map((a) => {
      const name = el("input", { type: "text", maxLength: 80, value: a.name, title: "Neuer Name" });
      return el("tr", null, el("td", { textContent: a.name }),
        el("td", { className: "knoepfe" }, name, knopf("Umbenennen", "still", async () => {
          const neu = name.value.trim();
          if (!neu) throw fehlerMit(OHNE_NAME, 0);
          if (neu === a.name) throw fehlerMit("Der Name ist unverändert.", 0);
          await ruf("POST", pfad("/v1/abteilungen/", a.id, "/name"), { name: neu });
          await danach("Die Abteilung heißt jetzt " + neu + ".");
        })));
    }) : [leereZeile(2, "Noch keine Abteilungen.")]));
  }

  $("abteilung-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const name = $("abteilung-name").value.trim();
      if (!name) throw fehlerMit(OHNE_NAME, 0);
      await ruf("POST", "/v1/abteilungen", { name });
      $("abteilung-neu").reset();
      await danach("Die Abteilung " + name + " ist angelegt.");
    });
  });

  // --- Ziele: anlegen, beenden (mit Grund) -------------------------------------------------------
  function zieleZeigen(ziele) {
    $("ziele").replaceChildren(...(ziele.length ? ziele.map((z) => {
      const zeile = el("tr", { className: z.beendet ? "beendet" : "" }, el("td", { textContent: z.text }),
        el("td", { className: "klein", textContent: z.beendet ? "beendet am " + zeit(z.beendet_am) : "gilt" }));
      if (z.beendet) {
        zeile.append(el("td"));
        return zeile;
      }
      const grund = el("input", { type: "text", maxLength: 1000, title: "Grund (Pflicht)", placeholder: "Grund" });
      zeile.append(el("td", { className: "knoepfe" }, grund, knopf("Beenden", "still", async () => {
        if (!grund.value.trim()) throw fehlerMit(OHNE_GRUND, 0);
        await ruf("POST", pfad("/v1/ziele/", z.id, "/beenden"), { grund: grund.value.trim() });
        await danach("Das Ziel ist beendet.");
      })));
      return zeile;
    }) : [leereZeile(3, "Noch keine Ziele.")]));
  }

  $("ziel-neu").addEventListener("submit", (ereignis) => {
    ereignis.preventDefault();
    versuchen(async () => {
      const text = $("ziel-text").value.trim();
      if (!text) throw fehlerMit(OHNE_TEXT, 0);
      await ruf("POST", "/v1/ziele", { text });
      $("ziel-neu").reset();
      await danach("Das Ziel ist angelegt.");
    });
  });

  // --- Protokoll der Zugriffe: das Feld und der Weg, nie ein Wert --------------------------------
  function zugriffeZeigen(zugriffe) {
    $("zugriffe").replaceChildren(...(zugriffe.length ? zugriffe.map((z) => el("tr", null,
      el("td", { className: "klein", textContent: zeit(z.zeit) }), el("td", { textContent: z.wer.name }),
      el("td", null, el("a", { href: "/projekt?id=" + encodeURIComponent(z.projekt.id), textContent: z.projekt.name })),
      el("td", { className: "code", textContent: z.feld }), el("td", { className: "code", textContent: z.weg })))
      : [leereZeile(5, "Noch kein Zugriff.")]));
  }

  // --- Verlauf der Organisation, neuester oben (so liefert ihn der Dienst) -----------------------
  function stufeAlsWort(text) {
    const trenner = text.lastIndexOf(", ");
    const stufe = trenner >= 0 ? text.slice(trenner + 2) : "";
    return STUFE[stufe] ? text.slice(0, trenner + 2) + STUFE[stufe] : text;
  }

  function orgAenderung(e) {
    const art = ORG_AENDERUNG[e.art] || e.art;
    if (MIT_GRUND.has(e.art)) return art + ": " + e.alt + ". Grund: " + e.neu;
    if (MIT_EINORDNUNG.has(e.art)) {
      return art + ": " + (e.alt ? stufeAlsWort(e.alt) + " → " : "") + stufeAlsWort(e.neu);
    }
    return art + ": " + (e.alt ? e.alt + " → " : "") + e.neu;
  }

  function verlaufZeigen(verlauf) {
    $("org-verlauf").replaceChildren(...(verlauf.length ? verlauf.map((e) => el("tr", null,
      el("td", { className: "klein", textContent: zeit(e.zeit) }), el("td", { textContent: e.urheber.name }),
      el("td", { textContent: orgAenderung(e) })))
      : [leereZeile(3, "Noch keine Änderungen.")]));
  }

  laden({ laden: seiteLaden, leeren });
})();

"use strict";
// Seite Eingang: oben das Gespraech mit dem Agenten (gespraech.js, mit <vm-chat>), darunter die
// eingereichten Vorhaben, die man sehen darf; mit ?id= ist eines aufgeklappt
// (Angaben, Belege, Bewertung, Pruefauftrag, Entscheidung). Knoepfe gibt es nur, wo `darf` es
// erlaubt. Prozent, Empfehlung und Rang rechnet der Dienst; hier gibt es kein Feld dafuer. Alle
// Daten kommen nur ueber textContent und value in die Seite; ein Verweis eines Belegs bleibt Text.
(function () {
  const { $, el, zeit, tag, kurzTag, datum, monat, ruf, knopf, laden, ichLaden,
    prozentText, empfehlungText, sichtDetails, STAND, SICHT } = window.gemeinsam;
  const VORFUEHRUNG = "Vorführung: Die Bewertung kommt hier von einer festen Regel, nicht vom Agenten.";
  const ART = { intern: "intern", extern: "extern" };
  const ENTSCHEIDUNG = { angenommen: "angenommen", abgelehnt: "abgelehnt", zurueckgestellt: "zurückgestellt" };
  const PRUEF_GRUND = {
    nicht_erreichbar: "Der Prüfer war nicht erreichbar.",
    budget: "Das Budget für Bewertungen ist aufgebraucht.",
    antwort_unbrauchbar: "Die Antwort des Prüfers war nicht zu gebrauchen.",
    abgelaufen: "Sie hat zu lange gedauert und ist abgelaufen.",
  };
  // Neu bewerten nimmt der Dienst nur in diesen Staenden an, auch wenn `darf` es sonst erlaubt.
  const NEU_BEWERTBAR = new Set(["in_pruefung", "angenommen", "laeuft"]);
  const offenId = new URLSearchParams(window.location.search).get("id");

  function leeren() {
    window.gespraech.leeren();
    $("vorfuehrung").hidden = true;
    $("schwelle").hidden = true;
    $("vorhaben").replaceChildren();
  }

  function pfad(anfang, kennung, ende) {
    return anfang + encodeURIComponent(kennung) + (ende || "");
  }

  // --- Laden ------------------------------------------------------------------------------------
  async function seiteLaden() {
    const ich = await ichLaden();
    const eingang = await ruf("GET", "/v1/eingang");
    $("vorfuehrung").textContent = VORFUEHRUNG;
    $("vorfuehrung").hidden = eingang.pruefer !== "vorfuehrung";
    $("schwelle").textContent = "Angenommen wird ab einer Bewertung von " + eingang.schwelle + " %.";
    $("schwelle").hidden = false;
    let liste = eingang.vorhaben;
    zeigen(liste, null, []);
    await window.gespraech.laden(ich); // das Gespraech mit dem Agenten (gespraech.js)
    if (!offenId) return;
    // Aufgeklappt: die volle Sicht. Ein schon angenommenes Vorhaben steht nicht in der Liste, dann oben.
    const offen = await ruf("GET", pfad("/v1/vorhaben/", offenId));
    const mitglieder = offen.darf.entscheiden ? await ruf("GET", "/v1/mitglieder") : [];
    if (!liste.some((v) => v.id === offen.id)) liste = [offen, ...liste];
    zeigen(liste, offen, mitglieder);
  }

  function zeigen(liste, offen, mitglieder) {
    if (!liste.length) {
      $("vorhaben").replaceChildren(el("p", { className: "klein", textContent: "Im Eingang liegt nichts, das du sehen darfst." }));
      return;
    }
    $("vorhaben").replaceChildren(...liste.map((v) =>
      (offen && v.id === offen.id ? karte(offen, mitglieder) : karte(v, null))));
  }

  // --- Eine Karte je Vorhaben -------------------------------------------------------------------
  function karte(v, mitglieder) {
    const aufgeklappt = mitglieder !== null;
    const kopf = el("div", { className: "kopfzeile" },
      el("a", { href: aufgeklappt ? "/eingang" : pfad("/eingang?id=", v.id), textContent: v.name,
        title: aufgeklappt ? "zuklappen" : "aufklappen" }),
      el("span", { className: "klein stand", textContent: STAND[v.stand] || v.stand }),
      el("span", { className: "klein", textContent: "eingereicht von " + v.eingereicht_von.name
        + " (" + v.eingereicht_von.abteilung + ")" }));
    if (v.eigen) kopf.append(el("span", { className: "marke", textContent: "von dir" }));
    kopf.append(el("span", { className: "gesamt", textContent: prozentText(v.prozent) }));
    const empfehlung = empfehlungText(v.empfehlung);
    if (empfehlung) {
      kopf.append(el("span", { className: "empfehlung" + (v.empfehlung === "annehmen" ? "" : " nein"),
        textContent: empfehlung }));
    }
    const teil = el("article", { className: aufgeklappt ? "karte offen" : "karte" }, kopf);
    if (v.fehlt && v.fehlt.length) {
      teil.append(el("p", { className: "ungeplant", textContent: "Es fehlt noch: " + v.fehlt.join(", ") + "." }));
    }
    if (aufgeklappt) teil.append(...einzelheiten(v, mitglieder));
    return teil;
  }

  // Angaben und Belege sieht nur, wer beteiligt ist (oder eingereicht hat); sonst fehlen die Abschnitte.
  function einzelheiten(v, mitglieder) {
    const teile = [];
    if (v.angaben) teile.push(el("h3", { textContent: "Angaben" }), angabenTeil(v.angaben));
    if (v.belege) teile.push(el("h3", { textContent: "Belege" }), belegeTeil(v));
    teile.push(el("h3", { textContent: "Bewertung" }), ...bewertungTeile(v));
    const knoepfe = el("div", { className: "reihe" });
    if (v.darf.bestaetigen) {
      knoepfe.append(knopf("Bestätigen", "", async () => {
        await ruf("POST", pfad("/v1/vorhaben/", v.id, "/bestaetigen"), {});
        await seiteLaden();
      }));
    }
    if (v.darf.bewertung_verlangen && NEU_BEWERTBAR.has(v.stand)) {
      knoepfe.append(knopf("Neu bewerten", "still", async () => {
        await ruf("POST", pfad("/v1/projekte/", v.id, "/bewertung"), {});
        await seiteLaden();
      }));
    }
    if (knoepfe.childElementCount) teile.push(knoepfe);
    if (v.entscheidungen.length) teile.push(el("h3", { textContent: "Entscheidungen" }), entscheidungenTeil(v));
    if (v.darf.entscheiden) teile.push(...entscheidenTeile(v, mitglieder));
    return teile;
  }

  // --- Angaben als Text -------------------------------------------------------------------------
  function angabenTeil(a) {
    const oder = (text) => (text ? text : "–");
    const aufwand = a.aufwaende.map((x) => x.abteilung.name + ": " + x.aufwand_pt + " PT, "
      + monat(x.start_monat) + " bis " + monat(x.end_monat));
    // Ein beendetes Unternehmensziel bleibt am Vorhaben stehen, mit dem Zusatz "beendet".
    const unternehmensziel = !a.unternehmensziel ? "keins genannt"
      : a.unternehmensziel.text + (a.unternehmensziel.beendet ? " (beendet)" : "");
    const zeilen = [["Art", ART[a.art] || a.art], ["Auftraggeber", oder(a.auftraggeber)],
      ["Ziel", oder(a.ziel)], ["Unternehmensziel", unternehmensziel],
      ["Nutzen", oder(a.nutzen)], ["Wer profitiert", oder(a.profiteure)], ["Abbruchkriterien", oder(a.abbruchkriterien)],
      ["Wunschtermin", a.wunschtermin ? datum(a.wunschtermin) : "–"], ["Aufwand", aufwand.length ? aufwand.join("\n") : "–"],
      ["Folge bei Verzug", oder(a.folge_bei_verzug)], ["Risiken", oder(a.risiken)]];
    return el("dl", { className: "angaben" }, ...zeilen.flatMap(([begriff, wert]) =>
      [el("dt", { textContent: begriff }), el("dd", { textContent: wert })]));
  }

  // --- Belege: der Verweis bleibt Text, nie ein Link --------------------------------------------
  function belegeTeil(v) {
    if (!v.belege.length) return el("p", { className: "klein", textContent: "Noch keine Belege." });
    const abhaken = v.darf.entscheiden;
    const kopf = el("tr", null, el("th", { textContent: "Beleg" }), el("th", { textContent: "zu" }),
      el("th", { textContent: "Beschreibung" }), el("th", { textContent: "Verweis" }), el("th", { textContent: "Geprüft" }));
    if (abhaken) kopf.append(el("th", { textContent: "" }));
    return el("table", null, el("thead", null, kopf), el("tbody", null, ...v.belege.map((b) => {
      let stand = "ungeprüft";
      if (b.zurueckgezogen) stand = "zurückgezogen";
      else if (b.gesehen_von) stand = "gesehen von " + b.gesehen_von + " am " + tag(b.gesehen_am);
      const zeile = el("tr", { className: b.zurueckgezogen ? "zurueckgezogen" : "" },
        el("td", { textContent: b.kurz }), el("td", { textContent: SICHT[b.zu] || b.zu }),
        el("td", { textContent: b.beschreibung }), el("td", { className: "verweis", textContent: b.verweis }),
        el("td", { className: b.gesehen_von ? "klein" : "klein ungeplant", textContent: stand }));
      if (abhaken) {
        const zelle = el("td", { className: "knoepfe" });
        if (!b.gesehen_von && !b.zurueckgezogen) {
          zelle.append(knopf("Gesehen", "still", async () => {
            await ruf("POST", pfad("/v1/belege/", b.id, "/gesehen"), {});
            await seiteLaden();
          }));
        }
        zeile.append(zelle);
      }
      return zeile;
    })));
  }

  // --- Bewertung und Pruefauftrag ---------------------------------------------------------------
  function pruefungText(pruefung) {
    if (pruefung.stand === "offen") return "Die Bewertung läuft gerade.";
    return "Die letzte Bewertung ist gescheitert. " + (PRUEF_GRUND[pruefung.grund] || "Grund: " + pruefung.grund);
  }

  function bewertungTeile(v) {
    const teile = [];
    const juengste = v.bewertungen[0];
    if (!juengste) {
      teile.push(el("p", { className: "klein", textContent: "Noch keine Bewertung." }));
    } else {
      teile.push(el("p", { className: "bewertung-kopf", textContent: [prozentText(juengste.prozent),
        empfehlungText(juengste.empfehlung), "bewertet am " + zeit(juengste.zeit)].join(" · ") }));
      if (!juengste.aktuell) {
        teile.push(el("p", { className: "ungeplant", textContent: "Die Angaben wurden seit dieser Bewertung geändert." }));
      }
      if (juengste.sichten) teile.push(...juengste.sichten.map((s) => sichtDetails(s, true)));
      if (v.bewertungen.length > 1) {
        // Der Dienst liefert die neueste zuerst; die Zeile liest sich von alt nach neu.
        teile.push(el("p", { className: "klein", textContent: "Bewertungen bisher: " + v.bewertungen.slice().reverse()
          .map((b) => b.prozent + " % am " + kurzTag(b.zeit)).join(" · ") }));
      }
    }
    if (v.pruefung) {
      teile.push(el("p", { className: v.pruefung.stand === "offen" ? "klein" : "ungeplant", textContent: pruefungText(v.pruefung) }));
    }
    return teile;
  }

  function entscheidungenTeil(v) {
    return el("ul", null, ...v.entscheidungen.map((e) => {
      let text = zeit(e.zeit) + ": " + (ENTSCHEIDUNG[e.art] || e.art) + " von " + e.von;
      if (e.ueberstimmt) text += ", unter der Schwelle";
      if (e.begruendung) text += ". Begründung: " + e.begruendung;
      return el("li", { textContent: text });
    }));
  }

  // --- Entscheiden (Leitung und Geschaeftsfuehrung) ---------------------------------------------
  function wartenTeil(d) {
    const zeilen = [];
    for (const z of d.ueberbucht) {
      zeilen.push(z.abteilung + ", " + monat(z.monat) + ": Last " + z.last + " von " + z.kapazitaet
        + " Personentagen, überbucht");
    }
    for (const z of d.ungepflegt) zeilen.push(z.abteilung + ", " + monat(z.monat) + ": Kapazität nicht gepflegt");
    for (const w of d.wartende) zeilen.push("müsste warten: " + w.name + " (" + prozentText(w.prozent) + ")");
    const teile = [el("p", { textContent: "Bei einer Annahme: Das Vorhaben käme auf Rang " + d.rang + "." })];
    teile.push(zeilen.length ? el("ul", null, ...zeilen.map((t) => el("li", { textContent: t })))
      : el("p", { className: "klein", textContent: "Nichts müsste dafür warten." }));
    return teile;
  }

  function entscheidenTeile(v, mitglieder) {
    const leitung = el("select", null, el("option", { value: "", textContent: "bitte wählen" }),
      ...mitglieder.map((m) => el("option", { value: m.id, textContent: m.name + " – " + m.abteilung.name })));
    const begruendung = el("textarea", { rows: 2, maxLength: 1000 });
    function entscheiden(art, ueberstimmen) {
      return async () => {
        await ruf("POST", pfad("/v1/vorhaben/", v.id, "/entscheidung"), {
          art, begruendung: begruendung.value, ueberstimmen,
          projektleitung_id: art === "angenommen" && leitung.value ? leitung.value : null });
        await seiteLaden();
      };
    }
    const knoepfe = el("div", { className: "reihe" },
      knopf("Annehmen", "", entscheiden("angenommen", false)),
      knopf("Ablehnen", "still", entscheiden("abgelehnt", false)));
    const zurueck = knopf("Zurückstellen", "still", entscheiden("zurueckgestellt", false));
    zurueck.disabled = v.stand === "zurueckgestellt";
    knoepfe.append(zurueck);
    if (v.darf.ueberstimmen) knoepfe.append(knopf("Unter der Schwelle annehmen", "warn", entscheiden("angenommen", true)));
    return [el("h3", { textContent: "Entscheiden" }), el("h4", { textContent: "Was dafür warten müsste" }),
      ...wartenTeil(v.verdraengung),
      el("div", { className: "reihe" }, el("label", null, "Projektleitung (für eine Annahme)", leitung),
        el("label", { className: "breit" }, "Begründung", begruendung)),
      knoepfe];
  }

  laden({ laden: seiteLaden, leeren });
})();

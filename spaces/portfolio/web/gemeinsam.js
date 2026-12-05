"use strict";
// Gemeinsame Helfer der fuenf Seiten (Portfolio, Projekt, Eingang, Rangfolge, Hinweise). Die Navigation
// steht in jeder Seite gleich: Portfolio, Eingang, Rangfolge, Hinweise. Jede Seite laedt diese
// Datei vor ihrem eigenen Skript und nimmt sich die Helfer aus `window.gemeinsam`. Alle Daten kommen
// nur ueber textContent und value in die Seite, nie als HTML. Den Umschalter „Sicht als“ gibt es nur
// in der Vorschau: ohne den Weg /vorschau/personen bleibt er verborgen.
window.gemeinsam = (function () {
  const $ = (id) => document.getElementById(id);
  const STUFE = { mitarbeit: "Mitarbeit", leitung: "Leitung", geschaeftsfuehrung: "Geschäftsführung" };
  const STAND = { vorhaben: "Vorhaben", in_pruefung: "in Prüfung", angenommen: "angenommen", laeuft: "läuft",
    abgeschlossen: "abgeschlossen", abgelehnt: "abgelehnt", zurueckgestellt: "zurückgestellt", ruht: "ruht",
    abgebrochen: "abgebrochen" };
  const SICHT = { nutzen: "Nutzen", dringlichkeit: "Dringlichkeit", machbarkeit: "Machbarkeit", risiko: "Risiko",
    passung: "Passung" };
  const EMPFEHLUNG = { annehmen: "Empfehlung: annehmen", nicht_annehmen: "Empfehlung: nicht annehmen" };
  const PLAN_STAND = { entsteht: "Der Agent arbeitet noch an diesem Vorschlag.", offen: "wartet auf Bestätigung",
    gilt: "gilt", verworfen: "verworfen", gescheitert: "gescheitert" };
  const OHNE_GRUND = "Bitte einen Grund angeben, warum der Vorschlag verworfen wird.";
  const PUNKTE_JE_KRITERIUM = 5;
  const OHNE_SICHT = "Nicht angemeldet. Bitte oben unter „Sicht als“ eine Person wählen.";
  const zeitFormat = new Intl.DateTimeFormat("de-DE",
    { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const tagFormat = new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
  const kurzFormat = new Intl.DateTimeFormat("de-DE", { day: "numeric", month: "numeric" });
  const monatFormat = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" });
  let seite = null; // { laden, leeren } der Seite, gesetzt von laden()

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

  function mitFormat(format, iso) {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : format.format(d);
  }

  // Zeitpunkt (ISO) als „05.12.2026, 14:30“, nur der Tag als „05.12.2026“, kurz als „5.12.“
  function zeit(iso) { return mitFormat(zeitFormat, iso); }
  function tag(iso) { return mitFormat(tagFormat, iso); }
  function kurzTag(iso) { return mitFormat(kurzFormat, iso); }

  // Ein Tag als Text „JJJJ-MM-TT“ wird „TT.MM.JJJJ“.
  function datum(text) {
    const teile = String(text).split("-");
    return teile.length === 3 ? teile[2] + "." + teile[1] + "." + teile[0] : String(text);
  }

  // Ein Monat als Text „JJJJ-MM“ wird „Januar 2027“.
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

  // Ein Aufruf am Dienst. Antwortet er mit einem Fehler, steht dessen Satz (`fehler`) in der Ausnahme.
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

  // Fuehrt `tun` aus und zeigt jeden Fehler als Meldung. Ohne Anmeldung (401) leert die Seite sich.
  async function versuchen(tun) {
    melden("", false);
    try {
      await tun();
    } catch (f) {
      if (f.status === 401) {
        $("sicht-als").value = "";
        $("wer").textContent = "";
        if (seite) seite.leeren();
        melden($("sicht-als-feld").hidden ? f.message : OHNE_SICHT, true);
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

  // Wer gerade angemeldet ist; steht im Kopf und im Umschalter.
  async function ichLaden() {
    const ich = (await ruf("GET", "/v1/ich")).mitglied;
    $("sicht-als").value = ich.id;
    $("wer").textContent = "Du siehst die Seite als " + ich.name + " (" + ich.abteilung.name + ", "
      + (STUFE[ich.stufe] || ich.stufe) + ").";
    return ich;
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

  // Startet eine Seite: `neueSeite.laden` holt ihre Daten, `neueSeite.leeren` raeumt sie ohne Anmeldung ab.
  function laden(neueSeite) {
    seite = neueSeite;
    $("sicht-als").addEventListener("change", () => versuchen(async () => {
      await ruf("POST", "/vorschau/sicht-als", { mitglied_id: $("sicht-als").value });
      await seite.laden();
    }));
    return versuchen(async () => {
      await personenLaden();
      await seite.laden();
    });
  }

  // --- Bewertung: Prozent, Empfehlung, eine Sicht -----------------------------------------------
  function prozentText(prozent) {
    return prozent === null || prozent === undefined ? "noch keine Bewertung" : prozent + " %";
  }

  function empfehlungText(empfehlung) {
    return EMPFEHLUNG[empfehlung] || "";
  }

  // Eine Sicht einer Bewertung als aufklappbarer Block: Punkte, Urteil, (Kriterien), To-dos.
  function sichtDetails(s, mitKriterien) {
    const hoechstens = s.kriterien.length * PUNKTE_JE_KRITERIUM;
    const teil = el("details", { className: "sicht" }, el("summary", { textContent: (s.name || SICHT[s.sicht] || s.sicht)
      + ": " + s.punkte + (hoechstens ? " von " + hoechstens : "") + " Punkte" }));
    teil.append(el("p", { textContent: s.urteil ? "Urteil: " + s.urteil : "Kein Urteil." }));
    if (mitKriterien && s.kriterien.length) {
      teil.append(el("table", null,
        el("thead", null, el("tr", null, el("th", { textContent: "Kriterium" }),
          el("th", { className: "zahl", textContent: "Punkte" }), el("th", { textContent: "Begründung" }),
          el("th", { textContent: "Belege" }))),
        el("tbody", null, ...s.kriterien.map((k) => el("tr", null,
          el("td", { textContent: k.name + (k.art === "gerechnet" ? " (gerechnet)" : "") }),
          el("td", { className: "zahl", textContent: k.punkte + " von " + PUNKTE_JE_KRITERIUM }),
          el("td", { textContent: k.begruendung }),
          el("td", { className: "klein", textContent: k.belege.length ? k.belege.join(", ") : "–" }))))));
    }
    if (s.todos.length) {
      teil.append(el("p", { className: "klein", textContent: "To-dos:" }),
        el("ul", null, ...s.todos.map((t) => el("li", { textContent: t }))));
    } else {
      teil.append(el("p", { className: "klein", textContent: "Keine To-dos." }));
    }
    return teil;
  }

  // --- Plan-Vorschlag des Agenten (Seiten Hinweise und Projekt) ---------------------------------
  function bestaetigtText(b) {
    return b ? "bestätigt von " + b.von + " am " + zeit(b.am) : "noch nicht bestätigt";
  }

  // Ein Vorschlag: Stand, Begruendung, je Anteil die Pakete und wer bestaetigt hat. Knoepfe gibt es
  // nur, wo der Dienst es mit darf_bestaetigen, darf_ganz oder darf_verwerfen erlaubt; danach `nachher()`.
  function planTeil(p, nachher) {
    const plan = "/v1/plaene/" + encodeURIComponent(p.id);
    const teil = el("div", { className: "plan" },
      el("p", { className: "bewertung-kopf", textContent: "Vorschlag des Agenten: " + (PLAN_STAND[p.stand] || p.stand) }));
    if (p.begruendung) teil.append(el("p", { textContent: "Begründung: " + p.begruendung }));
    if (p.stand === "verworfen" && p.verworfen_grund) {
      teil.append(el("p", { className: "ungeplant", textContent: "Verworfen. Grund: " + p.verworfen_grund }));
    }
    // Woran ein Vorschlag gescheitert ist, sagt der Dienst als festen Satz (derselbe wie in den Hinweisen).
    if (p.stand === "gescheitert" && p.grund_satz) {
      teil.append(el("p", { className: "ungeplant", textContent: p.grund_satz }));
    }
    for (const a of p.anteile) {
      teil.append(el("h4", { textContent: a.abteilung.name + ", " + monat(a.start_monat) + " bis " + monat(a.end_monat) }),
        el("ul", null, ...a.pakete.map((paket) => {
          const zeile = el("li", null, paket.titel + ": " + paket.aufwand_pt + " PT");
          if (paket.fuer_space) zeile.append(" ", el("span", { className: "marke space", textContent: "könnte ein Space leisten" }));
          return zeile;
        })),
        el("p", { className: a.bestaetigt ? "klein" : "klein ungeplant", textContent: "Anteil " + bestaetigtText(a.bestaetigt) }));
      if (a.darf_bestaetigen) {
        teil.append(el("div", { className: "reihe" }, knopf("Anteil bestätigen", "", async () => {
          await ruf("POST", plan + "/anteil", { abteilung_id: a.abteilung.id });
          await nachher();
        })));
      }
    }
    if (p.anteile.length) {
      teil.append(el("p", { className: p.ganz ? "klein" : "klein ungeplant",
        textContent: "Ganzer Plan (Projektleitung): " + bestaetigtText(p.ganz) }));
    }
    const knoepfe = el("div", { className: "reihe" });
    if (p.darf_ganz) {
      knoepfe.append(knopf("Plan bestätigen", "", async () => {
        await ruf("POST", plan + "/ganz", {});
        await nachher();
      }));
    }
    if (p.darf_verwerfen) {
      const grund = el("textarea", { rows: 2, maxLength: 1000 });
      knoepfe.append(el("label", { className: "breit" }, "Grund (Pflicht beim Verwerfen)", grund),
        knopf("Verwerfen", "warn", async () => {
          if (!grund.value.trim()) throw fehlerMit(OHNE_GRUND, 0);
          await ruf("POST", plan + "/verwerfen", { grund: grund.value });
          await nachher();
        }));
    }
    if (knoepfe.childElementCount) teil.append(knoepfe);
    return teil;
  }

  return { $, el, melden, zeit, tag, kurzTag, datum, monat, fehlerMit, ganzeZahl, ruf, versuchen, knopf, laden,
    ichLaden, prozentText, empfehlungText, sichtDetails, planTeil, STUFE, STAND, SICHT };
})();

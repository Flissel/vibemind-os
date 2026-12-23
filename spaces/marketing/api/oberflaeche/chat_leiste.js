"use strict";
// Gemeinsame Chat-Leiste der Marketing-Oberflaeche (Stufe 1, 08.12.2026): schliesst das gemeinsame Chatfenster
// <vm-chat> (spaces/coding/seite/vm-chat.js, unveraendert) an den Verlauf der Firma an.
// - Stand lesen (data-stand) und zeichnen, nur wenn sich der Verlauf geaendert hat; danach je Zeile das Etikett
//   (span.mk-etikett vor dem Satz) und die Einrueckung der Uebergaben (li.mk-kind) im DOM der Leiste ergaenzen.
// - Senden (data-senden, X-CSRF) sperrt das Feld nicht: die send-Funktion kommt gleich zurueck, danach wird
//   schnell gelesen. Takt: 3 s, solange eine Antwort laeuft oder bis 15 s nach dem Senden, sonst 30 s; nach einem
//   Lesefehler 30 s; gar nicht, solange das Dokument verborgen ist. Jeder Abruf bricht nach 15 s ab (haengt er,
//   zaehlt das als Lesefehler bzw. als "nicht angekommen").
// - Waehrend eine Bitte unterwegs ist, wird nicht neu gezeichnet (die vorlaeufige Zeile braucht ihre Antwort);
//   abgelehnte Bitten kennt der Server nicht, die Leiste zeichnet sie mit Grund selbst weiter mit.
// - Laufende Szene (22.12.2026): auf der Pruefseite eines Videos geht ihre Nummer (data-szene, werkbank_pruefen.js)
//   im Bezug mit. Nach jedem gezeichneten Stand meldet die Leiste mk-chat-stand am Dokument. data-bitte am Chat sagt
//   ihr, wie es um die Bitten steht ("unterwegs", "fehler" oder ""), jede Aenderung meldet mk-chat-bitte. "fehler"
//   bleibt nach einer Ablehnung, bis eine danach geschickte Bitte ankommt.
// - Ein- und Ausklappen: Klasse "zu" an .mit-chat, Cookie mk_chat (der Server liest es beim Bauen der Seite).
// - Stoppen (Stufe 2, 09.12.2026): eine Zeile einer Bitte (Kennung "bitte:"), deren kann "stoppen" enthaelt, zeigt
//   den Knopf data-t-stoppen statt des Knopfs aus angelegt (vm-chat zeigt einen Knopf je Zeile). Klick: POST an
//   data-stoppen (X-CSRF, Formularfeld kennung), danach gleich lesen.
// Ohne fremde Quellen, ohne HTML aus Text (nur textContent und DOM-Methoden), ohne Inline-Stil; Texte nur aus den
// Attributen der Leiste.
(function () {
  const SCHNELL_MS = 3000;
  const LANGSAM_MS = 30000;
  const NACH_SENDEN_MS = 15000;
  const SENDEN_WARTEN_MS = 300;        // so lange wartet send hoechstens auf die Antwort des Servers
  const ABBRUCH_MS = 15000;            // ein Abruf, der so lange nicht fertig ist, wird abgebrochen
  const FEHLVERSUCHE_MAX = 10;
  const ZIEL_ANFANG = "/oberflaeche/";
  const COOKIE = "mk_chat";
  const COOKIE_REST = "; path=/oberflaeche; max-age=31536000; samesite=lax";

  // --- Was der Server liefert (assistent.leiste_fuer, assistent.stand, assistent._senden) -------------------
  // Jeder Name eines Attributs oder JSON-Schluessels steht nur hier.

  function attribute(chat) {
    let bezug = null;
    try { bezug = JSON.parse(chat.getAttribute("data-bezug") || "null"); } catch (_) { bezug = null; }
    return {
      stand: chat.getAttribute("data-stand") || "",
      senden: chat.getAttribute("data-senden") || "",
      csrf: chat.getAttribute("data-csrf") || "",
      stoppen: chat.getAttribute("data-stoppen") || "",
      tStoppen: chat.getAttribute("data-t-stoppen") || "",
      bezug: bezug && typeof bezug === "object" && !Array.isArray(bezug) ? bezug : null,
      nichtLesbar: chat.getAttribute("data-t-nicht-lesbar") || "",
      nichtAngekommen: chat.getAttribute("data-t-nicht-angekommen") || "",
      einklappen: chat.getAttribute("data-t-einklappen") || "",
      ausklappen: chat.getAttribute("data-t-ausklappen") || "",
    };
  }

  function text(wert) { return typeof wert === "string" ? wert : ""; }

  // GET data-stand -> {verlauf: [{kennung, satz, text, status, etikett, kind, knopf: {text, ziel} | null, kann}],
  //                    laeuft}
  function ausStand(j) {
    const roh = j && Array.isArray(j.verlauf) ? j.verlauf : [];
    const zeilen = roh.filter((z) => z && typeof z === "object").map((z) => ({
      kennung: text(z.kennung), satz: text(z.satz), text: text(z.text), status: text(z.status),
      etikett: text(z.etikett), kind: z.kind === true,
      knopf: z.knopf && typeof z.knopf === "object" ? { text: text(z.knopf.text), ziel: text(z.knopf.ziel) } : null,
      kann: Array.isArray(z.kann) ? z.kann.filter((k) => typeof k === "string") : [],
    }));
    return { zeilen, laeuft: Boolean(j && j.laeuft) };
  }

  // Der Bezug der Seite, zu einem Video mit der laufenden Szene. Die Nummer fehlt, bis jemand abgespielt, gespult oder
  // eine Szene angeklickt hat.
  function bezugJetzt(bezug) {
    const seite = bezug.werk ? document.querySelector(".werkbank.pruefen[data-szene]") : null;
    return seite ? { ...bezug, szene: Number(seite.dataset.szene) } : bezug;
  }

  // POST data-senden {nachricht, bezug} -> {kennung} bzw. {grund}
  function koerper(nachricht, a) {
    return JSON.stringify(a.bezug ? { nachricht, bezug: bezugJetzt(a.bezug) } : { nachricht });
  }

  function ausAntwort(j) {
    return { angenommen: Boolean(j && text(j.kennung)), grund: j ? text(j.grund) : "" };
  }

  // POST data-stoppen, Formularfeld kennung -> {status} bzw. {grund}
  const STOPP_ANFANG = "bitte:";
  const STOPP_KANN = "stoppen";

  function stoppKoerper(kennung) { return new URLSearchParams({ kennung }); }

  // --- Zeichnen ---------------------------------------------------------------------------------------------

  const ABGESCHLOSSEN = ["fertig", "fehler"];

  function marke(status) { return ABGESCHLOSSEN.includes(status) ? status : "angenommen"; }

  // nur Seiten dieser Oberflaeche
  function zielOk(ziel) { return ziel.startsWith(ZIEL_ANFANG) && !ziel.includes("..") && !ziel.includes("\\"); }

  // stoppen: {text, aktion(kennung)} oder null (ohne data-stoppen). Ein Knopf je Zeile: der Stopp einer Bitte geht
  // vor; newsletter:- und marke:-Zeilen haben ihren Stopp anderswo.
  function paar(z, stoppen) {
    const p = { satz: z.satz, text: z.text, marke: marke(z.status) };
    if (stoppen && z.kennung.startsWith(STOPP_ANFANG) && z.kann.includes(STOPP_KANN)) {
      const kennung = z.kennung;
      p.knopf = { text: stoppen.text, aktion: () => stoppen.aktion(kennung) };
    } else if (z.knopf && z.knopf.text && zielOk(z.knopf.ziel)) {
      const ziel = z.knopf.ziel;
      p.knopf = { text: z.knopf.text, aktion: () => location.assign(ziel) };
    }
    return p;
  }

  // zeilen aus dem Stand, danach die abgelehnten Bitten dieser Seite ({satz, text, marke: "fehler"})
  function zeichnen(chat, zeilen, fehlversuche, stoppen) {
    chat.verlauf(zeilen.map((z) => paar(z, stoppen)).concat(fehlversuche));
    const liste = chat.querySelector(".vm-chat-verlauf");
    const reihen = liste ? Array.from(liste.children) : [];
    zeilen.forEach((z, i) => {
      const li = reihen[i];
      if (!li) return;
      if (z.kind) li.classList.add("mk-kind");
      const satz = li.querySelector(".vm-chat-satz");
      if (z.etikett && satz) {
        const etikett = document.createElement("span");
        etikett.className = "mk-etikett";
        etikett.textContent = z.etikett;
        satz.insertBefore(etikett, satz.firstChild);
      }
    });
  }

  // --- Lesen, Senden, Klappe --------------------------------------------------------------------------------

  // fetch mit Abbruch nach ABBRUCH_MS (auch waehrend der Koerper gelesen wird); {ok, j}, j = null ohne JSON
  async function abrufen(url, optionen) {
    const halt = new AbortController();
    const uhr = setTimeout(() => halt.abort(), ABBRUCH_MS);
    try {
      const r = await fetch(url, { ...optionen, credentials: "same-origin", signal: halt.signal });
      let j = null;
      try { j = await r.json(); } catch (_) { j = null; }
      return { ok: r.ok, j };
    } finally {
      clearTimeout(uhr);
    }
  }

  function anschliessen(chat) {
    const a = attribute(chat);
    const leiste = chat.closest(".chat-leiste");
    const rahmen = chat.closest(".mit-chat");
    const klappe = leiste ? leiste.querySelector(".chat-klappe") : null;
    const punkt = leiste ? leiste.querySelector(".chat-punkt") : null;

    let zeilen = [];             // Zeilen des zuletzt gelesenen Stands
    let fehlversuche = [];       // abgelehnte Bitten dieser Seite, mit Grund (der Server kennt sie nicht)
    let gezeichnet = null;       // JSON-Text dessen, was zuletzt erfolgreich gezeichnet wurde
    let sendungen = 0;           // Bitten, deren Antwort vom Server noch aussteht
    let gesendet = 0;            // laufende Nummer der juengsten Bitte
    let abgelehntBis = 0;        // Nummer der juengsten Bitte, als zuletzt eine abgelehnt wurde (0 = nichts offen)
    let laeuft = false;
    let fertige = new Set();     // Kennungen abgeschlossener Zeilen im letzten Stand
    let beimEinklappen = null;   // abgeschlossene Kennungen, als eingeklappt wurde (null = offen)
    let schnellBis = 0;
    let lesefehler = false;
    let fehlerZeigt = false;
    let zuletzt = 0;             // Beginn des letzten Lesens
    let unterwegs = false;
    let nochmal = false;
    let wecker = null;

    const zu = () => Boolean(rahmen && rahmen.classList.contains("zu"));
    const stoppen = a.stoppen && a.tStoppen ? { text: a.tStoppen, aktion: (k) => stoppenSenden(k) } : null;

    function punktZeigen() {
      if (!punkt) return;
      if (zu() && beimEinklappen === null) beimEinklappen = new Set(fertige);
      const neu = beimEinklappen !== null && Array.from(fertige).some((k) => !beimEinklappen.has(k));
      punkt.hidden = !(zu() && (laeuft || neu));
    }

    function takt() {
      if (lesefehler) return LANGSAM_MS;
      return laeuft || Date.now() < schnellBis ? SCHNELL_MS : LANGSAM_MS;
    }

    function planen(ms) {
      clearTimeout(wecker);
      wecker = null;
      if (document.hidden) return;                     // visibilitychange setzt fort
      wecker = setTimeout(lesen, Math.max(0, ms));
    }

    function weiter() { planen(takt() - (Date.now() - zuletzt)); }

    // Zeichnet Stand und Fehlversuche, wenn sich etwas geaendert hat - nie, waehrend eine Bitte unterwegs ist:
    // chat.verlauf() nimmt sonst die vorlaeufige Zeile weg, und ihre Antwort (z. B. ein Ablehnungsgrund) ginge ins
    // Leere. Nach dem Senden wird gleich gelesen und dabei nachgezeichnet. Ein Fehler beim Zeichnen ist kein
    // Lesefehler; das naechste Lesen versucht es wieder.
    function auffrischen() {
      if (sendungen > 0) return;
      const soll = JSON.stringify([zeilen, fehlversuche]);
      if (soll === gezeichnet) return;
      try {
        zeichnen(chat, zeilen, fehlversuche, stoppen);
        gezeichnet = soll;
      } catch (_) {
        gezeichnet = null;
        return;
      }
      document.dispatchEvent(new CustomEvent("mk-chat-stand"));
    }

    async function lesen() {
      clearTimeout(wecker);
      wecker = null;
      if (document.hidden) return;
      if (unterwegs) { nochmal = true; return; }
      unterwegs = true;
      zuletzt = Date.now();
      let stand = null;
      try {
        const { ok, j } = await abrufen(a.stand, { headers: { Accept: "application/json" }, cache: "no-store" });
        if (ok && j !== null) stand = ausStand(j);
      } catch (_) {
        stand = null;                                   // Netzfehler oder Abbruch
      }
      unterwegs = false;
      if (stand === null) {
        lesefehler = true;
        fehlerZeigt = true;
        chat.status(a.nichtLesbar);
      } else {
        lesefehler = false;
        if (fehlerZeigt) { chat.status(""); fehlerZeigt = false; }
        zeilen = stand.zeilen;
        laeuft = stand.laeuft;
        fertige = new Set(zeilen.filter((z) => ABGESCHLOSSEN.includes(z.status)).map((z) => z.kennung));
        auffrischen();
        punktZeigen();
      }
      if (nochmal) { nochmal = false; planen(0); } else { planen(takt()); }
    }

    // null = angenommen, sonst der Grund (Text des Servers oder data-t-nicht-angekommen)
    async function posten(nachricht) {
      try {
        const { ok, j } = await abrufen(a.senden, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF": a.csrf },
          body: koerper(nachricht, a),
        });
        const antwort = ausAntwort(j);
        return ok && antwort.angenommen ? null : (antwort.grund || a.nichtAngekommen);
      } catch (_) {
        return a.nichtAngekommen;                       // Netzfehler oder Abbruch
      }
    }

    // vm-chat sperrt den Knopf beim Klick. Gelingt der Stopp, zeigt das naechste Lesen den neuen Stand (bei einer
    // laufenden Bitte bleibt der Knopf gesperrt, bis sich der Verlauf aendert, meist am Ende ihrer Runde);
    // misslingt er, wird neu gezeichnet und der Knopf ist wieder frei.
    async function stoppenSenden(kennung) {
      let ok = false;
      try {
        ({ ok } = await abrufen(a.stoppen, {
          method: "POST",
          headers: { Accept: "application/json", "X-CSRF": a.csrf },
          body: stoppKoerper(kennung),
        }));
      } catch (_) {
        ok = false;                                     // Netzfehler oder Abbruch
      }
      if (!ok) gezeichnet = null;
      schnellBis = Date.now() + NACH_SENDEN_MS;
      lesen();
    }

    // Kommt eine Bitte an, die bei der Ablehnung einer anderen schon unterwegs war, bleibt die Ablehnung stehen: ihren
    // Grund hat noch niemand beantwortet.
    function bitteMelden() {
      chat.dataset.bitte = sendungen > 0 ? "unterwegs" : (abgelehntBis > 0 ? "fehler" : "");
      chat.dispatchEvent(new CustomEvent("mk-chat-bitte"));
    }

    chat.connect({
      // Kommt nach hoechstens SENDEN_WARTEN_MS zurueck, damit das Feld nicht sperrt: mit der Antwort des Servers,
      // wenn sie so schnell da ist, sonst als "angenommen". Eine Ablehnung bleibt als Fehlversuch mit Grund im
      // Verlauf, auch wenn sie erst spaeter kommt; danach wird gleich gelesen und nachgezeichnet.
      send(nachricht) {
        schnellBis = Date.now() + NACH_SENDEN_MS;
        sendungen += 1;
        gesendet += 1;
        const nr = gesendet;
        bitteMelden();
        if (!unterwegs) weiter();                       // ab jetzt der schnelle Takt, auch wenn der Server haengt
        let frueh = true;
        const gepostet = posten(nachricht).then((grund) => {
          sendungen -= 1;
          if (grund !== null) {
            fehlversuche = fehlversuche.concat([{ satz: nachricht, text: grund, marke: "fehler" }])
              .slice(-FEHLVERSUCHE_MAX);
            abgelehntBis = gesendet;
          } else if (nr > abgelehntBis) {
            abgelehntBis = 0;
          }
          // Spaete Ablehnung: vm-chat hat die vorlaeufige Zeile schon als "angenommen" beantwortet -> gleich neu
          // zeichnen. Sonst beantwortet vm-chat sie jetzt bzw. hat es getan; nachgezeichnet wird beim Lesen danach
          // (der frische Stand enthaelt eine angenommene Bitte schon).
          if (!frueh && grund !== null) auffrischen();
          bitteMelden();
          schnellBis = Date.now() + NACH_SENDEN_MS;
          lesen();
          return grund === null ? { text: "", marke: "angenommen" } : { text: grund, marke: "fehler" };
        });
        const warten = new Promise((fertig) => setTimeout(() => fertig({ text: "", marke: "angenommen" }),
                                                          SENDEN_WARTEN_MS));
        return Promise.race([gepostet, warten]).finally(() => { frueh = false; });
      },
    });

    if (klappe && rahmen) {
      klappe.addEventListener("click", () => {
        const nun = !zu();
        rahmen.classList.toggle("zu", nun);
        klappe.setAttribute("aria-expanded", nun ? "false" : "true");
        const beschriftung = nun ? a.ausklappen : a.einklappen;
        if (beschriftung) {
          klappe.setAttribute("aria-label", beschriftung);
          klappe.title = beschriftung;
        }
        document.cookie = `${COOKIE}=${nun ? "zu" : "auf"}${COOKIE_REST}`;
        beimEinklappen = nun ? new Set(fertige) : null;
        punktZeigen();
      });
    }

    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        clearTimeout(wecker);
        wecker = null;
      } else {
        weiter();                                       // nie schneller als der Takt
      }
    });

    lesen();
  }

  function start() {
    for (const chat of document.querySelectorAll("vm-chat[data-stand]")) anschliessen(chat);
  }

  if (customElements.get("vm-chat")) start();
  else customElements.whenDefined("vm-chat").then(start);
})();

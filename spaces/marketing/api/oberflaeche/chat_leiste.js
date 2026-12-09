"use strict";
// Gemeinsame Chat-Leiste der Marketing-Oberflaeche (Stufe 1, 08.12.2026): schliesst das gemeinsame Chatfenster
// <vm-chat> (spaces/coding/seite/vm-chat.js, unveraendert) an den Verlauf der Firma an.
// - Stand lesen (data-stand) und zeichnen, nur wenn sich der Verlauf geaendert hat; danach je Zeile das Etikett
//   (span.mk-etikett vor dem Satz) und die Einrueckung der Uebergaben (li.mk-kind) im DOM der Leiste ergaenzen.
// - Senden (data-senden, X-CSRF) sperrt das Feld nicht: die send-Funktion kommt gleich zurueck, danach wird
//   schnell gelesen. Takt: 3 s, solange eine Antwort laeuft oder bis 15 s nach dem Senden, sonst 30 s; nach einem
//   Lesefehler 30 s; gar nicht, solange das Dokument verborgen ist.
// - Ein- und Ausklappen: Klasse "zu" an .mit-chat, Cookie mk_chat (der Server liest es beim Bauen der Seite).
// Ohne fremde Quellen, ohne HTML aus Text (nur textContent und DOM-Methoden), ohne Inline-Stil; Texte nur aus den
// Attributen der Leiste.
(function () {
  const SCHNELL_MS = 3000;
  const LANGSAM_MS = 30000;
  const NACH_SENDEN_MS = 15000;
  const SENDEN_WARTEN_MS = 800;        // so lange wartet send hoechstens auf die Antwort des Servers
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
      bezug: bezug && typeof bezug === "object" && !Array.isArray(bezug) ? bezug : null,
      nichtLesbar: chat.getAttribute("data-t-nicht-lesbar") || "",
      nichtAngekommen: chat.getAttribute("data-t-nicht-angekommen") || "",
      einklappen: chat.getAttribute("data-t-einklappen") || "",
      ausklappen: chat.getAttribute("data-t-ausklappen") || "",
    };
  }

  function text(wert) { return typeof wert === "string" ? wert : ""; }

  // GET data-stand -> {verlauf: [{kennung, satz, text, status, etikett, kind, knopf: {text, ziel} | null}], laeuft}
  function ausStand(j) {
    const roh = j && Array.isArray(j.verlauf) ? j.verlauf : [];
    const zeilen = roh.filter((z) => z && typeof z === "object").map((z) => ({
      kennung: text(z.kennung), satz: text(z.satz), text: text(z.text), status: text(z.status),
      etikett: text(z.etikett), kind: z.kind === true,
      knopf: z.knopf && typeof z.knopf === "object" ? { text: text(z.knopf.text), ziel: text(z.knopf.ziel) } : null,
    }));
    return { zeilen, laeuft: Boolean(j && j.laeuft) };
  }

  // POST data-senden {nachricht, bezug} -> {kennung} bzw. {grund}
  function koerper(nachricht, a) {
    return JSON.stringify(a.bezug ? { nachricht, bezug: a.bezug } : { nachricht });
  }

  function ausAntwort(j) {
    return { angenommen: Boolean(j && text(j.kennung)), grund: j ? text(j.grund) : "" };
  }

  // --- Zeichnen ---------------------------------------------------------------------------------------------

  const ABGESCHLOSSEN = ["fertig", "fehler"];

  function marke(status) { return ABGESCHLOSSEN.includes(status) ? status : "angenommen"; }

  function zielOk(ziel) { return ziel.startsWith(ZIEL_ANFANG); }   // nur Seiten dieser Oberflaeche

  function paar(z) {
    const p = { satz: z.satz, text: z.text, marke: marke(z.status) };
    if (z.knopf && z.knopf.text && zielOk(z.knopf.ziel)) {
      const ziel = z.knopf.ziel;
      p.knopf = { text: z.knopf.text, aktion: () => location.assign(ziel) };
    }
    return p;
  }

  function zeichnen(chat, zeilen) {
    chat.verlauf(zeilen.map(paar));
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

  function anschliessen(chat) {
    const a = attribute(chat);
    const leiste = chat.closest(".chat-leiste");
    const rahmen = chat.closest(".mit-chat");
    const klappe = leiste ? leiste.querySelector(".chat-klappe") : null;
    const punkt = leiste ? leiste.querySelector(".chat-punkt") : null;

    let letzter = null;          // JSON-Text des zuletzt gezeichneten Verlaufs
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

    async function lesen() {
      clearTimeout(wecker);
      wecker = null;
      if (document.hidden) return;
      if (unterwegs) { nochmal = true; return; }
      unterwegs = true;
      zuletzt = Date.now();
      try {
        const r = await fetch(a.stand, { headers: { Accept: "application/json" }, credentials: "same-origin",
                                         cache: "no-store" });
        if (!r.ok) throw new Error(String(r.status));
        const stand = ausStand(await r.json());
        lesefehler = false;
        if (fehlerZeigt) { chat.status(""); fehlerZeigt = false; }
        const jetzt = JSON.stringify(stand.zeilen);
        if (jetzt !== letzter) {
          letzter = jetzt;
          zeichnen(chat, stand.zeilen);
        }
        laeuft = stand.laeuft;
        fertige = new Set(stand.zeilen.filter((z) => ABGESCHLOSSEN.includes(z.status)).map((z) => z.kennung));
        punktZeigen();
      } catch (_) {
        lesefehler = true;
        fehlerZeigt = true;
        chat.status(a.nichtLesbar);
      } finally {
        unterwegs = false;
      }
      if (nochmal) { nochmal = false; planen(0); } else { planen(takt()); }
    }

    async function posten(nachricht) {
      try {
        const r = await fetch(a.senden, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF": a.csrf },
          body: koerper(nachricht, a),
        });
        let j = null;
        try { j = await r.json(); } catch (_) { j = null; }
        const antwort = ausAntwort(j);
        return r.ok && antwort.angenommen ? null : (antwort.grund || a.nichtAngekommen);
      } catch (_) {
        return a.nichtAngekommen;
      }
    }

    chat.connect({
      // Kommt sofort zurueck, damit das Feld nicht sperrt: mit der Antwort des Servers, wenn sie schnell da ist,
      // sonst als "angenommen"; ein spaeter Fehler steht dann in der Statuszeile, und der Verlauf wird neu gelesen.
      send(nachricht) {
        schnellBis = Date.now() + NACH_SENDEN_MS;
        let frueh = true;
        const gepostet = posten(nachricht).then((grund) => {
          if (!frueh && grund) {
            chat.status(grund);
            letzter = null;                            // die vorlaeufige Zeile verschwindet beim Neuzeichnen
          }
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

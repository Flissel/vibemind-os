"use strict";
// Chat-Leiste der Marketing-Oberflaeche (M2): schliesst das gemeinsame Chatfenster <vm-chat> an einen Faden
// des Marketing-Assistenten an (data-stand: Verlauf lesen, data-senden: Bitte stellen, data-csrf: Marke).
// Der Assistent arbeitet am PC ueber das Abo; die Antwort holt die Leiste, bis die Runde fertig ist.
// Ohne fremde Quellen, Texte nur per textContent (in vm-chat.js).
(function () {
  const WARTEN_MS = 3000;
  const HOECHSTENS_MS = 5 * 60 * 1000;
  const MARKE = { fertig: "fertig", fehler: "fehler", offen: "angenommen", in_arbeit: "angenommen" };

  async function lesen(url) {
    const r = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }

  function paare(stand) {
    return (stand.verlauf || []).map((z) => ({ satz: z.satz, text: z.text, marke: MARKE[z.status] || "angenommen" }));
  }

  function warte(ms) { return new Promise((fertig) => setTimeout(fertig, ms)); }

  async function anschliessen(chat) {
    const standUrl = chat.dataset.stand, sendenUrl = chat.dataset.senden, csrf = chat.dataset.csrf || "";
    try {
      chat.verlauf(paare(await lesen(standUrl)));
    } catch (_) {
      chat.status("Der Verlauf ist gerade nicht lesbar.");
    }
    chat.connect({
      async send(text) {
        const r = await fetch(sendenUrl, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF": csrf, Accept: "application/json" },
          body: JSON.stringify({ nachricht: text }),
        });
        let antwort = {};
        try { antwort = await r.json(); } catch (_) { /* leer */ }
        if (!r.ok || !antwort.auftrag) return { text: antwort.grund || "Die Bitte kam nicht an.", marke: "fehler" };
        const ende = Date.now() + HOECHSTENS_MS;
        while (Date.now() < ende) {
          await warte(WARTEN_MS);
          let stand;
          try { stand = await lesen(standUrl); } catch (_) { continue; }
          const z = (stand.verlauf || []).find((x) => x.id === antwort.auftrag);
          if (z && (z.status === "fertig" || z.status === "fehler")) {
            return { text: z.text, marke: MARKE[z.status] };
          }
        }
        return { text: "Der Assistent arbeitet noch. Die Antwort erscheint hier, sobald der PC sie liefert.",
                 marke: "angenommen" };
      },
    });
  }

  function start() {
    for (const chat of document.querySelectorAll("vm-chat[data-stand]")) anschliessen(chat);
  }

  if (customElements.get("vm-chat")) start();
  else customElements.whenDefined("vm-chat").then(start);
})();

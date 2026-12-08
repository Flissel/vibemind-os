"use strict";
// Seite Fragen: das gemeinsame Chatfenster <vm-chat> der App (/web/vm-chat.js), angeschlossen ueber
// connect({send}). Jede Frage geht mit hoechstens den letzten 6 Nachrichten an POST /v1/auskunft. Der
// Verlauf lebt nur in dieser Seite (nichts im Dienst, nichts im Browser-Speicher): Neu laden oder eine
// andere Person unter „Sicht als“ beginnt von vorn. Die Antwort kommt nur als Text in die Seite.
(function () {
  const { $, ruf, melden, laden, ichLaden, fehlerZeigen } = window.gemeinsam;
  const VERLAUF_MAX = 6; // so viele vorige Nachrichten nimmt der Dienst hoechstens an
  const FRAGE_MAX = 1000;
  const ZU_LANG = "Eine Frage hat höchstens " + FRAGE_MAX + " Zeichen.";
  const chat = $("chat");
  const bauteilDa = typeof chat.connect === "function" && typeof chat.verlauf === "function";
  let verlauf = []; // [{rolle: "person"|"agent", text}], aelteste zuerst
  let runde = 0; // zaehlt jeden Neuanfang; eine Antwort aus einer alten Runde kommt nicht in den Verlauf

  function vonVorn() {
    runde += 1;
    verlauf = [];
    if (bauteilDa) chat.verlauf([]);
  }

  function leeren() {
    vonVorn();
    $("fragen-teil").hidden = true;
  }

  async function seiteLaden() {
    await ichLaden();
    vonVorn();
    $("fragen-teil").hidden = false;
    if (!bauteilDa) melden("Das Chat-Bauteil fehlt in diesem Checkout.", true);
  }

  // Eine Frage an den Dienst. Ein Fehler kommt als sein Satz zurueck und zaehlt nicht zum Verlauf.
  async function senden(text) {
    const frage = String(text).trim();
    if (frage.length > FRAGE_MAX) return { text: ZU_LANG, marke: "fehler" };
    const meine = runde;
    try {
      const antwort = await ruf("POST", "/v1/auskunft", { frage, verlauf: verlauf.slice(-VERLAUF_MAX) });
      if (meine === runde) verlauf.push({ rolle: "person", text: frage }, { rolle: "agent", text: antwort.antwort });
      return { text: antwort.antwort, marke: "fertig" };
    } catch (f) {
      // Ohne Anmeldung oder Einordnung gilt dasselbe wie auf jeder Seite (gemeinsam.js).
      if (f.status === 401 || typeof f.anwaerter === "boolean") fehlerZeigen(f);
      return { text: f.message, marke: "fehler" };
    }
  }

  if (bauteilDa) chat.connect({ send: senden });
  laden({ laden: seiteLaden, leeren });
})();

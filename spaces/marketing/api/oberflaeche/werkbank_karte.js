"use strict";
// Karte "Vorgemerkt" ueber dem Chat der Pruefseite (22.12.2026): zeigt, was der Chat fuer das offene Video vorgemerkt
// hat, und schickt das Ja des Betreibers mit der Marke dessen, was er sieht.
// - Lesen (data-karte): beim Laden, nach jedem neu gezeichneten Stand des Chats (mk-chat-stand) und wenn die Seite
//   wieder zu sehen ist; kein eigener Takt. Der Wunsch jeder Szene geht als wb-entwuerfe an werkbank_pruefen.js.
//   Kommt keine brauchbare Antwort, bleibt die Karte, wie sie ist.
// - Das Ja (data-ja, X-CSRF) dauert bis zu einigen Sekunden, darum ohne Frist. Es ist gesperrt, waehrend es laeuft und
//   solange auf der Seite etwas Ungespeichertes steht (data-ungespeichert, wb-ungespeichert): der Seitenwechsel
//   danach leert, was sie sich gemerkt hat.
// Text nur ueber textContent; Saetze und Adressen nur aus den Angaben der Karte (werkbank_karte.karte_html).
(function () {
  const ZIEL_ANFANG = "/oberflaeche/";
  const karte = document.querySelector(".chat-karte[data-karte]");
  if (!karte) return;
  const seite = document.querySelector(".werkbank.pruefen");
  const [liste, kosten, grenze, meldung, knopf] = [".karte-zeilen", ".karte-kosten", ".karte-grenze", ".karte-meldung",
    ".karte-ja"].map((auswahl) => karte.querySelector(auswahl));

  let stand = { marke: "", zeilen: [], kosten: "", grenze: "" };   // zuletzt gezeigte Antwort von data-karte
  let gestartet = 0;       // Lesevorgaenge bisher
  let gezeigt = 0;         // Nummer des juengsten, der angekommen ist: ein aelterer zaehlt danach nicht mehr
  let laeuft = false;      // ein Ja ist unterwegs oder angewendet
  let ziel = "";           // angewendet: dorthin geht es, sobald nichts Ungespeichertes mehr da ist
  let satz = "";           // Ergebnis des letzten Ja

  const text = (wert) => (typeof wert === "string" ? wert : "");
  const sperre = () => (seite && seite.dataset.ungespeichert) || "";
  const zielOk = (z) => z.startsWith(ZIEL_ANFANG) && !z.includes("..") && !z.includes("\\");

  function setzen(feld, inhalt) {
    if (feld.textContent !== inhalt) feld.textContent = inhalt;      // unveraendert nicht noch einmal ansagen
  }

  function zeile(z) {
    const li = document.createElement("li");
    const kopf = document.createElement("strong");
    const inhalt = document.createElement("span");
    kopf.textContent = [karte.dataset.tSzene.replace("{nr}", String(z.nr)), text(z.titel)].filter(Boolean).join(" · ");
    inhalt.className = "karte-text";
    // Ersatz als Funktion: ein "$" im Wunsch ist sonst ein Zeichen von replace
    inhalt.textContent = z.ton ? text(z.text) : karte.dataset.tWunsch.replace("{wunsch}", () => text(z.text));
    li.append(kopf, inhalt);
    return li;
  }

  function zeigen() {
    const da = stand.zeilen.length > 0;
    const grund = sperre();
    setzen(meldung, grund && (da || ziel) ? karte.dataset[grund === "t" ? "tT" : "tW"] : satz);
    knopf.hidden = !da;
    knopf.disabled = laeuft || !da || !stand.marke || grund !== "";
    karte.hidden = !da && !ziel && !satz;
  }

  function uebernehmen(j) {
    const zeilen = j.zeilen.filter((z) => z && typeof z === "object");
    if (JSON.stringify(zeilen) !== JSON.stringify(stand.zeilen)) liste.replaceChildren(...zeilen.map(zeile));
    stand = { marke: text(j.marke), zeilen, kosten: text(j.kosten), grenze: text(j.grenze) };
    setzen(kosten, stand.kosten);
    setzen(grenze, stand.grenze);
    grenze.hidden = !stand.grenze;
  }

  // satzBleibt: gleich nach einem Ja; sonst ist sein Satz erledigt, sobald die Karte eine andere ist
  async function lesen(satzBleibt) {
    gestartet += 1;
    const nummer = gestartet;
    let j = null;
    try {
      const r = await fetch(karte.dataset.karte, {
        headers: { Accept: "application/json" }, credentials: "same-origin", cache: "no-store",
      });
      if (r.ok) j = await r.json();
    } catch (_) { /* keine Verbindung oder kein JSON */ }
    if (!j || !Array.isArray(j.zeilen) || nummer < gezeigt) return;
    gezeigt = nummer;
    if (!satzBleibt && text(j.marke) !== stand.marke) satz = "";
    uebernehmen(j);
    zeigen();
    document.dispatchEvent(new CustomEvent("wb-entwuerfe", { detail: Array.isArray(j.entwuerfe) ? j.entwuerfe : [] }));
  }

  function wechseln() {
    zeigen();
    if (ziel && !sperre()) location.assign(ziel);
  }

  async function anwenden() {
    if (laeuft || knopf.disabled) return;
    laeuft = true;
    satz = "";
    zeigen();
    let antwort = {};
    try {
      const r = await fetch(karte.dataset.ja, {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF": karte.dataset.csrf },
        body: JSON.stringify({ marke: stand.marke }),
      });
      antwort = (await r.json()) || {};
      if (r.ok && zielOk(text(antwort.ziel))) ziel = antwort.ziel;
    } catch (_) { /* keine Verbindung oder kein JSON: der Satz unten */ }
    if (ziel) { wechseln(); return; }
    laeuft = false;
    satz = text(antwort.grund) || karte.dataset.tFehler;
    zeigen();
    lesen(true);
  }

  knopf.addEventListener("click", anwenden);
  document.addEventListener("wb-ungespeichert", wechseln);
  document.addEventListener("mk-chat-stand", () => { lesen(false); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) lesen(false); });
  window.addEventListener("pageshow", (ereignis) => {        // aus dem Verlauf zurueck: das alte Ja ist vorbei
    if (!ereignis.persisted) return;
    laeuft = false;
    ziel = "";
    satz = "";
    zeigen();
    lesen(false);
  });
  lesen(false);
}());

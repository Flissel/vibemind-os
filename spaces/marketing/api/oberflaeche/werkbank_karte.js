"use strict";
// Karte "Vorgemerkt" ueber dem Chat der Pruefseite (22.12.2026): zeigt, was der Chat fuer das offene Video vorgemerkt
// hat, und schickt das Ja des Betreibers mit der Marke dessen, was er sieht.
// - Lesen (data-karte): beim Laden, nach jedem neu gezeichneten Stand des Chats (mk-chat-stand), beim Auf- und
//   Zuklappen des Chats und wenn die Seite wieder zu sehen ist; kein eigener Takt. Der Wunsch jeder Szene geht als
//   wb-entwuerfe an werkbank_pruefen.js. Kommt keine brauchbare Antwort, bleibt die Karte, wie sie ist.
// - Das Ja (data-ja, X-CSRF) dauert bis zu einigen Sekunden, darum ohne Frist. Es ist gesperrt, waehrend es laeuft und
//   solange auf der Seite etwas Ungespeichertes steht (data-ungespeichert, wb-ungespeichert): der Seitenwechsel
//   danach leert, was sie sich gemerkt hat. Ungesendeter Text im Chat sperrt es nicht, haelt aber den Wechsel auf;
//   lehnt der Server eine Bitte ab (data-bitte am Chat), bleibt die Seite mit dem Grund stehen, bis eine ankommt oder
//   das Chatfeld wieder geleert ist.
// - Es gilt dem Stand beim Druecken: aendert er sich bis zum Loslassen, geht nichts hinaus. Gleich nach neuem Inhalt
//   (RUHE_MS) zaehlt kein Klick. Ein Klick ohne Druecken (Vorlesehilfe) gilt dem gezeigten Stand; eine gehaltene
//   Taste zaehlt nur einmal.
// Text nur ueber textContent; Saetze und Adressen nur aus den Angaben der Karte (werkbank_karte.karte_html).
(function () {
  const ZIEL_ANFANG = "/oberflaeche/";
  const RUHE_MS = 500;
  const karte = document.querySelector(".chat-karte[data-karte]");
  if (!karte) return;
  const seite = document.querySelector(".werkbank.pruefen");
  const [liste, kosten, grenze, meldung, knopf] = [".karte-zeilen", ".karte-kosten", ".karte-grenze", ".karte-meldung",
    ".karte-ja"].map((auswahl) => karte.querySelector(auswahl));
  const leiste = karte.closest(".chat-leiste");
  const chat = leiste && leiste.querySelector("vm-chat");
  const klappe = leiste && leiste.querySelector(".chat-klappe");

  let stand = { marke: "", zeilen: [], kosten: "", grenze: "" };   // zuletzt gezeigte Antwort von data-karte
  let gestartet = 0;       // Lesevorgaenge bisher
  let gezeigt = 0;         // Nummer des juengsten, der angekommen ist: ein aelterer zaehlt danach nicht mehr
  let laeuft = false;      // ein Ja ist unterwegs oder angewendet
  let ziel = "";           // angewendet: dorthin geht es, sobald nichts Ungespeichertes mehr da ist
  let satz = "";           // Ergebnis des letzten Ja
  let satzAb = 0;          // Lesevorgaenge bis zu dieser Nummer lassen ihn stehen
  let ruhe = null;         // Wecker, solange kein Klick zaehlt
  let abgelehnt = false;   // seit dem Ja kam eine Bitte im Chat nicht an
  let gedrueckt = null;    // Marke beim Druecken; "": in der Ruhe gedrueckt; null: nicht gedrueckt

  const text = (wert) => (typeof wert === "string" ? wert : "");
  const sperre = () => (seite && seite.dataset.ungespeichert) || "";
  // Text im Eingabefeld des Chats, oder eine Bitte ist gerade unterwegs (vm-chat sperrt das Feld nur am Anfang)
  const chatOffen = () => {
    const feld = chat && chat.querySelector("textarea");
    return Boolean(feld && (feld.disabled || feld.value.trim() || chat.dataset.bitte === "unterwegs"));
  };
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
    let hinweis = satz;
    if (grund && (da || ziel)) hinweis = karte.dataset[grund === "t" ? "tT" : "tW"];
    else if (ziel && chatOffen()) hinweis = karte.dataset.tC;
    else if (ziel && abgelehnt) hinweis = karte.dataset.tCf;
    setzen(meldung, hinweis);
    knopf.hidden = !da;
    knopf.disabled = laeuft || !da || !stand.marke || grund !== "";
    // Nicht disabled: der Klick soll ankommen und den Satz zeigen, statt still zu verschwinden
    if (ruhe === null) knopf.removeAttribute("aria-disabled"); else knopf.setAttribute("aria-disabled", "true");
    karte.hidden = !da && !ziel && !satz;
  }

  function uebernehmen(j) {
    const zeilen = j.zeilen.filter((z) => z && typeof z === "object");
    const vorher = stand;
    stand = { marke: text(j.marke), zeilen, kosten: text(j.kosten), grenze: text(j.grenze) };
    const neueZeilen = JSON.stringify(zeilen) !== JSON.stringify(vorher.zeilen);
    if (neueZeilen) liste.replaceChildren(...zeilen.map(zeile));
    if (neueZeilen || stand.kosten !== vorher.kosten || stand.grenze !== vorher.grenze) {
      clearTimeout(ruhe);
      ruhe = setTimeout(() => { ruhe = null; zeigen(); }, RUHE_MS);
    }
    setzen(kosten, stand.kosten);
    setzen(grenze, stand.grenze);
    grenze.hidden = !stand.grenze;
  }

  async function lesen() {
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
    if (nummer > satzAb && text(j.marke) !== stand.marke) satz = "";      // die Karte ist eine andere: erledigt
    uebernehmen(j);
    zeigen();
    const entwuerfe = (Array.isArray(j.entwuerfe) ? j.entwuerfe : []).filter(Boolean);
    document.dispatchEvent(new CustomEvent("wb-entwuerfe", {
      detail: entwuerfe.map((z) => ({ ...z, angewendet: ziel !== "" })),
    }));
  }

  function wechseln() {
    zeigen();
    if (!ziel || sperre() || chatOffen() || abgelehnt) return false;
    location.assign(ziel);
    return true;
  }

  function druecken() {
    gedrueckt = ruhe === null ? stand.marke : "";
  }

  async function anwenden() {
    const gesehen = gedrueckt === null ? stand.marke : gedrueckt;
    gedrueckt = null;
    if (laeuft || knopf.disabled) return;
    if (ruhe !== null || gesehen !== stand.marke) {
      satz = karte.dataset.tGeaendert;
      satzAb = gestartet;
      zeigen();
      return;
    }
    laeuft = true;
    abgelehnt = false;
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
    if (ziel) {
      if (!wechseln()) lesen();             // die Seite bleibt noch: ihre Felder sollen das Angewendete kennen
      return;
    }
    laeuft = false;
    satz = text(antwort.grund) || karte.dataset.tFehler;
    satzAb = gestartet + 1;                 // auch das Lesen gleich hier: es zeigt den Stand zu diesem Satz
    zeigen();
    lesen();
  }

  knopf.addEventListener("pointerdown", druecken);
  knopf.addEventListener("keydown", (ereignis) => {
    if (ereignis.key !== "Enter" && ereignis.key !== " ") return;
    if (ereignis.repeat) ereignis.preventDefault(); else druecken();
  });
  knopf.addEventListener("click", anwenden);
  document.addEventListener("wb-ungespeichert", wechseln);
  if (chat) {
    chat.addEventListener("input", () => {
      if (!chatOffen()) abgelehnt = false;
      wechseln();
    });
    chat.addEventListener("mk-chat-bitte", () => {
      if (chat.dataset.bitte !== "unterwegs") abgelehnt = laeuft && chat.dataset.bitte === "fehler";
      wechseln();
    });
    chat.addEventListener("vm-chat-paar", wechseln);
  }
  if (klappe) klappe.addEventListener("click", lesen);
  document.addEventListener("mk-chat-stand", lesen);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) lesen(); });
  window.addEventListener("pageshow", (ereignis) => {        // aus dem Verlauf zurueck: das alte Ja ist vorbei
    if (!ereignis.persisted) return;
    laeuft = false;
    ziel = "";
    satz = "";
    zeigen();
    lesen();
  });
  lesen();
}());

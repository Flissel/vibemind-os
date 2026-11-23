"use strict";
// Liest nur. Alle Inhalte kommen als Text in die Seite (textContent), nie als HTML.

const NAMEN = { annahme: "Annahme", plan: "Plan", bau: "Bau", pruefung: "Prüfung", abschluss: "Abschluss" };
const ZUSTAND = { wartet: "wartet", laeuft: "läuft", fertig: "fertig", fehlgeschlagen: "fehlgeschlagen",
                  abgebrochen: "abgebrochen" };
let gewaehlt = null;

function el(art, text, klasse) {
  const e = document.createElement(art);
  if (text !== undefined && text !== null) e.textContent = text;
  if (klasse) e.className = klasse;
  return e;
}

function leeren(knoten) {
  while (knoten.firstChild) knoten.removeChild(knoten.firstChild);
}

function kurzform(stand) {
  const k = stand.kurz;
  if (!k) return `${NAMEN[stand.stufe] || stand.stufe} · ${ZUSTAND[stand.zustand] || stand.zustand}`;
  const paket = k.pakete_gesamt ? ` · Paket ${k.paket_nr} von ${k.pakete_gesamt}` : "";
  return `${NAMEN[k.stufe] || k.stufe}${paket} · ${ZUSTAND[k.zustand] || k.zustand}`;
}

function zeigeListe(daten) {
  const liste = document.getElementById("liste");
  leeren(liste);
  document.getElementById("leer").hidden = daten.auftraege.length > 0;
  for (const a of daten.auftraege) {
    const knopf = el("button", a.titel || a.auftrag);
    knopf.type = "button";
    knopf.setAttribute("aria-current", String(a.auftrag === gewaehlt));
    const herkunft = a.herkunft === "getippt" ? "getippt" : "Entwurf";
    knopf.appendChild(el("small", `${herkunft} · ${kurzform(a)}`));
    knopf.addEventListener("click", () => { gewaehlt = a.auftrag; laden(); });
    const zeile = el("li");
    zeile.appendChild(knopf);
    liste.appendChild(zeile);
  }
}

function zeigeStand(stand) {
  document.getElementById("titel").textContent = stand.titel || "Project Space";
  document.getElementById("kurz").textContent = kurzform(stand);

  const stufen = document.getElementById("stufen");
  leeren(stufen);
  for (const s of stand.stufen || []) {
    const zeile = el("li", NAMEN[s.stufe] || s.stufe);
    zeile.dataset.zustand = s.zustand;
    zeile.appendChild(el("small", ZUSTAND[s.zustand] || s.zustand));
    stufen.appendChild(zeile);
  }

  const fehler = document.getElementById("fehler");
  fehler.hidden = !stand.fehler;
  fehler.textContent = stand.fehler || "";

  const hinweise = document.getElementById("hinweise");
  leeren(hinweise);
  for (const h of stand.hinweise || []) hinweise.appendChild(el("li", h));
  if (stand.art === "engine" && !stand.angestossen && stand.zustand === "wartet") {
    hinweise.appendChild(el("li", "Der Auftrag ist angelegt, der Erzeuger ist noch nicht gestartet."));
  }

  const pakete = document.getElementById("pakete");
  leeren(pakete);
  for (const p of stand.pakete || []) {
    const karte = el("div", null, "paket");
    karte.dataset.zustand = p.zustand;
    karte.appendChild(el("h3", `${p.paket} ${p.titel}`));
    karte.appendChild(el("p", `Bau: ${ZUSTAND[p.bau] || p.bau} · Prüfung: ${ZUSTAND[p.pruefung] || p.pruefung}`));
    if (p.dateien && p.dateien.length) {
      const zeile = el("p", "Dateien: ");
      zeile.appendChild(el("code", p.dateien.join(", ")));
      karte.appendChild(zeile);
    }
    for (const x of p.pruefungen || []) {
      // Eine Prüfung, die noch nicht gelaufen ist, ist nicht "nicht bestanden".
      const offen = x.ausgefuehrt === false
        || (x.ausgefuehrt === undefined && p.pruefung !== "fertig" && p.pruefung !== "fehlgeschlagen");
      const zeile = el("p", offen ? "Noch nicht geprüft: " : x.bestanden ? "Bestanden: " : "Nicht bestanden: ");
      zeile.appendChild(el("code", x.befehl));
      karte.appendChild(zeile);
    }
    if (p.fehler) karte.appendChild(el("p", p.fehler, "warnung"));
    pakete.appendChild(karte);
  }
}

function zeigeErgebnis(ergebnis) {
  const rahmen = document.getElementById("ergebnis");
  rahmen.hidden = !ergebnis;
  const werte = document.getElementById("ergebnis-werte");
  leeren(werte);
  if (!ergebnis) return;
  const zeilen = [
    ["Zielordner", ergebnis.zielordner, true],
    ["Start", ergebnis.start, true],
    ["Dateien", (ergebnis.dateien || []).join(", "), true],
    ["Prüfung", ergebnis.pruefung && ergebnis.pruefung.bestanden ? "bestanden" : "nicht bestanden", false],
    ["Befehl", ergebnis.pruefung ? ergebnis.pruefung.befehl : "", true],
    ["Dauer", ergebnis.dauer_s ? `${ergebnis.dauer_s} s` : "", false],
    ["Bericht", ergebnis.bericht, false],
  ];
  for (const [name, wert, alsCode] of zeilen) {
    if (!wert) continue;
    werte.appendChild(el("dt", name));
    const dd = el("dd");
    dd.appendChild(alsCode ? el("code", wert) : document.createTextNode(wert));
    werte.appendChild(dd);
  }
}

async function holen(pfad) {
  const antwort = await fetch(pfad, { cache: "no-store" });
  return { ok: antwort.ok, daten: await antwort.json() };
}

async function laden() {
  try {
    const liste = await holen("/api/liste");
    if (liste.ok) zeigeListe(liste.daten);
    const frage = gewaehlt ? `?auftrag=${encodeURIComponent(gewaehlt)}` : "";
    const stand = await holen(`/api/stand${frage}`);
    if (stand.ok) {
      gewaehlt = gewaehlt || stand.daten.auftrag;
      zeigeStand(stand.daten);
      const ergebnis = stand.daten.zustand === "fertig"
        ? await holen(`/api/ergebnis?auftrag=${encodeURIComponent(stand.daten.auftrag)}`) : null;
      zeigeErgebnis(ergebnis && ergebnis.ok ? ergebnis.daten : null);
    }
    document.getElementById("verbindung").textContent = "";
  } catch (fehler) {
    document.getElementById("verbindung").textContent = "Der Dienst des Project Space antwortet nicht.";
  }
}

laden();
setInterval(laden, 2000);

"use strict";
// Liest nur. Alle Inhalte kommen als Text in die Seite (textContent), nie als HTML.

const STUFE = { annahme: "Annahme", plan: "Plan", bau: "Bau", pruefung: "Prüfung", abschluss: "Abschluss" };
const ZUSTAND = { wartet: "wartet", laeuft: "läuft", fertig: "fertig", ungeprueft: "ungeprüft",
                  fehlgeschlagen: "gescheitert", abgebrochen: "abgebrochen" };
const GEBAUT = ["fertig", "ungeprueft"];
const APP_NAME = "Die App starten und prüfen";
let gewaehlt = null;
let gewaehltZustand = null;      // Zustand des gewählten Laufs, für den Vorschau-Knopf
let oberflaechen = {};

function el(art, text, klasse) {
  const e = document.createElement(art);
  if (text !== undefined && text !== null) e.textContent = text;
  if (klasse) e.className = klasse;
  return e;
}

function leeren(knoten) {
  while (knoten.firstChild) knoten.removeChild(knoten.firstChild);
}

function pille(zustand) {
  const p = el("span", ZUSTAND[zustand] || zustand, "pille");
  p.dataset.zustand = zustand;
  return p;
}

function dauer(sekunden) {
  if (sekunden === null || sekunden === undefined || isNaN(sekunden)) return "";
  const s = Math.max(0, Math.round(Number(sekunden)));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${s % 60} s`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

function zeitpunkt(sekunden) {
  if (!sekunden) return "";
  const d = new Date(Number(sekunden) * 1000);
  const heute = new Date();
  const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === heute.toDateString()) return `heute ${uhr}`;
  return `${d.toLocaleDateString("de-DE", { day: "numeric", month: "short" })} ${uhr}`;
}

// Name eines Pakets ohne Kennung; ein aelterer Dienst liefert noch kein "name".
function paketname(p) {
  if (p.name) return p.name;
  if (p.paket === "APP") return APP_NAME;
  const titel = String(p.titel || "");
  return p.paket && titel.startsWith(p.paket) ? titel.slice(p.paket.length).trim() : titel || p.paket || "";
}

function wasGeprueft(befehl) {
  const b = String(befehl || "");
  if (/^npm start\b/.test(b)) return "Die App startet und antwortet";
  if (/^npm test\b/.test(b)) return "Alle Tests des Projekts";
  if (/test/.test(b)) return "Tests dieses Pakets";
  return "Prüfung";
}

function laufzeile(stand) {
  const k = stand.kurz || {};
  if (stand.zustand === "laeuft" || stand.zustand === "wartet") {
    const paket = k.pakete_gesamt ? ` · Paket ${k.paket_nr} von ${k.pakete_gesamt}` : "";
    return `${STUFE[k.stufe || stand.stufe] || stand.stufe}${paket}`;
  }
  return [zeitpunkt(stand.angelegt), dauer(stand.dauer_s)].filter(Boolean).join(" · ");
}

function zeigeListe(daten) {
  const liste = document.getElementById("liste");
  leeren(liste);
  document.getElementById("leer").hidden = daten.auftraege.length > 0;
  for (const a of daten.auftraege) {
    const knopf = el("button");
    knopf.type = "button";
    knopf.setAttribute("aria-current", String(a.auftrag === gewaehlt));
    knopf.appendChild(el("span", a.titel || "Ohne Titel", "name"));
    const zeile = el("span", null, "zeile");
    zeile.appendChild(pille(a.zustand));
    zeile.appendChild(el("small", laufzeile(a)));
    knopf.appendChild(zeile);
    knopf.addEventListener("click", () => { waehle(a.auftrag, a.titel); laden(); });
    const li = el("li");
    li.appendChild(knopf);
    liste.appendChild(li);
  }
}

// ── Prüfung durch den App-Tester: Zustand in Worten und die Zusammenfassung im Kopf ──

const REPARATUREN_MAX = 3;
const PRUEFUNG_AKTIV = ["wartet_auf_sandbox", "in_pruefung", "in_reparatur"];
const PRUEFUNG_ZUSTAND = {
  wartet_auf_sandbox: "wartet auf die Sandbox", in_pruefung: "der App-Tester prüft die App",
  in_reparatur: "die App wird repariert", fertig_zum_testen: "fertig zum Testen",
  gescheitert: "nicht bestanden", nicht_geprueft: "nicht geprüft",
};

function pruefsatz(stand) {
  const p = stand.pruefung;
  if (!p || typeof p !== "object") return "";
  // runde zaehlt die Pruefdurchgaenge; waehrend in_reparatur laeuft die Reparatur dieser Runde schon.
  const runde = Number(p.runde || 0);
  const n = Math.min(REPARATUREN_MAX, Math.max(0, p.zustand === "in_reparatur" ? runde : runde - 1));
  const wort = PRUEFUNG_ZUSTAND[p.zustand] || "";
  return `Prüfung, Reparatur ${n} von ${REPARATUREN_MAX}${wort ? `: ${wort}` : ""}.`;
}

function gesamtsatz(stand, ergebnis) {
  const p = stand.pruefung;
  const pruef = pruefsatz(stand);
  if (!pruef) return satz(stand, ergebnis);
  if (PRUEFUNG_AKTIV.includes(p.zustand)) return pruef;
  return `${satz(stand, ergebnis)} ${pruef}`;
}

function satz(stand, ergebnis) {
  const pakete = stand.pakete || [];
  const k = stand.kurz || {};
  if (stand.zustand === "fertig") {
    const zeit = dauer(stand.dauer_s || (ergebnis && ergebnis.dauer_s));
    const geprueft = ergebnis && ergebnis.pruefung && ergebnis.pruefung.bestanden ? " Die Abnahme ist bestanden." : "";
    return `Fertig${zeit ? ` in ${zeit}` : ""}.${geprueft}`;
  }
  if (stand.zustand === "ungeprueft") return (stand.abnahme && stand.abnahme.satz) || "Gebaut, aber ungeprüft.";
  if (stand.zustand === "laeuft" && stand.abnahme && stand.abnahme.zustand === "laeuft") return stand.abnahme.satz;
  if (stand.zustand === "fehlgeschlagen") return stand.fehler || "Der Lauf ist gescheitert.";
  if (stand.zustand === "abgebrochen") return "Der Lauf wurde abgebrochen.";
  if (stand.zustand === "laeuft") {
    const aktuell = pakete.find((p) => p.zustand !== "fertig");
    const wo = aktuell && k.pakete_gesamt ? `, Paket ${k.paket_nr} von ${k.pakete_gesamt}: ${paketname(aktuell)}` : "";
    const seit = stand.angelegt ? dauer(Date.now() / 1000 - Number(stand.angelegt)) : "";
    return `Läuft${seit ? ` seit ${seit}` : ""} – ${STUFE[stand.stufe] || stand.stufe}${wo}.`;
  }
  if (stand.art === "engine" && !stand.angestossen) return "Der Lauf ist angelegt, der Erzeuger ist noch nicht gestartet.";
  return "Wartet auf den Start.";
}

function meta(stand) {
  const teile = [];
  if (stand.angelegt) teile.push(`angelegt ${zeitpunkt(stand.angelegt)}`);
  teile.push(stand.herkunft === "getippt" ? "aus einem getippten Satz" : "aus einem Entwurf");
  const n = (stand.pakete || []).length;
  if (n) teile.push(`${n} ${n === 1 ? "Paket" : "Pakete"}`);
  if (stand.modellaufrufe_erwartet) {
    const bis = stand.modellaufrufe_hoechstens ? ` bis ${stand.modellaufrufe_hoechstens}` : "";
    teile.push(`${stand.modellaufrufe_erwartet}${bis} Modellaufrufe vorgesehen`);
  }
  return teile.join(" · ");
}

function zeigeStand(stand, ergebnis) {
  document.getElementById("lauf").hidden = false;
  gewaehltZustand = stand.zustand;
  zeigeStartKnopf();
  zeigeCustom(stand);
  const karte = document.querySelector(".zusammenfassung");
  karte.dataset.zustand = stand.zustand;
  document.getElementById("titel").textContent = stand.titel || "Ohne Titel";
  const z = document.getElementById("zustand");
  z.textContent = ZUSTAND[stand.zustand] || stand.zustand;
  z.dataset.zustand = stand.zustand;
  document.getElementById("satz").textContent = gesamtsatz(stand, ergebnis);
  document.getElementById("meta").textContent = meta(stand);

  const grund = document.getElementById("grund");
  grund.hidden = !(stand.zustand === "fehlgeschlagen" && stand.fehler_grund);
  document.getElementById("grund-text").textContent = stand.fehler_grund || "";

  const hinweise = document.getElementById("hinweise");
  leeren(hinweise);
  for (const h of stand.hinweise || []) hinweise.appendChild(el("li", h));

  const stufen = document.getElementById("stufen");
  leeren(stufen);
  for (const s of stand.stufen || []) {
    const li = el("li");
    li.dataset.zustand = s.zustand;
    li.appendChild(el("span", STUFE[s.stufe] || s.stufe, "name"));
    li.appendChild(el("span", ZUSTAND[s.zustand] || s.zustand));
    stufen.appendChild(li);
  }

  const start = document.getElementById("start");
  const befehl = ergebnis && ergebnis.start;
  start.hidden = !befehl;
  if (befehl) {
    document.getElementById("start-befehl").textContent = befehl;
    document.getElementById("start-ordner").textContent = ergebnis.zielordner || "";
    const ok = ergebnis.pruefung && ergebnis.pruefung.bestanden;
    document.getElementById("start-pruefung").textContent = ok
      ? "✓ Geprüft: Die App startet mit diesem Befehl und antwortet."
      : "Die Prüfung des Starts ist nicht bestanden.";
  }

  document.getElementById("pakete-titel").textContent = GEBAUT.includes(stand.zustand) ? "Was gebaut wurde"
    : stand.zustand === "laeuft" || stand.zustand === "wartet" ? "Was gebaut wird" : "Die Pakete";
  const pakete = document.getElementById("pakete");
  leeren(pakete);
  (stand.pakete || []).forEach((p, i) => pakete.appendChild(paketzeile(p, i + 1)));
}

function paketzeile(p, nr) {
  const li = el("li");
  li.dataset.zustand = p.zustand;
  li.appendChild(el("span", String(nr), "nr"));

  const kopf = el("div", null, "kopfzeile");
  // Nur der Name; die Kennung des Pakets (AP-01) steht nicht auf der Seite.
  kopf.appendChild(el("h3", paketname(p)));
  kopf.appendChild(pille(p.zustand));
  li.appendChild(kopf);

  if (p.dateien && p.dateien.length) {
    const chips = el("div", null, "chips");
    for (const d of p.dateien) chips.appendChild(el("code", d));
    li.appendChild(chips);
  } else if (p.zustand === "abgebrochen") {
    li.appendChild(el("p", "Nicht mehr begonnen, weil ein früheres Paket gescheitert ist.", "text"));
  }

  const pruefungen = el("div");
  for (const x of p.pruefungen || []) {
    // Eine Prüfung, die noch nicht gelaufen ist, ist nicht "nicht bestanden".
    const offen = x.ausgefuehrt === false
      || (x.ausgefuehrt === undefined && p.pruefung !== "fertig" && p.pruefung !== "fehlgeschlagen");
    const was = wasGeprueft(x.befehl);
    const zeile = el("p", offen ? `○ ${was}: noch nicht geprüft` : x.bestanden ? `✓ ${was}: bestanden`
      : `✕ ${was}: nicht bestanden`, "pruefzeile");
    zeile.dataset.ok = offen ? "offen" : String(Boolean(x.bestanden));
    // Der Befehl steht nur im Hinweis beim Darüberfahren, nicht als Text.
    if (x.befehl) zeile.title = `Befehl: ${x.befehl}`;
    pruefungen.appendChild(zeile);
  }
  if (pruefungen.firstChild) li.appendChild(pruefungen);
  return li;
}

async function holen(pfad) {
  const antwort = await fetch(pfad, { cache: "no-store" });
  return { ok: antwort.ok, daten: await antwort.json() };
}

async function laden() {
  try {
    if (await pruefeDienst()) return;   // die Seite laedt gerade neu
    const liste = await holen("/api/liste");
    if (liste.ok) zeigeListe(liste.daten);
    const frage = gewaehlt ? `?auftrag=${encodeURIComponent(gewaehlt)}` : "";
    const stand = await holen(`/api/stand${frage}`);
    if (stand.ok) {
      if (!gewaehlt) waehle(stand.daten.auftrag, stand.daten.titel);
      const ergebnis = GEBAUT.includes(stand.daten.zustand)
        ? await holen(`/api/ergebnis?auftrag=${encodeURIComponent(stand.daten.auftrag)}`) : null;
      zeigeStand(stand.daten, ergebnis && ergebnis.ok ? ergebnis.daten : null);
      if (liste.ok) zeigeListe(liste.daten);
      await ladeCustom(stand.daten);
      await ladeLaufsicht(stand.daten);
    } else {
      document.getElementById("lauf").hidden = true;
    }
    document.getElementById("verbindung").textContent = "";
  } catch (fehler) {
    document.getElementById("verbindung").textContent = "Der Dienst des Project Space antwortet nicht.";
  }
}

// ── Laufsicht: Fortschritt, Aufgaben, Protokoll (wie früher im Engine-Dashboard, aber aus den Dateien) ──

let gewaehltTitel = "";
let reiter = "ueberblick";
let protokollAb = null;          // nächstes Byte des Protokolls; null = von vorn
let protokollFuer = null;        // für welchen Lauf das Protokoll im Fenster steht
const PROTOKOLL_MAX = 200000;    // so viele Zeichen bleiben höchstens im Fenster
const verlaeufe = new Map();     // Vibe-Coder: Verlauf je Lauf, nur im Speicher

function waehle(auftrag, titel) {
  if (auftrag === gewaehlt) return;
  gewaehlt = auftrag;
  gewaehltTitel = titel || "";
  protokollAb = null;
  protokollFuer = null;
  leeren(document.getElementById("protokoll"));
  zeigeChat();
}

function zeigeFortschritt(daten, zustand) {
  const box = document.getElementById("fortschritt");
  box.hidden = !daten || !daten.gesamt;
  if (box.hidden) return;
  const fuellung = document.getElementById("balken-fuellung");
  fuellung.style.width = `${daten.anteil}%`;
  document.getElementById("balken").setAttribute("aria-valuenow", String(daten.anteil));
  box.dataset.zustand = zustand || "";
  const teile = [`${daten.fertig} von ${daten.gesamt} Aufgaben fertig`];
  if (daten.laeuft) teile.push(`${daten.laeuft} läuft`);
  if (daten.fehlgeschlagen) teile.push(`${daten.fehlgeschlagen} gescheitert`);
  document.getElementById("fortschritt-text").textContent = teile.join(" · ");
}

function zeigeAufgaben(daten) {
  const ziel = document.getElementById("aufgaben");
  leeren(ziel);
  const pakete = (daten && daten.pakete) || [];
  document.getElementById("aufgaben-leer").hidden = pakete.some((p) => p.aufgaben.length);
  for (const paket of pakete) {
    const karte = el("article", null, "karte aufgabenpaket");
    karte.appendChild(el("h3", paket.name));
    const liste = el("ol", null, "aufgabenliste");
    for (const a of paket.aufgaben) {
      const li = el("li");
      li.dataset.zustand = a.zustand;
      li.appendChild(pille(a.zustand));
      li.appendChild(el("span", a.art, "art"));
      if (a.dateien.length) {
        const chips = el("span", null, "chips");
        for (const d of a.dateien) chips.appendChild(el("code", d));
        li.appendChild(chips);
      }
      if (a.versuche) li.appendChild(el("small", `${a.versuche + 1}. Versuch`, "leise"));
      if (a.befehl) li.title = `Befehl: ${a.befehl}`;
      if (a.fehler) li.appendChild(el("p", a.fehler, "aufgabe-fehler"));
      liste.appendChild(li);
    }
    karte.appendChild(liste);
    ziel.appendChild(karte);
  }
}

async function ladeProtokoll(auftrag) {
  const fenster = document.getElementById("protokoll");
  if (protokollFuer !== auftrag) { protokollAb = null; leeren(fenster); protokollFuer = auftrag; }
  const ab = protokollAb === null ? "" : `&ab=${protokollAb}`;
  const antwort = await holen(`/api/protokoll?auftrag=${encodeURIComponent(auftrag)}${ab}`);
  if (!antwort.ok || protokollFuer !== auftrag) return;
  const d = antwort.daten;
  if (d.neu) leeren(fenster);
  if (d.text) fenster.appendChild(document.createTextNode(d.text));
  if (fenster.textContent.length > PROTOKOLL_MAX) {
    const rest = fenster.textContent.slice(-PROTOKOLL_MAX);
    leeren(fenster);
    fenster.appendChild(document.createTextNode(rest.slice(rest.indexOf("\n") + 1)));
  }
  protokollAb = d.weiter;
  const kb = Math.round((d.groesse || 0) / 1024);
  document.getElementById("protokoll-satz").textContent = d.satz
    || (d.gekuerzt ? `Ende des Protokolls (${kb} KB, ältere Zeilen ausgelassen)` : `Protokoll (${kb} KB)`);
  if (document.getElementById("protokoll-folgen").checked) fenster.scrollTop = fenster.scrollHeight;
}

let letzteAufgaben = 0;
async function ladeLaufsicht(stand) {
  const auftrag = stand.auftrag;
  const laeuft = stand.zustand === "laeuft" || stand.zustand === "wartet";
  // Ein fertiger Lauf ändert sich nicht mehr: dann reicht es, alle 10 s nachzusehen.
  if (laeuft || reiter === "aufgaben" || Date.now() - letzteAufgaben > 10000 || protokollFuer !== auftrag) {
    const aufgaben = await holen(`/api/aufgaben?auftrag=${encodeURIComponent(auftrag)}`);
    letzteAufgaben = Date.now();
    if (aufgaben.ok) {
      zeigeFortschritt(aufgaben.daten, stand.zustand);
      zeigeAufgaben(aufgaben.daten);
    }
  }
  if (reiter === "protokoll" && (laeuft || protokollFuer !== auftrag)) await ladeProtokoll(auftrag);
  if (reiter === "pruefung") await ladePruefung(auftrag);
}

// ── Reiter Prüfung: Runden des App-Testers, je Funktion ✓ oder ✗, Screenshot, Konsole, Netz, Reparatur ──
// Alles, was hier ankommt, stammt von einem Agenten, der eine fremde App angesehen hat: nur als Text
// (textContent) in die Seite, nie als HTML. Die einzige Adresse ist das Bild, aus geprüften Zahlen und Namen.

const BILD_NAME = /^[0-9]{1,3}\.png$/;
let pruefungGezeigt = "";          // letzter gezeigter Stand (JSON); nur bei Änderung neu zeichnen
let pruefungFuer = null;           // für welchen Lauf er gilt
const zurueckgenommen = new Set(); // Reparaturen, die schon zurückgenommen wurden (nur in dieser Sitzung)

function bildAdresse(auftrag, runde, name) {
  const nr = Number(runde);
  if (!Number.isInteger(nr) || nr < 1 || nr > REPARATUREN_MAX + 1 || !BILD_NAME.test(String(name))) return null;
  return `/api/pruefung/bild?auftrag=${encodeURIComponent(auftrag)}&runde=${nr}&datei=${encodeURIComponent(name)}`;
}

function bildDetails(auftrag, runde, name) {
  const adresse = bildAdresse(auftrag, runde, name);
  if (!adresse) return null;
  const d = el("details", null, "pruefbild");
  d.appendChild(el("summary", "Screenshot ansehen"));
  // Das Bild wird erst beim Aufklappen geladen.
  d.addEventListener("toggle", () => {
    if (!d.open || d.querySelector("img")) return;
    const bild = document.createElement("img");
    bild.alt = "Screenshot der geprüften App";
    bild.loading = "lazy";
    bild.src = adresse;
    d.appendChild(bild);
  });
  return d;
}

function listeAus(titel, eintraege) {
  const d = el("details", null, "pruefliste");
  d.appendChild(el("summary", `${titel} (${eintraege.length})`));
  const ul = el("ul");
  for (const e of eintraege) ul.appendChild(el("li", String(e)));
  d.appendChild(ul);
  return d;
}

async function repariereZurueck(auftrag, commit, knopf, meldung) {
  knopf.disabled = true;
  meldung.hidden = false;
  try {
    // Dieselbe Rücknahme wie beim Vibe-Coder; der Dienst prüft Schalter und Zug.
    const antwort = await sendeSeite("/seite/vibe/rueckgaengig", { auftrag, commit });
    if (antwort.ok) {
      zurueckgenommen.add(commit);
      meldung.textContent = antwort.daten.text || "Die Reparatur wurde zurückgenommen.";
    } else {
      knopf.disabled = false;
      meldung.textContent = antwort.daten.satz || "Rückgängig hat nicht geklappt.";
    }
  } catch (fehler) {
    knopf.disabled = false;
    meldung.textContent = "Der Dienst antwortet nicht.";
  }
}

function rundenkarte(auftrag, lauf, bericht, beendet) {
  const li = el("li", null, "karte pruefrunde");
  const befund = bericht && bericht.befund;
  const kopf = el("div", null, "zeile");
  kopf.appendChild(el("h3", `Runde ${lauf.runde}`));
  // Ist die Pruefung vorbei (oder nach einem Neustart geschlossen), ist eine Runde ohne Befund nicht mehr offen.
  let ergebnis = beendet ? "nicht geprüft" : "noch offen";
  let zustand = beendet ? "fehlgeschlagen" : "laeuft";
  // Funktionen, die der Tester nicht prüfen konnte (die Schleife zählt sie nicht als Fehler der App).
  const ungeprueft = Array.isArray(lauf.nicht_geprueft) ? lauf.nicht_geprueft : [];
  if (befund) {
    const gruen = lauf.gruen === true || (befund.gesamt === "gruen" && !befund.unvollstaendig);
    ergebnis = gruen ? (ungeprueft.length ? `bestanden, ${ungeprueft.length} nicht geprüft` : "bestanden")
      : "nicht bestanden";
    zustand = gruen ? "fertig" : "fehlgeschlagen";
  } else if (lauf.befund_verweis === null && lauf.abnahme === "fehlgeschlagen") {
    ergebnis = "die Abnahme war rot; getestet wurde nicht";
    zustand = "fehlgeschlagen";
  }
  const p = el("span", ergebnis, "pille");
  p.dataset.zustand = zustand;
  kopf.appendChild(p);
  li.appendChild(kopf);

  if (befund) {
    if (befund.unvollstaendig) li.appendChild(el("p", befund.grund || "Der Befund ist unvollständig.", "aufgabe-fehler"));
    const liste = el("ul", null, "funktionen");
    for (const f of befund.funktionen) {
      const ok = f.ergebnis === "bestanden";
      const offen = !ok && ungeprueft.includes(f.name);
      const zeile = el("li");
      zeile.dataset.ok = offen ? "offen" : String(ok);
      zeile.appendChild(el("span", `${ok ? "✓" : offen ? "–" : "✗"} ${f.name}${offen ? " (nicht geprüft)" : ""}`,
        "pruefzeile"));
      if (!ok && f.fehler) zeile.appendChild(el("p", f.fehler, "aufgabe-fehler"));
      if (f.schritte.length) zeile.appendChild(listeAus("Schritte", f.schritte));
      if (bericht.bilder.includes(f.screenshot)) {
        const bild = bildDetails(auftrag, lauf.runde, f.screenshot);
        if (bild) zeile.appendChild(bild);
      }
      liste.appendChild(zeile);
    }
    li.appendChild(liste);
    if (befund.konsole.length) li.appendChild(listeAus("Fehler der Konsole", befund.konsole));
    if (befund.netz.length) li.appendChild(listeAus("Fehler im Netz", befund.netz));
  }

  if (lauf.commit) {
    const rep = el("div", null, "reparatur");
    rep.appendChild(el("p", `Danach repariert (Reparatur ${lauf.runde} von ${REPARATUREN_MAX}).`, "meta"));
    const meldung = el("p", null, "meta");
    meldung.hidden = true;
    const knopf = el("button", "Rückgängig", "leise-knopf");
    knopf.type = "button";
    knopf.disabled = zurueckgenommen.has(lauf.commit);
    knopf.addEventListener("click", () => repariereZurueck(auftrag, lauf.commit, knopf, meldung));
    rep.appendChild(knopf);
    rep.appendChild(meldung);
    li.appendChild(rep);
  }
  return li;
}

async function ladePruefung(auftrag) {
  const antwort = await holen(`/api/pruefung?auftrag=${encodeURIComponent(auftrag)}`);
  if (auftrag !== gewaehlt) return;
  if (!antwort.ok) {
    // Nichts Altes eines anderen Laufs stehen lassen.
    pruefungFuer = auftrag;
    pruefungGezeigt = "";
    document.getElementById("pruefung-satz").textContent = "Die Prüfung ließ sich gerade nicht laden.";
    leeren(document.getElementById("pruefung-runden"));
    return;
  }
  const roh = JSON.stringify(antwort.daten);
  if (pruefungFuer === auftrag && roh === pruefungGezeigt) return;
  pruefungFuer = auftrag;
  pruefungGezeigt = roh;
  const stand = antwort.daten.pruefung;
  const satzKnoten = document.getElementById("pruefung-satz");
  satzKnoten.textContent = stand
    ? [pruefsatz({ pruefung: stand }), stand.satz].filter(Boolean).join(" ")
    : "Für diesen Lauf gibt es noch keine Prüfung durch den App-Tester.";
  const ziel = document.getElementById("pruefung-runden");
  leeren(ziel);
  const berichte = new Map((antwort.daten.runden || []).map((r) => [r.runde, r]));
  const laeufe = stand && Array.isArray(stand.runden) ? stand.runden : [];
  for (const lauf of laeufe) {
    const beendet = !["wartet_auf_sandbox", "in_pruefung", "in_reparatur"].includes(stand.zustand);
    ziel.appendChild(rundenkarte(auftrag, lauf, berichte.get(lauf.runde) || { befund: null, bilder: [] }, beendet));
  }
}

function zeigeReiter(name) {
  reiter = name;
  for (const knopf of document.querySelectorAll(".reiter button")) {
    knopf.setAttribute("aria-selected", String(knopf.dataset.reiter === name));
  }
  for (const teil of ["ueberblick", "aufgaben", "protokoll", "pruefung"]) {
    document.getElementById(`reiter-${teil}`).hidden = teil !== name;
  }
  if (name === "protokoll" && gewaehlt) ladeProtokoll(gewaehlt);
  if (name === "pruefung" && gewaehlt) ladePruefung(gewaehlt);
}
for (const knopf of document.querySelectorAll(".reiter button")) {
  knopf.addEventListener("click", () => zeigeReiter(knopf.dataset.reiter));
}

// ── Vibe-Coder: ein Satz wird ein Zug der Claude-Code-CLI im Ordner der App (V2/V3) ──
// Der Dienst entscheidet, ob Nachbessern angeschlossen ist (Schalter CODING_VIBE_AN, Vorgabe aus);
// sonst kommt ehrlich "nicht angeschlossen" zurück. Ein Zug kann Minuten dauern.

const chat = document.getElementById("chat");
const NICHT_ANGESCHLOSSEN = "Nachbessern ist noch nicht angeschlossen. Ich habe deinen Satz nur angezeigt; "
  + "an der App wurde nichts geändert.";

function alsChat(p, auftrag) {
  const zeilen = [];
  if (p.dateien && p.dateien.length) zeilen.push(`Geändert: ${p.dateien.join(", ")}`);
  for (const b of p.befehle || []) {
    zeilen.push(b.ausgefuehrt ? `In der Sandbox: ${b.befehl} → ${b.code === 0 ? "ok" : `Code ${b.code}`}`
      : `Nicht ausgeführt: ${b.befehl} (${b.grund || "unbekannt"})`);
  }
  if (p.aufrufe) zeilen.push(`${p.aufrufe} ${p.aufrufe === 1 ? "Aufruf" : "Aufrufe"} über das Abo`);
  if (p.vorschau) zeilen.push(p.vorschau);
  const knopf = p.commit && p.satz !== "Rückgängig"
    ? { text: "Rückgängig", aktion: () => zuruecknehmen(auftrag, p.commit) } : null;
  return { satz: p.satz, text: p.text, marke: p.marke, dauer_s: p.dauer_s, zeilen, knopf };
}

// Zufall dieses Dienststarts; der Dienst setzt ihn in die Seite und prueft ihn bei jedem Seiten-POST.
const SEITEN_ZUFALL = document.querySelector('meta[name="vm-seite"]')?.content || "";

// ── Neue Fassung des Dienstes oder der Seite: selbst neu laden ──
// /api/dienst nennt die Kennung des Dienststarts und den Stand der Seitendateien. Aendert sich einer, ist diese
// Seite veraltet (nach einem Neustart nimmt der Dienst ihre Klicks nicht mehr an). Sie laedt sich dann neu, aber
// nie mitten in einer Bestaetigung, waehrend jemand tippt oder ein Klick noch unterwegs ist.
let dienstStand = null;
let neuLadenOffen = false;
let klicksUnterwegs = 0;
const SATZ_VERALTET = "Der Dienst wurde neu gestartet; diese Seite ist veraltet und lädt gleich neu. Bitte danach noch einmal klicken.";
const SATZ_NEU_LADEN = "Es gibt eine neue Fassung dieser Seite. Sie lädt neu, sobald du fertig bist.";

function seiteHinweis(satz) {
  const zeile = document.getElementById("seite-hinweis");
  if (!zeile) return;
  zeile.textContent = satz || "";
  zeile.hidden = !satz;
}

function tipptGerade() {
  const fokus = document.activeElement;
  if (!fokus || fokus === document.body) return false;
  return fokus.isContentEditable || ["INPUT", "TEXTAREA", "SELECT", "VM-CHAT"].includes(fokus.tagName);
}

function darfNeuLaden() {
  const frage = document.getElementById("frage");
  return !(frage && frage.open) && klicksUnterwegs === 0 && !tipptGerade();
}

/** true, wenn die Seite jetzt neu laedt (dann nichts weiter tun). */
async function pruefeDienst() {
  try {
    const antwort = await holen("/api/dienst");
    if (antwort.ok && antwort.daten && typeof antwort.daten.start === "string") {
      const jetzt = antwort.daten.start + ":" + (antwort.daten.seite || "");
      if (dienstStand === null) dienstStand = jetzt;
      else if (jetzt !== dienstStand) neuLadenOffen = true;
    }
  } catch (fehler) {
    // Ein alter Dienst kennt /api/dienst nicht; die Verbindungszeile von laden() sagt, wenn er ganz fehlt.
  }
  if (!neuLadenOffen) return false;
  if (darfNeuLaden()) {
    location.reload();
    return true;
  }
  seiteHinweis(SATZ_NEU_LADEN);
  return false;
}

/**
 * POST der Seite. Wirft nie: kommt der Klick nicht an oder wird er abgelehnt, steht in daten.satz ein Satz
 * fuer den Menschen (nichts verschwindet still). Eine Ablehnung als fremde Seite heisst: die Seite ist veraltet.
 */
async function sendeSeite(pfad, daten) {
  klicksUnterwegs += 1;
  try {
    const antwort = await fetch(pfad, {
      method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Vibemind-Seite": SEITEN_ZUFALL },
      body: JSON.stringify(daten),
    });
    let inhalt = null;
    try {
      inhalt = await antwort.json();
    } catch (fehler) {
      inhalt = null;
    }
    if (!inhalt || typeof inhalt !== "object" || Array.isArray(inhalt)) inhalt = {};
    if (!antwort.ok && antwort.status === 403 && inhalt.error === "nur_von_der_eigenen_seite") {
      neuLadenOffen = true;
      inhalt.satz = SATZ_VERALTET;
      seiteHinweis(SATZ_VERALTET);
    }
    if (!antwort.ok && !(typeof inhalt.satz === "string" && inhalt.satz)) {
      inhalt.satz = "Der Dienst hat den Klick abgelehnt (Status " + antwort.status + ").";
    }
    return { ok: antwort.ok, status: antwort.status, daten: inhalt };
  } catch (fehler) {
    return { ok: false, status: 0, daten: { satz: "Der Klick ist nicht angekommen: der Dienst antwortet nicht." } };
  } finally {
    klicksUnterwegs -= 1;
  }
}

async function ladeVerlauf(auftrag) {
  try {
    const antwort = await holen(`/api/vibe/verlauf?auftrag=${encodeURIComponent(auftrag)}`);
    if (!antwort.ok || auftrag !== gewaehlt) return;
    verlaeufe.set(auftrag, antwort.daten.paare.map((p) => alsChat(p, auftrag)));
    chat.verlauf(verlaeufe.get(auftrag));
    chat.status(antwort.daten.an ? "" : "Nachbessern ist noch nicht angeschlossen.");
  } catch (fehler) {
    // Ohne Verlauf bleibt das Fenster leer; die Verbindungszeile sagt, wenn der Dienst fehlt.
  }
}

async function zuruecknehmen(auftrag, commit) {
  const antwort = await sendeSeite("/seite/vibe/rueckgaengig", { auftrag, commit });
  if (auftrag === gewaehlt) ladeVerlauf(auftrag);
  if (!antwort.ok) chat.status(antwort.daten.satz || "Rückgängig hat nicht geklappt.");
}

function zeigeChat() {
  if (!chat || !chat.verlauf) return;
  chat.titel = gewaehltTitel ? `Vibe-Coder · ${gewaehltTitel}` : "Vibe-Coder";
  chat.kontext = { auftrag: gewaehlt };
  chat.verlauf(verlaeufe.get(gewaehlt) || []);
  chat.gesperrt = !gewaehlt;
  if (gewaehlt) ladeVerlauf(gewaehlt);
}

if (chat) {
  customElements.whenDefined("vm-chat").then(() => {
    chat.connect({
      send: async (satz, kontext) => {
        const auftrag = kontext.auftrag;
        const antwort = await sendeSeite("/seite/vibe/zug", { auftrag, satz });
        if (!antwort.ok) {
          const text = antwort.daten.satz || NICHT_ANGESCHLOSSEN;
          return { text, marke: "fehler" };
        }
        if (auftrag === gewaehlt) setTimeout(() => ladeVerlauf(auftrag), 0);
        return alsChat(antwort.daten, auftrag);
      },
      kontext: { auftrag: gewaehlt },
    });
    zeigeChat();
  });
}

// ── Ansichten: Aufträge und Vibe-Coder sind diese Seite, die Live-Vorschau ist rechts immer dabei ──
// "vorschau" zeigt sie in voller Breite. Die Ansicht steht im Anker (#vibe), damit die App sie direkt öffnen kann.

let ansicht = "auftraege";
const ANSICHTEN = ["auftraege", "vibe", "vorschau"];

function zeigeKarte(satz, titel, hinweis) {
  // Eine Karte statt eines Rahmens: Überschrift und ein Satz, wann sich das ändert.
  while (satz.firstChild) satz.removeChild(satz.firstChild);
  const kopf = document.createElement("strong");
  kopf.textContent = titel;
  satz.appendChild(kopf);
  if (hinweis) {
    const text = document.createElement("span");
    text.textContent = hinweis;
    satz.appendChild(text);
  }
  satz.hidden = false;
}

function setzeRahmen(rahmen, satz, zeile, eintrag, an) {
  // Nur ein Rahmen hält die Verbindung zur Vorschau, der andere ist leer.
  // Ein Rahmen nur, wenn die Sandbox die App eines bekannten Laufs zeigt; sonst eine Karte.
  if (!an || !eintrag) {
    if (rahmen.getAttribute("src")) rahmen.removeAttribute("src");
    rahmen.hidden = true;
    satz.hidden = true;
    zeile.hidden = true;
    return;
  }
  rahmen.title = eintrag.titel;
  if (eintrag.laeuft && eintrag.auftrag) {
    satz.hidden = true;
    zeile.textContent = `Zeigt die App von: ${eintrag.auftrag.titel}${eintrag.hinweis ? ` – ${eintrag.hinweis}` : ""}`;
    zeile.hidden = false;
    if (rahmen.getAttribute("src") !== eintrag.url) rahmen.src = eintrag.url;
    rahmen.hidden = false;
  } else {
    if (rahmen.getAttribute("src")) rahmen.removeAttribute("src");
    rahmen.hidden = true;
    zeile.hidden = true;
    zeigeKarte(satz, eintrag.satz_aus, eintrag.hinweis);
  }
}

// Der Rahmen neben dem Lauf folgt dem gewählten Lauf: zeigt die Sandbox die App eines anderen, bleibt er leer
// (der Hinweis darüber sagt, warum). Die Ansicht "Live-Vorschau" zeigt weiter, was die Sandbox gerade trägt.
function zeigeSeitenRahmen() {
  const vorschau = oberflaechen.vorschau;
  if (!vorschau) return;  // noch unbekannt: die Karte "wird gesucht" aus zeigeAnsicht bleibt stehen
  const fremd = fremdHinweis(vorschau, gewaehlt, gewaehltZustand, gewaehltTitel) !== "";
  setzeRahmen(document.getElementById("vorschau-rahmen"), document.getElementById("vorschau-satz"),
    document.getElementById("vorschau-auftrag"), vorschau, ansicht !== "vorschau" && !fremd);
}

function zeigeAnsicht(name) {
  ansicht = ANSICHTEN.includes(name) ? name : "auftraege";
  for (const knopf of document.querySelectorAll(".knoepfe button")) {
    knopf.setAttribute("aria-pressed", String(knopf.dataset.ansicht === ansicht));
  }
  const voll = ansicht === "vorschau";
  document.getElementById("arbeit").hidden = voll;
  document.getElementById("fremd").hidden = !voll;
  document.getElementById("lauf").dataset.ansicht = ansicht;
  document.getElementById("vibe").hidden = ansicht !== "vibe";
  // "lauf" zeigt zeigeStand(); in der Vibe-Ansicht tritt der Chat an seine Stelle.
  document.getElementById("lauf").classList.toggle("verdeckt", ansicht !== "auftraege");
  const vorschau = oberflaechen.vorschau;
  setzeRahmen(document.getElementById("fremd-rahmen"), document.getElementById("fremd-satz"),
    document.getElementById("fremd-auftrag"), vorschau, voll);
  if (!vorschau) {
    setzeRahmen(document.getElementById("vorschau-rahmen"), document.getElementById("vorschau-satz"),
      document.getElementById("vorschau-auftrag"), vorschau, !voll);
  }
  zeigeSeitenRahmen();
  if (!vorschau) {
    zeigeKarte(document.getElementById(voll ? "fremd-satz" : "vorschau-satz"), "Die Live-Vorschau wird gesucht …", "");
  }
}

// Knopf "Vorschau für diesen Lauf starten": nur für einen fertigen Lauf, dessen App nicht schon läuft.
const START_SPERRE_MS = 120000;  // so lange bleibt der Knopf nach dem Drücken gesperrt
let gedrueckt = { auftrag: null, am: 0 };

// Satz für den Fall, dass die Vorschau die App eines anderen Laufs zeigt als des gewählten; sonst "".
function fremdHinweis(vorschau, auftrag, zustand, titel) {
  if (!auftrag || !vorschau || !vorschau.laeuft || !vorschau.auftrag || vorschau.auftrag.id === auftrag) return "";
  const dieser = titel ? `„${titel}“` : "Der gewählte Lauf";
  const anderer = titel && vorschau.auftrag.titel === titel ? `einen anderen Lauf von „${titel}“`
    : `„${vorschau.auftrag.titel}“`;
  const kopf = `Die Vorschau zeigt gerade ${anderer}, nicht den gewählten Lauf.`;
  if (zustand === "laeuft" || zustand === "wartet") {
    return `${kopf} ${dieser} wird noch gebaut und geprüft; die App erscheint hier von selbst, sobald der App-Test beginnt.`;
  }
  if (zustand === "fertig") return `${kopf} Der Knopf darunter holt ${dieser} in die Vorschau.`;
  return `${kopf} ${dieser} ist nicht als fertig abgeschlossen; seine App lässt sich hier deshalb nicht starten.`;
}

function zeigeStartKnopf() {
  const knopf = document.getElementById("vorschau-starten");
  const meldung = document.getElementById("vorschau-meldung");
  const vorschau = oberflaechen.vorschau;
  const zeigtIhn = Boolean(vorschau && vorschau.laeuft && vorschau.auftrag && vorschau.auftrag.id === gewaehlt);
  const fremd = document.getElementById("vorschau-fremd");
  fremd.textContent = fremdHinweis(vorschau, gewaehlt, gewaehltZustand, gewaehltTitel);
  fremd.hidden = !fremd.textContent;
  zeigeSeitenRahmen();
  // Die Meldung gehört zu einem Lauf; sie geht, wenn ein anderer gewählt ist oder seine App erscheint.
  if (gedrueckt.auftrag !== gewaehlt || zeigtIhn) meldung.hidden = true;
  knopf.hidden = !(gewaehlt && gewaehltZustand === "fertig" && vorschau && !zeigtIhn);
  knopf.disabled = gedrueckt.auftrag === gewaehlt && Date.now() - gedrueckt.am < START_SPERRE_MS;
}

async function starteVorschau() {
  if (!gewaehlt) return;
  const auftrag = gewaehlt;
  const meldung = document.getElementById("vorschau-meldung");
  gedrueckt = { auftrag, am: Date.now() };
  zeigeStartKnopf();
  let satz;
  try {
    const antwort = await sendeSeite("/seite/vorschau", { auftrag });
    satz = (antwort.daten && antwort.daten.satz) || "Die Vorschau ließ sich nicht starten.";
    if (!antwort.ok) gedrueckt.am = 0;  // abgelehnt: gleich wieder drückbar
  } catch (fehler) {
    satz = "Der Dienst antwortet nicht.";
    gedrueckt.am = 0;
  }
  if (gewaehlt === auftrag) {
    meldung.textContent = satz;
    meldung.hidden = false;
  }
  zeigeStartKnopf();
}
document.getElementById("vorschau-starten").addEventListener("click", starteVorschau);

// ── Eigener Space: Knopf "Als eigenen Space übernehmen" und "Space entfernen" (nur mit dem Schalter im Dienst) ──
// Die Adresse eines laufenden Space steht als Text da, nie als Link und nie als Rahmen.

const IN_ARBEIT = ["wird_befoerdert", "wird_entfernt"];
const NEUE_FASSUNG_IN_ARBEIT = ["wird_befoerdert", "wird_gestartet"];
let customStand = { an: false, spaces: [] };
let customGeladenFuer = null;    // für welchen Lauf /api/custom zuletzt gelesen wurde
let customStandAuftrag = null;   // der Stand des gewählten Auftrags, an dem der Knopf hängt
let customMeldung = { auftrag: null, satz: "" };

function customEintrag(stand) {
  return (customStand.spaces || []).find((e) => e.kennung === stand.space_kennung) || null;
}

// Offenes Nachholen (OpenFang oder Gehirn) zaehlt mit: die Seite fragt weiter nach und zeigt das Ergebnis von selbst.
function nachholenOffen(e) {
  return Boolean(e && e.nachholen && typeof e.nachholen === "object" && e.nachholen.aufgegeben === false);
}

function customInArbeit() {
  return (customStand.spaces || []).some((e) => IN_ARBEIT.includes(e.zustand)
    || NEUE_FASSUNG_IN_ARBEIT.includes(e.neue_fassung) || nachholenOffen(e));
}

// Mehrere Zeilen nur als Textknoten mit Umbruch dazwischen: Daten erreichen das DOM nie als HTML.
function zeilenSetzen(element, zeilen) {
  element.textContent = "";
  zeilen.forEach((zeile, i) => {
    if (i > 0) element.appendChild(document.createElement("br"));
    element.appendChild(document.createTextNode(zeile));
  });
}

async function ladeCustom(stand) {
  customStandAuftrag = stand;
  if (stand.form !== "space" || !stand.befoerderbar) {
    customGeladenFuer = null;
    return;
  }
  if (customGeladenFuer === stand.auftrag && !customInArbeit()) return;
  try {
    const antwort = await holen("/api/custom");
    if (antwort.ok) {
      customStand = antwort.daten;
      customGeladenFuer = stand.auftrag;
      if (gewaehlt === stand.auftrag) zeigeCustom(stand);
    }
  } catch (fehler) {
    // Die Verbindungszeile von laden() sagt schon, wenn der Dienst fehlt.
  }
}

function zeigeCustom(stand) {
  const block = document.getElementById("custom");
  const befoerdern = document.getElementById("custom-befoerdern");
  const entfernen = document.getElementById("custom-entfernen");
  const satz = document.getElementById("custom-satz");
  const adresse = document.getElementById("custom-adresse");
  const sichtbar = Boolean(stand.form === "space" && stand.befoerderbar && customStand.an);
  block.hidden = !sichtbar;
  if (!sichtbar) return;
  const eintrag = customEintrag(stand);
  const zustand = eintrag ? eintrag.zustand : null;
  const neu = Boolean(eintrag && NEUE_FASSUNG_IN_ARBEIT.includes(eintrag.neue_fassung));
  const inArbeit = IN_ARBEIT.includes(zustand) || neu;
  const zeilen = [];
  if (zustand === "laeuft" && !neu) {
    zeilen.push("Dein Space läuft. Nach einem Neustart der App erscheint er dort.");
    if (eintrag.marke) zeilen.push("Fassung " + eintrag.marke);
    if (eintrag.satz) zeilen.push(eintrag.satz);   // z. B. warum eine neue Fassung nicht übernommen wurde
  } else if (eintrag && (inArbeit || zustand === "gescheitert") && eintrag.satz) {
    zeilen.push(eintrag.satz);
  }
  // Nach dem Befördern: was OpenFang und das Gehirn dazu sagen (nur Text aus dem Eintrag, nie HTML).
  if (eintrag && eintrag.anbindung && ["nicht_angebunden", "abbinden_offen"].includes(eintrag.anbindung.openfang)
      && eintrag.anbindung.satz) {
    if (!zeilen.includes(eintrag.anbindung.satz)) zeilen.push(eintrag.anbindung.satz);
  }
  // Was der Dienst von selbst nachholt (oder aufgegeben hat): ein Satz aus dem Eintrag, nie HTML.
  if (eintrag && eintrag.nachholen && typeof eintrag.nachholen === "object"
      && typeof eintrag.nachholen.satz === "string" && eintrag.nachholen.satz) {
    if (!zeilen.includes(eintrag.nachholen.satz)) zeilen.push(eintrag.nachholen.satz);
  }
  if (eintrag && eintrag.gehirn_stand && typeof eintrag.gehirn_stand === "object") {
    const g = eintrag.gehirn_stand;
    const zahlen = Number.isFinite(g.treffer) && Number.isFinite(g.faelle);
    zeilen.push(g.frei === true ? "Gehirn: frei"
      : zahlen ? "Gehirn: nicht frei (" + g.treffer + "/" + g.faelle + ")"
      : "Gehirn: nicht frei" + (typeof g.satz === "string" && g.satz ? " – " + g.satz : ""));
  }
  // Die letzte Meldung eines Klicks (etwa ein 409-Satz) bleibt sichtbar, auch wenn es einen Eintrag gibt.
  if (customMeldung.auftrag === stand.auftrag && customMeldung.satz) {
    if (!zeilen.includes(customMeldung.satz)) zeilen.push(customMeldung.satz);
  }
  zeilenSetzen(satz, zeilen);
  satz.hidden = zeilen.length === 0;
  const zeigtAdresse = Boolean(eintrag && eintrag.url && (zustand === "laeuft" || neu));
  adresse.textContent = zeigtAdresse ? eintrag.url : "";
  adresse.hidden = !zeigtAdresse;
  befoerdern.textContent = zustand === "laeuft" ? "Neue Fassung übernehmen" : "Als eigenen Space übernehmen";
  befoerdern.hidden = !(stand.befoerderbar.ja && !inArbeit);
  entfernen.hidden = !((zustand === "laeuft" && !neu) || zustand === "gescheitert");
}

async function customSenden(pfad, daten) {
  const auftrag = gewaehlt;
  document.getElementById("custom-befoerdern").disabled = true;
  document.getElementById("custom-entfernen").disabled = true;
  customMeldung = { auftrag, satz: "" };
  try {
    const antwort = await sendeSeite(pfad, daten);
    if (!antwort.ok) customMeldung = { auftrag, satz: (antwort.daten && antwort.daten.satz) || "Das hat nicht geklappt." };
  } catch (fehler) {
    customMeldung = { auftrag, satz: "Der Dienst antwortet nicht." };
  }
  document.getElementById("custom-befoerdern").disabled = false;
  document.getElementById("custom-entfernen").disabled = false;
  customGeladenFuer = null;
  if (customStandAuftrag && customStandAuftrag.auftrag === auftrag) await ladeCustom(customStandAuftrag);
}

/**
 * Bestätigung im Dokument statt confirm(): eingebettete Ansichten (z. B. die App) zeigen Browser-Dialoge nicht
 * immer, dann kam ein Klick nie an. Liefert true nur nach „ja“; Abbrechen, Escape oder kein <dialog> ergeben false.
 * frage = { titel, saetze: [Text oder {stark, text} oder {warnung}], punkte: [Text], ja: Knopftext }.
 * Alle Inhalte kommen per textContent in die Seite, nie als HTML.
 */
function fragen(frage) {
  const dialog = document.getElementById("frage");
  if (!dialog || typeof dialog.showModal !== "function") {
    // Ohne Bestaetigung kein Klick, aber sichtbar: nie still nichts tun.
    seiteHinweis("Die Bestätigung lässt sich hier nicht anzeigen. Bitte die Seite neu laden.");
    return Promise.resolve(false);
  }
  if (dialog.open) return Promise.resolve(false);   // eine Frage ist schon offen und sichtbar
  document.getElementById("frage-titel").textContent = frage.titel || "";
  const inhalt = document.getElementById("frage-inhalt");
  inhalt.replaceChildren();
  for (const satz of frage.saetze || []) {
    const absatz = document.createElement("p");
    if (satz && typeof satz === "object" && "warnung" in satz) {
      absatz.className = "frage-warnung";
      absatz.textContent = satz.warnung;
    } else if (satz && typeof satz === "object") {
      const stark = document.createElement("strong");
      stark.textContent = satz.stark + " ";
      absatz.append(stark, document.createTextNode(satz.text || ""));
    } else {
      absatz.textContent = String(satz);
    }
    inhalt.append(absatz);
  }
  if (frage.punkte) {
    const liste = document.createElement("ul");
    for (const punkt of frage.punkte) {
      const li = document.createElement("li");
      li.textContent = punkt;
      liste.append(li);
    }
    inhalt.append(liste);
  }
  document.getElementById("frage-ja").textContent = frage.ja || "Ja";
  dialog.returnValue = "";
  return new Promise((fertig) => {
    dialog.addEventListener("close", () => fertig(dialog.returnValue === "ja"), { once: true });
    dialog.showModal();
    document.getElementById("frage-nein").focus();   // Abbrechen ist die Vorgabe (Enter bricht ab)
  });
}

const kurz = (wert, grenze) => (typeof wert === "string" ? wert : "").replace(/\s+/g, " ").trim().slice(0, grenze);

document.getElementById("custom-befoerdern").addEventListener("click", async () => {
  const auftrag = gewaehlt;   // fest für diesen Klick: die Auswahl kann sich ändern, solange die Frage offen ist
  if (!auftrag) return;
  const stand = customStandAuftrag;
  const eintrag = stand && customEintrag(stand);
  if (eintrag && eintrag.zustand === "laeuft") {
    // Eine neue Fassung ersetzt den laufenden Space: nur nach einem ausdrücklichen Ja.
    const titel = eintrag.titel || stand.titel || eintrag.kennung;
    const marke = eintrag.marke || "unbekannt";
    const saetze = ["„" + titel + "“ läuft schon als eigener Space (Fassung " + marke + "). Durch die neue Fassung ersetzen? Seine Daten bleiben erhalten."];
    if (eintrag.auftrag !== auftrag) saetze.unshift({ warnung: "Achtung: Der laufende Space stammt aus einem anderen Auftrag." });
    if (!(await fragen({ titel: "Neue Fassung übernehmen?", saetze, ja: "Ersetzen" }))) return;
  }
  // Immer bestätigen, auch beim ersten Mal: der Mensch sieht, was der Agent heißt, soll und darf.
  const vorschau = stand && stand.agent_vorschau;
  const daten = { auftrag };
  if (stand && typeof stand.agent_fingerabdruck === "string" && stand.agent_fingerabdruck) {
    if (vorschau && typeof vorschau === "object") {
      const werkzeuge = (Array.isArray(vorschau.werkzeuge) ? vorschau.werkzeuge : [])
        .filter((w) => w && typeof w.name === "string")
        .map((w) => {
          const beschreibung = kurz(w.beschreibung, 80);   // aus dem Vertrag: was das Werkzeug tut
          return kurz(w.name, 60) + (w.schreibt === true ? " (schreibt)" : "") + (beschreibung ? ": " + beschreibung : "");
        });
      const ja = await fragen({
        titel: "Der Agent zu diesem Space",
        saetze: [{ stark: "Name:", text: kurz(vorschau.name, 40) }, { stark: "Auftrag:", text: kurz(vorschau.auftrag, 400) },
                 { stark: "Werkzeuge:", text: werkzeuge.length ? "" : "keine" }],
        punkte: werkzeuge.length ? werkzeuge : null,
        ja: "So übernehmen",
      });
      if (!ja) return;
    } else if (!(await fragen({ titel: "Ohne Agent übernehmen?",
                                saetze: ["Die Agenten-Datei ist nicht gültig; der Space läuft ohne Agent. Übernehmen?"],
                                ja: "Übernehmen" }))) {
      return;
    }
    daten.agent_fingerabdruck = stand.agent_fingerabdruck;   // nur genau diese gesehene Fassung darf befördert werden
  } else if (!(eintrag && eintrag.zustand === "laeuft")) {
    if (!(await fragen({ titel: "Als eigenen Space übernehmen?", saetze: ["Die App läuft danach als eigener Space."],
                         ja: "Übernehmen" }))) return;
  }
  customSenden("/seite/custom/befoerdern", daten);
});

document.getElementById("custom-entfernen").addEventListener("click", async () => {
  const stand = customStandAuftrag;
  const eintrag = stand && customEintrag(stand);
  if (!eintrag) return;
  const titel = eintrag.titel || stand.titel || eintrag.kennung;
  if (!(await fragen({ titel: "Space entfernen?", saetze: ["Space „" + titel + "“ entfernen? Seine Daten bleiben erhalten."],
                       ja: "Entfernen" }))) return;
  customSenden("/seite/custom/entfernen", { kennung: eintrag.kennung });
});

async function ladeOberflaechen() {
  try {
    const antwort = await holen("/api/oberflaechen");
    if (!antwort.ok) return;
    oberflaechen = {};
    for (const eintrag of antwort.daten) oberflaechen[eintrag.name] = eintrag;
    const knopf = document.querySelector('.knoepfe button[data-ansicht="vorschau"]');
    if (oberflaechen.vorschau) knopf.dataset.laeuft = String(oberflaechen.vorschau.laeuft);
    zeigeAnsicht(ansicht);
    zeigeStartKnopf();
  } catch (fehler) {
    // Die Verbindungszeile von laden() sagt schon, wenn der Dienst fehlt.
  }
}

function wechsle(name) {
  history.replaceState(null, "", name === "auftraege" ? "#" : `#${name}`);
  zeigeAnsicht(name);
}
for (const knopf of document.querySelectorAll(".knoepfe button")) {
  knopf.addEventListener("click", () => wechsle(knopf.dataset.ansicht));
}
document.getElementById("vorschau-gross").addEventListener("click", () => wechsle("vorschau"));
window.addEventListener("hashchange", () => zeigeAnsicht(location.hash.slice(1) || "auftraege"));
ansicht = location.hash.slice(1) || "auftraege";
zeigeAnsicht(ansicht);

laden();
ladeOberflaechen();
setInterval(laden, 2000);
// Die Vorschau kann starten oder wechseln, während die Seite offen ist.
setInterval(ladeOberflaechen, 5000);

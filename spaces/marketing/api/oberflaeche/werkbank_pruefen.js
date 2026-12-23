// Lange Videos (08.12.): Pruefseite und Vorschau der Uebersicht. Nur Bequemlichkeit: ohne dieses Skript bleibt
// alles benutzbar. Es liest nur data-Angaben aus dem HTML (Modus, Start, Laenge, Quelle je Szene), ruft nichts ab
// und merkt sich noch nicht geschickte Eingaben nur in sessionStorage dieses Tabs. Seitenvertrag:
// werkbank_pruefen.py (.werkbank.pruefen[data-modus][data-aid], #wb-player, .spur, li.szene, #wb-abgabe, mit
// fertigem Video #wb-kasten und je Szene .kasten-rumpf und im Kopf [data-notiert] und [data-gespeichert]).
// Fuer die Chat-Leiste (22.12.) stehen an der Wurzel data-szene (die laufende Szene, erst nach Abspielen, Spulen oder
// Klick) und data-ungespeichert ("", "w" Wunsch, "t" eigener Text; jede Aenderung meldet wb-ungespeichert). Was der
// Chat vorgemerkt hat, kommt als wb-entwuerfe von der Karte (werkbank_karte.js).
(function () {
  "use strict";

  const SPEICHER = "wb-pruefen:";
  const FELD = /^([wt])-([1-9][0-9]{0,2})$/;
  const RUHE_MS = 500;                  // so lange nach dem Anhalten zaehlt kein Absenden (Doppelklick)

  const alle = (wurzel, auswahl) => Array.from(wurzel.querySelectorAll(auswahl));
  const zahl = (roh) => (roh === null || roh === "" || !isFinite(Number(roh)) ? null : Number(roh));
  const ruhig = (versprechen) => { if (versprechen && versprechen.catch) versprechen.catch(() => {}); };

  // --- Uebersicht: Vorschau der Karten ---------------------------------------------------------------

  function vorschauLaden(video) {
    if (video.getAttribute("src")) return;
    video.preload = "metadata";
    video.src = video.getAttribute("data-src") + "#t=1";
  }

  function vorschauSpielen(video) {
    vorschauLaden(video);
    try { video.currentTime = 0; } catch (_) { /* noch ohne Daten */ }
    ruhig(video.play());
  }

  function vorschauStoppen(video) {
    video.pause();
    try { video.currentTime = 1; } catch (_) { /* noch ohne Daten */ }
  }

  function uebersicht() {
    const videos = alle(document, '.vorschau video[data-src]:not([data-src=""])');   // leere Quelle nie laden
    if (!videos.length) return;
    const beobachter = "IntersectionObserver" in window ? new IntersectionObserver((eintraege) => {
      eintraege.forEach((e) => {
        if (e.isIntersecting) { vorschauLaden(e.target); beobachter.unobserve(e.target); }
      });
    }) : null;
    videos.forEach((video) => {
      if (beobachter) beobachter.observe(video); else vorschauLaden(video);
      const karte = video.closest(".karte") || video.closest(".vorschau");
      karte.addEventListener("mouseenter", () => vorschauSpielen(video));
      karte.addEventListener("focusin", () => vorschauSpielen(video));
      karte.addEventListener("touchstart", () => vorschauSpielen(video), { passive: true });
      karte.addEventListener("mouseleave", () => vorschauStoppen(video));
      karte.addEventListener("focusout", () => vorschauStoppen(video));
    });
  }

  // --- Pruefseite: Eingaben merken ---------------------------------------------------------------------

  function textGleich(a, b) {
    const norm = (x) => x.replace(/\r\n?/g, "\n").split("\n").map((z) => z.replace(/\s+$/, "")).join("\n").trim();
    return norm(a) === norm(b);
  }

  // Die Marke dessen, was die Seite fuer diese Szene zeigte (v-{nr}; Stand, Fassung, Clip). Ohne Marke: leer.
  function marke(form, wo) {
    const feld = form.elements.namedItem("v-" + wo);
    return feld && typeof feld.value === "string" ? feld.value : "";
  }

  // Die Marke des gespeicherten Entwurfs, den die Seite zeigte (ws-{nr}); fehlt sie, null. Das Skript setzt sie nur
  // zusammen mit dem Wunschfeld (entwurfZeigen) und speichert sie nie als Feld.
  function wunschMarke(form, wo) {
    const feld = form.elements.namedItem("ws-" + wo);
    return feld && typeof feld.value === "string" ? feld.value : null;
  }

  // Die Textfelder des grossen Formulars, auch die, die gerade im Kasten stehen (dort per form= angehaengt).
  function textfelder(form) {
    return Array.from(form.elements).filter((feld) => feld.tagName === "TEXTAREA");
  }

  // Nur was vom Anfangswert abweicht, je Feld mit der Marke der Szene, die die Seite zeigte; ein Wunsch dazu mit
  // dem Entwurf, den die Seite dabei zeigte, und dessen Marke.
  function eingabenSammeln(form) {
    const gemerkt = {};
    textfelder(form).forEach((feld) => {
      const teile = FELD.exec(feld.name);
      if (!teile || feld.value === feld.defaultValue) return;
      const v = marke(form, teile[2]);
      gemerkt[feld.name] = teile[1] === "w"
        ? { w: feld.value, v, ws: wunschMarke(form, teile[2]), d: feld.defaultValue } : { w: feld.value, v };
      if (feld.dataset.gesehen) gemerkt[feld.name].g = feld.dataset.gesehen;
    });
    return gemerkt;
  }

  function speichern(schluessel, form) {
    try {
      const gemerkt = eingabenSammeln(form);
      if (Object.keys(gemerkt).length) sessionStorage.setItem(schluessel, JSON.stringify(gemerkt));
      else sessionStorage.removeItem(schluessel);
    } catch (_) { /* ohne Speicher geht nur das Merken verloren */ }
  }

  function lesen(schluessel) {
    try {
      const roh = JSON.parse(sessionStorage.getItem(schluessel) || "{}");
      return roh && typeof roh === "object" ? roh : {};
    } catch (_) {
      return {};
    }
  }

  // Nie in eine Szene, die sich seitdem geaendert hat (andere Marke: neue Fassung, neuer Clip). Ist inzwischen ein
  // anderer Entwurf gespeichert, faellt ein geleertes Feld heraus: es loeschte einen Entwurf, den niemand gesehen hat.
  // Getipptes kommt zurueck, mit dem Entwurf und der Marke von damals. Was die Seite jetzt zeigte, ist dann der neue
  // Stand der Szene: Rueckgabe wie wb-entwuerfe ([{nr, wunsch, marke}]). Was nicht passt, faellt beim anschliessenden
  // Speichern aus dem Speicher.
  function einsetzen(form, gemerkt) {
    const ueberholt = [];
    Object.keys(gemerkt).forEach((name) => {
      const teile = FELD.exec(name);
      const eintrag = gemerkt[name];
      if (!teile || !eintrag || typeof eintrag.w !== "string" || eintrag.v !== marke(form, teile[2])) return;
      const feld = textfelder(form).find((t) => t.name === name);
      const jetzt = wunschMarke(form, teile[2]);
      if (!feld || (teile[1] === "w" && (typeof eintrag.ws !== "string" || jetzt === null))) return;
      if (teile[1] === "w" && eintrag.ws !== jetzt) {
        if (!eintrag.w.trim() || textGleich(eintrag.w, feld.defaultValue)) return;
        ueberholt.push({ nr: teile[2], wunsch: feld.defaultValue, marke: jetzt });
        if (typeof eintrag.d === "string") feld.defaultValue = eintrag.d;
        form.elements.namedItem("ws-" + teile[2]).value = eintrag.ws;
      }
      feld.value = eintrag.w;
      if (typeof eintrag.g === "string") feld.dataset.gesehen = eintrag.g;
      const huelle = feld.closest("details");
      if (huelle && teile[1] === "t" && !textGleich(feld.value, feld.defaultValue)) huelle.open = true;
    });
    return ueberholt;
  }

  // Marke "Wunsch notiert" (Brief 8b) im Kopf jeder Szene: zu sehen, solange ihr Wunsch oder ihr eigener Text vom
  // Anfangswert abweicht, also noch nicht geschickt ist. Verglichen wie beim Wiederherstellen und wie der Server
  // (Zeilenenden, Leerraum am Rand). Das Skript schaltet nur hidden; ohne Skript bleibt die Marke verborgen.
  function notiertZeigen(wurzel, form) {
    const felder = textfelder(form);
    alle(wurzel, "li.szene[data-nr] [data-notiert]").forEach((zeichen) => {
      const nr = zeichen.closest("li.szene").dataset.nr;
      zeichen.hidden = !felder.some((feld) => (feld.name === "w-" + nr || feld.name === "t-" + nr)
        && !textGleich(feld.value, feld.defaultValue));
    });
  }

  // data-ungespeichert an der Wurzel: was ein Seitenwechsel gerade verloere. Ein eigener Text geht vor. Verglichen wie
  // bei der Marke "Wunsch notiert".
  function ungespeichertMelden(wurzel, form) {
    const arten = textfelder(form).filter((feld) => !textGleich(feld.value, feld.defaultValue))
      .map((feld) => (FELD.exec(feld.name) || [])[1]);
    const art = ["t", "w"].find((a) => arten.includes(a)) || "";
    if (wurzel.dataset.ungespeichert === art) return;
    wurzel.dataset.ungespeichert = art;
    document.dispatchEvent(new CustomEvent("wb-ungespeichert"));
  }

  function zuSehen(teil) {
    return Boolean(teil && teil.getClientRects().length);
  }

  // Der Hinweis neben einem Wunschfeld. data-marke: der gespeicherte Wunsch, den er nennt ("" ohne); data-gesehen am
  // Feld: der, dessen Hinweis zuletzt im Bild war.
  function hinweisVon(feld) {
    return feld.closest("label").parentNode.querySelector("[data-neu-gespeichert]");
  }

  // Ganz im Bild und von nichts verdeckt (klebende Knopfzeile, klebender Player)
  function imBild(teil) {
    const r = teil.getBoundingClientRect();
    return [r.top + 2, r.bottom - 2].every((y) => document.elementFromPoint(r.left + r.width / 2, y) === teil);
  }

  // Die erste Szene, deren getippter Wunsch einen gespeicherten ersetzte, den der Betreiber nie gesehen hat
  function ungesehenesFeld(form) {
    const nr = (feld) => Number(FELD.exec(feld.name)[2]);
    return textfelder(form).filter((feld) => {
      if ((FELD.exec(feld.name) || [])[1] !== "w" || textGleich(feld.value, feld.defaultValue)) return false;
      const wovon = hinweisVon(feld).dataset.marke;
      return Boolean(wovon) && wovon !== feld.dataset.gesehen;
    }).sort((a, b) => nr(a) - nr(b))[0] || null;
  }

  // Der jetzt gespeicherte Wunsch einer Szene ({nr, wunsch, marke} aus karte.json). In ein unberuehrtes Feld kommt er
  // samt seiner Marke hinein, aber erst, wenn er dabei zu sehen ist: im Feld selbst oder in der ausgeklappten Karte.
  // Bis dahin lehnt Verbessern ihn als ungesehen ab. Steht im Feld Getipptes oder gerade die Schreibmarke, bleiben Feld
  // und Marke, und der neue Stand steht daneben. Hat das Ja der Karte ihn angewendet (angewendet), ist nichts
  // zurueckgenommen: ohne Hinweis gilt der leere Stand, und nur Getipptes bleibt.
  function entwurfZeigen(wurzel, form, eintrag) {
    const feld = textfelder(form).find((t) => t.name === "w-" + eintrag.nr);
    const gezeigt = form.elements.namedItem("ws-" + eintrag.nr);
    if (!feld || !gezeigt || typeof eintrag.wunsch !== "string" || typeof eintrag.marke !== "string") return;
    const chip = wurzel.querySelector("#szene-" + eintrag.nr + " [data-gespeichert]");
    if (chip) chip.hidden = !eintrag.wunsch;
    const daneben = hinweisVon(feld);
    let hinweis = "";
    if (eintrag.marke !== gezeigt.value) {
      const getippt = !textGleich(feld.value, feld.defaultValue);
      if (eintrag.angewendet && !eintrag.wunsch) {
        feld.defaultValue = "";
        if (!getippt) feld.value = "";
        gezeigt.value = eintrag.marke;
      } else if (getippt || document.activeElement === feld) {
        // Ersatz als Funktion: ein "$" im Wunsch ist sonst ein Zeichen von replace
        hinweis = eintrag.wunsch ? daneben.dataset.neuGespeichert.replace("{wunsch}", () => eintrag.wunsch)
          : daneben.dataset.zurueckgenommen;
      } else if (!eintrag.wunsch || zuSehen(feld) || zuSehen(document.querySelector(".chat-karte"))) {
        feld.defaultValue = eintrag.wunsch;
        feld.value = eintrag.wunsch;
        gezeigt.value = eintrag.marke;
      }
    }
    if (daneben.textContent !== hinweis) daneben.textContent = hinweis;
    daneben.dataset.marke = hinweis && eintrag.wunsch ? eintrag.marke : "";
    daneben.hidden = !hinweis;
  }

  // zurSzene(nr) holt eine Szene in den Kasten (null ohne Kasten)
  function formularAnschliessen(wurzel, zurSzene) {
    const form = document.getElementById("wb-abgabe");
    if (!form) return;
    const schluessel = SPEICHER + wurzel.dataset.aid;
    const meldung = new URLSearchParams(window.location.search).get("m");
    let entwuerfe = [];                     // der zuletzt gelesene Stand: gilt weiter, wenn ein Feld frei wird
    // Nur das gelungene Verbessern leert, und nur einmal beim Ankommen: danach verschwinden m/n/s aus der Adresse
    // (Hash und andere Angaben bleiben), damit Neuladen oder Zurueck neue Eingaben nicht wieder loescht. Nach
    // "Wuensche speichern" zeigt die Seite die Entwuerfe selbst (gleicher Text: sie fallen aus dem Speicher); ein
    // eigener Text bleibt gemerkt, er zaehlt erst mit Verbessern.
    if (meldung === "verbessern") {
      try { sessionStorage.removeItem(schluessel); } catch (_) { /* nichts zu leeren */ }
      const adresse = new URL(window.location.href);
      ["m", "n", "s"].forEach((k) => adresse.searchParams.delete(k));
      try {
        history.replaceState(history.state, "", adresse.pathname + adresse.search + adresse.hash);
      } catch (_) { /* Adresse bleibt, nur Neuladen leert dann noch einmal */ }
    } else {
      entwuerfe = einsetzen(form, lesen(schluessel));
    }
    const hinweise = alle(wurzel, "[data-neu-gespeichert]");
    const gesehen = (feld) => {
      feld.dataset.gesehen = hinweisVon(feld).dataset.marke;
      speichern(schluessel, form);
    };
    const pruefen = (eintraege) => eintraege.forEach(({ target }) => {
      const feld = textfelder(form).find((t) => t.name.startsWith("w-") && hinweisVon(t) === target);
      if (feld && target.dataset.marke && imBild(target)) gesehen(feld);
    });
    const beobachter = "IntersectionObserver" in window
      ? new IntersectionObserver(pruefen, { threshold: [0.9, 0.99, 1] }) : null;
    const nachziehen = () => {
      if (beobachter) pruefen(beobachter.takeRecords());    // was noch aussteht, gilt dem bisherigen Hinweis
      const vorher = hinweise.map((h) => h.dataset.marke);
      entwuerfe.forEach((eintrag) => entwurfZeigen(wurzel, form, eintrag));
      hinweise.forEach((h, i) => {                          // ein anderer Hinweis an derselben Stelle: neu ansehen
        if (!beobachter || h.dataset.marke === vorher[i]) return;
        beobachter.unobserve(h);
        if (h.dataset.marke) beobachter.observe(h);
      });
      speichern(schluessel, form);
      notiertZeigen(wurzel, form);
      ungespeichertMelden(wurzel, form);
    };
    nachziehen();                           // merkt nur, was eingesetzt wurde: Veraltetes faellt heraus
    // An der Wurzel, nicht am Formular: Felder im Kasten stehen ausserhalb des Formulars, ihre Ereignisse steigen
    // nur bis zur Wurzel auf
    const aenderung = (ereignis) => { if (ereignis.target && ereignis.target.form === form) nachziehen(); };
    ["change", "input", "focusout"].forEach((art) => wurzel.addEventListener(art, aenderung));
    wurzel.addEventListener("wb-kasten", nachziehen);       // eine andere Szene ist zu sehen
    document.addEventListener("wb-entwuerfe", (ereignis) => {
      entwuerfe = Array.isArray(ereignis.detail) ? ereignis.detail.filter(Boolean) : [];
      nachziehen();
    });
    // Ersetzte das Absenden etwas Ungesehenes, wird es einmal angehalten: die Szene kommt ins Bild und gilt damit als
    // gesehen, das naechste Druecken geht durch. Vor einmalSenden, das sonst schon "gesendet" vermerkte.
    const satz = document.querySelector("[data-anhalten]");
    let ruheBis = 0;
    let enterZaehlt = true;
    // Der Fokus steht nach dem Anhalten im Wunschfeld: ein Enter, das den Knopf gedrueckt hat oder in die Ruhe faellt,
    // zaehlt bis zum Loslassen nicht, sonst schriebe es dort Zeilen oder schickte doch noch ab.
    document.addEventListener("keydown", (ereignis) => {
      if (ereignis.key !== "Enter" || !ereignis.target || ereignis.target.form !== form) return;
      if (!ereignis.repeat) enterZaehlt = Date.now() >= ruheBis;
      if (!enterZaehlt) ereignis.preventDefault();
    }, true);
    // In der Ruhe zaehlt kein Formular der Seite: der zweite Klick eines Doppelklicks galt noch dem ersten, und weil die
    // Seite dabei rollt, kann er auch einen anderen Knopf treffen.
    wurzel.addEventListener("submit", (ereignis) => {
      if (Date.now() >= ruheBis) return;
      ereignis.preventDefault();
      ereignis.stopImmediatePropagation();
    }, true);
    form.addEventListener("submit", (ereignis) => {
      const feld = form.dataset.gesendet === "1" ? null : ungesehenesFeld(form);
      if (!feld) return;
      ereignis.preventDefault();
      ereignis.stopImmediatePropagation();
      const nr = FELD.exec(feld.name)[2];
      if (zurSzene) zurSzene(nr);
      feld.focus({ preventScroll: true });
      hinweisVon(feld).scrollIntoView({ block: "center" });
      gesehen(feld);
      satz.textContent = satz.dataset.anhalten.replace("{nr}", nr);
      satz.hidden = false;
      ruheBis = Date.now() + RUHE_MS;
      enterZaehlt = false;
    });
  }

  // Doppelt gedrueckt schickt nur einmal: das zweite Absenden derselben Seite faellt weg. Der Knopf bleibt
  // bedienbar (nicht disabled, sonst fehlt sein Wert im Formular); kommt die Seite aus dem Verlauf zurueck, gilt
  // sie wieder als frisch.
  function einmalSenden() {
    const formulare = alle(document, "form#wb-abgabe, form[id^='wb-nochmal-'], form[id^='wb-ton-'], "
      + "form[id^='wb-aus-'], form[id^='wb-stimme'], form#wb-neu-bauen, form#wb-ganz-neu, form#wb-an-sales");
    formulare.forEach((form) => {
      form.addEventListener("submit", (ereignis) => {
        if (form.dataset.gesendet === "1") { ereignis.preventDefault(); return; }
        form.dataset.gesendet = "1";
      });
    });
    window.addEventListener("pageshow", () => { formulare.forEach((form) => { delete form.dataset.gesendet; }); });
  }

  // --- Pruefseite: Player, Spur und laufende Szene --------------------------------------------------------

  function szenenLesen(wurzel) {
    return alle(wurzel, "li.szene[data-nr]").map((li) => ({
      nr: li.dataset.nr, li, start: zahl(li.dataset.start), src: li.dataset.src || "",
      knopf: li.querySelector("button.sprung"),
      abschnitt: alle(wurzel, ".spur span[data-nr]").find((s) => s.dataset.nr === li.dataset.nr) || null,
    }));
  }

  function spurBreiten(wurzel) {
    const abschnitte = alle(wurzel, ".spur span[data-nr]");
    const laengen = abschnitte.map((s) => zahl(s.dataset.dauer)).filter((d) => d !== null && d > 0);
    const mittel = laengen.length ? laengen.reduce((a, b) => a + b, 0) / laengen.length : 1;
    abschnitte.forEach((s) => {
      const d = zahl(s.dataset.dauer);
      s.style.flexGrow = String(d !== null && d > 0 ? d : mittel);
    });
  }

  function feldHatFokus(liste) {
    const aktiv = document.activeElement;
    return Boolean(liste && aktiv && liste.contains(aktiv) && /^(INPUT|TEXTAREA|SELECT)$/.test(aktiv.tagName));
  }

  // --- Pruefseite: Kasten der laufenden Szene (Brief 8) ---------------------------------------------------------
  // Nur mit fertigem Video: unter dem Video zeigt der Kasten den Rumpf (.kasten-rumpf) einer Szene. Der Rumpf wird
  // verschoben, nicht nachgebaut: Felder, Marken (v, Fassung) und kleine Formulare bleiben dieselben, die Wege des
  // Servers pruefen wie bisher. Was aus dem grossen Formular hinauswandert, haengt per form= weiter daran. Ohne
  // Skript bleibt die Huelle verborgen und jede Szene zeigt ihren Rumpf in der Liste.
  function kastenAnschliessen(wurzel, szenen) {
    const kasten = document.getElementById("wb-kasten");
    const kopf = kasten ? kasten.querySelector("[data-kasten-kopf]") : null;
    const inhalt = kasten ? kasten.querySelector("[data-kasten-inhalt]") : null;
    if (!kopf || !inhalt || wurzel.dataset.modus !== "video") return null;
    const form = document.getElementById("wb-abgabe");
    szenen.forEach((s) => {
      s.rumpf = alle(s.li, ".kasten-rumpf").find((r) => r.parentNode === s.li) || null;
      if (!form || !s.rumpf) return;
      alle(s.rumpf, "input, textarea, select, button").forEach((feld) => {
        if (!feld.hasAttribute("form")) feld.setAttribute("form", form.id);
      });
    });
    let gezeigt = null;

    // Der Rumpf von s in den Kasten, der vorige zurueck an das Ende seines li. Die Kopfzeile (aria-live) wird nur
    // hier geschrieben, also nur beim Wechsel, nie bei jedem Zeitschritt. Sichtbar wird der Kasten erst mit der
    // ersten Szene (deren Kopfzeile wird so nicht als Wechsel angesagt); bis dahin bleibt die Liste wie ohne Skript.
    function zeigen(s) {
      if (!s || !s.rumpf || s === gezeigt) return;
      if (gezeigt) gezeigt.li.appendChild(gezeigt.rumpf);
      inhalt.appendChild(s.rumpf);
      gezeigt = s;
      kopf.textContent = s.li.dataset.kasten || "";
      if (kasten.hidden) {
        kasten.hidden = false;
        wurzel.classList.add("kasten-an");
      }
      wurzel.dispatchEvent(new CustomEvent("wb-kasten"));
    }

    // Solange der Fokus im Kasten liegt (Tippen in einem Feld, ein Knopf), wechselt er nicht von selbst
    function gesperrt() {
      return kasten.contains(document.activeElement);
    }

    return { zeigen, gesperrt };
  }

  function playerAnschliessen(wurzel, szenen) {
    const player = document.getElementById("wb-player");
    const modus = player ? wurzel.dataset.modus : "leer";
    const lauf = wurzel.querySelector("[data-lauf]");
    const fehler = wurzel.querySelector("[data-abspielfehler]");
    const liste = wurzel.querySelector("ol.szenen");
    const ziele = szenen.filter((s) => (modus === "video" ? s.start !== null : modus === "clips" && s.src));
    let aktuell = null;
    let gestartet = false;
    let benutzt = false;              // abgespielt, gespult oder eine Szene angeklickt
    let eigenerSprung = null;         // Sekunde, zu der das Skript beim Laden selbst spult: das zaehlt nicht
    const versucht = new Set();
    const kasten = player && ziele.length ? kastenAnschliessen(wurzel, ziele) : null;
    const breit = window.matchMedia ? window.matchMedia("(min-width: 900px)") : null;

    szenen.forEach((s) => { if (s.knopf) s.knopf.disabled = ziele.indexOf(s) < 0; });

    // Mitrollen der Liste nie, solange ein Feld der Liste oder der Kasten den Fokus hat; mit Kasten nur breit (schmal
    // steht der Kasten nicht fest, das Rollen truege ihn aus dem Bild)
    function mitrollen() {
      if (feldHatFokus(liste)) return false;
      return !kasten || (!kasten.gesperrt() && (!breit || breit.matches));
    }

    // Der Kasten folgt der laufenden Szene von selbst nur, solange das Video spielt und der Fokus nicht im Kasten liegt
    function kastenFolgen() {
      if (kasten && aktuell && !player.paused && !kasten.gesperrt()) kasten.zeigen(aktuell);
    }

    // Vorher ist nur die erste Szene markiert, ohne dass sie jemand angesehen haette
    function szeneMelden() {
      if (benutzt && aktuell) wurzel.dataset.szene = aktuell.nr;
    }

    function benutzen() {
      benutzt = true;
      szeneMelden();
    }

    function markieren(s, rollen) {
      if (!s || s === aktuell) return;
      if (aktuell) {
        aktuell.li.classList.remove("laeuft");
        if (aktuell.abschnitt) aktuell.abschnitt.classList.remove("laeuft");
      }
      aktuell = s;
      szeneMelden();
      s.li.classList.add("laeuft");
      if (s.abschnitt) s.abschnitt.classList.add("laeuft");
      if (lauf) {
        lauf.textContent = (lauf.dataset.vorlage || "").replace("{nr}", s.nr).replace("{n}", String(szenen.length));
        lauf.hidden = false;
      }
      if (rollen && mitrollen()) s.li.scrollIntoView({ block: "nearest" });
    }

    function spielen() { ruhig(player.play()); }

    function spulen(sekunden) {
      if (player.readyState >= 1) { player.currentTime = sekunden; return; }
      player.addEventListener("loadedmetadata", () => { player.currentTime = sekunden; }, { once: true });
    }

    function clipLaden(i, abspielen, rollen) {
      const s = ziele[i];
      if (!s) return;
      if (player.getAttribute("src") !== s.src) player.src = s.src;
      markieren(s, rollen);
      if (abspielen) spielen();
    }

    // Klick auf Knopf oder Spur, in beiden Arten gleich: die Szene laeuft. Der Knopf steht schon in der Szene,
    // ein Spurabschnitt holt sie ins Bild (auch wenn sie schon laeuft), ausser ein Feld der Liste hat den Fokus.
    // Mit Kasten zeigt er die gewaehlte Szene sofort: der Klick ist ein ausdruecklicher Wunsch.
    function springen(s, insBild) {
      if (modus === "video") { spulen(s.start); markieren(s, false); if (kasten) kasten.zeigen(s); spielen(); }
      else clipLaden(ziele.indexOf(s), true, false);
      benutzen();
      if (insBild && !feldHatFokus(liste)) s.li.scrollIntoView({ block: "nearest" });
    }

    function abspielfehler() {
      if (fehler) fehler.hidden = false;
      if (modus !== "clips") return;
      const i = ziele.indexOf(aktuell);
      if (i < 0 || versucht.has(i)) return;
      versucht.add(i);
      if (i + 1 < ziele.length) clipLaden(i + 1, gestartet, gestartet);
    }

    if (!player || !ziele.length) return null;
    ziele.forEach((s) => {
      if (s.knopf) s.knopf.addEventListener("click", () => springen(s, false));
      if (s.abschnitt) s.abschnitt.addEventListener("click", () => springen(s, true));
    });
    player.addEventListener("play", () => { gestartet = true; benutzen(); });
    player.addEventListener("playing", () => { if (fehler) fehler.hidden = true; });   // laeuft wieder: Hinweis weg
    player.addEventListener("error", abspielfehler);
    if (modus === "video") {
      const folgen = () => {
        const t = player.currentTime + 0.05;
        markieren(ziele.filter((s) => s.start <= t).pop() || ziele[0], !player.paused);
        kastenFolgen();
      };
      player.addEventListener("timeupdate", folgen);
      player.addEventListener("seeked", folgen);         // zuerst: benutzen meldet die Szene am neuen Ort
    } else {
      player.addEventListener("ended", () => {
        const i = ziele.indexOf(aktuell);
        if (i + 1 < ziele.length) clipLaden(i + 1, true, true); else clipLaden(0, false, false);
      });
    }

    player.addEventListener("seeked", () => {
      const eigener = eigenerSprung !== null && Math.abs(player.currentTime - eigenerSprung) < 0.05;
      eigenerSprung = null;
      if (!eigener) benutzen();
    });

    const ziel = /^#szene-([0-9]{1,3})$/.exec(window.location.hash);
    const anfang = (ziel && ziele.find((s) => s.nr === ziel[1])) || null;
    if (modus === "video") {
      if (anfang) { eigenerSprung = anfang.start; spulen(anfang.start); }
      markieren(anfang || ziele[0], false);
      if (kasten) kasten.zeigen(aktuell);
    } else {
      const quelle = player.getAttribute("src");
      const i = anfang ? ziele.indexOf(anfang) : Math.max(0, ziele.findIndex((s) => s.src === quelle));
      clipLaden(i, false, false);
    }
    if (player.error) abspielfehler();          // Fehler kam schon vor diesem Skript
    return kasten ? (nr) => kasten.zeigen(ziele.find((s) => s.nr === nr)) : null;
  }

  function pruefseite() {
    const wurzel = document.querySelector(".werkbank.pruefen[data-modus]");
    if (!wurzel) return;
    spurBreiten(wurzel);
    formularAnschliessen(wurzel, playerAnschliessen(wurzel, szenenLesen(wurzel)));
    einmalSenden();
    wurzel.dataset.bereit = "1";
  }

  pruefseite();
  uebersicht();
}());

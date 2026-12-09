// Lange Videos (08.12.): Pruefseite und Vorschau der Uebersicht. Nur Bequemlichkeit: ohne dieses Skript bleibt
// alles benutzbar. Es liest nur data-Angaben aus dem HTML (Modus, Start, Laenge, Quelle je Szene), ruft nichts ab
// und merkt sich noch nicht abgegebene Eingaben nur in sessionStorage dieses Tabs. Seitenvertrag:
// werkbank_pruefen.py (.werkbank.pruefen[data-modus][data-aid], #wb-player, .spur, li.szene, #wb-abgabe).
(function () {
  "use strict";

  const SPEICHER = "wb-pruefen:";
  const FELD = /^([uwt])-(g|[1-9][0-9]{0,2})$/;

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

  // --- Pruefseite: Eingaben merken und zaehlen ---------------------------------------------------------

  function textGleich(a, b) {
    const norm = (x) => x.replace(/\r\n?/g, "\n").split("\n").map((z) => z.replace(/\s+$/, "")).join("\n").trim();
    return norm(a) === norm(b);
  }

  // Die Marke dessen, was die Seite fuer diese Stelle zeigte (v-{nr}, v-g; Stand, Fassung, Clip, Vorschlag).
  // Ohne Marke (Gliederung ohne Urteil) zaehlt sie als leer.
  function marke(form, wo) {
    const feld = form.elements.namedItem("v-" + wo);
    return feld && typeof feld.value === "string" ? feld.value : "";
  }

  // Die Marke des gespeicherten Wunsches, den die Seite zeigte (ws-{nr}, ws-g); fehlt sie, null. Das Skript liest
  // sie nur, setzt und speichert sie nie als Feld.
  function wunschMarke(form, wo) {
    const feld = form.elements.namedItem("ws-" + wo);
    return feld && typeof feld.value === "string" ? feld.value : null;
  }

  // Nur was vom Anfangswert abweicht, je Feld mit der Marke der Stelle, die die Seite zeigte; ein Wunsch dazu mit
  // der Marke des Wunsches, den die Seite dabei zeigte.
  function eingabenSammeln(form) {
    const gemerkt = {};
    alle(form, "input[type=radio], textarea").forEach((feld) => {
      const teile = FELD.exec(feld.name);
      if (!teile) return;
      const v = marke(form, teile[2]);
      if (feld.type === "radio" && feld.checked && !feld.defaultChecked) gemerkt[feld.name] = { w: feld.value, v };
      if (feld.type !== "radio" && feld.value !== feld.defaultValue) {
        gemerkt[feld.name] = teile[1] === "w" ? { w: feld.value, v, ws: wunschMarke(form, teile[2]) }
          : { w: feld.value, v };
      }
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

  // Nie in eine Stelle, die sich seitdem geaendert hat (andere Marke: neue Fassung, neuer Clip, neuer Vorschlag),
  // nie ein Radio, das die Seite fuer die Szene nicht (mehr) anbietet. Ein Wunsch nur, wenn die Seite noch denselben
  // gespeicherten Wunsch zeigt wie beim Merken: sonst loeschte ein gemerktes leeres Feld einen Wunsch, den niemand
  // gesehen hat. Was nicht passt, faellt beim anschliessenden Speichern aus dem Speicher.
  function einsetzen(form, gemerkt) {
    Object.keys(gemerkt).forEach((name) => {
      const teile = FELD.exec(name);
      const eintrag = gemerkt[name];
      if (!teile || !eintrag || typeof eintrag.w !== "string" || eintrag.v !== marke(form, teile[2])) return;
      if (teile[1] === "w" && (typeof eintrag.ws !== "string" || eintrag.ws !== wunschMarke(form, teile[2]))) return;
      if (teile[1] === "u") {
        const knopf = alle(form, "input[type=radio]").find((r) => r.name === name && r.value === eintrag.w);
        if (knopf) knopf.checked = true;
        return;
      }
      const feld = alle(form, "textarea").find((t) => t.name === name);
      if (!feld) return;
      feld.value = eintrag.w;
      const huelle = feld.closest("details");
      if (huelle && teile[1] === "t" && !textGleich(feld.value, feld.defaultValue)) huelle.open = true;
    });
  }

  // Wie werkbank_pruefen.py zaehlt: "noch offen" nur, wo eine Entscheidung auf dich wartet. Eine fertige Szene
  // (data-art="oeffnen") auf "So lassen" zaehlt nirgends, "wieder oeffnen" zaehlt als nochmal.
  function zaehlen(wurzel, form) {
    const stand = { passt: 0, nochmal: 0, selbst: 0, offen: 0 };
    const orte = new Set();
    alle(form, "input[type=radio], textarea").forEach((feld) => {
      const teile = FELD.exec(feld.name);
      if (teile && (teile[1] === "u" || teile[1] === "t")) orte.add(teile[2]);
    });
    orte.forEach((wo) => {
      const text = form.elements.namedItem("t-" + wo);
      if (text && text.tagName === "TEXTAREA" && !textGleich(text.value, text.defaultValue)) {
        stand.selbst += 1;                  // eigener Text hat beim Abgeben Vorrang vor der Wahl
        return;
      }
      const gewaehlt = alle(form, "input[type=radio]:checked").find((r) => r.name === "u-" + wo);
      if (!gewaehlt || !(gewaehlt.value in stand)) return;
      const urteil = gewaehlt.closest("fieldset[data-art]");
      if (gewaehlt.value === "offen" && urteil && urteil.dataset.art === "oeffnen") return;
      stand[gewaehlt.value] += 1;
    });
    alle(wurzel, "[data-zahl]").forEach((s) => {
      if (s.dataset.zahl in stand) s.textContent = String(stand[s.dataset.zahl]);
    });
  }

  function formularAnschliessen(wurzel) {
    const form = document.getElementById("wb-abgabe");
    if (!form) return;
    const schluessel = SPEICHER + wurzel.dataset.aid;
    const meldung = new URLSearchParams(window.location.search).get("m");
    // Nur die gelungene Abgabe leert, und nur einmal beim Ankommen: danach verschwinden m/n/s aus der Adresse
    // (Hash und andere Angaben bleiben), damit Neuladen oder Zurueck neue Markierungen nicht wieder loescht.
    // "Wuensche speichern" schickt keine Markierungen, die bleiben stehen.
    if (meldung === "abgabe") {
      try { sessionStorage.removeItem(schluessel); } catch (_) { /* nichts zu leeren */ }
      const adresse = new URL(window.location.href);
      ["m", "n", "s"].forEach((k) => adresse.searchParams.delete(k));
      try {
        history.replaceState(history.state, "", adresse.pathname + adresse.search + adresse.hash);
      } catch (_) { /* Adresse bleibt, nur Neuladen leert dann noch einmal */ }
    } else {
      einsetzen(form, lesen(schluessel));
      speichern(schluessel, form);          // nur behalten, was eingesetzt wurde: Veraltetes faellt heraus
    }
    const aenderung = () => { zaehlen(wurzel, form); speichern(schluessel, form); };
    form.addEventListener("change", aenderung);
    form.addEventListener("input", aenderung);
    zaehlen(wurzel, form);
  }

  // Doppelt gedrueckt schickt nur einmal: das zweite Absenden derselben Seite faellt weg. Der Knopf bleibt
  // bedienbar (nicht disabled, sonst fehlt sein Wert im Formular); kommt die Seite aus dem Verlauf zurueck, gilt
  // sie wieder als frisch.
  function einmalSenden() {
    const formulare = alle(document, "form#wb-abgabe, form[id^='wb-nochmal-'], form#wb-neu-bauen");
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

  function playerAnschliessen(wurzel, szenen) {
    const player = document.getElementById("wb-player");
    const modus = player ? wurzel.dataset.modus : "leer";
    const lauf = wurzel.querySelector("[data-lauf]");
    const fehler = wurzel.querySelector("[data-abspielfehler]");
    const liste = wurzel.querySelector("ol.szenen");
    const ziele = szenen.filter((s) => (modus === "video" ? s.start !== null : modus === "clips" && s.src));
    let aktuell = null;
    let gestartet = false;
    const versucht = new Set();

    szenen.forEach((s) => { if (s.knopf) s.knopf.disabled = ziele.indexOf(s) < 0; });

    function markieren(s, rollen) {
      if (!s || s === aktuell) return;
      if (aktuell) {
        aktuell.li.classList.remove("laeuft");
        if (aktuell.abschnitt) aktuell.abschnitt.classList.remove("laeuft");
      }
      aktuell = s;
      s.li.classList.add("laeuft");
      if (s.abschnitt) s.abschnitt.classList.add("laeuft");
      if (lauf) {
        lauf.textContent = (lauf.dataset.vorlage || "").replace("{nr}", s.nr).replace("{n}", String(szenen.length));
        lauf.hidden = false;
      }
      if (rollen && !feldHatFokus(liste)) s.li.scrollIntoView({ block: "nearest" });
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
    function springen(s, insBild) {
      if (modus === "video") { spulen(s.start); markieren(s, false); spielen(); }
      else clipLaden(ziele.indexOf(s), true, false);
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

    if (!player || !ziele.length) return;
    ziele.forEach((s) => {
      if (s.knopf) s.knopf.addEventListener("click", () => springen(s, false));
      if (s.abschnitt) s.abschnitt.addEventListener("click", () => springen(s, true));
    });
    player.addEventListener("play", () => { gestartet = true; });
    player.addEventListener("playing", () => { if (fehler) fehler.hidden = true; });   // laeuft wieder: Hinweis weg
    player.addEventListener("error", abspielfehler);
    if (modus === "video") {
      const folgen = () => {
        const t = player.currentTime + 0.05;
        markieren(ziele.filter((s) => s.start <= t).pop() || ziele[0], !player.paused);
      };
      player.addEventListener("timeupdate", folgen);
      player.addEventListener("seeked", folgen);
    } else {
      player.addEventListener("ended", () => {
        const i = ziele.indexOf(aktuell);
        if (i + 1 < ziele.length) clipLaden(i + 1, true, true); else clipLaden(0, false, false);
      });
    }

    const ziel = /^#szene-([0-9]{1,3})$/.exec(window.location.hash);
    const anfang = (ziel && ziele.find((s) => s.nr === ziel[1])) || null;
    if (modus === "video") {
      if (anfang) spulen(anfang.start);
      markieren(anfang || ziele[0], false);
    } else {
      const quelle = player.getAttribute("src");
      const i = anfang ? ziele.indexOf(anfang) : Math.max(0, ziele.findIndex((s) => s.src === quelle));
      clipLaden(i, false, false);
    }
    if (player.error) abspielfehler();          // Fehler kam schon vor diesem Skript
  }

  function pruefseite() {
    const wurzel = document.querySelector(".werkbank.pruefen[data-modus]");
    if (!wurzel) return;
    spurBreiten(wurzel);
    playerAnschliessen(wurzel, szenenLesen(wurzel));
    formularAnschliessen(wurzel);
    einmalSenden();
    wurzel.dataset.bereit = "1";
  }

  pruefseite();
  uebersicht();
}());

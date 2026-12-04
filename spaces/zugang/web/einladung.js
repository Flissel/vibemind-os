"use strict";
// Der Einladungswert steht hinter dem # der Adresse. Er erreicht den Server erst im Koerper der Anfrage.
(function () {
  const formular = document.getElementById("formular");
  const meldung = document.getElementById("meldung");
  const wert = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);   // den Wert aus der Adresszeile nehmen

  function zeigen(text, fehler) {
    meldung.textContent = text;
    meldung.classList.toggle("fehler", Boolean(fehler));
    meldung.hidden = false;
  }

  if (!wert) {
    formular.hidden = true;
    zeigen("Dieser Link ist unvollständig. Bitte den ganzen Link aus der Einladung öffnen.", true);
    return;
  }

  formular.addEventListener("submit", async function (ereignis) {
    ereignis.preventDefault();
    const passwort = document.getElementById("passwort").value;
    if (passwort !== document.getElementById("wiederholung").value) {
      zeigen("Die beiden Eingaben stimmen nicht überein.", true);
      return;
    }
    let antwort;
    try {
      antwort = await fetch("/v1/einladung", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wert: wert, passwort: passwort }),
      });
    } catch (fehler) {
      zeigen("Der Dienst ist gerade nicht erreichbar. Bitte später erneut versuchen.", true);
      return;
    }
    if (antwort.status === 204) {
      formular.hidden = true;
      zeigen("Das Passwort ist gesetzt. Du kannst dich jetzt in der App anmelden.", false);
      return;
    }
    const texte = {
      404: "Diese Einladung gibt es nicht.",
      410: "Diese Einladung gilt nicht mehr. Bitte eine neue anfordern.",
      422: "Das Passwort braucht 12 bis 128 Zeichen.",
      503: "Die Anmeldung ist gerade nicht erreichbar. Bitte später erneut versuchen.",
    };
    zeigen(texte[antwort.status] || "Das hat nicht geklappt.", true);
  });
})();

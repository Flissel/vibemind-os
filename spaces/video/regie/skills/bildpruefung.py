"""Bildpruefung der Probe-Folien eines Skills: die zweite Stufe nach der Textpruefung des Stilblatts, und die Sperre.

Die Textpruefung (``stilblatt.py``) ist nur ein Vorfilter. Ob Text lesbar und im Bild bleibt, entscheidet allein
diese Pruefung am gerenderten Bild (Entscheidung der Koordination, 16.12.): Ein Skill mit Stilblatt ist nur nutzbar,
auch im Probelauf, wenn zu genau seinem Inhalt (``Skill.pruefsumme``) ein bestandenes ``probe/ergebnis.json`` vorliegt
(``bild_freigabe``).

Zwei Teile:

- ``pruefskript``: das Skript, das ``probe.probe_html`` in jede Probe-Folie setzt. Es misst im Browser den Endzustand
  aller Animationen (vier Befunde, siehe dort) und setzt oben links fuenf Quadrate (``MARKER``): je Befund Magenta,
  zuletzt ``lief`` in Gruen. Jede Ausnahme laesst ``lief`` weg; dann gilt die Folie als nicht geprueft.
- Werkzeuge fuer ``probe.probe_folien``, das jede Vorlage mit und ohne Stilblatt rendert und vergleicht:
  ``ist_gesetzt`` liest ein Quadrat, ``bereich_gleich`` vergleicht einen Bereich des Marken-Rahmens.

Das Modul startet nichts und schreibt nichts; ``bild_freigabe`` liest nur ``<skill>/probe/ergebnis.json``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .skill import Skill
from .stilblatt import KONTRAST_MIN

PRUEF_VERSION = 1
PROBE_ORDNER = "probe"
ERGEBNIS_DATEI = "ergebnis.json"
ERGEBNIS_MAX_BYTES = 256 * 1024
GRUND_MAX = 200

# Groesse der Folie: .wurzel { width: 1920px; height: 1080px } (video_werkbank/vorlagen/stil.css, Zeile 4)
BILD_BREITE, BILD_HOEHE = 1920, 1080

# Mitte von fuenf Quadraten 24 x 24 oben links; das Skript setzt jedes bei left = x - 12, top = 0.
MARKER = {"ueberlauf": (12, 12), "ausserhalb": (36, 12), "verdeckt": (60, 12), "kontrast": (84, 12), "lief": (108, 12)}
MARKER_STREIFEN = (0, 0, 120, 24)                      # x, y, breite, hoehe: die fuenf Quadrate zusammen
BEFUNDE = ("ueberlauf", "ausserhalb", "verdeckt", "kontrast")
MARKER_KLASSE = "probe-marker"                         # nicht in stilblatt.ERLAUBTE_KLASSEN

# Flaechen des Marken-Rahmens (x, y, breite, hoehe) bei 1920 x 1080, so wie die Probe-Folien ihn zeigen: Erklaer-Rahmen
# ohne Figur und ohne Bild, Layout v0 (probe.PROBE_ERKLAER, probe.PROBE_SZENE). Jede Flaeche liegt einige Pixel
# innerhalb dessen, was nur der Rahmen zeichnet, damit die Kante benachbarten Inhalts nicht zaehlt.
RAHMEN_BEREICHE: tuple[tuple[int, int, int, int], ...] = (
    # Kopfzeile mit Firma und Logo: erklaer.css Zeile 4 (.erklaer .kopfzeile: left 56px, top 34px, right 56px,
    # height 44px, also y 34-78) samt dem leeren Rand bis vor das Schild der Stufe (Zeile 10: top 104px, Ring
    # box-shadow 4px, also ab y 100). Bereich y 28-96, x 4-1916: unter dem Markerstreifen (y < 24), ueber dem Inhalt
    # (.erklaer .schritt top 120px, Zeile 27).
    (4, 28, 1912, 68),
    # Fuss mit Leuchtlinie: erklaer.css Zeile 22 (.erklaer .leuchtlinie: bottom 64px, height 3px, also y 1013-1016)
    # zwischen dem Ende des Inhalts (.erklaer .schritt bottom 70px, Zeile 27: y 1010) und dem Fortschritt (y 1074).
    # Bereich y 1014-1070.
    (4, 1014, 1912, 56),
    # Fortschrittsleiste: stil.css Zeile 77 (.fortschritt: bottom 0, height 6px, also y 1074-1080; erklaer.css Zeile 24
    # hebt nur z-index). Bereich y 1075-1079. Ihr Ende wandert mit der Zeit, steht aber in beiden Renders gleich.
    (4, 1075, 1912, 4),
)
RAHMEN_KANAL_TOLERANZ = 8
RAHMEN_ANTEIL_MAX = 0.001

_FARBEN = {"magenta": ((200, 255), (0, 90), (200, 255)), "gruen": ((0, 90), (200, 255), (0, 90))}


# --- Quadrate und Bereiche --------------------------------------------------------------------


def ist_gesetzt(rgb: tuple[int, int, int], farbe: str) -> bool:
    """Ist der Pixel ``rgb`` (aus dem kodierten Video) ein gesetztes Quadrat der Farbe ``farbe``?

    ``"magenta"``: r >= 200, g <= 90, b >= 200; ``"gruen"``: r <= 90, g >= 200, b <= 90.
    Andere Farbe: ``ValueError``."""
    if farbe not in _FARBEN:
        raise ValueError(f"Unbekannte Markerfarbe {farbe!r}.")
    return all(unten <= kanal <= oben for kanal, (unten, oben) in zip(rgb, _FARBEN[farbe], strict=True))


def bereich_gleich(a: bytes, b: bytes) -> bool:
    """Zeigen zwei Bereiche (rgb24, gleiche Groesse) dasselbe? Gleich heisst: hoechstens ``RAHMEN_ANTEIL_MAX`` der
    Pixel haben in einem Kanal einen Abstand ueber ``RAHMEN_KANAL_TOLERANZ``. Ungleiche Laenge, leer oder keine
    ganzen Pixel: ``False``."""
    if len(a) != len(b) or not a or len(a) % 3:
        return False
    if a == b:
        return True
    pixel = len(a) // 3
    abweichend = 0
    for i in range(0, len(a), 3):
        if (abs(a[i] - b[i]) > RAHMEN_KANAL_TOLERANZ or abs(a[i + 1] - b[i + 1]) > RAHMEN_KANAL_TOLERANZ
                or abs(a[i + 2] - b[i + 2]) > RAHMEN_KANAL_TOLERANZ):
            abweichend += 1
    return abweichend <= pixel * RAHMEN_ANTEIL_MAX + 1e-9


# --- das Pruefskript --------------------------------------------------------------------------

# Lesbare Quelle des Skripts. Die Werte in __GROSS__ setzt ``pruefskript`` aus Python ein (nie doppelt geschrieben).
# Kein "</" im Skript, sonst endete das <script> der Folie zu frueh.
_SKRIPT_QUELLE = r"""
/* Pruefskript der Probe-Folie (Bildpruefung, zweite Stufe nach der Textpruefung des Stilblatts).

   Laeuft, wenn die Schriften geladen sind. Misst den Endzustand aller Animationen: jede Animation steht sofort an
   ihrem Ende, ihr fill bleibt (so zeigt ein Stilblatt, das eine Einblendung der Werkbank ersetzt und dabei auf der
   blassen Grundstufe endet, blassen Text). Danach setzt es in #szene oben links fuenf Quadrate 24 x 24: je Befund
   Magenta, zuletzt "lief" in Gruen. Jede Ausnahme laesst alle Quadrate weg; ohne "lief" gilt die Folie als nicht
   geprueft. Gelesen werden die Quadrate aus dem gerenderten Video (bildpruefung.py, probe.py).

   Befunde:
   - ueberlauf: ein Kasten der Vorlagen ist innen hoeher oder breiter als aussen (wie in Task 7).
   - ausserhalb: ein Textelement liegt nicht ganz im Bild (1 px Spiel), hat Breite oder Hoehe 0, ist blass
     (Produkt der opacity bis zur Wurzel des Dokuments unter OPAZITAET_MIN) oder nicht sichtbar (visibility).
   - verdeckt: an der Mitte oder an einer der vier um EINZUG eingerueckten Ecken liegt zuoberst eine Ebene, die
     malt und weder das Element noch ein Nachfahre noch ein Vorfahre ist.
   - kontrast: Kontrast (WCAG) der sichtbaren Schrift gegen den sichtbaren Grund unter KONTRAST_MIN; Schrift und
     Grund werden Schicht fuer Schicht wie im Browser gemischt (Alpha der Farben, opacity jedes Elements). Liegt
     auf dem Weg ein background-image, ist der Kontrast nicht sicher bestimmbar: das gilt als durchgefallen.

   Ein Textelement ist ein Element unter .wurzel mit eigenem, nicht leerem Textknoten, mit mindestens einem
   Rechteck, nicht selbst ganz durchsichtig, kein Marker und nicht im Rahmen der Werkbank (RAHMEN): den erreicht
   kein Stilblatt, ihn prueft der Bildvergleich der Rahmen-Bereiche. */
(function () {
  "use strict";

  var KONTRAST_MIN = __KONTRAST_MIN__;        // aus stilblatt.py
  var MARKER = __MARKER__;                    // Name -> Mitte x des Quadrats (Mitte y ist 12), aus bildpruefung.py
  var BEFUNDE = __BEFUNDE__;                  // die vier Befunde in fester Reihenfolge
  var MARKER_KLASSE = "__MARKER_KLASSE__";    // kein Stilblatt kann diese Klasse ansprechen
  var BREITE = __BREITE__;
  var HOEHE = __HOEHE__;
  var MAGENTA = "#FF00FF";
  var GRUEN = "#00FF00";
  var RAND = 1;                               // ausserhalb: so viele px Spiel am Bildrand
  var OPAZITAET_MIN = 0.6;                    // ausserhalb: blasser ist Text nicht mehr sicher lesbar
  var MALT_AB = 0.05;                         // verdeckt: blasser malt eine Ebene nicht
  var EINZUG = 4;                             // verdeckt: Ecken so viele px nach innen

  // Ueberlauf: dieselben Kaesten wie in Task 7
  var UEBERLAUF = ".schritt,.bewegung,.inhalt,.kopf,.unter,.zahlzeile,.zitat,.von,.punkte li,.spalte," +
    ".agenda li,.codekarte,.ausgang,.bildschirm";
  // Rahmen der Werkbank (Kopfzeile, Schild, Stufen, Leuchtlinie, Fortschritt, Figur, Blende)
  var RAHMEN = ".kopfzeile,.schild,.stufen,.leuchtlinie,.fortschritt,.figur,.figurname,.blende";

  // Endzustand fuer die Dauer der Messung: jede Animation sofort am Ende, fill bleibt; keine Uebergaenge; jedes
  // Element zaehlt beim Punkttest. Ausnahme: der Zoom der Werkbank (.bewegung.zoom) ist eine Kamerafahrt ueber die
  // ganze Folie, die kein Stilblatt erreicht; an seinem Ende (scale 1.04) liefe jede Folie ueber .schritt hinaus.
  // Er bleibt fuer die Messung am Anfang.
  var ENDZUSTAND =
    ".wurzel *, .wurzel *::before, .wurzel *::after {" +
    " animation-duration:0s!important; animation-delay:0s!important;" +
    " animation-iteration-count:1!important; animation-play-state:running!important;" +
    " transition:none!important; pointer-events:auto!important; }" +
    " .wurzel .bewegung.zoom { animation-name:none!important; }";

  function stil(e) {
    return window.getComputedStyle(e);
  }

  // Eine berechnete Zahl; was keine endliche Zahl ist, bricht die Messung ab (dann kein "lief").
  function zahl(text) {
    var z = parseFloat(text);
    if (!isFinite(z)) {
      throw new Error("keine Zahl");
    }
    return z;
  }

  // Berechnete Farbe "rgb(r, g, b)" oder "rgba(r, g, b, a)" (auch mit Leerzeichen und /) als [r, g, b, a];
  // jede andere Form: null (wer sie bekommt, entscheidet zur sicheren Seite).
  function farbe(text) {
    var m = /^rgba?\(\s*([0-9.]+)[\s,]+([0-9.]+)[\s,]+([0-9.]+)\s*(?:[,\/]\s*([0-9.]+)(%?)\s*)?\)$/.exec(
      String(text).trim());
    if (m === null) {
      return null;
    }
    var a = m[4] === undefined ? 1 : parseFloat(m[4]) / (m[5] === "%" ? 100 : 1);
    var werte = [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), Math.max(0, Math.min(1, a))];
    for (var i = 0; i < 4; i++) {
      if (!isFinite(werte[i])) {
        return null;
      }
    }
    return werte;
  }

  function istMarker(e) {
    return e.classList !== undefined && e.classList.contains(MARKER_KLASSE);
  }

  // Hat e einen eigenen Textknoten, der nicht nur Leerraum ist?
  function eigenerText(e) {
    for (var n = e.firstChild; n !== null; n = n.nextSibling) {
      if (n.nodeType === 3 && n.nodeValue.trim() !== "") {
        return true;
      }
    }
    return false;
  }

  // Produkt der opacity von e und allen Vorfahren bis zur Wurzel des Dokuments
  function opazitaet(e) {
    var p = 1;
    for (var k = e; k !== null; k = k.parentElement) {
      p *= zahl(stil(k).opacity);
    }
    return p;
  }

  function textElemente(wurzel) {
    var liste = [];
    var alle = wurzel.querySelectorAll("*");
    for (var i = 0; i < alle.length; i++) {
      var e = alle[i];
      if (istMarker(e) || e.closest(RAHMEN) !== null) {
        continue;
      }
      if (!eigenerText(e) || e.getClientRects().length === 0) {
        continue;
      }
      if (zahl(stil(e).opacity) === 0) {      // selbst ganz durchsichtig: in beiden Renders kein Text
        continue;
      }
      liste.push(e);
    }
    return liste;
  }

  // --- ueberlauf ---------------------------------------------------------------------------------

  function ueberlauf() {
    var alle = document.querySelectorAll(UEBERLAUF);
    for (var i = 0; i < alle.length; i++) {
      var e = alle[i];
      if (e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2) {
        return true;
      }
    }
    return false;
  }

  // --- ausserhalb --------------------------------------------------------------------------------

  // r: Rechteck von e, w: Rechteck der Wurzel (das Bild)
  function ausserhalb(e, r, w) {
    if (r.width <= 0 || r.height <= 0) {
      return true;
    }
    var x = r.left - w.left;
    var y = r.top - w.top;
    if (x < -RAND || y < -RAND || x + r.width > BREITE + RAND || y + r.height > HOEHE + RAND) {
      return true;
    }
    if (opazitaet(e) < OPAZITAET_MIN) {
      return true;
    }
    return stil(e).visibility !== "visible";
  }

  // --- verdeckt ----------------------------------------------------------------------------------

  // Malt k an seiner Stelle etwas? Unsichtbare Ebenen (etwa die Blende mit opacity 0) malen nicht.
  function malt(k) {
    var s = stil(k);
    if (s.visibility !== "visible" || opazitaet(k) < MALT_AB) {
      return false;
    }
    var art = k.tagName.toLowerCase();
    if (art === "img" || art === "svg" || art === "canvas" || art === "video") {
      return true;
    }
    var grund = farbe(s.backgroundColor);
    if (grund === null || grund[3] > 0 || s.backgroundImage !== "none") {
      return true;                            // eine Farbe, die nicht lesbar ist, gilt als malend
    }
    var seiten = ["Top", "Right", "Bottom", "Left"];
    for (var i = 0; i < seiten.length; i++) {
      var linie = farbe(s["border" + seiten[i] + "Color"]);
      if (zahl(s["border" + seiten[i] + "Width"]) > 0 && (linie === null || linie[3] > 0)) {
        return true;
      }
    }
    return eigenerText(k);
  }

  // Die oberste Ebene am Punkt, die malt und kein Marker ist; null, wenn keine
  function obersteMalende(x, y) {
    var liste = document.elementsFromPoint(x, y);
    for (var i = 0; i < liste.length; i++) {
      if (!istMarker(liste[i]) && malt(liste[i])) {
        return liste[i];
      }
    }
    return null;
  }

  function verdeckt(e, r) {
    var dx = Math.min(EINZUG, r.width / 2);
    var dy = Math.min(EINZUG, r.height / 2);
    var punkte = [[r.left + r.width / 2, r.top + r.height / 2],
                  [r.left + dx, r.top + dy], [r.right - dx, r.top + dy],
                  [r.left + dx, r.bottom - dy], [r.right - dx, r.bottom - dy]];
    for (var i = 0; i < punkte.length; i++) {
      var oben = obersteMalende(punkte[i][0], punkte[i][1]);
      // Vorfahren verdecken ihren eigenen Text nicht (an eingerueckten Ecken liefern Zeilenkaesten oft die Eltern)
      if (oben !== null && oben !== e && !e.contains(oben) && !oben.contains(e)) {
        return true;
      }
    }
    return false;
  }

  // --- kontrast ----------------------------------------------------------------------------------

  // Farben als [r, g, b, a], vormultipliziert: r, g, b schon mit a malgenommen
  function vormultipliziert(c) {
    return [c[0] * c[3], c[1] * c[3], c[2] * c[3], c[3]];
  }

  function ueber(oben, unten) {
    var rest = 1 - oben[3];
    return [oben[0] + rest * unten[0], oben[1] + rest * unten[1], oben[2] + rest * unten[2], oben[3] + rest * unten[3]];
  }

  function mal(c, faktor) {
    return [c[0] * faktor, c[1] * faktor, c[2] * faktor, c[3] * faktor];
  }

  // Was an der Stelle von e zu sehen ist, Schicht fuer Schicht wie im Browser: e zeichnet seinen Grund und darueber
  // (mit schrift) seine Schrift; jedes Element darueber nimmt das Gezeichnete seines Kinds mit dessen opacity und
  // legt es ueber den eigenen Grund; ganz unten liegt weisse Leinwand. null, wenn ein background-image auf dem Weg
  // liegt oder eine Farbe nicht lesbar ist.
  function sichtbar(e, schrift) {
    var k = e;
    var schicht = null;
    while (k !== null) {
      var s = stil(k);
      var grund = farbe(s.backgroundColor);
      if (grund === null || s.backgroundImage !== "none") {
        return null;
      }
      var eigen = vormultipliziert(grund);
      if (schicht === null) {
        schicht = schrift === null ? eigen : ueber(vormultipliziert(schrift), eigen);
      } else {
        schicht = ueber(schicht, eigen);
      }
      schicht = mal(schicht, zahl(s.opacity));
      k = k.parentElement;
    }
    var leinwand = ueber(schicht, [255, 255, 255, 1]);
    return [leinwand[0], leinwand[1], leinwand[2]];
  }

  // relative Leuchtdichte wie in stilblatt.py
  function leuchtdichte(c) {
    var summe = 0;
    var gewicht = [0.2126, 0.7152, 0.0722];
    for (var i = 0; i < 3; i++) {
      var k = c[i] / 255;
      summe += gewicht[i] * (k <= 0.03928 ? k / 12.92 : Math.pow((k + 0.055) / 1.055, 2.4));
    }
    return summe;
  }

  function kontrastZuGering(e) {
    var schrift = farbe(stil(e).color);
    if (schrift === null) {
      return true;
    }
    var text = sichtbar(e, schrift);
    var grund = sichtbar(e, null);
    if (text === null || grund === null) {
      return true;                            // nicht sicher bestimmbar: gilt als durchgefallen
    }
    var a = leuchtdichte(text);
    var b = leuchtdichte(grund);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) < KONTRAST_MIN;
  }

  // --- Messung und Marker ------------------------------------------------------------------------

  function messen(wurzel) {
    var befund = {"ueberlauf": ueberlauf(), "ausserhalb": false, "verdeckt": false, "kontrast": false};
    var w = wurzel.getBoundingClientRect();
    var texte = textElemente(wurzel);
    if (texte.length === 0) {
      throw new Error("kein Text auf der Folie");   // dann ist nichts Messbares ausgelegt
    }
    for (var i = 0; i < texte.length; i++) {
      var e = texte[i];
      var r = e.getBoundingClientRect();
      if (ausserhalb(e, r, w)) {
        befund["ausserhalb"] = true;
      }
      if (verdeckt(e, r)) {
        befund["verdeckt"] = true;
      }
      if (kontrastZuGering(e)) {
        befund["kontrast"] = true;
      }
    }
    return befund;
  }

  function setzen(szene, name, inhalt) {
    var m = document.createElement("div");
    m.className = MARKER_KLASSE;
    m.style.cssText = "position:absolute;left:" + (MARKER[name] - 12) + "px;top:0;width:24px;height:24px;" +
      "margin:0;padding:0;border:0;opacity:1;visibility:visible;background:" + inhalt +
      ";z-index:2147483647;pointer-events:none";
    szene.appendChild(m);
  }

  function pruefen() {
    var befund = null;
    var vorlaeufig = null;
    try {
      vorlaeufig = document.createElement("style");
      vorlaeufig.textContent = ENDZUSTAND;
      document.head.appendChild(vorlaeufig);
      var wurzel = document.querySelector(".wurzel");
      zahl(stil(wurzel).opacity);             // Stil neu berechnen lassen, bevor gemessen wird
      wurzel.getBoundingClientRect();
      befund = messen(wurzel);
    } catch (fehler) {
      befund = null;
    } finally {
      try {
        if (vorlaeufig !== null && vorlaeufig.parentNode !== null) {
          vorlaeufig.remove();
        }
      } catch (fehler) {
        befund = null;                        // ohne den alten Stil ist das Bild nicht die Folie
      }
    }
    if (befund === null) {
      return;                                 // kein "lief": die Folie gilt als nicht geprueft
    }
    try {
      var szene = document.getElementById("szene");
      BEFUNDE.forEach(function (name) {
        if (befund[name] === true) {
          setzen(szene, name, MAGENTA);
        }
      });
      setzen(szene, "lief", GRUEN);           // zuletzt: alle Befunde stehen fest
    } catch (fehler) {
      return;                                 // dann fehlt das gruene Quadrat
    }
  }

  document.fonts.ready.then(pruefen);
})();
"""


def pruefskript() -> str:
    """Das ``<script>``, das ``probe.probe_html`` vor ``</body>`` jeder Probe-Folie setzt; die Grenzen und Marker
    kommen aus diesem Modul und aus ``stilblatt.KONTRAST_MIN``."""
    if not (isinstance(KONTRAST_MIN, (int, float)) and math.isfinite(KONTRAST_MIN)):
        raise ValueError("KONTRAST_MIN ist keine endliche Zahl.")
    if any(y != 12 for _, y in MARKER.values()):
        raise ValueError("Jedes Quadrat der Marker hat seine Mitte bei y 12.")
    werte = {
        "__KONTRAST_MIN__": str(KONTRAST_MIN),
        # Namen sind feste ASCII-Woerter; als JS-Literal ohne json, damit das Skript nur von diesen Werten abhaengt
        "__MARKER__": "{" + ", ".join(f'"{name}": {x}' for name, (x, _) in MARKER.items()) + "}",
        "__BEFUNDE__": "[" + ", ".join(f'"{name}"' for name in BEFUNDE) + "]",
        "__MARKER_KLASSE__": MARKER_KLASSE,
        "__BREITE__": str(BILD_BREITE),
        "__HOEHE__": str(BILD_HOEHE),
    }
    text = _SKRIPT_QUELLE.strip("\n")
    for platzhalter, wert in werte.items():
        if text.count(platzhalter) != 1:
            raise ValueError(f"Platzhalter {platzhalter} steht nicht genau einmal im Pruefskript.")
        text = text.replace(platzhalter, wert)
    if "</" in text or "<!--" in text:
        raise ValueError("Das Pruefskript enthaelt eine Folge, die das <script> der Folie beenden wuerde.")
    return f"<script>\n{text}\n</script>"


# --- Sperre -----------------------------------------------------------------------------------


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def _ergebnis_lesen(ordner: Path) -> object:
    """``<ordner>/probe/ergebnis.json`` als JSON-Wert, gelesen wie in ``skill.py``: nur echte Eintraege im Ordner
    selbst (keine Verknuepfung, auch keine Junction), hoechstens ``ERGEBNIS_MAX_BYTES``, ``utf-8-sig``, JSON ohne
    ``NaN`` und ``Infinity``. ``None``, wenn es fehlt; jeder andere Fehler als Ausnahme."""
    echt = ordner.resolve()
    probe = ordner / PROBE_ORDNER
    datei = probe / ERGEBNIS_DATEI
    if probe.is_symlink() or not probe.is_dir() or probe.resolve() != echt / PROBE_ORDNER:
        return None
    if datei.is_symlink() or not datei.is_file() or datei.resolve() != echt / PROBE_ORDNER / ERGEBNIS_DATEI:
        return None
    with datei.open("rb") as strom:
        roh = strom.read(ERGEBNIS_MAX_BYTES + 1)
    if len(roh) > ERGEBNIS_MAX_BYTES:
        return None
    return json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante)


def _erster_fehler(fehler: object) -> str:
    """Der erste Fehlersatz eines Ergebnisses fuer die Sperre: Leerraum zusammengezogen, hoechstens ``GRUND_MAX``."""
    if isinstance(fehler, list) and fehler and isinstance(fehler[0], str) and fehler[0].strip():
        text = " ".join(fehler[0].split())
    else:
        text = "kein Fehler genannt."
    return text if len(text) <= GRUND_MAX else text[:GRUND_MAX - 1] + "…"


def bild_freigabe(skill: Skill) -> str | None:
    """Sperre: ``None`` heisst, die Bildpruefung erlaubt den Skill; sonst genau ein Satz, warum nicht. Wirft nie.

    ``None`` nur, wenn das Stilblatt leer ist (nur Leerraum), oder wenn ``<skill.ordner>/probe/ergebnis.json`` lesbar
    ist mit ``version == PRUEF_VERSION``, ``pruefsumme == skill.pruefsumme`` (nicht leer) und ``bestanden is True``.
    Sonst: ``Skill <name>: Bildprüfung fehlt.`` (auch: nicht lesbar, Verknuepfung, kein Objekt, andere Version,
    keine Pruefsumme), ``… ist veraltet (der Skill wurde seit der Probe geändert).`` oder ``… nicht bestanden:
    <erster Fehler>`` (alles, was nicht genau ``true`` ist)."""
    name = getattr(skill, "name", None)
    name = name if isinstance(name, str) else "?"
    fehlt = f"Skill {name}: Bildprüfung fehlt."
    try:
        stilblatt = skill.stilblatt
        if not isinstance(stilblatt, str):
            return fehlt
        if stilblatt.strip() == "":
            return None
        summe = skill.pruefsumme
        if not isinstance(summe, str) or not summe:
            return fehlt
        daten = _ergebnis_lesen(Path(skill.ordner))
    except Exception:   # noqa: BLE001 - die Sperre meldet, statt zu werfen; alles Unlesbare heisst: fehlt
        return fehlt
    if not isinstance(daten, dict):
        return fehlt
    version = daten.get("version")
    if type(version) is not int or version != PRUEF_VERSION:
        return fehlt
    gespeichert = daten.get("pruefsumme")
    if not isinstance(gespeichert, str) or not gespeichert:
        return fehlt
    if gespeichert != summe:
        return f"Skill {name}: Bildprüfung ist veraltet (der Skill wurde seit der Probe geändert)."
    if daten.get("bestanden") is True:
        return None
    return f"Skill {name}: Bildprüfung nicht bestanden: {_erster_fehler(daten.get('fehler'))}"

"""Browser-Brücke am PC: Bestätigungsfenster für die Person am PC (eigener Prozess, nur Standardbibliothek).

Liest eine JSON-Zeile (``zweck``, ``befehle``, ``ziele``, ``mit_dauer``, ``tab_unbekannt``, ``frist_s``, und nur
wenn die Brücke Chrome starten will ``chrome_start`` samt ``chrome_ruhe_min``), zeigt ein Fenster im Vordergrund
und schreibt genau ein Wort auf die Ausgabe: ``erlauben``, ``erlauben_15``, ``ablehnen`` oder ``keine_antwort``;
Exit 0. Bei jeder Ausnahme gibt es nichts aus und endet mit Exit 1.

Aufbau: ganz oben, nur wenn Chrome für den Aufruf gestartet wird, eine hervorgehobene Zeile mit festem Text der
Brücke; dann eine immer sichtbare Übersicht (Anzahl, Arten, alle Ziel-Rechner), darunter die Befehle in einem
schreibgeschützten, rollbaren Textfeld, ein nummerierter Eintrag je Befehl mit hängendem Einzug für Folgezeilen.
Die Knöpfe zum Erlauben werden erst frei, wenn die erste Sekunde vorbei ist und das Ende der Liste zu sehen war;
„Ablehnen“ ist nie gesperrt. Mehr als ``MAX_ZIELE`` Ziele: nur „Ablehnen“.

Zweck und Befehle kommen von außen: Sie werden nur als reiner Text gesetzt, nie als Format oder Markup gelesen.
``tkinter`` wird erst beim Bau des Fensters geladen, damit die reinen Funktionen ohne Oberfläche prüfbar bleiben.
"""
from __future__ import annotations

import json
import math
import sys
import time
from typing import Any, Callable

from pcb_befehle import KLASSEN

TITEL = "Rowboat möchte deinen Chrome benutzen"
SPERRE_MS = 1000
TK_WIEDERHOLUNGEN = 3
TK_PAUSE_S = 0.3
MAX_ZIELE = 8
MAX_ZIEL_ZEICHEN = 100
_MAX_EINGABE_BYTES = 1_000_000
# Das Fenster bleibt schmaler als der Bildschirm; Übersicht und Hinweis brechen innerhalb dieser Breite um.
_MAX_BREITE_PX = 760
_RAND_PX = 100
_MIN_BREITE_PX = 240
_FELD_BREITE = 80
_FELD_HOEHE_MAX = 16
_EINZUG_PX = 28
# Riskanteste Art zuerst.
_ARTEN = (("handeln", "Klicken und Tippen"), ("oeffnen", "Öffnen"), ("lesen", "Lesen"))


def anzeige(text: str) -> str:
    """Zeigt jeden Lauf aus Leerraum (``str.isspace``, auch geschützte und breite Leerzeichen) als ein Leerzeichen.

    Mehr ändert diese Funktion nicht: Jedes andere Zeichen wird unverändert übernommen. Die Anzeige eines Befehls
    unterscheidet sich vom echten Text also nur darin, dass Leerraum-Läufe zusammengefasst sind. Zeilenumbrüche
    kann sie nicht erzeugen; sichtbar leere Zeichen, die kein Leerraum sind, rücken beim Umbruch hängend ein.
    """
    aus: list[str] = []
    im_leerraum = False
    for zeichen in text:
        if zeichen.isspace():
            if not im_leerraum:
                aus.append(" ")
            im_leerraum = True
        else:
            aus.append(zeichen)
            im_leerraum = False
    return "".join(aus)


def fenster_text(anfrage: dict) -> str:
    """Text des Fensters: ``Zweck: …``, die Befehle nummeriert (eine Zeile je Befehl), dann ``Ziele: a, b``."""
    teile = ["Zweck: " + anzeige(anfrage["zweck"]),
             "\n".join(str(nummer) + ". " + anzeige(text) for nummer, text in enumerate(anfrage["befehle"], 1))]
    if anfrage["ziele"]:
        teile.append("Ziele: " + ", ".join(anfrage["ziele"]))
    return "\n\n".join(teile)


def _klassen(befehle: list[str]) -> set[str]:
    """Klassen der Befehle wie in ``pcb_befehle.einordnen``; alles andere ist ein ``ValueError``."""
    klassen: set[str] = set()
    for befehl in befehle:
        teile = befehl.split()
        klasse = KLASSEN.get(teile[0].lower()) if teile else None
        if klasse not in ("lesen", "oeffnen", "handeln"):
            raise ValueError("befehl")
        klassen.add(klasse)
    return klassen


def _zu_viele(anfrage: dict) -> bool:
    return len(anfrage["ziele"]) > MAX_ZIELE


def _zu_lang(anfrage: dict) -> bool:
    return any(len(ziel) > MAX_ZIEL_ZEICHEN for ziel in anfrage["ziele"])


def bestaetigbar(anfrage: dict) -> bool:
    """Falsch bei mehr als ``MAX_ZIELE`` Zielen oder einem Ziel über ``MAX_ZIEL_ZEICHEN``: dann nur „Ablehnen“."""
    return not _zu_viele(anfrage) and not _zu_lang(anfrage)


def zusammenfassung(anfrage: dict) -> str:
    """Übersicht über der Liste: Anzahl der Befehle, ihre Arten (riskanteste zuerst) und jedes Ziel in einer Zeile."""
    klassen = _klassen(anfrage["befehle"])
    ziele = anfrage["ziele"]
    zeilen = ["Befehle: " + str(len(anfrage["befehle"])),
              "Art: " + ", ".join(name for klasse, name in _ARTEN if klasse in klassen)]
    if anfrage["tab_unbekannt"]:
        zeilen.append("Seite im Arbeits-Tab: unbekannt")
    if not bestaetigbar(anfrage):
        zeilen.append("Ziele: " + str(len(ziele)))
        if _zu_viele(anfrage):
            zeilen.append("Zu viele Ziele für eine Bestätigung.")
        if _zu_lang(anfrage):
            zeilen.append("Ziel zu lang für eine Bestätigung.")
    elif ziele:
        zeilen += ["Ziele:", *("  " + ziel for ziel in ziele)]
    else:
        zeilen.append("Ziele: keine")
    return "\n".join(zeilen)


def dauer_hinweis(ziele: list[str]) -> str:
    """Was „15 Minuten erlauben“ abdeckt; eine Freigabe gilt immer für benannte Rechner."""
    if not ziele:
        raise ValueError("ziele")
    return "Gilt 15 Minuten für Lesen und Öffnen auf: " + ", ".join(ziele)


CHROME_MINUTEN_MIN, CHROME_MINUTEN_MAX = 1, 120


def _minuten_text(minuten: float) -> str:
    zahl = str(int(minuten)) if float(minuten).is_integer() else f"{minuten:g}".replace(".", ",")
    return f"{zahl} Minute" if zahl == "1" else f"{zahl} Minuten"


def chrome_hinweis(anfrage: dict) -> str | None:
    """Fester Text der Brücke, wenn sie für diesen Aufruf Chrome startet; sonst ``None``. Nie Text des Aufrufers."""
    if anfrage.get("chrome_start") is not True:
        return None
    satz = "Chrome läuft nicht. Mit \u201eErlauben\u201c startet die Brücke ihn für diesen Aufruf"
    minuten = anfrage.get("chrome_ruhe_min")
    if minuten is None:
        return satz + "."
    return f"{satz} und schließt ihn nach {_minuten_text(minuten)} Ruhe wieder."


def _chrome_lesen(anfrage: dict[str, Any]) -> None:
    """Prüft die Angaben zum Start von Chrome streng und setzt ``chrome_start`` (Vorgabe falsch)."""
    start = anfrage.get("chrome_start", False)
    if not isinstance(start, bool):
        raise ValueError("chrome_start")
    if start:
        if "chrome_ruhe_min" not in anfrage:
            raise ValueError("chrome_ruhe_min")
        minuten = anfrage["chrome_ruhe_min"]
        if minuten is not None and (isinstance(minuten, bool) or not isinstance(minuten, (int, float))
                                    or not math.isfinite(minuten)
                                    or not CHROME_MINUTEN_MIN <= minuten <= CHROME_MINUTEN_MAX):
            raise ValueError("chrome_ruhe_min")
    anfrage["chrome_start"] = start


def knoepfe_frei(sperre_vorbei: bool, ende_gesehen: bool) -> bool:
    """Die Knöpfe zum Erlauben werden erst frei, wenn die Sperrzeit vorbei ist UND das Listenende zu sehen war."""
    return sperre_vorbei and ende_gesehen


def _anfrage_lesen(roh: bytes) -> dict[str, Any]:
    """Prüft die Eingabezeile streng; jede Abweichung ist ein ``ValueError``."""
    anfrage = json.loads(roh.decode("utf-8"))
    if not isinstance(anfrage, dict):
        raise ValueError("anfrage")
    zweck, befehle, ziele = anfrage.get("zweck"), anfrage.get("befehle"), anfrage.get("ziele")
    mit_dauer, frist_s = anfrage.get("mit_dauer"), anfrage.get("frist_s")
    if (not isinstance(zweck, str)
            or not isinstance(befehle, list) or not befehle or not all(isinstance(b, str) for b in befehle)
            or not isinstance(ziele, list)
            or not all(isinstance(z, str) and z and not any(c.isspace() for c in z) for z in ziele)
            or not isinstance(mit_dauer, bool) or not isinstance(anfrage.get("tab_unbekannt"), bool)
            or isinstance(frist_s, bool) or not isinstance(frist_s, (int, float))
            or not math.isfinite(frist_s) or frist_s <= 0):
        raise ValueError("anfrage")
    _chrome_lesen(anfrage)
    zusammenfassung(anfrage)  # unbekannte Befehle scheitern hier, noch bevor ein Fenster entsteht
    return anfrage


def _feld_hoehe(text: str) -> int:
    zeilen = sum(max(1, math.ceil(len(zeile) / _FELD_BREITE)) for zeile in text.split("\n"))
    return max(3, min(_FELD_HOEHE_MAX, zeilen))


class Fenster:
    """Die Bausteine des Fensters auf einer gegebenen Wurzel; ``antwort`` ist gesetzt, sobald es entschieden ist."""

    def __init__(self, wurzel: Any, anfrage: dict[str, Any]) -> None:
        import tkinter as tk

        uebersicht = zusammenfassung(anfrage)
        frei = bestaetigbar(anfrage)
        # Eine Dauer-Freigabe gilt immer für benannte Rechner, nie für ``handeln`` und nie bei unbekanntem Tab-Ort.
        dauer = (frei and anfrage["mit_dauer"] and bool(anfrage["ziele"]) and not anfrage["tab_unbekannt"]
                 and "handeln" not in _klassen(anfrage["befehle"]))
        text = fenster_text(anfrage)

        self.wurzel = wurzel
        self.antwort: str | None = None
        self._sperre_vorbei = False
        self._ende_gesehen = False
        self._prueft = False

        wurzel.title(TITEL)
        wurzel.protocol("WM_DELETE_WINDOW", self.schliessen)
        breite = max(_MIN_BREITE_PX, min(_MAX_BREITE_PX, wurzel.winfo_screenwidth() - _RAND_PX))
        wurzel.maxsize(breite, max(_MIN_BREITE_PX, wurzel.winfo_screenheight() - _RAND_PX))
        umbruch = breite - 40

        oben = tk.Frame(wurzel, padx=12)
        oben.pack(fill="x", pady=(12, 8))
        # Startet die Brücke Chrome für diesen Aufruf, steht das zuerst und hervorgehoben da (fester Text).
        self.chrome_hinweis: Any = None
        hinweis_chrome = chrome_hinweis(anfrage)
        if hinweis_chrome is not None:
            from tkinter import font as tkfont

            fett = tkfont.nametofont("TkDefaultFont").copy()
            fett.configure(weight="bold")
            self._fett = fett                                  # Tk löscht die Schrift, sobald Python sie vergisst
            self.chrome_hinweis = tk.Label(oben, text=hinweis_chrome, justify="left", anchor="w",
                                           wraplength=umbruch, font=fett, fg="#8a4b00")
            self.chrome_hinweis.pack(fill="x", pady=(0, 8))
        self.uebersicht = tk.Label(oben, text=uebersicht, justify="left", anchor="w", wraplength=umbruch)
        self.uebersicht.pack(fill="x")

        rahmen = tk.Frame(wurzel, padx=12)
        rahmen.pack(fill="both", expand=True)
        self.feld = tk.Text(rahmen, wrap="word", width=_FELD_BREITE, height=_feld_hoehe(text), relief="flat",
                            takefocus=False)
        # Hängender Einzug: Folgezeilen eines umbrochenen Eintrags rücken ein und gehen nicht als neuer Eintrag durch.
        self.feld.tag_configure("eintrag", lmargin1=0, lmargin2=_EINZUG_PX)
        self.feld.insert("1.0", text, ("eintrag",))
        self.feld.configure(state="disabled")
        self._rolle = tk.Scrollbar(rahmen, command=self.feld.yview)
        self.feld.configure(yscrollcommand=self._gerollt)
        self.feld.bind("<Configure>", lambda _e: self.ende_pruefen(), add="+")
        self._rolle.pack(side="right", fill="y")
        self.feld.pack(side="left", fill="both", expand=True)

        leiste = tk.Frame(wurzel, padx=12)
        leiste.pack(fill="x", pady=(12, 4))
        self.erlauben: Any = None
        self.erlauben_15: Any = None
        self.hinweis: Any = None
        if frei:
            self.erlauben = tk.Button(leiste, text="Erlauben", state="disabled",
                                      command=lambda: self._fertig("erlauben"))
            self.erlauben.pack(side="left", padx=(0, 8))
            if dauer:
                self.erlauben_15 = tk.Button(leiste, text="15 Minuten erlauben", state="disabled",
                                             command=lambda: self._fertig("erlauben_15"))
                self.erlauben_15.pack(side="left", padx=(0, 8))
        self.ablehnen = tk.Button(leiste, text="Ablehnen", default="active", command=lambda: self._fertig("ablehnen"))
        self.ablehnen.pack(side="left")
        if dauer:
            self.hinweis = tk.Label(wurzel, text=dauer_hinweis(anfrage["ziele"]), justify="left", anchor="w",
                                    wraplength=umbruch, padx=12)
            self.hinweis.pack(fill="x", pady=(0, 12))
        else:
            tk.Frame(wurzel, height=8).pack()

        # Die Eingabetaste löst immer „Ablehnen“ aus.
        wurzel.bind("<Return>", self.eingabetaste)
        wurzel.bind("<KP_Enter>", self.eingabetaste)
        self.ablehnen.focus_set()

    def eingabetaste(self, _ereignis: object = None) -> None:
        self.ablehnen.invoke()

    def sperre_vorbei(self) -> None:
        self._sperre_vorbei = True
        self._knoepfe_aktualisieren()

    def ende_erreicht(self) -> None:
        self._ende_gesehen = True
        self._knoepfe_aktualisieren()

    def ende_pruefen(self) -> None:
        """Prüft, ob das Ende der Liste zu sehen ist (nach Rollen und Größenänderung)."""
        if self._prueft or self.antwort is not None:
            return
        self._prueft = True
        try:
            # Zeilenhöhen erst genau berechnen lassen; sonst schätzt Tk und meldet das Ende womöglich zu früh.
            self.feld.count("1.0", "end", "update", "ypixels")
            if self.feld.yview()[1] >= 1.0:
                self.ende_erreicht()
        finally:
            self._prueft = False

    def schliessen(self) -> None:
        self._fertig("ablehnen")

    def frist_abgelaufen(self) -> None:
        self._fertig("keine_antwort")

    def _gerollt(self, erstes: str, letztes: str) -> None:
        self._rolle.set(erstes, letztes)
        self.ende_pruefen()

    def _knoepfe_aktualisieren(self) -> None:
        if self.antwort is not None or not knoepfe_frei(self._sperre_vorbei, self._ende_gesehen):
            return
        for knopf in (self.erlauben, self.erlauben_15):
            if knopf is not None:
                knopf.configure(state="normal")

    def _fertig(self, antwort: str) -> None:
        if self.antwort is not None:
            return
        self.antwort = antwort
        self.wurzel.destroy()


def fenster_bauen(wurzel: Any, anfrage: dict[str, Any]) -> Fenster:
    """Baut das Fenster auf ``wurzel``, ohne es zu zeigen oder die Ereignisschleife zu starten."""
    return Fenster(wurzel, anfrage)


def _wurzel_anlegen(tk_klasse: Callable[[], Any], fehler: type[BaseException], *,
                    schlafen: Callable[[float], None], uhr: Callable[[], float]) -> tuple[Any, float]:
    """Legt die Tk-Wurzel an; scheitert das mit ``fehler``, bis zu ``TK_WIEDERHOLUNGEN``-mal nach ``TK_PAUSE_S``.

    Tk scheitert unter Windows selten beim Laden seiner Skripte („invalid command name tcl_findLibrary“). Wiederholt
    wird nur das Anlegen, nie etwas, nachdem ein Fenster gezeigt wurde. Gibt (Wurzel, verbrauchte Sekunden) zurück.
    """
    start = uhr()
    for versuch in range(TK_WIEDERHOLUNGEN + 1):
        try:
            return tk_klasse(), uhr() - start
        except fehler:
            if versuch == TK_WIEDERHOLUNGEN:
                raise
            schlafen(TK_PAUSE_S)
    raise AssertionError("unerreichbar")  # pragma: no cover


def _fragen(anfrage: dict[str, Any], *, tk_klasse: Callable[[], Any] | None = None,
            schlafen: Callable[[float], None] = time.sleep, uhr: Callable[[], float] = time.monotonic) -> str:
    """Zeigt das Fenster und wartet auf die Antwort; Schließen heißt ``ablehnen``, Fristende ``keine_antwort``.

    Die Zeit, die das Anlegen der Wurzel gebraucht hat, geht von ``frist_s`` ab: so lebt das Fenster nie länger, als
    der Elternprozess wartet (``frist_s`` + Nachlauf). Ist die Frist dabei schon verbraucht, entsteht kein Fenster.
    """
    import tkinter as tk

    wurzel, verbraucht = _wurzel_anlegen(tk_klasse or tk.Tk, tk.TclError, schlafen=schlafen, uhr=uhr)
    frist_ms = int((anfrage["frist_s"] - verbraucht) * 1000)
    if frist_ms <= 0:
        wurzel.destroy()
        raise RuntimeError("frist")
    try:
        fenster = fenster_bauen(wurzel, anfrage)
    except BaseException:
        wurzel.destroy()
        raise
    wurzel.attributes("-topmost", True)
    wurzel.after(SPERRE_MS, fenster.sperre_vorbei)
    wurzel.after(frist_ms, fenster.frist_abgelaufen)
    wurzel.lift()
    wurzel.focus_force()
    fenster.ablehnen.focus_set()
    wurzel.mainloop()
    if fenster.antwort is None:
        raise RuntimeError("fenster")
    return fenster.antwort


def main() -> int:
    try:
        anfrage = _anfrage_lesen(sys.stdin.buffer.readline(_MAX_EINGABE_BYTES))
        antwort = _fragen(anfrage)
        sys.stdout.write(antwort + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 - jede Störung: nichts ausgeben, der Aufrufer wertet es als keine Antwort
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

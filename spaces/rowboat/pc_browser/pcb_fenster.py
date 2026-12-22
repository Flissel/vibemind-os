"""Browser-Brücke am PC: Bestätigungsfenster für die Person am PC (eigener Prozess, nur Standardbibliothek).

Liest eine JSON-Zeile (``zweck``, ``befehle``, ``ziele``, ``mit_dauer``, ``frist_s``) von der Eingabe, zeigt ein
Fenster im Vordergrund und schreibt genau ein Wort auf die Ausgabe: ``erlauben``, ``erlauben_15``, ``ablehnen``
oder ``keine_antwort``; Exit 0. Bei jeder Ausnahme gibt es nichts aus und endet mit Exit 1.

Zweck und Befehle kommen von außen: Sie werden nur als reiner Text in ein schreibgeschütztes Textfeld gesetzt,
nie als Format oder Markup gelesen. Lange Werte bricht das Feld um, es lässt sich rollen. ``tkinter`` wird erst in
``main()`` geladen, damit ``fenster_text`` ohne Oberfläche prüfbar bleibt.
"""
from __future__ import annotations

import json
import math
import sys
from typing import Any

TITEL = "Rowboat möchte deinen Chrome benutzen"
SPERRE_MS = 1000
_MAX_EINGABE_BYTES = 1_000_000
_FELD_BREITE = 80
_FELD_HOEHE_MAX = 16


def fenster_text(anfrage: dict) -> str:
    """Text des Fensters: ``Zweck: …``, die Befehle nummeriert, dann ``Ziele: a, b`` (entfällt ohne Ziele)."""
    teile = ["Zweck: " + anfrage["zweck"],
             "\n".join(str(nummer) + ". " + text for nummer, text in enumerate(anfrage["befehle"], 1))]
    if anfrage["ziele"]:
        teile.append("Ziele: " + ", ".join(anfrage["ziele"]))
    return "\n\n".join(teile)


def _anfrage_lesen(roh: bytes) -> dict[str, Any]:
    """Prüft die Eingabezeile streng; jede Abweichung ist ein ``ValueError``."""
    anfrage = json.loads(roh.decode("utf-8"))
    if not isinstance(anfrage, dict):
        raise ValueError("anfrage")
    zweck, befehle, ziele = anfrage.get("zweck"), anfrage.get("befehle"), anfrage.get("ziele")
    mit_dauer, frist_s = anfrage.get("mit_dauer"), anfrage.get("frist_s")
    if (not isinstance(zweck, str)
            or not isinstance(befehle, list) or not befehle or not all(isinstance(b, str) for b in befehle)
            or not isinstance(ziele, list) or not all(isinstance(z, str) for z in ziele)
            or not isinstance(mit_dauer, bool)
            or isinstance(frist_s, bool) or not isinstance(frist_s, (int, float))
            or not math.isfinite(frist_s) or frist_s <= 0):
        raise ValueError("anfrage")
    return anfrage


def _feld_hoehe(text: str) -> int:
    zeilen = sum(max(1, math.ceil(len(zeile) / _FELD_BREITE)) for zeile in text.split("\n"))
    return max(3, min(_FELD_HOEHE_MAX, zeilen))


def _fragen(anfrage: dict[str, Any]) -> str:
    """Zeigt das Fenster und wartet auf die Antwort; Schließen heißt ``ablehnen``, Fristende ``keine_antwort``."""
    import tkinter as tk

    ergebnis: list[str] = []
    wurzel = tk.Tk()

    def fertig(antwort: str) -> None:
        if ergebnis:
            return
        ergebnis.append(antwort)
        wurzel.destroy()

    wurzel.title(TITEL)
    wurzel.attributes("-topmost", True)
    wurzel.protocol("WM_DELETE_WINDOW", lambda: fertig("ablehnen"))

    text = fenster_text(anfrage)
    rahmen = tk.Frame(wurzel, padx=12, pady=12)
    rahmen.pack(fill="both", expand=True)
    feld = tk.Text(rahmen, wrap="word", width=_FELD_BREITE, height=_feld_hoehe(text), relief="flat",
                   takefocus=False)
    rolle = tk.Scrollbar(rahmen, command=feld.yview)
    feld.configure(yscrollcommand=rolle.set)
    feld.insert("1.0", text)
    feld.configure(state="disabled")
    rolle.pack(side="right", fill="y")
    feld.pack(side="left", fill="both", expand=True)

    leiste = tk.Frame(wurzel, padx=12)
    leiste.pack(fill="x", pady=(0, 12))
    knoepfe = [tk.Button(leiste, text="Erlauben", command=lambda: fertig("erlauben"))]
    if anfrage["mit_dauer"]:
        knoepfe.append(tk.Button(leiste, text="15 Minuten erlauben", command=lambda: fertig("erlauben_15")))
    ablehnen = tk.Button(leiste, text="Ablehnen", default="active", command=lambda: fertig("ablehnen"))
    knoepfe.append(ablehnen)
    for knopf in knoepfe:
        knopf.configure(state="disabled")
        knopf.pack(side="left", padx=(0, 8))

    def freischalten() -> None:
        for knopf in knoepfe:
            knopf.configure(state="normal")
        ablehnen.focus_set()

    # Die Eingabetaste löst immer „Ablehnen“ aus; in der ersten Sekunde tut sie nichts (Knopf gesperrt).
    wurzel.bind("<Return>", lambda _e: ablehnen.invoke())
    wurzel.bind("<KP_Enter>", lambda _e: ablehnen.invoke())
    wurzel.after(SPERRE_MS, freischalten)
    wurzel.after(max(1, int(anfrage["frist_s"] * 1000)), lambda: fertig("keine_antwort"))
    wurzel.lift()
    wurzel.focus_force()
    ablehnen.focus_set()
    wurzel.mainloop()
    if not ergebnis:
        raise RuntimeError("fenster")
    return ergebnis[0]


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

"""Erzeugt die Sperrliste der Aufnahme aus den Namen von Notizen und Ordnern (Personen, Firmen).

Die Liste liegt nie im Repo und wird nie ausgegeben: dieses Skript schreibt sie in eine Datei, die nur
ihr Besitzer lesen kann, und meldet allein Zahlen. Der Betreiber sieht die Datei selbst durch, bevor
die Aufnahme startet.

Die Art eines Ordners (unter ``knowledge/``) wird angegeben, nicht geraten:
- ``--personen``: der Name JEDER Notiz ``*.md`` und JEDES Unterordners, in jeder Tiefe. Ob ein Mensch
  als Notiz oder als Ordner abgelegt ist, spielt so keine Rolle. Das sperrt eher zu viel (auch
  ``Verlauf`` aus ``People/Erika Muster/Verlauf.md``); der Betreiber nimmt es mit Ausnahmen heraus.
- ``--firmen``: nur die erste Ebene, Ordner und Notizen (``companys/Beispiel GmbH``). Was tiefer
  liegt, sind Themen und keine Namen.
Nie gesammelt: ``README``, ``index``, Namen mit ``_`` oder ``.`` am Anfang (samt allem darunter),
andere Dateiarten.

Mit ``--teile-ab N`` kommt jeder Namensteil ab N Buchstaben einzeln dazu (``Muster`` zu ``Erika
Muster``). Eine Ausnahmen-Datei (ein Eintrag je Zeile) nimmt Eintraege wieder heraus, etwa
Projektnamen, die wie Vornamen aussehen. Was der Betreiber in der fertigen Liste unter der Zeile
``HAND_MARKE`` ergaenzt, bleibt beim naechsten Erzeugen stehen.

Im Zweifel wird nichts ueberschrieben: Ist die vorhandene Datei nicht lesbar oder fehlt ihr die
Marke (dann stammt sie nicht von diesem Skript), endet der Lauf mit einem Fehler. Die Fassung davor
bleibt als ``<datei>.vorher`` liegen. ``entfallen`` zaehlt Eintraege, die bisher gesperrt waren und
es nach diesem Lauf nicht mehr sind.

Ein Lauf, der weniger sperren wuerde, schreibt nicht: Liefert ein genannter Ordner keinen Namen
(leer, falsch eingehaengt) oder bleibt gar kein Eintrag uebrig, endet er mit Code 1 und laesst die
vorhandene Liste stehen. Dasselbe gilt, wenn mehr als die Haelfte der bisher erzeugten Eintraege
(ab ``SCHRUMPF_AB``) entfiele; das erlaubt nur ``--weniger-erlaubt``.

Aufruf: ``python -m wissen_suche.namensliste --wissen /wissen --personen People --firmen companys
--nach DATEI [--ausnahmen DATEI] [--teile-ab 5]``
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Iterable

from .pruefung import _teile

HAND_MARKE = "# --- von Hand (bleibt beim Erzeugen stehen) ---"
_NIE = {"readme", "index"}
SCHRUMPF_AB = 10


def _zaehlt(name: str) -> bool:
    return bool(name) and name[0] not in "._" and name.lower() not in _NIE


def _namen(basis: Path, tief: bool) -> set[str]:
    namen: set[str] = set()
    for eintrag in sorted(basis.iterdir()):
        if eintrag.is_symlink():
            continue                                    # nie aus dem Ordner hinaus
        if eintrag.is_file() and eintrag.suffix.lower() == ".md" and _zaehlt(eintrag.stem):
            namen.add(eintrag.stem)
        elif eintrag.is_dir() and _zaehlt(eintrag.name):
            namen.add(eintrag.name)
            if tief:
                namen |= _namen(eintrag, True)
    return namen


def je_ordner(wurzel: Path, personen: Iterable[str] = (), firmen: Iterable[str] = ()) -> dict[str, set[str]]:
    wurzel = Path(wurzel).resolve()
    erg: dict[str, set[str]] = {}
    for gruppe, tief in ((personen, True), (firmen, False)):
        for roh in gruppe:
            name = roh.strip().strip("/")
            if not name:
                continue
            basis = (wurzel / name).resolve()
            if wurzel not in basis.parents:
                raise ValueError(f"Ordner {name!r} liegt nicht im Wissensordner")
            if not basis.is_dir():
                raise FileNotFoundError(f"Ordner {name!r} fehlt im Wissensordner (Schreibweise?)")
            erg[name] = erg.get(name, set()) | _namen(basis, tief)
    return erg


def _mit_teilen(namen: set[str], teile_ab: int) -> set[str]:
    if teile_ab <= 0:
        return set(namen)
    teile = {t for n in namen for t in re.findall(r"[^\W\d_]+", n) if len(t) >= teile_ab}
    return namen | teile


def namen_sammeln(wurzel: Path, personen: Iterable[str] = (), firmen: Iterable[str] = (),
                  teile_ab: int = 0) -> set[str]:
    gesammelt: set[str] = set()
    for namen in je_ordner(wurzel, personen, firmen).values():
        gesammelt |= namen
    return _mit_teilen(gesammelt, teile_ab)


def _gefaltet(eintrag: str) -> str:
    return " ".join(_teile(eintrag.split("#", 1)[0]))


def _bisher(datei: Path) -> tuple[set[str], list[str], str | None]:
    """Erzeugte Eintraege (gefaltet), Zeilen von Hand und der alte Text. Fehlt die Datei: leer.

    Unlesbar (``OSError``, ``UnicodeError``) oder ohne Marke ist ein Fehler: sonst gingen die Eintraege
    von Hand beim Ueberschreiben still verloren.
    """
    try:
        text = datei.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return set(), [], None
    zeilen = text.splitlines()
    if HAND_MARKE not in zeilen:
        if not text.strip():
            return set(), [], text
        raise ValueError(f"{datei.name} hat die Marke 'von Hand' nicht: die Datei stammt nicht von diesem Skript "
                         "und wird nicht ueberschrieben")
    ort = zeilen.index(HAND_MARKE)
    return {_gefaltet(z) for z in zeilen[:ort]} - {""}, [z for z in zeilen[ort + 1:] if z.strip()], text


def _schreibe_0600(datei: Path, text: str) -> None:
    neu = datei.with_name(datei.name + ".neu")
    with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(neu, 0o600)
    os.replace(neu, datei)


def schreiben(datei: Path, namen: set[str], ausnahmen: set[str], weniger_erlaubt: bool = False) -> dict[str, int]:
    """Schreibt die Liste (Modus 0600). Liefert nur Zahlen.

    ``ValueError``, ohne etwas zu schreiben, wenn mehr als die Haelfte der bisher erzeugten Eintraege
    entfiele und ``weniger_erlaubt`` nicht gesetzt ist.
    """
    datei = Path(datei)
    raus = {_gefaltet(a) for a in ausnahmen} - {""}
    bleiben = sorted({n.strip() for n in namen if _gefaltet(n) and _gefaltet(n) not in raus}, key=str.casefold)
    datei.parent.mkdir(parents=True, exist_ok=True)
    erzeugt_bisher, hand, alt = _bisher(datei)
    text = "\n".join(["# Sperrliste der Aufnahme. Erzeugt aus Ordner- und Dateinamen; nie ins Repo, nie in einen Chat.",
                      *bleiben, HAND_MARKE, *hand]) + "\n"
    gesperrt = {_gefaltet(n) for n in bleiben} | {_gefaltet(z) for z in hand}
    entfallen = len(erzeugt_bisher - gesperrt)
    if not weniger_erlaubt and len(erzeugt_bisher) >= SCHRUMPF_AB and entfallen * 2 > len(erzeugt_bisher):
        raise ValueError(f"{entfallen} von {len(erzeugt_bisher)} bisher gesperrten Eintraegen entfielen, mehr als die Haelfte: "
                         "nichts geschrieben (bewusst nur mit --weniger-erlaubt)")
    if alt is not None and alt.strip():
        _schreibe_0600(datei.with_name(datei.name + ".vorher"), alt)
    _schreibe_0600(datei, text)
    return {"eintraege": len(bleiben), "ausnahmen": len({n for n in namen if _gefaltet(n) in raus}),
            "von_hand": len(hand), "entfallen": entfallen}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sperrliste aus Ordner- und Dateinamen erzeugen (meldet nur Zahlen).")
    p.add_argument("--wissen", default=os.environ.get("WISSEN_ORDNER", "/wissen"))
    p.add_argument("--personen", default="", help="kommagetrennt: Ordner mit Personen (jede Notiz, jeder Unterordner)")
    p.add_argument("--firmen", default="", help="kommagetrennt: Ordner mit Firmen (nur die erste Ebene)")
    p.add_argument("--nach", required=True, help="Zieldatei der Sperrliste")
    p.add_argument("--ausnahmen", default="", help="Datei mit Eintraegen, die NICHT gesperrt werden")
    p.add_argument("--teile-ab", type=int, default=0, help="Namensteile ab so vielen Buchstaben einzeln sperren")
    p.add_argument("--weniger-erlaubt", action="store_true",
                   help="auch schreiben, wenn mehr als die Haelfte der bisherigen Eintraege entfaellt")
    a = p.parse_args(argv)
    personen = [o for o in a.personen.split(",") if o.strip()]
    firmen = [o for o in a.firmen.split(",") if o.strip()]
    if not personen and not firmen:
        p.error("mindestens ein Ordner: --personen und/oder --firmen")
    gruppen = je_ordner(Path(a.wissen), personen, firmen)
    namen = _mit_teilen(set().union(*gruppen.values()), a.teile_ab)
    ausnahmen: set[str] = set()
    if a.ausnahmen:
        ausnahmen = {z for z in Path(a.ausnahmen).read_text(encoding="utf-8-sig").splitlines() if _gefaltet(z)}
    zaehler = {k: len(v) for k, v in gruppen.items()}
    raus = {_gefaltet(x) for x in ausnahmen}
    bleiben = {n for n in namen if _gefaltet(n) and _gefaltet(n) not in raus}
    # Im Zweifel bleibt die vorhandene Liste: ein leerer Ordner heisst eher "falsch eingehaengt" als "niemand mehr da".
    grund = ("ordner_ohne_namen" if not all(zaehler.values()) else "keine_eintraege" if not bleiben else "")
    if not grund:
        try:
            zahlen = schreiben(Path(a.nach), namen, ausnahmen, weniger_erlaubt=a.weniger_erlaubt)
        except ValueError as fehler:
            if "Haelfte" not in str(fehler):
                raise
            grund = "liste_schrumpft"
    if grund:
        print(json.dumps({"geschrieben": False, "grund": grund, "eintraege": len(bleiben), "je_ordner": zaehler},
                         ensure_ascii=False))
        return 1
    print(json.dumps({"geschrieben": True, **zahlen, "je_ordner": zaehler}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

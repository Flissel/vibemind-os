"""Erzeugt die Sperrliste der Aufnahme aus den Namen von Notizen und Ordnern (Personen, Firmen).

Die Liste liegt nie im Repo und wird nie ausgegeben: dieses Skript schreibt sie in eine Datei, die nur
ihr Besitzer lesen kann, und meldet allein Zahlen. Der Betreiber sieht die Datei selbst durch, bevor
die Aufnahme startet.

Gesammelt wird je Ordner (unter ``knowledge/``):
- der Name jeder Notiz ``*.md`` direkt im Ordner und in Unterordnern ohne eigene Unterordner
  (``People/Erika Muster.md``, ``People/Team/…``),
- der Name jedes Ordners der ersten Ebene (``companys/Beispiel GmbH``); was tiefer in einem solchen
  Ordner liegt, sind Themen und keine Namen.
Nicht gesammelt: ``README``, ``index``, Namen mit ``_`` oder ``.`` am Anfang, andere Dateiarten.

Mit ``--teile-ab N`` kommt jeder Namensteil ab N Buchstaben einzeln dazu (``Muster`` zu ``Erika
Muster``): das sperrt mehr, auch zu Unrecht. Eine Ausnahmen-Datei (ein Eintrag je Zeile) nimmt
Eintraege wieder heraus, etwa Projektnamen, die wie Vornamen aussehen. Was der Betreiber in der
fertigen Liste unter der Zeile ``HAND_MARKE`` ergaenzt, bleibt beim naechsten Erzeugen stehen.

Aufruf: ``python -m wissen_suche.namensliste --wissen /wissen --ordner People,companys --nach DATEI
[--ausnahmen DATEI] [--teile-ab 5]``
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


def _zaehlt(name: str) -> bool:
    return bool(name) and name[0] not in "._" and name.lower() not in _NIE


def _ordner_namen(basis: Path) -> set[str]:
    namen: set[str] = set()
    for eintrag in sorted(basis.iterdir()):
        if eintrag.is_file() and eintrag.suffix.lower() == ".md" and _zaehlt(eintrag.stem):
            namen.add(eintrag.stem)
        elif eintrag.is_dir() and _zaehlt(eintrag.name):
            namen.add(eintrag.name)
            if not any(k.is_dir() for k in eintrag.iterdir()):          # Gruppe von Notizen, kein Firmenordner
                namen.update(k.stem for k in eintrag.iterdir()
                             if k.is_file() and k.suffix.lower() == ".md" and _zaehlt(k.stem))
    return namen


def je_ordner(wurzel: Path, ordner: Iterable[str]) -> dict[str, set[str]]:
    wurzel = Path(wurzel).resolve()
    erg: dict[str, set[str]] = {}
    for roh in ordner:
        name = roh.strip().strip("/")
        if not name:
            continue
        basis = (wurzel / name).resolve()
        if wurzel not in basis.parents:
            raise ValueError(f"Ordner {name!r} liegt nicht im Wissensordner")
        if not basis.is_dir():
            raise FileNotFoundError(f"Ordner {name!r} fehlt im Wissensordner (Schreibweise?)")
        erg[name] = _ordner_namen(basis)
    return erg


def _mit_teilen(namen: set[str], teile_ab: int) -> set[str]:
    if teile_ab <= 0:
        return set(namen)
    teile = {t for n in namen for t in re.findall(r"[^\W\d_]+", n) if len(t) >= teile_ab}
    return namen | teile


def namen_sammeln(wurzel: Path, ordner: Iterable[str], teile_ab: int = 0) -> set[str]:
    gesammelt: set[str] = set()
    for namen in je_ordner(wurzel, ordner).values():
        gesammelt |= namen
    return _mit_teilen(gesammelt, teile_ab)


def _gefaltet(eintrag: str) -> str:
    return " ".join(_teile(eintrag.split("#", 1)[0]))


def _von_hand(datei: Path) -> list[str]:
    try:
        zeilen = datei.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return []
    if HAND_MARKE not in zeilen:
        return []
    return [z for z in zeilen[zeilen.index(HAND_MARKE) + 1:] if z.strip()]


def schreiben(datei: Path, namen: set[str], ausnahmen: set[str]) -> dict[str, int]:
    """Schreibt die Liste (Modus 0600). Liefert nur Zahlen."""
    datei = Path(datei)
    raus = {_gefaltet(a) for a in ausnahmen} - {""}
    bleiben = sorted({n.strip() for n in namen if _gefaltet(n) and _gefaltet(n) not in raus}, key=str.casefold)
    hand = _von_hand(datei)
    text = "\n".join(["# Sperrliste der Aufnahme. Erzeugt aus Ordner- und Dateinamen; nie ins Repo, nie in einen Chat.",
                      *bleiben, HAND_MARKE, *hand]) + "\n"
    datei.parent.mkdir(parents=True, exist_ok=True)
    neu = datei.with_name(datei.name + ".neu")
    with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(neu, 0o600)
    os.replace(neu, datei)
    return {"eintraege": len(bleiben), "ausnahmen": len({n for n in namen if _gefaltet(n) in raus}),
            "von_hand": len(hand)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sperrliste aus Ordner- und Dateinamen erzeugen (meldet nur Zahlen).")
    p.add_argument("--wissen", default=os.environ.get("WISSEN_ORDNER", "/wissen"))
    p.add_argument("--ordner", required=True, help="kommagetrennt, z. B. People,companys")
    p.add_argument("--nach", required=True, help="Zieldatei der Sperrliste")
    p.add_argument("--ausnahmen", default="", help="Datei mit Eintraegen, die NICHT gesperrt werden")
    p.add_argument("--teile-ab", type=int, default=0, help="Namensteile ab so vielen Buchstaben einzeln sperren")
    a = p.parse_args(argv)
    gruppen = je_ordner(Path(a.wissen), a.ordner.split(","))
    namen = _mit_teilen(set().union(*gruppen.values()) if gruppen else set(), a.teile_ab)
    ausnahmen: set[str] = set()
    if a.ausnahmen:
        ausnahmen = {z for z in Path(a.ausnahmen).read_text(encoding="utf-8-sig").splitlines() if _gefaltet(z)}
    if not {n for n in namen if _gefaltet(n) not in {_gefaltet(x) for x in ausnahmen}} and not _von_hand(Path(a.nach)):
        print(json.dumps({"eintraege": 0, "je_ordner": {k: len(v) for k, v in gruppen.items()}}, ensure_ascii=False))
        return 1
    zahlen = schreiben(Path(a.nach), namen, ausnahmen)
    print(json.dumps({**zahlen, "je_ordner": {k: len(v) for k, v in gruppen.items()}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

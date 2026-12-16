"""Die README der Regie-Pakete ist die Schnittstelle fuer die Anbindung; dieser Test haelt sie ehrlich.

Jede Funktion, die die README als `` `spaces.video.regie.<paket>.<modul>.<name>(…)` `` nennt, gibt es, und ihre
Parameter stehen dort in derselben Reihenfolge, Art (vor oder nach ``*``) und mit oder ohne Vorgabe wie im Code.
Annotationen und die Werte der Vorgaben vergleicht der Test nicht (``...`` steht in der README fuer einen
Vorgabewert, der im Code steht). Kein Render, kein Kindprozess, nichts wird geschrieben.
"""
from __future__ import annotations

import ast
import importlib
import inspect
import re
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "regie" / "README.md"
ZEILEN_MAX = 200
_NENNUNG = re.compile(r"`(spaces\.video\.regie\.[\w.]+)\.(\w+)\(")
_MIT_PARAMETERN = re.compile(r"`(spaces\.video\.regie\.[\w.]+)\.(\w+)\(([^`]*)`")
_ARTEN = {
    inspect.Parameter.POSITIONAL_ONLY: "nur-position",
    inspect.Parameter.POSITIONAL_OR_KEYWORD: "position-oder-name",
    inspect.Parameter.VAR_POSITIONAL: "*args",
    inspect.Parameter.KEYWORD_ONLY: "nur-name",
    inspect.Parameter.VAR_KEYWORD: "**kwargs",
}


def _text() -> str:
    return README.read_text(encoding="utf-8")


def _aus_code(objekt: object) -> list[tuple[str, str, bool]]:
    """(Name, Art, hat Vorgabe) je Parameter, wie der Code ihn hat."""
    return [(p.name, _ARTEN[p.kind], p.default is not inspect.Parameter.empty)
            for p in inspect.signature(objekt).parameters.values()]


def _aus_readme(rest: str) -> list[tuple[str, str, bool]]:
    """(Name, Art, hat Vorgabe) je Parameter aus dem Text nach ``name(`` bis zum schliessenden Backtick."""
    links = rest.rsplit("->", 1)[0].rstrip() if "->" in rest else rest.rstrip()
    assert links.endswith(")"), f"Die Parameterliste endet nicht mit ')': {rest!r}"
    baum = ast.parse(f"def f({links[:-1]}):\n    pass\n")
    args = baum.body[0].args
    position = [*args.posonlyargs, *args.args]
    mit_vorgabe = set(range(len(position) - len(args.defaults), len(position)))
    ergebnis = [(a.arg, "nur-position" if i < len(args.posonlyargs) else "position-oder-name", i in mit_vorgabe)
                for i, a in enumerate(position)]
    if args.vararg is not None:
        ergebnis.append((args.vararg.arg, "*args", False))
    ergebnis += [(a.arg, "nur-name", d is not None) for a, d in zip(args.kwonlyargs, args.kw_defaults)]
    if args.kwarg is not None:
        ergebnis.append((args.kwarg.arg, "**kwargs", False))
    return ergebnis


def test_readme_nennt_nur_vorhandene_funktionen():
    nennungen = _NENNUNG.findall(_text())
    assert len(nennungen) >= 20
    fehlend = [f"{modul}.{name}" for modul, name in nennungen
               if not hasattr(importlib.import_module(modul), name)]
    assert fehlend == []


def test_readme_signaturen_gleichen_dem_code():
    text = _text()
    gefunden = _MIT_PARAMETERN.findall(text)
    assert len(gefunden) == len(_NENNUNG.findall(text))      # jede Nennung traegt ihre ganze Parameterliste
    abweichend = []
    for modul, name, rest in gefunden:
        code = _aus_code(getattr(importlib.import_module(modul), name))
        readme = _aus_readme(rest)
        if code != readme:
            abweichend.append(f"{modul}.{name}: README {readme}, Code {code}")
    assert abweichend == []


def test_readme_nennt_die_schnittstelle():
    text = _text()
    for wort in ("VIDEO_SKILL_ABLAGE", "zuordnung.json", "stil.schema.json", "bauplan_fuer", "szene_html", "zuordnen",
                 "aussehen_waehlen", "freigegebene_skills", "skill_laden", "foliensatz", "bild_freigabe",
                 "probe_folien", "freigaben.json", "freigabe_befehl", "freigabe_stand"):
        assert wort in text, wort


def test_readme_hat_hoechstens_200_zeilen():
    assert len(_text().splitlines()) <= ZEILEN_MAX

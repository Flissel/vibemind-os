"""Die README der Regie-Pakete ist die Schnittstelle fuer die Anbindung; dieser Test haelt sie ehrlich.

Geprueft wird jede Nennung in einfachen Backticks (Codebloecke mit drei Backticks nicht), die wie ein Name aus Python
aussieht und einen Punkt traegt oder eine Klammer oeffnet:

- ``spaces.video.regie.<paket>.<modul>.<name>`` (voller Pfad, wird importiert),
- ``<modul>.<name>`` mit einem Modul aus ``_MODULE`` (Kurzform),
- ``<Klasse>.<feld>`` mit einer Klasse aus diesen Modulen (Attribut, Eigenschaft oder Feld einer dataclass),
- ``<name>(`` ohne Punkt: der Name muss in genau einem Modul aus ``_MODULE`` stehen (CSS-Funktionen wie ``var``
  ausgenommen).

Vor dem Lesen wird Leerraum um Punkte und vor ``(`` entfernt, damit ein Zeilenumbruch im Pfad nicht an der Pruefung
vorbeifuehrt. Nennungen mit Dateiendung (``stil.json``, ``freigabe.py``) oder mit ``/`` sind Dateien und zaehlen nicht.

Steht eine Klammer da, muss die ganze Parameterliste dastehen. Verglichen wird mit ``inspect.signature``: Name,
Reihenfolge, Art (vor oder nach ``*``, ``*args``, ``**kwargs``), ob es eine Vorgabe gibt und, wenn die README eine
nennt, ihr Wert (``ast.literal_eval`` fuer Literale, ein Name wird im Modul der Funktion oder ueber ``_MODULE``
aufgeloest; ``...`` heisst nur "hat eine Vorgabe"). Steht ``-> …`` da, muss es als Text der Annotation im Code gleichen,
ohne jeden Leerraum verglichen (die Module nutzen ``from __future__ import annotations``, die Annotation ist also der
Text aus dem Code; eine ausgewertete Annotation wird mit ``inspect.formatannotation`` zu Text). Fehlt ``->``, wird der
Rueckgabetyp nicht verglichen. Kein Render, kein Kindprozess, nichts wird geschrieben.
"""
from __future__ import annotations

import ast
import dataclasses
import importlib
import inspect
import re
import sys
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "regie" / "README.md"
ZEILEN_MAX = 260
_MODULE = {
    **{name: f"spaces.video.regie.skills.{name}" for name in (
        "ablage", "annahme", "auftrag", "bauplan", "bildpruefung", "freigabe", "freigabe_befehl", "grenzen", "huelle",
        "probe", "selektoren", "skill", "stil", "stilblatt", "zuordnung")},
    **{name: f"spaces.video.regie.katalog.{name}" for name in ("eintrag", "laura_client", "messen", "messwerte")},
    "video_slides": "spaces.marketing.claw.video_slides",
}
_CSS_FUNKTIONEN = frozenset({"var", "translate", "scale", "calc", "url"})
_DATEIENDUNGEN = frozenset({"json", "md", "css", "py", "png", "jpg", "mp4", "html", "yaml", "wav", "txt"})
_NENNUNG = re.compile(r"`(spaces\.video\.regie\.[\w.]+)\.(\w+)\(")
_CODEBLOCK = re.compile(r"^```.*?^```", re.S | re.M)
_SPANNE = re.compile(r"`([^`]+)`")
_NAME = re.compile(r"(?P<pfad>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?P<rest>\(.*)?", re.S)
_ARTEN = {
    inspect.Parameter.POSITIONAL_ONLY: "nur-position",
    inspect.Parameter.POSITIONAL_OR_KEYWORD: "position-oder-name",
    inspect.Parameter.VAR_POSITIONAL: "*args",
    inspect.Parameter.KEYWORD_ONLY: "nur-name",
    inspect.Parameter.VAR_KEYWORD: "**kwargs",
}
_FEHLT = object()


def _text() -> str:
    return README.read_text(encoding="utf-8")


# --- Aufloesen ----------------------------------------------------------------------------------


def _klassen() -> dict[str, list[type]]:
    klassen: dict[str, list[type]] = {}
    for modulname in _MODULE.values():
        modul = importlib.import_module(modulname)
        for name, objekt in vars(modul).items():
            if inspect.isclass(objekt) and objekt.__module__ == modulname and not name.startswith("_"):
                klassen.setdefault(name, []).append(objekt)
    return klassen


def _attribut(objekt: object, name: str) -> object:
    """Attribut, Eigenschaft oder Feld einer dataclass (ein Feld ohne Vorgabe ist kein Klassenattribut)."""
    if hasattr(objekt, name):
        return getattr(objekt, name)
    if inspect.isclass(objekt) and dataclasses.is_dataclass(objekt):
        if name in {feld.name for feld in dataclasses.fields(objekt)}:
            return _FEHLT       # vorhanden, aber ohne Wert an der Klasse
    raise AttributeError(name)


def _aufloesen(pfad: str, klassen: dict[str, list[type]]) -> object:
    teile = pfad.split(".")
    if teile[0] == "spaces":
        for ende in range(len(teile), 0, -1):
            try:
                objekt: object = importlib.import_module(".".join(teile[:ende]))
            except ImportError:
                continue
            rest = teile[ende:]
            break
        else:
            raise LookupError(pfad)
    elif teile[0] in _MODULE:
        objekt, rest = importlib.import_module(_MODULE[teile[0]]), teile[1:]
    elif len(klassen.get(teile[0], [])) == 1:
        objekt, rest = klassen[teile[0]][0], teile[1:]
    else:
        raise LookupError(pfad)
    for teil in rest:
        if objekt is _FEHLT:
            raise LookupError(pfad)
        objekt = _attribut(objekt, teil)
    return objekt


def _einzeln(name: str) -> object:
    treffer = [getattr(importlib.import_module(m), name) for m in _MODULE.values()
               if hasattr(importlib.import_module(m), name)]
    if len({id(t) for t in treffer}) != 1:
        raise LookupError(name)
    return treffer[0]


# --- Signaturen ---------------------------------------------------------------------------------


def _aus_code(objekt: object) -> list[tuple[str, str, bool]]:
    """(Name, Art, hat Vorgabe) je Parameter, wie der Code ihn hat."""
    return [(p.name, _ARTEN[p.kind], p.default is not inspect.Parameter.empty)
            for p in inspect.signature(objekt).parameters.values()]


def _klammer_ende(text: str) -> int:
    """Index der Klammer, die die erste ``(`` in ``text`` schliesst, oder -1."""
    tiefe, zeichen_in = 0, None
    for i, z in enumerate(text):
        if zeichen_in:
            zeichen_in = None if z == zeichen_in else zeichen_in
        elif z in "'\"":
            zeichen_in = z
        elif z in "([{":
            tiefe += 1
        elif z in ")]}":
            tiefe -= 1
            if tiefe == 0:
                return i
    return -1


def _aus_readme(parameter: str) -> tuple[list[tuple[str, str, bool]], list[tuple[str, ast.expr | None]]]:
    """(Name, Art, hat Vorgabe) je Parameter und (Name, Ausdruck der Vorgabe oder None) aus dem Text in den Klammern."""
    args = ast.parse(f"def f({parameter}):\n    pass\n").body[0].args
    position = [*args.posonlyargs, *args.args]
    vorgaben: list[ast.expr | None] = [None] * (len(position) - len(args.defaults)) + list(args.defaults)
    form = [(a.arg, "nur-position" if i < len(args.posonlyargs) else "position-oder-name", vorgaben[i] is not None)
            for i, a in enumerate(position)]
    werte = [(a.arg, vorgaben[i]) for i, a in enumerate(position)]
    if args.vararg is not None:
        form.append((args.vararg.arg, "*args", False))
    form += [(a.arg, "nur-name", d is not None) for a, d in zip(args.kwonlyargs, args.kw_defaults)]
    werte += list(zip((a.arg for a in args.kwonlyargs), args.kw_defaults))
    if args.kwarg is not None:
        form.append((args.kwarg.arg, "**kwargs", False))
    return form, werte


def _vorgabe_gleich(ausdruck: ast.expr, echt: object, objekt: object) -> bool:
    if isinstance(ausdruck, ast.Constant) and ausdruck.value is Ellipsis:
        return True
    try:
        wert = ast.literal_eval(ausdruck)
    except ValueError:
        pfad = ast.unparse(ausdruck)
        modul = sys.modules.get(getattr(objekt, "__module__", ""), None)
        if isinstance(ausdruck, ast.Name) and modul is not None and hasattr(modul, pfad):
            wert = getattr(modul, pfad)
        else:
            try:
                wert = _aufloesen(pfad, {})
            except (LookupError, AttributeError, ImportError):
                return False
        return wert is echt or (type(wert) is type(echt) and wert == echt)
    return type(wert) is type(echt) and wert == echt


def _rueckgabe(objekt: object) -> str:
    echt = inspect.signature(objekt).return_annotation
    if echt is inspect.Signature.empty:
        return ""
    return echt if isinstance(echt, str) else inspect.formatannotation(echt)


def _aufruf_pruefen(pfad: str, objekt: object, rest: str) -> list[str]:
    ende = _klammer_ende(rest)
    if ende < 0:
        return [f"{pfad}: die Klammer schliesst nicht."]
    parameter, danach = rest[1:ende], rest[ende + 1:].strip()
    try:
        form, werte = _aus_readme(parameter)
    except SyntaxError:
        return [f"{pfad}: die Parameterliste ist nicht vollstaendig lesbar: ({parameter})."]
    klagen: list[str] = []
    if form != _aus_code(objekt):
        klagen.append(f"{pfad}: Parameter README {form}, Code {_aus_code(objekt)}.")
    else:
        echte = inspect.signature(objekt).parameters
        for name, ausdruck in werte:
            if ausdruck is not None and not _vorgabe_gleich(ausdruck, echte[name].default, objekt):
                klagen.append(f"{pfad}: Vorgabe {name}={ast.unparse(ausdruck)}, im Code {echte[name].default!r}.")
    if danach:
        if not danach.startswith("->"):
            klagen.append(f"{pfad}: nach der Parameterliste steht {danach!r}.")
        elif re.sub(r"\s+", "", danach[2:]) != re.sub(r"\s+", "", _rueckgabe(objekt)):
            klagen.append(f"{pfad}: Rueckgabe README {danach[2:].strip()!r}, Code {_rueckgabe(objekt)!r}.")
    return klagen


def pruefen(text: str) -> list[str]:
    """Jede Klage zu einer Nennung in ``text``; leer heisst: jede Nennung stimmt mit dem Code."""
    klassen = _klassen()
    klagen: list[str] = []
    for roh in _SPANNE.findall(_CODEBLOCK.sub("", text)):
        spanne = re.sub(r"(\w)\s+\(", r"\1(", re.sub(r"\s*\.\s*(?=[A-Za-z_])", ".", roh.strip()))
        treffer = _NAME.fullmatch(spanne)
        if treffer is None:
            continue
        pfad, rest = treffer["pfad"], treffer["rest"]
        if "." not in pfad and not rest:
            continue
        if not rest and pfad.rsplit(".", 1)[-1] in _DATEIENDUNGEN:
            continue
        if "." not in pfad and pfad in _CSS_FUNKTIONEN:
            continue
        try:
            objekt = _aufloesen(pfad, klassen) if "." in pfad else _einzeln(pfad)
        except (LookupError, AttributeError, ImportError):
            klagen.append(f"{pfad}: gibt es im Code nicht.")
            continue
        if rest:
            klagen += _aufruf_pruefen(pfad, objekt, rest)
    return klagen


# --- Tests --------------------------------------------------------------------------------------


def test_readme_nennt_nur_vorhandene_funktionen():
    nennungen = _NENNUNG.findall(_text())
    assert len(nennungen) >= 20
    fehlend = [f"{modul}.{name}" for modul, name in nennungen
               if not hasattr(importlib.import_module(modul), name)]
    assert fehlend == []


def test_readme_signaturen_gleichen_dem_code():
    assert pruefen(_text()) == []


def test_pruefung_findet_falsches_feld_falsche_vorgabe_falsche_rueckgabe():
    text = ("Die Marke steht in `Skill.mandant`. Aufruf: `spaces.video.regie.skills.zuordnung.zuordnen(auftrag, *,\n"
            "  wurzel=None, auch_entwurf=True, marke=None) -> Zuordnung`. Liste:\n"
            "`spaces.video.regie.skills.zuordnung.freigegebene_skills(wurzel=None, *, mandant=None) -> list[str]`.\n"
            "Richtig: `Skill.herkunft_mandant`, `zuordnung.MELDE_MAX`, `Aussehen.probelauf`, `stil.json`.")
    klagen = pruefen(text)
    assert len(klagen) == 3, klagen
    assert klagen[0].startswith("Skill.mandant: gibt es im Code nicht")
    assert "Vorgabe auch_entwurf=True" in klagen[1]
    assert "Rueckgabe README 'list[str]'" in klagen[2]


def test_pruefung_sieht_umbruch_im_pfad_kurzform_und_fehlende_parameter():
    text = ("`spaces.video.regie.skills.\n  zuordnung.zuordnen (auftrag)` und `freigabe.uebersicht(wurzel=None) -> int`"
            " und `ist_probe(zuordnung)` und `zuordnung.zuordnen(…)` und `grenzen.GIBT_ES_NICHT`.")
    klagen = pruefen(text)
    assert len(klagen) == 5, klagen


def test_readme_nennt_die_schnittstelle():
    text = _text()
    for wort in ("VIDEO_SKILL_ABLAGE", "zuordnung.json", "stil.schema.json", "bauplan_fuer", "szene_html", "zuordnen",
                 "aussehen_waehlen", "freigegebene_skills", "skill_laden", "foliensatz", "bild_freigabe",
                 "probe_folien", "freigaben.json", "freigabe_befehl", "freigabe_stand", "ist_probe"):
        assert wort in text, wort


def test_readme_hat_hoechstens_260_zeilen():
    assert len(_text().splitlines()) <= ZEILEN_MAX

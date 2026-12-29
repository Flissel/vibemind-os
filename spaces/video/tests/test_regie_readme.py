"""Die README der Regie-Pakete ist die Schnittstelle fuer die Anbindung; dieser Test haelt sie ehrlich.

Was geprueft wird (``pruefen``):

1. Jede Spanne in einfachen Backticks ausserhalb von Codebloecken, die ganz ein Name ist (Buchstaben, Ziffern,
   Unterstrich, auch mit Punkten, auch mit ``(…)`` und ``-> …`` dahinter). Vorher wird Leerraum um Punkte und vor ``(``
   entfernt, damit ein Zeilenumbruch nicht an der Pruefung vorbeifuehrt. Ein solcher Name muss aufgehen:
   - mit Punkten streng: voller Pfad ``spaces.…`` (Import), sonst erster Teil ein Modul aus ``_module()`` (alle Module
     von ``spaces.video.regie.skills``, ``.katalog`` und ``.werkzeuge``), ein Modul, das eines davon importiert (``video_slides``),
     oder eine oeffentliche Klasse daraus; dann Attribut fuer Attribut (Felder einer dataclass ueber ``fields``); ein
     Attribut, das ein Modul ausserhalb von ``_module()`` ist (``freigabe.json`` waere das Modul json), zaehlt nicht;
   - ohne Punkt: ein Name in einem dieser Module, ein Feld einer ihrer dataclasses, ein Parameter einer ihrer
     Funktionen oder Klassen, ein eingebauter Name oder ein Schluesselwort von Python;
   - ohne Klammer zusaetzlich: genau dieser Text als String-Literal im Quelltext eines dieser Module oder als Name
     einer Eigenschaft in den Schema-Dateien (Dateinamen, JSON-Schluessel, Woerter wie ``allgemein``, Umgebungs-
     variablen, die der Code liest), ``<modul>.py`` fuer ein Modul der Liste, oder ein Eintrag aus
     ``_KEINE_CODENAMEN``.
2. Eine Spanne ``name=wert``: ``name`` ist ein Parameter einer Funktion dieser Module, ``wert`` ein Literal.
3. Mit Klammer: ganze Parameterliste und ``->`` sind Pflicht. Verglichen mit ``inspect.signature``: Name, Reihenfolge,
   Art (vor/nach ``*``), ob es eine Vorgabe gibt, der Wert einer geschriebenen Vorgabe (``ast.literal_eval`` oder ein
   Name im Modul; ``...`` heisst nur "hat eine Vorgabe"), und der Text nach ``->`` ohne Leerraum gleich der Annotation
   (Text dank ``from __future__ import annotations``; sonst ``inspect.formatannotation``). Bei einer Klasse steht nach
   ``->`` ihr Name.
4. Jede Zeile ``python -m <modul> …`` in einem Codeblock: ``<modul>._parser()`` nimmt die Argumente an
   (Platzhalter ``<…>`` werden zu ``x``, Anfuehrungszeichen gelten wie in der Shell). Es laeuft kein Befehl und kein
   Prozess.
5. Eine Spanne ``--name`` steht in ``stilblatt.LESBARE_VARIABLEN``, passt auf ``stilblatt.EIGENE_VARIABLE`` oder ist
   ein Schalter eines ``_parser()`` dieser Module, mit einem Wert dahinter (``--name wert``) einer, den er nimmt; ein
   Pfad mit ``/`` zwischen zwei Teilen und ohne ``<…>`` liegt unter ``regie/`` oder im Repository.

Nicht geprueft: Spannen, die sonst mehr als ein Name sind (JSON, Ordner wie ``skills/``, CSS wie ``opacity: 0``),
Text ohne Backticks, die Ordnerbaeume in Codebloecken. Nichts wird geschrieben.
"""
from __future__ import annotations

import argparse
import ast
import builtins
import contextlib
import dataclasses
import functools
import importlib
import inspect
import io
import json
import keyword
import pkgutil
import re
import shlex
import sys
from pathlib import Path
from types import ModuleType

from PIL import Image

from spaces.video.regie.werkzeuge import bestand, bildbau, bildfilm, bildpaar

README = Path(__file__).resolve().parents[1] / "regie" / "README.md"
BILDFILM = README.with_name("BILDFILM.md")          # die Anleitung zum Bildfilm, geprueft mit denselben Regeln
# Obergrenze der README. Sie traegt nur, was die Anbindung wissen muss; eigene Saetze brauchen die Bildpruefung fuer
# jeden Skill (Ersatzwerte, Render der Marke allein, die Ausnahme fuer ein leeres Stilblatt), "freigegeben heisst
# nicht nutzbar", die Liste aus dem Register, der Fehler in Stufe 3 und Transkript und Messung aus dem Katalog. Dazu
# kommt, was der Betreiber fuer einen Lauf der Regie, fuer das Vertonen, fuer die Mischung samt ihren Kosten, fuer
# eine Person als Figur und fuer ein Video nur aus Fachquellen wissen muss (Eintrag, Grenzen, was nur die Fachperson
# prueft).
ZEILEN_MAX = 425
_PAKETE = ("spaces.video.regie.skills", "spaces.video.regie.katalog", "spaces.video.regie.werkzeuge")
SCHEMA_ORDNER = Path(__file__).resolve().parents[1] / "regie" / "skills" / "schema"

# Woerter in Backticks, die bewusst keine Namen aus dem Code sind und sich nicht aus ihm ableiten lassen.
# Je Eintrag die Art; eine CSS-Funktion darf mit Klammer stehen, ihr Inhalt wird nicht geprueft.
_KEINE_CODENAMEN = {
    "var": "CSS-Funktion im Stilblatt (var(--d))",
    "vision": "Werkzeugsatz der Hermes-Profilvorlage (YAML, kein Python)",
    "MARKETING_VIDEO_MUSIK_ORDNER": "Umgebungsvariable, gelesen in spaces/marketing (video_zusammen)",
    "TON_DIENST_URL": "Umgebungsvariable, gelesen in spaces/marketing (video_stimme)",
    "TON_STIMMEN_ORDNER": "Umgebungsvariable, gelesen in spaces/marketing (video_stimme)",
    "WERKBANK_LIPPEN_MAX_S": "Umgebungsvariable, gelesen in spaces/marketing (lippen)",
    "WERKBANK_LIPPEN_URL": "Umgebungsvariable, gelesen in spaces/marketing (lippen)",
    "WERKBANK_ROWBOAT_QUELLEN": "Umgebungsvariable, gelesen in spaces/marketing (video_kontext)",
}
_CSS_FUNKTION = "CSS-Funktion"

REPO = Path(__file__).resolve().parents[3]
_SCHALTER = re.compile(r"(?P<name>--[a-z0-9-]+)(?:\s+(?P<wert>\S+))?")
_PFAD = re.compile(r"[\w.-]+(?:/[\w.-]+)+/?")
_NENNUNG = re.compile(r"`(spaces\.video\.regie\.[\w.]+)\.(\w+)\(")
_CODEBLOCK = re.compile(r"^```.*?^```", re.S | re.M)
_SPANNE = re.compile(r"`([^`]+)`")
_NAME = re.compile(r"(?P<pfad>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(?P<rest>\(.*)?", re.S)
_ZUWEISUNG = re.compile(r"(?P<name>[A-Za-z_]\w*)=(?P<wert>\S.*)", re.S)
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


# --- Was der Code kennt -------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def _module() -> dict[str, ModuleType]:
    module: dict[str, ModuleType] = {}
    for paket_name in _PAKETE:
        paket = importlib.import_module(paket_name)
        for info in pkgutil.iter_modules(paket.__path__):
            module[info.name] = importlib.import_module(f"{paket_name}.{info.name}")
    return module


@functools.lru_cache(maxsize=1)
def _klassen() -> dict[str, list[type]]:
    klassen: dict[str, list[type]] = {}
    for modul in _module().values():
        for name, objekt in vars(modul).items():
            if inspect.isclass(objekt) and objekt.__module__ == modul.__name__ and not name.startswith("_"):
                klassen.setdefault(name, []).append(objekt)
    return klassen


def _eigene(modul: ModuleType) -> list[object]:
    return [o for o in vars(modul).values()
            if (inspect.isfunction(o) or inspect.isclass(o)) and getattr(o, "__module__", None) == modul.__name__]


@functools.lru_cache(maxsize=1)
def _parameter_und_felder() -> frozenset[str]:
    namen: set[str] = set()
    for modul in _module().values():
        for objekt in _eigene(modul):
            if inspect.isclass(objekt) and dataclasses.is_dataclass(objekt):
                namen |= {feld.name for feld in dataclasses.fields(objekt)}
            with contextlib.suppress(TypeError, ValueError):
                namen |= set(inspect.signature(objekt).parameters)
    return frozenset(namen)


@functools.lru_cache(maxsize=1)
def _literale() -> frozenset[str]:
    """Jedes String-Literal im Quelltext der Module und jeder Name einer Eigenschaft in den Schema-Dateien."""
    werte: set[str] = set()
    for modul in _module().values():
        baum = ast.parse(Path(modul.__file__).read_text(encoding="utf-8"))
        werte |= {k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)}

    def eigenschaften(knoten: object) -> None:
        if isinstance(knoten, dict):
            if isinstance(knoten.get("properties"), dict):
                werte.update(knoten["properties"])
            for wert in knoten.values():
                eigenschaften(wert)
        elif isinstance(knoten, list):
            for wert in knoten:
                eigenschaften(wert)

    for datei in sorted(SCHEMA_ORDNER.glob("*.json")):
        eigenschaften(json.loads(datei.read_text(encoding="utf-8")))
    return frozenset(werte)


def _attribut(objekt: object, name: str) -> object:
    """Attribut, Eigenschaft oder Feld einer dataclass (ein Feld ohne Vorgabe ist kein Klassenattribut)."""
    if hasattr(objekt, name):
        return getattr(objekt, name)
    if inspect.isclass(objekt) and dataclasses.is_dataclass(objekt):
        if name in {feld.name for feld in dataclasses.fields(objekt)}:
            return _FEHLT
    raise AttributeError(name)


def _streng(pfad: str) -> object:
    """Ein Name mit Punkten, aufgeloest ueber Modul oder Klasse; ``LookupError``/``AttributeError`` sonst."""
    teile = pfad.split(".")
    module = _module()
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
    elif teile[0] in module:
        objekt, rest = module[teile[0]], teile[1:]
    elif len(_klassen().get(teile[0], [])) == 1:
        objekt, rest = _klassen()[teile[0]][0], teile[1:]
    else:
        importiert = {id(getattr(m, teile[0])): getattr(m, teile[0]) for m in module.values()
                      if isinstance(getattr(m, teile[0], None), ModuleType)}
        if len(importiert) != 1:
            raise LookupError(pfad)
        objekt, rest = next(iter(importiert.values())), teile[1:]
    eigene = {id(m) for m in module.values()}
    for teil in rest:
        if objekt is _FEHLT:
            raise LookupError(pfad)
        objekt = _attribut(objekt, teil)
        # ein Modul, das ein Modul der Pakete nur importiert (json, re, …), ist kein Treffer: sonst ginge
        # ``freigabe.json`` als das Modul json auf
        if isinstance(objekt, ModuleType) and (id(objekt) not in eigene or not objekt.__name__.startswith("spaces.")):
            raise LookupError(pfad)
    return objekt


def _ohne_punkt(name: str) -> list[object]:
    """Die verschiedenen Objekte dieses Namens in den Modulen."""
    treffer = {id(getattr(m, name)): getattr(m, name) for m in _module().values() if hasattr(m, name)}
    return list(treffer.values())


def _wort_bekannt(wort: str) -> bool:
    """Ein Wort ohne Klammer, das kein Objekt sein muss: Literal, Schema, Parameter, Feld, Python, Modul-Datei."""
    if wort in _literale() or wort in _parameter_und_felder() or wort in _KEINE_CODENAMEN:
        return True
    if keyword.iskeyword(wort) or hasattr(builtins, wort):
        return True
    return wort.endswith(".py") and wort[:-3] in _module()


@functools.lru_cache(maxsize=1)
def _schalter() -> dict[str, list[argparse.Action]]:
    """Jeder Schalter der Programme dieser Module, auch der ihrer Unterbefehle."""
    schalter: dict[str, list[argparse.Action]] = {}
    offen = [m._parser() for m in _module().values() if hasattr(m, "_parser")]
    while offen:
        for aktion in offen.pop()._actions:
            if isinstance(aktion, argparse._SubParsersAction):
                offen += aktion.choices.values()
            for name in aktion.option_strings:
                schalter.setdefault(name, []).append(aktion)
    return schalter


def _nimmt(aktion: argparse.Action, wert: str | None) -> bool:
    if wert is None or wert.startswith("<"):
        return wert is None or aktion.nargs != 0
    return aktion.nargs != 0 and (aktion.choices is None or wert in map(str, aktion.choices))


# --- Signaturen ---------------------------------------------------------------------------------


def _aus_code(objekt: object) -> list[tuple[str, str, bool]]:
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
                wert = _streng(pfad)
            except (LookupError, AttributeError, ImportError):
                return False
        return wert is echt or (type(wert) is type(echt) and wert == echt)
    return type(wert) is type(echt) and wert == echt


def _rueckgabe(objekt: object) -> str:
    if inspect.isclass(objekt):
        return objekt.__name__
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
    if not danach.startswith("->"):
        klagen.append(f"{pfad}: nach der Parameterliste fehlt '-> {_rueckgabe(objekt)}'.")
    elif re.sub(r"\s+", "", danach[2:]) != re.sub(r"\s+", "", _rueckgabe(objekt)):
        klagen.append(f"{pfad}: Rueckgabe README {danach[2:].strip()!r}, Code {_rueckgabe(objekt)!r}.")
    return klagen


# --- Pruefung -----------------------------------------------------------------------------------


def _spanne_pruefen(roh: str) -> list[str]:
    spanne = re.sub(r"(\w)\s+\(", r"\1(", re.sub(r"\s*\.\s*(?=[A-Za-z_])", ".", roh.strip()))
    zuweisung = _ZUWEISUNG.fullmatch(spanne)
    if zuweisung is not None:
        name, wert = zuweisung["name"], zuweisung["wert"]
        if name not in _parameter_und_felder():
            return [f"{spanne}: {name} ist kein Parameter einer Funktion der Module."]
        try:
            ast.literal_eval(wert)
        except (ValueError, SyntaxError):
            return [f"{spanne}: {wert} ist kein Literal."]
        return []
    schalter = _SCHALTER.fullmatch(spanne)
    if schalter is not None:
        if any(_nimmt(aktion, schalter["wert"]) for aktion in _schalter().get(schalter["name"], [])):
            return []
        stilblatt = _module()["stilblatt"]
        if spanne in stilblatt.LESBARE_VARIABLEN or stilblatt.EIGENE_VARIABLE.fullmatch(spanne):
            return []
        return [f"{spanne}: weder eine CSS-Variable aus stilblatt noch ein Schalter eines Befehls."]
    if _PFAD.fullmatch(spanne) and "<" not in spanne:
        if (README.parent / spanne).exists() or (REPO / spanne).exists():
            return []
        return [f"{spanne}: diesen Pfad gibt es weder unter regie/ noch im Repository."]
    treffer = _NAME.fullmatch(spanne)
    if treffer is None:
        return []
    pfad, rest = treffer["pfad"], treffer["rest"]
    if not rest:
        if "." in pfad:
            try:
                _streng(pfad)
                return []
            except (LookupError, AttributeError, ImportError):
                pass
            return [] if _wort_bekannt(pfad) else [f"{pfad}: gibt es im Code nicht."]
        if _ohne_punkt(pfad) or pfad in _module() or _wort_bekannt(pfad):
            return []
        return [f"{pfad}: gibt es im Code nicht."]
    if _KEINE_CODENAMEN.get(pfad, "").startswith(_CSS_FUNKTION):
        return []
    if "." in pfad:
        try:
            objekt = _streng(pfad)
        except (LookupError, AttributeError, ImportError):
            return [f"{pfad}: gibt es im Code nicht."]
    else:
        objekte = [o for o in _ohne_punkt(pfad) if callable(o)]
        if len(objekte) != 1:
            return [f"{pfad}: gibt es im Code nicht oder nicht eindeutig."]
        objekt = objekte[0]
    return _aufruf_pruefen(pfad, objekt, rest)


def _befehl_pruefen(zeile: str) -> list[str]:
    teile = shlex.split(zeile)
    try:
        modul = importlib.import_module(teile[2])
        parser: argparse.ArgumentParser = modul._parser()
    except (ImportError, AttributeError, IndexError):
        return [f"{zeile}: kein Modul mit _parser()."]
    argumente = ["x" if t.startswith("<") else t for t in teile[3:]]
    try:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            parser.parse_args(argumente)
    except SystemExit:
        return [f"{zeile}: der Parser von {teile[2]} nimmt das nicht an."]
    return []


def pruefen(text: str) -> list[str]:
    """Jede Klage zu einer Nennung in ``text``; leer heisst: jede Nennung stimmt mit dem Code."""
    klagen: list[str] = []
    for block in _CODEBLOCK.findall(text):
        for zeile in block.splitlines():
            if zeile.startswith("python -m "):
                klagen += _befehl_pruefen(zeile)
    for roh in _SPANNE.findall(_CODEBLOCK.sub("", text)):
        klagen += _spanne_pruefen(roh)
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
            "  wurzel=None, auch_entwurf=True, marke=None, standard=None) -> Zuordnung`. Liste:\n"
            "`spaces.video.regie.skills.zuordnung.freigegebene_skills(wurzel=None, *, mandant=None) -> list[str]`.\n"
            "Richtig: `Skill.herkunft_mandant`, `zuordnung.MELDE_MAX`, `Aussehen.probelauf`, `stil.json`.")
    klagen = pruefen(text)
    assert len(klagen) == 3, klagen
    assert klagen[0].startswith("Skill.mandant: gibt es im Code nicht")
    assert "Vorgabe auch_entwurf=True" in klagen[1]
    assert "Rueckgabe README 'list[str]'" in klagen[2]


def test_pruefung_findet_namen_ausnahme_pfeil_und_befehl():
    text = ("Ordner: `skills_ordnr`. Fehler: `ZuordnungsFehler`. Ohne Pfeil:\n"
            "`spaces.video.regie.skills.zuordnung.ist_probe(zuordnung, aussehen)`.\n"
            "```text\npython -m spaces.video.regie.skills.freigabe_befehl freigeben <skill> --marke <marke>\n```\n"
            "Richtig: `skills_ordner(wurzel) -> Path`, `ZuordnungFehler`, `KeinDownload`, `VIDEO_SKILL_ABLAGE`.\n"
            "```text\npython -m spaces.video.regie.skills.freigabe_befehl liste\n```\n")
    klagen = pruefen(text)
    assert len(klagen) == 4, klagen
    assert any(k.startswith("skills_ordnr: gibt es") for k in klagen)
    assert any(k.startswith("ZuordnungsFehler: gibt es") for k in klagen)
    assert any("fehlt '-> bool'" in k for k in klagen)
    assert any("--marke" in k and "nimmt das nicht an" in k for k in klagen)


def test_pruefung_findet_css_variable_und_pfad():
    text = ("`--akzent`, `--skill-rand`, `--farbe`; `skills/schema/stil.schema.json`, `skills/schema/alt.schema.json`, "
            "`<Ablage>/skills/<name>/`, `var(--d, 0s)`.")
    klagen = pruefen(text)
    assert len(klagen) == 2, klagen
    assert klagen[0].startswith("--farbe:") and klagen[1].startswith("skills/schema/alt.schema.json:")


def test_pruefung_findet_schalter_und_befehl_mit_leerzeichen():
    text = ("Richtig: `--deckel-plus`, `--deckel-plus 50`, `--stimme setup`, `--skill <name>`, `--mandant`, `--trocken`.\n"
            "Falsch: `--deckel-plus 51`, `--stimme laut`, `--trocken ja`, `--gibt-es-nicht`.\n"
            "```text\npython -m spaces.video.regie.werkzeuge.ablauf urteil <kennung> \"Ein Satz mit Leerzeichen\"\n"
            "python -m spaces.video.regie.werkzeuge.ablauf urteil <kennung> zwei Woerter\n"
            "python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --deckel-plus 5\n```\n")
    klagen = pruefen(text)
    assert len(klagen) == 6, klagen
    assert [k.split(":")[0] for k in klagen[2:]] == ["--deckel-plus 51", "--stimme laut", "--trocken ja",
                                                     "--gibt-es-nicht"]
    assert "zwei Woerter" in klagen[0] and "starten" in klagen[1]


def test_pruefung_sieht_umbruch_im_pfad_kurzform_und_fehlende_parameter():
    text = ("`spaces.video.regie.skills.\n  zuordnung.zuordnen (auftrag) -> Zuordnung` und "
            "`freigabe.uebersicht(wurzel=None) -> int` und `ist_probe(zuordnung) -> bool` und "
            "`zuordnung.zuordnen(…)` und `grenzen.GIBT_ES_NICHT` und `wurzell=None`.")
    klagen = pruefen(text)
    assert len(klagen) == 6, klagen


def test_readme_nennt_die_schnittstelle():
    text = _text()
    for wort in ("VIDEO_SKILL_ABLAGE", "zuordnung.json", "stil.schema.json", "bauplan_fuer", "szene_html", "zuordnen",
                 "aussehen_waehlen", "freigegebene_skills", "skill_laden", "foliensatz", "bild_freigabe",
                 "probe_folien", "freigaben.json", "freigabe_befehl", "freigabe_stand", "ist_probe",
                 "ersatzwerte_wirken", "VIDEO_REGIE_ARBEIT", "--trocken", "--halt-nach-konzept", "--deckel-plus",
                 "--stimme setup", "--mit-kosten", "--bildweg", "--credits", "--nur-folien", "FASTEMBED_CACHE_PATH",
                 "video-regie", "video-pruefer", "quellen_befehl", "--fachquelle", "fachquellen.json",
                 "quellenblatt.md"):
        assert wort in text, wort


def test_readme_hat_hoechstens_zeilen_max_zeilen():
    assert len(_text().splitlines()) <= ZEILEN_MAX


def test_anleitung_zum_bildfilm_nennt_nur_vorhandenes():
    text = BILDFILM.read_text(encoding="utf-8")
    assert pruefen(text) == []
    for wort in ("`bestand.json`", "`--machart bild`", "`--steuerung`", "`bildstil`", "`--auch-entwurf`",
                 "ROWBOAT_WISSEN_ORDNER", "fortsetzen <kennung>", "mindestens drei Bilder", bildbau.AUFDRUCK,
                 "`--credits`", "`--vorlage <datei>`", "`--mit-kosten`", "(--image-references)", "`bezug_auf_szene`",
                 "Ersatzbild", "`erscheinen`", "`ausbreiten`", "`vorlage_pruefsumme`"):
        assert wort in text, wort


def test_wortgrenze_der_anleitung_ist_die_des_programms():
    ziel = bildfilm.ziel_woerter(2, 7)
    satz = f"Bei 2 Minuten und 7 Szenen sind das etwa {ziel} und höchstens {bildfilm.hoechst_woerter(ziel)} Wörter."
    assert satz in " ".join(BILDFILM.read_text(encoding="utf-8").split())


def test_probe_befehle_der_anleitung_gelten():
    """Nicht nur die Schalter: Auch Form, Zeiten und Dauer passen zusammen."""
    befehle = re.findall(r"^python -m spaces\.video\.regie\.werkzeuge\.bildpaar (.*)$",
                         BILDFILM.read_text(encoding="utf-8"), re.M)
    parser = bildpaar._parser()
    formen = [bildpaar._paar(parser.parse_args(shlex.split(befehl)), parser)["form"] for befehl in befehle]
    assert formen == ["erscheinen", "ausbreiten"]


def test_beispielliste_der_anleitung_gilt(tmp_path):
    """Die Liste aus der Anleitung, mit Bildern unter ihren Namen, nimmt das Programm an."""
    roh = re.search(r"^```json\n(.*?)^```", BILDFILM.read_text(encoding="utf-8"), re.S | re.M)[1]
    (tmp_path / "bestand.json").write_text(roh, encoding="utf-8")
    for bild in json.loads(roh)["bilder"]:
        Image.new("RGB", (1920, 1080), (90, 120, 150)).save(tmp_path / bild["datei"])
    assert [bild.name for bild in bestand.lesen(str(tmp_path))] == ["werkbank-weit", "werkbank-nah", "regal"]


def test_readme_verweist_auf_den_bildfilm():
    text = _text()
    for wort in ("BILDFILM.md", "--machart bild", "--bestand ", "--steuerung "):
        assert wort in text, wort


def test_pruefung_nimmt_kein_fremdes_modul_als_attribut():
    """``freigabe.json`` loeste sonst gegen das Modul json auf, das ``freigabe`` importiert."""
    assert _streng("freigabe.freigaben_lesen") is _module()["freigabe"].freigaben_lesen
    for pfad in ("freigabe.json", "stilblatt.re", "freigabe.json.loads"):
        try:
            _streng(pfad)
        except (LookupError, AttributeError):
            continue
        raise AssertionError(f"{pfad} darf nicht aufgehen")
    klagen = pruefen("Datei: `freigabe.json`. Richtig: `stil.json`, `freigaben.json`.")
    assert klagen == ["freigabe.json: gibt es im Code nicht."], klagen

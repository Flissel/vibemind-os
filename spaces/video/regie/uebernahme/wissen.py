"""Wege im Wissensordner: Was die Uebernahme dort liest oder schreibt, liegt wirklich darunter (Pruefung, Fund 11).

``im_wissen(wurzel, *teile)`` gibt ``wurzel/teile`` nur zurueck, wenn jeder Teil ein einfacher Name ist, kein Teil
des Wegs unterhalb der Wurzel eine Verknuepfung oder eine Junction ist (unter Windows erkennt ``is_symlink`` keine
Junction; geprueft wird darum das Attribut ``FILE_ATTRIBUTE_REPARSE_POINT``) und der aufgeloeste Pfad unter der
aufgeloesten Wurzel liegt. Sonst ``WissenUnsicher``: dann wird nichts gelesen und nichts geschrieben. Teile, die es
noch nicht gibt, sind erlaubt (sie werden spaeter angelegt).
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class WissenUnsicher(RuntimeError):
    """Ein Weg im Wissen fuehrt ueber eine Verknuepfung, eine Junction oder aus dem Wissen hinaus."""


def umweg(pfad: Path) -> bool:
    """Ist ``pfad`` eine Verknuepfung oder ein anderer Umleitungspunkt (Junction)? Fehlt er: nein; unlesbar: ja."""
    try:
        angaben = os.lstat(pfad)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    return stat.S_ISLNK(angaben.st_mode) or bool(getattr(angaben, "st_file_attributes", 0) & _REPARSE)


def _einfach(teil: object) -> bool:
    return (isinstance(teil, str) and teil not in ("", ".", "..") and not any(z in teil for z in "/\\:\x00")
            and teil.strip() == teil)


def _unter(pfad: str, basis: str) -> bool:
    pfad, basis = os.path.normcase(pfad), os.path.normcase(basis)
    try:
        return os.path.commonpath([pfad, basis]) == basis
    except ValueError:
        return False


def im_wissen(wurzel: Path, *teile: str) -> Path:
    """``wurzel/teile`` nach der Pruefung oben; sonst ``WissenUnsicher``."""
    if not all(_einfach(teil) for teil in teile):
        raise WissenUnsicher("Ein Name im Wissen hat nicht die erlaubte Form.")
    wurzel = Path(wurzel)
    try:
        basis = os.path.realpath(wurzel)
        da = os.path.isdir(basis)
    except (OSError, ValueError):
        da = False
    if not da:
        raise WissenUnsicher("Der Wissensordner fehlt.")
    pfad = wurzel
    for teil in teile:
        pfad = pfad / teil
        if umweg(pfad):
            raise WissenUnsicher("Im Wissen liegt eine Verknüpfung oder Junction auf dem Weg; nichts wird gelesen "
                                 "oder geschrieben.")
    try:
        echt = os.path.realpath(pfad)
    except (OSError, ValueError):
        raise WissenUnsicher("Ein Weg im Wissen lässt sich nicht auflösen.") from None
    if not _unter(echt, basis):
        raise WissenUnsicher("Ein Weg führt aus dem Wissen hinaus.")
    return pfad

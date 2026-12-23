"""Pfadpruefung des Entwurfsdienstes: Kennungen, erlaubte Endungen, sichere Dateipfade.

Dateinamen kommen vom Entwurfswerkzeug und aus der Adresszeile, also aus fremder Hand.
Jeder Pfad geht zuerst durch `teile`, beim Lesen danach durch `datei_im_ordner`.
"""
from __future__ import annotations

import os
import re
import secrets
import stat
import string
from pathlib import Path

KENNUNG = re.compile(r"[a-z0-9]{16}")  # nur mit fullmatch: `$` liesse ein Zeilenende durch

INHALTSTYPEN: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}

# Windows erlaubt ohne lange Pfade 260 Zeichen; der Rest bleibt fuer den Datenordner.
_PFAD_MAX = 160

# Steuerzeichen, einzelne Surrogate und alles, was Windows in Dateinamen nicht erlaubt.
# Der Doppelpunkt steht auch fuer Laufwerke und Nebenstroeme (a.html:strom).
_VERBOTEN = re.compile(r'[\x00-\x1f\x7f-\x9f\ud800-\udfff\\:<>"|?*]')

# Windows oeffnet bei diesen Namen ein Geraet, auch mit Endung und mit Leerzeichen vor der Endung.
_GERAET = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]) *(?:\..*)?", re.IGNORECASE)

_ZEICHEN = string.ascii_lowercase + string.digits


def neue_kennung() -> str:
    return "".join(secrets.choice(_ZEICHEN) for _ in range(16))


def teile(pfad: str) -> tuple[str, ...] | None:
    """Zerlegt einen relativen POSIX-Pfad in sichere Teile, sonst None. Die Endung prueft der Aufrufer."""
    if len(pfad) > _PFAD_MAX or _VERBOTEN.search(pfad) or versteckt(pfad):
        return None
    ergebnis = tuple(pfad.split("/"))
    for teil in ergebnis:
        # Punkt oder Leerzeichen am Ende (auch "." und "..") schneidet Windows still ab.
        if not teil or teil[-1] in ". " or _GERAET.fullmatch(teil):
            return None
    return ergebnis


def versteckt(pfad: str) -> bool:
    """Ob ein Teil mit einem Punkt beginnt, etwa .git oder .env.json. "." und ".." sind keine Namen."""
    return any(teil.startswith(".") and teil.strip(".") for teil in pfad.split("/"))


def endung(teile: tuple[str, ...]) -> str:
    """Endung des letzten Teils, kleingeschrieben mit Punkt; "" ohne Endung."""
    return os.path.splitext(teile[-1])[1].lower() if teile else ""


def _ist_verknuepfung(info: os.stat_result) -> bool:
    # Junctions meldet Windows nicht als S_ISLNK, sondern nur ueber das Reparse-Attribut.
    attribute = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attribute & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def datei_im_ordner(ordner: Path, teile: tuple[str, ...]) -> Path | None:
    """Pfad einer regulaeren Datei unter `ordner`, sonst None. Kein Teil darf eine Verknuepfung sein.

    Die Teile muessen, bis auf Gross und Klein, die wirklichen Namen sein.
    """
    pfad = ordner
    try:
        info = os.lstat(ordner)
        for teil in teile:
            pfad = pfad / teil
            info = os.lstat(pfad)
            if _ist_verknuepfung(info):
                return None
        if not stat.S_ISREG(info.st_mode):
            return None
        wirklich = pfad.resolve(strict=True).relative_to(ordner.resolve(strict=True)).parts
    except (OSError, ValueError):  # ValueError: Nullzeichen im Namen, oder die Datei liegt nicht unter `ordner`
        return None
    # Windows kennt jede Datei auch unter einem Kurznamen: GEHEIM~1.CSS kann geheimnisvoll.css2 sein.
    if [teil.casefold() for teil in wirklich] != [teil.casefold() for teil in teile]:
        return None
    return pfad

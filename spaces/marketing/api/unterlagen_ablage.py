"""Unterlagen je Marke auf der Platte (Markenseite Stufe 2, 09.12.2026).

Wer eine Marke pflegt, legt Unterlagen ab (Leitfaden, Profil, Folien, Notizen, Bilder). Dieses Modul kennt nur die
Platte, keine Datenbank und kein HTTP:

    <MARKETING_FIRMEN_ABLAGE>/<marke>/unterlagen/unt-<32 Hex>.<endung>

- **Pruefen:** `pruefen(name, roh)` entscheidet nach der Endung des hochgeladenen Namens und prueft dann den
  Inhalt (PDF, Word, Folien, Text, Bild). Abgelehnt wird mit einem Grund, nie mit dem Namen.
- **Benennen:** Der Name auf der Platte kommt aus dem Inhalt (sha256), nie vom Hochladenden. Der hochgeladene
  Name wird nur als Anzeigename gekuerzt und gesaeubert (`anzeigename`), nie als Pfad benutzt.
- **Ablegen/Entfernen:** atomar ueber eine Zwischendatei `.teil` im selben Ordner; nie ein Pfad von aussen,
  nie einem Link folgen. `ablegen` meldet "lag schon da" mit False und alles, was das Ablegen verhindert, mit
  einer Ausnahme (`NichtAblegbar`, OSError); `entfernen` meldet True nur bei eingerichteter Ablage.

Die Ablage selbst und die Regel fuer Markennamen kommen aus `medienablage` (`wurzel`, `firma_ok`).
Protokollzeilen nennen hoechstens den Fehlertyp, nie Datei, Anzeigename, Marke oder Inhalt."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import secrets
import zipfile

from spaces.marketing.api import medienablage

log = logging.getLogger(__name__)

NAME = re.compile(r"unt-[0-9a-f]{32}\.(?:pdf|docx|pptx|txt|md|png|jpg)")
GROESSE_MAX = 10 * 1024 * 1024      # Bytes je Datei
TEXT_MAX = 200_000                  # Zeichen fuer eingefuegten Text
JE_MARKE_MAX = 50                   # Unterlagen je Marke
UNTERORDNER = "unterlagen"
ANZEIGE_MAX = 200
ANZEIGE_LEER = "Unterlage"

ARTEN = {".pdf": "pdf", ".docx": "word", ".pptx": "folien", ".txt": "text", ".md": "text",
         ".png": "bild", ".jpg": "bild", ".jpeg": "bild"}
_GLEICH = {".jpeg": ".jpg"}
_ZIP_KERN = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml"}
_ANFANG = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff"}
# Steuerzeichen C0, DEL und C1 (die Datenbank verlangt einen Anzeigenamen ohne Steuerzeichen)
_STEUER = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class Abgelehnt(Exception):
    """Datei passt nicht. `.grund` ist einer von "leer", "zu_gross", "art", "inhalt"; sonst nichts."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


class NichtAblegbar(OSError):
    """`ablegen` kann nicht ablegen. `.grund` (zugleich der ganze Text) ist einer von "keine_ablage" (Ablage nicht
    eingerichtet), "marke" (Markenname ungueltig), "name" (Dateiname passt nicht zu NAME), "ordner" (Markenordner
    oder unterlagen/ ist ein Link oder liegt woanders); nie ein Name, eine Marke oder ein Pfad."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


def _endung(name: str) -> str:
    letzter = re.split(r"[\\/]", name)[-1]
    return os.path.splitext(letzter)[1].lower()


def _zip_hat(roh: bytes, kern: str) -> bool:
    # ein kaputtes Zip kann fast jede Ausnahme werfen (struct.error, OverflowError, ...): alles ist "inhalt"
    try:
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            return kern in z.namelist()
    except Exception:  # noqa: BLE001
        return False


def _text_ok(roh: bytes) -> bool:
    if b"\x00" in roh:
        return False
    try:
        roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True


def pruefen(name: str, roh: bytes) -> tuple[str, str]:
    """(art, endung mit Punkt, normalisiert) oder Abgelehnt. Reihenfolge: leer, zu_gross, art, inhalt.
    Kein bytes/bytearray (z. B. str oder None) → gleich "inhalt"."""
    if not isinstance(roh, (bytes, bytearray)):
        raise Abgelehnt("inhalt")
    if not roh:
        raise Abgelehnt("leer")
    if len(roh) > GROESSE_MAX:
        raise Abgelehnt("zu_gross")
    endung = _endung(name) if isinstance(name, str) else ""
    if endung not in ARTEN:
        raise Abgelehnt("art")
    endung = _GLEICH.get(endung, endung)
    roh = bytes(roh)
    if endung in _ZIP_KERN:
        passt = _zip_hat(roh, _ZIP_KERN[endung])
    elif endung in _ANFANG:
        passt = roh.startswith(_ANFANG[endung])
    else:
        passt = _text_ok(roh)
    if not passt:
        raise Abgelehnt("inhalt")
    return ARTEN[endung], endung


def plattenname(roh: bytes, endung: str) -> str:
    """unt-<erste 32 Hex von sha256(inhalt)><endung>; .jpeg wird zu .jpg."""
    endung = endung.lower()
    endung = _GLEICH.get(endung, endung)
    name = "unt-" + hashlib.sha256(roh).hexdigest()[:32] + endung
    if NAME.fullmatch(name) is None:
        raise ValueError("Endung nicht erlaubt")
    return name


def anzeigename(name: str) -> str:
    """Nur der letzte Pfadteil (/ und \\), ohne Steuerzeichen, getrimmt, hoechstens 200 Zeichen; leer → "Unterlage".
    Nur eine Beschriftung, nie ein Pfad."""
    if not isinstance(name, str):
        return ANZEIGE_LEER
    letzter = re.split(r"[\\/]", name)[-1]
    sauber = _STEUER.sub("", letzter).strip()[:ANZEIGE_MAX].strip()
    return sauber or ANZEIGE_LEER


def eingerichtet() -> bool:
    return medienablage.wurzel() is not None


def ordner(mandant: str, anlegen: bool = False) -> str | None:
    """Ordner `unterlagen` der Marke, wenn es ihn gibt (mit `anlegen` wird er samt Markenordner angelegt, 0o755).
    None ohne Ablage, bei fremdem Markennamen oder wenn der Ordner (oder die Marke) ein Link ist.
    Mit `anlegen` geht ein OSError durch."""
    wurzel = medienablage.wurzel()
    if wurzel is None or not medienablage.firma_ok(mandant):
        return None
    marke = os.path.join(wurzel, mandant)
    ziel = os.path.join(marke, UNTERORDNER)
    echt = os.path.realpath(wurzel)
    if anlegen:
        os.makedirs(marke, mode=0o755, exist_ok=True)
        # erst pruefen, dann den Unterordner anlegen: nie etwas hinter einem Link anlegen
        if not _gleich(marke, os.path.join(echt, mandant)):
            return None
        os.makedirs(ziel, mode=0o755, exist_ok=True)
    if not os.path.isdir(ziel) or not _gleich(ziel, os.path.join(echt, mandant, UNTERORDNER)):
        return None
    return ziel


def _gleich(p: str, erwartet: str) -> bool:
    """`p` ist kein Link und liegt wirklich dort, wo es erwartet wird (kein Link auf dem Weg)."""
    return not os.path.islink(p) and os.path.normcase(os.path.realpath(p)) == os.path.normcase(erwartet)


def _datei(ordner_: str, name: str) -> str | None:
    """Pfad einer echten Datei direkt in `ordner_` (kein Link, nicht ausserhalb)."""
    p = os.path.join(ordner_, name)
    if os.path.islink(p) or not os.path.isfile(p):
        return None
    if os.path.dirname(os.path.realpath(p)) != os.path.realpath(ordner_):
        return None
    return p


def _name_ok(dateiname) -> bool:
    return isinstance(dateiname, str) and NAME.fullmatch(dateiname) is not None


def pfad(mandant: str, dateiname: str) -> str | None:
    if not _name_ok(dateiname):
        return None
    o = ordner(mandant)
    return _datei(o, dateiname) if o is not None else None


def ablegen(mandant: str, dateiname: str, roh: bytes) -> bool:
    """True: neu geschrieben. False NUR: eine echte Datei dieses Namens liegt schon im Ordner der Marke.
    Jeder andere Grund, nicht abzulegen, wirft NichtAblegbar (keine_ablage, marke, name, ordner); ein OSError beim
    Anlegen oder Schreiben geht durch. In beiden Faellen bleibt keine Zwischendatei liegen. Wer nach True oder
    False eine Zeile in die Datenbank schreibt, schreibt sie also nur fuer eine Datei, die wirklich daliegt."""
    if not medienablage.firma_ok(mandant):
        raise NichtAblegbar("marke")
    if not _name_ok(dateiname):
        raise NichtAblegbar("name")
    if not eingerichtet():
        raise NichtAblegbar("keine_ablage")
    o = ordner(mandant, anlegen=True)
    if o is None:
        raise NichtAblegbar("ordner")
    if _datei(o, dateiname) is not None:
        return False
    ziel = os.path.join(o, dateiname)
    # eigener Zwischenname, exklusiv angelegt: folgt keinem Link, zwei gleichzeitige Ablagen stoeren sich nicht
    zwischen = f"{ziel}.{secrets.token_hex(8)}.teil"
    try:
        fd = os.open(zwischen, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        os.chmod(zwischen, 0o644)
        os.replace(zwischen, ziel)
    except OSError:
        try:
            os.remove(zwischen)
        except OSError:
            pass
        raise
    return True


def entfernen(mandant: str, dateiname: str) -> bool:
    """True NUR, wenn die Ablage eingerichtet ist und die Datei danach sicher weg ist: jetzt entfernt, oder sie
    fehlte schon (auch wenn es Markenordner oder unterlagen/ gar nicht gibt). False, wenn die Ablage nicht
    eingerichtet ist (dann ist nichts bekannt, die Datei kann noch daliegen), bei ungueltiger Marke oder ungueltigem
    Dateinamen, wenn an der Stelle etwas anderes als eine echte Datei liegt (Link, Ordner; bleibt unberuehrt), wenn
    Markenordner oder unterlagen/ ein Link sind oder woanders liegen, oder bei OSError. Nie eine Ausnahme.
    Der Aufrufer loescht die Datenbankzeile nur nach True."""
    if not eingerichtet() or not medienablage.firma_ok(mandant) or not _name_ok(dateiname):
        return False
    o = ordner(mandant)
    if o is None:
        return _fehlt_ganz(mandant)
    try:
        p = os.path.join(o, dateiname)
        if not os.path.lexists(p):
            return True
        echt = _datei(o, dateiname)
        if echt is None:
            return False
        os.remove(echt)
        return True
    except OSError as f:
        log.warning("Unterlagen: Datei nicht entfernt (%s)", type(f).__name__)
        return False


def _fehlt_ganz(mandant: str) -> bool:
    """Kein Ordner unterlagen/ (oder gar kein Markenordner) da, und auch kein Link an dessen Stelle."""
    wurzel = medienablage.wurzel()
    if wurzel is None:
        return False
    marke = os.path.join(wurzel, mandant)
    if not os.path.lexists(marke):
        return True
    if os.path.islink(marke) or not os.path.isdir(marke):
        return False
    return not os.path.lexists(os.path.join(marke, UNTERORDNER))


def alles_entfernen(mandant: str) -> int:
    """Alle echten Dateien direkt im Ordner `unterlagen` der Marke entfernen, danach den Ordner, wenn er leer ist.
    Folgt keinem Link, laesst den Markenordner und seine uebrigen Dateien stehen. Gibt die Zahl entfernter Dateien
    zurueck; nie eine Ausnahme."""
    try:
        o = ordner(mandant)
    except OSError as f:
        log.warning("Unterlagen: Ordner nicht lesbar (%s)", type(f).__name__)
        return 0
    if o is None:
        return 0
    zahl = 0
    try:
        eintraege = list(os.scandir(o))
    except OSError as f:
        log.warning("Unterlagen: Ordner nicht lesbar (%s)", type(f).__name__)
        return 0
    for e in eintraege:
        try:
            if e.is_symlink() or not e.is_file(follow_symlinks=False):
                continue
            os.remove(e.path)
            zahl += 1
        except OSError as f:
            log.warning("Unterlagen: Datei nicht entfernt (%s)", type(f).__name__)
    try:
        if not os.listdir(o):
            os.rmdir(o)
    except OSError as f:
        log.warning("Unterlagen: Ordner nicht entfernt (%s)", type(f).__name__)
    return zahl

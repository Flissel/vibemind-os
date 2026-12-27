"""Einmalig: in den vorhandenen Video-Notizen die nackte Adresse durch den Link ``[Video ansehen](...)`` ersetzen.

Seit dem 27.12.2026 schreibt ``video_rueckweg.notiz_text`` den Link selbst; die Notizen von davor tragen noch die Zeile
``Ansehen: https://...``. Dieses Skript aendert in ``<Ordner>/<Name> \u2013 Video.md`` genau diese eine Zeile und sonst
kein Byte. Nur Standardbibliothek, kein Netz, keine Datenbank, damit es an der Zentrale ohne Umgebung laeuft:

    python3 video_notizen_umstellen.py <Ordner Konzepte>                         # Probe: zaehlt nur
    python3 video_notizen_umstellen.py <Ordner Konzepte> --sicherung <Ordner>    # sichert, dann schreibt

Geschrieben wird nur mit ``--sicherung`` (neuer oder leerer Ordner): erst liegen alle betroffenen Notizen als Kopie
dort, dann wird jede atomar ersetzt. Zurueck: die Kopien wieder in den Ordner legen. Ein zweiter Lauf aendert nichts.
Ausgabe nur Zahlen, keine Namen und keine Adressen.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ENDUNG = " \u2013 Video.md"
GROESSE_MAX = 64 * 1024
_ZEILE = re.compile(rb"^Ansehen: (https?://[^\s()\[\]<>]{1,480}/oberflaeche/werkbank/[A-Za-z0-9-]{1,64})(?=\r?$)", re.M)
_LINK = re.compile(rb"^\[Video ansehen\]\(", re.M)


def umstellen(inhalt: bytes) -> bytes | None:
    """Neuer Inhalt, oder None, wenn es nichts zu tun gibt (kein, mehrere oder fremde Zeilen, schon umgestellt)."""
    if len(_ZEILE.findall(inhalt)) != 1 or _LINK.search(inhalt):
        return None
    return _ZEILE.sub(lambda m: b"[Video ansehen](" + m.group(1) + b")", inhalt)


def _schreiben(datei: Path, inhalt: bytes) -> None:
    """Atomar im selben Ordner, mit den Rechten der alten Datei. Die Temp-Datei ist versteckt und keine .md-Datei."""
    fd, temp = tempfile.mkstemp(prefix=".umstellen-", suffix=".tmp", dir=datei.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(inhalt)
            f.flush()
            os.fsync(f.fileno())
        shutil.copymode(datei, temp)
        os.replace(temp, datei)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def lauf(ordner: Path, sicherung: Path | None) -> dict[str, int]:
    """Zaehlt (ohne ``sicherung``) oder stellt um. Verknuepfungen, Unterordner und zu grosse Dateien bleiben liegen."""
    zahlen = {"notizen": 0, "umzustellen": 0, "umgestellt": 0, "inzwischen_anders": 0}
    faellig: list[tuple[Path, bytes, bytes]] = []
    for datei in sorted(ordner.iterdir()):
        if not datei.name.endswith(ENDUNG) or datei.name.startswith(".") or datei.is_symlink() or not datei.is_file():
            continue
        zahlen["notizen"] += 1
        if datei.stat().st_size > GROESSE_MAX:
            continue
        alt = datei.read_bytes()
        neu = umstellen(alt)
        if neu is not None:
            faellig.append((datei, alt, neu))
    zahlen["umzustellen"] = len(faellig)
    if sicherung is None or not faellig:
        return zahlen
    sicherung.mkdir(parents=True, exist_ok=True)
    if any(sicherung.iterdir()):
        raise SystemExit("Sicherungsordner ist nicht leer, nichts geaendert.")
    for datei, _alt, _neu in faellig:
        shutil.copy2(datei, sicherung / datei.name)
    for datei, alt, neu in faellig:
        if datei.read_bytes() != alt:                       # der Bote oder jemand anderes war schneller
            zahlen["inzwischen_anders"] += 1
            continue
        _schreiben(datei, neu)
        zahlen["umgestellt"] += 1
    return zahlen


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Video-Notizen: nackte Adresse durch den Link ersetzen")
    p.add_argument("ordner", type=Path)
    p.add_argument("--sicherung", type=Path, default=None)
    a = p.parse_args(argv)
    if not a.ordner.is_dir():
        raise SystemExit("Ordner nicht gefunden.")
    print(lauf(a.ordner, a.sicherung))
    return 0


if __name__ == "__main__":
    sys.exit(main())

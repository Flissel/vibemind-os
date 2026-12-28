"""Zahlen-Tafel: holt die Aufrufe eigener YouTube-Videos und schreibt sie in eine Seite. Ohne Modell, ohne Browser.

Eigener Dienst (compose: rowboat-zahlen) im Abbild der Vorbilder-Suche, weil beide denselben Zugang zu YouTube nutzen.

``/daten/liste.json``   vom Betreiber: ``{"titel": "...", "videos": [{"id": "<11 Zeichen>", "name": "..."}]}``;
                        wird bei jedem Lauf neu gelesen
``/daten/verlauf.json`` letzter Stand je Video und ein Wert je Tag; gehoert diesem Dienst
``/seite/index.md``     die Seite; sie wird bei jedem Lauf ganz neu geschrieben

Eine Stoerung aendert nie eine Zahl, sie steht als Hinweis ueber der Tabelle. Angaben von YouTube duerfen hoechstens
30 Tage alt werden; was aelter ist, faellt bei jedem Lauf weg, auch wenn der Abruf scheitert.
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence
from zoneinfo import ZoneInfo

from vorbilder_ablage import ersetzen, utc, zeitpunkt
from vorbilder_youtube import Video, YouTube, YouTubeFehler

LOG = logging.getLogger("zahlen")
ZEITZONE = ZoneInfo("Europe/Berlin")
ABSTAND_VORGABE_S = 3600
ABSTAND_GRENZEN_S = (300, 86400)
HOECHSTALTER = timedelta(days=30)
TAGE_AUF_DER_SEITE = 5
PULS = Path("/tmp/puls")
_KENNUNG = re.compile(r"[A-Za-z0-9_-]{11}")


class ListeFehler(Exception):
    """``liste.json`` fehlt oder ist unbrauchbar; die Seite bleibt dann, wie sie ist."""


class Quelle(Protocol):
    def einzelheiten(self, ids: list[str]) -> Mapping[str, Video]: ...


@dataclass(frozen=True)
class Eintrag:
    id: str
    name: str


@dataclass
class Stand:
    zeit: str                    # letzter gelungener Abruf, UTC mit Z
    aufrufe: int
    likes: int | None
    kommentare: int | None
    delta: int | None            # gegen den Abruf davor
    tage: dict[str, int]         # Tag (deutsche Zeit) -> letzter Wert des Tages


# --- Lauf -----------------------------------------------------------------------------------------------------

def lauf(daten: Path, seite: Path, youtube: Quelle | None, jetzt: datetime) -> bool:
    """Ein Abruf samt Seite; falsch, wenn YouTube keine Antwort gab. Wirft ``ListeFehler`` vor jedem Schreiben."""
    titel, videos = liste_lesen(daten / "liste.json")
    alle = _verlauf_lesen(daten / "verlauf.json")
    staende = {v.id: s for v in videos if (s := _ohne_altes(alle.get(v.id), jetzt)) is not None}
    fehler, ohne_zahl = "", []
    if youtube is None:
        fehler = "Der YouTube-Schlüssel ist nicht eingerichtet."
    else:
        try:
            antworten = youtube.einzelheiten([v.id for v in videos])
        except YouTubeFehler as e:
            fehler = e.satz
        else:
            for v in videos:
                antwort = antworten.get(v.id)
                if antwort is None or antwort.aufrufe is None:
                    ohne_zahl.append(v.name)
                else:
                    staende[v.id] = _neuer_stand(staende.get(v.id), antwort, antwort.aufrufe, jetzt)
    roh = json.dumps({"videos": {k: vars(s) for k, s in staende.items()}}, ensure_ascii=False, indent=1)
    ersetzen(daten / "verlauf.json", roh.encode("utf-8"), 0o600)
    text = seite_bauen(titel, videos, staende, fehler, ohne_zahl, jetzt)
    ersetzen(seite / "index.md", text.encode("utf-8"), 0o644)
    return not fehler


def _neuer_stand(alt: Stand | None, antwort: Video, aufrufe: int, jetzt: datetime) -> Stand:
    tage = dict(alt.tage) if alt else {}
    tage[_tag(jetzt)] = aufrufe
    return Stand(zeit=utc(jetzt), aufrufe=aufrufe, likes=antwort.likes, kommentare=antwort.kommentare,
                 delta=aufrufe - alt.aufrufe if alt else None, tage=tage)


def _ohne_altes(stand: Stand | None, jetzt: datetime) -> Stand | None:
    if stand is None or jetzt - zeitpunkt(stand.zeit) > HOECHSTALTER:
        return None
    grenze = _tag(jetzt - HOECHSTALTER + timedelta(days=1))
    stand.tage = {t: n for t, n in stand.tage.items() if t >= grenze}
    return stand


def _tag(zeit: datetime) -> str:
    return zeit.astimezone(ZEITZONE).strftime("%Y-%m-%d")


# --- Seite ----------------------------------------------------------------------------------------------------

def seite_bauen(titel: str, videos: Sequence[Eintrag], staende: Mapping[str, Stand], fehler: str,
                ohne_zahl: Sequence[str], jetzt: datetime) -> str:
    zeilen = [f"# {_md(titel)}", ""]
    if fehler:
        zeilen += [f"⚠ {_uhr(jetzt)}: {fehler} Die Zahlen unten sind vom letzten gelungenen Abruf.", ""]
    if ohne_zahl:
        zeilen += [f"⚠ YouTube liefert gerade keine Zahl für: {', '.join(_md(n) for n in ohne_zahl)}.", ""]
    zeilen += ["| Video | Aufrufe aktuell | Delta seit letztem Lauf | Zeitstempel |", "|---|---:|---:|---|"]
    likes, verlauf = [], []
    for v in videos:
        name, stand = _md(v.name), staende.get(v.id)
        verweis = f"[{name}](https://www.youtube.com/watch?v={v.id})"
        if stand is None:
            zeilen.append(f"| {verweis} | – | – | – |")
            continue
        # Ohne neue Zahl gehoert das Delta zu einem frueheren Lauf, nicht zum letzten.
        delta = "–" if stand.delta is None or stand.zeit != utc(jetzt) else f"{stand.delta:+d}"
        zeilen.append(f"| {verweis} | {_zahl(stand.aufrufe)} | {delta} | {_uhr(zeitpunkt(stand.zeit))} |")
        likes.append(f"- {name}: {_zahl(stand.likes)} Likes, {_zahl(stand.kommentare)} Kommentare")
        werte = sorted(stand.tage.items())[-TAGE_AUF_DER_SEITE:]
        verlauf.append(f"- {name}: " + " → ".join(f"{_zahl(n)} ({t[8:]}.{t[5:7]}.)" for t, n in werte))
    if likes:
        zeilen += ["", "## Likes und Kommentare", "", *likes, "", "## Verlauf (letzter Wert je Tag)", "", *verlauf]
    zeilen += ["", "Die Zahlen kommen direkt von YouTube und werden automatisch erneuert. Zeiten in deutscher Zeit."]
    return "\n".join(zeilen) + "\n"


def _md(text: str) -> str:
    return re.sub(r"([\\|\[\]<>`*_#])", r"\\\1", " ".join(text.split()))


def _zahl(wert: int | None) -> str:
    return "–" if wert is None else f"{wert:,}".replace(",", ".")


def _uhr(zeit: datetime) -> str:
    return zeit.astimezone(ZEITZONE).strftime("%d.%m.%Y %H:%M")


# --- Dateien --------------------------------------------------------------------------------------------------

def liste_lesen(datei: Path) -> tuple[str, list[Eintrag]]:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
        titel = daten["titel"]
        videos = [Eintrag(id=v["id"], name=v["name"]) for v in daten["videos"]]
        texte = [titel, *(t for v in videos for t in (v.id, v.name))]
        gilt = (all(isinstance(t, str) and t.strip() for t in texte) and all(_KENNUNG.fullmatch(v.id) for v in videos)
                and 0 < len({v.id for v in videos}) == len(videos))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ListeFehler(f"liste.json ist nicht lesbar ({type(e).__name__})") from None
    if not gilt:
        raise ListeFehler("liste.json braucht einen Titel und Videos mit eindeutiger Kennung und Namen")
    return titel, videos


def _verlauf_lesen(datei: Path) -> dict[str, Stand]:
    """Ein beschaedigter Verlauf wird beiseitegelegt; die Tafel beginnt dann neu, statt auszufallen."""
    try:
        roh = datei.read_bytes()
    except FileNotFoundError:
        return {}
    try:
        return {k: _stand(v) for k, v in json.loads(roh)["videos"].items()}
    except (ValueError, KeyError, TypeError, AttributeError):
        LOG.warning("verlauf.json ist beschaedigt und liegt jetzt als verlauf.json.beschaedigt daneben")
        os.replace(datei, f"{datei}.beschaedigt")
        return {}


def _stand(daten: Any) -> Stand:
    stand = Stand(**daten)
    zeitpunkt(stand.zeit)
    zahlen = [stand.aufrufe, *stand.tage.values(),
              *(n for n in (stand.likes, stand.kommentare, stand.delta) if n is not None)]
    if not all(type(n) is int for n in zahlen):
        raise ValueError("keine Zahl")
    for tag in stand.tage:
        datetime.strptime(tag, "%Y-%m-%d")
    return stand


# --- Dienst ---------------------------------------------------------------------------------------------------

def schleife(einmal: Callable[[], object], abstand_s: float, ende: threading.Event, puls: Path) -> None:
    """Sofort und dann im Abstand; ein Fehler beendet nie die Schleife. ``puls`` zeigt, dass sie lebt."""
    while not ende.is_set():
        try:
            einmal()
        except ListeFehler as e:
            LOG.error("%s", e)
        except Exception as e:  # noqa: BLE001 - nur die Art: Meldungen koennen Pfade oder Inhalte nennen
            LOG.error("Lauf gescheitert: %s", type(e).__name__)
        puls.touch()
        ende.wait(abstand_s)


def gesund(puls: Path, abstand_s: float) -> bool:
    try:
        return time.time() - puls.stat().st_mtime < 2 * abstand_s
    except OSError:
        return False


def abstand_aus(umgebung: Mapping[str, str]) -> int:
    wert = umgebung.get("ZAHLEN_ABSTAND_S", "").strip()
    unten, oben = ABSTAND_GRENZEN_S
    return int(wert) if wert.isdecimal() and unten <= int(wert) <= oben else ABSTAND_VORGABE_S


def main() -> int:
    abstand = abstand_aus(os.environ)
    if sys.argv[1:] == ["--gesund"]:
        return 0 if gesund(PULS, abstand) else 1
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    schluessel = Path(os.environ["YOUTUBE_SCHLUESSEL_DATEI"]).read_text(encoding="utf-8").strip()
    youtube = YouTube(schluessel) if schluessel else None
    daten, seite = Path(os.environ["DATEN_ORDNER"]), Path(os.environ["SEITE_ORDNER"])
    ende = threading.Event()
    for zeichen in (signal.SIGTERM, signal.SIGINT):
        signal.signal(zeichen, lambda *_: ende.set())

    def einmal() -> None:
        gelungen = lauf(daten, seite, youtube, datetime.now(timezone.utc))
        LOG.info("Seite geschrieben, Abruf %s", "gelungen" if gelungen else "gescheitert")

    LOG.info("Zahlen-Tafel gestartet, alle %s s, Schluessel eingerichtet: %s", abstand, "ja" if youtube else "nein")
    schleife(einmal, abstand, ende, PULS)
    return 0


if __name__ == "__main__":
    sys.exit(main())

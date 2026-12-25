"""Katalog der Vorbild-Videos: Eintraege anlegen, lesen und auflisten.

Ein Eintrag ist ein Ordner ``<Ablage>/katalog/<kuerzel>/`` mit genau einem Video (``video<endung>`` oder einer vom
Betreiber hingelegten Datei mit erlaubter Endung), ``bilder/`` und ``quelle.json``. Gemessen wird hier nichts.

Aus dem Netz wird nichts geladen: ``aus_adresse`` ruft nur einen ``Holer``; der einzige hier vorhandene,
``KeinDownload``, lehnt immer ab. Dateinamen und Adressen sind fremde Eingabe. Sie stehen nur in ``quelle.json`` in der
Ablage, nie in einem Fehlersatz. Eine hingelegte Datei wird nie umbenannt oder verschoben.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from datetime import date
from pathlib import Path
from typing import Callable, Protocol

from spaces.video.regie.skills.ablage import ablage, katalog_ordner
from spaces.video.regie.skills.grenzen import FORMATE, KUERZEL, KUERZEL_VORSATZ

ENDUNGEN = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
ABLEHNUNG = ("Holen aus einer Adresse ist nicht eingerichtet: jeder Download braucht das Ja des Betreibers. "
             "Lege die Datei in den Eingang.")
QUELLE = "quelle.json"
BILDER = "bilder"
QUELLE_MAX_BYTES = 256 * 1024
NUMMER_MAX = 999
ARTEN = ("datei", "adresse", "hingelegt")
REIHENFOLGE = ("kuerzel", "format", "herkunft", "geholt_am", "rechte", "auswertung", "laura", "fehler")
_TEIL = "video.teil"                  # halbe Kopie; die Endung ist keine Video-Endung
TEIL = _TEIL
_VORSATZ = re.compile(r"\.holen-(?:[a-z]{1,20}-)?")   # Wegwerf-Ordner beim Holen, je Aufrufer eigener Vorsatz
_BLOCK = 1024 * 1024
_VERSUCHE = 20
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class KatalogFehler(ValueError):
    """Ein Katalog-Schritt geht nicht; der Text ist ein Satz ohne Dateinamen und Adressen."""


class HolenAbgelehnt(KatalogFehler):
    """Holen aus einer Adresse ist nicht erlaubt."""


class Holer(Protocol):
    def holen(self, adresse: str, ziel_ordner: Path) -> Path:
        """Legt eine Datei in ``ziel_ordner`` und gibt ihren Pfad zurueck."""
        ...


class KeinDownload:
    """Der einzige Holer: lehnt immer ab, bis der Betreiber etwas anderes entscheidet."""

    def holen(self, adresse: str, ziel_ordner: Path) -> Path:
        raise HolenAbgelehnt(ABLEHNUNG)


# --- Pruefungen ------------------------------------------------------------------------------


def _wurzel(wurzel: Path | None) -> Path:
    try:
        gefunden = ablage() if wurzel is None else Path(wurzel)
        if gefunden is not None and gefunden.is_dir():
            return gefunden
    except (OSError, ValueError):
        pass
    raise KatalogFehler("keine Ablage")


def _rechte(rechte: object) -> str:
    if not isinstance(rechte, str) or not rechte.strip():
        raise KatalogFehler("Rechte fehlen: ohne einen Satz zu den Rechten am Video entsteht kein Eintrag.")
    return rechte.strip()


def _vorsatz(format: object) -> str:
    if not isinstance(format, str) or format not in KUERZEL_VORSATZ:
        raise KatalogFehler(f"Unbekanntes Format, erlaubt sind {', '.join(FORMATE)}.")
    return KUERZEL_VORSATZ[format]


def _name(ordner: Path) -> str:
    """Ordnername fuer einen Satz: das Kuerzel, sonst nur ``Ordner``."""
    return ordner.name if KUERZEL.fullmatch(ordner.name) else "Ordner"


def _echter_ordner(ordner: Path) -> bool:
    """Ein Ordner, der selbst keine Verknuepfung ist."""
    try:
        return (ordner.is_dir() and not ordner.is_symlink()
                and ordner.resolve() == ordner.parent.resolve() / ordner.name)
    except (OSError, ValueError):
        return False


def _eintrag_ordner(ordner: Path) -> bool:
    """Ein echter Ordner mit Kuerzel-Namen direkt im Katalog."""
    return (bool(KUERZEL.fullmatch(ordner.name)) and ordner.parent == katalog_ordner(ordner.parent.parent)
            and _echter_ordner(ordner))


def _quelldatei(datei: Path) -> str:
    """Endung der zu uebernehmenden Datei, klein geschrieben; nur eine echte, nicht leere Datei."""
    endung = datei.suffix.lower()
    if endung not in ENDUNGEN:
        raise KatalogFehler(f"Endung nicht erlaubt, erlaubt sind {', '.join(ENDUNGEN)}.")
    try:
        if datei.is_symlink():
            raise KatalogFehler("Die Datei ist eine Verknüpfung, übernommen werden nur echte Dateien.")
        if not datei.is_file():
            raise KatalogFehler("Die Datei fehlt oder ist keine Datei.")
        if datei.stat().st_size == 0:
            raise KatalogFehler("Die Datei ist leer.")
    except OSError as ausnahme:
        raise KatalogFehler(f"Die Datei ist nicht lesbar ({type(ausnahme).__name__}).") from None
    return endung


def _form_fehler(quelle: object, kuerzel: str) -> str | None:
    """Was an der Form von ``quelle.json`` nicht stimmt, oder ``None``."""
    if not isinstance(quelle, dict):
        return "ist kein Objekt."
    if not all(isinstance(schluessel, str) for schluessel in quelle):
        return "hat Schlüssel, die kein Text sind."
    if quelle.get("kuerzel") != kuerzel:
        return "kuerzel passt nicht zum Ordner."
    format = quelle.get("format")
    if not (isinstance(format, str) and format in KUERZEL_VORSATZ
            and kuerzel.startswith(KUERZEL_VORSATZ[format] + "-")):
        return "format fehlt oder passt nicht zum Kürzel."
    herkunft = quelle.get("herkunft")
    if not isinstance(herkunft, dict) or herkunft.get("art") not in ARTEN:
        return f"herkunft braucht art, eine von {', '.join(ARTEN)}."
    feld = "adresse" if herkunft["art"] == "adresse" else "name"
    if not _text(herkunft.get(feld)):
        return f"herkunft {herkunft['art']} braucht {feld}."
    if not _datum(quelle.get("geholt_am")):
        return "geholt_am ist kein gültiges Datum JJJJ-MM-TT."
    for feld in ("rechte", "auswertung"):
        if not _text(quelle.get(feld)):
            return f"{feld} fehlt oder ist leer."
    return None


def _text(wert: object) -> bool:
    return isinstance(wert, str) and bool(wert.strip())


def _datum(wert: object) -> bool:
    if not isinstance(wert, str) or not _DATUM.fullmatch(wert):
        return False
    try:
        date.fromisoformat(wert)
    except ValueError:
        return False
    return True


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


# --- Kuerzel und Anlegen ---------------------------------------------------------------------


def naechstes_kuerzel(katalog: Path, format: str) -> str:
    """Hoechste Nummer aller Kuerzel mit dem Vorsatz des Formats plus eins; auch leere Ordner zaehlen, und Namen
    zaehlen ohne Gross und Klein (``ERKLAER-003`` belegt auf Windows auch ``erklaer-003``)."""
    vorsatz = _vorsatz(format)
    try:
        namen = [eintrag.name.lower() for eintrag in katalog.iterdir()] if katalog.is_dir() else []
    except OSError as ausnahme:
        raise KatalogFehler(f"Katalog nicht lesbar ({type(ausnahme).__name__}).") from None
    hoechste = max((int(name[-3:]) for name in namen
                    if KUERZEL.fullmatch(name) and name.startswith(vorsatz + "-")), default=0)
    if hoechste >= NUMMER_MAX:
        raise KatalogFehler(f"Für {vorsatz} sind alle Nummern bis {NUMMER_MAX} vergeben.")
    return f"{vorsatz}-{hoechste + 1:03d}"


def _ordner_anlegen(katalog: Path, format: str) -> Path:
    """Neuen Eintrag-Ordner anlegen; wer zugleich anlegt, bekommt die naechste Nummer."""
    try:
        katalog.mkdir(parents=True, exist_ok=True)
    except OSError as ausnahme:
        raise KatalogFehler(f"Katalog nicht anlegbar ({type(ausnahme).__name__}).") from None
    for _ in range(_VERSUCHE):
        ordner = katalog / naechstes_kuerzel(katalog, format)
        try:
            ordner.mkdir(exist_ok=False)
        except FileExistsError:
            continue
        except OSError as ausnahme:
            raise KatalogFehler(f"Eintrag nicht anlegbar ({type(ausnahme).__name__}).") from None
        return ordner
    raise KatalogFehler("Kein freies Kürzel gefunden, der Katalog ändert sich gerade.")


def _anlegen(datei: Path, endung: str, herkunft: dict, *, rechte: str, format: str, wurzel: Path,
             heute: date | None, angelegt: Callable[[Path], None] | None = None) -> Path:
    """Kopiert ``datei`` in einen neuen Eintrag. Geht etwas schief, verschwindet der neue Ordner wieder.
    ``angelegt`` erfaehrt den Ordner, bevor die erste Byte kopiert ist (damit ein Aufrufer ihn nach einem Absturz
    wiederfindet); wirft er, wird nichts kopiert."""
    ordner = _ordner_anlegen(katalog_ordner(wurzel), format)
    try:
        if angelegt is not None:
            angelegt(ordner)
        teil = ordner / _TEIL
        with datei.open("rb") as quelle, teil.open("xb") as ziel:
            shutil.copyfileobj(quelle, ziel, _BLOCK)
            ziel.flush()
            os.fsync(ziel.fileno())
        os.replace(teil, ordner / f"video{endung}")
        (ordner / BILDER).mkdir()
        quelle_schreiben(ordner, _neue_quelle(ordner.name, format, herkunft, rechte, heute))
    except BaseException as ausnahme:
        shutil.rmtree(ordner, ignore_errors=True)
        if isinstance(ausnahme, OSError):
            raise KatalogFehler(f"{ordner.name}: Video nicht übernommen ({type(ausnahme).__name__}).") from None
        raise
    return ordner


def _neue_quelle(kuerzel: str, format: str, herkunft: dict, rechte: str, heute: date | None) -> dict:
    return {"kuerzel": kuerzel, "format": format, "herkunft": herkunft,
            "geholt_am": (heute or date.today()).isoformat(), "rechte": rechte, "auswertung": "offen"}


def aus_datei(datei: Path, *, rechte: str, format: str = "erklaervideo", wurzel: Path | None = None,
              heute: date | None = None) -> Path:
    """Kopiert eine Datei (meist aus dem Eingang) als ``video<endung>`` in einen neuen Eintrag; das Original bleibt."""
    rechte = _rechte(rechte)
    _vorsatz(format)
    wurzel = _wurzel(wurzel)
    datei = Path(datei)
    endung = _quelldatei(datei)
    return _anlegen(datei, endung, {"art": "datei", "name": datei.name}, rechte=rechte, format=format,
                    wurzel=wurzel, heute=heute)


def aus_adresse(adresse: str, *, rechte: str, format: str = "erklaervideo", holer: Holer | None = None,
                wurzel: Path | None = None, heute: date | None = None,
                angelegt: Callable[[Path], None] | None = None, vorsatz: str = ".holen-") -> Path:
    """Laesst den Holer in einen Wegwerf-Ordner im Katalog holen und uebernimmt die Datei. Ohne eigenen Holer lehnt
    ``KeinDownload`` ab; wirft der Holer, bleibt keine Spur. ``vorsatz`` benennt den Wegwerf-Ordner
    (``.holen-`` oder ``.holen-<wort>-``), ``angelegt`` siehe ``_anlegen``."""
    if not isinstance(vorsatz, str) or not _VORSATZ.fullmatch(vorsatz):
        raise KatalogFehler("Der Vorsatz des Wegwerf-Ordners hat nicht die erlaubte Form.")
    rechte = _rechte(rechte)
    _vorsatz(format)
    if not _text(adresse):
        raise KatalogFehler("Adresse fehlt.")
    wurzel = _wurzel(wurzel)
    holer = KeinDownload() if holer is None else holer
    katalog = katalog_ordner(wurzel)
    try:
        katalog.mkdir(parents=True, exist_ok=True)
    except OSError as ausnahme:
        raise KatalogFehler(f"Katalog nicht anlegbar ({type(ausnahme).__name__}).") from None
    with tempfile.TemporaryDirectory(dir=katalog, prefix=vorsatz) as wegwerf:
        ziel = Path(wegwerf)
        datei = Path(holer.holen(adresse, ziel))
        try:
            drin = datei.resolve().is_relative_to(ziel.resolve())
        except (OSError, ValueError):
            drin = False
        if not drin:
            raise KatalogFehler("Der Holer hat keine Datei in den Zielordner gelegt.")
        endung = _quelldatei(datei)
        return _anlegen(datei, endung, {"art": "adresse", "adresse": adresse}, rechte=rechte, format=format,
                        wurzel=wurzel, heute=heute, angelegt=angelegt)


# --- Lesen und Schreiben ---------------------------------------------------------------------


def eintrag_lesen(ordner: Path) -> dict:
    """``quelle.json`` eines Eintrags, geprueft. Gelesen wird nur eine echte Datei bis ``QUELLE_MAX_BYTES``."""
    ordner = Path(ordner)
    name = _name(ordner)
    if not _echter_ordner(ordner):
        raise KatalogFehler(f"{name}: fehlt, ist kein Ordner oder eine Verknüpfung.")
    pfad = ordner / QUELLE
    try:
        if not os.path.lexists(pfad):
            raise KatalogFehler(f"{name}: quelle.json fehlt; ein hingelegtes Video wird mit hingelegt_annehmen "
                                "zum Eintrag.")
        if pfad.is_symlink() or pfad.resolve() != ordner.resolve() / QUELLE:
            raise KatalogFehler(f"{name}: quelle.json ist eine Verknüpfung, gelesen werden nur echte Dateien.")
        if not pfad.is_file():
            raise KatalogFehler(f"{name}: quelle.json ist keine Datei.")
        with pfad.open("rb") as strom:
            daten = strom.read(QUELLE_MAX_BYTES + 1)
    except OSError as ausnahme:
        raise KatalogFehler(f"{name}: quelle.json nicht lesbar ({type(ausnahme).__name__}).") from None
    if len(daten) > QUELLE_MAX_BYTES:
        raise KatalogFehler(f"{name}: quelle.json ist größer als {QUELLE_MAX_BYTES} Bytes.")
    try:
        quelle = json.loads(daten.decode("utf-8-sig"), parse_constant=_keine_konstante)
    except UnicodeDecodeError:
        raise KatalogFehler(f"{name}: quelle.json ist kein gültiges UTF-8.") from None
    except (ValueError, RecursionError):
        raise KatalogFehler(f"{name}: quelle.json ist kein gültiges JSON.") from None
    fehler = _form_fehler(quelle, ordner.name)
    if fehler:
        raise KatalogFehler(f"{name}: quelle.json {fehler}")
    return quelle


def quelle_schreiben(ordner: Path, quelle: dict) -> None:
    """Schreibt ``quelle.json`` atomar (Wegwerf-Datei, dann ersetzen), nur in einen Eintrag-Ordner im Katalog."""
    ordner = Path(ordner)
    if not _eintrag_ordner(ordner):
        raise KatalogFehler("Geschrieben wird nur in einen echten Ordner eines Katalog-Eintrags.")
    fehler = _form_fehler(quelle, ordner.name)
    if fehler:
        raise KatalogFehler(f"{ordner.name}: quelle.json {fehler}")
    geordnet = {k: quelle[k] for k in REIHENFOLGE if k in quelle}
    geordnet.update({k: quelle[k] for k in sorted(quelle) if k not in geordnet})
    try:
        daten = (json.dumps(geordnet, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise KatalogFehler(f"{ordner.name}: quelle.json lässt sich nicht als JSON schreiben.") from None
    if len(daten) > QUELLE_MAX_BYTES:
        raise KatalogFehler(f"{ordner.name}: quelle.json würde größer als {QUELLE_MAX_BYTES} Bytes.")
    try:
        nummer, wegwerf = tempfile.mkstemp(dir=ordner, prefix=".quelle-", suffix=".tmp")
    except OSError as ausnahme:
        raise KatalogFehler(f"{ordner.name}: quelle.json nicht schreibbar ({type(ausnahme).__name__}).") from None
    try:
        with os.fdopen(nummer, "wb") as strom:
            strom.write(daten)
            strom.flush()
            os.fsync(strom.fileno())
        os.replace(wegwerf, ordner / QUELLE)
    except BaseException as ausnahme:
        try:
            os.unlink(wegwerf)
        except OSError:
            pass
        if isinstance(ausnahme, OSError):
            raise KatalogFehler(f"{ordner.name}: quelle.json nicht schreibbar ({type(ausnahme).__name__}).") from None
        raise


def _videos(ordner: Path) -> list[Path]:
    """Echte, nicht leere Dateien mit erlaubter Endung direkt im Ordner, nach Name sortiert."""
    try:
        kandidaten = sorted(ordner.iterdir())
    except OSError as ausnahme:
        raise KatalogFehler(f"{_name(ordner)}: nicht lesbar ({type(ausnahme).__name__}).") from None
    videos: list[Path] = []
    for kandidat in kandidaten:
        if kandidat.suffix.lower() not in ENDUNGEN:
            continue
        try:
            if not kandidat.is_symlink() and kandidat.is_file() and kandidat.stat().st_size > 0:
                videos.append(kandidat)
        except OSError:
            continue
    return videos


def video_datei(ordner: Path) -> Path:
    """``video<endung>``, sonst die eine Datei mit erlaubter Endung direkt im Ordner. Nichts wird umbenannt."""
    ordner = Path(ordner)
    name = _name(ordner)
    if not _echter_ordner(ordner):
        raise KatalogFehler(f"{name}: fehlt, ist kein Ordner oder eine Verknüpfung.")
    videos = _videos(ordner)
    eigene = [video for video in videos if video.name == "video" + video.suffix.lower()]
    auswahl = eigene or videos
    if not auswahl:
        raise KatalogFehler(f"{name}: kein Video im Ordner, erlaubt sind {', '.join(ENDUNGEN)}.")
    if len(auswahl) > 1:
        raise KatalogFehler(f"{name}: mehr als ein Video im Ordner, es darf nur eines dort liegen.")
    return auswahl[0]


# --- Liste und hingelegte Videos -------------------------------------------------------------


def _stand(ordner: Path) -> dict:
    kuerzel = ordner.name
    if not _echter_ordner(ordner):
        return {"kuerzel": kuerzel, "stand": "kaputt", "video": False}
    try:
        video = bool(_videos(ordner))
    except KatalogFehler:
        video = False
    if not os.path.lexists(ordner / QUELLE):
        return {"kuerzel": kuerzel, "stand": "ohne quelle" if video else "leer", "video": video}
    try:
        stand = eintrag_lesen(ordner)["auswertung"]
    except KatalogFehler:
        stand = "kaputt"
    return {"kuerzel": kuerzel, "stand": stand, "video": video}


def eintraege(wurzel: Path | None = None) -> list[dict]:
    """Alle Ordner im Katalog mit Kuerzel-Namen, nach Name sortiert: ``{"kuerzel", "stand", "video"}``.

    ``stand`` ist ``leer`` (kein Video, keine quelle.json), ``ohne quelle`` (Video, keine quelle.json), ``kaputt``
    (quelle.json nicht lesbar, falsche Form, oder der Ordner ist eine Verknuepfung), sonst ``auswertung``. ``video``
    heisst: mindestens eine Datei mit erlaubter Endung liegt im Ordner. Ein einzelner Ordner fuehrt nie zum Fehler.
    """
    katalog = katalog_ordner(_wurzel(wurzel))
    try:
        namen = sorted(e.name for e in katalog.iterdir() if KUERZEL.fullmatch(e.name)) if katalog.is_dir() else []
    except OSError as ausnahme:
        raise KatalogFehler(f"Katalog nicht lesbar ({type(ausnahme).__name__}).") from None
    liste: list[dict] = []
    for name in namen:
        ordner = katalog / name
        try:
            if not (ordner.is_symlink() or ordner.is_dir()):
                continue                                    # Datei mit Kuerzel-Namen, kein Ordner
            liste.append(_stand(ordner))
        except Exception:   # noqa: BLE001 - ein einzelner Ordner bricht die Liste nie
            liste.append({"kuerzel": name, "stand": "kaputt", "video": False})
    return liste


def hingelegt_annehmen(kuerzel: str, *, rechte: str, wurzel: Path | None = None, heute: date | None = None) -> Path:
    """Macht einen Ordner mit hingelegtem Video und ohne ``quelle.json`` zum Eintrag. Die Datei bleibt, wie sie ist."""
    rechte = _rechte(rechte)
    if not isinstance(kuerzel, str) or not KUERZEL.fullmatch(kuerzel):
        raise KatalogFehler(f"Kürzel erfüllt das Muster {KUERZEL.pattern} nicht.")
    ordner = katalog_ordner(_wurzel(wurzel)) / kuerzel
    if not _echter_ordner(ordner):
        raise KatalogFehler(f"{kuerzel}: Ordner fehlt im Katalog oder ist eine Verknüpfung.")
    if os.path.lexists(ordner / QUELLE):
        raise KatalogFehler(f"{kuerzel}: hat schon eine quelle.json.")
    datei = video_datei(ordner)
    format = next(f for f, vorsatz in KUERZEL_VORSATZ.items() if kuerzel.startswith(vorsatz + "-"))
    try:
        (ordner / BILDER).mkdir(exist_ok=True)
    except OSError as ausnahme:
        raise KatalogFehler(f"{kuerzel}: bilder/ nicht anlegbar ({type(ausnahme).__name__}).") from None
    quelle_schreiben(ordner, _neue_quelle(kuerzel, format, {"art": "hingelegt", "name": datei.name}, rechte, heute))
    return ordner

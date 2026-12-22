"""Messlauf eines Katalog-Eintrags: Laura wertet das Vorbild aus, Messwerte, Standbilder und Transkript landen neben
dem Video. Kein Modell sieht hier etwas; dieser Lauf liefert nur die Tatsachen, aus denen spaeter ein Modell einen
Video-Skill schreibt.

Grenzen, die hier gelten:

- Der Lauf bricht mit einem Satz ab (``MessFehler``), sobald eine Tatsache fehlt: kein Transkript, keine Schnitte,
  ein Bild fehlt, ein Schreiben scheitert. Ein Lauf, der mit leeren Daten "gelingt", liesse ein Modell erfinden.
- Nur ``MessFehler`` verlaesst ``messen``. ``LauraFehler`` und ``KatalogFehler`` werden zu ``MessFehler`` mit
  demselben Satz; falsche Formen in Lauras Antworten auch.
- Alles, was Laura liefert, ist fremde Eingabe (Transkript und Fehlertexte stammen aus einem fremden Video). Freier
  Text in einem Satz oder in ``quelle.json`` wird auf 200 Zeichen gekuerzt und von Steuerzeichen und Zeilenumbruechen
  befreit; Transkript-Text wird ebenso gesaeubert, aber nicht gekuerzt.
- Laura sieht als Anzeigename nur das Kuerzel, nie den Dateinamen des Videos. Kein Satz und keine Datei hier traegt
  einen absoluten Pfad.
- Geschrieben wird atomar (Wegwerf-Datei im selben Ordner, dann ``os.replace``), UTF-8, ``\\n``, stabile
  Schluesselfolge, ohne Zeitstempel. Reihenfolge am Ende: Bilder, ``transkript.json``, ``messung.json``, zuletzt
  ``quelle.json`` mit ``auswertung: "gemessen"``. ``messung.json`` und ``transkript.json`` liegen nur nach einem
  gelungenen Lauf da: ein neuer Lauf entfernt beide zuerst, ein gescheiterter entfernt sie wieder. ``transkript.json``
  hat hoechstens ``TRANSKRIPT_MAX_BYTES``, ``messung.json`` hoechstens ``MESSUNG_MAX_BYTES``; mehr wird nicht abgelegt.
- ``gemessen_lesen`` liest, was ein gelungener Lauf schrieb (fuer die Annahme eines Entwurfs), mit denselben Grenzen,
  und wirft ``KatalogFehler``; ``messen`` selbst laesst nur ``MessFehler`` hinaus.
- Gewartet wird nur mit dem uebergebenen ``schlafen`` und ``uhr``; ``zeitlimit_s`` und ``takt_s`` muessen endliche
  Zahlen groesser 0 sein, sonst wird vor jeder Anfrage abgelehnt.
- Der Client wird uebergeben; dieses Modul selbst spricht mit niemandem.
"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
import unicodedata
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

from spaces.video.regie.katalog.eintrag import BILDER, KatalogFehler, eintrag_lesen, quelle_schreiben, video_datei
from spaces.video.regie.katalog.laura_client import STUFEN, JPEG_ANFANG, LauraClient, LauraFehler
from spaces.video.regie.katalog.messwerte import messwerte

PROJEKT_NAME = "Video-Skills Messung (Test)"
BILDER_JE_SZENE = 3
BILDER_MAX = 60
MESSUNG = "messung.json"
TRANSKRIPT = "transkript.json"
TEXT_MAX = 200
SATZ_MAX = 400                       # ein Satz von Laura traegt schon hoechstens 200 Zeichen fremden Text
BILD_MAX_BYTES = 4 * 1024 * 1024
TRANSKRIPT_MAX_ABSCHNITTE = 5000
TRANSKRIPT_MAX_BYTES = 2 * 1024 * 1024
# messung.json traegt die Messwerte und je Standbild eine Zeile (hoechstens BILDER_MAX); das sind wenige KB.
MESSUNG_MAX_BYTES = 256 * 1024
KENNUNG_MAX = 200
FERTIG_PHASE = "ready"
ABBRUCH_PHASEN = ("error", "cancelled")
FERTIG_STATUS = "succeeded"
ABBRUCH_STATUS = "failed"

_BILD_NAME = re.compile(r"szene-[0-9]{3,}-[0-9]+\.jpg")
_NICHT_GEFUNDEN = re.compile(r"\bantwortet 404\b")
_STEUERZEICHEN = ("Cc", "Cf", "Cs", "Zl", "Zp")

UNBEKANNT = ("Laura kennt das Video nicht mehr; den Eintrag laura in quelle.json entfernen und neu messen, dann liest "
             "Laura das Video neu ein.")
LAURA_UNBRAUCHBAR = ("quelle.json: der Eintrag laura hat keine brauchbare asset_id; den Eintrag laura in quelle.json "
                     "entfernen und neu messen, dann liest Laura das Video neu ein.")


class MessFehler(RuntimeError):
    """Der Messlauf geht nicht weiter; der Text ist ein Satz ohne Dateinamen und ohne absolute Pfade."""


# --- Kleine Bausteine ----------------------------------------------------------------------------------------------


def _sauber(text: object, grenze: int | None = TEXT_MAX) -> str:
    """Fremder Text ohne Steuerzeichen, Zeilenumbrueche und doppelte Leerzeichen, hoechstens ``grenze`` Zeichen."""
    if not isinstance(text, str):
        return ""
    ohne = "".join(" " if unicodedata.category(z) in _STEUERZEICHEN else z for z in text)
    zusammen = " ".join(ohne.split())
    return zusammen if grenze is None else zusammen[:grenze]


def _ganzzahl(wert: object) -> bool:
    return isinstance(wert, int) and not isinstance(wert, bool)


def _positiv(wert: object, name: str) -> float:
    """Eine endliche Zahl groesser 0, sonst ``MessFehler``."""
    zahl = math.nan
    if not isinstance(wert, bool) and isinstance(wert, (int, float)):
        try:
            zahl = float(wert)
        except OverflowError:
            zahl = math.nan
    if not (math.isfinite(zahl) and zahl > 0):
        raise MessFehler(f"{name} muss eine endliche Zahl größer 0 sein.")
    return zahl


def _anzahl(wert: object, name: str) -> int:
    if not _ganzzahl(wert) or wert < 1:  # type: ignore[operator]
        raise MessFehler(f"{name} muss eine ganze Zahl ab 1 sein.")
    return wert  # type: ignore[return-value]


def _kennung(wert: object) -> str | None:
    if isinstance(wert, str) and 0 < len(wert) <= KENNUNG_MAX and wert.isprintable() and wert.strip() == wert:
        return wert
    return None


def _laura(aufruf: Callable[..., Any], *argumente: Any, unbekannt_bei_404: bool = False, **benannt: Any) -> Any:
    """Ruft den Client; ``LauraFehler`` wird zu ``MessFehler`` mit demselben, gesaeuberten Satz. Der neue Fehler
    entsteht ausserhalb von ``except``, damit kein fremder Text als Kette daran haengt."""
    satz = ""
    try:
        return aufruf(*argumente, **benannt)
    except LauraFehler as fehler:
        satz = _sauber(str(fehler), SATZ_MAX) or "Laura meldet einen Fehler ohne Satz."
    if unbekannt_bei_404 and _NICHT_GEFUNDEN.search(satz):
        raise MessFehler(UNBEKANNT)
    raise MessFehler(satz)


def _json_bytes(wert: object) -> bytes:
    return (json.dumps(wert, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _sekunde(frame: int, rate_num: int, rate_den: int) -> float:
    return float(round(Fraction(frame * rate_den, rate_num), 2))


def _wegwerf_datei(ordner: Path, name: str, daten: bytes) -> Path:
    """Schreibt ``daten`` in eine Wegwerf-Datei in ``ordner``; der Aufrufer ersetzt oder loescht sie."""
    nummer, pfad = tempfile.mkstemp(dir=ordner, prefix=f".{name}-", suffix=".tmp")
    try:
        with os.fdopen(nummer, "wb") as strom:
            strom.write(daten)
            strom.flush()
            os.fsync(strom.fileno())
    except BaseException:
        _weg(Path(pfad))
        raise
    return Path(pfad)


def _weg(pfad: Path) -> None:
    try:
        os.unlink(pfad)
    except OSError:
        pass


def _schreiben(ordner: Path, name: str, daten: bytes) -> None:
    wegwerf: Path | None = None
    typ = ""
    try:
        wegwerf = _wegwerf_datei(ordner, name, daten)
        os.replace(wegwerf, ordner / name)
        wegwerf = None
    except OSError as fehler:
        typ = type(fehler).__name__
    finally:
        if wegwerf is not None:
            _weg(wegwerf)
    if typ:
        raise MessFehler(f"{ordner.name}: {name} nicht schreibbar ({typ}).")


# --- Bilder --------------------------------------------------------------------------------------------------------


def _gueltige_schnitte(schnitte: object) -> list[tuple[int, int]]:
    if not isinstance(schnitte, list):
        return []
    gelesen = []
    for schnitt in schnitte:
        if not isinstance(schnitt, dict):
            continue
        anfang, ende = schnitt.get("src_in_frame"), schnitt.get("src_out_frame_exclusive")
        if _ganzzahl(anfang) and _ganzzahl(ende) and 0 <= anfang < ende:
            gelesen.append((anfang, ende))
    return sorted(gelesen)


def bild_frames(schnitte: list[dict], je_szene: int, hoechstens: int) -> list[tuple[int, int, int]]:
    """``(szene, bild, frame)`` fuer die Standbilder, Szene und Bild ab 1.

    Schnitte zaehlen nach Anfang geordnet; unbrauchbare Schnitte werden uebergangen. Je Schnitt
    ``n = min(je_szene, max(1, hoechstens // Anzahl))`` Bilder bei ``in + k * (out - in) // (n + 1)`` fuer
    ``k = 1..n``, also immer in ``[in, out)``; doppelte Frames werden einmal genommen, die Bilder einer Szene ohne
    Luecke nummeriert. Schluss nach ``hoechstens`` Bildern. Rein und total: unbrauchbare Angaben ergeben ``[]``.
    """
    if not _ganzzahl(je_szene) or not _ganzzahl(hoechstens) or je_szene < 1 or hoechstens < 1:
        return []
    gelesen = _gueltige_schnitte(schnitte)
    if not gelesen:
        return []
    n = min(je_szene, max(1, hoechstens // len(gelesen)))
    ergebnis: list[tuple[int, int, int]] = []
    gesehen: set[int] = set()
    for szene, (anfang, ende) in enumerate(gelesen, start=1):
        bild = 0
        for k in range(1, n + 1):
            if len(ergebnis) >= hoechstens:
                return ergebnis
            frame = anfang + k * (ende - anfang) // (n + 1)
            if frame in gesehen:
                continue
            gesehen.add(frame)
            bild += 1
            ergebnis.append((szene, bild, frame))
    return ergebnis


def _bilder_ordner(ordner: Path) -> Path:
    bilder = ordner / BILDER
    typ = ""
    try:
        bilder.mkdir(exist_ok=True)
        echt = bilder.is_dir() and not bilder.is_symlink() and bilder.resolve() == ordner.resolve() / BILDER
    except OSError as fehler:
        typ, echt = type(fehler).__name__, False
    if typ:
        raise MessFehler(f"{ordner.name}: bilder/ nicht anlegbar ({typ}).")
    if not echt:
        raise MessFehler(f"{ordner.name}: bilder/ ist kein echter Ordner.")
    return bilder


def _bild_holen(client: LauraClient, asset_id: str, frame: int) -> bytes:
    daten = _laura(client.bild, asset_id, frame)
    if not isinstance(daten, bytes) or not daten.startswith(JPEG_ANFANG):
        raise MessFehler(f"Laura liefert für Bild {frame} kein JPEG.")
    if len(daten) > BILD_MAX_BYTES:
        raise MessFehler(f"Laura liefert für Bild {frame} mehr als {BILD_MAX_BYTES} Bytes; das wird nicht abgelegt.")
    return daten


def _alte_bilder_weg(bilder: Path, kuerzel: str) -> None:
    typ = ""
    try:
        for pfad in bilder.iterdir():
            if _BILD_NAME.fullmatch(pfad.name) and (pfad.is_symlink() or pfad.is_file()):
                os.unlink(pfad)
    except OSError as fehler:
        typ = type(fehler).__name__
    if typ:
        raise MessFehler(f"{kuerzel}: alte Bilder lassen sich nicht entfernen ({typ}).")


# --- Pruefen von Lauras Antworten ----------------------------------------------------------------------------------


def _stufe(diagnose: dict, name: str) -> str:
    """Status einer Auswertungsstufe; fehlt er, ``ohne Angabe``."""
    stufe = diagnose.get(name)
    status = stufe.get("status") if isinstance(stufe, dict) else None
    return _sauber(status) or "ohne Angabe"


def _fehlertext(diagnose: object) -> str:
    if not isinstance(diagnose, dict):
        return "ohne Angabe"
    text = _sauber(diagnose.get("error"))
    if not text:
        stufen = [f"{name}: {_stufe(diagnose, name)}" for name in sorted(k for k in diagnose if isinstance(k, str))
                  if isinstance(diagnose.get(name), dict)]
        text = _sauber(", ".join(stufen))
    return text or "ohne Angabe"


def _lauf(wert: object) -> dict | None:
    if wert is None:
        return None
    if not isinstance(wert, dict) or not isinstance(wert.get("status"), str):
        raise MessFehler("Laura meldet den Stand der Auswertung in unerwarteter Form.")
    return wert


def _transkript(roh: object, rate_num: int, rate_den: int) -> tuple[list[dict], list[dict]]:
    """Gesaeuberte Segmente (fuer ``messwerte``) und Zeilen fuer ``transkript.json``."""
    if not isinstance(roh, list):
        raise MessFehler("Laura liefert das Transkript in unerwarteter Form.")
    if len(roh) > TRANSKRIPT_MAX_ABSCHNITTE:
        raise MessFehler(f"Laura liefert mehr als {TRANSKRIPT_MAX_ABSCHNITTE} Abschnitte im Transkript; so viel "
                         "wird nicht abgelegt.")
    segmente: list[dict] = []
    zeilen: list[dict] = []
    for segment in roh:
        if not isinstance(segment, dict) or not isinstance(segment.get("text"), str):
            raise MessFehler("Ein Abschnitt des Transkripts hat keinen Text.")
        anfang, ende = segment.get("start_frame"), segment.get("end_frame")
        if not _ganzzahl(anfang) or not _ganzzahl(ende) or not 0 <= anfang <= ende:  # type: ignore[operator]
            raise MessFehler("Ein Abschnitt des Transkripts hat keine gültigen Bildnummern.")
        text = _sauber(segment["text"], None)
        segmente.append({"start_frame": anfang, "end_frame": ende, "text": text})
        zeilen.append({"ab_s": _sekunde(anfang, rate_num, rate_den),  # type: ignore[arg-type]
                       "bis_s": _sekunde(ende, rate_num, rate_den), "text": text})  # type: ignore[arg-type]
    return segmente, zeilen


def _schnitte(roh: object) -> list[dict]:
    if not isinstance(roh, list):
        raise MessFehler("Laura liefert die Schnitte in unerwarteter Form.")
    for schnitt in roh:
        anfang = schnitt.get("src_in_frame") if isinstance(schnitt, dict) else None
        ende = schnitt.get("src_out_frame_exclusive") if isinstance(schnitt, dict) else None
        if not _ganzzahl(anfang) or not _ganzzahl(ende) or not 0 <= anfang < ende:  # type: ignore[operator]
            raise MessFehler("Laura liefert einen Schnitt ohne gültige Bildnummern.")
    if not roh:
        raise MessFehler("Laura hat keine Schnitte gefunden (keine Schnitte); ohne Szenen wird nicht weiter gemessen.")
    if len(roh) == 1 and roh[0].get("method") == "whole":
        raise MessFehler("Laura hat keine Schnitte gefunden (nur das ganze Video als ein Schnitt); ohne Szenen wird "
                         "nicht weiter gemessen.")
    return roh


def _rate(asset: object) -> tuple[int, int, object]:
    if not isinstance(asset, dict):
        raise MessFehler("Laura liefert die Angaben zum Video in unerwarteter Form.")
    rate_num, rate_den = asset.get("rate_num"), asset.get("rate_den")
    if rate_num is None or rate_den is None:
        raise MessFehler("Laura kennt die Bildrate des Videos nicht.")
    if not _ganzzahl(rate_num) or not _ganzzahl(rate_den) or rate_num <= 0 or rate_den <= 0:  # type: ignore[operator]
        raise MessFehler("Laura liefert eine unbrauchbare Bildrate.")
    return rate_num, rate_den, asset.get("duration_frames")  # type: ignore[return-value]


# --- Der Lauf ------------------------------------------------------------------------------------------------------


def _warten_auf_import(client: LauraClient, asset_id: str, zeitlimit_s: float, takt_s: float,
                       schlafen: Callable[[float], None], uhr: Callable[[], float]) -> None:
    beginn = uhr()
    while True:
        stand = _laura(client.import_stand, asset_id, unbekannt_bei_404=True)
        if not isinstance(stand, dict) or not isinstance(stand.get("phase"), str):
            raise MessFehler("Laura meldet den Stand des Einlesens in unerwarteter Form.")
        if stand["phase"] == FERTIG_PHASE:
            return
        if stand["phase"] in ABBRUCH_PHASEN:
            raise MessFehler(f"Laura konnte das Video nicht einlesen ({_sauber(stand.get('error')) or 'ohne Angabe'}).")
        if uhr() - beginn >= zeitlimit_s:
            raise MessFehler(f"Laura hat das Video nicht in {zeitlimit_s:g} Sekunden eingelesen.")
        schlafen(takt_s)


def _bekannter_lauf(laura: dict) -> str | None:
    """Kennung des Laufs, den ein frueherer Messlauf mit genau den heutigen Einstellungen startete, sonst ``None``."""
    return _kennung(laura.get("auswertung_id")) if laura.get("stufen") == STUFEN else None


def _warten_auf_auswertung(client: LauraClient, asset_id: str, zeitlimit_s: float, takt_s: float,
                           schlafen: Callable[[float], None], uhr: Callable[[], float], *, bekannt: str | None,
                           gestartet: Callable[[str], None]) -> dict:
    """Ein letzter Lauf ``succeeded`` gilt sofort, wenn er der Lauf ``bekannt`` ist; bei jedem anderen fertigen Lauf
    sind die Einstellungen (Sprachmodell, Schnitterkennung) unbekannt oder andere. Gibt es keinen geltenden Lauf oder
    ist der letzte ``failed``, wird genau einer gestartet und an ``gestartet`` gemeldet; jeder andere Stand
    (``queued``, ``running``, ...) wird abgewartet, nie ein zweiter gestartet.

    Laura nennt eine Weile einen aelteren Lauf "letzten", bis der neue von einem Arbeiter aufgenommen ist. Deshalb
    zaehlt beim Warten nur ein Lauf mit der Kennung des gestarteten (oder des schon laufenden) Laufs; jeder andere,
    auch einer ohne Kennung, heisst weiter warten bis zum Zeitlimit.
    """
    lauf = _lauf(_laura(client.auswertung, asset_id))
    if lauf is not None and lauf["status"] == FERTIG_STATUS and bekannt is not None and lauf.get("id") == bekannt:
        return lauf
    if lauf is None or lauf["status"] in (FERTIG_STATUS, ABBRUCH_STATUS):
        gesucht = _kennung(_laura(client.auswertung_starten, asset_id))
        if gesucht is None:
            raise MessFehler("Laura liefert für die gestartete Auswertung keine brauchbare Kennung.")
        gestartet(gesucht)
        lauf = None
    else:
        gesucht = _kennung(lauf.get("id"))
        if gesucht is None:
            raise MessFehler("Laura meldet eine laufende Auswertung ohne brauchbare Kennung; abgewartet wird nur ein "
                             "Lauf, der sich erkennen lässt.")
    beginn = uhr()
    while True:
        if lauf is not None and _kennung(lauf.get("id")) == gesucht:
            if lauf["status"] == FERTIG_STATUS:
                return lauf
            if lauf["status"] == ABBRUCH_STATUS:
                raise MessFehler(f"Laura konnte das Video nicht auswerten ({_fehlertext(lauf.get('diagnostics'))}).")
        if uhr() - beginn >= zeitlimit_s:
            raise MessFehler(f"Laura hat die Auswertung nicht in {zeitlimit_s:g} Sekunden abgeschlossen.")
        schlafen(takt_s)
        lauf = _lauf(_laura(client.auswertung, asset_id))


def _ergebnisse_weg(ordner: Path) -> None:
    """Entfernt ``messung.json`` und ``transkript.json`` eines frueheren Laufs, bevor etwas an Laura geht."""
    for name in (MESSUNG, TRANSKRIPT):
        pfad = ordner / name
        typ = ""
        try:
            if os.path.lexists(pfad):
                os.unlink(pfad)
        except OSError as fehler:
            typ = type(fehler).__name__
        if typ:
            raise MessFehler(f"{ordner.name}: die alte {name} lässt sich nicht entfernen ({typ}).")


def _fehler_vermerken(ordner: Path, quelle: dict, satz: str) -> None:
    """Entfernt ``messung.json`` und ``transkript.json``, dann ``auswertung: "fehler"`` und den Satz in
    ``quelle.json``; ``laura`` bleibt. Scheitert das, bleibt es still: der urspruengliche ``MessFehler`` geht trotzdem
    hinaus."""
    for name in (MESSUNG, TRANSKRIPT):
        try:
            if os.path.lexists(ordner / name) and not os.path.isdir(ordner / name):
                os.unlink(ordner / name)
        except OSError:
            pass
    try:
        quelle_schreiben(ordner, {**quelle, "auswertung": "fehler", "fehler": satz})
    except KatalogFehler:
        pass


def _quelle_schreiben(ordner: Path, quelle: dict) -> None:
    satz = ""
    try:
        quelle_schreiben(ordner, quelle)
    except KatalogFehler as fehler:
        satz = str(fehler)
    if satz:
        raise MessFehler(satz)


def _bilder_ablegen(client: LauraClient, ordner: Path, asset_id: str, frames: list[tuple[int, int, int]],
                    rate_num: int, rate_den: int) -> tuple[list[tuple[Path, Path]], list[dict]]:
    """Holt alle Bilder in Wegwerf-Dateien in ``bilder/``; ersetzt wird erst, wenn alle da sind."""
    bilder = _bilder_ordner(ordner)
    wegwerf: list[tuple[Path, Path]] = []
    liste: list[dict] = []
    fertig = False
    try:
        for szene, bild, frame in frames:
            name = f"szene-{szene:03d}-{bild}.jpg"
            daten = _bild_holen(client, asset_id, frame)
            typ = ""
            try:
                wegwerf.append((_wegwerf_datei(bilder, name, daten), bilder / name))
            except OSError as fehler:
                typ = type(fehler).__name__
            if typ:
                raise MessFehler(f"{ordner.name}: Bild nicht schreibbar ({typ}).")
            liste.append({"datei": f"{BILDER}/{name}", "szene": szene, "frame": frame,
                          "sekunde": _sekunde(frame, rate_num, rate_den)})
        fertig = True
    finally:
        if not fertig:
            for pfad, _ in wegwerf:
                _weg(pfad)
    return wegwerf, liste


def _bilder_ersetzen(ordner: Path, wegwerf: list[tuple[Path, Path]]) -> None:
    typ = ""
    try:
        _alte_bilder_weg(ordner / BILDER, ordner.name)
        for pfad, ziel in wegwerf:
            os.replace(pfad, ziel)
    except OSError as fehler:
        typ = type(fehler).__name__
    finally:
        for pfad, _ in wegwerf:
            if os.path.lexists(pfad):
                _weg(pfad)
    if typ:
        raise MessFehler(f"{ordner.name}: Bilder nicht schreibbar ({typ}).")


def _lauf_durchfuehren(ordner: Path, quelle: dict, client: LauraClient, *, abschnitte: list[dict] | None,
                       je_szene: int, hoechstens: int, zeitlimit_s: float, takt_s: float,
                       schlafen: Callable[[float], None], uhr: Callable[[], float]) -> dict:
    """Der eigentliche Lauf. ``quelle`` wird fortgeschrieben, damit ein Fehler ``laura`` behaelt."""
    kuerzel = quelle["kuerzel"]
    laura = quelle.get("laura")
    asset_id: str | None = None
    if "laura" in quelle:
        asset_id = _kennung(laura.get("asset_id")) if isinstance(laura, dict) else None
        if asset_id is None:
            raise MessFehler(LAURA_UNBRAUCHBAR)
    _ergebnisse_weg(ordner)
    video = _videodatei(ordner)

    _laura(client.erreichbar)
    projekt_id = _kennung(_laura(client.projekt_sichern, PROJEKT_NAME))
    if projekt_id is None:
        raise MessFehler("Laura liefert für das Projekt keine brauchbare Kennung.")
    if asset_id is None:
        asset_id = _kennung(_laura(client.importieren, projekt_id, video, anzeige=f"{kuerzel} (Messung)"))
        if asset_id is None:
            raise MessFehler("Laura liefert für das Video keine brauchbare Kennung.")
        quelle["laura"] = {"asset_id": asset_id, "projekt_id": projekt_id}
        _quelle_schreiben(ordner, quelle)

    _warten_auf_import(client, asset_id, zeitlimit_s, takt_s, schlafen, uhr)

    def vermerken(auswertung_id: str) -> None:
        quelle["laura"] = {**quelle["laura"], "auswertung_id": auswertung_id, "stufen": dict(STUFEN)}
        _quelle_schreiben(ordner, quelle)

    lauf = _warten_auf_auswertung(client, asset_id, zeitlimit_s, takt_s, schlafen, uhr,
                                  bekannt=_bekannter_lauf(quelle["laura"]), gestartet=vermerken)
    diagnose = lauf.get("diagnostics")
    if not isinstance(diagnose, dict):
        raise MessFehler("Laura liefert die Diagnose der Auswertung in unerwarteter Form.")
    if _stufe(diagnose, "asr") != "ok":
        raise MessFehler(f"Laura hat kein Transkript geliefert (Spracherkennung: {_stufe(diagnose, 'asr')}); ohne "
                         "Text wird nicht weiter gemessen.")
    if _stufe(diagnose, "scene") != "ok":
        raise MessFehler(f"Laura hat keine Schnitte gefunden (Szenenerkennung: {_stufe(diagnose, 'scene')}); ohne "
                         "Szenen wird nicht weiter gemessen.")

    roh_transkript = _laura(client.transkript, asset_id)
    roh_schnitte = _laura(client.schnitte, asset_id)
    rate_num, rate_den, dauer = _rate(_laura(client.asset, asset_id, unbekannt_bei_404=True))
    segmente, zeilen = _transkript(roh_transkript, rate_num, rate_den)
    if not any(segment["text"] for segment in segmente):
        raise MessFehler("Laura hat kein Transkript geliefert (leer); ohne Text wird nicht weiter gemessen.")
    schnitte = _schnitte(roh_schnitte)
    transkript_daten = _json_bytes(zeilen)
    if len(transkript_daten) > TRANSKRIPT_MAX_BYTES:
        raise MessFehler(f"Das Transkript ist größer als {TRANSKRIPT_MAX_BYTES} Bytes; so viel wird nicht abgelegt.")

    satz = ""
    werte: dict = {}
    try:
        werte = messwerte(schnitte, segmente, rate_num=rate_num, rate_den=rate_den,
                          dauer_frames=dauer, abschnitte=abschnitte)  # type: ignore[arg-type]
    except ValueError as fehler:
        satz = f"Die Messwerte lassen sich nicht berechnen ({_sauber(str(fehler))})."
    if satz:
        raise MessFehler(satz)

    frames = bild_frames(schnitte, je_szene, hoechstens)
    if not frames:
        raise MessFehler("Für die Schnitte ergibt sich kein Standbild.")
    wegwerf, bilder = _bilder_ablegen(client, ordner, asset_id, frames, rate_num, rate_den)
    messung = {**werte, "bilder": bilder}
    try:
        messung_daten = _json_bytes(messung)
    except ValueError:
        for pfad, _ in wegwerf:
            _weg(pfad)
        raise MessFehler("Die Messwerte lassen sich nicht als JSON schreiben.") from None
    if len(messung_daten) > MESSUNG_MAX_BYTES:
        for pfad, _ in wegwerf:
            _weg(pfad)
        raise MessFehler(f"Die Messwerte sind größer als {MESSUNG_MAX_BYTES} Bytes; so viel wird nicht abgelegt.")

    _bilder_ersetzen(ordner, wegwerf)
    _schreiben(ordner, TRANSKRIPT, transkript_daten)
    _schreiben(ordner, MESSUNG, messung_daten)
    fertig = {k: v for k, v in quelle.items() if k != "fehler"}
    fertig["auswertung"] = "gemessen"
    _quelle_schreiben(ordner, fertig)
    return messung


def _videodatei(ordner: Path) -> Path:
    satz = ""
    try:
        return video_datei(ordner)
    except KatalogFehler as fehler:
        satz = str(fehler)
    raise MessFehler(satz)


def messen(eintrag: Path, client: LauraClient, *, abschnitte: list[dict] | None = None,
           bilder_je_szene: int = BILDER_JE_SZENE, bilder_max: int = BILDER_MAX, zeitlimit_s: float = 3600.0,
           takt_s: float = 5.0, schlafen: Callable[[float], None] = time.sleep,
           uhr: Callable[[], float] = time.monotonic) -> dict:
    """Misst einen Katalog-Eintrag mit Laura und gibt den Inhalt von ``messung.json`` zurueck. Siehe Moduldoku.

    Unbrauchbare Parameter und ein unlesbarer Eintrag (etwa ohne ``quelle.json``) scheitern, bevor etwas an Laura
    geht, und ohne Vermerk. Jeder spaetere ``MessFehler`` steht danach als ``auswertung: "fehler"`` mit seinem Satz in
    ``quelle.json``.
    """
    zeitlimit_s = _positiv(zeitlimit_s, "zeitlimit_s")
    takt_s = _positiv(takt_s, "takt_s")
    je_szene = _anzahl(bilder_je_szene, "bilder_je_szene")
    hoechstens = _anzahl(bilder_max, "bilder_max")
    ordner = Path(eintrag)
    satz = ""
    quelle: dict = {}
    try:
        quelle = eintrag_lesen(ordner)
    except KatalogFehler as fehler:
        satz = str(fehler)
    if satz:
        raise MessFehler(satz)

    try:
        return _lauf_durchfuehren(ordner, quelle, client, abschnitte=abschnitte, je_szene=je_szene,
                                  hoechstens=hoechstens, zeitlimit_s=zeitlimit_s, takt_s=takt_s, schlafen=schlafen,
                                  uhr=uhr)
    except MessFehler as fehler:
        _fehler_vermerken(ordner, quelle, str(fehler))
        raise


# --- Lesen, was ein gelungener Lauf schrieb ------------------------------------------------------------------------


def _ergebnis_datei(ordner: Path, name: str, grenze: int) -> object:
    """Eine Datei, die der Lauf schrieb, als JSON: nur eine echte Datei bis ``grenze`` Bytes, UTF-8, JSON ohne
    ``NaN``; sonst ``KatalogFehler`` mit einem Satz ohne Pfad."""
    kuerzel = ordner.name
    pfad = ordner / name
    try:
        if not os.path.lexists(pfad):
            raise KatalogFehler(f"{kuerzel}: {name} fehlt; der Eintrag ist nicht fertig gemessen.")
        if pfad.is_symlink() or pfad.resolve() != ordner.resolve() / name or not pfad.is_file():
            raise KatalogFehler(f"{kuerzel}: {name} ist keine echte Datei.")
        with pfad.open("rb") as strom:
            daten = strom.read(grenze + 1)
    except OSError as ausnahme:
        raise KatalogFehler(f"{kuerzel}: {name} nicht lesbar ({type(ausnahme).__name__}).") from None
    if len(daten) > grenze:
        raise KatalogFehler(f"{kuerzel}: {name} ist größer als {grenze} Bytes.")
    try:
        return json.loads(daten.decode("utf-8-sig"), parse_constant=_keine_zahl)
    except UnicodeDecodeError:
        raise KatalogFehler(f"{kuerzel}: {name} ist kein gültiges UTF-8.") from None
    except (ValueError, RecursionError):
        raise KatalogFehler(f"{kuerzel}: {name} ist kein gültiges JSON.") from None


def _keine_zahl(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def gemessen_lesen(eintrag: Path) -> tuple[str, dict]:
    """Transkript (die Texte aus ``transkript.json``, mit Leerzeichen verbunden und gesaeubert wie beim Schreiben)
    und Messung (``messung.json``) eines gemessenen Katalog-Eintrags. ``KatalogFehler`` mit einem Satz, wenn der
    Eintrag nicht lesbar ist (``eintrag_lesen``), ``auswertung`` nicht ``gemessen`` sagt, eine der beiden Dateien
    fehlt, keine echte Datei ist, groesser als ``TRANSKRIPT_MAX_BYTES`` bzw. ``MESSUNG_MAX_BYTES`` ist oder nicht die
    Form hat, die ``messen`` schreibt (eine Liste von Abschnitten mit ``text``; ein Objekt), oder wenn das Transkript
    keinen Text hat. Schreibt nichts."""
    ordner = Path(eintrag)
    quelle = eintrag_lesen(ordner)
    kuerzel = ordner.name
    if quelle.get("auswertung") != "gemessen":
        raise KatalogFehler(f"{kuerzel}: ist nicht gemessen (auswertung ist nicht gemessen).")
    zeilen = _ergebnis_datei(ordner, TRANSKRIPT, TRANSKRIPT_MAX_BYTES)
    if not isinstance(zeilen, list) or len(zeilen) > TRANSKRIPT_MAX_ABSCHNITTE or not all(
            isinstance(zeile, dict) and isinstance(zeile.get("text"), str) for zeile in zeilen):
        raise KatalogFehler(f"{kuerzel}: {TRANSKRIPT} hat nicht die Form, die der Messlauf schreibt.")
    transkript = " ".join(text for text in (_sauber(zeile["text"], None) for zeile in zeilen) if text)
    if not transkript:
        raise KatalogFehler(f"{kuerzel}: das Transkript ist leer.")
    messung = _ergebnis_datei(ordner, MESSUNG, MESSUNG_MAX_BYTES)
    if not isinstance(messung, dict):
        raise KatalogFehler(f"{kuerzel}: {MESSUNG} hat nicht die Form, die der Messlauf schreibt.")
    return transkript, messung

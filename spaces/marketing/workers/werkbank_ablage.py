"""Ablage des Werkbank-Arbeiters am PC (Stufe C, 23.12.2026): Ordner des Auftrags und behaltener Ton je Reel-Szene.

Alles liegt unter ``wurzel()`` = %LOCALAPPDATA%\\VibeMind\\werkbank (zur Laufzeit gelesen, dieselbe Basis wie
``werkbank_arbeiter.arbeitsordner``), je Auftrag im Ordner seiner Kurzkennung ``aid8`` (die ersten acht Zeichen der
Kennung ohne Bindestriche):

- ``<aid8>/auftrag``: Bilder aus Motiven, die fuer genau diesen Auftrag entstanden sind. Der Renderer findet sie nur
  ueber diesen Ordner (``video_bild.finden(..., auftrag_ordner=...)``), nie ueber einen eingerichteten Bildordner.
- ``<aid8>/ton/s<NN>``: Ton einer Reel-Szene nach dem Hochladen (alle WAV-Dateien, ``ablauf.json`` und ``ton.json``),
  damit die Szene spaeter mit einem neuen Bild gerendert werden kann, ohne neu zu sprechen.
- ``<aid8>/strich``: bezahlter Ton eines Strich-Reels je Rolle mit dem Vermerk ``gesendet.txt`` (``strich_stimmen``).
  ``aufraeumen`` laesst ihn liegen: ohne ihn wuerde ein neuer Lauf noch einmal bezahlen.
- ``<aid8>/song/song.json``: Song-Daten eines Song-Reels (``werkbank_song``), damit alle Teile denselben Stand nehmen.
  Bleibt beim Aufraeumen liegen (eine kleine Textdatei).
- ``<aid8>/personen.json``: Vermerk der Personen (nur Kennung und Fassung), deren Szene fuer diesen Auftrag gemeldet
  wurde; der Arbeiter vergleicht ihn vor dem Zusammenfuegen mit den gueltigen Personen (Schlusswelle F19).

``ton.json`` = ``{"meta": <dict des Aufrufers>, "gesprochen": {...}}``; ``gesprochen`` traegt jedes Feld von
``video_stimme.Gesprochen`` und seinen Saetzen, ``wav`` und ``aufnahme`` nur als Dateinamen, nie als Pfad.
``ton_sichern`` baut das Ziel erst daneben (``<ziel>.teil``) und tauscht es dann als Ganzes aus; ``ton_laden`` wirft
nie und gibt bei fehlender oder kaputter Ablage ``None``. ``aufraeumen`` loescht nur Ordner ``ton`` und ``auftrag``
und den Vermerk ``personen.json``.

Dieses Modul importiert den Arbeiter nicht (der Arbeiter importiert die Ablage) und schreibt nichts ausser in den
genannten Ordnern."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import stat
import time
from pathlib import Path

from spaces.marketing.claw.video_bild import AUFTRAG
from spaces.marketing.workers.video_stimme import Gesprochen, Satz
from spaces.marketing.workers.video_worte import Wort

LOG = logging.getLogger("werkbank_ablage")

TON = "ton"
TON_DATEI = "ton.json"
ABLAUF_DATEI = "ablauf.json"
_TEIL = ".teil"                       # daneben gebautes Ziel, bevor es das alte ersetzt
_ALT = ".alt"                         # das alte Ziel waehrend des Tauschs
_AID8 = re.compile(r"[0-9A-Za-z]{1,8}")
_TAG_S = 24 * 3600


def wurzel() -> Path:
    """%LOCALAPPDATA%\\VibeMind\\werkbank, zur Laufzeit gelesen (wie ``werkbank_arbeiter.arbeitsordner``)."""
    basis = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(basis) / "VibeMind" / "werkbank"


def _aid8(aid: str) -> str:
    """Kurzkennung wie im Arbeiter (``aid.replace("-", "")[:8]``); nur Buchstaben und Ziffern, sonst ValueError."""
    kurz = aid.replace("-", "")[:8] if isinstance(aid, str) else ""
    if not _AID8.fullmatch(kurz):
        raise ValueError("Ungueltige Auftragskennung.")
    return kurz


def auftrag_ordner(aid: str) -> Path:
    """Ordner der Bilder aus Motiven dieses Auftrags: ``wurzel() / aid8 / "auftrag"``."""
    return wurzel() / _aid8(aid) / AUFTRAG


def strich_ordner(aid: str) -> Path:
    """Bezahlter Ton eines Strich-Reels: ``wurzel() / aid8 / "strich"``. Wird nie automatisch geloescht."""
    return wurzel() / _aid8(aid) / "strich"


def song_datei(aid: str) -> Path:
    """Song-Daten eines Song-Reels: ``wurzel() / aid8 / "song" / "song.json"``."""
    return wurzel() / _aid8(aid) / "song" / "song.json"


def ton_ordner(aid: str, nr: int) -> Path:
    """Behaltener Ton der Szene ``nr`` (ab 1): ``wurzel() / aid8 / "ton" / f"s{nr:02d}"``."""
    return wurzel() / _aid8(aid) / TON / f"s{int(nr):02d}"


# --- ton.json -----------------------------------------------------------------------------------------------------

def _gesprochen_als_dict(g: Gesprochen) -> dict:
    return {
        "saetze": [{"text": s.text, "start_s": s.start_s, "dauer_s": s.dauer_s,
                    "worte": [[w.text, w.start_s, w.ende_s] for w in s.worte],
                    "aufnahme": s.aufnahme,
                    "schnitt": None if s.schnitt is None else [s.schnitt[0], s.schnitt[1]]}
                   for s in g.saetze],
        "engine": g.engine,
        "rueckfall": g.rueckfall,
        "wav": Path(g.wav).name,
        "dauer_s": g.dauer_s,
        "takt": g.takt,
        "worte_quelle": g.worte_quelle,
    }


def _text(x) -> str:
    if not isinstance(x, str):
        raise ValueError("kein Text")
    return x


def _wahr(x) -> bool:
    if not isinstance(x, bool):
        raise ValueError("kein Wahrheitswert")
    return x


def _zahl(x) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError("keine Zahl")
    return x


def _wav_name(x) -> str:
    """Ein blosser Dateiname ``*.wav`` ohne Ordner, Laufwerk oder fuehrenden Punkt."""
    name = _text(x)
    if (not name or name != Path(name).name or any(z in name for z in "/\\:") or name.startswith(".")
            or not name.lower().endswith(".wav")):
        raise ValueError("kein Dateiname")
    return name


def _satz_aus(d) -> Satz:
    if not isinstance(d, dict) or not isinstance(d.get("worte"), list):
        raise ValueError("kein Satz")
    worte = []
    for w in d["worte"]:
        if not isinstance(w, list) or len(w) != 3:
            raise ValueError("kein Wort")
        worte.append(Wort(_text(w[0]), _zahl(w[1]), _zahl(w[2])))
    aufnahme = _text(d["aufnahme"])
    if aufnahme:
        _wav_name(aufnahme)
    schnitt = d["schnitt"]
    if schnitt is not None:
        if not isinstance(schnitt, list) or len(schnitt) != 2:
            raise ValueError("kein Schnitt")
        schnitt = (_zahl(schnitt[0]), _zahl(schnitt[1]))
    return Satz(_text(d["text"]), _zahl(d["start_s"]), _zahl(d["dauer_s"]), worte=worte, aufnahme=aufnahme,
                schnitt=schnitt)


def _gesprochen_aus(d, ordner: Path) -> Gesprochen:
    """``Gesprochen`` aus dem Teil ``gesprochen`` von ton.json mit ``wav = ordner / <name>``; ValueError (oder
    KeyError, TypeError) bei jeder Abweichung."""
    if not isinstance(d, dict) or not isinstance(d.get("saetze"), list):
        raise ValueError("kein Gesprochen")
    return Gesprochen(saetze=[_satz_aus(s) for s in d["saetze"]], engine=_text(d["engine"]),
                      rueckfall=_wahr(d["rueckfall"]), wav=Path(ordner) / _wav_name(d["wav"]),
                      dauer_s=_zahl(d["dauer_s"]), takt=_wahr(d["takt"]), worte_quelle=_text(d["worte_quelle"]))


def _noetige_wavs(g: Gesprochen) -> set[str]:
    """Die WAV-Dateien, ohne die der Ton nicht ganz ist: die der Szene und die Aufnahme jedes Satzes."""
    return {Path(g.wav).name} | {s.aufnahme for s in g.saetze if s.aufnahme}


def _wavs(ordner: Path) -> list[Path]:
    return sorted(p for p in ordner.glob("*.wav") if p.is_file() and not p.name.startswith("."))


def _neben(ziel: Path, endung: str) -> Path:
    return ziel.with_name(ziel.name + endung)


def _weg(ordner: Path) -> None:
    if ordner.exists() or ordner.is_symlink():
        shutil.rmtree(ordner, ignore_errors=True)


def ton_sichern(szene_ordner: Path, ziel: Path, gesprochen: Gesprochen, meta: dict) -> None:
    """Behaelt den Ton einer Szene: alle ``*.wav`` und ``ablauf.json`` aus ``szene_ordner`` (dazu ``gesprochen.wav``,
    falls sie anderswo liegt) und ``ton.json`` in ``<ziel>.teil``; dann ersetzt dieser Ordner ``ziel`` als Ganzes
    (der alte Inhalt ist weg). Fehlt eine noetige WAV oder scheitert ein Schritt, wirft die Funktion (OSError,
    ValueError, TypeError), und ``ziel`` bleibt, wie es war."""
    if not isinstance(meta, dict):
        raise TypeError("meta muss ein dict sein.")
    szene_ordner, ziel = Path(szene_ordner), Path(ziel)
    teil, alt = _neben(ziel, _TEIL), _neben(ziel, _ALT)
    daten = {"meta": meta, "gesprochen": _gesprochen_als_dict(gesprochen)}
    _gesprochen_aus(daten["gesprochen"], szene_ordner)          # nur Ladbares wird gesichert
    inhalt = json.dumps(daten, ensure_ascii=False, allow_nan=False)
    _weg(teil)
    try:
        teil.mkdir(parents=True)
        for quelle in _wavs(szene_ordner):
            shutil.copyfile(quelle, teil / quelle.name)
        wav = Path(gesprochen.wav)
        if not (teil / wav.name).is_file():
            shutil.copyfile(wav, teil / wav.name)
        fehlt = sorted(n for n in _noetige_wavs(gesprochen) if not (teil / n).is_file())
        if fehlt:
            raise FileNotFoundError("Eine Aufnahme der Szene fehlt.")
        if (szene_ordner / ABLAUF_DATEI).is_file():
            shutil.copyfile(szene_ordner / ABLAUF_DATEI, teil / ABLAUF_DATEI)
        (teil / TON_DATEI).write_text(inhalt, encoding="utf-8")
        _weg(alt)
        if ziel.exists():
            os.replace(ziel, alt)
        try:
            os.replace(teil, ziel)
        except OSError:
            if alt.exists() and not ziel.exists():
                os.replace(alt, ziel)                                # der alte Stand kommt zurueck
            raise
    except BaseException:
        _weg(teil)
        raise
    _weg(alt)


def ton_laden(ziel: Path, szene_ordner: Path) -> tuple[dict, Gesprochen] | None:
    """Liest ``ziel/ton.json``, kopiert die WAV-Dateien nach ``szene_ordner`` und gibt ``(meta, Gesprochen)`` mit
    ``wav = szene_ordner / <name>`` zurueck. ``None`` (nie eine Ausnahme), wenn die Datei fehlt, kaputt ist oder eine
    noetige WAV fehlt; ``ablauf.json`` bleibt im Ton-Ordner."""
    try:
        ziel, szene_ordner = Path(ziel), Path(szene_ordner)
        daten = json.loads((ziel / TON_DATEI).read_text(encoding="utf-8"))
        if not isinstance(daten, dict) or not isinstance(daten.get("meta"), dict):
            return None
        gesprochen = _gesprochen_aus(daten.get("gesprochen"), szene_ordner)
        if any(not (ziel / n).is_file() for n in _noetige_wavs(gesprochen)):
            return None
        szene_ordner.mkdir(parents=True, exist_ok=True)
        for quelle in _wavs(ziel):
            shutil.copyfile(quelle, szene_ordner / quelle.name)
        return daten["meta"], gesprochen
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as e:
        LOG.info("Behaltener Ton nicht ladbar (%s)", type(e).__name__)
        return None


def ton_benutzt(ziel: Path, jetzt: float | None = None) -> bool:
    """Vermerkt, dass der behaltene Ton in ``ziel`` noch gebraucht wird: setzt die Aenderungszeit von ``ziel/ton.json``
    auf ``jetzt`` (ohne Angabe: die Uhr), damit ``aufraeumen`` die Frist ab hier zaehlt. Liest und schreibt keinen
    Inhalt und legt nie etwas an: fehlt ``ziel`` oder ``ton.json``, ist eines davon (oder der Ordner darueber) eine
    Verknuepfung oder ``ton.json`` keine Datei, False. True, wenn die Zeit gesetzt ist. Wirft nie."""
    try:
        ziel = Path(ziel)
        datei = ziel / TON_DATEI
        if _verweis(ziel.parent) or _verweis(ziel) or _verweis(datei) or not stat.S_ISREG(os.lstat(datei).st_mode):
            return False
        t = time.time() if jetzt is None else float(jetzt)
        if not math.isfinite(t):
            return False
        os.utime(datei, (t, t))
        return True
    except Exception as e:  # noqa: BLE001 - ein Vermerk haelt den Arbeiter nie auf
        LOG.info("Behaltener Ton nicht als benutzt vermerkt (%s)", type(e).__name__)
        return False


def auftrag_benutzt(aid: str, jetzt: float | None = None) -> bool:
    """Vermerkt, dass der Ordner des Auftrags (``auftrag_ordner(aid)``, Bilder aus Motiven) noch gebraucht wird: setzt
    die Aenderungszeit seiner ersten echten Datei (nach Namen) auf ``jetzt`` (ohne Angabe: die Uhr), ohne Datei die
    des Ordners selbst; ``aufraeumen`` zaehlt die Frist dann ab hier. Liest und schreibt keinen Inhalt und legt nie
    etwas an: fehlt der Ordner, ist er oder der Ordner darueber eine Verknuepfung, ist die Kennung ungueltig oder die
    Zeit keine endliche Zahl, False. Wirft nie."""
    try:
        ordner = auftrag_ordner(aid)
        if _verweis(ordner.parent) or _verweis(ordner) or not stat.S_ISDIR(os.lstat(ordner).st_mode):
            return False
        t = time.time() if jetzt is None else float(jetzt)
        if not math.isfinite(t):
            return False
        with os.scandir(ordner) as eintraege:
            dateien = sorted(e.name for e in eintraege if e.is_file(follow_symlinks=False) and not _verweis(e.path))
        os.utime(ordner / dateien[0] if dateien else ordner, (t, t))
        return True
    except Exception as e:  # noqa: BLE001 - ein Vermerk haelt den Arbeiter nie auf
        LOG.info("Ordner des Auftrags nicht als benutzt vermerkt (%s)", type(e).__name__)
        return False


# --- Aufraeumen -----------------------------------------------------------------------------------------------------

def _verweis(pfad: Path | str) -> bool:
    """Verknuepfung oder Abzweig (Windows-Junction) - wird nie betreten und nie als Ordner geloescht. Nicht lesbar
    zaehlt vorsichtshalber auch."""
    try:
        st = os.lstat(pfad)
    except OSError:
        return True
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _neueste(ordner: Path) -> float:
    """Aenderungszeit der neuesten Datei unter ``ordner`` (ohne Verknuepfungen zu betreten); ohne Datei die des
    Ordners selbst."""
    neueste: float | None = None
    stapel = [str(ordner)]
    while stapel:
        with os.scandir(stapel.pop()) as eintraege:
            for e in eintraege:
                if _verweis(e.path):
                    continue
                if e.is_dir(follow_symlinks=False):
                    stapel.append(e.path)
                elif e.is_file(follow_symlinks=False):
                    m = e.stat(follow_symlinks=False).st_mtime
                    neueste = m if neueste is None else max(neueste, m)
    return ordner.stat().st_mtime if neueste is None else neueste


def aufraeumen(jetzt: float, tage: int = 14) -> int:
    """Loescht unter ``wurzel()`` je Auftrag die Ordner ``ton`` und ``auftrag``, deren neueste Datei aelter als
    ``tage`` Tage ist (gemessen an ``jetzt``, Sekunden seit 1970), und den Vermerk ``personen.json``, der aelter ist
    (_vermerk_aufraeumen). Rueckgabe: Zahl der geloeschten Ordner. Alles andere (Arbeitsordner der Szenen, Dateien,
    Verknuepfungen) bleibt; ein Fehler betrifft nur seinen Ordner oder Vermerk."""
    grenze = float(jetzt) - int(tage) * _TAG_S
    try:
        auftraege = sorted(wurzel().iterdir())
    except OSError:
        return 0
    geloescht = 0
    for auftrag in auftraege:
        if _verweis(auftrag) or not auftrag.is_dir():
            continue
        for name in (TON, AUFTRAG):
            ordner = auftrag / name
            try:
                if _verweis(ordner) or not ordner.is_dir() or _neueste(ordner) >= grenze:
                    continue
                shutil.rmtree(ordner)
                geloescht += 1
            except OSError as e:
                LOG.warning("Alter Ordner %s liess sich nicht entfernen (%s)", name, type(e).__name__)
        _vermerk_aufraeumen(auftrag / PERSONEN_DATEI, grenze)
    return geloescht


# --- Vermerk der Personen eines Auftrags (Schlusswelle F19) ---------------------------------------------------------

PERSONEN_DATEI = "personen.json"
_VERMERK_MAX = 64 * 1024              # mehr ist kein Vermerk des Arbeiters
_KENNUNG = re.compile(r"[a-z0-9_]{1,30}")      # wie video_figuren.KENNUNG_MUSTER
_FASSUNG = re.compile(r"[0-9a-f]{64}")         # wie video_figuren.FASSUNG_MUSTER


def personen_datei(aid: str) -> Path:
    """Vermerk der Personen, deren Szene fuer diesen Auftrag gemeldet wurde: ``wurzel() / aid8 / "personen.json"``,
    eine Liste ``[[kennung, fassung], ...]``. Nur Kennung und Fassung, nie ein Name."""
    return wurzel() / _aid8(aid) / PERSONEN_DATEI


def _paar_ok(kennung: object, fassung: object) -> bool:
    return (isinstance(kennung, str) and isinstance(fassung, str) and bool(_KENNUNG.fullmatch(kennung))
            and bool(_FASSUNG.fullmatch(fassung)))


def _vermerk_lesen(datei: Path) -> frozenset | None:
    if _verweis(datei.parent.parent) or _verweis(datei.parent) or not stat.S_ISREG(os.lstat(datei).st_mode):
        return None
    if os.lstat(datei).st_size > _VERMERK_MAX:
        return None
    daten = json.loads(datei.read_bytes().decode("utf-8"))
    if not isinstance(daten, list):
        return None
    paare = set()
    for eintrag in daten:
        if not (isinstance(eintrag, list) and len(eintrag) == 2 and _paar_ok(eintrag[0], eintrag[1])):
            return None
        paare.add((eintrag[0], eintrag[1]))
    return frozenset(paare)


VERMERK_FEHLT = "fehlt"              # kein Vermerk: keine Szene mit Person wurde vermerkt
VERMERK_DA = "da"                    # lesbar, mit den vermerkten Personen
VERMERK_UNLESBAR = "unlesbar"        # es gibt ihn, aber er laesst sich nicht lesen: niemand weiss, wer im Video ist


def vermerk_lesen(aid: str) -> tuple[str, frozenset]:
    """Stand des Vermerks und die vermerkten Personen ``{(kennung, fassung), ...}`` (leer ausser bei VERMERK_DA).
    VERMERK_FEHLT, wenn es keinen gibt (auch bei einer ungueltigen Kennung des Auftrags: dann kann es keinen geben).
    VERMERK_UNLESBAR, wenn es ihn gibt, er aber kaputt ist (kein JSON, kein gueltiges Paar), zu gross, keine Datei
    (etwa ein Ordner) oder er, der Ordner des Auftrags oder die Ablage eine Verknuepfung ist. Wirft nie."""
    try:
        datei = personen_datei(aid)
    except Exception:  # noqa: BLE001
        return VERMERK_FEHLT, frozenset()
    try:
        for ordner in (datei.parent.parent, datei.parent):
            if os.path.lexists(ordner) and _verweis(ordner):
                LOG.warning("Vermerk der Personen nicht lesbar (Verknuepfung)")
                return VERMERK_UNLESBAR, frozenset()
        if not os.path.lexists(datei):
            return VERMERK_FEHLT, frozenset()
        paare = _vermerk_lesen(datei)
    except Exception as e:  # noqa: BLE001 - ein kaputter Vermerk haelt den Arbeiter nie auf
        LOG.warning("Vermerk der Personen nicht lesbar (%s)", type(e).__name__)
        return VERMERK_UNLESBAR, frozenset()
    if paare is None:
        LOG.warning("Vermerk der Personen nicht lesbar")
        return VERMERK_UNLESBAR, frozenset()
    return VERMERK_DA, paare


def personen_vermerkt(aid: str) -> frozenset | None:
    """Die vermerkten Personen, wenn der Vermerk lesbar ist; sonst None (keiner oder nicht lesbar, siehe
    vermerk_lesen, das beides unterscheidet). Wirft nie."""
    stand, paare = vermerk_lesen(aid)
    return paare if stand == VERMERK_DA else None


def personen_benutzt(aid: str, jetzt: float | None = None) -> bool:
    """Vermerkt, dass der Auftrag noch bearbeitet wird: setzt die Aenderungszeit seines Vermerks der Personen auf
    ``jetzt`` (ohne Angabe: die Uhr), damit ``aufraeumen`` ihn nicht loescht, solange der Arbeiter den Auftrag hat.
    Liest und schreibt keinen Inhalt und legt nie etwas an: ohne Vermerk, bei einer Verknuepfung (Vermerk, Ordner des
    Auftrags, Ablage), einem Vermerk, der keine Datei ist, einer ungueltigen Kennung oder keiner endlichen Zeit False.
    Wirft nie."""
    try:
        datei = personen_datei(aid)
        if not os.path.lexists(datei):
            return False
        if _verweis(datei.parent.parent) or _verweis(datei.parent) or _verweis(datei) \
                or not stat.S_ISREG(os.lstat(datei).st_mode):
            return False
        t = time.time() if jetzt is None else float(jetzt)
        if not math.isfinite(t):
            return False
        os.utime(datei, (t, t))
        return True
    except Exception as e:  # noqa: BLE001 - ein Vermerk haelt den Arbeiter nie auf
        LOG.info("Vermerk der Personen nicht als benutzt vermerkt (%s)", type(e).__name__)
        return False


def person_vermerken(aid: str, kennung: str, fassung: str) -> bool:
    """Nimmt die Person (Kennung und Fassung) in den Vermerk des Auftrags auf. Geschrieben wird daneben (``.teil``)
    und dann getauscht. Nichts geschieht (False) bei einer ungueltigen Kennung oder Fassung, wenn der Ordner des
    Auftrags, die Ablage oder der Vermerk eine Verknuepfung ist, oder wenn ein Vermerk da ist, der sich nicht lesen
    laesst: er bleibt, wie er ist (ersetzt wuerde er die Personen vergessen, die er nannte). Wirft nie."""
    try:
        if not _paar_ok(kennung, fassung):
            return False
        datei = personen_datei(aid)
        if _verweis(datei.parent.parent) and os.path.lexists(datei.parent.parent):
            return False
        datei.parent.mkdir(parents=True, exist_ok=True)
        if _verweis(datei.parent.parent) or _verweis(datei.parent):
            return False
        stand, alt = vermerk_lesen(aid)
        if stand == VERMERK_UNLESBAR:
            return False
        paare = sorted(alt | {(kennung, fassung)})
        teil = _neben(datei, _TEIL)
        teil.write_text(json.dumps([list(p) for p in paare]), encoding="utf-8")
        os.replace(teil, datei)
        return True
    except Exception as e:  # noqa: BLE001 - ein Vermerk haelt den Arbeiter nie auf
        LOG.info("Person nicht vermerkt (%s)", type(e).__name__)
        return False


def _vermerk_aufraeumen(datei: Path, grenze: float) -> None:
    """Loescht den Vermerk eines Auftrags, wenn er eine echte Datei und aelter als ``grenze`` ist (dieselbe Frist wie
    Ton und Ordner des Auftrags). Eine Verknuepfung oder eine Datei aus der Zukunft bleibt. Wirft nie."""
    try:
        if not os.path.lexists(datei) or _verweis(datei):
            return
        st = os.lstat(datei)
        if stat.S_ISREG(st.st_mode) and st.st_mtime < grenze:
            os.remove(datei)
    except OSError as e:
        LOG.warning("Alter Vermerk der Personen liess sich nicht entfernen (%s)", type(e).__name__)

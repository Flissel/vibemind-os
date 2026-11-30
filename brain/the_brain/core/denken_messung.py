"""Schalter und Messprotokoll für das Hintergrund-Denken (24.11.2026).

Frage des Betreibers: Was kostet eine Stunde Hintergrund-Denken auf einem kleinen Modell?
Dafür schreibt jeder Aufruf eines Mikro-Agenten ohne wartenden Menschen (und jede Deutung
des Kurators, Agent "kurator") genau eine Zeile:
Zeit, Mikro-Agent, Dauer, Ergebnis, Zeichen rein/raus und, falls OpenFang sie liefert,
Tokens rein/raus. Nie Inhalte (kein Prompt, keine Antwort, kein Fehlertext).

Schalter (jeder Aufruf prüft neu, ohne Neustart wirksam außer der Umgebung):
  BRAIN_DENKEN=0                   aus (Umgebung, braucht Neustart des Dienstes)
  Datei <Messordner>/denken.aus    aus, solange die Datei da ist (ohne Neustart)
  BRAIN_DENKEN_BIS=<ISO-Zeit>      aus ab dieser Zeit, z. B. 2026-11-24T15:30:00+00:00
Bremse (siehe unten): Pause nach Fehlern in Folge, Obergrenze für Fehlversuche je Stunde
(BRAIN_DENKEN_FEHLER_JE_STUNDE) und Tagesgrenze für Aufrufe (BRAIN_DENKEN_TAGESGRENZE).
Protokoll: BRAIN_DENKEN_MESSUNG=<Pfad>, sonst data/denken_messung.jsonl im Gehirn.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

# Eigene Rolle mit eigenem Agenten; brain_planning bleibt für Sätze von Menschen.
DENKEN_ROLLE = "brain_denken"


class DenkenNichtEingerichtet(RuntimeError):
    """Die Denk-Rolle zeigt auf keinen eigenen Agenten; es wird nicht gerufen."""


_DATEN = Path(__file__).resolve().parent.parent / "data"
_SPERRE = threading.Lock()
ERGEBNISSE = ("ok", "leer", "fehler", "nicht_eingerichtet")


def protokoll_pfad() -> Path:
    eigen = os.environ.get("BRAIN_DENKEN_MESSUNG", "").strip()
    return Path(eigen) if eigen else _DATEN / "denken_messung.jsonl"


def stopp_datei() -> Path:
    return protokoll_pfad().parent / "denken.aus"


def _bis() -> Optional[datetime]:
    roh = os.environ.get("BRAIN_DENKEN_BIS", "").strip()
    if not roh:
        return None
    try:
        zeit = datetime.fromisoformat(roh)
    except ValueError:
        # Unlesbar heißt aus: lieber nicht denken als unbegrenzt.
        logger.warning("BRAIN_DENKEN_BIS unreadable; background thinking stays off")
        return datetime.min.replace(tzinfo=timezone.utc)
    return zeit if zeit.tzinfo else zeit.replace(tzinfo=timezone.utc)


def denken_an(jetzt: Optional[datetime] = None) -> bool:
    if os.environ.get("BRAIN_DENKEN", "1").strip() in ("0", "false", "False", "aus"):
        return False
    try:
        if stopp_datei().exists():
            return False
    except OSError:
        return False
    bis = _bis()
    if bis is not None and (jetzt or datetime.now(timezone.utc)) >= bis:
        return False
    return bremse(jetzt) is None


# ── Bremse (30.11.2026) ───────────────────────────────────────────────────
# Befund: Nach abgelaufener Anmeldung startete der Kurator 16 bis 23 Mal je Stunde einen neuen
# Prozess, 54 Fehler in Folge. Und es gab keine Obergrenze je Tag: 2503 Aufrufe in sieben Tagen.
#
# Die Bremse liest nur das Messprotokoll. Das teilen sich alle Prozesse des Gehirns (gemeinsames
# Volume), deshalb zaehlt sie fuer alle zusammen und uebersteht einen Neustart.
#
#   pause_nach_fehlern   nach n Fehlern in Folge: 2, 4, 8, 16, 32, dann 60 Minuten Pause
#   fehler_je_stunde     hoechstens BRAIN_DENKEN_FEHLER_JE_STUNDE Fehlversuche je Stunde (Vorgabe 4)
#   tagesgrenze          hoechstens BRAIN_DENKEN_TAGESGRENZE Aufrufe je Tag (UTC), Fehlversuche
#                        zaehlen mit. Ohne die Variable gibt es keine Tagesgrenze: Die Zahl
#                        legt der Betreiber fest. Unlesbar heisst 0, also kein Aufruf.
#
# Gebremst heisst wie abgeschaltet: kein Aufruf und keine Zeile im Protokoll.

PAUSE_MAX_MIN = 60
_ENDE_BYTES = 512_000            # rund 2500 Zeilen; der staerkste Tag hatte 762
_BREMSE_MERKEN_S = 5.0
_bremse_stand: dict[str, Any] = {"schluessel": None, "bis": 0.0, "wert": None}


def fehler_je_stunde() -> int:
    try:
        return max(1, int(os.environ.get("BRAIN_DENKEN_FEHLER_JE_STUNDE", "4")))
    except ValueError:
        return 4


def tagesgrenze() -> Optional[int]:
    roh = os.environ.get("BRAIN_DENKEN_TAGESGRENZE", "").strip()
    if not roh:
        return None
    try:
        return max(0, int(roh))
    except ValueError:
        logger.warning("BRAIN_DENKEN_TAGESGRENZE unreadable; background thinking stays off")
        return 0


def _zeit(wert: Any) -> Optional[datetime]:
    if not isinstance(wert, str):
        return None
    try:
        zeit = datetime.fromisoformat(wert)
    except ValueError:
        return None
    return zeit if zeit.tzinfo else zeit.replace(tzinfo=timezone.utc)


def _ende_lesen() -> list[dict[str, Any]]:
    """Die letzten Zeilen des Protokolls (hoechstens ``_ENDE_BYTES``). Wirft nie."""
    try:
        pfad = protokoll_pfad()
        groesse = pfad.stat().st_size
        with pfad.open("rb") as datei:
            if groesse > _ENDE_BYTES:
                datei.seek(groesse - _ENDE_BYTES)
                datei.readline()                     # angeschnittene Zeile verwerfen
            roh = datei.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    zeilen = []
    for z in roh.splitlines():
        try:
            eintrag = json.loads(z)
        except ValueError:
            continue
        if isinstance(eintrag, dict):
            zeilen.append(eintrag)
    return zeilen


def stand(jetzt: Optional[datetime] = None) -> dict[str, Any]:
    """Zaehler der Bremse fuer die Anzeige: heute, Fehler in Folge und je Stunde, Pause, Grund."""
    jetzt = jetzt or datetime.now(timezone.utc)
    zeilen = _ende_lesen()
    tag = jetzt.astimezone(timezone.utc).date().isoformat()
    heute = sum(1 for z in zeilen if str(z.get("ts", ""))[:10] == tag)
    folge, letzter = 0, None
    for z in reversed(zeilen):
        if z.get("ergebnis") != "fehler":
            break
        folge += 1
        letzter = letzter or _zeit(z.get("ts"))
    in_stunde = 0
    for z in zeilen:
        zeit = _zeit(z.get("ts"))
        if z.get("ergebnis") == "fehler" and zeit is not None and 0 <= (jetzt - zeit).total_seconds() < 3600:
            in_stunde += 1
    pause_min = min(PAUSE_MAX_MIN, 2 ** min(folge, 10)) if folge else 0
    rest_s = 0
    if folge and letzter is not None:
        rest_s = max(0, int(pause_min * 60 - (jetzt - letzter).total_seconds()))
    grenze = tagesgrenze()
    grund = None
    if grenze is not None and heute >= grenze:
        grund = "tagesgrenze"
    elif rest_s > 0:
        grund = "pause_nach_fehlern"
    elif in_stunde >= fehler_je_stunde():
        grund = "fehler_je_stunde"
    return {"grund": grund, "heute": heute, "tagesgrenze": grenze, "fehler_in_folge": folge,
            "fehler_letzte_stunde": in_stunde, "fehler_je_stunde": fehler_je_stunde(),
            "pause_min": pause_min, "pause_rest_s": rest_s}


def bremse(jetzt: Optional[datetime] = None) -> Optional[str]:
    """Warum gerade nicht gerufen werden darf, oder ``None``. Wirft nie; im Zweifel ``None``
    (die Bremse soll das Denken nie durch einen eigenen Fehler abschalten)."""
    try:
        pfad = protokoll_pfad()
        try:
            datei = pfad.stat()
            schluessel = (str(pfad), datei.st_mtime_ns, datei.st_size, os.environ.get("BRAIN_DENKEN_TAGESGRENZE"),
                          os.environ.get("BRAIN_DENKEN_FEHLER_JE_STUNDE"))
        except OSError:
            schluessel = (str(pfad), None)
        import time as _time

        with _SPERRE:
            if jetzt is None and _bremse_stand["schluessel"] == schluessel and _time.monotonic() < _bremse_stand["bis"]:
                return _bremse_stand["wert"]
        grund = stand(jetzt)["grund"]
        if jetzt is None:
            with _SPERRE:
                if grund != _bremse_stand["wert"]:
                    logger.info("background thinking brake: %s", grund or "released")
                _bremse_stand.update({"schluessel": schluessel, "bis": _time.monotonic() + _BREMSE_MERKEN_S,
                                      "wert": grund})
        return grund
    except Exception as exc:  # noqa: BLE001
        logger.debug("denken_messung: brake failed: %s", type(exc).__name__)
        return None


def _zahl(wert: Any) -> Optional[float]:
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return wert


def zeile(agent: str, dauer_s: float, ergebnis: str, zeichen_rein: int, zeichen_raus: int,
          nutzung: Optional[Mapping[str, Any]] = None, fehler: str = "",
          jetzt: Optional[datetime] = None) -> dict[str, Any]:
    nutzung = nutzung or {}
    eintrag: dict[str, Any] = {
        "ts": (jetzt or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "agent": str(agent),
        "dauer_ms": int(round(max(0.0, dauer_s) * 1000)),
        "ergebnis": ergebnis if ergebnis in ERGEBNISSE else "fehler",
        "zeichen_rein": int(zeichen_rein),
        "zeichen_raus": int(zeichen_raus),
        "tokens_rein": _zahl(nutzung.get("tokens_rein")),
        "tokens_raus": _zahl(nutzung.get("tokens_raus")),
        "kosten_usd": _zahl(nutzung.get("kosten_usd")),
    }
    if fehler:
        # Nur der Name der Fehlerart, nie die Meldung (sie kann Inhalte tragen).
        eintrag["fehler"] = str(fehler)[:60]
    return eintrag


def schreiben(eintrag: Mapping[str, Any]) -> bool:
    try:
        pfad = protokoll_pfad()
        pfad.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(dict(eintrag), ensure_ascii=False) + "\n"
        with _SPERRE, pfad.open("a", encoding="utf-8", newline="\n") as datei:
            datei.write(text)
        return True
    except OSError as exc:
        logger.debug("denken_messung: write failed: %s", type(exc).__name__)
        return False

"""Ein Hauptschalter fuer Desktop-Aktionen (Vorgabe des Betreibers, 24.11.2026).

Der Betreiber gibt seinen eigenen Rechner frei: "Sachen, die auf unserem PC sind, von Agents
gesteuert werden, ist okay." Deshalb gilt als Vorgabe FREI:
- Desktop-Ereignisse mit ``requires_confirmation`` (Registry) laufen ohne Bestaetigung,
- Desktop-Aufgaben laufen ohne Herkunftsnachweis, egal ob der Satz getippt wurde oder ein
  Agent des Gehirns den Schritt plant.

``VIBEMIND_DESKTOP_RUECKFRAGE=1`` schaltet beides zurueck auf den strengen Stand: Ereignisse
mit Bestaetigungspflicht nur mit ``confirmed_events``, Desktop-Aufgaben nur aus einem Satz,
den die App als getippt belegt (``desktop_tagesrest.herkunft_pruefen``).

Was bleibt, auch wenn frei: der Vertrag je Schritt (``desktop_schleife_contract``), die
Sperrliste beim Sehen (``spaces/desktop/blick.py``), die Grenzen und der Not-Aus des
Aufgabenbuchs und der Trockenlauf-Schalter des Werkzeug-Dienstes.

Der Wert wird bei jedem Aufruf frisch aus der Umgebung gelesen.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

RUECKFRAGE = "VIBEMIND_DESKTOP_RUECKFRAGE"
GETIPPT = "getippt"
FREI = "frei"
# Herkuenfte, mit denen eine Desktop-Aufgabe weiterlaufen darf.
ZUGELASSEN = (GETIPPT, FREI)
# Antwortkanaele von aussen: Saetze daher loesen nie eine Desktop-Aufgabe aus.
AUSSEN = ("telegram",)


def _u(umgebung: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if umgebung is None else umgebung


def rueckfrage_an(umgebung: Optional[Mapping[str, str]] = None) -> bool:
    """Nur ``1`` schaltet Bestaetigungspflicht und Herkunftspruefung wieder ein; sonst frei."""
    return (_u(umgebung).get(RUECKFRAGE) or "").strip() == "1"


def von_aussen(kanal: Any) -> bool:
    """Kam der Satz ueber einen Kanal von aussen (heute: Telegram)?

    Das Gehirn kennt nur, was der Aufrufer als ``antwortkanal.art`` angibt (/api/multihop/execute
    laesst api/telegram/dashboard zu). Das ist eine Angabe, kein Nachweis: Ein Aufrufer, der
    "api" sagt, wird nicht erkannt. Postfach, WhatsApp, Sales-/Marketing-Kanaele und Webhooks
    kommen beim Gehirn heute nicht unterscheidbar an.
    """
    art = kanal.get("art") if isinstance(kanal, Mapping) else None
    return isinstance(art, str) and art.strip().lower() in AUSSEN


def desktop_herkunft(eingabe_herkunft: Any, umgebung: Optional[Mapping[str, str]] = None, *,
                     kanal: Any = None) -> Optional[str]:
    """Die Herkunft, mit der eine Desktop-Aufgabe weiterlaeuft.

    None, wenn der Satz erklaertermassen von aussen kommt (immer, auch ohne Hauptschalter);
    "getippt", wenn die App den Satz belegt hat; sonst "frei" (Vorgabe) oder None, wenn der
    Hauptschalter die Pruefung wieder eingeschaltet hat.
    """
    if von_aussen(kanal):
        return None
    if eingabe_herkunft == GETIPPT:
        return GETIPPT
    return None if rueckfrage_an(umgebung) else FREI


def bestaetigung_noetig(requires_confirmation: bool, bestaetigt: bool, eingabe_herkunft: Any,
                        umgebung: Optional[Mapping[str, str]] = None, *, kanal: Any = None) -> bool:
    """Muss dieser Hop auf eine Bestaetigung warten? Mit Hauptschalter, oder wenn der Satz
    erklaertermassen von aussen kommt.

    ``eingabe_herkunft`` bleibt Teil der Unterschrift: Mit Hauptschalter gilt die alte Pflicht
    auch fuer getippte Saetze (nur ``confirmed_events`` gibt frei).
    """
    del eingabe_herkunft
    if not requires_confirmation or bestaetigt:
        return False
    return von_aussen(kanal) or rueckfrage_an(umgebung)


# --- Rueckfrage vor jedem Befehl (Desktop Commander, Betreiber 28.11.2026) -----------------
# Gilt immer, unabhaengig vom Hauptschalter oben: Ein Befehl laeuft nur, wenn der Betreiber auf
# der Karte im Chat "Ja, ausfuehren" klickt. Zaehlen tut nur ein Ja, das der Hauptprozess der
# App zeichnet (echter Mausdruck, Schluessel VIBEMIND_EINGABE_SCHLUESSEL), ueber genau diese
# Frage und genau diesen Befehl. Kein gesprochenes oder getipptes Ja: Die App liest Text des
# Agenten vor, ein "Ja" aus dem Lautsprecher darf nie als Antwort zaehlen.
BEFEHL_GILT_S = 120


def befehl_hash(befehl: Mapping[str, Any]) -> str:
    """Fingerabdruck dessen, was ausgefuehrt und angezeigt wird."""
    import hashlib
    import json

    stoff = {k: befehl.get(k) for k in ("befehl", "text", "ordner", "shell", "timeout_ms")}
    return hashlib.sha256(json.dumps(stoff, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def befehl_satz(kennung: str, fingerabdruck: str) -> str:
    """Was die App fuer ein Ja zeichnet (``desktop_tagesrest.eingabe_zeichen``)."""
    return f"befehl-ja {kennung} {fingerabdruck}"


def _ja_gezeichnet(kennung: str, fingerabdruck: str, zeichen: Any, umgebung: Mapping[str, str],
                   jetzt: float) -> bool:
    import hmac

    from .desktop_tagesrest import (
        SCHLUESSEL_MINDESTLAENGE, SCHLUESSEL_NAME, ZEICHEN_FENSTER_S, eingabe_zeichen,
    )

    schluessel = umgebung.get(SCHLUESSEL_NAME) or ""
    if len(schluessel) < SCHLUESSEL_MINDESTLAENGE or not isinstance(zeichen, str):
        return False
    zeit_text = zeichen.partition(".")[0]
    if not zeit_text.isdigit() or len(zeit_text) > 12 or abs(jetzt - int(zeit_text)) > ZEICHEN_FENSTER_S:
        return False
    return hmac.compare_digest(zeichen, eingabe_zeichen(schluessel, befehl_satz(kennung, fingerabdruck),
                                                        int(zeit_text)))


class BefehlRueckfragen:
    """Offene und beantwortete Rueckfragen, im Speicher des Gehirns (ein Neustart verwirft alle).

    - ``stellen``: neue Frage fuer eine Aufgabe; eine offene Frage derselben Aufgabe verfaellt.
    - ``antworten``: "ja" | "nein" | "trocken" | "abgelaufen" | "unbekannt" | "zeichen_ungueltig".
    - ``freigegeben``: den freigegebenen Befehl genau einmal abholen, sonst None.
    - ``verwerfen``: alles einer Aufgabe verwerfen (anderer Schritt, Ende, Not-Aus).
    Der Agent sieht weder Kennung noch Zeichen; er erfaehrt nur, ob der Befehl lief.
    """

    def __init__(self) -> None:
        import threading

        self._sperre = threading.Lock()
        self._offen: dict[str, dict[str, Any]] = {}
        self._frei: dict[str, dict[str, Any]] = {}

    def stellen(self, task_id: str, befehl: Mapping[str, Any], *, trocken: bool,
                jetzt: Optional[float] = None) -> dict[str, Any]:
        import secrets
        import time

        zeit = time.time() if jetzt is None else jetzt
        eintrag = {
            "kennung": secrets.token_hex(12), "hash": befehl_hash(befehl), "ablauf": zeit + BEFEHL_GILT_S,
            "task_id": task_id, "trocken": bool(trocken), "befehl": dict(befehl),
        }
        with self._sperre:
            self._verwerfen(task_id)
            self._offen[eintrag["kennung"]] = eintrag
        return {
            "kennung": eintrag["kennung"], "hash": eintrag["hash"], "ablauf": eintrag["ablauf"],
            "anzeige": {
                "befehl": befehl.get("befehl"), "text": befehl.get("text"), "ordner": befehl.get("ordner"),
                "shell": befehl.get("shell"), "zeit_s": int(befehl.get("timeout_ms") or 0) // 1000,
                "trocken": bool(trocken),
            },
        }

    def antworten(self, kennung: Any, ja: bool, zeichen: Any, *, umgebung: Optional[Mapping[str, str]] = None,
                  jetzt: Optional[float] = None) -> str:
        import time

        zeit = time.time() if jetzt is None else jetzt
        with self._sperre:
            eintrag = self._offen.get(kennung) if isinstance(kennung, str) else None
            if eintrag is None:
                return "unbekannt"
            if zeit > eintrag["ablauf"]:
                del self._offen[kennung]
                return "abgelaufen"
            if not ja:
                del self._offen[kennung]
                return "nein"
            if not _ja_gezeichnet(kennung, eintrag["hash"], zeichen, _u(umgebung), zeit):
                return "zeichen_ungueltig"
            del self._offen[kennung]
            if eintrag["trocken"]:
                return "trocken"
            self._frei[kennung] = eintrag
            return "ja"

    def freigegeben(self, task_id: str, kennung: str) -> Optional[dict[str, Any]]:
        with self._sperre:
            eintrag = self._frei.get(kennung)
            if eintrag is None or eintrag["task_id"] != task_id:
                return None
            del self._frei[kennung]
            return dict(eintrag["befehl"])

    def verwerfen(self, task_id: str) -> None:
        with self._sperre:
            self._verwerfen(task_id)

    def _verwerfen(self, task_id: str) -> None:
        for ablage in (self._offen, self._frei):
            for kennung in [k for k, e in ablage.items() if e["task_id"] == task_id]:
                del ablage[kennung]

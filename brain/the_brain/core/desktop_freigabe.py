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

``VIBEMIND_DESKTOP_NUR_GETIPPT=1`` (Betreiber 01.12.2026: "Ja, nur getippte") schaltet NUR die Herkunft
zurueck: Eine Desktop-Aufgabe (``desktop_task_start`` und damit die Schleife, auch ueber
``desktop_skill``) startet nur aus einem Satz, den die App als getippt belegt. Die
Bestaetigungspflicht bleibt davon unberuehrt, also weiter aus. Seit echte Klicks an sind, konnte
sonst jede Quelle, deren Satz im Gehirn zu einer Desktop-Aufgabe fuehrt, den Rechner bedienen.
Seit 01.12.2026 gilt der Schalter auch fuer den festen App-Start ("Öffne den Editor", "Hol Chrome
nach vorn"; ``app_start_erlaubt``): Ein App-Start bedient den Rechner (Lauf 50: der Editor kam mit
einem wiederhergestellten Reiter voller Zugangsdaten hoch). Geprueft wird an ZWEI Stellen: im
Planausfuehrer (``ist_app_start``: jede Schreibung des Ziels und die Faehigkeit) und in
``core.desktop_app.app`` selbst. Dort gilt: ohne Herkunft im Aufruf ist der Start mit Schalter zu.
Nicht betroffen: die festen Lesesaetze und der Hand-Klick (der traegt sein eigenes Zeichen der App).

Seit 23.12.2026 gilt bei beiden Schaltern für Desktop-Aufgaben neben "getippt" auch "gesprochen_belegt":
ein Satz, den der örtliche Sprachdienst mit eigenem Schlüssel belegt (``desktop_sprache.gesprochen_pruefen``).
Die unbelegte Angabe "gesprochen" bleibt gesperrt, und der feste App-Start verlangt weiter "getippt".

Die Werte werden bei jedem Aufruf frisch aus der Umgebung gelesen.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

RUECKFRAGE = "VIBEMIND_DESKTOP_RUECKFRAGE"
NUR_GETIPPT = "VIBEMIND_DESKTOP_NUR_GETIPPT"
GETIPPT = "getippt"
# Nur mit Zeichen des Sprachdienstes; "gesprochen" allein ist eine Angabe des Aufrufers.
GESPROCHEN = "gesprochen_belegt"
FREI = "frei"
# Herkuenfte, mit denen eine Desktop-Aufgabe weiterlaufen darf.
ZUGELASSEN = (GETIPPT, GESPROCHEN, FREI)
# Antwortkanaele von aussen: Saetze daher loesen nie eine Desktop-Aufgabe aus.
AUSSEN = ("telegram",)


def _u(umgebung: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if umgebung is None else umgebung


def rueckfrage_an(umgebung: Optional[Mapping[str, str]] = None) -> bool:
    """Nur ``1`` schaltet Bestaetigungspflicht und Herkunftspruefung wieder ein; sonst frei."""
    return (_u(umgebung).get(RUECKFRAGE) or "").strip() == "1"


def nur_getippt_an(umgebung: Optional[Mapping[str, str]] = None) -> bool:
    """Nur ``1`` verlangt fuer Desktop-Aufgaben den Beleg "getippt"; die Bestaetigung bleibt, wie sie ist."""
    return (_u(umgebung).get(NUR_GETIPPT) or "").strip() == "1"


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
    "getippt", wenn die App den Satz belegt hat; "gesprochen_belegt", wenn es der Sprachdienst
    war; sonst "frei" (Vorgabe) oder None, wenn der Hauptschalter oder der Schalter
    ``VIBEMIND_DESKTOP_NUR_GETIPPT`` die Pruefung eingeschaltet hat.
    """
    if von_aussen(kanal):
        return None
    if eingabe_herkunft in (GETIPPT, GESPROCHEN):
        return eingabe_herkunft
    return None if (rueckfrage_an(umgebung) or nur_getippt_an(umgebung)) else FREI


APP_START_ZIEL = "direct:core.desktop_app:app"
APP_START_ABLEHNUNG = "desktop.app: nur aus getippter Eingabe"
APP_START_FAEHIGKEIT = "desktop_app"
APP_START_MODUL = "desktop_app"


def ist_app_start(ziel: Any, faehigkeit: Any = None) -> bool:
    """Fuehrt dieser Sprung zum festen App-Start, egal wie das Ziel geschrieben ist?

    Die Sperre hing am genauen Zielnamen (Befund der Sicherheitspruefung, 01.12.2026). Erkannt wird:
    die Faehigkeit ``desktop_app``; jedes ``direct:``-Ziel, dessen Modul ``desktop_app`` heisst
    (``core.desktop_app``, ``the_brain.core.desktop_app``, andere Schreibung, anderer
    Funktionsname); jedes ``mcp:``-Ziel, dessen Werkzeug ``desktop_app`` ist. Wirft nie.
    """
    try:
        if isinstance(faehigkeit, str) and faehigkeit.strip().lower() == APP_START_FAEHIGKEIT:
            return True
        if not isinstance(ziel, str):
            return False
        teile = [t.strip().lower() for t in ziel.strip().split(":")]
        if teile[0] == "direct" and len(teile) >= 2:
            return teile[1].replace("/", ".").replace("\\", ".").split(".")[-1] == APP_START_MODUL
        if teile[0] == "mcp" and len(teile) >= 4:
            return teile[-1] == APP_START_FAEHIGKEIT
        return False
    except Exception:  # noqa: BLE001 - im Zweifel als App-Start behandeln
        return True


def app_start_erlaubt(eingabe_herkunft: Any, umgebung: Optional[Mapping[str, str]] = None,
                      kanal: Any = None) -> bool:
    """Darf der feste App-Start laufen? Ohne ``VIBEMIND_DESKTOP_NUR_GETIPPT=1`` wie bisher immer.

    Mit Schalter nur aus einem Satz, den die App als getippt belegt, und nie aus einem Kanal von aussen.
    Der Hauptschalter (Bestaetigungspflicht) aendert am App-Start nichts.
    """
    if not nur_getippt_an(umgebung):
        return True
    return eingabe_herkunft == GETIPPT and not von_aussen(kanal)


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

"""Kleiner Schau- und Testserver fuer die gemeinsame Chat-Leiste (Stufe 1, 08.12.2026): der echte Router der
Oberflaeche, aber `daten.*` durch erfundene Daten im Prozess ersetzt. Kein Modell, kein Dienst, keine Datenbank:
gesendete Bitten landen in einem kleinen Speicher hier (sie laufen durch den echten Verteiler, nur das Anlegen ist
ersetzt). Firmen `alpha` und `beta`, alle Texte erfunden.

Testhilfe, kein Produktcode. Der Import ersetzt nichts und startet nichts: erst `app()` ersetzt `daten.*`, erst
`starten()` bindet einen Port (nur 127.0.0.1); die Stopp-Funktion haelt den Server an und stellt alles zurueck.

    adresse, stopp = starten()      # Browser mit KOPF (Bearer) auf adresse + "/oberflaeche/plan"
    ...
    stopp()
"""
from __future__ import annotations

import copy
import os
import socket
import threading
import time
import uuid
from typing import Callable

from fastapi import FastAPI

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.chat import verteiler
from spaces.zugang import einlass

SCHLUESSEL = "schau-schluessel-leiste"         # erfunden, nur fuer diesen Prozess
KOPF = {"Authorization": f"Bearer {SCHLUESSEL}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}, {"id": "beta", "name": "Beta KG", "aktiv": True}]
EINRICHTUNG = "neu-0001"
EINRICHTUNGEN = [{"id": EINRICHTUNG, "name": "Beispiel Werkstatt", "aktiv": False, "einrichtung": "laeuft"}]
UEBERGABE_ELTERN = "bitte:r1"

# Zeilen wie marketing.chat_verlauf sie liefert (vor assistent._zeile)
VERLAUF = [
    {"kennung": "marke:m1", "bereich": "marke", "bezug": {}, "quelle": "leiste",
     "nachricht": "Mach die Farben etwas wärmer", "antwort": "Ein Vorschlag liegt oben auf der Markenseite.",
     "hinweise": ["Kontrast geprüft"], "status": "fertig", "angelegt": [], "eltern": None, "kann": ["rueckgaengig"],
     "erstellt_am": "2026-12-08T09:00:00+00:00"},
    {"kennung": UEBERGABE_ELTERN, "bereich": "reels", "bezug": {"bereich": "reels"}, "quelle": "leiste",
     "nachricht": "Plane den Frühlingsclip für April ein",
     "antwort": "Das gehört in den Kampagnenplan. Ich gebe es dorthin weiter.", "hinweise": [], "status": "fertig",
     "angelegt": [], "eltern": None, "kann": [], "erstellt_am": "2026-12-08T09:05:00+00:00"},
    {"kennung": "bitte:r2", "bereich": "plan", "bezug": {"bereich": "plan"}, "quelle": "uebergabe",
     "nachricht": "Termin für den Frühlingsclip im April", "antwort": "Termin am 14. April vorgeschlagen.",
     "hinweise": ["Wartet auf dein Ja im Plan"], "status": "fertig", "eltern": UEBERGABE_ELTERN, "kann": [],
     "angelegt": [{"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-04"}, "titel": "Frühlingsclip"}],
     "erstellt_am": "2026-12-08T09:06:00+00:00"},
]
# Runden der laufenden Einrichtung (daten.marke(EINRICHTUNG)["auftraege"])
EINRICHTUNG_RUNDEN = [
    {"id": "dddddddd-4444-4444-8444-444444444444", "art": "chat", "nachricht": "Wir heißen Beispiel Werkstatt",
     "antwort": "Notiert. Wie lautet die Anschrift?", "hinweise": [], "status": "fertig"},
]

_sperre = threading.Lock()
_stand: dict = {}
_ersetzt: dict[str, object] = {}
_einlass_ersetzt = False


def zuruecksetzen() -> None:
    """Speicher auf den Anfang: der erfundene Verlauf fuer alpha, nichts fuer beta, Lesen heil."""
    with _sperre:
        _stand.clear()
        _stand.update({"verlauf": {"alpha": copy.deepcopy(VERLAUF), "beta": []},
                       "einrichtung": copy.deepcopy(EINRICHTUNG_RUNDEN), "bitten": [], "stopps": [],
                       "lesen_kaputt": False,
                       "verzoegerung": 0.0, "ablehnen": ""})


def gesendet() -> list[dict]:
    """Was die Leiste angelegt hat (Felder wie an marketing.chat_bitten), in Reihenfolge."""
    with _sperre:
        return copy.deepcopy(_stand.get("bitten", []))


def einrichtung_gesendet() -> list[str]:
    """Saetze, die in der laufenden Einrichtung an den Marken-Assistenten gingen."""
    with _sperre:
        return [z["nachricht"] for z in _stand.get("einrichtung", []) if z not in EINRICHTUNG_RUNDEN]


def lesen_kaputt(wert: bool = True) -> None:
    """Der Verlauf wird unlesbar (wie eine Datenbank, die nicht antwortet) bzw. wieder lesbar."""
    with _sperre:
        _stand["lesen_kaputt"] = bool(wert)


def senden_verzoegern(sekunden: float) -> None:
    """Das Anlegen einer Bitte dauert so lange (ein langsamer Server); 0 = sofort."""
    with _sperre:
        _stand["verzoegerung"] = max(0.0, float(sekunden))


def senden_ablehnen(grund: str) -> None:
    """Jede weitere Bitte lehnt der Datenzugang mit diesem Grund ab (422 mit grund); "" = wieder annehmen."""
    with _sperre:
        _stand["ablehnen"] = str(grund)


def zeile_anfuegen(nachricht: str, antwort: str, mandant: str = "alpha") -> None:
    """Eine fertige Runde erscheint im Verlauf, als haette ein Bereich sie gerade abgeschlossen."""
    with _sperre:
        _stand["verlauf"].setdefault(mandant, []).append({
            "kennung": f"bitte:{uuid.uuid4()}", "bereich": "reels", "bezug": {"bereich": "reels"}, "quelle": "leiste",
            "nachricht": nachricht, "antwort": antwort, "hinweise": [], "status": "fertig", "angelegt": [],
            "eltern": None, "kann": [], "erstellt_am": "2026-12-08T09:10:00+00:00"})


def runde_laeuft(nachricht: str, art: str = "bitte", angelegt: list | None = None, mandant: str = "alpha") -> str:
    """Eine laufende Runde (in_arbeit, kann stoppen) erscheint im Verlauf: art "bitte" (eine Bitte, Bereich plan)
    oder "newsletter" (Runde des Newsletter-Editors). Gibt die uuid hinter der Kennung zurueck."""
    rid = str(uuid.uuid4())
    bereich = "plan" if art == "bitte" else "newsletter"
    with _sperre:
        _stand["verlauf"].setdefault(mandant, []).append({
            "kennung": f"{art}:{rid}", "bereich": bereich, "bezug": {"bereich": bereich}, "quelle": "leiste",
            "nachricht": nachricht, "antwort": "", "hinweise": [], "status": "in_arbeit",
            "angelegt": copy.deepcopy(angelegt or []), "eltern": None, "kann": ["stoppen"],
            "erstellt_am": "2026-12-08T09:20:00+00:00"})
    return rid


def gestoppt() -> list[tuple[str, str]]:
    """(Firma, uuid) jeder Bitte, die die Leiste gestoppt hat, in Reihenfolge."""
    with _sperre:
        return list(_stand.get("stopps", []))


def alle_fertig(antwort: str = "Erledigt.") -> None:
    """Jede wartende Bitte wird fertig, als haette der Bereich geantwortet."""
    with _sperre:
        for zeilen in _stand.get("verlauf", {}).values():
            for z in zeilen:
                if z.get("status") in ("wartet", "offen", "in_arbeit"):
                    z.update({"status": "fertig", "antwort": antwort})


# --- Ersatz fuer daten.* ------------------------------------------------------------------------

def _chat_verlauf(mandant: str, limit: int = 40) -> list[dict]:
    with _sperre:
        if _stand.get("lesen_kaputt"):
            raise daten.DatenFehler("nicht_erreichbar")
        return copy.deepcopy(_stand["verlauf"].get(mandant, [])[-limit:])


def _anlegen(felder: dict) -> dict:
    bid = str(uuid.uuid4())
    with _sperre:
        _stand["bitten"].append(copy.deepcopy(felder))
        _stand["verlauf"].setdefault(felder["mandant"], []).append({
            "kennung": f"bitte:{bid}", "bereich": felder["bereich"], "bezug": felder["bezug"],
            "quelle": felder["quelle"], "nachricht": felder["nachricht"], "antwort": None, "hinweise": [],
            "status": "wartet", "angelegt": None, "eltern": felder["eltern"], "kann": ["stoppen"],
            "erstellt_am": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())})
    return {"id": bid, "status": "offen", "weitergereicht": None}


def _chat_bitte(mandant: str, bezug: object, nachricht: str, quelle: str = "leiste") -> str:
    with _sperre:
        warten, grund = _stand.get("verzoegerung", 0.0), _stand.get("ablehnen", "")
    if warten:
        time.sleep(warten)                  # laeuft im Threadpool des Servers, wie der echte Datenzugriff
    if grund:
        raise daten.DatenFehler("abgelehnt", grund)
    return verteiler.annehmen(_anlegen, mandant, bezug, nachricht, quelle=quelle)


def _chat_bitte_stoppen(mandant: str, bid: str) -> str:
    """Wie chat_bitte_stoppen (107) zusammen mit dem Ende der Runde: die Bitte der Firma endet sofort als "Gestoppt"
    (in der echten Datenbank setzt erst fertig des Arbeiters diesen Stand). Fremd oder unbekannt: abgelehnt."""
    with _sperre:
        _stand["stopps"].append((mandant, bid))
        for z in _stand["verlauf"].get(mandant, []):
            if z.get("kennung") == f"bitte:{bid}":
                z.update({"status": "fehler", "antwort": "Gestoppt", "kann": []})
                return "fehler"
    raise daten.DatenFehler("abgelehnt", "Unbekannte Bitte")


def _marke(mandant: str) -> dict:
    with _sperre:
        if mandant == EINRICHTUNG:
            return {"name": "Beispiel Werkstatt", "laeuft": False, "einrichtung": "laeuft",
                    "einrichtung_stand": {}, "vorschlag": None, "auftraege": copy.deepcopy(_stand["einrichtung"])}
    return {"name": "Alpha GmbH" if mandant == "alpha" else "Beta KG", "laeuft": False, "auftraege": []}


def _marke_chat(mandant: str, nachricht: str) -> str:
    if mandant != EINRICHTUNG:
        raise daten.DatenFehler("abgelehnt", "Keine laufende Einrichtung.")
    rid = str(uuid.uuid4())
    with _sperre:
        _stand["einrichtung"].append({"id": rid, "art": "chat", "nachricht": nachricht, "antwort": "",
                                      "hinweise": [], "status": "offen"})
    return rid


def _nie(**_werte):
    # Sicherung: was hier nicht ersetzt ist, erreicht keinen echten Dienst
    raise daten.DatenFehler("nicht_erreichbar")


def _ersatz() -> dict[str, object]:
    leer = {"newsletter": [], "plan": [], "kampagnen": [], "reels": [], "podcast": [], "geteilt": [],
            "bilder": [], "material": {}, "werke": []}
    werte: dict[str, object] = {name: (lambda *_w, _x=wert, **_k: copy.deepcopy(_x)) for name, wert in leer.items()}
    werte.update({
        "_rufen": lambda _funktion, **_werte: _nie(),
        "firmen": lambda: copy.deepcopy(FIRMEN),
        "einrichtungen": lambda: copy.deepcopy(EINRICHTUNGEN),
        "uebergaben": lambda *_w, **_k: {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 0},
        "reels_bleiben_bei_sales": lambda *_w, **_k: set(),
        "chat_verlauf": _chat_verlauf, "chat_bitte": _chat_bitte, "marke": _marke, "marke_chat": _marke_chat,
        "chat_bitte_stoppen": _chat_bitte_stoppen,
        # Reiter "Alle Marken" (Markenseite Stufe 1): die beiden Firmen als Marken, ohne Profil
        "marken_alle": lambda: [{**f, "einrichtung": None, "profil": None, "pflichtteil": {}} for f in FIRMEN],
    })
    return werte


def _ersetzen() -> None:
    global _einlass_ersetzt
    for name, wert in _ersatz().items():
        if name not in _ersetzt:
            _ersetzt[name] = getattr(daten, name)
        setattr(daten, name, wert)
    if huelle.SCHLUESSEL_ENV not in _ersetzt:
        _ersetzt[huelle.SCHLUESSEL_ENV] = os.environ.get(huelle.SCHLUESSEL_ENV)
    os.environ[huelle.SCHLUESSEL_ENV] = SCHLUESSEL
    # Einlass fest auf "aus": nur der feste Schluessel, keine Frage an einen Zugangsdienst
    stufe = einlass.Einstellungen("marketing", "aus", "", "")
    huelle.einlass_setzen(einlass.Einlass(stufe, holen=lambda *_w: (401, b"{}"), melder=lambda _zeile: None))
    _einlass_ersetzt = True


def zurueckstellen() -> None:
    """daten.*, den Schluessel in der Umgebung und den Einlass wie vor app()."""
    global _einlass_ersetzt
    for name, wert in list(_ersetzt.items()):
        if name == huelle.SCHLUESSEL_ENV:
            if wert is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = str(wert)
        else:
            setattr(daten, name, wert)
    _ersetzt.clear()
    if _einlass_ersetzt:
        huelle.einlass_setzen(None)
        _einlass_ersetzt = False


def app() -> FastAPI:
    """Router der Oberflaeche mit erfundenen Daten (ersetzt daten.* im Prozess; zurueck mit zurueckstellen())."""
    zuruecksetzen()
    _ersetzen()
    anwendung = FastAPI()
    anwendung.include_router(oberflaeche.router)
    return anwendung


def starten(port: int = 0) -> tuple[str, Callable[[], None]]:
    """Server auf 127.0.0.1 in einem Faden; gibt die Adresse und die Stopp-Funktion zurueck."""
    import uvicorn

    sockel = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sockel.bind(("127.0.0.1", port))
    server = uvicorn.Server(uvicorn.Config(app(), log_level="warning", lifespan="off"))
    faden = threading.Thread(target=server.run, kwargs={"sockets": [sockel]}, name="leiste-schau", daemon=True)
    faden.start()
    ende = time.monotonic() + 15
    while not server.started and faden.is_alive() and time.monotonic() < ende:
        time.sleep(0.02)
    adresse = f"http://127.0.0.1:{sockel.getsockname()[1]}"

    def stopp() -> None:
        server.should_exit = True
        faden.join(timeout=10)
        sockel.close()
        zurueckstellen()

    if not server.started:
        stopp()
        raise RuntimeError("leiste_schau: Server ist nicht gestartet")
    return adresse, stopp

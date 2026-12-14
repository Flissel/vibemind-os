"""Die fremden Oberflaechen der Seite: heute nur die Live-Vorschau (noVNC).

"Auftraege" und "Vibe-Coder" sind Ansichten der Seite selbst; die Live-Vorschau
ist ein Rahmen auf eine lokale Adresse. Hier steht diese Adresse und ob dort
gerade etwas zu sehen ist. Nur Adressen auf diesem Rechner sind erlaubt; alles
andere faellt auf die Vorgabe zurueck.

Die Vorschau gilt nur als laufend, wenn noVNC antwortet, die Sandbox laeuft und
ihr eingehaengter Ordner zu einem Auftrag der Liste gehoert (der Liste der Marke der Anfrage). Sonst zeigt die
Seite eine Karte statt eines Rahmens (Pruefung 28.11.: eine Sandbox auf einem
fremden Ordner zeigte eine rohe noVNC-Seite ohne Hinweis, welche App das ist).

Eingebunden wird ``vnc_lite.html``: nur das Bild, ohne die Bedienleiste von
``vnc.html`` (Shutdown, Reboot, Reset, Zwischenablage, Einstellungen).

Bis 28.11. gab es hier noch "Vibe-Coder" und "Engine" als Rahmen auf :5180, die
fremde Oberflaeche aus ``coding-engine/web-app/front``. Sie lief nicht und wird
nicht mehr eingebunden (Entscheid des Betreibers, P6 a).

Laeuft die Sandbox auf der VM (``vorschau.auf_vm``), bleibt die Adresse dieselbe: der Dienst haelt
einen ssh-Tunnel von 127.0.0.1 am PC zur VM. Fehlt er, obwohl die Sandbox laeuft, zieht ihn der
naechste Blick der Seite nach. Scheitert ein Start dort (Speicher, Einstellung, Tunnel), nennt die
Karte den Grund.
"""

from __future__ import annotations

import http.client
import os
import socket
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from spaces.coding import pipeline, vorschau

KEINE = "Gerade läuft keine Vorschau."
PRUEFUNG_HINWEIS = "Der App-Tester bedient die App gerade. Bitte nicht klicken."
VORGABEN = (
    ("vorschau", "Live-Vorschau", "CODING_OBERFLAECHE_VORSCHAU",
     "http://localhost:6090/vnc_lite.html?scale=true", KEINE),
)
ERLAUBTE_HOSTS = {"localhost", "127.0.0.1"}


def _lokal(url: Optional[str]) -> Optional[urllib.parse.SplitResult]:
    if not url:
        return None
    teile = urllib.parse.urlsplit(url.strip())
    if teile.scheme != "http" or teile.hostname not in ERLAUBTE_HOSTS or not teile.port:
        return None
    return teile


def adressen() -> List[Dict[str, str]]:
    """Name, Titel, Adresse und Satz je Knopf, Umgebung vor Vorgabe (auch mit der VM: der Tunnel endet lokal)."""
    ergebnis = []
    for name, titel, variable, vorgabe, satz in VORGABEN:
        eigene = os.environ.get(variable)
        url = eigene.strip() if _lokal(eigene) else vorgabe
        ergebnis.append({"name": name, "titel": titel, "url": url, "satz_aus": satz})
    return ergebnis


def antwortet(url: str, warten: float = 0.3, lesen: float = 2.0) -> bool:
    """Liefert die Adresse wirklich eine Seite (HTTP 200 mit Inhalt)? Ein offener Port allein reicht nicht.

    Mit der Sandbox auf der VM lauscht am PC der ssh-Tunnel, sobald er steht, auch wenn noVNC im
    Container noch startet; ein blosser Verbindungsaufbau gelang dann, der Rahmen lud zu frueh und
    blieb schwarz (leere Antwort). ``warten`` gilt fuer den Verbindungsaufbau, ``lesen`` fuer die Antwort.
    """
    teile = _lokal(url)
    if teile is None:
        return False
    try:
        sock = socket.create_connection((teile.hostname, teile.port), timeout=warten)
    except OSError:
        return False
    verbindung = http.client.HTTPConnection(teile.hostname, teile.port, timeout=lesen)
    verbindung.sock = sock
    try:
        sock.settimeout(lesen)
        verbindung.request("GET", urllib.parse.urlunsplit(("", "", teile.path or "/", teile.query, "")))
        antwort = verbindung.getresponse()
        return antwort.status == 200 and bool(antwort.read(1))
    except (OSError, http.client.HTTPException):
        return False
    finally:
        verbindung.close()


def _gleich(a: str, b: str) -> bool:
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def _auftrag_zu(ordner: str, org: Optional[str] = None) -> Optional[Dict[str, Any]]:
    for auftrag in pipeline._alle(org):
        ziel = auftrag.get("zielordner")
        if ziel and _gleich(str(ziel), ordner):
            return auftrag
    return None


def _wann() -> str:
    if vorschau.auf_vm():
        fehler = vorschau.vm_fehler()
        if fehler:
            return fehler
        versuch = vorschau.letzter_versuch
        if versuch and not versuch.get("gestartet"):
            return f"Der letzte Start auf der VM ging nicht: {versuch.get('grund')}"
    if vorschau.an():
        return "Sie startet von selbst, sobald ein Lauf die Abnahme besteht."
    return "Der Autostart der Vorschau ist aus; sie startet erst, wenn er eingeschaltet ist."


def _vorschau(eintrag: Dict[str, Any], org: Optional[str] = None) -> Dict[str, Any]:
    aus = {**eintrag, "laeuft": False, "auftrag": None, "hinweis": _wann()}
    if not antwortet(eintrag["url"]):
        # Auf der VM: fehlt nur der Tunnel, wird er nachgezogen; ist die Sandbox weg, endet er (alle 30 s).
        vorschau.tunnel_nachziehen()
        return aus
    sandbox = vorschau.lage()
    if not sandbox["laeuft"] and vorschau.auf_vm() and vorschau.tunnel_laeuft():
        vorschau.tunnel_stoppen()  # die Sandbox ist weg; kein Tunnel ins Leere
    if not sandbox["laeuft"] or not sandbox["ordner"]:
        return aus
    auftrag = _auftrag_zu(sandbox["ordner"], org)
    if auftrag is None:
        return {**aus, "hinweis": "In der Sandbox liegt keine App eines Laufs aus der Liste. " + _wann()}
    pruefung = auftrag.get("pruefung") if isinstance(auftrag.get("pruefung"), dict) else {}
    hinweis = PRUEFUNG_HINWEIS if pruefung.get("zustand") == "in_pruefung" else None
    return {**eintrag, "laeuft": True, "hinweis": hinweis,
            "auftrag": {"id": auftrag.get("id"), "titel": auftrag.get("titel") or auftrag.get("id")}}


def stand(org: Optional[str] = None) -> List[Dict[str, Any]]:
    """Die Oberflaechen. Die Sandbox ist geteilt; mit ``org`` nennt die Vorschau nur einen Auftrag dieser Marke. Liegt
    darin die App einer anderen Marke, sieht die Anfrage dieselbe Karte wie fuer eine fremde App (kein Rahmen,
    weder Kennung noch Titel des Auftrags)."""
    return [_vorschau(e, org) if e["name"] == "vorschau" else {**e, "laeuft": antwortet(e["url"])} for e in adressen()]


def rahmen_quellen() -> str:
    """Ursprünge für frame-src in der CSP: genau die konfigurierten Adressen."""
    quellen = []
    for eintrag in adressen():
        teile = urllib.parse.urlsplit(eintrag["url"])
        ursprung = f"{teile.scheme}://{teile.netloc}"
        if ursprung not in quellen:
            quellen.append(ursprung)
    return " ".join(quellen)

"""Weiterleitung ``pc_browser``: Zentrale -> Browser-Brücke am PC (derselbe Rechner wie die PC-Suche, Port 8159).

Schickt ``POST /befehle`` mit ``{"befehle": [...], "zweck": "..."}``; am PC bestätigt der Betreiber, dann läuft
Chrome dort. Ist der PC aus, kommt nach höchstens 3 s Verbindungsaufbau ``PC_AUS_MELDUNG``. Steht die Verbindung,
aber der Dienst antwortet nicht binnen 170 s (Bestätigung am PC und langsame Seiten eingerechnet), heißt es
``PC_ANTWORTET_NICHT``. Hier wird nur die Form geprüft; welche Befehle und Adressen erlaubt sind, entscheidet der PC,
und seine ``meldung`` geht unverändert an den Agenten. Der Schlüssel geht nur als Kopfzeile ``X-PC-Browser-Key``
hinaus und erscheint nie im Ergebnis; Fehler nennen nur den Ausnahme-Typ.
"""
from __future__ import annotations

import urllib.parse

from pc_suche_relay import HttpPostJson, KeineAntwort, http_post_json

PC_AUS_MELDUNG = "PC ist aus – im Chrome am PC kann ich gerade nichts öffnen."
PC_ANTWORTET_NICHT = "PC antwortet nicht – der Browser-Dienst hängt oder die Seite lädt zu lange."
NICHT_EINGERICHTET = "Die Browser-Brücke ist nicht eingerichtet."
ABGELEHNT = "Die Browser-Brücke lehnt ab."

CONNECT_TIMEOUT_S = 3.0
READ_TIMEOUT_S = 170.0
PORT = 8159
KOPFZEILE = "X-PC-Browser-Key"
MAX_BEFEHLE = 10
MAX_ZWECK = 200


def url_aus_suche(pc_suche_url: str) -> str:
    """Adresse der Browser-Brücke: Schema und Rechner aus der Adresse der PC-Suche, Port ``PORT``, kein Pfad."""
    teile = urllib.parse.urlsplit((pc_suche_url or "").strip())
    rechner = teile.hostname or ""
    if ":" in rechner:          # IPv6 braucht in der Adresse eckige Klammern
        rechner = f"[{rechner}]"
    return f"{teile.scheme or 'http'}://{rechner}:{PORT}"


def _form_fehler(befehle: object, zweck: object) -> str | None:
    if (not isinstance(befehle, list) or not 1 <= len(befehle) <= MAX_BEFEHLE
            or not all(isinstance(b, str) for b in befehle)):
        return f"befehle muss eine Liste aus 1 bis {MAX_BEFEHLE} Texten sein."
    if not isinstance(zweck, str) or not 1 <= len(zweck.strip()) <= MAX_ZWECK:
        return f"zweck muss 1 bis {MAX_ZWECK} Zeichen haben."
    return None


def pc_browser(befehle: list[str], zweck: str, *, url: str, schluessel: str | None,
               post: HttpPostJson = http_post_json) -> dict:
    """Schickt die Befehle an die Browser-Brücke am PC und gibt deren Antwort für den Agenten zurück."""
    schluessel = (schluessel or "").strip()
    if not schluessel:
        return {"ok": False, "meldung": NICHT_EINGERICHTET}
    fehler = _form_fehler(befehle, zweck)
    if fehler:
        return {"ok": False, "meldung": fehler}
    koerper = {"befehle": befehle, "zweck": zweck.strip()}
    try:
        status, daten = post(f"{url.rstrip('/')}/befehle", {KOPFZEILE: schluessel}, koerper,
                             CONNECT_TIMEOUT_S, READ_TIMEOUT_S)
    except KeineAntwort:
        return {"ok": False, "pc_aus": False, "meldung": PC_ANTWORTET_NICHT}
    except OSError:
        # Verbindung abgelehnt oder zurückgesetzt, Zeitlimit beim Aufbau, kein Weg zum Rechner
        return {"ok": False, "pc_aus": True, "meldung": PC_AUS_MELDUNG}
    except Exception as e:  # noqa: BLE001 - nur der Typ, nie der Text
        return {"ok": False, "meldung": f"Browser-Brücke fehlgeschlagen: {type(e).__name__}"}
    if status == 403:
        return {"ok": False, "meldung": ABGELEHNT}
    if status in (200, 503) and isinstance(daten, dict):
        if status == 200 and daten.get("ok") is True:
            return {"ok": True, "ergebnisse": daten.get("ergebnisse") or [],
                    "abgeschnitten": bool(daten.get("abgeschnitten"))}
        if not daten.get("ok"):
            aus: dict = {"ok": False, "meldung": str(daten.get("meldung") or "Die Browser-Brücke meldet einen Fehler.")}
            if isinstance(daten.get("ergebnisse"), list):
                aus["ergebnisse"] = daten["ergebnisse"]
            return aus
    return {"ok": False, "meldung": f"Die Browser-Brücke antwortet {status}."}

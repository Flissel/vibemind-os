"""Datenzugang der Marketing-Oberflaeche: ruft die vorhandenen Pult-Funktionen derselben API im
Prozess auf (keine neue Tabelle, kein eigenes SQL). Die Pult-Funktionen pruefen weiter ihren
eigenen Schluessel (MARKETING_PULT_KEY); den reicht dieses Modul aus der Umgebung durch.

Stufe A liest nur; Stufe B schreibt ueber dieselben Pult-Funktionen (nie eigenes SQL).
Fehler werden zu DatenFehler mit einer Art, die die Seite in Worte fasst:
- nicht_verbunden: Pult-Schluessel fehlt oder passt nicht
- nicht_erreichbar: Datenbank oder Dienst antwortet nicht (Rohtext wird nie gezeigt)
- abgelehnt: die API lehnt die Anfrage mit Grund ab (z. B. unbekannte Firma)

Die Route-Funktionen haben FastAPI-Vorgaben (Query/Header) als Standardwerte; darum geht jeder
Aufruf hier mit allen Argumenten."""
from __future__ import annotations

import logging
import os
from typing import Callable

from fastapi import HTTPException

log = logging.getLogger(__name__)

PULT_ENV = "MARKETING_PULT_KEY"
REELS_MAX = 200     # Hoechstwert von /api/pult/video
PODCAST_MAX = 50


class DatenFehler(Exception):
    def __init__(self, art: str, grund: str = "", status: int = 0, antwort: dict | None = None):
        super().__init__(art)
        self.art = art
        self.grund = grund
        self.status = status            # bei "abgelehnt" aus der API: ihr Statuscode, sonst 0
        self.antwort = antwort or {}    # was die Datenbank dazu sagt (werkbank.NichtVerbessert), sonst leer


def _rufen(funktion: Callable, **werte):
    try:
        return funktion(**werte, x_pult_key=os.environ.get(PULT_ENV, "").strip())
    except HTTPException as f:
        detail = str(f.detail or "")
        if f.status_code == 401 or (f.status_code == 503 and detail.startswith("misconfigured")):
            raise DatenFehler("nicht_verbunden")
        if f.status_code >= 500:
            raise DatenFehler("nicht_erreichbar")
        raise DatenFehler("abgelehnt", detail[:300], f.status_code, getattr(f, "antwort", None))
    except DatenFehler:
        raise
    except Exception as f:  # noqa: BLE001 - nie den Rohtext zeigen, nur die Art ins Log
        log.warning("Marketing-Oberflaeche: Daten nicht lesbar (%s)", type(f).__name__)
        raise DatenFehler("nicht_erreichbar")


def _liste(antwort, feld: str) -> list[dict]:
    roh = antwort.get(feld) if isinstance(antwort, dict) else None
    return [z for z in roh if isinstance(z, dict)] if isinstance(roh, list) else []


def firmen() -> list[dict]:
    from spaces.marketing.api import medien_mandant
    return [f for f in _liste(_rufen(medien_mandant.mandanten_liste, einrichtung=False), "mandanten")
            if isinstance(f.get("id"), str)]


def firma_zeile(mid: str) -> dict | None:
    """Die Zeile einer Marke aus marketing.mandanten, gleich ob aktiv, in Einrichtung oder ruhend; None, wenn es
    sie nicht gibt (Welle 1b: die Marke aus dem Einlass). Liest dieselbe Liste wie firmen: ohne ?einrichtung nennt
    mandanten_liste jede Zeile, mit ?einrichtung=1 nur die laufenden Einrichtungen."""
    return next((f for f in firmen() if f["id"] == mid), None)


def newsletter(mandant: str) -> list[dict]:
    from spaces.marketing.api import pult
    return _liste(_rufen(pult.inhalte, mandant=mandant, art="newsletter", status=None), "inhalte")


def plan(mandant: str, von: str, bis: str) -> list[dict]:
    from spaces.marketing.api import plan as _plan
    return _liste(_rufen(_plan.pult_lesen, mandant=mandant, von=von, bis=bis), "eintraege")


def kampagnen(mandant: str) -> list[dict]:
    from spaces.marketing.api import kampagnen as _kampagnen
    return _liste(_rufen(_kampagnen.pult_lesen, mandant=mandant), "kampagnen")


def marke(mandant: str) -> dict:
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_stand, mandant=mandant, alle=False)
    return antwort if isinstance(antwort, dict) else {}


def reels(mandant: str, archiv: bool) -> list[dict]:
    from spaces.marketing.api import video
    return _liste(_rufen(video.pult_liste, mandant=mandant, limit=REELS_MAX, archiv=archiv), "auftraege")


def podcast(mandant: str) -> list[dict]:
    from spaces.marketing.api import ton
    return _liste(_rufen(ton.pult_liste, mandant=mandant, limit=PODCAST_MAX), "auftraege")


# --- Stufe B, Tag 1: Vorlagen und Vorschau (schreibt nur einen Entwurf, versendet nichts) --------

def _html(antwort) -> str:
    """Body einer HTMLResponse der Pult-Vorschau; alles andere (z. B. PDF) ist hier ein Fehler."""
    roh = getattr(antwort, "body", None)
    art = str(getattr(antwort, "media_type", "") or "")
    if not isinstance(roh, (bytes, bytearray)) or not art.startswith("text/html"):
        raise DatenFehler("nicht_erreichbar")
    return bytes(roh).decode("utf-8", errors="replace")


def vorlagen(mandant: str) -> list[dict]:
    """Freigegebene Vorlagen dieser Firma (eigene und fuer alle)."""
    from spaces.marketing.api import pult
    return [v for v in _liste(_rufen(pult.vorlagen, mandant=mandant, status="freigegeben"), "vorlagen")
            if isinstance(v.get("name"), str)]


def vorlage_vorschau(mandant: str, name: str, fmt: str) -> str:
    """Vorschau einer Vorlage, gefuellt fuer diese Firma. Ohne Bildbasis: Bilder stehen als [Bild: name]."""
    from spaces.marketing.api import pult
    return _html(_rufen(pult.vorlage_vorschau, name=name, format=fmt, bild_basis="", mandant=mandant))


def aus_vorlage(mandant: str, vorlage: str, titel: str) -> str:
    """Neuer Newsletter-Entwurf aus einer Vorlage; gibt seine id zurueck. Status bleibt 'entwurf'."""
    from spaces.marketing.api import pult
    antwort = _rufen(pult.inhalt_aus_vorlage, payload={"vorlage": vorlage, "titel": titel, "mandant": mandant})
    iid = antwort.get("id") if isinstance(antwort, dict) else None
    if not isinstance(iid, str) or not iid:
        raise DatenFehler("nicht_erreichbar")
    return iid


def entwurf(iid: str) -> dict:
    from spaces.marketing.api import pult
    antwort = _rufen(pult.inhalt, iid=iid)
    return antwort if isinstance(antwort, dict) else {}


def entwurf_vorschau(iid: str, fassung: int, fmt: str) -> str:
    from spaces.marketing.api import pult
    return _html(_rufen(pult.vorschau, iid=iid, fassung=fassung, format=fmt, bild_basis=""))


# --- Stufe B, Tag 2: Entwuerfe bearbeiten und einreichen (Einreichen = Status, versendet nichts) --

def bloecke_speichern(iid: str, basis: int, betreff: str, vorschautext: str, bloecke: dict) -> int:
    """Neue Fassung (Urheber betreiber); die DB prueft, dass basis die neueste ist. Gibt ihre Nummer zurueck."""
    from spaces.marketing.api import pult
    antwort = _rufen(pult.bloecke_speichern, iid=iid, payload={
        "basis_fassung": basis, "betreff": betreff, "vorschautext": vorschautext, "bloecke": bloecke,
        "urheber": "betreiber"})
    n = antwort.get("fassung") if isinstance(antwort, dict) else None
    if not isinstance(n, int) or isinstance(n, bool):
        raise DatenFehler("nicht_erreichbar")
    return n


def einreichen(iid: str, von: str) -> None:
    """Legt den Entwurf in die Freigaben von Sales (Status 'eingereicht'). Versendet nichts."""
    from spaces.marketing.api import freigabe
    _rufen(freigabe.einreichen, iid=iid, payload={"von": von})


def zurueckziehen(iid: str, von: str) -> None:
    from spaces.marketing.api import freigabe
    _rufen(freigabe.zurueckziehen, iid=iid, payload={"von": von})


# --- Stufe B, Tag 3: Plan, Kampagnen und Marke bearbeiten (planen und vorschlagen, versendet nichts) --

def plan_anlegen(mandant: str, datum: str, art: str, titel: str, notiz: str) -> str:
    """Neuer Planeintrag als Betreiber (Status 'geplant'). Ein Planeintrag versendet nichts."""
    from spaces.marketing.api import plan as _plan
    antwort = _rufen(_plan.pult_anlegen, payload={"mandant": mandant, "datum": datum, "art": art,
                                                   "titel": titel, "notiz": notiz})
    pid = antwort.get("id") if isinstance(antwort, dict) else None
    if not isinstance(pid, str) or not pid:
        raise DatenFehler("nicht_erreichbar")
    return pid


def plan_aendern(pid: str, aenderung: dict) -> str:
    """Nur die genannten Felder (status, datum, titel, notiz). Ein neues Datum ohne Status macht aus
    'geplant' 'verschoben' (DB); ein Vorschlag bleibt Vorschlag, bis jemand ihn bestaetigt."""
    from spaces.marketing.api import plan as _plan
    erlaubt = {k: v for k, v in aenderung.items() if k in ("status", "datum", "titel", "notiz") and v is not None}
    antwort = _rufen(_plan.pult_aendern, pid=pid, payload=erlaubt)
    return str(antwort.get("status") or "") if isinstance(antwort, dict) else ""


def kampagne_anlegen(mandant: str, name: str, ziel: str, zielgruppe: str, von: str, bis: str, wer: str) -> str:
    """Neue Kampagne ('in_planung'): der Kampagnen-Arbeiter schlaegt danach Beitraege vor (immer 'vorschlag')."""
    from spaces.marketing.api import kampagnen as _kampagnen
    antwort = _rufen(_kampagnen.pult_anlegen, payload={
        "mandant": mandant, "name": name, "ziel": ziel, "zielgruppe": zielgruppe, "filter": {},
        "von": von, "bis": bis, "von_wer": wer})
    kid = antwort.get("id") if isinstance(antwort, dict) else None
    if not isinstance(kid, str) or not kid:
        raise DatenFehler("nicht_erreichbar")
    return kid


def kampagne_status(kid: str, status: str) -> None:
    from spaces.marketing.api import kampagnen as _kampagnen
    _rufen(_kampagnen.pult_status, kid=kid, payload={"status": status})


# Kampagnenplan Stufe 1 (08.12.2026): eine Kampagne mit Beitraegen, ein Ja, Zahlen zur Zielgruppe (nur Zahlen)
_KAMPAGNE_FELDER = ("name", "ziel", "kernbotschaft", "anlass", "kanaele", "zielgruppe", "stufen", "art", "von", "bis")
_ZAHLEN = ("kontakte", "newsletter_hoechstens", "ohne_einwilligung")


def kampagne(mandant: str, kid: str) -> dict | None:
    """Eine Kampagne der Firma mit ihren Beitraegen; None, wenn es sie (bei dieser Firma) nicht gibt oder die
    Kennung keine UUID ist. Datenbank weg bleibt DatenFehler, nie None."""
    import uuid
    from spaces.marketing.api import kampagnen as _kampagnen
    try:
        kid = str(uuid.UUID(str(kid)))
    except ValueError:
        return None

    def eine(**werte):
        try:
            return _kampagnen.pult_eine(**werte)
        except HTTPException as f:
            if f.status_code == 404:
                return None
            raise
    antwort = _rufen(eine, kid=kid, mandant=mandant)
    if antwort is None:
        return None
    k = antwort.get("kampagne") if isinstance(antwort, dict) else None
    if not isinstance(k, dict):
        raise DatenFehler("nicht_erreichbar")
    return k


def kampagne_aendern(mandant: str, kid: str, felder: dict) -> str:
    """Nur die genannten Felder; ein fehlender Schluessel heisst unveraendert (leere Werte: siehe api/kampagnen)."""
    from spaces.marketing.api import kampagnen as _kampagnen
    payload = {k: v for k, v in felder.items() if k in _KAMPAGNE_FELDER}
    antwort = _rufen(_kampagnen.pult_aendern, kid=kid, payload={**payload, "mandant": mandant})
    return str(antwort.get("status") or "") if isinstance(antwort, dict) else ""


def kampagne_entscheiden(mandant: str, kid: str, wahl: str, wunsch: str = "") -> dict:
    """Ja (bestaetigen), Nein (ablehnen) oder neu planen lassen; versendet und bestellt nichts. Wunsch nur bei
    neu_planen. Antwort {status, bestaetigt, abgesagt}."""
    from spaces.marketing.api import kampagnen as _kampagnen
    payload = {"mandant": mandant, "wahl": wahl}
    if wahl == "neu_planen":
        payload["wunsch"] = wunsch
    antwort = _rufen(_kampagnen.pult_entscheiden, kid=kid, payload=payload)
    return antwort if isinstance(antwort, dict) else {}


def kampagne_beitrag(mandant: str, kid: str, datum: str, art: str, titel: str, notiz: str) -> str:
    """Neuer Beitrag der Kampagne als Betreiber ('geplant'); die API prueft, dass die Kampagne der Firma gehoert."""
    from spaces.marketing.api import plan as _plan
    antwort = _rufen(_plan.pult_anlegen, payload={"mandant": mandant, "datum": datum, "art": art, "titel": titel,
                                                   "notiz": notiz, "kampagne": kid})
    pid = antwort.get("id") if isinstance(antwort, dict) else None
    if not isinstance(pid, str) or not pid:
        raise DatenFehler("nicht_erreichbar")
    return pid


def zielgruppe_zahlen(mandant: str, stufen: list[str], art: str) -> dict | None:
    """{kontakte, newsletter_hoechstens, ohne_einwilligung} aus Sales, nur Zahlen. None, wenn nicht lesbar (Firma
    ohne Laden, Datenbank weg, Schluessel): die Seite zeigt dann einen Satz statt der Zahlen."""
    from spaces.marketing.api import kampagnen as _kampagnen
    try:
        antwort = _rufen(_kampagnen.pult_zielgruppe, mandant=mandant, stufen=",".join(stufen), art=art)
    except DatenFehler as f:
        log.info("Zahlen zur Zielgruppe nicht lesbar (%s)", f.art)
        return None
    if not isinstance(antwort, dict):
        return None
    zahlen = {k: antwort.get(k) for k in _ZAHLEN}
    if not all(isinstance(z, int) and not isinstance(z, bool) and z >= 0 for z in zahlen.values()):
        return None
    return zahlen


def marke_bearbeiten(mandant: str, formular: dict) -> str:
    """Legt nur einen Bearbeitungs-Auftrag an: der Marken-Assistent macht daraus einen Vorschlag, den der
    Betreiber uebernimmt oder verwirft. Direkt gespeichert wird nichts."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_bearbeiten, payload={"mandant": mandant, "formular": formular})
    return str(antwort.get("auftrag") or "") if isinstance(antwort, dict) else ""


def marke_chat(mandant: str, nachricht: str) -> str:
    """Bitte an den Marken-Assistenten (Chat-Leiste, M2); gibt die id der Runde zurueck. Befehle filtert der
    Aufrufer vorher (die Leiste legt keine Marke an)."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_chat, payload={"mandant": mandant, "nachricht": nachricht, "kontext": {}})
    auftrag = antwort.get("auftrag") if isinstance(antwort, dict) else None
    if not isinstance(auftrag, str) or not auftrag:
        raise DatenFehler("nicht_erreichbar")
    return auftrag


def einrichtungen() -> list[dict]:
    """Marken mit laufender Einrichtung (086), nur gegen diese Liste gilt ?einrichtung=<id> (M3)."""
    from spaces.marketing.api import medien_mandant
    return [f for f in _liste(_rufen(medien_mandant.mandanten_liste, einrichtung=True), "mandanten")
            if isinstance(f.get("id"), str)]


def marke_neu(name: str, webseite: str, von: str, kennung: str | None = None) -> str:
    """Neue Marke einrichten wie /marke_neu im Sales-Chat (M3): legt die Einrichtung an oder setzt sie fort und
    startet die erste Runde des Assistenten. Gibt die id der Einrichtung zurueck. Aktiv wird sie erst mit
    einrichtung_abschliessen. kennung (Welle 1b, 114): die Kennung der Marke, als kontext["kennung"]; nur die Marke
    aus dem Einlass (marke.einrichten), nie ein Feld. Ohne sie vergibt die Datenbank die Kennung aus dem Namen."""
    from spaces.marketing.api import marke as _marke
    nachricht = "/marke_neu " + name + (" " + webseite if webseite else "")
    kontext = {"kennung": kennung} if kennung is not None else {}
    antwort = _rufen(_marke.marke_chat, payload={"nachricht": nachricht, "kontext": kontext, "von": von})
    ein = antwort.get("einrichtung") if isinstance(antwort, dict) else None
    if not (isinstance(ein, dict) and isinstance(ein.get("id"), str) and ein["id"]):
        raise DatenFehler("nicht_erreichbar")
    return ein["id"]


def einrichtung_abschliessen(mandant: str, von: str) -> None:
    """Die DB prueft Name, Impressum, Abmeldehinweis und Vermittler-Regel; Ablehnung kommt mit Grund."""
    from spaces.marketing.api import marke as _marke
    _rufen(_marke.marke_einrichtung_abschliessen, payload={"mandant": mandant, "von": von})


def einrichtung_abbrechen(mandant: str, von: str) -> None:
    """laeuft -> abgebrochen; geloescht wird nichts, "+ Neue Marke" mit demselben Namen setzt fort."""
    from spaces.marketing.api import marke as _marke
    _rufen(_marke.marke_einrichtung_abbrechen, payload={"mandant": mandant, "von": von})


def marke_uebernehmen(mandant: str, vid: str, von: str) -> None:
    from spaces.marketing.api import marke as _marke
    _rufen(_marke.marke_uebernehmen, vid=vid, payload={"von": von, "mandant": mandant})


def marke_verwerfen(mandant: str, vid: str, von: str) -> None:
    from spaces.marketing.api import marke as _marke
    _rufen(_marke.marke_verwerfen, vid=vid, payload={"von": von, "mandant": mandant})


def marken_alle() -> list[dict]:
    """Alle Marken mit Stand fuer den Reiter "Alle Marken" (09.12.): aktive, in Einrichtung, abgebrochene und
    ruhende (GET /api/pult/marken). Nur Eintraege mit Kennung als Text."""
    from spaces.marketing.api import marke as _marke
    return [m for m in _liste(_rufen(_marke.marken_uebersicht), "marken") if isinstance(m.get("id"), str)]


def marke_loeschen_vorschau(mandant: str) -> dict:
    """Was beim Loeschen einer Marke wegfaellt (GET /api/pult/marke/loeschen/vorschau), nur lesend. Unbekannte
    Marke: DatenFehler abgelehnt; eine Antwort ohne Gestalt ist nicht verlaesslich (nicht_erreichbar)."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_loeschen_vorschau, mandant=mandant)
    if not isinstance(antwort, dict):
        raise DatenFehler("nicht_erreichbar")
    return antwort


def marke_loeschen(mandant: str, von: str) -> None:
    """Marke endgueltig loeschen (POST /api/pult/marke/loeschen). Die Bestaetigung, die die DB verlangt, ist die
    Kennung selbst; die Pruefung des getippten Namens liegt davor bei der Oberflaeche. Jede Ablehnung der DB
    (Verteiler, laufende Arbeit, unbekannt) kommt als DatenFehler abgelehnt mit Grund; nur ok true ist Erfolg."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_loeschen, payload={"mandant": mandant, "bestaetigung": mandant, "von": von})
    if not (isinstance(antwort, dict) and antwort.get("ok") is True):
        raise DatenFehler("nicht_erreichbar")


# --- Unterlagen je Marke (Markenseite Stufe 2, 09.12.2026): ablegen, auflisten, entfernen, lesen lassen -----------

_UNTERLAGEN_GRENZEN = ("groesse", "text", "je_marke", "je_lauf")


def marke_unterlagen(mandant: str) -> dict:
    """Unterlagen der Marke mit den Grenzen (GET /api/pult/marke/unterlagen): {"eingerichtet", "unterlagen",
    "grenzen"}. Nur Eintraege mit Kennung als Text; eine Antwort ohne diese Gestalt ist nicht verlaesslich."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_unterlagen, mandant=mandant)
    grenzen = antwort.get("grenzen") if isinstance(antwort, dict) else None
    if not (isinstance(antwort, dict) and isinstance(antwort.get("eingerichtet"), bool)
            and isinstance(antwort.get("unterlagen"), list) and isinstance(grenzen, dict)
            and all(isinstance(grenzen.get(g), int) and not isinstance(grenzen.get(g), bool) and grenzen[g] > 0
                    for g in _UNTERLAGEN_GRENZEN)):
        raise DatenFehler("nicht_erreichbar")
    unterlagen = [u for u in _liste(antwort, "unterlagen") if isinstance(u.get("id"), str) and u["id"]]
    return {"eingerichtet": antwort["eingerichtet"], "unterlagen": unterlagen,
            "grenzen": {g: grenzen[g] for g in _UNTERLAGEN_GRENZEN}}


def unterlage_ablegen(mandant: str, name: str, roh: bytes, von: str) -> dict:
    """Eine Unterlage ablegen (marke.unterlage_ablegen, keine HTTP-Route): {"id", "anzeigename", "art", "neu"}.
    Abgelehnte Dateien kommen als DatenFehler abgelehnt mit dem Satz der API."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.unterlage_ablegen, mandant=mandant, name=name, roh=roh, von=von)
    if not (isinstance(antwort, dict) and isinstance(antwort.get("id"), str) and antwort["id"]):
        raise DatenFehler("nicht_erreichbar")
    return antwort


def unterlage_entfernen(mandant: str, uid: str, von: str) -> None:
    """Datei und Zeile entfernen (POST /api/pult/marke/unterlagen/entfernen); nur ok true ist Erfolg."""
    from spaces.marketing.api import marke as _marke
    antwort = _rufen(_marke.marke_unterlage_entfernen, payload={"mandant": mandant, "id": uid, "von": von})
    if not (isinstance(antwort, dict) and antwort.get("ok") is True):
        raise DatenFehler("nicht_erreichbar")


def unterlagen_lesen(mandant: str, ids: list[str], von: str) -> str:
    """EIN Auftrag an den Marken-Assistenten mit diesen Unterlagen (POST /api/pult/marke/unterlagen/lesen); gibt
    die id des Auftrags zurueck. Arbeitet der Assistent gerade, lehnt die DB ab (DatenFehler abgelehnt)."""
    from spaces.marketing.api import marke as _marke
    return _auftrag_id(_rufen(_marke.marke_unterlagen_lesen, payload={"mandant": mandant, "ids": list(ids),
                                                                        "von": von}))


# --- Stufe B, Tag 5: Bilder zuordnen und Collagen bearbeiten (speichert Fassungen, versendet nichts) --

def _bilder_lesen(mandant: str, x_pult_key: str | None) -> list[str]:
    from spaces.marketing.api import chat, medien_mandant, pult
    pult._schluessel(x_pult_key)
    s = medien_mandant.sicht(mandant)
    return chat._medien(lambda n: not medien_mandant.ist_fremd(n, mandant, s))


def bilder(mandant: str) -> list[str]:
    """Bilder, die diese Firma nutzen darf (eigene und gemeinsame, nie fremde), sortiert, hoechstens 500:
    dieselbe Regel wie fuer den Assistenten (chat._medien mit medien_mandant.ist_fremd)."""
    roh = _rufen(_bilder_lesen, mandant=mandant)
    return [n for n in roh if isinstance(n, str)] if isinstance(roh, list) else []


def seite_speichern(iid: str, basis: int, betreff: str, vorschautext: str, seite: dict) -> int:
    """Neue Collage-Fassung (Urheber betreiber); die DB prueft Entwurf und Basis = neueste."""
    from spaces.marketing.api import pult
    antwort = _rufen(pult.seite_speichern, iid=iid, payload={
        "basis_fassung": basis, "betreff": betreff, "vorschautext": vorschautext, "seite": seite,
        "urheber": "betreiber"})
    n = antwort.get("fassung") if isinstance(antwort, dict) else None
    if not isinstance(n, int) or isinstance(n, bool):
        raise DatenFehler("nicht_erreichbar")
    return n


# --- Stufe B, Tag 6: Assistent, Flaechen, Feld-Newsletter umwandeln, neue Collage (versendet nichts) ---

def _fassung(antwort, feld: str = "fassung") -> int:
    n = antwort.get(feld) if isinstance(antwort, dict) else None
    if not isinstance(n, int) or isinstance(n, bool):
        raise DatenFehler("nicht_erreichbar")
    return n


def chat_senden(iid: str, nachricht: str) -> dict:
    """Bitte an den Gestaltungs-Assistenten: dieselbe Chat-Runde wie im Editor von Sales (Abo, Arbeiter am PC)."""
    from spaces.marketing.api import chat
    antwort = _rufen(chat.chat_anlegen, iid=iid, payload={"nachricht": nachricht, "kontext": {}})
    return antwort if isinstance(antwort, dict) else {}


def chat_stand(iid: str) -> dict:
    from spaces.marketing.api import chat
    antwort = _rufen(chat.chat_stand, iid=iid)
    return antwort if isinstance(antwort, dict) else {}


def chat_stoppen(iid: str, art: str, auftrag: str) -> None:
    from spaces.marketing.api import chat
    _rufen(chat.chat_stoppen, iid=iid, payload={"art": art, "auftrag": auftrag})


def chat_rueckgaengig(iid: str, auftrag: str) -> int:
    from spaces.marketing.api import chat
    return _fassung(_rufen(chat.chat_rueckgaengig, iid=iid, payload={"auftrag": auftrag}))


def gestaltung_rechnen(iid: str, gestaltung: dict) -> dict:
    """Flaeche neu rechnen (wie der Editor in Sales): {url, width, height, hinweise}."""
    from spaces.marketing.api import gestaltung as gestaltung_api
    antwort = _rufen(gestaltung_api.pult_gestaltung, iid=iid, payload={"gestaltung": gestaltung})
    if not isinstance(antwort, dict) or not isinstance(antwort.get("url"), str):
        raise DatenFehler("nicht_erreichbar")
    return antwort


def in_bloecke(iid: str, von: str) -> int:
    """Feld-Newsletter in Bloecke uebernehmen: neue Block-Fassung (die DB lehnt alles andere ab)."""
    from spaces.marketing.api import pult
    return _fassung(_rufen(pult.in_bloecke, iid=iid, payload={"von": von}))


def collage_anlegen(mandant: str, titel: str, betreff: str) -> str:
    """Neuer Collage-Newsletter mit der Startseite in den Farben der Marke; gibt die Inhalts-ID zurueck."""
    from spaces.marketing.api import pult
    antwort = _rufen(pult.collage_anlegen, payload={"mandant": mandant, "titel": titel, "betreff": betreff})
    iid = antwort.get("inhalt") if isinstance(antwort, dict) else None
    if not isinstance(iid, str) or not iid:
        raise DatenFehler("nicht_erreichbar")
    return iid


# --- Stufe B, Punkt 2: Bestellen (hinter dem Kosten-Schalter in bestellen.py; versendet nichts) -------

def _auftrag_id(antwort) -> str:
    aid = antwort.get("auftrag") if isinstance(antwort, dict) else None
    if not isinstance(aid, str) or not aid or aid == "None":
        raise DatenFehler("nicht_erreichbar")
    return aid


def reel_bestellen(mandant: str, titel: str, briefing: dict) -> str:
    """Neues Reel aus Bildern (art bilder) als Betreiber; die Markenstimme setzt video.py selbst ein."""
    from spaces.marketing.api import video
    return _auftrag_id(_rufen(video.pult_anlegen, payload={"mandant": mandant, "art": "bilder", "titel": titel,
                                                             "briefing": briefing}))


def reel_nochmal(mandant: str, aid: str, wunsch: str) -> str:
    from spaces.marketing.api import video
    return _auftrag_id(_rufen(video.pult_nochmal, aid=aid, payload={"mandant": mandant, "wunsch": wunsch}))


def reel_abbrechen(mandant: str, aid: str) -> None:
    """Mit mandant im Koerper prueft video.py, dass der Auftrag dieser Firma gehoert (sonst 404)."""
    from spaces.marketing.api import video
    _rufen(video.pult_abbrechen, aid=aid, payload={"mandant": mandant})


def folge_bestellen(mandant: str, titel: str, sprache: str, skript: list[dict]) -> str:
    from spaces.marketing.api import ton
    return _auftrag_id(_rufen(ton.pult_anlegen, payload={"mandant": mandant, "titel": titel, "sprache": sprache,
                                                           "skript": skript}))


def folge_abbrechen(aid: str) -> None:
    """ton.pult_abbrechen prueft die Firma nicht: das tut bestellen.folge_abbrechen vorher."""
    from spaces.marketing.api import ton
    _rufen(ton.pult_abbrechen, aid=aid)


# --- Stufe B, Punkt 3: Werkbank (lange Videos abnehmen; Arbeit ausloesen nur hinter dem Kosten-Schalter) ---

VON = "marketing-oberflaeche"     # wer entschieden hat (Pult-Feld von)


def _ok(antwort) -> bool:
    return not (isinstance(antwort, dict) and antwort.get("ok") is False)


def werke(mandant: str) -> list[dict]:
    from spaces.marketing.api import werkbank
    return _liste(_rufen(werkbank.pult_liste, mandant=mandant, limit=werkbank.LISTE_MAX), "werke")


def uebergaben(mandant: str) -> dict:
    """Offene Video-Uebergaben aus Sales fuer eine Firma, nur lesend: {uebergaben, ohne_firma, nicht_eingerichtet}.
    Entschieden wird in Sales (Plan 04.12.), deshalb gibt es hier keinen schreibenden Gegenweg."""
    from spaces.marketing.api import werkbank
    antwort = _rufen(werkbank.pult_uebergaben, mandant=mandant)

    def zahl(feld: str) -> int:
        w = antwort.get(feld) if isinstance(antwort, dict) else None
        return w if isinstance(w, int) and not isinstance(w, bool) and w >= 0 else 0
    return {"uebergaben": _liste(antwort, "uebergaben"), "ohne_firma": zahl("ohne_firma"),
            "nicht_eingerichtet": zahl("nicht_eingerichtet")}


def werk(mandant: str, aid: str) -> dict:
    """{werk, stand, werkbank, gliederung_kennung}; fremder oder unbekannter Auftrag -> abgelehnt (404)."""
    from spaces.marketing.api import werkbank
    antwort = _rufen(werkbank.pult_werk, aid=aid, mandant=mandant)
    return antwort if isinstance(antwort, dict) else {}


def werk_wunsch(mandant: str, kennung: str, wunsch: str) -> bool:
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_wunsch, kennung=kennung,
                      payload={"mandant": mandant, "von": VON, "wunsch": wunsch}))


def werk_urteil(mandant: str, kennung: str, urteil: str, wunsch: str) -> bool:
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_urteil, kennung=kennung,
                      payload={"mandant": mandant, "von": VON, "urteil": urteil, "wunsch": wunsch or None}))


def werk_szene_nochmal(mandant: str, aid: str, nr: int) -> bool:
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_nochmal, aid=aid, nr=nr, payload={"mandant": mandant, "von": VON}))


def werk_szene_oeffnen(mandant: str, aid: str, nr: int, wunsch: str | None = None) -> bool:
    """Fertige Szene wieder oeffnen. Ohne Wunsch: Text und Fassung bleiben, nur Stimme und Clip entstehen neu
    (video_szene_oeffnen mit NULL), das Layout wechselt dabei. Der Knopf "Nur Ton neu" nimmt werk_szene_ton_neu."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_oeffnen, aid=aid, nr=nr,
                      payload={"mandant": mandant, "von": VON, "wunsch": wunsch}))


def werk_szene_ton_neu(mandant: str, aid: str, nr: int) -> bool:
    """Nur Ton neu (Migration 115): wie werk_szene_oeffnen ohne Wunsch, aber die Szene behaelt ihr Layout
    (video_szene_ton_neu: variante + 1 und layout_versatz - 1)."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_ton_neu, aid=aid, nr=nr, payload={"mandant": mandant, "von": VON}))


def werk_motiv_neu(mandant: str, aid: str, abschnitt: int, bild: int) -> bool:
    """Bild neu (Migration 120): ein Bild eines Reels, das aus einem Motiv entstand, neu erzeugen lassen
    (video_motiv_neu). Die Pult-Route nimmt die Zahlen als Pfadteile (Text) und prueft sie selbst noch einmal;
    abgelehnt (409) kommt als DatenFehler abgelehnt."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_motiv_neu, aid=aid, abschnitt=str(int(abschnitt)), bild=str(int(bild)),
                      payload={"mandant": mandant, "von": VON}))


def werk_stimme(mandant: str, aid: str, name: str | None) -> bool:
    """Stimmwahl fuer das ganze Video (Brief 9, Migration 116): name None = wie Firma. Nur die Wahl aendert sich,
    gesprochen wird erst beim naechsten Sprechen."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_werk_stimme, aid=aid, payload={"mandant": mandant, "von": VON, "name": name}))


def werk_szene_stimme(mandant: str, aid: str, nr: int, name: str | None) -> bool:
    """Stimmwahl fuer eine Szene (116): name None = wie das Video. Der Stand der Szene bleibt; nie Ton neu."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_szene_stimme, aid=aid, nr=nr,
                      payload={"mandant": mandant, "von": VON, "name": name}))


def werk_neu_schreiben(mandant: str, aid: str, nr: int | None, wunsch: str) -> bool:
    from spaces.marketing.api import werkbank
    payload = {"mandant": mandant, "von": VON, "wunsch": wunsch}
    if nr is None:
        return _ok(_rufen(werkbank.pult_gliederung_wunsch, aid=aid, payload=payload))
    return _ok(_rufen(werkbank.pult_szene_wunsch, aid=aid, nr=nr, payload=payload))


def werk_neu_bauen(mandant: str, aid: str) -> bool:
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_neu_bauen, aid=aid, payload={"mandant": mandant, "von": VON}))


def werk_text_selbst(mandant: str, aid: str, nr: int, text: str, fassung: int) -> bool:
    """Eigener Sprechtext (lange Videos, 08.12.): gilt sofort als abgenommen; `fassung` ist die, die der Inhaber sah."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_text_selbst, aid=aid, nr=nr,
                      payload={"mandant": mandant, "von": VON, "text": text, "fassung": fassung}))


def werk_aussprache_merken(mandant: str, aid: str, wort: str, sprechen: str) -> bool:
    """Aussprache je Firma (Brief 6): "Wort -> so sprechen" fuer die Firma dieses Auftrags setzen oder ueberschreiben.
    Die Pult-Route nimmt den Mandanten aus dem Auftrag und schreibt die Datei der Firma (keine Datenbank)."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_aussprache_setzen, aid=aid,
                      payload={"mandant": mandant, "von": VON, "wort": wort, "sprechen": sprechen}))


def werk_aussprache_entfernen(mandant: str, aid: str, wort: str) -> bool:
    """Einen Eintrag der Firma nehmen; gibt es ihn nicht mehr, kommt eine Absage (DatenFehler abgelehnt)."""
    from spaces.marketing.api import werkbank
    return _ok(_rufen(werkbank.pult_aussprache_entfernen, aid=aid,
                      payload={"mandant": mandant, "von": VON, "wort": wort}))


# Selbstlauf (112): Antwort der Pult-Route als dict; Absagen (409, auch "Schon gesendet") kommen als DatenFehler.

def _antwort(antwort) -> dict:
    return antwort if isinstance(antwort, dict) else {}


def werk_wunsch_entwurf(mandant: str, aid: str, nr: int, text: str) -> dict:
    """Wunsch-Entwurf einer Szene speichern (loest nichts aus); leerer Text leert ihn."""
    from spaces.marketing.api import werkbank
    return _antwort(_rufen(werkbank.pult_wunsch_entwurf, aid=aid, nr=nr,
                           payload={"mandant": mandant, "von": VON, "text": text}))


def werk_verbessern(mandant: str, aid: str, erwartet: dict[int, str] | None = None) -> dict:
    """Alle Wunsch-Entwuerfe anwenden: {szenen: n}. Mit erwartet (Wunsch je Szene, "" fuer keinen) nur, wenn genau
    diese gespeichert sind, ohne nur, wenn keiner es ist; sonst DatenFehler abgelehnt, antwort nennt die Szenen."""
    from spaces.marketing.api import werkbank
    dazu = {} if erwartet is None else {"erwartet": {str(nr): text for nr, text in erwartet.items()}}
    return _antwort(_rufen(werkbank.pult_verbessern, aid=aid, payload={"mandant": mandant, "von": VON, **dazu}))


def werk_vorgemerkt(mandant: str, aid: str) -> dict:
    """Was der Chat vorgemerkt hat (118): {marke, gesendet, szenen, alle}, wie pult_vorgemerkt."""
    from spaces.marketing.api import werkbank
    return _antwort(_rufen(werkbank.pult_vorgemerkt, aid=aid, mandant=mandant))


def werk_vorgemerkt_anwenden(mandant: str, aid: str, marke: str) -> dict:
    """Das Ja des Betreibers zu genau dem, was marke meint: {ok: true, szenen} oder {ok: false, grund}."""
    from spaces.marketing.api import werkbank
    return _antwort(_rufen(werkbank.pult_vorgemerkt_anwenden, aid=aid,
                           payload={"mandant": mandant, "von": VON, "marke": marke}))


def werk_ganz_neu(mandant: str, aid: str, wunsch: str) -> dict:
    from spaces.marketing.api import werkbank
    return _antwort(_rufen(werkbank.pult_ganz_neu, aid=aid, payload={"mandant": mandant, "von": VON, "wunsch": wunsch}))


def werk_an_sales(mandant: str, aid: str, fassung: int) -> dict:
    """Rohvideo der gesehenen Fassung an Sales geben."""
    from spaces.marketing.api import werkbank
    return _antwort(_rufen(werkbank.pult_an_sales, aid=aid,
                           payload={"mandant": mandant, "von": VON, "fassung": fassung}))


# --- Stufe C, Punkt 5: Teilen als Versandauftrag (hinter dem Kosten-Schalter in teilen.py; versendet nichts) ---

def teilen(mandant: str, art: str, aid: str, kanal: str, empfaenger: str, betreff: str, nachricht: str) -> dict:
    """{ok, id, wiederholung, grund}: eine Absage der DB-Funktion ist ok=False mit Grund."""
    from spaces.marketing.api import teilen as _teilen
    antwort = _rufen(_teilen.pult_teilen, payload={"mandant": mandant, "art": art, "id": aid, "kanal": kanal,
                                                    "empfaenger": empfaenger, "betreff": betreff,
                                                    "nachricht": nachricht})
    return antwort if isinstance(antwort, dict) else {"ok": False, "grund": ""}


def geteilt(mandant: str, art: str) -> list[dict]:
    from spaces.marketing.api import teilen as _teilen
    return _liste(_rufen(_teilen.pult_stand, mandant=mandant, art=art), "auftraege")


# --- F5: weitere Bestellarten vor dem Abbau in Sales (hinter dem Kosten-Schalter in bestellen.py) ---------

def reel_bestellen_art(mandant: str, art: str, titel: str, briefing: dict) -> str:
    """Material, Kurzfassung oder KI-Bilder (art bilder mit briefing.ki); Regeln in video.briefing_pruefen."""
    from spaces.marketing.api import video
    return _auftrag_id(_rufen(video.pult_anlegen, payload={"mandant": mandant, "art": art, "titel": titel,
                                                             "briefing": briefing}))


def material() -> dict:
    """Laura-Videos {videos: [{kennung, name, projekt, dauer_s}], hinweis?}; Laura weg = leere Liste mit Hinweis."""
    from spaces.marketing.api import video
    antwort = _rufen(video.pult_material)
    return antwort if isinstance(antwort, dict) else {"videos": []}


def reel_ki_neu(mandant: str, aid: str, bild: str, idee: str) -> None:
    from spaces.marketing.api import reel_bilder
    _rufen(reel_bilder.pult_ki_neu, aid=aid, payload={"mandant": mandant, "bild": bild, "idee": idee})


def reel_ki_freigeben(mandant: str, aid: str) -> bool:
    from spaces.marketing.api import reel_bilder
    antwort = _rufen(reel_bilder.pult_ki_freigeben, aid=aid, payload={"mandant": mandant})
    return bool(isinstance(antwort, dict) and antwort.get("ok"))


# --- Loeschen (105): Reels und Folgen endgueltig loeschen ---

def reel_loeschen(mandant: str, aid: str) -> dict:
    """{ok, grund, dateien_entfernt, sales_behaelt}: eine Absage der DB-Funktion ist ok=False mit Grund."""
    from spaces.marketing.api import loeschen as _loeschen
    antwort = _rufen(_loeschen.pult_reel_loeschen, aid=aid, payload={"mandant": mandant})
    return antwort if isinstance(antwort, dict) else {"ok": False, "grund": ""}


def folge_loeschen(mandant: str, aid: str) -> dict:
    from spaces.marketing.api import loeschen as _loeschen
    antwort = _rufen(_loeschen.pult_folge_loeschen, aid=aid, payload={"mandant": mandant})
    return antwort if isinstance(antwort, dict) else {"ok": False, "grund": ""}


def reels_aufraeumen(mandant: str) -> int:
    """Alle fehlgeschlagenen Reels (fehler, abgebrochen) der Firma loeschen; gibt ihre Zahl zurueck."""
    from spaces.marketing.api import loeschen as _loeschen
    antwort = _rufen(_loeschen.pult_reels_aufraeumen, payload={"mandant": mandant})
    n = antwort.get("anzahl") if isinstance(antwort, dict) else None
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise DatenFehler("nicht_erreichbar")
    return n


def folgen_aufraeumen(mandant: str) -> int:
    from spaces.marketing.api import loeschen as _loeschen
    antwort = _rufen(_loeschen.pult_folgen_aufraeumen, payload={"mandant": mandant})
    n = antwort.get("anzahl") if isinstance(antwort, dict) else None
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise DatenFehler("nicht_erreichbar")
    return n


def reels_bleiben_bei_sales(mandant: str) -> set[str]:
    """IDs der erledigten Reels, deren Datei beim Loeschen bei Sales bleibt (fuer die Rueckfrage)."""
    from spaces.marketing.api import loeschen as _loeschen
    antwort = _rufen(_loeschen.pult_reels_bleiben_bei_sales, mandant=mandant)
    ids = antwort.get("ids") if isinstance(antwort, dict) else None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise DatenFehler("nicht_erreichbar")
    return set(ids)


# --- Gemeinsamer Chat (107): ein Verlauf je Firma, Bitten ueber den Verteiler ---

def chat_verlauf(mandant: str, limit: int = 40) -> list[dict]:
    """Verlauf der Firma aus Marke, Newsletter-Editor und Bitten, neueste zuletzt (chat_verlauf raeumt dabei auf)."""
    from spaces.marketing.api import chat_bitten
    return _liste(_rufen(chat_bitten.verlauf, mandant=mandant, limit=limit), "verlauf")


def chat_bitte(mandant: str, bezug: object, nachricht: str, quelle: str = "leiste") -> str:
    """Bitte aus der Leiste ueber den Verteiler anlegen; gibt die Kennung der Runde zurueck. Die Firma kommt vom
    Aufrufer (Cookie gegen die aktiven Firmen), nie aus dem Bezug. Wirft verteiler.Abgelehnt und DatenFehler."""
    from spaces.marketing.api import chat_bitten
    from spaces.marketing.chat import verteiler

    def anlegen(felder: dict) -> dict:
        antwort = _rufen(chat_bitten.bitte_anlegen, payload=felder)
        if not isinstance(antwort, dict) or not antwort.get("id"):
            raise DatenFehler("nicht_erreichbar")
        return antwort

    return verteiler.annehmen(anlegen, mandant, bezug, nachricht, quelle=quelle)


def chat_bitte_stoppen(mandant: str, bid: str) -> str:
    """Eine wartende oder laufende Bitte der Firma stoppen (Pult-Weg, chat_bitte_stoppen aus 107); gibt den Stand
    danach zurueck. Fremde oder unbekannte Bitte: DatenFehler abgelehnt. Nicht chat_stoppen: das ist der Stopp
    einer Runde des Newsletter-Editors."""
    from spaces.marketing.api import chat_bitten
    antwort = _rufen(chat_bitten.bitte_stoppen, bid=bid, mandant=mandant)
    return str(antwort.get("status") or "") if isinstance(antwort, dict) else ""


# --- Merkzettel je Firma (110, Projektleiter Stufe 2) ---

def merkzettel(mandant: str) -> dict:
    """{"gilt": [...], "vorschlaege": [...]} der aktiven Firma, je {id, text, erstellt_am}. Nur mit der Firma aus dem
    Cookie aufrufen: der Pult-Weg prueft, dass sie aktiv ist, die Lesefunktion der DB filtert nur nach ihr."""
    from spaces.marketing.api import chat_bitten
    antwort = _rufen(chat_bitten.merkzettel_lesen, mandant=mandant)
    return {"gilt": _liste(antwort, "gilt"), "vorschlaege": _liste(antwort, "vorschlaege")}


def merkzettel_aendern(mandant: str, aktion: str, mid: str | None, text: str | None) -> str | None:
    """Eine der Pult-Funktionen aus 110 (anlegen, annehmen, verwerfen, aendern, loeschen) fuer die Firma; anlegen
    gibt die id des neuen Eintrags zurueck, sonst None. Ablehnung als DatenFehler abgelehnt mit dem Satz der DB."""
    from spaces.marketing.api import chat_bitten
    payload: dict = {"mandant": mandant}
    if mid is not None:
        payload["id"] = mid
    if text is not None:
        payload["text"] = text
    antwort = _rufen(chat_bitten.merkzettel_aendern, aktion=aktion, payload=payload)
    if aktion != "anlegen":
        return None
    neu = antwort.get("id") if isinstance(antwort, dict) else None
    if not isinstance(neu, str) or not neu:
        raise DatenFehler("nicht_erreichbar")
    return neu


# --- Neue Marke mit Unterlagen (Markenseite Stufe 3, 09.12.2026) ---

def marke_neu_mit_unterlagen(name: str, webseite: str, unterlagen: list[tuple[str, bytes]], von: str,
                             kennung: str | None = None) -> dict:
    """Neue Marke einrichten und dabei Unterlagen ablegen (marke.marke_neu_mit_unterlagen, keine HTTP-Route). Gibt
    die Antwort unveraendert zurueck: {"auftrag", "einrichtung", "unterlagen": {"abgelegt", "gegeben", "abgelehnt",
    "uebergabe"}}. Ablehnung vor dem Anlegen (Name, Webseite, zu lang) als DatenFehler abgelehnt mit dem Satz.
    kennung wie bei marke_neu (Welle 1b): nur die Marke aus dem Einlass."""
    from spaces.marketing.api import marke as _marke
    mit = {"kennung": kennung} if kennung is not None else {}       # ohne Kennung der Aufruf von heute
    antwort = _rufen(_marke.marke_neu_mit_unterlagen, name=name, webseite=webseite, unterlagen=unterlagen, von=von,
                     **mit)
    ein = antwort.get("einrichtung") if isinstance(antwort, dict) else None
    if not (isinstance(ein, dict) and isinstance(ein.get("id"), str) and ein["id"]):
        raise DatenFehler("nicht_erreichbar")
    return antwort

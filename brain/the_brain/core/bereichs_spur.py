"""Die Bereichs-Spur: was der Agent des angesprochenen Bereichs aus einem Satz gemacht hat.

Entwurf 01.12.2026, Abschnitt 5.5. Bis dahin stand im Entscheidungsgraphen nur, dass ein Bereich
einen Auftrag angenommen hat; was danach geschah, stand nirgends (gezaehlt: kein einziger
Werkzeugaufruf eines Agenten, 118 von 626 Saetzen endeten bei "angenommen"). Jeder Bereich hat
dafuer sein eigenes Format oder gar keines. Dieses Modul ist das eine gemeinsame:

    spur     auftrag_id, bereich, agent, stand, quelle, begonnen, beendet, ergebnis,
             ergebnis_laenge, schritte, schritte_gesamt
    schritt  nr, zeit, art, ok, dauer_ms, meldung

``schritte`` ist ``None``, wenn der Bereich keine gemeldet hat ("nicht gemeldet"), und eine
leere Liste, wenn es keine gab. Das ist nicht dasselbe, und die Ansicht sagt es verschieden.

Die Herkunft der Schritte hat drei Werte: "beobachtet" (wir haben sie am laufenden Dienst gesehen:
Coding, MiroFish), "aufgezeichnet" (der Bereich hat sie selbst mitgeschrieben) und "nicht_gemeldet".

Nie in die Spur gehoeren: Eingaben und Ergebnisse einzelner Werkzeugaufrufe, was am Desktop
getippt oder angeklickt wurde, der Inhalt geaenderter Ideen, Dateinamen und Befehle aus Coding.
Die Bauer unten lesen diese Felder gar nicht erst.

Die Bauer sind rein: kein Netz, kein Graph. ``melden`` und ``uebergabe_melden`` reichen eine
fertige Spur an den Entscheidungsgraphen weiter, ohne den Aufrufer aufzuhalten. Nichts hier wirft.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

STAENDE = ("offen", "laeuft", "fertig", "gescheitert")
QUELLEN = ("auftragstabelle", "desktop_aufgabenbuch", "coding_dienst", "ideen_aenderungen",
           "mirofish_dienst")
HERKUNFT = ("beobachtet", "aufgezeichnet", "nicht_gemeldet")
_BEOBACHTET = ("coding_dienst", "mirofish_dienst")
MIROFISH_ROLLEN = 5   # wie ROLLEN in core/ideen_bewertung_mirofish.py (ein Test haelt beide gleich)
MAX_SCHRITTE = 60
MAX_MELDUNG = 200
MAX_ERGEBNIS = 600
MAX_KENNUNG = 80

# Status der Tabelle brain_agent_auftraege -> Stand der Spur.
_STAND_AUS_STATUS = {"offen": "offen", "laeuft": "laeuft", "fertig": "fertig",
                     "fehler": "gescheitert", "abgelehnt": "gescheitert", "abgelaufen": "gescheitert"}


def _kennung(wert: Any) -> str:
    return wert.strip()[:MAX_KENNUNG] if isinstance(wert, str) else ""


def _text(wert: Any) -> Optional[str]:
    return wert.strip() if isinstance(wert, str) and wert.strip() else None


def _zahl(wert: Any) -> Optional[float]:
    return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else None


def sekunden(wert: Any) -> Optional[float]:
    """Zeitstempel als Sekunden seit 1970, aus einer Zahl oder einem ISO-Text. Sonst ``None``."""
    zahl = _zahl(wert)
    if zahl is not None:
        return zahl
    if not isinstance(wert, str) or not wert.strip():
        return None
    try:
        return datetime.fromisoformat(wert.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _pruefung_abgelehnt(pruefung: Any) -> bool:
    """Hat der Nachfasser das Ergebnis abgelehnt, den Rueckweg nicht geschafft oder wurde der
    Auftrag abgebrochen? Dann ist "fertig" in der Tabelle nicht fertig."""
    return isinstance(pruefung, dict) and (pruefung.get("verified") is False
                                           or pruefung.get("rueckweg") in ("fehler", "abgebrochen"))


def stand_aus_auftrag(status: Any, pruefung: Any = None) -> str:
    """Der Stand der Spur aus Status und Pruefung der Zeile. Der Status "fertig" setzt der
    Ausfuehrer, bevor der Nachfasser prueft; eine abgelehnte Pruefung macht daraus "gescheitert"."""
    stand = _STAND_AUS_STATUS.get(status if isinstance(status, str) else "", "offen")
    return "gescheitert" if stand == "fertig" and _pruefung_abgelehnt(pruefung) else stand


def schritt(nr: Any, art: Any, *, zeit: Any = None, ok: Any = None, dauer_ms: Any = None,
            meldung: Any = None) -> Dict[str, Any]:
    """Ein Schritt des Agenten, immer mit denselben Schluesseln."""
    dauer = _zahl(dauer_ms)
    wort = _text(meldung)
    return {
        "nr": int(nr) if isinstance(nr, int) and not isinstance(nr, bool) else None,
        "zeit": sekunden(zeit),
        "art": _kennung(art),
        "ok": ok if isinstance(ok, bool) else None,
        "dauer_ms": int(round(dauer)) if dauer is not None and dauer >= 0 else None,
        "meldung": wort[:MAX_MELDUNG] if wort else None,
    }


def _schritte(roh: Any) -> Optional[List[Dict[str, Any]]]:
    """Nur brauchbare Schritte (mit Nummer und Art), neu gebaut - fremde Felder fallen weg."""
    if not isinstance(roh, list):
        return None
    out = []
    for s in roh:
        if not isinstance(s, dict):
            continue
        neu = schritt(s.get("nr"), s.get("art"), zeit=s.get("zeit"), ok=s.get("ok"),
                      dauer_ms=s.get("dauer_ms"), meldung=s.get("meldung"))
        if neu["nr"] is not None and neu["art"]:
            out.append(neu)
    return out


def spur(*, auftrag_id: Any, bereich: Any, agent: Any, stand: Any, quelle: Any, begonnen: Any = None,
         beendet: Any = None, ergebnis: Any = None, schritte: Any = None) -> Dict[str, Any]:
    """Eine Bereichs-Spur, immer mit denselben Schluesseln und innerhalb der Grenzen."""
    alle = _schritte(schritte)
    wort = _text(ergebnis)
    return {
        "auftrag_id": _kennung(auftrag_id),
        "bereich": _kennung(bereich),
        "agent": _kennung(agent),
        "stand": stand if stand in STAENDE else "offen",
        "quelle": quelle if quelle in QUELLEN else "auftragstabelle",
        "begonnen": sekunden(begonnen),
        "beendet": sekunden(beendet),
        "ergebnis": wort[:MAX_ERGEBNIS] if wort else None,
        "ergebnis_laenge": len(wort) if wort else None,
        "schritte": alle[:MAX_SCHRITTE] if alle is not None else None,
        "schritte_gesamt": len(alle) if alle is not None else None,
    }


# ── Aus der Auftragstabelle (brain_agent_auftraege) ───────────────────────────────────────

def _bereich_der_faehigkeit(faehigkeit: Any) -> str:
    """Der Bereich der App zu einer Faehigkeit, ueber das Verzeichnis der Bereiche. "" ohne Treffer."""
    try:
        from core.antwort_ziel import _space_des_schritts, app_bereich

        space = _space_des_schritts({"capability": faehigkeit or "", "target": ""})
        return app_bereich(space) or space or ""
    except Exception:  # noqa: BLE001
        return ""


def aus_auftrag(zeile: Any, *, bereich: Any = None, schritte: Any = None,
                quelle: str = "auftragstabelle") -> Dict[str, Any]:
    """Die Spur aus einer Zeile der Auftragstabelle. Ergebnis: ``ergebnis``, sonst die Meldung der
    Pruefung, sonst Fehler oder Grund; hat die Pruefung abgelehnt, geht ihre Meldung vor.
    Schritte: nur die uebergebenen, sonst nicht gemeldet. Die Tabelle hat keinen Ort fuer
    Schritte: ein nicht leeres ``pruefung`` heisst dort "schon geprueft" (zu_pruefen,
    beendete_ohne_meldung), deshalb wird es nicht als Ablage gelesen."""
    z = zeile if isinstance(zeile, dict) else {}
    pruefung = z.get("pruefung") if isinstance(z.get("pruefung"), dict) else {}
    kandidaten = (z.get("ergebnis"), pruefung.get("meldung"), z.get("fehler"), z.get("grund"))
    if _pruefung_abgelehnt(pruefung):
        kandidaten = (pruefung.get("meldung"),) + kandidaten
    ergebnis = next((w for w in kandidaten if _text(w)), None)
    return spur(auftrag_id=z.get("id"),
                bereich=bereich if bereich is not None else _bereich_der_faehigkeit(z.get("capability")),
                agent=z.get("agent"), stand=stand_aus_auftrag(z.get("status"), pruefung), quelle=quelle,
                begonnen=z.get("begonnen") or z.get("angelegt"), beendet=z.get("beendet"),
                ergebnis=ergebnis, schritte=schritte)


def frisch(spuren: Any, zeilen: Any) -> List[Dict[str, Any]]:
    """Gespeicherte Spuren mit dem Stand der Tabelle von jetzt: Stand, Zeiten und Ergebnis kommen
    aus der Zeile, Bereich, Quelle und gespeicherte Schritte bleiben. Auftraege, die noch keine
    Spur haben, kommen dazu; Spuren ohne Zeile (Desktop, Ideen) bleiben stehen. Nach Beginn."""
    out = [dict(s) for s in spuren if isinstance(s, dict)] if isinstance(spuren, list) else []
    je_id = {s.get("auftrag_id"): s for s in out}
    for z in zeilen if isinstance(zeilen, list) else []:
        if not isinstance(z, dict) or not z.get("id"):
            continue
        alt = je_id.get(str(z["id"]))
        neu = aus_auftrag(z, bereich=alt.get("bereich") if alt else None)
        if alt is None:
            out.append(neu)
            je_id[neu["auftrag_id"]] = neu
            continue
        for feld in ("stand", "begonnen", "beendet", "ergebnis", "ergebnis_laenge"):
            if neu[feld] is not None or feld in ("stand", "beendet"):
                alt[feld] = neu[feld]
        if neu["schritte"] is not None:
            alt["schritte"], alt["schritte_gesamt"] = neu["schritte"], neu["schritte_gesamt"]
    out.sort(key=lambda s: s.get("begonnen") if isinstance(s.get("begonnen"), (int, float)) else 0.0)
    return out


# ── Aus dem Aufgabenbuch des Desktops (spaces/desktop/aufgaben.py) ────────────────────────

def aus_desktop(aufgabe: Any, *, mit_meldung: bool = False, ausfuehrer: Any = None) -> Dict[str, Any]:
    """Die Spur einer Desktop-Aufgabe aus ihrem Eintrag im Aufgabenbuch.

    Gelesen werden nur Kennung, Zustand, Zeiten, Ergebnis und je Schritt Nummer, Zeit, Art,
    Erfolg und Dauer. NICHT gelesen: der Auftragstext, der Blick und die ``angaben`` der
    Schritte (was getippt oder wohin geklickt wurde). Die ``meldung`` eines Schritts kann
    Programmnamen und Fenstertitel enthalten; sie kommt nur mit ``mit_meldung=True`` mit
    (der Plan-Ausfuehrer setzt es, solange ``BEREICHS_SPUR_DESKTOP_MELDUNG`` nicht ausschaltet;
    Entscheidung des Betreibers, 01.12.2026). Ohne ``schritte`` im Eintrag: nicht gemeldet.
    ``ausfuehrer`` kommt aus dem Abschluss: "zweiter" nennt den zweiten Ausfuehrer, alles andere
    die Schleife."""
    a = aufgabe if isinstance(aufgabe, dict) else {}
    zustand = a.get("zustand")
    stand = ("laeuft" if zustand == "laeuft" else "fertig" if zustand == "fertig"
             else "gescheitert" if isinstance(zustand, str) and zustand else "offen")
    roh = a.get("schritte")
    schritte = None
    if isinstance(roh, list):
        schritte = [schritt(s.get("nr"), s.get("art"), zeit=s.get("zeit"), ok=s.get("ok"),
                            dauer_ms=s.get("dauer_ms"), meldung=s.get("meldung") if mit_meldung else None)
                    for s in roh if isinstance(s, dict)]
    agent = "desktop-zweiter" if ausfuehrer == "zweiter" else "desktop-schleife"
    return spur(auftrag_id=a.get("id"), bereich="desktop", agent=agent, stand=stand,
                quelle="desktop_aufgabenbuch", begonnen=a.get("begonnen"), beendet=a.get("beendet"),
                ergebnis=a.get("ergebnis"), schritte=schritte)


# ── Aus dem Coding-Dienst (spaces/coding/dienst.py: /api/stand, /api/aufgaben) ────────────

def coding_schritte(stand: Any, aufgaben: Any) -> Optional[List[Dict[str, Any]]]:
    """Je Stufe des Baus ein Schritt (Name, Erfolg, Dauer). Aus den Aufgaben kommt genau eine
    Zeile mit Zahlen dazu. Dateinamen und Befehle der Aufgaben werden nicht gelesen, auch nicht
    der Fehlertext einer Stufe (er kann Pfade tragen); der Grund des Scheiterns steht als
    Ergebnis am Auftrag. Zustaende wie in spaces/coding/pipeline.py: fertig, fehlgeschlagen,
    abgebrochen, sonst unentschieden. ``None``, wenn der Dienst keinen Stand geliefert hat."""
    if not isinstance(stand, dict):
        return None
    schritte = []
    for s in stand.get("stufen") if isinstance(stand.get("stufen"), list) else []:
        if not isinstance(s, dict):
            continue
        zustand = s.get("zustand")
        dauer = _zahl(s.get("dauer_s"))
        schritte.append(schritt(len(schritte) + 1, s.get("stufe"),
                                ok=(True if zustand == "fertig"
                                    else False if zustand in ("fehlgeschlagen", "abgebrochen", "fehler") else None),
                                dauer_ms=dauer * 1000 if dauer is not None else None))
    if isinstance(aufgaben, dict) and _zahl(aufgaben.get("gesamt")) is not None:
        fehl = int(_zahl(aufgaben.get("fehlgeschlagen")) or 0)
        schritte.append(schritt(len(schritte) + 1, "aufgaben", ok=False if fehl else None,
                                meldung=f"{int(_zahl(aufgaben.get('fertig')) or 0)} von {int(aufgaben['gesamt'])} "
                                        f"Aufgaben fertig, {fehl} fehlgeschlagen"))
    return schritte


# ── Aus der Bewertung durch MiroFish (GET /api/bubble/evaluate/<id>, Feld data) ───────────

_ROLLE_VON = re.compile(r"Rolle (\d+) von (\d+)")
MAX_AUFRUFE = 50


def mirofish_schritte(sicht: Any) -> Optional[List[Dict[str, Any]]]:
    """Je Rolle der Bewertung ein Schritt (``rolle 1`` ... ``rolle 5``). Gelesen werden nur der
    Status und die Rollenzahl aus der Meldung ("Rolle k von 5"); Text aus ``message`` oder
    ``error`` wird nie uebernommen. Eine ganze Zahl ``aufrufe`` (0 bis 50) kommt als letzter
    Schritt dazu, nur als Zahl. ``None`` ohne brauchbaren Stand, ``[]`` bei "pending"."""
    if not isinstance(sicht, dict):
        return None
    status = sicht.get("status")
    if status not in ("pending", "processing", "completed", "failed"):
        return None
    schritte: List[Dict[str, Any]] = []
    if status != "pending":
        k = 0
        treffer = _ROLLE_VON.search(sicht["message"]) if isinstance(sicht.get("message"), str) else None
        if treffer and int(treffer.group(2)) == MIROFISH_ROLLEN:
            k = max(0, min(MIROFISH_ROLLEN, int(treffer.group(1))))
        if status == "completed":
            k = MIROFISH_ROLLEN
        for nr in range(1, k + 1):
            schritte.append(schritt(nr, f"rolle {nr}", ok=True))
        if k < MIROFISH_ROLLEN and status != "completed":
            schritte.append(schritt(k + 1, f"rolle {k + 1}", ok=False if status == "failed" else None))
    n = sicht.get("aufrufe")
    if isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= MAX_AUFRUFE:
        schritte.append(schritt(len(schritte) + 1, "aufrufe", meldung=f"{n} Abo-Aufrufe"))
    return schritte


def herkunft_aus(quelle: Any, gemeldet: Any) -> str:
    """Die Herkunft der Schritte aus Quelle und "schritte gemeldet" (einer Graphzeile)."""
    if gemeldet is not True:
        return "nicht_gemeldet"
    return "beobachtet" if quelle in _BEOBACHTET else "aufgezeichnet"


def herkunft(spur: Any) -> str:
    """Die Herkunft der Schritte einer Spur: beobachtet, aufgezeichnet oder nicht_gemeldet.
    Wirft nie (kein dict heisst nicht gemeldet)."""
    if not isinstance(spur, dict):
        return "nicht_gemeldet"
    return herkunft_aus(spur.get("quelle"), isinstance(spur.get("schritte"), list))


# ── Aus dem Aenderungsprotokoll der Ideen (Tabelle ideen_aenderungen) ─────────────────────

def aus_ideen(plan_id: Any, aenderungen: Any) -> Optional[Dict[str, Any]]:
    """Was ein Satz an den Ideen geaendert hat: je Aenderung an der Datenbank ein Schritt
    (Vorgang und Tabelle). Der Inhalt (``vorher``, ``nachher``) wird nicht gelesen.
    ``None`` ohne Plan-Kennung oder ohne Aenderungen - eine leere Spur gibt es nicht."""
    if not isinstance(plan_id, str) or not plan_id or not isinstance(aenderungen, list):
        return None
    schritte = []
    for a in aenderungen:
        if not isinstance(a, dict):
            continue
        art = " ".join(x for x in (_kennung(a.get("vorgang")), _kennung(a.get("tabelle"))) if x)
        schritte.append(schritt(len(schritte) + 1, art, zeit=a.get("erstellt_am"), ok=True,
                                meldung="zurückgenommen" if a.get("zurueckgenommen_am") else None))
    schritte = [s for s in schritte if s["art"]]
    if not schritte:
        return None
    zeiten = [s["zeit"] for s in schritte if s["zeit"] is not None]
    return spur(auftrag_id="ideen:" + plan_id, bereich="ideas", agent="ideen-werkzeuge", stand="fertig",
                quelle="ideen_aenderungen", begonnen=min(zeiten) if zeiten else None,
                beendet=max(zeiten) if zeiten else None, schritte=schritte)


# ── An den Graphen melden ─────────────────────────────────────────────────────────────────

MELDE_ZEIT_S = 1.0


def melden(graph: Any, trace_id: Any, eine_spur: Any, *, nur_neu: bool = False) -> None:
    """Haengt eine Spur unter die Entscheidung des Satzes (DecisionGraph.upsert_bereichs_spur).
    Wartet hoechstens ``MELDE_ZEIT_S`` (je Auftrag); geschrieben wird immer, notfalls spaeter im
    Hintergrund. ``nur_neu``: nur anlegen, eine vorhandene Spur bleibt (fuer die Uebergabe).
    Ohne Graph, Satz-Kennung oder Auftragskennung passiert nichts. Wirft nie."""
    try:
        if graph is None or not hasattr(graph, "upsert_bereichs_spur"):
            return
        if not isinstance(trace_id, str) or not trace_id:
            return
        if not isinstance(eine_spur, dict) or not eine_spur.get("auftrag_id"):
            return
        from core import frist

        frist.mit_frist(lambda: graph.upsert_bereichs_spur(trace_id, eine_spur, nur_neu=nur_neu),
                        MELDE_ZEIT_S, name="bereichs_spur", immer=True)
    except Exception:  # noqa: BLE001
        pass


def uebergabe_melden(graph: Any, trace_id: Any, *, auftrag_id: Any, bereich: Any, agent: Any,
                     stand: str = "offen") -> None:
    """Die Uebergabe an einen Bereich festhalten: eine Spur ohne Schritte und ohne Ergebnis.
    Bis hierher stand von einem angenommenen Auftrag gar nichts im Graph. Sie legt nur an: kommt
    sie verspaetet an, ueberschreibt sie das Ende des Auftrags nicht."""
    melden(graph, trace_id, spur(auftrag_id=auftrag_id, bereich=bereich, agent=agent, stand=stand,
                                 quelle="auftragstabelle", begonnen=time.time()), nur_neu=True)

"""Duenne Huellen um die Werkzeuge aus `claw/werkzeuge.py` fuer den gemeinsamen Chat.

Jede Huelle hat den Parameter `firma` an erster Stelle und ohne Vorgabe: der Werkzeug-Server je Runde bindet ihn
fest an die Firma der Bitte, das Modell setzt ihn nie. Die Doku-Texte liest das Modell, deshalb nennen sie die
Firma nicht. `claw.werkzeuge` ist schwer und wird erst im Rumpf geladen, damit die Oberflaeche beim Import von
`chat.bereiche` nichts davon mitzieht.
"""
from __future__ import annotations

import urllib.parse


def _ohne_firma(firma: object) -> dict | None:
    """Ohne Firma kein Netzgriff (fail-closed); sonst None."""
    if not isinstance(firma, str) or not firma.strip():
        return {"ok": False, "fehler": "Keine Firma gebunden."}
    return None


def plan_lesen(firma: str, tage: int = 30) -> dict:
    """Liest den Kampagnenplan der nächsten `tage` Tage (Vorschläge, geplante und verschobene Termine).
    Lies ihn, bevor du einen Termin vorschlägst, damit nichts doppelt oder zu dicht kommt."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    from spaces.marketing.claw import werkzeuge as claw

    return claw.plan_lesen(firma=firma, tage=tage)


def plan_vorschlagen(firma: str, datum: str, art: str, titel: str, notiz: str = "") -> dict:
    """Legt einen Termin als Vorschlag im Kampagnenplan an; er wartet dort auf ein Ja auf der Seite.
    datum: JJJJ-MM-TT. art: newsletter, post, podcast, video, aktion oder sonstiges.
    Ein Vorschlag bestellt und versendet nichts."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    from spaces.marketing.chat.bereiche import TITEL_MAX
    from spaces.marketing.claw import stil
    from spaces.marketing.claw import werkzeuge as claw

    antwort = claw.plan_vorschlagen(datum=datum, art=art, titel=titel, notiz=notiz, firma=firma)
    if not antwort.get("ok"):
        return antwort
    titel_sauber, _ = stil.hausstil(titel or "")
    return {**antwort, "angelegt": {"bereich": "plan", "bezug": {"bereich": "plan", "monat": str(datum or "")[:7]},
                                    "titel": titel_sauber.strip()[:TITEL_MAX]}}


def marke_lesen(firma: str) -> dict:
    """Liest das geltende Markenprofil: Farben, Schriften, Stimme und Abschnitte.
    Nutze es, damit Vorschläge zur Marke passen; ändern kannst du die Marke hier nicht."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    from spaces.marketing.claw import werkzeuge as claw

    return claw._api("/api/agent/chat/marke?" + urllib.parse.urlencode({"firma": firma}))

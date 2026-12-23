"""Duenne Huellen um die Werkzeuge aus `claw/werkzeuge.py` fuer den gemeinsamen Chat.

Jede Huelle hat den Parameter `firma` an erster Stelle und ohne Vorgabe: der Werkzeug-Server je Runde bindet ihn
fest an die Firma der Bitte, das Modell setzt ihn nie. Die Doku-Texte liest das Modell, deshalb nennen sie die
Firma nicht. `claw.werkzeuge` ist schwer und wird erst im Rumpf geladen, damit die Oberflaeche beim Import von
`chat.bereiche` nichts davon mitzieht.

Die Lese-Huellen rufen nur die Lesewege des Agenten (`api/chat_lesen.py`, GET /api/agent/chat/..., Query `firma`):
nur lesen, nur die eigene Firma, gekuerzt nie stumm (`gekuerzt`). Eine Kennung eines Stuecks muss eine UUID sein,
sonst geht nichts ans Netz.

Die zwei Huellen fuer das offene Video (`video_wunsch_eintragen`, `video_ton_vormerken`, api/chat_werkbank.py) haben
dazu `werk`: auch das bindet der Server, aus dem Seitenbezug. Sie merken nur vor; anwenden kann allein die Pruefseite.
"""
from __future__ import annotations

import re
import urllib.parse

WEG = "/api/agent/chat"
TAGE_VORGABE, TAGE_MAX = 30, 120          # Grenzen des Wegs /plan (1 bis 120)
UNGUELTIGE_KENNUNG = "Ungültige Kennung; nimm die id aus der Liste."
KEIN_VIDEO = "Kein Video gebunden."
NICHT_DA = "Das gibt es nicht oder nicht mehr unter den letzten Einträgen; nimm eine id aus der Liste."
_HTTP_404 = "Marketing-API HTTP 404:"          # Fehlertext von claw.werkzeuge._api bei Status 404
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)


def _ohne_firma(firma: object) -> dict | None:
    """Ohne Firma kein Netzgriff (fail-closed); sonst None."""
    if not isinstance(firma, str) or not firma.strip():
        return {"ok": False, "fehler": "Keine Firma gebunden."}
    return None


def _lesen(firma: str, pfad: str, kennung: object = None, **abfrage) -> dict:
    """GET WEG + pfad (+ "/" + Kennung) mit `firma` in der Abfrage; ohne Firma oder mit ungueltiger Kennung kein
    Netzgriff. `kennung` None heisst: Liste ohne Stueck."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    if kennung is not None:
        if not isinstance(kennung, str) or not _UUID.fullmatch(kennung.strip()):
            return {"ok": False, "fehler": UNGUELTIGE_KENNUNG}
        pfad += "/" + urllib.parse.quote(kennung.strip().lower(), safe="")
    from spaces.marketing.claw import werkzeuge as claw

    antwort = claw._api(WEG + pfad + "?" + urllib.parse.urlencode({"firma": firma, **abfrage}))
    # Ein Stueck, das der Weg nicht (mehr) findet, ist 404 mit einem teils dynamischen Grund: das Modell bekommt einen
    # festen Satz, nie den Rohtext. Bei einer Liste heisst 404 "Firma unbekannt" (eine Stoerung, die Firma bindet der
    # Server): das bleibt der feste Satz aus chat_werkzeuge._api_fehler_glaetten.
    if kennung is not None and antwort.get("ok") is not True \
            and str(antwort.get("fehler") or "").startswith(_HTTP_404):
        return {"ok": False, "fehler": NICHT_DA}
    return antwort


def _stueck(kennung: object) -> object:
    """Kennung eines Stuecks; ein fehlender Wert ("" oder None) zaehlt als ungueltig, nicht als Liste."""
    return "" if kennung is None else kennung


def plan_lesen(firma: str, tage: int = TAGE_VORGABE) -> dict:
    """Liest den Kampagnenplan der nächsten `tage` Tage (Vorschläge, geplante und verschobene Termine).
    Lies ihn, bevor du einen Termin vorschlägst, damit nichts doppelt oder zu dicht kommt."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    return _lesen(firma, "/plan", tage=max(1, min(int(tage or TAGE_VORGABE), TAGE_MAX)))


def kampagnen_lesen(firma: str) -> dict:
    """Listet die Kampagnen mit Stand, Zeitraum und Zahl der Beiträge.
    Nimm das, wenn es um Kampagnen allgemein geht oder du die id einer Kampagne suchst."""
    return _lesen(firma, "/kampagnen")


def kampagne_lesen(firma: str, kampagne: str) -> dict:
    """Liest eine Kampagne mit Ziel, Zielgruppe, Kernbotschaft, Kanälen und ihren Beiträgen.
    Nimm das, wenn es um eine bestimmte Kampagne geht. kampagne: die id aus kampagnen_lesen."""
    return _lesen(firma, "/kampagnen", _stueck(kampagne))


def newsletter_lesen(firma: str) -> dict:
    """Listet die Newsletter-Entwürfe mit Titel, Stand und Zahl der Fassungen.
    Nimm das, wenn es um Newsletter geht oder du die id eines Entwurfs suchst."""
    return _lesen(firma, "/newsletter")


def entwurf_lesen(firma: str, entwurf: str) -> dict:
    """Liest einen Newsletter-Entwurf: Betreff und die Texte der neuesten Fassung.
    Nimm das, bevor du etwas zu einem bestimmten Entwurf sagst. entwurf: die id aus newsletter_lesen."""
    return _lesen(firma, "/newsletter", _stueck(entwurf))


def reels_lesen(firma: str) -> dict:
    """Listet die letzten Reels mit Titel, Stand und Befund der Prüfung.
    Nimm das, wenn es um Reels geht oder du die id eines Reels suchst."""
    return _lesen(firma, "/reels")


def reel_lesen(firma: str, reel: str) -> dict:
    """Liest ein Reel mit Briefing, Stand, Befund und Änderungswunsch.
    Nimm das, wenn es um ein bestimmtes Reel geht. reel: die id aus reels_lesen."""
    return _lesen(firma, "/reels", _stueck(reel))


def podcast_lesen(firma: str) -> dict:
    """Listet die Podcast-Folgen mit Titel, Stand und Dauer.
    Nimm das, wenn es um den Podcast geht oder du die id einer Folge suchst."""
    return _lesen(firma, "/podcast")


def folge_lesen(firma: str, folge: str) -> dict:
    """Liest eine Podcast-Folge mit Skript, Sprache, Stand und Befund.
    Nimm das, wenn es um eine bestimmte Folge geht. folge: die id aus podcast_lesen."""
    return _lesen(firma, "/podcast", _stueck(folge))


def videos_lesen(firma: str) -> dict:
    """Listet die langen Videos aus der Werkbank mit Thema, Stand und dem, was auf ein Ja wartet.
    Nimm das, wenn es um lange Videos geht oder du die id eines Videos suchst."""
    return _lesen(firma, "/werkbank")


def video_lesen(firma: str, video: str) -> dict:
    """Liest ein langes Video aus der Werkbank: Gliederung, Szenen mit Sprechtext und offene Vorschläge.
    Nimm das, wenn es um ein bestimmtes langes Video geht. video: die id aus videos_lesen oder das werk aus dem
    Seitenbezug."""
    return _lesen(firma, "/werkbank", _stueck(video))


def wartet_auf_dich(firma: str) -> dict:
    """Zeigt, was auf ein Ja des Betreibers wartet: Vorschläge im Plan, Videos, Übergaben und Merkzettel-Vorschläge.
    Nimm das zuerst, wenn der Betreiber fragt, was ansteht oder was auf ihn wartet."""
    return _lesen(firma, "/wartet")


def merkzettel_lesen(firma: str) -> dict:
    """Liest den Merkzettel: geltende Vorlieben und Absprachen und noch offene Vorschläge.
    Nimm das, bevor du etwas für den Merkzettel vorschlägst, damit nichts doppelt kommt."""
    return _lesen(firma, "/merkzettel")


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


def _am_video(firma: str, werk: str, weg: str, nutzlast: dict) -> dict:
    """POST an einen Weg des offenen Videos. Eine Ablehnung mit Inhalt (200, ok false) wird `fehler` mit dem Satz und
    `szenen` mit dem ganzen gespeicherten Text. Eine Antwort ohne die erwarteten Felder wirft (der Server macht daraus
    einen festen Satz), sie ist nie ein Erfolg."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    if not isinstance(werk, str) or not _UUID.fullmatch(werk):
        return {"ok": False, "fehler": KEIN_VIDEO}
    from spaces.marketing.chat.bereiche import TITEL_MAX
    from spaces.marketing.claw import werkzeuge as claw

    werk = werk.lower()
    antwort = claw._api(f"{WEG}/werkbank/{werk}/{weg}?" + urllib.parse.urlencode({"firma": firma}), nutzlast)
    if not antwort["ok"]:
        return antwort
    daten = antwort["daten"]
    if daten.get("ok") is not True:
        return {"ok": False, "fehler": daten["grund"], "szenen": daten["szenen"]}
    nrn = [str(s["nr"]) for s in daten["szenen"]]
    titel = ("Szene " if len(nrn) == 1 else "Szenen ") + ", ".join(nrn)
    return {"ok": True, "szenen": daten["szenen"], "angelegt": {
        "bereich": "werkbank", "bezug": {"bereich": "werkbank", "werk": werk}, "titel": titel[:TITEL_MAX]}}


def video_wunsch_eintragen(firma: str, werk: str, szenen: list[int], wunsch: str, ersetzen: bool = False,
                           bisher: str = "") -> dict:
    """Merkt einen Wunsch für eine oder mehrere Szenen des offenen Videos vor, für alle genannten oder keine.
    Am Video ändert das noch nichts; das löst erst der Betreiber auf der Seite aus.
    szenen: die Nummern der Szenen. wunsch: höchstens 2000 Zeichen; er kommt als neue Zeile zum gespeicherten dazu.
    ersetzen: true schreibt ihn stattdessen anstelle des gespeicherten, ein leerer wunsch löscht diesen. Das geht nur,
    wenn bisher wörtlich der gespeicherte Text ist (wunsch_entwurf aus video_lesen).
    Die Antwort nennt je Szene den ganzen Text, der jetzt gespeichert ist, und den vorherigen."""
    return _am_video(firma, werk, "wuensche",
                     {"szenen": szenen, "wunsch": wunsch, "ersetzen": ersetzen, "bisher": bisher})


def video_ton_vormerken(firma: str, werk: str, szenen: list[int], zuruecknehmen: bool = False) -> dict:
    """Merkt „Nur Ton neu“ für eine oder mehrere fertige Szenen des offenen Videos vor, für alle genannten oder keine:
    derselbe Text wird noch einmal gesprochen. Das löst erst der Betreiber auf der Seite aus.
    szenen: die Nummern der Szenen. zuruecknehmen: true nimmt den Vermerk wieder weg."""
    return _am_video(firma, werk, "ton", {"szenen": szenen, "zuruecknehmen": zuruecknehmen})


def marke_lesen(firma: str) -> dict:
    """Liest das geltende Markenprofil: Farben, Schriften, Stimme und Abschnitte.
    Nutze es, damit Vorschläge zur Marke passen; ändern kannst du die Marke hier nicht."""
    fehlt = _ohne_firma(firma)
    if fehlt:
        return fehlt
    from spaces.marketing.claw import werkzeuge as claw

    return claw._api("/api/agent/chat/marke?" + urllib.parse.urlencode({"firma": firma}))

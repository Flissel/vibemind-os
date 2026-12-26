"""YouTube-Schnittstelle (Data API v3) fuer die Vorbilder-Suche: suchen und Einzelheiten holen.

Der Schluessel geht nur im Kopf ``X-Goog-Api-Key`` hinaus. Er steht nie in einer Adresse, einem ``repr`` oder einer
Ausnahme; ``YouTubeFehler`` traegt nur eine Art und einen festen Satz, nie Text aus der Antwort.
Titel und Beschreibungen sind fremde Daten und werden hier nur weitergereicht.

Ein Eintrag ohne Kennung, Titel, Kanalkennung oder lesbaren Zeitpunkt faellt weg. Fehlt etwas anderes, bleibt er
stehen: Zahlen der Statistik und ``tonspur`` werden ``None``, Dauer und Masse 0, die uebrigen Texte leer und die
beiden Schalter ``False``.
"""
from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Callable

from vorbilder_themen import Suchsatz

GRUNDADRESSE = "https://www.googleapis.com/youtube/v3/"
ZEITLIMIT_S = 20
ANTWORT_MAX = 4 * 1024 * 1024
JE_ABRUF = 50                    # Treffer je Suche und Kennungen je Aufruf, mehr nimmt YouTube nicht
KANTE_MAX = 720                  # ohne maxWidth/maxHeight nennt YouTube keine Masse des Abspielers
DAUERN = frozenset({"short", "medium"})          # Filter videoDuration der Suche

SAETZE = {
    "schluessel": "YouTube hat den Schlüssel abgelehnt.",
    "tagesmenge": "YouTube hat abgelehnt: Tagesmenge erreicht.",
    "nicht_erreichbar": "YouTube war nicht erreichbar.",
    "unerwartet": "YouTube hat unerwartet geantwortet.",
}
_GRUENDE_SCHLUESSEL = frozenset({
    "API_KEY_INVALID", "keyInvalid", "keyExpired", "accessNotConfigured", "SERVICE_DISABLED", "ipRefererBlocked",
    "API_KEY_SERVICE_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED"})
_GRUENDE_TAGESMENGE = frozenset({
    "quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"})

_DAUER = re.compile(r"P(?:([0-9]{1,9})D)?(?:T(?:([0-9]{1,9})H)?(?:([0-9]{1,9})M)?(?:([0-9]{1,9})S)?)?")
_ZAHL = re.compile(r"[0-9]{1,18}")

Holer = Callable[[str, dict[str, str], float], tuple[int, bytes]]    # Adresse, Koepfe, Zeitlimit -> Status, Rumpf


@dataclass(frozen=True)
class Video:
    id: str
    titel: str
    beschreibung: str
    kanal: str
    kanal_id: str
    veroeffentlicht: str         # UTC mit Z
    tonspur: str | None          # Sprache laut YouTube, z. B. "de" oder "en-US"
    sekunden: int
    breite: int
    hoehe: int
    aufrufe: int | None
    likes: int | None
    kommentare: int | None
    abos: int | None
    oeffentlich: bool
    einbettbar: bool


class YouTubeFehler(Exception):
    def __init__(self, art: str) -> None:
        self.art = art
        self.satz = SAETZE[art]
        super().__init__(self.satz)


# --- Abruf ----------------------------------------------------------------------------------------------------

class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Eine Weiterleitung naehme den Schluessel zu einer fremden Adresse mit."""

    def redirect_request(self, *_args, **_kwargs):
        return None


def http_holen(adresse: str, koepfe: dict[str, str], zeitlimit: float) -> tuple[int, bytes]:
    """GET; jeder Status kommt als Ergebnis zurueck, jede Stoerung der Verbindung als ``OSError``.

    Gelesen werden hoechstens ``ANTWORT_MAX`` Bytes. Eine laengere Antwort kommt abgeschnitten an, ist damit kein
    gueltiges JSON mehr und gilt als unerwartet.
    """
    anfrage = urllib.request.Request(adresse, headers=koepfe)
    try:
        try:
            antwort = urllib.request.build_opener(_OhneWeiterleitung()).open(anfrage, timeout=zeitlimit)
        except urllib.error.HTTPError as fehler:
            antwort = fehler
        with antwort:
            return antwort.status, antwort.read(ANTWORT_MAX)
    except http.client.HTTPException:
        raise OSError("Antwort unvollstaendig oder kein HTTP") from None


class YouTube:
    def __init__(self, schluessel: str, holen: Holer = http_holen) -> None:
        self._schluessel = schluessel
        self._holen = holen

    def suchen(self, satz: Suchsatz, seit: datetime, dauer: str = "short") -> list[str]:
        """Kennungen von Videos zum Suchsatz, meistgesehene zuerst, veroeffentlicht ab ``seit``.

        ``dauer`` ist der Filter von YouTube: ``short`` (unter 4 Minuten) oder ``medium`` (4 bis 20 Minuten).
        """
        if dauer not in DAUERN:
            raise ValueError("unbekannte Dauer")
        parameter = {"part": "snippet", "type": "video", "order": "viewCount", "videoDuration": dauer,
                     "publishedAfter": _utc(seit), "safeSearch": "strict", "maxResults": str(JE_ABRUF),
                     "q": satz.satz, "relevanceLanguage": satz.sprache}
        if satz.sprache == "de":
            parameter["regionCode"] = "DE"
        kennungen = (_text(_teil(eintrag, "id").get("videoId")) for eintrag in self._eintraege("search", parameter))
        return list(dict.fromkeys(k for k in kennungen if k))

    def einzelheiten(self, ids: list[str]) -> dict[str, Video]:
        """Videos nach Kennung, samt Abozahl ihres Kanals. Was YouTube nicht (mehr) kennt, fehlt im Ergebnis."""
        eintraege = [e for e in self._nach_kennung("videos", ids, {
            "part": "snippet,contentDetails,statistics,status,player",
            "maxWidth": str(KANTE_MAX), "maxHeight": str(KANTE_MAX)}) if _brauchbar(e)]
        kanaele = [_text(_teil(e, "snippet").get("channelId")) for e in eintraege]
        abos = {_text(k.get("id")): _abos(k) for k in self._nach_kennung("channels", kanaele, {
            "part": "statistics", "maxResults": str(JE_ABRUF)})}
        videos = (_video(e, abos) for e in eintraege)
        return {v.id: v for v in videos}

    def _nach_kennung(self, pfad: str, ids: list[str], parameter: dict[str, str]) -> list[dict[str, Any]]:
        eindeutig = list(dict.fromkeys(ids))
        return [eintrag for i in range(0, len(eindeutig), JE_ABRUF)
                for eintrag in self._eintraege(pfad, {**parameter, "id": ",".join(eindeutig[i:i + JE_ABRUF])})]

    def _eintraege(self, pfad: str, parameter: dict[str, str]) -> list[dict[str, Any]]:
        status, rumpf = self._abrufen(f"{GRUNDADRESSE}{pfad}?{urllib.parse.urlencode(parameter)}")
        daten = _json(rumpf)
        if status != 200:
            raise YouTubeFehler(_fehlerart(status, daten))
        eintraege = daten.get("items", []) if isinstance(daten, dict) else None
        if not isinstance(eintraege, list):
            raise YouTubeFehler("unerwartet")
        return [e for e in eintraege if isinstance(e, dict)]

    def _abrufen(self, adresse: str) -> tuple[int, bytes]:
        """Ein zweiter Versuch nur bei ``OSError`` und 5xx.

        Geworfen wird erst nach dem ``except``-Block: So haengt die urspruengliche Ausnahme, die Anfrage oder
        Schluessel nennen kann, auch nicht als ``__context__`` an ``YouTubeFehler``.
        """
        art = "nicht_erreichbar"
        for _ in range(2):
            try:
                status, rumpf = self._holen(adresse, {"X-Goog-Api-Key": self._schluessel}, ZEITLIMIT_S)
            except OSError:
                continue
            except ValueError:   # der Schluessel enthaelt Zeichen, die in keinem Kopf stehen duerfen
                art = "schluessel"
                break
            if status < 500:
                return status, rumpf
        raise YouTubeFehler(art)


# --- Antworten lesen ------------------------------------------------------------------------------------------

def sekunden(dauer: str) -> int:
    """Dauer nach ISO 8601 (``PT1M5S``) in Sekunden; 0, wenn sie leer oder unlesbar ist."""
    treffer = _DAUER.fullmatch(dauer)
    if not treffer:
        return 0
    tage, stunden, minuten, rest = (int(t or 0) for t in treffer.groups())
    return tage * 86400 + stunden * 3600 + minuten * 60 + rest


def _json(rumpf: bytes) -> object:
    try:
        return json.loads(rumpf)
    except ValueError:
        return None


def _fehlerart(status: int, daten: object) -> str:
    fehler = _teil(daten, "error")
    gruende = {_text(_dict(e).get("reason")) for feld in ("errors", "details")
               for e in (fehler.get(feld) if isinstance(fehler.get(feld), list) else [])}
    if status == 401 or gruende & _GRUENDE_SCHLUESSEL:
        return "schluessel"
    if status == 429 or gruende & _GRUENDE_TAGESMENGE:
        return "tagesmenge"
    return "unerwartet"


def _dict(wert: object) -> dict[str, Any]:
    return wert if isinstance(wert, dict) else {}


def _teil(wert: object, name: str) -> dict[str, Any]:
    return _dict(_dict(wert).get(name))


def _text(wert: object) -> str:
    """Zeichenkette oder leer; einzelne Surrogate werden ``?``, sonst liesse sich der Text nicht als UTF-8 ablegen."""
    return wert.encode("utf-8", "replace").decode("utf-8") if isinstance(wert, str) else ""


def _zahl(wert: object) -> int | None:
    """Nicht negative ganze Zahl aus Zeichenkette oder Zahl, sonst ``None``."""
    if isinstance(wert, bool) or not isinstance(wert, (str, int)):
        return None
    return int(wert) if _ZAHL.fullmatch(str(wert)) else None


def _utc(zeit: datetime) -> str:
    return zeit.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _zeitpunkt(wert: object) -> str:
    """Zeitpunkt in UTC mit ``Z``; leer, wenn er unlesbar ist oder keine Zeitzone nennt."""
    try:
        zeit = datetime.fromisoformat(_text(wert))
        return _utc(zeit) if zeit.tzinfo else ""
    except (ValueError, OverflowError):
        return ""


def _brauchbar(eintrag: dict[str, Any]) -> bool:
    kopf = _teil(eintrag, "snippet")
    return all((_text(eintrag.get("id")), _text(kopf.get("title")), _text(kopf.get("channelId")),
                _zeitpunkt(kopf.get("publishedAt"))))


def _abos(kanal: dict[str, Any]) -> int | None:
    zahlen = _teil(kanal, "statistics")
    return None if zahlen.get("hiddenSubscriberCount") is True else _zahl(zahlen.get("subscriberCount"))


def _video(eintrag: dict[str, Any], abos: dict[str, int | None]) -> Video:
    kopf, zahlen = _teil(eintrag, "snippet"), _teil(eintrag, "statistics")
    status, abspieler = _teil(eintrag, "status"), _teil(eintrag, "player")
    kanal_id = _text(kopf.get("channelId"))
    return Video(
        id=_text(eintrag.get("id")), titel=_text(kopf.get("title")), beschreibung=_text(kopf.get("description")),
        kanal=_text(kopf.get("channelTitle")), kanal_id=kanal_id,
        veroeffentlicht=_zeitpunkt(kopf.get("publishedAt")), tonspur=_text(kopf.get("defaultAudioLanguage")) or None,
        sekunden=sekunden(_text(_teil(eintrag, "contentDetails").get("duration"))),
        breite=_zahl(abspieler.get("embedWidth")) or 0, hoehe=_zahl(abspieler.get("embedHeight")) or 0,
        aufrufe=_zahl(zahlen.get("viewCount")), likes=_zahl(zahlen.get("likeCount")),
        kommentare=_zahl(zahlen.get("commentCount")), abos=abos.get(kanal_id),
        oeffentlich=status.get("privacyStatus") == "public", einbettbar=status.get("embeddable") is True)

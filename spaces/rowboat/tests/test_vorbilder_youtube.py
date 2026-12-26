"""YouTube-Abfragen der Vorbilder-Suche (deploy/headless/vorbilder/vorbilder_youtube.py).

Alle Antworten sind erfunden. ``http_holen`` laeuft nur gegen einen stdlib-HTTP-Server auf einem freien Loopback-Port,
nie gegen YouTube.
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import urllib.parse
from datetime import UTC, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
sys.path.insert(0, str(ORDNER))

import vorbilder_youtube  # noqa: E402
from vorbilder_themen import Suchsatz  # noqa: E402
from vorbilder_youtube import Video, YouTube, YouTubeFehler, http_holen, sekunden  # noqa: E402

JETZT = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)
SATZ = Suchsatz("Rad im Winter", "de")
GRUND = "https://www.googleapis.com/youtube/v3/"


# --- Erfundene Antworten ----------------------------------------------------------------------------------

def eintrag(kennung: str, kanal_id: str = "k0") -> dict:
    return {
        "id": kennung,
        "snippet": {"title": f"Titel {kennung}", "description": "Text", "channelTitle": "Werkstatt",
                    "channelId": kanal_id, "publishedAt": "2026-12-10T08:00:00Z", "defaultAudioLanguage": "de"},
        "contentDetails": {"duration": "PT45S"},
        "statistics": {"viewCount": "5000", "likeCount": "300", "commentCount": "12"},
        "status": {"privacyStatus": "public", "embeddable": True},
        "player": {"embedWidth": "405", "embedHeight": "720"},
    }


def kanal(kennung: str) -> dict:
    return {"id": kennung, "statistics": {"subscriberCount": "900", "hiddenSubscriberCount": False}}


class FakeHolen:
    """Schreibt Adressen und Koepfe mit; ``videos`` und ``kanaele`` ersetzen einzelne Eintraege der Antwort."""

    def __init__(self, videos: dict | None = None, kanaele: dict | None = None, treffer: list | None = None) -> None:
        self.videos, self.kanaele, self.treffer = videos or {}, kanaele or {}, treffer or []
        self.adressen: list[str] = []
        self.koepfe: list[dict[str, str]] = []
        self.zeitlimits: list[float] = []

    def __call__(self, adresse: str, koepfe: dict[str, str], zeitlimit: float) -> tuple[int, bytes]:
        self.adressen.append(adresse)
        self.koepfe.append(koepfe)
        self.zeitlimits.append(zeitlimit)
        ids = self.parameter[-1].get("id", "").split(",")
        items = {"search": lambda: self.treffer,
                 "videos": lambda: [self.videos.get(k, eintrag(k, f"k{n % 3}")) for n, k in enumerate(ids)],
                 "channels": lambda: [self.kanaele.get(k, kanal(k)) for k in ids]}[self._pfad(adresse)]()
        return 200, json.dumps({"items": items}).encode()

    @staticmethod
    def _pfad(adresse: str) -> str:
        assert adresse.startswith(GRUND)
        return adresse.removeprefix(GRUND).split("?")[0]

    @property
    def parameter(self) -> list[dict[str, str]]:
        return [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(a).query)) for a in self.adressen]

    def parameter_von(self, pfad: str) -> list[dict[str, str]]:
        return [p for a, p in zip(self.adressen, self.parameter) if self._pfad(a) == pfad]

    def zahl(self, pfad: str) -> int:
        return len(self.parameter_von(pfad))


class Folge:
    """Gibt der Reihe nach vor, was der Holer tut: eine Ausnahme werfen oder (Status, Rumpf) liefern."""

    def __init__(self, *schritte) -> None:
        self.schritte, self.n = schritte, 0

    def __call__(self, adresse, koepfe, zeitlimit):
        schritt = self.schritte[min(self.n, len(self.schritte) - 1)]
        self.n += 1
        if isinstance(schritt, Exception):
            raise schritt
        return schritt


def antwort(status: int, grund: str, feld: str = "errors") -> Folge:
    fehler = {"code": status, "message": "Schluessel geheim-123 abgelehnt",
              "errors": [{"reason": "badRequest", "message": "geheim-123"}]}
    fehler[feld] = [{"reason": grund, "message": "geheim-123"}]
    return Folge((status, json.dumps({"error": fehler}).encode()))


@pytest.fixture
def fake() -> FakeHolen:
    return FakeHolen()


# --- Suche ------------------------------------------------------------------------------------------------

def test_suche_parameter(fake):
    YouTube("geheim-123", fake).suchen(Suchsatz("Rad im Winter", "de"), datetime(2026, 12, 1, tzinfo=UTC))
    q = fake.parameter[0]
    assert q == {"part": "snippet", "type": "video", "order": "viewCount", "videoDuration": "short",
                 "publishedAfter": "2026-12-01T00:00:00Z", "safeSearch": "strict", "maxResults": "50",
                 "q": "Rad im Winter", "relevanceLanguage": "de", "regionCode": "DE"}
    assert fake.zahl("search") == 1 and fake.zeitlimits == [20]


def test_suche_mittellang(fake):
    """Fuer Erklaervideos: ``medium`` (4 bis 20 Minuten bei YouTube), sonst dieselbe Anfrage."""
    YouTube("k", fake).suchen(SATZ, JETZT, dauer="medium")
    YouTube("k", fake).suchen(SATZ, JETZT)
    kurz, mittel = fake.parameter[1], fake.parameter[0]
    assert mittel == {**kurz, "videoDuration": "medium"} and kurz["videoDuration"] == "short"


@pytest.mark.parametrize("dauer", ["long", "any", "", "short&type=channel"])
def test_suche_unbekannte_dauer(fake, dauer):
    with pytest.raises(ValueError):
        YouTube("k", fake).suchen(SATZ, JETZT, dauer=dauer)
    assert fake.adressen == []


def test_englisch_ohne_region(fake):
    YouTube("k", fake).suchen(Suchsatz("bike repair", "en"), JETZT)
    assert "regionCode" not in fake.parameter[0] and fake.parameter[0]["relevanceLanguage"] == "en"


def test_seit_geht_in_utc_hinaus(fake):
    YouTube("k", fake).suchen(SATZ, datetime(2026, 12, 1, 1, 30, 5, 999, tzinfo=timezone(timedelta(hours=1))))
    assert fake.parameter[0]["publishedAfter"] == "2026-12-01T00:30:05Z"


def test_sonderzeichen_im_satz_aendern_keine_parameter(fake):
    YouTube("k", fake).suchen(Suchsatz("Öl & Kette #1 &type=channel", "de"), JETZT)
    assert fake.parameter[0]["q"] == "Öl & Kette #1 &type=channel" and fake.parameter[0]["type"] == "video"


def test_suche_liefert_kennungen_ohne_krumme_und_doppelte():
    treffer = [{"id": {"videoId": "a"}}, {"id": {"channelId": "k"}}, {"id": "b"}, None, {}, {"id": {"videoId": 7}},
               {"id": {"videoId": ""}}, {"id": {"videoId": "c"}}, {"id": {"videoId": "a"}}]
    assert YouTube("k", FakeHolen(treffer=treffer)).suchen(SATZ, JETZT) == ["a", "c"]


def test_suche_ohne_treffer():
    assert YouTube("k", Folge((200, b"{}"))).suchen(SATZ, JETZT) == []


def test_schluessel_nur_im_kopf(fake):
    y = YouTube("geheim-123", fake)
    y.suchen(SATZ, JETZT)
    y.einzelheiten(["a"])
    assert [k["X-Goog-Api-Key"] for k in fake.koepfe] == ["geheim-123"] * 3
    assert "geheim-123" not in " ".join(fake.adressen) and "geheim-123" not in repr(y)


# --- Einzelheiten -----------------------------------------------------------------------------------------

def test_alle_felder(fake):
    assert YouTube("k", fake).einzelheiten(["a"]) == {"a": Video(
        id="a", titel="Titel a", beschreibung="Text", kanal="Werkstatt", kanal_id="k0",
        veroeffentlicht="2026-12-10T08:00:00Z", tonspur="de", sekunden=45, breite=405, hoehe=720,
        aufrufe=5000, likes=300, kommentare=12, abos=900, oeffentlich=True, einbettbar=True)}


def test_einzelheiten_in_fuenfzigern_und_abos(fake):     # 120 Kennungen, 3 Kanaele
    videos = YouTube("k", fake).einzelheiten([f"v{i:03}" for i in range(120)])
    assert len(videos) == 120 and fake.zahl("videos") == 3 and fake.zahl("channels") == 1
    assert [len(p["id"].split(",")) for p in fake.parameter_von("videos")] == [50, 50, 20]
    assert fake.parameter_von("videos")[0]["part"] == "snippet,contentDetails,statistics,status,player"
    assert fake.parameter_von("videos")[0]["maxWidth"] == fake.parameter_von("videos")[0]["maxHeight"] == "720"
    assert fake.parameter_von("channels")[0].items() >= {"part": "statistics", "maxResults": "50"}.items()
    assert sorted(fake.parameter_von("channels")[0]["id"].split(",")) == ["k0", "k1", "k2"]
    assert all(v.abos == 900 for v in videos.values())


def test_kanaele_in_fuenfzigern():
    ids = [f"v{i}" for i in range(60)]
    fake = FakeHolen(videos={k: eintrag(k, f"kanal-{k}") for k in ids})
    assert all(v.abos == 900 for v in YouTube("k", fake).einzelheiten(ids).values())
    assert [len(p["id"].split(",")) for p in fake.parameter_von("channels")] == [50, 10]


def test_doppelte_kennung_einmal_gefragt(fake):
    assert list(YouTube("k", fake).einzelheiten(["a", "b", "a"])) == ["a", "b"]
    assert fake.parameter_von("videos")[0]["id"] == "a,b"


def test_ohne_kennungen_keine_abfrage(fake):
    assert YouTube("k", fake).einzelheiten([]) == {} and fake.adressen == []


@pytest.fixture
def fake_ohne_likes() -> FakeHolen:
    video = eintrag("a")
    del video["statistics"]["likeCount"]
    return FakeHolen(videos={"a": video},
                     kanaele={"k0": {"id": "k0", "statistics": {"subscriberCount": "0", "hiddenSubscriberCount": True}}})


def test_verborgene_zahlen_sind_none(fake_ohne_likes):    # likeCount fehlt, hiddenSubscriberCount true
    v = YouTube("k", fake_ohne_likes).einzelheiten(["a"])["a"]
    assert v.likes is None and v.abos is None and v.aufrufe == 5000


def test_kanal_fehlt_in_der_antwort():
    v = YouTube("k", FakeHolen(kanaele={"k0": {}})).einzelheiten(["a"])["a"]
    assert v.abos is None and v.aufrufe == 5000


@pytest.mark.parametrize("teil,feld,wert,attribut,erwartet", [
    ("player", "embedWidth", 405, "breite", 405), ("player", "embedWidth", "breit", "breite", 0),
    ("player", "embedHeight", None, "hoehe", 0), ("contentDetails", "duration", None, "sekunden", 0),
    ("statistics", "viewCount", "viele", "aufrufe", None), ("statistics", "viewCount", "-1", "aufrufe", None),
    ("statistics", "viewCount", True, "aufrufe", None), ("statistics", "viewCount", "0", "aufrufe", 0),
    ("statistics", "viewCount", "9" * 5000, "aufrufe", None), ("statistics", "commentCount", [], "kommentare", None),
    ("snippet", "defaultAudioLanguage", None, "tonspur", None), ("snippet", "defaultAudioLanguage", 5, "tonspur", None),
    ("snippet", "description", None, "beschreibung", ""),
    ("snippet", "title", "Rad \ud83d", "titel", "Rad ?"),                 # einzelnes Surrogat: nicht als UTF-8 schreibbar
    ("snippet", "publishedAt", "2026-12-10T09:00:00.5+01:00", "veroeffentlicht", "2026-12-10T08:00:00Z"),
    ("status", "privacyStatus", "unlisted", "oeffentlich", False), ("status", "privacyStatus", None, "oeffentlich", False),
    ("status", "embeddable", False, "einbettbar", False), ("status", "embeddable", "false", "einbettbar", False)])
def test_einzelnes_feld(teil, feld, wert, attribut, erwartet):
    video = eintrag("a")
    video[teil][feld] = wert
    v = YouTube("k", FakeHolen(videos={"a": video})).einzelheiten(["a"])["a"]
    assert getattr(v, attribut) == erwartet and type(getattr(v, attribut)) is type(erwartet)


@pytest.mark.parametrize("teil", ["contentDetails", "statistics", "status", "player"])
@pytest.mark.parametrize("wert", [None, "krumm", []])
def test_fehlender_teil_laesst_das_video_stehen(teil, wert):
    video = eintrag("a") | {teil: wert}
    assert YouTube("k", FakeHolen(videos={"a": video})).einzelheiten(["a"])["a"].titel == "Titel a"


@pytest.mark.parametrize("krumm", [
    None, "text", {}, {"id": "a"}, eintrag("a") | {"id": None}, eintrag("a") | {"snippet": []},
    *({**eintrag("a"), "snippet": eintrag("a")["snippet"] | {feld: wert}} for feld, wert in [
        ("title", None), ("title", ""), ("channelId", None), ("publishedAt", None), ("publishedAt", "gestern"),
        ("publishedAt", "2026-12-10T08:00:00")])])
def test_krummer_eintrag_reisst_die_uebrigen_nicht_mit(krumm):
    assert list(YouTube("k", FakeHolen(videos={"a": krumm})).einzelheiten(["a", "b"])) == ["b"]


def test_surrogat_in_der_kanalkennung_stoert_die_kanalabfrage_nicht():
    fake = FakeHolen(videos={"a": eintrag("a", "k\ud83d")})
    assert YouTube("k", fake).einzelheiten(["a", "b"]).keys() == {"a", "b"}


@pytest.mark.parametrize("d,s", [("PT59S", 59), ("PT1M", 60), ("PT2M5S", 125), ("PT1H", 3600), ("P0D", 0), ("", 0),
                                 ("P1DT1S", 86401), ("PT", 0), ("PT5", 0), ("x PT5S", 0)])
def test_sekunden(d, s):
    assert sekunden(d) == s


# --- Fehler -----------------------------------------------------------------------------------------------

def fehler_von(holer) -> YouTubeFehler:
    with pytest.raises(YouTubeFehler) as f:
        YouTube("geheim-123", holer).suchen(SATZ, JETZT)
    # Weder die Ausnahme selbst noch eine angehaengte darf Anfrage, Antwort oder Schluessel tragen.
    assert "geheim-123" not in f"{f.value!r} {f.value} {f.value.satz}"
    assert f.value.__cause__ is None and f.value.__context__ is None
    return f.value


@pytest.mark.parametrize("feld", ["errors", "details"])
@pytest.mark.parametrize("status,grund,art", [
    (403, "quotaExceeded", "tagesmenge"), (429, "rateLimitExceeded", "tagesmenge"),
    (400, "badRequest", "unerwartet"), (400, "API_KEY_INVALID", "schluessel"),
    (403, "accessNotConfigured", "schluessel"), (500, "backendError", "nicht_erreichbar")])
def test_fehlerarten(status, grund, art, feld):           # der Rumpf enthaelt absichtlich den Schluessel
    assert fehler_von(antwort(status, grund, feld)).art == art


@pytest.mark.parametrize("art,satz", [
    ("schluessel", "YouTube hat den Schlüssel abgelehnt."), ("tagesmenge", "YouTube hat abgelehnt: Tagesmenge erreicht."),
    ("nicht_erreichbar", "YouTube war nicht erreichbar."), ("unerwartet", "YouTube hat unerwartet geantwortet.")])
def test_satz_je_art(art, satz):
    f = YouTubeFehler(art)
    assert (f.art, f.satz, str(f)) == (art, satz, satz)


@pytest.mark.parametrize("status,rumpf,art", [
    (200, b"kein json geheim-123", "unerwartet"), (200, b"\xff", "unerwartet"), (200, b"[]", "unerwartet"),
    (200, b'{"items": "x"}', "unerwartet"), (302, b"", "unerwartet"), (403, b"<html>", "unerwartet"),
    (403, b'{"error": "x"}', "unerwartet"), (403, b'{"error": {"errors": "x", "details": [null, {"reason": []}]}}', "unerwartet"),
    (429, b"", "tagesmenge"), (401, b"", "schluessel")])
def test_krumme_antwort(status, rumpf, art):
    holer = Folge((status, rumpf))
    assert fehler_von(holer).art == art and holer.n == 1


@pytest.mark.parametrize("schritt", [OSError("geheim-123"), TimeoutError(), (500, b""), (503, b"<html>")])
def test_nicht_erreichbar_genau_ein_zweiter_versuch(schritt):
    zaehler = Folge(schritt)
    assert fehler_von(zaehler).art == "nicht_erreichbar" and zaehler.n == 2


@pytest.mark.parametrize("schritt", [OSError(), (500, b"")])
def test_zweiter_versuch_gelingt(schritt):
    holer = Folge(schritt, (200, b'{"items": [{"id": {"videoId": "a"}}]}'))
    assert YouTube("k", holer).suchen(SATZ, JETZT) == ["a"] and holer.n == 2


def test_ablehnung_wird_nicht_wiederholt():
    holer = antwort(403, "quotaExceeded")
    fehler_von(holer)
    assert holer.n == 1


@pytest.mark.parametrize("schluessel", ["geheim-123\nX: y", "geheim-123ł"])
def test_nicht_sendbarer_schluessel_steht_in_keiner_ausnahme(schluessel, monkeypatch):
    # http.client lehnt den Kopf vor dem Senden ab und nennt den Wert in seiner Ausnahme.
    with socket.create_server(("127.0.0.1", 0)) as s:
        monkeypatch.setattr(vorbilder_youtube, "GRUNDADRESSE", f"http://127.0.0.1:{s.getsockname()[1]}/")
        with pytest.raises(YouTubeFehler) as f:
            YouTube(schluessel).suchen(SATZ, JETZT)
    assert f.value.art == "schluessel" and f.value.__context__ is None and "geheim" not in repr(f.value)


# --- http_holen gegen einen Server auf Loopback ------------------------------------------------------------

@pytest.fixture
def gegenstelle():
    class Handler(BaseHTTPRequestHandler):
        antworten = {"/gut": (200, b"ja"), "/fehler": (403, b"nein"), "/weiter": (302, b"woanders"),
                     "/gross": (200, b"x" * (4 * 1024 * 1024 + 10))}
        gesehen: list[tuple[str, str | None]] = []

        def log_message(self, *args) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            self.gesehen.append((self.path, self.headers.get("X-Goog-Api-Key")))
            if self.path == "/kaputt":
                self.wfile.write(b"das ist kein HTTP\r\n\r\n")
                return
            status, rumpf = self.antworten[self.path]
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/gut")
            self.send_header("Content-Length", str(len(rumpf)))
            self.end_headers()
            try:
                self.wfile.write(rumpf)
            except ConnectionError:          # /gross: der Leser hoert vorher auf
                pass

    Handler.gesehen = []
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.adresse, server.gesehen = f"http://127.0.0.1:{server.server_port}", Handler.gesehen
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("pfad,erwartet", [("/gut", (200, b"ja")), ("/fehler", (403, b"nein"))])
def test_http_holen_status_und_rumpf(gegenstelle, pfad, erwartet):
    assert http_holen(gegenstelle.adresse + pfad, {"X-Goog-Api-Key": "k"}, 5) == erwartet
    assert gegenstelle.gesehen == [(pfad, "k")]


def test_http_holen_folgt_keiner_weiterleitung(gegenstelle):
    assert http_holen(gegenstelle.adresse + "/weiter", {"X-Goog-Api-Key": "k"}, 5) == (302, b"woanders")
    assert [p for p, _ in gegenstelle.gesehen] == ["/weiter"]


def test_http_holen_liest_hoechstens_vier_megabyte(gegenstelle):
    status, rumpf = http_holen(gegenstelle.adresse + "/gross", {}, 5)
    assert status == 200 and len(rumpf) == 4 * 1024 * 1024


def test_http_holen_kaputte_antwort_ist_oserror(gegenstelle):
    with pytest.raises(OSError):
        http_holen(gegenstelle.adresse + "/kaputt", {}, 5)


def test_http_holen_zeitlimit():
    with socket.create_server(("127.0.0.1", 0)) as s, pytest.raises(OSError):      # nimmt an, antwortet nie
        http_holen(f"http://127.0.0.1:{s.getsockname()[1]}/", {}, 0.2)

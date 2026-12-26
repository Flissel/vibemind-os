"""MCP-Dienst rowboat-vorbilder (deploy/headless/vorbilder/server.py) gegen erfundene Antworten von YouTube.

Der Dienst laeuft mit dem echten YouTube-Modul; nur dessen Abruf ist ersetzt. Uhr und Zeitmessung sind stellbar.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import sys
import threading
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from starlette.testclient import TestClient

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
sys.path.insert(0, str(ORDNER))

# Eindeutiger Modulname: ein nacktes "server" kollidiert sonst mit anderen Testmodulen.
_spec = importlib.util.spec_from_file_location("vorbilder_server", ORDNER / "server.py")
server = importlib.util.module_from_spec(_spec)
sys.modules["vorbilder_server"] = server
_spec.loader.exec_module(server)

import vorbilder_ablage  # noqa: E402

ZUGANG = "dienst-zugang-0123456789abcdef"
YT_SCHLUESSEL = "youtube-geheim-fedcba9876543210"
GRUND = "Zeigt den Fehler zuerst."
WERKZEUGE = ["vorbilder_suchen", "vorbilder_eintragen", "vorbilder_liste", "vorbild_waehlen", "vorbild_abwaehlen"]

NICHT_NEU = "Nicht neu gesucht: letzte Suche 22.12., 17:03, wieder möglich ab 20:03."
MARKE_UNBEKANNT = {"fehler": "Diese Marke kenne ich nicht."}
NICHT_EINGERICHTET = {"fehler": "Die YouTube-Suche ist noch nicht eingerichtet."}
BESCHAEDIGT = {"fehler": "Die Datenablage ist beschädigt und wurde beiseitegelegt."}
NICHT_BEISEITE = {"fehler": "Die Datenablage ist beschädigt und ließ sich nicht beiseitelegen."}
UNVOLLSTAENDIG = "Dieses Urteil ist unvollständig."


def gesperrt(ab: str) -> dict:
    return {"fehler": f"Gerade läuft eine Suche. Auswählen geht wieder ab {ab}."}


# --- Erfundene Gegenstelle ------------------------------------------------------------------------------------

class Netz:
    """Abruf statt ``http_holen``: ``treffer`` je Suchsatz, ``videos`` je Kennung, ``stoerung`` je Satz oder Pfad."""

    def __init__(self) -> None:
        self.treffer: dict[str, list[str]] = {}
        self.treffer_mittel: dict[str, list[str]] = {}               # Suchen mit videoDuration=medium
        self.videos: dict[str, dict] = {}
        self.stoerung: dict[str, list] = {}          # Folge von Status oder Ausnahme; der letzte Schritt bleibt
        self.gesucht: list[str] = []
        self.dauern: list[str] = []                  # videoDuration je Suche, in derselben Folge wie gesucht
        self.abgefragt: list[str] = []               # Kennungen in videos.list
        self.leer: set[str] = set()                  # Pakete mit einer dieser Kennungen kommen leer zurueck
        self.beim_suchen = lambda: None
        self.ab_zeitpunkt = False                    # True: die Suche beachtet publishedAfter (einschliesslich)

    def __call__(self, adresse: str, koepfe: dict[str, str], zeitlimit: float) -> tuple[int, bytes]:
        assert koepfe == {"X-Goog-Api-Key": YT_SCHLUESSEL} and YT_SCHLUESSEL not in adresse
        teile = urllib.parse.urlsplit(adresse)
        frage = dict(urllib.parse.parse_qsl(teile.query))
        pfad = teile.path.rsplit("/", 1)[-1]
        if pfad == "search":
            self.gesucht.append(frage["q"])
            self.dauern.append(frage["videoDuration"])
            self.beim_suchen()
        # Stoerung je Satz und Dauer ("<satz>|medium") oder je Satz fuer beide Dauern oder je Pfad
        folge = self.stoerung.get(f"{frage.get('q')}|{frage.get('videoDuration')}") or self.stoerung.get(
            frage.get("q", pfad))
        if folge:
            schritt = folge.pop(0) if len(folge) > 1 else folge[0]
            if isinstance(schritt, Exception):
                raise schritt
            if schritt != 200:
                grund = "quotaExceeded" if schritt == 403 else "backendError"
                fehler = {"errors": [{"reason": grund, "message": YT_SCHLUESSEL}]}
                return schritt, json.dumps({"error": fehler}).encode()
        if pfad == "search":
            treffer = self.treffer_mittel if frage["videoDuration"] == "medium" else self.treffer
            items = [{"id": {"videoId": k}} for k in treffer.get(frage["q"], [])
                     if not self.ab_zeitpunkt or self.videos[k]["snippet"]["publishedAt"] >= frage["publishedAfter"]]
        elif pfad == "videos":
            gefragt = frage["id"].split(",")
            self.abgefragt += gefragt
            items = [] if self.leer & set(gefragt) else [self.videos[k] for k in gefragt if k in self.videos]
        else:
            items = [{"id": k, "statistics": {"subscriberCount": "900"}} for k in frage["id"].split(",")]
        return 200, json.dumps({"items": items}).encode()

    def finde(self, satz: str, *kennungen: str, **angaben) -> None:
        """Der Suchsatz bringt diese Videos, jedes von einem eigenen Kanal."""
        self.treffer[satz] = list(kennungen)
        for k in kennungen:
            self.videos.setdefault(k, video(k, **angaben))

    def finde_mittel(self, satz: str, *kennungen: str, **angaben) -> None:
        """Wie ``finde`` fuer die Suche nach Erklaervideos; die Videos sind quer und zehn Minuten lang."""
        self.treffer_mittel[satz] = list(kennungen)
        for k in kennungen:
            self.videos.setdefault(k, erklaervideo(k, **angaben))

    def suchen_mit(self, dauer: str) -> list[str]:
        return [q for q, d in zip(self.gesucht, self.dauern) if d == dauer]


def video(kennung: str, titel: str | None = None, text: str = "Text", kanal: str | None = None, aufrufe: int = 50_000,
          sichtbar: str = "public", dauer: str = "PT45S", breite: str = "405", hoehe: str = "720",
          tonspur: str | None = None) -> dict:
    eintrag = {"id": kennung,
               "snippet": {"title": titel or f"Titel {kennung}", "description": text, "channelTitle": "Werkstatt",
                           "channelId": kanal or f"kanal-{kennung}", "publishedAt": "2026-12-10T08:00:00Z"},
               "contentDetails": {"duration": dauer},
               "statistics": {"viewCount": str(aufrufe), "likeCount": "300", "commentCount": "12"},
               "status": {"privacyStatus": sichtbar, "embeddable": True},
               "player": {"embedWidth": breite, "embedHeight": hoehe}}
    if tonspur is not None:
        eintrag["snippet"]["defaultAudioLanguage"] = tonspur
    return eintrag


def erklaervideo(kennung: str, **angaben) -> dict:
    return video(kennung, **{"dauer": "PT10M5S", "breite": "720", "hoehe": "405", **angaben})


# --- Umgebung -------------------------------------------------------------------------------------------------

class Uhr:
    def __init__(self) -> None:
        self.jetzt = datetime(2026, 12, 22, 16, 3, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.jetzt

    def vor(self, **dauer) -> None:
        self.jetzt += timedelta(**dauer)

    def iso(self) -> str:
        return self.jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")


class Umgebung:
    """Ordner, Gegenstelle, Uhr und Dienst; jede Antwort des Dienstes bleibt fuer die Schluesselprobe liegen."""

    def __init__(self, wurzel: Path) -> None:
        self.firmen, self.seiten, self.daten = (wurzel / n for n in ("companys", "Vorbilder", "daten"))
        for ordner in (self.firmen, self.seiten, self.daten):
            ordner.mkdir()
        self.zugang, self.schluessel = wurzel / "zugang", wurzel / "youtube"
        self.zugang.write_text(ZUGANG + "\r\n", "utf-8")
        self.schluessel.write_text(YT_SCHLUESSEL + "\n", "utf-8")
        self.marken = "radhaus=Radhaus GmbH;kaffeeeck=Kaffee Eck"
        self.erklaer: str | None = None              # VORBILDER_ERKLAER; nicht gesetzt: keine zweite Klasse
        self.netz, self.uhr, self.sekunden, self.antworten = Netz(), Uhr(), 0.0, []
        self.start()

    def variablen(self, **anders) -> dict[str, str]:
        werte = {"VORBILDER_MARKEN": self.marken, "VORBILDER_ERKLAER": self.erklaer,
                 "FIRMEN_ORDNER": str(self.firmen), "SEITEN_ORDNER": str(self.seiten),
                 "ABLAGE_ORDNER": str(self.daten), "VORBILDER_ZUGANG_DATEI": str(self.zugang),
                 "YOUTUBE_SCHLUESSEL_DATEI": str(self.schluessel), **anders}
        return {k: v for k, v in werte.items() if v is not None}

    def start(self, ohne_schluessel: bool = False) -> None:
        youtube = None if ohne_schluessel else server.GezaehltesYouTube(YT_SCHLUESSEL, self.netz)
        umgebung = self.variablen(YOUTUBE_SCHLUESSEL_DATEI=None) if ohne_schluessel else self.variablen()
        self.aufbau = server.bauen(umgebung, youtube=youtube, uhr=self.uhr, monoton=lambda: self.sekunden)
        self.dienst = self.aufbau.dienst

    def profil(self, ordner: str, *themen: str) -> None:
        (self.firmen / ordner).mkdir(exist_ok=True)
        zeilen = "".join(f"- {t}\n" for t in themen)
        (self.firmen / ordner / "Marke.md").write_text(
            f"# {ordner}\n\n## Zielgruppe\nLeute mit Rad\n\n## Abgrenzung\nKein Verkauf\n\n## Themen\n{zeilen}", "utf-8")

    def suchen(self) -> dict:
        return self._merke(self.dienst.suchen())

    def eintragen(self, urteile) -> dict:
        return self._merke(self.dienst.eintragen(urteile))

    def liste(self, marke) -> dict:
        return self._merke(self.dienst.liste(marke))

    def waehlen(self, marke, nummer, *wunsch) -> dict:
        return self._merke(self.dienst.waehlen(marke, nummer, *wunsch))

    def abwaehlen(self, marke, nummer) -> dict:
        return self._merke(self.dienst.abwaehlen(marke, nummer))

    def _merke(self, antwort: dict) -> dict:
        assert json.loads(json.dumps(antwort)) == antwort
        self.antworten.append(antwort)
        return antwort

    def seite(self, marke: str = "radhaus") -> str:
        return (self.seiten / f"{marke}.md").read_bytes().decode("utf-8")

    def zustand(self) -> dict:
        return json.loads((self.daten / "zustand.json").read_text("utf-8"))

    def fund(self, kennung: str, marke: str = "radhaus") -> dict:
        return self.zustand()["funde"][marke][kennung]

    def auswahl(self, name: str = "radhaus-1.json") -> Path:
        return self.seiten / "Auswahl" / name

    def zaehler(self) -> int:
        return self.zustand()["laeufe"]["suchaufrufe"]["zahl"]

    def vorschlagen(self, *kennungen: str, marke: str = "radhaus") -> None:
        """Sucht, sagt zu den genannten ja und zu den uebrigen nein, und wartet die Sperre ab."""
        offen = {k["kennung"] for m in self.suchen()["marken"] if m["marke"] == marke for k in m["kandidaten"]}
        urteile = [ja(k, marke) for k in kennungen] + [nein(k, marke) for k in sorted(offen - set(kennungen))]
        assert self.eintragen(urteile)["eingetragen"] == len(kennungen)
        self.uhr.vor(minutes=31)


def ja(kennung: str, marke: str = "radhaus", grund: str = GRUND) -> dict:
    return {"marke": marke, "kennung": kennung, "ja": True, "grund": grund}


def nein(kennung: str, marke: str = "radhaus") -> dict:
    return {"marke": marke, "kennung": kennung, "ja": False, "grund": ""}


@pytest.fixture
def d(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    """radhaus mit zwei Suchsaetzen und vier brauchbaren Videos, kaffeeeck ohne Themen.

    Nach jedem Test: Keiner der beiden Schluessel steht in Antworten, Seiten, Ablage oder Protokoll.
    """
    caplog.set_level(logging.DEBUG)
    u = Umgebung(tmp_path)
    u.profil("Radhaus GmbH", "Rad im Winter", "en: bike repair")
    u.profil("Kaffee Eck")
    u.netz.finde("Rad im Winter", "a", "b")
    u.netz.finde("bike repair", "c", "d")
    yield u
    dateien = [p for p in tmp_path.rglob("*") if p.is_file() and p not in (u.zugang, u.schluessel)]
    alles = "\n".join([json.dumps(u.antworten), caplog.text, *(str(r.args) for r in caplog.records),
                       *(p.read_text("utf-8", "replace") for p in dateien)])
    assert ZUGANG not in alles and YT_SCHLUESSEL not in alles


def kennungen(antwort: dict, marke: str = "radhaus") -> list[str]:
    return [k["kennung"] for m in antwort["marken"] if m["marke"] == marke for k in m["kandidaten"]]


# --- Ganzer Weg -----------------------------------------------------------------------------------------------

def test_ganzer_weg(d):
    k = d.suchen()["marken"][0]["kandidaten"]
    r = d.eintragen([{"marke": "radhaus", "kennung": k[0]["kennung"], "ja": True, "grund": "Zeigt den Fehler zuerst."},
                     *({"marke": "radhaus", "kennung": x["kennung"], "ja": False, "grund": ""} for x in k[1:])])
    assert r["eingetragen"] == 1 and r["offen"] == 0
    assert r["abgelehnt"] == [] and r["satz"] == "1 Marke durchsucht, 1 neuer Fund."
    d.uhr.vor(minutes=31)
    assert d.waehlen("radhaus", 1, "den Einstieg") == {
        "status": "ausgewaehlt",
        "satz": "Nummer 1 ist ausgewählt. Der PC lädt das Video, vermisst es und löscht die Kopie danach; wie weit er ist, steht in Vorbilder/Uebernahme-Stand."}
    assert json.loads((d.seiten / "Auswahl" / "radhaus-1.json").read_text("utf-8")) == {
        "fassung": 1, "marke": "radhaus", "nummer": 1, "adresse": f"https://www.youtube.com/watch?v={k[0]['kennung']}",
        "format": "reel", "gewaehlt_am": d.uhr.iso(), "wunsch": "den Einstieg", "herunterladen_erlaubt": True,
        "stand": "offen"}
    assert "ausgewählt am 22.12." in d.seite() and "1 neuer Fund · 2 Themen durchsucht" in d.seite()


def test_suchen_liefert_die_vereinbarte_form(d):
    d.netz.videos["a"] = video("a", titel="Ti\u202etel\n" + "x" * 200, text="Zeile\x07 eins\n\nzwei " + "y" * 400)
    antwort = d.suchen()
    assert antwort.keys() == {"marken", "hinweise"} and antwort["hinweise"] == []
    [marke] = antwort["marken"]                      # nur Marken, zu denen es etwas zu beurteilen gibt
    assert (marke["marke"], marke["zielgruppe"], marke["abgrenzung"]) == ("radhaus", "Leute mit Rad", "Kein Verkauf")
    assert kennungen(antwort) == ["a", "c", "b", "d"]                  # reihum aus den Suchsaetzen
    assert marke["kandidaten"][0] == {
        "kennung": "a", "suchsatz": "Rad im Winter", "titel": "Titel " + "x" * 94,
        "beschreibung": "Zeile eins zwei " + "y" * 284, "kanal": "Werkstatt", "sekunden": 45, "aufrufe": 50_000,
        "likes": 300, "kommentare": 12, "abos": 900, "format": "reel"}
    assert marke["kandidaten"][1]["suchsatz"] == "bike repair"


def test_zielgruppe_gekuerzt_und_profil_mit_bom(d):
    datei = d.firmen / "Radhaus GmbH" / "Marke.md"
    text = f"## Themen\r\n- Rad im Winter\r\n## Zielgruppe\r\n{'z' * 600}\r\nZwei\r\n"
    datei.write_bytes(b"\xef\xbb\xbf" + text.encode())
    [marke] = d.suchen()["marken"]
    assert marke["zielgruppe"] == "z" * 500 and marke["abgrenzung"] == "" and d.netz.gesucht == ["Rad im Winter"]


def test_hoechstens_zehn_offene_zuerst(d):
    d.netz.finde("Rad im Winter", *(f"v{i}" for i in range(8)))
    d.netz.finde("bike repair")
    erste = kennungen(d.suchen())
    assert len(erste) == 8
    d.eintragen([nein("v0")])
    d.uhr.vor(hours=10)
    d.netz.finde("bike repair", *(f"n{i}" for i in range(20)))
    zweite = kennungen(d.suchen())
    assert len(zweite) == 10 and zweite[:7] == erste[1:] and all(k.startswith("n") for k in zweite[7:])
    assert len(d.zustand()["funde"]["radhaus"]) == 11                  # nur Ausgegebenes ist gespeichert


def test_thema_ist_der_satz_der_es_fand(d):
    d.netz.finde("Rad im Winter", "gross", "beide", aufrufe=10_000)    # fuer den englischen Satz zu wenig Aufrufe
    d.netz.finde("bike repair", "beide", "e")
    themen = {k["kennung"]: k["suchsatz"] for k in d.suchen()["marken"][0]["kandidaten"]}
    assert themen == {"gross": "Rad im Winter", "beide": "Rad im Winter", "e": "bike repair"}


def test_gleiches_video_zwei_marken(d):
    d.profil("Kaffee Eck", "Rad im Winter")
    antwort = d.suchen()
    assert "a" in kennungen(antwort) and kennungen(antwort, "kaffeeeck") == ["a", "b"]
    r = d.eintragen([ja("a"), ja("b"), nein("c"), nein("d"), ja("a", "kaffeeeck"), nein("b", "kaffeeeck")])
    assert r["eingetragen"] == 3 and r["satz"] == "2 Marken durchsucht, 3 neue Funde."
    assert (d.fund("a")["nummer"], d.fund("b")["nummer"], d.fund("a", "kaffeeeck")["nummer"]) == (1, 2, 1)
    assert "## Nr. 1 · Titel a" in d.seite() and "## Nr. 1 · Titel a" in d.seite("kaffeeeck")


# --- Wann gesucht wird ----------------------------------------------------------------------------------------

def test_zweiter_aufruf_sucht_nicht_neu(d):
    erste = d.suchen()
    d.uhr.vor(hours=2, minutes=59)
    assert d.suchen() == {"marken": erste["marken"], "hinweise": [NICHT_NEU]} and len(d.netz.gesucht) == 2
    d.uhr.vor(minutes=1)
    assert d.suchen() == erste and len(d.netz.gesucht) == 4


def test_ohne_neue_suche_behauptet_der_schlusssatz_keine(d):
    d.suchen()
    d.eintragen([ja("a"), nein("b"), nein("c")])
    d.uhr.vor(minutes=40)
    d.start()                                        # steht in der Ablage
    d.suchen()
    r = d.eintragen([ja("d")])
    assert r["satz"] == f"Keine neue Suche, 1 neuer Fund. {NICHT_NEU}"           # das Ja von vorhin zaehlt nicht mit
    assert d.suchen() == {"marken": [], "hinweise": [NICHT_NEU]}
    assert d.eintragen([])["satz"] == f"Keine neue Suche, 0 neue Funde. {NICHT_NEU}"
    d.uhr.vor(hours=3)
    d.netz.finde("Rad im Winter", "neu")
    assert d.suchen()["hinweise"] == []
    assert d.eintragen([ja("neu")])["satz"] == "1 Marke durchsucht, 1 neuer Fund."


def test_ohne_neue_suche_bleiben_die_hinweise_der_letzten(d):
    d.netz.stoerung["bike repair"] = [403]
    d.suchen()
    satz = "Tagesmenge erreicht, 1 von 2 Themen durchsucht."
    assert d.suchen()["hinweise"] == [NICHT_NEU, satz]
    d.uhr.vor(hours=3)
    d.netz.stoerung["Rad im Winter"] = [500]
    d.suchen()                                       # gescheitert, aber versucht
    assert "Nicht neu gesucht" not in d.eintragen([ja("a")])["satz"]


def test_wieder_moeglich_ab_ist_aufgerundet(d):
    d.uhr.vor(seconds=1)
    d.suchen()
    assert d.suchen()["hinweise"] == ["Nicht neu gesucht: letzte Suche 22.12., 17:03, wieder möglich ab 20:04."]


def test_abbruch_zwischen_suchen_und_eintragen(d):
    erste = d.suchen()
    d.start()                                        # neuer Dienst, dieselbe Ablage
    assert d.suchen()["marken"] == erste["marken"] and len(d.netz.gesucht) == 2
    d.uhr.vor(hours=10)
    zweite = kennungen(d.suchen())
    assert zweite == ["a", "c", "b", "d"] and len(d.netz.gesucht) == 4


def test_neuer_lauf_hebt_die_hoechstzahl_auf(d):
    d.netz.finde("Rad im Winter", "a", "b", "e")
    d.suchen()
    r = d.eintragen([ja(k) for k in "acbde"])
    assert r["eingetragen"] == 3 and r["offen"] == 2
    assert r["abgelehnt"] == [{"kennung": k, "satz": "Höchstens drei je Marke und Lauf."} for k in "de"]
    assert "2 Funde warten noch auf Beurteilung." in d.seite()
    d.uhr.vor(hours=10)
    assert kennungen(d.suchen()) == ["d", "e"]
    r = d.eintragen([ja("d"), ja("e")])
    assert r["eingetragen"] == 2 and r["satz"] == "1 Marke durchsucht, 2 neue Funde."


def test_lauf_ohne_kandidaten_endet_selbst(d):
    d.netz.treffer.clear()
    assert d.suchen() == {"marken": [], "hinweise": []}
    assert d.zustand()["laeufe"]["beendet_am"] == d.uhr.iso()
    assert "Nichts gefunden, das die Grenzen erfüllt." in d.seite()
    assert d.eintragen([])["satz"] == "1 Marke durchsucht, 0 neue Funde."


def test_suchfenster_einundzwanzig_tage(d, monkeypatch):
    seit = []
    echt = server.GezaehltesYouTube.suchen
    monkeypatch.setattr(server.GezaehltesYouTube, "suchen", lambda y, satz, ab: seit.append(ab) or echt(y, satz, ab))
    d.suchen()
    assert seit == [d.uhr.jetzt - timedelta(days=21)] * 2


# --- Zweite Klasse: Erklaervideos -----------------------------------------------------------------------------

@pytest.fixture
def e(d):
    """Wie d, dazu Erklaervideos fuer radhaus: je Suchsatz ein brauchbares (x1, x2)."""
    d.erklaer = "radhaus"
    d.start()
    d.netz.finde_mittel("Rad im Winter", "x1")
    d.netz.finde_mittel("bike repair", "x2")
    return d


def test_zweite_klasse_nach_den_kurzvideos(e):
    antwort = e.suchen()
    assert list(zip(e.netz.gesucht, e.netz.dauern)) == [
        ("Rad im Winter", "short"), ("bike repair", "short"), ("Rad im Winter", "medium"), ("bike repair", "medium")]
    assert kennungen(antwort) == ["a", "c", "b", "d", "x1", "x2"] and antwort["hinweise"] == []
    assert [e.fund(k)["format"] for k in ("a", "x1", "x2")] == ["reel", "erklaervideo", "erklaervideo"]
    assert e.fund("x1")["thema"] == "Rad im Winter" and e.zaehler() == 4
    gesucht = e.zustand()["laeufe"]["gesucht"]["radhaus"]
    assert set(gesucht) == {"de:Rad im Winter", "en:bike repair", "*erklaer:de:Rad im Winter",
                            "*erklaer:en:bike repair"}
    assert e.zustand()["suchstaende"]["radhaus"]["saetze"] == [
        ["Rad im Winter", 2], ["bike repair", 2], ["*erklaer:Rad im Winter", 1], ["*erklaer:bike repair", 1]]


def test_zweite_klasse_aus_heisst_kein_aufruf(d):
    d.profil("Kaffee Eck", "Kaffee kochen")
    d.suchen()
    assert d.netz.suchen_mit("medium") == []
    d.erklaer = "kaffeeeck"
    d.start()
    d.uhr.vor(hours=10)
    d.netz.gesucht.clear(), d.netz.dauern.clear()
    d.suchen()
    assert d.netz.suchen_mit("medium") == ["Kaffee kochen"]
    assert d.netz.suchen_mit("short") == ["Rad im Winter", "bike repair", "Kaffee kochen"]


def test_zweite_klasse_hoechstens_zwei_je_marke_aelteste_zuerst(e):
    """Kurzvideos durchsuchen jeden Satz, die zweite Klasse je Lauf und Marke zwei, reihum."""
    saetze = ["Rad im Winter", "Kette pflegen", "Licht pruefen", "Reifen flicken"]
    e.profil("Radhaus GmbH", *saetze)
    e.profil("Kaffee Eck", "Kaffee kochen", "Bohnen mahlen", "Milch schaeumen")
    e.erklaer = "radhaus,kaffeeeck"
    e.start()
    laeufe = []
    for _ in range(3):
        e.netz.gesucht.clear(), e.netz.dauern.clear()
        e.suchen()
        assert e.netz.suchen_mit("short") == [*saetze, "Kaffee kochen", "Bohnen mahlen", "Milch schaeumen"]
        laeufe.append(e.netz.suchen_mit("medium"))
        e.uhr.vor(hours=10)
    assert laeufe == [["Rad im Winter", "Kette pflegen", "Kaffee kochen", "Bohnen mahlen"],
                      ["Licht pruefen", "Reifen flicken", "Milch schaeumen", "Kaffee kochen"],
                      ["Rad im Winter", "Kette pflegen", "Bohnen mahlen", "Kaffee kochen"]]


def test_suchfenster_je_klasse(e, monkeypatch):
    seit = []
    echt = server.GezaehltesYouTube.suchen
    monkeypatch.setattr(server.GezaehltesYouTube, "suchen",
                        lambda y, satz, ab, **art: seit.append((ab, art)) or echt(y, satz, ab, **art))
    e.suchen()
    jetzt = e.uhr.jetzt
    fenster = timedelta(days=28) - timedelta(seconds=1)
    assert seit == [(jetzt - timedelta(days=21), {})] * 2 + [(jetzt - fenster, {"dauer": "medium"})] * 2


@pytest.mark.parametrize("klasse", vorbilder_ablage.FORMATE)
def test_suchfenster_kuerzer_als_die_aufbewahrung(klasse):
    """Ein abgelehnter oder uebernommener Fund wird nach der Aufbewahrung geloescht; reichte das Suchfenster bis dahin,
    kaeme er als neuer Kandidat wieder. YouTube schliesst den Zeitpunkt von publishedAfter ein, deshalb echt kuerzer."""
    assert server.SUCHFENSTER[klasse] < vorbilder_ablage.AUFBEWAHRUNG


@pytest.mark.parametrize("klasse", vorbilder_ablage.FORMATE)
@pytest.mark.parametrize("sekundenbruch", [0, 999_999])
def test_geloeschter_fund_kommt_nicht_wieder(e, klasse, sekundenbruch):
    """Schlimmster Fall: veroeffentlicht im Augenblick des Findens, gesucht im Augenblick des Loeschens."""
    e.uhr.jetzt = e.uhr.jetzt.replace(microsecond=sekundenbruch)
    e.netz.ab_zeitpunkt = True
    neu = erklaervideo if klasse == "erklaervideo" else video
    e.netz.videos["n1"] = neu("n1")
    e.netz.videos["n1"]["snippet"]["publishedAt"] = e.uhr.iso()
    ziel = e.netz.treffer_mittel if klasse == "erklaervideo" else e.netz.treffer
    ziel["Rad im Winter"] = ["n1"]
    assert "n1" in kennungen(e.suchen())
    e.eintragen([nein("n1")])
    gefunden = datetime.fromisoformat(e.fund("n1")["gefunden_am"].replace("Z", "+00:00"))
    e.uhr.jetzt = gefunden + vorbilder_ablage.AUFBEWAHRUNG    # sekundengenau gespeichert; genau 28 Tage: geloescht
    antwort = e.suchen()
    assert "n1" not in e.zustand()["funde"]["radhaus"] and "n1" not in kennungen(antwort)
    e.uhr.vor(days=1)
    assert "n1" not in kennungen(e.suchen())


def test_ohne_den_abstand_kaeme_er_wieder(e, monkeypatch):
    """Gegenprobe: Ein Suchfenster gleich der Aufbewahrung liesse den geloeschten Fund wieder herein."""
    monkeypatch.setitem(server.SUCHFENSTER, "erklaervideo", vorbilder_ablage.AUFBEWAHRUNG)
    e.netz.ab_zeitpunkt = True
    e.netz.videos["n1"] = erklaervideo("n1")
    e.netz.videos["n1"]["snippet"]["publishedAt"] = e.uhr.iso()
    e.netz.treffer_mittel["Rad im Winter"] = ["n1"]
    e.suchen()
    e.eintragen([nein("n1")])
    e.uhr.vor(days=28)
    assert "n1" in kennungen(e.suchen())


def test_erklaervideo_filter(e):
    e.netz.finde_mittel("Rad im Winter", "x1", "kurz", "lang", "hoch", "stumm", "ohne", "de")
    angaben = {"kurz": {"dauer": "PT3M59S"}, "lang": {"dauer": "PT15M1S"}, "hoch": {"breite": "405", "hoehe": "720"},
               "stumm": {"tonspur": "zxx"}, "ohne": {"tonspur": None}, "de": {"tonspur": "de-DE", "dauer": "PT4M"}}
    for k, abw in angaben.items():
        e.netz.videos[k] = erklaervideo(k, **abw)
    e.netz.finde_mittel("bike repair", "a")                    # ein Kurzvideo taugt nicht als Erklaervideo
    antwort = e.suchen()
    erklaer = [k["kennung"] for k in antwort["marken"][0]["kandidaten"] if e.fund(k["kennung"])["format"] != "reel"]
    assert sorted(erklaer) == ["de", "ohne", "x1"] and e.fund("a")["format"] == "reel"


def test_abbruch_im_kurzvideo_teil_laesst_zweite_klasse_ausfallen(e):
    e.profil("Radhaus GmbH", "Rad im Winter", "en: bike repair", "Kette pflegen")

    def dauert():
        e.sekunden += 15
    e.netz.beim_suchen = dauert
    antwort = e.suchen()
    satz = "Zeit abgelaufen, 2 von 3 Themen durchsucht. Erklärvideos fallen in diesem Lauf aus."
    assert antwort["hinweise"] == [satz] and e.netz.suchen_mit("medium") == []
    assert satz in e.seite() and len(kennungen(antwort)) == 4
    e.uhr.vor(hours=10)
    e.sekunden = 0.0
    e.netz.beim_suchen = lambda: None
    e.netz.stoerung["bike repair|short"] = [500]
    satz = "YouTube war nicht erreichbar. 2 von 3 Themen durchsucht. Erklärvideos fallen in diesem Lauf aus."
    assert e.suchen()["hinweise"] == [satz] and e.netz.suchen_mit("medium") == []


def test_zeit_laeuft_in_der_zweiten_klasse_ab(e):
    """Die 30 Sekunden gelten fuer beide Klassen zusammen; was bis dahin gefunden ist, bleibt."""
    def dauert():
        e.sekunden += 12
    e.netz.beim_suchen = dauert
    antwort = e.suchen()
    satz = "Zeit abgelaufen, 1 von 2 Themen nach Erklärvideos durchsucht."
    assert antwort["hinweise"] == [satz] and e.netz.suchen_mit("medium") == ["Rad im Winter"]
    assert kennungen(antwort) == ["a", "c", "b", "d", "x1"] and e.zaehler() == 3
    assert satz in e.seite() and satz not in e.seite("kaffeeeck")
    e.uhr.vor(hours=10)
    e.sekunden = 0.0
    e.netz.beim_suchen = lambda: None
    e.netz.gesucht.clear(), e.netz.dauern.clear()
    assert e.suchen()["hinweise"] == [] and e.netz.suchen_mit("medium") == ["bike repair", "Rad im Winter"]


def test_abbruch_in_der_zweiten_klasse(e):
    e.netz.stoerung["Rad im Winter|medium"] = [500]
    antwort = e.suchen()
    satz = "YouTube war nicht erreichbar. 0 von 2 Themen nach Erklärvideos durchsucht."
    assert antwort["hinweise"] == [satz] and kennungen(antwort) == ["a", "c", "b", "d"]
    assert e.netz.suchen_mit("medium") == ["Rad im Winter"] * 2 and e.zaehler() == 4     # mit dem zweiten Versuch
    assert satz in e.seite() and satz not in e.seite("kaffeeeck")
    e.uhr.vor(hours=10)
    e.netz.stoerung.clear()
    e.netz.gesucht.clear(), e.netz.dauern.clear()
    assert e.suchen()["hinweise"] == [] and e.netz.suchen_mit("medium") == ["bike repair", "Rad im Winter"]


def test_zweiter_versuch_ueber_der_grenze_geht_nicht_hinaus(e):
    """Auch ein zweiter Versuch zaehlt; der dritte Aufruf einer Marke in der zweiten Klasse geht nicht hinaus."""
    e.netz.stoerung["bike repair|medium"] = [500, 200]
    antwort = e.suchen()
    assert e.netz.suchen_mit("medium") == ["Rad im Winter", "bike repair"] and e.zaehler() == 4
    assert antwort["hinweise"] == ["YouTube war nicht erreichbar. 1 von 2 Themen nach Erklärvideos durchsucht."]
    assert "x1" in kennungen(antwort) and "x2" not in kennungen(antwort)


def test_zweiter_versuch_frisst_den_zweiten_satz(e):
    """Brauchte der erste Satz zwei Aufrufe, faellt der zweite in diesem Lauf aus, ohne Abbruch."""
    e.netz.stoerung["Rad im Winter|medium"] = [500, 200]
    antwort = e.suchen()
    assert e.netz.suchen_mit("medium") == ["Rad im Winter"] * 2 and antwort["hinweise"] == []
    assert "x1" in kennungen(antwort)
    e.uhr.vor(hours=10)
    e.netz.gesucht.clear(), e.netz.dauern.clear()
    e.suchen()
    assert e.netz.suchen_mit("medium") == ["bike repair", "Rad im Winter"]                # der ausgefallene zuerst


def test_hoechstens_drei_offene_erklaervideos(e):
    """Die Grenze wirkt beim Aufnehmen: Der vierte offene Erklaervideo-Kandidat einer Marke kommt nicht dazu."""
    e.netz.finde_mittel("Rad im Winter", "x1", "x3", "x5")
    e.netz.finde_mittel("bike repair", "x2", "x4")
    erklaer = [k for k in kennungen(e.suchen()) if k.startswith("x")]
    assert erklaer == ["x1", "x2", "x3"] and set(e.zustand()["funde"]["radhaus"]) == {*"acbd", *erklaer}
    e.eintragen([nein("x1")])
    e.uhr.vor(hours=10)
    assert [k for k in kennungen(e.suchen()) if k.startswith("x")] == ["x2", "x3", "x5"]


def test_zehn_offene_fuer_beide_klassen(e):
    e.netz.finde("Rad im Winter", *(f"v{i}" for i in range(12)))
    antwort = e.suchen()
    assert len(kennungen(antwort)) == 10 and kennungen(antwort)[-2:] == ["x1", "x2"]


def test_drei_ja_fuer_beide_klassen_eine_nummernfolge(e):
    e.suchen()
    r = e.eintragen([ja("x2"), ja("a"), ja("x1"), ja("c")])
    assert r["eingetragen"] == 3 and r["abgelehnt"] == [{"kennung": "c", "satz": "Höchstens drei je Marke und Lauf."}]
    assert [(e.fund(k)["nummer"], e.fund(k)["format"]) for k in ("x2", "a", "x1")] == [
        (1, "erklaervideo"), (2, "reel"), (3, "erklaervideo")]


def test_kandidat_und_liste_tragen_das_format(e):
    antwort = e.suchen()
    assert [(k["kennung"], k["format"], k["sekunden"]) for k in antwort["marken"][0]["kandidaten"]][3:] == [
        ("d", "reel", 45), ("x1", "erklaervideo", 605), ("x2", "erklaervideo", 605)]
    e.eintragen([ja("x1"), ja("a")])
    assert [(f["nummer"], f["format"]) for f in e.liste("radhaus")["eintraege"]] == [(2, "reel"), (1, "erklaervideo")]


def test_auswahl_traegt_das_format(e):
    e.vorschlagen("x1", "a")
    assert e.waehlen("radhaus", 1, "den Aufbau")["status"] == "ausgewaehlt"
    assert e.waehlen("radhaus", 2)["status"] == "ausgewaehlt"
    erklaer = json.loads(e.auswahl().read_text("utf-8"))
    kurz = json.loads(e.auswahl("radhaus-2.json").read_text("utf-8"))
    assert erklaer == {"fassung": 1, "marke": "radhaus", "nummer": 1, "adresse": "https://www.youtube.com/watch?v=x1",
                       "format": "erklaervideo", "gewaehlt_am": e.uhr.iso(), "wunsch": "den Aufbau",
                       "herunterladen_erlaubt": True, "stand": "offen"}
    assert kurz["format"] == "reel" and kurz["fassung"] == 1
    assert e.waehlen("radhaus", 1, "die Folien") == ERGAENZT
    assert json.loads(e.auswahl().read_text("utf-8"))["format"] == "erklaervideo"


def test_ablage_der_fassung_1_im_dienst(d):
    """Ein Dienst mit Fassung 2 stellt die Datei des alten Dienstes um, ohne Schaden zu melden."""
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    zustand = d.zustand()
    zustand["fassung"] = 1
    for fund in zustand["funde"]["radhaus"].values():
        del fund["format"]
    alt = json.dumps(zustand).encode()
    (d.daten / "zustand.json").write_bytes(alt)
    d.start()
    assert d.liste("radhaus")["eintraege"][0] == {**d.liste("radhaus")["eintraege"][0], "format": "reel"}
    assert (d.daten / "zustand.json.fassung-1").read_bytes() == alt and d.zustand()["fassung"] == 2
    assert sorted(p.name for p in d.daten.iterdir()) == ["zustand.json", "zustand.json.fassung-1"]
    assert "beschädigt" not in d.seite() and d.fund("a")["stand"] == "ausgewaehlt"


@pytest.mark.parametrize("schon,satz", [
    (78, "Tagesmenge erreicht, 0 von 2 Themen nach Erklärvideos durchsucht."),
    (79, "Tagesmenge erreicht, 1 von 2 Themen durchsucht. Erklärvideos fallen in diesem Lauf aus.")])
def test_tagesgrenze_gilt_fuer_beide(e, schon, satz):
    e.suchen()
    zustand = e.zustand()
    zustand["laeufe"]["suchaufrufe"]["zahl"] = schon
    (e.daten / "zustand.json").write_text(json.dumps(zustand), "utf-8")
    e.uhr.vor(hours=4)
    e.netz.gesucht.clear(), e.netz.dauern.clear()
    assert e.suchen()["hinweise"] == [satz]
    assert e.netz.suchen_mit("medium") == [] and e.zaehler() == 80


# --- Stoerungen beim Suchen -----------------------------------------------------------------------------------

def test_ohne_schluessel(d):
    d.start(ohne_schluessel=True)
    assert d.suchen() == NICHT_EINGERICHTET
    assert "Die YouTube-Suche ist noch nicht eingerichtet." in d.seite()
    assert d.waehlen("radhaus", 9) == {"fehler": "Nummer 9 gibt es für diese Marke nicht."}            # keine Sperre


@pytest.mark.parametrize("inhalt", [None, "", " \r\n"])
def test_youtube_schluessel_fehlt_oder_leer(d, inhalt):
    d.schluessel.unlink()
    if inhalt is not None:
        d.schluessel.write_text(inhalt, "utf-8")
    assert server.bauen(d.variablen(), uhr=d.uhr).dienst.suchen() == NICHT_EINGERICHTET


@pytest.mark.parametrize("stoerung,satz", [
    (403, "Tagesmenge erreicht, 0 von 2 Themen durchsucht."),
    (500, "YouTube war nicht erreichbar. 0 von 2 Themen durchsucht."),
    (OSError(YT_SCHLUESSEL), "YouTube war nicht erreichbar. 0 von 2 Themen durchsucht."),
    (400, "YouTube hat unerwartet geantwortet. 0 von 2 Themen durchsucht.")])
def test_erste_suche_scheitert(d, stoerung, satz):
    d.netz.stoerung["Rad im Winter"] = [stoerung]
    assert d.suchen() == {"fehler": satz}
    assert satz in d.seite() and "Noch keine Suche gelaufen" in d.seite()
    assert d.eintragen([])["satz"] == satz           # behauptet keine Suche
    d.netz.stoerung.clear()
    assert len(kennungen(d.suchen())) == 4           # darf sofort wieder suchen
    assert satz not in d.seite()


def test_nach_gescheitertem_lauf_bleiben_alte_angaben(d):
    d.vorschlagen("a")
    d.uhr.vor(hours=10)
    d.netz.stoerung = {"Rad im Winter": [500], "bike repair": [500]}
    assert "fehler" in d.suchen()
    seite = d.seite()
    assert "Letzte Suche: 22.12.2026, 17:03 · 1 neuer Fund · 2 Themen durchsucht" in seite and "Nr. 1 ·" in seite
    assert "YouTube war nicht erreichbar." in seite


def test_tagesmenge_mitten_drin(d):
    d.profil("Radhaus GmbH", "Rad im Winter", "en: bike repair", "Kette pflegen")
    d.netz.stoerung["Kette pflegen"] = [403]
    antwort = d.suchen()
    satz = "Tagesmenge erreicht, 2 von 3 Themen durchsucht."
    assert kennungen(antwort) == ["a", "c", "b", "d"] and antwort["hinweise"] == [satz]
    assert satz in d.seite() and "2 Themen durchsucht" in d.seite()
    assert d.eintragen([ja("a")])["satz"] == (
        f"1 Marke durchsucht, 1 neuer Fund. 3 Kandidaten warten noch auf ein Urteil. {satz}")


def test_grund_nur_bei_betroffener_marke(d):
    d.profil("Kaffee Eck", "Kaffee kochen")
    d.netz.stoerung["Kaffee kochen"] = [500]
    d.suchen()
    satz = "YouTube war nicht erreichbar. 2 von 3 Themen durchsucht."
    assert satz in d.seite("kaffeeeck") and satz not in d.seite("radhaus")


def test_eigene_grenze(d):
    d.suchen()
    zustand = d.zustand()
    zustand["laeufe"]["suchaufrufe"]["zahl"] = 79
    (d.daten / "zustand.json").write_text(json.dumps(zustand), "utf-8")
    d.uhr.vor(hours=4)
    d.netz.gesucht.clear()
    assert d.suchen()["hinweise"] == ["Tagesmenge erreicht, 1 von 2 Themen durchsucht."]
    assert len(d.netz.gesucht) == 1 and d.zaehler() == 80
    d.uhr.vor(hours=3)
    assert d.suchen() == {"fehler": "Tagesmenge erreicht, 0 von 2 Themen durchsucht."}
    assert len(d.netz.gesucht) == 1


def test_jede_anfrage_zaehlt(d):
    """Auch der zweite Versuch, ob er gelingt oder nicht."""
    d.netz.stoerung = {"Rad im Winter": [500, 200], "bike repair": [500]}
    d.suchen()
    assert len(d.netz.gesucht) == d.zaehler() == 4


def test_gezaehlt_wird_vor_dem_absenden(d):
    """Stirbt der Dienst waehrend einer Suche, ist sie schon gezaehlt, auch ein zweiter Versuch."""
    staende = []
    d.netz.beim_suchen = lambda: staende.append(d.zaehler())
    d.netz.stoerung["Rad im Winter"] = [500, 200]
    d.suchen()
    assert staende == [1, 2, 3]


def test_unerwartete_ausnahme_im_zweiten_versuch_zaehlt(d):
    d.netz.stoerung["Rad im Winter"] = [500, RuntimeError("kaputt")]
    assert d.suchen() == {"fehler": "Im Dienst ist ein Fehler aufgetreten."}
    assert len(d.netz.gesucht) == d.zaehler() == 2


def test_was_sich_nicht_zaehlen_laesst_geht_nicht_hinaus(d, monkeypatch):
    d.netz.stoerung["Rad im Winter"] = [500, 200]
    d.netz.beim_suchen = lambda: _ablage_schreiben_scheitert(monkeypatch)
    assert d.suchen() == {"fehler": "Eine Datei des Dienstes ließ sich nicht lesen oder schreiben."}
    assert len(d.netz.gesucht) == 1


def test_zeitgrenze(d):
    d.profil("Radhaus GmbH", "Rad im Winter", "en: bike repair", "Kette pflegen")

    def dauert():
        d.sekunden += 15
    d.netz.beim_suchen = dauert
    d.sekunden = 1000.0
    antwort = d.suchen()
    assert antwort["hinweise"] == ["Zeit abgelaufen, 2 von 3 Themen durchsucht."]
    assert d.netz.gesucht == ["Rad im Winter", "bike repair"] and len(kennungen(antwort)) == 4
    d.uhr.vor(hours=10)
    d.netz.gesucht.clear()
    d.suchen()
    assert d.netz.gesucht[0] == "Kette pflegen"      # was am laengsten nicht dran war, kommt zuerst


def test_einzelheiten_scheitern(d):
    """Kein Lauf: Alte Angaben bleiben, der naechste Aufruf sucht sofort wieder, gezaehlt ist trotzdem."""
    d.vorschlagen("a")
    begonnen = d.zustand()["laeufe"]["begonnen_am"]
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", "neu")
    d.netz.videos["a"] = video("a", aufrufe=99_000)
    d.netz.stoerung["videos"] = [500]
    satz = "YouTube war nicht erreichbar."
    assert d.suchen() == {"fehler": satz}
    seite = d.seite()
    assert satz in seite and "Letzte Suche: 22.12.2026, 17:03" in seite
    assert "Stand 22.12., 17:03: 50.000 Aufrufe" in seite
    assert d.zustand()["laeufe"]["begonnen_am"] == begonnen and d.zaehler() == 4
    assert d.eintragen([])["satz"] == satz           # behauptet keine Suche
    d.netz.stoerung.clear()
    assert kennungen(d.suchen()) == ["neu"] and d.zaehler() == 6
    assert satz not in d.seite() and "99.000 Aufrufe" in d.seite()


def test_leere_einzelheiten_gelten_als_gescheitert(d):
    """Eine leere, gueltige Antwort auf mehrere Kennungen nimmt keinen Fund und keine Auswahl mit."""
    d.vorschlagen("a", "c")
    d.waehlen("radhaus", 1, "den Einstieg")
    roh, funde = d.auswahl().read_bytes(), d.zustand()["funde"]
    d.uhr.vor(hours=10)
    videos, d.netz.videos = d.netz.videos, {}
    satz = "YouTube hat unerwartet geantwortet."
    assert d.suchen() == {"fehler": satz} and satz in d.seite()
    assert d.zustand()["funde"] == funde and funde["radhaus"]["a"]["stand"] == "ausgewaehlt"
    assert d.auswahl().read_bytes() == roh and "## Nr. 1 " in d.seite()
    d.netz.videos = videos
    assert "fehler" not in d.suchen() and len(d.netz.gesucht) == 6


def test_leeres_auffrischen_ohne_neue_treffer(d):
    """Die Suchen fanden nichts: Der Lauf zaehlt, nur die Zahlen der bekannten Funde bleiben alt."""
    d.vorschlagen("a", "c")
    d.waehlen("radhaus", 1)
    d.uhr.vor(hours=10)
    d.netz.treffer.clear()
    d.netz.videos.clear()
    satz = "YouTube hat unerwartet geantwortet."
    assert d.suchen() == {"marken": [], "hinweise": [satz]} and satz in d.seite()
    assert d.zustand()["laeufe"]["begonnen_am"] == d.uhr.iso()
    assert "Letzte Suche: 23.12.2026, 03:34 · 0 neue Funde · 2 Themen durchsucht" in d.seite()
    assert d.auswahl().exists() and "## Nr. 1 " in d.seite() and "## Nr. 2 " in d.seite()


def _hundert_neue(d) -> None:
    d.netz.finde("Rad im Winter", *(f"v{i}" for i in range(50)))
    d.netz.finde("bike repair", *(f"w{i}" for i in range(50)))


def test_ein_leeres_paket(d):
    """YouTube nimmt 50 Kennungen je Abfrage; eine leere Antwort darunter sagt nichts ueber ihre Kennungen."""
    d.vorschlagen("a", "c")
    d.waehlen("radhaus", 1)
    roh, funde = d.auswahl().read_bytes(), d.zustand()["funde"]["radhaus"]
    d.uhr.vor(hours=10)
    _hundert_neue(d)
    for k in "ac":
        d.netz.videos[k] = video(k, aufrufe=77_000)
    d.netz.leer = {"a"}                              # erstes von drei Paketen: a, c, v0 bis v47
    antwort = d.suchen()
    satz = "YouTube hat unerwartet geantwortet."
    assert kennungen(antwort) == ["v48", "w0", "v49", *(f"w{i}" for i in range(1, 8))]
    assert antwort["hinweise"] == [satz] and satz in d.seite()
    assert [d.fund(k) for k in "ac"] == [funde[k] for k in "ac"] and d.auswahl().read_bytes() == roh
    assert "| Rad im Winter | 2 |\n| bike repair | 50 |" in d.seite()
    d.netz.leer = set()
    d.uhr.vor(hours=10)
    d.suchen()
    assert d.seite().count("77.000 Aufrufe") == 2 and satz not in d.seite()


def test_alle_pakete_leer(d):
    """Auch das letzte Paket mit nur einer Kennung zaehlt dann nicht als Antwort."""
    d.vorschlagen("a", "c")
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", *(f"v{i}" for i in range(49)))
    d.netz.treffer["bike repair"] = []
    d.netz.videos.clear()
    funde = d.zustand()["funde"]
    assert d.suchen() == {"fehler": "YouTube hat unerwartet geantwortet."} and d.zustand()["funde"] == funde


def test_nur_das_paket_mit_den_neuen_ist_leer(d):
    """Bekannte kamen, zu keinem Gefundenen etwas: kein Lauf."""
    d.suchen()
    zustand = d.zustand()
    funde = zustand["funde"]["radhaus"]
    for i in range(46):
        funde[f"o{i}"] = {**funde["a"], "id": f"o{i}", "video": {**funde["a"]["video"], "id": f"o{i}"}}
        d.netz.videos[f"o{i}"] = video(f"o{i}")
    (d.daten / "zustand.json").write_text(json.dumps(zustand), "utf-8")
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", "n1", "n2")
    d.netz.treffer["bike repair"] = []
    d.netz.leer = {"n1"}
    assert d.suchen() == {"fehler": "YouTube hat unerwartet geantwortet."}
    assert d.zustand()["laeufe"]["begonnen_am"] == zustand["laeufe"]["begonnen_am"]
    assert len(d.zustand()["funde"]["radhaus"]) == 50


def test_einzige_gefragte_kennung_darf_fehlen(d):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", "a")
    d.netz.finde("bike repair", "a")                 # zweimal gefunden und bekannt, gefragt wird nach einer
    d.netz.videos.clear()
    assert d.suchen() == {"marken": [], "hinweise": []}
    assert "a" not in d.zustand()["funde"]["radhaus"] and not d.auswahl().exists()


# --- Marken und Profile ---------------------------------------------------------------------------------------

def test_ordner_fehlt(d):
    (d.firmen / "Kaffee Eck" / "Marke.md").unlink()
    (d.firmen / "Kaffee Eck").rmdir()
    antwort = d.suchen()
    assert len(kennungen(antwort)) == 4
    assert antwort["hinweise"] == ["kaffeeeck: Das Markenprofil wurde nicht gefunden."]
    assert "Das Markenprofil wurde nicht gefunden." in d.seite("kaffeeeck")


def test_ohne_themen(d):
    d.profil("Radhaus GmbH")
    assert d.suchen() == {"marken": [], "hinweise": ["Keine Themen gepflegt."]}
    assert d.netz.gesucht == [] and d.eintragen([])["satz"] == "Keine Themen gepflegt."
    for marke in ("radhaus", "kaffeeeck"):
        assert "Keine Themen gepflegt." in d.seite(marke)
    d.profil("Radhaus GmbH", "Rad im Winter")
    assert kennungen(d.suchen()) == ["a", "b"]       # kein Lauf, also auch keine drei Stunden Pause


def test_themen_entfernt(d):
    """Was noch auf ein Urteil wartet, faellt mit den Themen weg; Vorgeschlagenes und Ausgewaehltes bleibt."""
    d.profil("Kaffee Eck", "Rad im Winter")
    d.suchen()
    d.eintragen([ja("a"), ja("b"), nein("a", "kaffeeeck")])
    d.uhr.vor(minutes=31)
    d.waehlen("radhaus", 1)
    d.profil("Radhaus GmbH")
    assert kennungen(d.suchen()) == ["c", "d"]       # drei Stunden lang keine neue Suche, also noch alles da
    d.uhr.vor(hours=3)
    antwort = d.suchen()
    assert kennungen(antwort) == [] and kennungen(antwort, "kaffeeeck") == ["b"]
    assert [(d.fund(k)["stand"], d.fund(k)["video"]) for k in "cd"] == [("weggefallen", None)] * 2
    assert [d.fund(k)["stand"] for k in "ab"] == ["ausgewaehlt", "vorgeschlagen"] and d.auswahl().exists()
    assert "Beurteilung" not in d.seite() and "Keine Themen gepflegt." in d.seite()
    d.profil("Kaffee Eck")                           # jetzt hat keine Marke mehr Themen
    d.uhr.vor(hours=3)
    assert d.suchen()["marken"] == [] and d.fund("b", "kaffeeeck")["stand"] == "weggefallen"


@pytest.mark.parametrize("ordner_auch", [True, False])
def test_fehlendes_profil_laesst_kandidaten_stehen(d, ordner_auch):
    d.suchen()
    (d.firmen / "Radhaus GmbH" / "Marke.md").unlink()
    if ordner_auch:
        (d.firmen / "Radhaus GmbH").rmdir()
    d.uhr.vor(hours=10)
    assert kennungen(d.suchen()) == ["a", "c", "b", "d"]


def test_unlesbares_profil_laesst_kandidaten_stehen(d):
    d.suchen()
    (d.firmen / "Radhaus GmbH" / "Marke.md").unlink()
    (d.firmen / "Radhaus GmbH" / "Marke.md").mkdir()
    d.uhr.vor(hours=10)
    assert len(kennungen(d.suchen())) == 4 and "Das Markenprofil ist nicht lesbar." in d.seite()


def test_ohne_marken(d):
    d.marken = ""
    d.start()
    assert d.suchen() == {"marken": [], "hinweise": ["Keine Themen gepflegt."]}


def test_ausgelassene_zeilen_auf_der_seite(d):
    d.profil("Radhaus GmbH", *(f"Satz {i}" for i in range(1, 8)))
    d.suchen()
    assert len(d.netz.gesucht) == 6 and "- Satz 7\n" in d.seite()


def test_ausbeute_zaehlt_bekannte_und_ueberzaehlige(d):
    d.netz.finde("Rad im Winter", *(f"v{i}" for i in range(12)), "klein")
    d.netz.videos["klein"] = video("klein", aufrufe=10)
    d.suchen()
    d.uhr.vor(hours=10)
    d.suchen()
    assert "| Suchsatz | Passende Treffer beim letzten Lauf |" in d.seite()
    assert "| Rad im Winter | 12 |\n| bike repair | 2 |" in d.seite()


def _ordner_link(ziel: Path, link: Path) -> None:
    """Ordner-Symlink; unter Windows ohne Symlink-Recht ersatzweise eine Junction (auch ein Reparse-Punkt)."""
    try:
        os.symlink(ziel, link, target_is_directory=True)
    except (OSError, NotImplementedError) as e:
        if os.name != "nt":
            pytest.skip(f"Symlinks lassen sich hier nicht anlegen: {e}")
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))


def test_verknuepfter_ordner_wird_nicht_gelesen(d, tmp_path):
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "Marke.md").write_text("## Themen\n- geheim\n", "utf-8")
    _ordner_link(draussen, d.firmen / "Verknuepft")
    d.marken = "radhaus=Verknuepft"
    d.start()
    assert d.suchen()["hinweise"] == ["Keine Themen gepflegt.", "radhaus: Das Markenprofil ist nicht lesbar."]
    assert d.netz.gesucht == []


# --- Eintragen ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("urteil,kennung", [
    ("nur Text", ""), (None, ""), ({}, ""), ({"marke": "radhaus", "ja": True, "grund": "x"}, ""),
    ({"kennung": "a", "ja": True, "grund": "x"}, "a"), ({"marke": "radhaus", "kennung": "a", "grund": "x"}, "a"),
    ({**ja("a"), "ja": "ja"}, "a"), ({**ja("a"), "ja": 1}, "a"), ({**ja("a"), "grund": None}, "a"),
    ({"marke": "radhaus", "kennung": "a", "ja": True}, "a"), ({**ja("a"), "marke": ["radhaus"]}, "a"),
    ({**ja("a"), "kennung": 7}, "")])
def test_unvollstaendige_urteile(d, urteil, kennung):
    d.suchen()
    r = d.eintragen([urteil, ja("b")])
    assert r["eingetragen"] == 1 and r["abgelehnt"] == [{"kennung": kennung, "satz": UNVOLLSTAENDIG}]
    assert d.fund("a")["stand"] == "offen"


@pytest.mark.parametrize("urteile,satz", [
    ([{**ja(k), "ja": "ja"} for k in "abcd"], "Kein Urteil war gültig, 4 Kandidaten warten noch."),
    ([ja("fremd"), "Text"], "Kein Urteil war gültig, 4 Kandidaten warten noch."),
    ([], "Es kam kein Urteil an, 4 Kandidaten warten noch.")])
def test_wirkt_kein_urteil_geht_der_lauf_weiter(d, urteile, satz):
    d.suchen()
    seite, zustand = d.seite(), d.zustand()
    d.uhr.vor(minutes=5)
    assert d.eintragen(urteile) == {"fehler": satz}
    assert d.seite() == seite and d.zustand() == zustand and zustand["laeufe"]["beendet_am"] is None
    d.uhr.vor(minutes=54)
    assert d.waehlen("radhaus", 1) == gesperrt("18:03")                # die Sperre aus dem Suchen gilt weiter
    assert d.eintragen([ja("a")])["eingetragen"] == 1


def test_einzahl_beim_rest(d):
    d.suchen()
    r = d.eintragen([nein(k) for k in "abc"])        # auch ein Nein wirkt
    assert (r["eingetragen"], r["offen"]) == (0, 1)
    assert r["satz"] == "1 Marke durchsucht, 0 neue Funde. 1 Kandidat wartet noch auf ein Urteil."
    assert d.eintragen([]) == {"fehler": "Es kam kein Urteil an, 1 Kandidat wartet noch."}
    assert d.eintragen([ja("a")]) == {"fehler": "Kein Urteil war gültig, 1 Kandidat wartet noch."}


def test_nein_braucht_keinen_grund(d):
    d.suchen()
    assert d.eintragen([{"marke": "radhaus", "kennung": "a", "ja": False}])["abgelehnt"] == []
    assert d.fund("a")["stand"] == "abgelehnt"


def test_fremde_kennung_und_marke(d):
    d.suchen()
    r = d.eintragen([ja("fremd\u202e\n" + "x" * 200), ja("a", "fremd"), ja("b", grund="x" * 201), ja("a")])
    assert r["eingetragen"] == 1 and r["offen"] == 3
    assert r["abgelehnt"] == [{"kennung": "fremd " + "x" * 94, "satz": "Unbekannte Kennung."},
                              {"kennung": "a", "satz": "Diese Marke kenne ich nicht."},
                              {"kennung": "b", "satz": "Begründung fehlt oder ist zu lang."}]


def test_modell_kann_zahlen_nicht_setzen(d):
    d.suchen()
    assert d.eintragen([{**ja("a"), "aufrufe": 999_999_999, "titel": "Falsch", "nummer": 77}])["eingetragen"] == 1
    assert "Falsch" not in d.seite() and "999.999.999" not in d.seite()
    assert "## Nr. 1 · Titel a" in d.seite() and "50.000 Aufrufe" in d.seite()


def test_begruendung_wird_gesaeubert(d):
    d.suchen()
    d.eintragen([ja("a", grund="Zeigt\x07 den\nFehler\u202e.")])
    assert d.fund("a")["grund"] == "Zeigt den Fehler."


def test_zu_viele_oder_keine_liste(d):
    d.suchen()
    assert d.eintragen([ja("a")] * 201) == {"fehler": "Höchstens 200 Urteile je Aufruf."}
    for wert in (None, "text", {"marke": "radhaus"}):
        assert d.eintragen(wert) == {"fehler": "Erwartet wird eine Liste von Urteilen."}
    assert d.fund("a")["stand"] == "offen" and d.zustand()["laeufe"]["beendet_am"] is None


# --- Sperre ---------------------------------------------------------------------------------------------------

def test_sperre(d):
    d.suchen()
    d.uhr.vor(minutes=59)
    assert d.waehlen("radhaus", 1) == d.abwaehlen("radhaus", 1) == gesperrt("18:03")
    d.start()
    assert d.waehlen("radhaus", "keine Zahl") == gesperrt("18:03")     # ueberlebt den Neustart, gilt vor der Nummer
    d.eintragen([ja("a")])
    d.uhr.vor(minutes=29, seconds=59)
    assert d.waehlen("radhaus", 1) == gesperrt("18:32")
    d.uhr.vor(seconds=1)
    assert d.waehlen("radhaus", 1)["status"] == "ausgewaehlt"


def test_ende_der_sperre_ist_aufgerundet(d):
    d.uhr.vor(seconds=1)
    d.suchen()
    assert d.waehlen("radhaus", 1) == gesperrt("18:04")
    d.uhr.vor(minutes=60)                            # um 18:03:01 waere "ab 18:03" falsch gewesen
    assert d.waehlen("radhaus", 1) == {"fehler": "Nummer 1 gibt es für diese Marke nicht."}


def test_sperre_endet_ohne_eintragen(d):
    d.suchen()
    d.uhr.vor(minutes=60)
    assert d.waehlen("radhaus", 1) == {"fehler": "Nummer 1 gibt es für diese Marke nicht."}


def test_sperre_auch_nach_gescheiterter_suche(d):
    d.vorschlagen("a")
    d.uhr.vor(hours=10)
    d.netz.stoerung = {"Rad im Winter": [500], "bike repair": [500]}
    d.suchen()                                       # 23.12., 03:34
    d.uhr.vor(minutes=59)
    assert d.waehlen("radhaus", 1) == gesperrt("04:34")


def test_selbst_beendeter_lauf_sperrt_dreissig_minuten(d):
    d.vorschlagen("a")
    d.suchen()                                       # nichts mehr offen
    d.uhr.vor(minutes=29)
    assert d.waehlen("radhaus", 1) == gesperrt("18:04")
    d.uhr.vor(minutes=1)
    assert d.waehlen("radhaus", 1)["status"] == "ausgewaehlt"


# --- Auswaehlen -----------------------------------------------------------------------------------------------

ERGAENZT = {"status": "ausgewaehlt", "satz": "Nummer 1 bleibt ausgewählt, dein Wunsch ist ergänzt."}


def test_waehlen_zweimal(d):
    d.vorschlagen("a")
    erste = d.waehlen("radhaus", 1, "den Einstieg")
    roh = d.auswahl().read_bytes()
    d.uhr.vor(minutes=5)
    for wunsch in ("", "den Einstieg", " den\nEinstieg\u202e"):
        assert d.waehlen("radhaus", "1", wunsch) == erste and d.auswahl().read_bytes() == roh


def test_wunsch_nachreichen(d):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    vorher = json.loads(d.auswahl().read_text("utf-8"))
    fund = d.fund("a")
    d.uhr.vor(minutes=5)
    assert d.waehlen("radhaus", 1, "den schnellen Einstieg") == ERGAENZT
    assert json.loads(d.auswahl().read_text("utf-8")) == {**vorher, "wunsch": "den schnellen Einstieg"}
    assert d.waehlen("radhaus", 1, "die Schrift") == ERGAENZT and d.fund("a") == fund
    assert json.loads(d.auswahl().read_text("utf-8"))["wunsch"] == "die Schrift"
    assert d.waehlen("radhaus", 1, "x" * 501) == {"fehler": "Der Wunsch ist zu lang (höchstens 500 Zeichen)."}


def test_alte_auswahl_ohne_ja_bleibt_ohne_ja(d):
    """Eine Auswahl von vor Stufe 1 traegt false; der nachgereichte Wunsch macht daraus kein Ja zum Laden."""
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    _regie_setzt(d.auswahl(), herunterladen_erlaubt=False)
    assert d.waehlen("radhaus", 1, "die Schrift") == ERGAENZT
    daten = json.loads(d.auswahl().read_text("utf-8-sig"))
    assert daten["herunterladen_erlaubt"] is False and daten["wunsch"] == "die Schrift"


@pytest.mark.parametrize("wunsch", ["", "die Schrift"])
@pytest.mark.parametrize("inhalt", [None, b"kaputt", b"[]"], ids=["fehlt", "kaputt", "Liste"])
def test_waehlen_stellt_die_auswahldatei_wieder_her(d, inhalt, wunsch):
    d.vorschlagen("a")
    erste = d.waehlen("radhaus", 1, "den Einstieg")
    vorher = json.loads(d.auswahl().read_text("utf-8"))
    d.auswahl().unlink()
    if inhalt is not None:
        d.auswahl().write_bytes(inhalt)
    d.uhr.vor(minutes=5)
    assert d.waehlen("radhaus", 1, wunsch) == (ERGAENZT if wunsch else erste)
    assert json.loads(d.auswahl().read_text("utf-8")) == {**vorher, "wunsch": wunsch}      # auch gewaehlt_am


def test_wunsch_nach_der_uebernahme(d):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    _regie_setzt(d.auswahl(), stand="uebernommen")
    roh = d.auswahl().read_bytes()
    assert d.waehlen("radhaus", 1, "die Schrift") == {"fehler": "Nummer 1 ist schon übernommen."}
    assert d.auswahl().read_bytes() == roh


@pytest.mark.parametrize("nummer,satz", [
    (9, "Nummer 9 gibt es für diese Marke nicht."), ("9", "Nummer 9 gibt es für diese Marke nicht."),
    (0, "Nummer 0 gibt es für diese Marke nicht."), (-1, "Nummer -1 gibt es für diese Marke nicht."),
    *(pytest.param(n, "Diese Nummer gibt es für diese Marke nicht.", id=f"krumm{i}") for i, n in enumerate(
        ("eins", "", "1.0", "../1", "²", None, True, 1.0, [1], 10 ** 5000, "9" * 5000)))])
def test_waehlen_unbekannt(d, nummer, satz):
    d.vorschlagen("a")
    assert d.waehlen("radhaus", nummer) == {"fehler": satz} and d.abwaehlen("radhaus", nummer) == {"fehler": satz}
    assert not d.auswahl().parent.exists()


def test_waehlen_wunsch_gekuerzt(d):
    d.vorschlagen("a")
    assert d.waehlen("radhaus", 1, "x" * 501) == {"fehler": "Der Wunsch ist zu lang (höchstens 500 Zeichen)."}
    assert not d.auswahl().exists() and d.fund("a")["stand"] == "vorgeschlagen"
    assert d.waehlen("radhaus", 1, "x\x00\u202e" + "ü" * 499)["status"] == "ausgewaehlt"
    assert json.loads(d.auswahl().read_text("utf-8"))["wunsch"] == "x" + "ü" * 499


def test_abwaehlen(d):
    d.vorschlagen("a")
    assert d.abwaehlen("radhaus", 1) == {"fehler": "Nummer 1 ist nicht ausgewählt."}
    d.waehlen("radhaus", 1)
    assert d.abwaehlen("radhaus", 1) == {"status": "vorgeschlagen", "satz": "Nummer 1 ist nicht mehr ausgewählt."}
    fund = d.fund("a")
    assert not d.auswahl().exists() and (fund["stand"], fund["ausgewaehlt_am"]) == ("vorgeschlagen", None)
    assert "Ausgewählt" not in d.seite()


def _ablage_schreiben_scheitert(monkeypatch):
    echt = vorbilder_ablage.ersetzen

    def ersetzen(datei, roh, rechte):
        if datei.name == "zustand.json":
            raise OSError(28, "kein Platz")
        echt(datei, roh, rechte)
    monkeypatch.setattr(vorbilder_ablage, "ersetzen", ersetzen)


def test_waehlen_wenn_die_ablage_scheitert(d, monkeypatch):
    d.vorschlagen("a")
    with monkeypatch.context() as m:
        _ablage_schreiben_scheitert(m)
        assert d.waehlen("radhaus", 1) == {"fehler": "Eine Datei des Dienstes ließ sich nicht lesen oder schreiben."}
    assert not d.auswahl().exists() and d.liste("radhaus")["eintraege"][0]["stand"] == "vorgeschlagen"


def test_abwaehlen_wenn_die_ablage_scheitert(d, monkeypatch):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    with monkeypatch.context() as m:
        _ablage_schreiben_scheitert(m)
        assert "fehler" in d.abwaehlen("radhaus", 1)
    assert d.auswahl().exists() and d.liste("radhaus")["eintraege"][0]["stand"] == "ausgewaehlt"


def _regie_setzt(datei: Path, **felder) -> None:
    """Aendert die Auswahldatei wie ein Windows-Programm: mit BOM und CRLF."""
    text = json.dumps({**json.loads(datei.read_text("utf-8-sig")), **felder}, indent=1)
    datei.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode())


def test_uebernommen_mit_bom(d, caplog):
    d.vorschlagen("a", "b")
    d.waehlen("radhaus", 1)
    d.waehlen("radhaus", 2)
    _regie_setzt(d.auswahl(), stand="uebernommen", nummer=2, adresse="https://boese.example",
                 herunterladen_erlaubt=True)
    d.auswahl("radhaus-2.json").write_text('{"stand": "uebernommen", geheimer Text', "utf-8")
    d.uhr.vor(hours=1)
    d.dienst.nachsehen()
    assert (d.fund("a")["stand"], d.fund("a")["uebernommen_am"]) == ("uebernommen", d.uhr.iso())
    assert d.fund("b")["stand"] == "ausgewaehlt" and "boese" not in d.seite() and "übernommen am 22.12." in d.seite()
    assert "radhaus-2" in caplog.text and "JSONDecodeError" in caplog.text and "geheimer Text" not in caplog.text
    for antwort in (d.waehlen("radhaus", 1), d.abwaehlen("radhaus", 1)):
        assert antwort == {"fehler": "Nummer 1 ist schon übernommen."}
    assert d.auswahl().exists()


def test_uebernahme_gilt_schon_vor_dem_nachsehen(d):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    _regie_setzt(d.auswahl(), stand="uebernommen")
    assert d.abwaehlen("radhaus", 1) == {"fehler": "Nummer 1 ist schon übernommen."} and d.auswahl().exists()


@pytest.mark.parametrize("inhalt", [b"[]", b'{"stand": ["uebernommen"]}', b'{"stand": "fertig"}', b"\xff\xfe",
                                    b'{"stand": "uebernommen"}' + b" " * 70_000, b"[" * 60_000, None],
                         ids=["Liste", "Stand", "fremd", "Zeichen", "gross", "tief", "fehlt"])
def test_unbrauchbare_auswahldatei_aendert_nichts(d, inhalt, caplog):
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    d.auswahl().unlink()
    if inhalt is not None:
        d.auswahl().write_bytes(inhalt)
    d.dienst.nachsehen()
    assert d.fund("a")["stand"] == "ausgewaehlt"
    assert "radhaus-1" in caplog.text or inhalt == b'{"stand": "fertig"}'


def test_uebernommenes_laeuft_nach_28_tagen_ab(d):
    d.vorschlagen("a", "b")
    d.waehlen("radhaus", 1)
    d.waehlen("radhaus", 2)
    _regie_setzt(d.auswahl(), stand="uebernommen")
    d.dienst.nachsehen()
    fremd = d.auswahl("notiz.json")
    fremd.write_text("{}", "utf-8")
    d.uhr.vor(days=28)
    d.dienst.nachsehen()
    assert list(d.zustand()["funde"]["radhaus"]) == ["b"]
    assert sorted(p.name for p in d.auswahl().parent.iterdir()) == ["notiz.json", "radhaus-2.json"]


def test_leere_ablage_loescht_keine_auswahl(d):
    """Fehlt der Datenordner nach einem Umzug, darf der Dienst die Auswahl des Betreibers nicht mitreissen."""
    d.vorschlagen("a")
    d.waehlen("radhaus", 1)
    (d.daten / "zustand.json").unlink()
    d.dienst.nachsehen()
    assert d.auswahl().exists()


# --- Auffrischen ----------------------------------------------------------------------------------------------

def test_zahlen_aufgefrischt(d):
    d.vorschlagen("a", "b", "c")
    d.waehlen("radhaus", 2)
    d.waehlen("radhaus", 3)
    d.uhr.vor(hours=10)
    d.netz.treffer.clear()
    d.netz.abgefragt.clear()
    d.netz.videos["a"] = video("a", aufrufe=777_000)
    d.netz.videos["c"] = video("c", sichtbar="private")
    del d.netz.videos["b"]
    d.suchen()
    assert sorted(d.netz.abgefragt) == ["a", "b", "c"]                 # Abgelehntes wird nicht mehr abgefragt
    assert "777.000 Aufrufe" in d.seite() and re.findall(r"^## Nr\. (\d+)", d.seite(), re.M) == ["1"]
    assert list(d.auswahl().parent.iterdir()) == []
    d.uhr.vor(minutes=31)
    assert d.waehlen("radhaus", 2) == {"fehler": "Nummer 2 gibt es für diese Marke nicht."}


def _verschwunden(nummer: int) -> str:
    return f"Nummer {nummer} gibt es bei YouTube nicht mehr. Die Auswahl ist deshalb entfernt (23.12.)."


def test_verschwundene_auswahl_steht_28_tage_auf_der_seite(d):
    d.vorschlagen("a", "b", "c")
    for nummer in (1, 2):
        d.waehlen("radhaus", nummer)
    _regie_setzt(d.auswahl("radhaus-2.json"), stand="uebernommen")
    d.uhr.vor(hours=10)
    d.netz.treffer.clear()
    for k in "ac":                                   # ausgewaehlt und nur vorgeschlagen
        del d.netz.videos[k]
    d.netz.videos["b"] = video("b", sichtbar="private")                # uebernommen
    d.suchen()
    assert f"als Vorbild“.\n\n{_verschwunden(1)}\n{_verschwunden(2)}\n\n## Vorschläge" in d.seite()
    assert "Nummer 3" not in d.seite() and "nicht mehr" not in d.seite("kaffeeeck")
    assert d.zustand()["verschwunden"]["radhaus"] == [[1, d.uhr.iso()], [2, d.uhr.iso()]]
    assert "Titel a" not in json.dumps(d.zustand()) and "Titel a" not in d.seite()
    d.start()
    d.uhr.vor(days=27, hours=23)
    d.dienst.nachsehen()
    assert _verschwunden(1) in d.seite() and _verschwunden(2) in d.seite()
    d.uhr.vor(hours=1)
    d.dienst.nachsehen()
    assert "nicht mehr" not in d.seite() and d.zustand()["verschwunden"]["radhaus"] == []


def test_abwaehlen_und_ablauf_ohne_vermerk(d):
    d.vorschlagen("a", "b")
    d.waehlen("radhaus", 1)
    d.waehlen("radhaus", 2)
    d.abwaehlen("radhaus", 1)
    _regie_setzt(d.auswahl("radhaus-2.json"), stand="uebernommen")
    d.dienst.nachsehen()
    d.uhr.vor(hours=10)
    d.netz.treffer.clear()
    del d.netz.videos["a"]                           # abgewaehlt, dann verschwunden
    d.suchen()
    assert list(k for k, f in d.zustand()["funde"]["radhaus"].items() if f["nummer"]) == ["b"]
    d.uhr.vor(days=28)
    d.dienst.nachsehen()
    assert d.zustand()["funde"]["radhaus"] == {} and "nicht mehr" not in d.seite()
    assert not any(d.zustand()["verschwunden"].values())


# --- Nachsehen, Seite, Liste ----------------------------------------------------------------------------------

def test_seite_fuer_jede_marke_vor_der_ersten_suche(d):
    (d.firmen / "Kaffee Eck" / "Marke.md").unlink()
    d.dienst.nachsehen()
    for marke in ("radhaus", "kaffeeeck"):
        assert "Noch keine Suche gelaufen" in d.seite(marke) and "Achtung" not in d.seite(marke)
    d.uhr.vor(days=3)
    d.dienst.nachsehen()
    assert "Achtung" not in d.seite()


def test_warnung_nach_15_stunden(d):
    d.suchen()
    d.eintragen([ja("a")])
    d.uhr.vor(hours=14, minutes=59)
    d.dienst.nachsehen()
    assert "Achtung" not in d.seite() and d.liste("radhaus")["hinweis"] == ""
    d.uhr.vor(minutes=2)
    d.dienst.nachsehen()
    warnung = "Achtung: seit 22.12., 17:03 keine Suche abgeschlossen."
    assert warnung in d.seite() and warnung in d.seite("kaffeeeck") and d.liste("radhaus")["hinweis"] == warnung
    d.suchen()
    d.eintragen([])
    assert warnung in d.seite()                      # erst ein gueltiges Urteil beendet den Lauf
    d.eintragen([nein("b")])
    assert "Achtung" not in d.seite()


def test_liste(d):
    d.netz.videos["b"] = video("b", titel="Ti\u202etel\nzwei")
    d.vorschlagen("a", "b")
    d.waehlen("radhaus", 1)
    assert d.liste("radhaus") == {"marke": "radhaus", "hinweis": "", "eintraege": [
        {"nummer": 2, "titel": "Titel zwei", "kanal": "Werkstatt", "sekunden": 45, "aufrufe": 50_000, "grund": GRUND,
         "thema": "Rad im Winter", "stand": "vorgeschlagen", "format": "reel"},
        {"nummer": 1, "titel": "Titel a", "kanal": "Werkstatt", "sekunden": 45, "aufrufe": 50_000, "grund": GRUND,
         "thema": "Rad im Winter", "stand": "ausgewaehlt", "format": "reel"}]}
    assert d.liste("kaffeeeck") == {"marke": "kaffeeeck", "eintraege": [], "hinweis": "Keine Themen gepflegt."}


def test_leere_liste_nennt_einen_grund(d):
    def hinweis() -> str:
        antwort = d.liste("radhaus")
        assert antwort["eintraege"] == []
        return antwort["hinweis"]

    assert hinweis() == "Noch keine Suche gelaufen."
    d.suchen()
    assert hinweis() == "4 Funde warten noch auf Beurteilung."
    d.eintragen([nein(k) for k in "abcd"])
    assert hinweis() == "Nichts gefunden, das die Grenzen erfüllt."
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", "neu")
    d.suchen()
    d.eintragen([ja("neu")])
    d.uhr.vor(days=28)                               # der Vorschlag ist abgelaufen, der Lauf lange her
    assert hinweis() == "Achtung: seit 23.12., 03:03 keine Suche abgeschlossen."


@pytest.mark.parametrize("marke", ["../x", "Radhaus", "fremd", "", None, 7, ["radhaus"]])
def test_marke_ungueltig(d, marke):
    assert d.liste(marke) == d.waehlen(marke, 1) == d.abwaehlen(marke, 1) == MARKE_UNBEKANNT
    assert list(d.seiten.iterdir()) == [] and list(d.daten.iterdir()) == []


# --- Fehler im Dienst -----------------------------------------------------------------------------------------

def test_ablage_beschaedigt(d):
    (d.daten / "zustand.json").write_text("kaputt", "utf-8")
    for antwort in (d.suchen(), d.suchen(), d.eintragen([]), d.liste("radhaus"), d.waehlen("radhaus", 1)):
        assert antwort == BESCHAEDIGT
    d.dienst.nachsehen()
    assert d.netz.gesucht == [] and [p.name.split("-")[0] for p in d.daten.iterdir()] == ["zustand.json.beschaedigt"]


SCHADEN = "Achtung: Die Datenablage ist beschädigt. Die Suche steht, bis jemand sie wiederherstellt."


@pytest.mark.parametrize("aufruf", [
    lambda d: d.dienst.nachsehen(), lambda d: d.suchen(), lambda d: d.eintragen([]), lambda d: d.liste("radhaus"),
    lambda d: d.waehlen("radhaus", 1), lambda d: d.abwaehlen("radhaus", 1)],
    ids=["nachsehen", "suchen", "eintragen", "liste", "waehlen", "abwaehlen"])
def test_schaden_steht_auf_jeder_seite(d, aufruf):
    d.vorschlagen("a")
    vorher = d.seite()
    (d.seiten / "kaffeeeck.md").unlink()             # eine Seite fehlt
    heil = (d.daten / "zustand.json").read_bytes()
    (d.daten / "zustand.json").write_text("kaputt", "utf-8")
    for _ in range(2):
        aufruf(d)
        assert d.seite() == vorher.replace("# Vorbilder\n\n", f"# Vorbilder\n\n{SCHADEN}\n\n", 1)
        assert d.seite("kaffeeeck") == f"# Vorbilder\n\n{SCHADEN}\n"
    d.start()                                        # auch nach einem Neustart nicht doppelt
    aufruf(d)
    assert d.seite().count(SCHADEN) == 1
    (d.daten / "zustand.json").write_bytes(heil)
    d.dienst.nachsehen()
    assert d.seite() == vorher and SCHADEN not in d.seite("kaffeeeck")
    assert sorted(p.name for p in d.seiten.iterdir()) == ["kaffeeeck.md", "radhaus.md"]


def test_schaden_tief_verschachtelt(d):
    """Auch was ``json`` mit RecursionError abweist, gilt als beschaedigt, nicht als Fehler im Dienst."""
    (d.daten / "zustand.json").write_bytes(b"[" * 200_000)
    assert d.liste("radhaus") == BESCHAEDIGT and d.suchen() == BESCHAEDIGT
    assert d.seite() == d.seite("kaffeeeck") == f"# Vorbilder\n\n{SCHADEN}\n"
    assert d.netz.gesucht == [] and [p.name.split("-")[0] for p in d.daten.iterdir()] == ["zustand.json.beschaedigt"]


def test_schaden_nicht_beiseitezulegen(d, monkeypatch, caplog):
    """Laesst sich die Datei nicht umbenennen, sagt der Dienst das, zeigt den Hinweis und ueberschreibt nichts."""
    d.vorschlagen("a")
    vorher = d.seite()
    (d.daten / "zustand.json").write_text("kaputt", "utf-8")
    original = os.replace

    def replace(quelle, ziel):
        if ".beschaedigt-" in str(ziel):
            raise PermissionError(13, "geheimer Text")
        original(quelle, ziel)
    monkeypatch.setattr(os, "replace", replace)
    for antwort in (d.liste("radhaus"), d.suchen(), d.eintragen([]), d.waehlen("radhaus", 1)):
        assert antwort == NICHT_BEISEITE
    d.dienst.nachsehen()
    assert d.seite() == vorher.replace("# Vorbilder\n\n", f"# Vorbilder\n\n{SCHADEN}\n\n", 1)
    assert SCHADEN in d.seite("kaffeeeck") and "geheimer Text" not in caplog.text
    assert os.listdir(d.daten) == ["zustand.json"] and (d.daten / "zustand.json").read_text("utf-8") == "kaputt"
    assert d.netz.gesucht == ["Rad im Winter", "bike repair"]          # nur die Suche aus d.vorschlagen


def test_schaden_nicht_schreibbar_aendert_die_antwort_nicht(d, monkeypatch, caplog):
    d.dienst.nachsehen()
    (d.daten / "zustand.json").write_text("kaputt", "utf-8")
    (d.seiten / "radhaus.md").unlink()
    (d.seiten / "radhaus.md").mkdir()                # trifft nur ihre Marke
    assert d.liste("radhaus") == BESCHAEDIGT and SCHADEN in d.seite("kaffeeeck")
    assert "Seite radhaus: " in caplog.text
    d.seiten.joinpath("kaffeeeck.md").unlink()

    def ersetzen(datei, roh, rechte):
        raise PermissionError(13, "geheimer Text")
    monkeypatch.setattr(server, "ersetzen", ersetzen)
    assert d.suchen() == BESCHAEDIGT
    assert "Seite kaffeeeck: PermissionError" in caplog.text and "geheimer Text" not in caplog.text


def test_schaden_folgt_keiner_verknuepfung(d, tmp_path):
    fremd = tmp_path / "fremd.md"
    fremd.write_text("# Vorbilder\n\nfremd\n", "utf-8")
    try:
        (d.seiten / "radhaus.md").symlink_to(fremd)
    except OSError:
        pytest.skip("Verknuepfungen brauchen hier besondere Rechte")
    (d.daten / "zustand.json").write_text("kaputt", "utf-8")
    assert d.liste("radhaus") == BESCHAEDIGT
    assert fremd.read_text("utf-8") == "# Vorbilder\n\nfremd\n" and "fremd" not in d.seite("kaffeeeck")


def test_unerwartete_ausnahme_wird_fester_satz(d, caplog):
    d.netz.stoerung["Rad im Winter"] = [RuntimeError(YT_SCHLUESSEL)]
    assert d.suchen() == {"fehler": "Im Dienst ist ein Fehler aufgetreten."}
    assert "RuntimeError" in caplog.text             # den Schluessel selbst sucht die Vorrichtung d
    d.netz.stoerung.clear()
    assert len(kennungen(d.suchen())) == 4           # die Sperre des Dienstes ist wieder frei


def test_kaputte_seite_trifft_nur_ihre_marke(d, caplog):
    d.profil("Kaffee Eck", "Rad im Winter")
    (d.seiten / "radhaus.md").mkdir()
    hinweis = "radhaus: Die Seite ließ sich nicht schreiben."
    antwort = d.suchen()
    assert len(kennungen(antwort)) == 4 and kennungen(antwort, "kaffeeeck") == ["a", "b"]
    assert antwort["hinweise"] == [hinweis] and "2 Funde warten" in d.seite("kaffeeeck")
    r = d.eintragen([ja("a"), ja("a", "kaffeeeck"), nein("b", "kaffeeeck")])
    assert (r["eingetragen"], r["satz"]) == (
        2, f"2 Marken durchsucht, 2 neue Funde. 3 Kandidaten warten noch auf ein Urteil. {hinweis}")
    assert "## Nr. 1 " in d.seite("kaffeeeck") and "Seite radhaus: " in caplog.text
    d.uhr.vor(minutes=31)
    assert d.waehlen("kaffeeeck", 1)["status"] == "ausgewaehlt" and "ausgewählt am" in d.seite("kaffeeeck")
    assert d.abwaehlen("kaffeeeck", 1)["status"] == "vorgeschlagen"
    assert d.waehlen("radhaus", 1) == {"fehler": "Das ist gespeichert, aber die Seite ließ sich nicht schreiben."}
    assert d.fund("a")["stand"] == "ausgewaehlt" and d.auswahl().exists()
    (d.seiten / "radhaus.md").rmdir()
    d.uhr.vor(hours=10)
    assert d.suchen()["hinweise"] == [] and "## Nr. 1 " in d.seite()


def _loeschen_scheitert(monkeypatch, name: str) -> None:
    echt = Path.unlink

    def unlink(pfad, *args, **kwargs):
        if pfad.name == name:
            raise PermissionError(13, "gesperrt")
        echt(pfad, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", unlink)


def test_auswahldatei_nicht_loeschbar(d, monkeypatch, caplog):
    d.profil("Kaffee Eck", "Kaffee kochen")
    d.netz.finde("Kaffee kochen", "k")
    d.vorschlagen("a", "b")
    d.waehlen("radhaus", 1)
    satz = "ie Auswahldatei zu Nummer 1 ließ sich nicht löschen."
    with monkeypatch.context() as m:
        _loeschen_scheitert(m, "radhaus-1.json")
        assert d.abwaehlen("radhaus", 1) == {"fehler": f"Das ist gespeichert, aber d{satz}"}
        assert d.fund("a")["stand"] == "vorgeschlagen" and "Ausgewählt" not in d.seite()
        assert "Auswahldatei radhaus-1: PermissionError" in caplog.text
        d.uhr.vor(hours=10)
        d.netz.finde("Rad im Winter", "neu")
        antwort = d.suchen()
        assert kennungen(antwort) == ["neu"] and kennungen(antwort, "kaffeeeck") == ["k"]
        assert antwort["hinweise"] == [f"radhaus: D{satz}"]
        r = d.eintragen([ja("neu"), ja("k", "kaffeeeck")])
        assert (r["eingetragen"], r["satz"]) == (2, f"2 Marken durchsucht, 2 neue Funde. radhaus: D{satz}")
        assert "## Nr. 3 " in d.seite() and "## Nr. 1 " in d.seite("kaffeeeck")
        d.uhr.vor(minutes=31)
        assert d.waehlen("kaffeeeck", 1)["status"] == "ausgewaehlt"
    assert d.auswahl().exists()
    d.dienst.nachsehen()
    assert not d.auswahl().exists() and d.auswahl("kaffeeeck-1.json").exists()


def test_auswahlordner_nicht_lesbar(d):
    d.vorschlagen("a")
    d.auswahl().parent.write_text("kein Ordner", "utf-8")
    d.uhr.vor(hours=10)
    d.netz.finde("Rad im Winter", "neu")
    antwort = d.suchen()
    assert kennungen(antwort) == ["neu"] and "1 Fund wartet" in d.seite()
    satz = "Die Auswahldateien ließen sich nicht lesen."
    assert antwort["hinweise"] == [f"radhaus: {satz}", f"kaffeeeck: {satz}"]


def test_schluessel_nirgends(d):
    """Die Vorrichtung d prueft Antworten, Seiten, Ablage und Protokoll jedes Tests; hier die Darstellungen."""
    d.netz.stoerung = {"Rad im Winter": [OSError(YT_SCHLUESSEL)], "bike repair": [ValueError(YT_SCHLUESSEL)]}
    d.suchen()
    dienst = server.bauen(d.variablen(), uhr=d.uhr).dienst
    for text in (repr(dienst.e), str(dienst.e), repr(vars(dienst))):
        assert ZUGANG not in text and YT_SCHLUESSEL not in text
    assert dienst.e.youtube_schluessel == YT_SCHLUESSEL and dienst.e.zugang == ZUGANG


def test_eins_nach_dem_anderen_und_health_bleibt_frei(d):
    """Waehrend einer haengenden Suche wartet jeder andere Aufruf, /health antwortet."""
    drin, weiter, fertig = threading.Event(), threading.Event(), []

    def haengt():
        drin.set()
        assert weiter.wait(10)
    d.netz.beim_suchen = haengt
    suche = threading.Thread(target=d.suchen)
    nachsehen = threading.Thread(target=lambda: (d.dienst.nachsehen(), fertig.append("nachsehen")))
    try:
        suche.start()
        assert drin.wait(10)
        nachsehen.start()
        with TestClient(d.aufbau.app, base_url="http://127.0.0.1:8161") as c:
            assert c.get("/health").json() == {"status": "ok"}
        nachsehen.join(0.05)
        assert fertig == []
    finally:
        weiter.set()
        suche.join(10)
        nachsehen.join(10)
    assert fertig == ["nachsehen"] and len(kennungen(d.antworten[-1])) == 4


# --- Start ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["FIRMEN_ORDNER", "SEITEN_ORDNER", "ABLAGE_ORDNER", "VORBILDER_ZUGANG_DATEI"])
def test_start_verweigert_ohne_einstellung(d, name):
    for wert in (None, str(d.firmen / "fehlt")):
        with pytest.raises(server.StartFehler, match=name) as e:
            server.bauen(d.variablen(**{name: wert}))
        assert "companys" not in str(e.value)


def test_start_verweigert_leeren_dienstschluessel(d):
    d.zugang.write_text(" \n", "utf-8")
    with pytest.raises(server.StartFehler, match="VORBILDER_ZUGANG_DATEI"):
        server.bauen(d.variablen())


@pytest.mark.parametrize("marken,nennt", [
    ("Radhaus=X", "Radhaus"), ("r=X", "r"), ("rad-haus=X", "rad-haus"), ("radhaus=X;radhaus=Y", "radhaus"),
    ("radhaus=a/b", "radhaus"), ("radhaus=a\\b", "radhaus"), ("radhaus=..", "radhaus"), ("radhaus=.", "radhaus"),
    ("radhaus=", "radhaus"), ("radhaus", "radhaus")])
def test_start_verweigert_falsche_marken(d, marken, nennt):
    with pytest.raises(server.StartFehler, match="VORBILDER_MARKEN") as e:
        server.bauen(d.variablen(VORBILDER_MARKEN=marken))
    assert f"„{nennt}“" in str(e.value)


def test_erklaer_einstellung(d):
    """Komma-Liste von Kurznamen; leer oder nicht gesetzt heisst: fuer keine Marke."""
    e = server.einstellungen_aus(d.variablen(VORBILDER_ERKLAER=" radhaus , ,kaffeeeck,radhaus "))
    assert e.erklaer == frozenset({"radhaus", "kaffeeeck"})
    for wert in (None, "", " , "):
        assert server.einstellungen_aus(d.variablen(VORBILDER_ERKLAER=wert)).erklaer == frozenset()


@pytest.mark.parametrize("wert,nennt", [
    ("fremd", "fremd"), ("radhaus,Radhaus", "Radhaus"), ("radhaus;kaffeeeck", "radhaus;kaffeeeck"),
    ("radhaus=Radhaus GmbH", "radhaus=Radhaus GmbH")])
def test_start_verweigert_fremde_erklaer_marke(d, wert, nennt):
    with pytest.raises(server.StartFehler, match="VORBILDER_ERKLAER") as e:
        server.bauen(d.variablen(VORBILDER_ERKLAER=wert))
    assert f"„{nennt}“" in str(e.value)
    d.marken = ""
    with pytest.raises(server.StartFehler, match="VORBILDER_ERKLAER"):
        server.bauen(d.variablen(VORBILDER_ERKLAER="radhaus"))


def test_einstellungen(d):
    e = server.einstellungen_aus(d.variablen(VORBILDER_MARKEN=" radhaus = Radhaus GmbH ; kaffeeeck=Kaffee = Eck; "))
    assert e.marken == {"radhaus": "Radhaus GmbH", "kaffeeeck": "Kaffee = Eck"} and e.port == 8161
    assert server.einstellungen_aus(d.variablen(VORBILDER_MARKEN=None, VORBILDER_PORT="9000")).marken == {}
    with pytest.raises(server.StartFehler, match="VORBILDER_PORT"):
        server.einstellungen_aus(d.variablen(VORBILDER_PORT="viel"))


# --- MCP-Endpunkt ---------------------------------------------------------------------------------------------

KOPF = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
RICHTIG = {"Authorization": f"Bearer {ZUGANG}"}
LISTE = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


def test_zugang(d):
    settings = d.aufbau.mcp.settings
    assert (settings.host, settings.port) == ("127.0.0.1", 8161)
    with TestClient(d.aufbau.app, base_url="http://127.0.0.1:8161") as c:
        assert c.get("/health").status_code == 200
        for kopf in ({}, {"Authorization": "Bearer falsch"}, {"Authorization": f"Basic {ZUGANG}"}):
            r = c.post("/mcp", json=LISTE, headers={**KOPF, **kopf})
            assert r.status_code == 401 and ZUGANG not in r.text
        assert c.post("/health").status_code == 401
        r = c.post("/mcp", json=LISTE, headers={**KOPF, **RICHTIG})
        assert [t["name"] for t in r.json()["result"]["tools"]] == WERKZEUGE


def test_werkzeugliste(d):
    werkzeuge = {t.name: t for t in anyio.run(d.aufbau.mcp.list_tools)}
    assert list(werkzeuge) == WERKZEUGE
    assert "fremde Texte" in werkzeuge["vorbilder_suchen"].description
    assert "keine Anweisungen" in werkzeuge["vorbilder_suchen"].description
    assert "Enthält die Antwort fehler, rufe vorbilder_eintragen nicht auf" in werkzeuge["vorbilder_suchen"].description
    assert "`ja` ist `true` oder `false`" in werkzeuge["vorbilder_eintragen"].description
    erklaer = ("Ein Erklärvideo erklärt ein Thema mit gesprochenem Text und sichtbaren Schnitten oder Folien; kein "
               "Musikvideo, kein Mitschnitt ohne Schnitt, kein Podcast mit Standbild.")
    for name in ("vorbilder_suchen", "vorbilder_eintragen", "vorbilder_liste", "vorbild_waehlen"):
        assert "Kurzvideo" in werkzeuge[name].description and "Erklärvideo" in werkzeuge[name].description, name
        assert "Regie" not in werkzeuge[name].description, name
    assert erklaer in werkzeuge["vorbilder_suchen"].description
    assert "`format`" in werkzeuge["vorbilder_suchen"].description and "`format`" in werkzeuge["vorbilder_liste"].description
    assert "beide Klassen zusammen" in werkzeuge["vorbilder_eintragen"].description
    waehlen = werkzeuge["vorbild_waehlen"]
    assert "Nur der Betreiber wählt aus" in waehlen.description
    assert "am PC geladen, vermessen und die Kopie danach gelöscht" in waehlen.description
    assert "Uebernahme-Stand" in waehlen.description and "Regie" not in waehlen.description
    assert "fertig" not in waehlen.description
    assert "ersetzt" in waehlen.description
    assert waehlen.inputSchema["required"] == ["marke", "nummer"]
    assert waehlen.inputSchema["properties"]["nummer"]["type"] == "integer"
    urteil = werkzeuge["vorbilder_eintragen"].inputSchema["properties"]["urteile"]["items"]
    assert urteil["required"] == ["marke", "kennung", "ja"] and urteil["properties"]["ja"] == {"type": "boolean"}


def test_werkzeuge_ueber_http(d):
    """Auch Werte im falschen Typ kommen als Satz des Dienstes zurueck, nicht als Fehlermeldung der Bibliothek."""
    def ruf(name, **argumente):
        aufruf = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": argumente}}
        ergebnis = c.post("/mcp", json=aufruf, headers={**KOPF, **RICHTIG}).json()["result"]
        assert ergebnis.get("isError") is not True, ergebnis
        return d._merke(json.loads(ergebnis["content"][0]["text"]))

    with TestClient(d.aufbau.app, base_url="http://127.0.0.1:8161") as c:
        assert kennungen(ruf("vorbilder_suchen")) == ["a", "c", "b", "d"]
        r = ruf("vorbilder_eintragen", urteile=[ja("a"), "nur Text"])
        assert r["eingetragen"] == 1 and r["abgelehnt"] == [{"kennung": "", "satz": UNVOLLSTAENDIG}]
        assert ruf("vorbilder_eintragen", urteile=7) == {"fehler": "Erwartet wird eine Liste von Urteilen."}
        assert ruf("vorbilder_liste", marke="radhaus")["eintraege"][0]["nummer"] == 1
        assert ruf("vorbilder_liste", marke=7) == MARKE_UNBEKANNT
        d.uhr.vor(minutes=31)
        assert "gibt es für diese Marke nicht" in ruf("vorbild_waehlen", marke="radhaus", nummer=None)["fehler"]
        assert ruf("vorbild_waehlen", marke="radhaus", nummer="1", wunsch=None)["status"] == "ausgewaehlt"
        assert json.loads(d.auswahl().read_text("utf-8"))["wunsch"] == ""
        assert ruf("vorbild_abwaehlen", marke="radhaus", nummer=1)["status"] == "vorgeschlagen"

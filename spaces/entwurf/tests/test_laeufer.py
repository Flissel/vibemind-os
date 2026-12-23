"""Laeufer gegen den Platzhalter: Staende, genau eine Buchung je Lauf, Auslaufen alter Laeufe, Aufraeumen."""
from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path

import pytest

from spaces.entwurf import laeufer as modul
from spaces.entwurf.ablage import Ablage, Auftrag
from spaces.entwurf.laeufer import Laeufer
from spaces.entwurf.tests.platzhalter import Platzhalter
from spaces.entwurf.werkzeug import Werkzeug, WerkzeugFehler

STUMM = "Das Entwurfswerkzeug antwortet nicht"
ABGELEHNT = "Das Entwurfswerkzeug hat den Auftrag abgelehnt"
NICHT_GEBAUT = "Das Entwurfswerkzeug konnte den Prototyp nicht bauen"
FREMD_ABGEBROCHEN = "Der Lauf wurde im Entwurfswerkzeug abgebrochen"
ZU_LANGE = "Der Lauf hat zu lange gedauert"
KEINE_STARTSEITE = "Es ist keine Startseite entstanden (index.html fehlt)"
NEUSTART = "Der Entwurfsdienst wurde während des Laufs neu gestartet"
UNERWARTET = "Unerwarteter Fehler im Entwurfsdienst"

GEHEIM = "Losbude mit Riesenrad"


class Uhr:
    def __init__(self) -> None:
        self.jetzt = 1000.0
        self.takt = 0.0

    def __call__(self) -> float:
        self.jetzt += self.takt
        return self.jetzt


class Umgebung:
    def __init__(self, daten: Path, platzhalter: Platzhalter) -> None:
        self.daten = daten
        self.platzhalter = platzhalter
        self.uhr = Uhr()
        self.ablage = Ablage(daten, self.uhr)
        self.werkzeug = Werkzeug(platzhalter.url, platzhalter.token, frist_s=5)
        self.stopp = threading.Event()
        self.antwort = (True, "")
        self.pruefungen = 0
        self.gebucht: list[tuple[str, float]] = []
        self.marken: list[str] = []
        self.aussehen: dict[str, bytes] = {}

    def _pruefen(self) -> tuple[bool, str]:
        self.pruefungen += 1
        return self.antwort

    def _aussehen_holen(self, marke: str) -> dict[str, bytes]:
        self.marken.append(marke)
        return self.aussehen

    def laeufer(self, **optionen) -> Laeufer:
        angaben = dict(aussehen_holen=self._aussehen_holen, pruefen=self._pruefen,
                       buchen=lambda ergebnis, dauer: self.gebucht.append((ergebnis, dauer)),
                       pause_s=0.01, uhr=self.uhr, stopp=self.stopp)
        return Laeufer(self.ablage, self.werkzeug, **(angaben | optionen))

    def bestellen(self, nr: int = 1, marke: str = "") -> str:
        return self.ablage.anlegen("Stadtfest", GEHEIM, marke, "ideen", str(nr))[0].kennung

    def hole(self, kennung: str) -> Auftrag:
        return self.ablage.hole(kennung)

    def ordner(self, kennung: str) -> list[str]:
        return sorted(pfad.name for pfad in (self.daten / kennung).glob("*"))

    def abbruch_gerufen(self) -> bool:
        return any(weg.endswith("/cancel") for _, weg in self.platzhalter.anfragen)

    def ergebnisse(self) -> list[str]:
        assert all(dauer >= 0 for _, dauer in self.gebucht)
        return [ergebnis for ergebnis, _ in self.gebucht]


@pytest.fixture
def u(tmp_path):
    with Platzhalter() as platzhalter:
        umgebung = Umgebung(tmp_path / "daten", platzhalter)
        # Findet der Laeufer kein Ende, soll der Test scheitern und nicht haengen.
        notbremse = threading.Timer(20, umgebung.stopp.set)
        notbremse.start()
        yield umgebung
        notbremse.cancel()


def gescheitert(u: Umgebung, kennung: str, satz: str, *, gezaehlt: bool = True) -> None:
    """Fehlerstand mit diesem Satz, keine Reste im Ordner, je Zaehlung genau eine Buchung."""
    auftrag = u.hole(kennung)
    assert (auftrag.stand, auftrag.fehler, auftrag.fassung) == ("fehler", satz, 0)
    assert u.ergebnisse() == (["fehler"] if gezaehlt else [])
    assert u.pruefungen == (1 if gezaehlt else 0)
    assert u.ordner(kennung) == []


# --- Erfolg ---

def test_nichts_zu_tun(u):
    assert u.laeufer().ein_schritt() is False
    assert u.pruefungen == 0 and u.platzhalter.anfragen == []


def test_erfolg(u):
    kennung = u.bestellen()
    u.uhr.takt = 0.5
    assert u.laeufer().ein_schritt() is True
    auftrag = u.hole(kennung)
    assert (auftrag.stand, auftrag.fassung, auftrag.fehler) == ("fertig", 1, "")
    assert (auftrag.projekt_id, auftrag.lauf_id) == (f"entwurf-{kennung}", "lauf-1")
    assert auftrag.gezaehlt and not auftrag.lauf_offen
    assert u.ordner(kennung) == ["fassung-1"]
    assert (u.daten / kennung / "fassung-1" / "index.html").read_bytes() == u.platzhalter.ergebnis["index.html"]
    assert u.ergebnisse() == ["ok"] and u.gebucht[0][1] > 0
    assert u.pruefungen == 1 and not u.abbruch_gerufen()


def test_vermerke_im_erfolg(u):
    kennung = u.bestellen()
    u.platzhalter.ergebnis["app.ts"] = b"x"
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "fertig"
    assert u.hole(kennung).vermerke == ("Endung nicht erlaubt: 1 Datei (app.ts)",)


def test_aussehen_wird_hochgeladen(u):
    kennung = u.bestellen(marke="stadtfest")
    u.aussehen = {"tokens.css": b":root{}\n", "DESIGN.md": b"# Aussehen\n"}
    u.laeufer(vorgabe_marke="vorgabe").ein_schritt()
    assert u.marken == ["stadtfest"]
    assert u.hole(kennung).stand == "fertig" and u.hole(kennung).ohne_marke is False
    assert ("POST", f"/api/projects/entwurf-{kennung}/upload") in u.platzhalter.anfragen
    assert u.platzhalter.projekte[f"entwurf-{kennung}"]["dateien"]["tokens.css"] == b":root{}\n"
    assert "tokens.css" in u.platzhalter.laeufe["lauf-1"]["text"]


def test_ohne_aussehen_wird_trotzdem_gebaut(u):
    kennung = u.bestellen()
    u.laeufer(vorgabe_marke="vorgabe").ein_schritt()
    assert u.marken == ["vorgabe"]
    assert u.hole(kennung).stand == "fertig" and u.hole(kennung).ohne_marke is True
    assert not any(weg.endswith("/upload") for _, weg in u.platzhalter.anfragen)


# --- Fehler ---

def test_zaehler_lehnt_ab(u):
    kennung = u.bestellen()
    u.antwort = (False, "tagesgrenze")
    assert u.laeufer().ein_schritt() is True
    auftrag = u.hole(kennung)
    assert (auftrag.stand, auftrag.fehler, auftrag.gezaehlt) == ("fehler", "Tagesgrenze erreicht", False)
    neustarts(u)
    assert u.pruefungen == 1 and u.gebucht == []
    assert u.platzhalter.laeufe == {} and not u.abbruch_gerufen()


def test_gezaehlt_wird_unmittelbar_vor_dem_lauf(u):
    kennung = u.bestellen()
    u.aussehen = {"tokens.css": b":root{}\n"}
    vorher, beim_start = [], []

    def pruefen():
        vorher.extend(u.platzhalter.anfragen)
        return True, "ok"

    bei(u, "POST", "/api/runs", lambda: beim_start.append(u.hole(kennung).gezaehlt))
    u.laeufer(pruefen=pruefen).ein_schritt()
    assert vorher == [("POST", "/api/projects"), ("POST", f"/api/projects/entwurf-{kennung}/upload")]
    assert u.platzhalter.anfragen[2] == ("POST", "/api/runs")
    assert beim_start == [True] and u.ergebnisse() == ["ok"]


@pytest.mark.parametrize("ende, satz", [("failed", NICHT_GEBAUT), ("canceled", FREMD_ABGEBROCHEN)])
def test_lauf_endet_ohne_erfolg(u, ende, satz):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["running", ende]
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, satz)
    assert u.hole(kennung).lauf_offen is False and not u.abbruch_gerufen()


def test_werkzeug_kennt_den_lauf_nicht_mehr(u):
    kennung = u.bestellen()
    u.werkzeug.lauf_stand = lambda lauf: "unbekannt"
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, FREMD_ABGEBROCHEN)
    assert u.hole(kennung).lauf_offen is False


def test_keine_startseite(u):
    kennung = u.bestellen()
    u.platzhalter.ergebnis = {"app.ts": b"x"}
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, KEINE_STARTSEITE)
    assert u.hole(kennung).vermerke == ("Endung nicht erlaubt: 1 Datei (app.ts)",)


def test_toter_server(u):
    kennung = u.bestellen()
    with Platzhalter() as tot:
        u.werkzeug = Werkzeug(tot.url, tot.token, frist_s=5)
    u.bestellen(2)
    laeufer = u.laeufer()
    laeufer.ein_schritt()
    laeufer.ein_schritt()
    gescheitert(u, kennung, STUMM, gezaehlt=False)
    assert u.hole(kennung).lauf_offen is False and u.hole(kennung).gezaehlt is False
    neustarts(u)
    assert u.gebucht == []


def test_falscher_token(u, caplog):
    kennung = u.bestellen()
    u.werkzeug = Werkzeug(u.platzhalter.url, "falscher-token-123")
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, ABGELEHNT, gezaehlt=False)
    assert "falscher-token-123" not in caplog.text and GEHEIM not in caplog.text


@pytest.mark.parametrize("art, satz", [("nicht_erreichbar", STUMM), ("antwort", STUMM), ("abgelehnt", ABGELEHNT)])
@pytest.mark.parametrize("stelle, gezaehlt", [
    ("projekt_anlegen", False), ("hochladen", False), ("lauf_starten", True), ("dateien", True)])
def test_werkzeugfehler_an_jeder_stelle(u, stelle, gezaehlt, art, satz):
    kennung = u.bestellen()
    u.aussehen = {"tokens.css": b":root{}\n"}

    def wirft(*_):
        raise WerkzeugFehler(art, "kaputt")

    setattr(u.werkzeug, stelle, wirft)
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, satz, gezaehlt=gezaehlt)
    assert u.hole(kennung).lauf_offen is False


@pytest.mark.parametrize("art, satz", [("nicht_erreichbar", STUMM), ("antwort", STUMM), ("abgelehnt", ABGELEHNT)])
def test_verstummt_beim_abfragen(u, art, satz):
    kennung = u.bestellen()
    abfragen = []

    def wirft(lauf):
        abfragen.append(lauf)
        u.uhr.jetzt += 25
        raise WerkzeugFehler(art, "kaputt")

    u.werkzeug.lauf_stand = wirft
    u.laeufer(stumm_grenze_s=60).ein_schritt()
    gescheitert(u, kennung, satz)
    assert len(abfragen) == 3
    assert u.abbruch_gerufen() and u.hole(kennung).lauf_offen is True


def test_kurzer_aussetzer_schadet_nicht(u):
    kennung = u.bestellen()
    echt, aussetzer = u.werkzeug.lauf_stand, ["nicht_erreichbar", "antwort", "abgelehnt"]

    def stand(lauf):
        # 40 s je Abfrage: Die Grenze gilt ab der letzten Antwort, nicht ab dem Beginn des Laufs.
        u.uhr.jetzt += 40
        if u.platzhalter._abfragen[lauf] == 1 and aussetzer:
            raise WerkzeugFehler(aussetzer.pop(), "kurz weg")
        return echt(lauf)

    u.werkzeug.lauf_stand = stand
    u.laeufer(stumm_grenze_s=130).ein_schritt()
    assert aussetzer == []
    assert u.hole(kennung).stand == "fertig" and u.ergebnisse() == ["ok"]


def test_aussetzer_beim_einsammeln_kostet_keinen_fertigen_lauf(u):
    kennung = u.bestellen()
    offen = {"dateien", "datei_holen"}

    def stolpernd(name, echt):
        def rufen(*angaben):
            if name in offen:
                offen.remove(name)
                raise WerkzeugFehler("nicht_erreichbar", "kurz weg")
            return echt(*angaben)
        return rufen

    for name in tuple(offen):
        setattr(u.werkzeug, name, stolpernd(name, getattr(u.werkzeug, name)))
    u.laeufer().ein_schritt()
    assert offen == set()
    assert u.hole(kennung).stand == "fertig" and u.ergebnisse() == ["ok"]


def test_anhalten_zwischen_zwei_versuchen(u):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["succeeded"]
    versuche = []

    def wirft(projekt):
        versuche.append(projekt)
        u.stopp.set()
        raise WerkzeugFehler("nicht_erreichbar", "weg")

    u.werkzeug.dateien = wirft
    u.laeufer(pause_s=60).ein_schritt()
    assert len(versuche) == 1
    assert u.hole(kennung).stand == "baut" and u.gebucht == [] and u.ordner(kennung) == []


def test_lauf_dauert_zu_lange(u):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["running"]
    u.platzhalter.haken = lambda methode, weg: setattr(u.uhr, "jetzt", u.uhr.jetzt + 700)
    u.laeufer(lauf_grenze_s=1800).ein_schritt()
    gescheitert(u, kennung, ZU_LANGE)
    assert u.abbruch_gerufen() and u.hole(kennung).lauf_offen is True


def test_unerwartete_ausnahme(u, caplog):
    kennung = u.bestellen()

    def wirft(marke):
        raise RuntimeError(f"{GEHEIM} {u.platzhalter.token}")

    u.laeufer(aussehen_holen=wirft).ein_schritt()
    gescheitert(u, kennung, UNERWARTET, gezaehlt=False)
    assert "RuntimeError" in caplog.text
    assert GEHEIM not in caplog.text and u.platzhalter.token not in caplog.text


def test_ausnahme_waehrend_des_laufs_bittet_um_abbruch(u):
    kennung = u.bestellen()

    def wirft(lauf):
        raise RuntimeError

    u.werkzeug.lauf_stand = wirft
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, UNERWARTET)
    assert u.abbruch_gerufen() and u.hole(kennung).lauf_offen is True


def test_lauf_laesst_sich_nicht_merken(u, monkeypatch):
    kennung = u.bestellen()
    merken = u.ablage.merken

    def wirft(kennung, **felder):
        if "lauf_id" in felder:
            raise sqlite3.OperationalError("database is locked")
        merken(kennung, **felder)

    monkeypatch.setattr(u.ablage, "merken", wirft)
    u.laeufer().ein_schritt()
    gescheitert(u, kennung, UNERWARTET)
    assert u.platzhalter.laeufe["lauf-1"]["status"] == "canceled"


def offene_datei(monkeypatch, fehlversuche: int) -> list[Path]:
    """Umbenennen scheitert so oft wie angegeben, wie bei einer Datei, die ein Virenscanner offen haelt."""
    versuche, rename = [], Path.rename

    def umbenennen(pfad, ziel):
        versuche.append(pfad)
        if len(versuche) <= fehlversuche:
            raise PermissionError("Datei ist offen")
        return rename(pfad, ziel)

    monkeypatch.setattr(Path, "rename", umbenennen)
    return versuche


def test_umbenennen_wird_wiederholt(u, monkeypatch):
    kennung = u.bestellen()
    monkeypatch.setattr(modul, "_UMBENENNEN_PAUSEN_S", (0.01, 0.01, 0.01))
    versuche = offene_datei(monkeypatch, 2)
    u.laeufer().ein_schritt()
    assert len(versuche) == 3
    assert u.hole(kennung).stand == "fertig" and u.ordner(kennung) == ["fassung-1"] and u.ergebnisse() == ["ok"]


def test_umbenennen_scheitert_immer(u, monkeypatch):
    assert 1.5 <= sum(modul._UMBENENNEN_PAUSEN_S) <= 2.5
    kennung = u.bestellen()
    monkeypatch.setattr(modul, "_UMBENENNEN_PAUSEN_S", (0.01, 0.01, 0.01))
    versuche = offene_datei(monkeypatch, 99)
    u.laeufer().ein_schritt()
    assert len(versuche) == 4
    gescheitert(u, kennung, UNERWARTET)


def test_anhalten_beim_umbenennen(u, monkeypatch):
    kennung = u.bestellen()
    monkeypatch.setattr(modul, "_UMBENENNEN_PAUSEN_S", (60,))
    versuche = offene_datei(monkeypatch, 99)
    warten = u.stopp.wait

    def anhalten_in_der_pause(pause):
        if pause == 60:
            threading.Timer(0.05, u.stopp.set).start()
        return warten(pause)

    monkeypatch.setattr(u.stopp, "wait", anhalten_in_der_pause)
    u.laeufer().ein_schritt()
    assert len(versuche) == 1
    assert u.hole(kennung).stand == "baut" and u.gebucht == [] and u.ordner(kennung) == []


def test_ordner_laesst_sich_nicht_entfernen(u, monkeypatch, caplog):
    kennung = u.bestellen()
    u.platzhalter.ergebnis = {}
    with monkeypatch.context() as m:
        m.setattr("shutil.rmtree", lambda *_, **__: None)  # wie ignore_errors bei einer offenen Datei
        u.laeufer().ein_schritt()
    assert (u.hole(kennung).stand, u.hole(kennung).fehler) == ("fehler", KEINE_STARTSEITE)
    assert "fassung-1.teil" in caplog.text
    u.laeufer().beim_start()
    assert u.ordner(kennung) == [] and u.ergebnisse() == ["fehler"]


def test_beenden_scheitert_einmal(u, monkeypatch):
    """Die Ablage klemmt genau beim Abschluss: Der naechste Schritt holt ihn nach, gebucht wird einmal."""
    kennung = u.bestellen()
    laeufer = u.laeufer()

    def wirft(*_, **__):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(u.ablage, "beenden", wirft)
        with pytest.raises(sqlite3.OperationalError):
            laeufer.ein_schritt()
    assert u.gebucht == []
    laeufer.ein_schritt()
    gescheitert(u, kennung, UNERWARTET)


# --- Abbruch ---

def bei(u: Umgebung, methode: str, endung: str, tat) -> None:
    """Ruft `tat` einmal, sobald eine passende Anfrage beim Platzhalter ankommt."""
    offen = [tat]

    def haken(art, weg):
        if art == methode and weg.endswith(endung) and offen:
            offen.pop()()

    u.platzhalter.haken = haken


def test_abbruch_waehrend_des_laufs(u):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["running"]
    bei(u, "GET", "/runs/lauf-1", lambda: u.ablage.abbrechen(kennung))
    assert u.laeufer().ein_schritt() is True
    auftrag = u.hole(kennung)
    assert (auftrag.stand, auftrag.fehler, auftrag.lauf_offen) == ("abgebrochen", "", True)
    assert u.abbruch_gerufen() and u.ergebnisse() == ["fehler"]


def test_abbruch_vor_dem_start_des_laufs(u):
    kennung = u.bestellen()
    bei(u, "POST", "/api/projects", lambda: u.ablage.abbrechen(kennung))
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "abgebrochen" and u.hole(kennung).lauf_offen is False
    neustarts(u)
    assert u.platzhalter.laeufe == {} and u.pruefungen == 0 and u.gebucht == []


@pytest.mark.parametrize("erlaubt, gebucht", [(True, ["fehler"]), (False, [])])
def test_abbruch_waehrend_der_zaehlung(u, erlaubt, gebucht):
    kennung = u.bestellen()

    def pruefen():
        u.pruefungen += 1
        u.ablage.abbrechen(kennung)
        return erlaubt, "tagesgrenze"

    u.laeufer(pruefen=pruefen).ein_schritt()
    assert (u.hole(kennung).stand, u.hole(kennung).fehler) == ("abgebrochen", "")
    neustarts(u)
    assert u.platzhalter.laeufe == {} and u.pruefungen == 1 and u.ergebnisse() == gebucht


def test_abbruch_beim_einsammeln(u):
    kennung = u.bestellen()
    bei(u, "GET", "/files/index.html", lambda: u.ablage.abbrechen(kennung))
    u.laeufer().ein_schritt()
    assert (u.hole(kennung).stand, u.hole(kennung).fassung) == ("abgebrochen", 0)
    assert u.ordner(kennung) == [] and u.ergebnisse() == ["fehler"]


def test_abbruch_gewinnt_gegen_fertig(u, monkeypatch):
    kennung = u.bestellen()
    beenden = u.ablage.beenden

    def zu_spaet(*args, **felder):
        u.ablage.abbrechen(kennung)
        return beenden(*args, **felder)

    monkeypatch.setattr(u.ablage, "beenden", zu_spaet)
    u.laeufer().ein_schritt()
    assert (u.hole(kennung).stand, u.hole(kennung).fassung) == ("abgebrochen", 0)
    assert u.ordner(kennung) == [] and u.ergebnisse() == ["fehler"]


def test_abbruch_vor_dem_beginn(u, monkeypatch):
    kennung = u.bestellen()
    naechster = u.ablage.naechster

    def dann_abbrechen():
        auftrag = naechster()
        u.ablage.abbrechen(kennung)
        return auftrag

    monkeypatch.setattr(u.ablage, "naechster", dann_abbrechen)
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "abgebrochen"
    assert u.pruefungen == 0 and u.gebucht == []


# --- Auslaufen ---

def abgebrochener_lauf(u: Umgebung) -> str:
    """Ein abgebrochener Auftrag, dessen Lauf im Werkzeug weiterlaeuft."""
    alt = u.bestellen(1)
    u.platzhalter.verlauf = ["running"]
    u.platzhalter.abbruch_wirkt = False
    bei(u, "GET", "/runs/lauf-1", lambda: u.ablage.abbrechen(alt))
    u.laeufer().ein_schritt()
    return alt


def test_alter_lauf_haelt_den_naechsten_auf(u):
    alt = abgebrochener_lauf(u)
    neu = u.bestellen(2)
    laeufer = u.laeufer()
    assert laeufer.ein_schritt() is False
    assert u.hole(neu).stand == "wartet" and u.pruefungen == 1

    u.platzhalter.verlauf = ["succeeded"]
    assert laeufer.ein_schritt() is True
    assert u.hole(alt).lauf_offen is False and u.hole(alt).stand == "abgebrochen"
    assert u.hole(neu).stand == "fertig"
    assert u.ergebnisse() == ["fehler", "ok"]


def test_abbruch_wird_wiederholt(u):
    """Die erste Bitte kann verloren gehen, etwa wenn das Werkzeug gerade verstummt war."""
    abgebrochener_lauf(u)
    u.platzhalter.abbruch_wirkt = True
    laeufer = u.laeufer()
    assert laeufer.ein_schritt() is False
    assert u.platzhalter.laeufe["lauf-1"]["status"] == "canceled"
    laeufer.ein_schritt()
    assert u.ablage.offene_laeufe() == []


@pytest.mark.parametrize("erreichbar", [True, False])
def test_alter_lauf_wird_nach_der_grenze_freigegeben(u, caplog, erreichbar):
    alt = abgebrochener_lauf(u)
    neu = u.bestellen(2)
    echt = u.werkzeug.lauf_stand

    def stand(lauf):
        if lauf == "lauf-1" and not erreichbar:
            raise WerkzeugFehler("nicht_erreichbar", "weg")
        return echt(lauf) if lauf == "lauf-1" else "succeeded"

    u.werkzeug.lauf_stand = stand
    laeufer = u.laeufer(auslauf_grenze_s=1800)
    u.uhr.jetzt += 1799
    assert laeufer.ein_schritt() is False
    assert u.hole(neu).stand == "wartet"
    u.uhr.jetzt += 1
    assert laeufer.ein_schritt() is True
    assert u.hole(alt).lauf_offen is False and u.hole(neu).stand != "wartet"
    assert alt in caplog.text


# --- Neustart und Anhalten ---

def unterbrochen(u: Umgebung, **felder) -> str:
    kennung = u.bestellen()
    u.ablage.beginnen(kennung)
    u.ablage.merken(kennung, **felder)
    for name in ("fassung-1.teil", "fassung-1"):
        (u.daten / kennung / name).mkdir(parents=True)
        (u.daten / kennung / name / "index.html").write_bytes(b"halb")
    return kennung


def test_neustart_mit_gezaehltem_lauf(u):
    projekt = u.werkzeug.projekt_anlegen("a" * 16, "Stadtfest")
    lauf = u.werkzeug.lauf_starten(projekt, "Text")
    kennung = unterbrochen(u, gezaehlt=True, lauf_id=lauf, lauf_offen=True)
    u.uhr.jetzt += 100_000  # der Dienst war lange aus
    laeufer = u.laeufer(lauf_grenze_s=1800)
    laeufer.beim_start()
    laeufer.beim_start()
    auftrag = u.hole(kennung)
    assert (auftrag.stand, auftrag.fehler, auftrag.lauf_offen) == ("fehler", NEUSTART, True)
    assert u.gebucht == [("fehler", 1800)]
    assert u.ordner(kennung) == []
    assert not u.abbruch_gerufen()  # ein haengendes Werkzeug darf den Start nicht aufhalten

    laeufer.ein_schritt()
    assert u.platzhalter.laeufe[lauf]["status"] == "canceled"
    assert u.hole(kennung).lauf_offen is False and u.gebucht == [("fehler", 1800)]


def test_neustart_lange_nach_einem_abbruch_bittet_vor_der_freigabe(u):
    """Die Grenze ist beim Start schon vorbei. Der alte Lauf darf trotzdem nicht ungebeten weiterlaufen."""
    alt = abgebrochener_lauf(u)
    neu = u.bestellen(2)
    u.platzhalter.abbruch_wirkt = True
    u.platzhalter.anfragen.clear()
    u.uhr.jetzt += 100_000
    laeufer = u.laeufer()
    laeufer.beim_start()
    assert u.platzhalter.anfragen == []
    bei(u, "POST", "/runs", lambda: u.ablage.abbrechen(neu))  # sonst liefe der neue endlos
    laeufer.ein_schritt()
    assert u.platzhalter.anfragen[0] == ("POST", "/api/runs/lauf-1/cancel")
    assert u.platzhalter.laeufe["lauf-1"]["status"] == "canceled"
    assert u.hole(alt).lauf_offen is False and u.hole(neu).stand != "wartet"


def test_neustart_mit_weiterlaufendem_lauf_haelt_den_naechsten_auf(u):
    lauf = u.werkzeug.lauf_starten(u.werkzeug.projekt_anlegen("a" * 16, "Stadtfest"), "Text")
    unterbrochen(u, gezaehlt=True, lauf_id=lauf, lauf_offen=True)
    neu = u.bestellen(2)
    u.platzhalter.verlauf = ["running"]
    u.platzhalter.abbruch_wirkt = False
    laeufer = u.laeufer()
    laeufer.beim_start()
    assert laeufer.ein_schritt() is False
    assert u.abbruch_gerufen()
    assert u.hole(neu).stand == "wartet" and u.pruefungen == 0


def test_anhalten_waehrend_der_alte_lauf_auslaeuft_beginnt_nichts_neues(u):
    abgebrochener_lauf(u)
    neu = u.bestellen(2)
    u.platzhalter.abbruch_wirkt = True
    bei(u, "POST", "/runs/lauf-1/cancel", u.stopp.set)
    laeufer = u.laeufer()
    laeufer.beim_start()
    assert laeufer.ein_schritt() is False
    assert u.hole(neu).stand == "wartet" and u.pruefungen == 1  # der erste Auftrag


def test_neustart_vor_der_zaehlung(u):
    kennung = unterbrochen(u)
    u.laeufer().beim_start()
    assert (u.hole(kennung).stand, u.hole(kennung).fehler) == ("fehler", NEUSTART)
    assert u.gebucht == [] and u.platzhalter.anfragen == []


def test_neustart_laesst_fertiges_und_wartendes_stehen(u):
    fertig = u.bestellen(1)
    u.laeufer().ein_schritt()
    wartet = u.bestellen(2)
    u.laeufer().beim_start()
    assert u.hole(fertig).stand == "fertig" and u.ordner(fertig) == ["fassung-1"]
    assert u.hole(wartet).stand == "wartet" and u.ergebnisse() == ["ok"]


def test_neustart_raeumt_fassungen_ohne_fertigen_auftrag_weg(u):
    ordner = {}
    for nr, stand in enumerate(("fertig", "fehler", "abgebrochen")):
        kennung = u.bestellen(nr)
        u.ablage.beginnen(kennung)
        u.ablage.abbrechen(kennung) if stand == "abgebrochen" else u.ablage.beenden(kennung, stand)
        for name in ("fassung-1", "fassung-2.teil"):
            (u.daten / kennung / name).mkdir(parents=True)
        ordner[stand] = kennung
    u.laeufer().beim_start()
    assert {stand: u.ordner(kennung) for stand, kennung in ordner.items()} == {
        "fertig": ["fassung-1"], "fehler": [], "abgebrochen": []}


def test_neustart_laesst_fremde_ordner_stehen(u):
    fremd = u.daten / "notizen" / "fassung-1"
    fremd.mkdir(parents=True)
    u.laeufer().beim_start()
    assert fremd.is_dir()


@pytest.mark.parametrize("weg", ["/runs/lauf-1", "/files/index.html"])
def test_anhalten(u, weg):
    kennung = u.bestellen()
    if weg.startswith("/runs"):
        u.platzhalter.verlauf = ["running"]
    bei(u, "GET", weg, u.stopp.set)
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "baut" and u.gebucht == []
    assert u.ordner(kennung) == [] and not u.abbruch_gerufen()

    u.laeufer().beim_start()
    gescheitert(u, kennung, NEUSTART)


def test_anhalten_vor_der_zaehlung(u):
    kennung = u.bestellen()
    bei(u, "POST", "/api/projects", u.stopp.set)
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "baut" and u.pruefungen == 0
    neustarts(u)
    gescheitert(u, kennung, NEUSTART, gezaehlt=False)
    assert u.platzhalter.laeufe == {}


def test_anhalten_waehrend_der_zaehlung(u):
    kennung = u.bestellen()

    def pruefen():
        u.pruefungen += 1
        u.stopp.set()
        return True, "ok"

    u.laeufer(pruefen=pruefen).ein_schritt()
    assert u.hole(kennung).stand == "baut" and u.hole(kennung).gezaehlt and u.gebucht == []
    neustarts(u)
    gescheitert(u, kennung, NEUSTART)
    assert u.platzhalter.laeufe == {}


def test_anhalten_nach_abbruch_bucht_noch(u):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["running"]
    bei(u, "GET", "/runs/lauf-1", lambda: (u.ablage.abbrechen(kennung), u.stopp.set()))
    u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "abgebrochen" and u.ergebnisse() == ["fehler"]


# --- Offene Buchungen ---

class Prozessende(BaseException):
    """Steht fuer das harte Ende des Dienstes: Kein `except Exception` faengt es."""


def neustarts(u: Umgebung, anzahl: int = 3) -> None:
    for _ in range(anzahl):
        laeufer = u.laeufer(stopp=threading.Event())
        laeufer.beim_start()
        laeufer.ein_schritt()


def test_prozessende_nach_abbruch_wird_nachgebucht(u):
    kennung = u.bestellen()
    echt = u.werkzeug.lauf_stand

    def abbruch_und_ende(lauf):
        u.uhr.jetzt += 50
        u.ablage.abbrechen(kennung)
        u.uhr.jetzt += 9_000  # erst danach startet der Dienst wieder
        raise Prozessende

    u.werkzeug.lauf_stand = abbruch_und_ende
    with pytest.raises(Prozessende):
        u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "abgebrochen" and u.gebucht == []

    u.werkzeug.lauf_stand = echt
    neustarts(u)
    assert u.hole(kennung).stand == "abgebrochen" and u.pruefungen == 1
    assert u.gebucht == [("fehler", 50)]
    assert u.platzhalter.laeufe["lauf-1"]["status"] == "canceled"


def test_abbruch_nach_dem_anhalten_wird_nachgebucht(u):
    kennung = u.bestellen()
    u.platzhalter.verlauf = ["running"]
    bei(u, "GET", "/runs/lauf-1", u.stopp.set)
    u.laeufer().ein_schritt()
    assert u.ablage.abbrechen(kennung) is True and u.gebucht == []
    neustarts(u)
    assert u.hole(kennung).stand == "abgebrochen" and u.ergebnisse() == ["fehler"]


def test_abbruch_und_klemmende_ablage(u, monkeypatch):
    kennung = u.bestellen()
    laeufer = u.laeufer()

    def abgebrochen_und_wirft(*_, **__):
        u.ablage.abbrechen(kennung)
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(u.ablage, "beenden", abgebrochen_und_wirft)
        with pytest.raises(sqlite3.OperationalError):
            laeufer.ein_schritt()
    assert u.ordner(kennung) == ["fassung-1"] and u.gebucht == []
    laeufer.ein_schritt()
    assert u.hole(kennung).stand == "abgebrochen"
    assert u.ordner(kennung) == [] and u.ergebnisse() == ["fehler"]
    neustarts(u)
    assert u.ergebnisse() == ["fehler"]


@pytest.mark.parametrize("nachholen", ["beim_start", "ein_schritt"])
def test_fertiger_auftrag_wird_als_ok_nachgebucht(u, monkeypatch, nachholen):
    kennung = u.bestellen()

    def wirft(_):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(u.ablage, "buchung_festhalten", wirft)
        with pytest.raises(sqlite3.OperationalError):
            u.laeufer().ein_schritt()
    assert u.hole(kennung).stand == "fertig" and u.gebucht == []
    getattr(u.laeufer(), nachholen)()
    neustarts(u)
    assert u.ergebnisse() == ["ok"] and u.ordner(kennung) == ["fassung-1"]


def test_ende_beim_buchen_bucht_nicht_doppelt(u):
    """Ob die Buchung noch ankam, weiss niemand. Dann lieber keine als zwei."""
    u.bestellen()
    versuche = []

    def buchen(ergebnis, dauer):
        versuche.append(ergebnis)
        raise Prozessende

    with pytest.raises(Prozessende):
        u.laeufer(buchen=buchen).ein_schritt()
    neustarts(u)
    assert versuche == ["ok"] and u.gebucht == []


def test_zaehlung_laesst_sich_nicht_merken(u, monkeypatch):
    kennung = u.bestellen()
    merken = u.ablage.merken

    def wirft(kennung, **felder):
        if "gezaehlt" in felder:
            raise sqlite3.OperationalError("database is locked")
        merken(kennung, **felder)

    with monkeypatch.context() as m:
        m.setattr(u.ablage, "merken", wirft)
        u.laeufer().ein_schritt()
    gescheitert(u, kennung, UNERWARTET)
    assert u.platzhalter.laeufe == {}
    neustarts(u)
    assert u.ergebnisse() == ["fehler"]


# --- Schleife ---

def test_schleife_ueberlebt_fehler(u, monkeypatch, caplog):
    kennungen = [u.bestellen(nr) for nr in range(3)]
    fertig = threading.Event()
    holen, naechster = iter([RuntimeError(GEHEIM), {}, {}]), u.ablage.naechster
    klemmt = [sqlite3.OperationalError(GEHEIM)]

    def aussehen_holen(marke):
        if isinstance(wert := next(holen), Exception):
            raise wert
        return wert

    def naechster_oder_fehler():
        if klemmt:
            raise klemmt.pop()
        auftrag = naechster()
        if auftrag is None:
            fertig.set()
        return auftrag

    monkeypatch.setattr(u.ablage, "naechster", naechster_oder_fehler)
    faden = threading.Thread(target=u.laeufer(aussehen_holen=aussehen_holen).schleife, daemon=True)
    with caplog.at_level(logging.WARNING):
        faden.start()
        assert fertig.wait(20)
        u.stopp.set()
        faden.join(5)
    assert not faden.is_alive()
    assert [u.hole(kennung).stand for kennung in kennungen] == ["fehler", "fertig", "fertig"]
    assert u.hole(kennungen[0]).fehler == UNERWARTET
    assert u.pruefungen == 2 and u.ergebnisse() == ["ok", "ok"]
    assert "OperationalError" in caplog.text and GEHEIM not in caplog.text


def test_schleife_endet_bei_stopp(u):
    u.bestellen()
    u.stopp.set()
    u.laeufer().schleife()
    assert u.pruefungen == 0

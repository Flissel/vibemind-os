"""Tests fuer deploy/einspielen.py gegen die App mit dem Speicher im Gedaechtnis (kein Netz).

Die App laeuft mit dem echten Zutritt auf der Stufe `aus`: Nur der Dienst-Schluessel oeffnet, als
Betreiber. Ein Client, der jede Anfrage mitschreibt, zeigt, dass eine fehlerhafte Datei nie zu
einer Anfrage fuehrt.
"""
from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from spaces.abrechnung import zutritt
from spaces.abrechnung.deploy import einspielen
from spaces.abrechnung.dienst import app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.modell import PaketZeile
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.speicher import GESTOERT, Gestoert, SpeicherImGedaechtnis
from spaces.abrechnung.tests.hilfen import Holen, einlass_fuer

ORG = "beispiel"
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"      # erfunden, 38 Zeichen
AU = Aussteller("Beispiel-Betrieb", "Am Hof 2\n00000 Beispielstadt", "", "Erfundener Hinweis zur Steuer.")
GUELTIG = {
    "gueltig_ab": "2026-01-01",
    "positionen": [
        {"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 12000, "text": "Erfunden."},
        {"schluessel": "betrieb", "name": "Betrieb", "einheit": "monat", "preis_cent": 15000, "text": ""},
    ],
    "pakete": [
        {"name": "Start", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 200}]},
        {"name": "Laufend", "zeilen": [{"schluessel": "betrieb", "menge_hundertstel": 300},
                                       {"schluessel": "beratung", "menge_hundertstel": 50}]},
    ],
}


class Welt:
    """Die App auf einer Stufe, ihr Speicher und ein Client, der jede Anfrage mitschreibt."""

    def __init__(self, stufe: str = "aus") -> None:
        self.speicher = SpeicherImGedaechtnis()
        wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, Holen()), ORG, SCHLUESSEL)
        self.client = TestClient(app_bauen(self.speicher, wer, AU, seiten_offen=False))
        self.anfragen: list[tuple[str, str]] = []
        self.client.event_hooks["request"].append(lambda r: self.anfragen.append((r.method, r.url.path)))


@pytest.fixture()
def schluessel_datei(tmp_path: Path) -> Path:
    datei = tmp_path / "schluessel"
    datei.write_text(SCHLUESSEL + "\r\n", encoding="utf-8")
    return datei


def datei_mit(tmp_path: Path, daten: object, name: str = "preisliste.json") -> Path:
    datei = tmp_path / name
    datei.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
    return datei


def ausfuehren(welt: Welt, datei: Path, schluessel_datei: Path, capsys, befehl: str = "preisliste",
               adresse: str | None = None) -> tuple[int, str]:
    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(schluessel_datei)}
    if adresse is not None:
        env["ABRECHNUNG_ADRESSE"] = adresse
    code = einspielen.main([befehl, str(datei)], env=env, client=welt.client)
    gefangen = capsys.readouterr()
    ausgabe = gefangen.out + gefangen.err
    assert SCHLUESSEL not in ausgabe
    return code, ausgabe


# --- gueltige Datei ------------------------------------------------------------------------------

def test_gueltige_datei_legt_fassung_und_pakete_an(tmp_path, schluessel_datei, capsys):
    w = Welt()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, GUELTIG), schluessel_datei, capsys)
    assert code == 0, ausgabe
    [f] = w.speicher.fassungen(ORG)
    assert f.gueltig_ab == date(2026, 1, 1)
    assert [(p.schluessel, p.name, p.einheit, p.preis_cent, p.text) for p in f.positionen] == [
        ("beratung", "Beratung", "stunde", 12000, "Erfunden."), ("betrieb", "Betrieb", "monat", 15000, "")]
    pakete = {p.name: p.zeilen for p in w.speicher.pakete(ORG)}
    assert pakete == {"Start": (PaketZeile("beratung", 200),),
                      "Laufend": (PaketZeile("betrieb", 300), PaketZeile("beratung", 50))}
    assert w.anfragen == [("POST", "/v1/preisliste/fassungen"), ("POST", "/v1/pakete"), ("POST", "/v1/pakete")]
    assert "2026-01-01" in ausgabe and "Start" in ausgabe and "Laufend" in ausgabe
    assert {e.urheber.name for e in w.speicher.verlauf(ORG, 10)} == {"Betreiber"}


def test_ohne_pakete(tmp_path, schluessel_datei, capsys):
    w = Welt()
    code, _ = ausfuehren(w, datei_mit(tmp_path, {**GUELTIG, "pakete": []}), schluessel_datei, capsys)
    assert code == 0 and len(w.speicher.fassungen(ORG)) == 1 and w.speicher.pakete(ORG) == []


def test_datei_mit_bom_und_crlf(tmp_path, schluessel_datei, capsys):
    datei = tmp_path / "preisliste.json"
    datei.write_bytes(b"\xef\xbb\xbf" + json.dumps(GUELTIG, indent=2).replace("\n", "\r\n").encode())
    assert ausfuehren(Welt(), datei, schluessel_datei, capsys)[0] == 0


def test_zweite_fassung_zum_selben_tag_scheitert_lesbar(tmp_path, schluessel_datei, capsys):
    w = Welt()
    datei = datei_mit(tmp_path, GUELTIG)
    assert ausfuehren(w, datei, schluessel_datei, capsys)[0] == 0
    code, ausgabe = ausfuehren(w, datei, schluessel_datei, capsys)
    assert code != 0
    assert "Eine neue Fassung muss nach allen vorhandenen gelten." in ausgabe
    assert "Fassung" in ausgabe and "nicht angelegt" in ausgabe
    assert len(w.speicher.fassungen(ORG)) == 1 and len(w.speicher.pakete(ORG)) == 2


# --- Fehler in der Datei: keine Anfrage ----------------------------------------------------------

def _geaendert(**aenderung) -> dict:
    daten = copy.deepcopy(GUELTIG)
    for pfad, wert in aenderung.items():
        ort: object = daten
        teile = pfad.split("__")
        for teil in teile[:-1]:
            ort = ort[int(teil)] if isinstance(ort, list) else ort[teil]  # type: ignore[index]
        if wert is _WEG:
            del ort[teile[-1]]  # type: ignore[union-attr]
        else:
            ort[int(teile[-1]) if isinstance(ort, list) else teile[-1]] = wert  # type: ignore[index]
    return daten


_WEG = object()


@pytest.mark.parametrize("daten,erwartet", [
    (_geaendert(positionen__1__preis_cent=150.5), ["Position 2", "preis_cent", "Kommazahl"]),
    (_geaendert(positionen__1__preis_cent=15000.0), ["Position 2", "preis_cent", "Kommazahl"]),
    (_geaendert(positionen__0__preis_cent="12000"), ["Position 1", "preis_cent"]),
    (_geaendert(positionen__0__preis_cent=True), ["Position 1", "preis_cent"]),
    (_geaendert(positionen__0__preis_cent=-1), ["Position 1", "preis_cent"]),
    (_geaendert(positionen__0__einheit="tag"), ["Position 1", "einheit", "stunde, einmalig, monat"]),
    (_geaendert(positionen__0__rabatt=10), ["Position 1", "unbekanntes Feld", "rabatt"]),
    (_geaendert(positionen__1__text=_WEG), ["Position 2", "text", "fehlt"]),
    (_geaendert(positionen__0__schluessel="Beratung!"), ["Position 1", "schluessel"]),
    (_geaendert(positionen__1__schluessel="beratung"), ["Position 2", "beratung", "doppelt"]),
    (_geaendert(positionen__0__name=" "), ["Position 1", "name"]),
    (_geaendert(positionen__0__text="x" * 501), ["Position 1", "text"]),
    (_geaendert(waehrung="EUR"), ["Datei", "unbekanntes Feld", "waehrung"]),
    (_geaendert(pakete=_WEG), ["Datei", "pakete", "fehlt"]),
    (_geaendert(gueltig_ab="01.01.2026"), ["gueltig_ab", "JJJJ-MM-TT"]),
    (_geaendert(gueltig_ab="2026-02-30"), ["gueltig_ab", "JJJJ-MM-TT"]),
    (_geaendert(positionen=[]), ["positionen", "1 bis 50"]),
    (_geaendert(pakete__0__zeilen__0__menge_hundertstel=1.5), ["Paket 1", "Start", "Zeile 1", "menge_hundertstel"]),
    (_geaendert(pakete__1__zeilen__1__schluessel="einrichtung"), ["Paket 2", "Laufend", "Zeile 2", "einrichtung"]),
    (_geaendert(pakete__0__farbe="blau"), ["Paket 1", "unbekanntes Feld", "farbe"]),
    (_geaendert(pakete__0__zeilen__0__schluessel=["beratung"]), ["Paket 1", "Zeile 1", "schluessel"]),
    (_geaendert(pakete__1__name="start"), ["Paket 2", "doppelt"]),
    (_geaendert(pakete__0__zeilen=[]), ["Paket 1", "zeilen", "1 bis 50"]),
    ([GUELTIG], ["Datei", "JSON-Objekt"]),
])
def test_fehler_in_der_datei_vor_der_ersten_anfrage(tmp_path, schluessel_datei, capsys, daten, erwartet):
    w = Welt()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, daten), schluessel_datei, capsys)
    assert code == 2
    for teil in erwartet:
        assert teil in ausgabe, (teil, ausgabe)
    assert w.anfragen == [] and w.speicher.fassungen(ORG) == []


@pytest.mark.parametrize("roh,erwartet", [
    (b"{kein json", "kein gültiges JSON"),
    (b'{"gueltig_ab": "2026-01-01", "gueltig_ab": "2026-02-01", "positionen": [], "pakete": []}', "doppelt"),
    (b"\xff\xfe", "UTF-8"),
])
def test_unlesbare_datei_vor_der_ersten_anfrage(tmp_path, schluessel_datei, capsys, roh, erwartet):
    w = Welt()
    datei = tmp_path / "preisliste.json"
    datei.write_bytes(roh)
    code, ausgabe = ausfuehren(w, datei, schluessel_datei, capsys)
    assert code == 2 and erwartet in ausgabe and w.anfragen == []


def test_fehlende_datei(tmp_path, schluessel_datei, capsys):
    w = Welt()
    code, ausgabe = ausfuehren(w, tmp_path / "gibt-es-nicht.json", schluessel_datei, capsys)
    assert code == 2 and "nicht lesbar" in ausgabe and w.anfragen == []


def test_pakete_brauchen_eine_fassung_die_schon_gilt(tmp_path, schluessel_datei, capsys):
    morgen = geschaeftstag(datetime.now(timezone.utc)) + timedelta(days=1)
    w = Welt()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, {**GUELTIG, "gueltig_ab": morgen.isoformat()}),
                               schluessel_datei, capsys)
    assert code == 2 and "pakete" in ausgabe and w.anfragen == []
    code, _ = ausfuehren(w, datei_mit(tmp_path, {**GUELTIG, "gueltig_ab": morgen.isoformat(), "pakete": []}),
                         schluessel_datei, capsys)
    assert code == 0 and [f.gueltig_ab for f in w.speicher.fassungen(ORG)] == [morgen]


# --- Einstellungen: keine Anfrage ----------------------------------------------------------------

@pytest.mark.parametrize("adresse", [
    "http://dienst.example.invalid", "ftp://127.0.0.1:8176", "https://", "http://nutzer:wort@127.0.0.1:8176",
    "https://dienst.example.invalid/?x=1", "http://127.0.0.1.example.invalid:8176", "127.0.0.1:8176",
])
def test_fremde_adresse_wird_abgelehnt(tmp_path, schluessel_datei, capsys, adresse):
    w = Welt()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, GUELTIG), schluessel_datei, capsys, adresse=adresse)
    assert code == 2 and "ABRECHNUNG_ADRESSE" in ausgabe and w.anfragen == []


@pytest.mark.parametrize("adresse", ["http://127.0.0.1:8176", "http://localhost:8176/", "http://[::1]:8176",
                                     "https://dienst.example.invalid"])
def test_erlaubte_adressen(adresse):
    assert einspielen.adresse_lesen({"ABRECHNUNG_ADRESSE": adresse}) == adresse.rstrip("/")


def test_adresse_hat_eine_vorgabe():
    assert einspielen.adresse_lesen({}) == "http://127.0.0.1:8176" == einspielen.ADRESSE_VORGABE


@pytest.mark.parametrize("inhalt", [None, "", "  \n"])
def test_ohne_schluessel_keine_anfrage(tmp_path, capsys, inhalt):
    w = Welt()
    env: dict[str, str] = {}
    if inhalt is not None:
        (tmp_path / "schluessel").write_text(inhalt, encoding="utf-8")
        env["ABRECHNUNG_SCHLUESSEL_FILE"] = str(tmp_path / "schluessel")
    code = einspielen.main(["preisliste", str(datei_mit(tmp_path, GUELTIG))], env=env, client=w.client)
    assert code == 2 and "ABRECHNUNG_SCHLUESSEL_FILE" in capsys.readouterr().err and w.anfragen == []


@pytest.mark.parametrize("argv", [[], ["preisliste"], ["fassung", "x.json"], ["preisliste", "a", "b"]])
def test_falscher_aufruf(argv, capsys):
    assert einspielen.main(argv, env={}, client=Welt().client) == 2


# --- Fehler des Dienstes -------------------------------------------------------------------------

def test_auf_scharf_oeffnet_der_schluessel_nicht(tmp_path, schluessel_datei, capsys):
    w = Welt("scharf")
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, GUELTIG), schluessel_datei, capsys)
    assert code == 1 and "401" in ausgabe and "aus" in ausgabe and "melden" in ausgabe
    assert w.anfragen == [("POST", "/v1/preisliste/fassungen")]


def test_dienst_nicht_erreichbar(tmp_path, schluessel_datei, capsys):
    def weg(anfrage: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Verbindung zu 192.0.2.10 abgelehnt")

    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(schluessel_datei)}
    code = einspielen.main(["preisliste", str(datei_mit(tmp_path, GUELTIG))], env=env,
                           client=httpx.Client(transport=httpx.MockTransport(weg)))
    ausgabe = "".join(capsys.readouterr())
    assert code == 1 and "nicht erreichbar" in ausgabe and "192.0.2.10" not in ausgabe and SCHLUESSEL not in ausgabe


def test_scheitert_ein_paket_sagt_die_ausgabe_was_steht_und_was_fehlt(tmp_path, schluessel_datei, capsys,
                                                                     monkeypatch):
    """Die Fassung steht, das erste Paket auch, beim zweiten ist die Datenbank kurz gestoert."""
    w = Welt()
    daten = copy.deepcopy(GUELTIG)
    daten["pakete"].append({"name": "Drittes", "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]})
    echt = w.speicher.paket_anlegen
    zaehler = {"pakete": 0}

    def gestoert_beim_zweiten(*args, **kwargs):
        zaehler["pakete"] += 1
        if zaehler["pakete"] == 2:
            raise Gestoert(GESTOERT)
        return echt(*args, **kwargs)

    monkeypatch.setattr(w.speicher, "paket_anlegen", gestoert_beim_zweiten)
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, daten), schluessel_datei, capsys)
    assert code == 1
    assert len(w.speicher.fassungen(ORG)) == 1 and [p.name for p in w.speicher.pakete(ORG)] == ["Start"]
    assert "Fassung ab 2026-01-01" in ausgabe and "lässt sich nicht löschen" in ausgabe
    assert "„Laufend“ nicht angelegt" in ausgabe and "503" in ausgabe and GESTOERT in ausgabe
    assert "Angelegt: „Start“" in ausgabe
    assert "Es fehlen: „Laufend“, „Drittes“" in ausgabe
    assert "pakete" in ausgabe
    assert w.anfragen == [("POST", "/v1/preisliste/fassungen"), ("POST", "/v1/pakete"), ("POST", "/v1/pakete")]

    # Weiter mit `pakete`: legt nur an, was es unter dem Namen noch nicht gibt.
    monkeypatch.setattr(w.speicher, "paket_anlegen", echt)
    w.anfragen.clear()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, daten), schluessel_datei, capsys, befehl="pakete")
    assert code == 0, ausgabe
    assert sorted(p.name for p in w.speicher.pakete(ORG)) == ["Drittes", "Laufend", "Start"]
    assert len(w.speicher.fassungen(ORG)) == 1
    assert w.anfragen == [("GET", "/v1/preisliste"), ("POST", "/v1/pakete"), ("POST", "/v1/pakete")]
    assert "„Start“ gibt es schon" in ausgabe


def test_pakete_ohne_geltende_fassung_scheitert_lesbar(tmp_path, schluessel_datei, capsys):
    w = Welt()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, GUELTIG), schluessel_datei, capsys, befehl="pakete")
    assert code == 1 and "Heute gilt keine Preisliste." in ausgabe
    assert "Es fehlen: „Start“, „Laufend“" in ausgabe and w.speicher.pakete(ORG) == []


# --- keine Antwort: nicht bestaetigt ---------------------------------------------------------------

def _ohne_antwort(art: type[httpx.TransportError]):
    def weg(anfrage: httpx.Request) -> httpx.Response:
        raise art("Verbindung zu 192.0.2.10 abgebrochen")
    return weg


@pytest.mark.parametrize("art", [httpx.ReadTimeout, httpx.WriteTimeout, httpx.RemoteProtocolError, httpx.ReadError])
def test_fassung_ohne_antwort_ist_nicht_bestaetigt(tmp_path, schluessel_datei, capsys, art):
    """Die Anfrage ging hinaus, eine Antwort kam nicht: Ob die Fassung steht, ist offen. Die Ausgabe
    sagt das und wie man es prueft, statt „Angelegt ist nichts“."""
    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(schluessel_datei)}
    code = einspielen.main(["preisliste", str(datei_mit(tmp_path, GUELTIG))], env=env,
                           client=httpx.Client(transport=httpx.MockTransport(_ohne_antwort(art))))
    ausgabe = "".join(capsys.readouterr())
    assert code == 1
    assert "Fassung ab 2026-01-01 nicht bestätigt" in ausgabe and "Angelegt ist nichts" not in ausgabe
    assert "Prüfen: denselben Aufruf wiederholen" in ausgabe and "Eine neue Fassung muss nach allen vorhandenen gelten."         in ausgabe and "„pakete“" in ausgabe                           # wie man prueft und wie es weitergeht
    assert "192.0.2.10" not in ausgabe and SCHLUESSEL not in ausgabe


def test_ohne_verbindung_ist_nichts_angelegt(tmp_path, schluessel_datei, capsys):
    """Kam keine Verbindung zustande, ging nichts hinaus: dann stimmt „Angelegt ist nichts“."""
    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(schluessel_datei)}
    for art in (httpx.ConnectError, httpx.ConnectTimeout):
        code = einspielen.main(["preisliste", str(datei_mit(tmp_path, GUELTIG))], env=env,
                               client=httpx.Client(transport=httpx.MockTransport(_ohne_antwort(art))))
        ausgabe = "".join(capsys.readouterr())
        assert code == 1 and "nicht erreichbar" in ausgabe and "Angelegt ist nichts" in ausgabe, art
        assert "nicht bestätigt" not in ausgabe


def test_paket_ohne_antwort_ist_nicht_bestaetigt(tmp_path, schluessel_datei, capsys):
    def weg(anfrage: httpx.Request) -> httpx.Response:
        if anfrage.url.path == "/v1/preisliste/fassungen":
            return httpx.Response(201, json={})
        raise httpx.ReadTimeout("keine Antwort von 192.0.2.10")

    env = {"ABRECHNUNG_SCHLUESSEL_FILE": str(schluessel_datei)}
    code = einspielen.main(["preisliste", str(datei_mit(tmp_path, GUELTIG))], env=env,
                           client=httpx.Client(transport=httpx.MockTransport(weg)))
    ausgabe = "".join(capsys.readouterr())
    assert code == 1
    assert "Paket „Start“ nicht bestätigt" in ausgabe and "„Start“ nicht angelegt" not in ausgabe
    assert "Es fehlen: „Start“, „Laufend“" in ausgabe and "pakete" in ausgabe
    assert "192.0.2.10" not in ausgabe


# --- pakete: derselbe Namensvergleich wie die Pruefung der Datei -------------------------------------

def test_pakete_ueberspringt_vorhandene_ohne_unterschied_der_schreibweise(tmp_path, schluessel_datei, capsys):
    w = Welt()
    code, _ = ausfuehren(w, datei_mit(tmp_path, GUELTIG), schluessel_datei, capsys)
    assert code == 0
    anders = copy.deepcopy(GUELTIG)
    anders["pakete"][0]["name"] = "START"
    anders["pakete"][1]["name"] = " laufend "
    w.anfragen.clear()
    code, ausgabe = ausfuehren(w, datei_mit(tmp_path, anders), schluessel_datei, capsys, befehl="pakete")
    assert code == 0, ausgabe
    assert w.anfragen == [("GET", "/v1/preisliste")]
    assert sorted(p.name for p in w.speicher.pakete(ORG)) == ["Laufend", "Start"]
    assert "„START“ gibt es schon" in ausgabe and "„laufend“ gibt es schon" in ausgabe

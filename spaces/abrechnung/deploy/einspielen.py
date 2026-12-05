"""Preisliste einspielen: eine Fassung mit ihren Positionen und danach die Pakete, ueber die
Schnittstelle des laufenden Dienstes.

Aufruf (im Abbild des Dienstes, solange die Stufe `aus` oder `melden` ist; auf `scharf` oeffnet der
Dienst-Schluessel nicht mehr):

    python -m spaces.abrechnung.deploy.einspielen preisliste <datei>
        legt die Fassung an (POST /v1/preisliste/fassungen) und danach jedes Paket (POST /v1/pakete)
    python -m spaces.abrechnung.deploy.einspielen pakete <datei>
        legt nur die Pakete der Datei an, die es unter ihrem Namen noch nicht gibt; so geht es
        weiter, wenn `preisliste` nach der Fassung an einem Paket gescheitert ist

Einstellungen:
    ABRECHNUNG_ADRESSE          Adresse des Dienstes, Vorgabe http://127.0.0.1:8176; https oder
                                http nur zum eigenen Rechner (127.0.0.1, localhost, ::1)
    ABRECHNUNG_SCHLUESSEL_FILE  Datei mit dem Dienst-Schluessel (wie beim Dienst selbst)

Die Datei (JSON, UTF-8):
    {"gueltig_ab": "JJJJ-MM-TT",
     "positionen": [{"schluessel", "name", "einheit", "preis_cent", "text"}, ...],
     "pakete": [{"name", "zeilen": [{"schluessel", "menge_hundertstel"}, ...]}, ...]}

Die ganze Datei wird geprueft, bevor die erste Anfrage hinausgeht; ein Fehler nennt den Eintrag und
das Feld. Geld sind ganze Cent, Mengen ganze Hundertstel, nie eine Kommazahl. Weder der Schluessel
noch die Adresse steht in einer Ausgabe; vom Dienst wird nur sein eigener Fehlertext wiederholt.
Rueckgabe 0: alles angelegt; 1: der Dienst hat abgelehnt oder nicht geantwortet (die Ausgabe sagt,
was schon steht und was fehlt); 2: Aufruf, Datei oder Einstellung falsch, nichts gesendet. Ging eine
Anfrage hinaus, kam aber keine Antwort (Zeitgrenze, abgebrochene Verbindung), ist sie „nicht
bestaetigt“: Ob der Dienst sie ausgefuehrt hat, ist offen, und die Ausgabe sagt, wie man es prueft.
Kam gar keine Verbindung zustande, ging nichts hinaus.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, get_args

import httpx

from spaces.abrechnung.modell import Einheit, menge_gueltig, preis_gueltig, schluessel_gueltig
from spaces.abrechnung.regeln import geschaeftstag
from spaces.abrechnung.speicher import FASSUNG_ZU_FRUEH, MAX_POSITIONEN, MAX_ZEILEN, NAME_MAX, TEXT_MAX

ADRESSE_VORGABE = "http://127.0.0.1:8176"
EIGENER_RECHNER = frozenset({"127.0.0.1", "localhost", "::1"})
ZEITGRENZE_S = 15.0
_DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EINHEITEN = get_args(Einheit)
_DATEI_FELDER = ("gueltig_ab", "positionen", "pakete")
_POSITION_FELDER = ("schluessel", "name", "einheit", "preis_cent", "text")
_PAKET_FELDER = ("name", "zeilen")
_ZEILE_FELDER = ("schluessel", "menge_hundertstel")
_TEXT_MAX_AUSGABE = 200
_AUFRUF = "Aufruf: python -m spaces.abrechnung.deploy.einspielen preisliste|pakete <datei>"
NICHT_ERREICHT = "nicht_erreicht"      # keine Verbindung: die Anfrage ging nicht hinaus
OHNE_ANTWORT = "ohne_antwort"          # die Anfrage ging hinaus, eine Antwort kam nicht
Antwort = httpx.Response | str         # str: NICHT_ERREICHT oder OHNE_ANTWORT


class DateiFehler(ValueError):
    """Die Datei passt nicht; die Meldung nennt Eintrag und Feld."""


@dataclass(frozen=True)
class Preisliste:
    """Die gepruefte Datei, so wie sie an den Dienst geht."""

    gueltig_ab: str
    positionen: list[dict[str, Any]]
    pakete: list[dict[str, Any]]


# --- Datei pruefen, ohne Netz ----------------------------------------------------------------------

def _kurz(wert: object) -> str:
    text = str(wert)
    return text if len(text) <= 40 else text[:39] + "…"


def _ohne_doppelte_felder(paare: list[tuple[str, Any]]) -> dict[str, Any]:
    objekt: dict[str, Any] = {}
    for name, wert in paare:
        if name in objekt:
            raise DateiFehler(f"Feld „{_kurz(name)}“ steht doppelt in einem Eintrag.")
        objekt[name] = wert
    return objekt


def _objekt(wert: object, felder: tuple[str, ...], wo: str) -> dict[str, Any]:
    if not isinstance(wert, dict):
        raise DateiFehler(f"{wo}: muss ein JSON-Objekt sein.")
    for name in wert:
        if name not in felder:
            raise DateiFehler(f"{wo}: unbekanntes Feld „{_kurz(name)}“ (erlaubt: {', '.join(felder)}).")
    for name in felder:
        if name not in wert:
            raise DateiFehler(f"{wo}: Feld „{name}“ fehlt.")
    return wert


def _liste(wert: object, feld: str, wo: str, maximum: int | None) -> list[Any]:
    """Eine Liste; mit `maximum` braucht sie 1 bis `maximum` Eintraege, ohne darf sie leer sein."""
    if not isinstance(wert, list):
        raise DateiFehler(f"{wo}: Feld „{feld}“ muss eine Liste sein.")
    if maximum is not None and not 1 <= len(wert) <= maximum:
        raise DateiFehler(f"{wo}: Feld „{feld}“ braucht 1 bis {maximum} Einträge.")
    return wert


def _ganze_zahl(wert: object, feld: str, wo: str, gueltig: Callable[[object], bool], bereich: str) -> int:
    if isinstance(wert, float):
        raise DateiFehler(f"{wo}: Feld „{feld}“ muss eine ganze Zahl sein, keine Kommazahl ({bereich}).")
    if not gueltig(wert):
        raise DateiFehler(f"{wo}: Feld „{feld}“ muss eine ganze Zahl sein ({bereich}).")
    return int(wert)  # type: ignore[call-overload]


def _text(wert: object, feld: str, wo: str, minimum: int, maximum: int) -> str:
    if not isinstance(wert, str) or "\x00" in wert or not minimum <= len(wert.strip()) <= maximum:
        raise DateiFehler(f"{wo}: Feld „{feld}“ muss ein Text mit {minimum} bis {maximum} Zeichen sein.")
    return wert


def _position(wert: object, nummer: int) -> dict[str, Any]:
    wo = f"Position {nummer}"
    p = _objekt(wert, _POSITION_FELDER, wo)
    if not schluessel_gueltig(p["schluessel"]):
        raise DateiFehler(f"{wo}: Feld „schluessel“: 2 bis 31 Zeichen aus a-z, 0-9 und _, vorn ein Buchstabe.")
    wo = f"Position {nummer} („{p['schluessel']}“)"
    _text(p["name"], "name", wo, 1, NAME_MAX)
    if p["einheit"] not in _EINHEITEN:
        raise DateiFehler(f"{wo}: Feld „einheit“: erlaubt sind {', '.join(_EINHEITEN)}.")
    _ganze_zahl(p["preis_cent"], "preis_cent", wo, preis_gueltig, "Cent, 0 bis 10000000")
    _text(p["text"], "text", wo, 0, TEXT_MAX)
    return p


def _paket(wert: object, nummer: int, schluessel: set[str]) -> dict[str, Any]:
    wo = f"Paket {nummer}"
    p = _objekt(wert, _PAKET_FELDER, wo)
    _text(p["name"], "name", wo, 1, NAME_MAX)
    wo = f"Paket {nummer} („{_kurz(p['name'].strip())}“)"
    for i, z in enumerate(_liste(p["zeilen"], "zeilen", wo, MAX_ZEILEN), start=1):
        zeile = _objekt(z, _ZEILE_FELDER, f"{wo}, Zeile {i}")
        if not isinstance(zeile["schluessel"], str) or zeile["schluessel"] not in schluessel:
            raise DateiFehler(f"{wo}, Zeile {i}: Feld „schluessel“: „{_kurz(zeile['schluessel'])}“ ist keine "
                              "Position dieser Datei.")
        _ganze_zahl(zeile["menge_hundertstel"], "menge_hundertstel", f"{wo}, Zeile {i}", menge_gueltig,
                    "Hundertstel, 1 bis 100000")
    return p


def pruefen(daten: object, heute: date) -> Preisliste:
    """Prueft die ganze Datei, ohne Netz. `heute` ist der Geschaeftstag; Pakete brauchen eine
    Fassung, die an diesem Tag schon gilt."""
    datei = _objekt(daten, _DATEI_FELDER, "Datei")
    gueltig_ab = datei["gueltig_ab"]
    try:
        if not isinstance(gueltig_ab, str) or not _DATUM.fullmatch(gueltig_ab):
            raise ValueError
        tag = date.fromisoformat(gueltig_ab)
    except ValueError:
        raise DateiFehler("Datei: Feld „gueltig_ab“ muss ein Datum der Form JJJJ-MM-TT sein.") from None
    positionen = [_position(p, i) for i, p in enumerate(
        _liste(datei["positionen"], "positionen", "Datei", MAX_POSITIONEN), start=1)]
    gesehen: set[str] = set()
    for i, p in enumerate(positionen, start=1):
        if p["schluessel"] in gesehen:
            raise DateiFehler(f"Position {i} („{p['schluessel']}“): der Schlüssel kommt doppelt vor.")
        gesehen.add(p["schluessel"])
    pakete = [_paket(p, i, gesehen) for i, p in enumerate(_liste(datei["pakete"], "pakete", "Datei", None), start=1)]
    namen: set[str] = set()
    for i, p in enumerate(pakete, start=1):
        name = p["name"].strip().casefold()
        if name in namen:
            raise DateiFehler(f"Paket {i} („{_kurz(p['name'].strip())}“): der Name kommt doppelt vor.")
        namen.add(name)
    if pakete and tag > heute:
        raise DateiFehler("Datei: Die Fassung gilt erst ab einem späteren Tag, ein Paket braucht aber eine Fassung, "
                          "die heute schon gilt. Die Pakete aus der Datei nehmen und, sobald die Fassung gilt, mit "
                          "dem Befehl „pakete“ einspielen.")
    return Preisliste(gueltig_ab, positionen, pakete)


def datei_lesen(pfad: Path, heute: date) -> Preisliste:
    try:
        roh = pfad.read_bytes()
    except OSError:
        raise DateiFehler("Die Datei ist nicht lesbar.") from None
    try:
        text = roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DateiFehler("Die Datei ist kein Text in UTF-8.") from None
    try:
        daten = json.loads(text, object_pairs_hook=_ohne_doppelte_felder)
    except json.JSONDecodeError:
        raise DateiFehler("Die Datei ist kein gültiges JSON.") from None
    return pruefen(daten, heute)


# --- Einstellungen ---------------------------------------------------------------------------------

def adresse_lesen(env: Mapping[str, str]) -> str:
    """Die Adresse des Dienstes ohne Schraegstrich am Ende: https, oder http nur zum eigenen Rechner.
    Sonst `ValueError`, die Meldung nennt nur den Namen der Einstellung."""
    roh = (env.get("ABRECHNUNG_ADRESSE") or ADRESSE_VORGABE).strip()
    falsch = ValueError("ABRECHNUNG_ADRESSE: nur https oder http zum eigenen Rechner (127.0.0.1, localhost, ::1), "
                        "ohne Benutzer, Abfrage oder Anker")
    try:
        teile = urllib.parse.urlsplit(roh)
        host = teile.hostname or ""
        teile.port      # wirft bei einem Port, der keine Zahl ist
    except ValueError:
        raise falsch from None
    if (not host or teile.username is not None or teile.password is not None or teile.query or teile.fragment
            or "?" in roh or "#" in roh):
        raise falsch
    if teile.scheme != "https" and not (teile.scheme == "http" and host in EIGENER_RECHNER):
        raise falsch
    return urllib.parse.urlunsplit((teile.scheme, teile.netloc, teile.path.rstrip("/"), "", ""))


def schluessel_lesen(env: Mapping[str, str]) -> str:
    """Der Dienst-Schluessel aus ABRECHNUNG_SCHLUESSEL_FILE, mit strip() gelesen; sonst `ValueError`."""
    name = "ABRECHNUNG_SCHLUESSEL_FILE"
    pfad = (env.get(name) or "").strip()
    if not pfad:
        raise ValueError(f"{name} fehlt")
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise ValueError(f"{name}: Datei nicht lesbar") from None
    if not wert:
        raise ValueError(f"{name}: Datei ist leer")
    return wert


# --- Einspielen ------------------------------------------------------------------------------------

def _paketname(name: str) -> str:
    """Der Vergleich der Paketnamen, wie ihn auch die Pruefung der Datei nimmt."""
    return name.strip().casefold()


def _grund(antwort: Antwort) -> str:
    """Warum eine Anfrage scheiterte, als Satz mit Punkt, ohne Adresse und ohne Schluessel."""
    if antwort == NICHT_ERREICHT:
        return "Der Dienst ist nicht erreichbar."
    if not isinstance(antwort, httpx.Response):
        return "Auf die Anfrage kam keine Antwort (Zeitgrenze oder abgebrochene Verbindung)."
    try:
        text = antwort.json().get("fehler")
    except (ValueError, AttributeError):
        text = None
    grund = f"HTTP {antwort.status_code}"
    if isinstance(text, str) and text.strip():
        text = text.strip()
        grund += ": " + (text if len(text) <= _TEXT_MAX_AUSGABE else text[:_TEXT_MAX_AUSGABE - 1] + "…")
    if not grund.endswith((".", "…")):
        grund += "."
    if antwort.status_code == 401:
        grund += " Der Dienst-Schlüssel öffnet nur auf den Stufen aus und melden."
    return grund


def _anfrage(client: httpx.Client, methode: str, adresse: str, schluessel: str, rumpf: object = None) -> Antwort:
    """Die Antwort, sonst NICHT_ERREICHT (keine Verbindung, nichts ging hinaus) oder OHNE_ANTWORT
    (jeder andere Fehler: Die Anfrage kann beim Dienst angekommen sein)."""
    try:
        return client.request(methode, adresse, json=rumpf, headers={"Authorization": f"Bearer {schluessel}"})
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return NICHT_ERREICHT
    except httpx.HTTPError:
        return OHNE_ANTWORT


def _mit(antwort: Antwort, status: int) -> bool:
    return isinstance(antwort, httpx.Response) and antwort.status_code == status


def _namen(namen: list[str]) -> str:
    return ", ".join(f"„{n}“" for n in namen) if namen else "keins"


def einspielen(client: httpx.Client, basis: str, schluessel: str, liste: Preisliste,
               nur_pakete: bool = False) -> tuple[int, list[str]]:
    """Legt die Fassung (ausser mit `nur_pakete`) und dann die Pakete an. Gibt Rueckgabewert und
    Ausgabezeilen; scheitert ein Paket, sagen die Zeilen, was steht und was fehlt."""
    zeilen: list[str] = []
    vorhanden: set[str] = set()
    if nur_pakete:
        antwort = _anfrage(client, "GET", basis + "/v1/preisliste", schluessel)
        if not isinstance(antwort, httpx.Response) or antwort.status_code != 200:
            zeilen.append(f"Die Pakete des Dienstes ließen sich nicht lesen: {_grund(antwort)} Angelegt ist nichts.")
            return 1, zeilen
        vorhanden = {_paketname(str(p.get("name", ""))) for p in antwort.json().get("pakete", [])}
    else:
        antwort = _anfrage(client, "POST", basis + "/v1/preisliste/fassungen", schluessel,
                           {"gueltig_ab": liste.gueltig_ab, "positionen": liste.positionen})
        if antwort == OHNE_ANTWORT:
            zeilen.append(f"Fassung ab {liste.gueltig_ab} nicht bestätigt: {_grund(antwort)} Ob sie angelegt ist, "
                          "ist offen.")
            zeilen.append(f"Prüfen: denselben Aufruf wiederholen. Meldet der Dienst dann „{FASSUNG_ZU_FRUEH}“, "
                          f"steht die Fassung ab {liste.gueltig_ab} (oder eine spätere) schon; dann nur die Pakete "
                          "mit dem Befehl „pakete“ statt „preisliste“ einspielen.")
            return 1, zeilen
        if not _mit(antwort, 201):
            zeilen.append(f"Fassung ab {liste.gueltig_ab} nicht angelegt: {_grund(antwort)} Angelegt ist nichts.")
            return 1, zeilen
        zeilen.append(f"Fassung ab {liste.gueltig_ab} angelegt, {len(liste.positionen)} Positionen.")

    angelegt: list[str] = []
    for i, paket in enumerate(liste.pakete):
        name = paket["name"].strip()
        if _paketname(name) in vorhanden:
            zeilen.append(f"Paket „{name}“ gibt es schon, übersprungen.")
            continue
        antwort = _anfrage(client, "POST", basis + "/v1/pakete", schluessel, paket)
        if _mit(antwort, 201):
            angelegt.append(name)
            zeilen.append(f"Paket „{name}“ angelegt.")
            continue
        fehlen = [p["name"].strip() for p in liste.pakete[i:] if _paketname(p["name"]) not in vorhanden]
        if antwort == OHNE_ANTWORT:
            zeilen.append(f"Paket „{name}“ nicht bestätigt: {_grund(antwort)} Ob es angelegt ist, ist offen; "
                          "der Befehl „pakete“ legt es nur an, wenn es unter seinem Namen noch fehlt.")
        else:
            zeilen.append(f"Paket „{name}“ nicht angelegt: {_grund(antwort)}")
        if not nur_pakete:
            zeilen.append(f"Stand: Die Fassung ab {liste.gueltig_ab} steht und lässt sich nicht löschen.")
        zeilen.append(f"Angelegt: {_namen(angelegt)}. Es fehlen: {_namen(fehlen)}.")
        zeilen.append("Weiter: die Ursache beheben und denselben Aufruf mit dem Befehl „pakete“ statt "
                      "„preisliste“ wiederholen; er legt nur die Pakete an, die es unter ihrem Namen noch nicht gibt.")
        return 1, zeilen
    zeilen.append(f"Fertig: {len(angelegt)} Pakete angelegt.")
    return 0, zeilen


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None,
         client: httpx.Client | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    if len(argv) != 2 or argv[0] not in ("preisliste", "pakete"):
        print(_AUFRUF, file=sys.stderr)
        return 2
    try:
        liste = datei_lesen(Path(argv[1]), geschaeftstag(datetime.now(timezone.utc)))
    except DateiFehler as fehler:
        print(f"Nichts gesendet. {fehler}", file=sys.stderr)
        return 2
    try:
        basis = adresse_lesen(env)
        schluessel = schluessel_lesen(env)
    except ValueError as fehler:     # nennt nur den Namen der Einstellung
        print(f"Nichts gesendet. {fehler}", file=sys.stderr)
        return 2
    eigener = client is None
    verbindung = httpx.Client(timeout=ZEITGRENZE_S, trust_env=False, follow_redirects=False) if eigener else client
    try:
        code, zeilen = einspielen(verbindung, basis, schluessel, liste, nur_pakete=argv[0] == "pakete")
    finally:
        if eigener:
            verbindung.close()
    for zeile in zeilen:
        print(zeile)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

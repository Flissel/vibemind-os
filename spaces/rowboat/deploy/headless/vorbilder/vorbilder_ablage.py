"""Ablage der Vorbilder-Suche: Filter, Wahl der Kandidaten, Funde mit Stand, Zaehler und Fristen.

Eine JSON-Datei, geschrieben per Ersetzen. Gegen gleichzeitige Aufrufe schuetzt der Dienst mit seiner Sperre, hier gibt
es keine. Keine Funktion liest die Uhr, ``jetzt`` kommt immer von aussen; Zeiten stehen in UTC mit ``Z`` in der Datei.

``laeufe`` haelt ``begonnen_am`` und ``beendet_am`` (je letzter Zeitpunkt oder ``None``), ``ja`` (Marke ->
Kanalkennungen der seit ``begonnen_am`` vorgeschlagenen Funde), ``gesucht`` (Marke -> Suchsatz -> letzter Zeitpunkt)
und ``suchaufrufe`` (Pazifik-Tag und Zahl). Weitere Felder darf der Dienst dazulegen, sie werden mitgespeichert.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar, get_type_hints
from zoneinfo import ZoneInfo

from vorbilder_themen import Suchsatz
from vorbilder_youtube import Video

FASSUNG = 1
SEKUNDEN_MIN, SEKUNDEN_MAX = 10, 180
AUFRUFE_MIN = {"de": 5_000, "en": 20_000}            # je Sprache des Suchsatzes
TONSPUREN = frozenset({"de", "en", "zxx"})           # zxx: ohne Sprache
JA_MAX = 3                                           # je Marke und Lauf
GRUND_MAX = 200
VORSCHLAEGE_MAX = 20
AUFBEWAHRUNG = timedelta(days=28)
SUCHAUFRUFE_MAX = 80                                 # je Kalendertag bei YouTube
PAZIFIK = ZoneInfo("America/Los_Angeles")

OFFEN = "offen"                                      # ausgegeben, noch nicht beurteilt
VORGESCHLAGEN = "vorgeschlagen"
ABGELEHNT = "abgelehnt"
WEGGEFALLEN = "weggefallen"                          # von neueren Vorschlaegen verdraengt
AUSGEWAEHLT = "ausgewaehlt"
UEBERNOMMEN = "uebernommen"
STAENDE = frozenset({OFFEN, VORGESCHLAGEN, ABGELEHNT, WEGGEFALLEN, AUSGEWAEHLT, UEBERNOMMEN})

_ZEITFORM = "%Y-%m-%dT%H:%M:%SZ"
_T = TypeVar("_T")


@dataclass
class Fund:
    video: Video | None          # None, sobald nur Kennung und Stand bleiben
    id: str
    stand: str
    gefunden_am: str
    thema: str
    nummer: int | None           # entsteht mit dem Ja
    grund: str
    abgerufen_am: str            # Stand der Zahlen
    ausgewaehlt_am: str | None
    uebernommen_am: str | None


class AblageFehler(Exception):
    """Die Datei ist nicht zu gebrauchen; der Text ist ein Satz fuer den Betreiber."""


# --- Kandidaten -----------------------------------------------------------------------------------------------

def brauchbar(v: Video, sprache: str) -> bool:
    """Oeffentliches Hochformat in Laenge und Aufrufen; ``sprache`` ist die des Suchsatzes, nicht die des Videos.

    Eine fehlende Angabe zur Tonspur laesst das Video durch, darueber urteilt der Agent.
    """
    return (v.oeffentlich and v.breite < v.hoehe and SEKUNDEN_MIN <= v.sekunden <= SEKUNDEN_MAX
            and v.aufrufe is not None and v.aufrufe >= AUFRUFE_MIN[sprache]
            and (v.tonspur is None or v.tonspur.lower().split("-")[0] in TONSPUREN))


def reihum(je_satz: list[list[Video]], grenze: int = 10) -> list[Video]:
    """Abwechselnd aus jedem Suchsatz das meistgesehene noch nicht genommene Video, hoechstens ``grenze``."""
    reihen = [iter(sorted(videos, key=lambda v: v.aufrufe or 0, reverse=True)) for videos in je_satz]
    genommen: dict[str, Video] = {}
    while reihen and len(genommen) < grenze:
        for reihe in list(reihen):
            v = next((v for v in reihe if v.id not in genommen), None)
            if v is None:
                reihen.remove(reihe)
            else:
                genommen[v.id] = v
    return list(genommen.values())[:grenze]


# --- Ablage ---------------------------------------------------------------------------------------------------

class Ablage:
    def __init__(self, datei: Path) -> None:
        self._datei = datei
        self._gesperrt = False                       # nach gescheitertem Laden, bis eines gelingt
        self._leeren()

    def _leeren(self) -> None:
        self.funde: dict[str, dict[str, Fund]] = {}
        self.nummern: dict[str, int] = {}            # Marke -> hoechste je vergebene Nummer
        self.laeufe: dict[str, Any] = {"begonnen_am": None, "beendet_am": None, "ja": {}, "gesucht": {},
                                       "suchaufrufe": {"tag": "", "zahl": 0}}

    def laden(self) -> None:
        """Liest die Datei; fehlt sie, beginnt eine leere Ablage. Eine beschaedigte kommt beiseite.

        Solange eine beiseitegelegte Datei daliegt und keine brauchbare, scheitert jedes Laden, auch nach einem
        Neustart. Sonst finge die Ablage still von vorn an und vergaebe Nummern ein zweites Mal. Neu anfangen heisst:
        die beiseitegelegten Dateien wegraeumen.
        """
        self._gesperrt = True
        try:
            roh = self._datei.read_bytes()
        except FileNotFoundError:
            if any(self._datei.parent.glob(f"{self._datei.name}.beschaedigt-*")):
                raise AblageFehler("Die Datenablage war beschädigt und liegt beiseite.") from None
            self._leeren()
        except OSError as fehler:
            raise AblageFehler("Die Datenablage ist nicht lesbar.") from fehler
        else:
            try:
                self.funde, self.nummern, self.laeufe = _lesen(roh)
            except ValueError as fehler:
                self._beiseitelegen()
                raise AblageFehler("Die Datenablage ist beschädigt und liegt jetzt beiseite.") from fehler
        self._gesperrt = False

    def _beiseitelegen(self) -> None:
        """Der Name traegt den Zeitpunkt der letzten Aenderung an der Datei (UTC)."""
        geaendert = datetime.fromtimestamp(self._datei.stat().st_mtime, UTC)
        os.replace(self._datei, f"{self._datei}.beschaedigt-{geaendert:%Y%m%d-%H%M%S}")

    def speichern(self) -> None:
        if self._gesperrt:
            raise AblageFehler("Die Datenablage wurde nicht geladen, es wird nichts überschrieben.")
        roh = json.dumps(self.als_daten(), indent=1).encode()
        neu = Path(f"{self._datei}.tmp")
        with open(neu, "wb", opener=lambda pfad, art: os.open(pfad, art, 0o600)) as ziel:
            ziel.write(roh)
            ziel.flush()
            os.fsync(ziel.fileno())                  # sonst kann nach einem Stromausfall eine leere Datei daliegen
        os.replace(neu, self._datei)

    def als_daten(self) -> dict[str, Any]:
        return {"fassung": FASSUNG, "nummern": self.nummern, "laeufe": self.laeufe,
                "funde": {marke: {k: asdict(f) for k, f in funde.items()} for marke, funde in self.funde.items()}}

    # Funde

    def nimm_auf(self, marke: str, videos: list[tuple[Video, str]], jetzt: datetime) -> list[Fund]:
        """Legt je Paar aus Video und Suchsatz einen offenen Fund an und liefert die neuen.

        Kennungen, die diese Marke schon fuehrt, werden uebergangen, gleich in welchem Stand.
        """
        funde, zeit, neue = self.funde.setdefault(marke, {}), _utc(jetzt), []
        for video, thema in videos:
            if video.id not in funde:
                fund = Fund(video=video, id=video.id, stand=OFFEN, gefunden_am=zeit, thema=thema, nummer=None, grund="",
                            abgerufen_am=zeit, ausgewaehlt_am=None, uebernommen_am=None)
                funde[video.id] = fund
                neue.append(fund)
        return neue

    def urteilen(self, marke: str, kennung: str, ja: bool, grund: str, jetzt: datetime) -> str | None:
        """Ja macht aus dem offenen Fund einen Vorschlag mit Nummer, Nein behaelt nur die Kennung.

        Liefert den Satz der Ablehnung, wenn das Urteil nicht gilt; der Fund bleibt dann, wie er war.
        """
        fund = self.funde.get(marke, {}).get(kennung)
        if fund is None:
            return "Unbekannte Kennung."
        if fund.stand != OFFEN:
            return "Diese Kennung ist schon beurteilt."
        if not ja:
            _nur_kennung(fund, ABGELEHNT)
            return None
        grund = grund.strip()
        if not 0 < len(grund) <= GRUND_MAX:
            return "Begründung fehlt oder ist zu lang."
        kanaele = self.laeufe["ja"].setdefault(marke, [])
        if len(kanaele) >= JA_MAX:
            return "Höchstens drei je Marke und Lauf."
        if fund.video.kanal_id in kanaele:
            return "Höchstens einer je Kanal."
        kanaele.append(fund.video.kanal_id)
        self.nummern[marke] = self.nummern.get(marke, 0) + 1
        fund.stand, fund.nummer, fund.grund = VORGESCHLAGEN, self.nummern[marke], grund
        return None

    def aufraeumen(self, marke: str, jetzt: datetime) -> None:
        """Entfernt Abgelaufenes und laesst von den Vorschlaegen nur die zwanzig mit den hoechsten Nummern stehen.

        Die Frist zaehlt ab dem Finden, nach der Uebernahme ab dieser; Ausgewaehltes laeuft nicht ab.
        """
        funde = self.funde.get(marke, {})
        for kennung, fund in list(funde.items()):
            seit = fund.uebernommen_am if fund.stand == UEBERNOMMEN else fund.gefunden_am
            if fund.stand != AUSGEWAEHLT and _abgelaufen(seit, jetzt):
                del funde[kennung]
        begonnen = self.laeufe["begonnen_am"]
        if begonnen and _abgelaufen(begonnen, jetzt):
            self.laeufe["ja"].pop(marke, None)       # auch Kanalkennungen sind Daten von YouTube
        vorschlaege = [f for f in funde.values() if f.stand == VORGESCHLAGEN]
        for fund in sorted(vorschlaege, key=lambda f: f.nummer, reverse=True)[VORSCHLAEGE_MAX:]:
            _nur_kennung(fund, WEGGEFALLEN)

    # Laeufe und Suchaufrufe

    def lauf_beginnen(self, jetzt: datetime) -> None:
        """Ab hier zaehlen ``JA_MAX`` und "einer je Kanal" neu. Ob ein Lauf faellig ist, entscheidet der Dienst."""
        self.laeufe["begonnen_am"] = _utc(jetzt)
        self.laeufe["ja"] = {}

    def lauf_beenden(self, jetzt: datetime) -> None:
        self.laeufe["beendet_am"] = _utc(jetzt)

    def suchaufrufe_frei(self, jetzt: datetime) -> int:
        return max(0, SUCHAUFRUFE_MAX - self._suchaufrufe(jetzt))

    def zaehle_suche(self, marke: str, satz: Suchsatz, jetzt: datetime) -> None:
        self.laeufe["suchaufrufe"] = {"tag": _pazifiktag(jetzt), "zahl": self._suchaufrufe(jetzt) + 1}
        self.laeufe["gesucht"].setdefault(marke, {})[_satzname(satz)] = _utc(jetzt)

    def aelteste_zuerst(self, marke_saetze: list[tuple[str, Suchsatz]]) -> list[tuple[str, Suchsatz]]:
        """Nie gesuchte Saetze zuerst, dann nach letztem Zeitpunkt; sonst bleibt die Reihenfolge."""
        gesucht = self.laeufe["gesucht"]
        return sorted(marke_saetze, key=lambda paar: gesucht.get(paar[0], {}).get(_satzname(paar[1]), ""))

    def _suchaufrufe(self, jetzt: datetime) -> int:
        stand = self.laeufe["suchaufrufe"]
        return stand["zahl"] if stand["tag"] == _pazifiktag(jetzt) else 0


# --- Hilfen ---------------------------------------------------------------------------------------------------

def _nur_kennung(fund: Fund, stand: str) -> None:
    """Behaelt Kennung, Stand und Funddatum, damit das Video bis zum Ablauf der Frist nicht wiederkommt."""
    fund.stand, fund.video, fund.nummer = stand, None, None
    fund.thema = fund.grund = fund.abgerufen_am = ""


def _satzname(satz: Suchsatz) -> str:
    return f"{satz.sprache}:{satz.satz}"


def _pazifiktag(zeit: datetime) -> str:
    return zeit.astimezone(PAZIFIK).date().isoformat()


def _utc(zeit: datetime) -> str:
    return zeit.astimezone(UTC).strftime(_ZEITFORM)


def _zeit(text: str) -> datetime:
    return datetime.strptime(text, _ZEITFORM).replace(tzinfo=UTC)


def _abgelaufen(seit: str, jetzt: datetime) -> bool:
    return jetzt - _zeit(seit) >= AUFBEWAHRUNG


def _lesen(roh: bytes) -> tuple[dict[str, dict[str, Fund]], dict[str, int], dict[str, Any]]:
    """Inhalt der Datei; ``ValueError``, wenn Fassung oder Form nicht stimmen."""
    daten = json.loads(roh)
    _pruefe(isinstance(daten, dict) and daten.get("fassung") == FASSUNG, "Fassung")
    laeufe, nummern = daten.get("laeufe"), daten.get("nummern")
    _pruefe(_zuordnung(nummern, int), "nummern")
    _pruefe(isinstance(laeufe, dict) and _zuordnung(laeufe.get("ja"), list) and _zuordnung(laeufe.get("gesucht"), dict)
            and all(_zuordnung(zeiten, str) for zeiten in laeufe["gesucht"].values()), "laeufe")
    zaehler = laeufe.get("suchaufrufe")
    _pruefe(isinstance(zaehler, dict) and isinstance(zaehler.get("tag"), str) and isinstance(zaehler.get("zahl"), int),
            "suchaufrufe")
    for feld in ("begonnen_am", "beendet_am"):
        _pruefe(feld in laeufe and isinstance(laeufe[feld], str | None), feld)
        if laeufe[feld] is not None:
            _zeit(laeufe[feld])
    _pruefe(_zuordnung(daten.get("funde"), dict), "funde")
    funde = {marke: {k: _fund(k, f) for k, f in je_marke.items()} for marke, je_marke in daten["funde"].items()}
    return funde, nummern, laeufe


def _fund(kennung: str, daten: object) -> Fund:
    """Ein Fund; geprueft wird auch, was diese Ablage je Stand zum Rechnen braucht."""
    _pruefe(isinstance(daten, dict), "Fund")
    video = daten.get("video")
    fund = _aus(Fund, {**daten, "video": None if video is None else _aus(Video, video)})
    _pruefe(fund.id == kennung and fund.stand in STAENDE, "Kennung oder Stand")
    _pruefe(fund.stand != OFFEN or fund.video is not None, "Video")
    _pruefe(fund.stand != VORGESCHLAGEN or fund.nummer is not None, "Nummer")
    _pruefe(fund.stand != UEBERNOMMEN or fund.uebernommen_am is not None, "Uebernahme")
    for zeit in (fund.gefunden_am, fund.uebernommen_am):
        if zeit is not None:
            _zeit(zeit)
    return fund


def _aus(klasse: type[_T], daten: object) -> _T:
    """Datensatz aus genau den Feldern der Klasse, jedes in seinem Typ."""
    felder = get_type_hints(klasse)
    _pruefe(isinstance(daten, dict) and daten.keys() == felder.keys()
            and all(isinstance(daten[name], typ) for name, typ in felder.items()), klasse.__name__)
    return klasse(**daten)


def _zuordnung(wert: object, typ: type) -> bool:
    return isinstance(wert, dict) and all(isinstance(w, typ) for w in wert.values())


def _pruefe(gilt: bool, was: str) -> None:
    if not gilt:
        raise ValueError(f"{was} hat nicht die erwartete Form")

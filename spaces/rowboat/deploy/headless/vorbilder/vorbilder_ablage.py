"""Ablage der Vorbilder-Suche: Filter, Wahl der Kandidaten, Funde mit Stand, Zaehler und Fristen.

Eine JSON-Datei, geschrieben per Ersetzen. Gegen gleichzeitige Aufrufe schuetzt der Dienst mit seiner Sperre, hier gibt
es keine. Keine Funktion liest die Uhr, ``jetzt`` kommt immer von aussen; Zeiten stehen in UTC mit ``Z`` in der Datei.

``laeufe`` haelt ``begonnen_am`` und ``beendet_am`` (je letzter Zeitpunkt oder ``None``), ``ja`` (Marke ->
Kanalkennungen der seit ``begonnen_am`` vorgeschlagenen Funde), ``gesucht`` (Marke -> Suchsatz -> letzter Zeitpunkt),
``suchaufrufe`` (Pazifik-Tag und Zahl), ``gesperrt_bis`` (bis dahin keine Auswahl) und fuer den Schlusssatz
``durchsucht`` (Zahl der Marken) und ``hinweise`` (Saetze des Dienstes) des letzten Suchens, dazu ``nicht_gesucht`` (der
Satz, warum der letzte Aufruf nicht neu suchte, sonst ``None``).

``verschwunden`` haelt je Marke Paare aus Nummer und Zeitpunkt: Auswahlen, deren Video es bei YouTube nicht mehr gibt.

Zwei Klassen: Kurzvideos (``reel``) und Erklaervideos (``erklaervideo``). Jeder Fund traegt seine Klasse in ``format``;
Kennungen und Nummern sind eine Folge je Marke ueber beide. Was je Suchsatz gefuehrt wird, gilt je Satz und Klasse:
Kurzvideos haben die Schluessel aus der Zeit vor der zweiten Klasse, Erklaervideos denselben mit ``VORSATZ_ERKLAER``.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Collection, TypeVar, get_type_hints
from zoneinfo import ZoneInfo

from vorbilder_themen import Suchsatz
from vorbilder_youtube import Video

FASSUNG = 2                                          # 1: vor der zweiten Klasse, wird beim Laden umgestellt
REEL, ERKLAERVIDEO = "reel", "erklaervideo"          # die zwei Klassen der Suche, so auch in der Auswahldatei
FORMATE = (REEL, ERKLAERVIDEO)
VORSATZ_ERKLAER = "*erklaer:"                        # vor dem Schluessel eines Satzes der zweiten Klasse; kein Suchsatz
                                                     # beginnt mit "*", kein Schluessel der Kurzvideos ohne "de:"/"en:"
SEKUNDEN = {REEL: (10, 180), ERKLAERVIDEO: (240, 900)}                   # je Klasse, beide Grenzen gehoeren dazu
AUFRUFE_MIN = {"de": 5_000, "en": 20_000}            # je Sprache des Suchsatzes, fuer beide Klassen
TONSPUREN = {REEL: frozenset({"de", "en", "zxx"}),   # zxx: ohne Sprache
             ERKLAERVIDEO: frozenset({"de", "en"})}  # ohne Sprache scheitert das Messen
JA_MAX = 3                                           # je Marke und Lauf
GRUND_MAX = 200
VORSCHLAEGE_MAX = 20
AUFBEWAHRUNG = timedelta(days=28)
SUCHAUFRUFE_MAX = 80                                 # je Kalendertag bei YouTube
PAZIFIK = ZoneInfo("America/Los_Angeles")

OFFEN = "offen"                                      # ausgegeben, noch nicht beurteilt
VORGESCHLAGEN = "vorgeschlagen"
ABGELEHNT = "abgelehnt"
WEGGEFALLEN = "weggefallen"                          # von neueren Vorschlaegen verdraengt oder ohne Themen uebrig
AUSGEWAEHLT = "ausgewaehlt"
UEBERNOMMEN = "uebernommen"
STAENDE = frozenset({OFFEN, VORGESCHLAGEN, ABGELEHNT, WEGGEFALLEN, AUSGEWAEHLT, UEBERNOMMEN})

SATZ_BESCHAEDIGT = "Die Datenablage ist beschädigt und wurde beiseitegelegt."
SATZ_NICHT_BEISEITE = "Die Datenablage ist beschädigt und ließ sich nicht beiseitelegen."
SATZ_NICHT_LESBAR = "Die Datenablage ist nicht lesbar."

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
    format: str = REEL           # Klasse, in der er gefunden wurde; seit Fassung 2


@dataclass
class Suchstand:
    """Was die Seite einer Marke ueber ihre letzte gelungene Suche zeigt; ``grund`` gehoert zum letzten Versuch."""
    letzte_suche: str | None = None
    neue: int = 0                    # Ja seit dieser Suche
    saetze: list = field(default_factory=list)           # je [Suchsatz, Zahl seiner passenden Treffer]
    ausgelassen: list = field(default_factory=list)      # Zeilen, die nicht gesucht werden
    grund: str | None = None


class AblageFehler(Exception):
    """Die Datei ist nicht zu gebrauchen; der Text ist ein Satz fuer den Betreiber."""


# --- Kandidaten -----------------------------------------------------------------------------------------------

def brauchbar(v: Video, sprache: str, format: str = REEL) -> bool:
    """Oeffentlich, in Laenge, Bildlage und Aufrufen der Klasse; ``sprache`` ist die des Suchsatzes, nicht die des Videos.

    Kurzvideos sind hochkant, Erklaervideos quer. Eine fehlende Angabe zur Tonspur laesst das Video durch, darueber
    urteilt der Agent.
    """
    kuerzeste, laengste = SEKUNDEN[format]
    lage = v.breite < v.hoehe if format == REEL else v.breite > v.hoehe
    return (v.oeffentlich and lage and kuerzeste <= v.sekunden <= laengste
            and v.aufrufe is not None and v.aufrufe >= AUFRUFE_MIN[sprache]
            and (v.tonspur is None or v.tonspur.lower().split("-")[0] in TONSPUREN[format]))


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
        self.suchstaende: dict[str, Suchstand] = {}
        self.verschwunden: dict[str, list] = {}      # Marke -> je [Nummer, Zeitpunkt]
        self.laeufe: dict[str, Any] = {"begonnen_am": None, "beendet_am": None, "ja": {}, "gesucht": {},
                                       "suchaufrufe": {"tag": "", "zahl": 0}, "gesperrt_bis": None, "durchsucht": 0,
                                       "hinweise": [], "nicht_gesucht": None}

    def laden(self) -> None:
        """Liest die Datei; fehlt sie, beginnt eine leere Ablage. Eine beschaedigte kommt beiseite.

        Solange eine beiseitegelegte Datei daliegt und keine brauchbare, scheitert jedes Laden, auch nach einem
        Neustart. Sonst finge die Ablage still von vorn an und vergaebe Nummern ein zweites Mal. Neu anfangen heisst:
        die beiseitegelegten Dateien wegraeumen. Laesst sich eine beschaedigte Datei nicht beiseitelegen, bleibt sie
        liegen, die Ablage haelt ebenso an, und der naechste Aufruf versucht es erneut.

        Eine Datei der Fassung 1 wird umgestellt (``_umgestellt``), bevor die Fassung geprueft wird, und nie als
        beschaedigt beiseitegelegt: Sie kommt unveraendert als ``<datei>.fassung-1`` daneben (liegt dort schon etwas,
        bleibt es), dann ersetzt die Fassung 2 sie. Gelingt eines davon nicht, bleibt die alte Datei, wie sie war, und
        das Laden scheitert wie bei einer unlesbaren Datei.
        """
        self._gesperrt = True
        try:
            roh = self._datei.read_bytes()
        except FileNotFoundError:
            if any(self._datei.parent.glob(f"{self._datei.name}.beschaedigt-*")):
                raise AblageFehler(SATZ_BESCHAEDIGT) from None
            self._leeren()
        except OSError as fehler:
            raise AblageFehler(SATZ_NICHT_LESBAR) from fehler
        else:
            neu = _umgestellt(roh)
            try:
                inhalt = _lesen(neu or roh)
            except (ValueError, RecursionError) as fehler:      # RecursionError: zu tief verschachteltes JSON
                self._beiseitelegen()
                raise AblageFehler(SATZ_BESCHAEDIGT) from fehler
            if neu is not None:
                try:
                    self._umstellen(roh, neu)
                except OSError as fehler:
                    raise AblageFehler(SATZ_NICHT_LESBAR) from fehler
            self.funde, self.nummern, self.laeufe, self.suchstaende, self.verschwunden = inhalt
        self._gesperrt = False

    def _umstellen(self, alt: bytes, neu: bytes) -> None:
        sicherung = Path(f"{self._datei}.fassung-1")
        if not os.path.lexists(sicherung):          # auch eine Verknuepfung gilt als "dort liegt schon etwas"
            ersetzen(sicherung, alt, 0o600)
        ersetzen(self._datei, neu, 0o600)

    def _beiseitelegen(self) -> None:
        """Der Name traegt den Zeitpunkt der letzten Aenderung an der Datei (UTC)."""
        try:
            geaendert = datetime.fromtimestamp(self._datei.stat().st_mtime, UTC)
            os.replace(self._datei, f"{self._datei}.beschaedigt-{geaendert:%Y%m%d-%H%M%S}")
        except OSError as fehler:
            raise AblageFehler(SATZ_NICHT_BEISEITE) from fehler

    def speichern(self) -> None:
        if self._gesperrt:
            raise AblageFehler("Die Datenablage wurde nicht geladen, es wird nichts überschrieben.")
        ersetzen(self._datei, json.dumps(self.als_daten(), indent=1).encode(), 0o600)

    def als_daten(self) -> dict[str, Any]:
        return {"fassung": FASSUNG, "nummern": self.nummern, "laeufe": self.laeufe, "verschwunden": self.verschwunden,
                "suchstaende": {marke: asdict(s) for marke, s in self.suchstaende.items()},
                "funde": {marke: {k: asdict(f) for k, f in funde.items()} for marke, funde in self.funde.items()}}

    # Funde

    def nimm_auf(self, marke: str, videos: list[tuple[Video, str]], jetzt: datetime,
                 format: str = REEL) -> list[Fund]:
        """Legt je Paar aus Video und Suchsatz einen offenen Fund der Klasse ``format`` an und liefert die neuen.

        Kennungen, die diese Marke schon fuehrt, werden uebergangen, gleich in welchem Stand und welcher Klasse.
        """
        funde, zeit, neue = self.funde.setdefault(marke, {}), utc(jetzt), []
        for video, thema in videos:
            if video.id not in funde:
                fund = Fund(video=video, id=video.id, stand=OFFEN, gefunden_am=zeit, thema=thema, nummer=None, grund="",
                            abgerufen_am=zeit, ausgewaehlt_am=None, uebernommen_am=None, format=format)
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

    def offene_verwerfen(self, marke: str) -> None:
        """Nimmt der Marke alle noch nicht beurteilten Funde; ihre Kennungen bleiben bis zum Ablauf der Frist."""
        for fund in self.funde.get(marke, {}).values():
            if fund.stand == OFFEN:
                _nur_kennung(fund, WEGGEFALLEN)

    def aufraeumen(self, marke: str, jetzt: datetime) -> None:
        """Entfernt Abgelaufenes und laesst von den Vorschlaegen nur die zwanzig mit den hoechsten Nummern stehen.

        Die Frist zaehlt ab dem Finden, nach der Uebernahme ab dieser; Ausgewaehltes laeuft nicht ab. Vermerke zu
        verschwundenen Auswahlen fallen nach derselben Frist weg.
        """
        funde = self.funde.get(marke, {})
        for kennung, fund in list(funde.items()):
            seit = fund.uebernommen_am if fund.stand == UEBERNOMMEN else fund.gefunden_am
            if fund.stand != AUSGEWAEHLT and _abgelaufen(seit, jetzt):
                del funde[kennung]
        self.verschwunden[marke] = [v for v in self.verschwunden.get(marke, []) if not _abgelaufen(v[1], jetzt)]
        begonnen = self.laeufe["begonnen_am"]
        if begonnen and _abgelaufen(begonnen, jetzt):
            self.laeufe["ja"].pop(marke, None)       # auch Kanalkennungen sind Daten von YouTube
        vorschlaege = [f for f in funde.values() if f.stand == VORGESCHLAGEN]
        for fund in sorted(vorschlaege, key=lambda f: f.nummer, reverse=True)[VORSCHLAEGE_MAX:]:
            _nur_kennung(fund, WEGGEFALLEN)

    def auffrischen(self, videos: dict[str, Video], jetzt: datetime, unklar: Collection[str] = ()) -> None:
        """Neue Zahlen fuer alle Funde mit Video; was in ``videos`` fehlt oder nicht oeffentlich ist, faellt weg.

        Funde, deren Kennung in ``unklar`` steht, bleiben, wie sie sind. War der Fund ausgewaehlt oder uebernommen,
        bleibt ein Vermerk aus Nummer und Zeitpunkt.
        """
        for marke, funde in self.funde.items():
            for kennung, fund in list(funde.items()):
                if fund.video is None or kennung in unklar:
                    continue
                video = videos.get(kennung)
                if video is None or not video.oeffentlich:
                    if fund.stand in (AUSGEWAEHLT, UEBERNOMMEN):
                        self.verschwunden.setdefault(marke, []).append([fund.nummer, utc(jetzt)])
                    del funde[kennung]
                else:
                    fund.video, fund.abgerufen_am = video, utc(jetzt)

    # Laeufe und Suchaufrufe

    def suchstand(self, marke: str) -> Suchstand:
        return self.suchstaende.setdefault(marke, Suchstand())

    def sperren(self, bis: datetime) -> None:
        """Bis dahin nimmt der Dienst keine Auswahl an; ersetzt eine fruehere Sperre."""
        self.laeufe["gesperrt_bis"] = utc(bis)

    def gesperrt(self, jetzt: datetime) -> bool:
        bis = self.laeufe["gesperrt_bis"]
        return bis is not None and jetzt < zeitpunkt(bis)

    def lauf_beginnen(self, jetzt: datetime) -> None:
        """Ab hier zaehlen ``JA_MAX`` und "einer je Kanal" neu. Ob ein Lauf faellig ist, entscheidet der Dienst."""
        self.laeufe["begonnen_am"] = utc(jetzt)
        self.laeufe["ja"] = {}

    def lauf_beenden(self, jetzt: datetime) -> None:
        self.laeufe["beendet_am"] = utc(jetzt)

    def suchaufrufe_frei(self, jetzt: datetime) -> int:
        return max(0, SUCHAUFRUFE_MAX - self._suchaufrufe(jetzt))

    def zaehle_suche(self, marke: str, satz: Suchsatz, jetzt: datetime, format: str = REEL) -> None:
        """Ein Suchaufruf mehr fuer den Tag (beide Klassen zusammen), dazu "zuletzt gesucht" je Satz und Klasse."""
        self.laeufe["suchaufrufe"] = {"tag": _pazifiktag(jetzt), "zahl": self._suchaufrufe(jetzt) + 1}
        self.laeufe["gesucht"].setdefault(marke, {})[_satzname(satz, format)] = utc(jetzt)

    def aelteste_zuerst(self, marke_saetze: list[tuple[str, Suchsatz]],
                        format: str = REEL) -> list[tuple[str, Suchsatz]]:
        """Nie gesuchte Saetze zuerst, dann nach letztem Zeitpunkt in dieser Klasse; sonst bleibt die Reihenfolge."""
        gesucht = self.laeufe["gesucht"]
        return sorted(marke_saetze, key=lambda paar: gesucht.get(paar[0], {}).get(_satzname(paar[1], format), ""))

    def _suchaufrufe(self, jetzt: datetime) -> int:
        stand = self.laeufe["suchaufrufe"]
        return stand["zahl"] if stand["tag"] == _pazifiktag(jetzt) else 0


# --- Datei und Zeit ---------------------------------------------------------------------------------------------

def ersetzen(datei: Path, roh: bytes, rechte: int) -> None:
    """Schreibt ueber eine Temporaerdatei daneben; wer liest, sieht immer eine ganze Fassung.

    Die Temporaerdatei entsteht immer neu: Ein Rest von einem abgebrochenen Schreiben wird vorher entfernt, und liegt
    trotzdem etwas an der Stelle (auch eine Verknuepfung), scheitert das Oeffnen, statt dem Rest oder Ziel zu folgen.
    """
    neu = Path(f"{datei}.tmp")
    neu.unlink(missing_ok=True)                      # entfernt eine Verknuepfung selbst, nicht ihr Ziel
    neu_anlegen = os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with open(neu, "wb", opener=lambda pfad, art: os.open(pfad, art | neu_anlegen, rechte)) as ziel:
        ziel.write(roh)
        ziel.flush()
        os.fsync(ziel.fileno())                      # sonst kann nach einem Stromausfall eine leere Datei daliegen
    os.replace(neu, datei)


def utc(zeit: datetime) -> str:
    return zeit.astimezone(UTC).strftime(_ZEITFORM)


def zeitpunkt(text: str) -> datetime:
    return datetime.strptime(text, _ZEITFORM).replace(tzinfo=UTC)


# --- Hilfen ---------------------------------------------------------------------------------------------------

def _nur_kennung(fund: Fund, stand: str) -> None:
    """Behaelt Kennung, Stand und Funddatum, damit das Video bis zum Ablauf der Frist nicht wiederkommt."""
    fund.stand, fund.video, fund.nummer = stand, None, None
    fund.thema = fund.grund = fund.abgerufen_am = ""


def _satzname(satz: Suchsatz, format: str = REEL) -> str:
    return f"{VORSATZ_ERKLAER if format == ERKLAERVIDEO else ''}{satz.sprache}:{satz.satz}"


def _pazifiktag(zeit: datetime) -> str:
    return zeit.astimezone(PAZIFIK).date().isoformat()


def _abgelaufen(seit: str, jetzt: datetime) -> bool:
    return jetzt - zeitpunkt(seit) >= AUFBEWAHRUNG


def _umgestellt(roh: bytes) -> bytes | None:
    """Inhalt einer Datei der Fassung 1 als Fassung 2 (jeder Fund ``format: "reel"``), sonst ``None``.

    Geprueft wird hier nur die Fassung; ob die Form stimmt, prueft ``_lesen`` danach wie bei jeder Datei. Die Saetze der
    Kurzvideos behalten ihre Schluessel, also bleibt der Rest der Datei, wie er ist.
    """
    try:
        daten = json.loads(roh)
    except (ValueError, RecursionError):
        return None
    if not isinstance(daten, dict) or type(daten.get("fassung")) is not int or daten["fassung"] != 1:
        return None
    funde = daten.get("funde")
    for je_marke in funde.values() if isinstance(funde, dict) else ():
        for fund in je_marke.values() if isinstance(je_marke, dict) else ():
            if isinstance(fund, dict):
                fund["format"] = REEL
    daten["fassung"] = FASSUNG
    return json.dumps(daten, indent=1).encode()


def _lesen(roh: bytes) -> tuple[dict[str, dict[str, Fund]], dict[str, int], dict[str, Any], dict[str, Suchstand],
                                dict[str, list]]:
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
    for feld in ("begonnen_am", "beendet_am", "gesperrt_bis"):
        _pruefe(feld in laeufe and isinstance(laeufe[feld], str | None), feld)
        if laeufe[feld] is not None:
            zeitpunkt(laeufe[feld])
    _pruefe(isinstance(laeufe.get("durchsucht"), int) and _texte(laeufe.get("hinweise")) and "nicht_gesucht" in laeufe
            and isinstance(laeufe["nicht_gesucht"], str | None), "Ergebnis")
    _pruefe(_zuordnung(daten.get("suchstaende"), dict), "suchstaende")
    suchstaende = {marke: _suchstand(s) for marke, s in daten["suchstaende"].items()}
    _pruefe(_zuordnung(daten.get("funde"), dict), "funde")
    funde = {marke: {k: _fund(k, f) for k, f in je_marke.items()} for marke, je_marke in daten["funde"].items()}
    verschwunden = daten.get("verschwunden", {})     # fehlt in Dateien aus der Zeit vor den Vermerken
    _pruefe(_zuordnung(verschwunden, list), "verschwunden")
    for vermerk in (v for vermerke in verschwunden.values() for v in vermerke):
        _pruefe(isinstance(vermerk, list) and [type(wert) for wert in vermerk] == [int, str], "Vermerk")
        zeitpunkt(vermerk[1])
    return funde, nummern, laeufe, suchstaende, verschwunden


def _suchstand(daten: object) -> Suchstand:
    stand = _aus(Suchstand, daten)
    if stand.letzte_suche is not None:
        zeitpunkt(stand.letzte_suche)
    _pruefe(_texte(stand.ausgelassen) and all(
        isinstance(paar, list) and [type(wert) for wert in paar] == [str, int] for paar in stand.saetze), "Suchsaetze")
    return stand


def _fund(kennung: str, daten: object) -> Fund:
    """Ein Fund; geprueft wird auch, was diese Ablage je Stand zum Rechnen braucht."""
    _pruefe(isinstance(daten, dict), "Fund")
    video = daten.get("video")
    fund = _aus(Fund, {**daten, "video": None if video is None else _aus(Video, video)})
    _pruefe(fund.id == kennung and fund.stand in STAENDE and fund.format in FORMATE, "Kennung, Stand oder Format")
    _pruefe(fund.stand != OFFEN or fund.video is not None, "Video")
    _pruefe(fund.stand != VORGESCHLAGEN or fund.nummer is not None, "Nummer")
    _pruefe(fund.stand != UEBERNOMMEN or fund.uebernommen_am is not None, "Uebernahme")
    for zeit in (fund.gefunden_am, fund.uebernommen_am):
        if zeit is not None:
            zeitpunkt(zeit)
    return fund


def _aus(klasse: type[_T], daten: object) -> _T:
    """Datensatz aus genau den Feldern der Klasse, jedes in seinem Typ."""
    felder = get_type_hints(klasse)
    _pruefe(isinstance(daten, dict) and daten.keys() == felder.keys()
            and all(isinstance(daten[name], typ) for name, typ in felder.items()), klasse.__name__)
    return klasse(**daten)


def _zuordnung(wert: object, typ: type) -> bool:
    return isinstance(wert, dict) and all(isinstance(w, typ) for w in wert.values())


def _texte(wert: object) -> bool:
    return isinstance(wert, list) and all(isinstance(w, str) for w in wert)


def _pruefe(gilt: bool, was: str) -> None:
    if not gilt:
        raise ValueError(f"{was} hat nicht die erwartete Form")

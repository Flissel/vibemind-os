"""Ein Lauf der Video-Regie: Arbeitsordner, Auftrag, Stand, Protokoll, Sperre und der naechste Schritt.

Der Ort kommt nur aus der Umgebungsvariable ``VIDEO_REGIE_ARBEIT``; es gibt keinen Vorgabepfad. Jeder Lauf ist genau
ein Ordner direkt darunter, sein Name ist die Kennung (``JJJJMMTT-HHMM-<4 hex>``). Darin:

- ``lauf.json``: der Auftrag, genau die Felder von ``Auftragsdaten``, ``vorlage`` nur, wenn es eine gibt. Schreibt der
  Betreiber (``Lauf.anlegen``), danach aendert ihn kein Programm. Die Marke, ``auch_entwurf``, ``stimme``, ``bildweg``,
  ``mischung``, ``credits``, ``fachquellen``, ``machart``, ``bestand``, ``steuerung`` und ``vorlage`` stehen nur hier.
- ``stand.json``: wie weit der Lauf ist (Felder siehe unten). Gelesen mit ``stand()``, geaendert nur mit
  ``aendern(fn)``.
- ``protokoll.jsonl``: eine Zeile je Ereignis, nur angehaengt.
- ``*.sperre``: Sperrdateien. Gesperrt ist, was das Betriebssystem sperrt, nie das Dasein der Datei; stirbt ein
  Prozess, ist seine Sperre frei, und die leere Datei bleibt liegen.

Geschrieben wird atomar (Nachbardatei ``*.teil``, dann ``os.replace``). Laesst sich eine Datei nicht lesen, ist das ein
``LaufFehler``, und sie bleibt, wie sie ist.

Felder des Stands, von Anfang an da (``_leerer_stand``):

- ``version``; ``halt``: ``None`` oder ``grund`` und ``satz``.
- ``konzept``, ``konzept_versuche`` (Ablehnungen), ``konzept_frei`` (der Betreiber hat es freigegeben); ``gliederung``,
  ``gliederung_versuche``.
- ``szenen``: je Szene ``nr``, ``stufe``, ``kurz``, ``bildart``, ``runde`` (1 nach einer Rueckgabe), ``versuche``,
  ``text``, ``bisher`` und ``wunsch`` (beim Nachbessern), ``clip``, ``bilder_gezeigt``.
- ``befunde``: einer je Runde; ``bilder_pruefer``: Nummern der Szenen, deren Bilder der Pruefer in dieser Sitzung sah.
- ``aufrufe``: verbrauchte Aufrufe je Konto, jede Rolle hat eins; ``video``: Datei, Dauer, ``probe`` des Videos.

Felder, die erst im Lauf dazukommen:

- ``trocken``: seit der ersten Sitzung, ob der Lauf mit Mustertexten faehrt.
- ``unlesbar``: unlesbare Abgaben in Folge; ``befund_versuche``: abgelehnte Befunde.
- ``konzept_gemeldet``: Der Betreiber hat gelesen, dass das Konzept wartet; erst dann gibt ``fortsetzen`` es frei.
- ``sitzung_offen``: die laufende Sitzung mit ``rolle``, ``vorher`` und ``datum`` (Budgetstand vor dem Start),
  ``max_turns``, ``heim``, ``pid`` und ``gestartet``. Steht es nach einem Absturz noch da, sind ihre Aufrufe noch nicht
  gezaehlt.
- ``vertont_von``: in einer Vertonung die Kennung des stummen Laufs.
- ``deckel_bis``: je Konto die Grenze der Aufrufe, die der Betreiber mit ``--deckel-plus`` gehoben hat.
- Nur in einem Lauf mit Fachquellen: ``aussagen``, die angenommene Aussagenliste (``aussagen.pruefen``);
  ``aussagen_versuche`` (Ablehnungen); ``aussagen_nur_luecken``, eine Liste ohne belegte Aussage, nur zum Nachlesen;
  ``sitzung_konto``, das Konto der letzten Sitzung, vor ihrem Start festgelegt: ``aussagen`` oder ihre Rolle. Das Konto
  ``aussagen`` steht ab der ersten Buchung in ``aufrufe``.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import secrets
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path, PurePath
from typing import Any, TypeVar

from spaces.marketing.claw import video_steuerung
from spaces.video.regie.skills.fachquelle import name_gueltig
from spaces.video.regie.skills.grenzen import ALLGEMEIN, MANDANT, NAME, ROLLE

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

T = TypeVar("T")

ARBEIT_VAR = "VIDEO_REGIE_ARBEIT"
AUFTRAG_DATEI = "lauf.json"
STAND_DATEI = "stand.json"
PROTOKOLL_DATEI = "protokoll.jsonl"
STAND_VERSION = 1
VERTONT_VON = "vertont_von"         # Feld im Stand: die Kennung des stummen Laufs

# Schritte eines Laufs, in dieser Reihenfolge (``Lauf.schritt``)
AUSSAGEN = "aussagen"               # nur mit Fachquellen
KONZEPT = "konzept"
HALT_KONZEPT = "halt_konzept"
GLIEDERUNG = "gliederung"
SZENEN = "szenen"
BAUEN = "bauen"
PRUEFUNG = "pruefung"
ZUSAMMENFUEGEN = "zusammenfuegen"
FERTIG = "fertig"

STIMMEN = ("stumm", "setup")
BILDWEGE = ("kein", "mcp")
MACHARTEN = ("folien", "bild")
DECKEL = {"regie": (16, 10), "pruefer": (4, 2)}     # Aufrufe je Lauf: fest und je Szene
# Aufrufe je Lauf fuer die Aussagenliste, auf einem eigenen Konto. Keine Rolle, darum nicht in ``DECKEL``
DECKEL_AUSSAGEN = 12
THEMA_MIN, THEMA_MAX = 3, 300
ZIELGRUPPE_MAX = 300
BESCHREIBUNG_MAX = 8000
FIRMA_MAX = 80
MINUTEN_MIN, MINUTEN_MAX = 3, 5
MINUTEN_BILD = (2, 4)               # im Bildfilm
CREDITS_MAX = 100
FACHQUELLEN_MAX = 10

TAKT_S = 0.05
# So lange gilt ein verweigerter Zugriff als kurze Ueberschneidung (nur Windows kennt sie). Der Rechner ist oft
# ausgelastet: 2 s reichten dann nicht immer, und ein Lauf darf nicht enden, weil ein anderer Prozess stand.json kurz
# offen haelt.
ZUGRIFF_S = 10.0
# So lange wartet eine Aenderung am Stand oder eine Protokollzeile auf die Sperre. Wer sie haelt, liest und ersetzt eine
# Datei, beides bis zu ZUGRIFF_S lang; mit weniger Geduld hielte ein Lauf an, obwohl der andere gleich fertig ist.
WARTEN_S = 30.0

BELEGT = "Dieser Lauf wird gerade bearbeitet."

_KENNUNG = re.compile(r"[0-9]{8}-[0-9]{4}-[0-9a-f]{4}")
_STEUERZEICHEN = ("Cc", "Cf", "Cs", "Zl", "Zp")
_ZEILENTRENNER = "\x85\u2028\u2029"      # trennen fuer ``str.splitlines``, JSON laesst sie aber unmaskiert stehen
_SPERRE_BELEGT = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)


class LaufFehler(ValueError):
    """Der Lauf geht so nicht weiter; der Text ist ein Satz fuer den Betreiber, ohne Pfade."""


class Abgelehnt(ValueError):
    """Eine Abgabe des Agenten gilt nicht; ``saetze`` sagt ihm, warum."""

    def __init__(self, saetze: str | Iterable[str]) -> None:
        self.saetze: list[str] = [saetze] if isinstance(saetze, str) else list(saetze)
        super().__init__(" ".join(self.saetze))


def deckel(rolle: str, szenen: int) -> int:
    """So viele Aufrufe darf eine Rolle im ganzen Lauf verbrauchen."""
    fest, je_szene = DECKEL[rolle]
    return fest + je_szene * szenen


def arbeit_wurzel() -> Path:
    """Der Ordner aller Laeufe aus der Umgebung, aufgeloest; fehlt er, ``LaufFehler``."""
    wert = os.environ.get(ARBEIT_VAR, "").strip()
    if wert:
        with contextlib.suppress(OSError, ValueError):
            pfad = Path(wert).resolve()
            if pfad.is_dir():
                return pfad
    raise LaufFehler(f"Kein Arbeitsordner: {ARBEIT_VAR} fehlt oder zeigt auf keinen Ordner.")


# --- Auftrag -------------------------------------------------------------------------------------------------------


def _fordern(bedingung: bool, satz: str) -> None:
    if not bedingung:
        raise LaufFehler(satz)


def _passt(muster: re.Pattern[str], wert: object) -> bool:
    return isinstance(wert, str) and muster.fullmatch(wert) is not None


def _einzeilig(text: str) -> bool:
    return not any(unicodedata.category(z) in _STEUERZEICHEN for z in text)


def _aufzaehlen(namen: tuple[str, ...]) -> str:
    return f"{', '.join(namen[:-1])} und {namen[-1]}"


@dataclass(frozen=True)
class Auftragsdaten:
    """Was der Betreiber bestellt: entweder ein fertiges Konzept (``konzept_pfad``) oder Thema, Zielgruppe und
    Minuten. ``mischung``: Szenen tragen Einschuebe; ``credits`` ist die Obergrenze fuer bezahlte Bilder und Clips, in
    den Einschueben oder im Bildfilm. ``fachquellen``: Namen der Dateien im Markenordner, aus denen allein das Video
    entsteht; nicht leer heisst gekennzeichnet. ``machart``: ``folien`` oder ``bild``, ein Film aus Bildern mit
    Einblendungen. Nur der Bildfilm hat ``bestand``, den Ordner mit seinen Bildern (mit ``credits`` freiwillig),
    ``steuerung``, Paare aus Feld und Wert, mit denen der Betreiber die Vorgaben der Marke fuer Ton und Aufbau
    uebersteuert, und mit ``credits`` auch ``vorlage``, den absoluten Pfad eines Bildes des Betreibers, dem die
    bestellten folgen. Ungueltige Angaben sind schon beim Erzeugen ein ``LaufFehler``."""

    mandant: str
    thema: str = ""
    beschreibung: str = ""
    zielgruppe: str = ""
    minuten: int | None = None
    konzept_pfad: str | None = None
    skill: str | None = None
    art: str | None = None
    foliensatz: str | None = None
    firma: str = ""
    auch_entwurf: bool = False
    stimme: str = "stumm"
    bildweg: str = "kein"
    halt_nach_konzept: bool = False
    mischung: bool = False
    credits: int = 0
    fachquellen: tuple[str, ...] = ()
    machart: str = "folien"
    bestand: str | None = None
    steuerung: tuple[tuple[str, str], ...] = ()
    vorlage: str | None = None

    def __post_init__(self) -> None:
        _fordern(_passt(MANDANT, self.mandant), "Die Marke des Laufs ist keine gültige Kennung.")
        for wert, name in ((self.thema, "Das Thema"), (self.beschreibung, "Die Beschreibung"),
                           (self.zielgruppe, "Die Zielgruppe"), (self.firma, "Die Firma")):
            _fordern(isinstance(wert, str), f"{name} muss ein Text sein.")
        # Vor den uebrigen Regeln: Minuten, Mischung und Credits haengen an der Machart, und ihr Satz sagt mehr
        self._machart_pruefen()
        if self.konzept_pfad is None:
            self._auftrag_pruefen()
        else:
            _fordern(isinstance(self.konzept_pfad, str) and bool(self.konzept_pfad.strip())
                     and _einzeilig(self.konzept_pfad), "Die Angabe der Konzeptdatei ist nicht gültig.")
            _fordern(not self.thema and not self.zielgruppe and self.minuten is None,
                     "Entweder ein fertiges Konzept oder Thema, Zielgruppe und Minuten, nicht beides.")
        _fordern(len(self.beschreibung) <= BESCHREIBUNG_MAX,
                 f"Die Beschreibung ist länger als {BESCHREIBUNG_MAX} Zeichen.")
        _fordern(len(self.firma) <= FIRMA_MAX and _einzeilig(self.firma),
                 f"Die Firma darf höchstens {FIRMA_MAX} Zeichen und keine Steuerzeichen haben.")
        _fordern(self.skill is None or _passt(NAME, self.skill), "Der Skill ist kein gültiger Name.")
        _fordern(self.foliensatz is None or _passt(NAME, self.foliensatz), "Der Foliensatz ist kein gültiger Name.")
        _fordern(self.art is None or _passt(ROLLE, self.art), "Die Art ist keine gültige Kennung.")
        _fordern(self.stimme in STIMMEN, "Die Stimme muss stumm oder setup sein.")
        _fordern(self.bildweg in BILDWEGE, "Der Bildweg muss kein oder mcp sein.")
        _fordern(isinstance(self.auch_entwurf, bool) and isinstance(self.halt_nach_konzept, bool),
                 "Die Schalter für Entwurf und Halt nach dem Konzept müssen wahr oder falsch sein.")
        _fordern(isinstance(self.mischung, bool), "Der Schalter für die Mischung muss wahr oder falsch sein.")
        _fordern(type(self.credits) is int and 0 <= self.credits <= CREDITS_MAX,
                 f"Die Obergrenze der Credits ist eine ganze Zahl von 0 bis {CREDITS_MAX}.")
        _fordern(self.mischung or self.machart == "bild" or self.credits == 0,
                 "Credits gibt es nur mit Bildern und Clips, nicht nur mit Folien.")
        self._fachquellen_pruefen()

    def _machart_pruefen(self) -> None:
        """Ob es Bestand und Vorlage gibt und ob sie taugen, sagt erst ``vorbereiten``. Ob ``credits`` eine erlaubte
        Zahl ist, prueft danach ``__post_init__``; hier zaehlt nur, ob es 0 ist."""
        _fordern(self.machart in MACHARTEN, "Die Machart muss folien oder bild sein.")
        self._steuerung_pruefen()
        if self.machart == "folien":
            _fordern(self.bestand is None, "Einen Bestand gibt es nur im Bildfilm.")
            _fordern(not self.steuerung, "Eine Steuerung gibt es nur im Bildfilm.")
            _fordern(self.vorlage is None, "Eine Vorlage gibt es nur im Bildfilm.")
            return
        _fordern(self.konzept_pfad is None,
                 "Ein Bildfilm entsteht aus Thema, Zielgruppe und Minuten, nicht aus einem fertigen Konzept.")
        _fordern(not self.mischung, "Ein Bildfilm hat keine Einschübe, die Mischung gibt es nur im Folienfilm.")
        _fordern(self.bildweg != "mcp", "Im Bildfilm sieht der Prüfer keine Bilder, der Bildweg muss kein sein.")
        _fordern(self.foliensatz is None,
                 "Ein Bildfilm hat keine Folien, einen Foliensatz gibt es nur im Folienfilm.")
        _fordern(self.bestand is not None or self.credits != 0,
                 "Ein Bildfilm braucht --bestand oder --credits über 0.")
        _fordern(self.vorlage is None or self.credits != 0,
                 "Eine Vorlage gibt es nur mit --credits über 0, ohne bestellt der Bildfilm nichts.")
        for wert, name in ((self.bestand, "des Bestands"), (self.vorlage, "der Vorlage")):
            _fordern(wert is None or isinstance(wert, str) and bool(wert.strip()) and _einzeilig(wert),
                     f"Die Angabe {name} ist nicht gültig.")

    def _steuerung_pruefen(self) -> None:
        _fordern(isinstance(self.steuerung, (list, tuple))
                 and all(isinstance(paar, (list, tuple)) and len(paar) == 2
                         and all(isinstance(teil, str) and _einzeilig(teil) for teil in paar)
                         for paar in self.steuerung),
                 "Die Steuerung muss eine Liste aus Feld und Wert sein.")
        paare = tuple((feld, wert) for feld, wert in self.steuerung)
        object.__setattr__(self, "steuerung", paare)        # aus JSON kommt eine Liste von Listen
        for nr, (feld, wert) in enumerate(paare):
            erlaubt = video_steuerung.WERTE.get(feld)
            if erlaubt is None:
                raise LaufFehler(f"Das Steuerungsfeld „{feld}“ gibt es nicht, erlaubt sind "
                                 f"{_aufzaehlen(video_steuerung.SCHLUESSEL)}.")
            _fordern(wert in erlaubt,
                     f"Das Steuerungsfeld {feld} hat keinen gültigen Wert, erlaubt sind {_aufzaehlen(erlaubt)}.")
            _fordern(feld not in dict(paare[:nr]), f"Das Steuerungsfeld {feld} steht doppelt im Auftrag.")

    def _fachquellen_pruefen(self) -> None:
        """Nur Form und Zahl; ob es die Dateien gibt und ob sie geprueft sind, sagt erst ``vorbereiten``."""
        _fordern(isinstance(self.fachquellen, (list, tuple)), "Die Fachquellen müssen eine Liste sein.")
        namen = tuple(self.fachquellen)
        object.__setattr__(self, "fachquellen", namen)      # aus JSON und vom Befehl kommt eine Liste
        if not namen:
            return
        _fordern(self.mandant != ALLGEMEIN,
                 f"Fachquellen gehören zu einer Marke, mit {ALLGEMEIN} gibt es keine.")
        _fordern(self.konzept_pfad is None,
                 "Fachquellen gehen nicht mit einem fertigen Konzept, es wäre eine zweite, ungeprüfte Quelle.")
        _fordern(len(namen) <= FACHQUELLEN_MAX,
                 f"Der Auftrag nennt {len(namen)} Fachquellen, erlaubt sind höchstens {FACHQUELLEN_MAX}.")
        for nr, name in enumerate(namen, 1):
            _fordern(name_gueltig(name), f"Die Fachquelle Nr. {nr} im Auftrag hat keinen gültigen Namen, erwartet "
                                         "wird Fachquellen/<datei>.md oder .txt.")
            _fordern(name not in namen[:nr - 1], f"Die Fachquelle {name} steht doppelt im Auftrag.")

    def _auftrag_pruefen(self) -> None:
        _fordern(len(self.thema.strip()) >= THEMA_MIN and len(self.thema) <= THEMA_MAX,
                 f"Ohne fertiges Konzept braucht der Lauf ein Thema mit {THEMA_MIN} bis {THEMA_MAX} Zeichen.")
        _fordern(bool(self.zielgruppe.strip()) and len(self.zielgruppe) <= ZIELGRUPPE_MAX,
                 f"Ohne fertiges Konzept braucht der Lauf eine Zielgruppe mit 1 bis {ZIELGRUPPE_MAX} Zeichen.")
        von, bis = MINUTEN_BILD if self.machart == "bild" else (MINUTEN_MIN, MINUTEN_MAX)
        _fordern(isinstance(self.minuten, int) and not isinstance(self.minuten, bool) and von <= self.minuten <= bis,
                 f"Ohne fertiges Konzept braucht der Lauf ganze Minuten von {von} bis {bis}.")


def kann_bestellen(daten: Auftragsdaten) -> bool:
    """Darf ein Lauf mit diesem Auftrag Bilder oder Clips bezahlen? Bezahlt wird trotzdem nur mit ``--mit-kosten``."""
    return daten.credits > 0 and (daten.mischung or daten.machart == "bild")


# --- Dateien -------------------------------------------------------------------------------------------------------


def _bei_zugriff_wiederholen(fn: Callable[[], T]) -> T:
    """Unter Windows scheitert ``os.replace``, solange ein anderer Prozess die Datei gerade liest, und Lesen,
    waehrend sie ersetzt wird. Das dauert nur Augenblicke, also noch einmal versuchen."""
    frist = time.monotonic() + ZUGRIFF_S
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() >= frist:
                raise
            time.sleep(TAKT_S)


def _keine_konstante(konstante: str) -> float:
    raise ValueError(f"{konstante} ist in JSON nicht erlaubt")


def _json_text(daten: dict, einzug: int | None = None) -> str:
    try:
        return json.dumps(daten, ensure_ascii=False, indent=einzug, allow_nan=False)
    except (TypeError, ValueError) as ausnahme:
        raise LaufFehler("Die Daten des Laufs lassen sich nicht speichern.") from ausnahme


def _bytes(text: str) -> bytes:
    """UTF-8; ein halbes Zeichenpaar (kommt in Modelltext vor) wird zu ``\\udXXX``, in JSON dieselbe Angabe."""
    return text.encode("utf-8", "backslashreplace")


ABHILFE_DATEI = ("Schließ Programme, die sie offen halten, oder stell sie aus einer Sicherung wieder her. Geht beides "
                 "nicht, leg einen neuen Lauf an.")


def _json_lesen(datei: Path) -> dict | None:
    """Das Objekt aus ``datei`` oder ``None``, wenn sie fehlt; alles andere ist ``LaufFehler``."""
    try:
        roh = _bei_zugriff_wiederholen(datei.read_bytes)
        daten = json.loads(roh.decode("utf-8-sig"), parse_constant=_keine_konstante)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as ausnahme:
        raise LaufFehler(f"{datei.name} ist nicht lesbar. {ABHILFE_DATEI}") from ausnahme
    if not isinstance(daten, dict):
        raise LaufFehler(f"{datei.name} ist nicht lesbar. {ABHILFE_DATEI}")
    return daten


def _json_schreiben(datei: Path, daten: dict) -> None:
    """Atomar: Nachbardatei im selben Ordner, dann ``os.replace``. Scheitert etwas, bleibt die alte Datei."""
    inhalt = _bytes(_json_text(daten, 2) + "\n")
    teil: str | None = None
    try:
        griff, teil = tempfile.mkstemp(dir=datei.parent, prefix=f".{datei.name}.", suffix=".teil")
        with os.fdopen(griff, "wb") as strom:
            strom.write(inhalt)
            strom.flush()
            os.fsync(strom.fileno())
        quelle = teil
        _bei_zugriff_wiederholen(lambda: os.replace(quelle, datei))
        teil = None
    except OSError as ausnahme:
        raise LaufFehler(f"{datei.name} ließ sich nicht schreiben.") from ausnahme
    finally:
        if teil is not None:
            with contextlib.suppress(OSError):
                os.unlink(teil)


# --- Sperre --------------------------------------------------------------------------------------------------------


def _sperren(griff: int) -> bool:
    """Ein Versuch; ``False``, wenn ein anderer die Sperre haelt."""
    try:
        if sys.platform == "win32":
            os.lseek(griff, 0, os.SEEK_SET)      # gesperrt wird das erste Byte, auch wenn die Datei leer ist
            msvcrt.locking(griff, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(griff, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as ausnahme:
        if ausnahme.errno in _SPERRE_BELEGT:
            return False
        raise
    return True


def _entsperren(griff: int) -> None:
    if sys.platform == "win32":
        os.lseek(griff, 0, os.SEEK_SET)
        msvcrt.locking(griff, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(griff, fcntl.LOCK_UN)


@contextlib.contextmanager
def sperre(pfad: Path, satz: str = BELEGT, *, warten_s: float = 0.0) -> Iterator[None]:
    """Haelt die Sperre des Betriebssystems auf ``pfad``. Ist sie nach ``warten_s`` Sekunden noch belegt (Vorgabe: ein
    Versuch), ``LaufFehler(satz)``. Nicht verschachtelbar: Auch derselbe Prozess bekommt sie kein zweites Mal."""
    try:
        griff = os.open(pfad, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as ausnahme:
        raise LaufFehler("Die Sperre des Laufs ließ sich nicht setzen.") from ausnahme
    try:
        frist = time.monotonic() + warten_s
        try:
            while not _sperren(griff):
                if time.monotonic() >= frist:
                    raise LaufFehler(satz)
                time.sleep(TAKT_S)
        except OSError as ausnahme:
            raise LaufFehler("Die Sperre des Laufs ließ sich nicht setzen.") from ausnahme
        try:
            yield
        finally:
            with contextlib.suppress(OSError):   # das Schliessen gibt sie ohnehin frei
                _entsperren(griff)
    finally:
        os.close(griff)


# --- Lauf ----------------------------------------------------------------------------------------------------------


def _leerer_stand() -> dict:
    return {"version": STAND_VERSION, "halt": None, "konzept": None, "konzept_versuche": 0, "konzept_frei": False,
            "gliederung": None, "gliederung_versuche": 0, "szenen": [], "befunde": [], "bilder_pruefer": [],
            "aufrufe": {"regie": 0, "pruefer": 0}, "video": None}


def _stand_gueltig(daten: dict) -> bool:
    """Version, alle Felder und die Listen, durch die jeder Schritt geht: ``befunde`` und Szenen mit ganzer ``nr``."""
    return (daten.get("version") == STAND_VERSION and set(_leerer_stand()) <= set(daten)
            and isinstance(daten["befunde"], list) and isinstance(daten["szenen"], list)
            and all(isinstance(szene, dict) and type(szene.get("nr")) is int for szene in daten["szenen"]))


@dataclass(frozen=True)
class Lauf:
    """Ein Lauf auf der Platte. Das Objekt haelt nur Ort und Auftrag; der Stand wird jedes Mal frisch gelesen, weil
    Ablaufprogramm und Werkzeug-Server in zwei Prozessen daran arbeiten."""

    ordner: Path
    kennung: str
    daten: Auftragsdaten

    @classmethod
    def anlegen(cls, daten: Auftragsdaten, *, jetzt: Callable[[], datetime] = datetime.now) -> Lauf:
        """Neuer Ordner mit leerem Stand. ``lauf.json`` kommt zuletzt: Ohne sie ist ein Ordner kein Lauf."""
        wurzel = arbeit_wurzel()
        zeit = f"{jetzt():%Y%m%d-%H%M}"
        while True:
            ordner = wurzel / f"{zeit}-{secrets.token_hex(2)}"
            try:
                ordner.mkdir()
                break
            except FileExistsError:
                continue
            except OSError as ausnahme:
                raise LaufFehler("Der Ordner des Laufs ließ sich nicht anlegen.") from ausnahme
        _json_schreiben(ordner / STAND_DATEI, _leerer_stand())
        auftrag = asdict(daten)
        if daten.vorlage is None:           # so bleibt lauf.json ohne Vorlage, wie sie vor diesem Feld war
            del auftrag["vorlage"]
        _json_schreiben(ordner / AUFTRAG_DATEI, auftrag)
        return cls(ordner, ordner.name, daten)

    @classmethod
    def laden(cls, ordner: Path) -> Lauf:
        """Nur ein echter Ordner direkt unter ``arbeit_wurzel()`` mit gueltiger ``lauf.json``."""
        wurzel = arbeit_wurzel()
        try:
            echt = Path(ordner).resolve()
            vorhanden = echt.is_dir()
        except (OSError, ValueError) as ausnahme:
            raise LaufFehler("Diesen Lauf gibt es nicht.") from ausnahme
        if not vorhanden or echt.parent != wurzel or not _KENNUNG.fullmatch(echt.name):
            raise LaufFehler("Diesen Lauf gibt es nicht.")
        roh = _json_lesen(_im_ordner(echt, (AUFTRAG_DATEI,)))
        if roh is None:
            raise LaufFehler("Diesen Lauf gibt es nicht.")
        if not set(roh) <= {feld.name for feld in fields(Auftragsdaten)}:
            raise LaufFehler(f"{AUFTRAG_DATEI} enthält eine unbekannte Angabe.")
        if "mandant" not in roh:
            raise LaufFehler(f"{AUFTRAG_DATEI} nennt keine Marke.")
        return cls(echt, echt.name, Auftragsdaten(**roh))

    def pfad(self, *teile: str) -> Path:
        """Pfad im Ordner des Laufs, Verknuepfungen aufgeloest; fuehrt er hinaus, ``LaufFehler``."""
        return _im_ordner(self.ordner, teile)

    def lesen_json(self, name: str) -> dict | None:
        """Das Objekt aus einer Datei des Laufs, ``None``, wenn sie fehlt."""
        return _json_lesen(self.pfad(name))

    def schreiben_json(self, name: str, daten: dict) -> None:
        """Schreibt eine Datei des Laufs atomar; ihr Ordner muss da sein. Fuer den Stand gibt es ``aendern``."""
        _json_schreiben(self.pfad(name), daten)

    def stand(self) -> dict:
        daten = self.lesen_json(STAND_DATEI)
        if daten is None or not _stand_gueltig(daten):
            raise LaufFehler(f"{STAND_DATEI} ist nicht lesbar. {ABHILFE_DATEI}")
        return daten

    def aendern(self, fn: Callable[[dict], T]) -> T:
        """Liest den Stand, ruft ``fn(stand)`` und schreibt ihn, alles unter einer Sperre. Wirft ``fn``, bleibt die
        Datei unveraendert. ``fn`` darf selbst nicht ``aendern`` oder ``halten`` rufen (die Sperre ist belegt)."""
        with sperre(self.pfad("stand.sperre"), warten_s=WARTEN_S):
            stand = self.stand()
            ergebnis = fn(stand)
            self.schreiben_json(STAND_DATEI, stand)
        return ergebnis

    def protokoll(self, art: str, **felder: Any) -> None:
        """Haengt eine Zeile an: ``zeit``, ``art`` und die Felder. Zeilenumbrueche in Werten bleiben maskiert,
        und ein Feld ``zeit`` faellt weg: Die Zeit setzt nur dieses Programm."""
        zeit = datetime.now().astimezone().isoformat(timespec="seconds")
        zeile = _json_text({"zeit": zeit, "art": art} | felder | {"zeit": zeit})
        for zeichen in _ZEILENTRENNER:
            zeile = zeile.replace(zeichen, f"\\u{ord(zeichen):04x}")
        with sperre(self.pfad("protokoll.sperre"), warten_s=WARTEN_S):
            try:
                with self.pfad(PROTOKOLL_DATEI).open("ab") as strom:
                    strom.write(_bytes(zeile + "\n"))
            except OSError as ausnahme:
                raise LaufFehler("Das Protokoll des Laufs ließ sich nicht schreiben.") from ausnahme

    def halten(self, grund: str, satz: str) -> None:
        """Haelt den Lauf an und vermerkt es im Protokoll. Ist er schon angehalten, gilt der erste Grund weiter."""
        def setzen(stand: dict) -> bool:
            if stand["halt"] is not None:
                return False
            stand["halt"] = {"grund": grund, "satz": satz}
            return True

        if self.aendern(setzen):
            self.protokoll("halt", grund=grund, satz=satz)

    def schritt(self) -> str:
        """Was als Naechstes dran ist; der erste Treffer gilt. Ein Halt aendert daran nichts, er steht im Stand."""
        stand = self.stand()
        szenen = stand["szenen"]
        if self.daten.fachquellen and stand.get("aussagen") is None:
            return AUSSAGEN
        if stand["konzept"] is None:
            return KONZEPT
        if self.daten.halt_nach_konzept and self.daten.konzept_pfad is None and not stand["konzept_frei"]:
            return HALT_KONZEPT
        if stand["gliederung"] is None:
            return GLIEDERUNG
        if not szenen or any(szene["text"] is None for szene in szenen):
            return SZENEN
        if any(szene["clip"] is None for szene in szenen):
            return BAUEN
        faellig = 2 if any(szene["runde"] == 1 for szene in szenen) else 1
        if len(stand["befunde"]) < faellig:
            return PRUEFUNG
        if stand["video"] is None:
            return ZUSAMMENFUEGEN
        return FERTIG


def _im_ordner(ordner: Path, teile: Iterable[str]) -> Path:
    satz = "Der Pfad liegt nicht im Ordner des Laufs."
    ziel = ordner
    for teil in teile:
        # ``:`` waere unter Windows ein Laufwerk oder ein versteckter Datenstrom einer Datei; am Nullzeichen schneidet
        # ``resolve`` den Pfad still ab
        if PurePath(teil).anchor or ".." in PurePath(teil).parts or ":" in teil or "\0" in teil:
            raise LaufFehler(satz)
        ziel = ziel / teil
    try:
        ziel = ziel.resolve()
    except (OSError, ValueError) as ausnahme:
        raise LaufFehler(satz) from ausnahme
    if not ziel.is_relative_to(ordner):
        raise LaufFehler(satz)
    return ziel

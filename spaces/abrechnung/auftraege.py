"""Anschluss der Abrechnung an Auftraege (pm-claw) und das Nachholen der Weitergabe (Teil D).

Ein unterschriebener Vertrag zu einem Angebot an ein Projekt wird pm-claw gemeldet, ueber das Werkzeug
`vertrag_melden` von pm-mcp mit der Rolle `abrechnung`. Der Speicher haelt nur den Ausgang fest
(`vertrag_weitergegeben` oder den Endstand `vertrag_weitergabe_abgelehnt`); hier steht, wer meldet,
wann es nochmal versucht wird und welcher Fehler wozu fuehrt:

- `PmAuftraege` spricht pm-claw ueber einen `PmZugang` aus Teil B (`PmLeser`). Es liest dazu die
  Steuernummer aus K4 fuer den Vorschlag der Rechnungsdaten (Entscheidung 4).
- `weitergeben` ist der Weg fuer den Knopf: Es meldet und wirft jeden Fehler von Auftraege weiter.
- `weitergabe_versuchen` ist der Weg nach dem Vertrag und fuer den Nachholer: Es wirft nie wegen
  Auftraege oder einer gestoerten Ablage und sagt nur, wie es steht.
- `nachholen` versucht jeden offenen Vertrag einer Organisation, `nachholen_alle` tut das fuer jede
  Organisation des Speichers (`Speicher.organisationen`) fuer sich, und `Nachholer` ruft das alle
  `NACHHOLEN_S` Sekunden in einem eigenen Faden.

Nur die Ablehnung wegen einer anderen Angebotsnummer (`"grund": "andere_nummer"`) ist ein Endstand
(Entscheidung 16); jede andere Ablehnung und jeder Ausfall laesst die Weitergabe offen. Im Log steht
nie ein Text von pm-claw, nur der Name der Ausnahme.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Literal, Protocol

from spaces.abrechnung.modell import Angebot, Urheber, Vertrag
from spaces.abrechnung.quellen import PM_GESTOERT, PmNichtErreichbar, PmZugang
from spaces.abrechnung.speicher import (
    STEUERNUMMER_MAX,
    WEITERGABE_ABGELEHNT,
    WEITERGABE_GRUND_MAX,
    WEITERGABE_NICHT_NOETIG,
    Gesperrt,
    Gestoert,
    Speicher,
)

Weitergabe = Literal["erledigt", "offen", "abgelehnt", "nicht_noetig"]

NACHHOLER = Urheber("Weitergabe (Dienst)", "agent", "dienst:weitergabe")
NACHHOLEN_S = 300
ERSTER_LAUF_S = 60
# Der Grund am Vertrag, wenn pm-claw die andere Nummer ohne brauchbaren Text meldet. Der Speicher
# verlangt 1 bis 300 haltbare Zeichen; ohne Ersatz endete die Ablehnung als Fehler statt als Endstand.
ERSATZGRUND = "pm-claw hat die Weitergabe abgelehnt (andere Angebotsnummer)."

# Was K4 tragen muss, damit die Abrechnung es vorschlaegt: dieselbe Regel wie K3 in Teil B.
_K4_GILT = frozenset({"beantwortet", "bestaetigt"})
_STOP_S = 5.0                   # so lange wartet `stop` hoechstens auf einen laufenden Schritt

_log = logging.getLogger("abrechnung.auftraege")


class AuftraegeNichtErreichbar(Exception):
    """pm-claw ist nicht erreichbar oder hat keine brauchbare Antwort geliefert. Die Weitergabe bleibt offen."""

    def __init__(self, text: str = PM_GESTOERT) -> None:
        super().__init__(text)


class AuftraegeAbgelehnt(Exception):
    """pm-claw hat die Meldung abgelehnt. `str()` ist der `fehler`-Text von pm-claw, auf
    `WEITERGABE_GRUND_MAX` Zeichen gekuerzt."""

    def __init__(self, text: str) -> None:
        super().__init__(text[:WEITERGABE_GRUND_MAX])


class AuftraegeAndereNummer(AuftraegeAbgelehnt):
    """Das Projekt hat in pm-claw schon den Vertrag zu einer anderen Angebotsnummer (Entscheidung 16)."""


class Auftraege(Protocol):
    def steuernummer(self, slug: str) -> str:
        """Die Steuernummer aus K4 des Projekts, oder `""`. Wirft nie."""
        ...

    def vertrag_melden(self, slug: str, angebotsnummer: str) -> None:
        """Meldet den Vertrag. Wirft `AuftraegeNichtErreichbar` oder `AuftraegeAbgelehnt` (auch
        `AuftraegeAndereNummer`)."""
        ...


def _haltbar(text: str) -> bool:
    """Ohne NUL-Zeichen und ohne halbes Ersatzzeichen: so haelt Postgres den Text."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in text


class PmAuftraege:
    """`Auftraege` ueber pm-mcp. Beide Methoden rufen `pm.werkzeug`; der Zugang ist derselbe wie fuer die
    Lesewege aus Teil B."""

    def __init__(self, pm: PmZugang) -> None:
        self._pm = pm

    def __repr__(self) -> str:
        return "PmAuftraege()"

    def steuernummer(self, slug: str) -> str:
        """K4 ueber `feld_lesen`, nur beantwortet oder bestaetigt, getrimmt und hoechstens
        `STEUERNUMMER_MAX` Zeichen. Alles andere, auch ein Ausfall oder ein Fehler von pm-claw, ist `""`."""
        try:
            antwort = self._pm.werkzeug("feld_lesen", {"slug": slug, "feld_ids": "K4"})
        except PmNichtErreichbar:
            return ""
        except Exception as fehler:                 # noqa: BLE001  (wirft nie; ein Vorschlag ist nur ein Vorschlag)
            _log.warning("Steuernummer aus Auftraege nicht gelesen (%s)", type(fehler).__name__)
            return ""
        felder = antwort.get("felder") if isinstance(antwort, dict) and "fehler" not in antwort else None
        if not isinstance(felder, list):
            return ""
        for feld in felder:
            if not isinstance(feld, dict) or feld.get("feld_id") != "K4":
                continue
            wert = feld.get("antwort")
            if feld.get("status") not in _K4_GILT or not isinstance(wert, str):
                return ""
            wert = wert.strip()
            return wert if 0 < len(wert) <= STEUERNUMMER_MAX and _haltbar(wert) else ""
        return ""

    def vertrag_melden(self, slug: str, angebotsnummer: str) -> None:
        """`{"gemeldet": true}` ist Erfolg. `{"fehler": t, "grund": "andere_nummer"}` wird zu
        `AuftraegeAndereNummer(t)`, jedes andere `{"fehler": t}` zu `AuftraegeAbgelehnt(t)`. Ein Ausfall und
        eine Antwort ohne `gemeldet` werden zu `AuftraegeNichtErreichbar`."""
        try:
            antwort = self._pm.werkzeug("vertrag_melden", {"slug": slug, "angebotsnummer": angebotsnummer})
        except PmNichtErreichbar:
            raise AuftraegeNichtErreichbar() from None
        if not isinstance(antwort, dict):
            raise AuftraegeNichtErreichbar()
        if "fehler" in antwort:
            text = antwort["fehler"] if isinstance(antwort["fehler"], str) else ""
            if antwort.get("grund") == "andere_nummer":
                raise AuftraegeAndereNummer(text)
            raise AuftraegeAbgelehnt(text)
        if antwort.get("gemeldet") is not True:
            raise AuftraegeNichtErreichbar()


# --- Weitergabe ------------------------------------------------------------------------------------

def weitergabe_stand(v: Vertrag, a: Angebot) -> Weitergabe:
    """Wie die Weitergabe eines Vertrags steht; `a` ist sein Angebot."""
    if v.weitergegeben_am is not None:
        return "erledigt"
    if v.weitergabe_abgelehnt_am is not None:
        return "abgelehnt"
    if not a.projekt_ref:
        return "nicht_noetig"
    return "offen"


def _grund(fehler: AuftraegeAndereNummer) -> str:
    """Der Grund fuer den Speicher: der Text von pm-claw, oder der Ersatz, wenn er leer oder nicht haltbar ist."""
    text = str(fehler)
    return text if text.strip() and _haltbar(text) else ERSATZGRUND


def _nicht_vor_unterschrift(v: Vertrag, jetzt: datetime) -> datetime:
    """`jetzt`, aber nie vor der Unterschrift. Der Speicher hebt den Zeitpunkt am Vertrag ebenso, der Verlauf
    traegt aber das `jetzt` des Aufrufs; gehoben uebergeben tragen beide denselben. Ohne Zeitzone bleibt
    `jetzt`, wie es ist: Das ist ein Fehler des Aufrufers, den der Speicher meldet."""
    if jetzt.tzinfo is None or jetzt.utcoffset() is None:
        return jetzt
    return max(jetzt, v.unterschrieben_am)


PAARUNG_FALSCH = "Angebot und Vertrag gehören nicht zusammen."


def _gehoeren_zusammen(v: Vertrag, a: Angebot) -> bool:
    """`a` ist das Angebot des Vertrags. Sonst gingen Nummer und Projekt eines fremden Angebots an pm-claw,
    und der Vertrag stuende als weitergegeben da."""
    return a.id == v.angebot_id


def weitergeben(speicher: Speicher, auftraege: Auftraege, org: str, v: Vertrag, a: Angebot, urheber: Urheber,
                jetzt: datetime) -> Vertrag:
    """Meldet den Vertrag an Auftraege und haelt die gelungene Weitergabe im Speicher fest; gibt den
    Vertrag zurueck. Ein schon weitergegebener kommt ohne Aufruf zurueck. Ohne Projekt `Gesperrt` mit
    `WEITERGABE_NICHT_NOETIG`, schon abgelehnt `Gesperrt` mit `WEITERGABE_ABGELEHNT`, je ohne Aufruf.

    Wirft die Fehler von Auftraege weiter. Bei `AuftraegeAndereNummer` haelt es vorher den Endstand
    `abgelehnt` im Speicher fest (Grund: der Text von pm-claw, ohne brauchbaren Text `ERSATZGRUND`).

    Der Zeitpunkt geht gehoben an den Speicher: nie vor `v.unterschrieben_am`, damit Vertrag und Verlauf
    denselben tragen, auch wenn die Uhr des Aufrufers nachgeht.

    Zuerst prueft es, dass `a` das Angebot des Vertrags ist; sonst `ValueError` mit `PAARUNG_FALSCH`, ein
    Fehler des Aufrufers (wie im Speicher), ohne Aufruf und ohne zu schreiben."""
    if not _gehoeren_zusammen(v, a):
        raise ValueError(PAARUNG_FALSCH)
    stand = weitergabe_stand(v, a)
    if stand == "erledigt":
        return v
    if stand == "abgelehnt":
        raise Gesperrt(WEITERGABE_ABGELEHNT)
    if stand == "nicht_noetig":
        raise Gesperrt(WEITERGABE_NICHT_NOETIG)
    zeit = _nicht_vor_unterschrift(v, jetzt)
    try:
        auftraege.vertrag_melden(a.projekt_ref, a.nummer or "")
    except AuftraegeAndereNummer as fehler:
        speicher.vertrag_weitergabe_abgelehnt(org, v.id, _grund(fehler), urheber, zeit)
        raise
    return speicher.vertrag_weitergegeben(org, v.id, urheber, zeit)


_offen_geloggt: set[tuple[str, str]] = set()
_offen_schloss = threading.Lock()


def _offen_loggen(org: str, v: Vertrag, grund: str) -> None:
    """Eine Zeile je Vertrag und Prozess, nur mit der Kennung des Vertrags und einem festen Grund (dem Namen
    der Ausnahme), nie mit einem Text der Gegenstelle, einer Nummer oder einem Projekt."""
    with _offen_schloss:
        if (org, v.id) in _offen_geloggt:
            return
        _offen_geloggt.add((org, v.id))
    _log.warning("Weitergabe an Auftraege offen: Vertrag %s (%s)", v.id, grund)


def weitergabe_versuchen(speicher: Speicher, auftraege: Auftraege | None, org: str, v: Vertrag, a: Angebot,
                         urheber: Urheber, jetzt: datetime) -> Weitergabe:
    """Versucht die Weitergabe, wenn sie offen ist, und sagt, wie sie danach steht. Wirft nie wegen
    Auftraege oder einer gestoerten Ablage: `AuftraegeAndereNummer` ergibt den Endstand `"abgelehnt"`
    (im Speicher festgehalten), jeder andere Fehler laesst sie `"offen"` und steht einmal im Log. Ohne
    `auftraege` (nicht eingerichtet) bleibt sie offen, ohne Logzeile.

    Ist `a` nicht das Angebot des Vertrags, wird nichts gemeldet und nichts geschrieben: `"offen"` und
    einmal eine Logzeile. Es wirft hier nicht, weil der Aufruf nach dem Vertrag kommt und dessen Antwort
    nie aendern darf (Entscheidung 6); `weitergeben` (der Knopf) wirft dafuer `ValueError`."""
    if not _gehoeren_zusammen(v, a):
        _offen_loggen(org, v, "Angebot gehoert nicht zum Vertrag")
        return "offen"
    stand = weitergabe_stand(v, a)
    if stand != "offen" or auftraege is None:
        return stand
    try:
        return weitergabe_stand(weitergeben(speicher, auftraege, org, v, a, urheber, jetzt), a)
    except AuftraegeAndereNummer:
        return "abgelehnt"
    except Gesperrt as fehler:
        if str(fehler) == WEITERGABE_ABGELEHNT:     # ein anderer hat zugleich den Endstand eingetragen
            return "abgelehnt"
        raise
    except (AuftraegeAbgelehnt, AuftraegeNichtErreichbar, Gestoert) as fehler:
        _offen_loggen(org, v, type(fehler).__name__)
        return "offen"


def nachholen(speicher: Speicher, auftraege: Auftraege | None, org: str, jetzt: datetime) -> tuple[int, int]:
    """Versucht jeden offenen Vertrag der Organisation, mit dem Urheber `NACHHOLER`. Ohne `auftraege` (nicht
    eingerichtet) wird nichts gemeldet; offene Vertraege zaehlen als offen. Gibt zurueck, wie viele
    dabei weitergegeben wurden und wie viele offen bleiben. Abgelehnte werden nie versucht und nicht
    gezaehlt, ebenso einer, den pm-claw jetzt wegen der anderen Nummer ablehnt.

    Wirft die Weitergabe eines Vertrags etwas, das `weitergabe_versuchen` nicht abfaengt (etwa eine belegte
    Sperre oder einen Fehler im Dienst), steht das mit dem Typnamen im Log, ohne Inhalt; der Vertrag zaehlt
    als offen, und der Lauf geht mit dem naechsten weiter. Nur ein Fehler beim Lesen der Listen geht an den
    Aufrufer."""
    angebote = {a.id: a for a in speicher.angebote(org)}
    erledigt = offen = 0
    for v in reversed(speicher.vertraege(org)):            # aelteste zuerst
        a = angebote.get(v.angebot_id)
        if a is None or weitergabe_stand(v, a) != "offen":
            continue
        try:
            stand = weitergabe_versuchen(speicher, auftraege, org, v, a, NACHHOLER, jetzt)
        except Exception as fehler:                 # noqa: BLE001  (ein Vertrag haelt den Lauf nicht auf)
            _log.warning("Nachholen: Vertrag %s uebersprungen (%s)", v.id, type(fehler).__name__)
            offen += 1
            continue
        if stand == "erledigt":
            erledigt += 1
        elif stand == "offen":
            offen += 1
    return erledigt, offen


def nachholen_alle(speicher: Speicher, auftraege: Auftraege, jetzt: datetime,
                   heim: str) -> dict[str, tuple[int, int]]:
    """`nachholen` fuer jede Organisation aus `speicher.organisationen()`, jede fuer sich: Ein Lauf liest und
    schreibt nur die Angebote und Vertraege seiner Organisation. pm-claw gehoert bis Welle 1c nur der
    Heim-Marke `heim`: Fuer jede andere Organisation gilt Auftraege als nicht eingerichtet, sie meldet nichts,
    und ihre offenen Vertraege zaehlen als offen. Gibt je Organisation zurueck, was `nachholen` sagt.

    Scheitert eine Organisation (etwa beim Lesen ihrer Listen), steht das mit ihrem Kurznamen und dem Typnamen
    im Log, ohne Inhalt; sie fehlt im Ergebnis, und die naechste laeuft. Nur ein Fehler beim Lesen der
    Organisationen selbst geht an den Aufrufer."""
    ergebnis: dict[str, tuple[int, int]] = {}
    for org in speicher.organisationen():
        try:
            ergebnis[org] = nachholen(speicher, auftraege if org == heim else None, org, jetzt)
        except Exception as fehler:                 # noqa: BLE001  (eine Organisation haelt die anderen nicht auf)
            _log.warning("Nachholen: Organisation %s uebersprungen (%s)", org, type(fehler).__name__)
    return ergebnis


# --- Nachholer -------------------------------------------------------------------------------------

_LAUF = threading.Lock()       # je Prozess hoechstens ein Lauf zugleich, gleich wie viele Nachholer


class Nachholer:
    """Ruft `schritt` in einem Daemon-Faden: zuerst nach `erster_s` Sekunden, dann alle `intervall_s`.
    Laeuft im Prozess schon ein Schritt (auch eines anderen Nachholers), faellt dieser Takt aus. Eine
    Ausnahme im Schritt steht mit ihrem Typnamen im Log, der naechste Takt laeuft trotzdem. Nach `stop`
    beginnt kein Schritt mehr; ein Nachholer laesst sich einmal starten."""

    def __init__(self, schritt: Callable[[], object], intervall_s: float = NACHHOLEN_S,
                 erster_s: float = ERSTER_LAUF_S) -> None:
        self._schritt = schritt
        self._intervall_s = intervall_s
        self._erster_s = erster_s
        self._halt = threading.Event()
        self._faden: threading.Thread | None = None

    def start(self) -> None:
        if self._faden is not None:
            return
        self._faden = threading.Thread(target=self._laufen, name="weitergabe-nachholer", daemon=True)
        self._faden.start()

    def stop(self) -> None:
        self._halt.set()
        if self._faden is not None and self._faden is not threading.current_thread():
            self._faden.join(_STOP_S)

    def _laufen(self) -> None:
        warten = self._erster_s
        while not self._halt.wait(warten):
            self._takt()
            warten = self._intervall_s

    def _takt(self) -> None:
        if not _LAUF.acquire(blocking=False):
            _log.debug("Nachholer: ein Lauf ist noch nicht fertig, dieser Takt faellt aus")
            return
        try:
            self._schritt()
        except Exception as fehler:                 # noqa: BLE001  (der naechste Takt soll laufen)
            _log.warning("Nachholer: Lauf gescheitert (%s)", type(fehler).__name__)
        finally:
            _LAUF.release()

"""Der zweite Ausführer: ein fremdes Programm, das eine Desktop-Aufgabe anstelle der Schleife fährt.

``nach_aufgabenstart`` (``desktop_schleife``) startet jede Aufgabe. ``fahrer`` sagt, womit:

- ``VIBEMIND_DESKTOP_AUSFUEHRER``: ``schleife`` (Vorgabe) oder ``zweiter``. Ein Auftrag an die Leitstelle kann es
  für sich anders wünschen, eine getippte Aufgabe nicht.
- ``VIBEMIND_DESKTOP_ZWEITER_URL``: die Adresse seines Starters auf diesem Rechner, vorgesehen ist
  ``http://127.0.0.1:8183``, aus einem Container ``http://host.docker.internal:8183``.
- ``VIBEMIND_SPRACHE_SCHLUESSEL`` oder ``..._FILE``: der gemeinsame Schlüssel mit dem Starter (``desktop_sprache``).

Keiner springt für den anderen ein: Kann der gewählte nicht, endet die Aufgabe mit Grund.

**Nie zwei an der Maus.** Es gibt höchstens eine Fahrt. Ihr Platz wird erst frei, wenn der Faden des fremden
Programms wirklich zu Ende ist, auch wenn die Aufgabe längst als ``reagiert_nicht`` geschlossen wurde. Endete er mit
einem Fehler, muss dazu auch ein ``stoppen`` ohne Fehler zurückgekehrt sein: Sonst arbeitet das Programm vielleicht
noch. So lange startet weder er noch die Schleife etwas Neues (``haengt``), und die Nachwache ruft ``stoppen`` immer
wieder, nie zwei zugleich. Das gilt nur in diesem Prozess.

**Trockenlauf.** Ob echte Klicks an sind, weiß allein der Werkzeug-Dienst. Wie die Schleife liest die Fahrt es aus
dem Aufgabenbuch (``trocken``); steht dort nicht klar "nein", gilt es als Trockenlauf. Ein Ausführer mit
``nimmt_trocken`` erfährt es beim Start.

**Fremder Text.** Was das Programm meldet und antwortet, wird gekürzt und von Steuerzeichen befreit. Es landet in der
Spur und im Ergebnis, nie im Log. Aus seiner Antwort zählt, ob ``zustand`` genau "fertig" ist, sonst sein Grund, wenn
er in ``GRUENDE_DES_ZWEITEN`` steht, und die Zahl seiner Schritte. Auch ein Fehler kann so einen Grund tragen.

Hinter ``ZweiterAusfuehrer`` steht bei zulässiger Adresse der Starter am PC (``desktop_freefall``). Was dabei gilt:

- Die Sperrliste (Kennwortmanager, Bank, private Fenster) prüft der Starter nur vor dem Start, für die Fenster der
  Ziel-App. Der Vertrag je Schritt gilt für ein fremdes Programm NICHT: Es klickt, was es will.
- ``auftrag`` darf erst zurückkehren, wenn das Programm die Maus wirklich losgelassen hat. Wirft es, wird angehalten.
- ``stoppen`` muss auch dann ohne Fehler zurückkehren, wenn das Programm gar nicht mehr läuft, etwa weil es jemand von
  Hand beendet hat. Sonst bleibt der Platz belegt.
- Esc und Tasten, die ein fremdes Programm sendet, sieht auch der Tastenfaden des Sprachdienstes: Zwei Esc in 0,6 s
  zählen dort als Stopp.
- Ob Trockenlauf ist, steht mit dem Start fest. Wer echte Klicks unterwegs ausschaltet, hält einen echten Lauf an, sobald
  der Werkzeug-Dienst "aus" meldet, also nach dessen Neustart. Wer sie einschaltet, ändert an einem Trockenlauf nichts.
- Startet das Gehirn neu, weiß es nichts mehr von einer Fahrt. Der Starter beendet sie, wenn ihn niemand mehr nach
  dem Stand fragt; bis dahin sagt ``bereit``, dass er beschäftigt ist, und ein Stopp fragt ihn selbst (``rest_anhalten``).
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Protocol

from . import frist
from .desktop_bericht import grund_satz
from .desktop_klicks import ID_MUSTER, ordner
from .desktop_schleife import ZEITGRENZE_SEKUNDEN, FreigabeAusstehend, WerkzeugFehler

logger = logging.getLogger(__name__)

SCHALTER = "VIBEMIND_DESKTOP_AUSFUEHRER"      # schleife (Vorgabe) | zweiter
ADRESSE = "VIBEMIND_DESKTOP_ZWEITER_URL"
SCHLEIFE, ZWEITER = "schleife", "zweiter"
AUSFUEHRER = (SCHLEIFE, ZWEITER)

TAKT_S = 0.5               # so oft sieht der Wächter nach
BUCH_TAKT_S = 5.0          # so oft fragt er den Werkzeug-Dienst nach Buch und Schalter
BUCH_ZEIT_S = 5.0          # so lange wartet er dabei auf die Antwort
HALT_WARTET_S = 5.0        # so lange darf das Programm nach dem Anhalten noch brauchen
NACHWACHT_S = 2.0          # so oft versucht es die Nachwache danach noch einmal
MAX_ERGEBNIS_ZEICHEN = 500                    # wie im Aufgabenbuch
MAX_MELDUNG_ZEICHEN = 200
MAX_SPUR_ZEILEN = 40       # gezählt wird weiter

# Nur diese Gründe darf das Programm selbst nennen, jeder andere wird ``zweiter_gescheitert``: Der Bericht und der
# Messrahmen (``spaces/desktop/probeaufgaben/rahmen.py``) schließen aus dem Grund, was geschehen ist.
GRUENDE_DES_ZWEITEN = frozenset({
    "keine_ziel_app", "braucht_bestaetigung", "ziel_app_startet_nicht", "ziel_app_nicht_offen", "fenster_gesperrt",
    "zweiter_beschaeftigt", "zweiter_nicht_eingerichtet", "zweiter_unvollstaendig", "zweiter_port_belegt",
    "zweiter_abo_nicht_erreichbar", "zweiter_nicht_erreichbar", "zweiter_schluessel", "zweiter_aufruf_falsch",
    "zweiter_anderer_laeuft", "zweiter_abgebrochen", "budget_erschoepft", "zeitgrenze", "gestoppt", "not_aus",
})

FREMDE_PORTS = (8765, 8766)
_URL = re.compile(r"http://(127\.0\.0\.1|localhost|\[::1\]|host\.docker\.internal)(?::([0-9]{1,5}))?(?:/[\w./~-]*)?",
                  re.IGNORECASE | re.ASCII)


class Ausfuehrer(Protocol):
    name: str
    # True nur, wenn er im Trockenlauf nichts anfasst. Dass es einer ist, sagt ihm ``fuehre`` nur, wenn er dazu
    # ``nimmt_trocken = True`` trägt (darf fehlen); dann bekommt es zusätzlich ``trocken: bool``.
    kann_trocken: bool
    # ``meldungen_sind_schritte = False`` (darf fehlen): Ohne ``schritte`` in der Antwort ist die Zahl dann 0.

    def bereit(self) -> Optional[str]:
        """None heißt bereit, sonst ein Grund-Code mit Satz in ``desktop_bericht``. Antwortet in wenigen Sekunden."""

    def fuehre(self, auftrag: str, *, melden: Callable[[str], None], halt: threading.Event) -> dict:
        """Fährt den Auftrag zu Ende: ``{"zustand", "ergebnis", "grund"?, "schritte"?}``. Kehrt erst zurück, wenn die
        Maus frei ist."""

    def stoppen(self) -> None:
        """Sofort anhalten. Aus jedem Faden, auch mehrfach und auch, wenn nichts mehr läuft."""


# --- Der zweite ----------------------------------------------------------------------------


class ZweiterAusfuehrer:
    """Das fremde Programm. ``verbindung`` ist die Stelle dafür: ``auftrag(text, melden, halt) -> dict``, ``stopp()``
    und, wenn es das gibt, ``bereit()``. Trägt sie ``kann_trocken = True``, bekommt ``auftrag`` dazu ``trocken=``."""

    name = ZWEITER
    meldungen_sind_schritte = False               # Sein Starter meldet nur, dass der Lauf noch lebt.

    def __init__(self, adresse: Optional[str], *, verbindung: Any = None, zeit_s: float = 2.0) -> None:
        self._adresse = (adresse or "").strip()
        self._verbindung, self._zeit_s = verbindung, zeit_s
        # Einmal gelesen: Wer als trockenlauffähig geprüft wurde, bekommt ``trocken`` dann auch.
        self.kann_trocken = self.nimmt_trocken = getattr(verbindung, "kann_trocken", None) is True

    def bereit(self) -> Optional[str]:
        if not self._adresse:
            return "zweiter_nicht_eingerichtet"
        ziel = _ziel(self._adresse)
        if ziel is None:
            return "zweiter_adresse_unzulaessig"
        if not _erreichbar(ziel, self._zeit_s):
            return "zweiter_nicht_erreichbar"
        if self._verbindung is None:
            return "zweiter_anbindung_fehlt"
        fragen = getattr(self._verbindung, "bereit", None)
        grund = None if fragen is None else fragen()
        return None if grund is None else _erlaubter_grund(grund)

    def fuehre(self, auftrag: str, *, melden: Callable[[str], None], halt: threading.Event,
               trocken: bool = True) -> dict:
        mehr = {"trocken": trocken} if self.nimmt_trocken else {}
        return self._verbindung.auftrag(auftrag, melden, halt, **mehr)

    def stoppen(self) -> None:
        if self._verbindung is not None:
            self._verbindung.stopp()


def _erlaubter_grund(angabe: Any) -> str:
    """Der Grund, den das Programm nennt, wenn es ihn nennen darf."""
    return angabe if isinstance(angabe, str) and angabe in GRUENDE_DES_ZWEITEN else "zweiter_gescheitert"


def _ziel(adresse: str) -> Optional[tuple[str, int]]:
    """Host und Port, nur auf diesem Rechner; ``None`` heißt unzulässig."""
    treffer = _URL.fullmatch(adresse)
    if treffer is None:
        return None
    host, port = treffer[1].lower().strip("[]"), int(treffer[2] or 80)
    if not 1 <= port <= 65535 or port in FREMDE_PORTS:
        return None
    # "localhost" probiert unter Windows zuerst ::1, und das allein kostet die 2 s.
    return "127.0.0.1" if host == "localhost" else host, port


def _erreichbar(ziel: tuple[str, int], zeit_s: float) -> bool:
    """Nimmt dort jemand einen TCP-Anschluss an? Im eigenen Faden: Für die Namensauflösung gilt keine Zeitgrenze."""
    da = threading.Event()

    def verbinden() -> None:
        try:
            with socket.create_connection(ziel, timeout=zeit_s):
                da.set()
        except Exception:  # noqa: BLE001 - jeder Fehler heißt: nicht erreichbar
            pass

    faden = threading.Thread(target=verbinden, name="desktop-zweiter-probe", daemon=True)
    faden.start()
    faden.join(zeit_s)
    return da.is_set()


# --- Die Wahl ------------------------------------------------------------------------------


def gewaehlt(wunsch: Optional[str] = None, umgebung: Optional[Mapping[str, str]] = None) -> str:
    """Wunsch vor Schalter vor Vorgabe. Ein unbekannter Wert kommt zurück, wie er ist."""
    if wunsch is not None:
        return wunsch
    werte = os.environ if umgebung is None else umgebung
    return (werte.get(SCHALTER) or "").strip().lower() or SCHLEIFE


def fahrer(wunsch: Optional[str] = None, umgebung: Optional[Mapping[str, str]] = None) -> Optional[Callable]:
    """Womit ``nach_aufgabenstart`` fährt; ``None`` ist die heutige Schleife."""
    wahl = gewaehlt(wunsch, umgebung)
    if wahl == SCHLEIFE:
        return None
    if wahl == ZWEITER:
        adresse = (os.environ if umgebung is None else umgebung).get(ADRESSE)
        ziel = _ziel((adresse or "").strip())
        if ziel is None:
            return fremd_fahren(ZweiterAusfuehrer(adresse))       # sagt, warum er nicht fährt
        return fremd_fahren(ZweiterAusfuehrer(adresse, verbindung=_anschluss(ziel, umgebung)))
    return _niemand_fahren


def _anschluss(ziel: tuple[str, int], umgebung: Optional[Mapping[str, str]] = None) -> Any:
    from . import desktop_sprache
    from .desktop_freefall import StarterAnschluss  # erst hier: Das Modul braucht dieses
    return StarterAnschluss(ziel, schluessel=lambda: desktop_sprache._schluessel(umgebung))


def rest_anhalten() -> Optional[bool]:
    """Hält einen Lauf an, von dem dieses Gehirn nichts weiß, etwa nach seinem Neustart. Wirft nie.

    ``True`` nur, wenn der Starter es bestätigt, ``None``, wenn es keinen gibt oder dort nichts läuft.
    """
    ziel = _ziel((os.environ.get(ADRESSE) or "").strip())
    if ziel is None or _niemand_da(ziel):
        return None
    with _REST_SPERRE:                            # Zwei in derselben Sekunde trügen dasselbe Zeichen; es gilt einmal.
        return _anschluss(ziel).rest_anhalten()


def _niemand_da(ziel: tuple[str, int]) -> bool:
    """Ob auf diesem Port sicher keiner hört. Nur unter Windows: Dort dauert schon das Abweisen 2 s, Binden nicht."""
    if os.name != "nt" or ziel[0] not in ("127.0.0.1", "::1"):
        return False
    try:
        with socket.socket(socket.AF_INET6 if ":" in ziel[0] else socket.AF_INET) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(ziel)
        return True
    except OSError:
        return False


def _niemand_fahren(task_id: str, auftrag: str, *, werkzeug: Callable[[str, dict], Any], **_: Any) -> dict[str, Any]:
    """Der Schalter nennt keinen bekannten Ausführer: Aufgabe schließen, statt einen zu raten."""
    grund = "ausfuehrer_unbekannt"
    return _abschliessen(werkzeug, task_id, "fehlgeschlagen", grund, grund_satz(grund))


def _abschliessen(werkzeug: Callable[[str, dict], Any], task_id: str, zustand: str, grund: str, text: str, *,
                  ausfuehrer: Optional[str] = None, aufrufe: int = 0, trocken: Optional[bool] = None,
                  schon_beendet: bool = False) -> dict[str, Any]:
    """Schließt das Buch und liefert dieselben Schlüssel wie ``fuehre_aufgabe``, dazu ``ausfuehrer``.

    ``aufrufe`` sind hier die Schritte des Programms, denn es schreibt nicht ins Buch (``_schritte``).
    """
    for versuch in range(0 if schon_beendet else 3):
        try:
            werkzeug("desktop_task_finish",
                     {"task_id": task_id, "state": zustand, "result": text[:MAX_ERGEBNIS_ZEICHEN]})
        except (WerkzeugFehler, FreigabeAusstehend) as fehler:
            if "aufgabenbuch_unlesbar" in str(fehler) and versuch < 2:
                time.sleep(0.1)  # Ein Stopp schreibt gerade dieselbe Datei; Windows lässt nur einen.
                continue
        break  # geschlossen, oder etwa inzwischen von außen beendet: Der Stand im Buch gilt.
    return {"task_id": task_id, "zustand": zustand, "grund": grund, "ergebnis": text, "agentenlaeufe": 0,
            "aufrufe": aufrufe, "trocken": trocken, "geplant": [], "ausfuehrer": ausfuehrer}


# --- Die eine Fahrt ------------------------------------------------------------------------


@dataclass(eq=False)
class _Fahrt:
    task_id: str
    ausfuehrer: Ausfuehrer
    halt: threading.Event = field(default_factory=threading.Event)
    begleitet: bool = True                        # ``fremd_fahren`` ist noch dabei
    faden: Optional[threading.Thread] = None      # erst gesetzt, wenn das Programm wirklich fährt
    zurueck: bool = False                         # ``fuehre`` ist ohne Fehler zurückgekehrt
    stopper: Optional[threading.Thread] = None
    stopp_ok: bool = False                        # das letzte ``stoppen`` ist ohne Fehler zurückgekehrt
    stopp_gemeldet: bool = False                  # ein Fehler daraus steht nur einmal im Log
    meldungen: int = 0
    antwort: Any = None


_SPERRE = threading.Lock()
_REST_SPERRE = threading.Lock()
_FAHRT: Optional[_Fahrt] = None


def _lebt(faden: Optional[threading.Thread]) -> bool:
    return faden is not None and faden.is_alive()


def _arbeitet(fahrt: _Fahrt) -> bool:
    """Kann das Programm die Maus noch haben? Solange sein Faden lebt, und nach einem Fehler, bis es angehalten ist."""
    return fahrt.faden is not None and (_lebt(fahrt.faden) or not (fahrt.zurueck or fahrt.stopp_ok))


def _jetzige() -> Optional[_Fahrt]:
    """Die Fahrt, die den Platz an der Maus hat. Nur unter der Sperre rufen."""
    return _FAHRT if _FAHRT is not None and (_FAHRT.begleitet or _arbeitet(_FAHRT)) else None


def haelt_maus() -> Optional[str]:
    """Kennung der Aufgabe, deren fremder Ausführer die Maus hat, auch wenn sie im Buch schon zu ist."""
    with _SPERRE:
        fahrt = _jetzige()
        return None if fahrt is None else fahrt.task_id


def haengt() -> bool:
    """Hat ein fremder Ausführer die Maus noch? Dann darf niemand sonst beginnen."""
    return haelt_maus() is not None


def reagiert_nicht() -> bool:
    """Wurde ein fremdes Programm angehalten und arbeitet womöglich trotzdem weiter?"""
    with _SPERRE:
        fahrt = _jetzige()
        return fahrt is not None and fahrt.halt.is_set() and _arbeitet(fahrt)


def halt_setzen(task_id: str) -> bool:
    """Hält die Fahrt dieser Aufgabe an, ohne auf sie zu warten. True, wenn ein fremder Ausführer fuhr."""
    with _SPERRE:
        fahrt = _jetzige()
        if fahrt is None or fahrt.task_id != task_id:
            return False
        fahrt.halt.set()                          # unter der Sperre: Danach beginnt ihr Faden nicht mehr
        _stoppen(fahrt)
        return True


def steht(task_id: str) -> bool:
    """Hält noch einmal an und wartet kurz. True, wenn für diese Aufgabe kein fremdes Programm mehr arbeitet."""
    halt_setzen(task_id)
    with _SPERRE:
        fahrt = _jetzige()
    if fahrt is None or fahrt.task_id != task_id or fahrt.faden is None:
        return True
    frist_ende = time.monotonic() + HALT_WARTET_S
    fahrt.faden.join(HALT_WARTET_S)
    return _steht_bis(fahrt, frist_ende)


def _steht_bis(fahrt: _Fahrt, frist_ende: float) -> bool:
    """Wartet das laufende ``stoppen`` ab. True, wenn das Programm nicht mehr arbeitet.

    Ein anderer Faden kann jederzeit das nächste beginnen: ``stopp_ok`` ist dann wieder offen, und eingetragen ist
    der neue Faden kurz, bevor er läuft. Darum sieht nur nach, wer die Sperre hat.
    """
    while True:
        with _SPERRE:
            stopper = fahrt.stopper
            laeuft = _lebt(stopper)               # zuerst: Ist er zu Ende, steht sein ``stopp_ok`` schon fest
            if not _arbeitet(fahrt):
                return True
        rest = frist_ende - time.monotonic()
        if rest <= 0 or not laeuft:
            return False
        stopper.join(rest)


def _stoppen(fahrt: _Fahrt) -> None:
    """Ruft ``stoppen`` im eigenen Faden, denn auch das kann hängen. Nur unter der Sperre rufen."""
    if fahrt.faden is None or _lebt(fahrt.stopper):
        return
    fahrt.stopp_ok = False

    def rufen() -> None:
        try:
            fahrt.ausfuehrer.stoppen()
            fahrt.stopp_ok = True
        except Exception as fehler:  # noqa: BLE001 - ``_arbeitet`` sieht es
            if not fahrt.stopp_gemeldet:
                fahrt.stopp_gemeldet = True
                logger.warning("[desktop] %s: stoppen: %s", fahrt.task_id, type(fehler).__name__)

    fahrt.stopper = threading.Thread(target=rufen, name=f"desktop-stoppen-{fahrt.task_id}", daemon=True)
    fahrt.stopper.start()


def _nachwachen(fahrt: _Fahrt) -> None:
    """Hält ein Programm weiter an, das beim Ende seiner Aufgabe noch arbeitete, bis es steht."""
    while True:
        if _lebt(fahrt.faden):
            fahrt.faden.join(NACHWACHT_S)
        else:
            time.sleep(NACHWACHT_S)
        with _SPERRE:
            if not _arbeitet(fahrt):
                return
            _stoppen(fahrt)


def _sauber(text: Any, hoechstens: int) -> str:
    """Fremder Text in einer Zeile, ohne Steuer- und Richtungszeichen."""
    if not isinstance(text, str):
        return ""
    zeichen = (z if unicodedata.category(z)[0] not in "CZ" else " " for z in text[:hoechstens * 4])
    return " ".join("".join(zeichen).split())[:hoechstens]


def _schritte(fahrt: _Fahrt) -> int:
    """Die Schritte, die das Programm in seiner Antwort nennt, sonst die Zahl seiner Meldungen, wenn es welche sind."""
    genannt = fahrt.antwort.get("schritte") if isinstance(fahrt.antwort, Mapping) else None
    if type(genannt) is int and genannt >= 0:
        return genannt
    return 0 if getattr(fahrt.ausfuehrer, "meldungen_sind_schritte", None) is False else fahrt.meldungen


def _buch_aus_datei(task_id: str) -> Optional[dict[str, Any]]:
    """Der Eintrag aus dem Ordner des Aufgabenbuchs; ``None``, wenn er von hier nicht lesbar ist."""
    try:
        pfad = ordner()
        if pfad is None or not ID_MUSTER.fullmatch(task_id):
            return None
        buch = json.loads((pfad / f"{task_id}.json").read_text(encoding="utf-8"))
        return {**buch, "not_aus": (pfad / "STOP").exists()} if isinstance(buch, dict) else None
    except (OSError, ValueError):
        return None


# Warum eine Fahrt endet: Zustand, Grund, Text und ob das Buch schon zu ist.
_Ende = tuple[str, str, str, bool]
_GESTOPPT: _Ende = ("abgebrochen", "gestoppt", "Vom Betreiber angehalten.", False)


def _ende_im_buch(stand: Any) -> Optional[_Ende]:
    if not isinstance(stand, Mapping):
        grund = "aufgabenbuch_nicht_lesbar"
        return "fehlgeschlagen", grund, grund_satz(grund), False
    if stand.get("zustand") != "laeuft":
        return (str(stand.get("zustand") or "unbekannt"), "von_aussen_beendet",
                "Die Aufgabe wurde außerhalb des zweiten Ausführers beendet.", True)
    if stand.get("not_aus") is True:
        return "abgebrochen", "not_aus", "Angehalten über die Datei STOP.", False
    return None


class _Waechter:
    """Sagt, ob eine Fahrt enden muss: Halt, Not-Aus, geschlossenes Buch, ausgeschaltete Klicks oder Zeitgrenze."""

    def __init__(self, fahrt: _Fahrt, werkzeug: Callable[[str, dict], Any], uhr: Callable[[], float]) -> None:
        self._fahrt, self._werkzeug, self._uhr = fahrt, werkzeug, uhr
        self._beginn, self._naechste_frage, self._ohne_stand = uhr(), 0.0, 0
        self.echt = False                         # im Buch steht klar, dass wirklich geklickt wird
        self._klicks_aus, self._frager = False, None

    def klicks_aus(self, stand: Any) -> Optional[_Ende]:
        """Nur ein klares Nein des Werkzeug-Dienstes zählt. Ein älterer nennt den Schalter nicht."""
        if self.echt and isinstance(stand, Mapping) and stand.get("ausfuehren") is False:
            self._klicks_aus = True
        if not self._klicks_aus:
            return None
        grund = "klicks_ausgeschaltet"
        return "abgebrochen", grund, grund_satz(grund), False

    def _nach_dem_schalter_fragen(self) -> None:
        """Im eigenen Faden, nie zwei zugleich: Im Buch steht der Schalter nicht, und der Dienst kann hängen."""
        if not self.echt or _lebt(self._frager) or time.monotonic() < self._naechste_frage:
            return

        def fragen() -> None:
            try:
                self.klicks_aus(self._werkzeug("desktop_task_status", {"task_id": self._fahrt.task_id}))
            except Exception:  # noqa: BLE001 - keine Auskunft ist kein Nein, die nächste Frage kommt
                pass

        self._naechste_frage = time.monotonic() + BUCH_TAKT_S
        self._frager = threading.Thread(target=fragen, name=f"desktop-schalter-{self._fahrt.task_id}", daemon=True)
        self._frager.start()

    def ende(self) -> Optional[_Ende]:
        if self._fahrt.halt.is_set():
            return _GESTOPPT
        stand: Any = _buch_aus_datei(self._fahrt.task_id)
        if stand is not None:
            self._nach_dem_schalter_fragen()
        if stand is not None or time.monotonic() >= self._naechste_frage:
            if stand is None:
                # Mit Frist: Ein Dienst, der hängt, darf weder Halt noch Zeitgrenze aufhalten.
                stand, _ = frist.mit_frist(
                    lambda: self._werkzeug("desktop_task_status", {"task_id": self._fahrt.task_id}),
                    BUCH_ZEIT_S, vorgabe=None, name="desktop_buch", immer=True)
                self._naechste_frage = time.monotonic() + (BUCH_TAKT_S if isinstance(stand, Mapping) else 0.0)
            self._ohne_stand = 0 if isinstance(stand, Mapping) else self._ohne_stand + 1
            ende = _ende_im_buch(stand) or self.klicks_aus(stand)
            # Unterwegs beendet ein einzelner Fehlversuch nichts: Der nächste Takt fragt gleich noch einmal.
            if ende is not None and not (self._ohne_stand == 1 and self._fahrt.faden is not None):
                return ende
        if self._uhr() - self._beginn > ZEITGRENZE_SEKUNDEN:
            return "fehlgeschlagen", "zeitgrenze", f"Zeitgrenze von {ZEITGRENZE_SEKUNDEN} s erreicht.", False
        return None


def fremd_fahren(ausfuehrer: Ausfuehrer) -> Callable[..., dict[str, Any]]:
    """Ein Fahrer mit der Aufrufform von ``fuehre_aufgabe``, der diesen Ausführer bewacht."""

    def fahren(task_id: str, auftrag: str, *, werkzeug: Callable[[str, dict], Any],
               uhr: Callable[[], float] = time.monotonic, spur: Optional[Callable[[str], None]] = None,
               herkunft: str = "", **_: Any) -> dict[str, Any]:
        global _FAHRT
        fahrt = _Fahrt(task_id, ausfuehrer)
        trocken: Optional[bool] = None

        def abschluss(zustand: str, grund: str, text: str, schon_beendet: bool = False) -> dict[str, Any]:
            return _abschliessen(werkzeug, task_id, zustand, grund, text, ausfuehrer=ausfuehrer.name,
                                 aufrufe=_schritte(fahrt), trocken=trocken, schon_beendet=schon_beendet)

        # Den Platz nehmen, BEVOR das Buch gelesen wird: Ein Stopp schließt das Buch und hält danach noch einmal
        # an (``steht``). So sieht entweder diese Fahrt das geschlossene Buch oder der Stopp diese Fahrt.
        with _SPERRE:
            besetzt = _jetzige() is not None
            if not besetzt:
                _FAHRT = fahrt
        if besetzt:
            return abschluss("fehlgeschlagen", "maus_nicht_frei", grund_satz("maus_nicht_frei", ausfuehrer.name))
        try:
            waechter = _Waechter(fahrt, werkzeug, uhr)
            try:
                stand = werkzeug("desktop_task_status", {"task_id": task_id})
            except WerkzeugFehler:
                stand = None
            except FreigabeAusstehend:
                return abschluss("abgebrochen", "freigabe_ausstehend", grund_satz("freigabe_ausstehend"))
            ende = _ende_im_buch(stand)
            if ende is not None:
                return abschluss(*ende)
            trocken = stand["trocken"] if isinstance(stand.get("trocken"), bool) else None
            waechter.echt = trocken is False
            ende = waechter.klicks_aus(stand)
            if ende is not None:
                return abschluss(*ende)
            if trocken is not False and ausfuehrer.kann_trocken is not True:
                return abschluss("fehlgeschlagen", "trockenlauf_nicht_moeglich",
                                 grund_satz("trockenlauf_nicht_moeglich"))
            grund = ausfuehrer.bereit()
            if grund is not None:
                return abschluss("fehlgeschlagen", grund, grund_satz(grund, ausfuehrer.name))
            ende = waechter.ende()                # ``bereit`` kann Sekunden gedauert haben
            if ende is not None:
                return abschluss(*ende)
            if not _losfahren(fahrt, auftrag, spur, herkunft, trocken is not False):
                return abschluss(*_GESTOPPT)

            while ende is None and _lebt(fahrt.faden):
                fahrt.faden.join(TAKT_S)
                if _lebt(fahrt.faden):
                    ende = waechter.ende()
            if ende is None and fahrt.halt.is_set():
                ende = _GESTOPPT
            antwort = fahrt.antwort if isinstance(fahrt.antwort, Mapping) else {}
            fertig = ende is None and antwort.get("zustand") == "fertig"
            if not fertig and not _anhalten(fahrt):
                logger.warning("[desktop] %s: zweiter Ausführer reagiert nicht", task_id)
                return abschluss("fehlgeschlagen", "reagiert_nicht", grund_satz("reagiert_nicht", ausfuehrer.name))
            if ende is not None:
                return abschluss(*ende)
            text = _sauber(antwort.get("ergebnis"), MAX_ERGEBNIS_ZEICHEN)
            if not fertig:
                grund = _erlaubter_grund(antwort.get("grund"))
                if grund == "zweiter_gescheitert":
                    text = text or _sauber(antwort.get("grund"), MAX_ERGEBNIS_ZEICHEN)
                angehalten = antwort.get("zustand") == "abgebrochen" and grund in ("gestoppt", "not_aus")
                return abschluss("abgebrochen" if angehalten else "fehlgeschlagen", grund,
                                 text or grund_satz(grund, ausfuehrer.name))
            text = text or "Der zweite Ausführer meldet die Aufgabe als fertig."
            return abschluss("fertig", "zweiter_meldet_fertig",
                             f"Trockenlauf – nichts ausgeführt. {text}" if trocken is not False else text)
        except BaseException:
            _anhalten(fahrt)                      # nie unbewacht weiterfahren lassen
            raise
        finally:
            with _SPERRE:
                fahrt.begleitet = False           # Den Platz hält ab jetzt nur noch ein Programm, das weiterarbeitet.
                offen = _arbeitet(fahrt)
            if offen:
                threading.Thread(target=_nachwachen, args=(fahrt,), name=f"desktop-nachwache-{task_id}",
                                 daemon=True).start()
    return fahren


def _losfahren(fahrt: _Fahrt, auftrag: str, spur: Optional[Callable[[str], None]], herkunft: str,
               trocken: bool) -> bool:
    """Startet den Faden des Programms. False, wenn vorher ein Halt kam."""
    def melden(text: Any) -> None:
        with _SPERRE:
            if not fahrt.begleitet:
                return                            # ein Nachzügler nach dem Ende der Aufgabe
            fahrt.meldungen += 1
            nummer = fahrt.meldungen
        if spur is None or nummer > MAX_SPUR_ZEILEN:
            return
        try:
            # Als JSON in Anführungszeichen: Die Meldung kann keine weiteren Angaben vortäuschen.
            spur(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} ausfuehrer={fahrt.ausfuehrer.name} "
                 f"aufgabe={fahrt.task_id} herkunft={herkunft or '?'} "
                 f"meldung={json.dumps(_sauber(text, MAX_MELDUNG_ZEICHEN), ensure_ascii=False)}")
        except Exception:  # noqa: BLE001 - die Spur darf die Aufgabe nie stören
            pass

    mehr = {"trocken": trocken} if getattr(fahrt.ausfuehrer, "nimmt_trocken", None) is True else {}

    def lauf() -> None:
        try:
            fahrt.antwort = fahrt.ausfuehrer.fuehre(auftrag, melden=melden, halt=fahrt.halt, **mehr)
            fahrt.zurueck = True
        except Exception as fehler:  # noqa: BLE001 - ohne Antwort ist die Aufgabe gescheitert
            logger.warning("[desktop] %s: zweiter Ausführer: %s", fahrt.task_id, type(fehler).__name__)
            fahrt.antwort = {"grund": getattr(fehler, "grund", None)}

    faden = threading.Thread(target=lauf, name=f"desktop-zweiter-{fahrt.task_id}", daemon=True)
    with _SPERRE:
        if fahrt.halt.is_set():
            return False
        faden.start()
        fahrt.faden = faden
    return True


def _anhalten(fahrt: _Fahrt) -> bool:
    """Hält das Programm an und wartet kurz. Auch nach einem Fehler: Sein Faden ist dann zu Ende, das Programm
    vielleicht nicht. True, wenn es nicht mehr arbeitet."""
    with _SPERRE:
        fahrt.halt.set()
        _stoppen(fahrt)
        faeden = [f for f in (fahrt.faden, fahrt.stopper) if f is not None]
    frist_ende = time.monotonic() + HALT_WARTET_S
    for faden in faeden:
        faden.join(max(0.0, frist_ende - time.monotonic()))
    return _steht_bis(fahrt, frist_ende)

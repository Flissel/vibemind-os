"""Aufgabenbuch des Desktop-Space.

Jede Aufgabe am Bildschirm ist eine JSON-Datei: was verlangt wurde, welche Schritte
ausgeführt wurden, wie es ausging. Der Werkzeug-Dienst (`mcp_server.py`) und die schnelle
Spur des Sprachdienstes (`sprache/schnell.py`) schreiben, die App und der Prüfer lesen. Es
gibt nur eine Maus, darum läuft höchstens eine Aufgabe, auch wenn mehrere Dienste in
denselben Ordner schreiben: ``beginnen`` nimmt eine Dateisperre.

Nur Standardbibliothek, kein Modell, kein Netz.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Mapping

if os.name == "nt":
    import msvcrt
else:
    import fcntl

MAX_SCHRITTE = 40
LAUFZEIT_SEKUNDEN = 600
MAX_AUFGABE_ZEICHEN = 500
MAX_ERGEBNIS_ZEICHEN = 500
ID_MUSTER = re.compile(r"dt-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")  # immer mit fullmatch prüfen
OFFEN = "laeuft"
ENDZUSTAENDE = ("fertig", "fehlgeschlagen", "abgebrochen", "abgelaufen")
NOT_AUS = "not_aus: die Datei STOP liegt im Aufgaben-Ordner"
SPERRDATEI = "beginnen.sperre"
SPERRE_WARTEN_SEKUNDEN = 2.0
SPERRE_TAKT_SEKUNDEN = 0.05
STEMPEL = "dt-%Y%m%d-%H%M%S"  # der Teil der Kennung vor dem Zufall
STEMPEL_ZEICHEN = 18


class AufgabenFehler(Exception):
    """Fachlicher Fehler; der Text darf an den Aufrufer zurück."""


def ordner(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    eigener = env.get("VIBEMIND_DESKTOP_AUFGABEN_DIR", "").strip()
    if eigener:
        return Path(eigener)
    basis = env.get("LOCALAPPDATA", "").strip()
    if basis:
        return Path(basis) / "VibeMind" / "desktop-aufgaben"
    # Kein Raten über den Benutzerordner: OpenFang startet Werkzeug-Dienste mit leerer
    # Umgebung, und App und Dienst müssen denselben Ordner lesen.
    raise AufgabenFehler(
        "konfiguration: VIBEMIND_DESKTOP_AUFGABEN_DIR oder LOCALAPPDATA muss in der Umgebung des Dienstes stehen"
    )


def _jetzt() -> float:
    return time.time()


def _pfad(aufgabe_id: str, env: Mapping[str, str] | None) -> Path:
    if not isinstance(aufgabe_id, str) or not ID_MUSTER.fullmatch(aufgabe_id):
        raise AufgabenFehler("aufgabe_unbekannt: task_id hat nicht die Form einer Aufgaben-Kennung")
    return ordner(env) / f"{aufgabe_id}.json"


def _schreiben(pfad: Path, aufgabe: Mapping[str, Any]) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    vorlaeufig = pfad.with_suffix(".tmp")
    vorlaeufig.write_text(json.dumps(aufgabe, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(vorlaeufig, pfad)  # Leser sehen nie eine halbe Datei.


def _abgelaufen_schliessen(aufgabe: dict[str, Any]) -> bool:
    if aufgabe.get("zustand") == OFFEN and _jetzt() - aufgabe.get("begonnen", 0) > LAUFZEIT_SEKUNDEN:
        aufgabe["zustand"] = "abgelaufen"
        aufgabe["beendet"] = _jetzt()
        aufgabe["ergebnis"] = "Die Aufgabe wurde nicht abgeschlossen und ist abgelaufen."
        return True
    return False


def lesen(aufgabe_id: str, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    pfad = _pfad(aufgabe_id, env)
    try:
        aufgabe = json.loads(pfad.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise AufgabenFehler("aufgabe_unbekannt: keine Aufgabe mit dieser Kennung") from None
    except (OSError, ValueError):
        raise AufgabenFehler("aufgabenbuch_unlesbar: die Datei der Aufgabe ist nicht lesbar") from None
    if not isinstance(aufgabe, dict) or not isinstance(aufgabe.get("schritte"), list) or "zustand" not in aufgabe:
        raise AufgabenFehler("aufgabenbuch_unlesbar: die Datei der Aufgabe hat nicht die erwartete Form")
    if _abgelaufen_schliessen(aufgabe):
        _schreiben(pfad, aufgabe)
    return aufgabe


def _letzte_kennung(env: Mapping[str, str] | None) -> str | None:
    verzeichnis = ordner(env)
    if not verzeichnis.is_dir():
        return None
    return max((p.stem for p in verzeichnis.glob("dt-*.json") if ID_MUSTER.fullmatch(p.stem)), default=None)


def letzte(env: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """Die zuletzt begonnene Aufgabe oder None."""
    kennung = _letzte_kennung(env)
    return lesen(kennung, env) if kennung else None


def not_aus(env: Mapping[str, str] | None = None) -> bool:
    """Liegt die Datei STOP im Ordner, wird kein Schritt mehr ausgeführt."""
    return (ordner(env) / "STOP").exists()


def _sperren(fd: int) -> None:
    """Nimmt die Sperre oder wirft sofort PermissionError (Windows) oder BlockingIOError, wenn ein anderer sie hält."""
    if os.name == "nt":
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _entsperren(fd: int) -> None:
    if os.name == "nt":
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def _beginn_sperre(env: Mapping[str, str] | None) -> Iterator[None]:
    """Hält die Sperre über alle Prozesse. Endet der Halter, löst das Betriebssystem sie; die Datei bleibt liegen.

    Lässt sich die Datei nicht öffnen, kommt der OSError durch wie beim Schreiben einer Aufgabe.
    """
    pfad = ordner(env) / SPERRDATEI
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(pfad, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        ende = time.monotonic() + SPERRE_WARTEN_SEKUNDEN
        while True:
            try:
                _sperren(fd)
                break
            except (PermissionError, BlockingIOError):
                if time.monotonic() + SPERRE_TAKT_SEKUNDEN > ende:
                    raise AufgabenFehler("aufgabe_laeuft: gerade beginnt eine andere Aufgabe") from None
            time.sleep(SPERRE_TAKT_SEKUNDEN)
        try:
            yield
        finally:
            with suppress(OSError):  # das Schließen löst sie auch, unter Windows aber womöglich erst später
                _entsperren(fd)
    finally:
        os.close(fd)


def _neue_kennung(start: float, vorige: str | None) -> str:
    """Kennung zur Zeit ``start``, aber immer mindestens eine Sekunde nach ``vorige``.

    ``letzte`` geht nach dem Namen. In derselben Sekunde oder nach einer zurückgestellten Uhr (Ende der
    Sommerzeit) gälte sonst eine alte, fertige Aufgabe als letzte, und neben der laufenden begänne eine zweite.
    """
    stempel = time.strftime(STEMPEL, time.localtime(start))
    if vorige and stempel <= vorige[:STEMPEL_ZEICHEN]:
        with suppress(ValueError, OverflowError):  # von Hand abgelegter Name, der keine Zeit ist
            stempel = (datetime.strptime(vorige[:STEMPEL_ZEICHEN], STEMPEL) + timedelta(seconds=1)).strftime(STEMPEL)
    return f"{stempel}-{uuid.uuid4().hex[:6]}"


def beginnen(text: str, *, trocken: bool, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        raise AufgabenFehler("eingabe_ungueltig: task darf nicht leer sein")
    if not_aus(env):
        raise AufgabenFehler(NOT_AUS)
    with _beginn_sperre(env):
        if not_aus(env):  # kam womöglich während des Wartens
            raise AufgabenFehler(NOT_AUS)
        return _anlegen(text, trocken=trocken, env=env)


def _anlegen(text: str, *, trocken: bool, env: Mapping[str, str] | None) -> dict[str, Any]:
    """Prüfen und Schreiben am Stück; nur unter der Sperre rufen."""
    vorige = _letzte_kennung(env)
    offene = lesen(vorige, env) if vorige else None
    if offene and offene["zustand"] == OFFEN:
        raise AufgabenFehler(f"aufgabe_laeuft: {offene['id']} ist noch nicht abgeschlossen")
    start = _jetzt()
    kennung = _neue_kennung(start, vorige)
    aufgabe = {
        "id": kennung,
        "space": "desktop",
        "aufgabe": text.strip()[:MAX_AUFGABE_ZEICHEN],
        "zustand": OFFEN,
        "trocken": bool(trocken),
        "begonnen": start,
        "beendet": None,
        "schritte": [],
        "ergebnis": None,
        "blick": False,  # hat der Agent seit dem letzten Schritt auf den Bildschirm gesehen?
    }
    _schreiben(_pfad(kennung, env), aufgabe)
    return aufgabe


def hingesehen(env: Mapping[str, str] | None = None) -> None:
    """Vermerkt bei der laufenden Aufgabe, dass der Bildschirm gerade gelesen wurde."""
    aufgabe = letzte(env)
    if aufgabe and aufgabe["zustand"] == OFFEN and not aufgabe.get("blick"):
        aufgabe["blick"] = True
        _schreiben(_pfad(aufgabe["id"], env), aufgabe)


def _offene(aufgabe_id: str, env: Mapping[str, str] | None) -> dict[str, Any]:
    aufgabe = lesen(aufgabe_id, env)
    if aufgabe["zustand"] != OFFEN:
        raise AufgabenFehler(f"aufgabe_beendet: Zustand ist {aufgabe['zustand']}")
    return aufgabe


def _erlaubte(aufgabe_id: str, env: Mapping[str, str] | None) -> dict[str, Any]:
    """Die Aufgabe, solange sie einen Schritt ausführen darf: offen, nicht abgelaufen, kein Not-Aus."""
    aufgabe = _offene(aufgabe_id, env)  # schließt eine abgelaufene Aufgabe und lehnt dann ab
    if not_aus(env):
        raise AufgabenFehler(NOT_AUS)
    return aufgabe


def noch_erlaubt(aufgabe_id: str, env: Mapping[str, str] | None = None) -> None:
    """Für den Moment unmittelbar vor dem Senden: dieselbe Prüfung wie in ``schritt_beginnen``.

    Zwischen Buchen und Senden liegt die Fensterprüfung (bis zu 45 s). Not-Aus, Ende und Ablauf in dieser
    Zeit müssen den Schritt noch aufhalten.
    """
    _erlaubte(aufgabe_id, env)


def schritt_beginnen(
    aufgabe_id: str,
    *,
    art: str,
    angaben: Mapping[str, Any],
    braucht_blick: bool = True,
    env: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Prüft vor JEDEM Schritt Not-Aus, Laufzeit und Obergrenze und bucht ihn dann als begonnen.

    Gebucht wird vor der Ausführung: Was am Bildschirm geschieht, steht schon im Buch,
    auch wenn danach etwas abbricht. `ok` ist bis zum Abschluss None.
    """
    aufgabe = _erlaubte(aufgabe_id, env)
    if braucht_blick and not aufgabe.get("blick"):
        # Wird vom Werkzeug durchgesetzt, nicht nur von der Anweisung verlangt: Wer
        # klickt oder tippt, muss den Bildschirm seit dem letzten Schritt gelesen haben.
        raise AufgabenFehler(
            "nicht_hingesehen: vor diesem Schritt zuerst desktop_elements oder desktop_screen_read aufrufen"
        )
    if len(aufgabe["schritte"]) >= MAX_SCHRITTE:
        aufgabe["zustand"] = "abgebrochen"
        aufgabe["beendet"] = _jetzt()
        aufgabe["ergebnis"] = f"Abgebrochen: Obergrenze von {MAX_SCHRITTE} Schritten erreicht."
        _schreiben(_pfad(aufgabe_id, env), aufgabe)
        raise AufgabenFehler(f"schritte_erschoepft: höchstens {MAX_SCHRITTE} Schritte je Aufgabe; die Aufgabe ist abgebrochen")
    schritt = {
        "nr": len(aufgabe["schritte"]) + 1,
        "zeit": _jetzt(),
        "art": art,
        "angaben": dict(angaben),
        "ok": None,
        "echt": False,
        "meldung": "läuft",
        "dauer_ms": None,
    }
    aufgabe["schritte"].append(schritt)
    if braucht_blick:
        aufgabe["blick"] = False  # der Bildschirm ist nach diesem Schritt ein anderer
    _schreiben(_pfad(aufgabe_id, env), aufgabe)
    return aufgabe, schritt


def schritt_abschliessen(
    aufgabe_id: str,
    nr: int,
    *,
    ok: bool,
    echt: bool,
    meldung: str,
    dauer_ms: int,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Trägt den Ausgang eines begonnenen Schritts nach, auch wenn die Aufgabe inzwischen endete."""
    aufgabe = lesen(aufgabe_id, env)
    schritt = aufgabe["schritte"][nr - 1]
    schritt.update({"ok": bool(ok), "echt": bool(echt), "meldung": meldung[:200], "dauer_ms": int(dauer_ms)})
    _schreiben(_pfad(aufgabe_id, env), aufgabe)
    return schritt


def beenden(
    aufgabe_id: str, *, zustand: str, ergebnis: str, env: Mapping[str, str] | None = None
) -> dict[str, Any]:
    if zustand not in ("fertig", "fehlgeschlagen", "abgebrochen"):
        raise AufgabenFehler("eingabe_ungueltig: zustand muss fertig, fehlgeschlagen oder abgebrochen sein")
    aufgabe = _offene(aufgabe_id, env)
    aufgabe["zustand"] = zustand
    aufgabe["beendet"] = _jetzt()
    aufgabe["ergebnis"] = (ergebnis or "").strip()[:MAX_ERGEBNIS_ZEICHEN]
    _schreiben(_pfad(aufgabe_id, env), aufgabe)
    return aufgabe

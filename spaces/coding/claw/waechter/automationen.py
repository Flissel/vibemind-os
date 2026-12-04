"""Waechter fuer Automationen ("cron"-Jobs) in den OpenClaw-Containern - nur lesen.

Liest je Container ``openclaw cron list --all --json`` (auf der VM direkt per ``docker exec``, vom PC aus per
``ssh <host> docker exec``) und meldet jede AKTIVE Automation, die fuer diesen Container nicht auf der
Erlaubt-Liste steht. Kennt die CLI ``--json`` nicht, wird die Tabelle von ``cron list --all`` gelesen.
Ein Container, der fehlt oder nicht laeuft, und eine Ausgabe, die sich nicht sicher lesen laesst, werden
ebenfalls gemeldet - nie als "alles in Ordnung" (fail closed).

Garantien: schaltet nichts ab, ruft kein Modell, gibt nur Containername, Name, Zeitplan und Status aus
(keine IDs, keine Config, keine Payload-/Delivery-/State-Inhalte, keine Fehlertexte aus dem Container).

Exit-Codes: 0 alles in Ordnung, 1 Befund (nicht erlaubte aktive Automation), 2 Fehler (Container nicht
erreichbar, Ausgabe unlesbar, Meldung gescheitert, falscher Aufruf).

Nur Standardbibliothek; laeuft auch als einzelne Datei: ``python3 automationen.py --hilfe``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

# Keine Standardliste im Repo: Container und Erlaubt-Liste kommen nur aus Umgebung oder Argument
# (Vorlage: erlaubt.beispiel.json mit erfundenen Namen).
BEISPIEL_DATEI = Path(__file__).with_name("erlaubt.beispiel.json")

VAR_CONTAINER = "CODING_WAECHTER_CONTAINER"  # Komma-Liste, Pflicht
VAR_SSH = "CODING_WAECHTER_SSH"  # ssh-Alias der VM; leer = lokal auf der VM
VAR_MELDER = "CODING_WAECHTER_MELDER"  # Pfad zu notify_telegram.py (oder gleichwertig: Text auf stdin)
VAR_ERLAUBT = "CODING_WAECHTER_ERLAUBT"  # Pfad zur Erlaubt-Liste (JSON), Pflicht

ZEITGRENZE_S = 60.0
# Unter Windows (etwa als pythonw gestartet) sonst ein Konsolenfenster je Aufruf; die Datei laeuft auch
# allein, darum nicht ueber spaces.coding.prozess.
OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
INAKTIV = ("disabled", "paused")
# Feste Menge bekannter Status-Werte der Tabelle. Alles andere ist unlesbar (kein Vergleich per Anfang).
BEKANNTE_STATUS = frozenset({"ok", "disabled", "paused", "error", "running", "idle", "skipped", "never"})
KUERZUNG = ("...", "…")  # Endungen gekuerzter Namen in der Tabelle
HINWEIS_GEKUERZT = "gekuerzt"
ZEITPLAN_MAX = 60

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_SPALTE = re.compile(r"\S+(?: \S+)*")  # Kopfzellen sind durch 2+ Leerzeichen getrennt ("Agent ID" bleibt ganz)
_TRENNER = re.compile(r" {2,}")
_STEUER = re.compile(r"[\x00-\x1f\x7f]")
_NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_LEER = re.compile(r"^\s*no\b.*\b(automations?|cron|jobs?)\b", re.IGNORECASE)
_NICHT_DA = ("no such container", "is not running", "is paused", "is restarting")
_UNBEKANNTE_OPTION = re.compile(
    r"unknown (option|flag|argument)|unrecognized (option|argument)|unexpected argument|invalid option",
    re.IGNORECASE)

# (Befehl) -> (Exit-Code, stdout, stderr)
Laeufer = Callable[[Sequence[str]], Tuple[int, str, str]]
# (Text) -> True, wenn abgesetzt
Melder = Callable[[str], bool]


class LeseFehler(ValueError):
    """Die Ausgabe von ``cron list`` laesst sich nicht sicher lesen."""


@dataclass(frozen=True)
class Automation:
    name: str
    zeitplan: str
    status: str
    aktiviert: Optional[bool] = None  # aus JSON ("enabled"); None = aus dem Status der Tabelle
    aus_tabelle: bool = False  # nur dann darf ein Name gekuerzt sein

    @property
    def aktiv(self) -> bool:
        if self.aktiviert is not None:
            return self.aktiviert
        return self.status.strip().lower() not in INAKTIV

    @property
    def gekuerzt(self) -> bool:
        return self.aus_tabelle and self.name.strip().endswith(KUERZUNG)


@dataclass
class Ergebnis:
    container: str
    zustand: str  # "ok" | "nicht erreichbar" | "fehler"
    automationen: List[Automation] = field(default_factory=list)
    grund: str = ""  # kurz und fest formuliert, nie Text aus dem Container


# --- Lesen: JSON (bevorzugt) ----------------------------------------------------------------------------

def _kurz(wert: object) -> Optional[str]:
    if isinstance(wert, bool) or not isinstance(wert, (str, int)):
        return None
    text = _STEUER.sub(" ", str(wert)).strip()
    return text or None


def _zeitplan(roh: object) -> str:
    """Kurzer Zeitplan aus dem Schedule-Objekt - nie das ganze Objekt."""
    if isinstance(roh, str):
        text = _kurz(roh) or "?"
    elif isinstance(roh, dict):
        teile = [t for t in (_kurz(roh.get("kind")), _kurz(roh.get("expr")) or _kurz(roh.get("every")))
                 if t]
        text = " ".join(teile) or "?"
    else:
        text = "?"
    return text if len(text) <= ZEITPLAN_MAX else text[: ZEITPLAN_MAX - 3] + "..."


def _job_lesen(job: object) -> Automation:
    if not isinstance(job, dict):
        raise LeseFehler("Job ist kein Objekt")
    name, aktiviert, status = job.get("name"), job.get("enabled"), job.get("status")
    if not isinstance(name, str) or not name.strip() or _STEUER.search(name):
        raise LeseFehler("Job ohne gueltigen Namen")
    if not isinstance(aktiviert, bool):
        raise LeseFehler("Job ohne enabled (true/false)")
    if status is not None and not isinstance(status, str):
        raise LeseFehler("Job-Status ist kein Text")
    if aktiviert and status is not None and status.strip().lower() in INAKTIV:
        raise LeseFehler("Job widerspruechlich (enabled, aber Status inaktiv)")
    anzeige = _kurz(status) if status is not None else None
    return Automation(name=name.strip(), zeitplan=_zeitplan(job.get("schedule")),
                      status=anzeige or ("enabled" if aktiviert else "disabled"), aktiviert=aktiviert)


def lesen_json(text: str) -> List[Automation]:
    """Liest ``openclaw cron list --all --json``: Objekt mit ``jobs`` oder blanke Liste. Wirft ``LeseFehler``,
    wenn etwas fehlt, widerspruechlich oder unvollstaendig (weitere Seiten) ist."""
    try:
        roh = json.loads(text or "")
    except ValueError:
        raise LeseFehler("kein gueltiges JSON") from None
    if isinstance(roh, list):
        jobs = roh
    elif isinstance(roh, dict):
        jobs = roh.get("jobs")
        if not isinstance(jobs, list):
            raise LeseFehler("jobs fehlt")
        mehr = roh.get("hasMore", False)
        if not isinstance(mehr, bool) or mehr:
            raise LeseFehler("Liste unvollstaendig (hasMore)")
        for schluessel in ("total", "offset"):
            wert = roh.get(schluessel)
            if wert is not None and (isinstance(wert, bool) or not isinstance(wert, int)):
                raise LeseFehler(f"{schluessel} ist keine Zahl")
        if roh.get("offset") not in (None, 0):
            raise LeseFehler("Liste unvollstaendig (offset)")
        if roh.get("total") is not None and roh["total"] != len(jobs):
            raise LeseFehler("Liste unvollstaendig (total)")
    else:
        raise LeseFehler("JSON weder Objekt noch Liste")
    return [_job_lesen(j) for j in jobs]


# --- Lesen: Tabelle (Rueckfall) -------------------------------------------------------------------------

def _kopf(zeilen: Sequence[str]) -> Optional[int]:
    for i, z in enumerate(zeilen):
        zellen = [m.group(0) for m in _SPALTE.finditer(z)]
        if zellen and zellen[0] == "ID" and "Name" in zellen and "Status" in zellen:
            return i
    return None


def _passt_fest(zeile: str, starts: Sequence[int]) -> bool:
    """Jede Spaltengrenze, die die Zeile erreicht, liegt sauber: davor ein Leerzeichen, genau dort beginnt
    eine Zelle. Laeuft eine Zelle ueber ihre Spalte, verschiebt sich der Rest und eine Grenze passt nicht."""
    for s in starts[1:]:
        if s >= len(zeile):
            continue
        if zeile[s - 1] != " " or zeile[s] == " ":
            return False
    return True


def _status_pruefen(status: str) -> str:
    if status.strip().lower() not in BEKANNTE_STATUS:
        raise LeseFehler("unbekannter Status")
    return status.strip()


def _fest_lesen(zeile: str, namen: List[str], starts: List[int]) -> Automation:
    def zelle(i: int) -> str:
        ende = starts[i + 1] if i + 1 < len(starts) else None
        return zeile[starts[i]:ende].strip() if ende is not None else zeile[starts[i]:].strip()

    name, plan = zelle(namen.index("Name")), zelle(namen.index("Schedule"))
    status = _status_pruefen(zelle(namen.index("Status")))
    if not name or not plan:
        raise LeseFehler("Zelle leer")
    return Automation(name=name, zeitplan=plan, status=status, aus_tabelle=True)


def _getrennt_lesen(zeile: str, namen: List[str]) -> Automation:
    # Zellen an 2+ Leerzeichen trennen, nur wenn die Zahl genau passt. Die ID (immer 36 Zeichen) steht oft
    # nur mit einem Leerzeichen vor der naechsten Zelle und wird deshalb vorher abgetrennt.
    uuid_treffer = _UUID.match(zeile)
    rest = zeile[uuid_treffer.end():] if uuid_treffer and namen[0] == "ID" else None
    zellen = ["ID", *_TRENNER.split(rest.strip())] if rest is not None else _TRENNER.split(zeile.strip())
    if len(zellen) != len(namen):
        raise LeseFehler("Zeile passt nicht zum Kopf")
    status = _status_pruefen(zellen[namen.index("Status")])
    return Automation(name=zellen[namen.index("Name")], zeitplan=zellen[namen.index("Schedule")], status=status,
                      aus_tabelle=True)


def lesen(text: str) -> List[Automation]:
    """Liest die Tabelle von ``openclaw cron list --all``. Wirft ``LeseFehler``, wenn sie unklar ist."""
    zeilen = (text or "").replace("\r\n", "\n").replace("\t", "    ").split("\n")
    if not any(z.strip() for z in zeilen):
        raise LeseFehler("leere Ausgabe")
    k = _kopf(zeilen)
    if k is None:
        if any(_LEER.match(z) for z in zeilen):
            return []
        raise LeseFehler("kein Tabellenkopf")
    treffer = list(_SPALTE.finditer(zeilen[k]))
    namen, starts = [m.group(0) for m in treffer], [m.start() for m in treffer]
    if "Schedule" not in namen:
        raise LeseFehler("Spalte Schedule fehlt")
    daten: List[str] = []
    for zeile in zeilen[k + 1:]:
        if not zeile.strip() or zeile[:1].isspace():
            continue  # leer oder Folgezeile der vorigen Automation (z. B. "policies: ...")
        if not _UUID.match(zeile):
            if len(_TRENNER.split(zeile.strip())) * 2 >= len(namen):
                raise LeseFehler("Zeile ohne ID")  # sieht aus wie eine Automation - lieber melden als uebersehen
            continue  # Fusszeile o. ae.
        daten.append(zeile.rstrip())
    # Feste Spalten nur, wenn JEDE Zeile sauber in die Grenzen des Kopfes passt; sonst Trennung an 2+
    # Leerzeichen mit genau passender Zellenzahl; sonst Fehler.
    if all(_passt_fest(z, starts) for z in daten):
        return [_fest_lesen(z, namen, starts) for z in daten]
    return [_getrennt_lesen(z, namen) for z in daten]


# --- Erlaubt-Liste ---------------------------------------------------------------------------------------

def erlaubt_laden(pfad: Path) -> Dict[str, List[str]]:
    roh = json.loads(pfad.read_text(encoding="utf-8"))
    if not isinstance(roh, dict):
        raise ValueError("Erlaubt-Liste muss ein JSON-Objekt sein")
    aus: Dict[str, List[str]] = {}
    for container, namen in roh.items():
        if container.startswith("_"):
            continue
        if not isinstance(namen, list) or not all(isinstance(n, str) and n.strip() for n in namen):
            raise ValueError("Erlaubt-Liste: je Container eine Liste von Namen")
        aus[container] = [n.strip() for n in namen]
    return aus


def einordnen(container: str, name: str, erlaubt: Mapping[str, Sequence[str]], *,
              gekuerzt_moeglich: bool = False) -> Optional[str]:
    """``None`` = nicht erlaubt, ``""`` = genau so erlaubt. Ein gekuerzter Name (nur Tabelle) ist NIE erlaubt:
    aus "auftrag-e..." kann auch "auftrag-eins-neu" geworden sein. ``gekuerzt_moeglich`` bleibt nur fuer
    alte Aufrufer und aendert daran nichts."""
    del gekuerzt_moeglich
    eintraege = {e.strip() for e in erlaubt.get(container, ()) if e.strip()}
    n = name.strip()
    if any(n.endswith(endung) for endung in KUERZUNG):
        return None
    return "" if n in eintraege else None


def ist_erlaubt(container: str, name: str, erlaubt: Mapping[str, Sequence[str]], *,
                gekuerzt_moeglich: bool = False) -> bool:
    """Name steht genau so fuer diesen Container auf der Liste (gekuerzt nur eindeutig, siehe ``einordnen``)."""
    return einordnen(container, name, erlaubt, gekuerzt_moeglich=gekuerzt_moeglich) is not None


def _erlaubt_fuer(container: str, a: Automation, erlaubt: Mapping[str, Sequence[str]]) -> Optional[str]:
    return einordnen(container, a.name, erlaubt, gekuerzt_moeglich=a.aus_tabelle)


# --- Auslesen ---------------------------------------------------------------------------------------------

def befehl(container: str, ssh_host: Optional[str] = None, *, als_json: bool = True) -> List[str]:
    if not _NAME_OK.match(container):
        raise ValueError("ungueltiger Containername")
    innen = ["docker", "exec", container, "openclaw", "cron", "list", "--all"]
    if als_json:
        innen.append("--json")
    if not ssh_host:
        return innen
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$", ssh_host):
        raise ValueError("ungueltiger ssh-Alias")
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", ssh_host, *innen]


def subprozess_laeufer(cmd: Sequence[str]) -> Tuple[int, str, str]:
    try:
        p = subprocess.run(list(cmd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=ZEITGRENZE_S, stdin=subprocess.DEVNULL, check=False,
                           creationflags=OHNE_FENSTER)
    except FileNotFoundError:
        return 127, "", "befehl nicht gefunden"
    except subprocess.TimeoutExpired:
        return 124, "", "zeitgrenze"
    return p.returncode, p.stdout or "", p.stderr or ""


def _kennt_json_nicht(aus: str, err: str) -> bool:
    text = f"{aus}\n{err}"
    return bool(_UNBEKANNTE_OPTION.search(text)) and "json" in text.lower()


def _fehlschlag(container: str, code: int, err: str, ssh_host: Optional[str]) -> Ergebnis:
    if any(w in (err or "").lower() for w in _NICHT_DA):
        return Ergebnis(container, "nicht erreichbar", grund="Container fehlt oder laeuft nicht")
    if code == 255 and ssh_host:
        return Ergebnis(container, "fehler", grund="ssh-Verbindung gescheitert")
    return Ergebnis(container, "fehler", grund=f"Auslesen gescheitert (Exit {code})")


def pruefe_container(container: str, laeufer: Laeufer, ssh_host: Optional[str] = None) -> Ergebnis:
    try:
        code, aus, err = laeufer(befehl(container, ssh_host))
        leser = lesen_json
        if code != 0 and _kennt_json_nicht(aus, err):
            code, aus, err = laeufer(befehl(container, ssh_host, als_json=False))
            leser = lesen
    except Exception:  # noqa: BLE001 - ein Container darf den Lauf nie abbrechen
        return Ergebnis(container, "fehler", grund="Aufruf gescheitert")
    if code != 0:
        return _fehlschlag(container, code, err, ssh_host)
    try:
        return Ergebnis(container, "ok", automationen=leser(aus))
    except LeseFehler as f:
        return Ergebnis(container, "fehler", grund=f"Ausgabe unlesbar ({f})")


# --- Auswerten und melden --------------------------------------------------------------------------------

def befunde(ergebnisse: Sequence[Ergebnis], erlaubt: Mapping[str, Sequence[str]]) -> List[Tuple[str, Automation]]:
    return [(e.container, a) for e in ergebnisse for a in e.automationen
            if a.aktiv and _erlaubt_fuer(e.container, a, erlaubt) is None]


def _zeile(a: Automation) -> str:
    zusatz = f" ({HINWEIS_GEKUERZT})" if a.gekuerzt else ""
    return f"{a.name} | {a.zeitplan} | {a.status}{zusatz}"


def nachricht(ergebnisse: Sequence[Ergebnis], gefunden: Sequence[Tuple[str, Automation]]) -> str:
    zeilen = ["OpenClaw-Waechter: bitte pruefen (nichts wurde abgeschaltet)."]
    if gefunden:
        zeilen.append("Aktive Automationen, nicht erlaubt:")
        zeilen += [f"- {c}: {_zeile(a)}" for c, a in gefunden]
    if any(a.gekuerzt for _, a in gefunden):
        zeilen.append("Gekuerzte Namen sind nie erlaubt - die JSON-Ausgabe (cron list --all --json) nutzen.")
    probleme = [e for e in ergebnisse if e.zustand != "ok"]
    if probleme:
        zeilen.append("Nicht geprueft:")
        zeilen += [f"- {e.container}: {e.zustand} - {e.grund}" for e in probleme]
    return "\n".join(zeilen)


def bericht(ergebnisse: Sequence[Ergebnis], erlaubt: Mapping[str, Sequence[str]]) -> str:
    zeilen: List[str] = []
    for e in ergebnisse:
        if e.zustand != "ok":
            zeilen.append(f"{e.container}: {e.zustand} - {e.grund}")
            continue
        if not e.automationen:
            zeilen.append(f"{e.container}: keine Automationen")
        for a in e.automationen:
            if not a.aktiv:
                marke = "inaktiv"
            elif _erlaubt_fuer(e.container, a, erlaubt) is not None:
                marke = "erlaubt"
            else:
                marke = "NICHT ERLAUBT"
            zeilen.append(f"{e.container}: {_zeile(a)} -> {marke}")
    return "\n".join(zeilen)


def subprozess_melder(skript: str) -> Melder:
    """Ruft ``python <skript>`` mit dem Text auf stdin (wie ``notify_telegram.py``). Dessen Ausgaben werden
    nicht weitergegeben - sie koennten Fehlertexte mit Zugangsdaten enthalten."""

    def melden(text: str) -> bool:
        try:
            p = subprocess.run([sys.executable, skript], input=text.encode("utf-8"), capture_output=True,
                               timeout=30, check=False, creationflags=OHNE_FENSTER)
        except Exception:  # noqa: BLE001
            return False
        return p.returncode == 0

    return melden


# --- CLI --------------------------------------------------------------------------------------------------

def _argumente(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="automationen", add_help=False,
                                description="Meldet aktive OpenClaw-Automationen, die nicht erlaubt sind (nur lesen).")
    p.add_argument("--hilfe", "-h", action="help", help="diese Hilfe")
    p.add_argument("--container", help=f"Komma-Liste der Container (sonst ${VAR_CONTAINER}; Pflicht)")
    p.add_argument("--ssh", help=f"ssh-Alias der VM (sonst ${VAR_SSH}; leer = lokal auf der VM)")
    p.add_argument("--melder", help=f"Pfad zum Melde-Skript (sonst ${VAR_MELDER})")
    p.add_argument("--erlaubt", help=f"Pfad zur Erlaubt-Liste, JSON (sonst ${VAR_ERLAUBT}; Pflicht)")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None, *, laeufer: Optional[Laeufer] = None,
         melder: Optional[Melder] = None, env: Optional[Mapping[str, str]] = None) -> int:
    umgebung = os.environ if env is None else env
    try:
        args = _argumente(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    roh = args.container or umgebung.get(VAR_CONTAINER, "")
    container = [c.strip() for c in roh.split(",") if c.strip()]
    if not container:
        print(f"Fehler: keine Container angegeben - {VAR_CONTAINER} setzen oder --container nutzen "
              "(Komma-Liste).", file=sys.stderr)
        return 2
    erlaubt_pfad = (args.erlaubt or umgebung.get(VAR_ERLAUBT, "")).strip()
    if not erlaubt_pfad:
        print(f"Fehler: keine Erlaubt-Liste angegeben - {VAR_ERLAUBT} setzen oder --erlaubt nutzen "
              f"(Vorlage: {BEISPIEL_DATEI.name}).", file=sys.stderr)
        return 2
    ssh_host = (args.ssh or umgebung.get(VAR_SSH, "")).strip() or None
    try:
        erlaubt = erlaubt_laden(Path(erlaubt_pfad))
        for c in container:
            befehl(c, ssh_host)  # prueft Namen und Alias vor dem ersten Aufruf
    except (OSError, ValueError) as f:
        print(f"Fehler: {type(f).__name__}: Aufruf oder Erlaubt-Liste ungueltig", file=sys.stderr)
        return 2
    if melder is None:
        skript = (args.melder or umgebung.get(VAR_MELDER, "")).strip()
        melder = subprozess_melder(skript) if skript else None

    lauf = laeufer or subprozess_laeufer
    ergebnisse = [pruefe_container(c, lauf, ssh_host) for c in container]
    gefunden = befunde(ergebnisse, erlaubt)
    # Ein aktiver gekuerzter Name ist nicht sicher einzuordnen: Befund UND Fehler (Exit 2).
    fehler = any(e.zustand != "ok" for e in ergebnisse) or any(a.gekuerzt for _, a in gefunden)
    print(bericht(ergebnisse, erlaubt))
    if not gefunden and not fehler:
        print("Alles in Ordnung.")
        return 0
    code = 2 if fehler else 1
    text = nachricht(ergebnisse, gefunden)
    if melder is None:
        print("Kein Melder eingerichtet - Meldung nur hier:")
        print(text)
        return code
    if melder(text):
        print("Meldung abgesetzt.")
        return code
    print("Meldung NICHT abgesetzt - Text:", file=sys.stderr)
    print(text, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
